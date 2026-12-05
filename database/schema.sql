-- SerbisyoQ SQLite Schema (v3 — Supervisor, 4 Counter Staff, Fair Routing & Dynamic TV)

PRAGMA foreign_keys = ON;

-- 1. Service Categories
CREATE TABLE IF NOT EXISTS service_categories (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    code                  TEXT    NOT NULL UNIQUE,              -- sequential prefix letter, e.g. 'J', 'A'
    name                  TEXT    NOT NULL,
    description           TEXT    NOT NULL DEFAULT '',
    processing_minutes    INTEGER NOT NULL DEFAULT 30,
    processing_time_label TEXT    NOT NULL DEFAULT '30 minutes',
    required_docs         TEXT    NOT NULL DEFAULT '[]',        -- JSON array of strings
    assigned_counter_id   INTEGER,
    show_on_monitor       INTEGER NOT NULL DEFAULT 1,
    is_active             INTEGER NOT NULL DEFAULT 1,
    sort_order            INTEGER NOT NULL DEFAULT 0
);

-- 2. Service Counters (Maximum of 4 configured counters, starts with 0 configured)
CREATE TABLE IF NOT EXISTS counters (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    counter_number        INTEGER NOT NULL UNIQUE CHECK (counter_number BETWEEN 1 AND 4),
    label                 TEXT    NOT NULL,
    default_category_code TEXT,
    assigned_categories   TEXT    NOT NULL DEFAULT '[]',        -- JSON array of service codes, e.g. '["J","E"]'
    status                TEXT    NOT NULL DEFAULT 'OFFLINE' CHECK (status IN ('ONLINE', 'PAUSED', 'OFFLINE')),
    is_configured         INTEGER NOT NULL DEFAULT 0,
    rr_sequence           INTEGER NOT NULL DEFAULT 0
);

-- 3. PESO Supervisor (1 ADMIN) & Counter Staff Users (Max 4 STAFF, 1 per Counter)
CREATE TABLE IF NOT EXISTS staff_users (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    username            TEXT    NOT NULL UNIQUE,
    full_name           TEXT    NOT NULL,
    role                TEXT    NOT NULL DEFAULT 'STAFF' CHECK (role IN ('ADMIN', 'STAFF')),
    assigned_counter_id INTEGER REFERENCES counters(id) ON DELETE SET NULL,
    password_hash       TEXT    NOT NULL,
    is_active           INTEGER NOT NULL DEFAULT 1,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 4. Queue Tickets (Transactional & Historical Table)
CREATE TABLE IF NOT EXISTS queue_tickets (
    id                 TEXT    PRIMARY KEY,                     -- UUID4
    queue_number       TEXT    NOT NULL,                        -- e.g. 'R-001'
    queue_date         TEXT    NOT NULL,                        -- 'YYYY-MM-DD'
    category_id        INTEGER NOT NULL REFERENCES service_categories(id),
    counter_id         INTEGER REFERENCES counters(id) ON DELETE SET NULL,
    served_by_staff_id INTEGER REFERENCES staff_users(id) ON DELETE SET NULL,
    applicant_name     TEXT    NOT NULL,
    date_of_birth      TEXT,
    phone_number       TEXT    NOT NULL,
    email              TEXT    NOT NULL DEFAULT '',
    address_line       TEXT    NOT NULL DEFAULT '',
    street             TEXT    NOT NULL DEFAULT '',
    barangay           TEXT    NOT NULL DEFAULT '',
    city               TEXT    NOT NULL DEFAULT '',
    purpose_notes      TEXT    NOT NULL DEFAULT '',
    cancel_reason      TEXT    NOT NULL DEFAULT '',             -- required when voided/cancelled by staff
    processing_seconds INTEGER,                                 -- recorded when Marked as Done
    status             TEXT    NOT NULL DEFAULT 'WAITING'
                       CHECK (status IN ('WAITING', 'CALLED', 'SERVING', 'SKIPPED', 'CANCELLED', 'COMPLETED')),
    created_at         TEXT    NOT NULL,
    called_at          TEXT,
    completed_at       TEXT,
    UNIQUE (queue_number, queue_date)
);

-- 5. SMS / Email / Pop-up Notification Audit Log
CREATE TABLE IF NOT EXISTS notification_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id           TEXT    NOT NULL REFERENCES queue_tickets(id) ON DELETE CASCADE,
    channel             TEXT    NOT NULL,
    event_type          TEXT    NOT NULL,
    recipient           TEXT,
    message_body        TEXT,
    provider_message_id TEXT,
    delivery_status     TEXT    NOT NULL DEFAULT 'SENT',
    sent_at             TEXT    NOT NULL
);

-- 6. Draft TV Monitor Media Playlist (Editable in Module C before publishing)
CREATE TABLE IF NOT EXISTS monitor_media (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    title            TEXT    NOT NULL,
    media_type       TEXT    NOT NULL CHECK (media_type IN ('image', 'video')),
    url              TEXT    NOT NULL,
    duration_seconds INTEGER NOT NULL DEFAULT 8,
    schedule_start   TEXT    NOT NULL DEFAULT '',               -- optional 'YYYY-MM-DD' or 'HH:MM'
    schedule_end     TEXT    NOT NULL DEFAULT '',
    display_order    INTEGER NOT NULL DEFAULT 0,
    is_active        INTEGER NOT NULL DEFAULT 1,
    created_at       TEXT    NOT NULL
);

-- 7. TV Monitor Settings & Draft Isolation Snapshot (id = 1)
CREATE TABLE IF NOT EXISTS monitor_settings (
    id                       INTEGER PRIMARY KEY CHECK (id = 1),
    draft_announcement       TEXT    NOT NULL DEFAULT 'Welcome to City PESO Carmona, Cavite!',
    draft_slide_seconds      INTEGER NOT NULL DEFAULT 8,
    draft_transition_effect  TEXT    NOT NULL DEFAULT 'cascade' CHECK (draft_transition_effect IN ('cascade', 'fade')),
    draft_panel_count        INTEGER NOT NULL DEFAULT 4,
    draft_voice_enabled      INTEGER NOT NULL DEFAULT 1,
    draft_voice_volume       INTEGER NOT NULL DEFAULT 100,
    draft_voice_rate         REAL    NOT NULL DEFAULT 0.92,
    draft_voice_pitch        REAL    NOT NULL DEFAULT 1.0,
    draft_chime_style        TEXT    NOT NULL DEFAULT 'chime',
    has_unpublished_changes  INTEGER NOT NULL DEFAULT 0,
    announcement_text        TEXT    NOT NULL DEFAULT 'Welcome to City PESO Carmona, Cavite!',
    slide_duration_seconds   INTEGER NOT NULL DEFAULT 8,
    transition_effect        TEXT    NOT NULL DEFAULT 'cascade' CHECK (transition_effect IN ('cascade', 'fade')),
    visible_panel_count      INTEGER NOT NULL DEFAULT 4,
    voice_enabled            INTEGER NOT NULL DEFAULT 1,
    voice_volume             INTEGER NOT NULL DEFAULT 100,
    voice_rate               REAL    NOT NULL DEFAULT 0.92,
    voice_pitch              REAL    NOT NULL DEFAULT 1.0,
    chime_style              TEXT    NOT NULL DEFAULT 'chime',
    published_media_json     TEXT    NOT NULL DEFAULT '[]',     -- JSON snapshot of published playlist
    published_at             TEXT,
    published_by             TEXT,
    updated_at               TEXT
);

-- 8. System Preferences (Singleton id = 1)
CREATE TABLE IF NOT EXISTS system_preferences (
    id                 INTEGER PRIMARY KEY CHECK (id = 1),
    appearance         TEXT    NOT NULL DEFAULT 'light' CHECK (appearance IN ('light', 'dark', 'system')),
    timezone           TEXT    NOT NULL DEFAULT 'Asia/Manila',
    date_format        TEXT    NOT NULL DEFAULT 'YYYY-MM-DD',
    sound_enabled      INTEGER NOT NULL DEFAULT 1,
    default_admin_page TEXT    NOT NULL DEFAULT 'supervisor',
    updated_at         TEXT
);

-- 9. Active Staff Sessions
CREATE TABLE IF NOT EXISTS staff_sessions (
    session_token TEXT    PRIMARY KEY,
    staff_id      INTEGER NOT NULL REFERENCES staff_users(id) ON DELETE CASCADE,
    ip_address    TEXT    NOT NULL DEFAULT '',
    user_agent    TEXT    NOT NULL DEFAULT '',
    created_at    TEXT    NOT NULL,
    last_seen_at  TEXT    NOT NULL,
    is_revoked    INTEGER NOT NULL DEFAULT 0
);

-- 10. Staff Login History
CREATE TABLE IF NOT EXISTS login_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT    NOT NULL,
    staff_id   INTEGER REFERENCES staff_users(id) ON DELETE SET NULL,
    succeeded  INTEGER NOT NULL,
    ip_address TEXT    NOT NULL DEFAULT '',
    user_agent TEXT    NOT NULL DEFAULT '',
    logged_at  TEXT    NOT NULL
);

-- 11. Staff & Supervisor Activity Audit Logs
CREATE TABLE IF NOT EXISTS staff_audit_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id    INTEGER REFERENCES staff_users(id) ON DELETE SET NULL,
    staff_name  TEXT    NOT NULL,
    action      TEXT    NOT NULL,
    target      TEXT    NOT NULL DEFAULT '',
    details     TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL
);

-- 12. Non-Destructive Annual Archiving
CREATE TABLE IF NOT EXISTS archived_years (
    year        INTEGER PRIMARY KEY,
    archived_by TEXT    NOT NULL,
    notes       TEXT    NOT NULL DEFAULT '',
    archived_at TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_queue_tickets_date_status
    ON queue_tickets (queue_date, status, category_id);

CREATE INDEX IF NOT EXISTS idx_queue_tickets_counter_date
    ON queue_tickets (counter_id, queue_date, status);

CREATE INDEX IF NOT EXISTS idx_notification_logs_ticket_event
    ON notification_logs (ticket_id, event_type, channel);

CREATE INDEX IF NOT EXISTS idx_audit_logs_created
    ON staff_audit_logs (created_at DESC);
