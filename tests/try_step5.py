from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from src.extractor import ExtractionError, extract_invoice
from src.ocr import OCRError, ocr_pdf
from src.pdf_reader import PDFReadError, extract_text
from src.schemas import RawInvoice, to_invoice
from src.validators import review


def show(title, text, raw, method="text layer", low_quality=False):
    r = review(text, raw, to_invoice(raw), method, low_quality)
    print(f"\n=== {title} -> {r.status}")
    for name, reasons in r.flags.items():
        print(f"  FLAG {name}: {'; '.join(reasons)}")
    for h in r.hints:
        print(f"  hint: {h}")


# ---- Part 1: synthetic cases (no API calls) ----
text = "ABC Technologies\nInvoice No: INV-1\nDate: 05-12-2026\nDue: 20-12-2026\nSubtotal 20,000.00\nTotal 23,600.00"
base = dict(vendor_name="ABC Technologies", invoice_number="INV-1",
            invoice_date="05-12-2026", due_date="20-12-2026",
            subtotal="20,000.00", gst_amount=None, total_amount="23,600.00")

show("clean-ish", text, RawInvoice(**base))
show("invented total", text, RawInvoice(**{**base, "total_amount": "99,999.00"}))
show("bad year + due before invoice", text.replace("05-12-2026", "05-12-2627"),
     RawInvoice(**{**base, "invoice_date": "05-12-2627", "due_date": "01-12-2026"}))
show("OCR + low quality", text, RawInvoice(**base), method="OCR", low_quality=True)

# ---- Part 2: your real samples (uses the Groq API) ----
for pdf in sorted(Path("sample_invoices").glob("*.pdf")):
    data = pdf.read_bytes()
    try:
        res = extract_text(data)
        if res.is_usable:
            text, method, low_q = res.text, "text layer", False
        else:
            o = ocr_pdf(data)
            text, method, low_q = o.text, "OCR", o.low_quality
        raw = extract_invoice(text)
    except (PDFReadError, OCRError, ExtractionError) as e:
        print(f"\n=== {pdf.name} -> ERROR: {e}")
        continue
    show(pdf.name, text, raw, method, low_q)