import io
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from src.pipeline import InvoiceResult

HEADERS = [
    "Vendor Name", "Invoice Number", "Invoice Date", "Due Date",
    "Subtotal", "GST", "Total",
    "Source PDF", "Extraction Status", "Validation Status",
    "Extraction Method", "Fields Requiring Review", "Review Notes",
]
WIDTHS = [26, 16, 13, 13, 12, 12, 12, 30, 16, 16, 16, 28, 70]
AMBER = PatternFill("solid", start_color="FFF2CC")
RED = PatternFill("solid", start_color="F8CBAD")
MASTER_PATH = Path("invoices_master.xlsx")


class MasterFileError(Exception):
    """Raised when the master Excel file can't be read or saved."""


@dataclass
class AppendSummary:
    added: int
    duplicates: list[str]   # filenames skipped because the invoice was already in the file


def _row(r: InvoiceResult) -> list:
    if r.invoice is None:  # failed file
        return [None] * 7 + [r.filename, "Failed", "Not checked", None, "(whole file)", r.error]

    inv, rv = r.invoice, r.review
    notes = [f"{k}: {'; '.join(v)}" for k, v in rv.flags.items()]
    if rv.missing:
        notes.append("Not on invoice: " + ", ".join(rv.missing))
    notes += rv.hints
    return [
        inv.vendor_name, inv.invoice_number, inv.invoice_date, inv.due_date,
        inv.subtotal, inv.gst_amount, inv.total_amount,
        r.filename, "Success", rv.status, r.method,
        ", ".join(rv.fields_requiring_review), " | ".join(notes),
    ]


def _new_workbook():
    wb = Workbook()
    ws = wb.active
    ws.title = "Invoices"
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    for i, width in enumerate(WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    return wb, ws


def _append_row(ws, r: InvoiceResult) -> None:
    ws.append(_row(r))
    row_num = ws.max_row
    for cell in ws[row_num]:
        # openpyxl would treat text starting with "=" as a formula. Invoice text is
        # untrusted, so force every text cell to stay plain text.
        if isinstance(cell.value, str):
            cell.data_type = "s"
    for col in (3, 4):
        ws.cell(row=row_num, column=col).number_format = "DD-MM-YYYY"
    for col in (5, 6, 7):
        ws.cell(row=row_num, column=col).number_format = "#,##0.00"
    fill = RED if r.extraction_status == "Failed" else (
        AMBER if r.review.status == "Needs review" else None)
    if fill:
        for cell in ws[row_num]:
            cell.fill = fill


def build_workbook(results: list[InvoiceResult]) -> bytes:
    """A fresh workbook for the 'Download Excel' button."""
    wb, ws = _new_workbook()
    for r in results:
        _append_row(ws, r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _dup_key(vendor, number, total):
    """Same vendor + invoice number + total = same invoice. No number = never a duplicate."""
    if number is None or str(number).strip() == "":
        return None
    total_key = round(float(total), 2) if total is not None else None
    return (str(vendor or "").strip().casefold(), str(number).strip().casefold(), total_key)


def append_to_master(results: list[InvoiceResult], path: Path = MASTER_PATH) -> AppendSummary:
    """Add rows to the master workbook, skipping invoices that are already in it."""
    results = [r for r in results if r.invoice is not None]  # failed files are never added

    if path.exists():
        try:
            wb = load_workbook(path)
        except Exception as e:
            raise MasterFileError("The master Excel file could not be opened. Is it damaged?") from e
        ws = wb["Invoices"] if "Invoices" in wb.sheetnames else wb.active
        if [c.value for c in ws[1]] != HEADERS:
            raise MasterFileError(
                "The master file's columns don't match this app. Rename or move it and try again.")
    else:
        wb, ws = _new_workbook()

    seen = {
        _dup_key(row[0], row[1], row[6])
        for row in ws.iter_rows(min_row=2, values_only=True)
    }
    added, duplicates = 0, []
    for r in results:
        inv = r.invoice
        key = _dup_key(inv.vendor_name, inv.invoice_number, inv.total_amount)
        if key is not None and key in seen:
            duplicates.append(r.filename)
            continue
        _append_row(ws, r)
        seen.add(key)
        added += 1

    if added:
        try:
            wb.save(path)
        except PermissionError as e:
            raise MasterFileError(
                "Could not save the master file. Close it in Excel and try again.") from e
    return AppendSummary(added, duplicates)