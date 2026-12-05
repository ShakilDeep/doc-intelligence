"""LLM transport for AI invoice extraction (Task 2).

Role
    Turns the plain text produced by the Task 1 processing layer into a validated
    ``Invoice``. This module owns only the mechanism — build the request, call the Groq
    chat model in JSON mode, validate the reply against the schema — while the policy of
    what to extract and how to behave lives in ``prompts.py`` and the result shape lives
    in ``schema.py``. That separation keeps this file a thin, swappable adapter.

Flow
    ``extract_invoice(text)`` sends the static ``SYSTEM`` contract plus the document text
    (wrapped by ``build_user``) to the model with ``response_format={"type":
    "json_object"}`` and ``temperature=0``, then parses the returned JSON straight into an
    ``Invoice`` via ``Invoice.model_validate_json``. Pydantic performs the type coercion
    and the missing-field-to-``None`` mapping, so this function needs no field-by-field
    handling of its own.

Empty-input short circuit
    If the incoming text is empty or whitespace — a blank page, an image that OCR'd to
    nothing, or an empty sheet — the function returns an empty ``Invoice`` (all fields
    ``None``) without calling the model. This avoids a pointless paid request and, more
    importantly, guarantees that "no content" can never be turned into fabricated fields;
    it is the strongest possible enforcement of the no-invention rule for that case.

Determinism and model selection
    ``temperature=0`` makes extraction as reproducible as the model allows, which matters
    for the measured evaluation in Task 7. The model id defaults to a capable text model
    and is overridable through ``GROQ_EXTRACTION_MODEL`` so the deployment can switch
    checkpoints — or move to a strict structured-output model — without a code change.

Lazy client construction
    The Groq client is built inside ``_client`` rather than at import, so the extraction
    package imports cleanly on a machine with no ``groq`` package and no ``GROQ_API_KEY``.
    The offline test suite monkeypatches ``_client`` and never touches the network; a
    missing key only surfaces when a real extraction is attempted.

Error behaviour
    This function does not swallow failures. A transport error from Groq (auth, rate
    limit, network) or a reply that is not valid JSON for the schema raises, to be handled
    by the orchestration layer that drives documents through processing and extraction —
    the same per-item isolation discipline the processing router uses. Raising rather than
    returning a half-filled object keeps a malformed response from being mistaken for a
    genuine extraction with missing fields.

Relationship to Task 1
    The input is deliberately the ``text`` string, not a ``ProcessedDoc``, so extraction
    is decoupled from how the text was obtained (digital PDF, OCR, or spreadsheet). An
    orchestrator passes ``processed.text`` here; this module never imports the processing
    package, which keeps the two layers independently testable and replaceable.

JSON mode over strict schema
    The call uses ``response_format={"type": "json_object"}`` (supported across the
    available Groq text models and confirmed on the target account) rather than strict
    ``json_schema`` outputs; the prompt pins the exact keys and Pydantic supplies the type
    guarantees strict mode would enforce server-side. Moving to strict structured outputs
    later is a drop-in ``response_format`` swap with no change to callers.

Usage
    >>> from app.extraction import extract_invoice
    >>> inv = extract_invoice(processed_document_text)
    >>> inv.invoice_number, inv.total
    ('INV-2024-0042', 143.0)

Boundaries
    No persistence, no validation beyond schema typing, no logging, and no mutable global
    state beyond module constants, so it is safe to call from concurrent background
    workers. Cross-field checks (subtotal + tax == total, duplicates) are intentionally
    out of scope here and belong to the validation layer that consumes the ``Invoice``.
    This single responsibility — obtain structured data and nothing more — is what keeps
    the extractor small enough to reason about and swap for a different backend.
"""
import os

from .prompts import SYSTEM, build_user
from .schema import Invoice

_MODEL = os.getenv("GROQ_EXTRACTION_MODEL", "openai/gpt-oss-120b")


def _client():
    from groq import Groq

    return Groq()


def extract_invoice(text):
    if not text or not text.strip():
        return Invoice()
    reply = _client().chat.completions.create(
        model=_MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": build_user(text)},
        ],
    )
    return Invoice.model_validate_json(reply.choices[0].message.content or "{}")
