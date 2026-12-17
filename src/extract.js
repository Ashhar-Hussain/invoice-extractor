/* Invoice and receipt field extraction from text lines.
   Works in the browser (window.InvoiceExtract) and in Node (require).
   Input lines come from pdf.js text items or from OCR words, each split into
   segments wherever there is a wide gap, so table columns and label/value pairs survive. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.InvoiceExtract = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // ---------- building lines ----------
  // items: [{str, x, y, w, h, page}] with y growing upwards (pdf.js) or downwards (OCR, set yDown)
  function buildLines(items, opts) {
    opts = opts || {};
    const yDown = !!opts.yDown;
    const pages = {};
    for (const it of items) {
      if (!it.str || !it.str.trim()) continue;
      (pages[it.page || 1] = pages[it.page || 1] || []).push(it);
    }
    const lines = [];
    for (const p of Object.keys(pages).map(Number).sort((a, b) => a - b)) {
      const arr = pages[p].slice().sort((a, b) => (yDown ? a.y - b.y : b.y - a.y) || a.x - b.x);
      const groups = [];
      for (const it of arr) {
        const tol = Math.max(2, (it.h || 10) * 0.45);
        const g = groups.find(gr => Math.abs(gr.y - it.y) <= tol);
        if (g) { g.items.push(it); g.y += (it.y - g.y) / g.items.length; } else groups.push({ y: it.y, items: [it] });
      }
      groups.sort((a, b) => (yDown ? a.y - b.y : b.y - a.y));
      const pageTop = yDown ? Math.min(...arr.map(i => i.y)) : Math.max(...arr.map(i => i.y));
      const pageBottom = yDown ? Math.max(...arr.map(i => i.y)) : Math.min(...arr.map(i => i.y));
      for (const g of groups) {
        g.items.sort((a, b) => a.x - b.x);
        const lineH = Math.max(...g.items.map(i => i.h || 10));
        const segs = [];
        let cur = null;
        for (const it of g.items) {
          const h = opts.yDown ? lineH : (it.h || 10);
          const gap = cur ? it.x - (cur.x1) : Infinity;
          if (cur && gap < h * 1.1) {
            cur.text += (gap > h * 0.15 && !cur.text.endsWith(' ') ? ' ' : '') + it.str;
            cur.x1 = it.x + (it.w || it.str.length * h * 0.5);
            cur.h = Math.max(cur.h, h);
          } else {
            if (cur) segs.push(cur);
            cur = { text: it.str, x0: it.x, x1: it.x + (it.w || it.str.length * h * 0.5), h };
          }
        }
        if (cur) segs.push(cur);
        segs.forEach(s => { s.text = s.text.replace(/\s+/g, ' ').trim(); });
        const span = Math.abs(pageTop - pageBottom) || 1;
        lines.push({
          page: p,
          y: g.y,
          rel: Math.abs(g.y - pageTop) / span,        // 0 = top of the text area, 1 = bottom
          segments: segs.filter(s => s.text),
          text: segs.map(s => s.text).join('  '),
          h: Math.max(...segs.map(s => s.h)),
        });
      }
    }
    return lines.filter(l => l.text);
  }

  // ---------- numbers ----------
  const MONEY_RE = /(?:(?:[A-Z]{3}|CA\$|US\$|A\$|Rs\.?|₨)\s?)?[$£€¥₹]?\s?-?\(?\d[\d.,'\u00a0\u202f]*\d\)?(?:\s?(?:€|[A-Z]{3}\b))?|(?:[$£€¥₹]|Rs\.?\s?)\s?\d/g;

  function decimalStyle(text) {
    const eu = (text.match(/\d\.\d{3},\d{2}\b|\b\d{1,3},\d{2}\b(?!\d)/g) || []).length;
    const us = (text.match(/\d,\d{3}\.\d{2}\b|\b\d{1,3}\.\d{2}\b(?!\d)/g) || []).length;
    return eu > us ? 'eu' : 'us';
  }

  function parseNumber(token, style) {
    if (token == null) return null;
    // drop currency words first, so the dot in "Rs. 1,250.00" is not read as a decimal point
    let s = String(token).replace(/[A-Za-z]+\.?/g, ' ').replace(/[^\d.,()\-]/g, '');
    const neg = /^\(.*\)$/.test(s) || s.startsWith('-');
    s = s.replace(/[()\-]/g, '');
    if (!/\d/.test(s)) return null;
    const lastComma = s.lastIndexOf(','), lastDot = s.lastIndexOf('.');
    let dec = null;
    if (lastComma >= 0 && lastDot >= 0) dec = lastComma > lastDot ? ',' : '.';
    else if (lastComma >= 0) dec = /,\d{1,2}$/.test(s) && (style === 'eu' || !/,\d{3}/.test(s)) ? ',' : null;
    else if (lastDot >= 0) dec = /\.\d{3}$/.test(s) && (style === 'eu' || (s.match(/\./g) || []).length > 1) ? null : '.';
    let n;
    if (dec === ',') n = parseFloat(s.replace(/\./g, '').replace(',', '.'));
    else if (dec === '.') n = parseFloat(s.replace(/,/g, ''));
    else n = parseFloat(s.replace(/[.,]/g, ''));
    if (!isFinite(n)) return null;
    return neg ? -n : n;
  }

  // Money-like tokens in a string, skipping percentages, dates and long codes.
  function amounts(text, style) {
    const out = [];
    let m;
    MONEY_RE.lastIndex = 0;
    while ((m = MONEY_RE.exec(text))) {
      const tok = m[0];
      const after = text.slice(m.index + tok.length, m.index + tok.length + 2);
      if (/^\s?%/.test(after)) continue;
      if (/\d{1,4}[\/-]\d{1,2}[\/-]\d{2,4}/.test(tok)) continue;
      const digits = tok.replace(/\D/g, '');
      if (digits.length > 13) continue;
      const v = parseNumber(tok, style);
      if (v == null) continue;
      // "/-" after a number is the Pakistani way of closing an amount ("Rs. 125,000/-")
      out.push({ value: v, token: tok.trim(), index: m.index, hasDecimals: /[.,]\d{2}\)?(\s?(€|[A-Z]{3}))?$/.test(tok.trim()), hasSymbol: /[$£€¥₹]|[A-Z]{3}|Rs/.test(tok) || /^\s?\/-/.test(after) });
    }
    return out;
  }

  // ---------- dates ----------
  const MONTHS = { jan: 1, feb: 2, mar: 3, mär: 3, maerz: 3, apr: 4, may: 5, mai: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, okt: 10, nov: 11, dec: 12, dez: 12 };
  function iso(y, m, d) {
    if (y < 100) y += 2000;
    if (m < 1 || m > 12 || d < 1 || d > 31) return null;
    return `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
  }
  function month(word) {
    const w = word.toLowerCase().replace('.', '');
    return MONTHS[w.slice(0, 4)] || MONTHS[w.slice(0, 3)] || null;
  }
  function findDate(text, prefer) {
    let m;
    if ((m = text.match(/\b(20\d{2})[-\/.](\d{1,2})[-\/.](\d{1,2})\b/))) return iso(+m[1], +m[2], +m[3]);
    if ((m = text.match(/\b(\d{1,2})[\s.\-]+([A-Za-zäÄ]{3,9})\.?[\s.\-,]+(20\d{2}|\d{2})\b/)) && month(m[2])) return iso(+m[3], month(m[2]), +m[1]);
    if ((m = text.match(/\b([A-Za-zäÄ]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b/)) && month(m[1])) return iso(+m[3], month(m[1]), +m[2]);
    if ((m = text.match(/\b(\d{1,2})[\/.\-](\d{1,2})[\/.\-](20\d{2}|\d{2})\b/))) {
      let a = +m[1], b = +m[2];
      if (a > 12) return iso(+m[3], b, a);
      if (b > 12) return iso(+m[3], a, b);
      return prefer === 'mdy' ? iso(+m[3], a, b) : iso(+m[3], b, a);
    }
    return null;
  }

  // ---------- labels ----------
  const L = {
    number: /\b(?:tax\s+)?(?:invoice|inv|bill|receipt|rechnung|order)\s*(?:no|nr|number|num|#|id)\b\.?|\binvoice\s*#|\brechnungs?nummer\b/i,
    due: /\b(?:due\s*date|payment\s*due|due\s*by|due|f[äa]llig(?:keit)?)\b/i,
    date: /\b(?:invoice\s*date|date\s*of\s*issue|issue\s*date|issued(?:\s*on)?|datum|date)\b/i,
    subtotal: /\b(?:sub[\s-]?total|net\s*(?:amount|total)|zwischensumme|nettobetrag|summe\s*netto|(?:value|amount)\s*(?:excl(?:uding|usive\s*of)?|before|without)\b\.?\s*(?:of\s*)?(?:sales\s*tax|s\.?\s?t\b\.?|gst|tax)|taxable\s*(?:value|amount))/i,
    total: /\b(?:grand\s*total|total\s*due|amount\s*due|balance\s*due|total\s*amount|amount\s*payable|net\s*payable|(?:value|amount)\s*incl(?:uding|usive\s*of)?\b\.?\s*(?:of\s*)?(?:sales\s*tax|s\.?\s?t\b\.?|gst|tax)|total(?:\s+[A-Z]{3})?|gesamt(?:betrag)?|endbetrag)\b/i,
    tax: /\b(?:vat|gst|hst|pst|qst|sales\s*tax|mwst|ust|tax)\b/i,
    title: /^(?:(?:sales\s+)?tax\s+|commercial\s+|sales\s+)?(?:invoice|receipt|rechnung|bill|quote|estimate)(?:\s*\/\s*\w+)?$/i,
    header: { desc: /\b(description|item|service|product|details|particulars)\b/i, qty: /\b(qty|quantity|hrs|hours|units?|menge)\b/i, price: /\b(price|rate|unit|cost|preis)\b/i, amount: /\b(amount|total|line\s*total|betrag)\b/i },
  };
  const COMPANY = /\b(llc|l\.l\.c|ltd|limited|inc|corp|corporation|gmbh|ag|co\.|company|plc|pvt|studio|services|trading|house|group|solutions|store|shop|bv|sarl|srl)\b/i;

  function valueAfterLabel(line, re) {
    // same segment: text after the label; else the next segment
    for (let i = 0; i < line.segments.length; i++) {
      const s = line.segments[i].text;
      const m = s.match(re);
      if (!m) continue;
      const rest = s.slice(m.index + m[0].length).replace(/^[\s:#.\-–]+/, '').trim();
      if (rest) return rest;
      if (line.segments[i + 1]) return line.segments[i + 1].text;
      return '';
    }
    // the label may be split over two segments (common with OCR): try the whole line
    const m = (line.text || '').match(re);
    if (m) return line.text.slice(m.index + m[0].length).replace(/^[\s:#.\-–]+/, '').trim();
    return null;
  }

  function detectCurrency(text) {
    const score = { EUR: 0, GBP: 0, USD: 0, CAD: 0, AED: 0, PKR: 0, INR: 0, AUD: 0 };
    score.EUR += (text.match(/€|\bEUR\b/g) || []).length * 2;
    score.GBP += (text.match(/£|\bGBP\b/g) || []).length * 2;
    score.CAD += (text.match(/CA\$|\bCAD\b|C\$/g) || []).length * 3;
    score.AUD += (text.match(/A\$|\bAUD\b/g) || []).length * 3;
    score.AED += (text.match(/\bAED\b|dirham/gi) || []).length * 2;
    score.PKR += (text.match(/\bPKR\b|\bRs\.?(?=\s?\d)|₨/g) || []).length * 2;
    score.INR += (text.match(/₹|\bINR\b/g) || []).length * 2;
    score.USD += (text.match(/(?<![A-Z])\$|\bUSD\b/g) || []).length;
    const best = Object.entries(score).sort((a, b) => b[1] - a[1])[0];
    return best[1] > 0 ? best[0] : null;
  }

  // ---------- Pakistan sales tax: NTN, STRN and the FBR invoice number ----------
  const PK = {
    ntn: /\b(?:NTN|N\.T\.N\.?|national\s+tax\s+(?:no|number))(?:\s*(?:no|number|#)\b\.?)?/gi,
    strn: /\b(?:STRN|S\.T\.R\.N\.?|GST\s*(?:reg(?:istration)?\.?\s*)?(?:no|number|#)|sales\s*tax\s*reg(?:istration|n)?\.?(?:\s*(?:no|number|#)\b\.?)?)/gi,
    fbr: /\bFBR\s*(?:digital\s*)?(?:invoice|inv)\.?\s*(?:no|number|#|id)\b\.?|\bFBR\s*(?:invoice\s*)?#/i,
    buyerHead: /^(?:buyer|customer|bill(?:ed)?\s*to|sold\s*to|purchaser|recipient)(?:'s)?\b/i,
    sellerHead: /^(?:supplier|seller|vendor|from)(?:'s)?\b/i,
    buyerWord: /\b(?:buyer|customer|purchaser|recipient)(?:'s)?\s*$/i,
    sellerWord: /\b(?:supplier|seller|vendor)(?:'s)?\s*$/i,
  };
  // NTN: 7 digits and a check digit (1234567-8), or a 13-digit CNIC-style number for individuals
  function ntnValue(s) {
    let m = String(s || '').match(/(?:^|[^\d])(\d{5})\s?-\s?(\d{7})\s?-\s?(\d)(?!\d)/);
    if (m) return `${m[1]}-${m[2]}-${m[3]}`;
    m = String(s || '').match(/(?:^|[^\d])(\d{7})\s?-?\s?(\d)(?!\d)/);
    return m ? `${m[1]}-${m[2]}` : null;
  }
  // STRN: 13 digits, often printed as 32-77-8761-263-45
  function strnValue(s) {
    const m = String(s || '').match(/(?:^|[^\d])(\d{2})[\s-]?(\d{2})[\s-]?(\d{4})[\s-]?(\d{3})[\s-]?(\d{2})(?!\d)/);
    return m ? m.slice(1).join('') : null;
  }
  // Every NTN/STRN label in a line, with the text that follows it (up to the next label).
  function taxIdsIn(line) {
    const out = [];
    line.segments.forEach((seg, j) => {
      const marks = [];
      for (const kind of ['ntn', 'strn']) {
        PK[kind].lastIndex = 0;
        let m;
        while ((m = PK[kind].exec(seg.text))) marks.push({ kind, start: m.index, end: m.index + m[0].length });
      }
      marks.sort((a, b) => a.start - b.start);
      marks.forEach((mk, k) => {
        if (marks.some(o => o !== mk && o.start <= mk.start && o.end >= mk.end && (o.end - o.start) > (mk.end - mk.start))) return;   // "STRN" inside a longer label
        const stop = marks.slice(k + 1).find(o => o.start >= mk.end);
        let val = seg.text.slice(mk.end, stop ? stop.start : undefined).replace(/^[\s:#.\-–|]+/, '');
        if (!/\d/.test(val) && line.segments[j + 1]) val = line.segments[j + 1].text;
        const v = mk.kind === 'ntn' ? ntnValue(val) : strnValue(val);
        if (v) out.push({ kind: mk.kind, value: v, x: seg.x0, prefix: seg.text.slice(0, mk.start) });
      });
    });
    return out;
  }
  // Where the buyer block starts ("Buyer", "Bill To", "Customer") and where a "Supplier" heading sits.
  function partyHeadings(lines) {
    let hb = -1, hx = null, sx = null;
    lines.forEach((l, i) => l.segments.forEach(s => {
      if (hb < 0 && PK.buyerHead.test(s.text.trim())) { hb = i; hx = s.x0; }
      if (sx == null && PK.sellerHead.test(s.text.trim())) sx = s.x0;
    }));
    return { hb, hx, sx };
  }
  function inBuyerBlock(heads, li, x, h) {
    if (heads.hb < 0 || li <= heads.hb) return false;
    return heads.sx != null ? Math.abs(x - heads.hx) < Math.abs(x - heads.sx) : Math.abs(x - heads.hx) <= Math.max(4, h * 3);
  }
  function pakistanFields(lines, res, vendorX) {
    const { hb, hx, sx } = partyHeadings(lines);
    const anchor = sx != null ? sx : vendorX;
    lines.forEach((l, i) => {
      for (const id of taxIdsIn(l)) {
        let role;
        if (PK.buyerWord.test(id.prefix)) role = 'buyer';
        else if (PK.sellerWord.test(id.prefix)) role = 'seller';
        else if (hb >= 0 && i >= hb) {
          const tol = Math.max(2, (l.h || 10) * 0.5);
          role = anchor == null || Math.abs(id.x - hx) <= Math.abs(id.x - anchor) + tol ? 'buyer' : 'seller';
        } else role = 'seller';
        const key = `${role}_${id.kind}`;
        if (res[key] == null) res[key] = id.value;
      }
      if (res.fbr_invoice_number == null) {
        const v = valueAfterLabel(l, PK.fbr);
        const m = v && v.match(/[A-Za-z0-9][A-Za-z0-9\-]{9,40}/);
        if (m && (m[0].match(/\d/g) || []).length >= 6) res.fbr_invoice_number = m[0].replace(/^(\d{7})D[1Il|]/, '$1DI');
      }
    });
  }

  // ---------- main ----------
  function extract(lines) {
    const all = lines.map(l => l.text).join('\n');
    const style = decimalStyle(all);
    const currency = detectCurrency(all);
    const prefer = currency === 'USD' ? 'mdy' : 'dmy';
    const res = { vendor: null, invoice_number: null, invoice_date: null, due_date: null, currency, subtotal: null, tax: null, total: null, tax_rate: null,
      seller_ntn: null, seller_strn: null, buyer_ntn: null, buyer_strn: null, fbr_invoice_number: null, items: [], notes: [] };

    // invoice number (the FBR number printed on Pakistani digital invoices is read separately)
    for (const line0 of lines) {
      const segs = line0.segments.filter(s => !PK.fbr.test(s.text));
      const line = { segments: segs, text: segs.map(s => s.text).join('  ') };
      const v = valueAfterLabel(line, L.number);
      if (v) {
        const m = v.match(/[A-Za-z]{0,6}[-\/]?[A-Za-z0-9]*\d[A-Za-z0-9\-\/]*/);
        if (m) { res.invoice_number = m[0].replace(/[.,;:]$/, ''); break; }
      }
    }
    // dates: due first, then issue date on lines that are not due lines
    for (const line of lines) {
      if (!res.due_date && L.due.test(line.text)) {
        const v = valueAfterLabel(line, L.due);
        const d = v && findDate(v, prefer);
        if (d) res.due_date = d;
      }
    }
    for (const line of lines) {
      if (res.invoice_date) break;
      const segs = line.segments.filter(s => !L.due.test(s.text));
      const tmp = { segments: segs, text: segs.map(s => s.text).join('  ') };
      if (L.date.test(tmp.text)) {
        const v = valueAfterLabel(tmp, L.date);
        const d = v && findDate(v, prefer);
        if (d) res.invoice_date = d;
      }
    }
    if (!res.invoice_date) {
      for (const line of lines) { const d = findDate(line.text, prefer); if (d && d !== res.due_date) { res.invoice_date = d; break; } }
    }

    const close = (a, b) => a != null && b != null && isFinite(a) && Math.abs(a - b) <= Math.max(0.02, Math.abs(b) * 0.0005);
    const r2 = v => Math.round(v * 100) / 100;
    // totals: scan from the bottom; take the last amount on the label's line
    const lastAmount = line => { const a = amounts(line.text, style).filter(x => x.hasDecimals || x.hasSymbol); return a.length ? a[a.length - 1].value : null; };
    let taxLineSeen = false, taxRate = null;
    for (let i = lines.length - 1; i >= 0; i--) {
      const line = lines[i], t = line.text;
      if (res.subtotal == null && L.subtotal.test(t)) { const v = lastAmount(line); if (v != null) res.subtotal = v; continue; }
      if (res.total == null && L.total.test(t) && !L.subtotal.test(t)) { const v = lastAmount(line); if (v != null) res.total = v; continue; }
      if (res.tax == null && !taxLineSeen && L.tax.test(t) && !L.total.test(t.replace(L.tax, '')) && !/\b(?:no|number|id|reg)\b/i.test(t)) {
        taxLineSeen = true;
        const r = t.match(/(\d{1,2}(?:[.,]\d{1,3})?)\s?%/); if (r) taxRate = parseNumber(r[1], style);
        const v = lastAmount(line); if (v != null) res.tax = v;
      }
    }

    // items table
    let hdr = -1;
    for (let i = 0; i < lines.length; i++) {
      const t = lines[i].text;
      const hits = Object.values(L.header).filter(re => re.test(t)).length;
      if (hits >= 3 && amounts(t, style).length === 0) { hdr = i; break; }
    }
    const isStop = t => L.subtotal.test(t) || (L.total.test(t) && !/\bline\s*total\b/i.test(t)) || /^\s*(vat|gst|hst|tax|mwst)\b/i.test(t);
    const pushRow = (desc, nums) => {
      const vals = nums.map(n => n.value);
      let qty = null, unit = null, amount = vals[vals.length - 1];
      if (vals.length >= 3) { unit = vals[vals.length - 2]; qty = vals[vals.length - 3]; }
      else if (vals.length === 2) { unit = vals[0]; qty = amount && unit ? Math.round((amount / unit) * 100) / 100 : null; }
      res.items.push({ description: desc.replace(/\s+/g, ' ').trim(), qty, unit_price: unit, amount });
    };
    const startAt = hdr >= 0 ? hdr + 1 : 0;
    let pendingDesc = null;
    for (let i = startAt; i < lines.length; i++) {
      const line = lines[i], t = line.text;
      if (isStop(t)) { if (hdr >= 0 || res.items.length) break; else continue; }
      if (hdr < 0 && (L.number.test(t) || L.date.test(t) || L.title.test(t.trim()))) continue;
      const m = t.match(/^\s*(\d+(?:[.,]\d+)?)\s*[x×@*]\s*([\d.,]+)/i);
      const nums = amounts(t, style);
      const tail = nums.length ? nums[nums.length - 1] : null;
      if (pendingDesc && hdr < 0 && tail && (tail.hasDecimals || tail.hasSymbol) && (m || line.segments.length >= 2 || nums.length >= 2)) {
        // receipt style: "2 x 9.99      19.98" under the description line
        let q = m ? parseNumber(m[1], style) : null, p = m ? parseNumber(m[2], style) : null;
        const a = tail.value;
        if (!m || !close(q * p, a)) {        // noisy scan: find a unit price that divides the amount into a whole quantity
          const left = t.slice(0, tail.index);
          const cands = amounts(left, style).map(c => Object.assign(c, { value: Math.abs(c.value) })).sort((x, y) => (y.hasDecimals - x.hasDecimals) || (y.value - x.value));
          const hit = cands.find(c => c.value > 0 && Math.abs(a / c.value - Math.round(a / c.value)) < 0.005 && a / c.value >= 0.999 && a / c.value <= 1000);
          if (hit) { p = hit.value; q = Math.round(a / hit.value); } else { q = 1; p = a; }
          res.notes.push(`Quantity and price for "${pendingDesc}" were hard to read; worked out from the amount.`);
        }
        res.items.push({ description: pendingDesc, qty: q, unit_price: p, amount: a });
        pendingDesc = null;
        continue;
      }
      if (hdr >= 0 && line.segments.length >= 3 && nums.length >= 2) {
        const segs = line.segments;
        const NUMERIC = /^\(?-?(?:[A-Z]{3}\s?|CA\$|Rs\.?\s?)?[$£€¥₹]?\s?\d[\d.,'\u00a0]*\)?\s?(?:€|[A-Z]{3}|\/-)?$/;
        const numSegs = segs.filter(s => NUMERIC.test(s.text.trim()));
        const descSegs = segs.filter(s => !numSegs.includes(s));
        const vals = numSegs.map(s => ({ value: parseNumber(s.text, style) }));
        if (descSegs.length && vals.length >= 2) { pushRow(descSegs.map(s => s.text).join(' '), vals); continue; }
      }
      const moneyLike = nums.filter(n => n.hasDecimals || n.hasSymbol).length;
      if (hdr < 0 && moneyLike === 0 && /[A-Za-z]{3,}/.test(t) && !COMPANY.test(t) && line.rel > 0.15) { pendingDesc = t.trim(); continue; }
      if (hdr >= 0 && moneyLike === 0 && /[A-Za-z]{3,}/.test(t)) { pendingDesc = t.trim(); continue; }
    }

    // vendor: largest text near the top that is not a title, label, date or amount
    const heads = partyHeadings(lines);
    const cand = [];
    for (const [li, l] of lines.entries()) {
      if (l.page !== lines[0].page || l.rel > 0.3) continue;
      for (const s of l.segments) {
        const t = s.text.trim();
        if (t.length < 3 || L.title.test(t) || L.number.test(t) || L.date.test(t) || /^bill\s*to|^ship\s*to|^sold\s*to/i.test(t)) continue;
        if (findDate(t, prefer) || amounts(t, style).length && !/[A-Za-z]{3,}/.test(t)) continue;
        if (/^(tel|phone|email|e-mail|www\.|http|vat\s*no|tax\s*id|ntn|n\.t\.n|strn|s\.t\.r\.n|gst\s*reg|sales\s*tax\s*reg|fbr|pos\s*id|cnic)/i.test(t)) continue;
        if (/^(supplier|seller|vendor|buyer|customer|purchaser|recipient)(?:'s)?(?:\s*(?:name|details|information))?\s*:?$/i.test(t)) continue;
        cand.push({ t, h: s.h || l.h || 10, company: COMPANY.test(t), rel: l.rel, x: s.x0, buyerSide: inBuyerBlock(heads, li, s.x0, s.h || l.h || 10) });
      }
    }
    let vendorX = null;
    if (cand.some(c => c.buyerSide) && cand.some(c => !c.buyerSide)) cand.splice(0, cand.length, ...cand.filter(c => !c.buyerSide));
    if (cand.length) {
      cand.sort((a, b) => (b.h - a.h) || (b.company - a.company) || (a.rel - b.rel));
      const withCo = cand.filter(c => c.company && c.h >= cand[0].h * 0.8);
      const best = withCo[0] || cand[0];
      res.vendor = best.t.replace(/^(from|vendor|seller|supplier)\s*:\s*/i, '');
      vendorX = best.x;
    }

    // Pakistan sales tax fields
    res.tax_rate = taxRate;
    pakistanFields(lines, res, vendorX);

    // fill gaps and check the arithmetic
    if (res.subtotal != null && res.items.length) {
      const sum0 = res.items.reduce((s, it) => s + (it.amount || 0), 0);
      const bad = res.items.filter(it => it.qty != null && it.unit_price != null && it.amount != null && !close(it.qty * it.unit_price, it.amount));
      if (!close(sum0, res.subtotal) && bad.length === 1) {
        const it = bad[0], fixed = r2(it.qty * it.unit_price);
        if (close(sum0 - it.amount + fixed, res.subtotal)) {
          res.notes.push(`Amount for "${it.description}" read as ${it.amount} did not equal quantity × price; corrected to ${fixed}, which also makes the items add up to the subtotal.`);
          it.amount = fixed;
        }
      }
    }
    const sumItems = res.items.reduce((s, it) => s + (it.amount || 0), 0);
    if (res.subtotal == null && res.items.length) { res.subtotal = Math.round(sumItems * 100) / 100; res.notes.push('Subtotal computed from the line items.'); }
    if (res.subtotal != null && res.total != null && !close(res.subtotal + (res.tax || 0), res.total)) {
      const gap = r2(res.total - res.subtotal), fromRate = taxRate != null ? r2(res.subtotal * taxRate / 100) : null;
      if (taxLineSeen && gap >= 0 && (fromRate != null ? Math.abs(fromRate - gap) <= 0.05 : gap <= res.subtotal * 0.3)) {
        res.notes.push(res.tax == null ? `Tax was hard to read; worked out as total minus subtotal (${gap}).` : `Tax read as ${res.tax} did not add up; corrected to ${gap} (total minus subtotal${fromRate != null ? ', matches the ' + taxRate + '% rate' : ''}).`);
        res.tax = gap;
      } else if (res.items.length && close(sumItems + (res.tax || 0), res.total) && !close(sumItems, res.subtotal)) {
        res.notes.push(`Subtotal read as ${res.subtotal} did not add up; corrected to the sum of the line items.`);
        res.subtotal = r2(sumItems);
      }
    }
    if (res.total == null && res.subtotal != null) { res.total = r2(res.subtotal + (res.tax || 0)); res.notes.push('Total computed from subtotal and tax.'); }
    res.checks = checks(res);
    return res;
  }

  // The three math checks; call again after a person edits the fields.
  function checks(res) {
    const close = (a, b) => a != null && b != null && isFinite(a) && isFinite(b) && Math.abs(a - b) <= Math.max(0.02, Math.abs(b) * 0.0005);
    const sumItems = res.items.reduce((s, it) => s + (+it.amount || 0), 0);
    return {
      items_match_subtotal: res.items.length && res.subtotal != null ? close(sumItems, res.subtotal) : null,
      subtotal_plus_tax_matches_total: res.subtotal != null && res.total != null ? close(res.subtotal + (res.tax || 0), res.total) : null,
      rows_multiply: res.items.length ? res.items.every(it => it.qty == null || it.unit_price == null || it.amount == null || close(it.qty * it.unit_price, it.amount)) : null,
      // tax is the printed rate of the subtotal (to the nearest whole unit, as rupee invoices round)
      tax_matches_rate: res.tax_rate != null && res.subtotal != null && res.tax != null && isFinite(res.tax_rate) ? Math.abs(res.subtotal * res.tax_rate / 100 - res.tax) <= Math.max(1, Math.abs(res.tax) * 0.001) : null,
      items_total: Math.round(sumItems * 100) / 100,
    };
  }

  // Words from a Tesseract.js result (recognize(..., {}, {blocks: true})) as items for buildLines(items, {yDown: true}).
  function fromTesseract(data, page) {
    const items = [];
    for (const b of (data && data.blocks) || []) for (const p of b.paragraphs || []) for (const l of p.lines || []) for (const w of l.words || []) {
      if (!w.text || !w.text.trim()) continue;
      const rowH = (l.rowAttributes && l.rowAttributes.row_height) || (l.bbox.y1 - l.bbox.y0) || (w.bbox.y1 - w.bbox.y0);
      const bl = w.baseline && w.baseline.has_baseline !== false && isFinite(w.baseline.y0) ? w.baseline : (l.baseline && l.baseline.has_baseline !== false ? l.baseline : null);
      const cx = (w.bbox.x0 + w.bbox.x1) / 2;
      const y = bl ? bl.y0 + (bl.x1 !== bl.x0 ? (bl.y1 - bl.y0) * (cx - bl.x0) / (bl.x1 - bl.x0) : 0) - rowH * 0.35 : (w.bbox.y0 + w.bbox.y1) / 2;
      const str = w.text.replace(/(\d)[:;](\d)/g, '$1.$2').replace(/(\d)[Oo](?=\d)/g, '$10').replace(/(\d)[lI|](?=\d)/g, '$11');
      items.push({ str, x: w.bbox.x0, y, w: w.bbox.x1 - w.bbox.x0, h: rowH, page: page || 1, conf: w.confidence });
    }
    return items;
  }

  return { buildLines, extract, checks, fromTesseract, parseNumber, findDate, amounts, detectCurrency, decimalStyle, ntnValue, strnValue };
});
