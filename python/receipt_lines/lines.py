"""Charge lines, summary lines and the total, from rows of positioned words.

No language model and no per-shop template. The rules use only what every receipt
shares:

1. Line amounts are right-aligned in the right-most column of amounts. We find that
   column from the right edges of all amount-like words.
2. Summary rows (subtotal, tax, service, discount, total, payment, change, item
   count) are told apart from charge rows by their words in several languages, and
   by arithmetic: a row whose amount equals the sum of the charges above it is a
   subtotal even without a label.
3. Charge rows are the rows with an amount before the first summary row. A row with
   a name but no amount, followed by a row with only numbers, is one charge printed
   on two lines. An indented row without its own amount belongs to the charge above
   it (a modifier such as "extra cheese").
4. Every receipt is checked: charges must add up to the subtotal or total, and each
   line's quantity times unit price must equal its amount. A receipt that fails a
   check is flagged for review instead of being trusted.
"""
from __future__ import annotations

import itertools
import re
import statistics
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from .layout import Row, Word, group_rows
from .numbers import has_letters, is_code, is_measure, parse_amount, parse_quantity

# Words that mark summary rows. Matched as whole words on the upper-cased row text
# (with dots and colons removed), so "SUBTOTAL" never matches inside a product name.
SUMMARY_WORDS: Dict[str, Sequence[str]] = {
    "subtotal": ["SUBTOTAL", "SUB TOTAL", "SUB-TOTAL", "SUBTTL", "SUB TTL", "SUB JUMLAH", "NET SALES", "AMOUNT BEFORE TAX"],
    "summary_table": ["GST SUMMARY", "TAX SUMMARY", "VAT SUMMARY", "SST SUMMARY"],
    "tax": ["TAX", "PPN", "PB1", "PB 1", "VAT", "GST", "HST", "PST", "PAJAK", "SALES TAX", "SST", "MWST", "IVA"],
    "service": ["SERVICE", "SERVICE CHARGE", "SERV", "SVC", "SVC CHG", "S/C", "SC", "SERVICE CHG", "TIP", "GRATUITY"],
    "discount": ["DISC", "DISCOUNT", "DISKON", "POTONGAN", "VOUCHER", "PROMO", "COUPON", "SAVINGS", "MEMBER DISC"],
    "total": ["TOTAL", "GRAND TOTAL", "GRANDTOTAL", "GRAND-TOTAL", "DUE", "TL", "JUMLAH", "TOTAL BAYAR", "TOTAL DUE", "AMOUNT DUE", "BALANCE DUE", "NET TOTAL",
              "TOTAL AMOUNT", "TOTAL BELANJA", "TTL", "INVOICE TOTAL", "AMOUNT PAYABLE"],
    "payment": ["CASH", "TUNAI", "DEBIT", "CREDIT", "CARD", "VISA", "MASTER", "MASTERCARD", "BCA", "MANDIRI", "BNI", "BRI",
                "OVO", "GOPAY", "GO PAY", "DANA", "SHOPEEPAY", "QRIS", "EDC", "BAYAR", "PAID", "PAYMENT", "TENDER",
                "TENDERED", "AMEX", "E-MONEY", "EMONEY", "FLAZZ", "VOUCHER PAYMENT", "CHECK", "CHEQUE"],
    "change": ["CHANGE", "CHANGED", "CG", "KEMBALI", "KEMBALIAN", "CHANGE DUE"],
    "rounding": ["ROUNDING", "PEMBULATAN", "ROUND"],
    "count": ["ITEM", "ITEMS", "ITEM(S)", "QTY", "TOTAL QTY", "TOTAL ITEM", "JML ITEM", "JUMLAH ITEM", "NO OF ITEMS"],
}
# A heading row of a table of charges: column names, no amounts.
HEADING_WORDS = {"QTY", "QUANTITY", "DESCRIPTION", "DESC", "ITEM", "ITEMS", "PART", "PART NO", "PRICE", "UNIT",
                 "AMOUNT", "AMT", "TOTAL", "RATE", "HRS", "HOURS", "LABOR", "EXT", "EXTENDED"}
FILLER = {"X", "@", "RP", "RP.", "IDR", "$", "PCS", "PC", "EA", "=", ":", "-", "+"}
# Units written after a quantity ("1.5 hrs", "4 qt"): part of the quantity, not of a name
UNIT_WORDS = {"HRS", "HR", "HOURS", "HOUR", "H", "PCS", "PC", "EA", "EACH", "LTR", "LT", "L", "GAL", "QT", "QTS",
              "KG", "G", "LB", "LBS", "UNIT", "UNITS", "SET", "SETS", "PR", "PAIR", "BOX", "FT", "M"}


def _norm(text: str) -> str:
    t = text.upper().replace(".", "").replace(":", " ").replace("(S)", "S")
    return re.sub(r"\s+", " ", t).strip()


# whole words only; a "/" next to a word makes it part of a code ("SC/P" is a product)
_PATTERNS = {kind: re.compile(r"(?<![A-Z0-9])(?:" + "|".join(re.escape(_norm(w)) for w in sorted(ws, key=len, reverse=True)) + r")(?![A-Z0-9])")
             for kind, ws in SUMMARY_WORDS.items()}


_ALL_WORDS = {_norm(w) for ws in SUMMARY_WORDS.values() for w in ws}


def _match(kind: str, t: str) -> bool:
    """A summary word as a whole word. Joined by "/" to a word that is not itself a
    summary word, it is part of a product name or code ("SC/P", "PST/BAKSO"); joined
    to another summary word it still counts ("GST/TAX")."""
    for m in _PATTERNS[kind].finditer(t):
        after = re.match(r"\s?/\s*([A-Z0-9]*)", t[m.end():])
        before = re.search(r"([A-Z0-9]+)\s*/\s?$", t[:m.start()])
        if (after and after.group(1) not in _ALL_WORDS) or (before and before.group(1) not in _ALL_WORDS):
            continue
        return True
    return False


# Point-of-sale codes: TA1 = taxable amount (a subtotal), TX1 = the tax on it.
_CODES = [(re.compile(r"(?<![A-Z0-9])TA\d(?![A-Z0-9])"), "subtotal"), (re.compile(r"(?<![A-Z0-9])TX\d(?![A-Z0-9])"), "tax")]
# Long single-word labels, matched with one OCR mistake allowed ("SUDTOTAL" is SUBTOTAL).
_FUZZY = [(w, kind) for kind, ws in SUMMARY_WORDS.items() for w in ws if " " not in w and len(w) >= 7 and w.isalpha()]


def _one_edit(a: str, b: str) -> bool:
    """True if a and b differ by at most one inserted, deleted or changed letter."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if len(a) > len(b):
        a, b = b, a
    for i in range(len(b)):
        if a == b[:i] + b[i + 1:]:
            return True
    return False


_TAXWORD = r"(?:GST|SST|TAX|VAT|PPN|HST|PB1)"


def summary_kind(label: str) -> Optional[str]:
    """Which summary row a label is, or None for a charge or text row."""
    t = _norm(label)
    if not t:
        return None
    # totals that name the tax: "TOTAL INCL GST" is the total, "TOTAL EXCL GST" the subtotal,
    # "TOTAL GST" the tax; "TOTAL ROUNDED" is the total after rounding
    if re.search(r"\bTOTAL\b|\bAMOUNT\b|\bSALES\b", t):
        if re.search(r"\bINCL?(USIVE|UDING|UDED|UDES?)?\b|\bINC\b|\bWITH\b", t) and re.search(_TAXWORD, t):
            return "total"
        if re.search(r"\bEXCL?(USIVE|UDING|UDED)?\b|\bEXC\b|\bBEFORE\b|\bW/?O\b|\bWITHOUT\b", t) and re.search(_TAXWORD, t):
            return "subtotal"
        if re.search(r"\bROUNDED\b|\bAFTER\s+(ADJ|ROUND)", t):
            return "total"
    for kind in ("summary_table", "subtotal", "change", "rounding", "discount", "count", "payment", "service", "tax", "total"):
        if _match(kind, t):
            if kind == "count" and _match("total", t) and not re.search(r"\b(QTY|ITEMS?)\b", t):
                continue
            return kind
    for pattern, kind in _CODES:
        if pattern.search(t):
            return kind
    for word in t.split():
        if len(word) >= 7:
            for key, kind in _FUZZY:
                if word != key and _one_edit(word, key):
                    return kind
    return None


@dataclass
class Token:
    word: Word
    amount: Optional[Decimal]
    qty: Optional[int]

    @property
    def text(self) -> str:
        return self.word.text


@dataclass
class Charge:
    name: str
    amount: Optional[Decimal]
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    code: Optional[str] = None
    discount: Optional[Decimal] = None
    modifiers: List[str] = field(default_factory=list)
    modifier_amounts: List[Decimal] = field(default_factory=list)  # priced add-ons printed under the line
    rows: List[int] = field(default_factory=list)  # row numbers, for tracing a value back to the page

    @property
    def line_total(self) -> Decimal:
        return (self.amount or Decimal(0)) + sum(self.modifier_amounts, Decimal(0)) + (self.discount or Decimal(0))


@dataclass
class Receipt:
    charges: List[Charge]
    subtotal: Optional[Decimal] = None
    tax: Optional[Decimal] = None
    service: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    other: Optional[Decimal] = None  # amounts below the lines whose label is not known (fees, "INC(+)"), part of the total
    total: Optional[Decimal] = None
    item_count: Optional[int] = None
    group_totals: List[Decimal] = field(default_factory=list)  # e.g. FOOD / BEVERAGES totals above the subtotal
    review: List[str] = field(default_factory=list)  # why a person should check it; empty = all checks pass
    notes: List[str] = field(default_factory=list)  # worth knowing, but the numbers agree

    def to_dict(self) -> dict:
        d = asdict(self)

        def conv(x):
            if isinstance(x, Decimal):
                return str(x)
            if isinstance(x, list):
                return [conv(v) for v in x]
            if isinstance(x, dict):
                return {k: conv(v) for k, v in x.items()}
            return x
        return conv(d)


def _tokens(row: Row, cents: bool = False) -> List[Token]:
    """Words of a row, read as amounts and quantities.

    cents: the document writes amounts with two decimals (15.00), so a plain integer
    such as 2230 or 40170 is a time, a postcode or a code, not money.
    """
    out = []
    for w in row.words:
        a = parse_amount(w.text)
        if cents and a is not None and a != 0 and not re.search(r"[.,]\d{1,2}$", w.text.strip().rstrip(".,:;-")):
            a = None
        out.append(Token(w, a, parse_quantity(w.text)))
    return out


def _uses_cents(rows: Sequence[Row]) -> bool:
    """True if most amounts on the page end in two decimals (15.00, 1,234.50)."""
    amounts = [w.text.strip().rstrip(".,:;-") for r in rows for w in r.words if parse_amount(w.text) not in (None,)]
    if len(amounts) < 3:
        return False
    cents = sum(1 for a in amounts if re.search(r"(?<![.,]\d{3})[.,]\d{2}$", a) and not re.search(r"[.,]\d{3}$", a))
    return cents >= 0.6 * len(amounts)


def _amount_column(rows: Sequence[Row], tol: float, cents: bool = False):
    """The column of line amounts as a line x = a + b*y through the amounts' right edges.

    Photos taken at an angle make a printed column lean, so we fit a line (allowing a
    lean of up to about 20 degrees) through the right-most amount of each row and keep
    the line that passes within tol of the most rows, preferring the one furthest right.
    Returns (a, b), or None if the page has no amounts.
    """
    pts = []
    for r in rows:
        xs = [t.word.x1 for t in _tokens(r, cents) if t.amount is not None]
        if xs:
            pts.append((r.cy, max(xs)))
    if not pts:
        return None
    def best_of(cands):
        best = None
        for a, b in cands:
            inl = [x for y, x in pts if abs(x - (a + b * y)) <= tol]
            score = (len(inl), sum(inl) / len(inl) if inl else 0)
            if best is None or score > best[0]:
                best = (score, (a, b))
        return best

    upright = best_of([(x, 0.0) for _, x in pts])
    leaning = []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            (y1, x1), (y2, x2) = pts[i], pts[j]
            if abs(y2 - y1) > 1e-6:
                b = (x2 - x1) / (y2 - y1)
                if 0 < abs(b) <= 0.36:
                    leaning.append((x1 - b * y1, b))
    lean = best_of(leaning) if leaning else None
    # a leaning column must explain clearly more rows than an upright one
    if lean is not None and lean[0][0] >= upright[0][0] + max(2, 0.2 * upright[0][0]):
        return lean[1]
    return upright[1]


def _qty_value(t: Token) -> Optional[Decimal]:
    """A quantity a number word can be: 2, 2x, 2.00, 1.5, 0.264X, 1.5kg."""
    if t.qty is not None:
        return Decimal(t.qty)
    m = re.match(r"^(\d{1,4}(?:[.,]\d{1,3})?)\s*(?:[xX×]|kg|KG|Kg|g|L|l|lt|LT|ltr)?$", t.text.strip())
    if m:
        try:
            v = Decimal(m.group(1).replace(",", "."))
        except Exception:
            return None
        return v if 0 < v < 1000 else None
    return None


def _numbers_of_line(name_toks: List[Token], nums: List[Token], same_row: bool, char_w: float,
                     amount: Optional[Decimal] = None):
    """Quantity, unit price and item code from the number words of one charge.

    same_row: the name is on the same row as the amount, so a number left of the name
    is a quantity or a code and the numbers right of it are quantity and unit price.
    Otherwise (a charge printed on two lines) every number of the amount row counts.
    When a quantity times a unit price gives the line amount, that pair wins.
    """
    qty = unit = code = None
    if same_row and name_toks:
        first_x, last_x = name_toks[0].word.x0, name_toks[-1].word.x1
        left = [t for t in nums if t.word.x1 <= first_x + 0.5 * char_w]
        right = [t for t in nums if t.word.x0 >= last_x - 0.5 * char_w]
    else:
        left, right = [], list(nums)
    for t in left:
        if is_code(t.text) and code is None:
            code = t.text
        elif qty is None and _qty_value(t) is not None:
            qty = _qty_value(t)
    qs = [(t, _qty_value(t)) for t in right if _qty_value(t) is not None]
    us = [(t, t.amount) for t in right if t.amount is not None and t.amount > 0]
    if amount is not None:
        pairs = ([(None, qty)] if qty is not None else []) + qs
        for tq, q in pairs:
            for tu, u in us:
                if tu is not tq and q * u == amount:
                    return q, u, code
    for t, q in qs:
        if qty is None and t.qty is not None:
            qty = q
    for t, u in us:
        if any(ch in t.text for ch in ".,@") and (t.qty is None or qty is not None):
            unit = u
            break
    if qty is None and qs and not us:
        qty = qs[0][1]
    return qty, unit, code


@dataclass
class _Line:
    """One row, read: its label words, its amount word (in the amount column) and other numbers."""
    idx: int
    row: Row
    label: List[Token]
    amt: Optional[Token]
    nums: List[Token]
    kind: Optional[str]

    @property
    def amount(self) -> Optional[Decimal]:
        return self.amt.amount if self.amt else None

    @property
    def text(self) -> str:
        return " ".join(t.text for t in self.label)

    @property
    def x0(self) -> float:
        """Left edge of the row's text, a leading quantity or code included."""
        return self.row.x0

    def qty(self) -> Optional[int]:
        return next((t.qty for t in self.nums if t.qty is not None), None)


def _read_lines(rows: Sequence[Row], tol_chars: float, tol_width: float) -> tuple:
    width = max(r.x1 for r in rows) - min(r.x0 for r in rows)
    char_w = statistics.median(w.width / max(1, len(w.text)) for r in rows for w in r.words)
    tol = max(tol_chars * char_w, tol_width * width, 3.0)
    cents = _uses_cents(rows)
    col = _amount_column(rows, tol, cents)
    lines = []
    for i, r in enumerate(rows):
        toks = _tokens(r, cents)
        amt = None
        if col is not None:
            edge = col[0] + col[1] * r.cy
            cands = [t for t in toks if t.amount is not None and t.word.x1 >= edge - tol]
            if cands:
                amt = max(cands, key=lambda t: t.word.x1)
        label = [t for t in toks if t is not amt and has_letters(t.text) and t.qty is None and not is_measure(t.text)
                 and _norm(t.text) not in FILLER]
        nums = [t for t in toks if t is not amt and t not in label]
        if label and nums and all(_norm(t.text) in UNIT_WORDS for t in label):
            label = []  # only units next to numbers ("1.5 hrs 80.00 120.00"): no name on this row
        for t in list(label):
            before = [u for u in nums if 0 <= t.word.x0 - u.word.x1 <= 1.2 * char_w]
            if _norm(t.text) in UNIT_WORDS and before and t is not label[0]:
                label.remove(t)  # "4 qt": the unit of a quantity
        if label:
            # numbers inside a name, or right after it with a normal word gap, are part of it
            # ("PAKET DOSIRAK 3", "REGAL MARIE 125 GR", "TAKOYAKI 12PCS"); a quantity or
            # price column sits further away
            grown = True
            while grown:
                grown = False
                lo, hi = label[0].word.x0, label[-1].word.x1
                for t in list(nums):
                    inside = lo < t.word.x0 < hi
                    close = 0 <= t.word.x0 - hi <= 1.2 * char_w and not any(ch in t.text for ch in ".,@")
                    if (inside or close) and not (t.amount is not None and any(ch in t.text for ch in ".,")):
                        nums.remove(t)
                        label.append(t)
                        label.sort(key=lambda u: u.word.x0)
                        grown = True
        kind = summary_kind(" ".join(t.text for t in label) if label else r.text)
        if kind in ("service", "tax", "discount", "payment", "change", "rounding") and label and any(
                t.qty is not None and t.word.x1 <= label[0].word.x0 for t in nums):
            kind = None  # a quantity before the name: a charge whose name looks like a label
        lines.append(_Line(i, r, label, amt, nums, kind))
    return lines, char_w


_LEAD = ("-", "+", "*", ">", "#")
# A part number in its own column before the description: letters and digits, no spaces ("ABP-N82", "R955300")
_CODE_LIKE = re.compile(r"(?=[A-Z0-9\-./]*\d)(?=[A-Z0-9\-./]*[A-Z])[A-Z0-9][A-Z0-9\-./]{3,}")
# A part number on its own row under its line: "PN: TSE3030L", "PART # 4707Q", "SKU 1234"
_PART_NO = re.compile(r"^(?:P/?N|PART\s*(?:NO|NUMBER|#)?|SKU|ITEM\s*(?:NO|#))\s*[.:#]?\s*([A-Z0-9][A-Z0-9\-./]{2,})$", re.I)


def _continue_name(charge: Charge, line: "_Line") -> None:
    """A name-only row right below a charge and in line with it: the rest of its name.

    Rows that start with a bullet or an equals sign are add-ons, not name lines.
    """
    if line.text.startswith(_LEAD + ("=",)) or not charge.name:
        charge.modifiers.append(line.text)
    else:
        charge.name = f"{charge.name} {line.text}"
    charge.rows.append(line.idx)


def extract(words: Sequence[Word], tol_chars: float = 3.0, tol_width: float = 0.05) -> Receipt:
    """Read the charge lines, the summary values and the total from OCR words.

    tol_chars, tol_width: how far (in character widths, or as a share of the page
    width, whichever is larger) an amount's right edge may sit left of the amount
    column and still count as a line amount.
    """
    rows = group_rows(words)
    if not rows:
        return Receipt([], review=["no text"])
    L, char_w = _read_lines(rows, tol_chars, tol_width)

    receipt = Receipt([])
    charges: List[Charge] = []
    totals: List[Decimal] = []  # amounts of rows labelled total, in order
    after: List[Decimal] = []  # amounts of unlabelled rows below the charges
    payments: List[Decimal] = []  # amounts paid (cash, card ...), which often repeat the total
    rounding: List[Decimal] = []  # rounding adjustments printed after the total
    paid = False
    in_items = True
    pending_name: Optional[_Line] = None  # a name with no amount, waiting for its numbers row
    pending_nums: Optional[tuple] = None  # (qty, unit price) printed above the line they belong to
    last_name_x0: Optional[float] = None
    group_start = 0  # first charge after the last group total
    far_rows: List[tuple] = []  # (position among the charges, amount, label) of rows printed at the totals' column

    def summary(kind: str, amount: Optional[Decimal], line: _Line) -> None:
        nonlocal paid, in_items
        if kind == "discount" and in_items and charges and amount is not None:
            charges[-1].discount = (charges[-1].discount or Decimal(0)) + amount
            return
        if charges:
            in_items = False
        if kind == "count":
            q = line.qty()
            if q is None and line.amt is not None:
                q = parse_quantity(line.amt.text)
            if receipt.item_count is None:
                receipt.item_count = q
            # "TOTAL (Qty 1.00) 30,000": a count and the total on one row
            if (amount is not None and line.amt is not None and _match("total", _norm(line.text)) and not paid
                    and (parse_quantity(line.amt.text) is None or line.qty() is not None)):
                totals.append(amount)
            return
        if kind == "rounding" and amount is not None and totals and not paid:
            rounding.append(amount)
        if kind in ("payment", "change", "rounding") or amount is None:
            paid = paid or kind in ("payment", "change")
            if kind == "payment" and amount is not None:
                payments.append(amount)
            return
        if kind == "subtotal" and receipt.subtotal is None:
            receipt.subtotal = amount
        elif kind == "tax":
            receipt.tax = (receipt.tax or Decimal(0)) + amount
        elif kind == "service":
            receipt.service = (receipt.service or Decimal(0)) + amount
        elif kind == "discount":
            receipt.discount = (receipt.discount or Decimal(0)) + amount
        elif kind == "total" and (not paid or not totals):
            totals.append(amount)

    i = 0
    while i < len(L):
        r = L[i]
        nxt = L[i + 1] if i + 1 < len(L) else None
        upper = {_norm(t.text) for t in r.label}
        # a table heading (two or more column names, no numbers): charges start below it
        if not charges and r.amount is None and len(upper & HEADING_WORDS) >= 2 and not r.nums:
            pending_name = pending_nums = None
            i += 1
            continue
        # a summary label and its amount printed (or read) on two rows
        if r.kind and r.kind != "count" and r.amount is None and nxt and not nxt.label and nxt.amount is not None:
            summary(r.kind, nxt.amount, nxt)
            i += 2
            continue
        if (not r.label and r.amount is not None and pending_name is None and nxt and nxt.kind
                and nxt.kind != "count" and nxt.amount is None):
            summary(nxt.kind, r.amount, nxt)
            i += 2
            continue
        if r.kind == "summary_table" and (totals or paid):
            break  # a GST/VAT summary table below the receipt repeats amounts; stop reading
        if r.kind and (r.amount is not None or r.kind == "count"):
            summary(r.kind, r.amount, r)
            i += 1
            continue
        if not in_items:
            if r.amount is not None and r.amount > 0:
                after.append(r.amount)
            i += 1
            continue

        indented = last_name_x0 is not None and r.label and r.x0 > last_name_x0 + 1.5 * char_w
        if r.amount is None:
            # a label with an amount left of the amount column that equals the lines since
            # the last group: a group total such as "FOOD 65.000"
            side = [t.amount for t in r.nums if t.amount is not None and any(ch in t.text for ch in ".,")]
            if r.label and side and charges and len(charges) > group_start:
                run = sum((c.line_total for c in charges[group_start:]), Decimal(0))
                if side[-1] == run and run != 0:
                    receipt.group_totals.append(side[-1])
                    group_start = len(charges)
                    pending_name = None
                    i += 1
                    continue
            if r.label:
                prev = charges[-1] if charges else None
                if prev is not None and not prev.name and prev.rows[-1] == i - 1 and pending_name is None:
                    prev.name = r.text  # the name printed just below its numbers
                    prev.rows.append(i)
                    last_name_x0 = r.x0
                elif (prev is not None and pending_name is None and prev.code is None and prev.rows[-1] == i - 1
                      and (m := _PART_NO.match(r.row.text.strip())) and any(ch.isdigit() for ch in m.group(1))):
                    prev.code = m.group(1)
                    prev.rows.append(i)
                elif prev is not None and indented and pending_name is None:
                    prev.modifiers.append(r.text)  # e.g. "WELL DONE" under a steak
                    prev.rows.append(i)
                else:
                    if pending_name is not None and prev is not None:
                        _continue_name(prev, pending_name)
                    pending_name = r
            elif r.nums:
                q = r.qty()
                unit = next((t.amount for t in r.nums if t.amount is not None and t.amount > 0), None)
                if q is not None or unit is not None:
                    pending_nums = (q, unit)  # quantity and unit price above their line
            i += 1
            continue

        amount = r.amount
        if amount < 0 and charges:
            charges[-1].discount = (charges[-1].discount or Decimal(0)) + amount
            i += 1
            continue
        # numbers only, and quantity x this amount is the next line's amount: it is the
        # quantity and unit price of the next line, printed above it
        if not r.label and pending_name is None and nxt and nxt.label and nxt.amount is not None:
            q = r.qty()
            if q and q * amount == nxt.amount:
                pending_nums = (q, amount)
                i += 1
                continue
        # a priced add-on under a line: indented, or starting with - or +. A label that starts
        # closer to the amount column than to the names ("PARTS 244.40" in a totals block) is not one.
        far = indented and r.amt is not None and r.x0 > last_name_x0 + 0.4 * (r.amt.word.x0 - last_name_x0)
        if far and r.label and charges and pending_name is None and r.qty() is None:
            far_rows.append((len(charges), amount, r.text, i))
            i += 1
            continue
        if r.label and charges and pending_name is None and (indented or (r.text.startswith(_LEAD) and r.x0 >= (last_name_x0 or 0) - char_w)):
            charges[-1].modifiers.append(r.text)
            charges[-1].modifier_amounts.append(amount)
            charges[-1].rows.append(i)
            i += 1
            continue

        names, row_nums, rows_used, same_row = r.label, r.nums, [i], bool(r.label)
        q0 = code0 = None
        if not names and pending_name is not None:
            names, rows_used = pending_name.label, [pending_name.idx, i]
            if pending_name.nums:
                q0, _, code0 = _numbers_of_line(names, pending_name.nums, True, char_w)
        elif names and pending_name is not None and charges:
            _continue_name(charges[-1], pending_name)  # the waiting name had no numbers of its own
        pending_name = None
        if not names and len(charges) >= 2 and sum(c.line_total for c in charges) == amount:
            receipt.subtotal = amount  # an unlabelled row equal to the sum of the charges above
            in_items = False
            i += 1
            continue
        code_col = None
        if (same_row and len(names) >= 2 and _CODE_LIKE.fullmatch(names[0].text)
                and names[1].word.x0 - names[0].word.x1 >= 2 * char_w):
            code_col, names = names[0].text, names[1:]  # a part-number column before the description
        qty, unit, code = _numbers_of_line(names, row_nums, same_row, char_w, amount)
        if q0 is not None and (qty is None or (unit is not None and q0 * unit == amount)):
            qty = q0
        if pending_nums is not None:
            qty = qty if qty is not None else pending_nums[0]
            unit = unit if unit is not None else pending_nums[1]
            pending_nums = None
        code = code or code0 or code_col
        charges.append(Charge(name=" ".join(t.text for t in names).strip(), amount=amount, quantity=qty,
                              unit_price=unit, code=code, rows=rows_used))
        if names:
            # with a part-number column, a description that wraps starts under the description
            last_name_x0 = names[0].word.x0 if code_col else min(r.x0, names[0].word.x0)
        i += 1

    if far_rows:
        _far_rows(receipt, charges, far_rows)
    if totals:
        receipt.total = totals[-1]  # "TOTAL" then "GRAND TOTAL": the last one before payment
        if len(totals) > 2 and _splits(charges, totals[:-1]):
            receipt.group_totals.extend(totals[:-1])  # "PARTS TOTAL", "LABOR TOTAL", then "INVOICE TOTAL"
        elif receipt.subtotal is None and len(totals) > 1:
            receipt.subtotal = totals[0]
        if rounding:
            rounded = receipt.total + sum(rounding, Decimal(0))
            if rounded in after:
                receipt.notes.append(f"total {receipt.total} rounded to {rounded}")
                receipt.total = rounded  # the rounded amount printed below "ROUNDING"
    receipt.charges = charges
    _reconcile(receipt, after, payments)
    _check(receipt)
    return receipt


def _sum(cs: Sequence[Charge]) -> Decimal:
    return sum((c.line_total for c in cs), Decimal(0))


def _far_rows(receipt: Receipt, charges: List[Charge], far_rows: Sequence[tuple]) -> None:
    """Rows with an amount whose label is printed out at the totals' column, not under the names.

    Below the last line they are group totals ("PARTS 244.40", "LABOR 362.50") when the
    lines split into runs that add up to them, else other charges such as fees; between
    lines, a row equal to the lines since the last such row is a group total. Any other
    row is read as a charge after all.
    """
    n = len(charges)
    tail = [f for f in far_rows if f[0] == n]
    if tail and len(tail) == len(far_rows):
        amounts = [f[1] for f in tail]
        # the group totals may be listed in another order than their lines (LABOR lines first, PARTS total first)
        if len(amounts) >= 2 and any(_splits(charges, p) for p in itertools.permutations(amounts[:5])) and len(amounts) <= 5:
            receipt.group_totals.extend(amounts)
        else:
            receipt.other = sum(amounts, Decimal(0))
            receipt.notes.append("amounts below the lines, without a known label, counted as other charges: "
                                 + ", ".join(f"{f[2]} {f[1]}" for f in tail))
        return
    start, back = 0, []
    for pos, amount, label, idx in far_rows:
        if pos > start and _sum(charges[start:pos]) == amount:
            receipt.group_totals.append(amount)
            start = pos
        else:
            back.append(Charge(name=label, amount=amount, rows=[idx]))
            back[-1].rows.append(-pos - 1)  # remember the position; removed below
    for c in reversed(back):
        pos = -c.rows.pop() - 1
        charges.insert(pos, c)


def _splits(cs: Sequence[Charge], groups: Sequence[Decimal]) -> bool:
    """True if the lines, in order, split into runs that add up to each group total."""
    i = 0
    for g in groups:
        run, start = Decimal(0), i
        while i < len(cs) and run != g:
            run += cs[i].line_total
            i += 1
        if run != g or i == start:
            return False
    return i == len(cs)


def _reconcile(receipt: Receipt, after: Sequence[Decimal], payments: Sequence[Decimal] = ()) -> None:
    """Use the receipt's own arithmetic to fix what the layout alone cannot decide.

    - Group totals (FOOD, BEVERAGES ... above the subtotal) look like charges. If the
      last k lines add up to the subtotal and so do the lines above them, the last k
      lines are group totals, not charges.
    - An unlabelled amount below the charges that equals subtotal + tax + service +
      discount is the total.
    """
    extras = sum((x or Decimal(0)) for x in (receipt.tax, receipt.service, receipt.discount, receipt.other))
    target = receipt.subtotal
    if target is None and receipt.total is not None:
        target = receipt.total - extras
    cs = receipt.charges
    if target is not None and cs and _sum(cs) != target:
        # group totals printed between the charges: a line with no quantity whose amount
        # equals the lines since the previous group total
        groups, kept, run = [], [], Decimal(0)
        for c in cs:
            if kept and c.quantity is None and c.amount is not None and c.amount == run and run != 0:
                groups.append(c)
                run = Decimal(0)
            else:
                kept.append(c)
                run += c.line_total
        if groups and _sum(kept) == target:
            receipt.group_totals = [c.amount for c in groups]
            receipt.charges = cs = kept
    if target is not None and cs and _sum(cs) != target:
        for k in range(1, min(4, len(cs) - 1) + 1):
            head, tail = cs[:-k], cs[-k:]
            if _sum(head) == target and _sum(tail) == target:
                receipt.group_totals = [c.amount for c in tail]
                receipt.charges = head
                break
        else:
            for j, c in enumerate(cs):  # a nameless stray amount whose removal makes the lines add up
                if not c.name and _sum(cs) - c.line_total == target:
                    receipt.charges = cs[:j] + cs[j + 1:]
                    break
    if receipt.total is None and (after or payments):
        base = receipt.subtotal if receipt.subtotal is not None else _sum(receipt.charges)
        expected = base + extras
        # an unlabelled amount, or the amount paid by card, that equals the computed total
        if expected in after or expected in payments:
            receipt.total = expected
            receipt.notes.append("total read from the arithmetic (subtotal + tax + service), not from a labelled total row")


def _check(receipt: Receipt) -> None:
    """Flag receipts whose numbers do not agree with each other."""
    review = receipt.review
    if not receipt.charges:
        review.append("no charge lines found")
        return
    lines = _sum(receipt.charges)
    if any(c.amount is None for c in receipt.charges):
        review.append("a charge line has no amount")
    target = receipt.subtotal
    if target is None and receipt.total is not None:
        extras = sum((x or Decimal(0)) for x in (receipt.tax, receipt.service, receipt.discount, receipt.other))
        target = receipt.total - extras
    if receipt.total is None:
        review.append("no total found")
    if target is None:
        review.append("no subtotal or total to check the lines against")
    elif lines != target:
        review.append(f"charge lines add up to {lines}, not {target}")
    for n, c in enumerate(receipt.charges, 1):
        if c.quantity and c.unit_price and c.amount is not None and c.quantity * c.unit_price != c.amount:
            review.append(f"line {n}: {c.quantity} x {c.unit_price} is not {c.amount}")
        if c.amount == 0:
            receipt.notes.append(f"line {n} ({c.name or 'no name'}) has amount 0: a free item or an add-on")
        if not c.name:
            review.append(f"line {n} has no name")
    if receipt.item_count is not None:
        qty_sum = sum(c.quantity or 1 for c in receipt.charges)
        if receipt.item_count not in (qty_sum, len(receipt.charges)):
            review.append(f"the receipt counts {receipt.item_count} items, the lines {qty_sum}")
