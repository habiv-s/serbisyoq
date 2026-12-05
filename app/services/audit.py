"""Audit logging, system preferences, and non-destructive annual archiving."""

from __future__ import annotations

from app.db import get_conn, rows_to_dicts
from app.utils import now_str


def log_staff_action(
    staff: dict | None,
    action: str,
    target: str = "",
    details: str = "",
) -> None:
    staff_id = staff.get("id") if staff else None
    staff_name = (staff.get("full_name") or staff.get("username") or "System") if staff else "System"
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO staff_audit_logs (staff_id, staff_name, action, target, details, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (staff_id, staff_name, action, target, details, now_str()),
        )


def log_pii_access(
    staff: dict | None,
    access_type: str,
    *,
    applicant_id: str | None = None,
    ticket_id: str | None = None,
    ip_address: str = "",
) -> None:
    """Record private PII inspection or export into pii_access_logs."""
    if access_type not in {"VIEW_DETAILS", "EXPORT_CSV", "EXPORT_XLSX", "EXPORT_PDF"}:
        return
    staff_id = staff.get("id") if staff else None
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO pii_access_logs
                   (staff_id, applicant_id, ticket_id, access_type, ip_address, accessed_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (staff_id, applicant_id, ticket_id, access_type, ip_address, now_str()),
        )


def list_audit_logs(limit: int = 60) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM staff_audit_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return rows_to_dicts(rows)


def get_system_preferences() -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM system_preferences WHERE id = 1").fetchone()
    if row is None:
        return {
            "appearance": "light",
            "timezone": "Asia/Manila",
            "date_format": "YYYY-MM-DD",
            "sound_enabled": 1,
            "default_admin_page": "queue",
        }
    return dict(row)


def update_system_preferences(
    *,
    appearance: str,
    timezone: str,
    date_format: str,
    sound_enabled: bool,
    default_admin_page: str,
) -> dict:
    app_val = appearance if appearance in {"light", "dark", "system"} else "light"
    df_val = date_format if date_format in {"YYYY-MM-DD", "MM/DD/YYYY", "DD/MM/YYYY"} else "YYYY-MM-DD"
    page_val = (
        default_admin_page
        if default_admin_page in {"supervisor", "assignments", "queue", "analytics", "display", "services", "general"}
        else "supervisor"
    )
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO system_preferences
                   (id, appearance, timezone, date_format, sound_enabled, default_admin_page, updated_at)
               VALUES (1, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   appearance = excluded.appearance,
                   timezone = excluded.timezone,
                   date_format = excluded.date_format,
                   sound_enabled = excluded.sound_enabled,
                   default_admin_page = excluded.default_admin_page,
                   updated_at = excluded.updated_at""",
            (app_val, timezone.strip() or "Asia/Manila", df_val, 1 if sound_enabled else 0, page_val, now_str()),
        )
    return get_system_preferences()


def list_archived_years() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM archived_years ORDER BY year DESC").fetchall()
    return rows_to_dicts(rows)


def is_year_archived(year_or_date: int | str) -> bool:
    try:
        year = int(str(year_or_date)[:4])
    except (ValueError, TypeError):
        return False
    with get_conn() as conn:
        row = conn.execute("SELECT year FROM archived_years WHERE year = ?", (year,)).fetchone()
    return row is not None


def archive_year(year: int, archived_by: str, notes: str = "") -> None:
    with get_conn() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO archived_years (year, archived_by, notes, archived_at)
               VALUES (?, ?, ?, ?)""",
            (int(year), archived_by, notes.strip(), now_str()),
        )
