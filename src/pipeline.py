import logging
from dataclasses import dataclass

from src.extractor import ExtractionError, extract_invoice
from src.ocr import OCRError, ocr_pdf
from src.pdf_reader import PDFReadError, extract_text
from src.schemas import Invoice, to_invoice
from src.validators import ReviewResult, review

log = logging.getLogger(__name__)


@dataclass
class InvoiceResult:
    filename: str
    extraction_status: str            # "Success" or "Failed"
    pdf_bytes: bytes = b""            # kept so the app can show the original
    method: str | None = None         # "Text layer" or "OCR"
    error: str | None = None
    invoice: Invoice | None = None
    review: ReviewResult | None = None


def process_one(filename: str, pdf_bytes: bytes) -> InvoiceResult:
    """Run one PDF through the whole pipeline. Never raises: problems become 'Failed' results."""
    try:
        pdf = extract_text(pdf_bytes)
        if pdf.is_usable:
            text, method, low_quality = pdf.text, "Text layer", False
        else:
            ocr = ocr_pdf(pdf_bytes)
            text, method, low_quality = ocr.text, "OCR", ocr.low_quality
        raw = extract_invoice(text)
    except (PDFReadError, OCRError, ExtractionError) as e:
        return InvoiceResult(filename, "Failed", pdf_bytes=pdf_bytes, error=str(e))
    except Exception:
        # Last-resort net so one unexpected bug can't kill a whole batch.
        log.exception("Unexpected error processing %s", filename)
        return InvoiceResult(filename, "Failed", pdf_bytes=pdf_bytes,
                             error="Unexpected error while processing this file.")

    invoice = to_invoice(raw)
    result = review(text, raw, invoice, method, low_quality)
    return InvoiceResult(filename, "Success", pdf_bytes=pdf_bytes,
                         method=method, invoice=invoice, review=result)