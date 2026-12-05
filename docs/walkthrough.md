# Application Walkthrough

> **Deliverable 8 — recorded walkthrough.** A real **screen recording** of the running app is
> at [`walkthrough.webm`](walkthrough.webm) (~2 min 20 s, 1280×800): a complete tour captured live
> against the running servers, visiting every section — inspecting an extracted invoice of **each
> type** (PDF, image/OCR with raw text, CSV, XLSX), both validation cases (missing fields, and
> duplicate + cross-document total mismatch), **multiple** documents uploaded in one batch and
> processed *pending* → *completed*, a field **corrected and re-validated** (introducing then
> clearing a totals error), a document **reprocessed**, the needs-review and every status filter,
> **two keyword and two semantic** searches, a disallowed file type rejected at upload, and the
> backend **REST API** (interactive OpenAPI/Swagger docs at `/docs`).
> The screenshots and GIF below mirror the same flow for quick reference.

The video (`walkthrough.webm`, open in any browser or VLC) plays the end-to-end flow. An
**animated GIF** of the six stages is in
[`walkthrough/walkthrough.gif`](walkthrough/walkthrough.gif) (assembled from the live
screenshots below).

![Animated walkthrough](walkthrough/walkthrough.gif)

The flow below follows every Task 6 requirement in order: upload → progress → inspect →
validate → correct → search.

---

## 1. Dashboard & document list

The landing view: a header with the multi-file upload control, a search/filter bar
(query, keyword/semantic mode, status filter, needs-review checkbox), and the document
list with per-document status and review badges.

![Dashboard](walkthrough/1-dashboard.png)

## 2. Multi-file upload & progress monitoring

Selecting several files (PDF, CSV, XLSX, PNG) uploads them in one request and shows an
"N uploaded" note. The list then shows each document advancing **Pending → Processing →
Completed** live, via a 2.5 s auto-poll that stops once nothing is in flight. (Rejected
file types appear as `rejected: <name>` — the extension allowlist blocks anything that
isn't a supported document.)

![Multi-file upload & progress](walkthrough/7-multi-upload.png)

## 3. Inspect extracted information

Clicking a document opens the detail panel with the structured invoice the LLM extracted:
the eight scalar fields, the line-items table, and the collapsible raw extracted text.
Below is an **image invoice** — proof the OCR → extraction → display path works end to end
(the PNG was transcribed by the vision model, then parsed into fields).

![Extracted detail (image/OCR)](walkthrough/2-extracted-detail.png)

## 4. Review validation errors

Documents that fail a validation rule carry a "needs Review" badge and show the issues by
severity. Here the same invoice (`DEMO-2026-0420`) appears on two documents with different
totals, so both a **duplicate-invoice** error and a **cross-document verification** error
("Total 1750.0 … disagrees with 1800.0 on another document") are surfaced.

![Validation errors](walkthrough/3-validation-error.png)

## 5. Correct values (with re-validation)

Any of the eight scalar fields can be edited inline and saved. The correction is merged,
the invoice is re-coerced and re-validated, and the panel updates immediately — a fix can
clear an error, or (shown below) introducing an inconsistent value raises a fresh one:
editing Tax to 200 so that `subtotal + tax ≠ total` flags the invoice for review with
"total: subtotal (800.0) + tax (200.0) = 1000.0 does not equal total (960.0)".

![Correction & re-validation](walkthrough/8-correction-revalidation.png)

## 6. Search previously processed documents

Keyword mode matches a substring of filename/extracted text; semantic mode embeds the query
and ranks by cosine similarity, so a conceptual phrase that appears in no document verbatim
still returns the closest matches. Status and needs-review filters compose with either mode.

![Semantic search](walkthrough/4-semantic-search.png)

## 7. Upload security — bad file types rejected

Uploading a disallowed type (here `notaninvoice.txt`) is refused at the trust boundary by
the extension allowlist: the file is not stored or scheduled, and the UI reports
"0 uploaded · rejected: notaninvoice.txt". A mixed batch still succeeds for its valid members.

![Rejected file type](walkthrough/5-rejected-filetype.png)

## 8. Status filter

The status dropdown narrows the list to one lifecycle state. Filtering to `failed` after the
`.env` fix returns "No documents" — every document processed successfully.

![Status filter](walkthrough/6-status-filter.png)

## 9. Backend REST API (OpenAPI / Swagger)

The FastAPI backend auto-generates interactive OpenAPI docs at `/docs` from its typed
handlers — a live contract for all seven Task 4 endpoints: upload, list, status, search,
results, corrections, and reprocess.

![REST API docs](walkthrough/9-api-docs.png)

---

## What was verified against the live system

All of the above was exercised by clicking through the running app (browser automation),
with the backend calling the real Groq models:

- Multi-file upload (4 files) and background processing of all four file types.
- Live progress badges and auto-poll.
- Image-OCR extraction, PDF text extraction, CSV and XLSX parsing.
- A 1000-page digital PDF processed in ~0.18 s at ~106 MB peak memory (page-wise).
- A full 1000-page **scanned** (image-only) PDF OCR'd end-to-end via the local Tesseract
  engine (`OCR_ENGINE=local`): 1000/1000 pages, **0 failures**, ~0.49 s/page, ~847 MB bounded RSS.
- Validation errors (duplicate, total mismatch, and cross-document total reconciliation),
  corrections, and re-validation (including after a manual correction).
- Keyword and semantic search, status and needs-review filters.
- Bad-filetype rejection and per-file size cap at the upload boundary.
- Backend test suite: 43 passing (`backend/tests/TEST_RESULTS.md`).
- Evaluation on a labeled dataset with measured metrics (`evaluation/report.md`).
