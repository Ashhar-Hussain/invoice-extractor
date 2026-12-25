"""Score shop name, date and total on SROIE receipts (Huang et al., ICDAR 2019).

SROIE gives each scanned receipt's OCR text lines with boxes and four answers:
company, date, address and total. The reader gets only the lines and their boxes.

    python eval/fetch_sroie.py --out sroie
    python eval/sroie_eval.py --data sroie/test.json [--show 10]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipt_lines import extract, read_header, words_from_line  # noqa: E402
from receipt_lines.header import parse_date  # noqa: E402
from receipt_lines.numbers import parse_amount  # noqa: E402

def norm_name(t):
    """Upper case, letters and digits only: "TIME LESS" and "TIMELESS" compare equal."""
    return re.sub(r"[^0-9A-Z&]+", "", (t or "").upper())


def norm_date(t):
    return parse_date(t) if t else None


def words_of(sample):
    out = []
    for text, (x0, y0, x1, y1) in zip(sample["words"], sample["bboxes"]):
        out += words_from_line(text, x0, y0, x1, y1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--show", type=int, default=0)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    data = json.load(open(a.data))
    n = dict(company=0, date=0, total=0)
    right = dict(company=0, date=0, total=0)
    shown = 0
    for s in data:
        e = s["entities"]
        w = words_of(s)
        h = read_header(w)
        r = extract(w)
        ok = {}
        if e.get("company"):
            n["company"] += 1
            ok["company"] = norm_name(h.shop_name) == norm_name(e["company"])
        if e.get("date"):
            n["date"] += 1
            ok["date"] = norm_date(h.date) is not None and norm_date(h.date) == norm_date(e["date"])
        if e.get("total"):
            n["total"] += 1
            gt = parse_amount(e["total"].replace("RM", "").strip())
            ok["total"] = gt is not None and r.total == gt
        for k, v in ok.items():
            right[k] += v
        if a.show and shown < a.show and not all(ok.values()):
            shown += 1
            print(f"--- {s['key']}: name {h.shop_name!r} vs {e.get('company')!r} | date {h.date!r} vs {e.get('date')!r} | total {r.total} vs {e.get('total')!r}")
    scores = {k: round(100 * right[k] / n[k], 1) for k in n}
    scores["receipts"] = len(data)
    print(json.dumps(scores))
    if a.json:
        json.dump(scores, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
