"""
SerbisyoQ Admin Dashboard (/admin) — Central Control Panel for PESO Operations:
  1. Queue Management      (?tab=queue)
  2. Analytics & Reports   (?tab=analytics)
  3. Live Display Settings (?tab=display)
  4. Application Settings  (?tab=services)
  5. General Settings      (?tab=general)
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.auth import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    authenticate_staff,
    create_staff_session,
    get_current_staff,
    is_admin,
    list_active_sessions,
    list_login_history,
    record_login_attempt,
    revoke_session,
)
from app.config import settings
from app.db import get_conn, get_db, hash_password, rows_to_dicts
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
    is_year_archived,
    list_archived_years,
    list_audit_logs,
    log_staff_action,
    update_system_preferences,
)
from app.services.notifications import notification_service
from app.services.pdf_export import generate_dole_pdf_bytes
from app.services.queue_engine import queue_engine
from app.services.realtime import notify_monitor_reload, notify_queue_changed, notify_ticket_called
from app.templating import templates
from app.utils import display_queue_number, now_str

router = APIRouter(prefix="/admin")

VALID_TABS = {"queue", "analytics", "display", "services", "general"}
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


# ---------------------------------------------------------------------------
# Login / Logout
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
                "error": "Invalid username or password.",
                "next_url": safe_next,
                "default_username": username,
            },
        )

    record_login_attempt(user["username"], user["id"], True, request)
    cookie_val = create_staff_session(user, request)
    log_staff_action(user, "LOGIN", f"user:{user['username']}", f"Role={user['role']}")

    prefs = get_system_preferences()
    default_tab = prefs.get("default_admin_page", "queue")
    if user["role"] != "ADMIN" and default_tab not in {"queue", "analytics"}:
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
        log_staff_action(staff, "LOGOUT", f"user:{staff['username']}", "Signed out")
    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


# ---------------------------------------------------------------------------
# Main Dashboard Dispatcher (5 Modules)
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
    active_tab = tab if tab in VALID_TABS else prefs.get("default_admin_page", "queue")

    # Role guard: PESO Staff focuses on Queue Management & Analytics viewing
    if not is_admin(staff) and active_tab in {"display", "services", "general"}:
        active_tab = "queue"
        err = err or "Administrator role is required to access settings modules."

    snapshot = queue_engine.get_monitor_snapshot(preview_draft=True)
    counters = snapshot["counters"]
    default_cid = staff.get("assigned_counter_id") or (counters[0]["id"] if counters else 1)
    selected_counter_id = counter_id or default_cid

    all_categories = queue_engine.list_all_categories()

    # Module A context
    tickets: list[dict] = []
    filler_rows = 0
    inspected_ticket = None
    if active_tab == "queue":
        tickets = queue_engine.search_tickets(q, category, status)
        filler_rows = max(0, 4 - len(tickets))
        if detail_ticket.strip():
            inspected_ticket = queue_engine.get_ticket_details(detail_ticket.strip())

    # Module B context (Analytics & Reports)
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

    # Module C context (Live Display Draft Playlist)
    draft_media: list[dict] = []
    if active_tab == "display":
        with get_conn() as conn:
            mrows = conn.execute(
                "SELECT * FROM monitor_media ORDER BY display_order ASC, id ASC"
            ).fetchall()
            draft_media = rows_to_dicts(mrows)

    # Module D context (Application Settings)
    suggested_prefix = queue_engine.suggest_next_prefix() if active_tab == "services" else "A"

    # Module E context (General Settings, Users, Sessions, Audit Logs)
    staff_accounts: list[dict] = []
    active_sessions: list[dict] = []
    login_logs: list[dict] = []
    audit_logs: list[dict] = []
    if active_tab == "general":
        with get_conn() as conn:
            urows = conn.execute(
                """SELECT su.id, su.username, su.full_name, su.role, su.assigned_counter_id,
                          su.is_active, su.created_at, c.label AS counter_label
                   FROM staff_users su
                   LEFT JOIN counters c ON c.id = su.assigned_counter_id
                   ORDER BY su.id ASC"""
            ).fetchall()
            staff_accounts = rows_to_dicts(urows)
        active_sessions = list_active_sessions()
        login_logs = list_login_history(30)
        audit_logs = list_audit_logs(50)

    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "staff": staff,
            "is_admin_user": is_admin(staff),
            "prefs": prefs,
            "active_tab": active_tab,
            "snapshot": snapshot,
            "counters": counters,
            "selected_counter_id": selected_counter_id,
            "all_categories": all_categories,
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
            # General
            "staff_accounts": staff_accounts,
            "active_sessions": active_sessions,
            "login_logs": login_logs,
            "audit_logs": audit_logs,
            # Flash alerts
            "status_message": msg,
            "error_message": err,
        },
    )


# ===========================================================================
# MODULE A: COUNTER & QUEUE MANAGEMENT
# ===========================================================================

@router.post("/counters/{counter_id}/update")
async def admin_update_counter(request: Request, counter_id: int) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)
    if not is_admin(staff):
        return _redirect_admin(tab="queue", err="Only Administrators can reconfigure counters.")

    form = await request.form()
    status = str(form.get("status") or "ONLINE").upper()
    label = str(form.get("label") or "").strip()
    assigned_codes = [str(v).upper() for v in form.getlist("assigned_codes")]

    updated = queue_engine.update_counter(
        counter_id, status=status, assigned_codes=assigned_codes, label=label
    )
    log_staff_action(
        staff,
        "COUNTER_UPDATE",
        f"Counter {updated['counter_number']}",
        f"Status={updated['status']}, Services={','.join(updated['assigned_categories']) or 'None'}",
    )
    notify_queue_changed()
    notify_monitor_reload()
    return _redirect_admin(
        tab="queue",
        counter_id=counter_id,
        msg=f"Updated {updated['label']} ({updated['status']}).",
    )


@router.post("/call-next")
def admin_call_next(
    request: Request,
    background_tasks: BackgroundTasks,
    counter_id: int = Form(...),
    category_filter: str = Form("ALL"),
    status_filter: str = Form("ACTIVE"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login", status_code=302)

    try:
        result = queue_engine.call_next(counter_id, staff_id=staff["id"])
    except ValueError as exc:
        return _redirect_admin(
            tab="queue", category=category_filter, status=status_filter, counter_id=counter_id, err=str(exc)
        )

    if result is None:
        return _redirect_admin(
            tab="queue",
            category=category_filter,
            status=status_filter,
            counter_id=counter_id,
            msg="No waiting applicants in queue.",
        )

    ticket, counter, category = result
    background_tasks.add_task(notification_service.notify_ticket_called, ticket, counter, category)
    notification_service.log_popup(ticket["id"], ticket["queue_number"], counter["label"])
    log_staff_action(staff, "CALL_NEXT", ticket["queue_number"], f"Called to {counter['label']}")
    notify_ticket_called(ticket, counter["label"])
    notify_queue_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
        msg=f"Called {display_queue_number(ticket['queue_number'])} to {counter['label']}.",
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
        ticket, counter = queue_engine.update_status(queue_number, "CALLED", staff_id=staff["id"])
    except (LookupError, ValueError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    counter_label = counter.get("label") or "Assigned Counter"
    notification_service.log_popup(ticket["id"], ticket["queue_number"], counter_label)
    log_staff_action(staff, "RECALL", ticket["queue_number"], f"Recalled at {counter_label}")
    notify_ticket_called(
        ticket,
        counter_label,
        message=f"Recall: {display_queue_number(ticket['queue_number'])}, please proceed to {counter_label}.",
    )
    notify_queue_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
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
    try:
        ticket, counter = queue_engine.update_status(
            queue_number, "CALLED", counter_id=target_counter_id, staff_id=staff["id"]
        )
    except (LookupError, ValueError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    counter_label = counter.get("label") or f"Counter {target_counter_id}"
    log_staff_action(staff, "TRANSFER", ticket["queue_number"], f"Transferred to {counter_label}")
    notify_ticket_called(
        ticket,
        counter_label,
        message=f"Transferred: {display_queue_number(ticket['queue_number'])}, please proceed to {counter_label}.",
    )
    notify_queue_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
        msg=f"Transferred {display_queue_number(ticket['queue_number'])} to {counter_label}.",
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
        ticket, _ = queue_engine.update_status(queue_number, "SKIPPED", staff_id=staff["id"])
    except (LookupError, ValueError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    log_staff_action(staff, "SKIP", ticket["queue_number"], "Marked as skipped / no-show")
    notify_queue_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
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
        ticket, _ = queue_engine.update_status(queue_number, "COMPLETED", staff_id=staff["id"])
    except (LookupError, ValueError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    secs = ticket.get("processing_seconds")
    dur_note = f"Processing time recorded: {secs}s" if secs is not None else "Completed"
    log_staff_action(staff, "MARK_DONE", ticket["queue_number"], dur_note)
    notify_queue_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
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
        ticket, _ = queue_engine.update_status(
            queue_number,
            "CANCELLED",
            staff_id=staff["id"],
            cancel_reason=cancel_reason.strip(),
        )
    except (LookupError, ValueError) as exc:
        return _redirect_admin(tab="queue", err=str(exc))

    log_staff_action(
        staff, "VOID_TICKET", ticket["queue_number"], f"Reason: {cancel_reason.strip()}"
    )
    notify_queue_changed()
    return _redirect_admin(
        tab="queue",
        category=category_filter,
        status=status_filter,
        counter_id=counter_id,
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
    undone = queue_engine.undo_last_action()
    notify_queue_changed()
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
# MODULE B: ANALYTICS, EXPORTS (CSV / XLSX / PDF) & ANNUAL ARCHIVING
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
# MODULE C: LIVE DISPLAY SETTINGS (DRAFT ISOLATION -> PREVIEW -> PUBLISH)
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
    panels = max(1, min(8, int(draft_panel_count or 4)))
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

    publisher = staff.get("full_name") or staff.get("username") or "Admin"
    queue_engine.publish_monitor_draft(published_by=publisher)
    log_staff_action(staff, "PUBLISH_TV_DISPLAY", "monitor", "Published draft display settings & playlist to TV")
    notify_monitor_reload()
    return _redirect_admin(tab="display", msg="Published! Live TV Monitor has been updated.")


# ===========================================================================
# MODULE D: APPLICATION SETTINGS (SERVICES, SEQUENTIAL PREFIXES, DELETE GUARD)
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
    notify_monitor_reload()
    return _redirect_admin(
        tab="services",
        msg=f"Created service [{clean_code}] {name.strip()}. Assign an active counter to make it visible on the public portal.",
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
    notify_monitor_reload()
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
    notify_monitor_reload()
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
            # Module D rule: strictly prevent deletion of categories with existing transaction records
            return _redirect_admin(
                tab="services",
                err=f"Cannot delete [{cat_row['code']}] '{cat_row['name']}' because it has {used['cnt']} historical transaction record(s). Deactivate it instead.",
            )

        conn.execute(
            "UPDATE counters SET default_category_code = NULL WHERE default_category_code = ?",
            (cat_row["code"],),
        )
        conn.execute("DELETE FROM service_categories WHERE id = ?", (cat_id,))

    queue_engine.hydrate()
    log_staff_action(staff, "DELETE_SERVICE", cat_row["code"], cat_row["name"])
    notify_monitor_reload()
    return _redirect_admin(tab="services", msg=f"Deleted unused service [{cat_row['code']}].")


# ===========================================================================
# MODULE E: GENERAL SETTINGS (APPEARANCE, USERS, PREFERENCES, SECURITY)
# ===========================================================================

@router.post("/general/preferences")
def admin_save_preferences(
    request: Request,
    appearance: str = Form("light"),
    timezone: str = Form("Asia/Manila"),
    date_format: str = Form("YYYY-MM-DD"),
    sound_enabled: str = Form(""),
    default_admin_page: str = Form("queue"),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    update_system_preferences(
        appearance=appearance,
        timezone=timezone,
        date_format=date_format,
        sound_enabled=bool(sound_enabled),
        default_admin_page=default_admin_page,
    )
    log_staff_action(
        staff,
        "UPDATE_PREFERENCES",
        "system_preferences",
        f"Theme={appearance}, TZ={timezone}, DefaultPage={default_admin_page}",
    )
    return _redirect_admin(tab="general", msg="System & appearance preferences saved.")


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

    clean_user = username.strip()
    if len(clean_user) < 3 or len(password) < 6:
        return _redirect_admin(
            tab="general", err="Username must be >=3 chars and password >=6 chars."
        )
    role_val = "ADMIN" if role.upper() == "ADMIN" else "STAFF"
    cid = int(assigned_counter_id) if assigned_counter_id.strip().isdigit() else None

    try:
        with get_conn() as conn:
            conn.execute(
                """INSERT INTO staff_users
                       (username, full_name, role, assigned_counter_id, password_hash, is_active, created_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)""",
                (clean_user, full_name.strip(), role_val, cid, hash_password(password), now_str()),
            )
    except sqlite3.IntegrityError:
        return _redirect_admin(tab="general", err=f"Username '{clean_user}' already exists.")

    log_staff_action(staff, "CREATE_USER", clean_user, f"Role={role_val}")
    return _redirect_admin(tab="general", msg=f"Created {role_val} account '{clean_user}'.")


@router.post("/general/users/{user_id}/update")
def admin_update_staff_user(
    request: Request,
    user_id: int,
    full_name: str = Form(...),
    role: str = Form("STAFF"),
    assigned_counter_id: str = Form(""),
    new_password: str = Form(""),
    is_active: str = Form(""),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)

    role_val = "ADMIN" if role.upper() == "ADMIN" else "STAFF"
    cid = int(assigned_counter_id) if assigned_counter_id.strip().isdigit() else None
    active_val = 1 if is_active else 0

    if user_id == staff["id"] and active_val == 0:
        return _redirect_admin(tab="general", err="You cannot deactivate your own active account.")

    with get_conn() as conn:
        if new_password.strip():
            if len(new_password.strip()) < 6:
                return _redirect_admin(tab="general", err="New password must be at least 6 characters.")
            conn.execute(
                """UPDATE staff_users
                   SET full_name = ?, role = ?, assigned_counter_id = ?, is_active = ?, password_hash = ?
                   WHERE id = ?""",
                (full_name.strip(), role_val, cid, active_val, hash_password(new_password.strip()), user_id),
            )
        else:
            conn.execute(
                """UPDATE staff_users
                   SET full_name = ?, role = ?, assigned_counter_id = ?, is_active = ?
                   WHERE id = ?""",
                (full_name.strip(), role_val, cid, active_val, user_id),
            )

    log_staff_action(staff, "UPDATE_USER", f"user_id:{user_id}", f"Role={role_val}, Active={active_val}")
    return _redirect_admin(tab="general", msg="User account updated.")


@router.post("/general/sessions/revoke")
def admin_revoke_session_route(
    request: Request,
    session_token: str = Form(...),
) -> RedirectResponse:
    staff = get_current_staff(request)
    if not is_admin(staff):
        return RedirectResponse(url="/admin/login", status_code=302)
    revoke_session(session_token)
    log_staff_action(staff, "REVOKE_SESSION", session_token[:10], "Session terminated")
    return _redirect_admin(tab="general", msg="Session revoked.")
