"""apply_finish.py: what is put right in every file, whatever the work order says: the root, the title, the role map's loops, empty tags,
children that a table or a list may not hold, and lines that intake left hidden and a person wants read.
"""

import collections, os, re, tempfile, unicodedata

import pikepdf

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page: it patches pdfplumber
import pdfplumber

from lib import hiddenlines, keptscans, labeljoin, listkids, restoreline, tagnuls
from lib.apply_back import _bm_refresh_parents
from lib.apply_forms import run_spoken
from lib.apply_headings import LabelReading, fold_label, hidden_by_order, label_joins
from lib.apply_index import pt_new_key
from lib.apply_outline import fix_outline, headings_now, starts_with
from lib.apply_parts import (
    HEADING_LEVEL,
    HEADING_TYPES,
    TABLE_PARTS,
    _ids_named,
    _reference_map,
    _rm,
    alt_goes,
    containers,
    form_slot_set,
    goes_in_a_circle,
    live_types,
    stm_refusal,
)
from lib.apply_run import PG, ApplyRun, ok, reject, rule_fix
from lib.apply_tables import IN_A_TABLE, _set_parent, kept_caption, settle_tables, wrong_kids
from lib.apply_text import desc_runs, pages_of, pp
from lib.apply_tree import (
    GROUPING,
    KidSets,
    S,
    _index_without,
    all_elems,
    elem_text,
    is_elem,
    is_mcr,
    is_objr,
    is_pmcr,
    kids,
    mapped,
    mcr,
    new_elem,
    norm_ws,
    pt_set_key,
    pt_set_mcid,
    reindex,
    run_of,
    same,
    set_kids,
    skey,
    tree_set,
    without,
)
from lib.workorder_check import STANDARD_TYPES


def op_document(run: ApplyRun, spec):
    if 'title' in spec:
        run.pdf.docinfo['/Title'] = spec['title']
        with run.pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            meta['dc:title'] = spec['title']
        ok(run, 'document: title')
    if spec.get('display_doc_title', True):
        if '/ViewerPreferences' not in run.pdf.Root:
            run.pdf.Root.ViewerPreferences = pikepdf.Dictionary()
        run.pdf.Root.ViewerPreferences.DisplayDocTitle = True
        ok(run, 'document: DisplayDocTitle')
    if 'lang' in spec:
        run.pdf.Root.Lang = pikepdf.String(spec['lang'])
        ok(run, 'document: /Lang')
    if (
        spec.get('remove_empty_acroform')
        and '/AcroForm' in run.pdf.Root
        and len(run.pdf.Root.AcroForm.get('/Fields') or []) == 0
    ):
        del run.pdf.Root['/AcroForm']
        ok(run, 'document: empty AcroForm removed')


def fix_table_kids(run: ApplyRun):
    """The finished tree, after the last step that changes types: what this run left inside a table leaves it, and what came that way
    with the file is listed for a person."""
    n = len((run.log.get('table_kids') or {}).get('moved', []))
    kept_caption(run, 'table', settle_tables(run, 'check'))
    new = (run.log.get('table_kids') or {}).get('moved', [])[n:]
    if new:
        first = run.log.get('empty_tags') or {}
        fix_empty_tags(run)  # a table may have nothing left in it now
        run.log['empty_tags'] = {
            k: v if k == 'kept' else (first.get(k) or []) + v for k, v in run.log['empty_tags'].items()
        }
        if any(re.fullmatch('H[1-6]?', x['type']) for x in new):
            fix_outline(run)
    by_page = collections.defaultdict(list)
    for _table, e, t in wrong_kids(run):
        by_page[min(pages_of(run, e, run.eff_pg.get(e.objgen)) - {None}, default=None)].append(t)
    if by_page:
        run.log.setdefault('table_kids', {})['found'] = [
            {'page': p, 'types': dict(collections.Counter(ts))} for p, ts in by_page.items()
        ]
    for p, ts in sorted(by_page.items(), key=lambda x: x[0] or 0):
        run.log['deferred'].append(
            {
                'what': f'{len(ts)} tag{"" if len(ts) == 1 else "s"} directly inside a table, but not a row or a caption',
                'why': 'move each out of its table',
                **({'page': p} if p else {}),
            }
        )


def fix_list_kids(run: ApplyRun) -> None:
    """#227 (301q): a paragraph, a note or another tag directly in a list gets a list item of its own (lib/listkids.py). After every step that reads
    lists, so none takes these items for the file's. A list with an unclear part stays, and veraPDF still names it."""
    now = live_types(run)

    def role(tag):
        return now(S(tag))

    done = listkids.repair(
        all_elems(run),
        listkids.Tree(
            role, run.bind(kids), run.bind(is_elem), run.bind(new_elem), run.bind(set_kids), run.bind(_set_parent)
        ),
    )
    for tag in done.given:
        page = min(pages_of(run, tag, run.eff_pg.get(tag.objgen)) - {None}, default=None)
        rule_fix(run, '7.2-19', 1, f'{role(tag)} on {PG(run, page)}' if page else role(tag))
    for _list, count in done.changed:
        ok(run, 'list: tag that stood directly in it given a list item', count)
    drop_end_nuls(run)
    if done.left:
        pages_left = [min(pages_of(run, tag, run.eff_pg.get(tag.objgen)) - {None}, default=None) for tag in done.left]
        run.log['lists_left'] = [{'page': page} for page in pages_left]
    if done.changed:
        reindex(run)


NULS_REMOVED = "tag text: the publisher's NUL character at its end removed"


def drop_end_nuls(run: ApplyRun) -> None:
    """The NUL characters that the publisher's file has at the end of a tag's text (alt text, spoken text, title) are taken off, after the
    steps that compare such texts with the work order. An alt text that is to go at the end of the run is known by its words (alt_goes),
    so its record follows the tag; it isn't counted, since the whole text goes."""
    going = {og for og, (link, _alt, _why) in run.ALT_GOES.items() if alt_goes(run, link)}
    tags = [tag for tag, _parent in all_elems(run)]
    changed = tagnuls.clean(tag for tag in tags if tag.objgen not in going)
    tagnuls.clean(run.ALT_GOES[og][0] for og in going)
    for og in going:
        link, _alt, why = run.ALT_GOES[og]
        run.ALT_GOES[og] = (link, str(link.Alt), why)
    if changed:
        ok(run, NULS_REMOVED, changed)


def drop_late_end_nuls(run: ApplyRun) -> None:
    """The same once more after the last step that writes a tag's text: a link's name is made from what the publisher's file says of it. The alt
    texts that were to go are gone by then."""
    changed = tagnuls.clean(tag for tag, _parent in all_elems(run))
    if changed:
        ok(run, NULS_REMOVED, changed)


def op_remove_empty_containers(run: ApplyRun, _spec):
    for _ in range(3):
        for c, p in containers(run):
            if not kids(run, c):
                set_kids(run, p, without(kids(run, p), c))
                ok(run, 'order: empty container removed')


def fix_root(run: ApplyRun):
    roots = [k for k in kids(run, run.st) if is_elem(run, k) and S(k) == 'Document']
    if not roots:  # Auto-Tag output often has Part/Sect/Figure at the root
        others = [k for k in kids(run, run.st) if is_elem(run, k)]
        run.DOC = run.pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name('/StructElem'), S=pikepdf.Name('/Document'), P=run.st, K=pikepdf.Array(others)
            )
        )
        for k in others:
            tree_set(run, k, '/P', run.DOC)
        set_kids(run, run.st, [run.DOC] + [k for k in kids(run, run.st) if not is_elem(run, k)])
        ok(run, 'document: Document root created')
    else:
        run.DOC = roots[0]
        for extra_doc in roots[1:]:  # a second Document root: fold its content into the first
            why = stm_refusal(run, kids(run, extra_doc))  # #166: never half-moved: its form runs' entries must follow
            if why:
                reject(run, f'document root {extra_doc.objgen}', f'second Document root not merged: {why}')
                continue
            reindex(run)
            dpg = run.eff_pg.get(extra_doc.objgen)
            moved = []
            for k in kids(run, extra_doc):
                if isinstance(k, int):
                    moved.append(mcr(run, dpg, k))
                    pt_set_mcid(run, dpg, k, run.DOC)
                elif is_pmcr(run, k):
                    p = run.pidx[k.Pg.objgen] if '/Pg' in k else dpg
                    moved.append(mcr(run, p, int(k.MCID)))
                    pt_set_mcid(run, p, int(k.MCID), run.DOC)
                elif is_mcr(run, k):
                    moved.append(k)
                    if isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
                        form_slot_set(run, k, run.DOC)  # #166
                elif is_objr(run, k):
                    moved.append(k)
                    if '/StructParent' in k.Obj:
                        pt_set_key(run, int(k.Obj.StructParent), run.DOC)
                else:
                    if is_elem(run, k):
                        tree_set(run, k, '/P', run.DOC)
                    moved.append(k)
            set_kids(run, run.DOC, kids(run, run.DOC) + moved)
            set_kids(run, run.st, without(kids(run, run.st), extra_doc))
            ok(run, 'document: second Document root merged')
    reindex(run)


def fix_flags(run: ApplyRun):
    if '/MarkInfo' not in run.pdf.Root:
        run.pdf.Root.MarkInfo = pikepdf.Dictionary()
    if not run.pdf.Root.MarkInfo.get('/Marked', False):
        run.pdf.Root.MarkInfo.Marked = True
        ok(run, 'document: marked as tagged')
        rule_fix(run, '6.2-1', 1)
    if '/ViewerPreferences' not in run.pdf.Root:
        run.pdf.Root.ViewerPreferences = pikepdf.Dictionary()
    if not run.pdf.Root.ViewerPreferences.get('/DisplayDocTitle', False):
        run.pdf.Root.ViewerPreferences.DisplayDocTitle = True
        ok(run, 'document: DisplayDocTitle')
        rule_fix(run, '7.1-10', 1)
    if '/Metadata' in run.pdf.Root and b'pdfuaid' in run.pdf.Root.Metadata.read_bytes():
        # PDF/UA only: review.md keeps it; review.html and its counts leave it out
        run.log['deferred'].append(
            {
                'what': 'the source file already claims PDF/UA conformance',
                'why': 'not verified by this pipeline; check it with PAC before relying on it',
                'scope': 'pdfua',
            }
        )


def fix_rolemap_cycles(run: ApplyRun):
    """veraPDF 7.1-6: a RoleMap chain that loops never reaches a standard tag. The loop is cut where it closes, by
    mapping that style to P (or, for a standard tag, removing its entry), and listed for a person."""
    if '/RoleMap' not in run.st:
        return
    rm, n = _rm(run), 0
    for k in list(rm):
        seen, t = [k], rm.get(k)
        while t in rm and t not in seen:
            seen.append(t)
            t = rm[t]
        if t not in seen:
            continue
        if t in STANDARD_TYPES:
            del run.st.RoleMap['/' + t]
            rm.pop(t)
        else:
            run.st.RoleMap['/' + t] = pikepdf.Name('/P')
            rm[t] = 'P'
        n += 1
        run.log['deferred'].append(
            {
                'what': f'the role map looped ({" → ".join(seen + [t])}); {t} now maps to {"itself" if t in STANDARD_TYPES else "P"}',
                'why': 'check what these tags should be',
            }
        )
    if n:
        run.RMAP.clear()
        run.RMAP.update(_rm(run))
        ok(run, 'role map: loop cut', n)
    rule_fix(run, '7.1-6', n)


def _way(run: ApplyRun, kind: str) -> list[str]:
    """What the role map makes of a type, step by step: [the type, …, what it is in the end]. The level that this order gives a style is final."""
    way = [kind]
    while way[-1] in run.RMAP and run.RMAP[way[-1]] not in way:
        way.append(run.RMAP[way[-1]])
        if way[-2] in run.log['rolemap']:
            break
    return way


def fix_standard_remaps(run: ApplyRun):
    """veraPDF 7.1-7: a standard tag may not be remapped (a Caption mapped to P). Each element with that tag is retyped to
    what the RoleMap already made it, and the entry is removed: a screen reader hears the same thing as before. A style that led
    there through such a tag is mapped to what it was in the end. That is said of the file's own tags and styles: a decision about a
    heading (TYPE_GIVEN, log['rolemap']) is final, and a heading that this run made a paragraph stays one (MADE_TEXT). Runs before
    the first step that reads the finished headings."""
    if '/RoleMap' not in run.st:
        return
    run.RMAP.clear()
    run.RMAP.update(_rm(run))
    ways = {k: _way(run, k) for k in run.RMAP}
    todo = {k: way[-1] for k, way in ways.items() if k in STANDARD_TYPES and way[-1] in STANDARD_TYPES and way[-1] != k}
    if not todo:
        return
    through = {
        k: next(t for t in way[1:-1] if t in todo)
        for k, way in ways.items()
        if k not in STANDARD_TYPES and todo.keys() & set(way[1:-1])
    }
    cnt = collections.Counter()
    now = live_types(run)
    caption_of = collections.Counter()
    stayed = set()
    for e, par in all_elems(run):
        if S(e) in through and now(S(par)) == 'Table' and ways[S(e)][-1] not in IN_A_TABLE:
            ends = [k for k in kids(run, par) if is_elem(run, k)]
            if through[S(e)] == 'Caption' and not caption_of[par.objgen] and (same(e, ends[0]) or same(e, ends[-1])):
                e.S = pikepdf.Name('/Caption')
                caption_of[par.objgen] += 1
                stayed.add(e.objgen)  # as a tag Caption there does
            else:
                run.REMAPPED_KIDS.add(e.objgen)
            continue
        if S(e) not in todo:
            continue
        if e.objgen in run.MADE_TEXT or run.TYPE_GIVEN.get(e.objgen) == S(e):
            stayed.add(e.objgen)
            continue
        if now(S(par)) == 'Table' and todo[S(e)] not in IN_A_TABLE:  # a table has no place for the new type
            ends = [k for k in kids(run, par) if is_elem(run, k)]
            if S(e) == 'Caption' and (
                e.objgen in run.KEPT_CAPTIONS or not caption_of[par.objgen] and (same(e, ends[0]) or same(e, ends[-1]))
            ):
                caption_of[par.objgen] += 1
                stayed.add(e.objgen)
                continue  # it stands where a caption stands, so it stays one
            run.REMAPPED_KIDS.add(e.objgen)
        cnt[S(e)] += 1
        e.S = pikepdf.Name('/' + todo[S(e)])
    if caption_of:
        ok(run, "role map: a table's caption stays a caption", sum(caption_of.values()))
    for style in through:
        run.st.RoleMap['/' + style] = pikepdf.Name('/' + ways[style][-1])
        run.RMAP[style] = ways[style][-1]
    for k, t in todo.items():
        del run.st.RoleMap['/' + k]
        run.RMAP.pop(k, None)
        ok(run, f'role map: standard tag {k} was remapped to {t}; retyped', cnt[k])
        rule_fix(run, '7.1-7', cnt[k] or 1, f'{k} → {t} ({cnt[k]} tags)')
    # a Span in a tag retyped here (clans' Sub → Span,
    for sp_ in run.LANG['spans'] + run.HYR['written'] + run.SPOKEN['written'] + run.SPLITR['written']:
        if sp_.get('parent_type') in todo:
            sp_['parent_type'] = todo[sp_['parent_type']]  # sands' Caption → P): record names what verify finds
    for it_ in run.SPOKEN['items']:
        if it_.get('S') in todo:
            it_['S'] = todo[it_['S']]
    reindex(run)
    _bm_refresh_parents(run, stayed)


# no word goes on past one
PARAGRAPH_ENDS = (
    GROUPING | HEADING_TYPES | TABLE_PARTS | {'P', 'L', 'LI', 'Table', 'Caption', 'BlockQuote', 'TOC', 'TOCI'}
)


NOTABLE_EMPTY = {'Caption', 'Figure', 'Link', 'LI', 'Lbl', 'LBody', 'TOCI', 'Note', 'Reference'}


def _ends_paragraph(run: ApplyRun, full: set, n) -> bool:
    """full: the tags that hold content. An empty one can go too, so it ends nothing."""
    return mapped(run, S(n)) in PARAGRAPH_ENDS and n.objgen in full


def _edge_char(run: ApplyRun, full: set, k, pg: int | None, last: bool) -> str | None:
    """The last (or first) character of kid k: '' when it has no text, None when a paragraph ends there, '?' when that can't be told."""
    if is_objr(run, k):
        return ''
    if not is_elem(run, k):
        r = run_of(run, k, pg)
        if not r or not r[0] or run_spoken(run, r[0], r[2], k.Stm if r[1] is not None else None):
            return '?'
        cs = run.RI.chars_at(*r)  # drawn right to left, the order drawn need not be the order read
        if not cs or any(unicodedata.bidirectional(x) in ('R', 'AL') for c in cs for x in c['text']):
            return '?'
        return cs[-1 if last else 0]['text'][-1 if last else 0 :][:1] or '?'
    said = [t for t in (str(k[x]) for x in ('/ActualText', '/Alt', '/E') if x in k) if t]
    if not said and '/ActualText' in k:
        return ''  # spoken text of nothing: what it holds is not heard, a space neither
    c = said[0][-1 if last else 0] if said else ''
    for x in [] if said else kids(run, k)[:: -1 if last else 1]:
        c = _edge_char(run, full, x, run.eff_pg.get(k.objgen), last)
        if c != '':
            break
    return None if c and _ends_paragraph(run, full, k) else c


def _char_beside(run: ApplyRun, full: set, n, last: bool) -> str:
    """What stands before (last) or after the tag n in its paragraph, in the order of the tags: as _edge_char(), '' for nothing."""
    while is_elem(run, up := run.parent_of.get(n.objgen)):
        ks = kids(run, up)
        at = next((i for i, k in enumerate(ks) if same(k, n)), None)
        if at is None:
            return '?'
        for k in ks[:at][::-1] if last else ks[at + 1 :]:
            c = _edge_char(run, full, k, run.eff_pg.get(up.objgen), last)
            if c is None:
                return ''
            if c:
                return c
        if _ends_paragraph(run, full, up):
            return ''
        n = up
    return ''


def _speaks_nothing(run: ApplyRun, full: set, n) -> bool:
    """n's spoken text is nothing at all, or white space only and its paragraph's words stay apart without it."""
    t = str(n.ActualText)
    return (
        not t
        or not t.strip()
        and any(not c or c.isspace() for c in (_char_beside(run, full, n, True), _char_beside(run, full, n, False)))
    )


def _clear_entries(run: ApplyRun, res: dict, removed_ids: dict, stale: dict) -> int:
    """Clears the ParentTree's entries of removed tags. Those found stale before are recorded in res; returns how many were not."""
    cleared, idle = 0, []

    def gone(v, key, m):  # one entry: whether it names a removed tag, and its record
        nonlocal cleared
        if not (isinstance(v, pikepdf.Dictionary) and v.objgen in removed_ids):
            return False
        if any(
            w.startswith(f'ParentTree key {key} ' if m is None else f'ParentTree key {key}, MCID {m} ')
            for w in stale.get(v.objgen, ())
        ):
            res['index_entries'].append({'key': key, 'mcid': m, 'page': removed_ids[v.objgen], 'tag': S(v)})
        else:
            cleared += 1
        return True

    def find(node):
        if '/Nums' in node:
            a = node.Nums
            for j in range(1, len(a), 2):
                v, key = a[j], int(a[j - 1])
                if isinstance(v, pikepdf.Array):
                    idle.extend((v, i) for i in range(len(v)) if gone(v[i], key, i))
                elif gone(v, key, None):
                    idle.append((a, j))
        for k in node.get('/Kids') or []:
            find(k)

    find(run.st.ParentTree)
    for a, j in idle:
        a[j] = None  # only now: two keys may share one list, and each key's entry is counted
    return cleared


def fix_empty_tags(run: ApplyRun):
    """A tag is removed when it is proven empty: nothing under it holds content (marked content, an annotation), it
    carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID (an
    attribute of a tag, the class map or a structure destination); the ID index alone doesn't, and fix_index drops its entry
    after. A ParentTree entry nothing uses (_reference_map's `stale`) doesn't either: it is cleared with the tag and
    recorded. Nor does ActualText of white space only, unless it is what keeps two words of a paragraph apart (or that can't
    be told). This holds whether the source or the run emptied it, and repeats until nothing changes (removing a child can
    empty its parent). Table cells and rows are never removed one by one; a table goes only when every part of it is empty,
    and on its cells and rows any ID and any entry counts. A tag that is empty but kept is reported with what keeps it (an
    attribute, or the exact reference)."""
    reindex(run)
    full = set()  # the tags that hold content, and every tag above them
    for el, _ in all_elems(run):
        if all(is_elem(run, k) for k in kids(run, el)):
            continue
        up = el
        while is_elem(run, up) and up.objgen not in full:
            full.add(up.objgen)
            up = run.parent_of.get(up.objgen)
    refs, ids, dests, stale = _reference_map(run, {el.objgen for el, _ in all_elems(run)} - full)
    res = run.log['empty_tags'] = {
        'removed': [],
        'tables_removed': [],
        'kept': [],
        'headings': [],
        'notable': [],
        'index_entries': [],
    }
    removed_ids = {}  # each removed tag's page, by its objgen
    named = []  # _ids_named() of this pass, once, when an ID needs it

    def blockers(n):
        cell = mapped(run, S(n)) in TABLE_PARTS
        why = [
            f'carries {k} "{str(n[k]).replace(chr(0), "")}"'  # some programs end a text with a zero character
            for k in ('/Alt', '/ActualText', '/E')
            if k in n and (k != '/ActualText' or cell or not _speaks_nothing(run, full, n))
        ]
        by_id = ([f'carries /ID "{str(n.ID)}"'] if '/ID' in n else []) + [
            f'IDTree "{x.decode("latin-1")}"' for x in ids.get(n.objgen, [])
        ]
        if cell:
            return why + by_id + refs.get(n.objgen, [])
        if by_id:
            if not named:
                named.append(set(_ids_named(run)) | dests)
            own = {bytes(n.ID)} if isinstance(n.get('/ID'), pikepdf.String) else set()
            if not named[0] & own.union(ids.get(n.objgen, [])):
                by_id = []
        return why + by_id + [w for w in refs.get(n.objgen, []) if w not in stale.get(n.objgen, ())]

    def scan_subtree(n, acc, depth=0):
        """acc: {'content': bool, 'blocked': [(tag, why)]} for a whole subtree."""
        b = blockers(n)
        if b:
            acc['blocked'].append((n, b))
        if depth > 60:
            acc['content'] = True
            return acc
        for k in kids(run, n):
            if isinstance(k, int) or is_mcr(run, k) or is_objr(run, k):
                acc['content'] = True
            elif is_elem(run, k):
                scan_subtree(k, acc, depth + 1)
            else:
                acc['content'] = True
        return acc

    def count_parts(n):
        return 1 + sum(count_parts(k) for k in kids(run, n) if is_elem(run, k))

    def record(n, par):
        t = mapped(run, S(n))
        pgn = run.eff_pg.get(n.objgen)
        item = {'tag': S(n), 'type': t, 'page': pgn, 'from_flatten': n.objgen in run.FLATTENED}
        res['removed'].append(item)
        removed_ids[n.objgen] = pgn
        if t == 'Table':  # its parts go with it, and so do their entries
            todo = [k for k in kids(run, n) if is_elem(run, k)]
            while todo:
                k = todo.pop()
                removed_ids[k.objgen] = run.eff_pg.get(k.objgen)
                todo += [x for x in kids(run, k) if is_elem(run, x)]
        if re.fullmatch(r'H[1-6]?', t):
            found = None
            for e, _ in all_elems(run):
                if e.objgen == n.objgen or not re.fullmatch(r'H[1-6]?', mapped(run, S(e))):
                    continue
                if pgn in pp(run, e):
                    txt = norm_ws(elem_text(run, e))
                    if txt:
                        found = txt[:70]
                        break
            res['headings'].append({'tag': S(n), 'type': t, 'page': pgn, 'found': found})
        elif t in NOTABLE_EMPTY:
            res['notable'].append(item)

    kept_seen = {}
    changed = True
    while changed:
        changed = False
        named.clear()
        ks = KidSets(run)  # one set per parent for this pass
        was, out = all_elems(run), []  # the tags before this pass, and those it removes
        for el, par in was:
            if same(el, run.DOC) or el.objgen not in run.parent_of or not ks.has(par, el):
                continue
            t = mapped(run, S(el))
            if t in TABLE_PARTS:
                continue  # only with their whole table
            if t == 'Table':
                acc = scan_subtree(el, {'content': False, 'blocked': []})
                if acc['content']:
                    continue  # a real table: its empty cells stay
                if acc['blocked']:
                    kept_seen[el.objgen] = {
                        'tag': S(el),
                        'type': t,
                        'page': run.eff_pg.get(el.objgen),
                        'why': [
                            f'{S(n)} inside it: {w}' if not same(n, el) else w for n, ws in acc['blocked'] for w in ws
                        ][:6],
                    }
                    continue
                n = count_parts(el)
                record(el, par)
                res['tables_removed'].append({'page': run.eff_pg.get(el.objgen), 'parts': n})
                set_kids(run, par, without(kids(run, par), el))
                changed = True
                ks.drop(par, el)
                out.append(el)
                ok(run, 'structure: empty table removed (every part proven empty)')
                continue
            if kids(run, el):
                continue
            b = blockers(el)
            if b:
                kept_seen[el.objgen] = {'tag': S(el), 'type': t, 'page': run.eff_pg.get(el.objgen), 'why': b}
                continue
            record(el, par)
            set_kids(run, par, without(kids(run, par), el))
            changed = True
            ks.drop(par, el)
            out.append(el)
            ok(run, 'structure: empty tag removed (proven empty)')
        if changed:
            _index_without(run, was, out)
    res['kept'] = [v for og, v in kept_seen.items() if og not in removed_ids]
    # in the same pass: no ParentTree entry may point at a removed tag. The ones found stale are expected and recorded; any other
    # is an error. An ID-index entry is expected too: fix_index drops and records it
    cleared = _clear_entries(run, res, removed_ids, stale) if removed_ids and '/ParentTree' in run.st else 0
    if res['index_entries']:
        ok(run, 'structure: unused index entries of removed empty tags cleared', len(res['index_entries']))
    if cleared:
        run.log['failed'].append(
            {
                'op': 'fix_empty_tags',
                'error': f'{cleared} index entries pointed at tags proven unreferenced; cleared (this should not happen)',
            }
        )


def _characters_follow(run: ApplyRun, line: restoreline.Restored, pno: int) -> None:
    """The characters of a line given back get its tag and numbers in the kept reading of the page too, for the steps after this one."""
    for c in run.PL.pages[pno - 1].chars:
        mcid = line.chars.get(restoreline.spot(c))
        if mcid is not None and c.get('tag') == 'Artifact':
            c['mcid'], c['tag'], c['mcs'] = mcid, S(line.tag), None if line.form is None else skey(line.form)
    run.RI.touch(pno)


def _give_role(run: ApplyRun, line: restoreline.Restored) -> bool:
    """The heading level that a person chose for a line, where the level skips none. Such a line has a tag of its own. Returns whether it has the level."""
    row = line.rows[0]
    if all(r['role'] == 'P' for r in line.rows):
        return False
    order = [(e.objgen, HEADING_LEVEL.get(mapped(run, S(e)))) for e, _parent in all_elems(run)]
    at = next(i for i, (og, _level) in enumerate(order) if og == line.tag.objgen)
    before = next((level for _og, level in reversed(order[:at]) if level), None)
    after = next((level for _og, level in order[at + 1 :] if level), None)
    if restoreline.skips(before, HEADING_LEVEL[row['role']], after):
        row['role'], row['note'] = 'P', restoreline.SKIPS
        return False
    line.tag.S = pikepdf.Name('/' + row['role'])
    return True


class _SavedWords:
    """The characters of the PDF as it is now, read from a copy in `folder`: the language step has split marked content since run.PL was read, so a
    heading's words are no longer all found there. Words that a form draws are not looked up."""

    def __init__(self, run: ApplyRun, folder: str) -> None:
        self.run, self.path = run, os.path.join(folder, 'now.pdf')
        self.at: dict[int, dict[int, list[dict]]] = {}
        run.pdf.save(self.path)

    def _page(self, page: int) -> dict[int, list[dict]]:
        if page not in self.at:
            found = self.at[page] = collections.defaultdict(list)
            with pdfplumber.open(self.path) as pl:
                for c in pl.pages[page - 1].chars:
                    if c.get('mcid') is not None and c.get('mcs') is None and c.get('tag') != 'Artifact':
                        found[c['mcid']].append({**c, 'pg': page})
        return self.at[page]

    def of(self, el: pikepdf.Dictionary) -> list[dict]:
        """In the order they are read; none when a part of the tag is not found on its page."""
        out = []
        for page, stream, mcid in desc_runs(self.run, el, self.run.eff_pg.get(el.objgen)):
            chars = self._page(page).get(mcid) if page and stream is None else None
            if not chars:
                return []
            out += chars
        return out


def join_restored_labels(run: ApplyRun, lines: list[restoreline.Restored]) -> None:
    """The chapter labels among the lines that the rule gave back become part of the titles below them, by the same checks as the labels that had a tag
    from the start (apply_headings.join_labels). Never a line that a person decided about. Everything is checked before the first change."""
    asked = {
        line.tag.objgen: line
        for line in lines
        if len(line.rows) == 1
        and line.rows[0]['by'] == 'rule'
        and line.rows[0]['role'] == 'P'
        and not line.joined
        and labeljoin.is_label(line.rows[0]['text'])
    }
    if not asked:
        return
    reindex(run)
    type_of = live_types(run)
    levels = [(el.objgen, level) for el, level in headings_now(run)]

    def kind(el: pikepdf.Dictionary) -> str:
        return '' if goes_in_a_circle(run, S(el)) else type_of(S(el))

    with tempfile.TemporaryDirectory() as folder:
        reading = LabelReading(levels, dict(levels), {}, kind, kind, _SavedWords(run, folder).of)
        joins = label_joins(run, reading, labeljoin.RESTORED, asked)
    try:
        for join, pair in joins:
            label = run.pdf.get_object(pair.label.tag)
            run.LATE_LABELS[join.into] = set(desc_runs(run, label, run.eff_pg.get(pair.label.tag)))
            fold_label(run, join, pair, labeljoin.RESTORED)
            row = asked[pair.label.tag].rows[0]
            row['heading_join'] = {
                'into': pair.names[1],
                'level': dict(levels)[join.into],
                'reads': labeljoin.reads(pair),
            }
            starts_with(run, join.into, pair.label.text, pair.label.box[1])
    except Exception as e:
        raise hiddenlines.HalfWritten(
            f'a chapter label was joined to its title only in part ({type(e).__name__}: {e})'
        ) from e


def restore_hidden_lines(run: ApplyRun) -> None:
    """The lines that intake would have given back had it not used an earlier intake again, and those that a person chose to have read aloud. After every
    step that changes tags and before the links get their last names; the bookmarks are made again when one of the lines is a heading."""
    record = keptscans._record(run.SRC) if run.ROLE == 'intake' else None
    listed = record.get('hidden_lines') if record and keptscans._this_file(run.SRC, record) else None
    rows = restoreline.wanted(
        listed if isinstance(listed, dict) else None, run.wo.get(restoreline.KEY), run.bind(hidden_by_order)
    )
    if not rows:
        return
    run.log[restoreline.LOG] = rows
    lines = restoreline.apply_restores(run.pdf, rows, run.bind(tree_set), run.bind(pt_new_key), run.SRC)
    reindex(run)
    heading = False
    for line in lines:
        _characters_follow(run, line, line.runs[0][0])
        heading = _give_role(run, line) or heading
    if heading:
        reindex(run)
        fix_outline(run)
    join_restored_labels(run, lines)
    if lines:
        ok(run, 'hidden line read aloud again', sum(len(line.rows) for line in lines))
    for row in rows:
        if row['why'] and row['by'] == 'person':
            reject(run, f'{restoreline.KEY} {row["id"]}', restoreline.words(row['why']))
