import json
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from src.extractor import ExtractionError, extract_invoice
from src.ocr import OCRError, ocr_pdf
from src.pdf_reader import PDFReadError, extract_text
from src.schemas import RawInvoice, to_invoice

if "--schema" in sys.argv:  # python try_step4.py --schema
    print(json.dumps(RawInvoice.model_json_schema(), indent=2))
    sys.exit()

for pdf in sorted(Path("sample_invoices").glob("*.pdf")):
    data = pdf.read_bytes()
    print(f"\n=== {pdf.name} ===")
    try:
        result = extract_text(data)
        text, method = (result.text, "text layer") if result.is_usable else (ocr_pdf(data).text, "OCR")
        raw = extract_invoice(text)
    except (PDFReadError, OCRError, ExtractionError) as e:
        print("ERROR:", e)
        continue

    print(f"method: {method}")
    print("raw   :", raw.model_dump())
    invoice = to_invoice(raw)
    print("parsed:", invoice.model_dump(exclude_none=True))