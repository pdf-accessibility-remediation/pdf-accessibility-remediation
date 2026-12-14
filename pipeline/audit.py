"""audit.py: step 1 of the API pipeline. Deterministic; no model calls.

    python audit.py ORIGINAL.pdf OUT_DIR

Reads the original PDF and writes the compact view Claude decides from:

    OUT_DIR/digest.json         document facts, tag styles, rare elements, figures, page map
    OUT_DIR/figures/*.png       one crop per figure, long side at most 800 px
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
import sys, os, re, json, hashlib, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import vera
from lib import plumb_fix, listrule, gaptext, support, plpages, readorder, scripts, ocrwords, tablegrid, pagereads, langcands, cjkocr, keptscans, lowres, tagfix, tablecells, glyphtext  # plumb_fix first: it patches pdfplumber
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)
from lib import pagefig  # #223 A2: the one test of whether a page with no tags is a drawing
import pikepdf, pdfplumber, pypdfium2 as pdfium

SRC, OUT = sys.argv[1], sys.argv[2]
RARE = 30            # styles with at most this many elements are listed one by one

pdf = support.open_or_stop(SRC, 'audit')        # locked (3), unreadable (1), PDF 2.0 / namespaced tags (3): runs with INTAKE=off
os.makedirs(os.path.join(OUT, 'figures'), exist_ok=True)   # after the checks: a stopped book leaves no audit behind
pages = list(pdf.pages); pidx = {p.obj.objgen: i + 1 for i, p in enumerate(pages)}
labels = {i + 1: str(p.label) for i, p in enumerate(pages)}
st = pdf.Root.get('/StructTreeRoot')
if st is None: sys.exit('untagged PDF: this pipeline repairs an existing tag tree; run a tagging step first')
VERA = vera.start(SRC)                          # runs alongside the audit; collected at the end
RM = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (st.get('/RoleMap') or {}).items()}
PL = plpages.Pages(SRC)                         # what the audit needs from each page (lib/plpages.py)
def page_chars(pg): return PL.pages[pg - 1].chars
def band(pno, top):
    """'top', 'bottom' or 'body' for a line starting at top (reader coordinates): measured from the visible page area
    (CropBox), whose top and bottom edges are where running heads and page numbers sit."""
    vx0, vt, vx1, vb = PL.pages[pno - 1].vis; t = top - vt
    return 'top' if t < 70 else 'bottom' if t > (vb - vt) - 60 else 'body'
def vis_area(pno):
    vx0, vt, vx1, vb = PL.pages[pno - 1].vis; return max(vx1 - vx0, 0) * max(vb - vt, 0)
def vis_part(pno, x0, t, x1, b):
    """Area of a box (reader coordinates) that lies inside the visible page area."""
    vx0, vt, vx1, vb = PL.pages[pno - 1].vis
    return max(min(x1, vx1) - max(x0, vx0), 0) * max(min(b, vb) - max(t, vt), 0)
ref = lambda n: f'{n.objgen[0]} {n.objgen[1]}'
def kids(n):
    k = n.get('/K'); return [] if k is None else (list(k) if isinstance(k, pikepdf.Array) else [k])
def is_elem(k): return isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) not in ('/MCR', '/OBJR')
def S(n): return str(n.get('/S', '')).lstrip('/')
def mapped(s):
    seen = set()
    while s in RM and s not in seen: seen.add(s); s = RM[s]
    return s
def clip(t, n): t = re.sub(r'\s+', ' ', t).strip(); return t if len(t) <= n else t[:n - 1] + '…'
# the whole texts the digest shortens, for review.md / review.html only: written to fulltext.json, never sent to the model
FULL = {'elements': {}, 'lists': {}, 'tables': {}, 'table_layout': {}, 'reading_order': []}
def full(t): return re.sub(r'\s+', ' ', t).strip()

# ---- characters by (page, mcid)
mc_chars = collections.defaultdict(list)
for pno, p in enumerate(PL.pages, 1):
    for c in p.chars:
        if c.get('mcid') is not None: mc_chars[(pno, c.get('mcs'), c['mcid'])].append(c)   # #166: by stream (lib/plumb_fix `mcs`)
def GT(cs): return gaptext.gap_text(cs, page_chars)
def mc_text(pg, sk, m): return GT(mc_chars.get((pg, sk, m), []))  # what a reader hears (spaces from gaps)

# ---- walk the tree once
elems = []                 # dicts in reading order
info = {}                  # objgen -> dict
stack = [(k, None, None, 0) for k in reversed(kids(st))]
while stack:
    n, par, pg, depth = stack.pop()
    if not is_elem(n): continue
    pg = pidx[n.Pg.objgen] if '/Pg' in n else pg
    ms = []
    for k in kids(n):
        if isinstance(k, int): ms.append((pg, None, k))      # each run (page, stream, MCID): the stream None for the page's
        elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR':      #   content, the form's object number (#166)
            ms.append((pidx[k.Pg.objgen] if '/Pg' in k else pg, k.Stm.objgen[0] if isinstance(k.get('/Stm'), pikepdf.Stream) else None, int(k.MCID)))
    e = {'el': n, 'par': par, 'style': S(n), 'page': pg, 'mcids': ms, 'depth': depth, 'kids': []}
    elems.append(e); info[n.objgen] = e
    if par is not None: info[par.objgen]['kids'].append(e)
    for k in reversed(kids(n)): stack.append((k, n, pg, depth + 1))
def _chars(e, depth=0):
    out = [c for r in e['mcids'] for c in mc_chars.get(r, [])]
    if depth < 40:
        for k in e['kids']: out += _chars(k, depth + 1)
    return out
def raw_text(e, depth=0):
    """The characters as stored (no spaces where the file has none): used where the audit decides by length."""
    if depth > 40: return ''
    return ''.join(c['text'] for r in e['mcids'] for c in mc_chars.get(r, [])) + ''.join(raw_text(k, depth + 1) for k in e['kids'])
_TEXT = {}                                      # #220 (Decision 7b): one text per element; the tree, its runs and their
def text_of(e):                                 # characters are fixed once read, and the element is kept with its text,
    h = _TEXT.get(id(e))                        # so its id stays its own
    if h is None: h = _TEXT[id(e)] = (e, GT(_chars(e)))
    return h[1]                                 # what the digest shows: spaces from gaps (gaptext.py)
def first_page(e):
    if e['mcids']: return min(r[0] for r in e['mcids'])
    ps = [first_page(k) for k in e['kids']]; ps = [p for p in ps if p]
    return min(ps) if ps else e['page']
_ROOT = {}
def siblings(e):
    par = e['par']
    if par is None and 'root' not in _ROOT: _ROOT['root'] = [x for x in elems if x['par'] is None]   # #167: once, not per heading
    sib = info[par.objgen]['kids'] if par is not None else _ROOT['root']
    i = next(i for i, x in enumerate(sib) if x is e)
    return (sib[i - 1] if i > 0 else None), (sib[i + 1] if i + 1 < len(sib) else None)
def brief(e): return None if e is None else {'style': e['style'], 'text': clip(text_of(e), 80)}

# ---- styles
by_style = collections.OrderedDict()
for e in elems: by_style.setdefault(e['style'], []).append(e)
styles = []
for s, es in by_style.items():
    pgs = [first_page(e) for e in es if first_page(e)]
    samples = [clip(text_of(e), 90) for e in es[:40] if text_of(e).strip()][:3]
    styles.append({'style': s, 'maps_to': mapped(s), 'count': len(es), 'pages': [min(pgs), max(pgs)] if pgs else None,
                   'samples': samples})

# ---- rare elements, listed one by one (headings, labels, title page, lists, captions …)
SKIP = {'Document', 'Story', 'Sect', 'Art', 'Part', 'Link', 'Index', 'Reference', 'Note', 'Span', 'Figure'}
rare = []
for s, es in by_style.items():
    if len(es) > RARE or s in SKIP or mapped(s) in ('Span', 'Link'): continue
    avg = sum(len(raw_text(e)) for e in es) / max(1, len(es))
    if re.fullmatch(r'H[1-6]?', mapped(s)): continue                         # listed under headings
    if mapped(s) in ('L', 'LI', 'LBody', 'Lbl', 'Table', 'TR', 'TD', 'TH', 'THead', 'TBody', 'TFoot'): continue   # under lists / tables
    if avg > 110: continue                                                    # long body paragraphs: samples are enough
    for e in es:
        _, nxt = siblings(e)
        FULL['elements'][ref(e['el'])] = full(text_of(e))
        rare.append({'obj': ref(e['el']), 'style': s, 'page': first_page(e), 'label': labels.get(first_page(e)),
                     'text': clip(text_of(e), 110), 'next': None if nxt is None else f'{nxt["style"]}: {clip(text_of(nxt), 50)}'})

# ---- reading order of the big containers, as the tree has them
def page_span(e, acc=None):
    acc = set() if acc is None else acc
    acc.update(r[0] for r in e['mcids'] if r[0])
    for k in e['kids']: page_span(k, acc)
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
def own_runs(e, acc, d=0):
    acc.extend(e['mcids'])
    if d < 40:
        for k in e['kids']: own_runs(k, acc, d + 1)
    return acc
def container_above(e):
    p = e['par']
    while p is not None and not readorder.is_container(S(p), mapped(S(p))): p = info[p.objgen]['par']
    return p
# the page check verify.py makes after the changes (1.3.2, lib/readorder.py), on the original: tagged text runs in
# tag-tree order, the runs inside notes, figures and captions left out
jump_seq, stk = collections.defaultdict(list), [(k, None, False) for k in reversed(kids(st))]
while stk:
    n, pg, out_of_flow = stk.pop()
    if isinstance(n, int) or (isinstance(n, pikepdf.Dictionary) and str(n.get('/Type')) == '/MCR'):     # form runs too (#166)
        p, sk, m = (pg, None, n) if isinstance(n, int) else (pidx[n.Pg.objgen] if '/Pg' in n else pg,
                                                            n.Stm.objgen[0] if isinstance(n.get('/Stm'), pikepdf.Stream) else None, int(n.MCID))
        cs = mc_chars.get((p, sk, m))
        if not out_of_flow and cs and ''.join(c['text'] for c in cs).strip(): jump_seq[p].append((cs[0]['top'], cs[0]['x0'], cs[0]['size']))
        continue
    if not is_elem(n): continue
    pg = pidx[n.Pg.objgen] if '/Pg' in n else pg
    flow = out_of_flow or mapped(S(n)) in readorder.PLACED_ELSEWHERE
    for k in reversed(kids(n)): stk.append((k, pg, flow))
FULL['page_jumps'] = readorder.page_jumps(jump_seq)
for e in elems:
    if not readorder.is_container(e['style'], mapped(e['style'])): continue
    ps = page_span(e); par = container_above(e); top = e['par'] is None or mapped(S(e['par'])) == 'Document'
    FULL['reading_order'].append({
        'id': ref(e['el']), 'parent': ref(par) if par is not None else None, 'style': e['style'],
        'first': min(ps) if ps else None, 'last': max(ps) if ps else None, 'depth': e['depth'],
        'text': clip(next((text_of(k) for k in e['kids'] if text_of(k).strip()), ''), 80),
        'skip': readorder.skip(mapped(e['style']), [mapped(k['style']) for k in e['kids']]),
        'group': e['style'] in readorder.GROUPING or mapped(e['style']) in readorder.GROUPING,
        'under': ref(e['par']) if e['par'] is not None and top is False else None, 'top': top,
        'firsts': [min(x) for k in e['kids'] if (x := page_span(k))],
        'kid_styles': sorted({k['style'] for k in e['kids']}),   # the review page: a container of captions only is tied to its figure
        # a small one-page container's runs, so the review page can tell which of the AI's text rules would hide it
        **({'runs': [mc_text(*r) for r in rs]} if ps and len(ps) == 1 and len(rs := own_runs(e, [])) <= 100 else {})})

# ---- figures, with crops
docs = pdfium.PdfDocument(SRC); renders = {}
def crop(pg, box, name):
    """Crop box (reader coordinates, measured from the full sheet) out of the rendering, which shows only the visible
    area (CropBox): the box is shifted by the visible area's offset and clipped to it. None when nothing of it is visible."""
    if pg not in renders: renders[pg] = docs[pg - 1].render(scale=2).to_pil()
    im = renders[pg]; vx0, vt, vx1, vb = PL.pages[pg - 1].vis
    x0, t, x1, b = max(box[0], vx0), max(box[1], vt), min(box[2], vx1), min(box[3], vb)
    if x1 <= x0 or b <= t: return None
    x0, t, x1, b = [v * 2 for v in (x0 - vx0, t - vt, x1 - vx0, b - vt)]
    c = im.crop((max(0, x0 - 4), max(0, t - 4), min(im.width, x1 + 4), min(im.height, b + 4)))
    if max(c.size) > 800: c.thumbnail((800, 800))
    c.convert('RGB').save(os.path.join(OUT, 'figures', name)); return c.size
KEPT = keptscans.from_intake(SRC)                 # page scans intake kept as figures: {page: {ink_outside_text, reason?}}
figures = []; fig_images = {}       # obj -> the figure's own images, for lib/lowres.py (kept out of the digest's figures)
for e in elems:
    if mapped(e['style']) != 'Figure': continue
    pg = first_page(e); box = None
    if pg:
        ids = {(r[1], r[2]) for r in e['mcids'] if r[0] == pg}
        ims = [i for i in PL.pages[pg - 1].images if (i.get('mcs'), i.get('mcid')) in ids]
        if ims: box = [min(i['x0'] for i in ims), min(i['top'] for i in ims), max(i['x1'] for i in ims), max(i['bottom'] for i in ims)]
    prv, nxt = siblings(e)
    f = {'obj': ref(e['el']), 'page': pg, 'label': labels.get(pg), 'alt': str(e['el'].get('/Alt', '')) if '/Alt' in e['el'] else None,
         'at_root': e['par'] is None, 'parent_style': info[e['par'].objgen]['style'] if e['par'] is not None else None,
         'single_run': len(e['mcids']) == 1 and not e['kids'],
         'bbox_pt': [round(v) for v in box] if box else None, 'next': brief(nxt), 'image': None}
    if box and pg:
        f['area_pct'] = round(100 * vis_part(pg, *box) / max(vis_area(pg), 1), 1)        # share of the visible page
        name = f'p{pg:03d}_{e["el"].objgen[0]}.png'; px = crop(pg, box, name)
        if px: f['image'] = 'figures/' + name; f['image_px'] = px
        else: f['outside_visible_area'] = True            # drawn only outside the visible page area: no crop
    if box and pg: fig_images[f['obj']] = ims
    if f['alt'] and '\x00' in f['alt']: f['alt_has_nul'] = True; f['alt'] = f['alt'].replace('\x00', '\\x00')
    if '/ActualText' in e['el']:                        # #125 (M3): record existing /ActualText on Figure elements
        at_val = str(e['el'].get('/ActualText', ''))
        if '\x00' in at_val: f['actual_text_has_nul'] = True; at_val = at_val.replace('\x00', '\\x00')
        f['actual_text'] = at_val
    if box and pg and glyphtext.is_glyph_in_text(box, PL.pages[pg - 1].chars):   # #125: tiny glyph image inside running text
        f['glyph_in_text'] = True
    if pg in KEPT and (f.get('area_pct') or 0) >= 100 * keptscans.PAGE_SCAN_AREA:   # review 06: the page scan intake's picture test kept (a plate, a map, a photo page)
        f['kept_by_picture_test'] = dict(KEPT[pg])
    figures.append(f)

# ---- pages with no tags at all that hold a drawing (a full-page map, plate or cover): the executor wraps each
#      whole page in one Figure; the model sees the page image and writes its alt text (page_figures)
PAINT = {'S', 's', 'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'}; PATHB = {'m', 'l', 'c', 'v', 'y', 're', 'h', 'W', 'W*'}; SHOW = {'Tj', 'TJ', "'", '"'}
def page_inventory(page):
    inv = collections.Counter()
    def walk(stream, res, tr, depth=0):
        if depth > 12: return
        xo = (res or {}).get('/XObject') or {}; gs = []; path = False
        for ins in pikepdf.parse_content_stream(stream):
            op, ops = str(ins.operator), ins.operands
            if op in ('BDC', 'BMC'):
                if str(ops[0]) == '/Artifact': inv['artifact'] += 1
                if op == 'BDC' and tagfix.bdc_mcid(ops, res) is not None: inv['mcid'] += 1     # a named property list too (review 04 H1)
            elif op == 'q': gs.append(tr)
            elif op == 'Q': tr = gs.pop() if gs else tr
            elif op == 'Tr': tr = int(ops[0])
            elif op in PATHB: path = True
            elif op == 'n': path = False
            elif op in PAINT and path: inv['paths'] += 1; path = False
            elif op in SHOW: inv['hidden_text' if tr == 3 else 'text'] += 1
            elif op in ('BI', 'INLINE IMAGE', 'sh'): inv['images'] += 1
            elif op == 'Do':
                x = xo.get(ops[0])
                if x is None: continue
                if str(x.get('/Subtype')) == '/Image': inv['images'] += 1
                elif str(x.get('/Subtype')) == '/Form': walk(x, x.get('/Resources') or res, tr, depth + 1)
    walk(page, page.obj.get('/Resources'), 0)
    return inv
page_figures = []
for pno, p in enumerate(PL.pages, 1):
    if any(c.get('mcid') is not None or c.get('tag') == 'Artifact' for c in p.chars + p.images): continue
    inv = page_inventory(pages[pno - 1])
    if inv['mcid'] or inv['artifact'] or inv['hidden_text'] or pages[pno - 1].obj.get('/Annots'): continue
    if not (inv['images'] or inv['paths']): continue
    with pdfplumber.open(SRC, pages=[pno]) as one:     # #223 A2: real text outside the drawing: a page of text, not a figure
        if pagefig.text_outside(one.pages[0])[0]: continue
    name = f'page_{pno:03d}.png'
    page_figures.append({'page': pno, 'label': labels.get(pno), 'images': inv['images'], 'paths': inv['paths'], 'text_operators': inv['text'],
                         'sample_text': clip(GT(p.chars), 80), 'image': 'figures/' + name,
                         'image_px': crop(pno, [p.vis[0], p.vis[1], p.vis[2], p.vis[3]], name)})

# ---- page map, repeated top/bottom lines, front matter
def lines(pno, tagged_only=True):
    cs = [c for c in PL.pages[pno - 1].chars if (c.get('mcid') is not None) or not tagged_only]
    rows = []
    for c in sorted(cs, key=lambda c: (round(c['top']), c['x0'])):
        if rows and abs(rows[-1][0] - c['top']) < 3: rows[-1][1].append(c)
        else: rows.append([c['top'], [c]])
    return [(top, GT(sorted(r, key=lambda x: x['x0']))) for top, r in rows]
page_map, rep = [], collections.defaultdict(list)
for pno in range(1, len(pages) + 1):
    ls = lines(pno)
    page_map.append(f'{pno}|{labels[pno]}|{clip(ls[0][1], 70) if ls else "(no tagged text)"}')
    by = collections.defaultdict(list)
    for c in PL.pages[pno - 1].chars:
        if c.get('mcid') is not None: by[(pno, c.get('mcs'), c['mcid'])].append(c)
    for m, cs in by.items():
        top = min(c['top'] for c in cs); t = clip(GT(cs), 80)
        if band(pno, top) != 'body':
            rep[(re.sub(r'[0-9ivxlc]+', '#', t.lower()), band(pno, top))].append((pno, t, m))
repeated = [{'pattern': k[0], 'position': k[1], 'count': len(v), 'pages': [v[0][0], v[-1][0]], 'example': v[0][1], 'runs': [x[2] for x in v]}
            for k, v in rep.items() if len(v) >= 3 and len(re.sub(r'[^a-z]', '', k[0])) >= 3]
front = [{'page': p, 'label': labels[p], 'text': clip(' / '.join(t for _, t in lines(p)), 900)} for p in range(1, min(12, len(pages)) + 1)]
contents_pages = [int(x.split('|')[0]) for x in page_map if re.fullmatch(r'contents', x.split('|', 2)[2].strip().lower())]
for p in contents_pages:
    front = [x for x in front if x['page'] != p]
    front.append({'page': p, 'label': labels[p], 'text': clip(' / '.join(t for _, t in lines(p)), 2500), 'why': 'contents page'})

# ---- CJK and links (summaries only; the executor handles them by rule)
cjk = collections.Counter(); cjk_ex = []                    # the same script test as apply.py's language step (lib/scripts.py)
for (p, _sk, m), cs in mc_chars.items():
    t = ''.join(c['text'] for c in cs)
    kind = scripts.kind(t)
    if kind is None: continue
    cjk[kind] += 1
    if len(cjk_ex) < 12 and kind == 'han_only': cjk_ex.append({'page': p, 'text': clip(t, 30)})
link_pages = collections.Counter()
for pno, p in enumerate(pages, 1):
    for a in p.obj.get('/Annots') or []:
        if str(a.get('/Subtype')) == '/Link': link_pages[pno] += 1

# ---- fonts: body size, so headings can be told apart from body text
def is_bold(c): return bool(re.search(r'Bold|Semibold|Black|Heavy|Demi', c.get('fontname', ''), re.I))
size_count = collections.Counter(round(c['size'] * 2) / 2 for cs in mc_chars.values() for c in cs)
BODY = size_count.most_common(1)[0][0] if size_count else 10.0
def chars_of(e, depth=0):
    out = [c for r in e['mcids'] for c in mc_chars.get(r, [])]
    if depth < 40:
        for k in e['kids']: out += chars_of(k, depth + 1)
    return out
def font_of(e):
    cs = [c for c in chars_of(e) if c['text'].strip()]
    if not cs: return None, None
    size = collections.Counter(round(c['size'] * 2) / 2 for c in cs).most_common(1)[0][0]
    return size, round(sum(is_bold(c) for c in cs) / len(cs), 2)
def in_band(e):
    cs = chars_of(e)
    if not cs: return False
    p = e['page'] or first_page(e) or 1; top = min(c['top'] for c in cs)
    return band(p, top) != 'body'

# ---- every heading, whatever its count; and short body lines that look like headings
headings, candidates = [], []
for e in elems:
    m = mapped(e['style']); t = text_of(e).strip(); tr = raw_text(e).strip()     # tr: decisions by length, as before
    if re.fullmatch(r'H[1-6]?', m):
        size, bold = font_of(e); _, nxt = siblings(e); FULL['elements'][ref(e['el'])] = full(t)
        headings.append({'obj': ref(e['el']), 'style': e['style'], 'level': m, 'page': first_page(e), 'label': labels.get(first_page(e)),
                         'text': clip(t, 110), 'size': size, 'bold': bold,
                         'next': None if nxt is None else f'{nxt["style"]}: {clip(text_of(nxt), 50)}'})
    elif m == 'P' and 2 <= len(tr) <= 90 and (not in_band(e) or (font_of(e)[0] or 0) >= BODY * 1.3):
        # a large line in the top band is a chapter opener's title (running heads are body size or smaller)
        size, bold = font_of(e)
        if size and (size >= BODY * 1.15 or (size >= BODY + 0.5 and len(tr) <= 40) or (bold >= 0.9 and len(tr) <= 70 and not tr.endswith('.'))):
            FULL['elements'][ref(e['el'])] = full(t)
            candidates.append({'obj': ref(e['el']), 'style': e['style'], 'page': first_page(e), 'label': labels.get(first_page(e)),
                               'text': clip(t, 90), 'size': size, 'bold': bold})
candidates = sorted(candidates, key=lambda c: (-c['size'], c['page'] or 0))[:200]
candidates.sort(key=lambda c: c['page'] or 0)

# ---- lists and tables, one by one, so false ones can be flattened
def kids_mapped(e, t): return [k for k in e['kids'] if mapped(k['style']) == t]
lists = []
for e in elems:
    if mapped(e['style']) != 'L': continue
    items = kids_mapped(e, 'LI')
    lbl = kids_mapped(items[0], 'Lbl') if len(items) == 1 else []
    rule = len(items) == 1 and len(e['kids']) == 1 and listrule.is_false_one_item_list(
        1, [mapped(k['style']) for k in items[0]['kids']], text_of(lbl[0]) if lbl else '') and not items[0]['mcids']
    FULL['lists'][ref(e['el'])] = [full(text_of(i)) for i in items[:2]]
    lists.append({'obj': ref(e['el']), 'style': e['style'], 'page': first_page(e), 'label': labels.get(first_page(e)), 'items': len(items),
                  'has_labels': any(kids_mapped(i, 'Lbl') for i in items),
                  'first_items': [clip(text_of(i), 70) for i in items[:2]], **({'flattened_by_rule': True} if rule else {})})
tables = []; SHAPE_ROWS = 14
def rows_of(e):
    out = []
    for k in e['kids']:
        if mapped(k['style']) == 'TR': out.append(k)
        elif mapped(k['style']) in ('THead', 'TBody', 'TFoot'): out += rows_of(k)
    return out
for e in elems:
    if mapped(e['style']) != 'Table': continue
    rows = rows_of(e); cols = max((len([c for c in r['kids'] if mapped(c['style']) in ('TD', 'TH')]) for r in rows), default=0)
    ps = sorted({first_page(r) for r in rows if first_page(r)})
    FULL['tables'][ref(e['el'])] = [full(' | '.join(text_of(c) for c in r['kids'])) for r in rows[:2]]
    # #82: each cell's [ColSpan, RowSpan, empty] and what decides whether a row can leave the table, so the review page can
    # run lib/tablegrid.py on a reading before Finish. The same rules as apply.py's (lib/tablecells.py); never in the digest.
    cells_ = [[c['el'] for c in r['kids'] if mapped(c['style']) in ('TD', 'TH')] for r in rows]
    facts_ = [tablecells.row_facts(r['el'], cs, kids, lambda c: info[c.objgen]['page']) for r, cs in zip(rows, cells_)]
    FULL['table_layout'][ref(e['el'])] = {
        'rows': [[[tablecells.span(c, '/ColSpan'), tablecells.span(c, '/RowSpan'),
                   tablecells.cell_empty(c, lambda x: text_of(info[x.objgen]), kids, lambda k: mapped(S(k)))] for c in cs] for cs in cells_],
        'caption': any(mapped(k['style']) == 'Caption' for k in e['kids'])} | {f'{n}_rows': [i for i, f in enumerate(facts_) if f[n]] for n in ('other', 'link', 'nopage')}
    # the rows that tell a table's shape: top, bottom, and any holding one thing (a title, a group label, a source note)
    def lone(r): return sum(1 for c in r['kids'] if text_of(c).strip()) <= 1
    shape = tablegrid.shape_rows(len(rows), {i for i, r in enumerate(rows) if lone(r)}, SHAPE_ROWS)   # the bottom rows always kept
    tables.append({'obj': ref(e['el']), 'page': first_page(e), 'label': labels.get(first_page(e)), 'pages': [ps[0], ps[-1]] if ps else None,
                   'rows': len(rows), 'cols': cols, 'header_cells': sum(1 for r in rows for c in r['kids'] if mapped(c['style']) == 'TH'),
                   'first_rows': [clip(' | '.join(text_of(c) for c in r['kids']), 100) for r in rows[:2]],
                   'row_shapes': [{'row': i, 'th': sum(1 for c in rows[i]['kids'] if mapped(c['style']) == 'TH'),
                                   'text': clip(' | '.join(text_of(c) for c in rows[i]['kids']), 70)} for i in shape]})

# ---- content a screen reader never reaches: marked but not in the tree, or not marked at all
owned = {pm for e in elems for pm in e['mcids']}
for r in repeated:
    rs = r.pop('runs'); r['tagged'] = sum(1 for pm in rs if pm in owned); r['orphan'] = len(rs) - r['tagged']
fig_boxes = collections.defaultdict(list)
for f in figures:
    if f.get('bbox_pt') and f['page']: fig_boxes[f['page']].append(f['bbox_pt'])
unowned, unowned_tot = [], collections.Counter()
for pno, p in enumerate(PL.pages, 1):
    runs = collections.defaultdict(list)
    for c in p.chars:
        if c.get('mcid') is not None and (pno, c.get('mcs'), c['mcid']) not in owned: runs[('orphan', c['mcid'])].append(c)
        elif c.get('mcid') is None and c.get('tag') != 'Artifact': runs[('untagged', round(c['top']))].append(c)
    if not runs: continue
    kinds = collections.Counter(k[0] for k in runs); bands = collections.Counter()
    infig = 0
    for k, cs in runs.items():
        top = min(c['top'] for c in cs); bands[band(pno, top)] += 1
        cx, cy = (cs[0]['x0'] + cs[0]['x1']) / 2, (cs[0]['top'] + cs[0]['bottom']) / 2
        infig += any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in fig_boxes.get(pno, []))
    unowned_tot.update(kinds)
    def band_of(cs): return band(pno, min(c['top'] for c in cs))
    runs_listed = [{'kind': k[0], 'band': band_of(cs), 'text': clip(GT(cs), 50)}
                   for k, cs in sorted(runs.items(), key=lambda kv: min(c['top'] for c in kv[1]))[:6]]
    unowned.append({'page': pno, 'label': labels[pno], 'orphan_runs': kinds['orphan'], 'untagged_runs': kinds['untagged'],
                    **({'page_figure': True} if any(f['page'] == pno for f in page_figures) else {}),
                    'by_band': {b: bands[b] for b in ('top', 'body', 'bottom') if bands[b]}, 'in_figure': infig,
                    'runs': runs_listed})

# ---- scan and OCR signals
full_page_imgs = sum(1 for n, p in enumerate(PL.pages, 1) if any(vis_part(n, i['x0'], i['top'], i['x1'], i['bottom']) > 0.8 * vis_area(n) for i in p.images))
tok_bad = tok_all = 0; worst = []
for pno, p in enumerate(PL.pages, 1):
    toks = re.findall(r'\S+', ''.join(c['text'] if c['text'] != '\n' else ' ' for c in p.chars).replace('  ', ' '))
    bad = sum(1 for t in toks if (len(t) == 1 and t.isalpha() and t not in 'aAI') or re.search(r'[A-Za-z][^A-Za-z\s\'’\-.,;:!?)\]”"]+[A-Za-z]', t))
    tok_bad += bad; tok_all += len(toks)
    if toks: worst.append((round(1000 * bad / len(toks)), pno))
text_quality = {'producer_says_ocr': 'Paper Capture' in str(pdf.docinfo.get('/Producer', '')) or 'OCR' in str(pdf.docinfo.get('/Producer', '')),
                'pages_with_full_page_image': full_page_imgs, 'suspect_tokens_per_1000': round(1000 * tok_bad / max(1, tok_all), 1),
                'worst_pages': [p for _, p in sorted(worst, reverse=True)[:8]]}

# ---- OCR words that look misread (scanned books only). OCR engines read letters they don't know as look-alikes:
#      ā / ū → "ii" (nibbāna → "nibbiina", rūpa → "riipa"), ṇḍ → "t;l¢". Each distinct word form is cropped once from the
#      page image (the scan the reader sees) onto numbered word sheets; the model reads the printed word from its crop
#      and the executor gives every occurrence that spelling as ActualText. The OCR text itself is never changed.
OCR_WORDS_MAX = 700             # distinct word forms sent, most frequent first; the rest are listed for a person
SHEET_W, SHEET_H, CELL_W = 1200, 900, 600
PAGE_READ_SIDE = 1568           # long side of a page image for an AI reading: the model scales larger images down to this
CJK_READ_SIDE = 2000            # a CJK page's (#119): dense characters need the detail; measured on the CJK test set at 2000
CJK_READ_MIN = 20               # CJK characters a scanned page's OCR text needs before the page is read whole (#119)
ocr_words, ocr_word_sheets, ocr_words_not_sent = [], [], 0
is_scan = text_quality['producer_says_ocr'] or full_page_imgs > 0.5 * len(pages)
if is_scan:
    forms = collections.OrderedDict()
    for pno, p in enumerate(PL.pages, 1):
        for word in ocrwords.words(p.chars, page_chars):         # split at spaces and at gaps (lib/ocrwords.py)
            core = ocrwords.core(''.join(c['text'] for c in word))
            if not ocrwords.suspect(core): continue
            f = forms.setdefault(core, {'count': 0, 'pages': [], 'at': None})
            f['count'] += 1
            if pno not in f['pages']: f['pages'].append(pno)
            if f['at'] is None:
                f['at'] = (pno, [min(c['x0'] for c in word), min(c['top'] for c in word), max(c['x1'] for c in word), max(c['bottom'] for c in word)])
    ranked = sorted(forms.items(), key=lambda kv: -kv[1]['count'])
    ocr_words_not_sent = max(0, len(ranked) - OCR_WORDS_MAX)
    ranked = ranked[:OCR_WORDS_MAX]
    from PIL import Image, ImageDraw, ImageFont
    os.makedirs(os.path.join(OUT, 'ocr_words'), exist_ok=True)
    crops = {}
    by_pg = collections.defaultdict(list)
    for i, (core, f) in enumerate(ranked, 1): by_pg[f['at'][0]].append((i, f['at'][1]))
    for pg, items in sorted(by_pg.items()):                      # one page rendered at a time: a 300-page scan never sits in memory
        im = docs[pg - 1].render(scale=3).to_pil().convert('L')
        vx0, vt = PL.pages[pg - 1].vis[:2]                       # the rendering shows only the visible area (CropBox): shift by its offset, as crop() does
        for i, (x0, t, x1, b) in items:
            x0, t, x1, b = x0 - vx0, t - vt, x1 - vx0, b - vt
            c = im.crop((max(0, int((x0 - 4) * 3)), max(0, int((t - 3) * 3)), min(im.width, int((x1 + 4) * 3)), min(im.height, int((b + 3) * 3))))
            if c.width > CELL_W - 70: c = c.resize((CELL_W - 70, max(1, c.height * (CELL_W - 70) // c.width)))
            crops[i] = c
        im.close()
    try: font = ImageFont.load_default(size=22)
    except TypeError: font = ImageFont.load_default()
    sheet, n_sheet, x, y, row_h, first = None, 0, 0, 0, 0, 1
    cells = {}                                         # id -> [x, y, w, h] of its crop on the sheet, for the review page (never sent to the model)
    def save_sheet(last):
        global n_sheet
        n_sheet += 1; name = f'ocr_words/sheet_{n_sheet:02d}.png'
        sheet.save(os.path.join(OUT, name), optimize=True)
        ocr_word_sheets.append({'image': name, 'ids': [first, last], 'cells': dict(cells)}); cells.clear()
    for i, (core, f) in enumerate(ranked, 1):
        ocr_words.append({'id': i, 'text': core, 'count': f['count'], 'pages': f['pages'][:3]})
        c = crops[i]; h = max(c.height, 30) + 10
        if sheet is not None and y + h > SHEET_H:                  # next column, or a new sheet
            x, y = x + CELL_W, 0
            if x >= SHEET_W: save_sheet(i - 1); sheet, first = None, i
        if sheet is None: sheet = Image.new('L', (SHEET_W, SHEET_H), 255); x = y = 0; draw = ImageDraw.Draw(sheet)
        draw.text((x + 4, y + (h - 24) // 2), str(i), fill=0, font=font)
        sheet.paste(c, (x + 66, y + 5)); draw.line((x, y + h - 1, x + CELL_W - 10, y + h - 1), fill=200)
        cells[str(i)] = [x + 60, y, CELL_W - 70, h - 1]
        y += h
    if sheet is not None: save_sheet(len(ranked))

# ---- whole pages for an AI reading (issue #49): scanned pages where most words have Hawaiian shape. Tesseract has no
#      Hawaiian model, so their OCR lost the ʻokina and kahakō; read_pages.py (paid, its own step) sends each image here.
#      Written beside the digest, not into it: the work-order call never sees these pages.
#      PAGE_READS=all lists every scanned page with text (an English book with Hawaiian words on most pages).
page_reads, read_all = [], os.environ.get('PAGE_READS') == 'all'
try:                                             # #173: the pages intake's CJK stop named, re-OCR'd in a CJK language (intake.json
    _stop = set(((json.load(open(os.path.join(os.path.dirname(os.path.abspath(SRC)), 'intake.json'))).get('reocr') or {})   # beside
                 .get('cjk_stop_pages')) or [])                                                                             #   the PDF)
except (OSError, ValueError, AttributeError, TypeError): _stop = set()
if is_scan:
    for pno, p in enumerate(PL.pages, 1):
        share, foreign = pagereads.hawaiian_page([''.join(c['text'] for c in w) for w in ocrwords.words(p.chars, page_chars)])
        hawaiian = share is not None and share >= pagereads.SHARE_MIN and (foreign or 0) < pagereads.FOREIGN_MAX   # the letter guard (review 08, H2): not Māori, Tongan …
        cjk_n = sum(1 for c in p.chars if c.get('mcid') is not None and cjkocr.CJK.match(c['text']))   # #119: CJK in the OCR text
        if cjk_n >= CJK_READ_MIN or (pno in _stop and cjk_n):
            page_reads.append({'page': pno, 'label': labels.get(pno), 'kind': 'cjk', 'cjk': cjk_n, **({'cjk_stop': True} if pno in _stop else {})})
        elif share is not None and (read_all or hawaiian): page_reads.append({'page': pno, 'label': labels.get(pno), 'kind': 'haw', 'share': round(share, 2), 'foreign': round(foreign or 0, 3)})
    if page_reads:
        os.makedirs(os.path.join(OUT, 'page_reads'), exist_ok=True)
        for r in page_reads:
            side = CJK_READ_SIDE if r['kind'] == 'cjk' else PAGE_READ_SIDE
            w_, h_ = docs[r['page'] - 1].get_size(); im = docs[r['page'] - 1].render(scale=side / max(w_, h_)).to_pil().convert('L')
            r['image'] = f'page_reads/page_{r["page"]:04d}.png'; im.save(os.path.join(OUT, r['image']), optimize=True); im.close()
json.dump({'rule': f'every scanned page with {pagereads.WORDS_MIN}+ words of {pagereads.LONG}+ letters (PAGE_READS=all)' if read_all else
           f'scanned pages where at least {pagereads.SHARE_MIN:.0%} of the words of {pagereads.LONG}+ letters have Hawaiian shape, '
           f'and under {pagereads.FOREIGN_MAX:.0%} of the words use a letter Hawaiian lacks; and scanned pages whose OCR text holds '
           f'{CJK_READ_MIN}+ Chinese, Japanese or Korean characters, or any on a page intake\'s CJK stop named before a re-OCR in a CJK '
           f'language (kind cjk, #119, #173)',
           'pages': page_reads}, open(os.path.join(OUT, 'page_reads.json'), 'w'), ensure_ascii=False, indent=1)

# ---- words and passages that may be in another language (#118, language tagging; WCAG 3.1.2): found locally, written
#      beside the digest, never into it (the work-order call doesn't see them). Places are character positions within
#      their marked-content run (lib/langcands.py), so apply.py can find them without reading the text again.
_lc_rules, _lc_note = langcands.rules_from_env(grow=os.environ.get('LANG_GROW', 'on').lower() in ('on', '1', 'yes', 'true'))   # LANG_FINDER_RULES: measurement only (never set by the app); LANG_GROW: titles grown here, once (#136, L4), on by default (Patrick, 2026-11-20); the italics rule on by default (langcands.DEFAULT_RULES, Patrick, 2026-11-21)
if _lc_note: print(f'language candidates: read with testing settings ({_lc_note})')
_lc = langcands.book(PL, doc_lang=str(pdf.Root.get('/Lang', '') or ''), pdf=pdf, rules=_lc_rules)
_TEXT.clear()                                   # the finder sets _join/_soft on the shared characters (lib/langjoin.py), which
                                                #   gaptext reads: text read from here on is worked out again (review 11 L1)
if _lc_note: _lc['reading']['note'] = _lc_note
if _lc['reading']['parents'] != 'ok': print(f"language candidates: the tag tree's parents could not be read ({_lc['reading']['parents']}): no run is joined to another")
json.dump(_lc, open(os.path.join(OUT, 'lang_candidates.json'), 'w', encoding='utf-8'), ensure_ascii=False)

# ---- the same validator before and after: veraPDF on the original (started at the top; verify.py runs it on the result).
#      The full summary goes to verapdf.json for the before/after comparison; the digest gets every failed rule with
#      who fixes it, and decide.py sends the model only the rules it can act on.
vr = vera.finish(VERA)
json.dump(vr, open(os.path.join(OUT, 'verapdf.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
pdfua_check = vera.pdfua_check(vr)
# Tags veraPDF names in a rule the model can fix must be ones the model can see and refer to: a Figure with no alt that
# has no image of its own (a vector drawing, a logo) gets a crop of its whole page; a flagged table past the cap is kept.
flagged = {o for r in pdfua_check.get('rules') or [] if r.get('who') == 'model' for o in r.get('objs') or []}
for f in figures:
    if f['obj'] in flagged and not f['image'] and f['page'] and not f.get('outside_visible_area'):
        name = f'p{f["page"]:03d}_{f["obj"].split()[0]}_page.png'; px = crop(f['page'], PL.pages[f['page'] - 1].vis, name)
        if px: f.update(image='figures/' + name, image_px=px, image_is_whole_page=True)
by_ref = {ref(e['el']): e for e in elems}
def desc_refs(e, acc):
    acc.add(ref(e['el']))
    for k in e['kids']: desc_refs(k, acc)
    return acc
for t in tables:                       # veraPDF names cells (TD, TH): tell the model which table they are in
    inside = desc_refs(by_ref[t['obj']], set()) if t['obj'] in by_ref else {t['obj']}
    rs = sorted({r['rule'] for r in pdfua_check.get('rules') or [] if r.get('who') == 'model' for o in r.get('objs') or [] if o in inside})
    if rs: t['pdfua_rules'] = rs
# ---- figures drawn at a low resolution (issue #97): for a person to replace by hand. Not on a scan (intake flags scans
#      under 300 dpi) and not for a whole-page crop. In the digest for the report and the review page; decide.py never sends it.
low_resolution = [] if is_scan else lowres.flag(figures, fig_images)
tables_sent = tables[:100] + [t for t in tables[100:] if t.get('pdfua_rules')]

af = pdf.Root.get('/AcroForm')
with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta: xmp_title = meta.get('dc:title')
digest = {
    'schema': 'digest/0.2',
    'source': {'file': os.path.basename(SRC), 'sha256': hashlib.sha256(open(SRC, 'rb').read()).hexdigest(), 'pages': len(pages),
               'creator': str(pdf.docinfo.get('/Creator', '')), 'producer': str(pdf.docinfo.get('/Producer', ''))},
    'document': {'title': str(pdf.docinfo.get('/Title', '')), 'xmp_title': str(xmp_title) if xmp_title else None,
                 'lang': str(pdf.Root.get('/Lang', '')),
                 'display_doc_title': bool(pdf.Root.ViewerPreferences.get('/DisplayDocTitle')) if '/ViewerPreferences' in pdf.Root else False,
                 'acroform': None if af is None else {'fields': len(af.get('/Fields') or [])},
                 'marked': bool(pdf.Root.get('/MarkInfo', {}).get('/Marked', False)) if '/MarkInfo' in pdf.Root else False,
                 'has_document_root': any(e['par'] is None and mapped(e['style']) == 'Document' for e in elems),
                 'encrypted': pdf.is_encrypted, 'pdfua_claimed': 'pdfuaid' in str(pdf.Root.get('/Metadata').read_bytes()[:20000]) if '/Metadata' in pdf.Root else False},
    'tree': {'elements': len(elems), 'root_children': dict(collections.Counter(e['style'] for e in elems if e['par'] is None)),
             'rolemap': RM},
    'reading_order_format': 'containers in the order a screen reader meets them: style, PDF page span, depth, first text',
    'reading_order': reading_order,
    'styles': styles,
    'elements': rare,
    'body_font_size': BODY,
    'headings': headings[:400],
    'heading_candidates_format': 'body-tagged lines whose size or weight looks like a heading',
    'heading_candidates': candidates,
    'lists_format': 'a list marked flattened_by_rule has one item whose label is not a list marker (a paragraph\'s first word or a year '
                    'taken for a label): the executor turns it into one paragraph by itself, so do not list it under flatten. To keep one '
                    'as a real list, add {"obj": "…", "why": "…"} to "keep_lists"',
    'lists': lists[:200],
    'tables': tables_sent,
    'figures': figures,
    **({'kept_page_scans_format': 'figures marked kept_by_picture_test are whole-page scans that intake kept because the image holds more than '
                                  'text (a plate, a map, a photo page): ink_outside_text is the share of the page inked outside the OCR text. '
                                  'Describe the picture; never copy the page\'s printed text into the alt text'} if any(f.get('kept_by_picture_test') for f in figures) else {}),
    **({'glyph_in_text_format': glyphtext.FORMAT_NOTE} if any(f.get('glyph_in_text') for f in figures) else {}),
    'page_figures_format': 'pages with no tags at all that hold a drawing (map, plate, cover); the executor wraps each whole page in one Figure. Its letters are labels, not body text. Write page_figures alt text from the page image.',
    'page_figures': page_figures,
    'unowned_content_format': 'per page: counts of orphan runs (marked, no tag owns them) and untagged runs (not marked), by band; runs inside figures; up to 6 runs, top to bottom, EACH ITEM ONE SEPARATE RUN',
    'unowned_content_totals': dict(unowned_tot),
    'unowned_content': unowned[:300],
    'text_quality': text_quality,
    'ocr_words_format': 'scanned books only: distinct OCR word forms that look misread (ii for ā/ū, stray ; ¢ £ inside a word), most frequent first; '
                        'each is cropped from the scan on a word sheet (ocr_word_sheets), labelled with its id. count = occurrences; pages = first PDF pages',
    'ocr_words': ocr_words,
    'ocr_word_sheets': ocr_word_sheets,
    'ocr_words_not_sent': ocr_words_not_sent,
    'pdfua_check_format': 'veraPDF (WCAG 2.2 machine profile, which includes the PDF/UA-1 rules) on this file: failed_rules counts '
                          'only the rules in rules (rules a work-order decision can fix); other_failed_rules notes any other failing '
                          'rules fixed by the pipeline or reported after the run (do not defer them). Each entry in rules gives what it '
                          'checks, failed checks, up to 5 examples (obj, tag type, PDF page), key (the work-order key that fixes it) '
                          'and objs (the tags it failed on, up to 20). A figure in objs with image_is_whole_page has no image of its '
                          'own: its crop is the whole page; find the drawing on it',
    'pdfua_check': pdfua_check,
    'repeated_lines': sorted(repeated, key=lambda r: -r['count'])[:25],
    'page_map_format': 'page|printed label|first tagged line',
    'page_map': page_map,
    'front_matter': front,
    # only when a figure is flagged: a PDF with none keeps the digest it had before #97, so its older runs still pin (review/sessions.py)
    **({'low_resolution_rule': f'figures whose images are drawn below {lowres.LOW_PPI} ppi (stored pixels over drawn inches); '
                               'scanned PDFs and whole-page figures left out. Never sent to the AI',
        'low_resolution': low_resolution} if low_resolution else {}),
    'cjk_runs': dict(cjk), 'cjk_han_only_examples': cjk_ex,
    'links': {'annotations': sum(link_pages.values()),
              'per_page_top': [[p, n] for p, n in sorted(link_pages.items(), key=lambda x: -x[1])[:15]]},
}
json.dump(digest, open(os.path.join(OUT, 'digest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
kp_ = sorted({f['page'] for f in figures if f.get('kept_by_picture_test')})   # review 09 M-B: the kept page scans' OCR text, for the
if kp_: FULL['kept_page_text'] = {str(p_): ''.join(c['text'] for c in page_chars(p_)) for p_ in kp_}   #   review page's alt-text check
json.dump(FULL, open(os.path.join(OUT, 'fulltext.json'), 'w', encoding='utf-8'), ensure_ascii=False)   # local only, never sent
print(f'digest: {len(styles)} styles · {len(headings)} headings + {len(candidates)} candidates · {len(lists)} lists · {len(tables)} tables · '
      f'unowned {dict(unowned_tot)} · {len(rare)} other listed · {len(figures)} figures ({sum(1 for f in figures if f["image"])} crops) · '
      f'{len(page_figures)} page figures · '
      + (f'{len(low_resolution)} figures below {lowres.LOW_PPI} ppi · ' if low_resolution else '')
      + (f'{len(ocr_words)} suspect OCR words on {len(ocr_word_sheets)} sheets · ' if ocr_words else '')
      + f'{len(repeated)} repeated lines · {len(page_map)} pages · {os.path.getsize(os.path.join(OUT, "digest.json")) // 1024} KB')
print(vera.line(vr) + ' (verapdf.json)')
if vr.get('compliant'):
    print('  this file already passes veraPDF: a light review may be all it needs (PAC still checks more)')
