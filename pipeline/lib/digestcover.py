"""digestcover.py: which items of a long list the digest shows, and a plain count of what it leaves out (#227).

The digest keeps its limits (400 headings, 200 lists, 200 heading candidates). Before this it showed the first ones, so in a long book
nothing after the first half reached the AI, and nothing said so. A list within its limit is shown whole, as before.

    cover(items, cap)         the items to show, in their order: the first ones, the last ones (notes, bibliography, index) and groups of
                              neighbors spread evenly between them, so a wrong level can still be seen beside the right one
    note(items, shown, ...)   {'total', 'shown', 'pages_not_shown'}, or None when nothing is left out
    contents(first, lines)    the printed contents pages, whose whole text the digest shows: the outline's nesting is read from them
"""
import re
GROUP = 5                      # neighbors kept together in the middle of the document
RANGES_MAX = 40                # page ranges written in a note


def cover(items, cap):
    n = len(items)
    if n <= cap: return list(items)
    first, last = cap // 5, 3 * cap // 10
    middle = n - first - last; room = cap - first - last; groups = max(1, room // GROUP); keep = set(range(first)) | set(range(n - last, n))
    for g in range(groups):
        at = first + round(g * (middle - GROUP) / max(1, groups - 1)) if groups > 1 else first + (middle - GROUP) // 2
        keep.update(range(max(first, at), min(n - last, at + GROUP)))
    i = first
    while len(keep) < cap and i < n - last: keep.add(i); i += 1          # groups that met leave room: filled from the front
    return [items[i] for i in sorted(keep)[:cap]]


_PAGENO = r'(?:[ivxlcdm]{1,7}|\d{1,4})'
CONTENTS = re.compile(rf'\W*(?:{_PAGENO}\W+)?(?:table\s+of\s+)?contents\b(?!\s+(?:of|is|are|was|were|and)\b)(.*)', re.I)
_ENDS = re.compile(rf'.*[^\W\d_].*?[\s.…·]{_PAGENO}\W*|{_PAGENO}', re.I)
CONTENTS_PAGES, CONTENTS_FRONT = 6, 40          # pages of one contents, and how far into the book one that doesn't open with the bare word may start


def contents(first, lines):
    """first: {page: its first line}; lines(page): its lines. -> the contents pages, in order: each page that opens with "Contents" (a page number
    beside it, "Table of Contents", or the first entry on the same line are fine), and the pages after it while most lines end with a page number."""
    out = []
    for p in sorted(first):
        m = CONTENTS.fullmatch(' '.join((first[p] or '').split()))
        if m and (not re.search(r'\w', m[1]) or p <= CONTENTS_FRONT and re.search(rf'(?:\d|^\W*{_PAGENO})\W*$', m[1], re.I)): out.append(p); continue
        if out and p == out[-1] + 1 and p - CONTENTS_PAGES not in out:
            t = [x for x in lines(p) if x.strip()]
            if len(t) >= 6 and sum(_ENDS.fullmatch(x.strip()) is not None for x in t) >= .5 * len(t): out.append(p)
    return out


BOOKMARKS_MAX = 120


def bookmarks(toc, cap=BOOKMARKS_MAX):
    """[(level, title, page)] of the PDF's own bookmarks (level from 1) -> (the entries to show, the total), or ([], total) when they
    don't nest: a flat list says nothing about which chapter belongs to which part. The deepest levels go first when there are too many."""
    top = min((b[0] for b in toc), default=0); deep = sorted({b[0] for b in toc})
    if len(deep) < 2: return [], len(toc)
    level = next((v for v in reversed(deep) if sum(b[0] <= v for b in toc) <= cap), None)
    if level is None or level == top: return cover([b for b in toc if b[0] <= deep[1]], cap), len(toc)       # groups of neighbors keep a parent beside its children
    return [b for b in toc if b[0] <= level], len(toc)


def note(items, shown, page=lambda x: x.get('page')):
    """pages_not_shown: one [first, last] for each stretch of left-out items, joined when there are more than RANGES_MAX."""
    if len(shown) == len(items): return None
    have, runs, cur = {id(x) for x in shown}, [], None
    for x in items:
        p = page(x)
        if id(x) in have: cur = None
        elif p is not None:
            if cur is None: cur = [p, p]; runs.append(cur)
            cur[0], cur[1] = min(cur[0], p), max(cur[1], p)
    runs.sort(); out = []
    for a, b in runs:
        if out and a <= out[-1][1] + 1: out[-1][1] = max(out[-1][1], b)
        else: out.append([a, b])
    while len(out) > RANGES_MAX:                                         # join the two nearest, never drop one
        k = min(range(len(out) - 1), key=lambda i: out[i + 1][0] - out[i][1]); out[k][1] = out[k + 1][1]; del out[k + 1]
    return {'total': len(items), 'shown': len(shown), 'pages_not_shown': out}
