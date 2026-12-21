"""SQLite access layer using Python's built-in sqlite3 module and raw SQL."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import bcrypt

from app.config import ROOT_DIR, settings
from app.utils import now_str

SCHEMA_PATH = ROOT_DIR / "database" / "schema.sql"
SEED_PATH = ROOT_DIR / "database" / "seed.sql"

_db_path: Path = settings.db_path


def configure(path: str | Path) -> None:
    global _db_path
    _db_path = Path(path)


def current_path() -> Path:
    return _db_path


def connect() -> sqlite3.Connection:
    _db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_db_path, timeout=15, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def get_db() -> Iterator[sqlite3.Connection]:
    with get_conn() as conn:
        yield conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def rows_to_dicts(rows) -> list[dict]:
    return [dict(row) for row in rows]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if not _table_exists(conn, table):
        return
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    """Create/upgrade tables, insert seed data if missing, and seed default ADMIN + STAFF accounts."""
    with get_conn() as conn:
        conn.execute("PRAGMA journal_mode = WAL")

        # Pre-schema column migrations for existing v1/v2/v3 SQLite databases before index creation
        _ensure_column(conn, "staff_users", "failed_attempts", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "staff_users", "locked_until", "TEXT")
        _ensure_column(conn, "staff_sessions", "expires_at", "TEXT")
        _ensure_column(conn, "queue_tickets", "applicant_id", "TEXT REFERENCES applicants(id) ON DELETE RESTRICT")

        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

        # Idempotent migrations for pre-existing v1/v2 SQLite files
        _ensure_column(conn, "service_categories", "assigned_counter_id", "INTEGER REFERENCES counters(id) ON DELETE SET NULL")
        _ensure_column(conn, "counters", "assigned_categories", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "counters", "is_configured", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "counters", "rr_sequence", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "staff_users", "assigned_counter_id", "INTEGER REFERENCES counters(id) ON DELETE SET NULL")
        _ensure_column(conn, "queue_tickets", "served_by_staff_id", "INTEGER REFERENCES staff_users(id) ON DELETE SET NULL")
        _ensure_column(conn, "queue_tickets", "cancel_reason", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "queue_tickets", "processing_seconds", "INTEGER")
        _ensure_column(conn, "applicants", "province", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "applicants", "country", "TEXT NOT NULL DEFAULT 'Philippines'")
        _ensure_column(conn, "queue_tickets", "province", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "queue_tickets", "country", "TEXT NOT NULL DEFAULT 'Philippines'")
        _ensure_column(conn, "monitor_media", "duration_seconds", "INTEGER NOT NULL DEFAULT 8")
        _ensure_column(conn, "monitor_media", "schedule_start", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "monitor_media", "schedule_end", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "monitor_settings", "draft_announcement", "TEXT NOT NULL DEFAULT 'Welcome to PESO!'")
        _ensure_column(conn, "monitor_settings", "draft_slide_seconds", "INTEGER NOT NULL DEFAULT 8")
        _ensure_column(conn, "monitor_settings", "draft_transition_effect", "TEXT NOT NULL DEFAULT 'cascade'")
        _ensure_column(conn, "monitor_settings", "draft_panel_count", "INTEGER NOT NULL DEFAULT 4")
        _ensure_column(conn, "monitor_settings", "draft_voice_enabled", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "monitor_settings", "draft_voice_volume", "INTEGER NOT NULL DEFAULT 100")
        _ensure_column(conn, "monitor_settings", "draft_voice_rate", "REAL NOT NULL DEFAULT 0.92")
        _ensure_column(conn, "monitor_settings", "draft_voice_pitch", "REAL NOT NULL DEFAULT 1.0")
        _ensure_column(conn, "monitor_settings", "draft_chime_style", "TEXT NOT NULL DEFAULT 'chime'")
        _ensure_column(conn, "monitor_settings", "has_unpublished_changes", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "monitor_settings", "transition_effect", "TEXT NOT NULL DEFAULT 'cascade'")
        _ensure_column(conn, "monitor_settings", "visible_panel_count", "INTEGER NOT NULL DEFAULT 4")
        _ensure_column(conn, "monitor_settings", "voice_enabled", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "monitor_settings", "voice_volume", "INTEGER NOT NULL DEFAULT 100")
        _ensure_column(conn, "monitor_settings", "voice_rate", "REAL NOT NULL DEFAULT 0.92")
        _ensure_column(conn, "monitor_settings", "voice_pitch", "REAL NOT NULL DEFAULT 1.0")
        _ensure_column(conn, "monitor_settings", "chime_style", "TEXT NOT NULL DEFAULT 'chime'")
        _ensure_column(conn, "monitor_settings", "published_media_json", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "monitor_settings", "published_at", "TEXT")
        _ensure_column(conn, "monitor_settings", "published_by", "TEXT")

        conn.executescript(SEED_PATH.read_text(encoding="utf-8"))

        # Scrub legacy Carmona/Cavite branding from pre-existing SQLite databases
        conn.execute(
            """UPDATE monitor_settings
               SET announcement_text = REPLACE(REPLACE(announcement_text, 'City PESO Carmona, Cavite', 'PESO'), 'City PESO Carmona', 'PESO'),
                   draft_announcement = REPLACE(REPLACE(draft_announcement, 'City PESO Carmona, Cavite', 'PESO'), 'City PESO Carmona', 'PESO')
               WHERE announcement_text LIKE '%Carmona%' OR draft_announcement LIKE '%Carmona%'"""
        )
        conn.execute(
            """UPDATE service_categories
               SET description = REPLACE(REPLACE(description, ' in Carmona.', ' locally.'), 'Carmona ', 'local '),
                   required_docs = REPLACE(
                       REPLACE(
                           REPLACE(required_docs, 'Non-Carmona Resident', 'Non-Resident'),
                           'Carmona PESO E-Plus', 'PESO Online Portal'
                       ),
                       'peso@carmona.gov.ph', 'official PESO email'
                   )
               WHERE description LIKE '%Carmona%' OR required_docs LIKE '%Carmona%' OR required_docs LIKE '%carmona%'"""
        )

        # Ensure single Supervisor account (separate from the 4 Staff Counter accounts)
        existing_admin = conn.execute(
            "SELECT id FROM staff_users WHERE role = 'ADMIN' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if existing_admin is None:
            conn.execute(
                """INSERT INTO staff_users (username, full_name, role, assigned_counter_id, password_hash, is_active, created_at)
                   VALUES (?, ?, 'ADMIN', NULL, ?, 1, ?)""",
                (
                    settings.default_admin_username,
                    "PESO Supervisor",
                    hash_password(settings.default_admin_password),
                    now_str(),
                ),
            )
        else:
            conn.execute(
                "UPDATE staff_users SET assigned_counter_id = NULL, is_active = 1 WHERE id = ?",
                (existing_admin["id"],),
            )
