// Browser app: read PDFs and images, extract fields, let people fix them, export.
import * as pdfjsLib from './vendor/pdf.min.mjs';
pdfjsLib.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdf.worker.min.mjs', import.meta.url).href;

const X = window.InvoiceExtract, XL = window.MiniXLSX, T = window.InvoiceTables;
const TESSERACT_URL = 'https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js';
const SAMPLES = ['pk/pk_invoice_01.pdf', 'pk/pk_invoice_02.pdf', 'pk/pk_invoice_03.pdf', 'pk/pk_receipt_01.pdf', 'pk/scans/pk_scan_01.jpg', 'invoice_01.pdf', 'invoice_02.pdf', 'invoice_03.pdf', 'invoice_05.pdf', 'receipt_03.pdf', 'scans/scan_02.jpg', 'scans/scan_10.jpg'];
const IMG_RE = /\.(png|jpe?g|webp|bmp|gif)$/i;
const MAX_PAGES = 20;

const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = v => (v == null || v === '' || !isFinite(v)) ? '' : Number(v).toFixed(2);
const fmtQty = v => (v == null || v === '' || !isFinite(v)) ? '' : String(+(+v).toFixed(4));
const money = v => Number(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = v => { const s = String(v ?? '').trim(); return s === '' ? null : X.parseNumber(s, 'us'); };

const docs = [];
const queue = [];
let selected = null, busy = false, nextId = 1;

// ---------- OCR (loaded only when a scanned page or photo needs it) ----------
let tessWorker = null, ocrProgress = null;
function loadScript(src) {
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = src; s.async = true; s.crossOrigin = 'anonymous';
    s.onload = resolve; s.onerror = () => reject(new Error('Could not load the OCR engine. Check your connection and try again.'));
    document.head.appendChild(s);
  });
}
async function ocr(source, onProgress) {
  if (!tessWorker) {
    if (!window.Tesseract) await loadScript(TESSERACT_URL);
    tessWorker = await window.Tesseract.createWorker('eng', 1, {
      logger: m => { if (ocrProgress && m.status === 'recognizing text') ocrProgress(m.progress); },
    });
  }
  ocrProgress = onProgress;
  try {
    const { data } = await tessWorker.recognize(source, { rotateAuto: true }, { blocks: true });
    return data;
  } finally { ocrProgress = null; }
}

// ---------- reading files ----------
function canvasFor(w, h) {
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h));
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
  return [c, ctx];
}
function thumbFrom(canvas) {
  const k = Math.min(1, 600 / canvas.width);
  const [t, ctx] = canvasFor(canvas.width * k, canvas.height * k);
  ctx.drawImage(canvas, 0, 0, t.width, t.height);
  return new Promise(res => t.toBlob(b => res(b ? URL.createObjectURL(b) : null), 'image/jpeg', 0.86));
}

async function readPdf(doc) {
  let pdf;
  try {
    pdf = await pdfjsLib.getDocument({ data: new Uint8Array(await doc.file.arrayBuffer()) }).promise;
  } catch (e) {
    throw new Error(e && e.name === 'PasswordException' ? 'This PDF is password-protected.' : 'Could not open this PDF.');
  }
  const items = [];
  let usedOcr = false;
  const pages = Math.min(pdf.numPages, MAX_PAGES);
  for (let p = 1; p <= pages; p++) {
    const page = await pdf.getPage(p);
    if (p === 1) {
      const base = page.getViewport({ scale: 1 }), vp = page.getViewport({ scale: 600 / base.width });
      const [c, ctx] = canvasFor(vp.width, vp.height);
      await page.render({ canvasContext: ctx, viewport: vp }).promise;
      doc.thumb = await thumbFrom(c);
      renderRow(doc);
    }
    const tc = await page.getTextContent();
    if (tc.items.map(i => i.str).join('').trim().length >= 20) {
      for (const it of tc.items) items.push({ str: it.str, x: it.transform[4], y: it.transform[5], w: it.width, h: it.height || Math.hypot(it.transform[2], it.transform[3]), page: p });
    } else {
      // scanned page: render it and run OCR, then map the words back to PDF coordinates
      usedOcr = true;
      setStage(doc, pages > 1 ? `OCR, page ${p} of ${pages}` : 'OCR');
      const scale = 2.6, vp = page.getViewport({ scale }), H = page.getViewport({ scale: 1 }).height;
      const [c, ctx] = canvasFor(vp.width, vp.height);
      await page.render({ canvasContext: ctx, viewport: vp }).promise;
      const data = await ocr(c, pr => setProgress(doc, pr));
      for (const it of X.fromTesseract(data, p)) items.push(Object.assign(it, { x: it.x / scale, y: H - it.y / scale, w: it.w / scale, h: it.h / scale }));
    }
  }
  if (pdf.numPages > pages) doc.warn = `Only the first ${pages} of ${pdf.numPages} pages were read.`;
  await pdf.destroy();
  return { lines: X.buildLines(items), usedOcr };
}

async function readImage(doc) {
  setStage(doc, 'OCR');
  let bmp;
  try { bmp = await createImageBitmap(doc.file, { imageOrientation: 'from-image' }); }
  catch {
    try { bmp = await createImageBitmap(doc.file); }
    catch { throw new Error('This browser cannot open this image type. Please use JPG or PNG.'); }
  }
  const big = Math.max(bmp.width, bmp.height);
  const k = big > 3200 ? 3200 / big : big < 1000 ? 1600 / big : 1;   // keep OCR text at a readable size
  const [c, ctx] = canvasFor(bmp.width * k, bmp.height * k);
  ctx.drawImage(bmp, 0, 0, c.width, c.height);
  if (bmp.close) bmp.close();
  doc.thumb = await thumbFrom(c);
  renderRow(doc);
  const data = await ocr(c, pr => setProgress(doc, pr));
  return { lines: X.buildLines(X.fromTesseract(data), { yDown: true }), usedOcr: true };
}

async function processDoc(doc) {
  doc.status = 'busy'; doc.stage = 'Reading'; doc.progress = null;
  renderRow(doc); renderStats();
  const t0 = performance.now();
  try {
    const isPdf = doc.file.type === 'application/pdf' || /\.pdf$/i.test(doc.name);
    const isImg = /^image\//.test(doc.file.type) || IMG_RE.test(doc.name);
    if (!isPdf && !isImg) throw new Error('Not a PDF or image file.');
    const { lines, usedOcr } = isPdf ? await readPdf(doc) : await readImage(doc);
    if (!lines.length) throw new Error('No text found in this file.');
    doc.lines = lines; doc.ocr = usedOcr;
    doc.result = X.extract(lines);
    doc.status = 'done';
  } catch (e) {
    console.error(doc.name, e);
    doc.status = 'error'; doc.error = (e && e.message) || String(e);
  }
  doc.ms = performance.now() - t0;
  renderRow(doc); renderStats(); updateButtons();
  if (selected == null && doc.status === 'done') select(doc.id);
  else if (selected === doc.id) renderDetail();
}

async function pump() {
  if (busy) return;
  busy = true;
  while (queue.length) await processDoc(queue.shift());
  busy = false;
  renderStats(); updateButtons();
}

function addFiles(list, sample = false) {
  const files = [...(list || [])].filter(f => f && f.size > 0);
  if (!files.length) return;
  $('results').hidden = false;
  let added = 0;
  for (const f of files) {
    if (sample && docs.some(d => d.sample && d.name === f.name)) continue;
    if (f.size > 60 * 1024 * 1024) { toast(`${f.name} is larger than 60 MB and was skipped.`); continue; }
    const doc = { id: nextId++, name: f.name, file: f, status: 'queued', sample, url: URL.createObjectURL(f) };
    docs.push(doc); queue.push(doc); added++;
    $('rows').insertAdjacentHTML('beforeend', `<tr class="row" tabindex="0" data-id="${doc.id}"></tr>`);
    renderRow(doc);
  }
  if (!added) return;
  renderStats(); updateButtons();
  $('results').scrollIntoView({ behavior: 'smooth', block: 'start' });
  pump();
}

// ---------- rendering ----------
function statusHtml(doc) {
  if (doc.status === 'queued') return '<span class="status busy">Waiting</span>';
  if (doc.status === 'busy') {
    const bar = doc.progress != null ? `<div class="bar"><i style="width:${Math.round(doc.progress * 100)}%"></i></div>` : '';
    return `<span class="status busy"><span class="spin"></span>${esc(doc.stage || 'Reading')}</span>${bar}`;
  }
  if (doc.status === 'error') return '<span class="status err">✕ Could not read</span>';
  const st = T.checkStatus(doc.result);
  if (st.ok === true) return '<span class="status ok" title="Line items, subtotal, tax and total agree">✓ Adds up</span>';
  if (st.ok === false) return `<span class="status warn" title="${esc(st.problems.join('; '))}">! Check</span>`;
  return '<span class="status">– Not checked</span>';
}

function renderRow(doc) {
  const tr = document.querySelector(`tr[data-id="${doc.id}"]`);
  if (!tr) return;
  const r = doc.result;
  const sub = doc.status === 'done' ? `${doc.ocr ? 'OCR' : 'Text PDF'} · ${r.items.length} item${r.items.length === 1 ? '' : 's'}${doc.sample ? ' · sample' : ''}`
    : doc.status === 'error' ? 'Error' : doc.status === 'busy' ? 'Reading…' : 'In the queue';
  const head = `<td><div class="doc"><span class="thumb"${doc.thumb ? ` style="background-image:url('${doc.thumb}')"` : ''}></span><div><div class="name" title="${esc(doc.name)}">${esc(doc.name)}</div><div class="sub">${esc(sub)}</div></div></div></td>`;
  if (doc.status !== 'done') {
    tr.innerHTML = head + `<td colspan="7">${doc.status === 'error' ? `<span class="err-box">${esc(doc.error)}</span>` : ''}</td><td class="st">${statusHtml(doc)}</td>`;
    return;
  }
  const txt = (f, cls, label, extra = '') => `<input class="cell ${cls}${r[f] == null || r[f] === '' ? (f === 'due_date' || f === 'tax' ? '' : ' empty') : ''}" data-f="${f}" value="${esc(r[f] ?? '')}" aria-label="${label}" ${extra}>`;
  const amt = (f, label) => `<input class="cell num w-amt${r[f] == null && f === 'total' ? ' empty' : ''}" data-f="${f}" inputmode="decimal" value="${fmt(r[f])}" aria-label="${label}">`;
  tr.innerHTML = head +
    `<td>${txt('vendor', 'w-vendor', 'Vendor')}</td>` +
    `<td>${txt('invoice_number', 'w-no', 'Invoice number')}</td>` +
    `<td>${txt('invoice_date', 'w-date', 'Invoice date', 'type="date"')}</td>` +
    `<td>${txt('currency', 'w-cur', 'Currency', 'maxlength="3"')}</td>` +
    `<td>${amt('subtotal', 'Subtotal')}</td><td>${amt('tax', 'Tax')}</td><td>${amt('total', 'Total')}</td>` +
    `<td class="st">${statusHtml(doc)}</td>`;
}

function setStage(doc, stage) { doc.stage = stage; doc.progress = null; renderRow(doc); }
function setProgress(doc, p) {
  doc.progress = p;
  const bar = document.querySelector(`tr[data-id="${doc.id}"] .bar i`);
  if (bar) bar.style.width = Math.round(p * 100) + '%';
  else renderRow(doc);
}
function refreshStatus(doc) {
  const cell = document.querySelector(`tr[data-id="${doc.id}"] td.st`);
  if (cell) cell.innerHTML = statusHtml(doc);
  const sub = document.querySelector(`tr[data-id="${doc.id}"] .sub`);
  if (sub && doc.result) sub.textContent = `${doc.ocr ? 'OCR' : 'Text PDF'} · ${doc.result.items.length} item${doc.result.items.length === 1 ? '' : 's'}${doc.sample ? ' · sample' : ''}`;
}

function renderStats() {
  const done = docs.filter(d => d.status === 'done');
  const statuses = done.map(d => T.checkStatus(d.result).ok);
  const ok = statuses.filter(s => s === true).length, bad = statuses.filter(s => s === false).length;
  const ocrN = done.filter(d => d.ocr).length, errN = docs.filter(d => d.status === 'error').length;
  const pending = docs.filter(d => d.status === 'busy' || d.status === 'queued').length;
  const totals = {};
  for (const d of done) if (d.result.total != null) { const k = d.result.currency || '?'; totals[k] = (totals[k] || 0) + d.result.total; }
  $('stats').innerHTML = [
    `<span class="chip"><b>${done.length}</b> of ${docs.length} read</span>`,
    done.length ? `<span class="chip good"><b>${ok}</b> add up</span>` : '',
    bad ? `<span class="chip warn"><b>${bad}</b> to check</span>` : '',
    ocrN ? `<span class="chip"><b>${ocrN}</b> read with OCR</span>` : '',
    errN ? `<span class="chip warn"><b>${errN}</b> could not be read</span>` : '',
    pending ? `<span class="chip"><span class="spin"></span><b>${pending}</b> in progress</span>` : '',
    Object.keys(totals).length ? `<span class="chip">Totals ${Object.entries(totals).map(([k, v]) => `<b>${esc(k)} ${money(v)}</b>`).join(' · ')}</span>` : '',
  ].join('');
}

function updateButtons() {
  const any = docs.some(d => d.status === 'done');
  for (const id of ['xlsx', 'csv', 'csvItems', 'json', 'copy']) $(id).disabled = !any;
}

function select(id) {
  selected = id;
  document.querySelectorAll('tr.row').forEach(tr => tr.classList.toggle('sel', +tr.dataset.id === id));
  renderDetail();
}

function renderDetail() {
  const el = $('detail');
  const doc = docs.find(d => d.id === selected);
  if (!doc || doc.status !== 'done') { el.hidden = true; el.innerHTML = ''; return; }
  const active = document.activeElement && el.contains(document.activeElement) ? { i: document.activeElement.closest('tr')?.dataset.i, k: document.activeElement.dataset.k } : null;
  const r = doc.result, c = r.checks || X.checks(r), cur = r.currency ? r.currency + ' ' : '';
  const rows = r.items.map((it, i) => `<tr data-i="${i}">
      <td><input class="cell" data-k="description" value="${esc(it.description)}" aria-label="Description, row ${i + 1}"></td>
      <td><input class="cell num" data-k="qty" inputmode="decimal" value="${fmtQty(it.qty)}" aria-label="Quantity, row ${i + 1}"></td>
      <td><input class="cell num" data-k="unit_price" inputmode="decimal" value="${fmt(it.unit_price)}" aria-label="Unit price, row ${i + 1}"></td>
      <td><input class="cell num" data-k="amount" inputmode="decimal" value="${fmt(it.amount)}" aria-label="Amount, row ${i + 1}"></td>
      <td><button class="del" type="button" data-del="${i}" title="Remove row" aria-label="Remove row ${i + 1}">×</button></td></tr>`).join('');
  const PK_FIELDS = [['seller_ntn', 'Supplier NTN'], ['seller_strn', 'Supplier STRN'], ['buyer_ntn', 'Buyer NTN'], ['buyer_strn', 'Buyer STRN'], ['fbr_invoice_number', 'FBR invoice no.']];
  const pkBox = T.isPk(r) ? `<div class="pk"><b>Pakistan sales tax</b>${r.tax_rate != null ? ` · rate ${esc(r.tax_rate)}%` : ''}<div class="pk-grid">${PK_FIELDS.map(([k, l]) => `<label class="field">${l}<input class="cell" data-dfield="${k}" value="${esc(r[k] || '')}" aria-label="${l}"></label>`).join('')}</div></div>` : '';
  const check = (v, okText, badText) => `<li><span class="ic ${v === true ? 'ok' : v === false ? 'warn' : 'na'}" aria-hidden="true">${v === true ? '✓' : v === false ? '!' : '–'}</span><span>${v === false ? badText : okText}${v == null ? ' (not enough data to check)' : ''}</span></li>`;
  el.innerHTML = `
    <div>
      <a class="preview" href="${doc.url}" target="_blank" rel="noopener" title="Open the original file">${doc.thumb ? `<img src="${doc.thumb}" alt="First page of ${esc(doc.name)}">` : ''}</a>
      <p class="preview-cap">${esc(doc.name)} · ${doc.ocr ? 'read with OCR' : 'text PDF'} · ${(doc.ms / 1000).toFixed(1)} s<br>Click the page to open the original.</p>
    </div>
    <div>
      <h3>${esc(r.vendor || 'Vendor not found')}</h3>
      <p class="meta">Invoice ${esc(r.invoice_number || 'number not found')} · ${esc(r.invoice_date || 'no date')}${r.due_date ? ' · due ' + esc(r.due_date) : ''} · total ${esc(cur)}${r.total != null ? money(r.total) : '?'}${doc.warn ? ' · ' + esc(doc.warn) : ''}</p>
      <label class="field">Due date <input class="cell" type="date" data-dfield="due_date" value="${esc(r.due_date || '')}" aria-label="Due date"></label>
      ${pkBox}
      <table class="items">
        <colgroup><col><col style="width:72px"><col style="width:112px"><col style="width:112px"><col style="width:40px"></colgroup>
        <thead><tr><th>Description</th><th class="num">Qty</th><th class="num">Unit price</th><th class="num">Amount</th><th></th></tr></thead>
        <tbody>${rows || '<tr><td colspan="5" style="color:var(--faint);padding:10px 6px">No line items found. Add them below if you need them.</td></tr>'}</tbody>
        <tfoot><tr><td><button class="btn small quiet" type="button" id="addRow">+ Add row</button></td><td></td><td style="text-align:right">Items total</td><td style="text-align:right"><b>${fmt(c.items_total)}</b></td><td></td></tr></tfoot>
      </table>
      <ul class="checks">
        ${check(c.items_match_subtotal, `Line items add up to the subtotal (${money(c.items_total || 0)})`, `Line items add up to ${money(c.items_total || 0)}, but the subtotal is ${r.subtotal != null ? money(r.subtotal) : 'missing'}`)}
        ${check(c.subtotal_plus_tax_matches_total, `Subtotal + tax = total (${r.subtotal != null ? money(r.subtotal) : '?'} + ${money(r.tax || 0)} = ${r.total != null ? money(r.total) : '?'})`, `Subtotal + tax is ${money((r.subtotal || 0) + (r.tax || 0))}, but the total is ${r.total != null ? money(r.total) : 'missing'}`)}
        ${check(c.rows_multiply, 'Every row: qty × unit price = amount', 'At least one row where qty × unit price is not the amount')}
        ${r.tax_rate != null ? check(c.tax_matches_rate, `Tax is ${esc(r.tax_rate)}% of the subtotal`, `Tax ${money(r.tax || 0)} is not ${esc(r.tax_rate)}% of the subtotal (${r.subtotal != null ? money(r.subtotal * r.tax_rate / 100) : '?'})`) : ''}
      </ul>
      ${r.notes && r.notes.length ? `<div class="fixes"><b>Fixed automatically</b><ul>${r.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul></div>` : ''}
      <details class="raw"><summary>Text read from the document (${doc.lines.length} lines)</summary><pre>${esc(doc.lines.map(l => l.text).join('\n'))}</pre></details>
    </div>`;
  el.hidden = false;
  if (active && active.k) {
    const again = el.querySelector(`tr[data-i="${active.i}"] input[data-k="${active.k}"]`);
    if (again) again.focus();
  }
}

// ---------- editing ----------
function afterEdit(doc) {
  doc.result.checks = X.checks(doc.result);
  refreshStatus(doc); renderStats();
  if (selected === doc.id) renderDetail();
}
$('rows').addEventListener('change', e => {
  const inp = e.target.closest('input.cell');
  if (!inp) return;
  const doc = docs.find(d => d.id === +inp.closest('tr').dataset.id);
  if (!doc || !doc.result) return;
  const f = inp.dataset.f, v = inp.value.trim();
  if (['subtotal', 'tax', 'total'].includes(f)) { doc.result[f] = num(v); inp.value = fmt(doc.result[f]); }
  else if (f === 'currency') { doc.result[f] = v ? v.toUpperCase() : null; inp.value = doc.result[f] || ''; }
  else doc.result[f] = v || null;
  inp.classList.toggle('empty', !inp.value && !['due_date', 'tax'].includes(f));
  afterEdit(doc);
});
$('rows').addEventListener('click', e => {
  const tr = e.target.closest('tr.row');
  if (tr && +tr.dataset.id !== selected) select(+tr.dataset.id);
});
$('rows').addEventListener('keydown', e => {
  const tr = e.target.closest('tr.row');
  if (tr && e.target === tr && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); select(+tr.dataset.id); $('detail').scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
});
$('detail').addEventListener('change', e => {
  const doc = docs.find(d => d.id === selected);
  const field = e.target.closest('input[data-dfield]');
  if (field && doc) { doc.result[field.dataset.dfield] = field.value || null; afterEdit(doc); return; }
  const inp = e.target.closest('input[data-k]');
  if (!inp || !doc) return;
  const it = doc.result.items[+inp.closest('tr').dataset.i];
  if (!it) return;
  const k = inp.dataset.k;
  it[k] = k === 'description' ? inp.value.trim() : num(inp.value);
  afterEdit(doc);
});
$('detail').addEventListener('click', e => {
  const doc = docs.find(d => d.id === selected);
  if (!doc) return;
  const del = e.target.closest('[data-del]');
  if (del) { doc.result.items.splice(+del.dataset.del, 1); afterEdit(doc); return; }
  if (e.target.closest('#addRow')) {
    doc.result.items.push({ description: '', qty: null, unit_price: null, amount: null });
    afterEdit(doc);
    const last = $('detail').querySelector('tbody tr:last-child input[data-k="description"]');
    if (last) last.focus();
  }
});

// ---------- export ----------
const doneDocs = () => docs.filter(d => d.status === 'done').map(d => ({ file: d.name, ocr: d.ocr, result: d.result }));
const stamp = () => new Date().toISOString().slice(0, 10);
function download(name, data, type) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
$('xlsx').addEventListener('click', () => {
  const { invoices, items, register } = T.tables(doneDocs());
  const sheets = [{ name: 'Invoices', columns: T.invoiceColumns, rows: invoices }, { name: 'Line items', columns: T.itemColumns, rows: items }];
  if (register.length) sheets.push({ name: 'Sales tax register', columns: T.registerColumns, rows: register });
  download(`invoices-${stamp()}.xlsx`, XL.build(sheets), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
  toast(`Excel file saved: ${invoices.length} documents, ${items.length} line items${register.length ? `, ${register.length} in the sales tax register` : ''}`);
});
$('csv').addEventListener('click', () => { const { invoices } = T.tables(doneDocs()); download(`invoices-${stamp()}.csv`, XL.csv(T.invoiceColumns, invoices), 'text/csv;charset=utf-8'); });
$('csvItems').addEventListener('click', () => { const { items } = T.tables(doneDocs()); download(`line-items-${stamp()}.csv`, XL.csv(T.itemColumns, items), 'text/csv;charset=utf-8'); });
$('json').addEventListener('click', () => {
  const out = doneDocs().map(d => Object.assign({ file: d.file, read_with_ocr: d.ocr }, d.result));
  download(`invoices-${stamp()}.json`, JSON.stringify(out, null, 2), 'application/json');
});
$('copy').addEventListener('click', async () => {
  const { invoices } = T.tables(doneDocs());
  const cols = T.invoiceColumns.filter(c => c.key !== 'notes');
  const clean = v => String(v ?? '').replace(/[\t\r\n]+/g, ' ');
  const tsv = [cols.map(c => c.header).join('\t')].concat(invoices.map(r => cols.map(c => clean(r[c.key])).join('\t'))).join('\n');
  try { await navigator.clipboard.writeText(tsv); toast('Copied. Paste into Excel or Google Sheets.'); }
  catch {
    const ta = Object.assign(document.createElement('textarea'), { value: tsv });
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand('copy'); ta.remove();
    toast(ok ? 'Copied. Paste into Excel or Google Sheets.' : 'Copy is blocked in this browser. Use the Excel or CSV button.');
  }
});
$('clear').addEventListener('click', () => {
  queue.length = 0;
  for (const d of docs) { if (d.url) URL.revokeObjectURL(d.url); if (d.thumb) URL.revokeObjectURL(d.thumb); }
  docs.length = 0; selected = null;
  $('rows').innerHTML = ''; $('detail').hidden = true; $('detail').innerHTML = '';
  $('results').hidden = true; updateButtons();
});

// ---------- input ----------
const drop = $('drop'), picker = $('file');
drop.addEventListener('click', e => { if (!e.target.closest('button')) picker.click(); });
drop.addEventListener('keydown', e => { if (e.target === drop && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); picker.click(); } });
$('choose').addEventListener('click', e => { e.stopPropagation(); picker.click(); });
picker.addEventListener('change', () => { addFiles(picker.files); picker.value = ''; });
['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', e => { e.stopPropagation(); addFiles(e.dataTransfer && e.dataTransfer.files); });
window.addEventListener('dragover', e => e.preventDefault());
window.addEventListener('drop', e => { e.preventDefault(); addFiles(e.dataTransfer && e.dataTransfer.files); });
window.addEventListener('paste', e => { const f = e.clipboardData && e.clipboardData.files; if (f && f.length) addFiles(f); });
$('samples').addEventListener('click', async e => {
  e.stopPropagation();
  const btn = $('samples');
  btn.disabled = true;
  try {
    const files = await Promise.all(SAMPLES.map(async p => {
      const res = await fetch('samples/' + p);
      if (!res.ok) throw new Error('Could not load the sample ' + p);
      const b = await res.blob();
      return new File([b], p.split('/').pop(), { type: p.endsWith('.pdf') ? 'application/pdf' : 'image/jpeg' });
    }));
    addFiles(files, true);
  } catch (err) { toast(err.message); }
  finally { btn.disabled = false; }
});

let toastTimer = null;
function toast(msg) {
  const t = $('toast');
  t.textContent = msg; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 3200);
}

// for automated checks of the live page
window.__invoiceApp = { docs, addFiles };
