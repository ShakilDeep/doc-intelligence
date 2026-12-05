"""Document search queries: keyword filtering and semantic ranking (Task 4 + Task 5).

Role
    Holds the two read strategies behind the document-search endpoint and keeps them out of
    the router so the HTTP handler stays a thin adapter and each query can be tested on its
    own. ``keyword_search`` finds documents whose text or metadata contains a term;
    ``semantic_search`` ranks documents by how close their meaning is to a query. Both accept
    the same optional ``status`` and ``requires_review`` filters and return a list of
    ``Document`` rows, so the endpoint switches between them by name alone.

Keyword search
    The term is matched case-insensitively as a substring of the original ``filename`` and
    the full extracted ``text``. Because the processing layer writes every document's content
    — digital PDF text, OCR output, and the CSV rendering of spreadsheets — into ``text``, a
    single match reaches all three families, so a supplier name, an invoice number, or any
    line-item wording finds the document whatever its source format. Matching uses ``ilike``
    with ``%`` wildcards, a substring contains rather than exact or prefix. An empty or
    whitespace-only term drops the keyword constraint and returns the most recent documents
    subject only to the filters — what a blank search box should do. The term is a bound
    parameter, never formatted into SQL, so ``%`` or a quote is a literal, not an injection.

Semantic search
    The query text is embedded once (``embeddings.embed``) and compared by cosine similarity
    against the stored per-document vectors. Only rows that carry a vector are considered —
    the embedding is computed from a document's text at processing time, so documents with no
    text, or ingested before embeddings existed, are simply absent rather than erroneous.
    Cosine is the natural metric for text embeddings because it compares direction (meaning)
    and ignores magnitude; it is computed with NumPy over the candidate matrix in one pass,
    which is ample for the single-node corpus this tool targets. Results come back ordered by
    similarity, most relevant first — the relevance ranking keyword search cannot give, since
    keyword matching is binary. An empty query, or a corpus with no embedded rows, yields an
    empty list rather than an error, mirroring the blank-search behaviour above.

Filters and ordering
    ``status`` restricts to one lifecycle state and ``requires_review`` to flagged (or
    cleared) records; both are optional and compose with either strategy, so one query powers
    "documents needing review that mention ACME" and "documents most like this description
    that are completed". Keyword results are ordered newest first by ``created_at`` because
    its matching is binary; semantic results are ordered by descending similarity. Both cap
    the result set with ``limit`` (default 50) so a broad term or query cannot return the
    whole corpus and responses stay bounded; paging adds an offset or cursor later.

Why embeddings in the row rather than a vector server
    The vectors live in a portable ``JSON`` column and are ranked in-process, so semantic
    search needs no vector-database server and no extra infrastructure for this corpus size.
    If the corpus outgrows an in-memory scan, this is the seam to swap for pgvector or a
    dedicated index without changing the endpoint, which depends only on these signatures.

Return value and boundaries
    Each function returns a list of ``Document`` ORM objects, possibly empty, never ``None``;
    shaping them into summary JSON is the router's job, so these stay pure, side-effect-free
    reads any session — request or test — can drive. They perform no writes. Producing a
    document's stored vector is the worker's job via ``embeddings.embed``; these functions
    only read and rank what is already stored, keeping transport and query cleanly apart.

Examples
    ``keyword_search(session, "acme")`` — filename or text contains "acme", newest first.
    ``keyword_search(session, "", requires_review=True)`` — the review queue, newest first.
    ``semantic_search(session, "overdue electricity bill", status="completed")`` — completed
    documents ranked by closeness to that description, most relevant first.
"""
import numpy as np
from sqlalchemy import or_

from .embeddings import embed
from .models import Document


def keyword_search(session, term="", status=None, requires_review=None, limit=50):
    query = session.query(Document)
    if term and term.strip():
        like = f"%{term.strip()}%"
        query = query.filter(or_(Document.filename.ilike(like), Document.text.ilike(like)))
    if status:
        query = query.filter(Document.status == status)
    if requires_review is not None:
        query = query.filter(Document.requires_review == requires_review)
    return query.order_by(Document.created_at.desc()).limit(limit).all()


def semantic_search(session, term="", status=None, requires_review=None, limit=50):
    vector = embed(term)
    if vector is None:
        return []
    query = session.query(Document).filter(Document.embedding.isnot(None))
    if status:
        query = query.filter(Document.status == status)
    if requires_review is not None:
        query = query.filter(Document.requires_review == requires_review)
    rows = query.all()
    if not rows:
        return []
    matrix = np.array([row.embedding for row in rows], dtype=float)
    reference = np.array(vector, dtype=float)
    scores = matrix @ reference / (np.linalg.norm(matrix, axis=1) * np.linalg.norm(reference) + 1e-12)
    order = np.argsort(-scores)[:limit]
    return [rows[index] for index in order]
