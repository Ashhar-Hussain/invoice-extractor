// Scanned images: OCR with Tesseract.js, then the same extractor, compared with the answer key.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { createWorker } from 'tesseract.js';
import { newScore, scoreDoc, summary } from './score.mjs';
const require = createRequire(import.meta.url);
const X = require('../src/extract.js');
const here = path.dirname(fileURLToPath(import.meta.url));
const dir = path.join(here, '..', 'samples');
const truth = Object.fromEntries(JSON.parse(fs.readFileSync(path.join(dir, 'ground_truth.json'), 'utf8')).map(t => [t.file, t]));
const scans = JSON.parse(fs.readFileSync(path.join(dir, 'scans', 'index.json'), 'utf8'));

const opts = { cachePath: path.join(here, '..', '.cache') };
if (process.env.TESS_LANG_PATH) Object.assign(opts, { langPath: process.env.TESS_LANG_PATH, gzip: true });   // local copy of the English data
const worker = await createWorker('eng', 1, opts);
const score = newScore(); let fails = []; const t0 = Date.now();
for (const s of scans) {
  const { data } = await worker.recognize(path.join(dir, 'scans', s.file), { rotateAuto: true }, { blocks: true });
  const r = X.extract(X.buildLines(X.fromTesseract(data), { yDown: true }));
  fails = fails.concat(scoreDoc(score, r, truth[s.source], `${s.file} (${s.source})`));
}
await worker.terminate();
const out = { input: 'scanned images (OCR)', n_docs: scans.length, seconds_per_page: +((Date.now() - t0) / 1000 / scans.length).toFixed(1), ...summary(score) };
console.log(JSON.stringify(out, null, 1));
if (process.argv.includes('--fails')) console.log(fails.join('\n'));
fs.writeFileSync(path.join(here, 'results_scans.json'), JSON.stringify(out, null, 1) + '\n');
if (process.argv.includes('--strict') && out.accuracy < 0.95) process.exit(1);
