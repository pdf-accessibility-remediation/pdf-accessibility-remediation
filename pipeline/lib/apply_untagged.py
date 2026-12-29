"""apply_untagged.py: text that no tag holds: outside the visible page, left out by the original, or cut off from the tree.

fix_offpage_text(run, …)         text outside the visible page area becomes decoration
op_leftover_text(run, …)         text the original leaves outside the tags gets a tag at its place
op_adopt_orphans(run, …)         tags that hang nowhere go back into the tree
"""

import collections

import pikepdf

from lib import bands, orphans, tagfix
from lib.apply_figures import _page_inventory, page_figure_check
from lib.apply_fonts import _inherited
from lib.apply_index import pt_new_key
from lib.apply_run import PG, ApplyRun, _stale, ok, reject
from lib.apply_text import desc_runs, pp
from lib.apply_tree import (
    TEXT_OPS,
    S,
    _index_add,
    _og,
    all_elems,
    block_of,
    elem_text,
    index_fresh,
    is_elem,
    kids,
    last_on_pages,
    mapped,
    mc_entry_index,
    mcr,
    new_elem,
    norm_ws,
    own_mcids,
    pt_arr,
    reindex,
    run_of,
    same,
    set_kids,
)
from lib.workorder_check import pages_named

OFFPAGE_GAP = 2.0  # em: a wider gap along a line splits it (a cover spread: back cover and front cover side by side)
OFFPAGE_LIST = 300  # a page with more off-page characters than this has each line listed in review.md (a cropped cover)


def _glyph_bytes(font):
    """Bytes per glyph in a text string of this font: 1 for simple fonts, 2 for Identity-encoded Type0, else unknown."""
    if not isinstance(font, pikepdf.Dictionary):
        return None
    if str(font.get('/Subtype')) == '/Type0':
        return 2 if str(font.get('/Encoding')) in ('/Identity-H', '/Identity-V') else None
    return 1


def _shown(op, operands):
    if op == 'TJ':
        return [bytes(x) for x in operands[0] if isinstance(x, pikepdf.String)]
    return [bytes(operands[-1])]


def _offpage_lines(chars):
    """Lines of characters, split at a gap wider than OFFPAGE_GAP em (lib/bands.py, shared with the leftover-text step)."""
    return bands.char_lines(chars, OFFPAGE_GAP)


_offpage_text = bands.line_text  # the characters as one readable string (lib/bands.py)


def _outside(c: dict, area) -> bool:
    """Whether a character lies entirely outside the visible page area (its left, top, right and bottom edge)."""
    left, top, right, bottom = area
    return c['x1'] <= left or c['x0'] >= right or c['bottom'] <= top or c['top'] >= bottom


def _live(c: dict) -> bool:
    """Whether a character is read aloud: not a blank, and not decoration."""
    return bool(c['text'].strip()) and c.get('tag') != 'Artifact'


def _not_blank(chars: list[dict], ix: list[int]) -> list[int]:
    return [i for i in ix if chars[i]['text'].strip()]


class _Drawn:
    """What a page's text operators draw, matched with the characters the reader found there: one for each page, shared by the page and
    the forms it draws, so the count of glyphs runs on through a form and out of it."""

    def __init__(self, chars: list[dict]) -> None:
        self.chars = chars
        self.pos = 0  # the glyphs drawn so far
        self.op_chars = {}  # {the place of a text operator of the page itself: its characters}
        self.ctx = {}  # {the same place: (its MCID or None, whether it is decoration)}
        self.form_chars = set()  # the characters drawn in a form
        self.form_art = set()  # those of them that are decoration already


def _match_glyphs(drawn: _Drawn, seq: list, resources, top: bool, depth: int) -> None:
    """Reads one content stream into `drawn`: the page's own (top), or a form's. ValueError when the operators and the characters don't
    match."""
    fonts = resources.get('/Font') or {}
    xo = resources.get('/XObject') or {}
    font, fstack, mc = None, [], []
    for idx, ins in enumerate(seq):
        o = str(ins.operator)
        a = ins.operands
        if o == 'q':
            fstack.append(font)
        elif o == 'Q':
            font = fstack.pop() if fstack else font
        elif o == 'Tf':
            font = fonts.get(str(a[0]))
        elif o in ('BDC', 'BMC'):
            # a named property list too (review 04 H1)
            m = tagfix.bdc_mcid(a, resources) if o == 'BDC' else None
            mc.append((str(a[0]), m))
        elif o == 'EMC':
            if mc:
                mc.pop()
        elif o == 'Do':
            x = xo.get(a[0])
            if x is not None and str(x.get('/Subtype')) == '/Form':
                if depth >= 4:
                    raise ValueError('forms nested too deeply')
                start = drawn.pos
                inner = list(pikepdf.parse_content_stream(x))
                _match_glyphs(drawn, inner, x.get('/Resources') or resources, False, depth + 1)
                if any(t == '/Artifact' for t, _ in mc):
                    drawn.form_art.update(range(start, drawn.pos))  # the whole form drawn as decoration
                drawn.form_chars.update(range(start, drawn.pos))
        elif o in TEXT_OPS:
            gb = _glyph_bytes(font)
            if gb is None:
                raise ValueError('a font whose strings are not 1 or 2 bytes per glyph')
            n = sum(len(s) for s in _shown(o, a)) // gb
            take = list(range(drawn.pos, drawn.pos + n))
            drawn.pos += n
            if drawn.pos > len(drawn.chars):
                raise ValueError('more glyphs than characters')
            cur = next((m for _, m in reversed(mc) if m is not None), None)
            if not top and any(t == '/Artifact' for t, _ in mc):
                drawn.form_art.update(take)  # already decoration inside a form
            if top:
                for i in take:
                    if drawn.chars[i].get('mcid') != cur:
                        raise ValueError('characters and marked content do not line up')
                drawn.op_chars[idx] = take
                drawn.ctx[idx] = (cur, any(t == '/Artifact' for t, _ in mc))


def fix_offpage_text(run: ApplyRun, _spec=None):
    """Text lying entirely outside the visible page area (CropBox): a printer's slug in the margin, or the back cover
    and spine of a cover spread cropped to its front. Nobody sees it on screen or in print, but a screen reader reads
    it. It becomes an artifact (/Page: production aids outside the page itself). A line counts only as a whole: a line
    that starts inside the page and runs past the edge is real content and is left, and listed. Before a page is
    changed, its text-showing operators are matched one for one with the characters the reader found (count and marked
    content); any mismatch leaves the page exactly as it was."""
    res = run.log['offpage'] = {'artifacted': [], 'left': [], 'rejected': [], 'already': []}
    props = pikepdf.Dictionary(Type=pikepdf.Name('/Page'))
    for pno, page in enumerate(run.pages, 1):
        chars = run.PL.pages[pno - 1].chars
        if not chars:
            continue
        vis_area = run.PL.pages[pno - 1].vis
        hidden = [c for c in chars if c['text'].strip() and c.get('tag') == 'Artifact' and _outside(c, vis_area)]
        # already decoration (e.g. by the auto-tagger), but worth listing: a cropped cover's hidden back and spine
        if len(hidden) > OFFPAGE_LIST:
            res['already'].append(
                {
                    'page': pno,
                    'chars': len(hidden),
                    'lines': [
                        l for l in (_offpage_text(hidden, seg) for seg in sorted(_offpage_lines(hidden), key=min)) if l
                    ],
                }
            )
        if not any(_outside(c, vis_area) for c in chars if _live(c)):
            continue
        off = set()
        for seg in _offpage_lines(chars):
            vis = [i for i in seg if _live(chars[i])]
            o = [i for i in vis if _outside(chars[i], vis_area)]
            if not o:
                continue
            if len(o) == len(vis):
                off.update(seg)
            else:
                res['left'].append(
                    {
                        'page': pno,
                        'why': 'a line that starts on the page and runs past its edge: real content, left as it is',
                        'text': _offpage_text(chars, seg),
                    }
                )
        off = {i for i in off if chars[i].get('tag') != 'Artifact'}
        if not any(chars[i]['text'].strip() for i in off):
            continue
        # match operators to characters
        ops = list(pikepdf.parse_content_stream(page))
        res_ = page.obj.get('/Resources') or pikepdf.Dictionary()
        drawn = _Drawn(chars)
        try:
            _match_glyphs(drawn, ops, res_, True, 0)
            if drawn.pos != len(chars):
                raise ValueError(f'{drawn.pos} glyphs drawn, {len(chars)} characters read')
        except Exception as e:
            res['rejected'].append({'page': pno, 'why': f'not changed: {e}'})
            reject(run, f'off-page text {PG(run, pno)}', str(e))
            continue
        bdc_at = {}
        for idx, ins in enumerate(ops):
            m_ = tagfix.bdc_mcid(ins.operands, res_) if str(ins.operator) == 'BDC' else None  # named too (review 04 H1)
            if m_ is not None:
                bdc_at[m_] = idx
        runs = collections.defaultdict(list)
        for idx, (m, art) in drawn.ctx.items():
            if m is not None and not art:
                runs[m] += drawn.op_chars[idx]
        art_runs, wrap_ops, done = [], [], set()
        for m, ix in runs.items():
            real = _not_blank(chars, ix)
            hit = [i for i in real if i in off]
            if not hit:
                continue
            if len(hit) == len(real) and m in bdc_at:
                art_runs.append(m)
                done.update(ix)
            else:
                res['left'].append(
                    {
                        'page': pno,
                        'why': 'a tagged run that holds both visible and off-page text: left as it is',
                        'text': _offpage_text(chars, hit),
                    }
                )
        for idx, (m, art) in drawn.ctx.items():
            if m is not None or art:
                continue
            real = _not_blank(chars, drawn.op_chars[idx])
            hit = [i for i in real if i in off]
            if not hit:
                continue
            if len(hit) == len(real):
                wrap_ops.append(idx)
                done.update(drawn.op_chars[idx])
            else:
                res['left'].append(
                    {
                        'page': pno,
                        'why': 'one text operation draws both visible and off-page text: left as it is',
                        'text': _offpage_text(chars, hit),
                    }
                )
        inform = [i for i in off if i in drawn.form_chars and i not in drawn.form_art]
        if any(chars[i]['text'].strip() for i in inform):
            res['left'].append(
                {
                    'page': pno,
                    'why': 'off-page text inside a form XObject (shared drawing): left as it is',
                    'text': _offpage_text(chars, inform),
                }
            )
        if not art_runs and not wrap_ops:
            continue
        out, wrap, arts = [], set(wrap_ops), {bdc_at[m] for m in art_runs}
        for idx, ins in enumerate(ops):
            if idx in arts:
                out.append(
                    pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC'))
                )
            elif idx in wrap:
                out.append(
                    pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC'))
                )
                out.append(ins)
                out.append(pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')))
            else:
                out.append(ins)
        page.obj.Contents = run.pdf.make_stream(pikepdf.unparse_content_stream(out))
        arr = pt_arr(run, pno)
        for m in art_runs:
            el = run.owner.get((pno, m))
            if el is not None:
                j = mc_entry_index(run, el, pno, m)
                if j is not None:
                    set_kids(run, el, [k for n_, k in enumerate(kids(run, el)) if n_ != j])
            if arr is not None and m < len(arr):
                arr[m] = None
        run._HIDDEN.update((pno, chars[i]['mcid']) for i in done)
        for i in done:
            chars[i]['mcid'] = None
            chars[i]['tag'] = 'Artifact'
        run.RI.touch(pno)
        n = sum(1 for i in done if chars[i]['text'].strip())
        sub = [chars[i] for i in sorted(done)]
        lines = [_offpage_text(sub, seg) for seg in sorted(_offpage_lines(sub), key=min)]
        res['artifacted'].append(
            {
                'page': pno,
                'chars': n,
                'tagged_runs': len(art_runs),
                'untagged_operations': len(wrap_ops),
                'lines': [l for l in lines if l] if n > OFFPAGE_LIST else [l for l in lines if l][:1],
            }
        )
        ok(run, "artifact: text outside the visible page area (printer's slug, cropped-away cover)", n)
    reindex(run)


# #223 (Report page: make the page cleaner and easier to read), Part A step 3; review 02 H1, H3, H4, M2, M5, L3, L4.
# the fixed part of op_artifacts' bands, from the visible page area: heads and folios
LT_TOP, LT_BOTTOM = (bands.TOP, bands.BOTTOM)


LT_SHORT, LT_INDENT = 15, 5  # a line ending this far short of its column's right edge ends a paragraph; an indent


def _tree_runs(run: ApplyRun):
    """Every run the tag tree names, in reading order: [(page, MCID or None for a form's run, element)]: each element's own
    runs and its child elements in /K order, as verify.py's run_seq reads them."""
    out, stack, end = [], [(iter(kids(run, run.st)), None, None)], object()
    while stack:
        it, el, pg = stack[-1]
        k = next(it, end)
        if k is end:
            stack.pop()
            continue
        if el is not None:
            r = run_of(run, k, pg)
            if r is not None:
                out.append((r[0], r[2] if r[1] is None else None, el))
                continue
        if is_elem(run, k):
            stack.append((iter(kids(run, k)), k, run.pidx.get(k.Pg.objgen, pg) if '/Pg' in k else pg))
    return out


def _subtree_ogs(run: ApplyRun, el):
    out, stack = set(), [el]
    while stack:
        e = stack.pop()
        if is_elem(run, e) and e.objgen not in out:
            out.add(e.objgen)
            stack += kids(run, e)
    return out


def _leftover_anchor(run: ApplyRun, a, b, runs):
    """Where pages a..b (none of them tagged) go in reading order (H1): (host, the block they follow or None for the start
    of host, the previous run's element, why not, the boundary's index in runs or None, the first tagged page after b or
    None). runs: _tree_runs(), kept by the step across its groups (review 04 L-g). The boundary in tree order where a run
    on the last tagged page before a is directly followed by a run on the first tagged page after b, used only when there
    is exactly one, it lies between two blocks, and the block before ends there and the block after begins there. No
    tagged page before: first in the Document. Otherwise why says the place is not clear and nothing is tagged."""
    have = {r[0] for r in runs if r[0]}
    P = max((p for p in have if p < a), default=None)
    N = min((p for p in have if p > b), default=None)
    if P is None:
        return run.DOC, None, None, None, None, N
    at = [i for i in range(len(runs)) if runs[i][0] == P and (runs[i + 1][0] == N if i + 1 < len(runs) else N is None)]
    nxt = f'{PG(run, N)}' if N is not None else 'the end of the tags'

    def no(why):
        return None, None, None, f'its place in the reading order is not clear: {why}', None, N

    if len(at) != 1:
        return no(f'the tags go from {PG(run, P)} straight to {nxt} {"nowhere" if not at else f"in {len(at)} places"}')
    i = at[0]
    ei = runs[i][2]
    Bi = block_of(run, ei)
    Bj = block_of(run, runs[i + 1][2]) if i + 1 < len(runs) else None
    if Bi is None or (Bj is not None and same(Bi, Bj)):
        return no(f'one tag holds text from {PG(run, P)} and {nxt}')
    si = _subtree_ogs(run, Bi)
    if any(runs[k][2].objgen in si for k in range(i + 1, len(runs))):
        return no(f'the tag that ends on {PG(run, P)} goes on later')
    if Bj is not None:
        sj = _subtree_ogs(run, Bj)
        if any(runs[k][2].objgen in sj for k in range(0, i + 1)):
            return no(f'the tag that starts on {nxt} starts earlier')
    return run.parent_of[Bi.objgen], Bi, runs[i], None, i, N


def _folios(run: ApplyRun, q):
    return {str(run.labels.get(q) or ''), str(q)} - {''}


def _band_texts(run: ApplyRun, q, band):
    """The decoration lines in band ('top' or 'bottom') on page q, each without its folio (the page's label or number)."""
    if q < 1 or q > len(run.pages):
        return set()
    return bands.deco_texts(run.PL.pages[q - 1].chars, run.PL.pages[q - 1].vis, band, _folios(run, q), OFFPAGE_GAP)


def _no_folio(run: ApplyRun, text, q):
    return bands.no_folio(text, _folios(run, q))


def _near_block(run: ApplyRun, pno):
    """The text block of the tagged pages near pno (lib/bands.py near_block), or None: the gap test then decides."""
    return bands.near_block(pno, len(run.pages), lambda q: (run.PL.pages[q - 1].chars, run.PL.pages[q - 1].vis))


def _leftover_page(run: ApplyRun, pno):
    """Page pno's untagged text, read for the leftover-text step: {why} when the page is left as it is, else {ops, lines,
    res}: the page's operators and its lines of untagged text, each {ops (operator indices), chars, top, bottom, x0, x1,
    size, band, text}, its spans and the span of each operation in one. Spans (review 04, M2 relaxed): a top-level marked
    sequence whose properties are only /ActualText and/or /Lang (no MCID, not an artifact or optional content), starting
    and ending in the same text object and the same q block (counted: review 06 R7), holding text and no other marks or drawings: its operations
    go inside one new run, around the span, so its spoken form and language are kept. Left (M2): text inside any other
    marked content that carries properties (optional content, nested spans), in render mode 3 (a hidden OCR layer) or 7
    (a clipping path), inside a form XObject, or operators and characters that don't line up. Text outside the visible
    page area is left to the off-page step."""
    page = run.pages[pno - 1]
    chars = run.PL.pages[pno - 1].chars
    ops = list(pikepdf.parse_content_stream(page))
    res_ = _inherited(page, '/Resources') or pikepdf.Dictionary()
    pos, op_chars, info, bad = [0], {}, {}, []
    spans, op_span = {}, {}  # the publisher's spoken-text and language spans (review 04): sid -> {bdc, emc, ops, bt, q}

    def walk(seq, resources, top, depth):
        fonts = resources.get('/Font') or {}
        xo = resources.get('/XObject') or {}
        font, mode, gs, mc, in_bt = None, 0, [], [], False  # mc: (tag, has MCID, property keys, span id or None)
        n_bt, n_q, qids = 0, 0, []  # review 06 R7: which text object and which q block, counted, not by flags
        for idx, ins in enumerate(seq):
            o = str(ins.operator)
            a = ins.operands
            if o == 'q':
                gs.append((font, mode))
                n_q += 1
                qids.append(n_q)
            elif o == 'Q':
                font, mode = gs.pop() if gs else (font, mode)
                if qids:
                    qids.pop()
            elif o == 'BT':
                in_bt = True
                n_bt += 1
            elif o == 'ET':
                in_bt = False
            elif o == 'Tf':
                font = fonts.get(str(a[0]))
            elif o == 'Tr':
                mode = int(a[0])
            elif o in ('BDC', 'BMC'):
                p_ = tagfix.bdc_props(a, resources) if o == 'BDC' else None
                keys = sorted(str(k) for k in p_.keys()) if isinstance(p_, pikepdf.Dictionary) else []
                sid = None
                if top and any(e[3] is not None for e in mc):
                    bad.append('a span of spoken text or language (ActualText, Lang) holds other marks inside it')
                # only these spans go inside the new runs
                elif (
                    top
                    and not mc
                    and o == 'BDC'
                    and str(a[0]) not in ('/Artifact', '/OC')
                    and keys
                    and set(keys) <= {'/ActualText', '/Lang'}
                ):
                    sid = len(spans)
                    spans[sid] = {'bdc': idx, 'emc': None, 'ops': [], 'bt': n_bt if in_bt else None, 'q': tuple(qids)}
                mc.append((str(a[0]), p_ is not None and '/MCID' in p_, keys, sid))
            elif o == 'EMC':
                if mc:
                    e = mc.pop()
                    if e[3] is not None:
                        s = spans[e[3]]
                        s['emc'] = idx
                        if s['bt'] != (n_bt if in_bt else None) or s['q'] != tuple(qids):
                            bad.append(
                                'a span of spoken text or language (ActualText, Lang) starts and ends in different parts of the drawing'
                            )
            elif o == 'Do':
                x = xo.get(a[0])
                if top and any(e[3] is not None for e in mc):
                    bad.append('a span of spoken text or language (ActualText, Lang) holds a drawing inside it')
                if x is not None and str(x.get('/Subtype')) == '/Form':
                    if depth >= 4:
                        raise ValueError('forms nested too deeply')
                    start = pos[0]
                    walk(list(pikepdf.parse_content_stream(x)), x.get('/Resources') or resources, False, depth + 1)
                    if not any(e[0] == '/Artifact' for e in mc) and any(
                        chars[i]['text'].strip() and chars[i].get('mcid') is None and chars[i].get('tag') != 'Artifact'
                        for i in range(start, pos[0])
                    ):
                        bad.append('some of its untagged text is drawn inside a shared drawing (a form XObject)')
            elif o in TEXT_OPS:
                gb = _glyph_bytes(font)
                if gb is None:
                    raise ValueError('a font whose strings are not 1 or 2 bytes per glyph')
                n = sum(len(s) for s in _shown(o, a)) // gb
                take = list(range(pos[0], pos[0] + n))
                pos[0] += n
                if pos[0] > len(chars):
                    raise ValueError('more glyphs than characters')
                if top:
                    op_chars[idx] = take
                    info[idx] = (list(mc), mode)
                    sid = next((e[3] for e in mc if e[3] is not None), None)
                    if sid is not None:
                        spans[sid]['ops'].append(idx)
                        op_span[idx] = sid

    try:
        walk(ops, res_, True, 0)
        if pos[0] != len(chars):
            raise ValueError(f'{pos[0]} glyphs drawn, {len(chars)} characters read')
    except Exception as e:
        return {
            'why': f'the text it draws and the text read from it do not match, so it could not be marked safely ({e})'
        }
    if any(s['emc'] is None for s in spans.values()):
        bad.append('a span of spoken text or language (ActualText, Lang) is not closed')
    if bad:
        return {'why': bad[0]}
    vx0, vt, vx1, vb = run.PL.pages[pno - 1].vis

    def off(c):
        return c['x1'] <= vx0 or c['x0'] >= vx1 or c['bottom'] <= vt or c['top'] >= vb

    free, blank = [], []
    for idx, take in op_chars.items():
        mc, mode = info[idx]
        if any(e[0] == '/Artifact' for e in mc) or not take:
            continue
        if any(e[1] for e in mc):
            return {'why': 'part of the page is marked as tagged text'}
        if mc and not (len(mc) == 1 and mc[0][3] is not None):  # a span alone around it: it goes inside the new run
            t, _m, keys_, _s = mc[-1]
            if '/ActualText' in keys_:
                return {
                    'why': 'some of its text already has its own spoken form (ActualText): tagging it would change what is read'
                }
            if t == '/OC' or '/OC' in keys_:
                return {'why': 'some of its text shows only in some views of the PDF (optional content)'}
            return {'why': f'some of its text is inside other marks that change how it is read ({t.lstrip("/")} marks)'}
        if mode == 3:
            return {
                'why': 'its text is hidden behind the page image (render mode 3, an OCR layer): the page is a scan, not text to tag'
            }
        if mode == 7:
            return {'why': 'some of its text is not shown but used only as a clipping shape (render mode 7)'}
        vis = [i for i in take if chars[i]['text'].strip()]
        if not vis:
            blank.append(idx)
            continue
        o_ = [i for i in vis if off(chars[i])]
        if o_ and len(o_) < len(vis):
            return {'why': 'one piece of its text runs off the edge of the page'}
        if o_:
            continue  # wholly off the page: the off-page step's
        free.append(idx)
    kept = set(free) | set(blank)
    spans = {sid: s for sid, s in spans.items() if s['ops']}  # a span with no text in it is left as it is
    if any(not set(s['ops']) <= kept for s in spans.values()):
        return {'why': 'a span of spoken text or language (ActualText, Lang) holds text off the page or already marked'}
    if not free:
        return {'why': None}
    boxes = []  # an operation joins the line it overlaps, in content order
    for idx in free:
        vis = [i for i in op_chars[idx] if chars[i]['text'].strip()]
        boxes.append(
            (
                idx,
                min(chars[i]['top'] for i in vis),
                max(chars[i]['bottom'] for i in vis),
                min(chars[i]['x0'] for i in vis),
                max(chars[i]['x1'] for i in vis),
                max(float(chars[i].get('size') or 0) for i in vis),
            )
        )
    lines = bands.group(boxes)
    for idx in blank:  # spaces drawn on their own: with the line they sit on
        cs_ = [chars[i] for i in op_chars[idx]]
        t, b = min(c['top'] for c in cs_), max(c['bottom'] for c in cs_)
        hit = next((L for L in lines if min(b, L['bottom']) - max(t, L['top']) > 0.05), None)
        (hit['ops'] if hit is not None else lines[-1]['ops']).append(idx)
    for L in lines:
        L['rest'] = _no_folio(run, _offpage_text(chars, [i for idx in L['ops'] for i in op_chars[idx]]), pno)
    # Heads and folios (lib/bands.py, review 04 N2): a zone line that is a decoration line two pages away, or the folio
    # alone, whatever its distance from the text; else the text block of the tagged pages nearby; else the gap test. The
    # pages of a run of leftover pages are matched against each other's band lines too (op_leftover_text), then finished.
    bands.classify(
        lines,
        run.PL.pages[pno - 1].vis,
        {z: _band_texts(run, pno - 2, z) | _band_texts(run, pno + 2, z) for z in ('top', 'bottom')},
        _near_block(run, pno),
    )
    return {
        'ops': ops,
        'lines': lines,
        'op_chars': op_chars,
        'why': None,
        'spans': spans,
        'op_span': {i: s for i, s in op_span.items() if s in spans},
    }


def _leftover_finish(run: ApplyRun, g):
    """A page's lines once their bands are final: lines in the same band at the same height are one line (a folio and a
    running head far apart), decoration only when every piece matched (so a line is never half decoration); each line's
    characters and text, in content order, and its column's right edge."""
    chars, lines = run.PL.pages[g['page'] - 1].chars, g['lines']
    for L in lines:
        L['deco'] = L['how'] == 'match'
    for z in ('top', 'bottom'):  # one band line per height
        bl = [L for L in lines if L['band'] == z]
        for L in bl:
            if L.get('gone'):
                continue
            for M in bl:
                if M is not L and not M.get('gone') and min(L['bottom'], M['bottom']) - max(L['top'], M['top']) > 0.05:
                    L['ops'] += M['ops']
                    M['gone'] = True
                    L['deco'] = L['deco'] and M['deco']
                    L['top'], L['bottom'] = min(L['top'], M['top']), max(L['bottom'], M['bottom'])
                    L['x0'], L['x1'], L['size'] = (
                        min(L['x0'], M['x0']),
                        max(L['x1'], M['x1']),
                        max(L['size'], M['size']),
                    )
    lines = g['lines'] = [L for L in lines if not L.get('gone')]
    for L in lines:
        L['ops'].sort()
        L['chars'] = [i for idx in L['ops'] for i in g['op_chars'][idx]]
        L['text'] = _offpage_text(chars, L['chars'])
    lines.sort(key=lambda L: L['ops'][0])
    for L in lines:  # its column's right edge, from the other lines beside it (None: no other line, so no evidence)
        L['right'] = (
            max(
                (
                    M['x1']
                    for M in lines
                    if M is not L and M['band'] is None and M['x0'] < L['x1'] and L['x0'] < M['x1']
                ),
                default=None,
            )
            if L['band'] is None
            else None
        )


def op_leftover_text(run: ApplyRun, _spec=None):
    """Text the original leaves outside the tags (no marked content at all, not decoration), on a page where nothing else is
    tagged: a page the publisher added after tagging (a copyright page, a corrected page). Tagged here with no AI, before
    every other step, so the work order's text rules, the language step, the hyphens and the links read it as any text:
      - only on the original (H3): intake's leftovers are the pipeline's own, and a hand edit is the person's to finish;
      - each text operation becomes its own marked run; lines become paragraphs where a line ends short of its column's right
        edge (op_adopt_orphans' rule); a paragraph runs on from one such page to the next, and from the tagged paragraph
        before it, when the last line ran to the margin and the next one isn't indented;
      - heads and folios (H4, review 04 N2; lib/bands.py): a line in the top or bottom zone is decoration when its text,
        without the folio, is a decoration line on a page two before or after (a running head; on a leftover page there,
        its band line), or it is the page's folio alone, whatever its distance from the text; any other zone line is a
        band line (a paragraph of its own, never joined, so a later text rule can hide it) when it lies outside the text
        block of the tagged pages nearby, or, with no such page, when it stands apart from the text; a zone line only the
        gap test called text is never joined across pages;
      - the page group is placed at the one boundary in tree order between the tagged pages around it (H1), else left;
      - no headings (checklist 7.4) and no images (8.1): a page with larger type is listed for a person, and images stay
        as they are;
      - the publisher's ActualText and Lang spans go whole inside one new run each (review 04), so what is read and its
        language don't change; a span cut between two paragraphs, or between a head and the text, leaves its group;
      - pages left: part of the page tagged, text in other marked content with properties, hidden or clipping text, text
        inside a form (M2), a page the work order names in its untagged-text rules (listed, N4), a page that is a drawing
        (page_figure_check, L4).
    Every page tagged or left is logged for review.md (M5)."""
    res = run.log['leftover_text'] = {'role': run.ROLE, 'tagged': [], 'left': []}
    if run.ROLE != 'original':
        res['off'] = {
            None: 'no input role was given',
            'intake': "the input is intake's result: what it left untagged is the pipeline's own",
            'handedit': "the input is a hand-edited PDF: what it leaves untagged is the person's to finish",
        }[run.ROLE]
        return
    named = set()
    for rule in (run.wo.get('artifacts') or {}).get('untagged') or []:
        try:
            named |= set(pages_named([int(p) for p in rule['pages']]))
        except Exception:
            pass  # a malformed range names no page here (the work-order check drops it, logged)
    cand = []
    for pno in range(1, len(run.pages) + 1):
        if not any(
            c['text'].strip() and c.get('mcid') is None and c.get('tag') != 'Artifact'
            for c in run.PL.pages[pno - 1].chars
        ):
            continue
        if pno in named:  # the work order's (pearl's blank-page notices): listed (N4)
            res['left'].append(
                {
                    'page': pno,
                    'why': "the work order's rules for untagged text name this page: they decide it",
                    'named': True,
                }
            )
            continue
        pc = run.PL.pages[pno - 1]
        if any(c.get('mcid') is not None for c in pc.chars + pc.images) or _page_inventory(run.pages[pno - 1])['mcid']:
            res['left'].append(
                {
                    'page': pno,
                    'why': 'part of the page is tagged: where the rest goes in the reading order is for a person to decide',
                }
            )
            continue
        why, _n = page_figure_check(run, pno)
        if why is None:
            continue  # a drawing: fix_page_figures wraps it (L4)
        got = _leftover_page(run, pno)
        if got.get('why') is not None:
            res['left'].append({'page': pno, 'why': got['why']})
            continue
        if not got.get('lines'):
            continue
        got['page'] = pno
        cand.append(got)
    # In a run of leftover pages the pages two away are not decoration yet (N2 step 4): a zone line is also matched against
    # their band lines, as classified on their own pages, before each page is finished.
    btext = {
        g['page']: {z: {L['rest'] for L in g['lines'] if L['band'] == z and L['rest']} for z in ('top', 'bottom')}
        for g in cand
    }
    for g in cand:
        for L in g['lines']:
            if (
                L['zone']
                and L['how'] != 'match'
                and any(L['rest'] in btext.get(g['page'] + d, {}).get(L['zone'], ()) for d in (-2, 2))
            ):
                L['band'], L['how'] = L['zone'], 'match'
        _leftover_finish(run, g)
    groups = []
    for g in cand:
        if groups and groups[-1][-1]['page'] == g['page'] - 1:
            groups[-1].append(g)
        else:
            groups.append([g])
    runs = None  # the tree's runs, walked once and kept up to date across the groups (review 04 L-g)
    for grp in groups:
        reindex(run)
        if runs is None:
            runs = _tree_runs(run)
        elif run.TREE_CHECK and [(p, m, e.objgen) for p, m, e in runs] != [
            (p, m, e.objgen) for p, m, e in _tree_runs(run)
        ]:
            _stale(run, "the leftover-text step's kept run list differs from a new walk")
        a, b = grp[0]['page'], grp[-1]['page']
        host, after, prev_run, why, at, N = _leftover_anchor(run, a, b, runs)
        if why:
            for g in grp:
                res['left'].append({'page': g['page'], 'why': why})
            continue
        added = _leftover_write(run, grp, host, after, prev_run, res, N)
        if at is None:
            runs = None  # placed first in the Document: walked again for the next group
        else:
            runs[at + 1 : at + 1] = added


def _tail(text, n=50):
    """The end of an element's text for review.md's "read after" line: about its last n characters, starting at a word
    (review 04 L-b), with "…" when it was cut."""
    t = norm_ws(text)
    if len(t) <= n:
        return t
    s = t[-n:]
    if t[-n - 1] != ' ':  # cut inside a word: start at the next word
        j = s.find(' ')
        s = s[j + 1 :] if 0 <= j < len(s) - 1 else s
    return '…' + s.lstrip()


def _span_split(g):
    """Why one of page g's spans (the publisher's ActualText or Lang marks) would be cut between two runs, or None: its text
    lies in two lines that are not one paragraph's (a head or folio line and a text line, or a paragraph break between
    them). Such a page is left as it is (review 04: a span goes whole inside one new run)."""
    if not g.get('spans'):
        return None
    lines = g['lines']
    line_of = {i: k for k, L in enumerate(lines) for i in L['ops']}
    body = [k for k, L in enumerate(lines) if L['band'] is None]
    at = {k: j for j, k in enumerate(body)}
    for s in g['spans'].values():
        ks = sorted({line_of[i] for i in s['ops']})
        if len(ks) == 1:
            continue
        if any(lines[k]['band'] is not None for k in ks):
            return 'a span of spoken text or language (ActualText, Lang) lies partly in a running head or page number and partly in the text'
        js = sorted(at[k] for k in ks)
        if js != list(range(js[0], js[-1] + 1)) or any(
            lines[body[j]]['right'] is not None and lines[body[j]]['x1'] < lines[body[j]]['right'] - LT_SHORT
            for j in js[:-1]
        ):
            return 'a span of spoken text or language (ActualText, Lang) lies in two paragraphs'
    return None


class _NewMarks:
    """The marked runs one leftover page gets, numbered from 0 in the order its lines are asked for."""

    def __init__(self, pno: int, op_span: dict) -> None:
        self.pno = pno
        self.op_span = op_span  # {a text operator's place: the publisher's span it lies in}
        self.p_ops = {}  # {a text operator's place: its MCID}
        self.span_m = {}  # {a span: the MCID of the run around it}
        self.next = 0  # the next free MCID

    def of_line(self, L: dict) -> list[tuple[int, int]]:
        """The line's new runs [(page, MCID)]: one for each text operation; a span's operations share one run (around the span)."""
        ms = []
        for idx in L['ops']:
            sid = self.op_span.get(idx)
            if sid is not None and sid in self.span_m:
                self.p_ops[idx] = self.span_m[sid]
                continue
            self.p_ops[idx] = self.next
            ms.append((self.pno, self.next))
            if sid is not None:
                self.span_m[sid] = self.next
            self.next += 1
        return ms


def _leftover_write(run: ApplyRun, grp, host, after, prev_run, res, N):
    """Marks and tags one group of consecutive leftover pages, placed after block `after` in host (None: first in host).
    N: the first tagged page after the group, or None. Returns the group's runs in tree order [(page, MCID, element)], as
    _tree_runs gives them, for the step's kept run list: the runs joined to `after`, then the new paragraphs'."""
    split = {g['page']: w for g in grp if (w := _span_split(g))}
    if split:  # a span would be cut between two runs: the group is left (review 04)
        p0 = min(split)
        for g in grp:
            res['left'].append(
                {
                    'page': g['page'],
                    'why': split.get(g['page']) or f'it is read with {PG(run, p0)}, which is left as it is',
                }
            )
        return []
    units, recs = [], []  # units: [P being built: [(page, mcid)]]; band paragraphs are units of their own
    joined_prev, last_body = None, None  # runs joined to the tagged paragraph before; the index of the last body unit
    for gi, g in enumerate(grp):
        pno, chars = g['page'], run.PL.pages[g['page'] - 1].chars
        lines = g['lines']
        body = [L for L in lines if L['band'] is None]
        sizes = collections.Counter(
            round(float(chars[i].get('size') or 0), 1) for L in body for i in L['chars'] if chars[i]['text'].strip()
        )
        body_size = sizes.most_common(1)[0][0] if sizes else 0
        left_x = min((L['x0'] for L in body), default=0)
        rec = {
            'page': pno,
            'label': run.labels.get(pno),
            'chars': sum(1 for L in lines for i in L['chars'] if chars[i]['text'].strip()),
            'paragraphs': 0,
            'decoration': [],
            'band_paragraphs': [],
            'joined_previous': False,
            'continues_on': None,
            'larger_type': any(L['size'] > body_size * 1.15 for L in body),
        }
        art_ops, marks = {}, _NewMarks(pno, g['op_span'])
        page_units = []
        for L in [L for L in lines if L['band'] == 'top'] + [L for L in lines if L['band'] == 'bottom']:
            if L['deco']:  # a decoration line two pages away, or the folio alone (lib/bands.py)
                art_ops.update({idx: L['band'] for idx in L['ops']})
                rec['decoration'].append(norm_ws(L['text']))
            else:
                rec['band_paragraphs'].append(norm_ws(L['text']))
                page_units.append(('band-' + L['band'], marks.of_line(L)))
        paras, cur, prev = [], [], None
        for L in body:
            if prev is not None and prev['right'] is not None and prev['x1'] < prev['right'] - LT_SHORT:
                paras.append(cur)
                cur = []
            cur += marks.of_line(L)
            prev = L
        if cur:
            paras.append(cur)
        # cross-page joins read body lines only, and never a zone line the text block did not place (H4, N2 step 3)
        first_runs_on = body[0]['x0'] <= left_x + LT_INDENT and bands.joinable(body[0]) if body else False
        if paras:
            if gi == 0 and prev_run is not None and first_runs_on and _ran_to_margin(run, prev_run, after):
                joined_prev = paras.pop(0)
                rec['joined_previous'] = True
            elif gi > 0 and first_runs_on and last_body is not None and recs[-1].get('_ends_full'):
                units[last_body][1].extend(paras.pop(0))
                rec['joined_previous'] = True
        rec['_ends_full'] = (
            bool(body)
            and bands.joinable(body[-1])
            and body[-1]['right'] is not None
            and body[-1]['x1'] >= body[-1]['right'] - LT_SHORT
        )
        top_units = [u for u in page_units if u[0] == 'band-top']
        bot_units = [u for u in page_units if u[0] == 'band-bottom']
        units += top_units + [('body', p) for p in paras]
        if paras or (rec['joined_previous'] and gi > 0):
            last_body = len(units) - 1 if paras else last_body
        units += bot_units
        rec['paragraphs'] = len(paras) + len(top_units) + len(bot_units)
        g['p_ops'], g['art_ops'], g['n_mcid'] = marks.p_ops, art_ops, marks.next
        recs.append(rec)
    if recs and recs[-1].pop('_ends_full', False) and N is not None:
        recs[-1]['continues_on'] = N
    for r in recs:
        r.pop('_ends_full', None)
    where = (
        'start of the document'
        if after is None
        # read before the join adds to it
        else (
            f'"{_tail(elem_text(run, after))}" '
            + (f'on {PG(run, max(pp(run, after)))}' if pp(run, after) else '(page: not on this tag)')
        )
    )
    # write: each page's content, its index array, the elements, the reader's characters
    elem_of = {}
    new = []
    for kind, ms in units:
        pg0 = ms[0][0]
        el = new_elem(run, 'P', host, [m if p == pg0 else mcr(run, p, m) for p, m in ms], pg=pg0)
        new.append(el)
        for k in ms:
            elem_of[k] = el
    if joined_prev:
        set_kids(run, after, kids(run, after) + [mcr(run, p, m) for p, m in joined_prev])
        for k in joined_prev:
            elem_of[k] = after
    for g in grp:
        pno, page = g['page'], run.pages[g['page'] - 1]
        props = {
            'top': pikepdf.Dictionary(Type=pikepdf.Name('/Pagination'), Subtype=pikepdf.Name('/Header')),
            'bottom': pikepdf.Dictionary(Type=pikepdf.Name('/Pagination'), Subtype=pikepdf.Name('/Footer')),
        }
        out = []
        sp_open = {s['bdc']: s['ops'][0] for s in g['spans'].values()}
        sp_close = {s['emc'] for s in g['spans'].values()}
        for idx, ins in enumerate(g['ops']):
            if idx in sp_open:  # the new run goes around the publisher's span, its BDC through its EMC (review 04)
                o0 = sp_open[idx]
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/P'), pikepdf.Dictionary(MCID=g['p_ops'][o0])], pikepdf.Operator('BDC')
                    )
                    if o0 in g['p_ops']
                    else pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/Artifact'), props[g['art_ops'][o0]]], pikepdf.Operator('BDC')
                    ),
                    ins,
                ]
            elif idx in sp_close:
                out += [ins, pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC'))]
            elif idx in g['op_span']:
                out.append(ins)
            elif idx in g['p_ops']:
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/P'), pikepdf.Dictionary(MCID=g['p_ops'][idx])], pikepdf.Operator('BDC')
                    ),
                    ins,
                    pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')),
                ]
            elif idx in g['art_ops']:
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/Artifact'), props[g['art_ops'][idx]]], pikepdf.Operator('BDC')
                    ),
                    ins,
                    pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')),
                ]
            else:
                out.append(ins)
        page.obj.Contents = run.pdf.make_stream(pikepdf.unparse_content_stream(out))
        arr = pt_arr(run, pno) if '/StructParents' in page.obj else None
        if arr is None:
            arr = run.pdf.make_indirect(pikepdf.Array())
            page.obj.StructParents = pt_new_key(run, arr)
        while len(arr) < g['n_mcid']:
            arr.append(None)
        for idx, m in g['p_ops'].items():
            arr[m] = elem_of[(pno, m)]
        chars = run.PL.pages[pno - 1].chars
        for idx, m in g['p_ops'].items():
            for i in g['op_chars'][idx]:
                chars[i]['mcid'] = m
                chars[i]['tag'] = 'P'
                chars[i]['mcs'] = None
        for idx in g['art_ops']:
            for i in g['op_chars'][idx]:
                chars[i]['mcid'] = None
                chars[i]['tag'] = 'Artifact'
        run.RI.touch(pno)
    ks = kids(run, host)
    j = next((i for i, k in enumerate(ks) if same(k, after)), None) if after is not None else -1
    set_kids(run, host, ks[: j + 1] + new + ks[j + 1 :])
    for el in new:
        _index_add(run, el, host)
    if joined_prev:
        _index_add(run, after, run.parent_of[after.objgen])
    index_fresh(run)
    for k, r in enumerate(recs):  # the group's later pages are read after the page before them
        r['after'] = where if k == 0 else f'{PG(run, recs[k - 1]["page"])}'
        res['tagged'].append(r)
        ok(run, 'leftover text: untagged text on a page with no tags, tagged as paragraphs', r['paragraphs'])
        if r['decoration']:
            ok(run, 'leftover text: running heads and folios made decoration', len(r['decoration']))
    return [(p, m, after) for p, m in joined_prev or []] + [
        (p, m, elem_of[(p, m)]) for _kind, ms in units for p, m in ms
    ]


def _ran_to_margin(run: ApplyRun, prev_run, el):
    """True when the tagged block el is a paragraph whose last line on the page of prev_run (outside the bands) runs to its
    column's right edge: its paragraph goes on onto the next page."""
    if el is None or mapped(run, S(el)) != 'P':
        return False
    pno = prev_run[0]
    if not pno:
        return False
    pv = run.PL.pages[pno - 1].vis

    def body(c):
        return pv[1] + LT_TOP <= c['top'] <= pv[3] - LT_BOTTOM and c['text'].strip()

    own = [
        c
        for p_, sk, m in desc_runs(run, el, run.eff_pg.get(el.objgen))
        if p_ == pno and sk is None
        for c in run.RI.chars(pno, m)
        if body(c)
    ]
    if not own:
        return False
    last = max(own, key=lambda c: c['bottom'])
    line = [c for c in own if min(c['bottom'], last['bottom']) - max(c['top'], last['top']) > 0.05]
    x0, x1 = min(c['x0'] for c in line), max(c['x1'] for c in line)
    # the column's edge from its other lines (a line is not its own margin): the tagged lines that overlap this one across
    rows = collections.defaultdict(list)
    for c in run.PL.pages[pno - 1].chars:
        if (
            c.get('mcid') is not None
            and body(c)
            and not min(c['bottom'], last['bottom']) - max(c['top'], last['top']) > 0.05
        ):
            rows[round(c['top'])].append(c)
    edges = [
        max(c['x1'] for c in r) for r in rows.values() if min(c['x0'] for c in r) < x1 and x0 < max(c['x1'] for c in r)
    ]
    return bool(edges) and x1 >= max(edges) - LT_SHORT


def op_adopt_orphans(run: ApplyRun, spec):
    """Marked content that no tag owns, on pages the work order names as real content (notes, bibliography, body text):
    added to the tree as P elements. A text follows the tagged text drawn just before it when the page confirms that place
    (#227, B1.4: lib/orphans.py, a footnote's text after its number); any other goes, in the order it is drawn on the page, right after
    the last block on that page (or on an earlier page) that already holds tagged content. Lines are joined into one P until a line ends
    short of the right margin, which is where a paragraph ends."""
    reindex(run)
    LAST = {}  # #167: the last element on each page, one walk for the step, not one per page

    def anchor_for(pno):
        if 'map' not in LAST:
            LAST['map'] = last_on_pages(run)
        if run.TREE_CHECK and _og(LAST['map'].get(pno)) != _og(last_on_pages(run).get(pno)):
            _stale(run, f'the kept last-on-page map differs (page {pno})')
        return block_of(run, LAST['map'].get(pno))

    def held(e, anc):
        """The place stands in a contents page, a table, an index, a picture or a list, whose own steps decide what they hold (a note in one
        is a place like any other)."""
        host, x, inside = run.parent_of[anc.objgen], e, True
        while isinstance(x, pikepdf.Dictionary) and x.objgen in run.parent_of:
            t = mapped(run, S(x))
            if (
                t in ('TOC', 'TOCI', 'Table', 'Index')
                or inside
                and t in ('L', 'LI', 'LBody', 'Figure', 'Formula')
                and S(host) != 'Note'
            ):
                return True
            if x.objgen == host.objgen:
                inside = False
            x = run.parent_of[x.objgen]
        return False

    SEEN = {}  # {'pdf': the source, opened once, and only when a page needs it}

    def drawn(pno, tagged, by, res):
        """{a tagged mark without printed characters, or a form's own marked picture: the box of what it draws, or None}: the characters
        don't show where a picture stands. A mark that holds only spaces and draws nothing stays a text."""
        out = {m: None for m in tagged if not any(c['text'].strip() for c in by.get(m) or [])}
        if not out and not any(x.get('/Subtype') == '/Form' for x in (res.get('/XObject') or {}).values()):
            return out
        if 'pdf' not in SEEN:
            import pdfplumber

            SEEN['pdf'] = pdfplumber.open(run.READ)
        p = SEEN['pdf'].pages[pno - 1]
        for o in (*p.images, *p.rects, *p.lines, *p.curves):
            m = o.get('mcid') if o.get('mcs') is None else (o['mcs'], o.get('mcid'))
            if m is None or not isinstance(m, tuple) and m not in out:
                continue
            b, w = (o['x0'], o['top'], o['x1'], o['bottom']), out.get(m)
            out[m] = b if w is None else (min(w[0], b[0]), min(w[1], b[1]), max(w[2], b[2]), max(w[3], b[3]))
        p.close()
        return {m: b for m, b in out.items() if b is not None or not by.get(m)}

    def place(pno, a, ms, seq, by, tagged, art):
        """The block the runs ms follow, or None: the page confirms it, and nothing the page prints before them is read after them."""
        if a is None or not orphans.fits(a, ms, seq, by, tagged, art):
            return None
        anc = block_of(run, run.owner[(pno, a)])
        if anc is None or held(run.owner[(pno, a)], anc):
            return None
        els = {n.objgen: i for i, (n, _) in enumerate(all_elems(run))}
        end, stack, at = 0, [anc], {m: i for i, m in enumerate(seq)}
        while stack:  # the block's own text: none of it is drawn after ms, or on a later page
            n = stack.pop()
            end = max(end, els.get(n.objgen, 0))
            if any(
                p_ > pno or p_ == pno and at.get(m_, -1) > at[ms[-1]]
                for p_, m_ in own_mcids(run, n, run.eff_pg.get(n.objgen))
                if p_
            ):
                return None
            stack += [k for k in kids(run, n) if is_elem(run, k)]
        # a note's text stays at its number, wherever a picture is read
        later = [
            m
            for m in tagged
            if els.get(run.owner[(pno, m)].objgen, 0) > end and not (m in art and orphans.beside(a, ms, by))
        ]
        return None if orphans.crossed(ms, later, by, art) else anc

    def adopt(pno, anc, paras):
        host = run.parent_of[anc.objgen] if anc is not None else run.DOC
        new = [new_elem(run, 'P', host, list(ms), pg=pno) for ms in paras]
        ks = kids(run, host)
        j = next((i for i, k in enumerate(ks) if anc is not None and same(k, anc)), len(ks) - 1)
        set_kids(run, host, ks[: j + 1] + new + ks[j + 1 :])
        for el, ms in zip(new, paras):
            for m in ms:
                run.owner[(pno, m)] = el
        for el in new:
            _index_add(run, el, host)  # #167: the new paragraphs indexed, not the whole tree walked again
        index_fresh(run)
        return new

    for rule in spec:
        label = rule.get('label', 'orphan content')
        for pno in pages_named(rule['pages']):
            # only the page's own marked content, never a form XObject's
            pres = _inherited(run.pages[pno - 1], '/Resources') or {}
            seq = list(
                dict.fromkeys(
                    m_
                    for m_ in (
                        tagfix.bdc_mcid(ins.operands, pres)
                        for ins in pikepdf.parse_content_stream(run.pages[pno - 1], 'BDC')
                    )
                    if m_ is not None
                )
            )
            in_stream, order, by, forms = set(seq), [], collections.defaultdict(list), False
            for c in run.PL.pages[pno - 1].chars:
                m = c.get('mcid')
                if m is None:
                    continue
                forms = forms or c.get('mcs') is not None  # marked text in a form: its place on the page isn't in seq
                if m not in in_stream:
                    continue
                if m not in by and (pno, m) not in run.owner:
                    order.append(m)
                by[m].append(c)
            if not order:
                continue
            right = max(c['x1'] for m in order for c in by[m])
            tagged = {m for m in seq if (pno, m) in run.owner}
            placed, rest, n_in = [], [], 0
            found = orphans.segments(seq, by, tagged) if tagged and not forms else []
            art = drawn(pno, tagged, by, pres) if any(a is not None for a, _ in found) else {}
            for a, ms in found:
                anc = place(pno, a, ms, seq, by, tagged, art)
                (placed if anc is not None else rest).append((anc, ms))
            for anc, ms in placed:
                n_in += len(adopt(pno, anc, orphans.paragraphs(ms, by, right)))
            if placed:
                LAST.pop('map', None)
            #   ^ a page with no confirmed place keeps all its text in the order it is drawn, joined over the tagged text between
            paras = (
                [x for _, ms in rest for x in orphans.paragraphs(ms, by, right)]
                if placed
                else orphans.paragraphs(order, by, right)
            )
            if paras:
                anc = None
                q = pno
                while anc is None and q >= 1:
                    anc = anchor_for(q)
                    q -= 1
                new = adopt(pno, anc, paras)
                if 'map' in LAST:
                    LAST['map'][pno] = new[-1]  # they are the last on their page (inserted after its anchor)
            ok(run, f'orphans: adopted as paragraphs ("{label}")', n_in + len(paras))
            run.log.setdefault('adopted', []).append(
                {
                    'page': pno,
                    'label': label,
                    'runs': len(order),
                    'paragraphs': n_in + len(paras),
                    'first': norm_ws(''.join(c['text'] for c in by[order[0]])),
                    **({'unclear': len(paras)} if paras and (tagged or forms) else {}),
                }
            )
    if SEEN:
        SEEN['pdf'].close()
