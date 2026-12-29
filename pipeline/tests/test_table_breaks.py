"""#227: what a table says again after a page break, and what a reading must not turn into data (lib/tablegrid.py). Synthetic rows only."""

from lib import tablegrid as tg
from lib.tablegrid import Cell, Text


def row(*cells, page=1, th=False, span=None):
    return [Text(t, (span or {}).get(i, 1), th, page if t else None) for i, t in enumerate(cells)]


NAMES = ('Name', '', 'Job', '', 'Place')


def data(n, page=1):
    return [row(f'Person {page}-{i}', '', 'diver', '', 'Broome', page=page) for i in range(n)]


def label(t, page, th=False):
    return [Text(t, 5, th, page)]


def cells(rows):
    return [[Cell(c.colspan, 1, not c.text) for c in r] for r in rows]


def names_again(page, th=False):
    return row(*NAMES, page=page, th=th)


TABLE = [
    label('List of Divers', 1),
    row(*NAMES),
    *data(4),
    label('List of Divers, continued', 2, True),
    names_again(2, True),
    *data(4, 2),
    label('Source: a file', 2),
]
READ = dict(title_rows=1, header_rows=1, note_rows=1)


def test_names_and_title_at_a_page_break():
    b = tg.breaks(TABLE)
    assert b == {'opens': {6: 2}, 'repeats': {7: 1}, 'titles': [6]}
    assert tg.kept_headers(TABLE, **READ) == ([7], [])
    assert tg.kept_headers(TABLE, **READ, repeat_rows=[6, 7]) == ([], [])  # already named: nothing to add


def test_a_continued_title_is_never_a_column_header_and_blank_separators_stay_data():
    plan = tg.plan(cells(TABLE), **READ, repeat_rows=[6, 7])
    assert plan['continued_titles'] == [6] and plan['cells'][(6, 0)] == {'th': False, 'scope': None, 'headers': []}
    assert [plan['cells'][(7, j)]['scope'] for j in range(5)] == ['Column', None, 'Column', None, 'Column']


def test_a_spanning_header_repeated_with_the_others_stays_a_header():
    years = [Text('', 1), Text('1990s', 2, False, 1)]
    names = row('Town', 'Men', 'Women')
    rows = [
        years,
        names,
        row('A', '1', '2'),
        [Text('', 1), Text('1990s', 2, False, 2)],
        row('Town', 'Men', 'Women', page=2),
        row('B', '3', '4', page=2),
    ]
    b = tg.breaks(rows)
    assert b['repeats'] == {4: 1} and b['titles'] == [3]  # one label over the names: the digest shows it as a label
    plan = tg.plan(cells(rows), header_rows=2, repeat_rows=[3, 4])
    assert (
        plan['continued_titles'] == [] and plan['cells'][(3, 1)]['scope'] == 'Column'
    )  # the reading's own header has one: it is kept


def test_one_label_in_one_column_is_no_title():
    rows = [
        row('Town'),
        row('A'),
        row('Town', page=2),
        row('B', page=2),
    ]  # a table of one column: its name fills one cell
    assert tg.plan(cells(rows), header_rows=1, repeat_rows=[2])['cells'][(2, 0)]['th']


def test_ordinary_data_equal_to_an_opening_row():
    same = row('Ann', '', 'diver', '', 'Broome')
    rows = [row(*NAMES), same, same, same, *data(3)]
    assert tg.breaks(rows)['repeats'] == {} and tg.kept_headers(rows, header_rows=1) == ([], [])


def test_names_in_the_middle_of_a_page_are_asked_about():
    rows = [row(*NAMES), *data(3), row(*NAMES), *data(2)]
    assert tg.kept_headers(rows, header_rows=1) == ([], [4])
    rows[4] = names_again(1, True)  # tagged as headers in the file: kept
    assert tg.kept_headers(rows, header_rows=1) == ([4], [])


def test_a_unit_row_repeats_with_the_names_above_it():
    units = ('', '', 'kg', '', 'm')
    rows = [row(*NAMES), row(*units), *data(3), names_again(2), row(*units, page=2), *data(2, 2), row(*units, page=2)]
    assert tg.breaks(rows)['repeats'] == {5: 0, 6: 1}
    assert tg.kept_headers(rows, header_rows=2) == ([5, 6], [9])  # the last one stands among data: asked about
    assert tg.kept_headers(rows, header_rows=1) == ([5], [])  # a reading that calls units data keeps them data


def test_a_table_that_begins_with_data_keeps_nothing():
    rows = [*data(3), *data(3, 2)]
    assert tg.kept_headers(rows, header_rows=0, header_cols=1) == ([], [])
    assert tg.breaks(rows) == {'opens': {3: 2}, 'repeats': {}, 'titles': []}


def test_several_page_breaks():
    rows = [
        row(*NAMES),
        *data(2),
        names_again(2),
        *data(2, 2),
        label('Divers (cont.)', 3),
        names_again(3),
        *data(2, 3),
        *data(2, 4),
    ]
    assert tg.breaks(rows) == {'opens': {3: 2, 6: 3, 10: 4}, 'repeats': {3: 0, 7: 0}, 'titles': [6]}


def test_incomplete_or_shifted_names_are_not_called_a_repeat():
    part, shifted = row('Name', '', 'Job', '', 'Town', page=2), row('', 'Name', '', 'Job', 'Place', page=2)
    for again in (part, shifted):
        assert tg.breaks([row(*NAMES), *data(2), again, *data(1, 2)])['repeats'] == {}


def test_a_section_label_at_a_page_top_is_no_title():
    rows = [row(*NAMES), *data(2), label('Tenders', 2), *data(2, 2)]
    assert tg.breaks(rows)['titles'] == []


def test_a_table_that_carries_on_the_one_before():
    one = [row('Aim', 'Measure', th=True), row('a', 'b')]
    assert tg.continues(one, [row('2. c', 'd', page=2, th=True), row('3. e', 'f', page=2)]) == {'names': 'none'}
    assert tg.continues(one, [row('Aim', 'Measure', page=2), row('c', 'd', page=2)]) == {'names': 'repeated'}
    assert tg.continues(one, [row('Aims', 'Proof', page=2), row('c', 'd', page=2)]) == {
        'names': 'repeated'
    }  # its own names, one of them the same
    assert tg.continues(one, [row('c', 'Aim', page=2), row('1', '2', page=2)]) == {
        'names': 'none'
    }  # the same word in another column
    assert tg.continues(one, [row('c', 'd', 'e', page=2)]) is None  # another number of columns
    assert tg.continues(one, [row('c', 'd', page=4)]) is None and tg.continues(one, [row('c', 'd', page=1)]) is None


def test_a_table_that_prints_no_column_names_can_be_said_so():
    """Virtual: the table carries on the one before it, and its first data row is tagged as headers."""
    from lib import workorder_check

    digest = {
        'source': {'pages': 4},
        'elements': [],
        'figures': [],
        'styles': [],
        'tables': [{'obj': '9 0', 'rows': 3}],
    }

    def check(**reading):
        wo = {'tables': [{'obj': '9 0', **reading}]}
        dropped = workorder_check.check(wo, digest, set(), set())
        return bool(wo['tables']), [d['why'] for d in dropped]

    assert check(header_rows=0, header_cols=0) == (
        False,
        ['no header rows or columns'],
    )  # only forgotten: still refused
    assert check(header_rows=0, header_cols=0, no_headers=True, why='carries on 8 0') == (True, [])
    assert check(no_headers='yes')[0] is False
    assert check(header_rows=1, no_headers=True) == (True, [])  # the headers it names stand
    plan = tg.plan(cells([row('2. c', 'd', th=True), row('3. e', 'f'), row('', 'g')]))
    assert not any(c['th'] or c['headers'] for c in plan['cells'].values())  # apply.py sets every wrong TH back to TD
