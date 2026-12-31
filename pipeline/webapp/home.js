/* webapp/home.js: the home page's own script (#45, home interface): "Upload a PDF" (the drop zone: each chosen or dropped PDF
   is sent to the app as it is; the files on the person's computer are only read), the "⋯" menus and Edit name in place,
   New Batch's selection, and the live "Active Work" list (shown only while something runs or waits to start).

   Accessibility: every action is a real button or link ("Choose PDFs" is the keyboard path to the drop zone); a "⋯" is a
   menu button (arrow keys, Home, End, Esc returns focus to it, Tab closes it); messages go to a message box that takes
   focus after the person's own action, except after an upload without a problem, which is only announced (its new rows show
   it, their name boxes open); the list of runs in progress is redrawn quietly and only a job that ends is announced (one
   polite live region). */
(() => {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const enc = run => run.split('/').map(encodeURIComponent).join('/');
const START = 'To start the app again, open a terminal in the project\'s pipeline folder and type python3 app.py.';
// undo: a move's id (#96): the message after a move offers "Undo" (trash.js acts on data-putback)
function msg(text, ok, focus = true, undo = null) {
  hush();                                                        // the upload's "Adding …" is over (blind QA #17)
  const m = $('hm-msg'); m.hidden = !text; m.classList.toggle('pp-okmsg', !!ok);
  m.innerHTML = text ? '<span class="pp-msg-t">' + esc(text) + '</span>' + (undo ? '<button type="button" class="pp-undo" data-putback="' + esc(undo) + '">Undo</button>' : '') +
    '<button type="button" class="pp-x" aria-label="Dismiss message"><span aria-hidden="true">×</span></button>' : '';
  if (text && focus) m.focus();
}
// an upload under way: neutral, a spinner and nothing to dismiss; said in the polite live region, the focus stays where it is
function progress(text, also = '') {                               // also: files turned away meanwhile, kept in view and said by itself
  const m = $('hm-msg'); m.hidden = false; m.classList.add('pp-okmsg');
  m.innerHTML = '<span class="pp-msg-t"><span class="pp-spin" aria-hidden="true"></span>' + esc(also ? text + ' ' + also : text) + '</span>'; live(also || text);
}
let saying = 0;
const hush = () => { clearTimeout(saying); const l = $('hm-live'); if (l) l.textContent = ''; };
const live = t => { const l = $('hm-live'); if (!l) return; hush(); saying = setTimeout(() => { l.textContent = t; }, 50); };
const readBlock = id => { const el = $(id); if (!el) return null; try { return JSON.parse(el.textContent); } catch (e) { return null; } finally { el.remove(); } };
const edit = (...a) => window.Pdfrem.edit(...a), closeMenu = (...a) => window.Pdfrem.closeMenu(...a);   // webapp/shared.js
const qp = new URLSearchParams(location.search);

// 15 (Patrick, 2026-11-11: page changes in one step): this script is loaded in the head and only defines. The home page
// calls Pdfrem.homeActive() right after "Active Work" and its first answer, Pdfrem.homeAdded() right after "Upload a
// PDF" (the line after an upload with a problem, a new name or a move to the Trash, and the new PDFs' name boxes), and Pdfrem.home() at
// the end (everything that waits for the person, and the pop-up a saved batch's address opens). All of it runs while the
// page is read, so the first frame shown is the whole page.
function startHome() {
$('hm-msg').addEventListener('click', e => { if (e.target.closest('button.pp-x')) { msg(''); ($('hm-choose') || document.querySelector('form [name]')).focus(); } });

// ---------------------------------------------------------------- Upload a PDF: the drop zone (Q1, Patrick's test 2026-11-07)
// Several PDFs at once, chosen ("Choose PDFs", the keyboard path) or dropped. Each is sent on its own, one after the other,
// with the server's checks (a PDF, the size limit, the same content already listed, the space left); a file that fails gets
// its own plain sentence. Then the page is drawn again with the new PDFs first, highlighted, their name boxes open.
// One upload at a time: files chosen or dropped while one is under way are turned away, and said so. An answer that doesn't
// say whether the file was added (none at all, an error inside the app, "added" without the PDF's key) ends the upload: it
// may be in the list already, so the person is told to look before adding it again, and how many files were never tried.
const drop = $('hm-drop'), pick = $('hm-file');
function isPdf(f) { return /\.pdf$/i.test(f.name) || f.type === 'application/pdf'; }
let uploading = null;                                              // {text: what is said now, turned: files turned away, lines: what the next page says}
const NOTES = 'hm-upload-notes';
const turnedWords = n => 'An upload was already in progress, so ' + (n === 1 ? '1 other file was' : n + ' other files were') + ' not added. Add ' + (n === 1 ? 'it' : 'them') + ' again once the upload ends.';
function keepNotes(lines) { try { sessionStorage.setItem(NOTES, JSON.stringify(lines)); return true; } catch (err) { return false; } }
function turnAway(n) {
  const u = uploading; u.turned += n;
  progress(u.text, turnedWords(u.turned));
  if (u.lines) keepNotes([...u.lines, turnedWords(u.turned)]);    // the next page is on its way already
}
async function send(f) {                                           // {book}, {refused: why} or {unsure: the app didn't answer, or not clearly}
  let r, d = null;
  try {
    r = await fetch('/api/upload', { method: 'POST', body: f,
      headers: { 'Content-Type': 'application/pdf', 'X-Pdfrem-Upload': '1', 'X-Pdfrem-Filename': encodeURIComponent(f.name) } });
  } catch (err) { return { unsure: true, silent: true }; }
  try { d = await r.json(); } catch (err) {}
  const said = d && typeof d.error === 'string' ? d.error : '', book = d && d.book;
  if (r.status === 201 && book && typeof book.key === 'string' && /^[\w-]+$/.test(book.key)) return { book };
  // 507: no space left, found before the file is put in the list. Any other 5xx may have come after it
  if ((r.status >= 400 && r.status < 500) || (r.status === 507 && said)) return { refused: said || 'it was not added.' };
  return { unsure: true };
}
async function running() { try { return (await fetch('/api/ping', { cache: 'no-store' })).ok; } catch (err) { return false; } }
async function upload(files) {
  files = [...files]; if (!files.length) return;
  if (uploading) { pick.value = ''; turnAway(files.length); return; }
  const u = uploading = { text: '', turned: 0, lines: null };
  try {
    $('hm-choose').disabled = true;
    try { sessionStorage.removeItem(NOTES); } catch (err) {}      // an earlier upload's, never shown with this one's
    await uploadAll(files, u);
  } finally {
    $('hm-choose').disabled = false; pick.value = '';
    if (!u.lines) uploading = null;                                // on its way to the next page: a file sent now would be cut off
  }
}
async function uploadAll(files, u) {
  const ok = [], bad = [], notes = [], stop = [];
  let down = false;
  for (let i = 0; i < files.length; i++) {
    const f = files[i], name = '"' + f.name + '"';
    if (!isPdf(f)) { bad.push(name + ' isn\'t a PDF.'); continue; }
    u.text = 'Adding ' + (files.length > 1 ? (i + 1) + ' of ' + files.length + ': ' : '') + name + '…';
    progress(u.text, u.turned ? turnedWords(u.turned) : '');
    const { book, refused, silent } = await send(f);
    if (book) {
      ok.push(book.key);
      if (book.locked) notes.push(name + ' was added, but it is locked with a password: add an unlocked copy.');
      else if (book.protected) notes.push(name + ' was added, but it is protected: add an unprotected copy.');
      else if (book.draft) notes.push(name + ' was added, but it is a draft from a review: add the original PDF.');
      else if (book.unreadable) notes.push(name + ' was added, but it couldn\'t be read.');
    } else if (refused) bad.push(name + ': ' + refused);
    else {
      const left = files.length - i - 1;
      down = !!silent && !await running();
      stop.push('The app did not confirm whether ' + name + ' was added. Reload the home page and look for it there before you add it again.');
      if (left) stop.push(left === 1 ? '1 remaining file was not uploaded.' : left + ' remaining files were not uploaded.');
      if (down) stop.push('The app is not running. ' + START);
      break;
    }
  }
  const lines = (bad.length ? ['Not added: ' + bad.join(' ')] : []).concat(stop, notes);   // blind QA #18: 'Added 2 PDFs. Not added: "notes.txt" isn't a PDF.'
  const all = () => u.turned ? [...lines, turnedWords(u.turned)] : lines;
  if (!ok.length) { msg(all().join(' ') || 'Nothing was added.', false, true); return; }
  const to = '/?added=' + ok.join(',');
  const kept = !all().length || keepNotes(all());
  if (!kept || down) {                                             // no storage here, or no app to draw the next page: say it now, and offer the list
    msg((ok.length === 1 ? '1 PDF was added. ' : ok.length + ' PDFs were added. ') + all().join(' '), false, true);
    $('hm-msg').insertAdjacentHTML('beforeend', ' <a class="pp-btn" href="' + esc(to) + '">Show the added PDFs</a>'); return;
  }
  u.lines = lines;
  location.assign(to);
}
if (drop) {
  $('hm-choose').addEventListener('click', () => pick.click());
  pick.addEventListener('change', () => upload(pick.files));
  addEventListener('pageshow', e => { if (e.persisted) uploading = null; });   // Back to this page as it was left
  // a PDF dropped anywhere on the page never opens in this tab (the page would be lost); only the zone takes it
  ['dragover', 'drop'].forEach(k => addEventListener(k, e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); }));
  drop.addEventListener('dragenter', e => { e.preventDefault(); drop.classList.add('hm-over'); });
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('hm-over'); });
  drop.addEventListener('dragleave', e => { if (!drop.contains(e.relatedTarget)) drop.classList.remove('hm-over'); });
  drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('hm-over'); upload(e.dataTransfer.files); });
}
if (qp.get('open')) {                                             // T4: a saved batch's page opens its pop-up here
  const lab = qp.get('open'); qp.delete('open'); history.replaceState(null, '', '/' + (qp.toString() ? '?' + qp : ''));
  const op = readBlock('hm-open');                                 // 15: its contents come with the page (no "Loading…")
  window.Pdfrem.openDialog('/api/form?what=batch&saved=' + encodeURIComponent(lab), null, op && op.html);
}


}

function startAdded() {
const added = qp.get('added') || qp.get('renamed') || qp.get('trashed') || qp.get('restored');   // #96: restored, after Recover
if (added && $('hm-added')) {
  ['added', 'renamed', 'trashed', 'trashed_more', 'undo', 'restored', 'restored_more'].forEach(k => qp.delete(k)); history.replaceState(null, '', '/' + (qp.toString() ? '?' + qp : ''));
  let notes = []; try { notes = JSON.parse(sessionStorage.getItem('hm-upload-notes') || '[]'); sessionStorage.removeItem('hm-upload-notes'); } catch (err) {}
  const fresh = [...document.querySelectorAll('tr[data-new]')];
  const said = $('hm-added').textContent;
  if (!fresh.length || notes.length) msg((notes.length && !/[.!?]"?$/.test(said) ? said.replace(/"?$/, q => '.' + q) : said) + (notes.length ? ' ' + notes.join(' ') : ''), !notes.length, true, $('hm-added').dataset.undo || null);
  // every PDF added without a problem: its row and open name box show it; only the live region (drawn further down) says it
  else addEventListener('load', () => setTimeout(() => live(said), 500));   // once the page is read: a change made earlier may not be spoken
  fresh.forEach(tr => edit(tr.querySelector('[data-edit]'), false));   // the name boxes open; the focus isn't moved into them
}
}

function startRest() {
// ---------------------------------------------------------------- the ticked PDFs: New Batch (two or more), Move to Trash (one or more)
const form = $('hm-batch');
if (form && $('hm-batch-n')) {
function picked() { return [...form.querySelectorAll('input[name=book]:checked')].length; }
const HINT = 'Select two or more PDFs for a batch.';
function count() {
  const n = picked(), bin = $('hm-bulk'), name = 'Move selected PDF' + (n === 1 ? '' : 's') + ' to Trash';
  $('hm-batch-n').textContent = n < 2 ? 'Select two or more PDFs first.' + (n ? ' 1 selected.' : '') : n + ' PDFs selected.';
  bin.hidden = !n; bin.title = name; bin.setAttribute('aria-label', name);   // trash.js acts on it (data-trash="pdfs")
}
form.addEventListener('change', () => {
  const said = $('hm-msg').querySelector('.pp-msg-t');
  if (picked() > 1 && said && said.textContent === HINT) msg('');   // done: only this message, never another one
  count();
});
addEventListener('pageshow', count);                               // a reload or Back can bring the ticks back
form.addEventListener('submit', e => {                            // T4: New Batch is a pop-up on this page
  e.preventDefault();
  if (picked() < 2) { msg(HINT); return; }
  const p = new URLSearchParams([['what', 'batch'], ...[...form.querySelectorAll('input[name=book]:checked')].map(x => ['book', x.value])]);
  window.Pdfrem.openDialog('/api/form?' + p, $('hm-batch-b'));
});
}

// ---------------------------------------------------------------- My Workspace in place (R15, Patrick's test 2026-11-07)
// The switch, the filter, the search and "Show more" fetch the same page from the app and swap only My Workspace's
// contents: no reload, no jump to the top. The address keeps them (history.replaceState), so refreshing keeps them too.
// Focus stays on the control the person used (found again in the new contents); the new count is announced.
const ws = document.querySelector('.hm-c-ws');
let asked = 0;                                                     // a refresh whose answer comes after the person's own change is dropped
let swaps = 0;                                                     // the person's own changes: only the last one's answer is drawn
async function fetchWs(url) {
  const r = await fetch(url, { cache: 'no-store' }); if (!r.ok) throw new Error(String(r.status));
  const nw = new DOMParser().parseFromString(await r.text(), 'text/html').querySelector('.hm-c-ws');
  if (!nw) throw new Error('no workspace');
  return nw;
}
async function swap(url, focusSel) {
  asked++; const mine = ++swaps;
  try {
    const nw = await fetchWs(url); if (mine !== swaps) return;   // changed again meanwhile: the later change draws
    asked++;                                                     // a refresh begun meanwhile asked for the old address: dropped too
    closeMenu(false);
    ws.innerHTML = nw.innerHTML; history.replaceState(null, '', url);
    const f = focusSel && ws.querySelector(focusSel); if (f) f.focus();
    // #93 (Patrick's test of the app): the search box is new after the redraw, so the caret goes back to the end of its text
    if (f && f.id === 'hm-q' && typeof f.setSelectionRange === 'function') { const n = f.value.length; f.setSelectionRange(n, n); }
    const note = ws.querySelector(':scope > p.pp-note'); live(note ? note.textContent : '');
  } catch (err) { if (mine === swaps) location.assign(url); }  // the app answers otherwise: the plain page
}
// A job started or ended (poll() below): the rows, their statuses and the counts in the filters are drawn again as they are
// now. Nothing moves: the address and the focus stay, and the end itself is announced by poll(). Never under an open menu,
// a name box, a pop-up or a search being typed; false then, or with no answer, and the next poll tries again.
function wsInUse() {
  const q = $('hm-q');
  return !!(ws.querySelector('.hm-more[aria-expanded="true"], .hm-rename') || document.querySelector('dialog[open]') || (q && q.value !== q.defaultValue));
}
function sameSpot(el) {                                            // finds the focused control again in the new contents
  for (const [k, v] of [['id', el.id], ['aria-controls', el.getAttribute('aria-controls')], ['aria-describedby', el.getAttribute('aria-describedby')]])
    if (v) return el.tagName + '[' + k + '="' + CSS.escape(v) + '"]';
  const box = el.closest('.hm-filter, .hm-switch, .hm-search, .pp-tw'); if (!box) return null;
  return box === el ? '.pp-tw' : '.' + box.classList[0] + ' > :nth-child(' + ([...box.children].indexOf(el) + 1) + ')';
}
if (ws) refreshWs = async () => {
  if (wsInUse()) return false;
  const n = ++asked;
  try {
    const nw = await fetchWs(location.pathname + location.search);
    if (n !== asked) return false;                                 // the person's own change drew them meanwhile; the next poll looks again
    if (wsInUse()) return false;
    const ae = document.activeElement, sel = ae && ws.contains(ae) ? sameSpot(ae) : null, at = ae && ae.id === 'hm-q' ? ae.selectionStart : null;
    const tw = ws.querySelector('.pp-tw'), x = tw ? tw.scrollLeft : 0;
    ws.innerHTML = nw.innerHTML;
    const f = sel && (ws.querySelector(sel) || ws.querySelector('.hm-filter a[aria-current="true"]')); if (f) { f.focus({ preventScroll: true }); if (at !== null && f.id === 'hm-q') f.setSelectionRange(at, at); }
    if (x && ws.querySelector('.pp-tw')) ws.querySelector('.pp-tw').scrollLeft = x;
    return true;
  } catch (err) { return false; }
};
if (ws) {
  ws.addEventListener('submit', e => {
    const f = e.target; if (!f.matches('form.hm-ws')) return;
    e.preventDefault();
    // Enter in the search box submits with the form's first button ("Single Runs"): only a switch button the person
    // pressed changes the view; the search keeps the one shown
    const sw = e.submitter && e.submitter.closest('.hm-switch') && document.activeElement !== $('hm-q');
    const cur = (f.querySelector('.hm-switch button[aria-pressed="true"]') || {}).value || 'runs';
    const fd = new FormData(f), p = new URLSearchParams();
    const view = sw ? e.submitter.value : cur, q = (fd.get('q') || '').trim(), group = fd.get('group') || '';
    if (view !== 'runs') p.set('view', view);
    if (q) p.set('q', q);
    if (group) p.set('group', group);
    swap('/' + (p.toString() ? '?' + p : ''), sw ? '.hm-switch button[value="' + view + '"]' : '#hm-q');
  });
  ws.addEventListener('click', e => {
    const a = e.target.closest('.hm-filter a, a#hm-more'); if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
    e.preventDefault();
    const href = a.getAttribute('href');
    swap(href, a.id === 'hm-more' ? '#hm-more, .hm-c-ws .pp-tw' : '.hm-filter a[href="' + CSS.escape(href) + '"]');
  });
}

}

// ---------------------------------------------------------------- Active Work
const seen = {}, places = {}; let primed = false;                 // each job's status and its place in line, as last answered
let refreshWs = null, stale = false;                               // My Workspace's redraw (set by startRest()), and whether it is due
// #93: the app is asked only about jobs whose status can still change, and about the ones last seen in one of these
// statuses (review 02 H1: a dismissed paid job, an interrupted job that finishes), so an end is announced as before
const CAN_CHANGE = ['queued', 'running', 'needs-spend', 'interrupted'];
function words(j) {
  if (j.status === 'queued') return 'Queued' + (j.position ? ' (#' + j.position + ')' : '') + (j.waiting_for ? ': it starts when ' + j.waiting_for + ' ends' : '');
  if (j.status === 'needs-spend') return 'The app restarted before the AI request started: open it to get a new estimate';
  if (j.kind === 'review' && !j.past_finish) return j.url ? 'Session open' : j.step ? stepOf(j) + '. This usually takes less than a minute.' : 'Opening the review page';
  if (j.kind === 'ocr') return j.url ? 'Session open' : 'Opening the OCR Text Review page';
  return stepOf(j) || 'Running';                                   // the step alone (Patrick, 2026-12-26): never "Running: …" after the action
}
function stepOf(j) { return j.step ? j.step.words.charAt(0).toUpperCase() + j.step.words.slice(1) : ''; }
// round 18 (Patrick): an estimate job that runs reads "Getting the estimate: Auditing the PDF", not "Get the estimate:
// Running: …"; the same for every estimate job ("Getting a new estimate: …", "Getting an estimate for the AI check …")
const ESTIMATING = ['estimate', 'batch-estimate', 'ai-estimate', 'ai-retry-estimate', 'ocr-lang-estimate'];
function ing(a) { return a.replace(/^Get (the|a new|an) /, (_m, w) => 'Getting ' + w + ' '); }
// Patrick, 2026-12-26: the AI request reads "Remediation: <step>", and an apply that runs "Applying reviewed decisions: <step>"
// (its first step, "applying the decisions", would only repeat that)
function jobLine(j) {
  const a = (j.action || j.kind).replace(/^AI Remediation\b/, 'Remediation'), step = stepOf(j);
  if (j.status === 'running' && ESTIMATING.includes(j.kind) && ing(a) !== a) return ing(a) + (step ? ': ' + step : '');
  if (j.status === 'running' && (j.kind === 'apply' || (j.kind === 'review' && j.past_finish)))
    return 'Applying reviewed decisions' + (step && step !== 'Applying the decisions' ? ': ' + step : '');
  return a + ': ' + words(j);
}
function href(j) { return j.kind === 'batch' || j.kind === 'batch-estimate' ? '/batch/' + encodeURIComponent(j.run.split('/')[1]) + '/' : '/run/' + enc(j.run) + '/'; }
// #93 (Patrick's test of the app): the first answer comes with the page (home.py first_answer), so the list is drawn at once,
// with no "Loading…"; every later one is asked for. Read once, then removed.
let first = null;                                                  // read by startActive()
async function poll() {
  try {
    let js;
    if (first !== null) { js = first; first = null; }              // drawn in this same step: nothing waits for the network
    else {
      const ids = Object.keys(seen).filter(i => CAN_CHANGE.includes(seen[i])).slice(-500);
      const r = await fetch('/api/jobs?active=1&seen=' + ids.map(encodeURIComponent).join(','), { cache: 'no-store' }); js = await r.json();
    }
    const act = js.filter(j => j.status === 'queued' || j.status === 'running');
    js.forEach(j => {
      const k = j.status, was = seen[j.id]; seen[j.id] = k;
      if (primed && (was !== k || places[j.id] !== j.position)) stale = true;   // started, moved on or up, or ended: its row says something else now
      places[j.id] = j.position;
      if (primed && was && was !== k && !['queued', 'running'].includes(k))
        live((j.book_name || j.run) + ': ' + (j.action || j.kind) + ' ' + (k === 'done' ? 'finished' : k === 'failed' ? 'stopped with a problem' : 'stopped') + '.');
    });
    primed = true;
    const h = act.length ? '<ul class="hm-active">' + act.map((j, i) => '<li><span class="hm-run" id="hm-a' + i + '">' + esc(j.book_name || j.run) +
      (j.run_name && j.kind !== 'batch' ? ' <span class="pp-note">(' + esc(j.run_name) + ')</span>' : '') + '</span> ' + esc(jobLine(j)) +
      ' <a class="pp-btn" href="' + esc(href(j)) + '" aria-describedby="hm-a' + i + '">Open</a></li>').join('') + '</ul>'
      : '';
    const box = $('hm-active'); if (box.dataset.h !== h) { box.innerHTML = h; box.dataset.h = h; }
    $('hm-act-sec').hidden = !act.length;
    if (stale && refreshWs) { stale = false; if (!await refreshWs()) stale = true; }
    setTimeout(poll, act.length ? 2000 : 5000);
  } catch (err) {
    // written once, in the list's place; the next good answer finds it is not the list and draws the list again
    const box = $('hm-active'); if (box.dataset.h !== 'down') { box.innerHTML = '<p class="pp-warn-t">The app is not running. ' + esc(START) + '</p>'; box.dataset.h = 'down'; }
    $('hm-act-sec').hidden = false;
    setTimeout(poll, 5000);
  }
}
function startActive() { if (!$('hm-active')) return; first = readBlock('hm-first'); poll(); }

const P = window.Pdfrem = window.Pdfrem || {};
P.homeActive = startActive; P.homeAdded = startAdded; P.home = () => { startHome(); startRest(); };
})();
