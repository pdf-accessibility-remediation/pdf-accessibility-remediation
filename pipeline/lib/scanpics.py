"""lib/scanpics.py: what stands on a page scan that intake kept as a Figure (#227), read from its picture and its OCR words.

photos(im, words, w, h)     the separate photographs on the page, in reading order
leftover(im, words, w, h)   the share of the page inked outside its lines of text: next to none = a page of text
ink(im, words, w, h)        the page's ink, and its ink outside the lines of text, as two masks
where(boxes, w, h)          each photograph's place in words ("top left")

Boxes and words are in points from the page's top left. Nothing here changes a PDF: the audit tells the AI and a person
what it found (audit.py `photographs`, `looks_like_text`), and both can see the page. A drawing, a map or a chart is not a
photograph: a page that holds one beside its photographs says so (others), so a short list is never taken for the whole page.
Which caption belongs to which photograph is not said: a rule for it named 5 of 34 wrongly on fresh pages.
"""

from PIL import Image, ImageDraw, ImageFilter, ImageStat
from lib import scantables

WIDE = 500  # every page is measured at this width (pixels)
DOTS = 60 / 72  # pixels a point: ink outside the words is measured at 60 dpi
PALE = 9  # gray levels below the paper that count as printed: a pale sky belongs to its photograph
REST = 0.004  # more ink than this outside the words and the photographs: something else is printed there
TEXT_PAGE = (
    0.010  # leftover() under this: a page of text. No picture on the development pages was under .013. The limit was
)
#   set after the test pages had been seen: advice to a person only, never a reason to hide a page


def _small(im, w):
    return im.convert('RGB').resize((WIDE, max(1, round(im.height * WIDE / im.width))), Image.BOX), WIDE / w


def _frame(d, size, b):
    W, H = size
    for q in ((0, 0, W, b), (0, H - b, W, H), (0, 0, b, H), (W - b, 0, W, H)):
        d.rectangle(q, fill=0)  # the scan's own edges


def _prose(words):
    """Blocks of printed lines, [top, bottom, left, right]: lines of four words or more, joined to the ones below with the same edges."""
    if not words:
        return []
    L, H = scantables.lines_of(words)
    lines, out = [], []
    for q in L:
        parts = [[q['w'][0]]]
        for z in q['w'][1:]:
            parts.append([z]) if z[0] - max(v[2] for v in parts[-1]) > 2.5 * H else parts[-1].append(z)
        lines += [
            [q['m'] - H, q['m'] + H, c[0][0], max(z[2] for z in c)]
            for c in parts
            if len(c) >= 4 and sum(v.isalpha() for z in c for v in z[4]) >= 12
        ]
    for c in lines:
        k = next(
            (
                v
                for v in reversed(out)
                if c[0] - v[1] <= 2.4 * H
                and abs(c[2] - v[2]) < 4 * H
                and c[3] - v[3] < 4 * H
                and min(c[3], v[3]) > max(c[2], v[2])
            ),
            None,
        )
        if k:
            k[1] = max(k[1], c[1])
            k[2] = min(k[2], c[2])
            k[3] = max(k[3], c[3])
        else:
            out.append(c)
    return out


def ink(im, words, w, h):
    """(all ink of the page, its ink outside the lines of text), as two masks at DOTS pixels a point; None for a page with color."""
    s = DOTS
    g = im.convert('RGB').resize((max(1, round(w * s)), max(1, round(h * s))), Image.BOX)
    if ImageStat.Stat(g.convert('HSV').getchannel('S').point(lambda v: 255 if v > 60 else 0)).mean[0] / 255 > 0.004:
        return None
    whole = g.convert('L').point(lambda v: 255 if v < 225 else 0)
    m = whole.copy()
    d = ImageDraw.Draw(m)
    _frame(d, m.size, max(2, m.width // 50))
    for a, e, l, r in _prose(words):
        d.rectangle([l * s - 3, a * s, r * s + 3, e * s], fill=0)
    for z in words:
        d.rectangle([z[0] * s - 2, z[1] * s - 2, z[2] * s + 2, z[3] * s + 2], fill=0)
    return whole, m


def leftover(im, words, w, h):
    """Share of the page inked outside its lines of text (0 to 1). 1.0 for a page with color: it is never called text."""
    parted = ink(im, words, w, h)
    return round(ImageStat.Stat(parted[1]).mean[0] / 255, 4) if parted else 1.0


def _cut(m, box, depth=0):
    """The blocks of a mask inside box, parted along its widest empty band each time."""
    c = m.crop(box)
    W, H = c.size
    if W < 12 or H < 12:
        return []
    rows = list(c.resize((1, H), Image.BOX).tobytes())
    cols = list(c.resize((W, 1), Image.BOX).tobytes())

    def ends(v):
        on = [i for i, x in enumerate(v) if x > 4]
        return (on[0], on[-1] + 1) if on else (None, None)

    (a, b), (l, r) = ends(rows), ends(cols)
    if a is None or l is None:
        return []

    def band(v, lo, hi, least=4):
        best = s = None
        for i in range(lo, hi + 1):
            if i < hi and v[i] <= 3:
                s = i if s is None else s
            elif s is not None:
                if i - s >= least and (best is None or i - s > best[1] - best[0]):
                    best = (s, i)
                s = None
        return best

    x0, y0 = box[0], box[1]
    if depth < 8:
        g, k = band(rows, a, b), band(cols, l, r)
        if g and (not k or g[1] - g[0] >= k[1] - k[0]):
            return _cut(m, (x0 + l, y0 + a, x0 + r, y0 + g[0]), depth + 1) + _cut(
                m, (x0 + l, y0 + g[1], x0 + r, y0 + b), depth + 1
            )
        if k:
            return _cut(m, (x0 + l, y0 + a, x0 + k[0], y0 + b), depth + 1) + _cut(
                m, (x0 + k[1], y0 + a, x0 + r, y0 + b), depth + 1
            )
    return [(x0 + l, y0 + a, x0 + r, y0 + b)]


def _blocks(im, words, w):
    """Every block of ink outside the words: its box, its share of the page, and its tones."""
    g, s = _small(im, w)
    L = g.convert('L')
    hist = L.histogram()
    acc = 0
    paper = 255
    for paper in range(255, -1, -1):
        acc += hist[paper]
        if acc > 0.2 * L.width * L.height:
            break
    if paper < 150:
        paper = 255  # a page that is all picture
    m = L.point(lambda v: 255 if v < paper - PALE else 0).filter(ImageFilter.MedianFilter(3))
    tone = m.copy()
    d = ImageDraw.Draw(m)
    W, H = m.size
    _frame(d, m.size, max(2, W // 70))
    for z in words:
        x = [z[0] * s - 1, z[1] * s - 1, z[2] * s + 1, z[3] * s + 1]
        near = [round(max(0, x[0] - 3)), round(max(0, x[1] - 3)), round(x[2] + 4), round(x[3] + 4)]
        if (
            z[3] - z[1] < 40
            and near[2] > near[0]
            and near[3] > near[1]
            and ImageStat.Stat(tone.crop(near)).mean[0] < 170
        ):
            d.rectangle(x, fill=0)  # a word read inside a photograph doesn't cut it
    out = []
    for q in _cut(m, (0, 0, W, H)):
        wide, high = q[2] - q[0], q[3] - q[1]
        v = L.crop(q).histogram()
        n = sum(v)
        top = max(range(256), key=lambda i: sum(v[max(0, i - 5) : i + 6]))
        out.append(
            {
                'box': [round(x / s, 1) for x in q],
                'area': wide * high / (W * H),
                'fill': round(ImageStat.Stat(m.crop(q)).mean[0] / 255, 2),
                'mid': round(sum(v[60:200]) / n, 2),
                'dark': round(sum(v[:200]) / n, 2),
                'flat': round(sum(v[max(0, top - 5) : top + 6]) / n, 2),
                'top': top,
                'wide': wide / W,
                'high': high / H,
            }
        )
    return out


def _tonal(b):
    """The tones of a photograph, not a panel of one color or a line drawing: many grays, or a picture on a black ground."""
    if b['flat'] > 0.45 and 50 < b['top'] < 200:
        return False
    if b['flat'] > 0.5 and b['top'] > 50:
        return b['fill'] >= 0.85 and b['flat'] < 0.72 and b['mid'] >= 0.12  # a thing photographed on a pale ground
    return b['mid'] >= 0.25 or b['dark'] >= 0.55 and b['fill'] >= 0.8


def photos(im, words, w, h):
    """{'boxes': [[x0, top, x1, bottom], …] in reading order, 'others': how many more printed areas, not photographs or not certain}."""
    size = [b for b in _blocks(im, words, w) if b['area'] >= 0.012 and b['wide'] > 0.07 and b['high'] > 0.05]
    got = [b for b in size if b['fill'] >= 0.6 and _tonal(b)]
    others = len(size) - len(got)
    if got and not others and _rest(im, words, w, [b['box'] for b in got]) > REST:
        others = 1
    return {
        'boxes': [b['box'] for b in sorted(got, key=lambda b: (round(b['box'][1] / (h * 0.06)), b['box'][0]))],
        'others': others,
    }


def _rest(im, words, w, boxes):
    """Share of the page inked outside the words and the photographs: a drawing in fine lines, which _blocks() smooths away."""
    g, s = _small(im, w)
    m = g.convert('L').point(lambda v: 255 if v < 190 else 0)
    d = ImageDraw.Draw(m)
    _frame(d, m.size, max(2, m.width // 50))
    for z in words:
        d.rectangle([z[0] * s - 2, z[1] * s - 2, z[2] * s + 2, z[3] * s + 2], fill=0)
    for b in boxes:
        d.rectangle([b[0] * s - 4, b[1] * s - 4, b[2] * s + 4, b[3] * s + 4], fill=0)
    return ImageStat.Stat(m).mean[0] / 255


def where(boxes, w, h):
    """The place of each box on the page: "top left", "middle", "bottom right", …; a box over most of the width names no side."""
    out = []
    for x0, t, x1, b in boxes:
        x, y = (x0 + x1) / 2 / w, (t + b) / 2 / h
        side = '' if x1 - x0 > 0.6 * w else 'left' if x < 0.42 else 'right' if x > 0.58 else 'center'
        out.append(' '.join(v for v in ('top' if y < 0.37 else 'bottom' if y > 0.63 else 'middle', side) if v))
    return out
