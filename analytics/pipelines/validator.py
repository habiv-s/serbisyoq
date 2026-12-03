import re
import polars as pl

E164_PH_REGEX = re.compile(r"^\+639\d{9}$")


def normalize_ph_phone(phone: str | None) -> str:
    """Standardize Philippine mobile numbers (09xx / 639xx -> +639xx)."""
    if not phone:
        return ""
    cleaned = re.sub(r"[^\d+]", "", str(phone))
    if cleaned.startswith("+639") and len(cleaned) == 13:
        return cleaned
    if cleaned.startswith("639") and len(cleaned) == 12:
        return f"+{cleaned}"
    if cleaned.startswith("09") and len(cleaned) == 11:
        return f"+63{cleaned[1:]}"
    return cleaned


def clean_tickets_df(df: pl.DataFrame) -> pl.DataFrame:
    """
    Validate and clean queue ticket records using Polars:
    - Normalize applicant_name whitespace and phone_number to E.164
    - Flag valid Philippine mobile numbers
    - Deduplicate repeat same-day intake entries by (queue_date, phone_number, category_code)
    """
    if df.is_empty():
        return df

    cleaned = df.with_columns(
        pl.col("applicant_name").cast(pl.Utf8).str.strip_chars().alias("applicant_name"),
        pl.col("phone_number")
        .cast(pl.Utf8)
        .map_elements(normalize_ph_phone, return_dtype=pl.Utf8)
        .alias("phone_number"),
    ).with_columns(
        pl.col("phone_number")
        .map_elements(lambda p: bool(E164_PH_REGEX.match(p or "")), return_dtype=pl.Boolean)
        .alias("is_valid_phone")
    )

    dedup_subset = [
        c for c in ("queue_date", "phone_number", "category_code") if c in cleaned.columns
    ]
    if dedup_subset:
        cleaned = cleaned.sort("created_at").unique(subset=dedup_subset, keep="first")

    return cleaned
