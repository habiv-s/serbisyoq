from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.main import app
from app.services.audit import list_audit_logs


@pytest.fixture()
def client(tmp_path: Path):
    test_db = tmp_path / "test_supervisor_counters.db"
    db.configure(test_db)
    with TestClient(app) as test_client:
        yield test_client
    db.configure(settings.db_path)


def _login_supervisor(client: TestClient):
    res = client.post(
        "/admin/login",
        data={
            "username": settings.default_admin_username,
            "password": settings.default_admin_password,
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    return res


def _submit_portal_ticket(client: TestClient, code: str, name: str):
    return client.post(
        "/portal/confirm",
        data={
            "category_code": code,
            "applicant_name": name,
            "date_of_birth": "1999-04-10",
            "phone_number": "09171234567",
            "email": "applicant@example.com",
            "address_line": "Lot 1",
            "street": "Main St",
            "barangay": "Maduya",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
            "purpose_notes": "",
        },
        follow_redirects=False,
    )


def test_zero_initial_counters_unified_supervisor_tab_and_staff_limits(client: TestClient):
    dash = _login_supervisor(client)
    # Unified Supervisor Dashboard & Service Assignment in ONE tab, starting with 0 counters
    assert "Counter Monitoring &amp; Service Assignment" in dash.text
    assert "No Counters Configured Yet" in dash.text
    assert client.get("/monitor/state").json()["panel_count"] == 0

    # Visiting ?tab=assignments merges seamlessly into the single Supervisor tab
    merged = client.get("/admin?tab=assignments")
    assert "Counter Monitoring &amp; Service Assignment" in merged.text

    # Add all 4 counters via + Add Counter
    client.post("/admin/counters/add", data={"assigned_codes": ["J", "E"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["L", "S"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["R", "P", "K", "O"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["C", "D"]})

    # Cannot add a 5th counter
    fifth_counter = client.post("/admin/counters/add", follow_redirects=True)
    assert "Maximum of 4 counters are already configured" in fifth_counter.text

    # Verify Supervisor is separate from the 4 counters (assigned_counter_id IS NULL)
    with db.get_conn() as conn:
        sup = conn.execute("SELECT * FROM staff_users WHERE role = 'ADMIN'").fetchone()
        assert sup is not None
        assert sup["assigned_counter_id"] is None

    # Reject creating a second Supervisor (ADMIN) account
    dup_admin = client.post(
        "/admin/general/users/create",
        data={
            "username": "second.supervisor",
            "full_name": "Second Boss",
            "role": "ADMIN",
            "assigned_counter_id": "",
            "password": "password123",
        },
        follow_redirects=True,
    )
    assert "Only 1 Supervisor account is allowed" in dup_admin.text

    # Create 4 Staff Counter accounts (one per counter 1..4)
    for cnum, uname in [(1, "staff.c1"), (2, "staff.c2"), (3, "staff.c3"), (4, "staff.c4")]:
        ok_res = client.post(
            "/admin/supervisor/staff/create",
            data={
                "username": uname,
                "full_name": f"Officer Counter {cnum}",
                "assigned_counter_id": str(cnum),
                "password": "password123",
            },
            follow_redirects=True,
        )
        assert "Created Staff Counter account" in ok_res.text
        assert uname in ok_res.text

    # Reject creating a 5th Staff Counter account
    fifth_staff = client.post(
        "/admin/supervisor/staff/create",
        data={
            "username": "staff.c5",
            "full_name": "Fifth Officer",
            "assigned_counter_id": "1",
            "password": "password123",
        },
        follow_redirects=True,
    )
    assert "Maximum of 4 Staff Counter accounts reached" in fifth_staff.text

    # Edit & deactivate Counter 1 staff -> Counter 1 becomes Unavailable & hides Counter 1 services on Portal
    with db.get_conn() as conn:
        c1_user = conn.execute("SELECT id FROM staff_users WHERE username = 'staff.c1'").fetchone()

    edit_res = client.post(
        f"/admin/supervisor/staff/{c1_user['id']}/update",
        data={
            "username": "staff.c1",
            "full_name": "Senior Officer Counter 1",
            "role": "STAFF",
            "assigned_counter_id": "1",
            "new_password": "",
            "is_active": "1",
        },
        follow_redirects=True,
    )
    assert "Updated Staff Counter account" in edit_res.text

    client.post(f"/admin/supervisor/staff/{c1_user['id']}/toggle-active", follow_redirects=True)
    sup_state = client.get("/admin/supervisor/state").json()
    c1_state = next(c for c in sup_state["counters"] if c["counter_number"] == 1)
    assert c1_state["display_status"] == "Unavailable"

    portal_form = client.get("/portal?step=form")
    assert "Employer Application for Job Fair" not in portal_form.text

    actions = {log["action"] for log in list_audit_logs(40)}
    assert {"ADD_COUNTER", "CREATE_STAFF_ACCOUNT", "EDIT_STAFF_ACCOUNT", "DEACTIVATE_STAFF_ACCOUNT"}.issubset(actions)


def test_fair_routing_service_transfer_ticket_preservation_and_clean_tv(client: TestClient):
    _login_supervisor(client)

    # Add Counters 1..4
    client.post("/admin/counters/add", data={"assigned_codes": ["J", "E"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["L", "S"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["R", "P"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["C", "D"]})

    # Share service 'J' across Counter 1 and Counter 2
    share_res = client.post(
        "/admin/assignments/transfer",
        data={
            "service_code": "J",
            "from_counter_id": "1",
            "to_counter_id": "2",
            "mode": "share",
        },
        follow_redirects=True,
    )
    assert "Shared service from Counter 1 to Counter 2" in share_res.text

    # Prevent conflicting self-transfer
    bad_transfer = client.post(
        "/admin/assignments/transfer",
        data={
            "service_code": "J",
            "from_counter_id": "1",
            "to_counter_id": "1",
            "mode": "move",
        },
        follow_redirects=True,
    )
    assert "must be different" in bad_transfer.text

    # Submit 3 'J' tickets on Public Portal -> Least-Loaded + Round-Robin across Counters 1 & 2
    _submit_portal_ticket(client, "J", "Applicant One")
    _submit_portal_ticket(client, "J", "Applicant Two")
    _submit_portal_ticket(client, "J", "Applicant Three")

    with db.get_conn() as conn:
        j_rows = conn.execute(
            "SELECT queue_number, counter_id FROM queue_tickets ORDER BY queue_number ASC"
        ).fetchall()
    assert [r["queue_number"] for r in j_rows] == ["J-001", "J-002", "J-003"]
    assert j_rows[0]["counter_id"] == 1
    assert j_rows[1]["counter_id"] == 2
    assert j_rows[2]["counter_id"] == 1

    # Deactivate Counter 1 -> new 'J' ticket routes to Counter 2 & existing tickets are preserved
    client.post(
        "/admin/counters/1/toggle-status",
        data={"target_status": "OFFLINE", "return_tab": "supervisor"},
    )
    _submit_portal_ticket(client, "J", "Applicant Four")

    with db.get_conn() as conn:
        all_j = conn.execute(
            "SELECT queue_number, counter_id FROM queue_tickets ORDER BY queue_number ASC"
        ).fetchall()
    assert len(all_j) == 4
    assert all_j[3]["counter_id"] == 2

    # TV Monitor shows Counter Number + Status ONLY (no services listed), and adapts 4 -> 3 -> 2 -> 1 -> 0
    tv_html = client.get("/monitor").text
    assert "layout-count-4" in tv_html
    assert "Counter 1" in tv_html
    assert "Employer Application for Job Fair" not in tv_html

    client.post("/admin/call-next", data={"counter_id": "2"})
    state_serving = client.get("/monitor/state").json()
    c2_panel = next(p for p in state_serving["counters"] if p["counter_number"] == 2)
    assert c2_panel["display_status"] == "Serving"
    assert c2_panel["current_display"] == "J 001"

    client.post("/admin/counters/4/configure", data={"is_configured": "0"})
    assert client.get("/monitor/state").json()["panel_count"] == 3

    client.post("/admin/counters/3/configure", data={"is_configured": "0"})
    assert client.get("/monitor/state").json()["panel_count"] == 2

    client.post("/admin/counters/1/configure", data={"is_configured": "0"})
    assert client.get("/monitor/state").json()["panel_count"] == 1

    client.post("/admin/counters/2/configure", data={"is_configured": "0"})
    assert client.get("/monitor/state").json()["panel_count"] == 0


def test_counter_staff_dashboard_permissions_and_login_logout_tv_sync(client: TestClient):
    _login_supervisor(client)
    client.post("/admin/counters/add", data={"assigned_codes": ["J", "E"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["L", "S"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["R", "P"]})
    client.post(
        "/admin/supervisor/staff/create",
        data={
            "username": "staff.c3",
            "full_name": "Counter 3 Officer",
            "assigned_counter_id": "3",
            "password": "peso-staff-2026",
        },
    )
    client.post("/admin/logout")

    # Submit tickets for Counter 3 ('P') and Counter 1 ('J')
    _submit_portal_ticket(client, "P", "Student Applicant")
    _submit_portal_ticket(client, "J", "Employer Applicant")

    # Login as Counter 3 Staff
    staff_dash = client.post(
        "/admin/login",
        data={"username": "staff.c3", "password": "peso-staff-2026"},
        follow_redirects=True,
    )
    assert staff_dash.status_code == 200
    assert "Counter 3 Workstation" in staff_dash.text
    assert "P 001" in staff_dash.text
    assert "J 001" not in staff_dash.text

    # Staff cannot access Supervisor Dashboard or modify counter assignments
    assert "Administrator role is required" in client.get("/admin?tab=supervisor").text
    assert client.get("/admin/supervisor/state").status_code == 403
    blocked_assign = client.post(
        "/admin/counters/3/update",
        data={"status": "ONLINE", "assigned_codes": ["J"]},
        follow_redirects=True,
    )
    assert "Administrator role is required" in blocked_assign.text

    # Staff cannot act on Counter 1's ticket
    cross_skip = client.post("/admin/tickets/J-001/skip", follow_redirects=True)
    assert "assigned to Counter 1" in cross_skip.text

    # Staff calls next -> Serving, recalls, marks completed -> Available
    call_res = client.post("/admin/call-next", follow_redirects=True)
    assert "Called P 001 to Counter 3" in call_res.text
    assert client.get("/monitor/state").json()["counters"][2]["display_status"] == "Serving"

    recall_res = client.post("/admin/tickets/P-001/recall", follow_redirects=True)
    assert "Recalled P 001" in recall_res.text

    done_res = client.post("/admin/tickets/P-001/complete", follow_redirects=True)
    assert "Marked P 001 as Done" in done_res.text
    assert client.get("/monitor/state").json()["counters"][2]["display_status"] == "Available"

    # Staff logout sets Counter 3 to Unavailable
    client.post("/admin/logout")
    _login_supervisor(client)
    assert client.get("/monitor/state").json()["counters"][2]["display_status"] == "Unavailable"
