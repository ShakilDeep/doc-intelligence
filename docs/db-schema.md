# Database schema (Task 5)

The system stores everything about one uploaded file in a single `documents` table, managed
with SQLAlchemy and defined in `backend/app/db/models.py`. The portable DDL is in
`backend/app/db/schema.sql`; the live schema is created at startup by `init_db()`
(`Base.metadata.create_all`). The default backend is SQLite (`DATABASE_URL`, e.g.
`sqlite:///./docintel.db`) and the design is portable to PostgreSQL unchanged — every column
type (`VARCHAR`, `TEXT`, `BOOLEAN`, `DATETIME`, `JSON`) maps cleanly to both, and `JSON` is
stored as text in SQLite and natively in PostgreSQL.

## Why one table

The task asks for five stores: document metadata, extracted text, structured results,
validation errors, and processing history. For a single-node batch tool these are all
one-to-one with a document and are always read and written together, so a single row per
document is the simplest complete design: no joins on the hot read paths, and the whole
record round-trips to the API as one object. The structured result and validation findings
are variable-shape, so they live in `JSON` columns rather than a wide, brittle
column-per-field schema. If a store later needs its own lifecycle (e.g. an append-only audit
log), it splits into a child table keyed by `id` without disturbing the rest.

## `documents`

| Column | Type | Null | Purpose | Task-5 store |
|---|---|---|---|---|
| `id` | `VARCHAR(32)` PK | no | Random hex UUID; unguessable in URLs, known before insert so the upload names the stored file after it. | metadata |
| `filename` | `VARCHAR(255)` | no | Original upload name; shown in listings and matched by keyword search. | metadata |
| `stored_path` | `VARCHAR(1024)` | no | Path to the saved bytes (under `UPLOAD_DIR`, default `./uploads`); read by the worker and by reprocessing. | metadata |
| `doc_type` | `VARCHAR(32)` | yes | `pdf` / `image` / `spreadsheet` / `unknown`, set once processed. | metadata |
| `status` | `VARCHAR(16)` | no | Lifecycle `pending → processing → completed`/`failed`. **Indexed.** | processing history |
| `text` | `TEXT` | yes | Full extracted text (PDF text, OCR output, CSV rendering); keyword search reads this. | extracted text |
| `extracted` | `JSON` | yes | The `Invoice` (nine fields + line items) as JSON. | structured results |
| `validation` | `JSON` | yes | The `ValidationResult` (issues + verdict) as JSON. | validation errors |
| `requires_review` | `BOOLEAN` | no | Manual-review flag mirrored from validation. **Indexed.** | validation errors |
| `dedupe_key` | `VARCHAR(320)` | yes | Normalised `supplier|number` key; the worker reads other rows' keys (and their totals) for duplicate detection and cross-document total reconciliation. **Indexed.** | validation errors |
| `embedding` | `JSON` (`none_as_null`) | yes | Extracted text as a dense vector for semantic search; `none_as_null` so an absent vector is SQL `NULL` and the semantic query excludes it with `IS NOT NULL`. | structured results / search |
| `error` | `TEXT` | yes | Failure cause when `status = failed`, else null. | processing history |
| `created_at` | `DATETIME` | no | Ingest time (UTC). | processing history |
| `updated_at` | `DATETIME` | no | Advances on every change (`onupdate`), giving a lightweight processing history. | processing history |

## Indexes

`status`, `requires_review`, and `dedupe_key` are indexed because they drive the hot read
paths: the status list and reprocess queue filter on `status`, the review queue filters on
`requires_review`, and the worker's duplicate lookup reads `dedupe_key` across rows. The
primary key is indexed implicitly. `text` is not indexed — keyword search uses a substring
`ILIKE`, which an index would not help; at larger scale it would move to SQLite FTS5 or a
Postgres full-text index. `embedding` is not indexed — semantic search scans the (small)
set of embedded rows and ranks them by cosine similarity in process; at scale it moves to
pgvector or a dedicated vector index.

## Search

- **Keyword filtering** (`keyword_search`): case-insensitive substring match on `filename`
  and `text`, optionally narrowed by `status` and `requires_review`, newest first.
- **Semantic search** (`semantic_search`): the query is embedded once (local fastembed model
  `BAAI/bge-small-en-v1.5`, 384-dim) and ranked by cosine similarity against the stored
  `embedding` vectors, most relevant first. Both are exposed through
  `GET /documents/search?mode=…`.

## Evolution

`create_all` creates missing tables but does not alter existing ones, which suits a
greenfield single-node tool. Evolving a live schema (adding columns, splitting a child
table) would introduce a migration tool such as Alembic against this same `Base.metadata`;
the seam is the model, with no change to callers.
