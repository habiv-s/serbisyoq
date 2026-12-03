"""Automatic purpose categorizer for the "Others:" option (9 Carmona PESO services + Others)."""

from __future__ import annotations

from collections.abc import Iterable

# Order matters: the first rule whose keyword appears in the text wins.
KEYWORD_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("D", ("distressed", "displaced ofw", "ofw", "owwa", "repatriation", "overseas worker",
           "maltreated", "abroad assistance")),
    ("P", ("spes", "special program for employment of students", "student employment", "summer job",
           "out-of-school youth", "out of school youth", "osy", "dole-spes")),
    ("K", ("kasama ka", "kabataan", "youth kiosk", "kkk")),
    ("J", ("job fair", "jobfair", "career fair", "booth", "mega job", "pledge of commitment")),
    ("L", ("local recruitment", "lra", "barangay recruitment", "in-house recruitment", "local hiring")),
    ("S", ("special recruitment", "sra", "sra permit", "dmw recruitment", "overseas recruitment")),
    ("R", ("recommendation", "endorsement", "referral letter", "employment letter", "nsrp",
           "looking for job", "job application", "apply work")),
    ("C", ("complaint", "unpaid", "salary", "wage", "illegal dismissal", "settlement", "dispute",
           "termination", "labor issue", "reklamo", "sena")),
    ("E", ("accreditation", "accredit", "philjobnet", "peso e-plus", "register company",
           "employer profile", "partner employer")),
]

FALLBACK_CODE = "O"


def categorize_purpose(text: str | None, available_codes: Iterable[str] | None = None) -> str:
    """Return the ticket letter that best matches the applicant's free-text purpose."""
    codes = set(available_codes) if available_codes is not None else None
    normalized = str(text or "").strip().lower()

    if normalized:
        for code, keywords in KEYWORD_RULES:
            if codes is not None and code not in codes:
                continue
            if any(keyword in normalized for keyword in keywords):
                return code

    if codes is None or FALLBACK_CODE in codes:
        return FALLBACK_CODE
    return sorted(codes)[0] if codes else FALLBACK_CODE
