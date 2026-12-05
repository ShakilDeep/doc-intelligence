"""Database engine, session factory, and schema bootstrap (Task 4 foundation).

Role
    Owns the SQLAlchemy plumbing the whole backend shares: the declarative ``Base`` every
    model inherits, the ``engine`` bound to the configured database, the ``SessionLocal``
    factory that hands out sessions, a ``get_session`` dependency for request-scoped use in
    FastAPI, and ``init_db`` to create the schema. Centralising these here means models,
    the background worker, and the API routers all talk to one configured engine and never
    construct their own, which keeps connection handling consistent and testable.

Why SQLite via SQLAlchemy
    A single-node batch tool needs no database server, so the default is a local SQLite
    file; using SQLAlchemy rather than raw sqlite3 keeps the models declarative and the
    schema portable to PostgreSQL by changing only ``DATABASE_URL``. The URL is read from
    the environment so tests point at a throwaway file and production can point elsewhere
    without a code change.

check_same_thread
    FastAPI ``BackgroundTasks`` run the heavy OCR/AI work in a worker thread separate from
    the request thread, and SQLite otherwise forbids using a connection across threads.
    ``connect_args={"check_same_thread": False}`` is therefore set for SQLite URLs so the
    worker can open its own session on its own thread; it is applied only for SQLite and
    omitted for other backends that do not need it. Each unit of work still uses its own
    session, so disabling the check is safe rather than a shared-connection shortcut.

Session lifecycle
    ``SessionLocal`` is a configured ``sessionmaker`` with ``expire_on_commit=False`` so an
    object's attributes remain readable after ``commit`` — important because the API
    serialises a model to JSON immediately after committing it. ``get_session`` is the
    FastAPI dependency: it yields a session and guarantees ``close`` in a ``finally`` so
    every request releases its connection even when the handler raises. The background
    worker does not use this dependency; it opens and closes its own ``SessionLocal``
    because it runs outside the request lifecycle.

Schema creation (``init_db``)
    ``init_db`` imports the models module so every table is registered on ``Base.metadata``
    and then calls ``create_all``, which creates missing tables and leaves existing ones
    untouched. It is invoked once from the application's startup lifespan and is safe to
    call repeatedly, including from tests that need the schema before the app starts. The
    deferred import of ``models`` inside the function avoids a circular import: models
    import ``Base`` from this module, so this module must finish defining ``Base`` before
    models are imported.

Boundaries
    This module configures access to the database and nothing more: no table definitions
    (those live in ``models``), no queries (those live in the routers and ``search``), and
    no business logic. Keeping configuration separate from schema and from queries lets the
    storage backend be reconfigured, and the whole layer exercised against a temporary
    database, without touching any code that reads or writes rows.

Transactions
    A unit of work is one session: request-scoped for an API call, or the worker's own for a
    background job. Each commits when its writes complete and closes after, so a handler that
    raises before committing leaves no partial row; readers never commit, since nothing changes.

Configuration
    ``DATABASE_URL`` selects backend and location; nothing else changes to move from the default
    SQLite file to PostgreSQL, since models use portable types and SQLite-only connect args are
    applied conditionally. Tests point it at a temporary file before import.

Schema evolution
    ``create_all`` creates missing tables but does not alter existing ones, which suits a
    greenfield single-node tool. Evolving a live schema would add a migration tool (such as
    Alembic) against this same ``Base.metadata``; the seam is here, with no model change.

Testing
    Because the engine and session factory are module-level and configured from the environment,
    a test points ``DATABASE_URL`` at a throwaway file (or ``sqlite://`` in memory) and calls
    ``init_db`` to get a clean schema, exercising the real models and queries with no stubs and
    no running server.
"""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


_URL = os.getenv("DATABASE_URL", "sqlite:///./docintel.db")
_CONNECT_ARGS = {"check_same_thread": False} if _URL.startswith("sqlite") else {}
engine = create_engine(_URL, connect_args=_CONNECT_ARGS)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db():
    from . import models

    Base.metadata.create_all(engine)


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
