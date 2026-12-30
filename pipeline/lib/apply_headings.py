"""apply_headings.py: headings: the role map, levels, joined lines, and the words that a rule or a person makes a heading.

op_rolemap(run, spec), op_rolemap_standard(run, …), op_retype(run, spec)    a style's level, and one tag's
op_merges(run, spec), op_join(run, spec), op_heading_groups(run, …)    lines that are one heading
join_labels(run), label_joins(run, …)    the chapter labels that go into their titles without a decision (lib/labeljoin.py)
op_unhidden_heads(run, …), op_missed_h1(run, …)    headings that no decision named
op_drop_caps(run, …)             a paragraph's large first letter in a tag of its own
settle_caption_levels(run)       captions with the level that other headings with their words have
log_joined_headings(run)         the words of each joined heading as the finished PDF has them, and where two of them touch
"""

import collections, os, re, statistics, tempfile
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, replace
from typing import Any

import pdfplumber
import pikepdf

from lib import (
    captionlevels,
    dropcaps,
    gaptext,
    headgroups,
    joinheads,
    labeljoin,
    listrule,
    markspeech,
    ruleheads,
    rulemisses,
    scripts,
    unhiddenheads,
)
from lib.apply_back import _bm_refresh_parents
from lib.apply_figures import drop_figure_speech
from lib.apply_forms import run_marks
from lib.apply_lists import flatten_refusals, is_toc_entry, toc_range_fits
from lib.apply_outline import headings_now
from lib.apply_parts import (
    HEADING_LEVEL,
    HEADING_TYPES,
    form_slot_set,
    give_type,
    goes_in_a_circle,
    moved_kids,
    order_of_style,
    point_at,
    run_owner,
    set_attr,
    stm_refusal,
    style_in_the_end,
)
from lib.apply_run import ApplyRun, guarded_step, obj, ok, reject
from lib.apply_tables import kept_caption, later_retypes, settle_tables
from lib.apply_text import GT, _same_line, ai_order, box_of, desc_runs, elem_chars, elem_gaptext, group_lines
from lib.apply_tree import (
    BLOCK_PARENTS,
    CT_SPOKEN,
    GROUPING,
    S,
    _index_add,
    _index_drop,
    _kids,
    all_elems,
    index_fresh,
    is_container,
    is_elem,
    is_mcr,
    is_objr,
    is_pmcr,
    kids,
    mapped,
    mcr,
    new_elem,
    pt_set_mcid,
    reindex,
    run_of,
    same,
    set_kids,
    skey,
    tree_set,
    without,
)
from lib.sections import excerpt
from lib.workorder_check import STANDARD_TYPES, pages_named

STD_HEADINGS = {'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'P', 'Span', 'Caption', 'Note', 'Div'}
CAPTION_KEPT = "its table or list can't be taken apart, so it stays the caption"


def setup(run: ApplyRun) -> None:
    # STANDARD_TYPES (lib/workorder_check.py): a RoleMap entry may not remap one of these, so a decision like
    # "H1 → H3" for a publisher style literally named H1 is carried out as a retype of every element with that tag.
    run.PENDING_STD = {}
    # headings that _make_text() made paragraphs: a new level for every P is not meant for them
    run.MADE_TEXT: set[tuple[int, int]] = set()
    run.JOINED: set[tuple[int, int]] = set()  # the tags that op_join folded into a heading
    # heading -> the lines that became a part of it, as they are printed and in the order they are read
    run.JOIN_LINES: dict[tuple[int, int], list[str]] = {}
    # the step runs for every book: chapter labels are joined to their titles also when the order names no join
    run.wo['join'] = run.wo.get('join') or []
    # headings that the order joins and makes text, by tag or by style: the join is refused, and the heading below
    # needs them
    run.NOT_JOINED: set[tuple[int, int]] = set()
    # 137b: tags the artifacts step took out of the tree because all their text became page furniture
    run.HIDDEN_GONE = set()
    run.SPLIT_HEADS = {}  # F4a: paragraph's objgen -> the heading tag that was separated from it (separate())
    # read before any step changes the text
    run.HG_OTHER = {
        r['obj']
        for g in run.wo.get('heading_groups') or []
        for r in g['lines']
        if not r.get('cut') and obj(run, r['obj']).objgen in run.parent_of and not _same_line(run, r)
    }
    # 212b L3: an auto-tagger makes most headings H1, and the AI moves each to its level: one it missed stays a second title. When the
    # same page holds headings with the same tag, font and size that all took one level, the missed one takes it too. A heading the AI or
    # a person decided is never changed: one they named, one whose style they set, or one whose change a person turned down.
    run.H1_WAS = (
        {e.objgen: S(e) for e, _ in all_elems(run) if mapped(run, S(e)) == 'H1'} if run.ROLE == 'intake' else {}
    )
    run.RULE_ROWS = []  # each heading a rule added or changed, for fix_rule_headings(): its log row, its tag, and the type "Not a Heading" gives it
    # #227: numbered after SRC's own tags, by which pages were asked for
    run.RESTORED_TAGS = {x for r_ in (run.PREPARED.rows if run.PREPARED else ()) for x in r_['tags']}
    # their level is the person's: no style's new level, and no rule, changes it
    run.RESTORED_OG = {tuple(map(int, x.split())) for x in run.RESTORED_TAGS}
    # tags with an object number that stays the same from result to result
    run.INPUT_TAGS = {e.objgen for e, _ in all_elems(run)} - run.RESTORED_OG


def op_rolemap(run: ApplyRun, spec):
    if '/RoleMap' not in run.st:
        run.st.RoleMap = pikepdf.Dictionary()
    RM = run.st.RoleMap
    for k, v in spec.items():
        if v not in STD_HEADINGS:
            reject(run, f'rolemap {k}', f'{v} is not an allowed target')
            continue
        if '/' + k not in RM:
            if k in STANDARD_TYPES and k != v:
                run.PENDING_STD[k] = v
                continue  # done by op_rolemap_standard, after merges
            if k in STANDARD_TYPES:
                reject(run, f'rolemap {k}', 'already this standard tag')
                continue
            n = sum(1 for e, _ in all_elems(run) if S(e) == k)
            if not n:
                reject(run, f'rolemap {k}', 'style not in RoleMap and no element carries it')
                continue
            RM['/' + k] = pikepdf.Name('/' + v)
            run.RMAP[k] = v
            ok(run, 'role map: style with no mapping mapped')  # veraPDF 7.1-5
            run.log['rolemap'][k] = {'to': v, 'how': 'RoleMap (added: the style had no mapping)', 'elements': n}
            continue
        n = sum(1 for e, _ in all_elems(run) if S(e) == k)
        if str(RM['/' + k]) != '/' + v:
            RM['/' + k] = pikepdf.Name('/' + v)
            ok(run, 'heading: RoleMap level')
        run.log['rolemap'][k] = {'to': v, 'how': 'RoleMap', 'elements': n}
    kept_caption(run, 'rolemap', settle_tables(run, 'rolemap', later_retypes(run)))
    drop_figure_speech(run, later_retypes(run))


def op_rolemap_standard(run: ApplyRun, _spec):
    """Carry out RoleMap decisions on standard tags (e.g. H1 → H3) as retypes. All targets are collected first, so
    H1 → H2 and H2 → H3 in the same work order do not chain."""
    if not run.PENDING_STD:
        return
    reindex(run)
    as_they_are = run.KEPT_AS_TEXT | run.RESTORED_OG | run.MADE_TEXT
    todo = [
        (e, run.PENDING_STD[S(e)]) for e, _ in all_elems(run) if S(e) in run.PENDING_STD and e.objgen not in as_they_are
    ]
    stays = captions_of_flattened(run)[1] if 'Caption' in run.PENDING_STD else set()
    for e, v in todo:
        if e.objgen in stays:
            reject(run, f'rolemap Caption → {v}, {e.objgen[0]} {e.objgen[1]}', CAPTION_KEPT)
    todo = [(e, v) for e, v in todo if e.objgen not in stays]
    held = {e.objgen: (e, v) for e, v in todo if e.objgen in run.NOT_JOINED and v not in HEADING_LEVEL}
    for e, v in held.values():
        reject(run, f'rolemap {S(e)} → {v}, {e.objgen[0]} {e.objgen[1]}', joinheads.SKIPS)
    todo = [(e, v) for e, v in todo if e.objgen not in held]
    cnt = collections.Counter()
    for e, v in todo:
        cnt[(S(e), v)] += 1
        give_type(run, e, v)
    for k, v in run.PENDING_STD.items():
        n = cnt.get((k, v), 0)
        run.log['rolemap'][k] = {'to': v, 'how': 'retype (standard tag)', 'elements': n}
        if n:
            ok(run, f'heading: standard tag {k} → {v} (retyped)', n)
        elif k not in {S(e) for e, _v in held.values()}:
            reject(run, f'rolemap {k}', 'no element carries this tag')
    kept_caption(run, 'rolemap', settle_tables(run, 'rolemap', later_retypes(run)))
    drop_figure_speech(run, later_retypes(run))
    reindex(run)


@guarded_step('merge')
def merge(run: ApplyRun, el, direction, allowed):
    par = run.parent_of[el.objgen]
    ks = kids(run, par)
    i = next(j for j, k in enumerate(ks) if same(k, el))
    other = (ks[i + 1] if i + 1 < len(ks) else None) if direction == 'next' else (ks[i - 1] if i > 0 else None)
    if not (is_elem(run, other) and S(other) in allowed):
        reject(run, f'merge {S(el)} {el.objgen}', f'{direction} sibling is not one of {allowed}')
        return
    why = stm_refusal(run, kids(run, el))  # #166: a form run moves only when its form's index entry can follow
    if why:
        reject(run, f'merge {S(el)} {el.objgen}', why)
        return
    fold(run, el, other, direction == 'next')
    ok(run, f'heading: merged into {direction}')


def fold(run: ApplyRun, el: pikepdf.Dictionary, other: pikepdf.Dictionary, first: bool) -> None:
    """Everything in el becomes part of other, at its start (first) or its end, and el leaves the tree. stm_refusal(kids(el)) is asked before."""
    par, opar = run.parent_of[el.objgen], run.parent_of[other.objgen]
    spg, moved = run.eff_pg[el.objgen], []
    run._kept['index'] = None
    _index_drop(run, el)
    _index_drop(run, other)  # #167: no whole walk per merged element (index_fresh below)
    for k in kids(run, el):
        if isinstance(k, int):
            moved.append(mcr(run, spg, k))
            pt_set_mcid(run, spg, k, other)
        elif is_pmcr(run, k):
            p = run.pidx[k.Pg.objgen] if '/Pg' in k else spg
            moved.append(mcr(run, p, int(k.MCID)))
            pt_set_mcid(run, p, int(k.MCID), other)
        elif is_mcr(run, k):  # form-XObject content keeps its own reference, and its form's
            moved.append(k)  #   index entry now names the element it joined (#166)
            if isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
                form_slot_set(run, k, other)
        else:
            if is_elem(run, k):
                tree_set(run, k, '/P', other)
            moved.append(k)
    set_kids(run, other, moved + kids(run, other) if first else kids(run, other) + moved)
    set_kids(run, par, without(kids(run, par), el))
    _index_add(run, other, opar)
    index_fresh(run)


def op_merges(run: ApplyRun, spec):
    for rule in spec:
        for el, par in all_elems(run):
            if S(el) == rule['style']:
                merge(run, el, rule['direction'], tuple(rule['with']))


def _types_to_come(run: ApplyRun) -> dict[tuple[int, int], str]:
    """{tag: the type that a later step gives it}, one by one."""
    out = {}
    for row in run.wo.get('retype') or []:
        out[obj(run, row['obj']).objgen] = row['type']
    for group in run.wo.get('heading_groups') or []:
        out.update({obj(run, r['obj']).objgen: group['level'] for r in group['lines'] if not r.get('cut')})
    return out


def _type_in_the_end(run: ApplyRun, el: pikepdf.Dictionary, new: dict[tuple[int, int], str]) -> str:
    """The type of a tag after every step that changes types: what the order says of the tag itself, then of its name, then what the role map leads to."""
    if el.objgen in new:
        return new[el.objgen]
    if el.objgen in run.MADE_TEXT:
        return 'P'
    pending = run.PENDING_STD.get(S(el))  # op_rolemap_standard() says for which tags it isn't meant
    if pending and el.objgen not in run.KEPT_AS_TEXT | run.RESTORED_OG:
        if pending in HEADING_LEVEL or el.objgen not in run.NOT_JOINED:
            return pending
    # what the order says is final (fix_standard_remaps)
    return S(el) if run.TYPE_GIVEN.get(el.objgen) == S(el) else style_in_the_end(run, S(el))


def _leaves_outline(run: ApplyRun, el: pikepdf.Dictionary, new: dict[tuple[int, int], str]) -> bool:
    """Whether a step after the headings makes a tag a contents entry, a note or a list item (op_toc, op_notes, op_lists): then it is no heading in the end."""
    style = new.get(el.objgen) or run.PENDING_STD.get(S(el)) or S(el)
    if style in ((run.wo.get('notes') or {}).get('styles') or []) or any(
        rule.get('first_style') == style for rule in run.wo.get('lists') or []
    ):
        return True
    spec = run.wo.get('toc')
    # op_toc refuses these
    if not spec or not toc_range_fits(run, spec) or (not spec.get('pages') and style in STANDARD_TYPES):
        return False
    return is_toc_entry(run, el, style, spec)


def _keep_its_level(run: ApplyRun, line: joinheads.Piece, was: dict[tuple[int, int], int]) -> None:
    """A line whose join was refused, and that the same order makes text, stays the heading it was: the heading below it would skip a level."""
    run.NOT_JOINED.add(line.tag)
    el = run.pdf.get_object(line.tag)
    target = style_in_the_end(run, S(el))
    if target not in HEADING_LEVEL:  # the style as a whole is text now: this one tag gets its level by name
        reject(run, f'rolemap {S(el)} → {target}, {line.tag[0]} {line.tag[1]}', joinheads.SKIPS)
        give_type(run, el, f'H{was[line.tag]}')


def _why_held(run: ApplyRun, el: pikepdf.Dictionary) -> str | None:
    """Why the words of a tag can't become part of another one, or can't take others."""
    if any(k in el for k in ('/ActualText', '/Alt', '/E')):
        return 'it has spoken text or a description of its own'
    if '/ID' in el:
        return 'other parts of the file can point at its tag'
    if any(is_objr(run, k) or is_elem(run, k) and mapped(run, S(k)) not in HEAD_KIDS for k in kids(run, el)):
        return 'it holds more than its line'
    return stm_refusal(run, kids(run, el))


def _holds_link(run: ApplyRun, el: pikepdf.Dictionary) -> bool:
    """Whether an annotation stands anywhere under a tag."""
    return any(is_objr(run, k) or is_elem(run, k) and _holds_link(run, k) for k in kids(run, el))


def _usual_size(run: ApplyRun) -> float:
    """The size of most letters of the book."""
    sizes = collections.Counter(round(c['size'], 1) for page in run.PL.pages for c in page.chars if c['text'].strip())
    return sizes.most_common(1)[0][0] if sizes else 0


def _outline_levels(
    run: ApplyRun,
    new: dict[tuple[int, int], str],
) -> tuple[list[tuple[tuple[int, int], int]], dict[tuple[int, int], int]]:
    """[(tag, its level in the end, 0 for none)] of every tag that is or becomes a heading, in reading order, and {tag: the level it has now}."""
    levels, was = [], {}
    for el, _parent in all_elems(run):
        then, now = HEADING_LEVEL.get(mapped(run, S(el)), 0), HEADING_LEVEL.get(_type_in_the_end(run, el, new), 0)
        if now and _leaves_outline(run, el, new):
            now = 0
        if then:
            was[el.objgen] = then
        if then or now:
            levels.append((el.objgen, now))
    return levels, was


def _make_text(run: ApplyRun, el: pikepdf.Dictionary, was: int, **why: Any) -> None:
    """A heading becomes a paragraph, and stays one; report.py lists it with the reason. was: the level it would have had."""
    el.S = pikepdf.Name('/P')
    run.MADE_TEXT.add(el.objgen)
    run.log.setdefault('made_text', []).append(
        {
            'obj': f'{el.objgen[0]} {el.objgen[1]}',
            'page': run.eff_pg.get(el.objgen),
            'text': excerpt(elem_gaptext(run, el)),
            'was': f'H{was}',
            **why,
        }
    )


def _heading_line(
    run: ApplyRun, el: pikepdf.Dictionary, runs: list[tuple], level: int, decided: bool
) -> unhiddenheads.Line:
    """A heading on one page, with the runs that print something and the edges of the page where it stands."""
    page = runs[0][0]
    printed = {
        (stream or 0, mcid): [c for c in run.RI.chars_at(page, stream, mcid) if c['text'].strip()]
        for _page, stream, mcid in runs
    }
    tops = [c['top'] for chars in printed.values() for c in chars]
    bands_ = unhiddenheads.bands_of(run.PL.pages[page - 1], min(tops)) if tops else frozenset()
    return unhiddenheads.Line(
        el.objgen,
        page,
        elem_gaptext(run, el),
        level,
        decided,
        frozenset(key for key, chars in printed.items() if chars),
        bands_,
    )


def op_unhidden_heads(run: ApplyRun, _spec: Any) -> None:
    """A running head that a hiding rule names and could not hide becomes ordinary text (lib/unhiddenheads.py says which). Runs after `merges`, which can
    take the book's other H1 away."""
    missed = rulemisses.inactive(run.log)
    if not missed or not unhiddenheads.is_scan(run.PL.pages, str(run.pdf.docinfo.get('/Producer', ''))):
        return
    reindex(run)
    new = _types_to_come(run)
    levels, _was = _outline_levels(run, new)
    level = dict(levels)
    named = set(run.wo.get('headings_kept') or []) | {
        row.get(k) for row in run.wo.get('join') or [] for k in ('obj', 'into')
    }
    lines = []
    for el, _parent in all_elems(run):
        runs = desc_runs(run, el, run.eff_pg.get(el.objgen)) if level.get(el.objgen) else []
        if len({page for page, _stream, _mcid in runs}) == 1:
            decided = (
                f'{el.objgen[0]} {el.objgen[1]}' in named or el.objgen in new or not run.KEPT_RUNS.isdisjoint(runs)
            )
            lines.append(_heading_line(run, el, runs, level[el.objgen], decided))
    rules = (run.wo.get('artifacts') or {}).get('text_rules') or []
    for line, number in unhiddenheads.find(
        lines, rules, missed, lambda asked: unhiddenheads.likely(asked, run.PL.pages), levels
    ):
        _make_text(run, run.pdf.get_object(line.tag), line.level, how='running_head', rule=number)
        ok(run, 'heading: a running head that its rule could not hide made ordinary text')


def _join_piece(run: ApplyRun, name: str, new: dict[tuple[int, int], str], usual: float) -> joinheads.Piece | None:
    try:
        el = obj(run, name)
    except Exception:
        return None
    parent = run.parent_of.get(el.objgen)
    if parent is None:
        return None
    pages_ = frozenset(p for p, _stream, _mcid in desc_runs(run, el, run.eff_pg.get(el.objgen)))
    box = box_of(run, el, next(iter(pages_))) if len(pages_) == 1 else None
    at = next(i for i, k in enumerate(kids(run, parent)) if same(k, el))
    lang = str(el['/Lang']) if '/Lang' in el else None
    return joinheads.Piece(
        el.objgen,
        parent.objgen,
        at,
        pages_,
        _type_in_the_end(run, el, new),
        box,
        lang,
        _why_held(run, el),
        elem_gaptext(run, el),
        _in_cells(run, el),
        _level_is_given(run, el, name, new),
        joinheads.look(elem_chars(run, el), usual),
    )


def _level_is_given(run: ApplyRun, el: pikepdf.Dictionary, name: str, new: dict[tuple[int, int], str]) -> bool:
    """Whether the work order says the level of this heading: a new one by its tag or its style, or that the one it has is right."""
    level = new.get(el.objgen) or (run.wo.get('rolemap') or {}).get(S(el)) or order_of_style(run, S(el))[1]
    return level in HEADING_LEVEL or name in (run.wo.get('headings_kept') or [])


def _in_cells(run: ApplyRun, el: pikepdf.Dictionary) -> bool:
    """Whether a table or a list holds this tag, at any depth."""
    above = run.parent_of.get(el.objgen)
    while above is not None and is_elem(run, above):
        if mapped(run, S(above)) in joinheads.CELLS:
            return True
        above = run.parent_of.get(above.objgen)
    return False


def _says_nothing(run: ApplyRun, parent: tuple[int, int], i: int) -> bool:
    """Whether a screen reader has nothing to say at this place among a tag's children."""
    k = kids(run, run.pdf.get_object(parent))[i]
    return is_elem(run, k) and _silent(run, k)


def _silent(run: ApplyRun, k: pikepdf.Dictionary) -> bool:
    """Whether a tag has nothing that a screen reader says."""
    return (
        not desc_runs(run, k, run.eff_pg.get(k.objgen))
        and not _holds_link(run, k)
        and not any(x in k for x in ('/ActualText', '/Alt'))
    )


def bookmarks_follow(run: ApplyRun, survivor: dict[tuple[int, int], tuple[int, int]]) -> None:
    """A bookmark that points at a tag which became part of another one (/SE) points at that one. survivor: {the folded tag: the one that took it}."""
    outline = run.pdf.Root.get('/Outlines')
    waiting = [outline.get('/First')] if isinstance(outline, pikepdf.Dictionary) else []
    seen = set()
    while waiting:
        item = waiting.pop()
        if not isinstance(item, pikepdf.Dictionary) or item.objgen in seen:
            continue
        seen.add(item.objgen)
        waiting += [item.get('/Next'), item.get('/First')]
        tag = item.get('/SE')
        if isinstance(tag, pikepdf.Dictionary) and tag.objgen in survivor:
            item['/SE'] = run.pdf.get_object(survivor[tag.objgen])
            ok(run, 'bookmark: points at the heading that its line was joined to')


def op_join(run: ApplyRun, spec: list[dict]) -> None:
    """A chapter's label and subtitle become part of its title (lib/joinheads.py says which can)."""
    reindex(run)
    new = _types_to_come(run)
    named = {x for row in spec for x in (row.get('obj'), row.get('into')) if isinstance(x, str)}
    usual = _usual_size(run)
    pieces = {name: piece for name in named if (piece := _join_piece(run, name, new, usual))}
    levels, was = _outline_levels(run, new)
    joins, refused = joinheads.plan(spec, pieces, run.bind(_says_nothing), levels, was)
    gone = {tag for join in joins for tag in (*join.before, *join.after)}
    for row, why in refused:
        reject(run, f'join {row.get("obj")} into {row.get("into")}', why)
        line = pieces.get(row.get('obj'))
        if (
            line
            and line.tag not in gone
            and line.tag in was
            and line.kind not in HEADING_LEVEL
            and joinheads.strands(line.tag, levels, was, gone)
        ):
            _keep_its_level(run, line, was)
    decided = set(run.wo.get('headings_kept') or []) | {
        name for name, piece in pieces.items() if new.get(piece.tag) in HEADING_LEVEL
    }
    for name, title in joinheads.second_titles(refused, pieces, levels, was, gone, decided):
        _make_text(run, run.pdf.get_object(pieces[name].tag), 1, how='title', into=excerpt(pieces[title].text))
        ok(run, 'heading: a part of the title that could not be joined to it made ordinary text')
    for join in joins:
        head = run.pdf.get_object(join.into)
        words = {tag: elem_gaptext(run, run.pdf.get_object(tag)) for tag in (*join.before, join.into, *join.after)}
        if join.before and labeljoin.is_label(words[join.before[0]]) and not _said_in_other_words(run, head):
            run.LABEL_OF[join.into] = words[join.before[0]]
        for tag, first in _fold_join(run, join):
            _remember_line(run, join.into, words[tag], first)
            run.log.setdefault('joined', []).append(
                {
                    'page': run.eff_pg.get(join.into),
                    'text': words[tag],
                    'into': words[join.into],
                    'reads': elem_gaptext(run, head),
                }
            )
            ok(run, 'heading: a label or subtitle joined to its title')
    if joins:
        bookmarks_follow(run, {tag: join.into for join in joins for tag in (*join.before, *join.after)})
    join_labels(run)


def _said_in_other_words(run: ApplyRun, head: pikepdf.Dictionary) -> bool:
    """Whether a heading has a spoken text of its own, or gets one from the work order: its bookmark takes these words as they are ("CHAPTER 3: The Harbor"),
    and no label is looked for in them. join_labels() leaves such a heading alone for the same reason (labeljoin.SPOKEN)."""
    given = {row.get('obj') for row in run.wo.get('actual_text') or [] if isinstance(row, dict)}
    return f'{head.objgen[0]} {head.objgen[1]}' in given or any(
        key in tag for tag in (head, *_tags_above(run, head)) for key in ('/ActualText', '/Alt', '/E')
    )


def _fold_join(run: ApplyRun, join: joinheads.Join) -> Iterator[tuple[tuple[int, int], bool]]:
    """Folds the lines of one join into its heading, one after the other. After each: (the line's tag, whether it stands before the title)."""
    head = run.pdf.get_object(join.into)
    for tag in (*join.before[1:], join.into, *join.after):
        run.JOIN_STARTS.add(desc_runs(run, run.pdf.get_object(tag), run.eff_pg.get(tag))[0])
    for tag, first in [(t, True) for t in reversed(join.before)] + [(t, False) for t in join.after]:
        fold(run, run.pdf.get_object(tag), head, first)
        run.JOINED.add(tag)
        yield tag, first


def _remember_line(run: ApplyRun, heading: tuple[int, int], words: str, first: bool) -> None:
    lines = run.JOIN_LINES.setdefault(heading, [])
    lines.insert(0 if first else len(lines), words)


# ------------------------------------------------------------------ chapter labels that no decision named (lib/labeljoin.py)
# a label or a title inside one of these is a part of it
NOT_FOR_LABELS = joinheads.CELLS | {'Note', 'TOC', 'TOCI', 'BibEntry', 'Index', 'Caption', 'Figure', 'Formula'}
Tag = tuple[int, int]


def hidden_by_order(run: ApplyRun, pno: int, text: str) -> bool:
    """Whether a hiding rule of the work order names this printed line on this page."""
    for rule in (run.wo.get('artifacts') or {}).get('text_rules') or []:
        if pno in pages_named(rule.get('pages') or []) and any(
            rx.fullmatch(text) for rx in gaptext.rule_patterns(rule.get('regex', '.*'))
        ):
            return True
    return False


def _tags_above(run: ApplyRun, el: pikepdf.Dictionary) -> Iterator[pikepdf.Dictionary]:
    """The tags around a tag, the nearest first, without the root of the tree: that is no tag and has no type."""
    above = run.parent_of.get(el.objgen)
    while above is not None and is_elem(run, above) and above.objgen != run.st.objgen:
        yield above
        above = run.parent_of.get(above.objgen)


def _tags_inside(run: ApplyRun, el: pikepdf.Dictionary) -> Iterator[pikepdf.Dictionary]:
    """Every tag under a tag, at any depth."""
    for k in kids(run, el):
        if is_elem(run, k):
            yield k
            yield from _tags_inside(run, k)


def _read_before_headings(
    run: ApplyRun, headings: Collection[Tag]
) -> list[tuple[pikepdf.Dictionary, pikepdf.Dictionary]]:
    """[(a tag, the heading read right after it)] of every heading that has a tag with text before it under the same parent."""
    out, siblings = [], collections.defaultdict(list)
    for el, parent in all_elems(run):
        before = siblings[parent.objgen]
        if el.objgen in headings and (last := next((k for k in reversed(before) if not _silent(run, k)), None)):
            out.append((last, el))
        before.append(el)
    return out


def _holds_type(run: ApplyRun, el: pikepdf.Dictionary, kind: str) -> bool:
    return any(is_elem(run, k) and (mapped(run, S(k)) == kind or _holds_type(run, k, kind)) for k in kids(run, el))


@dataclass(frozen=True)
class LabelReading:
    """How the tree reads at the moment: join_labels() asks before the types are changed, join_restored_labels() at the end of the run."""

    levels: list[tuple[Tag, int]]  # the book's headings in reading order, 0 for one that is none in the end
    was: dict[Tag, int]
    new: dict[Tag, str]  # the types that a later step gives
    now: Callable[[pikepdf.Dictionary], str]  # a tag's type as it is
    kind: Callable[[pikepdf.Dictionary], str]  # and in the end, '' when that can't be told
    chars: Callable[[pikepdf.Dictionary], list[dict[str, Any]]]  # the characters of a tag, in the order they are read


def _label_pair(
    run: ApplyRun, label: pikepdf.Dictionary, title: pikepdf.Dictionary, reading: LabelReading, scan: bool
) -> labeljoin.Pair:
    """The two tags with everything that speaks for or against joining them."""
    names = tuple(f'{el.objgen[0]} {el.objgen[1]}' for el in (label, title))
    chars = [[c for c in reading.chars(el) if c['text'].strip()] for el in (label, title)]
    pieces = [
        replace(
            _join_piece(run, name, reading.new, 0),
            kind=reading.kind(el),
            text=GT(run, reading.chars(el)),
            box=_box_around(own),
        )
        for name, el, own in zip(names, (label, title), chars)
    ]
    page = next(iter(sorted(pieces[1].pages)), 0)
    printed = run.PL.pages[page - 1].chars if page else []
    own = {labeljoin.spot(c) for part in chars for c in part}
    runs = {(p, stream, mcid) for p, stream, mcid in desc_runs(run, label, run.eff_pg.get(label.objgen))}
    given = run.KEPT_AS_TEXT | run.RESTORED_OG | run.MADE_TEXT | run.NOT_JOINED
    above = list(_tags_above(run, title))
    parts = [k for el in (label, title) for k in kids(run, el) if is_elem(run, k)]
    inside = [n for el in (label, title) for n in _tags_inside(run, el)]
    return labeljoin.Pair(
        page,
        *pieces,
        names,
        (S(label), S(title)),
        run.PL.pages[page - 1].vis[3] - run.PL.pages[page - 1].vis[1] if page else 0,
        type_now=reading.now(label),
        contained=any({mapped(run, S(n)), reading.kind(n)} & NOT_FOR_LABELS for n in above)
        or any(reading.kind(k) not in HEAD_KIDS for k in parts)
        or any(_leaves_outline(run, el, reading.new) for el in (label, title)),
        decided=not given.isdisjoint({label.objgen, title.objgen}) or not run.KEPT_RUNS.isdisjoint(runs),
        link=_holds_link(run, label) or _holds_type(run, label, 'Link'),
        spoken=any(k in n for n in (title, *above) for k in ('/ActualText', '/Alt', '/E')),
        hidden=hidden_by_order(run, page, pieces[0].text),
        head_running=scan and _likely_running(run, title, page, pieces[1].text, chars[1]),
        text_between=labeljoin.between(printed, *pieces, own),
        unread=not all(chars),
        circular=not all(reading.kind(n) for n in (*above, *inside)),
    )


def _box_around(chars: list[dict[str, Any]]) -> tuple[float, float, float, float] | None:
    if not chars:
        return None
    return (
        min(c['x0'] for c in chars),
        min(c['top'] for c in chars),
        max(c['x1'] for c in chars),
        max(c['bottom'] for c in chars),
    )


def _likely_running(
    run: ApplyRun, title: pikepdf.Dictionary, page: int, text: str, chars: list[dict[str, Any]]
) -> bool:
    """Whether the audit's own test calls this heading a likely running head (lib/unhiddenheads.py)."""
    own = {labeljoin.spot(c) for c in chars}
    runs = frozenset(
        (c.get('mcs') or 0, c['mcid'])
        for c in (run.PL.pages[page - 1].chars if page else [])
        if c.get('mcid') is not None and labeljoin.spot(c) in own
    )
    line = unhiddenheads.Line(title.objgen, page, text, 1, runs=runs)
    return title.objgen in unhiddenheads.likely([line], run.PL.pages)


def _label_speaks(run: ApplyRun, pair: labeljoin.Pair) -> str | None:
    """Why the label's own words speak against a pair: a tag inside it, at any depth, has a spoken text or a description, or the marks in the page's content
    give it other words than it prints. The label's own tag is held against _why_held(); lib/restorecheck.py holds the marks of the finished PDF against
    the same rule."""
    label = run.pdf.get_object(pair.label.tag)
    if any(key in n for n in _tags_inside(run, label) for key in markspeech.SAYS):
        return labeljoin.SPOKEN_LABEL
    runs = [(stream, mcid) for _page, stream, mcid in desc_runs(run, label, run.eff_pg.get(pair.label.tag))]
    said = markspeech.replaced(
        run.pages[pair.page - 1], runs, lambda one: ''.join(c['text'] for c in run.RI.chars_at(pair.page, *one))
    )
    return labeljoin.SPOKEN_LABEL if said else None


def label_joins(
    run: ApplyRun, reading: LabelReading, source: str, only: Collection[Tag] | None = None
) -> list[tuple[joinheads.Join, labeljoin.Pair]]:
    """The labels that become part of the title below them, each with its pair; the others are counted in the log. only: the tags to look at, known to be
    labels."""
    heads = {tag for tag, level in reading.levels if level}
    found = [
        (label, title)
        for label, title in _read_before_headings(run, heads)
        if (
            label.objgen in only
            if only is not None
            else reading.kind(label) == 'P' and labeljoin.is_label(GT(run, reading.chars(label)))
        )
    ]
    if not found:
        return []
    scan = unhiddenheads.is_scan(run.PL.pages, str(run.pdf.docinfo.get('/Producer', '')))
    pairs = [_label_pair(run, label, title, reading, scan) for label, title in found]
    times = collections.Counter((pair.page, labeljoin.bare(pair.label.text)) for pair in pairs)
    book = labeljoin.Book(
        run.wo,
        labeljoin.top_lines(run.PL.pages),
        lambda page: page in run.TOC_PAGES or page in run.NOTES or page >= run.INDEX_FROM,
        frozenset(key for key, n in times.items() if n > 1),
    )
    joins = []
    for pair in pairs:
        if named := labeljoin.other_title(run.wo, pair.page, pair.label.text, pair.title.text):
            why = f'{labeljoin.OTHER_TITLE}: “{pair.label.text}” on PDF {pair.page} is above “{pair.title.text}” now, not “{named}”'
            reject(run, labeljoin.KEY, why, one_tag=True)
        why = labeljoin.why_not(pair, book) or _label_speaks(run, pair)
        if not why:
            row = {'obj': pair.names[0], 'into': pair.names[1]}
            made, refused = joinheads.plan(
                [row],
                dict(zip(pair.names, (pair.label, pair.title))),
                run.bind(_says_nothing),
                reading.levels,
                reading.was,
            )
            why = refused[0][1] if refused else None
            joins += [(join, pair) for join in made]
        if why:
            labeljoin.log_refused(run.log, pair, source, why)
    return joins


def join_labels(run: ApplyRun) -> None:
    """The chapter labels that stand alone above their titles in tags of their own, once the order's joins are made. No level, no merge and no decision of the
    order is changed by it."""
    kept = run.wo.get(labeljoin.KEY) or []
    for it in kept if isinstance(kept, list) else [kept]:
        if bad := labeljoin.faulty(it):
            reject(run, labeljoin.KEY, bad)
    reindex(run)
    new = _types_to_come(run)
    levels, was = _outline_levels(run, new)
    reading = LabelReading(
        levels,
        was,
        new,
        lambda el: mapped(run, S(el)),
        lambda el: '' if goes_in_a_circle(run, S(el)) else _type_in_the_end(run, el, new),
        run.bind(elem_chars),
    )
    for join, pair in label_joins(run, reading, labeljoin.TAG):
        fold_label(run, join, pair, labeljoin.TAG)


def fold_label(run: ApplyRun, join: joinheads.Join, pair: labeljoin.Pair, source: str) -> None:
    """Carries out one of label_joins() and logs it."""
    run.LABEL_OF[join.into] = pair.label.text
    for tag, first in _fold_join(run, join):
        _remember_line(run, join.into, pair.label.text, first)
        run.log.setdefault('joined', []).append(labeljoin.joined_row(pair, source))
        ok(run, 'heading: a chapter label joined to its title automatically')
        bookmarks_follow(run, {tag: join.into})


def _own_captions(run: ApplyRun, group: pikepdf.Dictionary) -> set[tuple[int, int]]:
    return {k.objgen for k in kids(run, group) if is_elem(run, k) and mapped(run, S(k)) == 'Caption'}


def _captions_that_stay(
    run: ApplyRun, tag: pikepdf.Dictionary, apart: set[tuple[int, int]], depth: int = 0
) -> set[tuple[int, int]]:
    """The captions of a list that can't be taken apart, and of the lists and tables inside it, except those taken apart by their own name."""
    if depth > 40 or tag.objgen in apart:
        return set()
    out = _own_captions(run, tag) if mapped(run, S(tag)) in ('L', 'Table') else set()
    for k in kids(run, tag):
        if is_elem(run, k):
            out |= _captions_that_stay(run, k, apart, depth + 1)
    return out


def captions_of_flattened(run: ApplyRun) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """(the captions whose table or list this order takes apart, those that would have gone with a list that can't be): the first get their tag
    where they stand, the second stay captions."""
    spec = run.wo.get('flatten') or []
    refused = flatten_refusals(run, spec) if spec else {}
    groups = {}
    for it in spec:
        try:
            group = obj(run, it['obj'])
        except Exception:
            continue  # op_flatten reports it
        if mapped(run, S(group)) in ('L', 'Table'):
            groups[group.objgen] = group
    apart = groups.keys() - refused.keys()
    goes = {c for g in apart for c in _own_captions(run, groups[g])}
    stays = {c for g in groups.keys() & refused.keys() for c in _captions_that_stay(run, groups[g], apart)}
    return goes, stays


def op_retype(run: ApplyRun, spec):
    caption_goes, caption_stays = captions_of_flattened(run)
    for it in spec:
        if caption_stays and obj(run, it['obj']).objgen in caption_stays:
            reject(run, f'retype {it["obj"]}', CAPTION_KEPT)
            continue
        if run.IN_TABLE and obj(run, it['obj']).objgen in run.IN_TABLE:
            reject(run, f'retype {it["obj"]}', 'its text is now in a table a person approved')
            continue  # #227
        if it['type'] not in STD_HEADINGS | {'Figure'}:
            reject(run, f'retype {it["obj"]}', 'type not allowed')
            continue
        if run.NOT_JOINED and it['type'] not in HEADING_LEVEL and obj(run, it['obj']).objgen in run.NOT_JOINED:
            reject(run, f'retype {it["obj"]}', joinheads.SKIPS)
            continue
        if run.KEPT_AS_TEXT and obj(run, it['obj']).objgen in run.KEPT_AS_TEXT:
            ok(run, 'retype: not needed, a number a person kept readable is read as text')
            continue
        if set_attr(run, it, '/S', pikepdf.Name('/' + it['type'])):  # 137b: counted only when written
            run.TYPE_GIVEN[obj(run, it['obj']).objgen] = it['type']
            ok(run, f'retype → {it["type"]}')
    back = settle_tables(run, 'retype', caption_goes)
    kept_caption(run, 'retype', back)
    for _e, _why, t in back:
        run.log['applied'][f'retype → {t}'] -= 1  # set back to a caption, so not one that was written
    run.log['applied'] += collections.Counter()  # no line with a 0
    drop_figure_speech(run)


# tags that may go into a heading with its words
HEAD_KIDS = listrule.INLINE - {'Annot', 'BibEntry'} | {'Lbl', 'NonStruct'}


def separate(run: ApplyRun, o, r, level):
    """F4a: a heading and its text are one paragraph o. The heading's own parts of it (its first runs, and the tags among them, whole) go into a new heading tag
    directly before it; the paragraph keeps its number, its attributes and the rest. Returns why not, before anything is written, or None. Everything is
    looked at as it is now: the steps before may have joined, hidden or corrected something. The words are compared as they are printed, so a
    correction of a misread letter doesn't end the choice."""
    if mapped(run, S(o)) != 'P':
        return headgroups.RETAGGED
    par = run.parent_of[o.objgen]
    n = par
    while n is not None and n.objgen in run.parent_of:
        if w := headgroups.PLACES.get(mapped(run, S(n))):
            return headgroups.INSIDE_NOW.format(w)
        n = run.parent_of.get(n.objgen)
    if not is_container(run, par) and mapped(run, S(par)) not in BLOCK_PARENTS:
        return headgroups.INSIDE_NOW.format('another tag')
    n = o
    while n is not None and n.objgen in run.parent_of:
        if n.objgen in run._SP_PENDING or any(k in n for k in ('/ActualText', '/Alt', '/E')):
            return headgroups.SPOKEN
        n = run.parent_of.get(n.objgen)
    ks, epg = kids(run, o), run.eff_pg.get(o.objgen)

    def printed(k):
        x = None if is_elem(run, k) else run_of(run, k, epg)
        return [
            c
            for c in (elem_chars(run, k) if is_elem(run, k) else run.RI.chars_at(*x) if x and x[0] else [])
            if c['text'].strip()
        ]

    parts = [printed(k) for k in ks]
    at = headgroups.cut_at(parts, r['text'])
    if at is None:
        return headgroups.MOVED_ON
    head = [c for p in parts[:at] for c in p]
    if head[0]['pg'] != r['page'] or not headgroups.alike(
        {'text': r['text'], **headgroups.spot(r['text'], head, run.PL.pages[r['page'] - 1])}, r
    ):
        return headgroups.MOVED_ON
    mine, stack = ks[:at], [k for k in ks[:at] if is_elem(run, k)]
    while stack:
        e = stack.pop()
        if mapped(run, S(e)) not in HEAD_KIDS:
            return headgroups.NOT_SAFE
        stack += [k for k in kids(run, e) if is_elem(run, k)]
    if why := stm_refusal(run, mine):
        return why
    lang = o.get('/Lang')
    h = new_elem(run, level, par, mine, epg, **({'Lang': lang} if lang is not None else {}))
    at_ = next(i for i, k in enumerate(kids(run, par)) if same(k, o))
    set_kids(run, o, ks[at:])
    lk = kids(run, par)
    set_kids(run, par, lk[:at_] + [h] + lk[at_:])
    for k in mine:
        if is_elem(run, k):
            tree_set(run, k, '/P', h)
    run.TYPE_GIVEN[h.objgen] = level
    point_at(run, h, mine, epg)
    run.SPLIT_HEADS[o.objgen] = h
    _index_add(run, h, par)  # the others of the same choice read the index; the walk comes at the end
    return None


def op_heading_groups(run: ApplyRun, spec):
    """#227 (283): lines that a person made headings, many in one step (lib/headgroups.py). Only the type of each tag changes. One that is no longer
    there, that is part of a table by now, or whose words or place are not those the person saw is left as it is and listed. A heading in the same
    paragraph as its text (`cut`) gets a tag of its own first (separate())."""
    res = run.log['heading_groups'] = {'done': [], 'left': []}
    for it in spec:
        did = []
        for r in it['lines']:
            said = {k: r[k] for k in ('obj', 'page', 'text', 'by', 'on', 'cut') if r.get(k) is not None}
            o = obj(run, r['obj'])
            why = (
                headgroups.IN_TABLE
                if o.objgen in run.IN_TABLE
                else headgroups.GONE
                if o.objgen not in run.parent_of
                else headgroups.OTHER
                if r['obj'] in run.HG_OTHER
                else separate(run, o, r, it['level'])
                if r.get('cut')
                else None
            )
            if why:
                reject(run, f'heading_groups {r["obj"]}', why)
                res['left'].append({**said, 'why': why})
                continue
            if r.get('cut'):
                did.append(said)
                ok(run, 'heading: a line that a person made a heading, separated from its text')
                continue
            w = mapped(run, S(o))
            give_type(run, o, it['level'])
            did.append({**said, **({'was': w} if w in HEADING_TYPES else {})})
            ok(run, 'heading: a line that a person made a heading')
        if did:
            res['done'].append(
                {'id': it['id'], 'level': it['level'], 'lines': did, 'kept_as_text': len(it.get('left') or [])}
            )
    if run.SPLIT_HEADS:
        reindex(run)


H1_SIZE = 0.03  # a size within this share of the other's is the same size


def op_missed_h1(run: ApplyRun, _spec):
    now = [e for e, _ in all_elems(run) if mapped(run, S(e)) == 'H1' and e.objgen not in run.RESTORED_OG]
    if len(now) < 2 or not run.H1_WAS:
        return
    ai = ai_order(run)
    if not ai:
        return  # reviewed, and what the person turned down isn't known
    gave, said = ({obj(run, it['obj']).objgen for it in x.get('retype') or []} for x in (run.wo, ai))
    gave |= group_lines(run)
    said |= gave
    styles = {*(run.wo.get('rolemap') or {}), *(ai.get('rolemap') or {})}

    def look(e):
        cs = [c for c in elem_chars(run, e) if c['text'].strip()]
        return cs and (
            collections.Counter(c['fontname'].split('+')[-1] for c in cs).most_common(1)[0][0],
            statistics.median(c['size'] for c in cs),
        )

    on = collections.defaultdict(list)  # the headings the work order decided, by page
    for e, _ in all_elems(run):
        if e.objgen in gave and e.objgen in run.H1_WAS:
            on[run.eff_pg.get(e.objgen)].append(e)
    for e in now[1:]:
        pg, was = run.eff_pg.get(e.objgen), run.H1_WAS.get(e.objgen)
        if was is None or e.objgen in said or was in styles or e.objgen in run.IN_TABLE or not on.get(pg):
            continue
        a = look(e)
        like = [
            o
            for o in on[pg]
            if run.H1_WAS[o.objgen] == was
            and a
            and (b := look(o))
            and a[0] == b[0]
            and abs(a[1] - b[1]) <= H1_SIZE * a[1]
        ]
        lv = {S(o) if run.TYPE_GIVEN.get(o.objgen) == S(o) else mapped(run, S(o)) for o in like}
        if len(lv) != 1 or not re.fullmatch('H[2-6]', to := lv.pop()):
            continue
        give_type(run, e, to)
        ok(run, 'heading: second H1 given the level of the same kind of heading on its page')
        row = {
            'obj': f'{e.objgen[0]} {e.objgen[1]}',
            'page': pg,
            'text': excerpt(elem_gaptext(run, e)),
            'to': to,
            'like': excerpt(elem_gaptext(run, like[0])),
        }
        run.log.setdefault('missed_h1', []).append(row)
        run.RULE_ROWS.append({'step': 'missed_h1', 'row': row, 'el': e, 'was': 'P'})


# ------------------------------------------------------------------ a paragraph's large first letter in a tag of its own (always)
def op_drop_caps(run: ApplyRun, _spec=None):
    """#227: a paragraph's large first letter that the auto-tagger put in its own P ("T", then "his …", sometimes earlier in the
    order) joins its paragraph: its content goes to the front of the paragraph, the emptied P goes, the ParentTree follows.
    lib/dropcaps.py decides from the page and the word the two make. Tags only: no text, font or page changes. Every check comes
    before the first write; a pair a tag stands against is left as it is, and both kinds are listed for a person."""
    from lib import sideways, langcands

    reindex(run)
    res = run.log['drop_caps'] = {'moved': [], 'left': []}
    vocab = []

    def known(w):
        if langcands.in_english(w):
            return True
        if not vocab:
            # the book's own words: read once, only when asked
            vocab.append(sideways.vocabulary(gaptext.gap_text(p.chars) for p in run.PL.pages))
        return w.lower() in vocab[0]

    holders = GROUPING | {'Document', 'Div', 'BlockQuote'}  # not in a table, a list, a note or a picture

    def up(n):
        """n and the tags around it, from the inside out (the tag tree's root left out)."""
        while n is not None and n.objgen in run.parent_of:
            yield n
            n = run.parent_of[n.objgen]

    def down(n):
        """The tags inside n."""
        for k in kids(run, n):
            if is_elem(run, k):
                yield k
                yield from down(k)

    def marks(pg, chars):
        """What the marks of these characters' runs say: is any spoken, and the languages they are read in (192r F2)."""
        spoken, langs = False, set()
        for sk, m in dict.fromkeys((c.get('mcs'), c['mcid']) for c in chars):
            f = None if sk is None else next(f for _o, f in run.fowner[(pg, m)] if skey(f) == sk)
            own, lang = run_marks(run, pg, m, f)
            spoken = spoken or own
            # "en-US" is "en" (194r R2)
            langs.add(
                scripts.primary(
                    lang
                    or next(
                        (n.Lang for n in up(run_owner(run, pg, (sk, m))) if '/Lang' in n), run.pdf.Root.get('/Lang', '')
                    )
                )
            )
        return spoken, langs

    def why_left(pg, cap, par, word):
        a, b = list(up(cap)), list(up(par))
        if any(k in n for n in (*a, *b, *down(cap), *down(par)) for k in CT_SPOKEN):
            return 'a tag there has its own spoken text'
        la, lb = (next((str(n.Lang) for n in ns[1:] if '/Lang' in n), '') for ns in (a, b))
        if '/Lang' in cap or '/Lang' in par or la != lb:
            return 'a tag there has its own language'
        if '/ID' in cap:
            return "the letter's tag has an ID that other tags can point to"
        drawn = [[c for c in elem_chars(run, n) if c['text'].strip()] for n in (cap, par)]
        (sa, wa), (sb, wb) = marks(pg, drawn[0]), marks(pg, drawn[1][: len(word)])  # the letter, and the word it joins
        if sa or sb:
            return 'the text there is marked with spoken text of its own'
        if len(wa | wb) > 1:
            return 'the letter and the rest of its word are marked in different languages'
        return stm_refusal(run, kids(run, cap))

    found = []
    for pg in range(1, len(run.pages) + 1):
        chars = run.PL.pages[pg - 1].chars
        size = dropcaps.body_size(chars)
        if size is None:
            continue
        here, blocks = {id(c) for c in chars}, {}
        for r in dict.fromkeys((c.get('mcs'), c['mcid']) for c in chars if c.get('mcid') is not None):
            n = run_owner(run, pg, r)
            while n is not None and mapped(run, S(n)) in listrule.INLINE and n.objgen in run.parent_of:
                n = run.parent_of[n.objgen]
            if n is not None and n.objgen in run.parent_of and n.objgen not in blocks:
                blocks[n.objgen] = (n, mapped(run, S(n)), elem_chars(run, n))
        # not one that goes on from the page before
        starting = [b for b in blocks.values() if next((id(c) in here for c in b[2] if c['text'].strip()), False)]
        for cap, par, letter, word in dropcaps.pairs(starting, size, run.bind(GT), known):
            if all(mapped(run, S(n)) in holders for x in (cap, par) for n in list(up(x))[1:]):
                found.append((pg, cap, par, letter, word))
    for pg, cap, par, letter, word in found:
        entry = {'obj': f'{par.objgen[0]} {par.objgen[1]}', 'page': pg, 'letter': letter, 'word': word}
        why, epg = why_left(pg, cap, par, word), run.eff_pg.get(par.objgen)
        if why or epg is None:
            res['left'].append({**entry, 'why': why or 'a tag there names no page'})
            continue
        new, holder = moved_kids(run, cap, epg), run.parent_of[cap.objgen]
        for k in new:
            if is_elem(run, k):
                tree_set(run, k, '/P', par)
        set_kids(run, par, new + kids(run, par))
        point_at(run, par, new, epg)
        set_kids(run, holder, without(kids(run, holder), cap))
        res['moved'].append(entry)
        ok(run, 'large first letter joined to its paragraph (rule)')
    reindex(run)


def _captions_set_here(run: ApplyRun) -> dict[tuple[int, int], dict[str, Any]]:
    """{tag: its `retype`} of the captions whose level the pipeline set, without those that a person decided in another way."""
    decided = group_lines(run) | {
        obj(run, row['obj']).objgen for row in run.wo.get(ruleheads.KEY) or [] if row.get('obj')
    }
    return {
        tag: row
        for row in run.wo.get('retype') or []
        if captionlevels.set_here(row) and (tag := obj(run, row['obj']).objgen) not in decided
    }


def settle_caption_levels(run: ApplyRun) -> None:
    """Such a caption gets the AI's level back when its own would skip a level at the heading that is read before or after it in the finished tag tree.
    Runs before the bookmarks are made, and again after the last step that changes a tag: the steps between them add and remove headings. Both times the
    file's role map is carried out already, so the levels are those of the PDF."""
    rows = _captions_set_here(run)
    if not rows:
        return
    tree = headings_now(run)
    tags = {el.objgen: el for el, _level in tree}
    headings = [(el.objgen, level) for el, level in tree]
    given = {
        tag: HEADING_LEVEL[rows[tag][captionlevels.AI_LEVEL]]
        for tag, level in headings
        if tag in rows and level == HEADING_LEVEL[rows[tag]['type']]
    }
    back = captionlevels.taken_back(headings, given)
    said = run.log.setdefault(captionlevels.LOG, {'kept': [], 'reverted': []})
    page_of = {
        tag: next(
            (page for page, _stream, _mcid in desc_runs(run, tags[tag], run.eff_pg.get(tag))), run.eff_pg.get(tag)
        )
        for tag in given
    }
    said['kept'] = [
        {'obj': rows[tag]['obj'], 'page': page_of[tag], 'type': rows[tag]['type']} for tag in given if tag not in back
    ]
    for tag in back:
        was, now = rows[tag]['type'], rows[tag][captionlevels.AI_LEVEL]
        tags[tag].S = pikepdf.Name('/' + now)
        said['reverted'].append({'obj': rows[tag]['obj'], 'page': page_of[tag], 'was': was, 'now': now})
        run.log['applied'][f'retype → {was}'] -= 1
        ok(run, f'retype → {now}')
        for item in run.SPOKEN['items']:  # verify.py finds a tag with spoken text by its type too
            if item['obj'] == rows[tag]['obj']:
                item['S'] = now
    if not back:
        return
    run.log['applied'] += collections.Counter()  # no line with a 0
    reindex(run)
    _bm_refresh_parents(run, set(back))


def other_types(run: ApplyRun) -> list[dict[str, str]]:
    """The tags with a decision of their own (`retype`) that are in the finished tag tree with another type than the decision gave them. apply.py asks this
    last, right before it saves, so the words of the joined headings are read here too."""
    try:
        log_joined_headings(run)
    except Exception as e:
        run.log['failed'].append({'op': 'joined_headings', 'error': f'{type(e).__name__}: {e}'[:300]})
    out = []
    for row in run.wo.get('retype') or []:
        el = obj(run, row['obj'])
        if el.objgen in run.parent_of and mapped(run, S(el)) != row['type']:
            out.append({'obj': row['obj'], 'type': row['type'], 'now': mapped(run, S(el))})
    return out


# ------------------------------------------------------------------ what the joined headings say in the finished PDF
JOINED_HEADINGS = 'joined_headings'  # the log's key
Marked = tuple[int | None, int | None, int]  # (page, its form's index number (None: the page's own content), MCID)
NO_SPACE_AFTER = re.compile(r'[-\u00ad\u2010-\u2015/(\[{\u201c\u2018\u00ab\u2039]$')
NO_SPACE_BEFORE = re.compile(r'[-\u2010-\u2015/,.;:!?)\]}\u2026]')
CJK_MARKS = re.compile(r'[\u3000-\u303f\uff00-\uffef]')


@dataclass
class _Said:
    """A piece of a heading's text: one printed character, or a spoken text that is read in place of some."""

    text: str
    line_starts: bool  # a line that was joined to the heading begins here
    char: int | None = None  # the place of its first printed character among all those of the heading


def _form_number(pdf: pikepdf.Pdf, stream: int | None) -> int | None:
    """A form's index number, which stays the same when the file is saved, unlike its object number."""
    return None if stream is None else int(pdf.get_object(stream, 0).get('/StructParents', -1))


class _FinishedWords:
    """The words of tags in a saved copy of the PDF: only there does each piece of marked content that a step split or wrote have its own characters."""

    def __init__(self, run: ApplyRun, pdf: pikepdf.Pdf, book: Any) -> None:
        self.run, self.pdf, self.book = run, pdf, book
        self.page_numbers = {page.obj.objgen: n for n, page in enumerate(pdf.pages, 1)}
        self.pages: dict[int, list[dict[str, Any]]] = {}
        self.runs: dict[Marked, list[dict[str, Any]]] = {}
        self.line_starts = {
            (page, _form_number(run.pdf, stream), mcid) for page, stream, mcid in run.JOIN_STARTS if page is not None
        }

    def _chars(self, page: int) -> list[dict[str, Any]]:
        if page not in self.pages:
            self.pages[page] = [{**c, 'pg': page} for c in self.book.pages[page - 1].chars]
            for c in self.pages[page]:
                if c.get('mcid') is not None and c.get('tag') != 'Artifact' and not isinstance(c.get('mcs'), str):
                    self.runs.setdefault((page, _form_number(self.pdf, c.get('mcs')), c['mcid']), []).append(c)
        return self.pages[page]

    def _saved_tag(self, el: pikepdf.Dictionary) -> pikepdf.Dictionary:
        """The same tag in the saved copy, found by its place in the tree: its object number may be another one there."""
        steps = []
        while el.objgen != self.run.st.objgen:
            parent = self.run.parent_of[el.objgen]
            steps.append(next(i for i, k in enumerate(kids(self.run, parent)) if same(k, el)))
            el = parent
        found = self.pdf.Root.StructTreeRoot
        for i in reversed(steps):
            found = _kids(found)[i]
        return found

    def _content(
        self, tag: pikepdf.Dictionary, page: int | None, spoken: tuple | None = None
    ) -> Iterator[tuple[Marked | None, tuple | None]]:
        """(marked content, the spoken text that a tag around it gives it) in the order it is read. A spoken text without any content has None."""
        page = self.page_numbers.get(tag.Pg.objgen) if '/Pg' in tag else page
        if spoken is None and '/ActualText' in tag:
            spoken = (('tag', tag.objgen), str(tag.ActualText))
            yield None, spoken
        for k in _kids(tag):
            if isinstance(k, int):
                yield (page, None, k), spoken
            elif isinstance(k, pikepdf.Dictionary) and '/S' in k:
                yield from self._content(k, page, spoken)
            elif isinstance(k, pikepdf.Dictionary) and '/MCID' in k:
                form = k.get('/Stm')
                yield (
                    (
                        self.page_numbers.get(k.Pg.objgen) if '/Pg' in k else page,
                        int(form.get('/StructParents', -1)) if isinstance(form, pikepdf.Stream) else None,
                        int(k.MCID),
                    ),
                    spoken,
                )

    def _pieces(self, el: pikepdf.Dictionary) -> tuple[list[_Said], list[dict[str, Any]]]:
        """(the pieces of a heading's text, its printed characters), both in the order they are read. A spoken text stands once for all that it replaces."""
        said, printed, told, line_starts = [], [], set(), False
        for marked, spoken in self._content(self._saved_tag(el), self.run.eff_pg.get(el.objgen)):
            if marked is None:
                told.add(spoken[0])
                said.append(_Said(spoken[1], False))
                continue
            line_starts = line_starts or marked in self.line_starts
            if marked[0] is None:
                continue
            self._chars(marked[0])
            for c in self.runs.get(marked, ()):
                printed.append(c)
                own = c.get('spoken')
                by = spoken or (own and (('mark', marked[0], own[0]), own[1]))
                if by is None:
                    said.append(_Said(c['text'], line_starts, len(printed) - 1))
                elif by[0] not in told:
                    told.add(by[0])
                    said.append(_Said(by[1], line_starts, len(printed) - 1))
                elif spoken and said[-1].char is None and said[-1].text == spoken[1]:
                    # the first character under a tag with a spoken text
                    said[-1].char, said[-1].line_starts = len(printed) - 1, line_starts
                line_starts = False
        return [piece for piece in said if piece.text], printed

    def read(self, el: pikepdf.Dictionary) -> tuple[str, list[list[str]]]:
        """(the heading's text, exactly as its tag has it, [[word, next word]] of every two that touch there and are printed on two lines, or in two
        lines that were joined). A gap on one line is no such place: some books have no space characters at all, and every word of theirs is apart so."""
        pieces, printed = self._pieces(el)
        _printed, breaks = gaptext.breaks(printed, self._chars)
        apart = [new and not gaptext._same_line(printed[i - 1], printed[i]) for i, new in enumerate(breaks)]
        text, touch = '', []
        for piece in pieces:
            new_word = piece.line_starts or piece.char is not None and apart[piece.char]
            if text and new_word and _needs_space(text[-1], piece.text[0]):
                touch.append(len(text))
            text += piece.text
        ends = [0, *touch, len(text)]
        return text.strip(), [
            [text[ends[i - 1] : at].split()[-1], text[at : ends[i + 1]].split()[0]] for i, at in enumerate(touch, 1)
        ]


def _needs_space(before: str, after: str) -> bool:
    """Whether two characters, the end of one word and the start of the next, touch where a space belongs. Chinese and Japanese are written without."""
    return not (
        before.isspace()
        or after.isspace()
        or NO_SPACE_AFTER.match(before)
        or NO_SPACE_BEFORE.match(after)
        or any(rx.match(c) for rx in (scripts.HAN, scripts.KANA, CJK_MARKS) for c in (before, after))
    )


def log_joined_headings(run: ApplyRun) -> None:
    """One row for each heading that a label or a subtitle was joined to and that is still in the tag tree: its lines, its text as the finished PDF has it,
    spoken texts included, and the words between which that text has no space. Nothing is changed."""
    if not run.JOIN_LINES:
        return
    reindex(run)
    heads = [el for el, _parent in all_elems(run) if el.objgen in run.JOIN_LINES]
    rows: list[dict[str, Any]] = []
    if not heads:
        run.log[JOINED_HEADINGS] = rows
        return
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'now.pdf')
        run.pdf.save(path)
        with pikepdf.open(path) as pdf, pdfplumber.open(path) as book:
            words = _FinishedWords(run, pdf, book)
            for el in heads:
                text, touching = words.read(el)
                pages_ = (page for page, _stream, _mcid in desc_runs(run, el, run.eff_pg.get(el.objgen)) if page)
                rows.append(
                    {
                        'obj': f'{el.objgen[0]} {el.objgen[1]}',
                        'page': next(pages_, run.eff_pg.get(el.objgen)),
                        'lines': run.JOIN_LINES[el.objgen],
                        'text': text,
                        'touching': touching,
                    }
                )
    # only when every heading was read: without it, report.py says that the text is not known
    run.log[JOINED_HEADINGS] = rows
