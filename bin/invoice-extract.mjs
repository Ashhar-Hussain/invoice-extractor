#!/usr/bin/env node
// Command line: node bin/invoice-extract.mjs <files or folders> [--out results.xlsx|.csv|.json]
// Text PDFs are read directly. Images (and scanned PDFs, if pdftoppm is installed) go through OCR.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const X = require('../src/extract.js'), XL = require('../src/xlsx.js'), T = require('../src/tables.js');

const args = process.argv.slice(2);
const outIdx = args.indexOf('--out');
const out = outIdx >= 0 ? args[outIdx + 1] : null;
const inputs = args.filter((a, i) => !a.startsWith('--') && i !== outIdx + 1);
if (!inputs.length) {
  console.log('Usage: invoice-extract <files or folders> [--out results.xlsx | results.csv | results.json]');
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
if (!out) console.log(JSON.stringify(docs, null, 2));
else if (/\.xlsx$/i.test(out)) fs.writeFileSync(out, XL.build([{ name: 'Invoices', columns: T.invoiceColumns, rows: invoices }, { name: 'Line items', columns: T.itemColumns, rows: items }]));
else if (/\.csv$/i.test(out)) { fs.writeFileSync(out, XL.csv(T.invoiceColumns, invoices)); fs.writeFileSync(out.replace(/\.csv$/i, '_items.csv'), XL.csv(T.itemColumns, items)); }
else fs.writeFileSync(out, JSON.stringify(docs, null, 2));
if (out) console.error(`saved ${out}`);
