# Invoice & Receipt Extractor

[![tests](https://github.com/Ashhar-Hussain/invoice-extractor/actions/workflows/tests.yml/badge.svg)](https://github.com/Ashhar-Hussain/invoice-extractor/actions/workflows/tests.yml)
[![Live demo](https://img.shields.io/badge/live%20demo-open-38bdf8)](https://invoice-receipt-extractor.netlify.app)
[![License: MIT](https://img.shields.io/badge/license-MIT-a78bfa)](LICENSE)

Turn invoice and receipt PDFs or phone photos into clean spreadsheet rows. It finds the vendor, invoice number, dates, currency, line items, tax and totals. Every document gets a math check. Then you export to Excel, CSV or JSON.

For **Pakistani sales tax invoices** it also reads the supplier's and buyer's NTN and STRN, the FBR invoice number and the sales tax rate, and builds a **sales tax register** sheet ([details](#pakistan-sales-tax-invoices)).

**Live demo: [invoice-receipt-extractor.netlify.app](https://invoice-receipt-extractor.netlify.app)**. Click "Try 12 sample documents", or drop your own files. Everything runs in your browser and files never leave your device.

![Three PDFs dropped in: every total checked, then a Pakistani sales tax invoice opened with its NTN, STRN, FBR number and line items](assets/demo.gif)

## What it extracts

| Field | Notes |
|---|---|
| Vendor | largest company name at the top of the page |
| Invoice number | `Invoice No.`, `Invoice #`, `Receipt No.`, `Rechnung Nr.` and similar |
| Invoice date, due date | ISO, `13/11/2026`, `02/26/2026`, `5 Mar 2026`, `March 5, 2026`, `12. Okt 2026`; day/month order is chosen from the currency and the values |
| Currency | from symbols and codes: USD, GBP, EUR, PKR, CAD, AED, INR, AUD |
| Subtotal, tax, total | VAT, GST, HST, Sales Tax, MwSt., `Value Excl. Sales Tax`, `Value Incl. Sales Tax`; US (`1,234.56`), European (`1.234,56`) and Pakistani (`Rs. 1,250.00`, `1,250/-`) number formats |
| Tax rate | from the tax line, e.g. `Sales Tax @ 18%`, `VAT 20%` |
| NTN, STRN (supplier and buyer) | `NTN: 1234567-8` or a 13-digit CNIC-style NTN; `STRN: 32-77-8761-263-45` with or without dashes |
| FBR invoice number | `FBR Invoice No.` / `FBR Invoice #` on digital invoices and till receipts |
| Line items | description, quantity, unit price and amount, from tables or till-receipt lines like `2 x 9.99   19.98` |

## The math check

Each document is checked three ways:

1. Line items add up to the subtotal.
2. Subtotal plus tax equals the total.
3. On every row, quantity × unit price equals the amount.

A document that passes shows **✓ Adds up**. One that fails shows **! Check** and says which test failed, so a person looks at it before export. When OCR misreads a number, the extractor repairs it with the math. For example, a tax of `T37::39` read from a blurry receipt becomes `137.39`, because that equals total minus subtotal and matches the printed 7.25% rate. Every repair is listed under "Fixed automatically", and every field stays editable.

## Pakistan sales tax invoices

Since 2025, FBR requires every sales tax registered business to issue digital invoices. Much of the paper still has to be typed in: purchase invoices from suppliers, till receipts, older bills. This mode reads those documents.

- **Supplier or buyer?** A number labelled `Buyer NTN` or `Supplier STRN` is placed by its label. Otherwise the page layout decides: numbers under a `Buyer`, `Bill To` or `Customer` block, in that block's column, are the buyer's; the rest are the supplier's.
- **Sales tax check.** Besides the three math checks, the tax must equal the printed rate of the value excluding sales tax (to the nearest rupee).
- **OCR fixes.** On phone photos, the `DI` in an FBR invoice number is often read as `D1`; it is corrected.
- **Sales tax register.** The Excel file gets a third sheet with one row per sales tax invoice: invoice date and number, FBR invoice number, supplier, supplier and buyer NTN and STRN, value excluding sales tax, rate, sales tax, value including sales tax, and the math check.

The app does not send anything to FBR. It prepares the data; reporting invoices to FBR goes through FBR's own system or a licensed integrator.

## Python: charge lines from any OCR, without a language model

[`python/`](python) holds a separate reader for when an OCR service already gives every word with its position: it finds the shop name, date and invoice number, the charge lines (name, quantity, unit price, amount), the subtotal, tax and total, and flags documents whose numbers do not agree. Standard-library Python 3.11+, no templates and no AI APIs. On held-out test receipts it finds 95.6% of the line amounts (CORD v2) and gets the shop name right on 90.9% and the date on 98.9% (SROIE) ([details and all scores](python/README.md)).

## Accuracy

Tested on 63 documents with answer keys ([`samples/ground_truth.json`](samples/ground_truth.json), [`samples/pk/ground_truth.json`](samples/pk/ground_truth.json)):

| Input | Documents | Fields right | Result file |
|---|---|---|---|
| Text PDFs: 24 invoices in 3 layouts and 8 till receipts | 32 | **280 / 280** | [`tests/results_text_pdfs.json`](tests/results_text_pdfs.json) |
| Phone-style scans: tilted up to 1.6°, tinted, noisy, blurred, JPEG | 10 | **86 / 86** | [`tests/results_scans.json`](tests/results_scans.json) |
| Pakistani sales tax invoices in 3 layouts and 4 till receipts, text PDFs (also scored: tax rate, supplier and buyer NTN and STRN, FBR invoice number) | 16 | **224 / 224** | [`tests/results_pk_text_pdfs.json`](tests/results_pk_text_pdfs.json) |
| Phone-style scans of 5 of the Pakistani documents | 5 | **69 / 70** | [`tests/results_pk_scans.json`](tests/results_pk_scans.json) |

The one miss: OCR read the invoice number `SI-0193` as `SI1-0193`. The math check cannot catch a wrong ID, which is why ID fields stay editable.

A document's line items count as right only if every row's description, quantity, unit price and amount are all exact. OCR takes about 1 second per page.

The test documents are made-up businesses in 6 currencies, generated by [`tools/make_samples.py`](tools/make_samples.py), [`tools/make_samples_pk.py`](tools/make_samples_pk.py) and the two scan scripts. Every NTN, STRN and FBR number in them is made up. Real invoices vary more than three layouts. That is why the app shows the math check and keeps every field editable instead of claiming perfection. Both tests run on every push in [GitHub Actions](https://github.com/Ashhar-Hussain/invoice-extractor/actions).

Reproduce:

```bash
npm ci
npm test            # unit tests + the 32 and 16 text PDFs (fails below 99%)
npm run eval:ocr    # the 10 scans through Tesseract OCR
npm run eval:pk     # the Pakistani PDFs and their 5 scans
```

## How it works

```
PDF ──► pdf.js text + positions ──┐
                                  ├─► rebuild lines and columns ─► find labels and values ─► math check and repair ─► Excel / CSV / JSON
image or scanned page ──► OCR ────┘    (gaps split columns)        (dates, money, tables)     (items, subtotal, tax, total)
```

- **Reading.** Text PDFs are read with [pdf.js](https://github.com/mozilla/pdf.js), keeping each word's position. Pages without a text layer, and photos, go through [Tesseract](https://github.com/naptha/tesseract.js) OCR with automatic tilt correction. OCR words are grouped by their baseline, so a word with a descender stays on its line.
- **Lines and columns.** Words are grouped into lines, and each line is split into segments wherever there is a wide gap. That keeps `Label: value` pairs and table columns apart.
- **Fields.** Label patterns find the invoice number, dates and totals. Totals are read from the bottom of the page up, and the tax amount is taken rather than the tax rate. The line-item table starts at a header row (Description, Qty, Price, Amount) and ends at the subtotal.
- **Export.** The Excel writer ([`src/xlsx.js`](src/xlsx.js)) has no dependencies. It writes real numbers and real dates, a bold frozen header and filters, with one sheet for documents and one for line items.

## Command line

```bash
npm ci
node bin/invoice-extract.mjs samples/ --out invoices.xlsx       # a whole folder to Excel
node bin/invoice-extract.mjs bill.pdf photo.jpg --out out.csv   # writes out.csv and out_items.csv
node bin/invoice-extract.mjs bill.pdf                           # JSON to stdout
```

Scanned PDFs are OCR'd if `pdftoppm` (poppler) is installed.

### Save to MongoDB

```bash
node bin/invoice-extract.mjs inbox/ --mongodb mongodb://localhost:27017/books        # save or update every invoice
node bin/invoice-extract.mjs --mongodb mongodb://localhost:27017/books --register \
     --from 2026-05-01 --to 2026-05-31                                               # monthly sales tax register as JSON
```

- **One document per invoice** in the `invoices` collection, with its line items embedded, dates stored as dates and the math check result. Pakistani invoices also get a `pakistan` block (supplier and buyer NTN and STRN, FBR invoice number).
- **No duplicates.** The document key is the supplier (NTN when there is one) plus the invoice number, so running the same folder again, or adding a photo of an invoice that is already saved, updates the stored invoice instead of adding a second one. If one run has the same invoice twice, the text PDF is kept over the photo. A partial unique index refuses two different invoices with the same FBR invoice number, and the tool lists those instead of saving them.
- **The register is computed in MongoDB.** An aggregation pipeline groups the Pakistani invoices by month and supplier NTN and sums the value excluding tax, the sales tax and the value including tax, with a count of invoices that failed the math check. Indexes cover supplier and date queries.
- The database name comes from the URL (`invoice_extractor` if it has none). [`src/mongo.js`](src/mongo.js) can also be used on its own: `saveAll(db, docs)`, `monthlyRegister(db, { from, to })` and `registerPipeline()`.

The MongoDB tests ([`tests/mongo.test.mjs`](tests/mongo.test.mjs)) save the 16 Pakistani samples, save them again, add a photo of one of them, compare the register from MongoDB with the one built in JavaScript and check the FBR number rule. In CI they run against a MongoDB 8 service; locally, `MONGODB_URL=mongodb://localhost:27017 npm run test:mongo`.

## Use it as a library

```js
const X = require('./src/extract.js');            // browser: <script src="src/extract.js"> gives window.InvoiceExtract
const lines = X.buildLines(items);                 // items: [{ str, x, y, w, h, page }] from pdf.js
// or from OCR: X.buildLines(X.fromTesseract(tesseractData), { yDown: true })
const result = X.extract(lines);
// { vendor, invoice_number, invoice_date, due_date, currency, subtotal, tax, total, tax_rate,
//   seller_ntn, seller_strn, buyer_ntn, buyer_strn, fbr_invoice_number, items: [...], checks: {...}, notes: [...] }
```

## Project layout

```
index.html, styles.css, app.js   the web app (no build step)
src/extract.js                   line building, field extraction, math check and repair
src/tables.js                    export tables and check status
src/xlsx.js                      dependency-free Excel and CSV writer
src/mongo.js                     MongoDB save, indexes and sales tax register (command line only)
bin/invoice-extract.mjs          command-line tool
tests/                           unit tests, accuracy tests and their results
samples/                         32 PDFs, 10 scans and the answer key; samples/pk: 16 Pakistani PDFs, 5 scans and their key
tools/                           scripts that generate the samples and scans
vendor/                          pdf.js 4.10.38
```

## Limits

- Tuned on three invoice layouts and one receipt layout, plus three Pakistani sales tax layouts and one till receipt. New layouts can need a new label or header pattern, which usually takes minutes to add and test.
- Pakistani invoices with sales tax per line (columns for value, rate, tax and value including tax), further tax and withholding tax are not read yet.
- OCR is English only. Other languages need their Tesseract language data.
- Handwriting is not supported.
- Up to 20 pages per PDF are read in the browser.

## Privacy

Files are processed on your device. The only network requests are for the OCR engine and its English data, loaded once from jsDelivr when a scanned page or photo needs OCR. Nothing is uploaded or stored.

## License

MIT. pdf.js and Tesseract.js are Apache-2.0; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
