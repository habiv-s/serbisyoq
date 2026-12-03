from datetime import date, datetime, timezone
import polars as pl

from pipelines.validator import clean_tickets_df, normalize_ph_phone
from pipelines.metrics import compute_operational_metrics
from pipelines.dole_exporter import generate_dole_csv_bytes, generate_dole_excel_bytes


def test_normalize_ph_phone():
    assert normalize_ph_phone("09171234567") == "+639171234567"
    assert normalize_ph_phone("639171234567") == "+639171234567"
    assert normalize_ph_phone("+639171234567") == "+639171234567"
    assert normalize_ph_phone("0917-123-4567") == "+639171234567"


def test_clean_and_metrics_and_export():
    t0 = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 12, 2, 9, 10, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 2, 9, 25, tzinfo=timezone.utc)

    df = pl.DataFrame(
        {
            "id": ["1", "2", "3"],
            "queue_number": ["P-001", "P-002", "S-001"],
            "queue_date": [date(2026, 12, 2)] * 3,
            "category_code": ["P", "P", "S"],
            "category_name": ["Job Placement", "Job Placement", "SPES"],
            "applicant_name": [" Juan ", "Juan", "Maria"],
            "applicant_type": ["JOBSEEKER", "JOBSEEKER", "STUDENT"],
            "phone_number": ["09171234567", "+639171234567", "09181112222"],
            "status": ["COMPLETED", "COMPLETED", "SKIPPED"],
            "created_at": [t0, t0, t0],
            "called_at": [t1, t1, t1],
            "completed_at": [t2, t2, None],
        }
    )

    cleaned = clean_tickets_df(df)
    assert cleaned.height == 2  # Deduplicated repeat same-day P ticket for 09171234567
    assert cleaned["is_valid_phone"].all()

    metrics = compute_operational_metrics(cleaned)
    assert metrics["total_tickets"] == 2
    assert metrics["completed_tickets"] == 1
    assert metrics["skipped_tickets"] == 1
    assert metrics["avg_wait_minutes"] == 10.0
    assert metrics["avg_service_minutes"] == 15.0

    csv_bytes = generate_dole_csv_bytes(cleaned)
    assert b"P-001" in csv_bytes
    xlsx_bytes = generate_dole_excel_bytes(cleaned)
    assert len(xlsx_bytes) > 0
