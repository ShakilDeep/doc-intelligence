"""Public surface of the document-processing layer (Task 1).

This package implements the three document pipelines required by Task 1 behind a
single type-dispatching facade, and re-exports only what higher layers need. It is
the boundary between raw uploaded bytes and the structured, searchable text that the
later AI-extraction, validation, search, and API stages consume.

Layout
    router.py       Registry + Strategy dispatcher and the ``ProcessedDoc`` DTO. The
                    one entry point callers should import from.
    pdf.py          Digital-PDF text extraction with per-page OCR fallback for scans.
    ocr.py          Groq vision-model OCR for image files and rasterised scan pages.
    spreadsheet.py  pandas parsing of CSV and multi-sheet Excel workbooks.

Supported inputs (dispatched by lowercase extension)
    documents    .pdf
    images       .jpg  .jpeg  .png  .tif  .tiff
    spreadsheets .xlsx  .xls  .csv
    Anything else yields a ``failed`` result with doc_type ``unknown`` rather than an
    error, so an unexpected upload is reported, never thrown.

How the pieces fit
    ``process_file`` looks up the file extension in a registry and invokes the matching
    strategy, each of which returns a uniform ``{text, pages, metadata}`` dict that the
    router adapts into a ``ProcessedDoc``. Every per-file error — unknown type, corrupt
    bytes, OCR/network failure — is caught by the router and reported inside the result,
    so one bad file in a batch never aborts the rest. ``process_batch`` maps that over a
    list of paths, preserving order and keeping failures isolated per element.

Normalised result
    All three document families collapse onto the same ``ProcessedDoc`` shape: a full
    ``text`` blob for search, a ``pages`` list (PDF/image pages or spreadsheet sheets)
    for structured access, ``metadata`` counters, and ``status``/``error`` so callers
    can tell success from an isolated failure without exception handling of their own.
    The ``pages`` list reuses the ``page`` key across all three families — PDF pages,
    image frames, and spreadsheet sheets — so downstream code iterates one shape.

Error taxonomy (all surface as ``status="failed"``, never as a raised exception)
    - unsupported extension          -> doc_type ``unknown``, descriptive ``error``.
    - corrupt / truncated bytes      -> the reader's exception, captured per file.
    - OCR network / auth / rate-limit -> the Groq SDK error, captured per file.
    The offending file is the only casualty; ``process_batch`` keeps going.

Concurrency and configuration
    The modules hold no mutable global state and read configuration only from a few
    environment variables at import (``GROQ_VISION_MODEL``, ``PDF_OCR_DPI``), so the
    functions are safe to call from concurrent background workers. The Groq client is
    built lazily on first OCR use, which keeps the package importable — and the test
    suite runnable — with no key, no network, and no ``groq`` package installed.

Intended consumers
    The AI extraction, validation, persistence, and API layers import ``process_file``,
    ``process_batch`` and ``ProcessedDoc`` from here and treat everything else in the
    package as private implementation detail.

Design notes
    The Registry + Strategy pairing means adding a new file type is a single line in the
    router's registry plus one strategy function; the dispatch, isolation, and result
    shape never change. The strategies themselves raise on bad input rather than
    swallowing it, concentrating all failure isolation in one place — the router — which
    keeps each pipeline small, focused, and independently testable offline.

Usage
    >>> from app.processing import process_file, process_batch, ProcessedDoc
    >>> doc = process_file("invoice.pdf")
    >>> isinstance(doc, ProcessedDoc), doc.status
    (True, 'success')
    >>> results = process_batch(["a.xlsx", "scan.png", "broken.pdf"])
    >>> [r.status for r in results]
    ['success', 'success', 'failed']
"""
from .router import ProcessedDoc, process_batch, process_file

__all__ = ["ProcessedDoc", "process_batch", "process_file"]
