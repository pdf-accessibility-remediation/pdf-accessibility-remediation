"""#227 (rows 40 and 48): running heads on one page only, and lines with the words of a heading (lib/samewords.py). Made-up books only."""

import pytest

from lib import samewords
from test_topheads import audit, body, made

HEADS = [
    {'obj': '1 0', 'page': 5, 'level': 'H2', 'text': 'Tools to Use'},
    {'obj': '2 0', 'page': 40, 'level': 'H1', 'text': 'Findings'},
]
OWN_DIGIT = chr(0xF731)  # a page number in a character of the font's own


def edge(page, text, where='top', row=0, rows=30, orphan=False):
    """One line at the top or bottom of a page, as audit.py hands it over."""
    return {'page': page, 'text': text, 'where': where, 'row': row, 'rows': rows, 'orphan': orphan}


def line(obj, page, text):
    return {'obj': obj, 'page': page, 'text': text}


@pytest.mark.parametrize(
    'entry, listed',
    [
        (edge(6, 'TOOLS TO USE'), True),
        (edge(7, '64 Tools to Use'), True),
        (edge(7, 'Tools to Use xvi'), True),
        (edge(15, 'Tools to Use'), True),
        (edge(16, 'Tools to Use'), False),  # eleven pages on
        (edge(5, 'Tools to Use'), False),  # the heading itself
        (edge(4, 'Tools to Use'), False),  # a page before it
        (edge(6, 'Tools to Use Today'), False),
        (edge(6, 'Tools to Use', row=1), False),
        (edge(6, 'Tools to Use', where='bottom', row=29), True),
        (edge(6, 'Tools to Use', where='bottom', row=28), False),
    ],
)
def test_a_running_head_on_one_page(entry, listed):
    got = samewords.one_page_heads([entry], HEADS, set())
    assert bool(got) is listed
    if listed:
        assert got[0]['one_page'] is True
        assert got[0]['pages'] == [entry['page'], entry['page']]
        assert got[0]['same_as'] == {'obj': '1 0', 'page': 5, 'text': 'Tools to Use'}
        assert got[0]['position'] == entry['where']


def test_a_line_another_list_names_is_not_listed_twice():
    assert not samewords.one_page_heads([edge(6, 'Tools to Use')], HEADS, {(6, 'top')})


def test_words_on_more_pages_than_a_spread_are_one_repeated_line():
    """Page numbers in characters of the font's own make every page's foot another line."""
    pages = (6, 7, 8, 9)
    feet = [edge(p, f'Tools to Use {OWN_DIGIT}{p}', where='bottom', row=29) for p in pages]
    entries = samewords.one_page_heads(feet, HEADS, set())
    assert len(entries) == 1
    one = entries[0]
    assert (one['count'], one['pages'], one['pattern'], one['tagged']) == (4, [6, 9], 'Tools to Use', 4)
    assert 'one_page' not in one
    assert samewords.places(entries) == {(p, ('tools', 'to', 'use')) for p in pages}
    assert [x['one_page'] for x in samewords.one_page_heads(feet[:2], HEADS, set())] == [True, True]


def test_a_foot_is_followed_through_its_whole_chapter():
    """The heading is on PDF 5. Each foot is within ten pages of the one before it, so the last ones are no likely headings either."""
    pages = (7, 13, 19, 25, 31)
    entries = samewords.one_page_heads(
        [edge(p, f'Tools to Use {OWN_DIGIT}{p}', where='bottom', row=29) for p in pages], HEADS, set()
    )
    assert [(e['count'], e['pages']) for e in entries] == [(5, [7, 31])]
    assert (31, ('tools', 'to', 'use')) in samewords.places(entries)


def test_a_line_alone_still_has_to_follow_its_heading():
    entries = samewords.one_page_heads([edge(12, 'Tools to Use'), edge(20, 'Tools to Use')], HEADS, set())
    assert [e['pages'] for e in entries] == [[12, 12]]


def test_what_a_hiding_rule_took_is_not_listed_for_a_person():
    entries = samewords.one_page_heads([edge(6, 'Tools to Use')], HEADS, set())
    assert (
        samewords.still_read(entries, {}) == entries
    )  # nothing says that it was hidden, whatever rule the work order has
    assert samewords.still_read(entries, {'hidden_lines': [HIDDEN]}) == []
    kept = {'page': 6, 'edge': 'top', 'text': 'Tools to Use', 'found': True, 'choice': 'keep'}
    assert samewords.still_read(entries, {'hidden_lines': [HIDDEN], 'lines_kept': [kept]}) == entries


HIDDEN = {'page': 6, 'edge': 'top', 'text': 'Tools to Use'}


@pytest.mark.parametrize(
    'change, listed',
    [
        ({'page': 7}, True),
        ({'edge': 'bottom'}, True),
        ({'text': 'Tools'}, True),
        ({'untagged': True}, True),  # the same words outside every tag: the tagged line is still read
        ({'text': 'Tools to Use 41'}, False),  # with its page number
        ({'text': 'Tools to Use Chapter 2', 'part': 'Tools to Use'}, False),
        ({'text': 'Tools to Use Chapter 2', 'part': 'Chapter 2'}, True),
    ],
)
def test_only_the_line_itself_counts_as_hidden(change, listed):
    entries = samewords.one_page_heads([edge(6, 'Tools to Use')], HEADS, set())
    assert samewords.still_read(entries, {'hidden_lines': [{**HIDDEN, **change}]}) == (entries if listed else [])


def test_a_heading_that_looks_like_a_running_head_makes_no_line_a_heading():
    lines = [line('9 0', 60, 'FINDINGS')]
    assert samewords.same_as_heading(lines, [{**h, 'running_head': 'likely'} for h in HEADS]) == {}


def test_the_text_around_a_line_is_shown_short():
    near = samewords.neighbors('word ' * 40, ' the  boats\ncame in ')
    assert near['before'].startswith('…') and len(near['before']) <= samewords.CONTEXT + 1
    assert near['after'] == 'the boats came in'
    assert samewords.neighbors('', 'text') == {'after': 'text'}


def test_a_line_with_the_words_of_a_heading():
    lines = [
        line('9 0', 60, 'FINDINGS'),
        line('8 0', 40, 'Findings'),
        line('7 0', 60, 'Findings of 1950'),
        line('6 0', 60, '(continued)'),
    ]
    assert samewords.same_as_heading(lines, HEADS) == {'9 0': {'obj': '2 0', 'page': 40, 'level': 'H1'}}


def test_past_the_limit_the_words_of_the_highest_heading_stay():
    lines = [line(f'{i} 1', i, 'Tools to Use') for i in range(50, 90)]
    many = samewords.same_as_heading([*lines, line('9 0', 95, 'Findings')], HEADS)
    assert len(many) == samewords.MOST
    assert '9 0' in many


def test_a_continuation_mark_is_no_heading():
    heads = [
        {'obj': '1 0', 'page': 5, 'level': 'H2', 'text': '(continued)'},
        {'obj': '2 0', 'page': 5, 'level': 'H2', 'text': "CONT'D"},
    ]
    assert samewords.same_as_heading([line('9 0', 60, '(Continued)'), line('8 0', 60, "Cont'd")], heads) == {}


def test_the_audit_offers_both(tmp_path):
    """The heading "Findings" on PDF 1 comes back in the size of the text, alone on its line; "Results" stands at the top of the page after its heading."""
    pages = [
        [('Findings', 72, 660, 16), *body(0)],
        [('Results', 72, 560, 16), *body(1)[1:]],
        [('Results', 72, 770, 10), *body(2)],
        [('Findings', 72, 660, 10), *body(3)],
        body(4),
    ]
    digest = audit(tmp_path, made(tmp_path, pages, {(1, 0): 'H1', (2, 0): 'H2'}))['digest.json']
    same = [c for c in digest['heading_candidates'] if c.get('same_as_heading')]
    assert [(c['page'], c['text'], c['same_as']['page'], c['same_as']['level']) for c in same] == [
        (4, 'Findings', 1, 'H1')
    ]
    assert 'same_as_heading' in digest['heading_candidates_format']
    assert same[0]['after']  # what is read right after it
    once = [r for r in digest['repeated_lines'] if r.get('one_page')]
    assert [(r['example'], r['pages'], r['position'], r['same_as']['page']) for r in once] == [
        ('Results', [3, 3], 'top', 2)
    ]
    assert 'one_page' in digest['one_page_format']
