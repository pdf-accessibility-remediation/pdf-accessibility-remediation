// scorecard.js: the pop-up boxes of notes and full results, and the scorecard's folding areas (scorecard.css has their
// styles). One copy for three pages: report_html.py puts it inside review.html's one script, the evaluation page loads it
// from /app/, and the app's run page calls PdfremCard again when it swaps in a newer scorecard (webapp/panel.js).
(function () {
  // a session's notes in a pop-up box, read-only (the app's run page has the same box, webapp/panel.js notesBox). One box
  // per session, several open at once; opening one already open brings it to the front. Not modal: the page stays usable
  // beside them. A part's full results open in the same box, but modal: the page behind waits and doesn't scroll. A box
  // moves by its title bar, resizes from its corner, and closes with × or Escape (Escape closes the box that has focus).
  // Focus goes into its text on open and back to the button that opened it on close. Moving it is never needed to read the
  // notes, which scroll inside it.
  var boxes = {}, top = 50, openers = new WeakMap();    // a box → the button that opened it last (no expando on the element)
  function make(key) {
    var d = document.createElement('dialog'), id = 'ndlg-' + key;   // openers.get(d): the button that opened it last
    d.className = 'ndlg'; d.setAttribute('aria-labelledby', id + '-h');
    d.innerHTML = '<div class="nbar"><h2 id="' + id + '-h"></h2>' +
      '<button type="button" class="nx" aria-label="Close the notes"><span aria-hidden="true">×</span></button></div>' +
      '<div class="nbody" tabindex="0" role="region" aria-labelledby="' + id + '-h"></div>';
    document.body.appendChild(d);
    function put(x, y) {                // kept inside the window
      d.style.left = Math.max(0, Math.min(innerWidth - 80, x)) + 'px'; d.style.top = Math.max(0, Math.min(innerHeight - 40, y)) + 'px';
    }
    function close() { d.close(); var o = openers.get(d); if (o) o.focus(); }
    d.querySelector('.nx').addEventListener('click', close);
    d.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); close(); } });
    d.addEventListener('pointerdown', function () { d.style.zIndex = ++top; });   // a click brings it to the front
    d.querySelector('.nbar').addEventListener('pointerdown', function (e) {   // drag by the title bar (not its close button)
      if (e.button || e.target.closest('.nx')) return;
      var dx = e.clientX - d.offsetLeft, dy = e.clientY - d.offsetTop, bar = e.currentTarget;
      bar.setPointerCapture(e.pointerId); e.preventDefault();
      function move(ev) { put(ev.clientX - dx, ev.clientY - dy); }
      function up() { bar.removeEventListener('pointermove', move); bar.removeEventListener('pointerup', up); bar.removeEventListener('pointercancel', up); }
      bar.addEventListener('pointermove', move); bar.addEventListener('pointerup', up); bar.addEventListener('pointercancel', up);
    });
    return d;
  }
  document.documentElement.classList.add('js');        // the evaluation's full results: behind their buttons (shown without the script, and in print)
  // the buttons and the scorecard inside root: the whole page when it loads, or one section put in later (whose full
  // results may have changed: their old boxes go)
  window.PdfremCard = function (root) {
    Array.prototype.forEach.call(root.querySelectorAll('button.mcopen'), function (b) { b.hidden = false; });
    Array.prototype.forEach.call(root.querySelectorAll('button.nopen'), function (b) {
      var key = b.getAttribute('data-session');
      if (boxes[key]) { boxes[key].remove(); delete boxes[key]; }
      b.addEventListener('click', function () {
        var d = boxes[key] || (boxes[key] = make(key));
        openers.set(d, b); d.style.zIndex = ++top;
        if (!d.open) {
          var nb = d.querySelector('.nbody'); d.querySelector('h2').textContent = b.getAttribute('data-title');
          d.querySelector('.nx').setAttribute('aria-label', b.hasAttribute('data-html') ? 'Close the full results' : 'Close the notes');
          if (b.hasAttribute('data-html')) { nb.innerHTML = b.nextElementSibling.innerHTML; nb.className = 'nbody html'; }   // full results: the page's own escaped table
          else nb.textContent = b.nextElementSibling.textContent;
          var n = document.querySelectorAll('dialog.ndlg[open]').length;   // each new box a little lower and to the right
          if (b.hasAttribute('data-html')) d.showModal(); else d.show();
          d.style.left = Math.max(0, (innerWidth - d.offsetWidth) / 2 + 24 * n) + 'px'; d.style.top = Math.max(0, (innerHeight - d.offsetHeight) / 3 + 24 * n) + 'px';
          d.querySelector('.nbody').scrollTop = 0;
        }
        // full results are for reading: focus goes to the box's heading (a read-only table follows it); a session's notes:
        // to their text, as before. Either way, closing returns focus to the button (openers)
        if (b.hasAttribute('data-html')) { var h = d.querySelector('h2'); h.tabIndex = -1; h.focus(); }
        else d.querySelector('.nbody').focus();
      });
    });
    // the scorecard: each area's name becomes a button for its details, which are all shown without the script and in print
    Array.prototype.forEach.call(root.querySelectorAll('table.sc'), function (t) {
      var all = t.parentNode.querySelector('.sc-all'), list = [];
      function sync() {
        var on = list.every(function (b) { return b.getAttribute('aria-expanded') === 'true'; });
        all.textContent = on ? 'Hide all details' : 'Show all details'; all.setAttribute('aria-expanded', on);
      }
      function show(b, on) { b.setAttribute('aria-expanded', on); document.getElementById(b.getAttribute('aria-controls')).classList.toggle('shut', !on); }
      Array.prototype.forEach.call(t.querySelectorAll('.sc-name'), function (s) {
        var b = document.createElement('button'); b.type = 'button'; b.className = 'sc-name'; b.textContent = s.textContent;
        b.setAttribute('aria-controls', s.getAttribute('data-det')); s.parentNode.replaceChild(b, s); list.push(b); show(b, false);
        b.addEventListener('click', function () { show(b, b.getAttribute('aria-expanded') !== 'true'); sync(); });
      });
      all.addEventListener('click', function () { var on = all.getAttribute('aria-expanded') !== 'true'; list.forEach(function (b) { show(b, on); }); sync(); });
      all.hidden = false; sync();
    });
  };
})();
