import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const X = require('../src/extract.js');
const T = require('../src/tables.js');

// rows of [text, x, height] segments; y goes down the page
const mk = rows => X.buildLines(rows.flatMap((segs, r) => segs.map(([str, x, h]) => ({ str, x, y: 800 - r * 20, w: str.length * 6, h: h || 10, page: 1 }))));

test('NTN and STRN values', () => {
  assert.equal(X.ntnValue(' 1234567-8'), '1234567-8');
  assert.equal(X.ntnValue('12345678'), '1234567-8');
  assert.equal(X.ntnValue('12345-1234567-1'), '12345-1234567-1');
  assert.equal(X.ntnValue('3277876126345'), null);          // a 13-digit STRN is not an NTN
  assert.equal(X.strnValue('32-77-8761-263-45'), '3277876126345');
  assert.equal(X.strnValue('3277876126345'), '3277876126345');
  assert.equal(X.strnValue('1234567-8'), null);
});

test('amounts written the Pakistani way', () => {
  assert.equal(X.parseNumber('Rs. 591,505.00', 'us'), 591505);
  const a = X.amounts('Value Including Sales Tax   147,500/-', 'us');
  assert.equal(a.at(-1).value, 147500);
  assert.equal(a.at(-1).hasSymbol, true);
});

test('supplier and buyer numbers from the page layout', () => {
  const r = X.extract(mk([
    [['Indus Wire (Pvt) Ltd', 50, 16], ['SALES TAX INVOICE', 380, 16]],
    [['NTN: 1234567-8', 50]],
    [['STRN: 32-77-8761-263-45', 50]],
    [['Buyer:', 50], ['Invoice No.:', 330], ['ST-0457', 430]],
    [['Kotli Foods', 50], ['Date:', 330], ['12-11-2026', 430]],
    [['NTN: 7654321-0', 50], ['FBR Invoice No.:', 330], ['1234567DI1765432109876', 430]],
    [['Description', 50], ['Qty', 300], ['Rate', 380], ['Amount', 470]],
    [['Copper wire', 50], ['2', 300], ['1,000.00', 380], ['2,000.00', 470]],
    [['Value Excl. Sales Tax', 330], ['Rs. 2,000.00', 470]],
    [['Sales Tax @ 18%', 330], ['Rs. 360.00', 470]],
    [['Value Incl. Sales Tax', 330], ['Rs. 2,360.00', 470]],
  ]));
  assert.equal(r.vendor, 'Indus Wire (Pvt) Ltd');
  assert.equal(r.invoice_number, 'ST-0457');
  assert.equal(r.invoice_date, '2026-11-12');
  assert.deepEqual([r.seller_ntn, r.seller_strn, r.buyer_ntn, r.buyer_strn], ['1234567-8', '3277876126345', '7654321-0', null]);
  assert.equal(r.fbr_invoice_number, '1234567DI1765432109876');
  assert.deepEqual([r.subtotal, r.tax, r.total, r.tax_rate, r.currency], [2000, 360, 2360, 18, 'PKR']);
  assert.equal(r.checks.tax_matches_rate, true);
});

test('labelled buyer numbers and a wrong tax amount', () => {
  const r = X.extract(mk([
    [['Pir Traders', 50, 16]],
    [['NTN: 1111111-1 | STRN: 2222222222222', 50]],
    [['Bill To', 50], ['Invoice #:', 330], ['INV-88', 430]],
    [['Buyer NTN: 3333333-3', 50]],
    [['Buyer STRN: 44-44-4444-444-44', 50]],
    [['Amount Excl. Sales Tax', 330], ['Rs. 1,000.00', 470]],
    [['GST 18%', 330], ['Rs. 170.00', 470]],
    [['Total Amount (Incl. Sales Tax)', 330], ['Rs. 1,170.00', 470]],
  ]));
  assert.deepEqual([r.seller_ntn, r.seller_strn, r.buyer_ntn, r.buyer_strn], ['1111111-1', '2222222222222', '3333333-3', '4444444444444']);
  assert.equal(r.checks.subtotal_plus_tax_matches_total, true);
  assert.equal(r.checks.tax_matches_rate, false);              // 170 is not 18% of 1,000
  assert.equal(T.checkStatus(r).ok, false);
});

test('sales tax register has one row per Pakistani invoice', () => {
  const r = { vendor: 'A', invoice_number: '1', invoice_date: '2026-01-02', seller_ntn: '1234567-8', subtotal: 100, tax: 18, total: 118, tax_rate: 18, items: [], checks: {} };
  const { register } = T.tables([{ file: 'a.pdf', result: r }, { file: 'b.pdf', result: { ...r, seller_ntn: null } }]);
  assert.equal(register.length, 1);
  assert.equal(register[0].seller_ntn, '1234567-8');
});
