"""Score the line-item reader on CORD v2 receipts (Park et al., 2019).

CORD gives every word of a receipt with its four corners, plus the answers: each
menu line's name, count and price, and the receipt's total. We give the reader only
the words and their positions (no labels, no images) and compare what it returns
with the answers.

    python eval/cord_eval.py --gt cord/test_gt.json [--show 5]

The label files are the ``ground_truth`` column of CORD v2 on Hugging Face
(naver-clova-ix/cord-v2); ``eval/fetch_cord_labels.py`` downloads only that column.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipt_lines import Word, extract  # noqa: E402
from receipt_lines.numbers import parse_amount, parse_quantity  # noqa: E402


def words_of(sample: dict) -> List[Word]:
    out = []
    for line in sample["valid_line"]:
        for w in line["words"]:
            q = w["quad"]
            quad = [(q["x1"], q["y1"]), (q["x2"], q["y2"]), (q["x3"], q["y3"]), (q["x4"], q["y4"])]
            out.append(Word.from_quad(w["text"], quad))
    return out


def _first(v):
    if isinstance(v, list):
        return " ".join(str(x) for x in v) if v and isinstance(v[0], str) else (v[0] if v else None)
    return v


def money(v) -> Optional[Decimal]:
    v = _first(v)
    if v is None:
        return None
    a = parse_amount(str(v))
    if a is None:
        digits = re.sub(r"[^\d]", "", str(v))
        a = Decimal(digits) if digits else None
    return a


def name_key(v) -> str:
    v = _first(v) or ""
    return re.sub(r"\s+", " ", re.sub(r"[^0-9A-Z ]", " ", str(v).upper())).strip()


def gt_items(sample: dict) -> List[dict]:
    menu = sample["gt_parse"].get("menu", [])
    if isinstance(menu, dict):
        menu = [menu]
    items = []
    for m in menu:
        items.append({"name": name_key(m.get("nm")), "amount": money(m.get("price")),
                      "qty": parse_quantity(str(_first(m.get("cnt")) or "")) if m.get("cnt") is not None else None})
    return items


def align(pred: List[dict], gold: List[dict]) -> List[tuple]:
    """Pairs (i, j) of predicted and true lines, in order, matching on equal amounts."""
    n, m = len(pred), len(gold)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            same = pred[i]["amount"] is not None and pred[i]["amount"] == gold[j]["amount"]
            dp[i][j] = max(dp[i + 1][j], dp[i][j + 1], dp[i + 1][j + 1] + (1 if same else 0))
    pairs, i, j = [], 0, 0
    while i < n and j < m:
        same = pred[i]["amount"] is not None and pred[i]["amount"] == gold[j]["amount"]
        if same and dp[i][j] == dp[i + 1][j + 1] + 1:
            pairs.append((i, j)); i += 1; j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gt", required=True, nargs="+")
    ap.add_argument("--show", type=int, default=0, help="print this many receipts with a wrong value")
    ap.add_argument("--json", default=None, help="write the scores here")
    a = ap.parse_args()
    samples = []
    for p in a.gt:
        samples += json.load(open(p))

    tot = dict(receipts=0, gold_lines=0, pred_lines=0, amounts_matched=0, names_right=0, qty_right=0,
               qty_gold=0, count_right=0, total_gold=0, total_right=0, core_right=0, flagged=0,
               flagged_wrong=0, wrong=0, wrong_flagged=0)
    shown = 0
    for k, s in enumerate(samples):
        gold = gt_items(s)
        r = extract(words_of(s))
        pred = [{"name": name_key(c.name), "amount": c.amount, "qty": c.quantity} for c in r.charges]
        pairs = align(pred, gold)
        tot["receipts"] += 1
        tot["gold_lines"] += len(gold)
        tot["pred_lines"] += len(pred)
        tot["amounts_matched"] += len(pairs)
        tot["names_right"] += sum(1 for i, j in pairs if pred[i]["name"] == gold[j]["name"])
        for i, j in pairs:
            if gold[j]["qty"] is not None:
                tot["qty_gold"] += 1
                tot["qty_right"] += (pred[i]["qty"] or 1) == gold[j]["qty"]
        count_ok = len(pred) == len(gold)
        tot["count_right"] += count_ok
        gt_total = money((s["gt_parse"].get("total") or {}).get("total_price"))
        total_ok = True
        if gt_total is not None:
            tot["total_gold"] += 1
            total_ok = r.total == gt_total
            tot["total_right"] += total_ok
        core = count_ok and len(pairs) == len(gold) and total_ok
        tot["core_right"] += core
        flagged = bool(r.review)
        tot["flagged"] += flagged
        if not core:
            tot["wrong"] += 1
            tot["wrong_flagged"] += flagged
        if flagged and core:
            tot["flagged_wrong"] += 1  # flagged although right (extra work for a person)
        if not core and shown < a.show:
            shown += 1
            print(f"--- receipt {k}: count {len(pred)} vs {len(gold)}, total {r.total} vs {gt_total}, review {r.review}")
            for c in r.charges:
                print("  pred", c.quantity, "|", c.name, "|", c.amount)
            for g in gold:
                print("  gold", g["qty"], "|", g["name"], "|", g["amount"])

    t = tot
    pct = lambda x, y: round(100 * x / y, 1) if y else None  # noqa: E731
    scores = {
        "receipts": t["receipts"],
        "line_amount_recall": pct(t["amounts_matched"], t["gold_lines"]),
        "line_amount_precision": pct(t["amounts_matched"], t["pred_lines"]),
        "line_count_right": pct(t["count_right"], t["receipts"]),
        "total_right": pct(t["total_right"], t["total_gold"]),
        "core_values_all_right": pct(t["core_right"], t["receipts"]),
        "names_right_of_matched": pct(t["names_right"], t["amounts_matched"]),
        "qty_right_of_matched": pct(t["qty_right"], t["qty_gold"]),
        "flagged_for_review": pct(t["flagged"], t["receipts"]),
        "wrong_receipts_flagged": f"{t['wrong_flagged']} of {t['wrong']}",
        "right_receipts_flagged": f"{t['flagged_wrong']} of {t['core_right']}",
    }
    print(json.dumps(scores, indent=1))
    if a.json:
        json.dump(scores, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
