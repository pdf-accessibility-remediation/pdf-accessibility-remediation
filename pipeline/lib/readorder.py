"""readorder.py: the reading-order rules shared by audit.py, apply.py, verify.py and the review page. No PDF library:
it works on plain entries and on callables the caller passes, so each script keeps its own tree walk.

    from lib import readorder
    readorder.is_container(style, mapped)          # a tag the order is shown and checked over (Sect, Story, Div, …)
    readorder.line(style, first, last, depth, text) / readorder.parse_line(s)   # the digest's one-line form, and back
    readorder.out_of_order(entries)                # the entries read away from their printed place
    readorder.where(row)                           # where one of them is read, in words (review page, report)
    readorder.ranges(pages)                        # an entry's pages as ranges, so the pages it skips are known
    readorder.read_late(entries)                   # small entries read well after their page, inside a longer one's span
    readorder.section_move(root, groups, firsts, span, a, b, before)   # the move_section match (apply.py, review page)
    readorder.moves(wo)                            # a work order's section moves as a list (one object, or a list of them)
    readorder.page_jumps(seq)                      # pages whose text, in tag order, jumps back up a column (audit, verify)
    readorder.read_across(seq)                     # pages in columns whose text is read straight across them (audit, verify)
    readorder.across(blocks)                       # the same measure for one page's blocks (lib/colorder.py, intake)
    readorder.in_order(seq, apart)                 # pages in columns whose text is read in column order, with nothing left to doubt (verify)
    readorder.in_columns(rows, blocks)             # a page's printed lines in the order its text is read (audit, the digest's page text)

An entry is {id, parent, style, first, last, ranges, depth, text, skip}: one container, in tree order (a parent before its
children). parent is the id of the nearest container above it (None at the top). first/last are its PDF pages (None
when it holds no marked content); ranges, the pages between them that do hold some of it, [[first, last], …] (#227;
missing in older audits and the digest's lines: which pages it skips is then not known). skip marks content placed where
it is referred to, not where it is printed.
"""

import re

GROUPING = {'Sect', 'Art', 'Part', 'Story', 'Article'}  # what apply.py treats as a section (and moves)
PLACED_ELSEWHERE = ('Note', 'Figure', 'Caption')  # placed where they are referred to: never out of order
MAX_MOVES = 3  # section moves one work order may hold
SKIPPED = 3  # _skipped: a section of so many pages, and so many pages read after the ones skipped
LINE = re.compile(r'^(\S+) pp(\d+)-(\d+) depth(\d+): (.*)$', re.S)


def is_container(style, mapped):
    """A section (GROUPING) or a Div: the tags a reading order is listed by."""
    return style in GROUPING or mapped in GROUPING or style == 'Div' or mapped == 'Div'


def skip(mapped, kid_types):
    """True for a container that holds content placed where it is referred to (a Div around a figure or a note)."""
    return mapped == 'Div' and any(t in PLACED_ELSEWHERE for t in kid_types)


def line(style, first, last, depth, text):
    """The digest's form of one entry (digest.reading_order). audit.py writes it; parse_line reads it back."""
    return f'{style} pp{first}-{last} depth{depth}: {text}'


def parse_line(s, i=0):
    """An entry from a digest line, for runs audited before fulltext.json held the order. The parent is not in the line:
    it is taken as the nearest earlier entry with a smaller depth (set by parse_lines). A line that does not match is
    kept with no pages, so it is shown and never flagged."""
    m = LINE.match(s or '')
    if not m:
        return {
            'id': f'line:{i}',
            'parent': None,
            'style': None,
            'first': None,
            'last': None,
            'depth': 0,
            'text': s,
            'skip': False,
        }
    return {
        'id': f'line:{i}',
        'parent': None,
        'style': m[1],
        'first': int(m[2]),
        'last': int(m[3]),
        'depth': int(m[4]),
        'text': m[5],
        'skip': False,
    }


def parse_lines(lines):
    es = [parse_line(s, i) for i, s in enumerate(lines or [])]
    for i, e in enumerate(es):
        e['parent'] = next((es[j]['id'] for j in range(i - 1, -1, -1) if es[j]['depth'] < e['depth']), None)
    return es


def ranges(pages):
    """Pages as [[first, last], …], in order: an entry's ranges."""
    out = []
    for p in sorted(set(pages)):
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


def joined(a, b):
    """The ranges of two entries' pages together."""
    return ranges(p for x, y in [*(a or []), *(b or [])] for p in range(x, y + 1))


def _backbone(sib):
    """Indexes of the heaviest run of siblings whose first pages never go back, weighted by the pages each covers:
    what reads in printed order. The rest are what is out of place. Ties go to the earliest entries."""
    if not sib:
        return set()
    pages = sorted({e['first'] for e in sib})
    rank = {p: k + 1 for k, p in enumerate(pages)}
    tree = [None] * (
        len(pages) + 1
    )  # Fenwick tree over first pages: the best (weight, -index) ending at or below a page
    best, prev = [], []
    for i, e in enumerate(sib):
        k, top = rank[e['first']], None
        while k > 0:
            if tree[k] is not None and (top is None or tree[k] > top):
                top = tree[k]
            k -= k & -k
        best.append(e['last'] - e['first'] + 1 + (top[0] if top else 0))
        prev.append(-top[1] if top else None)
        k = rank[e['first']]
        while k <= len(pages):
            if tree[k] is None or (best[i], -i) > tree[k]:
                tree[k] = (best[i], -i)
            k += k & -k
    i = max(range(len(sib)), key=lambda k: (best[k], -k))
    keep = set()
    while i is not None:
        keep.add(i)
        i = prev[i]
    return keep


def _skipped(sib):
    """{index: (page before, page after, last page)} of the siblings printed inside pages that a sibling read before them skips,
    such as notes read after the index they stand in front of (#227). Their first pages go up, so _backbone sees nothing. Only a
    section of SKIPPED pages or more, and only when the earlier one goes on over so many pages after them: pages that hold some
    of it, so a story with a picture here and there doesn't put the chapters between them out of place."""
    out, gaps = {}, []
    for i, e in enumerate(sib):
        rs = e.get('ranges') or []
        if e['last'] - e['first'] + 1 >= SKIPPED:
            hit = next((g for g in gaps if g[0] < e['first'] and e['last'] < g[1]), None)
            if hit:
                out[i] = hit
        gaps += [
            (a[1], b[0], e['last'])
            for k, (a, b) in enumerate(zip(rs, rs[1:]), 1)
            if sum(y - x + 1 for x, y in rs[k:]) >= SKIPPED
        ]
    return out


def out_of_order(entries):
    """Entries read away from their printed place: among the siblings under one container, those outside the longest
    run that reads in page order (most pages covered), and those printed inside pages an earlier one skips (_skipped). A child
    is never compared with its parent, and skipped entries or entries with no pages are left out. Returns [{i, first, last, prev,
    next}] in tree order: i is the entry's index, prev the last page of the in-order sibling read just before it, next the first
    page of the one just after (None at either end). A row of _skipped also has after, the last page of the sibling read before
    it, and its prev and next are the pages it is printed between."""
    groups = {}
    for i, e in enumerate(entries):
        if e.get('first') is not None and not e.get('skip'):
            groups.setdefault(e.get('parent'), []).append(i)
    out = []
    for idx in groups.values():
        sib = [entries[i] for i in idx]
        keep = _backbone(sib)
        late = _skipped(sib)
        for k, i in enumerate(idx):
            row = {'i': i, 'first': entries[i]['first'], 'last': entries[i]['last']}
            if k in keep:
                if k in late:
                    out.append({**row, 'prev': late[k][0], 'next': late[k][1], 'after': late[k][2]})
                continue
            before = [entries[idx[j]] for j in sorted(keep) if j < k]
            after = [entries[idx[j]] for j in sorted(keep) if j > k]
            out.append(
                {**row, 'prev': before[-1]['last'] if before else None, 'next': after[0]['first'] if after else None}
            )
    return sorted(out, key=lambda x: x['i'])


def where(x, pg='PDF {}'.format):
    """Where the section of an out_of_order row is read, in words: 'read between PDF 3 and PDF 22'. pg: a page in words."""
    a, b = x.get('prev'), x.get('next')
    if x.get('after') is not None:
        return f'read after {pg(x["after"])}, not between {pg(a)} and {pg(b)} where it is printed'
    return 'read ' + (
        f'between {pg(a)} and {pg(b)}'
        if a is not None and b is not None
        else f'after {pg(a)}'
        if a is not None
        else f'before {pg(b)}'
    )


# ---- the order inside a page (#227): text runs, the blocks they stand in, and the page's columns
INLINE = {
    'Span',
    'Link',
    'Reference',
    'Quote',
    'Code',
    'Em',
    'Strong',
    'Sub',
    'Annot',
    'Lbl',
    'Ruby',
    'RB',
    'RT',
    'RP',
    'Warichu',
    'WT',
    'WP',
}
LISTS = {'L', 'TOC'}  # a list is one block, with everything in it
SIDE = 3  # two boxes stand beside each other when they overlap by no more than this across
WIDE = 0.6  # a block wider than this share of the text runs over the columns
BODY = 40  # a block with fewer characters is a label, a number or a heading, not column text
ENTRIES = 5  # so many short entries read after the column on their right are a page read across
UPRIGHT, STEPS = 0.7, 20  # text is read across the page when at least this share of its letter steps go across
APART = 0.2  # in_order: at most this share of a page's tagged text may be text the order check leaves out
GUTTER, PIECE = (
    0.65,
    5,
)  # a space wider than GUTTER times the type size ends a piece of a line (a typewriter's word space is 0.6); a piece of column text is at least PIECE times it wide
LINES = 3  # two lines of one column that follow each other are at most LINES times the type size apart (double spacing is about 2.4)


def block(above, mapped, me):
    """The block a tag's text belongs to, for a walk down the tree: (id, type). above is the parent's block (None at the
    top), me the tag's own id. A tag inside a line, and everything in a list, belongs to the block around it."""
    return above if above and (mapped in INLINE or above[1] in LISTS) and mapped != 'Table' else (me, mapped)


class Run:
    """One marked text run: its first character (top, x0, size), the box and the number of its characters, and how many of
    its letter steps go across or down the page. pieces: its lines, cut where a space is as wide as a gap between columns, each
    [x0, middle, x1, size]. tag is the block it belongs to, table says it stands in a table and number that a contents entry's page
    number starts in it (entry_number); the caller sets them."""

    __slots__ = ('top', 'x0', 'size', 'box', 'n', 'across', 'down', 'last', 'pieces', 'tag', 'table', 'number')

    def __init__(self):
        self.top = self.x0 = self.size = self.box = self.last = self.tag = None
        self.n = self.across = self.down = 0
        self.pieces = []
        self.table = self.number = False

    def add(self, c):
        x0, top, x1, bottom = c['x0'], c['top'], c['x1'], c['bottom']
        b = self.box
        if b is None:
            self.top, self.x0, self.size, self.box = top, x0, c['size'], [x0, top, x1, bottom]
        elif c['text'].strip():
            b[0], b[1], b[2], b[3] = min(b[0], x0), min(b[1], top), max(b[2], x1), max(b[3], bottom)
        if not c['text'].strip():
            return
        self.n += 1
        if self.last:
            dx, dy = abs(x0 - self.last[0]), abs(top - self.last[1])
            if max(dx, dy) >= 0.5:
                if dx > dy:
                    self.across += 1
                else:
                    self.down += 1
        self.last = (x0, top)
        mid, size, q = (top + bottom) / 2, max(c['size'], 6), self.pieces[-1] if self.pieces else None
        if q and abs(mid - q[1]) <= size / 2 and -size <= x0 - q[2] <= GUTTER * size:
            q[2] = max(q[2], x1)
        else:
            self.pieces.append([x0, mid, x1, size])


def of_chars(chars):
    """The Run of these characters."""
    r = Run()
    for c in chars:
        r.add(c)
    return r


class Block:
    """A block of a page: its box [x0, top, x1, bottom] and its number of characters."""

    __slots__ = ('box', 'n')

    def __init__(self, box, n):
        self.box, self.n = list(box), n


def _up(a, b):
    return b.top < a.top - 2 * max(a.size, 6)  # run b starts more than two lines above run a


def blocks(runs):
    """(Blocks, the block of each run) of one page's runs, in tag order. A tag that runs on from the foot of one column to
    the top of the next is a block in each: the step goes up to a place right of all it has read in this column."""
    out, at, cur, last = [], [], {}, {}
    for r in runs:
        b, x = cur.get(r.tag), r.box
        if b is None or (_up(last[r.tag], r) and x[0] >= b.box[2] - SIDE):
            b = cur[r.tag] = Block(x, 0)
            out.append(b)
        b.n += r.n
        b.box = [min(b.box[0], x[0]), min(b.box[1], x[1]), max(b.box[2], x[2]), max(b.box[3], x[3])]
        last[r.tag] = r
        at.append(b)
    return out, at


def beside(a, b):
    """Block a stands left of block b, at the same height."""
    a, b = a.box, b.box
    return a[2] <= b[0] + SIDE and min(a[3], b[3]) - max(a[1], b[1]) > min(20, 0.5 * min(a[3] - a[1], b[3] - b[1]))


def _over(a, b):
    """The blocks a and b stand above each other: they share more than half of the narrower one's width."""
    a, b = a.box, b.box
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.5 * min(a[2] - a[0], b[2] - b[0])


def columns(bs):
    """(the blocks of column text, the blocks over the full width) of a page in columns, or None: column blocks stand beside
    each other and hold at least half of the page's text. A short block (a caption's number, a heading) doesn't count."""
    body = [b for b in bs if b.n >= BODY]
    if len(body) < 3:
        return None
    limit = WIDE * (max(b.box[2] for b in body) - min(b.box[0] for b in body))
    narrow = [b for b in body if b.box[2] - b.box[0] <= limit]
    wide = [b for b in body if b.box[2] - b.box[0] > limit]
    if sum(b.n for b in narrow) * 2 < sum(b.n for b in body) or not any(beside(a, b) for a in narrow for b in narrow):
        return None
    return narrow, wide


def across(bs):
    """How far a page in columns, its blocks in reading order, is read across them: (late, back), or None when the page has
    no columns. late: the column blocks read after one that stands right of them, a caption alone in its column left out; on a
    page of short entries (an index, a glossary) those entries, from ENTRIES up. back: the steps from a column to one left of
    it, with no full-width block between."""
    cols = columns(bs)
    if cols is None:
        return None
    narrow, wide = cols
    mid = lambda b: (b.box[1] + b.box[3]) / 2
    after = lambda xs: [b for i, b in enumerate(xs) if any(beside(b, a) for a in xs[:i])]
    tall = max(b.box[3] for b in narrow) - min(b.box[1] for b in narrow)
    late = sum(
        1 for b in after(narrow) if b.box[3] - b.box[1] >= tall / 4 or any(c is not b and _over(b, c) for c in narrow)
    )
    if not late:
        limit = max(b.box[2] - b.box[0] for b in narrow)
        late = len(after([b for b in bs if b.n >= 4 and b.box[2] - b.box[0] <= limit]))
        late = late if late >= ENTRIES else 0
    back = 0
    for a, b in zip(narrow, narrow[1:]):
        if b.box[2] > a.box[0] + SIDE:
            continue
        lo, hi = sorted((mid(a), mid(b)))
        back += not any(lo < mid(w) < hi for w in wide)
    return late, back


def turned(across_, down):
    """The text runs down or up the page, not across it (a page printed sideways, vertical Chinese or Japanese)."""
    return across_ + down >= STEPS and across_ < UPRIGHT * (across_ + down)


def _jumps(s):
    """How many jumps (page_jumps) the runs of one page make."""
    up, at = 0, blocks(s)[1]
    for a, b, p, q in zip(s, s[1:], at, at[1:]):
        if b.number or not _up(a, b) or abs(b.x0 - a.x0) >= 72:
            continue
        if p is not q:
            if a.tag == b.tag or not _over(p, q):
                continue  # the same tag, on in its next column; or another column
        up += 1
    return up


def page_jumps(seq):
    """seq: {page: [Run of each tagged text run, in tag-tree order]}, leaving out runs in PLACED_ELSEWHERE tags. A jump is
    a run that starts more than two lines above the previous one (twice its size, at least 6 pt) in the same column: within
    72 pt across, in the same block or in two blocks that stand above each other. The step from the foot of a column to the top
    of the next is no jump, nor is the step back to a contents entry's own page number, read after the lines under its title.
    Pages with 2+ jumps: [{page, jumps_up, runs}], most jumps first."""
    ro = []
    for p, s in sorted(seq.items()):
        up = _jumps(s)
        if up >= 2:
            ro.append({'page': p, 'jumps_up': up, 'runs': len(s)})
    return sorted(ro, key=lambda x: -x['jumps_up'])


def read_across(seq):
    """seq as for page_jumps. The pages in columns that are read across them: a block of one column comes after a block that
    stands right of it. Tables are left out, and pages whose text runs sideways or down. [{page, blocks}]: how many blocks
    come late, most first."""
    out = []
    for p, s in sorted(seq.items()):
        s = [r for r in s if not r.table]
        if turned(sum(r.across for r in s), sum(r.down for r in s)):
            continue
        got = across(blocks(s)[0])
        if got and got[0]:
            out.append({'page': p, 'blocks': got[0]})
    return sorted(out, key=lambda x: -x['blocks'])


def _mixed(s):
    """A tag reads straight across two columns: on two or more lines it goes on at the same height past the same gap, with
    text of PIECE times the type size or more on both sides (a number or a label is no column). Where one column is set a
    little lower, the tag goes over the gap and back on its way down instead. A tag that goes down a column first and then on
    in the next does neither."""
    gaps, last = [], {}
    wide = lambda *ps: min(p[2] - p[0] for p in ps) >= PIECE * max(p[3] for p in ps)
    level = lambda a, b: abs(a[1] - b[1]) <= max(a[3], b[3]) / 2
    for r in s:
        for q in r.pieces:
            n, o = last.get(r.tag, (None, None))
            last[r.tag] = o, q
            if o is None or not wide(o, q):
                continue
            if level(o, q):
                a, b = sorted((o, q))
                gaps.append((a[2], b[0]))
            elif (
                n and n[1] < o[1] < q[1] <= n[1] + LINES * max(n[3], q[3]) and not level(n, o)
            ):  # o stands beside the two lines n and q
                gaps.append((max(n[2], q[2]), o[0]) if o[0] > n[0] else (o[2], min(n[0], q[0])))
    return any(min(a[1], b[1]) > max(a[0], b[0]) for i, a in enumerate(gaps) for b in gaps[:i])


def in_order(seq, apart=None):
    """seq as for page_jumps. (The pages in columns whose text is read in column order, the other pages in columns). On the
    first nothing is left to doubt, so that no person has to look at the order there: no block comes late or goes back (across),
    no jump at all inside a column, the text is not turned, and no tag reads straight across two columns. A page where the text
    left out of this check (tables, and apart: {page: characters in PLACED_ELSEWHERE tags}) is over APART of the tagged text can't
    be judged. A page of the second list is not known to be wrong, and one in neither list may still hold columns that were not found."""
    fine, other = [], []
    for p, s in sorted(seq.items()):
        body = [r for r in s if not r.table]
        got = across(blocks(body)[0])
        if got is None:
            continue
        n = sum(r.n for r in s) + (apart or {}).get(p, 0)
        left = n - sum(r.n for r in body)
        ok = (
            got == (0, 0)
            and left <= APART * n
            and not turned(sum(r.across for r in body), sum(r.down for r in body))
            and not _jumps(s)
            and not _mixed(body)
        )
        (fine if ok else other).append(p)
    return fine, other


def _pieces(row, gutters, number, table):
    """One printed line cut at the space between two columns: a wide one, or any space where both columns stand at its height.
    number: a part that is only a page number stays with the text beside it. table: as for in_columns."""
    out, last = [[]], None
    for c in row:
        if c['text'].strip():
            if last is not None and not (table(last) and table(c)):
                a, b, gap, size = (
                    (last['x0'] + last['x1']) / 2,
                    (c['x0'] + c['x1']) / 2,
                    c['x0'] - last['x1'],
                    max(c['size'], 6),
                )
                y = (c['top'] + c['bottom']) / 2
                if any(
                    a < (l[2] + r[0]) / 2 < b
                    and (gap > GUTTER * size or gap > size / 4 and max(l[1], r[1]) - 2 <= y <= min(l[3], r[3]) + 2)
                    for l, r in gutters
                ):
                    out.append([])
            last = c
        out[-1].append(c)
    kept = out[:1]
    for q in out[1:]:
        if number and (_number(q) or _number(kept[-1])):
            kept[-1] = kept[-1] + q
        else:
            kept.append(q)
    return kept


NUMBER = re.compile(r'\W*(?:[ivxlcdm]{1,7}|\d{1,4})\W*', re.I)


def _number(cs):
    return NUMBER.fullmatch(''.join(c['text'] for c in cs)) is not None


def entry_number(texts):
    """The index of the run in which a contents entry's page number starts, with the leaders right before it, when the entry's
    last runs are one; else None. texts: the text of each of its runs, in tag order. A number before its title, or alone in its entry, is none."""
    at = None
    for i in range(len(texts) - 1, 0, -1):
        if not texts[i].strip():
            continue
        if not NUMBER.fullmatch(''.join(texts[i:])):
            break
        at = i
    return at if at and ''.join(texts[:at]).strip() else None


def in_columns(rows, bs, contents=False, table=lambda c: False):
    """The printed lines of a page in the order its text is read. rows: the characters of each printed line, left to right, from
    the top down; bs: the page's blocks, in tag order, tables left out; table(c): the character stands in a table, whose rows are
    never cut. On a page in columns a line is cut between them, and the lines of one block come before those of the next, so a page
    tagged out of order still looks it. A line above both columns comes first, and any other line that belongs to no column keeps its
    place before the block below it. A page number stays on its line above the columns, at the top and the foot of the page, and on
    every line of a contents page. Any other page: rows as they are."""
    cols = columns(bs)
    if cols is None:
        return rows
    nar = [b.box for b in cols[0]]
    gutters = [(a.box, b.box) for a in cols[0] for b in cols[0] if beside(a, b)]
    out, before = [], None
    head = min(b[1] for b in nar)
    side = [[c.box for c in cols[0] if c is b or _over(b, c)] for b in cols[0]]
    span = [(min(b[0] for b in bs_), max(b[2] for b in bs_)) for bs_ in side]  # each block's column, from side to side
    for i, row in enumerate(rows):
        above = all((c['top'] + c['bottom']) / 2 < head for c in row if c['text'].strip())
        parts = _pieces(row, gutters, contents or above or i in (0, len(rows) - 1), table)
        if above and len(parts) == 1:
            out.append((-1, i, row))
            continue
        for q in parts:
            real = [c for c in q if c['text'].strip()]
            if not real:
                continue
            x0, x1, top, pad = (
                min(c['x0'] for c in real),
                max(c['x1'] for c in real),
                min(c['top'] for c in real),
                max(c['size'] for c in real),
            )
            mine = [
                (max(b[1] - top, top - b[3], 0), k)
                for k, b in enumerate(nar)
                if span[k][0] - pad <= x0 and x1 <= span[k][1] + pad
            ]
            if contents and before is not None and _number(q):
                at = before  # its number, a little lower than the entry
            elif mine:
                at = min(mine)[1]
            else:
                over = [k for k, b in enumerate(nar) if min(b[2], x1) > max(b[0], x0)] or range(len(nar))
                at = next((k - 0.5 for k in over if nar[k][1] > top), max(over) + 0.5)
            before = at
            out.append((at, i, q))
    return [q for _, _, q in sorted(out, key=lambda x: x[:2])]


LATE_PAGES = 5  # read_late: how many pages past its own a small entry may be read before it is listed


def read_late(entries, flagged=None, small=2, n=LATE_PAGES):
    """Small entries (at most `small` pages) that out_of_order does not flag but that are read more than n pages after their
    printed page: an earlier sibling already reached that far, for example a figure section read after the whole chapter
    it sits in. Overlapping stories are normal in InDesign books, so these are listed, never failed. flagged: the
    indexes out_of_order returned (left out here). Returns [{i, first, last, after}]: after is the furthest page read before it."""
    flagged = {x['i'] for x in out_of_order(entries)} if flagged is None else set(flagged)
    groups = {}
    for i, e in enumerate(entries):
        if e.get('first') is not None and not e.get('skip'):
            groups.setdefault(e.get('parent'), []).append(i)
    out = []
    for idx in groups.values():
        reach = None
        for i in idx:
            e = entries[i]
            if reach is not None and i not in flagged and e['last'] - e['first'] < small and reach - e['first'] > n:
                out.append({'i': i, 'first': e['first'], 'last': e['last'], 'after': reach})
            reach = e['last'] if reach is None else max(reach, e['last'])
    return sorted(out, key=lambda x: x['i'])


def moves(wo):
    """The work order's section moves, in the order they are made: move_section is one move (prompt v8) or a list of
    them (v9). Anything else is no move."""
    ms = (wo or {}).get('move_section')
    if isinstance(ms, dict):
        return [ms]
    return [m for m in ms if isinstance(m, dict)] if isinstance(ms, list) else []


def section_move(root, groups, firsts, span, a, b, before):
    """The one match for move_section, used by apply.py on the tree it edits and by the review page on the original.
    groups(n): n's child sections, in order; firsts(n): the first page of each child tag of n that holds content, in
    order; span(n): (first, last) page of n, or None. Sections are found by walking down from root through sections
    only, in apply.py's order. Returns (candidates, host): candidates are the (section, parent) pairs whose pages lie
    inside a–b (exactly one is needed); host is the first section with a child starting at or after page before and one
    starting before page a, where the section goes (None if there is none). One with a child starting on page before itself
    comes first (#227): a section put back in pages another one skips goes inside that one, not after it."""
    found, stack = [], [root]
    while stack:
        n = stack.pop()
        for k in groups(n):
            found.append((k, n))
            stack.append(k)
    cand = [(c, p) for c, p in found if span(c) and span(c)[0] >= a and span(c)[1] <= b]
    hosts = [c for c, _ in found if any(x >= before for x in firsts(c)) and any(x < a for x in firsts(c))]
    return cand, next((c for c in hosts if before in firsts(c)), hosts[0] if hosts else None)
