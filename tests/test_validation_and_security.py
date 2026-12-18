import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.main import app


@pytest.fixture()
def client(tmp_path: Path):
    test_db = tmp_path / "test_validation_security.db"
    db.configure(test_db)
    with TestClient(app) as test_client:
        yield test_client
    db.configure(settings.db_path)


def _setup_open_counter(client: TestClient) -> None:
    client.post(
        "/admin/login",
        data={
            "username": settings.default_admin_username,
            "password": settings.default_admin_password,
        },
    )
    client.post("/admin/counters/add", data={"assigned_codes": ["R", "P", "O"]})


def test_strict_application_form_format_validation_and_confirm_guard(client: TestClient):
    _setup_open_counter(client)

    base_valid = {
        "applicant_name": "Maria Clara Santos",
        "date_of_birth": "2001-08-15",
        "phone_number": "0917-555-1234",
        "email": "Maria.Santos@Example.com",
        "address_line": "Blk 8 Lot 3",
        "street": "Rizal Ave.",
        "barangay": "Brgy. Cabilang Baybay",
        "city": "Carmona",
        "province": "Cavite",
        "country": "Philippines",
        "purpose_choice": "R",
        "other_purpose_text": "",
    }

    # 1. Reject lowercase first name / uncapitalized surname
    lower_first = client.post("/portal/review", data={**base_valid, "applicant_name": "maria Clara Santos"})
    assert lower_first.status_code == 400
    assert "capital letter" in lower_first.text

    lower_last = client.post("/portal/review", data={**base_valid, "applicant_name": "Maria clara santos"})
    assert lower_last.status_code == 400
    assert "capital letter" in lower_last.text

    # 2. Reject letters hidden inside phone number
    bad_phone = client.post("/portal/review", data={**base_valid, "phone_number": "abc09175551234"})
    assert bad_phone.status_code == 400
    assert "valid Philippine mobile number" in bad_phone.text

    # 3. Reject missing / invalid / future / underage date_of_birth
    missing_dob = client.post("/portal/review", data={**base_valid, "date_of_birth": ""})
    assert missing_dob.status_code == 400
    assert "Date of Birth" in missing_dob.text or "at least 10 characters" in missing_dob.text

    bad_dob = client.post("/portal/review", data={**base_valid, "date_of_birth": "2099-01-01"})
    assert bad_dob.status_code == 400
    assert "Date of Birth" in bad_dob.text

    missing_prov = client.post("/portal/review", data={**base_valid, "province": ""})
    assert missing_prov.status_code == 400

    missing_country = client.post("/portal/review", data={**base_valid, "country": ""})
    assert missing_country.status_code == 400

    # 4. Reject formula-injection or script characters in name
    bad_name = client.post("/portal/review", data={**base_valid, "applicant_name": "=CMD() Hack"})
    assert bad_name.status_code == 400
    assert "capital letter" in bad_name.text or "Full Name" in bad_name.text

    # 5. Reject numeric-only city or province
    bad_city = client.post("/portal/review", data={**base_valid, "city": "12345"})
    assert bad_city.status_code == 400
    assert "City" in bad_city.text

    bad_prov = client.post("/portal/review", data={**base_valid, "province": "12345"})
    assert bad_prov.status_code == 400
    assert "Province" in bad_prov.text

    # 6. Direct POST to /portal/confirm cannot bypass format validation
    bypass = client.post(
        "/portal/confirm",
        data={
            "category_code": "R",
            "applicant_name": "=SUM(1,2)",
            "date_of_birth": "not-a-date",
            "phone_number": "12345",
            "email": "bad..email@test.com",
            "address_line": "Lot 1",
            "street": "Main St",
            "barangay": "Maduya",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
        },
        follow_redirects=False,
    )
    assert bypass.status_code == 303
    assert "error=" in bypass.headers["location"]

    # Direct POST to /portal/confirm without date_of_birth fails FastAPI Form validation (422)
    missing_confirm_dob = client.post(
        "/portal/confirm",
        data={
            "category_code": "R",
            "applicant_name": "Maria Clara Santos",
            "phone_number": "09175551234",
            "email": "maria@example.com",
            "address_line": "Lot 1",
            "street": "Main St",
            "barangay": "Maduya",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
        },
        follow_redirects=False,
    )
    assert missing_confirm_dob.status_code == 422

    # 7. Support +639..., +63 9..., 9..., and 09... formats and render 3-column Requirements table (✓ copies / ✕)
    for ph_variant in ("+63 917 555 1234", "9175551234", "0917-555-1234"):
        ok_review = client.post("/portal/review", data={**base_valid, "phone_number": ph_variant})
        assert ok_review.status_code == 200
        assert "+639175551234" in ok_review.text
        assert "maria.santos@example.com" in ok_review.text
        # Verify 3-column Documentary Requirements table (no Where column) with ✓ copy count & ✕
        assert "Requirements" in ok_review.text
        assert "Photocopy" in ok_review.text
        assert "Original" in ok_review.text
        assert ">Where<" not in ok_review.text
        assert "✓ 1 copy" in ok_review.text
        assert "✕" in ok_review.text
        assert "Bio-data / Resume / CV" in ok_review.text

    # 8. Verify SPES ('P') shows '✓ 2 copies' and '✓ 2 pcs'
    spes_review = client.post("/portal/review", data={**base_valid, "purpose_choice": "P"})
    assert spes_review.status_code == 200
    assert "✓ 2 copies" in spes_review.text
    assert "✓ 2 pcs" in spes_review.text


def test_private_applicants_fk_alignment_hashed_sessions_lockout_and_pii_audit(client: TestClient):
    _setup_open_counter(client)

    res = client.post(
        "/portal/confirm",
        data={
            "category_code": "R",
            "applicant_name": "Jose P. Rizal",
            "date_of_birth": "1995-06-19",
            "phone_number": "09181239876",
            "email": "jose.rizal@carmona.ph",
            "address_line": "Unit 4B",
            "street": "Bonifacio St.",
            "barangay": "Brgy. Poblacion",
            "city": "Carmona",
            "province": "Cavite",
            "country": "Philippines",
            "purpose_notes": "",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert "R 001" in res.text

    with db.get_conn() as conn:
        t_row = conn.execute(
            "SELECT id, applicant_id FROM queue_tickets WHERE queue_number = 'R-001'"
        ).fetchone()
        assert t_row is not None
        assert t_row["applicant_id"] is not None

        a_row = conn.execute(
            "SELECT * FROM applicants WHERE id = ?", (t_row["applicant_id"],)
        ).fetchone()
        assert a_row is not None
        assert a_row["full_name"] == "Jose P. Rizal"
        assert a_row["phone_e164"] == "+639181239876"
        assert a_row["email"] == "jose.rizal@carmona.ph"

        # Foreign key ON DELETE RESTRICT protects private applicant row while linked to ticket
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM applicants WHERE id = ?", (a_row["id"],))

        # Session token stored in DB is a 64-char SHA-256 hex digest, not raw cookie value
        sess = conn.execute("SELECT session_token, expires_at FROM staff_sessions LIMIT 1").fetchone()
        assert sess is not None
        assert re.match(r"^[0-9a-f]{64}$", sess["session_token"])
        assert sess["expires_at"] is not None

    # Inspecting PII details & exporting CSV records entries in pii_access_logs
    client.get("/admin?tab=queue&status=ALL&detail_ticket=R-001")
    client.get("/admin/export?format=csv")

    with db.get_conn() as conn:
        pii_logs = conn.execute(
            "SELECT access_type, applicant_id, ticket_id FROM pii_access_logs ORDER BY id ASC"
        ).fetchall()
    access_types = [r["access_type"] for r in pii_logs]
    assert "VIEW_DETAILS" in access_types
    assert "EXPORT_CSV" in access_types

    # Create staff account & verify 5 failed attempts trigger brute-force lockout
    client.post(
        "/admin/supervisor/staff/create",
        data={
            "username": "officer1",
            "full_name": "Counter 1 Officer",
            "assigned_counter_id": "1",
            "password": "StrongPassword123",
        },
    )
    client.post("/admin/logout")

    for _ in range(5):
        fail_res = client.post(
            "/admin/login", data={"username": "officer1", "password": "wrong-password"}
        )
        assert fail_res.status_code == 401

    # 6th attempt with the CORRECT password is blocked while locked_until is active
    locked_res = client.post(
        "/admin/login",
        data={"username": "officer1", "password": "StrongPassword123"},
        follow_redirects=False,
    )
    assert locked_res.status_code == 401
