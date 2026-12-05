"""
Official Carmona City PESO Citizen's Charter Documentary Requirements (3-Column Table).
Provides structured sections, rows (Requirements | Photocopy | Original), and notes
with exact copy counts (e.g. '1 copy', '2 copies') for ✓ pills and empty string for ✕.
"""

from __future__ import annotations

import re
from typing import Any


def _row(requirement: str, photocopy: str = "", original: str = "") -> dict[str, Any]:
    return {
        "requirement": requirement,
        "photocopy": bool(photocopy),
        "photocopy_label": photocopy,
        "original": bool(original),
        "original_label": original,
    }


CHARTER_REQUIREMENTS_BY_CODE: dict[str, dict[str, Any]] = {
    "J": {
        "sections": [
            {
                "heading": "For PESO-Accredited Local Companies/Agencies",
                "rows": [
                    _row("Letter of Intent to join Job Fair", "", "1 copy"),
                    _row("Job Fair Pledge of Commitment", "", "1 copy"),
                ],
            },
            {
                "heading": "For PESO-Accredited Overseas Agencies",
                "rows": [
                    _row("Letter of Intent to join Job Fair", "", "1 copy"),
                    _row("Job Fair Pledge of Commitment", "", "1 copy"),
                    _row("Approved Job Order with Principal’s Stamp", "", "1 copy"),
                    _row("Special Recruitment Authority (SRA)", "", "1 copy"),
                ],
            },
        ],
        "notes": [
            "Non-accredited companies/agencies must first complete Service 7: Processing of Employer Accreditation."
        ],
    },
    "L": {
        "sections": [
            {
                "heading": "For Accredited Companies/Agencies",
                "rows": [
                    _row("Letter of Intent addressed to the City PESO Manager", "", "1 copy"),
                    _row("Job Vacancies", "", "1 copy"),
                ],
            },
            {
                "heading": "For Non-Accredited Companies/Agencies",
                "rows": [
                    _row("Letter of Intent", "", "1 copy"),
                    _row("Company Profile", "1 copy", ""),
                    _row("Job Vacancies", "", "1 copy"),
                    _row("Updated Business Permits and Licenses", "1 copy", ""),
                    _row("Certificate of No Pending Case", "1 copy", ""),
                    _row("Approved PhilJobNet Accreditation", "1 copy", ""),
                ],
            },
        ],
        "notes": [],
    },
    "S": {
        "sections": [
            {
                "heading": "For Accredited Agencies — Pre-Application",
                "rows": [
                    _row("Letter of Intent addressed to the City PESO Manager", "", "1 copy"),
                    _row("Approved Job Orders and Verified Manpower Request", "1 copy", ""),
                ],
            },
            {
                "heading": "For Accredited Agencies — Formal Application",
                "rows": [
                    _row("Updated Certificate of Good Standing", "1 copy", ""),
                    _row("SRA Permit", "1 copy", ""),
                ],
            },
            {
                "heading": "For Non-Accredited Agencies — Pre-Application",
                "rows": [
                    _row("Letter of Intent", "", "1 copy"),
                    _row("Company Profile", "1 copy", ""),
                    _row("Updated Business Permits and Licenses", "1 copy", ""),
                    _row("Approved Job Orders and Verified Manpower Request", "1 copy", ""),
                    _row("Updated Certificate of Good Standing", "1 copy", ""),
                ],
            },
            {
                "heading": "For Non-Accredited Agencies — Formal Application",
                "rows": [
                    _row("SRA Permit", "1 copy", ""),
                ],
            },
        ],
        "notes": [],
    },
    "R": {
        "sections": [
            {
                "heading": "Basic Requirements",
                "rows": [
                    _row("Bio-data / Resume / CV", "", "1 copy"),
                    _row("Duly Accomplished NSRP Form", "", "1 copy"),
                ],
            },
            {
                "heading": "Additional for Non-Carmona Residents (Endorsement Letter OR any one listed document)",
                "rows": [
                    _row("Endorsement Letter from City/Municipal PESO", "", "1 copy"),
                    _row("NBI Clearance", "1 copy", ""),
                    _row("Police Clearance", "1 copy", ""),
                    _row("Barangay Clearance", "1 copy", ""),
                    _row("Endorsement Slip (GMA or Silang residents only)", "", "1 copy"),
                    _row("Certificate of Good Moral Character", "1 copy", ""),
                    _row("Valid Government-Issued ID", "1 copy", ""),
                ],
            },
        ],
        "notes": [],
    },
    "K": {
        "sections": [
            {
                "heading": "Requirements",
                "rows": [
                    _row("Duly Accomplished Kasama Ka, Kabataan Online Application Form", "", "Online"),
                    _row("Affidavit of Undertaking", "", "1 copy"),
                ],
            },
        ],
        "notes": [],
    },
    "C": {
        "sections": [
            {
                "heading": "Requirements",
                "rows": [
                    _row("Labor Complaint Settlement Form", "", "1 copy"),
                ],
            },
        ],
        "notes": [],
    },
    "E": {
        "sections": [
            {
                "heading": "Requirements",
                "rows": [
                    _row("Letter of Intent addressed to Mr. Edwin E. Tolentino, City PESO Manager", "", "1 copy"),
                    _row("Accomplished Employer Profile and Job Vacancy Details Form (OCPESM.FRM.002)", "", "1 copy"),
                    _row("Updated Company / Agency Profile", "1 copy", ""),
                    _row("Valid Business Permit and Licenses", "1 copy", ""),
                    _row("Certificate of No Pending Case", "1 copy", ""),
                    _row("Approved PhilJobNet Accreditation", "1 copy", ""),
                    _row("Carmona PESO E-Plus Account Registration (Screenshot Proof)", "1 copy", ""),
                    _row("List of Clients with Deployment / Assignment Locations (For Agencies Only)", "1 copy", ""),
                    _row("DMW License (For Overseas Agencies Only)", "1 copy", ""),
                    _row("Approved Job Orders and Verified Manpower Request (For Overseas Agencies Only)", "1 copy", ""),
                    _row("Updated Certificate of Good Standing (For Overseas Agencies Only)", "1 copy", ""),
                ],
            },
        ],
        "notes": [
            "Send the Employer Profile and Job Vacancy Details Form and other specified documents to peso@carmona.gov.ph."
        ],
    },
    "D": {
        "sections": [
            {
                "heading": "Requirements",
                "rows": [
                    _row("Duly Accomplished Case Intake Sheet", "", "1 copy"),
                    _row("Valid ID of OFW", "1 copy", ""),
                    _row("Valid ID of Family Member (if family member is the requester)", "1 copy", ""),
                    _row("OEC / OWWA Documents", "1 copy", ""),
                    _row("Employment Contract", "1 copy", ""),
                    _row("Medical Certificate (for medical assistance)", "1 copy", ""),
                    _row("Certificate of Distressed / Displacement from Employer (for financial assistance)", "1 copy", ""),
                    _row("Other Relevant Supporting Documents", "1 copy", ""),
                ],
            },
        ],
        "notes": [],
    },
    "P": {
        "sections": [
            {
                "heading": "Requirements",
                "rows": [
                    _row("Resume / CV", "", "1 copy"),
                    _row("SPES Application Form", "", "1 copy"),
                    _row("PSA Birth Certificate", "2 copies", ""),
                    _row("School Card (For Students)", "2 copies", ""),
                    _row("Certification as Out-of-School Youth (For OSY)", "1 copy", "1 copy"),
                    _row("Certificate of Indigency addressed to Parent or Guardian, with purpose “DOLE-SPES”", "1 copy", "1 copy"),
                    _row("Two (2) Passport-Sized Colored Pictures", "", "2 pcs"),
                ],
            },
        ],
        "notes": [
            "School Card and OSY Certification are alternatives. Submit only the document applicable to your status. Certificate of Indigency is required for both categories."
        ],
    },
    "O": {
        "sections": [
            {
                "heading": "General Inquiry Requirements",
                "rows": [
                    _row("Valid Government-Issued ID", "1 copy", ""),
                    _row("Relevant Supporting Documents (if applicable)", "1 copy", ""),
                ],
            },
        ],
        "notes": [],
    },
}


def _extract_copy_count(text: str, kind: str) -> str:
    m = re.search(rf"(\d+)\s+{kind}", text, flags=re.IGNORECASE)
    if m:
        cnt = int(m.group(1))
        return "1 copy" if cnt == 1 else f"{cnt} copies"
    return "1 copy"


def build_requirements_table(code: str, raw_docs: list[str] | None = None) -> dict[str, Any]:
    """
    Return structured `{sections: [{heading, rows: [{requirement, photocopy, photocopy_label, original, original_label}]}], notes: [...]}`.
    """
    upper = (code or "").strip().upper()
    if upper in CHARTER_REQUIREMENTS_BY_CODE:
        return CHARTER_REQUIREMENTS_BY_CODE[upper]

    rows: list[dict[str, Any]] = []
    notes: list[str] = []
    current_heading = "Requirements"
    sections: list[dict[str, Any]] = []

    for line in raw_docs or []:
        text = str(line).strip()
        if not text:
            continue
        if text.lower().startswith("note:"):
            notes.append(text[5:].strip())
            continue
        if text.endswith(":") and "—" not in text:
            if rows:
                sections.append({"heading": current_heading, "rows": rows})
                rows = []
            current_heading = text[:-1].strip()
            continue

        req_part = text.split(" — ", 1)[0].strip() if " — " in text else text
        lower_req = req_part.lower()
        photo_lbl = _extract_copy_count(req_part, "photocop") if "photocop" in lower_req else ""
        orig_lbl = _extract_copy_count(req_part, "original") if "original" in lower_req else ""
        if not photo_lbl and not orig_lbl:
            orig_lbl = "1 copy"

        rows.append(_row(req_part, photo_lbl, orig_lbl))

    if rows:
        sections.append({"heading": current_heading, "rows": rows})
    if not sections:
        sections.append(
            {
                "heading": "Requirements",
                "rows": [_row("Valid Government-Issued ID", "1 copy", "")],
            }
        )
    return {"sections": sections, "notes": notes}
