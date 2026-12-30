"""picidentity.py: whether a picture looks exactly the same in several places of a PDF. Local code, no AI.

    drawn(page)         every picture that a page draws, itself or through its forms, in the order of painting: Place
    named(page)         every picture that a page's resources name, without reading what the page draws
    Pictures().key(x)   the picture itself: its size, its pixels and all that decides their colors and what shows through

Two places look the same when the pictures' keys are equal and alike() says so of their looks: the size, turn and mirroring, what is cut off, how much shows
through, and the color of a stencil. A look does not say where on the page the picture stands.

Each place is worked out on its own, with the resources and the state that are in force there, so one form drawn in two ways gives two looks. Where the
page can't be read with certainty, the place says why in `refused` and has no look: something else is painted over the picture, a cut-out that is no
rectangle, a layer that a person can switch off, a picture written inside the page's own content. A caller leaves such a place out of every group.
Letters on the picture are the caller's part: covered() takes their boxes.

A place is also refused when the tag it stands in holds anything besides the picture, wherever on the page and at whatever point of the drawing: a line, a
shape, a shading, words, another picture, in the page itself or in a form. Hiding that tag would hide all of it, and only the picture was compared."""

import collections, dataclasses, hashlib
from collections.abc import Iterable, Iterator
from typing import Any

import pikepdf
from lib import pikeloops  # noqa: F401

Box = tuple[float, float, float, float]

DEEPEST = 12  # forms in forms
SAME = 0.25  # points, one dot of a printer: programs round the size of a picture and of its cut-out a little differently from page to page
EDGE = 0.5  # points: a neighbor that only touches the picture doesn't lie on it
ART = 'art'  # the mark of content that is decoration in the file already

_PATH = {'m', 'l', 'c', 'v', 'y', 'h', 're'}
_FILL, _STROKE, _BOTH = {'f', 'F', 'f*'}, {'S', 's'}, {'B', 'B*', 'b', 'b*'}
_TEXT = {'Tj', 'TJ', "'", '"'}
_DEVICE = {'g': '/DeviceGray', 'rg': '/DeviceRGB', 'k': '/DeviceCMYK'}
_SHORT = {'/G': '/DeviceGray', '/RGB': '/DeviceRGB', '/CMYK': '/DeviceCMYK'}
_COLORS = {'/DeviceGray': 1, '/CalGray': 1, '/DeviceRGB': 3, '/CalRGB': 3, '/DeviceCMYK': 4}
_WHITE = {('/DeviceGray', (1.0,)), ('/DeviceRGB', (1.0, 1.0, 1.0)), ('/DeviceCMYK', (0.0, 0.0, 0.0, 0.0))}
_PRINT = (
    '/OP',
    '/op',
    '/OPM',
    '/TR',
    '/TR2',
    '/HT',
    '/BG',
    '/BG2',
    '/UCR',
    '/UCR2',
    '/AIS',
)  # what else of a graphics state can change a color


@dataclasses.dataclass(frozen=True)
class Look:
    """How a place draws a picture. kind: all that must be equal. sizes: in points, its two sides as they lie on the page and the part that shows."""

    kind: str
    sizes: tuple[float, ...]


def alike(a: Look | None, b: Look | None) -> bool:
    """Whether two places draw a picture in the same way. Never for a place that has no look."""
    return bool(a and b) and a.kind == b.kind and all(abs(x - y) <= SAME for x, y in zip(a.sizes, b.sizes, strict=True))


@dataclasses.dataclass(frozen=True)
class Place:
    """One picture as a page draws it. picture: None for one written inside the content. box: its corners on the page, in the PDF's own coordinates.
    mark: the marked content around it, (the form that numbers it or None for the page, the number), or ART, or None. look: see above, or None."""

    picture: Any
    box: Box
    mark: Any
    look: Look | None
    refused: str | None = None


# ------------------------------------------------------------------ the picture itself
def _content(x: Any, depth: int = 0) -> Any:
    """What an object of the PDF says, whatever number it has: equal for two copies of the same thing."""
    if depth > 16:
        raise ValueError('its colors could not be read')
    if x is None or isinstance(x, bool | str):
        return repr(x)
    if isinstance(x, pikepdf.Name):
        return str(x)
    if isinstance(x, pikepdf.String):
        return 'text', bytes(x)
    if isinstance(x, pikepdf.Array):
        return tuple(_content(k, depth + 1) for k in x)
    if isinstance(x, pikepdf.Stream):
        said = {k: x.get(k) for k in x.keys() if k not in ('/Length', '/Filter', '/DecodeParms', '/DL', '/Metadata')}
        return 'stream', _data(x), tuple((k, _content(v, depth + 1)) for k, v in sorted(said.items()))
    if isinstance(x, pikepdf.Dictionary):
        return tuple((k, _content(x.get(k), depth + 1)) for k in sorted(x.keys()))
    return round(float(x), 6)


def _data(x: Any) -> tuple:
    """The bytes of a stream without its packing. Where only a picture reader can unpack them, the packed bytes and how they are packed."""
    try:
        return 'open', hashlib.sha256(x.read_bytes(pikepdf.StreamDecodeLevel.generalized)).hexdigest()
    except pikepdf.PdfError:
        packed = hashlib.sha256(x.read_raw_bytes()).hexdigest()
        return 'packed', packed, _content(x.get('/Filter')), _content(x.get('/DecodeParms'))


def _payload(x: Any, depth: int = 0) -> tuple:
    """A picture's size, pixels, colors and masks. A ValueError for one whose look can change by itself."""
    if depth > 2:
        raise ValueError('its masks could not be read')
    if any(k in x for k in ('/OC', '/Alternates', '/OPI')):
        raise ValueError('the picture can be switched off or replaced')
    stencil = x.get('/ImageMask') is not None and bool(x.get('/ImageMask'))
    space = _content(x.get('/ColorSpace')) if '/ColorSpace' in x else None
    space = _SHORT.get(space, space) if isinstance(space, str) else space
    bits = 1 if stencil else int(x.get('/BitsPerComponent', 0))
    decode = tuple(round(float(v), 6) for v in x.Decode) if '/Decode' in x else None
    n = 1 if stencil else _COLORS.get(space) if isinstance(space, str) else None
    if n and decode == (0.0, 1.0) * n:
        decode = None  # what it says is what holds without it
    mask = x.get('/Mask')
    return (
        (int(x.Width), int(x.Height), bits, stencil, bool(x.get('/Interpolate', False)), int(x.get('/SMaskInData', 0))),
        space,
        decode,
        _data(x),
        _payload(x.SMask, depth + 1) if '/SMask' in x else None,
        _content(x.get('/Matte')) if '/Matte' in x else None,
        None if mask is None else _payload(mask, depth + 1) if isinstance(mask, pikepdf.Stream) else _content(mask),
    )


def _digest(x: Any) -> str:
    return hashlib.sha256(repr(x).encode()).hexdigest()


class Pictures:
    """Which picture is which: two objects with the same pixels, colors and masks are one, however they are packed."""

    def __init__(self) -> None:
        self._of: dict[tuple[int, int], str] = {}

    def quick(self, x: Any) -> tuple[int, int]:
        return int(x.get('/Width', 0)), int(x.get('/Height', 0))

    def key(self, x: Any) -> str:
        if x.objgen == (0, 0):
            return _digest(_payload(x))
        if x.objgen not in self._of:
            self._of[x.objgen] = _digest(_payload(x))
        return self._of[x.objgen]


def named(page: Any) -> Iterator[Any]:
    """Every picture that a page's resources name, through its forms."""
    seen, todo = set(), [page.get('/Resources')]
    while todo:
        res = todo.pop()
        for x in ((res or {}).get('/XObject') or {}).values():
            if x.objgen in seen:
                continue
            seen.add(x.objgen)
            if str(x.get('/Subtype')) == '/Image':
                yield x
            elif str(x.get('/Subtype')) == '/Form':
                todo.append(x.get('/Resources'))


# ------------------------------------------------------------------ how a place draws it
@dataclasses.dataclass(frozen=True)
class _State:
    """What q saves and Q brings back."""

    at: pikepdf.Matrix
    clips: tuple = ()  # (the matrix it was set in, its rectangle there or None for another shape, its box on the page)
    fill: tuple = ('/DeviceGray', (0.0,))
    wide: float = 1.0
    alpha: float = 1.0  # of a fill or a picture here
    group: float = 1.0  # of the forms around it that are painted as one
    print_: tuple = ()
    odd: str | None = None  # why nothing drawn in this state can be compared


def _bounds(points: Iterable[tuple[float, float]]) -> Box:
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def _corners(box: Box) -> list[tuple[float, float]]:
    return [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]


def _meet(a: Box, b: Box) -> Box:
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def _straight(m: pikepdf.Matrix) -> bool:
    """Whether a rectangle stays one with its sides along the page's."""
    small = 1e-4 * max(abs(m.a), abs(m.b), abs(m.c), abs(m.d), 1e-9)
    return abs(m.b) <= small and abs(m.c) <= small or abs(m.a) <= small and abs(m.d) <= small


def _rectangle(path: list[tuple[str, list[float]]]) -> Box | None:
    """The rectangle that a path is, or None."""
    if len(path) == 1 and path[0][0] == 're':
        x, y, w, h = path[0][1]
        return _bounds([(x, y), (x + w, y + h)])
    if path and path[-1][0] == 'h':
        path = path[:-1]
    if [o for o, _ in path] not in (['m', 'l', 'l', 'l'], ['m', 'l', 'l', 'l', 'l']):
        return None
    points = [(p[0], p[1]) for _, p in path]
    if len(points) == 5 and points.pop() != points[0]:
        return None
    turns = [(a[0] == b[0]) != (a[1] == b[1]) for a, b in zip(points, points[1:] + points[:1])]
    return _bounds(points) if all(turns) and len(set(points)) == 4 else None


def _points(path: list[tuple[str, list[float]]]) -> list[tuple[float, float]]:
    out = []
    for o, p in path:
        if o == 're':
            out += [(p[0], p[1]), (p[0] + p[2], p[1]), (p[0], p[1] + p[3]), (p[0] + p[2], p[1] + p[3])]
        else:
            out += list(zip(p[::2], p[1::2]))
    return out


class _Reader:
    """Follows a page's content and that of its forms. painted: (box, whether it is plain white) of everything painted, in order. held: how many
    things each numbered mark holds, those in the marks and forms inside it too, whether they show or not. worded: the marks that hold text."""

    def __init__(self, page: Any) -> None:
        self.page = page
        self.painted: list[tuple[Box, bool]] = []
        self.held: collections.Counter[tuple] = collections.Counter()
        self.worded: set[tuple] = set()
        self.found: list[dict[str, Any]] = []
        vis = _meet(tuple(map(float, page.mediabox)), tuple(map(float, page.cropbox)))
        self.start = _State(pikepdf.Matrix(), clips=((pikepdf.Matrix(), vis, vis),))
        turn = int(page.obj.get('/Rotate', 0)) % 360
        self.turn = pikepdf.Matrix().rotated(-turn)
        self.unit = round(float(page.obj.get('/UserUnit', 1)), 4)

    def paint(self, st: _State, points: list[tuple[float, float]] | None, white: bool = False) -> None:
        """points: on the page, or None for all that the cut-outs in force leave."""
        box = _bounds(points) if points else (-1e9, -1e9, 1e9, 1e9)
        for _, _, clip in st.clips:
            box = _meet(box, clip)
        if box[0] <= box[2] and box[1] <= box[3]:
            self.painted.append((box, white))

    def cut(self, st: _State, path: list[tuple[str, list[float]]]) -> _State:
        points = [st.at.transform(p) for p in _points(path)]
        clip = (st.at, _rectangle(path), _bounds(points) if points else (0.0, 0.0, 0.0, 0.0))
        return dataclasses.replace(st, clips=(*st.clips, clip))

    def picture(self, st: _State, x: Any, res: Any, mark: Any, layer: bool) -> None:
        points = [st.at.transform(p) for p in _corners((0.0, 0.0, 1.0, 1.0))]
        found = {'x': x, 'box': _bounds(points), 'mark': mark, 'n': len(self.painted), 'look': None, 'why': None}
        self.found.append(found)
        self.paint(st, points)
        if x is None:
            found['why'] = 'it is written inside the content of the page'
            return
        if layer:
            found['why'] = 'it stands on a layer that can be switched off'
            return
        if st.odd:
            found['why'] = st.odd
            return
        try:
            found['seen'], found['look'] = self.look(st, x, res, points)
            see_through = any(k in x for k in ('/SMask', '/Mask')) or any(
                x.get(k) for k in ('/ImageMask', '/SMaskInData')
            )
            found['clear'] = see_through or st.alpha * st.group < 1
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            found['why'] = str(e) if type(e) is ValueError else 'how it is drawn could not be read'

    def look(self, st: _State, x: Any, res: Any, points: list[tuple[float, float]]) -> tuple[Box, Look]:
        """(the part that shows, as a box on the page; what two places must have in common)"""
        seen = _bounds(points)
        for at, rect, clip in st.clips:
            if rect is None:
                raise ValueError('it is cut out in a shape that is no rectangle')
            back = [at.inverse().transform(p) for p in points]
            if all(rect[0] - 0.01 <= a <= rect[2] + 0.01 and rect[1] - 0.01 <= b <= rect[3] + 0.01 for a, b in back):
                continue  # it cuts nothing off
            if not _straight(at):
                raise ValueError('it is cut out in a shape that is no rectangle')
            seen = _meet(seen, clip)
        if seen[2] - seen[0] <= 0 or seen[3] - seen[1] <= 0:
            raise ValueError('nothing of it shows')
        m = pikepdf.Matrix(st.at.a, st.at.b, st.at.c, st.at.d, 0, 0) @ self.turn
        shows = _bounds(self.turn.transform((a - st.at.e, b - st.at.f)) for a, b in _corners(seen))
        color = self.color(st.fill, res) if x.get('/ImageMask') else None
        kind = _digest((round(st.alpha * st.group, 3), st.print_, color, self.spaces(res), self.unit))
        return seen, Look(kind, (m.a, m.b, m.c, m.d, *shows))

    def color(self, fill: tuple, res: Any) -> tuple:
        space, parts = fill
        if parts == 'pattern':
            raise ValueError('it is a stencil filled with a pattern')
        named_ = ((res or {}).get('/ColorSpace') or {}).get(space) if space not in _COLORS else None
        return (space if named_ is None else _content(named_)), parts

    def spaces(self, res: Any) -> tuple:
        """What the resources in force say the plain colors mean."""
        own = (res or {}).get('/ColorSpace') or {}
        return tuple((k, _content(own.get(k))) for k in ('/DefaultGray', '/DefaultRGB', '/DefaultCMYK') if k in own)

    def graphics(self, st: _State, gs: Any) -> _State:
        """The state after `gs`."""
        if gs is None:
            return dataclasses.replace(st, odd='how it is drawn could not be read')
        new: dict[str, Any] = {}
        if '/ca' in gs:
            new['alpha'] = float(gs.ca)
        if '/LW' in gs:
            new['wide'] = float(gs.LW)
        mode = gs.get('/BM')
        mode = mode[0] if isinstance(mode, pikepdf.Array) and len(mode) else mode
        odd = st.odd
        if mode is not None and str(mode) not in ('/Normal', '/Compatible'):
            odd = 'its colors are mixed with what lies under it'
        if '/SMask' in gs and str(gs.get('/SMask')) != '/None':
            odd = 'it is drawn through a mask'
        said = {**dict(st.print_), **{k: _content(gs.get(k)) for k in _PRINT if k in gs}}
        return dataclasses.replace(st, **new, odd=odd, print_=tuple(sorted(said.items(), key=lambda kv: kv[0])))

    def form(self, st: _State, x: Any, res: Any, mark: Any, layer: bool, depth: int, around: frozenset) -> None:
        inner = dataclasses.replace(st, at=pikepdf.Matrix(*map(float, x.Matrix)) @ st.at) if '/Matrix' in x else st
        if str((x.get('/Group') or {}).get('/S')) == '/Transparency':
            inner = dataclasses.replace(inner, alpha=1.0, group=inner.group * inner.alpha)
        if '/BBox' in x:
            a, b, c, d = map(float, x.BBox)
            inner = self.cut(inner, [('re', [a, b, c - a, d - b])])
        layer = layer or '/OC' in x
        self.read(x, x.get('/Resources') or res, inner, mark, layer, depth + 1, around)

    def read(
        self, stream: Any, res: Any, st: _State, mark: Any, layer: bool, depth: int, around: frozenset = frozenset()
    ) -> None:
        """around: every numbered mark that the stream is drawn in, not only the nearest one (mark)."""
        if depth > DEEPEST:
            raise ValueError('forms in forms')
        owner = None if depth == 0 else stream.objgen
        saved, open_, path, clip, letters = [], [], [], False, False
        cutting = False  # letters used as a cut-out
        for ops, op in pikepdf.parse_content_stream(stream):
            o = str(op)
            if self.puts(o, ops, path, res):
                self.held.update(within := self.numbered(around, open_))
                if o in _TEXT:
                    self.worded |= within
            if o in _PATH:
                path.append((o, [float(v) for v in ops]))
            elif o in ('W', 'W*'):
                clip = True
            elif o == 'n' or o in _FILL or o in _STROKE or o in _BOTH:
                self.shape(st, o, path)
                if clip:
                    st = self.cut(st, path)
                path, clip = [], False
            elif o == 'q':
                saved.append((st, cutting))
            elif o == 'Q':
                st, cutting = saved.pop() if saved else (st, cutting)
            elif o == 'cm':
                st = dataclasses.replace(st, at=pikepdf.Matrix(*map(float, ops)) @ st.at)
            elif o == 'w':
                st = dataclasses.replace(st, wide=float(ops[0]))
            elif o == 'gs':
                st = self.graphics(st, ((res or {}).get('/ExtGState') or {}).get(str(ops[0])))
            elif o in _DEVICE:
                st = dataclasses.replace(st, fill=(_DEVICE[o], tuple(round(float(v), 4) for v in ops)))
            elif o == 'cs':
                st = dataclasses.replace(st, fill=(str(ops[0]), None))
            elif o in ('sc', 'scn'):
                odd = any(isinstance(v, pikepdf.Name) for v in ops)
                parts = 'pattern' if odd else tuple(round(float(v), 4) for v in ops)
                st = dataclasses.replace(st, fill=(st.fill[0], parts))
            elif o == 'Tr':
                cutting = int(ops[0]) >= 4
            elif o in _TEXT:
                letters = letters or cutting
            elif o == 'ET':
                if letters:
                    st = dataclasses.replace(st, odd='it is cut out in the shape of letters')
                letters = False
            elif o == 'sh':
                self.paint(st, None)
            elif o in ('BDC', 'BMC'):
                open_.append(self.marked(ops, res, owner))
            elif o == 'EMC':
                open_ and open_.pop()
            elif o in ('Do', 'INLINE IMAGE', 'BI'):
                at = next((m for m, _ in reversed(open_) if m is not None), mark)
                hidden = layer or any(off for _, off in open_)
                x = ((res or {}).get('/XObject') or {}).get(str(ops[0])) if o == 'Do' else None
                if o == 'Do' and x is None:
                    continue  # a name that the resources don't have draws nothing
                if x is not None and str(x.get('/Subtype')) == '/Form':
                    self.form(st, x, res, at, hidden, depth, self.numbered(around, open_))
                elif x is None or str(x.get('/Subtype')) == '/Image':
                    self.picture(st, x, res, at, hidden)

    def numbered(self, around: frozenset, open_: list[tuple[Any, bool]]) -> frozenset:
        """The numbered marks in force: those around the stream and those open in it."""
        return around | {m for m, _ in open_ if isinstance(m, tuple)}

    def puts(self, o: str, ops: Any, path: list, res: Any) -> bool:
        """Whether an operator puts something on the page. A form doesn't by itself: what it draws counts. A name that leads to nothing known counts."""
        if o in _FILL or o in _STROKE or o in _BOTH:
            return bool(_points(path))
        if o in _TEXT:
            said = ops[-1] if len(ops) else None
            return any(
                isinstance(s, pikepdf.String) and len(bytes(s))
                for s in (said if isinstance(said, pikepdf.Array) else [said])
            )
        if o == 'Do':
            x = ((res or {}).get('/XObject') or {}).get(str(ops[0]))
            return x is None or str(x.get('/Subtype')) != '/Form'
        return o in ('sh', 'INLINE IMAGE', 'BI')

    def marked(self, ops: Any, res: Any, owner: Any) -> tuple[Any, bool]:
        """(the mark that a BDC or BMC sets, or None; whether it is a layer)"""
        tag, said = str(ops[0]), ops[1] if len(ops) > 1 else None
        if isinstance(said, pikepdf.Name):
            said = ((res or {}).get('/Properties') or {}).get(str(said))
        if isinstance(said, pikepdf.Dictionary) and '/MCID' in said:
            return (owner, int(said['/MCID'])), False
        return ART if tag == '/Artifact' else None, tag == '/OC'

    def shape(self, st: _State, o: str, path: list[tuple[str, list[float]]]) -> None:
        """Paints a path."""
        points = _points(path)
        if o == 'n' or not points:
            return
        grow = st.wide / 2 if o in _STROKE or o in _BOTH else 0.0
        box = _bounds(points)
        box = box[0] - grow, box[1] - grow, box[2] + grow, box[3] + grow
        white = o in _FILL and st.fill in _WHITE and st.alpha * st.group == 1 and not st.odd
        self.paint(st, [st.at.transform(p) for p in _corners(box)], white)


def covered(box: Iterable[float], others: Iterable[Iterable[float]]) -> bool:
    """Whether one of these boxes lies on this one, more than at its edge."""
    a = tuple(box)
    dx, dy = (min(EDGE, (a[2] - a[0]) / 4), min(EDGE, (a[3] - a[1]) / 4))
    a = a[0] + dx, a[1] + dy, a[2] - dx, a[3] - dy
    return any(b[0] < a[2] and b[2] > a[0] and b[1] < a[3] and b[3] > a[1] for b in map(tuple, others))


def _over(page: Any) -> list[Box]:
    """The boxes of the links, notes and form fields that lie on the page."""
    out = []
    for a in page.obj.get('/Annots') or []:
        if isinstance(a, pikepdf.Dictionary) and '/Rect' in a and str(a.get('/Subtype')) != '/Popup':
            x0, y0, x1, y1 = map(float, a.Rect)
            out.append(_bounds([(x0, y0), (x1, y1)]))
    return out


def drawn(page: Any) -> list[Place]:
    """Every picture that a page (pikepdf.Page) draws, through its forms, in the order of painting."""
    reader = _Reader(page)
    reader.read(page.obj, page.obj.get('/Resources') or pikepdf.Dictionary(), reader.start, None, False, 0)
    over = _over(page)
    out = []
    for f in reader.found:
        why = f['why']
        if why is None:
            if f['mark'] in reader.worded:
                why = 'its tag also holds text'
            elif reader.held[f['mark']] > 1:
                why = 'its tag also draws something else'
            elif covered(f['seen'], (box for box, _ in reader.painted[f['n'] + 1 :])):
                why = 'something else is painted over it'
            elif f['clear'] and covered(f['seen'], (box for box, white in reader.painted[: f['n']] if not white)):
                why = 'something else shows through it'
            elif covered(f['seen'], over):
                why = 'a link, a note or a form field lies on it'
        out.append(Place(f['x'], f['box'], f['mark'], None if why else f['look'], why))
    return out
