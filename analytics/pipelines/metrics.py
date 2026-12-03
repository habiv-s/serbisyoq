import polars as pl


def compute_operational_metrics(df: pl.DataFrame) -> dict:
    """
    Compute operational KPIs using Polars:
    - Total tickets, completed count, skipped/no-show rate
    - Average wait time in minutes (called_at - created_at)
    - Average service duration in minutes (completed_at - called_at)
    - Peak arrival hours and breakdown by service category
    """
    if df.is_empty():
        return {
            "total_tickets": 0,
            "completed_tickets": 0,
            "skipped_tickets": 0,
            "skip_rate_pct": 0.0,
            "avg_wait_minutes": 0.0,
            "avg_service_minutes": 0.0,
            "by_category": [],
            "peak_hours": [],
        }

    total = df.height
    completed = df.filter(pl.col("status") == "COMPLETED").height
    skipped = df.filter(pl.col("status") == "SKIPPED").height
    skip_rate = round((skipped / total) * 100, 2) if total else 0.0

    with_durations = df.with_columns(
        ((pl.col("called_at") - pl.col("created_at")).dt.total_seconds() / 60.0).alias(
            "wait_minutes"
        ),
        ((pl.col("completed_at") - pl.col("called_at")).dt.total_seconds() / 60.0).alias(
            "service_minutes"
        ),
        pl.col("created_at").dt.hour().alias("arrival_hour"),
    )

    avg_wait = with_durations.select(pl.col("wait_minutes").mean()).item()
    avg_service = with_durations.select(pl.col("service_minutes").mean()).item()

    by_category = (
        with_durations.group_by("category_code", "category_name")
        .agg(
            pl.len().alias("total"),
            (pl.col("status") == "COMPLETED").sum().alias("completed"),
            (pl.col("status") == "SKIPPED").sum().alias("skipped"),
            pl.col("wait_minutes").mean().round(2).alias("avg_wait_minutes"),
        )
        .sort("total", descending=True)
        .to_dicts()
    )

    peak_hours = (
        with_durations.group_by("arrival_hour")
        .agg(pl.len().alias("ticket_count"))
        .sort("ticket_count", descending=True)
        .to_dicts()
    )

    return {
        "total_tickets": total,
        "completed_tickets": completed,
        "skipped_tickets": skipped,
        "skip_rate_pct": skip_rate,
        "avg_wait_minutes": round(float(avg_wait), 2) if avg_wait is not None else 0.0,
        "avg_service_minutes": round(float(avg_service), 2) if avg_service is not None else 0.0,
        "by_category": by_category,
        "peak_hours": peak_hours,
    }
