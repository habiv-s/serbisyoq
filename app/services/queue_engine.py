"""Queue orchestration engine backed by SQLite + Python DSA + Core Business Rules."""

from __future__ import annotations

import json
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
from app.utils import normalize_ph_phone, normalize_queue_number, now_str, today_str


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
    out["required_docs"] = [str(x) for x in _parse_json_list(out.get("required_docs"))]
    out["show_on_monitor"] = bool(out.get("show_on_monitor"))
    out["is_active"] = bool(out.get("is_active"))
    return out


def _parse_counter(row_dict: dict[str, Any]) -> dict[str, Any]:
    out = dict(row_dict)
    codes = [str(x).upper() for x in _parse_json_list(out.get("assigned_categories"))]
    if not codes and out.get("default_category_code"):
        codes = [str(out["default_category_code"]).upper()]
    out["assigned_categories"] = codes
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


class QueueEngine:
    def __init__(self) -> None:
        self.ticket_map: dict[str, dict] = {}
        self.category_queues: dict[str, FifoQueue] = {}
        self.undo_stack = UndoStack(max_size=50)
        self.ticket_trie = TicketTrie()
        self.service_flow_graph = ServiceFlowGraph()
        self.counter_slots = CounterSlotArray(capacity=12)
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
        self.counter_slots = CounterSlotArray(capacity=12)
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

    def get_online_covered_codes(self) -> set[str]:
        """Return service category codes covered by at least one ONLINE counter."""
        covered: set[str] = set()
        for c in self.list_counters():
            if c["status"] == "ONLINE":
                covered.update(c["assigned_categories"])
        return covered

    def list_portal_available_categories(self) -> list[dict]:
        """
        Core Business Rule #1 (Dynamic Availability):
        Display services on public portal ONLY when the category is active AND
        at least one ONLINE counter is assigned to that category.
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
        covered = self.get_online_covered_codes()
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
            out.append(cat)
        return out

    def list_counters(self) -> list[dict]:
        with get_conn() as conn:
            rows = conn.execute("SELECT * FROM counters ORDER BY counter_number ASC").fetchall()
        return [_parse_counter(dict(r)) for r in rows]

    def update_counter(
        self,
        counter_id: int,
        *,
        status: str,
        assigned_codes: list[str],
        label: str | None = None,
    ) -> dict:
        clean_status = status if status in {"ONLINE", "PAUSED", "OFFLINE"} else "ONLINE"
        clean_codes = sorted({c.strip().upper() for c in assigned_codes if c.strip()})
        default_code = clean_codes[0] if clean_codes else None

        with get_conn() as conn:
            cur_row = conn.execute("SELECT * FROM counters WHERE id = ?", (counter_id,)).fetchone()
            if cur_row is None:
                raise ValueError("Counter not found")
            next_label = (label or "").strip() or cur_row["label"]
            conn.execute(
                """UPDATE counters
                   SET label = ?, status = ?, default_category_code = ?, assigned_categories = ?
                   WHERE id = ?""",
                (next_label, clean_status, default_code, json.dumps(clean_codes), counter_id),
            )
            updated = conn.execute("SELECT * FROM counters WHERE id = ?", (counter_id,)).fetchone()

        self.hydrate()
        return _parse_counter(dict(updated))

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
        purpose_notes: str = "",
    ) -> tuple[dict, dict]:
        today = today_str()
        if is_year_archived(today):
            raise ValueError("Current reporting year is archived as read-only.")
        now = now_str()
        normalized_phone = normalize_ph_phone(phone_number)
        ticket_id = str(uuid.uuid4())
        upper_code = category_code.strip().upper()

        covered = self.get_online_covered_codes()
        if upper_code not in covered:
            raise ValueError(
                f"Service '{upper_code}' currently has no active counter assigned. Please choose an available service."
            )

        with get_conn() as conn:
            with transaction(conn):
                cat_row = conn.execute(
                    "SELECT * FROM service_categories WHERE code = ? AND is_active = 1",
                    (upper_code,),
                ).fetchone()
                if cat_row is None:
                    raise ValueError(f"Unknown or inactive service category: {category_code}")
                category = _parse_category(dict(cat_row))

                cnt_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM queue_tickets WHERE category_id = ? AND queue_date = ?",
                    (category["id"], today),
                ).fetchone()
                next_seq = int(cnt_row["cnt"]) + 1
                queue_number = f"{category['code']}-{next_seq:03d}"

                conn.execute(
                    """INSERT INTO queue_tickets
                           (id, queue_number, queue_date, category_id, applicant_name, date_of_birth,
                            phone_number, email, address_line, street, barangay, city,
                            purpose_notes, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'WAITING', ?)""",
                    (
                        ticket_id,
                        queue_number,
                        today,
                        category["id"],
                        applicant_name.strip(),
                        (date_of_birth or "").strip() or None,
                        normalized_phone,
                        email.strip().lower(),
                        address_line.strip(),
                        street.strip(),
                        barangay.strip(),
                        city.strip(),
                        purpose_notes.strip(),
                        now,
                    ),
                )
                inserted = conn.execute(
                    """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                              sc.processing_minutes, sc.processing_time_label, sc.required_docs
                       FROM queue_tickets qt
                       JOIN service_categories sc ON sc.id = qt.category_id
                       WHERE qt.id = ?""",
                    (ticket_id,),
                ).fetchone()

        ticket = _parse_category(dict(inserted))
        ticket["counter_number"] = None
        ticket["counter_label"] = None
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
                           SET status = 'COMPLETED', completed_at = ?, processing_seconds = ?, served_by_staff_id = COALESCE(served_by_staff_id, ?)
                           WHERE id = ?""",
                        (now, proc_secs, staff_id, prev_t["id"]),
                    )

                assigned = counter["assigned_categories"]
                if assigned:
                    placeholders = ",".join("?" for _ in assigned)
                    next_row = conn.execute(
                        f"""SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                                   sc.processing_minutes, sc.processing_time_label, sc.required_docs
                            FROM queue_tickets qt
                            JOIN service_categories sc ON sc.id = qt.category_id
                            WHERE qt.queue_date = ? AND qt.status = 'WAITING'
                              AND sc.code IN ({placeholders})
                            ORDER BY qt.created_at ASC, qt.rowid ASC
                            LIMIT 1""",
                        [today, *assigned],
                    ).fetchone()
                else:
                    next_row = None

                # Fallback to oldest waiting ticket across any category if none waiting in assigned
                if next_row is None:
                    next_row = conn.execute(
                        """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                                  sc.processing_minutes, sc.processing_time_label, sc.required_docs
                           FROM queue_tickets qt
                           JOIN service_categories sc ON sc.id = qt.category_id
                           WHERE qt.queue_date = ? AND qt.status = 'WAITING'
                           ORDER BY qt.created_at ASC, qt.rowid ASC
                           LIMIT 1""",
                        (today,),
                    ).fetchone()

                if next_row is None:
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
                "previous_counter_id": None,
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
                called_at = prev["called_at"] or (now if new_status in {"CALLED", "COMPLETED"} else None)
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
                """SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                          sc.processing_minutes, sc.processing_time_label, sc.required_docs,
                          c.counter_number, c.label AS counter_label
                   FROM queue_tickets qt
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

        all_today = rows_to_dicts(rows)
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
        Core Business Rule #3 (Draft Isolation):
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
        with get_conn() as conn:
            cat_rows = conn.execute(
                """SELECT id, code, name, processing_minutes, processing_time_label,
                          show_on_monitor, is_active
                   FROM service_categories
                   WHERE is_active = 1
                   ORDER BY sort_order ASC, id ASC"""
            ).fetchall()
            counter_rows = conn.execute(
                "SELECT * FROM counters ORDER BY counter_number ASC"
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
        counters = [_parse_counter(dict(r)) for r in counter_rows]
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
                "visible_panel_count": max(1, min(8, int(sdict.get("draft_panel_count") or 4))),
                "voice_enabled": bool(sdict.get("draft_voice_enabled", 1)),
                "chime_style": sdict.get("draft_chime_style") or "chime",
            }
            media_list = [m for m in rows_to_dicts(draft_media_rows) if _media_within_schedule(m, today)]
        else:
            active_settings = {
                "announcement_text": sdict.get("announcement_text") or "Welcome to City PESO Carmona!",
                "slide_duration_seconds": int(sdict.get("slide_duration_seconds") or 8),
                "transition_effect": sdict.get("transition_effect") or "cascade",
                "visible_panel_count": max(1, min(8, int(sdict.get("visible_panel_count") or 4))),
                "voice_enabled": bool(sdict.get("voice_enabled", 1)),
                "chime_style": sdict.get("chime_style") or "chime",
            }
            published_raw = _parse_json_list(sdict.get("published_media_json"))
            media_list = [m for m in published_raw if isinstance(m, dict) and _media_within_schedule(m, today)]

        return {
            "counters": counters,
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
