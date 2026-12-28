/* Research Hub — the record. When the Hub is opened through Synoptic (`syn serve`), Synoptic is the record:
   sources sent there are kept for good (never deleted), their text becomes quotable evidence, and the
   library can be opened here in the reader and the matrix. Opened any other way, this does nothing.
   Design: docs/unified-research-system-design.md. */
'use strict';
(function (RH) {
const { $, $$, h, esc, S, toast } = RH;
const V = RH.views;
const R = RH.record = { on: false, s: null };

async function api(path, body) {
  const headers = { 'X-Hub-Bridge': '1' };
  if (body) { headers['Content-Type'] = 'application/json'; headers['X-Syn-Token'] = R.s?.token || ''; }
  const r = await fetch('/api/' + path, { method: body ? 'POST' : 'GET', cache: 'no-store', headers, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'HTTP ' + r.status);
  return j;
}
R.api = api;
R.writable = () => R.on && !R.s.read_only;

/* ---------- sending a source ---------- */
const blobB64 = blob => new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result).split(',')[1] || ''); fr.onerror = () => rej(fr.error); fr.readAsDataURL(blob); });
const fileName = d => {
  const m = /^file: (.+)$/.exec(d.source || ''); if (m) return m[1];
  return (d.title || 'document').replace(/[^\w.\- ]+/g, '').slice(0, 80) + (d.kind === 'pdf' ? '.pdf' : '');
};
function sections(d) {
  if (d.segments?.length) {                              // classical texts and record copies: one section per citation
    const seen = new Map();
    return d.segments.map(s => { const base = String(s.ref || '').trim(); const n = (seen.get(base) || 0) + 1; seen.set(base, n);
      return { label: n > 1 ? `${base} (${n})` : base, text: s.text }; });
  }
  if (d.pages?.length) return d.pages.map(t => ({ label: '', text: t }));   // keep page numbers as they are
  return RH.chunksOf(d).map(c => ({ label: c.ref, text: c.text }));       // ¶1, ¶2 …
}
R.send = async function (d) {
  if (!R.writable()) throw new Error(R.on ? 'the record is read-only' : 'open the Hub through Synoptic (syn serve) to use the record');
  const meta = { title: d.title, authors: d.author || '', year: d.kind === 'web' ? '' : (d.date || ''),   // a web page's date is when it was fetched
    notes: [d.notes, d.source && !/^file: /.test(d.source) ? 'Source: ' + d.source : ''].filter(Boolean).join('\n') };
  let body = null;
  if (['pdf', 'image'].includes(d.kind)) { const blob = await RH.getFile(d.id); if (blob) body = { kind: 'file', name: fileName(d), data: await blobB64(blob), ...meta }; }
  if (!body) body = { kind: 'segments', segments: sections(d), ...meta };
  const res = await api('send', body);
  d.meta = { ...(d.meta || {}), syn: { id: res.document_id, at: RH.now() } };
  await RH.save('docs', d);
  await RH.logStep('source', `${res.duplicate ? 'Already in the record' : 'Sent to the record'}: ${d.title} (Synoptic #${res.document_id})`, [{ t: 'doc', id: d.id }]);
  return res;
};
R.sendDialog = async function (d) {
  const body = h('div', { class: 'form' },
    h('p', {}, h('b', {}, d.title)),
    h('p', { class: 'small' }, 'Synoptic keeps it for good: documents in the record are never deleted, so send only what you want as evidence. Its text then becomes quotable, so claims can cite it, by ',
      d.segments?.length ? 'section (' + d.segments.slice(0, 3).map(s => s.ref).join(', ') + '…).' : d.pages?.length ? 'page.' : 'paragraph (¶1, ¶2 …).'),
    ['pdf', 'image'].includes(d.kind) ? h('p', { class: 'small muted' }, 'The original file goes too; Synoptic reads it again, with OCR for scans.') : '');
  const ok = await RH.modal('📚 Send to the record', body, [['Cancel', () => null], ['Send', () => true, 'primary']]);
  if (!ok) return null;
  try { const r = await R.send(d); toast(r.duplicate ? `Already in the record as #${r.document_id}` : `📚 In the record as #${r.document_id} (${r.pages} pages${r.ocr_pages ? `, ${r.ocr_pages} by OCR` : ''})`, 5000); RH.rerender(); return r; }
  catch (e) { toast('Not sent: ' + e.message, 7000); return null; }
};
R.sendPack = async function (entry) {
  const r = await RH.loadPack(entry); let fresh = 0;
  for (const id of entry.docs) { const d = S.docs.get(id); if (!d) continue; const x = await R.send(d); if (!x.duplicate) fresh++; }
  return { ...r, sent: fresh, total: entry.docs.length };
};

/* ---------- opening a record document in the workbench ---------- */
R.open = async function (id) {
  const j = await api('doc/' + id); const d0 = j.document;
  const doc = { id: 'syn-' + id, title: d0.title, author: d0.authors || '', date: d0.year != null ? String(d0.year) : '', kind: 'text', collection: 'Record',
    tags: ['record'], era: S.docs.get('syn-' + id)?.era || '', source: '/doc/' + id, notes: d0.notes || '',
    segments: j.pages.map(p => ({ ref: p.label || 'p. ' + p.page_no, text: p.text, page: p.page_no })),
    meta: { ...(S.docs.get('syn-' + id)?.meta || {}), syn: { id, at: RH.now(), copy: true } }, added: S.docs.get('syn-' + id)?.added || RH.now() };
  await RH.save('docs', doc); RH.index.dirty = true;
  return doc;
};
V.record = async function (main) {
  main.append(h('div', { class: 'vh' }, h('div', { class: 'crumbs' }, h('a', { href: '#/archive' }, '← Archive')), h('h1', {}, '📚 The record'),
    h('p', { class: 'sub' }, 'Synoptic\'s library: sources kept as evidence, with quote-checked claims. Open one here to read it, search it and use it in the matrix; the record itself stays in Synoptic.')));
  if (!R.on) { main.append(h('div', { class: 'card' }, 'The record is available when the Hub is opened through Synoptic: run ', h('code', {}, 'syn serve'), ' (or ', h('code', {}, 'python3 scripts/hub_bridge.py'), ') and open the Research Hub address it prints.')); return; }
  main.append(h('div', { class: 'toolbar' }, h('a', { class: 'btn', href: '/library' }, 'Open Synoptic\'s dashboard ↗'), h('a', { class: 'btn', href: '/review' }, 'Review queue ↗')));
  let docs;
  try { docs = (await api('library')).documents; } catch (e) { main.append(h('div', { class: 'card err' }, 'Could not read the record: ' + e.message)); return; }
  if (!docs.length) { main.append(h('div', { class: 'card' }, 'The record is empty. Open a source in the Archive and choose 📚 Send to record.')); return; }
  const list = h('div', { class: 'doclist' }); main.append(list);
  for (const d of docs) {
    const have = S.docs.get('syn-' + d.id) || [...S.docs.values()].find(x => x.meta?.syn?.id === d.id && !x.meta.syn.copy);
    list.append(h('div', { class: 'docrow' }, h('span', { class: 'dk' }, '📚'),
      h('span', { class: 'dm' }, h('b', {}, `#${d.id} ${d.title}`), h('small', {}, [d.authors, d.year, d.kind, `${d.pages} page${d.pages === 1 ? '' : 's'}`, d.labelled_pages ? 'cited by section' : '', `${d.claim_count || 0} claim${d.claim_count === 1 ? '' : 's'}`].filter(Boolean).join(' · '))),
      h('span', { class: 'acts' },
        have ? h('a', { class: 'btn sm', href: '#/doc/' + have.id }, 'Open here') : h('button', { class: 'sm primary', onclick: async e => { e.target.disabled = true; try { const doc = await R.open(d.id); RH.go('doc/' + doc.id); } catch (x) { toast('Could not open: ' + x.message, 6000); e.target.disabled = false; } } }, 'Open in the workbench'),
        h('a', { class: 'btn sm', href: '/doc/' + d.id }, 'In Synoptic ↗'))));
  }
};

/* ---------- hooks into existing pages ---------- */
const origDoc = V.doc;
V.doc = async function (main, r) {
  await origDoc(main, r);
  const d = S.docs.get(r.arg); if (!R.on || !d) return;
  const tb = main.querySelector('.toolbar'); if (!tb) return;
  const syn = d.meta?.syn;
  const btn = syn ? h('a', { class: 'btn on', href: '/doc/' + syn.id, title: 'Open it in Synoptic\'s page viewer' }, `📚 In the record: #${syn.id}${syn.copy ? ' (copy)' : ''}`)
    : R.writable() ? h('button', { onclick: () => R.sendDialog(d) }, '📚 Send to record') : '';
  if (btn) tb.insertBefore(btn, tb.children[1] || null);
};
const origArchive = V.archive;
V.archive = async function (main, r) {
  await origArchive(main, r); if (!R.on) return;
  const tb = main.querySelector('.toolbar'); if (tb) tb.append(h('button', { onclick: () => RH.go('record') }, '📚 The record'));
  for (const a of $$('a.docrow', main)) { const d = S.docs.get(a.getAttribute('href').replace('#/doc/', '')); if (d?.meta?.syn) a.querySelector('.dm b')?.append(h('span', { class: 'recbadge', title: 'in the record (Synoptic)' }, ` 📚#${d.meta.syn.id}`)); }
};

R.start = async function () {
  if (!/^https?:$/.test(location.protocol)) return;
  try { const s = await api('session'); if (s.record !== 'synoptic') return; R.s = s; } catch (e) { return; }
  R.on = true;
  const link = $('#recordlink'); if (link) link.hidden = false;
  if (['archive', 'doc', 'record'].includes(RH.route?.view)) RH.rerender();
};

})(window.RH);
