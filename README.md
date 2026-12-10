# DocuFlow AI: Intelligent Invoice Extraction

Upload PDF invoices (digital or scanned) and get structured, validated data with every uncertain field flagged for a human to check. Results can be exported to Excel, and invoices can optionally be pulled from a Gmail label.



https://github.com/user-attachments/assets/825cee8c-0ecc-49a7-b3f5-47a0de84fd2d


> **Live demo:** [add your Hugging Face Spaces link]  
> **Note:** the hosted demo supports PDF upload only. Gmail and master-Excel features run locally.


<!-- Add 2-3 screenshots to a docs/ folder: summary table, side-by-side review, Excel output. -->
<img width="836" height="401" alt="Screenshot 2026-12-10 115751" src="https://github.com/user-attachments/assets/76dff737-b8f4-45df-a86b-9b73da1c2e04" />

## What it does

1. **Reads the invoice.** Digital PDFs are read directly with PyMuPDF. If a PDF has too little text (a scan), it falls back to Tesseract OCR.
2. **Extracts 7 fields** with an LLM (Groq): vendor name, invoice number, invoice date, due date, subtotal, GST/tax amount, total amount. The model is told to copy values exactly as printed and to return `null` instead of guessing.
3. **Validates** the response with Pydantic, then runs extra checks: is each value actually in the document text, are the dates plausible, does the total roughly match the subtotal.
4. **Shows the result next to the original page**, with flagged fields marked, so a person can verify before anything is exported.
5. **Exports** one row per invoice to Excel (download, or appended to a master workbook with duplicate skipping).

## How it works

```mermaid
flowchart TD
    A[PDF upload or Gmail label] --> B[PyMuPDF text extraction<br/>rebuilt into visual lines]
    B -->|enough text| D
    B -->|scanned: little or no text| C[Tesseract OCR<br/>300 DPI, page mode 4]
    C --> D[LLM extraction via Groq<br/>strict JSON schema, null if unsure]
    D --> E[Pydantic: RawInvoice to Invoice<br/>real dates and Decimal amounts]
    E --> F[Validation checks<br/>grounding, date plausibility, arithmetic hint]
    F --> G[Streamlit review screen<br/>original beside extracted values]
    G --> H[Excel download or master workbook]
```

Only the LLM step is probabilistic. Everything around it is ordinary, testable code, and the checks sit on both sides of the model.

## Design decisions

- **Two data types, not one.** `RawInvoice` is what the LLM said (every value is text exactly as printed, or `null`). `Invoice` is what the code understood (real dates, `Decimal` amounts). Keeping the raw text lets the validators check "does this value really appear in the document?"
- **No RAG or embeddings.** An invoice fits easily in the model's context, and the fields are spread across the whole page. Retrieval would add a new way to fail (missing the chunk with the total) and save nothing.
- **Strict JSON schema output.** The Groq request uses structured outputs, so the response always has the right shape. Strict mode guarantees shape, not truth, so values are still checked.
- **Missing is `null`, never a guess.** The prompt forbids calculating or completing values. A missing key is a validation error, while a `null` is accepted.
- **Text rebuilt into visual lines.** PyMuPDF's default text order separated labels from values (`Subtotal:` and `$11.36` ended up far apart), and the model correctly refused to guess the pairing. Rebuilding each line from word positions fixed it.
- **Money as `Decimal`, with a decimal-comma guard.** `1.234,56` is rejected instead of silently becoming `1.23456`.
- **Arithmetic is a hint, not a verdict.** Discounts and shipping legitimately make the total differ from subtotal + tax, so a mismatch is shown as information only.
- **Every OCR row is flagged for review.** The evaluation below shows why.
- **Spreadsheet injection protection.** Invoice text is untrusted, so cells are forced to plain text and a value like `=1+1` is never executed as a formula.
- **Gmail access is read-only and label-based.** The app requests only the `gmail.readonly` scope, reads only emails with a chosen label, and remembers processed email IDs locally so it doesn't re-extract old invoices.

## Evaluation

The pipeline was scored against hand-labelled answers using `eval/run_eval.py`.

**Test set:** 20 files, 140 field values.
- 8 original invoices (6 digital, 2 scans).
- 12 degraded scans made from 3 of the digital invoices (lower resolution, slight rotation, added noise), reusing the same correct answers.

### Accuracy by text source

| Source | Values correct |
|---|---|
| Text layer (digital PDFs) | 100% (42/42) |
| OCR (scanned and degraded) | 82.7% (81/98) |
| **Overall** | **87.9% (123/140)** |

### Accuracy by scan quality

| Variant | Accuracy |
|---|---|
| Original files | 100% (56/56) |
| Slightly rotated | 95.2% (20/21) |
| Noisy | 85.7% (18/21) |
| Low resolution (100 DPI) | 81.0% (17/21) |
| Very low resolution (72 DPI) | 57.1% (12/21) |

### Accuracy by field

| Field | Accuracy | Wrong | Missed (`null`) |
|---|---|---|---|
| vendor_name | 65.0% | 5 | 2 |
| invoice_number | 80.0% | 4 | 0 |
| due_date | 90.0% | 0 | 2 |
| invoice_date | 95.0% | 0 | 1 |
| subtotal | 95.0% | 0 | 1 |
| gst_amount | 95.0% | 0 | 1 |
| total_amount | 95.0% | 1 | 0 |

### What the results show

- **No invented values.** Across all 140 values, the model never filled in a field that isn't on the invoice (0 spurious). When it was unsure it returned `null` (7 cases).
- **Errors come from OCR, not the model.** All 10 wrong values came from degraded scans, for example the OCR reading `2026` as `2076` in an invoice number, or a stylised logo being read as "sige". A trickier case: when the real invoice number was unreadable, the model returned a different ID from the page (the order ID) instead of `null`.
- **Wrong values were not caught by field-level checks (0 of 10).** The grounding check cannot catch an OCR misread, because the wrong value genuinely appears in the OCR text. The 10 wrong values were only flagged because **every OCR row carries a blanket "verify all values" warning**, which is a policy and not detection. Wrong values from the text layer: none.
- **Amounts held up better than names and IDs** in this set, but one total was read wrongly at very low resolution (`1,739.69` came back as `51,759.69`).

### Caveats

- The set is small. The 8 originals include 5 invoices from one template, so there are only a few distinct layouts. Each scan-quality row covers just 21 values, so one value moves the percentage by about 5 points.
- Degraded scans are synthetic. Real phone photos and office scans will fail in different ways.
- Results vary slightly between runs. Two runs on the same files differed by a value or two (for example `total_amount` had 0 wrong in one run and 1 in the next), so treat the numbers as approximate.
- Labels were written by hand from the PDFs.

Run it yourself: `python eval/run_eval.py` (needs a Groq API key).

## Limitations

- **OCR digit errors can pass every automatic check.** A misread digit still "appears in the text". Human review is required for any scanned invoice.
- **Grounding proves a value appears somewhere in the text, not that it is the right line.** The model could pick a different amount that happens to occur in the document.
- **Tested mostly on US-style invoices.** GST is returned only when the invoice prints a single tax total. If tax is split into components (CGST + SGST), the field is `null` by design and the model is not allowed to add them up. This case is not yet covered by the evaluation set.
- **Whole-document OCR decision.** A PDF is treated as either digital or scanned. A file mixing both is not handled per page.
- **Duplicate detection is simple.** Same vendor + invoice number + total counts as the same invoice. It will miss duplicates where OCR read a value differently the second time.
- **Invoice text is sent to the Groq API.** Do not upload confidential invoices unless that is acceptable under your data policy.

## Testing

Unit tests cover amount and date parsing, schema validation, the validation rules, PDF reading, Excel de-duplication and formula safety, and failure handling (a corrupt PDF becomes a "Failed" row instead of crashing a batch). The LLM and OCR layers are measured by the evaluation script above instead, because their outputs are not repeatable.

```bash
pytest -v
```

## Setup

Requires Python 3.10+ and the Tesseract OCR engine installed on your machine.

```bash
git clone [your repo URL]
cd docuflow-ai
python -m venv venv
venv\Scripts\activate          # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file:

```
GROQ_API_KEY=your_key_here
# Optional:
# GROQ_MODEL=openai/gpt-oss-20b
# TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
```

Run the app:

```bash
streamlit run app.py
```

### Optional: Gmail (local only)

1. In Google Cloud, create a project, enable the Gmail API, configure the OAuth consent screen, add yourself as a test user, and create a **Desktop app** OAuth client.
2. Save the downloaded file as `credentials.json` in the project root.
3. Create a Gmail label called `Invoices` and apply it to emails with PDF invoices.
4. Use the **Fetch from Gmail** tab. The first run opens a browser to sign in.

While the Google app is in Testing status, sign-in expires after about 7 days and must be repeated. `credentials.json`, `token.json` and `processed_emails.json` are git-ignored and must never be committed.

## Project structure

```
docuflow-ai/
├── app.py                    # Streamlit UI
├── src/
│   ├── pdf_reader.py         # PyMuPDF text extraction, scan detection
│   ├── ocr.py                # Tesseract OCR fallback
│   ├── extractor.py          # prompt and Groq call
│   ├── schemas.py            # RawInvoice / Invoice, parsing helpers
│   ├── validators.py         # grounding, date and arithmetic checks
│   ├── pipeline.py           # one PDF in, one result out (never crashes)
│   ├── excel_export.py       # download workbook, master workbook
│   ├── gmail_source.py       # read-only Gmail attachment fetch
│   └── processed_store.py    # remembers processed email IDs
├── eval/                     # labelled invoices and scoring script
└── tests/
```

## Tech stack

Python, PyMuPDF, Tesseract (pytesseract), Groq API, Pydantic, Pandas, OpenPyXL, Streamlit, Gmail API, pytest.

## Roadmap

- Field-level OCR confidence (flag values built from low-confidence words), then re-run the evaluation to measure the improvement.
- Capture CGST, SGST and IGST separately and sum them in code, so the model never does arithmetic.
- Larger and more varied evaluation set, including real phone scans.
- Trigger the pipeline from an inbox or folder with a workflow tool such as n8n, calling this code as an API.
- Further Accounts Payable features: purchase order matching, stronger duplicate detection, approval workflow.
