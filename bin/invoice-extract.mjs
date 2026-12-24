#!/usr/bin/env node
// Command line: node bin/invoice-extract.mjs <files or folders> [--out results.xlsx|.csv|.json]
//                 [--mongodb mongodb://host/db] [--register [--from YYYY-MM-DD] [--to YYYY-MM-DD]]
// Text PDFs are read directly. Images (and scanned PDFs, if pdftoppm is installed) go through OCR.
// --mongodb saves one document per invoice (line items embedded); --register prints the monthly sales tax
// register (Pakistani invoices) computed in MongoDB. With --register and no files, it only reports.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const X = require('../src/extract.js'), XL = require('../src/xlsx.js'), T = require('../src/tables.js');

const args = process.argv.slice(2);
const VALUE_FLAGS = ['--out', '--mongodb', '--from', '--to'];
const valueOf = name => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : null; };
const takesValue = new Set(VALUE_FLAGS.map(n => args.indexOf(n)).filter(i => i >= 0).map(i => i + 1));
const out = valueOf('--out'), mongoUrl = valueOf('--mongodb'), wantRegister = args.includes('--register');
const inputs = args.filter((a, i) => !a.startsWith('--') && !takesValue.has(i));
if (!inputs.length && !(mongoUrl && wantRegister)) {
  console.log('Usage: invoice-extract <files or folders> [--out results.xlsx | results.csv | results.json] [--mongodb URL] [--register]');
  process.exit(1);
}
const IMG = /\.(png|jpe?g|webp|bmp|tiff?)$/i;
const files = inputs.flatMap(p => fs.statSync(p).isDirectory() ? fs.readdirSync(p).filter(f => /\.pdf$/i.test(f) || IMG.test(f)).sort().map(f => path.join(p, f)) : [p]);

let worker = null;
async function ocr(file) {
  if (!worker) { const { createWorker } = await import('tesseract.js'); worker = await createWorker('eng', 1, { cachePath: path.join(os.homedir(), '.cache', 'invoice-extractor') }); }
  const { data } = await worker.recognize(file, { rotateAuto: true }, { blocks: true });
  return data;
}

async function readFile(file) {
  if (IMG.test(file)) return { lines: X.buildLines(X.fromTesseract(await ocr(file)), { yDown: true }), ocr: true };
  const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs');
  const doc = await pdfjs.getDocument({ data: new Uint8Array(fs.readFileSync(file)), useSystemFonts: true, verbosity: 0 }).promise;
  const items = [];
  for (let p = 1; p <= doc.numPages; p++) {
    const tc = await (await doc.getPage(p)).getTextContent();
    for (const it of tc.items) items.push({ str: it.str, x: it.transform[4], y: it.transform[5], w: it.width, h: it.height || Math.hypot(it.transform[2], it.transform[3]), page: p });
  }
  await doc.destroy();
  if (items.map(i => i.str).join('').trim().length >= 20) return { lines: X.buildLines(items), ocr: false };
  // scanned PDF: render pages with pdftoppm (poppler) and OCR them
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'inv-'));
  try { execFileSync('pdftoppm', ['-r', '200', '-png', file, path.join(tmp, 'p')]); }
  catch { throw new Error('this PDF has no text layer; install poppler (pdftoppm) to OCR it, or use the web app'); }
  const ocrItems = [];
  const pages = fs.readdirSync(tmp).filter(f => f.endsWith('.png')).sort();
  for (let i = 0; i < pages.length; i++) ocrItems.push(...X.fromTesseract(await ocr(path.join(tmp, pages[i])), i + 1));
  fs.rmSync(tmp, { recursive: true, force: true });
  return { lines: X.buildLines(ocrItems, { yDown: true }), ocr: true };
}

const docs = [];
for (const f of files) {
  try {
    const { lines, ocr: usedOcr } = await readFile(f);
    const result = X.extract(lines);
    docs.push({ file: path.basename(f), ocr: usedOcr, result });
    const st = T.checkStatus(result);
    console.error(`${st.ok ? 'ok   ' : st.ok === false ? 'CHECK' : '     '} ${path.basename(f)}  ${result.vendor || '?'}  ${result.invoice_number || '?'}  ${result.currency || ''} ${result.total ?? '?'}${usedOcr ? '  (OCR)' : ''}`);
  } catch (e) { console.error(`error ${f}: ${e.message}`); }
}
if (worker) await worker.terminate();
const { invoices, items } = T.tables(docs);
if (out) {
  if (/\.xlsx$/i.test(out)) fs.writeFileSync(out, XL.build([{ name: 'Invoices', columns: T.invoiceColumns, rows: invoices }, { name: 'Line items', columns: T.itemColumns, rows: items }]));
  else if (/\.csv$/i.test(out)) { fs.writeFileSync(out, XL.csv(T.invoiceColumns, invoices)); fs.writeFileSync(out.replace(/\.csv$/i, '_items.csv'), XL.csv(T.itemColumns, items)); }
  else fs.writeFileSync(out, JSON.stringify(docs, null, 2));
  console.error(`saved ${out}`);
} else if (!mongoUrl) console.log(JSON.stringify(docs, null, 2));

if (mongoUrl) {
  const { MongoClient } = require('mongodb');
  const M = require('../src/mongo.js');
  // database: the name in the URL (mongodb://host/name), else invoice_extractor
  const named = /^mongodb(?:\+srv)?:\/\/[^/]+\/([^?/]+)/.exec(mongoUrl);
  const client = new MongoClient(mongoUrl, { serverSelectionTimeoutMS: 8000 });
  try {
    await client.connect();
    const db = client.db(named ? decodeURIComponent(named[1]) : 'invoice_extractor');
    if (docs.length) {
      const r = await M.saveAll(db, docs);
      console.error(`MongoDB ${db.databaseName}.${M.COLLECTION}: ${r.inserted} new, ${r.changed} changed, ${r.unchanged} unchanged`
        + (r.same_invoice_twice ? `, ${r.same_invoice_twice} given twice (kept the text PDF)` : ''));
      for (const x of r.refused) console.error(`  not saved: ${x.key} (${x.reason})`);
    }
    if (wantRegister) console.log(JSON.stringify(await M.monthlyRegister(db, { from: valueOf('--from'), to: valueOf('--to') }), null, 2));
  } finally {
    await client.close();
  }
}
