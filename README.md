# AI-Powered Document Intelligence System

Automates ingestion of business documents (invoices, receipts, scanned PDFs, images,
Excel and CSV), extracts structured invoice data with an LLM, validates it, stores it,
and makes it searchable through a REST API and a React web interface.

Built for the "AI Engineer — AI-Powered Document Intelligence System" task. It implements
all seven tasks: document processing, AI extraction, validation, backend API, database &
search, frontend, and testing & evaluation.

---

## Walkthrough & screenshots

A recorded screen walkthrough of the running app (≈2 min 20 s, captured live against the
backend and frontend) is at **[docs/walkthrough.webm](docs/walkthrough.webm)**. It covers
every section: inspecting each document type (PDF, image/OCR, CSV, XLSX), both validation
cases, multi-file upload with live progress, correction + re-validation, reprocessing, the
needs-review and status filters, keyword and semantic search, upload rejection, and the REST
API (Swagger `/docs`, including a live call). An animated summary is
**[docs/walkthrough/walkthrough.gif](docs/walkthrough/walkthrough.gif)**, and a step-by-step
narrative is **[docs/walkthrough.md](docs/walkthrough.md)**.

![Walkthrough](docs/walkthrough/walkthrough.gif)

Individual screenshots (in **[docs/walkthrough/](docs/walkthrough/)**):

| Screenshot | Shows |
|---|---|
| [1-dashboard.png](docs/walkthrough/1-dashboard.png) | Dashboard: document list with status/review badges, upload, filters, search |
| [2-extracted-detail.png](docs/walkthrough/2-extracted-detail.png) | Extracted invoice from an image (OCR): all 8 fields + line items + raw text |
| [3-validation-error.png](docs/walkthrough/3-validation-error.png) | Validation: duplicate-invoice + cross-document total-mismatch errors |
| [4-semantic-search.png](docs/walkthrough/4-semantic-search.png) | Semantic search re-ranking results by meaning |
| [5-rejected-filetype.png](docs/walkthrough/5-rejected-filetype.png) | Upload security: disallowed file type rejected |
| [6-status-filter.png](docs/walkthrough/6-status-filter.png) | Status filter (`failed` → no documents) |
| [7-multi-upload.png](docs/walkthrough/7-multi-upload.png) | Multi-file upload with live Pending/Processing progress |
| [8-correction-revalidation.png](docs/walkthrough/8-correction-revalidation.png) | Inline correction triggering live re-validation |
| [9-api-docs.png](docs/walkthrough/9-api-docs.png) | Backend REST API (OpenAPI/Swagger): all seven endpoints |

---

## Architecture at a glance

```
            ┌──────────────┐        REST/JSON over HTTP         ┌───────────────────────────┐
            │  React (Vite) │ ───────────────────────────────▶ │        FastAPI app        │
            │   frontend    │ ◀─────────────────────────────── │        (app/main.py)      │
            └──────────────┘        (dev proxy /documents)      └─────────────┬─────────────┘
                                                                              │ schedules
                                                                              ▼
   upload → process → extract → validate → store                   ┌──────────────────────┐
   ┌─────────────┐  ┌───────────────┐  ┌──────────────┐           │  BackgroundTasks     │
   │ processing/ │→ │ extraction/   │→ │ validation/  │ ────────▶ │  worker.py           │
   │ pdf·ocr·xls │  │ Groq LLM JSON │  │ rules engine │           └──────────┬───────────┘
   └─────────────┘  └───────────────┘  └──────────────┘                      ▼
         │ PyMuPDF / Groq vision / pandas                            ┌──────────────────────┐
         │                                                           │ SQLite (SQLAlchemy)  │
         └── text + embedding (fastembed) ──────────────────────────▶│ documents table      │
                                                                     └──────────────────────┘
```

See **[docs/architecture.md](docs/architecture.md)** for the component diagram and request
lifecycle, and **[docs/db-schema.md](docs/db-schema.md)** for the database schema.

---

## Technology choices (and why)

The task suggested React/Next.js, Node/NestJS, Python OCR, pandas, an LLM API,
PostgreSQL/MongoDB, Redis/BullMQ and a vector DB, and invited alternatives with rationale.

| Concern | Choice | Rationale |
|---|---|---|
| API | **Python + FastAPI** | The PDF/OCR/spreadsheet libraries are all Python; one language end-to-end. Typed handlers give free OpenAPI docs. |
| Background work | **FastAPI `BackgroundTasks`** | OCR/LLM calls run off the request thread with status persisted in the DB. Redis/BullMQ is the upgrade path if a bounded pool proves insufficient. |
| Digital PDF text | **PyMuPDF (`fitz`)** | Fast, local, page-wise — suits the ~1000-page scenario with bounded memory. |
| Scanned PDF / image OCR | **Groq vision LLM + local Tesseract fallback** | Vision LLM handles noisy/skewed scans best; `OCR_ENGINE` (`auto`/`local`/`llm`) falls back to local Tesseract when the API is rate-limited, keyless, or quota-exhausted, so bulk scanned batches keep processing. |
| Extraction | **Groq LLM, JSON mode + Pydantic** | Schema validation gives type guarantees without model-specific strict-schema support. |
| Spreadsheets | **pandas** (openpyxl / xlrd) | Multi-sheet Excel and CSV. |
| Database | **SQLite via SQLAlchemy** | Zero-setup, portable to PostgreSQL by changing `DATABASE_URL` only. |
| Semantic search | **fastembed** (`BAAI/bge-small-en-v1.5`, ONNX) + NumPy cosine | Local embeddings, no API key, no PyTorch; the configured Groq account exposes no embeddings model. Upgrade to pgvector at scale. |
| Frontend | **React (Vite)** | Required by the task; talks to the REST API via a dev proxy. |

---

## Setup

### Prerequisites
- Python 3.12, Node 18+ (Node 26 tested)
- A **Groq API key** (free tier works) for live OCR/extraction

### 1. Configure secrets
```bash
cp .env.example .env
# edit .env and set GROQ_API_KEY=...
```
`.env` is git-ignored. The backend loads it automatically at startup (`app/main.py`).

### 2. Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # or: conda create -n docintel python=3.12
pip install -r requirements.txt
uvicorn app.main:app --port 8000                    # API at http://localhost:8000, docs at /docs
```

### 3. Frontend
```bash
cd frontend
npm install
npm run dev                                          # UI at http://localhost:5173
```
The Vite dev server proxies `/documents` to the backend (`VITE_API_TARGET`, default
`http://localhost:8000`), so the UI uses relative paths — no CORS or build-time URL needed.

### Docker (optional)
```bash
docker compose up --build       # backend on :8000, frontend on :5173
```

---

## API

All endpoints are under `/documents` (interactive docs at `/docs`):

| Method & path | Purpose |
|---|---|
| `POST /documents` | Upload one or many files; returns created ids + rejected names. Schedules background processing. |
| `GET /documents` | List summaries, newest first; optional `status`, `requires_review` filters. |
| `GET /documents/{id}/status` | Cheap status poll. |
| `GET /documents/search?q=&mode=keyword\|semantic&status=&requires_review=&limit=` | Keyword or semantic search. |
| `GET /documents/{id}` | Full record: text, extracted invoice, validation result. |
| `PATCH /documents/{id}` | Apply field corrections, merge, re-validate. |
| `POST /documents/{id}/reprocess` | Re-run the pipeline on stored bytes. |

---

## Testing

```bash
cd backend && python -m pytest tests/ -q      # 43 tests, Groq stubbed → no key/network needed
```
Covers document processing, OCR, spreadsheet parsing, AI extraction, validation, API
endpoints, and failure scenarios (corrupt files, batch isolation, rejected types).
Captured run in **[backend/tests/TEST_RESULTS.md](backend/tests/TEST_RESULTS.md)**.

## Evaluation

```bash
python evaluation/dataset/make_dataset.py     # build labeled dataset (PDF/CSV/XLSX/PNG)
python evaluation/metrics.py                  # run real pipeline, write report (needs GROQ_API_KEY)
```
Reports **measured** extraction accuracy (field-level), document success rate, failure
rate, and processing time to **[evaluation/report.md](evaluation/report.md)**. The dataset
is clean machine-generated invoices (best case) — the report states this limitation.

---

## Project structure

```
backend/app/
  processing/   pdf.py · ocr.py · spreadsheet.py · router.py   (Task 1: dispatch by type, isolate failures)
  extraction/   schema.py · prompts.py · extractor.py          (Task 2: LLM → typed Invoice)
  validation/   missing_fields.py · totals.py · duplicates.py  (Task 3: rules, duplicate +
                cross-document pdf/excel total reconciliation, manual-review flag)
  api/          upload · status · search · results · corrections · reprocess   (Task 4)
  db/           models.py · search.py · embeddings.py          (Task 5: storage + keyword/semantic)
  worker.py     process → extract → validate pipeline
  main.py       app assembly, .env load, CORS, router mount
frontend/src/   App.jsx + components/ (UploadZone, DocumentList, DocumentDetail)  (Task 6)
evaluation/     make_dataset.py · metrics.py · report.md       (Task 7)
docs/           architecture.md · db-schema.md · ai-disclosure.md
```

---

## Security & non-functional notes

- **Upload validation**: extension allowlist *and* a per-file size cap (`MAX_UPLOAD_MB`,
  default 25 MB) enforced while streaming, so an oversized file never lands whole on disk;
  files stored under a server UUID name (no path traversal); client filename never used to
  build the path. Content is validated in effect by the processing layer, which parses each
  file and isolates failures so a malformed or mislabeled file fails alone.
- **Secrets**: `GROQ_API_KEY` only in `.env` (git-ignored); never committed.
- **Ids**: non-sequential UUIDs, so records cannot be enumerated.
- **Failure isolation**: a corrupt or unsupported file fails only itself, never the batch.
- **Scalability**: SQLite → PostgreSQL via `DATABASE_URL`; page-wise PDF streaming for large
  files; semantic search → pgvector/a vector DB when the corpus demands it.

## Known limitations

- Line-item editing in the UI is read-only (scalar field corrections only).
- The evaluation dataset is synthetic/clean; real-world scan accuracy will be lower.
- The ~1000-page PDF path is implemented page-wise. The **digital** path (PyMuPDF, no LLM)
  handles 1000 pages near-instantly with bounded memory. **Scanned** pages: the vision LLM gives
  the best accuracy but costs ~2K tokens/page (1000 pages ≈ 2.1M tokens, beyond a free-tier
  200K/day quota); setting `OCR_ENGINE=local` uses Tesseract with **no quota** (~0.4–0.5 s/page,
  bounded memory), so full 1000-page scanned batches complete locally. `auto` (default) uses the
  LLM and falls back to local on any API limit.
- No authentication layer (out of task scope).

See **[docs/ai-disclosure.md](docs/ai-disclosure.md)** for AI prompts used and disclosure of
AI-assisted development.
# doc-intelligence
# doc-intelligence
# doc-intelligence
# doc-intelligence
