# SerbisyoQ System Architecture

> **Context & Purpose:** Technical architecture specification for **SerbisyoQ**—a full-Python digital queue management, real-time lobby TV display, and DOLE compliance analytics system developed as a Data Structures and Algorithms (DSA) final project modeled after the **Public Employment Service Office (PESO) Citizen's Charter (2026)**.

---

## 1. Tech Stack Overview (100% Python + SQLite)

| Layer / Domain | Technology | Role & Responsibility |
| :--- | :--- | :--- |
| **Language** | Python 3.12+ | Unified language across web server, DSA engine, analytics, exports, and automated tests. |
| **Web Framework & ASGI** | FastAPI + Uvicorn | Async HTTP routing, form/API validation, dependency handling, and lifespan hydration. |
| **Real-Time Engine** | Native WebSockets (`/ws`) | Room-based bidirectional event broadcasting (`queue`, `monitor`, `ticket:<num>`) with automatic `ws://` / `wss://` switching. |
| **Frontend UI** | Jinja2 + Pure CSS + Vanilla JS | Server-rendered HTML templates (`app/templates/`), responsive Light/Dark CSS (`app/static/css/app.css`), and live DOM sync (`app/static/js/live.js`). |
| **Primary Database** | SQLite (`sqlite3`, WAL mode) | Zero-dependency ACID relational storage defined in `database/schema.sql` and seeded via `database/seed.sql`. |
| **Core DSA Engine** | Custom Python (`app/dsa/structures.py`) | In-memory Queue, Stack, Trie, Graph, Fixed Counter Array, and Ordered Ticket List hydrated from SQLite on startup. |
| **Notifications** | Python `smtplib` + Webhook/Simulated SMS | Asynchronous Email (SMTP) and SMS alerts when tickets are issued or called, logged in `notification_logs`. |
| **Analytics & Exports** | Polars + Pandas + OpenPyXL + Custom PDF | Period-filtered KPIs, charts, non-destructive annual archiving, and `.csv` / `.xlsx` / `.pdf` compliance exports. |
| **Security & Auth** | `bcrypt` + `itsdangerous` + Session Table | Password hashing, signed HTTP-only cookies, role-based access control (`ADMIN` / `STAFF`), audit logs, and PII access tracking. |
| **Testing & Deployment** | Pytest + FastAPI `TestClient` + Render (`render.yaml`) | Automated end-to-end, DSA, counter, and security test suites; single-worker Render Web Service deployment. |

---

## 2. High-Level System Topology

```text
+-----------------------------------------------------------------------------------+
|                    CLIENT LAYER (Jinja2 + Pure CSS + Vanilla JS)                  |
|                                                                                   |
|  +---------------------------+  +-----------------------+  +-------------------+  |
|  | Public Portal (/portal)   |  | Live TV (/monitor)    |  | Admin (/admin)    |  |
|  | - Cascading PH Address    |  | - Edge-to-Edge Stage  |  | - Supervisor Hub  |  |
|  | - Charter Doc Checklists  |  | - Scrolling Ticker    |  | - Queue / Undo    |  |
|  | - Live Queue Tracker      |  | - 1..4 Counter Cards  |  | - Display Drafts  |  |
|  | - "Your Turn" Modal + SFX |  | - Chime + Voice TTS   |  | - Polars Reports  |  |
|  +-------------+-------------+  +-----------+-----------+  +---------+---------+  |
+----------------|----------------------------|------------------------|------------+
                 | HTTP + WS/WSS              | HTTP + WS/WSS          | HTTP + WS/WSS
                 v                            v                        v
+-----------------------------------------------------------------------------------+
|               APPLICATION & REAL-TIME LAYER (FastAPI + Uvicorn, 1 Worker)         |
|                                                                                   |
|  +-----------------------+   +-----------------------+   +---------------------+  |
|  | Routers (app/routers) |-->| QueueEngine & DSA     |-->| WebSocket Hub       |  |
|  | - portal.py           |   | - FifoQueue / Trie    |   | - queue / monitor   |  |
|  | - monitor.py          |   | - UndoStack / Graph   |   | - ticket:<qnum>     |  |
|  | - admin.py / ws.py    |   | - CounterSlotArray    |   | - In-place refresh  |  |
|  +-----------+-----------+   +-----------+-----------+   +----------+----------+  |
|              |                           |                          |             |
+--------------|---------------------------|--------------------------|-------------+
               |                           |                          |
               v                           v                          v
+------------------------------+  +--------------------+  +-------------------------+
|   PERSISTENCE LAYER          |  |  NOTIFICATIONS     |  |  ANALYTICS & EXPORTS    |
|                              |  |                    |  |                         |
|  +------------------------+  |  |  +--------------+  |  |  +-------------------+  |
|  | SQLite (WAL Mode)      |  |  |  | smtplib SMTP |  |  |  | Polars + Pandas   |  |
|  | data/serbisyoq.db      |  |  |  | SMS Webhook  |  |  |  | OpenPyXL (.xlsx)  |  |
|  | 14 Normalized Tables   |  |  |  | / Simulated  |  |  |  | CSV + PDF Builder |  |
|  +------------------------+  |  |  +--------------+  |  |  +-------------------+  |
+------------------------------+  +--------------------+  +-------------------------+
```

---

## 3. Core Architectural Layers & Responsibilities

### 3.1 Presentation Layer (`app/templates/` & `app/static/`)
1. **Public Applicant Portal (`/portal`):**
   - **Application Form (`?tab=apply`):** Welcome overview -> Application form with cascading Philippine address dropdowns (`app/static/data/ph_locations.json`, including `Metro Manila (NCR)`), Citizen's Charter documentary requirements table, and an `Others:` automatic keyword categorizer (`app/services/categorizer.py`) -> Confirmation & ticket issuance.
   - **Queue Tracker (`?tab=search`):** Prefix search by queue number or applicant name backed by `TicketTrie`, live position-in-line indicator, and browser turn-alert modal.
2. **Private PESO Live TV Monitor (`/monitor`):**
   - Authenticated lobby display interface supporting **Draft Isolation Preview** (`?preview=draft`) so supervisors can inspect announcement/playlist edits before publishing.
   - Seamless edge-to-edge media stage (default PESO TV signage in `app/static/img/` plus admin-uploaded images/videos), smooth scrolling announcement ticker, dynamic 1–4 counter cards, Web Audio alert chimes, and Web Speech voice announcements.
   - Polls `/monitor/state` on WebSocket events for flicker-free in-place DOM updates.
3. **PESO Staff & Supervisor Console (`/admin`):**
   - Role-protected workspace (`ADMIN` Supervisor vs. counter-assigned `STAFF`):
     - **Supervisor Dashboard (`?tab=supervisor`):** Configure 1–4 active counters, assign services per counter, manage staff accounts, and review live counter availability.
     - **Queue Management (`?tab=queue`):** Call Next, Recall, Skip, Complete, Void, Transfer, and one-click **Undo** (backed by `UndoStack`).
     - **Analytics & Reports (`?tab=analytics`):** Daily/Weekly/Monthly/Yearly/Custom KPIs, charts, historical search, annual archive locking, and CSV/XLSX/PDF exports.
     - **Live Display Settings (`?tab=display`):** Draft -> Preview -> Confirm -> Publish workflow for announcements, transitions, chime/voice audio, and media playlists.
     - **Application Settings (`?tab=services`) & General Settings (`?tab=general`):** Manage PESO service categories, active sessions, login history, and audit logs.
4. **Theming & Brand Identity:**
   - Custom Light/Dark SVG logos (`sq_logo_light.svg`, `sq_logo_dark.svg`) with global Light/Dark toggle persisted in `localStorage` and Warm Charcoal + Champagne Gold Dark Mode styling.

---

### 3.2 Data Structures & Algorithms (`app/dsa/structures.py`)

`QueueEngine` (`app/services/queue_engine.py`) hydrates these custom in-memory structures from SQLite on startup and synchronizes mutations transactionally:

| Structure | Implementation | Role in SerbisyoQ | Complexity |
| :--- | :--- | :--- | :--- |
| **`FifoQueue`** | Singly-linked list (`_head`, `_tail`) | Per-service waiting line (FIFO fairness) | Enqueue/Dequeue/Peek: $O(1)$; Remove by predicate: $O(n)$ |
| **`UndoStack`** | Bounded LIFO stack (`max_size=50`) | Recent staff queue actions for one-click Undo | Pop/Peek: $O(1)$; Push: $O(1)$ amortized ($O(k)$ eviction at cap) |
| **`TicketTrie`** | Prefix tree (`_TrieNode`) | Instant search by queue number or applicant name | Insert / Prefix Search: $O(L)$ where $L$ = query length |
| **`ServiceFlowGraph`** | Directed adjacency list | Models PESO cross-service referral paths | Add edge / Neighbors: $O(1)$; Reachable (BFS): $O(V + E)$ |
| **`CounterSlotArray`** | Fixed-capacity indexed array | Maps physical counters (1..4) and active assignments | Get / Set by counter index: $O(1)$ |
| **`TicketList`** | Ordered collection | Active daily ticket ledger with upsert and status filtering | Append: $O(1)$; Filter/Upsert: $O(n)$ |

---

### 3.3 Persistence Layer (`database/schema.sql`)

SQLite runs in **WAL (Write-Ahead Logging)** mode with foreign keys enabled (`app/db.py`). Schema tables:

- **Core Operations:** `applicants`, `service_categories`, `counters`, `queue_tickets`
- **Access & Governance:** `staff_users`, `staff_sessions`, `login_history`, `staff_audit_logs`, `pii_access_logs`
- **Live TV & Preferences:** `monitor_media`, `monitor_settings`, `system_preferences`
- **Notifications & Archiving:** `notification_logs`, `archived_years`

---

### 3.4 Deployment & Runtime Constraints (`render.yaml`)

- **Single-Worker Requirement:** Because `QueueEngine` holds live DSA structures and WebSocket rooms in memory, production MUST run with **`--workers 1`**:
  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1
  ```
- **Environment Secrets (Never Committed):** Loaded from local `.env` (gitignored) or Render's encrypted **Environment** panel via `app/config.py`:
  - `RELOAD=false`, `SECRET_KEY`, `DEFAULT_ADMIN_USERNAME`, `DEFAULT_ADMIN_PASSWORD`
  - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`
  - `SMS_PROVIDER`, `SMS_WEBHOOK_URL`
- **Health Check:** `GET /api/health` returns service status and active SQLite database path for Render readiness checks.

---

## 4. Automated Test Suite (`tests/`)

Run with `.venv\Scripts\python.exe -m pytest -v`:
- `tests/test_dsa_and_categorizer.py` — Unit tests for all 6 DSA structures and keyword categorizer.
- `tests/test_app_end_to_end.py` — Full portal intake, TV monitor auth/draft isolation, queue lifecycle, and exports.
- `tests/test_supervisor_and_counters.py` — Dynamic 0–4 counter lifecycle, service visibility sync, and role permissions.
- `tests/test_validation_and_security.py` — Input validation, CSRF/auth protections, and security boundaries.
