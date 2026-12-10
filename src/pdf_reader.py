from dataclasses import dataclass

import pymupdf  # PyMuPDF (its import name is "fitz")


class PDFReadError(Exception):
    """Raised when a file can't be read as a usable PDF."""


@dataclass
class PDFTextResult:
    text: str              # all pages joined together
    page_count: int
    chars_per_page: float  # average non-whitespace characters per page
    is_usable: bool        # True if there is enough text to skip OCR



def _page_text_by_lines(page, y_tolerance: float = 3.0) -> str:
    """Rebuild a page as visual lines so labels and values stay together."""
    words = page.get_text("words")  # (x0, y0, x1, y1, text, block, line, word_no)
    if not words:
        return ""
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))  # top-to-bottom

    lines, current, line_y = [], [], None
    for w in words:
        y = (w[1] + w[3]) / 2
        if current and abs(y - line_y) > y_tolerance:
            lines.append(current)
            current = []
        if not current:
            line_y = y
        current.append(w)
    if current:
        lines.append(current)

    out = []
    for line in lines:
        line.sort(key=lambda w: w[0])  # left-to-right
        parts, prev_x1 = [], None
        for w in line:
            if prev_x1 is not None:
                parts.append("   " if w[0] - prev_x1 > 15 else " ")  # keep column gaps
            parts.append(w[4])
            prev_x1 = w[2]
        out.append("".join(parts))
    return "\n".join(out)


def extract_text(pdf_bytes: bytes, min_chars_per_page: int = 50) -> PDFTextResult:
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as e:
        raise PDFReadError("This file could not be opened as a PDF.") from e

    with doc:
        if doc.needs_pass:
            raise PDFReadError("This PDF is password protected.")
        if doc.page_count == 0:
            raise PDFReadError("This PDF has no pages.")

        pages = [_page_text_by_lines(page) for page in doc]
        page_count = doc.page_count

    # Count only real characters, ignoring spaces and newlines
    total_chars = sum(len("".join(p.split())) for p in pages)
    chars_per_page = total_chars / page_count

    return PDFTextResult(
        text="\n\n".join(pages).strip(),
        page_count=page_count,
        chars_per_page=chars_per_page,
        is_usable=chars_per_page >= min_chars_per_page,
    )