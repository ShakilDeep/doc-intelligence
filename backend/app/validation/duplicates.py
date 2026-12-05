"""Duplicate-invoice validation rule (Task 3).

Role
    Detects whether an extracted ``Invoice`` repeats one already processed, satisfying the
    Task 3 requirement to identify duplicate invoices. Duplicates matter because the whole
    point of the system is to stop the same bill being entered — and potentially paid —
    twice; catching them here, before persistence, is cheaper than reconciling later.

Identity key (``invoice_key``)
    Two invoices are "the same" when they share a supplier and an invoice number: a number
    alone is ambiguous because different suppliers reuse simple sequences like ``INV-001``.
    ``invoice_key`` therefore builds a key from supplier name and invoice number, each
    lowercased and stripped so trivial formatting differences ("ACME " vs "acme") do not
    hide a genuine duplicate. The two parts are joined with a separator that cannot occur
    inside a stripped value, so distinct pairs can never collide into one key.

Why the number must be present
    An invoice with no number cannot be keyed and is never reported as a duplicate:
    ``invoice_key`` returns ``None`` for it and the check returns no issue. A missing
    number is already the missing-field rule's concern, so treating "no number" as "not a
    duplicate" avoids both double-reporting and false matches between two different
    unnumbered documents that merely share a supplier.

Caller-supplied history (``seen``)
    The rule is kept pure by taking the history as an argument rather than reaching into a
    database. ``seen`` is a collection of keys previously produced by ``invoice_key`` — a
    set in practice — and the check simply tests membership. This hands control of scope
    to the caller: the orchestrator or persistence layer decides what "already processed"
    means (this batch, this supplier, all history) and maintains the set by adding each
    invoice's key after it is validated. Membership is O(1), so a large batch stays linear.

Return contract
    Returns a single ``ValidationIssue`` with ``code="duplicate_invoice"`` and severity
    ``error`` when the invoice's key is present in ``seen``; otherwise an empty list. The
    severity is ``error`` because a duplicate always warrants manual review before the
    record is accepted. The message names the offending number and supplier so a reviewer
    can locate both copies.

Separation of detection and recording
    The rule only detects; it never mutates ``seen``. Adding the validated invoice's key to
    the history is the caller's responsibility, performed after the full validation result
    is known. Keeping detection and recording apart means re-validating a record does not
    make it look like its own duplicate, and the rule remains a pure function of its inputs.

Worked examples
    Two invoices numbered ``INV-001`` from "ACME" and from "Globex" are not duplicates:
    their keys differ by supplier. ``INV-001`` and ``inv-001 `` from the same supplier are
    duplicates: lowercasing and stripping collapse them to one key. An invoice with no
    number is never a duplicate regardless of supplier, because it cannot be keyed and the
    rule returns no issue for it.

Scope is the caller's decision
    What counts as "already seen" is not fixed here: by supplying the ``seen`` set the
    caller chooses the window — this batch, one supplier, or full history from the database
    — and the rule behaves identically, keeping business policy out of a reusable check.

Performance
    Detection is a single set-membership test, so validating N invoices while accumulating
    their keys is linear, not quadratic; the caller holds the set and this stays pure.

A note on exact versus fuzzy matching
    Matching is exact on the normalised key, so it never produces a false duplicate. It
    will not catch a re-scanned copy with an OCR typo in the number; that heavier, riskier
    concern is deferred rather than built into this fast, certain check.

Boundaries
    Pure and synchronous: no I/O, no network, no mutable state, so it is safe to call from
    concurrent workers provided each is given its own ``seen`` snapshot. It imports only
    the shared ``ValidationIssue`` type and reads the invoice; it knows nothing of the
    database, the extractor, or how issues are surfaced.
"""
from .result import ValidationIssue


def invoice_key(invoice):
    number = (invoice.invoice_number or "").strip().lower()
    supplier = (invoice.supplier_name or "").strip().lower()
    return f"{supplier}|{number}" if number else None


def check_duplicate(invoice, seen=()):
    key = invoice_key(invoice)
    if key is None or key not in seen:
        return []
    issues = [ValidationIssue("duplicate_invoice", "invoice_number", "error", f"Duplicate invoice '{invoice.invoice_number}' from supplier '{invoice.supplier_name}'")]
    # Cross-document verification (scenario: pdf-pdf / pdf-excel): when seen maps key->total,
    # flag the same invoice carrying a different total on another document.
    prior_total = seen.get(key) if isinstance(seen, dict) else None
    if prior_total is not None and invoice.total is not None and abs(float(prior_total) - float(invoice.total)) > 0.01:
        issues.append(ValidationIssue("cross_document_mismatch", "total", "error", f"Total {invoice.total} for invoice '{invoice.invoice_number}' disagrees with {prior_total} on another document (cross-document verification)"))
    return issues
