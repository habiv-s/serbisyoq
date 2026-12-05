"""Staff authentication, revocable active sessions, and login history tracking."""

from __future__ import annotations

import secrets
import sqlite3
from typing import Any

from fastapi import Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import settings
from app.db import get_conn, rows_to_dicts, verify_password
from app.utils import now_str

SESSION_COOKIE = "serbisyoq_session"
SESSION_MAX_AGE = 12 * 60 * 60  # 12 hours

_serializer = URLSafeTimedSerializer(settings.secret_key, salt="serbisyoq-staff-session")


def create_staff_session(user: dict[str, Any], request: Request) -> str:
    session_token = secrets.token_urlsafe(24)
    ip_addr = (request.client.host if request.client else "") or "127.0.0.1"
    ua = request.headers.get("user-agent", "")[:180]
    now = now_str()

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO staff_sessions
                   (session_token, staff_id, ip_address, user_agent, created_at, last_seen_at, is_revoked)
               VALUES (?, ?, ?, ?, ?, ?, 0)""",
            (session_token, user["id"], ip_addr, ua, now, now),
        )

    return _serializer.dumps(
        {
            "sid": session_token,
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

    sid = payload.get("sid")
    with get_conn() as conn:
        if sid:
            sess = conn.execute(
                "SELECT is_revoked FROM staff_sessions WHERE session_token = ?", (sid,)
            ).fetchone()
            if sess is None or sess["is_revoked"]:
                return None
            conn.execute(
                "UPDATE staff_sessions SET last_seen_at = ? WHERE session_token = ?",
                (now_str(), sid),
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
        user_dict["sid"] = sid
        return user_dict


def revoke_session(session_token: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE staff_sessions SET is_revoked = 1 WHERE session_token = ?", (session_token,)
        )


def revoke_all_user_sessions(staff_id: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE staff_sessions SET is_revoked = 1 WHERE staff_id = ?", (staff_id,)
        )


def count_active_sessions_for_user(staff_id: int) -> int:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM staff_sessions WHERE staff_id = ? AND is_revoked = 0",
            (staff_id,),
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
        """SELECT id, username, full_name, role, assigned_counter_id, password_hash, is_active
           FROM staff_users
           WHERE username = ?""",
        (username.strip(),),
    ).fetchone()
    if row is None or not row["is_active"]:
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return dict(row)
