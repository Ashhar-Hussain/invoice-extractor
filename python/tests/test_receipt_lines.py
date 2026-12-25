import math
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipt_lines import Word, extract, parse_amount, parse_quantity, summary_kind  # noqa: E402

D = Decimal


@pytest.mark.parametrize("text, value", [
    ("60.000", D(60000)), ("60,000", D(60000)), ("1.000.000", D(1000000)), ("1,234.56", D("1234.56")),
    ("1.234,56", D("1234.56")), ("12.50", D("12.50")), ("Rp 22727", D(22727)), ("Rp.5,000", D(5000)),
    ("(5.000)", D(-5000)), ("1,400-", D(-1400)), ("-45", D(-45)), ("40,000.", D(40000)), ("0", D(0)),
    ("@20.000", D(20000)), ("$1,250.00", D("1250.00")), ("1,250/-", D(1250)),
])
def test_amounts(text, value):
    assert parse_amount(text) == value


@pytest.mark.parametrize("text", ["2", "15", "ABC", "12:30", "10%", "", "-"])
def test_not_amounts(text):
    assert parse_amount(text) is None


@pytest.mark.parametrize("text, q", [("2", 2), ("2x", 2), ("x2", 2), ("10X", 10), ("2.00", 2), ("3pcs", 3)])
def test_quantities(text, q):
    assert parse_quantity(text) == q


@pytest.mark.parametrize("text", ["92,000", "0", "1000", "2.5"])
def test_not_quantities(text):
    assert parse_quantity(text) is None


@pytest.mark.parametrize("label, kind", [
    ("SUBTOTAL", "subtotal"), ("Sub Total", "subtotal"), ("SUDTOTAL", "subtotal"), ("GRAND TOTAL", "total"),
    ("Balance Due", "total"), ("PB1 (10%)", "tax"), ("Service Charge", "service"), ("CASH", "payment"),
    ("Kembali", "change"), ("Total Item", "count"), ("Disc Item", "discount"), ("TX1", "tax"),
    ("Iced Lemon Tea", None), ("SC/P SUPER SUPREME", None), ("BRAKE PADS", None),
])
def test_summary_labels(label, kind):
    assert summary_kind(label) == kind


def page(lines, char_w=10, row_h=20, angle_deg=0.0):
    """Words with boxes from (x, text) pairs per row; optionally rotated like a tilted photo."""
    a = math.radians(angle_deg)
    words = []
    for r, items in enumerate(lines):
        y = 40 + r * row_h * 1.5
        for x, text in items:
            corners = [(x, y), (x + char_w * len(text), y), (x + char_w * len(text), y + row_h), (x, y + row_h)]
            rot = [(cx * math.cos(a) - cy * math.sin(a), cx * math.sin(a) + cy * math.cos(a)) for cx, cy in corners]
            words.append(Word.from_quad(text, rot))
    return words


def right(x_end, text, char_w=10):
    return (x_end - char_w * len(text), text)


SHOP = [
    [(20, "QTY"), (70, "DESCRIPTION"), right(600, "AMOUNT")],
    [(20, "2"), (70, "Brake"), (130, "pads"), (190, "front"), right(480, "45.00"), right(600, "90.00")],
    [(20, "1"), (70, "Oil"), (110, "filter"), right(600, "12.50")],
    [(20, "1"), (70, "Labor"), (140, "brake"), (200, "service")],
    [(20, "1.5"), (70, "hrs"), right(480, "80.00"), right(600, "120.00")],
    [(90, "shop"), (140, "supplies"), right(600, "7.50")],
    [(300, "SUBTOTAL"), right(600, "230.00")],
    [(300, "TAX"), (340, "8%"), right(600, "18.40")],
    [(300, "TOTAL"), right(600, "248.40")],
    [(300, "VISA"), right(600, "248.40")],
]


@pytest.mark.parametrize("angle", [0.0, 2.5, -3.0])
def test_shop_invoice(angle):
    r = extract(page(SHOP, angle_deg=angle))
    assert [c.amount for c in r.charges] == [D("90.00"), D("12.50"), D("120.00")]
    assert r.charges[0].name == "Brake pads front"
    assert r.charges[0].quantity == 2 and r.charges[0].unit_price == D("45.00")
    assert r.charges[2].name == "Labor brake service"  # name on one row, numbers on the next
    assert r.charges[2].modifiers == ["shop supplies"] and r.charges[2].modifier_amounts == [D("7.50")]
    assert (r.subtotal, r.tax, r.total) == (D("230.00"), D("18.40"), D("248.40"))
    assert r.review == []


def test_group_totals_are_not_charges():
    lines = [
        [(20, "1"), (60, "Fried"), (120, "rice"), right(600, "35.000")],
        [(20, "1"), (60, "Noodles"), right(600, "30.000")],
        [(60, "FOOD"), right(560, "65.000")],
        [(20, "2"), (60, "Iced"), (110, "tea"), right(600, "20.000")],
        [(60, "BEVERAGES"), right(560, "20.000")],
        [(300, "SUBTOTAL"), right(600, "85.000")],
        [(300, "TOTAL"), right(600, "85.000")],
    ]
    r = extract(page(lines))
    assert [c.amount for c in r.charges] == [D(35000), D(30000), D(20000)]
    assert r.group_totals == [D(65000), D(20000)]
    assert r.review == []


def test_lines_that_do_not_add_up_are_flagged():
    lines = [
        [(20, "1"), (60, "Wiper"), (120, "blades"), right(600, "24.00")],
        [(20, "1"), (60, "Coolant"), right(600, "18.00")],
        [(300, "TOTAL"), right(600, "52.00")],
    ]
    r = extract(page(lines))
    assert any("add up" in x for x in r.review)


def test_total_on_the_row_below_its_label():
    lines = [
        [(20, "1"), (60, "Tire"), (110, "rotation"), right(600, "25.00")],
        [(300, "GRAND"), (360, "TOTAL")],
        [right(600, "25.00")],
    ]
    r = extract(page(lines))
    assert r.total == D("25.00") and [c.amount for c in r.charges] == [D("25.00")]
