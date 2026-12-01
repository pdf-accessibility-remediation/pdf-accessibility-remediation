"""tablegrid.py: who heads what in a table, from its rows' cells and the work order's reading of them. No PDF here.

    tablegrid.place(rows)           -> where each cell really sits, spans counted
    tablegrid.plan(rows, **reading) -> what apply.py's op_tables does to each row and cell, or raises Refused(why, code, row)
    tablegrid.check_leaving(plan, caption, other, link, nopage) -> raises Refused when a title or note row can't leave the table
    tablegrid.shape_rows(n, lone, cap) -> the rows audit.py shows the model (row_shapes)

rows: one list per table row, one Cell(colspan, rowspan, empty) per cell, in tag order.
reading: title_rows, note_rows (counts at the top and bottom), header_rows, header_cols (counts, after the title rows),
group_rows, repeat_rows (row numbers from 0, in the whole table as tagged).

A table a screen reader can read needs each data cell tied to its headers. A Scope on the header cell is enough when the
table is a plain grid. It isn't when a column has two levels of header (a spanning "1990s" over "Men" and "Women"), when
a header column cell spans rows, or when section rows ("Moiety 1") head the rows below them: then each data cell lists its
headers by ID (WCAG 1.3.1, PDF 14.8.5.7).
"""
from collections import namedtuple

Cell = namedtuple('Cell', 'colspan rowspan empty', defaults=(1, 1, False))
Placed = namedtuple('Placed', 'row index col0 col1 row1')     # row, index in the row; columns col0..col1-1; rows row..row1-1

class Refused(Exception):
    """The reading doesn't fit the table: the sentence (str(e)) says why, for a person. code is a short name of the kind
    (one of CODES: review/core.py TABLE_FIX holds a fix for each), row the row it is about, counted from 0, or None. The sentence
    counts rows from 1, as a person counts them on the page; the work order and `row` count from 0."""
    def __init__(self, why, code, row=None):
        super().__init__(why); self.code, self.row = code, row

# every kind of refusal, by code: review/core.py FIX needs a fix for each (tests/test_review_problems.py pins it)
CODES = ('row_not_in_table', 'no_data_rows', 'not_one_thing', 'outside_data_rows', 'empty_group_row', 'group_and_repeat',
         'removed_row_spans_down', 'header_spans_into_data', 'too_few_columns', 'span_across_header_cols', 'span_into_removed_row',
         'not_only_cells', 'link_in_removed_row', 'has_caption', 'no_page_in_removed_row')

def place(rows):
    """Each cell's real position: a cell starts at the first column not taken by a cell spanning down from above."""
    taken, out = {}, []
    for r, cells in enumerate(rows):
        col, line = 0, []
        for i, c in enumerate(cells):
            while (r, col) in taken: col += 1
            cs, rs = max(1, c.colspan), max(1, c.rowspan)
            line.append(Placed(r, i, col, col + cs, r + rs))
            for rr in range(r, r + rs):
                for cc in range(col, col + cs): taken[(rr, cc)] = True
            col += cs
        out.append(line)
    return out

def one_label(cells):
    """True when a row holds one thing: one cell, or one with text and the others empty."""
    return sum(not c.empty for c in cells) == 1 or (len(cells) == 1)

def plan(rows, title_rows=0, note_rows=0, header_rows=0, header_cols=0, group_rows=(), repeat_rows=()):
    """-> {'title': [row numbers], 'note': [...], 'cells': {(row, index): {'th': bool, 'scope': str or None, 'headers': [(row, index)]}},
           'complex': bool}. Every cell of the rows left in the table appears in 'cells'. Empty cells are never headers."""
    n = len(rows); placed = place(rows)
    title = list(range(title_rows)); note = list(range(n - note_rows, n)) if note_rows else []
    group, repeat = sorted(set(group_rows)), sorted(set(repeat_rows))
    head = list(range(title_rows, title_rows + header_rows))
    body_first, body_end = title_rows + header_rows, n - note_rows
    for r in group + repeat:
        if not 0 <= r < n: raise Refused(f'row {r + 1} is not in the table', 'row_not_in_table', r)
    if body_first >= body_end: raise Refused('the table has too few rows for this: no data rows would be left', 'no_data_rows')
    for name, rs in (('title', title), ('note', note), ('group', group)):
        for r in rs:
            if not rows[r] or not one_label(rows[r]): raise Refused(f'row {r + 1} is named a {name} row but holds more than one thing', 'not_one_thing', r)
    for r in group + repeat:
        if not body_first <= r < body_end: raise Refused(f'row {r + 1} is outside the data rows', 'outside_data_rows', r)
    for r in group:
        if all(c.empty for c in rows[r]): raise Refused(f'row {r + 1} is named a group row but is empty', 'empty_group_row', r)
    if set(group) & set(repeat): raise Refused('a row is named both a group row and a repeated header row', 'group_and_repeat', (set(group) & set(repeat)).pop())
    for p in (x for r in title + note for x in placed[r]):
        if p.row1 - p.row > 1: raise Refused(f'row {p.row + 1} spans into the next row, so it can\'t be taken out of the table', 'removed_row_spans_down', p.row)
    for r in head:
        for p in placed[r]:
            if p.row1 > body_first: raise Refused('a header cell spans into the data rows', 'header_spans_into_data', r)
    if header_cols:
        data_rows = [r for r in range(body_first, body_end) if r not in group and r not in repeat]
        if not data_rows: raise Refused('no data rows would be left', 'no_data_rows')
        for r in data_rows:
            if max((p.col1 for p in placed[r]), default=0) <= header_cols: raise Refused('the table has too few columns for this', 'too_few_columns', r)
            for p in placed[r]:
                if p.col0 < header_cols < p.col1: raise Refused('a cell spans across the header column edge', 'span_across_header_cols', r)
    gone = set(title + note)
    for r in range(n):                          # a cell that stays must not reach into a row that leaves
        if r in gone: continue
        for p in placed[r]:
            into = [x for x in range(p.row, p.row1) if x in gone]
            if into: raise Refused(f'a cell in row {r + 1} spans into the {"title" if into[0] in title else "note"} row, so that row can\'t be taken out of the table', 'span_into_removed_row', r)
    # complex: a two-level column header, a row header spanning rows, or section rows
    colhead_spans = any(p.col1 - p.col0 > 1 for r in head for p in placed[r])
    rowhead_spans = header_cols and any(p.col0 < header_cols and p.row1 - p.row > 1 for r in range(body_first, body_end) for p in placed[r])
    is_complex = bool(group) or (header_rows > 1 and colhead_spans) or bool(rowhead_spans)
    cells = {}
    def is_row_head(p, r): return r >= body_first and p.col0 < header_cols
    cur_group = None
    for r in range(n):
        if r in gone: continue
        if r in group: cur_group = next(p for p, c in zip(placed[r], rows[r]) if not c.empty)
        for p, c in zip(placed[r], rows[r]):
            key = (r, p.index)
            if r in repeat or r in head: th = not c.empty; scope = 'Column' if not (header_cols and p.col0 < header_cols) else 'Both'
            elif r in group: th = p is cur_group or (p.row, p.index) == (cur_group.row, cur_group.index); scope = 'Column'
            elif is_row_head(p, r): th = not c.empty; scope = 'Row'
            else: th, scope = False, None
            info = {'th': th, 'scope': scope if th else None, 'headers': []}
            if is_complex and not c.empty and not th:
                hs = [(q.row, q.index) for hr_ in head for q, qc in zip(placed[hr_], rows[hr_])
                      if not qc.empty and q.col0 < p.col1 and p.col0 < q.col1]          # the column headers above it
                if header_cols:
                    for rr in range(body_first, r + 1):
                        hs += [(q.row, q.index) for q, qc in zip(placed[rr], rows[rr]) if rr not in group and rr not in repeat and not qc.empty
                               and q.col0 < header_cols and q.row <= r < q.row1]        # the row headers beside it
                if cur_group is not None: hs.append((cur_group.row, cur_group.index))
                info['headers'] = hs
            cells[key] = info
    return {'title': title, 'note': note, 'cells': cells, 'complex': is_complex}

def check_leaving(plan, caption=False, other=(), link=(), nopage=()):
    """The refusals about what a title or note row holds, which plan() can't see because they come from the tags, not the
    cells' spans (apply.py's op_tables and the review page's check both call this, in this order). caption: the table
    already has a Caption. other, link, nopage: the rows (from 0) that hold something other than cells, a link, or text
    with no page in the tag tree. A form's text that can't move (apply.py's stm_refusal) is checked only by apply.py."""
    leaving = plan['title'] + plan['note']
    for r in leaving:
        if r in other: raise Refused('a title or note row holds something other than cells', 'not_only_cells', r)
    for r in leaving:
        if r in link: raise Refused('a title or note row holds a link, so it stays in the table', 'link_in_removed_row', r)
    if plan['title'] and caption: raise Refused('the table already has a caption, so its title rows stay in the table', 'has_caption', plan['title'][0])
    for r in leaving:
        if r in nopage: raise Refused('a title or note row\'s text has no page in the tag tree, so it stays in the table', 'no_page_in_removed_row', r)

def shape_rows(n, lone, cap):
    """The rows that tell a table's shape, at most cap: always the top 4 and the bottom 2 (where a source note sits), then
    the rows holding one thing (lone: a title, a group label) in order. Below the cap it is every such row."""
    edge = {i for i in range(n) if i < 4 or i >= n - 2}
    middle = sorted(i for i in set(lone) if i not in edge and 0 <= i < n)
    return sorted(edge | set(middle[:max(0, cap - len(edge))]))
