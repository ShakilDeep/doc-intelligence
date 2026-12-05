"""REST API package: the six document endpoints and their registration order (Task 4).

Role
    Collects the backend's HTTP routers into one ordered ``routers`` tuple that the
    application mounts. Each endpoint lives in its own module as a single-purpose router;
    this package exposes them together and, crucially, in the order their paths must be
    matched, so the application entry point stays a trivial loop with no routing knowledge of
    its own.

The six endpoints
    upload       POST   /documents                      intake of one or many files; saves
                                                         them and schedules background work.
    status       GET    /documents                      filtered listing of summaries.
                 GET    /documents/{id}/status          cheap per-document status poll.
    search       GET    /documents/search               keyword search over filename and text.
    results      GET    /documents/{id}                 the full processed record.
    corrections  PATCH  /documents/{id}                 apply field overrides and re-validate.
    reprocess    POST   /documents/{id}/reprocess       re-run the pipeline on stored bytes.

Why order matters
    Several routes share the ``/documents`` prefix, and the results router captures
    ``/documents/{doc_id}``. If that capturing route were registered before the literal
    ``/documents/search``, FastAPI would match "search" as a document id and the search
    endpoint would be unreachable. The tuple therefore lists ``search`` ahead of ``results``,
    and more generally places literal paths before capturing ones. The status routes
    (``/documents`` and ``/documents/{id}/status``) and the reprocess route
    (``/documents/{id}/reprocess``) carry distinct methods or suffixes, so they do not
    collide, but keeping the whole order in one place makes the resolution explicit and easy
    to audit.

Design intent
    One router per concern keeps each handler small and independently testable, and keeps the
    docstring for each endpoint focused on that endpoint alone. Aggregating here — rather than
    importing six modules in the entry point — means adding or reordering an endpoint is a
    one-line change in this tuple, and the application never needs editing. The routers all
    share the ``/documents`` prefix because the API is resource-oriented around the document.

Import effects
    Importing this package imports every router module, which in turn imports the worker, the
    storage layer, and the processing/extraction/validation packages. That is intentional: by
    the time the app mounts the routers, the whole dependency graph is loaded and any import
    error surfaces at startup rather than on first request. The routers depend on the storage
    and worker layers; nothing in those layers depends back on this package.

Boundaries
    This module only wires routers together; it defines no routes, no models, and no logic. The
    behaviour of each endpoint lives in its own module, the shared session and schema live in
    the ``db`` package, and the background processing lives in the worker — this file is purely
    the ordered manifest the application mounts.

Shared conventions
    Every router uses the ``/documents`` prefix, returns JSON, and signals a missing resource
    with ``404`` via ``HTTPException``. Reads are ``GET``, intake is ``POST``, in-place edits are
    ``PATCH``, and a re-run is ``POST .../reprocess`` returning ``202`` — a consistent REST
    vocabulary across the surface so a client can predict the verb from the action.

OpenAPI and docs
    Because the handlers are typed, FastAPI generates an OpenAPI schema and interactive docs at
    ``/docs`` covering all six endpoints with their parameters and tags. The per-router ``tags``
    group the operations in that UI, which is why each module sets a tag describing its concern.

Testing
    The whole surface is exercised by ``tests/test_api.py`` through the real application with a
    temporary database and stubbed slow stages, so the ordering guarantees and the endpoint
    contracts documented across these modules are verified end to end, not just asserted here.

Boundaries
    This module only wires routers together; it defines no routes, no models, and no logic, and
    nothing in the storage or worker layers depends back on it, so the dependency direction stays
    one-way from the edge inward.
"""
from .corrections import router as corrections
from .reprocess import router as reprocess
from .results import router as results
from .search import router as search
from .status import router as status
from .upload import router as upload

routers = (upload, status, search, results, corrections, reprocess)

__all__ = ["routers"]
