"""contrast_measure.py: measures the contrast of a PDF's text (WCAG 1.4.3) on its pages as they look. Read-only.

    python -m lib.contrast_measure FILE.pdf        prints the result as JSON (lib/contrast.py: the schema and the words)

Runs as its own process (contrast.start), so numpy is never loaded by the app or the report.

Drawn text: a page is rendered twice, as it is and with its text switched off (in memory only). What changes is the ink of
the letters; what stays is the true background beside them: a tint, a picture, a gradient or a veil. Per letter:

    pass, fail       the ratio against every bit of its background is at or above, or below, the limit
    cant_tell        the answer depends on which bit of the background is compared
    same_colour      drawn in the color of its background: it cannot be seen
    not_drawn        covered, clipped or fully transparent

Scanned pages: only colored words, found with the positions of the OCR text and measured on the page picture (scan_words).
Black and gray scanned text, and scanned text on gray or colored panels, is not measured: OCR gives no true size, weight
or color, and scan noise makes gray print look lower than it is.
"""

import sys, os, re, json, time, ctypes, collections, unicodedata
import numpy as np, pypdfium2 as pdfium, pypdfium2.raw as R
from lib import contrast as C, pdfium_fix  # noqa: F401

SCALE, MAXPX, ZOOM = 3.0, 9e6, 14.0  # drawn text: pixels per point, the most pixels per page, the enlarged look
THIN = 2.5  # points: a line this thin is a rule or an underline, not a background
SEEN = 5  # the least channel difference that counts as ink
# scanned words
FIND, READ, READ_PX = (
    100 / 72,
    300 / 72,
    6e7,
)  # pixels per point of the search and of the measurement, and the most pixels
COLOURED, PAGE_SHARE = 45, 0.00005  # a colored pixel's channel difference; the least share of them on a page
WORD_SHARE = 0.05  # the least share of colored pixels in a word's box
MIN_LETTERS, MIN_CJK = 3, 2  # the shortest word measured
INK_CHROMA, PAPER_LUM, PAPER_CHROMA = 60, 0.85, 40  # clearly colored ink on light, nearly neutral paper
MIN_PIXELS = 200  # a word's box at 300 dpi
BOLD = re.compile(r'bold|black|heavy|[-,]bd|demi', re.I)
LUT = np.array([v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in np.arange(256) / 255])


def lum(a):
    """Relative luminance (WCAG) of colors 0..255."""
    a = np.clip(np.rint(a), 0, 255).astype(np.uint8)
    return LUT[a[..., 0]] * 0.2126 + LUT[a[..., 1]] * 0.7152 + LUT[a[..., 2]] * 0.0722


def ratio(l1, l2):
    return (np.maximum(l1, l2) + 0.05) / (np.minimum(l1, l2) + 0.05)


def verdict(lo, hi, need):
    return 'pass' if lo >= need else 'fail' if hi < need else 'cant_tell'


def mul(m, n):
    """The matrix m followed by n."""
    return (
        m[0] * n[0] + m[1] * n[2],
        m[0] * n[1] + m[1] * n[3],
        m[2] * n[0] + m[3] * n[2],
        m[2] * n[1] + m[3] * n[3],
        m[4] * n[0] + m[5] * n[2] + n[4],
        m[4] * n[1] + m[5] * n[3] + n[5],
    )


def key(p):
    return ctypes.addressof(p.contents) if p else None


def blank(u):
    return (
        0 < u < 32
        or u in (0xFFFE, 0x2028, 0x2029)
        or 31 < u < 0x110000
        and unicodedata.category(chr(u)) in ('Zs', 'Cf', 'Cc')
    )


def walk(page):
    """The page's objects, forms opened: text handles, and in page coordinates boxes (kind, l, b, r, t) and thin lines."""
    out = {'text': [], 'boxes': [], 'lines': []}

    def visit(h, ctm, depth):
        t = R.FPDFPageObj_GetType(h)
        if t == R.FPDF_PAGEOBJ_FORM and depth < 12:
            m = R.FS_MATRIX()
            R.FPDFPageObj_GetMatrix(h, m)
            c = mul((m.a, m.b, m.c, m.d, m.e, m.f), ctm)
            for k in range(R.FPDFFormObj_CountObjects(h)):
                visit(R.FPDFFormObj_GetObject(h, k), c, depth + 1)
            return
        if t == R.FPDF_PAGEOBJ_TEXT:
            out['text'].append(h)
            return
        kind = {R.FPDF_PAGEOBJ_IMAGE: 'image', R.FPDF_PAGEOBJ_SHADING: 'gradient', R.FPDF_PAGEOBJ_PATH: 'shape'}.get(t)
        f4 = [ctypes.c_float() for _ in range(4)]
        if not kind or not R.FPDFPageObj_GetBounds(h, *f4):
            return
        l, b, r, t = (x.value for x in f4)
        xs, ys = zip(
            *[(x * ctm[0] + y * ctm[2] + ctm[4], x * ctm[1] + y * ctm[3] + ctm[5]) for x in (l, r) for y in (b, t)]
        )
        box = (min(xs), min(ys), max(xs), max(ys))
        if kind == 'shape':
            if min(box[2] - box[0], box[3] - box[1]) <= THIN:
                out['lines'].append(box)
                return
            fm, st, c4 = ctypes.c_int(), R.FPDF_BOOL(), [ctypes.c_uint() for _ in range(4)]
            if R.FPDFPath_GetDrawMode(h, fm, st) and not fm.value:
                return
            if R.FPDFPageObj_GetFillColor(h, *c4) and (min(x.value for x in c4[:3]) >= 254 or not c4[3].value):
                return
        out['boxes'].append((kind, *box))

    for k in range(R.FPDFPage_CountObjects(page)):
        visit(R.FPDFPage_GetObject(page, k), (1, 0, 0, 1, 0, 0), 0)
    return out


def chars(tp):
    """Every letter of the text page but the spaces: (its text object's color, size, font and mode, letter, l, b, r, t, its index)."""
    ob, res = {}, []
    dbl, c4 = [ctypes.c_double() for _ in range(4)], [ctypes.c_uint() for _ in range(4)]
    m, buf, fl = R.FS_MATRIX(), ctypes.create_string_buffer(256), ctypes.c_int()
    for i in range(R.FPDFText_CountChars(tp)):
        u = R.FPDFText_GetUnicode(tp, i)
        if blank(u) or R.FPDFText_IsGenerated(tp, i) == 1:
            continue
        h = R.FPDFText_GetTextObject(tp, i)
        k = key(h)
        if k is None:
            continue
        o = ob.get(k)
        if o is None:
            mode = R.FPDFTextObj_GetTextRenderMode(h)
            get = R.FPDFText_GetStrokeColor if mode in (1, 5) else R.FPDFText_GetFillColor
            col = tuple(x.value for x in c4) if get(tp, i, *c4) else None
            R.FPDFText_GetMatrix(tp, i, m)
            R.FPDFText_GetFontInfo(tp, i, buf, 256, fl)
            font = buf.value.decode('utf-8', 'replace')
            o = ob[k] = {
                'mode': mode,
                'col': col,
                'font': font,
                'size': round(R.FPDFText_GetFontSize(tp, i) * (m.c**2 + m.d**2) ** 0.5, 2),
                'bold': bool(BOLD.search(font)) or R.FPDFText_GetFontWeight(tp, i) >= 700,
            }
        if not R.FPDFText_GetCharBox(tp, i, *dbl):
            continue
        l, r, b, t = (x.value for x in dbl)
        if r - l < 0.05 or t - b < 0.05:
            fr = R.FS_RECTF()
            if R.FPDFText_GetLooseCharBox(tp, i, fr):
                l, r, b, t = fr.left, fr.right, fr.bottom, fr.top
        if o['size'] < 1.5 and max(r - l, t - b) > 3:
            o = dict(o, size=round(t - b, 2))  # picture fonts: the stated size means nothing
        res.append((o, chr(u) if 31 < u < 0x110000 and not 0xD800 <= u < 0xE000 else '�', l, b, r, t, i))
    return res


def places(page, pw, ph):
    """A function from boxes in page coordinates (l, b, r, t) to boxes in points from the top left of the page as displayed,
    whatever its rotation and CropBox."""
    dx, dy, big = ctypes.c_int(), ctypes.c_int(), 1 << 20

    def dev(x, y):
        R.FPDF_PageToDevice(page, 0, 0, big, big, 0, x, y, dx, dy)
        return dx.value / big * pw, dy.value / big * ph

    (x0, y0), (x1, y1), (x2, y2) = dev(0, 0), dev(1000, 0), dev(0, 1000)
    M = np.array([[(x1 - x0) / 1000, (y1 - y0) / 1000], [(x2 - x0) / 1000, (y2 - y0) / 1000]])
    O = np.array([x0, y0])

    def place(v):
        v = np.array(v, float).reshape(-1, 4)
        p, q = v[:, :2] @ M + O, v[:, 2:] @ M + O
        return np.concatenate([np.minimum(p, q), np.maximum(p, q)], axis=1)

    return place


def shot(page, scale, crop=(0, 0, 0, 0)):
    return page.render(scale=scale, crop=crop, rev_byteorder=True).to_numpy()[..., :3].astype(np.int16)


def dilate(m, n):
    for _ in range(n):
        d = m.copy()
        d[1:] |= m[:-1]
        d[:-1] |= m[1:]
        d[:, 1:] |= m[:, :-1]
        d[:, :-1] |= m[:, 1:]
        m = d
    return m


def look(A, B, decl, pad, rules=None):
    """One letter: A with the text, B without. (found, ink color, how surely the ink is the declared color 0..1, background
    pixels); -1 as the third: the page shows another color than the declared one."""
    d = np.abs(A - B).max(axis=2)
    mx = int(d.max()) if d.size else 0
    if mx < SEEN:
        return False, None, 0.0, B.reshape(-1, 3)
    core = d >= 0.85 * mx
    fg = np.median(A[core], axis=0)
    ring = dilate(d >= 0.3 * mx, pad)
    if rules is not None and rules.any() and (ring & ~rules).sum() >= max(10, 0.05 * ring.sum()):
        ring = ring & ~rules
    bg = B[ring]
    conf = 0.0
    if decl is not None:
        mb = np.median(bg, axis=0)
        D = np.array(decl[:3], float) * decl[3] / 255 + mb * (1 - decl[3] / 255)
        near = np.abs(A - D).max(axis=2)[core].min()
        v = D - mb
        n = float(v @ v)
        if decl[3] == 255 and near <= 6:
            conf = 1.0
        elif n > 30:
            p = fg - mb
            t = float(p @ v) / n
            off = np.abs(p - t * v).max()
            conf = max(0.0, min(1.0, t)) if off <= 12 + 0.1 * np.abs(v).max() else -1.0
        if conf >= 0.93:
            fg = D
    return True, fg, conf, bg


def twin(A, decl):
    """The page shows the letter in its declared color although switching the text off changes little or nothing there: the
    same words are also in the picture below (map labels drawn twice). Then it is measured on the page as it is shown."""
    if decl is None or decl[3] < 255 or not A.size:
        return None
    e = np.abs(A - np.array(decl[:3])).max(axis=2)
    near = e <= 12
    if not 0.04 <= near.mean() <= 0.6 or np.median(e) <= 40:
        return None
    return np.array(decl[:3], float), A[e > 0.8 * np.percentile(e, 95)]


PLAIN = {}  # (ink, background) -> what plain_letter found for the pair


def plain_letter(A, B, decl):
    """The shortcut for most text: an opaque letter on one flat color, its darkest pixels in its declared color. The same
    answer as look(), worked out once per pair of colors; None when the letter is not that plain."""
    if decl is None or decl[3] != 255:
        return None
    b = B[0, 0]
    if not (B == b).all():
        return None
    d = np.abs(A - B).max(axis=2)
    mx = int(d.max())
    if mx < SEEN or np.abs(A - np.array(decl[:3])).max(axis=2)[d >= 0.85 * mx].min() > 6:
        return None
    k = (decl[:3], tuple(b.tolist()))
    v = PLAIN.get(k)
    if v is None:
        fg, bg = np.array(decl[:3], float), b.astype(float)
        lb = float(lum(bg))
        x = float(ratio(lb, lum(fg)))
        v = PLAIN[k] = {
            's': None,
            'fg': fg,
            'bg': bg,
            'bgsd': 0.0,
            'conf': 1.0,
            'lo': x,
            'mid': x,
            'hi': x,
            'L': np.array([lb] * 3),
        }
    return v


def measure(page, pw, ph, objs, cs, shortcut=True):
    """The letters cs of one page, measured. Returns one dict per letter: 's' (see the top of this file), 'fg', 'bg', 'lo',
    'mid', 'hi' (the ratio against the 5th, 50th and 95th percentile of its background), 'box' (as displayed), 'over'."""
    scale = min(SCALE, (MAXPX / max(pw * ph, 1)) ** 0.5)
    place = places(page, pw, ph)
    P = place([c[2:6] for c in cs])
    boxes = [(k[0], *b) for k, b in zip(objs['boxes'], place([k[1:] for k in objs['boxes']]))] if objs['boxes'] else []

    def text_on(on):
        for h in objs['text']:
            R.FPDFPageObj_SetIsActive(h, on)

    A = shot(page, scale)
    text_on(False)
    B = shot(page, scale)
    H, W = A.shape[:2]
    rules = np.zeros((H, W), bool)  # underlines and table lines: not a background
    for a, b, c, e in place(objs['lines']) if objs['lines'] else []:
        rules[
            max(0, int(b * scale) - 2) : max(0, int(e * scale) + 3),
            max(0, int(a * scale) - 2) : max(0, int(c * scale) + 3),
        ] = True
    out, again = [], []
    for (o, ch, *_, i), (a0, b0, a1, b1) in zip(cs, P):
        X0, Y0, X1, Y1 = (
            max(0, int(a0 * scale) - 2),
            max(0, int(b0 * scale) - 2),
            min(W, int(a1 * scale) + 3),
            min(H, int(b1 * scale) + 3),
        )
        r = {'o': o, 't': ch, 'i': i, 'box': [a0, b0, a1, b1]}
        out.append(r)
        if X1 - X0 < 2 or Y1 - Y0 < 2:
            r['s'] = 'not_drawn'
            continue
        ca, cb = A[Y0:Y1, X0:X1], B[Y0:Y1, X0:X1]
        v = plain_letter(ca, cb, o['col']) if shortcut else None
        if v:
            r.update(v)
            continue
        found, fg, conf, bg = look(ca, cb, o['col'], 2, rules[Y0:Y1, X0:X1])
        r['bg'] = mb = np.median(bg, axis=0)
        r['bgsd'] = float(bg.std(axis=0).mean())
        if conf < 0.93:
            tw = twin(
                A[
                    max(0, int(b0 * scale)) : min(H, int(np.ceil(b1 * scale))),
                    max(0, int(a0 * scale)) : min(W, int(np.ceil(a1 * scale))),
                ],
                o['col'],
            )
            if tw:
                found, (fg, bg), conf = True, tw, 0.95
                r['bg'] = np.median(bg, axis=0)
                r['twin'] = True
        if not found:
            same = o['col'] is not None and o['col'][3] > 0 and np.abs(np.array(o['col'][:3]) - mb).max() <= 8
            r['s'] = 'same_colour' if same else 'not_drawn'
            continue
        lo, mid, hi = np.percentile(ratio(lum(bg), lum(fg)), [5, 50, 95])
        r.update(
            s=None, fg=fg, conf=conf, lo=float(lo), mid=float(mid), hi=float(hi), L=np.percentile(lum(bg), [5, 50, 95])
        )
        if conf < 0.93:
            again.append(r)
    # A second look, enlarged, at letters that never reached their declared color. Thin strokes do reach it there; real fading,
    # blending or a veil doesn't, and then the color seen on the page counts.
    groups = collections.defaultdict(list)
    for r in again:
        groups[
            (
                r['o']['col'],
                r['o']['size'],
                r['o']['font'],
                r['o']['mode'],
                tuple((r['bg'] // 12).astype(int)),
                int(r['conf'] * 5),
            )
        ].append(r)
    jobs = []
    for g, rs in list(groups.items())[:80]:
        for r in sorted(rs, key=lambda r: -(r['box'][2] - r['box'][0]) * (r['box'][3] - r['box'][1]))[:3]:
            a0, b0, a1, b1 = r['box']
            a0, b0, a1, b1 = max(0, a0 - 0.6), max(0, b0 - 0.6), min(pw, a1 + 0.6), min(ph, b1 + 0.6)
            if a1 - a0 < 0.3 or b1 - b0 < 0.3:
                continue
            jobs.append((g, (a0, ph - b1, pw - a1, b0), min(ZOOM, 900 / max(a1 - a0, b1 - b0, 1))))
    without = [shot(page, z, c) for _, c, z in jobs]
    text_on(True)
    best = {}
    for (g, c, z), b in zip(jobs, without):
        found, fg, conf, bg = look(shot(page, z, c), b, g[0], 3)
        if found and (g not in best or abs(conf) > abs(best[g][1])):
            best[g] = (fg, conf)
    for g, rs in groups.items():
        if g not in best:
            continue
        fg, conf = best[g]
        for r in rs:
            f = np.array(g[0][:3], float) * g[0][3] / 255 + r['bg'] * (1 - g[0][3] / 255) if conf >= 0.93 else fg
            rr = ratio(r['L'], lum(f))
            lo, hi = float(rr.min()), float(rr.max())
            if r['L'][0] < lum(f) < r['L'][2]:
                lo = 1.0
            r.update(fg=f, lo=lo, mid=float(rr[1]), hi=hi, conf=conf)
    if sum(r.get('twin', False) for r in out) >= 5:  # the page's other letters: no clean background to compare with
        for r in out:
            if (
                not r.get('twin')
                and 'bg' in r
                and r['bgsd'] > 8
                and (
                    r['s'] == 'not_drawn'
                    or r['s'] is None
                    and r['conf'] < 0.93
                    or r.get('lo', 9) <= 1.3 < r.get('hi', 0)
                )
            ):
                r['s'] = 'cant_tell'
    for r in out:
        w, h, z = r['box'][2] - r['box'][0], r['box'][3] - r['box'][1], r['o']['size']
        if (
            r['s'] is None
            and r['conf'] < 0.93
            and r['o']['col']
            and r['o']['col'][3] == 255
            and (w < 0.25 * z and h < 0.25 * z or min(w, h) < 0.6)
        ):
            r['s'] = 'not_drawn'  # a speck of a box, holding only its neighbor's edge
        r['need'] = C.limit(r['o']['size'], r['o']['bold'])
        if r['s'] is None:
            r['s'] = (
                'cant_tell' if r['o']['mode'] == 7 else verdict(r['lo'], r['hi'], r['need'])
            )  # 7: letters used as a window
        cx, cy = (r['box'][0] + r['box'][2]) / 2, (r['box'][1] + r['box'][3]) / 2
        r['over'] = sorted({k for k, a, b, c, d in boxes if a <= cx <= c and b <= cy <= d})
    return out


def runs_of(letters):
    """Like letters next to each other as one run (the shape lib/contrast.py reads); 'ids' are the letters' indexes in the
    page's text, with a gap at every space. 'ratio' is None when no clear ink was found."""
    out = []
    for r in letters:
        if r['s'] not in ('pass', 'fail', 'cant_tell'):
            continue
        o, b = r['o'], r['box']
        fg, bg = r.get('fg'), r.get('bg')
        k = (
            o['size'],
            o['font'],
            o['mode'],
            r['s'],
            tuple((np.array(fg) // 6).astype(int)) if fg is not None else None,
            tuple((bg // 10).astype(int)) if bg is not None and r['s'] != 'cant_tell' else None,
            tuple(r['over']),
        )
        L = out[-1] if out else None
        if (
            L
            and L['_k'] == k
            and np.hypot(max(b[0] - L['_b'][2], L['_b'][0] - b[2], 0), max(b[1] - L['_b'][3], L['_b'][1] - b[3], 0))
            < max(8, 1.3 * o['size'])
        ):
            x = L['box']
            L['box'] = [min(x[0], b[0]), min(x[1], b[1]), max(x[2], b[2]), max(x[3], b[3])]
            L['n'] += 1
            L['text'] += r['t']
            L['ids'].append(r['i'])
            L['_m'].append(r.get('mid'))
            L['varies'] = max(L['varies'], r.get('bgsd', 0))
        else:
            out.append(
                {
                    '_k': k,
                    '_m': [r.get('mid')],
                    'n': 1,
                    'text': r['t'],
                    'ids': [r['i']],
                    'result': r['s'],
                    'need': r['need'],
                    'size': o['size'],
                    'bold': o['bold'],
                    'ink': rgb(fg),
                    'background': rgb(bg),
                    'over': r['over'],
                    'varies': r.get('bgsd', 0),
                    'box': list(b),
                }
            )
        out[-1]['_b'] = b
    for r in out:
        m = r.pop('_m')
        r['ratio'] = round(float(np.median(m)), 3) if None not in m else None
        r['box'] = [round(float(x), 1) for x in r['box']]
        r['varies'] = round(float(r['varies']), 1)
        del r['_k'], r['_b']
    return out


def rgb(c):
    return None if c is None else [int(round(float(x))) for x in c]


def line_text(tp, ids):
    """The letters ids as a reader sees them (runs have no spaces): whole words, and for a letter or two the words beside them
    on the same line."""
    n = R.FPDFText_CountChars(tp)
    at = lambda i: R.FPDFText_GetUnicode(tp, i) if 0 <= i < n else 10

    def grow(i, step, words):
        while at(i + step) not in (10, 13):
            if blank(at(i + step)):
                if not words:
                    break
                words -= 1
            i += step
        return i

    a, z = min(ids), max(ids)
    words = 0 if len(ids) > 3 else 3
    a, z = grow(a, -1, words), grow(z, 1, words)
    t = ''.join(
        '-'
        if u == 0xFFFE or u == 2
        else ' '
        if blank(u)
        else chr(u)
        if u < 0x110000 and not 0xD800 <= u < 0xE000
        else ''
        for u in map(at, range(a, z + 1))
    )
    return ' '.join(t.split())


# ---- scanned pages


def long_enough(t):
    return len(t) >= (MIN_CJK if any(map(C.is_cjk, t)) else MIN_LETTERS)


def words_of(cs, P):
    """The words of the letters cs (hidden OCR text): [text, box as displayed, size, index of the first letter]."""
    out, last = [], None
    for (o, ch, *_, i), b in zip(cs, P):
        w = out[-1] if out else None
        across = w and b[0] >= w[1][0] - 5 and b[0] - w[1][2] <= 20 and b[1] <= w[1][3] and b[3] >= w[1][1]
        upright = (
            w and b[0] <= w[1][2] and b[2] >= w[1][0] and max(b[1] - w[1][3], w[1][1] - b[3]) <= 20
        )  # text on a page read sideways
        if i - 1 != last or not (across or upright):
            out.append([ch, list(b), o['size'], i])
        else:
            x = w[1]
            w[0] += ch
            w[1] = [min(x[0], b[0]), min(x[1], b[1]), max(x[2], b[2]), max(x[3], b[3])]
        last = i
    return out


def scan_scale(most, pw, ph):
    """Pixels per point of a scanned page's rendering: most, or fewer on a page so large that it would pass READ_PX."""
    return min(most, (READ_PX / max(pw * ph, 1)) ** 0.5)


def colours(page):
    """How colored each pixel of the page is (its channel difference), or None for a page without color: most scans."""
    a = shot(page, scan_scale(FIND, *page.get_size()))
    ch = a.max(axis=2) - a.min(axis=2)
    return ch if (ch > COLOURED).mean() >= PAGE_SHARE else None


def scan_words(page, pw, ph, images, hidden, ch):
    """The colored words of a scanned page, from the hidden letters lying over a picture and the page as it looks (ch: see
    colours): runs for lib/contrast.py. The ink is the darkest 5% of a word's pixels, the paper the median of the lighter half."""
    place = places(page, pw, ph)
    pic = place(images)
    todo = []
    f = scan_scale(FIND, pw, ph)
    for t, b, size, i in words_of(hidden, place([c[2:6] for c in hidden])):
        t = t.strip('.,;:()[]')
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if not long_enough(t) or sum(c.isalpha() for c in t) < 0.8 * len(t):
            continue
        if not any(x[0] <= cx <= x[2] and x[1] <= cy <= x[3] for x in pic):
            continue
        q = ch[max(0, int(b[1] * f)) : max(0, int(b[3] * f) + 1), max(0, int(b[0] * f)) : max(0, int(b[2] * f) + 1)]
        if q.size and (q > COLOURED).mean() > WORD_SHARE:
            todo.append((t, b, size, i))
    if not todo:
        return []
    z = scan_scale(READ, pw, ph)
    A = page.render(scale=z, rev_byteorder=True).to_numpy()[..., :3]
    out = []
    for t, b, size, i in todo:
        c = A[max(0, int(b[1] * z)) : max(0, int(b[3] * z)), max(0, int(b[0] * z)) : max(0, int(b[2] * z))]
        if c.shape[0] * c.shape[1] < MIN_PIXELS:
            continue
        Y = lum(c)
        light = Y >= np.median(Y)
        paper = float(np.median(Y[light]))
        dark = Y <= np.percentile(Y, 5)
        ink, sheet = c[dark].mean(axis=0), np.median(c[light], axis=0)
        if ink.max() - ink.min() <= INK_CHROMA or paper <= PAPER_LUM or sheet.max() - sheet.min() > PAPER_CHROMA:
            continue
        x = float((paper + 0.05) / (Y[dark].mean() + 0.05))
        result, need = C.scan_verdict(x, size)
        out.append(
            {
                'n': len(t),
                'text': t,
                'ids': [i],
                'result': result,
                'need': need,
                'size': size,
                'bold': False,
                'ink': rgb(ink),
                'background': rgb(sheet),
                'ratio': round(x, 3),
                'over': ['image'],
                'varies': 0.0,
                'box': [round(float(v), 1) for v in b],
            }
        )
    return out


# ---- the book


def measure_page(page, shortcut=True):
    """One page: its counts, its runs of drawn text and of scanned words."""
    tp = page.get_textpage()
    pw, ph = page.get_size()
    objs = walk(page)
    l, b, r, t = page.get_bbox()
    area = max((r - l) * (t - b), 1)
    images = [x[1:] for x in objs['boxes'] if x[0] == 'image']
    pictures = min(
        1, sum(max(0, min(x[2], r) - max(x[0], l)) * max(0, min(x[3], t) - max(x[1], b)) for x in images) / area
    )
    shown = any(R.FPDFTextObj_GetTextRenderMode(h) != 3 for h in objs['text'])
    ch = colours(page) if images and objs['text'] and not shown else None
    if not shown and ch is None:  # nothing to measure: its letters are only counted
        n = R.FPDFText_CountChars(tp) if objs['text'] else 0
        tp.close()
        return {'height': ph, 'pictures': round(pictures, 3), 'letters': {}, 'hidden': n, 'runs': [], 'scanned': []}
    cs = chars(tp)
    place = places(page, pw, ph)
    if cs:
        cs = [
            c for c, b in zip(cs, place([c[2:6] for c in cs])) if b[2] > 0 and b[3] > 0 and b[0] < pw and b[1] < ph
        ]  # not the printer's notes outside the page
    vis = [c for c in cs if c[0]['mode'] != 3]
    letters = measure(page, pw, ph, objs, vis, shortcut) if vis else []
    count = collections.Counter(x['s'] for x in letters)
    lost = {x['i'] for x in letters if x['s'] == 'not_drawn'}  # covered text: an OCR layer under its page picture
    hidden = [c for c in cs if c[0]['mode'] == 3 or c[6] in lost]
    if shown and hidden and images:
        ch = colours(page)
    scanned = scan_words(page, pw, ph, images, hidden, ch) if hidden and ch is not None else []
    runs = runs_of(letters)
    for x in runs + scanned:
        if x['result'] != 'pass':
            x['example'] = line_text(tp, x['ids'])
    tp.close()
    return {
        'height': ph,
        'pictures': round(pictures, 3),
        'letters': dict(count),
        'hidden': len(cs) - len(vis),
        'runs': runs,
        'scanned': scanned,
    }


def measure_book(pdf, only=None, shortcut=True, page_of=measure_page):
    """The whole PDF as the result lib/contrast.py describes. A page that cannot be read is listed, never skipped in silence."""
    t0, parent = time.time(), os.getppid()
    doc = pdfium.PdfDocument(pdf)
    book = C.Book(len(doc))
    for i in range(len(doc)):
        if only and i + 1 not in only:
            continue
        if os.getppid() != parent:
            sys.exit('the check that started this one has stopped')
        try:
            page = doc[i]
            try:
                book.add(i + 1, page_of(page, shortcut))
            finally:
                page.close()
        except Exception as e:
            book.error(i + 1, f'{type(e).__name__}: {e}'[:200])
    return book.result({'pypdfium2': str(pdfium.PYPDFIUM_INFO), 'numpy': np.__version__}, round(time.time() - t0, 1))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: python -m lib.contrast_measure FILE.pdf')
    json.dump(measure_book(sys.argv[1]), sys.stdout, ensure_ascii=False)
