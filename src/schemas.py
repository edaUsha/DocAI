import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, field_validator

NULL_LIKE = {"", "null", "none", "n/a", "na", "nil", "-", "--"}


class RawInvoice(BaseModel):
    """Exactly what the LLM must return: text copied as printed, or null."""

    model_config = ConfigDict(extra="forbid")  # unexpected keys = rejected

    # No defaults on purpose: every key must be present, but may be null.
    vendor_name: str | None
    invoice_number: str | None
    invoice_date: str | None
    due_date: str | None
    subtotal: str | None
    gst_amount: str | None
    total_amount: str | None

    @field_validator("*", mode="before")
    @classmethod
    def blank_to_none(cls, v):
        # LLMs sometimes write "N/A" or "" instead of null; treat as missing
        if v is None:
            return None
        if isinstance(v, (int, float)):  # bare number instead of text
            return str(v)
        if isinstance(v, str):
            v = v.strip()
            return None if v.lower() in NULL_LIKE else v
        raise ValueError("expected text or null")


class Invoice(BaseModel):
    """What our code understood, with real types."""

    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    subtotal: Decimal | None = None
    gst_amount: Decimal | None = None
    total_amount: Decimal | None = None
    notes: dict[str, str] = Field(default_factory=dict)  # field -> problem


# ---------- parsing helpers (plain functions, easy to test) ----------

def parse_amount(text: str) -> Decimal:
    # "1.234,56" (decimal comma) would silently become 1.23456 if we only
    # stripped commas, so refuse anything that looks like that.
    if re.search(r",\d{1,2}$", text.strip()):
        raise ValueError(f"'{text}' looks like a decimal comma; check manually")
    cleaned = re.sub(r"(?i)rs\.?|inr|usd|eur|[₹$€£]", "", text)
    cleaned = cleaned.replace(",", "").replace(" ", "")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"could not read '{text}' as an amount") from None
    if not value.is_finite():
        raise ValueError(f"could not read '{text}' as an amount")
    return value


DATE_FORMATS = [
    "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y",
    "%Y-%m-%d",
    "%d %B %Y", "%d %b %Y", "%d %B, %Y", "%d %b, %Y",
    "%B %d, %Y", "%b %d, %Y","%B %d %Y", "%b %d %Y",
]


def parse_date(text: str) -> date:
    for fmt in DATE_FORMATS:  # day-first formats are tried first
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"could not read '{text}' as a date")


def is_ambiguous_date(text: str) -> bool:
    """True for things like 05-12-2026, readable as 5 Dec or May 12."""
    m = re.fullmatch(r"\s*(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\s*", text)
    if not m:
        return False
    a, b = int(m.group(1)), int(m.group(2))
    return a <= 12 and b <= 12 and a != b


# ---------- RawInvoice -> Invoice ----------

DATE_FIELDS = ("invoice_date", "due_date")
AMOUNT_FIELDS = ("subtotal", "gst_amount", "total_amount")


def to_invoice(raw: RawInvoice) -> Invoice:
    data: dict = {
        "vendor_name": raw.vendor_name,
        "invoice_number": (raw.invoice_number.lstrip("# ").strip() or None) if raw.invoice_number else None,
    }
    notes: dict[str, str] = {}

    for name in DATE_FIELDS + AMOUNT_FIELDS:
        value = getattr(raw, name)
        if value is None:
            continue  # missing: Step 5 will flag it
        parser = parse_date if name in DATE_FIELDS else parse_amount
        try:
            data[name] = parser(value)
        except ValueError as e:
            notes[name] = str(e)
            continue
        if name in DATE_FIELDS and is_ambiguous_date(value):
            notes[name] = f"'{value}' is ambiguous (day-first assumed)"

    return Invoice(**data, notes=notes)