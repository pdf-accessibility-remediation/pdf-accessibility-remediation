"""intake_pages.py: what intake.py reads on the pages of a PDF without changing it: where images fall, which pages are spreads, how much
text the tag tree reaches, what must survive a step, and how two versions of a page differ (checklist 4.1, 10.5).

    visible_rect(page), visible_cover(ctm, vr)     the visible page area, and how much of it an image covers
    detect_spreads(path)                           pages that hold two printed pages side by side
    coverage(path), keepers(path)                  text operators the tag tree reaches; bookmarks, links and page labels
    page_pixels(), read_differently()              the measures behind intake.compare()

The work that changes a PDF stays in intake.py, and so do the functions that read the /K of the tag tree. No setting is read here.
"""

import collections, difflib, re, unicodedata
from collections.abc import Sequence
from typing import Any

import pikepdf, pypdfium2 as pdfium

from lib import pdfium_fix  # noqa: F401  PDFium's pages close in the thread that used them
from lib import tagfix

TXT_OPS = {'Tj', 'TJ', "'", '"'}

# Two printed pages per PDF page: as displayed, width >= 1.15 x height, a gutter in the middle 40-60% (columns under 10% of the
#   median ink, 0.6%+ of the width) and 25%+ of the ink on each side; a landscape page of the same size next to one counts too (a
#   chapter end leaves a half blank). Calibrated: mohr 16+1 of 17, reynolds-magazines 10 of 10, 0 in the 148 and the 30
SPREAD_ASPECT, SPREAD_BAND = 1.15, (0.40, 0.60)
GUTTER_INK, GUTTER_MIN, SPREAD_SIDE = 0.10, 0.006, 0.25
# #130: a landscape page whose (W, H) matches portrait (H_p, W_p) within 8% is a rotated single page
SPREAD_ROT_TOL = 0.08
# #130: a text line reaching 3% past both sides of the gutter with max gap < 4% of width spans it
SPREAD_SPAN_MARGIN, SPREAD_SPAN_GAP = 0.03, 0.04
# #130: when no two-up page numbers are confirmed, >=15% (and >=3) spanning-line landscape pages or <60% gutter consistency over
#   landscape text pages marks a single-page landscape book
SPREAD_SPAN_BOOK_SHARE, SPREAD_SPAN_BOOK_MIN, SPREAD_CONSIST_MIN = 0.15, 3, 0.60

# Auto-tag appearance check, second look for a page over intake.NEAR at 72 dpi: rendered at 300 dpi in quarter-inch tiles; it passes
#   when no tile has more than 50 changed pixels
TILE_DPI, TILE_PX, TILE_MAX = 300, 75, 50


# ------------------------------------------------------------------ where a drawing falls
def _mul(a, b):
    return [
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    ]


def visible_rect(page: pikepdf.Page) -> tuple[float, float, float, float]:
    """The visible page area (CropBox within the MediaBox), in PDF user space: x0, y0, x1, y1."""
    mb = [float(x) for x in page.mediabox]
    cb = [float(x) for x in page.cropbox]
    return max(mb[0], cb[0]), max(mb[1], cb[1]), min(mb[2], cb[2]), min(mb[3], cb[3])


def visible_cover(ctm: Sequence[float], vr: Sequence[float]) -> float:
    """Share of the visible area covered by the unit square drawn with this matrix (an image), clipped to that area."""
    pts = [
        (ctm[0] * u + ctm[2] * v + ctm[4], ctm[1] * u + ctm[3] * v + ctm[5])
        for u, v in ((0, 0), (1, 0), (0, 1), (1, 1))
    ]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    area = max(vr[2] - vr[0], 0) * max(vr[3] - vr[1], 0)
    inside = max(min(x1, vr[2]) - max(x0, vr[0]), 0) * max(min(y1, vr[3]) - max(y0, vr[1]), 0)
    return min(inside / max(area, 1), 1.0)


def _page_index(pdf) -> dict:
    return {pg.obj.objgen: n for n, pg in enumerate(pdf.pages, 1)}


def _mcid_image_boxes(page, mcids) -> dict:
    """The box (PDF user space) of the images drawn inside marked content with these MCIDs on one page: {mcid: [x0, y0, x1, y1]}."""
    out = {}
    try:
        ops = pikepdf.parse_content_stream(page)
    except Exception:
        return out
    ctm, stk, open_mc, xo = [1, 0, 0, 1, 0, 0], [], [], (page.obj.get('/Resources') or {}).get('/XObject') or {}
    for a, o in ops:
        o = str(o)
        if o == 'q':
            stk.append(ctm)
        elif o == 'Q' and stk:
            ctm = stk.pop()
        elif o == 'cm':
            ctm = _mul([float(x) for x in a], ctm)
        elif o == 'BDC':
            open_mc.append(int(a[1].MCID) if isinstance(a[1], pikepdf.Dictionary) and '/MCID' in a[1] else None)
        elif o == 'BMC':
            open_mc.append(None)
        elif o == 'EMC' and open_mc:
            open_mc.pop()
        elif o == 'Do' and open_mc and (mcids is None or open_mc[-1] in mcids):  # None: every MCID
            x = xo.get(a[0])
            if x is None or x.get('/Subtype') != '/Image':
                continue
            pts = [
                (ctm[0] * u + ctm[2] * v + ctm[4], ctm[1] * u + ctm[3] * v + ctm[5])
                for u, v in ((0, 0), (1, 0), (0, 1), (1, 1))
            ]
            box = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
            old = out.get(open_mc[-1])
            out[open_mc[-1]] = [
                round(v, 1)
                for v in (
                    box
                    if old is None
                    else [min(old[0], box[0]), min(old[1], box[1]), max(old[2], box[2]), max(old[3], box[3])]
                )
            ]
    return out


def _shows_image(page) -> bool:
    """Whether the page's resources reach an image, through its forms too."""
    todo, seen = [page.obj.get('/Resources')], set()
    while todo:
        for x in ((todo.pop() or {}).get('/XObject') or {}).values():
            if not isinstance(x, pikepdf.Stream):
                continue
            if x.get('/Subtype') == '/Image':
                return True
            if x.get('/Subtype') == '/Form' and x.objgen not in seen:
                seen.add(x.objgen)
                todo.append(x.get('/Resources'))
    return False


def _form_pages(pdf) -> dict:
    """{form objgen: pages whose resources reach it}: a form reached from more than one page is shared."""
    use = collections.defaultdict(set)
    for n, pg in enumerate(pdf.pages, 1):
        todo, seen = [pg.obj.get('/Resources')], set()
        while todo:
            res = todo.pop()
            for x in ((res or {}).get('/XObject') or {}).values():
                if isinstance(x, pikepdf.Stream) and x.get('/Subtype') == '/Form' and x.objgen not in seen:
                    seen.add(x.objgen)
                    use[x.objgen].add(n)
                    todo.append(x.get('/Resources'))
    return use


# ------------------------------------------------------------------ two printed pages per PDF page (4.1, 4.2, 6.1-6.4)
def _gutter(img) -> float | None:
    """The gutter of a two-page spread in a rendered page image (as displayed), as a share of the width, or None."""
    w, h = img.size
    px = img.load()
    ink = [sum(1 for y in range(0, h, 2) if px[x, y] < 128) for x in range(w)]
    inked = sorted(v for v in ink if v > 0)
    if not inked:
        return None
    med = inked[len(inked) // 2]
    best, run_, start = None, 0, None
    for x in range(int(SPREAD_BAND[0] * w), int(SPREAD_BAND[1] * w)):
        if ink[x] < GUTTER_INK * med:
            run_ += 1
            start = x if run_ == 1 else start
            if not best or run_ > best[1]:
                best = (start, run_)
        else:
            run_ = 0
    if not best or best[1] < GUTTER_MIN * w:
        return None
    mid = best[0] + best[1] // 2
    tot = sum(ink) or 1
    if sum(ink[:mid]) / tot < SPREAD_SIDE or sum(ink[mid:]) / tot < SPREAD_SIDE:
        return None
    return round(mid / w, 3)


def _has_spanning_line(pg, gutter_share: float = 0.5) -> bool:
    """True when an unrotated landscape page has a text line crossing gutter_share * W with no wide word gap (#130)."""
    W = float(pg.width)
    if W <= 0:
        return False
    chars = [c for c in pg.chars if (c.get('text') or '').strip()]
    if len(chars) < 10:
        return False
    gx = gutter_share * W
    lo, hi, max_gap = gx - SPREAD_SPAN_MARGIN * W, gx + SPREAD_SPAN_MARGIN * W, SPREAD_SPAN_GAP * W
    chars.sort(key=lambda c: (float(c['top']), float(c['x0'])))
    lines, cur, y0 = [], [], None
    for c in chars:
        t = float(c['top'])
        if y0 is None or abs(t - y0) <= 4.0:
            cur.append(c)
            y0 = t if y0 is None else y0
        else:
            lines.append(cur)
            cur, y0 = [c], t
    if cur:
        lines.append(cur)
    for ln in lines:
        ln.sort(key=lambda c: float(c['x0']))
        if float(ln[0]['x0']) < lo and float(ln[-1]['x1']) > hi:
            # Check that characters bridge across the gutter zone without a wide column gap
            in_zone = [c for c in ln if float(c['x1']) >= lo and float(c['x0']) <= hi]
            if not in_zone:
                continue
            xs = sorted(ln, key=lambda c: float(c['x0']))
            ok = True
            for a, b in zip(xs, xs[1:]):
                if float(a['x1']) <= hi and float(b['x0']) >= lo and (float(b['x0']) - float(a['x1'])) > max_gap:
                    ok = False
                    break
            if ok:
                return True
    return False


def _landscape_pages(size: dict[int, tuple[int, int]]) -> list[int]:
    """The pages shaped like a spread, without the single portrait pages that only lie on their side (#130)."""
    port = [(w, h) for w, h in size.values() if h > w]
    med_p = (
        (sorted(w for w, _ in port)[len(port) // 2], sorted(h for _, h in port)[len(port) // 2])
        if len(port) >= 4 and len(port) >= 0.5 * len(size)
        else None
    )

    def rotated_single(w, h):
        return (
            med_p is not None
            and abs(w - med_p[1]) <= SPREAD_ROT_TOL * med_p[1]
            and abs(h - med_p[0]) <= SPREAD_ROT_TOL * med_p[0]
        )

    return [p for p, (w, h) in size.items() if w >= SPREAD_ASPECT * h and not rotated_single(w, h)]


def _single_page_book(single_nums, text_land, span_pages, gut_raw) -> bool:
    """Book-level single-page landscape guards when no two-up page numbers are confirmed (#130)."""
    # 1. Single-page +1 numbering on the same half (or single band number per page) across >=2 consecutive landscape pairs
    plus1 = 0
    for p in sorted(single_nums):
        if (p + 1) not in single_nums:
            continue
        a, b = single_nums[p], single_nums[p + 1]
        same_half = any((n + 1) in b[s] for s in ('L', 'R') for n in a[s])
        solo_step = (
            len(a['L'] | a['R']) == 1
            and len(b['L'] | b['R']) == 1
            and next(iter(a['L'] | a['R'])) + 1 == next(iter(b['L'] | b['R']))
        )
        if same_half or solo_step:
            plus1 += 1
    if plus1 >= 2:
        return True
    # 2. Spanning-line share and gutter consistency across landscape text pages (multi-page landscape books)
    if len(text_land) >= 3:
        if len(span_pages) >= SPREAD_SPAN_BOOK_MIN and len(span_pages) / len(text_land) >= SPREAD_SPAN_BOOK_SHARE:
            return True
        gut_text = sum(1 for p in text_land if p in gut_raw and p not in span_pages)
        if gut_text / len(text_land) < SPREAD_CONSIST_MIN:
            return True
    return False


def detect_spreads(path: str) -> dict | None:
    """Pages that hold two printed pages side by side: {'pages', 'gutter': {page: share}, 'vertical_fonts', 'printed'}.
    Never splits a page. 'printed' holds the two printed page numbers when the halves' top/bottom bands show a pair that
    differ by one, and a neighbouring spread's pair is 2 higher or lower (not guessed otherwise).
    #130 filters: rotated single portrait pages (W~H_p, H~W_p), pages with text lines spanning the gutter, single-page
    +1 numbering across consecutive landscape pages, and (when no two-up page numbers are confirmed) books where >=15% (and >=3) of
    landscape text pages span the middle or <60% of landscape text pages show a gutter."""
    doc = pdfium.PdfDocument(path)
    size, gut = {}, {}
    try:
        for i in range(len(doc)):
            W, H = doc[i].get_size()
            size[i + 1] = (round(W), round(H))
        land_pages = _landscape_pages(size)
        for p in land_pages:
            g = _gutter(doc[p - 1].render(scale=50 / 72, grayscale=True).to_pil())
            if g:
                gut[p] = g
    finally:
        doc.close()
    if not gut:
        return None
    gut_raw = dict(gut)
    with pikepdf.open(path) as pdf:
        rot_all = {p: int(pdf.pages[p - 1].obj.get('/Rotate', 0)) % 360 for p in land_pages}
        vert_all = set()
        for p in land_pages:
            fonts = ((pdf.pages[p - 1].obj.get('/Resources') or {}).get('/Font') or {}).values()
            if any(str(f.get('/Encoding')) == '/Identity-V' or 'Vert' in str(f.get('/BaseFont') or '') for f in fonts):
                vert_all.add(p)
    from lib import plumb_fix  # noqa: F401
    import pdfplumber

    printed, cand = {}, {}
    span_pages, text_land, single_nums = set(), set(), {}
    with pdfplumber.open(path) as pl:
        for p in land_pages:
            if rot_all[p]:
                continue  # rotated page: bands and char coordinates are not as displayed
            pg = pl.pages[p - 1]
            W, H = float(pg.width), float(pg.height)
            n_ch = sum(1 for c in pg.chars if (c.get('text') or '').strip())
            if n_ch >= 20:
                text_land.add(p)
                if p not in vert_all and _has_spanning_line(pg, gut.get(p, 0.5)):
                    span_pages.add(p)
            x = gut.get(p, 0.5) * W
            nums = {'L': set(), 'R': set()}
            for top, bottom in ((0, 0.08 * H), (0.92 * H, H)):
                for side, (x0, x1) in (('L', (0, x)), ('R', (x, W))):
                    for w in pg.crop((x0, top, x1, bottom)).extract_words():
                        if re.fullmatch(r'\d{1,4}', w['text']):
                            nums[side].add(int(w['text']))
            rf = p in vert_all  # (first, second) in reading order, the second one higher
            cand[p] = [
                (r, l) if rf else (l, r) for r in nums['R'] for l in nums['L'] if (l == r + 1 if rf else r == l + 1)
            ]
            single_nums[p] = nums
    # Per-page spanning-line guard: a page with text running continuously across the middle is a single page
    for p in list(gut):
        if p in span_pages:
            del gut[p]
    if not gut:
        return None
    # Same-size landscape neighbour propagation (only non-rotated-single, non-spanning pages)
    land_set = set(land_pages)
    for p in list(gut):
        for q in (p - 1, p + 1):
            if (
                q in land_set
                and q not in gut
                and q not in span_pages
                and abs(size[q][0] - size[p][0]) <= 0.03 * size[p][0]
                and abs(size[q][1] - size[p][1]) <= 0.03 * size[p][1]
            ):
                gut[q] = 0.5
    # A pair counts only when a neighbouring spread's pair is 2 higher or lower (years in running heads do not rise by 2)
    for p, pairs in cand.items():
        if p not in gut:
            continue
        ok_ = [
            (a, b)
            for a, b in pairs
            if any((a + 2 * (q - p), b + 2 * (q - p)) in cand.get(q, []) for q in (p - 1, p + 1) if q in gut)
        ]
        if len(ok_) == 1:
            printed[p] = f'{ok_[0][0]}–{ok_[0][1]}'
    if not printed and _single_page_book(single_nums, text_land, span_pages, gut_raw):
        return None
    pages = sorted(gut)
    return {
        'pages': pages,
        'gutter': gut,
        'rotation': {p: rot_all[p] for p in pages if rot_all[p]},
        'vertical_fonts': sorted(p for p in pages if p in vert_all),
        'printed': printed,
    }


# ------------------------------------------------------------------ what must survive a step, and what the tag tree reaches
def keepers(path: str) -> dict:
    """What must survive every step: bookmarks, link annotations, page labels, page count."""
    with pikepdf.open(path) as p:
        n_out = 0
        try:
            with p.open_outline() as ol:
                stack = list(ol.root)
                while stack:
                    it = stack.pop()
                    n_out += 1
                    stack.extend(it.children)
        except Exception:
            n_out = None
        links = sum(1 for pg in p.pages for a in (pg.obj.get('/Annots') or []) if a.get('/Subtype') == '/Link')
        labels = [str(pg.label) for pg in p.pages] if '/PageLabels' in p.Root else None
        return {'pages': len(p.pages), 'bookmarks': n_out, 'links': links, 'page_labels': labels}


def parent_tree(root: Any) -> dict[int, Any]:
    """{StructParents number: what the ParentTree holds under it} of a tag tree's root."""
    pt = {}

    def nums(nd, d=0):
        if '/Nums' in nd:
            a = nd.Nums
            for k in range(0, len(a) - 1, 2):
                pt[int(a[k])] = a[k + 1]
        for kid in nd.get('/Kids', []) if d < 20 else []:
            nums(kid, d + 1)

    nums(root.ParentTree)
    return pt


def _count_text(owner, res, depth, stack, arr, pt, c) -> None:
    """Add the text operators of one content stream, and of the forms it draws, to the page's counter c. stack: the marked content
    open around it; arr: its ParentTree array."""
    try:
        ops = pikepdf.parse_content_stream(owner)
    except Exception:
        return
    for a, o in ops:
        o = str(o)
        if o in ('BDC', 'BMC'):
            tag = str(a[0])
            mc = None
            if o == 'BDC' and len(a) > 1 and isinstance(a[1], pikepdf.Dictionary) and '/MCID' in a[1]:
                mc = int(a[1].MCID)
            stack.append(
                'art'
                if tag == '/Artifact'
                else (
                    'tree'
                    if mc is not None
                    and isinstance(arr, pikepdf.Array)
                    and mc < len(arr)
                    and isinstance(arr[mc], pikepdf.Dictionary)
                    else ('stale' if mc is not None else 'other')
                )
            )
        elif o == 'EMC':
            if stack:
                stack.pop()
        elif o in TXT_OPS:
            c['artifact' if 'art' in stack else ('tagged' if 'tree' in stack else 'untagged')] += 1
        elif o == 'Do' and depth < 3 and res is not None:
            x = (res.get('/XObject') or {}).get(a[0])
            if x is not None and x.get('/Subtype') == '/Form':  # a form numbers its own marked content
                farr = pt.get(int(x.StructParents)) if '/StructParents' in x else arr
                _count_text(x, x.get('/Resources', res), depth + 1, list(stack), farr, pt, c)


def coverage(path: str) -> dict:
    """Text operators inside marked content that the tag tree reaches, inside an Artifact, or neither (untagged)."""
    p = pikepdf.open(path)
    st = p.Root.get('/StructTreeRoot')
    pt = parent_tree(st) if st is not None and '/ParentTree' in st else {}
    tot = collections.Counter()
    untagged_pages = []
    for i, pg in enumerate(p.pages, 1):
        arr = pt.get(int(pg.obj.StructParents)) if '/StructParents' in pg.obj else None
        c = collections.Counter()
        _count_text(pg, pg.obj.get('/Resources'), 0, [], arr, pt, c)
        tot += c
        if c['untagged']:
            untagged_pages.append(i)
    p.close()
    return {
        'tagged': tot['tagged'],
        'artifact': tot['artifact'],
        'untagged': tot['untagged'],
        'untagged_pages': untagged_pages[:50],
    }


# ------------------------------------------------------------------ two versions of a page (intake.compare)
def page_pixels(doc: pdfium.PdfDocument, i: int, dpi: int = 40) -> Any:
    return doc[i].render(scale=dpi / 72, grayscale=True).to_pil()


def _blurred_diff(a, b, i: int) -> float:
    """Share of a 72-dpi page that changes by more than a faint step once both renderings are softened slightly:
    sub-pixel glyph shifts vanish, a missing word does not."""
    from PIL import ImageChops, ImageFilter

    ia = page_pixels(a, i, 72).filter(ImageFilter.GaussianBlur(1))
    ib = page_pixels(b, i, 72).filter(ImageFilter.GaussianBlur(1))
    if ia.size != ib.size:
        return 1.0
    h = ImageChops.difference(ia, ib).histogram()
    return sum(h[49:]) / (ia.width * ia.height)


def _worst_tile(a, b, i: int) -> int:
    """Changed pixels in the worst quarter-inch tile at TILE_DPI, after the same softening and step as the 72-dpi check."""
    from PIL import ImageChops, ImageFilter

    ia = a[i].render(scale=TILE_DPI / 72, grayscale=True).to_pil().filter(ImageFilter.GaussianBlur(1))
    ib = b[i].render(scale=TILE_DPI / 72, grayscale=True).to_pil().filter(ImageFilter.GaussianBlur(1))
    if ia.size != ib.size:
        return 10**9
    d = ImageChops.difference(ia, ib).point(lambda v: 255 if v > 48 else 0)
    if d.getbbox() is None:
        return 0
    worst = 0
    for y in range(0, d.height, TILE_PX):
        for x in range(0, d.width, TILE_PX):
            worst = max(worst, d.crop((x, y, min(x + TILE_PX, d.width), min(y + TILE_PX, d.height))).histogram()[255])
    return worst


def read_differently(a_path: str, b_path: str, n: int, ta: str, tb: str, opened: dict) -> dict | None:
    """#127: page n's PDFium text differs, but the page draws exactly the same: the record of what PDFium reads
    differently, or None when any of (a), (b), (c) fails (see intake.compare())."""
    if 'pk_a' not in opened:
        from lib import plumb_fix  # noqa: F401
        import pdfplumber

        opened.update(
            pk_a=pikepdf.open(a_path),
            pk_b=pikepdf.open(b_path),
            pl_a=pdfplumber.open(a_path),
            pl_b=pdfplumber.open(b_path),
        )
    same, props, why = tagfix.same_drawing(opened['pk_a'], opened['pk_b'], n)
    if not same or not props:
        return None
    pt = lambda pl: re.sub(r'\s+', '', ''.join(c['text'] for c in pl.pages[n - 1].chars))
    if pt(opened['pl_a']) != pt(opened['pl_b']):
        return None
    changed = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        if op != 'equal':
            changed.append({'before': ta[i1:i2][:40], 'after': tb[j1:j2][:40]})
    chars = ''.join(c['before'] + c['after'] for c in changed)
    ld = sum(1 for ch in chars if unicodedata.category(ch)[0] in 'LN')
    return {
        'page': n,
        'characters': len(chars),
        'letters_digits': ld,
        'symbols': len(chars) - ld,
        'letters_digits_read_differently': ''.join(ch for ch in chars if unicodedata.category(ch)[0] in 'LN')[:60],
        'changes': changed[:20],
    }
