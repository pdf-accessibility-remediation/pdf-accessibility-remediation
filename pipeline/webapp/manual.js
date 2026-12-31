/* webapp/manual.js: the evaluation page (webapp/manualpage.py builds it; issue #38, stage 2). Two parts, one shown at a
   time, each a form: its answers are saved by themselves about a second after each change (one save at a time; the browser
   keeps a copy of what is not saved yet), and "Record …" sends them to review/manual.py, the one writer. Every save and
   Record carries the mark (base_revision) of what this page showed for its part: when the part changed since, the server
   refuses, and the page stops trying, keeps the answers and offers them again after a reload. The rules are the server's
   (lib/release.py validate()): a refused Record comes back with each problem tied to its field, shown under it and in a
   summary that takes focus and can be dismissed. Every note is optional; a "Fail" opens its note, ready to write in. The
   page itself counts how far it is. On a run made from a hand-edited PDF, Start from these notes also copies from the results of the
   run it came from (#99). Notes are copied, never a result or "Checked By".

   Accessibility (WCAG 2.1 AA): real inputs, radio groups in fieldsets with legends, errors tied to their fields
   (aria-describedby, aria-invalid), one polite live region and one alert (a failed save, a refusal); the save status is
   not announced; focus moves only after the person's own action, and to a message or the error summary. */
(() => {
'use strict';
// 15 (Patrick, 2026-11-11: page changes in one step): this script is loaded in the head and only defines. The page's data
// comes before the forms, and the page calls Pdfrem.checks() right after each form, so each one is filled (a draft kept in
// this browser, the notes that are open) while the page is read, before its first frame. Each call sets up the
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
                set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } },
                del(k) { try { localStorage.removeItem(k); } catch (e) {} },
                drop(k, v) { if (JSON.stringify(store.get(k)) === JSON.stringify(v)) store.del(k); },   // only what this page read or wrote there: another tab may have changed it
                all(p) { try { return Object.keys(localStorage).filter(k => k === p || k.startsWith(p + ':')).map(k => [k, store.get(k)]); } catch (e) { return []; } } };
// each opening of the page keeps its own copy, so two tabs never write over each other's
const OPENED = Date.now().toString(36) + Math.random().toString(36).slice(2);
// a text as the server keeps it (review/core.py clean_text): the same characters left out, and only what Python counts as white space (never \s, which
// also holds U+FEFF) trimmed or, on one line, made one space
const SPACES = '[\\t\\n \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]+';
const RUNS = new RegExp(SPACES, 'g'), ENDS = new RegExp('^' + SPACES + '|' + SPACES + '$', 'g');
function kept(v, lines) {
  const s = String(v || '').replace(/\r\n?/g, '\n').replace(/[\u202a-\u202e\u2066-\u2069]/g, '').replace(/[\0-\x08\x0b-\x1f\x7f-\x9f]/g, '');
  return (lines ? s : s.replace(RUNS, ' ')).replace(ENDS, '');
}
// the answers alone, to compare: in one order, as manualpage.py answers() lists them, the empty ones and the name left out. Two are the same only
// when the server would store the same
const answers = d => JSON.stringify([Object.entries(d.fields || {}).map(([k, v]) => [k, kept(v)]).filter(([, v]) => v).sort(),
  Object.entries(d.items || {}).map(([k, i]) => [k, (i || {}).result || '', kept((i || {}).note)]).filter(([, r, n]) => r || n).sort(), kept(d.notes, true)]);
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

// whether the person last used a key (then a focused field is moved clear of the bar), not the mouse, and has not left the window since
let byKey = false;
addEventListener('keydown', () => { byKey = true; }, true);
for (const ev of ['pointerdown', 'blur']) addEventListener(ev, e => { if (ev !== 'blur' || e.target === window) byKey = false; }, true);

const secs = [];
function start() {
if (!D) {
  D = JSON.parse($('mc-data').textContent);
  API = '/api/run/' + D.run.split('/').map(encodeURIComponent).join('/');
  store.del('checks:by');                                       // names are never prefilled (Patrick, 2026-11-01): an old remembered one goes
  part = (document.querySelector('.mc-switch a[aria-current]') || { dataset: {} }).dataset.part || Object.keys(D.sections)[0];
  if (window.PdfremCard && $('mc-card')) window.PdfremCard($('mc-card'));   // the scorecard's folding areas and "View full results"
}
showPart(partOfHash() || part);
for (const [key, cfg] of Object.entries(D.sections)) {
  const form = document.querySelector('form[data-section="' + key + '"]'); if (!form || form.dataset.mcOn) continue;
  form.dataset.mcOn = '1';                                      // set up once, at the first call after it
  form.reset();                                                 // what is saved, never what the browser put back from before a reload: the copies below bring that
  const sec = { key, cfg, form, p: cfg.p, ls: 'checks:' + D.run + ':' + key + ':' + OPENED, saved_at: cfg.draft_saved_at || null,
                base: cfg.base_revision, stale: null,            // the mark of what this page shows; stale: why nothing more can be saved from it
                pend: null, doubt: false, copy: null, from: [],  // the save not answered yet, and whether it may be stored all the same; the browser's copy of what is not saved; the copies it came from
                dirty: false, inflight: false, again: false, timer: null, unsaved: false, recording: false };   // unsaved: the last save failed
  secs.push(sec);
  const rows = [...form.querySelectorAll('tr[data-item]')], label = {};
  cfg.items.forEach(i => { label[i.key] = i.label; });
  const row = k => rows.find(tr => tr.dataset.item === k);
  const chosen = tr => { const r = tr.querySelector('input[type=radio]:checked'); return r ? r.value : ''; };
  const noteOf = tr => tr.querySelector('textarea[data-note]');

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
      noteBox(tr);
    });
    progress();
  };
  const errs = $(sec.p + '-errs');
  let problems = [];                                             // what the last Record found: {field, li, t (its field), was (what it held)}
  // a check's note field, always optional: as the person left it, else open when it holds text or the check failed
  const opened = new Map();                                      // row → true or false: opened or closed by the person
  function noteBox(tr) {
    const text = !!noteOf(tr).value.trim(), b = tr.querySelector('.mc-nt');
    const open = opened.has(tr) ? opened.get(tr) : text || chosen(tr) === 'fail';
    $(b.getAttribute('aria-controls')).hidden = !open; b.hidden = false; b.setAttribute('aria-expanded', String(open));
    b.firstElementChild.textContent = open ? 'Hide the note' : text ? 'Show the note' : 'Add a note';
  }
  // "Pass" on a check the automated check could not confirm: the line saying it is recorded as the person's own check
  function ownLine(tr) { const p = tr.querySelector('.mc-own'); if (p) p.hidden = chosen(tr) !== 'pass'; }
  const openNote = tr => { opened.set(tr, true); noteBox(tr); };

  // ---------------------------------------------------------------- how far it is (the bar, the areas' counts)
  const dock = form.querySelector('.mc-dock');
  function progress() {
    rows.forEach(ownLine);
    const done = rows.filter(chosen).length, issues = rows.filter(tr => chosen(tr) === 'fail').length;
    dock.querySelector('.mc-count').textContent = done + ' of ' + rows.length + ' Checked' + (issues ? ' · ' + many(issues, 'Issue') + ' Noted' : '');
    dock.querySelector('.mc-meter i').style.width = 100 * done / rows.length + '%';
    form.querySelectorAll('.mc-n').forEach(s => {
      const ks = s.dataset.area.split(' '); s.textContent = ks.filter(k => chosen(row(k))).length + ' of ' + ks.length;
    });
    bulk();
  }
  // a field reached with the keyboard is wholly above the bar (the browser brings only a note's first line into view). Never
  // on a click of a choice, which would move the page under it, nor when the window is returned to, which focuses the field again
  form.addEventListener('focusin', e => { if (byKey) requestAnimationFrame(() => {
    const t = e.target; if (dock.contains(t) || !t.matches(':focus-visible')) return;
    const over = (t.closest('label') || t).getBoundingClientRect().bottom + 8 - dock.getBoundingClientRect().top;
    if (over > 0) scrollBy(0, over);
  }); });

  // ---------------------------------------------------------------- "Not Applicable" in one step, for the checks the record
  // shows this book has nothing for. The line and its button always stay: the button is for the checks with no result yet;
  // when they all have one, for those marked otherwise; and once there is nothing left to mark, it is Undo, which puts back
  // what each check had before
  const bulkBox = $(sec.p + '-bulk'), can = cfg.items.filter(i => i.bulk).map(i => i.key);
  let marked = null;                                             // the checks the button marked → the result each had before
  function toMark() {
    const none = can.filter(k => !chosen(row(k)));
    return none.length ? none : can.filter(k => chosen(row(k)) !== 'na');
  }
  function bulk() {
    if (!bulkBox) return;
    if (marked) { for (const k of [...marked.keys()]) if (chosen(row(k)) !== 'na') marked.delete(k); if (!marked.size) marked = null; }   // answered otherwise since
    if (!marked && !toMark().length) marked = new Map(can.map(k => [k, '']));   // all marked before this visit, or one by one
    bulkBox.querySelector('p').textContent = 'This book has nothing to check for "' + can.map(k => label[k]).join('", "') + '."';
    bulkBox.querySelector('button').textContent = marked ? 'Undo' : 'Mark ' + many(toMark().length, 'check') + ' as Not Applicable';
    bulkBox.hidden = false;
  }
  if (bulkBox) bulkBox.querySelector('button').addEventListener('click', () => {
    const undo = marked, ks = undo ? [...undo.keys()] : toMark();
    marked = undo ? null : new Map(ks.map(k => [k, chosen(row(k))]));
    ks.forEach(k => { const tr = row(k); tr.querySelectorAll('input[type=radio]').forEach(r => { r.checked = r.value === (undo ? undo.get(k) : 'na'); }); noteBox(tr); });
    progress(); sec.changed();                                   // the same button stays under the person's focus: Undo, or the offer again
    live(undo ? many(ks.length, 'check') + ' put back as before.' : many(ks.length, 'check') + ' marked "Not Applicable".');
  });

  form.addEventListener('click', e => {
    const tr = e.target.closest('tr[data-item]'); if (!tr || sec.recording) return;
    if (e.target.closest('.mc-nt')) {                            // "Add a note", "Show the note", "Hide the note"
      const open = tr.querySelector('.mc-nt').getAttribute('aria-expanded') !== 'true';
      opened.set(tr, open); noteBox(tr); if (open) noteOf(tr).focus();
      return;
    }
    const use = e.target.closest('button[data-use]');            // "Use this note": after what is there, never over the limit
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
  rows.forEach(noteBox); progress();

  // the save status in the bar: nothing before the person's first change, then "Saving…" and "All changes saved" (it stays).
  // A failed save says why, in the error color, until one works; the save is tried again by itself every RETRY ms
  // when the same answers can still be saved
  const RETRY = 5000;
  const status = (t, bad) => { const l = $(sec.p + '-save'); l.textContent = bad || sec.edited ? t : ''; l.classList.toggle('mc-unsaved', !!bad); };
  function notSaved(why, how) {                                  // announced once, not at each try
    sec.unsaved = true;
    if (leaving || sec.recording) return;                        // a save refused because Record went through first (409) is no news (G5)
    status('Not saved: ' + why, true);
    if (sec.told !== why) { sec.told = why; alarm('Not saved: ' + why + (how ? ' ' + how : '')); }
  }
  // one save at a time, each from the mark the last one came back with. A save whose answer was lost may be stored: the very
  // same one goes again (pend) before anything newer
  sec.save = async () => {
    if (sec.inflight) { sec.again = true; return; }
    clearTimeout(sec.timer);
    let end; sec.idle = new Promise(r => { end = r; });
    if (!sec.pend) {
      sec.pend = { section: key, data: sec.collect(), saved_at: sec.saved_at, for_sha256: D.sha, base_revision: sec.base }; sec.dirty = false;
      if (sec.copy) sec.keep();
    }
    const body = sec.pend;
    sec.inflight = true; if (!sec.unsaved) status('Saving…');
    let ok = false, retry = true;
    try {
      const [c, b] = await post(API + '/checks/draft', body);
      ok = c === 200; retry = c !== 400 && !b.stale;             // 400: an answer to change (a text too long), which the change itself saves;
                                                                 // stale: another tab saved newer answers, so the same try can't work
      if (ok) { sec.base = b.base_revision; sec.stale = null; }
      if (c >= 500) sec.doubt = true;
      else if (c !== 409 || b.stale || !sec.doubt) { sec.pend = null; sec.doubt = false; }   // a busy run says nothing about an earlier try whose answer was lost
      sec.refused = ok ? null : b.error;
      if (b.stale) { sec.stale = b.error; if (sec.hold) sec.hold(); }
      if (!ok) notSaved(b.error ? b.error : (b.errors || []).map(x => x.message).join(' ') || 'the app refused your answers.', b.stale && sec.how);
    } catch (e) { sec.doubt = true; sec.refused = null; notSaved('the app is not running. Your answers are saved once it runs again.', START); }
    sec.inflight = false; end();
    if (ok) { if (sec.told) live('Your answers are saved again.'); sec.unsaved = false; sec.told = null; if (sec.copy) sec.saved(body.saved_at); }
    const more = sec.again || sec.dirty; sec.again = false;
    if (more && !sec.pend && !sec.stale && !sec.recording) return sec.save();
    if (ok) status(sec.dirty ? 'Saving…' : 'All changes saved');
    else if (retry && !leaving && !sec.recording) sec.timer = setTimeout(sec.save, RETRY);
  };
  sec.changed = () => {
    if (sec.recording) return;
    const last = Math.max(Date.parse(sec.saved_at) || 0, Date.parse(cfg.stored_at) || 0);   // always later than the last, whatever the clock says
    sec.saved_at = new Date(Math.max(Date.now(), last + 1)).toISOString(); sec.dirty = true; sec.edited = true;
    sec.keep();
    if (!sec.unsaved) status('Saving…');
    settle(); clearTimeout(sec.timer); if (!sec.stale) sec.timer = setTimeout(sec.save, 1000);
  };
  // the browser's copy: what is entered here and not saved yet, with the mark it was entered from. It goes once it is saved
  sec.keep = () => {
    const bare = d => { const x = { ...d }; delete x.by; return x; };   // the browser's copy carries no name either
    sec.copy = { run: D.run, section: key, for: D.sha, base: sec.base, saved_at: sec.saved_at, data: bare(sec.collect()),
                 sent: sec.pend ? sec.pend.saved_at : null, sent_data: sec.pend ? bare(sec.pend.data) : null };   // the save on its way, whole: only its own answers prove that it was stored
    return store.set(sec.ls, sec.copy);
  };
  sec.saved = at => {                                            // everything entered up to then is saved or recorded
    sec.from = sec.from.filter(([k, c]) => { if (c.saved_at > at) return true; store.drop(k, c); return false; });
    if (!sec.copy) return;
    if (sec.copy.saved_at > at) return sec.keep();
    store.drop(sec.ls, sec.copy); sec.copy = null;
  };
  sec.hold = () => {                                             // nothing more can be saved from this page: its answers are kept for the next one
    const ok = !sec.saved_at || sec.keep();
    sec.how = ok ? 'After you reload, you can bring back what you entered here.' : 'This browser can\'t keep your answers: copy your notes before you reload.';
  };
  // nothing on its way and nothing in doubt: true when the server's last answer is known
  sec.quiet = async () => {
    clearTimeout(sec.timer);
    while (sec.inflight) await sec.idle;
    if (sec.pend) await sec.save();
    return !sec.pend;
  };
  sec.flush = async () => {                                      // everything entered in this part saved now: true when it is
    clearTimeout(sec.timer);
    while (sec.inflight) await sec.idle;
    if (!sec.stale && (sec.dirty || sec.unsaved || sec.pend)) await sec.save();
    while (sec.inflight) await sec.idle;
    return !(sec.dirty || sec.unsaved || sec.pend || sec.stale);
  };
  form.addEventListener('input', () => { progress(); sec.changed(); });
  form.addEventListener('change', e => { if (e.target.type === 'radio') noteBox(e.target.closest('tr')); progress(); sec.changed(); });
  sec.open = () => { const f = $(sec.p + '-again'); if (f) f.open = true; };   // "Record Again" on a part already completed

  // what was entered in this browser and never saved. Entered from what this page shows now: back in the form, and saved. The
  // part or the PDF changed since: only offered. A copy from before copies named their run is the same when nothing is saved yet.
  // The one change that is no other's: the copy's own last save, stored although its answer was lost. The time alone doesn't tell (another tab can
  // have saved at the very same one), so what is stored must be what was sent
  const old = 'checks:' + D.run + ':' + key;
  const shown = answers(sec.collect());                          // what is stored now, as the page came
  const copies = store.all(old).filter(([k, c]) => c && c.data && typeof c.data === 'object' && typeof c.saved_at === 'string' &&
    (k === old && !c.run ? c.for === D.sha && c.saved_at > (cfg.stored_at || '') : c.run === D.run && c.section === key)).filter(([k, c]) => {
    const there = c.for === D.sha && ((c.saved_at === cfg.tombstone && !!cfg.recorded && JSON.stringify(cfg.recorded) === answers(c.data)) ||
      (c.saved_at === cfg.draft_saved_at && shown === answers(c.data)));
    if (there) store.drop(k, c);                                 // it was saved or recorded, and only the answer was lost
    return !there;
  }).sort((a, b) => a[1].saved_at < b[1].saved_at ? 1 : -1);
  const checks = b => String(b).split('.')[0];                   // the mark's half for the recorded checks and the PDF
  const fits = c => c.for === D.sha && (!c.run ? !cfg.stored_at : c.base === cfg.base_revision ||
    (!!c.sent && c.sent === cfg.draft_saved_at && c.saved_at > c.sent && checks(c.base) === checks(cfg.base_revision) &&
      !!c.sent_data && typeof c.sent_data === 'object' && answers(c.sent_data) === shown));
  const own = copies.find(([, c]) => fits(c));
  if (own) {
    const mine = JSON.parse(JSON.stringify(own[1])); delete mine.data.by;   // an old copy's name is dropped
    sec.fill(mine.data, true); sec.open(); sec.saved_at = mine.saved_at; sec.from = [own]; sec.keep(); sec.save();
  } else if (copies.length) offer(copies[0]);
  function offer([k, c]) {
    const notes = c.for !== D.sha, d = document.createElement('div'); d.className = 'mc-bulk';
    d.innerHTML = '<p id="' + sec.p + '-kept">' + (notes ? 'Notes entered in this browser for an earlier version of the PDF were not saved.'
      : 'Answers entered in this browser were not saved, because this check was changed in another tab or window.') + '</p>' +
      '<button type="button" data-kept="use" aria-describedby="' + sec.p + '-kept">' + (notes ? 'Use these notes' : 'Use these answers') + '</button> ' +
      '<button type="button" data-kept="drop" aria-describedby="' + sec.p + '-kept">Discard them</button>';
    form.insertBefore(d, form.firstChild); sec.open();
    d.addEventListener('click', e => {
      const b = e.target.closest('button[data-kept]'); if (!b || sec.recording) return;
      if (b.dataset.kept === 'use') {
        sec.fill(c.data, !notes); sec.from.push([k, c]); sec.changed();
        live(notes ? 'Notes brought back. Choose each result again for this version.' : 'Answers brought back. Check them, then record.');
      } else { store.drop(k, c); live('Discarded.'); }
      d.remove(); $(sec.p + '-h').focus({ preventScroll: true });
    });
  }

  // ---------------------------------------------------------------- Record
  const target = f => $(sec.p + '-' + f.replace(/\./g, '-'));
  function clearErrors() {
    errs.hidden = true; errs.innerHTML = '';
    form.querySelectorAll('.mc-err').forEach(p => { p.hidden = true; p.textContent = ''; });
    form.querySelectorAll('[aria-invalid]').forEach(x => x.removeAttribute('aria-invalid'));
    problems = [];
  }
  const inputs = t => t.tagName === 'FIELDSET' ? [...t.querySelectorAll('input[type=radio]')] : [t];
  const valueOf = t => t.tagName === 'FIELDSET' ? (t.querySelector('input:checked') || {}).value || '' : t.value.trim();
  // "Fix These Before Recording" follows the answers: an answered field's line goes, with the words under it, and the box
  // goes with its last line. Nothing is announced and the focus stays; Record checks everything again
  function settle() {
    problems = problems.filter(x => {
      const v = valueOf(x.t), f = x.t.dataset.field || '', max = x.t.tagName === 'FIELDSET' ? Infinity : x.t.matches('[data-note]') ? D.note_max : D.limits[f] || D.limits.field;
      if (v === x.was || [...v].length > max || (!v && (x.t.tagName === 'FIELDSET' || x.t.getAttribute('aria-required') === 'true'))) return true;
      x.li.remove(); inputs(x.t).forEach(el => el.removeAttribute('aria-invalid'));
      const p = $(x.t.id + '-err'); if (p && !p.dataset.full) { p.hidden = true; p.textContent = ''; }
      return false;
    });
    if (errs.querySelector('ul:empty')) { errs.hidden = true; errs.innerHTML = ''; }
  }
  function showErrors(list, text, title) {
    errs.innerHTML = '<div class="mc-errh"><h4 id="' + sec.p + '-errs-h">' + (title || (text ? 'Not Recorded' : 'Fix These Before Recording')) + '</h4>' +
      '<button type="button" class="pp-x" data-dismiss aria-label="Dismiss" title="Dismiss"><span aria-hidden="true">×</span></button></div>' + (text ? '<p></p>' : '<ul></ul>');
    if (text) errs.querySelector('p').textContent = text;
    for (const x of list || []) {
      const t = target(x.field), li = document.createElement('li');
      if (t) {
        const a = document.createElement('a'); a.href = '#' + t.id; a.textContent = x.message; li.appendChild(a);
        const p = $(t.id + '-err'); if (p) { p.textContent = x.message; p.hidden = false; }
        if (t.matches('textarea[data-note]')) openNote(t.closest('tr'));   // never a problem in a closed field
        inputs(t).forEach(el => el.setAttribute('aria-invalid', 'true'));
        problems.push({ li, t, was: valueOf(t) });
      } else li.textContent = x.message;
      errs.querySelector('ul').appendChild(li);
    }
    errs.hidden = false; errs.focus();
  }
  errs.addEventListener('click', e => {                          // a summary link: focus the field (a group: its first choice)
    // ×: the box goes, each problem stays said under its field; the focus it held goes to the part's heading
    if (e.target.closest('[data-dismiss]')) { errs.hidden = true; $(sec.p + '-h').focus({ preventScroll: true }); return; }
    const a = e.target.closest('a[href^="#"]'); if (!a) return;
    const t = $(a.getAttribute('href').slice(1)); if (!t) return;
    e.preventDefault(); if (t.matches('textarea[data-note]')) openNote(t.closest('tr'));   // the person may have closed it since
    t.scrollIntoView({ block: 'center' });
    (t.tagName === 'FIELDSET' ? (t.querySelector('input:checked') || t.querySelector('input')) : t).focus();
  });
  // while the results are on their way nothing in this part can change: what is recorded is what is on the page
  function freeze() {
    const els = [...form.querySelectorAll('input, textarea, button'), ...document.querySelectorAll('button[data-start^="' + key + ':"]')];
    const was = els.map(x => x.disabled); els.forEach(x => { x.disabled = true; });
    return () => els.forEach((x, i) => { x.disabled = was[i]; });
  }
  form.addEventListener('submit', async e => {
    e.preventDefault();
    if (sec.recording || form.querySelector('button[type=submit]').disabled) return;
    clearTimeout(sec.timer); clearErrors();                      // no auto-save after this: Record carries the last draft time
    const data = sec.collect(), at = sec.saved_at, thaw = freeze();
    let ended; sec.ended = new Promise(r => { ended = r; });
    sec.recording = true;
    let errors = null, why = '', done = false;
    const down = 'The app is not running. ' + START + ' Your answers are kept in this browser.';
    try {
      if (!await sec.quiet()) why = sec.refused || down;                        // a save on its way first: Record goes from the mark it comes back with
      else if (!sec.stale) {
        const [c, r] = await post(API + '/checks/record', { section: key, data, shown_sha256: D.sha, draft_saved_at: at, base_revision: sec.base });
        done = c === 200;
        if (c === 400 && r.errors) errors = r.errors; else if (!done) why = r.error || 'The app refused this.';
        if (r.stale) { sec.stale = r.error; sec.hold(); }
      }
    } catch (err) { why = down; }
    if (done) { ended(); return recorded(at); }
    thaw(); sec.recording = false; ended();
    if (sec.stale) { sec.unsaved = true; sec.told = sec.stale; status('Not saved: ' + sec.stale, true); why = sec.stale + ' ' + sec.how; }
    if (errors) showErrors(errors); else { showErrors([], why); alarm(why); }
    if (!sec.stale && (sec.dirty || sec.unsaved || sec.pend)) sec.save();   // not recorded: the auto-save cancelled above carries on
  });
  // recorded: on to the results, once the other part's answers are saved too. When they can't be, this page stays and says so
  async function recorded(at) {
    sec.recorded = true; sec.dirty = false; sec.unsaved = false; sec.saved(at || '');
    const left = [];
    for (const o of secs) {
      if (o === sec || o.recorded) continue;
      const busy = o.recording; if (busy) await o.ended;
      if (leaving) return;
      if (busy && !o.recorded || !o.recorded && !await o.flush()) left.push(o);
    }
    if (leaving) return;
    if (!left.length) {
      leaving = true;
      location.replace('checks?recorded=' + encodeURIComponent(key) + '#mc-msg'); return;   // this page's own address (35)
    }
    const name = o => '"' + $(o.p + '-h').textContent + '"';
    showErrors([], name(sec) + ' is recorded. This page stays open because your answers in ' + left.map(name).join(', ') + ' are not saved yet.', 'Recorded');
    const p = document.createElement('p'), a = document.createElement('a');
    a.href = 'checks?recorded=' + encodeURIComponent(key) + '#mc-msg'; a.textContent = 'Show the recorded results'; p.appendChild(a); errs.appendChild(p);
  }
}

if (once) return;                                              // the page-wide parts: once
once = true;

// ---------------------------------------------------------------- Start from these notes (never the results)
document.addEventListener('click', e => {
  const b = e.target.closest('button[data-start]'); if (!b) return;
  const [key, which] = b.dataset.start.split(':'), sec = secs.find(x => x.key === key); if (!sec || sec.recording) return;
  // "draft": an unfinished one from a previous version; "p<i>": the run a hand-edited PDF came from (#99); else a previous result
  const d = which === 'draft' ? sec.cfg.start_draft : which[0] === 'p' ? (sec.cfg.parent_starts || [])[Number(which.slice(1))]
          : sec.cfg.starts[Number(which)]; if (!d) return;
  sec.fill(d, false); sec.open(); sec.changed();
  live('Versions, pages and notes copied. Enter your name in "Checked By" and choose each result again for this version.');
  const f = sec.form.querySelector('input'); if (f) f.focus();     // the form's first field, or its first choice
});

// the switcher: links to the two parts, shown one at a time. Focus goes to the part's heading, which says which one it is (it
// is hidden from the eye, right below the switcher: evaluation.css), and the switcher is brought into view if it isn't
document.addEventListener('click', e => {
  const a = e.target.closest('.mc-switch a[data-part]'); if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault(); showPart(a.dataset.part);
  const id = D.sections[a.dataset.part].id, h = $(id).querySelector('h2'); history.replaceState(null, '', '#' + id);
  h.focus({ preventScroll: true });
  const bar = a.closest('.mc-switch'), r = bar.getBoundingClientRect(); if (r.top < 0 || r.bottom > innerHeight) bar.scrollIntoView({ block: 'start' });
});
addEventListener('hashchange', () => { const k = partOfHash(); if (k && k !== part) { showPart(k); const t = $(location.hash.slice(1)); if (t) t.scrollIntoView(); } });

// a change not saved yet, or whose save failed: the browser's leave-page prompt (the browser's copy keeps it anyway)
addEventListener('beforeunload', e => { if (!leaving && secs.some(s => s.dirty || s.inflight || s.unsaved || (s.recording && !s.recorded))) { e.preventDefault(); e.returnValue = ''; } });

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
const done = $('mc-msg');                                        // its ×: the focus goes to the top of the page's content
if (done) done.querySelector('[data-dismiss]').addEventListener('click', () => { done.hidden = true; $('main').focus({ preventScroll: true }); });
}
const P = window.Pdfrem = window.Pdfrem || {}; P.checks = start;
})();
