"""apply_tree.py: the tag tree of the PDF that apply.py works on: reading it, writing it, and the index kept of it.

    apply_tree.setup(run)                the tree repaired (lib/strays.py) and indexed, before any step reads it
    kids(run, el), is_elem(run, k), S(el)    what an element holds, and what it is
    tree_set(run, n, key, value)         the only way to write /K /P /Pg /Type /MCID /Stm: it marks the kept index as out of date
    reindex(run), all_elems(run)         run.eff_pg, run.parent_of and run.owner as the tree is now; every element with its parent
    pt_set(run, page, mcid, el)          an entry of the tag-tree index in the PDF (the ParentTree)

The index is kept between steps and made again only after a write. The check mode (APPLY_TREE_CHECK=1: always in pytest and
tools/regression.py, never in production runs) walks the tree again whenever a kept index is about to be used, and compares
by objgen; on any difference, or an element stored as a direct object (objgen (0, 0), which objgen can't tell apart), it prints
the marker line and stops with TreeIndexStale (lib/apply_run.py), a BaseException, so no `except Exception` can swallow it. The
kept result is what is returned either way.
"""

import collections, re

import pikepdf

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page: it patches pdfplumber
import pdfplumber
from lib import prepinput, readorder, settings, strays, support, tagfix
from lib.apply_run import ApplyRun, _stale, ok

# Every write of a key the index reads goes through tree_set(). /P too, although the index never reads /P (parent_of comes from
# the walk): conservative on purpose, don't remove it to save a walk
TREE_KEYS = ('/K', '/P', '/Pg', '/Type', '/MCID', '/Stm')
GROUPING = readorder.GROUPING
# tags inside a line of text, and what a tag is read as instead of its characters
CT_INLINE = {'Span', 'Link', 'Reference', 'Quote', 'Code'}
CT_SPOKEN = ('/ActualText', '/Alt', '/E')
BLOCK_PARENTS = {'Document', 'Div', 'Sect', 'Art', 'Part', 'NonStruct', 'BlockQuote', 'Note'}
TEXT_OPS = {'Tj', 'TJ', "'", '"'}  # the operators that draw text
# why a damaged tree stops the run: the words of audit.py, which a run with a saved audit or a direct call of apply.py doesn't pass
LOOP = 'the tags lead back to a tag that they stand in, so they have no end; a person must repair the tag tree'


def setup(run: ApplyRun) -> None:
    prepinput.stop_at_index_loop(run.pdf, 'apply')  # first: every step from here on reads the index
    run._KC = {'on': False, 'v': None, 'kids': {}, 'mci': {}}  # what kids_kept keeps
    run.TREE_V = 0  # raised by every write to the tree (tree_set)
    run.ELEMS_UNTYPED = _elems_untyped(run)
    # what the RoleMap makes of a type: is_container() reads it, so that InDesign's Story or Article counts as a container
    run.RMAP = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (run.st.get('/RoleMap') or {}).items()}
    # fix_root() makes sure there is exactly one
    run.DOC = next((k for k in kids(run, run.st) if is_elem(run, k) and S(k) == 'Document'), None)
    # objgen -> the element's page, and its parent; (page, MCID) -> the element that owns the run
    run.eff_pg, run.parent_of, run.owner = {}, {}, {}
    # (page, MCID) -> [(element, form XObject)]: text drawn inside a form, named by /MCR … /Stm (#165). Kept apart from owner,
    # which every other step reads: only the language path and its checks use it (review 09, R3)
    run.fowner = {}
    run.TREE_CHECK = settings.is_one('APPLY_TREE_CHECK')
    if run.TREE_CHECK:
        run.log['tree_check'] = True  # the run's own evidence that it ran checked (review 06 S4); not in record.json
    run._PARSED = {}  # objgen of a page or form -> (its bytes, its instructions)
    run._kept = {'index': None, 'elems': None}  # the TREE_V that the index and the list of elements were made at
    run._elems = []
    run._NTC = {}  # objgen of a number tree -> {key: (leaf, index of the value)}
    # (page, stream, MCID) where a new part of a joined heading begins (op_join): its words are not one word with those before
    run.JOIN_STARTS = set()
    run.FORM_RUNS = {}
    # #168: the tag tree's references to nothing (lib/strays.py): removed before any step reads the tree, with the index slot
    # each named; an element left with nothing goes in fix_empty_tags (its blockers and report). Runs on every book: a saved
    # intake made before #168, and a publisher's tree with the same fault (sands), are repaired here too.
    found = strays.repair(run.pdf, empties='leave')
    run.STRAY_EMPTIED = set(tuple(x) for x in found.pop('emptied'))
    run.log['strays'] = found
    if found['removed']['page_kids']:
        ok(run, 'tag tree: references to page text that is not drawn there removed', found['removed']['page_kids'])
    if found['removed']['stm_kids']:
        ok(run, 'tag tree: references into forms that draw no such text removed', found['removed']['stm_kids'])
    reindex(run)
    run.SEC = run.wo.get('sections', {})
    run.NOTES = prange(run, 'notes_pages')
    run.TOC_PAGES = set(run.SEC.get('toc_pages', []))
    run.INDEX_FROM = run.SEC.get('index_from', 10**9)


# ------------------------------------------------------------------ tree helpers
def _kids(n):
    # #220: indexing reads the same items as list(k) at a fraction of pikepdf's per-call iterator cost
    k = n.get('/K')
    return [] if k is None else ([k[i] for i in range(len(k))] if isinstance(k, pikepdf.Array) else [k])


# Round 21 (apply's slowdown with #176's line-end step: dwellings read the same large /K arrays about 52,000 more times):
# while _KC['on'] (op_hyphens, fix_language_parts and the moves of sections and figures only, see kids_kept), an element's kids and its run positions
# (mc_entry_index) are read once and kept until the next write to the tag tree. Every such write goes through tree_set,
# which raises TREE_V (the rule the kept index already relies on), and a kept answer is used only while TREE_V is the one
# it was read at; a direct object (objgen (0, 0)) is never kept. kids() hands out a copy, so a caller may change its list.


def _kc_fresh(run: ApplyRun):
    if run._KC['v'] != run.TREE_V:
        run._KC['v'] = run.TREE_V
        run._KC['kids'].clear()
        run._KC['mci'].clear()


def kids(run: ApplyRun, n):
    if run._KC['on'] and getattr(n, 'objgen', (0, 0)) != (0, 0):
        _kc_fresh(run)
        c = run._KC['kids'].get(n.objgen)
        if c is None:
            c = run._KC['kids'][n.objgen] = _kids(n)
        elif run.TREE_CHECK and [_kog(x) for x in c] != [_kog(x) for x in _kids(n)]:
            _stale(run, 'a kept /K differs from a new read')
        return list(c)
    return _kids(n)


def _kog(x):
    return (
        x.objgen
        if isinstance(x, pikepdf.Object) and x.objgen != (0, 0)
        else (x.unparse() if isinstance(x, pikepdf.Object) else x)
    )


class kids_kept:
    """with kids_kept(run): kids() and mc_entry_index() keep their answers until the next tag-tree write (round 21)."""

    def __init__(self, run: ApplyRun):
        self.run = run

    def __enter__(self):
        self.was = self.run._KC['on']
        self.run._KC['on'] = True

    def __exit__(self, *a):
        kept = self.run._KC
        kept['on'] = self.was
        kept['v'] = None
        kept['kids'].clear()
        kept['mci'].clear()


# The tag-tree index (reindex(), all_elems() below) is kept between steps and walked again only after a write to the tree
# (#93 (improve performance: home and batch pages, first-time "Review Again", and PDF pipeline step timing), Part 3, C2).
# Every write of a key the index reads goes through tree_set(), which raises TREE_V first (so a write that fails halfway
# still makes the next call walk again). tests/test_apply_tree_writes.py fails on any other write of these keys it can
# read in this file; a write with a computed key is left to the check mode (APPLY_TREE_CHECK=1, below).


def tree_set(run: ApplyRun, n, key, value):
    """The one way to write a key of TREE_KEYS on a tag-tree object: marks the kept index stale, then writes."""
    if key not in TREE_KEYS:
        raise ValueError(f'tree_set: {key} is not a tag-tree key')
    run.TREE_V += 1
    n[key] = value


def set_kids(run: ApplyRun, n, lst):
    tree_set(run, n, '/K', pikepdf.Array(lst))


# #220: pikepdf's Dictionary.get() is slow on a missing key (about 15 µs, against under 1 µs for `in`), and a publisher's
# tag tree often leaves /Type out of every element. _type(k) is k.get('/Type') for the dictionary k, read with an `in` test
# first on a book whose first elements mostly have no /Type (ELEMS_UNTYPED), so is_elem, is_mcr and is_objr give the same
# answers either way; only the time differs (an MCR or OBJR is a direct dictionary and keeps the plain get()).
def _elems_untyped(run: ApplyRun):
    stack, n, miss, looked = [run.st], 0, 0, 0
    while stack and n < 64 and looked < 2000:
        for x in _kids(stack.pop()):
            looked += 1
            if isinstance(x, pikepdf.Dictionary) and x.is_indirect and '/S' in x:
                n += 1
                miss += '/Type' not in x
                stack.append(x)
            if n >= 64 or looked >= 2000:
                break
    return miss * 2 > n


def _type(run: ApplyRun, k):
    return k.get('/Type') if not (run.ELEMS_UNTYPED and k.is_indirect) or '/Type' in k else None


def is_elem(run: ApplyRun, k):
    return isinstance(k, pikepdf.Dictionary) and str(_type(run, k)) not in ('/MCR', '/OBJR')


def same(a, b):
    return isinstance(a, pikepdf.Dictionary) and isinstance(b, pikepdf.Dictionary) and a.objgen == b.objgen


def without(ks, el):
    """[k for k in ks if not same(k, el)] (#220): for an indirect dictionary el only el itself carries its object number, so
    one compare per kid does; a direct el keeps the full same() test."""
    if isinstance(el, pikepdf.Dictionary) and el.objgen != (0, 0):
        g = el.objgen
        return [k for k in ks if getattr(k, 'objgen', None) != g]
    return [k for k in ks if not same(k, el)]


class KidSets:
    """#159 (scale check): "is el one of par's kids?" (`any(same(k, el) for k in kids(par))`) from a set of each parent's
    kid objgens, made once per parent instead of a list rebuilt and scanned for every element: quadratic on a flat book
    (15,000 P under Document: 122 s of a 379 s apply). drop() keeps a parent's set right after one kid is removed."""

    def __init__(self, run: ApplyRun):
        self.run = run
        self.sets = {}

    def has(self, par, el):
        # review 31: a direct object has no objgen of its own
        if par.objgen == (0, 0) or (isinstance(el, pikepdf.Dictionary) and el.objgen == (0, 0)):
            return any(same(k, el) for k in kids(self.run, par))
        s_ = self.sets.get(par.objgen)
        if s_ is None:
            s_ = self.sets[par.objgen] = {k.objgen for k in kids(self.run, par) if isinstance(k, pikepdf.Dictionary)}
        return isinstance(el, pikepdf.Dictionary) and el.objgen in s_

    def drop(self, par, el):
        if not any(same(k, el) for k in kids(self.run, par)):
            self.sets.get(par.objgen, set()).discard(el.objgen)


def S(n):
    return str(n.get('/S', '')).lstrip('/')


def is_objr(run: ApplyRun, k):
    return isinstance(k, pikepdf.Dictionary) and str(_type(run, k)) == '/OBJR'


def is_mcr(run: ApplyRun, k):
    return isinstance(k, pikepdf.Dictionary) and str(_type(run, k)) == '/MCR'


# An MCR with /Stm points into a Form XObject: its MCID is numbered inside that form, not the page,
# so it must never be keyed as a page MCID (it would collide with the page's own marked content).
def is_pmcr(run: ApplyRun, k):
    return is_mcr(run, k) and '/Stm' not in k


def new_elem(run: ApplyRun, stype, parent, K, pg=None, **extra):
    d = pikepdf.Dictionary(Type=pikepdf.Name('/StructElem'), S=pikepdf.Name('/' + stype), P=parent, K=pikepdf.Array(K))
    if pg is not None:
        tree_set(run, d, '/Pg', run.pages[pg - 1].obj)
    for k, v in extra.items():
        d['/' + k] = v
    return run.pdf.make_indirect(d)


def mcr(run: ApplyRun, pg, m):
    return pikepdf.Dictionary(Type=pikepdf.Name('/MCR'), Pg=run.pages[pg - 1].obj, MCID=m)


def mapped(run: ApplyRun, t):
    seen = set()
    while t in run.RMAP and t not in seen:
        seen.add(t)
        t = run.RMAP[t]
    return t


def is_container(run: ApplyRun, n):
    return S(n) in GROUPING or mapped(run, S(n)) in GROUPING


def _index_into(run: ApplyRun, eff, par_of, own, fown=None):
    """The first walk of the whole tree (setup), and each one after a write. A tree that leads back to itself stops the run here."""
    # the last: the tags that it stands in. Every loop leads through a tag with an object number of its own
    stack = [(k, run.st, None, frozenset({run.st.objgen})) for k in kids(run, run.st) if is_elem(run, k)]
    while stack:
        n, par, pg, above = stack.pop()
        if n.objgen != (0, 0):
            if n.objgen in above:
                support.stop('apply', LOOP)
            above |= {n.objgen}
        pg = run.pidx[n.Pg.objgen] if '/Pg' in n else pg
        eff[n.objgen] = pg
        par_of[n.objgen] = par
        for k in kids(run, n):
            if isinstance(k, int):
                own[(pg, k)] = n
                continue
            if not isinstance(k, pikepdf.Dictionary):
                continue
            t = str(_type(run, k))  # read once: is_pmcr(), is_mcr() and is_elem() would each read it again
            if t == '/MCR':
                if '/Stm' not in k:
                    own[(run.pidx[k.Pg.objgen] if '/Pg' in k else pg, int(k.MCID))] = n
                elif fown is not None and isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
                    fown.setdefault(
                        (run.pidx[k.Pg.objgen] if '/Pg' in k and k.Pg.objgen in run.pidx else pg, int(k.MCID)), []
                    ).append((n, k.Stm))
            elif t != '/OBJR':
                stack.append((k, n, pg, above))


def _elems_walk(run: ApplyRun):
    out, stack = [], [(k, run.st) for k in reversed(kids(run, run.st)) if is_elem(run, k)]
    while stack:
        n, par = stack.pop()
        out.append((n, par))
        for k in reversed(kids(run, n)):
            if is_elem(run, k):
                stack.append((k, n))
    return out


def _parsed(run: ApplyRun, x):
    """The instructions of page or form x, as list(pikepdf.parse_content_stream(x)) gives them. Most steps read every page, so the answer is
    kept with the content's bytes and given again only while the bytes read now are the same. The list is the caller's own; the
    instructions in it are shared, and no step changes one (each builds new ones). The check mode parses again and compares."""
    o = x.obj if isinstance(x, pikepdf.Page) else x
    if o.objgen == (0, 0):
        return list(pikepdf.parse_content_stream(x))
    try:
        c = o if isinstance(o, pikepdf.Stream) else o.get('/Contents')
        data = tuple(s.read_bytes() for s in (c if isinstance(c, pikepdf.Array) else [c]))
    except Exception:
        return list(pikepdf.parse_content_stream(x))  # what can't be read is the parser's to report
    got = run._PARSED.get(o.objgen)
    if got is None or got[0] != data:
        got = run._PARSED[o.objgen] = (data, list(pikepdf.parse_content_stream(x)))
    elif run.TREE_CHECK and pikepdf.unparse_content_stream(got[1]) != pikepdf.unparse_content_stream(
        pikepdf.parse_content_stream(x)
    ):
        _stale(run, f'the kept instructions of object {o.objgen} differ from a new read')
    return list(got[1])


def _og(x):
    return x.objgen if x is not None else None


def _check_direct(run: ApplyRun, pairs):
    if any(n.objgen == (0, 0) for n, _ in pairs):
        _stale(run, 'a tag-tree element stored as a direct object')


def reindex(run: ApplyRun):
    if run._kept['index'] == run.TREE_V:
        if run.TREE_CHECK:
            e, p, o, f = {}, {}, {}, {}
            _index_into(run, e, p, o, f)

            def fo(d):
                return {k: sorted((_og(a), _og(b)) for a, b in v) for k, v in d.items()}

            if (
                e != run.eff_pg
                or {k: _og(v) for k, v in p.items()} != {k: _og(v) for k, v in run.parent_of.items()}
                or {k: _og(v) for k, v in o.items()} != {k: _og(v) for k, v in run.owner.items()}
                or fo(f) != fo(run.fowner)
            ):
                _stale(run, 'the kept tag-tree index differs from a new walk')
            _check_direct(run, _elems_walk(run))
        return
    run.eff_pg.clear()
    run.parent_of.clear()
    run.owner.clear()
    run.fowner.clear()
    _index_into(run, run.eff_pg, run.parent_of, run.owner, run.fowner)
    run._kept['index'] = run.TREE_V
    if run.TREE_CHECK:
        _check_direct(run, _elems_walk(run))


def all_elems(run: ApplyRun):
    if run._kept['elems'] == run.TREE_V:
        if run.TREE_CHECK:
            fresh = _elems_walk(run)
            if [(_og(n), _og(p)) for n, p in fresh] != [(_og(n), _og(p)) for n, p in run._elems]:
                _stale(run, 'the kept list of tag-tree elements differs from a new walk')
            _check_direct(run, fresh)
        return list(run._elems)
    run._elems[:] = _elems_walk(run)
    run._kept['elems'] = run.TREE_V
    if run.TREE_CHECK:
        _check_direct(run, run._elems)
    return list(run._elems)


# #167: the kept index updated for one change, instead of a whole walk after every item (2.8 s a walk on a 430-page form
# book). A step that changes the tree inside its loop removes the subtrees it moves or drops from the index, adds them back
# under their new parents, then calls index_fresh(). The check mode (APPLY_TREE_CHECK=1) still walks again and compares
# whenever the kept index is used, so a wrong update stops the run in tests. The element list (all_elems) is walked again
# when next asked for.
def _index_drop(run: ApplyRun, n):
    """Removes element n and everything under it from the kept index. Called before the tree changes, so the runs it reads
    are the ones the index holds for that subtree."""
    pr, fr = [k for ks in _subtree_runs(run, n) for k in ks], [k for ks in _subtree_runs(run, n, stm=True) for k in ks]
    gone, stack = set(), [n]
    while stack:
        e = stack.pop()
        if not is_elem(run, e) or e.objgen in gone:
            continue
        gone.add(e.objgen)
        run.eff_pg.pop(e.objgen, None)
        run.parent_of.pop(e.objgen, None)
        stack += [k for k in kids(run, e) if is_elem(run, k)]
    for key in pr:
        if key in run.owner and run.owner[key].objgen in gone:
            run.owner.pop(key)
    for key in fr:
        v = [x for x in run.fowner.get(key, []) if x[0].objgen not in gone]
        if v:
            run.fowner[key] = v
        else:
            run.fowner.pop(key, None)


def _subtree_runs(run: ApplyRun, n, stm=False):
    """The (page, MCID) keys under element n, as _index_into reads them: page runs, or with stm the /MCR … /Stm runs."""
    out, stack = [], [(n, run.eff_pg.get(n.objgen))]
    while stack:
        e, pg = stack.pop()
        if not is_elem(run, e):
            continue
        pg = run.pidx[e.Pg.objgen] if '/Pg' in e else pg
        ks = []
        for k in kids(run, e):
            if not stm and isinstance(k, int):
                ks.append((pg, k))
            elif not stm and is_pmcr(run, k):
                ks.append((run.pidx[k.Pg.objgen] if '/Pg' in k else pg, int(k.MCID)))
            elif stm and is_mcr(run, k) and isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
                ks.append((run.pidx[k.Pg.objgen] if '/Pg' in k and k.Pg.objgen in run.pidx else pg, int(k.MCID)))
            elif is_elem(run, k):
                stack.append((k, pg))
        out.append(ks)
    return out


def _index_add(run: ApplyRun, n, par):
    """Adds element n and everything under it to the kept index under parent par, as _index_into would walk them."""
    stack = [(n, par, run.eff_pg.get(par.objgen) if par is not None and par.objgen in run.eff_pg else None)]
    while stack:
        e, p_, pg = stack.pop()
        if not is_elem(run, e):
            continue
        pg = run.pidx[e.Pg.objgen] if '/Pg' in e else pg
        run.eff_pg[e.objgen] = pg
        run.parent_of[e.objgen] = p_
        for k in kids(run, e):
            if isinstance(k, int):
                run.owner[(pg, k)] = e
            elif is_pmcr(run, k):
                run.owner[(run.pidx[k.Pg.objgen] if '/Pg' in k else pg, int(k.MCID))] = e
            elif is_mcr(run, k) and isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
                run.fowner.setdefault(
                    (run.pidx[k.Pg.objgen] if '/Pg' in k and k.Pg.objgen in run.pidx else pg, int(k.MCID)), []
                ).append((e, k.Stm))
            elif is_elem(run, k):
                stack.append((k, e, pg))


def index_fresh(run: ApplyRun):
    """The kept index now matches the tree (after _index_drop / _index_add); the element list is walked again when asked."""
    run._kept['index'] = run.TREE_V
    run._kept['elems'] = None


def _index_without(run: ApplyRun, was, out):
    """The kept index and list of tags after the tags `out` left the tree, and nothing else changed: taken out of both instead of a walk of
    the whole tree. was: all_elems() from just before. A tag that stood in the tree twice, or has no object number, needs the walk."""
    gone, stack = set(), list(out)
    while stack:
        e = stack.pop()
        if e.objgen not in gone:
            gone.add(e.objgen)
            stack += [k for k in kids(run, e) if is_elem(run, k)]
    if (0, 0) in gone or sum(e.objgen in gone for e, _ in was) != len(gone):
        return reindex(run)
    for e in out:
        _index_drop(run, e)
    run._elems[:] = [x for x in was if x[0].objgen not in gone]
    run._kept['index'] = run._kept['elems'] = run.TREE_V


def last_on_pages(run: ApplyRun):
    """{page: the last element in tree order that owns a page run there}: one walk, for the anchors of a whole step."""
    out = {}
    for e, _ in all_elems(run):
        for p_, _m in own_mcids(run, e, run.eff_pg.get(e.objgen)):
            out[p_] = e
    return out


def block_of(run: ApplyRun, last):
    """The block holding element last (climbing out of inline elements), or None: anchor_for's climb."""
    if last is None:
        return None
    while last.objgen in run.parent_of and not (
        is_container(run, run.parent_of[last.objgen]) or S(run.parent_of[last.objgen]) in BLOCK_PARENTS
    ):
        last = run.parent_of[last.objgen]
    return last if last.objgen in run.parent_of else None


FORM_GEN = 'a form with a generation number other than 0'  # #166: no character's stream matches it (review 02, stage A)


def skey(f):
    """A form XObject's stream key, as lib/plumb_fix writes it on each character (`mcs`): its object number."""
    if f.objgen == (0, 0):
        return 'direct'  # review 10 F11: a form stored as a direct object, as lib/plumb_fix keys it (DIRECT)
    return f.objgen[0] if f.objgen[1] == 0 else FORM_GEN


def run_of(run: ApplyRun, k, pg):
    """(page, stream, MCID) of a content kid k under an element whose page is pg: an integer or a page /MCR (stream
    None), or an /MCR … /Stm (the form's key; its page is its /Pg, else the element's). None for anything else."""
    if isinstance(k, int):
        return (pg, None, k)
    if not is_mcr(run, k):
        return None
    if '/Stm' not in k:
        return (run.pidx[k.Pg.objgen] if '/Pg' in k else pg, None, int(k.MCID))
    if isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k and '/StmOwn' not in k:
        return (run.pidx.get(k.Pg.objgen) if '/Pg' in k else pg, skey(k.Stm), int(k.MCID))
    return None


def own_runs(run: ApplyRun, n, pg):
    """#166: the element's own runs, page and form (as (page, stream, MCID))."""
    return [r for r in (run_of(run, k, pg) for k in kids(run, n)) if r is not None]


def own_mcids(run: ApplyRun, n, pg, forms=True):
    """(page, MCID) of the element's own runs; forms=False: the page's own content only (steps that edit page content)."""
    return [(p_, m) for p_, sk, m in own_runs(run, n, pg) if forms or sk is None]


def kid_mcid(run: ApplyRun, el, k, pg):
    """The MCID of /K kid k of element el, if that kid is marked content on page pg, else None. An element may run across
    pages: an integer kid sits on the element's own page, an MCR on its /Pg (review 06, M1)."""
    epg = run.eff_pg.get(el.objgen)
    if isinstance(k, int):
        return k if epg == pg else None
    if is_pmcr(run, k) and (run.pidx[k.Pg.objgen] if '/Pg' in k else epg) == pg:
        return int(k.MCID)
    return None


def kid_key(run: ApplyRun, el, k, pg):
    """(stream, MCID) of /K kid k of element el when that kid is marked content on page pg, else None. stream is None for
    the page's own content and the form XObject's objgen for /MCR … /Stm (#165, review 09 R1): a form's MCID never matches
    a page MCID of the same number. An /Stm kid's page is its /Pg, else the element's page."""
    if isinstance(k, int) or is_pmcr(run, k):
        m = kid_mcid(run, el, k, pg)
        return None if m is None else (None, m)
    if is_mcr(run, k) and isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
        kp = run.pidx.get(k.Pg.objgen) if '/Pg' in k else run.eff_pg.get(el.objgen)
        return (k.Stm.objgen, int(k.MCID)) if kp == pg else None
    return None


def mc_entry_index(run: ApplyRun, el, pg, m, stream=None):
    """The index in el's /K of the kid for run m on page pg, in the page's content (stream None) or in a form (its objgen)."""
    if run._KC['on'] and el.objgen != (0, 0):  # round 21: every run's first position, read once per tree version; the
        _kc_fresh(run)  #   key holds what kid_key reads besides the kids: the element's page
        key = (el.objgen, pg, run.eff_pg.get(el.objgen))
        mp = run._KC['mci'].get(key)
        if mp is None:
            mp = {}
            for i, k in enumerate(kids(run, el)):
                kk = kid_key(run, el, k, pg)
                if kk is not None and kk not in mp:
                    mp[kk] = i
            run._KC['mci'][key] = mp
        if run.TREE_CHECK and mp.get((stream, m)) != next(
            (i for i, k in enumerate(_kids(el)) if kid_key(run, el, k, pg) == (stream, m)), None
        ):
            _stale(run, 'a kept run position differs from a new read')
        return mp.get((stream, m))
    for i, k in enumerate(kids(run, el)):
        if kid_key(run, el, k, pg) == (stream, m):
            return i
    return None


def nt_find(run: ApplyRun, node, key):
    """(leaf node, index of the value) for key in a number tree. #167: from a map of the whole tree made once, each hit
    checked against the leaf (a stale map is rebuilt, never trusted); a node stored directly is searched as before."""
    if node.is_indirect:
        for _ in range(2):
            m = run._NTC.get(node.objgen)
            if m is None:
                m = run._NTC[node.objgen] = _nt_map(node)
            hit = m.get(key)
            if hit is not None and hit[1] - 1 < len(hit[0].Nums) and int(hit[0].Nums[hit[1] - 1]) == key:
                return hit
            run._NTC.pop(node.objgen, None)
        return None
    return _nt_scan(node, key)


def _nt_map(node):
    out = {}
    for n in prepinput.index_nodes_or_stop(node, 'apply'):
        if '/Nums' in n:
            a = n.Nums
            for j in range(0, len(a) - 1, 2):
                if isinstance(a[j], int):
                    out.setdefault(int(a[j]), (n, j + 1))
    return out


def _nt_scan(node, key):
    if '/Nums' in node:
        a = node.Nums
        for j in range(0, len(a), 2):
            if int(a[j]) == key:
                return node, j + 1
    for kid in node.get('/Kids') or []:
        lim = kid.get('/Limits')
        if lim is None or int(lim[0]) <= key <= int(lim[1]):
            r = _nt_scan(kid, key)
            if r:
                return r


def pt_arr(run: ApplyRun, pg):
    sp = run.pages[pg - 1].obj.get('/StructParents')
    r = nt_find(run, run.st.ParentTree, int(sp)) if sp is not None else None
    return r[0].Nums[r[1]] if r else None


def pt_set_mcid(run: ApplyRun, pg, m, el):
    arr = pt_arr(run, pg)
    while len(arr) <= m:
        arr.append(None)
    arr[m] = el


def pt_form_arr(run: ApplyRun, form):
    sp = form.get('/StructParents')
    r = nt_find(run, run.st.ParentTree, int(sp)) if sp is not None else None
    return r[0].Nums[r[1]] if r else None


def pt_set(run: ApplyRun, pg, m, el, stream=None):
    """The tag-tree index entry for run m: in the page's array, or in the form's own array for a run drawn inside a form
    (#165, review 09 R2). stream: None or the form XObject."""
    if stream is None:
        return pt_set_mcid(run, pg, m, el)
    arr = pt_form_arr(run, stream)
    while len(arr) <= m:
        arr.append(None)
    arr[m] = el


def pt_set_key(run: ApplyRun, key, el):
    r = nt_find(run, run.st.ParentTree, key)
    r[0].Nums[r[1]] = el


def detach(run: ApplyRun, el):
    par = run.parent_of[el.objgen]
    set_kids(run, par, without(kids(run, par), el))


def mc_text(run: ApplyRun, pg, m):
    return ''.join(c['text'] for c in run.RI.chars(pg, m))


def elem_text(run: ApplyRun, el, depth=0, now=False):
    """The element's text in tree order, its form runs included (#166), each run read from its own stream. now: each run as
    a reader now gets it, with the OCR rewrites and a person's corrections made (run_text_now, #215: bookmarks)."""
    if depth > 30:
        return ''
    pg = run.eff_pg.get(el.objgen)
    s = ''
    for k in kids(run, el):
        if is_elem(run, k):
            s += elem_text(run, k, depth + 1, now)
            continue
        r = run_of(run, k, pg)
        if r and r[0]:
            t = ''.join(c['text'] for c in run.RI.chars_at(*r))
            if r in run.JOIN_STARTS:
                s += ' '
            s += run.run_text_now(r[0], r[2], t) if now else t
    return s


def prange(run: ApplyRun, key):
    r = run.SEC.get(key)
    return range(r[0], r[1] + 1) if r else range(0)


def norm_ws(t):
    return re.sub(r'\s+', ' ', t).strip()


def form_runs(run: ApplyRun, form, page):
    """{mcid: text} of the marked content inside one Form XObject, read on a scratch page holding only that form."""
    if form.objgen in run.FORM_RUNS:
        return run.FORM_RUNS[form.objgen]
    import io

    tmp = pikepdf.new()
    fx = tmp.copy_foreign(form)
    w, h = float(page.mediabox[2]) - float(page.mediabox[0]), float(page.mediabox[3]) - float(page.mediabox[1])
    tp = tmp.add_blank_page(page_size=(w, h))
    tp.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(F=fx))
    tp.obj.Contents = tmp.make_stream(b'q /F Do Q')
    buf = io.BytesIO()
    tmp.save(buf)
    buf.seek(0)
    runs = collections.defaultdict(str)
    with pdfplumber.open(buf) as pl:
        for c in pl.pages[0].chars:
            if c.get('mcid') is not None:
                runs[c['mcid']] += c['text']
    run.FORM_RUNS[form.objgen] = dict(runs)
    return run.FORM_RUNS[form.objgen]


def page_forms(run: ApplyRun, pno, done=()):
    """Form XObjects drawn on this page that hold marked content with MCIDs (or did, before this run artifacted them)."""
    out = []
    for name, x in (run.pages[pno - 1].obj.get('/Resources', {}).get('/XObject') or {}).items():
        if str(x.get('/Subtype')) == '/Form' and (x.objgen in done or tagfix.form_has_mcids(x)):
            out.append(x)  # named too (review 06 §2)
    return out


def artifact_form(run: ApplyRun, form, props, label):
    """Every marked run in this form matched a decoration rule: mark them all as artifacts inside the form,
    and take the form's content out of the tag tree (MCRs with /Stm pointing at it)."""
    out, n = [], 0
    fres = form.get('/Resources')
    for ins in pikepdf.parse_content_stream(form):
        # named too (review 04 H1)
        if str(ins.operator) == 'BDC' and len(ins.operands) == 2 and tagfix.bdc_mcid(ins.operands, fres) is not None:
            out.append(pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC')))
            n += 1
        else:
            out.append(ins)
    form.write(pikepdf.unparse_content_stream(out))
    if '/StructParents' in form:
        del form['/StructParents']
    gone = set()
    for el, par in all_elems(run):
        ks = kids(run, el)
        keep = [k for k in ks if not (is_mcr(run, k) and '/Stm' in k and k.Stm.objgen == form.objgen)]
        if len(keep) == len(ks):
            continue
        if keep:
            set_kids(run, el, keep)
        else:
            set_kids(run, par, without(kids(run, par), el))
            gone.add(el.objgen)
    ok(run, f'artifact: "{label}" (inside a shared form XObject)', n)
    return gone
