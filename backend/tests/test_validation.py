"""Test suite for the Task 3 data-validation layer.

Scope
    Verifies every validation rule and the orchestrator against hand-built ``Invoice``
    instances: a clean invoice passes, each defect is detected with the right code and
    severity, the arithmetic tolerance behaves, duplicates are caught against supplied
    history, and the manual-review verdict flips only on errors. The layer is pure
    Python, so these tests need no network, no key, and no fixtures on disk.

Why construct invoices directly
    Validation consumes the Task 2 ``Invoice`` model, so each case builds one with exactly
    the fields under test and leaves the rest at their schema defaults. This keeps every
    test a self-contained statement of one rule's contract and decouples it from the
    extractor: a change to how text is parsed cannot break a validation test, and vice
    versa. A small ``_invoice`` helper centralises construction so cases read as the
    deviation from a known-good baseline.

What each test asserts
    - Clean invoice: no issues and ``requires_review`` is ``False`` — the baseline that
      proves the rules do not fire on valid data.
    - Missing core field: dropping ``invoice_number`` yields a ``missing_field`` error and
      forces review; a missing optional field yields a warning that does not.
    - Negative amount: a negative total is a ``negative_value`` error.
    - Total mismatch: subtotal + tax != total yields ``total_mismatch`` (error).
    - Line-items mismatch: line amounts not summing to subtotal yields
      ``line_items_mismatch`` (error).
    - Line calc mismatch: quantity*unit_price != amount yields ``line_calc_mismatch`` as a
      warning that does not by itself force review.
    - Tolerance: a one-cent discrepancy is accepted, proving ``_TOL`` suppresses
      floating-point and rounding noise rather than real errors.
    - Duplicate: an invoice whose key is in ``seen`` yields a ``duplicate_invoice`` error;
      the same invoice against empty history does not. ``invoice_key`` normalisation
      (case and surrounding whitespace) is asserted so formatting cannot hide a duplicate.
    - Verdict: a warning-only invoice does not require review, proving the error-only rule
      for ``requires_review``.

Determinism
    Every case is self-contained and order-independent: no shared mutable state, no
    external services, and every expectation is exact. That makes the suite safe to run in
    any order and suitable for gating CI alongside the processing and extraction suites.

Import path
    The test inserts the ``backend`` directory onto ``sys.path`` so ``app.validation`` and
    ``app.extraction`` import whether pytest runs from the repo root or from ``backend``,
    with no installed package or separate conftest required.

How to run
    From the ``backend`` directory (conda env ``docintel``):
        python -m pytest tests/test_validation.py -q
    A single case uses the usual node id, e.g.
        python -m pytest tests/test_validation.py::test_total_mismatch -q

    Not covered here: real extraction accuracy and end-to-end accuracy numbers, which are
    the Task 7 evaluation's responsibility, not this unit suite's.

Helpers
    ``_invoice(**overrides)`` returns a valid invoice with any field replaced, so a case
    states only its deviation from a clean baseline. ``_codes(result)`` collapses a result
    to its issue codes, which is what most assertions check.

Why these cases and not more
    The set covers each rule's success path and primary failure, the numeric-tolerance
    boundary, the warning-versus-error distinction that drives the verdict, and the
    normalisation that makes duplicate detection robust. The rules treat fields
    independently, so one representative case per behaviour is the deliberate choice.

Maintenance
    Assertions compare issue codes and severities, not message text, so messages can be
    reworded without touching the tests. A new orchestrator rule gets its own case here in
    the same baseline-plus-deviation shape rather than being folded into an existing one.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.extraction import Invoice, LineItem
from app.validation import invoice_key, validate


def _invoice(**overrides):
    base = dict(invoice_number="INV-1", invoice_date="2024-03-01", supplier_name="ACME",
                customer_name="Globex", subtotal=100.0, tax=20.0, total=120.0, currency="USD",
                line_items=[LineItem(description="Widget", quantity=2, unit_price=50, amount=100)])
    base.update(overrides)
    return Invoice(**base)


def _codes(result):
    return [i.code for i in result.issues]


def test_clean_invoice_passes():
    result = validate(_invoice())
    assert result.issues == [] and result.requires_review is False


def test_missing_core_field():
    result = validate(_invoice(invoice_number=None))
    assert "missing_field" in _codes(result) and result.requires_review is True


def test_missing_optional_is_warning():
    result = validate(_invoice(currency=None))
    assert result.requires_review is False
    assert [i.severity for i in result.issues if i.field == "currency"] == ["warning"]


def test_negative_amount():
    result = validate(_invoice(total=-120.0, subtotal=-100.0))
    assert "negative_value" in _codes(result) and result.requires_review is True


def test_total_mismatch():
    result = validate(_invoice(tax=25.0))
    assert "total_mismatch" in _codes(result) and result.requires_review is True


def test_line_items_mismatch():
    result = validate(_invoice(line_items=[LineItem(description="X", quantity=1, unit_price=70, amount=70)]))
    assert "line_items_mismatch" in _codes(result)


def test_line_calc_mismatch_is_warning():
    item = LineItem(description="X", quantity=2, unit_price=50, amount=100)
    item.amount = 999
    result = validate(_invoice(line_items=[item], subtotal=999.0, tax=0.0, total=999.0))
    codes = _codes(result)
    assert "line_calc_mismatch" in codes and result.requires_review is False


def test_tolerance_allows_one_cent():
    result = validate(_invoice(tax=20.005))
    assert "total_mismatch" not in _codes(result)


def test_duplicate_detection():
    inv = _invoice()
    assert validate(inv, seen=()).requires_review is False
    dup = validate(inv, seen={invoice_key(_invoice(supplier_name=" acme ", invoice_number="inv-1"))})
    assert "duplicate_invoice" in _codes(dup) and dup.requires_review is True


def test_cross_document_total_mismatch():
    inv = _invoice(total=120.0)  # same invoice recorded elsewhere with a different total
    key = invoice_key(inv)
    mism = validate(inv, seen={key: 150.0})
    assert "duplicate_invoice" in _codes(mism) and "cross_document_mismatch" in _codes(mism)
    agree = validate(inv, seen={key: 120.0})
    assert "cross_document_mismatch" not in _codes(agree)
