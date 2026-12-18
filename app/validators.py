"""Strict format validation & sanitization for Application Form PII and Exports."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

NAME_RE = re.compile(r"^[A-ZÀ-Ý][A-Za-zÀ-ÿ0-9 .,'&()\-]{1,99}$")
LOWERCASE_NAME_PARTICLES = {"de", "del", "dela", "los", "las", "la", "ng", "of", "and", "for", "the"}
PHONE_ALLOWED_CHARS_RE = re.compile(r"^[\d+\s\-()]+$")
PHONE_E164_INPUT_RE = re.compile(r"^(\+639|639|09|9)\d{9}$")
EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
ADDR_LINE_RE = re.compile(r"^[A-Za-zÀ-ÿ0-9#][A-Za-zÀ-ÿ0-9\s#.,'()/&\-]{0,119}$")
STREET_BRGY_RE = re.compile(r"^[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9\s#.,'()/&*\-]{1,99}$")
CITY_RE = re.compile(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s.,'()\-]{1,79}$")
CODE_RE = re.compile(r"^[A-Z0-9_]{1,16}$")
DANGEROUS_NOTES_RE = re.compile(r"[<>]")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _collapse_spaces(value: str) -> str:
    return " ".join((value or "").strip().split())


def sanitize_spreadsheet_cell(value: object) -> object:
    """Prevent CSV/Excel formula injection on exported strings."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


class ApplicationFormPayload(BaseModel):
    """Validated Application Form schema used across /portal/review, /portal/confirm, and create_ticket."""

    applicant_name: str = Field(..., min_length=2, max_length=100)
    date_of_birth: str = Field(...)
    phone_number: str = Field(..., min_length=10, max_length=20)
    email: str = Field(..., min_length=5, max_length=120)
    address_line: str = Field(..., min_length=1, max_length=120)
    street: str = Field(..., min_length=2, max_length=100)
    barangay: str = Field(..., min_length=2, max_length=80)
    city: str = Field(..., min_length=2, max_length=80)
    province: str = Field(..., max_length=80)
    country: str = Field(..., max_length=60)
    purpose_choice: str = Field(..., max_length=16)
    other_purpose_text: str = Field(default="", max_length=200)

    @field_validator("applicant_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if not cleaned or not re.match(r"^[A-ZÀ-Ý]", cleaned):
            raise ValueError(
                "Full Name must start with a capital letter (e.g. Juan M. Dela Cruz)."
            )
        if not NAME_RE.match(cleaned):
            raise ValueError(
                "Full Name must be 2–100 valid characters (letters, numbers, spaces, . , ' & -)."
            )
        for token in cleaned.split(" "):
            stripped_tok = token.lstrip("('")
            if not stripped_tok:
                continue
            word_core = stripped_tok.rstrip(".,')")
            if word_core.lower() in LOWERCASE_NAME_PARTICLES or word_core == "&":
                continue
            if stripped_tok[0].isalpha() and not stripped_tok[0].isupper():
                raise ValueError(
                    "Each name word must start with a capital letter (e.g. Juan M. Dela Cruz)."
                )
        return cleaned

    @field_validator("date_of_birth")
    @classmethod
    def validate_dob(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned:
            raise ValueError("Date of Birth is required.")
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", cleaned):
            raise ValueError("Date of Birth must follow YYYY-MM-DD format.")
        try:
            dob = date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError("Date of Birth is not a valid calendar date.") from exc

        today = date.today()
        if dob >= today:
            raise ValueError("Date of Birth must be in the past.")
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if not (14 <= age <= 100):
            raise ValueError("Applicant age must be between 14 and 100 years old.")
        return dob.isoformat()

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        raw = (v or "").strip()
        if not raw or not PHONE_ALLOWED_CHARS_RE.match(raw):
            raise ValueError(
                "Please enter a valid Philippine mobile number (+639XXXXXXXXX or 09XXXXXXXXX)."
            )
        compact = re.sub(r"[\s\-()]", "", raw)
        if not PHONE_E164_INPUT_RE.match(compact):
            raise ValueError(
                "Please enter a valid Philippine mobile number (+639XXXXXXXXX or 09XXXXXXXXX)."
            )
        if compact.startswith("9") and len(compact) == 10:
            return f"+63{compact}"
        if compact.startswith("09"):
            return f"+63{compact[1:]}"
        if compact.startswith("639"):
            return f"+{compact}"
        return compact

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if ".." in cleaned or not EMAIL_RE.match(cleaned):
            raise ValueError("Please enter a valid email address (e.g. name@domain.com).")
        return cleaned

    @field_validator("address_line")
    @classmethod
    def validate_address_line(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if not ADDR_LINE_RE.match(cleaned):
            raise ValueError("House / Unit / Block & Lot must follow a valid address format.")
        return cleaned

    @field_validator("street")
    @classmethod
    def validate_street(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if not STREET_BRGY_RE.match(cleaned):
            raise ValueError("Street must be 2–100 valid characters.")
        return cleaned

    @field_validator("barangay")
    @classmethod
    def validate_barangay(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if len(cleaned) > 80 or not STREET_BRGY_RE.match(cleaned):
            raise ValueError("Barangay must be 2–80 valid characters.")
        return cleaned

    @field_validator("city")
    @classmethod
    def validate_city(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if not CITY_RE.match(cleaned):
            raise ValueError("City / Municipality must be 2–80 letters.")
        return cleaned

    @field_validator("province")
    @classmethod
    def validate_province(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if not cleaned:
            raise ValueError("Province is required.")
        if not CITY_RE.match(cleaned):
            raise ValueError("Province must be 2–80 valid characters.")
        return cleaned

    @field_validator("country")
    @classmethod
    def validate_country(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if not cleaned:
            raise ValueError("Country is required.")
        if not CITY_RE.match(cleaned):
            raise ValueError("Country must be 2–60 valid characters.")
        return cleaned

    @field_validator("purpose_choice")
    @classmethod
    def validate_purpose_choice(cls, v: str) -> str:
        cleaned = (v or "").strip().upper()
        if not CODE_RE.match(cleaned):
            raise ValueError("Please select a valid purpose of visit.")
        return cleaned

    @field_validator("other_purpose_text")
    @classmethod
    def validate_other_purpose(cls, v: str) -> str:
        cleaned = _collapse_spaces(v)
        if DANGEROUS_NOTES_RE.search(cleaned) or cleaned.startswith(("=", "+", "@")):
            raise ValueError("Purpose notes contain invalid characters.")
        return cleaned

    @model_validator(mode="after")
    def check_others_text(self) -> ApplicationFormPayload:
        if self.purpose_choice == "OTHERS" and len(self.other_purpose_text) < 3:
            raise ValueError(
                'Please specify your purpose under "Others" (at least 3 characters) so we can categorize your request.'
            )
        return self


def validate_application_payload(raw: dict) -> tuple[ApplicationFormPayload | None, str]:
    """Validate raw form dictionary and return `(payload, error_message)`."""
    try:
        payload = ApplicationFormPayload(**raw)
        return payload, ""
    except ValidationError as exc:
        first = exc.errors()[0]
        msg = str(first.get("msg", "Invalid form input."))
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]
        return None, msg
