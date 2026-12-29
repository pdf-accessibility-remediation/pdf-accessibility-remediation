"""flatgroups.py (#227, 319): the tables and lists that the AI converted to text, in groups for the review page. Local code, no AI.

A textbook can hold a thousand tables that are only a way of setting its dialogues, and each is a decision of its own. A person looks at ten at a time
and approves those looked at together. Each approval is the one that a card of its own would give, so nothing here is written into the work order.

    groups(items, digest)       the groups of five or more: tables with as many columns, and the lists. [{id, kind, cols, rows: [[item, size, reason]]}]
    like_table(table)           why this looks like a real table, in words, or None
    like_list(entry)            the same for a list
    Tree(pdf, pages, page_no)   .parts(obj): what a screen reader reads, one part after the other, each with its place on the page

`reason` marks a row that stands first in its group and isn't ticked beforehand. Each sign was measured on the tables and lists that the AI kept and
on those it made text (handoff/227-deferrals/319b); one that didn't separate them is not here: how many cells are filled, or a filled first row.
"""

import re
from lib import gaptext, tablegroups

MIN = 5  # alike decisions that make a group
LONGEST = 60  # characters: a longer cell of the first row is a sentence, not a column name
NAMES, NUMBERS, SHORT = (
    'its first row looks like column names',
    'one of its columns holds only numbers',
    'one of its columns holds only short entries',
)
SAME, COUNTED = (
    'the entries of its first column begin with the same word',
    'its entries are numbered one after the other',
)

SENTENCE = re.compile(r'[.?!…:;,]["”’\')]*$')
WORD = re.compile(r'[^\W\d_]{2}')
AMOUNT = re.compile(r'[$€£]?[-–(]?\d[\d.,/–-]*\s?%?\)?\*?')
FIGURE = re.compile(r'[\d.\-–]{1,6}')
START = re.compile(r'[-–• ]*([^\W\d_]{4,})')
LABEL = re.compile(r'\W{0,2}(\d{1,3}|[a-zA-Z])[.)\]:]?\s')


def _cells(row):
    """A row's cells. A long row is shortened in the digest, and the cell where it was cut is left out."""
    row = str(row or '')
    return [c.strip() for c in (row.rsplit('|', 1)[0] if row.endswith('…') else row).split('|')]


def _names(t):
    """The first row holds a short text in every cell, as column names do. Three or more names may leave cells empty and hold years."""
    rows = t.get('first_rows') or []
    first = _cells(rows[0]) if rows else []
    if len(rows) > 1 and sum(map(bool, first)) == 1:
        first = _cells(rows[1])  # a title over the whole table
    full = [c for c in first if c]
    if (t.get('rows') or 0) < 2 or len(full) < 2:
        return False
    named = [bool(WORD.search(c)) and len(c) <= LONGEST and not SENTENCE.search(c) for c in full]
    return (
        len(full) == len(first)
        and all(named)
        or len(full) > 2
        and named[0]
        and all(n or FIGURE.fullmatch(c) for n, c in zip(named, full))
    )


def _column(t, of_kind):
    """A column after the first one with three or more entries, in half the rows or more, four fifths of them of one kind."""
    body = [_cells(s.get('text')) for s in (t.get('row_shapes') or [])[1:]]
    for c in range(1, t.get('cols') or 0):
        there = [r[c] for r in body if c < len(r)]
        full = [x for x in there if x]
        if len(full) >= 3 and 2 * len(full) >= len(there) and 5 * sum(bool(of_kind(x)) for x in full) >= 4 * len(full):
            return True
    return False


def _same_word(t):
    """Four fifths of the first column's entries begin with the same word of four letters or more ("Lesson 1", "Lesson 2"), an "s" at its end aside."""
    first = [c for c in (_cells(s.get('text'))[0] for s in t.get('row_shapes') or []) if c]
    words = [m[1].lower().removesuffix('s') for m in map(START.match, first) if m]
    return len(first) >= 2 and any(5 * words.count(w) >= 4 * len(first) for w in set(words))


def like_table(t):
    return (
        SAME
        if _same_word(t)
        else NAMES
        if _names(t)
        else NUMBERS
        if _column(t, AMOUNT.fullmatch)
        else SHORT
        if _column(t, lambda x: len(x) <= 3)
        else None
    )


def like_list(x):
    if x.get('items_are'):
        return None  # captions, rows of numbers, years (lib/listrule.py): rarely kept as a list
    at = [LABEL.match(str(s)) for s in (x.get('first_items') or [])[:2]]
    if (x.get('items') or 0) < 3 or len(at) < 2 or not all(at):
        return None
    a, b = [int(m[1]) if m[1].isdigit() else ord(m[1]) for m in at]
    return COUNTED if b == a + 1 and at[0][1].isdigit() == at[1][1].isdigit() else None


def groups(items, digest):
    tables = {t.get('obj'): (n, t) for n, t in enumerate(tablegroups.all_tables(digest))}
    lists = {x.get('obj'): (n, x) for n, x in enumerate(digest.get('lists') or [])}
    by = {}
    for it in items:
        if it.get('key') != 'flatten' or not isinstance(it.get('ai'), dict):
            continue
        obj = it['ai'].get('obj')
        if obj in tables:
            n, t = tables[obj]
            by.setdefault(('table', t.get('cols') or 0), []).append((n, it, t.get('rows') or 0, like_table(t)))
        elif obj in lists:
            n, x = lists[obj]
            by.setdefault(('list', 0), []).append((n, it, x.get('items') or 0, like_list(x)))
    order = lambda r: (
        r[3] is None,
        r[1].get('page') or 1e9,
        r[0],
    )  # what looks like a real table first, then as in the book
    return [
        {
            'id': f'{kind}-{cols}',
            'kind': kind,
            'cols': cols,
            'rows': [[it['id'], size, why] for _, it, size, why in sorted(rows, key=order)],
        }
        for (kind, cols), rows in sorted(by.items(), key=lambda g: (g[0][0] == 'list', -len(g[1]), g[0]))
        if len(rows) >= MIN
    ]


# ------------------------------------------------------------------ what is read, and where it stands
class Tree:
    """pdf: the open pikepdf file. pages: lib/plpages.py's. page_no: {a page's object number: its number}."""

    def __init__(self, pdf, pages, page_no):
        self.pdf, self.pages, self.page_no = pdf, pages, page_no
        roles = pdf.Root.StructTreeRoot.get('/RoleMap') or {}
        self.roles = {str(k)[1:]: str(v)[1:] for k, v in roles.items()}
        self._runs = {}

    def _style(self, n):
        s, seen = str(n.get('/S', ''))[1:], set()
        while s in self.roles and s not in seen:
            seen.add(s)
            s = self.roles[s]
        return s

    def _chars(self, page, stream, mcid):
        if page not in self._runs:
            by = self._runs[page] = {}
            for c in self.pages[page - 1].chars:
                if c.get('mcid') is not None:
                    by.setdefault((c.get('mcs'), c['mcid']), []).append(c)
        return self._runs[page].get((stream, mcid), [])

    def parts(self, obj):
        """[{page, text, box}], a new part at each cell and each list entry, in the order of the tags, which stays when they become paragraphs."""
        import pikepdf
        from lib import pikeloops  # noqa: F401

        top = self.pdf.get_object(tuple(map(int, obj.split())))
        n, page = top, None
        while page is None and isinstance(n, pikepdf.Dictionary):  # the page a tag above it names
            if '/Pg' in n:
                page = self.page_no.get(n.Pg.objgen[0])
            n = n.get('/P')
        got = [[]]  # for each part its runs: [page, characters, None or what is said instead]

        def walk(n, page, depth, instead):
            if '/Pg' in n:
                page = self.page_no.get(n.Pg.objgen[0], page)
            if self._style(n) in ('TD', 'TH', 'LI'):
                got.append([])
            if instead is None and '/ActualText' in n:
                got[-1].append((page, [], str(n.ActualText)))
                instead = ''
            ks = n.get('/K')
            for k in [] if ks is None else ks if isinstance(ks, pikepdf.Array) else [ks]:
                if isinstance(k, int):
                    got[-1].append((page, self._chars(page, None, k), instead))
                elif not isinstance(k, pikepdf.Dictionary) or str(k.get('/Type')) == '/OBJR':
                    continue
                elif str(k.get('/Type')) == '/MCR':
                    at = self.page_no.get(k.Pg.objgen[0], page) if '/Pg' in k else page
                    got[-1].append(
                        (at, self._chars(at, k.Stm.objgen[0] if '/Stm' in k else None, int(k.MCID)), instead)
                    )
                elif depth < 40:
                    walk(k, page, depth + 1, instead)

        walk(top, page, 0, None)
        return [p for p in map(self._part, got) if p]

    def _part(self, runs):
        words, line = [], []

        def end():
            words.append(gaptext.gap_text(line, lambda n: self.pages[n - 1].chars))
            line.clear()

        for _, chars, instead in runs:
            if instead is None:
                line.extend(chars)
            else:
                end()
                words.append(instead)
        end()
        text = re.sub(r'\s+', ' ', ' '.join(words)).strip()
        ink = [(p, c) for p, chars, _ in runs for c in chars if c['text'].strip()]
        if not text or not ink:
            return None
        page = ink[0][0]
        ink = [c for p, c in ink if p == page]  # a cell that runs over a page break: where it starts
        return {
            'page': page,
            'text': text,
            'box': [
                round(f(c[k] for c in ink), 1) for f, k in ((min, 'x0'), (min, 'top'), (max, 'x1'), (max, 'bottom'))
            ],
        }
