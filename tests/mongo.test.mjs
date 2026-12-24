// MongoDB export. The first tests need no database. The rest run when MONGODB_URL is set
// (CI starts a mongo service for them): MONGODB_URL=mongodb://localhost:27017 npm run test:mongo
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const M = require('../src/mongo.js');
const T = require('../src/tables.js');

// The 16 Pakistani sample documents, built from their ground truth, shaped like extraction results
const truth = JSON.parse(readFileSync(new URL('../samples/pk/ground_truth.json', import.meta.url)));
const sampleDocs = () => truth.map(({ file, kind, layout, ...result }) => ({ file, ocr: false, result: { notes: [], checks: {}, ...result } }));

test('the key is the supplier and the invoice number, whatever the file', () => {
  const r = { vendor: 'Indus Wire (Pvt) Ltd', seller_ntn: '1234567-8', invoice_number: 'ST-0457' };
  assert.equal(M.docKey('a.pdf', r), '1234567-8|st-0457');
  assert.equal(M.docKey('scans/a_photo.jpg', { ...r, invoice_number: ' st-0457 ' }), '1234567-8|st-0457');
  assert.equal(M.docKey('b.pdf', { vendor: 'Northwind  Office Supply', invoice_number: 'INV-1' }), 'northwind office supply|inv-1');
  assert.equal(M.docKey('c.pdf', { vendor: null, invoice_number: null }), 'file|c.pdf');
});

test('a Pakistani invoice becomes one document with its items and tax numbers', () => {
  const d = M.toDocument(sampleDocs()[0]);
  assert.equal(d._id, '4041119-1|st-6741');
  assert.ok(d.invoice_date instanceof Date);
  assert.equal(d.invoice_date.toISOString(), '2026-05-01T00:00:00.000Z');
  assert.equal(d.items.length, 4);
  assert.deepEqual(Object.keys(d.items[0]), ['description', 'qty', 'unit_price', 'amount']);
  assert.equal(d.pakistan.fbr_invoice_number, '4041119DI8141358534988');
  assert.equal(d.pakistan.seller_strn, '7533772747434');
  assert.equal(d.check.label, 'Not checked');
});

test('an invoice without NTN, STRN or FBR number has no Pakistan block', () => {
  const d = M.toDocument({ file: 'x.pdf', result: { vendor: 'Brightline Digital Ltd', invoice_number: '83657', invoice_date: '2026-03-14', currency: 'GBP', total: 2641.8, items: [], checks: { subtotal_plus_tax_matches_total: true } } });
  assert.equal(d.pakistan, null);
  assert.equal(d.check.ok, true);
  assert.equal(M.toDocument({ file: 'y.pdf', result: { invoice_date: '14/03/2026', items: [] } }).invoice_date, null);
});

test('the register pipeline filters by date and groups by month and supplier', () => {
  const p = M.registerPipeline({ from: '2026-05-01', to: '2026-05-31' });
  assert.equal(p[0].$match.invoice_date.$gte.toISOString(), '2026-05-01T00:00:00.000Z');
  assert.equal(p[0].$match.invoice_date.$lte.toISOString(), '2026-05-31T00:00:00.000Z');
  assert.deepEqual(Object.keys(p[1].$group._id), ['month', 'seller_ntn']);
  assert.deepEqual(M.registerPipeline()[0].$match.invoice_date, { $type: 'date' });
});

const url = process.env.MONGODB_URL;
test('saving, saving again, the register and duplicate FBR numbers', { skip: url ? false : 'set MONGODB_URL to run' }, async () => {
  const { MongoClient } = require('mongodb');
  const client = new MongoClient(url, { serverSelectionTimeoutMS: 8000 });
  await client.connect();
  const db = client.db(`invoice_extractor_test_${process.pid}`);
  try {
    const docs = sampleDocs();
    assert.deepEqual(await M.saveAll(db, docs), { inserted: 16, changed: 0, unchanged: 0, same_invoice_twice: 0, refused: [] });
    // the same files again, with a photo of the first invoice in the same run: the text PDF is kept, nothing changes
    const photo = { ...docs[0], file: 'scans/pk_invoice_01.jpg', ocr: true };
    assert.deepEqual(await M.saveAll(db, [photo, ...docs]), { inserted: 0, changed: 0, unchanged: 16, same_invoice_twice: 1, refused: [] });
    // the photo on its own updates the stored invoice instead of adding a second one
    assert.deepEqual(await M.saveAll(db, [photo]), { inserted: 0, changed: 1, unchanged: 0, same_invoice_twice: 0, refused: [] });
    assert.equal(await db.collection(M.COLLECTION).countDocuments(), 16);
    assert.equal((await db.collection(M.COLLECTION).findOne({ _id: '4041119-1|st-6741' })).file, 'scans/pk_invoice_01.jpg');

    // the monthly register from MongoDB matches the register sheet built in JavaScript
    const rows = await M.monthlyRegister(db);
    const expect = {};
    for (const r of T.tables(docs).register) {
      const k = `${r.invoice_date.slice(0, 7)}|${r.seller_ntn}`;
      const e = expect[k] ??= { invoices: 0, sales_tax: 0, value_incl_tax: 0 };
      e.invoices++; e.sales_tax += r.tax; e.value_incl_tax += r.total;
    }
    assert.equal(rows.length, Object.keys(expect).length);
    for (const row of rows) {
      const e = expect[`${row.month}|${row.seller_ntn}`];
      assert.ok(e, `unexpected row ${row.month} ${row.seller_ntn}`);
      assert.equal(row.invoices, e.invoices);
      assert.ok(Math.abs(row.sales_tax - e.sales_tax) < 0.01 && Math.abs(row.value_incl_tax - e.value_incl_tax) < 0.01);
    }
    const months = [...new Set(rows.map(r => r.month))].sort();
    const oneMonth = await M.monthlyRegister(db, { from: `${months[0]}-01`, to: `${months[0]}-31` });
    assert.ok(oneMonth.length >= 1 && oneMonth.every(r => r.month === months[0]));

    // a different invoice that reuses an FBR invoice number is refused, and the others still save
    const clash = { file: 'other.pdf', ocr: false, result: { ...docs[1].result, invoice_number: 'ST-9999', fbr_invoice_number: docs[0].result.fbr_invoice_number } };
    const fresh = { file: 'fresh.pdf', ocr: false, result: { ...docs[1].result, invoice_number: 'ST-10000', fbr_invoice_number: null } };
    const res = await M.saveAll(db, [clash, fresh]);
    assert.equal(res.inserted, 1);
    assert.equal(res.refused.length, 1);
    assert.match(res.refused[0].reason, /same FBR invoice number/);
  } finally {
    await db.dropDatabase();
    await client.close();
  }
});
