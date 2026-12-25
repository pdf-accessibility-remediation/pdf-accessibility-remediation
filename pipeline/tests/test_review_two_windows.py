"""One review open in two windows (302): no choice, note, addition or tick made in one is lost because of the other, and a
person is told where the two differ. The server refuses to write over a version the page didn't start from
(review/server.py); the page joins the two, piece by piece, and sends the result (review/page.html, "two windows")."""
import json, os, re, subprocess, threading, urllib.error, urllib.request
import pytest
from review import core, sessions as S
from test_dates import js_file_cmd, js_runner
from test_review_sessions import free_port, run_folder, up

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = open(os.path.join(HERE, '..', 'review', 'page.html'), encoding='utf-8').read()
CARD, OTHER, ALT = 'retype:10 0 R', 'retype:12 0 R', 'alt:20 0 R'

# ---------------------------------------------------------------- the server, with two made-up windows
@pytest.fixture
def served(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R); items = core.build_items(ai, dg)
    S.save(p['items'], {'book': 'book.pdf', 'run': 'run', 'pages': 5, 'pdf': '', 'groups': core.GROUPS, 'levels': core.LEVELS,
                        'add_kinds': core.ADD_KINDS, 'items': items, 'addable': core.addable(ai, dg),
                        'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'}})
    port = free_port()
    t = threading.Thread(target=lambda: __import__('review.server', fromlist=['serve']).serve(p['dir'], '2026-10-31', port, open_browser=False), daemon=True)
    t.start(); up(port)
    def call(path, body=None):
        req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'})
        try:
            with urllib.request.urlopen(req, timeout=20) as r: st, raw = r.status, r.read().decode('utf-8')
        except urllib.error.HTTPError as e: st, raw = e.code, e.read().decode('utf-8')
        return st, (raw if body is None else json.loads(raw))
    def opened(): return re.search(r'"base": "([0-9a-f.]+)"', call('/')[1]).group(1)       # the version a window opened now starts from
    yield call, opened, p['draft'], t
    if t.is_alive(): call('/finish', {**choices(1), 'accept_unreviewed': True, 'gaps_ack': {'figures_without_alt': 'later'}}); t.join(5)

def choices(second, reviewer='Kim', **decisions):
    return {'reviewer': reviewer, 'decisions': {k: {'status': v} for k, v in decisions.items()}, 'additions': [],
            'saved_at': f'2026-10-31T12:00:{second:02d}.000Z'}

def of(second, base, win, d, **more): return {**choices(second), 'decisions': {k: {'status': v} for k, v in d.items()}, 'base': base, 'win': win, **more}

@pytest.mark.parametrize('path', ['/keep', '/save', '/draft', '/finish'])
def test_a_window_that_started_from_an_older_version_writes_nothing_and_gets_the_other_windows_choices(served, path):
    call, opened, draft, _ = served
    a, b = opened(), opened()
    assert a == b
    st, one = call('/keep', of(1, a, 'A', {CARD: 'approved'}))
    assert st == 200 and one['kept'] and one['base'] != a
    before = open(draft, 'rb').read()
    st, two = call(path, of(2, b, 'B', {OTHER: 'rejected'}))
    assert st == 200 and two['moved'] and two['base'] == one['base'] and two['saved']['decisions'] == {CARD: {'status': 'approved'}}
    assert not two.get('finished') and open(draft, 'rb').read() == before
    st, both = call('/keep', of(3, two['base'], 'B', {CARD: 'approved', OTHER: 'rejected'}))          # joined by the page, sent again
    assert both['kept'] and set(S.load(draft)['decisions']) == {CARD, OTHER}

def test_a_window_alone_is_never_told_of_another_even_when_its_save_arrives_late(served):
    call, opened, draft, _ = served
    v0 = opened()
    v1 = call('/keep', of(5, v0, 'A', {CARD: 'approved', OTHER: 'approved'}))[1]['base']
    late = call('/keep', of(4, v0, 'A', {CARD: 'approved'}))[1]                          # sent before, handled after: as today
    assert late['older'] and 'moved' not in late and len(S.load(draft)['decisions']) == 2
    again = call('/save', of(6, v0, 'A', {CARD: 'rejected', OTHER: 'approved'}))[1]      # its answer to the first save was still on the way
    assert again['saved'] is True and again['base'] != v1 and S.load(draft)['decisions'][CARD] == {'status': 'rejected'}

def test_a_late_save_of_a_window_never_undoes_what_another_window_saved_since(served):
    call, opened, draft, _ = served
    v0 = opened()
    v1 = call('/keep', of(1, v0, 'A', {CARD: 'approved'}))[1]['base']
    call('/keep', of(2, v1, 'B', {CARD: 'approved', ALT: 'approved'}))
    assert call('/keep', of(9, v1, 'A', {CARD: 'rejected'}))[1]['moved'] and ALT in S.load(draft)['decisions']

def test_the_order_of_versions_counts_not_the_clock(served):
    """A window's clock can be behind what is saved (another computer's): its save from the saved version is kept."""
    call, opened, draft, _ = served
    v1 = call('/keep', of(30, opened(), 'A', {CARD: 'approved'}))[1]['base']
    assert call('/keep', of(10, v1, 'B', {CARD: 'approved', OTHER: 'approved'}))[1]['kept'] and OTHER in S.load(draft)['decisions']

def test_a_page_from_before_the_fix_names_no_version_and_is_handled_as_before(served):
    call, opened, draft, _ = served
    call('/keep', of(1, opened(), 'A', {CARD: 'approved'}))
    st, b = call('/keep', choices(2, **{OTHER: 'approved'}))
    assert b['kept'] and 'base' not in b and 'moved' not in b and list(S.load(draft)['decisions']) == [OTHER]
    assert call('/keep', choices(1))[1]['older']

def test_finish_in_the_older_window_waits_for_both_windows_choices(served):
    call, opened, draft, t = served
    a, b = opened(), opened()
    call('/keep', of(1, a, 'A', {CARD: 'approved'}))
    more = {'accept_unreviewed': True, 'gaps_ack': {'figures_without_alt': 'later'}}
    st, r = call('/finish', of(2, b, 'B', {OTHER: 'rejected'}, **more))
    assert st == 200 and r['finished'] is False and r['needs'] == 'joined' and t.is_alive()
    st, r = call('/finish', of(3, r['base'], 'B', {CARD: 'approved', OTHER: 'rejected'}, **more))
    t.join(5)
    assert r['finished'] and {k: v['status'] for k, v in S.load(draft)['decisions'].items()} == {CARD: 'approved', OTHER: 'rejected'}

def test_a_page_of_another_review_is_refused(served):
    call, opened, draft, _ = served
    st, b = call('/keep', of(1, '0' * 12 + '.' + '0' * 16, 'A', {CARD: 'approved'}))
    assert st == 400 and 'another review' in b['error'] and not os.path.exists(draft)

def test_a_window_opened_later_starts_from_the_choices_as_they_are_now(served):
    call, opened, _, _ = served
    v = call('/keep', of(1, opened(), 'A', {CARD: 'approved'}))[1]['base']
    page = call('/')[1]
    assert f'"base": "{v}"' in page and '"saved": {"reviewer": "Kim", "decisions": {"retype:10 0 R": {"status": "approved"}}' in page

# ---------------------------------------------------------------- the page, with two made-up windows and a made-up server
def part(start, end):
    i = PAGE.index(start); return PAGE[i:PAGE.index(end, i)]

WINDOWS = r"""
const disk = { v: 'v0', saved: {}, writes: 0, finished: false }, storage = new Map();
const localStorage = new Proxy({ getItem: k => storage.has(k) ? storage.get(k) : null, setItem: (k, v) => { storage.set(k, v); }, removeItem: k => { storage.delete(k); } },
  { ownKeys: () => [...storage.keys()], getOwnPropertyDescriptor: (t, k) => ({ value: storage.get(k), enumerable: true, configurable: true }) });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const wait = ms => new Promise(go => setTimeout(go, ms));
let failed = [], KEYS = 0;
const is = (name, got, want) => { if (!same(got, want)) failed.push(name + ': ' + JSON.stringify(got) + ' instead of ' + JSON.stringify(want)); };
function opened() {                                    // one window: the page's own code, with a made-up page around it
  const DATA = { base: disk.v, saved: JSON.parse(JSON.stringify(disk.saved)), reviewer_default: 'Pat', word_forms_addable: true,
                 languages: { dictionary_rule: { lang: 'ja', scope: 'entries', confirmed: false, declined: false } } };
  const SESSION = { name_default: 'Session 2' }, KEY = 'review:book', OCR_ONLY = false, LANGS = { total: 0 }, addById = { 'add:alt:9 0 R': 1 }, aid = a => 'add:' + a.kind + ':' + a.target;
  const srv = DATA.saved; let finished = false, finishing = false, OCR = null, GAPS = null, drawn = 0, checked = 0, alerted = '';
  const document = { getElementById: () => null, addEventListener: () => {} };
  const twDraw = () => { drawn++; }, twSay = () => {}, gotCheck = () => { checked++; }, refreshMoves = () => {}, ocrLive = () => {}, draftCheckStale = () => {};
  @PIECES@
  @STATE@
  @SAVES@
  saveAlert = t => { alerted = t || ''; };
  @POST@
  @ADD@
  async function postOnce(path, x) {                   // the server's contract, as the tests above hold it to
    if (disk.finished) return [409, { error: 'Finish has started' }];
    const body = JSON.parse(JSON.stringify({ ...state, ...x })); await wait(1);
    if (x.base !== disk.v) return [200, { moved: true, saved: JSON.parse(JSON.stringify(disk.saved)), base: disk.v }];
    const { base, win, ...sv } = body; if (!same(sv, disk.saved)) { disk.saved = sv; disk.v = 'v' + (++disk.writes); }
    if (path === '/finish') { disk.finished = true; return [200, { finished: true }]; }
    return [path === '/draft' ? 202 : 200, { base: disk.v, problems: {}, gaps: [] }];
  }
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many), twName = k => k, TW_ASK = 'Not finished: two windows differ';
  let said = ''; const msg = t => { said = t; };
  @FINISH@ return 'the dialog'; }                      // the button's way up to its dialog
  return { pressFinish: async () => { said = ''; return [await askFinish(), said]; }, state: () => state, open: () => twOpen, news: () => twNews, alerted: () => alerted, drawn: () => drawn, post, persist, take: twTake,
    decide: (id, d) => { state.decisions[id] = d; persist(); },
    keep: async () => { do await saveNow(); while (dirty); clearTimeout(saveTimer); } };
}
const fresh = saved => { storage.clear(); Object.assign(disk, { v: 'v0', saved: saved || {}, writes: 0, finished: false }); };
"""

def windows(tmp_path, code):
    src = (WINDOWS.replace('@PIECES@', part('const TW_DEFAULTS = {', '// ---- end of two windows (the pieces)'))
           .replace('@STATE@', part('let state = { reviewer: srv.reviewer', 'const OWN_PLACE'))
           .replace('@SAVES@', part('function persist()', '// #227: a verdict goes after').replace('function saveAlert', 'let saveAlert = function'))
           .replace('@POST@', part('const TW_PATHS', 'async function postOnce'))
           .replace('@ADD@', part('let twTyped = 0', 'function twDraw(keys)'))
           .replace('@FINISH@', part('async function askFinish()', 'const bad = chk')))
    cmd = js_file_cmd(src + '(async () => {' + code + "\nconsole.log(failed.length ? failed.join('\\n') : 'as expected'); process.exit(0); })().catch(e => { console.log(String(e.stack)); process.exit(1); });", tmp_path)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == 'as expected', r.stdout + r.stderr

node = pytest.mark.skipif('node' not in ' '.join(js_runner() or []), reason='node does not run here')

@node
def test_what_two_windows_changed_is_joined_piece_by_piece(tmp_path):
    windows(tmp_path, r"""
  // changed in one window only: both count, whatever kind of change it is
  fresh({ reviewer: 'Kim', decisions: { gone: { status: 'approved' }, x: { status: 'approved' } }, additions: [], bulk_undo: { 7: { bulk: ['a'] } } });
  let a = opened(), b = opened();
  a.decide('one', { status: 'approved' }); a.state().session_notes = 'from A'; a.state().additions.push({ kind: 'alt', target: '9 0 R', value: 'A fan' });
  delete a.state().decisions.gone; a.state().bulk_undo[7].bulk = ['a', 'b']; a.state().dictionary_rule = { lang: 'ja', scope: 'entries', confirmed: true, declined: false, overrides: { f1: { action: 'untag' } } };
  a.persist(); await a.keep();
  b.decide('two', { status: 'changed', value: 'H2' }); b.state().decisions.x.note = 'from B'; b.state().reviewer = 'Lee'; b.state().session_name = 'Evening'; b.state().held_back_draft = { count: 3, sha: 'q' };
  b.state().bulk_undo[7].bulk = ['a', 'c']; b.state().dictionary_rule = { lang: 'ja', scope: 'entries', confirmed: false, declined: false, overrides: { f2: { action: 'tag', lang: 'ko' } } };
  b.persist(); await b.keep();
  let s = disk.saved;
  is('decisions', s.decisions, { x: { status: 'approved', note: 'from B' }, one: { status: 'approved' }, two: { status: 'changed', value: 'H2' } });
  is('the rest', [s.session_notes, s.reviewer, s.session_name, s.held_back_draft, s.additions.length, s.bulk_undo[7].bulk], ['from A', 'Lee', 'Evening', { count: 3, sha: 'q' }, 1, ['a', 'b', 'c']]);
  is('the rule', [s.dictionary_rule.confirmed, s.dictionary_rule.overrides], [true, { f1: { action: 'untag' }, f2: { action: 'tag', lang: 'ko' } }]);
  is('told, nothing open', [b.news(), b.open()], [true, []]);
  // the first window gets the second one's with its next save
  a.decide('three', { status: 'seen' }); await a.keep();
  is('all in the first window', [Object.keys(a.state().decisions).sort(), a.state().reviewer, a.news()], [['one', 'three', 'two', 'x'], 'Lee', true]);
  // the same change in both, by other people through other buttons: nothing to say
  fresh(); a = opened(); b = opened();
  a.decide('one', { status: 'approved', by: 'Kim', places: ['p1', 'p2'] }); await a.keep(); b.decide('one', { status: 'approved', by: 'Lee', bulk: 'x', places: ['p2', 'p1'] }); await b.keep();
  is('the same', [b.open(), b.news(), disk.saved.decisions.one.by], [[], false, 'Kim']);
  // page numbers taken out of a group before it has a choice (#227): out in either window is out in both, and no choice to report
  fresh(); a = opened(); b = opened(); const out = (sha, ...except) => ({ sha, except });
  a.state().pn_out = { r1: out('s', 2), sure: out('t', 4) }; a.persist(); await a.keep(); b.state().pn_out = { r1: out('s', 5, 1), unsure: out('u', 0) }; b.persist(); await b.keep();
  is('taken out in both', disk.saved.pn_out, { r1: out('s', 1, 2, 5), sure: out('t', 4), unsure: out('u', 0) }); is('no choice yet', [b.open(), b.news()], [[], false]);
""")

@node
def test_a_piece_changed_differently_keeps_the_saved_choice_and_lists_the_other(tmp_path):
    windows(tmp_path, r"""
  const differ = async (first, second, key) => {
    fresh(); const a = opened(), b = opened();
    first(a.state()); a.persist(); await a.keep(); const kept = JSON.stringify(disk.saved);
    second(b.state()); b.persist(); await b.keep();
    is(key, b.open().map(o => o.key), [key]);
    const { saved_at, ...was } = JSON.parse(kept), { saved_at: _, ...now } = disk.saved; is(key + ' as saved', now, was);
    return b;
  };
  const place = p => s => { s.decisions['language:w'] = { status: 'approved', places: p }; };
  let b = await differ(s => { s.decisions.one = { status: 'approved' }; }, s => { s.decisions.one = { status: 'rejected' }; }, 'decision:one');
  is('the other choice', b.open()[0].now, { status: 'rejected' });
  await differ(place(['p1']), place(['p2']), 'decision:language:w');
  await differ(s => { s.decisions.one = { note: 'A' }; }, s => { s.decisions.one = { note: 'B' }; }, 'note:one');
  await differ(s => { s.additions = [{ kind: 'alt', target: '9 0 R', value: 'A' }]; }, s => { s.additions = [{ kind: 'alt', target: '9 0 R', value: 'B' }]; }, 'added:add:alt:9 0 R');
  const group = (on, more) => s => { s.additions = [{ kind: 'heading_group', target: 'g5-0-R', value: { level: 'H2', on }, ...more }]; };
  b = await differ(group(['5 0 R', '6 0 R']), group(['5 0 R']), 'added:add:heading_group:g5-0-R');      // its ticks are kept as `on`, a day elsewhere
  is('the other ticks', b.open()[0].now.value, { level: 'H2', on: ['5 0 R'] });
  fresh(); let x = opened(), y = opened();                             // the same ticks in another order, by another person: no difference
  group(['5 0 R', '6 0 R'], { by: 'Kim' })(x.state()); x.persist(); await x.keep();
  group(['6 0 R', '5 0 R'], { by: 'Lee', names: { '5 0 R': 'Lee' } })(y.state()); y.persist(); await y.keep();
  is('the same ticks', [y.open(), disk.saved.additions[0].by], [[], 'Kim']);
  await differ(s => { s.reviewer = 'Kim'; }, s => { s.reviewer = 'Lee'; }, 'reviewer');
  await differ(s => { s.session_name = 'A'; }, s => { s.session_name = 'B'; }, 'session_name');
  await differ(s => { s.session_notes = 'A'; }, s => { s.session_notes = 'B'; }, 'session_notes');
  await differ(s => { s.held_back_draft = { count: 1, sha: 'a' }; }, s => { s.held_back_draft = { count: 2, sha: 'b' }; }, 'held');
  await differ(s => { s.dictionary_rule = { lang: 'ja', scope: 'entries', confirmed: true, declined: false, overrides: {} }; }, s => { s.dictionary_rule = { lang: 'ja', scope: 'entries', confirmed: false, declined: true, overrides: {} }; }, 'rule');
  await differ(s => { s.dictionary_rule = { lang: 'ja', scope: 'entries', confirmed: false, declined: false, overrides: { f: { action: 'untag' } } }; }, s => { s.dictionary_rule = { lang: 'ja', scope: 'entries', confirmed: false, declined: false, overrides: { f: { action: 'tag', lang: 'ko' } } }; }, 'override:f');
  // open differences outlive the window: the next one opened lists them, once
  let c = opened(); is('after closing', [c.open().map(o => o.key), storage.size], [['override:f'], 1]);
  // a choice made on its card since settles it
  c.state().dictionary_rule.overrides = { f: { action: 'tag', lang: 'ko' } }; c.persist(); await c.keep();
  is('decided', [c.open(), disk.saved.dictionary_rule.overrides.f.lang, storage.size], [[], 'ko', 0]);
""")

@node
def test_finish_and_the_draft_pdf_hold_the_choices_of_both_windows(tmp_path):
    windows(tmp_path, r"""
  fresh(); let a = opened(), b = opened();
  a.decide('one', { status: 'approved' }); await a.keep(); b.decide('two', { status: 'approved' });
  let r = await b.post('/draft'); is('the draft', [r[0], Object.keys(disk.saved.decisions).sort()], [202, ['one', 'two']]);
  a.decide('three', { status: 'approved' }); r = await a.post('/finish');
  is('Finish shows them first', [r[1].needs || r[1].moved, disk.finished, a.news()], [true, false, true]);
  r = await a.post('/finish'); is('then finishes', [r[1].finished, Object.keys(disk.saved.decisions).sort()], [true, ['one', 'three', 'two']]);
  b.decide('late', { status: 'approved' }); await b.keep(); is('the other window is told', /finished in another window/.test(b.alerted()), true);
  // a window closed before its last save: "Finish Review" in another one takes that choice from the browser's copy
  fresh(); a = opened(); b = opened(); a.decide('one', { status: 'approved' });
  is('taken', [b.take(), b.state().decisions.one], [true, { status: 'approved' }]);
""")

@node
def test_the_finish_button_stops_once_for_choices_that_came_from_another_window(tmp_path):
    windows(tmp_path, r"""
  const stop = 'Not finished: choices made in another window were added here. Check them, then select "Finish Review" again. Changed there: ';
  // they come in with the button's own save, or came with an earlier one
  fresh(); let a = opened(), b = opened(); a.decide('one', { status: 'approved' }); await a.keep();
  is('it stops and names it', await b.pressFinish(), [null, stop + 'decision:one']);
  is('once', await b.pressFinish(), ['the dialog', '']);
  for (const k of ['c', 'd', 'e', 'f', 'g', 'h', 'i']) a.state().decisions[k] = { status: 'approved' };
  a.persist(); await a.keep(); b.decide('two', { status: 'approved' }); await b.keep();
  is('after an earlier save', await b.pressFinish(), [null, stop + 'decision:c · decision:d · decision:e · decision:f · decision:g · 2 additional ones']);
  is('once again', (await b.pressFinish())[0], 'the dialog');
  // a window closed before its last save left it in the browser
  fresh(); a = opened(); b = opened(); a.decide('one', { status: 'approved' });
  is('from the browser', [await b.pressFinish(), await b.pressFinish()], [[null, stop + 'decision:one'], ['the dialog', '']]);
  // a difference: decided first, then no second stop for it
  fresh(); a = opened(); b = opened(); a.decide('one', { status: 'approved' }); await a.keep(); b.decide('one', { status: 'rejected' });
  is('two windows differ', await b.pressFinish(), [null, 'Not finished: two windows differ']);
  b.decide('one', { status: 'changed', value: 'P' }); is('decided', (await b.pressFinish())[0], 'the dialog');
  // one window is never stopped
  fresh(); a = opened(); a.decide('one', { status: 'approved' }); is('one window', await a.pressFinish(), ['the dialog', '']);
""")

@node
def test_open_folds_are_open_again_after_the_other_windows_choices_were_drawn(tmp_path):
    """The page is drawn again with every fold closed. A list inside a fold is drawn when it opens, and a fold inside that list is found after it."""
    code = part('function twFolds()', 'function twDraw(keys)') + r"""
const fold = (name, long, inner) => ({ name, open: false, dataset: long ? { long } : {}, inner, parentElement: { closest: () => card } });
let card; const langBox = { contains: d => d.name === 'language' };
const drawn = () => { const list = fold('list', 'hl:1', [fold('in the list')]), all = [fold('details'), list, fold('last'), fold('language')], seen = d => [d, ...(d.shown || []).flatMap(seen)];
  card = { id: 'card', all, querySelectorAll: () => all.flatMap(seen) }; return card; };
const longDraw = d => { d.shown = d.inner; };
const document = { getElementById: id => id === 'card' ? card : null, querySelectorAll: () => card.querySelectorAll().filter(d => d.open) };
const open = () => document.querySelectorAll().map(d => d.name).join();
drawn(); card.all.slice(1).forEach(d => { d.open = true; }); longDraw(card.all[1]); card.all[1].shown[0].open = true; const before = open();
const again = twFolds(); drawn(); const closed = open(); again(); console.log([before, closed, open()].join(' | '));"""
    r = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == 'list,in the list,last,language |  | list,in the list,last', r.stdout + r.stderr

@node
def test_the_list_names_the_figures_that_stay_in_only_one_window(tmp_path):
    code = part("const FIGS = 'reading_order:figures'", 'function figPager') + part('function twWords(', 'function twSay()') + r"""
const esc = String, plural = (n, one, many) => n + ' ' + (n === 1 ? one : many), pdfPage = n => 'PDF ' + n, langRows = {};
const byId = { [FIGS]: { id: FIGS, context: { moves: [5, 6, 7].map(n => ({ obj: n + ' 0 R', page: n, was_after_page: 9, table: n === 7 })) } } };
const now = stay => ({ status: 'approved', stay }), say = (v, w) => console.log(twWords('decision:' + FIGS, v, w));
say(now(['5 0 R']), now(['7 0 R'])); say(now(['7 0 R']), now(['5 0 R']));
say(now([]), now(['7 0 R'])); say({ status: 'rejected', stay: ['5 0 R', '6 0 R', '7 0 R'] }, now(['7 0 R'])); say(null, now([]));"""
    r = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=60)
    assert r.stdout.splitlines() == ['Approved: 2 move, 1 stays where it is. Stays only here: Figure on PDF 5',
                                     'Approved: 2 move, 1 stays where it is. Stays only here: Table on PDF 7',
                                     'Approved: all 3 move', 'Rejected: all 3 stay where they are. Stay only here: Figure on PDF 5, Figure on PDF 6',
                                     'Not reviewed'], r.stdout + r.stderr

@node
def test_one_window_saves_as_before_and_is_told_nothing(tmp_path):
    windows(tmp_path, r"""
  fresh(); let a = opened(); await a.keep(); const first = disk.writes;
  a.decide('one', { status: 'approved' }); is('kept in the browser meanwhile', storage.size, 1); await a.keep();
  a.decide('one', { status: 'rejected' }); await a.keep();
  is('one window', [disk.writes - first, a.news(), a.open(), a.drawn(), a.alerted(), storage.size], [2, false, [], 0, '', 0]);
  // the browser's copy of an earlier version of the page is still read when it is newer
  storage.set('review:book', JSON.stringify({ reviewer: 'Kim', decisions: { old: { status: 'approved' } }, additions: [], saved_at: '2999-01-01T00:00:00.000Z' }));
  a = opened(); is('the old copy', [a.state().decisions, storage.has('review:book'), storage.size], [{ old: { status: 'approved' } }, false, 1]);
  // two windows with nothing changed never write in turns
  fresh(); a = opened(); let b = opened(); await a.keep(); await b.keep(); const n = disk.writes; await a.keep(); await b.keep(); await a.keep();
  is('idle windows', disk.writes, n);
""")

# ---------------------------------------------------------------- a page's OCR text corrected in both windows
def test_a_second_correction_from_an_older_text_is_refused_and_the_first_stays(tmp_path):
    from review import ocr as O, server
    from lib import ocrfix
    from test_cjk_page_readings import cjk_layer
    from test_ocr_corrections import BASE, FIXED, LINES
    from test_ocr_verdict import call, intake, ocr_data, run_folder as ocr_run
    R = ocr_run(tmp_path, it=intake(pages=1), pdf=False); cjk_layer(os.path.join(R, '_intake', 'intake.pdf'), lines=LINES)
    port = free_port(); img = tmp_path / 'img'; img.mkdir()
    t = threading.Thread(target=lambda: server.serve(str(img), '2026-12-25', port, open_browser=False, run_dir=R, lock_held=True, data=dict(ocr_data(R), pages=1)), daemon=True)
    t.start(); up(port)
    box = lambda: json.loads(call(port, '/ocr/text/1.json')[1]).get('correction')                    # what an editor opened now starts from
    def save(text, *mark):
        st, b = call(port, '/ocr-correction', {'page': 1, 'text': text, 'reviewer': 'Kim', 'flow_id': ocrfix.sha(BASE), **({'mark': mark[0]} if mark else {})}); return st, json.loads(b)
    held = lambda: [c['text'] for c in O.corrections(core.load(os.path.join(R, '_intake', 'intake.json')))]
    other = FIXED.replace('lazy', 'hazy')
    def refused(got):
        assert got[0] == 400 and got[1]['error'].startswith('The text of PDF 1 changed since this page was loaded') and 'Copy your text' in got[1]['error'], got
    try:
        assert box() is None                                                                        # both windows open the page here
        assert save(FIXED, '')[0] == 200
        refused(save(other, '')); assert held() == [FIXED]
        assert save(FIXED, '')[0] == 200 and held() == [FIXED]                                      # the same words, or pressed again after a lost answer
        first = box(); assert first['text'] == FIXED
        assert save(other, first['mark'])[0] == 200 and held() == [other]                           # opened again: the person saw the first
        refused(save(FIXED, first['mark'])); assert held() == [other]
        assert call(port, '/ocr-correction', {'page': 1, 'remove': True, 'mark': box()['mark'], 'reviewer': 'Kim'})[0] == 200
        refused(save(FIXED, first['mark'])); assert held() == [] and box() is None                  # taken back in the other window
        assert save(FIXED)[0] == 200 and save(other)[0] == 200 and held() == [other]                # a page opened before this was added: the latest counts
    finally: call(port, '/close', {}); t.join(5)

@node
def test_the_correction_box_starts_from_the_other_windows_text_and_keeps_what_was_typed(tmp_path):
    src = next(x for x in PAGE.splitlines() if x.startswith('function ocrGot(')) + '\n' + PAGE[PAGE.index('async function ocrOpen(n)'):PAGE.index('// an editor with text not saved: Finish')]
    code = r"""
const OCR_SEEN = {}, OCR_TEXT = {}, OCR_FLOW = {}, OCR_FROM = {}, OCR_FIN = {}, OCR_FIXED = {}, OCR_SINCE = {}, ocrEdits = {}, on = {}, sent = [], said = [], failed = [], OCR_ONLY = true;
let OCR = { corrections: [], pages: [{ page: 7 }] }, HAW, now, answer; const state = { reviewer: 'Kim' };
const ocrBox = { querySelectorAll: () => [], addEventListener: (k, f) => { on[k] = f; } }, document = { querySelector: () => null, getElementById: () => null };
const ocrRedraw = () => {}, nav = ocrRedraw, renderOcr = ocrRedraw, renderHaw = ocrRedraw, ocrStopDone = ocrRedraw, approvalOn = () => false, esc = s => s, fmtDay = s => s, fixSay = (n, t, err) => { said.push([t, !!err]); };
const fixOf = n => OCR.corrections.find(c => c.page === n), confirm = () => true, needName = () => said.push('name');
const fetch = async (u, o) => { if (o) sent.push(JSON.parse(o.body)); const [ok, b] = o ? answer : [true, now]; return { ok, json: async () => b }; };
const is = (what, got, want) => { if (JSON.stringify(got) !== JSON.stringify(want)) failed.push(what + ': ' + JSON.stringify(got)); };
const press = k => on.click({ target: { closest: () => ({ dataset: { page: '7' }, classList: { contains: c => c === k } }) } });
""" + src + r"""
(async () => {
  now = { text: 'a b', flow: 'a b', flow_id: 'f', correction: null }; await ocrOpen(7);
  is('no correction', [ocrEdits[7].text, ocrEdits[7].from], ['a b', 'f']);
  ocrEdits[7].text = 'a mine'; answer = [false, { error: 'The text of PDF 7 changed' }]; await press('ocr-save');
  is('sent', [sent[0].text, sent[0].mark], ['a mine', '']); is('refused', [ocrEdits[7].text, said[0]], ['a mine', ['The text of PDF 7 changed', true]]);
  // opened again, not reloaded: this window's own list has no correction, the server's answer has the other window's
  await press('ocr-cancel'); is('closed', ocrEdits[7], undefined);
  now = { ...now, correction: { text: 'a theirs', mark: 'm1' } }; await ocrOpen(7); is('theirs', [fixOf(7), ocrEdits[7].text], [undefined, 'a theirs']);
  ocrEdits[7].text = 'a both'; answer = [true, { ocr: OCR, recorded: { reviewer: 'Kim', date: 'd' } }]; await press('ocr-save');
  is('saved', [sent[1].text, sent[1].mark, ocrEdits[7]], ['a both', 'm1', undefined]);
  // the same correction as it stands in the finished PDF is what the box has; a correction taken back in the other window is not brought back
  now = { ...now, fixed: 'a carried' }; await ocrOpen(7); is('carried', ocrEdits[7].text, 'a carried');
  OCR = { ...OCR, corrections: [{ page: 7, text: 'a old', mark: 'm0' }] }; now = { text: 'a b', flow: 'a b', flow_id: 'f', correction: null }; await ocrOpen(7); is('taken back', ocrEdits[7].text, 'a b');
  console.log(failed.length ? failed.join('\n') : 'as expected');
})().catch(e => { console.log(String(e.stack)); process.exit(1); });"""
    r = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == 'as expected', r.stdout + r.stderr
