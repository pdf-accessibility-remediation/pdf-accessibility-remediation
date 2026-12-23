/* webapp/settings.js: the Settings page (#87, webapp/prefs.py). Loaded in the page's head; Pdfrem.settings(), called at
   the end of the page, wires it up.

   Each box is saved when it changes (leaving it, or Enter): POST /api/settings {key, value}. A refusal is shown under its
   field (aria-invalid, and the field's description names it) and read out; the box keeps what was typed, so it can be
   corrected. A saved value is read out too, and the "Changes Made Here" table is drawn again from the server's answer.
   "Reset to Defaults" asks first, in a native <dialog> (Esc or Cancel change nothing and give focus back); "Check Credit Again"
   is POST /api/credit, which answers with dollars and a reason only.

   Pdfrem.theme(), called right after the "Dark Mode" switch beside "Home Page": a click changes the page at once, then saves
   (POST /api/settings/theme); a look that couldn't be saved is taken back, with the reason under the header. */
(() => {
'use strict';
const $ = id => document.getElementById(id);
const live = t => { const l = $('st-live'); if (!l) return; l.textContent = ''; setTimeout(() => { l.textContent = t; }, 50); };
const usd = v => '$' + Number(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const DOWN = 'The app is not running. To start the app again, open a terminal in the project\'s pipeline folder and type python3 app.py; this page then works again.';   // #203: the other pages' words

async function api(path, b) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b || {}) });
  let d = {}; try { d = await r.json(); } catch (e) {}
  return [r.status, d];
}

function labelOf(f) { const l = f.querySelector('label'); return l ? l.textContent : ''; }

function showError(f, text) {
  const input = f.querySelector('input'), err = f.querySelector('.st-err');
  err.textContent = text || ''; err.hidden = !text;
  if (text) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid');
}

function valueOf(input) {
  if (input.type === 'text') return input.value;
  if (input.value.trim() === '') return null;            // the server says what to enter
  const n = Number(input.value);
  return Number.isFinite(n) ? n : null;
}

// advice only, and only for a value the page would save: above the cores and within the field's range. A value outside
// the range gets its refusal alone, never both (a 16-core computer with a top of 16 would otherwise show the two together)
function hint(f, cores) {
  const h = f.querySelector('.st-hint'), input = f.querySelector('input');
  if (!h || !cores) return;
  const n = Number(input.value), lo = Number(input.min), hi = Number(input.max);
  h.hidden = !(Number.isInteger(n) && n > cores && n >= lo && n <= hi && input.getAttribute('aria-invalid') !== 'true');
}

function fill(values) {                                   // the values as saved (after a reset, every box)
  for (const f of document.querySelectorAll('.st-field')) {
    const v = values[f.dataset.key]; if (!v) continue;
    const input = f.querySelector('input');
    input.value = input.type === 'text' ? v.value : (f.dataset.key.startsWith('limits.') ? Number(v.value).toFixed(2) : String(v.value));
    input.dataset.saved = input.value;
    showError(f, '');
  }
}

// "Reset to Defaults": its result beside the button. A success goes at the next change; a failure stays until a reset works
function resetSays(text, failed) {
  const m = $('st-reset-msg'); if (m) { m.textContent = text; m.classList.toggle('pp-warn-t', !!failed); }
  live(text);                                             // the line itself is not a live region: read out once
}
function resetDone() { const m = $('st-reset-msg'); if (m && !m.classList.contains('pp-warn-t')) m.textContent = ''; }

async function save(f, cores) {
  const input = f.querySelector('input');
  if (input.value === input.dataset.saved) { showError(f, ''); return; }
  resetDone();
  let c, d;
  try { [c, d] = await api('/api/settings', { key: f.dataset.key, value: valueOf(input) }); }
  catch (e) { showError(f, DOWN); live(DOWN); return; }
  if (c !== 200) {
    const why = d.error || DOWN;
    showError(f, why); hint(f, cores); live(labelOf(f) + ': ' + why); return;
  }
  const v = d.values[f.dataset.key];
  input.value = input.type === 'text' ? v.value : (f.dataset.key.startsWith('limits.') ? Number(v.value).toFixed(2) : String(v.value));
  input.dataset.saved = input.value; showError(f, ''); hint(f, cores);
  const ok = f.querySelector('.st-saved'); if (ok) { ok.textContent = 'Saved'; clearTimeout(ok.timer); ok.timer = setTimeout(() => { ok.textContent = ''; }, 4000); }   // 4 s from the last save
  live(labelOf(f) + ' saved: ' + v.shown + '.');
  if (d.log != null) $('st-log').innerHTML = d.log;       // the server's own escaped table
}

let lookReset = () => {};                                 // after "Reset to Defaults": the page follows the computer again
function theme() {
  const b = $('st-theme'), look = P.look; let want = look.chosen(), saved = want, saving = false;
  const draw = () => { const d = look.dark(); b.setAttribute('aria-checked', String(d)); b.title = d ? 'Switch to Light Mode' : 'Switch to Dark Mode'; };
  const says = t => { const e = $('st-theme-err'); if (e) { e.textContent = t; e.hidden = !t; } if (t) live(t); };
  async function save() {                                 // one request at a time, until the last click is the saved one
    if (saving) return;
    saving = true;
    while (want !== saved) {
      const v = want; let c, d;
      try { [c, d] = await api('/api/settings/theme', { theme: v }); } catch (e) { c = 0; d = {}; }
      if (c !== 200) { want = saved; look.show(saved); draw(); says('The change to dark mode was not saved. ' + (d.error || DOWN)); break; }
      saved = v; look.keep(v);
    }
    saving = false;
  }
  b.addEventListener('click', () => { want = look.dark() ? 'light' : 'dark'; look.show(want); draw(); says(''); save(); });
  look.onChange(() => { if (!saving) want = saved = look.chosen(); draw(); });   // the computer's setting, or another tab's switch
  lookReset = () => { want = saved = null; look.show(null); look.keep(null); draw(); says(''); };
  draw();
}

function settings() {
  const data = JSON.parse(($('st-data') || {}).textContent || '{}'), cores = data.cores;
  for (const f of document.querySelectorAll('.st-field')) {
    const input = f.querySelector('input');
    input.dataset.saved = input.value;
    input.addEventListener('change', () => save(f, cores));
    input.addEventListener('input', () => hint(f, cores));
    input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); save(f, cores); } });
  }
  const credit = $('st-credit-b');
  credit.addEventListener('click', async () => {
    credit.disabled = true; $('st-credit').textContent = 'Checking…';
    try {
      const [c, d] = await api('/api/credit', {});
      const line = c === 200 && d.usd != null ? 'Credit: ' + usd(d.usd) + ', checked at ' + new Date().toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }) + '.' : (d.words || d.error || DOWN);
      $('st-credit').textContent = line; live(line);
    } catch (e) { $('st-credit').textContent = DOWN; live(DOWN); }
    credit.disabled = false; credit.focus();
  });
  const dlg = $('st-confirm'), reset = $('st-reset');
  reset.addEventListener('click', () => { dlg.showModal(); $('st-confirm-no').focus(); });
  $('st-confirm-no').addEventListener('click', () => dlg.close());
  dlg.addEventListener('close', () => reset.focus());
  $('st-confirm-yes').addEventListener('click', async e => {
    const yes = e.currentTarget; let c, d;
    yes.disabled = true;                                  // one reset per click
    try { [c, d] = await api('/api/settings/reset', {}); } catch (err) { c = 0; d = {}; }
    yes.disabled = false; dlg.close();
    if (c !== 200) { resetSays(d.error || DOWN, true); return; }
    fill(d.values); for (const f of document.querySelectorAll('.st-field')) hint(f, cores);
    if (d.log != null) $('st-log').innerHTML = d.log;
    const p = $('st-problem'); if (p) p.remove();
    lookReset();
    resetSays((d.changed ? 'Settings reset to their defaults. ' + d.changed + (d.changed === 1 ? ' setting changed.' : ' settings changed.')
                         : d.theme_reset ? 'Every other setting already had its default value.' : 'Every setting already had its default value.')
              + (d.theme_reset ? ' Dark mode follows this computer\'s setting again.' : ''));
  });
}

const P = window.Pdfrem = window.Pdfrem || {}; P.settings = settings; P.theme = theme;
})();
