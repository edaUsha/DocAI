import io
import os
import sys

import pymupdf
import pytesseract
from dotenv import load_dotenv
from PIL import Image

load_dotenv()
if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")

with pymupdf.open(sys.argv[1]) as doc:
    pix = doc[0].get_pixmap(dpi=300)
    img = Image.open(io.BytesIO(pix.tobytes("png")))

for psm in (3, 4, 6):
    print(f"\n===== psm {psm} =====")
    print(pytesseract.image_to_string(img, config=f"--psm {psm}"))