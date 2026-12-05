"""Extracted-results endpoint: fetch one document's full processed output (Task 4).

Role
    Returns everything the pipeline produced for a single document: its metadata and status,
    the full extracted text, the structured invoice, and the validation findings with the
    manual-review verdict. This is the endpoint a reviewer's detail view calls to inspect a
    record end to end, as opposed to the status endpoint used for cheap polling.

Endpoint
    ``GET /documents/{doc_id}`` returns the complete record via the model's ``as_dict``,
    which includes ``text``, ``extracted`` (the ``Invoice`` JSON), and ``validation`` (the
    issues list plus ``requires_review``) on top of the summary fields. An unknown id yields
    ``404`` so the caller can distinguish a missing document from one that merely has no
    results yet.

Results reflect processing state
    The record is returned whatever its status. A ``pending`` or ``processing`` document has
    null ``extracted``/``validation`` because the worker has not filled them; a ``failed``
    document carries its ``error`` and null results; a ``completed`` document has the full
    payload. The client reads ``status`` to interpret the result rather than this endpoint
    withholding partial records, so a UI can show "still processing" or "failed: reason"
    using the same response shape.

Why full payload lives here, not in the list
    The listing and status endpoints deliberately omit ``text`` and the JSON payloads to stay
    small and pollable; this endpoint is the one place that returns them, fetched once when a
    user opens a document. Splitting the heavy read from the frequent reads keeps both fast
    and is why the model exposes both ``summary`` and ``as_dict``.

Route ordering note
    Because this path captures ``/documents/{doc_id}``, a literal sibling path such as
    ``/documents/search`` must be registered before it so the word "search" is not mistaken
    for a document id. The application wires the search router ahead of this one for exactly
    that reason; this endpoint itself only handles a concrete id lookup.

Read-only and request-scoped session
    The handler takes a request-scoped session through ``get_session`` and only reads, so no
    commit occurs and the session is released when the request ends. It never triggers
    processing; obtaining or refreshing results is the worker's job via upload or reprocess.

Boundaries
    One concern only: look up a document by id and serialise it, or return ``404``. Shaping is
    delegated to the model so this endpoint and the list/search endpoints stay consistent, and
    it holds no query logic, no processing, and no knowledge of how the stored results were
    produced.

Status codes
    ``200`` with the record on success; ``404`` when no document has the id. No other code is
    produced here — an id is an opaque string with no format to violate, so a bad id is simply
    a lookup miss rather than a ``400``.

Example response
    ``{"id": "ab12...", "filename": "invoice.pdf", "doc_type": "pdf", "status": "completed",
    "requires_review": false, "error": null, "text": "...", "extracted": {...},
    "validation": {"issues": [...], "requires_review": false}, "created_at": "...",
    "updated_at": "..."}``. A pending document has the same keys with null results.

Why GET
    Fetching results is a safe, idempotent read, so it is a cacheable, retryable ``GET``; the id
    in the path makes each document a linkable resource the frontend deep-links a reviewer to.

Pairing with the status endpoint
    A client polls ``/documents/{id}/status`` while a document processes and calls this endpoint
    once it reports ``completed`` — or ``failed``, to show the error. Both share the id, so
    moving from "is it done?" to "show me everything" needs no new lookup.

Security
    The id is a non-sequential UUID, so records cannot be enumerated by guessing ids. The
    endpoint returns only stored, already-sanitised fields and never the raw file bytes, so no
    path traversal or file-content leak is possible through it.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_session
from ..db.models import Document

router = APIRouter(prefix="/documents", tags=["results"])


@router.get("/{doc_id}")
def get_result(doc_id: str, db: Session = Depends(get_session)):
    document = db.get(Document, doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    return document.as_dict()
