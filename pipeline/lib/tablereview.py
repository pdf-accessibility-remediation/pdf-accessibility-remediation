"""tablereview.py: a printed table on a scan, read into rows and columns and offered to a person (#227; checklist 5.9, WCAG 1.3.1).

The auto-tagger builds no table on a scan. lib/scantables.py finds where one stands. This reads its cells from where the OCR words stand, and
offers the reading beside the page. It never approves one: nothing is tagged until a person has compared the cells with the page and said so.

    offers(pdf_path, digest, intake, out_dir, pl)     writes table_offers.json and a picture of each offered table; called by audit.py
    check(offer, header_rows, header_cols)            '' or one sentence on why this choice of headers can't be used
    sha(offer)                                        one hash over everything the person saw: an approval is for this hash and no other
    buildable(pdf, offer)                             whether build() could tag it in this PDF; a table it could not is never offered
    build(pdf, page, offer, header_rows, header_cols) tags the table in an open pikepdf PDF, all or nothing; raises Refused before the first change

A table is offered only when nothing in the reading speaks against it. Everything else stays on the manual list (not_offered) with its reason.
No word, position or drawing changes in build(): the marked runs the page already has move from their paragraphs into cells.
Doesn't import the report, the review page or the executor. Rows and columns are counted from 0 here, from 1 in every sentence for a person.
"""

import collections, hashlib, json, os, re, statistics
import pikepdf
from lib import listrule, pikeloops, scantables, sideways, tablechecks, tablegrid, tablelines  # noqa: F401

VERSION, FILE = 1, 'table_offers.json'
DPI, CROP_MAX, AROUND = (
    130,
    1500,
    26,
)  # the rendering the rules are read from; the picture's longest side; the page shown above and below a table, in points
HEAD_MAX = 5  # header rows a person may choose at most
N = pikepdf.Name
isnum = scantables.isnum
letters = lambda t: collections.Counter(re.sub(r'[\W_]+', '', t).casefold())
mid = lambda w: ((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)


class Refused(Exception):
    """This table can't be built: str(e) is the sentence for a person. Nothing was changed."""


class _Not(Exception):
    """Not offered: the reason, for the manual list."""


# ---- rules printed on the page
def rules(im, scale, box):
    """[(y, x0, x1)] of the straight printed lines across a box, in points: dark runs at least a fourteenth of its width, at most 4 points thick; small
    breaks and a slight slope allowed. im: the page, gray. A printed line shows where a header ends and how far a heading reaches."""
    from PIL import ImageChops

    x0, y0, x1, y1 = box
    X0, X1 = max(0, int(x0 * scale) - 25), min(im.width, int(x1 * scale) + 25)
    Y0, Y1 = max(0, int(y0 * scale)), min(im.height, int(y1 * scale))
    if X1 - X0 < 20 or Y1 - Y0 < 3:
        return []
    h, total, seen, half = im.histogram(), im.width * im.height, 0, 255
    for v in range(256):
        seen += h[v]
        if seen >= 0.5 * total:
            half = v
            break
    t = max(90, half * 0.62)
    a = im.crop((X0, Y0, X1, Y1))
    a = ImageChops.darker(a, ImageChops.offset(a, 0, -1)).point(lambda v: 49 if v < t else 48).tobytes()
    w = X1 - X0
    n = max(8, w // 14)
    out = []
    for y in range(Y1 - Y0 - 1):
        for m in re.finditer(rb'1(?:1|0{1,5}(?=1))+', a[y * w : (y + 1) * w]):
            k = m.end() - m.start()
            if k < n or m.group().count(b'1') < 0.9 * k:
                continue
            yy, p0, p1 = (y + Y0) / scale, (m.start() + X0) / scale, (m.end() + X0) / scale
            q = next(
                (
                    r
                    for r in out
                    if yy - r['last'] < 2.6
                    and (
                        p0 < r['x1'] + 6
                        and p1 > r['x0'] - 6
                        or yy - r['y'] < 1.5
                        and r['x1'] - r['x0'] > 60
                        and p1 - p0 > 60
                        and min(abs(p0 - r['x1']), abs(r['x0'] - p1)) < 6
                    )
                ),
                None,
            )
            if q:
                q['x0'] = min(q['x0'], p0)
                q['x1'] = max(q['x1'], p1)
                q['last'] = yy
            else:
                out.append({'y': yy, 'x0': p0, 'x1': p1, 'last': yy})
    return [
        (round(r['y'], 1), round(r['x0'], 1), round(r['x1'], 1)) for r in out if r['last'] - r['y'] <= 4
    ]  # thicker: a band, a picture, a line of bold type


# ---- the reading: printed lines -> rows of cells
def _pieces(words, H):
    """Words of one printed line -> the separate pieces of text they make: [x0, x1, text, words]."""
    out = []
    for w in sorted(words, key=lambda w: w[0]):
        if out and w[0] - out[-1][1] < 1.1 * H:
            p = out[-1]
            p[1] = max(p[1], w[2])
            p[2] += ' ' + w[4]
            p[3].append(w)
        else:
            out.append([w[0], w[2], w[4], [w]])
    return out


def read(r, W, ruled, page_h):
    """One region of scantables.find() as {'rows', 'header_rows', 'header_cols', 'lines', 'notes', 'end'}. ruled: rules() around it, or None when the page
    could not be drawn. end: the printed line that closes it, or None. Raises _Not with the reason when the region can't be offered."""
    if r['kind'] != 'table' or not r['grid']:
        raise _Not('too little to tell its rows and columns')
    H, Y, C, n = r['H'], r['ys'], r['cols'], len(r['cols'])
    x0, y0, x1, y1 = r['bbox']
    tw = max(x1 - x0, 1)
    notes = []
    pitch = statistics.median([b - a for a, b in zip(Y, Y[1:])] or [1.4 * H])
    of = {id(w[5]): w for w in W}
    lines = [[[of[id(s)] for s in ids if id(s) in of] for ids in row] for row in r['ids']]
    G = r['grid']
    if any(w[3] - w[1] > 1.6 * (w[2] - w[0]) and sum(c.isalnum() for c in w[4]) > 2 for w in W if y0 < mid(w)[1] < y1):
        raise _Not('some of its words do not run from left to right')
    # ---- the frame: what the table's own rules say, and whether words were left out
    full = sorted(a for a in (ruled or []) if min(a[2], x1) - max(a[1], x0) > 0.8 * tw and a[1] < C[0][1])
    part = [a for a in (ruled or []) if a not in full and a[2] - a[1] > 0.05 * tw]
    end = next((a[0] for a in full if a[0] > Y[-1]), None)
    top = next((a[0] for a in reversed(full) if a[0] < Y[0]), None)
    if end is not None and end - Y[-1] > 6 * H:
        end = None
    cut = next(
        (i for i in range(1, min(HEAD_MAX, len(Y) - 1)) if any(Y[i - 1] < a[0] < Y[i] for a in full)), 0
    )  # a full printed line among its first lines, with another one under it: what stands over the first is the title
    if (
        cut
        and not any(Y[0] - 2 * pitch < a[0] < Y[0] for a in full)
        and any(Y[cut] < a[0] < Y[min(cut + HEAD_MAX, len(Y) - 1)] for a in full)
    ):
        if any(len(_pieces([w for c in row for w in c], H)) != 1 for row in lines[:cut]):
            raise _Not("it can't be told whether the words over its first printed line name columns")
        lines, Y, G = lines[cut:], Y[cut:], G[cut:]
        top = next(a[0] for a in reversed(full) if a[0] < Y[0])
        if len(G) < 3:
            raise _Not('fewer than two rows of values were found')
    bare = (
        lambda a: a[2] - a[1] - sum(max(0, min(a[2], w[2]) - max(a[1], w[0])) for w in W if w[1] - 1 < a[0] < w[3] + 1)
    )  # how much of a printed line runs over empty paper (a stroke of bold type lies on its word)
    if any(abs(a[0] - y) < 0.35 * H and bare(a) > 3 * H for a in ruled or [] for y in Y):
        raise _Not('lines are drawn between its words, so it may be a diagram')
    over_ = [a[0] for a in full if a[0] < Y[0]]
    roof = max(
        (y for y in over_ if top - y > 1.2 * H), default=None
    )  # a printed line above the one that stands over the first line
    if any(
        (top if top is not None else Y[0] - 5 * pitch) + 2 < a[0] < Y[0] - 0.5 * H
        and sum(a[1] - 3 < sum(c) / 2 < a[2] + 3 for c in C) > 1
        for a in part
    ) or (
        roof is not None
        and Y[0] - roof < 6 * pitch
        and min((w[0] for w in W if roof < mid(w)[1] < top and w[2] > x0 and w[0] < x1), default=x0) > C[0][1]
    ):
        raise _Not('a heading over some columns stands above its first line')
    used = {id(w) for row in lines for c in row for w in c}
    in_band = lambda w: Y[0] - 0.7 * H < mid(w)[1] < (end if end is not None else Y[-1] + 0.7 * H)
    beside = [w for w in W if id(w) not in used and in_band(w) and x0 - 0.25 * tw < mid(w)[0] < x1 + 0.25 * tw]
    if beside:
        raise _Not('words beside or between its rows could not be given to a cell')
    under = [
        w
        for w in W
        if id(w) not in used
        and end is None
        and Y[-1] + 0.5 * H < mid(w)[1] < Y[-1] + 1.7 * pitch
        and w[2] > x0
        and w[0] < x1
    ]
    if len(_pieces(under, H)) > 1:
        raise _Not('more rows may follow the last one that could be read')
    after = next(
        (a[0] for a in full if a[0] > Y[-1]), None
    )  # the next full printed line below, however far: rows before it belong to the table
    low = collections.defaultdict(list)
    for w in W:
        if id(w) not in used and after is not None and Y[-1] + 0.5 * H < mid(w)[1] < after and w[2] > x0 and w[0] < x1:
            low[round(mid(w)[1] / (0.5 * pitch))].append(w)
    if (
        end is None
        and any(min(w[0] for w in v) > C[0][1] for v in low.values())
        or any(
            isnum(p[2]) and any(a < (p[0] + p[1]) / 2 < b for a, b in C[1:])
            for v in low.values()
            for p in _pieces(v, H)[1:]
        )
    ):
        raise _Not('more rows may follow the last one that could be read')
    caption = letters(r.get('caption') or '')
    above = collections.defaultdict(list)
    for w in W:
        if (
            id(w) not in used
            and Y[0] - 2.6 * pitch < mid(w)[1] < Y[0] - 0.5 * H
            and w[2] > x0
            and w[0] < x1
            and (top is None or mid(w)[1] > top)
        ):
            above[round(mid(w)[1] / (0.5 * pitch))].append(w)
    for v in above.values():  # a line that starts past the first column names columns; a title or prose starts over it
        t = ' '.join(w[4] for w in v)
        if min(w[0] for w in v) > C[0][1] and letters(t) - caption and re.search(r'[^\W\d]', t):
            raise _Not('words above its first line may be a heading over some columns')
    # ---- one piece of text, one column
    own = lambda a, b: min(
        range(n), key=lambda c: max(0, C[c][0] - b, a - C[c][1]) + 0.001 * abs((a + b) / 2 - sum(C[c]) / 2)
    )
    num = [
        k
        for k in range(n)
        if sum(bool(g[k]) for g in G) >= 3 and sum(isnum(g[k]) for g in G if g[k]) >= 0.5 * sum(bool(g[k]) for g in G)
    ]
    year = lambda t: re.fullmatch(r'\(?(1[5-9]|20)\d\d\)?', t.strip()) is not None
    data = lambda g: any(g[k] for k in num) and sum(isnum(g[k]) and not year(g[k]) for k in num) >= max(
        1, 0.5 * sum(bool(g[k]) for k in num)
    )
    head = next((i for i, g in enumerate(G) if data(g)), None) if num else None
    if head is None:  # no column of numbers: the first lines set apart by a wider space, or by a printed line
        head = next(
            (
                i
                for i in range(1, min(HEAD_MAX, len(G)))
                if any(Y[i - 1] < a[0] < Y[i] for a in full) or Y[i] - Y[i - 1] > 1.45 * pitch
            ),
            None,
        )
        if head is None:
            raise _Not("it can't be told whether its first line names the columns")
        notes.append('The header was read from the spacing only. Check where it ends.')
    while head > 1 and sum(map(bool, G[head - 1])) == 1 and G[head - 1][0]:
        head -= 1  # a label alone just above the data is no header line
    if head == 0:
        raise _Not('no line with column names was found')
    if head > 6:
        raise _Not('too many lines stand above its first row of values')
    if (
        head > 1
        and G[head - 1][0]
        and any(
            _number(G[head - 1][k]).kind in ('point', 'comma') and not re.fullmatch(r'\D*10*(,000)+\D*', G[head - 1][k])
            for k in num
            if k
        )
    ):
        raise _Not('its first row of values could not be told from its column names')
    if any(
        mid(w)[0] < min((v[0] for row in lines[head:] for v in row[0]), default=-1) - 0.5 * H
        for row in lines[:head]
        for w in row[0]
    ):
        raise _Not('words beside the table stand among its column names')
    cells = []  # per printed line: {column: (words, columns it reaches over)}
    for i, row in enumerate(lines):
        P = _pieces([w for c in row for w in c], H)
        at = {}
        for a, b, t, ws in P:
            over = [k for k, (p, q) in enumerate(C) if min(b, q) - max(a, p) > 1]
            k = own(a, b)
            m = (a + b) / 2
            reach = None
            if i < head:
                line = next(
                    (s for s in part if Y[i] < s[0] < (Y[i + 1] if i + 1 < len(Y) else y1) and s[1] - 3 < m < s[2] + 3),
                    None,
                )  # the printed line under a heading says how far it reaches
                cov = [j for j, c in enumerate(C) if line and i + 1 < head and line[1] - 3 < sum(c) / 2 < line[2] + 3]
                if len(cov) > 1:
                    k, reach = cov[0], len(cov)
                elif len(over) > 1:
                    raise _Not('a heading stands over several columns, and no printed line shows how far it reaches')
                elif i + 1 < head and abs(m - sum(C[k]) / 2) > 0.5 * (C[k][1] - C[k][0]) + 0.6 * H and k:
                    raise _Not('a heading may stand over several columns')
            elif len(over) > 1:
                raise _Not(f'a value stands across two columns in printed line {i + 1}')
            if k in at:
                raise _Not(f'two separate pieces of text share a column in printed line {i + 1}')
            at[k] = (ws, reach or 1)
        if i < head and any(
            abs(mid(a)[1] - mid(b)[1]) > 0.6 * H
            for ws, _ in at.values()
            for a in ws
            for b in ws
            if sum(map(str.isalpha, a[4])) > 1 < sum(map(str.isalpha, b[4]))
        ):
            raise _Not('the words of a column name may be in the wrong order')
        taken = [j for k, (_, c) in at.items() for j in range(k, k + c)]
        if len(taken) != len(set(taken)):
            raise _Not('two headings reach over the same column')
        cells.append(at)
    for i, at in enumerate(
        cells[head:], head
    ):  # a value set between two columns, with nothing in the other one, may belong to both
        for k, (ws, _) in at.items():
            m = (min(w[0] for w in ws) + max(w[2] for w in ws)) / 2
            other = [c for j, c in enumerate(cells[head:], head) if j != i and k in c]
            if (
                k
                and len(other) > 1
                and (
                    k - 1 not in at
                    and k > 1
                    and m < min(min(w[0] for w in c[k][0]) for c in other)
                    or k + 1 < n
                    and k + 1 not in at
                    and m > max(max(w[2] for w in c[k][0]) for c in other)
                )
            ):
                raise _Not(f'a value stands between two columns in printed line {i + 1}')
    # ---- printed lines -> rows
    level = []  # a header line with a heading over several columns is a row of its own; the others join
    for i in range(head):
        spans = any(c > 1 for _, c in cells[i].values())
        if level and not spans and not level[-1][1]:
            level[-1][0].append(i)
        else:
            level.append(([i], spans))
    open_ = (
        lambda a, b: re.search(r'(^|\s)(and|or|of|the|in|by|for|to|with|from|per|at|on|a|an)$', a.rstrip(), re.I)
        is not None
        or b.rstrip()[-1:] == ':' != a.rstrip()[-1:]
    )  # a name that can't end there
    groups = [g for g, _ in level]
    nh = len(groups)
    joined = set()
    left = lambda i: min((w[0] for w in lines[i][0]), default=None)
    for i in range(head, len(G)):
        g = G[i]
        prev = groups[-1] if len(groups) > nh else None
        last = G[prev[-1]] if prev else None
        near = prev and Y[i] - Y[i - 1] <= 1.35 * pitch
        on = (
            lambda k: g[k][:1].islower() or g[k][:1] in '(&' or (last[k] or '').rstrip()[-1:] in ('-', ',')
        )  # the words themselves carry on
        filled = [k for k in range(n) if g[k]]
        if (
            near
            and filled
            and not g[0]
            and not any(isnum(g[k]) for k in filled)
            and all(any(G[x][k] for x in prev) and on(k) for k in filled)
        ):
            prev.append(i)
            joined.add(len(groups) - 1)
        elif (
            near
            and filled == [0]
            and last[0]
            and any(last[1:])
            and len(prev) == 1
            and left(i) - left(prev[0]) > 0.6 * H
            and g[0].rstrip()[-1:] != ':'
            and (i + 1 == len(G) or not G[i + 1][0] or left(i + 1) < left(i) - 0.4 * H)
        ):
            prev.append(i)
            joined.add(
                len(groups) - 1
            )  # the rest of a name, set in under its first line, with nothing else set in below it
        elif (
            prev
            and Y[i] - Y[i - 1] <= 1.6 * pitch
            and g[0]
            and last[0]
            and not any(any(G[x][1:]) for x in prev)
            and open_(last[0], g[0] if filled == [0] else '')
        ):
            prev.append(i)
            joined.add(len(groups) - 1)
        elif near and g[0] and on(0) and (filled == [0] or last[0] and not any(any(G[x][1:]) for x in prev)):
            prev.append(i)
            joined.add(len(groups) - 1)  # a row name over two lines
        else:
            groups.append([i])
    rows = []
    for j, gr in enumerate(groups):
        row, k = [], 0
        while k < n:
            ws = [w for i in gr for w in (cells[i].get(k) or ([], 1))[0]]
            span = max((cells[i][k][1] for i in gr if k in cells[i]), default=1)
            c = {
                'text': ' '.join(w[4] for w in ws),
                'runs': [list(m) for m in dict.fromkeys(m for w in ws for m in sorted(w[5]))],
                'col': k,
                'colspan': span,
                'rowspan': 1,
                'bbox': [
                    round(min(w[0] for w in ws), 1),
                    round(min(w[1] for w in ws), 1),
                    round(max(w[2] for w in ws), 1),
                    round(max(w[3] for w in ws), 1),
                ]
                if ws
                else None,
            }
            if j >= nh and len({round(mid(w)[1] / (0.6 * H)) for w in ws}) > 1 and sum(k in cells[i] for i in gr) > 1:
                c['uncertain'] = 'Two printed lines were joined in this cell.'
            elif j >= nh and k in num and ws and not isnum(c['text']):
                c['uncertain'] = 'Letters stand here in a column of numbers.'
            row.append(c)
            k += span
        rows.append(row)
    # ---- one name printed on several lines of the header is one cell, unless a printed line parts it
    parted = lambda a, b, k: any(
        a[3] - 2 < s[0] < b[1] + 2 and s[1] - 3 < sum(C[k]) / 2 < s[2] + 3 for s in ruled or []
    )
    for k in range(n):
        low = None
        for j in range(nh - 1, -1, -1):
            c = next(c for c in rows[j] if c['col'] <= k < c['col'] + c['colspan'])
            if not c['text'] or c is low:
                continue
            if c['colspan'] > 1:
                low = c
                continue  # a heading over several columns may itself stand on two lines
            if low is not None and not parted(c['bbox'], low['bbox'], k):
                a, b = c['bbox'], low['bbox']
                low.update(
                    text=c['text'] + ' ' + low['text'],
                    runs=c['runs'] + [m for m in low['runs'] if m not in c['runs']],
                    bbox=[min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])],
                )
                c.update(text='', runs=[], bbox=None)
            else:
                low = c
    for j in range(nh - 2, -1, -1):
        if not any(c['text'] for c in rows[j]):
            del rows[j]
            groups[j : j + 2] = [groups[j] + groups[j + 1]]
            nh -= 1
            joined = {x - 1 for x in joined}
    if any(
        not any(x['text'] for row in rows[j + 1 : nh] for x in row if x['col'] <= k < x['col'] + x['colspan'])
        for j in range(nh)
        for c in rows[j]
        if c['colspan'] > 1
        for k in range(c['col'], c['col'] + c['colspan'])
    ):
        raise _Not('a heading stands over several columns, and some of them have no name under it')
    text = [[c['text'] for c in row] for row in rows]
    body = text[nh:]
    if len(body) < 2:
        raise _Not('fewer than two rows of values were found')
    for j, row in enumerate(text[nh:], nh):
        filled = [k for k, t in enumerate(row) if t]
        if len(filled) == 1 and filled[0]:
            raise _Not(f'a value stands alone in row {j + 1}, so it may belong to several rows')
        if filled == [0]:
            rows[j][0]['uncertain'] = 'This row has a name and no values. It may be a heading for the rows under it.'
    # ---- what a right reading never shows
    if any(
        k in num and re.fullmatch(r'\d[\d,.]*\s*[-–—]', t[k].strip()) and not all(t[1:])
        for t in body
        for k in range(1, n)
    ):
        raise _Not('a value may belong to two columns')
    if any(not t[0] and sum(map(bool, t)) > 1 for t in body):
        raise _Not("some rows have no name in the first column, so it can't be told which rows a name belongs to")
    for k in range(1, n):  # a text printed beside several rows, cut into one piece a row
        if (
            k not in num
            and sum(
                bool(b[k]) and bool(a[k]) and (b[k][:1].islower() or a[k].rstrip()[-1:] in ',;-')
                for a, b in zip(body, body[1:])
            )
            >= 2
        ):
            raise _Not(f'a text in column {k + 1} seems to run on over several rows')
    cols = [[t[k] for t in body if t[k]] for k in range(n)]
    for k, c in enumerate(cols):
        if len(c) >= 2 and sum(
            re.fullmatch(r'[-+]?\$?\d[\d,.]*\S*\s+[-+(]?\$?\d{1,}[\d,.]*', t.strip()) is not None
            and len(t.split()[0].strip('$*.,')) > 1
            for t in c
        ) >= 0.4 * len(c):
            raise _Not(f'column {k + 1} seems to hold two columns')
        if c and sum(t.strip() in ('$', '%', '£') for t in c) >= 0.6 * len(c):
            raise _Not(f'column {k + 1} holds only signs')
        if c and k and statistics.mean(len(t.split()) for t in c) > 9:
            raise _Not(f'column {k + 1} holds sentences')
        if c and sum(len(set(t.split())) == 1 and len(t.split()) > 2 for t in c) >= 0.3 * len(c):
            raise _Not(f'column {k + 1} seems to hold several columns')
        if not c:
            raise _Not(f'column {k + 1} has no values')
    names = [
        ' '.join(c['text'] for row in rows[:nh] for c in row if c['col'] <= k < c['col'] + c['colspan'] and c['text'])
        for k in range(n)
    ]
    if any(re.search(r'\$ ?\d|\b\d{2,3}(,\d{3})+\b', t) for t in names):
        raise _Not('its header line holds values')
    if any(re.search(r'\b(table|exhibit|figure|chart)\s+[\dIVX]+', t, re.I) for t in names):
        raise _Not('its title could not be told from its column names')
    missing = [k for k in range(1, n) if not names[k]]
    if missing:
        raise _Not(f'column {missing[0] + 1} has no name in the header')
    if any(sum(bool(t) and letters(t) == letters(names[k]) for k, t in enumerate(row)) >= 2 for row in body):
        raise _Not('its column names stand again among the rows')
    for g in groups[nh:]:  # a second line of column names, set between two printed lines as the first one is
        i, later = g[0], [k for k in num if any(G[x][k] for x in g)]
        if (
            later
            and not any(isnum(G[x][k]) for x in g for k in later)
            and any(c.isalpha() for x in g for k in later for c in G[x][k])
            and any(Y[i - 1] < a[0] < Y[i] for a in full)
            and any(Y[g[-1]] < a[0] < (Y[g[-1] + 1] if g[-1] + 1 < len(Y) else 0) for a in full)
        ):
            raise _Not('a second line of column names may stand among its rows')
    if sum(len(re.findall(r'\b(\w+) \1\b', t)) for row in text for t in row) >= 3:
        raise _Not('its words were read twice')
    if top is not None:  # the rules printed above and below the header are a second witness for where it ends
        under_head = next((a[0] for a in full if a[0] > Y[0] and a[0] < Y[-1]), None)
        first = Y[groups[nh][0]]
        last_h = Y[groups[nh - 1][-1]]
        if under_head is not None and not last_h < under_head < first:
            raise _Not('the line printed under its header stands at another place than the header that was read')
    if r.get('caption') is None:
        notes.append('No printed table title was found.')
    empty = sum(not t for row in body for t in row)
    if empty:
        notes.append(f'{empty} cell{"s have" if empty != 1 else " has"} no text. Check that nothing is printed there.')
    own_ = collections.Counter(tuple(m) for row in rows for c in row for m in c['runs'])
    if any(v > 1 for v in own_.values()):
        raise _Not('a piece of its text reaches over two cells')
    if any(not c['runs'] for row in rows for c in row if c['text']):
        raise _Not('some of its words have no tag')
    other = {m for w in W if id(w) not in used for m in w[5]} & set(own_)
    if other:
        raise _Not('a piece of its text also holds words outside the table')
    odd, mixed = odd_numbers(
        {
            k: [
                (j, c['text'])
                for j, row in enumerate(rows[nh:], nh)
                for c in row
                if c['col'] == k and c['colspan'] == 1 and c['text']
            ]
            for k in num
        }
    )
    marked = 0
    for j, row in enumerate(rows):
        for c in row:
            if (j, c['col']) in odd and 'uncertain' not in c:
                c['uncertain'] = odd[j, c['col']]
                marked += 1
    notes += [
        f'Column {k + 1} mixes numbers with and without a decimal point. Compare each of them with the page.'
        for k in mixed
    ]
    if marked:
        notes.append(
            f'{marked} number{"s are" if marked != 1 else " is"} written differently from most others in {"their" if marked != 1 else "its"} column. Compare {"them" if marked != 1 else "it"} with the page. A number without a mark can be wrong too.'
        )
    lines_ = [[round(min(Y[i] for i in gr) - 0.7 * H, 1), round(max(Y[i] for i in gr) + 0.7 * H, 1)] for gr in groups]
    return {
        'rows': rows,
        'header_rows': nh,
        'header_cols': 0 if 0 in num and not all(year(t) for t in cols[0]) else 1,
        'lines': lines_,
        'notes': notes,
        'end': end,
    }


# ---- numbers written differently from the others in their column
SIGNS = re.compile(r'^[\[($£¥€\s]*[-+–—]?\s*[$£¥€]?|[\])%*†‡\s]*$')
SECOND = re.compile(
    r'(?<=\d)\s*[(\[]\s*[^()\[\]]*\d[^()\[\]]*[)\]]$'
)  # a second number in brackets behind the first: a share, a spread, a count
ENOUGH = 3  # the fewest other numbers in a column that can show how its numbers are written
MOST, NEARLY, FEW = 0.6, 0.8, 0.25  # shares of them
Num = collections.namedtuple('Num', 'kind decimals whole core text')  # whole: how many digits stand before the point


def _number(t):
    """How a number is written. kind: plain 1234 · point 12.5 · comma 1,234 or 1,234.5 · dec 12,5 · odd (another mark, a gap or letters inside)."""
    s = re.sub(r'(?<=\d)[a-e]$', '', SIGNS.sub('', t.strip()))
    a, _, b = s.partition('.')
    kind = (
        'plain'
        if re.fullmatch(r'\d+\.?', s)
        else 'point'
        if re.fullmatch(r'\d*\.\d+', s)
        else 'comma'
        if re.fullmatch(r'\d{1,3}(,\d{3})+(\.\d+)?', s)
        else 'dec'
        if re.fullmatch(r'\d+,(\d{1,2}|\d{4,})', s)
        else 'odd'
    )
    return Num(kind, len(b) if kind in ('point', 'comma') else 0, len(re.sub(r'\D', '', a)), s, t)


def _mark_inside(x, rest, first):
    """The sentence for a number with a mark or a gap inside, or ''. Years (1905–06) and, in a first column, classes (15–19) are written that way."""
    marks = ''.join(dict.fromkeys(re.findall(r'[^\d.]', x.core)))
    two = re.fullmatch(r'(\d+)\s?[-–—/]\s?(\d+)', x.core)
    if two and (
        re.fullmatch(r'(1[5-9]|20)\d\d', two[1]) and len(two[2]) in (2, 4) or first and int(two[1]) < int(two[2])
    ):
        return ''
    alike = sum(r.kind == 'dec' if x.kind == 'dec' else r.kind == 'odd' and set(marks) <= set(r.core) for r in rest)
    if rest and not (
        alike < FEW * len(rest) and marks != '/' or sum(r.kind == 'point' for r in rest) >= 0.5 * len(rest)
    ):
        return ''
    shown = ' '.join(marks.replace(',', '').split())
    return (
        f"There is a mark inside this number ({shown}) that most numbers in this column don't have."
        if shown
        else 'A comma stands at an unusual place in this number.'
        if ',' in marks
        else 'There is a gap inside this number.'
        if marks
        else 'The points in this number stand at unusual places.'
    )


def odd_numbers(columns):
    """columns: {column: [(row, text)]}, the values under the header. Returns ({(row, column): sentence}, [column]): the numbers written differently from most others in their
    column (a lost point or comma, a mark or a letter inside), and the columns where so many have no point that the usual way can't be told. A wrong digit in the usual
    form can't be found this way: a number that isn't named may be wrong all the same. Nothing is corrected."""
    two = {
        k for k, vals in columns.items() if sum(bool(SECOND.search(t)) for _, t in vals) > 1
    }  # 120 (45%) beside 98(37%): only the first number is compared
    first = {k: [(j, SECOND.sub('', t) if k in two else t) for j, t in vals] for k, vals in columns.items()}
    F = {k: {j: _number(t) for j, t in vals if re.search(r'\d', t) and isnum(t)} for k, vals in first.items()}
    out = {}
    share = lambda xs, f: sum(map(f, xs)) / len(xs) if xs else 0
    has_point = lambda x: x.decimals > 0
    grouped = lambda x: x.kind == 'comma'
    pointed = {k for k, f in F.items() if len(f) > ENOUGH and share(f.values(), has_point) >= MOST}
    long_ = [x for f in F.values() for x in f.values() if x.whole >= 5]

    def why(x, rest, j, k):
        if any(
            re.search(r'\d[^\W\d_]|[^\W\d_]\d', re.sub(r'(?<=\d)[a-e]$', '', SIGNS.sub('', q))) for q in x.text.split()
        ):
            return 'A letter stands among the digits of this number.'
        if re.search(r'[^\W\d_]', x.core):
            return ''  # a number with words beside it: another kind of value
        if x.kind in ('odd', 'dec'):
            return _mark_inside(x, rest, not k)
        if len(rest) >= ENOUGH:
            if share(rest, lambda r: r.kind == 'dec') >= MOST:
                return 'Most numbers in this column have a comma before their decimals, and this one has none.'
            if (
                k in pointed and not x.decimals and x.core.strip('0') and not (grouped(x) and any(map(grouped, rest)))
            ):  # two of 1,234 among 12.5: a column with two units
                row = [
                    F[c][j] for c in pointed if j in F[c]
                ]  # a row without any point where several columns have them is in another unit (a count under percentages)
                if len(row) < 2 or any(map(has_point, row)):
                    return 'Most numbers in this column have a decimal point, and this one has none.'
            if x.decimals == 3 and any(map(grouped, rest)) and share(rest, has_point) <= 1 - NEARLY:
                return 'Most numbers in this column have no decimal point, and this one has one.'
            if (
                x.decimals
                and share(rest, has_point) >= NEARLY
                and share(rest, lambda r: r.decimals == x.decimals) <= 1 - NEARLY
                and float(x.core.replace(',', '')) >= 0.1
            ):
                return 'Most numbers in this column have a different number of decimals.'
        if x.kind in ('plain', 'point') and x.whole >= 4:
            big = [r for r in rest if r.whole >= 4]
            four = [r for r in big if r.whole == 4]  # some books set the comma from five digits on
            if (
                share(big, grouped) >= MOST
                and (x.whole > 4 or not four or any(map(grouped, four)))
                or x.whole > 4
                and sum(map(grouped, long_)) > 1
                and share(long_, grouped) >= MOST
            ):
                return 'Most long numbers here have a comma between the thousands, and this one has none.'
        if len(rest) >= ENOUGH and '%' not in x.text and share(rest, lambda r: '%' in r.text) >= NEARLY:
            return 'Most numbers in this column have a percent sign, and this one has none.'
        return ''

    for k, f in F.items():
        for j, x in f.items():
            say = why(x, [r for i, r in f.items() if i != j], j, k)
            if say:
                out[j, k] = say
    return out, [
        k
        for k, f in F.items()
        if len(f) > ENOUGH + 1 and k not in pointed and FEW <= share(f.values(), lambda x: x.kind == 'point')
    ]


# ---- which tables are offered
def intake_record(src, sha256):
    """The intake.json beside src when its result is this very file, else None (a tagged book, INTAKE=off, a file edited since)."""
    try:
        j = json.load(open(os.path.join(os.path.dirname(os.path.abspath(src)), 'intake.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return j if isinstance(j, dict) and (j.get('result') or {}).get('sha256') == sha256 else None


DIRECTION = {
    'not_looked_at': 'the direction of its print was not checked',
    'little_text_not_looked_at': 'the direction of its print was not checked',
    'unclear': 'the direction of its print is not clear',
    'upright': 'its words were read in pieces',
    'sideways': 'printed sideways',
    'upside_down': 'printed sideways',
}


def directions(intake):
    """{page: reason} of the pages whose print isn't known to run upright, or None when intake never looked (an older record, or no intake)."""
    parts = [(intake or {}).get(part) or {} for part in ('ocr_layer_test', 'ocr')]
    if not any(part.get('sideways_checked') for part in parts):
        return None
    return {p: DIRECTION[k] for part in parts for p, k in sideways.kinds(part).items()}


def _half(r, near):
    """The region and one on the facing page look like two halves of one table: the rows of the shorter one stand beside rows of the other, once the two
    scans are laid level, and at least one of them has no title. The longer half may have more lines (section names printed on one side only)."""
    for q in near:
        if not q.get('grid') or not r.get('grid') or q['caption'] and r['caption']:
            continue
        few, many = sorted((r['ys'], q['ys']), key=len)
        H = r['H']
        if len(few) < 0.7 * len(many):
            continue
        for up in {y - z for z in few[:3] for y in many[:5] if abs(y - z) <= 3 * H}:
            if sum(any(abs(y - z - up) < 0.3 * H for y in many) for z in few) >= 0.85 * len(few):
                return True
    return False


OPEN = (
    'No printed line closes this table, and tables like this one are wrong more often. Compare three places with the page: '
    "the column names hold nothing from the title or the first row, the last row belongs to the table, and the table doesn't go on over the next page."
)


HALF = 'it may be one half of a table over two facing pages'


def _why_alone(entries, found, k, page):
    """Why entry k of a page can't be a table of this page alone, or ''. entries: {page: its entries}. found: {page: (page, words, regions)}."""
    here, regions = entries[page], found[page][2]
    if len(regions) != len(here) or regions[k]['kind'] != here[k]['kind']:
        return 'too little to tell its rows and columns'
    if here[k].get('continues'):
        return 'it may go on from the page before'
    goes_on = any(x.get('continues', {}).get('page') == page for x in entries.get(page + 1, []))
    if goes_on and k == len(here) - 1 or regions[k]['continued']:
        return 'it may go on over another page'
    if _half(regions[k], [q for z in (page - 1, page + 1) if z in found for q in found[z][2]]):
        return HALF
    return ''


def _hidden_why(page, k, hidden):
    """Why entry k of a page isn't offered because of the headings beside it that the file hides (scantables.hidden_headings()), or ''."""
    beside, linked, _ = hidden
    if beside[page][k:] and beside[page][k].get('names'):
        return tablechecks.HIDDEN_NAMES
    if k == 0 and (page - 1, page) in linked:
        return 'it may go on from the page before'
    if k == len(beside[page]) - 1 and (page, page + 1) in linked:
        return 'it may go on over another page'
    return ''


def _hidden_rows(hidden):
    """For table_offers.json: the hidden headings of each table, and the pages where only hidden lines show a table. A person is told, never the AI."""
    beside, _, second = hidden
    return [
        {'page': n, 'table': k, **{f'hidden_{what}': text for what, text in b.items()}}
        for n in sorted(beside)
        for k, b in enumerate(beside[n])
        if b
    ] + [
        {'page': n, 'rows': r['rows'], 'cols': len(r['cols']), 'found': 'with its hidden lines only'}
        for n, r in sorted(second.items())
    ]


def _rules_around(im, pg, region, above):
    """rules() around a region, in the page's own points. above: how many letter heights over it are looked at."""
    left, top = pg.vis[0], pg.vis[1]
    x0, y0, x1, y1 = region['bbox']
    height = region['H']
    box = (x0 - left, max(0, y0 - above * height - top), x1 - left, y1 + 40 * height - top)
    return [(y + top, a + left, b + left) for y, a, b in rules(im, DPI / 72, box)]


def _picture(page, pg, bbox, path):
    """Saves the picture of a table over the page's full width: a column the OCR missed must show. -> its box on the page."""
    vis = pg.vis
    box = [vis[0], max(vis[1], bbox[1] - 2.4 * AROUND), vis[2], min(vis[3], bbox[3] + 1.6 * AROUND)]
    scale = min(2.6, CROP_MAX / max(box[2] - box[0], box[3] - box[1]))
    corner = (vis[0], vis[1], vis[0], vis[1])
    pic = page.render(scale=scale).to_pil().convert('L')
    pic = pic.crop(tuple(round(v * scale) for v in (a - b for a, b in zip(box, corner))))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pic.save(path, optimize=True)
    return [round(v, 1) for v in box]


def _offer(source, page, n, region, got, caption, crop, crop_box):
    """One table as it is offered. crop: its picture, as (path on disk, name in the offer)."""
    with open(crop[0], 'rb') as f:
        seen = hashlib.sha256(f.read()).hexdigest()
    return {
        'id': f't-{page}-{n}',
        'page': page,
        'source': source,
        'bbox': region['bbox'],
        'crop': crop[1],
        'crop_sha256': seen,
        'crop_box': crop_box,
        'caption': caption,
        'cols': [list(c) for c in region['cols']],
        'lines': got['lines'],
        'rows': got['rows'],
        'header_rows': got['header_rows'],
        'header_cols': got['header_cols'],
        'uncertain': ([OPEN] if got['end'] is None else []) + got['notes'],
        'confidence': 'passed the checks',
        'left_out': [],
    }


def _once_more(offer, end, region, words, im, pg, before, told=''):
    """The later look at a table that passed its reading (lib/tablechecks.py). -> (the offer, '') or (None, why it isn't offered).
    before: the offers a person approved in this run: such a one stays as it was. told: a reason that is known already."""
    import numpy as np

    of = {id(w[5]): w for w in words}
    lines = [[of[id(s)] for ids in row for s in ids if id(s) in of] for row in region['ids']]
    worn = ()
    if end is None:
        page = tablelines.Page(np.asarray(im), DPI / 72, pg.vis)
        end, worn, _ = tablelines.closing(page, region, offer['lines'], offer['header_rows'], lines, words)
    look = tablechecks.Page(offer, region, words, _rules_around(im, pg, region, 8), im, DPI / 72, pg.vis, tuple(worn))
    why = told or tablechecks.refusal(look, end is not None)
    notes = tablechecks.ink_notes(look)
    if before and sha(offer) in before:
        return tablechecks.kept(offer, why, notes), ''
    if why:
        return None, why
    later = {'uncertain': [t for t in offer['uncertain'] if t != OPEN]}
    return {**offer, **later, **({'notes': notes} if notes else {})}, ''


def offers(pdf_path, digest, intake, out_dir, pl=None):
    """Writes <out_dir>/table_offers.json and figures/table_p<page>_<n>.png, and returns the same data. Every entry of the digest's scan_tables is either
    offered, on its own or as a part of a table over several pages (lib/tablespan.py), or named in not_offered. pl: the audit's open pages (lib/plpages.py), so the file isn't read twice."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix, plpages, tablespan  # noqa: F401

    pl = pl or plpages.Pages(pdf_path)
    entries = digest.get('scan_tables') or []
    out = {'version': VERSION, 'source_sha256': None, 'intake_sha256': None, 'offers': [], 'not_offered': []}
    sha_ = (digest.get('source') or {}).get('sha256') or hashlib.sha256(open(pdf_path, 'rb').read()).hexdigest()
    out['source_sha256'] = ((intake or {}).get('source') or {}).get('sha256') or sha_
    out['intake_sha256'] = sha_ if intake else None
    if entries:
        side = directions(intake)
        by = collections.defaultdict(list)
        doc = pdfium.PdfDocument(pdf_path)
        before = tablechecks.approved(out_dir)
        found, tags = {}, None
        for e in entries:
            by[e['page']].append(e)
        for p in by:
            pg = pl.pages[p - 1]
            W = scantables.page_words(pg.chars, pg.vis)
            regions = [r for r in scantables.find(W, pg.width, pg.height) if r['kind'] in ('table', 'unclear')]
            found[p] = (pg, W, regions)
        hidden = scantables.hidden_headings(pl.pages, {p: v[2] for p, v in found.items()})
        if rows := _hidden_rows(hidden):
            out['hidden'] = rows
        for p, es in by.items():
            pg, W, R = found[p]
            im = None
            n = 1  # a table that only the later look stops keeps its number, so the ones after it keep theirs
            for k, e in enumerate(es):
                told = _hidden_why(p, k, hidden)
                try:
                    if side is None:
                        raise _Not('the direction of its print was not checked')
                    if p in side:
                        raise _Not(side[p])
                    if alone := _why_alone(by, found, k, p):
                        raise _Not(told if told and alone == HALF else alone)  # what the page says comes first
                    if im is None:
                        im = doc[p - 1].render(scale=DPI / 72).to_pil().convert('L')
                    try:
                        got = read(R[k], W, _rules_around(im, pg, R[k], 5), pg.height)
                    except _Not as why:
                        raise _Not(told or str(why)) from None
                except _Not as why:
                    out['not_offered'].append({'page': p, 'why': str(why)})
                    continue
                name = f'figures/table_p{p:03d}_{n}.png'
                f = os.path.join(out_dir, name)
                o = _offer(
                    sha_, p, n, R[k], got, e.get('caption'), (f, name), _picture(doc[p - 1], pg, R[k]['bbox'], f)
                )
                if tags is None:
                    tags = pikepdf.open(pdf_path)
                why = (
                    'its headers could not be tied to its values'
                    if check(o, o['header_rows'], o['header_cols'])
                    else ''
                    if buildable(tags, o)
                    else "its words can't be taken out of the text around them without changing the reading order"
                )
                if not why:
                    n += 1
                    o, why = _once_more(o, got['end'], R[k], W, im, pg, before, told)
                if why:
                    out['not_offered'].append({'page': p, 'why': why})
                    os.remove(f)
                else:
                    out['offers'].append(o)
        if side is not None:
            tags = tags or pikepdf.open(pdf_path)
            tablespan.add_offers(
                out, tablespan.Book(pl.pages, doc, tags, by, found, hidden, side, before, sha_, out_dir)
            )
        doc.close()
        if tags is not None:
            tags.close()
    json.dump(out, open(os.path.join(out_dir, FILE), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return out


# ---- the person's choice
def sha(offer):
    """sha256 over the whole offer: the file it was read from, page, boxes, picture, words, rows, columns, spans, proposed headers and every caution shown.
    An offer that a person approved before a later check was there keeps its fingerprint: what that check added stands apart."""
    later = {'approved_before', 'notes'} if offer.get('approved_before') else set()
    shown = {k: v for k, v in offer.items() if k not in later}
    return hashlib.sha256(
        json.dumps(shown, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()


def row_pages(offer: dict) -> list[int]:
    """The page of each row: an offer over several pages names its rows part by part (lib/tablespan.py)."""
    if not offer.get('parts'):
        return [offer['page']] * len(offer['rows'])
    return [part['page'] for part in offer['parts'] for _ in range(*part['rows'])]


def _plan(offer, header_rows, header_cols):
    rows = offer['rows']
    whole = lambda v: isinstance(v, int) and not isinstance(v, bool)
    if offer.get('left_out'):
        raise Refused("Some words of this table are in no cell, so it can't be built.")
    if not whole(header_rows) or not whole(header_cols):
        raise Refused('The number of header rows and header columns must be whole numbers.')
    if not 0 <= header_rows <= min(HEAD_MAX, len(rows) - 1):
        raise Refused(f'This table can have from 0 to {min(HEAD_MAX, len(rows) - 1)} header rows.')
    if not 0 <= header_cols < len(offer['cols']):
        raise Refused(f'This table can have from 0 to {len(offer["cols"]) - 1} header columns.')
    if not header_rows and not header_cols:
        raise Refused('A table requires at least one header row or header column.')
    if offer.get('parts') and header_rows != offer['header_rows']:
        n = offer['header_rows']
        raise Refused(f'The later pages print {n} header row{"s" if n > 1 else ""} again, so this table needs {n}.')
    low = [j for j, row in enumerate(rows) if any(c['colspan'] > 1 for c in row) and j >= header_rows]
    if low:
        raise Refused(f'Row {low[0] + 1} holds a heading over several columns, so it must be one of the header rows.')
    if header_rows and not any(c['text'] for c in rows[header_rows - 1]):
        raise Refused(f"Row {header_rows} is empty, so it can't be a header row.")
    seen = collections.Counter((p, *m) for p, row in zip(row_pages(offer), rows) for c in row for m in c['runs'])
    if any(v > 1 for v in seen.values()):
        raise Refused("A piece of text belongs to two cells, so this table can't be built.")
    for row in rows:
        if [j for c in row for j in range(c['col'], c['col'] + c['colspan'])] != list(range(len(offer['cols']))):
            raise Refused("The cells of a row don't fill its columns once each, so this table can't be built.")
    try:
        return tablegrid.plan(
            [[tablegrid.Cell(c['colspan'], c['rowspan'], not c['text'].strip()) for c in row] for row in rows],
            header_rows=header_rows,
            header_cols=header_cols,
        )
    except tablegrid.Refused as e:
        t = str(e)
        raise Refused(t[:1].upper() + t[1:] + '.')


def check(offer, header_rows, header_cols):
    """'' when the table can be built with this many header rows and columns, else one sentence for the person."""
    try:
        _plan(offer, header_rows, header_cols)
        return ''
    except Refused as e:
        return str(e)


# ---- building an approved table
INLINE = listrule.INLINE
HOSTS = {'Document', 'DocumentFragment', 'Part', 'Art', 'Sect', 'Div', 'StructTreeRoot'}


def _ids(node, out):
    """{ID: element} of an ID tree, /Kids included."""
    a = node.get('/Names')
    for i in range(0, len(a) if a is not None else 0, 2):
        out[bytes(a[i])] = a[i + 1]
    for k in node.get('/Kids') or []:
        _ids(k, out)
    return out


def _slots(node, out):
    """{key: its /Nums array and position} of the tag-tree index, /Kids included."""
    a = node.get('/Nums')
    for i in range(0, len(a) if a is not None else 0, 2):
        out[int(a[i])] = (a, i + 1)
    for k in node.get('/Kids') or []:
        _slots(k, out)
    return out


def build(pdf, page, offer, header_rows, header_cols, only_check=False):
    """Tags the table of an approved offer on page (from 1) of an open pikepdf PDF. Every check comes first: Refused means nothing was changed.
    only_check: stops after the checks and returns None (buildable()).
    -> {'obj', 'rows', 'cols', 'cells_to_TH', 'cells_with_headers', 'moved_runs'}. The caller checks the approval and its sha."""
    plan = _plan(offer, header_rows, header_cols)
    st = pdf.Root.get('/StructTreeRoot')
    if st is None or '/ParentTree' not in st:
        raise Refused('The PDF has no tags to build a table from.')
    if not 1 <= page <= len(pdf.pages) or page != offer['page']:
        raise Refused('The table belongs to another page.')
    pg = pdf.pages[page - 1].obj
    slots = _slots(st.ParentTree, {})
    RM = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (st.get('/RoleMap') or {}).items()}

    def kind(e):
        t, seen = str(e.get('/S', '')).lstrip('/'), set()
        while t in RM and t not in seen:
            seen.add(t)
            t = RM[t]
        return t

    forms = {}

    def entry(m):  # run -> (the index array, its place)
        s, i = m
        if s and s not in forms:
            f = pdf.get_object((s, 0))
            if not isinstance(f, pikepdf.Stream):
                raise Refused('The page changed since the table was read. Start the review again.')
            forms[s] = f
        key = (forms[s] if s else pg).get('/StructParents')
        slot = slots.get(int(key)) if key is not None else None
        arr = slot[0][slot[1]] if slot else None
        if not isinstance(arr, pikepdf.Array) or i >= len(arr):
            raise Refused('A word of this table is not in the tag tree.')
        return arr, i

    def kids(e):
        k = e.get('/K')
        return [] if k is None else [k[i] for i in range(len(k))] if isinstance(k, pikepdf.Array) else [k]

    is_el = lambda k: isinstance(k, pikepdf.Dictionary) and str(k.get('/Type', '')) not in ('/MCR', '/OBJR')

    def run(
        k, at
    ):  # a kid that is a marked run of this page -> (stream, MCID); another page's -> ('other', …); else None
        if isinstance(k, int):
            return (0, k) if at == pg.objgen else ('other', k)
        if isinstance(k, pikepdf.Dictionary) and str(k.get('/Type', '')) == '/MCR':
            own = k.Pg.objgen if '/Pg' in k else at
            s = k.Stm.objgen[0] if isinstance(k.get('/Stm'), pikepdf.Stream) else 0
            return (s, int(k.MCID)) if own == pg.objgen else ('other', int(k.MCID))
        return None

    cell_of = {tuple(m): (j, i) for j, row in enumerate(offer['rows']) for i, c in enumerate(row) for m in c['runs']}
    if not cell_of:
        raise Refused('This table holds no tagged words.')
    owner = {}
    for m in cell_of:
        arr, i = entry(m)
        e = arr[i]
        if not isinstance(e, pikepdf.Dictionary) or e.objgen == (0, 0):
            raise Refused(
                'A word of this table is no longer in the tag tree: another step took it out. The table was left as it is.'
            )
        owner[m] = e

    # ---- the chain above each run, up to the part of the document that holds the paragraphs
    def chain(e):
        out = [e]
        while kind(out[-1]) not in HOSTS:
            up = out[-1].get('/P')
            if not isinstance(up, pikepdf.Dictionary) or len(out) > 60:
                raise Refused('The tags around this table could not be read.')
            if kind(up) in ('Table', 'TR', 'TH', 'TD', 'Figure', 'Formula', 'Caption', 'TOC', 'TOCI', 'Note', 'Form'):
                raise Refused(
                    "Some of this table's words already belong to another table, picture, note or list of contents."
                )
            out.append(up)
        return out

    chains = {}
    for e in owner.values():
        if e.objgen not in chains:
            chains[e.objgen] = chain(e)
    host = {c[-1].objgen: c[-1] for c in chains.values()}
    if len(host) != 1:
        raise Refused("This table's words belong to different parts of the document.")
    host = next(iter(host.values()))
    blocks = {c[-2].objgen: c[-2] for c in chains.values() if len(c) > 1}
    if any(len(c) < 2 for c in chains.values()):
        raise Refused("Some of this table's words stand outside any paragraph.")
    at_host = host.Pg.objgen if '/Pg' in host else None
    hk = kids(host)
    place_ = {k.objgen: i for i, k in enumerate(hk) if is_el(k)}
    if any(g not in place_ for g in blocks):
        raise Refused('The tags around this table could not be read.')
    # ---- every run under those blocks, in reading order
    order, parent = [], {}

    def walk(e, at, depth=0):
        if depth > 60:
            raise Refused('The tags around this table could not be read.')
        at = e.Pg.objgen if '/Pg' in e else at
        for k in kids(e):
            m = run(k, at)
            if m is not None:
                order.append((m, e))
                parent[m] = e
            elif is_el(k):
                walk(k, at, depth + 1)
            elif isinstance(k, pikepdf.Dictionary):
                order.append((('object', k.Obj.objgen if '/Obj' in k else 0), e))

    lo, hi = min(place_[g] for g in blocks), max(place_[g] for g in blocks)
    for i in range(lo, hi + 1):
        if not is_el(hk[i]):
            raise Refused("Other content stands between this table's words in the tag tree.")
        walk(hk[i], at_host)
    seq = [m for m, _ in order]
    first, last = (
        min(seq.index(m) if m in seq else -1 for m in cell_of),
        max((len(seq) - 1 - seq[::-1].index(m) for m in cell_of if m in seq), default=-1),
    )
    if first < 0 or any(parent[m].objgen != owner[m].objgen for m in cell_of):
        raise Refused("The tag tree and its index don't agree about this table's words.")
    if any(m not in cell_of for m in seq[first : last + 1]):
        raise Refused(
            "Other text of the page is read between this table's words, so building the table would change the reading order."
        )
    for (
        g,
        b,
    ) in (
        blocks.items()
    ):  # text before the table in one block and after it in the same block: the table can't stand on one side of both
        here = [m for m, e in order if any(x.objgen == g for x in (chains.get(e.objgen) or _up(e, g)))]
        if here and here[0] not in cell_of and here[-1] not in cell_of:
            raise Refused(
                "This table stands in the middle of one paragraph or list, so it can't be taken out without changing the reading order."
            )

    # ---- what moves: a run, or the whole inline element around it (a corrected spelling, a language, a link)
    def under(e, at):
        at = e.Pg.objgen if '/Pg' in e else at
        out = []
        for k in kids(e):
            m = run(k, at)
            out += [m] if m is not None else under(k, at) if is_el(k) else []
        return out

    move, langs = collections.defaultdict(list), collections.defaultdict(set)
    done = {}
    for m in (m for row in offer['rows'] for c in row for m in map(tuple, c['runs'])):
        c = chains[owner[m].objgen]
        top = None
        at = next((x.Pg.objgen for x in c if '/Pg' in x), at_host)
        for e in c[:-1]:
            if kind(e) not in INLINE:
                break
            top = e
        where = cell_of[m]
        rest = c[c.index(top) + 1 : -1] if top is not None else c[:-1]
        if top is not None and {cell_of.get(x) for x in under(top, at)} != {where}:
            raise Refused('A link or a corrected word of this table reaches over two cells.')
        for e in rest:
            if any(a in e for a in ('/ActualText', '/Alt', '/E')):
                raise Refused('A paragraph of this table has its own spoken text, which would be lost in the table.')
        langs[where].add(next((str(e.Lang) for e in rest if '/Lang' in e), None))
        item = ('el', top) if top is not None else ('run', m)
        key = top.objgen if top is not None else m
        if key not in done:
            done[key] = where
            move[where].append(item)
    if any(len(v) > 1 for v in langs.values()):
        raise Refused('A cell of this table holds words in two languages that are marked on whole paragraphs.')
    ids = _ids(st.IDTree, {}) if '/IDTree' in st else {}
    if only_check:
        return None
    # ==== from here on everything is written
    new = lambda s, par, **k: pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N('/' + s), P=par, Pg=pg, **k))
    table = new('Table', host)
    made, cells, n_h = [], {}, 0
    trs = []
    stem = f'table-{page}-{table.objgen[0]}'
    while any(i.startswith(stem.encode()) for i in ids):
        stem += 'x'
    for j, row in enumerate(offer['rows']):
        tr = new('TR', table)
        tds = []
        for i, c in enumerate(row):
            info = plan['cells'][(j, i)]
            e = new('TH' if info['th'] else 'TD', tr)
            cells[j, i] = e
            attr = pikepdf.Dictionary(O=N.Table)
            if info['th']:
                attr.Scope = N('/' + info['scope'])
            if c['colspan'] > 1:
                attr.ColSpan = c['colspan']
            if len(attr) > 1:
                e.A = attr
            e.K = pikepdf.Array([])
            if langs[j, i] and None not in langs[j, i]:
                e.Lang = pikepdf.String(next(iter(langs[j, i])))
            made.append(((j, i), e, info))
            tds.append(e)
        tr.K = pikepdf.Array(tds)
        trs.append(tr)
    table.K = pikepdf.Array(trs)
    for at, e, info in made:  # header links, where a Scope alone can't say which headers a value has
        if not info['headers']:
            continue
        for h in info['headers']:
            if '/ID' not in cells[h]:
                name = f'{stem}-r{h[0] + 1}c{h[1] + 1}'.encode()
                cells[h].ID = pikepdf.String(name)
                ids[name] = cells[h]
        d = e.get('/A') or pikepdf.Dictionary(O=N.Table)
        d.Headers = pikepdf.Array([cells[h].ID for h in info['headers']])
        e.A = d
        n_h += 1
    gone = set(cell_of)
    taken = {top.objgen for v in move.values() for what, top in v if what == 'el'}

    def strip(e, at):  # takes the moved runs out; True when nothing is left in e
        at = e.Pg.objgen if '/Pg' in e else at
        keep = []
        for k in kids(e):
            if is_el(k):
                if k.objgen in taken:
                    continue
                if kids(k) and strip(k, at):  # (an element that was empty before stays: it isn't this step's)
                    if '/ID' in k:
                        ids.pop(bytes(k.ID), None)
                    continue
            elif run(k, at) in gone:
                continue
            keep.append(k)
        if len(keep) != len(kids(e)):
            e.K = pikepdf.Array(keep)
        return not keep

    emptied = set()
    for i in range(lo, hi + 1):
        had = bool(kids(hk[i]))
        if strip(hk[i], at_host) and had:
            emptied.add(i)
            if '/ID' in hk[i]:
                ids.pop(bytes(hk[i].ID), None)
    before = next(
        (
            i
            for i in range(lo, hi + 1)
            if i not in emptied and i == place_[next(g for g in blocks if place_[g] == lo)] and seq[0] not in cell_of
        ),
        None,
    )  # the first block keeps text printed before the table
    put = before + 1 if before is not None else lo
    host.K = pikepdf.Array(
        [k for i, k in enumerate(hk[:put]) if i not in emptied]
        + [table]
        + [k for i, k in enumerate(hk[put:], put) if i not in emptied]
    )
    for where, items in move.items():
        e = cells[where]
        ks = []
        for what, x in items:
            if what == 'el':
                x.P = e
                ks.append(x)
                continue
            ks.append(x[1] if not x[0] else pikepdf.Dictionary(Type=N.MCR, Pg=pg, Stm=forms[x[0]], MCID=x[1]))
            arr, i = entry(x)
            arr[i] = e
        e.K = pikepdf.Array(ks)
    if ids:
        st.IDTree = pikepdf.Dictionary(
            Names=pikepdf.Array([v for k in sorted(ids) for v in (pikepdf.String(k), ids[k])])
        )
    return {
        'obj': f'{table.objgen[0]} {table.objgen[1]}',
        'rows': len(offer['rows']),
        'cols': len(offer['cols']),
        'cells_to_TH': sum(i['th'] for _, _, i in made),
        'cells_with_headers': n_h,
        'moved_runs': len(cell_of),
    }


def buildable(pdf, offer):
    """Whether the table can be built in this PDF as it stands, so that nobody is asked to approve one that can't be. The executor looks again: an earlier step may have changed the tags."""
    try:
        build(pdf, offer['page'], offer, offer['header_rows'], offer['header_cols'], only_check=True)
        return True
    except Refused:
        return False


def _up(e, g):
    out = [e]
    while out[-1].objgen != g and isinstance(out[-1].get('/P'), pikepdf.Dictionary) and len(out) < 60:
        out.append(out[-1].P)
    return out
