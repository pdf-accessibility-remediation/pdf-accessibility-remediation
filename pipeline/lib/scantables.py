"""scantables.py: likely printed tables on scanned pages, found from where the OCR words sit. No model, no drawing, no PDF here.

The auto-tagger builds no table on a scan: each OCR word is a marked run of its own, set into paragraphs or lists. This finds the pages
where the words stand in rows and columns, so the AI and a person know that a table is there (checklist 5.9, 6.5; WCAG 1.3.1).

    page_words(chars, vis)        [x0, top, x1, bottom, text, runs] of a page's words, from the audit's characters
    find(words, w, h)             the regions of one page: kind "table", "unclear", or why it is none (contents, index, …)
    says_continued(regions, …)    marks a page's first table when a line "(continued)" stands right above it
    hidden_headings(pages, found) the titles and column names beside found tables that the file hides from a reader; for the offers only
    book(pages)                   the digest's scan_tables: one entry a region, with its caption, what is unsure, what it may continue

It only looks. Nothing is tagged, moved or hidden because of it, and a region is never called more than likely: rows, columns and headers
read from positions alone can be wrong, so a person checks each one against the page.
"""

import re, statistics

NUM = re.compile(
    r'^[\[($£¥€]*[-+–—]?[\dOolI]*\d[\d,.\'’:/%\-–—]*[\])%*†‡a-e]?$|^[-–—.…·•*]{1,6}$|^n\.?a\.?$|^nil$', re.I
)
CAP = re.compile(r'^\W{0,3}(table|tab\.|appendix table)\s*([0-9]+|[ivxl]+)\b', re.I)
PROSE = re.compile(
    r'^\W{0,3}table\s+(?:[0-9]+|[ivxl]+)(?:[.\-–][0-9]+)*[a-z]?[,)]?\s+(shows?|showed|gives?|gave|lists?|listed|presents?|summari[sz]es|indicates?|reports?|compares?|traces?|contains?|provides?|illustrates?|and|or|is|are|was|were|in|for|of|to|that|which|also|below|above|\)|,)(\s|$)',
    re.I,
)
CONT = re.compile(r'\bcontin(ued|uation)\b|\bcont[’\'.]?d\b|\(cont\.?\)', re.I)
LEAD = re.compile(r'[.…·_]{3,}|(?:\. ){3,}')
NOTE = re.compile(r'^\W{0,3}(sources?|notes?|based on|adapted from)\b|^[*†‡]|^[a-e1-9]?\s?[A-Z][a-z]+ .{60,}', re.I)
LISTS = re.compile(r'contents|illustrations|figures|tables|plates|maps', re.I)
CONTENTS = re.compile(
    r'\W*(?:table of |list of )?(?:contents|illustrations|figures|tables|plates|maps)\W*', re.I
)  # a line that is only this
ENTRY = re.compile(r'\(\d{1,3}[a-z]?\)\.?')  # "(12)" alone in the first cell: a numbered example
GOES = re.compile(r'p{1,2}\.\s*\d+')  # "p. 169": where a step of an identification key goes
STEP = re.compile(r'\d{1,3}[a-z]?[.)]?')  # "6." in the first column: the number of a key's step
WORDS_MIN = 12  # a page with fewer words holds no table this can see

isnum = lambda t: bool(t.split()) and sum(bool(NUM.match(q)) for q in t.split()) >= 0.6 * len(t.split())
numeric_row = lambda r: sum(isnum(c['t']) for c in r) >= 2
text_of = lambda line: ' '.join(w[4] for w in line['w'])


def page_words(chars, vis=None, hidden=False):
    """The page's words as [x0, top, x1, bottom, text, {(stream, MCID)}], in the order the file draws them. A scan's layer may cut a word
    into several runs: the pieces join when they touch on one line. vis: the visible page area; words outside it are left out. hidden: with the words
    the file hides from a reader."""
    out, last = [], None
    for c in chars:
        if c.get('tag') == 'Artifact' and not hidden:
            continue
        if c['text'].isspace():
            last = None
            continue
        y = (c['top'] + c['bottom']) / 2
        if (
            last is not None
            and abs(y - last['y']) < 3
            and -3 < c['x0'] - last['w'][2] < 0.28 * max(c['bottom'] - c['top'], 4)
        ):
            w = last['w']
            w[2] = max(w[2], c['x1'])
            w[1] = min(w[1], c['top'])
            w[3] = max(w[3], c['bottom'])
            w[4] += c['text']
        else:
            last = {'w': [c['x0'], c['top'], c['x1'], c['bottom'], c['text'], set()], 'y': y}
            out.append(last['w'])
        if c.get('mcid') is not None:
            last['w'][5].add((c.get('mcs') or 0, c['mcid']))
    if vis is not None:
        out = [w for w in out if vis[0] <= (w[0] + w[2]) / 2 <= vis[2] and vis[1] <= (w[1] + w[3]) / 2 <= vis[3]]
    return out


def lines_of(W):
    """(lines, letter height): words grouped in printed lines by their middles, each line's words left to right."""
    hs = [w[3] - w[1] for w in W if any(c.isalnum() for c in w[4])] or [8]
    H = max(statistics.median(hs), 1)
    L = []
    for w in sorted(W, key=lambda w: (w[1] + w[3]) / 2):
        m = (w[1] + w[3]) / 2
        for q in reversed(L[-4:]):
            if abs(q['m'] - m) < 0.55 * H:
                q['w'].append(w)
                q['m'] += (m - q['m']) / len(q['w'])
                break
        else:
            L.append({'m': m, 'w': [w]})
    for q in L:
        q['w'].sort(key=lambda w: w[0])
    return sorted(L, key=lambda q: q['m']), H


def cells_of(line, H, gap):
    """Cells of a line: words parted by a gap wider than gap, or by a dot leader."""
    out = []
    for w in line['w']:
        s = LEAD.sub('', w[4])
        lead = bool(LEAD.search(w[4])) or re.fullmatch(r'[.…·_\s]+', w[4]) is not None
        ids = w[5:6]
        if lead and not s.strip('.… '):
            if out:
                out[-1]['lead'] = True
                out[-1]['i'] += ids
            continue
        x1 = w[0] + (w[2] - w[0]) * max(len(s), 1) / max(len(w[4]), 1) if lead else w[2]
        if out and not out[-1].get('lead') and w[0] - out[-1]['x1'] < gap:
            out[-1]['x1'] = max(out[-1]['x1'], x1)
            out[-1]['t'] += ' ' + s
            out[-1]['i'] += ids
        else:
            out.append({'x0': w[0], 'x1': x1, 't': s, 'i': list(ids)})
        if lead:
            out[-1]['lead'] = True
    return [c for c in out if c['t'].strip()]


def columns(rows, x0, x1, H):
    """Column intervals: x ranges left blank in at least 85% of the rows, at least .6 letter heights wide, part them."""
    n = int(x1 - x0) + 1
    cov = [0] * n
    for r in rows:
        for c in r:
            for x in range(max(0, int(c['x0'] - x0)), min(n, int(c['x1'] - x0) + 1)):
                cov[x] += 1
    lim = 0.15 * len(rows)
    cols, a = [], None
    for x in range(n + 1):
        on = x < n and cov[x] > lim
        if on and a is None:
            a = x
        if not on and a is not None:
            if cols and a - cols[-1][1] < max(3, 0.6 * H):
                cols[-1][1] = x
            else:
                cols.append([a, x])
            a = None
    return [(x0 + a, x0 + b) for a, b in cols if b - a > 2]


def is_title(L, k):
    t = text_of(L[k])
    return bool(CAP.match(t)) and not PROSE.match(t) and not re.match(r'\)?\s*;|\)\s*,', t[CAP.match(t).end() :])


def find(W, w, h):
    """The regions of a page of width w and height h (top-left origin) where words stand in rows and columns."""
    if not W:
        return []
    L, H = lines_of(W)
    gaps = sorted(b[0] - a[2] for q in L for a, b in zip(q['w'], q['w'][1:]) if b[0] - a[2] > 0.15 * H)
    g = gaps[int(0.3 * len(gaps))] if gaps else 0
    read = lambda gap: _read(L, [cells_of(q, H, gap) for q in L], H, w, h)
    widest = max(1.35 * H, min(1.9 * g, 2.8 * H))  # wider on a typewritten page, whose word gaps are wide
    out = read(widest)
    if g < H:
        return out
    # on a page that is nearly all grid g is a gap between columns, wider than a letter is high, and the wide limit joins columns: an area of 10 rows
    # or more read at the plain limit takes the place of what the wide one made of it, never of a table it only calls unclear
    on = lambda a, b: a['bbox'][1] < b['bbox'][3] and b['bbox'][1] < a['bbox'][3]
    near = [
        r
        for r in read(1.35 * H)
        if r['grid']
        and r['rows'] >= 10
        and (r['kind'] == 'table' or r['kind'] == 'unclear' and not any(q['kind'] == 'table' and on(r, q) for q in out))
    ]
    return sorted([r for r in out if not any(on(r, q) for q in near)] + near, key=lambda r: r['bbox'][1])


def _read(L, C, H, w, h):
    """The regions of a page's lines, once each is cut into cells."""
    out = []
    title = [bool(CAP.match(text_of(q))) for q in L]
    tx0 = min((c['x0'] for r in C for c in r), default=0)
    tx1 = max((c['x1'] for r in C for c in r), default=w)
    TW = max(tx1 - tx0, 1)
    wide = lambda r: any(c['x1'] - c['x0'] > 0.62 * TW for c in r)
    i = 0
    while i < len(C):
        if len(C[i]) < 2 or wide(C[i]):
            i += 1
            continue
        j, last, miss = i + 1, i, 0
        while j < len(C) and not (
            title[j] and j > i + 1
        ):  # a new title starts a new region; up to 2 one-cell or wide lines
            if len(C[j]) >= 2 and not wide(C[j]):
                last, miss = j, 0  #   may stand between two rows
            else:
                miss += 1
            if (
                miss > (3 if len(C[last]) >= 3 else 2)
                or L[j]['m'] - L[last]['m'] > (11 if len(C[last]) >= 3 else 7) * H
            ):
                break
            j += 1
        start, i = i, last + 1
        R = C[start : last + 1]
        ts = {k for k in range(len(R)) if CAP.match(' '.join(c['t'] for c in R[k]))}
        if ts:
            R = (
                [r for k, r in enumerate(R) if k > max(x for x in ts if x <= len(R) // 2)]
                if min(ts) <= len(R) // 2
                else R[: min(ts)]
            )  # the title is no row
        M = [r for r in R if len(r) >= 2 and not wide(r)]
        if len(M) < 4:
            continue
        n_ = sorted(map(len, M))[int(0.75 * (len(M) - 1))]
        core = [r for r in M if len(r) >= max(2, 0.7 * n_)]  # the fullest rows show the columns
        a, b = min(c['x0'] for r in M for c in r), max(c['x1'] for r in M for c in r)
        cols = columns(core, a, b, H)
        if len(cols) < 2:
            continue
        reg = _region(L, C, H, cols, a, b, start, last, R, M, title, wide, h)
        if reg:
            out.append(reg)
    return out + _titled(L, C, H, out, h)


def _titled(L, C, H, found, h):
    """A printed table title with two or more rows under it and no region of its own: too few or too uneven rows to say more, so it is "unclear" for a
    person, never left out in silence. A contents page or a list of tables (three titles or more) is neither."""
    half = {}
    mid = (
        min(z['x0'] for y in C for z in y) + max(z['x1'] for y in C for z in y)
    ) / 2  # a title in one column of a two-column page: only that column's words count
    for k, r in enumerate(C):
        c = next(
            (
                c
                for i, c in enumerate(r)
                if len(r) > 1
                and CAP.match(c['t'])
                and not (i and c['t'].startswith('table'))
                and (
                    not re.search(r'\w', c['t'][CAP.match(c['t']).end() :])
                    or i
                    and c['x0'] > mid - 2 * H
                    and re.match(r'\s*[.:]\s*[A-Z]', c['t'][CAP.match(c['t']).end() :])
                )
            ),
            None,
        )
        if c:
            half[k] = (c['x1'] + c['x0']) / 2 < mid, mid
    inside = lambda k, x: [c for c in C[x] if k not in half or ((c['x0'] + c['x1']) / 2 < half[k][1]) == half[k][0]]
    pitch = statistics.median([b['m'] - a['m'] for a, b in zip(L, L[1:])] or [0])

    def runs_on(
        k,
    ):  # the sentence on the line before goes on into it ("... as shown in / Table 9."), at the text's own spacing
        top = next(
            (c for c in C[k] if CAP.match(c['t'])), C[k][0]
        )  # only a line that stands over the title counts, not prose beside it
        x = next(
            (x for x in range(k - 1, -1, -1) if any(c['x0'] < top['x1'] and c['x1'] > top['x0'] for c in inside(k, x))),
            None,
        )
        t = ' '.join(c['t'] for c in inside(k, x)) if x is not None else ''
        return len(t) > 25 and not re.search(r'[.:!?]\W*$', t) and L[k]['m'] - L[x]['m'] < 1.3 * pitch

    ks = sorted(k for k in {k for k in range(len(L)) if is_title(L, k)} | set(half) if not runs_on(k))
    if not ks or len(ks) > 2 or any(LISTS.search(text_of(q)) and CONTENTS.fullmatch(text_of(q)) for q in L[:3]):
        return []
    out = []
    told = [r for r in found if r['kind'] in ('table', 'unclear')]
    for k in ks:
        end = next((x for x in ks if x > k), len(L))
        y = L[k]['m']
        if any(r['bbox'][3] > y and (r['top_line'] < end) for r in told):
            continue
        rows = []
        last = k
        for x in range(k + 1, min(end, k + 30)):
            if NOTE.match(' '.join(c['t'] for c in inside(k, x))) and rows or L[x]['m'] - L[last]['m'] > 6 * H:
                break
            if len(inside(k, x)) >= 2:
                rows.append(x)
            last = x
        if len(rows) < 2:
            continue
        cells = [c for x in rows for c in inside(k, x)]
        n = max(len(inside(k, x)) for x in rows)
        a, b = min(c['x0'] for c in cells), max(c['x1'] for c in cells)
        out.append(
            {
                'bbox': [round(a, 1), round(L[rows[0]]['m'] - H, 1), round(b, 1), round(L[rows[-1]]['m'] + H, 1)],
                'cols': [(round(a, 1), round(b, 1))] * n,
                'rows': len(rows),
                'kind': 'unclear',
                'why': ['a table title', 'too few or uneven rows to read'],
                'caption': next(c['t'] for c in inside(k, k) if CAP.match(c['t'])) if k in half else text_of(L[k]),
                'continued': bool(CONT.search(text_of(L[k]))),
                'num': 0,
                'words': 0,
                'fill': 0,
                'grid': [],
                'ids': [],
                'ys': [],
                'spans': [],
                'H': round(H, 1),
                'top_line': k,
            }
        )
    return out


def _region(L, C, H, cols, a, b, start, last, R, M, title, wide, h):
    n = len(cols)
    own = {id(r) for r in R}
    K = [k for k in range(start, last + 1) if id(C[k]) in own]
    while (
        K
        and len(K) > 4
        and K[0] <= 1
        and L[K[1]]['m'] - L[K[0]]['m'] > 1.8 * H
        and L[K[0]]['m'] < 0.16 * h
        and sum(isnum(c['t']) for c in C[K[0]]) == 1
        and len(C[K[0]]) <= 3
    ):
        K.pop(0)  # the running head and its page number
    cut = next(
        (x for x, k in enumerate(K) if x >= 4 and NOTE.match(' '.join(c['t'] for c in C[k])) and not numeric_row(C[k])),
        None,
    )
    if cut:
        K = K[:cut]  # the source line and the notes below the table
    k = K[0] - 1
    up = 0  # header lines just above: short cells over the columns
    while (
        k >= 0
        and up < 4
        and not title[k]
        and L[k + 1]['m'] - L[k]['m'] < 2.1 * H
        and C[k]
        and not wide(C[k])
        and all(a - 4 * H < c['x0'] and c['x1'] < b + 4 * H and len(c['t'].split()) <= 4 for c in C[k])
        and sum(c['x1'] - c['x0'] for c in C[k]) < 0.6 * (b - a)
    ):
        K.insert(0, k)
        k -= 1
        up += 1
    if (
        up > 1
        and any(title[x] for x in range(max(0, K[0] - 3), K[0]))
        and len(C[K[0]]) == 1
        and abs((C[K[0]][0]['x0'] + C[K[0]][0]['x1']) / 2 - (a + b) / 2) < 2 * H
    ):
        K.pop(0)  # the centred second line of a title
    R = [C[k] for k in K]
    ys = [L[k]['m'] for k in K]
    grid, ids, spans, cross = [], [], [], 0
    for r in R:
        g, gi = [''] * n, [[] for _ in cols]
        for c in r:
            hit = [
                k
                for k, (p, q) in enumerate(cols)
                if min(q, c['x1']) - max(p, c['x0']) > 0.25 * min(q - p, c['x1'] - c['x0'])
            ]
            if len(hit) > 1:
                cross += 1
                spans.append((len(grid), hit[0], hit[-1]))
            k = (
                hit[0]
                if hit
                else min(range(n), key=lambda k: abs((cols[k][0] + cols[k][1]) / 2 - (c['x0'] + c['x1']) / 2))
            )  # no column: the nearest
            g[k] = (g[k] + ' ' + c['t']).strip()
            gi[k] += c['i']
        grid.append(g)
        ids.append(gi)
    full = [g for g in grid if sum(map(bool, g)) >= 2]
    cells = [t for g in full for t in g if t]
    if len(full) < 4:
        return None
    numc = [
        k
        for k in range(n)
        if sum(bool(g[k]) for g in full) >= max(3, 0.35 * len(full))
        and sum(isnum(g[k]) for g in full if g[k]) >= 0.6 * sum(bool(g[k]) for g in full)
    ]
    words = statistics.mean(len(t.split()) for t in cells)
    share = sum(map(isnum, cells)) / len(cells)
    fill = statistics.median(
        [
            (min(c['x1'], q) - max(c['x0'], p)) / (q - p)
            for r in M
            for c in r
            for p, q in cols
            if min(c['x1'], q) - max(c['x0'], p) > 0
        ]
        or [0]
    )
    cap = next((k for k in range(max(0, start - 6), start + 3) if k < len(L) and is_title(L, k)), None)
    kind, why = _kind(L, start, grid, full, cells, cols, numc, words, share, fill, cross, M, cap)
    captext = None
    if cap is not None:  # the title, with its further lines down to the first row
        more = [text_of(L[k]) for k in range(cap + 1, min(cap + 4, K[0])) if L[k]['m'] - L[k - 1]['m'] < 2.1 * H]
        captext = ' '.join([text_of(L[cap]), *more])
    near = ' '.join(text_of(L[k]) for k in range(max(0, start - 6), start + 1))
    return {
        'bbox': [round(a, 1), round(ys[0] - H, 1), round(b, 1), round(ys[-1] + H, 1)],
        'cols': [(round(p, 1), round(q, 1)) for p, q in cols],
        'rows': len(full),
        'kind': kind,
        'why': why,
        'caption': captext,
        'continued': bool(CONT.search(near)),
        'num': round(share, 2),
        'words': round(words, 1),
        'fill': round(fill, 2),
        'grid': grid,
        'ids': ids,
        'ys': [round(y, 1) for y in ys],
        'spans': spans,
        'H': round(H, 1),
        'top_line': K[0],
    }


def _kind(L, start, grid, full, cells, cols, numc, words, share, fill, cross, M, cap):
    """'table' or 'unclear' with what speaks for it, or what else the region is."""
    n = len(cols)
    why = []
    idx = sum(bool(re.search(r'[A-Za-z][^\d]*,\s*\d{1,3}([,\-–; ]|$)', t)) for t in cells) / len(cells)
    tail = [int(v) for v in (re.sub(r'\D', '', g[-1]) for g in full if g[-1]) if v and len(v) < 5]
    contents = (
        n <= 3
        and len(tail) >= 4
        and sum(p <= q for p, q in zip(tail, tail[1:])) >= 0.8 * (len(tail) - 1)
        and numc == [n - 1]
    )
    big = max(range(n), key=lambda k: cols[k][1] - cols[k][0])
    pages = [g for g in full if g[-1] and re.fullmatch(r'[\divxl]{1,5}', g[-1].replace(' ', ''))]
    top = (
        ' '.join(text_of(q) for q in L[:2])[:120]
        + ' '
        + ' '.join(text_of(L[k]) for k in range(max(0, start - 4), start))
    )
    toc = (
        n <= 4
        and len(tail) >= 4
        and all(p <= q for p, q in zip(tail, tail[1:]))
        and len(pages) >= 0.8 * sum(bool(g[-1]) for g in full)
        and big != n - 1
        and not [k for k in numc if 0 < k < n - 1]
        and statistics.mean(len(' '.join(g[:-1]).split()) for g in full) > 3
        and LISTS.search(top)
    )
    if n == 2 and fill > 0.75 and words > 3.5 and not numc:
        return 'prose columns', why
    if idx > 0.3 and share < 0.3:
        return 'index', why
    if contents and cap is None or toc:
        return 'contents', why
    if cap is None and any(CONTENTS.fullmatch(text_of(q)) for q in L[:3]):
        return 'contents', why  # two-column contents, or entries over several lines
    first, ends = [g[0].strip() for g in full if g[0].strip()], [g[-1].strip() for g in grid if g[-1].strip()]
    if cap is None and len(first) == 1 and full[0][0].strip() == first[0] and ENTRY.fullmatch(first[0]):
        return 'numbered example', why
    steps = sum(STEP.fullmatch(g[0].strip()) is not None for g in grid)
    if cap is None and steps > 1 and 2 <= sum(GOES.fullmatch(t) is not None for t in ends) <= 0.6 * len(ends):
        return 'key', why  # names and pages in turn, not a column of pages
    if cross > 0.35 * len(M) and not (cap is not None and numc):
        return 'scattered', why
    s = 0
    if cap is not None:
        s += 2
        why.append('a table title')
    if len(numc) >= 2:
        s += 2
        why.append(f'{len(numc)} columns of numbers')
    elif numc:
        s += 1
        why.append('1 column of numbers')
    if n >= 3:
        s += 1
        why.append(f'{n} columns')
    if len(full) >= 6:
        s += 1
        why.append(f'{len(full)} rows')
    if words <= 3:
        s += 1
        why.append('short cells')
    if sum(sum(map(bool, g)) >= max(2, n - 1) for g in full) >= 0.5 * len(full):
        s += 1
        why.append('most cells filled')
    if words > 6 and not numc:
        s -= 2
    return 'table' if s >= 5 else 'unclear' if s >= 4 else 'weak', why


ALONE = re.compile(
    r'\W*C?(?:contin(?:ued|uation)|cont[’\'.]?d|cont\.)\W*', re.I
)  # a line that is only this; OCR reads its first bracket as a C, too


def says_continued(regions, chars, vis=None):
    """Marks the page's first likely or unclear table with 'headed' when a line that says only "(continued)" stands right above it or above its column
    names (at most two lines of them). The auto-tagger often hides that line, and the names with it, as a page header: hidden words count too."""
    r = next((r for r in regions if r['kind'] in ('table', 'unclear')), None)
    if r is None:
        return regions
    L, H = lines_of(page_words(chars, vis, hidden=True))
    top = r['ys'][0] if r['ys'] else r['bbox'][1] + r['H']
    at = next(
        (k for k, q in enumerate(L) if q['m'] > top - 0.55 * H), len(L)
    )  # the region's first line; it may be that line itself
    if any(
        ALONE.fullmatch(text_of(L[k])) and top - L[k]['m'] < 8 * H for k in range(max(0, at - 3), min(at + 1, len(L)))
    ):
        r['headed'] = True
    return regions


# ---- the whole book: the digest's scan_tables
NUMBER = re.compile(r'^\W{0,3}(?:table|tab\.|appendix table)\s*([0-9]+(?:[.\-–][0-9]+)*[a-z]?|[ivxl]+)\b', re.I)


def _columns_match(a, b):
    """The same number of columns in the same places, each page's own width and left edge allowed for (facing pages are shifted)."""
    if len(a['cols']) != len(b['cols']) or not a['grid'] or not b['grid']:
        return False

    def rel(r):
        x0, x1 = r['bbox'][0], r['bbox'][2]
        return [((p + q) / 2 - x0) / max(x1 - x0, 1) for p, q in r['cols']]

    return all(abs(x - y) < 0.06 for x, y in zip(rel(a), rel(b)))


def book(pages):
    """pages: [(page number, label, regions, page height)] in order. -> the digest's entries, one a region that is a likely table or unclear:
    {page, label, kind, rows, cols, why, caption?, continues?: {page, why}}. continues is a likelihood, never a link between two tables: the region
    says "continued", or it repeats the number of the table before it, or it has no title of its own, opens its page and stands in the same
    columns as a region that closes the page before."""
    out, before = [], []
    for page, label, regions, h in pages:
        now = [r for r in regions if r['kind'] in ('table', 'unclear')]
        for n, r in enumerate(now):
            num = NUMBER.match(r['caption'] or '')
            cont = None
            for b in before[-1:] if n == 0 else []:
                if b['page'] != page - 1:
                    continue
                old = NUMBER.match(b['caption'] or '')
                if num and old and num.group(1).casefold() == old.group(1).casefold():
                    cont = 'the same table number'
                elif r['continued'] and not (num and old):
                    cont = 'the page says continued'
                elif (
                    not r['caption']
                    and not num
                    and _columns_match(b['region'], r)
                    and b['region']['bbox'][3] > 0.6 * b['h']
                    and r['bbox'][1] < 0.25 * h
                ):
                    cont = 'the page says continued' if r.get('headed') else 'the same columns, no title of its own'
                if cont:
                    cont = {'page': b['page'], 'why': cont}
            cap = re.sub(r'\s+', ' ', r['caption'] or '').strip()
            out.append(
                {
                    'page': page,
                    'label': label,
                    'kind': r['kind'],
                    'rows': r['rows'],
                    'cols': len(r['cols']),
                    'why': r['why'],
                    **({'caption': cap if len(cap) <= 200 else cap[:199] + '…'} if cap else {}),
                    **({'continues': cont} if cont else {}),
                }
            )
        before = [{'page': page, 'region': r, 'caption': r['caption'], 'h': h} for r in now]
    return out


# ---- headings that the file hides from a screen reader, beside a table that was found without them
REACH = 2.2  # row heights between a hidden line and the table, or the hidden line next to it
TITLE_REACH = 3.2  # the same for a line that says it is a title: there may be space, or a printed line, under it
RUNNING_HEAD = re.compile(
    r'\W*(?:\d{1,3}|[ivxlc]{1,7})\W+\D+|\D+\W(?:\d{1,3}|[ivxlc]{1,7})\W*|\W*\d{1,4}\W*', re.I
)  # with its page number


def table_number(region, beside=None):
    """The number in a table's title, the title it shows or the hidden one: "3.2" of "Table 3.2 Wells", in small letters. '' when it has none."""
    for title in (region['caption'], (beside or {}).get('title')):
        if m := NUMBER.match(title or ''):
            return m.group(1).casefold()
    return ''


def _hidden_lines(page):
    """The page's printed lines that the file hides from a screen reader. page: with its chars and vis (lib/plpages.py)."""
    hidden = [c for c in page.chars if c.get('tag') == 'Artifact']
    return lines_of(page_words(hidden, page.vis, hidden=True))[0] if hidden else []


def _over_columns(line, region):
    """How many columns the pieces of a line stand over, when it can hold column names: 0 for a running head beside its page number."""
    cells = cells_of(line, region['H'], 1.5 * region['H'])
    if len(cells) <= 2 and RUNNING_HEAD.fullmatch(text_of(line)):
        return 0
    over = set()
    for c in cells:
        over |= {k for k, (a, b) in enumerate(region['cols']) if min(b, c['x1']) > max(a, c['x0'])}
    return len(over)


def hidden_beside(region, page, lines=None):
    """{'title', 'names', 'below'}: the hidden lines right above a region that hold its title or its column names, and the one right below it that
    says the table goes on; only what is there. They say what the table is. They are never a row of it, and find() doesn't see them."""
    if not region['ys']:
        return {}
    height, ys = region['H'], region['ys']
    pitch = min(max(statistics.median([b - a for a, b in zip(ys, ys[1:])] or [0]), 1.2 * height), 3 * height)
    x0, _, x1, _ = region['bbox']
    lines = _hidden_lines(page) if lines is None else lines
    near = [q for q in lines if q['w'][0][0] < x1 + height and max(w[2] for w in q['w']) > x0 - height]
    out, names, at, passed = {}, [], ys[0], 0
    for q in sorted((q for q in near if q['m'] < ys[0] - 0.5 * height), key=lambda q: -q['m']):
        text, away = text_of(q), at - q['m']
        titled = CAP.match(text) and not PROSE.match(text) or CONT.search(text) and len(text.split()) <= 12
        if away > (TITLE_REACH if titled else REACH) * pitch:
            break
        if titled:
            out['title'] = text
        elif 'title' in out:
            break
        elif _over_columns(q, region) >= 2:
            names.insert(0, text)
        elif passed or len(text.split()) > 3 or re.search(r'\d', text):
            break
        else:
            passed = 1  # one short piece over one column: "Males", or half of a name
        at = q['m']
    if names:
        out['names'] = ' '.join(names)
    for q in near:
        if 0.5 * height < q['m'] - ys[-1] <= REACH * pitch and CONT.search(text_of(q)):
            out['below'] = text_of(q)
    return out


def hidden_headings(pages, found):
    """pages: the book's open pages. found: {page number: its regions}. -> ({page: [hidden_beside() of each region]}, {(page, page after)} that a
    hidden line ties together, {page: region} of a page where find() sees a table only with the hidden lines). The last ones are looked for only
    beside a table whose number, or the word "continued", the hidden line repeats."""
    lines = {}

    def hidden(n):
        if n not in lines:
            lines[n] = _hidden_lines(pages[n - 1]) if 1 <= n <= len(pages) else []
        return lines[n]

    beside = {n: [hidden_beside(r, pages[n - 1], hidden(n)) for r in regions] for n, regions in found.items()}
    linked, second = set(), {}
    for n, regions in found.items():
        if not regions:
            continue
        numbers = [table_number(r, b) for r, b in zip(regions, beside[n])]
        title = beside[n][0].get('title') or ''
        before = found.get(n - 1) or []
        if before and title:
            old = table_number(before[-1], beside[n - 1][-1])
            if CONT.search(title) and (not old or not numbers[0] or old == numbers[0]) or old and old == numbers[0]:
                linked.add((n - 1, n))
        if beside[n][-1].get('below'):
            linked.add((n, n + 1))
        for other, number in ((n - 1, numbers[0]), (n + 1, numbers[-1])):
            if found.get(other) or other in second:
                continue
            for q in hidden(other):
                m = NUMBER.match(text_of(q))
                if m and m.group(1).casefold() == number or not m and other > n and ALONE.fullmatch(text_of(q)):
                    page = pages[other - 1]
                    words = page_words(page.chars, page.vis, hidden=True)
                    seen = [r for r in find(words, page.width, page.height) if r['kind'] in ('table', 'unclear')]
                    if seen:
                        second[other] = seen[0] if other > n else seen[-1]
                        linked.add((min(n, other), max(n, other)))
                    break
    return beside, linked, second
