"""Operational metrics, chart series (Line/Bar/Donut/Heatmap), and CSV/Excel/PDF exports."""

from __future__ import annotations

import io
import re
from datetime import date, timedelta

import pandas as pd
import polars as pl

from app.db import get_conn
from app.validators import sanitize_spreadsheet_cell

E164_PH_PATTERN = r"^\+639\d{9}$"

EMPTY_SCHEMA = {
    "id": pl.Utf8,
    "queue_number": pl.Utf8,
    "queue_date": pl.Utf8,
    "category_code": pl.Utf8,
    "category_name": pl.Utf8,
    "applicant_name": pl.Utf8,
    "date_of_birth": pl.Utf8,
    "phone_number": pl.Utf8,
    "email": pl.Utf8,
    "barangay": pl.Utf8,
    "city": pl.Utf8,
    "province": pl.Utf8,
    "country": pl.Utf8,
    "purpose_notes": pl.Utf8,
    "cancel_reason": pl.Utf8,
    "processing_seconds": pl.Int64,
    "status": pl.Utf8,
    "created_at": pl.Utf8,
    "called_at": pl.Utf8,
    "completed_at": pl.Utf8,
}


def resolve_date_range(
    period: str = "daily",
    start_date: str = "",
    end_date: str = "",
    year: int | None = None,
) -> tuple[str, str, str]:
    today = date.today()
    p = (period or "daily").lower()
    if p == "daily":
        s = e = today.isoformat()
        label = f"Daily ({s})"
    elif p == "weekly":
        s = (today - timedelta(days=6)).isoformat()
        e = today.isoformat()
        label = f"Last 7 Days ({s} to {e})"
    elif p == "monthly":
        s = today.replace(day=1).isoformat()
        e = today.isoformat()
        label = f"Month to Date ({s} to {e})"
    elif p == "yearly":
        yr = int(year or today.year)
        s = f"{yr}-01-01"
        e = f"{yr}-12-31"
        label = f"Year {yr}"
    elif p == "custom" and start_date and end_date:
        try:
            d0 = date.fromisoformat(start_date.strip())
            d1 = date.fromisoformat(end_date.strip())
            if d0 > d1:
                d0, d1 = d1, d0
            s, e = d0.isoformat(), d1.isoformat()
            label = f"Custom ({s} to {e})"
        except ValueError:
            s = e = today.isoformat()
            label = f"Daily ({s})"
    else:
        s, e = "2000-01-01", "2099-12-31"
        label = "All Records"
    return s, e, label


def fetch_tickets_df(
    *,
    start_date: str = "2000-01-01",
    end_date: str = "2099-12-31",
    search: str = "",
    status_filter: str = "ALL",
    category_filter: str = "ALL",
) -> pl.DataFrame:
    clauses = ["qt.queue_date >= ?", "qt.queue_date <= ?"]
    params: list = [start_date, end_date]

    if status_filter and status_filter.upper() != "ALL":
        clauses.append("qt.status = ?")
        params.append(status_filter.upper())
    if category_filter and category_filter.upper() != "ALL":
        clauses.append("sc.code = ?")
        params.append(category_filter.upper())
    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(qt.queue_number LIKE ? OR qt.applicant_name LIKE ? OR qt.barangay LIKE ?)")
        params.extend([like, like, like])

    where_sql = " AND ".join(clauses)
    query = f"""
        SELECT
            qt.id,
            qt.queue_number,
            qt.queue_date,
            sc.code AS category_code,
            sc.name AS category_name,
            COALESCE(a.full_name, qt.applicant_name) AS applicant_name,
            COALESCE(a.date_of_birth, qt.date_of_birth, '') AS date_of_birth,
            COALESCE(a.phone_e164, qt.phone_number) AS phone_number,
            COALESCE(a.email, qt.email) AS email,
            COALESCE(a.barangay, qt.barangay) AS barangay,
            COALESCE(a.city, qt.city) AS city,
            COALESCE(a.province, qt.province, '') AS province,
            COALESCE(a.country, qt.country, 'Philippines') AS country,
            qt.purpose_notes,
            qt.cancel_reason,
            qt.processing_seconds,
            qt.status,
            qt.created_at,
            qt.called_at,
            qt.completed_at
        FROM queue_tickets qt
        LEFT JOIN applicants a ON a.id = qt.applicant_id
        JOIN service_categories sc ON sc.id = qt.category_id
        WHERE {where_sql}
        ORDER BY qt.created_at DESC, qt.rowid DESC
    """
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    if not rows:
        return pl.DataFrame(schema=EMPTY_SCHEMA)
    return pl.DataFrame([dict(r) for r in rows], schema=EMPTY_SCHEMA)


def clean_tickets_df(df: pl.DataFrame, *, deduplicate: bool = False) -> pl.DataFrame:
    if df.is_empty():
        return df

    raw_phone = pl.col("phone_number").cast(pl.Utf8).fill_null("").str.replace_all(r"[^\d+]", "")
    normalized_phone = (
        pl.when(raw_phone.str.starts_with("09") & (raw_phone.str.len_chars() == 11))
        .then(pl.concat_str([pl.lit("+63"), raw_phone.str.slice(1)]))
        .when(raw_phone.str.starts_with("639") & (raw_phone.str.len_chars() == 12))
        .then(pl.concat_str([pl.lit("+"), raw_phone]))
        .otherwise(raw_phone)
    )

    cleaned = df.with_columns(
        pl.col("applicant_name").cast(pl.Utf8).str.strip_chars().alias("applicant_name"),
        normalized_phone.alias("phone_number"),
    ).with_columns(
        pl.col("phone_number").str.contains(E164_PH_PATTERN).fill_null(False).alias("is_valid_phone")
    )

    if deduplicate:
        dedup_cols = [c for c in ("queue_date", "phone_number", "category_code") if c in cleaned.columns]
        if dedup_cols:
            cleaned = cleaned.sort("created_at").unique(subset=dedup_cols, keep="first")
    return cleaned


def compute_operational_metrics(df: pl.DataFrame) -> dict:
    days_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    hours_range = list(range(7, 18))  # 07:00 .. 17:00

    if df.is_empty():
        return {
            "total_tickets": 0,
            "completed_tickets": 0,
            "skipped_tickets": 0,
            "cancelled_tickets": 0,
            "waiting_tickets": 0,
            "skip_rate_pct": 0.0,
            "avg_wait_minutes": 0.0,
            "avg_service_minutes": 0.0,
            "top_service": "—",
            "by_category": [],
            "max_category_total": 1,
            "trend_points": [],
            "trend_svg_polyline": "",
            "donut_segments": [],
            "heatmap": {
                "days": days_labels,
                "hours": hours_range,
                "grid": [[0 for _ in hours_range] for _ in days_labels],
                "max": 1,
            },
            "peak_hours": [],
        }

    total = df.height
    completed = df.filter(pl.col("status") == "COMPLETED").height
    skipped = df.filter(pl.col("status") == "SKIPPED").height
    cancelled = df.filter(pl.col("status") == "CANCELLED").height
    waiting = df.filter(pl.col("status").is_in(["WAITING", "CALLED", "SERVING"])).height
    skip_rate = round((skipped / total) * 100, 2) if total else 0.0

    parsed = df.with_columns(
        pl.col("created_at")
        .str.to_datetime("%Y-%m-%d %H:%M:%S", strict=False)
        .alias("created_dt"),
        pl.col("called_at")
        .str.to_datetime("%Y-%m-%d %H:%M:%S", strict=False)
        .alias("called_dt"),
        pl.col("completed_at")
        .str.to_datetime("%Y-%m-%d %H:%M:%S", strict=False)
        .alias("completed_dt"),
    ).with_columns(
        ((pl.col("called_dt") - pl.col("created_dt")).dt.total_seconds() / 60.0).alias(
            "wait_minutes"
        ),
        pl.when(pl.col("processing_seconds").is_not_null())
        .then(pl.col("processing_seconds") / 60.0)
        .otherwise((pl.col("completed_dt") - pl.col("called_dt")).dt.total_seconds() / 60.0)
        .alias("service_minutes"),
        pl.col("created_dt").dt.hour().alias("arrival_hour"),
        pl.col("created_dt").dt.weekday().alias("iso_weekday"),  # 1=Mon .. 7=Sun
    )

    avg_wait = parsed.select(pl.col("wait_minutes").mean()).item()
    avg_service = parsed.select(pl.col("service_minutes").mean()).item()

    by_category = (
        parsed.group_by("category_code", "category_name")
        .agg(
            pl.len().alias("total"),
            (pl.col("status") == "COMPLETED").sum().alias("completed"),
            (pl.col("status") == "SKIPPED").sum().alias("skipped"),
            (pl.col("status") == "CANCELLED").sum().alias("cancelled"),
            pl.col("wait_minutes").mean().round(2).alias("avg_wait_minutes"),
        )
        .sort("total", descending=True)
        .to_dicts()
    )
    top_service = by_category[0]["category_name"] if by_category else "—"
    max_cat_total = max((c["total"] for c in by_category), default=1) or 1

    # 1. Line Chart Trend (by queue_date if multiple dates, else by arrival_hour)
    unique_dates = parsed["queue_date"].n_unique()
    if unique_dates > 1:
        trend_raw = (
            parsed.group_by("queue_date")
            .agg(pl.len().alias("count"))
            .sort("queue_date")
            .tail(14)
            .to_dicts()
        )
        trend_points = [{"label": r["queue_date"][5:], "count": int(r["count"])} for r in trend_raw]
    else:
        hour_counts = {
            int(r["arrival_hour"]): int(r["count"])
            for r in parsed.drop_nulls("arrival_hour")
            .group_by("arrival_hour")
            .agg(pl.len().alias("count"))
            .to_dicts()
        }
        trend_points = [{"label": f"{h:02d}:00", "count": hour_counts.get(h, 0)} for h in hours_range]

    max_trend = max((p["count"] for p in trend_points), default=1) or 1
    svg_coords = []
    n_pts = len(trend_points)
    for idx, pt in enumerate(trend_points):
        x = round(20 + (idx / max(1, n_pts - 1)) * 320, 1)
        y = round(125 - (pt["count"] / max_trend) * 95, 1)
        pt["x"] = x
        pt["y"] = y
        svg_coords.append(f"{x},{y}")

    # 2. Donut Chart Segments (circumference for r=42 is ~263.89)
    circ = 263.89
    donut_raw = [
        ("Completed", completed, "#0d4a27"),
        ("Waiting / Active", waiting, "#c49a28"),
        ("Skipped", skipped, "#d97706"),
        ("Cancelled", cancelled, "#be123c"),
    ]
    offset = 0.0
    donut_segments = []
    for label, cnt, color in donut_raw:
        pct = (cnt / total) if total else 0.0
        dash = round(pct * circ, 2)
        donut_segments.append(
            {
                "label": label,
                "count": cnt,
                "pct": round(pct * 100, 1),
                "color": color,
                "dasharray": f"{dash} {round(circ - dash, 2)}",
                "dashoffset": round(-offset, 2),
            }
        )
        offset += dash

    # 3. Heatmap (7 days x 11 hours)
    grid = [[0 for _ in hours_range] for _ in days_labels]
    hm_rows = (
        parsed.drop_nulls(["iso_weekday", "arrival_hour"])
        .group_by("iso_weekday", "arrival_hour")
        .agg(pl.len().alias("cnt"))
        .to_dicts()
    )
    max_hm = 1
    for r in hm_rows:
        d_idx = int(r["iso_weekday"]) - 1
        hr = int(r["arrival_hour"])
        if 0 <= d_idx < 7 and hr in hours_range:
            h_idx = hours_range.index(hr)
            cval = int(r["cnt"])
            grid[d_idx][h_idx] = cval
            if cval > max_hm:
                max_hm = cval

    peak_hours = (
        parsed.drop_nulls("arrival_hour")
        .group_by("arrival_hour")
        .agg(pl.len().alias("ticket_count"))
        .sort("ticket_count", descending=True)
        .to_dicts()
    )

    return {
        "total_tickets": total,
        "completed_tickets": completed,
        "skipped_tickets": skipped,
        "cancelled_tickets": cancelled,
        "waiting_tickets": waiting,
        "skip_rate_pct": skip_rate,
        "avg_wait_minutes": round(float(avg_wait), 2) if avg_wait is not None else 0.0,
        "avg_service_minutes": round(float(avg_service), 2) if avg_service is not None else 0.0,
        "top_service": top_service,
        "by_category": by_category,
        "max_category_total": max_cat_total,
        "trend_points": trend_points,
        "trend_svg_polyline": " ".join(svg_coords),
        "donut_segments": donut_segments,
        "heatmap": {
            "days": days_labels,
            "hours": hours_range,
            "grid": grid,
            "max": max_hm,
        },
        "peak_hours": peak_hours,
    }


def _sanitize_export_df(df: pl.DataFrame) -> pl.DataFrame:
    if df.is_empty():
        return df
    str_cols = [name for name, dtype in df.schema.items() if dtype == pl.Utf8]
    if not str_cols:
        return df
    return df.with_columns(
        [
            pl.when(pl.col(c).str.starts_with("=") | pl.col(c).str.starts_with("+") | pl.col(c).str.starts_with("-") | pl.col(c).str.starts_with("@"))
            .then(
                pl.when(pl.col(c).str.contains(E164_PH_PATTERN))
                .then(pl.col(c))
                .otherwise(pl.concat_str([pl.lit("'"), pl.col(c)]))
            )
            .otherwise(pl.col(c))
            .alias(c)
            for c in str_cols
        ]
    )


def generate_dole_csv_bytes(df: pl.DataFrame) -> bytes:
    return _sanitize_export_df(df).write_csv().encode("utf-8")


def generate_dole_excel_bytes(df: pl.DataFrame) -> bytes:
    metrics = compute_operational_metrics(df)
    summary_df = pd.DataFrame(
        [
            {"Metric": "Total Applicants", "Value": metrics["total_tickets"]},
            {"Metric": "Completed Transactions", "Value": metrics["completed_tickets"]},
            {"Metric": "Skipped / No-Show", "Value": metrics["skipped_tickets"]},
            {"Metric": "Cancelled / Voided", "Value": metrics["cancelled_tickets"]},
            {"Metric": "Skip Rate (%)", "Value": metrics["skip_rate_pct"]},
            {"Metric": "Average Wait Time (min)", "Value": metrics["avg_wait_minutes"]},
            {"Metric": "Average Processing Time (min)", "Value": metrics["avg_service_minutes"]},
            {"Metric": "Top Service", "Value": metrics["top_service"]},
        ]
    )
    by_category_df = pd.DataFrame(metrics["by_category"])
    safe_rows = [
        {k: (v if k == "phone_number" and isinstance(v, str) and v.startswith("+639") else sanitize_spreadsheet_cell(v)) for k, v in row.items()}
        for row in df.to_dicts()
    ]
    raw_df = pd.DataFrame(safe_rows)

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        summary_df.to_excel(writer, sheet_name="DOLE_Summary", index=False)
        by_category_df.to_excel(writer, sheet_name="By_Program", index=False)
        raw_df.to_excel(writer, sheet_name="Transaction_Logs", index=False)
    return buf.getvalue()
