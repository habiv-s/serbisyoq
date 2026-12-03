import argparse
import os
import polars as pl
import psycopg
from fastapi import FastAPI, Query
from fastapi.responses import Response

from pipelines.validator import clean_tickets_df
from pipelines.metrics import compute_operational_metrics
from pipelines.dole_exporter import generate_dole_csv_bytes, generate_dole_excel_bytes

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://serbisyoq:serbisyoq_dev_password@localhost:5432/serbisyoq",
)

app = FastAPI(title="SerbisyoQ Analytics Service", version="1.0.0")


def fetch_tickets_df() -> pl.DataFrame:
    query = """
        SELECT
            qt.id::text AS id,
            qt.queue_number,
            qt.queue_date,
            sc.code AS category_code,
            sc.name AS category_name,
            qt.applicant_name,
            qt.applicant_type,
            qt.phone_number,
            qt.status,
            qt.created_at,
            qt.called_at,
            qt.completed_at
        FROM queue_tickets qt
        JOIN service_categories sc ON sc.id = qt.category_id
        ORDER BY qt.created_at ASC
    """
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(query)
            rows = cur.fetchall()
            cols = [desc.name for desc in cur.description]

    if not rows:
        return pl.DataFrame(
            schema={
                "id": pl.Utf8,
                "queue_number": pl.Utf8,
                "queue_date": pl.Date,
                "category_code": pl.Utf8,
                "category_name": pl.Utf8,
                "applicant_name": pl.Utf8,
                "applicant_type": pl.Utf8,
                "phone_number": pl.Utf8,
                "status": pl.Utf8,
                "created_at": pl.Datetime(time_zone="UTC"),
                "called_at": pl.Datetime(time_zone="UTC"),
                "completed_at": pl.Datetime(time_zone="UTC"),
            }
        )

    return pl.DataFrame(rows, schema=cols, orient="row")


@app.get("/health")
def health():
    return {"status": "ok", "service": "serbisyoq-analytics"}


@app.get("/metrics")
def get_metrics():
    df = clean_tickets_df(fetch_tickets_df())
    return compute_operational_metrics(df)


@app.get("/export/dole")
def export_dole(format: str = Query(default="xlsx", pattern="^(xlsx|csv)$")):
    df = clean_tickets_df(fetch_tickets_df())
    if format == "csv":
        return Response(
            content=generate_dole_csv_bytes(df),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="serbisyoq_dole_report.csv"'},
        )
    return Response(
        content=generate_dole_excel_bytes(df),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="serbisyoq_dole_report.xlsx"'},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SerbisyoQ Analytics CLI / Server")
    parser.add_argument("--export", choices=["csv", "xlsx"], help="Export DOLE report to stdout/file")
    parser.add_argument("--out", default="serbisyoq_dole_report.xlsx", help="Output file path")
    args = parser.parse_args()

    if args.export:
        cleaned = clean_tickets_df(fetch_tickets_df())
        payload = (
            generate_dole_csv_bytes(cleaned)
            if args.export == "csv"
            else generate_dole_excel_bytes(cleaned)
        )
        with open(args.out, "wb") as f:
            f.write(payload)
        print(f"Exported DOLE report to {args.out}")
    else:
        import uvicorn

        uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("ANALYTICS_PORT", "8000")))
