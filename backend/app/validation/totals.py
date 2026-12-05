"""Numeric-value and arithmetic-consistency validation rules (Task 3).

Role
    Checks that the monetary figures on an extracted ``Invoice`` are individually
    plausible and mutually consistent. It covers two of the Task 3 requirements at once:
    identifying incorrect numeric values, and detecting inconsistencies between subtotal,
    tax, line items and the total amount — the arithmetic a human would otherwise verify
    by hand.

Incorrect-value check (``_negatives``)
    Invoice money is non-negative: a negative subtotal, tax, total, or line amount is
    almost always an extraction or data error rather than a real credit note in this
    context, so each is reported as an ``error``. Only present values are examined; a
    ``None`` amount is the missing-field rule's concern, not this one, which keeps the two
    rules from double-reporting the same gap.

Consistency checks (``_consistency``)
    Three relationships are verified, each only when all the values it needs are present,
    so a partially extracted invoice is never penalised for arithmetic it cannot support:
      - subtotal + tax == total. The headline invoice identity; a mismatch is an
        ``error`` because it means the stated amount owed does not add up.
      - sum(line item amounts) == subtotal. Ties the detail lines to the summary; a
        mismatch is an ``error`` since the breakdown does not support the subtotal.
      - quantity * unit_price == amount, per line. A within-line cross-check; a mismatch
        is a ``warning`` rather than an error because a single drifting line (a rounding
        or a discount the model did not capture) should be surfaced for review without, on
        its own, condemning the whole record.

Floating-point tolerance
    Amounts are floats, so exact equality would raise false alarms from representation
    error and legitimate half-cent rounding. Every comparison therefore allows an absolute
    tolerance ``_TOL`` of one cent (0.01): a difference within that is treated as equal.
    This is the pragmatic threshold for money rendered to two decimal places; a stricter
    or configurable tolerance can replace the constant if a currency with more decimals is
    encountered.

Message content
    Each issue's message states the actual numbers involved — the computed sum and the
    stated value — so a reviewer sees immediately why it fired and by how much, without
    reopening the source document. The computed figures are rounded to two decimals in the
    text only, never in the comparison, so display is clean while the check stays exact.

Return contract
    ``check_totals`` concatenates the two internal checks and returns a list of
    ``ValidationIssue`` (codes ``negative_value``, ``total_mismatch``,
    ``line_items_mismatch``, ``line_calc_mismatch``). A fully consistent invoice yields an
    empty list. The rule reads only schema-guaranteed attributes and never raises.

Worked example
    For subtotal 100, tax 20, total 120 with two lines of 60 and 40, all three checks
    pass and no issue is raised. Change the tax to 25 and ``total_mismatch`` fires because
    100 + 25 != 120. Change a line to 50 and ``line_items_mismatch`` fires because the
    lines now sum to 90, not 100. Each check is independent, so a badly mis-keyed invoice
    can legitimately raise several issues at once, giving the reviewer the full picture.

Why negatives are errors, not warnings
    A negative subtotal, tax, total, or line amount signals a misread digit or sign error
    far more often than a genuine credit, so it is an error that demands review. A
    deployment needing credit notes would relax this rule specifically, not the whole check.

Checks run only when inputs are present
    Each consistency check guards on its operands being non-``None`` first, so a partially
    extracted invoice is reported as missing fields by the sibling rule and is not also
    accused of failing arithmetic it never had the inputs to satisfy.

Boundaries
    Pure and synchronous: no I/O, no network, no state beyond the tolerance constant, so
    it is safe to call from concurrent workers. It imports only the shared
    ``ValidationIssue`` type; detecting presence and duplication belongs to the sibling
    rules, and persisting or displaying the issues belongs to layers above.
"""
from .result import ValidationIssue

_TOL = 0.01


def _negatives(invoice):
    issues = []
    for name in ("subtotal", "tax", "total"):
        value = getattr(invoice, name)
        if value is not None and value < 0:
            issues.append(ValidationIssue("negative_value", name, "error", f"'{name}' is negative: {value}"))
    for index, item in enumerate(invoice.line_items):
        if item.amount is not None and item.amount < 0:
            issues.append(ValidationIssue("negative_value", f"line_items[{index}].amount", "error", f"Line {index + 1} amount is negative: {item.amount}"))
    return issues


def _consistency(invoice):
    issues = []
    sub, tax, total = invoice.subtotal, invoice.tax, invoice.total
    if None not in (sub, tax, total) and abs(sub + tax - total) > _TOL:
        issues.append(ValidationIssue("total_mismatch", "total", "error", f"subtotal ({sub}) + tax ({tax}) = {round(sub + tax, 2)} does not equal total ({total})"))
    amounts = [i.amount for i in invoice.line_items if i.amount is not None]
    if amounts and sub is not None and abs(sum(amounts) - sub) > _TOL:
        issues.append(ValidationIssue("line_items_mismatch", "subtotal", "error", f"line items sum ({round(sum(amounts), 2)}) does not equal subtotal ({sub})"))
    for index, item in enumerate(invoice.line_items):
        if None not in (item.quantity, item.unit_price, item.amount) and abs(item.quantity * item.unit_price - item.amount) > _TOL:
            issues.append(ValidationIssue("line_calc_mismatch", f"line_items[{index}].amount", "warning", f"Line {index + 1}: quantity*unit_price ({round(item.quantity * item.unit_price, 2)}) != amount ({item.amount})"))
    return issues


def check_totals(invoice):
    return _negatives(invoice) + _consistency(invoice)
