"""tablegroups.py: tables of a book that look alike (#227). Local code, no AI.

A textbook repeats the same table a hundred times. Which ones are alike is told from the digest's entry alone: the number of columns, the text
of the first row, and for the examples of an additional request (lib/morepasses.py) the pattern of the first two rows.

    all_tables(digest)        the tables of the first request and those of the additional ones
    pattern(table)            each cell of the first two rows as empty, number or text: ('.9a', '.aa')
    like(table, others)       the others, the most similar first: the same pattern, then the same number of columns
    decisions(wo)             {obj: what the work order says about the table}
    groups(tables)            the tables with the same number of columns and the same first row, two or more of them
    uneven(tables, wo)        those groups in which the decisions differ, or only some of the tables have one
"""

import re

NUMBER = re.compile(r'[\W\d]*\d[\W\d]*')
KEYS = ('title_rows', 'header_rows', 'header_cols', 'note_rows', 'group_rows', 'repeat_rows', 'no_headers')


def all_tables(digest):
    return (digest.get('tables') or []) + (digest.get('tables_not_shown') or [])


def _cell(c):
    c = c.strip()
    return '.' if not c else '9' if NUMBER.fullmatch(c) else 'a'


def pattern(t):
    return tuple(''.join(_cell(c) for c in str(r).split('|')) for r in (t.get('first_rows') or [])[:2])


def like(t, others):
    p, c = pattern(t), t.get('cols')
    return sorted(
        others, key=lambda o: (pattern(o) != p, o.get('cols') != c)
    )  # a stable sort: the book's order inside each step


def decisions(wo):
    out = {}
    for d in wo.get('tables') or []:
        if isinstance(d, dict) and d.get('obj'):
            out[d['obj']] = {k: d[k] for k in KEYS if d.get(k)}
    for d in wo.get('flatten') or []:
        if isinstance(d, dict) and d.get('obj'):
            out[d['obj']] = {'flatten': d.get('why') or True}
    return out


def first_row(t):
    return ' '.join(str((t.get('first_rows') or [''])[0]).split())


def groups(tables):
    by = {}
    for t in tables:
        if re.search(r'\w', first_row(t)):
            by.setdefault((t.get('cols'), first_row(t)), []).append(t)
    return [g for g in by.values() if len(g) > 1]


def _headers(d):
    return (
        None if d is None else 'flatten' if 'flatten' in d else (d.get('header_rows') or 0, d.get('header_cols') or 0)
    )


def uneven(tables, wo):
    """[{(header rows, header columns) | 'flatten' | None: its tables}], one for each group. A group none of whose tables has a decision is not
    listed: nothing in it differs, and the tables are listed for a person as they are."""
    said, out = decisions(wo), []
    for g in groups(tables):
        kinds = {}
        for t in g:
            kinds.setdefault(_headers(said.get(t['obj'])), []).append(t)
        if len(kinds) > 1:
            out.append(kinds)
    return out
