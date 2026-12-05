"""Image OCR strategy backed by the Groq vision model (Task 1).

Purpose
    Turn pixels into text. This module is used in two places: directly, as the
    strategy for standalone image files (JPG, PNG, TIFF), and indirectly, as the
    fallback the PDF pipeline calls when a page carries no embedded text and must
    therefore be treated as a scan. It exposes one low-level primitive,
    ``ocr_image``, which transcribes a single already-encoded image, and one
    strategy entry point, ``extract_image``, which loads a file from disk, prepares
    every frame it contains, and transcribes each.

Vision LLM with a local-OCR fallback (``OCR_ENGINE``)
    Target documents are real-world invoices whose scans are often skewed, low-contrast
    or noisy, and a multimodal LLM tolerates that degradation markedly better than
    classical OCR, so it is the default engine. But an API has a key requirement and a
    token quota, and the system must stay reliable and scale to ~1000-page batches that
    can exhaust a daily quota. ``ocr_image`` therefore supports three modes via
    ``OCR_ENGINE``: ``auto`` (default) tries the vision LLM and falls back to local
    Tesseract on any failure — rate limit, missing key, transport error — so processing
    never stops on an API limit; ``local`` uses Tesseract only (no network, no quota),
    the right choice for bulk/offline runs; ``llm`` forces the vision model. In ``auto``,
    if both engines fail the original LLM error is surfaced so the router records a
    meaningful cause. ``GROQ_API_KEY`` is read by the Groq SDK; the vision model id is
    overridable through ``GROQ_VISION_MODEL``. Local OCR needs the ``tesseract`` binary
    (added to the backend image); where it is absent, ``auto`` simply behaves like ``llm``.

Lazy client construction
    ``Groq()`` is built inside ``_client`` rather than at import time. This keeps the
    whole processing package importable — and unit-testable — on a machine that has
    neither the ``groq`` package installed nor an API key set, which matters because
    the offline test suite monkeypatches ``ocr_image`` and never touches the network.
    A missing key surfaces as a ``GroqError`` only when OCR is actually attempted, and
    the router turns that into an isolated per-file failure rather than a crash.

Poor-quality-image handling (``_prepare``)
    Before a frame is sent, it is normalised to give the model the cleanest possible
    input and to bound request size:
      - ``exif_transpose`` applies the camera/scanner orientation tag so sideways
        phone photos of documents are upright.
      - conversion to ``L`` (grayscale) drops colour noise that carries no textual
        signal and halves/thirds the byte payload.
      - ``autocontrast`` stretches the histogram, rescuing faint or washed-out scans.
      - ``thumbnail`` caps the longest side at ``_MAX_SIDE`` px, keeping the base64
        payload within request limits while preserving aspect ratio; it only ever
        downscales, so small images are left untouched.
    The result is re-encoded as PNG (lossless, so no compression artefacts are added
    on top of an already poor scan) and base64-wrapped in a ``data:`` URL, the format
    the Groq vision chat API expects for inline images.

Multi-frame images
    TIFF (and animated formats) can hold several frames; ``ImageSequence.Iterator``
    walks every frame so a multi-page TIFF scan is transcribed page by page, mirroring
    the per-page shape the PDF pipeline produces. Each frame becomes one ``pages``
    entry with ``method="ocr"``.

Return contract
    ``extract_image`` returns the shared strategy dict: ``text`` (all frames joined by
    form-feed), ``pages`` (one dict per frame with ``page``/``text``/``method``), and
    ``metadata`` (``frame_count`` and ``ocr_pages``). ``ocr_image`` returns a plain
    string, empty when the model finds nothing legible — an empty transcription is a
    valid, non-error outcome.

Determinism and failure modes
    ``temperature=0`` makes transcription as reproducible as the model allows, which
    matters for the measured evaluation. A corrupt or truncated image raises inside
    ``Image.open`` and is isolated by the router; network, auth, or rate-limit errors
    raised by the Groq call propagate to the router the same way. This module performs
    no ret/backoff of its own and keeps no state beyond module-level constants, so it
    is safe to call from concurrent background workers.

Prompt design
    The prompt asks for a verbatim transcription only — layout preserved, no commentary —
    so the output can flow straight into search and field extraction. It explicitly
    permits an empty answer so a blank or illegible image does not coerce the model into
    inventing text, which matters for the "do not fabricate" rule downstream. The same
    primitive serves both standalone images and rasterised PDF scan pages unchanged.
"""
import base64
import io
import os

from PIL import Image, ImageOps, ImageSequence

_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
_PROMPT = "Transcribe all text in this image exactly as written, preserving line breaks and table layout. Output only the transcription. If nothing is legible, output nothing."
_MAX_SIDE = 2000
# auto: vision LLM first, local Tesseract fallback on any failure (rate limit / no key);
# local: Tesseract only (no API, no quota — for bulk/offline); llm: vision only.
_ENGINE = os.getenv("OCR_ENGINE", "auto").lower()


def _client():
    from groq import Groq

    return Groq()


def _llm_ocr(data, mime):
    url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
    reply = _client().chat.completions.create(
        model=_MODEL,
        temperature=0,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": _PROMPT},
            {"type": "image_url", "image_url": {"url": url}},
        ]}],
    )
    return reply.choices[0].message.content or ""


def _local_ocr(data):
    import pytesseract

    return pytesseract.image_to_string(Image.open(io.BytesIO(data))) or ""


def ocr_image(data, mime="image/png"):
    if _ENGINE == "local":
        return _local_ocr(data)
    try:
        return _llm_ocr(data, mime)
    except Exception as llm_err:
        if _ENGINE == "llm":
            raise
        try:
            return _local_ocr(data)
        except Exception:
            raise llm_err


def _prepare(frame):
    gray = ImageOps.autocontrast(ImageOps.exif_transpose(frame).convert("L"))
    gray.thumbnail((_MAX_SIDE, _MAX_SIDE))
    buf = io.BytesIO()
    gray.save(buf, "PNG")
    return buf.getvalue()


def extract_image(path):
    with Image.open(path) as img:
        frames = [_prepare(f) for f in ImageSequence.Iterator(img)]
    pages = [{"page": i + 1, "text": ocr_image(png).strip(), "method": "ocr"} for i, png in enumerate(frames)]
    return {
        "text": "\f".join(p["text"] for p in pages),
        "pages": pages,
        "metadata": {"frame_count": len(pages), "ocr_pages": len(pages)},
    }
