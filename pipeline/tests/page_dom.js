// A small document for the tests of the review page: it reads the page's own HTML, and the page's whole script runs on it in node.
// Enough of a browser for clicks, typing, focus, redraws and answers that come late; no layout (every size is 0) and no styles.
// Used by pagerun.py. Globals it leaves: document, window, and `page`, the test's hands (click, type, choose, tick, press, wait …).
'use strict';
const VOID = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr']);
const RAW = new Set(['script', 'style', 'textarea', 'title']);
const ENT = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0', times: '×', hellip: '…', middot: '·', mdash: '—', ndash: '–' };
const unesc = s => s.replace(/&(#x[0-9a-f]+|#\d+|\w+);/gi, (m, e) => e[0] === '#' ? String.fromCodePoint(/^#x/i.test(e) ? parseInt(e.slice(2), 16) : Number(e.slice(1))) : ENT[e] ?? m);
const escText = s => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c])), escAttr = s => s.replace(/[&"]/g, c => ({ '&': '&amp;', '"': '&quot;' }[c]));
const camel = s => s.replace(/-([a-z])/g, (_, c) => c.toUpperCase()), kebab = s => s.replace(/[A-Z]/g, c => '-' + c.toLowerCase());

class Emitter {
  constructor() { this.heard = []; }
  addEventListener(type, fn, how) { this.heard.push({ type, fn, capture: how === true || !!(how && how.capture), once: !!(how && how.once) }); }
  removeEventListener(type, fn) { this.heard = this.heard.filter(h => h.type !== type || h.fn !== fn); }
  dispatchEvent(e) {                                     // capture down, the target, then up when the event bubbles
    e.target = e.target || this; const path = []; for (let n = this; n; n = n.parentNode || (n === document ? window : null)) path.push(n);
    const call = (n, capture) => {
      e.currentTarget = n;
      for (const h of [...n.heard]) { if (h.type !== e.type || h.capture !== capture || e.stoppedNow) continue; if (h.once) n.removeEventListener(h.type, h.fn); (h.fn.handleEvent || h.fn).call(n, e); }
    };
    for (const n of [...path].reverse()) if (!e.stopped) call(n, true);
    for (const n of path) { if (e.stopped || (n !== this && !e.bubbles)) break; call(n, false); const own = n['on' + e.type]; if (typeof own === 'function') own.call(n, e); }
    return !e.defaultPrevented;
  }
}
class Event {
  constructor(type, more) { Object.assign(this, { type, bubbles: true, defaultPrevented: false, stopped: false, stoppedNow: false, detail: 0 }, more); }
  preventDefault() { this.defaultPrevented = true; }
  stopPropagation() { this.stopped = true; }
  stopImmediatePropagation() { this.stopped = this.stoppedNow = true; }
}
class Node extends Emitter {
  constructor() { super(); this.parentNode = null; this.childNodes = []; }
  get parentElement() { return this.parentNode instanceof Element ? this.parentNode : null; }
  get isConnected() { let n = this; while (n.parentNode) n = n.parentNode; return n === document; }
  get firstChild() { return this.childNodes[0] || null; }
  get lastChild() { return this.childNodes.at(-1) || null; }
  get nextSibling() { const c = this.parentNode ? this.parentNode.childNodes : []; return c[c.indexOf(this) + 1] || null; }
  get previousSibling() { const c = this.parentNode ? this.parentNode.childNodes : []; return c[c.indexOf(this) - 1] || null; }
  contains(n) { for (; n; n = n.parentNode) if (n === this) return true; return false; }
  remove() {
    if (!this.parentNode) return;
    if (document.activeElement && this.contains(document.activeElement)) document.focused = null;      // what is taken off the page can't keep the focus
    this.parentNode.childNodes.splice(this.parentNode.childNodes.indexOf(this), 1); this.parentNode = null;
  }
  put(at, nodes) {
    for (let n of nodes) {
      if (!(n instanceof Node)) n = new Text(String(n));
      if (n instanceof Fragment) { at = this.put(at, [...n.childNodes]); continue; }
      if (n.parentNode === this && this.childNodes.indexOf(n) < at) at--;
      n.remove(); this.childNodes.splice(at++, 0, n); n.parentNode = this;
    }
    return at;
  }
  append(...n) { this.put(this.childNodes.length, n); }
  prepend(...n) { this.put(0, n); }
  appendChild(n) { this.append(n); return n; }
  insertBefore(n, ref) { this.put(ref ? this.childNodes.indexOf(ref) : this.childNodes.length, [n]); return n; }
  removeChild(n) { n.remove(); return n; }
  before(...n) { this.parentNode.put(this.parentNode.childNodes.indexOf(this), n); }
  after(...n) { this.parentNode.put(this.parentNode.childNodes.indexOf(this) + 1, n); }
  replaceWith(...n) { const p = this.parentNode; if (!p) return; const at = p.childNodes.indexOf(this); this.remove(); p.put(at, n); }
  replaceChildren(...n) { for (const c of [...this.childNodes]) c.remove(); this.append(...n); }
  get children() { return this.childNodes.filter(c => c instanceof Element); }
  get firstElementChild() { return this.children[0] || null; }
  get lastElementChild() { return this.children.at(-1) || null; }
  get textContent() { return this.childNodes.map(c => c.textContent).join(''); }
  set textContent(t) { this.replaceChildren(...(t === '' || t == null ? [] : [new Text(String(t))])); }
  all(out = []) { for (const c of this.childNodes) if (c instanceof Element) { out.push(c); c.all(out); } return out; }
  querySelectorAll(sel) { const s = selector(sel); return this.all().filter(e => fits(e, s, this)); }
  querySelector(sel) { const s = selector(sel); return this.all().find(e => fits(e, s, this)) || null; }
  getElementsByTagName(t) { return this.querySelectorAll(t); }
}
class Text extends Node {
  constructor(t) { super(); this.data = t; }
  get textContent() { return this.data; }
  set textContent(t) { this.data = String(t); }
  get outerHTML() { return this.parentNode && RAW.has(this.parentNode.localName) ? this.data : escText(this.data); }
  cloneNode() { return new Text(this.data); }
}
class Fragment extends Node {}
class Element extends Node {
  constructor(tag) {
    super(); this.localName = tag.toLowerCase(); this.tagName = tag.toUpperCase(); this.attrs = new Map(); this.now = {}; this.scrollTop = this.scrollLeft = 0;
    const el = this;
    this.dataset = new Proxy({}, {
      get: (_, k) => typeof k === 'string' ? el.attrs.get('data-' + kebab(k)) : undefined, has: (_, k) => el.attrs.has('data-' + kebab(k)),
      set: (_, k, v) => { el.attrs.set('data-' + kebab(k), String(v)); return true; }, deleteProperty: (_, k) => { el.attrs.delete('data-' + kebab(k)); return true; },
      ownKeys: () => [...el.attrs.keys()].filter(k => k.startsWith('data-')).map(k => camel(k.slice(5))), getOwnPropertyDescriptor: (_, k) => ({ value: el.attrs.get('data-' + kebab(k)), enumerable: true, configurable: true }) });
    this.style = { setProperty(k, v) { this[k] = v; }, removeProperty(k) { delete this[k]; }, getPropertyValue(k) { return this[k] || ''; } };
    this.classList = {
      list: () => (el.attrs.get('class') || '').split(/\s+/).filter(Boolean), contains(c) { return this.list().includes(c); },
      add(...c) { el.attrs.set('class', [...new Set([...this.list(), ...c])].join(' ')); }, remove(...c) { el.attrs.set('class', this.list().filter(x => !c.includes(x)).join(' ')); },
      toggle(c, on = !this.contains(c)) { this[on ? 'add' : 'remove'](c); return on; } };
  }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  removeAttribute(k) { this.attrs.delete(k); }
  hasAttribute(k) { return this.attrs.has(k); }
  toggleAttribute(k, on = !this.attrs.has(k)) { if (on) this.attrs.set(k, ''); else this.attrs.delete(k); return on; }
  get innerHTML() { return this.childNodes.map(c => c.outerHTML).join(''); }
  set innerHTML(h) { this.replaceChildren(...parse(String(h), this.localName)); }
  get outerHTML() {
    const a = [...this.attrs].map(([k, v]) => ' ' + k + (v === '' ? '' : '="' + escAttr(v) + '"')).join('');
    return '<' + this.localName + a + '>' + (VOID.has(this.localName) ? '' : this.innerHTML + '</' + this.localName + '>');
  }
  insertAdjacentHTML(where, h) { this.beside(where, parse(h, this.localName)); }
  insertAdjacentElement(where, e) { this.beside(where, [e]); return e; }
  beside(where, n) { ({ beforebegin: () => this.before(...n), afterbegin: () => this.prepend(...n), beforeend: () => this.append(...n), afterend: () => this.after(...n) })[where](); }
  cloneNode(deep) { const e = new Element(this.localName); e.attrs = new Map(this.attrs); if (deep) e.append(...this.childNodes.map(c => c.cloneNode(true))); return e; }
  matches(sel) { return fits(this, selector(sel), this); }
  closest(sel) { const s = selector(sel); for (let e = this; e instanceof Element; e = e.parentNode) if (fits(e, s, e)) return e; return null; }
  get nextElementSibling() { const c = this.parentNode ? this.parentNode.children : []; return c[c.indexOf(this) + 1] || null; }
  get previousElementSibling() { const c = this.parentNode ? this.parentNode.children : []; return c[c.indexOf(this) - 1] || null; }
  get canFocus() {
    if (!this.isConnected || this.disabled || this.closest('[hidden]') || this.type === 'hidden') return false;
    for (let d = this.closest('details:not([open])'); d; d = d.parentElement && d.parentElement.closest('details:not([open])')) if (!(this.localName === 'summary' && this.parentElement === d) && d !== this) return false;
    return ['button', 'input', 'select', 'textarea', 'summary'].includes(this.localName) || this.attrs.has('tabindex') || (this.localName === 'a' && this.attrs.has('href'));
  }
  focus() {
    if (!this.canFocus || document.activeElement === this) return;
    const was = document.focused; document.focused = this; if (was) was.dispatchEvent(new Event('focusout', { relatedTarget: this })); this.dispatchEvent(new Event('focusin', { relatedTarget: was }));
  }
  blur() { if (document.focused === this) { document.focused = null; this.dispatchEvent(new Event('focusout')); } }
  click() { if (!this.disabled) this.dispatchEvent(new Event('click')); }
  scrollIntoView() {}
  getBoundingClientRect() { return { top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0, x: 0, y: 0 }; }
  getClientRects() { return this.isConnected && !this.closest('[hidden]') ? [this.getBoundingClientRect()] : []; }
  setSelectionRange() {}
  select() {}
  showModal() { this.open = true; }
  show() { this.open = true; }
  close() { this.open = false; this.dispatchEvent(new Event('close', { bubbles: false })); }
  get options() { return this.querySelectorAll('option'); }
  get selectedOptions() { return this.options.filter(o => o.value === this.value).slice(0, 1); }
  get labels() { const id = this.id; return document.querySelectorAll('label').filter(l => l.contains(this) || (id && l.getAttribute('for') === id)); }
  get form() { return this.closest('form'); }
  get value() {
    if (this.localName === 'option') return this.attrs.has('value') ? this.attrs.get('value') : this.textContent;
    if (this.localName === 'select') { const o = this.options; return 'value' in this.now && o.some(x => x.value === this.now.value) ? this.now.value : ((o.filter(x => x.attrs.has('selected')).at(-1) || o[0] || {}).value ?? ''); }
    return 'value' in this.now ? this.now.value : this.localName === 'textarea' ? this.textContent : this.attrs.get('value') ?? (['checkbox', 'radio'].includes(this.type) ? 'on' : '');
  }
  set value(v) { this.now.value = String(v ?? ''); }
  get checked() { return 'checked' in this.now ? this.now.checked : this.attrs.has('checked'); }
  set checked(v) {
    if (v && this.type === 'radio') for (const r of document.querySelectorAll('input[type=radio]')) if (r !== this && r.name === this.name) r.now.checked = false;
    this.now.checked = !!v;
  }
  get open() { return this.attrs.has('open'); }
  set open(v) { if (!!v === this.open) return; this.toggleAttribute('open', !!v); if (this.localName === 'details') this.toggled(); }
  toggled() { queueMicrotask(() => this.dispatchEvent(new Event('toggle', { bubbles: false }))); }
}
for (const k of ['hidden', 'disabled', 'readOnly', 'selected', 'required']) Object.defineProperty(Element.prototype, k, { get() { return this.attrs.has(k.toLowerCase()); }, set(v) { this.toggleAttribute(k.toLowerCase(), !!v); } });
for (const [k, a] of [['id', 'id'], ['className', 'class'], ['name', 'name'], ['type', 'type'], ['title', 'title'], ['href', 'href'], ['src', 'src'], ['alt', 'alt'], ['lang', 'lang'], ['htmlFor', 'for'], ['placeholder', 'placeholder']])
  Object.defineProperty(Element.prototype, k, { get() { return this.attrs.get(a) ?? ''; }, set(v) { this.attrs.set(a, String(v)); } });
Object.defineProperty(Element.prototype, 'tabIndex', { get() { return Number(this.attrs.get('tabindex') ?? -1); }, set(v) { this.attrs.set('tabindex', String(v)); } });

function parse(html, within) {                           // the nodes of a piece of HTML that is well formed, as the page's own is
  if (RAW.has(within)) return html ? [new Text(within === 'textarea' || within === 'title' ? unesc(html) : html)] : [];
  const top = new Fragment(), open = [top], tag = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-z][\w-]*)\s*>|<([a-z][\w-]*)((?:\s+[^\s=>\/"']+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'>]+))?)*)\s*(\/?)>/gi;
  let at = 0, m;
  const text = t => { if (t) open.at(-1).append(new Text(unesc(t))); };
  while ((m = tag.exec(html))) {
    text(html.slice(at, m.index)); at = tag.lastIndex;
    if (m[1]) { const n = m[1].toLowerCase(), i = open.map(e => e.localName).lastIndexOf(n); if (i > 0) open.length = i; continue; }
    if (!m[2]) continue;
    const e = new Element(m[2]);
    for (const a of m[3].matchAll(/([^\s=>\/"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g)) if (!e.attrs.has(a[1].toLowerCase())) e.attrs.set(a[1].toLowerCase(), unesc(a[2] ?? a[3] ?? a[4] ?? ''));
    if (['li', 'option', 'p'].includes(e.localName) && open.at(-1).localName === e.localName) open.pop();
    open.at(-1).append(e);
    if (e.localName === 'details' && e.attrs.has('open')) e.toggled();
    if (VOID.has(e.localName) || m[4]) continue;
    if (RAW.has(e.localName)) { const end = html.toLowerCase().indexOf('</' + e.localName, at), raw = html.slice(at, end < 0 ? html.length : end); e.append(...parse(raw, e.localName)); at = tag.lastIndex = end < 0 ? html.length : html.indexOf('>', end) + 1; continue; }
    open.push(e);
  }
  text(html.slice(at)); const out = [...top.childNodes]; for (const n of out) n.parentNode = null; return out;
}

const SELECTORS = new Map();
function selector(s) { if (!SELECTORS.has(s)) SELECTORS.set(s, split(s, ',').map(chain)); return SELECTORS.get(s); }
function split(s, by) {                                  // at `by`, outside brackets and quotes
  const out = ['']; let deep = 0, q = '';
  for (let i = 0; i < s.length; i++) {
    const c = s[i]; if (c === '\\') { out[out.length - 1] += c + s[++i]; continue; }
    if (q) { if (c === q) q = ''; } else if (c === '"' || c === "'") q = c; else if (c === '(' || c === '[') deep++; else if (c === ')' || c === ']') deep--;
    if (c === by && !deep && !q) out.push(''); else out[out.length - 1] += c;
  }
  return out.map(x => x.trim());
}
function chain(s) {                                      // [[how it is reached, [test, …]], …], the last element first
  const parts = []; let i = 0, how = '';
  const word = /^(?:\\[0-9a-f]{1,6} ?|\\.|[\w-]|[^\x00-\x7f])+/i, plain = t => t.replace(/\\([0-9a-f]{1,6}) ?|\\(.)/gi, (_, h, c) => h ? String.fromCodePoint(parseInt(h, 16)) : c);
  while (i < s.length) {
    const gap = /^\s*([>+~]?)\s*/.exec(s.slice(i)); if (gap[0]) { how = gap[1] || ' '; i += gap[0].length; }
    const tests = [], from = i;
    while (i < s.length && !/[\s>+~]/.test(s[i])) {
      const c = s[i], w = word.exec(s.slice(i + 1));
      if (c === '*') i++;
      else if (c === '#') { const v = plain(w[0]); tests.push(e => e.id === v); i += 1 + w[0].length; }
      else if (c === '.') { const v = plain(w[0]); tests.push(e => e.classList.contains(v)); i += 1 + w[0].length; }
      else if (c === '[') {
        const m = /^\[([\w-]+)\s*(?:([*^$~|]?=)\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|([^\]]*)))?\]/.exec(s.slice(i)); if (!m) throw new Error('selector ' + s);
        const k = m[1], op = m[2], v = op ? plain(m[3] ?? m[4] ?? m[5].trim()) : null; i += m[0].length;
        tests.push(e => { const a = e.getAttribute(k); return a !== null && (!op || (op === '=' ? a === v : op === '^=' ? a.startsWith(v) : op === '$=' ? a.endsWith(v) : op === '*=' ? a.includes(v) : a.split(/\s+/).includes(v))); });
      } else if (c === ':') {
        const name = w[0]; i += 1 + name.length; let arg = null;
        if (s[i] === '(') { let d = 0, j = i; do { if (s[j] === '(') d++; if (s[j] === ')') d--; j++; } while (d); arg = selector(s.slice(i + 1, j - 1)); i = j; }
        const t = { scope: (e, r) => e === r, not: (e, r) => !fits(e, arg, r), is: (e, r) => fits(e, arg, r), has: e => e.all().some(x => fits(x, arg, e)), checked: e => e.checked, disabled: e => e.disabled, focus: e => document.activeElement === e,
          modal: e => e.localName === 'dialog' && e.open, 'first-child': e => !e.previousElementSibling, 'last-child': e => !e.nextElementSibling, empty: e => !e.childNodes.length }[name];
        if (!t) throw new Error('selector :' + name); tests.push(t);
      } else { const n = /^[\w-]+/.exec(s.slice(i)); if (!n) throw new Error('selector ' + s); const v = n[0].toLowerCase(); tests.push(e => e.localName === v); i += n[0].length; }
    }
    if (i === from) throw new Error('selector ' + s);
    parts.unshift([how, tests]); how = '';
  }
  return parts;
}
function fits(e, sel, root) {
  const from = (e, parts, k) => {
    if (!(e instanceof Element) || !parts[k][1].every(t => t(e, root))) return false;
    if (k === parts.length - 1) return true;
    const how = parts[k][0];
    if (how === '>') return from(e.parentNode, parts, k + 1);
    if (how === '+') return from(e.previousElementSibling, parts, k + 1);
    for (let p = how === '~' ? e.previousElementSibling : e.parentNode; p; p = how === '~' ? p.previousElementSibling : p.parentNode) if (from(p, parts, k + 1)) return true;
    return false;
  };
  return sel.some(parts => from(e, parts, 0));
}

class Document extends Node {
  constructor() { super(); this.focused = null; this.title = ''; this.visibilityState = 'visible'; this.readyState = 'complete'; }
  get documentElement() { return this.children[0]; }
  get body() { return this.querySelector('body'); }
  get activeElement() { return this.focused || this.body; }
  getElementById(id) { return id === '' ? null : this.all().find(e => e.id === id) || null; }
  createElement(t) { return new Element(t); }
  createTextNode(t) { return new Text(t); }
  createDocumentFragment() { return new Fragment(); }
  elementFromPoint() { return null; }
  hasFocus() { return true; }
}
const put = (k, v) => Object.defineProperty(globalThis, k, { value: v, writable: true, configurable: true });
const shelf = () => { const m = new Map(); return { getItem: k => m.has(k) ? m.get(k) : null, setItem: (k, v) => { m.set(k, String(v)); }, removeItem: k => { m.delete(k); } }; };
class Watcher { observe() {} unobserve() {} disconnect() {} takeRecords() { return []; } }
put('document', new Document()); put('window', new Emitter());
for (const [k, v] of Object.entries({ Event, Element, HTMLElement: Element, Node, localStorage: shelf(), sessionStorage: shelf(), IntersectionObserver: Watcher, ResizeObserver: Watcher, MutationObserver: Watcher, CSS: { escape: s => String(s).replace(/[^\w-]|^\d/g, c => '\\' + c.codePointAt(0).toString(16) + ' ') },
  getComputedStyle: () => new Proxy({}, { get: (_, k) => k === 'getPropertyValue' ? () => '' : '' }), matchMedia: () => Object.assign(new Emitter(), { matches: false }), requestAnimationFrame: f => setTimeout(f, 0), cancelAnimationFrame: i => clearTimeout(i),
  location: { hash: '', href: 'http://127.0.0.1/', search: '', reload() {} }, history: { replaceState() {}, pushState() {} }, navigator: {}, scrollTo: (x, y) => { page.scrolled = y; }, scrollBy: () => {}, scrollX: 0, scrollY: 0, innerWidth: 1200, innerHeight: 800 })) { put(k, v); window[k] = v; }
put('addEventListener', (...a) => window.addEventListener(...a)); put('removeEventListener', (...a) => window.removeEventListener(...a));

// The server: page.answers[path] = (what was sent, the address) → [status, body]. A path in page.held waits: its requests are put into
// page.asked[path], and the test answers them itself, in any order, with .answer(status, body) or .fail().
const page = { answers: {}, held: new Set(), asked: {}, sent: [], scrolled: null };
put('fetch', (url, o = {}) => {
  const path = String(url).split('?')[0], body = o.body ? JSON.parse(o.body) : null; page.sent.push([path, body, String(url)]);
  const reply = (status, b) => { const text = JSON.stringify(b ?? {}); return { ok: status >= 200 && status < 300, status, json: async () => JSON.parse(text), text: async () => text, headers: { get: () => null } }; };
  if (page.held.has(path)) return new Promise((yes, no) => { (page.asked[path] = page.asked[path] || []).push({ url: String(url), body, answer: (s, b) => yes(reply(s, b)), fail: () => no(new TypeError('Failed to fetch')) }); });
  const a = page.answers[path]; return a ? Promise.resolve(reply(...a(body, String(url)))) : new Promise(() => {});
});
window.fetch = fetch;
Object.assign(page, {
  at: s => typeof s === 'string' ? document.querySelector(s) : s,
  need(s) { const e = page.at(s); if (!e) throw new Error('not on the page: ' + s); return e; },
  click(s) {                                             // as a person does: the focus goes to the button first
    const e = page.need(s); if (e.disabled) throw new Error('disabled: ' + s); e.focus();
    const go = e.dispatchEvent(new Event('click', { detail: 1 }));
    if (go && e.localName === 'summary') e.parentElement.open = !e.parentElement.open;
  },
  tick(s) { const e = page.need(s); e.focus(); e.checked = !e.checked; e.dispatchEvent(new Event('click')); e.dispatchEvent(new Event('input')); e.dispatchEvent(new Event('change')); },
  type(s, t) { const e = page.need(s); e.focus(); e.value = t; e.dispatchEvent(new Event('input')); },
  choose(s, v) { const e = page.need(s); e.focus(); if (!e.options.some(o => o.value === v)) throw new Error('no option ' + v); e.value = v; e.dispatchEvent(new Event('input')); e.dispatchEvent(new Event('change')); },
  press(s, key) { page.need(s).dispatchEvent(new Event('keydown', { key })); },
  wait: async (n = 1) => { for (let i = 0; i < n; i++) await new Promise(go => setTimeout(go, 0)); },
  text: s => { const e = page.at(s); return e ? e.textContent : null; },
  focus: () => { const a = document.activeElement; return !a || a === document.body ? null : a.id || [a.localName, a.dataset.lang || a.dataset.ladd || a.dataset.dict, (a.closest('[data-id], [data-aid]') || { dataset: {} }).dataset.id || (a.closest('[data-aid]') || { dataset: {} }).dataset.aid].filter(Boolean).join(' '); },
});
