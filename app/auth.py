"""Staff authentication, SHA-256 hashed revocable sessions, brute-force lockout, and login history."""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from fastapi import Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import settings
from app.db import get_conn, rows_to_dicts, verify_password
from app.utils import now_str

SESSION_COOKIE = "serbisyoq_session"
SESSION_MAX_AGE = 12 * 60 * 60  # 12 hours
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

_serializer = URLSafeTimedSerializer(settings.secret_key, salt="serbisyoq-staff-session")


def _hash_session_token(raw_or_hashed: str) -> str:
    """Return SHA-256 hex digest of a raw session token (idempotent if already a 64-char hex hash)."""
    if _SHA256_HEX_RE.match(raw_or_hashed):
        return raw_or_hashed
    return hashlib.sha256(raw_or_hashed.encode("utf-8")).hexdigest()


def create_staff_session(user: dict[str, Any], request: Request) -> str:
    raw_sid = secrets.token_urlsafe(24)
    token_hash = _hash_session_token(raw_sid)
    ip_addr = (request.client.host if request.client else "") or "127.0.0.1"
    ua = request.headers.get("user-agent", "")[:180]
    now_dt = datetime.now()
    now = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    expires_at = (now_dt + timedelta(seconds=SESSION_MAX_AGE)).strftime("%Y-%m-%d %H:%M:%S")

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO staff_sessions
                   (session_token, staff_id, ip_address, user_agent, created_at, last_seen_at, expires_at, is_revoked)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (token_hash, user["id"], ip_addr, ua, now, now, expires_at),
        )

    return _serializer.dumps(
        {
            "sid": raw_sid,
            "id": user["id"],
            "username": user["username"],
        }
    )


def record_login_attempt(username: str, staff_id: int | None, succeeded: bool, request: Request) -> None:
    ip_addr = (request.client.host if request.client else "") or "127.0.0.1"
    ua = request.headers.get("user-agent", "")[:180]
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO login_history (username, staff_id, succeeded, ip_address, user_agent, logged_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (username.strip() or "(empty)", staff_id, 1 if succeeded else 0, ip_addr, ua, now_str()),
        )


def get_current_staff(request: Request) -> dict[str, Any] | None:
    raw_cookie = request.cookies.get(SESSION_COOKIE)
    if not raw_cookie:
        return None
    try:
        payload = _serializer.loads(raw_cookie, max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict) or "id" not in payload:
        return None

    raw_sid = payload.get("sid")
    token_hash = _hash_session_token(raw_sid) if raw_sid else ""
    now = now_str()

    with get_conn() as conn:
        if token_hash:
            sess = conn.execute(
                "SELECT is_revoked, expires_at FROM staff_sessions WHERE session_token IN (?, ?)",
                (token_hash, raw_sid),
            ).fetchone()
            if sess is None or sess["is_revoked"]:
                return None
            if sess["expires_at"] and sess["expires_at"] < now:
                conn.execute(
                    "UPDATE staff_sessions SET is_revoked = 1 WHERE session_token IN (?, ?)",
                    (token_hash, raw_sid),
                )
                return None
            conn.execute(
                "UPDATE staff_sessions SET last_seen_at = ? WHERE session_token IN (?, ?)",
                (now, token_hash, raw_sid),
            )

        user_row = conn.execute(
            """SELECT su.id, su.username, su.full_name, su.role, su.assigned_counter_id, su.is_active,
                      c.counter_number, c.label AS assigned_counter_label
               FROM staff_users su
               LEFT JOIN counters c ON c.id = su.assigned_counter_id
               WHERE su.id = ?""",
            (payload["id"],),
        ).fetchone()
        if user_row is None or not user_row["is_active"]:
            return None
        user_dict = dict(user_row)
        user_dict["sid"] = token_hash
        return user_dict


def revoke_session(session_token: str) -> None:
    token_hash = _hash_session_token(session_token)
    with get_conn() as conn:
        conn.execute(
            "UPDATE staff_sessions SET is_revoked = 1 WHERE session_token IN (?, ?)",
            (token_hash, session_token),
        )


def revoke_all_user_sessions(staff_id: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE staff_sessions SET is_revoked = 1 WHERE staff_id = ?", (staff_id,)
        )


def count_active_sessions_for_user(staff_id: int) -> int:
    now = now_str()
    with get_conn() as conn:
        row = conn.execute(
            """SELECT COUNT(*) AS cnt
               FROM staff_sessions
               WHERE staff_id = ?
                 AND is_revoked = 0
                 AND (expires_at IS NULL OR expires_at >= ?)""",
            (staff_id, now),
        ).fetchone()
    return int(row["cnt"]) if row else 0


def list_active_sessions() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT ss.*, su.username, su.full_name, su.role
               FROM staff_sessions ss
               JOIN staff_users su ON su.id = ss.staff_id
               WHERE ss.is_revoked = 0
               ORDER BY ss.last_seen_at DESC
               LIMIT 30"""
        ).fetchall()
    return rows_to_dicts(rows)


def list_login_history(limit: int = 40) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM login_history ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return rows_to_dicts(rows)


def is_admin(staff: dict[str, Any] | None) -> bool:
    return bool(staff and staff.get("role") == "ADMIN")


def authenticate_staff(conn: sqlite3.Connection, username: str, password: str) -> dict[str, Any] | None:
    row = conn.execute(
        """SELECT id, username, full_name, role, assigned_counter_id, password_hash,
                  is_active, COALESCE(failed_attempts, 0) AS failed_attempts, locked_until
           FROM staff_users
           WHERE username = ?""",
        (username.strip(),),
    ).fetchone()
    if row is None or not row["is_active"]:
        return None

    now_dt = datetime.now()
    now_iso = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    if row["locked_until"] and str(row["locked_until"]) > now_iso:
        return None

    if not verify_password(password, row["password_hash"]):
        next_attempts = int(row["failed_attempts"]) + 1
        locked_until = (
            (now_dt + timedelta(minutes=LOCKOUT_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
            if next_attempts >= MAX_FAILED_ATTEMPTS
            else None
        )
        conn.execute(
            "UPDATE staff_users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
            (next_attempts, locked_until, row["id"]),
        )
        return None

    if row["failed_attempts"] or row["locked_until"]:
        conn.execute(
            "UPDATE staff_users SET failed_attempts = 0, locked_until = NULL WHERE id = ?",
            (row["id"],),
        )
    return dict(row)
