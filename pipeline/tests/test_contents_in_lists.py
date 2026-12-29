"""#227 (254): when the AI names a list's items as the contents entries, the contents list takes the list's place, whole or around those items
(PDF/UA 7.2-17 to 7.2-20 and 7.2-26 to 7.2-28). Made-up books, as in test_table_kids.py; a finished entry is TOCI(Reference(its content))."""

import json

import pikepdf
import pytest

from lib import plainwhy as W
from test_hyphens import run
from test_table_kids import E, case, elems, ks, make

D = pikepdf.Dictionary
N = pikepdf.Name


@pytest.fixture(autouse=True)
def the_tag_step_alone(monkeypatch):
    monkeypatch.setenv('APPLY_CONTENTS', 'off')  # not rebuilt from the printed lines afterwards


def L(name, *kids, a=None, **keys):
    return E('L', name, *kids, A=a or D(O=N.List, ListNumbering=N.Decimal), **keys)


def li(name, y, *inner, page=1, body=None, **keys):
    """An item: its number, then its body with a line of text and whatever stands in it."""
    return E(
        'LI',
        name,
        E('Lbl', '1.', at=(page, y, 60)),
        E('LBody', name + ' body', *inner, at=(page, y, 90), **(body or {})),
        **keys,
    )


def toc(*styles, pages=(1, 1)):
    return {'toc': {'item_styles': list(styles or ['LI']), 'pages': list(pages)}}


AFTER = E('P', 'end', at=(2, 60, 72))

HOLDS = {'L': {'L', 'LI', 'Caption'}, 'LI': {'Lbl', 'LBody'}, 'TOC': {'TOC', 'TOCI', 'Caption'}}
INSIDE = {'LI': {'L'}, 'LBody': {'LI'}, 'TOCI': {'TOC'}}


def faults(pdf):
    """The rules on lists and contents lists that the tree breaks."""
    out = []
    for e in elems(pdf.Root.StructTreeRoot):
        t, up = str(e.S)[1:], str(e.P.get('/S', ''))[1:]
        if t in INSIDE and up not in INSIDE[t]:
            out.append(f'{t} in {up}')
        if t in HOLDS:
            out += [f'{t} holds {str(k.S)[1:]}' for k in ks(e) if str(k.S)[1:] not in HOLDS[t]]
        if t == 'TOC':
            out += ['caption not first' for k in ks(e)[1:] if k.S == N.Caption]
    return out


def tree(e):
    return ', '.join(f'{str(k.S)[1:]} {k.get("/T", "")}'.strip() + (f'({tree(k)})' if ks(k) else '') for k in ks(e))


def index_ok(pdf):
    """Every marked content of a page stands in the index under the tag that holds it."""
    nums = pdf.Root.StructTreeRoot.ParentTree.Nums
    index = {int(nums[i]): nums[i + 1] for i in range(0, len(nums), 2)}
    for e in elems(pdf.Root.StructTreeRoot):
        k = e.get('/K')
        k = list(k) if isinstance(k, pikepdf.Array) else [k]
        for m in k:
            if isinstance(m, int):
                pg = e.Pg
            elif isinstance(m, D) and str(m.get('/Type')) == '/MCR':
                pg, m = m.get('/Pg', e.get('/Pg')), int(m.MCID)
            else:
                continue
            assert index[int(pg.StructParents)][m].objgen == e.objgen, (str(e.S), m)


def book(tmp_path, kids, wo, look=lambda pdf: None, **kw):
    """(the document's tags in words, the log, look(pdf)) of a book with no fault left and a right index."""

    def see(pdf, _):
        assert faults(pdf) == []
        index_ok(pdf)
        return tree(pdf.Root.StructTreeRoot.K[0]), look(pdf)

    _, log, (t, x) = case(tmp_path, kids, wo, look=see, **kw)
    return t, log, x


def named(pdf, name):
    return next(e for e in elems(pdf.Root.StructTreeRoot) if str(e.get('/T', '')) == name)


def entry(name, *more):
    return f'TOCI {name}(' + ', '.join([f'Reference(Lbl 1.)', *more]) + ')'


def test_a_list_whose_items_are_all_entries_becomes_the_contents_list(tmp_path):
    def look(pdf):
        t = named(pdf, 'list')
        names = pdf.Root.StructTreeRoot.IDTree.Names
        ref = ks(ks(t)[0])[0]
        return (
            str(t.S),
            '/A' in t,
            bytes(t.ID),
            str(t.Lang),
            bytes(names[0]),
            names[1].objgen == t.objgen,
            [ref.K[0].S == N.Lbl, int(ref.K[1].MCID)],
        )

    got, log, x = book(tmp_path, [L('list', li('a', 100), li('b', 120), ID='7', Lang='ja'), AFTER], toc(), look)
    assert got == f'TOC list({entry("a")}, {entry("b")}), P end'
    assert x == (
        '/TOC',
        False,
        b'7',
        'ja',
        b'7',
        True,
        [True, 1],
    )  # the list's own tag, with its ID, index entry and language, without its numbering
    assert (
        log['applied']['contents: TOC entries'] == 2
        and log['applied']['contents: a list became the contents list'] == 1
        and not log['rejected']
    )


def test_a_list_is_split_around_the_items_that_become_entries(tmp_path):
    def look(pdf):
        a, b = [e for e in elems(pdf.Root.StructTreeRoot) if e.S == N.L]
        return (
            str(a.get('/T', '')),
            bytes(a.ID),
            '/ID' in b,
            [str(x.A.ListNumbering) for x in (a, b)],
            [str(x.Lang) for x in (a, b)],
            '/ContinuedFrom' in a.A,
            '/ContinuedFrom' in b.A,
        )

    at = D(O=N.List, ListNumbering=N.Decimal, ContinuedFrom=pikepdf.String('3'), ContinuedList=True)
    kids = [
        L('list', li('a', 100), li('b', 60, page=2), li('c', 80, page=2), li('d', 60, page=3), a=at, ID='7', Lang='ja'),
        E('P', 'end', at=(3, 200, 72)),
    ]
    got, log, x = book(tmp_path, kids, toc(pages=(2, 2)), look)
    assert (
        got
        == f'L list(LI a(Lbl 1., LBody a body)), TOC({entry("b")}, {entry("c")}), L(LI d(Lbl 1., LBody d body)), P end'
    )
    assert x == ('list', b'7', False, ['/Decimal', '/Decimal'], ['ja', 'ja'], True, False) and not log['rejected']


@pytest.mark.parametrize(
    'pages, want',
    [((1, 1), 'TOC({a}, {b}), L list({C})'), ((2, 2), 'L list({A}, {B}), TOC({c})')],
    ids=['the first items', 'the last item'],
)
def test_the_list_keeps_the_items_at_one_end(tmp_path, pages, want):
    item = {k.upper(): f'LI {k}(Lbl 1., LBody {k} body)' for k in 'abc'}
    got, *_ = book(tmp_path, [L('list', li('a', 100), li('b', 120), li('c', 60, page=2)), AFTER], toc(pages=pages))
    assert got == want.format(**item, **{k: entry(k) for k in 'abc'}) + ', P end'


def test_a_list_inside_an_item_becomes_the_entrys_own_contents_list(tmp_path):
    inner = L('inner', li('aa', 120), li('bb', 140))
    got, log, _ = book(tmp_path, [L('list', li('a', 100, inner), li('b', 160)), AFTER], toc())
    assert got == f'TOC list({entry("a", "TOC inner(" + entry("aa") + ", " + entry("bb") + ")")}, {entry("b")}), P end'
    assert log['applied']['contents: TOC entries'] == 4


def test_a_list_inside_an_entry_that_is_no_contents_stays_a_list(tmp_path):
    inner = L('inner', li('aa', 60, page=2))
    got, *_ = book(tmp_path, [L('list', E('LI', 'x', E('LBody', 'x body', inner)), li('b', 160)), AFTER], toc())
    assert got == f'L list(LI x(LBody x body(L inner(LI aa(Lbl 1., LBody aa body))))), TOC({entry("b")}), P end'


@pytest.mark.parametrize(
    'kids, want',
    [
        ([li('a', 100), L('inner', li('aa', 120)), li('b', 140)], 'TOC list({a}, TOC inner({aa}), {b})'),
        ([L('inner', li('aa', 100)), li('b', 140), li('z', 60, page=2)], 'TOC inner({aa}), TOC({b}), L list({Z})'),
        (
            [li('z', 60, page=2), L('inner', li('aa', 100), li('y', 80, page=2))],
            'L list({Z}), TOC({aa}), L(L inner({Y}))',
        ),
    ],
    ids=['all entries', 'the inner one first', 'only a part of the inner one'],
)
def test_a_list_straight_in_a_list(tmp_path, kids, want):
    item = {k.upper(): f'LI {k}(Lbl 1., LBody {k} body)' for k in 'yz'}
    got, *_ = book(tmp_path, [L('list', *kids), E('P', 'end', at=(3, 60, 72))], toc())
    assert got == want.format(**item, **{k: entry(k) for k in ('a', 'aa', 'b')}) + ', P end'


CAP = E('Caption', 'cap', at=(1, 80, 72))


@pytest.mark.parametrize(
    'kids, pages, want',
    [
        ([CAP, li('a', 100)], (1, 1), 'TOC list(Caption cap, {a})'),
        ([CAP, li('a', 100), li('z', 60, page=2)], (1, 1), 'TOC(Caption cap, {a}), L list({Z})'),
        ([CAP, li('z', 60, page=2), li('a', 100)], (1, 1), 'L list(Caption cap, {Z}), TOC({a})'),
        ([li('a', 100), CAP], (1, 1), 'TOC({a}), Div list(P cap)'),
    ],
    ids=['first', 'first, some items', 'before other items', 'last'],
)
def test_a_caption(tmp_path, kids, pages, want):
    got, *_ = book(tmp_path, [L('list', *kids), AFTER], toc(pages=pages))
    assert got == want.format(a=entry('a'), Z='LI z(Lbl 1., LBody z body)') + ', P end'


def test_a_list_that_goes_on_from_a_contents_list_says_so_no_longer(tmp_path):
    def on(i):
        return D(O=N.List, ListNumbering=N.Decimal, ContinuedList=True, ContinuedFrom=pikepdf.String(i))

    def look(pdf):
        return {
            n: (
                '/ContinuedFrom' in named(pdf, n).A,
                '/ContinuedList' in named(pdf, n).A,
                str(named(pdf, n).A.ListNumbering),
            )
            for n in ('two', 'four')
        }

    kids = [
        L('one', li('a', 100), ID='1'),
        L('two', li('b', 60, page=2), a=on('1'), ID='2'),
        L('three', li('c', 80, page=2), ID='3'),
        L('four', li('d', 100, page=2), a=on('3')),
    ]
    assert book(tmp_path, kids, toc(), look)[2] == {'two': (False, False, '/Decimal'), 'four': (True, True, '/Decimal')}


def test_other_attributes_of_the_list_stay(tmp_path):
    a = pikepdf.Array([D(O=N.Layout, SpaceBefore=4), D(O=N.List, ListNumbering=N.Decimal), 2])
    look = lambda pdf: [str(x.O) if isinstance(x, D) else x for x in named(pdf, 'list').A]
    assert book(tmp_path, [L('list', li('a', 100), a=a), AFTER], toc(), look)[2] == ['/Layout']


def test_a_spoken_text_stays_with_a_whole_list_and_refuses_a_part(tmp_path):
    look = lambda pdf: str(named(pdf, 'list').ActualText)
    got, log, x = book(tmp_path, [L('list', li('a', 100), ActualText='all of it'), AFTER], toc(), look)
    assert got.startswith('TOC list(') and x == 'all of it' and not log['rejected']
    got, log, x = book(
        tmp_path, [L('list', li('a', 100), li('z', 60, page=2), ActualText='all of it'), AFTER], toc(), look
    )
    assert got == 'L list(LI a(Lbl 1., LBody a body), LI z(Lbl 1., LBody z body)), P end' and x == 'all of it'
    assert [r['why'] for r in log['rejected']] == [
        'only some of the items of a list with a spoken text of its own are contents entries'
    ]
    assert W.refused_counts(log['rejected']) == (
        "1 contents page (only a part of the list is contents entries, and the list can't be divided because one spoken text "
        'covers all of it)'
    )


def test_a_spoken_text_of_the_list_around_refuses_before_any_change(tmp_path):
    got, log, _ = book(
        tmp_path, [L('list', li('z', 60, page=2), L('inner', li('a', 100)), ActualText='all of it'), AFTER], toc()
    )
    assert (
        got == 'L list(LI z(Lbl 1., LBody z body), L inner(LI a(Lbl 1., LBody a body))), P end'
        and len(log['rejected']) == 1
    )


@pytest.mark.parametrize(
    'keys, kind',
    [({'Lang': 'ja'}, 'Span'), ({'ActualText': 'A'}, 'Span'), ({'ID': '9'}, 'Span'), ({'A': D(O=N.Layout)}, None)],
    ids=['language', 'spoken text', 'ID', 'layout only'],
)
def test_a_body_with_something_of_its_own_stays_as_a_plain_tag(tmp_path, keys, kind):
    got, *_ = book(tmp_path, [L('list', li('a', 100, body=keys)), AFTER], toc())
    assert got == (
        'TOC list(TOCI a(Reference(Lbl 1., Span a body))), P end' if kind else f'TOC list({entry("a")}), P end'
    )


def test_a_body_on_another_page_keeps_its_page(tmp_path):
    item = E('LI', 'a', E('Lbl', '1.', at=(1, 700, 60)), E('LBody', 'a body', at=(2, 60, 90)))
    got, _, x = book(
        tmp_path,
        [L('list', item), E('P', 'end', at=(3, 60, 72))],
        toc(pages=(1, 2)),
        lambda pdf: ks(named(pdf, 'a'))[0].K[1].Pg.objgen == pdf.pages[1].objgen,
    )
    assert got == 'TOC list(TOCI a(Reference(Lbl 1.))), P end' and x


@pytest.mark.parametrize('styles', [('LBody',), ('Lbl', 'LBody'), ('L',), ('LI', 'P')], ids='+'.join)
def test_a_part_of_an_item_or_the_list_itself_stands_for_the_items(tmp_path, styles):
    a = E('LI', 'a', E('Lbl', '1.', at=(1, 100, 60)), E('LBody', 'a body', E('P', 'a text', at=(1, 100, 90))))
    got, log, _ = book(tmp_path, [L('list', a, li('b', 120)), AFTER], toc(*styles))
    assert (
        got == f'TOC list(TOCI a(Reference(Lbl 1., P a text)), {entry("b")}), P end'
        and log['applied']['contents: TOC entries'] == 2
    )


def test_items_outside_a_list(tmp_path):
    got, log, _ = book(tmp_path, [E('Div', 'box', li('a', 100), li('b', 120)), AFTER], toc())
    assert got == f'Div box(TOC({entry("a")}, {entry("b")})), P end' and 'toc_lists' not in log


def test_review_md_names_the_pages_of_the_lists_that_changed(tmp_path):
    """The pages of the entries only: page 1 holds an item that stays one, and the list on page 3 is refused."""
    tree = [
        L('list', li('z', 100), li('a', 60, page=2), li('b', 60, page=3)),
        L('spoken', li('c', 80, page=3), li('y', 60, page=4), ActualText='all of it'),
    ]
    src, R = str(tmp_path / 'b.pdf'), tmp_path / 'run'
    R.mkdir()
    make(src, tree, pages=4)
    (R / 'workorder.json').write_text(
        json.dumps({'schema': 'workorder/0.1', 'source': {'file': 'b.pdf'}, **toc(pages=(2, 3))})
    )
    run('audit.py', src, tmp_path / 'audit')
    run('apply.py', src, R / 'workorder.json', R / 'b.pdf')
    run('verify.py', src, R / 'b.pdf')
    run('report.py', R, tmp_path / 'audit', '--keep')
    log = json.loads((R / 'b.pdf.log.json').read_text())
    assert log['toc_lists'] == [2, 3] and len(log['rejected']) == 1
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert 'Contents Entries That Were List Items' in md
    assert 'On PDF 2, PDF 3, the contents entries were tagged as items of a list.' in md
