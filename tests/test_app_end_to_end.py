from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.main import app


@pytest.fixture()
def client(tmp_path: Path):
    test_db = tmp_path / "test_serbisyoq.db"
    db.configure(test_db)
    with TestClient(app) as test_client:
        yield test_client
    db.configure(settings.db_path)


def _login_supervisor(client: TestClient):
    return client.post(
        "/admin/login",
        data={
            "username": settings.default_admin_username,
            "password": settings.default_admin_password,
        },
        follow_redirects=True,
    )


def test_end_to_end_portal_queue_and_exports(client: TestClient):
    # 1. Health & Initial 0-Counter State
    assert client.get("/api/health").json()["service"] == "serbisyoq-python"
    welcome = client.get("/portal")
    assert welcome.status_code == 200
    assert "Welcome to SerbisyoQ" in welcome.text

    # Before Supervisor configures any counter, no services are open on the portal
    empty_form = client.get("/portal?step=form")
    assert "No PESO Service Counters Currently Open" in empty_form.text

    # Purpose of Visit is at the last part (Section 3) of the Application Form
    idx_details = empty_form.text.index("1. Applicant")
    idx_address = empty_form.text.index("2. Complete Address")
    idx_purpose = empty_form.text.index("3. Purpose of Visit")
    assert idx_details < idx_address < idx_purpose
    assert 'id="ph-address-cascade"' in empty_form.text
    assert 'id="addr-country"' in empty_form.text
    assert 'id="addr-province"' in empty_form.text
    assert 'id="addr-city"' in empty_form.text
    assert 'id="addr-barangay"' in empty_form.text
    loc_res = client.get("/static/data/ph_locations.json")
    assert loc_res.status_code == 200
    loc_json = loc_res.json()
    assert "Philippines" in loc_json
    assert "Cavite" in loc_json["Philippines"]
    assert "Carmona" in loc_json["Philippines"]["Cavite"]
    assert "Maduya" in loc_json["Philippines"]["Cavite"]["Carmona"]

    # Supervisor logs in and adds Counter 1 with R, P, K, O services checked
    login = _login_supervisor(client)
    assert login.status_code == 200
    assert "Queue Management" in login.text
    client.post("/admin/counters/add", data={"assigned_codes": ["R", "P", "K", "O"]})

    # 2. Submit Application Form ("OTHERS" -> auto-categorized to 'P' SPES)
    review = client.post(
        "/portal/review",
        data={
            "applicant_name": "Juan M. Dela Cruz",
            "date_of_birth": "2004-05-15",
            "phone_number": "09171234567",
            "email": "juan.delacruz@gmail.com",
            "address_line": "Blk 4 Lot 12",
            "street": "J.M. Loyola St.",
            "barangay": "Maduya",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
            "purpose_choice": "OTHERS",
            "other_purpose_text": "Applying for DOLE-SPES student summer job",
        },
    )
    assert review.status_code == 200
    assert "Special Program for Employment of Students (SPES) Application" in review.text

    # 3. Confirm & Generate Ticket -> P-001 (automatically routed to Counter 1)
    confirm = client.post(
        "/portal/confirm",
        data={
            "category_code": "P",
            "applicant_name": "Juan M. Dela Cruz",
            "date_of_birth": "2004-05-15",
            "phone_number": "09171234567",
            "email": "juan.delacruz@gmail.com",
            "address_line": "Blk 4 Lot 12",
            "street": "J.M. Loyola St.",
            "barangay": "Maduya",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
            "purpose_notes": "Applying for DOLE-SPES student summer job",
        },
        follow_redirects=True,
    )
    assert confirm.status_code == 200
    assert "P 001" in confirm.text

    # 4. Create a second ticket R-001 to test Void with required reason
    client.post(
        "/portal/confirm",
        data={
            "category_code": "R",
            "applicant_name": "Maria Santos",
            "date_of_birth": "2000-01-20",
            "phone_number": "09181234567",
            "email": "maria@gmail.com",
            "address_line": "Lot 5",
            "street": "Main St.",
            "barangay": "Brgy. Milagrosa",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
            "purpose_notes": "",
        },
    )

    # 5. Call Next on Counter 1 -> Mark as Done -> Applicant Details -> Void R-001 with reason
    call_res = client.post(
        "/admin/call-next",
        data={"counter_id": "1", "category_filter": "ALL", "status_filter": "ACTIVE"},
        follow_redirects=True,
    )
    assert "Called P 001" in call_res.text

    comp_res = client.post(
        "/admin/tickets/P-001/complete",
        data={"counter_id": "1", "category_filter": "ALL", "status_filter": "ALL"},
        follow_redirects=True,
    )
    assert "Marked P 001 as Done" in comp_res.text

    bad_void = client.post(
        "/admin/tickets/R-001/void",
        data={"cancel_reason": "", "counter_id": "1"},
        follow_redirects=True,
    )
    assert "reason is required" in bad_void.text

    good_void = client.post(
        "/admin/tickets/R-001/void",
        data={"cancel_reason": "Missing valid ID", "counter_id": "1", "status_filter": "ALL"},
        follow_redirects=True,
    )
    assert "Voided R 001" in good_void.text

    detail_page = client.get("/admin?tab=queue&status=ALL&detail_ticket=P-001")
    assert detail_page.status_code == 200
    assert "Maduya, Carmona, Cavite, Philippines" in detail_page.text

    done_portal = client.get("/portal?ticket=P-001")
    assert "Thank You for Visiting PESO!" in done_portal.text

    # 6. Analytics & DOLE Exports
    analytics_page = client.get("/admin?tab=analytics&period=daily")
    assert analytics_page.status_code == 200
    assert "Applicant Volume Trend (Line)" in analytics_page.text
    assert "Queue Status Breakdown (Donut)" in analytics_page.text
    assert "Volume by PESO Service (Bar)" in analytics_page.text
    assert "Peak Arrival Heatmap" in analytics_page.text

    assert client.get("/admin/export?format=csv").content.startswith(b"id,queue_number")
    assert len(client.get("/admin/export?format=xlsx").content) > 200
    assert client.get("/admin/export?format=pdf").content.startswith(b"%PDF-1.4")

    arch_res = client.post(
        "/admin/archive-year",
        data={"year": "2025", "notes": "Annual year-end lock"},
        follow_redirects=True,
    )
    assert "Year 2025 has been locked" in arch_res.text


def test_core_business_rules_draft_isolation_dynamic_availability_and_roles(client: TestClient):
    unauth_tv = client.get("/monitor", follow_redirects=False)
    assert unauth_tv.status_code == 302
    assert "/admin/login?next=/monitor" in unauth_tv.headers["location"]
    assert client.get("/monitor/state").status_code == 401

    _login_supervisor(client)

    # Starts with 0 configured counters -> Live TV shows 0 panels (no empty cards)
    assert client.get("/monitor/state").json()["panel_count"] == 0

    # Add 4 counters so we can test draft_panel_count isolation (4 live vs 2 draft)
    client.post("/admin/counters/add", data={"assigned_codes": ["J", "E"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["L", "S"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["R", "P"]})
    client.post("/admin/counters/add", data={"assigned_codes": ["C", "D"]})

    # Live TV shows Counter numbers WITHOUT listing service names on the TV cards
    live_tv = client.get("/monitor")
    assert live_tv.status_code == 200
    assert "Counter 1" in live_tv.text
    assert "Employer Application for Job Fair" not in live_tv.text

    # Draft Isolation on TV Monitor
    client.post(
        "/admin/display/draft-settings",
        data={
            "draft_announcement": "UNPUBLISHED DRAFT BANNER 123",
            "draft_slide_seconds": "10",
            "draft_transition_effect": "fade",
            "draft_panel_count": "2",
            "draft_chime_style": "airport",
            "draft_voice_enabled": "1",
        },
    )
    live_tv_before_pub = client.get("/monitor")
    assert "UNPUBLISHED DRAFT BANNER 123" not in live_tv_before_pub.text
    assert 'data-effect="cascade"' in live_tv_before_pub.text
    assert client.get("/monitor/state").json()["panel_count"] == 4

    draft_tv = client.get("/monitor?preview=draft")
    assert "UNPUBLISHED DRAFT BANNER 123" in draft_tv.text
    assert 'data-effect="fade"' in draft_tv.text
    assert client.get("/monitor/state?preview=draft").json()["panel_count"] == 2

    client.post("/admin/display/publish")
    live_tv_after = client.get("/monitor")
    assert "UNPUBLISHED DRAFT BANNER 123" in live_tv_after.text
    assert 'data-effect="fade"' in live_tv_after.text
    assert 'data-chime-style="airport"' in live_tv_after.text
    assert 'data-voice-enabled="1"' in live_tv_after.text
    assert "Full Screen" in live_tv_after.text
    assert client.get("/monitor/state").json()["panel_count"] == 2

    # Sequential Prefix ('A') + Dynamic Availability + Delete Protection
    svc_page = client.get("/admin?tab=services")
    assert 'value="A"' in svc_page.text

    client.post(
        "/admin/services/create",
        data={
            "code": "",
            "name": "Career Coaching Service",
            "processing_minutes": "25",
            "required_docs_text": "Valid ID",
            "show_on_monitor": "1",
        },
    )
    portal_before = client.get("/portal?step=form")
    assert "Career Coaching Service" not in portal_before.text

    # Assign Counter 1 to ['J', 'E', 'A'] via the Supervisor Counter Services Checklist
    client.post(
        "/admin/counters/1/update",
        data={"status": "ONLINE", "assigned_codes": ["J", "E", "A"]},
    )
    portal_after = client.get("/portal?step=form")
    assert "Career Coaching Service" in portal_after.text
    assert "[A]" not in portal_after.text

    client.post(
        "/portal/confirm",
        data={
            "category_code": "A",
            "applicant_name": "Test User",
            "date_of_birth": "1998-03-10",
            "phone_number": "09179998888",
            "email": "test@gmail.com",
            "address_line": "1",
            "street": "St",
            "barangay": "Brgy",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
        },
    )
    with db.get_conn() as conn:
        cat_a_id = conn.execute("SELECT id FROM service_categories WHERE code = 'A'").fetchone()["id"]

    del_attempt = client.post(f"/admin/services/{cat_a_id}/delete", follow_redirects=True)
    assert "Cannot delete" in del_attempt.text
    assert "Career Coaching Service" in del_attempt.text

    # Dark Mode & Audit Logs
    pref_res = client.post(
        "/admin/general/preferences",
        data={
            "appearance": "dark",
            "timezone": "Asia/Manila",
            "date_format": "MM/DD/YYYY",
            "sound_enabled": "1",
            "default_admin_page": "supervisor",
        },
        follow_redirects=True,
    )
    assert 'data-theme="dark"' in pref_res.text
    assert "PUBLISH_TV_DISPLAY" in pref_res.text

    # Create a Staff Counter account for Counter 3 and verify role restriction
    client.post(
        "/admin/supervisor/staff/create",
        data={
            "username": "staff",
            "full_name": "Counter 3 Officer",
            "assigned_counter_id": "3",
            "password": "peso-staff-2026",
        },
    )
    client.post("/admin/logout")
    client.post("/admin/login", data={"username": "staff", "password": "peso-staff-2026"})
    staff_attempt = client.get("/admin?tab=general")
    assert "Administrator role is required" in staff_attempt.text
