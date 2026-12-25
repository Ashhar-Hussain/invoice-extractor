"""Shop name, date and invoice number from the top of a receipt or invoice.

The shop name is the line near the top that looks most like a business name: mostly
letters, often with a company word (SDN BHD, LTD, LLC, TRADING, AUTO, TIRE ...), and
not a receipt title, an address, a phone number or a registration number. A name
split over two lines ("XYZ AUTO PARTS" / "SDN BHD") is joined. The date is the first
date on a row labelled DATE, else the first date on the page. The invoice number
follows a label such as INVOICE NO, RECEIPT #, R/O or BILL NO.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .layout import Row, Word, group_rows

_COMPANY = re.compile(
    r"\b(SDN\.?\s*BHD|BHD|S/B|ENTERPRISES?|TRADING|RESTAURANT|RESTORAN|CAFE|BAKERY|STORES?|MART|SUPERMARKET|"
    r"HYPERMARKET|HARDWARE|PHARMACY|MOTORS?|AUTO|AUTOMOTIVE|TIRES?|TYRES?|GARAGE|REPAIRS?|LLC|INC|LTD|LIMITED|"
    r"CORP(ORATION)?|COMPANY|GROUP|INDUSTRIES|PLT|STATIONERY|BOOKS?|TRUCKS?|DIESEL|FLEET|PARTS|LUBE|SUPPLY|"
    r"SUPPLIES|CENTRE|CENTER|KEDAI|FOOD|MARKETING|HOLDINGS|SERVICES|ELECTRICAL|ENGINEERING|DISTRIBUTORS?)\b")
_TITLE = re.compile(r"\b(TAX\s+INVOICE|INVOICE|RECEIPT|COPY|CASH\s+SALES?|CASH\s+BILL|BILL|SIMPLIFIED|OFFICIAL|"
                    r"QUOTATION|ESTIMATE|WELCOME|THANK|REPAIR\s+ORDER|WORK\s+ORDER|STATEMENT|CUSTOMER|BILL\s+TO|"
                    r"SHIP\s+TO|SOLD\s+TO|REMIT|DUPLICATE|REPRINT)\b")
_ADDRESS = re.compile(r"\b(JALAN|JLN|ROAD|RD|STREET|ST|AVENUE|AVE|LOT|TAMAN|TMN|BANDAR|PERSIARAN|LORONG|BLVD|SUITE|"
                      r"FLOOR|HWY|HIGHWAY|DRIVE|DR|LANE|LN|PO\s+BOX|BLOCK|BLK|KAWASAN|PARK|PLAZA|SEKSYEN|SECTION|"
                      r"KAMPUNG|KG|BATU|SELANGOR|JOHOR|KUALA\s+LUMPUR|PULAU|PINANG|PERAK|PAHANG|MELAKA|SABAH|SARAWAK|"
                      r"KEDAH|NEGERI|SEMBILAN|TERENGGANU|KELANTAN|PUTRAJAYA|SUITE)\b|\b\d{5}\b")
_CONTACT = re.compile(r"\b(TEL|FAX|PHONE|PH|HP|MOBILE|EMAIL|E-MAIL|WWW|HTTP|GST|SST|ROC|REG|REGISTRATION|CO\s*NO|"
                      r"COMPANY\s+NO|VAT|TIN|EIN|ABN)\b|@|\.COM\b")
_MONTHS = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC"
_DATES = [
    re.compile(r"(?<![\d.])(\d{1,2})([/\-.])(\d{1,2})\2(\d{4}|\d{2})(?![\d.])"),
    re.compile(r"(?<![\d.])(\d{4})([/\-.])(\d{1,2})\2(\d{1,2})(?![\d.])"),
    re.compile(r"(?<!\d)(\d{1,2})\s*[-/ ]?\s*(" + _MONTHS + r")[A-Z]*\.?\s*[-/,]?\s*(\d{4}|\d{2})(?!\d)", re.I),
    re.compile(r"\b(" + _MONTHS + r")[A-Z]*\.?\s+(\d{1,2}),?\s+(\d{4})(?!\d)", re.I),
]
_INVOICE_NO = re.compile(
    r"\b(?:TAX\s+)?(?:INVOICE|INV|RECEIPT|RCPT|BILL|DOC(?:UMENT)?|REF(?:ERENCE)?|ORDER|R/?O|REPAIR\s+ORDER|WORK\s+ORDER|"
    r"W/?O|TRANS(?:ACTION)?|SLIP|CHECK|CHK|TICKET)\s*(?:NO|NUMBER|NUM|#)?\s*\.?\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/]{2,})", re.I)


@dataclass
class Header:
    shop_name: Optional[str]
    date: Optional[str]  # as printed
    invoice_number: Optional[str]


def _letters(t: str) -> int:
    return sum(ch.isalpha() for ch in t)


def _score_name(text: str, index: int, height: float, median_h: float) -> float:
    t = text.upper().strip()
    letters = _letters(t)
    if letters < 3:
        return -99
    score = 0.0
    company = bool(_COMPANY.search(t))
    if company:
        score += 3
    if _TITLE.search(t):
        score -= 5
    if _ADDRESS.search(t) and not company:
        score -= 4  # "(TAMAN DAYA) SDN BHD" is a branch in a name, not an address
    if _CONTACT.search(t):
        score -= 5
    digits = sum(ch.isdigit() for ch in t)
    if digits > letters / 2:
        score -= 3
    if any(_DATES[k].search(t) for k in range(len(_DATES))):
        score -= 5
    if t.startswith(("*", "-", "=")) or t.endswith(("*",)):
        score -= 2
    upper = sum(ch.isupper() for ch in text if ch.isalpha()) / max(1, letters)
    score += upper
    score += min(1.5, max(0.0, height / median_h - 1.0) * 2)  # larger print
    score -= 0.35 * index  # nearer the top
    return score


_SUFFIX_ONLY = re.compile(r"^(?:CO\.?\s*)?(?:\(\s*M\s*\)\s*)?(?:SDN\.?\s*BHD\.?|BHD\.?|BERHAD|S/B|SB|LTD\.?|LIMITED|"
                          r"LLC\.?|INC\.?|PLT|CORP\.?|COMPANY)$")


def _strip_reg(t: str) -> str:
    """Remove registration numbers printed with a name: "(519537-X)", "CO. REG NO 12345"."""
    t = re.sub(r"\s*[\(\[]?\b(?:CO\.?\s*(?:REG\.?\s*)?NO\.?\s*:?\s*)?\d{4,}[- ]?[A-Z]?\b[\)\]]?\s*$", "", t).strip()
    return re.sub(r"\s*\(\s*\d{3,}[-\s]*[A-Z]?\s*\)", "", t).strip()


def _suffix_only(t: str) -> bool:
    return bool(_SUFFIX_ONLY.match(_strip_reg(t.upper().strip())))


def _continues(a: str, b: str) -> bool:
    """True if row b finishes the business name started on row a."""
    ua, ub = a.upper().strip(), b.upper().strip()
    if _suffix_only(ub):
        return True
    if (not _COMPANY.search(ua) and _COMPANY.search(ub) and not _CONTACT.search(ub)
            and not _TITLE.search(ub) and not re.search(r"\d{3,}", ub.split("(")[0])):
        return True  # "AIK HUAT HARDWARE" / "ENTERPRISE (SETIA ALAM) SDN BHD"
    if re.fullmatch(r"\(?M\)?\s*(SDN\.?\s*BHD\.?|BHD\.?)|SDN\.?\s*BHD\.?|BHD\.?|(LTD|LIMITED|LLC|INC)\.?|PLT", ub):
        return True
    if ua.endswith("SDN") and ub.startswith("BHD"):
        return True
    if ua.endswith(("&", "-", ",")):
        return True
    return False


_MONEY = re.compile(r"[$€£]?\(?-?\d{1,3}(?:[,.]\d{3})*[.,]\d{2}\)?-?")
_HEADINGS = {"QTY", "QUANTITY", "DESCRIPTION", "DESC", "ITEM", "PART", "PRICE", "UNIT", "AMOUNT", "AMT", "RATE",
             "HRS", "HOURS", "EXT", "EXTENDED", "TOTAL"}


def _items_start(rows: Sequence[Row]) -> int:
    """Index of the first row of the item table: a column heading row or a row with a price."""
    for i, r in enumerate(rows[1:], 1):
        words = [w.text.upper().strip(":.") for w in r.words]
        if len(set(words) & _HEADINGS) >= 2 or any(_MONEY.fullmatch(w.text.strip()) for w in r.words):
            return i
    return len(rows)


def shop_name(rows: Sequence[Row], top: int = 12) -> Optional[str]:
    cand = rows[:min(top, _items_start(rows))]  # the name is printed above the items
    if not cand:
        return None
    hs = [statistics.median(w.height for w in r.words) for r in cand]
    mh = statistics.median(hs)
    scored = [(_score_name(r.text, i, h, mh), i) for i, (r, h) in enumerate(zip(cand, hs))]
    best, i = max(scored)
    if best < -2:
        return None
    name = cand[i].text.strip()
    if _suffix_only(name) and i > 0:
        prev = cand[i - 1].text.strip()  # "NANDO'S CHICKENLAND MALAYSIA" / "SDN BHD"
        if _score_name(prev, 0, hs[i - 1], mh) > -2:
            name = f"{prev} {name}"
    elif i + 1 < len(rows) and _continues(name, rows[i + 1].text):
        name = f"{name} {rows[i + 1].text.strip()}"
    return _strip_reg(name) or None


_MONTH_NO = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


def parse_date(text: str) -> Optional[Tuple[int, int, int]]:
    """(day, month, year) of the first valid date in text, or None.

    Numeric dates are read day first unless the day is above 12 only in the second
    place (12/28/2017 is 28 December).
    """
    t = text.upper()
    for k, rx in enumerate(_DATES):
        for m in rx.finditer(t):
            g = m.groups()
            try:
                if k == 0:
                    a, b, y = int(g[0]), int(g[2]), int(g[3])
                    d, mo = (b, a) if (a <= 12 < b) else (a, b)
                elif k == 1:
                    y, mo, d = int(g[0]), int(g[2]), int(g[3])
                elif k == 2:
                    d, mo, y = int(g[0]), _MONTH_NO[g[1][:3]], int(g[2])
                else:
                    mo, d, y = _MONTH_NO[g[0][:3]], int(g[1]), int(g[2])
            except (KeyError, ValueError):
                continue
            y = y + 2000 if y < 100 else y
            if 1 <= d <= 31 and 1 <= mo <= 12 and 1990 <= y <= 2040:
                return d, mo, y
    return None


def find_dates(rows: Sequence[Row]) -> List[Tuple[int, str]]:
    out = []
    for i, r in enumerate(rows):
        for rx in _DATES:
            for m in rx.finditer(r.text.upper()):
                if parse_date(m.group(0)) is not None:
                    out.append((i, r.text[m.start():m.end()].strip()))
    return out


def date(rows: Sequence[Row]) -> Optional[str]:
    found = find_dates(rows)
    if not found:
        return None
    labelled = [d for i, d in found if re.search(r"\bDATE\b|\bTARIKH\b|\bDATED\b", rows[i].text, re.I)]
    return labelled[0] if labelled else found[0][1]


def invoice_number(rows: Sequence[Row]) -> Optional[str]:
    for r in rows:
        pos = 0
        while (m := _INVOICE_NO.search(r.text, pos)) is not None:
            if any(ch.isdigit() for ch in m.group(1)):
                return m.group(1)
            pos = m.start(1)  # "REPAIR ORDER INVOICE #: 0458821": the word read as the number is a label
    return None


def read_header(words: Sequence[Word]) -> Header:
    rows = group_rows(words)
    return Header(shop_name(rows), date(rows), invoice_number(rows))
