from datetime import date
from decimal import Decimal

import pymupdf
import pytest
from openpyxl import Workbook, load_workbook

from src import processed_store
from src.excel_export import MasterFileError, append_to_master
from src.pdf_reader import PDFReadError, extract_text
from src.pipeline import InvoiceResult, process_one
from src.schemas import Invoice
from src.validators import ReviewResult


def make_pdf(items) -> bytes:
    """Build a tiny PDF in memory. items = [((x, y), text), ...]"""
    doc = pymupdf.open()
    page = doc.new_page()
    for point, text in items:
        page.insert_text(point, text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


# ---------- pdf_reader ----------

def test_label_and_value_end_up_on_the_same_line():
    pdf = make_pdf([((72, 100), "Subtotal:"), ((300, 100), "$11.36"),
                    ((72, 120), "Total:"), ((300, 120), "$10.86")])
    text = extract_text(pdf).text
    assert "Subtotal:   $11.36" in text
    assert "Total:   $10.86" in text


def test_pdf_with_text_is_usable():
    pdf = make_pdf([((72, 100 + 20 * i), f"Invoice line number {i} with some words") for i in range(5)])
    assert extract_text(pdf).is_usable is True


def test_blank_pdf_is_detected_as_needing_ocr():
    assert extract_text(make_pdf([])).is_usable is False


@pytest.mark.parametrize("data", [b"", b"this is not a pdf"])
def test_invalid_pdf_raises_clean_error(data):
    with pytest.raises(PDFReadError):
        extract_text(data)


# ---------- pipeline ----------

def test_bad_file_becomes_a_failed_result_not_a_crash():
    res = process_one("broken.pdf", b"this is not a pdf")
    assert res.extraction_status == "Failed"
    assert res.invoice is None
    assert res.error


# ---------- master Excel ----------

def make_result(filename, vendor, number, total):
    inv = Invoice(vendor_name=vendor, invoice_number=number,
                  invoice_date=date(2026, 2, 2), total_amount=Decimal(total))
    return InvoiceResult(filename, "Success", method="Text layer", invoice=inv, review=ReviewResult())


def test_append_adds_rows_and_skips_duplicates(tmp_path):
    path = tmp_path / "master.xlsx"
    first = append_to_master([make_result("a.pdf", "SuperStore", "100", "50.00"),
                              make_result("b.pdf", "SuperStore", "101", "60.00")], path)
    assert first.added == 2

    again = append_to_master([make_result("a_again.pdf", "superstore", "100", "50.00")], path)
    assert again.added == 0
    assert again.duplicates == ["a_again.pdf"]
    assert load_workbook(path)["Invoices"].max_row == 3     # header + 2 rows


def test_invoice_without_a_number_is_never_called_a_duplicate(tmp_path):
    path = tmp_path / "master.xlsx"
    summary = append_to_master([make_result("a.pdf", "Shop", None, "10.00"),
                                make_result("b.pdf", "Shop", None, "10.00")], path)
    assert summary.added == 2


def test_failed_files_are_never_added(tmp_path):
    path = tmp_path / "master.xlsx"
    summary = append_to_master([InvoiceResult("x.pdf", "Failed", error="boom")], path)
    assert summary.added == 0
    assert not path.exists()


def test_master_file_with_wrong_columns_is_refused(tmp_path):
    path = tmp_path / "master.xlsx"
    wb = Workbook()
    wb.active.append(["Some", "Other", "Columns"])
    wb.save(path)
    with pytest.raises(MasterFileError):
        append_to_master([make_result("a.pdf", "Shop", "1", "10.00")], path)


def test_text_starting_with_equals_stays_plain_text(tmp_path):
    path = tmp_path / "master.xlsx"
    append_to_master([make_result("a.pdf", "=1+1", "7", "10.00")], path)
    cell = load_workbook(path)["Invoices"].cell(row=2, column=1)
    assert cell.value == "=1+1"
    assert cell.data_type == "s"        # a string, not a formula


# ---------- processed-email memory ----------

@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "processed.json"
    monkeypatch.setattr(processed_store, "STORE_PATH", path)
    return path


def test_store_starts_empty(store):
    assert processed_store.load_processed() == set()


def test_store_remembers_ids_across_calls(store):
    processed_store.mark_processed({"a1", "b2"})
    processed_store.mark_processed({"c3"})
    assert processed_store.load_processed() == {"a1", "b2", "c3"}


def test_damaged_store_file_is_treated_as_empty(store):
    store.write_text("{{ not json", encoding="utf-8")
    assert processed_store.load_processed() == set()