"""Typed result schema for AI invoice extraction (Task 2).

Role
    Defines the structured shape every extraction produces: the ``Invoice`` model and
    its nested ``LineItem``. This is the single source of truth for what an extracted
    invoice looks like, shared by the extractor that fills it, the validation layer that
    checks it, the database layer that stores it, and the API that serialises it.

"Never invent a value" as a type rule
    The Task 2 brief forbids fabricating data for fields that are missing or uncertain.
    That rule is encoded in the types rather than left to prose: every scalar field is
    ``Optional[...] = None``, so an absent field deserialises to ``None`` instead of a
    guessed default, and ``line_items`` defaults to an empty list. A caller can therefore
    distinguish "the model could not find a value" (``None``) from "the value is zero"
    (``0.0``) — a distinction the validation layer depends on.

Numeric coercion (``_to_number``)
    Real invoices render money as text: ``"$1,234.56"``, ``"1.234,00"`` locale aside,
    ``"N/A"``, or a blank cell. A ``mode="before"`` validator runs on every numeric field
    and normalises such inputs: it strips currency symbols, thousands separators, and
    whitespace and parses the remainder as a float; anything it cannot parse becomes
    ``None`` rather than raising or coercing to a misleading zero. This keeps a messy but
    honest model response from either crashing extraction or inventing a number, which is
    exactly the behaviour the "handle uncertain information" requirement calls for.

Extra-field tolerance
    ``model_config = ConfigDict(extra="ignore")`` discards any keys the model emits that
    are not part of the schema. Language models occasionally add commentary keys or
    duplicate fields; ignoring them keeps validation robust without widening the contract.

Field reference
    - ``invoice_number`` : supplier's invoice identifier, as printed.
    - ``invoice_date``   : kept as a string so the model can return it in ISO 8601 when
                           determinable without this layer forcing a parse it cannot verify.
    - ``supplier_name`` / ``customer_name`` : the two parties.
    - ``subtotal`` / ``tax`` / ``total``    : monetary amounts, coerced as above.
    - ``currency``       : ISO 4217 code when identifiable, else ``None``.
    - ``line_items``     : zero or more ``LineItem`` rows, each with ``description``,
                           ``quantity``, ``unit_price`` and ``amount`` (all optional).

Why strings for dates and currency
    Dates and currency codes are deliberately typed as plain optional strings. The
    extractor's job is faithful capture, not normalisation; coercing a date to a
    ``date`` object here would force a parse that could silently drop an ambiguous value
    ("03/04/2024") or raise on a partial one. Normalisation and cross-field reconciliation
    belong to the validation stage, which can flag rather than discard.

Serialisation
    Being plain Pydantic v2 models, instances expose ``model_dump()`` /
    ``model_dump_json()`` for API responses and persistence, and ``model_validate`` /
    ``model_validate_json`` for reconstructing from stored or model-returned JSON. No
    custom serialisers are needed because every field is a JSON-native scalar or list.

Validation ordering
    The ``mode="before"`` numeric validators run on the raw model output prior to
    Pydantic's own type validation, so a value like ``"$1,234.56"`` is cleaned to a float
    before the ``Optional[float]`` check sees it; a value the cleaner rejects becomes
    ``None`` and passes the optional check rather than raising. String fields take the
    model's text verbatim, trusting the prompt's instruction to emit ``null`` when absent.

Relationship to the validation layer
    This schema captures values; it does not judge them. It will hold a ``total`` that does
    not equal ``subtotal + tax`` or a duplicate ``invoice_number`` — detecting those is the
    validation layer's job, so extraction and validation evolve independently and the same
    ``Invoice`` instance flows through both without transformation.

Boundaries
    This module is pure data definition: no I/O, no network, no Groq or pandas imports,
    and no knowledge of how the values are obtained. It is trivially importable and
    testable on its own, which keeps the extractor and validator decoupled from each other.
"""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, field_validator


def _to_number(value):
    if value is None or isinstance(value, (int, float)):
        return float(value) if isinstance(value, (int, float)) else None
    cleaned = str(value).strip().replace(",", "").lstrip("$€£").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


class LineItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None

    @field_validator("quantity", "unit_price", "amount", mode="before")
    @classmethod
    def _coerce(cls, value):
        return _to_number(value)


class Invoice(BaseModel):
    model_config = ConfigDict(extra="ignore")
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: List[LineItem] = []

    @field_validator("subtotal", "tax", "total", mode="before")
    @classmethod
    def _coerce(cls, value):
        return _to_number(value)
