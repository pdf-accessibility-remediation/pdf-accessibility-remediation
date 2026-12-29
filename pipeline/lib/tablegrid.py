"""tablegrid.py: who heads what in a table, from its rows' cells and the work order's reading of them. No PDF here.

    tablegrid.place(rows)           -> where each cell really sits, spans counted
    tablegrid.plan(rows, **reading) -> what apply.py's op_tables does to each row and cell, or raises Refused(why, code, row)
    tablegrid.check_leaving(plan, caption, other, link, nopage) -> raises Refused when a title or note row can't leave the table
    tablegrid.shape_rows(n, lone, cap) -> the rows audit.py shows the model (row_shapes)
    tablegrid.breaks(rows)          -> what stands at each page break of a table: repeated column names, continued titles (#227)
    tablegrid.kept_headers(rows, **reading) -> rows a reading would turn into data although they repeat its column names
    tablegrid.continues(before, after)      -> whether a table carries on the one before it, and if its column names are printed again

rows: one list per table row, one Cell(colspan, rowspan, empty) per cell, in tag order.
reading: title_rows, note_rows (counts at the top and bottom), header_rows, header_cols (counts, after the title rows),
group_rows, repeat_rows (row numbers from 0, in the whole table as tagged).

A table a screen reader can read needs each data cell tied to its headers. A Scope on the header cell is enough when the
table is a plain grid. It isn't when a column has two levels of header (a spanning "1990s" over "Men" and "Women"), when
a header column cell spans rows, or when section rows ("Moiety 1") head the rows below them: then each data cell lists its
headers by ID (WCAG 1.3.1, PDF 14.8.5.7).
"""

import re, unicodedata
from collections import namedtuple

Cell = namedtuple('Cell', 'colspan rowspan empty', defaults=(1, 1, False))
Text = namedtuple(
    'Text', 'text colspan th page', defaults=('', 1, False, None)
)  # a cell as breaks() and kept_headers() read it
Placed = namedtuple(
    'Placed', 'row index col0 col1 row1'
)  # row, index in the row; columns col0..col1-1; rows row..row1-1


class Refused(Exception):
    """The reading doesn't fit the table: the sentence (str(e)) says why, for a person. code is a short name of the kind
    (one of CODES: review/core.py TABLE_FIX holds a fix for each), row the row it is about, counted from 0, or None. The sentence
    counts rows from 1, as a person counts them on the page; the work order and `row` count from 0."""

    def __init__(self, why, code, row=None):
        super().__init__(why)
        self.code, self.row = code, row


# every kind of refusal, by code: review/core.py FIX needs a fix for each (tests/test_review_problems.py pins it)
CODES = (
    'row_not_in_table',
    'no_data_rows',
    'not_one_thing',
    'outside_data_rows',
    'empty_group_row',
    'group_and_repeat',
    'removed_row_spans_down',
    'header_spans_into_data',
    'too_few_columns',
    'span_across_header_cols',
    'span_into_removed_row',
    'not_only_cells',
    'link_in_removed_row',
    'has_caption',
    'no_page_in_removed_row',
)


def place(rows):
    """Each cell's real position: a cell starts at the first column not taken by a cell spanning down from above."""
    taken, out = {}, []
    for r, cells in enumerate(rows):
        col, line = 0, []
        for i, c in enumerate(cells):
            while (r, col) in taken:
                col += 1
            cs, rs = max(1, c.colspan), max(1, c.rowspan)
            line.append(Placed(r, i, col, col + cs, r + rs))
            for rr in range(r, r + rs):
                for cc in range(col, col + cs):
                    taken[(rr, cc)] = True
            col += cs
        out.append(line)
    return out


def one_label(cells):
    """True when a row holds one thing: one cell, or one with text and the others empty."""
    return sum(not c.empty for c in cells) == 1 or (len(cells) == 1)


def plan(rows, title_rows=0, note_rows=0, header_rows=0, header_cols=0, group_rows=(), repeat_rows=()):
    """-> {'title': [row numbers], 'note': [...], 'cells': {(row, index): {'th': bool, 'scope': str or None, 'headers': [(row, index)]}},
    'complex': bool}. Every cell of the rows left in the table appears in 'cells'. Empty cells are never headers."""
    n = len(rows)
    placed = place(rows)
    title = list(range(title_rows))
    note = list(range(n - note_rows, n)) if note_rows else []
    group, repeat = sorted(set(group_rows)), sorted(set(repeat_rows))
    head = list(range(title_rows, title_rows + header_rows))
    body_first, body_end = title_rows + header_rows, n - note_rows
    for r in group + repeat:
        if not 0 <= r < n:
            raise Refused(f'row {r + 1} is not in the table', 'row_not_in_table', r)
    if body_first >= body_end:
        raise Refused('the table has too few rows for this: no data rows would be left', 'no_data_rows')
    for name, rs in (('title', title), ('note', note), ('group', group)):
        for r in rs:
            if not rows[r] or not one_label(rows[r]):
                raise Refused(f'row {r + 1} is named a {name} row but holds more than one thing', 'not_one_thing', r)
    for r in group + repeat:
        if not body_first <= r < body_end:
            raise Refused(f'row {r + 1} is outside the data rows', 'outside_data_rows', r)
    for r in group:
        if all(c.empty for c in rows[r]):
            raise Refused(f'row {r + 1} is named a group row but is empty', 'empty_group_row', r)
    if set(group) & set(repeat):
        raise Refused(
            'a row is named both a group row and a repeated header row',
            'group_and_repeat',
            (set(group) & set(repeat)).pop(),
        )
    for p in (x for r in title + note for x in placed[r]):
        if p.row1 - p.row > 1:
            raise Refused(
                f"row {p.row + 1} spans into the next row, so it can't be taken out of the table",
                'removed_row_spans_down',
                p.row,
            )
    for r in head:
        for p in placed[r]:
            if p.row1 > body_first:
                raise Refused('a header cell spans into the data rows', 'header_spans_into_data', r)
    if header_cols:
        data_rows = [r for r in range(body_first, body_end) if r not in group and r not in repeat]
        if not data_rows:
            raise Refused('no data rows would be left', 'no_data_rows')
        for r in data_rows:
            if max((p.col1 for p in placed[r]), default=0) <= header_cols:
                raise Refused('the table has too few columns for this', 'too_few_columns', r)
            for p in placed[r]:
                if p.col0 < header_cols < p.col1:
                    raise Refused('a cell spans across the header column edge', 'span_across_header_cols', r)
    gone = set(title + note)
    for r in range(n):  # a cell that stays must not reach into a row that leaves
        if r in gone:
            continue
        for p in placed[r]:
            into = [x for x in range(p.row, p.row1) if x in gone]
            if into:
                raise Refused(
                    f"a cell in row {r + 1} spans into the {'title' if into[0] in title else 'note'} row, so that row can't be taken out of the table",
                    'span_into_removed_row',
                    r,
                )
    # complex: a two-level column header, a row header spanning rows, or section rows
    colhead_spans = any(p.col1 - p.col0 > 1 for r in head for p in placed[r])
    rowhead_spans = header_cols and any(
        p.col0 < header_cols and p.row1 - p.row > 1 for r in range(body_first, body_end) for p in placed[r]
    )
    is_complex = bool(group) or (header_rows > 1 and colhead_spans) or bool(rowhead_spans)
    cells = {}
    # #227 (Pearl): a repeated row that holds one label over the columns is the title printed again ("Table 4, continued"), not the
    # name of any column, unless the reading's own header rows hold such a label too (a spanning "1990s", repeated with the rest)
    span_label = lambda r: one_label(rows[r]) and any(
        p.col1 - p.col0 > 1 and not c.empty for p, c in zip(placed[r], rows[r])
    )
    titles = {r for r in repeat if span_label(r) and not any(span_label(x) for x in head)}

    def is_row_head(p, r):
        return r >= body_first and p.col0 < header_cols

    cur_group = None
    for r in range(n):
        if r in gone:
            continue
        if r in group:
            cur_group = next(p for p, c in zip(placed[r], rows[r]) if not c.empty)
        for p, c in zip(placed[r], rows[r]):
            key = (r, p.index)
            if r in titles:
                th, scope = False, None
            elif r in repeat or r in head:
                th = not c.empty
                scope = 'Column' if not (header_cols and p.col0 < header_cols) else 'Both'
            elif r in group:
                th = p is cur_group or (p.row, p.index) == (cur_group.row, cur_group.index)
                scope = 'Column'
            elif is_row_head(p, r):
                th = not c.empty
                scope = 'Row'
            else:
                th, scope = False, None
            info = {'th': th, 'scope': scope if th else None, 'headers': []}
            if is_complex and not c.empty and not th and r not in titles:
                hs = [
                    (q.row, q.index)
                    for hr_ in head
                    for q, qc in zip(placed[hr_], rows[hr_])
                    if not qc.empty and q.col0 < p.col1 and p.col0 < q.col1
                ]  # the column headers above it
                if header_cols:
                    for rr in range(body_first, r + 1):
                        hs += [
                            (q.row, q.index)
                            for q, qc in zip(placed[rr], rows[rr])
                            if rr not in group
                            and rr not in repeat
                            and not qc.empty
                            and q.col0 < header_cols
                            and q.row <= r < q.row1
                        ]  # the row headers beside it
                if cur_group is not None:
                    hs.append((cur_group.row, cur_group.index))
                info['headers'] = hs
            cells[key] = info
    return {'title': title, 'note': note, 'cells': cells, 'complex': is_complex, 'continued_titles': sorted(titles)}


def check_leaving(plan, caption=False, other=(), link=(), nopage=()):
    """The refusals about what a title or note row holds, which plan() can't see because they come from the tags, not the
    cells' spans (apply.py's op_tables and the review page's check both call this, in this order). caption: the table
    already has a Caption. other, link, nopage: the rows (from 0) that hold something other than cells, a link, or text
    with no page in the tag tree. A form's text that can't move (apply.py's stm_refusal) is checked only by apply.py."""
    leaving = plan['title'] + plan['note']
    for r in leaving:
        if r in other:
            raise Refused('a title or note row holds something other than cells', 'not_only_cells', r)
    for r in leaving:
        if r in link:
            raise Refused('a title or note row holds a link, so it stays in the table', 'link_in_removed_row', r)
    if plan['title'] and caption:
        raise Refused(
            'the table already has a caption, so its title rows stay in the table', 'has_caption', plan['title'][0]
        )
    for r in leaving:
        if r in nopage:
            raise Refused(
                "a title or note row's text has no page in the tag tree, so it stays in the table",
                'no_page_in_removed_row',
                r,
            )


def shape_rows(n, lone, cap):
    """The rows that tell a table's shape, at most cap: always the top 4 and the bottom 2 (where a source note sits), then
    the rows holding one thing (lone: a title, a group label) in order. Below the cap it is every such row."""
    edge = {i for i in range(n) if i < 4 or i >= n - 2}
    middle = sorted(i for i in set(lone) if i not in edge and 0 <= i < n)
    return sorted(edge | set(middle[: max(0, cap - len(edge))]))


# ---- page breaks (#227): what a table says again at the top of a page, read from its cells' text
OPENING = 4  # the rows at the top that can hold a title and column names
_norm = lambda t: re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', t or '')).strip().casefold()
CONTINUED = re.compile(r'\bcontin(ued|uation)\b|\bcont[’\'.]?d\b|\(cont\.?\)', re.I)
_plain = lambda t: re.sub(r'[\W_]+', ' ', CONTINUED.sub(' ', _norm(t))).strip()


def signature(row):
    """The filled cells of a row with their columns: two rows with the same one say the same thing in the same columns."""
    out, col = [], 0
    for c in row:
        if _norm(c.text):
            out.append((col, max(1, c.colspan), _norm(c.text)))
        col += max(1, c.colspan)
    return tuple(out)


def page_of(row):
    return next((c.page for c in row if c.page), None)


def break_rows(rows):
    """The first row of every page after the table's first, in order. A row with no page of its own belongs to the page before it."""
    out, at = [], None
    for r, row in enumerate(rows):
        p = page_of(row)
        if p is not None and at is not None and p != at:
            out.append(r)
        at = p if p is not None else at
    return out


def breaks(rows):
    """rows: one list of Text per row. -> {'opens': {row: page}, 'repeats': {row: the opening row it repeats}, 'titles': [rows]}.
    repeats: a row with two or more filled cells, equal column by column to one of the first rows, that stands at the top of a page (only
    such rows and continued titles above it there) or is tagged as headers throughout. The same words anywhere else may be ordinary data,
    so they are not listed. titles: a row holding one label at the top of a page that says "continued", or that repeats the table's own
    title row, or that stands right above the repeated column names."""
    sig = [signature(r) for r in rows]
    opens = {r: page_of(rows[r]) for r in break_rows(rows)}
    repeats, titles = {}, []
    first, top = (
        {},
        range(min(OPENING, next(iter(opens), len(rows)), len(rows))),
    )  # the opening rows, all on the table's first page
    for r in top:
        if len(sig[r]) > 1:
            first.setdefault(sig[r], r)
    top_titles = {_plain(sig[r][0][2]) for r in top if len(sig[r]) == 1} - {''}
    for b in opens:
        r, above = b, []
        while r < len(rows) and (r == b or r not in opens):
            if len(sig[r]) > 1 and sig[r] in first:
                repeats[r] = first[sig[r]]
            elif len(sig[r]) == 1 and not (r in repeats) and len(above) < 3:
                above.append(r)
            elif sig[r]:
                break
            r += 1
        names = [x for x in repeats if b <= x < r]
        titles += [
            x
            for x in above
            if CONTINUED.search(sig[x][0][2]) or _plain(sig[x][0][2]) in top_titles or (names and x < min(names))
        ]
    for r in range(len(rows)):
        if r in repeats or len(sig[r]) < 2 or sig[r] not in first or r <= first[sig[r]]:
            continue
        if all(c.th for c in rows[r] if _norm(c.text)):
            repeats[r] = first[sig[r]]
    return {'opens': opens, 'repeats': dict(sorted(repeats.items())), 'titles': sorted(titles)}


def kept_headers(rows, title_rows=0, header_rows=0, note_rows=0, group_rows=(), repeat_rows=(), **_):
    """(keep, ask): body rows a reading doesn't name that say the same as one of its own header rows. keep: at the top of a page, or tagged
    as headers in the file: they stay headers. ask: the same words in the middle of a page, not tagged: data or names, a person decides.
    A reading with no header rows keeps none (a table may begin with data)."""
    sig = [signature(r) for r in rows]
    head = {sig[r] for r in range(title_rows, min(len(rows), title_rows + header_rows)) if len(sig[r]) > 1}
    named = set(group_rows or ()) | set(repeat_rows or ())
    again = breaks(rows)['repeats']
    keep, ask = [], []
    for r in range(title_rows + header_rows, len(rows) - note_rows):
        if r not in named and sig[r] in head:
            (keep if r in again else ask).append(r)
    return keep, ask


def continues(before, after):
    """Does the table `after` carry on `before`? Both are lists of Text rows in reading order. -> None, or {'names': 'repeated' | 'none'}:
    it starts on the page after the other's last one, with as many columns, so it MAY carry on; only the page can settle it. names: whether
    one of its first rows repeats the other's column names. With 'none', its first row may be data, whatever it is tagged as."""
    if not before or not after:
        return None
    width = lambda rows: max((sum(max(1, c.colspan) for c in r) for r in rows), default=0)
    last = next((p for p in (page_of(r) for r in reversed(before)) if p), None)
    first = next((p for p in (page_of(r) for r in after) if p), None)
    if last is None or first is None or first != last + 1 or width(before) != width(after) or width(after) < 2:
        return None
    # one name in its own column is enough: such tables often change a word or two ("Objective" / "Objectives", "Criterion 1" / "Criterion 2")
    cells = lambda r: {(c, _plain(t).removesuffix('s')) for c, _, t in signature(r) if re.search(r'[^\W\d_]{2}', t)}
    names = next((cells(r) for r in before[:OPENING] if len(signature(r)) > 1), set())
    return {'names': 'repeated' if any(names & cells(r) for r in after[:OPENING] if len(signature(r)) > 1) else 'none'}
