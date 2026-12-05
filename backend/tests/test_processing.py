"""Offline test suite for the Task 1 document-processing layer.

Scope
    Exercises the three pipelines and the dispatcher in ``app.processing`` end to end,
    against real fixture files generated on the fly into pytest's ``tmp_path``. It
    covers every Task 1 requirement: digital-PDF text extraction, OCR fallback for
    scanned pages, standalone image OCR, multi-page PDFs, multi-sheet Excel, CSV
    parsing, poor-input/corrupt-file isolation, and unknown-type handling.

No network, no key
    The only external dependency of the processing layer is the Groq vision call inside
    ``ocr.ocr_image``. Every test that would reach it instead monkeypatches it with a
    deterministic stub, so the whole suite runs with no ``GROQ_API_KEY``, no ``groq``
    package, and no network — which is what lets it run in CI and locally offline. Two
    bind points are patched because the symbol is imported into two namespaces:
    ``app.processing.ocr.ocr_image`` (used by the image strategy) and
    ``app.processing.pdf.ocr_image`` (used by the PDF scan-fallback).

Fixtures
    - ``digital_pdf``  : a two-page PDF built with PyMuPDF — page 1 carries real text,
                         page 2 is deliberately left blank so the pipeline must treat it
                         as a scan and route it through OCR. This single file proves both
                         the text branch and the OCR branch, the per-page method flag,
                         and the ``page_count``/``ocr_pages`` counters at once.
    - ``excel_book``   : a workbook with two named sheets written via pandas, proving the
                         multi-sheet requirement and record extraction.
    - ``csv_file``     : a small CSV, proving the single-table branch and record shape.
    - ``png_file``     : a generated PNG, proving the standalone image-OCR strategy and
                         the uniform page/metadata shape it returns.

What each test asserts
    - PDF: status success, doc_type ``pdf``, the inserted text is recovered, the blank
      page is flagged ``method="ocr"`` with the stub text, and metadata reports two pages
      with exactly one OCR page.
    - Image: doc_type ``image``, the stub transcription is returned, the single page is
      flagged ``method="ocr"``.
    - Excel: doc_type ``spreadsheet``, two sheets discovered with their names in order,
      and row records are parsed back out.
    - CSV: one sheet, records parsed, values preserved.
    - Corrupt file: a ``.pdf`` of random bytes returns ``status="failed"`` with a
      populated ``error`` and does not raise — the core "don't crash the batch" contract.
    - Unknown type: a ``.txt`` file returns ``status="failed"`` and doc_type ``unknown``.
    - Batch: ``process_batch`` over a good and a corrupt file returns both results in
      input order, one success and one failure, proving per-file isolation across a batch.

Determinism
    Every assertion is exact and self-contained: fixtures are generated inside the test,
    the OCR stub returns a fixed string, and no test depends on another's state or on
    any file outside ``tmp_path``. That makes the suite order-independent and repeatable,
    which is what lets it gate CI and back the measured numbers in the evaluation report.

How to run
    From the ``backend`` directory (conda env ``docintel``):
        python -m pytest tests/test_processing.py -q
    A single test can be selected with the usual node id, for example:
        python -m pytest tests/test_processing.py::test_pdf_text_and_ocr_fallback -q
    No ``GROQ_API_KEY`` and no network are required because the Groq call is stubbed.

Import path
    The test inserts the ``backend`` directory onto ``sys.path`` so ``app.processing`` is
    importable whether pytest is invoked from the repo root or from ``backend``, without
    requiring an installed package or a separate conftest.

Not covered here
    The legacy ``.xls`` binary branch is not exercised by a generated fixture because
    writing ``.xls`` needs ``xlwt``, which is not a project dependency; that branch shares
    the identical ``read_excel`` code path as ``.xlsx``. Real OCR accuracy against real
    scans is intentionally out of scope for unit tests and is measured instead by the
    separate evaluation report, which runs the live Groq model over a labelled dataset.
    Isolation itself, by contrast, is asserted here as a hard contract, not a metric.
"""
import sys
from pathlib import Path

import pandas as pd
import pymupdf
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.processing import ProcessedDoc, process_batch, process_file


@pytest.fixture(autouse=True)
def _stub_ocr(monkeypatch):
    monkeypatch.setattr("app.processing.ocr.ocr_image", lambda data, mime="image/png": "STUB OCR TEXT")
    monkeypatch.setattr("app.processing.pdf.ocr_image", lambda data, mime="image/png": "STUB OCR TEXT")


@pytest.fixture
def digital_pdf(tmp_path):
    path = tmp_path / "doc.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "INVOICE INV-001 TOTAL 100.00")
    doc.new_page()
    doc.save(str(path))
    doc.close()
    return path


def test_pdf_text_and_ocr_fallback(digital_pdf):
    result = process_file(digital_pdf)
    assert result.status == "success" and result.doc_type == "pdf"
    assert "INV-001" in result.pages[0]["text"] and result.pages[0]["method"] == "text"
    assert result.pages[1]["method"] == "ocr" and result.pages[1]["text"] == "STUB OCR TEXT"
    assert result.metadata == {"page_count": 2, "ocr_pages": 1}


def test_image_ocr(tmp_path):
    path = tmp_path / "scan.png"
    Image.new("RGB", (64, 32), "white").save(path)
    result = process_file(path)
    assert result.doc_type == "image" and result.status == "success"
    assert result.text == "STUB OCR TEXT" and result.pages[0]["method"] == "ocr"


def test_excel_multisheet(tmp_path):
    path = tmp_path / "book.xlsx"
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame({"qty": [2], "price": [5]}).to_excel(writer, sheet_name="Items", index=False)
        pd.DataFrame({"total": [10]}).to_excel(writer, sheet_name="Summary", index=False)
    result = process_file(path)
    assert result.doc_type == "spreadsheet" and result.metadata["sheet_count"] == 2
    assert result.metadata["sheet_names"] == ["Items", "Summary"]
    assert result.pages[0]["records"] == [{"qty": 2, "price": 5}]


def test_csv(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("name,amount\nWidget,42\n")
    result = process_file(path)
    assert result.status == "success" and result.metadata["sheet_count"] == 1
    assert result.pages[0]["records"] == [{"name": "Widget", "amount": 42}]


def test_corrupt_file_is_isolated(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.4 not really a pdf \x00\x01\x02")
    result = process_file(path)
    assert isinstance(result, ProcessedDoc) and result.status == "failed" and result.error


def test_unknown_type(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello")
    result = process_file(path)
    assert result.status == "failed" and result.doc_type == "unknown"


def test_batch_isolation(tmp_path, digital_pdf):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"garbage")
    results = process_batch([digital_pdf, bad])
    assert [r.status for r in results] == ["success", "failed"]
