# SerbisyoQ System Architecture Blueprint

> **Context & Purpose:** Technical architecture specification for **SerbisyoQ**—a digital queue management and analytics system built for the Public Employment Service Office (PESO). Designed for direct ingestion into **Google Antigravity** (agentic IDE) to scaffold, implement, and verify the codebase.

---

## 1. Tech Stack Overview

| Layer / Domain | Technology | Role & Responsibility |
| :--- | :--- | :--- |
| **Frontend UI** | React.js | Single-page application housing Applicant Portal, TV Monitor, and Admin Dashboard views. |
| **Styling** | Tailwind CSS | Utility-first responsive styling across mobile QR screens, 1080p/4K TV displays, and desktop admin views. |
| **Backend Core** | Node.js + Express.js | REST API gateway, business logic orchestration, authentication, and queue state controller. |
| **Real-Time Engine** | Socket.IO | Bidirectional WebSocket event bus for instant TV display updates and live customer turn pop-ups. |
| **Notifications** | AWS SNS | Outbound SMS dispatch when an applicant's ticket is called or approaching the front of the line. |
| **Primary Database** | PostgreSQL | ACID-compliant relational storage for tickets, service categories, counters, logs, and analytics. |
| **Data Processing** | Python (Pandas / Polars) | Data validation, cleaning, transformation, and generation of DOLE compliance & operational reports. |
| **API Protocol** | REST API (JSON) | Stateless HTTP endpoints for form intake, admin actions, and internal Python worker communication. |
| **Version Control** | Git + GitHub | Source control, feature branching, and CI/CD workflows. |

---

## 2. High-Level System Topology

```text
+-----------------------------------------------------------------------------------+
|                                CLIENT LAYER (React.js + Tailwind CSS)             |
|                                                                                   |
|  +---------------------------+  +-----------------------+  +-------------------+  |
|  | Applicant / Employer View |  | Public Monitor (TV)   |  | PESO Admin Panel  |  |
|  | - QR Service Intake       |  | - Live Now Serving    |  | - Call Next / Skip|  |
|  | - Live Ticket Status      |  | - Counter Assignments |  | - Status Updates  |  |
|  | - "Your Turn" Pop-Up Modal|  | - Announcements       |  | - Report Exports  |  |
|  +-------------+-------------+  +-----------+-----------+  +---------+---------+  |
+----------------|----------------------------|------------------------|------------+
                 | REST (HTTPS)               | WebSocket (Socket.IO)  | REST + WS
                 v                            v                        v
+-----------------------------------------------------------------------------------+
|                     APPLICATION & REAL-TIME LAYER (Node.js + Express.js)          |
|                                                                                   |
|  +-----------------------+   +-----------------------+   +---------------------+  |
|  | REST API Controllers  |-->| Queue State Manager   |-->| Socket.IO Server    |  |
|  | - Intake & Validation |   | - FIFO Queues / Hash  |   | - Room Broadcasting |  |
|  | - Auth (JWT/Session)  |   | - Priority & Requeue  |   | - Targeted Ticket ID|  |
|  +-----------+-----------+   +-----------+-----------+   +----------+----------+  |
|              |                           |                          |             |
+--------------|---------------------------|--------------------------|-------------+
               |                           |                          |
               v                           v                          v
+------------------------------+  +--------------------+  +-------------------------+
|   DATA & ANALYTICS LAYER     |  |  EXTERNAL SERVICE  |  |  PYTHON DATA WORKER     |
|                              |  |                    |  |                         |
|  +------------------------+  |  |  +--------------+  |  |  +-------------------+  |
|  | PostgreSQL Database    |  |  |  | AWS SNS      |  |  |  | Python FastAPI /  |  |
|  | - service_categories   |  |  |  | - SMS Alerts |  |  |  | CLI Pipeline      |  |
|  | - applicants           |  |  |  | - Delivery   |  |  |  | - Pandas / Polars |  |
|  | - queue_tickets        |  |  |  |   Receipts   |  |  |  | - Validation      |  |
|  | - counters & logs      |  |  |  +--------------+  |  |  | - DOLE Reporting  |  |
|  +------------------------+  |  +--------------------+  |  +-------------------+  |
+------------------------------+                          +-------------------------+
```

---

## 3. Core Architectural Layers & Responsibilities

### 3.1 Presentation Layer (`client/`)
Built with **React.js** and **Tailwind CSS**, structured into three distinct route groups:
1. **Applicant & Employer Portal (`/portal`):**
   * Entry point via physical QR code scan at the PESO entrance.
   * Displays transaction categories (e.g., *Job Referral*, *SPES Application*, *Employer Registration*) and required document checklists before submission.
   * Captures applicant details + mobile number (`+639...`) via **REST API** (`POST /api/tickets`).
   * **Customer Turn Pop-Up & Dual Notification:** Subscribes to a ticket-specific Socket.IO room (`ticket:<queue_number>`). When called, triggers an immediate full-screen visual/audio pop-up modal in the browser alongside an **AWS SNS** SMS alert.
2. **Public Queue Monitor (`/monitor`):**
   * Unauthenticated, read-only kiosk view designed for lobby TV screens.
   * Subscribes to `monitor:lobby` via **Socket.IO** to display current numbers being served, counter mappings, upcoming queue items, and LGU announcements.
3. **PESO Admin Dashboard (`/admin`):**
   * Role-protected staff workspace (`JWT` auth).
   * Controls: **Call Next**, **Recall**, **Skip/No-Show**, **Transfer Counter**, and **Complete Transaction**.
   * Analytics & Export panel triggering the Python processing pipeline for DOLE compliance summaries.

---

### 3.2 Application & Real-Time Layer (`server/`)
Built with **Node.js**, **Express.js**, and **Socket.IO**:
* **REST API Gateway:** Validates incoming payloads, enforces rate limiting on public intake endpoints, and coordinates database transactions.
* **Queue Orchestration Engine:**
  * Implements categorized **FIFO Queues** (e.g., prefix `P` for Job Placement, `S` for SPES, `E` for Employers) backed by PostgreSQL sequences so ticket numbers reset cleanly per day/program.
  * Maintains an in-memory **Hash Map** (`Map<queueNumber, TicketState>`) for O(1) active ticket lookups during rapid counter operations.
* **Socket.IO Event Bus:**
  * `queue:created` → Updates admin pending list.
  * `ticket:called` → Emits globally to `/monitor` (updates TV screen + chimes) AND emits directly to `ticket:<id>` (triggers the customer's browser pop-up modal with counter instructions).
  * `ticket:status_changed` → Updates live wait-time estimates and queue position indicators.
* **AWS SNS Notification Dispatcher:**
  * Triggered asynchronously whenever a ticket transitions to `CALLED` (and optionally when 2 spots away in queue).
  * Uses `@aws-sdk/client-sns` (`PublishCommand`) with `SMSType: "Transactional"` to deliver high-priority SMS messages containing the Queue Number, Assigned Counter, and required documents reminder.
  * Logs SNS `MessageId` and delivery status in `notification_logs` to prevent duplicate sends on recall.

---

### 3.3 Persistence Layer (`database/`)
**PostgreSQL** relational schema designed for transactional integrity and clean analytical extraction:

```sql
-- 1. Service Categories (Job Placement, SPES, Employer Services, etc.)
CREATE TABLE service_categories (
    id SERIAL PRIMARY KEY,
    code VARCHAR(5) UNIQUE NOT NULL,        -- e.g., 'P', 'S', 'E'
    name VARCHAR(100) NOT NULL,
    description TEXT,
    required_docs JSONB NOT NULL,           -- Checklist rendered on QR portal
    is_active BOOLEAN DEFAULT TRUE
);

-- 2. Service Counters
CREATE TABLE counters (
    id SERIAL PRIMARY KEY,
    counter_number INT UNIQUE NOT NULL,
    label VARCHAR(50) NOT NULL,             -- e.g., 'Counter 1 - Jobseekers'
    assigned_staff_id INT,
    status VARCHAR(20) DEFAULT 'ONLINE'     -- ONLINE, PAUSED, OFFLINE
);

-- 3. Queue Tickets (Core Transactional Table)
CREATE TABLE queue_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    queue_number VARCHAR(15) NOT NULL,      -- e.g., 'P-001'
    queue_date DATE NOT NULL DEFAULT CURRENT_DATE,
    category_id INT REFERENCES service_categories(id),
    counter_id INT REFERENCES counters(id),
    applicant_name VARCHAR(150) NOT NULL,
    applicant_type VARCHAR(30) NOT NULL,    -- JOBSEEKER, EMPLOYER, STUDENT
    phone_number VARCHAR(20) NOT NULL,      -- E.164 format (+639XXXXXXXXX)
    status VARCHAR(25) NOT NULL DEFAULT 'WAITING', -- WAITING, CALLED, SERVING, SKIPPED, COMPLETED
    created_at TIMESTAMPTZ DEFAULT NOW(),
    called_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    UNIQUE (queue_number, queue_date)
);

-- 4. SNS & Pop-Up Notification Audit Log
CREATE TABLE notification_logs (
    id SERIAL PRIMARY KEY,
    ticket_id UUID REFERENCES queue_tickets(id),
    channel VARCHAR(20) NOT NULL,           -- 'AWS_SNS', 'SOCKET_POPUP'
    sns_message_id VARCHAR(100),
    delivery_status VARCHAR(30),
    sent_at TIMESTAMPTZ DEFAULT NOW()
);
```

---

### 3.4 Data Validation & Analytics Layer (`analytics/`)
Built in **Python** using **Polars** and **Pandas**:
* **Why a Dedicated Python Layer:** Leverages Polars for high-speed vectorized transformation of historical PostgreSQL logs and Pandas for formatted multi-sheet Excel/CSV DOLE compliance exports.
* **Core Pipelines:**
  1. **Schema & Data Cleaning (`validator.py`):** Standardizes Philippine mobile numbers (`09xx` → `+639xx`), deduplicates repeat same-day intake entries, and validates applicant metadata integrity.
  2. **Operational Metrics (`metrics.py`):** Computes average wait time (`called_at - created_at`), average service duration (`completed_at - called_at`), peak arrival hours, and no-show/skip rates per program.
  3. **DOLE Report Generator (`exporter.py`):** Aggregates monthly/quarterly transaction volumes by program category and applicant demographic for LGU/DOLE submission.

---

## 4. End-to-End "Customer Turn" Event Flow

When a PESO officer clicks **"Call Next"** on the Admin Dashboard:

1. **HTTP Request:** Admin client sends `POST /api/counters/:counterId/call-next`.
2. **DB Transaction:** Express queries PostgreSQL for the oldest `WAITING` ticket in the counter's assigned category, updates status to `CALLED`, records `called_at`, and assigns `counter_id`.
3. **Real-Time Pop-Up (Socket.IO):**
   * Server emits `ticket:called` to room `ticket:P-001` with payload `{ queueNumber: "P-001", counter: "Counter 1", staff: "Officer Cruz", message: "It is your turn! Please proceed to Counter 1." }`.
   * Customer's mobile browser immediately triggers a high-visibility **Modal Pop-Up + Audio/Vibration Alert** displaying their ticket and counter.
   * Server simultaneously emits `monitor:update` to update the lobby TV screen.
4. **SMS Fallback & Confirmation (AWS SNS):**
   * Express invokes the SNS service asynchronously (`sns.publish`) to send an SMS to the customer's phone number—ensuring customers who locked their phone or stepped outside the lobby still receive the alert.
   * Result is written to `notification_logs`.

---

## 5. Monorepo Directory Structure (Antigravity Workspace)

```text
serbisyoq/
├── client/                     # React.js + Tailwind CSS
│   ├── src/
│   │   ├── components/
│   │   │   ├── CustomerTurnModal.jsx   # Real-time Socket.IO pop-up alert
│   │   │   ├── QueueTicketCard.jsx
│   │   │   └── MonitorBoard.jsx
│   │   ├── pages/
│   │   │   ├── PortalIntake.jsx        # QR scan mobile intake
│   │   │   ├── PublicMonitor.jsx       # TV display screen
│   │   │   └── AdminDashboard.jsx      # Staff queue & analytics UI
│   │   ├── hooks/
│   │   │   └── useSocket.js            # Socket.IO client & room subscription
│   │   └── App.jsx
│   └── tailwind.config.js
│
├── server/                     # Node.js + Express.js + Socket.IO
│   ├── src/
│   │   ├── config/
│   │   │   ├── db.js                   # PostgreSQL connection pool
│   │   │   └── sns.js                  # AWS SNS client setup
│   │   ├── controllers/
│   │   │   ├── ticketController.js
│   │   │   └── counterController.js
│   │   ├── services/
│   │   │   ├── queueEngine.js          # FIFO queue & ticket generator
│   │   │   ├── socketService.js        # Room emitters & event handlers
│   │   │   └── snsService.js           # SMS formatting & dispatch
│   │   ├── routes/
│   │   │   └── api.js
│   │   └── server.js
│
├── analytics/                  # Python + Polars + Pandas
│   ├── pipelines/
│   │   ├── validator.py                # Data cleaning & E.164 phone normalization
│   │   ├── metrics.py                  # Wait time & peak hour aggregations
│   │   └── dole_exporter.py            # Report generation (CSV/XLSX)
│   ├── main.py                         # FastAPI internal microservice / CLI
│   └── requirements.txt
│
├── database/
│   └── migrations/
│       └── 001_initial_schema.sql
│
└── README.md
```
