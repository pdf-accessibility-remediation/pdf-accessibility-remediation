/* webapp/trash.js: "Move to Trash" on the home page (a run, a batch, a PDF, or the PDFs ticked in the PDF list) and the
   batch page (the batch, or the PDFs selected in its dashboard) (#45 D8). Every move asks first, in a dialog that names what goes in plain words (from the
   app's own plan: /api/trash/plan); a move the app refuses says why and moves nothing. Focus returns to the button that
   opened the dialog; after a move the page is drawn again (the home page) or goes to the home page (a whole batch), and
   its message offers "Undo" (the move's id in the address: undo=).
   "Recover" in the home page's Trash view and the message's "Undo" (#96) post the move's id to /api/trash/put-back; the
   page is then drawn again with a message naming what came back (restored=), or a dialog says why nothing changed. */
(() => {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let dlg = $('tr-dlg');
if (!dlg) { dlg = document.createElement('dialog'); dlg.id = 'tr-dlg'; dlg.className = 'pp-dlg'; dlg.setAttribute('aria-labelledby', 'tr-dlg-h'); document.body.appendChild(dlg); }
async function post(path, body) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  let d = {}; try { d = await r.json(); } catch (e) {}
  return [r.status, d];
}
function show(html, opener, onYes) {
  dlg.innerHTML = html;
  const close = () => { dlg.close(); if (opener && document.body.contains(opener)) opener.focus({ preventScroll: true }); };   // U6
  dlg.querySelectorAll('button').forEach(b => b.addEventListener('click', async () => {
    if (b.value !== 'yes') return close();
    b.disabled = true;
    const ok = await onYes();
    if (!ok) { b.disabled = false; b.focus(); }                    // off while the app answers, so the focus had left it
  }));
  dlg.oncancel = e => { e.preventDefault(); close(); };
  dlg.showModal(); (dlg.querySelector('button[value=no]') || dlg.querySelector('button')).focus();
}
function body(p) {
  let h = '';
  if (p.what === 'run') h += '<p><b>' + esc(p.name) + '</b><br>' + esc(p.pdf) + (p.file ? '<br><span class="hm-file">Source PDF: ' + esc(p.file) + '</span>' : '') + '</p>';
  if (p.what === 'batch') h += '<p>' + (p.saved ? 'The batch <b>' + esc(p.name) + '</b>, saved with nothing started. Its PDFs:' :   // S7
    p.whole ? 'The whole batch <b>' + esc(p.name) + '</b> and every PDF in it:' : 'From the batch <b>' + esc(p.name) + '</b>:') + '</p><ul>' +
    p.pdfs.map(x => '<li>' + esc(x.pdf) + ' <span class="hm-file">Source PDF: ' + esc(x.file) + '</span></li>').join('') + '</ul>';
  (p.what === 'pdf' ? [p] : p.what === 'pdfs' ? p.pdfs : []).forEach(p => {   // each PDF with its own runs
    h += '<p><b>' + esc(p.pdf) + '</b><br><span class="hm-file">Source PDF: ' + esc(p.file) + '</span></p>';
    if (p.runs.length) h += '<p>These runs were made from:</p><ul>' + p.runs.map(r => '<li>' + esc(r.name) + ' · ' + esc(r.date) + ' · ' + esc(r.status) +
      (r.effect ? '<br><span' + (/still works|doesn't change that/.test(r.effect) ? ' class="pp-note"' : ' class="pp-warn-t"') + '>' + esc(r.effect) + '</span>' : '') + '</li>').join('') + '</ul>';
  });
  (p.words || []).forEach(w => { h += '<p' + (/shipped/.test(w) ? ' class="pp-warn-t"' : '') + '>' + esc(w) + '</p>'; });   // the warnings stand out
  return h + '<p class="pp-note tr-note">' + esc(goes(p)) + '</p>';
}
// What happens, in one sentence (#93, Patrick's test of the app): a PDF, or the folder of a run or a batch (several PDFs
// selected in a batch: their folders; several from the PDF list: the PDFs)
function goes(p) {
  const n = !p.whole && (p.pdfs || []).length > 1;
  return (p.what === 'pdf' ? 'This PDF will be' : p.what === 'pdfs' ? 'These PDFs will be' : n ? 'These folders will be' : 'This folder will be') +
         ' moved to the Trash on this computer. To bring ' + (n ? 'them' : 'it') + ' back, select "Recover" for ' + (n ? 'them' : 'it') +
         ' under Trash in My Workspace on the home page.';   // #96
}
// the address after a move or a Recover: the page's own, without the last message's words
function addr(base, add) {
  const qp = new URLSearchParams(base === location.pathname ? location.search : '');
  ['trashed', 'trashed_more', 'undo', 'restored', 'restored_more', 'added', 'renamed'].forEach(k => qp.delete(k));
  add.forEach(([k, v]) => qp.append(k, v));
  return base + (qp.toString() ? '?' + qp : '');
}
const undo = r => r && r.id ? [['undo', r.id]] : [];   // #96: the message right after a move offers "Undo"
// Names for the address: the first three, then a count, so it stays short (k: trashed or restored)
const told = (k, ns) => ns.slice(0, 3).map(n => [k, n]).concat(ns.length > 3 ? [[k + '_more', String(ns.length - 3)]] : []);
// The name the home page's message gives after the move ("Moved to the Trash: <name>.")
function named(p) { return p.what === 'pdf' ? p.pdf : p.name; }
async function ask(req, opener, after) {
  let c, p, lost = false;                                          // lost: a move was asked for and no answer came
  try { [c, p] = await post('/api/trash/plan', req); }
  catch (e) { return show('<h2 id="tr-dlg-h">Move to Trash</h2><p class="pp-warn-t">The app is not running, so nothing can be moved.</p><div><button type="button" value="no">Close</button></div>', opener); }
  const title = req.what === 'pdf' ? 'Move This PDF to Trash?' : req.what === 'pdfs' ? 'Move These PDFs to Trash?' : req.what === 'run' ? 'Move This Run to Trash?' :
                p.whole ? 'Move This Batch to Trash?' : 'Move the Selected PDFs to Trash?';
  if (c !== 200) return show('<h2 id="tr-dlg-h">' + title + '</h2><p class="pp-warn-t">' + esc(p.error || 'The app refused this.') + '</p><div><button type="button" value="no">Close</button></div>', opener);
  if (p.refused) return show('<h2 id="tr-dlg-h">' + title + '</h2>' + body(Object.assign({}, p, { words: [] })).replace(/<p class="pp-note tr-note">.*$/, '') +
    '<p class="pp-warn-t">This can\'t be moved now. ' + esc(p.refused) + '</p><div><button type="button" value="no">Close</button></div>', opener);
  show('<h2 id="tr-dlg-h">' + title + '</h2>' + body(p) + '<div id="tr-msg" class="pp-msg" role="alert" hidden></div><div><button type="button" class="pp-primary" value="yes">Move to Trash</button>' +
       '<button type="button" value="no">Cancel</button></div>', opener, async () => {
    const say = t => { const m = $('tr-msg'); m.hidden = false; m.textContent = t; return false; };   // an alert from the start, so its first words are announced too
    let c2, r;
    try { [c2, r] = await post('/api/trash/move', req); }
    catch (e) { lost = true; return say('The app is not running, so nothing can be moved.'); }
    // the app can stop just after the move, before it answers: the next try then finds nothing to move
    if (c2 !== 200 && lost && /no such|is gone|no longer/i.test(r.error || '')) return say('This is no longer here: the first try moved it before the app stopped. ' +
      'It is under Trash in My Workspace on the home page. Close this and reload the page.');
    if (c2 !== 200) return say(r.error || 'The app refused this: nothing was moved.');
    dlg.close(); after(p, r); return true;
  });
}
document.addEventListener('click', e => {
  let b = e.target.closest('button[data-trash]'); if (!b) return;
  const m = b.closest('.hm-menu'), item = b; if (m) b = m.querySelector('.hm-more');   // from a "⋯" menu: focus returns to "⋯" (Q4)
  const what = item.dataset.trash, d = item.dataset;
  if (what === 'selected') {                                       // the batch page: the PDFs ticked in its dashboard
    const names = [...document.querySelectorAll('input[name=trash-pdf]:checked')].map(x => x.value);
    if (!names.length) { show('<h2 id="tr-dlg-h">Move the Selected PDFs to Trash?</h2><p>Select one or more PDFs in the dashboard first.</p><div><button type="button" value="no">Close</button></div>', b); return; }
    return ask({ what: 'batch', label: d.label, names }, b, (p, r) => {
      if (r.whole) return location.assign(addr('/', [['view', 'batches'], ['trashed', p.name || '1'], ...undo(r)]));   // the home page names the batch
      const moved = r.moved || [];                                 // review 09 L1: the batch page names each PDF moved (its own trashed=)
      const gone = (p.pdfs || []).filter(x => moved.includes(x.name)).map(x => x.pdf || x.name);
      location.assign(addr(location.pathname, told('trashed', gone).concat(undo(r))));
    });
  }
  if (what === 'pdfs') {                                           // the home page: the PDFs ticked in its PDF list
    const keys = [...b.closest('form').querySelectorAll('input[name=book]:checked')].map(x => x.value);
    if (!keys.length) return;
    return ask(keys.length > 1 ? { what, keys } : { what: 'pdf', key: keys[0] }, b, (p, r) =>
      location.assign(addr(location.pathname, told('trashed', (p.pdfs || [p]).map(x => x.pdf)).concat(undo(r)))));
  }
  const req = what === 'run' ? { what, run: d.run } : what === 'batch' ? { what, label: d.label } : { what, key: d.key };
  ask(req, b, (p, r) => {
    const t = [['trashed', named(p) || '1'], ...undo(r)];          // the home page names what was moved
    if (what === 'batch' && !document.body.dataset.home) location.assign(addr('/', [['view', 'batches'], ...t]));
    else location.assign(addr(location.pathname, t));
  });
});
// #96: "Recover" (the Trash view) and "Undo" (the message after a move): nothing asks first, since nothing is lost; a
// refusal opens the dialog with the reason, and focus goes back to the button. After it the page says what came back:
// each PDF (three, then a count) or the run or batch, on the batch page or in the home page's view it was showing.
document.addEventListener('click', async e => {
  const b = e.target.closest('button[data-putback]'); if (!b || b.disabled) return;
  b.disabled = true;
  let c, r;
  try { [c, r] = await post('/api/trash/put-back', { id: b.dataset.putback }); }
  catch (err) { b.disabled = false; return show('<h2 id="tr-dlg-h">Recover</h2><p class="pp-warn-t">The app is not running, so nothing can be recovered.</p><div><button type="button" value="no">Close</button></div>', b); }
  if (c !== 200) {
    b.disabled = false;
    return show('<h2 id="tr-dlg-h">Recover</h2><p class="pp-warn-t">' + esc(r.error || 'The app refused this.') + ' Nothing was changed.</p><div><button type="button" value="no">Close</button></div>', b);
  }
  const names = r.names && r.names.length ? r.names : [r.put_back || '1'];
  location.assign(addr(document.body.dataset.batchPage || document.body.dataset.home ? location.pathname : '/', told('restored', names)));
});
})();
