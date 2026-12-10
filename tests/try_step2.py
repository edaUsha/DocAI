from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # reads .env so TESSERACT_CMD (if set) is available

from src.ocr import OCRError, ocr_pdf
from src.pdf_reader import PDFReadError, extract_text

for pdf in sorted(Path("sample_invoices").glob("*.pdf")):
    data = pdf.read_bytes()
    try:
        result = extract_text(data)
        if result.is_usable:
            text, method = result.text, "text layer"
        else:
            ocr = ocr_pdf(data)
            text, method = ocr.text, f"OCR, source ~{ocr.min_source_dpi:.0f} DPI, low_quality={ocr.low_quality}"
    except (PDFReadError, OCRError) as e:
        print(f"\n=== {pdf.name} === ERROR: {e}")
        continue

    print(f"\n=== {pdf.name} [{method}] ===")
    print(text[:400])