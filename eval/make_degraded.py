import io
from pathlib import Path

import numpy as np
import pandas as pd
import pymupdf
from PIL import Image

EVAL_DIR = Path(__file__).resolve().parent
INVOICE_DIR = EVAL_DIR / "invoices"
LABELS = EVAL_DIR / "labels.csv"

# Digital invoices to degrade (edit this list; use different layouts)
SOURCES = [
    "digital_sarah_chen_design_studio.pdf",
    "invoice_Ann Steele_33707.pdf",
    "invoice_Michelle Arnett_43317.pdf",
]

# (name, render DPI, rotation in degrees, noise strength, JPEG quality)
VARIANTS = [
    ("lowres", 100, 0.0, 0, 70),
    ("verylowres", 72, 0.0, 0, 60),
    ("skewed", 150, 1.5, 0, 80),
    ("noisy", 150, 0.0, 15, 50),
]


def degraded_jpeg(page, dpi, angle, noise, quality) -> bytes:
    pix = page.get_pixmap(dpi=dpi)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
    if angle:
        img = img.rotate(angle, fillcolor=255)
    if noise:
        arr = np.asarray(img, dtype=np.float32)
        arr += np.random.default_rng(0).normal(0, noise, arr.shape)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


labels = pd.read_csv(LABELS, dtype=str, keep_default_na=False)
existing = set(labels["filename"])
new_rows = []

for src_name in SOURCES:
    src_row = labels[labels["filename"] == src_name]
    if src_row.empty:
        print(f"skipping {src_name}: not in labels.csv")
        continue
    for variant, dpi, angle, noise, quality in VARIANTS:
        out_name = f"deg_{variant}_{src_name}"
        if out_name in existing:
            continue
        with pymupdf.open(INVOICE_DIR / src_name) as src, pymupdf.open() as out:
            for page in src:
                jpg = degraded_jpeg(page, dpi, angle, noise, quality)
                new_page = out.new_page(width=page.rect.width, height=page.rect.height)
                new_page.insert_image(new_page.rect, stream=jpg)
            out.save(INVOICE_DIR / out_name)
        row = src_row.iloc[0].copy()
        row["filename"] = out_name   # same correct answers as the original
        new_rows.append(row)
        print(f"created {out_name}")

if new_rows:
    labels = pd.concat([labels, pd.DataFrame(new_rows)], ignore_index=True)
    labels.to_csv(LABELS, index=False)
print(f"added {len(new_rows)} rows to labels.csv")