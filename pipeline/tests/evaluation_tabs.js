/* tests/evaluation_tabs.js: a small stand-in for a browser, for tests/test_stale_evaluation.py. It reads the evaluation page
   the running app serves, runs the app's own webapp/manual.js on it, and lets a test act in several tabs that share one
   localStorage: type, choose, record, run the page's timers, and lose, hold or refuse an answer on its way.
   Only what manual.js uses is here; an unknown selector is an error, never "nothing found". */
'use strict';
const VOID = new Set(['meta', 'link', 'input', 'br', 'hr', 'img', 'col', 'path', 'circle', 'rect', 'line']);
const plain = t => t.replace(/&(#x?[0-9a-f]+|\w+);/gi, (m, e) => e[0] === '#' ? String.fromCodePoint(e[1] === 'x' ? parseInt(e.slice(2), 16) : +e.slice(1))
  : { amp: '&', lt: '<', gt: '>', quot: '"', nbsp: '\u00a0' }[e] || m);

function matcher(sel) {
  const parts = sel.trim().split(/\s+(?![^[]*\])/).map(c => {
    const tests = []; let rest = c;
    while (rest) {
      let m;
      if ((m = /^[a-z][a-z0-9]*/i.exec(rest))) { const t = m[0].toUpperCase(); tests.push(e => e.tagName === t); }
      else if ((m = /^\.([\w-]+)/.exec(rest))) { const k = m[1]; tests.push(e => e.className.split(/\s+/).includes(k)); }
      else if ((m = /^\[([\w-]+)(?:(\^?)=("[^"]*"|[^\]]*))?\]/.exec(rest))) {
        const [, a, start, q] = m, v = q === undefined ? null : q.replace(/^"|"$/g, '');
        tests.push(e => { const x = e.getAttribute(a); return x !== null && (v === null || (start ? x.startsWith(v) : x === v)); });
      } else if ((m = /^:checked/.exec(rest))) tests.push(e => !!e.checked);
      else if ((m = /^:empty/.exec(rest))) tests.push(e => !e.kids.length);
      else if ((m = /^:focus-visible/.exec(rest))) tests.push(() => true);
      else throw new Error('selector not known here: ' + sel);
      rest = rest.slice(m[0].length);
    }
    return e => tests.every(t => t(e));
  });
  return e => {
    if (!parts[parts.length - 1](e)) return false;
    let i = parts.length - 2;
    for (let p = e.parent; i >= 0 && p; p = p.parent) if (p.tagName && parts[i](p)) i--;
    return i < 0;
  };
}
const matches = (e, sel) => sel.split(',').some(s => matcher(s)(e));

class El {
  constructor(tab, tag, attrs) {
    Object.assign(this, { tab, tagName: tag.toUpperCase(), attrs, kids: [], parent: null, on: {}, style: {} });
    this.disabled = 'disabled' in attrs; this.checked = 'checked' in attrs; this.hidden = 'hidden' in attrs; this.open = 'open' in attrs;
    const self = this, name = k => 'data-' + k.replace(/[A-Z]/g, c => '-' + c.toLowerCase());
    this.dataset = new Proxy({}, { get: (_, k) => self.attrs[name(k)], set: (_, k, v) => { self.attrs[name(k)] = String(v); return true; },
      deleteProperty: (_, k) => delete self.attrs[name(k)] });
    this.classList = { add: c => this.classList.toggle(c, true), toggle: (c, on) => {
      const had = this.className.split(/\s+/).filter(x => x && x !== c); this.className = (on ? [...had, c] : had).join(' '); } };
  }
  get id() { return this.attrs.id || ''; } set id(v) { this.attrs.id = v; }
  get type() { return this.attrs.type; } set type(v) { this.attrs.type = v; }
  get href() { return this.attrs.href; } set href(v) { this.attrs.href = v; }
  get className() { return this.attrs.class || ''; } set className(v) { this.attrs.class = v; }
  get value() { return this.typed !== undefined ? this.typed : this.tagName === 'TEXTAREA' ? this.textContent : this.attrs.value || ''; }
  set value(v) { this.typed = String(v); }
  get checked() { return this.is; }
  set checked(v) {
    this.is = !!v;
    if (v && this.attrs.type === 'radio' && this.tab.root) for (const r of this.tab.root.all('input[type=radio]')) if (r !== this && r.attrs.name === this.attrs.name) r.is = false;
  }
  get textContent() { return this.kids.map(k => typeof k === 'string' ? k : k.textContent).join(''); }
  set textContent(t) { this.kids = t === '' ? [] : [String(t)]; }
  set innerHTML(h) { this.kids = []; parse(this.tab, h, this); }
  get firstChild() { return this.kids[0] || null; }
  get firstElementChild() { return this.kids.find(k => typeof k !== 'string') || null; }
  getAttribute(a) { return a in this.attrs ? this.attrs[a] : null; }
  setAttribute(a, v) { this.attrs[a] = String(v); } removeAttribute(a) { delete this.attrs[a]; }
  add(k) { if (typeof k !== 'string') k.parent = this; this.kids.push(k); }
  appendChild(k) { this.add(k); return k; }
  insertBefore(k, at) { k.parent = this; this.kids.splice(at ? this.kids.indexOf(at) : this.kids.length, 0, k); return k; }
  remove() { this.parent.kids = this.parent.kids.filter(k => k !== this); this.parent = null; }
  *walk() { for (const k of this.kids) if (typeof k !== 'string') { yield k; yield* k.walk(); } }
  all(sel) { return [...this.walk()].filter(e => matches(e, sel)); }
  querySelectorAll(sel) { return this.all(sel); } querySelector(sel) { return this.all(sel)[0] || null; }
  matches(sel) { return matches(this, sel); }
  closest(sel) { for (let e = this; e && e.tagName; e = e.parent) if (matches(e, sel)) return e; return null; }
  contains(x) { for (let e = x; e; e = e.parent) if (e === this) return true; return false; }
  addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); }
  focus() { if (!this.disabled && !this.hidden) this.tab.document.activeElement = this; }
  reset() { for (const e of this.walk()) { if (e.tagName === 'TEXTAREA' || e.attrs.type === 'text') delete e.typed; else if (e.attrs.type === 'radio') e.is = 'checked' in e.attrs; } }
  scrollIntoView() {} getBoundingClientRect() { return { top: 0, bottom: 0 }; }
}
function parse(tab, h, into) {
  const re = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-z0-9]+)>|<([a-z0-9]+)((?:\s+[\w:-]+(?:="[^"]*")?)*)\s*(\/?)>/gi; let at = into, i = 0, m;
  while ((m = re.exec(h))) {
    if (m.index > i) at.add(plain(h.slice(i, m.index)));
    i = re.lastIndex;
    if (m[1]) { let e = at; while (e !== into && e.tagName !== m[1].toUpperCase()) e = e.parent; if (e !== into) at = e.parent; continue; }
    if (!m[2]) continue;
    const attrs = {}; for (const a of m[3].matchAll(/([\w:-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = plain(a[2] || '');
    const e = new El(tab, m[2], attrs); at.add(e);
    if (m[2] === 'script') { const end = h.indexOf('</script>', i); e.kids = [h.slice(i, end)]; i = re.lastIndex = end + 9; tab.scriptRead(e); }
    else if (!m[4] && !VOID.has(m[2])) at = e;
  }
  if (i < h.length) at.add(plain(h.slice(i)));
}

// one localStorage for all tabs; full = true: every write fails, as when the browser's storage is full or turned off
const box = { full: false, data: {} };
const localStorage = new Proxy({}, {
  get: (_, k) => k === 'getItem' ? x => (x in box.data ? box.data[x] : null)
    : k === 'setItem' ? (x, v) => { if (box.full) throw new Error('QuotaExceededError'); box.data[x] = String(v); }
    : k === 'removeItem' ? x => { delete box.data[x]; } : undefined,
  ownKeys: () => Object.keys(box.data), getOwnPropertyDescriptor: (_, k) => ({ enumerable: true, configurable: true, value: box.data[k] }) });
const copies = part => Object.keys(box.data).filter(k => k.startsWith('checks:' + RUN + ':' + part)).map(k => JSON.parse(box.data[k]));

const settle = async () => { for (let i = 0; i < 40; i++) await new Promise(r => setImmediate(r)); };
class Tab {
  // now: the page's clock. net(path, body, send): how each POST is answered; send() really sends it
  constructor(now) { this.now = now || 0; this.timers = new Map(); this.sent = []; this.went = null; this.flying = 0; this.net = (p, b, send) => send(); this.on = {}; }
  static async open(now) {
    const t = new Tab(now); const r = await fetch(ORIGIN + '/run/' + RUN + '/checks'); const h = await r.text();
    if (r.status !== 200) throw new Error('page: ' + r.status);
    t.load(h); await t.idle(); return t;
  }
  load(h) {
    const tab = this;
    this.document = { activeElement: null, documentElement: { classList: { add() {} } }, on: {},
      getElementById: id => { for (const e of this.root.walk()) if (e.attrs.id === id) return e; return null; },
      querySelector: s => this.root.querySelector(s), querySelectorAll: s => this.root.all(s),
      createElement: x => new El(this, x, {}), addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); } };
    const listen = (t, f) => { (this.on[t] = this.on[t] || []).push(f); };
    this.window = { addEventListener: listen };
    const fakeDate = class extends Date { constructor(...a) { super(...(a.length ? a : [tab.now || Date.now()])); } static now() { return tab.now || Date.now(); } };
    let n = 0; const location = { hash: '', search: '', pathname: '/run/' + RUN + '/checks', replace: to => { this.went = to; } };
    const web = async (path, o) => {
      const body = JSON.parse(o.body); this.sent.push([path.split('/').pop(), body]);
      const r = await this.net(path.split('/').pop(), body, async () => {
        this.flying++; try { const x = await fetch(ORIGIN + path, o), b = await x.json(); return answer(x.status, b); } finally { this.flying--; }
      }); this.last = r.status; return r;
    };
    this.root = new El(this, 'root', {});
    this.script = new Function('window', 'document', 'localStorage', 'location', 'history', 'fetch', 'setTimeout', 'clearTimeout', 'Date',
      'addEventListener', 'requestAnimationFrame', 'scrollBy', 'innerHeight', MANUAL);
    this.script(this.window, this.document, localStorage, location, { replaceState() {} }, web,
      (f, ms) => { this.timers.set(++n, [f, ms]); return n; }, i => this.timers.delete(i), fakeDate, listen, f => f(), () => {}, 800);
    parse(this, h, this.root);
  }
  scriptRead(e) { if (this.root && e.textContent === 'Pdfrem.checks()' && this.restore) this.restore(); if (this.root && e.textContent === 'Pdfrem.checks()') this.window.Pdfrem.checks(); }
  $(id) { return this.document.getElementById(id); }
  // until no request of this page is on its way and nothing follows (however busy the computer is; a held answer doesn't count)
  async idle() { for (let calm = 0; calm < 3;) { await settle(); calm = this.flying ? 0 : calm + 1; if (this.flying) await new Promise(r => setTimeout(r, 5)); } }
  // the page's timers of at least `ms` due now (the waits before a save or another try; 50 ms ones only announce)
  async tick(ms) { const due = [...this.timers].filter(([, [, w]]) => w >= (ms || 1000)); due.forEach(([i]) => this.timers.delete(i)); due.forEach(([, [f]]) => f()); await this.idle(); return due.length; }
  waiting() { return [...this.timers.values()].filter(([, w]) => w >= 1000).length; }
  fire(el, type, more) {
    const e = { target: el, type, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...more };
    if (el.disabled && type === 'click') return e;
    for (let x = el; x && x.tagName; x = x.parent) (x.on[type] || []).forEach(f => f.call(x, e));
    (this.document.on[type] || []).forEach(f => f(e)); return e;
  }
  click(el) { return this.fire(el, 'click'); }
  leaving() { const e = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }; (this.on.beforeunload || []).forEach(f => f(e)); return e.defaultPrevented; }
  form(p) { return this.$(p + '-form'); }
  row(p, k) { return this.form(p).all('tr[data-item]').find(r => r.dataset.item === k); }
  type(el, v) { if (el.disabled) throw new Error('typed in a disabled field'); el.value = v; this.fire(el, 'input'); }
  note(p, k, v) { this.type(this.row(p, k).querySelector('textarea[data-note]'), v); }
  choose(p, k, v) { const r = this.row(p, k).all('input[type=radio]').find(x => x.attrs.value === v); if (r.disabled) throw new Error('disabled'); r.checked = true; this.fire(r, 'change'); }
  read(p, k) { const r = this.row(p, k), c = r.querySelector('input[type=radio]:checked'); return [c ? c.attrs.value : '', r.querySelector('textarea[data-note]').value]; }
  fill(p, name, v) {                                               // every check answered, ready to record
    for (const r of this.form(p).all('tr[data-item]')) this.choose(p, r.dataset.item, v || 'pass');
    for (const f of this.form(p).all('[data-field]')) if (f.getAttribute('aria-required') === 'true') this.type(f, f.dataset.field === 'by' ? name || 'Kim' : 'NVDA 2026.1');
    const pages = this.form(p).all('[data-field]').find(f => f.dataset.field === 'fields.pages_checked'); if (pages) this.type(pages, '1');
  }
  record(p) { return this.fire(this.form(p), 'submit'); }
  says(p) { return this.$(p + '-save').textContent; }
  box(p) { const e = this.$(p + '-errs'); return e.hidden ? '' : e.textContent; }
  offer(p) { return this.form(p).all('button[data-kept]'); }
  posts(kind) { return this.sent.filter(x => x[0] === kind).map(x => x[1]); }
}
const checks = async () => (await fetch(ORIGIN + '/api/run/' + RUN + '/checks')).json();
const answer = (status, b) => ({ status, json: async () => b });
const eq = (a, b, what) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(what + ': ' + JSON.stringify(a) + ' is not ' + JSON.stringify(b)); };
const ok = (x, what) => { if (!x) throw new Error(what); };
function gate() { let open; const p = new Promise(r => { open = r; }); return { p, open }; }
