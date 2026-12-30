"""plpages.py: what audit.py and apply.py need from each page, read once with pdfplumber.

    PL = plpages.Pages(path)     PL.pages[pno - 1].chars / .images / .vis / .width / .height

Keeps the characters (only KEEP_KEYS), image boxes (with each image's stored pixel size, srcsize: lib/lowres.py), size and visible area (CropBox) of each page; every pdfplumber
page is released after reading, so a long book does not hold its full layout in memory. Import plumb_fix first, so
each character carries the nearest enclosing MCID.
"""

import contextlib, hashlib
from lib import plumb_fix, pagework  # noqa: F401  plumb_fix first: a helper process has nobody else to import it
from lib import noroomwords
import pdfplumber

KEEP_KEYS = (
    'text',
    'x0',
    'x1',
    'top',
    'bottom',
    'size',
    'fontname',
    'mcid',
    'tag',
    'upright',
    'mcs',
    'unread',
)  # mcs: the run's stream (#166); unread: a space that the publisher marked as one that isn't read (_kept)


def _kept(char):
    """What is kept of a pdfplumber character. Its spoken text isn't, only whether it makes a space say nothing."""
    kept = {k: char.get(k) for k in KEEP_KEYS}
    if char.get('spoken') and not char['text'].strip() and noroomwords.says_nothing(char):
        kept['unread'] = True
    return kept


def _print_of(i, small=18.0):
    """A fingerprint of a tiny picture's own data (#227: the same symbol drawn in many places), None for a larger one: page scans are never read for it."""
    if i['x1'] - i['x0'] > small or i['bottom'] - i['top'] > small:
        return None
    try:
        return hashlib.sha1(i['stream'].get_data()).hexdigest()[:10]
    except Exception:
        return None  # a picture that can't be read: it stands alone


def visible(p):
    """The visible area (CropBox within the MediaBox) of a pdfplumber page: left, top, right, bottom in the coordinates of its
    characters and images, y down. pdfplumber gives both boxes from the top left, but swaps only the sides of a turned page's crop
    box, without turning it: its left and right (/Rotate 180, 270) and its top and bottom (90, 180) are measured from the other side."""
    mb, (l, t, r, b) = p.mediabox, p.cropbox
    if p.rotation in (180, 270):
        l, r = mb[0] + mb[2] - r, mb[0] + mb[2] - l
    if p.rotation in (90, 180):
        t, b = mb[1] + mb[3] - b, mb[1] + mb[3] - t
    return max(l, mb[0]), max(t, mb[1]), min(r, mb[2]), min(b, mb[3])


def in_pdf(p, x0, top, x1, bottom):
    """A box in the coordinates of a page's characters (p: a pdfplumber page or a Page below), in the PDF's own: x0, y0, x1, y1,
    y up, before /Rotate. For what is written into the file (a /BBox, a bookmark's place) or compared with its boxes."""
    l, t, r, b = p.mediabox
    w, h, u0, v0, u1, v1 = r - l, b - t, x0 - l, top - t, x1 - l, bottom - t  # from the sheet's top left, as seen
    if p.rotation == 90:
        return v0 - t, u0 + l, v1 - t, u1 + l
    if p.rotation == 180:
        return w - u1 + l, v0 - t, w - u0 + l, v1 - t
    if p.rotation == 270:
        return h - v1 - t, w - u1 + l, h - v0 - t, w - u0 + l
    return u0 + l, h - v1 - t, u1 + l, h - v0 - t


def as_seen(rect, sheet, rotation):
    """The other way: a rectangle in the PDF's own coordinates (x0, y0, x1, y1), from the top left of `sheet` (a box in the same
    coordinates: the MediaBox or the visible area) as a person sees it: x0, top, x1, bottom, y down."""
    (a, b, c, d), (l, bt, r, t) = rect, sheet
    if rotation == 90:
        return b - bt, a - l, d - bt, c - l
    if rotation == 180:
        return r - c, b - bt, r - a, d - bt
    if rotation == 270:
        return t - d, r - c, t - b, r - a
    return a - l, t - d, c - l, t - b


class Page:
    def __init__(self, p):
        self.width, self.height = float(p.width), float(p.height)
        self.mediabox, self.rotation = tuple(map(float, p.mediabox)), p.rotation
        self.vis = visible(p)
        self.chars = [_kept(c) for c in p.chars]
        self.images = [
            {
                **{k: i.get(k) for k in ('x0', 'x1', 'top', 'bottom', 'mcid', 'tag', 'srcsize', 'mcs')},
                'print': _print_of(i),
            }
            for i in p.images
        ]

    def __getstate__(self):
        return {
            **self.__dict__,
            'chars': [tuple([c[k] for k in SENT_KEYS]) for c in self.chars],
        }  # from a helper process (lib/pagework.py):

    def __setstate__(self, s):
        self.__dict__.update(
            s, chars=[dict(zip(SENT_KEYS, c)) for c in s['chars']]
        )  # the values, without the names every time


SENT_KEYS = (*KEEP_KEYS, 'pg')


@contextlib.contextmanager
def reading(path):
    """For lib/pagework.py: a page number's Page."""
    with pdfplumber.open(path) as pl:

        def one(n):
            p = pl.pages[n - 1]
            page = Page(p)
            p.close()
            for c in page.chars:
                c['pg'] = n  # gaptext: a gap filled by another glyph is no space
            return page

        yield one


class Pages:
    def __init__(self, path):
        with pdfplumber.open(path) as pl:
            count = len(pl.pages)
        self.pages = list(pagework.each(reading, (path,), range(1, count + 1)))


class _OnePage:
    """A page of Lazy, read when one of its attributes (chars, images, width, height, vis) is first used."""

    __slots__ = ('_owner', '_n')

    def __init__(self, owner, n):
        self._owner, self._n = owner, n

    def __getattr__(self, k):
        if k.startswith('_'):
            raise AttributeError(k)
        return getattr(self._owner.page(self._n), k)


class Lazy:
    """Round 22 (#176, item 10): Pages read one page at a time, each when first used (the same Page, the same `pg` on each
    character), from one pdfplumber handle under a lock, so several threads can share it: the review server's places
    preload reads the pages in order while a search reads the pages it needs. `pages` is a list of stand-ins; the handle
    is closed once every page is read (or by close())."""

    def __init__(self, path):
        import threading

        self.lock = threading.Lock()
        self._got = {}
        self._pl = pdfplumber.open(path)
        self.pages = [_OnePage(self, n) for n in range(1, len(self._pl.pages) + 1)]

    def page(self, n):
        p = self._got.get(n)
        if p is not None:
            return p
        with self.lock:
            if n not in self._got:
                if self._pl is None:
                    raise ValueError('the PDF is closed')
                pp = self._pl.pages[n - 1]
                pg = Page(pp)
                pp.close()
                for c in pg.chars:
                    c['pg'] = n
                self._got[n] = pg
                if len(self._got) == len(self.pages):
                    self._pl.close()
                    self._pl = None
            return self._got[n]

    def missing(self):
        return [n for n in range(1, len(self.pages) + 1) if n not in self._got]

    def close(self):
        with self.lock:
            if self._pl is not None:
                self._pl.close()
                self._pl = None
