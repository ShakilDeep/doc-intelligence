"""Generate a small labeled invoice dataset (PDF, CSV, XLSX, PNG) with ground-truth labels.json."""
import csv
import json
from pathlib import Path

import pandas as pd
import pymupdf
from PIL import Image, ImageDraw

HERE = Path(__file__).parent

INVOICES = [
    {"file": "inv_pdf_1.pdf", "invoice_number": "INV-1001", "invoice_date": "2024-01-15",
     "supplier_name": "Acme Supplies Ltd", "customer_name": "Globex Corporation",
     "currency": "USD", "items": [("Steel bolts", 100, 2.0, 200.0), ("Copper wire", 50, 20.0, 1000.0)],
     "subtotal": 1200.0, "tax": 240.0, "total": 1440.0},
    {"file": "inv_pdf_2.pdf", "invoice_number": "INV-1002", "invoice_date": "2024-02-03",
     "supplier_name": "Northwind Traders", "customer_name": "Initech LLC",
     "currency": "GBP", "items": [("Consulting hours", 10, 95.0, 950.0)],
     "subtotal": 950.0, "tax": 190.0, "total": 1140.0},
    {"file": "inv_pdf_3.pdf", "invoice_number": "INV-1003", "invoice_date": "2024-02-20",
     "supplier_name": "Umbrella Logistics", "customer_name": "Stark Industries",
     "currency": "EUR", "items": [("Freight", 1, 500.0, 500.0), ("Insurance", 1, 75.0, 75.0)],
     "subtotal": 575.0, "tax": 115.0, "total": 690.0},
    {"file": "inv_csv_1.csv", "invoice_number": "INV-3001", "invoice_date": "2024-03-15",
     "supplier_name": "Globex Corp", "customer_name": "Wayne Enterprises",
     "currency": "USD", "items": [("Widget A", 3, 10.0, 30.0), ("Widget B", 2, 15.0, 30.0)],
     "subtotal": 60.0, "tax": 6.0, "total": 66.0},
    {"file": "inv_xlsx_1.xlsx", "invoice_number": "INV-4001", "invoice_date": "2024-04-10",
     "supplier_name": "Soylent Foods", "customer_name": "Hooli Inc",
     "currency": "USD", "items": [("Catering", 1, 800.0, 800.0)],
     "subtotal": 800.0, "tax": 160.0, "total": 960.0},
    {"file": "inv_img_1.png", "invoice_number": "INV-5001", "invoice_date": "2024-05-05",
     "supplier_name": "Cyberdyne Systems", "customer_name": "Oscorp",
     "currency": "USD", "items": [("Service call", 2, 120.0, 240.0)],
     "subtotal": 240.0, "tax": 24.0, "total": 264.0},
]

LABEL_FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
                "subtotal", "tax", "total", "currency"]


def text_lines(inv):
    head = ["INVOICE", f"Invoice Number: {inv['invoice_number']}", f"Invoice Date: {inv['invoice_date']}",
            f"Supplier: {inv['supplier_name']}", f"Bill To: {inv['customer_name']}", "",
            "Description            Qty     Unit     Amount"]
    rows = [f"{d:<22}{q:<8}{u:<9.2f}{a:.2f}" for d, q, u, a in inv["items"]]
    foot = ["", f"Subtotal: {inv['subtotal']:.2f}", f"Tax: {inv['tax']:.2f}",
            f"Total: {inv['total']:.2f}", f"Currency: {inv['currency']}"]
    return head + rows + foot


def table_rows(inv):
    rows = [["INVOICE"], ["Invoice Number", inv["invoice_number"]], ["Invoice Date", inv["invoice_date"]],
            ["Supplier", inv["supplier_name"]], ["Customer", inv["customer_name"]], [],
            ["Description", "Quantity", "Unit Price", "Amount"]]
    rows += [[d, q, u, a] for d, q, u, a in inv["items"]]
    rows += [["Subtotal", "", "", inv["subtotal"]], ["Tax", "", "", inv["tax"]],
             ["Total", "", "", inv["total"]], ["Currency", inv["currency"]]]
    return [r + [""] * (4 - len(r)) for r in rows]


def write(inv):
    path, ext = HERE / inv["file"], Path(inv["file"]).suffix.lower()
    if ext == ".pdf":
        doc = pymupdf.open()
        doc.new_page(width=595, height=842).insert_text((60, 70), "\n".join(text_lines(inv)), fontsize=11)
        doc.save(str(path))
    elif ext == ".csv":
        with open(path, "w", newline="") as f:
            csv.writer(f).writerows(table_rows(inv))
    elif ext == ".xlsx":
        pd.DataFrame(table_rows(inv)).to_excel(path, header=False, index=False)
    elif ext == ".png":
        lines = text_lines(inv)
        img = Image.new("RGB", (640, 40 + 26 * len(lines)), "white")
        draw = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            draw.text((30, 20 + 26 * i), line, fill="black")
        img.save(path)


if __name__ == "__main__":
    for inv in INVOICES:
        write(inv)
    labels = {inv["file"]: {k: inv[k] for k in LABEL_FIELDS} for inv in INVOICES}
    (HERE / "labels.json").write_text(json.dumps(labels, indent=2))
    print(f"wrote {len(INVOICES)} documents + labels.json to {HERE}")
