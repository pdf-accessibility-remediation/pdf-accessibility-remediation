"""#227 (187c item 2, 188r C2 and C3): a section's title that a running-head rule takes too, set in far larger type than the rule's
other lines and than the text, stays readable. It is kept whole and named once, under its rule. Made-up pages, no book content.

    python -m pytest tests/test_band_titles.py -q
"""

import os, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import bandlines  # noqa: E402
from test_band_rules import apply, artifacts, book  # noqa: E402
from test_band_whole_lines import report  # noqa: E402

RULE = {'label': 'town', 'regex': r'The Old Town( \d+)?', 'band': 'top', 'type': 'Pagination', 'subtype': 'Header'}


def pages(tmp_path, heads, body=8, alone=()):
    """One page per head: [(text, x, size)], each in a run and a tag of its own, over three lines of text unless the page is in alone."""
    ps, tree = [], []
    for i, h in enumerate(heads, 1):
        runs = [(j, t, x, 760, {'_size': s}) for j, (t, x, s) in enumerate(h)]
        if i not in alone:
            runs += [(9 + j, f'Text number {j} of page {i}', 72, 600 - 100 * j, {'_size': body}) for j in range(3)]
        ps.append(runs)
        tree += [('P', i, [r[0]]) for r in runs]
    return book(str(tmp_path / 'src.pdf'), ps, tree)


def head(i, size=10):
    return [(f'The Old Town {i}', 72, size)]


def titles(log):
    return {b['rule']: [x['page'] for x in b['titles']] for b in log['band_rules'] if b.get('titles')}


def hidden(out, n):
    return [p for p in range(1, n + 1) if artifacts(out, p)]


def test_a_larger_title_stays_readable_and_is_named_once(tmp_path, monkeypatch):
    src = pages(tmp_path, [head(1), head(2), [('The Old Town', 72, 14)], head(4)])
    log, out = apply(tmp_path, src, [dict(RULE, pages=[1, 4])], monkeypatch)
    (b,) = log['band_rules']
    assert not log['failed'] and titles(log) == {1: [3]} and hidden(out, 4) == [1, 2, 4]
    assert (
        b['hidden'] == {'1': 1, '2': 1, '4': 1}
        and not b['left']
        and not b['nothing']
        and not log['deferred']
        and not log['text_rule_guard']
    )


@pytest.mark.parametrize('size,body,kept', [(12.3, 8, False), (14, 12, False), (14, 0, True), (14, 13, False)])
def test_an_ordinary_head_is_hidden_as_before(tmp_path, monkeypatch, size, body, kept):
    """1.23 times the other heads is an ordinary head, and so is a large head over text of its own size. body 0: the title is alone on
    its page, so it is compared with the size of the book's other pages (8 pt)."""
    src = pages(tmp_path, [head(1), head(2), head(3, size), head(4)], body or 8, () if body else (3,))
    log, out = apply(tmp_path, src, [dict(RULE, pages=[1, 4])], monkeypatch)
    assert (titles(log) == {1: [3]}) == kept and hidden(out, 4) == ([1, 2, 4] if kept else [1, 2, 3, 4])


def test_a_large_line_alone_in_a_large_book_is_hidden(tmp_path, monkeypatch):
    src = pages(tmp_path, [head(1), head(2), head(3, 14), head(4)], 12, (3,))
    log, out = apply(tmp_path, src, [dict(RULE, pages=[1, 4])], monkeypatch)
    assert not titles(log) and hidden(out, 4) == [1, 2, 3, 4]


def test_a_rule_with_one_line_is_not_judged(tmp_path, monkeypatch):
    src = pages(tmp_path, [head(1, 14)])
    log, out = apply(tmp_path, src, [dict(RULE, pages=[1, 1])], monkeypatch)
    assert not titles(log) and hidden(out, 1) == [1]


def test_the_whole_line_is_kept(tmp_path, monkeypatch):
    """The words and the page number are two runs, each with a rule of its own: neither is hidden, and the line is named once."""
    hs = [[('The Old Town', 72, 10), (str(i), 300, 10)] for i in (11, 12, 13, 14)]
    hs[2] = [('The Old Town', 72, 14), ('13', 300, 10)]
    rules = [dict(RULE, pages=[1, 4]), dict(RULE, label='page number', regex=r'\d+', pages=[1, 4])]
    log, out = apply(tmp_path, pages(tmp_path, hs), rules, monkeypatch)
    assert titles(log) == {1: [3]} and [artifacts(out, p) for p in (1, 2, 3, 4)] == [2, 2, 0, 2]
    assert not log['deferred'] and not log['text_rule_guard'] and [b['nothing'] for b in log['band_rules']] == [[], []]


def test_a_line_that_is_ordinary_for_another_rule_is_hidden(tmp_path, monkeypatch):
    """Part two's running heads are larger, and the first rule reaches one of them: they are no titles."""
    src = pages(tmp_path, [head(i) for i in range(1, 4)] + [head(i, 14) for i in range(4, 7)])
    log, out = apply(tmp_path, src, [dict(RULE, pages=[1, 4]), dict(RULE, label='part two', pages=[4, 6])], monkeypatch)
    assert not titles(log) and hidden(out, 6) == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize(
    'larger',
    [(11, 12, 13, 14), (10, 12, 14), (6, 10, 14)],
    ids=['page after page', 'on left pages', 'left pages around openings'],
)
def test_the_larger_heads_of_one_part_are_hidden(tmp_path, monkeypatch, larger):
    """192r F1: one rule covers the whole book and one part's heads are larger. They stand page after page, so they are no titles."""
    src = pages(tmp_path, [head(i, 14 if i in larger else 10) for i in range(1, 15)])
    log, out = apply(tmp_path, src, [dict(RULE, pages=[1, 14])], monkeypatch)
    assert not titles(log) and hidden(out, 14) == list(range(1, 15)) and not log['deferred']


def test_a_larger_title_among_a_parts_larger_heads_is_kept(tmp_path, monkeypatch):
    src = pages(
        tmp_path, [head(i) for i in range(1, 11)] + [[('The Old Town', 72, 20)]] + [head(i, 14) for i in range(12, 16)]
    )
    log, out = apply(tmp_path, src, [dict(RULE, pages=[1, 15])], monkeypatch)
    assert titles(log) == {1: [11]} and hidden(out, 15) == [p for p in range(1, 16) if p != 11]


def test_titles_that_stand_apart_are_kept(tmp_path, monkeypatch):
    """The same words as large every five pages, two pages in a row, and a page of its own for each of three titles."""
    five = [5, 10, 15]
    src = pages(tmp_path, [head(i, 14 if i in five else 10) for i in range(1, 17)])
    log, _ = apply(tmp_path, src, [dict(RULE, pages=[1, 16])], monkeypatch)
    assert titles(log) == {1: five}
    row = lambda *lines: bandlines.in_a_row({i: x for i, x in enumerate(lines)})  # noqa: E731
    assert (
        row((1, 14, 'town'), (2, 14, 'town'))
        == set()
        == row((1, 14, 'town'), (1, 14, 'town'), (2, 14, 'town'))
        == row()
    )
    assert (
        row((1, 14, 'boats'), (2, 14, 'rivers'), (3, 14, 'roads'))
        == set()
        == row((1, 14, 'town'), (2, 18, 'town'), (3, 23, 'town'))
    )
    assert row((7, 14, 'town'), (3, 14.5, 'town'), (5, 14, 'town'), (4, 14, 'roads'), (40, 14, 'town')) == {0, 1, 2}


@pytest.mark.parametrize(
    'names, split',
    [
        (['Lesson 1', 'Lesson 2', 'Lesson 3', 'Lesson 4'], False),
        (['Lesson 1', 'Lesson 2', 'Lesson 3', 'Lesson 4'], True),
        ([f'Supplementary Appendix {c}' for c in 'ABCD'], False),
        ([f'Supplementary Lesson {c}' for c in ('I', 'II', 'III', 'IV')], False),
    ],
    ids=['numbers', 'a number in a run of its own', 'letters', 'roman numerals'],
)
def test_numbered_titles_close_together_are_kept(tmp_path, monkeypatch, names, split):
    """194r R1: one rule takes the heads and the titles, and a title opens every fourth page."""

    def title(t):
        return [(t.split()[0], 72, 16), (t.split()[1], 200, 16)] if split else [(t, 72, 16)]

    src = pages(tmp_path, [title(names[i // 4]) if i % 4 == 0 else head(i + 1) for i in range(16)])
    rule = dict(
        RULE,
        regex=r'The Old Town \d+|Lesson' if split else r'(The Old Town|Lesson|Supplementary \w+) \w+',
        pages=[1, 16],
    )
    log, out = apply(tmp_path, src, [rule, dict(RULE, label='number', regex=r'\d+', pages=[1, 16])], monkeypatch)
    assert titles(log) == {1: [1, 5, 9, 13]} and hidden(out, 16) == [p for p in range(1, 17) if p % 4 != 1]


@pytest.mark.parametrize(
    'texts, heads',
    [
        ('Town|Town|Town', True),
        ('Town 7|Town 9|Town 11', True),
        ('7 Town|9 Town|11 Town', True),
        ('Town xii|Town xiv|Town xvi', True),
        ('Lesson 1 Boats 7|Lesson 1 Boats 9|Lesson 1 Boats 11', True),
        ('Town7|TOWN 9|Town  11', True),
        ('Lesson 1|Lesson 2|Lesson 3', False),
        ('Lesson1|Lesson2|Lesson3', False),
        ('Lesson 1 7|Lesson 3 9|Lesson 5 11', False),
        ('Lesson 1|Lesson 3|Lesson 3', False),
        ('Lesson 1|Lesson 3|Lesson 1', False),
        ('Town|Town 9|Town 11', False),
        ('Town 7|Town ix|Town 11', False),
        (
            'The Second Supplementary Lesson One|The Second Supplementary Lesson Two|The Second Supplementary Lesson Six',
            False,
        ),
        ('Supplementary Appendix A 7|Supplementary Appendix B 9|Supplementary Appendix C 11', False),
        ('7|9|11', False),
    ],
)
def test_what_makes_large_lines_running_heads(texts, heads):
    """Three lines two pages apart: the same words, and the same numbers but for one that moves with the pages."""
    lines = {i: (7 + 2 * i, 14, t) for i, t in enumerate(texts.split('|'))}
    assert bandlines.in_a_row(lines) == (set(lines) if heads else set())


def test_a_title_is_never_a_head_the_rules_missed(tmp_path, monkeypatch):
    """Neither among the lines outside a rule's pages, nor among those still read although a rule names them."""
    src = pages(tmp_path, [head(1), head(2), [('The Old Town', 72, 14)], head(4), head(5)])
    log, _ = apply(tmp_path, src, [dict(RULE, pages=[1, 3]), dict(RULE, label='later', pages=[4, 5])], monkeypatch)
    assert titles(log) == {1: [3]} and not any(b.get('outside') for b in log['band_rules']) and not log['deferred']
    b = log['band_rules'][0]
    md, rec = report(
        tmp_path,
        [dict(RULE, pages=[1, 3])],
        {'band_rules': [b]},
        {'structure_rules': {'heads': [{'page': 3, 'zone': 'top', 'text': 'The Old Town'}]}},
    )
    assert (
        '1 line kept visible: set in much larger type than the running heads and the text, so it is probably the section\'s title and should stay (not counted): PDF 3 "The Old Town".'
        in md
    )
    assert 'although the rule names them' not in md and not [
        d for d in rec['apply']['deferred'] if d.get('structure_rule') == 'heads'
    ]


def test_outsized():
    sizes = {'a': 10, 'b': 10, 'c': 13.1, 'd': 13}
    assert bandlines.outsized(sizes, lambda k: 8) == {'c'} and bandlines.outsized(
        sizes, lambda k: 11
    ) == set() == bandlines.outsized(sizes, lambda k: 0)
    assert bandlines.outsized({'a': 20}, lambda k: 8) == set() == bandlines.outsized({}, None)
