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
    { header: 'Tax rate %', key: 'tax_rate', type: 'number', width: 10 },
    { header: 'Total', key: 'total', type: 'number', width: 12 }, { header: 'Line items', key: 'n_items', type: 'number', width: 10 },
    { header: 'Math check', key: 'check', width: 28 }, { header: 'Notes', key: 'notes', width: 50 },
  ];
  const itemColumns = [
    { header: 'File', key: 'file', width: 22 }, { header: 'Vendor', key: 'vendor', width: 30 }, { header: 'Invoice number', key: 'invoice_number', width: 16 },
    { header: 'Description', key: 'description', width: 40 }, { header: 'Qty', key: 'qty', type: 'number', width: 8 },
    { header: 'Unit price', key: 'unit_price', type: 'number', width: 12 }, { header: 'Amount', key: 'amount', type: 'number', width: 12 },
    { header: 'Currency', key: 'currency', width: 10 },
  ];
  // Pakistan: one row per sales tax invoice, with the fields a sales tax return and FBR digital invoicing ask for.
  const registerColumns = [
    { header: 'Invoice date', key: 'invoice_date', type: 'date', width: 13 }, { header: 'Invoice number', key: 'invoice_number', width: 16 },
    { header: 'FBR invoice number', key: 'fbr_invoice_number', width: 26 }, { header: 'Supplier', key: 'vendor', width: 30 },
    { header: 'Supplier NTN', key: 'seller_ntn', width: 15 }, { header: 'Supplier STRN', key: 'seller_strn', width: 16 },
    { header: 'Buyer NTN', key: 'buyer_ntn', width: 15 }, { header: 'Buyer STRN', key: 'buyer_strn', width: 16 },
    { header: 'Value excl. sales tax', key: 'subtotal', type: 'number', width: 16 }, { header: 'Sales tax rate %', key: 'tax_rate', type: 'number', width: 12 },
    { header: 'Sales tax', key: 'tax', type: 'number', width: 12 }, { header: 'Value incl. sales tax', key: 'total', type: 'number', width: 16 },
    { header: 'Math check', key: 'check', width: 28 }, { header: 'File', key: 'file', width: 22 },
  ];
  const PK_KEYS = ['seller_ntn', 'seller_strn', 'buyer_ntn', 'buyer_strn', 'fbr_invoice_number'];
  const isPk = r => PK_KEYS.some(k => r[k]);
  // { ok: true|false|null, label, problems }
  function checkStatus(r) {
    const c = r.checks || {}, problems = [];
    if (c.subtotal_plus_tax_matches_total === false) problems.push('subtotal + tax is not equal to the total');
    if (c.items_match_subtotal === false) problems.push('line items do not add up to the subtotal');
    if (c.rows_multiply === false) problems.push('a row where qty × price is not the amount');
    if (c.tax_matches_rate === false) problems.push(`tax is not ${r.tax_rate}% of the subtotal`);
    if (r.total == null) problems.push('no total found');
    const known = ['items_match_subtotal', 'subtotal_plus_tax_matches_total', 'rows_multiply', 'tax_matches_rate'].some(k => c[k] != null);
    return { ok: problems.length ? false : known ? true : null, label: problems.length ? 'Check: ' + problems.join('; ') : known ? 'OK, totals add up' : 'Not checked', problems };
  }
  function tables(docs) {
    const invoices = [], items = [], register = [];
    for (const d of docs) {
      const r = d.result;
      invoices.push({ file: d.file, vendor: r.vendor, invoice_number: r.invoice_number, invoice_date: r.invoice_date, due_date: r.due_date, currency: r.currency, subtotal: r.subtotal, tax: r.tax, tax_rate: r.tax_rate, total: r.total, n_items: r.items.length, check: checkStatus(r).label, notes: (r.notes || []).join(' ') });
      if (isPk(r)) register.push({ file: d.file, vendor: r.vendor, invoice_number: r.invoice_number, invoice_date: r.invoice_date, fbr_invoice_number: r.fbr_invoice_number, seller_ntn: r.seller_ntn, seller_strn: r.seller_strn, buyer_ntn: r.buyer_ntn, buyer_strn: r.buyer_strn, subtotal: r.subtotal, tax_rate: r.tax_rate, tax: r.tax, total: r.total, check: checkStatus(r).label });
      for (const it of r.items) items.push({ file: d.file, vendor: r.vendor, invoice_number: r.invoice_number, description: it.description, qty: it.qty, unit_price: it.unit_price, amount: it.amount, currency: r.currency });
    }
    return { invoices, items, register };
  }
  return { invoiceColumns, itemColumns, registerColumns, checkStatus, tables, isPk };
});
