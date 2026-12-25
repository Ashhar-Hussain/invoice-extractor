# Charge lines from OCR words, without a language model

`receipt_lines` reads a receipt or invoice from OCR words and their positions: the shop name, date and invoice number; each charge line's name, quantity, unit price, amount and item code; and the subtotal, tax, service charge, discounts, group totals (parts, labour) and total. Every result is checked against the document's own arithmetic, and a document whose numbers do not agree is flagged for a person to review.

- **No language model, no AI API and no template per shop.** Plain Python 3.11+, standard library only, about 0.3 ms per CORD receipt on one CPU core.
- **Works on top of any OCR** that gives words with boxes (four corners or a rectangle). Digital PDFs can feed their text layer directly.
- **Measured on 1,987 real receipts** from two public datasets (CORD v2 and SROIE), with test sets that were not looked at while the rules were written.

```python
from receipt_lines import Word, extract, read_header, words_from_line

words = [Word.from_quad(text, corners) for text, corners in ocr_words]  # corners: 4 (x, y), clockwise from top-left
# or, if your OCR returns whole lines: words = [w for text, box in ocr_lines for w in words_from_line(text, *box)]
header = read_header(words)
print(header.shop_name, header.date, header.invoice_number)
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
   - discounts under a line, and group totals between lines (`FOOD 65.000`, `BEVERAGES 20.000`);
   - repair orders and parts invoices: a part-number column before the description (`ABP-N82  BRAKE SHOE KIT`), a part number on its own row (`PN: TSE3030L`), labour in hours times a rate, and per-unit fees such as federal excise tax on tires, which are charges because they have a quantity.
5. **Arithmetic decides what layout cannot.** Quantity and unit price are chosen so that their product is the line amount. Lines that add up to the subtotal and are followed by lines that also add up to it are group totals. Totals block rows such as `PARTS 244.40`, `LABOR 362.50` or `PARTS TOTAL`, `LABOR TOTAL` are group totals when the lines split into runs that add up to them, in any order; an amount at the totals column with an unknown label is kept as `other` and counted in the total. If no row is labelled total, an amount equal to subtotal + tax + service is the total.
6. **Header fields.** The shop name is the line near the top that looks most like a business name (company words such as SDN BHD, LTD, LLC, TRADING, AUTO or TIRE count for it; receipt titles, addresses, phone and registration numbers count against it), joined with its second line when the name wraps, without the registration number printed beside it. The date is the first valid date on a row labelled DATE, else the first on the page. The invoice number follows a label such as INVOICE NO, RECEIPT #, R/O or BILL NO.
7. **Checks.** A document is flagged when the lines do not add up to the subtotal or total, when a quantity times unit price is not the line amount, when no total is found, or when a line has no name or no amount.

## Results on SROIE: shop name, date and total

[SROIE](https://rrc.cvc.uab.es/?ch=13) (ICDAR 2019) has 987 scanned receipts from Malaysian shops, with the OCR text lines and their boxes and four answers: company, date, address and total. Rules were written on the 626 training receipts; the 361 test receipts were scored once, with the final code.

| | Train (626) | Test (361) |
|---|---|---|
| Shop name right | 89.8% | 90.9% |
| Date right | 99.0% | 98.9% |
| Total right | 92.8% | 92.2% |

Shop names are compared in capitals with spaces and punctuation removed (so "TIME LESS" equals "TIMELESS"); dates as day, month and year; totals as numbers. Many of the wrong names are OCR misreadings of a correct line (BND for BHD) or a brand printed above the legal name.

## Results on CORD v2: charge lines and totals

[CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) has 1,000 photographed receipts from Indonesian shops and restaurants, with every word's position and the right answers. The reader gets only the words and their positions. Rules were written while looking at the training and validation receipts only; the test receipts were scored with the final code.

| | Train (800) | Validation (100) | Test (100) |
|---|---|---|---|
| Line amounts found (recall) | 97.4% | 98.6% | 95.6% |
| Lines returned that are real lines (precision) | 95.7% | 97.8% | 92.3% |
| Receipts with the right number of lines | 91.8% | 94.0% | 88.0% |
| Receipts with the right total | 95.9% | 98.0% | 93.7% |
| Receipts with every line amount, the line count and the total right | 88.4% | 91.0% | 83.0% |
| Line names exactly right (of the matched lines) | 87.8% | 89.4% | 92.5% |
| Quantities right (of the matched lines) | 99.1% | 99.0% | 100.0% |
| Wrong receipts that were flagged | 52 of 93 | 4 of 9 | 8 of 17 |
| Right receipts that were flagged | 46 of 707 | 8 of 91 | 7 of 83 |

Score files: [`eval/results/`](eval/results). To reproduce:

```bash
python eval/fetch_cord_labels.py --out cord        # about 4 MB: only the answers, not the images
python eval/cord_eval.py --gt cord/test_gt.json
python eval/fetch_sroie.py --out sroie             # about 11 MB: OCR lines, boxes and answers
python eval/sroie_eval.py --data sroie/test.json
python -m pytest -q tests
```

## Limits

- Neither dataset has invoice numbers to score against, so that field is tested only by unit tests. CORD's public release has no shop names or dates; those are scored on SROIE.
- Many wrong receipts that pass the checks are add-ons priced at 0 (a topping, a sauce): CORD labels about as many free main items as free add-ons, so no rule can tell them apart from the layout alone. Lines with amount 0 are listed in `receipt.notes`.
- The checks catch about half of the wrong test receipts (8 of 17). Errors that keep the arithmetic intact, such as a wrong name, are not caught by arithmetic.
- One column of amounts per page is assumed. Multi-page invoices should be read page by page and joined.
