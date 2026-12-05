"""Document upload endpoint (Task 4 uploads + background processing trigger).

Role
    Accepts one or many files in a single multipart request, persists each to disk, creates
    a ``Document`` row in ``pending`` state, and schedules the background worker to process
    it. It returns immediately with the new document ids rather than blocking on OCR and AI
    extraction, which is the whole point of the background-processing requirement: the
    client gets a fast acknowledgement and polls status separately.

Endpoint
    ``POST /documents`` with a multipart body whose ``files`` field carries the uploads.
    Declaring the parameter as ``list[UploadFile]`` is what lets FastAPI accept several
    files under one field, satisfying the "upload multiple files" requirement. The response
    is ``201 Created`` with the created ids and any rejected filenames.

Type allowlist (security)
    Each file's extension is checked against the set of types the system actually processes
    (PDF, JPG, PNG, TIFF, XLSX, XLS, CSV). A file with any other extension is not stored and
    not scheduled; it is returned in a ``rejected`` list instead. Validating at the trust
    boundary keeps arbitrary, unprocessable, or potentially hostile files out of storage and
    out of the worker, while a mixed batch still succeeds for its valid members rather than
    failing wholesale — the batch-friendly behaviour the brief calls for.

Persisting bytes before scheduling
    The row is flushed first so its generated id exists, the file is then written under a
    name prefixed with that id to avoid collisions between uploads that share a filename, and
    the stored path is recorded on the row. Only after every file in the batch is safely on
    disk and committed are the background tasks scheduled. This ordering guarantees the
    worker never races the upload: by the time it runs, the bytes and the row are durable, and
    a reprocess can re-read the same stored file.

Why files are saved, not streamed to the worker
    OCR and extraction may happen seconds later on another thread, and reprocessing may happen
    much later, so the upload cannot hold the request body open for them. Writing to a
    configured upload directory (``UPLOAD_DIR``) gives both the initial run and any later
    reprocess a stable path to read, and keeps large files out of memory.

Background scheduling
    For each stored document the worker's ``process_document`` is added to FastAPI's
    ``BackgroundTasks``, which runs after the response is sent. The endpoint itself does no
    processing, so its latency is just the time to write the files — bounded and predictable
    regardless of how slow OCR or the model is for those documents.

Response and boundaries
    Returns ``{"documents": [ids...], "rejected": [filenames...]}``. The endpoint persists and
    schedules only; it performs no processing, extraction, or validation itself, and it reads
    no results. Status, results, search, corrections, and reprocessing are each their own
    endpoint, keeping this handler a single-purpose intake point.

Status codes
    ``201`` with ``{"documents": [ids...], "rejected": [names...]}``. An all-rejected batch still
    returns ``201`` with empty ``documents``; the per-file verdict is in the body, not the status.

Example
    Posting ``invoice.pdf`` and ``notes.exe`` yields ``{"documents": ["ab12..."], "rejected":
    ["notes.exe"]}`` — the PDF is stored and scheduled, the executable refused.

Size limits
    Each file is streamed to disk in chunks and capped at ``MAX_UPLOAD_MB`` (default 25 MB):
    the moment a file exceeds the cap, writing stops, the partial file and its row are removed,
    and the filename is returned in ``rejected`` alongside bad-type files. Enforcing the limit
    while streaming — rather than after a full write — means an oversized upload never lands
    whole on disk, keeping this trust boundary bounded in both type and size.

Concurrency
    Each file is written under its unique id-based name, so uploads sharing a filename never
    collide on disk, and the per-document background tasks run independently.

Security
    The extension allowlist keeps hostile or unprocessable types out of storage and the worker.
    The on-disk name is the server UUID plus the validated extension only — the client's filename
    is stored in the DB but never used to build the path, so ``../`` cannot escape the directory.
"""
import os

from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from sqlalchemy.orm import Session

from ..db import get_session
from ..db.models import Document
from ..worker import process_document

router = APIRouter(prefix="/documents", tags=["documents"])

_ALLOWED = frozenset({".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"})
_UPLOAD_DIR = os.getenv("UPLOAD_DIR", "./uploads")
_MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024
_CHUNK = 1024 * 1024


def _save_within_limit(src, path):
    size = 0
    with open(path, "wb") as out:
        while chunk := src.read(_CHUNK):
            size += len(chunk)
            if size > _MAX_BYTES:
                out.close()
                os.remove(path)
                return False
            out.write(chunk)
    return True


@router.post("", status_code=201)
def upload_documents(background: BackgroundTasks, files: list[UploadFile] = File(...), db: Session = Depends(get_session)):
    os.makedirs(_UPLOAD_DIR, exist_ok=True)
    created, rejected = [], []
    for upload in files:
        ext = os.path.splitext(upload.filename)[1].lower()
        if ext not in _ALLOWED:
            rejected.append(upload.filename)
            continue
        document = Document(filename=upload.filename, stored_path="", status="pending")
        db.add(document)
        db.flush()
        path = os.path.join(_UPLOAD_DIR, f"{document.id}{ext}")
        if not _save_within_limit(upload.file, path):
            db.delete(document)
            rejected.append(upload.filename)
            continue
        document.stored_path = path
        created.append(document.id)
    db.commit()
    for doc_id in created:
        background.add_task(process_document, doc_id)
    return {"documents": created, "rejected": rejected}
