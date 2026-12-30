"""apply_tables.py: tables: those a person approved beside the page, a table's own children, header cells and their direction.

op_tables_from_scans(run, spec)  a scanned table built from the reading a person approved (lib/tablereview.py)
settle_tables(run, step)         a caption that is a heading or a paragraph now leaves its table and is read beside it
op_tables(run, spec)             header cells, spans, title and note rows, as the work order says
fix_th_scope(run)                every header cell says what it heads
"""

import hashlib, sys

import pikepdf

from lib import apply_hiding, tablecells, tablegrid, tablereview, tablespan
from lib.apply_parts import TABLE_PARTS, detach_from, live_types, moved_kids, point_at, stm_refusal
from lib.apply_run import PG, ApplyRun, obj, ok, reject, rule_fix
from lib.apply_text import box_of, box_of_all, desc_runs, elem_gaptext, pages_of
from lib.apply_tree import (
    S,
    _index_add,
    _index_drop,
    all_elems,
    index_fresh,
    is_elem,
    kids,
    mapped,
    new_elem,
    reindex,
    same,
    set_kids,
    tree_set,
    without,
)
from lib.sections import excerpt


def setup(run: ApplyRun) -> None:
    run._src_sha = []
    run.KIDS_WERE = {}  # {a table's child in the input: (its tag, what the role map made of it)}
    run.KEPT_CAPTIONS = set()  # captions that no place beside the table could be found for: they stay captions
    run.REMAPPED_KIDS = set()  # captions the publisher's role map called something else, and no decision named
    run.LEFT_TABLE = {}  # {table: {'at': {child: its place}, 'before': [...], 'after': [...]}}: what left it


def approval_why(run: ApplyRun, it, offer_sha):
    """Why this approval can't be used, or None. Checked here too, whatever checked the work order before: the offer was read from this very file, it is
    the one that was approved, and a person is named."""
    o = it.get('offer') if isinstance(it, dict) else None
    if not isinstance(o, dict):
        return "it doesn't say what was approved"
    if not str((it.get('approved') or {}).get('by') or '').strip():
        return 'no person approved it'
    if it.get('sha') != offer_sha(o):
        return 'what it shows has changed since it was approved'
    if o.get('source') != SRC_SHA(run):
        return 'it was approved for another version of this PDF'
    return None


def SRC_SHA(run: ApplyRun):
    if not run._src_sha:
        with open(run.SRC, 'rb') as f:
            run._src_sha.append(hashlib.sha256(f.read()).hexdigest())
    return run._src_sha[0]


def refuse_offer(run: ApplyRun, res: dict[str, list], what: str, pno: int | None, why: str) -> None:
    """An approved offer that can't be carried out: a refusal of the work order, and one in the step's own result."""
    reject(run, what, why)
    res['refused'].append({'page': pno, 'why': why})


def _spoken_later(run: ApplyRun, runs: set[tuple]) -> bool:
    """Whether a tag that gets its spoken text later (op_spoken_words) holds one of these runs: build() can't see it."""
    return any(
        (p, sk or 0, m) in runs
        for og, P in run._SP_PENDING.items()
        for p, sk, m in desc_runs(run, P['el'], run.eff_pg.get(og))
    )


def _hide_again(run: ApplyRun, runs: list[tuple]) -> None:
    """The column names and the title that the later pages of a table print again are decoration: build() has taken their tags already."""
    plan = apply_hiding._Plan({'elements': []})
    plan.released = {}
    layout = pikepdf.Dictionary(Type=pikepdf.Name.Layout)
    label = 'column names or title of a table, printed again on its next page'
    plan.targets = {(page, form or None, mcid): (None, None, layout, label) for page, form, mcid in runs}
    apply_hiding._write_streams(run, plan)
    if len(plan.done) != len(runs):
        raise RuntimeError('what its later pages print again could not be marked as decoration')


def op_tables_from_scans(run: ApplyRun, spec):
    """Tables a person approved, one by one, beside the scan (lib/tablereview.py). Runs after every step that hides text or gives a word its spoken text
    and before the steps that read paragraphs, lists and headings. build() refuses before its first change, so a table is built whole or left as it was."""
    res = run.log['tables_from_scans'] = {'built': [], 'refused': []}
    for it in spec:
        o = it.get('offer') if isinstance(it, dict) else None
        pno = o.get('page') if isinstance(o, dict) else None
        what = f'table approved on {PG(run, pno)}'

        why = approval_why(run, it, tablereview.sha)
        if why:
            refuse_offer(run, res, what, pno, why)
            continue
        reindex(run)
        if not tablespan.whole(o):
            refuse_offer(run, res, what, pno, "its pages don't fit together")
            continue
        pages = o.get('pages') or [pno]
        had = {g for g, p in run.eff_pg.items() if p in pages}
        if _spoken_later(run, tablespan.runs(o)):
            why = 'a line of this table was given its own spoken text, which would be lost in the table'
            refuse_offer(run, res, what, pno, why)
            continue
        run.TREE_V += 1  # build() writes the tag tree itself: the kept index is stale from here,
        try:
            if o.get('parts'):
                r = tablespan.build(run.pdf, o, it.get('header_rows'), it.get('header_cols'))
                _hide_again(run, r.pop('again'))
            else:
                r = tablereview.build(run.pdf, pno, o, it.get('header_rows'), it.get('header_cols'))
        except tablereview.Refused as e:
            refuse_offer(run, res, what, pno, str(e).rstrip('.'))
            continue
        except Exception as e:  # not a refusal: part of the tags may be written, so no PDF is
            sys.exit(
                f'apply.py stopped: the table approved on {PG(run, pno)} could not be built ({type(e).__name__}: {e}). Nothing was written. Take that approval back on the review page and run again.'
            )
        finally:
            run.TREE_V += 1  #   and after it, however it ended
        reindex(run)
        run.IN_TABLE.update(had - run.eff_pg.keys())
        res['built'].append(
            {
                'page': pno,
                'id': o['id'],
                'caption': o.get('caption'),
                'header_rows': it['header_rows'],
                'header_cols': it['header_cols'],
                **r,
                **it['approved'],
            }
        )
        ok(run, 'table built from a scan, approved by a person')


# A table holds rows, groups of rows and a caption (PDF/UA 7.2-3). When a decision makes its caption something else (a heading, a
# paragraph, a note), that tag leaves the table and is read beside it. Every step that changes types calls settle_tables() at its
# end, and fix_table_kids() looks at the finished tree once more. Only what this run changed is moved.
IN_A_TABLE = {'TR', 'THead', 'TBody', 'TFoot', 'Caption'}


def wrong_kids(run: ApplyRun):
    """[(table, child, its type now)] for each child of a table that has no place in one."""
    now, is_table, out = live_types(run), {}, []
    for e, par in all_elems(run):
        if par.objgen not in is_table:
            is_table[par.objgen] = now(S(par)) == 'Table'
        if is_table[par.objgen] and now(S(e)) not in IN_A_TABLE:
            out.append((par, e, now(S(e))))
    return out


def tables_as_they_were(run: ApplyRun):
    now = live_types(run)
    for e, par in all_elems(run):
        if now(S(par)) == 'Table':
            run.KIDS_WERE[e.objgen] = (S(e), now(S(e)))


def changed_here(run: ApplyRun, e):
    """Whether this run gave a table's child the type that has no place there (else it came that way with the file)."""
    if e.objgen not in run.KIDS_WERE:
        return True
    if e.objgen in run.REMAPPED_KIDS or e.objgen in run.KEPT_CAPTIONS and S(e) in IN_A_TABLE:
        return False
    tag, was = run.KIDS_WERE[e.objgen]
    return was in IN_A_TABLE or tag in IN_A_TABLE and (S(e) != tag or tag in run.log['rolemap'])


BESIDE = 3  # points a caption may reach into its table's box and still stand above or below it


def beside(run: ApplyRun, table, e, gone):
    """('before' or 'after', how it was told) for child e of a table that the tags `gone` leave, or (None, None). The page decides:
    above the table or below it, in the same column, with no row on a page before or after. When it can't (side by side, on another
    page, no text found), e's place among the children does."""
    ks = kids(run, table)
    at = next(i for i, k in enumerate(ks) if same(k, e))
    stays = [not (is_elem(run, k) and k.objgen in gone) for k in ks]
    now = live_types(run)
    body = [k for k, s_ in zip(ks, stays) if s_ and is_elem(run, k) and now(S(k)) != 'Caption']
    own = {p for p, _sk, _m in desc_runs(run, e, run.eff_pg.get(e.objgen)) if p}
    if len(own) == 1 and body:
        pg = next(iter(own))
        a, b = box_of(run, e, pg), box_of_all(run, body, pg)
        rows = {p for k in body for p, _sk, _m in desc_runs(run, k, run.eff_pg.get(k.objgen)) if p}
        # beside another column's table, higher or lower says nothing of the order
        if a and b and a[0] < b[2] and b[0] < a[2]:
            if a[3] <= b[1] + BESIDE and min(rows) == pg:
                return 'before', 'page'
            if a[1] >= b[3] - BESIDE and max(rows) == pg:
                return 'after', 'page'
        if rows and min(rows) > pg:
            return 'before', 'page'
        if rows and max(rows) < pg:
            return 'after', 'page'
    if not any(stays[:at]):
        return 'before', 'place'
    return ('after', 'place') if not any(stays[at + 1 :]) else (None, None)


def leave_table(run: ApplyRun, table, e, side):
    """Moves child e of a table to stand beside it, whole: its content, spoken text and index entries stay its own, and what it took
    from the table (page, language) is written on it. Two that leave one table on the same side keep their order."""
    par = run.parent_of[table.objgen]
    left = run.LEFT_TABLE.setdefault(table.objgen, {'at': {}, 'before': [], 'after': []})
    at = left['at']
    for i, k in enumerate(kids(run, table)):
        if is_elem(run, k):
            at.setdefault(k.objgen, i)
    if '/Lang' in table and '/Lang' not in e:
        up = par
        while up is not None and '/Lang' not in up and up.objgen in run.parent_of:
            up = run.parent_of[up.objgen]
        if str(up.Lang if up is not None and '/Lang' in up else run.pdf.Root.get('/Lang', '')) != str(table.Lang):
            e.Lang = table.Lang
    pg = run.eff_pg.get(e.objgen)
    run._kept['index'] = None
    _index_drop(run, e)
    if '/Pg' not in e and pg is not None and pg != run.eff_pg.get(par.objgen):
        tree_set(run, e, '/Pg', run.pages[pg - 1].obj)
    detach_from(run, table, e)
    tree_set(run, e, '/P', par)
    ks = kids(run, par)
    where = {k.objgen: i for i, k in enumerate(ks) if is_elem(run, k)}
    i = where[table.objgen]
    if side == 'before':
        i = min([i] + [where[o] for o in left['before'] if o in where and at[o] > at[e.objgen]])
    else:
        i = max([i] + [where[o] for o in left['after'] if o in where and at[o] < at[e.objgen]]) + 1
    set_kids(run, par, ks[:i] + [e] + ks[i:])
    left[side].append(e.objgen)
    _index_add(run, e, par)
    index_fresh(run)


def settle_tables(run: ApplyRun, step, wait=()):
    """After a step that changed types: each child that no longer has a place in its table leaves it. One that can't be placed is
    a caption again. Returns those, as [(tag, why, the type it had been given)]. wait: tags that a later decision names, which decides."""
    reindex(run)
    todo, back = {}, []
    for table, e, t in wrong_kids(run):
        if e.objgen not in wait and changed_here(run, e):
            todo.setdefault(table.objgen, (table, []))[1].append((e, t))
    for table, es in todo.values():
        gone = {e.objgen for e, _ in es}
        sides = [(e, t, *beside(run, table, e, gone)) for e, t in es]
        for e, t, side, how in sides:
            tag, was = run.KIDS_WERE.get(e.objgen, (None, None))
            row = {
                'obj': f'{e.objgen[0]} {e.objgen[1]}',
                'page': min(pages_of(run, e, run.eff_pg.get(e.objgen)) - {None}, default=None),
                'type': t,
                'step': step,
            }
            why = (
                'it is a part of the table, not its caption'
                if was in TABLE_PARTS
                else 'the table has a spoken text of its own'
                if '/ActualText' in table
                else 'the page and the tags do not say whether it is read before the table or after it'
                if side is None
                else ''
            )
            if not why:
                row['text'] = excerpt(elem_gaptext(run, e))
                leave_table(run, table, e, side)
                run.log.setdefault('table_kids', {}).setdefault('moved', []).append({**row, 'side': side, 'by': how})
                ok(run, 'table: tag that is no longer its caption read beside it')
                continue
            if tag is None:
                continue  # made by this run, so there is nothing to go back to: fix_table_kids() lists it
            e.S = pikepdf.Name('/' + (was if was in TABLE_PARTS else 'Caption'))
            run.KEPT_CAPTIONS.add(e.objgen)
            back.append((e, why, t))
            run.log.setdefault('table_kids', {}).setdefault('kept', []).append({**row, 'why': why})
    return back


def later_retypes(run: ApplyRun):
    return {obj(run, it['obj']).objgen for it in run.wo.get('retype') or []}


def kept_caption(run: ApplyRun, what, back):
    for e, why, t in back:
        reject(
            run,
            f'{what} {e.objgen[0]} {e.objgen[1]}',
            f'{t} has no place inside a table, and the tag was not moved out: {why}',
        )


def _set_parent(run: ApplyRun, tag: pikepdf.Dictionary, parent: pikepdf.Dictionary) -> None:
    tree_set(run, tag, '/P', parent)


def table_rows(run: ApplyRun, t):
    rows = []
    for k in kids(run, t):
        if not is_elem(run, k):
            continue
        if mapped(run, S(k)) == 'TR':
            rows.append(k)
        elif mapped(run, S(k)) in ('THead', 'TBody', 'TFoot'):
            rows += [r for r in kids(run, k) if is_elem(run, r) and mapped(run, S(r)) == 'TR']
    return rows


def row_cells(run: ApplyRun, r):
    return [c for c in kids(run, r) if is_elem(run, c) and mapped(run, S(c)) in ('TD', 'TH')]


# lib/tablecells.py: the one rule audit.py's layout uses too
_table_dicts, table_attr = (tablecells.table_dicts, tablecells.table_attr)


def set_table_attr(cell, key, value):
    """Set key in the cell's own /O /Table attribute dict. One shared with other cells (indirect) is copied first, so
    no other cell changes; a cell with no such dict gets one beside its other attributes."""
    a = cell.get('/A')
    arr = a if isinstance(a, pikepdf.Array) else None
    for i, d in enumerate(arr if arr is not None else [a] if a is not None else []):
        if isinstance(d, pikepdf.Dictionary) and str(d.get('/O')) == '/Table':
            if d.is_indirect:
                d = pikepdf.Dictionary({k_: v_ for k_, v_ in d.items()})
                if arr is not None:
                    arr[i] = d
                else:
                    cell.A = d
            d[key] = value
            return
    new = pikepdf.Dictionary(O=pikepdf.Name('/Table'))
    new[key] = value
    if a is None:
        cell.A = new
    elif arr is not None:
        arr.append(new)
    else:
        cell.A = pikepdf.Array([a, new])


span = tablecells.span


def del_table_attr(cell, key):
    if table_attr(cell, key) is None:
        return
    set_table_attr(cell, key, pikepdf.Name('/None'))  # gives the cell its own dict first, so no other cell changes
    for d in _table_dicts(cell):
        if str(d.get('/O')) == '/Table' and key in d:
            del d[key]


def cell_empty(run: ApplyRun, c):
    """Nothing to read in it: a gap between columns, say. Such a cell never heads anything."""
    return tablecells.cell_empty(c, run.bind(elem_gaptext), run.bind(kids), lambda k: mapped(run, S(k)))


def rebuild_idtree(run: ApplyRun):
    first = {}
    for el, _ in all_elems(run):
        if '/ID' in el:
            first.setdefault(bytes(el.ID), el)
    flat = []
    for k in sorted(first):
        flat += [pikepdf.String(k), first[k]]
    run.st.IDTree = pikepdf.Dictionary(Names=pikepdf.Array(flat))


def table_row_out(run: ApplyRun, t, row):
    """Take a row out of its table; a THead, TBody or TFoot it leaves empty goes too."""
    host = run.parent_of[row.objgen]
    set_kids(run, host, without(kids(run, host), row))
    if not same(host, t) and not kids(run, host):
        set_kids(run, t, without(kids(run, t), host))


BLOCKS = {'P', 'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'Div', 'L', 'BlockQuote', 'Note', 'Code', 'Figure', 'Formula'}


def _is_block(run: ApplyRun, k) -> bool:
    return is_elem(run, k) and mapped(run, S(k)) in BLOCKS


def _adopt(run: ApplyRun, el, items: list, pg):
    """Makes these the children of el, and returns el."""
    set_kids(run, el, items)
    for k in items:
        if is_elem(run, k):
            tree_set(run, k, '/P', el)
    point_at(run, el, items, pg)
    return el


def _cell_items(run: ApplyRun, t, cells: list, pg) -> list:
    """The cells' content, ready to move, each piece on its own page. A cell's ActualText, Alt or Lang stays with
    its own content, on a tag around it: a Div when it holds paragraphs (a Span can't), else a Span."""
    out = []
    for c in cells:
        ks = moved_kids(run, c, pg)
        keep = {k[1:]: c[k] for k in ('/ActualText', '/Alt', '/Lang') if k in c}
        if keep and ks:
            kind = 'Div' if any(_is_block(run, k) for k in ks) else 'Span'
            out.append(_adopt(run, new_elem(run, kind, t, [], pg=pg, **keep), ks, pg))
        else:
            out += ks
    return out


def _first_page(run: ApplyRun, cells: list) -> int | None:
    return next((run.eff_pg[c.objgen] for c in cells if run.eff_pg.get(c.objgen)), None)


def _loose_as_paragraph(run: ApplyRun, host, loose: list, notes: list, pg) -> None:
    """The loose text gathered so far, if any, becomes a paragraph among the notes, and `loose` is empty again."""
    if loose:
        notes.append(_adopt(run, new_elem(run, 'P', host, [], pg=pg), list(loose), pg))
        loose.clear()


def _note_row_out(run: ApplyRun, t, host, cells: list, notes: list) -> None:
    """Adds what a note row holds to `notes`, the tags that will follow the table. A paragraph (or other block) in it moves out as
    it is; loose text around it becomes a paragraph of its own, so no P ever holds a P."""
    pg = _first_page(run, cells)
    loose = []
    for k in _cell_items(run, t, cells, pg):
        if not _is_block(run, k):
            loose.append(k)
            continue
        _loose_as_paragraph(run, host, loose, notes, pg)
        kpg = run.eff_pg.get(k.objgen) or pg
        if '/Pg' not in k and kpg:
            tree_set(run, k, '/Pg', run.pages[kpg - 1].obj)  # it would take the page of its new parent
        tree_set(run, k, '/P', host)
        notes.append(k)
    _loose_as_paragraph(run, host, loose, notes, pg)


def op_tables(run: ApplyRun, spec):
    """Real tables: the work order reads their rows ({obj, title_rows, note_rows, header_rows, header_cols, group_rows,
    repeat_rows}; lib/tablegrid.py works out who heads what). Header cells become TH with a Scope, and data cells list
    their headers by ID where a Scope can't say it. A TH the reading doesn't name goes back to TD, and an empty cell never
    heads anything. The title rows become the table's one Caption (a table that already has one is rejected) and each
    note row a paragraph after it; a cell that names a header which left the table or became a data cell stops naming
    it. Only the tags change, never the content; a reading that doesn't fit the table is rejected for a person (WCAG 1.3.1)."""
    reindex(run)
    relinked = ids_gone = False
    for it in spec or []:
        what = f'tables {it.get("obj")}'
        try:
            t = obj(run, it['obj'])
        except Exception:
            reject(run, what, 'no such object')
            continue
        if not is_elem(run, t) or mapped(run, S(t)) != 'Table':
            reject(run, what, 'not a table (or it was flattened)')
            continue
        rows = table_rows(run, t)
        grid = [row_cells(run, r) for r in rows]
        reading = {k: int(it.get(k, 0)) for k in ('title_rows', 'note_rows', 'header_rows', 'header_cols')}
        # #227 (Pearl): column names the file prints again on a later page, which the reading doesn't name, stay headers; the same words
        # in the middle of a page are left as data and listed for a person
        told = [
            [
                tablegrid.Text(elem_gaptext(run, c), span(c, '/ColSpan'), mapped(run, S(c)) == 'TH', cell_page(run, c))
                for c in cells
            ]
            for cells in grid
        ]
        again, ask = tablegrid.kept_headers(
            told, **reading, group_rows=it.get('group_rows') or (), repeat_rows=it.get('repeat_rows') or ()
        )
        cells_ = [
            [tablegrid.Cell(span(c, '/ColSpan'), span(c, '/RowSpan'), cell_empty(run, c)) for c in cells]
            for cells in grid
        ]

        groups_, repeats = it.get('group_rows') or (), it.get('repeat_rows') or ()
        try:
            plan = tablegrid.plan(cells_, group_rows=groups_, repeat_rows=repeats, **reading)
        except tablegrid.Refused as e:
            reject(run, what, str(e))
            continue
        if again:
            try:
                repeats = sorted({*repeats, *again})
                plan = tablegrid.plan(cells_, group_rows=groups_, repeat_rows=repeats, **reading)
                it = {**it, 'repeat_rows': repeats}
            except tablegrid.Refused:
                # the reading stands as it was given; a person looks at the rows
                ask, again = (sorted({*ask, *again}), [])
        leaving = plan['title'] + plan['note']
        facts = {
            r: tablecells.row_facts(rows[r], grid[r], run.bind(kids), lambda c: run.eff_pg.get(c.objgen))
            for r in leaving
        }
        try:
            tablegrid.check_leaving(
                plan,
                any(is_elem(run, k) and mapped(run, S(k)) == 'Caption' for k in kids(run, t)),
                *[[r for r in leaving if facts[r][f]] for f in ('other', 'link', 'nopage')],
            )
        except tablegrid.Refused as e:
            reject(run, what, str(e))
            continue
        # #166: the moved text's form entry must follow
        why = stm_refusal(run, [k for r in leaving for c in grid[r] for k in kids(run, c)])
        if why:
            reject(run, what, f'a title or note row stays in the table: {why}')
            continue
        page0 = cell_page(run, t)
        n = demoted = linked = unlinked = 0
        for (r, j), info in plan['cells'].items():
            c = grid[r][j]
            if info['th']:
                if mapped(run, S(c)) != 'TH':
                    c.S = pikepdf.Name('/TH')
                    n += 1
                want = pikepdf.Name('/' + info['scope'])
                if table_attr(c, '/Headers') is None and table_attr(c, '/Scope') != want:
                    set_table_attr(c, '/Scope', want)
            elif mapped(run, S(c)) == 'TH':
                c.S = pikepdf.Name('/TD')
                del_table_attr(c, '/Scope')
                demoted += 1
        for (r, j), info in plan['cells'].items():
            if not info['headers']:
                continue
            names = []
            for hr_, hj in info['headers']:
                h = grid[hr_][hj]
                if '/ID' not in h:
                    h.ID = pikepdf.String(f't{t.objgen[0]}-r{hr_}c{hj}')
                names.append(pikepdf.String(bytes(h.ID)))
            set_table_attr(grid[r][j], '/Headers', pikepdf.Array(names))
            linked += 1
        # no cell may name a header that leaves the table or is now a data cell (Headers set by the tagger, say)
        not_heads = {bytes(c.ID) for r in leaving for c in grid[r] if '/ID' in c}
        not_heads |= {
            bytes(grid[r][j].ID) for (r, j), info in plan['cells'].items() if not info['th'] and '/ID' in grid[r][j]
        }
        for r, j in plan['cells']:
            hs = table_attr(grid[r][j], '/Headers')
            if not_heads and isinstance(hs, pikepdf.Array) and any(bytes(h) in not_heads for h in hs):
                keep = [h for h in hs if bytes(h) not in not_heads]
                unlinked += 1
                if keep:
                    set_table_attr(grid[r][j], '/Headers', pikepdf.Array(keep))
                else:
                    del_table_attr(grid[r][j], '/Headers')
        ids_gone = ids_gone or any('/ID' in c for r in leaving for c in grid[r])
        relinked = relinked or bool(linked or unlinked)
        host = run.parent_of[t.objgen]

        caption = None
        if plan['title']:
            cells = [c for r in plan['title'] for c in grid[r]]
            pg = _first_page(run, cells)
            caption = _adopt(run, new_elem(run, 'Caption', t, [], pg=pg), _cell_items(run, t, cells, pg), pg)
        notes = []
        for r in plan['note']:
            _note_row_out(run, t, host, grid[r], notes)
        for r in leaving:
            table_row_out(run, t, rows[r])
        if caption is not None:
            set_kids(run, t, [caption] + kids(run, t))
        if notes:
            ks = kids(run, host)
            at = next(i for i, k in enumerate(ks) if same(k, t))
            set_kids(run, host, ks[: at + 1] + notes + ks[at + 1 :])
        if leaving:
            reindex(run)  # the next table's parent and page lookups
        ok(run, 'table: header cells marked (work order)', n)
        if demoted:
            ok(run, 'table: cells wrongly tagged as headers set back to data cells', demoted)
        if linked:
            ok(run, 'table: data cells tied to their headers by ID', linked)
        if unlinked:
            ok(run, 'table: cells no longer naming a header that left the table or became a data cell', unlinked)
        if plan['title']:
            ok(run, 'table: caption made from the title rows')  # one per table: several title rows make one Caption
        if plan['note']:
            ok(run, 'table: note row → paragraph after the table', len(plan['note']))
        if again:
            ok(run, 'table: column names printed again on a later page kept as headers', len(again))
        if ask:
            run.log.setdefault('table_rows_to_check', []).append({'obj': it['obj'], 'page': page0, 'rows': ask})
        run.log.setdefault('tables', []).append(
            {
                'obj': it['obj'],
                'page': page0,
                **reading,
                'group_rows': sorted(set(it.get('group_rows') or [])),
                'repeat_rows': sorted(set(it.get('repeat_rows') or [])),
                **({'kept_header_rows': again} if again else {}),
                **({'no_headers': True} if it.get('no_headers') is True else {}),
                'cells_to_TH': n,
                'cells_to_TD': demoted,
                'cells_with_headers': linked,
            }
        )
    if relinked or ids_gone:
        rebuild_idtree(run)
        reindex(run)


def cell_page(run: ApplyRun, c):
    return min(pages_of(run, c, run.eff_pg.get(c.objgen)) - {None}, default=None)


def fix_th_scope(run: ApplyRun):
    """veraPDF 7.5-1/2 (WCAG 1.3.1): a header cell needs a direction (Scope) unless Headers/IDs give it. Set only where
    the table says it plainly: a row of nothing but TH (a header row, at the top or repeated further down, or one cell
    spanning the width) → Column; a row whose only TH is its first cell → Row. Any other TH is listed for a person.
    A table whose body rows have no header above them is the work order's decision (tables), not this fix."""
    reindex(run)
    n, unclear = 0, []
    for t, _ in all_elems(run):
        if mapped(run, S(t)) != 'Table':
            continue
        for r in table_rows(run, t):
            cells = row_cells(run, r)
            ths = [mapped(run, S(x)) == 'TH' for x in cells]
            for j, c in enumerate(cells):
                if not ths[j] or table_attr(c, '/Scope') is not None or table_attr(c, '/Headers') is not None:
                    continue
                if all(ths):
                    scope = '/Column'
                elif j == 0 and not any(ths[1:]):
                    scope = '/Row'
                else:
                    unclear.append(cell_page(run, c))
                    continue
                set_table_attr(c, '/Scope', pikepdf.Name(scope))
                n += 1
    if n:
        ok(run, 'table: header cells given a direction (Scope)', n)
    rule_fix(run, '7.5-1', n)
    for p in sorted({p for p in unclear if p is not None}) + ([None] if None in unclear else []):
        run.log['deferred'].append(
            {
                'what': f'{unclear.count(p)} header cell(s) (TH) whose direction is unclear: give each a Scope or Headers',
                'page': p,
            }
        )
