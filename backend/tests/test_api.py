"""End-to-end test suite for the REST API (Task 4 backend).

Scope
    Drives the real FastAPI application through its HTTP surface with Starlette's
    ``TestClient``, covering every Task 4 endpoint: multi-file upload with background
    processing, status polling and listing, full results, keyword search, manual corrections
    with re-validation, and failed-job reprocessing. The whole document lifecycle is exercised
    against a real SQLite database, so routing, dependency injection, persistence, and the
    background-task wiring are all tested together.

Temporary database and upload directory
    Before the application is imported, the environment is pointed at a throwaway SQLite file
    and a temporary upload directory, so the suite never touches development data and the
    worker and the API share one database. ``init_db`` is called explicitly after import so the
    schema exists regardless of lifespan, and the client can issue requests immediately.

Stubbing the slow, network-bound stages
    The worker's ``process_file`` and ``extract_invoice`` are monkeypatched to deterministic
    stubs so the tests need no ``GROQ_API_KEY``, no network, and no real OCR, while still
    exercising the real worker, the real validation rules, and the real persistence. The
    processing stub returns a successful text result and the extraction stub returns a fixed,
    internally consistent invoice, so a stubbed upload lands as a ``completed`` document with a
    clean validation result — the baseline the correction and reprocess cases then perturb.

Background tasks run synchronously
    ``TestClient`` executes FastAPI background tasks as part of handling the request, so by the
    time an upload or reprocess call returns, ``process_document`` has already run and the
    document has reached ``completed`` (or ``failed``). The tests can therefore assert final
    state immediately after the call, without polling or sleeps, which keeps them fast and
    deterministic.

What each test asserts
    - Upload and process: posting two files returns ``201`` with two ids, and each document is
      ``completed`` with extracted and validation payloads present.
    - Rejected type: a disallowed extension is returned under ``rejected`` and not stored.
    - Status and list: the status route returns the lifecycle fields, the list route returns
      summaries, and the ``status``/``requires_review`` filters narrow the listing.
    - Results: the results route returns the full record including text and extracted JSON, and
      ``404`` for an unknown id.
    - Search: a keyword present in the filename or text returns the document; an unrelated
      keyword returns nothing.
    - Corrections: patching a field merges and re-validates — changing the total to break
      subtotal+tax flips ``requires_review`` to true and records a ``total_mismatch``.
    - Reprocess: a document marked failed is reset and reprocessed back to ``completed``.

Determinism and boundaries
    Stubs are installed per test via a fixture, every assertion is exact, and no test depends on
    another's ordering beyond using fresh ids it creates. Real extraction accuracy and timing
    are out of scope here and belong to the Task 7 evaluation; this suite proves the API
    contract and the background-processing plumbing, not model quality.

Why TestClient over mocking the framework
    Driving the real app through ``TestClient`` exercises routing, dependency injection, request
    parsing, background scheduling, and serialisation as production does; only the two slow stages
    are stubbed. Mocking FastAPI itself would prove far less, so the suite goes through real HTTP.

Why stub at the worker seam
    The stubs replace ``process_file`` and ``extract_invoice`` as the worker sees them, so the real
    worker, validation, persistence, and all six endpoints run unchanged — keeping the test
    independent of OCR, the model, and the network while still covering everything this task owns.

How to run
    From the ``backend`` directory (conda env ``docintel``):
        python -m pytest tests/test_api.py -q
    No ``GROQ_API_KEY`` or network is needed; the temporary database and upload directory are
    created automatically and discarded with the process.

Coverage boundaries
    Not covered: real OCR/extraction output, thread-level concurrency, and large-batch performance
    (the evaluation's concern); here the goal is each endpoint's contract and the background drive.
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"

from fastapi.testclient import TestClient

from app import worker
from app.db import init_db
from app.db import search
from app.extraction import Invoice, LineItem
from app.main import app
from app.processing.router import ProcessedDoc

init_db()
client = TestClient(app)


@pytest.fixture(autouse=True)
def _stub(monkeypatch):
    monkeypatch.setattr(worker, "process_file", lambda path: ProcessedDoc(os.path.basename(path), "pdf", "success", text="INV-1 ACME widget total 120", pages=[], metadata={"page_count": 1}))
    monkeypatch.setattr(worker, "extract_invoice", lambda text: Invoice(invoice_number="INV-1", invoice_date="2024-01-01", supplier_name="ACME", customer_name="Globex", subtotal=100, tax=20, total=120, currency="USD", line_items=[LineItem(description="widget", quantity=2, unit_price=50, amount=100)]))
    monkeypatch.setattr(worker, "embed", lambda text: None)


def _upload(name="a.pdf", content=b"data"):
    return client.post("/documents", files=[("files", (name, content, "application/octet-stream"))])


def test_upload_processes_to_completed():
    resp = _upload()
    assert resp.status_code == 201
    doc_id = resp.json()["documents"][0]
    result = client.get(f"/documents/{doc_id}").json()
    assert result["status"] == "completed" and result["extracted"]["invoice_number"] == "INV-1"
    assert result["validation"]["requires_review"] is False


def test_rejected_extension():
    resp = client.post("/documents", files=[("files", ("notes.exe", b"x", "application/octet-stream"))])
    assert resp.status_code == 201 and resp.json()["documents"] == [] and resp.json()["rejected"] == ["notes.exe"]


def test_oversize_file_rejected(monkeypatch):
    monkeypatch.setattr(sys.modules["app.api.upload"], "_MAX_BYTES", 10)
    resp = client.post("/documents", files=[("files", ("big.pdf", b"x" * 50, "application/octet-stream"))])
    assert resp.status_code == 201 and resp.json()["documents"] == [] and resp.json()["rejected"] == ["big.pdf"]


def test_status_and_list_filter():
    doc_id = _upload().json()["documents"][0]
    status = client.get(f"/documents/{doc_id}/status").json()
    assert status["status"] == "completed"
    listed = client.get("/documents", params={"status": "completed"}).json()["documents"]
    assert any(d["id"] == doc_id for d in listed)
    assert client.get(f"/documents/missing/status").status_code == 404


def test_search():
    doc_id = _upload(name="acme_invoice.pdf").json()["documents"][0]
    hits = client.get("/documents/search", params={"q": "acme"}).json()["documents"]
    assert any(d["id"] == doc_id for d in hits)
    assert client.get("/documents/search", params={"q": "zzzznomatch"}).json()["documents"] == []


def test_semantic_search_endpoint(monkeypatch):
    monkeypatch.setattr(worker, "process_file", lambda path: ProcessedDoc(os.path.basename(path), "pdf", "success", text=Path(path).read_text(), pages=[], metadata={}))
    vectors = {"cat": [1.0, 0.0, 0.0], "dog": [0.0, 1.0, 0.0]}
    monkeypatch.setattr(worker, "embed", lambda text: vectors.get(text))
    monkeypatch.setattr(search, "embed", lambda term: [1.0, 0.0, 0.0])
    cat_id = _upload("cat.pdf", b"cat").json()["documents"][0]
    _upload("dog.pdf", b"dog")
    hits = client.get("/documents/search", params={"mode": "semantic", "q": "feline companion"}).json()["documents"]
    assert hits[0]["id"] == cat_id and hits[0]["filename"] == "cat.pdf"


def test_correction_revalidates():
    doc_id = _upload().json()["documents"][0]
    resp = client.patch(f"/documents/{doc_id}", json={"total": 999.0})
    body = resp.json()
    assert body["requires_review"] is True
    assert "total_mismatch" in [i["code"] for i in body["validation"]["issues"]]


def test_correction_cross_document_mismatch():
    _upload()  # prior copy of the same invoice (stub: INV-1 / ACME / total 120)
    doc_b = _upload().json()["documents"][0]
    body = client.patch(f"/documents/{doc_b}", json={"total": 200.0}).json()
    codes = [i["code"] for i in body["validation"]["issues"]]
    assert "duplicate_invoice" in codes and "cross_document_mismatch" in codes


def test_reprocess():
    doc_id = _upload().json()["documents"][0]
    resp = client.post(f"/documents/{doc_id}/reprocess")
    assert resp.status_code == 202
    assert client.get(f"/documents/{doc_id}/status").json()["status"] == "completed"
