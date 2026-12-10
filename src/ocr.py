import io
import os
from dataclasses import dataclass

import pymupdf
import pytesseract
from PIL import Image

LOW_DPI_THRESHOLD = 150  # rule of thumb; we'll tune it on real samples


class OCRError(Exception):
    """Raised when OCR can't produce readable text."""


@dataclass
class OCRResult:
    text: str
    min_source_dpi: float | None  # lowest effective DPI among scanned pages
    low_quality: bool             # True if the scan resolution is too low


def _effective_dpi(page) -> float | None:
    """Estimate the real resolution of the scan embedded in this page."""
    infos = page.get_image_info()
    if not infos:
        return None
    widest_px = max(i["width"] for i in infos)
    page_width_inches = page.rect.width / 72  # PDF points -> inches
    return widest_px / page_width_inches


def ocr_pdf(pdf_bytes: bytes, dpi: int = 300) -> OCRResult:
    tesseract_path = os.getenv("TESSERACT_CMD")
    if tesseract_path:
        pytesseract.pytesseract.tesseract_cmd = tesseract_path

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as e:
        raise OCRError("Could not open the PDF for OCR.") from e

    page_texts, source_dpis = [], []
    with doc:
        for page in doc:
            src_dpi = _effective_dpi(page)
            if src_dpi is not None:
                source_dpis.append(src_dpi)

            pix = page.get_pixmap(dpi=dpi)
            image = Image.open(io.BytesIO(pix.tobytes("png")))

            try:
                page_texts.append(pytesseract.image_to_string(image, config="--psm 4"))
            except pytesseract.TesseractNotFoundError as e:
                raise OCRError(
                    "Tesseract is not installed or could not be found. "
                    "Install it or set TESSERACT_CMD in .env."
                ) from e
            except Exception as e:
                raise OCRError(f"OCR failed on page {page.number + 1}.") from e

    text = "\n\n".join(page_texts).strip()
    if not text:
        raise OCRError("OCR ran, but no readable text was found.")

    min_dpi = min(source_dpis) if source_dpis else None
    return OCRResult(
        text=text,
        min_source_dpi=min_dpi,
        low_quality=min_dpi is not None and min_dpi < LOW_DPI_THRESHOLD,
    )