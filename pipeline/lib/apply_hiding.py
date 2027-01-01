"""apply_hiding.py: the hiding step. What the work order's rules name (running heads, page numbers, decoration) is marked as an artifact, and
its tags leave the tree. The only step that edits page content on the work order's word.

    op_artifacts(run, spec)          the step; lib/apply_artifacts.py runs it again for a page picture that a person treats as text

Its helpers share one _Plan, made anew each time the step runs: what is to be hidden, by which rule, and why a line stays. A rule being
applied has a _RuleWork, and the page it is applied to a _PageWork. lib/apply_wholelines.py closes the plan line by line.
"""

import collections, functools, re, statistics
from typing import Any

import pikepdf

from lib import (
    bandlines,
    bands,
    edgelines,
    gaptext,
    glyphtext,
    headgroups,
    keeplines,
    keptscans,
    morenumbers,
    oddlines,
    pagenums,
    rulemisses,
    ruleowners,
    runheads,
    tagfix,
    topheads,
    topics,
)
from lib.apply_bands import (
    KEPT,
    LABEL_KEPT,
    MADE,
    NUM_NEAR,
    NUM_PAGES,
    SAME_DRAWING,
    SHARED_TAG,
    band_lines_of,
    band_outcomes,
    line_numbers,
    pages_text,
    rule_pages,
    stands_apart,
)
from lib.apply_figures import page_scan_figure
from lib.apply_fonts import _inherited
from lib.apply_forms import form_of, form_run_why
from lib.apply_parts import HEADING_TYPES
from lib.apply_run import PG, ApplyRun, obj, ok, reject
from lib.apply_text import GT, ai_order, box_of, desc_mcids, desc_runs, glyph_in_text_figure, group_lines, runs_by_key
from lib.apply_tree import (
    TEXT_OPS,
    S,
    _parsed,
    all_elems,
    artifact_form,
    form_runs,
    is_elem,
    kids,
    mapped,
    norm_ws,
    own_runs,
    page_forms,
    pt_arr,
    pt_form_arr,
    reindex,
    run_of,
    set_kids,
    skey,
    without,
)
from lib.apply_wholelines import _line_runs, marked_alt, whole_lines
from lib.sections import excerpt
from lib.workorder_check import pages_named


def line_place(run: ApplyRun, pno, L):
    """('top' or 'bottom', how far line L stands from that edge of the visible page)."""
    vt, vb = run.PL.pages[pno - 1].vis[1], run.PL.pages[pno - 1].vis[3]
    return ('top', L['top'] - vt) if L['top'] - vt < vb - L['top'] else ('bottom', vb - L['top'])


def line_words(run: ApplyRun, L):
    return norm_ws(GT(run, sorted(L['text_chars'], key=lambda c: c['x0'])))


def chosen_lines(run: ApplyRun, lines_of):
    """#227 (249r section 4): the lines a person keeps readable or hides again (the work order's keep_lines): [(entry, the line or None,
    whether the PDF hides it already)]. A faulty entry is refused by itself, so it never stops the hiding step."""
    items, out = run.wo.get(keeplines.KEY) or [], []
    if not isinstance(items, list):
        reject(run, keeplines.KEY, 'not a list of lines')
        return out
    for it in items:
        if bad := keeplines.faulty(it):
            reject(run, keeplines.KEY, bad)
            continue
        best = None
        for was, Ls in enumerate(lines_of(it['page']) if 1 <= it['page'] <= len(run.PL.pages) else ()):
            for L in Ls:
                rank = keeplines.rank(it, line_words(run, L), *line_place(run, it['page'], L))
                if rank is not None and (best is None or (was, rank) < best[0]):
                    best = ((was, rank), L)
        out.append((it, best and best[1], bool(best and best[0][0])))
    return out


def hidden_lines(run: ApplyRun, targets, target_rule, form_rule, lines_of):
    """#227: (the lines the hiding rules hide, those with a number near the top or bottom that stay as they are, {page: the label
    the PDF gives it}) as lib/oddlines.py compares them. Each keeps its line of the page under 'L'; a line only part of which is
    hidden is judged by that part."""
    hidden, others = [], []
    for pno in range(1, len(run.PL.pages) + 1):
        for was, Ls in enumerate(lines_of(pno)):
            for L in Ls:
                edge, at = line_place(run, pno, L)
                at_ = {'edge': edge, 'L': L}
                mine = (
                    {} if was else {k: r for k in L['keys'] if (r := target_rule.get(k, form_rule.get(k))) is not None}
                )
                if not mine:
                    if (
                        at <= oddlines.EDGE
                        and (x := bandlines.line(L['text_chars'], line_words(run, L), pno, at))['numbers']
                    ):
                        others.append({**x, **at_})
                    continue
                whole = not L['untagged'] and all(k in targets or k in form_rule for k in L['keys'])
                cs = [c for c in L['text_chars'] if whole or (pno, c.get('mcs'), c.get('mcid')) in mine]
                if any(c['text'].strip() for c in cs):
                    hidden.append(
                        {
                            **bandlines.line(cs, norm_ws(GT(run, sorted(cs, key=lambda c: c['x0']))), pno, at),
                            **at_,
                            'rule': min(mine.values()) + 1,
                        }
                    )
    return (
        hidden,
        others,
        {n: str(p.label) for n, p in enumerate(run.pdf.pages, 1)} if '/PageLabels' in run.pdf.Root else {},
    )


def form_has_free_text(x):
    """True if a Form XObject shows text outside any marked-content sequence."""
    depth = 0
    for ins in pikepdf.parse_content_stream(x):
        op = str(ins.operator)
        if op in ('BDC', 'BMC'):
            depth += 1
        elif op == 'EMC':
            depth = max(0, depth - 1)
        elif op in TEXT_OPS and depth == 0:
            return True
    return False


def _in_a_box(c, boxes: list) -> bool:
    """Whether a character lies in one of these boxes, give or take 2 points."""
    return any(
        b[0] - 2 <= c['x0'] and c['x1'] <= b[2] + 2 and b[1] - 2 <= c['top'] and c['bottom'] <= b[3] + 2 for b in boxes
    )


def untagged_rule(run: ApplyRun, rule):
    """Untagged text (in no marked-content sequence at all) that the work order says is decoration: a page notice that
    the regex fully matches, or text lying entirely inside Figures that carry alt text. Each page is all-or-nothing:
    every untagged character on it must qualify, and then every free text-showing operator on it is wrapped as an artifact."""
    label = rule.get('label', 'untagged text')
    where = rule.get('where')
    rxs = gaptext.rule_patterns(rule['regex']) if rule.get('regex') else None
    props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Layout')))
    for pno in pages_named(rule['pages']):
        U = [c for c in run.PL.pages[pno - 1].chars if c.get('mcid') is None and c.get('tag') != 'Artifact']
        if not U:
            continue
        if rxs is not None:
            if not any(r.fullmatch(x) for r in rxs for x in (norm_ws(''.join(c['text'] for c in U)), GT(run, U))):
                reject(
                    run,
                    f'untagged {PG(run, pno)}',
                    f'the untagged text on the page does not fully match the rule "{label}"',
                )
                continue
        elif where == 'in_figure':
            if 'figs' not in run.FIGPAGES:  # #167: each Figure's pages once, not every Figure measured on every page
                run.FIGPAGES['figs'] = [
                    (f, {p_ for p_, _m in desc_mcids(run, f, run.eff_pg.get(f.objgen))})
                    for f, _ in all_elems(run)
                    if mapped(run, S(f)) == 'Figure'
                ]
            boxes = [(f, box_of(run, f, pno)) for f, ps in run.FIGPAGES['figs'] if pno in ps]
            boxes = [(f, b) for f, b in boxes if b is not None]
            if not boxes:
                reject(
                    run,
                    f'untagged {PG(run, pno)}',
                    'no Figure tag on this page: the drawing and its text are untagged; a person must tag it as a Figure with alt text first',
                )
                continue
            out = [c for c in U if not _in_a_box(c, [b for _, b in boxes])]
            if out:
                reject(run, f'untagged {PG(run, pno)}', f'{len(out)} untagged characters lie outside every Figure')
                continue
            if not all(str(f.get('/Alt', '')).strip() for f, _ in boxes):
                reject(
                    run, f'untagged {PG(run, pno)}', 'a Figure on this page has no alt text to carry what its text says'
                )
                continue
        else:
            reject(run, f'untagged {PG(run, pno)}', 'rule needs "regex" or "where": "in_figure"')
            continue
        page = run.pages[pno - 1]
        xo = page.obj.get('/Resources', {}).get('/XObject') or {}
        if any(str(x.get('/Subtype')) == '/Form' and form_has_free_text(x) for x in xo.values()):
            reject(run, f'untagged {PG(run, pno)}', 'some untagged text is inside a form XObject; not changed')
            continue
        out, depth, n = [], 0, 0
        for ins in pikepdf.parse_content_stream(page):
            op = str(ins.operator)
            if op in ('BDC', 'BMC'):
                depth += 1
            elif op == 'EMC':
                depth = max(0, depth - 1)
            if op in TEXT_OPS and depth == 0:
                out.append(
                    pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC'))
                )
                out.append(ins)
                out.append(pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')))
                n += 1
            else:
                out.append(ins)
        if not n:
            continue
        page.obj.Contents = run.pdf.make_stream(pikepdf.unparse_content_stream(out))
        for c in U:
            c['tag'] = 'Artifact'
        ok(run, f'artifact: "{label}" (untagged text)', len(U))
        run.log.setdefault('untagged_artifacts', []).append({'page': pno, 'label': label, 'chars': len(U)})


HEAD_ADDED = 'running head on a page no rule covers'


class _Plan:
    """What one call of op_artifacts has worked out so far. A run is (page, stream, MCID); a rule is its index in the order's text rules."""

    spec: dict[str, Any]  # the order, with a rule for each running head this step adds
    order: dict[str, Any]  # the order as it came
    ROWS: int  # how many rules the order has: a higher index is one this step added
    # the tags
    elems: list[tuple]  # (tag, its parent, the runs it owns itself)
    by_obj: dict[tuple, tuple]  # objgen -> its entry of elems
    elems_at: dict[tuple, list]  # run -> the entries of elems that own it
    owned_now: set[tuple]  # every run that a tag owns
    # what is hidden, and what is not
    # run -> (the tag that leaves with it or None, its parent, the artifact's properties, the label)
    targets: dict[tuple, tuple]
    target_rule: dict[tuple, int]  # run -> the rule that targets it
    released: dict[tuple, Any]  # run -> the tag it is taken out of
    shared: dict[tuple | None, list]  # run (None: no rule's) -> its refusals in _take()
    why_left: dict[tuple, str]  # (rule, run) -> why a matched run stays readable
    guard: list[dict]  # log['text_rule_guard']
    guarded: set[tuple]  # runs on a line of the text, which a rule matched all the same
    before: int  # how many refusals the log had before the rules this step added
    done: list[tuple]  # the runs marked as artifacts in their streams
    # forms
    forms_done: dict[tuple, set]  # a hidden form -> the tags gone with it
    form_mcids: dict[int, set]  # page -> the runs a hidden form draws
    form_rule: dict[tuple, int]  # such a run -> the rule that hides it
    kept_forms: set  # forms that draw a line kept readable
    # the lines of the bands
    edges_: dict[int, Any]  # page -> lib/bands.py's edge_tops()
    by_cache: dict[int, dict]  # page -> runs_by_key()
    band_match: dict[int, set]  # page -> the runs any band rule matches
    hits_of: dict[tuple, set]  # (rule, page) -> the runs it matches there
    excluded_of: dict[tuple, set]  # (rule, page) -> the runs its exclusion leaves out
    lines_on: dict[int, tuple]  # page -> band_lines_of()
    numbers_on: dict[int, set]  # page -> _matched_numbers()
    book_size: list[float]  # the usual type size of the book's text, once asked for
    # what people chose, and what the lines are
    titles: dict[tuple, int]  # run of a line that stays: the rule whose title it is, or KEPT, LABEL_KEPT, MADE
    later: dict[str, dict]  # 'made': the types the work order gives tags later on
    asked: list[tuple]  # (the log's row, the runs, hidden already) of the lines a person hides again
    hide_again: set[tuple]  # the runs of those lines
    kept_by: list[tuple]  # (the entry, the line) of the lines a person keeps
    unnamed: set[tuple]  # runs of kept lines on a page no rule names
    kept_heads: set[tuple]  # those of them this step would have hidden
    added: list[tuple]  # the running heads on pages no rule covers: (the line, why)
    heading_: set[int]  # numbers of the added rules whose line was in a heading (only set when there are any)
    all_hidden: list[dict]  # every hidden line, as lib/oddlines.py compares them
    numbers: list[dict]  # _more_numbers()
    number_runs: set[tuple]  # the runs of those that are hidden
    judged: tuple[dict[int, list[dict]], dict[int, str]] | None  # _judged_lines(), once asked for
    left_whole: list[tuple]  # (rule, page, line, why, at the edge?) of the lines that _hide_whole_lines() left readable

    def __init__(self, spec):
        self.spec = spec
        self.judged = None
        self.left_whole = []


class _RuleWork:
    """One text rule while it is applied."""

    ri: int
    rule: dict[str, Any]
    rxs: list[re.Pattern]  # its pattern as written, and with every space optional
    orphans: bool  # it is for runs no tag owns
    band: str
    label: str
    matched: int  # how many lines it hid
    let: list[tuple]  # runs it matched that a person or the work order keeps
    props: Any  # the artifact's properties

    def __init__(self, ri, rule):
        self.ri = ri
        self.rule = rule


class _PageWork:
    """The page the rule is applied to."""

    pno: int
    by: dict[tuple, list]  # run -> its characters
    hit_on_page: set[tuple]  # the runs that are settled
    not_its: set[tuple]  # what the rule's exclusion leaves out

    def __init__(self, pno):
        self.pno = pno


def _list_tags(run: ApplyRun, plan: _Plan):
    """Every tag, with its parent and the runs it owns itself."""
    plan.elems = []
    stack = [(k, run.st, None) for k in kids(run, run.st)]
    while stack:
        n, par, pg = stack.pop()
        if not is_elem(run, n):
            continue
        pg = run.pidx[n.Pg.objgen] if '/Pg' in n else pg
        for k in kids(run, n):
            if is_elem(run, k):
                stack.append((k, n, pg))
        plan.elems.append((n, par, own_runs(run, n, pg)))  # (page, stream, MCID): page and form runs apart (#166)


def _take(run: ApplyRun, plan: _Plan, n, par, ms, props, label, ri=None, at=None):
    """Targets element n's one run; returns why it can't (and rejects it), or None."""
    if len(ms) != 1 or len(kids(run, n)) != 1:
        rec = reject(run, f'artifact {label} {n.objgen}', 'element is not a single marked-content run', one_tag=True)
        if at or ms:  # the page of the text it names: the tag can start on an earlier one
            rec['page'] = (at or ms[0])[0]
        plan.shared.setdefault(None if ri is None else ms[0] if at is None else at, []).append(rec)
        return SHARED_TAG
    # #166: a form run only when it can be hidden in its form
    why = form_run_why(run, ms[0]) if ms[0][1] is not None else None
    if why:
        reject(run, f'artifact {label} {n.objgen}', why, one_tag=True)
        return why
    plan.targets[ms[0]] = (n, par, props, label)
    if ri is not None:
        plan.target_rule[ms[0]] = ri
    return None


def _hide_named(run: ApplyRun, plan: _Plan, item):
    """One tag that the work order names as decoration."""
    o = obj(run, item['obj'])
    hit = plan.by_obj.get(o.objgen)
    if hit is None:
        reject(run, f'artifact {item["obj"]}', 'not in the structure tree')
        return
    # #125 (H1): never artifact inline glyph images automatically
    if S(hit[0]) == 'Figure' and not glyphtext.is_person_decision(run.SIGNED, item):
        pg_g = run.eff_pg.get(hit[0].objgen) or min((p for p, _sk, _m in hit[2] if p), default=None)
        if pg_g and glyph_in_text_figure(run, hit[0], pg_g):
            reject(
                run,
                f'artifact {item["obj"]}',
                f'tiny glyph image inside running text on {PG(run, pg_g)} (Figure {item["obj"]}) refused as decoration; left for a person',
            )
            run.log.setdefault('artifact_refused_glyph_in_text', []).append(
                {'obj': item['obj'], 'page': pg_g, 'label': item.get('label') or 'glyph'}
            )
            return
    # #227 (231b): the page's text can't stand in for it
    if run.UNREADABLE and S(hit[0]) == 'Figure' and not glyphtext.is_person_decision(run.SIGNED, item):
        pg_u = run.eff_pg.get(hit[0].objgen) or min((p for p, _sk, _m in hit[2] if p), default=None)
        if pg_u in run.UNREADABLE and page_scan_figure(run, hit[0], pg_u):
            why = keptscans.UNREADABLE_WHY[run.UNREADABLE[pg_u]]
            reject(
                run,
                f'artifact {item["obj"]}',
                f'the page scan of {PG(run, pg_u)} (Figure {item["obj"]}) refused as decoration: {why}; left for a person',
            )
            run.log.setdefault('artifact_refused_unreadable_page', []).append(
                {'obj': item['obj'], 'page': pg_u, 'why': why, 'label': item.get('label') or 'page scan'}
            )
            return
    _take(
        run,
        plan,
        *hit,
        pikepdf.Dictionary(Type=pikepdf.Name('/' + item.get('type', 'Layout'))),
        item.get('label', 'element'),
    )


# 137b Fix 1: lib/bands.py's one band area, from the visible page (CropBox)
def _reach_of(run: ApplyRun, plan: _Plan, band, top, pno):
    vt, vb = run.PL.pages[pno - 1].vis[1], run.PL.pages[pno - 1].vis[3]
    if pno not in plan.edges_:
        plan.edges_[pno] = bands.edge_tops(run.PL.pages[pno - 1].chars, vt, vb)
    return bands.reach(band, top, vt, vb, plan.edges_[pno])


def _in_band(run: ApplyRun, plan: _Plan, band, top, pno):
    return _reach_of(run, plan, band, top, pno) is not None


def _runs_by_cached(run: ApplyRun, plan: _Plan, pno):
    if pno not in plan.by_cache:
        plan.by_cache[pno] = runs_by_key(run, pno)
    return plan.by_cache[pno]


def _band_lines(run: ApplyRun, plan: _Plan, pno, by, band, top_max, skip=()):
    """Multi-run visual lines in band ('top'/'bottom') clustered by vertical overlap (survey 5: split running heads)."""
    if band not in ('top', 'bottom'):
        return []
    items = []
    for m, cs in by.items():
        if m in skip or not any(c['text'].strip() for c in cs):
            continue
        top = min(c['top'] for c in cs)
        if top >= top_max or not _in_band(run, plan, band, top, pno):
            continue
        items.append((top, min(c['x0'] for c in cs), max(c['bottom'] for c in cs), m, cs))
    items.sort(key=lambda x: (x[0], x[1]))
    clusters = []
    for top, x0, bot, m, cs in items:
        for cl in clusters:
            if min(cl['bot'], bot) - max(cl['top'], top) > 0.05:
                cl['ms'].append((x0, m))
                cl['top'] = min(cl['top'], top)
                cl['bot'] = max(cl['bot'], bot)
                cl['chars'].extend(cs)
                break
        else:
            clusters.append({'ms': [(x0, m)], 'top': top, 'bot': bot, 'chars': list(cs)})
    out = []
    for cl in clusters:
        if len(cl['ms']) < 2:
            continue
        ms_s = [m for _, m in sorted(cl['ms'], key=lambda x: x[0])]
        ordered = sorted(cl['chars'], key=lambda c: c['x0'])
        sp_j = norm_ws(' '.join(''.join(c['text'] for c in by[m]).strip() for m in ms_s))
        cat_j = norm_ws(''.join(''.join(c['text'] for c in by[m]) for m in ms_s))
        out.append({'ms': ms_s, 'chars': ordered, 'cands': (GT(run, ordered), sp_j, cat_j), 'text': sp_j})
    return out


def _rule_hits(run: ApplyRun, plan: _Plan, rule, pno, by):
    """The runs on page pno that this rule's pattern, band and top_max match (single runs and split visual lines), and those it
    would match but for its exclusion (left_out())."""
    rxs = gaptext.rule_patterns(rule.get('regex', '.*'))
    out = set()
    band, top_max = rule.get('band', 'any'), rule.get('top_max', 1e9)
    for m, cs in by.items():
        raw = ''.join(c['text'] for c in cs)
        top = min(c['top'] for c in cs)
        if (
            top < top_max
            and _in_band(run, plan, band, top, pno)
            and any(r.fullmatch(x) for r in rxs for x in (raw.strip(), norm_ws(raw), GT(run, cs)))
        ):
            out.add(m)
    for cl in _band_lines(run, plan, pno, by, band, top_max):
        if any(r.fullmatch(x) for r in rxs for x in cl['cands']):
            out.update(cl['ms'])
    kept = _left_out(run, plan, rule, pno, by, out)
    return out - kept, kept


def _left_out(run: ApplyRun, plan: _Plan, rule, pno, by, hits):
    """The runs of these that make up a line the rule's exclusion leaves out ("(?!GATEWAY TO)"), drawn as several runs: each
    run, or the runs with a space between each two, may match on its own (187c item 1). The rule's own runs are asked too: a
    head beside a chapter's name that another rule reads is hidden as before."""
    rx, out = rule.get('regex', '.*'), set()
    if '(?!' not in rx:
        return out
    for cl in _band_lines(run, plan, pno, by, rule.get('band', 'any'), rule.get('top_max', 1e9)):
        own = [m for m in cl['ms'] if m in hits]
        if own and gaptext.excluded(rx, [GT(run, sorted((c for m in own for c in by[m]), key=lambda c: c['x0']))]):
            out.update(own)
    return out


def _match_band_rules(run: ApplyRun, plan: _Plan):
    """What each rule for the top or bottom band matches, page by page."""
    for ri, rule in enumerate(plan.spec.get('text_rules', [])):
        if rule.get('band', 'any') not in ('top', 'bottom'):
            continue
        for pno in pages_named(rule['pages']):
            plan.hits_of[(ri, pno)], plan.excluded_of[(ri, pno)] = _rule_hits(
                run, plan, rule, pno, _runs_by_cached(run, plan, pno)
            )
            plan.band_match[pno] |= plan.hits_of[(ri, pno)]


def _line_blocker(run: ApplyRun, pno, m, cs, allowed):
    """A band rule may hide a run only when everything else on its line is matched too (or already decoration): a
    superscript note number on a body line near the top or bottom is matched by a page-number pattern, but the body
    text beside it is not. Returns the text of the first glyph that blocks, or None."""
    top, bot = min(c['top'] for c in cs), max(c['bottom'] for c in cs)
    for c in run.PL.pages[pno - 1].chars:  # every stream's characters, by position (#166: a line half in a form)
        key = (pno, c.get('mcs'), c.get('mcid'))
        if key == m or not c['text'].strip() or c.get('tag') == 'Artifact':
            continue
        if min(bot, c['bottom']) - max(top, c['top']) <= 0.05:
            continue  # any vertical overlap: a superscript barely touches its line
        if c.get('mcid') is None or key not in allowed:
            line = [d for d in run.PL.pages[pno - 1].chars if min(bot, d['bottom']) - max(top, d['top']) > 0.05]
            return GT(run, sorted(line, key=lambda d: d['x0']))  # the whole line (review.md shows an excerpt)
    return None


def _visible_lines(run: ApplyRun, plan: _Plan, pno):
    if pno not in plan.lines_on:
        plan.lines_on[pno] = band_lines_of(run, pno)
    return plan.lines_on[pno][0]


def _text_sizes(run: ApplyRun, plan: _Plan, pno):
    """The type size of every letter that is still read on a page once the band rules have hidden their lines."""
    ks = plan.band_match.get(pno) or ()
    return bandlines.letter_sizes(
        c
        for c in run.PL.pages[pno - 1].chars
        if c.get('tag') != 'Artifact' and (pno, c.get('mcs'), c.get('mcid')) not in ks
    )


def _body_size(run: ApplyRun, plan: _Plan, pno):
    """The usual type size of a page's text, or the book's for a page that holds nothing but the line (188r C2)."""
    sizes = _text_sizes(run, plan, pno)
    if sizes:
        return statistics.median(sizes)
    if not plan.book_size:
        plan.book_size.append(
            statistics.median([s for q in range(1, len(run.PL.pages) + 1) for s in _text_sizes(run, plan, q)] or [0])
        )
    return plan.book_size[0]


def _section_titles(run: ApplyRun, plan: _Plan):
    """#227 (187c item 2): {run: the rule that names it} for each whole line a band rule matches that is set as the section's
    title is, far larger than the rule's other lines and than the text (bandlines.outsized()). The title has the running
    head's words and place, so the pattern takes it too. A line that is an ordinary one for another rule is no title, nor is
    one of several such lines page after page: a part's larger running heads (192r F1, bandlines.in_a_row())."""
    found, usual_ = {}, set()
    for ri, rule in enumerate(plan.spec.get('text_rules', [])):
        if rule.get('band', 'any') not in ('top', 'bottom') or rule.get('orphans'):
            continue  # what no tag owns is never read
        sizes, texts = {}, {}
        for pno in pages_named(rule['pages']):
            if not plan.hits_of[(ri, pno)]:
                continue
            for L in _visible_lines(run, plan, pno):
                ks = tuple(L['keys'])
                if L['untagged'] or not ks or not plan.band_match[pno].issuperset(ks):
                    continue
                own = bandlines.letter_sizes(
                    c for c in L['chars'] if (pno, c.get('mcs'), c.get('mcid')) in plan.hits_of[(ri, pno)]
                )
                if len(own) >= bandlines.TITLE_LETTERS:
                    sizes[ks] = statistics.median(own)
                    # the whole line's: its number may be a run of its own
                    texts[ks] = GT(run, sorted(L['text_chars'], key=lambda c: c['x0']))
        big = bandlines.outsized(sizes, lambda ks: _body_size(run, plan, ks[0][0]))
        big -= bandlines.in_a_row({ks: (ks[0][0], sizes[ks], texts[ks]) for ks in big})
        for ks in big:
            found.setdefault(ks, ri)
        if len(sizes) > 1:
            usual_ |= sizes.keys() - big
    return {k: ri for ks, ri in found.items() if ks not in usual_ for k in ks}


def _lines_of(run: ApplyRun, plan: _Plan, pno):
    _visible_lines(run, plan, pno)
    return plan.lines_on[pno]


def _tags_of(run: ApplyRun, plan: _Plan, ks):
    """The tags that hold these runs, and every tag above them."""
    out = {}
    for n in (e[0] for k in ks for e in plan.elems_at.get(k, ())):
        while n is not None and is_elem(run, n) and n.objgen != run.st.objgen and n.objgen not in out:
            out[n.objgen] = n
            n = (plan.by_obj.get(n.objgen) or (None, None))[1]
    return list(out.values())


def _type_after(run: ApplyRun, plan: _Plan, n):
    """The tag's type once the work order's own decisions are made."""
    if 'made' not in plan.later:
        plan.later['made'] = {
            str(it.get('obj')): it.get('type') for it in run.wo.get('retype') or [] if isinstance(it, dict)
        } | {o: lv for o, (lv, _) in headgroups.retypes(run.wo).items()}
    return (
        plan.later['made'].get(f'{n.objgen[0]} {n.objgen[1]}')
        or (run.wo.get('rolemap') or {}).get(S(n))
        or mapped(run, S(n))
    )


def _heading_after(run: ApplyRun, plan: _Plan, ks):
    """as_text() wins over the work order's type."""
    return any(
        tag.objgen not in run.KEPT_AS_TEXT and _type_after(run, plan, tag) in HEADING_TYPES
        for tag in _tags_of(run, plan, ks)
    )


def _as_text(run: ApplyRun, plan: _Plan, ks):
    """A number a person kept is no heading, whatever the tagger or the work order makes of it: its own heading tag becomes a paragraph."""
    for n in _tags_of(run, plan, ks):
        if set(desc_runs(run, n, run.eff_pg.get(n.objgen))) <= set(ks):
            if _type_after(run, plan, n) in HEADING_TYPES:
                n.S = pikepdf.Name('/P')
                ok(run, 'kept line: a number, read as text')
            run.KEPT_AS_TEXT.add(n.objgen)


def _lines_chosen(run: ApplyRun, plan: _Plan):
    """The lines a person keeps readable or hides again (chosen_lines()): the first are taken out of what the rules may hide."""
    for it, L, was in chosen_lines(run, functools.partial(_lines_of, run, plan)):
        ks = L['keys'] if L else []
        row = {k: v for k, v in it.items() if k in keeplines.FIELDS}
        run.log.setdefault('lines_kept', []).append(row)
        row['found'] = bool(ks)
        if it.get('choice') == 'hide':
            plan.hide_again.update(ks)
            plan.asked.append((row, ks, was))
            continue
        if was or not ks or any(k in plan.targets for k in ks):
            row['found'] = False
            run.log['deferred'].append(
                {
                    'what': f'{PG(run, it["page"])}: line chosen to be read by screen readers not found',
                    'pages': [it['page']],
                    'why': f'"{excerpt(it["text"])}" '
                    + (
                        'is marked as decoration in this PDF already. Tag it by hand if it belongs to the text'
                        if was
                        else 'is marked as decoration by a decision of its own. Change that decision if the line belongs to the text'
                        if ks
                        else 'stands nowhere on this page. Check that the text of the page is read aloud'
                    ),
                }
            )
            continue
        plan.titles.update(dict.fromkeys(ks, KEPT))
        plan.kept_by.append((it, L))
        run.KEPT_RUNS.update(ks)
        if keeplines.number_only(it['text']):
            _as_text(run, plan, ks)
        row['as'] = 'heading' if _heading_after(run, plan, ks) else 'text'


def _judged_lines(run: ApplyRun, plan: _Plan) -> tuple[dict[int, list[dict]], dict[int, str]]:
    """({page: the lines at its top and bottom}, what lib/topheads.py says of them, by id()). Read once, and only when a line needs it."""
    if plan.judged is None:
        rows = {
            pno: edgelines.page_lines(p.chars, pno, p.vis, lambda sk, m: ()) + edgelines.hidden(p.chars, pno, p.vis)
            for pno, p in enumerate(run.PL.pages, 1)
        }
        plan.judged = rows, topheads.judge([x for xs in rows.values() for x in xs])
    return plan.judged


def _made_headings(run: ApplyRun, plan: _Plan):
    """#227 (320): {run: MADE} for the lines a hiding rule matches in a tag that the work order makes a heading: the heading keeps its text.
    A line that is a running head or a page number (lib/topheads.py) is hidden all the same."""
    matched, out = collections.defaultdict(set), {}
    for (_ri, pno), ks in plan.hits_of.items():
        if not plan.spec['text_rules'][_ri].get('orphans'):
            matched[pno] |= ks
    heads = [
        (ms, {r[0] for r in ms})
        for n, _par, _own in plan.elems
        if _type_after(run, plan, n) in HEADING_TYPES
        # the tagger's own heading: only when the order names it (another level)
        and (mapped(run, S(n)) not in HEADING_TYPES or f'{n.objgen[0]} {n.objgen[1]}' in plan.later['made'])
        # its words may stand in a tag inside it, such as a Span or a Link
        and (ms := desc_runs(run, n, run.eff_pg.get(n.objgen)))
        and not any(r in plan.targets or r in plan.titles or r in plan.hide_again for r in ms)
    ]
    on = {p for _ms, ps in heads for p in ps}
    for rule in plan.spec.get('text_rules', []) if on else ():
        if rule.get('band', 'any') in ('top', 'bottom') or rule.get('orphans'):
            continue  # the first kind is in hits_of
        for pno in on.intersection(pages_named(rule['pages'])):
            matched[pno] |= _rule_hits(run, plan, rule, pno, _runs_by_cached(run, plan, pno))[0]
    heads = [ms for ms, _ps in heads if any(r in matched[r[0]] for r in ms)]
    if not heads:
        return out
    rows, told = _judged_lines(run, plan)
    for r in (r for ms in heads for r in ms):
        tops = [c['top'] for c in _runs_by_cached(run, plan, r[0]).get(r, ()) if c['text'].strip()]
        if topheads.of_tag(tops, rows[r[0]], told) not in ('running_head', 'page_number'):
            out[r] = MADE
    return out


def _kept_drawing(plan: _Plan, r):
    """This run is of a drawing that a line kept readable on another page is part of: why it is read here too, or None."""
    return SAME_DRAWING if r[1] is not None and r[1] in plan.kept_forms else None


def _with_drawing(run: ApplyRun, plan: _Plan, ri, ms_, text):
    """Runs of such a drawing on another page: they stay read, for the report under their rule, and nothing is left for a person."""
    run.log.setdefault('drawing_lines', []).append({'rule': ri + 1, 'page': ms_[0][0], 'text': norm_ws(text)})
    _leave(plan, ri, ms_, SAME_DRAWING)


def _missing_heads(run: ApplyRun, plan: _Plan, also=()):
    """#227 (224b H-1): the same running heads on pages no rule covers, as bandlines.more_heads() finds them among the top lines
    that are still read: [(the line, with its runs, why)]. What the AI or a person decided stands: a line that a rule's
    exclusion, or a rule the person took away, leaves out isn't asked, nor is one the work order makes a heading. also: runs of
    lines a person keeps readable, asked as if nobody had (every_line())."""
    rules, ai = plan.spec.get('text_rules', []), ai_order(run)
    hidden, seen = [], []

    def read(L, pno):
        """The line as lib/bandlines.py compares it, or None: below the top band, or too few letters."""
        text = (
            GT(run, sorted(L['text_chars'], key=lambda c: c['x0'])) if _in_band(run, plan, 'top', L['top'], pno) else ''
        )
        return (
            bandlines.line(L['text_chars'], text, pno, L['top'] - run.PL.pages[pno - 1].vis[1])
            if sum(c.isalpha() for c in text) >= bandlines.TITLE_LETTERS
            else None
        )

    for pno in range(1, len(run.PL.pages) + 1):
        _visible_lines(run, plan, pno)
        hidden += [{**x, 'already': True} for L in plan.lines_on[pno][1] if (x := read(L, pno))]
    if not also:
        run.HEADS_AT.extend(x['at'] for x in hidden)
    if not ai or not any(r.get('band') == 'top' for r in rules):
        return []  # not ai: reviewed, and the rules the person took away aren't known
    gone = (
        [
            (r, gaptext.rule_patterns(r['regex']))
            for r in (ai.get('artifacts') or {}).get('text_rules') or []
            if r.get('regex')
        ]
        if run.wo.get('reviewed_by')
        else []
    )
    said = gone + [(r, gaptext.rule_patterns(r.get('regex', '.*'))) for r in rules if not r.get('orphans')]
    text_types = HEADING_TYPES | {'Caption'}
    made = {
        obj(run, it['obj']).objgen for o in (run.wo, ai) for it in o.get('retype') or [] if it['type'] in text_types
    } | group_lines(run)
    styles = {s for o in (run.wo, ai) for s, to in (o.get('rolemap') or {}).items() if to in text_types}
    left = collections.defaultdict(set)  # page -> the runs a rule's exclusion leaves out
    for (_ri, p), ks in plan.excluded_of.items():
        left[p] |= ks

    def heading(k):
        for e_ in plan.elems_at.get(k, ()):
            while e_ is not None:
                if e_[0].objgen in made or S(e_[0]) in styles:
                    return True
                e_ = plan.by_obj.get(e_[1].objgen)  # its parent; the tag tree's root has none
        return False

    for pno in range(1, len(run.PL.pages) + 1):
        lines, here = _visible_lines(run, plan, pno), None
        for i, L in enumerate(lines):
            ks = L['keys']
            if not _in_band(run, plan, 'top', L['top'], pno):
                break
            if not ks or L['untagged'] or ks[0] in plan.titles and ks[0] not in also or not (x := read(L, pno)):
                continue
            x.update(under=len(lines) - i - 1, keys=ks)
            if plan.band_match[pno].issuperset(ks):
                hidden.append(x)
                if not also:
                    run.HEADS_AT.append(x['at'])
                continue
            if here is None:
                here = [
                    (r.get('regex', '.*'), rxs)
                    for r, rxs in said
                    if pno in pages_named(r['pages']) and (r.get('band') or 'any') != 'bottom'
                ]
            if (
                not all(k in plan.owned_now and k not in plan.targets for k in ks)
                or any(heading(k) for k in ks)
                or not left[pno].isdisjoint(ks)
            ):
                continue
            if any(
                gaptext.excluded(rx, [x['text']])
                or any(p.fullmatch(t) for p in rxs for t in (x['text'], re.sub(r'\s+', '', x['text'])))
                for rx, rxs in here
            ):
                continue
            seen.append(x)
    return bandlines.more_heads(seen, hidden, functools.partial(_body_size, run, plan))


def _add_missing_heads(run: ApplyRun, plan: _Plan):
    """The running heads on pages no rule covers, each with a rule of its own after the work order's."""
    # each is hidden as a rule for its one line would hide it, with every check a rule has
    plan.order, plan.added = (plan.spec, _missing_heads(run, plan))
    if not run.MORE_HEADS:
        plan.added = []
    plan.ROWS = len(plan.order.get('text_rules', []))

    # kept on a page no rule names
    plan.unnamed = {
        key for it, line in plan.kept_by if not _rules_naming(plan, it['page'], line) for key in line['keys']
    }
    plan.kept_heads = set()  # which of them this step would have hidden
    if plan.unnamed and run.MORE_HEADS:
        plan.kept_heads = {
            key for head, _why in _missing_heads(run, plan, plan.unnamed) for key in head['keys']
        } & plan.unnamed
    if plan.added:
        plan.spec = {
            **plan.order,
            'text_rules': plan.order['text_rules']
            + [
                {
                    'label': HEAD_ADDED,
                    'regex': r'\s*'.join(re.escape(c) for c in x['text'] if not c.isspace()),
                    'pages': [x['page']] * 2,
                    'band': 'top',
                    'type': 'Pagination',
                    'subtype': 'Header',
                }
                for x, _why in plan.added
            ],
        }
        for ri, (x, _why) in enumerate(plan.added, plan.ROWS):
            at = (ri, x['page'])
            plan.hits_of[at], plan.excluded_of[at] = _rule_hits(
                run, plan, plan.spec['text_rules'][ri], x['page'], _runs_by_cached(run, plan, x['page'])
            )
            plan.band_match[x['page']] |= plan.hits_of[at]


def _rules_naming(plan: _Plan, page, line):
    """The numbers of the rules that match any of the line on its own page."""
    return [i for i in range(1, plan.ROWS + 1) if not plan.hits_of.get((i - 1, page), set()).isdisjoint(line['keys'])]


def _matched_numbers(run: ApplyRun, plan: _Plan, pno):
    """The numbers any band rule matched on a page, raised ones aside, whatever else stands on their lines."""
    if pno not in plan.numbers_on:
        ks = plan.band_match.get(pno) or set()
        # a page past either end has none
        lines = [L for L in _visible_lines(run, plan, pno) if ks & set(L['keys'])] if ks else []
        plan.numbers_on[pno] = {
            v for L in lines for v, runs, raised in line_numbers(pno, L) if runs <= ks and not raised
        }
    return plan.numbers_on[pno]


def _furniture_line(run: ApplyRun, plan: _Plan, pno, m, band):
    """#227 (172r): run m's line is a running head or page number although its tag also holds text that can't be hidden
    with it: it stands apart from the text, or a number on it goes on the page numbers matched on pages nearby. Such a line
    stays counted; any other is a body line with a note number on it, and so is a line apart from the text when the run is
    a raised number (a last line with a note number, above a wide space), or when the run is a number and none on the line
    goes on the numbers matched nearby (177r: "TABLE 8", a row of totals)."""
    L = next((x for x in _visible_lines(run, plan, pno) if m in x['keys']), None)
    if L is None:
        return True
    nums = line_numbers(pno, L)
    level = {v for v, _runs, raised in nums if not raised}
    near = [
        ns for q in range(pno - NUM_NEAR, pno + NUM_NEAR + 1) if q != pno and (ns := _matched_numbers(run, plan, q))
    ]
    if sum(bool(level & ns) for ns in near) >= NUM_PAGES:
        return True
    if len(near) >= NUM_PAGES and runheads.value(
        ''.join(c['text'] for c in _runs_by_cached(run, plan, pno)[m]).strip()
    ):
        return False
    return stands_apart(L, _visible_lines(run, plan, pno), band == 'top') and not any(
        raised and m in runs for _v, runs, raised in nums
    )


def _leave(plan: _Plan, ri, ms_, why):
    for r in ms_:
        plan.why_left.setdefault((ri, r), why)


def _apply_rule(run: ApplyRun, plan: _Plan, ri, rule):
    """One text rule: what it hides on each of its pages, and what is said when it matched nothing."""
    job = _RuleWork(ri, rule)
    if job.ri == plan.ROWS:
        plan.before = len(run.log['rejected'])  # what follows is no decision of the work order's
    job.rxs = gaptext.rule_patterns(job.rule.get('regex', '.*'))
    job.orphans = bool(job.rule.get('orphans'))  # as written, and with every space optional
    job.band = job.rule.get('band', 'any')
    job.label = job.rule.get('label', 'orphan rule' if job.orphans else 'text rule')
    job.matched = 0
    job.let = []
    job.props = pikepdf.Dictionary(Type=pikepdf.Name('/' + job.rule.get('type', 'Pagination')))
    if job.rule.get('subtype'):
        job.props.Subtype = pikepdf.Name('/' + job.rule['subtype'])
    for pno in pages_named(job.rule['pages']):
        _hide_on_page(run, plan, job, pno)
    if job.band in ('top', 'bottom'):
        return  # 70c A-report: judged below, page by page, once every rule is planned
    _hide_whole_lines(run, plan, job)
    _say_unmatched(run, plan, job)


def _hide_on_page(run: ApplyRun, plan: _Plan, job: _RuleWork, pno):
    """What the rule hides on one page: forms, runs, then lines drawn as several runs."""
    view = _PageWork(pno)
    view.by = _runs_by_cached(run, plan, view.pno)
    view.hit_on_page = set()
    view.not_its = plan.excluded_of.get((job.ri, view.pno), ())
    _hide_forms(run, plan, job, view)
    for m, cs in view.by.items():
        _hide_run(run, plan, job, view, m, cs)
    # survey 5: running head split across runs
    for cl in _band_lines(
        run,
        plan,
        view.pno,
        view.by,
        job.band,
        job.rule.get('top_max', 1e9),
        skip=plan.form_mcids[view.pno] | plan.titles.keys(),
    ):
        _hide_split_line(run, plan, job, view, cl)


def _hide_forms(run: ApplyRun, plan: _Plan, job: _RuleWork, view: _PageWork):
    """Decoration drawn by a form that several pages share: hidden inside the form, once."""
    if job.band == 'any':  # decoration drawn by a shared Form XObject (e.g. a junk text grid)
        for form in page_forms(run, view.pno, plan.forms_done):
            if form.objgen in plan.forms_done:
                plan.form_mcids[view.pno] |= (
                    fk := {(view.pno, skey(form), m_) for m_ in form_runs(run, form, run.pages[view.pno - 1])}
                )
                plan.form_rule.update(dict.fromkeys(fk, job.ri))
                continue
            if skey(form) in plan.kept_forms:
                continue
            runs = {m: norm_ws(t) for m, t in form_runs(run, form, run.pages[view.pno - 1]).items()}
            texts = [t for t in runs.values() if t]
            if texts and all(any(r.fullmatch(t) for r in job.rxs) for t in texts):
                plan.forms_done[form.objgen] = artifact_form(run, form, job.props, job.label)
                plan.form_mcids[view.pno] |= {(view.pno, skey(form), m_) for m_ in runs}
                plan.form_rule.update({(view.pno, skey(form), m_): job.ri for m_ in runs})
                job.matched += len(texts)


def _hide_run(run: ApplyRun, plan: _Plan, job: _RuleWork, view: _PageWork, m, cs):
    """One run whose text the rule matches."""
    raw = ''.join(c['text'] for c in cs)
    t = raw.strip()
    top = min(c['top'] for c in cs)
    cands = (t, norm_ws(raw), GT(run, cs))  # as found, spaces normalised, spaces from gaps
    if top >= job.rule.get('top_max', 1e9) or not any(r.fullmatch(x) for r in job.rxs for x in cands):
        return
    if not _in_band(run, plan, job.band, top, view.pno):
        return
    if plan.titles.get(m) in (KEPT, MADE):
        job.let.append(m)
    if (
        m in plan.form_mcids[view.pno]
        or m in view.not_its
        or m in plan.titles
        and (job.band in ('top', 'bottom') or plan.titles[m] in (KEPT, MADE))
    ):
        return
    hit = [] if job.orphans else list(plan.elems_at.get(m, ()))
    if _stays_with_its_line(run, plan, job, view, m, cs, raw, hit):
        return
    if m[1] is not None:  # #166: a run inside a form is hidden inside it, or refused (never counted
        fwhy = form_run_why(run, m)  #   as matched when it can't be hidden)
        if fwhy and _kept_drawing(plan, m):
            job.let.append(m)
            _with_drawing(run, plan, job.ri, [m], raw)
            return  # #227 (296r): nothing failed, a person chose it
        if fwhy:
            run.log.setdefault('text_rules_refused', []).append(
                {'page': view.pno, 'rule': job.label, 'index': job.ri + 1, 'text': norm_ws(raw), 'why': fwhy}
            )
            _leave(plan, job.ri, [m], fwhy)
            return
    view.hit_on_page.add(m)
    if job.orphans:  # marked content that no tag-tree element owns
        if m not in plan.owned_now:
            plan.targets[m] = (None, None, job.props, job.label)
            plan.target_rule[m] = job.ri
            job.matched += 1
        else:
            _leave(plan, job.ri, [m], 'a tag owns the run, and this rule is for runs no tag owns')
        return
    if len(hit) != 1:  # 70c (line 708): matched, but no single element to hide: counted as left visible
        _leave(plan, job.ri, [m], 'no element owns the run' if not hit else 'the run is claimed by several elements')
        return
    n, par, ms = hit[0]
    if (
        len(ms) > 1
        and job.band != 'any'
        and len(kids(run, n)) == len(ms)
        and all(
            r[0] == view.pno
            and r in view.by
            and r not in plan.titles
            and _in_band(run, plan, job.band, min(c['top'] for c in view.by[r]), view.pno)
            and (r[1] is None or not form_run_why(run, r))
            for r in ms
        )
    ):
        for pm in ms:
            plan.targets[pm] = (n, par, job.props, job.label)
            plan.target_rule[pm] = job.ri
            view.hit_on_page.add(pm)  # a running head split into several runs, all in the band
        job.matched += 1
    else:
        tw = _take(run, plan, n, par, ms, job.props, job.label, job.ri, m)
        if tw:
            _leave(plan, job.ri, [m], tw)
        else:
            job.matched += 1


def _stays_with_its_line(run: ApplyRun, plan: _Plan, job: _RuleWork, view: _PageWork, m, cs, raw, hit):
    """Whether a run in the top or bottom band stays readable because of the rest of its line. The reason is recorded."""
    if job.band in ('top', 'bottom'):  # the rest of the line must be matched too (the run's own tag counts)
        # but only those in the band
        own = {
            r
            for _, _, ms_ in hit[:1]
            for r in ms_
            if r[0] == view.pno
            and r in view.by  # its own tag's other runs count,
            and _in_band(run, plan, job.band, min(c['top'] for c in view.by[r]), view.pno)
        }
        blocker = _line_blocker(run, view.pno, m, cs, plan.band_match[view.pno] | own)
        # a tag that can't be hidden whole says nothing about its other runs on this line: a paragraph with a note
        # number on its last line is no page number, however many of its runs stand in the band (#227, 172r)
        if (
            blocker is None
            and own - plan.band_match[view.pno]
            and not (own == set(hit[0][2]) and len(kids(run, hit[0][0])) == len(own))
        ):
            blocker = _line_blocker(run, view.pno, m, cs, plan.band_match[view.pno])
            if blocker is not None and _furniture_line(run, plan, view.pno, m, job.band):
                blocker = None
        if blocker is not None:
            plan.guard.append(
                {'page': view.pno, 'rule': job.label, 'index': job.ri + 1, 'text': norm_ws(raw), 'line': blocker}
            )
            plan.guarded.add(m)
            return True
        # review 04 M4: a line part of which is a matched form run that can't be hidden is held whole, so a
        # running head is never half hidden (the page's half hidden, the form's half refused)
        t0, b0 = min(c['top'] for c in cs), max(c['bottom'] for c in cs)
        held = next(
            (
                r
                for r in plan.band_match[view.pno]
                if r != m
                and r[1] is not None
                and r in view.by
                and min(b0, max(c['bottom'] for c in view.by[r])) - max(t0, min(c['top'] for c in view.by[r])) > 0.05
                and form_run_why(run, r)
            ),
            None,
        )
        if held is not None and _kept_drawing(plan, held):
            job.let.append(m)
            _with_drawing(run, plan, job.ri, [m, held], raw)
            return True
        if held is not None:  # 70c A-report: genuine furniture refused whole, counted (never a body line)
            hw = f"part of its line is drawn inside a form that can't be changed: {form_run_why(run, held)}"
            run.log.setdefault('text_rules_refused', []).append(
                {'page': view.pno, 'rule': job.label, 'index': job.ri + 1, 'text': norm_ws(raw), 'why': hw}
            )
            _leave(plan, job.ri, [m, held], hw)
            return True
    return False


def _hide_split_line(run: ApplyRun, plan: _Plan, job: _RuleWork, view: _PageWork, cl):
    """One line drawn as several runs, which the rule matches as a whole."""
    if all(m in view.hit_on_page for m in cl['ms']) or any(m in view.not_its for m in cl['ms']):
        return
    if not any(r.fullmatch(x) for r in job.rxs for x in cl['cands']):
        return
    cl_set = set(cl['ms'])
    blocker = _line_blocker(run, view.pno, None, cl['chars'], plan.band_match[view.pno] | cl_set)
    if blocker is not None:
        plan.guard.append(
            {'page': view.pno, 'rule': job.label, 'index': job.ri + 1, 'text': cl['text'], 'line': blocker}
        )
        plan.guarded.update(cl['ms'])
        return
    held = next((m for m in cl['ms'] if m[1] is not None and form_run_why(run, m)), None)
    if held is not None and _kept_drawing(plan, held):
        job.let += cl['ms']
        _with_drawing(run, plan, job.ri, cl['ms'], cl['text'])
        return
    if held is not None:
        run.log.setdefault('text_rules_refused', []).append(
            {
                'page': view.pno,
                'rule': job.label,
                'index': job.ri + 1,
                'text': cl['text'],
                'why': form_run_why(run, held),
            }
        )
        _leave(plan, job.ri, cl['ms'], form_run_why(run, held))
        return
    if job.orphans:
        if all(m not in plan.owned_now for m in cl['ms']):
            for m in cl['ms']:
                plan.targets[m] = (None, None, job.props, job.label)
                plan.target_rule[m] = job.ri
                view.hit_on_page.add(m)
            job.matched += 1
        else:
            _leave(plan, job.ri, cl['ms'], 'a tag owns part of the line, and this rule is for runs no tag owns')
        return
    hits_l = [list(plan.elems_at.get(m, ())) for m in cl['ms']]
    if any(len(h) != 1 for h in hits_l):  # 70c (line 708): counted as left visible, with the reason
        _leave(
            plan,
            job.ri,
            cl['ms'],
            'part of the line belongs to no element'
            if any(not h for h in hits_l)
            else 'part of the line is claimed by several elements',
        )
        return
    uniq_tags = {h[0][0].objgen: h[0] for h in hits_l}
    if all(
        len(kids(run, n_)) == len(ms_)
        and all(
            r[0] == view.pno
            and r in view.by
            and _in_band(run, plan, job.band, min(c['top'] for c in view.by[r]), view.pno)
            and (r[1] is None or not form_run_why(run, r))
            and (r in cl_set or r in plan.band_match[view.pno])
            for r in ms_
        )
        for n_, par_, ms_ in uniq_tags.values()
    ):
        for n_, par_, ms_ in uniq_tags.values():
            for pm in ms_:
                plan.targets[pm] = (n_, par_, job.props, job.label)
                plan.target_rule[pm] = job.ri
                view.hit_on_page.add(pm)
        job.matched += 1
    else:  # 70c A-report: the line's tags hold more than its matched runs
        _leave(plan, job.ri, cl['ms'], 'the line is split across tags that also hold other runs')


# ------------------------------------------------------------------ whole lines of a rule without a band
EDGE_OF = {'Header': 'top', 'Footer': 'bottom'}
# a line inside one of these is a part of it, whatever its words are
NO_HEAD_IN = {'Table', 'TOC', 'Link', 'Note', 'Figure', 'Formula', 'Caption'}
MAY_BE_A_HEADING = 'it may be a heading: the pages around it do not show that it is a running head'


def _hide_whole_lines(run: ApplyRun, plan: _Plan, job: _RuleWork) -> None:
    """A running head or foot that OCR drew as several runs, none of which holds the words that the rule names. A rule without a band looks
    at each run by itself, so the first (Header) or last (Footer) printed line of each page is read here as a whole, and hidden when it
    is one of the book's running heads (_edge_line_why()). Any other line stays as it is."""
    edge = EDGE_OF.get(job.rule.get('subtype'))
    if edge is None or job.orphans or not job.rule.get('regex') or job.rule.get('type', 'Pagination') != 'Pagination':
        return
    hid, left = 0, []
    for pno in pages_named(job.rule['pages']):
        outermost = _outermost_line(run, plan, pno, edge)
        for line in _split_lines_named(run, plan, job, pno):
            if any(plan.titles.get(k) in (KEPT, MADE) for k in line['keys']):
                job.let += line['keys']
                continue
            if line is not outermost:
                left.append((job, pno, line, 'it is not at the edge of the page', False))
                continue
            tags, why = _line_tags(run, plan, pno, line)
            why = why or _edge_line_why(run, plan, job, edge, pno, line)
            if why:
                left.append((job, pno, line, why, True))
                continue
            for n, par, ms in tags:
                for r in ms:
                    plan.targets[r] = (n, par, job.props, job.label)
                    plan.target_rule[r] = job.ri
                    # the whole line is this rule's: whole_lines() has nothing to close or to take back
                    plan.band_match[pno].add(r)
            hid += 1
    job.matched += hid
    if hid:  # with none, the rule itself is listed, with its pages (_say_unmatched())
        plan.left_whole += left


def _split_lines_named(run: ApplyRun, plan: _Plan, job: _RuleWork, pno: int) -> list[dict[str, Any]]:
    """The printed lines of a page that are drawn by two or more runs, that the rule names as a whole, and that it does not hide yet."""
    found = []
    for line in _visible_lines(run, plan, pno):
        if (
            len(line['keys']) < 2
            or line['top'] >= job.rule.get('top_max', 1e9)
            or plan.targets.keys() >= {*line['keys']}
        ):
            continue
        chars = sorted(line['text_chars'], key=lambda c: c['x0'])
        pieces = collections.defaultdict(str)  # each run's part of this line, from left to right
        for c in chars:
            pieces[c.get('mcs'), c.get('mcid')] += c['text']
        gap_text = GT(run, chars)
        readings = gap_text, norm_ws(' '.join(p.strip() for p in pieces.values())), norm_ws(''.join(pieces.values()))
        if _names(job, readings) and not gaptext.excluded(job.rule['regex'], [gap_text]):
            found.append(line)
    return found


def _names(job: _RuleWork, readings) -> bool:
    return any(rx.fullmatch(t) for rx in job.rxs for t in readings)


def _outermost_line(run: ApplyRun, plan: _Plan, pno: int, edge: str) -> dict[str, Any] | None:
    """The page's first (last) printed line, when it stands where a rule for that edge looks. None when a line that is hidden already stands
    farther out."""
    for line in _visible_lines(run, plan, pno):
        if _in_band(run, plan, edge, line['top'], pno):
            outer = plan.edges_[pno][0 if edge == 'top' else 1]
            if outer is not None and line['top'] <= outer < line['bot']:
                return line
    return None


def _line_tags(run: ApplyRun, plan: _Plan, pno: int, line: dict[str, Any]) -> tuple[list[tuple], str]:
    """(the tags that go with the line, as entries of elems, ''), or ([], why it can't be hidden): nothing else may stand on the line or in
    its tags."""
    runs, glyphs = _line_runs(run, pno, line)
    if line['untagged']:
        return [], 'part of the line is in no tag'
    if any(
        c.get('tag') == 'Artifact' and c['text'].strip() and _on_line(c, line) for c in run.PL.pages[pno - 1].chars
    ) or not plan.form_mcids[pno].isdisjoint(runs):
        return [], 'part of the line is hidden already'
    if not plan.targets.keys().isdisjoint(runs):
        return [], 'part of the line is hidden by another rule'
    if any(c['text'].strip() and not _on_line(c, line) for k in line['keys'] for c in glyphs[k]):
        return [], 'a run on the line goes on past it'
    for k in line['keys']:
        why = form_run_why(run, k) if k[1] is not None else None
        if why:
            return [], f"part of the line is drawn inside a form that can't be changed: {why}"
        if len(plan.elems_at.get(k, ())) != 1:
            return [], 'part of the line has no tag of its own'
    if marked_alt(run, pno) & {k[2] for k in runs if k[1] is None}:
        return [], 'a run on the line carries its own spoken or alternate text'
    tags = {e[0].objgen: e for k in line['keys'] for e in plan.elems_at[k]}
    if not all(_holds_only(run, e, runs) for e in tags.values()):
        return [], SHARED_TAG if len(tags) == 1 else 'the line is split across tags that also hold other runs'
    # a space between two words can be a run in a tag of its own, which would stay behind empty
    for k in runs.difference(line['keys']):
        for e in plan.elems_at.get(k, ()):
            if _holds_only(run, e, runs):
                tags[e[0].objgen] = e
    return list(tags.values()), ''


def _on_line(c: dict[str, Any], line: dict[str, Any]) -> bool:
    return min(line['bot'], c['bottom']) - max(line['top'], c['top']) > 0.05


def _holds_only(run: ApplyRun, entry: tuple, runs: set[tuple]) -> bool:
    n, _par, ms = entry
    return len(kids(run, n)) == len(ms) and runs.issuperset(ms)


def _edge_line_why(run: ApplyRun, plan: _Plan, job: _RuleWork, edge: str, pno: int, line: dict[str, Any]) -> str:
    """Why the first or last line of a page is not hidden as a running head although its words are the rule's, or ''."""
    if not plan.titles.keys().isdisjoint(line['keys']):
        return 'it is set like the title of a section'
    above = _tags_of(run, plan, line['keys'])
    if any(k in n for n in above for k in ('/Alt', '/ActualText', '/E')):
        return 'its tag carries spoken or alternate text'
    if not NO_HEAD_IN.isdisjoint(mapped(run, S(n)) for n in above):
        return 'it is part of a table, a list of contents, a link, a note or a picture'
    if any(_heading_by_order(run, plan, n) for n in above):
        return 'the work order makes it a heading'
    rows, told = _judged_lines(run, plan)
    mine = topheads.line_at(line['top'], rows[pno])
    said = told.get(id(mine))
    if said in ('running_head', 'page_number') or said == 'unclear' and _opens_its_heads(run, plan, job, edge, mine):
        return ''
    return MAY_BE_A_HEADING


def _heading_by_order(run: ApplyRun, plan: _Plan, n) -> bool:
    """The work order names this tag as a heading, or makes one of it. A heading that only the tagger made is none by the order's word."""
    name = f'{n.objgen[0]} {n.objgen[1]}'
    if name in (run.wo.get('headings_kept') or ()):
        return True
    made = _type_after(run, plan, n) in HEADING_TYPES
    return made and (mapped(run, S(n)) not in HEADING_TYPES or name in plan.later['made'])


def _opens_its_heads(run: ApplyRun, plan: _Plan, job: _RuleWork, edge: str, mine: dict[str, Any]) -> bool:
    """The first page of a running head: nothing before it has the same line, so lib/topheads.py can't tell it from a title. It is a running
    head all the same when the pages after it show the same line, as large and as high, as one, and its words stand on an earlier page as
    a heading in larger type: the section began there."""
    rows, told = _judged_lines(run, plan)
    pages = [p for p in pages_named(job.rule['pages']) if p in rows]
    like = [x for p in pages for x in rows[p] if x['where'] == edge and _names(job, [x['text']])]
    if min((x['page'] for x in like), default=None) != mine['page']:
        return False
    after = {
        x['page']
        for x in like
        if 0 < x['page'] - mine['page'] <= topheads.NEAR
        and told.get(id(x)) == 'running_head'
        and abs(x['at'] - mine['at']) <= topheads.PLACE
        and max(x['size'], mine['size']) <= bandlines.LARGER * min(x['size'], mine['size'])
        and x['capitals'] == mine['capitals']
        and bandlines.same_letters(x['letters'], mine['letters'])
    }
    return len(after) >= topheads.MIN and _titled_before(run, plan, mine)


def _titled_before(run: ApplyRun, plan: _Plan, mine: dict[str, Any]) -> bool:
    """A heading on an earlier page nearby has exactly the line's words, but for its page number, in clearly larger type. "Chapter 2" may
    stand above them in the same heading."""
    words = mine['text'].split()
    wanted = {_letters_and_digits(words)}
    wanted |= {_letters_and_digits(words[1:])} if words[0].isdigit() else set()
    wanted |= {_letters_and_digits(words[:-1])} if words[-1].isdigit() else set()
    wanted.discard('')
    return any(
        _letters_and_digits(title[i:]) in wanted
        for pno in range(max(1, mine['page'] - topheads.NEAR), mine['page'])
        for title in _large_headings(run, plan, pno, bandlines.TITLE_HEAD * mine['size'])
        for i in range(len(title))
    )


def _large_headings(run: ApplyRun, plan: _Plan, pno: int, over: float) -> list[list[str]]:
    """The headings of a page that are printed in larger type than `over`, each as its printed lines: a title may take several."""
    titles, last = [], None  # last: the type size of the line above, when it is a part of a heading
    for line in _visible_lines(run, plan, pno):
        size = statistics.median(bandlines.letter_sizes(line['chars']) or [0])
        if (
            size <= over
            or line['untagged']
            or not plan.targets.keys().isdisjoint(line['keys'])
            or not all(_heading_after(run, plan, [k]) for k in line['keys'])
        ):
            last = None
            continue
        if last is None or max(size, last) > bandlines.LARGER * min(size, last):
            titles.append([])
        titles[-1].append(line_words(run, line))
        last = size
    return titles


def _letters_and_digits(words: list[str]) -> str:
    return ''.join(c for word in words for c in word.casefold() if c.isalnum())


def _say_left_whole(run: ApplyRun, plan: _Plan) -> None:
    """The lines that a rule names and that are still read, although the rule hid others as whole lines. Without this nothing would say so:
    a rule that hides something is not listed as one that missed."""
    by_rule = collections.defaultdict(list)
    for job, pno, line, why, at_edge in plan.left_whole:
        if plan.targets.keys() >= {*line['keys']}:
            continue  # another rule hides it
        run.log.setdefault('text_rules_refused', []).append(
            {'page': pno, 'rule': job.label, 'index': job.ri + 1, 'text': line_words(run, line), 'why': why}
        )
        if at_edge:  # further down it is a heading or the text's own line, which nobody has to check
            by_rule[job.ri, job.label].append((pno, why))
    for (ri, label), rows in by_rule.items():
        pages = sorted({pno for pno, _why in rows})
        whys = collections.Counter(why for _pno, why in rows)
        run.log['deferred'].append(
            {
                'what': topics.rh_deferred_what(label, 'could not be hidden', pages_text(run, pages)),
                'why': '; '.join(f'{why} ({n} line{"" if n == 1 else "s"})' for why, n in whys.most_common()),
                'pages': pages,
                'rule': ri + 1,
            }
        )


def _already_hidden(run: ApplyRun, plan: _Plan, job: _RuleWork) -> bool:
    """Whether a rule that matched nothing has nothing to match: on each of its pages a whole line that it names was decoration in the PDF as it
    came in, and nothing that is read on any of them fits it (lib/rulemisses.py). In any doubt False, and the rule is listed for a person."""
    pages = set(pages_named(job.rule['pages']))
    if job.orphans or not job.rule.get('regex') or not pages or not pages.issubset(range(1, len(run.PL.pages) + 1)):
        return False
    number = job.ri + 1
    if (
        any(ri == job.ri for ri, _m in plan.why_left)
        or any(x['index'] == number for x in plan.guard)
        or any(x['index'] == number for x in run.log.get('text_rules_refused') or [])
    ):
        return False  # it did match
    # op_leftover_text runs before this step: what is decoration on its pages may be so since then
    if not pages.isdisjoint(x['page'] for x in (run.log.get('leftover_text') or {}).get('tagged') or []):
        return False
    gap_text, top_max = run.bind(GT), job.rule.get('top_max', 1e9)
    for pno in pages:
        lines = _lines_of(run, plan, pno)[1]
        if not rulemisses.hidden_whole(job.rxs, lines, run.PL.pages[pno - 1].chars, top_max, gap_text):
            return False
    return not any(
        rulemisses.still_read(job.rxs, _visible_lines(run, plan, pno), run.PL.pages[pno - 1].chars, gap_text)
        for pno in pages
    )


def _say_unmatched(run: ApplyRun, plan: _Plan, job: _RuleWork):
    """What is said of a rule outside the bands that hid nothing."""
    rh_lbl = topics.clean_rh_label(job.label)
    rh_has = topics.has_rh_words(rh_lbl)
    # review 04 M4: it did match
    if job.matched == 0 and any(x['rule'] == job.label for x in run.log.get('text_rules_refused') or []):
        if not rh_lbl:
            run.log['deferred'].append(
                {
                    'what': f'running heads could not be hidden on {rule_pages(run, job.rule["pages"])}',
                    'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                    'pages': list(pages_named(job.rule['pages'])),
                }
            )
        elif rh_has:
            run.log['deferred'].append(
                {
                    'what': f'"{rh_lbl}" could not be hidden on {rule_pages(run, job.rule["pages"])}',
                    'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                    'pages': list(pages_named(job.rule['pages'])),
                }
            )
        else:
            run.log['deferred'].append(
                {
                    'what': f'running head "{rh_lbl}" could not be hidden on {rule_pages(run, job.rule["pages"])}',
                    'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                    'pages': list(pages_named(job.rule['pages'])),
                }
            )
    elif job.matched == 0 and job.let:
        # 249r: it did match
        run.log.setdefault('rules_kept', []).append(
            {
                'rule': job.ri + 1,
                'label': job.label,
                'pages': sorted({m[0] for m in job.let}),
                **(
                    {}
                    if any(
                        plan.titles.get(m) == KEPT
                        or plan.titles.get(m) is None
                        and any(r == KEPT and k[1] == m[1] for k, r in plan.titles.items())
                        for m in job.let
                    )
                    else {'made': True}
                ),
            }
        )
    elif job.matched == 0 and _already_hidden(run, plan, job):
        run.log.setdefault('rules_already_hidden', []).append(
            {'rule': job.ri + 1, 'label': job.label, 'pages': list(pages_named(job.rule['pages']))}
        )
    # one entry for every rule with this label; its running heads still read are counted there, once
    # (structrows)
    elif job.matched == 0:
        rulemisses.add(
            run.log['deferred'],
            rh_lbl,
            job.ri + 1,
            pages_named(job.rule['pages']),
            rule_pages(run, job.rule['pages']),
            run.bind(pages_text),
        )


def _more_numbers(run: ApplyRun, plan: _Plan):
    """#227 (271b part 1): the page numbers that the book confirms (PROVEN), for whole_lines() to hide with the rule nearest to each: the one whose
    pattern takes it, then the one for its edge, then by pages. Without a review every one; after a review only those a person saw and approved.
    Without such a rule, and for the numbers of PROVEN's `ask`, only a person hides them (part 2): each is a row of a `group`, `sure` (the book
    confirms it) or `unsure`, offered until they choose."""
    rules = [
        (i, r, gaptext.rule_patterns(r.get('regex', '.*')), list(pages_named(r['pages'])))
        for i, r in enumerate(plan.order.get('text_rules', []))
        if pagenums.page_number_rule(r)
    ]
    out, kept, want = [], [], morenumbers.asked(run.SIGNED)
    for it in (run.wo.get(morenumbers.KEY) or []) if want is not None else ():
        if bad := morenumbers.faulty(it):
            reject(run, morenumbers.KEY, bad)
    for c, group in [(c, None if rules else 'sure') for c in run.PROVEN.get('numbers') or ()] + [
        (c, 'unsure' if c['way'] == 'unsure' else 'sure') for c in run.PROVEN.get('ask') or ()
    ]:
        pno, ks = c['page'], {(c['page'], *r) for r in c['runs']}
        L = next((x for x in _visible_lines(run, plan, pno) if set(x['keys']) == ks), None)
        if any(plan.titles.get(k) == KEPT for k in ks):
            kept.append({'page': pno, 'text': c['text'], 'edge': c['zone'], 'at': c['far']})
            continue  # a person keeps it readable
        _, i, r, takes = (
            (None, -1, {}, False)
            if group
            else min(
                (
                    (
                        not (t := any(rx.fullmatch(c['text']) for rx in rxs)),
                        r['band'] != c['zone'],
                        min(abs(p - pno) for p in ps),
                        i,
                    ),
                    i,
                    r,
                    t,
                )
                for i, r, rxs, ps in rules
                if ps
            )
        )
        x = {
            'pno': pno,
            'L': L,
            'c': c,
            'rule': r,
            'row': {
                'page': pno,
                'text': c['text'],
                'edge': c['zone'],
                'at': c['far'],
                'x': round((c['x0'] + c['x1']) / 2 - run.PL.pages[pno - 1].vis[0], 1),
                'way': c['way'],
                'near': c['near'],
                'rule': i + 1,
                **({'group': group} if group else {}),
            },
            'group': group,
        }
        if takes and r['band'] == c['zone'] and L and _in_band(run, plan, r['band'], L['top'], pno):
            x['row']['fits'] = True  # the rule with more pages would hide it
        # with this proof it may stand in a list or index (pagenums.proof)
        x['in'] = frozenset(pagenums.LAST_IN if c['way'] == 'hidden' else ())
        if want is None and group:
            x['offered'] = True
        if want is not None:
            # approved with a rule that is gone: they went with it
            hit = next(
                (
                    (n, e, how)
                    for how in morenumbers.CHOICES
                    for n, e in want[how]
                    if morenumbers.same(n, x['row']) and not (group and e.get('rule'))
                ),
                None,
            )
            if hit:
                x['row'].update(
                    **morenumbers.chosen(hit[1]), **({'rejected': True} if morenumbers.of_rejected(hit[1]) else {})
                )
            if not hit or hit[2] == 'leave':
                x['offered'] = True
        x['why'] = (
            'its line was not found'
            if L is None
            else 'it is set like the title of a section'
            if not plan.titles.keys().isdisjoint(ks)
            else 'it is in a heading'
            if _heading_after(run, plan, ks)
            else None
        )
        out.append(x)
    for n, e in (want or {}).get('hide', ()):
        if (rules or not e.get('rule')) and not any(morenumbers.same(n, x['row']) for x in out):
            why = (
                morenumbers.KEPT
                if any(morenumbers.same(n, x) for x in kept)
                else morenumbers.AUTO_CHANGED
                if morenumbers.automatic(e)
                else morenumbers.CHANGED
            )
            out.append({'why': why, 'row': {**morenumbers.spec(n), **morenumbers.chosen(e)}})
    return out


def _naming(run: ApplyRun, plan: _Plan, pno, L):
    """The numbers of the work order's rules that match everything printed on line L."""
    runs = {(pno, c.get('mcs'), c.get('mcid')) for c in L['text_chars'] if c['text'].strip()}
    found = []
    for number, rule in enumerate(plan.order.get('text_rules', []), 1):
        if not runs or rule.get('orphans') or pno not in pages_named(rule['pages']):
            continue
        at = (number - 1, pno)
        hits = (
            plan.hits_of[at]
            if at in plan.hits_of
            else _rule_hits(run, plan, rule, pno, _runs_by_cached(run, plan, pno))[0]
        )
        if runs <= hits:
            found.append(number)
    return found


def _rules_taking(run: ApplyRun, plan: _Plan, page, line, edge):
    """The numbers of the rules whose pattern and edge fit the line, whatever pages they name."""
    found = []
    for number, rule in enumerate(plan.order.get('text_rules', []), 1):
        if rule.get('orphans') or (rule.get('band') or 'any') not in (edge, 'any') or not pages_named(rule['pages']):
            continue
        if set(line['keys']) <= _rule_hits(run, plan, rule, page, _runs_by_cached(run, plan, page))[0]:
            found.append(number)
    return found


def _name_odd_lines(run: ApplyRun, plan: _Plan):
    """#227: the hidden lines that look like neither a running head nor a page number (lib/oddlines.py), for a person to check. The
    label of a chapter or part among them stays readable: it is taken out of the lines to hide, when it can be by itself."""
    if not plan.target_rule and not plan.form_rule:
        return []
    hidden, others, labels = hidden_lines(
        run, plan.targets, plan.target_rule, plan.form_rule, functools.partial(_lines_of, run, plan)
    )
    out = []
    if run.ROLE == 'original':  # the publisher's own tags; a scan's headings are the automatic tagger's guess
        for x in hidden:
            x['heading'] = any(mapped(run, S(n)) in HEADING_TYPES for n in _tags_of(run, plan, x['L']['keys']))
    plan.all_hidden.extend(hidden)
    for x, why in oddlines.strangers(hidden, others, labels):
        ks = x['L']['keys']
        row = {
            **_line_row(run, plan, x),
            'why': why,
            **({'rule': x['rule']} if x['rule'] <= plan.ROWS else {'added': True}),
        }
        all_ = row['text']
        if not plan.hide_again.isdisjoint(ks):
            continue
        if not row.get('untagged') and all_ == x['text'] and oddlines.stays(x, hidden + others) and _set_free(plan, ks):
            row['kept'] = True
            for name in ('band_lines_closed', 'band_lines_released'):
                if name in run.log:
                    run.log[name][:] = [
                        y for y in run.log[name] if (y['page'], y['text']) != (x['page'], excerpt(all_))
                    ]
                if not run.log.get(name):
                    run.log.pop(name, None)
        out.append(row)
    return out


def _line_row(run: ApplyRun, plan: _Plan, x):
    """A line of the page as the review page shows it: `part`, when only that is hidden, and what the line is read as when a person keeps it."""
    ks, all_ = x['L']['keys'], line_words(run, x['L'])
    return {
        'page': x['page'],
        'text': all_,
        'edge': x['edge'],
        'at': round(x['at'], 1),
        **({'part': x['text']} if re.sub(r'\s', '', all_) != re.sub(r'\s', '', x['text']) else {}),
        **({'untagged': True} if x['L']['untagged'] or any(not plan.elems_at.get(k) for k in ks) else {}),
        'as': 'heading' if not keeplines.number_only(all_) and _heading_after(run, plan, ks) else 'text',
    }


def _every_line(run: ApplyRun, plan: _Plan):
    """#227 (296): every line that a rule hides, for the list on its card (`card`: the rule's number), with those a person's choice keeps
    readable. A running head on a page no rule covers, hidden or kept, stands with the rule that hides the same one. The numbers of more_numbers() have a list of their own."""
    rules = plan.order.get('text_rules', [])[: plan.ROWS]
    pages_of = [list(pages_named(r['pages'])) for r in rules]
    mine = lambda x: [k for k in x['L']['keys'] if k in plan.target_rule or k in plan.form_rule]
    rows = [x for x in plan.all_hidden if not (ks := mine(x)) or not plan.number_runs.issuperset(ks)]
    by = {x['letters']: x['rule'] for x in reversed(rows) if x['letters'] and x['rule'] <= plan.ROWS}
    for x in rows:
        n = (
            x['rule']
            if x['rule'] <= plan.ROWS
            else by.get(x['letters'])
            or min(
                (
                    (min(abs(p - x['page']) for p in ps), i)
                    for i, (r, ps) in enumerate(zip(rules, pages_of), 1)
                    if ps and r.get('band') == x['edge']
                ),
                default=(0, None),
            )[1]
        )
        if n:
            yield {**_line_row(run, plan, x), 'card': n, **({'added': True} if x['rule'] > plan.ROWS else {})}
    # the other heads are hidden in the edited copy already, so there only a rule's pattern says whose
    # line this is
    edited = run.ROLE == 'handedit'
    for it, line in plan.kept_by:
        page = it['page']
        edge, at = line_place(run, page, line)
        row = {'page': page, 'L': line, 'text': line_words(run, line), 'edge': edge, 'at': at}
        named, alike, taking = _rules_naming(plan, page, line), [], []
        a_head = not plan.kept_heads.isdisjoint(line['keys'])
        if not named and a_head:
            letters = bandlines.line(line['text_chars'], row['text'], page, at)['letters']
            alike = sorted({x['rule'] for x in rows if letters and x['letters'] == letters and x['rule'] <= plan.ROWS})
        if not named and (a_head or edited):
            taking = _rules_taking(run, plan, page, line, edge)
        card = ruleowners.card_of_kept(named, alike, taking, edited)
        if card:
            yield {**_line_row(run, plan, row), 'card': card, **({} if named else {'added': True})}


def _set_free(plan: _Plan, ks):
    """These runs are not hidden after all, if that changes no other line: a tag that goes whole must hold nothing else."""
    if any(k not in plan.targets or k not in plan.target_rule for k in ks):
        return False
    tags = {plan.targets[k][0].objgen for k in ks if plan.targets[k][0] is not None}
    others_ = [k for k, t in plan.targets.items() if k not in ks and t[0] is not None and t[0].objgen in tags]
    if any(k not in plan.number_runs or plan.by_obj[plan.elems_at[k][0][0].objgen][2] == [k] for k in others_):
        return False
    for k in others_:
        plan.targets[k] = (None, None, *plan.targets[k][2:])
        plan.released[k] = plan.elems_at[k][0][0]  # a page number leaves the label's tag, which stays
    for k in ks:
        del plan.targets[k], plan.target_rule[k]
        plan.released.pop(k, None)
        plan.titles[k] = LABEL_KEPT
    return True


def _settle_numbers(run: ApplyRun, plan: _Plan):
    """Every line hidden whole or not at all (whole_lines()), the confirmed page numbers with them, and the rules each number goes by."""
    whole_lines(
        run,
        plan.spec,
        plan.by_obj,
        plan.elems_at,
        plan.targets,
        plan.target_rule,
        plan.why_left,
        functools.partial(_in_band, run, plan),
        plan.band_match,
        plan.guard,
        plan.guarded,
        plan.released,
        [x for x in plan.numbers if not x['why'] and (x.get('group') or not x.get('offered'))],
    )
    plan.number_runs = set().union(*(x['runs'] for x in plan.numbers if x.get('runs')))
    for x in plan.numbers:  # named with the rule that hides it, for a person who rejects that rule
        if x.get('by_rule') and (n := min(plan.target_rule.get(k, plan.ROWS) for k in x['L']['keys']) + 1) <= plan.ROWS:
            x['row']['rule'] = n
    # nothing to offer: it can't be hidden
    plan.numbers = [
        x
        for x in plan.numbers
        if not (x.get('group') and x.get('offered') and (x['why'] or x.get('by_rule') and not x['row']['rule']))
    ]
    for x in plan.numbers:
        if x.get('L') and not x.get('runs') and set(plan.targets).issuperset(x['L']['keys']):
            x.update(by_rule=True, why=None)  # hidden by the rule, whatever was chosen
    for x in plan.numbers:
        hiding = (
            min((plan.target_rule.get(key, plan.ROWS) for key in x['L']['keys']), default=plan.ROWS) + 1
            if x.get('by_rule')
            else plan.ROWS + 1
        )
        if hiding > plan.ROWS:
            continue
        covering = ruleowners.all_covering(hiding, _naming(run, plan, x['pno'], x['L']))
        if len(covering) > 1:  # with one of them rejected, the others still hide the number
            x['row']['rules'] = covering


def _log_hidden_lines(run: ApplyRun, plan: _Plan):
    """Every hidden line, for the list on its rule's card. It comes after _name_odd_lines(), which fills all_hidden."""
    # no rule names the line any more (rejected, or changed): the choice alone hides nothing
    for row, ks, was in plan.asked:
        if ks and not was and not all(k in plan.targets or k in plan.form_rule for k in ks):
            row['read'] = True
    run.log['hidden_lines'] = sorted(_every_line(run, plan), key=lambda x: (x['page'], x['edge'] == 'bottom', x['at']))


def _tidy_records(run: ApplyRun, plan: _Plan, extra):
    """Takes out the refusals that a later rule or the line made void, and the numbers of the rules this step added."""
    settled = plan.targets.keys() | {k for k, r in plan.titles.items() if r < 0}
    # refused by its tag, then hidden with its line, by whatever rule
    drop = {id(x) for k, xs in plan.shared.items() if k in settled for x in xs}
    # one record for two runs: kept while one of them is still read
    drop -= {id(x) for k, xs in plan.shared.items() if k not in settled for x in xs}
    drop |= extra
    # or path (154r F1): not a decision that wasn't applied
    run.log['rejected'][:] = [x for x in run.log['rejected'] if id(x) not in drop]
    if plan.added:  # listed on their own: they have no number among the work order's rules
        for name in ('text_rule_guard', 'text_rules_refused'):
            if name in run.log:
                run.log[name][:] = [x for x in run.log[name] if x['index'] <= plan.ROWS]
        plan.heading_ = {
            n
            for x in run.log.get('band_lines_released') or []
            if x.get('heading') and not x.get('heading_removed')
            for n in x['rules']
        }
        for x in (run.log.get('band_lines_closed') or []) + (run.log.get('band_lines_released') or []):
            if any(n > plan.ROWS for n in x['rules']):
                x['rules'] = [n for n in x['rules'] if n <= plan.ROWS]
                x['added'] = True
        plan.why_left = {k: w for k, w in plan.why_left.items() if k[0] < plan.ROWS}


def _log_page_numbers(run: ApplyRun, plan: _Plan):
    """log['page_numbers']: which were hidden, by what, and which are offered to a person."""
    if plan.numbers:
        said = {'added': [], 'by_rule': [], 'left': [], 'offered': []}
        for x in plan.numbers:
            said[
                'added'
                if x.get('runs')
                else 'by_rule'
                if x.get('by_rule')
                else 'offered'
                if x.get('offered')
                else 'left'
            ].append({**x['row'], **({'why': x['why']} if x['why'] else {})})
        told = [x for x in plan.numbers if x.get('c') and (x.get('runs') or x.get('by_rule') or x.get('offered'))]
        far = pagenums.across(run.PROVEN['pages'], [x['c'] for x in told])
        for x in said['added'] + said['by_rule'] + said['offered']:
            if (x['page'], x['edge']) in far:
                x['across'] = excerpt(far[x['page'], x['edge']])
        rules_, backs = {}, {morenumbers.back(x['row']) for x in told if x.get('by_rule')}
        for x in told:
            if x.get('runs') or not x.get('by_rule'):
                if x.get('group') or x.get('runs'):
                    rules_.setdefault(x.get('group') or str(x['row']['rule']), []).append(x['c'])
            if (x.get('runs') or x.get('by_rule')) and x['row']['rule'] and (to := morenumbers.back(x['row'])) in backs:
                rules_.setdefault(to, []).append(x['c'])  # should its rule be rejected
        rules_ = {
            n: dict(zip(('already', 'labels'), pagenums.confirmed_by(run.PROVEN['pages'], run.PROVEN['labels'], cs)))
            for n, cs in rules_.items()
        }
        # tagger: what was hidden before is the automatic tagging's
        run.log['page_numbers'] = {
            **{k: v for k, v in said.items() if v},
            **({'rules': rules_} if rules_ else {}),
            **({'tagger': True} if rules_ and run.ROLE == 'intake' else {}),
        }
        rule_specs = ruleowners.specs(plan.order.get('text_rules', []), said['by_rule'])
        if rule_specs:
            run.log['page_numbers']['rule_specs'] = rule_specs


def _log_heads_added(run: ApplyRun, plan: _Plan):
    """log['heads_added']: the running heads hidden on pages no rule covers."""
    if plan.added:
        told = {
            (x['page'], x['text'])
            for b in run.log.get('band_rules') or []
            for k in ('outside', 'left')
            for x in b.get(k) or []
        }
        heads_ = [
            {
                'page': x['page'],
                'text': excerpt(x['text']),
                'why': why,
                **({} if all(k in plan.targets for k in x['keys']) else {'read': True}),
                **({'heading': True} if n in plan.heading_ else {}),
            }
            for n, (x, why) in enumerate(plan.added, plan.ROWS + 1)
            if plan.titles.get(x['keys'][0], 0) >= 0
        ]
        run.log['heads_added'] = sorted(
            (x for x in heads_ if not x.get('read') or (x['page'], x['text']) not in told), key=lambda x: x['page']
        )


def _clear_gone_tags(run: ApplyRun, plan: _Plan):
    """No entry of the ParentTree may point at a tag that left with a form."""
    gone = set().union(*plan.forms_done.values()) if plan.forms_done else set()
    if gone:  # no ParentTree entry may point at an element that left the tree

        def clear(node):
            if '/Nums' in node:
                a = node.Nums
                for j in range(1, len(a), 2):
                    v = a[j]
                    if isinstance(v, pikepdf.Array):
                        for i in range(len(v)):
                            if isinstance(v[i], pikepdf.Dictionary) and v[i].objgen in gone:
                                v[i] = None
                    elif isinstance(v, pikepdf.Dictionary) and v.objgen in gone:
                        a[j] = pikepdf.Array([])
            for k in node.get('/Kids') or []:
                clear(k)

        clear(run.st.ParentTree)


def _log_missed_orphans(run: ApplyRun, plan: _Plan):
    """The runs without a tag that a rule's band covered but its pattern missed."""
    for rule in plan.spec.get('text_rules', []):  # report orphan runs a rule's band covered but its regex missed
        if not rule.get('orphans') or rule.get('band', 'any') == 'any':
            continue
        missed = []
        for pno in pages_named(rule['pages']):
            by = runs_by_key(run, pno, keep=lambda k: k not in plan.owned_now)
            for m, cs in by.items():
                # 137b: the same area as the rules
                if _in_band(run, plan, rule['band'], min(c['top'] for c in cs), pno) and m not in plan.targets:
                    missed.append((pno, excerpt(''.join(c['text'] for c in cs))))
        if missed:
            plural, were = ('', 'was') if len(missed) == 1 else ('s', 'were')
            run.log['deferred'].append(
                {
                    'what': f'{len(missed)} orphan run{plural} in the {rule["band"]} band {were} not matched by rule "{rule.get("label")}"',
                    'why': 'still unreachable: ' + '; '.join(f'{PG(run, p)} "{t}"' for p, t in missed),
                }
            )


def _write_streams(run: ApplyRun, plan: _Plan):
    """Marks each target as an artifact in the stream that draws it, and takes its tag out of the tree."""
    by_stream = collections.defaultdict(set)  # (page, stream) -> MCIDs: the page's own content, or one form (#166)
    for pg, sk, m in plan.targets:
        by_stream[(pg, sk)].add(m)
    # leave_par: parent objgen -> (parent, the tags that leave it): each parent's kids are written once, at the
    # end
    plan.done, leave_par = ([], {})
    try:
        for (pg, sk), ms in sorted(by_stream.items(), key=lambda kv: (kv[0][0], kv[0][1] is not None, str(kv[0][1]))):
            _hide_in_stream(run, plan, pg, sk, ms, leave_par)
    finally:
        for par, ns in leave_par.values():
            set_kids(run, par, [k for k in kids(run, par) if getattr(k, 'objgen', None) not in ns])
    for pg, sk, m in plan.done:  # the reader now sees these as artifacts too
        for c in run.RI.chars_at(pg, sk, m):
            c['mcid'] = None
            c['tag'] = 'Artifact'
        if sk is None or not any(c['mcid'] == m for c in run.RI.chars_at(pg, None, m)):
            run._HIDDEN.add((pg, m))
        run.RI.touch(pg)


def _hide_in_stream(run: ApplyRun, plan: _Plan, pg, sk, ms, leave_par):
    """The targets in one stream: the page's own content (sk None), or one form."""
    if sk is None:
        owner_, arr = run.pages[pg - 1], pt_arr(run, pg)
    else:
        owner_ = form_of(run, pg, sk)
        why = 'text inside a form that was not read' if owner_ is None else None
        if why:
            for m in ms:
                reject(run, f'artifact {PG(run, pg)} mcid {m}', why)
            return
        arr = pt_form_arr(run, owner_)
    out, hit = [], set()
    ores = (_inherited(owner_, '/Resources') or {}) if sk is None else owner_.get('/Resources')
    for ins in _parsed(run, owner_):
        # named too (H1)
        m_ = tagfix.bdc_mcid(ins.operands, ores) if str(ins.operator) == 'BDC' and len(ins.operands) == 2 else None
        if m_ is not None and m_ in ms and m_ not in hit:
            m = m_
            out.append(
                pikepdf.ContentStreamInstruction(
                    [pikepdf.Name('/Artifact'), plan.targets[(pg, sk, m)][2]], pikepdf.Operator('BDC')
                )
            )
            hit.add(m)
        else:
            out.append(ins)
    for m in ms - hit:
        reject(
            run,
            f'artifact {PG(run, pg)} mcid {m}',
            'marked content not found in page stream' if sk is None else 'marked content not found in its form',
        )
    if not hit:
        return
    if sk is None:
        owner_.obj.Contents = run.pdf.make_stream(pikepdf.unparse_content_stream(out))
    else:
        owner_.write(pikepdf.unparse_content_stream(out))
        run._FINS.pop(owner_.objgen, None)
        run._FBYTES.pop(owner_.objgen, None)
    for m in hit:
        n, par, props, label = plan.targets[(pg, sk, m)]
        if n is not None and (0, 0) in (n.objgen, par.objgen):
            set_kids(run, par, without(kids(run, par), n))
        elif n is not None:
            leave_par.setdefault(par.objgen, (par, set()))[1].add(n.objgen)
        elif (pg, sk, m) in plan.released:  # 147b: only this run leaves its tag; the tag keeps its other text
            n = plan.released[(pg, sk, m)]
            set_kids(
                run,
                n,
                [k for k in kids(run, n) if is_elem(run, k) or run_of(run, k, run.eff_pg.get(n.objgen)) != (pg, sk, m)],
            )
        if arr is not None and m < len(arr):
            arr[m] = None
        ok(run, f'artifact: "{label}"' if sk is None else f'artifact: "{label}" (inside a form)')
        plan.done.append((pg, sk, m))


def _log_hidden_elements(run: ApplyRun, plan: _Plan) -> None:
    """log['artifact_elements']: the tags named one by one that are hidden now. log['hidden_pictures']: where each of their pictures stands, on
    pages without any text, for lib/autoclear.py to look at in the finished PDF: its objects have other numbers, and a hidden picture has no MCID.
    A picture on a page with text is no blank picture of autoclear's, and reading a scanned book's pages again would cost verify.py minutes. The list
    is there when it is empty too: autoclear tells a result that has it from an older one."""
    named = {obj(run, x['obj']).objgen: x['obj'] for x in plan.spec['elements']}
    hidden, pictures = set(), []
    for key in plan.done:
        tag = plan.targets[key][0]
        name = named.get(tag.objgen) if tag is not None else None
        if name is None:
            continue
        hidden.add(name)
        run.HIDDEN_RUNS.setdefault(tag.objgen, set()).add(key)  # lib/apply_captions.py: was all of it hidden?
        page = run.PL.pages[key[0] - 1]
        pictures += [
            {'obj': name, 'page': key[0], 'box': [round(float(i[side]), 2) for side in ('x0', 'top', 'x1', 'bottom')]}
            for i in (page.images if not page.chars else ())
            if (i.get('mcs'), i.get('mcid')) == key[1:]
        ]
    # the step may run again for one more picture: the first list stays
    run.log['artifact_elements'] = sorted({*(run.log.get('artifact_elements') or ()), *hidden})
    run.log['hidden_pictures'] = [*(run.log.get('hidden_pictures') or ()), *pictures]


def op_artifacts(run: ApplyRun, spec):
    """Hides what the work order names: tags one by one, then the lines its rules match, then untagged text. Everything is planned
    first (_Plan) and written at the end, so that a line is hidden whole or not at all."""
    plan = _Plan(spec)
    _list_tags(run, plan)
    plan.by_obj = {n.objgen: (n, par, ms) for n, par, ms in plan.elems}
    plan.targets = {}
    plan.target_rule = {}  # 70c A-report: run -> the index of the band rule that targeted it
    # 147b: run -> the tag it is taken out of; run (None: no rule's) -> its refusals in take()
    plan.released, plan.shared = ({}, {})

    for item in plan.spec.get('elements', []):
        _hide_named(run, plan, item)
    plan.owned_now = {pm for _, _, ms in plan.elems for pm in ms}
    # (page, stream, MCID) -> its owning entries of elems, in elems' order
    plan.elems_at = collections.defaultdict(list)
    for e_ in plan.elems:
        for pm in dict.fromkeys(e_[2]):
            plan.elems_at[pm].append(e_)
    plan.edges_ = {}

    # form objgen -> gone elements; page -> runs drawn by an artifacted form
    plan.forms_done, plan.form_mcids = ({}, collections.defaultdict(set))
    plan.form_rule = {}  # such a run -> the index of the rule that hides it
    plan.by_cache = {}

    # page -> MCIDs any band rule matches: a running head may need two rules
    plan.band_match = collections.defaultdict(set)
    # (rule index, page) -> the MCIDs that rule matches there, and those its exclusion leaves out
    plan.hits_of, plan.excluded_of = ({}, {})
    _match_band_rules(run, plan)

    plan.lines_on, plan.numbers_on = {}, {}

    plan.book_size = []

    plan.titles = _section_titles(run, plan)

    plan.later = {}

    plan.asked = []  # those lines: (the log's row, the runs, hidden in the PDF already)
    # the runs of the lines a person wants hidden after all: no label among them stays, and none is named
    plan.hide_again = set()
    plan.kept_by = []
    # the step runs again for a page picture that a person treats as text (lib/apply_artifacts.py): the lines are settled and listed already
    again = 'hidden_lines' in run.log and not spec.get('text_rules')
    if not again:
        _lines_chosen(run, plan)

    plan.titles.update(_made_headings(run, plan))
    # drawn by a form: that form isn't hidden as one
    plan.kept_forms = {k[1] for k, r in plan.titles.items() if r < 0 and k[1] is not None}

    for k in plan.titles:
        plan.band_match[k[0]].discard(k)  # no rule hides it, or counts on it to hide the rest of a line

    _add_missing_heads(run, plan)

    plan.guard = run.log.setdefault('text_rule_guard', [])
    plan.why_left = {}  # 70c A-report: (rule index, run) -> why a matched run was left visible
    plan.guarded = set()  # runs on a body line the line guard kept (listed, never counted)

    plan.before = len(run.log['rejected'])
    for ri, rule in enumerate(plan.spec.get('text_rules', [])):
        _apply_rule(run, plan, ri, rule)

    plan.all_hidden = []

    extra = {id(x) for x in run.log['rejected'][plan.before :]} if plan.added else set()
    plan.numbers = [] if again else _more_numbers(run, plan)
    _settle_numbers(run, plan)
    _say_left_whole(run, plan)
    odd = _name_odd_lines(run, plan)
    if not again:
        _log_hidden_lines(run, plan)
    _tidy_records(run, plan, extra)
    band_outcomes(
        run,
        plan.order,
        plan.targets,
        plan.target_rule,
        plan.why_left,
        plan.form_mcids,
        functools.partial(_in_band, run, plan),
        plan.guarded,
        functools.partial(_reach_of, run, plan),
        plan.owned_now,
        plan.titles,
        plan.lines_on,
        plan.number_runs,
    )
    _log_page_numbers(run, plan)
    _log_heads_added(run, plan)
    if odd:
        run.log['hidden_odd'] = odd
        odd_what, why = oddlines.named(odd, run.bind(PG))
        run.log['deferred'].append({'what': odd_what, 'why': why, 'pages': sorted({x['page'] for x in odd})})
    _clear_gone_tags(run, plan)
    _log_missed_orphans(run, plan)
    _write_streams(run, plan)
    # the tags named one by one whose content is hidden now: a result that lists none says nothing about them
    # (lib/autoclear.py reconcile)
    if plan.spec.get('elements'):
        _log_hidden_elements(run, plan)
    reindex(run)
    for rule in plan.spec.get('untagged', []):
        untagged_rule(run, rule)
    reindex(run)
