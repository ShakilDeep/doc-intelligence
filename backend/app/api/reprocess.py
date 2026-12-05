"""Failed-job reprocessing endpoint: re-run the pipeline on a stored document (Task 4).

Role
    Gives operators a way to retry a document without re-uploading it. OCR and the AI call are
    network-bound and can fail transiently — a rate limit, a timeout, a momentary outage — and
    a corrupt-looking file may become processable after a fix. Because the original bytes were
    saved at upload, this endpoint can re-drive the exact same file through the pipeline on
    demand.

Endpoint
    ``POST /documents/{doc_id}/reprocess`` resets the document to ``pending``, clears any prior
    ``error``, schedules the background worker again, and returns ``202 Accepted`` with the id
    and new status. ``202`` is the correct code because the work is acknowledged and queued, not
    completed, within the request — the same asynchronous contract as the upload endpoint. An
    unknown id yields ``404``.

Reset before scheduling
    The status is set to ``pending`` and the error cleared and committed before the task is
    scheduled, so a status poll between the response and the worker starting shows the document
    correctly queued rather than still ``failed``. The worker then moves it to ``processing`` and
    on to ``completed`` or ``failed`` exactly as it does for a fresh upload.

Reuses the stored file and the same worker
    Reprocessing reads ``stored_path`` — the bytes persisted at upload — so no file is resent and
    the retry runs against identical input. It calls the very same ``process_document`` the
    upload path uses, so there is one processing code path, not a separate retry path that could
    drift from it. Whatever the original failure stage — processing, extraction, or validation —
    the full pipeline runs again and overwrites the previous outcome.

Not limited to failed documents
    The endpoint will reprocess a document in any state, not only ``failed`` ones. This is
    intentional: a completed document may need re-running after a prompt or model change, or after
    a dependency fix improved OCR. Restricting it to failures would block that legitimate use; the
    caller decides when a rerun is warranted.

Idempotent outcome
    Re-running overwrites ``text``, ``extracted``, ``validation``, ``requires_review`` and
    ``dedupe_key`` from scratch, and the duplicate check excludes the document's own key, so a
    rerun converges on the same result for unchanged inputs and never flags the record as its own
    duplicate. Repeated reprocessing is therefore safe.

Boundaries
    The endpoint only resets state and schedules; it performs no processing inline, keeping its
    latency bounded. All the actual work — and all failure isolation — lives in the worker, so this
    handler stays a thin, single-purpose trigger that shares the upload path's background-processing
    machinery.

Status codes
    ``202 Accepted`` with ``{"id": ..., "status": "pending"}`` when the rerun is queued; ``404``
    when the id is unknown. ``202`` rather than ``200`` signals that work is scheduled, not
    finished, within the request — the same asynchronous contract the upload endpoint uses.

Example
    ``POST /documents/ab12.../reprocess`` -> ``202 {"id": "ab12...", "status": "pending"}``. A
    subsequent ``GET /documents/ab12.../status`` reflects ``processing`` and then ``completed`` or
    ``failed`` as the worker advances the document.

Concurrency
    Reprocessing moves the document to ``pending`` and schedules the worker. Overlapping runs are
    serialised by the database writes and the last result wins, atomically, so no partial state.

History
    Each rerun refreshes ``updated_at``, so the timestamp reflects the latest attempt, and the
    cleared ``error`` plus the new ``status`` make the retry visible to the status and list
    endpoints immediately, before the worker has produced a new result.

Security
    The id is an opaque UUID, so reruns cannot be triggered by enumeration, and the endpoint
    reads only the stored path recorded at upload — it never accepts a path from the caller, so
    it cannot be steered to read an arbitrary file.
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_session
from ..db.models import Document
from ..worker import process_document

router = APIRouter(prefix="/documents", tags=["reprocess"])


@router.post("/{doc_id}/reprocess", status_code=202)
def reprocess_document(doc_id: str, background: BackgroundTasks, db: Session = Depends(get_session)):
    document = db.get(Document, doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    document.status, document.error = "pending", None
    db.commit()
    background.add_task(process_document, doc_id)
    return {"id": doc_id, "status": "pending"}
