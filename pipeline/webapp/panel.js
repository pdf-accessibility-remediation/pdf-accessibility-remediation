/* webapp/panel.js: the run page's panel (review.html served by the app), and the bar on a previous result's dashboard.
   Every button starts one of review_workorder.py's own commands as a job (webapp/runs.py); everything shown comes from
   /api/run/<run>, which reads the run folder. No log lines or commands are shown: a failed job says why in plain words,
   and where its log is saved.

   Accessibility (WCAG 2.1 AA): every action is a real button or link; status is said in words, never by colour alone
   (the spinner beside a running step is decorative: hidden from screen readers, still under reduced motion); progress
   goes to one polite live region, only when a job's step changes and when it ends (never each log line); focus moves only
   after the person's own action (a click, or a page they opened), to the new heading or result. A job that ends in the
   background is announced, and focus stays where it is. */
(() => {
'use strict';
// names are never prefilled (Patrick, 2026-11-01): a name remembered by an earlier version of the app is cleared once
try { localStorage.removeItem('checks:by'); } catch (e) {}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const sn = id => /^\d+$/.test(String(id)) ? 'session ' + Number(id) : id === 'ai' ? 'the result applied without review' : String(id);
const cap = t => t.charAt(0).toUpperCase() + t.slice(1);
let warnGone = null;                     // #223 B3: the evaluation box's warning dismissed on this visit (its text)
// #223 B3: "Home page" as an outlined house (webapp/home.py HOUSE: keep the two in step)
const HOUSE = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">' +
  '<path d="M3 11.2 12 4l9 7.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' +
  '<path d="M5.5 9.5V20h5v-5.5h3V20h5V9.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>';
// Title Case for labels (headings, toggles, column headers), never for buttons, links or ticks; explanatory text stays in sentence case. The rule of
// lib/titles.py: a, an, the, and, or, of, to, in, on, for, by, from, with stay lowercase unless first, last, or first after a
// colon or question mark; a word with a capital inside, a dot, slash, underscore or digit is left as written, and so is
// everything in parentheses (a qualifier stays lowercase: "Sent to (optional)").
// ---- dates (lib/dates.py): "October 31, 2026" and "4:32 PM", parsed by hand, never with Date ('2026-10-31' is UTC midnight)
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?(?:Z|[+-]\d{2}:?\d{2})?$/;
function fmtParse(v) {
  const m = DATE_RE.exec(String(v == null ? '' : v).trim()); if (!m) return null;
  const mo = +m[2], d = +m[3], h = m[4] === undefined ? null : +m[4], mi = m[4] === undefined ? null : +m[5];
  if (mo < 1 || mo > 12 || d < 1 || d > 31 || (h !== null && (h > 23 || mi > 59))) return null;
  return [+m[1], mo, d, h, mi];
}
function fmtBlank(v) { return v == null || !String(v).trim(); }
function fmtDay(v) { if (fmtBlank(v)) return 'date not recorded'; const p = fmtParse(v); return p ? MONTHS[p[1] - 1] + ' ' + p[2] + ', ' + p[0] : String(v).trim(); }
function fmtClock(v) {
  const p = fmtParse(v);
  if (!p || p[3] === null) return fmtBlank(v) || p ? 'time not recorded' : String(v).trim();
  return ((p[3] % 12) || 12) + ':' + String(p[4]).padStart(2, '0') + ' ' + (p[3] < 12 ? 'AM' : 'PM');
}
function fmtWhen(v) { const p = fmtParse(v); return p && p[3] !== null ? fmtDay(v) + ', at ' + fmtClock(v) : fmtDay(v); }
// ---- end of dates
const SMALL = new Set(['a', 'an', 'the', 'and', 'or', 'of', 'to', 'in', 'on', 'for', 'by', 'from', 'with', 'as']);
function tc(s) {
  const w = String(s).split(' '); let edge = true, depth = 0;
  return w.map((x, n) => {
    const i = x.search(/[^("'*[`]/), core = i < 0 ? '' : x.slice(i), first = edge || n === w.length - 1;
    const inside = depth > 0 || /^["'*[`]*\(/.test(x);
    depth = Math.max(0, depth + (x.match(/\(/g) || []).length - (x.match(/\)/g) || []).length);
    edge = /[:?—]$/.test(x);
    if (inside) return x;
    if (!core || !/^\p{L}/u.test(core) || /[./_@\d]/.test(core) || /\p{Lu}/u.test(core.slice(1))) return x;
    if (!first && SMALL.has(core.replace(/[:?!.,;)"'*`\]]+$/, ''))) return x;
    return x.slice(0, i) + core[0].toUpperCase() + core.slice(1);
  }).join(' ');
}
const $ = id => document.getElementById(id);
// the one command a person needs here, with what it does and where to type it
const START = 'To start the app again, open a terminal in the project\'s pipeline folder and type python3 app.py; this page then works again.';
const encRun = run => run.split('/').map(encodeURIComponent).join('/');
async function api(path, body) {
  const r = await fetch(path, body === undefined ? { cache: 'no-store' } :
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  let b = {}; try { b = await r.json(); } catch (e) {}
  return [r.status, b];
}
function confirmDlg(title, text, yes, opener) {
  return new Promise(res => {
    const d = $('pp-dlg');
    d.innerHTML = '<h2 id="pp-dlg-h">' + esc(tc(title)) + '</h2><p>' + esc(text) + '</p><div><button type="button" class="pp-primary" value="yes">' + esc(yes) +
                  '</button><button type="button" value="no">Cancel</button></div>';
    const id = opener.id;                                       // a re-render while the dialog is open replaces the element
    const done = v => { d.close(); ($(id) || opener).focus(); res(v); };
    d.querySelectorAll('button').forEach(x => x.addEventListener('click', () => done(x.value === 'yes')));
    d.oncancel = ev => { ev.preventDefault(); done(false); };
    d.showModal(); d.querySelector('button[value=no]').focus();
  });
}
// A session's notes in a pop-up box, read-only (review.html's own script has the same box for the report's Notes). One
// box per session, several open at once; opening one already open brings it to the front. Not modal: the page stays
// usable beside them. A box moves by its title bar, resizes from its corner, and closes with × or Escape (Escape closes
// the box that has focus). Focus goes into its text on open and back to its own Notes button on close (found by id: the
// panel may have redrawn it meanwhile). Moving it is never needed to read the notes, which scroll inside it.
let notesTop = 50;                                              // the z-index of the box in front
// html: the evaluation's full results (11), escaped by the server (report_html.eval_view): drawn as the page's own table,
// focus on the box's heading (a read-only table follows it), and modal, as the report's "View full results"
function notesBox(title, text, opener, key, html) {
  const id = 'pp-notes-box-' + key;
  let d = $(id);
  if (!d) {
    d = document.createElement('dialog'); d.id = id; d.className = 'pp-ndlg'; d.setAttribute('aria-labelledby', id + '-h');
    d.innerHTML = '<div class="pp-nbar"><h2 id="' + id + '-h"></h2>' +
      '<button type="button" class="pp-nx" aria-label="Close the notes"><span aria-hidden="true">×</span></button></div>' +
      '<div class="pp-nbody" tabindex="0" role="region" aria-labelledby="' + id + '-h"></div>';
    document.body.appendChild(d);
    const close = () => { d.close(); d.remove(); const o = $(d.dataset.opener); if (o) o.focus(); };
    d.addEventListener('pointerdown', () => { d.style.zIndex = ++notesTop; });   // a click brings it to the front
    d.querySelector('.pp-nx').addEventListener('click', close);
    d.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); close(); } });
    const put = (x, y) => {                                      // kept inside the window
      d.style.left = Math.max(0, Math.min(innerWidth - 80, x)) + 'px'; d.style.top = Math.max(0, Math.min(innerHeight - 40, y)) + 'px';
    };
    d.querySelector('.pp-nbar').addEventListener('pointerdown', e => {   // drag by the title bar (not its close button)
      if (e.button || e.target.closest('.pp-nx')) return;
      const dx = e.clientX - d.offsetLeft, dy = e.clientY - d.offsetTop, bar = e.currentTarget;
      bar.setPointerCapture(e.pointerId); e.preventDefault();
      const move = ev => put(ev.clientX - dx, ev.clientY - dy);
      const up = () => { bar.removeEventListener('pointermove', move); bar.removeEventListener('pointerup', up); bar.removeEventListener('pointercancel', up); };
      bar.addEventListener('pointermove', move); bar.addEventListener('pointerup', up); bar.addEventListener('pointercancel', up);
    });
  }
  d.dataset.opener = opener.id; d.style.zIndex = ++notesTop;
  if (!d.open) {
    const nb = d.querySelector('.pp-nbody');
    d.querySelector('h2').textContent = title;
    if (html) { nb.innerHTML = text; nb.classList.add('html'); d.querySelector('.pp-nx').setAttribute('aria-label', 'Close the full results'); }
    else nb.textContent = text;
    const n = document.querySelectorAll('dialog.pp-ndlg[open]').length;   // each new box a little lower and to the right
    if (html) d.showModal(); else d.show();                    // full results: the page behind waits and doesn't scroll
    d.style.left = Math.max(0, (innerWidth - d.offsetWidth) / 2 + 24 * n) + 'px'; d.style.top = Math.max(0, (innerHeight - d.offsetHeight) / 3 + 24 * n) + 'px';
    nb.scrollTop = 0;
  }
  if (html) { const hh = d.querySelector('h2'); hh.tabIndex = -1; hh.focus(); }
  else d.querySelector('.pp-nbody').focus();
}
// a message in the panel or the bar: its text and a "×" button (accessible name "Dismiss message"); an error keeps its red
// style. An empty text hides it.
function showMsg(m, text, ok, focus) {
  m.hidden = !text; m.classList.toggle('pp-okmsg', !!ok);
  m.innerHTML = text ? '<span class="pp-msg-t">' + esc(text) + '</span><button type="button" class="pp-x" data-act="dismiss" aria-label="Dismiss message">' +
                       '<span aria-hidden="true">×</span></button>' : '';    // the glyph hidden: VoiceOver read it as "times"
  if (text && focus) m.focus();
}
function abandonText(open, from) {
  return cap(sn(open.id)) + ' is open (started ' + fmtWhen(open.started) + '). Starting from ' +
         (from === 'ai' ? (st.no_model ? 'the beginning' : 'the AI\'s decisions') : sn(from)) + ' marks it abandoned; its choices stay in "Session History".';
}

// ================================================================ in-page links
// A link to "#…" moves focus to its target (tabindex="-1", no outline), so a screen reader's cursor follows, as the page map
// does. review.html's own script already does this for its links and stops the event (defaultPrevented); this covers the
// app's own pages (the review.md page, the no-dashboard page) and any link it leaves.
document.addEventListener('click', e => {
  if (e.defaultPrevented || e.button) return;
  const a = e.target.closest && e.target.closest('a[href^="#"]'); if (!a || a.getAttribute('href').length < 2) return;
  let id; try { id = decodeURIComponent(a.getAttribute('href').slice(1)); } catch (err) { return; }   // a malformed #%E0: leave it
  const t = document.getElementById(id); if (!t) return;
  e.preventDefault();
  if (!t.hasAttribute('tabindex')) t.setAttribute('tabindex', '-1');
  t.scrollIntoView(); t.focus({ preventScroll: true }); history.replaceState(null, '', '#' + t.id);
});

// A JSON data block the page carries (the first answer, #93), read once and removed; null when there is none
function readBlock(id) { const el = $(id); if (!el) return null; try { return JSON.parse(el.textContent); } catch (e) { return null; } finally { el.remove(); } }

// ================================================================ a previous result: the bar
// 15 (Patrick, 2026-11-11: page changes in one step): drawn by the page's own call right after the bar's place (the
// server's Pdfrem.version()), from the page's first answer (pp-vfirst), so the bar and its "Review again" come with the
// page's first frame; without that answer it asks the app, as before
function startVersion() {
const vbox = $('pdfrem-version');
if (vbox) {
  const RUN = vbox.dataset.run, SID = vbox.dataset.session, API = '/api/run/' + encRun(RUN), BASE = '/run/' + encRun(RUN) + '/';
  const what = SID === 'ai' ? 'the result applied without review' : 'a previous result (' + sn(SID) + ')';
  vbox.innerHTML = '<nav class="pp pp-bar" aria-label="Previous result"><p><b>You\'re viewing ' + esc(what) + '.</b> ' +
    '<a class="pp-btn" id="pp-vback" href="' + BASE + '">Back to the current result</a> <span id="pp-vact"></span> ' +
    '<a class="pp-btn hd-home" id="pp-vhome" href="/" title="Home page">' + HOUSE + '<span class="vh">Home page</span></a></p>' +   // after them, not above the title (Patrick, 2026-11-11); a house (#223)
    '<div id="pp-msg" class="pp-msg" tabindex="-1" hidden></div></nav><dialog class="pp-dlg" id="pp-dlg" aria-labelledby="pp-dlg-h"></dialog>';
  vbox.addEventListener('click', e => {                          // dismiss: the message goes, focus to the bar's first link
    if (!e.target.closest('button[data-act="dismiss"]')) return;
    showMsg($('pp-msg'), ''); vbox.querySelector('a').focus();
  });
  const label = SID === 'ai' ? 'Start over from the AI\'s decisions' : 'Review again from this session';
  const drawAct = st => {
    const busy = st.live_review || st.lock || (st.jobs || []).some(j => j.status === 'queued' || j.status === 'running');
    $('pp-vact').innerHTML = busy ? '<span class="pp-vbusy">· A job for this run is running or waiting: see the current result.</span>' :   // as far from both buttons as the button it replaces (review 20 L1)
      '<button type="button" id="pp-vreview">' + esc(label) + '</button>';
    const b = $('pp-vreview'); if (!b) return;
    b.addEventListener('click', async () => {
      const m = $('pp-msg'), body = { from: SID };
      if (st.open) {
        if (!await confirmDlg('Start a new session?', abandonText(st.open, SID), 'Mark it abandoned and start', b)) return;
        body.discard_open = true;
      }
      try {
        const [c, r] = await api(API + '/review', body);
        if (c === 202) { location.assign(BASE + '?opening=' + encodeURIComponent(r.job.id)); return; }   // the person's click: to the run page
        showMsg(m, r.error || 'The app refused this', false, true);
      } catch (e) { showMsg(m, 'The app is not running. ' + START + ' Then try again.', false, true); }
    });
  };
  const vf = readBlock('pp-vfirst');
  if (vf && vf.run) drawAct(vf.run); else api(API).then(([s, st]) => { if (s === 200) drawAct(st); }).catch(() => {});
}
}

// ================================================================ the run page: the panel
// 15: drawn by the page's own call right after the panel's place and its first answer (Pdfrem.panel()); the evaluation
// strip, which sits after the "Ready to Ship?" card further down, by a second call right after its own place
// (Pdfrem.strip()). This script itself is loaded in the head, so neither call waits for the network.
function startPanel() {
const box = $('pdfrem-panel'); if (!box) return;
const RUN = box.dataset.run, API = '/api/run/' + encRun(RUN);
const q = new URLSearchParams(location.search);

// The page opens the review page by itself only right after the person's own Review again: within 30 s of the click and
// while they have not pressed a key or a pointer since. Otherwise it says the page is ready and shows the link. A new
// result never replaces a report on screen by itself: "New result ready" is announced and a button loads it. The one page
// that loads a result by itself is the waiting page, for the run's very first one (firstResult).
let quiet = true, wantAt = 0, land = null, firstDone = q.get('landed') === '1';   // landed here for the result: never a second load
['keydown', 'pointerdown'].forEach(e => addEventListener(e, () => { quiet = false; if (land) land.moved = true; }, true));
// what the person's last action is waiting for: after=finish (the review page's Finish), after=ocr (Finish OCR review: this
// page was loaded after the verdict was written, so its report already has it)
let want = q.get('after') === 'finish' ? 'result' : q.get('after') === 'ocr' ? 'ocr' : q.get('opening') ? 'review' : null;
if (want === 'review') wantAt = Date.now();                    // Review again from a previous result's bar
let wantPart = '';                                            // #227: the part of the review page to open at (review/page.html ids)
const REPLACED = '#ocr-replaced';                             // its list of OCR words that the AI's readings replaced
const replacedLink = j => st.ocr && st.ocr.replaced ? '<a class="pp-btn" id="pp-open-replaced" href="' + esc(j.url + REPLACED) + '">See the replaced OCR words</a>' : '';
let st = null, setup = null, primed = false, offline = false, failing = false, timer = null, newResult = false;
const SHOWN = box.dataset.current || null;                     // the session whose result this page shows (set when served)
const WAITING = box.dataset.waiting === '1';                   // served before the first review (REVIEW=1): no result yet
let ocrSeen;                                                    // the OCR verdict's `recorded` when this page's report was read
const seen = {};                                                // per job: the last step and status announced

// #93 (Patrick's test of the app): the panel's first answer comes with the page (server.py panel_first): {run, setup}, so
// Run Actions and the evaluation strip are drawn in this same step, with no "Loading…"; every later update is asked for.
// Read once, then removed.
let first = readBlock('pp-first');
if (first && first.setup) setup = first.setup;
box.innerHTML = '<section class="pp" aria-labelledby="pp-h"><h2 id="pp-h" tabindex="-1">Run Actions</h2>' +
  '<div id="pp-msg" class="pp-msg" tabindex="-1" hidden></div><div id="pp-body">' + (first ? '' : '<p>Loading…</p>') + '</div>' +   // #203: a message shows under the heading, not after Session History
  '<div id="pp-live" class="pp-sr" role="status" aria-live="polite" aria-atomic="true"></div></section>' +
  '<dialog class="pp-dlg" id="pp-dlg" aria-labelledby="pp-dlg-h"></dialog>';
const live = t => { const l = $('pp-live'); l.textContent = ''; setTimeout(() => { l.textContent = t; }, 50); };
function msg(text, ok, focus) { showMsg($('pp-msg'), text, ok, focus); }

// ---------------------------------------------------------------- the view
const lost = j => j.status === 'interrupted' && j.interrupted && j.interrupted.state === 'done';
const ended = j => j.status === 'done' || j.status === 'stopped' || lost(j);   // U4: a designed stop ended as planned
const stepWords = j => j.step ? cap(j.step.words) : '';          // no "(2 of 6)": the total changes as a job goes on
const running = s => (s.jobs || []).some(j => j.status === 'running');
// a job's status line, in sentence case: what it is doing, or what came of it ("Done: session 5 applied (Kim, 21:04)")
function jobWords(j) {
  if (j.status === 'queued') return 'Queued' + (j.position ? ' (#' + j.position + ')' : '') + (j.waiting_for ? ': it starts when ' + j.waiting_for + ' ends' : '');   // as home.js
  if (j.status === 'running') {
    if (j.kind === 'ocr') return j.url ? 'Session open' : 'Opening the OCR Text Review page';
    if (j.kind === 'review' && !j.past_finish && !j.url && j.step) return stepWords(j) + '. This usually takes less than a minute.';   // review/prepared.py
    if (j.kind === 'review' && !j.past_finish) return j.url ? 'Session open' : 'Opening the review page';
    return 'Running' + (j.step ? ': ' + stepWords(j) : '');
  }
  if (j.status === 'needs-spend') return 'Waiting for a new estimate (the app restarted before the AI request)';
  const r = j.result || '';
  if (j.status === 'done' && j.kind === 'review' && / left open /.test(r)) return 'Stopped: ' + r;
  if (j.status === 'failed' || j.status === 'stopped' || (j.status === 'interrupted' && !lost(j))) return cap(r || j.status);
  if (lost(j)) return 'Done (the app lost track of the job): ' + r.replace(/^Ready\b/, 'ready');
  return /^(done|pinned|discarded|Ready)\b/.test(r) ? cap(r) : 'Done: ' + r;
}
const person = j => j.kind === 'review' || j.kind === 'ocr';    // a page open for a person: the work-order review, the OCR-only page
const spins = j => j.status === 'running' && !(person(j) && !j.past_finish && j.url);   // not while a person reviews
// above: the section heading the card stands under. A card whose heading would only repeat it ("Applying the Reviewed
// Decisions", then "Processing: Applying the Reviewed Decisions") has none (Patrick, 2026-12-26): the section heading (#pp-cur)
// names the card, and its status line takes focus in the heading's place.
function jobCard(j, above) {                                    // heading: the action (Title Case); outcome on the status line
  const cls = j.status === 'failed' || j.status === 'interrupted' ? ' pp-failed' : '';
  const head = tc(j.heading || j.action || j.title), at = 'id="jh-' + esc(j.id) + '" tabindex="-1"';
  const said = !!above && head.replace(/^Processing: /, '').toLowerCase() === above.toLowerCase();
  let h = '<article class="pp-job" id="job-' + esc(j.id) + '" aria-labelledby="' + (said ? 'pp-cur' : 'jh-' + esc(j.id)) + '">' +
    (said ? '' : '<h4 ' + at + '>' + esc(head) + '</h4>') +
    '<p' + (said ? ' ' + at : '') + '>' + (spins(j) ? '<span class="pp-spin" aria-hidden="true"></span>' : '') + '<span class="pp-state' + cls + '">' + esc(jobWords(j)) + '</span>' +
    (j.started ? ' <span class="pp-note">· started ' + esc(fmtClock(j.applying_since || j.started)) + '</span>' : '') + '</p>';
  const steps = (j.steps || []).filter(s => s.state === 'done' || j.status !== 'running');   // the step running now is in the status line only
  if (steps.length) h += '<ol class="pp-steps">' + steps.map(s => '<li>' +
    esc(cap(s.words)) + (s.state === 'done' ? ': done' + (s.time ? ', ' + esc(s.time) : '') : ': did not finish') + '</li>').join('') + '</ol>';
  if (j.kind === 'review' && j.status === 'running' && !j.past_finish && j.url)
    h += '<div class="pp-row"><a class="pp-btn pp-primary" id="pp-open" href="' + esc(j.url) + '">Open the review page</a>' + replacedLink(j) +
         '<button type="button" id="pp-stop" data-act="stop">' + (j.first ? 'Stop reviewing (your choices are saved)' : 'Stop reviewing (the session stays open)') + '</button></div>';
  if (j.kind === 'ocr' && j.status === 'running' && j.url)
    h += '<div class="pp-row"><a class="pp-btn pp-primary" id="pp-open" href="' + esc(j.url) + '">Open the OCR text review page</a>' + replacedLink(j) +
         '<button type="button" id="pp-stop" data-act="stop">Close without a verdict</button></div>';
  if (j.child_url) h += '<div class="pp-row"><a class="pp-btn pp-primary" href="' + esc(j.child_url) + '">Open the edited run</a></div>';
  if (j.reason) h += '<p><b>Why:</b> ' + esc(j.reason) + '</p>' + details(j);   // U4: the exit code and the log only folded
  return h + '</article>';
}

function details(j) {                                          // U4: codes and file names never in plain view
  const d = j.detail || {}; if (d.exit == null && !d.log) return '';
  return '<details class="pp-details"><summary>Details</summary><ul class="pp-note">' + (d.exit != null ? '<li>Exit code: ' + esc(d.exit) + '</li>' : '') +
    (d.log ? '<li>The job\'s full output: ' + esc(d.log) + '</li>' : '') + '</ul></details>';
}
function jobsBlock(s, noLast, above) {
  // running, waiting, and failed or interrupted ones not followed by a success: cards; every finished one, the last one
  // too: folded under "Previous Jobs". Nothing drops off. One-line places are sentence case.
  const all = (s.jobs || []).slice().reverse();                 // newest first
  const lastOk = all.findIndex(ended);
  const card = all.filter((j, i) => j.status === 'queued' || j.status === 'running' || j.status === 'needs-spend' ||
                                    ((j.status === 'failed' || (j.status === 'interrupted' && !lost(j))) && (lastOk < 0 || i < lastOk)) ||
                                    (j.status === 'stopped' && i === lastOk && !noLast));   // stopped for a person: the pending page's own card says it
  const previous = all.filter((j, i) => !card.includes(j) && !(noLast && i === lastOk));   // noLast (the estimate card, P12): the last job is not shown at all
  let h = card.filter(j => !(WAITING && j.past_finish && j.status === 'running')).map(j => jobCard(j, above)).join('');   // waitingBlock's one line says it
  if (previous.length) h += '<details id="pp-previous"><summary>Previous Jobs (' + previous.length + ')</summary><ul>' +
    previous.map(j => '<li>' + esc(cap(j.title)) + (j.reason ? ' <span class="pp-note">' + esc(j.reason) + '</span>' + details(j) : '') + '</li>').join('') + '</ul></details>';
  return h;
}

function setupBlock() {                                         // shown only when a tool is missing, as a warning
  if (!setup) return '';
  const miss = setup.filter(x => !x.ok), req = miss.filter(x => x.required);
  if (!miss.length) return '';
  const sum = req.length ? 'Setup: ' + req.length + ' required tool' + (req.length > 1 ? 's' : '') + ' missing' :
              miss.length ? 'Setup: ready (tools for untagged books missing: ' + miss.length + ')' : 'Setup: every tool ready';
  return '<details id="pp-setup" class="pp-warn"><summary>' + esc(tc(sum)) + '</summary><ul>' + setup.map(x => '<li>' + (x.ok ? 'Ready' : x.required ? 'Missing (required)' : 'Missing') +
    ': ' + esc(x.name) + ' · ' + esc(x.detail) + (x.fix ? '<br>Fix: <code>' + esc(x.fix) + '</code>' : '') + '</li>').join('') + '</ul></details>';
}

function actions(s) {
  const lr = s.live_review, active = (s.jobs || []).filter(j => j.status === 'queued' || j.status === 'running');
  if (lr || running(s)) return '';                               // its own card has Open / Stop, or says what is running
  if (s.lock) return '<p>' + esc(s.lock.words) + ' The buttons come back then.</p>' +   // who or what, since when (webapp/jobs.py lock_words)
    (['reopen', 'ocr review'].includes(s.lock.what) ? '<div class="pp-row"><button type="button" id="pp-stop-other" data-act="stop-other">Stop the other review</button></div>' : '');
  if (active.length) return '<p>A job for this run is waiting: ' + esc(active[0].title) + '. One job at a time per run.</p>';
  if (s.job_held) return refusalCard(s.job_held);                // a job that may still be running: every button below would be refused
  // #203: no Review again or Start over that the server would refuse: the original PDF is in the Trash and needed, or this
  // run can no longer be reviewed (the replay offer above says so); "Continue review" stays, an open session is the person's
  const noReview = !!(s.replay || (s.pdf_moved && s.pdf_moved.needed) || s.sessions_lost || s.damaged);   // 75b 4a: records lost or unreadable, said above
  let h = '<div class="pp-row">';
  // a session is "Session N"
  const from = s.open ? null : s.latest ? cap(sn(s.latest.id)) : s.legacy_review ? 'the review recorded before sessions were kept' : s.no_model ? 'the beginning' : 'the AI\'s decisions';
  const held = !!(s.damaged || s.sessions_lost);                 // 81a L1: an open session can't be continued, discarded or applied either: said above
  if (s.open && !held) h += '<button type="button" class="pp-primary" id="pp-review" data-act="review">' + esc('Continue review (' + cap(s.open.label) + ', open)') + '</button>';
  else if (!noReview) h += '<button type="button" id="pp-review" data-act="review">' + esc('Review again from ' + from) + '</button>';   // #203: the evaluation strip's button is the main one
  if (s.open && !held) h += '<button type="button" id="pp-discard" data-act="discard">' + esc('Discard ' + cap(s.open.label)) + '</button>';
  if ((s.latest || s.open) && !noReview) h +='<button type="button" id="pp-ai" data-act="review" data-from="ai">' + (s.no_model ? 'Start over from the beginning' : 'Start over from the AI\'s decisions') + '</button>';
  if (s.unapplied && !s.open && !held) h += '<button type="button" id="pp-apply" data-act="apply">' + esc('Apply ' + cap(sn(s.unapplied.id))) + '</button>' +   // #203: the words review.html uses
    (s.pending ? '' : '<span class="pp-note" id="pp-unapplied">' + esc(cap(s.unapplied.label)) + ' was finished and not applied.</span>');
  h += '</div>';
  if (s.ocr && s.ocr.needed)                                     // the OCR text verdict, on its own (no work-order session)
    h += '<div class="pp-row"><button type="button" id="pp-ocr" data-act="ocr">Review OCR text</button>' +
         '<span class="pp-note">OCR Text: ' + esc(tc(s.ocr.changed ? 'not reviewed' : s.ocr.left ? s.ocr.name || 'not completed' : s.ocr.verdict || 'not reviewed')) + (s.ocr.left && !s.ocr.changed ? '. ' + esc(s.ocr.left) + '.' : s.ocr.missing ? '. A chosen AI reading is not in this PDF: see "To-Do".' : s.ocr.changed ? '. This PDF holds text that the approval does not cover: see "To-Do".' : '') + '</span>' +
         (s.ocr.replaced ? '<button type="button" id="pp-ocr-replaced" data-act="ocr" data-part="' + REPLACED + '">See the replaced OCR words</button>' : '') + '</div>';      // #227: opens the same page, at the list
  if (!s.pinned && !noReview) h += '<p class="pp-note">"Review again" first checks this run again (free, a minute or more).</p>';
  return h;
}
// #203: Bring back sits with the copies it makes; offered when the run's own buttons are (no review page open, no lock, no job, not cleared)
function bringBlock(s) {
  if (s.cleared || s.live_review || s.lock || s.job_held || (s.jobs || []).some(j => j.status === 'queued' || j.status === 'running')) return '';
  // #203: nor when the run's remediated PDF is missing or was changed after the run made it (runs.start_bring_back refuses
  // both); a run with no recorded hash (disk_same null, made before 2026-11) keeps it
  if (s.manual && (s.manual.disk_missing || s.manual.disk_same === false)) return '';
  return '<div class="pp-row"><button type="button" id="pp-bring" data-act="bring-back">Bring back an edited PDF</button>' +
       '<span class="pp-note">A copy you changed in Acrobat, of the result or of the original, comes back as a new run for review (no AI call).</span></div>';
}

// The alt text the edit changed, before and after (runs.alt_changes): the review page lists only figures whose image or tag changed.
// Folded from 6 lines on. Pages where it isn't certain which figure changed come last, with all their alt texts.
function altChanges(a) {
  if (!a) return '';
  const q = v => v ? '“' + esc(v) + '”' : 'No alt text', all = vs => (vs || []).map(q).join(', ') || 'No figure', sp = v => v ? q(v) : 'None';
  const n = a.changed.length, li = a.changed.map(x => '<li>PDF ' + esc(x.page) + ('spoken_after' in x && x.before === x.after ? '' : ' · Before: ' + q(x.before) + ' · Now: ' + q(x.after)) +
    ('spoken_after' in x ? ' · Spoken text before: ' + sp(x.spoken_before) + ' · Spoken text now: ' + sp(x.spoken_after) : '') + '</li>').join('');
  const only = a.changed.filter(x => 'spoken_after' in x && x.before === x.after).length;      // another spoken text, the same alt text
  const head = (!only ? 'Alt text' : only === n ? 'Spoken text' : 'Alt text or spoken text') + ' changed on ' + n + (n === 1 ? ' figure' : ' figures');
  return (!n ? '' : n > 5 ? '<details id="pp-alt-changed"><summary>' + esc(tc(head)) + '</summary><ul>' + li + '</ul></details>' : '<p>' + head + ':</p><ul>' + li + '</ul>') +
    (!a.unpaired.length ? '' : '<p>Alt text changed on these pages, but it is not certain on which figure. Check every figure on them:</p><ul>' +
      a.unpaired.map(x => '<li>PDF ' + esc(x.page) + ' · Before: ' + all(x.before) + ' · Now: ' + all(x.after) + '</li>').join('') + '</ul>');
}
// a PDF edited by hand (handedit.py, docs/hand-edits.md): the run it was made from, and the runs made from edited copies of it
function handEditBlock(s) {
  const he = s.hand_edits; if (!he) return '';
  let h = '';
  if (he.parent) h += '<p>Made from an edited copy of run ' + esc(he.parent.shown || he.parent.label) + (he.parent.url ? ': <a href="' + esc(he.parent.url) + '">' + esc('Open run ' + (he.parent.shown || he.parent.label)) + '</a>' : ' (its folder is gone)') + '.</p>';
  h += altChanges(he.alt);
  if ((he.children || []).length)
    h += '<ul>' + he.children.map(c => '<li><b>' + esc(c.shown || c.label) + '</b> · ' + esc(c.state) +
      (c.base ? ' · edit of the ' + (c.base === 'original' ? 'original' : 'result') : '') + (c.by ? ' · ' + esc(c.by) : '') + (c.when ? ', ' + esc(fmtDay(c.when)) : '') + (c.note ? ' · “' + esc(c.note) + '”' : '') +
      (c.url ? ' · <a href="' + esc(c.url) + '">Open</a>' : '') +
      (c.state === 'not started' ? (s.cleared ? ' · this PDF\'s files were cleared, so it can\'t be started' : c.startable ? ' <button type="button" id="pp-start-' + esc(c.label) + '" data-act="bring-start" data-label="' + esc(c.label) + '">Start this copy</button>'
                                                : ' · brought back for the full pipeline (a paid AI call): start it in a terminal') : '') + '</li>').join('') + '</ul>';
  return h;
}
// The question for a PDF that doesn't look like a copy of this book, in the same dialog: its form is hidden while it is asked
function askDifferent(d, title, words) {
  return new Promise(ok => {
    const form = [...d.children], q = document.createElement('div');
    q.innerHTML = '<h2 id="pp-ask-h" tabindex="-1">' + esc(title) + '</h2><p>' + esc(words) + '</p>' +
      '<div><button type="button" value="anyway">Bring it back anyway</button><button type="button" class="pp-primary" value="stop">Cancel</button></div>';
    form.forEach(x => { x.hidden = true; }); d.appendChild(q); d.setAttribute('aria-labelledby', 'pp-ask-h');
    const esc1 = () => end(false);                                 // Escape is "Cancel"
    const end = v => { d.removeEventListener('cancel', esc1); q.remove(); form.forEach(x => { x.hidden = false; }); d.setAttribute('aria-labelledby', 'pp-dlg-h'); ok(v); };
    q.querySelector('button[value=anyway]').addEventListener('click', () => end(true));
    q.querySelector('button[value=stop]').addEventListener('click', () => end(false));
    d.addEventListener('cancel', esc1); $('pp-ask-h').focus();
  });
}
// Bring back an edited PDF: the edited file (chosen here and uploaded), a name (never prefilled) and what was changed. The
// upload and the request are sent from the dialog, so a refusal is shown in it, in the app's words; Escape or Cancel closes it
// (and stops an upload under way).
function bringDlg(s, opener) {
  return new Promise(res => {
    const d = $('pp-dlg');
    d.innerHTML = '<h2 id="pp-dlg-h">Bring Back an Edited PDF</h2>' +
      '<ol><li>Download this version with "Download the remediated PDF," or use the original PDF this run was made from.</li>' +
      '<li>Edit it in Acrobat. First turn off text recognition: Edit, then Edit settings, and uncheck "Recognize scanned text."</li>' +
      '<li>Choose the edited PDF here.</li></ol>' +
      '<p>It comes back as a new run that stops for review: no AI call, no cost. This run is not changed.</p>' +
      '<fieldset><legend>' + esc(tc('Made From')) + '</legend>' +
      '<label><input type="radio" name="pp-bring-base" value="output" checked> The remediated PDF</label><br>' +
      '<label><input type="radio" name="pp-bring-base" value="original"> The original PDF</label>' +
      '<p class="pp-note">An edited original gets the earlier decisions carried onto it by what they are about. Check them in the review.</p></fieldset>' +
      '<p><label for="pp-bring-file">Edited PDF</label><br><input type="file" id="pp-bring-file" accept="application/pdf,.pdf"></p>' +
      '<p><label for="pp-bring-by">Edited By</label><br><input type="text" id="pp-bring-by" autocomplete="name"></p>' +
      '<p><label for="pp-bring-note">What You Changed</label><br><textarea id="pp-bring-note" rows="2" maxlength="200"></textarea></p>' +
      '<p id="pp-bring-err" class="pp-warn-t" role="alert"></p><p id="pp-bring-now" class="pp-note" aria-hidden="true"></p><p id="pp-bring-live" class="pp-sr" role="status"></p>' +
      '<div><button type="button" class="pp-primary" value="yes">Bring back</button>' +
      '<button type="button" value="no">Cancel</button></div>';
    let xhr = null;
    const id = opener.id;
    // progress is not an error: its own line, spoken politely when the step changes and at each half, not at every percent
    const now = (t, say) => { $('pp-bring-now').textContent = t; if (say !== false) $('pp-bring-live').textContent = t; };
    const err = t => { now(''); $('pp-bring-err').textContent = t; };
    let half = 0;
    const done = v => { if (xhr) xhr.abort(); d.setAttribute('aria-labelledby', 'pp-dlg-h'); d.close(); ($(id) || opener).focus(); res(v); };
    const send = file => new Promise(ok => {                    // the PDF's own bytes; its name in a header (percent-encoded)
      xhr = new XMLHttpRequest();
      xhr.open('POST', API + '/upload');
      xhr.setRequestHeader('Content-Type', 'application/pdf');
      xhr.setRequestHeader('X-Pdfrem-Upload', '1');           // the app's own header, as "Upload a PDF" sends (server.py)
      xhr.setRequestHeader('X-File-Name', encodeURIComponent(file.name));
      xhr.upload.onprogress = ev => {
        if (!ev.lengthComputable) return;
        const p = Math.round(100 * ev.loaded / ev.total), h2 = Math.floor(p / 50);
        now('Uploading… ' + p + '%', h2 > half); half = h2;
      };
      xhr.onload = () => { let r = {}; try { r = JSON.parse(xhr.responseText || '{}'); } catch (e) {} ok([xhr.status, r]); };
      xhr.onerror = () => ok([0, { error: 'The app is not running. ' + START }]);
      xhr.onabort = () => ok([-1, {}]);
      xhr.send(file);
    });
    d.querySelector('button[value=no]').addEventListener('click', () => done(null));
    d.querySelector('button[value=yes]').addEventListener('click', async ev => {
      const base = (d.querySelector('input[name=pp-bring-base]:checked') || {}).value || 'output';
      const file = $('pp-bring-file').files[0], by = $('pp-bring-by').value.trim(), note = $('pp-bring-note').value.trim();
      if (!file) { err('Choose the edited PDF.'); $('pp-bring-file').focus(); return; }
      if (!by) { err('Enter your name in "Edited By."'); $('pp-bring-by').focus(); return; }
      if (!note) { err('Say what you changed in "What You Changed."'); $('pp-bring-note').focus(); return; }
      ev.target.disabled = true; half = 0; err(''); now('Uploading…');
      const [c, u] = await send(file); xhr = null;
      if (c === -1) return;                                        // cancelled
      if (c !== 200) { err(u.error || 'The PDF was not uploaded.'); ev.target.disabled = false; return; }
      now('Uploaded. Checking the pages…');
      const drop = () => { if (u.new) api(API + '/bring-back', { file: u.file, discard: true }).catch(() => {}); };   // not brought back: the upload is not kept
      try {
        const body = { file: u.file, by, note, base };
        let [c2, r] = await api(API + '/bring-back', body);
        if (c2 === 409 && r.needs === 'confirm') {                 // another book's PDF, most likely: nothing is made unless they say so
          now('');
          if (!d.open) return drop();
          if (!await askDifferent(d, r.title, r.error)) { drop(); return done(null); }
          now('Starting…');
          [c2, r] = await api(API + '/bring-back', Object.assign({ confirmed: true }, body));
        }
        if (c2 === 202) return done(r.job);
        drop(); err(r.error || 'The app refused this.'); ev.target.disabled = false;
      } catch (e) { err('The app is not running. ' + START); ev.target.disabled = false; }
    });
    d.oncancel = ev => { ev.preventDefault(); done(null); };
    d.showModal(); $('pp-bring-file').focus();
  });
}

// "Clean up space" (stage 3, review/prune.py): the button alone, shown only when a previous version's PDF can be removed;
// the explanation is in its dialog (Patrick, 2026-11-01)
const PRUNE_LINE = 'Deletes the PDF files of the previous versions you select to free up space. Their records and decisions stay in "Session History". The original AI-generated version is always kept.';
function pruneBlock(s) {
  if (!s.prune) return '';
  return '<div class="pp-row"><button type="button" id="pp-prune" data-act="prune">Clean up space</button></div>';
}
function removeLabel(n) { return n ? 'Remove ' + n + ' PDF' + (n === 1 ? '' : 's') : 'Remove PDFs'; }
function pruneDlg(p, opener) {                                    // a checkbox per version and a name (never prefilled); Escape or Cancel closes it
  return new Promise(res => {
    const d = $('pp-dlg');
    d.innerHTML = '<h2 id="pp-dlg-h">Clean Up Space</h2><p>' + esc(PRUNE_LINE) + '</p>' +
      '<fieldset class="pp-prune"><legend>Previous Versions</legend>' +
      p.versions.map((v, i) => '<label><input type="checkbox" id="pp-prune-' + i + '" value="' + i + '"> ' + esc(v.label) + ' · ' + esc(v.size) + '</label>').join('') +
      '</fieldset><p id="pp-prune-sel" class="pp-note" aria-live="polite">None selected.</p>' +
      '<p><label for="pp-prune-by">Removed By</label><br><input type="text" id="pp-prune-by" autocomplete="name"></p>' +
      '<p>This can\'t be undone.</p><p id="pp-prune-err" class="pp-warn-t" role="alert"></p><div><button type="button" class="pp-primary" value="yes" disabled>' + removeLabel(0) +
      '</button><button type="button" value="no">Cancel</button></div>';
    const id = opener.id, done = v => { d.close(); ($(id) || opener).focus(); res(v); };
    const picked = () => [...d.querySelectorAll('.pp-prune input:checked')].map(x => p.versions[Number(x.value)]);
    const yes = d.querySelector('button[value=yes]');
    d.querySelector('.pp-prune').addEventListener('change', () => {   // the count on the button; nothing goes unless selected
      const vs = picked(), mb = vs.reduce((a, v) => a + v.bytes, 0) / 1e6;
      yes.textContent = removeLabel(vs.length); yes.disabled = !vs.length;
      $('pp-prune-sel').textContent = vs.length ? vs.length + ' selected · ' + mb.toFixed(1) + ' MB' : 'None selected.';
    });
    d.querySelector('button[value=no]').addEventListener('click', () => done(null));
    yes.addEventListener('click', () => {
      const vs = picked(); if (!vs.length) return;
      const name = $('pp-prune-by').value.trim();
      if (!name) { $('pp-prune-err').textContent = 'Enter your name in "Removed By".'; $('pp-prune-by').focus(); return; }
      done({ by: name, chosen: vs.map(v => ({ id: v.id, sha256: v.sha256 })) });
    });
    d.oncancel = ev => { ev.preventDefault(); done(null); };
    d.showModal(); $('pp-prune-0').focus();
  });
}
// "Clear this PDF's files" (#45): only here, only once its gate is open (a shipped book whose record ZIP was downloaded);
// never prompted or suggested anywhere else. The dialog says what goes and what stays, and asks for a name and CLEAR.
function clearBlock(s) {
  if (!s.clear) return '';
  return '<div class="pp-row"><button type="button" id="pp-clear" data-act="clear">Clear this PDF\'s files</button></div>';
}
function clearDlg(c, opener) {
  return new Promise(res => {
    const d = $('pp-dlg');
    d.innerHTML = '<h2 id="pp-dlg-h">Clear This PDF\'s Files</h2>' + (c.resume ? '<p>Clearing stopped partway; this finishes it.</p>' : '') +
      '<p>Deletes the working files this PDF no longer needs now that it has shipped' + (c.shipment ? ' (Shipment ' + esc(c.shipment) + ')' : '') + ', to free up space:</p><ul>' +
      c.goes.map(g => '<li>' + esc(g.what) + ' · ' + esc(g.size) + '</li>').join('') + '</ul><p>Kept: every record (the decisions, the reviews, the evaluation, ' +
      'the reports), the shipped copy with its report, and the original PDF. Afterwards this PDF can\'t be reviewed or changed here; a new run of it can.</p>' +
      '<p><label for="pp-clear-by">Your Name</label><br><input type="text" id="pp-clear-by" autocomplete="name"></p>' +
      '<p><label for="pp-clear-ok">Type ' + esc(c.confirm) + ' to Confirm</label><br><input type="text" id="pp-clear-ok" autocomplete="off" spellcheck="false"></p>' +
      '<p>This can\'t be undone.</p><p id="pp-clear-err" class="pp-warn-t" role="alert"></p><div><button type="button" class="pp-primary" value="yes">Clear this PDF\'s files</button>' +
      '<button type="button" value="no">Cancel</button></div>';
    const id = opener.id, done = v => { d.close(); ($(id) || opener).focus(); res(v); };
    d.querySelector('button[value=no]').addEventListener('click', () => done(null));
    d.querySelector('button[value=yes]').addEventListener('click', () => {
      const by = $('pp-clear-by').value.trim(), ok = $('pp-clear-ok').value.trim();
      if (!by) { $('pp-clear-err').textContent = 'Enter your name in "Your Name".'; $('pp-clear-by').focus(); return; }
      if (ok !== c.confirm) { $('pp-clear-err').textContent = 'Type ' + c.confirm + ' to confirm.'; $('pp-clear-ok').focus(); return; }
      done({ by, confirm: ok });
    });
    d.oncancel = ev => { ev.preventDefault(); done(null); };
    d.showModal(); d.querySelector('button[value=no]').focus();
  });
}
function historyBlock(s) {
  const rows = (s.sessions || []).slice().sort((a, b) => Number(b.id) - Number(a.id));   // newest first
  let h = '<details id="pp-hist"><summary>Session History (' + rows.length + ')</summary>';
  if (!rows.length && (s.sessions_lost || s.damaged)) h += '<p class="pp-warn">' + esc(s.sessions_lost || 'No session record of this run can be read (see above).') + '</p>';
  else if (!rows.length) h += '<p>' + (s.legacy_review ?'Reviewed before sessions were kept: "Review again" records that review as Session 1.' : 'Never reviewed: the result was applied without review.') + '</p>';
  else h += '<div class="pp-tw" tabindex="0" role="region" aria-label="Session History Table"><table><caption>Review Sessions of This Run</caption><thead><tr>' +
    '<th scope="col">Session</th><th scope="col">Status</th><th scope="col">Reviewer</th><th scope="col">Date</th><th scope="col">Started From</th>' +
    '<th scope="col">Changes from the AI</th><th scope="col">Set in This Session</th><th scope="col">Notes</th><th scope="col">Result</th><th scope="col">Action</th></tr></thead><tbody>' +
    // a session's name and notes are a person's own text: escaped, never Title Cased
    // "Result": "Open", its name for a screen reader "Open the previous result (Session N)" (Patrick, 2026-11-11)
    rows.map(r => '<tr><th scope="row"><span class="pp-nw">' + esc(cap(r.label)) + (r.current ? ' (current)' : '') + '</span>' + (r.name ? '<span class="pp-name' + ([...r.name].length > 40 ? ' pp-long' : '') + '">' + esc(r.name) + '</span>' : '') + '</th><td>' + esc(r.status) + (r.summary_only ? ' (summary only)' : r.inferred ? ' (inferred)' : '') +
      '</td><td>' + esc(r.reviewer || 'not recorded') + '</td><td class="pp-nw">' + esc(r.date || r.started ? fmtDay(r.date || r.started) : 'not recorded') + '</td><td class="pp-nw">' + esc(/^session \d/.test(r.from_label) ? cap(r.from_label) : r.from_label) +
      '</td><td>' + esc(r.changes) + '</td><td>' + esc(r.since_start) + '</td><td>' +
      (r.notes ? '<button type="button" class="pp-link" id="pp-notes-' + esc(r.id) + '" data-act="notes" data-id="' + esc(r.id) + '">Notes</button>' : 'none') + '</td><td>' + (r.current ? 'this page' : r.result ? '<a class="pp-btn" href="' + esc(r.result) + '" aria-label="' + esc('Open the previous result (' + cap(r.label) + ')') + '">Open</a>' : 'none') + (r.pdf_removed ? '<span class="pp-note"> · PDF removed</span>' : '') +
      '</td><td>' + ((r.status === 'finished' || r.status === 'applied') && !s.live_review && !s.lock && !s.cleared && !s.job_held ? '<button type="button" id="pp-from-' + esc(r.id) + '" data-act="review" data-from="' + esc(r.id) + '">' + esc('Review again from ' + cap(r.label)) + '</button>' : '') +
      '</td></tr>').join('') + '</tbody></table></div>';
  if (s.ai_result) h += '<p class="pp-row"><a class="pp-btn" href="' + esc(s.ai_result) + '">Open the result applied without review</a> <span class="pp-note">(kept with the run)</span></p>';
  return h + '</details>';
}

// ---------------------------------------------------------------- the evaluation strip, right after "Ready to Ship?"
// (webapp/server.py with_strip() places its box; a page with no card gets it at the end of this panel). The card above it
// says each requirement, so the strip has no line per part (Patrick, 2026-11-01); it says the live status when it differs
// from the card the page shows (review 13 M1: cardShown), so the page never shows two answers without saying which is current.
// `card`: the page shows the scorecard (server.py with_strip marks the box), so the box says nothing of the results.
// blind QA #19: with both parts recorded for this version there is nothing left to complete
function evalLabel(m) { const p = (m.results || {}).parts || []; return p.length && p.every(x => x.done) ? 'View or update evaluation' : 'Complete evaluation'; }
function stripBlock(s, inPanel, card) {
  const m = s.manual; if (!m) return '';
  const hx = inPanel ? 'h3' : 'h2';                  // inside the panel's own h2 section: one level down (review 12 G2)
  // 11 (Patrick): the heading takes focus when the box's message is dismissed (tabindex="-1": no outline, report-page.css)
  let h = '<section class="pp pp-checks" aria-labelledby="pp-mc-h"><' + hx + ' id="pp-mc-h" tabindex="-1">Accessibility Evaluation <span class="q">(PAC 2026 &amp; Screen-Reader Test)</span></' + hx + '>' +
    '<div id="pp-mc-msg" class="pp-msg" tabindex="-1" hidden></div>';   // 11: the box's own message (renderStrip fills it from mcMsg)
  h += statusNowLine(m, cardShown(m));
  // #223 B3: the warning can be dismissed for this visit ("x", spoken "Dismiss this message"); it returns on reload
  // Nothing is wrong while an apply really runs (s.applying): a plain note, not the warning. Recording stays blocked either way
  if (m.making && s.applying) h += '<p class="pp-note" id="pp-mc-making">A new version is being made. Record results once it is ready.</p>';
  else if (m.refusal && warnGone !== m.refusal) h += '<p class="pp-warn-t dismissible" id="pp-mc-warn"><span class="warn-text">' + esc(m.refusal) + '</span>' +
    '<button type="button" class="warn-x" id="pp-mc-warn-x" aria-label="Dismiss this message" title="Dismiss this message"><span aria-hidden="true">×</span></button></p>';
  h += resultsBlock(m.results, card);
  if (!(st && st.cleared)) h += '<div class="pp-row"><a class="pp-btn pp-primary" id="pp-mc-open" href="checks">' + evalLabel(m) + '</a></div>';   // 11 (Patrick): always the main (filled) one
  h += dlForm(m.downloads, inPanel ? 'h4' : 'h3') + shipBlock(m.ship) + '</section>';   // 11 (Patrick): "Mark as shipped" under the downloads
  return h;
}
// review 13 M1: "Status now" compares the live status with the status the page itself shows: the "Status:" line of the
// "Ready to Ship?" card on screen (drawn from release/ as it is now when webapp/pages.py rebuilt the page; the stored one
// on a stored review.html; the one from before a "Mark as shipped" until the page is reloaded). The record's stored
// status (card_status) only when the page has no card.
function cardShown(m) {
  const el = document.querySelector('section.ship p.st');
  if (el) return el.textContent.replace(/\s+/g, ' ').replace(/^ ?Status: /, '').trim();
  if (document.readyState === 'loading') return null;   // inline strip() runs before <section class="ship"> is parsed; DOMContentLoaded redraws
  return (m.card_status || '') + (m.card_newer ? ' · ' + m.card_newer : '');
}
function statusNowLine(m, card) {
  const now = (m.status || '') + (m.newer ? ' · ' + m.newer : '');
  if (!m.status || card === null || now === card) return '';
  return '<p><b>Status now:</b> ' + esc(now) + ' <span class="pp-note">(the report on this page was written before this)</span></p>';
}
// Nothing with the scorecard on the page, which has the results. Without it (a report made before the scorecard, whose
// section the server drops; 11, Patrick): one line per part, as the report words it ("Completed by Kim on November 1, 2026",
// or "Not completed for this version"), "View full results" beside each, in the notes box, then the shipments, on one line,
// or a short list when there are more than two
function resultsBlock(r, card) {
  if (!r || card) return '';
  let h = '<div class="pp-mc-res">' + r.parts.map(p => '<p><b>' + esc(p.name) + ':</b> ' + esc(p.words) +
    (p.full != null ? ' <button type="button" class="pp-link" id="pp-mc-full-' + esc(p.key) + '" data-full="' + esc(p.key) + '">View full results' +
      (p.for ? '<span class="vh"> ' + esc(p.for) + '</span>' : '') + '</button>' : '') + '</p>').join('');   // review 13 L1: its part, for a list of buttons
  const s = r.ships || [];
  if (s.length && s.length < 3) h += '<p><b>Shipments:</b> ' + s.map(esc).join('; ') + '</p>';
  else if (s.length) h += '<p><b>Shipments:</b></p><ul>' + s.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>';
  return h + '</div>';
}
let mcMsg = null;                                                 // 11: the box's message, {text, ok}, kept when the box is redrawn
function boxMsg(text, ok, focus) {
  mcMsg = text ? { text: text, ok: !!ok } : null;
  const m = $('pp-mc-msg'); if (m) showMsg(m, text, ok, focus); else if (text) msg(text, ok, focus);   // no box: Run Actions' line
}
// "Mark as shipped" (stage 4): offered only when the gate is open (webapp/manualpage.py ship_gate: current Ready, the file
// unchanged, this file not already shipped); otherwise the one line that says why
function shipBlock(sp) {
  if (!sp) return '';
  if (sp.ok) return '<div class="pp-row pp-ship-row"><button type="button" id="pp-ship" data-ship="1">Mark as shipped</button>' +
    '<span class="pp-note">Records that this version was reviewed and shipped.</span></div>' + withdrawRow(sp);
  return (sp.why ? '<p class="pp-note pp-ship-why">' + esc(sp.why) + '</p>' : '') + withdrawRow(sp);
}
function withdrawRow(sp) {                                        // the newest shipment not withdrawn yet
  return sp.shipped ? '<div class="pp-row pp-ship-row"><button type="button" id="pp-withdraw" data-withdraw="1">Withdraw this shipment</button>' +
    '<span class="pp-note">Shipment ' + esc(sp.shipped.n) + ', shipped on ' + esc(sp.shipped.day) + '.</span></div>' : '';
}
function withdrawDlg(x, opener) {                                 // a name and a reason, both required; Escape or Cancel closes it
  return new Promise(res => {
    const d = $('pp-dlg');
    d.innerHTML = '<h2 id="pp-dlg-h">Withdraw Shipment ' + esc(x.n) + '</h2>' +
      '<p>The shipped file stays on record and is marked withdrawn. This book can be shipped again afterward.</p>' +
      '<p><label for="pp-wd-by">Withdrawn By</label><br><input type="text" id="pp-wd-by" maxlength="80" autocomplete="name" aria-required="true" aria-describedby="pp-wd-err"></p>' +
      '<p><label for="pp-wd-why">Reason</label><br><textarea id="pp-wd-why" rows="3" maxlength="1000" aria-required="true" aria-describedby="pp-wd-err"></textarea></p>' +
      '<p id="pp-wd-err" class="pp-warn-t" role="alert"></p><div><button type="button" class="pp-primary" value="yes">Withdraw this shipment</button>' +
      '<button type="button" value="no">Cancel</button></div>';
    const id = opener.id, done = v => { d.close(); ($(id) || opener).focus(); res(v); };
    d.querySelector('button[value=no]').addEventListener('click', () => done(null));
    d.querySelector('button[value=yes]').addEventListener('click', () => {
      const by = $('pp-wd-by'), why = $('pp-wd-why'), miss = !by.value.trim() ? by : !why.value.trim() ? why : null;
      if (miss) { $('pp-wd-err').textContent = miss === by ? 'Enter your name in "Withdrawn By."' : 'Say why in "Reason."'; miss.focus(); return; }
      done({ n: x.n, by: by.value.trim(), reason: why.value.trim() });
    });
    d.oncancel = ev => { ev.preventDefault(); done(null); };
    d.showModal(); $('pp-wd-by').focus();
  });
}
async function withdrawNow(b) {
  const x = st.manual && st.manual.ship && st.manual.ship.shipped; if (!x) return;
  const v = await withdrawDlg(x, b); if (!v) return;
  try {
    const [c, r] = await api(API + '/withdraw', v);
    if (c !== 200) return boxMsg(r.error || 'The shipment was not withdrawn.', false, true);
    boxMsg('Shipment ' + r.withdrawn.n + ' is withdrawn.', true, true);
    return poll(true);
  } catch (e) { return boxMsg('The app is not running. ' + START, false, true); }
}
function shipDlg(sp, opener) {                                    // a name (never prefilled) and a note; Escape or Cancel closes it
  return new Promise(res => {
    const d = $('pp-dlg'), n = sp.issues || 0;
    d.innerHTML = '<h2 id="pp-dlg-h">Mark as Shipped</h2><p>Records that this version was reviewed and shipped.' +
      (n ? ' ' + n + ' issue' + (n === 1 ? ' was' : 's were') + ' noted in the evaluation; ' + (n === 1 ? 'it is' : 'they are') + ' kept with the shipped copy.' : '') + '</p>' +
      '<p><label for="pp-ship-by">Shipped By</label><br><input type="text" id="pp-ship-by" autocomplete="name"></p>' +
      '<p><label for="pp-ship-note">Note <span class="pp-note">(optional)</span></label><br><textarea id="pp-ship-note" rows="2"></textarea></p>' +
      '<p id="pp-ship-err" class="pp-warn-t" role="alert"></p><div><button type="button" class="pp-primary" value="yes">Mark as shipped</button>' +
      '<button type="button" value="no">Cancel</button></div>';
    const id = opener.id, done = v => { d.close(); ($(id) || opener).focus(); res(v); };
    d.querySelector('button[value=no]').addEventListener('click', () => done(null));
    d.querySelector('button[value=yes]').addEventListener('click', () => {
      const name = $('pp-ship-by').value.trim();
      if (!name) { $('pp-ship-err').textContent = 'Enter your name in "Shipped By".'; $('pp-ship-by').focus(); return; }
      done({ by: name, note: $('pp-ship-note').value.trim() });
    });
    d.oncancel = ev => { ev.preventDefault(); done(null); };
    d.showModal(); d.querySelector('button[value=no]').focus();
  });
}
async function shipNow(b) {
  const sp = st.manual && st.manual.ship; if (!sp || !sp.ok) return;
  const v = await shipDlg(sp, b); if (!v) return;
  try {
    const [c, r] = await api(API + '/ship', { by: v.by, note: v.note, shown_sha256: sp.sha });
    if (c !== 200) return boxMsg(r.error || 'It was not marked as shipped.', false, true);   // 11 (Patrick): in the box, not Run Actions
    boxMsg('Marked as shipped: Shipment ' + r.shipped.n + '.', true, true);
    return poll(true);
  } catch (e) { return boxMsg('The app is not running. ' + START, false, true); }
}
// "Available Downloads" (stage 3), as on the evaluation page (webapp/manualpage.py downloads_form): the heading holding the
// select's label, the select, the line saying how the chosen version's files are marked (never a file name), then the two
// buttons in a row. A GET form to download?v=…&what=pdf|record: any version, ready or not. A shipped version has no line:
// it is hidden and the select is not described by it (the line above the downloads and the label already say it was shipped)
function dlForm(dd, hx) {
  const vs = (dd && dd.versions) || []; if (!vs.length) return '';
  const m = vs[0].marked;
  return '<form class="pp-dl" method="get" action="download"><' + hx + ' id="pp-dl-h">' + '<label for="pp-dlv">Available Downloads</label></' + hx + '>' +
    '<select id="pp-dlv" name="v"' + (m ? ' aria-describedby="pp-dl-marked"' : '') + '>' +
    vs.map(x => '<option value="' + esc(x.id) + '" data-marked="' + esc(x.marked) + '">' + esc(x.label) + '</option>').join('') + '</select>' +
    '<p id="pp-dl-marked" class="pp-note"' + (m ? '' : ' hidden') + '>' + esc(m) + '</p>' +
    '<div class="pp-row"><button type="submit" name="what" value="pdf">Download the remediated PDF</button>' +
    '<button type="submit" name="what" value="record">Download the record (ZIP)</button></div></form>';
}
function renderStrip(s) {
  let sb = $('pdfrem-checks');
  if (!sb && box.dataset.strip === 'card') return;               // its place, after the card, is not read yet: Pdfrem.strip() draws it
  if (!sb) { sb = document.createElement('div'); sb.id = 'pdfrem-checks'; sb.dataset.inPanel = '1'; box.querySelector('section.pp').appendChild(sb); }   // no card: in the panel
  const sel = $('pp-dlv'), chosen = sel ? sel.value : null;      // the picker keeps its choice when the strip is redrawn
  const h = stripBlock(s, sb.dataset.inPanel === '1', sb.dataset.scorecard === '1'), keep = document.activeElement && sb.contains(document.activeElement) ? document.activeElement.id : null;
  if (sb.dataset.h !== h) {
    sb.innerHTML = h; sb.dataset.h = h;
    if (mcMsg) showMsg($('pp-mc-msg'), mcMsg.text, mcMsg.ok, false);   // 11: the message stays when the box is redrawn
    const ns = $('pp-dlv');
    if (ns && chosen && [...ns.options].some(o => o.value === chosen)) { ns.value = chosen; dlMarked(ns); }
    if (keep && $(keep)) $(keep).focus();
  }
  if (!sb.dataset.shipWired) { sb.dataset.shipWired = '1'; sb.addEventListener('click', e => {
    const b = e.target.closest('button[data-ship]'); if (b) shipNow(b);
    const w = e.target.closest('button[data-withdraw]'); if (w) withdrawNow(w);
    if (e.target.closest('#pp-mc-msg button[data-act="dismiss"]')) {   // 11: as Run Actions' message: it goes, focus to the heading
      e.stopPropagation(); boxMsg(''); $('pp-mc-h').focus(); return;    // (inside the panel, its own handler would take Run Actions')
    }
    const fr = e.target.closest('button[data-full]');
    if (fr) {                                                        // 11: a part's full results, read-only, in the notes box
      const p = ((st.manual && st.manual.results) || { parts: [] }).parts.find(x => x.key === fr.dataset.full);
      if (p && p.full != null) notesBox(p.name + ': Full Results', p.full, fr, 'mc-' + p.key, true);
    }
    if (e.target.closest('#pp-mc-warn-x')) {                       // #223 B3: hidden for this visit; focus to "Complete evaluation"
      const p = $('pp-mc-warn'); warnGone = p.querySelector('.warn-text').textContent; p.hidden = true;
      ($('pp-mc-open') || $('pp-mc-h')).focus();
    }
  }); }
  const dl = $('pp-dlv');
  if (dl && !dl.dataset.wired) { dl.dataset.wired = '1'; dl.addEventListener('change', () => dlMarked(dl)); }
  appSteps();                                                    // #223 B5: "Complete evaluation" and the record button live here
}
// The report's cards that a recorded result or a shipment changes ("Ready to Ship?", "To-Do" and the scorecard), kept in
// step with the box without a reload: when the live results are not the ones the page was drawn with (recorded in another
// tab, "Mark as shipped"), the page is read again and only these cards are swapped, so filters, open sections and the
// place on the page stay. Never for a newer version's report: "Show the new result" loads that one. A report made before the
// scorecard has no PdfremCard: its box shows the results itself (resultsBlock)
const CARDS = ['ship-h', 'iss-h', 'mc-h'];
let drawn, syncing = false, tries = 0;                            // drawn: the results the page's cards show
const cardOf = (d, id) => d.querySelector('main section[aria-labelledby="' + id + '"]');
const focusables = el => [...el.querySelectorAll('a[href], button:not([hidden]), summary')];
function swapCard(old, neu) {                                     // its open folds and areas stay open, and focus stays in it
  const names = el => [...el.querySelectorAll('details > summary, button.sc-name')];
  const nameOf = x => x.matches('summary') && x.parentElement.id || x.textContent;   // the card's own fold by its id: its words change with the result
  const isOpen = x => x.matches('summary') ? x.parentElement.open : x.getAttribute('aria-expanded') === 'true';
  const open = names(old).filter(isOpen).map(nameOf);
  const at = document.activeElement, had = old.contains(at), i = had ? focusables(old).indexOf(at) : -1, said = had ? nameOf(at) : '';
  old.replaceWith(neu); window.PdfremCard(neu);
  names(neu).forEach(x => { if (open.includes(nameOf(x)) && !isOpen(x)) { if (x.matches('summary')) x.parentElement.open = true; else x.click(); } });
  if (!had) return;
  const to = focusables(neu), same = to[i] && nameOf(to[i]) === said ? to[i] : to.find(x => nameOf(x) === said), hd = neu.querySelector('h2');
  if (!same) hd.tabIndex = -1;
  (same || hd).focus({ preventScroll: true });
}
async function syncCards(s) {
  if (!s.manual || WAITING) return;
  const now = JSON.stringify(s.manual.results || null), sb = $('pdfrem-checks');
  if (drawn === undefined) drawn = now;
  if (now === drawn || syncing || !window.PdfremCard || !sb || sb.dataset.inPanel) return;
  syncing = true;
  try {
    const r = await fetch(location.pathname, { cache: 'no-store' }); if (!r.ok) return;
    const d = new DOMParser().parseFromString(await r.text(), 'text/html'), p = d.getElementById('pdfrem-panel');
    drawn = now;
    if (!p || (p.dataset.current || null) !== SHOWN) return;
    let after = null;
    CARDS.forEach(id => {
      const old = cardOf(document, id), neu = cardOf(d, id);
      if (neu) document.adoptNode(neu);
      if (old && neu) swapCard(old, neu);
      else if (neu && after) { after.after(neu); window.PdfremCard(neu); }
      else if (old && (id !== 'mc-h' || !s.manual.results)) old.remove();
      after = cardOf(document, id) || after;
    });
    if (cardOf(document, 'mc-h')) sb.dataset.scorecard = '1'; else delete sb.dataset.scorecard;
    // read while the result was still being written: once more at the next poll, a few times at most
    if (statusNowLine(st.manual, cardShown(st.manual)) && tries++ < 3) drawn = null; else tries = 0;
    renderStrip(st);
    if (!mcMsg) live('The evaluation on this page was updated.');
  } catch (e) {}                                                  // no answer: the next poll says so, and tries again
  finally { syncing = false; }
}
function dlMarked(sel) {                                         // the line under the picker for the chosen version, or none
  const p = $('pp-dl-marked'), m = sel.selectedOptions[0].dataset.marked;
  p.textContent = m; p.hidden = !m;
  if (m) sel.setAttribute('aria-describedby', p.id); else sel.removeAttribute('aria-describedby');
}

// A run stopped for its first review (REVIEW=1): "Open the review page"; "Finish review" then applies at once (D3: run_api.sh's
// second call); once applied, the page loads its first result (firstResult), or offers it when something here is in use
// the AI's check of a hand edit (#100, docs/hand-edits.md): drafts of the new figures' alt text and a reading of the changed text, reading order and tables, as
// suggestions the review page shows; a free estimate first, then its own Spend. Never sent on its own.
function aiCheckBlock(s) {
  const c = s.ai_check; if (!c) return '';
  let h = '<h3>' + esc(tc('Draft with the AI')) + '</h3>';
  const again = !c.done || c.done.retry;                         // a check that gave no draft may be asked for again
  if (c.done) h += '<p>' + esc(c.done.outcome === 'done' ? 'Done: ' : 'It did not give a draft: ') + esc(c.done.words) + (c.done.cost_usd ? ' ($' + Number(c.done.cost_usd).toFixed(3) + ')' : '') +
    (c.done.outcome === 'done' ? '. The review page shows each suggestion on its card.' : '. You can ask again.') + '</p>';
  if (!c.done) h += '<p>One small AI request can draft alt text for the figures the edit touched and say how each changed page, reading order and table reads. The answers are suggestions: you approve or change each one in the review.</p>';
  const e = c.estimate;
  if (e && again) h += '<p>' + esc(tc('Max Estimated Cost')) + ': $' + Number(e.ceiling_usd).toFixed(2) + ' (' + esc((e.figures || 0) + ' figure' + (e.figures === 1 ? '' : 's') + ', ' + (e.text_pages || 0) + ' changed page' + (e.text_pages === 1 ? '' : 's')
    + (e.order_pages ? ', ' + e.order_pages + ' reading-order page' + (e.order_pages === 1 ? '' : 's') : '') + (e.tables ? ', ' + e.tables + ' table' + (e.tables === 1 ? '' : 's') : '')) + ')' +
    (e.note ? ' ' + esc(e.note) : '') + '</p>' + (e.blocked ? '<p class="pp-note">' + esc(e.blocked) + '</p>' : '');
  h += '<div class="pp-row">';
  if (again) h += '<button type="button" id="pp-ai-est" data-act="ai-estimate">' + (e ? 'Get a new estimate' : 'Get an estimate') + '</button>';
  if (e && again && !e.blocked) h += '<button type="button" id="pp-ai-spend" data-act="ai-check" data-fp="' + esc(e.fingerprint) + '">' + esc('Draft with the AI (up to $' + Number(e.ceiling_usd).toFixed(2) + ')') + '</button>';
  return h + '</div>' + askBlock(c);
}
// Ask the AI for More (#179): after a finished check, requests for particular figures and pages. The picks live in askDraft (not the DOM), so the
// page's refresh never loses a hint; Spend shows only while the picks are exactly the ones the estimate on disk was made for.
let askDraft = {}, askCur = null;
const HINT_MAX = 300;
function oneLine(t, n) {
  t = String(t || '').replace(/[\x00-\x1f\x7f\s]+/g, ' ').trim();
  return t.length <= n ? t : t.slice(0, n - 1).trimEnd() + '…';
}
function askList(c) {
  const a = c && c.asks, out = []; if (!a) return out;
  for (const f of a.figures) {
    const d = askDraft['f:' + f.target] || {}, ch = d.choice !== undefined ? d.choice : (f.ticked ? 'alt' : 'none');
    if (ch === 'none') continue;
    const h = oneLine(d.hint, HINT_MAX); out.push(Object.assign({ kind: ch, target: f.target }, h ? { hint: h } : {}));
  }
  for (const g of a.pages) { const d = askDraft['p:' + g.page]; if (d !== undefined ? d : g.ticked) out.push({ kind: 'reread', target: g.page }); }
  return out;
}
const askKey = l => JSON.stringify(l.map(x => [x.kind, x.target, x.hint || '']));
function askSync() {                                              // the buttons follow the picks, without redrawing the form
  const c = askCur, l = askList(c), e = c && c.asks && c.asks.estimate;
  const est = $('pp-ask-est'), sp = $('pp-ask-spend');
  if (est) est.disabled = !l.length;
  if (sp) sp.hidden = !(e && !e.blocked && l.length && askKey(l) === askKey(e.asks));
  if ($('pp-ask-note')) $('pp-ask-note').textContent = askNote(c, l);
}
// #203: why "Ask the AI" isn't there, or why the estimate button is off
function askNote(c, l) {
  const e = c && c.asks && c.asks.estimate;
  if (!l.length) return 'Pick a figure or a page first.';
  if (e && e.blocked) return '';                                  // its own line says why
  if (!e || askKey(l) !== askKey(e.asks || [])) return 'Get an estimate for these picks; then "Ask the AI" appears.';
  return '';
}
document.addEventListener('input', e => {
  const t = e.target; if (!t || !t.classList || !t.classList.contains('pp-ask')) return;
  const k = t.dataset.k;
  if (k === 'choice' || k === 'hint') { const d = askDraft['f:' + t.dataset.t] = askDraft['f:' + t.dataset.t] || {}; d[k] = t.value; }
  else if (k === 'page') askDraft['p:' + t.dataset.t] = t.checked;
  askSync();
});
function askBlock(c) {
  askCur = c; const a = c.asks; if (!a || !c.done || c.done.outcome !== 'done') return '';
  const kinds = [['none', 'Nothing'], ['alt', 'Alt Text'], ['alt_long', 'Alt Text and Long Description']];
  let h = '<h3>' + esc(tc('Ask the AI for More')) + '</h3><p>Pick what the AI should do for a figure or page, with a hint in your own words if it helps (for example "placeholder for a map of Oʻahu" or "under 20 words"). Only what you pick is sent, and the answers are added to the ones above.</p>';
  if (a.unanswered && a.unanswered.length) h += '<p class="pp-note">Not answered by the AI last time: ' + a.unanswered.map(u => esc((u.kind === 'reread' ? 'PDF ' + u.target : 'figure ' + u.target) + ' (' + u.why + ')')).join('; ') + '.</p>';
  const state = f => f.state === 'drafted' ? 'the AI drafted alt text' + (f.asked ? ' (after your request)' : '') : f.state === 'decoration' ? 'the AI called it decoration' : 'no draft' + (f.why ? ': ' + f.why : '');
  a.figures.forEach((f, i) => {
    const d = askDraft['f:' + f.target] || {}, ch = d.choice !== undefined ? d.choice : (f.ticked ? 'alt' : 'none');
    h += '<div class="pp-row pp-askrow"><label for="pp-ask-c' + i + '">' + esc('Figure on PDF ' + f.page + ' (' + (f.edit === 'lost_tag' ? 'lost its tag' : 'new image') + '; ' + state(f) + ')') + '</label>' +
      '<select id="pp-ask-c' + i + '" class="pp-ask" data-k="choice" data-t="' + esc(f.target) + '">' + kinds.map(k => '<option value="' + k[0] + '"' + (k[0] === ch ? ' selected' : '') + '>' + esc(k[1]) + '</option>').join('') + '</select>' +
      '<input type="text" class="pp-ask" data-k="hint" data-t="' + esc(f.target) + '" maxlength="' + HINT_MAX + '" value="' + esc(d.hint || '') + '" placeholder="Hint (optional)" aria-label="' + esc('Hint for the figure on PDF ' + f.page) + '"></div>';
  });
  a.pages.forEach((g, i) => {
    const d = askDraft['p:' + g.page], on = d !== undefined ? d : g.ticked;
    h += '<div class="pp-row pp-askrow"><label><input type="checkbox" class="pp-ask" data-k="page" data-t="' + g.page + '"' + (on ? ' checked' : '') + '> ' +
      esc('Read again: PDF ' + g.page + (g.verdict ? ' (the AI said ' + g.verdict + ')' : '')) + '</label></div>';
  });
  const e = a.estimate;
  if (e) h += '<p>' + esc(tc('Max Estimated Cost')) + ': $' + Number(e.ceiling_usd).toFixed(2) + ' (' + esc((e.asks || []).length + ' request' + ((e.asks || []).length === 1 ? '' : 's')) + ')' +
    (e.note ? ' ' + esc(e.note) : '') + '</p>' + (e.blocked ? '<p class="pp-note">' + esc(e.blocked) + '</p>' : '');
  const l = askList(c), same = e && !e.blocked && l.length && askKey(l) === askKey(e.asks || []);
  h += '<div class="pp-row"><button type="button" id="pp-ask-est" data-act="ai-ask-estimate"' + (l.length ? '' : ' disabled') + '>' + (e ? 'Get a new estimate' : 'Get an estimate') + '</button>';
  if (e && !e.blocked) h += '<button type="button" id="pp-ask-spend" data-act="ai-ask"' + (same ? '' : ' hidden') + ' data-fp="' + esc(e.fingerprint) + '">' + esc('Ask the AI (up to $' + Number(e.ceiling_usd).toFixed(2) + ')') + '</button>';
  return h + '</div><p class="pp-note" id="pp-ask-note">' + esc(askNote(c, l)) + '</p>';
}
// The review's decisions its last check did not accept, which the apply leaves out: said here because the review page closes
// at once after Finish; the new report then lists them itself
const droppedWords = (s, list) => list.length + (list.length === 1 ? ' decision was not accepted by the check, so it is' : ' decisions were not accepted by the check, so they are') + ' not applied' +
  (s.no_model ? '' : ' (the AI\'s value is not used either)') + ': ' + list.map(d => d.where + (d.why ? ' (' + d.why + ')' : '')).join('; ') + '. To keep a value, change or approve it in the next review.';
const droppedLine = (s, list) => list && list.length ? '<p class="pp-warn-t" id="pp-dropped">' + esc(droppedWords(s, list)) + '</p>' : '';
function waitingBlock(s) {
  const w = s.waiting, active = (s.jobs || []).filter(j => j.status === 'queued' || j.status === 'running');
  if (!w && running(s)) return '';                               // the record is written; its report and checks are still being made
  if (!w) return '<p><b>Result Ready:</b> ' + (s.current && s.current.id === 'ai' ? 'The AI\'s decisions are applied (without a review).' : 'Session 1 is applied.') +
    ' The report and the remediated PDF are ready.</p>' +
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-show" data-act="reload">Show the result</button></div>';
  const who = 'Review finished (' + esc(w.reviewer || 'reviewer not recorded') + (w.date ? ', ' + esc(fmtDay(w.date)) : '') + '). ', left = droppedLine(s, w.dropped);
  // D3: "Finish review" starts the apply; the dispatcher makes it within a second or two, while the review page's job closes
  const starting = '<p><span class="pp-spin" aria-hidden="true"></span>' + who + 'Applying the reviewed decisions.</p>' + left;
  if (s.live_review) return s.live_review.past_finish ? starting : '';   // its own card has Open / Stop
  if (running(s)) return w.reviewed ? left : '';                 // the job's card says it, with the one spinner (U5)
  if (active.length) return active[0].kind === 'apply' ?
    '<p>The reviewed decisions are applied when ' + esc(active[0].waiting_for || 'the runs before it') + ' end' + (active[0].waiting_for ? 's' : '') + '.</p>' + left :
    '<p>A job for this run is waiting: ' + esc(active[0].title) + '.</p>';
  if (s.job_held) return (w.reviewed ? left + '<p>' + who + '</p>' : '') + refusalCard(s.job_held);   // a job that may still be running: every step below would be refused
  if (!w.reviewed && s.held) return heldBlock(s.held);           // #151: some AI suggestions are missing: no review yet
  if (!w.reviewed) return aiCheckBlock(s) + (s.ai_check ? '<h3>Review</h3>' : '') +      // #203: a hand edit's optional AI draft comes before its review
    '<p>' + (s.no_model ? 'The edited PDF is waiting for your review.' : 'The AI\'s decisions are waiting for your review.') + ' Nothing has been applied yet.</p>' +   // #203
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-review" data-act="review">Open the review page</button></div>';
  if (w.auto && w.auto.state === 'starting') return starting;
  if (w.auto && (w.auto.state === 'refused' || w.auto.state === 'failed'))   // never the spinner after a failed apply (review 10 M1)
    return '<div class="pp-fail"><h4>' + (w.auto.state === 'failed' ? 'Stopped: The Apply Didn\'t Finish' : 'Stopped: The Apply Couldn\'t Start') + '</h4><p>' +
      who + esc(w.auto.why || '') + '</p>' +
      '<div class="pp-row"><button type="button" class="pp-primary" id="pp-apply" data-act="apply">Try again</button></div></div>' + left;
  return left + '<p>' + who + 'Nothing has been applied yet: this review was finished before "Finish review" applied it by itself.</p>' +   // an older review
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-apply" data-act="apply">Apply the reviewed decisions</button></div>';
}

// #151: a run held at its review stop because some AI suggestions are missing. Every sentence comes from webapp/runs.py
// (held_view); the page only escapes it. "Ask the AI again" is described by its cost line; a tool's own words only under
// "Details".
function heldBlock(h) {
  const r = h.retry;
  return '<p>' + esc(h.intro) + '</p>' +
    h.parts.map((p, i) => '<h4>' + esc(p.heading) + '</h4><p>' + esc(p.text) + '</p>' +
      (p.detail ? '<details id="pp-held-d' + i + '"><summary>Details</summary><p class="pp-note">' + esc(p.detail) + '</p></details>' : '')).join('') +
    (h.failure ? failureCard(Object.assign({}, h.failure, { next: [] })) : '') +
    (h.restarted ? '<p>' + esc(h.restarted) + '</p>' : '') +
    (r ? '<p id="pp-retry-cost">' + esc(r.cost) + '</p>' + (r.note ? '<p>' + esc(r.note) + '</p>' : '') +
      (r.held_back_words ? '<p class="pp-warn-t" id="pp-retry-held-back">' + esc(r.held_back_words) + (r.held_back_raise ? ' ' + esc(r.held_back_raise) : '') + '</p>' : '')   // review 31 M3: before money is spent
      : h.why ? '<p class="pp-warn-t">' + esc(h.why) + '</p>' : '') +
    (h.test ? '<p class="pp-note">' + esc(h.test) + '</p>' : '') +
    '<div class="pp-row">' +
    (r ? '<button type="button" class="pp-primary" id="pp-ai-retry" data-act="ai-retry" aria-describedby="pp-retry-cost' + (r.held_back_words ? ' pp-retry-held-back' : '') + '">Ask the AI again</button>' : '') +
    (h.estimate ? '<button type="button" id="pp-ai-est" data-act="ai-retry-estimate">Get a new estimate</button>' : '') +
    '<button type="button"' + (r ? '' : ' class="pp-primary"') + ' id="pp-without" data-act="review-without">Review without the missing suggestions</button></div>' +   // #203: the way on when the AI can't be asked again
    '<p class="pp-note">' + esc(h.without) + '</p>';
}
function withoutDlg(opener) {                                   // a name (never prefilled); Escape or Cancel closes it
  return new Promise(res => {
    const d = $('pp-dlg');
    d.innerHTML = '<h2 id="pp-dlg-h">Review Without the Missing Suggestions</h2>' +
      '<p>The review starts without the missing AI suggestions. Your name is recorded with this choice, and the AI can\'t be asked again for this run.</p>' +
      '<p><label for="pp-without-by">Your Name</label><br><input type="text" id="pp-without-by" autocomplete="name" maxlength="120"></p>' +
      '<p id="pp-without-err" class="pp-warn-t" role="alert"></p><div><button type="button" class="pp-primary" value="yes">Review without the missing suggestions</button>' +
      '<button type="button" value="no">Cancel</button></div>';
    const id = opener.id, done = v => { d.close(); ($(id) || opener).focus(); res(v); };
    d.querySelector('button[value=no]').addEventListener('click', () => done(null));
    d.querySelector('button[value=yes]').addEventListener('click', () => {
      const by = $('pp-without-by').value.trim();
      if (!by) { $('pp-without-err').textContent = 'Enter your name in "Your Name".'; $('pp-without-by').focus(); return; }
      done(by);
    });
    d.oncancel = ev => { ev.preventDefault(); done(null); };
    d.showModal(); $('pp-without-by').focus();
  });
}

// ---------------------------------------------------------------- a run started from the home page, before its result (#45)
// The estimate (lib/costs.py, one renderer for every page), the button that starts the paid call, the progress of the
// jobs, and why it stopped with what the person can do (webapp/failures.py: plain words; the tool's own words only under
// "Details"). The paid call is bound to the "Max Estimated Cost" shown (MAX_USD); the button is "Start remediation" (Patrick,
// 2026-11-06), described by both cost lines (aria-describedby).
const usd = x => '$' + Number(x || 0).toFixed(2);
// Why there is no expected cost yet, in plain words (Patrick, 2026-11-14), from lib/costhistory.py's {none: reason}; an
// unknown reason shows nothing more. batch.js has the same words.
const NONE_WHY = { too_few: 'not enough past runs to calculate it', cut_off: "an earlier answer was cut off, so it can't be calculated" };
function noneWhy(x) { return x && NONE_WHY[x.none] ? ' (' + NONE_WHY[x.none] + ')' : ''; }
const credit = (x, d) => d.credit_note ? 'Up to ' + usd(x) + ' (' + d.credit_note + ')' : usd(x);   // the key's limit alone: lib/costs.py credit_note()
function including(e) {                                         // the parts of the ceiling beyond the first request, in one list (round 24)
  const parts = [e.figures && e.figures.requests ? usd(e.figures.ceiling_usd) + ' for the extra alt-text request' + (e.figures.requests === 1 ? '' : 's') : '',   // #63
    e.additional ? usd(e.additional.ceiling_usd) + ' for the ' + (e.additional.requests === 1 ? 'additional request' : esc(e.additional.requests) + ' additional requests') + ' about the rest of the book' : '',   // #227
    e.page_reads ? usd(e.page_reads.ceiling_usd) + ' for ' + esc(e.page_reads.pages) + pageKind(e.page_reads) + ' page' + (e.page_reads.pages === 1 ? '' : 's') + ' to be read by the AI' : '',   // #49, #119
    e.language ? usd(e.language.ceiling_usd) + ' for the language tags' : ''].filter(Boolean);   // #118
  return parts.length ? ', including ' + (parts.length > 1 ? parts.slice(0, -1).join(', ') + ' and ' + parts[parts.length - 1] : parts[0]) : '';
}
function pageKind(p) {                                          // #119: Hawaiian pages, CJK pages, or both
  const c = Number(p.cjk || 0);
  return !c ? ' Hawaiian' : c >= p.pages ? ' CJK' : ' Hawaiian and CJK';
}
const EARLIER_NOTE = 'Figure costs use earlier model results. The actual cost may be higher than the estimate.';   // as batch.js; lib/costhistory.py
// a dictionary or a catalog, as the free language step found it (lib/costs.py caution_of): a warning before money is spent, never a
// refusal. Outside the dictionary settings, so it stays whichever of them is chosen
function cautionLine(e) {
  return !e || !['dictionary', 'catalog'].includes(e.caution) ? '' : '<p class="pp-warn-t" id="pp-caution">Caution: This PDF looks like a reference book, such as a ' +
    'dictionary or catalog. These are not supported at the moment, so expect a lot of manual review. If you have several, try one on its own first.</p>';
}
function costLines(e) {                                          // #65 (costs in dollars and an expected cost): the figure people read first, then the ceiling
  const x = e.expected;                                          // no key (an estimate made before #65): no line; {none}: "Not Available Yet"
  return (x ? 'Expected Cost: ' + (x.usd != null ? usd(x.usd) : 'Not Available Yet' + noneWhy(x)) + '<br>' : '') +
    'Max Estimated Cost: ' + usd(e.ceiling_usd) + (e.requests > 1 ? ' for ' + esc(e.requests) + ' AI requests' : '') + including(e) +
    (e.credit_usd != null ? ' · Credit: ' + esc(credit(e.credit_usd, e)) : ' · Credit: Not Checked') +
    (x && x.usd != null && x.earlier_model ? '<br>' + EARLIER_NOTE : '') +
    // review 08, H1: an optional step that doesn't fit is left out, never the PDF; 240: one over its own limit too, a warning as below
    ((e.left_out || []).length ? '</p><p class="pp-warn-t" id="pp-left-out">' + e.left_out.map(x => esc(x.words)).join('<br>') : '') +
    (e.held_back_words ? '</p><p class="pp-warn-t" id="pp-held-back">' + esc(e.held_back_words) +      // #159: a warning before money is spent
      (e.held_back_raise ? ' ' + esc(e.held_back_raise) : '') : '') +
    (e.reread_note ? '</p><p class="pp-warn-t" id="pp-reread-note">' + esc(e.reread_note) : '');      // #227: text read again in a language its characters speak against
}
function costIds(e) {                                            // what "Start remediation" is described by: the cost and every warning costLines wrote (240r point 1)
  return ['pp-cost', (e.left_out || []).length && 'pp-left-out', e.held_back_words && 'pp-held-back', e.reread_note && 'pp-reread-note', cautionLine(e) && 'pp-caution'].filter(Boolean).join(' ');
}
const NEXT = { estimate: ['estimate', 'Get a new estimate'], retry: ['retry', 'Try again'], finish: ['retry', 'Finish from the saved reply'], dismiss: ['dismiss', 'Dismiss'], home: null };
// a card whose steps are refused for now says only what happened: the refusal's own card, beside it, has the steps that work
const pastFailure = f => f ? failureCard(Object.assign({}, f, { next: [], todo: '' })) : '';
function refusalCard(c, next) { return failureCard(Object.assign({}, c, { next: next || [] }), 'pp-refused'); }      // lib/damage.py's words
function failureCard(f, id = 'pp-fail') {
  if (!f) return '';
  const d = f.details || {};
  const nx = (f.next || []).filter(n => NEXT[n]);                // #203: the first way on is the main button
  const btns = nx.map((n, i) => '<button type="button"' + (i === 0 && n !== 'dismiss' ? ' class="pp-primary"' : '') + ' id="pp-next-' + n + '" data-act="' + NEXT[n][0] + '">' + esc(NEXT[n][1]) + '</button>').join('');
  const items = (d.step ? '<li>Step: ' + esc(d.step) + '</li>' : '') + (d.exit != null ? '<li>Exit code: ' + esc(d.exit) + '</li>' : '') +
    (d.line ? '<li>Message: <code>' + esc(d.line) + '</code></li>' : '') + (d.record ? '<li>Recorded in: ' + esc(d.record) + '</li>' : '') +
    (d.command ? '<li>From the terminal: <code>' + esc(d.command) + '</code></li>' : '') +
    (d.note ? '<li>' + esc(d.note) + '</li>' : '') +
    (d.log ? '<li>Full log: ' + esc(d.log) + '</li>' : '');
  return '<div class="pp-fail" role="group" aria-labelledby="' + id + '-h"><h4 id="' + id + '-h">' + esc(f.heading || 'Stopped: ' + f.headline) + '</h4>' +
    (f.meaning ? '<p>' + esc(f.meaning) + '</p>' : '') + (f.todo || btns ? '<h4>Next Steps</h4>' : '') +
    (f.todo ? '<p>' + esc(f.todo) + '</p>' : '') + (btns ? '<div class="pp-row">' + btns + '</div>' : '') +
    (items ? '<details id="' + id + '-d"><summary>Details</summary><ul class="pp-note">' + items + '</ul></details>' : '') + '</div>';   // no fold with nothing in it
}
function dictEstimateBlock(s) {
  const e = s.estimate || {}, dh = e.dictionary_hint;
  if (!dh) return '';
  const ds = e.dictionary_settings || {};
  const scope = ds.scope || 'entries';
  const curLang = ds.lang || dh.suggested_lang || dh.lang || '';
  const brk = ds.brackets_ai != null ? !!ds.brackets_ai : !!dh.brackets_ai_default;
  const langs = s.dict_languages || [];
  const opts = '<option value="">Choose a language</option>' +
    langs.map(x => '<option value="' + esc(x[0]) + '"' + (x[0] === curLang ? ' selected' : '') + '>' + esc(x[1]) + '</option>').join('');
  const smp = (dh.sample || []).slice(0, 20);
  const smpHtml = smp.length ? '<details id="pp-dict-sample"><summary>Preview Sample (' + smp.length + ' word form' + (smp.length === 1 ? '' : 's') + ')</summary>' +
    '<p class="pp-note">' + smp.map(x => esc(typeof x === 'string' ? x : x.form)).join(' · ') + '</p></details>' : '';
  return '<fieldset class="pp-dict-est" id="pp-dict-est" data-scope="' + esc(scope) + '" data-lang="' + esc(curLang) + '" data-brk="' + (brk ? '1' : '0') + '">' +
    '<legend>Dictionary Language Rule</legend>' +
    '<p class="pp-note">' + (e.caution === 'dictionary' ? 'This PDF looks like a dictionary or wordbook.' : 'Some pages are laid out like a dictionary.') +   // the second: the layout is its only sign
    ' Applying one target language to its entries avoids sending them to the AI; a sample is inspected and the rule is confirmed on the review page before anything is tagged.</p>' +
    '<div class="pp-row"><label><input type="radio" name="pp-dict-scope" value="entries"' + (scope === 'entries' ? ' checked' : '') + '> Use dictionary rule for entries and examples</label></div>' +
    '<div class="pp-row"><label><input type="radio" name="pp-dict-scope" value="headwords"' + (scope === 'headwords' ? ' checked' : '') + '> Use dictionary rule for headwords only</label></div>' +
    '<div class="pp-row"><label><input type="radio" name="pp-dict-scope" value="off"' + (scope === 'off' ? ' checked' : '') + '> Send all word forms to the AI</label></div>' +
    '<div class="pp-row"><label for="pp-dict-lang">Target Language</label> <select id="pp-dict-lang">' + opts + '</select></div>' +
    (!curLang ? '<p class="pp-note">No target language was preselected because the front matter names more than one language (or none). Choose one here or on the review page before confirming.</p>' : '') +
    '<div class="pp-row"><label><input type="checkbox" id="pp-dict-brackets"' + (brk ? ' checked' : '') + '> Send bracketed notes to the AI' +
      (dh.brackets_count ? ' (' + esc(String(dh.brackets_count)) + ' word forms)' : '') + '</label></div>' +
    smpHtml +
    '<div class="pp-row"><button type="button" id="pp-dict-update" data-act="dict-estimate">Update estimate</button>' +
    '<span class="pp-note" id="pp-dict-dirty" hidden>Settings changed: select "Update estimate" to refresh the cost before starting.</span></div>' +
    '</fieldset>';
}
function filterNotesBlock(e) {
  if (!e || (!e.dictionary_hint && !(e.language_excluded && e.language_excluded.catalog_mode))) return '';
  let h = '';
  const mc = e.language_misreads && (typeof e.language_misreads === 'object' ? e.language_misreads.count : e.language_misreads);
  if (mc) {
    h += '<p class="pp-note">Suspected OCR misreads: ' + esc(String(mc)) + ' word form' + (mc === 1 ? '' : 's') + ' (not sent to the AI; listed for review on the review page).</p>';
  }
  return h;
}
function pendingBlock(s) {
  const e = s.estimate;
  let h = s.test ? '<p class="pp-note">Test: saved replies, no AI request.</p>' : '';    // #203: no box inside the panel's box
  if (s.phase === 'damaged') return h + failureCard(s.failure) +          // webapp/runmeta.py: nothing to start, whatever else the run holds
    (s.batch ? '<div class="pp-row"><a class="pp-btn" href="/batch/' + encodeURIComponent(s.batch) + '/">Open the batch page</a></div>' : '');
  if (s.phase === 'outside') return h + (s.failure ? failureCard(Object.assign({}, s.failure, { next: [] })) : '') +
    '<p>This run was started outside the app, so it can\'t be sent or started again from here. To send this book, start a new run of it from the home page.</p>';
  if (s.phase === 'batch') return h + (s.failure ? failureCard(Object.assign({}, s.failure, { next: [] })) : '') +
    '<p>This PDF is assigned to the batch "' + esc(s.batch_name || s.batch) + '".' + (s.failure ? '' : ' Its estimate, "Start remediation" and what to do next are on the batch page.') + '</p>' +
    '<div class="pp-row"><a class="pp-btn pp-primary" href="/batch/' + encodeURIComponent(s.batch) + '/">Open the batch page</a></div>';
  if (s.phase === 'active') return h + '<p>You can leave this page while processing continues in the background.</p>';
  // a job of the PDF may still be running, or a part of what the PDF has cost can't be read: every step below would be refused, so none is offered
  if (s.job_held || s.costs_refused) return h + pastFailure(s.failure) +
    (s.job_held ? refusalCard(s.job_held) : refusalCard(s.costs_refused, s.costs_refused.finish ? ['finish'] : [])) +
    (s.phase === 'needs-spend' ? '<div class="pp-row"><button type="button" id="pp-dismiss" data-act="dismiss">Dismiss</button></div>' : '');
  if (s.phase === 'needs-spend') return h + '<p>Nothing was sent. Get a new estimate, then select "Start remediation" again.</p>' +   // #203: the job card says the app restarted
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-reest" data-act="estimate">Get a new estimate</button>' +
    '<button type="button" id="pp-dismiss" data-act="dismiss">Dismiss</button></div>';
  if (s.phase === 'language') return h + langCard(s.language, 'pp-lang');
  if (s.phase === 'stopped') return h + failureCard(s.failure);
  if (s.phase === 'saved-reply') return h + '<p>No AI request is needed: the AI\'s reply from a previous attempt is saved and will be used again, at no cost.</p>' +
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-retry" data-act="retry">Continue</button></div>';
  if (!e) return h + '<p>This run has no estimate yet.</p><div class="pp-row"><button type="button" class="pp-primary" id="pp-reest" data-act="estimate">Get an estimate</button></div>';
  h += '<p id="pp-cost">' + costLines(e) + '</p>' + filterNotesBlock(e) + dictEstimateBlock(s);   // P12: no "Review First" or "Sent to the AI" lines; #162
  if (s.spend && s.spend.code === 'no_credit') return h + '<p class="pp-warn-t">' + esc(s.spend.why) + '</p>' +   // U8: why, and a way on
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-credit" data-act="credit">Check credit again</button>' +
    '<button type="button" id="pp-reest" data-act="estimate">Get a new estimate</button></div>';
  if (s.spend && s.spend.code === 'held') return h + '<p class="pp-warn-t">' + esc(s.spend.why) + '</p>';   // the words say what to wait for
  if (!s.spend || !s.spend.ok) return h + '<p class="pp-warn-t">' + esc((s.spend && s.spend.why) || 'This run can\'t be sent yet.') + '</p>' +
    '<p>' + esc(s.spend && s.spend.code === 'credit' ? 'Credit must be added to the AI service account. Then select "Get a new estimate".' :
      s.spend && ['per_call', 'per_book'].includes(s.spend.code) ? 'When the limit is raised, select "Get a new estimate".' :
      'Select "Get a new estimate" to try again.') + '</p>' +
    '<div class="pp-row"><button type="button" id="pp-reest" data-act="estimate">Get a new estimate</button></div>';
  return h + cautionLine(e) +
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-spend" data-act="spend" aria-describedby="' + costIds(e) + '">Start remediation</button>' +
    // 240: a step over its own limit comes back only with a new estimate
    ((e.left_out || []).some(x => x.why === 'cap') ? '<button type="button" id="pp-reest" data-act="estimate">Get a new estimate</button>' : '') + '</div>' +
    (s.test ? '<p class="pp-note">Test: "Start remediation" uses the saved reply; nothing is sent to the AI service.</p>' :
    '<p class="pp-note">"Start remediation" sends the PDF to the AI service. "Expected Cost" is based on the PDF\'s content and may vary. "Max Estimated Cost" is the estimated cost ceiling; it must fit within your spending limits and available credit. The actual cost is usually much lower.</p>');
}
// "Language of the Scanned Pages" (D4): intake's suggestion preselected, its evidence in plain words; nothing preselected
// when the characters can't tell (Chinese or Japanese is never guessed), and then "Continue" needs a choice
function pdfPageCite(pg, label) {
  const p = String(pg), l = label != null ? String(label).trim() : '';
  return l && l !== p ? 'PDF ' + p + ' (printed page ' + l + ')' : 'PDF ' + p;
}
function cjkPreviewList(q) {
  const prevList = Array.isArray(q.preview) ? q.preview : [];
  const aiSampled = (q.ai && Array.isArray(q.ai.sampled)) ? q.ai.sampled : [];
  const prevByPage = new Map(prevList.map(x => [Number(x.page), x]));
  const aiByPage = new Map(aiSampled.map(x => [Number(x.page), x]));
  const foundByPage = new Map((q.found || []).map(f => [Number(f.page), f]));
  const order = [], seen = new Set();
  const push = pg => { const n = Number(pg); if (n > 0 && !seen.has(n)) { seen.add(n); order.push(n); } };
  for (const f of (q.found || [])) push(f.page);
  for (const x of prevList) push(x.page);
  for (const s of aiSampled) push(s.page);
  const items = [];
  for (const pg of order) {
    if (items.length >= 4) break;
    const f = foundByPage.get(pg), pv = prevByPage.get(pg), aiS = aiByPage.get(pg);
    const label = (f && f.label) || (pv && pv.label) || (aiS && aiS.label) || '';
    const cite = pdfPageCite(pg, label);
    const src = (pv && pv.image && pv.src) ? pv.src
      : (aiS && aiS.image) ? 'ai-lang-page-' + pg + '.jpg'
      : (f && f.image) ? 'cjk-page-' + pg + '.png' : '';
    if (!f && !src) continue;
    const cap = f && f.weak ? cite + ': a weak signal' + (f.characters != null ? ', ' + f.characters + ' possible character' + (f.characters === 1 ? '' : 's') : '') +   // #227
          (f.where ? ' (' + f.where + ')' : '') + '.'
      : f
      ? cite + ': ' + (f.characters != null ? f.characters + ' Chinese, Japanese or Korean character' + (f.characters === 1 ? '' : 's') + ' read' +
          (f.different != null ? ', ' + f.different + ' of them different' : '') : 'Chinese, Japanese or Korean characters read') +
          (f.where ? ' (' + f.where + ')' : '') + '.'
      : cite;
    const imgHtml = src ? '<button type="button" class="pp-thumb" data-zoom="' + esc(src) + '" data-cap="' + esc(cap) + '" aria-label="Zoom ' + esc(cite) + '">' +
      '<img src="' + esc(src) + '" alt="' + esc(cite) + ' of the PDF" loading="lazy"></button>' : '';
    items.push('<li>' + imgHtml + '<p>' + esc(cap) + '</p></li>');
  }
  return items.length ? '<ul class="pp-found">' + items.join('') + '</ul>' : '';
}
function openZoom(src, cap, opener) {
  if (!src || !/^(?:(?:\/run\/[^?#]+\/)?(?:preview-page|ai-lang-page|cjk-page)-\d+\.(?:jpg|png))$/.test(src)) return;
  let d = $('pp-zoom');
  if (!d) {
    d = document.createElement('dialog');
    d.id = 'pp-zoom';
    d.className = 'pp-zoom-dlg';
    d.tabIndex = -1;
    d.setAttribute('aria-label', 'Zoomed Page Image');
    d.innerHTML = '<figure class="pp-zoom-fig"><figcaption id="pp-zoom-cap" class="pp-zoom-cap"></figcaption><img id="pp-zoom-img" alt=""></figure>';
    document.body.appendChild(d);
    const close = () => { if (d.open) d.close(); if (d._opener && document.body.contains(d._opener)) d._opener.focus(); };
    d.querySelector('#pp-zoom-img').addEventListener('click', close);
    d.addEventListener('click', ev => { if (ev.target === d) close(); });
    d.addEventListener('cancel', ev => { ev.preventDefault(); close(); });
  }
  d._opener = opener || null;
  d.querySelector('#pp-zoom-cap').textContent = cap || '';
  const im = d.querySelector('#pp-zoom-img');
  im.src = src;
  im.alt = cap || 'Zoomed page image';
  if (!d.open) d.showModal();
  d.focus();
}
function langCard(q, id) {
  if (!q) return '';
  const opts = (q.suggested ? '' : '<option value="" selected disabled>Choose a language</option>') +
    q.choices.map(c => '<option value="' + esc(c[0]) + '"' + (c[0] === q.suggested ? ' selected' : '') + '>' + esc(c[1]) + '</option>').join('');
  return '<p>' + (q.kind === 'reocr' && q.stopped ? 'This PDF already has OCR text, but the page images ' + (q.weak ? 'may' : 'seem to') + ' show Chinese, Japanese or Korean text that it lacks. ' +
      'From the pages below, see if they hold such text and choose its language. ' + (q.reread && q.reread.offer === 'pages' ? 'The pages chosen' : 'The scanned pages') +
      ' are read again by OCR in that language; the page images stay exactly as they are. ' +
      'The new OCR text requires approval through "OCR Text Approval" before the PDF is ready to ship.' :
      q.kind === 'reocr' ? 'This PDF already has OCR text, but it seems to have lost characters that the page images show. ' +
      'The scanned pages can be read again by OCR in their language; the page images stay exactly as they are. ' +
      'The new OCR text requires approval through "OCR Text Approval" before the PDF is ready to ship.' :
      q.kind === 'cjk' ? 'The scanned pages need a language with Chinese, Japanese or Korean characters before they can be read (OCR).' :
      (q.pages === 1 ? '1 page of this PDF is a scan with no text, so it is read by OCR. Choose the language it is in.' :
       (q.pages ? q.pages + ' pages of this PDF are scans' : 'Some pages are scans') + ' with no text, so they are read by OCR. Choose the language they are in.')) + '</p>' +
    (q.evidence && q.evidence.length ? '<ul class="pp-note">' + q.evidence.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '') +
    cjkPreviewList(q) +
    (q.kind === 'reocr' && q.stopped ? '' :
     q.kind === 'reocr' ? '<p class="pp-note">"Keep the existing OCR text" continues with the current estimate. Choosing a language gets a new estimate with the pages read again.</p>' :
     q.suggested ? '<p class="pp-note">The suggestion below comes from these findings; check it before you continue.</p>' : '') +
    aiLangBlock(q.ai) +
    '<div class="pp-row pp-lang"><label for="' + id + '">Language of the Scanned Pages</label><select id="' + id + '"' + unsureAttr(q, id) + '>' + opts + '</select>' +
    (q.reread || q.unsure ? '</div>' + unsurePart(q, id) + (q.reread ? rereadPart(q.reread, id) : '') + '<div class="pp-row">' : '') +
    '<button type="button" class="pp-primary" data-act="language" data-sel="' + id + '">Continue</button></div>' +
    (q.kind === 'reocr' && q.stopped ? stopNotes(q) : '');
}
// #227: a note beside the list while a language is chosen that the characters read speak against: Japanese with no kana or with Hangul, Chinese with kana or Hangul (webapp/lang.py unsure). It blocks nothing. webapp/batch.js has the same.
function unsureAttr(q, id) { return q.unsure ? ' data-unsure="' + esc(JSON.stringify(q.unsure)) + '" aria-describedby="' + esc(id) + '-unsure"' : ''; }
function unsurePart(q, id) { return q.unsure ? '<p id="' + esc(id) + '-unsure" role="status"></p>' : ''; }      // always there, so that its words are announced when they come
function unsureFor(notes, v) { return (notes && notes[v]) || ''; }      // the notes are made for each choice (webapp/lang.py unsure): no rule here
function unsureShow(sel) {
  const p = sel.dataset.unsure && $(sel.id + '-unsure'); if (!p) return;
  const t = unsureFor(JSON.parse(sel.dataset.unsure), sel.value);
  if (p.textContent !== t) p.textContent = t;
  p.className = t ? 'pp-warn-t' : '';
}
// #227: which pages are read again (webapp/lang.py reread_offer: its pages and its sentences). webapp/batch.js draws the same on a PDF's row.
const rereadDraft = {};                                        // by the language list's id: what was typed or chosen, kept over a redraw
function rereadPart(r, id) {
  if (r.offer === 'book') return '<p class="pp-note">' + esc(r.why) + '</p>';
  const radio = (v, t) => '<label><input type="radio" name="' + esc(id) + '-scope" value="' + v + '"' + (v === 'pages' ? ' checked' : '') + '> ' + t + '</label>';
  return '<fieldset class="pp-reread" id="' + esc(id) + '-reread" data-for="' + esc(id) + '"><legend>Pages to Read Again</legend>' +
    (r.lines.length ? '<ul class="pp-note">' + r.lines.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '') +
    '<div class="pp-row">' + radio('pages', 'Only these pages') + '<input type="text" id="' + esc(id) + '-pages" value="' + esc(r.pages) +
    '" aria-label="Page numbers to read again" aria-describedby="' + esc(id) + '-note" autocomplete="off" spellcheck="false"></div>' +
    '<div class="pp-row">' + radio('book', 'The whole PDF (' + r.whole + ' scanned page' + (r.whole === 1 ? '' : 's') + ')') + '</div>' +
    '<p class="pp-note" id="' + esc(id) + '-note">' + esc(r.note) + '</p></fieldset>';
}
function rereadChoice(r, id) {                                 // what the request says: the pages, or the whole PDF; never neither
  if (!r) return {};
  if (r.offer === 'book') return { scope: 'book' };
  const on = document.querySelector('input[name="' + id + '-scope"]:checked'), t = $(id + '-pages');
  return on && on.value === 'book' ? { scope: 'book' } : { scope: 'pages', pages: t ? t.value.trim() : '' };
}
function rereadKeep(e) {                                       // an answer being made is never undone by a redraw
  const f = e.target.closest && e.target.closest('fieldset.pp-reread');
  if (e.target.tagName === 'SELECT') unsureShow(e.target);
  if (f) { const id = f.dataset.for; if (e.target.type === 'text') $(id + '-reread').querySelector('input[value="pages"]').checked = true; rereadDraft[id] = rereadChoice({}, id); }
  else if (e.target.tagName === 'SELECT' && $(e.target.id + '-reread')) $(e.target.id + '-reread').disabled = e.target.value === 'keep';
}
function rereadRestore(root) {
  root.querySelectorAll('select[data-unsure]').forEach(unsureShow);
  root.querySelectorAll('fieldset.pp-reread').forEach(f => {
    const id = f.dataset.for, d = rereadDraft[id]; if ($(id)) f.disabled = $(id).value === 'keep';
    if (!d) return;
    const on = f.querySelector('input[value="' + d.scope + '"]'); if (on) on.checked = true;
    if (d.pages !== undefined && $(id + '-pages')) $(id + '-pages').value = d.pages;
  });
}
function pageSet(t) {                                          // "35-37, 41" as numbers; null when it can't be read (the app then says why)
  const out = new Set();
  for (const x of String(t || '').replace(/\s*[-\u2010-\u2014]\s*/g, '-').split(/[\s,;]+/).filter(Boolean)) {
    const m = /^(\d{1,5})(?:-(\d{1,5}))?$/.exec(x); if (!m || (m[2] && +m[2] < +m[1])) return null;
    for (let p = +m[1]; p <= +(m[2] || m[1]); p++) out.add(p);
  }
  return out;
}
function rereadConfirm(q, c, name) {                           // the dialog's sentence for this choice
  const r = q.reread || {}, n = q.reread ? r.whole : q.pages;
  if (c.scope === 'pages') {
    const s = pageSet(c.pages), out = s ? (q.found || []).map(f => f.page).filter(p => !s.has(p)) : [];
    return 'Read PDF ' + (c.pages || '(no page)') + ' again in ' + name + '? The existing OCR text on these pages is replaced.' +
      (out.length ? ' You took PDF ' + out.join(', ') + ' out of the list, where the check found characters: the existing text is kept there.' : '') +
      ' The other pages are not read again and may still lack characters.';
  }
  return 'Replace the existing OCR text on ' + (n ? (n === 1 ? 'the 1 scanned page' : 'all ' + n + ' scanned pages') : 'every page that has it') + ' with a new reading in ' + name + '?' +
    (r.kept ? ' PDF ' + r.kept + ' keeps its existing text, as chosen earlier.' : '') + ' Small note numbers can be lost on any page read again.';
}
// Review 08 C4: what each answer at intake's CJK stop does (webapp/lang.py question; intake.py reocr_pages and
// keep_old_layer; read_pages.py's CJK pages; the OCR Text Approval gate)
function pagesN(q) { return q.pages ? 'all ' + q.pages + ' page' + (q.pages === 1 ? '' : 's') : 'all pages'; }
function stopNotes(q) {
  return '<p class="pp-note">Choosing a language re-runs OCR on ' + (q.reread && q.reread.offer === 'pages' ? 'the pages chosen above. ' : pagesN(q) + ' with OCR text. ') +
    'CJK pages are then read by the AI, with their cost shown before anything is spent, and the new text requires "OCR Text Approval".</p>' +
    '<p class="pp-note">"Keep the existing OCR text" leaves the current OCR text untouched (choose this for cases where the PDF\'s text layer is already satisfactory or the flagged pages are false alarms, such as a map or chart).</p>';
}
// Review 08 C5: the confirm after "Continue" at intake's CJK stop; resolves true or false
function stopConfirm(q, v, name, opener, choice) {
  const keep = v === 'keep', ps = (q.found || []).map(f => String(f.page));
  const pw = ps.length === 1 ? 'page ' + ps[0] : 'pages ' + ps.slice(0, -1).join(', ') + ' and ' + ps[ps.length - 1];
  return confirmDlg(keep ? 'Keep the Existing OCR Text?' : 'Re-run OCR?',
    keep ? 'Keep the existing OCR text on ' + (ps.length ? pw : 'these pages') + '?'
         : rereadConfirm(q, choice || {}, name) + (unsureFor(q.unsure, v) ? ' ' + unsureFor(q.unsure, v) : ''),
    keep ? 'Keep the existing OCR text' : 'Re-run OCR', opener);
}
// "Suggest language with AI" (#211, docs/intake.md): one small paid AI request looks at up to 4 scanned pages when nothing is
// preselected. The button gets a free estimate; its ceiling is shown before any spend ("Check with AI" / "Cancel"); the answer is
// preselected with the AI's reason (or the list stays unselected, with why), and "Continue" is still a person's.
let aiLangCancelled = null;                                    // the estimate (fingerprint) a person cancelled: its offer stays hidden
function aiLangBlock(a) {
  if (!a) return '';
  if (a.state === 'suggested') {
    const w = String(a.words || '').replace(/\.+\s*$/, '');
    return '<p class="pp-note" id="pp-ai-lang-said">' + esc(w) + ', check before selecting "Continue." AI\'s Verdict: ' + esc(a.name || a.lang || '') + '</p>';
  }
  // Demo, 2026-12-07: a contradicted answer keeps its words and selects nothing, then names the AI's answer as the suggested state does
  if (a.state === 'contradicted') return '<p class="pp-note" id="pp-ai-lang-said">' + esc(a.words) + ' AI\'s Verdict: ' + esc(a.name || a.lang || '') + '</p>';
  if (a.state === 'none' || a.state === 'no_key') return '<p class="pp-note" id="pp-ai-lang-said">' + esc(a.words) + '</p>';
  const e = a.estimate, n = e ? e.pages.length : 0;
  let h = a.failed ? '<p class="pp-note">The AI language check did not give an answer. You can ask again.</p>' : '';
  if (e && aiLangCancelled !== e.fingerprint) {
    h += '<p id="pp-ai-lang-q">Check ' + n + ' scanned page' + (n === 1 ? '' : 's') + ' with AI (up to $' + Number(e.ceiling_usd).toFixed(2) + ')?</p>' +
      (e.blocked ? '<p class="pp-note">' + esc(e.blocked) + '</p>' : '') +
      '<div class="pp-row">' + (e.blocked ? '' : '<button type="button" class="pp-primary" id="pp-ai-lang-go" data-act="ocr-lang" data-fp="' + esc(e.fingerprint) + '" aria-describedby="pp-ai-lang-q">Check with AI</button>') +
      '<button type="button" id="pp-ai-lang-cancel" data-act="ocr-lang-cancel" data-fp="' + esc(e.fingerprint) + '">Cancel</button></div>';
    return h;
  }
  return h + '<div class="pp-row"><button type="button" class="pp-primary" id="pp-ai-lang" data-act="ocr-lang-estimate">Suggest language with AI</button></div>';
}
const PHASE = { damaged: 'This Run', language: 'Language of the Scanned Pages', outside: 'Started Outside the App', batch: 'Batch', active: 'In Progress', estimate: 'Cost Estimate', 'needs-spend': 'Waiting for a New Estimate', stopped: 'Stopped', 'saved-reply': 'No AI Request Is Needed', new: 'Not Started' };

// After a redraw: focus back on the element that had it (by id). When that element is gone (a finished job's card goes into
// "Previous Jobs"), focus goes to the panel's heading rather than being lost; for the Spend's landing (03 §14) that is still
// where the panel put it, not a move by the person.
function refocus(keepFocus) {
  if (!keepFocus) return;
  if ($(keepFocus) && box.contains($(keepFocus))) { $(keepFocus).focus(); return; }
  if (/^jh-/.test(keepFocus) && $('pp-cur')) { $('pp-cur').focus(); if (land && land.id === keepFocus) land.id = 'pp-cur'; }
}

function render() {
  if (WAITING && st.mode === 'pending') {                        // before the result: the estimate, Spend, the progress
    const refused = (st.job_held || st.costs_refused) && ['estimate', 'new', 'saved-reply', 'needs-spend', 'language'].includes(st.phase);
    const above = refused ? 'Not Ready to Start' : PHASE[st.phase] || 'This Run',
          h = setupBlock() + '<h3 id="pp-cur" tabindex="-1">' + esc(above) + '</h3>' + pendingBlock(st) + jobsBlock(st, true, above),
          body = $('pp-body'), keepFocus = document.activeElement && document.activeElement.id;
    if (body.dataset.h === h) return;
    body.innerHTML = h; body.dataset.h = h; rereadRestore(body);
    refocus(keepFocus);
    return;
  }
  if (WAITING) {                                                 // no result, no strip: the review, then the first apply
    const working = (st.jobs || []).some(j => (j.status === 'queued' || j.status === 'running') && !person(j));   // "Ready to Review" only once the job has ended
    const above = tc(!st.waiting ? (!running(st) ? 'First result' : (st.jobs || []).some(j => j.status === 'running' && j.kind === 'apply') ? 'Applying the reviewed decisions' : 'In progress') :
      !st.waiting.reviewed ? (working ? 'In progress' : st.job_held && !st.live_review ? 'Not ready to review' : st.held ? 'AI suggestions missing' : 'Ready to review') :
      !(st.live_review && st.live_review.past_finish) && st.waiting.auto && st.waiting.auto.state !== 'starting' ? 'Stopped' : 'Applying the reviewed decisions');
    const h = setupBlock() + '<h3 id="pp-cur" tabindex="-1">' + esc(above) + '</h3>' + waitingBlock(st) + jobsBlock(st, false, above), body = $('pp-body'), keepFocus = document.activeElement && document.activeElement.id;
    if (body.dataset.h === h) return;
    body.innerHTML = h; body.dataset.h = h;
    refocus(keepFocus);
    return;
  }
  renderStrip(st);
  const s = st, keepFocus = document.activeElement && document.activeElement.id, opened = [...box.querySelectorAll('details[open]')].map(d => d.id);
  // "Ready to ship?" is not repeated here: the report's own card, right below, says it
  // the batch line and the AI cost are in the page's header (Patrick's test, 2026-11-07, Q6-Q8)
  let h = setupBlock() + (s.pdf_moved ? '<p class="pp-warn">' + esc(s.pdf_moved.text) + '</p>' : '') + (s.damaged ? '<p class="pp-warn">' + esc(s.damaged.text) + '</p>' : '') + (s.save_waiting ? '<p class="pp-warn">' + esc(s.save_waiting) + '</p>' : '') +
    '<h3 id="pp-cur" tabindex="-1">' + esc(tc('Current result: ' + s.current.label)) + '</h3>';
  if (s.pending && !s.applying) h += '<p>' + esc(cap(sn(s.pending.session))) + ' is ' + esc(s.pending.status) + ' and not applied yet, so the book stays "Not Ready" until it is.</p>';   // the job's card says it while it is applied
  if (s.applying || newResult || s.unapplied) h += droppedLine(s, s.dropped);
  if (newResult) h += '<p><b>New Result Ready:</b> the report below is still the previous one.</p>' +
    '<div class="pp-row"><button type="button" class="pp-primary" id="pp-show" data-act="reload">Show the new result</button></div>';
  else if (s.ocr && ocrSeen !== undefined && s.ocr.recorded !== ocrSeen)   // a verdict recorded since this page loaded: never reloads by itself
    h += '<p><b>OCR Verdict Recorded:</b> ' + esc((s.ocr.verdict || 'a new verdict') + (s.ocr.verdict && s.ocr.pages ? ' for PDF ' + s.ocr.pages : '')) + '. The report below was made before it.</p>' +
      '<div class="pp-row"><button type="button" class="pp-primary" id="pp-show" data-act="reload">Show the updated report</button></div>';
  if (s.cleared) h += '<div class="pp-msg pp-okmsg pp-cleared"><span class="pp-msg-t">' + (s.cleared.state === 'done' ?
      'This PDF\'s working files were cleared on ' + esc(s.cleared.day) + (s.cleared.shipment ? ' after it shipped as Shipment ' + esc(s.cleared.shipment) : '') +
      ' (' + esc(s.cleared.mb) + ' MB freed). Its records and the shipped copy are kept; to work on it again, start a new run of the book from the home page.'
      : 'Clearing this PDF\'s files stopped partway. "Clear this PDF\'s files" finishes it.') + '</span></div>';
  if (s.replay) h += '<p>A new run of this book from its saved AI reply can be made instead (free, no AI request; it runs on today\'s pipeline, so it is not a review of this result).</p>' +
    '<div class="pp-row"><button type="button" id="pp-replay" data-act="replay">New run from the saved reply</button></div>';
  // #203: grouped by task: the review, the edited copies, the history, the space used. A cleared book (done or partway)
  // shows no review buttons: the server refuses them all (S.CLEARED) until "Clear this PDF's files" is finished
  const acts = s.cleared ? '' : actions(s), copies = bringBlock(s) + handEditBlock(s), space = (s.cleared ? '' : pruneBlock(s)) + clearBlock(s);
  h += jobsBlock(s) + (acts ? '<h3 id="pp-g-review">Review</h3>' + acts : '') + (copies ? '<h3 id="pp-g-copies">Edited Copies</h3>' + copies : '') +
    historyBlock(s) + (space ? '<h3 id="pp-g-space">Space Used</h3>' + space : '');
  // replaced only when it changed, as the strip is: a poll whose data changed but not what the panel shows (the review
  // page saving a session's draft while a review is open) never swaps the buttons under the mouse or a selection
  const body = $('pp-body');
  if (body.dataset.h === h) { appSteps(); return; }
  body.innerHTML = h; body.dataset.h = h;
  opened.forEach(id => { const d = $(id); if (d) d.open = true; });
  refocus(keepFocus);
  appSteps();
}

// ---------------------------------------------------------------- the report's "To-Do" steps, as the app says them
// #223 B5 (review 02 M6): report_html.py writes each step's standalone sentence with data-step="<key>"; here it becomes the
// app's sentence, naming the button by reading the label of the button this panel shows (its id), so the name always
// matches the screen. Each key accepts only its own labels (pp-apply also reads "Try again"); when the button is not
// shown (a job running, a lock, a cleared run), the standalone sentence stays, as written.
const STEP_LABELS = {
  apply: /^Apply Session \d+$/, review: /^(Continue review|Review again from) /, ocr: /^Review OCR text$/,
  bring: /^Bring back an edited PDF$/, eval: /^(Complete|View or update) evaluation$/,
};
function shown(id, re) { const b = $(id); const t = b && !b.closest('[hidden]') ? b.textContent.trim() : ''; return re.test(t) ? t : ''; }
function appSentence(key, orig, all) {
  const review = shown('pp-review', STEP_LABELS.review), q = t => '"' + t + '"';
  switch (key) {
    case 'wo:apply': { const a = shown('pp-apply', STEP_LABELS.apply); return a && 'Select ' + q(a) + ' under "Run Actions".'; }
    case 'wo:review': return review && 'Select ' + q(review) + ' under "Run Actions", then "Finish review" on the review page.';
    case 'ocr:review': case 'ocr:reader': {
      const o = shown('pp-ocr', STEP_LABELS.ocr) || review;
      if (!o) return '';
      const where = o === review ? 'the review page\'s "OCR Text" section' : 'its "OCR Text" section';
      return key === 'ocr:review' ? 'Select ' + q(o) + ' under "Run Actions", compare the OCR text with the scan, and record a verdict in ' + where + '.'
        : 'A person who reads the language selects ' + q(o) + ' under "Run Actions" and records the verdict in ' + where + '.';
    }
    // #227 (38c): the pages and the reason are the standalone sentence's own words, so both always name the same ones
    case 'ocr:finish': {
      const m = /^To attach what was approved for (.+), open the review from /.exec(orig);
      return m && review && 'To attach what was approved for ' + m[1] + ', select ' + q(review) + ' under "Run Actions", then "Finish review" on the review page.';
    }
    case 'ocr:apply': {
      const m = /^To attach what was approved for (.+), open this book's run page /.exec(orig), a = shown('pp-apply', STEP_LABELS.apply);
      return m && a && 'To attach what was approved for ' + m[1] + ', select ' + q(a) + ' under "Run Actions".';
    }
    case 'ocr:leave': {
      const m = /^(The approved AI reading of .+ can't be attached, because .+\.) In the review page's "OCR Text" section, (choose .+)$/.exec(orig), o = shown('pp-ocr', STEP_LABELS.ocr) || review;
      return m && o && m[1] + ' Select ' + q(o) + ' under "Run Actions". In ' + (o === review ? 'the review page\'s' : 'its') + ' "OCR Text" section, ' + m[2];
    }
    case 'lang:review': return review && 'Select ' + q(review) + ' under "Run Actions", then decide the word forms in the review page\'s "Languages" section.';
    case 'safety:untagged': {
      const m = /^Tag the listed (.+?), or mark (it|them) as decoration/.exec(orig);   // review 06 R3: "them" for more than one
      if (!m) return '';                                         // review 04: with the button withheld, a sentence naming none
      return 'Tag the listed ' + m[1] + ', or mark ' + m[2] + ' as decoration, in Acrobat, then ' + (shown('pp-bring', STEP_LABELS.bring)
        ? 'select "Bring back an edited PDF" under "Run Actions".' : 'bring the edited PDF back to this run.');
    }
    case 'safety:damage': {
      const m = /^Do not ship this result\. (.*) Keep the record \(ZIP\): it holds the evidence for a fix\.$/.exec(orig);
      const zip = [...document.querySelectorAll('#pdfrem-checks button[name="what"][value="record"]')].some(b => b.textContent.trim() === 'Download the record (ZIP)');
      return m && zip && 'Do not ship this result. ' + m[1] + ' Keep the record: select "Download the record (ZIP)" under "Available Downloads"; it holds the evidence for a fix.';
    }
    case 'eval:do': {
      if (!shown('pp-mc-open', STEP_LABELS.eval)) return '';
      const ap = all.find(p => p.dataset.step === 'wo:apply' && p.dataset.n);
      return (ap ? 'After Session ' + ap.dataset.n + ' is applied' : 'On the final version') + ', select "' + shown('pp-mc-open', STEP_LABELS.eval) + '" at the top of the page ' +
        'and record PAC 2026 and the screen-reader test. Their results count only for the exact file that was checked.';
    }
  }
  return '';                                                       // 'lang:notdone', 'lang:notdone-edit', 'safety:notchecked': the same words in the app
}
// the panel is drawn while the page is still read, before the report's steps: once more when the whole page is read
document.addEventListener('DOMContentLoaded', () => { appSteps(); if (st && !WAITING) renderStrip(st); });
function appSteps() {
  const all = [...document.querySelectorAll('p.do[data-step]')];
  all.forEach(p => {
    if (p.dataset.orig === undefined) p.dataset.orig = p.textContent;
    const t = appSentence(p.dataset.step, p.dataset.orig, all) || p.dataset.orig;
    if (p.textContent !== t) p.textContent = t;
    stepButton(p, all);
  });
}

// Blind QA #21: the work order's step said the same thing three times and pointed to a button in another card. Here it has the button
// itself, which presses the one under "Run Actions"; of the finding that only repeats the step, its "Details" link stays.
const STEP_BUTTON = { 'wo:review': ['pp-review', 'review'], 'wo:apply': ['pp-apply', 'apply'] };
function stepButton(p, all) {
  const at = STEP_BUTTON[p.dataset.step], li = p.closest('li'); if (!at || !li) return;
  const name = shown(at[0], STEP_LABELS[at[1]]); let b = li.querySelector('.pp-step-b');
  li.querySelectorAll('ul.tied > li[data-kind="ship"] > div:not(.refs)').forEach(x => { x.hidden = !!name; });
  if (!name) { if (b) b.closest('div').remove(); return; }
  if (!b) {
    const row = document.createElement('div'); row.className = 'pp-step-row';
    b = document.createElement('button'); b.type = 'button'; b.className = 'ftb pp-step-b';
    b.addEventListener('click', () => { const r = $(at[0]); if (r) r.click(); });
    p.after(row); row.append(b, p);
  }
  if (b.textContent !== name) b.textContent = name;
  const t = p.dataset.step === 'wo:review' ? 'Then select "Finish review" on the review page.' : '';
  if (p.textContent !== t) p.textContent = t;
}

// ---------------------------------------------------------------- what the person does
// A message that something went well goes at the person's next action on the page, never on a timer (a slow reader or a
// screen-reader user would lose it). An error or a refusal stays until it is dismissed or replaced.
function nextAction(e) {
  const t = e.target.closest && e.target.closest('button, a[href], input, select, textarea, summary');
  if (!t || t.closest('.pp-msg') || (t.getAttribute('href') || '').startsWith('#')) return;
  for (const m of [$('pp-msg'), $('pp-mc-msg')]) {
    if (!m || m.hidden || !m.classList.contains('pp-okmsg')) continue;
    if (m.contains(document.activeElement)) t.focus();            // focus never left on what goes away
    if (m.id === 'pp-mc-msg') boxMsg(''); else msg('');
  }
}
document.addEventListener('click', nextAction, true);
document.addEventListener('change', nextAction, true);
box.addEventListener('click', async e => {
  const zm = e.target.closest('button[data-zoom]');
  if (zm) { openZoom(zm.dataset.zoom, zm.dataset.cap || '', zm); return; }
  const b = e.target.closest('button[data-act]'); if (!b) return;
  const act = b.dataset.act;
  if (act === 'dismiss') { msg(''); $('pp-h').focus(); return; }   // the message goes; focus to the Run Actions heading
  if (act === 'notes') {                                         // a session's notes, read-only, in the pop-up box
    const r = (st.sessions || []).find(x => String(x.id) === b.dataset.id); if (!r) return;
    return notesBox(tc('Notes: ' + r.label) + (r.name ? ' · ' + r.name : ''), r.notes || '', b, String(r.id));
  }
  if (act === 'clear') {                                         // "Clear this PDF's files": then the home page
    const c = st.clear; if (!c) return;
    const v = await clearDlg(c, b); if (!v) return;
    try {
      const [code, r] = await api(API + '/clear', v);
      if (code !== 200) return msg(r.error || 'The files were not cleared.', false, true);
      location.assign(r.location || '/'); return;
    } catch (e) { return msg('The app is not running. ' + START, false, true); }
  }
  if (act === 'prune') {                                         // "Clean up space": select in the dialog, then remove exactly those
    const p = st.prune; if (!p) return;
    const v = await pruneDlg(p, b); if (!v) return;
    try {
      const [c, r] = await api(API + '/remove-older-pdfs', { by: v.by, chosen: v.chosen });
      if (c !== 200) return msg(r.error || 'The PDFs were not removed.', false, true);
      msg('Removed ' + r.removed + ' PDF' + (r.removed === 1 ? '' : 's') + ' (' + (r.bytes / 1e6).toFixed(1) + ' MB freed). ' + (r.removed === 1 ? 'Its record and decisions are' : 'Their records and decisions are') + ' kept in "Session History".', true, true);
      return poll(true);
    } catch (e) { return msg('The app is not running. ' + START, false, true); }
  }
  if (act === 'ai-estimate' || act === 'ai-check' || act === 'ai-ask-estimate' || act === 'ai-ask') {   // the AI check of a hand edit: a free estimate, then its own Spend (#179: the same for the reviewer's requests)
    b.disabled = true;
    try {
      const body = act === 'ai-check' ? { fingerprint: b.dataset.fp } : act === 'ai-ask-estimate' ? { asks: askList(askCur) } :
        act === 'ai-ask' ? { fingerprint: b.dataset.fp, asks: askList(askCur) } : {};
      const [c, r] = await api(API + '/' + act, body);
      if (c !== 202) { b.disabled = false; return msg(r.error || 'The app refused this.', false, true); }
      await poll(true); const hd = $('jh-' + r.job.id); if (hd) hd.focus(); return;
    } catch (e) { b.disabled = false; return msg('The app is not running. ' + START, false, true); }
  }
  if (act === 'ocr-lang-cancel') {                               // #211: nothing is sent; the offer goes back to its button
    aiLangCancelled = b.dataset.fp; msg('Nothing was sent.', true, true); await poll(true);
    const f = $('pp-ai-lang'); if (f) f.focus(); return;
  }
  if (act === 'ocr-lang-estimate' || act === 'ocr-lang') {     // #211: a free estimate, then its own Spend with the estimate shown
    b.disabled = true;
    try {
      const [c, r] = await api(API + '/' + act, act === 'ocr-lang' ? { fingerprint: b.dataset.fp } : {});
      if (c !== 202) { b.disabled = false; return msg(r.error || 'The app refused this.', false, true); }
      aiLangCancelled = null;
      await poll(true); const hd = $('jh-' + r.job.id); if (hd) hd.focus(); return;
    } catch (e) { b.disabled = false; return msg('The app is not running. ' + START, false, true); }
  }
  if (act === 'bring-start') {                                   // an edited copy brought back but never run: run its review stop
    b.disabled = true;
    try {
      const [c, r] = await api(API + '/bring-back', { resume: b.dataset.label });
      if (c !== 202) return msg(r.error || 'The app refused this.', false, true);
      await poll(true); const hd = $('jh-' + r.job.id); if (hd) hd.focus(); return;
    } catch (e) { return msg('The app is not running. ' + START, false, true); }
    finally { b.disabled = false; }
  }
  if (act === 'bring-back') {                                    // the dialog sends it; on 202 the job's card takes focus
    const j = await bringDlg(st, b); if (!j) return;
    msg('The edited PDF is coming back as a new run. When it is ready, open it under "Edited Copies".', true, true);
    await poll(true); const hd = $('jh-' + j.id); if (hd) hd.focus(); return;
  }
  msg('');                                                       // any other panel button clears the message too
  if (act === 'reload') { location.replace(location.pathname + '?landed=1'); return; }
  if (act === 'credit') {                                        // U8: "Check credit again" (free: no book content is sent)
    b.disabled = true;
    try {
      const r = await fetch('/api/credit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      const d = await r.json().catch(() => ({}));
      await poll(true);
      live(d.usd != null ? 'Credit checked: ' + credit(d.usd, d) + '.' : 'The credit still couldn\'t be checked.');
      const f = $('pp-spend') || $('pp-credit'); if (f) f.focus();
    } catch (err) { msg('The app is not running. ' + START + ' Then try again.', false, true); }
    b.disabled = false;
    return;
  }
  if (act === 'ai-retry' || act === 'ai-retry-estimate') {       // #151: "Ask the AI again" (with the estimate shown) or its new estimate
    b.disabled = true;
    try {
      const [s, r] = await api(API + '/' + act, act === 'ai-retry' ? { fingerprint: st.held && st.held.retry ? st.held.retry.fingerprint : '' } : {});
      if (s !== 202) return msg(r.error || 'The app refused this', false, true);
      quiet = true;
      await poll(true);
      const hd = $('jh-' + r.job.id); if (hd) hd.focus();
    } catch (err) { msg('The app is not running. ' + START + ' Then try again.', false, true); }
    finally { b.disabled = false; }
    return;
  }
  if (act === 'review-without') {                                // #151: a name, then the review can start
    const by = await withoutDlg(b); if (!by) return;
    try {
      const [s, r] = await api(API + '/review-without', { by });
      if (s !== 200) return msg(r.error || 'The app refused this', false, true);
      await poll(true);
      live('The review can start without the missing suggestions: "Open the review page".');
      const f = $('pp-review') || $('pp-cur'); if (f) f.focus();
    } catch (err) { msg('The app is not running. ' + START + ' Then try again.', false, true); }
    return;
  }
  if (act === 'dict-estimate') {                                  // #162: free re-estimate with updated Dictionary Language Rule settings
    const fs = $('pp-dict-est'); if (!fs) return;
    const scopeEl = fs.querySelector('input[name=pp-dict-scope]:checked');
    const scope = scopeEl ? scopeEl.value : 'entries';
    const lang = ($('pp-dict-lang') || {}).value || '';
    const brackets_ai = !!($('pp-dict-brackets') || {}).checked;
    b.disabled = true;
    try {
      const [s, r] = await api(API + '/dict-estimate', { scope, lang, brackets_ai });
      if (s !== 200) { b.disabled = false; return msg(r.error || 'The estimate could not be updated.', false, true); }
      msg('Estimate updated.', true, true);
      await poll(true);
    } catch (err) { b.disabled = false; msg('The app is not running. ' + START + ' Then try again.', false, true); }
    return;
  }
  if (['spend', 'estimate', 'dismiss', 'retry', 'replay', 'language'].includes(act)) {   // off from the click until the app answers (after any question first)
    if (act !== 'replay' && act !== 'language') b.disabled = true;
    try {
      let s, r;
      if (act === 'language') {                                 // D4: the answer, then the estimate again
        const v = $(b.dataset.sel).value;
        if (!v) { msg('Choose a language first.', false, true); $(b.dataset.sel).focus(); return; }
        const q = st.language, stop = !!(q && q.kind === 'reocr' && q.stopped);
        const choice = stop && v !== 'keep' ? rereadChoice(q.reread, b.dataset.sel) : {};
        if (stop) {
          const sel = $(b.dataset.sel), name = sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text : v;
          if (choice.scope === 'pages' && !choice.pages) { msg('Enter at least one page to read again, or choose "The whole PDF".', false, true); $(b.dataset.sel + '-pages').focus(); return; }
          if (!await stopConfirm(q, v, name, b, choice)) return;
        }
        b.disabled = true;
        [s, r] = await api(API + '/language', { lang: v, ...(stop ? { confirmed: true, ...choice } : {}) });   // review 10 F6; #227: the pages
        if (s === 200 && r.kept) { msg('The existing OCR text is kept.', true, true); return poll(true); }   // #121: no job
      } else if (act === 'spend') {
        [s, r] = await api(API + '/spend', { kind: 'workorder', fingerprint: st.estimate.fingerprint });
      } else if (act === 'replay') {
        if (!await confirmDlg('New run from the saved reply?', 'A new run of this book is made from its saved AI reply, free, and stops for your review. This run stays as it is.', 'Make the new run', b)) return;
        b.disabled = true;
        [s, r] = await api(API + '/replay', { label: st.replay.label });
        if (s === 202 && r.location) { location.assign(r.location); return; }
      } else [s, r] = await api(API + '/' + act, {});
      if (act === 'dismiss') { if (s !== 200) return msg(r.error || 'The app refused this', false, true); msg('Dismissed: nothing was sent.', true, true); return poll(true); }
      if (s !== 202) return msg(r.error || 'The app refused this', false, true);
      quiet = true;
      await poll(true);
      const hd = $('jh-' + r.job.id); if (hd) hd.focus();
      if (act === 'spend') land = { id: 'jh-' + r.job.id, moved: false, done: false };   // where the Spend left focus (03 §14)
    } catch (err) { msg('The app is not running. ' + START + ' Then try again.', false, true); }
    finally { b.disabled = false; }                               // refused: on again, with focus on the message
    return;
  }
  const lockBtn = act === 'review' || act === 'ocr';
  if (lockBtn) { if (b.disabled) return; b.disabled = true; }
  try {
    let s, r;
    if (act === 'stop') {
      const open = st.open ? cap(sn(st.open.id)) : 'The session', ocr = st.live_review && st.live_review.kind === 'ocr';
      [s, r] = await api(API + '/stop', {}); if (s !== 200) return msg(r.error || 'Stop failed', false, true);
      msg(ocr ? 'The OCR Text Review page is closed without a verdict.'
              : st.waiting ? 'The review page is closed. Your choices so far are saved: select "Open the review page" to pick up where you left off.'
              : 'The review page is closed. ' + open + ' stays open. Select "Continue review" to pick up where you left off.', true, true); return poll();
    }
    if (act === 'stop-other') {                                  // a review page the app did not start (a terminal's): asks first
      if (!await confirmDlg('Stop the other review?', 'The other review\'s session stays open; nothing is lost.', 'Stop the other review', b)) return;
      [s, r] = await api(API + '/stop-other', {}); if (s !== 200) return msg(r.error || 'Stop failed', false, true);
      msg('The other review is stopping. Its session stays open: "Continue review" carries it on here.', true, true); return poll(true);
    }
    if (act === 'discard') {                                     // asks first; nothing is deleted, the current result stays
      const n = sn(st.open.id);
      if (!await confirmDlg('Discard ' + n + '?', 'Its choices are kept in "Session History" as abandoned; the current result (' +
                            sn(st.current.id) + ') doesn\'t change.', 'Discard ' + n, b)) return;
      [s, r] = await api(API + '/discard', {}); if (s !== 202) return msg(r.error || 'Discard failed', false, true);
      for (let i = 0; i < 30; i++) {                             // a moment: it only marks the session
        await poll(true); const j = (st.jobs || []).find(x => x.id === r.job.id);
        if (j && j.status !== 'queued' && j.status !== 'running') {
          return j.status === 'done' ? msg(cap(n) + ' is discarded: its choices are kept in "Session History" as abandoned.', true, true)
                                     : msg(cap(n) + ' could not be discarded: ' + (j.reason || j.status), false, true);
        }
        await new Promise(res => setTimeout(res, 500));
      }
      return;
    }
    if (act === 'apply') { [s, r] = await api(API + '/apply', {}); }
    else if (act === 'ocr') {
      [s, r] = await api(API + '/ocr', {});
      if (s === 202) { want = 'review'; wantAt = Date.now(); wantPart = b.dataset.part || ''; }  // goes to the OCR page when it is up, as Review again does
    }
    else {
      const body = { from: b.dataset.from || null };
      if (st.open && b.dataset.from) {
        if (!await confirmDlg('Start a new session?', abandonText(st.open, b.dataset.from), 'Mark it abandoned and start', b)) return;
        body.discard_open = true;
      }
      [s, r] = await api(API + '/review', body);
      if (s === 202) { want = 'review'; wantAt = Date.now(); wantPart = ''; }
    }
    if (s !== 202) return msg(r.error || 'The app refused this', false, true);
    quiet = true;                                                // set after this click's own keydown/pointerdown
    await poll(true);
    const hd = $('jh-' + r.job.id); if (hd) hd.focus();
  } catch (err) { msg('The app is not running. ' + START + ' Then try again.', false, true); }
  finally { if (lockBtn && b.isConnected) b.disabled = false; }
});
box.addEventListener('change', rereadKeep); box.addEventListener('input', rereadKeep);   // #227
box.addEventListener('change', e => {                            // #162: require "Update estimate" when Dictionary Language Rule settings change
  const fs = $('pp-dict-est'); if (!fs || !fs.contains(e.target)) return;
  const scopeEl = fs.querySelector('input[name=pp-dict-scope]:checked');
  const scope = scopeEl ? scopeEl.value : 'entries';
  const lang = ($('pp-dict-lang') || {}).value || '';
  const brk = ($('pp-dict-brackets') || {}).checked ? '1' : '0';
  const dirty = scope !== (fs.dataset.scope || '') || lang !== (fs.dataset.lang || '') || brk !== (fs.dataset.brk || '0');
  const note = $('pp-dict-dirty'); if (note) note.hidden = !dirty;
  const sp = $('pp-spend'); if (sp) sp.disabled = dirty;
});

// ---------------------------------------------------------------- following the jobs
function announce(s) {
  for (const j of s.jobs || []) {
    const key = j.status + '|' + (j.step ? j.step.words : '') + '|' + (j.url || '') + '|' + !!j.past_finish;
    const was = seen[j.id]; seen[j.id] = key;
    if (!primed || was === key) continue;
    const t = cap(j.action || j.title) + (j.run_name ? ' (' + j.run_name + ')' : '');   // the action and the run's plain name (never its folder label)
    const low = x => x.charAt(0).toLowerCase() + x.slice(1);
    if (ended(j) && !newResult && SHOWN && s.current && s.current.id !== SHOWN) {    // one message, not two in a row
      newResult = true; live(t + ': ' + low(jobWords(j)) + '. New result ready: ' + s.current.label + '. "Show the new result" loads it.'); continue;
    }
    if (ended(j) || j.status === 'failed' || j.status === 'interrupted') live(t + ': ' + low(jobWords(j)) + (j.reason ? '. ' + j.reason : ''));
    else if (person(j) && j.url && !j.past_finish && (!was || !was.includes(j.url))) live(t + ': the ' + (j.kind === 'ocr' ? 'OCR Text Review page' : 'review page') + ' is ready');
    else if (j.step) live(t + ': ' + stepWords(j));
    else if (j.status === 'running' && (!was || was.startsWith('queued'))) live(t + ': started');
  }
  primed = true;
}

// #227: the page header's facts ("AI Cost" among them) as the run goes on, in server.py app_header()'s markup: only a fact
// that changed is replaced, so nothing else on the page moves and focus stays where it is
function headFacts(s) {
  const dl = document.querySelector('header.pp-run-hd dl.hd-facts'); if (!dl || !s.facts) return;
  const t = document.createElement('dl');
  t.innerHTML = s.facts.map(([k, v, n]) => '<div class="hd-f' + (k === 'Source PDF' ? ' hm-file' : '') + '"><dt>' + esc(k) + '</dt><dd>' + esc(v) +
    (n ? '<span class="hd-n">' + esc(n) + '</span>' : '') + '</dd></div>').join('');
  const was = [...dl.children], now = [...t.children];
  if (was.length !== now.length) dl.replaceChildren(...now);
  else was.forEach((x, i) => { if (x.outerHTML !== now[i].outerHTML) x.replaceWith(now[i]); });
}

// what the batch's side list says about this PDF is made of these: its release status and its jobs
const nowKey = s => JSON.stringify([(s.manual || {}).status, (s.manual || {}).newer, (s.jobs || []).map(j => [j.id, j.status])]);
async function poll(force) {
  clearTimeout(timer);
  let s, b;
  if (first && first.run) { [s, b] = [200, first.run]; first = null; }   // the page's own first answer: no wait
  else {
    first = null;
    try { [s, b] = await api(API); }
    catch (e) {                                                  // no answer at all: the app is not running
      banner('pp-offline', 'The app is not running, so this page cannot start or follow jobs; jobs already running carry on. ' + START);
      offline = true;
    }
  }
  if (s !== undefined) {
    if (offline) { offline = false; banner('pp-offline', null); live('The app is running again.'); }
    if (s !== 200) { if (!failing) banner('pp-error', 'This run cannot be read by the app (' + (b.error || 'HTTP ' + s) + '): it may have been moved or removed. Reload the page to try again.'); failing = true; }
    else {
      if (failing) { failing = false; banner('pp-error', null); }
      const before = st; st = b;
      headFacts(b);
      const focusWas = document.activeElement && document.activeElement.id;   // before a redraw replaces the job card
      if (ocrSeen === undefined) ocrSeen = b.ocr ? b.ocr.recorded : null;
      announce(b);
      followUp(b);
      if (before && nowKey(before) !== nowKey(b) && window.Pdfrem.batchNow) window.Pdfrem.batchNow();   // the batch's side list says the same, at once
      const go = firstResult(b);                                 // asked before the redraw, which would remove a field in use
      if (force || JSON.stringify(before) !== JSON.stringify(b)) render();
      if (go) { location.replace(location.pathname + '?landed=1'); return; }   // as "Show the result" loads it
      landed(b, land && focusWas && !$(focusWas) && land.id === 'pp-cur' ? 'pp-cur' : focusWas);
      syncCards(b);
    }
  }
  const busy = st && ((st.jobs || []).some(j => j.status === 'queued' || j.status === 'running') || st.live_review);
  timer = setTimeout(poll, busy ? 1000 : 5000);
}
function banner(id, text) {                                     // one banner per kind, announced once when it appears
  const o = $(id);
  if (!text) { if (o) o.remove(); return; }
  if (o) return;
  const p = document.createElement('p'); p.id = id; p.className = 'pp-offline'; p.textContent = text;
  const row = box.parentElement && box.parentElement.classList.contains('toprow') ? box.parentElement : null;
  if (row) row.before(p); else box.prepend(p);                     // Patrick (07): above the whole top row, across both boxes
  live(text);
}

// Whether the page loads the run's first result now, by itself (Patrick, 2026-12-22). Only from the page that waits for it
// (WAITING: no report on screen), only once the result is complete (its job ended well, nothing running or waiting, no
// lock), and never while something on the page is in use. Decided once: when something was in use then, "Show the result" stays.
function firstResult(s) {
  if (!WAITING || firstDone || s.mode !== 'finished' || !s.review_html || s.lock || s.live_review) return false;
  const js = s.jobs || [], last = js[js.length - 1];
  if (js.some(j => j.status === 'queued' || j.status === 'running') || (last && !ended(last))) return false;
  firstDone = true;
  return !inUse();
}
// An open dialog or notes box, focus in a field, a field changed and not sent, or text selected
function inUse() {
  const a = document.activeElement, sel = window.getSelection && getSelection();
  return !!document.querySelector('dialog[open]') || !!(a && a.matches('input, select, textarea, [contenteditable]')) || !!(sel && !sel.isCollapsed) ||
    [...box.querySelectorAll('input, select, textarea')].some(f => f.tagName === 'SELECT' ? f.selectedIndex !== Math.max(0, [...f.options].findIndex(o => o.defaultSelected))
      : f.type === 'checkbox' || f.type === 'radio' ? f.checked !== f.defaultChecked : f.value !== f.defaultValue);
}

// When a Spend's run stops for review (03 §14, Patrick 2026-11-05): focus moves to "Open the review page" only when focus is
// still where the panel put it after the Spend click (by its id: the card is redrawn while polling) and no key or pointer
// has been pressed since; otherwise the page announces it and shows the button (docs/app-run-page.md: focus stays where it is).
function landed(s, focusWas) {
  if (!land || land.done) return;
  if (s.mode === 'waiting' && s.waiting && !s.waiting.reviewed) {
    if (!$('pp-review')) return;                                  // its job is still finishing: the button comes with the next poll
    land.done = true;
    const ready = (s.no_model ? 'The edited PDF is' : 'The AI\'s decisions are') + ' ready for your review: "Open the review page".';   // #203
    if (!land.moved && focusWas === land.id && $('pp-review')) { $('pp-review').focus(); live(ready); }
    else live(ready);
  } else if (s.mode === 'finished' && !running(s)) { land.done = true; live('The run has finished: "Show the result" loads it.'); }
}

function followUp(s) {
  const lr = s.live_review;
  if (want === 'review' && lr && lr.url && !lr.past_finish) {
    want = null;
    if (quiet && Date.now() - wantAt < 30000) { location.assign(lr.url + wantPart); return; }   // right after the person's Review again
    live('The review page is ready: "Open the review page".');
  }
  if (want === 'result') {                                     // the page the person's Finish opened: focus its job's heading
    const j = (s.jobs || []).slice().reverse().find(x => x.kind === 'review' || x.kind === 'apply');
    want = null; history.replaceState(null, '', location.pathname);
    if (j) setTimeout(() => { const hd = $('jh-' + j.id) || $('pp-cur'); if (hd) hd.focus(); }, 0);   // the waiting page has one line, not a card, until the apply starts
    const list = (s.waiting || s).dropped;                       // the review page closed at once: said here, and shown on the page
    if (list && list.length && (s.waiting || s.applying || s.unapplied)) live(droppedWords(s, list));
  }
  if (want === 'ocr') {                                        // Finish OCR review: the job's heading once its page has closed
    const j = (s.jobs || []).slice().reverse().find(x => x.kind === 'ocr');
    if (!j || j.status !== 'running') {
      want = null; history.replaceState(null, '', location.pathname);
      if (s.ocr && s.ocr.verdict) live('OCR verdict recorded: ' + s.ocr.verdict + '. The report on this page includes it.');
      setTimeout(() => { const hd = j && $('jh-' + j.id); (hd || $('pp-cur')).focus(); }, 0);   // a finished job is one line: the result's heading
    }
  }
  if (!newResult && SHOWN && s.current && s.current.id !== SHOWN) {   // a new result with no job end seen here (a terminal apply)
    newResult = true; live('New result ready: ' + s.current.label + '. "Show the new result" loads it.');
  }
}

if (q.get('landed') === '1' || q.get('opening')) history.replaceState(null, '', location.pathname);
if (!setup) api('/api/setup').then(([s, b]) => { if (s === 200) { setup = b; if (st) render(); } }).catch(() => {});
window.Pdfrem.strip = () => { if (st && !WAITING) renderStrip(st); };   // as render() draws it
poll(true).then(() => {
  if (q.get('landed') === '1') { const h = $('pp-cur'); if (h) h.focus(); }
  if (q.get('opening')) { const h = $('jh-' + q.get('opening')); if (h) h.focus(); }      // from a previous result's bar
});
}

const P = window.Pdfrem = window.Pdfrem || {};
P.panel = startPanel; P.version = startVersion; P.strip = P.strip || (() => {});
})();
