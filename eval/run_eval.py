import re
import sys
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so "src" can be imported

from src.pipeline import process_one

EVAL_DIR = Path(__file__).resolve().parent
INVOICE_DIR = EVAL_DIR / "invoices"
FIELDS = ["vendor_name", "invoice_number", "invoice_date", "due_date",
          "subtotal", "gst_amount", "total_amount"]
DATE_FIELDS = {"invoice_date", "due_date"}
AMOUNT_FIELDS = {"subtotal", "gst_amount", "total_amount"}


# ---------- normalise both sides to a comparable form ----------

def norm_label(field: str, text: str):
    text = text.strip()
    if not text:
        return None
    if field in AMOUNT_FIELDS:
        try:
            return Decimal(text.replace(",", "").replace("$", ""))
        except InvalidOperation:
            raise ValueError(f"Bad amount in labels.csv for {field}: '{text}'")
    if field == "invoice_number":
        return re.sub(r"[#\s]", "", text).casefold()
    return re.sub(r"\s+", " ", text).casefold() if field == "vendor_name" else text


def norm_actual(field: str, value):
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    if field == "invoice_number":
        return re.sub(r"[#\s]", "", value).casefold()
    if field == "vendor_name":
        return re.sub(r"\s+", " ", value).strip().casefold()
    return value  # Decimal stays Decimal


def outcome(expected, actual) -> str:
    if expected is None and actual is None:
        return "correct_null"   # field absent, and we said null (good)
    if expected is None:
        return "spurious"       # field absent, but we returned a value (invented!)
    if actual is None:
        return "missed"         # field present, but we returned null
    return "correct" if expected == actual else "wrong"


# ---------- run ----------

labels = pd.read_csv(EVAL_DIR / "labels.csv", dtype=str, keep_default_na=False)
records, failed = [], []

for _, row in labels.iterrows():
    if not any(row[f].strip() for f in FIELDS):
        print(f"skipping {row['filename']} (labels not filled in yet)")
        continue
    path = INVOICE_DIR / row["filename"]
    if not path.exists():
        print(f"WARNING: {path} not found")
        continue

    print(f"processing {row['filename']} ...")
    result = process_one(row["filename"], path.read_bytes())
    time.sleep(1)  # be gentle with API rate limits

    if result.invoice is None:
        failed.append((row["filename"], result.error))
        continue

    flags = result.review.flags
    for f in FIELDS:
        expected = norm_label(f, row[f])
        actual = norm_actual(f, getattr(result.invoice, f))
        records.append({
            "file": row["filename"], "method": result.method, "field": f,
            "expected": expected, "actual": actual,
            "outcome": outcome(expected, actual),
            "flagged_field": f in flags,
            "flagged_any": f in flags or "(all fields)" in flags,
        })

# ---------- report ----------

if not records:
    sys.exit("No scored rows. Fill in labels.csv first.")

df = pd.DataFrame(records)
df["is_correct"] = df["outcome"].isin(["correct", "correct_null"])
n_files = df["file"].nunique()

df["variant"] = df["file"].str.extract(r"^deg_([a-z]+)_", expand=False).fillna("original")
print("\n--- Accuracy by variant ---")
print((df.groupby("variant")["is_correct"].mean() * 100).round(1).astype(str).add("%").to_string())

print(f"\n{'=' * 60}\nScored {n_files} file(s), {len(df)} field values")
for name, err in failed:
    print(f"FAILED (not scored): {name}: {err}")

print("\n--- Accuracy per field ---")
per_field = df.groupby("field").agg(
    accuracy=("is_correct", "mean"),
    wrong=("outcome", lambda s: (s == "wrong").sum()),
    missed=("outcome", lambda s: (s == "missed").sum()),
    spurious=("outcome", lambda s: (s == "spurious").sum()),
).reindex(FIELDS)
per_field["accuracy"] = (per_field["accuracy"] * 100).round(1).astype(str) + "%"
print(per_field.to_string())

print("\n--- Accuracy by text source ---")
by_method = df.groupby("method")["is_correct"].agg(["mean", "count"])
by_method["mean"] = (by_method["mean"] * 100).round(1).astype(str) + "%"
print(by_method.rename(columns={"mean": "accuracy", "count": "values"}).to_string())

# The key question: when the pipeline gives a WRONG value, does it warn us?
confident_errors = df[df["outcome"].isin(["wrong", "spurious"])]
print("\n--- Do the checks catch wrong values? ---")
if confident_errors.empty:
    print("No wrong or invented values in this set.")
else:
    total = len(confident_errors)
    print(f"Wrong/invented values: {total}")
    print(f"  flagged on that specific field : {confident_errors['flagged_field'].sum()}/{total}")
    print(f"  flagged incl. the OCR warning  : {confident_errors['flagged_any'].sum()}/{total}")
    print(f"  passed silently                : {(~confident_errors['flagged_any']).sum()}/{total}")
    print(confident_errors[["file", "field", "expected", "actual", "flagged_any"]].to_string(index=False))

df.drop(columns="is_correct").to_csv(EVAL_DIR / "results.csv", index=False)
print("\nFull details saved to eval/results.csv")