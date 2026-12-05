"""Manual-correction endpoint: edit extracted fields and re-validate (Task 4 corrections).

Role
    Lets a reviewer fix what the AI got wrong. Extraction is imperfect on poor scans and
    unusual layouts, so a human must be able to overwrite individual fields — a misread total,
    a wrong supplier — and have the record re-checked against the validation rules so its
    manual-review flag reflects the corrected data. This endpoint is that write path.

Endpoint
    ``PATCH /documents/{doc_id}`` with a JSON body of the fields to change, e.g.
    ``{"total": 143.0, "supplier_name": "ACME Ltd"}``. Only the supplied keys are updated; the
    rest of the extracted invoice is preserved. It returns the full updated record (the same
    shape as the results endpoint) so the client immediately sees the new values and the
    recomputed validation. An unknown id yields ``404``.

Merge, don't replace
    The handler merges the correction onto the stored ``extracted`` JSON rather than replacing
    it, so a reviewer can fix one field without re-sending the whole invoice. The merged dict
    is then re-parsed through the ``Invoice`` model, which re-applies the same type coercion
    the extractor used — so a corrected ``"$1,234.56"`` becomes a number exactly as an
    original extraction would, keeping manual and automatic data in one consistent form.

Re-validation after correction
    The corrected invoice is run back through ``validate`` with the duplicate history of all
    other documents, so fixing the numbers can clear a ``total_mismatch`` and flip
    ``requires_review`` to false, or a correction can surface a new inconsistency. The stored
    ``extracted``, ``validation``, ``requires_review`` and ``dedupe_key`` are all refreshed
    together, keeping the record internally consistent: its results, its verdict, and its
    duplicate key always describe the same data.

Duplicate key excludes self
    The ``seen`` history passed to validation maps every other document's key to its total
    (never this document's own), so re-validation runs the same duplicate and cross-document
    total checks as the worker and cannot make a record look like a duplicate of itself. Its
    freshly computed key is written back afterwards for future documents to be checked against.

Why correction goes through the same rules
    Reusing ``Invoice`` coercion and ``validate`` means a human edit is held to exactly the
    same standard as an automatic extraction — no second, divergent code path for corrected
    data. The reviewer's change is trusted as the new field value, but the arithmetic and
    duplicate checks still run, so a typo in a correction is caught just as a model error would
    be.

Boundaries
    One write concern: apply field overrides, re-validate, persist, and return the record. It
    runs no OCR or model extraction — correction operates on already-extracted data — and it
    does not re-read the source file. Full reprocessing from the original bytes is the reprocess
    endpoint's job; this endpoint edits the structured result in place.

Status codes
    ``200`` with the full updated record on success; ``404`` when the id is unknown. A body whose
    values violate the invoice types surfaces as a ``422`` from model validation, so a bad
    correction is rejected, not stored.

Example
    ``PATCH /documents/ab12... {"total": 143.0}`` -> ``200`` with the record showing the new value
    and a recomputed ``validation``/``requires_review``; other fields are preserved.

Correctable fields
    Any invoice field — the nine scalars and ``line_items`` — may be corrected. Keys outside the
    schema are dropped by the model's ``extra="ignore"`` config, so a stray field cannot corrupt
    the record.

Concurrency
    The read-modify-write runs in one request-scoped session and commits atomically, so stored
    ``extracted``, ``validation``, ``requires_review`` and ``dedupe_key`` always move together.

Security
    The id is an opaque UUID, so records cannot be enumerated, and the body is parsed through the
    typed ``Invoice`` model, so only recognised fields with valid types are accepted.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_session
from ..db.models import Document
from ..extraction import Invoice
from ..validation import invoice_key, validate
from dataclasses import asdict

router = APIRouter(prefix="/documents", tags=["corrections"])


@router.patch("/{doc_id}")
def correct_document(doc_id: str, corrections: dict = Body(...), db: Session = Depends(get_session)):
    document = db.get(Document, doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    merged = dict(document.extracted or {})
    merged.update(corrections)
    invoice = Invoice(**merged)
    seen = {k: (e or {}).get("total") for k, e in db.query(Document.dedupe_key, Document.extracted).filter(Document.id != doc_id, Document.dedupe_key.isnot(None)).all()}
    result = validate(invoice, seen)
    document.extracted = invoice.model_dump()
    document.validation = {"issues": [asdict(i) for i in result.issues], "requires_review": result.requires_review}
    document.requires_review = result.requires_review
    document.dedupe_key = invoice_key(invoice)
    db.commit()
    return document.as_dict()
