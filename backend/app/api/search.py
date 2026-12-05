"""Document-search endpoint: keyword and semantic search over documents (Task 4 + Task 5).

Role
    Exposes the search box behind the frontend: given a query and optional filters, return the
    matching documents as lightweight summaries. The HTTP handler is deliberately thin — it
    parses query parameters, picks a retrieval strategy by name, calls the storage layer, and
    shapes the rows — so retrieval logic stays in one testable place and can be upgraded
    without touching the route.

Endpoint
    ``GET /documents/search`` with query parameters ``q`` (the query, optional), ``mode``
    (``keyword`` default or ``semantic``), ``status`` (lifecycle filter, optional),
    ``requires_review`` (boolean filter, optional), and ``limit`` (result cap, default 50). It
    returns ``{"documents": [summary, ...]}`` using the model's ``summary`` projection, the
    same shape the listing endpoint returns, so the frontend renders search hits and plain
    listings with one component.

Retrieval modes
    ``mode=keyword`` matches the query as a case-insensitive substring of the filename and the
    extracted text, newest first; ``mode=semantic`` embeds the query and ranks documents by
    cosine similarity to their stored vectors, most relevant first. A ``_STRATEGIES`` map
    selects the storage function by name and falls back to keyword for an unknown mode, so the
    route carries no retrieval logic of its own and both strategies share the same filters,
    signature, and response shape.

What a search matches
    The keyword is matched case-insensitively as a substring of the filename and the full
    extracted text. Since the processing layer writes digital-PDF text, OCR output, and the
    CSV rendering of spreadsheets all into that text, one query reaches content from every
    document type — a supplier name, an invoice number, or line-item wording all resolve to
    the documents that contain them, whatever their original format.

Filters compose with the keyword
    ``status`` and ``requires_review`` narrow the keyword results, so the endpoint answers
    both "documents mentioning ACME" and "documents needing review that mention ACME" from the
    same route. An empty ``q`` drops the keyword constraint and returns the most recent
    documents subject to the filters, which is the natural behaviour of a blank search box
    backed by a status or review filter.

Route ordering
    The literal path ``/documents/search`` must be registered before the capturing
    ``/documents/{doc_id}`` of the results endpoint, or "search" would be read as a document
    id. The application includes this router ahead of the results router for that reason; the
    handler here only needs to run the query.

Read-only and boundaries
    The handler takes a request-scoped session through ``get_session`` and only reads; no
    commit occurs and the session is released when the request ends. It holds no query SQL of
    its own (that lives in ``keyword_search`` and ``semantic_search``) and no processing; it
    maps request to strategy to JSON and nothing more.

Example
    ``GET /documents/search?q=acme&status=completed`` -> ``{"documents": [{"id": ...,
    "filename": "acme_invoice.pdf", "status": "completed", ...}]}``. ``?q=overdue+utility+
    bill&mode=semantic`` returns documents ranked by closeness to that phrase. A query that
    matches nothing returns ``{"documents": []}`` rather than an error.

Ranking and pagination
    Keyword results are ordered by recency because its matching is binary; semantic results by
    descending similarity, so the most relevant lead. ``limit`` bounds either so a broad query
    cannot return the whole corpus; paging later adds an offset or cursor in the storage layer.

Security
    The term is bound by SQLAlchemy, never formatted into SQL, so the search box is no injection
    vector. Only summary metadata is returned and ids are opaque, revealing nothing sensitive.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_session
from ..db.search import keyword_search, semantic_search

router = APIRouter(prefix="/documents", tags=["search"])

_STRATEGIES = {"keyword": keyword_search, "semantic": semantic_search}


@router.get("/search")
def search_documents(q: str = "", mode: str = "keyword", status: str | None = None, requires_review: bool | None = None, limit: int = 50, db: Session = Depends(get_session)):
    strategy = _STRATEGIES.get(mode, keyword_search)
    documents = strategy(db, term=q, status=status, requires_review=requires_review, limit=limit)
    return {"documents": [d.summary() for d in documents]}
