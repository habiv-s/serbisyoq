-- SerbisyoQ SQLite Schema (v4 — Tiered Security, Private PII Isolation, Aligned FKs & Strict CHECKs)

PRAGMA foreign_keys = ON;

-- ============================================================================
-- TIER 1: PRIVATE / RESTRICTED PII (Data Privacy Act Protected — Staff/Admin Only)
-- ============================================================================

-- 1A. Applicants (Application Form Personal Identifiable Information)
CREATE TABLE IF NOT EXISTS applicants (
    id              TEXT    PRIMARY KEY,                     -- UUIDv4
    full_name       TEXT    NOT NULL CHECK (length(trim(full_name)) BETWEEN 2 AND 100),
    date_of_birth   TEXT    CHECK (
                                date_of_birth IS NULL
                                OR date_of_birth GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                            ),
    phone_e164      TEXT    NOT NULL CHECK (
                                phone_e164 GLOB '+639[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
                            ),
    email           TEXT    NOT NULL CHECK (length(trim(email)) >= 5 AND email LIKE '%@%.%'),
    address_line    TEXT    NOT NULL CHECK (length(trim(address_line)) BETWEEN 1 AND 120),
    street          TEXT    NOT NULL CHECK (length(trim(street)) BETWEEN 2 AND 100),
    barangay        TEXT    NOT NULL CHECK (length(trim(barangay)) BETWEEN 2 AND 80),
    city            TEXT    NOT NULL CHECK (length(trim(city)) BETWEEN 2 AND 80),
    province        TEXT    NOT NULL DEFAULT '',
    country         TEXT    NOT NULL DEFAULT 'Philippines',
    privacy_consent INTEGER NOT NULL DEFAULT 1 CHECK (privacy_consent IN (0, 1)),
    created_at      TEXT    NOT NULL
);

-- ============================================================================
-- TIER 2: OPERATIONAL QUEUE & PUBLIC DISPLAY (Aligned via Foreign Keys)
-- ============================================================================

-- 2A. Service Categories
CREATE TABLE IF NOT EXISTS service_categories (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    code                  TEXT    NOT NULL UNIQUE,              -- sequential prefix letter, e.g. 'J', 'A'
    name                  TEXT    NOT NULL,
    description           TEXT    NOT NULL DEFAULT '',
    processing_minutes    INTEGER NOT NULL DEFAULT 30 CHECK (processing_minutes > 0),
    processing_time_label TEXT    NOT NULL DEFAULT '30 minutes',
    required_docs         TEXT    NOT NULL DEFAULT '[]',        -- JSON array of strings
    assigned_counter_id   INTEGER,
    show_on_monitor       INTEGER NOT NULL DEFAULT 1 CHECK (show_on_monitor IN (0, 1)),
    is_active             INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    sort_order            INTEGER NOT NULL DEFAULT 0
);

-- 2B. Service Counters (Maximum of 4 configured counters, starts with 0 configured)
CREATE TABLE IF NOT EXISTS counters (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    counter_number        INTEGER NOT NULL UNIQUE CHECK (counter_number BETWEEN 1 AND 4),
    label                 TEXT    NOT NULL,
    default_category_code TEXT    REFERENCES service_categories(code) ON UPDATE CASCADE ON DELETE SET NULL,
    assigned_categories   TEXT    NOT NULL DEFAULT '[]',        -- JSON array of service codes, e.g. '["J","E"]'
    status                TEXT    NOT NULL DEFAULT 'OFFLINE' CHECK (status IN ('ONLINE', 'PAUSED', 'OFFLINE')),
    is_configured         INTEGER NOT NULL DEFAULT 0 CHECK (is_configured IN (0, 1)),
    rr_sequence           INTEGER NOT NULL DEFAULT 0 CHECK (rr_sequence >= 0)
);

-- ============================================================================
-- TIER 3: ACCOUNTS, CREDENTIALS & SECURITY AUDIT (Strict RBAC & Hashed Tokens)
-- ============================================================================

-- 3A. PESO Supervisor (1 ADMIN) & Counter Staff Users (Max 4 STAFF, 1 per Counter)
CREATE TABLE IF NOT EXISTS staff_users (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    username            TEXT    NOT NULL UNIQUE CHECK (length(trim(username)) >= 3),
    full_name           TEXT    NOT NULL CHECK (length(trim(full_name)) >= 2),
    role                TEXT    NOT NULL DEFAULT 'STAFF' CHECK (role IN ('ADMIN', 'STAFF')),
    assigned_counter_id INTEGER REFERENCES counters(id) ON DELETE SET NULL,
    password_hash       TEXT    NOT NULL,                       -- bcrypt hash only (never plaintext)
    is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    failed_attempts     INTEGER NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    locked_until        TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 2C. Queue Tickets (Operational State — Aligned to applicants, service_categories, counters & staff_users)
CREATE TABLE IF NOT EXISTS queue_tickets (
    id                 TEXT    PRIMARY KEY,                     -- UUIDv4
    queue_number       TEXT    NOT NULL,                        -- e.g. 'R-001'
    queue_date         TEXT    NOT NULL CHECK (
                                   queue_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                               ),
    applicant_id       TEXT    REFERENCES applicants(id) ON DELETE RESTRICT,
    category_id        INTEGER NOT NULL REFERENCES service_categories(id) ON DELETE RESTRICT,
    counter_id         INTEGER REFERENCES counters(id) ON DELETE SET NULL,
    served_by_staff_id INTEGER REFERENCES staff_users(id) ON DELETE SET NULL,
    applicant_name     TEXT    NOT NULL CHECK (length(trim(applicant_name)) >= 2),
    date_of_birth      TEXT,
    phone_number       TEXT    NOT NULL,
    email              TEXT    NOT NULL DEFAULT '',
    address_line       TEXT    NOT NULL DEFAULT '',
    street             TEXT    NOT NULL DEFAULT '',
    barangay           TEXT    NOT NULL DEFAULT '',
    city               TEXT    NOT NULL DEFAULT '',
    province           TEXT    NOT NULL DEFAULT '',
    country            TEXT    NOT NULL DEFAULT 'Philippines',
    purpose_notes      TEXT    NOT NULL DEFAULT '',
    cancel_reason      TEXT    NOT NULL DEFAULT '',             -- required when voided/cancelled by staff
    processing_seconds INTEGER CHECK (processing_seconds IS NULL OR processing_seconds >= 0),
    status             TEXT    NOT NULL DEFAULT 'WAITING'
                               CHECK (status IN ('WAITING', 'CALLED', 'SERVING', 'SKIPPED', 'CANCELLED', 'COMPLETED')),
    created_at         TEXT    NOT NULL,
    called_at          TEXT,
    completed_at       TEXT,
    UNIQUE (queue_number, queue_date)
);

-- 1B. Private PII Access Audit Log (Tracks every inspection/export of sensitive applicant records)
CREATE TABLE IF NOT EXISTS pii_access_logs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id     INTEGER REFERENCES staff_users(id) ON DELETE SET NULL,
    applicant_id TEXT    REFERENCES applicants(id) ON DELETE SET NULL,
    ticket_id    TEXT    REFERENCES queue_tickets(id) ON DELETE SET NULL,
    access_type  TEXT    NOT NULL CHECK (access_type IN ('VIEW_DETAILS', 'EXPORT_CSV', 'EXPORT_XLSX', 'EXPORT_PDF')),
    ip_address   TEXT    NOT NULL DEFAULT '',
    accessed_at  TEXT    NOT NULL
);

-- 2D. SMS / Email / Pop-up Notification Audit Log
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

-- 2E. Draft TV Monitor Media Playlist (Editable in Module C before publishing)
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

-- 2F. TV Monitor Settings & Draft Isolation Snapshot (id = 1)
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

-- 3B. System Preferences (Singleton id = 1)
CREATE TABLE IF NOT EXISTS system_preferences (
    id                 INTEGER PRIMARY KEY CHECK (id = 1),
    appearance         TEXT    NOT NULL DEFAULT 'light' CHECK (appearance IN ('light', 'dark', 'system')),
    timezone           TEXT    NOT NULL DEFAULT 'Asia/Manila',
    date_format        TEXT    NOT NULL DEFAULT 'YYYY-MM-DD',
    sound_enabled      INTEGER NOT NULL DEFAULT 1,
    default_admin_page TEXT    NOT NULL DEFAULT 'supervisor',
    updated_at         TEXT
);

-- 3C. Active Staff Sessions (Stores SHA-256 hash of session token, never raw cookie token)
CREATE TABLE IF NOT EXISTS staff_sessions (
    session_token TEXT    PRIMARY KEY,                          -- SHA-256 hex digest of session ID
    staff_id      INTEGER NOT NULL REFERENCES staff_users(id) ON DELETE CASCADE,
    ip_address    TEXT    NOT NULL DEFAULT '',
    user_agent    TEXT    NOT NULL DEFAULT '',
    created_at    TEXT    NOT NULL,
    last_seen_at  TEXT    NOT NULL,
    expires_at    TEXT,
    is_revoked    INTEGER NOT NULL DEFAULT 0 CHECK (is_revoked IN (0, 1))
);

-- 3D. Staff Login History
CREATE TABLE IF NOT EXISTS login_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT    NOT NULL,
    staff_id   INTEGER REFERENCES staff_users(id) ON DELETE SET NULL,
    succeeded  INTEGER NOT NULL CHECK (succeeded IN (0, 1)),
    ip_address TEXT    NOT NULL DEFAULT '',
    user_agent TEXT    NOT NULL DEFAULT '',
    logged_at  TEXT    NOT NULL
);

-- 3E. Staff & Supervisor Activity Audit Logs
CREATE TABLE IF NOT EXISTS staff_audit_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id    INTEGER REFERENCES staff_users(id) ON DELETE SET NULL,
    staff_name  TEXT    NOT NULL,
    action      TEXT    NOT NULL,
    target      TEXT    NOT NULL DEFAULT '',
    details     TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL
);

-- 2G. Non-Destructive Annual Archiving
CREATE TABLE IF NOT EXISTS archived_years (
    year        INTEGER PRIMARY KEY,
    archived_by TEXT    NOT NULL,
    notes       TEXT    NOT NULL DEFAULT '',
    archived_at TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_applicants_phone
    ON applicants (phone_e164);

CREATE INDEX IF NOT EXISTS idx_queue_tickets_applicant
    ON queue_tickets (applicant_id);

CREATE INDEX IF NOT EXISTS idx_queue_tickets_date_status
    ON queue_tickets (queue_date, status, category_id);

CREATE INDEX IF NOT EXISTS idx_queue_tickets_counter_date
    ON queue_tickets (counter_id, queue_date, status);

CREATE INDEX IF NOT EXISTS idx_notification_logs_ticket_event
    ON notification_logs (ticket_id, event_type, channel);

CREATE INDEX IF NOT EXISTS idx_audit_logs_created
    ON staff_audit_logs (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_pii_access_logs_accessed
    ON pii_access_logs (accessed_at DESC);
