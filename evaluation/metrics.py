"""Run the real processing+extraction pipeline over the labeled dataset and write measured metrics to report.md."""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
load_dotenv(ROOT / ".env")

from app.extraction import extract_invoice
from app.processing import process_file

DATA = Path(__file__).parent / "dataset"
MONEY = {"subtotal", "tax", "total"}


def norm(v):
    return " ".join(str(v).strip().casefold().split()) if v is not None else None


def field_ok(name, expected, got):
    if name in MONEY:
        try:
            return got is not None and abs(float(got) - float(expected)) <= 0.01
        except (TypeError, ValueError):
            return False
    return norm(got) == norm(expected)


def evaluate():
    labels = json.loads((DATA / "labels.json").read_text())
    rows, correct, comparable, elapsed, failures = [], 0, 0, 0.0, 0
    for name, expected in labels.items():
        start = time.perf_counter()
        try:
            doc = process_file(DATA / name)
            invoice = extract_invoice(doc.text) if doc.status == "success" else None
            ok = doc.status == "success" and invoice is not None
        except Exception:
            doc, invoice, ok = None, None, False
        dt = time.perf_counter() - start
        elapsed += dt
        if not ok:
            failures += 1
            rows.append((name, doc.doc_type if doc else "?", "FAIL", dt, 0, 0))
            continue
        got = invoice.model_dump()
        hits = sum(1 for k, v in expected.items() if v is not None and field_ok(k, v, got.get(k)))
        total = sum(1 for v in expected.values() if v is not None)
        correct += hits
        comparable += total
        rows.append((name, doc.doc_type, "OK", dt, hits, total))
    n = len(labels)
    return {"rows": rows, "n": n, "failures": failures, "elapsed": elapsed,
            "accuracy": correct / comparable if comparable else 0.0,
            "correct": correct, "comparable": comparable,
            "success_rate": (n - failures) / n if n else 0.0,
            "failure_rate": failures / n if n else 0.0,
            "avg_time": elapsed / n if n else 0.0}


def report(m):
    lines = ["# Evaluation Report", "",
             f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}  ",
             f"Dataset: {m['n']} labeled documents (PDF, CSV, XLSX, PNG) in `evaluation/dataset/`  ",
             "Pipeline: real `process_file` + `extract_invoice` (live Groq models); labels are ground-truth by construction.",
             "", "## Headline metrics", "",
             "| Metric | Value |", "|---|---|",
             f"| Extraction accuracy (field-level) | {m['accuracy']:.1%} ({m['correct']}/{m['comparable']} fields) |",
             f"| Document success rate | {m['success_rate']:.1%} ({m['n'] - m['failures']}/{m['n']}) |",
             f"| Document failure rate | {m['failure_rate']:.1%} ({m['failures']}/{m['n']}) |",
             f"| Avg processing time / doc | {m['avg_time']:.2f} s |",
             f"| Total processing time | {m['elapsed']:.2f} s |",
             "", "## Per-document results", "",
             "| Document | Type | Status | Time (s) | Fields correct |", "|---|---|---|---|---|"]
    for name, dtype, status, dt, hits, total in m["rows"]:
        lines.append(f"| {name} | {dtype} | {status} | {dt:.2f} | {hits}/{total} |")
    lines += ["", "## Notes", "",
              "Accuracy is the fraction of labeled scalar fields (of 8: invoice number/date, supplier, "
              "customer, subtotal, tax, total, currency) matched exactly (money within 0.01).",
              "",
              "These documents are clean, machine-generated invoices with unambiguous layouts — the "
              "best case, not real-world scans. Expect lower accuracy on noisy photos, rotated/low-DPI "
              "scans, and unusual layouts; add such files (with labels) to `dataset/` to measure that. "
              "Corrupt-file and batch-isolation failure handling is covered by `backend/tests/`, not this "
              "accuracy run. Regenerate: `python evaluation/dataset/make_dataset.py && python evaluation/metrics.py`."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    metrics = evaluate()
    (Path(__file__).parent / "report.md").write_text(report(metrics))
    print(report(metrics))
