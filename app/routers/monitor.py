"""
Private PESO TV Display Monitor (/monitor):
  - Restricted strictly to authenticated PESO Staff & Administrators
  - Supports Draft Isolation Preview (?preview=draft)
  - Exposes /monitor/state JSON for seamless in-place live queue updates (preserving video & voice TTS)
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

FALLBACK_CARDS = [
    {"code": "J", "name": "Job Fair", "current_ticket": None, "up_next_ticket": None},
    {"code": "L", "name": "LRA", "current_ticket": None, "up_next_ticket": None},
    {"code": "S", "name": "SRA", "current_ticket": None, "up_next_ticket": None},
    {"code": "R", "name": "Recommendation", "current_ticket": None, "up_next_ticket": None},
]


def _select_cards(snapshot: dict, panel_count: int) -> list[dict]:
    base = snapshot["category_cards"] or FALLBACK_CARDS
    return base[: max(1, min(8, panel_count))]


@router.get("/monitor", response_class=HTMLResponse)
def private_tv_monitor(request: Request, preview: str = "") -> Response:
    staff = get_current_staff(request)
    if staff is None:
        return RedirectResponse(url="/admin/login?next=/monitor", status_code=302)

    use_draft = preview == "draft"
    snapshot = queue_engine.get_monitor_snapshot(preview_draft=use_draft)
    prefs = get_system_preferences()
    active_settings = snapshot["monitor_settings"]
    panel_count = int(active_settings.get("visible_panel_count") or 4)
    cards = _select_cards(snapshot, panel_count)

    return templates.TemplateResponse(
        request=request,
        name="monitor.html",
        context={
            "staff": staff,
            "snapshot": snapshot,
            "cards": cards,
            "panel_count": len(cards),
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
    panel_count = int(active_settings.get("visible_panel_count") or 4)
    cards = _select_cards(snapshot, panel_count)

    serialized_cards = []
    for c in cards:
        cur = c.get("current_ticket")
        nxt = c.get("up_next_ticket")
        serialized_cards.append(
            {
                "code": c["code"],
                "name": c["name"],
                "current_display": display_queue_number(cur["queue_number"]) if cur else f"{c['code']} ---",
                "current_raw": cur["queue_number"] if cur else "",
                "counter_label": (cur.get("counter_label") or "") if cur else "",
                "up_next_display": display_queue_number(nxt["queue_number"]) if nxt else "---",
            }
        )

    return JSONResponse(
        {
            "announcement_text": active_settings.get("announcement_text", ""),
            "panel_count": len(serialized_cards),
            "cards": serialized_cards,
        }
    )
