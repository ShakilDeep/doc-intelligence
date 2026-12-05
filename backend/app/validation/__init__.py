"""Public surface and orchestrator of the data-validation layer (Task 3).

This package inspects an extracted ``Invoice`` and reports every problem that would make
a human want to check it: missing fields, incorrect numeric values, arithmetic that does
not reconcile across subtotal/tax/line-items/total, and duplicate invoices. It then
answers the single question the rest of the system acts on — does this record require
manual review?

Layout
    result.py         The ``ValidationIssue`` and ``ValidationResult`` data types; the
                      shared contract every rule and caller speaks in.
    missing_fields.py ``check_missing``; presence of core and optional fields.
    totals.py         ``check_totals``; non-negative amounts and the three arithmetic
                      consistency checks, within a one-cent tolerance.
    duplicates.py     ``check_duplicate`` and ``invoice_key``; same-supplier,
                      same-number detection against caller-supplied history.

Design pattern
    The three rules are independent, uniform strategies: each takes an ``Invoice`` (the
    duplicate rule also takes the ``seen`` history) and returns a list of
    ``ValidationIssue``. ``validate`` is the composite that runs them in a fixed order —
    presence first, then arithmetic, then duplication — and merges their findings. Adding
    a rule is writing one function and appending one call here; the result shape, the
    severity model, and the review verdict never change. The rules depend only on
    ``result`` and never on this facade, so the import graph stays acyclic.

The manual-review verdict
    ``ValidationResult.requires_review`` is ``True`` exactly when any issue has severity
    ``error`` — a missing core field, a negative amount, a failed reconciliation, or a
    duplicate. Warnings (a missing optional field, a single drifting line) are recorded
    and shown but do not, by themselves, force review. This is the flag the API surfaces
    and the frontend uses to route records to a human.

Duplicate history
    ``validate`` passes ``seen`` through to the duplicate rule unchanged; it does not
    maintain it. The caller supplies a set of prior ``invoice_key`` values and, after
    validating a record, adds that record's key so the next record in the batch is checked
    against it. Keeping the set outside the layer lets the caller choose the comparison
    scope and keeps every rule a pure function of its inputs.

Usage
    >>> from app.validation import validate, invoice_key
    >>> result = validate(invoice, seen={invoice_key(prior)})
    >>> result.requires_review, [i.code for i in result.issues]
    (True, ['total_mismatch'])

Issue codes
    The stable codes a caller can branch on are ``missing_field`` (presence),
    ``negative_value`` (incorrect number), ``total_mismatch``, ``line_items_mismatch`` and
    ``line_calc_mismatch`` (arithmetic consistency), and ``duplicate_invoice``.

Data flow
    Task 2 ``Invoice`` -> ``validate`` -> ``ValidationResult`` -> API/frontend review
    queue and the database's ``validation_errors`` record. Each hop is a plain value, so
    the layer is testable with a hand-built invoice and needs no live dependency; the
    frontend reads ``requires_review`` to route a record and ``issues`` to explain why.

Batch usage
    A batch keeps a growing ``seen`` set: validate each invoice, record the result, then
    add ``invoice_key(invoice)`` so the next is checked against it — the first copy passes
    the duplicate check and every later copy fails it, which is the intended behaviour.

Testing
    The rules and orchestrator are covered by ``tests/test_validation.py``: exact codes,
    severities, the review verdict, the one-cent tolerance, and duplicate key-normalisation.

Boundaries
    Pure and synchronous: no I/O, no network, no persistence, no model calls. It consumes
    an ``Invoice`` and emits a ``ValidationResult``; storing or displaying that result,
    and deciding what history to compare against, belong to the layers above.
"""
from .duplicates import check_duplicate, invoice_key
from .missing_fields import check_missing
from .result import ValidationIssue, ValidationResult
from .totals import check_totals


def validate(invoice, seen=()):
    issues = check_missing(invoice) + check_totals(invoice) + check_duplicate(invoice, seen)
    return ValidationResult(issues=issues, requires_review=any(i.severity == "error" for i in issues))


__all__ = ["ValidationIssue", "ValidationResult", "validate", "invoice_key"]
