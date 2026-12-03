"""Small shared helpers: timestamps, queue-number formatting, phone normalization."""

from __future__ import annotations

import re
from datetime import date, datetime

_QUEUE_NUMBER_RE = re.compile(r"^\s*([A-Za-z]{1,5})[\s\-_]*0*(\d{1,4})\s*$")


def now_str() -> str:
    """Local timestamp stored in SQLite, e.g. '2026-12-03 19:30:05'."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return date.today().isoformat()


def normalize_queue_number(raw: str | None) -> str:
    """Accepts 'r 1', 'R001', 'r-001' ... and returns the canonical 'R-001'."""
    text = str(raw or "")
    match = _QUEUE_NUMBER_RE.match(text)
    if not match:
        return text.strip().upper().replace(" ", "-")
    return f"{match.group(1).upper()}-{int(match.group(2)):03d}"


def display_queue_number(queue_number: str | None) -> str:
    """'R-001' -> 'R 001' (format shown on screens and tickets)."""
    return str(queue_number or "").replace("-", " ", 1)


def format_time(timestamp: str | None) -> str:
    """'2026-12-03 19:30:05' -> '19:30:05'."""
    if not timestamp:
        return "—"
    text = str(timestamp)
    return text[11:19] if len(text) >= 19 else text


def normalize_ph_phone(phone: str | None) -> str:
    """Standardize Philippine mobile numbers to E.164 (09xx / 639xx -> +639xx)."""
    digits = re.sub(r"[^\d+]", "", str(phone or ""))
    if digits.startswith("+639") and len(digits) == 13:
        return digits
    if digits.startswith("639") and len(digits) == 12:
        return f"+{digits}"
    if digits.startswith("09") and len(digits) == 11:
        return f"+63{digits[1:]}"
    return digits
