"""Offline test suite for the Task 2 AI information-extraction layer.

Scope
    Verifies that ``app.extraction`` turns a model's JSON reply into a validated
    ``Invoice`` with the right types, that the no-invention contract holds, that messy
    monetary text is coerced sanely, and that empty input never reaches the model. It
    exercises the schema coercion directly and the extractor end to end.

No network, no key
    The extractor's only external dependency is the Groq client built in
    ``extractor._client``. Every test that would reach it monkeypatches ``_client`` with
    a fake whose ``chat.completions.create`` returns a canned JSON string, so the suite
    runs with no ``GROQ_API_KEY``, no ``groq`` package, and no network. The fake mirrors
    only the surface the extractor touches — ``choices[0].message.content`` — which keeps
    the test independent of the SDK's internals.

What each test asserts
    - Full reply: a complete JSON object parses into an ``Invoice`` with correct scalar
      types and a populated ``line_items`` list of ``LineItem`` objects.
    - Missing fields: a partial JSON object leaves the absent fields as ``None`` rather
      than a fabricated default, proving the optional-with-None schema contract.
    - Numeric coercion: ``"$1,234.56"`` becomes ``1234.56`` and ``"N/A"`` becomes
      ``None``, proving the ``_to_number`` validator strips symbols and separators and
      refuses to invent a number it cannot parse.
    - Extra keys: a hallucinated key in the reply is ignored, proving ``extra="ignore"``.
    - Empty input: ``extract_invoice("")`` and whitespace return an all-``None``
      ``Invoice`` and never call the model, proving the short-circuit that makes "no
      content" impossible to turn into data. A fake that raises if called backs this.

Fixtures
    A small factory installs the fake client with a chosen reply body; the model-facing
    JSON is written inline per test so each case reads as a self-contained contract. No
    file or network fixtures are needed because extraction operates purely on strings.

Import path
    The test inserts the ``backend`` directory onto ``sys.path`` so ``app.extraction`` is
    importable whether pytest runs from the repo root or from ``backend``, with no
    installed package or separate conftest required.

Determinism
    Every case is self-contained: the model reply is a literal, the fake client is
    installed per test, and no case depends on another's state or on any external service.
    That makes the suite order-independent and repeatable, which is what lets it gate CI
    and stand behind the numbers the Task 7 evaluation reports separately.

How to run
    From the ``backend`` directory (conda env ``docintel``):
        python -m pytest tests/test_extraction.py -q
    A single case uses the usual node id, for example:
        python -m pytest tests/test_extraction.py::test_numeric_coercion -q
    No ``GROQ_API_KEY`` and no network are required because the client is faked.

Why fake the client, not the HTTP layer
    The fake replaces ``extractor._client`` so the test exercises the real request-building
    and the real Pydantic validation while only the network boundary is stubbed. Faking at
    this seam keeps the tests independent of the Groq SDK's internals and of the wire
    format, so an SDK upgrade cannot silently break them for the wrong reason.

Not covered here
    Real extraction accuracy against real documents is out of scope for unit tests and is
    measured instead by the Task 7 evaluation, which runs the live Groq model over a
    labelled dataset and reports field-level accuracy. Prompt wording is treated as policy
    and asserted only indirectly through the parsed result, so it can be tuned without
    breaking these tests. Cross-field arithmetic and duplicate detection belong to the
    validation layer and are tested there, not here.

Maintenance
    The fake mirrors only ``choices[0].message.content``, so an SDK change to unrelated
    response fields cannot break these tests; if the extractor's seam moves, update the
    single ``_install`` helper rather than each case.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.extraction import Invoice, LineItem, extract_invoice
from app.extraction import extractor


class _Reply:
    def __init__(self, content):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})})]


def _install(monkeypatch, content, *, expect_call=True):
    def fake_create(**kwargs):
        return _Reply(content)
    client = type("Client", (), {"chat": type("Chat", (), {"completions": type("Comp", (), {"create": staticmethod(fake_create)})})})
    monkeypatch.setattr(extractor, "_client", lambda: client)


def test_full_reply(monkeypatch):
    _install(monkeypatch, '{"invoice_number":"INV-1","invoice_date":"2024-03-01",'
             '"supplier_name":"ACME","customer_name":"Globex","subtotal":100,"tax":20,'
             '"total":120,"currency":"USD","line_items":[{"description":"Widget",'
             '"quantity":2,"unit_price":50,"amount":100}]}')
    inv = extract_invoice("some text")
    assert isinstance(inv, Invoice) and inv.invoice_number == "INV-1" and inv.total == 120.0
    assert inv.currency == "USD" and len(inv.line_items) == 1
    assert isinstance(inv.line_items[0], LineItem) and inv.line_items[0].amount == 100.0


def test_missing_fields_stay_none(monkeypatch):
    _install(monkeypatch, '{"invoice_number":"INV-2","total":50}')
    inv = extract_invoice("text")
    assert inv.invoice_number == "INV-2" and inv.total == 50.0
    assert inv.supplier_name is None and inv.tax is None and inv.line_items == []


def test_numeric_coercion(monkeypatch):
    _install(monkeypatch, '{"subtotal":"$1,234.56","tax":"N/A","total":"1234.56"}')
    inv = extract_invoice("text")
    assert inv.subtotal == 1234.56 and inv.tax is None and inv.total == 1234.56


def test_extra_keys_ignored(monkeypatch):
    _install(monkeypatch, '{"invoice_number":"INV-3","confidence":"high","notes":"guess"}')
    inv = extract_invoice("text")
    assert inv.invoice_number == "INV-3" and not hasattr(inv, "confidence")


def test_empty_input_skips_model(monkeypatch):
    def boom():
        raise AssertionError("model should not be called for empty input")
    monkeypatch.setattr(extractor, "_client", boom)
    for text in ["", "   \n\t"]:
        inv = extract_invoice(text)
        assert inv == Invoice()
