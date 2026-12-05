/* Turns extraction results into the two export tables (one row per document, one row per line item). */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.InvoiceTables = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const invoiceColumns = [
    { header: 'File', key: 'file', width: 22 }, { header: 'Vendor', key: 'vendor', width: 30 },
    { header: 'Invoice number', key: 'invoice_number', width: 16 }, { header: 'Invoice date', key: 'invoice_date', type: 'date', width: 13 },
    { header: 'Due date', key: 'due_date', type: 'date', width: 13 }, { header: 'Currency', key: 'currency', width: 10 },
    { header: 'Subtotal', key: 'subtotal', type: 'number', width: 12 }, { header: 'Tax', key: 'tax', type: 'number', width: 11 },
    { header: 'Total', key: 'total', type: 'number', width: 12 }, { header: 'Line items', key: 'n_items', type: 'number', width: 10 },
    { header: 'Math check', key: 'check', width: 28 }, { header: 'Notes', key: 'notes', width: 50 },
  ];
  const itemColumns = [
    { header: 'File', key: 'file', width: 22 }, { header: 'Vendor', key: 'vendor', width: 30 }, { header: 'Invoice number', key: 'invoice_number', width: 16 },
    { header: 'Description', key: 'description', width: 40 }, { header: 'Qty', key: 'qty', type: 'number', width: 8 },
    { header: 'Unit price', key: 'unit_price', type: 'number', width: 12 }, { header: 'Amount', key: 'amount', type: 'number', width: 12 },
    { header: 'Currency', key: 'currency', width: 10 },
  ];
  // { ok: true|false|null, label, problems }
  function checkStatus(r) {
    const c = r.checks || {}, problems = [];
    if (c.subtotal_plus_tax_matches_total === false) problems.push('subtotal + tax is not equal to the total');
    if (c.items_match_subtotal === false) problems.push('line items do not add up to the subtotal');
    if (c.rows_multiply === false) problems.push('a row where qty × price is not the amount');
    if (r.total == null) problems.push('no total found');
    const known = ['items_match_subtotal', 'subtotal_plus_tax_matches_total', 'rows_multiply'].some(k => c[k] != null);
    return { ok: problems.length ? false : known ? true : null, label: problems.length ? 'Check: ' + problems.join('; ') : known ? 'OK, totals add up' : 'Not checked', problems };
  }
  function tables(docs) {
    const invoices = [], items = [];
    for (const d of docs) {
      const r = d.result;
      invoices.push({ file: d.file, vendor: r.vendor, invoice_number: r.invoice_number, invoice_date: r.invoice_date, due_date: r.due_date, currency: r.currency, subtotal: r.subtotal, tax: r.tax, total: r.total, n_items: r.items.length, check: checkStatus(r).label, notes: (r.notes || []).join(' ') });
      for (const it of r.items) items.push({ file: d.file, vendor: r.vendor, invoice_number: r.invoice_number, description: it.description, qty: it.qty, unit_price: it.unit_price, amount: it.amount, currency: r.currency });
    }
    return { invoices, items };
  }
  return { invoiceColumns, itemColumns, checkStatus, tables };
});
