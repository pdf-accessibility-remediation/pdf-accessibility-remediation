"""test_tablegrid.py: who heads what in a table (lib/tablegrid.py). Expected results follow docs/work-order.md, "tables".

python -m pytest tests/test_tablegrid.py -q
"""

import ast, inspect, pytest
from lib import tablegrid
from lib.tablegrid import Cell, Refused, place, plan, check_leaving

C = Cell()  # an ordinary cell
E = Cell(empty=True)


def wide(n):
    return Cell(colspan=n)


def tall(n):
    return Cell(rowspan=n)


def ths(p):
    return {k for k, v in p['cells'].items() if v['th']}


def test_place_counts_spans():
    pos = place([[tall(2), C], [C], [wide(2)]])
    assert [(p.col0, p.col1) for p in pos[0]] == [(0, 1), (1, 2)]
    assert [(p.col0, p.col1) for p in pos[1]] == [(1, 2)]  # the first column is taken from above
    assert [(p.col0, p.col1) for p in pos[2]] == [(0, 2)]


def test_plain_grid_uses_scope_only():
    p = plan([[C, C], [C, C], [C, C]], header_rows=1)
    assert not p['complex'] and ths(p) == {(0, 0), (0, 1)}
    assert (
        p['cells'][(0, 0)]['scope'] == 'Column'
        and p['cells'][(1, 0)]['scope'] is None
        and p['cells'][(1, 0)]['headers'] == []
    )


def test_header_column_and_corner():
    p = plan([[C, C], [C, C]], header_rows=1, header_cols=1)
    assert (
        p['cells'][(0, 0)]['scope'] == 'Both'
        and p['cells'][(0, 1)]['scope'] == 'Column'
        and p['cells'][(1, 0)]['scope'] == 'Row'
    )
    assert not p['cells'][(1, 1)]['th']


def test_cells_not_named_are_not_headers():
    """An abbreviation list: the first entry was tagged TH, but the headers are the first column."""
    p = plan([[C, wide(3)], [C, wide(3)]], header_cols=1)
    assert ths(p) == {(0, 0), (1, 0)}


def test_empty_cells_are_never_headers():
    """Name | (gap) | Occupation | (gap) | Location: empty spacer columns."""
    p = plan([[C, E, C], [C, E, C]], header_rows=1)
    assert ths(p) == {(0, 0), (0, 2)}


def test_title_and_note_rows_leave_the_table():
    rows = [[wide(2)], [C, C], [C, C], [wide(2)]]
    p = plan(rows, title_rows=1, note_rows=1, header_rows=1)
    assert (
        p['title'] == [0]
        and p['note'] == [3]
        and set(p['cells']) == {(1, 0), (1, 1), (2, 0), (2, 1)}
        and ths(p) == {(1, 0), (1, 1)}
    )


def test_group_rows_head_the_rows_below_by_id():
    """A title, column names, then a group row over its rows and a second group row over its."""
    rows = [[wide(2)], [C, C], [wide(2)], [C, C], [wide(2)], [C, C]]
    p = plan(rows, title_rows=1, header_rows=1, group_rows=[2, 4])
    assert p['complex'] and ths(p) == {(1, 0), (1, 1), (2, 0), (4, 0)}
    assert p['cells'][(3, 1)]['headers'] == [(1, 1), (2, 0)] and p['cells'][(5, 0)]['headers'] == [(1, 0), (4, 0)]


def test_two_level_column_header_lists_both():
    rows = [[C, wide(2)], [C, C, C], [C, C, C]]
    p = plan(rows, header_rows=2)
    assert (
        p['complex']
        and p['cells'][(2, 1)]['headers'] == [(0, 1), (1, 1)]
        and p['cells'][(2, 0)]['headers'] == [(0, 0), (1, 0)]
    )


def test_row_header_spanning_rows_heads_each_row():
    rows = [[C, C, C], [tall(2), C, C], [C, C]]
    p = plan(rows, header_rows=1, header_cols=1)
    assert p['complex'] and p['cells'][(1, 0)]['th'] and p['cells'][(2, 0)]['headers'] == [(0, 1), (1, 0)]


def test_repeated_header_row_stays_a_header_and_heads_nothing_new():
    """A table that repeats its column names after a page break."""
    rows = [[C, C], [C, C], [C, C], [C, C]]
    p = plan(rows, header_rows=1, repeat_rows=[2])
    assert ths(p) == {(0, 0), (0, 1), (2, 0), (2, 1)} and not p['complex']


@pytest.mark.parametrize(
    'rows, reading, why',
    [
        ([[C, C], [C, C]], {'header_rows': 2}, 'too few rows'),
        ([[wide(2)], [C, C]], {'title_rows': 1, 'header_rows': 1}, 'too few rows'),
        ([[C, C], [C, C], [C, C]], {'title_rows': 1}, 'holds more than one thing'),
        ([[C, C], [C, C], [C, C]], {'header_rows': 1, 'group_rows': [1]}, 'holds more than one thing'),
        ([[C], [C], [C]], {'header_rows': 1, 'group_rows': [0]}, 'outside the data rows'),
        ([[C, C], [C, C], [C, C]], {'header_rows': 1, 'repeat_rows': [7]}, 'not in the table'),
        (
            [[C, C], [C, C], [C, C]],
            {'header_rows': 1, 'group_rows': [7]},
            'not in the table',
        ),  # not an IndexError (#67)
        ([[C, C], [C, tall(2)], [C]], {'header_rows': 1, 'note_rows': 1}, 'row 2 spans into the note row'),
        ([[C], [C, C], [tall(3), C], [C], [C]], {'header_rows': 1, 'note_rows': 2}, 'row 3 spans into the note row'),
        ([[tall(2), C], [C], [C, C]], {'header_rows': 1}, 'spans into the data rows'),
        ([[wide(2), C], [wide(2), C]], {'header_cols': 1}, 'across the header column edge'),
        ([[tall(2)], [C], [C]], {'title_rows': 1}, 'spans into the next row'),
        ([[C, C], [E], [C, C]], {'header_rows': 1, 'group_rows': [1]}, 'is empty'),
    ],
)
def test_a_reading_that_does_not_fit_is_refused(rows, reading, why):
    with pytest.raises(Refused, match=why):
        plan(rows, **reading)


@pytest.mark.parametrize(
    'rows, reading, code, row',
    [  # #82: each refusal's short code, and the row it is about (from 0)
        ([[C, C], [C, C]], {'header_rows': 2}, 'no_data_rows', None),
        ([[C, C], [C, C], [C, C]], {'title_rows': 1}, 'not_one_thing', 0),
        ([[C], [C], [C]], {'header_rows': 1, 'group_rows': [0]}, 'outside_data_rows', 0),
        ([[C, C], [C, C], [C, C]], {'header_rows': 1, 'repeat_rows': [7]}, 'row_not_in_table', 7),
        ([[C, C], [C, tall(2)], [C]], {'header_rows': 1, 'note_rows': 1}, 'span_into_removed_row', 1),
        ([[tall(2), C], [C], [C, C]], {'header_rows': 1}, 'header_spans_into_data', 0),
        ([[wide(2), C], [wide(2), C]], {'header_cols': 1}, 'span_across_header_cols', 0),
        ([[tall(2)], [C], [C]], {'title_rows': 1}, 'removed_row_spans_down', 0),
        ([[C, C], [E], [C, C]], {'header_rows': 1, 'group_rows': [1]}, 'empty_group_row', 1),
        (
            [[C, C], [C], [C, C], [C, C]],
            {'header_rows': 1, 'group_rows': [1], 'repeat_rows': [1]},
            'group_and_repeat',
            1,
        ),
        ([[C], [C], [C], [C]], {'header_cols': 1, 'header_rows': 1}, 'too_few_columns', 1),
    ],
)
def test_a_refusal_has_a_code_and_a_row(rows, reading, code, row):
    with pytest.raises(Refused) as e:
        plan(rows, **reading)
    assert (e.value.code, e.value.row) == (code, row) and e.value.code in tablegrid.CODES


def test_every_code_raised_is_listed_and_every_listed_code_is_raised():
    calls = [n for n in ast.walk(ast.parse(inspect.getsource(tablegrid))) if isinstance(n, ast.Call)]
    raised = [n.args[1] for n in calls if ast.unparse(n.func) == 'Refused']  # Refused(why, code, row)
    assert {ast.literal_eval(code) for code in raised} == set(tablegrid.CODES)


def test_title_and_note_rows_that_cannot_leave_are_refused_with_their_code():
    p = plan([[C], [C, C], [C, C], [C]], title_rows=1, header_rows=1, note_rows=1)  # leaving: rows 0 and 3
    check_leaving(p)  # nothing in the way
    for kw, code, row in (
        ({'other': [3]}, 'not_only_cells', 3),
        ({'link': [0]}, 'link_in_removed_row', 0),
        ({'caption': True}, 'has_caption', 0),
        ({'nopage': [3]}, 'no_page_in_removed_row', 3),
    ):
        with pytest.raises(Refused) as e:
            check_leaving(p, **kw)
        assert (e.value.code, e.value.row) == (code, row)
    check_leaving(p, other=[1], link=[2], nopage=[1])  # rows that stay don't matter
    no_title = plan([[C, C], [C, C], [C]], header_rows=1, note_rows=1)
    check_leaving(no_title, caption=True)  # a caption is only in the way of title rows


def test_one_label_row_with_empty_cells_counts():
    p = plan([[C, E], [C, C], [C, C]], title_rows=1, header_rows=1)
    assert p['title'] == [0]


def test_several_title_rows_all_leave_the_table():
    p = plan([[C], [C], [C, C], [C, C]], title_rows=2, header_rows=1)
    assert p['title'] == [0, 1] and set(p['cells']) == {(2, 0), (2, 1), (3, 0), (3, 1)}


def test_a_data_cell_spanning_data_rows_only_is_fine():
    p = plan([[C, C], [tall(2), C], [C], [C]], header_rows=1, note_rows=1)
    assert p['note'] == [3]


# ---- the rows the digest shows the model (audit.py row_shapes)
def old_shape(n, lone, cap):
    return sorted({i for i in range(n) if i < 4 or i >= n - 2} | set(lone))[:cap]


def test_shape_rows_keep_the_last_rows_when_many_rows_hold_one_thing():
    from lib.tablegrid import shape_rows

    got = shape_rows(30, set(range(5, 17)), 14)  # 12 one-cell group rows in the middle
    assert len(got) == 14 and got[:4] == [0, 1, 2, 3] and got[-2:] == [28, 29] and got[4:12] == list(range(5, 13))


@pytest.mark.parametrize(
    'n, lone', [(0, set()), (1, {0}), (3, {1}), (10, {5, 6}), (30, set(range(5, 13))), (20, {0, 19, 7})]
)
def test_shape_rows_unchanged_below_the_cap(n, lone):
    """The digest is model input: tables that don't reach the cap must give the same rows as before."""
    from lib.tablegrid import shape_rows

    assert shape_rows(n, lone, 14) == old_shape(n, lone, 14)
