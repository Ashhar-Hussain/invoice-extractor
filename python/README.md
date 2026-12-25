# Charge lines from OCR words, without a language model

`receipt_lines` reads the charge lines of a receipt or invoice from OCR words and their positions: each line's name, quantity, unit price, amount and item code, plus the subtotal, tax, service charge, discounts and total. Every result is checked against the document's own arithmetic, and a document whose numbers do not agree is flagged for a person to review.

- **No language model, no AI API and no template per shop.** Plain Python 3.11+, standard library only, about 0.3 ms per CORD receipt on one CPU core.
- **Works on top of any OCR** that gives words with boxes (four corners or a rectangle). Digital PDFs can feed their text layer directly.
- **Measured on 1,000 real receipts** (CORD v2), including 100 test receipts that were not looked at while the rules were written.

```python
from receipt_lines import Word, extract

words = [Word.from_quad(text, corners) for text, corners in ocr_words]  # corners: 4 (x, y), clockwise from top-left
receipt = extract(words)
for line in receipt.charges:
    print(line.quantity, line.name, line.unit_price, line.amount)
print(receipt.subtotal, receipt.tax, receipt.total)
print(receipt.review)  # empty when every check passes
```

## How it works

1. **Rows.** Photos are often tilted, so the tilt is measured from the top edges of the words and removed before words are grouped into rows.
2. **The amount column.** Line amounts are right-aligned. The column is fitted as a line through the right edges of the amounts, so a column that leans in a photo taken at an angle is still found, and amounts further left (unit prices) are kept apart from line amounts.
3. **Summary rows** (subtotal, tax, service, discount, total, payment, change, item count) are recognised by their words in English and Indonesian, by point-of-sale codes (`TA1`, `TX1`, `TL`, `CG`) and with one OCR mistake allowed (`SUDTOTAL`). A label next to a code (`SC/P SUPER SUPREME`) or after a quantity (`1 SERVICE KIT`) is a charge, not a summary.
4. **Charge lines** are the rows with an amount above the summary rows. The rules cover what receipts and invoices actually print:
   - a name on one row and its numbers on the next, in either order;
   - a quantity and unit price printed above their line (`2X 385,000` over `MANUKA HONEY 770,000`);
   - a name that continues on the next row, and indented add-ons with or without a price (`WELL DONE`, `+ shop supplies 7.50`);
   - numbers that belong to a name (`REGAL MARIE 125 GR`) and units that belong to a quantity (`1.5 hrs`);
   - discounts under a line, and group totals between lines (`FOOD 65.000`, `BEVERAGES 20.000`).
5. **Arithmetic decides what layout cannot.** Quantity and unit price are chosen so that their product is the line amount. Lines that add up to the subtotal and are followed by lines that also add up to it are group totals. If no row is labelled total, an amount equal to subtotal + tax + service is the total.
6. **Checks.** A document is flagged when the lines do not add up to the subtotal or total, when a quantity times unit price is not the line amount, when no total is found, or when a line has no name or no amount.

## Results on CORD v2

[CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) has 1,000 photographed receipts from Indonesian shops and restaurants, with every word's position and the right answers. The reader gets only the words and their positions. Rules were written while looking at the training and validation receipts only; the test receipts were scored with the final code.

| | Train (800) | Validation (100) | Test (100) |
|---|---|---|---|
| Line amounts found (recall) | 97.1% | 98.2% | 95.6% |
| Lines returned that are real lines (precision) | 95.6% | 97.7% | 92.3% |
| Receipts with the right number of lines | 91.5% | 93.0% | 88.0% |
| Receipts with the right total | 95.9% | 98.0% | 93.7% |
| Receipts with every line amount, the line count and the total right | 88.0% | 90.0% | 83.0% |
| Line names exactly right (of the matched lines) | 87.7% | 89.4% | 92.5% |
| Quantities right (of the matched lines) | 99.0% | 99.0% | 100.0% |
| Wrong receipts that were flagged | 55 of 96 | 5 of 10 | 8 of 17 |
| Right receipts that were flagged | 46 of 704 | 8 of 90 | 7 of 83 |

Score files: [`eval/results/`](eval/results). To reproduce:

```bash
python eval/fetch_cord_labels.py --out cord        # about 4 MB: only the answers, not the images
python eval/cord_eval.py --gt cord/test_gt.json
python -m pytest -q tests
```

## Limits

- CORD's public release has no shop names, invoice numbers or dates, so those fields are not scored here.
- Many wrong receipts that pass the checks are add-ons priced at 0 (a topping, a sauce): CORD labels about as many free main items as free add-ons, so no rule can tell them apart from the layout alone. Lines with amount 0 are listed in `receipt.notes`.
- The checks catch about half of the wrong test receipts (8 of 17). Errors that keep the arithmetic intact, such as a wrong name, are not caught by arithmetic.
- One column of amounts per page is assumed. Multi-page invoices should be read page by page and joined.
