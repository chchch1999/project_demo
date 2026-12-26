#!/usr/bin/env node
// Build APA-style regression tables (.docx) from raw R console output.
// Usage: node scripts/build_tables.js config.json out.docx
// Reads glmmTMB summary() and fixest summary() printouts. Developed with the help of Claude.
const fs = require('fs'), path = require('path');
const { Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, BorderStyle,
  AlignmentType, ShadingType, PageOrientation, VerticalAlign, HeadingLevel, TableOfContents } = require('docx');

const cfgPath = path.resolve(process.argv[2]);
const outPath = process.argv[3] || 'tables.docx';
const cfg = JSON.parse(fs.readFileSync(cfgPath, 'utf8'));
const read = f => fs.readFileSync(path.resolve(path.dirname(cfgPath), f), 'utf8')
  .replace(/\x1b\[[0-9;]*m/g, '').replace(/\[\d{1,2}m/g, '');

// ---------- parsing ----------
const NUM = String.raw`-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?`;
const pval = s => parseFloat(String(s).replace(/[<\s]/g, ''));
const aliases = Object.entries(cfg.keyAliases || {}).map(([re, k]) => [new RegExp(re), k]);
const normKey = k => { k = k.trim(); for (const [re, a] of aliases) if (re.test(k)) return a; return k; };

function parseGlmmTMB(text) {
  return text.split(/(?=^\s*Family: )/m).filter(c => /Family: /.test(c)).map(ch => {
    const m = { coef: {}, vif: {}, fit: {}, coefOrder: [], naTerms: [] };
    m.fit.family = (ch.match(/Family: (\S+)/) || [])[1];
    const lines = ch.split('\n');
    const ai = lines.findIndex(l => /^\s*AIC\s+BIC\s+logLik/.test(l));
    if (ai >= 0) { const v = lines.slice(ai + 1).find(l => l.trim()).trim().split(/\s+/).map(Number);
      Object.assign(m.fit, { AIC: v[0], BIC: v[1], logLik: v[2], dfResid: v[4] }); }
    const d = ch.match(/Dispersion (?:parameter|estimate) for \S+ family \([^)]*\):\s*(\S+)/);
    if (d) m.fit.dispersion = d[1];
    const ci = lines.findIndex(l => /^Conditional model:/.test(l));
    if (ci >= 0) for (const l of lines.slice(ci + 1)) {
      if (/^---/.test(l)) break;
      const r = l.match(new RegExp(String.raw`^(.+?)\s+(${NUM})\s+(${NUM})\s+(${NUM})\s+(<?\s*${NUM})`));
      if (r) { const k = normKey(r[1]); m.coef[k] = { b: +r[2], se: +r[3], z: +r[2] / +r[3], p: pval(r[5]) }; m.coefOrder.push(k); continue; }
      const na = l.match(/^(\S+)\s+NA\s+NA\s+NA\s+NA/);
      if (na) m.naTerms.push(normKey(na[1]));
    }
    const vi = lines.findIndex(l => /Check for Multicollinearity/.test(l));
    if (vi >= 0) for (const l of lines.slice(vi)) {
      const r = l.match(new RegExp(String.raw`^\s*(\S+)\s+(${NUM})\s+\[\s*${NUM},\s*${NUM}\]\s+(${NUM})`));
      if (r) m.vif[normKey(r[1])] = { vif: +r[2], adj: +r[3] };
    }
    return m;
  });
}
// fixest summary() printouts (fepois): coefficient table + fit lines
function parseFixest(text) {
  return text.split(/(?=^\S+ estimation, Dep\. Var\.)/m).filter(c => /^\S+ estimation, Dep\. Var\./.test(c)).map(ch => {
    ch = ch.split(/^\s*Family: /m)[0];
    const m = { coef: {}, fit: {}, coefOrder: [], naTerms: [], vif: {} };
    const ob = ch.match(/^Observations:\s*(\S+)/m); if (ob) m.fit['fixest.obs'] = ob[1];
    const fe = ch.match(/^Fixed-effects:\s*\S+:\s*(\d+)/m); if (fe) m.fit['fixest.fe'] = fe[1];
    const lines = ch.split('\n'), hi = lines.findIndex(l => /Estimate\s+Std\. Error/.test(l));
    for (const l of lines.slice(hi + 1)) {
      if (/^---/.test(l)) break;
      const r = l.match(new RegExp(String.raw`^(.+?)\s+(${NUM})\s+(${NUM})\s+(${NUM})\s+(<?\s*${NUM})`));
      if (r) { const k = normKey(r[1]); m.coef[k] = { b: +r[2], se: +r[3], z: +r[2] / +r[3], p: pval(r[5]) }; m.coefOrder.push(k); }
    }
    const rm = ch.match(/removed because of collinearity \(([^)]+)\)/); if (rm) m.naTerms.push(...rm[1].split(/,\s*/).map(normKey));
    const ll = ch.match(/Log-Likelihood:\s*(\S+)\s+Adj\. Pseudo R2:\s*(\S+)/), bic = ch.match(/BIC:\s*(\S+)\s+Squared Cor\.:\s*(\S+)/);
    if (ll) { m.fit['fixest.logLik'] = ll[1]; m.fit['fixest.r2'] = ll[2]; }
    if (bic) { m.fit['fixest.bic'] = bic[1]; m.fit['fixest.sqcor'] = bic[2]; }
    return m;
  });
}
const cache = {};
function load(src) {
  const key = src.file + '|' + (src.parser || 'glmmtmb');
  if (!cache[key]) { const t = read(src.file), p = src.parser || 'glmmtmb';
    cache[key] = p === 'fixest' ? parseFixest(t) : parseGlmmTMB(t); }
  return cache[key];
}
function getModel(src) {
  const m = load(src)[src.index || 0];
  if (!m) throw new Error(`No model #${src.index || 0} in ${src.file}`);
  return m;
}

// ---------- formatting ----------
const rnd = (x, d) => (Math.round(Math.abs(x) * 10 ** d * (1 + 1e-12) + 1e-9) / 10 ** d).toFixed(d);
const fmt = (x, d = 2) => { const s = rnd(x, d); return (x < 0 && +s !== 0 ? '-' : '') + s; };
// p to 3 decimals; a p that would print as ".050" gets more decimals (4, or more if it still rounds to .05)
// so that the bold/grey marking (exact p < .05) never sits on a printed ".050"
const fmtP = p => {
  if (p < .001) return '< .001';
  if (rnd(p, 3) !== '0.050') return rnd(p, 3).replace(/^0/, '');
  let d = 4; while (d < 8 && Number(rnd(p, d)) === .05) d++;
  return rnd(p, d).replace(/^0/, '');
};
const FONT = cfg.font || 'Times New Roman', SZ = Math.round((cfg.fontSize || 10) * 2), ALPHA = cfg.alpha ?? .05;
// significant = exact (unrounded) p below alpha, as is conventional (APA)
const isSig = p => p < ALPHA;
const PAGE_W = 14160;
const b1 = { style: BorderStyle.SINGLE, size: 8, color: '000000' }, b0 = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
const run = (t, o = {}) => new TextRun({ text: t, font: FONT, size: o.size || SZ, bold: o.bold, italics: o.it, color: '000000' });
function cell(t, w, o = {}) {
  return new TableCell({ width: { size: Math.round(w), type: WidthType.DXA }, verticalAlign: VerticalAlign.CENTER, columnSpan: o.span,
    shading: o.shade ? { type: ShadingType.CLEAR, fill: 'D9D9D9', color: 'auto' } : undefined,
    margins: { top: 0, bottom: 0, left: 40, right: 40 },
    borders: { top: o.top ? b1 : b0, bottom: o.bot ? b1 : b0, left: b0, right: b0 },
    children: [new Paragraph({ spacing: { before: 0, after: 0, line: 240 }, alignment: o.left ? AlignmentType.LEFT : AlignmentType.CENTER,
      indent: o.ind ? { left: 240 * (+o.ind || 1) } : undefined, children: Array.isArray(t) ? t : [run(String(t), o)] })] });
}
const italicStat = s => ['SE', 'z', 'p'].includes(s);

function expandRows(spec) {
  const rows = typeof spec === 'string' ? cfg.rowsets[spec] : spec; const out = [];
  for (const r of rows) {
    if (typeof r === 'string') out.push(...expandRows(r));
    else if (r.expand === 'interactions') for (const [vk, vl] of r.vars) for (const [lk, ll] of r.levels)
      out.push({ label: `${vl} × ${ll}`, key: `${vk}:${r.prefix}${lk}`, indent: true });
    else out.push(r);
  }
  return out;
}

// ---------- table builders ----------
function regressionTable(t) {
  const ms = t.sources.map(getModel), n = ms.length, W0 = t.firstColWidth || 3360, WC = (PAGE_W - W0) / (4 * n);
  const rows = expandRows(t.rows), shown = new Set(rows.map(r => r.key).filter(Boolean));
  const hdr1 = new TableRow({ tableHeader: true, children: [cell('', W0, { top: true }), ...t.columns.map(c => cell(c, WC * 4, { span: 4, top: true }))] });
  const sub = ['Estimate', 'SE', 'z', 'p'];
  const hdr2 = new TableRow({ tableHeader: true, children: [cell('Predictor', W0, { left: true, bold: true, bot: true }),
    ...ms.flatMap(() => sub.map(s => cell([run(s, { it: italicStat(s) })], WC, { bot: true })))] });
  const fit = t.fit || [], body = [];
  rows.forEach((r, i) => {
    const last = i === rows.length - 1 && !fit.length, top = !!r.rule || (!!r.group && i > 0);
    // subgroup: indented label row inside a group, no rule above (its rows use indent: 2)
    if (r.subgroup) { body.push(new TableRow({ cantSplit: true, children: [cell(r.subgroup, W0, { left: true, ind: 1 }), ...ms.map(() => cell('', WC * 4, { span: 4 }))] })); return; }
    if (r.group) { body.push(new TableRow({ cantSplit: true, children: [cell(r.group, W0, { left: true, top }), ...ms.map(() => cell('', WC * 4, { span: 4, top }))] })); return; }
    const cs = [cell(r.label, W0, { left: true, ind: r.indent, top, bot: last })];
    ms.forEach((m, mi) => { const c = m.coef[r.key];
      if (!c) { if (!m.naTerms.includes(r.key)) console.error(`WARNING: "${r.key}" not found in model ${mi + 1} of table "${t.title}"`);
        else console.error(`INFO: "${r.key}" is NA (rank-deficient) in model ${mi + 1} of "${t.title}"`);
        sub.forEach(() => cs.push(cell('—', WC, { top, bot: last }))); return; }
      const sig = !r.noShade && r.key !== '(Intercept)' && isSig(c.p), d = r.digits || 2;
      [fmt(c.b, d), fmt(c.se, d), fmt(c.z), fmtP(c.p)].forEach(v => cs.push(cell(v, WC, { bold: sig, shade: sig, top, bot: last })));
    });
    body.push(new TableRow({ cantSplit: true, children: cs }));
  });
  fit.forEach((f, i) => {
    const vals = ms.map(m => f.text !== undefined ? f.text : m.fit[f.stat]);
    const show = v => v === undefined ? '—' : typeof v === 'number' ? (['AIC', 'BIC', 'logLik'].includes(f.stat) ? v.toFixed(1) : String(v))
      : (f.apaNoLeadingZero ? rnd(+v, 3).replace(/^0/, '') : v);
    body.push(new TableRow({ cantSplit: true, children: [cell(f.label, W0, { left: true, top: i === 0, bot: i === fit.length - 1 }),
      ...vals.map(v => cell(show(v), WC * 4, { span: 4, top: i === 0, bot: i === fit.length - 1 }))] }));
  });
  ms.forEach((m, mi) => { const hide = (t.hideTerms || cfg.hideTerms || []).map(s => new RegExp(s));
    const miss = m.coefOrder.filter(k => !shown.has(k) && !hide.some(re => re.test(k)));
    if (miss.length) console.error(`NOTE: table "${t.title}", model ${mi + 1}: terms not shown: ${miss.join(', ')}`); });
  return new Table({ width: { size: PAGE_W, type: WidthType.DXA }, columnWidths: [W0, ...Array(4 * n).fill(WC)].map(Math.round), rows: [hdr1, hdr2, ...body] });
}

// VIF table: rows grouped by model (each group reads its own source file; column i = model index i)
function vifTable(t) {
  const n = t.columns.length, W0 = 4560, WC = (PAGE_W - W0) / (2 * n), thr = t.boldAbove ?? 10;
  const rows = [new TableRow({ tableHeader: true, children: [cell('', W0, { top: true }), ...t.columns.map(c => cell(c, WC * 2, { span: 2, top: true }))] }),
    new TableRow({ tableHeader: true, children: [cell('Term', W0, { left: true, bold: true, bot: true }), ...t.columns.flatMap(() => [cell('VIF', WC, { bot: true }), cell('Adj. VIF', WC, { bot: true })])] })];
  t.blocks.forEach((b, bi) => {
    const ms = t.columns.map((_, i) => getModel({ file: b.file, index: i }));
    rows.push(new TableRow({ cantSplit: true, children: [cell(b.group, W0, { left: true, top: bi > 0 }), ...t.columns.map(() => cell('', WC * 2, { span: 2, top: bi > 0 }))] }));
    b.terms.forEach(([k, lab], ri) => {
      const last = bi === t.blocks.length - 1 && ri === b.terms.length - 1;
      rows.push(new TableRow({ cantSplit: true, children: [cell(lab, W0, { left: true, ind: true, bot: last }), ...ms.flatMap((m, mi) => {
        const v = m.vif[k];
        if (!v) { console.error(`WARNING: VIF for "${k}" missing in model ${mi + 1} of ${b.file}`); return [cell('—', WC, { bot: last }), cell('—', WC, { bot: last })]; }
        const hi = v.vif > thr; return [cell(rnd(v.vif, 2), WC, { bot: last, bold: hi }), cell(rnd(v.adj, 2), WC, { bot: last, bold: hi })]; })] }));
    });
    ms.forEach((m, mi) => { const extra = Object.keys(m.vif).filter(k => !b.terms.some(x => x[0] === k));
      if (extra.length) console.error(`NOTE: VIF terms not shown (${b.file}, model ${mi + 1}): ${extra.join(', ')}`); });
  });
  return new Table({ width: { size: PAGE_W, type: WidthType.DXA }, columnWidths: [W0, ...Array(2 * n).fill(WC)].map(Math.round), rows });
}

// ---------- assemble ----------
const pageProps = { page: { size: { width: 12240, height: 15840, orientation: PageOrientation.LANDSCAPE }, margin: { top: 900, bottom: 720, left: 1040, right: 1040 } } };
const capRun = (t, o = {}) => new TextRun({ text: t, font: FONT, size: 24, bold: !!o.bold, italics: false, color: '000000' });
const sections = [];
if (cfg.toc !== false) sections.push({ properties: pageProps, children: [
  cfg.docTitleHeading ? new Paragraph({ heading: HeadingLevel.HEADING_1, spacing: { after: 200 }, children: [capRun(cfg.docTitle || 'Tables', { bold: true })] })
    : new Paragraph({ spacing: { after: 200 }, children: [new TextRun({ text: cfg.docTitle || 'Tables', font: FONT, size: 28, bold: true })] }),
  ...(cfg.intro || []).map(t => new Paragraph({ spacing: { after: 120 }, children: [run(t, { size: 24 })] })),
  new TableOfContents('Tables', { hyperlink: true, headingStyleRange: cfg.tocRange || '3-3' }),
  ...(cfg.tocHint === false ? [] : [new Paragraph({ children: [run('(Right-click → Update Field in Word to refresh page numbers.)', { it: true })] })])] });
cfg.tables.forEach((t, i) => {
  const num = (cfg.startNumber || 1) + i;
  const tbl = t.type === 'vif' ? vifTable(t) : regressionTable(t);
  const kids = t.section ? [new Paragraph({ heading: HeadingLevel.HEADING_2, keepNext: true, spacing: { after: 200 }, children: [capRun(t.section, { bold: true })] })] : [];
  kids.push(new Paragraph({ heading: HeadingLevel.HEADING_3, keepNext: true, spacing: { after: 120 },
    children: [capRun('Table ' + num, { bold: true }), capRun('. '), capRun(t.title)] }), tbl);
  if (t.note) kids.push(new Paragraph({ spacing: { before: 60 }, children: [run('Note', { it: true }), run('. ' + t.note)] }));
  sections.push({ properties: pageProps, children: kids });
});
Packer.toBuffer(new Document({ features: { updateFields: true },
  styles: { default: { document: { run: { font: FONT, size: SZ } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 32, bold: true, color: '000000' }, paragraph: { spacing: { before: 0, after: 200 } } },
      { id: 'Heading2', name: 'heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 28, bold: true, color: '000000' }, paragraph: { spacing: { before: 0, after: 200 } } },
      { id: 'Heading3', name: 'heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true,
      run: { font: FONT, size: 24, color: '000000' }, paragraph: { spacing: { before: 0, after: 120 } } }] }, sections }))
  .then(b => { fs.writeFileSync(outPath, b); console.error(`Wrote ${cfg.tables.length} tables to ${outPath}`); });
