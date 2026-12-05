"""Public surface of the AI information-extraction layer (Task 2).

This package converts the plain text emitted by the Task 1 processing layer into a
validated, structured ``Invoice``, capturing the fields the brief names — invoice
number and date, supplier and customer, subtotal, tax, total, currency, and line
items — and representing anything missing or uncertain as ``null`` rather than a
fabricated value.

Layout
    schema.py     The ``Invoice`` and ``LineItem`` Pydantic models; the single source
                  of truth for the result shape, including the numeric coercion that
                  turns messy money text into a number or an honest ``None``.
    prompts.py    The ``SYSTEM`` extraction contract and ``build_user``; the model's
                  instructions, kept separate for tuning and for prompt disclosure.
    extractor.py  ``extract_invoice``; the thin Groq transport that calls the model in
                  JSON mode and validates the reply into an ``Invoice``.

How the pieces fit
    ``extract_invoice(text)`` sends the static contract plus the document text to the
    model, receives a JSON object, and validates it into an ``Invoice``. Policy lives in
    the prompt, the result shape in the schema, and only the request/validate mechanism
    in the extractor, so each concern is reviewed and replaced independently.

The no-invention guarantee
    Two layers enforce it. The prompt instructs the model to return ``null`` for absent
    or uncertain fields; the schema makes every field optional with a ``None`` default,
    so an omitted field and an explicit ``null`` resolve identically, and empty input
    short-circuits to an all-``None`` ``Invoice`` with no model call at all.

Intended consumers
    The validation layer consumes an ``Invoice`` to run cross-field and duplicate checks;
    the persistence and API layers store and serialise it with Pydantic's own
    ``model_dump`` / ``model_validate``. An orchestrator bridges Task 1 and Task 2 by
    passing a processed document's ``text`` into ``extract_invoice``; this package never
    imports the processing package, keeping the layers decoupled.

Design notes
    Decoupling by plain ``text`` input (not a ``ProcessedDoc``) means extraction is
    agnostic to how the text was obtained — digital PDF, OCR, or spreadsheet — and is
    unit-testable with a string literal. Validation is schema-typed only; semantic and
    arithmetic checks are deliberately deferred to the validation layer so extraction
    stays a single, well-defined responsibility.

Data flow
    Task 1 ``ProcessedDoc.text`` -> ``extract_invoice`` -> ``Invoice`` -> validation layer
    -> persistence/API. Each arrow is a plain value hand-off (a string in, a model out), so
    any stage can be tested or replaced in isolation with a literal rather than a live
    dependency on the stage before it.

Error behaviour
    A transport error from Groq (auth, rate limit, network) or a reply that is not valid
    JSON for the schema propagates out of ``extract_invoice`` rather than being swallowed,
    so the orchestrator applies the same per-item isolation the processing router uses and
    a single bad document never corrupts a batch. The only silent path is empty input,
    which returns an all-``None`` ``Invoice`` by design.

Configuration
    The extraction model is set with ``GROQ_EXTRACTION_MODEL`` (default a capable Groq text
    model) and credentials with ``GROQ_API_KEY``; both are read by the lazily built Groq
    client, so importing this package never requires them and the tests run offline.

Usage
    >>> from app.extraction import extract_invoice, Invoice
    >>> inv = extract_invoice(document_text)
    >>> isinstance(inv, Invoice), inv.total
    (True, 1234.56)

Testing
    The extractor is tested offline by faking the Groq client and asserting the parsed
    ``Invoice``; coercion and null handling are checked in ``tests/test_extraction.py``.
"""
from .extractor import extract_invoice
from .schema import Invoice, LineItem

__all__ = ["Invoice", "LineItem", "extract_invoice"]
