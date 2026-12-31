"""lib/joinedheads.py: which joined headings a person should listen to, and whether the book's text layer has few spaces. Also the shared
wordings of lib/report_helpers.py. The report's own lines about joined headings are in test_final_heading_report.py.

    python -m pytest tests/test_joinedheads.py -q
"""

import pytest

from lib import joinedheads, report_helpers
from lib.sections import to_sections


def counted(spaces, gaps):
    return {'word_breaks': {'space_characters': spaces, 'gaps_only': gaps}}


# ------------------------------------------------------------------ few spaces
@pytest.mark.parametrize(
    'spaces, gaps, few',
    [
        (99, 901, True),  # 9.9%
        (999, 9001, True),
        (100, 900, False),  # exactly 10%
        (1, 9, False),
        (101, 899, False),
        (0, 1, True),
        (1, 0, False),
    ],
)
def test_fewer_than_one_space_in_ten_word_breaks_is_few(spaces, gaps, few):
    assert joinedheads.few_spaces_measured(counted(spaces, gaps)) is few
    assert joinedheads.few_spaces(counted(spaces, gaps)) is few


@pytest.mark.parametrize(
    'intake',
    [
        None,
        {},
        [],
        'intake',
        {'word_breaks': None},
        {'word_breaks': {}},
        {'word_breaks': [0, 9]},
        {'word_breaks': {'gaps_only': 9}},
        {'word_breaks': {'space_characters': 0}},
        counted(0, 0),
        counted(None, 9),
        counted(0, None),
        counted(False, 9),
        counted(0, True),
        counted(-1, 9),
        counted(0, -9),
        counted(0.0, 9),
        counted('0', 9),
    ],
    ids=repr,
)
def test_without_a_usable_count_it_is_not_known(intake):
    assert joinedheads.few_spaces_measured(intake) is None
    assert joinedheads.few_spaces(intake) is False


# ------------------------------------------------------------------ the headings to listen to
def heading(*touching, **more):
    return {'obj': '5 0', 'page': 2, 'lines': ['Chapter 1'], 'text': 'x', 'touching': list(touching), **more}


def test_headings_are_counted_and_not_the_places_in_them():
    three = heading(['1Tea', 'Rice'], ['Rice', 'Milk'], ('Milk', 'Salt'))
    fine, one = heading(), heading(['2', 'Boats'], page=9)
    log = {'joined_headings': [three, fine, one]}
    assert joinedheads.listen_rows(log) == [three, one] and joinedheads.listen_rows(log)[0] is three
    assert joinedheads.joined_check_count(log) == 2


@pytest.mark.parametrize('log', [None, {}, [], {'joined_headings': None}, {'joined_headings': {}}], ids=repr)
def test_a_log_without_joined_headings_has_none(log):
    assert joinedheads.listen_rows(log) == [] and joinedheads.joined_check_count(log) == 0


@pytest.mark.parametrize(
    'pair', [None, 'ab', [], ['a'], ['a', 'b', 'c'], ['a', 1], ['a', None], {'a': 1, 'b': 2}], ids=repr
)
def test_a_damaged_pair_does_not_count_and_hides_no_other(pair):
    assert joinedheads.listen_rows({'joined_headings': [heading(pair)]}) == []
    assert joinedheads.joined_check_count({'joined_headings': [heading(pair, ['a', 'b'])]}) == 1


def test_a_damaged_row_is_passed_over():
    rows = [None, 'x', {}, {'touching': None}, {'touching': 'ab'}, {'touching': {'a': 'b'}}, heading(['a', 'b'])]
    assert joinedheads.listen_rows({'joined_headings': rows}) == rows[-1:]


# ------------------------------------------------------------------ where a section begins
def test_the_anchor_is_the_one_the_report_has():
    sections = to_sections(
        ['# Review', '', '## What the AI Decided', '', '### 3. Headings', '', 'Text', '## Next Steps']
    )
    assert joinedheads.notice_target(sections, 'headings') == '3-headings'
    assert joinedheads.notice_target(sections, 'next-steps') == 'next-steps'
    assert joinedheads.notice_target(sections, 'tables') is None


@pytest.mark.parametrize(
    'sections, anchor',
    [
        (None, None),
        ([], None),
        ([None, {'key': 'other', 'anchor': 'o'}], None),
        ([{'key': 'headings'}], None),
        ([{'key': 'headings', 'anchor': ''}], None),
        ([{'key': 'headings', 'anchor': 3}], None),
        ([{'key': 'headings', 'id': 'h'}], 'h'),
        ([{'key': 'headings', 'anchor': 'a', 'id': 'h'}], 'a'),
        ([{'key': 'headings', 'anchor': 'a'}, {'key': 'headings', 'anchor': 'b'}], None),
        ([{'key': 'headings'}, {'key': 'headings', 'anchor': 'b'}], 'b'),
    ],
)
def test_a_link_needs_one_section_with_an_anchor(sections, anchor):
    assert joinedheads.notice_target(sections, 'headings') == anchor


# ------------------------------------------------------------------ the report's table
def table(*rows, intake=None):
    log = {'joined': [{'page': 2, 'text': 'x', 'into': 'y'}], 'joined_headings': list(rows)}
    return '\n'.join(joinedheads.joined_headings(log, intake, lambda page: f'PDF {page}'))


CONTROLS = [chr(code) for code in (*range(0x20), *range(0x7F, 0xA0)) if chr(code) not in '\t\n\r\x85']


@pytest.mark.parametrize('mark', CONTROLS, ids=lambda mark: f'{ord(mark):02x}')
def test_no_control_character_is_shown_and_none_becomes_a_space(mark):
    """A space in its place would hide that the two words touch."""
    row = heading([f'One{mark}', f'{mark}Tea'], text=f'{mark}One{mark}Tea', lines=[f'One{mark}'])
    said = table(row)
    assert '| PDF 2 | One | OneTea | **CHECK**: no space between "One" and "Tea" |' in said
    assert mark not in said and 'control U+' not in said and 'left out of 1 row here' in said
    assert row['text'] == f'{mark}One{mark}Tea' and row['touching'] == [[f'One{mark}', f'{mark}Tea']]


@pytest.mark.parametrize('gap', ['\t', '\n', '\r', '\x85', '\u2028', ' \t\n '], ids=ascii)
def test_a_tab_or_a_line_break_is_a_space_and_not_left_out(gap):
    said = table(heading(text=f'One{gap}Tea'))
    assert (
        '| One Tea | OK |' in said and 'left out' not in said and 'shown exactly as its text stands in the PDF:' in said
    )


def test_the_book_with_few_spaces_has_no_mark_either():
    said = table(heading(['1\x07', 'Tea'], text='1\x07Tea'), intake=counted(0, 9))
    assert 'the whole heading. Its lines meet at "1" and "Tea"' in said and '\x07' not in said


# ------------------------------------------------------------------ the shared wordings
def test_a_control_character_gets_a_mark_and_a_tab_does_not():
    assert report_helpers.show_controls('1 \x07Milk\x7f') == '1 [control U+0007]Milk[control U+007F]'
    assert report_helpers.show_controls('a\tb\nc\r') == 'a\tb\nc\r'
    assert report_helpers.show_controls(None) == ''


def test_a_cell_holds_the_whole_text():
    assert report_helpers.exact_cell(' Tea |\n Rice\x1c [a](b) ') == 'Tea \\| Rice[control U+001C] [a] (b)'
    assert report_helpers.exact_cell('word ' * 200) == ('word ' * 200).strip()


@pytest.mark.parametrize(
    'count, said', [(None, 'not counted orphan runs'), (0, '0 orphan runs'), (1, '1 orphan run'), (2, '2 orphan runs')]
)
def test_orphan_runs_have_their_number(count, said):
    assert report_helpers.orphan_runs(count) == said
