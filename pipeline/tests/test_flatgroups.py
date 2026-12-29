"""#227 (319, 331): "Tables and Lists – Converted to Text" (lib/flatgroups.py). The AI's choice for many tables of one kind is checked ten at a time and
approved together. Each approval is the one a card would give, and none covers a table that wasn't on the screen. Made-up books throughout.

    python -m pytest tests/test_flatgroups.py -q
"""

import json, os, shutil, subprocess, time

import pikepdf
import pytest

from lib import flatgroups as F, plumb_fix, plpages  # noqa: F401
from ports import serving
from review import core, sessions as S
from test_dates import js_file_cmd
from test_hyphens import run
from test_review_draft import call

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
NAME, END = 'Test Reviewer', '// end of the tables and lists converted to text'


# ------------------------------------------------------------------ the groups
def table(n, cols=2, rows=('1. | Where is the boat?', ' | It is in the bay.'), page=None, **more):
    return {
        'obj': f'{n} 0',
        'page': page or n,
        'rows': len(rows),
        'cols': cols,
        'first_rows': list(rows)[:2],
        'row_shapes': [{'text': r} for r in rows],
        **more,
    }


def entries(n, first=('A red boat', 'A blue boat'), items=2, **more):
    return {'obj': f'{n} 0', 'page': n, 'items': items, 'first_items': list(first), **more}


def cards(*objs):
    return [
        {'id': f'flatten:{o["obj"]}', 'key': 'flatten', 'page': o['page'], 'ai': {'obj': o['obj'], 'why': 'x'}}
        for o in objs
    ]


def grouped(tables=(), lists=()):
    return F.groups(
        cards(*tables, *lists), {'tables': list(tables)[:3], 'tables_not_shown': list(tables)[3:], 'lists': list(lists)}
    )


def test_five_alike_decisions_make_a_group_and_four_do_not():
    two, three, lists = (
        [table(n) for n in range(1, 13)],
        [table(n, 3) for n in range(20, 24)],
        [entries(n) for n in range(40, 45)],
    )
    got = grouped(two + three, lists)
    assert [(g['kind'], g['cols'], len(g['rows'])) for g in got] == [('table', 2, 12), ('list', 0, 5)], (
        'four tables with three columns keep their own cards only'
    )
    assert got[0]['rows'][0] == ['flatten:1 0', 2, None] and got[1]['rows'][-1] == ['flatten:44 0', 2, None]
    assert grouped(two[:4], lists[:4]) == [] and F.groups([], {}) == []
    assert F.groups([{**c, 'key': 'keep_lists'} for c in cards(*lists)], {'lists': lists}) == [], (
        'only what the AI converted to text'
    )


REAL = {
    'column names': (F.NAMES, table(1, 3, ('Boat | Length | Built', 'Red | 12 m | 1901'))),
    'names under a title': (
        F.NAMES,
        table(1, 3, ('Boats of the bay |  | ', 'Boat | Length | Built', 'Red | 12 m | 1901')),
    ),
    'names with a year and an empty corner': (F.NAMES, table(1, 4, ('Boats |  | 1901 | 1902', 'Red |  | 3 | 4'))),
    'a column of numbers': (
        F.NUMBERS,
        table(1, 2, ('one. | two.', 'a red boat | 12', 'a blue boat | 1,300', 'an old boat | 7%')),
    ),
    'a column of short entries': (
        F.SHORT,
        table(1, 2, ('one. | two.', 'a red boat | ab', 'a blue boat | cd', 'an old boat | e')),
    ),
    'the overview of a book': (
        F.SAME,
        table(
            1,
            3,
            (
                'Lessons 1-5 | Verbs, | the first kind',
                'Lessons 6-9 | Verbs, | the second kind',
                ' | | and their endings',
                '- Lesson 10 | Nouns. | ',
            ),
        ),
    ),
    'an overview whose first row could be names': (F.SAME, table(1, 2, ('Chapter 1 | Boats', 'Chapter 2 | Sails'))),
}


@pytest.mark.parametrize('what', REAL)
def test_what_looks_like_a_real_table(what):
    why, t = REAL[what]
    assert F.like_table(t) == why


TEXT = {
    'a dialogue': table(1),
    'numbered sentences': table(1, 2, ('1. | The boat is red.', '2. | The boat is blue.', '3. | The boat is old.')),
    'one row': table(1, 2, ('Boat | Length',)),
    'a name and what is said': table(1, 2, ('Kim: | Where is the boat?', 'Lee: | In the bay.')),
    'two people in turn': table(1, 2, ('Maria: | Where is it?', 'Peter: | In the bay.', 'Maria: | Which bay?')),
    'numbers and short words that come back': table(1, 2, ('Q. | Where is it?', 'Q. | Which one is it?')),
    'one row that begins with a word': table(1, 2, ('Lesson 1 | Boats of the bay.',)),
    'nothing known of it': {'obj': '1 0'},
}


@pytest.mark.parametrize('what', TEXT)
def test_what_does_not(what):
    assert F.like_table(TEXT[what]) is None


def test_a_numbered_list_looks_like_a_real_one():
    assert [
        F.like_list(entries(1, f, 3)) for f in (('1. red', '2. blue'), ('a) red', 'b) blue'), ('(4) red', '(5) blue'))
    ] == [F.COUNTED] * 3
    for x in (
        entries(1, ('1. red', '2. blue'), 2),
        entries(1, ('1. red', '3. blue'), 3),
        entries(1, ('1. red', 'blue'), 3),
        entries(1, ('1. red', '2. blue'), 3, items_are='captions'),
        entries(1, (), 0),
    ):
        assert F.like_list(x) is None


def test_what_may_be_a_real_table_stands_first_and_says_why():
    tables = [table(n) for n in range(1, 13)]
    tables[7] = table(8, 2, ('Boat | Length', 'Red | 12 m'))
    (g,) = grouped(tables)
    assert g['rows'][0] == ['flatten:8 0', 2, F.NAMES] and [r[0] for r in g['rows'][1:]] == [
        f'flatten:{n} 0' for n in range(1, 13) if n != 8
    ]


# ------------------------------------------------------------------ a made-up book, from the audit to the result
def book(path, pages=11, down=()):
    """On every page a table of two columns that holds a dialogue. down: pages whose tags give the second column before the first."""
    N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
    pdf = pikepdf.new()
    nums = []
    font = pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding))
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    top = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root, K=A([])))
    root.K = A([top])

    def tag(kind, up, **more):
        e = pdf.make_indirect(D(Type=N.StructElem, S=N('/' + kind), P=up, K=A([]), **more))
        up.K.append(e)
        return e

    for n in range(1, pages + 1):
        page = pdf.add_blank_page(page_size=(432, 648))
        page.obj.Resources = D(Font=D(F1=font))
        page.obj.StructParents = n - 1
        row, out = A([]), ''

        def words(kind, up, text, x, y, size=10):
            nonlocal out
            e = tag(kind, up, Pg=page.obj)
            e.K.append(len(row))
            out += f'/{kind} <</MCID {len(row)}>> BDC BT /F1 {size} Tf {x} {y} Td ({text}) Tj ET EMC\n'
            row.append(e)

        if n == 1:
            words('H1', top, 'Talking of Boats', 40, 600, 22)
        words('P', top, f'Two people of the bay speak of the boats that they have seen, page {n}.', 40, 560)
        t = tag('Table', top)
        for i, (who, what) in enumerate((('Kim:', f'Where is boat number {n}?'), ('Lee:', 'It is in the bay.'))):
            tr = tag('TR', t)
            cells = [(who, 40), (what, 120)]
            for text, x in cells[::-1] if n in down else cells:
                words('P', tag('TD', tr), text, x, 520 - 20 * i)
        page.obj.Contents = pikepdf.Stream(pdf, out.encode('latin-1'))
        nums += [n - 1, pdf.make_indirect(row)]
    root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    with pdf.open_metadata() as m:
        m['dc:title'] = 'Talking of Boats'
    pdf.save(path)
    return str(path)


@pytest.fixture(scope='module')
def audited(tmp_path_factory):
    """(the book, the folder of its audit, the AI's order: every table ordinary text)."""
    d = tmp_path_factory.mktemp('talk')
    src = book(d / 'b.pdf', down=(3,))
    run('audit.py', src, d / '_audit')
    dg = core.load(str(d / '_audit' / 'digest.json'))
    return (
        src,
        d / '_audit',
        {
            'schema': 'workorder/0.2',
            'source': {'sha256': S.sha_file(src)},
            'flatten': [{'obj': t['obj'], 'why': 'a dialogue'} for t in dg['tables']],
        },
    )


def reviewed(tmp_path, audited, decide):
    """The review of the book in tmp_path: decide(the page's groups, a function that asks the server) gives the decisions. Returns (the folder, what the server said)."""
    from review import server

    src, ad, ai = audited
    R = tmp_path / 'run'
    R.mkdir(parents=True)
    shutil.copytree(ad, R / '_audit')
    shutil.copy(src, R / 'b.pdf')
    for f in ('workorder.ai.json', 'workorder.json'):
        (R / f).write_text(json.dumps(ai))
    core.prepare(str(R), str(R / 'b.pdf'))
    groups = F.groups(core.load(str(R / 'review_items.json'))['items'], core.load(str(R / '_audit' / 'digest.json')))
    th = serving(lambda port: server.serve(str(R), '2026-12-25', port, open_browser=False))
    port = th.port
    for _ in range(300):
        try:
            html = call(port, '/')[1].decode()
            break
        except OSError:
            time.sleep(0.1)
    assert json.dumps(groups[0]['rows'][0][0]) in html[html.index('"flat_groups"') :][:300], 'the page has the groups'
    code, said, _ = call(
        port,
        '/finish',
        {
            'reviewer': NAME,
            'decisions': decide(groups, lambda path: json.loads(call(port, path)[1])),
            'additions': [],
            'accept_unreviewed': True,
            'gaps_ack': {'title_kept': 'a test'},
        },
    )
    assert code == 200 and 'error' not in json.loads(said), said
    th.join(20)
    return R


def test_the_words_are_shown_in_the_order_they_are_read(audited, tmp_path, monkeypatch):
    """As in the finished PDF, also where the tags give the second column first: that is what a person has to see."""
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    seen = {}

    def decide(groups, ask):
        (g,) = groups
        assert (g['kind'], g['cols'], len(g['rows'])) == ('table', 2, 11)
        ids = [r[0] for r in g['rows']]
        seen.update(ask('/read-parts?' + '&'.join('id=' + i.replace(' ', '%20') for i in ids[:4])))
        assert list(seen) == ids[:4]
        assert ask('/read-parts?id=document.title&id=nothing') == {} == ask('/read-parts'), (
            'only what stands in a group'
        )
        return {i: {'status': 'approved'} for i in ids}

    R = reviewed(tmp_path, audited, decide)
    said = [[p['text'] for p in x['parts']] for x in seen.values()]
    assert said[0] == ['Kim:', 'Where is boat number 1?', 'Lee:', 'It is in the bay.'] and said[2] == [
        'Where is boat number 3?',
        'Kim:',
        'It is in the bay.',
        'Lee:',
    ]
    one = list(seen.values())[0]
    assert {p['page'] for p in one['parts']} == {1} and one['vis']['1'] == [0, 0, 432, 648]
    a, b = (p['box'] for p in one['parts'][:2])
    assert a[0] == 40 and b[0] == 120 and abs(a[1] - b[1]) < 1 and 115 < a[1] < 125, (
        'each box is where the words stand, from the top'
    )
    run('apply.py', audited[0], R / 'workorder.json', tmp_path / 'out.pdf')
    with pikepdf.open(tmp_path / 'out.pdf') as pdf:
        root = pdf.Root.StructTreeRoot
        assert '/Table' not in [str(k.S) for k in root.K[0].K], 'every table is ordinary text now'
        pages = plpages.Pages(str(tmp_path / 'out.pdf')).pages
        whole = F.Tree(pdf, pages, {p.obj.objgen[0]: n for n, p in enumerate(pdf.pages, 1)}).parts(
            f'{root.K[0].objgen[0]} 0'
        )
    assert (
        not core.load(str(tmp_path / 'out.pdf.log.json'))['rejected']
        and ' '.join(said[0]) in whole[0]['text']
        and ' '.join(said[2]) in whole[0]['text']
    )


# ------------------------------------------------------------------ the button and the single cards write the same
JS = r"""
const D = %s, saved = {}, localStorage = { getItem: k => k in saved ? saved[k] : null, setItem: (k, v) => { saved[k] = String(v); } }, OCR_ONLY = false, finished = false, KEY = 'review:x', DATA = { flat_groups: D.groups };
const asked = [], window = { addEventListener: (k, f) => { on[k] = f; } }, hgStrip = () => '', pagePic = n => '<img data-page="' + n + '">', fetched = [], fetch = async url => { fetched.push(url); throw new Error('no connection'); };
const document = { getElementById: id => { asked.push(id); return id === 'flat-groups' ? window : id === 'ftLive' ? live : null; } }, on = {}, live = {}, byId = {}, marks = {}, items = [], SESSION = null; let writes = 0, view = 'priority';
D.groups.forEach(g => g.rows.forEach(r => { items.push(byId[r[0]] = { id: r[0], key: 'flatten', kind: 'Lists and tables', page: 1, ai: {}, context: { why: 'a dialogue' } }); }));
const nothing = () => {}, sgOwn = nothing, autoNow = () => new Set(), ALT_KEYS = new Set(), typed = nothing, stateName = id => state.decisions[id].status, clearBtn = (attr, what) => '<button ' + attr + '>Clear choice</button>', tc = x => x, pageButtons = nothing, persist = () => { writes++; }, progress = nothing, figEach = () => false, figPress = nothing, markCard = nothing, moreDecided = nothing, keptLine = nothing, figShow = nothing, refreshH1 = nothing, renderOrder = nothing, nav = nothing;
const esc = x => String(x), fmtN = n => String(n), plural = (n, a, b) => n + ' ' + (n === 1 ? a : b), pdfPage = n => 'PDF ' + n, state = { decisions: {}, additions: [], reviewer: 'Kim' };
%s
const g = D.groups[0], ids = g.rows.map(r => r[0]), out = {}, show = () => JSON.stringify(Object.keys(state.decisions).sort().filter(k => Object.keys(state.decisions[k]).length).map(k => [k, state.decisions[k]]));
const row = id => ({ dataset: { ftId: id } }), press = (what, id) => { const box = { dataset: { ftGroup: 0 }, querySelector: () => null, focus: nothing };
  const b = { dataset: { ft: what }, closest: s => s === '[data-ft-group]' ? box : s === '[data-ft-id]' ? (id ? row(id) : null) : b }; on.click({ target: b, preventDefault: nothing }); };
const tick = (id, yes) => on.change({ target: { dataset: { ft: 'tick' }, checked: yes, closest: () => row(id) } });
const art = id => ({ dataset: { id }, querySelector: s => s === '[data-act=clear]' ? {} : null, querySelectorAll: () => [], removeAttribute: nothing }), card = (id, value) => onEdit({ target: { dataset: { act: 'status' }, value, closest: () => art(id) } });
const fresh = () => { state.decisions = {}; ftSeen.clear(); ftKept.ticks = {}; ftKept.undo = {}; ftWrite(); };
"""


def js(tmp_path, groups, body):
    """What the page's own code does with these groups: the choices of a card and those of a group, without a browser."""
    cut = lambda a, b: PAGE[PAGE.index(a) : PAGE.index(b, PAGE.index(a))]
    code = '\n'.join(
        (
            cut('function dec(id)', '\n'),
            cut('const pressed = ', '\n'),
            cut('function wipeChoice(d)', '\nfunction readValue'),
            cut('function onEdit(e)', '\nonCards('),
            cut('// ---- views (#58)', '// ---- end of views'),
            cut('const viewCtx = ', '\n'),
            cut('const cardUnsure = ', '\nfunction card(it)'),
            cut('const navOf = ', '\n'),
            cut('const navCount = ', '\n'),
            cut('const FT = ', END),
        )
    )
    cmd = js_file_cmd(
        JS % (json.dumps({'groups': groups}), code)
        + body
        + '\n(typeof print === "function" ? print : console.log)(JSON.stringify(out));\n',
        tmp_path,
    )
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def some(n=12, odd=1):
    return [
        {
            'id': 'table-2',
            'kind': 'table',
            'cols': 2,
            'rows': [[f'flatten:{i} 0', 2, F.NAMES if i <= odd else None] for i in range(1, n + 1)],
        }
    ]


def test_one_press_and_the_single_cards_write_the_same(audited, tmp_path, monkeypatch):
    """The same decisions in the page, and from them the same order and the same record."""
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    got = {}
    body = (
        "ids.forEach(id => ftSeen.add(id)); press('keep', ids[3]); press('approve'); out.group = state.decisions;\n"
        "fresh(); ids.forEach((id, i) => card(id, i === 3 ? 'rejected' : 'approved')); out.cards = state.decisions;"
    )
    for way in ('group', 'cards'):

        def decide(groups, ask):
            (tmp_path / way).mkdir(exist_ok=True)
            both = js(tmp_path / way, groups, body)
            assert [d.pop('bulk', None) for d in both['group'].values()].count('list') == 10
            assert both['group'] == both['cards'] and len(both['group']) == 11
            return (
                both[way]
                if way == 'cards'
                else {k: {**d, 'bulk': 'list'} if d['status'] == 'approved' else d for k, d in both[way].items()}
            )

        R = reviewed(tmp_path / way, audited, decide)
        rev = core.load(str(R / 'review.json'))
        got[way] = (core.load(str(R / 'workorder.json')), {k: v for k, v in rev.items() if k != 'recorded'})
    assert len(got['group'][0]['flatten']) == 10, 'the one that was kept is a table again'
    assert got['group'] == got['cards']


def test_a_press_covers_only_ticked_rows_that_were_on_the_screen(tmp_path):
    out = js(
        tmp_path,
        some(),
        "ids.slice(0, 5).forEach(id => ftSeen.add(id)); press('keep', ids[1]); tick(ids[2], false); out.ready = ftReady(g); out.acts = ftActs(g); press('approve'); out.one = show();\n"
        "press('undo'); out.two = show(); press('approve'); press('clear', ids[4]); press('keep', ids[4]); press('undo'); out.three = show();",
    )
    assert out['ready'] == ['flatten:4 0', 'flatten:5 0'], (
        'not the one that may be a real table, the rejected one, the one whose tick was cleared, or the seven not seen'
    )
    assert (
        'Approve these 2 tables as converted to text' in out['acts']
        and '6 selected tables in the list above have not been on the screen in full yet' not in out['acts']
        and '5 selected tables in the list above have not' in out['acts']
    )
    assert json.loads(out['one']) == [
        ['flatten:2 0', {'status': 'rejected'}],
        ['flatten:4 0', {'bulk': 'list', 'status': 'approved'}],
        ['flatten:5 0', {'bulk': 'list', 'status': 'approved'}],
    ]
    assert json.loads(out['two']) == [['flatten:2 0', {'status': 'rejected'}]], (
        '"Undo" takes back what the press wrote and nothing else'
    )
    assert json.loads(out['three']) == [
        ['flatten:2 0', {'status': 'rejected'}],
        ['flatten:5 0', {'status': 'rejected'}],
    ], 'a choice made in the row afterwards stays'


def test_the_groups_undo_leaves_a_row_that_another_window_approved_by_hand(tmp_path):
    """The mark `bulk` comes with the saved choices, the presses that can be undone stay in one browser."""
    out = js(
        tmp_path,
        some(6, 0),
        "ids.forEach(id => ftSeen.add(id)); press('approve'); state.decisions[ids[2]] = { status: 'approved' }; out.back = ftUndo(g).length; press('undo'); out.left = show();\n"
        "fresh(); ids.forEach(id => ftSeen.add(id)); press('approve'); press('clear', ids[0]); press('yes', ids[0]); press('undo'); out.here = show();",
    )
    assert (
        out['back'] == 5
        and json.loads(out['left']) == [['flatten:3 0', {'status': 'approved'}]]
        and json.loads(out['here']) == [['flatten:1 0', {'status': 'approved'}]]
    )


def test_a_row_whose_words_cannot_be_shown_is_never_covered(tmp_path):
    out = js(
        tmp_path,
        some(),
        "ids.forEach(id => ftSeen.add(id)); ftWords[ids[4]] = { parts: [], vis: {} }; out.ready = ftReady(g); out.odd = ftTicked(ids[0]); tick(ids[0], true); out.after = ftTicked(ids[0]); saved['review:x:ft'] = 'broken'; ftRead(); out.still = ftTicked(ids[0]);",
    )
    assert (
        'flatten:5 0' not in out['ready']
        and len(out['ready']) == 10
        and (out['odd'], out['after'], out['still']) == (False, True, True)
    )


def test_a_row_counts_only_when_all_of_it_was_on_the_screen(tmp_path):
    """v: a window 400 high whose upper 100 the header covers. Three looks at each piece, however the row is moved through it."""
    out = js(
        tmp_path,
        some(),
        r"""const v = { left: 0, top: 0, right: 800, bottom: 400 }, clear = (x, y) => y > 100, at = (top, height = 600, left = 0) => ({ left, top, width: 800, height });
const go = (tops, sees = clear, view = v, r = at) => { const e = {}; let ok = false; tops.forEach(t => { ok = ftPieces(e, r(t), view, sees); }); return ok; }, three = x => [x, x, x], all = [100, -100, -200].flatMap(three);
out.read = go(all); out.quick = go([100, 100, -100, -100, -200, -200]); out.ends = go([100, -500].flatMap(three), clear, v, t => at(t, 900)); out.start = go([100].flatMap(three)); out.header = go([0, -200].flatMap(three));
out.dialog = go(all, (x, y) => clear(x, y) && !(x > 500 && y > 300)); out.zoomed = go(all, clear, { left: 0, top: 0, right: 400, bottom: 400 }); out.sideways = go([...all, ...all], clear, v, t => at(t, 600, 10));
const e = {}; three(110).forEach(t => ftPieces(e, at(t, 200), v, clear)); out.short = ftPieces(e, at(110, 200), v, clear); out.grown = ftPieces(e, at(110, 260), v, clear);""",
    )
    assert out == {
        'read': True,
        'quick': False,
        'ends': False,
        'start': False,
        'header': False,
        'dialog': False,
        'zoomed': False,
        'sideways': False,
        'short': True,
        'grown': False,
    }


def test_every_part_is_listed_without_a_fold(tmp_path):
    """A wrong order can stand in the last of forty parts: the row counts as looked at, so all of them have to be there."""
    out = js(
        tmp_path,
        some(),
        "ftWords[ids[0]] = { parts: Array.from({ length: 40 }, (_, i) => ({ page: 1, text: 'part ' + (i + 1) + '.', box: [0, 0, 9, 9] })), vis: {} }; out.look = ftLook(ids[0]);",
    )
    assert all(f'<li value="{n}">part {n}.</li>' in out['look'] for n in range(1, 41)) and '<details' not in out['look']


def test_what_could_not_be_loaded_is_said_and_can_be_loaded_again(tmp_path):
    out = js(
        tmp_path,
        some(10, 0),
        'out.first = ftActs(g); ids.slice(0, 7).forEach(id => ftSeen.add(id)); ftFailed.add(ids[7]); ftWords[ids[7]] = { parts: [{}], vis: {} }; out.acts = ftActs(g); out.look = ftLook(ids[8]); ftFailed.add(ids[8]); out.failed = ftLook(ids[8]);\n'
        "press('again'); out.fetched = fetched; ftSeen.add(ids[9]); out.after = ftActs(g);",
    )
    assert (
        '10 selected tables in the list above have not been on the screen' in out['first']
        and '>Go to the first of them</button>' in out['first']
        and 'could not be loaded' not in out['first']
    )
    assert (
        'The words or the picture of 1 table in the list above could not be loaded, so the button leaves it out.'
        in out['acts']
        and '>Load again</button>' in out['acts']
        and '2 selected tables in the list above have not' in out['acts']
    )
    assert '<img data-page="1">' in out['failed'], 'the whole page stands there when the words cannot be shown'
    assert (
        'being read' in out['look']
        and '"Load again"' in out['failed']
        and out['fetched'] == ['/read-parts?id=flatten%3A8%200&id=flatten%3A9%200']
    ), 'only those that are missing'
    assert (
        '2 selected tables in the list above have not been on the screen' in out['after']
        and 'could not be loaded' not in out['after']
    ), 'while they load, nobody has seen them'


def test_a_picture_that_loads_later_is_no_longer_said_to_be_missing(tmp_path):
    """The row is drawn anew when the page of the list is turned, and its picture then loads without "Load again"."""
    out = js(
        tmp_path,
        some(10, 0),
        r"""ftWords[ids[2]] = { parts: [{}], vis: {} }; const load = (id, ...wide) => on.load({ target: { closest: () => ({ dataset: { ftId: id }, querySelectorAll: () => wide.map(w => ({ complete: true, naturalWidth: w })) }) } });
[ids[2], ids[3]].forEach(id => ftFailed.add(id)); load(ids[2], 432, 0); out.half = ftFailed.has(ids[2]); load(ids[2], 432, 432); load(ids[3], 432); out.failed = [...ftFailed]; out.acts = ftActs(g);""",
    )
    assert out['half'] and out['failed'] == ['flatten:4 0'], (
        'not while one of its two pictures is missing, and not without its words'
    )
    assert (
        'of 1 table in the list above could not be loaded' in out['acts']
        and '9 selected tables in the list above have not been on the screen' in out['acts']
    )


def test_a_tick_changed_in_another_window_shows_here(tmp_path):
    """The ticks are the browser's: a press covers what they say now, so that is what the row has to show."""
    out = js(
        tmp_path,
        some(),
        'ids.forEach(id => ftSeen.add(id)); out.before = ftReady(g).length; saved[FT_KEY] = JSON.stringify({ ticks: { [ids[0]]: true, [ids[4]]: false } });\n'
        "asked.length = 0; on.storage({ key: 'review:other:ft' }); out.other = asked.slice(); on.storage({ key: FT_KEY }); out.drawn = asked.filter(x => x.startsWith('card-')); out.bar = asked.includes('ftg-0'); out.ready = ftReady(g);",
    )
    assert (
        out['before'] == 11
        and out['other'] == []
        and out['drawn'] == ['card-flatten:1 0', 'card-flatten:5 0']
        and out['bar']
        and 'flatten:1 0' in out['ready']
        and 'flatten:5 0' not in out['ready']
    )


def test_a_row_is_the_card_of_its_decision(tmp_path):
    """What only the card had: its place for links and messages, the AI's reason, the note, and both choices where the words can't be shown."""
    out = js(
        tmp_path,
        some(),
        "ftWords[ids[4]] = { parts: [], vis: {} }; out.row = ftRow(ids[1]); out.none = ftRow(ids[4]); press('yes', ids[4]); out.said = ftRow(ids[4]); out.live = live.textContent;\n"
        "on.input({ target: { dataset: { ft: 'note' }, value: 'a note', closest: () => row(ids[1]) } }); out.state = show(); out.noted = ftRow(ids[1]);",
    )
    assert (
        'id="card-flatten:2 0" data-id="flatten:2 0"' in out['row']
        and "<b>AI's Reason:</b> a dialogue" in out['row']
        and 'type="checkbox"' in out['row']
        and 'data-ft="yes"' not in out['row']
    )
    assert (
        'type="checkbox"' not in out['none']
        and 'The whole page is shown instead.' in out['none']
        and 'data-ft="yes"' in out['none']
        and 'data-ft="keep"' in out['none']
    )
    assert (
        'Approved: converted to text.' in out['said']
        and 'data-ft="clear"' in out['said']
        and 'data-ft="keep"' not in out['said']
        and 'Converted to text.' in out['live']
    )
    assert json.loads(out['state']) == [['flatten:2 0', {'note': 'a note'}], ['flatten:5 0', {'status': 'approved'}]], (
        'a note is no choice'
    )
    assert '>a note</textarea>' in out['noted'] and 'type="checkbox"' in out['noted']


def test_the_views_and_the_counts_take_each_decision_once(tmp_path):
    """The rows of the chosen view, the counts of the left list, and a jump to a row on another page of the list."""
    out = js(
        tmp_path,
        some(25, 0),
        r"""items.push(byId.other = { id: 'other', key: 'flatten', kind: 'Lists and tables', page: 1, ai: {}, context: {} }); const look = v => { view = v; ftSelect(); return ftRows(g).map(id => ids.indexOf(id)); };
press('keep', ids[3]); press('yes', ids[20]); marks[ids[7]] = {}; for (const v of VIEWS) out[v] = look(v).length > 5 ? look(v).length : look(v);
out.count = ftCount(); out.kind = navCount('kind:Lists and tables'); look('left'); press('keep', ids[0]); out.stays = ftRows(g).includes(ids[0]); out.head = ftList(g);
look('all'); const box = { querySelector: () => ({ querySelectorAll: () => [], set innerHTML(h) { out.drawn = h; } }) }; document.getElementById = id => id === 'ftg-0' ? { ...box, querySelector: s => s === '.ft-list' ? box.querySelector() : { contains: () => false } } : null;
ftTurnTo('card-' + ids[23]); out.page = ftPage[g.id];""",
    )
    assert {
        v: out[v] for v in ('priority', 'all', 'left', 'rejected', 'approved', 'changed', 'added', 'fixing', 'earlier')
    } == {
        'priority': 25,
        'all': 25,
        'left': 23,
        'rejected': [3],
        'approved': [20],
        'changed': [],
        'added': [],
        'fixing': [7],
        'earlier': [],
    }
    assert '>0/1<' in out['kind'] and '>2/25<' in out['count'], '"Lists and Tables" counts only what still stands there'
    assert out['stays'] and 'Showing 1 to 10 of 23 tables in "Not Reviewed"' in out['head'], (
        'a row whose choice changes stays until the view is chosen again'
    )
    assert out['page'] == 3 and 'id="card-flatten:24 0"' in out['drawn']


def test_a_row_has_the_number_its_table_has_in_the_book(tmp_path):
    """The row, the card and the record name one table alike. A review prepared before the names had numbers counts within the group."""
    out = js(
        tmp_path,
        some(),
        "byId[ids[1]].label = 'Table 1,013: PDF 1, 2 rows'; byId[ids[2]].label = 'Table 3387 0'; out.names = ids.slice(1, 3).map(ftName);",
    )
    assert out['names'] == ['Table 1,013: PDF 1, 2 rows', 'Table 3: PDF 1, 2 rows']
    book = {
        'source': {'pages': 9},
        'tables': [{'obj': f'{n} 0', 'page': n, 'rows': 2, 'cols': 2 + n % 2} for n in range(1, 25)],
    }
    items = core.build_items({'flatten': [{'obj': f'{n} 0'} for n in range(1, 25)]}, book)
    groups = F.groups(items, book)
    label = {i['id']: i['label'] for i in items}
    assert len(groups) == 2 and [label[r[0]] for r in groups[1]['rows']][:2] in (
        ['Table 1: PDF 1, 2 rows', 'Table 3: PDF 3, 2 rows'],
        ['Table 2: PDF 2, 2 rows', 'Table 4: PDF 4, 2 rows'],
    )


def test_the_words_on_the_page():
    assert 'main .hg-at { scroll-margin-top: calc(var(--top, 0px) + 8px); }' in PAGE, (
        'a list whose page was turned starts below the header'
    )
    part = PAGE[PAGE.index('const FT = ') : PAGE.index(END)]
    for w in (
        'Tables and Lists – Converted to Text (',
        'as converted to text</button>',
        'That is appropriate where',
        'It is not appropriate for',
        'In Reading Order',
        'clearBtn(',
        'Keep as a ',
    ):
        assert w in part, w
    assert 'li.yes[data-ft-id] > .ft-end, li.yes[data-ft-id] > .note { grid-column: 1 / -1; }' in PAGE, (
        'the note goes below, so "Clear choice" stands at the right end of its row'
    )
    assert (
        'ordinary text' not in part.lower()
        and ' its card' not in part
        and 'flatten' not in part.lower()
        and ' we ' not in part
        and 'further' not in part
        and '.by_in + ' not in part
    ), 'no code word and no name on the page'
    assert 'id="ftLive" class="sr-only" aria-live="polite"' in PAGE and 'localStorage.removeItem(FT_KEY)' in PAGE
