"""apply_lists.py: lists, contents lists, notes, and what only looked like a list.

op_lists(run, rules), op_toc(run, spec), op_notes(run, spec)    paragraphs that become a list, a contents list, notes
toc_from_list(run, …)            a list whose items are contents entries
op_flatten(run, spec), op_list_rule(run, …)    false lists and false tables become plain paragraphs
fix_notes(run)                   every Note has an ID of its own
"""

import collections, re
from typing import Any

import pikepdf

from lib import listrule
from lib.apply_back import _bm_listtype
from lib.apply_figures import has_its_group
from lib.apply_parts import form_slot_set, moved_kids, point_at, pointed_at, provably_empty, stm_refusal, struct_refs
from lib.apply_run import ApplyRun, guarded_step, obj, ok, reject
from lib.apply_tables import kept_caption, rebuild_idtree, settle_tables
from lib.apply_text import elem_gaptext, pages_of, pp, superseded
from lib.apply_tree import (
    CT_INLINE,
    CT_SPOKEN,
    KidSets,
    S,
    all_elems,
    elem_text,
    is_elem,
    is_mcr,
    is_objr,
    is_pmcr,
    kids,
    mapped,
    new_elem,
    pt_set_key,
    pt_set_mcid,
    reindex,
    same,
    set_kids,
    tree_set,
    without,
)
from lib.sections import excerpt
from lib.workorder_check import STANDARD_TYPES


def setup(run: ApplyRun) -> None:
    run.TOC_MADE = set()  # the contents lists op_toc makes: fix_contents() may write these again, never another tool's
    # #227: the AI may name a list's items as the contents entries. A list may hold only items, lists and a caption, an item's body
    # stands only in an item, and an entry only in a contents list (veraPDF 7.2-17 to 7.2-20, 7.2-26 to 7.2-28), so the
    # contents list takes the list's place, whole or around the items that become entries, and each item's body is opened.
    run.TOC_LISTS = set()  # of TOC_MADE, those that took a list's place
    # the list items that became entries: op_toc_finalize() leaves an inner contents list beside the Reference
    run.TOC_ITEMS = set()
    run.TOC_IDS = set()  # the IDs of the lists that are none any more: no list can say it goes on from one
    run.FLATTENED = set()  # everything inside a list or table the work order flattened
    run.FLAT_ORIG = {}  # of those, each list or table part's type before it was flattened (objgen: type)
    run.LIST_RULE = set()  # lists the one-item list rule turned into paragraphs


@guarded_step('list')
def build_list(run: ApplyRun, first, rule):
    par = run.parent_of[first.objgen]
    ks = kids(run, par)
    i = next(j for j, k in enumerate(ks) if same(k, first))
    row = []
    for k in ks[i:]:
        if is_elem(run, k) and S(k).startswith(rule['item_prefix']):
            row.append(k)
            if S(k) == rule.get('last_style'):
                break
        else:
            break
    texts = [elem_text(run, k).strip() for k in row]
    if rule.get('numbering') == 'Decimal' and not all(re.match(r'^\d+\.', t) for t in texts):
        reject(run, 'list', 'items do not all start with a number')
        return
    L = new_elem(
        run,
        'L',
        par,
        [],
        pg=run.eff_pg.get(first.objgen),
        A=pikepdf.Dictionary(O=pikepdf.Name('/List'), ListNumbering=pikepdf.Name('/' + rule.get('numbering', 'None'))),
    )
    items = []
    for k in row:
        li = new_elem(run, 'LI', L, [k])
        tree_set(run, k, '/P', li)
        k.S = pikepdf.Name('/LBody')
        items.append(li)
    set_kids(run, L, items)
    set_kids(run, par, ks[:i] + [L] + ks[i + len(row) :])
    ok(run, 'list: built')


def op_lists(run: ApplyRun, spec):
    for rule in spec:
        reindex(run)
        for el in [e for e, _ in all_elems(run) if S(e) == rule['first_style'] and not has_its_group(run, e)]:
            build_list(run, el, rule)
    kept_caption(run, 'list', settle_tables(run, 'lists'))


def toc_range_fits(run: ApplyRun, spec: dict) -> bool:
    """Whether the `toc` decision names no page range, or one of this book."""
    if 'pages' not in spec:
        return True
    pr = spec['pages']
    return (
        isinstance(pr, list)
        and len(pr) == 2
        and all(isinstance(p, int) and not isinstance(p, bool) for p in pr)
        and 1 <= pr[0] <= pr[1] <= len(run.pages)
    )


def is_toc_entry(run: ApplyRun, el: pikepdf.Dictionary, style: str, spec: dict) -> bool:
    """Whether the `toc` decision chooses a tag with this style as a contents entry. The page range must fit (toc_range_fits)."""
    prefix = spec.get('item_prefix')
    if not (style in (spec.get('item_styles') or []) or (prefix and style.startswith(prefix))) or has_its_group(
        run, el
    ):
        return False
    if not spec.get('pages'):
        return True
    on = pp(run, el)
    return bool(on) and spec['pages'][0] <= min(on) and max(on) <= spec['pages'][1]


@guarded_step('toc')
def op_toc(run: ApplyRun, spec):
    """Contents entries → TOC/TOCI. Entries are chosen by style (item_styles list, or item_prefix) and optionally limited
    to a page range; each run of consecutive sibling entries becomes one TOC (a contents page split over two pages, or
    interrupted by its heading, gives two). Refused whole, before any tag changes, when it would reach the book's own text
    (#227: `P` with no page range made a book's paragraphs contents entries): a bad page range, a standard tag with no
    page range, or entries on more pages than a contents has."""
    pr = spec.get('pages')
    if not toc_range_fits(run, spec):
        reject(run, 'toc', 'bad page range')
        return
    reindex(run)
    styles = set(spec.get('item_styles') or [])
    entries = [e for e, _ in all_elems(run) if is_toc_entry(run, e, S(e), spec)]
    if not pr and (styles & STANDARD_TYPES or any(S(e) in STANDARD_TYPES for e in entries)):
        reject(run, 'toc', 'standard tag style requires a page range')
        return
    if not entries:
        reject(run, 'toc', 'no entries with those styles on those pages')
        return
    # the longest real contents measured: 9 pages, 85 entries, always with a range
    on = {p for e in entries for p in pp(run, e)}
    if (
        len(on) > 25
        or (len(run.pages) >= 20 and len(on) > max(10, len(run.pages) // 4))
        or (not pr and len(entries) > 200)
    ):
        reject(run, 'toc', f'{len(entries)} entries on {len(on)} pages: more than a table of contents')
        return
    entries = toc_items(run, entries)
    chosen = {e.objgen for e in entries}
    done = set()
    built = 0
    for first in entries:
        if first.objgen in done or first.objgen not in run.parent_of:
            continue
        par = run.parent_of[first.objgen]
        ks = kids(run, par)
        i = next(j for j, k in enumerate(ks) if same(k, first))
        in_list = mapped(run, S(par)) == 'L'
        row = []
        for k in ks[i:]:
            if is_elem(run, k) and (k.objgen in chosen or in_list and all_entries(run, k, chosen)):
                row.append(k)
            else:
                break
        items = [k for k in row if k.objgen in chosen]
        done |= {k.objgen for k in items}
        if in_list:  # a list can't hold contents entries, nor an entry a list item's body
            why = toc_from_list(run, par, row, items)
            if why:
                reject(run, f'toc {first.objgen[0]} {first.objgen[1]}', why, one_tag=True)
                continue
        else:
            toc = new_elem(run, 'TOC', par, [], pg=run.eff_pg.get(first.objgen))
            run.TOC_MADE.add(toc.objgen)
            for k in row:
                as_entry(run, k)
                tree_set(run, k, '/P', toc)
            set_kids(run, toc, row)
            set_kids(run, par, ks[:i] + [toc] + ks[i + len(row) :])
        reindex(run)
        built += 1
        ok(run, 'contents: TOC entries', len(items))
    drop_continued(run)
    ok(run, 'contents: TOC built', built)
    kept_caption(run, 'toc', settle_tables(run, 'toc'))


def toc_items(run: ApplyRun, entries):
    """The entries, with a list item for its own label or body, and a list's items for the list. In the same order, each once.
    The one paragraph of an item that is an entry itself is no entry inside it."""
    out, seen, inside = [], set(), collections.Counter()

    def item_of(e):
        """The nearest list item around e that is an entry too (its objgen), or None."""
        while e is not None and e.objgen in run.parent_of:
            e = run.parent_of[e.objgen]
            if e is not None and e.objgen in seen and mapped(run, S(e)) == 'LI':
                return e.objgen
        return None

    def add(e):
        if e.objgen not in seen:
            seen.add(e.objgen)
            out.append(e)

    for e in entries:
        t, par = mapped(run, S(e)), run.parent_of.get(e.objgen)
        if t in ('Lbl', 'LBody') and par is not None and mapped(run, S(par)) == 'LI':
            add(par)
        elif t == 'L':
            for k in kids(run, e):
                if is_elem(run, k) and mapped(run, S(k)) == 'LI':
                    add(k)
        else:
            add(e)
    held = {e.objgen: item_of(e) for e in out if mapped(run, S(e)) != 'LI'}
    inside.update(v for v in held.values() if v)
    return [e for e in out if inside[held.get(e.objgen)] != 1]


def as_entry(run: ApplyRun, e):
    li = mapped(run, S(e)) == 'LI'
    e.S = pikepdf.Name('/TOCI')
    if li:
        list_attributes(e, lambda a: None)
        open_body(run, e)
        run.TOC_ITEMS.add(e.objgen)


def all_entries(run: ApplyRun, l, chosen):
    """Whether l is a list whose every item is an entry, in the lists inside it too: it goes with the entries around it."""
    if mapped(run, S(l)) != 'L':
        return False
    ks = kids(run, l)
    cap = len(ks) > 0 and is_elem(run, ks[0]) and mapped(run, S(ks[0])) == 'Caption'
    ks = ks[1:] if cap else ks
    return bool(ks) and all(is_elem(run, k) and (k.objgen in chosen or all_entries(run, k, chosen)) for k in ks)


def list_attributes(n, change):
    """n's /A with each attribute object that a list owns replaced by change(it), or left out for None (with the revision
    number after it). New objects: tags may share one."""
    if '/A' not in n:
        return
    many = isinstance(n.A, pikepdf.Array)
    out, kept, changed = [], True, False
    for old in list(n.A) if many else [n.A]:
        a = old
        if isinstance(a, pikepdf.Dictionary) and str(a.get('/O', '')) == '/List':
            a = change(a)
            kept = a is not None
        elif isinstance(a, (pikepdf.Dictionary, pikepdf.Stream)):
            kept = True
        if kept:
            out.append(a)
        changed = changed or not kept or a is not old
    if not changed:
        return
    if not out:
        del n['/A']
    else:
        n.A = pikepdf.Array(out) if many else out[0]


def not_continued(a):
    return pikepdf.Dictionary({k: v for k, v in a.items() if k not in ('/ContinuedFrom', '/ContinuedList')})


def no_list(run: ApplyRun, l, tag):
    """l is no list any more but a tag of that type. It stays the same object, so its ID, language, spoken text and whatever
    points at it stay with it; what only a list can say goes (its numbering, the list it goes on from): the printed numbers stay."""
    l.S = pikepdf.Name('/' + tag)
    list_attributes(l, lambda a: None)
    if isinstance(l.get('/ID'), pikepdf.String):
        run.TOC_IDS.add(bytes(l.ID))


def split_refusal(run: ApplyRun, l, row):
    """Why l, or a list it stands in, can't be split around run, or None (also when nothing needs a split)."""
    lo, hi, cut = row[0], row[-1], [False, False]
    while l is not None and mapped(run, S(l)) == 'L':
        ks = kids(run, l)
        i, j = (next(x for x, k in enumerate(ks) if same(k, e)) for e in (lo, hi))
        before, after = ks[:i], ks[j + 1 :]
        if len(before) == 1 and is_elem(run, before[0]) and mapped(run, S(before[0])) == 'Caption':
            before = []
        cut = [cut[0] or bool(before), cut[1] or bool(after)]
        if any(cut) and any(k in l for k in CT_SPOKEN):
            return 'only some of the items of a list with a spoken text of its own are contents entries'
        why = stm_refusal(run, after) if all(cut) else None
        if why:
            return why
        lo = hi = l
        l = run.parent_of.get(l.objgen)
    return None


def toc_from_list(run: ApplyRun, l, row, items):
    """run (some of the list l's kids, one after another) becomes a contents list: l itself when it holds nothing else,
    otherwise one of its own between the two parts of l. Returns why not, before any tag changes. A caption at l's start goes
    with the entries when they follow it."""
    ks = kids(run, l)
    i = next(j for j, k in enumerate(ks) if same(k, row[0]))
    before, after = ks[:i], ks[i + len(row) :]
    if len(before) == 1 and is_elem(run, before[0]) and mapped(run, S(before[0])) == 'Caption':
        row, before = before + row, []
    why = split_refusal(run, l, row) if items else None  # for the lists around l too, so that no list is left half done
    if why:
        return why
    parts = [p for p in (before, after) if p]
    around = run.parent_of.get(l.objgen)
    if on := {p for k in items for p in pages_of(run, k, run.eff_pg.get(k.objgen)) if p}:
        run.log['toc_lists'] = sorted({*run.log.get('toc_lists', []), *on})  # review.md names them
    for k in items:
        as_entry(run, k)
    if not parts:
        no_list(run, l, 'TOC')
        toc = l
    else:
        epg = run.eff_pg.get(l.objgen)
        lang = {'Lang': l.Lang} if '/Lang' in l else {}
        toc = row[0] if len(row) == 1 and S(row[0]) == 'TOC' else new_elem(run, 'TOC', l, row, pg=epg, **lang)
        if not same(toc, row[0]):
            for k in row:
                tree_set(run, k, '/P', toc)
        rest = [l]
        if len(parts) == 2:  # the items after the entries: a list of their own, numbered the same way
            more = {k: l['/' + k] for k in ('A', 'C') if '/' + k in l}
            l2 = new_elem(run, 'L', l, after, pg=epg, **lang, **more)
            list_attributes(l2, not_continued)
            for k in after:
                if is_elem(run, k):
                    tree_set(run, k, '/P', l2)
            point_at(run, l2, after, epg)
            rest.append(l2)
        set_kids(run, l, parts[0])
        for r in rest:  # a part with no item left is a plain group
            if any(is_elem(run, k) and mapped(run, S(k)) in ('LI', 'L') for k in kids(run, r)):
                continue
            no_list(run, r, 'Div')
            for k in kids(run, r):
                if is_elem(run, k) and mapped(run, S(k)) == 'Caption':
                    k.S = pikepdf.Name('/P')
        new = ([l] if before else []) + [toc] + (rest[-1:] if after else [])
        up = kids(run, around)
        j = next(x for x, k in enumerate(up) if same(k, l))
        for k in new:
            tree_set(run, k, '/P', around)
        set_kids(run, around, up[:j] + new + up[j + 1 :])
    run.TOC_MADE.add(toc.objgen)
    run.TOC_LISTS.add(toc.objgen)
    if items:
        ok(
            run,
            'contents: a list became the contents list'
            if not parts
            else 'contents: a list was split around the contents list',
        )
    if mapped(run, S(around)) == 'L':  # it stood in another list, which can't hold it either
        reindex(run)
        toc_from_list(run, around, [toc], [])


def open_body(run: ApplyRun, li):
    """What stands in the item's body goes straight into the entry, its index entries with it. A body with something of its own
    (an ID, a language, a spoken text), one that is pointed at, or one whose content can't be moved stays, as a plain tag."""
    epg = run.pidx.get(li.Pg.objgen) if '/Pg' in li else None
    out = []  # its own page only: with none, each content names its page
    for b in kids(run, li):
        if not (is_elem(run, b) and mapped(run, S(b)) == 'LBody'):
            out.append(b)
            continue
        ks = kids(run, b)
        list_attributes(b, lambda a: None)
        if any(k in b for k in (*CT_SPOKEN, '/Lang', '/ID')) or stm_refusal(run, ks) or pointed_at(run, b):
            b.S = pikepdf.Name(
                '/Div' if any(is_elem(run, k) and _bm_listtype(run, k) not in CT_INLINE for k in ks) else '/Span'
            )
            out.append(b)
            continue
        ks = moved_kids(run, b, epg)
        point_at(run, li, ks, epg)
        for k in ks:
            if is_elem(run, k):
                tree_set(run, k, '/P', li)
        out += ks
    set_kids(run, li, out)


def drop_continued(run: ApplyRun):
    """A list that says it goes on from one that is no list any more says so no longer."""
    if not run.TOC_IDS:
        return

    def change(a):
        f = a.get('/ContinuedFrom')
        return not_continued(a) if isinstance(f, pikepdf.String) and bytes(f) in run.TOC_IDS else a

    for el, _ in all_elems(run):
        if mapped(run, S(el)) == 'L' and '/A' in el:
            list_attributes(el, change)


def op_notes(run: ApplyRun, spec):
    reindex(run)

    def id_pairs(node, acc):
        if '/Names' in node:
            nm = node.Names
            acc += [(bytes(nm[j]), nm[j + 1]) for j in range(0, len(nm), 2)]
        for k in node.get('/Kids') or []:
            id_pairs(k, acc)
        return acc

    old_pairs = id_pairs(run.st.IDTree, []) if '/IDTree' in run.st else []
    existing = {k for k, _ in old_pairs}
    new_ids, n_no = [], 0
    refs = struct_refs(run)
    for el, par in all_elems(run):
        if S(el) not in spec['styles']:
            continue
        ks = kids(run, el)
        keep = []
        for k in ks:
            if is_elem(run, k) and mapped(run, S(k)) == 'Note' and provably_empty(run, k, refs):
                ok(run, 'notes: empty Note shell removed')
                run.log['empty_notes_removed'].append({'obj': f'{k.objgen[0]} {k.objgen[1]}', 'in': S(el)})
                continue
            keep.append(k)
        if len(keep) != len(ks):
            set_kids(run, el, keep)
        n_no += 1
        nid = f'{spec.get("id_prefix", "note-")}{n_no:04d}'.encode()
        while nid in existing:
            nid += b'x'
        el.S = pikepdf.Name('/Note')
        el.ID = pikepdf.String(nid)
        new_ids.append((nid, el))
        ok(run, 'notes: Note with /ID')
    if new_ids:
        pairs = old_pairs + new_ids  # rewritten as one flat, sorted name array (Kids-based trees too)
        run.st.IDTree = pikepdf.Dictionary(Names=pikepdf.Array())
        pairs.sort(key=lambda x: x[0])
        flat = []
        for k, v in pairs:
            flat += [pikepdf.String(k), v]
        run.st.IDTree.Names = pikepdf.Array(flat)
    kept_caption(run, 'notes', settle_tables(run, 'notes'))


def op_toc_finalize(run: ApplyRun, _spec):
    stack = [run.DOC]
    while stack:
        n = stack.pop()
        for k in kids(run, n):
            if not is_elem(run, k):
                continue
            if S(k) == 'Link' and S(n) == 'TOCI' and not any(is_objr(run, g) for g in kids(run, k)):
                k.S = pikepdf.Name('/Span')
                ok(run, 'contents: annotation-less Link → Span')
            stack.append(k)
    stack = [run.DOC]
    while stack:
        n = stack.pop()
        for k in kids(run, n):
            if not is_elem(run, k):
                continue
            if S(k) == 'TOCI' and not (
                len(kids(run, k)) == 1 and is_elem(run, kids(run, k)[0]) and S(kids(run, k)[0]) == 'Reference'
            ):
                # #166: left unwrapped when its form runs' index entry can't follow
                why = stm_refusal(run, kids(run, k))
                if why:
                    reject(run, f'contents entry {k.objgen}', f'not wrapped in a Reference: {why}')
                    stack.append(k)
                    continue
                pg = run.pidx[k.Pg.objgen] if '/Pg' in k else None
                # new: the entry's Reference, and beside it the contents list of a list inside its
                # item (#227)
                new, ref, moved = ([], None, [])
                for g in kids(run, k):
                    if k.objgen in run.TOC_ITEMS and is_elem(run, g) and S(g) == 'TOC':
                        new.append(g)
                        ref = None
                        continue
                    if ref is None:
                        ref = run.pdf.make_indirect(
                            pikepdf.Dictionary(
                                Type=pikepdf.Name('/StructElem'),
                                S=pikepdf.Name('/Reference'),
                                P=k,
                                K=pikepdf.Array([]),
                                **({'Pg': k.Pg} if '/Pg' in k else {}),
                            )
                        )
                        new.append(ref)
                        moved.append((ref, []))
                    moved[-1][1].append(g)
                    if isinstance(g, int):
                        pt_set_mcid(run, pg, g, ref)
                    elif is_pmcr(run, g):
                        pt_set_mcid(run, run.pidx[g.Pg.objgen] if '/Pg' in g else pg, int(g.MCID), ref)
                    elif is_mcr(run, g):
                        if isinstance(g.get('/Stm'), pikepdf.Stream) and '/MCID' in g:
                            form_slot_set(run, g, ref)
                    elif is_objr(run, g):
                        if '/StructParent' in g.Obj:
                            pt_set_key(run, int(g.Obj.StructParent), ref)
                    elif is_elem(run, g):
                        tree_set(run, g, '/P', ref)
                if not moved:
                    stack.append(k)
                    continue
                for r, gs in moved:
                    tree_set(run, r, '/K', pikepdf.Array(gs))
                tree_set(run, k, '/K', pikepdf.Array(new))
                ok(run, 'contents: entry wrapped in Reference')
            stack.append(k)


BLOCK = {'P', 'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'L', 'Table', 'Div', 'BlockQuote', 'Figure', 'Note', 'TOC'}


def flatten_refusals(run: ApplyRun, spec):
    """{objgen: why} for the lists of spec that can't be taken apart while the list around them stays one (#227): no item of that list would
    be left with anything of its own, or the inner list stands in it without an item, so plain paragraphs would stand between its items."""
    reindex(run)
    flat, tables_, why = {}, set(), {}
    for it in spec:
        try:
            o = obj(run, it['obj'])
        except Exception:
            continue  # op_flatten reports it
        if o.objgen not in run.parent_of:
            continue
        if mapped(run, S(o)) == 'L':
            flat[o.objgen] = o
        elif mapped(run, S(o)) == 'Table':
            tables_.add(o.objgen)

    def around(o):
        p = run.parent_of.get(o.objgen)
        while p is not None and mapped(run, S(p)) != 'L' and p.objgen not in tables_:
            p = run.parent_of.get(p.objgen)
        return p

    def own(n, depth=0):
        return depth < 40 and any(
            not is_elem(run, k) or k.objgen not in flat and own(k, depth + 1) for k in kids(run, n)
        )

    while True:
        now, left = {}, {}
        for g, o in flat.items():
            outer = around(o)
            if outer is None or outer.objgen in flat or outer.objgen in tables_:
                continue
            if outer.objgen not in left:
                left[outer.objgen] = any(
                    own(k) for k in kids(run, outer) if is_elem(run, k) and mapped(run, S(k)) == 'LI'
                )
            if run.parent_of[g].objgen == outer.objgen:
                now[g] = WHY_BETWEEN_ITEMS
            elif not left[outer.objgen]:
                now[g] = WHY_NO_ITEM_LEFT
        if not now:
            return why
        why.update(now)
        for g in now:
            del flat[g]  # it stays a list, so a list inside it is judged by it, and it is content of the list around it


WHY_NO_ITEM_LEFT = (
    'the list around it would have no item left; flatten the outer list instead, which takes this one with it'
)


WHY_BETWEEN_ITEMS = 'it stands between the items of another list, not inside one; flatten the outer list instead, which takes this one with it'


def lists_kept_inside(run: ApplyRun, spec: list[Any]) -> set[tuple[int, int]]:
    """#227 (295r): the lists that the work order keeps. One inside a flattened list stays a list, unless it is flattened by name."""
    named = {str(it.get('obj')) for it in spec if isinstance(it, dict)}
    kept = set()
    for it in run.wo.get('keep_lists') or []:
        try:
            tag = obj(run, it['obj'])
        except Exception:
            continue  # op_list_rule reports it
        if str(it['obj']) not in named and mapped(run, S(tag)) == 'L':
            kept.add(tag.objgen)
    return kept


def op_flatten(run: ApplyRun, spec):
    kept = lists_kept_inside(run, spec)

    def convert(n, depth=0):
        if depth > 40:
            return
        if n.objgen in kept:
            ok(run, 'flatten: list inside kept as a list (work order)')
            return
        t = mapped(run, S(n))
        for k in kids(run, n):
            if is_elem(run, k):
                convert(k, depth + 1)
        if t in ('L', 'LI', 'Table', 'TR', 'THead', 'TBody', 'TFoot'):
            new = 'Div'
        elif t in ('LBody', 'TD', 'TH'):
            new = 'Div' if any(is_elem(run, k) and mapped(run, S(k)) in BLOCK | {'Div'} for k in kids(run, n)) else 'P'
        elif t == 'Lbl':
            new = 'Span'
        # its table or list goes, and nothing gave it a tag
        elif t == 'Caption' and depth and mapped(run, S(run.parent_of[n.objgen])) in ('L', 'Table'):
            new = 'Div' if any(is_elem(run, k) and mapped(run, S(k)) in BLOCK | {'Div'} for k in kids(run, n)) else 'P'
            run.log.setdefault('flattened_captions', []).append(
                {
                    'obj': f'{n.objgen[0]} {n.objgen[1]}',
                    'page': run.eff_pg.get(n.objgen),
                    'text': excerpt(elem_gaptext(run, n)),
                }
            )
        else:
            return
        run.FLAT_ORIG[n.objgen] = t  # the back-matter rebuild reads a flattened list as the list it was
        n.S = pikepdf.Name('/' + new)
        if '/A' in n:
            del n['/A']  # list / table attributes no longer apply

    done = set()
    refused = flatten_refusals(run, spec)

    def mark(n, depth=0):
        if n.objgen in kept:
            return
        done.add(n.objgen)
        if depth < 40:
            for k in kids(run, n):
                if is_elem(run, k):
                    mark(k, depth + 1)

    for it in spec:
        o = obj(run, it['obj'])
        if o.objgen in done:
            ok(run, 'flatten: nested list/table already flattened with its parent')
            continue
        if o.objgen in run.LIST_RULE:
            ok(run, 'flatten: already a paragraph by the one-item list rule')
            continue
        if o.objgen not in run.parent_of:
            if not superseded(run, 'flatten', o):
                reject(run, f'flatten {it["obj"]}', 'not in the structure tree')
            continue
        if mapped(run, S(o)) not in ('L', 'Table'):
            reject(run, f'flatten {it["obj"]}', f'{S(o)} is not a list or table')
            continue
        if o.objgen in refused:
            reject(run, f'flatten {it["obj"]}', refused[o.objgen])
            continue
        mark(o)
        kind = mapped(run, S(o))
        convert(o)
        ok(run, f'flatten: false {"list" if kind == "L" else "table"} → paragraphs')
    run.FLATTENED.update(done)
    reindex(run)


def op_list_rule(run: ApplyRun, _spec=None):
    """One-item lists that are really paragraphs: OpenDataLoader sometimes takes a paragraph's first word ("as", "at",
    a year) for a list label. An L with exactly one LI made of one Lbl and one LBody, whose label is not a list marker
    (listrule.py), becomes one P holding the label and body content in reading order. When the body goes on with blocks of its
    own (a list of chapters under "Part I"), the label and the text before them become a P, and the blocks follow it unchanged
    in a plain group (#227). listrule.plan() decides, for the audit too. Always runs; a list the work order names in keep_lists
    stays a list, and one it flattens is left to op_flatten when the rule would open it or leave it. The list keeps its ID;
    the ParentTree points its content at the new P."""
    reindex(run)
    keep = set()
    for it in run.wo.get('keep_lists') or []:
        try:
            keep.add(obj(run, it['obj']).objgen)
        except Exception:
            reject(run, f'keep_lists {it}', 'not an object in the file')
    asked = set()  # what the work order flattens: that takes everything inside with it
    for it in run.wo.get('flatten') or []:
        try:
            asked.add(obj(run, it['obj']).objgen)
        except Exception:
            pass  # op_flatten reports it
    # one that can't be taken apart is still the rule's
    asked -= set(flatten_refusals(run, run.wo.get('flatten') or []))
    # both at once: `flatten` names it, so it doesn't stay a list, and the log says so once
    for num, gen in sorted(keep & asked):
        reject(run, f'keep_lists {num} {gen}', 'the work order flattens this list too')
    keep -= asked

    def by_work_order(n):
        while n is not None and n.objgen not in asked and n.objgen not in keep:
            n = run.parent_of.get(n.objgen)
        return n is not None and n.objgen in asked  # inside a list that is kept, op_flatten takes nothing (#227)

    res = run.log['list_rule'] = {'flattened': [], 'opened': [], 'kept': [], 'skipped': []}
    for el, par in all_elems(run):
        if mapped(run, S(el)) != 'L':
            continue
        plan = listrule.plan(
            el,
            mapped(run, S(par)),
            run.bind(kids),
            run.bind(is_elem),
            lambda n: mapped(run, S(n)),
            run.bind(elem_text),
            run.bind(stm_refusal),  # #166: its form runs' index entry must follow them
            lambda n: run.eff_pg.get(n.objgen) in run.PICTURE_PAGES,
        )
        if plan is None:
            continue
        li, lbl, body, epg = plan.li, plan.lbl, plan.body, run.eff_pg.get(el.objgen)
        entry = {'obj': f'{el.objgen[0]} {el.objgen[1]}', 'page': epg, 'label': plan.label}
        if el.objgen in keep:
            res['kept'].append(entry)
            ok(run, 'one-item list kept as a list (work order)')
            continue
        if plan.case != listrule.PARAGRAPH and asked and by_work_order(el):
            res.setdefault('by_work_order', []).append(entry)
            continue
        if plan.case == listrule.LEAVE:
            res['skipped'].append({**entry, 'why': plan.why})
            continue
        if plan.case == listrule.PARAGRAPH:
            new = moved_kids(run, lbl, epg) + moved_kids(run, body, epg)
            tops = [el]
            for k in new:
                if is_elem(run, k):
                    tree_set(run, k, '/P', el)
            set_kids(run, el, new)
            el.S = pikepdf.Name('/P')
            point_at(run, el, new, epg)
        else:
            lpg, bpg = run.eff_pg.get(li.objgen), run.eff_pg.get(body.objgen)
            lead = moved_kids(run, lbl, lpg) + moved_kids(run, body, lpg)[: plan.cut]
            blocks = kids(run, body)[plan.cut :]
            for k in blocks:  # tags only: one without its own page takes the body's with it
                if '/Pg' not in k and bpg and bpg != epg:
                    tree_set(run, k, '/Pg', run.pages[bpg - 1].obj)
                tree_set(run, k, '/P', el)
            for k in lead:
                if is_elem(run, k):
                    tree_set(run, k, '/P', li)
            set_kids(run, li, lead)
            li.S = pikepdf.Name('/P')
            point_at(run, li, lead, lpg)
            set_kids(run, el, [li] + blocks)
            el.S = pikepdf.Name('/Div')
            tops = [li, *blocks]
        for x in (el, li):
            if '/A' in x:
                del x['/A']
        if plan.lang:  # the tag that named the language is gone: each piece keeps it
            for x in tops:
                if x.objgen in (el.objgen, li.objgen) or '/Lang' not in x:
                    x.Lang = pikepdf.String(plan.lang)
        if plan.case == listrule.PARAGRAPH:
            run.LIST_RULE.add(el.objgen)
            res['flattened'].append({**entry, 'text': elem_gaptext(run, el)})
            ok(run, 'one-item list → paragraph (rule)')
        else:
            res['opened'].append({**entry, 'text': elem_gaptext(run, li)})
            ok(run, 'one-item list → paragraph and what it holds (rule)')
    reindex(run)


def fix_notes(run: ApplyRun):
    """Mechanical, whatever the work order says: Note tags proven empty are removed; every other Note gets a unique
    /ID (kept if it already has one nobody else uses), and the IDTree is rebuilt from the tree when anything changed."""
    reindex(run)
    notes = [(el, par) for el, par in all_elems(run) if mapped(run, S(el)) == 'Note']
    if not notes:
        return
    refs = struct_refs(run)
    removed = 0
    ks = KidSets(run)
    for el, par in notes:
        if provably_empty(run, el, refs) and ks.has(par, el):
            set_kids(run, par, without(kids(run, par), el))
            removed += 1
            ks.drop(par, el)
            run.log['empty_notes_removed'].append({'obj': f'{el.objgen[0]} {el.objgen[1]}', 'in': S(par)})
            ok(run, 'notes: empty Note tag removed (no content; nothing refers to it)')
    seen, added, n = set(), 0, 0
    for el, _ in all_elems(run):
        cur = bytes(el.ID) if '/ID' in el else None
        if mapped(run, S(el)) == 'Note' and (cur is None or cur in seen):
            while True:
                n += 1
                nid = f'note-auto-{n:04d}'.encode()
                if nid not in seen:
                    break
            el.ID = pikepdf.String(nid)
            cur = nid
            added += 1
            ok(run, 'notes: unique /ID added')
        if cur is not None:
            seen.add(cur)
    if added or removed:
        rebuild_idtree(run)
