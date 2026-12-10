from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.schemas import RawInvoice, is_ambiguous_date, parse_amount, parse_date, to_invoice

GOOD = {
    "vendor_name": "ABC Technologies Pvt Ltd",
    "invoice_number": "INV-1024",
    "invoice_date": "February 2, 2026",
    "due_date": "March 4, 2026",
    "subtotal": "20,000.00",
    "gst_amount": "3,600.00",
    "total_amount": "23,600.00",
}


# ---------- amounts ----------

@pytest.mark.parametrize("text, expected", [
    ("20,000.00", Decimal("20000.00")),
    ("$1,650.72", Decimal("1650.72")),
    ("₹ 20,000.00", Decimal("20000.00")),
    ("Rs. 500", Decimal("500")),
    ("0.00", Decimal("0.00")),
])
def test_parse_amount_valid(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("text", [
    "twenty thousand",
    "23.600,00",   # decimal comma: must NOT silently become 23.6
    "abc",
    "NaN",
])
def test_parse_amount_invalid(text):
    with pytest.raises(ValueError):
        parse_amount(text)


# ---------- dates ----------

@pytest.mark.parametrize("text, expected", [
    ("05-12-2026", date(2026, 12, 5)),         # day-first
    ("Jul 31 2012", date(2012, 7, 31)),        # no comma (a bug we hit)
    ("February 2, 2026", date(2026, 2, 2)),
    ("16 APRIL, 2027", date(2027, 4, 16)),
    ("2026-02-02", date(2026, 2, 2)),
])
def test_parse_date_valid(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text", ["not a date", "31-02-2026", ""])
def test_parse_date_invalid(text):
    with pytest.raises(ValueError):
        parse_date(text)


@pytest.mark.parametrize("text, expected", [
    ("05-12-2026", True),     # 5 Dec or May 12
    ("20-12-2026", False),    # only one reading is possible
    ("05-05-2026", False),    # both readings are the same date
    ("Jul 31 2012", False),
])
def test_is_ambiguous_date(text, expected):
    assert is_ambiguous_date(text) is expected


# ---------- RawInvoice (what the LLM returns) ----------

def test_raw_invoice_accepts_good_data():
    assert RawInvoice(**GOOD).invoice_number == "INV-1024"


def test_raw_invoice_turns_na_and_blank_into_none():
    raw = RawInvoice(**{**GOOD, "gst_amount": "N/A", "due_date": "", "vendor_name": "  null "})
    assert raw.gst_amount is None
    assert raw.due_date is None
    assert raw.vendor_name is None


def test_raw_invoice_converts_bare_numbers_to_text():
    assert RawInvoice(**{**GOOD, "total_amount": 23600}).total_amount == "23600"


def test_raw_invoice_rejects_missing_key():
    data = {k: v for k, v in GOOD.items() if k != "total_amount"}
    with pytest.raises(ValidationError):
        RawInvoice(**data)


def test_raw_invoice_rejects_extra_key():
    with pytest.raises(ValidationError):
        RawInvoice(**{**GOOD, "currency": "INR"})


def test_raw_invoice_rejects_non_json():
    with pytest.raises(ValidationError):
        RawInvoice.model_validate_json("Sure! Here is the data: ...")


# ---------- RawInvoice -> Invoice ----------

def test_to_invoice_converts_types():
    inv = to_invoice(RawInvoice(**GOOD))
    assert inv.invoice_date == date(2026, 2, 2)
    assert inv.subtotal == Decimal("20000.00")
    assert inv.total_amount == Decimal("23600.00")
    assert inv.notes == {}


def test_to_invoice_strips_hash_from_invoice_number():
    assert to_invoice(RawInvoice(**{**GOOD, "invoice_number": "# 33707"})).invoice_number == "33707"


def test_to_invoice_unreadable_amount_becomes_none_with_note():
    inv = to_invoice(RawInvoice(**{**GOOD, "total_amount": "twenty thousand"}))
    assert inv.total_amount is None
    assert "total_amount" in inv.notes


def test_to_invoice_missing_fields_stay_none_without_notes():
    inv = to_invoice(RawInvoice(**{**GOOD, "gst_amount": None, "due_date": None}))
    assert inv.gst_amount is None and inv.due_date is None
    assert inv.notes == {}


def test_to_invoice_records_ambiguous_date():
    inv = to_invoice(RawInvoice(**{**GOOD, "invoice_date": "05-12-2026"}))
    assert inv.invoice_date == date(2026, 12, 5)   # day-first assumed
    # Recorded as a note (or a hint, depending on how your schemas.py is set up)
    assert "invoice_date" in inv.notes or any("ambiguous" in h for h in getattr(inv, "hints", []))