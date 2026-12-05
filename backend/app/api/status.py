"""Processing-status endpoints: list documents and poll one document's status (Task 4).

Role
    Lets a client see how ingestion is progressing without pulling the heavy results. Because
    upload returns immediately and the real work runs in the background, the client needs a
    cheap way to answer "is it done yet?" for one document and "what is in the system and in
    what state?" across all of them. These two read-only endpoints provide exactly that.

Endpoints
    ``GET /documents`` lists documents as lightweight summaries, newest first, with optional
    ``status`` and ``requires_review`` query filters. ``GET /documents/{doc_id}/status``
    returns just the lifecycle fields for one document — its ``status``, the
    ``requires_review`` flag, and any ``error`` — which is the minimal, fast payload a poller
    should hit on an interval rather than fetching the full result each time.

Why a dedicated status endpoint
    The results endpoint returns the full text, extracted invoice, and validation payload,
    which is wasteful to fetch repeatedly while merely waiting for completion. A separate
    status route keeps polling cheap and lets a progress UI update frequently without moving
    large JSON, and it returns a clear ``404`` when the id is unknown so a client can tell
    "not finished" from "never existed".

List filtering
    The ``status`` filter narrows to one lifecycle state — ``pending``, ``processing``,
    ``completed``, or ``failed`` — so a dashboard can show queues separately, and
    ``requires_review`` narrows to the records validation flagged for a human, powering the
    review inbox. Both are optional and compose, both hit indexed columns, and results are
    ordered newest-first so the most recent activity is at the top. The summary projection
    omits the large text and JSON payloads to keep list responses small.

Read-only and request-scoped session
    Both handlers take a request-scoped session through the ``get_session`` dependency and
    only read; they never change state, so no commit is involved and the session is released
    automatically when the request ends. Status changes are the background worker's job, not
    this endpoint's — these routes observe the state machine, they do not drive it.

Shape of the responses
    The list returns ``{"documents": [summary, ...]}`` using the model's ``summary`` so every
    listing entry has the same fields, and the single-status route returns a compact object
    with id, status, requires_review, and error. Reusing the model's own serialisation keeps
    these endpoints in lockstep with the results and search endpoints.

Boundaries
    No writes, no processing, no file access. These endpoints translate query parameters into
    a filtered read and shape the rows for JSON; everything about how a document reaches a
    given status lives in the worker, and the full result lives behind the results endpoint.

Query parameters (list)
    ``status`` (pending|processing|completed|failed) and ``requires_review`` (boolean) are
    optional and combine with AND. Omitting both returns every document, newest first; both hit
    indexed columns so narrowing stays cheap on a large corpus.

Example responses
    List: ``{"documents": [{"id": ..., "status": "completed", "requires_review": false, ...}]}``.
    Single: ``{"id": ..., "status": "processing", "requires_review": false, "error": null}``. The
    single form is intentionally tiny so a poller can call it on a tight interval.

Polling guidance
    Clients poll the single-status route, not results, while waiting: it moves only the lifecycle
    fields. Once ``completed`` they fetch results once; if ``failed`` the ``error`` is present.

Pagination note
    The list returns all matching rows ordered by recency. For a corpus large enough to need it,
    this is the seam to add ``limit``/``offset`` or cursor paging without changing the response
    shape, since callers already read a ``documents`` array.

Security
    Ids are opaque UUIDs, so listing and status expose no enumerable sequence, and both routes
    return only summary metadata — never file bytes or stored paths — so nothing sensitive about
    the underlying storage is revealed.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_session
from ..db.models import Document

router = APIRouter(prefix="/documents", tags=["status"])


@router.get("")
def list_documents(status: str | None = None, requires_review: bool | None = None, db: Session = Depends(get_session)):
    query = db.query(Document)
    if status:
        query = query.filter(Document.status == status)
    if requires_review is not None:
        query = query.filter(Document.requires_review == requires_review)
    documents = query.order_by(Document.created_at.desc()).all()
    return {"documents": [d.summary() for d in documents]}


@router.get("/{doc_id}/status")
def get_status(doc_id: str, db: Session = Depends(get_session)):
    document = db.get(Document, doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    return {"id": document.id, "status": document.status, "requires_review": document.requires_review, "error": document.error}
