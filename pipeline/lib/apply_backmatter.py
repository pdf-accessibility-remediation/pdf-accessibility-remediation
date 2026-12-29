"""apply_backmatter.py: a bibliography's entries tagged BibEntry, and an index wrapped in Index (lib/backmatter.py finds both).

    fix_backmatter(run)              the step
    _bm_rebuild(run, …)              first, the sections whose paragraphs are not the printed entries, read again from their lines

lib/apply_back.py reads the blocks, lists and pieces of content that this works on, and holds its starting state. A section is checked
whole before anything of it is written; marked content is moved, never changed.
"""

import collections, functools
from collections.abc import Callable
from typing import Any

import pikepdf

from lib import backmatter
from lib.apply_back import BM_HOLDERS, _bm_chars, _bm_collect, _bm_letters, _bm_lists, _bm_refresh_parents, _bm_units
from lib.apply_parts import point_at, stm_refusal
from lib.apply_run import ApplyRun, _stale, ok
from lib.apply_text import GT
from lib.apply_tree import S, is_elem, kids, mapped, mcr, new_elem, reindex, set_kids, tree_set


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


class _Rebuild:
    """What _bm_rebuild knows of the book. A paragraph is named by its place in `blocks`."""

    blocks: list[dict[str, Any]]  # the book's paragraphs, as _bm_collect() reads them
    belem: list[Any]  # their tags
    text: Callable[[int], str]
    rheads: Any  # the running heads
    bmc: Callable[[int], list]  # a paragraph's characters (_bm_chars)
    out: dict[str, Any]  # what the step returns
    todo: list[tuple]  # the sections that passed every check

    def __init__(self, blocks, belem, text, rheads):
        self.blocks = blocks
        self.belem = belem
        self.text = text
        self.rheads = rheads


class _Section:
    """One section being read again. A unit is one piece of a paragraph's content, named by its place in `units`; an entry, by its place in
    `ents`. A group is ('new', an entry) or ('old', a paragraph that stays)."""

    cd: dict[str, Any]  # the section as backmatter.plan() offered it
    rec: dict[str, Any]  # its record for the report
    fail: Callable[..., None]  # records why it is not rebuilt
    E: list[int]  # its paragraphs
    apart: dict[int, str]  # paragraphs plan() set apart -> why
    lists: Any  # the lists that are taken apart (_bm_lists)
    extra: set[int]  # a list's last items, past the section's end
    back: set[int]  # items of a list that plan() set apart: read with it
    units: list[dict[str, Any]]
    r: dict[str, Any]  # what backmatter.read_entries() read
    ents: list[dict[str, Any]]
    uent: dict[int, set]  # unit -> the entries with a part of it
    own: dict[int, Any]  # unit -> its entry, or 'old'
    n_ent: int  # the entries without the subheadings
    stay: set[int]  # entries that keep their old paragraphs
    lfirst: dict[int, dict]  # a dissolved list's first paragraph -> the list
    grp: Callable[[int], tuple]  # unit -> its group
    xonly: set[int]  # entries that become plain paragraphs
    groups: list[tuple]  # (group, the paragraph it is written at)
    gchars: dict[tuple, list]  # group -> its characters

    def __init__(self, cd):
        self.cd = cd


def _bm_plan_section(run: ApplyRun, book: _Rebuild, cd):
    """One section read again from its lines and checked: it joins book.todo, or its reason is recorded. Writes nothing."""
    sec = _Section(cd)
    sec.rec = {
        'kind': sec.cd['kind'],
        'heading': book.text(sec.cd['head']),
        'page': book.blocks[sec.cd['head']].get('page'),
    }

    sec.fail = functools.partial(_bm_refused, book.out['failed'], sec.rec)
    if _bm_read_section(run, book, sec):
        return
    if _bm_share_units(sec):
        return
    if _bm_cannot_move(book, sec):
        return
    sec.grp = functools.partial(_bm_group_of, sec.own, sec.stay, sec.units)
    _bm_judge_set_apart(run, sec)
    if any(un.get('anchor') is not None and sec.grp(u)[0] == 'old' for u, un in enumerate(sec.units)):
        sec.fail('list_cannot_move', entries=sec.n_ent)
        return  # a dissolved list leaves nothing behind
    _bm_group_text(run, book, sec)
    if _bm_plan_again(run, book, sec):
        return
    if _bm_last_checks(run, book, sec):
        return
    book.todo.append(
        (
            sec.cd,
            sec.rec,
            sec.E,
            sec.units,
            sec.ents,
            sec.own,
            sec.stay,
            sec.groups,
            sec.n_ent,
            sec.r,
            sec.lists,
            sec.xonly,
            sec.gchars,
        )
    )


def _bm_read_section(run: ApplyRun, book: _Rebuild, sec: _Section):
    """Reads the printed entries from the lines of the section. True when there is nothing to rebuild, or it is refused."""
    sec.E = [m for m in sec.cd['entries'] if book.blocks[m]['kind'] == 'entry']
    if not sec.E:
        return True
    if sec.cd['kind'] == 'index':  # a publisher-tagged index already carries Index tags: never rebuild it
        # #220: one answer per parent for this check (an auto-tagged index's paragraphs share one parent, often the
        # Document: each one read every kid of it again, 250 s on a scanned book). Nothing in this check loop writes
        # to the tag tree (the rebuilds are written after it, in the `for … in todo` loop), so a parent's answer
        # can't change while it is kept; the dict is new for each candidate all the same. A direct-object parent
        # (objgen (0, 0), which objgen can't tell apart) is never kept. Check mode (APPLY_TREE_CHECK=1) reads every
        # kept answer again and stops on a difference, as kids()' kept /K does.
        par_idx = {}
        if any(_bm_in_index(run, book.belem[m], par_idx) for m in sec.E):
            return True
    sec.apart = sec.cd.get('apart') or {}
    sec.lists, sec.extra, why_ = _bm_lists(run, sec.E, book.belem, sec.apart)
    if why_:
        sec.fail(why_)
        return True
    # #227: set apart by plan(), but an item of a list of entries: read with them, and judged again below as part of what it
    # belongs to
    sec.back = {m for m in sec.extra if m in sec.apart and m < max(sec.E)}
    if sec.extra:
        # a list's last items past the section's trim: taken in, judged by the re-plan
        sec.E = sorted(set(sec.E) | sec.extra)
    if any(book.blocks[m].get('spoken') for m in sec.E):
        sec.fail('spoken_text')
        return True
    sec.units = _bm_units(run, book.belem, sec.E, sec.lists)
    # authors' names tagged as headings (Sample T3)
    ah = sec.cd['kind'] == 'bib' and any(
        book.blocks[m]['kind'] == 'head' and backmatter.AUTHOR_NAME.match(backmatter.norm(book.text(m)))
        for m in sec.cd['members']
    )
    sec.rec.update(
        {
            **({'author_heads': True} if ah else {}),
            **_bm_left_out({m: w for m, w in sec.apart.items() if m not in sec.back}, book.blocks, book.text),
        }
    )
    sec.r = backmatter.read_entries(sec.cd['kind'], [u['chars'] for u in sec.units], run.bind(GT), author_heads=ah)
    if sec.apart:
        sec.r = _bm_whole_notes(run, sec.r, sec.units, sec.extra & set(sec.apart), book.belem)
    sec.ents = sec.r['entries']
    if not sec.ents:
        sec.fail('no_lines')
        return True
    return False


def _bm_share_units(sec: _Section):
    """Gives each piece of content (unit) to the entry it is part of. True when the paragraphs already are the printed entries."""
    sec.uent = collections.defaultdict(set)
    for ei, e_ in enumerate(sec.ents):
        for u, _, _ in e_['parts']:
            sec.uent[u].add(ei)
    sec.own = {u: min(es_) for u, es_ in sec.uent.items()}
    last = {}  # a kid with no characters goes with its paragraph's previous kid, else its next
    for u, un in enumerate(sec.units):
        if u in sec.own:
            last[un['block']] = sec.own[u]
        elif un['block'] in last:
            sec.own[u] = last[un['block']]
    nxt_ = {}
    for u in range(len(sec.units) - 1, -1, -1):
        un = sec.units[u]
        if u in sec.own:
            nxt_[un['block']] = sec.own[u]
        else:
            sec.own[u] = nxt_.get(un['block'], 'old')
    per_block = collections.defaultdict(set)
    for u, o in sec.own.items():
        per_block[sec.units[u]['block']].add(o)
    same = all(len(per_block[m]) == 1 for m in sec.E) and len(set(sec.own.values())) == len(sec.E)
    if same:
        return True  # the paragraphs already are the printed entries: nothing to rebuild
    return False


def _bm_cannot_move(book: _Rebuild, sec: _Section):
    """Which entries keep their old paragraphs (stay). True when the section is refused, such as for too many of them."""
    sec.n_ent = sum(1 for e_ in sec.ents if e_['kind'] == 'entry')
    if sec.r['fit'] < backmatter.ALIGN_MIN:
        sec.fail('lines_not_aligned', lines=sec.r['lines'], fit=round(sec.r['fit'], 3))
        return True
    lmax = backmatter.REBUILD_LINES_MAX_INDEX if sec.cd['kind'] == 'index' else backmatter.REBUILD_LINES_MAX
    too_long = {ei for ei, e_ in enumerate(sec.ents) if e_['kind'] == 'entry' and e_.get('longest', e_['lines']) > lmax}
    #   ^ an entry read longer than REBUILD_LINES_MAX lines (author-date: per work): its lines were misread (Sample T3: years
    #     the auto-tagger put in list labels away from their works); it keeps its old paragraphs, counted against the limit
    if len(too_long) > backmatter.REBUILD_REFUSED_MAX * len(sec.ents):
        sec.fail(
            'entry_too_long',
            lines=max(sec.ents[ei].get('longest', sec.ents[ei]['lines']) for ei in too_long),
            entries=len(too_long),
        )
        return True
    sec.stay = set(sec.r['tangled']) | too_long
    for u, es_ in sec.uent.items():
        if len(es_) > 1:
            sec.stay |= es_  # a run across an entry boundary: its entries keep their old paragraph
    # an entry joining paragraphs of different languages, or of different kinds
    ms_of = collections.defaultdict(set)
    for u, o in sec.own.items():
        if o != 'old':
            ms_of[o].add(sec.units[u]['block'])
    # a dissolved list's content: paragraphs, in its language
    sec.lfirst = {li['first']: li for li in (sec.lists or {}).values()}
    for ei, ms in ms_of.items():
        langs = {sec.lfirst[m]['lang'] if m in sec.lfirst else str(book.belem[m].get('/Lang', '')) for m in ms}
        types = {'P' if m in sec.lfirst else S(book.belem[m]) for m in ms}
        if len(langs) > 1 or len(types) > 1:
            sec.stay.add(ei)
    if len(sec.stay) > backmatter.REBUILD_REFUSED_MAX * len(sec.ents):
        sec.fail('entries_cannot_move', entries=sec.n_ent, cannot_move=len(sec.stay))
        return True
    return False


def _bm_judge_set_apart(run: ApplyRun, sec: _Section):
    """Which entries become plain paragraphs (xonly), judged by the text of their lines read together."""
    sec.xonly = {
        ei
        for ei in range(len(sec.ents))
        if sec.extra and all(sec.units[u].get('orig') in sec.extra for u, es_ in sec.uent.items() if ei in es_)
    }
    #   ^ entries made only of a list's items taken in from past the section: plain paragraphs if the re-plan leaves them out
    sec.xonly |= {ei for ei, e_ in enumerate(sec.ents) if 'note' in e_}
    # one made of items set apart by plan(): prose or names once its lines are read together too, a plain
    # paragraph, recorded for verify; else an entry like any other
    for ei in sorted(sec.xonly) if sec.back else ():
        was = {
            sec.apart[m]
            for m in (
                [sec.ents[ei]['note']]
                if 'note' in sec.ents[ei]
                else [sec.units[u]['orig'] for u, es_ in sec.uent.items() if ei in es_]
            )
            if m in sec.back
        }
        if not was:
            continue
        cs = _bm_entry_chars(sec.units, sec.ents[ei])
        t_ = GT(run, cs)
        why = (
            'prose'
            if backmatter.prose_paragraph(t_)
            else 'names'
            if 'names' in was and backmatter.names_only(t_)
            else None
        )
        if why is None:
            sec.xonly.discard(ei)
            continue
        sec.rec.setdefault('left_out', []).append(
            {'page': next((c['pg'] for c in cs if c.get('pg')), None), 'starts': t_[:40], 'why': why}
        )


def _bm_group_text(run: ApplyRun, book: _Rebuild, sec: _Section):
    """The paragraphs the section will have (groups), in order, and the characters of each."""
    sec.groups, seen_ = [], set()
    for u in range(len(sec.units)):
        g_ = sec.grp(u)
        if g_ not in seen_:
            seen_.add(g_)
            sec.groups.append((g_, sec.units[u]['block']))
    sec.groups = _bm_in_columns(
        sec.groups,
        sec.ents,
        sec.units,
        sec.r.get('visual_pages') or (),
        functools.partial(_bm_parent_of, run, sec.lfirst, book.belem),
    )
    sec.gchars = collections.defaultdict(list)
    for u in _bm_printed(sec.units, sec.ents, sec.grp):
        un, g_ = sec.units[u], sec.grp(u)
        if g_[0] == 'new':
            sec.gchars[g_] += [
                un['chars'][k] for uu, f, l in sec.ents[g_[1]]['parts'] if uu == u for k in range(f, l + 1)
            ]
        else:
            sec.gchars[g_] += un['chars']


def _bm_plan_again(run: ApplyRun, book: _Rebuild, sec: _Section):
    """Plans the book again as if the section were rebuilt. True when plan() would not take the section, or not whole."""
    vb, vc, vg = _bm_book_with(book, sec)
    vt, orig_of = {}, {id(b): i for i, b in enumerate(book.blocks)}

    def vtext(i, vb=vb, vc=vc, vt=vt, orig_of=orig_of):
        if vc[i] is None:
            return book.text(orig_of[id(vb[i])])
        if i not in vt:
            vt[i] = GT(run, vc[i])
        return vt[i]

    def vchars(i, vb=vb, vc=vc, orig_of=orig_of):
        return vc[i] if vc[i] is not None else book.bmc(orig_of[id(vb[i])])

    vpl = backmatter.plan(vb, len(run.pages), vtext, run.TOC_PAGES, chars=vchars, running=book.rheads)
    hit = next(
        (
            s_
            for s_ in vpl['sections']
            if s_['kind'] == sec.cd['kind']
            and s_['heading'] == sec.rec['heading']
            and (s_['pages'] or [None])[0] == sec.rec['page']
        ),
        None,
    )
    if hit is None:
        why = next(
            (
                r_['why']
                for r_ in vpl['refused']
                if r_['kind'] == sec.cd['kind']
                and r_['heading'] == sec.rec['heading']
                and r_['page'] == sec.rec['page']
            ),
            'not_taken',
        )
        sec.fail('still_refused', refused=why, entries=sec.n_ent)
        return True
    mine = {i for i, b in enumerate(vb) if b.get('rebuilt') and vc[i] is not None}
    # a bibliography: the entries that get a BibEntry
    took = set(hit['wrap'] if sec.cd['kind'] == 'bib' else hit['members'])
    # a rebuilt paragraph left untagged: allowed only after the section's last entry, reading as a contributor's note
    left = mine - took
    if (
        left
        and sec.cd['kind'] == 'bib'
        and took
        and min(left) > max(took)
        and all(backmatter.bio_like(vtext(i)) for i in left)
    ):
        sec.xonly = sec.xonly | {vg[i][1] for i in left if vg[i][0] == 'new'}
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
    if left and len(left) + len(sec.stay) <= backmatter.REBUILD_REFUSED_MAX * len(sec.ents):
        sec.rec.update(not_tagged=len(left), not_tagged_entries=nt)
        left = set()
    if left:  # every rebuilt entry tagged in the section planned again, or nothing is written
        sec.fail('section_cut', entries=sec.n_ent, taken=len(mine & took), not_tagged=nt[:5])
        return True
    return False


def _bm_book_with(book: _Rebuild, sec: _Section):
    """The book's blocks with the rebuilt paragraphs in place: the blocks, their characters, and {a rebuilt one's place: its group}."""
    Es = set(sec.E)
    vb, vc, vg = [], [], {}  # the book planned again, the rebuilt paragraphs in place
    for i, b in enumerate(book.blocks):
        if i not in Es:
            vb.append(b)
            vc.append(None)
            continue
        for g_, m in sec.groups:
            if m != i:
                continue
            cs = sec.gchars[g_]
            head_ = g_[0] == 'new' and sec.ents[g_[1]]['kind'] == 'head'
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
                        else ({} if g_[0] == 'new' and g_[1] in sec.xonly else {'rebuilt': True})
                    ),
                    **({'read': True} if g_[0] == 'new' and not head_ else {}),
                    **({'work': sec.ents[g_[1]]['work']} if g_[0] == 'new' and 'work' in sec.ents[g_[1]] else {}),
                }
            )
            vc.append(cs)
            vg[len(vb) - 1] = g_
    return vb, vc, vg


def _bm_last_checks(run: ApplyRun, book: _Rebuild, sec: _Section):
    """Records what stays as it was. True when a moved run drawn in a form cannot be followed."""
    # review 10 F5: each entry not moved, by page and opening text, so verify can match the ones it finds loose
    stay_e = [ei for ei in sorted(sec.stay) if sec.ents[ei]['kind'] == 'entry']
    if stay_e:
        held = [_bm_entry_chars(sec.units, sec.ents[ei]) for ei in stay_e]
        sec.rec['cannot_move_entries'] = [
            {'page': next((c['pg'] for c in cs if c.get('pg')), None), 'starts': GT(run, cs)[:40]} for cs in held
        ]
    why_f = stm_refusal(
        run,
        [
            sec.units[u]['kid']
            for u in range(len(sec.units))
            if sec.grp(u)[0] == 'new' and isinstance(sec.units[u]['kid'], pikepdf.Dictionary)
        ],
    )
    # review 10 F2: a moved form run whose index entry can't be set (a shared form, no /StructParents), checked before any write
    if why_f:
        sec.fail('stm_refusal', form=why_f, entries=sec.n_ent)
        return True
    told = {m: w for m, w in sec.apart.items() if m not in sec.back}
    late = sec.rec.pop('left_out', [])[len(told) :]  # those of back, judged above
    plain = {m: w for m, w in told.items() if _bm_stays_plain(sec.units, sec.grp, sec.xonly, m)}
    if said := _bm_left_out(plain, book.blocks, book.text).get('left_out', []) + late:
        sec.rec['left_out'] = said
    return False


def _bm_rebuild(run: ApplyRun, cands, blocks, belem, text, rheads):
    """Review 08 §3 A: the sections whose paragraphs don't follow the printed entries (an auto-tagger's), read again from
    their lines (backmatter.read_entries) and written as one paragraph per printed entry, the marked content moved, never
    changed. Every gate is checked, and the book planned again with the rebuilt paragraphs in place (plan() must then take
    the section), before anything is written. An entry whose run also holds another entry's text keeps its old paragraph,
    with that other entry (both listed); past REBUILD_REFUSED_MAX of the entries, the section stays as it was.
    Returns {'written': sections written, 'records': [...], 'failed': [...]}."""
    book = _Rebuild(blocks, belem, text, rheads)
    book.out = {'written': 0, 'records': [], 'failed': [], 'created': set()}
    book.todo, book.bmc = [], _bm_chars(run, book.belem)
    for cd in cands:
        _bm_plan_section(run, book, cd)
    # every check made: now the writes
    for cd, rec, E, units, ents, own, stay, groups, n_ent, r, lists, xonly, gchars in book.todo:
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
            old = units[us[0]].get('anchor') or book.belem[units[us[0]]['block']]
            par = run.parent_of.get(old.objgen)
            ks = []
            for u in us:
                k = units[u]['kid']
                if isinstance(k, int):
                    k = mcr(run, units[u].get('pg') or run.eff_pg.get(book.belem[units[u]['block']].objgen), k)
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
            book.out['created'].add(np_.objgen)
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
            e = li['L'] if li is not None else book.belem[m]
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
        book.out['written'] += 1
        book.out['records'].append(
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
    return book.out
