"""
PESO TV Display Monitor (/monitor):
  - Dynamically displays configured counters (1..4) and their real-time availability
    (Available = Green, Serving = Yellow, Unavailable = Red/Gray)
  - Supports Draft Isolation Preview (?preview=draft)
  - Exposes /monitor/state JSON for seamless in-place WebSocket synchronization without page reload
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.auth import get_current_staff
from app.services.audit import get_system_preferences
from app.services.queue_engine import queue_engine
from app.templating import templates
from app.utils import display_queue_number

router = APIRouter()


def _select_counter_panels(snapshot: dict, panel_count: int) -> list[dict]:
    configured = snapshot.get("configured_counters") or []
    limit = max(1, min(4, int(panel_count or 4)))
    return configured[:limit]


def _serialize_counter_panel(c: dict) -> dict:
    cur = c.get("current_ticket")
    nxt = c.get("up_next_ticket")
    services = c.get("assigned_services") or []
    if cur:
        current_display = display_queue_number(cur["queue_number"])
    elif c.get("display_status") == "Available":
        current_display = "---"
    else:
        current_display = "CLOSED"

    return {
        "id": c["id"],
        "counter_number": c["counter_number"],
        "code": f"C{c['counter_number']}",
        "label": f"Counter {c['counter_number']}",
        "custom_label": c["label"],
        "display_status": c["display_status"],
        "status_key": c["status_key"],
        "assigned_services": services,
        "services_summary": " • ".join(s["name"] for s in services) if services else "No services assigned",
        "staff_name": c.get("staff_full_name") or "",
        "current_display": current_display,
        "current_raw": cur["queue_number"] if cur else "",
        "current_service": cur.get("category_name", "") if cur else "",
        "up_next_display": display_queue_number(nxt["queue_number"]) if nxt else "---",
        "waiting_count": int(c.get("waiting_count") or 0),
    }


@router.get("/monitor", response_class=HTMLResponse)
def private_tv_monitor(request: Request, preview: str = "") -> Response:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login?next=/monitor", status_code=302)

    use_draft = preview == "draft"
    snapshot = queue_engine.get_monitor_snapshot(preview_draft=use_draft)
    prefs = get_system_preferences()
    active_settings = snapshot["monitor_settings"]
    max_panels = int(active_settings.get("visible_panel_count") or 4)
    counter_panels = [_serialize_counter_panel(c) for c in _select_counter_panels(snapshot, max_panels)]

    return templates.TemplateResponse(
        request=request,
        name="monitor.html",
        context={
            "staff": staff,
            "snapshot": snapshot,
            "counter_panels": counter_panels,
            "panel_count": len(counter_panels),
            "media_items": snapshot["monitor_media"],
            "settings": active_settings,
            "prefs": prefs,
            "is_preview": use_draft,
            "sound_enabled": bool(prefs.get("sound_enabled", 1)),
        },
    )


@router.get("/monitor/state")
def private_tv_monitor_state(request: Request, preview: str = "") -> Response:
    staff = get_current_staff(request)
    if staff is None:
        return JSONResponse({"error": "Authorized PESO login required"}, status_code=401)

    use_draft = preview == "draft"
    snapshot = queue_engine.get_monitor_snapshot(preview_draft=use_draft)
    active_settings = snapshot["monitor_settings"]
    max_panels = int(active_settings.get("visible_panel_count") or 4)
    serialized_panels = [_serialize_counter_panel(c) for c in _select_counter_panels(snapshot, max_panels)]

    return JSONResponse(
        {
            "announcement_text": active_settings.get("announcement_text", ""),
            "panel_count": len(serialized_panels),
            "counters": serialized_panels,
            "cards": serialized_panels,
        }
    )
