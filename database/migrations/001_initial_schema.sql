-- SerbisyoQ PostgreSQL Schema
-- Includes 7 PESO service transactions, Gmail + SMS notifications, customizable categories, and Monitor TV media/settings

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Service Categories (Customizable ticketing letter categories & processing times)
CREATE TABLE IF NOT EXISTS service_categories (
    id SERIAL PRIMARY KEY,
    code VARCHAR(5) UNIQUE NOT NULL,           -- e.g., 'J', 'L', 'S', 'R', 'K', 'C', 'E'
    name VARCHAR(150) NOT NULL,
    description TEXT,
    processing_minutes INT NOT NULL DEFAULT 30,
    processing_time_label VARCHAR(60) NOT NULL DEFAULT '30 minutes',
    required_docs JSONB NOT NULL DEFAULT '[]'::jsonb,
    show_on_monitor BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

-- 2. PESO Staff Users (for Admin Dashboard JWT Auth)
CREATE TABLE IF NOT EXISTS staff_users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(60) UNIQUE NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    role VARCHAR(30) NOT NULL DEFAULT 'STAFF', -- ADMIN, STAFF
    password_hash VARCHAR(255) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Service Counters
CREATE TABLE IF NOT EXISTS counters (
    id SERIAL PRIMARY KEY,
    counter_number INT UNIQUE NOT NULL,
    label VARCHAR(50) NOT NULL,
    assigned_staff_id INT REFERENCES staff_users(id) ON DELETE SET NULL,
    default_category_code VARCHAR(5) REFERENCES service_categories(code) ON DELETE SET NULL,
    status VARCHAR(20) DEFAULT 'ONLINE'        -- ONLINE, PAUSED, OFFLINE
);

-- 4. Queue Tickets (Core Transactional Table)
CREATE TABLE IF NOT EXISTS queue_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    queue_number VARCHAR(15) NOT NULL,         -- e.g., 'J-001'
    queue_date DATE NOT NULL DEFAULT CURRENT_DATE,
    category_id INT NOT NULL REFERENCES service_categories(id),
    counter_id INT REFERENCES counters(id) ON DELETE SET NULL,
    applicant_name VARCHAR(150) NOT NULL,
    applicant_type VARCHAR(30) NOT NULL DEFAULT 'JOBSEEKER',
    phone_number VARCHAR(20) NOT NULL,         -- E.164 format (+639XXXXXXXXX)
    email VARCHAR(150) NOT NULL DEFAULT '',    -- Gmail address for automated email alerts
    status VARCHAR(25) NOT NULL DEFAULT 'WAITING', -- WAITING, CALLED, SERVING, SKIPPED, COMPLETED
    created_at TIMESTAMPTZ DEFAULT NOW(),
    called_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    UNIQUE (queue_number, queue_date)
);

-- 5. SMS, Email & Pop-Up Notification Audit Log
CREATE TABLE IF NOT EXISTS notification_logs (
    id SERIAL PRIMARY KEY,
    ticket_id UUID NOT NULL REFERENCES queue_tickets(id) ON DELETE CASCADE,
    channel VARCHAR(25) NOT NULL,              -- 'SMS_NOTIFICATION', 'EMAIL_NOTIFICATION', 'SOCKET_POPUP'
    event_type VARCHAR(30) NOT NULL,           -- 'TICKET_CREATED', 'TICKET_CALLED'
    recipient VARCHAR(150),
    message_body TEXT,
    provider_message_id VARCHAR(100),
    delivery_status VARCHAR(30) NOT NULL DEFAULT 'SENT', -- SENT, SIMULATED, FAILED
    sent_at TIMESTAMPTZ DEFAULT NOW()
);

-- 6. Monitor TV Media Items (Admin-uploaded images & videos for cascading display)
CREATE TABLE IF NOT EXISTS monitor_media (
    id SERIAL PRIMARY KEY,
    title VARCHAR(150) NOT NULL,
    media_type VARCHAR(20) NOT NULL,           -- 'image' or 'video'
    url TEXT NOT NULL,
    display_order INT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 7. Monitor TV Settings (Singleton row id = 1)
CREATE TABLE IF NOT EXISTS monitor_settings (
    id INT PRIMARY KEY DEFAULT 1,
    announcement_text TEXT NOT NULL DEFAULT 'Welcome to PESO! Please prepare your required documents and monitor this screen for your queue number.',
    slide_duration_seconds INT NOT NULL DEFAULT 8,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Safe idempotent column upgrades for existing databases
ALTER TABLE service_categories ADD COLUMN IF NOT EXISTS processing_minutes INT NOT NULL DEFAULT 30;
ALTER TABLE service_categories ADD COLUMN IF NOT EXISTS processing_time_label VARCHAR(60) NOT NULL DEFAULT '30 minutes';
ALTER TABLE service_categories ADD COLUMN IF NOT EXISTS show_on_monitor BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE queue_tickets ADD COLUMN IF NOT EXISTS email VARCHAR(150) NOT NULL DEFAULT '';
ALTER TABLE notification_logs ALTER COLUMN recipient TYPE VARCHAR(150);

CREATE INDEX IF NOT EXISTS idx_queue_tickets_date_status
    ON queue_tickets (queue_date, status, category_id);

CREATE INDEX IF NOT EXISTS idx_notification_logs_ticket_event
    ON notification_logs (ticket_id, event_type, channel);
