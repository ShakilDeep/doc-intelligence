"""PDF processing strategy: embedded-text extraction with per-page OCR fallback (Task 1).

Purpose
    Convert a PDF — digital, scanned, or a mix of both — into per-page text. Digital
    PDFs carry a real text layer that can be read directly and losslessly; scanned
    PDFs are just images wrapped in a PDF container and have no text layer at all.
    Many real documents are hybrids (a born-digital invoice with a scanned signature
    page, for example), so the decision of whether to OCR is made independently for
    every page rather than once for the whole file.

Why PyMuPDF
    PyMuPDF (imported as ``pymupdf``) is a fast, self-contained C-backed library that
    needs no external binaries, reads the text layer directly, and can rasterise any
    page to an image for the OCR path. One dependency covers both the digital and the
    scanned branches.

Per-page dispatch
    For each page ``page.get_text()`` returns the embedded text. If, after stripping
    whitespace, that string is non-empty the page is a digital page and is recorded
    with ``method="text"`` — no OCR, so it is fast and exact. If it is empty the page
    has no text layer and is treated as a scan: the page is rendered to a PNG with
    ``get_pixmap`` and handed to ``ocr_image`` from the OCR strategy, and the result is
    recorded with ``method="ocr"``. A running ``ocr_count`` lets callers and the
    evaluation report see how much of a document needed OCR.

Render quality
    OCR accuracy depends on raster resolution. ``get_pixmap(dpi=_OCR_DPI)`` renders at
    ``PDF_OCR_DPI`` (default 200), a balance between legibility and payload size for
    the vision model; it is environment-overridable so difficult scans can be pushed
    higher without a code change. Only pages that actually need OCR are rasterised, so
    a fully digital document pays no rendering cost.

Multi-page and large files
    Pages are iterated one at a time and only the text (and, for scans, one transient
    PNG) is retained per page, so memory stays bounded regardless of page count — the
    pipeline streams a 1000-page document without materialising it all at once. The
    document handle is opened in a ``with`` block so the file is always released, even
    when a page mid-document raises.

Return contract
    Returns the shared strategy dict consumed by the router:
      - ``text``     : every page's text joined by the form-feed character, so callers
                       can recover page boundaries by splitting on "\\f".
      - ``pages``    : a list of ``{"page": n, "text": ..., "method": "text"|"ocr"}``
                       dicts in document order.
      - ``metadata`` : ``page_count`` and ``ocr_pages`` (how many pages used OCR).

Failure modes
    A corrupt, truncated, password-protected, or non-PDF file raises inside
    ``pymupdf.open`` or during page access; an error from the OCR model propagates from
    ``ocr_image``. This module deliberately does not catch any of these — isolation is
    the router's single responsibility, which wraps the whole call and converts the
    exception into a ``failed`` result so the rest of the batch proceeds. Keeping the
    try/except out of here keeps the strategy focused and avoids swallowing a partial
    page as if it were a clean read.

Boundaries and concurrency
    The module reads one environment variable at import, holds no mutable global state,
    and performs no logging or persistence, so it is safe to invoke from concurrent
    background workers. It knows nothing of HTTP, the database, or AI field extraction;
    it emits plain text that those later stages consume.

Edge cases
    - A page that is genuinely empty (no text layer and a blank raster) OCRs to an empty
      string; it is still recorded with ``method="ocr"`` and an empty ``text`` rather
      than skipped, so ``page_count`` always equals the true page total.
    - Encrypted or password-protected PDFs raise on open and are isolated by the router;
      this pipeline does not attempt password entry.
    - A mixed document (some digital pages, some scanned) is handled transparently because
      the text-vs-OCR decision is per page, never per file.
"""
import os

import pymupdf

from .ocr import ocr_image

_OCR_DPI = int(os.getenv("PDF_OCR_DPI", "200"))


def extract_pdf(path):
    pages = []
    ocr_count = 0
    with pymupdf.open(path) as doc:
        for index, page in enumerate(doc):
            text = page.get_text().strip()
            method = "text"
            if not text:
                png = page.get_pixmap(dpi=_OCR_DPI).tobytes("png")
                text = ocr_image(png, "image/png").strip()
                method = "ocr"
                ocr_count += 1
            pages.append({"page": index + 1, "text": text, "method": method})
    return {
        "text": "\f".join(p["text"] for p in pages),
        "pages": pages,
        "metadata": {"page_count": len(pages), "ocr_pages": ocr_count},
    }
