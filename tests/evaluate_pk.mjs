// Pakistani sales tax invoices and till receipts: the text PDFs, and with --ocr their phone-style scans.
// Scores the usual fields plus tax rate, supplier and buyer NTN and STRN, and the FBR invoice number.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { newScore, scoreDoc, summary } from './score.mjs';
import { pdfItems } from './pdf-items.mjs';
const require = createRequire(import.meta.url);
const X = require('../src/extract.js');
const here = path.dirname(fileURLToPath(import.meta.url));
const dir = path.join(here, '..', 'samples', 'pk');
const truth = JSON.parse(fs.readFileSync(path.join(dir, 'ground_truth.json'), 'utf8'));
const byFile = Object.fromEntries(truth.map(t => [t.file, t]));
export const PK_FIELDS = ['tax_rate', 'seller_ntn', 'seller_strn', 'buyer_ntn', 'buyer_strn', 'fbr_invoice_number'];
const norm = s => (s == null ? null : String(s).toLowerCase().replace(/[^a-z0-9]/g, ''));

function scorePk(score, r, t, label) {
  const fails = [];
  for (const f of PK_FIELDS) {
    const ok = f === 'tax_rate' ? (t[f] == null ? r[f] == null : r[f] != null && Math.abs(r[f] - t[f]) < 1e-6) : norm(r[f]) === norm(t[f]);
    score[f] = score[f] || [0, 0]; score[f][1]++; if (ok) score[f][0]++;
    else fails.push(`${label} ${f}: got ${JSON.stringify(r[f])} want ${JSON.stringify(t[f])}`);
  }
  return fails;
}
function report(input, n, base, pk, extra = {}) {
  const b = summary(base);
  const ok = PK_FIELDS.reduce((s, f) => s + pk[f][0], 0), all = PK_FIELDS.reduce((s, f) => s + pk[f][1], 0);
  return { input, n_docs: n, ...extra, per_field: { ...b.per_field, ...Object.fromEntries(PK_FIELDS.map(f => [f, `${pk[f][0]}/${pk[f][1]}`])) },
    correct: b.correct + ok, total: b.total + all, accuracy: +((b.correct + ok) / (b.total + all)).toFixed(4) };
}

let failed = false;
{
  const base = newScore(), pk = {}; let fails = [];
  for (const t of truth) {
    const r = X.extract(X.buildLines(await pdfItems(path.join(dir, t.file))));
    fails = fails.concat(scoreDoc(base, r, t, t.file), scorePk(pk, r, t, t.file));
  }
  const s = report('Pakistani sales tax invoices and receipts, text PDFs', truth.length, base, pk);
  console.log(JSON.stringify(s, null, 1));
  if (process.argv.includes('--fails') && fails.length) console.log(fails.join('\n'));
  fs.writeFileSync(path.join(here, 'results_pk_text_pdfs.json'), JSON.stringify(s, null, 1) + '\n');
  if (s.accuracy < 0.99) failed = true;
}
if (process.argv.includes('--ocr')) {
  const { createWorker } = await import('tesseract.js');
  const scans = JSON.parse(fs.readFileSync(path.join(dir, 'scans', 'index.json'), 'utf8'));
  const opts = { cachePath: path.join(here, '..', '.cache') };
  if (process.env.TESS_LANG_PATH) Object.assign(opts, { langPath: process.env.TESS_LANG_PATH, gzip: true });
  const worker = await createWorker('eng', 1, opts);
  const base = newScore(), pk = {}; let fails = []; const t0 = Date.now();
  for (const s of scans) {
    const { data } = await worker.recognize(path.join(dir, 'scans', s.file), { rotateAuto: true }, { blocks: true });
    const r = X.extract(X.buildLines(X.fromTesseract(data), { yDown: true }));
    const label = `${s.file} (${s.source})`;
    fails = fails.concat(scoreDoc(base, r, byFile[s.source], label), scorePk(pk, r, byFile[s.source], label));
  }
  await worker.terminate();
  const out = report('Pakistani documents, phone-style scans (OCR)', scans.length, base, pk, { seconds_per_page: +((Date.now() - t0) / 1000 / scans.length).toFixed(1) });
  console.log(JSON.stringify(out, null, 1));
  if (process.argv.includes('--fails') && fails.length) console.log(fails.join('\n'));
  fs.writeFileSync(path.join(here, 'results_pk_scans.json'), JSON.stringify(out, null, 1) + '\n');
  if (out.accuracy < 0.95) failed = true;
}
if (process.argv.includes('--strict') && failed) process.exit(1);
