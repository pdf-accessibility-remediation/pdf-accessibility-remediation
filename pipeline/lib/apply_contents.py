"""apply_contents.py: the contents pages, and the headings that they prove.

    fix_contents(run)                a contents page written again from its printed lines (lib/contents.py)
    fix_contents_heads(run)          a paragraph that the contents name becomes a heading (lib/contentsheads.py)

Their switches and starting state are in lib/apply_back.py. Marked content is moved whole, never changed. Every check of a page comes
before the first write, and a page that fails one keeps its tags and is listed.
"""

import collections
from typing import Any

import pikepdf

from lib import backmatter, contents, contentsheads, structrows
from lib.apply_back import BM_HEADS, BM_HOLDERS, _bm_listtype, _bm_refresh_parents, _bm_type
from lib.apply_outline import fix_outline, title_chars
from lib.apply_parts import _ids_named, _reference_map, point_at, stm_refusal
from lib.apply_run import ApplyRun, obj, ok
from lib.apply_text import GT, ai_order, box_of, elem_chars, elem_gaptext, group_lines, pp
from lib.apply_tree import (
    CT_INLINE,
    CT_SPOKEN,
    S,
    all_elems,
    is_container,
    is_elem,
    kids,
    mcr,
    new_elem,
    reindex,
    run_of,
    set_kids,
    tree_set,
    without,
)
from lib.sections import excerpt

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


class _Contents:
    """What one call of fix_contents works on. A block is named by its place in `blocks`, a page by its number in the PDF."""

    out: dict[str, Any]  # log['contents']
    want: set[int]  # the contents pages
    between: set[int]  # a page left out of the middle of them
    blocks: list[dict[str, Any]]  # _ct_blocks(), with the units and tags of each (_ct_units)
    on: dict[int, list]  # page -> its blocks, in reading order
    plan: dict[int, dict]  # page -> what will be built
    refused: dict[int, dict]  # page -> why it keeps its tags
    stands: set[int]  # pages where op_toc's result is kept
    nums: dict[int, Any]  # page -> its own page numbers
    after: int | None  # the last page read
    under: Any  # the names under the titles of that page
    refs: dict[tuple, Any]  # tag -> what points at it
    dests: set  # the IDs that destinations name
    named: dict[bytes, set]  # ID -> the tags that name it
    gone: set[tuple]  # the tags that are taken apart whole
    new: set[tuple]  # the tags made here
    at: dict[int, list]  # block -> the new tags that take its place, in order


def _read_blocks(run: ApplyRun, work: _Contents):
    """The document's blocks that stand on the pages wanted, and the blocks of each page."""
    # on: page -> the numbers of its blocks, in reading order
    lang0, work.blocks, work.on = (
        str(run.DOC.get('/Lang', '')) or str(run.pdf.Root.get('/Lang', '')),
        [],
        collections.defaultdict(list),
    )
    for b in _ct_blocks(run, run.DOC, [], lang0, any(k in run.DOC for k in CT_SPOKEN)):
        e = b['e']
        ps = pp(run, e) & (work.want | work.between)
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
                ps = {u['page'] for u in us} & (work.want | work.between)
        work.blocks.append(b)
        for p in ps:
            work.on[p].append(len(work.blocks) - 1)


def _units_on(work: _Contents, bi, p):
    """The content of block bi that stands on page p."""
    return [u for u in work.blocks[bi]['units'] if u['page'] == p]


def _read_contents_page(run: ApplyRun, work: _Contents, p):
    """One page read from its printed lines: it joins plan, its tags stand as they are, or its reason goes to refused."""
    bs = work.on.get(p, [])
    bad = [work.blocks[i]['why'] for i in bs if work.blocks[i]['why']]
    if 'own_contents' in bad:
        return
    if p >= run.INDEX_FROM or p in run.NOTES:
        work.refused[p] = {'why': 'index_start' if p >= run.INDEX_FROM else 'notes_pages'}
        return
    if bad:
        work.refused[p] = {'why': bad[0]}
        return
    segs, cur = [], []  # segs: [[(block, unit)]], the page's content between its headings
    heads = [(_ct_top_line(run, p), 0)]
    for i in bs:
        if work.blocks[i]['kind'] == 'other':
            if cur:
                segs.append(cur)
            cur = []
            if _bm_type(run, work.blocks[i]['e']) in BM_HEADS:
                heads.append((' '.join(elem_gaptext(run, work.blocks[i]['e']).split()), len(segs)))
        else:
            cur += [(i, u) for u in _units_on(work, i, p)]
    if cur:
        segs.append(cur)
    r = contents.read_page(
        [[[c for c in u['chars'] if c.get('pg') == p] for _, u in s] for s in segs],
        len(run.pages),
        run.bind(GT),
        work.after == p - 1,
        heads,
        p,
        before := work.under if work.after == p - 1 else (),
    )
    if 'why' in r:
        work.refused[p] = {k: r[k] for k in ('why', 'kind', 'entries', 'items', 'lines') if k in r}
        return
    work.nums[p], work.under = r['numbers'], r['under']
    made = [i for i in bs if work.blocks[i]['made']]
    if made:  # op_toc's own result stands when each of its items holds one entry
        held = {id(u) for i in made for u in _units_on(work, i, p)}
        loose = sum(
            1
            for si, s in enumerate(r['segments'])
            for it in s
            if it['kind'] == 'entry' and not any(id(segs[si][u][1]) in held for u in it['parts'])
        )
        crowd = structrows.crowded(
            [((i, u['item']), p, c) for i in made for u in _units_on(work, i, p) for c in u['chars']], len(run.pages)
        )
        if not crowd and loose < contents.ENTRIES_MIN:
            work.stands.add(p)
            work.after = p
            return
    got, why, x = _share_content(run, work, r, segs)
    if why:
        work.refused[p] = {'why': why, 'entries': r['entries'], **x}
        return
    work.plan[p] = {
        'r': r,
        'got': got,
        'heads': heads,
        'after': work.after == p - 1,
        'under': [list(x) for x in before],
    }
    work.after = p


def _share_content(run: ApplyRun, work: _Contents, r, segs):
    """Gives each piece of the page's content to its entry: (the entries, why the page is refused or None, more on that)."""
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
        leads = _ct_leads(s, us, work.blocks)  # an item in two languages, or one that would move under another language
        if leads is None or any(len({_ct_languages(us, work.blocks, u) for u in it['order']}) > 1 for it in s):
            why = 'mixed_languages'
            break
        if stm_refusal(run, [u['kid'] for _, u in us if isinstance(u['kid'], pikepdf.Dictionary)]):
            why = 'form_content'
            break
        got += [{'item': it, 'us': [us[u] for u in it['order']], 'at': bi, 'seg': si} for it, bi in zip(s, leads)]
    return got, why, x


def _leave_page(work: _Contents, p, why):
    """Takes page p out of the plan: it keeps its tags."""
    work.refused[p] = {'why': why, 'entries': work.plan.pop(p)['r']['entries']}


def _tags_gone(work: _Contents):
    """The tags that are taken apart whole: a list that says it goes on from another names nothing once both go."""
    return {
        n.objgen
        for b in work.blocks
        if b['units'] and all(u['page'] in work.plan for u in b['units'])
        for n in b['tags']
    }


def _named_by(work: _Contents, n, gone):
    """Whether a bookmark, a tag that stays or a destination names tag n: then it must stay (the ParentTree follows by itself)."""
    i = bytes(n.ID) if '/ID' in n else None
    return (
        i is not None
        and (i in work.dests or bool(work.named.get(i, set()) - gone))
        or any(not x.startswith('ParentTree') for x in work.refs.get(n.objgen, ()))
    )


def _page_to_leave(work: _Contents):
    """The next pages of the plan that can't be built, and why; ([], None) when all can. A page between two others goes with them; and a
    list or paragraph that also stands on a page not built: the list keeps that page's items, at its start or end, anything else
    refuses the page. One page refused can refuse the next, so this is asked until none is."""
    for p in sorted(work.plan):
        near = [q in work.plan or q in work.stands for q in (p - 1, p + 1)]
        if p in work.between and not (
            all(near) and contents.carries_on(work.nums[p], work.nums[p - 1], work.nums[p + 1])
        ):
            return [p], 'not_carrying_on'
        if not near[0] and work.plan[p]['r']['entries'] < contents.ENTRIES_MIN:
            return [p], 'few_entries'
    gone = _tags_gone(work)
    for b in work.blocks:
        mine = {u['page'] for u in b['units']} & set(work.plan)
        if not mine:
            continue
        if any(_named_by(work, n, gone) for n in b['tags']):
            return sorted(mine), 'named_elsewhere'
        by = collections.defaultdict(set)
        for u in b['units']:
            by[u['item']].add(u['page'] in work.plan)
        flags = [min(v) for _, v in sorted(by.items())]
        if any(len(v) > 1 for v in by.values()) or sum(a != c for a, c in zip(flags, flags[1:])) > 1:
            return sorted(mine), 'shared_tag'
    return [], None


def _write_entry(run: ApplyRun, work: _Contents, p, g):
    """One entry as TOCI > Reference (or the P of a line that is none), made but not placed yet (at)."""
    us, par = g['us'], work.blocks[g['at']]['par']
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
        work.new.add(hold.objgen)
    for k in ks:
        if is_elem(run, k):
            tree_set(run, k, '/P', hold)
    point_at(run, hold, [k for k in ks if not is_elem(run, k)], pg0)
    work.new.add(el.objgen)
    work.at[g['at']].append(el)


def _place_entries(run: ApplyRun, work: _Contents, bi, b, pars):
    """The new tags in one block's place, entries side by side in one TOC. pars: the tags around such blocks."""
    if not any(u['page'] in work.plan for u in b['units']):
        return
    e, par = b['e'], b['par']
    here = []
    pars[par.objgen] = par
    for el in work.at.get(bi, []):  # entries side by side stand in one TOC; a page number or running head stays out
        if S(el) == 'P':
            here.append(el)
            continue
        if not (here and S(here[-1]) == 'TOC'):
            here.append(new_elem(run, 'TOC', par, [], pg=run.pidx[el.Pg.objgen]))
            work.new.add(here[-1].objgen)
        tree_set(run, el, '/P', here[-1])
        set_kids(run, here[-1], kids(run, here[-1]) + [el])
    stay = {u['item'] for u in b['units'] if u['page'] not in work.plan}
    if stay:
        first_ = min(u['item'] for u in b['units'] if u['page'] in work.plan) > max(stay)
        set_kids(run, e, [k for j, k in enumerate(kids(run, e)) if j in stay])
        here = [e] + here if first_ else here + [e]
    lk = kids(run, par)
    pos = next(i for i, k in enumerate(lk) if is_elem(run, k) and k.objgen == e.objgen)
    set_kids(run, par, lk[:pos] + here + lk[pos + 1 :])


def _join_contents(run: ApplyRun, work: _Contents, par):
    """Contents side by side under one tag become one TOC, and a tag left empty goes."""
    lk, res = kids(run, par), []
    for k in lk:
        if (
            res
            and is_elem(run, k)
            and k.objgen in work.new
            and S(k) == 'TOC'
            and is_elem(run, res[-1])
            and res[-1].objgen in work.new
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
        and not _named_by(work, par, work.gone)
    ):
        up = run.parent_of[par.objgen]
        set_kids(run, up, without(kids(run, up), par))
        par = up


def _say_built(run: ApplyRun, work: _Contents):
    """What the report says of each page, and the entries for fix_contents_heads()."""
    said = lambda t: t if len(t) <= CT_SAID else t[:CT_SAID].rstrip() + '…'
    in_list = contentsheads.in_lists(
        [(p, work.plan[p]['heads'], [(g['seg'], g['item']) for g in work.plan[p]['got']]) for p in sorted(work.plan)]
    )
    for p in sorted(work.plan):
        its = [g['item'] for g in work.plan[p]['got'] if g['item']['kind'] != 'keep']
        n = sum(i['kind'] == 'entry' for i in its)
        work.out['built'].append(
            {
                'page': p,
                'entries': n,
                'no_number': [said(i['text']) for i in its if i['kind'] == 'heading'],
                'unread': [said(i['text']) for i in its if i['unread']],
                'layout': work.plan[p]['r']['layout'],
                **{k: True for k, on_ in (('after', work.plan[p]['after']), ('between', p in work.between)) if on_},
                **(
                    {'near': near}
                    if (near := [{'line': said(t), 'with': said(i['text'])} for i in its for t in i.get('near', [])])
                    else {}
                ),
                **({'under': work.plan[p]['under']} if work.plan[p]['under'] else {}),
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
            for g in work.plan[p]['got']
            if g['item']['kind'] != 'keep'
        )


def fix_contents(run: ApplyRun):
    """Writes each contents page again from its printed lines (lib/contents.py), or leaves it as it is and says why."""
    work = _Contents()
    work.out = run.log['contents'] = {'built': [], 'refused': []}
    if not run.CT_STEP:
        work.out['off'] = True
        return
    if run.DOC is None:
        return
    page_no = lambda p: isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= len(run.pages)
    pr = (run.wo.get('toc') or {}).get('pages') if isinstance(run.wo.get('toc'), dict) else None
    work.want = {p for p in run.TOC_PAGES if page_no(p)}
    if (
        isinstance(pr, list)
        and len(pr) == 2
        and all(page_no(p) for p in pr)
        and 0 <= pr[1] - pr[0] < contents.PAGES_MAX
    ):
        work.want |= set(range(pr[0], pr[1] + 1))
    if not work.want:
        return
    if len(work.want) > contents.PAGES_MAX or len(run.pages) >= 20 and len(work.want) > max(10, len(run.pages) // 4):
        work.out['refused'] = [{'page': p, 'why': 'too_many_pages'} for p in sorted(work.want)]
        return
    # a page left out of the middle
    work.between = {
        p for p in range(1, len(run.pages) + 1) if p not in work.want and p - 1 in work.want and p + 1 in work.want
    }
    reindex(run)
    _read_blocks(run, work)
    # stands: op_toc's result is kept; nums: a page's own page numbers; under: the names under the titles of the
    # page before
    work.plan, work.refused, work.stands, work.nums, work.after, work.under = ({}, {}, set(), {}, None, ())

    for p in sorted(work.want | work.between):
        _read_contents_page(run, work, p)

    work.refs, _, work.dests, _ = _reference_map(run) if work.plan else ({}, None, set(), None)
    work.named = _ids_named(run) if work.plan else {}

    ps, why = _page_to_leave(work)
    while ps:
        for p in ps:
            _leave_page(work, p, why)
        ps, why = _page_to_leave(work)
    work.gone = _tags_gone(work)
    work.new, work.at = set(), collections.defaultdict(list)  # at: block -> the new tags that take its place, in order
    for p in sorted(work.plan):
        for g in work.plan[p]['got']:
            _write_entry(run, work, p, g)
    pars = {}
    for bi, b in enumerate(work.blocks):
        _place_entries(run, work, bi, b, pars)
    for par in pars.values():  # contents that go on from one page to the next, side by side: one TOC
        _join_contents(run, work, par)
    if work.plan:
        reindex(run)
        _bm_refresh_parents(run, work.new)
    _say_built(run, work)
    work.out['refused'] = [
        {'page': p, **x, **({'between': True} if p in work.between else {})}
        for p, x in sorted(work.refused.items())
        if not (p in work.between and x['why'] == 'no_lines')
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
        title = title_chars(run, e)
        cs = [c for c in title if c['text'].strip()]
        if not cs:
            continue
        pg = run.eff_pg.get(og) or cs[0].get('pg')
        short = len(cs) <= contentsheads.LINE_MAX
        lines.append(
            {
                'page': pg,
                'text': GT(run, title) if short else '',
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
