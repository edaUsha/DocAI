from datetime import date
from decimal import Decimal

import pandas as pd
import pymupdf
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from src.excel_export import MasterFileError, append_to_master, build_workbook
from src.gmail_source import GmailError, fetch_pdf_attachments
from src.pipeline import InvoiceResult, process_one

from src.processed_store import load_processed, mark_processed
LABELS = {
    "vendor_name": "Vendor name", "invoice_number": "Invoice number",
    "invoice_date": "Invoice date", "due_date": "Due date",
    "subtotal": "Subtotal", "gst_amount": "GST amount", "total_amount": "Total amount",
}


def fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, date):
        return v.strftime("%d-%m-%Y")
    if isinstance(v, Decimal):
        return f"{v:,.2f}"
    return str(v)


def page_images(pdf_bytes: bytes, max_pages: int = 3) -> list[bytes]:
    try:
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            return [doc[i].get_pixmap(dpi=110).tobytes("png")
                    for i in range(min(doc.page_count, max_pages))]
    except Exception:
        return []


def field_table(r: InvoiceResult) -> pd.DataFrame:
    rows = []
    for name, label in LABELS.items():
        value = getattr(r.invoice, name)
        reasons = r.review.flags.get(name, [])
        if reasons:
            check = "; ".join(reasons)
        elif value is None and name in r.review.missing:
            check = "Not on invoice (optional)"
        else:
            check = "No issue found"
        rows.append({"Field": label, "Extracted value": fmt(value), "Check": check})
    return pd.DataFrame(rows)


st.set_page_config(page_title="DocuFlow AI", layout="wide")
st.title("DocuFlow AI: Invoice Extraction")
st.caption("Extracted values are suggestions. Always compare them with the original invoice.")

jobs: list[tuple[str, bytes, str | None]] = []   # (filename, pdf bytes, Gmail message id or None)

tab_upload, tab_gmail = st.tabs(["Upload PDFs", "Fetch from Gmail (local only)"])

with tab_upload:
    files = st.file_uploader("Upload PDF invoices", type="pdf", accept_multiple_files=True)
    if files and st.button("Extract", type="primary"):
        jobs = [(f.name, f.getvalue(), None) for f in files]

with tab_gmail:
    st.caption("Read-only access. Only emails with the label below are read. "
               "Works only when the app runs on your own computer.")
    label = st.text_input("Gmail label", value="Invoices")
    max_msgs = st.number_input("Max emails to read (newest first)", min_value=1, max_value=20, value=5)
    include_processed = st.checkbox("Include emails I already processed")
    if st.button("Fetch from Gmail and extract"):
        if not label.strip():
            st.error("Enter a label name. This app never reads your whole mailbox.")
        else:
            skip = set() if include_processed else load_processed()
            try:
                with st.spinner("Fetching from Gmail..."):
                    fetched = fetch_pdf_attachments(label.strip(), int(max_msgs), skip)
            except GmailError as e:
                st.error(str(e))
            else:
                if fetched.skipped_messages:
                    st.info(f"Skipped {fetched.skipped_messages} email(s) already processed.")
                if not fetched.attachments:
                    st.warning("No new PDF attachments found for that label.")
                jobs = [(a.filename, a.data, a.message_id) for a in fetched.attachments]

if jobs:
    results, progress = [], st.progress(0.0)
    ok_ids, failed_ids = set(), set()
    for i, (name, data, msg_id) in enumerate(jobs):
        with st.spinner(f"Processing {name}..."):
            res = process_one(name, data)
        results.append(res)
        if msg_id:
            (ok_ids if res.invoice is not None else failed_ids).add(msg_id)
        progress.progress((i + 1) / len(jobs))
    st.session_state["results"] = results
    try:
        mark_processed(ok_ids - failed_ids)   # emails with a failed attachment will be retried
    except OSError:
        st.warning("Could not save the list of processed emails; they may be fetched again next time.")

results = st.session_state.get("results")
if results:
    st.subheader("Summary")
    summary = []
    for r in results:
        if r.invoice is None:
            summary.append({"File": r.filename, "Status": "Failed", "Vendor": "", "Invoice #": "",
                            "Date": "", "Total": "", "Needs attention": r.error})
        else:
            summary.append({"File": r.filename, "Status": r.review.status, "Vendor": fmt(r.invoice.vendor_name),
                            "Invoice #": fmt(r.invoice.invoice_number), "Date": fmt(r.invoice.invoice_date),
                            "Total": fmt(r.invoice.total_amount),
                            "Needs attention": ", ".join(r.review.fields_requiring_review)})
    st.dataframe(pd.DataFrame(summary), hide_index=True)

    st.download_button(
        "Download Excel",
        data=build_workbook(results),
        file_name="docuflow_invoices.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    st.subheader("Add to master Excel")
    ok = [r for r in results if r.invoice is not None]
    if ok:
        passed = [r.filename for r in ok if r.review.status == "Passed checks"]
        chosen = st.multiselect(
            "Rows to add (add only invoices you have reviewed)",
            [r.filename for r in ok], default=passed,
        )
        if st.button("Add selected to invoices_master.xlsx"):
            try:
                summary = append_to_master([r for r in ok if r.filename in chosen])
            except MasterFileError as e:
                st.error(str(e))
            else:
                st.success(f"Added {summary.added} row(s) to invoices_master.xlsx.")
                if summary.duplicates:
                    st.warning("Skipped as duplicates: " + ", ".join(summary.duplicates))

    st.subheader("Compare with the original")
    for r in results:
        status = "Failed" if r.invoice is None else r.review.status
        with st.expander(f"{r.filename} [{status}]"):
            if r.invoice is None:
                st.error(r.error)
                continue
            left, right = st.columns(2)
            with left:
                for img in page_images(r.pdf_bytes):
                    st.image(img)
            with right:
                st.caption(f"Text source: {r.method}")
                for reason in r.review.flags.get("(all fields)", []):
                    st.warning(reason)
                st.dataframe(field_table(r), hide_index=True)
                for hint in r.review.hints:
                    st.info(hint)