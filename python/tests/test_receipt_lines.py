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


def test_words_from_line_splits_a_text_line():
    from receipt_lines import words_from_line
    ws = words_from_line("TOTAL: 9.00", 100, 10, 210, 30)
    assert [w.text for w in ws] == ["TOTAL:", "9.00"]
    assert ws[0].x0 == 100 and ws[-1].x1 == 210 and ws[1].x0 > ws[0].x1


def header_page(lines):
    from receipt_lines import words_from_line
    words = []
    for r, text in enumerate(lines):
        words += words_from_line(text, 40, 20 + 30 * r, 40 + 10 * len(text), 40 + 30 * r)
    return words


def test_shop_name_date_and_invoice_number():
    from receipt_lines import read_header
    h = read_header(header_page([
        "*** COPY ***", "OJC MARKETING SDN BHD", "ROC NO: 538358-H", "NO 2 & 4, JALAN BAYU 4",
        "TEL:07-388 2218", "TAX INVOICE", "INVOICE NO : PEGIV-1030765", "DATE : 15/01/2019 11:05",
    ]))
    assert h.shop_name == "OJC MARKETING SDN BHD"
    assert h.date == "15/01/2019"
    assert h.invoice_number == "PEGIV-1030765"


def test_shop_name_on_two_lines_and_registration_number():
    from receipt_lines import read_header
    h = read_header(header_page(["NANDO'S CHICKENLAND MALAYSIA", "SDN BHD (284583-M)", "LOT 1-2, JALAN 1", "28 MAR 18"]))
    assert h.shop_name == "NANDO'S CHICKENLAND MALAYSIA SDN BHD"
    assert h.date == "28 MAR 18"


@pytest.mark.parametrize("text, dmy", [("15/01/2019", (15, 1, 2019)), ("12/28/2017", (28, 12, 2017)),
                                       ("2018-03-23", (23, 3, 2018)), ("27 MAR 2018", (27, 3, 2018)),
                                       ("Mar 5, 2026", (5, 3, 2026)), ("43-45-47", None)])
def test_dates(text, dmy):
    from receipt_lines.header import parse_date
    assert parse_date(text) == dmy


def test_total_named_with_its_tax_and_rounding():
    lines = [
        [(20, "1"), (60, "Notebook"), right(600, "8.49")],
        [(300, "TOTAL"), (360, "EXCL"), (410, "GST"), right(600, "8.49")],
        [(300, "GST"), (340, "6%"), right(600, "0.51")],
        [(300, "TOTAL"), (360, "INCL"), (410, "GST"), right(600, "9.00")],
        [(300, "CASH"), right(600, "50.00")],
    ]
    r = extract(page(lines))
    assert (r.subtotal, r.tax, r.total) == (D("8.49"), D("0.51"), D("9.00"))
    assert r.review == []


# US truck repair paperwork: repair orders, tire invoices and parts counter invoices
REPAIR_ORDER = [
    [(40, "LONE"), (100, "STAR"), (160, "TRUCK"), (230, "REPAIR"), (300, "LLC")],
    [(40, "4200"), (90, "I-35"), (140, "SOUTH,"), (210, "DALLAS"), (280, "TX"), (310, "75241")],
    [(40, "PHONE"), (100, "(214)"), (160, "555-0182")],
    [(40, "REPAIR"), (110, "ORDER"), (400, "INVOICE"), (480, "#:"), (510, "0458821")],
    [(400, "DATE:"), (460, "12/18/2026")],
    [(40, "CUSTOMER:"), (140, "ACME"), (190, "FREIGHT"), (270, "LLC"), (400, "UNIT"), (450, "#:"), (480, "1043")],
    [(40, "COMPLAINT:"), (150, "LEFT"), (200, "REAR"), (250, "BRAKE"), (310, "CHAMBER"), (390, "LEAKING")],
    [(40, "QTY"), (90, "DESCRIPTION"), (420, "PRICE"), right(640, "AMOUNT")],
    [(40, "2.5"), (90, "LABOR"), (150, "-"), (170, "REPLACE"), (250, "BRAKE"), (310, "CHAMBER"), (420, "145.00"), right(640, "362.50")],
    [(40, "2"), (90, "BRAKE"), (150, "CHAMBER"), (230, "3030"), (420, "89.95"), right(640, "179.90")],
    [(90, "PN:"), (130, "TSE3030L")],
    [(40, "1"), (90, "SLACK"), (150, "ADJUSTER"), (420, "64.50"), right(640, "64.50")],
    [(40, "1"), (90, "SHOP"), (140, "SUPPLIES"), right(640, "28.40")],
    [(40, "1"), (90, "ENVIRONMENTAL"), (230, "FEE"), right(640, "5.00")],
    [(400, "PARTS"), right(640, "244.40")],
    [(400, "LABOR"), right(640, "362.50")],
    [(400, "MISC"), right(640, "33.40")],
    [(400, "SUBTOTAL"), right(640, "640.30")],
    [(400, "SALES"), (460, "TAX"), (500, "8.25%"), right(640, "20.16")],
    [(400, "TOTAL"), (460, "DUE"), right(640, "660.46")],
]


def test_repair_order_with_group_totals_and_a_part_number_row():
    from receipt_lines import read_header
    words = page(REPAIR_ORDER)
    r = extract(words)
    assert [c.amount for c in r.charges] == [D("362.50"), D("179.90"), D("64.50"), D("28.40"), D("5.00")]
    assert r.charges[0].quantity == D("2.5") and r.charges[0].unit_price == D("145.00")
    assert r.charges[1].code == "TSE3030L" and r.charges[1].name == "BRAKE CHAMBER 3030"
    assert sorted(r.group_totals) == [D("33.40"), D("244.40"), D("362.50")]  # PARTS, LABOR, MISC
    assert (r.subtotal, r.tax, r.total) == (D("640.30"), D("20.16"), D("660.46"))
    assert r.review == []
    h = read_header(words)
    assert (h.shop_name, h.date, h.invoice_number) == ("LONE STAR TRUCK REPAIR LLC", "12/18/2026", "0458821")


def test_tire_invoice_excise_tax_line_and_totals_per_group():
    r = extract(page([
        [(40, "SOUTHERN"), (130, "TIRE"), (180, "MART")],
        [(40, "QTY"), (90, "DESCRIPTION"), (450, "PRICE"), right(640, "EXT")],
        [(40, "4"), (90, "BRIDGESTONE"), (210, "M726"), (260, "11R22.5"), (450, "389.00"), right(640, "1,556.00")],
        [(40, "4"), (90, "FEDERAL"), (170, "EXCISE"), (240, "TAX"), (450, "18.42"), right(640, "73.68")],
        [(40, "4"), (90, "MOUNT"), (150, "&"), (170, "BALANCE"), (450, "25.00"), right(640, "100.00")],
        [(40, "4"), (90, "TIRE"), (140, "DISPOSAL"), (450, "3.50"), right(640, "14.00")],
        [(400, "PARTS"), (460, "TOTAL"), right(640, "1,629.68")],
        [(400, "LABOR"), (460, "TOTAL"), right(640, "114.00")],
        [(400, "SALES"), (460, "TAX"), right(640, "128.37")],
        [(400, "INVOICE"), (480, "TOTAL"), right(640, "1,872.05")],
    ]))
    # the excise tax per tire is a charge line: it has a quantity
    assert [c.amount for c in r.charges] == [D("1556.00"), D("73.68"), D("100.00"), D("14.00")]
    assert r.group_totals == [D("1629.68"), D("114.00")]
    assert (r.subtotal, r.tax, r.total) == (None, D("128.37"), D("1872.05"))
    assert r.review == []


def test_parts_invoice_with_a_part_number_column_and_a_wrapped_description():
    from receipt_lines import read_header
    words = page([
        [(40, "FLEETPRIDE"), (160, "#212")],
        [(40, "INVOICE:"), (130, "88123004"), (400, "DATE:"), (460, "DEC"), (500, "21,"), (540, "2026")],
        [(40, "PART"), (90, "NUMBER"), (180, "DESCRIPTION"), (380, "QTY"), (430, "UNIT"), right(640, "EXTENDED")],
        [(40, "ABP-N82"), (180, "BRAKE"), (240, "SHOE"), (290, "KIT"), (380, "2"), (430, "112.40"), right(640, "224.80")],
        [(180, "4707Q"), (240, "W/"), (270, "HARDWARE")],
        [(40, "R955300"), (180, "BRAKE"), (240, "VALVE"), (380, "1"), (430, "58.99"), right(640, "58.99")],
        [(40, "FREIGHT"), (180, "FREIGHT"), right(640, "12.50")],
        [(380, "SUBTOTAL"), right(640, "296.29")],
        [(380, "TAX"), right(640, "24.45")],
        [(380, "TOTAL"), right(640, "320.74")],
    ])
    r = extract(words)
    assert [(c.code, c.name, c.amount) for c in r.charges] == [
        ("ABP-N82", "BRAKE SHOE KIT 4707Q W/ HARDWARE", D("224.80")),
        ("R955300", "BRAKE VALVE", D("58.99")), (None, "FREIGHT FREIGHT", D("12.50"))]
    assert r.charges[0].quantity == 2 and r.charges[0].unit_price == D("112.40")
    assert r.review == []
    h = read_header(words)
    assert (h.shop_name, h.date, h.invoice_number) == ("FLEETPRIDE #212", "DEC 21, 2026", "88123004")


def test_amount_at_the_totals_column_with_an_unknown_label():
    r = extract(page([
        [(20, "1"), (60, "NOODLE"), (130, "SOUP"), right(600, "36.00")],
        [(400, "INC(+)"), right(600, "3.60")],
        [(400, "TOTAL"), right(600, "39.60")],
    ]))
    assert [c.amount for c in r.charges] == [D("36.00")]
    assert (r.other, r.total) == (D("3.60"), D("39.60"))
    assert r.review == [] and r.notes
