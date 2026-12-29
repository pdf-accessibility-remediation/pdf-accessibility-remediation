"""apply_figures.py: figures: their alt text and captions, and pages with no tags at all that hold a drawing.

op_alt(run, spec)                alt text, or decoration, for each figure
op_captions(run, spec)           a caption tied to its figure
fix_page_figures(run)            an untagged page that holds a drawing becomes one Figure (lib/pagefig.py)
drop_figure_speech(run, …)       what a figure said goes once it is text or has a new alt text
"""

import collections

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page: it patches pdfplumber
import pdfplumber
import pikepdf

from lib import glyphtext, keptscans, linkalts, pagefig, plpages, strays, tagfix
from lib.apply_parts import detach_from, live_types, provably_empty, set_attr, struct_refs
from lib.apply_paths import PAINT_OPS, PATH_OPS
from lib.apply_run import PG, ApplyRun, _stale, guarded_step, obj, ok, reject
from lib.apply_tables import kept_caption, settle_tables
from lib.apply_text import box_of, desc_mcids, desc_runs, elem_chars, pages_of, pp, spoken_matches_print
from lib.apply_tree import (
    TEXT_OPS,
    S,
    _index_add,
    _index_drop,
    _og,
    all_elems,
    block_of,
    elem_text,
    index_fresh,
    is_container,
    is_elem,
    kids,
    last_on_pages,
    mapped,
    new_elem,
    norm_ws,
    reindex,
    same,
    set_kids,
    tree_set,
    without,
)


def setup(run: ApplyRun) -> None:
    run.FIGURES = {}  # {a tag that is a figure in the input: the tag}
    # review 06 H2: page scans intake kept as figures (lib/keptscans.py)
    run.KEPT_SCANS = keptscans.from_intake(run.SRC)
    # #227, B1.1: pages whose OCR text a person asked for (lib/prepinput.py)
    run.RESTORED_PAGES = {r_['page']: r_ for r_ in (run.PREPARED.rows if run.PREPARED else ())}
    # #227: pages whose text intake found unusable: their page scan isn't hidden on the AI's word (op_artifacts)
    run.UNREADABLE = keptscans.unreadable(run.SRC)
    run.CLAIMED = set()
    run.REFS = {}
    run.FIGS = FigureMap(run)
    run.PF_LAST = {}
    run._PF_TEXT = {}  # page -> pagefig.text_outside's answer on the original (SRC)


def figures_as_they_were(run: ApplyRun):
    now = live_types(run)
    run.FIGURES.update({e.objgen: e for e, _ in all_elems(run) if now(S(e)) == 'Figure'})


readable = linkalts.readable  # not a space or an invisible character, and one that a reader can say


def drawn_start(text, cs):  # what is printed, after a first letter that is only drawn ("H" as a picture, then "ello")
    t = text.strip()
    return any(t[:n].strip() and spoken_matches_print(t[n:], cs) for n in (1, 2))


def drop_figure_speech(run: ApplyRun, wait=()):
    """#227: a figure that a decision made text. A reader would say its old alt or spoken text and never the printed words, so the alt
    text goes, and so does a spoken text that isn't what is printed there (sponsor rule 1). A tag keeps both where most of its characters
    can't be read, or none is there (a drawn initial), and where they add only a drawn first letter to the print: the page can't replace
    them. wait: the tags that a later decision names."""
    now = live_types(run)
    for og, e in list(run.FIGURES.items()):
        if og in wait or og not in run.parent_of or now(S(e)) in ('Figure', 'Formula'):
            continue
        del run.FIGURES[og]
        gone = {}
        cs = [c for c in elem_chars(run, e) if c['text'].strip()]
        spoken = str(e.get('/ActualText', ''))
        if (
            2 * sum(map(readable, cs)) <= len(cs)
            or og not in run.SPOKEN_OF
            and drawn_start(spoken if spoken.strip() else str(e.get('/Alt', '')), cs)
        ):
            continue
        if '/ActualText' in e and og not in run.SPOKEN_OF and not spoken_matches_print(spoken, cs):
            gone['spoken'] = spoken
            del e['/ActualText']
        if '/Alt' in e:
            gone['alt'] = str(e.Alt)
            del e['/Alt']
        if gone:
            run.log.setdefault('figure_speech', []).append(
                {
                    'obj': f'{og[0]} {og[1]}',
                    'page': min(pages_of(run, e, run.eff_pg.get(og)) - {None}, default=None),
                    'type': now(S(e)),
                    **gone,
                }
            )
            ok(run, 'figure made text: its old alt or spoken text taken away')


def drop_late_figure_speech(run: ApplyRun):
    """Figures that a step after the retypes made text (a caption, a list item, a note). One made a Div only holds a picture and its caption."""
    now = live_types(run)
    drop_figure_speech(run, {og for og, e in run.FIGURES.items() if now(S(e)) == 'Div'})


def page_scan_figure(run: ApplyRun, o, pg):
    """The Figure's images cover PAGE_SCAN_AREA or more of the visible page: the audit's test for the figure it marks
    kept_by_picture_test (audit.py), so the guard applies to that figure only, not to another figure on the page. Images
    only, at the audit's rounding (keptscans.covers_page, review 11 L1): a Figure of a small image and page-wide text is
    not the page scan."""
    rs = {(sk, m) for p, sk, m in desc_runs(run, o, run.eff_pg.get(o.objgen)) if p == pg}  # #166: by stream
    ims = [i for i in run.PL.pages[pg - 1].images if (i.get('mcs'), i.get('mcid')) in rs]
    if not ims:
        return False
    return keptscans.covers_page(
        (
            min(i['x0'] for i in ims),
            min(i['top'] for i in ims),
            max(i['x1'] for i in ims),
            max(i['bottom'] for i in ims),
        ),
        run.PL.pages[pg - 1].vis,
    )


def op_alt(run: ApplyRun, spec):
    for it in spec:
        o = obj(run, it['obj'])
        if S(o) != 'Figure':
            reject(run, f'alt {it["obj"]}', 'not a Figure')
            continue
        # #168: it pointed only at a blank page image the tagger left out
        if o.objgen in run.STRAY_EMPTIED and not kids(run, o):
            reject(
                run,
                f'alt {it["obj"]}',
                'the figure holds nothing: its only reference pointed at no drawn content (removed)',
            )
            continue
        if run.KEPT_SCANS or run.RESTORED_PAGES:
            pg = run.eff_pg.get(o.objgen) or min((p for p, m in desc_mcids(run, o) if p), default=None)
            # the kept page scan itself (review 08 H1: not another figure on the
            if (pg in run.KEPT_SCANS or pg in run.RESTORED_PAGES) and page_scan_figure(run, o, pg):
                text = ''.join(c['text'] for c in run.PL.pages[pg - 1].chars)  # page): its alt must not copy
                kind, why = keptscans.alt_verdict(it['alt'], text)  # the page's text (rule 1)
                # copied: how many characters, for the report's order
                share, (longest, _), copied, _ = keptscans.copied_runs(it['alt'], text)
                # a person's addition or change stands; noted when it still copies as much (#227)
                own = glyphtext.is_person_decision(run.SIGNED, it)
                who = (
                    (keptscans.persons(it) if keptscans.still_copies(it['alt'], text) else None)
                    if own
                    else keptscans.decision(it, text)
                    if run.SIGNED.get('reviewed_by')
                    else None
                )
                if who:  # #227: a person kept, approved or wrote this very text: a note, not one to check
                    run.log.setdefault('alt_quotes_page_text', []).append(
                        {
                            'obj': it['obj'],
                            'page': pg,
                            'why': why,
                            'alt': it['alt'],
                            'decision': who[0],
                            'by': who[1],
                            'session': who[2],
                            'repeats': keptscans.repeats(share, longest),
                            'copied': copied,
                        }
                    )
                elif own:
                    pass
                # B1.1-6: the person said that the picture shows more than its text, so it never goes
                # without a
                elif kind == 'refused' and pg in run.RESTORED_PAGES:
                    # description: written, and listed to shorten
                    run.log.setdefault('alt_quotes_page_text', []).append(
                        {'obj': it['obj'], 'page': pg, 'why': why, 'alt': it['alt'], 'copied': copied, 'restored': True}
                    )
                elif kind == 'refused':
                    reject(
                        run,
                        f'alt {it["obj"]}',
                        f'alt text on the page scan of {PG(run, pg)} (Figure {it["obj"]}) refused: {why}; the figure is left without alt text for a person',
                    )
                    run.log.setdefault('alt_refused_copied_text', []).append(
                        {'obj': it['obj'], 'page': pg, 'why': why, 'alt': it['alt']}
                    )
                    continue
                elif kind == 'check':  # 102c: a short quoted phrase is written, and listed for a person
                    run.log.setdefault('alt_quotes_page_text', []).append(
                        {'obj': it['obj'], 'page': pg, 'why': why, 'alt': it['alt'], 'copied': copied}
                    )
        alt, spoken = (norm_ws(str(o.get(k, ''))) for k in ('/Alt', '/ActualText'))
        wrote = set_attr(run, it, '/Alt', pikepdf.String(it['alt']))
        ok(run, 'figure: alt text')
        # #227: a reader would say the old alt text, which stood in the spoken text too (one or two
        # characters: a drawn initial or a tiny glyph image, a letter of a word)
        if wrote and len(spoken) > 2 and spoken == alt != norm_ws(it['alt']) and o.objgen not in run.SPOKEN_OF:
            del o['/ActualText']
            ok(run, 'figure: old alt text taken out of its spoken text')
            run.log.setdefault('alt_speech', []).append(
                {
                    'obj': it['obj'],
                    'page': run.eff_pg.get(o.objgen) or min((p for p, m in desc_mcids(run, o) if p), default=None),
                    'spoken': spoken,
                }
            )


def pick_figure(run: ApplyRun, cap, cpg, figs):
    """On a page with several figures: the one figure right next to the caption (directly above or below, at most 40 pt
    away, overlapping it horizontally). None when no figure fits, when two fit about equally well, or when the caption
    sits inside a figure's area (a panel letter such as "a" or "b"): those stay with a person."""
    cb = box_of(run, cap, cpg)
    if cb is None:
        return None
    cand = []
    for f in figs:
        fb = box_of(run, f, cpg)
        if fb is None:
            continue
        if fb[0] < cb[2] and cb[0] < fb[2] and fb[1] < cb[3] and cb[1] < fb[3]:
            return None  # caption inside a figure
        if f.objgen in run.CLAIMED:
            continue
        overlap = min(fb[2], cb[2]) - max(fb[0], cb[0])
        if overlap <= 0.3 * min(fb[2] - fb[0], cb[2] - cb[0]):
            continue
        gap = cb[1] - fb[3] if fb[3] <= cb[1] + 3 else (fb[1] - cb[3] if fb[1] >= cb[3] - 3 else None)
        if gap is not None and gap <= 40:
            cand.append((gap, f))
    cand.sort(key=lambda x: x[0])
    if not cand or (len(cand) > 1 and cand[1][0] - cand[0][0] < 6):
        return None
    return cand[0][1]


@guarded_step('caption')
def tie_caption(run: ApplyRun, cap, wrapper_style):
    cpg = run.eff_pg.get(cap.objgen) or min((p for p, m in desc_mcids(run, cap) if p), default=None)
    if cpg is None:
        reject(run, f'caption {cap.objgen}', 'caption has no content on any page')
        return
    cap.S = pikepdf.Name('/Caption')
    par = run.parent_of[cap.objgen]
    ks = kids(run, par)
    i = next(j for j, k in enumerate(ks) if same(k, cap))
    prv = ks[i - 1] if i > 0 else None
    if is_elem(run, prv) and wrapper_style and S(prv) == wrapper_style:
        run._kept['index'] = None
        _index_drop(run, cap)  # #167: the index updated, not walked again
        prv.S = pikepdf.Name('/Div')
        detach_from(run, par, cap)
        tree_set(run, cap, '/P', prv)
        set_kids(run, prv, kids(run, prv) + [cap])
        _index_add(run, cap, prv)
        index_fresh(run)
        run.FIGS.moved(cap)
        ok(run, 'figure: caption tied (existing wrapper → Div)')
        return
    if figure_holder_for(run, prv, cap, cpg):
        run._kept['index'] = None
        _index_drop(run, cap)
        prv.S = pikepdf.Name('/Div')
        detach_from(run, par, cap)
        tree_set(run, cap, '/P', prv)
        set_kids(run, prv, kids(run, prv) + [cap])
        _index_add(run, cap, prv)
        index_fresh(run)
        run.FIGS.moved(cap)
        ok(run, 'figure: caption tied (figure holder just before it → Div)')
        if len(kids(run, prv)) > 2:
            run.log.setdefault('captions_grouped', []).append(
                {'page': cpg, 'figures': len(kids(run, prv)) - 1, 'caption': norm_ws(elem_text(run, cap))}
            )
        return
    fig = run.FIGS.on(cpg)
    if len(fig) == 1:
        f = fig[0]
    else:
        f = pick_figure(run, cap, cpg, fig) if fig else None
        if f is None:
            ok(run, 'figure: caption retyped only')
            run.log['deferred'].append({'page': cpg, 'what': 'caption', 'why': f'{len(fig)} figures on page'})
            return
        ok(run, 'figure: caption paired by position (several figures on the page)')
        run.log.setdefault('captions_paired', []).append({'page': cpg, 'caption': norm_ws(elem_text(run, cap))})
    run.CLAIMED.add(f.objgen)
    fpar = run.parent_of[f.objgen]
    blk = fpar if not (is_container(run, fpar) or S(fpar) == 'Document') else f
    bpar = run.parent_of[blk.objgen]
    anchor = next((j for j, k in enumerate(kids(run, bpar)) if same(k, blk)), len(kids(run, bpar)))
    run._kept['index'] = None
    _index_drop(run, f)
    _index_drop(run, cap)  # #167: the index updated, not walked again
    detach_from(run, fpar, f)
    detach_from(run, par, cap)
    if is_container(run, par) and not kids(run, par):
        gp = run.parent_of[par.objgen]
        _index_drop(run, par)
        detach_from(run, gp, par)
    div = new_elem(run, 'Div', bpar, [f, cap], pg=cpg)
    tree_set(run, f, '/P', div)
    tree_set(run, cap, '/P', div)
    ks2 = kids(run, bpar)
    if same(blk, f):
        j = None
    else:
        j = next((j for j, k in enumerate(ks2) if same(k, blk)), -1)
        if j == -1:
            # the figure sat inside the caption itself: the pair takes the caption's place
            j = min(anchor, len(ks2)) - 1
    set_kids(run, bpar, ks2 + [div] if j is None else ks2[: j + 1] + [div] + ks2[j + 1 :])
    _index_add(run, div, bpar)
    index_fresh(run)
    run.FIGS.moved(div)
    ok(run, 'figure: caption tied (figure moved out of its paragraph)')
    if not same(blk, f) and blk.objgen in run.parent_of:  # the paragraph that held the figure may now be empty
        if 'refs' not in run.REFS:
            run.REFS['refs'] = struct_refs(run)
        if provably_empty(run, blk, run.REFS['refs']):
            run._kept['index'] = None
            _index_drop(run, blk)
            set_kids(run, bpar, without(kids(run, bpar), blk))
            index_fresh(run)
            run.FIGS.moved(blk, gone=True)
            ok(run, 'figure: empty figure-holder paragraph removed (proven empty)')
            run.log.setdefault('empty_holders_removed', []).append({'page': cpg, 'tag': S(blk)})


def figure_holder_for(run: ApplyRun, prv, cap, cpg):
    """The element just before a caption is its figures' group when it holds nothing but Figures (no text or content of
    its own), those figures are on the caption's page, and the caption sits below them."""
    if (
        not is_elem(run, prv)
        or is_container(run, prv)
        or S(prv) in ('Document', 'Div', 'Figure')
        or mapped(run, S(prv)) in ('Figure', 'Table', 'L', 'TOC')
    ):
        return False
    ks = kids(run, prv)
    if not ks or not all(is_elem(run, k) and mapped(run, S(k)) == 'Figure' for k in ks):
        return False
    if any(k in prv for k in ('/Alt', '/ActualText')):
        return False
    if any(run.eff_pg.get(k.objgen) != cpg for k in ks):
        return False
    cb = box_of(run, cap, cpg)
    fbs = [box_of(run, k, cpg) for k in ks]
    if cb is None or any(b is None for b in fbs):
        return False
    return cb[1] >= max(b[3] for b in fbs) - 2


class FigureMap:
    """#167: {page: the Figures on it, in tree order}, made once per op_captions instead of a walk of every element per
    caption. A tie moves a figure (and its caption) under a new Div: moved() re-reads the pages of the Figures in that
    subtree from the kept index, and keeps the order they had (a figure moves only next to the block it sat in)."""

    def __init__(self, run: ApplyRun):
        self.run = run
        self.by, self.page = None, {}

    def build(self):
        self.by, self.page = collections.defaultdict(list), {}
        for e, _ in all_elems(self.run):
            if S(e) == 'Figure':
                self.by[self.run.eff_pg.get(e.objgen)].append(e)
                self.page[e.objgen] = self.run.eff_pg.get(e.objgen)

    def on(self, pg):
        if self.by is None:
            self.build()
        out = list(self.by.get(pg, ()))
        if self.run.TREE_CHECK and sorted(x.objgen for x in out) != sorted(
            e.objgen for e, _ in all_elems(self.run) if S(e) == 'Figure' and self.run.eff_pg.get(e.objgen) == pg
        ):
            # as a set: a figure moved out of its paragraph may come after one still in it (sands PDF 85),
            # and
            _stale(self.run, f'the kept figure map differs from a new walk (page {pg})')
        return out
        #   pick_figure doesn't depend on their order

    def moved(self, n, gone=False):
        if self.by is None:
            return
        stack = [n]
        while stack:
            e = stack.pop()
            if not is_elem(self.run, e):
                continue
            if S(e) == 'Figure' and e.objgen in self.page:
                old, new = self.page[e.objgen], (None if gone else self.run.eff_pg.get(e.objgen))
                if old != new or gone:
                    self.by[old] = [x for x in self.by[old] if x.objgen != e.objgen]
                    if not gone:
                        self.by[new].append(e)
                        self.page[e.objgen] = new
                    else:
                        self.page.pop(e.objgen, None)
            stack += [k for k in kids(self.run, e) if is_elem(self.run, k)]


def has_its_group(run: ApplyRun, el: pikepdf.Dictionary) -> bool:
    """Whether a tag is the caption of a table or list that stays: no decision about its style takes it out (those taken apart are gone by now)."""
    group = run.parent_of.get(el.objgen)
    return is_elem(run, group) and mapped(run, S(group)) in ('L', 'Table') and mapped(run, S(el)) == 'Caption'


def op_captions(run: ApplyRun, spec):
    reindex(run)
    run.FIGS.build()
    for cap in [e for e, _ in all_elems(run) if S(e) == spec['style'] and not has_its_group(run, e)]:
        tie_caption(run, cap, spec.get('wrapper_style'))
    kept_caption(run, 'caption', settle_tables(run, 'captions'))


def _page_inventory(page):
    """What a page draws, through its form XObjects: marked content, decoration, images, painted paths, and text shown
    painted or invisible (render mode 3: neither filled nor stroked, the usual hidden OCR layer). Mode 7 text is a
    clipping shape for what is painted next (e.g. map labels filled with a texture), so it counts as drawn."""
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
                    inv['mcid'] += 1  # named too (review 06 M1)
            elif op == 'q':
                gs.append(tr)
            elif op == 'Q':
                tr = gs.pop() if gs else tr
            elif op == 'Tr':
                tr = int(ops[0])
            elif op in PATH_OPS:
                path = True
            elif op == 'n':
                path = False
            elif op in PAINT_OPS and path:
                inv['paths'] += 1
                path = False
            elif op in TEXT_OPS:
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

    walk(page, strays._res(page), 0)  # inherited resources too, so a named property list resolves
    return inv


def _anchor_for(run: ApplyRun, pno):
    """The block holding the last tagged content on this page (climbing out of inline elements), or None. #167: from one
    map of the last element on each page, made once for fix_page_figures and updated as it wraps pages."""
    if 'map' not in run.PF_LAST:
        run.PF_LAST['map'] = last_on_pages(run)
    if run.TREE_CHECK and _og(run.PF_LAST['map'].get(pno)) != _og(last_on_pages(run).get(pno)):
        _stale(run, f'the kept last-on-page map differs (page {pno})')
    return block_of(run, run.PF_LAST['map'].get(pno))


PF_SKIP = ('tagged', 'blank')  # page_figure_check's answers that are not listed: nothing to wrap


def page_figure_check(run: ApplyRun, pno):
    """(why not, printed characters): why is None when the page would be wrapped whole as one Figure by fix_page_figures:
    nothing on it tagged or marked as decoration, no annotations, no hidden text layer, at least one image or painted path,
    and every visible character inside the drawing (lib/pagefig.py, #223 A2, review 02 M1). One test for fix_page_figures
    and the leftover-text step, which leaves such a page to it (review 02 L4). why is one of PF_SKIP when there is nothing
    to wrap."""
    page = run.pages[pno - 1]
    pc = run.PL.pages[pno - 1]
    if any(c.get('mcid') is not None or c.get('tag') == 'Artifact' for c in pc.chars + pc.images):
        return 'tagged', 0
    inv = _page_inventory(page)
    if inv['mcid'] or inv['artifact']:
        return 'tagged', 0  # something on it is tagged or decoration
    if not (inv['images'] or inv['paths'] or inv['text'] or inv['hidden_text']):
        return 'blank', 0
    if inv['hidden_text']:
        return (
            f'hidden text layer ({inv["hidden_text"]} text operators in render mode 3, e.g. OCR): the page is text, not a figure',
            0,
        )
    if page.obj.get('/Annots'):
        return f'has {len(page.obj.Annots)} annotation(s) (links)', 0
    if not (inv['images'] or inv['paths']):
        return 'only text is drawn (no image or path): real text, not a figure', 0
    if pno not in run._PF_TEXT:  # read from the original, so one answer per page for the run (review 04 L-g)
        with pdfplumber.open(run.READ, pages=[pno]) as one:
            run._PF_TEXT[pno] = pagefig.text_outside(one.pages[0])
    out, printed = run._PF_TEXT[pno]
    if out:
        return (
            f'{len(out):,} of {len(printed):,} printed characters lie outside the drawing: a page of text, not a figure'
        ), len(printed)
    return None, len(printed)


def fix_page_figures(run: ApplyRun):
    """A page on which nothing is tagged and nothing is marked as decoration, with no annotations, no hidden text layer,
    and at least one image or painted path (a full-page map, plate or cover) with every printed character inside it
    (page_figure_check) is wrapped whole in one Figure: one
    marked-content sequence around its content stream, with a bounding box, placed in reading order after the block
    holding the last tagged content before it (a paragraph that runs across the page goes first), or first in the
    Document when nothing comes before it. Nothing on the page is changed or removed. Alt text comes only from the
    work order (page_figures); without it the Figure has no alt and review.md asks a person to write one. A wrapped
    page's printed characters are read only through that alt text: the log counts them (review 02 D2)."""
    reindex(run)
    alts = {}
    for item in run.wo.get('page_figures') or []:
        try:
            alts[int(item['page'])] = str(item.get('alt') or '').strip()
        except Exception:
            reject(run, f'page_figures {item}', 'needs a page number')
    res = run.log['page_figures'] = {'wrapped': [], 'left': []}
    for pno in range(1, len(run.pages) + 1):
        page = run.pages[pno - 1]
        pc = run.PL.pages[pno - 1]
        why, printed = page_figure_check(run, pno)
        if why in PF_SKIP:
            continue
        inv = _page_inventory(page)
        if why:
            res['left'].append({'page': pno, 'label': run.labels.get(pno), 'why': why})
            if pno in alts:
                reject(run, f'page_figures {PG(run, pno)}', f'page not wrapped: {why}')
            continue
        with pdfplumber.open(run.READ, pages=[pno]) as one:
            pg = one.pages[0]
            L, T, R, B = (float(v) for v in pg.mediabox)
            objs = pg.chars + pg.images + pg.rects + pg.lines + pg.curves
            if not objs:
                objs = [{'x0': L, 'x1': R, 'top': T, 'bottom': B}]  # e.g. only a shading: the whole page
            x0 = max(L, min(o['x0'] for o in objs))
            x1 = min(R, max(o['x1'] for o in objs))
            top = max(T, min(o['top'] for o in objs))
            bot = min(B, max(o['bottom'] for o in objs))
            bbox = pikepdf.Array([round(float(v), 2) for v in plpages.in_pdf(pg, x0, top, x1, bot)])
        c = page.obj.Contents
        data = b'\n'.join(x.read_bytes() for x in c) if isinstance(c, pikepdf.Array) else c.read_bytes()
        page.obj.Contents = run.pdf.make_stream(b'/Figure <</MCID 0>> BDC\n' + data + b'\nEMC\n')
        anc, q = None, pno - 1
        while anc is None and q >= 1:
            anc = _anchor_for(run, q)
            q -= 1
        host = run.parent_of[anc.objgen] if anc is not None else run.DOC
        extra = {'A': pikepdf.Dictionary(O=pikepdf.Name('/Layout'), BBox=bbox, Placement=pikepdf.Name('/Block'))}
        if alts.get(pno):
            extra['Alt'] = pikepdf.String(alts[pno])
        fig = new_elem(run, 'Figure', host, [0], pg=pno, **extra)
        ks = kids(run, host)
        if anc is None:
            set_kids(run, host, [fig] + ks)
        else:
            j = next(i for i, k in enumerate(ks) if same(k, anc))
            set_kids(run, host, ks[: j + 1] + [fig] + ks[j + 1 :])
        for o in pc.chars + pc.images:
            o['mcid'] = 0
        run.RI.touch(pno)
        _index_add(run, fig, host)
        index_fresh(run)  # #167: the new Figure indexed, not the whole tree walked again
        if 'map' in run.PF_LAST:
            run.PF_LAST['map'][pno] = fig  # nothing else on its page was tagged
        res['wrapped'].append(
            {
                'page': pno,
                'label': run.labels.get(pno),
                'alt': bool(alts.get(pno)),
                'after': 'start of the document'
                if anc is None
                else f'"{norm_ws(elem_text(run, anc))[-50:]}" '
                + (f'on {PG(run, max(pp(run, anc)))}' if pp(run, anc) else '(page: not on this tag)'),
                'objects': {k: inv[k] for k in ('images', 'paths', 'text')},
                'printed_chars': printed,
            }
        )
        ok(run, 'figure: whole page wrapped as one Figure')
        if alts.get(pno):
            ok(run, 'figure: alt text from the work order (page figure)')
    for p in alts:
        if not any(w['page'] == p for w in res['wrapped']) and not any(l['page'] == p for l in res['left']):
            reject(
                run,
                f'page_figures {PG(run, p)}',
                'page has tagged content or decoration (or nothing drawn); not wrapped',
            )
