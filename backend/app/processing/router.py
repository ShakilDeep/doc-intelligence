"""Type-dispatch entry point for the document-processing layer (Task 1).

Role
    The single public doorway into the processing layer. Given a file path it selects
    the appropriate pipeline from the file extension (PDF, image/OCR, or spreadsheet),
    runs it, and returns a uniform result. It never raises for a bad input file: every
    per-file failure is caught and recorded in the result, so one corrupt or unknown
    file can never abort the rest of a batch.

Design
    Registry + Strategy. Each pipeline (``extract_pdf``, ``extract_image``,
    ``extract_spreadsheet``) is an interchangeable strategy honouring one contract: it
    takes a path string and returns a dict with keys ``text``, ``pages`` and
    ``metadata``. ``_REGISTRY`` maps a lowercase extension to a ``(doc_type, strategy)``
    pair, so a new type is a one-line registration with no change to dispatch logic.
    ``process_file`` is the Strategy context: it selects, invokes, and adapts the result
    into the shared ``ProcessedDoc`` DTO that every downstream layer consumes.

ProcessedDoc fields
    - ``filename`` : base name of the processed file.
    - ``doc_type`` : ``pdf`` | ``image`` | ``spreadsheet`` | ``unknown``.
    - ``status``   : ``success`` or ``failed``.
    - ``text``     : full extracted text, pages joined by the form-feed character so
                     callers can recover page boundaries by splitting on "\\f".
    - ``pages``    : per-unit dicts — PDF/image entries carry ``page``, ``text`` and
                     ``method`` (``text``/``ocr``); spreadsheet entries describe a sheet.
    - ``metadata`` : pipeline-specific counters (``page_count``, ``ocr_pages``, ...).
    - ``error``    : ``None`` on success, else ``"ExcType: message"``.

Public API
    ``process_file(path) -> ProcessedDoc`` dispatches and processes one file.
    ``process_batch(paths) -> list[ProcessedDoc]`` maps it over an iterable, preserving
    input order one-to-one; a failed file still occupies its slot with ``status
    ="failed"``, so inputs and outputs can be zipped without tracking identifiers.

Failure isolation
    An unknown extension yields a ``failed`` result (doc_type ``unknown``), not an
    exception. Any error raised inside a strategy — a corrupt PDF, an unreadable image,
    a broken Excel container, an undecodable CSV byte, or an OCR network error — is
    caught here, recorded in ``error`` with its exception type, and the batch proceeds.
    This satisfies the Task 1 requirement to handle corrupted files without crashing.

Supported types
    .pdf; images .jpg/.jpeg/.png/.tif/.tiff; spreadsheets .xlsx/.xls/.csv. Matching is
    case-insensitive on the extension; content validation is each strategy's concern,
    and mismatched bytes fail cleanly through the isolation path above.

Boundaries
    No I/O beyond delegating to a strategy, no configuration, and no mutable global
    state beyond the static registry, so it is safe to call concurrently from background
    workers. It knows nothing of HTTP, databases, or AI field extraction.

Usage
    >>> from app.processing import process_file, process_batch
    >>> process_file("invoice.pdf").status
    'success'
    >>> [d.status for d in process_batch(["a.xlsx", "scan.png", "broken.pdf"])]
    ['success', 'success', 'failed']

Extending
    A new file type is a strategy returning ``{text, pages, metadata}`` plus one
    ``extension -> (doc_type, strategy)`` line in ``_REGISTRY``; dispatch, isolation, and
    result shaping stay untouched — open to new document types, closed to changes in the
    control flow that routes and protects them.

Testing
    The module is exercised by driving real fixture files — a valid one of each type, a
    corrupt one, and an unknown extension — through ``process_file`` and ``process_batch``,
    asserting ``status``, ``doc_type``, and that a bad file never raises; see
    ``tests/test_processing.py``.
"""
from dataclasses import dataclass, field
from pathlib import Path

from .ocr import extract_image
from .pdf import extract_pdf
from .spreadsheet import extract_spreadsheet


@dataclass
class ProcessedDoc:
    filename: str
    doc_type: str
    status: str
    text: str = ""
    pages: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    error: str | None = None


_REGISTRY = {
    ".pdf": ("pdf", extract_pdf),
    ".jpg": ("image", extract_image),
    ".jpeg": ("image", extract_image),
    ".png": ("image", extract_image),
    ".tif": ("image", extract_image),
    ".tiff": ("image", extract_image),
    ".xlsx": ("spreadsheet", extract_spreadsheet),
    ".xls": ("spreadsheet", extract_spreadsheet),
    ".csv": ("spreadsheet", extract_spreadsheet),
}


def process_file(path):
    p = Path(path)
    entry = _REGISTRY.get(p.suffix.lower())
    if entry is None:
        return ProcessedDoc(p.name, "unknown", "failed", error=f"unsupported file type: {p.suffix or 'none'}")
    doc_type, handler = entry
    try:
        return ProcessedDoc(p.name, doc_type, "success", **handler(str(p)))
    except Exception as exc:
        return ProcessedDoc(p.name, doc_type, "failed", error=f"{type(exc).__name__}: {exc}")


def process_batch(paths):
    return [process_file(p) for p in paths]
