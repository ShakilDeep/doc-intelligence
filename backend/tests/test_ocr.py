"""OCR engine-selection and fallback (Task 1 reliability).

Verifies ``ocr_image`` routing without any network: ``_llm_ocr`` and ``_local_ocr`` are
stubbed, and ``_ENGINE`` is set per case, so each branch of the auto/local/llm policy is
asserted deterministically. This is the logic that keeps scanned-page processing alive when
the vision API is rate-limited, keyless, or quota-exhausted.
"""
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_ocr.db")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.processing.ocr as ocr


def _boom(*a, **k):
    raise RuntimeError("api down")


def test_auto_prefers_llm(monkeypatch):
    monkeypatch.setattr(ocr, "_ENGINE", "auto")
    monkeypatch.setattr(ocr, "_llm_ocr", lambda data, mime: "LLM")
    monkeypatch.setattr(ocr, "_local_ocr", lambda data: "LOCAL")
    assert ocr.ocr_image(b"x") == "LLM"


def test_auto_falls_back_to_local(monkeypatch):
    monkeypatch.setattr(ocr, "_ENGINE", "auto")
    monkeypatch.setattr(ocr, "_llm_ocr", _boom)
    monkeypatch.setattr(ocr, "_local_ocr", lambda data: "LOCAL")
    assert ocr.ocr_image(b"x") == "LOCAL"


def test_local_only_skips_llm(monkeypatch):
    monkeypatch.setattr(ocr, "_ENGINE", "local")
    monkeypatch.setattr(ocr, "_llm_ocr", _boom)  # must not be called
    monkeypatch.setattr(ocr, "_local_ocr", lambda data: "LOCAL")
    assert ocr.ocr_image(b"x") == "LOCAL"


def test_llm_only_raises(monkeypatch):
    monkeypatch.setattr(ocr, "_ENGINE", "llm")
    monkeypatch.setattr(ocr, "_llm_ocr", _boom)
    with pytest.raises(RuntimeError):
        ocr.ocr_image(b"x")


def test_auto_surfaces_llm_error_when_both_fail(monkeypatch):
    monkeypatch.setattr(ocr, "_ENGINE", "auto")
    monkeypatch.setattr(ocr, "_llm_ocr", lambda data, mime: (_ for _ in ()).throw(ValueError("llm cause")))
    monkeypatch.setattr(ocr, "_local_ocr", _boom)
    with pytest.raises(ValueError, match="llm cause"):
        ocr.ocr_image(b"x")
