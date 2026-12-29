"""apply_parts.py: what a step asks before it moves, retypes or removes a tag, and the small writes that go with it.

live_types(run)                  what the role map makes of a type now
style_in_the_end(run, style)     and what it makes of it once this order's changes are carried out
stm_refusal(run, kids)           why these kids can't move to another tag, or None
point_at(run, el, kids, page)    the index follows kids that moved to el
provably_empty(run, el)          the tag holds nothing that a reader could miss
_reference_map(run)              what points at which tag, besides its parent
"""

import collections

import pikepdf

from lib import tagfix
from lib.apply_fonts import _inherited
from lib.apply_forms import form_slot_why
from lib.apply_run import PG, ApplyRun, guarded_step, obj, reject
from lib.apply_text import superseded
from lib.apply_tree import (
    S,
    all_elems,
    is_container,
    is_elem,
    is_mcr,
    is_objr,
    is_pmcr,
    kids,
    mapped,
    mcr,
    pt_set,
    pt_set_key,
    pt_set_mcid,
    set_kids,
    skey,
    tree_set,
    without,
)
from lib.workorder_check import STANDARD_TYPES

HEADING_TYPES = {'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6'}


def setup(run: ApplyRun) -> None:
    run.IN_TABLE = set()  # elements whose text a person's table took whole: a later step may still name them
    # {tag: the type that this order gives it}: what the file's role map says of that type is meant for the file's
    # own tags
    run.TYPE_GIVEN: dict[tuple[int, int], str] = {}
    run.TOC_REFS = {}  # what refers to a tag besides the ParentTree, read once, when first asked


def live_types(run: ApplyRun):
    """A function: tag → its type through the role map as it stands now (mapped() keeps the input's for a style a decision maps anew)."""
    rm, kept = _rm(run), {}

    def to(t):
        if t not in kept:
            seen, x = set(), t
            while x in rm and x not in seen:
                seen.add(x)
                x = rm[x]
            kept[t] = x
        return kept[t]

    return to


def order_of_style(run: ApplyRun, style: str) -> tuple[str | None, str | None]:
    """(the style, the type this order gives it): the first style on the way from `style` through the role map that the order changes there; (None, None)
    when it changes none. "H1 → H3" for the standard tag H1 is no change of the role map (PENDING_STD): it is for the tags with that name alone."""
    seen: set[str] = set()
    while style not in seen:
        seen.add(style)
        if style in run.log['rolemap'] and style not in run.PENDING_STD:
            return style, run.log['rolemap'][style]['to']
        if style not in run.RMAP:
            break
        style = run.RMAP[style]
    return None, None


def style_in_the_end(run: ApplyRun, style: str) -> str:
    """The type that a style leads to, over every step of the role map, once the changes of this order are in it: what live_types() says after
    fix_standard_remaps(). mapped() keeps to the role map of the input."""
    return order_of_style(run, style)[1] or mapped(run, style)


def goes_in_a_circle(run: ApplyRun, style: str) -> bool:
    """Whether the role map leads from a style back to a style it came from: then nobody can say what it is. A standard type that is named as itself
    ("Sect → Sect") is that type."""
    if order_of_style(run, style)[0]:
        return False
    seen: set[str] = set()
    while style in run.RMAP and style not in seen:
        seen.add(style)
        style = run.RMAP[style]
    return style in seen and not (style in STANDARD_TYPES and run.RMAP[style] == style)


def alt_goes(run: ApplyRun, n: pikepdf.Dictionary) -> bool:
    """The alt text of this link goes at the end of the run, and no step wrote another one since."""
    return n.objgen in run.ALT_GOES and '/Alt' in n and str(n.Alt) == run.ALT_GOES[n.objgen][1]


def give_type(run: ApplyRun, el: pikepdf.Dictionary, kind: str) -> None:
    el.S = pikepdf.Name('/' + kind)
    run.TYPE_GIVEN[el.objgen] = kind


@guarded_step('set')
def set_attr(run: ApplyRun, item, key, value):
    o = obj(run, item['obj'])
    if o.objgen not in run.parent_of:
        if not superseded(run, 'retype' if key == '/S' else f'set {key.lstrip("/")}', o):
            reject(run, f'{key} {item["obj"]}', 'not in the structure tree')
        return False
    o[key] = value
    return True


def detach_from(run: ApplyRun, par, el):
    set_kids(run, par, without(kids(run, par), el))


def pointed_at(run: ApplyRun, el):
    if not run.TOC_REFS:
        run.TOC_REFS['refs'] = {
            og for og, ws in _reference_map(run)[0].items() if any(not w.startswith('ParentTree') for w in ws)
        }
    return el.objgen in run.TOC_REFS['refs']


# ------------------------------------------------------------------ Note tags: proof of emptiness, unique IDs
def struct_refs(run: ApplyRun):
    """objgens of everything referred to from anywhere except a structure element's own /K (its children) or /P
    (its parent): ParentTree entries, IDTree entries, /Ref, … A Note shell is removed only if nothing here points at it."""
    refs = set()

    def is_se(d):
        return isinstance(d, pikepdf.Dictionary) and (
            '/S' in d and '/P' in d or str(d.get('/Type')) == '/StructTreeRoot'
        )

    def scan(o, skip_k):
        for k, v in o.items() if isinstance(o, pikepdf.Dictionary) else ((None, v) for v in o):
            if k == '/P' or (k == '/K' and skip_k and not (isinstance(v, pikepdf.Array) and v.is_indirect)):
                continue
            if isinstance(v, (pikepdf.Dictionary, pikepdf.Array)):
                if v.is_indirect:
                    refs.add(v.objgen)
                else:
                    scan(v, False)

    for o in run.pdf.objects:
        if isinstance(o, (pikepdf.Dictionary, pikepdf.Array)):
            scan(o, is_se(o))
    return refs


def provably_empty(run: ApplyRun, el, refs):
    """True only if the element and everything under it hold no content (no marked content, no annotation), carry no
    text of their own (Alt, ActualText, E, ID), and nothing in the file but their parent refers to them."""
    stack = [el]
    while stack:
        n = stack.pop()
        if n.objgen in refs or any(k in n for k in ('/Alt', '/ActualText', '/E', '/ID')):
            return False
        for k in kids(run, n):
            if isinstance(k, int) or is_mcr(run, k) or is_objr(run, k):
                return False
            if isinstance(k, pikepdf.Dictionary) and k.is_indirect and '/S' in k:
                stack.append(k)
            else:
                return False  # anything unexpected counts as content
    return True


def containers(run: ApplyRun):
    out, stack = [], [run.DOC]
    while stack:
        n = stack.pop()
        for k in kids(run, n):
            if is_elem(run, k) and is_container(run, k):
                out.append((k, n))
                stack.append(k)
    return out


def moved_kids(run: ApplyRun, part, epg):
    """part's kids, ready to sit under a tag whose page is epg: a bare MCID from another page becomes an MCR naming its
    page, and an MCR or tag without /Pg gets its page (it would otherwise take epg from its new parent)."""
    ppg = run.eff_pg.get(part.objgen)
    out = []
    for k in kids(run, part):
        if isinstance(k, int):
            out.append(k if ppg == epg or ppg is None else mcr(run, ppg, k))  # no page known: left as it is
        else:
            if (is_mcr(run, k) or is_elem(run, k)) and '/Pg' not in k and ppg != epg and ppg:
                tree_set(run, k, '/Pg', run.pages[ppg - 1].obj)
            out.append(k)
    return out


def run_owner(run: ApplyRun, pno, r):
    """The element over run r = (stream, MCID) on page pno: its page kid's (stream None), or the one element whose
    /MCR … /Stm into that form names it (#166); None when none, or two, do."""
    sk, m = r
    if sk is None:
        return run.owner.get((pno, m))
    els = {o.objgen: o for o, f in run.fowner.get((pno, m)) or [] if skey(f) == sk}
    return next(iter(els.values())) if len(els) == 1 else None


def stm_refusal(run: ApplyRun, ks):
    """Why a move can't carry these kids' form runs (their form's index entry can't be set), or None."""
    return next(
        (
            w
            for w in (form_slot_why(run, k) for k in ks if is_mcr(run, k) and isinstance(k.get('/Stm'), pikepdf.Stream))
            if w
        ),
        None,
    )


def form_slot_set(run: ApplyRun, k, el):
    """The form's index entry for /MCR … /Stm kid k names el (padded); counted as refused, with its reason, when it can't."""
    why = form_slot_why(run, k)
    if why:
        run.log.setdefault('form_runs_refused', collections.Counter())[why] += 1
        return why
    pt_set(run, None, int(k.MCID), el, k.Stm)
    return None


def point_at(run: ApplyRun, el, ks, epg):
    """The ParentTree names el for its content kids ks (epg: el's page): page MCIDs, annotations (OBJR), and content
    drawn inside a form XObject (an MCR with /Stm), which has its own ParentTree array."""
    for k in ks:
        if isinstance(k, int):
            pt_set_mcid(run, epg, k, el)
        elif is_pmcr(run, k):
            pt_set_mcid(run, run.pidx[k.Pg.objgen] if '/Pg' in k else epg, int(k.MCID), el)
        elif is_objr(run, k) and '/StructParent' in k.Obj:
            pt_set_key(run, int(k.Obj.StructParent), el)
        elif is_mcr(run, k) and isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
            form_slot_set(run, k, el)  # #166


def _rm(run: ApplyRun):
    return {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (run.st.get('/RoleMap') or {}).items()}


TABLE_PARTS = {'TR', 'TH', 'TD', 'THead', 'TBody', 'TFoot'}


def _drawn_mcids(run: ApplyRun, o):
    """The MCIDs the page or form o may draw: those of its own content, and of any form it draws that has no index entries of
    its own. None when that can't be told: a content that can't be read or is damaged (qpdf hands out the part it could read
    and only warns), a property list that is missing, or an object that is neither a page of the book nor a form."""
    if isinstance(o, pikepdf.Stream):
        todo = [(o, o.get('/Resources'))]
    elif o.objgen in run.pidx:
        todo = [(o, _inherited(run.pages[run.pidx[o.objgen] - 1], '/Resources'))]
    else:
        return None
    out, seen = set(), set()
    run.pdf.get_warnings()  # reading the warnings empties the list
    try:
        while todo:
            x, res = todo.pop()
            res = res or {}
            c = x if isinstance(x, pikepdf.Stream) else x.get('/Contents')
            if c is None or x.objgen in seen:
                continue
            seen.add(x.objgen)
            for part in c if isinstance(c, pikepdf.Array) else [c]:
                out |= {int(m) for m in tagfix.MCID_RX.findall(part.read_bytes())}
            for ins in pikepdf.parse_content_stream(x, 'BDC Do'):
                if str(ins.operator) == 'Do':
                    f = (res.get('/XObject') or {}).get(ins.operands[0])
                    if (
                        isinstance(f, pikepdf.Stream)
                        and str(f.get('/Subtype')) == '/Form'
                        and '/StructParents' not in f
                    ):
                        todo.append((f, f.get('/Resources') or res))
                    continue
                p = tagfix.bdc_props(ins.operands, res)  # a named property list too (review 04 H1)
                if p is None:
                    return None
                if '/MCID' in p:
                    out.add(int(p.MCID))
    except Exception:
        return None
    return None if run.pdf.get_warnings() else out


def _reference_map(run: ApplyRun, about=()):
    """(refs, ids, dests, stale). refs: {objgen: [what refers to it]} for every reference to a structure element other than its
    parent's /K and its children's /P: ParentTree entries and any other object (a /Ref, a bookmark, an annotation, …).
    ids: {objgen: [the names the IDTree gives it]}. dests: the IDs that structure destinations name. stale: {objgen: those of
    its refs that are ParentTree entries nothing uses}: no object the file still reaches gives the entry's key (saving drops
    the others: a link on no page whose last reference the run took away), or every page and form that gives it was read and
    none draws that marked content. Whatever can't be told counts as in use. Only the entries of the tags in `about`
    (objgens) are judged, so only the pages they name are read; every other entry counts as in use."""
    refs, ids, dests, stale = (
        collections.defaultdict(list),
        collections.defaultdict(list),
        set(),
        collections.defaultdict(set),
    )
    skip, entries = set(), []  # entries: (tag's objgen, ParentTree key, MCID or None)
    users = collections.defaultdict(list)  # ParentTree key -> every object in the file that gives it
    key_annot = {}
    for i, p in enumerate(run.pages, 1):
        for a in p.obj.get('/Annots') or []:
            if isinstance(a, pikepdf.Dictionary) and '/StructParent' in a:
                key_annot[int(a.StructParent)] = (i, str(a.get('/Subtype', '')).lstrip('/'))

    def pt_walk(node):
        skip.add(node.objgen) if node.is_indirect else None
        if '/Nums' in node:
            a = node.Nums
            for j in range(0, len(a), 2):
                key, v = int(a[j]), a[j + 1]
                if isinstance(v, pikepdf.Array):
                    if v.is_indirect:
                        skip.add(v.objgen)
                    entries.extend(
                        (el.objgen, key, m)
                        for m, el in enumerate(v)
                        if isinstance(el, pikepdf.Dictionary) and el.is_indirect
                    )
                elif isinstance(v, pikepdf.Dictionary) and v.is_indirect:
                    entries.append((v.objgen, key, None))
        for k in node.get('/Kids') or []:
            pt_walk(k)

    drawn, form_page, reached = {}, {}, set()

    def in_file(u):
        """Whether the file still reaches u: a page of the book, or anything a walk from the trailer finds (walked once, when
        first asked). A direct object counts as reached."""
        if not u.is_indirect or u.objgen in run.pidx:
            return True
        if not reached:
            todo = [run.pdf.trailer]
            while todo:
                o = todo.pop()
                for v in o if isinstance(o, pikepdf.Array) else o.values():
                    if isinstance(v, (pikepdf.Dictionary, pikepdf.Array, pikepdf.Stream)):
                        if v.is_indirect:
                            if v.objgen in reached:
                                continue
                            reached.add(v.objgen)
                        todo.append(v)
        return u.objgen in reached

    def judge(key, m):
        """(what the entry is, whether it is stale)."""
        if m is None and key in key_annot:
            return f'ParentTree key {key} (a {key_annot[key][1]} annotation on {PG(run, key_annot[key][0])})', False
        us = [u for u in users.get(key, []) if in_file(u)]
        if m is None:
            return (
                (f'ParentTree key {key} (an object in the file uses this key)', False)
                if us
                else (f'ParentTree key {key} (stale: no annotation uses this key)', True)
            )
        if not us:
            return f'ParentTree key {key}, MCID {m} (stale: no page or form uses this key)', True
        for u in us:
            if u.objgen not in drawn:
                drawn[u.objgen] = _drawn_mcids(run, u) if u.is_indirect else None
        if not form_page:
            form_page[None] = None
            for i, p in enumerate(run.pages, 1):
                for x in ((_inherited(p, '/Resources') or {}).get('/XObject') or {}).values():
                    if isinstance(x, pikepdf.Stream):
                        form_page.setdefault(x.objgen, i)
        at = next((n for n in (run.pidx.get(u.objgen) or form_page.get(u.objgen) for u in us) if n), None)
        what = f'ParentTree key {key}, MCID {m}' + (f' on {PG(run, at)}' if at else '')
        ds = [drawn[u.objgen] for u in us]
        if any(d and m in d for d in ds):
            return what, False
        if any(d is None for d in ds):
            return what + ' (what is drawn there could not be read)', False
        return what + ' (stale: that marked content is not drawn there)', True

    if '/ParentTree' in run.st:
        pt_walk(run.st.ParentTree)

    def id_walk(node):
        skip.add(node.objgen) if node.is_indirect else None
        if '/Names' in node:
            nm = node.Names
            for j in range(0, len(nm), 2):
                if isinstance(nm[j + 1], pikepdf.Dictionary) and nm[j + 1].is_indirect:
                    ids[nm[j + 1].objgen].append(bytes(nm[j]))
        for k in node.get('/Kids') or []:
            id_walk(k)

    if '/IDTree' in run.st:
        id_walk(run.st.IDTree)

    def is_se(d):
        return isinstance(d, pikepdf.Dictionary) and '/S' in d and '/P' in d

    def holder_name(o):
        if is_se(o):
            return f'{S(o)} tag' + (
                f' on {PG(run, run.pidx.get(o.Pg.objgen))}' if '/Pg' in o and o.Pg.objgen in run.pidx else ''
            )
        if isinstance(o, pikepdf.Dictionary):
            if str(o.get('/Type')) == '/Annot' or '/Subtype' in o and '/Rect' in o:
                return f'a {str(o.get("/Subtype", "")).lstrip("/")} annotation'
            if '/Title' in o and ('/Parent' in o or '/First' in o):
                return 'a bookmark'
            return f'a {str(o.get("/Type", "object")).lstrip("/")}'
        return 'a stream' if isinstance(o, pikepdf.Stream) else 'an array'

    def dest(a):  # [ID /Fit …]: a structure destination, wherever it stands
        if (
            isinstance(a, pikepdf.Array)
            and len(a) > 1
            and isinstance(a[0], pikepdf.String)
            and isinstance(a[1], pikepdf.Name)
            and str(a[1]).startswith(('/Fit', '/XYZ'))
        ):
            dests.add(bytes(a[0]))

    def scan(o, skip_k, holder):
        items = ((None, v) for v in o) if isinstance(o, pikepdf.Array) else o.items()
        dest(o)
        for k, v in items:
            if k in ('/StructParent', '/StructParents') and not isinstance(v, pikepdf.Object):
                users[int(v)].append(o)
            if k == '/SD':  # the same in a GoTo action or a named destination, its fit left out too
                a = v[0] if isinstance(v, pikepdf.Array) and len(v) else v
                if isinstance(a, pikepdf.String):
                    dests.add(bytes(a))
            if k == '/P' or (k == '/K' and skip_k and not (isinstance(v, pikepdf.Array) and v.is_indirect)):
                continue
            if (
                k in ('/ParentTree', '/IDTree')
                and isinstance(o, pikepdf.Dictionary)
                and str(o.get('/Type')) == '/StructTreeRoot'
            ):
                continue
            if isinstance(v, (pikepdf.Dictionary, pikepdf.Array)):
                if v.is_indirect:
                    if is_se(v) and holder is not None:
                        refs[v.objgen].append(f'{k or "an entry"} of {holder}')
                else:
                    scan(v, False, holder)

    for o in run.pdf.objects:
        if isinstance(o, (pikepdf.Dictionary, pikepdf.Array, pikepdf.Stream)) and o.objgen not in skip:
            st_root = isinstance(o, pikepdf.Dictionary) and str(o.get('/Type')) == '/StructTreeRoot'
            scan(o, is_se(o) or st_root, holder_name(o) if not st_root else None)
    index = collections.defaultdict(list)  # after the scan, which finds who gives each key
    for og, key, m in entries:
        if og in about:
            what, gone = judge(key, m)
        else:
            what, gone = f'ParentTree key {key}' + ('' if m is None else f', MCID {m}'), False
        index[og].append(what)
        if gone:
            stale[og].add(what)
    for og, w in index.items():
        refs[og][:0] = w
    return refs, ids, dests, stale


def _ids_named(run: ApplyRun):
    """{ID: the tags (objgen; None for the class map) with an attribute that names it} (a cell's /Headers, one ID or a list; a
    list's /ContinuedFrom), from the tag's own /A or the class map: each string in them, so one too many, never one too few."""
    out = collections.defaultdict(set)

    def strings(o, who, depth=0):
        if isinstance(o, pikepdf.String):
            out[bytes(o)].add(who)
        elif depth < 8 and isinstance(o, pikepdf.Array):
            for v in o:
                strings(v, who, depth + 1)
        elif depth < 8 and isinstance(o, (pikepdf.Dictionary, pikepdf.Stream)):
            for v in o.values():
                strings(v, who, depth + 1)

    if '/ClassMap' in run.st:
        strings(run.st.ClassMap, None)
    for el, _ in all_elems(run):
        if '/A' in el:
            strings(el.A, el.objgen)
    return out


HEADING_LEVEL = {'H1': 1, 'H2': 2, 'H3': 3, 'H4': 4, 'H5': 5, 'H6': 6}
