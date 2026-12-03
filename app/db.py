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


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    """Create/upgrade tables, insert seed data if missing, and seed default ADMIN + STAFF accounts."""
    with get_conn() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

        # Idempotent migrations for pre-existing v1/v2 SQLite files
        _ensure_column(conn, "service_categories", "assigned_counter_id", "INTEGER REFERENCES counters(id) ON DELETE SET NULL")
        _ensure_column(conn, "counters", "assigned_categories", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "staff_users", "assigned_counter_id", "INTEGER REFERENCES counters(id) ON DELETE SET NULL")
        _ensure_column(conn, "queue_tickets", "served_by_staff_id", "INTEGER REFERENCES staff_users(id) ON DELETE SET NULL")
        _ensure_column(conn, "queue_tickets", "cancel_reason", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "queue_tickets", "processing_seconds", "INTEGER")
        _ensure_column(conn, "monitor_media", "duration_seconds", "INTEGER NOT NULL DEFAULT 8")
        _ensure_column(conn, "monitor_media", "schedule_start", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "monitor_media", "schedule_end", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "monitor_settings", "draft_announcement", "TEXT NOT NULL DEFAULT 'Welcome to City PESO Carmona, Cavite!'")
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

        # Backfill assigned_counter_id per service if missing
        default_svc_counter = {
            "J": 1, "E": 1,
            "L": 2, "S": 2,
            "R": 3, "P": 3, "K": 3, "O": 3,
            "C": 4, "D": 4,
        }
        for scode, cnum in default_svc_counter.items():
            conn.execute(
                """UPDATE service_categories
                   SET assigned_counter_id = (SELECT id FROM counters WHERE counter_number = ?)
                   WHERE code = ? AND assigned_counter_id IS NULL""",
                (cnum, scode),
            )

        # Upgrade any pre-existing DB that still has old bracketed "[Local accredited..." document strings
        legacy_row = conn.execute(
            "SELECT id FROM service_categories WHERE code = 'J' AND required_docs LIKE '%[Local accredited%'"
        ).fetchone()
        if legacy_row is not None:
            conn.execute("CREATE TEMP TABLE _clean_seed AS SELECT * FROM service_categories WHERE 0")
            seed_sql = SEED_PATH.read_text(encoding="utf-8").replace(
                "INSERT OR IGNORE INTO service_categories", "INSERT INTO _clean_seed"
            )
            for stmt in seed_sql.split(";"):
                if "INSERT INTO _clean_seed" in stmt:
                    conn.execute(stmt)
            conn.execute(
                """UPDATE service_categories
                   SET description = (SELECT description FROM _clean_seed WHERE _clean_seed.code = service_categories.code),
                       required_docs = (SELECT required_docs FROM _clean_seed WHERE _clean_seed.code = service_categories.code)
                   WHERE code IN (SELECT code FROM _clean_seed)"""
            )
            conn.execute("DROP TABLE _clean_seed")

        # Backfill assigned_categories if empty on existing counters
        backfill = {
            1: '["J","E"]',
            2: '["L","S"]',
            3: '["R","P","K","O"]',
            4: '["C","D"]',
        }
        for cnum, json_codes in backfill.items():
            conn.execute(
                "UPDATE counters SET assigned_categories = ? WHERE counter_number = ? AND assigned_categories = '[]'",
                (json_codes, cnum),
            )

        # Ensure default Administrator account
        existing_admin = conn.execute(
            "SELECT id FROM staff_users WHERE username = ?",
            (settings.default_admin_username,),
        ).fetchone()
        if existing_admin is None:
            conn.execute(
                """INSERT INTO staff_users (username, full_name, role, assigned_counter_id, password_hash, created_at)
                   VALUES (?, ?, 'ADMIN', 1, ?, ?)""",
                (
                    settings.default_admin_username,
                    "PESO Administrator",
                    hash_password(settings.default_admin_password),
                    now_str(),
                ),
            )

        # Ensure default PESO Staff account for role testing
        existing_staff = conn.execute(
            "SELECT id FROM staff_users WHERE username = 'staff'"
        ).fetchone()
        if existing_staff is None:
            conn.execute(
                """INSERT INTO staff_users (username, full_name, role, assigned_counter_id, password_hash, created_at)
                   VALUES ('staff', 'PESO Counter Officer', 'STAFF', 3, ?, ?)""",
                (hash_password("peso-staff-2026"), now_str()),
            )
