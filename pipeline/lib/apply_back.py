"""apply_back.py: the parts of a book that a reader looks things up in: bibliographies and the index, the contents pages, and the
headings that the contents pages prove.

    apply_back.setup(run)            which steps run
    fix_contents(run)                a contents page written again from its printed lines (lib/contents.py)
    fix_contents_heads(run)          a paragraph that the contents name becomes a heading (lib/contentsheads.py)
    fix_rule_headings(run)           what a person chose for a heading that a rule added or changed (lib/ruleheads.py)
    heading_list(run)                the headings as they are now, for the report
    fix_backmatter(run)              BibEntry and Index (lib/backmatter.py)

Marked content is moved whole, never changed. Every check of a page or section comes before the first write, and one that fails
keeps its tags and is listed.
"""

import collections, functools, re
from collections.abc import Callable
from typing import Any

import pikepdf

from lib import backmatter, contents, contentsheads, headlist, ruleheads, settings, structrows
from lib.apply_outline import fix_outline
from lib.apply_parts import _ids_named, _reference_map, point_at, stm_refusal
from lib.apply_run import ApplyRun, _stale, obj, ok, reject
from lib.apply_tables import table_attr
from lib.apply_text import GT, ai_order, box_of, desc_runs, elem_chars, elem_gaptext, group_lines, pp
from lib.apply_tree import (
    CT_INLINE,
    CT_SPOKEN,
    GROUPING,
    S,
    all_elems,
    is_container,
    is_elem,
    kids,
    mapped,
    mcr,
    new_elem,
    reindex,
    run_of,
    set_kids,
    tree_set,
    without,
)
from lib.sections import excerpt
from lib.workorder_check import STANDARD_TYPES


def setup(run: ApplyRun) -> None:
    run.BM_STEP = settings.not_off('APPLY_BACKMATTER')
    # review 08 §3 A: entries rebuilt from the lines (off: as before)
    run.BM_REBUILD = settings.not_off('APPLY_BACKMATTER_REBUILD')
    run.BM_NOWRAP = set()  # paragraphs a rebuild made for a subheading between entries: never wrapped
    # paragraphs a rebuild left as entries (new or kept): its section's own, never cut by R3's run rule
    run.BM_REBUILT = set()
    run.BM_READ = set()  # of those, the new ones: one printed entry each, read from the lines (lined up by the read)
    # of those, an author's block in an author-date list (#227): (its longest work's length, the text that was measured, for the
    # check mode)
    run.BM_WORK = {}
    run.BM_HDR = None  # the IDs table cells name in /Headers (_bm_lists), read once
    # #220, check mode only: kept per-parent answers compared again, by answer, and direct-object parents
    run.BM_KEPT = collections.Counter()
    run.CT_STEP = settings.not_off('APPLY_CONTENTS')
    run.CT_ITEMS = []  # the entries fix_contents built, for the next step
    run.CT_HEADS = settings.not_off('APPLY_CONTENTS_HEADS')


# ================================================================== #209: bibliography entries and the index (lib/backmatter)
# #209 (Executor: recognize Index and Bibliography structure by shape and tag Index / BibEntry). Runs after every Span is
# written (fix_language_parts, spoken_finish: review 02 H1) and after the RoleMap fixes, before the tag-tree index is
# rebuilt: each bibliography entry's content moves into a BibEntry inside its P (or LBody), and an index's heading and entries
# into one Index under the grouping element that holds them. Every section is checked whole before anything is written, and
# one entry that can't be moved refuses its whole section (nothing is half-tagged). The Spans the language, hyphen, split-word
# and spoken-text steps wrote inside a wrapped entry keep their place; their records name BibEntry as their parent, as verify
# finds it. APPLY_BACKMATTER=off turns the step off.
BM_SKIP = {
    'TOC',
    'TOCI',
    'Table',
    'TR',
    'TH',
    'TD',
    'Figure',
    'Caption',
    'Note',
    'BibEntry',
    'Index',
    'Lbl',
    'Formula',
    'Form',
    'Artifact',
}
BM_HEADS = {'H': None, 'H1': 1, 'H2': 2, 'H3': 3, 'H4': 4, 'H5': 5, 'H6': 6}
BM_HOLDERS = {'Document', 'Part', 'Art', 'Sect', 'Div'} | set(GROUPING)


def _bm_type(run: ApplyRun, n):
    t = mapped(run, S(n))
    return t if t in STANDARD_TYPES or t in BM_HEADS else S(n)


def _bm_listtype(run: ApplyRun, n):
    """_bm_type, but a list part the work order flattened (op_flatten: L and LI to Div, Lbl to Span, LBody to P or Div)
    reads as the part it was: the rebuild takes such a list apart like an auto-tagger's (Sample T18: a label left in a
    Span under a Div held an index entry's last page number)."""
    return run.FLAT_ORIG.get(n.objgen) or _bm_type(run, n)


def _bm_refresh_parents(run: ApplyRun, bm_new):
    """After fix_backmatter() dissolves lists (L/LI/LBody -> P) and/or wraps entries in BibEntry or Index and reindexes,
    refresh r['parent_type'] for every span record in LANG/HYR/SPOKEN/SPLITR whose actual new parent (or Case B
    grandparent outside a /Lang Span) is an element fix_backmatter() created (`bm_new`), so verify.py checks the real tree."""
    if not bm_new:
        return
    for r in run.LANG['spans'] + run.HYR['written'] + run.SPOKEN['written'] + run.SPLITR['written']:
        if not r.get('parent_type') or not r.get('page'):
            continue
        ms = list(r.get('mcids') or ([r['mcid']] if r.get('mcid') is not None else []))
        if ms:
            el = run.owner.get((r['page'], ms[0]))
            if el is None:
                fo = run.fowner.get((r['page'], ms[0])) or []
                el = fo[0][0] if fo else None
        elif r.get('children'):
            m0 = r['children'][0]['mcids'][0]
            e0 = run.owner.get((r['page'], m0))
            if e0 is None:
                fo = run.fowner.get((r['page'], m0)) or []
                e0 = fo[0][0] if fo else None
            el = run.parent_of.get(e0.objgen) if e0 is not None else None
        else:
            continue
        if not isinstance(el, pikepdf.Dictionary):
            continue
        par = run.parent_of.get(el.objgen)
        if not isinstance(par, pikepdf.Dictionary) or par.objgen == run.st.objgen:
            continue
        if par.objgen in bm_new:
            r['parent_type'] = S(par)
        elif r.get('case') == 'B' and '/Lang' in par:
            gpar = run.parent_of.get(par.objgen)
            if isinstance(gpar, pikepdf.Dictionary) and gpar.objgen != run.st.objgen and gpar.objgen in bm_new:
                r['parent_type'] = S(gpar)


BM_INDEX_GROUPS = 4  # an index split into more places than this is refused (mixed_container)


def _bm_has_index(run: ApplyRun, e, depth=0):
    if mapped(run, S(e)) == 'Index':
        return True
    return depth < 40 and any(_bm_has_index(run, k, depth + 1) for k in kids(run, e) if is_elem(run, k))


def _bm_index_groups(run: ApplyRun, h, M, under, depth=0, E=frozenset()):
    """Where an index's blocks M sit under holder h: [(holder, lo, hi)], each a run of h's kids that holds index blocks and
    nothing else (kids with no blocks, such as figures or running heads left out, go with the run they sit inside). A kid
    holding index blocks and other text is a holder split in turn (fishers, #209 fix 4: the index's start shares a Div with
    the last chapters and the bibliography); anything else that mixes them, or more than BM_INDEX_GROUPS places, is None.
    E: index blocks with no text (fishers: four paragraphs at the Document's root holding only an off-page link), counted as
    holding nothing, so they never make a place of their own."""
    out, part = [], None  # part: [lo, hi, holds a member]

    def close():
        if part and part[2]:
            out.append((h, part[0], part[1]))

    lk = kids(run, h)
    for p_, k in enumerate(lk):
        u = under.get(k.objgen, set()) - E if is_elem(run, k) else set()
        if u and u <= M:
            part = [part[0], p_, True] if part else [p_, p_, True]
        elif not u:
            if part:
                part[1] = p_
        else:
            close()
            part = None
            if u & M:
                if depth > 20 or (mapped(run, S(k)) not in BM_HOLDERS and S(k) not in BM_HOLDERS):
                    return None
                sub = _bm_index_groups(run, k, M, under, depth + 1, E)
                if sub is None:
                    return None
                out += sub
    close()
    out = [(h_, lo, _trim(run, h_, lo, hi, under, E)) for h_, lo, hi in out]
    return out if 0 < len(out) <= BM_INDEX_GROUPS else None


def _trim(run: ApplyRun, h, lo, hi, under, E=frozenset()):
    """A run's trailing kids with no blocks (taken in while it might go on) are left where they are."""
    lk = kids(run, h)
    while hi > lo and not (is_elem(run, lk[hi]) and under.get(lk[hi].objgen, set()) - E):
        hi -= 1
    return hi


def _bm_work(run: ApplyRun, n):
    """{'work': the length kept for a paragraph a rebuild made} ({}: none), good only while the paragraph holds the text it was measured on."""
    got = run.BM_WORK.get(n.objgen)
    if got is None:
        return {}
    if run.TREE_CHECK and got[1] != _bm_letters(elem_chars(run, n)):
        _stale(run, f'the kept length of a longest work differs from its paragraph ({n.objgen})')
    return {'work': got[0]}


def _bm_letters(cs):
    return sorted(c['text'] for c in cs if c['text'].strip())


def _bm_collect(run: ApplyRun):
    """The blocks lib/backmatter reads (headings, paragraphs and list bodies, in document order), their elements, the
    running heads left out, and text(i)."""
    reindex(run)
    els = all_elems(run)
    inside, bad, spoken, has_block = {run.DOC.objgen}, set(), set(), set()
    for n, par in reversed(els):  # children before parents: does an element hold a block below it?
        if not isinstance(par, pikepdf.Dictionary):
            continue
        t = _bm_type(run, n)
        if t == 'P' or t == 'LBody' or t in BM_HEADS or n.objgen in has_block:
            has_block.add(par.objgen)
    blocks, belem = [], []
    for n, par in els:  # document order
        pog = par.objgen if isinstance(par, pikepdf.Dictionary) else None
        if pog not in inside:
            continue
        og = n.objgen
        inside.add(og)
        t = _bm_type(run, n)
        lbl_only = (
            t == 'Lbl'
            and isinstance(par, pikepdf.Dictionary)
            and _bm_type(run, par) == 'LI'
            and not any(is_elem(run, k) and _bm_type(run, k) == 'LBody' for k in kids(run, par))
        )
        #   ^ a list item left with only its label (its empty LBody removed: Sample T3's years as labels, each work's text in
        #     paragraphs of its own): the label is read as a paragraph, so its year reaches the plan and the rebuild
        if (
            pog in bad
            or (t in BM_SKIP or S(n) in BM_SKIP)
            and not lbl_only
            or og in run.MOVED_TEXT
            and t not in BM_HEADS
        ):
            bad.add(og)
            continue  # #227: a text a person placed is no entry
        if pog in spoken or '/ActualText' in n or '/Alt' in n:
            spoken.add(og)
        pg = run.eff_pg.get(og)
        if t in BM_HEADS:
            blocks.append(
                {
                    'kind': 'head',
                    'level': BM_HEADS[t],
                    'style': S(n),
                    'custom': False,
                    'page': pg,
                    'spoken': og in spoken,
                }
            )
            belem.append(n)
        elif ((t == 'P' or t == 'LBody') and og not in has_block) or lbl_only:
            blocks.append(
                {
                    'kind': 'entry',
                    'level': None,
                    'style': S(n),
                    'custom': S(n) not in STANDARD_TYPES and t == 'P',
                    'page': pg,
                    'spoken': og in spoken,
                    **({'nowrap': True} if og in run.BM_NOWRAP or lbl_only else {}),
                    **({'own': True} if any(is_elem(run, k) and S(k) == 'BibEntry' for k in kids(run, n)) else {}),
                    **({'rebuilt': True} if og in run.BM_REBUILT else {}),
                    **({'read': True} if og in run.BM_READ else {}),
                    **_bm_work(run, n),
                }
            )
            belem.append(n)
    TX = {}

    def etext(e):
        if e.objgen not in TX:
            TX[e.objgen] = elem_gaptext(run, e)  # spaces from gaps: words drawn as runs of their own read apart
        return TX[e.objgen]

    keep, rheads = [], []  # rheads: the running heads left out, (page, text), for plan()
    # a P that reads "Bibliography" or "Index" is a heading too; one with the page number beside it is a running
    # head: left out, a heading too ("422 Index" tagged H1 by an auto-tagger: #209 testing ground); too long for
    # either: read only if a section needs it
    for i, b in enumerate(blocks):
        if b['kind'] == 'head' or (b['kind'] == 'entry' and mapped(run, S(belem[i])) == 'P' and not b['custom']):
            cs_ = elem_chars(run, belem[i])
            if len(cs_) > 80:
                keep.append(i)
                continue
            tx_ = TX[belem[i].objgen] = GT(run, cs_)
            if backmatter.running_head(tx_):
                rheads.append((b.get('page'), tx_))
                continue
            if b['kind'] == 'entry' and backmatter.heading_kind(tx_):
                b['kind'] = 'head'
        keep.append(i)
    blocks, belem = [blocks[i] for i in keep], [belem[i] for i in keep]

    def text(i):
        return etext(belem[i])

    return blocks, belem, rheads, text


BM_LIST_PARTS = ('Lbl', 'LBody')


def _bm_lists(run: ApplyRun, E, belem, apart=()):
    """Review 08 §3 A (T3's and Sample T14's author-date layout): the lists an auto-tagger made inside a section (years as
    Lbl, the rest in LBody, items cutting across the printed entries). A list is dissolved by the rebuild only when its
    items hold only Lbl and LBody (an LBody only runs, Spans, Links, paragraphs of those, or a list of the same shape
    (Sample T15, T1: one nested list), taken apart with it), nothing in the chain carries spoken text, alt text, an ID or
    a language of its own, and every item lies inside the section, or after its last paragraph (Sample T1: a numbered
    list whose last item the section's trim left out; the rebuilt book must then take those entries too, or nothing is
    written). apart: the paragraphs plan() set apart as prose or names (#227): one that is an item of such a list goes with
    it, since the auto-tagger's item may be a piece of an entry. Returns ({outermost L objgen: {'L', 'first': its first paragraph, 'blocks', 'lang'}}, paragraphs after the
    section to take in, None) or (None, None, why)."""
    bidx, Es = {e.objgen: i for i, e in enumerate(belem)}, set(E)
    lists, extra, plain = {}, set(), set()
    CHAIN = ('L', 'LI', 'LBody', 'Lbl', 'P')
    T_ = run.bind(_bm_listtype)

    def top(e):  # the outermost L above a list paragraph
        cur, found = e, None
        for _ in range(12):
            par = run.parent_of.get(cur.objgen)
            if not isinstance(par, pikepdf.Dictionary) or T_(par) not in CHAIN:
                break
            if T_(par) == 'L':
                found = par
            cur = par
        return found

    if run.BM_HDR is None:  # IDs a table cell's /Headers names: an element holding one is never removed
        run.BM_HDR = set()
        for n_, _ in all_elems(run):
            h_ = table_attr(n_, '/Headers')
            if isinstance(h_, pikepdf.Array):
                run.BM_HDR |= {bytes(x) for x in h_ if isinstance(x, pikepdf.String)}

    def bad(n_):  # an /ID nothing names (an auto-tagger's, Sample T15, T28) goes with the list;
        # fix_index clears it
        return any(k_ in n_ for k_ in ('/ActualText', '/Alt', '/E')) or ('/ID' in n_ and bytes(n_.ID) in run.BM_HDR)

    def check(L, langs, inside, depth=0):
        if bad(L):
            return 'list_spoken_text'
        langs.add(str(L.get('/Lang', '')))
        for li in kids(run, L):
            if not is_elem(run, li) or T_(li) != 'LI':
                return 'list_shape'
            if bad(li):
                return 'list_spoken_text'
            langs.add(str(li.get('/Lang', '')))
            for part in kids(run, li):
                if not is_elem(run, part) or T_(part) not in BM_LIST_PARTS:
                    return 'list_shape'
                if bad(part):
                    return 'list_spoken_text'
                langs.add(str(part.get('/Lang', '')))
                inside.append(part)
                for k in kids(run, part):
                    if is_elem(run, k) and T_(k) == 'P':
                        if bad(k):
                            return 'list_spoken_text'
                        if any(is_elem(run, k2) and T_(k2) not in ('Span', 'Link') for k2 in kids(run, k)):
                            return 'list_shape'
                        langs.add(str(k.get('/Lang', '')))
                        inside.append(k)
                    elif is_elem(run, k) and T_(k) == 'L':
                        if depth >= 2:
                            return 'list_shape'
                        why = check(k, langs, inside, depth + 1)
                        if why:
                            return why
                    elif is_elem(run, k) and T_(k) not in ('Span', 'Link'):
                        return 'list_shape'
        return None

    last = max(E)
    for m in E:
        e = belem[m]
        L = top(e)
        if L is None:
            if _bm_type(run, e) != 'P':
                return None, None, 'list_items'
            continue
        if L.objgen in plain:
            continue
        if L.objgen in lists:
            lists[L.objgen]['blocks'].add(m)
            continue
        langs, inside = set(), []
        why = check(L, langs, inside)
        bl = {bidx[x.objgen] for x in inside if x.objgen in bidx}
        out_ = bl - Es
        if why is None and len(langs - {''}) > 1:
            why = 'list_languages'  # two languages in one list's chain
        if why is None and any(x < last and x not in apart for x in out_):
            why = 'list_outside_section'  # an item of it lies before or among others
        # a list the work order flattened that can't be taken apart: its paragraphs are rebuilt as paragraphs, as before (nothing
        # refused for it)
        if why and L.objgen in run.FLAT_ORIG:
            plain.add(L.objgen)
            continue
        if why:
            return None, None, why
        extra |= out_
        lists[L.objgen] = {'L': L, 'first': min(bl | {m}), 'blocks': bl | {m}, 'lang': next(iter(langs - {''}), '')}
    return lists, extra, None


def _bm_units(run: ApplyRun, belem, E, lists=None):
    """The content of paragraphs E, kid by kid in order: {'block', 'kid', 'chars', 'atomic', 'pg'}. An element kid (a Span, a
    Link), an annotation or a run drawn in a form moves whole (atomic); a page run may be cut (stage d). A list from
    _bm_lists gives its items' Lbl and LBody content (a paragraph inside an LBody opened, a nested list taken item by
    item), all under its first paragraph, with 'anchor': the outermost L (the rebuilt paragraphs take its place). 'in': the
    element the kid stands in."""
    units, done, lst_of = [], set(), {}
    for li in (lists or {}).values():
        for m in li['blocks']:
            lst_of[m] = li
    bidx = {e.objgen: i for i, e in enumerate(belem)}

    def unit(m, k, pg, el, anchor=None, orig=None):
        if is_elem(run, k):
            units.append(
                {
                    'block': m,
                    'kid': k,
                    'chars': elem_chars(run, k),
                    'atomic': True,
                    'pg': pg,
                    'in': el,
                    'anchor': anchor,
                    'orig': orig,
                }
            )
            return
        r = run_of(run, k, pg)
        units.append(
            {
                'block': m,
                'kid': k,
                'chars': run.RI.chars_at(*r) if r and r[0] else [],
                'atomic': r is None or r[1] is not None,
                'pg': pg,
                'in': el,
                'anchor': anchor,
                'orig': orig,
            }
        )

    def emit(L, li, top_):
        for it in kids(run, L):  # orig: the item's own paragraph (its LBody, or the first paragraph in it)
            body = next((p_ for p_ in kids(run, it) if is_elem(run, p_) and _bm_listtype(run, p_) == 'LBody'), None)
            orig = (
                None
                if body is None
                else bidx.get(
                    body.objgen,
                    next((bidx[k.objgen] for k in kids(run, body) if is_elem(run, k) and k.objgen in bidx), None),
                )
            )
            for part in kids(run, it):
                ppg = run.eff_pg.get(part.objgen) or run.eff_pg.get(it.objgen) or run.eff_pg.get(L.objgen)
                for k in kids(run, part):
                    if is_elem(run, k) and _bm_listtype(run, k) == 'P':
                        for k2 in kids(run, k):
                            unit(li['first'], k2, run.eff_pg.get(k.objgen) or ppg, k, top_, orig)
                    elif is_elem(run, k) and _bm_listtype(run, k) == 'L':
                        emit(k, li, top_)
                    else:
                        unit(li['first'], k, ppg, part, top_, orig)

    for m in E:
        li = lst_of.get(m)
        if li is not None:
            if li['L'].objgen in done:
                continue
            done.add(li['L'].objgen)
            emit(li['L'], li, li['L'])
            continue
        e = belem[m]
        pg = run.eff_pg.get(e.objgen)
        for k in kids(run, e):
            unit(m, k, pg, e)
    return units


def _bm_printed(units, ents, grp):
    """The units' indexes with each new group's units in printed order (read_entries' 'order'; a unit with no characters
    after the unit before it) and every other unit where it was. One pass: each group's units gathered, then sorted."""
    members, pos, last = collections.defaultdict(list), {}, collections.defaultdict(lambda: -1.0)
    for u in range(len(units)):
        g_ = grp(u)
        if g_[0] != 'new':
            continue
        if g_[1] not in pos:
            pos[g_[1]] = {v: n for n, v in enumerate(ents[g_[1]].get('order') or [])}
        k = pos[g_[1]].get(u)
        last[g_] = float(k) if k is not None else last[g_] + 0.001
        members[g_].append((last[g_], u))
    out, placed = [], set()
    for u in range(len(units)):
        g_ = grp(u)
        if g_[0] != 'new':
            out.append(u)
            continue
        if g_ in placed:
            continue
        placed.add(g_)
        out += [v for _, v in sorted(members[g_])]
    return out


def _bm_in_columns(groups, ents, units, visual, parent):
    """The rebuilt entries that start on a page read top to bottom, column by column (read_entries' 'visual_pages'), in that
    printed order (#227: an auto-tagger's paragraphs cut across the columns left the right column's entry before the left
    one's last). Only the entries change places among themselves, under one parent; every old paragraph stays where it was."""
    slots = collections.defaultdict(list)
    for i, (g_, m) in enumerate(groups):
        if not visual or g_[0] != 'new':
            continue
        pg = next((c['pg'] for u in ents[g_[1]].get('order') or [] for c in units[u]['chars'] if c.get('pg')), None)
        par = parent(m)
        if pg in visual and isinstance(par, pikepdf.Dictionary):
            slots[pg, par.objgen].append(i)
    out = list(groups)
    for at in slots.values():
        for i, e_ in zip(at, sorted(groups[i][0][1] for i in at)):
            out[i] = (('new', e_), groups[i][1])
    return out


def _bm_left_out(apart, blocks, text):
    """The paragraphs of a bibliography that are no entries (#227: a note of prose at the head of a part, a list of names),
    as plan() told them: each by its page and opening text, for the record and for verify's own reading of the section."""
    return (
        {
            'left_out': [
                {'page': blocks[m].get('page'), 'starts': text(m)[:40], 'why': why} for m, why in sorted(apart.items())
            ]
        }
        if apart
        else {}
    )


def _bm_whole_notes(run: ApplyRun, r, units, notes, belem):
    """read_entries' answer r, with each paragraph of notes (prose or names inside a list, set apart by plan()) that it cut at its
    lines put together again as one entry marked 'note' (#227). A note set flush left, or with only its first line set in, has its
    lines on the margin where entries start, so each line would become an entry of its own. A piece of an entry isn't one: its lines
    are turnovers, or what starts in it opens as an entry does."""
    ents, at = r['entries'], {belem[m].objgen: m for m in notes}
    us_of = collections.defaultdict(list)
    for u, un in enumerate(units):
        if un['in'].objgen in at and un['chars']:
            us_of[at[un['in'].objgen]].append(u)
    for m, us in us_of.items():
        mine = set(us)
        on = [e for e in ents if not mine.isdisjoint(e['order'])]
        starts = [
            backmatter.norm(GT(run, [units[u]['chars'][k] for u, f, l in e['parts'] for k in range(f, l + 1)]))
            for e in on
            if e['order'][0] in mine
        ]
        no = sum(not backmatter.opens_entry(t) for t in starts)
        if 2 * no <= len(starts) or len(starts) == 1 and not starts[0][:1].islower():
            continue
        note = {
            'kind': 'entry',
            'lines': 1,
            'note': m,
            'parts': [(u, 0, len(units[u]['chars']) - 1) for u in us],  # one line: never too long
            'order': list(dict.fromkeys(u for e in on for u in e['order'] if u in mine)),
        }
        # its first line may have gone to the entry above it
        before = next(i for i, e in enumerate(ents) if e is on[0]) + (on[0]['order'][0] not in mine)
        tangled = [ents[i] for i in r['tangled']]
        for e in on:
            e['parts'] = [x for x in e['parts'] if x[0] not in mine]
            e['order'] = [u for u in e['order'] if u not in mine]
        ents = [e for e in (*ents[:before], note, *ents[before:]) if e['parts']]
        r = {**r, 'entries': ents, 'tangled': [i for i, e in enumerate(ents) if any(e is x for x in tangled)]}
    return r


def _bm_refused(failed: list[dict[str, Any]], rec: dict[str, Any], why: str, **more: Any) -> None:
    """Records a section that is not rebuilt, with its record as it is by now."""
    failed.append({**rec, 'why': why, **more})


def _bm_holds_index(run: ApplyRun, par: Any) -> bool:
    return any(_bm_has_index(run, k) for k in kids(run, par) if is_elem(run, k))


def _bm_in_index(run: ApplyRun, e: Any, kept: dict[Any, bool]) -> bool:
    """Whether a paragraph stands in an Index already, or beside one. kept: {its parent's objgen: whether that holds one}."""
    cur = e
    while isinstance(cur, pikepdf.Dictionary) and cur.objgen != run.st.objgen:
        if mapped(run, S(cur)) == 'Index':
            return True
        cur = run.parent_of.get(cur.objgen)
    par = run.parent_of.get(e.objgen)
    if not isinstance(par, pikepdf.Dictionary):
        return False
    if par.objgen == (0, 0):
        if run.TREE_CHECK:
            run.BM_KEPT['direct'] += 1
        return _bm_holds_index(run, par)
    if par.objgen not in kept:
        kept[par.objgen] = _bm_holds_index(run, par)
        if run.TREE_CHECK:
            run.BM_KEPT['read_yes' if kept[par.objgen] else 'read_no'] += 1
    elif run.TREE_CHECK:
        run.BM_KEPT['kept_yes' if kept[par.objgen] else 'kept_no'] += 1
        if kept[par.objgen] != _bm_holds_index(run, par):
            _stale(run, 'a kept back-matter parent answer differs')
    return kept[par.objgen]


def _bm_group_of(own: dict[int, Any], stay: set[int], units: list[dict[str, Any]], u: int) -> tuple[str, int]:
    """The paragraph that unit u goes into: ('new', its entry), or ('old', its own paragraph) when that entry stays as it is."""
    o = own[u]
    return ('old', units[u]['block']) if o == 'old' or o in stay else ('new', o)


def _bm_parent_of(run: ApplyRun, lists_at: dict[int, dict[str, Any]], belem: list[Any], m: int) -> Any:
    """What holds paragraph m, or the dissolved list that begins with it (lists_at: {its first paragraph: the list})."""
    return run.parent_of.get((lists_at[m]['L'] if m in lists_at else belem[m]).objgen)


def _bm_entry_chars(units: list[dict[str, Any]], entry: dict[str, Any]) -> list[dict[str, Any]]:
    return [units[u]['chars'][k] for u, f, l in entry['parts'] for k in range(f, l + 1)]


def _bm_stays_plain(
    units: list[dict[str, Any]], group_of: Callable[[int], tuple[str, int]], plain: set[int], m: int
) -> bool:
    """Whether a paragraph set apart stays one: not a piece of an entry read with it (a list's last item). plain: the entries that
    become plain paragraphs."""
    us = [u for u, un in enumerate(units) if (un['block'] if un.get('orig') is None else un['orig']) == m]
    return not us or any(group_of(u)[0] == 'old' or group_of(u)[1] in plain for u in us)


def _bm_rebuild(run: ApplyRun, cands, blocks, belem, text, rheads):
    """Review 08 §3 A: the sections whose paragraphs don't follow the printed entries (an auto-tagger's), read again from
    their lines (backmatter.read_entries) and written as one paragraph per printed entry, the marked content moved, never
    changed. Every gate is checked, and the book planned again with the rebuilt paragraphs in place (plan() must then take
    the section), before anything is written. An entry whose run also holds another entry's text keeps its old paragraph,
    with that other entry (both listed); past REBUILD_REFUSED_MAX of the entries, the section stays as it was.
    Returns {'written': sections written, 'records': [...], 'failed': [...]}."""
    out = {'written': 0, 'records': [], 'failed': [], 'created': set()}
    todo, bmc = [], _bm_chars(run, belem)
    for cd in cands:
        rec = {'kind': cd['kind'], 'heading': text(cd['head']), 'page': blocks[cd['head']].get('page')}

        fail = functools.partial(_bm_refused, out['failed'], rec)
        E = [m for m in cd['entries'] if blocks[m]['kind'] == 'entry']
        if not E:
            continue
        if cd['kind'] == 'index':  # a publisher-tagged index already carries Index tags: never rebuild it
            # #220: one answer per parent for this check (an auto-tagged index's paragraphs share one parent, often the
            # Document: each one read every kid of it again, 250 s on a scanned book). Nothing in this check loop writes
            # to the tag tree (the rebuilds are written after it, in the `for … in todo` loop), so a parent's answer
            # can't change while it is kept; the dict is new for each candidate all the same. A direct-object parent
            # (objgen (0, 0), which objgen can't tell apart) is never kept. Check mode (APPLY_TREE_CHECK=1) reads every
            # kept answer again and stops on a difference, as kids()' kept /K does.
            par_idx = {}
            if any(_bm_in_index(run, belem[m], par_idx) for m in E):
                continue
        apart = cd.get('apart') or {}
        lists, extra, why_ = _bm_lists(run, E, belem, apart)
        if why_:
            fail(why_)
            continue
        # #227: set apart by plan(), but an item of a list of entries: read with them, and judged again below as part of what it
        # belongs to
        back = {m for m in extra if m in apart and m < max(E)}
        if extra:
            E = sorted(set(E) | extra)  # a list's last items past the section's trim: taken in, judged by the re-plan
        if any(blocks[m].get('spoken') for m in E):
            fail('spoken_text')
            continue
        units = _bm_units(run, belem, E, lists)
        # authors' names tagged as headings (Sample T3)
        ah = cd['kind'] == 'bib' and any(
            blocks[m]['kind'] == 'head' and backmatter.AUTHOR_NAME.match(backmatter.norm(text(m)))
            for m in cd['members']
        )
        rec.update(
            {
                **({'author_heads': True} if ah else {}),
                **_bm_left_out({m: w for m, w in apart.items() if m not in back}, blocks, text),
            }
        )
        r = backmatter.read_entries(cd['kind'], [u['chars'] for u in units], run.bind(GT), author_heads=ah)
        if apart:
            r = _bm_whole_notes(run, r, units, extra & set(apart), belem)
        ents = r['entries']
        if not ents:
            fail('no_lines')
            continue
        uent = collections.defaultdict(set)
        for ei, e_ in enumerate(ents):
            for u, _, _ in e_['parts']:
                uent[u].add(ei)
        own = {u: min(es_) for u, es_ in uent.items()}
        last = {}  # a kid with no characters goes with its paragraph's previous kid, else its next
        for u, un in enumerate(units):
            if u in own:
                last[un['block']] = own[u]
            elif un['block'] in last:
                own[u] = last[un['block']]
        nxt_ = {}
        for u in range(len(units) - 1, -1, -1):
            un = units[u]
            if u in own:
                nxt_[un['block']] = own[u]
            else:
                own[u] = nxt_.get(un['block'], 'old')
        per_block = collections.defaultdict(set)
        for u, o in own.items():
            per_block[units[u]['block']].add(o)
        same = all(len(per_block[m]) == 1 for m in E) and len(set(own.values())) == len(E)
        if same:
            continue  # the paragraphs already are the printed entries: nothing to rebuild
        n_ent = sum(1 for e_ in ents if e_['kind'] == 'entry')
        if r['fit'] < backmatter.ALIGN_MIN:
            fail('lines_not_aligned', lines=r['lines'], fit=round(r['fit'], 3))
            continue
        lmax = backmatter.REBUILD_LINES_MAX_INDEX if cd['kind'] == 'index' else backmatter.REBUILD_LINES_MAX
        too_long = {ei for ei, e_ in enumerate(ents) if e_['kind'] == 'entry' and e_.get('longest', e_['lines']) > lmax}
        #   ^ an entry read longer than REBUILD_LINES_MAX lines (author-date: per work): its lines were misread (Sample T3: years
        #     the auto-tagger put in list labels away from their works); it keeps its old paragraphs, counted against the limit
        if len(too_long) > backmatter.REBUILD_REFUSED_MAX * len(ents):
            fail(
                'entry_too_long',
                lines=max(ents[ei].get('longest', ents[ei]['lines']) for ei in too_long),
                entries=len(too_long),
            )
            continue
        stay = set(r['tangled']) | too_long
        for u, es_ in uent.items():
            if len(es_) > 1:
                stay |= es_  # a run across an entry boundary: its entries keep their old paragraph
        # an entry joining paragraphs of different languages, or of different kinds
        ms_of = collections.defaultdict(set)
        for u, o in own.items():
            if o != 'old':
                ms_of[o].add(units[u]['block'])
        # a dissolved list's content: paragraphs, in its language
        lfirst = {li['first']: li for li in (lists or {}).values()}
        for ei, ms in ms_of.items():
            langs = {lfirst[m]['lang'] if m in lfirst else str(belem[m].get('/Lang', '')) for m in ms}
            types = {'P' if m in lfirst else S(belem[m]) for m in ms}
            if len(langs) > 1 or len(types) > 1:
                stay.add(ei)
        if len(stay) > backmatter.REBUILD_REFUSED_MAX * len(ents):
            fail('entries_cannot_move', entries=n_ent, cannot_move=len(stay))
            continue
        grp = functools.partial(_bm_group_of, own, stay, units)
        xonly = {
            ei
            for ei in range(len(ents))
            if extra and all(units[u].get('orig') in extra for u, es_ in uent.items() if ei in es_)
        }
        #   ^ entries made only of a list's items taken in from past the section: plain paragraphs if the re-plan leaves them out
        xonly |= {ei for ei, e_ in enumerate(ents) if 'note' in e_}
        # one made of items set apart by plan(): prose or names once its lines are read together too, a plain
        # paragraph, recorded for verify; else an entry like any other
        for ei in sorted(xonly) if back else ():
            was = {
                apart[m]
                for m in (
                    [ents[ei]['note']]
                    if 'note' in ents[ei]
                    else [units[u]['orig'] for u, es_ in uent.items() if ei in es_]
                )
                if m in back
            }
            if not was:
                continue
            cs = _bm_entry_chars(units, ents[ei])
            t_ = GT(run, cs)
            why = (
                'prose'
                if backmatter.prose_paragraph(t_)
                else 'names'
                if 'names' in was and backmatter.names_only(t_)
                else None
            )
            if why is None:
                xonly.discard(ei)
                continue
            rec.setdefault('left_out', []).append(
                {'page': next((c['pg'] for c in cs if c.get('pg')), None), 'starts': t_[:40], 'why': why}
            )
        if any(un.get('anchor') is not None and grp(u)[0] == 'old' for u, un in enumerate(units)):
            fail('list_cannot_move', entries=n_ent)
            continue  # a dissolved list leaves nothing behind
        groups, seen_ = [], set()
        for u in range(len(units)):
            g_ = grp(u)
            if g_ not in seen_:
                seen_.add(g_)
                groups.append((g_, units[u]['block']))
        groups = _bm_in_columns(
            groups,
            ents,
            units,
            r.get('visual_pages') or (),
            functools.partial(_bm_parent_of, run, lfirst, belem),
        )
        gchars = collections.defaultdict(list)
        for u in _bm_printed(units, ents, grp):
            un, g_ = units[u], grp(u)
            if g_[0] == 'new':
                gchars[g_] += [un['chars'][k] for uu, f, l in ents[g_[1]]['parts'] if uu == u for k in range(f, l + 1)]
            else:
                gchars[g_] += un['chars']
        Es = set(E)
        vb, vc, vg = [], [], {}  # the book planned again, the rebuilt paragraphs in place
        for i, b in enumerate(blocks):
            if i not in Es:
                vb.append(b)
                vc.append(None)
                continue
            for g_, m in groups:
                if m != i:
                    continue
                cs = gchars[g_]
                head_ = g_[0] == 'new' and ents[g_[1]]['kind'] == 'head'
                vb.append(
                    {
                        'kind': 'entry',
                        'level': None,
                        'style': 'P',
                        'custom': False,
                        'spoken': False,
                        'page': next((c['pg'] for c in cs if c.get('pg')), b.get('page')),
                        **(
                            {'nowrap': True}
                            if head_
                            else ({} if g_[0] == 'new' and g_[1] in xonly else {'rebuilt': True})
                        ),
                        **({'read': True} if g_[0] == 'new' and not head_ else {}),
                        **({'work': ents[g_[1]]['work']} if g_[0] == 'new' and 'work' in ents[g_[1]] else {}),
                    }
                )
                vc.append(cs)
                vg[len(vb) - 1] = g_
        vt, orig_of = {}, {id(b): i for i, b in enumerate(blocks)}

        def vtext(i, vb=vb, vc=vc, vt=vt, orig_of=orig_of):
            if vc[i] is None:
                return text(orig_of[id(vb[i])])
            if i not in vt:
                vt[i] = GT(run, vc[i])
            return vt[i]

        def vchars(i, vb=vb, vc=vc, orig_of=orig_of):
            return vc[i] if vc[i] is not None else bmc(orig_of[id(vb[i])])

        vpl = backmatter.plan(vb, len(run.pages), vtext, run.TOC_PAGES, chars=vchars, running=rheads)
        hit = next(
            (
                s_
                for s_ in vpl['sections']
                if s_['kind'] == cd['kind']
                and s_['heading'] == rec['heading']
                and (s_['pages'] or [None])[0] == rec['page']
            ),
            None,
        )
        if hit is None:
            why = next(
                (
                    r_['why']
                    for r_ in vpl['refused']
                    if r_['kind'] == cd['kind'] and r_['heading'] == rec['heading'] and r_['page'] == rec['page']
                ),
                'not_taken',
            )
            fail('still_refused', refused=why, entries=n_ent)
            continue
        mine = {i for i, b in enumerate(vb) if b.get('rebuilt') and vc[i] is not None}
        # a bibliography: the entries that get a BibEntry
        took = set(hit['wrap'] if cd['kind'] == 'bib' else hit['members'])
        # a rebuilt paragraph left untagged: allowed only after the section's last entry, reading as a contributor's note
        left = mine - took
        if (
            left
            and cd['kind'] == 'bib'
            and took
            and min(left) > max(took)
            and all(backmatter.bio_like(vtext(i)) for i in left)
        ):
            xonly = xonly | {vg[i][1] for i in left if vg[i][0] == 'new'}
            left = set()
        nt = [
            {
                'page': vb[i].get('page'),
                'chars': len(vtext(i)),
                'starts': vtext(i)[:40],
                'why': 'outside_section'
                if i not in hit['members']
                else ('too_long' if len(backmatter.norm(vtext(i))) > backmatter.BIB_LONG else 'too_short')
                if not backmatter.wrappable(vtext(i), vb[i].get('work'))
                else 'before_first_citation'
                if i < min(took or [i + 1])
                else 'not_lined_up',
            }
            for i in sorted(left)
        ]
        # a few the re-plan leaves out (a subheading, a year alone): plain paragraphs, counted with the entries not moved under
        # the same 10%
        if left and len(left) + len(stay) <= backmatter.REBUILD_REFUSED_MAX * len(ents):
            rec.update(not_tagged=len(left), not_tagged_entries=nt)
            left = set()
        if left:  # every rebuilt entry tagged in the section planned again, or nothing is written
            fail('section_cut', entries=n_ent, taken=len(mine & took), not_tagged=nt[:5])
            continue
        # review 10 F5: each entry not moved, by page and opening text, so verify can match the ones it finds loose
        stay_e = [ei for ei in sorted(stay) if ents[ei]['kind'] == 'entry']
        if stay_e:
            held = [_bm_entry_chars(units, ents[ei]) for ei in stay_e]
            rec['cannot_move_entries'] = [
                {'page': next((c['pg'] for c in cs if c.get('pg')), None), 'starts': GT(run, cs)[:40]} for cs in held
            ]
        why_f = stm_refusal(
            run,
            [
                units[u]['kid']
                for u in range(len(units))
                if grp(u)[0] == 'new' and isinstance(units[u]['kid'], pikepdf.Dictionary)
            ],
        )
        # review 10 F2: a moved form run whose index entry can't be set (a shared form, no /StructParents), checked before any write
        if why_f:
            fail('stm_refusal', form=why_f, entries=n_ent)
            continue
        told = {m: w for m, w in apart.items() if m not in back}
        late = rec.pop('left_out', [])[len(told) :]  # those of back, judged above
        plain = {m: w for m, w in told.items() if _bm_stays_plain(units, grp, xonly, m)}
        if said := _bm_left_out(plain, blocks, text).get('left_out', []) + late:
            rec['left_out'] = said
        todo.append((cd, rec, E, units, ents, own, stay, groups, n_ent, r, lists, xonly, gchars))
    # every check made: now the writes
    for cd, rec, E, units, ents, own, stay, groups, n_ent, r, lists, xonly, gchars in todo:
        grp = functools.partial(_bm_group_of, own, stay, units)
        newp, us_of, keep_of = {}, collections.defaultdict(list), collections.defaultdict(list)
        # a rebuilt paragraph's runs in printed order (an OCR layer may write a work's year after its text: Sample T3); an old one's
        # as they were
        for u in _bm_printed(units, ents, grp):
            g_ = grp(u)
            us_of[g_].append(u)
            if g_[0] == 'old':
                keep_of[units[u]['block']].append(units[u]['kid'])
        for g_, m in groups:
            if g_[0] != 'new':
                continue
            us = us_of[g_]
            old = units[us[0]].get('anchor') or belem[units[us[0]]['block']]
            par = run.parent_of.get(old.objgen)
            ks = []
            for u in us:
                k = units[u]['kid']
                if isinstance(k, int):
                    k = mcr(run, units[u].get('pg') or run.eff_pg.get(belem[units[u]['block']].objgen), k)
                ks.append(k)
            pg0 = next((c['pg'] for u in us for c in units[u]['chars'] if c.get('pg')), run.eff_pg.get(old.objgen))
            # a kid (run, annotation, tag) with no page of its own took its old paragraph's: under a
            # paragraph set on another page (an entry carried over a page), it gets its page
            for u, k in zip(us, ks):
                upg = units[u].get('pg')
                if isinstance(k, pikepdf.Dictionary) and '/Pg' not in k and upg and upg != pg0:
                    tree_set(run, k, '/Pg', run.pages[upg - 1].obj)
                #   ^ Sample T14: runs drawn in page 227's form, moved under a paragraph of page 226, read as page 226's
            np_ = new_elem(run, 'P', par, ks, pg=pg0, **({'Lang': old.Lang} if '/Lang' in old else {}))
            for k in ks:
                if is_elem(run, k):
                    tree_set(run, k, '/P', np_)
            point_at(run, np_, [k for k in ks if not is_elem(run, k)], pg0)
            newp[g_] = np_
            out['created'].add(np_.objgen)
            if ents[g_[1]]['kind'] == 'head':
                run.BM_NOWRAP.add(np_.objgen)
            elif g_[1] not in xonly:
                run.BM_REBUILT.add(np_.objgen)
            if ents[g_[1]]['kind'] != 'head':
                run.BM_READ.add(np_.objgen)
            if 'work' in ents[g_[1]]:
                run.BM_WORK[np_.objgen] = (ents[g_[1]]['work'], _bm_letters(gchars[g_]))
        repl_of = collections.defaultdict(list)
        for g_, mm in groups:
            repl_of[mm].append(g_)
        lst_of = {m: li for li in lists.values() for m in li['blocks']}
        for m in dict.fromkeys(E):
            li = lst_of.get(m)
            if li is not None and m != li['first']:
                continue  # a dissolved list: replaced once, at its first paragraph
            e = li['L'] if li is not None else belem[m]
            par = run.parent_of.get(e.objgen)
            keep = keep_of.get(m, []) if li is None else []
            repl = [newp[g_] if g_[0] == 'new' else e for g_ in repl_of[m]]
            if keep:
                set_kids(run, e, keep)
                run.BM_REBUILT.add(e.objgen)  # an old paragraph left holding entries that couldn't move
            lk = kids(run, par)
            eg = e.objgen  # #220: the object number first, is_elem only on a match (same answer)
            pos = next(i for i, k in enumerate(lk) if getattr(k, 'objgen', None) == eg and is_elem(run, k))
            set_kids(run, par, lk[:pos] + repl + lk[pos + 1 :])
        out['written'] += 1
        out['records'].append(
            {
                **rec,
                'paragraphs': len(E),
                'entries': n_ent,
                'subheadings': sum(1 for e_ in ents if e_['kind'] == 'head'),
                'lines': r['lines'],
                'fit': round(r['fit'], 3),
                **({'cannot_move': len(stay)} if stay else {}),
                **({'lists_dissolved': len(lists)} if lists else {}),
                **({'layout': r['layout']} if r.get('layout') else {}),
                **({'visual_pages': r['visual_pages']} if r.get('visual_pages') else {}),
            }
        )
    return out


def _bm_chars(run: ApplyRun, belem):
    """chars(i) for backmatter.plan: a paragraph's characters, with its list item's label in front when it is an LBody (or
    the first paragraph inside one): the line-up check reads the lines as printed, so a numbered list whose turnovers sit
    under the text (Sample T1: "(1) T. Eichten, …") lines up instead of reading each first line as indented."""

    def lbl(e):
        body = e if _bm_type(run, e) == 'LBody' else run.parent_of.get(e.objgen)
        if not isinstance(body, pikepdf.Dictionary) or _bm_type(run, body) != 'LBody':
            return []
        first = next((k for k in kids(run, body) if is_elem(run, k)), None)
        if body is not e and (first is None or first.objgen != e.objgen):
            return []  # not the LBody's first paragraph
        li = run.parent_of.get(body.objgen)
        if not isinstance(li, pikepdf.Dictionary) or _bm_type(run, li) != 'LI':
            return []
        out_ = []
        for k in kids(run, li):
            if is_elem(run, k) and k.objgen == body.objgen:
                break
            if is_elem(run, k) and _bm_type(run, k) == 'Lbl':
                out_ += elem_chars(run, k)
        return out_

    return lambda i: lbl(belem[i]) + elem_chars(run, belem[i])


# ================================================================== #227: contents pages built from their printed lines (lib/contents)
# op_toc makes whole tags into entries, so a contents page that an auto-tagger read as lists or many-line paragraphs gets no
# contents tags, or items holding several entries. Here each such page is read from its printed lines and written again as TOC >
# TOCI > Reference: the marked content is moved, never changed, and the page looks the same. Every check comes before the first
# write; a page that fails one keeps its tags and is listed for a person. APPLY_CONTENTS=off turns the step off.
# tags taken apart; what stands in them moves whole
CT_CHAIN = {'TOC', 'TOCI', 'Reference', 'L', 'LI', 'Lbl', 'LBody', 'P'}
CT_SAID = 120  # an item named in the report: its text is cut after this many characters


def _ct_holder(run: ApplyRun, n):
    t = _bm_listtype(run, n)
    return (
        t in BM_HOLDERS
        and n.objgen not in run.FLAT_ORIG
        and not (t == 'Div' and any(not is_elem(run, x) for x in kids(run, n)))
    )


def _ct_blocks(run: ApplyRun, e, out, lang, spoken):
    """The document's blocks in reading order: {'e': tag, 'par': its parent, 'kind', 'lang', 'spoken'}. kind: 'chain' (can be
    taken apart) or 'other' (a heading, a figure, a table: left where it is, and a boundary between two parts of a contents
    page). lang: the language the tags around it give it; spoken: one of those tags carries spoken text, alt text or an expansion."""
    for k in kids(run, e):
        if not is_elem(run, k):
            continue
        if _ct_holder(run, k):
            _ct_blocks(run, k, out, str(k.get('/Lang', '')) or lang, spoken or any(x in k for x in CT_SPOKEN))
            continue
        out.append(
            {
                'e': k,
                'par': e,
                'kind': 'chain' if _bm_listtype(run, k) in ('TOC', 'L', 'P') else 'other',
                'lang': lang,
                'spoken': spoken,
            }
        )
    return out


def _ct_units(run: ApplyRun, top):
    """The content of one block, kid by kid: ([{'kid', 'chars', 'pg', 'page', 'item', 'lang'}], the tags taken apart, None) or
    (None, None, why). item: the number of the block's own child it stands in (a list's item), so that a list can keep the items
    of another page; lang: a language set inside the block."""
    units, tags, why = [], [], []

    def go(n, pg, lang, item, depth):
        if depth > 12 or any(k in n for k in CT_SPOKEN):
            why.append('spoken_text')
            return
        pg = run.eff_pg.get(n.objgen) or pg
        lang = str(n.get('/Lang', '')) or lang
        tags.append(n)
        for j, k in enumerate(kids(run, n)):
            it = j if depth == 0 and S(top) != 'P' else item
            if is_elem(run, k) and _bm_listtype(run, k) in CT_CHAIN:
                go(k, pg, lang, it, depth + 1)
                continue
            if is_elem(run, k):
                if _bm_listtype(run, k) not in CT_INLINE:
                    why.append('holds_other_tags')
                    return
                cs = elem_chars(run, k)
                page = next((c['pg'] for c in cs if c.get('pg')), run.eff_pg.get(k.objgen) or pg)
            else:
                r = run_of(run, k, pg)
                cs = run.RI.chars_at(*r) if r and r[0] else []
                page = r[0] if r and r[0] else pg
            units.append({'kid': k, 'chars': cs, 'pg': pg, 'page': page, 'item': it, 'lang': lang})

    go(top, run.eff_pg.get(top.objgen), '', 0, 0)
    return (None, None, why[0]) if why else (units, tags, None)


def _ct_top_line(run: ApplyRun, p):
    """The page's first printed line with words, whether it is tagged or hidden as a running head: "INDEX" names the page either way."""
    cs = [{**c, 'pg': p} for c in run.PL.pages[p - 1].chars]
    for l in contents.rows([cs]):
        t = ' '.join(GT(run, backmatter.line_chars(l, [cs])).split())
        if sum(c.isalpha() for c in t) >= 3:
            return t
    return ''


def _ct_leads(s, us, blocks):
    """The block each item of one part of a page is written at. Items under tags of one language go to the first of that
    language's blocks, never under a tag with another. None when the languages take turns, so an item would leave its place."""
    out, seen, now = [], [], None
    for it in s:
        bi = us[it['order'][0]][0]
        la = blocks[bi]['lang'].lower()
        if now is None or la != now[0]:
            if la in seen or now is not None and bi <= now[1]:
                return None
            seen.append(la)
            now = (la, bi)
        out.append(now[1])
    return out


def _ct_languages(us: list[Any], blocks: list[dict[str, Any]], u: int) -> tuple[str, str]:
    """The language in force around unit u's block, and in the unit itself."""
    block = blocks[us[u][0]]['lang']
    return block.lower(), (us[u][1]['lang'] or block).lower()


def fix_contents(run: ApplyRun):
    out = run.log['contents'] = {'built': [], 'refused': []}
    if not run.CT_STEP:
        out['off'] = True
        return
    if run.DOC is None:
        return
    page_no = lambda p: isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= len(run.pages)
    pr = (run.wo.get('toc') or {}).get('pages') if isinstance(run.wo.get('toc'), dict) else None
    want = {p for p in run.TOC_PAGES if page_no(p)}
    if (
        isinstance(pr, list)
        and len(pr) == 2
        and all(page_no(p) for p in pr)
        and 0 <= pr[1] - pr[0] < contents.PAGES_MAX
    ):
        want |= set(range(pr[0], pr[1] + 1))
    if not want:
        return
    if len(want) > contents.PAGES_MAX or len(run.pages) >= 20 and len(want) > max(10, len(run.pages) // 4):
        out['refused'] = [{'page': p, 'why': 'too_many_pages'} for p in sorted(want)]
        return
    # a page left out of the middle
    between = {p for p in range(1, len(run.pages) + 1) if p not in want and p - 1 in want and p + 1 in want}
    reindex(run)
    # on: page -> the numbers of its blocks, in reading order
    lang0, blocks, on = (
        str(run.DOC.get('/Lang', '')) or str(run.pdf.Root.get('/Lang', '')),
        [],
        collections.defaultdict(list),
    )
    for b in _ct_blocks(run, run.DOC, [], lang0, any(k in run.DOC for k in CT_SPOKEN)):
        e = b['e']
        ps = pp(run, e) & (want | between)
        if not ps:
            continue
        # a contents list made of a list is read again like the list it was
        b.update(
            units=[], tags=[], why='spoken_text' if b['spoken'] else None, made=e.objgen in run.TOC_MADE - run.TOC_LISTS
        )
        if S(e) == 'TOC' and e.objgen not in run.TOC_MADE:
            b['kind'], b['why'] = 'other', 'own_contents'  # the publisher's, or another tool's
        elif b['kind'] == 'chain':
            us, tags, why = _ct_units(run, e)
            b['why'] = b['why'] or why
            if us is not None:
                b['units'], b['tags'] = us, tags
                ps = {u['page'] for u in us} & (want | between)
        blocks.append(b)
        for p in ps:
            on[p].append(len(blocks) - 1)
    # stands: op_toc's result is kept; nums: a page's own page numbers; under: the names under the titles of the
    # page before
    plan, refused, stands, nums, after, under = ({}, {}, set(), {}, None, ())

    def has(bi, p):
        return [u for u in blocks[bi]['units'] if u['page'] == p]

    for p in sorted(want | between):
        bs = on.get(p, [])
        bad = [blocks[i]['why'] for i in bs if blocks[i]['why']]
        if 'own_contents' in bad:
            continue
        if p >= run.INDEX_FROM or p in run.NOTES:
            refused[p] = {'why': 'index_start' if p >= run.INDEX_FROM else 'notes_pages'}
            continue
        if bad:
            refused[p] = {'why': bad[0]}
            continue
        segs, cur = [], []  # segs: [[(block, unit)]], the page's content between its headings
        heads = [(_ct_top_line(run, p), 0)]
        for i in bs:
            if blocks[i]['kind'] == 'other':
                if cur:
                    segs.append(cur)
                cur = []
                if _bm_type(run, blocks[i]['e']) in BM_HEADS:
                    heads.append((' '.join(elem_gaptext(run, blocks[i]['e']).split()), len(segs)))
            else:
                cur += [(i, u) for u in has(i, p)]
        if cur:
            segs.append(cur)
        r = contents.read_page(
            [[[c for c in u['chars'] if c.get('pg') == p] for _, u in s] for s in segs],
            len(run.pages),
            run.bind(GT),
            after == p - 1,
            heads,
            p,
            before := under if after == p - 1 else (),
        )
        if 'why' in r:
            refused[p] = {k: r[k] for k in ('why', 'kind', 'entries', 'items', 'lines') if k in r}
            continue
        nums[p], under = r['numbers'], r['under']
        made = [i for i in bs if blocks[i]['made']]
        if made:  # op_toc's own result stands when each of its items holds one entry
            held = {id(u) for i in made for u in has(i, p)}
            loose = sum(
                1
                for si, s in enumerate(r['segments'])
                for it in s
                if it['kind'] == 'entry' and not any(id(segs[si][u][1]) in held for u in it['parts'])
            )
            crowd = structrows.crowded(
                [((i, u['item']), p, c) for i in made for u in has(i, p) for c in u['chars']], len(run.pages)
            )
            if not crowd and loose < contents.ENTRIES_MIN:
                stands.add(p)
                after = p
                continue
        got, why, x = [], None, {}
        for si, s in enumerate(r['segments']):
            own, us = {}, segs[si]
            for ii, it in enumerate(s):
                for u in it['parts']:
                    own.setdefault(u, []).append(ii)
            for u in range(len(us)):  # content with no characters goes with what stands before it in its block
                if u in own:
                    continue
                near = [v for v in (*range(u - 1, -1, -1), *range(u + 1, len(us))) if v in own]
                v = next((v for v in near if us[v][0] == us[u][0]), near[0] if near else None)
                if v is None:
                    why = 'nothing_read'
                    break
                own[u] = [own[v][-1]]
                s[own[v][-1]]['order'].append(u)
            crossed = sum(len(o) > 1 for o in own.values())
            if crossed:
                why, x = 'run_across_entries', {'runs': crossed}
            if why:
                break
            leads = _ct_leads(s, us, blocks)  # an item in two languages, or one that would move under another language
            if leads is None or any(len({_ct_languages(us, blocks, u) for u in it['order']}) > 1 for it in s):
                why = 'mixed_languages'
                break
            if stm_refusal(run, [u['kid'] for _, u in us if isinstance(u['kid'], pikepdf.Dictionary)]):
                why = 'form_content'
                break
            got += [{'item': it, 'us': [us[u] for u in it['order']], 'at': bi, 'seg': si} for it, bi in zip(s, leads)]
        if why:
            refused[p] = {'why': why, 'entries': r['entries'], **x}
            continue
        plan[p] = {'r': r, 'got': got, 'heads': heads, 'after': after == p - 1, 'under': [list(x) for x in before]}
        after = p

    def leave(p, why):
        refused[p] = {'why': why, 'entries': plan.pop(p)['r']['entries']}

    refs, _, dests, _ = _reference_map(run) if plan else ({}, None, set(), None)
    named = _ids_named(run) if plan else {}

    def going():  # the tags that are taken apart whole: a list that says it goes on from another names nothing once both go
        return {
            n.objgen for b in blocks if b['units'] and all(u['page'] in plan for u in b['units']) for n in b['tags']
        }

    # by a bookmark, a tag that stays or a destination: it must stay (the ParentTree follows by itself)
    def named_by(n, gone):
        i = bytes(n.ID) if '/ID' in n else None
        return (
            i is not None
            and (i in dests or bool(named.get(i, set()) - gone))
            or any(not x.startswith('ParentTree') for x in refs.get(n.objgen, ()))
        )

    # a page between two others goes with them; and a list or paragraph that also stands on a page not built: the list keeps that
    # page's items, at its start or end, anything else refuses the page. One page refused can refuse the next: until none is
    def left_out():
        for p in sorted(plan):
            near = [q in plan or q in stands for q in (p - 1, p + 1)]
            if p in between and not (all(near) and contents.carries_on(nums[p], nums[p - 1], nums[p + 1])):
                return [p], 'not_carrying_on'
            if not near[0] and plan[p]['r']['entries'] < contents.ENTRIES_MIN:
                return [p], 'few_entries'
        gone = going()
        for b in blocks:
            mine = {u['page'] for u in b['units']} & set(plan)
            if not mine:
                continue
            if any(named_by(n, gone) for n in b['tags']):
                return sorted(mine), 'named_elsewhere'
            by = collections.defaultdict(set)
            for u in b['units']:
                by[u['item']].add(u['page'] in plan)
            flags = [min(v) for _, v in sorted(by.items())]
            if any(len(v) > 1 for v in by.values()) or sum(a != c for a, c in zip(flags, flags[1:])) > 1:
                return sorted(mine), 'shared_tag'
        return [], None

    ps, why = left_out()
    while ps:
        for p in ps:
            leave(p, why)
        ps, why = left_out()
    gone = going()
    new, at = set(), collections.defaultdict(list)  # at: block -> the new tags that take its place, in order
    for p in sorted(plan):
        for g in plan[p]['got']:
            us, par = g['us'], blocks[g['at']]['par']
            ks = []
            pg0 = next((c['pg'] for _, u in us for c in u['chars'] if c.get('pg')), p)
            for _, u in us:
                k = u['kid']
                if isinstance(k, int):
                    k = mcr(run, u['pg'], k)
                elif '/Pg' not in k and u['pg'] and u['pg'] != pg0:
                    tree_set(run, k, '/Pg', run.pages[u['pg'] - 1].obj)
                ks.append(k)
            lang = next((u['lang'] for _, u in us if u['lang']), '')
            ex = {'Lang': pikepdf.String(lang)} if lang else {}  # set inside the block: kept on the item
            if g['item']['kind'] == 'keep':
                el = hold = new_elem(run, 'P', par, ks, pg=pg0, **ex)
            else:
                el = new_elem(run, 'TOCI', par, [], pg=pg0, **ex)
                hold = new_elem(run, 'Reference', el, ks, pg=pg0)
                set_kids(run, el, [hold])
                new.add(hold.objgen)
            for k in ks:
                if is_elem(run, k):
                    tree_set(run, k, '/P', hold)
            point_at(run, hold, [k for k in ks if not is_elem(run, k)], pg0)
            new.add(el.objgen)
            at[g['at']].append(el)
    pars = {}
    for bi, b in enumerate(blocks):
        if not any(u['page'] in plan for u in b['units']):
            continue
        e, par = b['e'], b['par']
        here = []
        pars[par.objgen] = par
        for el in at.get(bi, []):  # entries side by side stand in one TOC; a page number or running head stays out
            if S(el) == 'P':
                here.append(el)
                continue
            if not (here and S(here[-1]) == 'TOC'):
                here.append(new_elem(run, 'TOC', par, [], pg=run.pidx[el.Pg.objgen]))
                new.add(here[-1].objgen)
            tree_set(run, el, '/P', here[-1])
            set_kids(run, here[-1], kids(run, here[-1]) + [el])
        stay = {u['item'] for u in b['units'] if u['page'] not in plan}
        if stay:
            first_ = min(u['item'] for u in b['units'] if u['page'] in plan) > max(stay)
            set_kids(run, e, [k for j, k in enumerate(kids(run, e)) if j in stay])
            here = [e] + here if first_ else here + [e]
        lk = kids(run, par)
        pos = next(i for i, k in enumerate(lk) if is_elem(run, k) and k.objgen == e.objgen)
        set_kids(run, par, lk[:pos] + here + lk[pos + 1 :])
    for par in pars.values():  # contents that go on from one page to the next, side by side: one TOC
        lk, res = kids(run, par), []
        for k in lk:
            if (
                res
                and is_elem(run, k)
                and k.objgen in new
                and S(k) == 'TOC'
                and is_elem(run, res[-1])
                and res[-1].objgen in new
                and S(res[-1]) == 'TOC'
            ):
                for t in kids(run, k):
                    tree_set(run, t, '/P', res[-1])
                set_kids(run, res[-1], kids(run, res[-1]) + kids(run, k))
            else:
                res.append(k)
        if len(res) != len(lk):
            set_kids(run, par, res)
        # its whole content moved to the entries before it fix_index drops its ID, if it had one
        while (
            not kids(run, par)
            and _bm_type(run, par) in BM_HOLDERS
            and par.objgen != run.DOC.objgen
            and not named_by(par, gone)
        ):
            up = run.parent_of[par.objgen]
            set_kids(run, up, without(kids(run, up), par))
            par = up
    if plan:
        reindex(run)
        _bm_refresh_parents(run, new)
    said = lambda t: t if len(t) <= CT_SAID else t[:CT_SAID].rstrip() + '…'
    in_list = contentsheads.in_lists(
        [(p, plan[p]['heads'], [(g['seg'], g['item']) for g in plan[p]['got']]) for p in sorted(plan)]
    )
    for p in sorted(plan):
        its = [g['item'] for g in plan[p]['got'] if g['item']['kind'] != 'keep']
        n = sum(i['kind'] == 'entry' for i in its)
        out['built'].append(
            {
                'page': p,
                'entries': n,
                'no_number': [said(i['text']) for i in its if i['kind'] == 'heading'],
                'unread': [said(i['text']) for i in its if i['unread']],
                'layout': plan[p]['r']['layout'],
                **{k: True for k, on_ in (('after', plan[p]['after']), ('between', p in between)) if on_},
                **(
                    {'near': near}
                    if (near := [{'line': said(t), 'with': said(i['text'])} for i in its for t in i.get('near', [])])
                    else {}
                ),
                **({'under': plan[p]['under']} if plan[p]['under'] else {}),
            }
        )
        ok(run, 'contents: entries built from the printed lines', n)
        run.CT_ITEMS.extend(
            {
                'page': p,
                'text': g['item']['text'],
                'number': g['item']['number'],
                'unread': bool(g['item']['unread']),
                'starts': g['item']['starts'],
                'in_list': id(g['item']) in in_list,
                'x': min(float(c['x0']) for _, u in g['us'] for c in u['chars'] if c['text'].strip()),
            }
            for g in plan[p]['got']
            if g['item']['kind'] != 'keep'
        )
    out['refused'] = [
        {'page': p, **x, **({'between': True} if p in between else {})}
        for p, x in sorted(refused.items())
        if not (p in between and x['why'] == 'no_lines')
    ]


def fix_contents_heads(run: ApplyRun):
    """#227 (224b H-2): a paragraph that is a title the contents page names, on the page the entry points to, becomes a heading, in a
    book tagged at intake (lib/contentsheads.py). What the AI or a person decided stands: a tag whose type the work order sets, by
    itself or by its style, one whose text is in a table a person made, or one whose change a person turned down (225r C4). A list it took apart
    ("flatten") was judged to be no list, which leaves open what its line is."""
    if run.ROLE != 'intake' or not run.CT_HEADS or not run.CT_ITEMS:
        return
    ai = ai_order(run)
    if not ai:
        return  # reviewed, and what the person turned down isn't known
    said = (
        {obj(run, it['obj']).objgen for o in (run.wo, ai) for it in o.get('retype') or []}
        | group_lines(run)
        | run.IN_TABLE
        | run.RESTORED_OG
    )
    styles = {*(run.wo.get('rolemap') or {}), *(ai.get('rolemap') or {})}
    reindex(run)
    # plain: the document, its sections, and Divs: a paragraph anywhere else is part of something
    lines, els, plain = ([], [], {run.DOC.objgen})
    for e, par in all_elems(run):
        t = _bm_type(run, e)
        og = e.objgen
        inside = isinstance(par, pikepdf.Dictionary) and par.objgen in plain
        if inside and (is_container(run, e) or t == 'Div') and '/ActualText' not in e and '/Alt' not in e:
            plain.add(og)
        if t not in BM_HEADS and t != 'P':
            continue
        cs = [c for c in elem_chars(run, e) if c['text'].strip()]
        if not cs:
            continue
        pg = run.eff_pg.get(og) or cs[0].get('pg')
        short = len(cs) <= contentsheads.LINE_MAX
        lines.append(
            {
                'page': pg,
                'text': elem_gaptext(run, e) if short else '',
                'level': (BM_HEADS[t] or 0) if t in BM_HEADS else None,
                'at': min(c['top'] for c in cs) - run.PL.pages[pg - 1].vis[1] if pg else 0,
                'free': bool(pg)
                and inside
                and og not in said
                and S(e) not in styles
                and '/ActualText' not in e
                and '/Alt' not in e
                and not any(is_elem(run, k) and _bm_type(run, k) not in CT_INLINE for k in kids(run, e)),
            }
        )
        els.append(e)
    r = contentsheads.plan(
        run.CT_ITEMS, lines, lambda p: _ct_top_line(run, p) if 1 <= p <= len(run.pages) else '', run.HEADS_AT
    )

    def told(i):
        og = els[i].objgen
        return {
            **({'obj': f'{og[0]} {og[1]}'} if og in run.INPUT_TAGS else {}),
            'page': lines[i]['page'],
            'text': excerpt(lines[i]['text']),
        }

    run.log['contents_heads'] = {
        **r,
        'made': [{**told(i), 'to': f'H{n}'} for i, n in r['made']],
        'level': [told(i) for i in r['level']],
    }
    for i, row in zip(
        [*(i for i, _ in r['made']), *r['level']],
        [*run.log['contents_heads']['made'], *run.log['contents_heads']['level']],
    ):
        run.RULE_ROWS.append({'step': 'contents_heads', 'row': row, 'el': els[i], 'was': S(els[i])})
        if 'obj' not in row and (b_ := box_of(run, els[i], row['page'])):
            row['y'] = round(b_[1] - run.PL.pages[row['page'] - 1].vis[1], 1)  # how it is found again
    for i, n in r['made']:
        els[i].S = pikepdf.Name(f'/H{n}')
        ok(run, 'heading: a title that the contents page names')
    if not r['made']:
        return
    reindex(run)
    _bm_refresh_parents(run, {els[i].objgen for i, _ in r['made']})
    fix_outline(run)


def heading_list(run: ApplyRun):
    """#227 (283): every heading of the result in reading order, and each line that a rule named, heading or not (lib/headlist.py)."""
    reindex(run)
    rs = ruleheads.rows(run.log)
    hits = ruleheads.match([x['row'] | {'step': x['step']} for x in run.RULE_ROWS], rs)
    mine = {run.RULE_ROWS[i]['el'].objgen: rs[n] for n, i in hits.items()}
    out = []
    # F4a: a heading separated from its text goes by its paragraph's number, as the choice does
    of = {h.objgen: p for p, h in run.SPLIT_HEADS.items()}
    for e, _ in all_elems(run):
        now, r = mapped(run, S(e)), mine.get(e.objgen)
        if r is None and not re.fullmatch('H[1-6]', now):
            continue
        pg = next((p for p, _s, _m in desc_runs(run, e, run.eff_pg.get(e.objgen))), run.eff_pg.get(e.objgen))
        og = of.get(e.objgen, e.objgen)
        x = headlist.entry(
            pg,
            elem_gaptext(run, e),
            S(e),
            now,
            f'{og[0]} {og[1]}' if og in run.INPUT_TAGS else None,
            *((r['id'], r['now']) if r else ()),
        )
        if r and pg and (b := box_of(run, e, pg)):
            # where the page's picture shows it
            x.update(box=[round(v, 1) for v in b], vis=[round(v, 1) for v in run.PL.pages[pg - 1].vis])
        out.append(x)
    return out


def fix_rule_headings(run: ApplyRun):
    """#227 (259): what a person chose for a heading that the two steps above added or changed ("Not a heading", "Use this level"; lib/ruleheads.py).
    It comes after both, so that every other heading of theirs stays as it was. A decided one leaves their lists, which hold what is still to
    check. A choice about a heading the rules didn't touch this time changes nothing, and the log says so."""
    spec = run.wo.get('rule_headings') or []
    if not spec:
        return
    res = run.log['rule_headings'] = {'done': [], 'left': []}
    hits = ruleheads.match([x['row'] | {'step': x['step']} for x in run.RULE_ROWS], spec)
    touched = set()

    def left(it, said, why):
        reject(run, f'rule_headings {it.get("text") or it.get("id")}', why)
        res['left'].append({**said, 'why': why})

    for n, it in enumerate(spec):
        said = {k: it[k] for k in (*ruleheads.SPEC, 'by', 'on') if it.get(k) is not None}
        if n not in hits:
            left(it, said, 'the rule did not add or change this heading this time, so there was nothing to decide')
            continue
        x = run.RULE_ROWS[hits[n]]
        e, row = x['el'], x['row']
        to = it.get('type')
        if to != 'P' and not re.fullmatch('H[1-6]', str(to)):
            left(it, said, 'not a heading level')
            continue
        if mapped(run, S(e)) != (row.get('to') or 'P'):
            left(it, said, 'another step changed this tag afterwards')
            continue
        new = x['was'] if to == 'P' else to
        if S(e) != new:
            e.S = pikepdf.Name('/' + new)
            touched.add(e.objgen)
        ok(run, "heading: a rule's heading decided by a person")
        res['done'].append(
            {**said, **{k: row[k] for k in ('obj', 'page', 'text', 'like') if k in row}, 'was': row.get('to'), 'to': to}
        )
        rows = (
            run.log['missed_h1']
            if x['step'] == 'missed_h1'
            else run.log['contents_heads']['made' if row.get('to') else 'level']
        )
        rows[:] = [r for r in rows if r is not row]
    if touched:
        reindex(run)
        _bm_refresh_parents(run, touched)
        fix_outline(run)


def fix_backmatter(run: ApplyRun):
    import time

    t0 = time.time()
    if not run.BM_STEP:
        run.log['backmatter'] = {'off': True}
        return
    if run.DOC is None:
        return
    blocks, belem, rheads, text = _bm_collect(run)
    pl = backmatter.plan(blocks, len(run.pages), text, run.TOC_PAGES, chars=_bm_chars(run, belem), running=rheads)
    rb = (
        _bm_rebuild(run, pl.pop('rebuild', []), blocks, belem, text, rheads)
        if run.BM_REBUILD
        else {'written': 0, 'records': [], 'failed': [], 'created': set()}
    )
    if rb['written']:  # planned again on the rebuilt paragraphs, then tagged as any section
        blocks, belem, rheads, text = _bm_collect(run)
        pl = backmatter.plan(blocks, len(run.pages), text, run.TOC_PAGES, chars=_bm_chars(run, belem), running=rheads)
    pl.pop('rebuild', None)
    for r_ in rb['records']:  # the section's pages as planned again: where verify reads the lines
        s_ = next(
            (
                s_
                for s_ in pl['sections']
                if (s_['kind'], s_['heading'], (s_['pages'] or [None])[0]) == (r_['kind'], r_['heading'], r_['page'])
            ),
            None,
        )
        r_['pages'] = s_['pages'] if s_ else None
    for f_ in rb['failed']:  # a rebuild tried and refused: its reason on the section's refusal
        r_ = next(
            (
                r_
                for r_ in pl['refused']
                if (r_['kind'], r_['heading'], r_['page']) == (f_['kind'], f_['heading'], f_['page'])
            ),
            None,
        )
        if r_ is not None:
            r_['rebuild'] = {k: v for k, v in f_.items() if k not in ('kind', 'heading', 'page')}
    res = run.log['backmatter'] = {
        'bib_entries': 0,
        'index_sections': 0,
        'index_tags': 0,
        'sections': [],
        'refused': pl['refused'],
        **({'rebuilt': rb['records']} if rb['records'] else {}),
    }

    def refuse(sec, why):
        res['refused'].append(
            {
                'kind': sec['kind'],
                'tier': sec['tier'],
                'heading': sec['heading'],
                'page': (sec['pages'] or [None])[0],
                'why': why,
                'entries': sec['entries'],
            }
        )

    def ancestors(e):
        out_ = [e]
        while True:
            p_ = run.parent_of.get(out_[-1].objgen)
            if not isinstance(p_, pikepdf.Dictionary) or p_.objgen == run.st.objgen:
                return out_
            out_.append(p_)

    under = {}  # element -> the blocks below it (or itself)
    for i_, e_ in enumerate(belem):
        for x in ancestors(e_):
            under.setdefault(x.objgen, set()).add(i_)
    bib_todo, idx_todo = [], []
    for sec in pl['sections']:
        if sec['kind'] == 'bib':
            # printed entries that get no tag: listed for a person
            res.setdefault('untagged_entries', []).extend(sec.get('untagged') or [])
            ents = [
                belem[i]
                for i in sec['wrap']
                if not any(is_elem(run, k) and S(k) == 'BibEntry' for k in kids(run, belem[i]))
            ]
            if not ents:
                continue
            why = next((w for w in (stm_refusal(run, kids(run, e)) for e in ents) if w), None)
            if why:
                refuse(sec, 'stm_refusal')
                continue
            bib_todo.append((sec, ents))
        else:
            mem = [belem[i] for i in sec['members']]
            chains = [ancestors(e) for e in mem]
            common = set(x.objgen for x in chains[0])
            for c in chains[1:]:
                common &= {x.objgen for x in c}
            lca = next((x for x in chains[0] if x.objgen in common), None)
            while lca is not None and mapped(run, S(lca)) not in BM_HOLDERS and S(lca) not in BM_HOLDERS:
                lca = run.parent_of.get(lca.objgen)
                if not isinstance(lca, pikepdf.Dictionary) or lca.objgen == run.st.objgen:
                    lca = None
            if lca is None or any(mapped(run, S(x)) == 'Index' for x in ancestors(lca)):
                refuse(sec, 'mixed_container')
                continue
            M = set(sec['members'])
            grp = _bm_index_groups(run, lca, M, under, E=frozenset(i for i in M if not text(i).strip()))
            if grp is None:
                refuse(sec, 'mixed_container')
                continue
            grp = [
                (h, lo, hi)
                for h, lo, hi in grp
                if not any(_bm_has_index(run, k) for k in kids(run, h)[lo : hi + 1] if is_elem(run, k))
            ]
            if not grp:
                continue  # the publisher's own Index tags already hold it
            if any(
                stm_refusal(run, [k for k in kids(run, h)[lo : hi + 1] if not is_elem(run, k)]) for h, lo, hi in grp
            ):
                refuse(sec, 'stm_refusal')
                continue
            idx_todo.append((sec, grp))
    # every check made: now the writes, then one rebuild of the tag-tree index and parent_type refresh
    bm_new = set(rb.get('created') or ())
    for sec, ents in bib_todo:
        for e in ents:
            ks = kids(run, e)
            epg = run.eff_pg.get(e.objgen)
            be = new_elem(
                run,
                'BibEntry',
                e,
                list(ks),
                pg=run.pidx.get(e.Pg.objgen) if '/Pg' in e else None,
                **({'Lang': e.Lang} if '/Lang' in e else {}),
            )
            bm_new.add(be.objgen)
            # (the entry's /Lang repeated: the runs' owner is now the BibEntry, and checks that read a run's language from its
            #  owner (verify: whole elements tagged haw, publisher conflicts) find the same language there)
            for k in ks:
                if is_elem(run, k):
                    tree_set(run, k, '/P', be)
            point_at(run, be, [k for k in ks if not is_elem(run, k)], epg)
            set_kids(run, e, [be])
        res['bib_entries'] += len(ents)
        ok(run, 'back matter: bibliography entry tagged BibEntry', len(ents))
        res['sections'].append(
            {
                'kind': 'bib',
                'tier': sec['tier'],
                'heading': sec['heading'],
                'pages': sec['pages'],
                'entries': len(ents),
                **({'aligned': sec['aligned']} if sec.get('aligned') else {}),
                **_bm_left_out(sec.get('apart'), blocks, text),
            }
        )
    for sec, grp in idx_todo:
        res['index_sections'] += 1
        res['index_tags'] += len(grp)
        ok(run, 'back matter: index wrapped in Index')
        res['sections'].append(
            {
                'kind': 'index',
                'tier': sec['tier'],
                'heading': sec['heading'],
                'pages': sec['pages'],
                'entries': sec['entries'],
                **({'index_tags': len(grp)} if len(grp) > 1 else {}),
            }
        )
    # later places first in each holder: an earlier one's place stays right (holders never overlap: a holder that is split is
    # never inside another group's slice)
    for h, lo, hi in sorted((g for _, grp in idx_todo for g in grp), key=lambda g: -g[1]):
        lk = kids(run, h)
        sl = lk[lo : hi + 1]
        ix = new_elem(run, 'Index', h, list(sl))
        bm_new.add(ix.objgen)
        for k in sl:
            if is_elem(run, k):
                tree_set(run, k, '/P', ix)
        point_at(run, ix, [k for k in sl if not is_elem(run, k)], run.eff_pg.get(h.objgen))
        set_kids(run, h, lk[:lo] + [ix] + lk[hi + 1 :])
    res['sections'].sort(key=lambda s_: (s_['pages'] or [0])[0])
    if not res.get('untagged_entries'):
        res.pop('untagged_entries', None)
    if bib_todo or idx_todo or rb['written']:
        reindex(run)  # review 10 F2: also after a rebuild whose sections were then refused
        _bm_refresh_parents(run, bm_new)  # #223 survey 23 item 1: refresh parent_type from actual post-backmatter tree
    res['seconds'] = round(time.time() - t0, 2)
