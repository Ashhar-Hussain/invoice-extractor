import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const X = require('../src/extract.js');
const XL = require('../src/xlsx.js');
const T = require('../src/tables.js');

// helper: build lines from simple rows of [text, x] pairs (y goes down the page)
const mk = rows => X.buildLines(rows.flatMap((segs, r) => segs.map(([str, x, h]) => ({ str, x, y: 800 - r * 20, w: str.length * 6, h: h || 10, page: 1 }))));

test('numbers in US and European formats', () => {
  assert.equal(X.parseNumber('1,234.56', 'us'), 1234.56);
  assert.equal(X.parseNumber('1.234,56', 'eu'), 1234.56);
  assert.equal(X.parseNumber('€ 1.000', 'eu'), 1000);
  assert.equal(X.parseNumber('(12.50)', 'us'), -12.5);
  assert.equal(X.parseNumber('PKR 2,786.94', 'us'), 2786.94);
});

test('dates in many forms', () => {
  assert.equal(X.findDate('13/11/2026', 'dmy'), '2026-11-13');
  assert.equal(X.findDate('02/26/2026', 'mdy'), '2026-02-26');
  assert.equal(X.findDate('03/04/2026', 'dmy'), '2026-04-03');
  assert.equal(X.findDate('5 Mar 2026'), '2026-03-05');
  assert.equal(X.findDate('March 5, 2026'), '2026-03-05');
  assert.equal(X.findDate('12. Okt 2026'), '2026-10-12');
  assert.equal(X.findDate('2026-07-20'), '2026-07-20');
});

test('amounts skip percentages', () => {
  assert.deepEqual(X.amounts('VAT 20% 110.78', 'us').map(a => a.value), [110.78]);
  assert.deepEqual(X.amounts('Sales Tax 8.875% $66.43', 'us').map(a => a.value), [66.43]);
});

test('currency detection', () => {
  assert.equal(X.detectCurrency('Total CA$ 1,637.37 CAD'), 'CAD');
  assert.equal(X.detectCurrency('Gesamtbetrag 383,16 €'), 'EUR');
  assert.equal(X.detectCurrency('Total Rs. 1,393.47'), 'PKR');
  assert.equal(X.detectCurrency('Total $ 12.00'), 'USD');
});

test('a small invoice end to end', () => {
  const r = X.extract(mk([
    [['Acme Tools Ltd', 40, 18], ['INVOICE', 420, 16]],
    [['Invoice No:', 300], ['A-1001', 380]],
    [['Invoice Date:', 300], ['05/06/2026', 380]],
    [['Description', 40], ['Qty', 300], ['Unit Price', 360], ['Amount', 460]],
    [['Hammer', 40], ['2', 300], ['10.00', 360], ['20.00', 460]],
    [['Drill bits, set of 10', 40], ['1', 300], ['15.50', 360], ['15.50', 460]],
    [['Subtotal', 360], ['35.50', 460]],
    [['VAT 20%', 360], ['7.10', 460]],
    [['Total', 360], ['£42.60', 460]],
  ]));
  assert.equal(r.vendor, 'Acme Tools Ltd');
  assert.equal(r.invoice_number, 'A-1001');
  assert.equal(r.invoice_date, '2026-06-05');
  assert.equal(r.currency, 'GBP');
  assert.deepEqual([r.subtotal, r.tax, r.total], [35.5, 7.1, 42.6]);
  assert.deepEqual(r.items.map(i => [i.description, i.qty, i.unit_price, i.amount]), [['Hammer', 2, 10, 20], ['Drill bits, set of 10', 1, 15.5, 15.5]]);
  assert.deepEqual([r.checks.items_match_subtotal, r.checks.subtotal_plus_tax_matches_total, r.checks.rows_multiply], [true, true, true]);
});

test('a misread tax is repaired from the total and the rate', () => {
  const r = X.extract(mk([
    [['Corner Shop', 40, 16]],
    [['RECEIPT', 40]],
    [['Receipt No: 77', 40]],
    [['Tea', 40]], [['2 x 3.00', 40], ['6.00', 200]],
    [['SUBTOTAL', 40], ['6.00', 200]],
    [['Tax 10%', 40], ['O.6O', 200]],
    [['TOTAL USD', 40], ['6.60', 200]],
  ]));
  assert.equal(r.tax, 0.6);
  assert.equal(r.checks.subtotal_plus_tax_matches_total, true);
  assert.ok(r.notes.some(n => /tax/i.test(n)));
});

test('checks flag numbers that do not add up', () => {
  const c = X.checks({ subtotal: 100, tax: 10, total: 120, items: [{ qty: 2, unit_price: 50, amount: 100 }] });
  assert.equal(c.subtotal_plus_tax_matches_total, false);
  assert.equal(c.items_match_subtotal, true);
  assert.equal(T.checkStatus({ checks: c, total: 120 }).ok, false);
});

test('Excel file is a valid zip with both sheets', () => {
  const bytes = XL.build([{ name: 'Invoices', columns: [{ header: 'Total', key: 't', type: 'number' }, { header: 'Date', key: 'd', type: 'date' }], rows: [{ t: 12.5, d: '2026-01-31' }] }, { name: 'Line items', columns: [{ header: 'A', key: 'a' }], rows: [{ a: 'x & <y>' }] }]);
  assert.equal(String.fromCharCode(bytes[0], bytes[1]), 'PK');
  const text = new TextDecoder().decode(bytes);
  assert.ok(text.includes('xl/worksheets/sheet2.xml'));
  assert.ok(text.includes('<v>46053</v>'), 'date stored as an Excel serial number');
  assert.ok(text.includes('x &amp; &lt;y&gt;'), 'text is escaped');
});

test('CSV quoting and BOM', () => {
  const out = XL.csv([{ header: 'Vendor', key: 'v' }, { header: 'Total', key: 't' }], [{ v: 'Smith, "Jr" & Co', t: 5 }]);
  assert.ok(out.startsWith('﻿Vendor,Total\r\n'));
  assert.ok(out.includes('"Smith, ""Jr"" & Co",5'));
});
