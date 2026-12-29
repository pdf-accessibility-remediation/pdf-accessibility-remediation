"""apply_notes.py: the numbered endnotes of an auto-tagged book, read from their printed lines (#227, lib/notelines.py).

    apply_notes.setup(run)       which parts of the step run
    fix_note_lines(run)          the step: each note becomes one Note, or the log says why not (log `note_lines`)

An auto-tagger has no tag for a note, so op_notes has no style to retype: a scanned book's endnotes stay lists whose items cut
across the printed notes. On the pages the work order names (sections.notes_pages), the notes are read from their printed lines
and each becomes one Note, its marked content moved whole, never changed. The pages after them are read too, so that the last
note is taken whole; a contents page that fix_contents built is left out. Only an intake's PDF: a publisher's tags are left to
op_notes. Every check is made before anything is written; APPLY_NOTE_LINES=off turns the step off.
When the work order names no such pages, the notes each chapter ends with are read the same way, chapter by chapter: from a
line that reads only "Notes" to the next heading, a count that begins at 1 (APPLY_CHAPTER_NOTES=off turns only this off).
"""

import collections, re
from collections.abc import Callable
from typing import Any

import pikepdf

from lib import backmatter, latetext, notelines, settings
from lib.apply_back import (
    BM_HEADS,
    BM_HOLDERS,
    _bm_collect,
    _bm_lists,
    _bm_refresh_parents,
    _bm_type,
    _bm_units,
)
from lib.apply_contents import _ct_top_line
from lib.apply_links import contents_for
from lib.apply_lists import fix_notes
from lib.apply_parts import _ids_named, _reference_map, point_at, stm_refusal
from lib.apply_run import ApplyRun, ok
from lib.apply_text import GT, elem_chars
from lib.apply_tree import (
    S,
    all_elems,
    is_elem,
    kids,
    mapped,
    mcr,
    new_elem,
    reindex,
    run_of,
    same,
    set_kids,
    tree_set,
)


def setup(run: ApplyRun) -> None:
    run.NL_STEP = settings.not_off('APPLY_NOTE_LINES')
    run.NL_CHAPTERS = run.NL_STEP and settings.not_off('APPLY_CHAPTER_NOTES')
    run.NL_REACH = settings.not_off('APPLY_NOTES_REACH')  # follow the count past the pages the AI named
    run.NL_TEXT = {}  # the endnotes are read two to four times (_nl_reach): each printed line's text once


def _nl_text(run: ApplyRun, cs):
    k = tuple(map(id, cs))  # the characters themselves are kept beside the text, so no other object can take their id
    if k not in run.NL_TEXT:
        run.NL_TEXT[k] = (cs, GT(run, cs))
    return run.NL_TEXT[k][1]


def _nl_kept(run: ApplyRun, units: list[list[dict[str, Any]]]) -> set[int]:
    """The units (each a list of characters) of hidden lines a person kept readable (296b): no part of the note they stand in, so read_notes()
    reads them as it reads a running head, and each stays in a tag of its own right after the note."""
    if not run.KEPT_RUNS:
        return set()
    kept = set()
    for number, unit in enumerate(units):
        runs = {(char['pg'], char.get('mcs'), char.get('mcid')) for char in unit if char['text'].strip()}
        if runs and runs <= run.KEPT_RUNS:
            kept.add(number)
    return kept


NL_TRAIL_MAX = 200  # characters after a chapter's last note: more is text of the chapter's, or the next one's


def fix_note_lines(run: ApplyRun):
    import time

    t0 = time.time()
    if run.ROLE != 'intake' or run.DOC is None:
        return
    if not run.NOTES:
        got = _nl_chapters(run) if run.NL_CHAPTERS else None
        if got:
            run.log['note_lines'] = got
        return
    if not run.NL_STEP:
        run.log['note_lines'] = {'off': True}
        return
    res = run.log['note_lines'] = {'pages': [run.NOTES[0], run.NOTES[-1]], 'notes': 0}
    try:
        _note_lines(run, res)
    finally:
        res['seconds'] = round(time.time() - t0, 2)
        run.NL_TEXT.clear()
    if run.NL_CHAPTERS and run.NL_REACH:  # the chapters whose notes stand outside those pages
        got = _nl_chapters(run, set(range(min(run.NOTES[0], res['pages'][0]), max(run.NOTES[-1], res['pages'][1]) + 1)))
        if got:
            res['chapter_notes'] = got


def _nl_more(
    rows: list[dict[str, Any]], rows_of: Callable[[int], list[dict[str, Any]]], p: int, to: int, lim: int
) -> int:
    """Adds the rows of the pages after p, up to `to` and before lim, to `rows`; returns the last page they now reach."""
    for q in range(p + 1, min(to, lim - 1) + 1):
        rows.extend(rows_of(q))
    return min(max(p, to), lim - 1)


def _nl_chapters(run: ApplyRun, taken=frozenset()):
    """The notes at the end of each chapter, one section per "Notes" heading (notelines.chapter_end says where it ends). What
    covers the whole book (the blocks, their characters, each page's lines, what points at what) is read once for them all.
    taken: the pages of the range the AI named, whose notes _note_lines reads."""
    import time

    t0 = time.time()
    built_ct = {b['page'] for b in (run.log.get('contents') or {}).get('built') or []}
    blocks, belem, _, text = _bm_collect(run)
    heads = []
    for i, b in enumerate(blocks):
        if (
            not b['page']
            or b['page'] >= run.INDEX_FROM
            or b['page'] in built_ct
            or b['page'] in taken
            or _bm_type(run, belem[i]) not in ('P', *BM_HEADS)
        ):
            continue
        if len(elem_chars(run, belem[i])) <= 60 and notelines.section_head(text(i)):
            heads.append(i)
    if not heads:
        return
    chars, on_page = [elem_chars(run, e) for e in belem], collections.defaultdict(list)
    for i, cs in enumerate(chars):
        for p in {c['pg'] for c in cs}:
            on_page[p].append(i)
    kept = {}

    def rows_of(p):  # the page's printed lines, for chapter_end, each with the blocks it holds
        if p in kept:
            return kept[p]
        ii, out = on_page[p], []
        cs = [[c for c in chars[i] if c['pg'] == p] for i in ii]
        for l in backmatter.read_lines(cs, visual={p}):
            n = collections.Counter(ii[u] for u, _ in l['chars'])
            b, k = n.most_common(1)[0]
            t = _bm_type(run, belem[b])
            out.append(
                {
                    'pg': p,
                    'top': l['top'],
                    'text': backmatter.norm(GT(run, backmatter.line_chars(l, cs))),
                    'blocks': set(n),
                    'level': t if k * 2 > len(l['chars']) and t in BM_HEADS else '',
                    'whole': len(n) == 1 and k == sum(1 for c in chars[b] if str(c.get('text') or '').strip()),
                    'label': backmatter.norm(run.LABEL_OF.get(belem[b].objgen, '')),
                }
            )
        kept[p] = out
        return out

    els = all_elems(run)
    # not among the blocks
    tables = [
        (cs[0]['pg'], cs[0]['top'])
        for e, _ in els
        if mapped(run, S(e)) in ('Table', 'TOC')
        for cs in [elem_chars(run, e)]
        if cs
    ]
    shared = {
        'noted': {run.eff_pg.get(e.objgen) for e, _ in els if mapped(run, S(e)) == 'Note'},
        'created': set(),
        'gone': set(),
    }
    secs, again = [], set()
    for h in heads:
        if h in again:
            continue
        t1 = time.time()
        p0 = p = blocks[h]['page']
        rows = list(rows_of(p0))
        a = max((i for i, r in enumerate(rows) if h in r['blocks']), default=None)
        if a is None:
            continue
        lim = min(q for q in (*built_ct, *taken, run.INDEX_FROM, len(run.pages) + 1) if q > p0)

        p = _nl_more(rows, rows_of, p, p0 + 3, lim)
        while True:
            z, e, rep, n = notelines.chapter_end(rows, a)
            if e is not None and rows[e]['pg'] <= p - 2 or p >= lim - 1:
                break
            # a section with no end near: twice as far each time
            p = _nl_more(rows, rows_of, p, p + (p - p0), lim)
        repeats = {b for i in rep for b in rows[i]['blocks']}
        again |= repeats
        on = {b for r in rows[a + 1 : z] for b in r['blocks']} - {h}
        res = {
            'heading': text(h)[:60],
            'pages': [p0, max([r['pg'] for r in rows[a + 1 : z]], default=p0)],
            'end': {'page': rows[e]['pg'], 'text': rows[e]['text'][:60], 'level': rows[e]['level']}
            if e is not None
            else None,
            'notes': 0,
        }
        last = rows[e] if e is not None else {'pg': p + 1, 'top': 0}
        at0, at1 = (p0, max(c['bottom'] for c in chars[h])), (last['pg'], last['top'])
        out_of = {b for r in rows[: a + 1] + rows[z:] for b in r['blocks']} | {
            b for b in on for c in chars[b] if not p0 <= c['pg'] <= p
        }
        why = (
            'runs_into_range'
            if e is None and lim in taken and rows[-1]['pg'] == lim - 1
            else 'starts_inside_text'
            if on & out_of
            else 'table_inside'
            if any(at0 <= t < at1 for t in tables)
            else None
        )
        if why:
            res['refused'] = {'why': why}
            k = sum(1 for r in rows[a + 1 : z] if notelines.number(r['text']))
            if why == 'runs_into_range' and k:
                res['read'] = k
        else:
            n = _nl_chapter(
                run,
                res,
                h,
                on,
                repeats,
                n,
                blocks,
                belem,
                text,
                shared,
                e is None or notelines.ends_chapter(rows, z, e),
            )
        if res['notes']:
            while True:
                res['goes_on'] = notelines.goes_on(rows, z, n)
                if p >= lim - 1 or not res['goes_on'] or res['goes_on'][-1] < p - 2:
                    break
                p = _nl_more(rows, rows_of, p, p + (p - p0), lim)
            if not res['goes_on']:
                del res['goes_on']
        res['seconds'] = round(time.time() - t1, 2)
        secs.append(res)
    if shared['created']:
        fix_notes(run)  # a unique /ID on each, and the IDTree
        reindex(run)
        _bm_refresh_parents(run, shared['created'])
    return (
        {
            'chapters': True,
            'notes': sum(s['notes'] for s in secs),
            'sections': secs,
            'seconds': round(time.time() - t0, 2),
        }
        if secs
        else None
    )


def _nl_chapter(run: ApplyRun, res, h, on, repeats, n, blocks, belem, text, shared, ends):
    """One chapter's notes, from the blocks `on` between their heading h and what ends them (ends: that is a chapter's end),
    written when every check holds. Returns the number the count reached, for what goes on past them."""

    def refuse(why, **kw):
        res['refused'] = {'why': why, **kw}
        return n

    if on:
        on |= {i for i in range(min(on), max(on)) if not text(i)}  # what holds no text goes with what stands around it
    all_on = on = sorted(on)
    for _ in range(3):
        E = [i for i in on if _bm_type(run, belem[i]) not in BM_HEADS]
        if not E:
            return refuse('no_lines')
        if shared['noted'] & {blocks[i]['page'] for i in E}:
            return refuse('has_note_tags')
        lists, extra, why = _bm_lists(run, E, belem)
        if why:
            return refuse(why)
        if extra:
            return refuse('list_outside_section')
        if any(blocks[i].get('spoken') or '/E' in belem[i] for i in E):
            return refuse('spoken_text')
        units = _bm_units(run, belem, sorted({h, *on}), lists)
        heads = {u for u, un in enumerate(units) if un['block'] == h or _bm_type(run, belem[un['block']]) in BM_HEADS}
        r = notelines.read_notes(
            [un['chars'] for un in units],
            heads,
            run.bind(GT),
            chapter=True,
            repeats={u for u, un in enumerate(units) if un['block'] in repeats}
            | _nl_kept(run, [un['chars'] for un in units]),
        )
        has = {x['page'] for x in r['groups'] if x['kind'] in ('note', 'unsure')}
        if not has:
            return refuse(r['why'])
        top = min(has)  # the notes end where a page has none that starts on it: one page more, for the end of the last
        while top + 1 in has or top + 2 in has and any(blocks[i]['page'] == top + 1 for i in on):
            top += 1
        fewer = [i for i in on if blocks[i]['page'] <= top + 1]
        if fewer == on:
            break
        on = fewer
    G_, line = r['groups'], r['line_text']
    z = max(g for g, x in enumerate(G_) if x['kind'] in ('note', 'unsure'))
    rest = sum(len(line[i]) for x in G_[z + 1 :] if x['kind'] != 'running' for q in x['paras'] for i in q)
    rest += sum(
        len(text(i)) for i in set(all_on) - set(on) if _bm_type(run, belem[i]) not in BM_HEADS and len(text(i)) > 60
    )
    from1 = G_[min(g for g, x in enumerate(G_) if x['kind'] in ('note', 'unsure'))]['n'] == 1
    # a "Notes" line in mid-chapter, or a next title with no tag
    if rest > NL_TRAIL_MAX or G_[z]['kind'] == 'unsure' and not G_[z].get('maybe'):
        if from1 and r['notes'] >= notelines.NOTES_MIN:
            res['read'] = r['notes']
        return refuse('text_after')
    end = res['end']
    lastp = max(r['read'][i]['pg'] for q in G_[z]['paras'] for i in q)
    if not ends:
        return refuse('not_chapter_end')
    if end and end['page'] <= lastp and not notelines.chapter_level('', end['text']):
        return refuse('not_chapter_end')  # a chapter begins on a page of its own
    if from1:
        res['read'] = r['notes']  # a chapter's numbered notes: a refusal from here on is told in review.md
    if r['why']:
        return refuse(r['why'], notes=r['notes'], unread=r['unread'])
    p = _nl_plan(run, units, len(units), r, belem, lists, set(), None, shared)
    if 'why' in p:
        return refuse(**p)
    res['pages'][1] = max(
        r['read'][i]['pg'] for x in G_ if x['kind'] in ('note', 'unsure') for q in x['paras'] for i in q
    )
    res['headed'] = True
    _nl_write(run, res, units, r, p, shared)
    z = max(g for g, x in enumerate(G_) if x['kind'] in ('note', 'unsure') and x['n'] is not None)
    if z in p['built']:  # nothing printed closes the last note: a tag of its own that it took in is one to look at

        def tags(i):
            return {(units[u]['block'], units[u]['orig']) for u, _ in r['read'][i]['chars']}

        ii = [i for q in G_[z]['paras'] for i in q]
        seen = tags(ii[0])
        for a, b in zip(ii, ii[1:]):
            # "1986, no." | "2, p. 27."
            if (
                not tags(b) & seen
                and notelines.SENTENCE_END.search(line[a])
                and not (line[b][:1].islower() or re.match(r'\d+,', line[b]))
            ):
                res['last_note'] = {
                    'page': G_[z]['page'],
                    'starts': line[ii[0]][:40],
                    'also': line[b][:40],
                    'also_page': r['read'][b]['pg'],
                }
                break
            seen |= tags(b)
    return G_[z]['n'] + sum(1 for x in G_ if x.get('maybe'))


def _nl_after(run: ApplyRun, last, to, skip):
    """The content of the pages after the notes, one piece of marked content at a time, outside the tags `skip`:
    [(characters, is it a heading's)], page by page."""
    out, stack = [], [(run.DOC, False)]
    while stack:
        n, head = stack.pop()
        if n.objgen in skip or _bm_type(run, n) in notelines.NOT_READ:
            continue
        head = head or _bm_type(run, n) in BM_HEADS
        pg = run.eff_pg.get(n.objgen)
        for k in kids(run, n):
            if is_elem(run, k):
                stack.append((k, head))
                continue
            r = run_of(run, k, pg)
            if r and r[0] and last < r[0] <= to:
                out.append((r[0], run.RI.chars_at(*r), head))
    return [(cs, head) for _, cs, head in sorted(out, key=lambda x: x[0])]


def _note_lines(run: ApplyRun, res):
    """The notes on the pages the AI named, then those that go on past them: its range can end a few pages early, or take in the
    list that follows. The named pages are read as they were given; then the count is followed past them (notelines.reach), and
    the furthest end where every check holds and no note of the first reading is lost is the one written."""
    built_ct = {b['page'] for b in (run.log.get('contents') or {}).get('built') or []}
    left_out = [p for p in run.NOTES if p in built_ct]
    if left_out:
        res['left_out'] = left_out
    col = _bm_collect(run)
    got = _nl_try(run, run.NOTES, built_ct, col)
    if run.NL_REACH:
        try:
            more = _nl_reach(run, got, built_ct, col, res)
        except Exception as e:
            more = None
            res['reach_failed'] = f'{type(e).__name__}: {e}'[:200]  # the named pages' notes don't depend on it
        got = more or got
    res.update(got['res'])
    if 'plan' in got:
        _nl_write(run, res, got['units'], got['r'], got['plan'])
    if res.get('read_on'):
        _nl_links(run, res)


def _nl_links(run: ApplyRun, res):
    """The links in the notes added past the named pages, and those that lead to them, get the description links of notes have:
    they were described before those pages were known to hold notes. One that says something else by now is left."""
    end = res.get('ends_at')
    notes = [*run.NOTES, *range(run.NOTES[-1] + 1, res['pages'][1] + 1)]
    n = 0
    for pno, a, text, fix in run.LINK_SAID:
        if (
            end
            and pno == end[0]
            and float(run.PL.pages[pno - 1].height) - max(float(a.Rect[1]), float(a.Rect[3])) >= end[2] - 2
        ):
            continue  # below the last note
        was, now = contents_for(run, pno, a, text, fix), contents_for(run, pno, a, text, fix, notes)
        if now != was and str(a.get('/Contents', '')) == was:
            a.Contents = pikepdf.String(now)
            n += 1
    if n:
        res['read_on']['links'] = n


def _nl_reach(run: ApplyRun, got, built_ct, col, res):
    """_nl_try's result on the pages the notes really cover, or None when the named ones are kept."""
    last = run.NOTES[-1]
    lim = min((p for p in built_ct if p > last), default=len(run.pages) + 1)
    blocks, belem, _, text = col
    to, titles, noted, near = (
        last,
        _nl_titles(run, blocks, text),
        set(),
        min(len(run.pages), last + notelines.TAIL_PAGES),
    )
    while True:  # read on while the notes go on, twice as far each time
        a, to = to, min(lim - 1, max(near, to))
        noted |= {p for p in range(a if a == last else a + 1, to + 1) if notelines.notes_head(_ct_top_line(run, p))} | (
            {p for p in run.NOTES if p not in built_ct and notelines.notes_head(_ct_top_line(run, p))}
            if a == last
            else set()
        )
        far = [(cs, h) for cs, h in _nl_after(run, run.NOTES[0] - 1, to, set()) if cs and cs[0]['pg'] not in built_ct]
        r = notelines.read_notes(
            [cs for cs, _ in far],
            {k for k, (_, h) in enumerate(far) if h},
            run.bind(_nl_text),
            last=last,
            repeats=_nl_kept(run, [cs for cs, _ in far]),
        )
        w = notelines.reach(r, last, titles, noted) if r['groups'] else None
        if w is None or w['ends'][0]['page'] < to - 2 or to >= lim - 1:
            break
        near = to + (to - last)
    if w is None:
        return None
    if w['stop']:
        res['stopped'] = w['stop']

    def notes_in(t, upto):
        return {
            (l['pg'], round(l['top']), round(l['x']))
            for g in t['plan']['built']
            for l in [t['r']['read'][t['r']['groups'][g]['paras'][0][0]]]
            if (l['pg'], l['col'], l['top']) < upto
        }

    for e in w['ends']:
        if e['page'] == last and e['cut'] is None or e['page'] < run.NOTES[0]:
            break  # the named pages, as they were read
        if e['page'] <= last and not (w['stop'] and w['stop']['why'] == 'back_matter' and w['stop']['page'] <= last):
            break  # nothing on them says that the notes end earlier
        cut = e['cut']
        rest = None
        if cut:  # what is printed from the cut on
            ls = r['read'] + r['not_read']
            i0 = next((i for i, l in enumerate(ls) if (l['pg'], l['col'], l['top']) == cut), None)
            if i0 is None:
                continue
            rest = {
                (c['pg'], round(c['top'], 1), round(c['x0'], 1))
                for l in ls[i0:]
                if l['pg'] == cut[0]
                for u, k in l['chars']
                for c in [far[u][0][k]]
            }
        t = _nl_try(
            run,
            [*run.NOTES, *range(last + 1, e['page'] + 1)]
            if e['page'] >= last
            else [p for p in run.NOTES if p <= e['page']],
            built_ct,
            col,
            cut,
            rest,
        )
        if 'plan' not in t:
            continue
        if 'plan' in got and notes_in(got, cut or (e['page'] + 1,)) - notes_in(t, cut or (e['page'] + 1,)):
            continue
        G_, new = t['r']['groups'], [g for g in t['plan']['built'] if t['r']['groups'][g]['page'] > last]
        left = [g for g in t['plan']['unsure'] if G_[g]['page'] > last]
        if e['page'] > last and sum(1 + G_[g].get('gap', 0) for g in left) > notelines.spare(len(new) + len(left)):
            continue
        t['res'] = {
            'pages': [run.NOTES[0], e['page']],
            'named': [run.NOTES[0], last],
            **t['res'],
            **({'ends_at': list(cut)} if cut else {}),
            **(
                {
                    'read_on': {
                        'pages': [min(G_[g]['page'] for g in new), max(G_[g]['page'] for g in new)],
                        'notes': len(new),
                    }
                }
                if new
                else {}
            ),
        }
        return t
    return None


def _nl_titles(run: ApplyRun, blocks, text):
    """The book's chapter titles, which its notes may repeat above each new count: the contents pages' entries and the headings
    of levels 1 and 2 before the notes. One that comes twice in either ("Exercises") names no chapter."""
    out = set()
    for ts in (
        [str(x.get('text') or '') for x in run.CT_ITEMS],
        [
            text(i)
            for i, b in enumerate(blocks)
            if b['kind'] == 'head' and (b['level'] or 9) <= 2 and 0 < (b['page'] or 0) < run.NOTES[0]
        ],
    ):
        n = collections.Counter(notelines.title_key(t) for t in ts if len(t) <= 160)
        out |= {t for t, k in n.items() if k == 1 and len(t) >= 4}
    return out


def _nl_try(run: ApplyRun, rng, built_ct, col, cut=None, rest=()):
    """The notes on the pages rng, read and planned, nothing written: {'res': what the record says of them} with 'units', 'r' and
    'plan' when every check holds. cut: the line on the last page that ends them there (read_notes' ends_at); rest: the places
    of the characters printed from it on."""
    res, last = {}, rng[-1]

    def refuse(why, **kw):
        res['refused'] = {'why': why, **kw}
        return {'res': res}

    to = res['read_to'] = min(
        len(run.pages), last + notelines.TAIL_PAGES, *(p - 1 for p in (*built_ct, run.INDEX_FROM) if p > last)
    )
    blocks, belem, _, text = col
    if any(mapped(run, S(e)) == 'Note' and run.eff_pg.get(e.objgen) in rng for e, _ in all_elems(run)):
        return refuse('has_note_tags')

    def follows(cs):
        return bool(cut) and any(
            c['pg'] > last or (c['pg'], round(c['top'], 1), round(c['x0'], 1)) in rest for c in cs[:1]
        )

    on = [
        i
        for i, b in enumerate(blocks)
        if b['page'] in rng
        and b['page'] not in built_ct
        and not (
            cut
            and b['page'] == last
            and follows([c for c in elem_chars(run, belem[i]) if str(c.get('text') or '').strip()])
        )
    ]
    E = [i for i in on if _bm_type(run, belem[i]) not in BM_HEADS]
    if not E:
        return refuse('no_lines')
    lists, extra, why = _bm_lists(run, E, belem)
    if why:
        return refuse(why)
    if extra:
        return refuse('list_outside_section')  # a list that runs on past the last notes page
    if any(blocks[i].get('spoken') or '/E' in belem[i] for i in E):
        return refuse('spoken_text')
    # the paragraphs after the notes that the last note could take in whole; everything else there is only read
    tail = (
        []
        if cut
        else [
            i
            for i, b in enumerate(blocks)
            if last < (b['page'] or 0) <= to
            and _bm_type(run, belem[i]) == 'P'
            and not b.get('spoken')
            and '/E' not in belem[i]
            and _bm_type(run, run.parent_of[belem[i].objgen]) in BM_HOLDERS
        ]
    )
    units = _bm_units(run, belem, on, lists)
    n_on = len(units)
    units += _bm_units(run, belem, tail)
    more = [
        (cs, h_)
        for cs, h_ in _nl_after(
            run,
            last - 1 if cut else last,
            to,
            {belem[i].objgen for i in on + tail} | {li['L'].objgen for li in lists.values()},
        )
        if not cut or follows(cs)
    ]
    heads = {u for u, un in enumerate(units) if _bm_type(run, belem[un['block']]) in BM_HEADS} | {
        len(units) + k for k, (_, h_) in enumerate(more) if h_
    }
    css = [un['chars'] for un in units] + [cs for cs, _ in more]
    r = notelines.read_notes(css, heads, run.bind(_nl_text), last=last, ends_at=cut, repeats=_nl_kept(run, css))
    if r['why']:
        return refuse(r['why'], notes=r['notes'], unread=r['unread'])
    first = next(x['page'] for x in r['groups'] if x['kind'] in ('note', 'unsure'))
    res['headed'] = bool(
        r['headed']
        or notelines.notes_head(_ct_top_line(run, first))
        or any(  # tagged, hidden as a running head, or on the page before
            b['kind'] == 'head' and 0 < rng[0] - (b['page'] or 0) <= 2 and notelines.notes_head(text(i))
            for i, b in enumerate(blocks)
        )
    )
    if r['after']:
        # more: they may go on past the last page read
        res['after'] = {**r['after'], **({'more': True} if r['after']['pages'][1] == to < len(run.pages) else {})}
    # the last note runs on past the last page: it takes the paragraphs there that hold nothing else, or stays as it was
    z, joins = r['z'], set()
    if z is not None:
        held = collections.defaultdict(set)  # what each block after the notes holds (None: content that is only read)
        for (u, _), (g, _) in r['of'].items():
            if u >= n_on:
                held[units[u]['block'] if u < len(units) else None].add(g)
        its = {m for m, gs in held.items() if z in gs}
        joins = its if None not in its and all(len(held[m]) == 1 for m in its) else None
    p = _nl_plan(run, units, n_on, r, belem, lists, joins or set(), z if joins is None else None)
    if joins and ('why' in p or z not in p['built']):
        p = _nl_plan(run, units, n_on, r, belem, lists, set(), z)  # the notes before it don't depend on it
    if 'why' in p:
        return refuse(**p)
    return {'res': res, 'units': units, 'r': r, 'plan': p}


def _nl_plan(run: ApplyRun, units, n_on, r, belem, lists, joins, left, shared=None):
    """What becomes of each piece of content, or {'why': the reason nothing is written}. joins: the paragraphs after the last
    notes page that belong to the last note; left: a note that stays as it was; shared: what the chapters' sections have in
    common (_nl_chapters). Nothing is written here."""
    use = [u for u, un in enumerate(units) if u < n_on or un['block'] in joins]
    G_, stay, one = r['groups'], set() if left is None else {left}, set()
    own = {}  # each run's (group, paragraph)
    for u in use:
        at = {r['of'][u, k] for k in range(len(units[u]['chars'])) if (u, k) in r['of']}
        if not at:
            continue
        own[u] = min(at)
        gs = {g for g, _ in at}
        if len(gs) > 1:
            stay |= gs  # a run across a note's edge: those notes stay as they were
        elif len(at) > 1:
            one.add(own[u][0])  # across a paragraph's edge: the note is kept in one piece
    for order in (use, use[::-1]):  # a kid with no characters goes with the one before it, else after
        near = {}
        for u in order:
            if u in own:
                near[units[u]['block']] = own[u]
            elif units[u]['block'] in near:
                own[u] = near[units[u]['block']]
    lfirst = {li['first']: li for li in lists.values()}

    def lang_at(e):  # (the language in force in e, the tag that says it: None is the document's own)
        while isinstance(e, pikepdf.Dictionary) and '/S' in e:
            if str(e.get('/Lang', '')):
                return str(e.Lang), e.objgen
            e = run.parent_of.get(e.objgen)
        return str(run.pdf.Root.get('/Lang', '')), None

    lang_of = {u: lang_at(units[u]['in']) for u in use}
    langs, whole = collections.defaultdict(set), collections.defaultdict(set)
    for u, (g, _) in own.items():
        m = units[u]['block']
        langs[g].add(lang_of[u][0])
        whole[m].add(g)
        if _bm_type(run, belem[m]) in BM_HEADS and 'heading' not in (G_[g]['kind'], G_[g].get('was')):
            stay.add(g)  # a heading's own text read into a note
    stay |= {g for g, v in langs.items() if len(v) > 1}
    unsure = [g for g, x in enumerate(G_) if x['kind'] == 'unsure' or x['kind'] == 'note' and g in stay]
    built = {g for g, x in enumerate(G_) if x['kind'] == 'note' and g not in stay}
    if len(built) < r['least'] or r['unread'] + sum(1 for g in unsure if G_[g]['kind'] == 'note') > notelines.spare(
        len(built) + sum(1 for g in unsure if not G_[g].get('maybe')), r['chapter']
    ):
        return {'why': 'notes_cannot_move', 'notes': len(built), 'unread': len(unsure)}
    # what becomes of each run: its note's; its old list's or paragraph's, when that holds no line of a built note and so stays
    # as it was; else a paragraph of its own
    gone = {m for m, gs in whole.items() if _bm_type(run, belem[m]) not in BM_HEADS and gs & built}
    keys = {}
    for u in use:
        m = units[u]['block']
        g, q = own.get(u, (None, 0))
        keys[u] = ('note', g) if g in built else ('old', m) if m not in gone else ('p', g, q, lang_of[u][0])
    # ks_of: each block's elements to be, in order
    us_of, ks_of = (collections.defaultdict(list), collections.defaultdict(dict))
    for u, k in keys.items():
        us_of[k].append(u)
        ks_of[units[u]['block']][k] = True
    # each element's printed place: its first line's group
    rank = {k: min((own[u] for u in us if u in own), default=None) for k, us in us_of.items()}
    # only what is printed among the notes is put in order. The range may begin or end pages too wide (one book's: 13 pages of
    # tables before the notes): what is printed there keeps its place, and between two such blocks nothing changes either
    new_ = [v for k, v in rank.items() if k[0] != 'old']
    lo_, hi_ = min(new_), max(new_)
    among = gone | {k[1] for k, v in rank.items() if k[0] == 'old' and v is not None and lo_ < v < hi_}
    for k, v in rank.items():
        if k[0] == 'old' and v is not None and k[1] not in among:
            rank[k] = (-1, 0) if v <= lo_ else (len(G_), 0)
    tops = {m: (lfirst[m]['L'] if m in lfirst else belem[m]) for m in ks_of}
    pars = {}
    for m in among:
        par = run.parent_of.get(tops[m].objgen)
        pars[par.objgen if isinstance(par, pikepdf.Dictionary) else None] = par
    if None in pars or (0, 0) in pars:
        return {'why': 'mixed_container'}
    place = {e.objgen: m for m, e in tops.items()}

    # a one-item list taken apart by an earlier step leaves a plain Div beside the notes: what it holds takes its place
    def plain(e):
        return (
            mapped(run, S(e)) == 'Div'
            and set(e.keys()) <= {'/Type', '/S', '/P', '/K', '/Pg', '/ID'}
            and all(is_elem(run, k) and (k.objgen in place or plain(k)) for k in kids(run, e))
        )

    flat = set()
    for x in pars.values():
        up, divs = x, set()
        while isinstance(up, pikepdf.Dictionary) and '/S' in up and plain(up):
            divs.add(up.objgen)
            up = run.parent_of.get(up.objgen)
        if isinstance(up, pikepdf.Dictionary) and up.objgen in pars:
            flat |= divs
    # what goes: nothing else may point at it (a bookmark, a destination, a tag that stays); the ParentTree follows by itself. A
    # list after the notes that says it goes on from one of these lists (/ContinuedFrom) only stops saying so
    moves, going, resume = {u['kid'].objgen for u in units if is_elem(run, u['kid'])}, set(flat), []

    def under(e):
        going.add(e.objgen)
        for k in kids(run, e):
            if is_elem(run, k) and k.objgen not in moves:
                under(k)

    for m in gone:
        under(tops[m])
    shared = {'gone': set()} if shared is None else shared
    if 'refs' not in shared:  # an earlier section's lists are `gone`: what they name counts no more
        shared['refs'], _, shared['dests'], _ = _reference_map(run)
        shared['named'], shared['el'] = _ids_named(run), {e.objgen: e for e, _ in all_elems(run)}
    refs, dests, named, el = (shared[k] for k in ('refs', 'dests', 'named', 'el'))
    ids = {bytes(el[o].ID) for o in going if o in el and '/ID' in el[o]}
    if any(not x.startswith('ParentTree') for o in going for x in refs.get(o, ())) or ids & dests:
        return {'why': 'named_elsewhere'}
    for o in {w for i in ids for w in named.get(i, ())} - going - shared['gone']:
        own_a = (
            []
            if o not in el or mapped(run, S(el[o])) != 'L'
            else list(el[o].A)
            if isinstance(el[o].A, pikepdf.Array)
            else [el[o].A]
        )
        at = [
            a
            for a in own_a
            if isinstance(a, pikepdf.Dictionary)
            and isinstance(a.get('/ContinuedFrom'), pikepdf.String)
            and bytes(a.ContinuedFrom) in ids
        ]
        if not at:
            return {'why': 'named_elsewhere'}
        resume += at
    pars = {o: x for o, x in pars.items() if o not in flat}

    def laid(e):
        return [x for k in kids(run, e) for x in (laid(k) if is_elem(run, k) and k.objgen in flat else [k])]

    # one container per page, side by side (some auto-taggers' Art): each note stays in the one it starts in
    if len(pars) > 1:
        ups = {
            run.parent_of[x.objgen].objgen if isinstance(run.parent_of.get(x.objgen), pikepdf.Dictionary) else None
            for x in pars.values()
        }
        if (
            len(ups) != 1
            or None in ups
            or any(mapped(run, S(x)) not in ('Art', 'Sect', 'Div', 'Part') for x in pars.values())
        ):
            return {'why': 'mixed_container'}
        up = run.parent_of[next(iter(pars.values())).objgen]
        pars = {k.objgen: k for k in kids(run, up) if is_elem(run, k) and k.objgen in pars}  # in the tag tree's order
    why_f = stm_refusal(
        run,
        [units[u]['kid'] for u, k in keys.items() if k[0] != 'old' and isinstance(units[u]['kid'], pikepdf.Dictionary)],
    )
    if why_f:
        return {'why': 'stm_refusal', 'form': why_f}
    done, cur, layout, home, high, moved = set(), None, [], {}, (-1, 0), 0
    for par in pars.values():
        lk = laid(par)
        # (printed place, element key or None, kid): any other kid (a picture, a table, a page number left as
        # text) follows the one before it
        slots = []
        at_ = [i for i, k in enumerate(lk) if is_elem(run, k) and place.get(k.objgen) in among]
        lo, hi = at_[0], at_[-1]
        for k in lk[lo : hi + 1]:
            m = place.get(k.objgen) if is_elem(run, k) else None
            if m is None:
                slots.append((cur or (-1, 0), None, k))
                continue
            for key in ks_of[m]:
                if key in done:
                    continue
                done.add(key)
                home[key] = par
                cur = rank[key] or cur or (-1, 0)
                slots.append((cur, key, k))
        printed = sorted(slots, key=lambda s: s[0])  # stable: what has the same place keeps its order
        moved += sum(1 for a, b in zip(slots, printed) if a[1] != b[1])
        if not printed and not lk[:lo] + lk[hi + 1 :]:
            return {'why': 'container_emptied'}
        if printed and printed[0][0] < high:
            return {'why': 'containers_out_of_order'}
        high = printed[-1][0] if printed else high
        layout.append((par, lk[:lo], printed, lk[hi + 1 :]))
    lang = {}  # each new element's own /Lang: none when its new parent already says it
    for key, par in home.items():
        said, by = lang_of[us_of[key][0]]
        lang[key] = '' if by == lang_at(par)[1] else said
    return {
        'built': built,
        'unsure': unsure,
        'us_of': us_of,
        'own': own,
        'one': one,
        'lang': lang,
        'home': home,
        'layout': layout,
        'reordered': moved,
        'left': left,
        'resume': resume,
        'going': going,
        'lists': sum(1 for m in gone if m in lfirst),
    }


def _nl_write(run: ApplyRun, res, units, r, p, shared=None):
    """The notes and paragraphs of _nl_plan's plan p, written: every check is made by then."""
    G_, own, line = r['groups'], p['own'], r['line_text']
    created, new = set(), {}

    def fill(el_type, parent, us, pg0, lang):
        ks = []
        for u in us:
            k, upg = units[u]['kid'], units[u].get('pg')
            if isinstance(k, int):
                k = mcr(run, upg, k)
            elif isinstance(k, pikepdf.Dictionary) and '/Pg' not in k and upg and upg != pg0:
                tree_set(run, k, '/Pg', run.pages[upg - 1].obj)
            ks.append(k)
        e = new_elem(run, el_type, parent, ks, pg=pg0, **({'Lang': pikepdf.String(lang)} if lang else {}))
        for k in ks:
            if is_elem(run, k):
                tree_set(run, k, '/P', e)
        point_at(run, e, [k for k in ks if not is_elem(run, k)], pg0)
        created.add(e.objgen)
        return e

    def page_of(us):
        return next((c['pg'] for u in us for c in units[u]['chars'] if c.get('pg')), units[us[0]].get('pg'))

    line_at = {uk: i for i, l in enumerate(r['read']) for uk in l['chars']}
    # a note left as text: how the paragraph it stands in reads now (its next line may be the next heading)
    whole, key_of = ({}, {u: k for k, us in p['us_of'].items() for u in us})
    flat = lambda t: re.sub(r'\W', '', t)
    for g in p['unsure']:
        u0 = r['read'][G_[g]['paras'][0][0]]['chars'][0][0]
        k0, one_ = key_of.get(u0), flat(line[G_[g]['paras'][0][0]][:40])
        t_ = ' '.join(
            GT(
                run,
                [
                    c
                    for u in p['us_of'].get(k0, ())
                    if k0[0] == 'p' or same(units[u]['in'], units[u0]['in'])
                    for c in units[u]['chars']
                ],
            ).split()
        )
        if one_ and flat(t_).startswith(one_) and len(flat(t_)) > len(one_):
            whole[g] = {'whole': latetext.cut(t_)}
    # each run's printed place
    pos = {
        u: n
        for n, u in enumerate(sorted((u for u, k in r['of'] if k == 0), key=lambda u: (r['of'][u, 0], line_at[u, 0])))
    }
    for key, us in p['us_of'].items():
        if key[0] == 'old':
            continue
        if all(u in pos for u in us):
            us = sorted(us, key=lambda u: (own[u], pos[u]))
        lang, parts = p['lang'][key], [us]
        if key[0] == 'note' and key[1] not in p['one']:
            byp = collections.defaultdict(list)
            for u in us:
                byp[own[u][1]].append(u)
            parts = [byp[q] for q in sorted(byp)]
        par = p['home'][key]
        if len(parts) == 1:
            new[key] = fill('Note' if key[0] == 'note' else 'P', par, us, page_of(us), lang)
        else:
            nt = new_elem(run, 'Note', par, [], pg=page_of(us), **({'Lang': pikepdf.String(lang)} if lang else {}))
            created.add(nt.objgen)
            set_kids(run, nt, [fill('P', nt, us_, page_of(us_), '') for us_ in parts])
            new[key] = nt
            res['of_several_paragraphs'] = res.get('of_several_paragraphs', 0) + 1
    for par, before, printed, after in p['layout']:
        for k in before + [k for _, key, k in printed if key is None or key[0] == 'old'] + after:
            up = run.parent_of.get(k.objgen) if is_elem(run, k) else None
            if up is None or up.objgen == par.objgen:
                continue
            tree_set(run, k, '/P', par)  # it stood in a Div whose content takes its place
            if '/Pg' not in k and '/Pg' in up:
                tree_set(run, k, '/Pg', up.Pg)
        set_kids(
            run, par, before + [new[key] if key is not None and key[0] != 'old' else k for _, key, k in printed] + after
        )
    for a in p['resume']:
        for k in ('/ContinuedFrom', '/ContinuedList'):
            if k in a:
                del a[k]

    def named(gs):
        return [
            {
                'page': G_[g]['page'],
                'starts': line[G_[g]['paras'][0][0]][:40],
                **whole.get(g, {}),
                **({'runs_on': True} if g == p['left'] else {'maybe': True} if G_[g].get('maybe') else {}),
            }
            for g in gs
        ]

    res.update(
        notes=len(p['built']),
        sequences=r['counts'],
        lists_dissolved=p['lists'],
        lines=r['lines'],
        reordered=p['reordered'],
        unsure=named(p['unsure']),
        subheadings=named([g for g, x in enumerate(G_) if x['kind'] == 'head']),
    )
    g0 = min(p['built'])  # 196r: a later page tagged before the first note is read as text before the notes: say so
    early = {r['read'][i]['pg'] for x in G_[:g0] for q in x['paras'] for i in q}
    early = sorted(n for n in early if G_[g0]['page'] < n <= res['pages'][1])
    if early:
        res['tagged_early'] = early
    ok(run, 'notes: endnote read from its printed lines tagged Note', len(p['built']))
    if shared is not None:
        shared['created'] |= created
        shared['gone'] |= p['going']
        return  # the rest once, after the last chapter
    fix_notes(run)  # a unique /ID on each, and the IDTree
    reindex(run)
    _bm_refresh_parents(run, created)
