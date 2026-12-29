"""apply_back.py: a book's paragraphs, lists and pieces of content, read for the steps that build its back matter, contents and notes.

    apply_back.setup(run)            which of those steps run, and what they start from
    _bm_collect(run)                 every paragraph and heading in reading order, with its tag
    _bm_lists(run, …), _bm_units(run, …)     the lists that can be taken apart, and the content of paragraphs piece by piece
    _bm_refresh_parents(run, …)      the language records' parent types, after tags moved
    fix_rule_headings(run)           what a person chose for a heading that a rule added or changed (lib/ruleheads.py)
    heading_list(run)                the headings as they are now, for the report

The steps: lib/apply_backmatter.py (bibliographies and the index), lib/apply_contents.py and lib/apply_notes.py.
"""

import collections, re

import pikepdf

from lib import backmatter, headlist, ruleheads, settings
from lib.apply_outline import fix_outline, title_chars
from lib.apply_run import ApplyRun, _stale, ok, reject
from lib.apply_tables import table_attr
from lib.apply_text import GT, box_of, desc_runs, elem_chars, elem_gaptext
from lib.apply_tree import GROUPING, S, all_elems, is_elem, kids, mapped, reindex, run_of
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
            TX[e.objgen] = GT(run, title_chars(run, e))  # spaces from gaps: words drawn as runs of their own read apart
        return TX[e.objgen]

    keep, rheads = [], []  # rheads: the running heads left out, (page, text), for plan()
    # a P that reads "Bibliography" or "Index" is a heading too; one with the page number beside it is a running
    # head: left out, a heading too ("422 Index" tagged H1 by an auto-tagger: #209 testing ground); too long for
    # either: read only if a section needs it
    for i, b in enumerate(blocks):
        if b['kind'] == 'head' or (b['kind'] == 'entry' and mapped(run, S(belem[i])) == 'P' and not b['custom']):
            cs_ = title_chars(run, belem[i])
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
