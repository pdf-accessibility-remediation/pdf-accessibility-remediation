"""apply_text.py: the characters of runs and tags, and the pages and boxes they stand on.

GT(run, chars)                   the characters as one readable text
elem_chars(run, el), elem_gaptext(run, el)    a tag's characters; its text
desc_runs(run, el, page)         every marked run under a tag
pages_of(run, el, page), box_of(run, el, page)    where a tag stands
"""

import collections, json, os

import pikepdf

from lib import gaptext, glyphtext, headgroups, hyphens, langreq
from lib.apply_run import ApplyRun, obj, ok
from lib.apply_tree import is_elem, kids, run_of


def setup(run: ApplyRun) -> None:
    run._HIDDEN = set()  # (page, MCID): text this run hid from screen readers (a running head, text off the page)


def runs_by_key(run: ApplyRun, pno, keep=None):
    """{(page, stream, MCID): its characters in page order} for page pno: the band rules' runs, page and form apart (#166)."""
    by = collections.defaultdict(list)
    for c in run.PL.pages[pno - 1].chars:
        if c.get('mcid') is not None:
            k = (pno, c.get('mcs'), c['mcid'])
            if keep is None or keep(k):
                by[k].append(c)
    return by


def misfit(run: ApplyRun, pno, m):
    """Why a language place has fewer characters than it was found with (#227): the run was hidden earlier in this run, so
    there is nothing left to tag, or its characters really don't line up."""
    return (
        langreq.HIDDEN_WHY
        if (pno, m) in run._HIDDEN and not run_chars(run, pno, m)
        else 'the characters do not line up with the text'
    )


def ai_order(run: ApplyRun):
    """The AI's own work order: this one, or the one kept beside it when a person reviewed it. {} when that one isn't there."""
    try:
        return json.load(
            open(os.path.join(os.path.dirname(os.path.abspath(run.WO)), 'workorder.ai.json'), encoding='utf-8')
        )
    except (OSError, ValueError):
        return {} if run.wo.get('reviewed_by') else run.wo


def superseded(run: ApplyRun, what, o):
    """True (and counted as done) when o left the tree because the artifacts step hid its text as page furniture: a later
    decision on it (a retype of a running head the auto-tagger made a heading) is moot, never a rejection."""
    if o.objgen in run.JOINED:
        ok(run, f'{what}: not needed, its text is part of the heading it was joined to')
        return True
    if o.objgen not in run.HIDDEN_GONE:
        return False
    ok(run, f'{what}: not needed, its text is hidden as page furniture')
    return True


def GT(run: ApplyRun, cs):
    return gaptext.gap_text(cs, lambda pg: run.PL.pages[pg - 1].chars)


def elem_chars(run: ApplyRun, el, depth=0):
    """The element's characters, in content order (its own marked content, then its children's)."""
    if depth > 30:
        return []
    pg = run.eff_pg.get(el.objgen)
    out = []
    for k in kids(run, el):
        if is_elem(run, k):
            out += elem_chars(run, k, depth + 1)
            continue
        r = run_of(run, k, pg)  # #166: page and form runs, each from its own stream; marked content with no
        if r and r[0]:
            out += run.RI.chars_at(*r)  #   page in the tag tree can't be found: no characters
    return out


def elem_gaptext(run: ApplyRun, el):
    return GT(run, elem_chars(run, el))


spoken_matches_print = hyphens.spoken_matches_print  # sponsor rule 1, one copy for apply.py and verify.py (#176)


def group_lines(run: ApplyRun):
    """The tags a person made headings, many in one step. A choice names a heading in the same paragraph as its text by its paragraph: the heading is a new
    tag, and the paragraph isn't one of them, before the two are separated or after."""
    joined = {r['obj'] for g in run.wo.get('heading_groups') or [] for r in g['lines'] if r.get('cut')}
    return {obj(run, o).objgen for o in headgroups.retypes(run.wo) if o not in joined} | {
        h.objgen for h in run.SPLIT_HEADS.values()
    }


def _same_line(run: ApplyRun, r):
    o = obj(run, r['obj'])
    cs = [c for c in elem_chars(run, o) if c['text'].strip() and c['pg'] == r['page']]
    t = elem_gaptext(run, o)
    return bool(cs) and headgroups.alike({'text': t, **headgroups.spot(t, cs, run.PL.pages[r['page'] - 1])}, r)


def glyph_in_text_figure(run: ApplyRun, o, pg):
    """#125: True when Figure o on page pg draws a tiny image (<=18 pt) sitting inline with running text."""
    rs = {(sk, m) for p, sk, m in desc_runs(run, o, run.eff_pg.get(o.objgen)) if p == pg}
    ims = [i for i in run.PL.pages[pg - 1].images if (i.get('mcs'), i.get('mcid')) in rs]
    if not ims:
        return False
    box = [
        min(i['x0'] for i in ims),
        min(i['top'] for i in ims),
        max(i['x1'] for i in ims),
        max(i['bottom'] for i in ims),
    ]
    return glyphtext.is_glyph_in_text(box, run.PL.pages[pg - 1].chars)


def desc_runs(run: ApplyRun, n, pg=None, acc=None):
    """(page, stream, MCID) of every run under an element, its children included, page and form (#166)."""
    acc = [] if acc is None else acc
    if not isinstance(n, pikepdf.Dictionary):
        return acc
    pg = run.pidx[n.Pg.objgen] if '/Pg' in n else pg
    for k in kids(run, n):
        if is_elem(run, k):
            desc_runs(run, k, pg, acc)
            continue
        r = run_of(run, k, pg)
        if r is not None:
            acc.append(r)
    return acc


def desc_mcids(run: ApplyRun, n, pg=None, acc=None):
    """(page, mcid) of every run under an element, its children included, page and form (#166)."""
    out = [(p_, m) for p_, _sk, m in desc_runs(run, n, pg)]
    if acc is not None:
        acc += out
        return acc
    return out


def box_of(run: ApplyRun, el, pno):
    return box_of_all(run, [el], pno)


def box_of_all(run: ApplyRun, els, pno):
    """Bounding box (x0, top, x1, bottom) of the elements' text and images on one page, or None."""
    # #166: by stream
    rs = {(sk, m) for el in els for p, sk, m in desc_runs(run, el, run.eff_pg.get(el.objgen)) if p == pno}
    ids = {id(c) for sk, m in rs for c in run.RI.chars_at(pno, sk, m)}
    pts = [c for c in run.PL.pages[pno - 1].chars if id(c) in ids] + [
        i for i in run.PL.pages[pno - 1].images if (i.get('mcs'), i.get('mcid')) in rs
    ]
    if not pts:
        return None
    return (
        min(p['x0'] for p in pts),
        min(p['top'] for p in pts),
        max(p['x1'] for p in pts),
        max(p['bottom'] for p in pts),
    )


def run_chars(run: ApplyRun, pno, m):
    return run.RI.chars(pno, m)


def pages_of(run: ApplyRun, n, pg=None, acc=None):
    acc = set() if acc is None else acc
    if isinstance(n, int):
        acc.add(pg)
        return acc
    if not isinstance(n, pikepdf.Dictionary):
        return acc
    t = str(n.get('/Type'))
    if t == '/MCR':
        acc.add(run.pidx[n.Pg.objgen] if '/Pg' in n else pg)
        return acc
    if t == '/OBJR':
        return acc
    pg = run.pidx[n.Pg.objgen] if '/Pg' in n else pg
    for k in kids(run, n):
        pages_of(run, k, pg, acc)
    return acc


def pp(run: ApplyRun, n):
    return pages_of(run, n) - {None}
