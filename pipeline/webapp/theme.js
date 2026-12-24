/* webapp/theme.js: the light or dark look, on every page the app serves (server.py adds it at the end of the head). The page
   arrives with the saved choice already on its <html> (data-theme, review/theme.py), so nothing here is needed for the first
   frame. This script keeps a copy of the choice in the browser, so that the app's other open tabs change with it, and gives
   the Settings page's "Dark Mode" switch (settings.js) what it needs, as Pdfrem.look. No choice: the page follows the
   computer. The copy is a convenience only: with the browser's storage blocked, everything else still works. */
(() => {
'use strict';
const KEY = 'pdfrem-theme', root = document.documentElement;
const valid = v => (v === 'light' || v === 'dark' ? v : null);
const system = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
let told = null;                                          // the switch, on the Settings page

const chosen = () => valid(root.getAttribute('data-theme'));
const dark = () => (chosen() || (system && system.matches ? 'dark' : 'light')) === 'dark';

function show(v) {                                        // the page in this look, at once (null: the computer's)
  v = valid(v);
  if (v) root.setAttribute('data-theme', v); else root.removeAttribute('data-theme');
  const m = document.querySelector('meta[name="color-scheme"]'); if (m) m.setAttribute('content', v || 'light dark');
}
function keep(v) {                                        // the browser's copy of the saved choice
  v = valid(v);
  try { if (v) localStorage.setItem(KEY, v); else localStorage.removeItem(KEY); } catch (e) {}
}
function elsewhere(v) { show(v); if (told) told(); }

keep(chosen());                                           // the server's answer is the one that counts
window.addEventListener('storage', e => { if (e.key === KEY) elsewhere(e.newValue); });
window.addEventListener('pageshow', e => {                // back to a page the browser kept as it was: it may be out of date
  if (!e.persisted) return;
  let v; try { v = localStorage.getItem(KEY); } catch (err) { return; }
  elsewhere(v);
});
if (system && system.addEventListener) system.addEventListener('change', () => { if (told) told(); });

const P = window.Pdfrem = window.Pdfrem || {};
P.look = { chosen, dark, show, keep, onChange: f => { told = f; } };
})();
