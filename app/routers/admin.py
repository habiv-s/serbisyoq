"""
SerbisyoQ Supervisor & Counter Staff Control Panel (/admin):
  Supervisor Role (1 account, separate from counters):
    - Supervisor Dashboard (?tab=supervisor): Counter Monitoring & Staff Account Management (max 4)
    - Service Assignment   (?tab=assignments): Multi-service counter mapping & service transfer
    - Queue Management     (?tab=queue): Full office queue oversight
    - Analytics & Reports  (?tab=analytics): KPIs, DOLE CSV/XLSX/PDF exports, annual archiving
    - Live Display         (?tab=display): Draft/Preview/Publish TV announcements & media
    - Service Categories   (?tab=services): Citizen's Charter service catalog
    - General & Audit      (?tab=general): Appearance, security sessions & system audit logs

  Counter Staff Role (max 4 accounts, 1-to-1 counter correspondence):
    - Counter Staff Dashboard (?tab=queue): Assigned counter queue, Call Next, Serve, Recall,
      Skip, Complete, Void, and read-only view of assigned service categories.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.auth import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    authenticate_staff,
    count_active_sessions_for_user,
    create_staff_session,
    get_current_staff,
    is_admin,
    list_active_sessions,
    list_login_history,
    record_login_attempt,
    revoke_all_user_sessions,
    revoke_session,
)
from app.config import settings
from app.db import get_conn, get_db, hash_password, rows_to_dicts, transaction
from app.services.analytics import (
    clean_tickets_df,
    compute_operational_metrics,
    fetch_tickets_df,
    generate_dole_csv_bytes,
    generate_dole_excel_bytes,
    resolve_date_range,
)
from app.services.audit import (
    archive_year,
    get_system_preferences,
    list_archived_years,
    list_audit_logs,
    log_pii_access,
    log_staff_action,
    update_system_preferences,
)
from app.services.notifications import notification_service
from app.services.pdf_export import generate_dole_pdf_bytes
from app.services.queue_engine import queue_engine
from app.services.realtime import (
    notify_counters_changed,
    notify_monitor_reload,
    notify_queue_changed,
    notify_ticket_called,
)
from app.templating import templates
from app.utils import display_queue_number, now_str

router = APIRouter(prefix="/admin")

MAX_STAFF_ACCOUNTS = 4
VALID_TABS = {"supervisor", "assignments", "queue", "analytics", "display", "services", "general"}
SUPERVISOR_ONLY_TABS = {"supervisor", "assignments", "display", "services", "general"}
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
ALLOWED_VIDEO_EXTS = {".mp4", ".webm", ".ogg"}


def _redirect_admin(
    *,
    tab: str = "queue",
    category: str = "",
    status: str = "",
    counter_id: int | str = "",
    msg: str = "",
    err: str = "",
) -> RedirectResponse:
    params: dict[str, str] = {"tab": tab}
    if category and category != "ALL":
        params["category"] = category
    if status and status != "ACTIVE":
        params["status"] = status
    if counter_id:
        params["counter_id"] = str(counter_id)
    if msg:
        params["msg"] = msg
    if err:
        params["err"] = err
    return RedirectResponse(url=f"/admin?{urlencode(params)}", status_code=303)


def _format_duration_label(minutes: int) -> str:
    hrs, mins = divmod(minutes, 60)
    if hrs and mins:
        return f"{hrs} hour{'s' if hrs > 1 else ''}, {mins} minutes"
    if hrs:
        return f"{hrs} hour{'s' if hrs > 1 else ''}"
    return f"{mins} minutes"


def _load_accounts_context() -> dict[str, Any]:
    with get_conn() as conn:
        urows = conn.execute(
            """SELECT su.id, su.username, su.full_name, su.role, su.assigned_counter_id,
                      su.is_active, su.created_at,
                      c.counter_number, c.label AS counter_label
               FROM staff_users su
               LEFT JOIN counters c ON c.id = su.assigned_counter_id
               ORDER BY CASE WHEN su.role = 'ADMIN' THEN 0 ELSE 1 END ASC,
                        COALESCE(c.counter_number, 99) ASC,
                        su.id ASC"""
        ).fetchall()
    all_users = rows_to_dicts(urows)
    supervisor = next((u for u in all_users if u["role"] == "ADMIN"), None)
    staff_list = [u for u in all_users if u["role"] == "STAFF"]
    occupied_counter_ids = {u["assigned_counter_id"] for u in staff_list if u.get("assigned_counter_id")}
    return {
        "all_users": all_users,
        "supervisor_account": supervisor,
        "staff_counter_accounts": staff_list,
        "occupied_counter_ids": occupied_counter_ids,
        "staff_slots_remaining": max(0, MAX_STAFF_ACCOUNTS - len(staff_list)),
    }


def _assert_staff_owns_ticket_or_supervisor(staff: dict[str, Any], queue_number: str) -> int:
    """
    For Counter Staff (role='STAFF'), verify they have an assigned counter and
    the target ticket belongs to their counter (or unassigned overflow in their categories).
    Returns the effective counter_id to record on the action.
    """
    if is_admin(staff):
        details = queue_engine.get_ticket_details(queue_number)
        if details and details["ticket"].get("counter_id"):
            return int(details["ticket"]["counter_id"])
        return 1

    staff_cid = staff.get("assigned_counter_id")
    if not staff_cid:
        raise PermissionError("Your staff account does not have an assigned counter.")

    details = queue_engine.get_ticket_details(queue_number)
    if details is None:
        raise LookupError(f"Ticket {queue_number} not found for today.")

    t = details["ticket"]
    if t.get("counter_id") and int(t["counter_id"]) != int(staff_cid):
        raise PermissionError(
            f"Ticket {display_queue_number(t['queue_number'])} is assigned to Counter {t.get('counter_number')}. You can only manage Counter {staff.get('counter_number')}."
        )
    return int(staff_cid)


# ---------------------------------------------------------------------------
# Login / Logout (Synchronizes Staff Counter Availability in Real Time)
# ---------------------------------------------------------------------------

@router.get("/login", response_class=HTMLResponse)
def admin_login_page(request: Request, err: str = "", next: str = "") -> Response:
    safe_next = next if next.startswith(("/admin", "/monitor")) else ""
    if get_current_staff(request):
        return RedirectResponse(url=safe_next or "/admin", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="admin/login.html",
        context={
            "error": err,
            "next_url": safe_next,
            "default_username": settings.default_admin_username,
            "show_dev_creds": settings.reload,
        },
    )


@router.post("/login")
def admin_login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next_url: str = Form(""),
    conn: sqlite3.Connection = Depends(get_db),
) -> Response:
    safe_next = next_url if next_url.startswith(("/admin", "/monitor")) else ""
    user = authenticate_staff(conn, username, password)
    if user is None:
        record_login_attempt(username, None, False, request)
        return templates.TemplateResponse(
            request=request,
            name="admin/login.html",
            status_code=401,
            context={
                "error": "Invalid username, password, or deactivated account.",
                "next_url": safe_next,
                "default_username": username,
                "show_dev_creds": settings.reload,
            },
        )

    record_login_attempt(user["username"], user["id"], True, request)
    cookie_val = create_staff_session(user, request)

    # When a Staff Counter user logs in, mark their configured counter ONLINE (Available)
    if user["role"] == "STAFF" and user.get("assigned_counter_id"):
        try:
            queue_engine.set_counter_status(int(user["assigned_counter_id"]), "ONLINE")
        except ValueError:
            pass

    log_staff_action(
        user,
        "LOGIN",
        f"user:{user['username']}",
        f"Role={'SUPERVISOR' if user['role'] == 'ADMIN' else 'COUNTER_STAFF'}",
    )
    notify_counters_changed()
    notify_queue_changed()

    prefs = get_system_preferences()
    if user["role"] == "ADMIN":
        default_tab = prefs.get("default_admin_page", "supervisor")
        if default_tab not in VALID_TABS:
            default_tab = "supervisor"
    else:
        default_tab = "queue"

    target = safe_next or f"/admin?tab={default_tab}"
    response = RedirectResponse(url=target, status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        cookie_val,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
    )
    return response


@router.post("/logout")
def admin_logout(request: Request) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff:
        if staff.get("sid"):
            revoke_session(staff["sid"])
        # When a Staff Counter officer logs out of all sessions, mark their counter OFFLINE (Unavailable)
        if staff.get("role") == "STAFF" and staff.get("assigned_counter_id"):
            if count_active_sessions_for_user(int(staff["id"])) == 0:
                try:
                    queue_engine.set_counter_status(int(staff["assigned_counter_id"]), "OFFLINE")
                except ValueError:
                    pass
        log_staff_action(staff, "LOGOUT", f"user:{staff['username']}", "Signed out")
        notify_counters_changed()
        notify_queue_changed()

    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


# ---------------------------------------------------------------------------
# Main Dashboard Dispatcher (Supervisor Dashboard vs. Counter Staff Dashboard)
# ---------------------------------------------------------------------------

@router.get("", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    tab: str = "",
    category: str = "ALL",
    status: str = "ACTIVE",
    q: str = "",
    counter_id: int = 0,
    detail_ticket: str = "",
    # Analytics filters
    period: str = "daily",
    start_date: str = "",
    end_date: str = "",
    year: int = 0,
    rec_q: str = "",
    rec_status: str = "ALL",
    rec_category: str = "ALL",
    msg: str = "",
    err: str = "",
) -> Response:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)

    prefs = get_system_preferences()
    admin_flag = is_admin(staff)

    if tab in VALID_TABS:
        active_tab = tab
    else:
        active_tab = prefs.get("default_admin_page", "supervisor") if admin_flag else "queue"

    # Strict Role Guard: Counter Staff cannot access Supervisor modules
    if not admin_flag and active_tab in SUPERVISOR_ONLY_TABS:
        active_tab = "queue"
        err = err or "Administrator role is required to access Supervisor settings modules."

    # Supervisor Dashboard and Service Assignment live together in one unified tab
    if active_tab == "assignments":
        active_tab = "supervisor"

    snapshot = queue_engine.get_monitor_snapshot(preview_draft=True)
    counters = snapshot["counters"]
    configured_counters = snapshot["configured_counters"]

    if admin_flag:
        default_cid = configured_counters[0]["id"] if configured_counters else (counters[0]["id"] if counters else 1)
        selected_counter_id = counter_id or default_cid
    else:
        selected_counter_id = int(staff.get("assigned_counter_id") or 0)

    my_counter = next((c for c in counters if c["id"] == selected_counter_id), None)
    all_categories = queue_engine.list_all_categories()

    # Queue context (Full queue for Supervisor; strictly own-counter queue for Counter Staff)
    tickets: list[dict] = []
    filler_rows = 0
    inspected_ticket = None
    if active_tab == "queue":
        cid_filter = None if admin_flag else selected_counter_id
        tickets = queue_engine.search_tickets(
            q, category, status, counter_id_filter=cid_filter
        )
        filler_rows = max(0, 4 - len(tickets))
        if detail_ticket.strip():
            cand = queue_engine.get_ticket_details(detail_ticket.strip())
            if cand and (admin_flag or cand["ticket"].get("counter_id") == selected_counter_id):
                inspected_ticket = cand
                t_obj = cand["ticket"]
                log_pii_access(
                    staff,
                    "VIEW_DETAILS",
                    applicant_id=t_obj.get("applicant_id"),
                    ticket_id=t_obj.get("id"),
                    ip_address=(request.client.host if request.client else "") or "127.0.0.1",
                )

    # Analytics & Reports context
    metrics = None
    db_records: list[dict] = []
    period_label = ""
    s_date = e_date = ""
    archived_years = []
    current_year = date.today().year
    selected_year = year or current_year
    if active_tab == "analytics":
        s_date, e_date, period_label = resolve_date_range(
            period=period, start_date=start_date, end_date=end_date, year=selected_year
        )
        raw_df = fetch_tickets_df(
            start_date=s_date,
            end_date=e_date,
            search=rec_q,
            status_filter=rec_status,
            category_filter=rec_category,
        )
        cleaned_df = clean_tickets_df(raw_df)
        metrics = compute_operational_metrics(cleaned_df)
        db_records = cleaned_df.head(100).to_dicts()
        archived_years = list_archived_years()

    # Live Display Draft Playlist context
    draft_media: list[dict] = []
    if active_tab == "display":
        with get_conn() as conn:
            mrows = conn.execute(
                "SELECT * FROM monitor_media ORDER BY display_order ASC, id ASC"
            ).fetchall()
            draft_media = rows_to_dicts(mrows)

    suggested_prefix = queue_engine.suggest_next_prefix() if active_tab == "services" else "A"

    # Accounts, Sessions & Audit context (for both Supervisor Overview & General Settings)
    accounts_ctx = _load_accounts_context() if admin_flag else {
        "all_users": [],
        "supervisor_account": None,
        "staff_counter_accounts": [],
        "occupied_counter_ids": set(),
        "staff_slots_remaining": 0,
    }
    unassigned_counters = [
        c for c in configured_counters if c["id"] not in accounts_ctx["occupied_counter_ids"]
    ]

    active_sessions: list[dict] = []
    login_logs: list[dict] = []
    audit_logs: list[dict] = []
    if admin_flag and active_tab in {"supervisor", "general", "assignments"}:
        audit_logs = list_audit_logs(50)
    if admin_flag and active_tab == "general":
        active_sessions = list_active_sessions()
        login_logs = list_login_history(30)

    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "staff": staff,
            "is_admin_user": admin_flag,
            "prefs": prefs,
            "active_tab": active_tab,
            "snapshot": snapshot,
            "counters": counters,
            "configured_counters": configured_counters,
            "my_counter": my_counter,
            "selected_counter_id": selected_counter_id,
            "all_categories": all_categories,
            # Supervisor Staff Account context
            "supervisor_account": accounts_ctx["supervisor_account"],
            "staff_counter_accounts": accounts_ctx["staff_counter_accounts"],
            "staff_accounts": accounts_ctx["all_users"],
            "unassigned_counters": unassigned_counters,
            "staff_slots_remaining": accounts_ctx["staff_slots_remaining"],
            "max_staff_accounts": MAX_STAFF_ACCOUNTS,
            # Queue
            "category_filter": category.upper(),
            "status_filter": status.upper(),
            "search_query": q,
            "tickets": tickets,
            "filler_rows": filler_rows,
            "inspected_ticket": inspected_ticket,
            # Analytics
            "period": period,
            "start_date": s_date,
            "end_date": e_date,
            "selected_year": selected_year,
            "current_year": current_year,
            "period_label": period_label,
            "rec_q": rec_q,
            "rec_status": rec_status.upper(),
            "rec_category": rec_category.upper(),
            "metrics": metrics,
            "db_records": db_records,
            "archived_years": archived_years,
            "archived_year_set": {a["year"] for a in archived_years},
            # Display
            "draft_media": draft_media,
            # Services
            "suggested_prefix": suggested_prefix,
            # General / Audit
            "active_sessions": active_sessions,
            "login_logs": login_logs,
            "audit_logs": audit_logs,
            # Flash alerts
            "status_message": msg,
            "error_message": err,
        },
    )


@router.get("/supervisor/state")
def supervisor_live_state(request: Request) -> Response:
    """Real-time JSON endpoint for Supervisor Counter Monitoring without page reloads."""
    staff = get_current_staff(request)
    if not is_admin(staff):
        return JSONResponse({"error": "Supervisor authorization required"}, status_code=403)

    counters = queue_engine.list_counters_detailed()
    serialized = []
    for c in counters:
        cur = c.get("current_ticket")
        nxt = c.get("up_next_ticket")
        serialized.append(
            {
                "id": c["id"],
                "counter_number": c["counter_number"],
                "label": c["label"],
                "is_configured": c["is_configured"],
                "raw_status": c["status"],
                "display_status": c["display_status"],
                "status_key": c["status_key"],
                "staff_name": c.get("staff_full_name") or "Unassigned",
                "staff_username": c.get("staff_username") or "",
                "staff_is_active": c.get("staff_is_active", False),
                "staff_logged_in": c.get("staff_logged_in", False),
                "current_ticket": display_queue_number(cur["queue_number"]) if cur else "None",
                "current_applicant": cur.get("applicant_name", "") if cur else "",
                "current_service": cur.get("category_name", "") if cur else "",
                "up_next_ticket": display_queue_number(nxt["queue_number"]) if nxt else "---",
                "waiting_count": c["waiting_count"],
                "completed_today_count": c["completed_today_count"],
                "assigned_services": c["assigned_services"],
            }
        )
    return JSONResponse({"counters": serialized, "audit_logs": list_audit_logs(10)})


# ===========================================================================
# SUPERVISOR: COUNTER ACTIVATION, CONFIGURATION & SERVICE ASSIGNMENTS
# ===========================================================================

@router.post("/counters/{counter_id}/toggle-status")
def supervisor_or_staff_toggle_counter(
    request: Request,
    counter_id: int,
    target_status: str = Form(""),
    return_tab: str = Form("supervisor"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)

    admin_flag = is_admin(staff)
    safe_tab = return_tab if (admin_flag and return_tab in VALID_TABS) else "queue"

    if not admin_flag and int(staff.get("assigned_counter_id") or 0) != counter_id:
        return _redirect_admin(tab="queue", err="Administrator role is required to manage other counters.")

    current_list = queue_engine.list_counters_detailed()
    cur = next((c for c in current_list if c["id"] == counter_id), None)
    if cur is None:
        return _redirect_admin(tab=safe_tab, err="Counter not found.")

    desired = target_status.strip().upper()
    if desired not in {"ONLINE", "OFFLINE", "PAUSED"}:
        desired = "OFFLINE" if cur["status"] == "ONLINE" else "ONLINE"

    try:
        updated = queue_engine.set_counter_status(counter_id, desired)
    except ValueError as exc:
        return _redirect_admin(tab=safe_tab, err=str(exc))

    action_code = "ACTIVATE_COUNTER" if updated["status"] == "ONLINE" else "DEACTIVATE_COUNTER"
    log_staff_action(
        staff,
        action_code,
        f"Counter {updated['counter_number']}",
        f"Status={updated['display_status']} ({updated['status']})",
    )
    notify_counters_changed()
    notify_queue_changed()
    return _redirect_admin(
        tab=safe_tab,
        msg=f"Counter {updated['counter_number']} is now {updated['display_status']}.",
    )


@router.post("/counters/add")
async def supervisor_add_counter(request: Request) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to add counters.")

    form = await request.form()
    assigned_codes = [str(v).upper() for v in form.getlist("assigned_codes")]

    try:
        added = queue_engine.add_next_counter(assigned_codes=assigned_codes)
    except ValueError as exc:
        return _redirect_admin(tab="supervisor", err=str(exc))

    log_staff_action(
        staff,
        "ADD_COUNTER",
        f"Counter {added['counter_number']}",
        f"Status={added['display_status']}, Services={len(added['assigned_categories'])}",
    )
    notify_counters_changed()
    notify_queue_changed()
    return _redirect_admin(
        tab="supervisor",
        msg=f"Added Counter {added['counter_number']} ({added['display_status']}).",
    )


@router.post("/counters/{counter_id}/configure")
def supervisor_configure_counter(
    request: Request,
    counter_id: int,
    is_configured: str = Form(""),
    label: str = Form(""),
    return_tab: str = Form("supervisor"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to configure counters.")

    cfg_bool = is_configured == "1"
    safe_tab = return_tab if return_tab in VALID_TABS else "supervisor"
    try:
        updated = queue_engine.update_counter(
            counter_id,
            is_configured=cfg_bool,
            status="ONLINE" if cfg_bool else "OFFLINE",
            label=label or None,
        )
    except ValueError as exc:
        return _redirect_admin(tab=safe_tab, err=str(exc))

    log_staff_action(
        staff,
        "CONFIGURE_COUNTER",
        f"Counter {updated['counter_number']}",
        f"Configured={updated['is_configured']}, Status={updated['display_status']}",
    )
    notify_counters_changed()
    notify_queue_changed()
    state_word = "enabled on TV Monitor" if updated["is_configured"] else "removed from active TV layout"
    return _redirect_admin(tab=safe_tab, msg=f"Counter {updated['counter_number']} {state_word}.")


@router.post("/counters/{counter_id}/update")
async def admin_update_counter(request: Request, counter_id: int) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to reconfigure counters.")

    form = await request.form()
    return_tab = str(form.get("return_tab") or "supervisor")
    if return_tab not in VALID_TABS or return_tab == "assignments":
        return_tab = "supervisor"

    raw_status = str(form.get("status") or "").strip().upper()
    status_arg = raw_status if raw_status in {"ONLINE", "PAUSED", "OFFLINE"} else None
    label = str(form.get("label") or "").strip()
    assigned_codes = [str(v).upper() for v in form.getlist("assigned_codes")]

    try:
        updated = queue_engine.update_counter(
            counter_id,
            is_configured=True,
            status=status_arg,
            assigned_codes=assigned_codes,
            label=label or None,
        )
    except ValueError as exc:
        return _redirect_admin(tab=return_tab, err=str(exc))

    log_staff_action(
        staff,
        "ASSIGN_SERVICES",
        f"Counter {updated['counter_number']}",
        f"Status={updated['display_status']}, Services={','.join(updated['assigned_categories']) or 'None'}",
    )
    notify_counters_changed()
    notify_queue_changed()
    return _redirect_admin(
        tab=return_tab,
        counter_id=counter_id if return_tab == "queue" else "",
        msg=f"Saved Counter {updated['counter_number']} service assignments ({len(updated['assigned_categories'])} service(s)).",
    )


@router.post("/assignments/transfer")
def supervisor_transfer_service(
    request: Request,
    service_code: str = Form(...),
    from_counter_id: int = Form(...),
    to_counter_id: int = Form(...),
    mode: str = Form("move"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to reassign services.")

    keep_on_source = mode.strip().lower() == "share"
    try:
        src, dst = queue_engine.transfer_service_category(
            service_code,
            from_counter_id=from_counter_id,
            to_counter_id=to_counter_id,
            keep_on_source=keep_on_source,
        )
    except ValueError as exc:
        return _redirect_admin(tab="supervisor", err=str(exc))

    verb = "Shared" if keep_on_source else "Transferred"
    log_staff_action(
        staff,
        "TRANSFER_SERVICE",
        service_code.strip().upper(),
        f"{verb} from Counter {src['counter_number']} to Counter {dst['counter_number']}",
    )
    notify_counters_changed()
    notify_queue_changed()
    return _redirect_admin(
        tab="supervisor",
        msg=f"{verb} service from Counter {src['counter_number']} to Counter {dst['counter_number']}.",
    )


# ===========================================================================
# SUPERVISOR: STAFF ACCOUNT MANAGEMENT (1 Supervisor + Max 4 Staff Counters)
# ===========================================================================

def _create_staff_counter_account_impl(
    supervisor: dict[str, Any],
    *,
    username: str,
    full_name: str,
    role: str,
    assigned_counter_id: str,
    password: str,
) -> tuple[bool, str]:
    clean_user = username.strip()
    clean_name = full_name.strip()
    if len(clean_user) < 3 or len(password) < 6:
        return False, "Username must be at least 3 characters and password at least 6 characters."
    if len(clean_name) < 2:
        return False, "Please provide the staff member's full name."

    if role.strip().upper() == "ADMIN":
        return False, "Only 1 Supervisor account is allowed in the system. Staff accounts must use the Counter Staff role."

    if not assigned_counter_id.strip().isdigit():
        return False, "Each Staff Counter account must be assigned to a specific counter (Counter 1–4)."
    cid = int(assigned_counter_id.strip())

    with get_conn() as conn:
        with transaction(conn):
            staff_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM staff_users WHERE role = 'STAFF'"
            ).fetchone()["cnt"]
            if int(staff_cnt) >= MAX_STAFF_ACCOUNTS:
                return False, f"Maximum of {MAX_STAFF_ACCOUNTS} Staff Counter accounts reached."

            crow = conn.execute("SELECT id, counter_number FROM counters WHERE id = ?", (cid,)).fetchone()
            if crow is None:
                return False, "Selected counter does not exist."

            clash = conn.execute(
                "SELECT username FROM staff_users WHERE role = 'STAFF' AND assigned_counter_id = ?",
                (cid,),
            ).fetchone()
            if clash is not None:
                return (
                    False,
                    f"Counter {crow['counter_number']} is already assigned to '{clash['username']}'. Each staff account must correspond to one counter.",
                )

            dup_user = conn.execute(
                "SELECT id FROM staff_users WHERE LOWER(username) = LOWER(?)", (clean_user,)
            ).fetchone()
            if dup_user is not None:
                return False, f"Username '{clean_user}' already exists."

            conn.execute(
                """INSERT INTO staff_users
                       (username, full_name, role, assigned_counter_id, password_hash, is_active, created_at)
                   VALUES (?, ?, 'STAFF', ?, ?, 1, ?)""",
                (clean_user, clean_name, cid, hash_password(password), now_str()),
            )

    log_staff_action(
        supervisor,
        "CREATE_STAFF_ACCOUNT",
        clean_user,
        f"Assigned to Counter {crow['counter_number']} ({clean_name})",
    )
    notify_counters_changed()
    return True, f"Created Staff Counter account '{clean_user}' for Counter {crow['counter_number']}."


def _update_account_impl(
    supervisor: dict[str, Any],
    *,
    user_id: int,
    username: str | None,
    full_name: str,
    role: str,
    assigned_counter_id: str,
    new_password: str,
    is_active: bool,
) -> tuple[bool, str]:
    clean_name = full_name.strip()
    if len(clean_name) < 2:
        return False, "Full name is required."
    if new_password.strip() and len(new_password.strip()) < 6:
        return False, "New password must be at least 6 characters."

    with get_conn() as conn:
        with transaction(conn):
            target = conn.execute("SELECT * FROM staff_users WHERE id = ?", (user_id,)).fetchone()
            if target is None:
                return False, "Account not found."

            next_username = (username or "").strip() or target["username"]
            if len(next_username) < 3:
                return False, "Username must be at least 3 characters."

            dup = conn.execute(
                "SELECT id FROM staff_users WHERE LOWER(username) = LOWER(?) AND id != ?",
                (next_username, user_id),
            ).fetchone()
            if dup is not None:
                return False, f"Username '{next_username}' is already taken."

            if target["role"] == "ADMIN":
                # Supervisor account stays separate from counters and cannot be deactivated or demoted
                if not is_active:
                    return False, "The Supervisor account cannot be deactivated."
                if role.strip().upper() != "ADMIN":
                    return False, "The sole Supervisor account cannot be changed to a Staff role."
                pw_hash = (
                    hash_password(new_password.strip())
                    if new_password.strip()
                    else target["password_hash"]
                )
                conn.execute(
                    """UPDATE staff_users
                       SET username = ?, full_name = ?, assigned_counter_id = NULL, is_active = 1, password_hash = ?
                       WHERE id = ?""",
                    (next_username, clean_name, pw_hash, user_id),
                )
                log_staff_action(supervisor, "UPDATE_SUPERVISOR_PROFILE", next_username, f"Name={clean_name}")
                return True, "Supervisor profile updated."

            # Staff Counter account validation
            if role.strip().upper() == "ADMIN":
                return False, "Only 1 Supervisor account is allowed. Cannot promote Staff account to Supervisor."

            if not assigned_counter_id.strip().isdigit():
                return False, "Each Staff Counter account must remain assigned to one counter (Counter 1–4)."
            cid = int(assigned_counter_id.strip())
            crow = conn.execute("SELECT id, counter_number FROM counters WHERE id = ?", (cid,)).fetchone()
            if crow is None:
                return False, "Selected counter does not exist."

            clash = conn.execute(
                "SELECT username FROM staff_users WHERE role = 'STAFF' AND assigned_counter_id = ? AND id != ?",
                (cid, user_id),
            ).fetchone()
            if clash is not None:
                return (
                    False,
                    f"Counter {crow['counter_number']} is already assigned to '{clash['username']}'.",
                )

            pw_hash = (
                hash_password(new_password.strip())
                if new_password.strip()
                else target["password_hash"]
            )
            prev_cid = target["assigned_counter_id"]
            conn.execute(
                """UPDATE staff_users
                   SET username = ?, full_name = ?, role = 'STAFF', assigned_counter_id = ?,
                       is_active = ?, password_hash = ?
                   WHERE id = ?""",
                (next_username, clean_name, cid, 1 if is_active else 0, pw_hash, user_id),
            )

    if not is_active:
        revoke_all_user_sessions(user_id)
        try:
            queue_engine.set_counter_status(cid, "OFFLINE")
        except ValueError:
            pass
        action_name = "DEACTIVATE_STAFF_ACCOUNT"
    elif not target["is_active"] and is_active:
        action_name = "ACTIVATE_STAFF_ACCOUNT"
    else:
        action_name = "EDIT_STAFF_ACCOUNT"

    if prev_cid and prev_cid != cid and not is_active:
        try:
            queue_engine.set_counter_status(int(prev_cid), "OFFLINE")
        except ValueError:
            pass

    queue_engine.rebalance_waiting_tickets()
    queue_engine.hydrate()
    log_staff_action(
        supervisor,
        action_name,
        next_username,
        f"Counter {crow['counter_number']}, Active={is_active}",
    )
    notify_counters_changed()
    notify_queue_changed()
    return True, f"Updated Staff Counter account '{next_username}' (Counter {crow['counter_number']})."


@router.post("/supervisor/staff/create")
def supervisor_create_staff(
    request: Request,
    username: str = Form(...),
    full_name: str = Form(...),
    assigned_counter_id: str = Form(""),
    password: str = Form(...),
    return_tab: str = Form("supervisor"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to manage staff accounts.")

    safe_tab = return_tab if return_tab in {"supervisor", "general"} else "supervisor"
    ok, message = _create_staff_counter_account_impl(
        staff,
        username=username,
        full_name=full_name,
        role="STAFF",
        assigned_counter_id=assigned_counter_id,
        password=password,
    )
    return _redirect_admin(tab=safe_tab, msg=message if ok else "", err="" if ok else message)


@router.post("/supervisor/staff/{user_id}/update")
def supervisor_update_staff(
    request: Request,
    user_id: int,
    username: str = Form(""),
    full_name: str = Form(...),
    role: str = Form("STAFF"),
    assigned_counter_id: str = Form(""),
    new_password: str = Form(""),
    is_active: str = Form(""),
    return_tab: str = Form("supervisor"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to manage staff accounts.")

    safe_tab = return_tab if return_tab in {"supervisor", "general"} else "supervisor"
    ok, message = _update_account_impl(
        staff,
        user_id=user_id,
        username=username,
        full_name=full_name,
        role=role,
        assigned_counter_id=assigned_counter_id,
        new_password=new_password,
        is_active=bool(is_active),
    )
    return _redirect_admin(tab=safe_tab, msg=message if ok else "", err="" if ok else message)


@router.post("/supervisor/staff/{user_id}/toggle-active")
def supervisor_toggle_staff_active(
    request: Request,
    user_id: int,
    return_tab: str = Form("supervisor"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to manage staff accounts.")

    safe_tab = return_tab if return_tab in {"supervisor", "general"} else "supervisor"
    with get_conn() as conn:
        target = conn.execute("SELECT * FROM staff_users WHERE id = ?", (user_id,)).fetchone()
    if target is None:
        return _redirect_admin(tab=safe_tab, err="Staff account not found.")
    if target["role"] == "ADMIN":
        return _redirect_admin(tab=safe_tab, err="The Supervisor account cannot be deactivated.")

    next_active = not bool(target["is_active"])
    ok, message = _update_account_impl(
        staff,
        user_id=user_id,
        username=target["username"],
        full_name=target["full_name"],
        role="STAFF",
        assigned_counter_id=str(target["assigned_counter_id"] or ""),
        new_password="",
        is_active=next_active,
    )
    if ok and next_active and target["assigned_counter_id"]:
        try:
            queue_engine.set_counter_status(int(target["assigned_counter_id"]), "ONLINE")
            notify_counters_changed()
            notify_queue_changed()
        except ValueError:
            pass
    return _redirect_admin(tab=safe_tab, msg=message if ok else "", err="" if ok else message)


@router.post("/supervisor/staff/{user_id}/delete")
def supervisor_delete_staff(
    request: Request,
    user_id: int,
    return_tab: str = Form("supervisor"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to delete staff accounts.")

    safe_tab = return_tab if return_tab in {"supervisor", "general"} else "supervisor"
    with get_conn() as conn:
        target = conn.execute("SELECT * FROM staff_users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            return _redirect_admin(tab=safe_tab, err="Account not found.")
        if target["role"] == "ADMIN":
            return _redirect_admin(tab=safe_tab, err="The Supervisor account cannot be deleted.")
        revoke_all_user_sessions(user_id)
        conn.execute("DELETE FROM staff_users WHERE id = ?", (user_id,))

    queue_engine.hydrate()
    log_staff_action(staff, "DELETE_STAFF_ACCOUNT", target["username"], f"Removed staff account ({target['full_name']})")
    notify_counters_changed()
    return _redirect_admin(tab=safe_tab, msg=f"Removed staff account '{target['username']}'.")


# ===========================================================================
# QUEUE & COUNTER STAFF ACTIONS
# ===========================================================================

@router.post("/call-next")
def admin_call_next(
    request: Request,
    background_tasks: BackgroundTasks,
    counter_id: int = Form(0),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)

    if is_admin(staff):
        effective_cid = counter_id or 1
    else:
        effective_cid = int(staff.get("assigned_counter_id") or 0)
        if not effective_cid:
            return _redirect_admin(tab="queue", err="Your staff account has no assigned counter.")

    try:
        result = queue_engine.call_next(effective_cid, staff_id=staff["id"])
    except ValueError as exc:
        return _redirect_admin(
            tab="queue",
            category=category_filter,
            status=status_filter,
            counter_id=effective_cid,
            err=str(exc),
        )

    if result is None:
        return _redirect_admin(
            tab="queue",
            category=category_filter,
            status=status_filter,
            counter_id=effective_cid,
            msg="No waiting applicants assigned to your counter.",
        )

    ticket, counter, category = result
    background_tasks.add_task(notification_service.notify_ticket_called, ticket, counter, category)
    notification_service.log_popup(ticket["id"], ticket["queue_number"], counter["label"])
    log_staff_action(staff, "CALL_NEXT", ticket["queue_number"], f"Called to Counter {counter['counter_number']}")
    notify_ticket_called(ticket, counter["label"], counter_number=counter["counter_number"])
    notify_queue_changed()
    notify_counters_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=effective_cid,
        msg=f"Called {display_queue_number(ticket['queue_number'])} to Counter {counter['counter_number']}.",
    )


@router.post("/tickets/{queue_number}/serve")
def admin_start_serving_ticket(
    request: Request,
    queue_number: str,
    counter_id: int = Form(1),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    try:
        eff_cid = _assert_staff_owns_ticket_or_supervisor(staff, queue_number)
        use_cid = counter_id if is_admin(staff) else eff_cid
        ticket, counter = queue_engine.update_status(
            queue_number, "SERVING", counter_id=use_cid, staff_id=staff["id"]
        )
    except (LookupError, ValueError, PermissionError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    cnum = counter.get("counter_number") or ""
    log_staff_action(staff, "START_SERVING", ticket["queue_number"], f"Serving at Counter {cnum}")
    notify_queue_changed()
    notify_counters_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=use_cid,
        msg=f"Now serving {display_queue_number(ticket['queue_number'])}.",
    )


@router.post("/tickets/{queue_number}/recall")
def admin_recall_ticket(
    request: Request,
    queue_number: str,
    counter_id: int = Form(1),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    try:
        eff_cid = _assert_staff_owns_ticket_or_supervisor(staff, queue_number)
        use_cid = counter_id if is_admin(staff) else eff_cid
        ticket, counter = queue_engine.update_status(
            queue_number, "CALLED", counter_id=use_cid if not is_admin(staff) else None, staff_id=staff["id"]
        )
    except (LookupError, ValueError, PermissionError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    cnum = counter.get("counter_number")
    counter_label = f"Counter {cnum}" if cnum else (counter.get("label") or "Assigned Counter")
    notification_service.log_popup(ticket["id"], ticket["queue_number"], counter_label)
    log_staff_action(staff, "RECALL", ticket["queue_number"], f"Recalled at {counter_label}")
    notify_ticket_called(
        ticket,
        counter_label,
        message=f"Recall: {display_queue_number(ticket['queue_number'])}, please proceed to {counter_label}.",
        counter_number=cnum,
    )
    notify_queue_changed()
    notify_counters_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=use_cid,
        msg=f"Recalled {display_queue_number(ticket['queue_number'])}.",
    )


@router.post("/tickets/{queue_number}/transfer")
def admin_transfer_ticket(
    request: Request,
    queue_number: str,
    target_counter_id: int = Form(...),
    counter_id: int = Form(1),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to transfer tickets between counters.")
    try:
        ticket, counter = queue_engine.update_status(
            queue_number, "CALLED", counter_id=target_counter_id, staff_id=staff["id"]
        )
    except (LookupError, ValueError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    cnum = counter.get("counter_number") or target_counter_id
    counter_label = counter.get("label") or f"Counter {cnum}"
    log_staff_action(staff, "TRANSFER", ticket["queue_number"], f"Transferred to Counter {cnum}")
    notify_ticket_called(
        ticket,
        counter_label,
        message=f"Transferred: {display_queue_number(ticket['queue_number'])}, please proceed to Counter {cnum}.",
        counter_number=cnum,
    )
    notify_queue_changed()
    notify_counters_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
        msg=f"Transferred {display_queue_number(ticket['queue_number'])} to Counter {cnum}.",
    )


@router.post("/tickets/{queue_number}/skip")
def admin_skip_ticket(
    request: Request,
    queue_number: str,
    counter_id: int = Form(1),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    try:
        eff_cid = _assert_staff_owns_ticket_or_supervisor(staff, queue_number)
        use_cid = counter_id if is_admin(staff) else eff_cid
        ticket, _ = queue_engine.update_status(queue_number, "SKIPPED", staff_id=staff["id"])
    except (LookupError, ValueError, PermissionError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    log_staff_action(staff, "SKIP", ticket["queue_number"], "Marked as skipped / no-show")
    notify_queue_changed()
    notify_counters_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=use_cid,
        msg=f"Marked {display_queue_number(ticket['queue_number'])} as Skipped.",
    )


@router.post("/tickets/{queue_number}/complete")
def admin_complete_ticket(
    request: Request,
    queue_number: str,
    counter_id: int = Form(1),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    try:
        eff_cid = _assert_staff_owns_ticket_or_supervisor(staff, queue_number)
        use_cid = counter_id if is_admin(staff) else eff_cid
        ticket, _ = queue_engine.update_status(queue_number, "COMPLETED", staff_id=staff["id"])
    except (LookupError, ValueError, PermissionError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    secs = ticket.get("processing_seconds")
    dur_note = f"Processing time recorded: {secs}s" if secs is not None else "Completed"
    log_staff_action(staff, "MARK_DONE", ticket["queue_number"], dur_note)
    notify_queue_changed()
    notify_counters_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=use_cid,
        msg=f"Marked {display_queue_number(ticket['queue_number'])} as Done.",
    )


@router.post("/tickets/{queue_number}/void")
def admin_void_ticket(
    request: Request,
    queue_number: str,
    cancel_reason: str = Form(""),
    counter_id: int = Form(1),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if len(cancel_reason.strip()) < 3:
        return _redirect_admin(
            tab="queue",
            category=category_filter,
            status=status_filter,
            counter_id=counter_id,
            err="A reason is required when cancelling/voiding a ticket.",
        )

    try:
        eff_cid = _assert_staff_owns_ticket_or_supervisor(staff, queue_number)
        use_cid = counter_id if is_admin(staff) else eff_cid
        ticket, _ = queue_engine.update_status(
            queue_number,
            "CANCELLED",
            staff_id=staff["id"],
            cancel_reason=cancel_reason.strip(),
        )
    except (LookupError, ValueError, PermissionError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    log_staff_action(
        staff, "VOID_TICKET", ticket["queue_number"], f"Reason: {cancel_reason.strip()}"
    )
    notify_queue_changed()
    notify_counters_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=use_cid,
        msg=f"Voided {display_queue_number(ticket['queue_number'])}.",
    )


@router.post("/undo")
def admin_undo_action(
    request: Request,
    counter_id: int = Form(1),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Administrator role is required to undo global queue actions.")
    undone = queue_engine.undo_last_action()
    notify_queue_changed()
    notify_counters_changed()
    if undone is None:
        return _redirect_admin(
            tab="queue", category=category_filter, status=status_filter, counter_id=counter_id, msg="Nothing to undo."
        )
    log_staff_action(
        staff, "UNDO", undone["queue_number"], f"Restored to {undone['previous_status']}"
    )
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
        msg=f"Reverted {display_queue_number(undone['queue_number'])} to {undone['previous_status']}.",
    )


# ===========================================================================
# ANALYTICS, EXPORTS (CSV / XLSX / PDF) & ANNUAL ARCHIVING
# ===========================================================================

@router.get("/export")
def admin_export_dole_report(
    request: Request,
    format: str = "xlsx",
    period: str = "all",
    start_date: str = "",
    end_date: str = "",
    year: int = 0,
    rec_q: str = "",
    rec_status: str = "ALL",
    rec_category: str = "ALL",
) -> Response:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)

    s_date, e_date, period_label = resolve_date_range(
        period=period, start_date=start_date, end_date=end_date, year=year or None
    )
    raw = fetch_tickets_df(
        start_date=s_date,
        end_date=e_date,
        search=rec_q,
        status_filter=rec_status,
        category_filter=rec_category,
    )
    cleaned = clean_tickets_df(raw)
    fmt = format.lower()
    export_access_type = (
        "EXPORT_CSV" if fmt == "csv" else ("EXPORT_PDF" if fmt == "pdf" else "EXPORT_XLSX")
    )
    log_pii_access(
        staff,
        export_access_type,
        ip_address=(request.client.host if request.client else "") or "127.0.0.1",
    )
    log_staff_action(staff, "EXPORT_REPORT", fmt.upper(), f"Period={period_label}, Rows={cleaned.height}")

    if fmt == "csv":
        return Response(
            content=generate_dole_csv_bytes(cleaned),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="serbisyoq_report.csv"'},
        )
    if fmt == "pdf":
        metrics = compute_operational_metrics(cleaned)
        return Response(
            content=generate_dole_pdf_bytes(cleaned, metrics, period_label=period_label),
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="serbisyoq_report.pdf"'},
        )
    return Response(
        content=generate_dole_excel_bytes(cleaned),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="serbisyoq_report.xlsx"'},
    )


@router.post("/archive-year")
def admin_archive_year_route(
    request: Request,
    year: int = Form(...),
    notes: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="analytics", err="Administrator role required for Annual Archiving.")

    current_yr = date.today().year
    if year >= current_yr:
        return _redirect_admin(
            tab="analytics",
            err=f"Only completed past years (< {current_yr}) can be locked as read-only archives.",
        )

    archive_year(year, staff["full_name"] or staff["username"], notes=notes)
    log_staff_action(staff, "ARCHIVE_YEAR", str(year), f"Locked year {year} as read-only archive")
    return _redirect_admin(
        tab="analytics",
        msg=f"Year {year} has been locked as a non-destructive Read-Only Archive.",
    )


# ===========================================================================
# LIVE DISPLAY SETTINGS (DRAFT ISOLATION -> PREVIEW -> PUBLISH)
# ===========================================================================

def _mark_display_draft_dirty(conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE monitor_settings SET has_unpublished_changes = 1, updated_at = ? WHERE id = 1",
        (now_str(),),
    )


@router.post("/display/draft-settings")
def admin_save_display_draft(
    request: Request,
    draft_announcement: str = Form(...),
    draft_slide_seconds: int = Form(8),
    draft_transition_effect: str = Form("cascade"),
    draft_panel_count: int = Form(4),
    draft_chime_style: str = Form("chime"),
    draft_voice_enabled: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    duration = max(3, min(120, int(draft_slide_seconds or 8)))
    effect = "fade" if draft_transition_effect == "fade" else "cascade"
    panels = max(1, min(4, int(draft_panel_count or 4)))
    chime = draft_chime_style if draft_chime_style in {"chime", "airport", "none"} else "chime"
    voice = 1 if draft_voice_enabled else 0

    with get_conn() as conn:
        conn.execute(
            """UPDATE monitor_settings
               SET draft_announcement = ?,
                   draft_slide_seconds = ?,
                   draft_transition_effect = ?,
                   draft_panel_count = ?,
                   draft_chime_style = ?,
                   draft_voice_enabled = ?,
                   has_unpublished_changes = 1,
                   updated_at = ?
               WHERE id = 1""",
            (draft_announcement.strip(), duration, effect, panels, chime, voice, now_str()),
        )
    log_staff_action(
        staff,
        "SAVE_TV_DRAFT",
        "monitor_settings",
        f"Effect={effect}, Panels={panels}, Chime={chime}, Voice={bool(voice)}",
    )
    return _redirect_admin(
        tab="display",
        msg="Draft TV settings saved! Inspect the Live Preview below, then click 'Publish to TV' to push live.",
    )


@router.post("/display/media/upload")
async def admin_upload_display_media(
    request: Request,
    title: str = Form(""),
    duration_seconds: int = Form(8),
    schedule_start: str = Form(""),
    schedule_end: str = Form(""),
    file: UploadFile = File(...),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    ext = Path(file.filename or "").suffix.lower()
    if ext in ALLOWED_IMAGE_EXTS:
        media_type = "image"
    elif ext in ALLOWED_VIDEO_EXTS:
        media_type = "video"
    else:
        return _redirect_admin(
            tab="display",
            err="Unsupported file format. Upload JPG, PNG, WebP, GIF, MP4, WebM, or OGG.",
        )

    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        return _redirect_admin(tab="display", err=f"File exceeds {settings.max_upload_mb} MB limit.")

    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^A-Za-z0-9_-]", "_", Path(file.filename or "media").stem)[:40]
    stored_name = f"{int(time.time() * 1000)}_{safe_stem}{ext}"
    (settings.uploads_dir / stored_name).write_bytes(data)

    url = f"/static/uploads/{stored_name}"
    display_title = (title.strip() or file.filename or "Monitor Media")[:150]
    dur = max(3, min(300, int(duration_seconds or 8)))

    with get_conn() as conn:
        next_order = conn.execute(
            "SELECT COALESCE(MAX(display_order), 0) + 1 AS ord FROM monitor_media"
        ).fetchone()["ord"]
        conn.execute(
            """INSERT INTO monitor_media
                   (title, media_type, url, duration_seconds, schedule_start, schedule_end,
                    display_order, is_active, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (display_title, media_type, url, dur, schedule_start.strip(), schedule_end.strip(), next_order, now_str()),
        )
        _mark_display_draft_dirty(conn)

    log_staff_action(staff, "UPLOAD_TV_MEDIA", display_title, f"Added to draft playlist ({media_type})")
    return _redirect_admin(
        tab="display",
        msg=f"Added '{display_title}' to Draft Playlist. Preview below and Publish when ready.",
    )


@router.post("/display/media/url")
def admin_add_display_media_url(
    request: Request,
    title: str = Form(...),
    media_type: str = Form("image"),
    url: str = Form(...),
    duration_seconds: int = Form(8),
    schedule_start: str = Form(""),
    schedule_end: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    clean_url = url.strip()
    if not clean_url.startswith(("http://", "https://", "/")):
        return _redirect_admin(tab="display", err="Enter a valid http(s) media URL.")

    mtype = "video" if media_type == "video" else "image"
    dur = max(3, min(300, int(duration_seconds or 8)))
    with get_conn() as conn:
        next_order = conn.execute(
            "SELECT COALESCE(MAX(display_order), 0) + 1 AS ord FROM monitor_media"
        ).fetchone()["ord"]
        conn.execute(
            """INSERT INTO monitor_media
                   (title, media_type, url, duration_seconds, schedule_start, schedule_end,
                    display_order, is_active, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (title.strip()[:150], mtype, clean_url, dur, schedule_start.strip(), schedule_end.strip(), next_order, now_str()),
        )
        _mark_display_draft_dirty(conn)

    log_staff_action(staff, "ADD_TV_URL", title.strip(), clean_url)
    return _redirect_admin(tab="display", msg="External URL added to Draft Playlist.")


@router.post("/display/media/{media_id}/update")
def admin_update_playlist_item(
    request: Request,
    media_id: int,
    display_order: int = Form(0),
    duration_seconds: int = Form(8),
    schedule_start: str = Form(""),
    schedule_end: str = Form(""),
    is_active: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    dur = max(3, min(300, int(duration_seconds or 8)))
    with get_conn() as conn:
        conn.execute(
            """UPDATE monitor_media
               SET display_order = ?, duration_seconds = ?, schedule_start = ?,
                   schedule_end = ?, is_active = ?
               WHERE id = ?""",
            (int(display_order), dur, schedule_start.strip(), schedule_end.strip(), 1 if is_active else 0, media_id),
        )
        _mark_display_draft_dirty(conn)

    return _redirect_admin(tab="display", msg="Playlist item updated in Draft.")


@router.post("/display/media/{media_id}/delete")
def admin_delete_display_media(request: Request, media_id: int) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)
    with get_conn() as conn:
        row = conn.execute("SELECT title, url FROM monitor_media WHERE id = ?", (media_id,)).fetchone()
        conn.execute("DELETE FROM monitor_media WHERE id = ?", (media_id,))
        _mark_display_draft_dirty(conn)

    if row and str(row["url"]).startswith("/static/uploads/"):
        file_path = settings.uploads_dir / Path(str(row["url"])).name
        if file_path.exists():
            file_path.unlink(missing_ok=True)
    log_staff_action(staff, "DELETE_TV_MEDIA", row["title"] if row else str(media_id), "Removed from draft")
    return _redirect_admin(tab="display", msg="Media removed from Draft Playlist.")


@router.post("/display/publish")
def admin_publish_display_to_tv(request: Request) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    publisher = staff.get("full_name") or staff.get("username") or "Supervisor"
    queue_engine.publish_monitor_draft(published_by=publisher)
    log_staff_action(staff, "PUBLISH_TV_DISPLAY", "monitor", "Published draft display settings & playlist to TV")
    notify_monitor_reload()
    return _redirect_admin(tab="display", msg="Published! Live TV Monitor has been updated.")


# ===========================================================================
# SERVICE CATEGORIES MANAGEMENT (SEQUENTIAL PREFIXES, DELETE GUARD)
# ===========================================================================

@router.post("/services/create")
def admin_create_service(
    request: Request,
    code: str = Form(""),
    name: str = Form(...),
    description: str = Form(""),
    processing_minutes: int = Form(30),
    processing_time_label: str = Form(""),
    required_docs_text: str = Form(""),
    show_on_monitor: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    clean_code = re.sub(r"[^A-Za-z0-9]", "", code).upper()[:5] or queue_engine.suggest_next_prefix()
    if len(name.strip()) < 2:
        return _redirect_admin(tab="services", err="Please enter a valid service name.")

    mins = max(1, min(1440, int(processing_minutes or 30)))
    label = processing_time_label.strip() or _format_duration_label(mins)
    docs = [line.strip() for line in required_docs_text.splitlines() if line.strip()] or [
        "Any valid government-issued ID (1 photocopy)"
    ]

    try:
        with get_conn() as conn:
            conn.execute(
                """INSERT INTO service_categories
                       (code, name, description, processing_minutes, processing_time_label,
                        required_docs, show_on_monitor, is_active, sort_order)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 1, 50)""",
                (
                    clean_code,
                    name.strip(),
                    description.strip(),
                    mins,
                    label,
                    json.dumps(docs),
                    1 if show_on_monitor else 0,
                ),
            )
    except sqlite3.IntegrityError:
        return _redirect_admin(tab="services", err=f"Ticket prefix '{clean_code}' already exists.")

    queue_engine.hydrate()
    log_staff_action(staff, "CREATE_SERVICE", clean_code, name.strip())
    notify_counters_changed()
    return _redirect_admin(
        tab="services",
        msg=f"Created service '{name.strip()}'. Assign it to an active counter in Service Assignment to show on the portal.",
    )


@router.post("/services/{cat_id}/edit")
def admin_edit_service(
    request: Request,
    cat_id: int,
    name: str = Form(...),
    description: str = Form(""),
    processing_minutes: int = Form(30),
    processing_time_label: str = Form(""),
    required_docs_text: str = Form(""),
    show_on_monitor: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    mins = max(1, min(1440, int(processing_minutes or 30)))
    label = processing_time_label.strip() or _format_duration_label(mins)
    docs = [line.strip() for line in required_docs_text.splitlines() if line.strip()] or [
        "Any valid government-issued ID (1 photocopy)"
    ]
    with get_conn() as conn:
        conn.execute(
            """UPDATE service_categories
               SET name = ?, description = ?, processing_minutes = ?, processing_time_label = ?,
                   required_docs = ?, show_on_monitor = ?
               WHERE id = ?""",
            (name.strip(), description.strip(), mins, label, json.dumps(docs), 1 if show_on_monitor else 0, cat_id),
        )
    queue_engine.hydrate()
    log_staff_action(staff, "EDIT_SERVICE", f"id:{cat_id}", name.strip())
    notify_counters_changed()
    return _redirect_admin(tab="services", msg=f"Updated service '{name.strip()}'.")


@router.post("/services/{cat_id}/toggle")
def admin_toggle_service(request: Request, cat_id: int, field: str = Form(...)) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)
    if field not in {"is_active", "show_on_monitor"}:
        return _redirect_admin(tab="services", err="Invalid toggle field.")

    with get_conn() as conn:
        conn.execute(
            f"UPDATE service_categories SET {field} = CASE WHEN {field} = 1 THEN 0 ELSE 1 END WHERE id = ?",  # noqa: S608
            (cat_id,),
        )
    queue_engine.hydrate()
    log_staff_action(staff, "TOGGLE_SERVICE", f"id:{cat_id}", f"Toggled {field}")
    notify_counters_changed()
    notify_queue_changed()
    return _redirect_admin(tab="services", msg="Service status updated.")


@router.post("/services/{cat_id}/delete")
def admin_delete_service(request: Request, cat_id: int) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    with get_conn() as conn:
        cat_row = conn.execute("SELECT code, name FROM service_categories WHERE id = ?", (cat_id,)).fetchone()
        if cat_row is None:
            return _redirect_admin(tab="services", err="Service category not found.")

        used = conn.execute(
            "SELECT COUNT(*) AS cnt FROM queue_tickets WHERE category_id = ?", (cat_id,)
        ).fetchone()
        if used and int(used["cnt"]) > 0:
            return _redirect_admin(
                tab="services",
                err=f"Cannot delete '{cat_row['name']}' because it has {used['cnt']} historical transaction record(s). Deactivate it instead.",
            )

        # Remove code from any counter's assigned_categories JSON
        code_up = cat_row["code"].upper()
        for crow in conn.execute("SELECT id, assigned_categories, default_category_code FROM counters").fetchall():
            try:
                cur_codes = [str(x).upper() for x in json.loads(crow["assigned_categories"] or "[]")]
            except json.JSONDecodeError:
                cur_codes = []
            if code_up in cur_codes:
                next_codes = [c for c in cur_codes if c != code_up]
                conn.execute(
                    "UPDATE counters SET assigned_categories = ?, default_category_code = ? WHERE id = ?",
                    (json.dumps(next_codes), next_codes[0] if next_codes else None, crow["id"]),
                )
        conn.execute("DELETE FROM service_categories WHERE id = ?", (cat_id,))

    queue_engine.hydrate()
    log_staff_action(staff, "DELETE_SERVICE", cat_row["code"], cat_row["name"])
    notify_counters_changed()
    return _redirect_admin(tab="services", msg=f"Deleted unused service '{cat_row['name']}'.")


# ===========================================================================
# GENERAL SETTINGS (APPEARANCE, PREFERENCES, SESSIONS & LEGACY USER ROUTES)
# ===========================================================================

@router.post("/general/preferences")
def admin_save_preferences(
    request: Request,
    appearance: str | None = Form(None),
    timezone: str = Form("Asia/Manila"),
    date_format: str = Form("YYYY-MM-DD"),
    sound_enabled: str = Form(""),
    default_admin_page: str = Form("supervisor"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    effective_appearance = appearance or get_system_preferences().get("appearance", "light")
    update_system_preferences(
        appearance=effective_appearance,
        timezone=timezone,
        date_format=date_format,
        sound_enabled=bool(sound_enabled),
        default_admin_page=default_admin_page,
    )
    log_staff_action(
        staff,
        "UPDATE_PREFERENCES",
        "system_preferences",
        f"TZ={timezone}, DateFormat={date_format}, DefaultPage={default_admin_page}",
    )
    return _redirect_admin(tab="general", msg="System preferences saved.")


@router.post("/general/users/create")
def admin_create_staff_user(
    request: Request,
    username: str = Form(...),
    full_name: str = Form(...),
    role: str = Form("STAFF"),
    assigned_counter_id: str = Form(""),
    password: str = Form(...),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    ok, message = _create_staff_counter_account_impl(
        staff,
        username=username,
        full_name=full_name,
        role=role,
        assigned_counter_id=assigned_counter_id,
        password=password,
    )
    return _redirect_admin(tab="general", msg=message if ok else "", err="" if ok else message)


@router.post("/general/users/{user_id}/update")
def admin_update_staff_user(
    request: Request,
    user_id: int,
    username: str = Form(""),
    full_name: str = Form(...),
    role: str = Form("STAFF"),
    assigned_counter_id: str = Form(""),
    new_password: str = Form(""),
    is_active: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    ok, message = _update_account_impl(
        staff,
        user_id=user_id,
        username=username,
        full_name=full_name,
        role=role,
        assigned_counter_id=assigned_counter_id,
        new_password=new_password,
        is_active=bool(is_active),
    )
    return _redirect_admin(tab="general", msg=message if ok else "", err="" if ok else message)


@router.post("/general/sessions/revoke")
def admin_revoke_session_route(
    request: Request,
    session_token: str = Form(...),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    with get_conn() as conn:
        srow = conn.execute(
            """SELECT ss.staff_id, su.role, su.assigned_counter_id, su.username
               FROM staff_sessions ss
               JOIN staff_users su ON su.id = ss.staff_id
               WHERE ss.session_token = ?""",
            (session_token,),
        ).fetchone()

    revoke_session(session_token)
    if srow and srow["role"] == "STAFF" and srow["assigned_counter_id"]:
        if count_active_sessions_for_user(int(srow["staff_id"])) == 0:
            try:
                queue_engine.set_counter_status(int(srow["assigned_counter_id"]), "OFFLINE")
            except ValueError:
                pass

    log_staff_action(staff, "REVOKE_SESSION", session_token[:10], "Session terminated")
    notify_counters_changed()
    notify_queue_changed()
    return _redirect_admin(tab="general", msg="Session revoked.")
