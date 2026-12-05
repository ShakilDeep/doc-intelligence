"""FastAPI application entry point for the document-intelligence backend (Task 4).

Role
    Assembles the backend into a runnable ASGI application: it creates the ``FastAPI``
    instance, ensures the database schema exists at startup, enables browser access for the
    frontend, and mounts the six document routers in the order the API package defines. It is
    the single object a server (uvicorn) imports and serves, and it contains no business or
    routing logic of its own.

Startup via lifespan
    The schema is created in a lifespan context manager rather than an ad-hoc call, which is
    the current FastAPI pattern: ``init_db`` runs once as the application starts and before it
    accepts requests, so the first upload never races table creation. ``create_all`` is
    idempotent, so starting repeatedly — in production or across test runs — is safe. Using
    lifespan keeps startup wiring in one place and leaves room for future shutdown cleanup in
    the same construct.

Router registration
    The routers are mounted by iterating the ordered ``routers`` tuple exported by the api
    package, so this file needs no knowledge of individual endpoints or of the ordering rules
    that keep ``/documents/search`` ahead of the capturing ``/documents/{id}``. Adding or
    reordering an endpoint is a change in that package, not here, which keeps the entry point
    stable and the routing order defined in exactly one place.

CORS
    The frontend is a separate single-page app served from a different origin, so a permissive
    CORS middleware is enabled to allow its browser requests to reach this API during
    development. A production deployment would narrow the allowed origins to the known frontend
    host; the middleware is configured here, at the edge, so that tightening is a one-line
    change and no endpoint needs to know about cross-origin concerns.

What this file deliberately omits
    No routes are declared here, no models, no session handling, and no processing. Endpoints
    live in the api package, the schema and session live in the db package, and the slow work
    lives in the worker. Keeping ``main`` to assembly means the application's shape — its
    startup, its middleware, its mounted routers — is readable at a glance without wading
    through handler code.

Running
    Served with ``uvicorn app.main:app`` from the backend directory. Interactive API docs are
    available at ``/docs`` because FastAPI generates an OpenAPI schema from the typed handlers,
    which doubles as living documentation of every endpoint described in the api package.

Boundaries
    This module is composition only. It depends on the db package for schema bootstrap and on
    the api package for the routers; nothing depends on it except the ASGI server. That makes
    the application trivial to instantiate in a test — import ``app``, point the environment at a
    temporary database — without any special test harness.

Middleware
    CORS is the only middleware, added before the routers are mounted so it wraps every request.
    It runs at the application edge, so endpoints stay unaware of cross-origin concerns; narrowing
    the allowed origins for production is a single change here with no endpoint impact.

Error handling
    FastAPI turns an ``HTTPException`` raised in a handler — a ``404`` for a missing document, a
    ``422`` for a correction that fails validation — into the right JSON error response, so the
    endpoints raise and this module adds no global error handler. A custom handler for uniform
    error envelopes would be registered here if the API contract required one.

Deployment
    Run with ``uvicorn app.main:app`` behind a process manager; the lifespan creates the schema on
    first boot. For multiple worker processes the SQLite default would become the bottleneck, which
    is the point to switch ``DATABASE_URL`` to PostgreSQL — again, a configuration change, not a
    code change, thanks to the storage layer's portability.

Observability
    OpenAPI docs at ``/docs`` describe every mounted endpoint, serving as a live, typed contract.
    Request logging and metrics would attach as middleware here, at the same edge as CORS, keeping
    cross-cutting concerns in one place rather than scattered through handlers.

Configuration
    The entry point loads the project-root ``.env`` before importing the routers, because modules
    read their settings — ``GROQ_API_KEY`` for the live model client, and the model/database/upload
    defaults — from the environment at import time. Loading here, once, means every module sees the
    same configuration no matter the working directory, and real environment variables still win
    (``override`` defaults to false), so a container that injects secrets directly needs no ``.env``.
"""
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from .api import routers
from .db import init_db


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


# Disable FastAPI's native OpenTelemetry: it is on by default once opentelemetry is present
# (a transitive dep), and its middleware 500s against the resolved opentelemetry-api in a clean
# install (e.g. the Docker image). We export no telemetry, so turn it off at the trust boundary.
app = FastAPI(title="Document Intelligence API", lifespan=lifespan,
              telemetry={"tracing": False, "metrics": False, "logs": False})
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for _router in routers:
    app.include_router(_router)
