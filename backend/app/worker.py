"""Background document-processing worker (Task 4 background processing).

Role
    Runs the time-consuming part of the pipeline off the request path. OCR and the AI
    extraction call are slow and network-bound, so the upload endpoint only persists the
    file and schedules ``process_document`` as a FastAPI background task; this module then
    drives one document through processing, extraction, and validation and records every
    outcome in the database. It is the bridge between the three pure processing/AI/
    validation layers and the durable ``Document`` state the API serves.

Own session, own thread
    Background tasks run on a worker thread after the response is sent, outside any request
    scope, so ``process_document`` opens its own ``SessionLocal`` and closes it in a
    ``finally`` rather than using the request-scoped dependency. This is why SQLite is
    configured with ``check_same_thread=False``: the worker legitimately uses a different
    thread than the request that scheduled it, each with its own session.

Status transitions
    The document is set to ``processing`` and committed immediately, so a concurrent status
    poll sees that work has begun. On success it becomes ``completed``; on any failure it
    becomes ``failed`` with the error recorded. The commit of ``processing`` before the
    slow work means a crash mid-processing leaves a visible, reprocessable state rather than
    a document stuck at ``pending``.

Pipeline and per-stage outcomes
    ``process_file`` runs first. If it returns a ``failed`` result — a corrupt or unreadable
    file — the document is marked failed with that reason and no extraction is attempted,
    because there is no text to extract from. Otherwise the extracted ``text`` is stored and
    embedded into the ``embedding`` vector for semantic search — best-effort, so an embedding
    failure leaves a null vector without failing the document — then
    ``extract_invoice`` turns the text into a structured ``Invoice``, and ``validate`` checks that
    invoice, with the duplicate rule fed the keys of all other documents (see below). The
    invoice and the validation result are stored as JSON and ``requires_review`` is mirrored
    to its indexed column.

Duplicate detection across the corpus
    Before validating, the worker maps the ``dedupe_key`` of every other document to its
    stored ``total`` and passes that as the ``seen`` history, so a newly processed invoice is
    flagged when it repeats one already in the system (pdf-pdf / pdf-excel cross verification),
    and distinctly when the repeat carries a different total. The current document's own key is computed and
    stored after validation, so the first occurrence passes and later copies are caught, and
    re-running a document never makes it look like its own duplicate.

Failure isolation
    The whole body is wrapped so any unexpected error — a transport failure in extraction, a
    malformed model reply, a database hiccup — is caught and recorded as a ``failed`` status
    with the exception type and message, never raised out of the background task where it
    would be lost. This mirrors the per-file isolation of the processing router: one bad
    document fails alone and the rest of a batch is unaffected, and a failed document stays
    reprocessable once the cause is addressed.

Boundaries
    The worker orchestrates and persists; it contains no extraction prompt, no OCR, and no
    validation rule of its own, delegating each to its layer and only recording results. It
    knows nothing of HTTP. Keeping it this thin means the same function backs both the
    initial upload and the reprocess endpoint with no special-casing.

Idempotency
    ``process_document`` recomputes every result field from the stored bytes on each run and
    overwrites them, and the duplicate check excludes the document's own key, so re-running a
    document converges on the same result for unchanged input and never flags it as its own
    duplicate. That is what makes the reprocess endpoint safe to call repeatedly.

Concurrency model
    Background tasks run on a worker thread, and each invocation uses its own short-lived session,
    so two documents process independently without sharing session state. SQLite serialises the
    actual writes; for higher parallelism the same code runs unchanged against PostgreSQL, where
    the per-job session model already fits a connection pool. Committing ``processing`` before
    the slow work and advancing ``updated_at`` on every change give the status endpoints a
    near-real-time view — enough processing history for this tool without a separate events table.
"""
from dataclasses import asdict

from .db import SessionLocal
from .db.embeddings import embed
from .db.models import Document
from .extraction import extract_invoice
from .processing import process_file
from .validation import invoice_key, validate


def process_document(doc_id):
    session = SessionLocal()
    try:
        document = session.get(Document, doc_id)
        if document is None:
            return
        document.status = "processing"
        session.commit()
        processed = process_file(document.stored_path)
        document.doc_type = processed.doc_type
        if processed.status == "failed":
            document.status, document.error = "failed", processed.error
            session.commit()
            return
        document.text = processed.text
        try:
            document.embedding = embed(processed.text)
        except Exception:
            document.embedding = None
        invoice = extract_invoice(processed.text)
        seen = {k: (e or {}).get("total") for k, e in session.query(Document.dedupe_key, Document.extracted).filter(Document.id != doc_id, Document.dedupe_key.isnot(None)).all()}
        result = validate(invoice, seen)
        document.extracted = invoice.model_dump()
        document.validation = {"issues": [asdict(i) for i in result.issues], "requires_review": result.requires_review}
        document.requires_review = result.requires_review
        document.dedupe_key = invoice_key(invoice)
        document.status, document.error = "completed", None
        session.commit()
    except Exception as exc:
        document = session.get(Document, doc_id)
        if document is not None:
            document.status, document.error = "failed", f"{type(exc).__name__}: {exc}"
            session.commit()
    finally:
        session.close()
