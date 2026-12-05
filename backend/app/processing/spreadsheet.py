"""Spreadsheet processing strategy for CSV and multi-sheet Excel files (Task 1).

Purpose
    Parse structured tabular documents — ``.csv``, ``.xls``, and ``.xlsx`` — into both
    a machine-usable record form and a flat text form. Unlike PDFs and images, these
    files already contain structure (rows, columns, sheets), so the job here is not
    extraction but faithful parsing: preserve that structure for the downstream AI/
    validation stages while also emitting a plain-text rendering so the same keyword
    and semantic search that indexes PDFs and images can index spreadsheets too.

Why pandas
    pandas gives one uniform DataFrame abstraction over all three formats and selects
    the right reader engine underneath (``openpyxl`` for ``.xlsx``, ``xlrd`` for the
    legacy ``.xls`` binary format, and its own C parser for ``.csv``). That keeps this
    strategy tiny and format-agnostic, and it handles the messy realities of real
    spreadsheets — quoted fields, embedded newlines, mixed types — without bespoke code.

Format dispatch
    CSV is a single logical table, so it is read with ``read_csv`` and wrapped in a
    one-entry mapping under the conventional name ``Sheet1`` so the rest of the
    function can treat CSV and Excel identically. Excel workbooks are read with
    ``read_excel(sheet_name=None)``, which, per the pandas IO contract, returns an
    ordered dict of ``{sheet_name: DataFrame}`` covering every sheet in the workbook —
    this is what satisfies the Task 1 "multiple sheets" requirement.

Per-sheet normalisation
    Each sheet's DataFrame is processed identically:
      - ``fillna("")`` replaces pandas' NaN sentinels (empty cells) with empty strings.
        This matters for two reasons: NaN is not JSON-serialisable, and a blank cell
        should read as "no value", not as the float ``nan`` that would otherwise
        propagate into extracted records and search text.
      - ``to_dict(orient="records")`` produces one plain dict per row keyed by column
        header — the natural shape for invoice line items and the easiest for the AI
        extraction and validation layers to consume.
      - ``to_csv(index=False)`` renders the sheet back to CSV text (without the noisy
        integer row index) so the content is searchable as free text.

Return contract
    Returns the shared strategy dict the router expects:
      - ``text``     : every sheet rendered to CSV, each prefixed with a ``# <sheet>``
                       heading and joined by blank lines, so search hits can be traced
                       back to a sheet.
      - ``pages``    : one entry per sheet — ``{"page": n, "sheet": name,
                       "rows": <row count>, "records": [...]}`` — reusing the ``page``
                       key so spreadsheets share the uniform per-unit shape that PDFs
                       and images produce, with sheets as the unit.
      - ``metadata`` : ``sheet_count`` and the ordered ``sheet_names`` list.

Failure modes
    A corrupt or truncated workbook (a broken ZIP container for ``.xlsx``, a malformed
    OLE stream for ``.xls``), a CSV with an undecodable byte, or an empty file all raise
    inside the pandas reader. As with the other strategies these are not caught here:
    the router isolates them into a ``failed`` result so a single bad spreadsheet never
    aborts the batch. Letting the exception surface — rather than returning a half-read
    frame — keeps a partially corrupt file from being silently reported as clean.

Boundaries and concurrency
    The function is pure with respect to module state (it reads no globals and mutates
    nothing shared) and does only local file reads, so it is safe to run inside
    concurrent background workers. It emits records and text only; it performs no field
    extraction, validation, or persistence — those are the responsibility of later
    layers that consume this output.

Header and type assumptions
    pandas treats the first row of each table as the header, which matches the common
    invoice/line-item layout the Task 1 scenario describes; files with no header or with
    banner rows above the table are read literally and are left for the AI-extraction
    layer to interpret rather than second-guessed here. Numeric columns keep their parsed
    numeric type in ``records`` (so ``2`` stays an int, not the string "2"), which lets
    the validation layer do arithmetic on line items without re-parsing.
"""
import os

import pandas as pd


def extract_spreadsheet(path):
    if os.path.splitext(path)[1].lower() == ".csv":
        frames = {"Sheet1": pd.read_csv(path)}
    else:
        frames = pd.read_excel(path, sheet_name=None)
    pages, texts = [], []
    for index, (name, frame) in enumerate(frames.items()):
        clean = frame.fillna("")
        pages.append({"page": index + 1, "sheet": name, "rows": len(clean), "records": clean.to_dict(orient="records")})
        texts.append(f"# {name}\n{clean.to_csv(index=False)}")
    return {
        "text": "\n\n".join(texts),
        "pages": pages,
        "metadata": {"sheet_count": len(pages), "sheet_names": list(frames)},
    }
