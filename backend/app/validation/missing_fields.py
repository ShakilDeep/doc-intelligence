"""Missing-field validation rule (Task 3).

Role
    Answers one question for an extracted ``Invoice``: which expected fields have no
    value? It is the first rule the orchestrator runs, because a later rule cannot
    sensibly check arithmetic on a total that was never captured. It reports what is
    absent; it does not attempt to fill, guess, or repair — consistent with the Task 2
    rule that missing information stays missing rather than being invented.

Core versus optional fields
    Not every absent field is equally serious, so the rule splits the invoice's fields
    into two tiers. The core tier — ``invoice_number``, ``invoice_date``,
    ``supplier_name`` and ``total`` — identifies the document and states what is owed; a
    record missing any of these cannot be trusted or matched and is flagged as an
    ``error``, which forces manual review. The optional tier — ``customer_name``,
    ``subtotal``, ``tax`` and ``currency`` — is valuable but not identity-critical, so its
    absence is a ``warning`` that is surfaced without, on its own, demanding review.

What counts as missing
    ``_is_missing`` treats both ``None`` and a blank or whitespace-only string as absent.
    The extractor already maps anything it could not read to ``None``; the extra
    whitespace check defends against a model that returns an empty or spaces-only string,
    so a field that looks present but carries no usable value is still caught. Numeric
    zero is deliberately not treated as missing — a genuine zero tax or total is a real,
    if unusual, value and is left for the numeric and consistency rules to judge.

Why the field tiers are explicit
    The two tuples name the fields directly rather than deriving them from the model, so
    the policy of what matters for an invoice is readable in one place and changing it is
    a one-line edit. It also keeps this rule independent of the schema's internal field
    order and of any future non-invoice fields the model might gain.

Return contract
    Returns a list of ``ValidationIssue`` with ``code="missing_field"``, one per absent
    field, each naming the field and carrying the tier-appropriate severity. A fully
    populated invoice yields an empty list. The rule never raises: it only ever reads
    attributes that the ``Invoice`` schema guarantees exist.

Relationship to the other rules
    This rule decides presence; the totals rule decides whether present numbers are
    internally consistent; the duplicate rule decides whether the invoice has been seen
    before. The orchestrator runs all three and combines their issues, so each rule stays
    small and single-purpose and can be tested in isolation against a hand-built invoice.

Worked examples
    An invoice with every field populated yields an empty list. One missing its
    ``invoice_number`` yields a single error for that field and nothing else. One missing
    both ``currency`` and ``customer_name`` yields two warnings and no error, so it is
    surfaced but not forced into review by this rule alone. The findings are independent:
    each absent field contributes exactly one issue, so a reviewer sees a complete list
    rather than only the first gap encountered.

Why zero and empty collections are not "missing"
    Only ``None`` and blank strings count as absent. A numeric zero is a real value and is
    left to the numeric rule, and an empty ``line_items`` list is a structural fact (a
    header-only or summary-only document) rather than a missing scalar field, so this rule
    does not flag it; whether empty lines are acceptable is the totals rule's concern.

Interaction with extraction
    The extractor guarantees every field exists on the ``Invoice`` and sets unknowns to
    ``None``; this rule depends on that guarantee, which is why it can use plain attribute
    access without defensive ``getattr`` defaults. The two layers together implement the
    "never invent" contract: extraction refuses to fabricate, and this rule makes the
    resulting gaps explicit and reviewable rather than letting them pass silently.

Boundaries
    Pure and synchronous: no I/O, no network, no persistence, and no state beyond the two
    field tuples, so it is safe to call from concurrent workers. It imports only the
    shared ``ValidationIssue`` type and reads the invoice; it knows nothing of how the
    invoice was produced or how its issues will be stored or displayed.
"""
from .result import ValidationIssue

_CORE = ("invoice_number", "invoice_date", "supplier_name", "total")
_OPTIONAL = ("customer_name", "subtotal", "tax", "currency")


def _is_missing(value):
    return value is None or (isinstance(value, str) and not value.strip())


def check_missing(invoice):
    issues = []
    for name in _CORE:
        if _is_missing(getattr(invoice, name)):
            issues.append(ValidationIssue("missing_field", name, "error", f"Required field '{name}' is missing"))
    for name in _OPTIONAL:
        if _is_missing(getattr(invoice, name)):
            issues.append(ValidationIssue("missing_field", name, "warning", f"Optional field '{name}' is missing"))
    return issues
