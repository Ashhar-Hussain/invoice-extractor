"""Generate made-up Pakistani sales tax invoices and till receipts (PDF) with an answer key.

Three invoice layouts and one till receipt, in the forms Pakistani businesses use:
supplier and buyer NTN and STRN, "Sales Tax @ 18%", "Value Excl. Sales Tax",
amounts written as "Rs. 1,250.00" or "1,250/-", and the FBR invoice number of a
digital invoice. Every business, NTN, STRN and FBR number here is made up for testing.
"""
import json
import random
from datetime import date
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parents[1] / "samples" / "pk"
OUT.mkdir(parents=True, exist_ok=True)
R = random.Random(18)
RATE = 18  # standard sales tax rate on goods

SELLERS = [
    ("Banjosa Electric Supplies (Pvt) Ltd", "Plot 7, I-9/2 Industrial Area, Islamabad"),
    ("Tolipir Office Supplies", "Shop 14, Saddar Road, Rawalpindi"),
    ("Saroba Textile Mills (Pvt) Ltd", "28 km Sheikhupura Road, Faisalabad"),
    ("Nilgun Packaging Industries", "Plot C-41, SITE Area, Karachi"),
    ("Pir Chinasi Traders", "Main Bazar, Muzaffarabad"),
    ("Margalla Bright Steel & Wire Co.", "Kahuta Road, Islamabad"),
]
BUYERS = [
    ("Khurshidabad Agro Processing (Pvt) Ltd", "Rawalakot, AJK"),
    ("Chattar Valley Foods (Pvt) Ltd", "Chattar Klass, Muzaffarabad"),
    ("Gulpur Builders & Developers", "Kotli, AJK"),
    ("Sharda Hydro Services", "Athmuqam, Neelum"),
]
SHOPS = [
    ("Margalla Mart", "F-10 Markaz, Islamabad"),
    ("Kotli Super Store", "Pindi Road, Kotli"),
    ("Hari Pur Cash & Carry", "GT Road, Haripur"),
    ("Mirpur Family Mart", "Sector F-1, Mirpur"),
]
ITEMS = [("LED tube light 18W", 24, 650), ("Copper wire 7/29, coil", 3, 18500), ("A4 paper 80 gsm, ream", 20, 1450),
         ("Printer toner cartridge", 4, 8900), ("Cotton yarn 30/1, bag", 12, 42500), ("PP woven bags 50 kg", 500, 38.5),
         ("Steel bar 12 mm, ton", 2, 248000), ("Corrugated cartons, 5 ply", 300, 96), ("Lubricant oil 4 L", 10, 5350),
         ("Circuit breaker 32A", 15, 1275), ("Ballpoint pens, box of 50", 6, 990), ("Packing tape 2 inch", 48, 185)]
SHOP_ITEMS = [("Cooking oil 1 L", 2, 595), ("Basmati rice 5 kg", 1, 1850), ("Tea 450 g", 1, 1120), ("Washing powder 1 kg", 2, 480),
              ("Shampoo 400 ml", 1, 899), ("Toothpaste 150 g", 2, 345), ("Biscuits family pack", 3, 220), ("Dish soap 500 ml", 1, 315)]


def ntn():
    return f"{R.randint(1000000, 9999999)}-{R.randint(0, 9)}"


def strn():
    return "".join(str(R.randint(0, 9)) for _ in range(13))


def strn_dashed(s):
    return f"{s[:2]}-{s[2:4]}-{s[4:8]}-{s[8:11]}-{s[11:]}"


def fbr_number(seller_ntn):
    return f"{seller_ntn[:7]}DI{R.randint(10**12, 10**13 - 1)}"


def rs(v):
    return f"Rs. {v:,.2f}"


def plain(v):
    return f"{v:,.2f}"


def slash(v):
    return f"{v:,.0f}/-"


def make_invoice(k, layout):
    seller, saddr = SELLERS[(k - 1) % len(SELLERS)]
    buyer, baddr = BUYERS[(k - 1) % len(BUYERS)]
    s_ntn, s_strn, b_ntn = ntn(), strn(), ntn()
    b_strn = None if k in (4, 9) else strn()          # two buyers are not registered for sales tax
    d = date(2026, R.randint(1, 12), R.randint(1, 28))
    num = R.choice(["STI-2026-", "INV/26/", "ST-", "SI-"]) + str(R.randint(100, 9999)).zfill(4)
    fbr = fbr_number(s_ntn)
    rows = [(desc, q, p, round(q * p, 2)) for desc, q, p in R.sample(ITEMS, R.randint(2, 5))]
    sub = round(sum(r[3] for r in rows), 2)
    tax = round(sub * RATE / 100) if layout == 1 else round(sub * RATE / 100, 2)   # layout 1 prints whole rupees
    total = round(sub + tax, 2)
    W, H = A4
    path = OUT / f"pk_invoice_{k:02d}.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)

    if layout == 0:
        # supplier top left, title right; buyer block below on the left, invoice details on the right
        c.setFont("Helvetica-Bold", 16); c.drawString(20 * mm, H - 24 * mm, seller)
        c.setFont("Helvetica", 9)
        c.drawString(20 * mm, H - 30 * mm, saddr)
        c.drawString(20 * mm, H - 35 * mm, f"NTN: {s_ntn}")
        c.drawString(20 * mm, H - 40 * mm, f"STRN: {strn_dashed(s_strn)}")
        c.setFont("Helvetica-Bold", 18); c.drawRightString(W - 20 * mm, H - 24 * mm, "SALES TAX INVOICE")
        y = H - 58 * mm
        c.setFont("Helvetica-Bold", 10); c.drawString(20 * mm, y, "Buyer:")
        c.setFont("Helvetica", 10)
        buyer_lines = [buyer, baddr, f"NTN: {b_ntn}"] + ([f"STRN: {strn_dashed(b_strn)}"] if b_strn else [])
        for i, t in enumerate(buyer_lines):
            c.drawString(20 * mm, y - (i + 1) * 6 * mm, t)
        mx = W - 92 * mm
        for i, (lab, val) in enumerate([("Invoice No.:", num), ("Date:", d.strftime("%d-%m-%Y")), ("FBR Invoice No.:", fbr)]):
            c.drawString(mx, y - i * 6 * mm, lab); c.drawString(mx + 30 * mm, y - i * 6 * mm, val)
        head, fmt_row, fmt_tot = ("Description", "Qty", "Rate", "Amount (Rs.)"), plain, rs
        tot_labels = ("Value Excl. Sales Tax", f"Sales Tax @ {RATE}%", "Value Incl. Sales Tax")
        y = H - 100 * mm
    elif layout == 1:
        # title first, then supplier and buyer side by side, then one row of invoice details
        c.setFont("Helvetica-Bold", 18); c.drawString(20 * mm, H - 22 * mm, "SALES TAX INVOICE")
        c.setFont("Helvetica-Bold", 10)
        c.drawString(20 * mm, H - 36 * mm, "Supplier"); c.drawString(112 * mm, H - 36 * mm, "Buyer")
        c.setFont("Helvetica-Bold", 14); c.drawString(20 * mm, H - 43 * mm, seller)
        c.setFont("Helvetica-Bold", 11); c.drawString(112 * mm, H - 43 * mm, buyer)
        c.setFont("Helvetica", 9)
        c.drawString(20 * mm, H - 49 * mm, saddr); c.drawString(112 * mm, H - 49 * mm, baddr)
        c.drawString(20 * mm, H - 55 * mm, f"NTN No: {s_ntn}"); c.drawString(112 * mm, H - 55 * mm, f"NTN No: {b_ntn}")
        c.drawString(20 * mm, H - 61 * mm, f"STRN: {s_strn}")
        if b_strn:
            c.drawString(112 * mm, H - 61 * mm, f"STRN: {b_strn}")
        y = H - 74 * mm
        for lab, x, val, vx in [("Invoice No:", 20, num, 40), ("Date:", 72, d.strftime("%d-%b-%Y"), 83), ("FBR Invoice No:", 118, fbr, 145)]:
            c.drawString(x * mm, y, lab); c.drawString(vx * mm, y, val)
        head, fmt_row, fmt_tot = ("Item", "Quantity", "Unit Price", "Amount (PKR)"), plain, slash
        tot_labels = ("Value Excluding Sales Tax", f"Sales Tax ({RATE}%)", "Value Including Sales Tax")
        y = H - 90 * mm
    else:
        # supplier with NTN | STRN on one line; buyer fields labelled "Buyer NTN"
        c.setFont("Helvetica-Bold", 16); c.drawString(20 * mm, H - 24 * mm, seller)
        c.setFont("Helvetica", 9)
        c.drawString(20 * mm, H - 30 * mm, saddr)
        c.drawString(20 * mm, H - 35 * mm, f"NTN: {s_ntn} | STRN: {strn_dashed(s_strn)}")
        c.setFont("Helvetica-Bold", 18); c.drawRightString(W - 20 * mm, H - 24 * mm, "TAX INVOICE")
        y = H - 52 * mm
        c.setFont("Helvetica", 10)
        mx = W - 92 * mm
        for i, (lab, val) in enumerate([("Invoice #:", num), ("Invoice Date:", d.strftime("%d/%m/%Y")), ("FBR Invoice #:", fbr)]):
            c.drawString(mx, y - i * 6 * mm, lab); c.drawString(mx + 30 * mm, y - i * 6 * mm, val)
        c.setFont("Helvetica-Bold", 10); c.drawString(20 * mm, y, "Bill To")
        c.setFont("Helvetica", 10)
        buyer_lines = [buyer, f"Buyer NTN: {b_ntn}"] + ([f"Buyer STRN: {strn_dashed(b_strn)}"] if b_strn else [])
        for i, t in enumerate(buyer_lines):
            c.drawString(20 * mm, y - (i + 1) * 6 * mm, t)
        head, fmt_row, fmt_tot = ("Description", "Qty", "Price", "Total"), plain, rs
        tot_labels = ("Amount Excl. Sales Tax", f"GST {RATE}%", "Total Amount (Incl. Sales Tax)")
        y = H - 92 * mm

    cols = [20 * mm, W - 95 * mm, W - 62 * mm, W - 20 * mm]
    c.setFont("Helvetica-Bold", 10)
    c.drawString(cols[0], y, head[0]); c.drawRightString(cols[1], y, head[1])
    c.drawRightString(cols[2], y, head[2]); c.drawRightString(cols[3], y, head[3])
    c.line(20 * mm, y - 2 * mm, W - 20 * mm, y - 2 * mm)
    c.setFont("Helvetica", 10)
    for desc, q, p, a in rows:
        y -= 7 * mm
        c.drawString(cols[0], y, desc); c.drawRightString(cols[1], y, f"{q}")
        c.drawRightString(cols[2], y, fmt_row(p)); c.drawRightString(cols[3], y, fmt_row(a))
    y -= 4 * mm
    c.line(W - 105 * mm, y, W - 20 * mm, y)
    for (lab, v), bold in zip(zip(tot_labels, (sub, tax, total)), (False, False, True)):
        y -= 7 * mm
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 11 if bold else 10)
        c.drawString(W - 105 * mm, y, lab); c.drawRightString(W - 20 * mm, y, fmt_tot(v))
    c.setFont("Helvetica", 8)
    c.drawString(20 * mm, 15 * mm, "Made-up business for a software demo. The NTN, STRN and FBR numbers are not real.")
    c.showPage(); c.save()
    return {"file": path.name, "kind": "invoice", "layout": "ABC"[layout], "vendor": seller, "invoice_number": num,
            "invoice_date": d.isoformat(), "due_date": None, "currency": "PKR", "subtotal": sub, "tax": tax, "total": total,
            "tax_rate": RATE, "seller_ntn": s_ntn, "seller_strn": s_strn, "buyer_ntn": b_ntn, "buyer_strn": b_strn,
            "fbr_invoice_number": fbr,
            "items": [{"description": r[0], "qty": r[1], "unit_price": r[2], "amount": r[3]} for r in rows]}


def make_receipt(k):
    shop, addr = SHOPS[(k - 1) % len(SHOPS)]
    s_ntn, s_strn = ntn(), strn()
    d = date(2026, R.randint(1, 12), R.randint(1, 28))
    rows = [(desc, q, p, round(q * p, 2)) for desc, q, p in R.sample(SHOP_ITEMS, R.randint(2, 5))]
    sub = round(sum(r[3] for r in rows), 2); tax = round(sub * RATE / 100, 2); total = round(sub + tax, 2)
    fbr = fbr_number(s_ntn); num = str(R.randint(100000, 999999))
    W, H = 80 * mm, (122 + 10 * len(rows)) * mm
    path = OUT / f"pk_receipt_{k:02d}.pdf"
    c = canvas.Canvas(str(path), pagesize=(W, H))
    c.setFont("Courier-Bold", 12); c.drawCentredString(W / 2, H - 12 * mm, shop)
    c.setFont("Courier", 8); c.drawCentredString(W / 2, H - 17 * mm, addr)
    c.setFont("Courier", 9)
    c.drawString(5 * mm, H - 24 * mm, f"NTN: {s_ntn}")
    c.drawString(5 * mm, H - 29 * mm, f"STRN: {s_strn}")
    c.drawCentredString(W / 2, H - 37 * mm, "SALES RECEIPT")
    c.drawString(5 * mm, H - 44 * mm, f"Receipt No: {num}")
    c.drawString(5 * mm, H - 49 * mm, f"Date: {d.strftime('%d/%m/%Y')}")
    c.setFont("Courier", 8); c.drawString(5 * mm, H - 54 * mm, f"FBR Invoice #: {fbr}")
    c.setFont("Courier", 9)
    y = H - 63 * mm
    for desc, q, p, a in rows:
        c.drawString(5 * mm, y, desc[:30]); y -= 4.5 * mm
        c.drawString(8 * mm, y, f"{q} x {p:,.2f}"); c.drawRightString(W - 5 * mm, y, f"{a:,.2f}"); y -= 5.5 * mm
    y -= 2 * mm; c.line(5 * mm, y + 3 * mm, W - 5 * mm, y + 3 * mm)
    for lab, v in [("SUBTOTAL", sub), (f"SALES TAX {RATE}%", tax), ("TOTAL PKR", total)]:
        c.drawString(5 * mm, y, lab); c.drawRightString(W - 5 * mm, y, f"{v:,.2f}"); y -= 5 * mm
    c.drawCentredString(W / 2, 8 * mm, "Made-up store for a demo")
    c.showPage(); c.save()
    return {"file": path.name, "kind": "receipt", "layout": "R", "vendor": shop, "invoice_number": num,
            "invoice_date": d.isoformat(), "due_date": None, "currency": "PKR", "subtotal": sub, "tax": tax, "total": total,
            "tax_rate": RATE, "seller_ntn": s_ntn, "seller_strn": s_strn, "buyer_ntn": None, "buyer_strn": None,
            "fbr_invoice_number": fbr,
            "items": [{"description": r[0], "qty": r[1], "unit_price": r[2], "amount": r[3]} for r in rows]}


truths = [make_invoice(k, (k - 1) % 3) for k in range(1, 13)] + [make_receipt(k) for k in range(1, 5)]
(OUT / "ground_truth.json").write_text(json.dumps(truths, indent=1, ensure_ascii=False))
print(len(truths), "documents")
