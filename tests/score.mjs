// Field-by-field scoring against the answer key.
export const FIELDS = ['vendor', 'invoice_number', 'invoice_date', 'due_date', 'currency', 'subtotal', 'tax', 'total', 'items'];
const norm = s => (s == null ? null : String(s).toLowerCase().replace(/[^a-z0-9]/g, ''));
const eqNum = (a, b) => a != null && b != null && Math.abs(a - b) < 0.011;
const rows = items => items.map(i => [i.description, i.qty, i.unit_price, i.amount]);

export function newScore() { return Object.fromEntries(FIELDS.map(f => [f, [0, 0]])); }

// Adds one document to the score; returns a list of mismatches.
export function scoreDoc(score, r, t, label) {
  const fails = [];
  for (const f of FIELDS) {
    let ok;
    if (f === 'items') ok = r.items.length === t.items.length && r.items.every((it, i) => eqNum(it.amount, t.items[i].amount) && eqNum(it.qty, t.items[i].qty) && eqNum(it.unit_price, t.items[i].unit_price) && norm(it.description) === norm(t.items[i].description));
    else if (['subtotal', 'tax', 'total'].includes(f)) ok = eqNum(r[f], t[f]);
    else if (f === 'due_date' && t[f] == null) continue;   // receipts have no due date
    else ok = norm(r[f]) === norm(t[f]);
    score[f][1]++;
    if (ok) score[f][0]++;
    else fails.push(`${label} ${f}: got ${JSON.stringify(f === 'items' ? rows(r.items) : r[f])} want ${JSON.stringify(f === 'items' ? rows(t.items) : t[f])}`);
  }
  return fails;
}

export function summary(score) {
  const ok = FIELDS.reduce((s, f) => s + score[f][0], 0), n = FIELDS.reduce((s, f) => s + score[f][1], 0);
  return { per_field: Object.fromEntries(FIELDS.map(f => [f, `${score[f][0]}/${score[f][1]}`])), correct: ok, total: n, accuracy: +(ok / n).toFixed(4) };
}
