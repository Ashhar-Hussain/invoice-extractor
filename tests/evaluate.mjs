// Text PDFs: run the extractor on every sample and compare with the answer key.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { newScore, scoreDoc, summary } from './score.mjs';
import { pdfItems } from './pdf-items.mjs';
const require = createRequire(import.meta.url);
const X = require('../src/extract.js');
const here = path.dirname(fileURLToPath(import.meta.url));
const dir = path.join(here, '..', 'samples');
const truth = JSON.parse(fs.readFileSync(path.join(dir, 'ground_truth.json'), 'utf8'));

const score = newScore(); let fails = [];
for (const t of truth) {
  const r = X.extract(X.buildLines(await pdfItems(path.join(dir, t.file))));
  fails = fails.concat(scoreDoc(score, r, t, t.file));
}
const s = { input: 'text PDFs', n_docs: truth.length, ...summary(score) };
console.log(JSON.stringify(s, null, 1));
if (process.argv.includes('--fails')) console.log(fails.join('\n'));
fs.writeFileSync(path.join(here, 'results_text_pdfs.json'), JSON.stringify(s, null, 1) + '\n');
if (process.argv.includes('--strict') && s.accuracy < 0.99) process.exit(1);
