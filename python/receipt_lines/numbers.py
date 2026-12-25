"""Read money amounts and quantities from single OCR words.

Receipts print the same amount in many ways: ``60.000`` and ``60,000`` (thousands),
``1.234,56`` and ``1,234.56`` (decimals), ``Rp 60.000``, ``(5.000)`` or ``-5.000``
(negative), ``1,250/-``. These helpers turn one word into a ``Decimal`` or say it is
not an amount, so the layout code never has to guess twice.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Optional

_CURRENCY = re.compile(r"^(?:RP\.?|IDR|USD|US\$|RS\.?|PKR|EUR|GBP|RM|MYR|SGD|S\$|AED|INR|CAD|C\$|AUD|A\$|\$|€|£|₹|¥)", re.I)
_BODY = re.compile(r"^\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$|^\d+(?:[.,]\d{1,2})?$|^\d+$")
_QTY = re.compile(r"^(?:[xX×*])?(\d{1,3})(?:[xX×*]|pcs|pc|ea)?$", re.I)
_QTY_DECIMAL = re.compile(r"^(\d{1,3})[.,]0{1,2}$")


def parse_amount(text: str) -> Optional[Decimal]:
    """Return the amount a word shows, or None if it is not an amount.

    A plain integer counts only if it has at least 3 digits, so quantities such as
    ``2`` are not mistaken for prices; use :func:`parse_quantity` for those.
    """
    t = text.strip().replace(" ", "").rstrip(".,:;")  # "40,000." -> "40,000"
    if not t:
        return None
    negative = False
    signed = t[0] in "-−(" or t[-1] in "-−)"
    if t.startswith("(") and t.endswith(")"):
        negative, t = True, t[1:-1]
    if t.endswith("/-"):
        t = t[:-2]
    if t.startswith(("-", "−")):
        negative, t = True, t[1:]
    elif t.endswith(("-", "−")) and len(t) > 1:
        negative, t = True, t[:-1]
    t = t.lstrip("@")
    t = _CURRENCY.sub("", t)
    if t.startswith(("-", "−")):
        negative, t = True, t[1:]
    if not t or not _BODY.match(t):
        return None
    groups = re.split(r"[.,]", t)
    seps = re.findall(r"[.,]", t)
    if not seps:
        if len(t) < 3 and t.strip("0") != "" and not signed:
            return None  # 1- and 2-digit numbers are quantities; a lone 0 or a signed -45 is an amount
        if len(t) >= 9 or (len(t) > 2 and t.startswith("0")):
            return None  # barcodes, phone and registration numbers, not money
        value = t
    else:
        last = groups[-1]
        if len(seps) >= 2 and seps[-1] != seps[0] and len(last) in (1, 2):
            value = "".join(groups[:-1]) + "." + last  # 1.234,56 or 1,234.56
        elif len(last) == 3 and all(len(g) == 3 for g in groups[1:]):
            value = "".join(groups)  # 60.000, 1.000.000, 13,000
        elif len(seps) == 1 and len(last) in (1, 2):
            value = groups[0] + "." + last  # 12.50, 2.5
        else:
            return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return -amount if negative else amount


_MEASURE = re.compile(r"^\d{1,4}[.,]\d{1,3}\s*(?:[xX×]|kg|KG|Kg|g|L|l|lt|LT|ltr)$")


def is_measure(text: str) -> bool:
    """A measured quantity such as 0.264X or 1.5kg (weighed goods, fuel)."""
    return bool(_MEASURE.match(text.strip()))


def parse_quantity(text: str) -> Optional[int]:
    """Return a small whole quantity (1 to 999) such as ``2``, ``2x``, ``x2``, ``2.00``, ``3pcs``."""
    t = text.strip().replace(" ", "")
    m = _QTY.match(t) or _QTY_DECIMAL.match(t)
    if not m:
        return None
    q = int(m.group(1))
    return q if 1 <= q <= 999 else None


def is_code(text: str) -> bool:
    """An item or part code: a long run of digits with no separators (``901016``)."""
    t = text.strip()
    return bool(re.fullmatch(r"\d{4,}", t))


def has_letters(text: str) -> bool:
    return any(ch.isalpha() for ch in text)
