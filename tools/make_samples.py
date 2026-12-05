"""Generate made-up invoices and receipts (PDF + PNG) with ground-truth JSON for testing the extractor."""
import json
import random
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parents[1] / "samples"
OUT.mkdir(exist_ok=True)
R = random.Random(7)

VENDORS = [
    ("Northwind Office Supply LLC", "USD", "$", "us", "Sales Tax", 8.875),
    ("Brightline Digital Ltd", "GBP", "£", "uk", "VAT", 20.0),
    ("Kestrel Logistik GmbH", "EUR", "€", "eu", "MwSt.", 19.0),
    ("Indus Print House (Pvt) Ltd", "PKR", "Rs", "pk", "GST", 17.0),
    ("Maple Leaf Catering Inc.", "CAD", "CA$", "ca", "HST", 13.0),
    ("Desert Bloom Trading LLC", "AED", "AED", "ae", "VAT", 5.0),
    ("Harbor & Pine Design Studio", "USD", "$", "us", "Tax", 7.25),
    ("Bluefin IT Services Ltd", "GBP", "£", "uk", "VAT", 20.0),
]
ITEMS = [("Website maintenance (monthly)", 1, 450), ("A4 copy paper, box of 5 reams", 4, 28.5),
         ("Logo design, 3 concepts", 1, 320), ("Delivery and handling", 1, 15), ("Consulting hours", 6, 85),
         ("Printer toner cartridge", 2, 64.99), ("Event catering per guest", 40, 22.75), ("Cloud backup, 1 TB", 12, 9.99),
         ("Business cards, 500 pcs", 2, 39), ("Office chair, ergonomic", 3, 189), ("Freight to warehouse", 1, 240),
         ("Social media management", 1, 600), ("Laptop repair", 1, 135), ("USB-C hub", 5, 24.9)]
LABELS = {
    "number": ["Invoice No.", "Invoice #", "Invoice Number", "Bill No:", "Rechnung Nr."],
    "date": ["Invoice Date", "Date", "Issue date", "Date of issue"],
    "due": ["Due Date", "Payment due", "Due"],
    "sub": ["Subtotal", "Sub-total", "Net amount", "Sub Total"],
    "total": ["Total", "Total Due", "Amount Due", "Grand Total", "Balance Due"],
}

def fmt_date(d, style):
    return {"iso": d.isoformat(), "dmy": d.strftime("%d/%m/%Y"), "mdy": d.strftime("%m/%d/%Y"),
            "long": d.strftime("%B %-d, %Y"), "dlong": d.strftime("%-d %B %Y"), "dmon": d.strftime("%d-%b-%Y")}[style]

def money(v, sym, region):
    s = f"{v:,.2f}"
    if region == "eu":
        s = s.replace(",", "X").replace(".", ",").replace("X", ".")
        return f"{s} {sym}"
    return f"{sym}{s}" if sym in "$£€" or sym == "CA$" else f"{sym} {s}"

def make_invoice(k, vendor, layout):
    name, cur, sym, region, taxname, rate = vendor
    d = date(2026, R.randint(1, 11), R.randint(1, 28))
    due = d + timedelta(days=R.choice([14, 15, 30, 45]))
    style = {"us": "mdy", "ca": "long", "uk": "dmy", "eu": "dmon", "pk": "dlong", "ae": "iso"}[region]
    num = R.choice(["INV-", "", "2026-", "BL", "RE-"]) + str(R.randint(1000, 98999))
    items = R.sample(ITEMS, R.randint(2, 6))
    rows = [(desc, q, p, round(q * p, 2)) for desc, q, p in items]
    sub = round(sum(r[3] for r in rows), 2)
    tax = round(sub * rate / 100, 2)
    total = round(sub + tax, 2)
    pagesize = letter if region in ("us", "ca") else A4
    W, H = pagesize
    path = OUT / f"invoice_{k:02d}.pdf"
    c = canvas.Canvas(str(path), pagesize=pagesize)
    lab = {key: R.choice(v) for key, v in LABELS.items()}
    # header
    vx = 20 * mm if layout != 1 else W - 20 * mm
    c.setFont("Helvetica-Bold", 18)
    (c.drawString if layout != 1 else c.drawRightString)(vx, H - 25 * mm, name)
    c.setFont("Helvetica", 9)
    addr = {"us": "221 Market Street, Springfield, IL", "uk": "14 King's Road, London", "eu": "Hafenstraße 9, Hamburg",
            "pk": "Plot 12, Blue Area, Islamabad", "ca": "88 Queen St W, Toronto, ON", "ae": "Al Quoz 3, Dubai"}[region]
    (c.drawString if layout != 1 else c.drawRightString)(vx, H - 31 * mm, addr)
    title = "TAX INVOICE" if region in ("ae", "pk") else ("RECHNUNG / INVOICE" if region == "eu" else "INVOICE")
    c.setFont("Helvetica-Bold", 22)
    if layout == 1:
        c.drawString(20 * mm, H - 25 * mm, title)
    else:
        c.drawRightString(W - 20 * mm, H - 25 * mm, title)
    # meta block
    meta = [(lab["number"], num), (lab["date"], fmt_date(d, style)), (lab["due"], fmt_date(due, style))]
    c.setFont("Helvetica", 10)
    y = H - 50 * mm
    mx = W - 85 * mm if layout != 2 else 20 * mm
    for l, v in meta:
        c.drawString(mx, y, l.rstrip(":") + ":")
        c.drawString(mx + 35 * mm, y, v)
        y -= 6 * mm
    bx = 20 * mm if layout != 2 else W - 85 * mm
    c.setFont("Helvetica-Bold", 10); c.drawString(bx, H - 50 * mm, "Bill to")
    c.setFont("Helvetica", 10)
    c.drawString(bx, H - 56 * mm, R.choice(["Acme Holdings", "Greenleaf Family Clinic", "Lemon Pail Cleaning", "Orbit Labs"]))
    # items table
    y = H - 82 * mm
    cols = [20 * mm, W - 95 * mm, W - 65 * mm, W - 20 * mm]
    head = R.choice([("Description", "Qty", "Unit Price", "Amount"), ("Item", "Quantity", "Rate", "Total"),
                     ("Service", "Hrs/Qty", "Price", "Line Total")])
    c.setFont("Helvetica-Bold", 10)
    c.drawString(cols[0], y, head[0]); c.drawRightString(cols[1], y, head[1])
    c.drawRightString(cols[2], y, head[2]); c.drawRightString(cols[3], y, head[3])
    c.line(20 * mm, y - 2 * mm, W - 20 * mm, y - 2 * mm)
    c.setFont("Helvetica", 10)
    for desc, q, p, a in rows:
        y -= 7 * mm
        c.drawString(cols[0], y, desc); c.drawRightString(cols[1], y, f"{q}")
        c.drawRightString(cols[2], y, money(p, sym, region)); c.drawRightString(cols[3], y, money(a, sym, region))
    y -= 4 * mm
    c.line(W - 95 * mm, y, W - 20 * mm, y)
    taxlabel = f"{taxname} {rate:g}%" if R.random() < 0.8 else f"{taxname} ({rate:g}%)"
    for l, v, bold in [(lab["sub"], sub, False), (taxlabel, tax, False), (lab["total"], total, True)]:
        y -= 7 * mm
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 11 if bold else 10)
        c.drawString(W - 95 * mm, y, l)
        c.drawRightString(W - 20 * mm, y, money(v, sym, region))
    c.setFont("Helvetica", 8)
    c.drawString(20 * mm, 15 * mm, "This business is made up for a software demo. Thank you for your custom.")
    c.showPage(); c.save()
    truth = {"file": path.name, "kind": "invoice", "vendor": name, "invoice_number": num, "invoice_date": d.isoformat(),
             "due_date": due.isoformat(), "currency": cur, "subtotal": sub, "tax": tax, "total": total,
             "items": [{"description": r[0], "qty": r[1], "unit_price": r[2], "amount": r[3]} for r in rows]}
    return truth

def make_receipt(k, vendor):
    name, cur, sym, region, taxname, rate = vendor
    d = date(2026, R.randint(1, 11), R.randint(1, 28))
    rows = [(desc, q, p, round(q * p, 2)) for desc, q, p in R.sample(ITEMS[:6] + ITEMS[8:], R.randint(2, 5))]
    sub = round(sum(r[3] for r in rows), 2); tax = round(sub * rate / 100, 2); total = round(sub + tax, 2)
    W, H = 80 * mm, (110 + 9 * len(rows)) * mm
    path = OUT / f"receipt_{k:02d}.pdf"
    c = canvas.Canvas(str(path), pagesize=(W, H))
    c.setFont("Courier-Bold", 12); c.drawCentredString(W / 2, H - 12 * mm, name[:28])
    c.setFont("Courier", 9)
    num = str(R.randint(100000, 999999))
    style = {"us": "mdy", "ca": "iso", "uk": "dmy", "eu": "dmy", "pk": "dmy", "ae": "iso"}[region]
    c.drawCentredString(W / 2, H - 18 * mm, "RECEIPT")
    c.drawString(5 * mm, H - 26 * mm, f"Receipt No: {num}")
    c.drawString(5 * mm, H - 31 * mm, f"Date: {fmt_date(d, style)}")
    y = H - 40 * mm
    for desc, q, p, a in rows:
        c.drawString(5 * mm, y, desc[:30]); y -= 4.5 * mm
        c.drawString(8 * mm, y, f"{q} x {p:,.2f}"); c.drawRightString(W - 5 * mm, y, f"{a:,.2f}"); y -= 5.5 * mm
    y -= 2 * mm; c.line(5 * mm, y + 3 * mm, W - 5 * mm, y + 3 * mm)
    for l, v in [("SUBTOTAL", sub), (f"{taxname} {rate:g}%", tax), ("TOTAL " + cur, total)]:
        c.drawString(5 * mm, y, l); c.drawRightString(W - 5 * mm, y, f"{v:,.2f}"); y -= 5 * mm
    c.drawCentredString(W / 2, 8 * mm, "Made-up store for a demo")
    c.showPage(); c.save()
    return {"file": path.name, "kind": "receipt", "vendor": name, "invoice_number": num, "invoice_date": d.isoformat(),
            "due_date": None, "currency": cur, "subtotal": sub, "tax": tax, "total": total,
            "items": [{"description": r[0], "qty": r[1], "unit_price": r[2], "amount": r[3]} for r in rows]}

truths = []
k = 1
for rep in range(3):
    for vi, v in enumerate(VENDORS):
        truths.append(make_invoice(k, v, (vi + rep) % 3)); k += 1
for j, v in enumerate(VENDORS):
    truths.append(make_receipt(j + 1, v))
(OUT / "ground_truth.json").write_text(json.dumps(truths, indent=1, ensure_ascii=False))
print(len(truths), "documents")
