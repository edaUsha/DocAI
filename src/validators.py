import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from src.schemas import DATE_FIELDS, Invoice, RawInvoice

FIELD_NAMES = (
    "vendor_name", "invoice_number", "invoice_date", "due_date",
    "subtotal", "gst_amount", "total_amount",
)
# Missing one of these = needs review. Missing others = just listed as "not on invoice".
REQUIRED_FIELDS = ("vendor_name", "invoice_number", "invoice_date", "total_amount")
MIN_YEAR = 2000
MAX_DUE_GAP_DAYS = 180


@dataclass
class ReviewResult:
    flags: dict[str, list[str]] = field(default_factory=dict)  # field -> reasons
    hints: list[str] = field(default_factory=list)             # informational only
    missing: list[str] = field(default_factory=list)           # optional fields not found

    def flag(self, name: str, reason: str) -> None:
        self.flags.setdefault(name, []).append(reason)

    @property
    def status(self) -> str:
        return "Needs review" if self.flags else "Passed checks"

    @property
    def fields_requiring_review(self) -> list[str]:
        return list(self.flags)


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def review(text: str, raw: RawInvoice, invoice: Invoice,
           method: str, low_quality: bool = False) -> ReviewResult:
    result = ReviewResult()
    source = _squash(text)

    # 1. Missing, ungrounded, or unparseable values
    for name in FIELD_NAMES:
        value = getattr(raw, name)
        if value is None:
            if name in REQUIRED_FIELDS:
                result.flag(name, "Not found in the document")
            else:
                result.missing.append(name)
        elif _squash(value) not in source:
            result.flag(name, "Value does not appear in the document text")
        if name in invoice.notes:
            result.flag(name, invoice.notes[name])

    # 2. Date plausibility (catches OCR reading 2027 as 2627)
    this_year = date.today().year
    for name in DATE_FIELDS:
        d = getattr(invoice, name)
        if d and not (MIN_YEAR <= d.year <= this_year + 1):
            result.flag(name, f"Year {d.year} looks implausible (possible OCR error)")
    inv, due = invoice.invoice_date, invoice.due_date
    if inv and due:
        gap = (due - inv).days
        if gap < 0:
            result.flag("due_date", "Due date is before the invoice date")
        elif gap > MAX_DUE_GAP_DAYS:
            result.flag("due_date", f"Due date is {gap} days after the invoice date")

    # 3. Arithmetic: a hint only (shipping and discounts are legitimate)
    if invoice.subtotal is not None and invoice.total_amount is not None:
        expected = invoice.subtotal + (invoice.gst_amount or Decimal("0"))
        diff = invoice.total_amount - expected
        if diff != 0:
            result.hints.append(
                f"Total differs from subtotal + GST by {diff:+.2f} "
                "(may be shipping, discounts, or an extraction error)"
            )

    # 4. Source quality
    if method == "OCR":
        result.flag("(all fields)", "Text came from OCR; verify every value against the original")
        if low_quality:
            result.flag("(all fields)", "Scan resolution is low")

    return result