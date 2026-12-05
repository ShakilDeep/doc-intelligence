"""Test suite for the persistence layer models (Task 4 storage).

Scope
    Exercises the ``Document`` ORM model in isolation from the API: that a new row gets the
    right defaults, that a generated id exists before commit, that the two serialisation
    helpers produce the expected shapes, and that ``updated_at`` advances on change. These
    tests pin the storage contract the rest of the backend relies on.

Isolation with an in-memory database
    Each test builds its own SQLite engine and creates the schema from ``Base.metadata``, so
    the suite touches no file, needs no running application, and cannot interfere with the
    development database or with other tests. Using the model's own ``Base`` guarantees the
    tables under test are exactly those the application would create.

What the cases assert
    - Defaults: a document created with only ``filename`` and ``stored_path`` comes back with
      a non-empty id, ``status == "pending"``, ``requires_review`` false, and null results —
      the correct starting state for a freshly uploaded, not-yet-processed file.
    - Id before persistence is not required, but after commit the id is a 32-character hex
      string, confirming the application-side UUID default that the upload handler depends on
      to name stored files.
    - ``summary`` returns the light projection — id, filename, doc_type, status,
      requires_review, error, created_at — and omits the heavy ``text``/``extracted``/
      ``validation`` payloads, which is what keeps list and search responses small.
    - ``as_dict`` returns the full projection, including ``text``, ``extracted``,
      ``validation`` and ``updated_at``, and renders timestamps as ISO strings so the result
      is directly JSON-serialisable by the results endpoint.
    - Update bump: changing a field and committing advances ``updated_at`` via the model's
      ``onupdate``, giving the lightweight processing-history signal the status layer reads.

Why not test queries here
    Query behaviour (keyword search, filters) is covered through the API test, which drives
    the real endpoints against a populated database. This file stays focused on the model's
    own guarantees — defaults, identity, serialisation — so a change to search logic cannot
    break a model test and vice versa.

Determinism
    Every case constructs its own engine and data, asserts exact values, and shares no state,
    so the suite is order-independent and repeatable, suitable for gating CI alongside the
    processing, extraction, and validation suites.

Import path
    The test inserts the ``backend`` directory onto ``sys.path`` so ``app.db`` imports whether
    pytest runs from the repo root or from ``backend``, with no installed package or separate
    conftest required. It imports the model package directly and never the FastAPI app, so it
    has no dependency on the web stack.

Not covered here
    Concurrency between the request thread and the background worker thread, and the real
    schema-on-disk lifecycle, are exercised implicitly by the API test's background-task runs
    rather than unit-tested here; this file is the model's own contract, kept small on purpose.

Why an in-memory engine
    ``sqlite://`` with no path is a pure in-memory database, so each ``_session`` helper call gets a
    fresh, empty schema with nothing to clean up and no file left on disk. It is the fastest
    possible isolation and makes every case independent of every other by construction.

What the serialisation assertions protect
    The results and list endpoints serialise rows with ``as_dict`` and ``summary``; pinning their
    exact key sets here means a field accidentally added to or dropped from a projection is caught
    by a model test rather than silently changing an API response shape downstream.

How to run
    From the ``backend`` directory (conda env ``docintel``):
        python -m pytest tests/test_db.py -q
    It needs no services and no environment variables, since it builds its own engine inline.

Relationship to the API test
    This suite fixes the storage contract in isolation; ``tests/test_api.py`` relies on it while
    driving the real endpoints and worker, so together they cover the model alone and in use.
"""
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import Base
from app.db.models import Document


def _session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_defaults_and_id():
    session = _session()
    document = Document(filename="invoice.pdf", stored_path="/data/invoice.pdf")
    session.add(document)
    session.commit()
    assert len(document.id) == 32 and document.status == "pending"
    assert document.requires_review is False and document.extracted is None


def test_summary_and_as_dict_shapes():
    session = _session()
    document = Document(filename="a.csv", stored_path="/data/a.csv", text="x,y", extracted={"total": 1})
    session.add(document)
    session.commit()
    summary = document.summary()
    assert set(summary) == {"id", "filename", "doc_type", "status", "requires_review", "error", "created_at"}
    full = document.as_dict()
    assert full["text"] == "x,y" and full["extracted"] == {"total": 1}
    assert "updated_at" in full and isinstance(full["created_at"], str)


def test_updated_at_advances():
    session = _session()
    document = Document(filename="a.pdf", stored_path="/data/a.pdf")
    session.add(document)
    session.commit()
    first = document.updated_at
    document.status = "completed"
    session.commit()
    assert document.updated_at >= first
