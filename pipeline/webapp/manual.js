/* webapp/manual.js: the evaluation page (webapp/manualpage.py builds it; issue #38, stage 2). Two parts, one shown at a
   time, each a form: its answers are saved by themselves about a second after each change (one save at a time; the browser
   keeps a copy too), and "Record …" sends them to review/manual.py, the one writer. The rules are the server's
   (lib/release.py validate()): a refused Record comes back with each problem tied to its field, shown under it and in a
   summary that takes focus. The page itself marks a note as required, and opens it, when the choice asks for one, and
   counts what is left. On a run made from a hand-edited PDF, Start from These Notes also copies from the results of the
   run it came from (#99). Notes are copied, never a result or "Checked By".

   Accessibility (WCAG 2.1 AA): real inputs, radio groups in fieldsets with legends, errors tied to their fields
   (aria-describedby, aria-invalid), one polite live region and one alert (a failed save, a refusal); the save status is
   not announced; focus moves only after the person's own action, and to a message or the error summary. */
(() => {
'use strict';
// 15 (Patrick, 2026-11-11: page changes in one step): this script is loaded in the head and only defines. The page's data
// comes before the forms, and the page calls Pdfrem.checks() right after each form, so each one is filled (a draft kept in
// this browser, the notes each choice requires) while the page is read, before its first frame. Each call sets up the
// forms read so far that are not set up yet; the page-wide parts are set up once, at the first call.
const $ = id => document.getElementById(id);
const START = 'To start the app again, open a terminal in the project\'s pipeline folder and type python3 app.py; this page then works again.';
const say = (id, t) => { const l = $(id); l.textContent = ''; setTimeout(() => { l.textContent = t; }, 50); };
const live = t => say('mc-live', t), alarm = t => say('mc-alert', t);
async function post(path, body) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  let b = {}; try { b = await r.json(); } catch (e) {}
  return [r.status, b];
}
const store = { get(k) { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } },
                set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} },
                del(k) { try { localStorage.removeItem(k); } catch (e) {} } };
const many = (n, one, more) => n + ' ' + (n === 1 ? one : more || one + 's');
let D = null, API = null, leaving = false, once = false;
document.documentElement.classList.add('js');                   // evaluation.css: one part at a time and the progress bar, only with the script

// ---------------------------------------------------------------- the part shown (the switcher; the other part keeps its answers)
let part = null;
const partLink = key => document.querySelector('.mc-switch a[data-part="' + key + '"]');
function showPart(key) {
  part = key;
  for (const [k, cfg] of Object.entries(D.sections)) {
    const s = $(cfg.id), a = partLink(k);
    if (s) s.classList.toggle('mc-off', k !== key);              // at the first call the second part is not read yet: the next call does it
    if (a) { if (k === key) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); }
  }
}
function partOfHash() {                                          // #pac, #screen-reader, or something inside one of them
  let id = ''; try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) {}
  if (!id) return null;
  const t = $(id), hit = Object.entries(D.sections).find(([, cfg]) => cfg.id === id || (t && $(cfg.id) && $(cfg.id).contains(t)));
  return hit ? hit[0] : null;
}

const secs = [];
function start() {
if (!D) {
  D = JSON.parse($('mc-data').textContent);
  API = '/api/run/' + D.run.split('/').map(encodeURIComponent).join('/');
  store.del('checks:by');                                       // names are never prefilled (Patrick, 2026-11-01): an old remembered one goes
  part = (document.querySelector('.mc-switch a[aria-current]') || { dataset: {} }).dataset.part || Object.keys(D.sections)[0];
  if (window.PdfremCard && $('mc-card')) window.PdfremCard($('mc-card'));   // the scorecard's folding areas and "View Full Results"
}
showPart(partOfHash() || part);
for (const [key, cfg] of Object.entries(D.sections)) {
  const form = document.querySelector('form[data-section="' + key + '"]'); if (!form || form.dataset.mcOn) continue;
  form.dataset.mcOn = '1';                                      // set up once, at the first call after it
  const sec = { key, cfg, form, p: cfg.p, ls: 'checks:' + D.run + ':' + key, saved_at: cfg.draft_saved_at || null,
                dirty: false, inflight: false, again: false, timer: null, unsaved: false };   // unsaved: the last save failed
  secs.push(sec);
  const found = new Set(cfg.items.filter(i => i.found).map(i => i.key)), failedLast = new Set(cfg.failed_last || []);
  const rows = [...form.querySelectorAll('tr[data-item]')], label = {};
  cfg.items.forEach(i => { label[i.key] = i.label; });
  const row = k => rows.find(tr => tr.dataset.item === k);
  const chosen = tr => { const r = tr.querySelector('input[type=radio]:checked'); return r ? r.value : ''; };
  const noteOf = tr => tr.querySelector('textarea[data-note]');
  const required = tr => noteOf(tr).getAttribute('aria-required') === 'true';

  sec.collect = () => {
    const d = { by: '', fields: {}, items: {}, notes: '' };
    form.querySelectorAll('[data-field]').forEach(el => {
      const f = el.dataset.field;
      if (f.startsWith('fields.')) d.fields[f.slice(7)] = el.value; else d[f] = el.value;
    });
    rows.forEach(tr => { d.items[tr.dataset.item] = { result: chosen(tr), note: noteOf(tr).value }; });
    return d;
  };
  sec.fill = (d, results) => {                                  // results false: versions, pages and notes only, never "Checked By"
    form.querySelectorAll('[data-field]').forEach(el => {
      const f = el.dataset.field, v = f.startsWith('fields.') ? (d.fields || {})[f.slice(7)] : d[f];
      if (results || f !== 'by') el.value = v || '';
    });
    marked = null;
    rows.forEach(tr => {
      const it = (d.items || {})[tr.dataset.item] || {};
      tr.querySelectorAll('input[type=radio]').forEach(r => { r.checked = results && r.value === it.result; });
      noteOf(tr).value = it.note || ''; opened.delete(tr);
      need(tr);
    });
    progress();
  };
  // a note required by the choice: Fail; Not Applicable on a thing the pipeline found; Pass after a Fail on this version.
  // Its field is then open, with the reason in its label; `tell`: the person just made the choice, so it is said once too
  function need(tr, tell) {
    const k = tr.dataset.item, v = chosen(tr), was = required(tr);
    const why = v === 'fail' ? '(required)' : v === 'na' && found.has(k) ? '(required: say why it does not apply)' :
                v === 'pass' && failedLast.has(k) ? '(required: say what changed)' : '(optional)';
    tr.querySelector('[data-req-for]').textContent = why;
    noteOf(tr).setAttribute('aria-required', why === '(optional)' ? 'false' : 'true');
    tr.classList.toggle('mc-req', why !== '(optional)');
    noteBox(tr);
    if (tell && !was && required(tr)) live('A note is now required for "' + label[k] + '"' + (why === '(required)' ? '' : ': ' + why.slice(11, -1)) + '.');
  }
  // a check's note field: open while it is required; else as the person left it, or open when it holds text
  const opened = new Map();                                      // row → true or false: opened or closed by the person
  function noteBox(tr) {
    const text = !!noteOf(tr).value.trim(), b = tr.querySelector('.mc-nt'), must = required(tr);
    const open = must || (opened.has(tr) ? opened.get(tr) : text);
    $(b.getAttribute('aria-controls')).hidden = !open; b.hidden = must; b.setAttribute('aria-expanded', String(open));
    b.firstElementChild.textContent = open ? 'Hide the Note' : text ? 'Show the Note' : 'Add a Note';
  }
  const openNote = tr => { opened.set(tr, true); noteBox(tr); };

  // ---------------------------------------------------------------- what is left (the bar, the areas' counts, the switcher)
  const record = form.querySelector('button[type=submit]');
  const dock = form.querySelector('.mc-dock'), nextB = dock.querySelector('[data-next]');
  const wants = tr => !chosen(tr) || (required(tr) && !noteOf(tr).value.trim());
  function progress() {
    const done = rows.filter(chosen).length, issues = rows.filter(tr => chosen(tr) === 'fail').length;
    const notes = rows.filter(tr => required(tr) && !noteOf(tr).value.trim()).length;
    dock.querySelector('.mc-count b').textContent = done + ' of ' + rows.length;
    dock.querySelector('.mc-left').textContent = [issues ? many(issues, 'issue') + ' noted' : '', notes ? many(notes, 'note') + ' still required' : ''].filter(Boolean).join(' · ');
    dock.querySelector('.mc-meter i').style.width = 100 * done / rows.length + '%';
    form.querySelectorAll('.mc-n').forEach(s => {
      const ks = s.dataset.area.split(' '); s.textContent = ks.filter(k => chosen(row(k))).length + ' of ' + ks.length;
    });
    const a = partLink(key);
    if (a && !cfg.done) a.querySelector('.mc-ps').textContent = done + ' of ' + rows.length + ' Checks';
    const [t, words] = nextUp();
    nextB.textContent = words; nextB.hidden = !t;
    bulk();
  }
  // the next thing to do, in the page's order: a check with no result or no required note, a required field, then Record
  function nextUp() {
    const tr = rows.find(wants);
    if (tr) return [chosen(tr) ? noteOf(tr) : tr.querySelector('input[type=radio]'), 'Next Unfinished Check'];
    const f = [...form.querySelectorAll('.mc-sign [aria-required="true"]')].find(x => !x.value.trim());
    if (f) return [f, 'Go to "' + form.querySelector('label[for="' + f.id + '"]').textContent.trim() + '"'];
    return record.disabled ? [null, ''] : [record, 'Go to "' + record.textContent + '"'];
  }
  nextB.addEventListener('click', () => {
    const [t] = nextUp(); if (!t) return;
    (t.closest('tr') || t).scrollIntoView({ block: 'center' }); t.focus({ preventScroll: true });
  });
  // a field reached with the keyboard is wholly above the bar (the browser brings only a note's first line into view). Never
  // on a click of a choice: the page would move under it
  form.addEventListener('focusin', e => requestAnimationFrame(() => {
    const t = e.target; if (dock.contains(t) || !t.matches(':focus-visible')) return;
    const over = (t.closest('label') || t).getBoundingClientRect().bottom + 8 - dock.getBoundingClientRect().top;
    if (over > 0) scrollBy(0, over);
  }));

  // ---------------------------------------------------------------- "Not Applicable" in one step, for the checks the record
  // shows this book has nothing for, and only those with no result yet. Undo takes back what it set and nothing else
  const bulkBox = $(sec.p + '-bulk'), can = cfg.items.filter(i => i.bulk).map(i => i.key);
  let marked = null;
  function bulk() {
    if (!bulkBox) return;
    const t = bulkBox.querySelector('p'), b = bulkBox.querySelector('button');
    if (marked) marked = marked.filter(k => chosen(row(k)) === 'na');
    if (marked && marked.length) {
      t.textContent = many(marked.length, 'check was', 'checks were') + ' marked "Not Applicable": ' + marked.map(k => label[k]).join(', ') + '.';
      b.textContent = 'Undo'; bulkBox.hidden = false; return;
    }
    const ks = can.filter(k => !chosen(row(k)));
    t.textContent = 'This book has nothing to check for ' + ks.map(k => label[k]).join(', ') + '.';
    b.textContent = 'Mark ' + many(ks.length, 'Check') + ' as Not Applicable'; bulkBox.hidden = !ks.length;
  }
  if (bulkBox) bulkBox.querySelector('button').addEventListener('click', () => {
    const undo = marked && marked.length, ks = undo ? marked : can.filter(k => !chosen(row(k)));
    ks.forEach(k => { const tr = row(k); tr.querySelector('input[value=na]').checked = !undo; need(tr); });
    marked = undo ? null : ks;
    progress(); sec.changed();                                   // the same button stays under the person's focus: Undo, or the offer again
    live(undo ? many(ks.length, 'check has', 'checks have') + ' no result again.' : many(ks.length, 'check') + ' marked "Not Applicable".');
  });

  form.addEventListener('click', e => {
    const tr = e.target.closest('tr[data-item]'); if (!tr) return;
    if (e.target.closest('.mc-nt')) {                            // "Add a Note", "Show the Note", "Hide the Note"
      const open = tr.querySelector('.mc-nt').getAttribute('aria-expanded') !== 'true';
      opened.set(tr, open); noteBox(tr); if (open) noteOf(tr).focus();
      return;
    }
    const use = e.target.closest('button[data-use]');            // "Use This Note": after what is there, never over the limit
    if (!use) return;
    const n = noteOf(tr), text = use.closest('.mc-prev').querySelector('.mc-pt').textContent, now = n.value.trimEnd(), err = $(n.id + '-err');
    const next = now ? now + ' ' + text : text;
    openNote(tr);
    if (now.includes(text)) live('This note is already in "Notes".');
    else if ([...next].length > D.note_max) {
      err.textContent = 'This note was not added: "Notes" holds up to ' + D.note_max.toLocaleString('en-US') + ' characters. Shorten it, then use the note again.';
      err.hidden = false; err.dataset.full = '1'; live(err.textContent);
    } else { n.value = next; progress(); sec.changed(); live('Note copied.'); }
    n.focus();
  });
  form.addEventListener('input', e => {                          // that message goes once the note is edited
    const err = e.target.matches('textarea[data-note]') && $(e.target.id + '-err');
    if (err && err.dataset.full) { delete err.dataset.full; err.hidden = true; err.textContent = ''; }
  });
  rows.forEach(tr => need(tr)); progress();

  const status = t => { $(sec.p + '-save').textContent = t; };
  sec.save = async () => {
    if (sec.inflight) { sec.again = true; return; }
    sec.inflight = true; sec.dirty = false; status('Saving…');
    let ok = false;
    try {
      const [c, b] = await post(API + '/checks/draft', { section: key, data: sec.collect(), saved_at: sec.saved_at, for_sha256: D.sha });
      ok = c === 200; sec.unsaved = !ok;
      // a save refused because Record went through first (409) is no news: the page is about to reload (G5)
      if (!ok) { status('Not saved'); if (!leaving && !sec.recording) alarm(b.error ? b.error : (b.errors || []).map(x => x.message).join(' ') || 'Your answers were not saved. Try again.'); }
    } catch (e) { sec.unsaved = true; status('Not saved'); if (!leaving && !sec.recording) alarm('Your answers could not be saved: the app is not running. ' + START); }
    sec.inflight = false;
    if (sec.again || sec.dirty) { sec.again = false; return sec.save(); }
    if (ok) status('All changes saved');
  };
  sec.changed = () => {
    sec.saved_at = new Date().toISOString(); sec.dirty = true;
    const kept = sec.collect(); delete kept.by;                  // the browser's copy carries no name either
    store.set(sec.ls, { data: kept, saved_at: sec.saved_at, for: D.sha });
    status('Saving…'); clearTimeout(sec.timer); sec.timer = setTimeout(sec.save, 1000);
  };
  form.addEventListener('input', () => { progress(); sec.changed(); });
  form.addEventListener('change', e => { if (e.target.type === 'radio') need(e.target.closest('tr'), true); progress(); sec.changed(); });
  sec.open = () => { const f = $(sec.p + '-again'); if (f) f.open = true; };   // "Record Again" on a part already completed

  // the browser's copy, when it is newer than the run's (same version, not older than a recorded check's tombstone)
  const mine = store.get(sec.ls);
  if (mine && mine.for === D.sha && (!sec.saved_at || mine.saved_at > sec.saved_at) && (!cfg.tombstone || mine.saved_at > cfg.tombstone)) {
    delete mine.data.by; sec.fill(mine.data, true); sec.open(); sec.saved_at = mine.saved_at; sec.save();   // an old copy's name is dropped
  } else status(cfg.has_draft ? 'All changes saved' : '');

  // ---------------------------------------------------------------- Record
  const errs = $(sec.p + '-errs');
  const target = f => $(sec.p + '-' + f.replace(/\./g, '-'));
  function clearErrors() {
    errs.hidden = true; errs.innerHTML = '';
    form.querySelectorAll('.mc-err').forEach(p => { p.hidden = true; p.textContent = ''; });
    form.querySelectorAll('[aria-invalid]').forEach(x => x.removeAttribute('aria-invalid'));
  }
  function showErrors(list, text) {
    errs.innerHTML = '<h4 id="' + sec.p + '-errs-h">' + (text ? 'Not Recorded' : 'Fix These Before Recording') + '</h4>' +
      (text ? '<p></p>' : '<ul></ul>');
    if (text) errs.querySelector('p').textContent = text;
    for (const x of list || []) {
      const t = target(x.field), li = document.createElement('li');
      if (t) {
        const a = document.createElement('a'); a.href = '#' + t.id; a.textContent = x.message; li.appendChild(a);
        const p = $(t.id + '-err'); if (p) { p.textContent = x.message; p.hidden = false; }
        if (t.matches('textarea[data-note]')) openNote(t.closest('tr'));   // never a problem in a closed field
        (t.tagName === 'FIELDSET' ? t.querySelectorAll('input[type=radio]') : [t]).forEach(el => el.setAttribute('aria-invalid', 'true'));
      } else li.textContent = x.message;
      errs.querySelector('ul').appendChild(li);
    }
    errs.hidden = false; errs.focus();
  }
  errs.addEventListener('click', e => {                          // a summary link: focus the field (a group: its first choice)
    const a = e.target.closest('a[href^="#"]'); if (!a) return;
    const t = $(a.getAttribute('href').slice(1)); if (!t) return;
    e.preventDefault(); if (t.matches('textarea[data-note]')) openNote(t.closest('tr'));   // the person may have closed it since
    t.scrollIntoView({ block: 'center' });
    (t.tagName === 'FIELDSET' ? (t.querySelector('input:checked') || t.querySelector('input')) : t).focus();
  });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    clearTimeout(sec.timer);                                     // no auto-save after this: Record carries the last draft time
    const b = form.querySelector('button[type=submit]'); if (b.disabled) return;
    b.disabled = true; clearErrors(); sec.recording = true;
    try {
      const [c, r] = await post(API + '/checks/record', { section: key, data: sec.collect(), shown_sha256: D.sha, draft_saved_at: sec.saved_at });
      if (c === 200) {
        store.del(sec.ls); sec.dirty = false; sec.unsaved = false; leaving = true;
        location.replace('checks?recorded=' + encodeURIComponent(key) + '#mc-msg'); return;   // this page's own address (35)
      }
      if (c === 400 && r.errors) showErrors(r.errors);
      else { showErrors([], r.error || 'The app refused this.'); alarm(r.error || 'The app refused this.'); }
    } catch (err) { showErrors([], 'The app is not running. ' + START + ' Your answers are kept in this browser.'); }
    b.disabled = false; sec.recording = false;
    if (sec.dirty) sec.save();                                   // not recorded: the auto-save cancelled above carries on
  });
}

if (once) return;                                              // the page-wide parts: once
once = true;

// ---------------------------------------------------------------- Start from These Notes (never the results)
document.addEventListener('click', e => {
  const b = e.target.closest('button[data-start]'); if (!b) return;
  const [key, which] = b.dataset.start.split(':'), sec = secs.find(x => x.key === key); if (!sec) return;
  // "draft": an unfinished one from a previous version; "p<i>": the run a hand-edited PDF came from (#99); else a previous result
  const d = which === 'draft' ? sec.cfg.start_draft : which[0] === 'p' ? (sec.cfg.parent_starts || [])[Number(which.slice(1))]
          : sec.cfg.starts[Number(which)]; if (!d) return;
  sec.fill(d, false); sec.open(); sec.changed();
  live('Versions, pages and notes copied. Enter your name in "Checked By" and choose each result again for this version.');
  const f = sec.form.querySelector('[data-field="by"]'); if (f) f.focus();
});

// the switcher: links to the two parts, shown one at a time. Focus goes to the part's heading, which says which one it is
document.addEventListener('click', e => {
  const a = e.target.closest('.mc-switch a[data-part]'); if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault(); showPart(a.dataset.part);
  const id = D.sections[a.dataset.part].id, h = $(id).querySelector('h2'); history.replaceState(null, '', '#' + id);
  h.focus({ preventScroll: true });
  const r = h.getBoundingClientRect(); if (r.top < 0 || r.bottom > innerHeight) h.scrollIntoView({ block: 'start' });
});
addEventListener('hashchange', () => { const k = partOfHash(); if (k && k !== part) { showPart(k); const t = $(location.hash.slice(1)); if (t) t.scrollIntoView(); } });

// a change not saved yet, or whose save failed: the browser's leave-page prompt (the browser's copy keeps it anyway)
addEventListener('beforeunload', e => { if (!leaving && secs.some(s => s.dirty || s.inflight || s.unsaved)) { e.preventDefault(); e.returnValue = ''; } });

// ---------------------------------------------------------------- "Available Downloads" (stage 3)
// the line under the picker says how the chosen version's files are marked; a shipped version has none: the line is hidden
// and the select no longer described by it (as panel.js dlMarked())
const dlv = $('mc-dlv');
function dlMarked() {
  const p = $('mc-dl-marked'), m = dlv.selectedOptions[0].dataset.marked;
  p.textContent = m; p.hidden = !m;
  if (m) dlv.setAttribute('aria-describedby', p.id); else dlv.removeAttribute('aria-describedby');
}
if (dlv) dlv.addEventListener('change', dlMarked);

if (new URLSearchParams(location.search).get('recorded')) {      // after Record: the message, then the plain address
  history.replaceState(null, '', location.pathname);
  const m = $('mc-msg'); if (m) m.focus();
}
}
const P = window.Pdfrem = window.Pdfrem || {}; P.checks = start;
})();
