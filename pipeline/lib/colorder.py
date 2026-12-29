"""colorder.py: the order of the tags on the column pages of a scanned book (#227, checklist 6.2 and 6.4). Local, no model.

The auto-tagger finds the columns of a page by the empty strip between them. On a scanned page the page image covers that
strip, so the tagger reads straight across both columns. intake.py therefore tags a temporary copy without the page images,
and this module gives the book's own tags the order found there, page by page. Tags, text and pages stay as they are.

    look(path, pages)                  -> {page: Page} of a tagged file: its top-level tags, with their text and place
    candidates(looks)                  -> ([pages in columns read across them], {page: why it is left alone})
    unwrap(path)                       -> makes the tagged copy without page images readable by look()
    transfer(path, dst, first, second) -> writes dst: path with the order found in `second` ({'moved', 'left', 'ok'})
    flags(record, fine)                -> what intake.md and the report say about it: [(what, why, pages, check)]
    for_digest(record, fine)           -> the digest's fields: which pages were put in order, and which are not confirmed
    notes(intake, fine)                -> intake's notes for the report, without the pages found in order since

A page is changed only when every tag on it is found in the second reading by its text and place, no table without table
tags spans its columns, and the new order is read across the columns less than the old one (readorder.across). Where the second
reading cut the columns at a blank line they share, their parts are put together again (join).
"""

import collections, contextlib, re, statistics
import pikepdf
from lib import pikeloops, plumb_fix  # noqa: F401  (patches pdfplumber; import before it)
import pdfplumber
from lib import edgelines, pagework, readorder, reread, scantables

NEAR = 2.0  # the same tag stands within this many points in both readings
SAME = 0.01  # two tags of one reading this close are drawn over each other
SCAN = 0.85  # an image over this share of the page is the scan itself (as intake.artifact_page_scans)
ROW, ROWS, IN_ROWS = (
    4,
    4,
    0.6,
)  # tags that start within ROW points of each other are a row; so many rows, holding this share of the tags, are a table
WORSE = 0.02  # a table's rows are read out of order when this share more of their tag pairs is
LISTED, SORTED, BETTER = (
    20,
    0.85,
    0.1,
)  # so many tags, this share of their pairs in alphabetical order down the columns, and so much more than
#   across them (a table's column of names is as sorted either way): a glossary or an index, not a table
GAP, OVER = (
    40,
    20,
)  # a column's text goes on below when its next tag starts at most GAP points under the last one (or overlaps it by up to OVER)
LINE = 15  # a tag no taller than this is one line
LABEL = 12  # fewer characters than this: a label in a picture, not its caption
FOLIO = re.compile(
    r'^(?:.{0,5}\d|[ivxlc]{1,6})$', re.I
)  # a page number, alone or after a short word (a tag's text has no spaces)
PICTURE = re.compile(
    r'(?i:Figure|Fig\.|Table|Map|Plate|Photo|Chart|Illustration)\W?(?:\d|l(?![a-z])|[IVX]+(?![a-z]|[A-Z]{2}))'
)  # a caption (no spaces, so "Mapleton" isn't one)
SCRAPS, SCRAP_TEXT, TALL = (
    30,
    4,
    0.4,
)  # a page of so many tags, mostly this short and this often taller than wide, was recognized in pieces
WHY = {
    'table': 'a table without table tags spans the columns',
    'turned': 'the text is printed sideways or in vertical lines, or was recognized only in small pieces',
    'no scan': 'the page image could not be taken out of the temporary copy',
    'tags differ': 'the second reading does not hold exactly the same tags',
    'alike': 'two tags on the page cannot be told apart',
    'runs over': 'a tag that runs over from another page stands in the way',
    'not better': 'the second reading is read across the columns too',
    'still': 'put in column order, and still partly read across the columns',
    'failed': 'the second reading could not be made',
    'check': 'the new order did not pass its own check',
}
TO_CHECK, LATER = 'Column pages to check', 'Column pages put right later'
STAY = (
    'table',
    'turned',
)  # reasons no order found later takes back: a table without table tags is wrong when read column by column


class Page:
    """One page: w, h, turned (its text runs sideways or down), tags (Tag, in tree order) and tables (the boxes of likely
    printed tables, lib/scantables.py; looked for on a page in columns only)."""

    __slots__ = ('w', 'h', 'turned', 'tags', 'tables')

    def __init__(self, w, h, turned, tags, tables=()):
        self.w, self.h, self.turned, self.tags, self.tables = w, h, turned, tags, list(tables)


class Tag:
    """A top-level tag's part on one page. slot: its place under Document; text without spaces; box [x0, top, x1, bottom]
    of its text, else of what it draws (None: nothing); whole: all of it is on this page; scan: it is only the page image."""

    __slots__ = ('slot', 'type', 'text', 'n', 'box', 'whole', 'scan')

    def __init__(self, slot, type_, text, box, whole=True, scan=False):
        self.slot, self.type, self.text, self.n, self.box, self.whole, self.scan = (
            slot,
            type_,
            text,
            len(text),
            box,
            whole,
            scan,
        )


def document(pdf):
    """The Document tag whose kids are the book's blocks, or None when the tree is not one flat list."""
    st = pdf.Root.get('/StructTreeRoot')
    if st is None:
        return None
    d = st.get('/K')
    d = d[0] if isinstance(d, pikepdf.Array) and len(d) == 1 else d
    return d if isinstance(d, pikepdf.Dictionary) and isinstance(d.get('/K'), pikepdf.Array) else None


def owners(pdf, doc):
    """{(page, stream, MCID): slot} of all marked content: the stream is None for the page's own content, else the form's object number."""
    idx = {p.obj.objgen: n for n, p in enumerate(pdf.pages, 1)}
    own = {}
    for slot, top in enumerate(doc.K):
        todo = [(top, None)]
        while todo:
            e, p = todo.pop()
            if isinstance(e, int):
                own[(p, None, int(e))] = slot
                continue
            if isinstance(e, pikepdf.Array):
                todo.extend((k, p) for k in e)
                continue
            if not isinstance(e, pikepdf.Dictionary):
                continue
            if '/Pg' in e:
                p = idx.get(e.Pg.objgen, p)
            if e.get('/Type') == '/MCR' and '/MCID' in e:
                own[(p, e.Stm.objgen[0] if isinstance(e.get('/Stm'), pikepdf.Stream) else None, int(e.MCID))] = slot
                continue
            if '/K' in e:
                todo.append((e.K, p))
    return own


def indexed(pdf, doc):
    """Counter of (index number, MCID, slot): the top-level tag that each entry of the tag-tree index (ParentTree) leads to; slot None when it leads to none."""
    at = {k.objgen: s for s, k in enumerate(doc.K) if isinstance(k, pikepdf.Dictionary) and k.is_indirect}
    out = collections.Counter()
    known = {}

    def top(e):
        way = []
        for _ in range(60):
            if not isinstance(e, pikepdf.Dictionary) or not e.is_indirect:
                return None
            if e.objgen in at or e.objgen in known:
                break
            way.append(e.objgen)
            e = e.get('/P')
        else:
            return None
        s = at.get(e.objgen, known.get(e.objgen))
        for g in way:
            known[g] = s
        return s

    pt = pdf.Root.StructTreeRoot.get('/ParentTree')
    todo = [(pt, 0)] if pt is not None else []
    while todo:
        nd, depth = todo.pop()
        a = nd.get('/Nums') or []
        for k in range(0, len(a) - 1, 2):
            v = a[k + 1]
            for m, e in enumerate(v) if isinstance(v, pikepdf.Array) else [(None, v)]:
                if e is not None:
                    out[(int(a[k]), m, top(e))] += 1
        if depth < 20:
            todo.extend((kid, depth + 1) for kid in nd.get('/Kids') or [])
    return out


def _box(items):
    return [
        min(float(c['x0']) for c in items),
        min(float(c['top']) for c in items),
        max(float(c['x1']) for c in items),
        max(float(c['bottom']) for c in items),
    ]


def _head(chars):
    """The foot of the page's top line, when clear space (0.8 of its height) parts it from the text below; else None."""
    cs = sorted((c for c in chars if c['text'].strip()), key=lambda c: c['top'])
    if not cs:
        return None
    end = cs[0]['bottom']
    top = [c for c in cs if c['top'] < end - 1]
    low = [c['top'] for c in cs if c['top'] >= end - 1]
    foot = max(c['bottom'] for c in top)
    return foot if low and min(low) - foot >= 0.8 * (foot - cs[0]['top']) else None


def _below(cs, line):
    """A tag's characters without the page's top line, when the tag took it in with the text below it: a running head that is part of
    a column's first tag would make that tag as wide as the page."""
    return [c for c in cs if line is None or c['top'] > line] or cs


@contextlib.contextmanager
def _looking(path, own, at):
    """For lib/pagework.py: a page number's Page. own: {page: {(stream, MCID): slot}}; at: {page: [(slot, tag type, whether all of it is on the page)]}."""
    with pdfplumber.open(path) as pl:

        def one(n):
            g = pl.pages[n - 1]
            w, h = float(g.width), float(g.height)
            got, drawn, runs = (collections.defaultdict(list) for _ in range(3))
            of = own.get(n, {})
            for c in g.chars:
                if c.get('mcid') is None or not c['text'].strip():
                    continue
                k = (c.get('mcs'), c['mcid'])
                got[of.get(k)].append(c)
                runs[k].append(c)
            for o in (*g.images, *g.rects, *g.curves, *g.lines):
                if o.get('mcid') is not None:
                    drawn[of.get((o.get('mcs'), o['mcid']))].append(o)
            tags = []
            line = _head(g.chars)
            for s, type_, whole in at.get(n, ()):
                cs = got.get(s)
                b = _box(_below(cs, line) if cs else drawn[s]) if cs or s in drawn else None
                tags.append(
                    Tag(
                        s,
                        type_,
                        ''.join(c['text'] for c in cs or ()),
                        b,
                        whole,
                        not cs
                        and b is not None
                        and (min(b[2], w) - max(b[0], 0)) * (min(b[3], h) - max(b[1], 0)) >= SCAN * w * h,
                    )
                )
            steps = [readorder.of_chars(cs) for cs in runs.values()]
            t = readorder.turned(sum(r.across for r in steps), sum(r.down for r in steps))
            tables = (
                [
                    r['bbox']
                    for r in scantables.find(scantables.page_words(g.chars), w, h)
                    if r['kind'] in ('table', 'unclear')
                ]
                if readorder.columns(blocks(tags))
                else ()
            )
            g.flush_cache()
            return Page(w, h, t, tags, tables)

        yield one


def look(path, pages):
    """{page: Page} for these pages of a tagged file; {} when its tree is not one flat list."""
    pages = list(pages)
    own, at, on = {n: {} for n in pages}, collections.defaultdict(set), collections.defaultdict(set)
    with pikepdf.open(path) as pdf:
        doc = document(pdf)
        if doc is None:
            return {}
        for (p, stream, m), s in owners(pdf, doc).items():
            at[p].add(s)
            on[s].add(p)
            if p in own:
                own[p][stream, m] = s
        at = {n: [(s, str(doc.K[s].get('/S')).lstrip('/'), on[s] == {n}) for s in sorted(at[n])] for n in own}
    return dict(zip(pages, pagework.each(_looking, (path, own, at), pages)))


def blocks(tags):
    """The tags with text, as readorder's blocks."""
    return [t for t in tags if t.n and t.box]


def scraps(tags):
    """The page's text was recognized in small pieces, many of them on their side (a table or a map printed sideways)."""
    ts = blocks(tags)
    return (
        len(ts) >= SCRAPS
        and statistics.median(t.n for t in ts) <= SCRAP_TEXT
        and sum(t.box[3] - t.box[1] > 1.3 * (t.box[2] - t.box[0]) for t in ts) >= TALL * len(ts)
    )


def late(page):
    """The columns of the page that start being read late, because the text beside them is read first (0: none; a page with only a step back isn't one to list)."""
    return (readorder.across(blocks(page.tags)) or (0, 0))[0]


def candidates(looks):
    """(the pages whose columns are read across, or may be; {page: 'turned'} for pages whose columns can't be judged). A book with no
    page in columns gives ([], {})."""
    todo, left, any_ = [], {}, False
    for n, p in sorted(looks.items()):
        if p.turned or scraps(p.tags):
            left[n] = 'turned'
            continue
        got = readorder.across(blocks(p.tags))
        any_ = any_ or got is not None
        if got and got != (0, 0):
            todo.append(n)
    return todo, left if any_ else {}


def rows(tags):
    """The rows of two or more tags beside each other that start at the same height."""
    out, used = [], set()
    for i, a in sorted(enumerate(tags), key=lambda x: x[1].box[1]):
        if i in used:
            continue
        same = [j for j, c in enumerate(tags) if j not in used and abs(c.box[1] - a.box[1]) <= ROW]
        used |= set(same)
        n, end = 0, None
        for t in sorted((tags[j] for j in same), key=lambda t: t.box[0]):
            if end is None or t.box[0] >= end - readorder.SIDE:
                n += 1
                end = t.box[2]
        if n > 1:
            out.append([tags[j] for j in same])
    return out


def upset(rows_, at):
    """The share of the tag pairs from two rows whose lower one is read first. at: {slot: place in the reading order}."""
    n = bad = 0
    for i, a in enumerate(rows_):
        for b in rows_[i + 1 :]:
            n += len(a) * len(b)
            bad += sum(at[p.slot] > at[q.slot] for p in a for q in b)
    return bad / max(n, 1)


def gutters(tags):
    """The places across the page, left to right, between the columns these tags stand in."""
    cols, out = [], []
    for t in sorted(tags, key=lambda t: t.box[0]):
        if not cols:
            cols.append(t.box[2])
            continue
        if t.box[0] >= cols[-1] - readorder.SIDE:
            out.append((cols[-1] + t.box[0]) / 2)
            cols.append(t.box[2])
        else:
            cols[-1] = max(cols[-1], t.box[2])
    return out


def alphabetical(tags):
    """The share of the tag pairs in alphabetical order, in the order given; 0 for too few tags. Only tags that start with a Latin letter
    count (a glossary's Chinese on a line of its own does not)."""
    k = [t.text[:6].casefold() for t in tags if t.text[:1].isalpha() and t.text[0] < 'ɐ']
    n = len(k) * (len(k) - 1) // 2
    return sum(a <= b for i, a in enumerate(k) for b in k[i + 1 :]) / n if len(k) >= LISTED else 0


def listed(band, at):
    """The band is a list in alphabetical order down its printed columns (a glossary, an index), clearly more so than read by `at`, the
    order the page has now ({slot: place}). So is one whose tags at the left edge of their columns are: an entry's second line, set in
    from it, starts with any word."""
    g = gutters(band)
    col = lambda t: sum(t.box[0] > x for x in g)
    down = sorted(band, key=lambda t: (col(t), t.box[1]))
    edge = {}
    for t in band:
        edge[col(t)] = min(edge.get(col(t), t.box[0]), t.box[0])
    own = {t.slot for t in band if t.box[0] <= edge[col(t)] + ROW}
    heads = lambda ts: alphabetical([t for t in ts if t.slot in own])
    if heads(down) >= max(SORTED, heads(sorted(band, key=lambda t: at[t.slot])) + BETTER):
        return True
    return alphabetical(down) >= max(SORTED, alphabetical(sorted(band, key=lambda t: at[t.slot])) + BETTER)


def bands(page):
    """The page's narrow tags in groups, parted by the full-width text between them; running heads and page numbers are left out."""
    ts = [t for t in blocks(page.tags) if 0.05 * page.h < t.box[1] < 0.95 * page.h]
    if not ts:
        return []
    limit = readorder.WIDE * (max(t.box[2] for t in ts) - min(t.box[0] for t in ts))
    mid = lambda t: (t.box[1] + t.box[3]) / 2
    full = [mid(t) for t in ts if t.box[2] - t.box[0] > limit]
    out = collections.defaultdict(list)
    for t in ts:
        if t.box[2] - t.box[0] <= limit:
            out[sum(y < mid(t) for y in full)].append(t)
    return list(out.values())


def splits_table(page, old, new):
    """The order `new` (tags) would read a printed table without table tags column by column, not row by row as `old` does. Two signs: a
    likely table found by lib/scantables.py whose rows run over the page's columns, or a band of the page that stands mostly in rows.
    One-line entries that run on in alphabetical order down the columns stand in rows too, and are no table."""
    a, b = ({t.slot: i for i, t in enumerate(ts)} for ts in (old, new))
    for band in bands(page):
        r = rows(band)
        if (
            len(r) >= ROWS
            and sum(map(len, r)) >= IN_ROWS * len(band)
            and upset(r, b) > upset(r, a) + WORSE
            and not listed(band, a)
        ):
            return True
    cols = gutters(
        [t for t in blocks(page.tags) if t.n >= readorder.BODY and t.box[2] - t.box[0] < readorder.WIDE * page.w]
    )
    mid = lambda t: ((t.box[0] + t.box[2]) / 2, (t.box[1] + t.box[3]) / 2)
    for x0, y0, x1, y1 in page.tables:
        cells = [
            t
            for t in blocks(page.tags)
            if t.n < 100 and x0 - 5 <= mid(t)[0] <= x1 + 5 and y0 - 3 <= mid(t)[1] <= y1 + 3
        ]
        r = [q for q in rows(cells) if len({sum(mid(t)[0] > c for c in cols) for t in q}) > 1]
        if upset(r, b) > WORSE:
            return True
    return False


def order(tags, second):
    """tags in the order of the second reading, or a reason. Each tag is the one with the same text in the same place; a tag that
    draws no text goes by its own place there. Tags with the same text in exactly the same place (a letter drawn twice for bold) are taken
    in turn: which is which changes nothing. The page image, and a tag with nothing on the page, stay behind the tag before them."""
    put = lambda t: t.box is not None and not t.scan
    a = [t for t in tags if put(t)]
    b = [t for t in second if put(t)]
    by = collections.defaultdict(list)
    if len(a) != len(b):
        return 'tags differ'
    for i, t in enumerate(b):
        by[t.text].append(i)
    at = {}
    for t in a:
        hits = [i for i in by[t.text] if all(abs(x - y) <= NEAR for x, y in zip(t.box, b[i].box))]
        hits = [i for i in hits if i not in at]
        if not hits:
            return 'tags differ'
        if len(hits) > 1 and not (
            t.text and all(abs(x - y) <= SAME for i in hits for x, y in zip(b[hits[0]].box, b[i].box))
        ):
            return 'alike'
        at[hits[0]] = t
    behind, last = collections.defaultdict(list), None
    for t in tags:
        if put(t):
            last = t.slot
        else:
            behind[last].append(t)
    out = behind[None]
    for i in sorted(at):
        out = out + [at[i]] + behind[at[i].slot]
    return out


def join(tags):
    """tags (a page's, in reading order) with the parts of each column put together. The auto-tagger also cuts a page at a blank line
    that both columns share, and then reads left top, right top, left bottom, right bottom. Tags between two that stand over the gap
    between the columns (a centered heading, a full-width figure) are joined on their own; so are none whose column goes on only
    after more than GAP points without text (a new part of the page), unless a picture fills the gap (_join). A single line above or below
    all of them (a page number, a table's title) belongs to no column and keeps its place (_edge)."""
    got = readorder.columns(blocks(tags))
    cuts = gutters(got[0]) if got else []
    if not cuts:
        return tags
    side = lambda x: sum(x > c for c in cuts)
    out, part = [], []
    for t in tags:
        if t.box is None or t.scan:
            k = part[-1][1] if part else None
        else:
            k = side(t.box[0] + readorder.SIDE)
            k = k if k == side(t.box[2] - readorder.SIDE) else None
        if k is None:
            out += _parts(part) + [t]
            part = []
        else:
            part.append((t, k))
    return out + _parts(part)


def _edge(part, foot):
    """How many tags at the start of part (foot: at its end) are a line of the page's edge: one line, read before (after) all the
    others and standing above (below) all of them, with at least its own height between. Two tags in that line are the edge only
    when one of them is a page number: two columns may each open with a heading at the same height."""
    seq = [t for t, _ in (part[::-1] if foot else part)]
    put = lambda t: t.box is not None and not t.scan
    n, row = 0, []
    for i, t in enumerate(seq):
        if not put(t):
            continue
        if t.box[3] - t.box[1] > LINE or row and abs(t.box[1] - row[0].box[1]) > ROW:
            break
        row.append(t)
        n = i + 1
    rest = [t for t in seq[n:] if put(t)]
    if not row or not rest or len(row) > 1 and sum(bool(FOLIO.match(t.text)) for t in row) != 1:
        return 0
    top, bottom = min(t.box[1] for t in row), max(t.box[3] for t in row)
    gap = top - max(t.box[3] for t in rest) if foot else min(t.box[1] for t in rest) - bottom
    return n if gap >= max(t.box[3] - t.box[1] for t in row) else 0


def _parts(part):
    """join() for the tags between two that stand over the gap: [(tag, its column)], the page's edges left where they are."""
    a = _edge(part, False)
    b = len(part) - _edge(part[a:], True)
    tags = [t for t, _ in part]
    return tags[:a] + _join(part[a:b]) + tags[b:]


def _join(part):
    """The parts of each column put together, unless a column goes on only after a wide gap. What comes before the leftmost column (a
    running head over the right one) stays first. A picture leaves such gaps too, above its caption: a column that goes on with one is
    joined over the gap when text of another column stands beside the gap (else a new part of the page begins there, 225r C8), and
    text before a left column that opens with one is the right column's own."""
    if not part:
        return []
    ks = [k for _, k in part]
    i = ks.index(min(ks))
    head, rest = part[:i], part[i:]
    asis = [t for t, _ in part]
    far, last = max(ks), {}
    text = lambda t: t.n >= readorder.BODY and t.box and not PICTURE.match(t.text)

    def picture(i, k):  # from place i on, column k goes on with a caption: only a picture's labels before it
        return bool(PICTURE.match(next((t.text for t, q in rest[i:] if q == k and t.n >= LABEL and t.box), '')))

    def beside(top, bottom, k):
        return any(text(u) and u.box[1] < bottom - LINE and u.box[3] > top + LINE for u, q in rest if q != k)

    if (
        head
        and picture(0, min(ks))
        and any(text(t) and t.box[3] - t.box[1] > LINE for t, _ in head)
        and any(text(t) for t, k in rest if k == min(ks))
    ):
        head, rest = [], part
    if any(readorder.beside(t, h) for t in blocks([t for t, _ in rest]) for h in blocks([h for h, _ in head])):
        return asis
    for i, (t, k) in enumerate(rest):
        if not (t.n and t.box):
            continue
        if k in last and k != far:
            j, above = last[k]
            if any(q != k for _, q in rest[j:i]) and not -OVER <= t.box[1] - above.box[3] <= GAP:
                over = (
                    t.box[1] > above.box[3]
                    and beside(above.box[3], t.box[1], k)
                    and picture(i, k)
                    and any(text(u) for u, q in rest[i:] if q == k)
                )
                if not over:
                    return asis
        last[k] = i, t
    return [t for t, _ in head + sorted(rest, key=lambda x: x[1])]


def settle(tags, new):
    """The order `new` with every tag that also stands on another page kept where it is: only the others change places."""
    move = iter([t for t in new if t.whole])
    return [next(move) if t.whole else t for t in tags]


def decide(page, second):
    """(the page's tags in their new order, None) or (None, reason) for one page read across its columns."""
    across = lambda ts: readorder.across(blocks(ts))
    old = across(page.tags)
    new = order(page.tags, second.tags)
    if isinstance(new, str):
        return None, new
    want, whole = settle(page.tags, new), settle(page.tags, join(new))
    better = [w for w in (whole, want) if across(w) < old]
    if not better:
        return None, 'runs over' if across(new) < old else 'not better'
    if across(whole) >= across(want):
        better = [w for w in better if w is want]  # joined only where that reads less across
    fits = [w for w in better if not splits_table(page, page.tags, w)]
    return (fits[0], None) if fits else (None, 'table')


def unwrap(path):
    """In a tagged file: a form that holds tagged text of its own, drawn inside an artifact, is drawn on its own (the auto-tagger wraps it so
    on some books once the page image is gone, and its text would count as decoration)."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        changed = False
        for pg in pdf.pages:
            ops = list(pikepdf.parse_content_stream(pg))
            xo = (pg.obj.get('/Resources') or {}).get('/XObject') or {}
            out, i = [], 0
            while i < len(ops):
                three = [str(o.operator) for o in ops[i : i + 3]]
                if three[1:] == ['Do', 'EMC'] and three[0] in ('BMC', 'BDC') and str(ops[i].operands[0]) == '/Artifact':
                    x = xo.get(ops[i + 1].operands[0])
                    if x is not None and x.get('/Subtype') == '/Form' and '/StructParents' in x:
                        out.append(ops[i + 1])
                        i += 3
                        continue
                out.append(ops[i])
                i += 1
            if len(out) != len(ops):
                pg.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
                changed = True
        if changed:
            pdf.save(path)


def tree_set(n, key, value):
    """The one write of a tag-tree key here (tests/test_apply_tree_writes.py's rule 1). Only intake.py calls it, on a file it opens
    and saves itself, so apply.py's kept tag-tree index is never concerned."""
    n[key] = value


def transfer(path, dst, first, second, pages):
    """Write dst: the tagged file `path` with the tags of these pages in the order found in the second reading. first, second:
    look() of both. {'moved': [pages], 'left': {page: reason}, 'ok': the tags and the tag-tree index were found the same afterwards}; nothing is
    written when no page moves. A moved page that is still partly read across its columns is in both."""
    out = {'moved': [], 'left': {}, 'ok': True}
    to = {}
    for n in pages:
        if n not in second:
            out['left'][n] = 'failed'
            continue
        want, why = decide(first[n], second[n])
        if why:
            if late(first[n]):
                out['left'][n] = why
            continue
        for old, new in zip(first[n].tags, want):
            to[old.slot] = new.slot
        out['moved'].append(n)
        if readorder.across(blocks(want))[0]:
            out['left'][n] = 'still'
    if not out['moved']:
        return out
    with pikepdf.open(path) as pdf:
        doc = document(pdf)
        kids = list(doc.K)
        own, index = owners(pdf, doc), indexed(pdf, doc)
        tree_set(doc, '/K', pikepdf.Array([kids[to.get(s, s)] for s in range(len(kids))]))
        pdf.save(dst)
        went = {old: s for s, old in to.items()}
        kinds = [str(kids[to.get(s, s)].get('/S')) for s in range(len(kids))]
    tally = lambda own_: collections.Counter((p, m, s) for (p, _, m), s in own_.items())
    with pikepdf.open(dst) as pdf:
        doc = document(pdf)
        out['ok'] = (
            sorted(to) == sorted(went)
            and [str(k.get('/S')) for k in doc.K] == kinds
            and tally(owners(pdf, doc)) == tally({k: went.get(s, s) for k, s in own.items()})
            and indexed(pdf, doc) == collections.Counter({(a, m, went.get(s, s)): n for (a, m, s), n in index.items()})
        )
    return out


def for_digest(co, fine):
    """The digest's fields on this step, from intake's record: which pages it put in column order. in_order: those of them whose order
    is found right (fine, readorder.in_order on the tagged file); to_check: the others, and those intake left. {} when it moved none."""
    moved, left = set((co or {}).get('moved') or []), {int(n) for n in (co or {}).get('left') or {}}
    if not moved:
        return {}
    good = (moved & set(fine)) - left
    return {
        'columns_put_in_order_format': 'scanned book printed in columns. The auto-tagger read these PDF pages straight across their columns, and the tags were put in '
        "column order before this digest was made. in_order: a check of the tags found each page read down one column, then the next, so don't defer the reading order of "
        'these pages only because the book is a scan in columns; still defer a page where other evidence here shows a wrong order. to_check: the order is not confirmed. '
        'Pages as [first, last]',
        'columns_put_in_order': {
            k: edgelines.ranges(ps, (), 1) for k, ps in (('in_order', good), ('to_check', (moved | left) - good)) if ps
        },
    }


def settled(co, fine):
    """The pages of intake's record to be checked whose order in the finished PDF is found right. fine: verify's list (readorder.in_order)."""
    fine = set(fine or [])
    return sorted(int(n) for n, w in ((co or {}).get('left') or {}).items() if int(n) in fine and w not in STAY)


def flags(co, fine=()):
    """[(what, why, pages, check)]: what the report says about intake's record of this step (`column_order`). fine: as for
    settled(); its pages are no longer listed to be checked."""
    out = []
    by = collections.defaultdict(list)
    right = settled(co, fine)
    for n, w in co['left'].items():
        if int(n) not in right:
            by[w].append(int(n))
    if co['moved']:
        out.append(
            (
                'Column pages put in order',
                'these scanned pages are printed in columns, and the auto-tagger read straight across them because the page image fills the space between the '
                'columns. A temporary copy without the page images was tagged, and the tags of these pages took the order found there: down one column, then the next. '
                'The page, its text and its tags are the same',
                co['moved'],
                False,
            )
        )
    if right:
        out.append(
            (
                LATER,
                'intake could not put these scanned pages in column order in full. In the finished PDF their text is read down one column, '
                'then the next, so they are no longer listed to be checked',
                right,
                False,
            )
        )
    if by:
        out.append(
            (
                TO_CHECK,
                'these scanned pages may be read across their columns, or in another wrong order, and were not corrected'
                + (' in full' if 'still' in by else '')
                + ': '
                + '; '.join(f'PDF {reread.spell(by[w])}: {t}' for w, t in WHY.items() if w in by)
                + '. A person checks the reading order there',
                sorted(n for ns in by.values() for n in ns),
                True,
            )
        )
    if co.get('error') and not by and not right:
        out.append(
            (
                'Column pages not checked',
                'the scanned pages could not be checked for text read across its columns: a person listens to a few pages printed in columns',
                None,
                True,
            )
        )
    return out


def notes(intake, fine):
    """intake's own notes (`flags` of intake.json) for the report: pages whose order the finished PDF has right leave the list of
    column pages to check, and a note says so. fine: as for settled(); None for a run made before that check."""
    out, co = [], intake.get('column_order') or {}
    now = flags(co, fine) if settled(co, fine) else None
    for f in intake.get('flags') or []:
        if now is None or f.get('what') != TO_CHECK:
            out.append(f)
            continue
        out += [
            {'what': w, 'why': why, 'pages': ps, 'check': check} for w, why, ps, check in now if w in (TO_CHECK, LATER)
        ]
    return out
