# Architecture

## System overview

The system is a three-layer pipeline behind a REST API: a React SPA, a FastAPI
application that owns intake and queries, and a background worker that runs the slow
processing/extraction/validation stages and persists results to the database.

```mermaid
flowchart TB
  subgraph Client
    UI["React (Vite) SPA<br/>UploadZone · DocumentList · DocumentDetail"]
  end

  subgraph API["FastAPI app (app/main.py)"]
    R1["POST /documents (upload)"]
    R2["GET /documents · /status (listing)"]
    R3["GET /documents/search (keyword · semantic)"]
    R4["GET /documents/{id} (results)"]
    R5["PATCH /documents/{id} (corrections)"]
    R6["POST /documents/{id}/reprocess"]
  end

  subgraph Worker["Background worker (app/worker.py)"]
    P["processing/<br/>pdf · ocr · spreadsheet"]
    E["extraction/<br/>Groq LLM → Invoice"]
    V["validation/<br/>missing · totals · duplicates"]
  end

  DB[("SQLite via SQLAlchemy<br/>documents table")]
  GROQ{{"Groq API<br/>vision OCR + text extraction"}}
  EMB["fastembed<br/>local embeddings"]

  UI -->|multipart upload| R1
  UI -->|poll| R2
  UI -->|search| R3
  UI -->|open| R4
  UI -->|edit| R5
  UI -->|retry| R6

  R1 -->|save bytes + row, schedule| Worker
  R6 -->|reset + reschedule| Worker
  P --> E --> V
  P -. OCR .-> GROQ
  E -. JSON mode .-> GROQ
  P --> EMB
  V --> DB
  EMB --> DB
  R2 --> DB
  R3 --> DB
  R3 -. embed query .-> EMB
  R4 --> DB
  R5 --> V
  R5 --> DB
```

## Request lifecycle: upload → searchable result

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as FastAPI
  participant W as Worker (BackgroundTasks)
  participant G as Groq
  participant D as SQLite

  U->>A: POST /documents (files)
  A->>A: validate extension + size cap, save as {uuid}{ext}
  A->>D: insert row (status=pending)
  A-->>U: 201 {documents:[ids], rejected:[...]}
  A->>W: schedule process_document(id)
  W->>D: status=processing
  W->>W: process_file() → text (PyMuPDF / pandas)
  opt scan or image
    W->>G: vision OCR → text
  end
  W->>G: extract_invoice(text) → JSON
  W->>W: validate(invoice, seen) → issues + requires_review
  W->>D: store text, extracted, validation, embedding, dedupe_key, status=completed
  loop while pending/processing
    U->>A: GET /documents/search (auto-poll 2.5s)
    A->>D: query
    A-->>U: summaries with live status
  end
  U->>A: GET /documents/{id}
  A-->>U: full record (fields, line items, validation)
```

## Component responsibilities

| Layer | Module | Responsibility |
|---|---|---|
| **Processing** (Task 1) | `processing/router.py` | Registry + Strategy dispatch by extension; per-file try/except so one bad file never fails the batch. |
| | `processing/pdf.py` | PyMuPDF text, page-wise; per-page OCR fallback for scanned pages. |
| | `processing/ocr.py` | Groq vision transcription (grayscale/autocontrast/resize preprocessing) with a local Tesseract fallback via `OCR_ENGINE` (auto/local/llm) when the API is rate-limited or quota-exhausted. |
| | `processing/spreadsheet.py` | pandas CSV + multi-sheet Excel → text. |
| **Extraction** (Task 2) | `extraction/schema.py` | Pydantic `Invoice`/`LineItem`; all fields optional (never invent), numeric coercion of money text. |
| | `extraction/prompts.py` | The system contract + user builder (kept separate for disclosure). |
| | `extraction/extractor.py` | Groq JSON-mode call validated into `Invoice`; empty text short-circuits. |
| **Validation** (Task 3) | `validation/*.py` | Missing fields, negative/mismatched amounts, line-item↔total consistency (0.01 tol), duplicate detection + cross-document (pdf/excel) total reconciliation; sets `requires_review`. |
| **API** (Task 4) | `api/*.py` | One router per concern; ordered so `/search` precedes `/{id}`. |
| **Storage & search** (Task 5) | `db/models.py`, `db/search.py`, `db/embeddings.py` | `documents` table; keyword substring + semantic cosine ranking. |
| **Frontend** (Task 6) | `frontend/src/` | Upload, progress, inspect, validate, correct, search. |

## Key design decisions

- **Background processing with DB-persisted status** keeps uploads fast and makes progress
  pollable; the same `process_document` path serves both upload and reprocess, so there is
  no divergent retry code.
- **Failure isolation** lives in the processing router, so robustness is structural.
- **Schema-as-contract**: the Pydantic `Invoice` is the single shape shared by extractor,
  validator, DB, and API — a field added once appears everywhere.
- **Portability**: `DATABASE_URL` switches SQLite→PostgreSQL; embeddings are local so the
  system runs with only a Groq key.

See [db-schema.md](db-schema.md) for column-level detail.
