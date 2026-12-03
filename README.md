# SerbisyoQ

> **Disclaimer:** SerbisyoQ is an academic prototype developed as a Data Structures and Algorithms (DSA) final project. It is not an official system of any LGU or PESO office. Do not enter real personal information into a development deployment.

**SerbisyoQ** is a full-Python digital queue management, real-time display, and DOLE compliance reporting system modeled after the **Office of the City Public Employment Service Manager (PESO) – Carmona, Cavite Citizen's Charter (2026)**.

---

## Technology Stack (100% Python + SQLite)

- **Language:** Python 3.12+
- **Web Framework & Real-Time:** FastAPI + Uvicorn + Native WebSockets
- **Server-Side Templates:** Jinja2 + Pure CSS (`app/static/css/app.css`)
- **Database:** SQLite (`sqlite3` standard library with WAL mode & raw SQL in `database/schema.sql` and `database/seed.sql`)
- **Notifications:** Python `smtplib` (Email) & `urllib` webhook / simulated SNS (SMS) dispatcher
- **Analytics & DOLE Export:** Polars + Pandas + OpenPyXL (`.xlsx` & `.csv`)
- **Testing:** Pytest + FastAPI `TestClient`

---

## Quick Start (No Docker or Node.js Needed)

### 1. Create Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### 2. Run the Application
```powershell
.venv\Scripts\python run.py
```
*(SQLite automatically creates and seeds `data/serbisyoq.db` on first startup.)*

### 3. Open in Browser
- **Public Ticketing Portal:** `http://127.0.0.1:8000/portal`
  - **Tab 1 (`Application Form`):** Welcome screen → Application Form (Name, Date of Birth, Contact Number, Complete Address, Email, 9 Carmona PESO External Services + `Others:` with Automatic Categorizer) → Finalizing Confirmation (with Citizen's Charter documentary requirements & hover-expanding `× Cancel` button) → Ticket Showcase & Completed Thank-You screen.
  - **Tab 2 (`Search Queue Number`):** Identifies the user's ticket letter and live position in line.
- **Public TV Lobby Monitor:** `http://127.0.0.1:8000/monitor`
  - Live Announcement bar, cascading images/videos stage, and 4 alternating Maroon & Forest Green queue cards.
- **PESO Staff Admin Console:** `http://127.0.0.1:8000/admin`
  - Default dev credentials: `admin` / `peso-admin-2026`
  - Includes **Queue** management & filtering, **Categories** customization, **Monitor Display** image/video upload, and **Report** (Polars KPIs + DOLE `.xlsx`/`.csv` export).

---

## Running Tests
```powershell
.venv\Scripts\python -m pytest -v
```

---

## Data Structures & Algorithms (DSA) Implemented (`app/dsa/structures.py`)

- **Queue (`FifoQueue`):** Singly-linked FIFO queue per service letter (`O(1)` enqueue/dequeue).
- **Stack (`UndoStack`):** Bounded LIFO stack storing recent staff actions for one-click Undo.
- **Tree (`TicketTrie`):** Prefix tree (Trie) for `O(L)` search by ticket number or applicant name.
- **Graph (`ServiceFlowGraph`):** Directed adjacency-list graph modeling PESO cross-service referrals.
- **Array (`CounterSlotArray`):** Fixed-capacity indexed slot array for physical service counters.
- **List (`TicketList`):** Ordered ticket collection supporting upsert and status filtering.

---

## Project Development Team

- Ferrer, Angelo Terrence D.
- Flores, Prince Menard T.
- Guillen, Rod John F.
- Mayor, John Luis V.
- Pagdanganan, Kryzle Camille S.
