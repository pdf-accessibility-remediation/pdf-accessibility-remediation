"""orphans.py (#227, B1.4): where on a page a text that no tag owns is read, for apply.py's op_adopt_orphans. Boxes only: no PDF, no tags.

The page's marked content comes in the order it was drawn. That order only suggests a place (the tagged text drawn just before); the
printed page must confirm it, or the text goes to the end of its page.

    paragraphs(order, by, right)      runs joined into paragraphs, by their line ends
    segments(seq, by, tagged)         the untagged runs, cut where tagged content or a jump on the page comes between
    beside(a, ms, by)                 the runs ms start on the tagged run a's last line, right after it
    fits(a, ms, seq, by, tagged, art) does the page show that the runs ms follow the tagged run a?
    crossed(ms, later, by, art)       tagged runs read after that place that the page prints before one of ms

seq: the page's marks (MCIDs) as drawn, by: {mark: its characters}, tagged: the marks a tag owns, art: {tagged mark without printed
characters (a picture), or a picture marked inside a form: the box of what it draws, or None when it can't be told}."""

NEAR, GUTTER = (
    0.9,
    11,
)  # on one line: at most this many type sizes to the right, and points (a footnote's number to its text: 0.74 sizes; columns
#   stand 12 points apart or more, whatever the type)
ROW = 12  # untagged runs on one line, a term and its meaning in the next column: this many type sizes
UNDER = 2  # one untagged run under another: this many type sizes down


def _ink(cs):
    return [c for c in cs if c['text'].strip()] or cs


def box(cs):
    cs = _ink(cs)
    return min(c['x0'] for c in cs), min(c['top'] for c in cs), max(c['x1'] for c in cs), max(c['bottom'] for c in cs)


def _line(cs, last):
    """The box of a run's first or last printed line."""
    cs = _ink(cs)
    r = max(cs, key=lambda c: c['bottom']) if last else min(cs, key=lambda c: c['top'])
    return box(
        [c for c in cs if min(c['bottom'], r['bottom']) - max(c['top'], r['top']) > 0.5 * (r['bottom'] - r['top'])]
        or [r]
    )


def _same_line(a, o):
    return min(a[3], o[3]) - max(a[1], o[1]) > 0.5 * min(a[3] - a[1], o[3] - o[1])


def _over(a, b):
    return min(a[2], b[2]) > max(a[0], b[0])  # they share some of the page's width


def paragraphs(order, by, right):
    """Runs joined into paragraphs until a line ends short of the right margin, which is where a paragraph ends."""
    paras, cur, line_bottom, line_right = [], [], None, None
    for m in order:
        cs = by[m]
        top = min(c['top'] for c in cs)
        new_line = line_bottom is None or top > line_bottom - 2
        if new_line and cur and line_right is not None and line_right < right - 15:
            paras.append(cur)
            cur = []
        cur.append(m)
        if new_line:
            line_bottom, line_right = max(c['bottom'] for c in cs), max(c['x1'] for c in cs)
        else:
            line_bottom, line_right = (
                max(line_bottom, max(c['bottom'] for c in cs)),
                max(line_right, max(c['x1'] for c in cs)),
            )
    if cur:
        paras.append(cur)
    return paras


def _runs_on(p, c):
    """One untagged run goes on in the next: on the same line, or on the next one down in the same column."""
    a, o = _line(p, True), _line(c, False)
    em = max(o[3] - o[1], a[3] - a[1])
    if _same_line(a, o):
        return -2 <= o[0] - a[2] <= ROW * em
    return -2 <= o[1] - a[3] <= UNDER * em and (_over(box(p), box(c)) or o[0] < a[0])


def segments(seq, by, tagged):
    """[(tagged mark drawn just before, or None, [untagged marks])]. After a jump on the page (another column) with no tagged mark between, the
    place of what follows isn't known: None."""
    out, prev = [], None  # out: [tagged mark before it, first piece after that mark?, marks]
    for m in seq:
        if m in tagged:
            prev = m
            continue
        if not by.get(m):
            continue
        if out and out[-1][0] == prev and _runs_on(by[out[-1][2][-1]], by[m]):
            out[-1][2].append(m)
        else:
            out.append([prev, not out or out[-1][0] != prev, [m]])
    return [(p if first else None, ms) for p, first, ms in out]


def beside(a, ms, by):
    A, O = _line(by[a], True), _line(by[ms[0]], False)
    return _same_line(A, O) and -2 <= O[0] - A[2] <= min(NEAR * (O[3] - O[1]), GUTTER)


def fits(a, ms, seq, by, tagged, art={}):
    """The runs ms follow the tagged run a: they start on its last line, right beside it, or directly under it, with nothing tagged between
    and none beside them. Not when they open the next tagged text's line (a number apart from its item), nor when a is a picture. A
    picture counts wherever it is drawn in seq; where one's box can't be told, no text has a place under another."""
    if a in art or not by.get(a):
        return False
    A, O = _line(by[a], True), _line(by[ms[0]], False)
    nx = next((m for m in seq[seq.index(ms[-1]) + 1 :] if by.get(m)), None)
    if nx is not None:
        N, Z = _line(by[nx], False), _line(by[ms[-1]], True)
        if _same_line(N, Z) and -2 <= N[0] - Z[2] <= 2 * (O[3] - O[1]):
            return False
    if _same_line(A, O):
        return beside(a, ms, by)
    if O[1] < A[3] - 2 or not _over(box(by[a]), O) or None in art.values():
        return False
    W = box([c for m in ms for c in by[m]])
    for m in dict.fromkeys([*seq, *art]):
        if m == a or m not in art and (m not in tagged or not by.get(m)):
            continue
        B = art[m] if m in art else box(by[m])
        up, down = (A[1], O[3]) if m in art else (A[3] - 2, O[1] + 2)  # a picture's white edge may reach into a line
        if B[1] >= up and B[3] <= down and _over(B, O):
            return False  # between them
        if min(B[3], W[3]) - max(B[1], W[1]) > 2 and not _over(B, W):
            return False  # beside them: which is read first isn't clear
    return True


def crossed(ms, later, by, art={}):
    """The marks of later (tagged, read after the place found for ms) that the page prints above one of ms, in its column."""
    at = {m: art[m] if m in art else box(by[m]) for m in later if art.get(m) or m not in art and by.get(m)}
    return [m for m, B in at.items() if any(B[3] <= box(by[o])[1] + 2 and _over(B, box(by[o])) for o in ms)]
