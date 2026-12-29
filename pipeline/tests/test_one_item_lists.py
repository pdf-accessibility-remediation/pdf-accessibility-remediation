"""test_one_item_lists.py: the one-item list rule on lists that hold tags of their own (#227), through the real audit.py and apply.py.

    python -m pytest tests/test_one_item_lists.py -q

One small tagged PDF per shape. For every shape: the tags the executor leaves, the reason when it leaves the list alone, and that
the audit hides exactly the lists the executor handles. After every run each tag's /P and the tag-tree index name the tag that
really holds the text, and every run of text is still there once, in order. Synthetic text; nothing is sent anywhere; veraPDF is off.
"""

import json, os, subprocess, sys
import pikepdf, pytest
from lib import workorder_check as wc

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array


def T(tag, *kids, **keys):
    return tag, keys, kids  # a str kid is one run of text; the key page: the tag's own page (1 or 2)


def one(label, *body, li={}, lbl={}, lbody={}, l={}):
    return T(
        'L',
        T('LI', T('Lbl', *(label if isinstance(label, list) else [label]), **lbl), T('LBody', *body, **lbody), **li),
        **l,
    )


def real():
    return T(
        'L',
        T('LI', T('Lbl', '1.'), T('LBody', 'Rope for the boat.')),
        T('LI', T('Lbl', '2.'), T('LBody', 'Rice for the trip.')),
    )


REAL = 'L(LI(Lbl LBody) LI(Lbl LBody))'
LINK = T('Link', 'see the map')


def build(path, *specs):
    pdf = pikepdf.new()
    texts, leaves = {1: [], 2: []}, {1: [], 2: []}
    font = D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    for i in (0, 1):
        pdf.pages.append(
            pikepdf.Page(
                D(
                    Type=N.Page,
                    MediaBox=[0, 0, 432, 576],
                    StructParents=i,
                    Resources=D(Font=D(F1=font)),
                    Contents=pikepdf.Stream(pdf, b''),
                )
            )
        )
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))

    def el(spec, parent, pg):
        tag, keys, kids = spec
        own = keys.get('page')
        pg = own or pg
        e = pdf.make_indirect(D(Type=N.StructElem, S=N('/' + tag), P=parent, K=A()))
        if own:
            e.Pg = pdf.pages[own - 1].obj
        for k, v in keys.items():
            if k != 'page':
                e[N('/' + k)] = pikepdf.String(v)
        for k in kids:
            if isinstance(k, str):
                e.K.append(len(texts[pg]))
                texts[pg].append((tag, k))
                leaves[pg].append(e)
            else:
                e.K.append(el(k, e, pg))
        return e

    root.K = el(
        T(
            'Document',
            T('P', 'A short paragraph opens the page.', page=1),
            *specs,
            T('P', 'A closing paragraph ends it.', page=2),
            page=1,
        ),
        root,
        1,
    )
    root.ParentTree = pdf.make_indirect(D(Nums=A([0, A(leaves[1]), 1, A(leaves[2])])))
    for pg in (1, 2):
        pdf.pages[pg - 1].obj.Contents = pikepdf.Stream(
            pdf,
            ''.join(
                f'/{s} <</MCID {i}>> BDC BT /F1 11 Tf 72 {520 - 20 * i} Td ({t}) Tj ET EMC\n'
                for i, (s, t) in enumerate(texts[pg])
            ).encode(),
        )
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    return path


def kids(e):
    k = e.get('/K')
    return [] if k is None else list(k) if isinstance(k, A) else [k]


def tags(path, langs=False):
    """The tags between the two outer paragraphs, as text; the text runs in reading order. Fails when a /P or an index entry is wrong."""
    runs = []
    with pikepdf.open(path) as pdf:
        st = pdf.Root.StructTreeRoot
        pages = {p.obj.objgen: i for i, p in enumerate(pdf.pages)}
        nums = {int(st.ParentTree.Nums[i]): st.ParentTree.Nums[i + 1] for i in range(0, len(st.ParentTree.Nums), 2)}

        def walk(e, parent, pg):
            assert e.P.objgen == parent.objgen, f'{e.S}: /P names another tag'
            pg = pages[e.Pg.objgen] if '/Pg' in e else pg
            inside = []
            for k in kids(e):
                if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                    inside.append(walk(k, e, pg))
                    continue
                m, p = (k, pg) if isinstance(k, int) else (int(k.MCID), pages[k.Pg.objgen] if '/Pg' in k else pg)
                assert nums[p][m].objgen == e.objgen, f'{e.S}: the index names another tag'
                runs.append((p, int(m)))
            return (
                str(e.S)[1:]
                + (f'[{e.Lang}]' if langs and '/Lang' in e else '')
                + (f'({" ".join(inside)})' if inside else '')
            )

        doc = st.K[0] if isinstance(st.K, A) else st.K
        return ' '.join(walk(k, doc, 0) for k in kids(doc)[1:-1]), runs[1:-1] if len(kids(doc)[0].K) == 1 else runs


def run(script, *args):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, script), *map(str, args)],
        env=dict(os.environ, VERAPDF='off', APPLY_TREE_CHECK='1'),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, f'{script} failed:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}'


def audit(src):
    run('audit.py', src, f'{src}.audit')
    return json.load(open(f'{src}.audit/digest.json', encoding='utf-8'))


def apply(src, refused=(), **order):
    out = f'{src}.out.pdf'
    wo = f'{src}.json'
    with open(wo, 'w', encoding='utf-8') as f:
        json.dump({'schema': 'workorder/0.1', **order}, f)
    run('apply.py', src, wo, out)
    log = json.load(open(out + '.log.json', encoding='utf-8'))
    assert log['failed'] == [] and [x['op'] for x in log['rejected']] == list(refused)
    return out, log['list_rule']


def lists(src):
    """The objects of the lists in tree order."""
    out = []

    def walk(e):
        if e.S == N.L:
            out.append(f'{e.objgen[0]} {e.objgen[1]}')
        for k in kids(e):
            if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                walk(k)

    with pikepdf.open(src) as pdf:
        walk(pdf.Root.StructTreeRoot.K)
    return out


def settled(digest):
    return sorted((digest.get('not_shown_objects') or {}).get('settled_lists', []))


def handled(rule):
    return sorted(x['obj'] for k in ('flattened', 'opened') for x in rule[k])


FALSE = one('as', 'the inner river rose.')
TABLE = T('Table', T('TR', T('TH', 'Name'), T('TH', 'Size')), T('TR', T('TD', 'Rope'), T('TD', 'Two')))
DONE = {
    'a link': (one('as', 'the river ', LINK, ' rose.'), 'P(Link)'),
    'a label in a link': (one('as', T('Reference', T('Lbl', '4'), 'a note')), 'P(Reference(Lbl))'),
    'a link in the label': (one([T('Link', 'as')], 'the river rose.'), 'P(Link)'),
    'a real list': (one('Part', 'one of the book', real()), f'Div(P {REAL})'),
    'a label and a real list': (one('as', real()), f'Div(P {REAL})'),
    'a paragraph and a list': (one('as', T('P', 'the river rose.'), real()), f'Div(P P {REAL})'),
    'a link, then a list': (one('as', 'the river ', LINK, real()), f'Div(P(Link) {REAL})'),
    'false lists in each other': (
        one('as', 'the outer river rose', one('at', 'the middle river rose', FALSE)),
        'Div(P Div(P P))',
    ),
    'a heading': (one('as', 'the river rose', T('H2', 'A Heading'), T('P', 'Its text.')), 'Div(P H2 P)'),
    'a table': (one('as', 'the river rose', TABLE), 'Div(P Table(TR(TH TH) TR(TD TD)))'),
    'a figure': (one('as', 'the river rose', T('Figure', 'x', Alt='A river')), 'Div(P Figure)'),
    'a list on the next page': (
        one('as', 'the river rose', T('P', 'and fell.'), real(), lbody={'page': 2}),
        f'Div(P P {REAL})',
    ),
    'a letter whose period stands in the text': (one('J', '. Smith came to the river.'), 'P'),  # an initial
    'a decimal split at its point': (one('0', '.5 cm of rain fell.'), 'P'),
}
LEFT = {
    'text after a list': (one('as', 'the river rose', real(), 'and fell.'), 'text follows a block'),
    'a link after a list': (one('as', 'the river rose', real(), LINK), 'text follows a block'),
    'text after a figure': (one('as', 'the river ', T('Figure', 'x', Alt='A river'), ' rose.'), 'text follows a block'),
    'a span that holds a list': (
        one('as', 'the river rose ', T('Span', real())),
        'a link or another inline tag holds a block',
    ),
    'a link that holds a paragraph': (
        one('as', 'the river rose ', T('Link', T('P', 'see the map'))),
        'a link or another inline tag holds a block',
    ),
    'a paragraph in the label': (one([T('P', 'as')], 'the river rose.'), 'the label holds a block'),
    'spoken text on the body': (
        one('as', 'the riv- er rose', lbody={'ActualText': 'the river rose'}),
        'a tag that would go has its own spoken text',
    ),
    'spoken text on the item': (
        one('as', 'the riv- er rose', real(), li={'ActualText': 'as the river rose'}),
        'a tag that would go has its own spoken text',
    ),
    'spoken text on the label': (
        one('as', 'the river rose', lbl={'E': 'as if'}),
        'a tag that would go has its own spoken text',
    ),
    'a label in another language': (
        one('as', 'the river rose', lbl={'Lang': 'fr'}),
        'its label and its text are in different languages',
    ),
    'the text before the label': (
        T('L', T('LI', T('LBody', 'the river rose', real()), T('Lbl', 'as'))),
        'the label comes after the text',
    ),
    'a list right inside a paragraph': (
        T('P', 'Before ', one('as', 'the river rose', real())),
        "a group of tags can't stand in its parent tag (P)",
    ),
    'a list right inside a list': (
        T('L', T('LI', T('Lbl', '1.'), T('LBody', 'An item.')), one('as', 'the river rose', real())),
        "a group of tags can't stand in its parent tag (L)",
    ),
    'a number whose period stands in the text': (
        one('3', '. Turn the page over.'),
        'the label is a number or letter whose period stands in the text',
    ),
    'a letter, period in the text, a list inside': (
        one('b', '. Turn the page.', real()),
        'the label is a number or letter whose period stands in the text',
    ),
    'a link in a span that holds a paragraph': (
        one('as', 'the river rose ', T('Span', T('Link', T('P', 'see the map')))),
        'a link or another inline tag holds a block',
    ),
    'a number, its text opens with a digit': (
        one('3', '. 8 boats came.'),
        'the label is a number or letter whose period stands in the text',
    ),
    'a number, its text opens with a quotation mark': (
        one('3', '. "Turn" is the word.'),
        'the label is a number or letter whose period stands in the text',
    ),
    'a number, its text opens with a parenthesis': (
        one('3', '. \\(Turn\\) the page.'),
        'the label is a number or letter whose period stands in the text',
    ),
    'a number, its text opens with a blank line to fill in': (
        one('3', '. ____, the river.'),
        'the label is a number or letter whose period stands in the text',
    ),
}


@pytest.mark.parametrize('name', DONE)
def test_the_rule_makes_the_text_a_paragraph_and_keeps_what_the_item_held(tmp_path, name):
    spec, want = DONE[name]
    src = build(tmp_path / 'a.pdf', spec)
    before = tags(src)
    digest = audit(src)
    out, rule = apply(src)
    after = tags(out)
    assert after[0] == want and after[1] == before[1]  # the same text, in the same order
    assert (
        handled(rule) == settled(digest) != [] and rule['skipped'] == []
    )  # what the audit hides is what the executor does
    assert len(digest['lists']) == want.count('L(')  # a real list inside is still shown


@pytest.mark.parametrize('name', LEFT)
def test_the_rule_leaves_the_list_and_the_ai_sees_it(tmp_path, name):
    spec, why = LEFT[name]
    src = build(tmp_path / 'a.pdf', spec)
    before = tags(src)
    digest = audit(src)
    out, rule = apply(src)
    assert tags(out) == before and [x['why'] for x in rule['skipped']] == [why]
    assert handled(rule) == settled(digest) == []
    outer = rule['skipped'][0]['obj']
    inside = lists(src)[lists(src).index(outer) + 1 :]
    shown = {x['obj']: x for x in digest['lists']}
    if name != 'a list right inside a list':  # there the list around it is the AI's
        assert set(shown) == {outer, *inside} and shown[outer].get('holds_lists', 0) == len(
            inside
        )  # the real list inside is shown too
        assert ('holds_lists' in digest.get('lists_facts_format', '')) == bool(inside)


def test_a_number_on_a_page_with_a_picture_is_a_captions(tmp_path):
    src = build(tmp_path / 'a.pdf', T('Figure', 'x', Alt='A river'), one('12', '. The river in flood.'))
    digest = audit(src)
    out, rule = apply(src)
    assert tags(out)[0] == 'Figure P' and handled(rule) == settled(digest) and len(settled(digest)) == 1


def test_a_picture_hidden_before_the_rule_runs_still_counts(tmp_path):
    """The work order hides the picture first: the audit saw it on the page, so the number stays a caption's for the executor too."""
    src = build(tmp_path / 'a.pdf', T('Figure', 'x', Alt='A river'), one('12', '. The river in flood.'))
    digest = audit(src)
    out, rule = apply(src, artifacts={'elements': [{'obj': digest['figures'][0]['obj'], 'label': 'a decoration'}]})
    assert tags(out)[0] == 'P' and handled(rule) == settled(digest) and len(settled(digest)) == 1


def two(*second):
    return T(
        'L',
        T('LI', T('Lbl', '1.'), T('LBody', 'The first false item.')),
        T('LI', T('Lbl', '2.'), T('LBody', 'The second one', *second)),
    )


@pytest.mark.parametrize(
    'inside',
    [
        real(),
        T('L', T('LI', T('Lbl', 'a.'), T('LBody', 'A thing', real())), T('LI', T('Lbl', 'b.'), T('LBody', 'Another.'))),
    ],
    ids=['a real list', 'a list that holds one'],
)
def test_a_list_named_in_keep_lists_stays_one_inside_a_flattened_list(tmp_path, inside):
    """295r: the AI takes the outer list apart and keeps the real list in it. The check of the work order lets the entry through."""
    src = build(tmp_path / 'a.pdf', two(inside))
    outer, inner, *deeper = lists(src)
    order = {'flatten': [{'obj': outer}], 'keep_lists': [{'obj': inner}]}
    dropped = wc.check(order, audit(src), set(), set())
    assert dropped == [] and order['keep_lists'] == [{'obj': inner}]
    before = tags(src)
    want = before[0][before[0].index('L(', 2) : -3]  # the inner list, as it stands in the outer one
    out, _ = apply(src, **order)
    got = tags(out)
    assert got == (f'Div(Div(Span P) Div(Span Div({want})))', before[1])
    out, _ = apply(src, flatten=order['flatten'])
    assert 'L(' not in tags(out)[0] and tags(out)[1] == before[1]  # not kept: all of it, as before
    both = {'flatten': [{'obj': outer}, {'obj': inner}], 'keep_lists': [{'obj': inner}]}
    out, _ = apply(src, refused=[f'keep_lists {inner}'], **both)
    assert 'L(' not in tags(out)[0]  # flattened by its own name
    assert [d['why'] for d in wc.check(both, audit(src), set(), set())] == [wc.LIST_FLATTENED]


@pytest.mark.parametrize(
    'around, want',
    [
        (lambda inner: T('Div', T('Sect', inner)), f'Div(Sect({REAL}))'),
        (lambda inner: T('Table', T('TR', T('TD', 'A cell'), T('TD', inner))), f'Div(Div(P Div({REAL})))'),
    ],
    ids=['groups', 'a table'],
)
def test_a_list_kept_inside_a_flattened_list_with_tags_between(tmp_path, around, want):
    src = build(tmp_path / 'a.pdf', two(around(real())))
    outer, inner = lists(src)
    order = {'flatten': [{'obj': outer}], 'keep_lists': [{'obj': inner}]}
    assert wc.check(order, audit(src), set(), set()) == [] and order['keep_lists'] == [{'obj': inner}]
    before = tags(src)
    out, _ = apply(src, **order)
    assert tags(out) == (f'Div(Div(Span P) Div(Span Div({want})))', before[1])


def test_a_settled_list_that_is_kept_and_flattened_becomes_text(tmp_path):
    src = build(tmp_path / 'a.pdf', one('as', 'the river rose.'))
    (settled_list,) = lists(src)
    order = {'flatten': [{'obj': settled_list}], 'keep_lists': [{'obj': settled_list}]}
    out, rule = apply(src, refused=[f'keep_lists {settled_list}'], **order)
    assert tags(out)[0] == 'P' and handled(rule) == [settled_list] and rule['kept'] == []
    dropped = wc.check(order, audit(src), set(), set())
    assert [x['where'] for x in dropped] == ['keep_lists'] and order == {
        'flatten': [{'obj': settled_list}],
        'keep_lists': [],
    }


def test_the_text_keeps_its_language(tmp_path):
    fr = {'Lang': 'fr'}
    src = build(
        tmp_path / 'a.pdf',
        one('au', 'bord du fleuve', LINK, lbody=fr),
        one('au', 'bord du fleuve', T('P', 'Une ligne.'), T('P', 'A line.', Lang='en'), lbody=fr),
        one('au', 'bord du fleuve', T('P', 'Une ligne.'), li=fr),
    )
    out, _ = apply(src)
    assert tags(out, langs=True)[0].split(' Div') == ['P[fr](Link)', '(P[fr] P[fr] P[en])', '(P[fr] P[fr])']


def test_what_the_work_order_flattens_or_keeps_comes_first(tmp_path):
    src = build(tmp_path / 'a.pdf', one('as', 'the outer river rose', one('at', 'the inner river rose', real())))
    outer, inner, deepest = lists(src)
    done = lambda **order: apply(src, **order)
    out, rule = done(flatten=[{'obj': outer}])  # the outer list takes everything with it, as before
    assert (
        'L(' not in tags(out)[0] and [x['obj'] for x in rule['by_work_order']] == [outer, inner] and handled(rule) == []
    )
    out, rule = done(flatten=[{'obj': deepest}])  # only the list inside: the rule does the others
    assert 'L(' not in tags(out)[0] and handled(rule) == sorted([outer, inner]) and 'by_work_order' not in rule
    out, rule = done(keep_lists=[{'obj': outer}])
    assert tags(out)[0] == f'L(LI(Lbl LBody(Div(P {REAL}))))' and handled(rule) == [inner]
    out, rule = done(keep_lists=[{'obj': inner}])
    assert tags(out)[0] == f'Div(P L(LI(Lbl LBody({REAL}))))' and handled(rule) == [outer]
