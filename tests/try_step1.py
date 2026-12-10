from pathlib import Path
from src.pdf_reader import extract_text, PDFReadError

for pdf in sorted(Path("sample_invoices").glob("*.pdf")):
    try:
        r = extract_text(pdf.read_bytes())
        print(f"{pdf.name:30} pages={r.page_count} chars/page={r.chars_per_page:.0f} usable={r.is_usable}")
    except PDFReadError as e:
        print(f"{pdf.name:30} ERROR: {e}")