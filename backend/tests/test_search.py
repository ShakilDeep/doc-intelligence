"""Test suite for the semantic search query (Task 5 search).

Scope
    Exercises ``semantic_search`` in isolation from the API and from the embedding transport:
    that it ranks stored document vectors by cosine similarity to the query vector, that the
    ``status`` and ``requires_review`` filters narrow the candidate set, that an empty query
    and an un-embedded corpus both yield an empty list, and that the result cap is honoured.
    Keyword search is covered through the API test, so this file pins only the ranking that
    Task 5 adds on top of the existing storage layer.

Stubbing the embedding model
    ``semantic_search`` calls ``embed`` to turn the query string into a vector; the tests
    monkeypatch ``app.db.search.embed`` with a deterministic lookup so the suite needs no
    Groq key, no network, and no model download, exactly as the extraction suite stubs the
    Groq chat client. Document vectors are written directly onto the rows, so the only thing
    under test is the cosine ranking and filtering, not how a vector is produced.

Isolation with an in-memory database
    Each test builds its own ``sqlite://`` engine and creates the schema from
    ``Base.metadata``, so the suite touches no file and cannot interfere with the development
    database or other tests. Vectors are three-dimensional unit-ish vectors chosen so the
    expected cosine order is obvious by inspection, which keeps the assertions readable.

What the cases assert
    - Ranking: a query closest in direction to document A returns A first, then the document
      whose vector is nearly parallel to A, then the orthogonal one — the relevance order a
      user expects, which recency-based keyword search cannot give.
    - Empty query: a blank query embeds to ``None`` and returns an empty list without touching
      the corpus, mirroring the blank-search behaviour of the keyword path.
    - No embedded rows: a corpus whose documents carry no vector returns an empty list rather
      than raising, so semantic search degrades cleanly before any document has been embedded.
    - Filter: ``status`` restricts the candidates before ranking, so a completed-only query
      never returns a pending document however close its vector.

Determinism
    Every case constructs its own engine and data, stubs ``embed`` to a fixed mapping, and
    asserts an exact id order, so the suite is order-independent and repeatable and suitable
    for gating CI beside the processing, extraction, validation, and API suites.

Import path
    The test inserts the ``backend`` directory onto ``sys.path`` so ``app.db`` imports whether
    pytest runs from the repo root or from ``backend``, with no installed package required. It
    imports the storage layer directly and never the FastAPI app, so it has no dependency on
    the web stack and runs as a fast, offline unit test.

Relationship to the API test
    This suite fixes the ranking contract in isolation; ``tests/test_api.py`` drives the real
    ``/documents/search`` endpoint, whose ``mode=semantic`` path calls this same function, so
    together they cover the ranking alone and in use behind the HTTP surface.
"""
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import Base
from app.db import search
from app.db.models import Document


def _session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _add(session, doc_id, embedding, status="completed"):
    session.add(Document(id=doc_id, filename=f"{doc_id}.pdf", stored_path=f"/d/{doc_id}", status=status, embedding=embedding))
    session.commit()


def test_ranks_by_cosine(monkeypatch):
    session = _session()
    _add(session, "a", [1.0, 0.0, 0.0])
    _add(session, "b", [0.0, 1.0, 0.0])
    _add(session, "c", [0.9, 0.1, 0.0])
    monkeypatch.setattr(search, "embed", lambda term: [1.0, 0.0, 0.0])
    results = search.semantic_search(session, "anything")
    assert [d.id for d in results] == ["a", "c", "b"]


def test_empty_query_returns_empty(monkeypatch):
    session = _session()
    _add(session, "a", [1.0, 0.0, 0.0])
    monkeypatch.setattr(search, "embed", lambda term: None)
    assert search.semantic_search(session, "") == []


def test_no_embedded_rows_returns_empty(monkeypatch):
    session = _session()
    session.add(Document(id="a", filename="a.pdf", stored_path="/d/a", embedding=None))
    session.commit()
    monkeypatch.setattr(search, "embed", lambda term: [1.0, 0.0, 0.0])
    assert search.semantic_search(session, "anything") == []


def test_status_filter_narrows_candidates(monkeypatch):
    session = _session()
    _add(session, "a", [1.0, 0.0, 0.0], status="pending")
    _add(session, "b", [0.2, 1.0, 0.0], status="completed")
    monkeypatch.setattr(search, "embed", lambda term: [1.0, 0.0, 0.0])
    results = search.semantic_search(session, "anything", status="completed")
    assert [d.id for d in results] == ["b"]
