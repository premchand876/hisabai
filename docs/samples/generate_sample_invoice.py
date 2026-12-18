"""Generate the labelled synthetic sample invoice PDF for the HisabAI demo.

Fictional data only — clearly marked SAMPLE. The layout is a normal digital
invoice whose embedded text layer the Phase 5 PDF-text extractor parses.
Run from repo root:  backend/.venv/bin/python docs/samples/generate_sample_invoice.py
"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).with_name("sample-invoice.pdf")

LINES = [
    ("SAMPLE INVOICE - FICTIONAL DEMO DATA", 16, True),
    ("", 12, False),
    ("Noor Wholesale Traders (Sample Seller)", 12, False),
    ("Karachi, Pakistan", 12, False),
    ("", 12, False),
    ("Customer: Bilal Stores", 12, False),
    ("Invoice Number: SAMPLE-INV-001", 12, False),
    ("Issue Date: 10 December 2026", 12, False),
    ("Due Date: 25 December 2026", 12, False),
    ("Currency: PKR", 12, False),
    ("", 12, False),
    ("Items:", 12, True),
    ("Rice 25kg Bag  10 x 4,500.00 = 45,000.00", 12, False),
    ("Cooking Oil Carton  5 x 6,000.00 = 30,000.00", 12, False),
    ("", 12, False),
    ("Subtotal: PKR 75,000.00", 12, False),
    ("Discount: PKR 5,000.00", 12, False),
    ("Sales Tax: PKR 0.00", 12, False),
    ("Grand Total: PKR 70,000.00", 13, True),
    ("", 12, False),
    ("This is a synthetic sample generated for the HisabAI demo.", 10, False),
    ("It is not a real invoice and no payment is due.", 10, False),
]


def main() -> None:
    c = canvas.Canvas(str(OUT), pagesize=A4)
    c.setTitle("HisabAI SAMPLE invoice (fictional demo data)")
    y = A4[1] - 70
    for text, size, bold in LINES:
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(60, y, text)
        y -= size + 10
    c.showPage()
    c.save()
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
