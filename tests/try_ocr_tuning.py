import io
import os
from pathlib import Path

import pymupdf
import pytesseract
from dotenv import load_dotenv
from PIL import Image, ImageOps

load_dotenv()
if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")

PDF = Path("sample_invoices/scanned_images.pdf")
KEYWORDS = ["INVOICE", "DUE DATE", "DISCOUNT", "SHIPPING",
            "TOTAL", "AMOUNT PAID", "BALANCE DUE", "TERMS"]

out_dir = Path("ocr_experiments")
out_dir.mkdir(exist_ok=True)

import pymupdf

src = pymupdf.open("sample_invoices/invoice_Ann Steele_33707.pdf")
out = pymupdf.open()
for page in src:
    pix = page.get_pixmap(dpi=300)
    new_page = out.new_page(width=page.rect.width, height=page.rect.height)
    new_page.insert_image(new_page.rect, pixmap=pix)
out.save("sample_invoices/scanned_ann_steele.pdf")

with pymupdf.open(PDF) as doc:
    page = doc[0]
    print("Embedded image size(s):", [(i["width"], i["height"]) for i in page.get_image_info()])

    for dpi in (300, 400):
        pix = page.get_pixmap(dpi=dpi)
        base = Image.open(io.BytesIO(pix.tobytes("png")))

        for prep in ("none", "gray"):
            img = base if prep == "none" else ImageOps.autocontrast(ImageOps.grayscale(base))

            for psm in (3, 6):
                text = pytesseract.image_to_string(img, config=f"--psm {psm}")
                name = f"dpi{dpi}_{prep}_psm{psm}"
                (out_dir / f"{name}.txt").write_text(text, encoding="utf-8")
                hits = sum(k in text.upper() for k in KEYWORDS)
                print(f"{name:22} labels found: {hits}/{len(KEYWORDS)}   chars: {len(text)}")