"""Shared Jinja2 templates instance and custom formatting filters."""

from __future__ import annotations

from fastapi.templating import Jinja2Templates

from app.config import APP_DIR
from app.utils import display_queue_number, format_time


def parse_doc_entry(raw: str) -> dict[str, str]:
    """
    Parse a Citizen's Charter document string into a clean structured object:
      - Heading (ends with ':'): {"kind": "heading", "title": ...}
      - Note (starts with 'Note:'): {"kind": "note", "title": ...}
      - Item ('Document Name — Issuing Office'): {"kind": "item", "title": ..., "office": ...}
    """
    text = str(raw or "").strip()
    if text.lower().startswith("note:"):
        return {"kind": "note", "title": text[5:].strip(), "office": ""}
    if text.endswith(":"):
        return {"kind": "heading", "title": text[:-1].strip(), "office": ""}
    if " — " in text:
        doc_part, office_part = text.split(" — ", 1)
        return {"kind": "item", "title": doc_part.strip(), "office": office_part.strip()}
    return {"kind": "item", "title": text, "office": ""}


def static_ver(rel_path: str) -> int:
    target = APP_DIR / "static" / rel_path
    try:
        return int(target.stat().st_mtime_ns // 1_000_000)
    except OSError:
        return 1


templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
templates.env.filters["qnum"] = display_queue_number
templates.env.filters["ftime"] = format_time
templates.env.filters["parse_doc"] = parse_doc_entry
templates.env.globals["static_ver"] = static_ver
