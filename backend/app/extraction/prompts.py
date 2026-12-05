"""Prompt definitions for AI invoice extraction (Task 2).

Role
    Holds the exact instructions sent to the language model, separated from the calling
    code in ``extractor.py``. Keeping prompts in their own module serves three ends: the
    extractor stays a thin, testable transport; prompt wording can be reviewed and tuned
    without touching control flow; and the text is in one place to satisfy deliverable 9,
    which requires disclosing the AI prompts used.

The anti-fabrication contract
    The central requirement of Task 2 is that missing or uncertain values are never
    invented. ``SYSTEM`` states this as the model's primary rule: emit ``null`` for any
    field that is absent, illegible, or genuinely ambiguous, and never guess, infer, or
    carry a value over from a similar document. This is reinforced structurally by the
    schema (every field optional, defaulting to ``None``), so a model that obeys the
    prompt and a model that simply omits a field both resolve to the same honest ``null``.

Why JSON-object mode, not free text
    The extractor requests ``response_format={"type": "json_object"}``; per the Groq API,
    a model in that mode still needs an explicit instruction to produce JSON, which
    ``SYSTEM`` provides. The prompt pins the exact key names and nesting so the returned
    object validates cleanly against the ``Invoice`` schema with no post-hoc key mapping.
    Using JSON-object mode plus schema validation (rather than strict ``json_schema``
    structured outputs) keeps the extractor portable across the available Groq models,
    whose strict-schema support varies; Pydantic supplies the type guarantees instead.

Normalisation guidance
    The prompt asks for dates in ISO 8601 (``YYYY-MM-DD``) and currency as an ISO 4217
    code when these can be determined without guessing, and for amounts as plain numbers.
    It explicitly permits returning the value as printed when a confident normalisation is
    not possible, pushing reconciliation to the validation stage rather than forcing a
    lossy transform here. Line items are requested as an array, one object per row, so a
    multi-line invoice round-trips into ``Invoice.line_items`` without flattening.

Field inventory conveyed to the model
    invoice_number, invoice_date, supplier_name, customer_name, subtotal, tax, total,
    currency, and line_items (each with description, quantity, unit_price, amount). The
    inventory is stated once in ``SYSTEM`` so the user message can carry only the document
    text, keeping per-request tokens down on large multi-page documents.

Public surface
    - ``SYSTEM`` : the system-role instruction string (the extraction contract).
    - ``build_user(text) -> str`` : wraps the raw extracted document text in a minimal
      user-role instruction. It is a function, not a constant, so the (potentially large)
      document body is injected per call and the static contract is never duplicated.

Expected output shape
    A conforming reply is a single JSON object keyed exactly as the schema: the nine
    fields, with ``line_items`` an array of {description, quantity, unit_price, amount}.
    Any unsupported field is ``null`` and ``line_items`` is ``[]`` when there are none, so
    the reply maps onto ``Invoice`` with no renaming and the schema coercion absorbs
    numbers that arrive as strings.

Token economy on large inputs
    Only ``SYSTEM`` carries the field inventory and rules; ``build_user`` adds a single
    short instruction line in front of the document body. For a long multi-page document
    this keeps the fixed prompt overhead constant and the per-request cost dominated by
    the document itself, which matters when the Task 7 evaluation runs the model over a
    whole labelled dataset.

Maintenance
    Because the wording lives here and nowhere else, tuning the contract — tightening the
    null rule, adding a field, adjusting date handling — is a single-file change that the
    extractor picks up unchanged, and each revision is a clean diff for the disclosure.

Boundaries
    This module is pure text: no imports beyond typing, no I/O, no model calls, no state.
    It encodes policy (what to extract and how to behave) while ``extractor.py`` owns
    mechanism (how to call the model and validate the reply), keeping the two concerns
    independently reviewable and the prompt wording trivial to diff over time.
"""
SYSTEM = (
    "You are an invoice data extraction engine. Read the document text and return a "
    "single JSON object with exactly these keys: invoice_number, invoice_date, "
    "supplier_name, customer_name, subtotal, tax, total, currency, line_items.\n"
    "line_items is an array of objects, each with: description, quantity, unit_price, "
    "amount.\n"
    "Rules:\n"
    "- Output ONLY the JSON object, no prose, no markdown fences.\n"
    "- If a value is missing, illegible, or uncertain, use null. Never guess or invent "
    "a value, and never copy a value from an unrelated field.\n"
    "- Use ISO 8601 (YYYY-MM-DD) for invoice_date when it can be determined without "
    "guessing; otherwise return it as printed or null.\n"
    "- Use an ISO 4217 code (e.g. USD, EUR, GBP) for currency when identifiable, else "
    "null.\n"
    "- Amounts must be plain numbers without currency symbols or thousands separators.\n"
    "- Include every line item you find; if there are none, use an empty array."
)


def build_user(text):
    return f"Extract the invoice fields from the document text below.\n\n{text}"
