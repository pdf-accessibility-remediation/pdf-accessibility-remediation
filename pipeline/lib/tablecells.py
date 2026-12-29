"""tablecells.py: what a table cell is made of, read from its tags: one rule for apply.py and audit.py (#82).

    tablecells.span(cell, '/ColSpan')                      -> the cell's column or row span (1 when it has none)
    tablecells.cell_empty(cell, gaptext, kids, style)       -> True when there is nothing to read in the cell
    tablecells.row_facts(row, cells, kids, page_of)         -> {'other': bool, 'link': bool, 'nopage': bool}

apply.py works on the tag tree it is changing and audit.py on the one it reads, each with its own way to list an
element's kids and to find its text and page, so those come in as functions: gaptext(cell) is the cell's text,
kids(el) its kids, style(el) its style mapped through the RoleMap, page_of(cell) its page or None. The rules are here,
once, so the review page's check (workorder_check, from the layout audit.py keeps in fulltext.json) and the executor
agree on which cells are empty and which rows can leave a table. No PDF is opened here.
"""

import pikepdf
from lib import pikeloops  # noqa: F401


def is_elem(k):
    return isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) not in ('/MCR', '/OBJR')


def is_objr(k):
    return isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/OBJR'


def is_mcr(k):
    return isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR'


def table_dicts(cell):
    a = cell.get('/A')
    return [
        d
        for d in (a if isinstance(a, pikepdf.Array) else [a] if a is not None else [])
        if isinstance(d, pikepdf.Dictionary)
    ]


def table_attr(cell, key):
    """A value from the cell's /O /Table attributes, or None."""
    return next((d[key] for d in table_dicts(cell) if str(d.get('/O')) == '/Table' and key in d), None)


def span(cell, key):
    v = table_attr(cell, key)
    try:
        return max(1, int(v)) if v is not None else 1
    except (TypeError, ValueError):
        return 1


def cell_empty(c, gaptext, kids, style):
    """Nothing to read in it: a gap between columns, say. No text, no ActualText or Alt (on it or under it), no Figure or
    Formula, no link. Such a cell never heads anything."""
    if gaptext(c).strip():
        return False
    stack = kids(c)
    while stack:
        k = stack.pop()
        if is_objr(k) or (is_elem(k) and ('/ActualText' in k or '/Alt' in k or style(k) in ('Figure', 'Formula'))):
            return False
        if is_elem(k):
            stack += kids(k)
    return '/ActualText' not in c and '/Alt' not in c


def row_facts(row, cells, kids, page_of):
    """What decides whether a row can leave its table as a title or note row (apply.py's op_tables): cells are the row's
    TD and TH. other: it holds something besides cells; link: a cell holds a link; nopage: a cell's own text is in
    the tag tree with no page to find it on (a bare MCID, or an MCR with neither /Pg nor /Stm, in a cell with no page)."""
    return {
        'other': len(cells) != len(kids(row)),
        'link': any(is_objr(k) for c in cells for k in kids(c)),
        'nopage': any(
            page_of(c) is None
            and any(isinstance(k, int) or (is_mcr(k) and '/Pg' not in k and '/Stm' not in k) for k in kids(c))
            for c in cells
        ),
    }
