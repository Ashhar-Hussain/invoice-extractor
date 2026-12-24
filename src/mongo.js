/* Save extraction results to MongoDB and build the monthly sales tax register there (command line only).

One document per invoice, with its line items embedded. The document key comes from the supplier
(NTN when there is one) and the invoice number, so extracting the same invoice again, from a PDF or
from a photo, updates the stored document instead of adding a second one. A partial unique index
also refuses two different invoices with the same FBR invoice number. */
'use strict';
const T = require('./tables.js');

const COLLECTION = 'invoices';

function norm(s) {
  return (s ?? '').toString().trim().toLowerCase().replace(/\s+/g, ' ');
}

function docKey(file, r) {
  const party = norm(r.seller_ntn || r.vendor), number = norm(r.invoice_number);
  return party && number ? `${party}|${number}` : `file|${file}`;
}

function asDate(s) {
  if (!s) return null;
  const d = new Date(`${s}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

function toDocument(d) {
  const r = d.result, st = T.checkStatus(r);
  return {
    _id: docKey(d.file, r),
    file: d.file,
    ocr: Boolean(d.ocr),
    vendor: r.vendor ?? null,
    invoice_number: r.invoice_number ?? null,
    invoice_date: asDate(r.invoice_date),
    due_date: asDate(r.due_date),
    currency: r.currency ?? null,
    subtotal: r.subtotal ?? null,
    tax: r.tax ?? null,
    tax_rate: r.tax_rate ?? null,
    total: r.total ?? null,
    items: (r.items || []).map(it => ({ description: it.description ?? null, qty: it.qty ?? null, unit_price: it.unit_price ?? null, amount: it.amount ?? null })),
    check: { ok: st.ok, label: st.label, problems: st.problems },
    // Pakistani sales tax invoices only: the fields a sales tax return and FBR digital invoicing ask for
    pakistan: T.isPk(r) ? {
      fbr_invoice_number: r.fbr_invoice_number ?? null, seller_ntn: r.seller_ntn ?? null, seller_strn: r.seller_strn ?? null,
      buyer_ntn: r.buyer_ntn ?? null, buyer_strn: r.buyer_strn ?? null,
    } : null,
  };
}

async function ensureIndexes(col) {
  await col.createIndex({ 'pakistan.seller_ntn': 1, invoice_date: 1 }, { name: 'supplier_by_date' });
  await col.createIndex({ vendor: 1, invoice_date: -1 }, { name: 'vendor_by_date' });
  await col.createIndex({ 'pakistan.fbr_invoice_number': 1 },
    { name: 'fbr_invoice_number_unique', unique: true, partialFilterExpression: { 'pakistan.fbr_invoice_number': { $type: 'string' } } });
}

/* Upsert every extracted document; returns how many were new, changed and unchanged.
   When one run has the same invoice twice (a text PDF and a photo of it), the text PDF is kept. */
async function saveAll(db, docs) {
  const col = db.collection(COLLECTION);
  await ensureIndexes(col);
  const byKey = new Map();
  let sameInvoice = 0;
  for (const d of docs) {
    if (!d || !d.result) continue;
    const doc = toDocument(d), held = byKey.get(doc._id);
    if (held) { sameInvoice++; if (held.ocr && !doc.ocr) byKey.set(doc._id, doc); continue; }
    byKey.set(doc._id, doc);
  }
  const ops = [...byKey.values()].map(({ _id, ...fields }) =>
    ({ updateOne: { filter: { _id }, update: { $set: fields, $setOnInsert: { first_saved_at: new Date() } }, upsert: true } }));
  if (!ops.length) return { inserted: 0, changed: 0, unchanged: 0, same_invoice_twice: sameInvoice, refused: [] };
  let res, refused = [];
  try {
    res = await col.bulkWrite(ops, { ordered: false });
  } catch (e) {
    if (!e.result || !e.writeErrors) throw e;
    res = e.result;
    refused = [].concat(e.writeErrors).map(w => ({
      key: ops[w.index].updateOne.filter._id,
      reason: w.code === 11000 ? 'another stored invoice has the same FBR invoice number' : (w.errmsg || String(w.code)),
    }));
  }
  return { inserted: res.upsertedCount, changed: res.modifiedCount, unchanged: res.matchedCount - res.modifiedCount, same_invoice_twice: sameInvoice, refused };
}

/* Aggregation pipeline: sales tax per month and supplier, from the stored Pakistani invoices. */
function registerPipeline({ from, to } = {}) {
  const date = { $type: 'date' };
  if (from) date.$gte = asDate(from);
  if (to) date.$lte = asDate(to);
  return [
    { $match: { pakistan: { $ne: null }, invoice_date: date } },
    { $group: {
      _id: { month: { $dateToString: { format: '%Y-%m', date: '$invoice_date' } }, seller_ntn: '$pakistan.seller_ntn' },
      supplier: { $first: '$vendor' },
      invoices: { $sum: 1 },
      value_excl_tax: { $sum: '$subtotal' },
      sales_tax: { $sum: '$tax' },
      value_incl_tax: { $sum: '$total' },
      failed_checks: { $sum: { $cond: [{ $eq: ['$check.ok', false] }, 1, 0] } },
    } },
    { $sort: { '_id.month': 1, '_id.seller_ntn': 1 } },
    { $project: {
      _id: 0, month: '$_id.month', seller_ntn: '$_id.seller_ntn', supplier: '$supplier', invoices: '$invoices',
      value_excl_tax: { $round: ['$value_excl_tax', 2] }, sales_tax: { $round: ['$sales_tax', 2] }, value_incl_tax: { $round: ['$value_incl_tax', 2] },
      failed_checks: '$failed_checks',
    } },
  ];
}

async function monthlyRegister(db, opts) {
  return db.collection(COLLECTION).aggregate(registerPipeline(opts)).toArray();
}

module.exports = { COLLECTION, docKey, toDocument, ensureIndexes, saveAll, registerPipeline, monthlyRegister };
