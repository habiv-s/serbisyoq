"""Queue orchestration engine backed by SQLite + Python DSA + Supervisor/Counter Business Rules."""

from __future__ import annotations

import json
import sqlite3
import string
import uuid
from datetime import datetime
from typing import Any

from app.db import get_conn, rows_to_dicts, transaction
from app.dsa.structures import (
    CounterSlotArray,
    FifoQueue,
    ServiceFlowGraph,
    TicketList,
    TicketTrie,
    UndoStack,
)
from app.services.audit import is_year_archived
from app.services.charter_requirements import build_requirements_table
from app.utils import normalize_ph_phone, normalize_queue_number, now_str, today_str
from app.validators import validate_application_payload


def _parse_json_list(raw: Any) -> list:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            val = json.loads(raw)
            if isinstance(val, list):
                return val
        except json.JSONDecodeError:
            pass
    return []


def _parse_category(row_dict: dict[str, Any]) -> dict[str, Any]:
    out = dict(row_dict)
    docs_list = [str(x) for x in _parse_json_list(out.get("required_docs"))]
    out["required_docs"] = docs_list
    svc_code = str(out.get("category_code") or out.get("code") or "")
    out["required_docs_table"] = build_requirements_table(svc_code, docs_list)
    out["show_on_monitor"] = bool(out.get("show_on_monitor"))
    out["is_active"] = bool(out.get("is_active"))
    return out


def _parse_counter(row_dict: dict[str, Any]) -> dict[str, Any]:
    out = dict(row_dict)
    raw_assigned = out.get("assigned_categories")
    codes = [str(x).upper() for x in _parse_json_list(raw_assigned)]
    out["assigned_categories"] = codes
    out["is_configured"] = bool(out.get("is_configured", 1))
    out["rr_sequence"] = int(out.get("rr_sequence") or 0)
    return out


def _seconds_between(start_str: str | None, end_str: str | None) -> int | None:
    if not start_str or not end_str:
        return None
    try:
        t0 = datetime.strptime(start_str[:19], "%Y-%m-%d %H:%M:%S")
        t1 = datetime.strptime(end_str[:19], "%Y-%m-%d %H:%M:%S")
        return max(0, int((t1 - t0).total_seconds()))
    except ValueError:
        return None


def _media_within_schedule(item: dict, today: str) -> bool:
    start = str(item.get("schedule_start") or "").strip()
    end = str(item.get("schedule_end") or "").strip()
    if start and len(start) == 10 and today < start:
        return False
    if end and len(end) == 10 and today > end:
        return False
    return True


def _pick_fair_counter_in_tx(
    conn: sqlite3.Connection,
    category_code: str,
    today: str,
) -> dict[str, Any] | None:
    """
    Select an active, configured counter assigned to `category_code` using
    Least-Loaded assignment with Round-Robin tie-breaking (`rr_sequence`).
    """
    upper_code = category_code.strip().upper()
    crows = conn.execute(
        """SELECT c.*,
                  su.id AS staff_id,
                  su.is_active AS staff_is_active
           FROM counters c
           LEFT JOIN staff_users su
             ON su.assigned_counter_id = c.id AND su.role = 'STAFF'
           WHERE c.is_configured = 1 AND c.status = 'ONLINE'
           ORDER BY c.counter_number ASC"""
    ).fetchall()

    eligible: list[dict[str, Any]] = []
    for r in crows:
        c = _parse_counter(dict(r))
        if c.get("staff_id") is not None and not bool(c.get("staff_is_active")):
            continue
        if upper_code in c["assigned_categories"]:
            load_row = conn.execute(
                """SELECT COUNT(*) AS cnt
                   FROM queue_tickets
                   WHERE counter_id = ?
                     AND queue_date = ?
                     AND status IN ('WAITING', 'CALLED', 'SERVING')""",
                (c["id"], today),
            ).fetchone()
            c["active_load"] = int(load_row["cnt"]) if load_row else 0
            eligible.append(c)

    if not eligible:
        return None

    eligible.sort(key=lambda item: (item["active_load"], item["rr_sequence"], item["counter_number"]))
    chosen = eligible[0]

    max_rr_row = conn.execute("SELECT COALESCE(MAX(rr_sequence), 0) AS m FROM counters").fetchone()
    next_rr = int(max_rr_row["m"]) + 1
    conn.execute("UPDATE counters SET rr_sequence = ? WHERE id = ?", (next_rr, chosen["id"]))
    chosen["rr_sequence"] = next_rr
    return chosen


def _rebalance_waiting_tickets_in_tx(conn: sqlite3.Connection, today: str) -> int:
    """
    Ensure WAITING tickets are never lost when counter status or service assignments change.
    If a WAITING ticket's counter became inactive/unconfigured or no longer handles its service,
    re-route it to an eligible active counter (if one exists); otherwise preserve it safely.
    """
    crows = conn.execute(
        """SELECT c.*,
                  su.id AS staff_id,
                  su.is_active AS staff_is_active
           FROM counters c
           LEFT JOIN staff_users su
             ON su.assigned_counter_id = c.id AND su.role = 'STAFF'"""
    ).fetchall()
    counter_by_id: dict[int, dict[str, Any]] = {}
    for r in crows:
        c = _parse_counter(dict(r))
        c["is_operational"] = bool(
            c["is_configured"]
            and c["status"] == "ONLINE"
            and (c.get("staff_id") is None or bool(c.get("staff_is_active")))
        )
        counter_by_id[c["id"]] = c

    waiting_rows = conn.execute(
        """SELECT qt.id, qt.counter_id, sc.code AS category_code
           FROM queue_tickets qt
           JOIN service_categories sc ON sc.id = qt.category_id
           WHERE qt.queue_date = ? AND qt.status = 'WAITING'
           ORDER BY qt.created_at ASC, qt.rowid ASC""",
        (today,),
    ).fetchall()

    rerouted = 0
    for w in waiting_rows:
        cid = w["counter_id"]
        code = str(w["category_code"]).upper()
        cur_counter = counter_by_id.get(cid) if cid else None
        needs_reroute = (
            cur_counter is None
            or not cur_counter["is_operational"]
            or code not in cur_counter["assigned_categories"]
        )
        if needs_reroute:
            replacement = _pick_fair_counter_in_tx(conn, code, today)
            if replacement is not None and replacement["id"] != cid:
                conn.execute(
                    "UPDATE queue_tickets SET counter_id = ? WHERE id = ?",
                    (replacement["id"], w["id"]),
                )
                rerouted += 1
    return rerouted


class QueueEngine:
    def __init__(self) -> None:
        self.ticket_map: dict[str, dict] = {}
        self.category_queues: dict[str, FifoQueue] = {}
        self.undo_stack = UndoStack(max_size=50)
        self.ticket_trie = TicketTrie()
        self.service_flow_graph = ServiceFlowGraph()
        self.counter_slots = CounterSlotArray(capacity=4)
        self.active_tickets_list = TicketList()

    def _build_flow_graph(self, categories: list[dict]) -> None:
        self.service_flow_graph = ServiceFlowGraph()
        for cat in categories:
            self.service_flow_graph.add_node(cat["code"])
        for src, dst in [
            ("E", "J"), ("E", "L"), ("E", "S"),
            ("R", "P"), ("R", "K"), ("P", "R"),
            ("K", "R"), ("D", "C"), ("O", "R"),
        ]:
            self.service_flow_graph.add_edge(src, dst)

    def hydrate(self) -> None:
        today = today_str()
        with get_conn() as conn:
            cat_rows = conn.execute(
                "SELECT * FROM service_categories WHERE is_active = 1 ORDER BY sort_order ASC, id ASC"
            ).fetchall()
            counter_rows = conn.execute(
                "SELECT * FROM counters ORDER BY counter_number ASC"
            ).fetchall()
            ticket_rows = conn.execute(
                """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                          sc.processing_minutes, sc.processing_time_label, sc.required_docs,
                          c.counter_number, c.label AS counter_label
                   FROM queue_tickets qt
                   JOIN service_categories sc ON sc.id = qt.category_id
                   LEFT JOIN counters c ON c.id = qt.counter_id
                   WHERE qt.queue_date = ?
                   ORDER BY qt.created_at ASC, qt.rowid ASC""",
                (today,),
            ).fetchall()

        self.ticket_map.clear()
        self.category_queues.clear()
        self.ticket_trie = TicketTrie()
        self.counter_slots = CounterSlotArray(capacity=4)
        self.active_tickets_list = TicketList()

        categories = [_parse_category(dict(r)) for r in cat_rows]
        for cat in categories:
            self.category_queues[cat["code"]] = FifoQueue()
        self._build_flow_graph(categories)

        for crow in counter_rows:
            cdict = _parse_counter(dict(crow))
            idx = cdict["counter_number"] - 1
            if 0 <= idx < self.counter_slots.capacity:
                self.counter_slots.set_slot(idx, cdict)

        for trow in ticket_rows:
            self._index_ticket(_parse_category(dict(trow)))

    def _index_ticket(self, ticket: dict) -> None:
        qnum = ticket["queue_number"]
        self.ticket_map[qnum] = ticket
        self.ticket_trie.insert(qnum, qnum)
        self.ticket_trie.insert(qnum.replace("-", " "), qnum)
        self.ticket_trie.insert(ticket.get("applicant_name", ""), qnum)
        self.active_tickets_list.upsert(ticket)

        code = ticket["category_code"]
        if ticket["status"] == "WAITING":
            q = self.category_queues.setdefault(code, FifoQueue())
            if not any(item["queue_number"] == qnum for item in q):
                q.enqueue(ticket)
        else:
            q = self.category_queues.get(code)
            if q is not None:
                q.remove_where(lambda item: item["queue_number"] == qnum)

    def suggest_next_prefix(self) -> str:
        """Auto-assign next sequential unused single letter A..Z (or A1..Z9 fallback)."""
        with get_conn() as conn:
            used = {
                r["code"].upper()
                for r in conn.execute("SELECT code FROM service_categories").fetchall()
            }
        for letter in string.ascii_uppercase:
            if letter not in used:
                return letter
        for letter in string.ascii_uppercase:
            for digit in range(1, 10):
                cand = f"{letter}{digit}"
                if cand not in used:
                    return cand
        return "X1"

    def list_counters_detailed(self) -> list[dict]:
        """
        Return all counters (max 4) enriched with:
          - assigned staff member & live session state
          - assigned service category objects
          - current ticket being served & waiting queue for that counter
          - 3-state status: 'Available' (Green), 'Serving' (Yellow), or 'Unavailable' (Red/Gray)
        """
        today = today_str()
        with get_conn() as conn:
            crows = conn.execute(
                """SELECT c.*,
                          su.id AS staff_id,
                          su.username AS staff_username,
                          su.full_name AS staff_full_name,
                          su.is_active AS staff_is_active,
                          (SELECT COUNT(*) FROM staff_sessions ss
                           WHERE ss.staff_id = su.id AND ss.is_revoked = 0) AS active_session_count
                   FROM counters c
                   LEFT JOIN staff_users su
                     ON su.assigned_counter_id = c.id AND su.role = 'STAFF'
                   ORDER BY c.counter_number ASC"""
            ).fetchall()
            cat_rows = conn.execute(
                "SELECT * FROM service_categories ORDER BY sort_order ASC, id ASC"
            ).fetchall()
            ticket_rows = conn.execute(
                """SELECT qt.*, sc.code AS category_code, sc.name AS category_name
                   FROM queue_tickets qt
                   JOIN service_categories sc ON sc.id = qt.category_id
                   WHERE qt.queue_date = ?
                   ORDER BY qt.created_at ASC, qt.rowid ASC""",
                (today,),
            ).fetchall()

        cat_by_code = {r["code"].upper(): _parse_category(dict(r)) for r in cat_rows}
        tickets = rows_to_dicts(ticket_rows)

        enriched: list[dict] = []
        for crow in crows:
            c = _parse_counter(dict(crow))
            has_staff = c.get("staff_id") is not None
            staff_active = bool(c.get("staff_is_active")) if has_staff else True
            c["staff_is_active"] = bool(c.get("staff_is_active")) if has_staff else False
            c["staff_logged_in"] = bool(int(c.get("active_session_count") or 0) > 0) and c["staff_is_active"]

            is_operational = bool(c["is_configured"] and c["status"] == "ONLINE" and staff_active)
            c["is_active_counter"] = is_operational

            # Assigned service details (active services)
            svc_objs = []
            for code in c["assigned_categories"]:
                cat = cat_by_code.get(code)
                if cat and cat["is_active"]:
                    svc_objs.append(
                        {
                            "code": cat["code"],
                            "name": cat["name"],
                            "processing_time_label": cat["processing_time_label"],
                        }
                    )
            c["assigned_services"] = svc_objs

            # Tickets currently handled by or waiting at this counter
            serving_here = [
                t
                for t in tickets
                if t["counter_id"] == c["id"] and t["status"] in {"CALLED", "SERVING"}
            ]
            # Sort serving_here by called_at DESC if multiple
            serving_here.sort(key=lambda t: str(t.get("called_at") or ""))
            current_ticket = serving_here[-1] if serving_here else None

            waiting_here = [
                t
                for t in tickets
                if t["status"] == "WAITING"
                and (
                    t["counter_id"] == c["id"]
                    or (t["counter_id"] is None and t["category_code"] in c["assigned_categories"])
                )
            ]
            completed_here = sum(
                1 for t in tickets if t["counter_id"] == c["id"] and t["status"] == "COMPLETED"
            )

            if not is_operational:
                display_status = "Unavailable"
                status_key = "unavailable"
            elif current_ticket is not None:
                display_status = "Serving"
                status_key = "serving"
            else:
                display_status = "Available"
                status_key = "available"

            c["display_status"] = display_status
            c["status_key"] = status_key
            c["current_ticket"] = current_ticket
            c["up_next_ticket"] = waiting_here[0] if waiting_here else None
            c["waiting_count"] = len(waiting_here)
            c["completed_today_count"] = completed_here
            enriched.append(c)

        return enriched

    def get_online_covered_codes(self) -> set[str]:
        """Return active service category codes covered by at least one active counter."""
        covered: set[str] = set()
        for c in self.list_counters_detailed():
            if c["is_active_counter"]:
                for svc in c["assigned_services"]:
                    covered.add(svc["code"])
        return covered

    def list_portal_available_categories(self) -> list[dict]:
        """
        Public Application Portal Integration:
        Only display services that are active AND have at least one active counter assigned.
        """
        active_cats = self.list_active_categories()
        covered = self.get_online_covered_codes()
        return [c for c in active_cats if c["code"] in covered]

    def list_active_categories(self, *, exclude_others: bool = False) -> list[dict]:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM service_categories WHERE is_active = 1 ORDER BY sort_order ASC, id ASC"
            ).fetchall()
        cats = [_parse_category(dict(r)) for r in rows]
        if exclude_others:
            return [c for c in cats if c["code"] != "O"]
        return cats

    def list_all_categories(self) -> list[dict]:
        detailed_counters = self.list_counters_detailed()
        covered = {
            svc["code"]
            for c in detailed_counters
            if c["is_active_counter"]
            for svc in c["assigned_services"]
        }
        counters_by_code: dict[str, list[dict]] = {}
        for c in detailed_counters:
            if c["is_configured"]:
                for code in c["assigned_categories"]:
                    counters_by_code.setdefault(code, []).append(
                        {
                            "id": c["id"],
                            "counter_number": c["counter_number"],
                            "label": c["label"],
                            "display_status": c["display_status"],
                            "is_active_counter": c["is_active_counter"],
                        }
                    )

        with get_conn() as conn:
            rows = conn.execute(
                """SELECT sc.*,
                          (SELECT COUNT(*) FROM queue_tickets qt WHERE qt.category_id = sc.id) AS ticket_count
                   FROM service_categories sc
                   ORDER BY sc.sort_order ASC, sc.id ASC"""
            ).fetchall()
        out = []
        for r in rows:
            cat = _parse_category(dict(r))
            cat["has_active_counter"] = cat["code"] in covered
            cat["portal_visible"] = bool(cat["is_active"] and cat["has_active_counter"])
            cat["assigned_counters"] = counters_by_code.get(cat["code"], [])
            out.append(cat)
        return out

    def list_counters(self) -> list[dict]:
        return self.list_counters_detailed()

    def add_next_counter(self, assigned_codes: list[str] | None = None) -> dict:
        """Configure and activate the next unconfigured counter slot (Counter 1..4)."""
        with get_conn() as conn:
            next_row = conn.execute(
                "SELECT id, counter_number FROM counters WHERE is_configured = 0 ORDER BY counter_number ASC LIMIT 1"
            ).fetchone()
            if next_row is None:
                raise ValueError("Maximum of 4 counters are already configured.")
            staff_row = conn.execute(
                "SELECT is_active FROM staff_users WHERE assigned_counter_id = ? AND role = 'STAFF'",
                (next_row["id"],),
            ).fetchone()
            initial_status = (
                "OFFLINE" if (staff_row is not None and not staff_row["is_active"]) else "ONLINE"
            )

        return self.update_counter(
            int(next_row["id"]),
            is_configured=True,
            status=initial_status,
            assigned_codes=assigned_codes if assigned_codes is not None else [],
        )

    def set_counter_status(self, counter_id: int, new_status: str) -> dict:
        clean_status = new_status.upper()
        if clean_status not in {"ONLINE", "PAUSED", "OFFLINE"}:
            raise ValueError("Invalid counter status.")

        today = today_str()
        with get_conn() as conn:
            with transaction(conn):
                crow = conn.execute("SELECT * FROM counters WHERE id = ?", (counter_id,)).fetchone()
                if crow is None:
                    raise ValueError("Counter not found.")
                if clean_status == "ONLINE":
                    if not crow["is_configured"]:
                        raise ValueError("Configure/enable this counter first before activating it.")
                    staff_row = conn.execute(
                        "SELECT is_active, username FROM staff_users WHERE assigned_counter_id = ? AND role = 'STAFF'",
                        (counter_id,),
                    ).fetchone()
                    if staff_row is not None and not staff_row["is_active"]:
                        raise ValueError(
                            f"Cannot activate Counter {crow['counter_number']} while assigned staff '{staff_row['username']}' is deactivated."
                        )

                conn.execute(
                    "UPDATE counters SET status = ? WHERE id = ?",
                    (clean_status, counter_id),
                )
                _rebalance_waiting_tickets_in_tx(conn, today)

        self.hydrate()
        return next(c for c in self.list_counters_detailed() if c["id"] == counter_id)

    def update_counter(
        self,
        counter_id: int,
        *,
        status: str | None = None,
        assigned_codes: list[str] | None = None,
        label: str | None = None,
        is_configured: bool | None = None,
    ) -> dict:
        today = today_str()
        with get_conn() as conn:
            with transaction(conn):
                cur_row = conn.execute("SELECT * FROM counters WHERE id = ?", (counter_id,)).fetchone()
                if cur_row is None:
                    raise ValueError("Counter not found.")
                cur = _parse_counter(dict(cur_row))

                next_configured = cur["is_configured"] if is_configured is None else bool(is_configured)

                if status is None:
                    clean_status = cur["status"]
                else:
                    clean_status = status.upper() if status.upper() in {"ONLINE", "PAUSED", "OFFLINE"} else "ONLINE"

                if not next_configured:
                    clean_status = "OFFLINE"

                if clean_status == "ONLINE":
                    staff_row = conn.execute(
                        "SELECT is_active, username FROM staff_users WHERE assigned_counter_id = ? AND role = 'STAFF'",
                        (counter_id,),
                    ).fetchone()
                    if staff_row is not None and not staff_row["is_active"]:
                        raise ValueError(
                            f"Cannot set Counter {cur['counter_number']} ONLINE while assigned staff '{staff_row['username']}' is deactivated."
                        )

                if assigned_codes is None:
                    clean_codes = cur["assigned_categories"]
                else:
                    valid_rows = conn.execute(
                        "SELECT code, is_active FROM service_categories"
                    ).fetchall()
                    valid_map = {r["code"].upper(): bool(r["is_active"]) for r in valid_rows}
                    deduped: list[str] = []
                    seen: set[str] = set()
                    for raw_code in assigned_codes:
                        uc = raw_code.strip().upper()
                        if not uc or uc in seen:
                            continue
                        if uc not in valid_map:
                            raise ValueError(f"Unknown service category code '{uc}'.")
                        if not valid_map[uc]:
                            raise ValueError(
                                f"Cannot assign inactive service category '[{uc}]'. Activate the category first."
                            )
                        seen.add(uc)
                        deduped.append(uc)
                    clean_codes = deduped

                default_code = clean_codes[0] if clean_codes else None
                next_label = (label or "").strip() or cur["label"]

                conn.execute(
                    """UPDATE counters
                       SET label = ?,
                           status = ?,
                           is_configured = ?,
                           default_category_code = ?,
                           assigned_categories = ?
                       WHERE id = ?""",
                    (
                        next_label,
                        clean_status,
                        1 if next_configured else 0,
                        default_code,
                        json.dumps(clean_codes),
                        counter_id,
                    ),
                )
                _rebalance_waiting_tickets_in_tx(conn, today)

        self.hydrate()
        return next(c for c in self.list_counters_detailed() if c["id"] == counter_id)

    def transfer_service_category(
        self,
        service_code: str,
        *,
        from_counter_id: int,
        to_counter_id: int,
        keep_on_source: bool = False,
    ) -> tuple[dict, dict]:
        upper_code = service_code.strip().upper()
        if from_counter_id == to_counter_id:
            raise ValueError("Source counter and destination counter must be different.")

        today = today_str()
        with get_conn() as conn:
            with transaction(conn):
                cat_row = conn.execute(
                    "SELECT code, name, is_active FROM service_categories WHERE code = ?",
                    (upper_code,),
                ).fetchone()
                if cat_row is None or not cat_row["is_active"]:
                    raise ValueError(f"Service category '{upper_code}' does not exist or is inactive.")

                src_row = conn.execute("SELECT * FROM counters WHERE id = ?", (from_counter_id,)).fetchone()
                dst_row = conn.execute("SELECT * FROM counters WHERE id = ?", (to_counter_id,)).fetchone()
                if src_row is None or dst_row is None:
                    raise ValueError("Invalid source or destination counter.")

                src = _parse_counter(dict(src_row))
                dst = _parse_counter(dict(dst_row))
                if not dst["is_configured"]:
                    raise ValueError(f"Destination Counter {dst['counter_number']} is not configured.")
                if upper_code not in src["assigned_categories"]:
                    raise ValueError(
                        f"Service [{upper_code}] is not currently assigned to Counter {src['counter_number']}."
                    )

                new_src_codes = (
                    list(src["assigned_categories"])
                    if keep_on_source
                    else [c for c in src["assigned_categories"] if c != upper_code]
                )
                new_dst_codes = list(dst["assigned_categories"])
                if upper_code not in new_dst_codes:
                    new_dst_codes.append(upper_code)

                conn.execute(
                    "UPDATE counters SET default_category_code = ?, assigned_categories = ? WHERE id = ?",
                    (new_src_codes[0] if new_src_codes else None, json.dumps(new_src_codes), src["id"]),
                )
                conn.execute(
                    "UPDATE counters SET default_category_code = ?, assigned_categories = ? WHERE id = ?",
                    (new_dst_codes[0] if new_dst_codes else None, json.dumps(new_dst_codes), dst["id"]),
                )

                # If moved off source counter, re-route waiting tickets of this service from source to destination (if destination is active) or another active counter
                if not keep_on_source:
                    if dst["status"] == "ONLINE":
                        staff_row = conn.execute(
                            "SELECT is_active FROM staff_users WHERE assigned_counter_id = ? AND role = 'STAFF'",
                            (dst["id"],),
                        ).fetchone()
                        dst_ok = staff_row is None or bool(staff_row["is_active"])
                    else:
                        dst_ok = False

                    if dst_ok:
                        conn.execute(
                            """UPDATE queue_tickets
                               SET counter_id = ?
                               WHERE queue_date = ?
                                 AND status = 'WAITING'
                                 AND counter_id = ?
                                 AND category_id = (SELECT id FROM service_categories WHERE code = ?)""",
                            (dst["id"], today, src["id"], upper_code),
                        )
                    else:
                        _rebalance_waiting_tickets_in_tx(conn, today)

        self.hydrate()
        detailed = {c["id"]: c for c in self.list_counters_detailed()}
        return detailed[from_counter_id], detailed[to_counter_id]

    def rebalance_waiting_tickets(self) -> int:
        today = today_str()
        with get_conn() as conn:
            with transaction(conn):
                moved = _rebalance_waiting_tickets_in_tx(conn, today)
        if moved:
            self.hydrate()
        return moved

    def create_ticket(
        self,
        *,
        category_code: str,
        applicant_name: str,
        date_of_birth: str | None = None,
        phone_number: str,
        email: str,
        address_line: str = "",
        street: str = "",
        barangay: str = "",
        city: str = "",
        province: str = "",
        country: str = "Philippines",
        purpose_notes: str = "",
    ) -> tuple[dict, dict]:
        today = today_str()
        if is_year_archived(today):
            raise ValueError("Current reporting year is archived as read-only.")

        upper_code = category_code.strip().upper()
        validated, val_err = validate_application_payload(
            {
                "applicant_name": applicant_name,
                "date_of_birth": date_of_birth or "",
                "phone_number": phone_number,
                "email": email,
                "address_line": address_line,
                "street": street,
                "barangay": barangay,
                "city": city,
                "province": province,
                "country": country or "Philippines",
                "purpose_choice": upper_code or "O",
                "other_purpose_text": purpose_notes or "",
            }
        )
        if val_err or validated is None:
            raise ValueError(val_err or "Invalid application form details.")

        now = now_str()
        applicant_id = str(uuid.uuid4())
        ticket_id = str(uuid.uuid4())

        with get_conn() as conn:
            with transaction(conn):
                cat_row = conn.execute(
                    "SELECT * FROM service_categories WHERE code = ? AND is_active = 1",
                    (upper_code,),
                ).fetchone()
                if cat_row is None:
                    raise ValueError(f"Unknown or inactive service category: {category_code}")
                category = _parse_category(dict(cat_row))

                chosen_counter = _pick_fair_counter_in_tx(conn, upper_code, today)
                if chosen_counter is None:
                    raise ValueError(
                        f"Service '{upper_code}' currently has no active counter assigned. Please choose an available service."
                    )

                cnt_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM queue_tickets WHERE category_id = ? AND queue_date = ?",
                    (category["id"], today),
                ).fetchone()
                next_seq = int(cnt_row["cnt"]) + 1
                queue_number = f"{category['code']}-{next_seq:03d}"

                conn.execute(
                    """INSERT INTO applicants
                           (id, full_name, date_of_birth, phone_e164, email,
                            address_line, street, barangay, city, province, country,
                            privacy_consent, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                    (
                        applicant_id,
                        validated.applicant_name,
                        validated.date_of_birth or None,
                        validated.phone_number,
                        validated.email,
                        validated.address_line,
                        validated.street,
                        validated.barangay,
                        validated.city,
                        validated.province,
                        validated.country,
                        now,
                    ),
                )

                conn.execute(
                    """INSERT INTO queue_tickets
                           (id, queue_number, queue_date, applicant_id, category_id, counter_id,
                            applicant_name, date_of_birth, phone_number, email,
                            address_line, street, barangay, city, province, country,
                            purpose_notes, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'WAITING', ?)""",
                    (
                        ticket_id,
                        queue_number,
                        today,
                        applicant_id,
                        category["id"],
                        chosen_counter["id"],
                        validated.applicant_name,
                        validated.date_of_birth or None,
                        validated.phone_number,
                        validated.email,
                        validated.address_line,
                        validated.street,
                        validated.barangay,
                        validated.city,
                        validated.province,
                        validated.country,
                        validated.other_purpose_text,
                        now,
                    ),
                )
                inserted = conn.execute(
                    """SELECT qt.*,
                              COALESCE(a.full_name, qt.applicant_name) AS applicant_name,
                              COALESCE(a.date_of_birth, qt.date_of_birth) AS date_of_birth,
                              COALESCE(a.phone_e164, qt.phone_number) AS phone_number,
                              COALESCE(a.email, qt.email) AS email,
                              COALESCE(a.address_line, qt.address_line) AS address_line,
                              COALESCE(a.street, qt.street) AS street,
                              COALESCE(a.barangay, qt.barangay) AS barangay,
                              COALESCE(a.city, qt.city) AS city,
                              COALESCE(a.province, qt.province) AS province,
                              COALESCE(a.country, qt.country) AS country,
                              sc.code AS category_code, sc.name AS category_name,
                              sc.processing_minutes, sc.processing_time_label, sc.required_docs,
                              c.counter_number, c.label AS counter_label
                       FROM queue_tickets qt
                       LEFT JOIN applicants a ON a.id = qt.applicant_id
                       JOIN service_categories sc ON sc.id = qt.category_id
                       LEFT JOIN counters c ON c.id = qt.counter_id
                       WHERE qt.id = ?""",
                    (ticket_id,),
                ).fetchone()

        ticket = _parse_category(dict(inserted))
        self._index_ticket(ticket)
        return ticket, category

    def call_next(self, counter_id: int, staff_id: int | None = None) -> tuple[dict, dict, dict] | None:
        today = today_str()
        now = now_str()

        with get_conn() as conn:
            with transaction(conn):
                counter_row = conn.execute(
                    "SELECT * FROM counters WHERE id = ?", (counter_id,)
                ).fetchone()
                if counter_row is None:
                    raise ValueError("Counter not found")
                counter = _parse_counter(dict(counter_row))
                if not counter["is_configured"]:
                    raise ValueError(f"Counter {counter['counter_number']} is not configured.")
                if counter["status"] != "ONLINE":
                    raise ValueError(f"{counter['label']} is currently {counter['status']}. Activate it first.")

                # Complete any currently CALLED/SERVING ticket at this counter and record processing_seconds
                active_prev = conn.execute(
                    """SELECT id, called_at FROM queue_tickets
                       WHERE counter_id = ? AND queue_date = ? AND status IN ('CALLED', 'SERVING')""",
                    (counter["id"], today),
                ).fetchall()
                for prev_t in active_prev:
                    proc_secs = _seconds_between(prev_t["called_at"], now)
                    conn.execute(
                        """UPDATE queue_tickets
                           SET status = 'COMPLETED',
                               completed_at = ?,
                               processing_seconds = ?,
                               served_by_staff_id = COALESCE(served_by_staff_id, ?)
                           WHERE id = ?""",
                        (now, proc_secs, staff_id, prev_t["id"]),
                    )

                # Priority 1: Oldest WAITING ticket explicitly routed to this counter
                next_row = conn.execute(
                    """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                              sc.processing_minutes, sc.processing_time_label, sc.required_docs
                       FROM queue_tickets qt
                       JOIN service_categories sc ON sc.id = qt.category_id
                       WHERE qt.queue_date = ?
                         AND qt.status = 'WAITING'
                         AND qt.counter_id = ?
                       ORDER BY qt.created_at ASC, qt.rowid ASC
                       LIMIT 1""",
                    (today, counter["id"]),
                ).fetchone()

                # Priority 2: Any unassigned or offline-counter WAITING ticket in this counter's assigned services
                assigned = counter["assigned_categories"]
                if next_row is None and assigned:
                    placeholders = ",".join("?" for _ in assigned)
                    next_row = conn.execute(
                        f"""SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                                   sc.processing_minutes, sc.processing_time_label, sc.required_docs
                            FROM queue_tickets qt
                            JOIN service_categories sc ON sc.id = qt.category_id
                            LEFT JOIN counters oc ON oc.id = qt.counter_id
                            WHERE qt.queue_date = ?
                              AND qt.status = 'WAITING'
                              AND sc.code IN ({placeholders})
                              AND (qt.counter_id IS NULL OR oc.status != 'ONLINE' OR oc.is_configured = 0)
                            ORDER BY qt.created_at ASC, qt.rowid ASC
                            LIMIT 1""",
                        [today, *assigned],
                    ).fetchone()

                if next_row is None:
                    self.hydrate()
                    return None

                target = _parse_category(dict(next_row))
                conn.execute(
                    """UPDATE queue_tickets
                       SET status = 'CALLED', counter_id = ?, called_at = ?, served_by_staff_id = ?
                       WHERE id = ?""",
                    (counter["id"], now, staff_id, target["id"]),
                )
                updated_row = conn.execute(
                    """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                              sc.processing_minutes, sc.processing_time_label, sc.required_docs,
                              c.counter_number, c.label AS counter_label
                       FROM queue_tickets qt
                       JOIN service_categories sc ON sc.id = qt.category_id
                       LEFT JOIN counters c ON c.id = qt.counter_id
                       WHERE qt.id = ?""",
                    (target["id"],),
                ).fetchone()

        self.hydrate()
        updated_ticket = _parse_category(dict(updated_row))
        self.undo_stack.push(
            {
                "type": "CALL_NEXT",
                "queue_number": updated_ticket["queue_number"],
                "previous_status": "WAITING",
                "previous_counter_id": target.get("counter_id"),
                "staff_id": staff_id,
                "timestamp": now,
            }
        )
        category = {
            "code": target["category_code"],
            "name": target["category_name"],
            "processing_time_label": target["processing_time_label"],
            "required_docs": target["required_docs"],
        }
        return updated_ticket, counter, category

    def update_status(
        self,
        queue_number: str,
        new_status: str,
        *,
        counter_id: int | None = None,
        staff_id: int | None = None,
        cancel_reason: str = "",
        record_undo: bool = True,
    ) -> tuple[dict, dict]:
        normalized = normalize_queue_number(queue_number)
        today = today_str()
        now = now_str()

        with get_conn() as conn:
            with transaction(conn):
                prev_row = conn.execute(
                    """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                              c.counter_number, c.label AS counter_label
                       FROM queue_tickets qt
                       JOIN service_categories sc ON sc.id = qt.category_id
                       LEFT JOIN counters c ON c.id = qt.counter_id
                       WHERE qt.queue_number = ? AND qt.queue_date = ?""",
                    (normalized, today),
                ).fetchone()
                if prev_row is None:
                    raise LookupError(f"Ticket {normalized} not found for today")

                prev = dict(prev_row)
                if is_year_archived(prev["queue_date"]):
                    raise ValueError(f"Records for {prev['queue_date'][:4]} are archived as read-only.")

                target_counter_id = counter_id if counter_id is not None else prev["counter_id"]
                called_at = prev["called_at"] or (
                    now if new_status in {"CALLED", "SERVING", "COMPLETED"} else None
                )
                completed_at = now if new_status == "COMPLETED" else prev["completed_at"]
                proc_secs = (
                    _seconds_between(called_at, now)
                    if new_status == "COMPLETED"
                    else prev.get("processing_seconds")
                )
                reason_val = cancel_reason.strip() if new_status == "CANCELLED" else prev.get("cancel_reason", "")

                conn.execute(
                    """UPDATE queue_tickets
                       SET status = ?, counter_id = ?, called_at = ?, completed_at = ?,
                           processing_seconds = ?, cancel_reason = ?,
                           served_by_staff_id = COALESCE(?, served_by_staff_id)
                       WHERE id = ?""",
                    (
                        new_status,
                        target_counter_id,
                        called_at,
                        completed_at,
                        proc_secs,
                        reason_val,
                        staff_id,
                        prev["id"],
                    ),
                )
                updated_row = conn.execute(
                    """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                              sc.processing_minutes, sc.processing_time_label, sc.required_docs,
                              c.counter_number, c.label AS counter_label
                       FROM queue_tickets qt
                       JOIN service_categories sc ON sc.id = qt.category_id
                       LEFT JOIN counters c ON c.id = qt.counter_id
                       WHERE qt.id = ?""",
                    (prev["id"],),
                ).fetchone()

                counter_info = {"counter_number": prev["counter_number"], "label": prev["counter_label"]}
                if target_counter_id:
                    crow = conn.execute(
                        "SELECT * FROM counters WHERE id = ?", (target_counter_id,)
                    ).fetchone()
                    if crow is not None:
                        counter_info = dict(crow)

        updated = _parse_category(dict(updated_row))
        self._index_ticket(updated)
        if record_undo:
            self.undo_stack.push(
                {
                    "type": f"STATUS_{new_status}",
                    "queue_number": normalized,
                    "previous_status": prev["status"],
                    "previous_counter_id": prev["counter_id"],
                    "staff_id": staff_id,
                    "timestamp": now,
                }
            )
        return updated, counter_info

    def undo_last_action(self) -> dict | None:
        action = self.undo_stack.pop()
        if action is None:
            return None
        today = today_str()
        with get_conn() as conn:
            with transaction(conn):
                prev_status = action["previous_status"]
                conn.execute(
                    """UPDATE queue_tickets
                       SET status = ?,
                           counter_id = ?,
                           called_at = CASE WHEN ? = 'WAITING' THEN NULL ELSE called_at END,
                           completed_at = CASE WHEN ? != 'COMPLETED' THEN NULL ELSE completed_at END
                       WHERE queue_number = ? AND queue_date = ?""",
                    (
                        prev_status,
                        action["previous_counter_id"],
                        prev_status,
                        prev_status,
                        action["queue_number"],
                        today,
                    ),
                )
        self.hydrate()
        return action

    def get_ticket_details(self, queue_number: str) -> dict | None:
        normalized = normalize_queue_number(queue_number)
        today = today_str()
        with get_conn() as conn:
            row = conn.execute(
                """SELECT qt.*,
                          COALESCE(a.full_name, qt.applicant_name) AS applicant_name,
                          COALESCE(a.date_of_birth, qt.date_of_birth) AS date_of_birth,
                          COALESCE(a.phone_e164, qt.phone_number) AS phone_number,
                          COALESCE(a.email, qt.email) AS email,
                          COALESCE(a.address_line, qt.address_line) AS address_line,
                          COALESCE(a.street, qt.street) AS street,
                          COALESCE(a.barangay, qt.barangay) AS barangay,
                          COALESCE(a.city, qt.city) AS city,
                          COALESCE(a.province, qt.province) AS province,
                          COALESCE(a.country, qt.country) AS country,
                          sc.code AS category_code, sc.name AS category_name,
                          sc.processing_minutes, sc.processing_time_label, sc.required_docs,
                          c.counter_number, c.label AS counter_label
                   FROM queue_tickets qt
                   LEFT JOIN applicants a ON a.id = qt.applicant_id
                   JOIN service_categories sc ON sc.id = qt.category_id
                   LEFT JOIN counters c ON c.id = qt.counter_id
                   WHERE qt.queue_number = ? AND qt.queue_date = ?""",
                (normalized, today),
            ).fetchone()
            if row is None:
                return None

            ticket = _parse_category(dict(row))
            ahead_row = conn.execute(
                """SELECT COUNT(*) AS ahead
                   FROM queue_tickets
                   WHERE queue_date = ?
                     AND category_id = ?
                     AND status = 'WAITING'
                     AND (created_at < ? OR (created_at = ? AND rowid < (
                          SELECT rowid FROM queue_tickets WHERE id = ?
                     )))""",
                (today, ticket["category_id"], ticket["created_at"], ticket["created_at"], ticket["id"]),
            ).fetchone()

            total_waiting_row = conn.execute(
                """SELECT COUNT(*) AS cnt
                   FROM queue_tickets
                   WHERE queue_date = ? AND category_id = ? AND status = 'WAITING'""",
                (today, ticket["category_id"]),
            ).fetchone()

            serving_row = conn.execute(
                """SELECT qt.queue_number, c.label AS counter_label
                   FROM queue_tickets qt
                   LEFT JOIN counters c ON c.id = qt.counter_id
                   WHERE qt.queue_date = ?
                     AND qt.category_id = ?
                     AND qt.status IN ('CALLED', 'SERVING')
                   ORDER BY qt.called_at DESC
                   LIMIT 1""",
                (today, ticket["category_id"]),
            ).fetchone()

            order_rows = conn.execute(
                """SELECT queue_number, status
                   FROM queue_tickets
                   WHERE queue_date = ?
                     AND category_id = ?
                     AND status IN ('CALLED', 'SERVING', 'WAITING')
                   ORDER BY
                     CASE WHEN status IN ('CALLED', 'SERVING') THEN 0 ELSE 1 END ASC,
                     created_at ASC, rowid ASC
                   LIMIT 12""",
                (today, ticket["category_id"]),
            ).fetchall()

            notif_rows = conn.execute(
                """SELECT id, channel, event_type, recipient, message_body, delivery_status, sent_at
                   FROM notification_logs
                   WHERE ticket_id = ?
                   ORDER BY id DESC""",
                (ticket["id"],),
            ).fetchall()

        ahead = int(ahead_row["ahead"]) if ticket["status"] == "WAITING" else 0
        return {
            "ticket": ticket,
            "ahead_count": ahead,
            "position_in_letter": ahead + 1 if ticket["status"] == "WAITING" else 0,
            "total_waiting_in_letter": int(total_waiting_row["cnt"]),
            "current_serving_in_letter": dict(serving_row) if serving_row else None,
            "live_order": rows_to_dicts(order_rows),
            "notifications": rows_to_dicts(notif_rows),
        }

    def search_tickets(
        self,
        query: str = "",
        category_code: str = "ALL",
        status_filter: str = "ACTIVE",
        *,
        counter_id_filter: int | None = None,
    ) -> list[dict]:
        today = today_str()
        with get_conn() as conn:
            rows = conn.execute(
                """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                          sc.processing_minutes, sc.processing_time_label,
                          c.counter_number, c.label AS counter_label
                   FROM queue_tickets qt
                   JOIN service_categories sc ON sc.id = qt.category_id
                   LEFT JOIN counters c ON c.id = qt.counter_id
                   WHERE qt.queue_date = ?
                   ORDER BY
                     CASE
                       WHEN qt.status IN ('CALLED', 'SERVING') THEN 0
                       WHEN qt.status = 'WAITING' THEN 1
                       ELSE 2
                     END ASC,
                     qt.created_at ASC, qt.rowid ASC""",
                (today,),
            ).fetchall()
            counter_codes: set[str] = set()
            if counter_id_filter is not None:
                crow = conn.execute(
                    "SELECT assigned_categories FROM counters WHERE id = ?",
                    (counter_id_filter,),
                ).fetchone()
                if crow is not None:
                    counter_codes = {str(x).upper() for x in _parse_json_list(crow["assigned_categories"])}

        all_today = rows_to_dicts(rows)
        if counter_id_filter is not None:
            all_today = [
                t
                for t in all_today
                if t["counter_id"] == counter_id_filter
                or (t["counter_id"] is None and t["category_code"] in counter_codes)
            ]

        q = query.strip()
        if q:
            keys = set(self.ticket_trie.search_prefix(q, limit=100))
            q_low = q.lower()
            tickets = [
                t
                for t in all_today
                if t["queue_number"] in keys
                or q_low in t["queue_number"].lower()
                or q_low in t["applicant_name"].lower()
            ]
        else:
            tickets = all_today

        sf = status_filter.strip().upper()
        if sf == "ACTIVE":
            tickets = [t for t in tickets if t["status"] in {"CALLED", "SERVING", "WAITING"}]
        elif sf and sf != "ALL":
            tickets = [t for t in tickets if t["status"] == sf]

        code = category_code.strip().upper()
        if code and code != "ALL":
            tickets = [t for t in tickets if t["category_code"] == code]
        return tickets

    def publish_monitor_draft(self, published_by: str) -> None:
        """
        Draft Isolation:
        Copy draft announcement, timing, and active draft playlist into the published snapshot.
        """
        now = now_str()
        with get_conn() as conn:
            with transaction(conn):
                draft_media = conn.execute(
                    """SELECT id, title, media_type, url, duration_seconds,
                              schedule_start, schedule_end, display_order
                       FROM monitor_media
                       WHERE is_active = 1
                       ORDER BY display_order ASC, id ASC"""
                ).fetchall()
                media_json = json.dumps(rows_to_dicts(draft_media))
                conn.execute(
                    """UPDATE monitor_settings
                       SET announcement_text = draft_announcement,
                           slide_duration_seconds = draft_slide_seconds,
                           transition_effect = draft_transition_effect,
                           visible_panel_count = draft_panel_count,
                           voice_enabled = draft_voice_enabled,
                           chime_style = draft_chime_style,
                           published_media_json = ?,
                           has_unpublished_changes = 0,
                           published_at = ?,
                           published_by = ?,
                           updated_at = ?
                       WHERE id = 1""",
                    (media_json, now, published_by, now),
                )

    def get_monitor_snapshot(self, *, preview_draft: bool = False) -> dict:
        today = today_str()
        counters = self.list_counters_detailed()
        configured_counters = [c for c in counters if c["is_configured"]]

        with get_conn() as conn:
            cat_rows = conn.execute(
                """SELECT id, code, name, processing_minutes, processing_time_label,
                          show_on_monitor, is_active
                   FROM service_categories
                   WHERE is_active = 1
                   ORDER BY sort_order ASC, id ASC"""
            ).fetchall()
            ticket_rows = conn.execute(
                """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                          sc.processing_minutes, sc.processing_time_label,
                          c.counter_number, c.label AS counter_label
                   FROM queue_tickets qt
                   JOIN service_categories sc ON sc.id = qt.category_id
                   LEFT JOIN counters c ON c.id = qt.counter_id
                   WHERE qt.queue_date = ?
                   ORDER BY qt.created_at ASC, qt.rowid ASC""",
                (today,),
            ).fetchall()
            settings_row = conn.execute("SELECT * FROM monitor_settings WHERE id = 1").fetchone()
            draft_media_rows = conn.execute(
                """SELECT id, title, media_type, url, duration_seconds,
                          schedule_start, schedule_end, display_order
                   FROM monitor_media
                   WHERE is_active = 1
                   ORDER BY display_order ASC, id ASC"""
            ).fetchall()

        categories = [_parse_category(dict(r)) for r in cat_rows]
        tickets = rows_to_dicts(ticket_rows)
        now_serving = [t for t in tickets if t["status"] in {"CALLED", "SERVING"}]
        waiting = [t for t in tickets if t["status"] == "WAITING"]

        shown_cats = [c for c in categories if c["show_on_monitor"]] or categories
        category_cards = []
        for cat in shown_cats:
            serving_for_cat = [t for t in now_serving if t["category_code"] == cat["code"]]
            current_ticket = serving_for_cat[-1] if serving_for_cat else None
            up_next = next((t for t in waiting if t["category_code"] == cat["code"]), None)
            category_cards.append(
                {
                    "code": cat["code"],
                    "name": cat["name"],
                    "processing_time_label": cat["processing_time_label"],
                    "current_ticket": current_ticket,
                    "up_next_ticket": up_next,
                }
            )

        sdict = dict(settings_row) if settings_row else {}
        if preview_draft:
            active_settings = {
                "announcement_text": sdict.get("draft_announcement") or "Welcome to City PESO Carmona!",
                "slide_duration_seconds": int(sdict.get("draft_slide_seconds") or 8),
                "transition_effect": sdict.get("draft_transition_effect") or "cascade",
                "visible_panel_count": max(1, min(4, int(sdict.get("draft_panel_count") or 4))),
                "voice_enabled": bool(sdict.get("draft_voice_enabled", 1)),
                "chime_style": sdict.get("draft_chime_style") or "chime",
            }
            media_list = [m for m in rows_to_dicts(draft_media_rows) if _media_within_schedule(m, today)]
        else:
            active_settings = {
                "announcement_text": sdict.get("announcement_text") or "Welcome to City PESO Carmona!",
                "slide_duration_seconds": int(sdict.get("slide_duration_seconds") or 8),
                "transition_effect": sdict.get("transition_effect") or "cascade",
                "visible_panel_count": max(1, min(4, int(sdict.get("visible_panel_count") or 4))),
                "voice_enabled": bool(sdict.get("voice_enabled", 1)),
                "chime_style": sdict.get("chime_style") or "chime",
            }
            published_raw = _parse_json_list(sdict.get("published_media_json"))
            media_list = [m for m in published_raw if isinstance(m, dict) and _media_within_schedule(m, today)]

        return {
            "counters": counters,
            "configured_counters": configured_counters,
            "categories": categories,
            "category_cards": category_cards,
            "now_serving": now_serving,
            "upcoming": waiting[:30],
            "waiting_count": len(waiting),
            "completed_count": sum(1 for t in tickets if t["status"] == "COMPLETED"),
            "monitor_settings": active_settings,
            "monitor_meta": sdict,
            "monitor_media": media_list,
            "dsa_summary": {
                "hash_map_size": len(self.ticket_map),
                "undo_stack_size": self.undo_stack.size,
                "service_flow_graph": self.service_flow_graph.to_dict(),
            },
        }


queue_engine = QueueEngine()
