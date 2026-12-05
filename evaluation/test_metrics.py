"""Self-check for the evaluation field comparison: money tolerance, string normalization, None/mismatch."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from metrics import field_ok, norm


def test_field_ok():
    assert field_ok("total", 100.0, 100.004)
    assert not field_ok("total", 100.0, 100.02)
    assert not field_ok("total", 100.0, None)
    assert field_ok("supplier_name", "Acme Ltd", "  acme   LTD ")
    assert not field_ok("invoice_number", "INV-1", "INV-2")
    assert norm(None) is None


if __name__ == "__main__":
    test_field_ok()
    print("ok")
