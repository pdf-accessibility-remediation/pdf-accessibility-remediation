"""audit.py: step 1 of the API pipeline. Deterministic; no model calls.

    python audit.py ORIGINAL.pdf OUT_DIR

Reads the original PDF and writes the compact view Claude decides from:

    OUT_DIR/digest.json         document facts, tag styles, rare elements, figures, page map
    OUT_DIR/figures/*.png       one crop per figure, long side at most 800 px
    OUT_DIR/table_offers.json   tables read from a scan's words, for a person to approve beside the page (lib/tablereview.py), with a picture
                                of each in figures/; OUT_DIR/text_pages.json: page pictures that look like plain text (lib/textpages.py).
                                Local only, never in the digest
    OUT_DIR/heading_lines.json  every line that could be one of many headings in one look, for a person (lib/headgroups.py). Local only, never in
                                the digest. AUDIT_ONLY=lines writes this file alone, for a run finished before it was kept
    OUT_DIR/verapdf.json        veraPDF (WCAG 2.2 machine profile) on the original: the "before" for review.md.
                                digest.json carries only its pdfua_check view (failed rules and who fixes them).
    OUT_DIR/page_reads.json     scanned pages that are mostly Hawaiian (kind haw), or hold CJK text (kind cjk, #119), for
                                read_pages.py (images in page_reads/)
    OUT_DIR/lang_candidates.json  words and passages that may be in another language (lib/langcands.py), for the
                                language step (#118); local only, never in the digest

Every element Claude may refer to is listed with its object number in the ORIGINAL file
("1234 0"); apply.py resolves those numbers against the same file. Text from the book is
included as data for Claude to read, never as instructions.
"""

import sys, os, re, json, hashlib, collections, functools
from collections.abc import Iterator
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vera
from lib import (
    plumb_fix,  # noqa: F401  first: it patches pdfplumber
    listrule,
    gaptext,
    support,
    plpages,
    prepinput,
    readorder,
    scripts,
    ocrwords,
    tablegrid,
    pagereads,
    langcands,
    cjkocr,
    keptscans,
    langboxes,
    lowres,
    tagfix,
    tablecells,
    glyphtext,
)
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them
from lib import pagefig  # #223 A2: the one test of whether a page with no tags is a drawing
from lib import blankpics, samewords, wordsheets
from lib import (
    auditrows,
    captions,
    colorder,
    digestcover,
    digestfit,
    digestrows,
    edgelines,
    hanreading,
    headfilter,
    headgroups,
    oddlines,
    plainheads,
    printedlook,
    repeatwords,
    runheads,
    scanpics,
    scantables,
    tabletitles,
    topheads,
)  # #227: whole captions, what a long list leaves out, page numbers, back matter, headings at the top of a page; on scans: running heads, tables, photographs
from lib import captionplaces  # #227: the page of a table's or a list's caption, for the review page and review.md
from lib import (
    tablereview,
    textpages,
)  # #227: what a person may approve beside the page: a table read from a scan, a page picture that is only text
import pikepdf, pdfplumber, pypdfium2 as pdfium
from PIL import Image

SRC, OUT = sys.argv[1], sys.argv[2]
RARE = 30  # styles with at most this many elements are listed one by one

pdf = support.open_or_stop(
    SRC, 'audit', new=os.environ.get('AUDIT_AGAIN') != '1'
)  # locked or protected (3), unreadable (1), PDF 2.0 / namespaced tags (3): runs with INTAKE=off
prepinput.stop_at_index_loop(pdf, 'audit')  # as apply.py and verify.py would: here, before any AI request
os.makedirs(os.path.join(OUT, 'figures'), exist_ok=True)  # after the checks: a stopped book leaves no audit behind
pages = list(pdf.pages)
pidx = {p.obj.objgen: i + 1 for i, p in enumerate(pages)}
labels = {i + 1: str(p.label) for i, p in enumerate(pages)}
st = pdf.Root.get('/StructTreeRoot')
if st is None:
    sys.exit('untagged PDF: this pipeline repairs an existing tag tree; run a tagging step first')
ONLY_LINES = os.environ.get('AUDIT_ONLY') == 'lines'
VERA = None if ONLY_LINES else vera.start(SRC)  # runs alongside the audit; collected at the end
RM = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (st.get('/RoleMap') or {}).items()}
PL = plpages.Pages(SRC)  # what the audit needs from each page (lib/plpages.py)


def page_chars(pg):
    return PL.pages[pg - 1].chars


def band(pno, top):
    """'top', 'bottom' or 'body' for a line starting at top (reader coordinates): measured from the visible page area
    (CropBox), whose top and bottom edges are where running heads and page numbers sit."""
    vx0, vt, vx1, vb = PL.pages[pno - 1].vis
    t = top - vt
    return 'top' if t < 70 else 'bottom' if t > (vb - vt) - 60 else 'body'


def vis_area(pno):
    vx0, vt, vx1, vb = PL.pages[pno - 1].vis
    return max(vx1 - vx0, 0) * max(vb - vt, 0)


def vis_part(pno, x0, t, x1, b):
    """Area of a box (reader coordinates) that lies inside the visible page area."""
    vx0, vt, vx1, vb = PL.pages[pno - 1].vis
    return max(min(x1, vx1) - max(x0, vx0), 0) * max(min(b, vb) - max(t, vt), 0)


ref = lambda n: f'{n.objgen[0]} {n.objgen[1]}'


def kids(n):
    k = n.get('/K')
    return [] if k is None else (list(k) if isinstance(k, pikepdf.Array) else [k])


def is_elem(k):
    return isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) not in ('/MCR', '/OBJR')


def S(n):
    return str(n.get('/S', '')).lstrip('/')


def mapped(s):
    seen = set()
    while s in RM and s not in seen:
        seen.add(s)
        s = RM[s]
    return s


def clip(t, n):
    t = re.sub(r'\s+', ' ', t).strip()
    return t if len(t) <= n else t[: n - 1] + '…'


# the whole texts the digest shortens, for review.md / review.html only: written to fulltext.json, never sent to the model
FULL = {'elements': {}, 'lists': {}, 'tables': {}, 'table_layout': {}, 'reading_order': [], captionplaces.KEY: {}}


def full(t):
    return re.sub(r'\s+', ' ', t).strip()


# ---- characters by (page, mcid)
mc_chars = collections.defaultdict(list)
for pno, p in enumerate(PL.pages, 1):
    for c in p.chars:
        if c.get('mcid') is not None:
            mc_chars[(pno, c.get('mcs'), c['mcid'])].append(c)  # #166: by stream (lib/plumb_fix `mcs`)


def GT(cs):
    return gaptext.gap_text(cs, page_chars)


def mc_text(pg, sk, m):
    return GT(mc_chars.get((pg, sk, m), []))  # what a reader hears (spaces from gaps)


def page_at(n):
    """The page a tag points to; a stop with the reason when that page is no longer in the PDF (removed in an editing program that left its tags)."""
    return pidx.get(n.Pg.objgen) or support.stop('audit', support.LOST_PAGE)


LOOP = 'the tags lead back to a tag that they stand in, so they have no end; a person must repair the tag tree'

# ---- walk the tree once
elems = []  # dicts in reading order
info = {}  # objgen -> dict
stack = [(k, None, None, 0, frozenset({st.objgen})) for k in reversed(kids(st))]  # the last: the tags that it stands in
while stack:
    n, par, pg, depth, above = stack.pop()
    if not is_elem(n):
        continue
    if n.is_indirect:  # every loop leads through a tag with an object number of its own
        if n.objgen in above:
            support.stop('audit', LOOP)  # here, before the AI is paid: apply.py and verify.py would never end either
        above |= {n.objgen}
    pg = page_at(n) if '/Pg' in n else pg
    order = []  # its runs and, as None, the place of each tag inside it, as they stand in /K
    for k in kids(n):
        if isinstance(k, int):
            order.append((pg, None, k))  # each run (page, stream, MCID): the stream None for the page's
        elif (
            isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR'
        ):  #   content, the form's object number (#166)
            order.append(
                (
                    page_at(k) if '/Pg' in k else pg,
                    k.Stm.objgen[0] if isinstance(k.get('/Stm'), pikepdf.Stream) else None,
                    int(k.MCID),
                )
            )
        elif is_elem(k):
            order.append(None)
    ms = [run for run in order if run is not None]
    e = {'el': n, 'par': par, 'style': S(n), 'page': pg, 'mcids': ms, 'order': order, 'depth': depth, 'kids': []}
    elems.append(e)
    info[n.objgen] = e
    if par is not None:
        info[par.objgen]['kids'].append(e)
    for k in reversed(kids(n)):
        stack.append((k, n, pg, depth + 1, above))


def pieces(e):
    """What a tag holds, in the order of its /K: its own runs, each (page, stream, MCID), and the tags inside it."""
    inside = iter(e['kids'])
    for run in e['order']:
        piece = next(inside, None) if run is None else run
        if piece is not None:
            yield piece
    yield from inside


def runs_of(e, depth=0):
    """The runs of a tag and of the tags inside it, in reading order: a Span in the middle of a title is read in the middle."""
    out = []
    for piece in pieces(e):
        if isinstance(piece, tuple):
            out.append(piece)
        elif depth < 40:
            out += runs_of(piece, depth + 1)
    return out


def chars_of(e):
    return [c for run in runs_of(e) for c in mc_chars.get(run, [])]


def raw_text(e):
    """The characters as stored (no spaces where the file has none): used where the audit decides by length."""
    return ''.join(c['text'] for c in chars_of(e))


_TEXT = {}  # #220 (Decision 7b): one text per element; the tree, its runs and their


def text_of(e):  # characters are fixed once read, and the element is kept with its text,
    h = _TEXT.get(id(e))  # so its id stays its own
    if h is None:
        h = _TEXT[id(e)] = (e, GT(chars_of(e)))
    return h[1]  # what the digest shows: spaces from gaps (gaptext.py)


_FIRST = {}  # the same for its first page (#227: asked for every element, page after page)


def first_page(e):
    h = _FIRST.get(id(e))
    if h is None:
        ps = [r[0] for r in e['mcids']] or [p for k in e['kids'] if (p := first_page(k))]
        h = _FIRST[id(e)] = (e, min(ps) if ps else e['page'])
    return h[1]


_ROOT = {}


def siblings(e):
    par = e['par']
    if par is None and 'root' not in _ROOT:
        _ROOT['root'] = [x for x in elems if x['par'] is None]  # #167: once, not per heading
    sib = info[par.objgen]['kids'] if par is not None else _ROOT['root']
    i = next(i for i, x in enumerate(sib) if x is e)
    return (sib[i - 1] if i > 0 else None), (sib[i + 1] if i + 1 < len(sib) else None)


def following(e, n):
    """The next n elements under the same parent, as lib/captions.py reads them."""
    nxt = siblings(e)[1]  # (siblings() also reads the root's children once)
    if nxt is None:
        return []
    sib = info[e['par'].objgen]['kids'] if e['par'] is not None else _ROOT['root']
    i = next(i for i, x in enumerate(sib) if x is nxt)
    return [
        {'tag': mapped(x['style']), 'style': x['style'], 'text': text_of(x), 'page': first_page(x)}
        for x in sib[i : i + n]
    ]


# ---- styles
by_style = collections.OrderedDict()
for e in elems:
    by_style.setdefault(e['style'], []).append(e)
styles = []
for s, es in by_style.items():
    pgs = [first_page(e) for e in es if first_page(e)]
    samples = [clip(text_of(e), 90) for e in es[:40] if text_of(e).strip()][:3]
    styles.append(
        {
            'style': s,
            'maps_to': mapped(s),
            'count': len(es),
            'pages': [min(pgs), max(pgs)] if pgs else None,
            'samples': samples,
        }
    )

# ---- rare elements, listed one by one (headings, labels, title page, lists, captions …)
SKIP = {'Document', 'Story', 'Sect', 'Art', 'Part', 'Link', 'Index', 'Reference', 'Note', 'Span', 'Figure'}
rare = []
for s, es in by_style.items():
    if len(es) > RARE or s in SKIP or mapped(s) in ('Span', 'Link'):
        continue
    avg = sum(len(raw_text(e)) for e in es) / max(1, len(es))
    if re.fullmatch(r'H[1-6]?', mapped(s)):
        continue  # listed under headings
    if mapped(s) in ('L', 'LI', 'LBody', 'Lbl', 'Table', 'TR', 'TD', 'TH', 'THead', 'TBody', 'TFoot'):
        continue  # under lists / tables
    if avg > 110:
        continue  # long body paragraphs: samples are enough
    for e in es:
        _, nxt = siblings(e)
        FULL['elements'][ref(e['el'])] = full(text_of(e))
        rare.append(
            {
                'obj': ref(e['el']),
                'style': s,
                'page': first_page(e),
                'label': labels.get(first_page(e)),
                'text': clip(text_of(e), 110),
                'next': None if nxt is None else f'{nxt["style"]}: {clip(text_of(nxt), 50)}',
            }
        )


# ---- reading order of the big containers, as the tree has them
def page_span(e, acc=None):
    acc = set() if acc is None else acc
    acc.update(r[0] for r in e['mcids'] if r[0])
    for k in e['kids']:
        page_span(k, acc)
    return acc


reading_order = []
for e in elems:
    if e['style'] in ('Story', 'Sect', 'Art', 'Part', 'Div') or mapped(e['style']) in ('Sect', 'Art', 'Part'):
        ps = page_span(e)
        if ps:
            first = next((text_of(k) for k in e['kids'] if text_of(k).strip()), '')
            reading_order.append(readorder.line(e['style'], min(ps), max(ps), e['depth'], clip(first, 40)))


# the same order for the review page (fulltext.json, never sent): every container (lib/readorder.py), with its
# parent container, the first page of each child (where move_section can put a section) and whether it is placed elsewhere
def container_above(e):
    p = e['par']
    while p is not None and not readorder.is_container(S(p), mapped(S(p))):
        p = info[p.objgen]['par']
    return p


# the page check verify.py makes after the changes (1.3.2, lib/readorder.py), on the original: tagged text runs in
# tag-tree order, each with its block, the runs inside notes, figures and captions left out
jump_seq, jump_apart, in_tables = (
    collections.defaultdict(list),
    collections.Counter(),
    set(),
)  # jump_apart: the characters left out, by page; in_tables: a table's runs
stk = [(k, None, False, None, False) for k in reversed(kids(st))]
while stk:
    n, pg, out_of_flow, blk, tab = stk.pop()
    if isinstance(n, int) or (
        isinstance(n, pikepdf.Dictionary) and str(n.get('/Type')) == '/MCR'
    ):  # form runs too (#166)
        p, sk, m = (
            (pg, None, n)
            if isinstance(n, int)
            else (
                pidx[n.Pg.objgen] if '/Pg' in n else pg,
                n.Stm.objgen[0] if isinstance(n.get('/Stm'), pikepdf.Stream) else None,
                int(n.MCID),
            )
        )
        cs = mc_chars.get((p, sk, m))
        if cs and ''.join(c['text'] for c in cs).strip():
            r = readorder.of_chars(cs)
            r.tag, r.table = blk, tab
            if out_of_flow:
                jump_apart[p] += r.n
            else:
                jump_seq[p].append(r)
            if tab:
                in_tables.add((p, sk, m))
        continue
    if not is_elem(n):
        continue
    pg = pidx[n.Pg.objgen] if '/Pg' in n else pg
    s = mapped(S(n))
    flow = out_of_flow or s in readorder.PLACED_ELSEWHERE
    blk = readorder.block(blk, s, n.objgen)
    for k in reversed(kids(n)):
        stk.append((k, pg, flow, blk, tab or s == 'Table'))
FULL['page_jumps'] = readorder.page_jumps(jump_seq)
FULL['read_across'] = readorder.read_across(jump_seq)  # (#227: straight across the columns)
for e in elems:
    if not readorder.is_container(e['style'], mapped(e['style'])):
        continue
    ps = page_span(e)
    par = container_above(e)
    top = e['par'] is None or mapped(S(e['par'])) == 'Document'
    FULL['reading_order'].append(
        {
            'id': ref(e['el']),
            'parent': ref(par) if par is not None else None,
            'style': e['style'],
            'first': min(ps) if ps else None,
            'last': max(ps) if ps else None,
            'ranges': readorder.ranges(ps),
            'depth': e['depth'],
            'text': clip(next((text_of(k) for k in e['kids'] if text_of(k).strip()), ''), 80),
            'skip': readorder.skip(mapped(e['style']), [mapped(k['style']) for k in e['kids']]),
            'group': e['style'] in readorder.GROUPING or mapped(e['style']) in readorder.GROUPING,
            'under': ref(e['par']) if e['par'] is not None and top is False else None,
            'top': top,
            'firsts': [min(x) for k in e['kids'] if (x := page_span(k))],
            'kid_styles': sorted(
                {k['style'] for k in e['kids']}
            ),  # the review page: a container of captions only is tied to its figure
            # a small one-page container's runs, so the review page can tell which of the AI's text rules would hide it
            **({'runs': [mc_text(*r) for r in rs]} if ps and len(ps) == 1 and len(rs := runs_of(e)) <= 100 else {}),
        }
    )

# ---- figures, with crops
docs = pdfium.PdfDocument(SRC)
renders = {}


def crop(pg, box, name):
    """Crop box (reader coordinates, measured from the full sheet) out of the rendering, which shows only the visible
    area (CropBox): the box is shifted by the visible area's offset and clipped to it. None when nothing of it is visible."""
    if pg not in renders:
        renders[pg] = docs[pg - 1].render(scale=2).to_pil()
    im = renders[pg]
    vx0, vt, vx1, vb = PL.pages[pg - 1].vis
    x0, t, x1, b = max(box[0], vx0), max(box[1], vt), min(box[2], vx1), min(box[3], vb)
    if x1 <= x0 or b <= t:
        return None
    x0, t, x1, b = [v * 2 for v in (x0 - vx0, t - vt, x1 - vx0, b - vt)]
    c = im.crop((max(0, x0 - 4), max(0, t - 4), min(im.width, x1 + 4), min(im.height, b + 4)))
    if max(c.size) > 800:
        c.thumbnail((800, 800))
    c.convert('RGB').save(os.path.join(OUT, 'figures', name))
    return c.size


KEPT = keptscans.from_intake(SRC)  # page scans intake kept as figures: {page: {ink_outside_text, reason?}}
figures = []
fig_images = {}  # obj -> the figure's own images, for lib/lowres.py (kept out of the digest's figures)
for e in elems:
    if mapped(e['style']) != 'Figure':
        continue
    pg = first_page(e)
    box = None
    if pg:
        ids = {(r[1], r[2]) for r in e['mcids'] if r[0] == pg}
        ims = [i for i in PL.pages[pg - 1].images if (i.get('mcs'), i.get('mcid')) in ids]
        if ims:
            box = [
                min(i['x0'] for i in ims),
                min(i['top'] for i in ims),
                max(i['x1'] for i in ims),
                max(i['bottom'] for i in ims),
            ]
    said = captions.after(
        pg, following(e, captions.FIGURES_MAX + 1 + captions.PARTS_MAX)
    )  # #227: the caption whole, other text short
    f = {
        'obj': ref(e['el']),
        'page': pg,
        'label': labels.get(pg),
        'alt': str(e['el'].get('/Alt', '')) if '/Alt' in e['el'] else None,
        'at_root': e['par'] is None,
        'parent_style': info[e['par'].objgen]['style'] if e['par'] is not None else None,
        'single_run': len(e['mcids']) == 1 and not e['kids'],
        'bbox_pt': [round(v) for v in box] if box else None,
        'next': said['next'],
        'image': None,
        **({'later_caption': said['later_caption']} if 'later_caption' in said else {}),
    }
    if box and pg:
        f['area_pct'] = round(100 * vis_part(pg, *box) / max(vis_area(pg), 1), 1)  # share of the visible page
        name = f'p{pg:03d}_{e["el"].objgen[0]}.png'
        px = crop(pg, box, name)
        if px:
            f['image'] = 'figures/' + name
            f['image_px'] = px
        else:
            f['outside_visible_area'] = True  # drawn only outside the visible page area: no crop
    if box and pg:
        fig_images[f['obj']] = ims
    if f['alt'] and '\x00' in f['alt']:
        f['alt_has_nul'] = True
        f['alt'] = f['alt'].replace('\x00', '\\x00')
    if '/ActualText' in e['el']:  # #125 (M3): record existing /ActualText on Figure elements
        at_val = str(e['el'].get('/ActualText', ''))
        if '\x00' in at_val:
            f['actual_text_has_nul'] = True
            at_val = at_val.replace('\x00', '\\x00')
        f['actual_text'] = at_val
    if (
        box and pg and glyphtext.is_glyph_in_text(box, PL.pages[pg - 1].chars)
    ):  # #125: tiny glyph image inside running text
        f['glyph_in_text'] = True
        before_, after_ = glyphtext.around(
            box, PL.pages[pg - 1].chars, drawings=PL.pages[pg - 1].images
        )  # #227: for a person, never sent: the word around it; same_drawing = the same picture, byte for byte
        FULL.setdefault('glyphs_in_text', []).append(
            {
                'obj': f['obj'],
                'page': pg,
                'label': f['label'],
                'image': f['image'],
                'before': before_,
                'after': after_,
                'same_drawing': ims[0].get('print') if len(ims) == 1 else None,
            }
        )
    if (
        pg in KEPT and (f.get('area_pct') or 0) >= 100 * keptscans.PAGE_SCAN_AREA
    ):  # review 06: the page scan intake's picture test kept (a plate, a map, a photo page)
        f['kept_by_picture_test'] = dict(KEPT[pg])
        if f['image']:  # #227: how many photographs the one scan holds, or that it looks like a page of text
            pl_ = PL.pages[pg - 1]
            cx_, ct_, cr_, cb_ = (
                max(box[0], pl_.vis[0]),
                max(box[1], pl_.vis[1]),
                min(box[2], pl_.vis[2]),
                min(box[3], pl_.vis[3]),
            )
            size_ = (cr_ - cx_, cb_ - ct_)  # the crop's own corner and size (crop() above)
            ws_ = [
                [w[0] - cx_, w[1] - ct_, w[2] - cx_, w[3] - ct_, *w[4:]]
                for w in scantables.page_words(pl_.chars, (cx_, ct_, cr_, cb_))
            ]
            with Image.open(os.path.join(OUT, f['image'])) as im_:
                seen_ = scanpics.photos(im_, ws_, *size_)
                left_ = scanpics.leftover(im_, ws_, *size_)
            if len(seen_['boxes']) > 1:
                f['photographs'] = {
                    'count': len(seen_['boxes']),
                    'at': scanpics.where(seen_['boxes'], *size_),
                    **({'other_areas': seen_['others']} if seen_['others'] else {}),
                }
            elif not seen_['boxes'] and left_ < scanpics.TEXT_PAGE and len(ws_) >= scantables.WORDS_MIN:
                f['looks_like_text'] = True
    figures.append(f)

# ---- pages with no tags at all that hold a drawing (a full-page map, plate or cover): the executor wraps each
#      whole page in one Figure; the model sees the page image and writes its alt text (page_figures)
PAINT = {'S', 's', 'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'}
PATHB = {'m', 'l', 'c', 'v', 'y', 're', 'h', 'W', 'W*'}
SHOW = {'Tj', 'TJ', "'", '"'}


def page_inventory(page):
    inv = collections.Counter()

    def walk(stream, res, tr, depth=0):
        if depth > 12:
            return
        xo = (res or {}).get('/XObject') or {}
        gs = []
        path = False
        for ins in pikepdf.parse_content_stream(stream):
            op, ops = str(ins.operator), ins.operands
            if op in ('BDC', 'BMC'):
                if str(ops[0]) == '/Artifact':
                    inv['artifact'] += 1
                if op == 'BDC' and tagfix.bdc_mcid(ops, res) is not None:
                    inv['mcid'] += 1  # a named property list too (review 04 H1)
            elif op == 'q':
                gs.append(tr)
            elif op == 'Q':
                tr = gs.pop() if gs else tr
            elif op == 'Tr':
                tr = int(ops[0])
            elif op in PATHB:
                path = True
            elif op == 'n':
                path = False
            elif op in PAINT and path:
                inv['paths'] += 1
                path = False
            elif op in SHOW:
                inv['hidden_text' if tr == 3 else 'text'] += 1
            elif op in ('BI', 'INLINE IMAGE', 'sh'):
                inv['images'] += 1
            elif op == 'Do':
                x = xo.get(ops[0])
                if x is None:
                    continue
                if str(x.get('/Subtype')) == '/Image':
                    inv['images'] += 1
                elif str(x.get('/Subtype')) == '/Form':
                    walk(x, x.get('/Resources') or res, tr, depth + 1)

    walk(page, page.obj.get('/Resources'), 0)
    return inv


page_figures = []
for pno, p in enumerate(PL.pages, 1):
    if any(c.get('mcid') is not None or c.get('tag') == 'Artifact' for c in p.chars + p.images):
        continue
    inv = page_inventory(pages[pno - 1])
    if inv['mcid'] or inv['artifact'] or inv['hidden_text'] or pages[pno - 1].obj.get('/Annots'):
        continue
    if not (inv['images'] or inv['paths']):
        continue
    with pdfplumber.open(
        SRC, pages=[pno]
    ) as one:  # #223 A2: real text outside the drawing: a page of text, not a figure
        if pagefig.text_outside(one.pages[0])[0]:
            continue
    name = f'page_{pno:03d}.png'
    page_figures.append(
        {
            'page': pno,
            'label': labels.get(pno),
            'images': inv['images'],
            'paths': inv['paths'],
            'text_operators': inv['text'],
            'sample_text': clip(GT(p.chars), 80),
            'image': 'figures/' + name,
            'image_px': crop(pno, [p.vis[0], p.vis[1], p.vis[2], p.vis[3]], name),
        }
    )


# ---- page map, repeated top/bottom lines, front matter
def printed(pno):
    """The characters of each printed line of a page's tagged text, across its columns."""
    rows = []
    for c in sorted(
        (c for c in PL.pages[pno - 1].chars if c.get('mcid') is not None), key=lambda c: (round(c['top']), c['x0'])
    ):
        if rows and abs(rows[-1][0] - c['top']) < 3:
            rows[-1][1].append(c)
        else:
            rows.append([c['top'], [c]])
    return [sorted(r, key=lambda x: x['x0']) for _, r in rows]


def lines(pno):
    return [GT(r) for r in printed(pno)]


def read_lines(pno, contents=False):
    """The same lines as they are read (#227): on a page in columns, down one column, then the next. Whole lines there run two columns together, which looks like a wrong order."""
    body = [r for r in jump_seq.get(pno) or [] if not r.table]
    if readorder.turned(sum(r.across for r in body), sum(r.down for r in body)):
        return lines(pno)
    return [
        GT(r)
        for r in readorder.in_columns(
            printed(pno), readorder.blocks(body)[0], contents, lambda c: (pno, c.get('mcs'), c['mcid']) in in_tables
        )
    ]


page_map, first_line, rep, edge_rows = [], {}, collections.defaultdict(list), {}
for pno in range(1, len(pages) + 1):
    printed_rows = printed(pno)
    ls = [GT(row) for row in printed_rows]
    rl = read_lines(pno)
    for edge in ('top', 'bottom'):
        edge_rows[pno, edge] = repeatwords.edge_line(printed_rows, ls, edge, pno, band)
    first_line[pno] = clip(ls[0], 70) if ls else ''
    page_map.append(f'{pno}|{labels[pno]}|{clip(rl[0], 70) if rl else "(no tagged text)"}')
    by = collections.defaultdict(list)
    for c in PL.pages[pno - 1].chars:
        if c.get('mcid') is not None:
            by[(pno, c.get('mcs'), c['mcid'])].append(c)
    for m, cs in by.items():
        top = min(c['top'] for c in cs)
        t = clip(GT(cs), 80)
        if band(pno, top) != 'body':
            rep[(repeatwords.masked(t), band(pno, top))].append((pno, t, m))
body_words = repeatwords.body_words(
    rep, edge_rows
)  # #227: words of the text that begins or ends the pages are no running heads
repeated = [
    {
        'pattern': k[0],
        'position': k[1],
        'count': len(v),
        'pages': [v[0][0], v[-1][0]],
        'example': v[0][1],
        'runs': [x[2] for x in v],
    }
    for k, v in rep.items()
    if len(v) >= 3 and len(re.sub(r'[^a-z]', '', k[0])) >= 3 and k not in body_words
]
front = [
    {'page': p, 'label': labels[p], 'text': clip(' / '.join(read_lines(p)), 900)}
    for p in range(1, min(12, len(pages)) + 1)
]
contents_pages = digestcover.contents(
    first_line, lines
)  # #227: nesting is read from them. Found from whole lines, each entry beside its number
for p in contents_pages:
    front = [x for x in front if x['page'] != p]
    front.append(
        {'page': p, 'label': labels[p], 'text': clip(' / '.join(read_lines(p, True)), 2500), 'why': 'contents page'}
    )

# ---- CJK and links (summaries only; the executor handles them by rule)
cjk = collections.Counter()
cjk_ex = []  # the same script test as apply.py's language step (lib/scripts.py)
for (p, _sk, m), cs in mc_chars.items():
    t = ''.join(c['text'] for c in cs)
    kind = scripts.kind(t)
    if kind is None:
        continue
    cjk[kind] += 1
    if len(cjk_ex) < 12 and kind == 'han_only':
        cjk_ex.append({'page': p, 'text': clip(t, 30)})
link_pages = collections.Counter()
for pno, p in enumerate(pages, 1):
    for a in p.obj.get('/Annots') or []:
        if str(a.get('/Subtype')) == '/Link':
            link_pages[pno] += 1


# ---- fonts: body size, so headings can be told apart from body text
def is_bold(c):
    return bool(re.search(r'Bold|Semibold|Black|Heavy|Demi', c.get('fontname', ''), re.I))


size_count = collections.Counter(round(c['size'] * 2) / 2 for cs in mc_chars.values() for c in cs)
BODY = size_count.most_common(1)[0][0] if size_count else 10.0


def font_of(e):
    cs = [c for c in chars_of(e) if c['text'].strip()]
    if not cs:
        return None, None
    size = collections.Counter(round(c['size'] * 2) / 2 for c in cs).most_common(1)[0][0]
    return size, round(sum(is_bold(c) for c in cs) / len(cs), 2)


def in_band(e):
    cs = chars_of(e)
    if not cs:
        return False
    p = e['page'] or first_page(e) or 1
    top = min(c['top'] for c in cs)
    return band(p, top) != 'body'


# ---- every heading, whatever its count; and short body lines that look like headings
def table_title(e: dict, text: str, size: float | None) -> dict[str, str]:
    """{} or the mark for a line that may be a printed table's title (lib/tabletitles.py)."""
    following = siblings(e)[1]
    below = ''
    if following is not None and first_page(following) == first_page(e):
        below = text_of(following)
    return tabletitles.mark(text, below, size, BODY)


headings, candidates, candidate_els, at_edge = [], [], {}, {}
heading_siblings = {}  # {heading: [the style of the tag before it, the style of the one after it]}, under the same parent
for e in elems:
    m = mapped(e['style'])
    t = text_of(e).strip()
    tr = raw_text(e).strip()  # tr: decisions by length, as before
    if re.fullmatch(r'H[1-6]?', m):
        size, bold = font_of(e)
        prev, nxt = siblings(e)
        FULL['elements'][ref(e['el'])] = full(t)
        heading_siblings[ref(e['el'])] = [None if x is None else x['style'] for x in (prev, nxt)]
        headings.append(
            {
                'obj': ref(e['el']),
                'style': e['style'],
                'level': m,
                'page': first_page(e),
                'label': labels.get(first_page(e)),
                'text': clip(t, 110),
                'size': size,
                'bold': bold,
                **printedlook.look(chars_of(e), t),
                **table_title(e, t, size),
                'next': None if nxt is None else f'{nxt["style"]}: {clip(text_of(nxt), 50)}',
            }
        )
    elif m == 'P' and 2 <= len(tr) <= 90:
        size, bold = font_of(e)
        if size and (
            size >= BODY * 1.15 or (size >= BODY + 0.5 and len(tr) <= 40) or (bold >= 0.9 and not tr.endswith('.'))
        ):
            FULL['elements'][ref(e['el'])] = full(t)
            candidates.append(
                {
                    'obj': ref(e['el']),
                    'style': e['style'],
                    'page': first_page(e),
                    'label': labels.get(first_page(e)),
                    'text': clip(t, 90),
                    'size': size,
                    'bold': bold,
                    **printedlook.look(chars_of(e), t),
                    **table_title(e, t, size),
                }
            )
            candidate_els[candidates[-1]['obj']] = e
            # a large line in the top band is a chapter opener's title (running heads are body size or smaller); any other there may be either
            if size < BODY * 1.3 and in_band(e):
                at_edge[candidates[-1]['obj']] = band(
                    e['page'] or first_page(e) or 1, min(c['top'] for c in chars_of(e))
                )
all_candidates = every_candidate = sorted(candidates, key=lambda c: c['page'] or 0)
on_page = {}


def on_the_page(e, p, cs):  # a line's place on the page and its neighbors, for lib/headfilter.py and lib/headgroups.py
    if p not in on_page:
        on_page[p] = [x for x in PL.pages[p - 1].chars if x.get('mcid') is not None and x['text'].strip()]
    own = {id(x) for x in cs}
    return {
        **headfilter.place(cs, [x for x in on_page[p] if id(x) not in own], PL.pages[p - 1].vis),
        **{
            k: None if n is None else (mapped(n['style']), text_of(n)[:80])
            for k, n in zip(('prev', 'next'), siblings(e))
        },
    }


def printed_on(e, p):
    return [x for x in chars_of(e) if x['text'].strip() and x['pg'] == p]


# what stands at the top and bottom of the pages, by whole printed line (#227; lib/edgelines.py), and there the text the file already hides
types_ = {}  # tag -> the standard types from it up to the root (a parent comes before its kids)
for e in elems:
    types_[e['el'].objgen] = [mapped(e['style']), *(types_[e['par'].objgen] if e['par'] is not None else ())]
over_ = {pm: types_[e['el'].objgen] for e in elems for pm in e['mcids']}


@functools.cache
def edge_lines():
    return [
        x
        for n, p in enumerate(PL.pages, 1)
        for x in edgelines.page_lines(p.chars, n, p.vis, lambda sk, m: over_.get((n, sk, m)))
    ]


@functools.cache
def hidden_lines() -> list[dict]:
    return [line for n, p in enumerate(PL.pages, 1) for line in edgelines.hidden(p.chars, n, p.vis)]


# #227: a line at the top or bottom of its page is left out only when it is a running head or a page number, and marked when that can't be told
edge_left = {}  # tag -> why it is left out (lib/topheads.py)
if at_edge:
    page_rows = collections.defaultdict(list)
    for x in (*edge_lines(), *hidden_lines()):
        page_rows[x['page']].append(x)
    waiting = [
        (c, c['page'] or 1, printed_on(candidate_els[c['obj']], c['page'] or 1))
        for c in all_candidates
        if c['obj'] in at_edge
    ]
    for (
        _c,
        p,
        cs,
    ) in (
        waiting
    ):  # a line that also holds text outside the tags isn't among them: the tag's own part of it stands for it
        if cs and not any(topheads.line_at(x['top'], page_rows[p]) for x in cs):
            page_rows[p] += edgelines.page_lines(cs, p, PL.pages[p - 1].vis, lambda sk, m: ())
    told_ = topheads.judge(
        [x for xs in page_rows.values() for x in xs],
        [(x['page'], x['text']) for x in headings + [c for c in all_candidates if c['obj'] not in at_edge]],
    )
    for c, p, cs in waiting:
        what = topheads.of_tag([x['top'] for x in cs], page_rows[p], told_)
        if what in headfilter.REASONS:
            edge_left[c['obj']] = what
            del candidate_els[c['obj']]
        elif what:
            c['edge'] = at_edge[c['obj']] + topheads.MARKS[what]
    all_candidates = [c for c in all_candidates if c['obj'] not in edge_left]


def heading_lines():
    for c in all_candidates:
        e = candidate_els[c['obj']]
        p = c['page'] or 1
        yield {**c, 'text': text_of(e), **on_the_page(e, p, printed_on(e, p))}


# #227: every likely heading, and up to 200 lines in all while there are captions, running heads and the like to fill up with
not_likely, added = (
    {},
    {c['obj'] for c in all_candidates if c['obj'] in at_edge},
)  # added: the lines at an edge take no other line's place
rest_ = [c for c in all_candidates if c['obj'] not in added]
if len(rest_) > 200:
    judged = list(heading_lines())
    not_likely = headfilter.unlikely([x for x in judged if x['obj'] not in at_edge], len(pages), BODY, contents_pages)
    if added:
        not_likely |= {
            o: why
            for o, why in headfilter.unlikely(judged, len(pages), BODY, contents_pages).items()
            if o in at_edge and why not in ('running_head', 'page_number')
        }
chosen_ = {
    c['obj'] for c in headfilter.choose(rest_, not_likely, max(200, sum(c['obj'] not in not_likely for c in rest_)))
}
candidates = [c for c in all_candidates if c['obj'] in chosen_ or c['obj'] in added and c['obj'] not in not_likely]
# #227: the lines that could be one of many headings in one look, for a person. A file of its own: the AI never sees it
_pics, _figs = {}, collections.defaultdict(list)  # _figs: page -> its Figures, in the tree's order
for e in elems:
    if mapped(e['style']) == 'Figure':
        _figs[first_page(e)].append(e)


def picture_areas(p):  # a page's pictures, not the scan it is printed on nor a thin banner behind a title
    if p not in _pics:
        pl = PL.pages[p - 1]
        boxes = [(i['x0'], i['top'], i['x1'], i['bottom']) for i in pl.images]
        if sum(vis_part(p, *b) for b in boxes) > 0.6 * vis_area(p):
            boxes = []
        for e in _figs.get(p, ()):
            for a in (lambda a: list(a) if isinstance(a, pikepdf.Array) else [a])(e['el'].get('/A')):
                b = a.get('/BBox') if isinstance(a, pikepdf.Dictionary) else None
                if b is not None and len(b) == 4:
                    x0, y0, x1, y1 = map(float, b)
                    boxes.append((min(x0, x1), pl.height - max(y0, y1), max(x0, x1), pl.height - min(y0, y1)))
        _pics[p] = [b for b in boxes if vis_part(p, *b) < 0.6 * vis_area(p) and b[3] - b[1] > 60]
    return _pics[p]


def within(e, types):
    e = None if e['par'] is None else info[e['par'].objgen]
    while e is not None:
        if mapped(e['style']) in types:
            return True
        e = None if e['par'] is None else info[e['par'].objgen]
    return False


def is_italic(c):
    return printedlook.is_italic(c.get('fontname'))  # the one rule for italics: "MinionPro-It" is one too


def in_part(e):  # what the tag stands in, where no heading can stand (lib/headgroups.py PLACES), or None
    e = None if e['par'] is None else info[e['par'].objgen]
    while e is not None:
        if w := headgroups.PLACES.get(mapped(e['style'])):
            return w
        e = None if e['par'] is None else info[e['par'].objgen]


def parts_of(e):  # the characters of each of the tag's own parts, in its order: a run of text, or a tag inside it
    out = []
    for k in kids(e['el']):
        if is_elem(k):
            cs = chars_of(info[k.objgen])
        elif isinstance(k, int):
            cs = mc_chars.get((e['page'], None, k), [])
        else:
            cs = (
                mc_chars.get(
                    (
                        page_at(k) if '/Pg' in k else e['page'],
                        k.Stm.objgen[0] if isinstance(k.get('/Stm'), pikepdf.Stream) else None,
                        int(k.MCID),
                    ),
                    [],
                )
                if '/MCID' in k
                else []
            )
        out.append(cs)
    return out


def apart(
    parts, head
):  # can the heading be separated from the text of its paragraph; the text after it (lib/headgroups.py cut)
    parts = [[c for c in p if c['text'].strip()] for p in parts]
    what, at = headgroups.cut(parts, head)
    mine = {id(c) for c in head}
    before = [c for p in parts[:at] for c in p] if at else head
    after = [c for p in (parts[at:] if at else parts) for c in p if id(c) not in mine]
    return what, GT(before), clip(GT(after[: 3 * headgroups.AFTER]), headgroups.AFTER)


def lines_alike():
    first = {ref(x['el']): x for x in candidate_els.values()}
    level = {h['obj']: h['level'] for h in headings}
    for e in elems:
        o, m = ref(e['el']), mapped(e['style'])
        if o not in level and m != 'P':
            continue
        p = first_page(e) or 1
        joined = False
        if o in level or o in first:
            cs = printed_on(e, p)
        elif len(raw_text(e).strip()) <= 90:
            cs = printed_on(e, p)
        else:
            ps = parts_of(e)
            own = [x for x in [c for q in ps for c in q][:400] if x['text'].strip() and x['pg'] == p]
            cs = headgroups.head_part(own, is_bold) or headgroups.label_part(own, GT)
            joined = True
        if not cs:
            continue
        italic = round(sum(map(is_italic, cs)) / len(cs), 2)
        text = GT(cs) if joined else text_of(e)
        if joined:
            what, text, after = apart(ps, cs)
        # a line in the text's own look is listed only for its label ("Lesson 10"), for a person to start from
        by_label = o not in level and o not in first and not headgroups.kind(text, italic)
        if by_label and (not headgroups.label(text, alone=joined) or p in contents_pages or in_part(e)):
            continue
        x = {
            'obj': o,
            'style': e['style'],
            'page': p,
            'text': text,
            'size': collections.Counter(round(c['size'] * 2) / 2 for c in cs).most_common(1)[0][0],
            'bold': round(sum(map(is_bold, cs)) / len(cs), 2),
            'italic': italic,
            'lines': len(headgroups.rows(cs)),
            **on_the_page(e, p, cs),
            **headgroups.spot(text, cs, PL.pages[p - 1]),
            'possible': o in first,
            'level': level.get(o),
        }
        cx, cy = (x['box'][0] + x['box'][2]) / 2, (x['box'][1] + x['box'][3]) / 2
        if joined:
            x.update(
                joined=True, cut=what, after=after, **({'runs_on': True} if headgroups.runs_on(text, after) else {})
            )
            if w := in_part(e):
                x['place'] = w
        if by_label:
            x['by_label'] = True
        if within(e, ('Table',)):
            x['table'] = True
        if within(e, ('Figure',)) or any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in picture_areas(p)):
            x['picture'] = True
        yield {**x, 'box': [round(v, 1) for v in x['box']]}


look_alikes = {
    'source': hashlib.sha256(open(SRC, 'rb').read()).hexdigest(),
    'pages': len(pages),
    'body': BODY,
    'contents': list(contents_pages),
    'lines': list(lines_alike()),
}
json.dump(look_alikes, open(os.path.join(OUT, headgroups.FILE), 'w', encoding='utf-8'), ensure_ascii=False)
if ONLY_LINES:
    sys.exit(0)


# ---- lists and tables, one by one, so false ones can be flattened
def kids_mapped(e, t):
    return [k for k in e['kids'] if mapped(k['style']) == t]


def tagged_kids(e: dict) -> list[tuple[str, str, str]]:
    """(obj, tag, text) of each tag directly inside e."""
    return [(ref(k['el']), mapped(k['style']), text_of(k)) for k in e['kids']]


def caption_of(e: dict) -> dict[str, dict[str, Any]]:
    """The caption of a table or list e, for the digest, with its own page. Its whole text and its style go to fulltext.json."""
    given = captions.of_group(tagged_kids(e))
    for k in e['kids']:
        if given and ref(k['el']) == given['caption']['obj']:
            FULL[captionplaces.KEY][ref(k['el'])] = captionplaces.kept(first_page(k), full(text_of(k)), k['style'])
            return digestrows.captioned(given, first_page(k))
    return given


lists = []
left_objs = {}
picture_pages = {e['page'] for e in elems if mapped(e['style']) == 'Figure'} - {None}
_forms = {}  # what a move needs to know about a form the text is drawn in: read only when a list asks


def form_why(ks):
    for k in ks:
        if not (
            isinstance(k, pikepdf.Dictionary)
            and str(k.get('/Type')) == '/MCR'
            and isinstance(k.get('/Stm'), pikepdf.Stream)
        ):
            continue
        if not _forms:
            _forms.update(entries=langboxes.parent_tree(pdf), draws=tagfix.form_draws(pages, lambda f: f.read_bytes()))
        if w := tagfix.form_run_why(
            k.Stm, lambda f: _forms['entries'].get(int(f.StructParents)), lambda: _forms['draws']
        ):
            return w
    return None


for e in elems:
    if mapped(e['style']) != 'L':
        continue
    items = kids_mapped(e, 'LI')
    plan = listrule.plan(
        e['el'],
        '' if e['par'] is None else mapped(S(e['par'])),
        kids,
        is_elem,
        lambda n: mapped(S(n)),
        lambda n: text_of(info[n.objgen]),
        form_why,
        lambda n: info[n.objgen]['page'] in picture_pages,
    )  # #227: apply.py's own answer
    rule = plan is not None and plan.case != listrule.LEAVE
    if plan is not None and not rule:
        left_objs[ref(e['el'])] = e
    FULL['lists'][ref(e['el'])] = [full(text_of(i)) for i in items[:2]]
    lists.append(
        {
            'obj': ref(e['el']),
            'style': e['style'],
            'page': first_page(e),
            'label': labels.get(first_page(e)),
            'items': len(items),
            'has_labels': any(kids_mapped(i, 'Lbl') for i in items),
            'first_items': [clip(text_of(i), 70) for i in items[:2]],
            **({'flattened_by_rule': True} if rule else {}),
            **({'items_are': what} if (what := listrule.items_are([text_of(i) for i in items])) else {}),
            **caption_of(e),
        }
    )
back_pages = (
    hanreading.backmatter({'source': {'pages': len(PL.pages)}, 'headings': headings, 'heading_candidates': candidates})[
        0
    ]
    or {}
)  # #227: a glossary's or
for l in lists:  # index's entries are a real list, however few of them one tag holds
    if len(back_pages.get(l['page']) or ()) == 1 and not l.get('flattened_by_rule'):
        l['section'] = next(iter(back_pages[l['page']]))
settled = [l for l in lists if l.get('flattened_by_rule')]
settled_objs = {l['obj'] for l in settled}  # #227


def lists_in(e, depth=0):
    return sum((mapped(k['style']) == 'L') + lists_in(k, depth + 1) for k in e['kids']) if depth < 40 else 0


def open_outer(e):  # the list the AI decides about that this list stands in: flattening it flattens this one too. Not
    p = e[
        'par'
    ]  # a one-item list the rule settles or leaves alone: the list inside stays a list, so it is decided by itself
    while p is not None and not (mapped(S(p)) == 'L' and ref(p) not in settled_objs and ref(p) not in left_objs):
        p = info[p.objgen]['par']
    return None if p is None else ref(p)


for l in lists:  # #227: a refused outer list says what flattening it would take with it
    if l['obj'] in left_objs and (inside_ := lists_in(left_objs[l['obj']])):
        l['holds_lists'] = inside_
stands_in = {
    ref(e['el']): o
    for e in elems
    if mapped(e['style']) == 'L' and ref(e['el']) not in settled_objs and (o := open_outer(e))
}
tables = []
SHAPE_ROWS = 14
BREAK_ROWS = 24
text_rows = {}


def rows_of(e):
    out = []
    for k in e['kids']:
        if mapped(k['style']) == 'TR':
            out.append(k)
        elif mapped(k['style']) in ('THead', 'TBody', 'TFoot'):
            out += rows_of(k)
    return out


for e in elems:
    if mapped(e['style']) != 'Table':
        continue
    rows = rows_of(e)
    cols = max((len([c for c in r['kids'] if mapped(c['style']) in ('TD', 'TH')]) for r in rows), default=0)
    ps = sorted({first_page(r) for r in rows if first_page(r)})
    FULL['tables'][ref(e['el'])] = [full(' | '.join(text_of(c) for c in r['kids'])) for r in rows[:2]]
    # #82: each cell's [ColSpan, RowSpan, empty] and what decides whether a row can leave the table, so the review page can
    # run lib/tablegrid.py on a reading before Finish. The same rules as apply.py's (lib/tablecells.py); never in the digest.
    cells_ = [[c['el'] for c in r['kids'] if mapped(c['style']) in ('TD', 'TH')] for r in rows]
    facts_ = [tablecells.row_facts(r['el'], cs, kids, lambda c: info[c.objgen]['page']) for r, cs in zip(rows, cells_)]
    FULL['table_layout'][ref(e['el'])] = {
        'rows': [
            [
                [
                    tablecells.span(c, '/ColSpan'),
                    tablecells.span(c, '/RowSpan'),
                    tablecells.cell_empty(c, lambda x: text_of(info[x.objgen]), kids, lambda k: mapped(S(k))),
                ]
                for c in cs
            ]
            for cs in cells_
        ],
        'caption': any(mapped(k['style']) == 'Caption' for k in e['kids']),
    } | {f'{n}_rows': [i for i, f in enumerate(facts_) if f[n]] for n in ('other', 'link', 'nopage')}

    # the rows that tell a table's shape: top, bottom, and any holding one thing (a title, a group label, a source note)
    def lone(r):
        return sum(1 for c in r['kids'] if text_of(c).strip()) <= 1

    shape = tablegrid.shape_rows(
        len(rows), {i for i, r in enumerate(rows) if lone(r)}, SHAPE_ROWS
    )  # the bottom rows always kept
    # #227: what stands at each page break (column names printed again, a title "continued"), with the rows beside it
    tr_ = text_rows[ref(e['el'])] = [
        [
            tablegrid.Text(
                text_of(c), max(1, tablecells.span(c['el'], '/ColSpan')), mapped(c['style']) == 'TH', first_page(c)
            )
            for c in r['kids']
            if mapped(c['style']) in ('TD', 'TH')
        ]
        for r in rows
    ]
    br_ = tablegrid.breaks(tr_)
    told = sorted({*br_['repeats'], *br_['titles']})
    at_break = {x for i in (*br_['opens'], *told) for x in (i - 1, i, i + 1) if 0 <= x < len(rows)}
    first_ = [i for i in told] + [i for i in sorted(at_break) if i not in told]
    shape = sorted({*shape, *first_[:BREAK_ROWS]})

    def told_of(i):
        spans = [c.colspan for c in tr_[i]] if i in at_break and any(c.colspan > 1 for c in tr_[i]) else None
        return {
            **({'opens_page': br_['opens'][i]} if i in br_['opens'] else {}),
            **({'repeats_row': br_['repeats'][i]} if i in br_['repeats'] else {}),
            **({'continued_title': True} if i in br_['titles'] else {}),
            **({'spans': spans} if spans else {}),
        }

    tables.append(
        {
            'obj': ref(e['el']),
            'page': first_page(e),
            'label': labels.get(first_page(e)),
            'pages': [ps[0], ps[-1]] if ps else None,
            'rows': len(rows),
            'cols': cols,
            'header_cells': sum(1 for r in rows for c in r['kids'] if mapped(c['style']) == 'TH'),
            'first_rows': [clip(' | '.join(text_of(c) for c in r['kids']), 100) for r in rows[:2]],
            'row_shapes': [
                {
                    'row': i,
                    'th': sum(1 for c in rows[i]['kids'] if mapped(c['style']) == 'TH'),
                    'text': clip(' | '.join(text_of(c) for c in rows[i]['kids']), 70),
                    **told_of(i),
                }
                for i in shape
            ],
            **caption_of(e),
        }
    )
for t_, u_ in zip(tables, tables[1:]):  # #227 (Virtual): a table that may carry on the one before it
    own_title = next(
        (x for x in u_['first_rows'][:1] if scantables.CAP.match(x) and not scantables.CONT.search(x)), None
    )
    may = None if own_title else tablegrid.continues(text_rows[t_['obj']], text_rows[u_['obj']])
    if may and may['names'] == 'none':
        u_['may_continue'] = {
            'obj': t_['obj'],
            'column_names': 'not printed again',
        }  # printed again: it stands on its own

# ---- content a screen reader never reaches: marked but not in the tree, or not marked at all
owned = {pm for e in elems for pm in e['mcids']}
repeat_at = set()  # (page, 'top' or 'bottom') of the repeated lines
for r in repeated:
    rs = r.pop('runs')
    r['tagged'] = sum(1 for pm in rs if pm in owned)
    r['orphan'] = len(rs) - r['tagged']
    repeat_at |= {(pm[0], r['position']) for pm in rs}
fig_boxes = collections.defaultdict(list)
for f in figures:
    if f.get('bbox_pt') and f['page']:
        fig_boxes[f['page']].append(f['bbox_pt'])
unowned, unowned_tot = [], collections.Counter()
for pno, p in enumerate(PL.pages, 1):
    runs = collections.defaultdict(list)
    for c in p.chars:
        if c.get('mcid') is not None and (pno, c.get('mcs'), c['mcid']) not in owned:
            runs[('orphan', c['mcid'])].append(c)
        elif c.get('mcid') is None and c.get('tag') != 'Artifact':
            runs[('untagged', round(c['top']))].append(c)
    if not runs:
        continue
    kinds = collections.Counter(k[0] for k in runs)
    bands = collections.Counter()
    infig = 0
    for k, cs in runs.items():
        top = min(c['top'] for c in cs)
        bands[band(pno, top)] += 1
        cx, cy = (cs[0]['x0'] + cs[0]['x1']) / 2, (cs[0]['top'] + cs[0]['bottom']) / 2
        infig += any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in fig_boxes.get(pno, []))
    unowned_tot.update(kinds)

    def band_of(cs):
        return band(pno, min(c['top'] for c in cs))

    runs_listed = [
        {'kind': k[0], 'band': band_of(cs), 'text': clip(GT(cs), 50)}
        for k, cs in sorted(runs.items(), key=lambda kv: min(c['top'] for c in kv[1]))[:6]
    ]
    unowned.append(
        {
            'page': pno,
            'label': labels[pno],
            'orphan_runs': kinds['orphan'],
            'untagged_runs': kinds['untagged'],
            **({'page_figure': True} if any(f['page'] == pno for f in page_figures) else {}),
            'by_band': {b: bands[b] for b in ('top', 'body', 'bottom') if bands[b]},
            'in_figure': infig,
            'runs': runs_listed,
        }
    )

# ---- scan and OCR signals
full_page_imgs = sum(
    1
    for n, p in enumerate(PL.pages, 1)
    if any(vis_part(n, i['x0'], i['top'], i['x1'], i['bottom']) > 0.8 * vis_area(n) for i in p.images)
)
text_quality = {
    'producer_says_ocr': 'Paper Capture' in str(pdf.docinfo.get('/Producer', ''))
    or 'OCR' in str(pdf.docinfo.get('/Producer', '')),
    'pages_with_full_page_image': full_page_imgs,
}

# ---- OCR words that look misread (scanned books only). OCR engines read letters they don't know as look-alikes:
#      ā / ū → "ii" (nibbāna → "nibbiina", rūpa → "riipa"), ṇḍ → "t;l¢". Each distinct word form is cropped once from the
#      page image (the scan the reader sees) onto numbered word sheets; the model reads the printed word from its crop
#      and the executor gives every occurrence that spelling as ActualText. The OCR text itself is never changed.
SHEET_W, SHEET_H, CELL_W = 1200, 900, 600
PAGE_READ_SIDE = 1568  # long side of a page image for an AI reading: the model scales larger images down to this
CJK_READ_SIDE = 2000  # a CJK page's (#119): dense characters need the detail; measured on the CJK test set at 2000
CJK_READ_MIN = 20  # CJK characters a scanned page's OCR text needs before the page is read whole (#119)
ocr_words, ocr_word_sheets = [], []
ocr_places, ocr_place_sheets, ocr_forms_one_reading = (
    [],
    [],
    [],
)  # one place each of the forms that the print may spell in two ways (ocrwords.may_vary)
is_scan = text_quality['producer_says_ocr'] or full_page_imgs > 0.5 * len(pages)
src_sha = hashlib.sha256(open(SRC, 'rb').read()).hexdigest()
intake_ = tablereview.intake_record(SRC, src_sha)
told_by_intake = intake_ or {}
# sent only when some of the text comes from OCR: without that the AI took clean pages with unusual words for badly recognized ones (blind QA #12)
ocr_pages_ = (told_by_intake.get('ocr') or {}).get('pages_with_ocr_text')
if is_scan or ocr_pages_ or told_by_intake.get('ocr_layer_test'):
    counted = (
        None if is_scan or told_by_intake.get('ocr_layer_test') else set(ocr_pages_)
    )  # only these pages' text is OCR's: a typeset book with a scanned cover is no badly read one, and its other pages aren't read here
    worst = []
    for pno, p in enumerate(PL.pages, 1):
        if counted is not None and pno not in counted:
            continue
        toks = re.findall(r'\S+', ''.join(c['text'] if c['text'] != '\n' else ' ' for c in p.chars).replace('  ', ' '))
        ink = sum(1 for c in p.chars if c['text'].strip())
        if ink >= 40 and 20 * sum(1 for c in p.chars if c['text'] == ' ') < ink:
            toks = GT(
                p.chars
            ).split()  # words set apart by gaps, not by space characters: such a page counted as one bad word
        bad = sum(
            1
            for t in toks
            if (len(t) == 1 and t.isalpha() and t not in 'aAI')
            or re.search(r'[A-Za-z][^A-Za-z\s\'’\-.,;:!?)\]”"]+[A-Za-z]', t)
        )
        if toks:
            worst.append((bad, len(toks), pno))
    text_quality.update(
        suspect_tokens_per_1000=round(1000 * sum(b for b, _, _ in worst) / max(1, sum(n for _, n, _ in worst)), 1),
        worst_pages=[p for _, p in sorted(((round(1000 * b / n), p) for b, n, p in worst), reverse=True)[:8]],
    )

# ---- printed tables and running heads on a scan, read from where its OCR words sit (#227; lib/scantables.py, lib/runheads.py).
#      They only tell: nothing is tagged, retyped or hidden because of them. A page whose table is already tagged is left out.
scan_tables, running_heads = [], []
if is_scan:
    page_words = {n: (scantables.page_words(p.chars, p.vis), p.height) for n, p in enumerate(PL.pages, 1)}
    has_table = {n for t in tables if t['pages'] for n in range(t['pages'][0], t['pages'][1] + 1)}
    regions_by_page = []
    for table_page, (words_there, page_height) in page_words.items():
        if table_page in has_table:
            continue
        plumb_page = PL.pages[table_page - 1]
        regions = scantables.find(words_there, plumb_page.width, page_height)
        regions = scantables.says_continued(regions, plumb_page.chars, plumb_page.vis)
        regions_by_page.append((table_page, labels.get(table_page), regions, page_height))
    scan_tables = scantables.book(regions_by_page)
    table_boxes = auditrows.boxes(regions_by_page)
    tops_ = runheads.without_numbers(runheads.top_lines(page_words))
    running_heads = runheads.heads(tops_)
    listed_ = {h['obj'] for h in headings}
    heading_runs = {
        obj: digestrows.printing_runs(e, mc_chars) for e in elems if (obj := ref(e['el'])) in listed_
    }  # compared here only: the digest never holds them
    marks_ = runheads.mark(headings, tops_, heading_runs)
    for h in headings:
        if h['obj'] in marks_:
            h['running_head'] = marks_[h['obj']]
        if h.get('running_head') == 'likely':  # a running head is no table's title
            h.pop(tabletitles.KEY, None)
# page numbers a reader still hears, and on a scan its running heads, whose words OCR draws one by one. Told to the AI, never hidden because of it
page_number_lines = edgelines.page_numbers(edge_lines())
if is_scan:  # the lines intake hid are only earlier uses of a head's words: they are never listed
    repeated, probable_heads = edgelines.book_heads(
        edge_lines(), [(h['page'], h['text'], h.get('running_head')) for h in headings], hidden_lines()
    )
    repeat_at = {(p, r['position']) for r in repeated + probable_heads for a, b in r['pages'] for p in range(a, b + 1)}
    repeat_at |= {(p, r['position']) for r in repeated for p in [*(r.get('unclear') or []), *(r.get('title_on') or [])]}
one_page_heads = samewords.one_page_heads(edge_lines(), headings, repeat_at)
# Note tags that hold nothing (#227): a book can carry a Note tag a reader hears nothing from, while its notes are plain paragraphs
notes_ = [e for e in elems if mapped(e['style']) == 'Note']
empty_notes = [e for e in notes_ if not page_span(e) and not raw_text(e).strip()]
if is_scan:
    forms = collections.OrderedDict()
    # the words that are no suspects by their letters. One is listed only when a place of it opens with a mark like an ʻokina (opening_okina), and
    # that shows later than its first places: each is counted from the start, with and without the mark
    others = collections.OrderedDict()
    for pno, p in enumerate(PL.pages, 1):
        words_here = list(ocrwords.words(p.chars, page_chars))  # split at spaces and at gaps (lib/ocrwords.py)
        for word_no, (word, (core, nth)) in enumerate(zip(words_here, ocrwords.occurrences(words_here))):
            if not core:
                continue
            is_suspect = ocrwords.suspect(core)
            f = (forms if is_suspect else others).setdefault(
                core, {'count': 0, 'pages': [], 'at': None, 'spots': [], 'marked': 0}
            )
            f['count'] += 1
            word_text = ''.join(c['text'] for c in word)
            marked = ocrwords.mark_before(word_text)
            # the mark of a quotation is no ʻokina
            is_okina = marked and not ocrwords.has_closing_quote_ahead(
                word_text, ocrwords.following_on_line(words_here, word_no)
            )
            f['marked'] += is_okina
            if pno not in f['pages']:
                f['pages'].append(pno)
            if not is_suspect and (f['at'] or not is_okina or not ocrwords.opening_okina(word_text)):
                continue
            box = [
                min(c['x0'] for c in word),
                min(c['top'] for c in word),
                max(c['x1'] for c in word),
                max(c['bottom'] for c in word),
            ]
            if f['at'] is None:
                f['at'] = (pno, box)
            if ocrwords.may_vary(core):
                f['spots'].append({'page': pno, 'nth': nth, 'at': ocrwords.corner(word), 'box': box, 'marked': marked})
    ranked = sorted(
        forms.items(), key=lambda kv: -kv[1]['count']
    )  # most frequent first: decide.py leaves the last ones out when not all fit into its request
    by_place, one_reading = ocrwords.forms_by_place([(core, f['count']) for core, f in ranked])
    # after every suspect, so each of those keeps the id a saved answer names it by. `at` is the first place with the mark: the crop shows that one,
    # and its page comes first, since the review page opens the first page of a form
    opened = sorted(((core, f) for core, f in others.items() if f['at']), key=lambda kv: -kv[1]['count'])
    for _core, f in opened:
        shown = f['at'][0]
        f['pages'] = [shown, *(n for n in f['pages'] if n != shown)]
    ranked += opened
    id_of = {core: i for i, (core, _f) in enumerate(ranked, 1)}
    spots = [(core, spot) for core in by_place for spot in forms[core]['spots']]
    for i, (core, spot) in enumerate(
        spots, len(ranked) + 1
    ):  # after the last form, so every form keeps the id a saved answer names it by
        ocr_places.append(
            {
                'id': i,
                'of': id_of[core],
                'text': core,
                'page': spot['page'],
                'nth': spot['nth'],
                'at': spot['at'],
                **({ocrwords.MARK_BEFORE: True} if spot['marked'] else {}),
            }
        )
    ocr_forms_one_reading = [{'text': core, 'count': forms[core]['count']} for core in one_reading]
    from PIL import ImageFont

    os.makedirs(os.path.join(OUT, 'ocr_words'), exist_ok=True)
    crops = {}
    by_pg = collections.defaultdict(list)
    for i, (core, f) in enumerate(ranked, 1):
        by_pg[f['at'][0]].append((i, f['at'][1]))
    for i, (_core, spot) in enumerate(spots, len(ranked) + 1):
        by_pg[spot['page']].append((i, spot['box']))
    for pg, items in sorted(by_pg.items()):  # one page rendered at a time: a 300-page scan never sits in memory
        im = docs[pg - 1].render(scale=3).to_pil().convert('L')
        vx0, vt = PL.pages[pg - 1].vis[
            :2
        ]  # the rendering shows only the visible area (CropBox): shift by its offset, as crop() does
        for i, (x0, t, x1, b) in items:
            x0, t, x1, b = x0 - vx0, t - vt, x1 - vx0, b - vt
            c = im.crop(
                (
                    max(0, int((x0 - 4) * 3)),
                    max(0, int((t - 3) * 3)),
                    min(im.width, int((x1 + 4) * 3)),
                    min(im.height, int((b + 3) * 3)),
                )
            )
            if c.width > CELL_W - 70:
                c = c.resize((CELL_W - 70, max(1, c.height * (CELL_W - 70) // c.width)))
            crops[i] = c
        im.close()
    try:
        font = ImageFont.load_default(size=22)
    except TypeError:
        font = ImageFont.load_default()
    ocr_words += [
        {
            'id': i,
            'text': core,
            'count': f['count'],
            'pages': f['pages'][:3],
            **({ocrwords.MARK_BEFORE: True} if f['marked'] == f['count'] else {}),
        }
        for i, (core, f) in enumerate(ranked, 1)
    ]  # for the answer's check: never sent
    sheet_size = wordsheets.Size(SHEET_W, SHEET_H, CELL_W)
    ocr_word_sheets += wordsheets.draw(crops, [w['id'] for w in ocr_words], OUT, font, sheet_size)
    # sheets of their own: those of the forms stay as they are
    ocr_place_sheets += wordsheets.draw(
        crops, [p['id'] for p in ocr_places], OUT, font, sheet_size, before=len(ocr_word_sheets)
    )

# ---- whole pages for an AI reading (issue #49): scanned pages where most words have Hawaiian shape. Tesseract has no
#      Hawaiian model, so their OCR lost the ʻokina and kahakō; read_pages.py (paid, its own step) sends each image here.
#      Written beside the digest, not into it: the work-order call never sees these pages.
#      PAGE_READS=all lists every scanned page with text (an English book with Hawaiian words on most pages).
page_reads, read_all = [], os.environ.get('PAGE_READS') == 'all'
try:  # #173: the pages intake's CJK stop named, re-OCR'd in a CJK language (intake.json
    _stop = set(
        (
            (
                json.load(open(os.path.join(os.path.dirname(os.path.abspath(SRC)), 'intake.json'))).get('reocr') or {}
            )  # beside
            .get('cjk_stop_pages')
        )
        or []
    )  #   the PDF)
except (OSError, ValueError, AttributeError, TypeError):
    _stop = set()
if is_scan:
    for pno, p in enumerate(PL.pages, 1):
        choice = pagereads.page_choice(ocrwords.words(p.chars, page_chars))
        share, foreign, hawaiian = (
            choice['share'],
            choice['foreign'],
            choice['whole'],
        )  # the letter guard (review 08, H2): not Māori, Tongan …
        cjk_n = sum(
            1 for c in p.chars if c.get('mcid') is not None and cjkocr.CJK.match(c['text'])
        )  # #119: CJK in the OCR text
        if cjk_n >= CJK_READ_MIN or (pno in _stop and cjk_n):
            page_reads.append(
                {
                    'page': pno,
                    'label': labels.get(pno),
                    'kind': 'cjk',
                    'cjk': cjk_n,
                    **({'cjk_stop': True} if pno in _stop else {}),
                }
            )
        elif share is not None and (read_all or hawaiian):
            page_reads.append(
                {
                    'page': pno,
                    'label': labels.get(pno),
                    'kind': 'haw',
                    'share': round(share, 2),
                    'foreign': round(foreign or 0, 3),
                }
            )
        elif choice[
            'passages'
        ]:  # #227: a chant or a few lines of Hawaiian on a page of English: only those words may change (lib/pagereads.py)
            page_reads.append(
                {
                    'page': pno,
                    'label': labels.get(pno),
                    'kind': 'haw',
                    'share': round(share or 0, 2),
                    'foreign': round(foreign or 0, 3),
                    'passages': choice['passages'],
                }
            )
    if page_reads:
        os.makedirs(os.path.join(OUT, 'page_reads'), exist_ok=True)
        for r in page_reads:
            side = CJK_READ_SIDE if r['kind'] == 'cjk' else PAGE_READ_SIDE
            w_, h_ = docs[r['page'] - 1].get_size()
            im = docs[r['page'] - 1].render(scale=side / max(w_, h_)).to_pil().convert('L')
            r['image'] = f'page_reads/page_{r["page"]:04d}.png'
            im.save(os.path.join(OUT, r['image']), optimize=True)
            im.close()
json.dump(
    {
        'rule': f'every scanned page with {pagereads.WORDS_MIN}+ words of {pagereads.LONG}+ letters (PAGE_READS=all)'
        if read_all
        else f'scanned pages where at least {pagereads.SHARE_MIN:.0%} of the words of {pagereads.LONG}+ letters have Hawaiian shape, '
        f'and under {pagereads.FOREIGN_MAX:.0%} of the words use a letter Hawaiian lacks; scanned pages with a passage of running Hawaiian (#227); and scanned pages whose OCR text holds '
        f"{CJK_READ_MIN}+ Chinese, Japanese or Korean characters, or any on a page intake's CJK stop named before a re-OCR in a CJK "
        f'language (kind cjk, #119, #173)',
        'pages': page_reads,
    },
    open(os.path.join(OUT, 'page_reads.json'), 'w'),
    ensure_ascii=False,
    indent=1,
)

# ---- words and passages that may be in another language (#118, language tagging; WCAG 3.1.2): found locally, written
#      beside the digest, never into it (the work-order call doesn't see them). Places are character positions within
#      their marked-content run (lib/langcands.py), so apply.py can find them without reading the text again.
_lc_rules, _lc_note = langcands.rules_from_env(
    grow=os.environ.get('LANG_GROW', 'on').lower() in ('on', '1', 'yes', 'true')
)  # LANG_FINDER_RULES: measurement only (never set by the app); LANG_GROW: titles grown here, once (#136, L4), on by default (Patrick, 2026-11-20); the italics rule on by default (langcands.DEFAULT_RULES, Patrick, 2026-11-21)
if _lc_note:
    print(f'language candidates: read with testing settings ({_lc_note})')
_lc = langcands.book(PL, doc_lang=str(pdf.Root.get('/Lang', '') or ''), pdf=pdf, rules=_lc_rules)
_TEXT.clear()  # the finder sets _join/_soft on the shared characters (lib/langjoin.py), which
#   gaptext reads: text read from here on is worked out again (review 11 L1)
if _lc_note:
    _lc['reading']['note'] = _lc_note
if _lc['reading']['parents'] != 'ok':
    print(
        f"language candidates: the tag tree's parents could not be read ({_lc['reading']['parents']}): no run is joined to another"
    )
json.dump(_lc, open(os.path.join(OUT, 'lang_candidates.json'), 'w', encoding='utf-8'), ensure_ascii=False)

# ---- the same validator before and after: veraPDF on the original (started at the top; verify.py runs it on the result).
#      The full summary goes to verapdf.json for the before/after comparison; the digest gets every failed rule with
#      who fixes it, and decide.py sends the model only the rules it can act on.
vr = vera.finish(VERA)
json.dump(vr, open(os.path.join(OUT, 'verapdf.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
pdfua_check = vera.pdfua_check(vr)
# Tags veraPDF names in a rule the model can fix must be ones the model can see and refer to: a Figure with no alt that
# has no image of its own (a vector drawing, a logo) gets a crop of its whole page; a table one of whose cells the request
# names stands in the request. The marks come from all the tags a rule failed on, not only the 20 the request names.
model_rules_ = [r for r in pdfua_check.get('rules') or [] if r.get('who') == 'model']
failed_on = {r['rule']: set(r.get('objs_all') or r.get('objs') or []) for r in model_rules_}
flagged = set().union(*failed_on.values())
named_ = {o for r in model_rules_ for o in r.get('objs') or []}
for f in figures:
    if f['obj'] in flagged and not f['image'] and f['page'] and not f.get('outside_visible_area'):
        name = f'p{f["page"]:03d}_{f["obj"].split()[0]}_page.png'
        px = crop(f['page'], PL.pages[f['page'] - 1].vis, name)
        if px:
            f.update(image='figures/' + name, image_px=px, image_is_whole_page=True)
blank_figures = blankpics.mark(figures, OUT, SRC, pdf, PL.pages)  # decide.py attaches no image for these
by_ref = {ref(e['el']): e for e in elems}


def desc_refs(e, acc):
    acc.add(ref(e['el']))
    for k in e['kids']:
        desc_refs(k, acc)
    return acc


tables_sent, tables_later = [], []  # past the first 100, a table goes into an additional request (lib/morepasses.py)
for i, t in enumerate(tables):  # veraPDF names cells (TD, TH): tell the model which table they are in
    inside = desc_refs(by_ref[t['obj']], set()) if t['obj'] in by_ref else {t['obj']}
    rs = sorted(r for r, objs in failed_on.items() if inside & objs)
    if rs:
        t['pdfua_rules'] = rs
    (tables_sent if i < 100 or inside & named_ else tables_later).append(t)
# ---- figures drawn at a low resolution (issue #97): for a person to replace by hand. Not on a scan (intake flags scans
#      under 300 dpi) and not for a whole-page crop. In the digest for the report and the review page; decide.py never sends it.
low_resolution = [] if is_scan else lowres.flag(figures, fig_images)

# every likely line, heading and list that needs a decision (#227): decide.py leaves some out only when they don't fit into its request (lib/digestfit.py)
lists_sent = [
    {**l, 'inside': stands_in[l['obj']]} if l['obj'] in stands_in else l for l in lists if l['obj'] not in settled_objs
]


def own_bookmarks():  # #227: the PDF's own nesting of parts, chapters and sections
    out = []
    for b in docs.get_toc(max_depth=6):
        title = re.sub(r'\s+', ' ', (b.get_title() or '').replace('\x00', '')).strip()
        to = b.get_dest()
        pg = to.get_index() if to else None
        if title:
            out.append((b.level + 1, title, None if pg is None else pg + 1))
    return out


bookmarks_sent, bookmarks_all = digestcover.bookmarks(own_bookmarks())


# #227: headings printed in the body text's own size (lib/plainheads.py). They join the list here, after the 200 are chosen, so they take no other line's place
def label_lines():
    listed = {x['obj'] for x in headings + every_candidate}
    for e in elems:
        o, t = ref(e['el']), text_of(e).strip()
        if mapped(e['style']) != 'P' and o not in listed or not oddlines.LABEL.match(plainheads.apart(t)[1]):
            continue
        p = first_page(e) or 1
        cs = printed_on(e, p)
        if not cs:
            continue
        x0, y0, x1, y1 = (
            min(c['x0'] for c in cs),
            min(c['top'] for c in cs),
            max(c['x1'] for c in cs),
            max(c['bottom'] for c in cs),
        )
        after = siblings(e)[1]
        yield {
            'obj': o,
            'page': p,
            'text': t,
            'printed': [' '.join(GT(r).split()) for r in headgroups.rows(cs)],
            'y': y0 - PL.pages[p - 1].vis[1],
            'listed': o in listed,
            'contents': p in contents_pages,
            'edge': o in edge_left or o not in listed and band(p, y0) != 'body',
            'inside': within(e, ('Table', 'L', 'TOC', 'Figure'))
            or any(b[0] <= (x0 + x1) / 2 <= b[2] and b[1] <= (y0 + y1) / 2 <= b[3] for b in picture_areas(p)),
            'next': None if after is None else (mapped(after['style']), text_of(after).strip()[:80]),
        }


plain_ = {
    **dict.fromkeys(plainheads.grouped(look_alikes), 'capitals'),
    **dict.fromkeys(plainheads.labels(list(label_lines())), 'label'),
}
for c in every_candidate:
    plain_.pop(c['obj'], None)  # it has its place in the list, or its reason for being left out
if plain_:
    place_ = {ref(e['el']): i for i, e in enumerate(elems)}
    more_ = []
    for e in elems:
        if (o := ref(e['el'])) not in plain_:
            continue
        size, bold = font_of(e)
        FULL['elements'][o] = full(text_of(e).strip())
        more_.append(
            {
                'obj': o,
                'style': e['style'],
                'page': first_page(e),
                'label': labels.get(first_page(e)),
                'text': clip(text_of(e).strip(), 90),
                'size': size,
                'bold': bold,
                **printedlook.look(chars_of(e), text_of(e)),
                **table_title(e, text_of(e).strip(), size),
                'plain': plain_[o],
            }
        )
    candidates, every_candidate = (
        sorted(xs + more_, key=lambda c: (c['page'] or 0, place_[c['obj']])) for xs in (candidates, every_candidate)
    )


def lone_lines() -> Iterator[dict]:
    """The same for a line with the words of a heading elsewhere: alone on its line, in a paragraph of its own, where text stands."""
    listed = {x['obj'] for x in headings + every_candidate}
    heads = {samewords.words(h['text']) for h in samewords.anchors(headings)}
    running = samewords.places(one_page_heads)
    for e in elems:
        o, said = ref(e['el']), samewords.words(text_of(e))
        if mapped(e['style']) != 'P' or o in listed or said not in heads or not said:
            continue
        p = first_page(e) or 1
        cs = printed_on(e, p)
        if (
            not cs
            or (p, said) in running
            or p in contents_pages
            or back_pages.get(p)
            or band(p, min(c['top'] for c in cs)) != 'body'
        ):
            continue
        if (
            within(e, ('Table', 'L', 'TOC', 'Figure', 'Caption', 'Note', 'Index', 'BibEntry'))
            or len(headgroups.rows(cs)) > 1
        ):
            continue
        spot = on_the_page(e, p, cs)
        if not any(
            v is not None and v < 2 * BODY for v in (spot['left'], spot['right'])
        ):  # another column stands further off
            yield {'obj': o, 'page': p, 'text': text_of(e)}


def beside(i: int, step: int) -> str:
    """The text of the nearest tag with words of its own before (step -1) or after (1) the tag number i, on its page."""
    page, i = first_page(elems[i]), i + step
    while 0 <= i < len(elems):
        if elems[i]['mcids'] and (said := text_of(elems[i]).strip()):
            return said if first_page(elems[i]) == page else ''
        i += step
    return ''


same_ = samewords.same_as_heading(lone_lines(), headings)
if same_:
    place_ = {ref(e['el']): i for i, e in enumerate(elems)}
    more_ = []
    for i, e in enumerate(elems):
        o = ref(e['el'])
        if o not in same_:
            continue
        size, bold = font_of(e)
        FULL['elements'][o] = full(text_of(e).strip())
        more_.append(
            {
                'obj': o,
                'style': e['style'],
                'page': first_page(e),
                'label': labels.get(first_page(e)),
                'text': clip(text_of(e).strip(), 90),
                'size': size,
                'bold': bold,
                **printedlook.look(chars_of(e), text_of(e)),
                'same_as_heading': True,
                'same_as': same_[o],
                **samewords.neighbors(beside(i, -1), beside(i, 1)),
            }
        )
    candidates, every_candidate = (
        sorted(xs + more_, key=lambda c: (c['page'] or 0, place_[c['obj']])) for xs in (candidates, every_candidate)
    )
left_out = {
    k: n
    for k, n in (
        ('heading_candidates', digestcover.note(every_candidate, candidates)),
        ('tables', digestcover.note(tables, tables_sent)),
    )
    if n
}
shown_lines = {c['obj'] for c in candidates}
lines_left = [c for c in every_candidate if c['obj'] not in shown_lines]
why_left = {**not_likely, **edge_left}
not_shown = {
    'settled_lists': [l['obj'] for l in settled],
    'heading_candidates': [c['obj'] for c in lines_left],
}  # so lib/workorder_check.py knows an older answer's objects
not_shown = {k: v for k, v in not_shown.items() if v}
if lines_left:
    left_out['heading_candidates']['unlikely'] = dict(
        collections.Counter(why_left[c['obj']] for c in lines_left).most_common()
    )
if edge_left:
    left_out['heading_candidates']['at_page_edge'] = len(edge_left)
if not_likely:
    FULL['heading_candidates_unlikely_shown'] = [
        {'obj': c['obj'], 'page': c['page'], 'why': not_likely[c['obj']]} for c in candidates if c['obj'] in not_likely
    ]

af = pdf.Root.get('/AcroForm')
with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
    xmp_title = meta.get('dc:title')
digest = {
    'schema': 'digest/0.2',
    'source': {
        'file': os.path.basename(SRC),
        'sha256': src_sha,
        'pages': len(pages),
        'creator': str(pdf.docinfo.get('/Creator', '')),
        'producer': str(pdf.docinfo.get('/Producer', '')),
        **(
            {'original_producer': made}
            if (made := (told_by_intake.get('original') or {}).get('producer'))
            and made != str(pdf.docinfo.get('/Producer', ''))
            else {}
        ),
    },  # intake's own OCR pass writes its name over the original's
    'document': {
        'title': str(pdf.docinfo.get('/Title', '')),
        'xmp_title': str(xmp_title) if xmp_title else None,
        'lang': str(pdf.Root.get('/Lang', '')),
        'display_doc_title': bool(pdf.Root.ViewerPreferences.get('/DisplayDocTitle'))
        if '/ViewerPreferences' in pdf.Root
        else False,
        'acroform': None if af is None else {'fields': len(af.get('/Fields') or [])},
        'marked': bool(pdf.Root.get('/MarkInfo', {}).get('/Marked', False)) if '/MarkInfo' in pdf.Root else False,
        'has_document_root': any(e['par'] is None and mapped(e['style']) == 'Document' for e in elems),
        'encrypted': pdf.is_encrypted,
        'pdfua_claimed': 'pdfuaid' in str(pdf.Root.get('/Metadata').read_bytes()[:20000])
        if '/Metadata' in pdf.Root
        else False,
    },
    'tree': {
        'elements': len(elems),
        'root_children': dict(collections.Counter(e['style'] for e in elems if e['par'] is None)),
        'rolemap': RM,
    },
    'reading_order_format': 'containers in the order a screen reader meets them: style, PDF page span, depth, first text',
    'reading_order': reading_order,
    'styles': styles,
    'elements': rare,
    'body_font_size': BODY,
    **({'left_out_format': digestfit.left_out_words(left_out), 'left_out': left_out} if left_out else {}),
    **(
        {
            'bookmarks_format': digestcover.bookmarks_format(len(bookmarks_sent), bookmarks_all),
            'bookmarks': [[v, clip(t, 80), p] for v, t, p in bookmarks_sent],
        }
        if bookmarks_sent
        else {}
    ),
    **(
        {
            'headings_format': 'every element tagged as a heading now'
            + printedlook.FORMAT
            + (tabletitles.FORMAT if any(tabletitles.KEY in h for h in headings) else '')
        }
        if headings
        else {}
    ),
    'headings': headings,
    **(
        {'heading_siblings': heading_siblings} if heading_siblings else {}
    ),  # local only: which headings `merges` reaches (lib/headcover.py)
    **(
        {
            'running_heads_format': 'scanned book: whole lines that come back at the top of nearby pages, their own page numbers left out. A heading marked '
            'running_head "likely" is such a line, not a heading of the text; "unclear" may be the real heading that the running '
            'head repeats. Nothing was changed because of the marks: decide each one from its page, its size and its neighbors',
            'running_heads': running_heads,
        }
        if running_heads
        else {}
    ),
    'heading_candidates_format': 'body-tagged lines whose size or weight looks like a heading'
    + (printedlook.FORMAT if candidates else '')
    + (tabletitles.FORMAT if any(tabletitles.KEY in c for c in candidates) else '')
    + (topheads.FORMAT if any('edge' in c for c in candidates) else '')
    + (plainheads.FORMAT if plain_ else '')
    + (samewords.SAME_FORMAT if same_ else ''),
    'heading_candidates': candidates,
    'lists_format': (
        f"the lists that need a decision. {len(settled)} more lists of one item whose label is not a list marker (a paragraph's first "
        'word or a year taken for a label) are not shown: the executor makes the text of each a paragraph by itself, and a list inside one stays a list, shown here if it needs a decision'
        if settled
        else "a list marked flattened_by_rule has one item whose label is not a list marker (a paragraph's first word or a year "
        'taken for a label): the executor turns it into one paragraph by itself, so do not list it under flatten. To keep one '
        'as a real list, add {"obj": "…", "why": "…"} to "keep_lists"'
    )
    + (digestfit.INSIDE if stands_in else ''),
    **(
        {
            'lists_facts_format': 'seen in the list\'s own words, nothing was changed because of it. items_are: "rows of numbers" = likely the rows of a printed table; '
            '"each opens with a year" = likely one author\'s works in a bibliography, or a chronology, the year taken for a list number; '
            '"captions" = captions tagged as a list. section: the glossary, index or bibliography the page belongs to by its heading. '
            'Entries of a glossary or an index are a real list, also when one list holds only two of them. holds_lists: how many lists stand '
            'inside this one-item list. They are decided by themselves; flattening this one flattens them with it'
        }
        if any(l.get('items_are') or l.get('section') or l.get('holds_lists') for l in lists_sent)
        else {}
    ),
    'lists': lists_sent,
    **(
        {'not_shown_objects': not_shown} if any(not_shown.values()) else {}
    ),  # local only, like low_resolution: never sent (decide.py)
    **(
        {'not_shown_lines': [{**c, 'unlikely': why_left[c['obj']]} for c in lines_left]} if lines_left else {}
    ),  # local only too: the page and
    # text of a line an older answer names, and why it was left out
    **(
        {
            'empty_notes_format': 'Note tags that hold no text and no content: a screen reader gets nothing from them. The printed notes, if any, are '
            "tagged some other way, so the book's notes are not done because Note tags exist",
            'empty_notes': {
                'count': len(empty_notes),
                'note_tags': len(notes_),
                'styles': sorted({e['style'] for e in empty_notes}),
                'pages': sorted({p for e in empty_notes if (p := first_page(e))})[:20],
            },
        }
        if empty_notes
        else {}
    ),
    'tables': tables_sent,
    **(
        {'tables_not_shown': tables_later} if tables_later else {}
    ),  # local too: decide.py sends them in additional requests (lib/morepasses.py)
    **(
        {
            'scan_tables_format': 'scanned book: pages whose OCR words stand in rows and columns, and that have no Table tag. kind table = likely a printed '
            'table, unclear = tabular in part; why = what was seen; continues = what it may carry on. Read from positions only: rows, '
            'columns and headers are not known. The report lists every one for a person by itself, so do not defer them one by one',
            'scan_tables': scan_tables,
        }
        if scan_tables
        else {}
    ),
    'figures': figures,
    **(
        {'captions_format': captions.FORMAT}
        if any(
            'later_caption' in f or (f.get('next') or {}).get('cut') or (f.get('next') or {}).get('captions')
            for f in figures
        )
        else {}
    ),
    **(
        {
            'kept_page_scans_format': 'figures marked kept_by_picture_test are whole-page scans that intake kept because the image holds more than '
            'text (a plate, a map, a photo page): ink_outside_text is the share of the page inked outside the OCR text. '
            "Describe the picture; never copy the page's printed text into the alt text"
            + (
                '. text_unusable: kept for another reason. The page is printed sideways or upside down, or its text may be in pieces, so the picture '
                'may be its only usable copy. Do not mark it as decoration: say what the page shows (what a table or chart is about), or defer it to a person'
                if any((f.get('kept_by_picture_test') or {}).get('text_unusable') for f in figures)
                else ''
            )
        }
        if any(f.get('kept_by_picture_test') for f in figures)
        else {}
    ),  # #227
    **(
        {
            'photographs_format': 'a page scan that holds separate photographs: how many were found, where each stands, in reading order, and other_areas = '
            'printed areas that are not photographs or could not be told. The page is one Figure, so its one alt text must describe every '
            'photograph, in that order. Name a photograph from a caption only when the page shows which one the caption belongs to'
        }
        if any(f.get('photographs') for f in figures)
        else {}
    ),
    **(
        {
            'looks_like_text_format': 'a page scan marked looks_like_text has almost no ink outside its lines of text, so it is probably a page of text and not '
            'a picture. Look at it and decide; nothing was hidden because of the mark'
        }
        if any(f.get('looks_like_text') for f in figures)
        else {}
    ),
    **({'glyph_in_text_format': glyphtext.FORMAT_NOTE} if any(f.get('glyph_in_text') for f in figures) else {}),
    'page_figures_format': 'pages with no tags at all that hold a drawing (map, plate, cover); the executor wraps each whole page in one Figure. Its letters are labels, not body text. Write page_figures alt text from the page image.',
    'page_figures': page_figures,
    'unowned_content_format': 'per page: counts of orphan runs (marked, no tag owns them) and untagged runs (not marked), by band; runs inside figures; up to 6 runs, top to bottom, EACH ITEM ONE SEPARATE RUN',
    'unowned_content_totals': dict(unowned_tot),
    'unowned_content': unowned,
    'text_quality': text_quality,
    'ocr_words_format': 'scanned books only: distinct OCR word forms that look misread (ii for ā/ū, stray ; ¢ £ inside a word), most frequent first; '
    'each is cropped from the scan on a word sheet (ocr_word_sheets), labelled with its id. count = occurrences; pages = first PDF pages',
    'ocr_words': ocr_words,
    'ocr_word_sheets': ocr_word_sheets,
    'ocr_words_not_sent': 0,
    **(
        {'ocr_places': ocr_places, 'ocr_place_sheets': ocr_place_sheets} if ocr_places else {}
    ),  # decide.py puts these after the forms in its request
    **(
        {'ocr_forms_one_reading': ocr_forms_one_reading} if ocr_forms_one_reading else {}
    ),  # local only: the forms with more places than the cap
    'pdfua_check_format': 'veraPDF (WCAG 2.2 machine profile, which includes the PDF/UA-1 rules) on this file: failed_rules counts '
    'only the rules in rules (rules a work-order decision can fix); other_failed_rules notes any other failing '
    'rules fixed by the pipeline or reported after the run (do not defer them). Each entry in rules gives what it '
    'checks, failed checks, up to 5 examples (obj, tag type, PDF page), key (the work-order key that fixes it) '
    'and objs (the tags it failed on, up to 20). A figure in objs with image_is_whole_page has no image of its '
    'own: its crop is the whole page; find the drawing on it',
    'pdfua_check': pdfua_check,
    **(
        {'page_number_lines_format': edgelines.NUMBERS_FORMAT, 'page_number_lines': page_number_lines}
        if page_number_lines
        else {}
    ),
    **({'repeated_lines_format': edgelines.HEADS_FORMAT} if is_scan and repeated else {}),
    'repeated_lines': sorted(repeated, key=lambda r: -r['count']) + one_page_heads,
    **({'one_page_format': samewords.ONE_PAGE_FORMAT} if any(x.get('one_page') for x in one_page_heads) else {}),
    **(
        {'probable_running_heads_format': edgelines.PROBABLE_FORMAT, 'probable_running_heads': probable_heads}
        if is_scan and probable_heads
        else {}
    ),
    'page_map_format': 'page|printed label|first tagged line',
    'page_map': page_map,
    **colorder.for_digest(told_by_intake.get('column_order'), readorder.in_order(jump_seq, jump_apart)[0]),  # #227
    'front_matter': front,
    # only when a figure is flagged: a PDF with none keeps the digest it had before #97, so its older runs still pin (review/sessions.py)
    **(
        {
            'low_resolution_rule': f'figures whose images are drawn below {lowres.LOW_PPI} ppi (stored pixels over drawn inches); '
            'scanned PDFs and whole-page figures left out. Never sent to the AI',
            'low_resolution': low_resolution,
        }
        if low_resolution
        else {}
    ),
    'cjk_runs': dict(cjk),
    'cjk_han_only_examples': cjk_ex,
    'links': {
        'annotations': sum(link_pages.values()),
        'per_page_top': [[p, n] for p, n in sorted(link_pages.items(), key=lambda x: -x[1])[:15]],
    },
}
json.dump(digest, open(os.path.join(OUT, 'digest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
kp_ = sorted(
    {f['page'] for f in figures if f.get('kept_by_picture_test')}
)  # review 09 M-B: the kept page scans' OCR text, for the
if kp_:
    FULL['kept_page_text'] = {
        str(p_): ''.join(c['text'] for c in page_chars(p_)) for p_ in kp_
    }  #   review page's alt-text check
json.dump(
    FULL, open(os.path.join(OUT, 'fulltext.json'), 'w', encoding='utf-8'), ensure_ascii=False
)  # local only, never sent
repeatwords.keep_record(
    OUT, {} if is_scan else rep, set() if is_scan else body_words
)  # a scan's repeated lines come from elsewhere
# what a person may decide beside the page (#227): tables read from where a scan's words stand, page scans that look like plain text. Local files of
# their own, never in the digest: the AI doesn't see them, and nothing is tagged or hidden without that person's decision
# the page pictures that may be pages of tables and forms are among them (lib/textclumps.py)
ask_text = textpages.to_reach(figures)
offered, offered_text = {}, {}
if scan_tables:
    offered = auditrows.with_ids(scan_tables, table_boxes, tablereview.offers(SRC, digest, intake_, OUT, PL))
    with open(os.path.join(OUT, tablereview.FILE), 'w', encoding='utf-8') as f:
        json.dump(offered, f, ensure_ascii=False, indent=1)
if ask_text:
    told_ = collections.defaultdict(set)
    for e in elems:
        if mapped(e['style']) != 'Figure':
            for p_, sk_, m_ in e['mcids']:
                told_[p_].add((sk_ or 0, m_))
    offered_text = textpages.offers(
        figures,
        {
            f['page']: textpages.reached(
                scantables.page_words(PL.pages[f['page'] - 1].chars, PL.pages[f['page'] - 1].vis), told_[f['page']]
            )
            for f in ask_text
        },
        intake_,
        OUT,
        digest['source']['sha256'],
        PL.pages,
    )
print(
    f'digest: {len(styles)} styles · {len(headings)} headings + {len(candidates)} candidates · {len(lists)} lists · {len(tables)} tables · '
    f'unowned {dict(unowned_tot)} · {len(rare)} other listed · {len(figures)} figures ({sum(1 for f in figures if f["image"])} crops) · '
    f'{len(page_figures)} page figures · '
    + (f'{len(offered["offers"])} of {len(scan_tables)} scanned tables offered for approval · ' if offered else '')
    + (f'{len(offered_text["offers"])} page pictures offered as text · ' if offered_text else '')
    + (f'{len(low_resolution)} figures below {lowres.LOW_PPI} ppi · ' if low_resolution else '')
    + (f'{blank_figures} blank pictures · ' if blank_figures else '')
    + (f'{len(ocr_words)} suspect OCR words on {len(ocr_word_sheets)} sheets · ' if ocr_words else '')
    + (f'{len(ocr_places)} places of them read one by one · ' if ocr_places else '')
    + f'{len(repeated)} repeated lines · {len(page_map)} pages · {os.path.getsize(os.path.join(OUT, "digest.json")) // 1024} KB'
)
print(vera.line(vr) + ' (verapdf.json)')
if vr.get('compliant'):
    print('  this file already passes veraPDF: a light review may be all it needs (PAC still checks more)')
