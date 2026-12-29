"""#227 (244c): a hiding rule whose pages are a list of three or more works on those pages only, and with every guard a range has.
Made-up pages, no book content.

    python -m pytest tests/test_rule_lists.py -q
"""

import os, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import carryover, pagemap, workorder_check  # noqa: E402
from review import core  # noqa: E402
from test_band_rules import apply, artifacts, book  # noqa: E402
from test_carryover import BOOK, book_sides  # noqa: E402
from test_more_heads import TOPS, TOWN, added, run, town  # noqa: E402
from test_pagemap import align  # noqa: E402

BODY = [(j + 10, f'Body text number {j} of the page, long enough to read.', 72, 600 - 60 * j, None) for j in range(5)]
NUM = {'label': 'page number', 'regex': r'\d{1,3}', 'type': 'Pagination', 'subtype': 'PageNum'}


def made(tmp_path, tops, y=30, name='s', kinds=None):
    pages = [
        ([(0, t, 290, y, None)] if isinstance(t, str) else [(i, s, x, y + d, e) for i, (s, x, d, e) in enumerate(t)])
        + BODY
        for t in tops
    ]
    tree = [
        ((kinds or {}).get(p) if r[0] < 10 and (kinds or {}).get(p) else 'P', p, [r[0]])
        for p, rs in enumerate(pages, 1)
        for r in rs
    ]
    return book(str(tmp_path / f'{name}.pdf'), pages, tree)


@pytest.mark.parametrize('band,y', [('top', 760), ('bottom', 30)])
def test_only_the_listed_pages_are_touched(tmp_path, monkeypatch, band, y):
    src = made(tmp_path, [str(20 + p) for p in range(1, 9)], y)
    log, out = apply(tmp_path, src, [dict(NUM, band=band, pages=[2, 4, 7])], monkeypatch)
    assert [p for p in range(1, 9) if artifacts(out, p)] == [2, 4, 7] and log['band_rules'][0]['hidden'] == {
        '2': 1,
        '4': 1,
        '7': 1,
    }


def test_a_list_that_hides_nothing_names_its_own_pages(tmp_path, monkeypatch):
    src = made(tmp_path, ['Other words'] * 8)
    log, _ = apply(tmp_path, src, [dict(NUM, label='marks', band='any', regex='Zebra', pages=[2, 4, 7])], monkeypatch)
    (d,) = [d for d in log['deferred'] if 'was not hidden' in d['what']]
    assert d['what'] == 'running head "marks" was not hidden on PDF 2, PDF 4, PDF 7' and d['pages'] == [2, 4, 7]


def test_which_lists_are_accepted():
    digest = {'source': {'pages': 9}, 'elements': [], 'figures': [], 'styles': []}

    def left(ps, key='text_rules'):
        wo = {'artifacts': {key: [{'regex': 'x', 'pages': ps, 'band': 'top'}]}}
        workorder_check.check(wo, digest, set(), set())
        return bool(wo['artifacts'].get(key))

    assert left([2, 4, 7]) and left([2, 7]) and left([3, 3])
    assert not any(left(x) for x in ([7], [2, 4, 4], [7, 4, 2], [2, 4, 10], [0, 2, 4], [2, True, 4], [2, 4.0, 7], []))
    assert not left([2, 4, 7], 'untagged')


def test_a_hand_edit_moves_each_listed_page_and_never_leaves_two():
    B = [f'{w} opens page here with words' for w in ('Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot', 'Golf')]
    pm = align(B, B)
    assert pagemap.shift_rule(pm, [2, 4, 7]) == ([2, 4, 7], 'same', None)
    pm = align(B, ['Something new altogether zq'] + B)
    assert pagemap.shift_rule(pm, [2, 4, 7]) == ([3, 5, 8], 'same', None)
    pm = align(B, B[:3] + B[4:])
    assert pagemap.shift_rule(pm, [2, 4, 7])[:2] == (None, None) and pagemap.shift_rule(pm, [1, 2, 4, 7]) == (
        [1, 2, 6],
        'place',
        None,
    )
    assert (
        pagemap.shift_rule(pm, [2, 7]) == pagemap.shift_range(pm, [2, 7])
        and pagemap.shift_rule(pm, [2, 4, 9])[0] is None
    )


def test_a_top_list_also_brings_the_checks_for_more_heads(tmp_path, monkeypatch):
    """A rule at the top makes the executor look for its heads on the other pages too, a list as much as a range."""
    src = town(tmp_path, TOPS)
    log, out = run(tmp_path, src, {'artifacts': {'text_rules': [dict(TOWN, pages=[1, 2, 3, 5, 6])]}}, monkeypatch, 'a')
    assert added(log) == {4: 'number', **{p: 'number' for p in range(7, 12)}, 12: 'before'}
    log, out = run(tmp_path, src, {}, monkeypatch, 'b')
    assert added(log) == {} and not any(artifacts(out, p) for p in range(1, 15))


def test_a_carried_work_order_keeps_the_list(tmp_path):
    wo = {'artifacts': {'text_rules': [{'label': 'running head', 'pages': [1, 3, 5]}]}}
    b, e = book_sides(tmp_path, ['A new cover'] + BOOK)
    new, c = carryover.carry(wo, b, e)
    assert new['artifacts']['text_rules'][0]['pages'] == [2, 4, 6] and c['not_carried'] == []


def test_the_review_page_keeps_or_drops_the_whole_list():
    wo = {'artifacts': {'text_rules': [dict(NUM, band='top', pages=[2, 4, 7])]}}
    items = core.build_items(wo, {'source': {'pages': 9}, 'elements': [], 'figures': [], 'styles': []})
    (it,) = items
    assert it['pages'] == [2, 4, 7] and [
        p for p in range(1, 10) if core.whole(core.run_rules({'runs': ['12'], 'first': p}, wo))
    ] == [2, 4, 7]
    kept, gone = (core.apply_decisions(wo, items, {it['id']: {'status': s}}) for s in ('approved', 'rejected'))
    assert kept['artifacts']['text_rules'][0]['pages'] == [2, 4, 7] and not (gone.get('artifacts') or {}).get(
        'text_rules'
    )
