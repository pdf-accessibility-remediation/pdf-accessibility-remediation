"""#227 (301q): a tag that stands directly in a list, but is no item, list or caption, gets a list item of its own (PDF/UA-1, veraPDF 7.2-19).
Made-up books, with the builder of test_table_kids.py.

    python -m pytest tests/test_list_kids.py -q
"""

import os
import runpy
import sys

import pikepdf
import pytest

import test_table_kids as tk
from lib import apply_finish, listkids
from test_table_kids import E, case, ks


def at(y, page=1):
    return dict(at=(page, y, 72))


def tree(e):
    return [
        str(k.S)[1:] + (f' {k.T}' if '/T' in k else '')
        if not ks(k)
        else (str(k.S)[1:] + (f' {k.T}' if '/T' in k else ''), tree(k))
        for k in ks(e)
    ]


def lists(tmp_path, *kids, wo=None, rolemap=None):
    src_tree = [E('P', 'before', **at(40)), *kids, E('P', 'after', **at(700))]
    _, log, got = case(tmp_path, src_tree, wo or {}, rolemap, look=lambda pdf, _rm: tree(pdf.Root.StructTreeRoot.K[0]))
    assert got[0] == 'P before' and got[-1] == 'P after'
    return got[1:-1], log


def item(name, y):
    return E('LI', name, E('LBody', name + ' body', **at(y)))


def ITEM(name):
    return f'LI {name}', [f'LBody {name} body']


def test_paragraphs_directly_in_a_list_become_its_items(tmp_path):
    """As in fishers: a list of two paragraphs, each with a note inside."""
    got, log = lists(
        tmp_path,
        E('L', 'list', E('P', 'one', E('Note', 'n1', **at(100))), E('P', 'two', E('Note', 'n2', **at(120, 2)))),
    )
    assert got == [
        ('L list', [('LI', [('LBody', [('P one', ['Note n1'])])]), ('LI', [('LBody', [('P two', ['Note n2'])])])])
    ]
    assert (
        log['rule_fixes']['7.2-19'] == {'changed': 2, 'examples': ['P on PDF 1', 'P on PDF 2']}
        and log['applied']['list: tag that stood directly in it given a list item'] == 2
    )


def test_items_captions_and_inner_lists_stay(tmp_path):
    inner = E('L', 'inner', item('c', 160))
    got, log = lists(
        tmp_path,
        E(
            'L',
            'list',
            E('Caption', 'cap', **at(80)),
            item('a', 100),
            E('P', 'loose', **at(130)),
            inner,
            item('b', 200),
        ),
    )
    assert (
        got
        == [
            (
                'L list',
                ['Caption cap', ITEM('a'), ('LI', [('LBody', ['P loose'])]), ('L inner', [ITEM('c')]), ITEM('b')],
            )
        ]
        and log['rule_fixes']['7.2-19']['changed'] == 1
    )
    got, log = lists(tmp_path, E('L', 'list', E('Caption', 'cap', **at(80)), item('a', 100), inner))
    assert '7.2-19' not in log['rule_fixes'] and got == [
        ('L list', ['Caption cap', ITEM('a'), ('L inner', [ITEM('c')])])
    ]


def test_a_label_and_its_body_share_one_item(tmp_path):
    got, _ = lists(
        tmp_path,
        E(
            'L',
            'list',
            E('Lbl', 'x', **at(100)),
            E('LBody', 'xb', **at(110)),
            E('LBody', 'yb', **at(130)),
            E('Lbl', 'z', **at(150)),
            E('P', 'zp', **at(160)),
        ),
    )
    assert got == [
        ('L list', [('LI', ['Lbl x', 'LBody xb']), ('LI', ['LBody yb']), ('LI', ['Lbl z', ('LBody', ['P zp'])])])
    ]


@pytest.mark.parametrize(
    'roles, want',
    [
        (['P', 'P', 'Note'], [(None, 0), (None, 1), (None, 2)]),
        (['LBody', 'LBody'], [(None, 0), (None, 1)]),
        (['Lbl', 'P', 'Lbl', 'LBody'], [(0, 1), (2, 3)]),
        (['Lbl', 'P', 'P'], None),
        (['P', 'Lbl', 'P'], None),
        (['Lbl'], None),
        (['Lbl', 'Lbl', 'P'], None),
        (['P', 'Lbl'], None),  # whose text, or whose label?
        (['LBody', 'P'], None),
        (['Lbl', 'H2'], None),
        (['TOCI', 'TOCI'], None),
        ([], []),
    ],
)
def test_which_loose_tags_share_an_item(roles, want):
    assert listkids.items(roles) == want


@pytest.mark.parametrize(
    'kids, same',
    [
        ((E('Lbl', 'x', **at(100)), E('P', 'xp', **at(110)), E('P', 'more', **at(120))), ['Lbl x', 'P xp', 'P more']),
        ((E('Lbl', 'x', **at(100)), item('a', 110)), ['Lbl x', ITEM('a')]),
        ((E('P', 'one', **at(90)), item('a', 100), E('Lbl', 'x', **at(110))), ['P one', ITEM('a'), 'Lbl x']),
    ],
    ids=['text after a labelled body', 'a label before an item', 'a label at the end'],
)
def test_a_list_with_an_unclear_part_is_left_whole_for_a_person(tmp_path, kids, same):
    got, log = lists(tmp_path, E('L', 'list', *kids))
    assert got == [('L list', same)] and '7.2-19' not in log['rule_fixes'] and log['lists_left'] == [{'page': 1}]


def test_a_tag_in_two_places_or_with_another_parent_is_left(tmp_path):
    """Only a tag that the list alone holds, and that names the list as its parent, is put into an item."""
    pdf = pikepdf.new()

    def tag(kind, *kids, parent=None):
        made = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name('/' + kind), K=pikepdf.Array(kids))
        )
        for kid in kids:
            kid.P = made
        return made

    inside = pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P)
    shared, stray, good = tag('P'), tag('P'), tag('P')
    twice, other, direct, clear = tag('L', shared), tag('L', stray), tag('L', inside), tag('L', good)
    div = tag('Div')
    stray.P = div
    root = tag('Document', twice, other, direct, clear, div)
    found = [(node, root) for node in root.K] + [
        (shared, twice),
        (shared, div),
        (stray, other),
        (direct.K[0], direct),
        (good, clear),
    ]
    done = listkids.repair(
        found,
        listkids.Tree(
            lambda e: str(e.S)[1:],
            lambda e: list(e.get('/K', [])),
            lambda k: '/S' in k,
            lambda kind, _parent, kids: tag(kind, *kids),
            lambda e, kids: e.__setattr__('K', pikepdf.Array(kids)),
            lambda e, parent: e.__setattr__('P', parent),
        ),
    )
    assert [x.objgen for x in done.left] == [twice.objgen, other.objgen, direct.objgen] and [
        (x.objgen, n) for x, n in done.changed
    ] == [(clear.objgen, 1)]
    assert tree(clear) == [('LI', [('LBody', ['P'])])] and all(tree(x) == ['P'] for x in (twice, other, direct))


def test_a_group_that_holds_items_stays(tmp_path):
    got, log = lists(tmp_path, E('L', 'list', E('Div', 'group', item('a', 100), item('b', 120))))
    assert got == [('L list', [('Div group', [ITEM('a'), ITEM('b')])])] and '7.2-19' not in log['rule_fixes']


def test_a_group_that_holds_items_deeper_down_stays_beside_a_paragraph(tmp_path):
    got, log = lists(
        tmp_path, E('L', 'list', E('Div', 'group', E('Div', 'inner', item('a', 100))), E('P', 'loose', **at(120)))
    )
    assert (
        got == [('L list', [('Div group', [('Div inner', [ITEM('a')])]), ('LI', [('LBody', ['P loose'])])])]
        and log['rule_fixes']['7.2-19']['changed'] == 1
    )


@pytest.mark.parametrize('loose', [False, True])
def test_the_tag_index_is_made_again_only_after_a_change(tmp_path, monkeypatch, loose):
    calls = []
    real = listkids.repair

    def repair(tags, tree_):
        done = real(tags, tree_)
        calls.append(len(done.changed))
        return done

    monkeypatch.setattr(listkids, 'repair', repair)
    src, out, order = tmp_path / 'b.pdf', tmp_path / 'out.pdf', tmp_path / 'wo.json'
    tk.make(
        str(src), [E('P', 'before', **at(40)), E('L', 'list', E('P', 'one', **at(100)) if loose else item('a', 100))]
    )
    order.write_text('{}')
    monkeypatch.setattr(sys, 'argv', ['apply.py', str(src), str(order), str(out)])
    monkeypatch.setenv('APPLY_TREE_CHECK', '')
    run = runpy.run_path(os.path.join(tk.PIPE, 'apply.py'), run_name='__main__')['run']
    made = []
    monkeypatch.setattr(apply_finish, 'reindex', lambda run: made.append(1))
    apply_finish.fix_list_kids(run)  # the finished tree: nothing is left to change
    assert calls == [int(loose), 0] and made == []


@pytest.mark.parametrize('to,wrapped', [('LI', 0), ('P', 1)])
def test_a_style_counts_as_the_tag_it_stands_for(tmp_path, to, wrapped):
    got, log = lists(
        tmp_path,
        E(
            'L',
            'list',
            E('Entry', 'a', E('LBody', 'a body', **at(100)) if to == 'LI' else E('Span', 'a text', **at(100))),
        ),
        rolemap={'Entry': to},
    )
    assert (log['rule_fixes'].get('7.2-19') or {}).get('changed', 0) == wrapped and (got[0][1][0][0] == 'LI') is bool(
        wrapped
    )
