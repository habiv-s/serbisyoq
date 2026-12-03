import io
import pandas as pd
import polars as pl

from pipelines.metrics import compute_operational_metrics


def generate_dole_csv_bytes(df: pl.DataFrame) -> bytes:
    """Export cleaned ticket records to UTF-8 CSV bytes for DOLE reporting."""
    return df.write_csv().encode("utf-8")


def generate_dole_excel_bytes(df: pl.DataFrame) -> bytes:
    """Generate a multi-sheet DOLE compliance Excel workbook (Summary, By Category, Raw Logs)."""
    metrics = compute_operational_metrics(df)

    summary_df = pd.DataFrame(
        [
            {"Metric": "Total Tickets", "Value": metrics["total_tickets"]},
            {"Metric": "Completed Transactions", "Value": metrics["completed_tickets"]},
            {"Metric": "Skipped / No-Show", "Value": metrics["skipped_tickets"]},
            {"Metric": "Skip Rate (%)", "Value": metrics["skip_rate_pct"]},
            {"Metric": "Average Wait Time (min)", "Value": metrics["avg_wait_minutes"]},
            {"Metric": "Average Service Time (min)", "Value": metrics["avg_service_minutes"]},
        ]
    )
    by_category_df = pd.DataFrame(metrics["by_category"])
    raw_df = pd.DataFrame(df.to_dicts())

    # Strip timezone info for Excel compatibility
    for col in raw_df.select_dtypes(include=["datetimetz"]).columns:
        raw_df[col] = raw_df[col].dt.tz_localize(None)

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        summary_df.to_excel(writer, sheet_name="DOLE_Summary", index=False)
        by_category_df.to_excel(writer, sheet_name="By_Program", index=False)
        raw_df.to_excel(writer, sheet_name="Transaction_Logs", index=False)

    return buffer.getvalue()
