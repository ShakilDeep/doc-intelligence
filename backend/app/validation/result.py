"""Shared result types for the data-validation layer (Task 3).

Role
    Defines the two plain data structures every validation rule and the orchestrator
    speak in: ``ValidationIssue`` (one problem found in one invoice) and
    ``ValidationResult`` (all issues for one invoice plus the manual-review verdict).
    Isolating them here lets the rule modules and the orchestrator depend on the shapes
    without depending on each other, which keeps the import graph acyclic: rules import
    this module, the package facade imports this module and the rules, and nothing imports
    the facade back.

Why a dedicated issue object rather than strings
    A validation finding needs to be machine-actionable, not just human-readable. The API
    and frontend have to group issues by field, filter by severity, and drive the
    "requires manual review" banner; a free-text message cannot support that. Each
    ``ValidationIssue`` therefore carries a stable ``code`` for programmatic handling, the
    ``field`` it concerns for UI anchoring, a ``severity`` that decides review, and a
    human ``message`` for display. The message is derived data; the first three are the
    contract downstream code relies on.

ValidationIssue fields
    - ``code``     : stable machine identifier for the rule that fired, e.g.
                     ``missing_field``, ``negative_value``, ``total_mismatch``,
                     ``line_items_mismatch``, ``line_calc_mismatch``, ``duplicate_invoice``.
    - ``field``    : the invoice field or path the issue is about, e.g. ``total`` or
                     ``line_items[2].amount``; used to anchor the issue in the UI.
    - ``severity`` : ``error`` or ``warning`` (see below).
    - ``message``  : a human-readable explanation, safe to show directly to a reviewer.

Severity and the review verdict
    Two levels only, deliberately. ``error`` marks a problem that makes the record
    untrustworthy — a missing core field, a negative amount, a duplicate, or an arithmetic
    inconsistency between subtotal, tax, line items and total. ``warning`` marks something
    worth surfacing that does not by itself invalidate the record, such as a missing
    optional field or a single line whose quantity times unit price drifts from its stated
    amount. ``ValidationResult.requires_review`` is ``True`` exactly when at least one
    ``error`` is present, which is how the orchestrator answers the Task 3 requirement to
    flag records requiring manual review.

ValidationResult fields
    - ``issues``          : the full list of ``ValidationIssue`` for one invoice, in the
                            order the rules ran (missing fields, then totals, then
                            duplicates); an empty list means the invoice passed cleanly.
    - ``requires_review`` : the boolean manual-review flag described above.

Serialisation and storage
    Both are plain dataclasses, so ``dataclasses.asdict`` renders a result to a JSON-ready
    structure for the API response and for the ``validation_errors`` the database stores
    per document. No custom serialiser is needed because every field is a string, a bool,
    or a list of string-keyed records.

Ordering and grouping
    Issues are returned in the order the orchestrator runs its rules — missing fields,
    then numeric and consistency, then duplication — and within a rule in field order.
    Callers that group by ``field`` or ``severity`` for display therefore get a stable,
    predictable sequence rather than one that shifts between runs.

Equality and testing
    Being dataclasses, instances compare equal field-by-field, so the test suite asserts
    exact expected findings instead of substring-matching on messages.

Extending the model
    A new severity or richer issue (e.g. a suggested correction) is an additive dataclass
    change, available everywhere at once because every rule funnels through these types.

Boundaries
    This module holds data only: no rule logic, no I/O, no imports beyond the standard
    library, and no knowledge of invoices or how issues are found. That makes it trivially
    importable and keeps the rule modules and the orchestrator free to evolve their logic
    without ever changing the shared contract defined here.
"""
from dataclasses import dataclass


@dataclass
class ValidationIssue:
    code: str
    field: str
    severity: str
    message: str


@dataclass
class ValidationResult:
    issues: list
    requires_review: bool
