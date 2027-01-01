/* webapp/batch.js: the batch page and the side column of every book page in a batch (#45, home interface).

   The side column ("PDFs in This Batch"): each PDF with its status in words and its state in its left border (P15: never by
   colour alone), the current one marked aria-current="page" (darker background, bold); a real button beside "Home page"
   hides and shows the list (aria-expanded), remembered in this browser only (a convenience); on a narrow screen (below
   48em, 320 px included) the list starts closed, in the page's flow, so nothing scrolls sideways. "Skip to the content"
   skips it. The statuses are kept current from /api/batch/<label>.

   The batch page: under its name, how many PDFs have finished, the estimate of every book added up (expected and max), the
   batch limit and the credit, or the total cost; "This Batch" with "Start remediation" and "Get new estimates for the
   unfinished PDFs"; and "Batch Dashboard" in its own card (P8: report_html's own rows). Focus moves only after the person's own action. */
(() => {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const usd = x => '$' + Number(x || 0).toFixed(2);
const START = 'To start the app again, open a terminal in the project\'s pipeline folder and type python3 app.py.';
const readBlock = id => { const el = $(id); if (!el) return null; try { return JSON.parse(el.textContent); } catch (e) { return null; } finally { el.remove(); } };
// 15 (Patrick, 2026-11-11: page changes in one step): this script is loaded in the head and only defines. The page calls
// Pdfrem.batchNav() right after the side list (laid out at once: open or closed, its scroll place), and the batch page
// Pdfrem.batchPage() right after "This Batch" and its first answer, which draws it. Both run while the page is read, so
// the first frame shown is the whole page.
function startNav() {
const nav = $('pp-bnav'); if (!nav) return;
const LABEL = nav.dataset.label, API = '/api/batch/' + encodeURIComponent(LABEL);
const ON_PAGE = document.body.dataset.batchPage === '1';          // the batch page itself (batches.py page()), not a book's page
// review 09, 12a: on a book's page the side list needs only the books' statuses, so its poll never builds the dashboard
const POLL = API + (ON_PAGE ? '' : '?nav=1');
const narrow = matchMedia('(max-width: 48em)');
const KEY = 'batchnav:closed';
function closed() {                                             // the server laid it out from the cookie (D7); else the narrow default
  if (document.body.classList.contains('bn-closed')) return true;
  if (document.body.classList.contains('bn-open')) return false;
  try { const v = localStorage.getItem(KEY); return v === null ? narrow.matches : v === '1'; } catch (e) { return narrow.matches; }
}
function setOpen(open, remember) {
  const t = $('bn-toggle'), n = nav.querySelectorAll('#bn-list li').length;
  nav.classList.toggle('closed', !open); document.body.classList.toggle('bn-closed', !open);
  // 15: the button sits in the header, after the list: the page calls Pdfrem.batchNav() again right after it, which sets it
  if (t) {                                                        // an icon: its words are its name, its tooltip and its hidden text
    const words = (open ? 'Hide the PDF list (' : 'Show the PDF list (') + n + ')';
    t.setAttribute('aria-expanded', String(open)); t.setAttribute('aria-label', words); t.title = words; t.querySelector('.vh').textContent = words;
  }
  if (remember) {
    try { localStorage.setItem(KEY, open ? '0' : '1'); } catch (e) {}
    document.cookie = 'pdfrem_bn=' + (open ? 'open' : 'closed') + '; path=/; max-age=31536000; SameSite=Strict';   // the server lays out the next page (D7)
  }
  document.body.classList.remove('bn-auto'); document.body.classList.toggle('bn-open', open);
}
const SCROLL = 'batchnav:scroll';                                // the side list keeps its place from page to page (D7)
try { const y = sessionStorage.getItem(SCROLL); if (y !== null) nav.scrollTop = +y; } catch (e) {}
addEventListener('pagehide', () => { try { sessionStorage.setItem(SCROLL, String(nav.scrollTop)); } catch (e) {} });
document.body.classList.add('bn-on');
setOpen(!closed(), false);
const wire = () => {                                              // the button, once it is read: its words, then its click
  const t = $('bn-toggle'); if (!t || t.dataset.wired) return;
  t.dataset.wired = '1'; setOpen(!closed(), false);
  t.addEventListener('click', () => setOpen(nav.classList.contains('closed'), true));
};
wire();

let st = null, primed = false; const seen = {};
const live = t => { const l = $('pp-live'); if (!l) return; l.textContent = ''; setTimeout(() => { l.textContent = t; }, 50); };
// undo: a move's id (#96): the line after "Move selected to Trash" offers "Undo" (trash.js acts on data-putback)
function msg(text, ok, focus, undo) {
  const m = $('pp-msg'); if (!m) return; m.hidden = !text; m.classList.toggle('pp-okmsg', !!ok); delete m.dataset.down;
  m.innerHTML = text ? '<span class="pp-msg-t">' + esc(text) + '</span>' + (undo ? '<button type="button" class="pp-undo" data-putback="' + esc(undo) + '">Undo</button>' : '') +
    '<button type="button" class="pp-x" data-act="dismiss" aria-label="Dismiss message"><span aria-hidden="true">×</span></button>' : '';
  if (text && focus) m.focus();
}
// a message that goes: focus never left on it
function drop(m) { if (m.contains(document.activeElement)) $('bt-h').focus(); msg(''); }
// "The app is not running": marked, so the next good answer removes it and never a refusal shown in the same place; written and
// read out once while the app is down (away), and a poll never puts it over an error or an "Undo"
let away = false;
function down(text, focus) { msg(text, false, focus); const m = $('pp-msg'); if (m) m.dataset.down = '1'; }
function column(s) {                                             // the statuses in the side column
  s.books.forEach(b => {
    const a = nav.querySelector('a[data-book="' + CSS.escape(b.name) + '"]'); if (!a) return;
    const x = a.querySelector('.bn-st'); if (x.textContent !== b.status) x.textContent = b.status;
    const nm = a.querySelector('.bn-name'); if (nm && b.book && nm.textContent !== b.book) nm.textContent = b.book;   // T2: a PDF renamed
    const c = 'bn-t-' + (b.tone || 'new');
    if (!a.classList.contains(c)) { a.className = c; }
    const sp = a.querySelector('.bn-spin');
    if (b.tone === 'processing' && !sp) a.insertAdjacentHTML('beforeend', '<span class="bn-spin" role="img" aria-label="Processing"></span>');
    else if (b.tone !== 'processing' && sp) sp.remove();
  });
}
const PHASE = { language: 'Waiting for a Language', estimating: 'Estimating', ready: 'Ready to Start', running: 'Running', finished: 'Finished', stopped: 'Stopped', review: 'Ready to Review', missing: 'Stopped: An Estimate Is Missing', 'needs-spend': 'Waiting for a New Estimate' };
const plural = k => k === 1 ? '' : 's';
const credit = (x, d) => d.credit_note ? 'Up to ' + usd(x) + ' (' + d.credit_note + ')' : usd(x);   // the key's limit alone: lib/costs.py credit_note()
const beforeSend = s => s.phase === 'ready' || s.phase === 'missing';
// the batch's progress and costs, under its name at the top of the page ("Start remediation" is described by them)
function facts(s) {
  const T = s.totals, F = [['Finished', T.finished + ' of ' + s.books.length + ' PDF' + plural(s.books.length)]];
  if (s.ocr_name) F.push(['OCR Language', s.ocr_name]);
  const x = T.expected;                                          // no key on any estimate (made before #65): no line
  const NONE_WHY = { too_few: 'not enough past runs to calculate it', cut_off: "an earlier answer was cut off, so it can't be calculated" };   // as panel.js
  const EARLIER_NOTE = 'Figure costs use earlier model results. The actual cost may be higher than the estimate.';   // as panel.js; lib/costhistory.py
  const limit = ['Batch Limit', usd(T.limit_usd)];
  if (s.phase === 'estimating' || s.phase === 'language') {      // R14: never "$0.00" while the estimates come in
    if (T.estimated) F.push(['Max Estimated Cost So Far', usd(T.ceiling_usd) + ' for ' + T.estimated + ' of ' + T.to_estimate + ' PDF' + plural(T.to_estimate)], limit);
  } else if (beforeSend(s)) {
    if (x) F.push(['Expected Cost', x.usd == null ? 'Not Available Yet' + (NONE_WHY[x.none] ? ' (' + NONE_WHY[x.none] + ')' : '') :
      usd(x.usd) + ' for ' + (x.books === x.of ? '' : x.books + ' of ') + x.of + ' PDF' + plural(x.of) + (x.books === x.of ? '' : ' (Not Available Yet for ' + (x.of - x.books) + ' PDF' + plural(x.of - x.books) + ')') + (x.earlier_model ? '. ' + EARLIER_NOTE : '')]);
    F.push(['Max Estimated Cost', usd(T.ceiling_usd) + ' for ' + T.books_to_send + ' PDF' + plural(T.books_to_send) + (T.requests > T.books_to_send ? ' (' + T.requests + ' AI requests)' : '')], limit);
    if (T.spent_usd || T.cost_note) F.push(['Already Spent in This Batch', usd(T.spent_usd) + (T.cost_note ? ', ' + T.cost_note : '')]);
    if (T.not_known_usd) F.push(['Charges Not Known', 'Up to ' + usd(T.not_known_usd)]);   // earlier AI requests that may have been charged; as batch_api.sh
    F.push(['Credit', T.credit_usd != null ? credit(T.credit_usd, T) : 'Not Checked']);
  } else if (T.spent_usd || T.cost_note || s.phase === 'running' || s.phase === 'finished' || (s.trashed && s.trashed.n))
    F.push(['Total Cost', T.cost_words]);                        // one wording with the run page and the terminal (lib/costs.py)
  return F.map(f => '<div class="hd-f"><dt>' + esc(f[0]) + '</dt><dd>' + esc(f[1]) + '</dd></div>').join('');
}
// the batch's PDFs in the Trash and what they have cost: their spend stays shown (D8). unread: for how many it can't be read (null: that isn't known)
function trashLine(t, counted) {
  if (!t || !t.n) return t && t.unread === null ? '<p>The saved cost record of this batch\'s PDFs in the Trash is damaged.</p>' : '';
  const none = t.unread === t.n && !t.cost_usd;                  // the words of lib/costs.py trash_line()
  const lost = t.unread === null ? '; some of their cost records are damaged' :
    t.unread ? '; the cost record' + (t.unread === 1 ? ' of 1 is' : 's of ' + esc(t.unread) + ' are') + ' damaged' : '';
  return '<p>' + esc(t.n) + ' PDF' + plural(t.n) + ' moved to the Trash (' + (none ? 'AI cost not known (damaged record)' :
    'AI cost ' + usd(t.cost_usd) + (counted ? ', counted in the cost above' : '') + lost) + ')</p>';
}
// what keeps the batch from starting, as a card: what is damaged, then the next step that works (lib/damage.py). finish: how many of its PDFs
// can be finished from the AI's saved reply, free (webapp/savedrun.py)
function refusalCard(c) {
  return '<div class="pp-fail" role="group" aria-labelledby="bt-refused-h" id="bt-refused"><h4 id="bt-refused-h">' + esc(c.heading) + '</h4><p>' + esc(c.meaning) + '</p>' +
    '<h4>Next Steps</h4><p>' + esc(c.todo) + '</p>' +
    (c.finish ? '<div class="pp-row"><button type="button" class="pp-primary" id="bt-finish-saved" data-act="finish-saved">Finish from the saved reply</button></div>' : '') + '</div>';
}
// which PDFs "Start remediation" sends: after a start that ended, only those left, and none whose reply of the AI was saved whole before that
function whatIsSent(T, all) {
  const free = Number(T.books_saved) || 0, n = T.books_to_send - free, pdfs = k => k === 1 ? 'PDF' : k + ' PDFs';
  const saved = free === 1 ? '1 PDF continues from its saved AI reply, free.' : free + ' PDFs continue from their saved AI replies, free.';
  if (!n) return saved + ' "Start remediation" sends nothing to the AI service.';
  return '"Start remediation" sends ' + (n === all ? 'every PDF' : 'only the ' + pdfs(n) + ' still to be processed') + ' to the AI service.' + (free ? ' ' + saved : '');
}
function body(s) {
  const T = s.totals;
  // a job of the batch may still be running, or a part of its costs can't be read: nothing of it can be sent, so no phase offers a step that would be refused
  const lost = s.phase === 'running' || s.phase === 'finished' ? null : s.job_held || s.costs_refused || null;
  const ready = s.phase === 'ready', why = ready && s.spend && s.spend.card, top = why && !(lost && lost.meaning === why.meaning) ? why : lost;   // one card
  const refused = ready ? !(s.spend && s.spend.ok) : !!lost && (s.phase === 'needs-spend' || s.phase === 'language');
  // every review is finished: nothing is left to review while the decisions are applied, or when applying them failed
  const reviewed = s.phase === 'review' && !s.to_review.length, applying = reviewed && s.books.some(b => b.tone === 'queued' || b.tone === 'processing');
  let h = '<h3 id="bt-phase" tabindex="-1">' + esc(applying ? 'Applying the Reviewed Decisions' : reviewed ? PHASE.stopped : refused ? 'Not Ready to Start' : PHASE[s.phase] || s.phase) + '</h3>';
  if (s.test) h += '<p class="pp pp-bar">Test: saved replies, no AI request.</p>';
  if (top) h += refusalCard(top);
  // #159 (Patrick's decision: a warning before money is spent, never a refusal): PDFs whose estimate holds word forms back
  function heldBackLine(hb) {
    if (!hb || !hb.length) return '';
    // review 31 L4: the reason the estimates give, the PDF's own limit included
    const lim = { step: 'the limit for language suggestions', book: 'the room left in the limit per PDF' };
    const fit = [...new Set(hb.filter(b => b.which !== 'forms').map(b => lim[b.which] || lim.step))];
    const ws = (fit.length ? ['they don\'t fit within ' + fit.join(' or ')] : []).concat(hb.some(b => b.which === 'forms') ? ['they are more than the set number of word forms'] : []);
    return '<p class="pp-warn-t" id="bt-held-back">' + hb.length + ' PDF' + (hb.length === 1 ? ' holds' : 's hold') +
      ' word forms back because ' + ws.join(' or ') + ': ' +
      hb.map(b => esc(b.name) + ' (' + Number(b.count).toLocaleString('en-US') + ')').join(', ') +
      '. Those word forms will not be sent to the AI or tagged, and ' + (hb.length === 1 ? 'that PDF' : 'those PDFs') +
      ' can\'t be Ready until someone accepts that.</p>';
  }
  const MOST = 8, some = names => names.slice(0, MOST).join(', ') + (names.length > MOST ? ', and ' + (names.length - MOST) + ' more' : '');
  // PDFs that look like a dictionary or a catalog (batches.py totals.caution): a warning before money is spent, never a refusal. Up to
  // eight are named in the sentence; when there are more, the list under it names every one
  function cautionLine(xs) {
    if (!xs || !xs.length) return '';
    const one = xs.length === 1, names = xs.map(x => '<bdi>' + esc(x.name) + '</bdi>');
    return '<p class="pp-warn-t" id="bt-caution">Caution: ' + (one ? '1 PDF' : xs.length + ' PDFs') + ' (' + some(names) + ') ' +
      (one ? 'looks like a reference book, such as a dictionary or catalog' : 'look like reference books, such as dictionaries or catalogs') +
      '. These are not supported at the moment, so expect a lot of manual review. Consider using "Move selected to Trash" to take ' +
      (one ? 'it' : 'them') + ' out of this batch, then try ' + (one ? 'it' : 'one') + ' on its own first.</p>' +
      (xs.length > MOST ? '<details id="bt-caution-all"><summary id="bt-caution-sum">Show all ' + xs.length + ' PDFs</summary><ul class="pp-note">' +
        names.map(n => '<li>' + n + '</li>').join('') + '</ul></details>' : '');
  }
  const named = (id, xs) => (xs || []).length ? '<div id="' + id + '">' + xs.map(x => '<p class="pp-warn-t"><b>' + esc(x.name) + ':</b> ' + esc(x.words) + '</p>').join('') + '</div>' : '';
  if (beforeSend(s)) h += named('bt-left-out', T.left_out) + heldBackLine(T.held_back) + named('bt-reread-notes', T.reread_notes) + cautionLine(T.caution);   // 240, #227
  // what "Start remediation" is described by: the cost and every warning above (240r point 1)
  const costIds = ['bt-cost', (T.left_out || []).length && 'bt-left-out', (T.held_back || []).length && 'bt-held-back', (T.reread_notes || []).length && 'bt-reread-notes', (T.caution || []).length && 'bt-caution'].filter(Boolean).join(' ');
  // 240: a step over its own limit comes back only with a new estimate
  // the credit is the one its estimates were made with, so added credit counts only with new ones
  const low = !!(s.spend && s.spend.code === 'credit');
  const reest = s.from_app && !lost && (low || (T.left_out || []).some(x => x.why === 'cap')) ?'<button type="button" id="bt-again" data-act="again">Get new estimates</button>' : '';
  h += trashLine(s.trashed, T.spent_usd);
  // "not sent" is said of these PDFs only while the others can be sent or were: beside a batch that can't be sent, it would say that the rest is
  const othersSent = !(s.damaged || []).length && (s.phase === 'ready' ? !!(s.spend && s.spend.ok) : s.phase === 'running' || s.phase === 'review');
  if (s.flagged.length) h += '<p>' + s.flagged.length + ' PDF' + (s.flagged.length === 1 ? '' : 's') + ' stopped and need' + (s.flagged.length === 1 ? 's' : '') +
    ' a person' + (othersSent ? ': ' + (s.flagged.length === 1 ? 'it is' : 'they are') + ' not sent' : '') + '. ' + (s.flagged.length === 1 ? 'Its' : 'Each PDF\'s') + ' page says why.</p>';
  if (s.phase === 'estimating') h += '<p>Each PDF is being prepared and estimated (free). This page follows them; you can leave it and come back from the home page.</p>';
  const gone = s.missing || [], it = gone.length === 1 ? 'that PDF' : 'those PDFs';
  if (s.phase === 'missing') h += '<p class="pp-warn-t" id="bt-missing">The batch can\'t be sent, because ' + (gone.length === 1 ? '1 PDF has' : gone.length + ' PDFs have') + ' no usable estimate: ' +
    some(gone.map(n => '<bdi>' + esc(n) + '</bdi>')) + '.</p><p>' + (gone.length === 1 ? 'The page of that PDF' : 'Each PDF\'s page') + ' says what happened.' +
    (lost ? '</p>' : ' "Get new estimates" tries again for the unfinished PDFs, free. If the estimate fails again, use "Move selected to Trash" to take ' + it +
      ' out of this batch, and the remaining PDFs can be started.</p><div class="pp-row"><button type="button" id="bt-again" data-act="again">Get new estimates</button></div>');
  if (s.phase === 'needs-spend') h += '<p>The app restarted before the batch started, so nothing was sent.</p><div class="pp-row">' +
    (lost ? '' : '<button type="button" id="bt-again" data-act="again">Get new estimates</button>') + '<button type="button" id="bt-dismiss" data-act="dismiss">Dismiss</button></div>';
  if (s.phase === 'ready') {
    if (s.spend && s.spend.ok) h +=
      '<div class="pp-row"><button type="button" class="pp-primary" id="bt-spend" data-act="spend" aria-describedby="' + costIds + '">Start remediation</button>' + reest + '</div>' +
      '<p class="pp-note">' + (s.test ? 'Test: "Start remediation" uses saved replies; nothing is sent to the AI service.' : whatIsSent(T, s.books.length) + (T.books_to_send === T.books_saved ? '' : ' "Expected Cost" is based on the PDFs\' content and may vary. "Max Estimated Cost" is the estimated cost ceiling; it must fit within your spending limits and available credit. The actual cost is usually much lower.')) + '</p>';
    else if (s.spend && s.spend.code === 'no_credit') h += '<p class="pp-warn-t" id="bt-why">' + esc(s.spend.why) + '</p>' +   // U8: stays while it is the reason
      '<div class="pp-row"><button type="button" class="pp-primary" id="bt-credit" data-act="credit">Check credit again</button>' + reest + '</div>';
    else if (!top) {
      const code = s.spend && s.spend.code;
      const more = low ? 'Credit must be added to the AI service account.' + (reest ? ' Then select "Get new estimates".' : '') : code === 'limit' ? esc(s.spend.advice) :
        code === 'damaged' || code === 'held' ? '' : 'Each PDF\'s page says more.';      // the reason is the batch's own, and says what to do
      h += '<p class="pp-warn-t" id="bt-why">' + esc((s.spend && s.spend.why) || 'This batch can\'t be sent yet.') + '</p>' + (more ? '<p>' + more + '</p>' : '') +
        (reest ? '<div class="pp-row">' + reest + '</div>' : '');
    }
  }
  if (reviewed) h += applying ? '<p>You can leave this page while processing continues in the background.</p>' : '<p>Each PDF\'s page says what happened.</p>';
  if (s.to_review.length && s.phase !== 'running' && !s.job_held) h += '<p>' + s.to_review.length + ' PDF' + (s.to_review.length === 1 ? ' is' : 's are') +
    ' ready to review. Open each one from the list; its "Finish review" applies it, and this page and the dashboard follow.' +
    (s.held ? ' ' + s.held + ' of them ' + (s.held === 1 ? 'has' : 'have') + ' missing AI suggestions: open ' + (s.held === 1 ? 'it' : 'each') +
     ' to ask the AI again or to review without them.' : '') + '</p>';      // #151 (review 29 M3)
  const asking = lost ? [] : s.books.filter(b => b.language);    // D4: each PDF that waits for its language, on its own row
  if (asking.length) {
    h += '<h3 id="bt-lang-h">Language of the Scanned Pages</h3><p>' + asking.length + ' PDF' + (asking.length === 1 ? ' has' : 's have') +
      ' scanned pages read by OCR. Choose each one\'s language; its estimate follows. The batch can start once every one is answered.</p>';
    asking.forEach(b => {
      const q = b.language, id = 'bt-lang-' + b.name;                // by the PDF's short name: a redraw keeps its focus and choice
      const opts = (q.suggested ? '' : '<option value="" selected disabled>Choose a language</option>') +
        q.choices.map(c => '<option value="' + esc(c[0]) + '"' + (c[0] === q.suggested ? ' selected' : '') + '>' + esc(c[1]) + '</option>').join('');
      const stop = q.kind === 'reocr' && q.stopped;                    // review 08 C6: intake's CJK stop, asked here too
      h += '<div class="pp-job"><p><b>' + esc(b.book) + '</b>' + (b.file ? '<br><span class="hm-file">Source PDF: ' + esc(b.file) + '</span>' : '') + '</p>' +
        (stop ? '<p>This PDF already has OCR text, but the page images ' + (q.weak ? 'may' : 'seem to') + ' show Chinese, Japanese or Korean text that it lacks. ' +
          'From the pages below, see if they hold such text and choose its language. ' + (q.reread && q.reread.offer === 'pages' ? 'The pages chosen' : 'The scanned pages') +
          ' are read again by OCR in that language; the page images stay exactly as they are. ' +
          'The new OCR text requires approval through "OCR Text Approval" before the PDF is ready to ship.</p>' : '') +
        (q.evidence && q.evidence.length ? '<ul class="pp-note">' + q.evidence.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '') +
        (stop && q.found && q.found.length ? '<ul class="pp-found">' + q.found.slice(0, 4).map(f => {
          const p = String(f.page), l = f.label != null ? String(f.label).trim() : '';
          const cite = l && l !== p ? 'PDF ' + p + ' (printed page ' + l + ')' : 'PDF ' + p;
          const cap = f.weak ? cite + ': a weak signal' + (f.characters != null ? ', ' + f.characters + ' possible character' + (f.characters === 1 ? '' : 's') : '') + '.'   // #227
            : cite + ': ' + (f.characters != null ? f.characters + ' Chinese, Japanese or Korean character' + (f.characters === 1 ? '' : 's') + ' read' : 'Chinese, Japanese or Korean characters read') + '.';
          const src = f.image ? '/run/batches/' + encodeURIComponent(LABEL) + '/' + encodeURIComponent(b.name) + '/cjk-page-' + encodeURIComponent(p) + '.png' : '';
          return '<li>' + (src ? '<img src="' + src + '" alt="' + esc(cite) + ' of the PDF, as scanned" loading="lazy">' : '') + '<p>' + esc(cap) + '</p></li>';
        }).join('') + '</ul>' : '') +
        '<div class="pp-row"><label for="' + esc(id) + '">Language of the Scanned Pages</label><select id="' + esc(id) + '" data-book="' + esc(b.name) + '"' + unsureAttr(q, id) + '>' + opts + '</select>' +
        (q.reread || q.unsure ? '</div>' + unsurePart(q, id) + (q.reread ? rereadPart(q.reread, id) : '') + '<div class="pp-row">' : '') +
        '<button type="button" class="pp-primary" data-act="language" data-book="' + esc(b.name) + '" data-sel="' + esc(id) + '">Continue</button>' +
        (asking.length > 1 && !stop ? '<button type="button" data-act="language-all" data-book="' + esc(b.name) + '" data-sel="' + esc(id) + '">Use for all waiting PDFs</button>' : '') +
        '</div>' + (stop ? stopNotes(q) : '') + '</div>';
    });
  }
  if (s.phase === 'running') h += '<p>You can leave this page while processing continues in the background.</p>';   // each PDF's own status says where it is
  if (s.phase === 'stopped' && s.job && s.job.status !== 'done') h += '<div class="pp-fail">' + (s.not_started ?      // refused before any PDF was started (webapp/failures.py)
    '<h4>' + esc(s.not_started.heading) + '</h4><p>' + esc(s.not_started.meaning) + '</p><h4>Next Steps</h4><p>' + esc(s.not_started.todo) + '</p>' :
    '<h4>Stopped: The Batch Stopped Before Every PDF Finished</h4><p>The PDFs that finished keep their results.</p>') +
    '<details><summary>Details</summary><ul class="pp-note">' + (s.job.exit != null ? '<li>Exit code: ' + esc(s.job.exit) + '</li>' : '') + '<li>Full log: runs/.app/jobs/' + esc(s.job.id) + '.log</li></ul></details></div>';
  if (s.again) h += '<div class="pp-row"><button type="button" id="bt-again" data-act="again">Get new estimates for the unfinished PDFs</button>' +
    '<span class="pp-note">Free. Then "Start remediation" sends those PDFs.</span></div>';
  return h;
}
// Review 08 C4 (the run page's words, webapp/panel.js stopNotes): what each answer at intake's CJK stop does
function stopNotes(q) {
  return '<p class="pp-note">Choosing a language re-runs OCR on ' + (q.reread && q.reread.offer === 'pages' ? 'the pages chosen above. ' :
    (q.pages ? 'all ' + q.pages + ' page' + (q.pages === 1 ? '' : 's') : 'all pages') + ' with OCR text. ') +
    'CJK pages are then read by the AI, with their cost shown before anything is spent, and the new text requires "OCR Text Approval".</p>' +
    '<p class="pp-note">"Keep the existing OCR text" leaves the current OCR text untouched (choose this for cases where the PDF\'s text layer is already satisfactory or the flagged pages are false alarms, such as a map or chart).</p>';
}
// #227: a note beside the list while Japanese is chosen and the check read Han characters and no kana, the same as on a run's page (webapp/panel.js): keep the two in step
function unsureAttr(q, id) { return q.unsure ? ' data-unsure="' + esc(JSON.stringify(q.unsure)) + '" aria-describedby="' + esc(id) + '-unsure"' : ''; }
function unsurePart(q, id) { return q.unsure ? '<p id="' + esc(id) + '-unsure" role="status"></p>' : ''; }      // always there, so that its words are announced when they come
function unsureFor(notes, v) { return (notes && notes[v]) || ''; }      // the notes are made for each choice (webapp/lang.py unsure): no rule here
function unsureShow(sel) {
  const p = sel.dataset.unsure && $(sel.id + '-unsure'); if (!p) return;
  const t = unsureFor(JSON.parse(sel.dataset.unsure), sel.value);
  if (p.textContent !== t) p.textContent = t;
  p.className = t ? 'pp-warn-t' : '';
}
// #227: which pages are read again (webapp/lang.py reread_offer: its pages and its sentences), the same as on a run's page (webapp/panel.js): keep the two in step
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
// Review 08 C5/C6: the confirm after "Continue" at a PDF's CJK stop; resolves true or false
function stopConfirm(q, v, name, opener, choice) {
  return new Promise(res => {
    let d = $('bt-dlg');
    if (!d) { d = document.createElement('dialog'); d.id = 'bt-dlg'; d.className = 'pp-dlg'; d.setAttribute('aria-labelledby', 'bt-dlg-h'); document.body.appendChild(d); }
    const keep = v === 'keep', ps = (q.found || []).map(f => String(f.page));
    const pw = ps.length === 1 ? 'page ' + ps[0] : 'pages ' + ps.slice(0, -1).join(', ') + ' and ' + ps[ps.length - 1];
    const title = keep ? 'Keep the Existing OCR Text?' : 'Re-run OCR?';
    const text = keep ? 'Keep the existing OCR text on ' + (ps.length ? pw : 'these pages') + '?'
                      : rereadConfirm(q, choice || {}, name) + (unsureFor(q.unsure, v) ? ' ' + unsureFor(q.unsure, v) : '');
    d.innerHTML = '<h2 id="bt-dlg-h">' + esc(title) + '</h2><p>' + esc(text) + '</p><div><button type="button" class="pp-primary" value="yes">' +
      esc(keep ? 'Keep the existing OCR text' : 'Re-run OCR') + '</button><button type="button" value="no">Cancel</button></div>';
    const id = opener.id, done = x => { d.close(); ($(id) || opener).focus(); res(x); };
    d.querySelectorAll('button').forEach(x => x.addEventListener('click', () => done(x.value === 'yes')));
    d.oncancel = ev => { ev.preventDefault(); done(false); };
    d.showModal(); d.querySelector('button[value=no]').focus();
  });
}
const money = x => x == null ? 'not recorded' : x < 0.01 && x > 0 ? '< $0.01' : usd(x);
// #145: a PDF's hand-edited copies in its Status cell, as summary.html marks them; a copy with a run page links to it
const edited = r => !(r.edited && r.edited.length) ? '' : '<br><span class="pp-note">Edited cop' + (r.edited.length === 1 ? 'y' : 'ies') + ': ' +
  r.edited.map(c => (c.url ? '<a href="' + esc(c.url) + '">' + esc(c.label) + '</a>' : esc(c.label)) + ' (' + esc(c.words) + ')').join(', ') + '</span>';
const BUSY = new Set(['estimating', 'running']);                // #203: phases with a job of this batch running
// a PDF's status as the home page's pill (batches.py pill()), the rest of the status under it
const status = p => '<span class="hm-pill hm-g-' + esc(p.g) + '">' + esc(p.w) + '</span>' + (p.more ? '<span class="hm-st bt-more">' + esc(p.more) + '</span>' : '');
function dash(s) {                                               // the batch dashboard (P8), in its own card: blank result columns until a PDF is applied
  const rs = s.dashboard || []; if (!rs.length) return '';
  const SAFE = { ok: 'OK', failed: 'Failed', 'not met': 'Not Met', 'not checked': 'Not Checked' };   // #223 A4: report_html.safety_state
  const keep = new Set([...document.querySelectorAll('input[name=trash-pdf]:checked')].map(x => x.value));   // a redraw keeps the ticks
  let h = '<div class="pp-tw" tabindex="0" role="region" aria-labelledby="bt-dash-h"><table class="hm-t bt-dash"><thead><tr><th scope="col" class="hm-sel">Select</th>' +
    ['PDF', 'Status', 'Needs a Person', 'AI Decisions', 'Safety', 'veraPDF (WCAG Rules)', 'AI Cost', 'Pages'].map(x => '<th scope="col">' + x + '</th>').join('') + '</tr></thead><tbody>';
  rs.forEach((r, i) => {
    const x = r.result;
    h += '<tr><td class="hm-sel"><input type="checkbox" name="trash-pdf" value="' + esc(r.name) + '" id="bt-sel-' + i + '" aria-labelledby="bt-n' + i + '"' + (keep.has(r.name) ? ' checked' : '') + '></td>' +
      '<th scope="row" id="bt-n' + i + '"><span class="hm-book">' + esc(r.book) + '</span>' + (r.file ? '<span class="hm-file">Source PDF: ' + esc(r.file) + '</span>' : '') +
      '<span class="hm-acts bt-acts"><a class="pp-btn bt-open" href="' + esc(r.href) + '" id="bt-o' + i + '">Open</a> ' + rowMenu(r, i) + '</span></th><td>' + status(r.pill) + (x && !x.reviewed ? ' <span class="pp-note">(not reviewed)</span>' : '') + (r.long && !x ? ' <span class="pp-note">(long book)</span>' : '') + edited(r) + '</td>';
    if (!x) { h += '<td></td><td></td><td></td><td></td><td></td><td></td></tr>'; return; }
    h += '<td>' + esc(x.needs) + '</td><td>' + esc(x.ai) + '</td><td>' + esc(SAFE[x.safety] || x.safety) + '</td>' +
      '<td>' + (x.va == null ? 'not run' : (x.vb == null ? '–' : esc(x.vb)) + ' → ' + esc(x.va) + (x.new ? ' <b>(' + esc(x.new) + ' new)</b>' : '') + (x.left ? '<br><small>' + esc(x.left) + '</small>' : '')) + '</td>' +
      '<td>' + esc(r.cost_unread ? (x.cost ? 'at least ' + money(x.cost) : 'not known (damaged record)') : money(x.cost)) + '</td><td>' + esc(x.pages || 'not counted') + '</td></tr>';   // every value escaped (CodeQL js/xss-through-dom, #93)
  });
  return h + '</tbody></table></div><p class="pp-note">Sorted by "Needs a Person", most work first. Automated checks are evidence, not sign-off.' + (s.vera_note ? ' veraPDF: ' + esc(s.vera_note) : '') + '</p>' +
    (BUSY.has(s.phase) ? '<p class="pp-note" id="bt-trash-wait">"Move to Trash" comes back when the batch stops.</p>' :   // #203: the server refuses a move while it runs (trash.why_busy)
    '<div class="pp-row"><button type="button" id="bt-trash-sel" data-trash="selected" data-label="' + esc(LABEL) + '">Move selected to Trash</button>' +
    '<button type="button" id="bt-trash-all" data-trash="batch" data-label="' + esc(LABEL) + '">Move this batch to Trash</button></div>');
}
// T2 (Patrick, 2026-11-07): a "⋯" menu per PDF, the same menu button as My Workspace's (webapp/shared.js): "Edit name"
// (its display name, kept by sha256: never a file, folder or run name) and "New run of this PDF" (a pop-up)
function rowMenu(r, i) {
  const mid = 'bt-m' + i, lab = 'More actions for ' + esc(r.book);
  return '<span class="hm-menu"><button type="button" class="hm-more" id="bt-more-' + esc(r.name) + '" aria-haspopup="menu" aria-expanded="false" aria-controls="' + mid + '" aria-label="' + lab + '">' +
    '<span aria-hidden="true">⋯</span></button><span class="hm-mlist" role="menu" id="' + mid + '" aria-label="' + lab + '" hidden>' +
    '<button type="button" role="menuitem" tabindex="-1" data-edit="batchpdf" data-label="' + esc(LABEL) + '" data-book="' + esc(r.name) + '">Edit name</button>' +
    (r.new_run === false ? '' :                                    // #203: not offered when its PDF can't be found (batches.dashboard)
    '<button type="button" role="menuitem" tabindex="-1" data-dialog="/api/form?what=run&amp;run=' + esc(encodeURIComponent('batches/' + LABEL + '/' + r.name)) + '">New run of this PDF</button>') +
    '</span></span>';
}
async function api(path, b) {
  const r = await fetch(path, b === undefined ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });
  let d = {}; try { d = await r.json(); } catch (e) {}
  return [r.status, d];
}
let timer = null, asks = 0, shown = 0;                           // a slower, older answer never undoes a newer one
// #93 (Patrick's test of the app): on the batch page, the first answer comes with the page (batches.py page()), so "This
// Batch" is drawn at once, with no "Loading…"; every later one is asked for. Read once, then removed.
let first = null;                                                // the batch page's first answer: read by startPage()
async function poll() {
  clearTimeout(timer);
  const n = ++asks;
  try {
    let c, s;
    if (first !== null) { [c, s] = [200, first]; first = null; }   // drawn in this same step: nothing waits for the network
    else [c, s] = await api(POLL);
    if (c === 200 && n > shown) {
      shown = n;
      away = false; const m = $('pp-msg'); if (m && m.dataset.down) drop(m);
      for (const b of s.books) {                                   // read out when it changes; a place in line that moves up is not
        const was = seen[b.name], now = b.status.replace(/^Queued.*/, 'Queued'); seen[b.name] = now;
        if (primed && was && was !== now) live(b.book + ': ' + b.status);
      }
      primed = true; st = s; column(s);
      const bb = $('bt-body');
      // R9 (Patrick's test, 2026-11-07): a redraw never undoes a language chosen but not yet sent, and never happens while
      // a language list has focus (an open list would close under the person); the next poll draws it.
      const ae = document.activeElement, fb = $('bt-cost'), db = $('bt-dash-body');
      if (fb) { const h = facts(s); if (fb.dataset.h !== h) { fb.innerHTML = h; fb.dataset.h = h; } }
      if (db && !db.querySelector('.hm-rename, .hm-more[aria-expanded="true"]')) {   // T2: never under an open menu or name box
        const h = dash(s), keep = ae && ae.id;
        if (db.dataset.h !== h) {
          db.innerHTML = h; db.dataset.h = h; $('bt-dash').hidden = !h;
          if (keep && $(keep)) $(keep).focus();
        }
      }
      if (bb && !(ae && (ae.tagName === 'SELECT' || (ae.closest && ae.closest('.pp-reread'))) && bb.contains(ae))) {   // #227: nor while the pages are typed
        const h = body(s), keep = ae && ae.id;
        if (bb.dataset.h !== h) {
          const chosen = {}; bb.querySelectorAll('select[data-book][data-chosen]').forEach(x => { chosen[x.dataset.book] = x.value; });
          const all = $('bt-caution-all'), open = !!all && all.open;
          bb.innerHTML = h; bb.dataset.h = h;
          if (open && $('bt-caution-all')) $('bt-caution-all').open = true;
          bb.querySelectorAll('select[data-book]').forEach(x => {
            const v = chosen[x.dataset.book];
            if (v && [...x.options].some(o => o.value === v)) { x.value = v; x.dataset.chosen = '1'; }
          });
          rereadRestore(bb);
          if (keep && $(keep)) $(keep).focus();
        }
      }
    }
  } catch (e) {
    const m = $('pp-msg'), said = 'The app is not running, so this page can\'t follow the batch. ' + START;
    if ($('bt-body') && m && (m.hidden || m.classList.contains('pp-okmsg') && !m.querySelector('.pp-undo'))) down(said);
    if ($('bt-body') && !away) live(said);
    away = true;
  }
  const busy = st && (['estimating', 'running'].includes(st.phase) || st.books.some(b => b.tone === 'processing' || b.tone === 'queued'));
  timer = setTimeout(poll, busy ? 2000 : 6000);
}
function startPage() {
first = readBlock('bt-first');
const panel = $('bt-panel');
if (panel) panel.addEventListener('change', e => { if (e.target.matches('select[data-book]')) e.target.dataset.chosen = '1'; });   // the person's choice
if (panel) { panel.addEventListener('change', rereadKeep); panel.addEventListener('input', rereadKeep); }   // #227
// as on the run page (panel.js nextAction): a message that something went well goes at the person's next action, never on a
// timer; an error, a refusal and a message with "Undo" stay
const nextAction = e => {
  const t = e.target.closest && e.target.closest('button, a[href], input, select, textarea, summary'), m = $('pp-msg');
  if (!t || !m || t.closest('.pp-msg') || (t.getAttribute('href') || '').startsWith('#')) return;
  if (m.hidden || !m.classList.contains('pp-okmsg') || m.querySelector('.pp-undo')) return;
  if (m.contains(document.activeElement)) t.focus();
  msg('');
};
document.addEventListener('click', nextAction, true); document.addEventListener('change', nextAction, true);
if (panel) panel.addEventListener('click', async e => {
  const b = e.target.closest('button[data-act]'); if (!b) return;
  const act = b.dataset.act;
  if (act === 'dismiss' && b.classList.contains('pp-x')) { msg(''); $('bt-h').focus(); return; }
  try {                                                            // the button is off while the app answers: one request per click
    let c, r;
    if (act === 'spend') {
      b.disabled = true; [c, r] = await api(API + '/spend', { fingerprint: st.fingerprint });
    } else if (act === 'credit') {                                 // U8: "Check credit again" (free)
      b.disabled = true;
      const [c2, d] = await api('/api/credit', {});
      await poll(); b.disabled = false;
      live(d.usd != null ? 'Credit checked: ' + credit(d.usd, d) + '.' : 'The credit still couldn\'t be checked.');
      const f = $('bt-spend') || $('bt-credit'); if (f) f.focus();
      return;
    } else if (act === 'language' || act === 'language-all') {
      const sel = $(b.dataset.sel), v = sel.value;
      if (!v) { msg('Choose a language first.', false, true); return; }
      const bk = st && st.books.find(x => x.name === b.dataset.book), q = bk && bk.language;
      const stop = !!(act === 'language' && q && q.kind === 'reocr' && q.stopped);
      const choice = stop && v !== 'keep' ? rereadChoice(q.reread, b.dataset.sel) : {};   // #227
      if (stop) {   // review 08 C6: confirm dialog, as on a run's page
        if (choice.scope === 'pages' && !choice.pages) { msg('Enter at least one page to read again, or choose "The whole PDF".', false, true); $(b.dataset.sel + '-pages').focus(); return; }
        if (!await stopConfirm(q, v, sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text : v, b, choice)) return;
      }
      b.disabled = true; [c, r] = await api(API + '/language', act === 'language' ? { book: b.dataset.book, lang: v, ...(stop ? { confirmed: true, ...choice } : {}) } : { all: true, lang: v });   // R10
    } else { b.disabled = true; [c, r] = await api(API + '/' + act, {}); }
    if (c !== 202 && c !== 200) return msg(r.error || 'The app refused this.', false, true);
    // R11: no notice that only repeats the status (the heading that takes focus says it); one that adds something stays
    if (act === 'dismiss') msg('Dismissed: nothing was sent.', true, false);
    else if (act === 'language-all' && ((r.left && r.left.length) || (r.unsure && r.unsure.length))) msg([r.left && r.left.length ? r.left.length + ' PDF' + (r.left.length === 1 ? ' still needs its' : 's still need their') +
      ' own answer: the language chosen isn\'t one of ' + (r.left.length === 1 ? 'its' : 'their') + ' choices (' + r.left.join(', ') + ').' : '',
      r.unsure && r.unsure.length ? 'The language chosen may not fit the characters read in ' + r.unsure.join(', ') + '. Compare ' + (r.unsure.length === 1 ? 'its' : 'their') + ' pages with that language before the batch starts.' : ''].filter(Boolean).join(' '), false, false);   // #227
    else msg('');
    await poll(); $('bt-phase').focus();
  } catch (err) { down('The app is not running. ' + START, true); }
  finally { b.disabled = false; }
});
// review 09 L1: after "Move selected to Trash", the page names the PDFs moved (as the home page does), once, with "Undo"
// (#96); after that Undo, the PDFs put back
const gone = $('bt-trashed');
if (gone) {
  const qp = new URLSearchParams(location.search); ['trashed', 'trashed_more', 'undo', 'restored', 'restored_more'].forEach(k => qp.delete(k));
  history.replaceState(null, '', location.pathname + (qp.toString() ? '?' + qp : ''));
  msg(gone.textContent, true, true, gone.dataset.undo || null); gone.remove();
}
poll();
}
window.Pdfrem.batchPage = startPage;
window.Pdfrem.batchNav = wire;                                    // the page's second call, right after the button
window.Pdfrem.batchNow = poll;                                    // panel.js: this PDF's status changed (shipped, evaluated): asked at once
if (!ON_PAGE) poll();                                           // a book's page: the statuses are kept current
}

const P = window.Pdfrem = window.Pdfrem || {};
P.batchNav = startNav; P.batchPage = P.batchPage || (() => {});
})();
