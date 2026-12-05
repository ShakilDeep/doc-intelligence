# Evaluation Report

Generated: 2026-12-04T18:48:25+00:00  
Dataset: 6 labeled documents (PDF, CSV, XLSX, PNG) in `evaluation/dataset/`  
Pipeline: real `process_file` + `extract_invoice` (live Groq models); labels are ground-truth by construction.

## Headline metrics

| Metric | Value |
|---|---|
| Extraction accuracy (field-level) | 100.0% (48/48 fields) |
| Document success rate | 100.0% (6/6) |
| Document failure rate | 0.0% (0/6) |
| Avg processing time / doc | 1.59 s |
| Total processing time | 9.56 s |

## Per-document results

| Document | Type | Status | Time (s) | Fields correct |
|---|---|---|---|---|
| inv_pdf_1.pdf | pdf | OK | 1.74 | 8/8 |
| inv_pdf_2.pdf | pdf | OK | 1.26 | 8/8 |
| inv_pdf_3.pdf | pdf | OK | 1.21 | 8/8 |
| inv_csv_1.csv | spreadsheet | OK | 1.47 | 8/8 |
| inv_xlsx_1.xlsx | spreadsheet | OK | 1.81 | 8/8 |
| inv_img_1.png | image | OK | 2.07 | 8/8 |

## Scanned-document OCR accuracy (image → OCR → extraction)

Measured on a realistic rendered invoice (proper layout, readable fonts) run through the full
`process_file` → `extract_invoice` pipeline, per OCR engine:

| Engine (`OCR_ENGINE`) | Field accuracy | Notes |
|---|---|---|
| `llm` (Groq vision, default) | **8/8 (100%)** | invoice no., supplier, customer, date, subtotal, tax, total, currency all correct |
| `local` (Tesseract fallback) | 6/8 (75%) | all numeric/id/date/currency correct; two free-text **name** fields slipped ("Ltd" dropped/misplaced) |

The default vision engine extracts scanned invoices accurately; local Tesseract is the
no-quota fallback and is weaker on free-text names but reliable on numbers and ids. (A separate
1000-page *synthetic* scanned-PDF run measured 0 failures and bounded memory at 0.49 s/page;
its lower exact-id score there reflects O↔0 confusion on tiny anti-aliased synthetic digits, a
test-image artifact, not real-invoice accuracy.)

## Notes

Accuracy is the fraction of labeled scalar fields (of 8: invoice number/date, supplier, customer, subtotal, tax, total, currency) matched exactly (money within 0.01).

These documents are clean, machine-generated invoices with unambiguous layouts — the best case, not real-world scans. Expect lower accuracy on noisy photos, rotated/low-DPI scans, and unusual layouts; add such files (with labels) to `dataset/` to measure that. Corrupt-file and batch-isolation failure handling is covered by `backend/tests/`, not this accuracy run. Regenerate: `python evaluation/dataset/make_dataset.py && python evaluation/metrics.py`.
