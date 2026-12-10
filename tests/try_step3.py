import json

from pydantic import ValidationError

from src.schemas import RawInvoice, to_invoice
DATE_FORMATS = [
    "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y",
    "%Y-%m-%d",
    "%d %B %Y", "%d %b %Y", "%d %B, %Y", "%d %b, %Y",
    "%B %d, %Y", "%b %d, %Y",
    "%B %d %Y", "%b %d %Y",          # new: "Jul 31 2012"
]
good = {
    "vendor_name": "ABC Technologies Pvt Ltd",
    "invoice_number": "INV-1024",
    "invoice_date": "05-12-2026",
    "due_date": "20-12-2026",
    "subtotal": "20,000.00",
    "gst_amount": "3,600.00",
    "total_amount": "23,600.00",
}

cases = {
    "good": json.dumps(good),
    "na_and_null": json.dumps({**good, "gst_amount": "N/A", "due_date": None}),
    "bad_amount": json.dumps({**good, "total_amount": "twenty thousand"}),
    "euro_format": json.dumps({**good, "total_amount": "23.600,00"}),
    "rupee_symbol": json.dumps({**good, "subtotal": "₹ 20,000.00"}),
    "missing_key": json.dumps({k: v for k, v in good.items() if k != "total_amount"}),
    "extra_key": json.dumps({**good, "currency": "INR"}),
    "not_json": "Sure! Here is the data: vendor is ABC Technologies",
    "no_comma_date": json.dumps({**good, "invoice_date": "Jul 31 2012"}),
}

for name, payload in cases.items():
    try:
        invoice = to_invoice(RawInvoice.model_validate_json(payload))
        print(f"{name:13} OK       {invoice.model_dump(exclude_none=True)}")
    except ValidationError as e:
        print(f"{name:13} REJECTED {e.error_count()} problem(s): {e.errors()[0]['type']}")