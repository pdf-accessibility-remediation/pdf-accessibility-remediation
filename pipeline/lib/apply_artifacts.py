"""apply_artifacts.py: text hidden from screen readers: running heads, page numbers and decoration, as the work order's rules name them.
The only step that edits page content on the work order's word.

    prove_numbers(run)               the page numbers that the book confirms, before any step
    op_artifacts(run, spec)          the step
    op_text_pages(run, spec)         a scanned page whose text a person asked for: its picture is hidden instead
"""

import collections, re, statistics

import pikepdf

from lib import (
    bandlines,
    bands,
    edgelines,
    gaptext,
    glyphtext,
    headgroups,
    inputrole,
    keeplines,
    keptscans,
    morenumbers,
    oddlines,
    pagenums,
    rulemisses,
    ruleowners,
    runheads,
    scantables,
    settings,
    tagfix,
    textpages,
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
    whole_lines,
)
from lib.apply_figures import page_scan_figure
from lib.apply_fonts import _inherited
from lib.apply_forms import form_of, form_run_why
from lib.apply_parts import HEADING_TYPES
from lib.apply_run import PG, ApplyRun, obj, ok, reject
from lib.apply_tables import SRC_SHA, approval_why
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
from lib.sections import excerpt
from lib.workorder_check import pages_named


def setup(run: ApplyRun) -> None:
    run.KEPT_RUNS = set()  # the runs of the lines a person kept readable (_nl_kept)
    # tags of a number a person kept readable: a paragraph, whatever the work order makes of them
    run.KEPT_AS_TEXT = set()
    run.MORE_HEADS = settings.not_off('APPLY_MORE_HEADS')
    run.HEADS_AT = []  # how far from its page's top each hidden running head stands (fix_contents_heads)
    run.PROVEN = {}  # the page numbers that the book confirms, worked out on the PDF as it came in (prove_numbers)
    run.MORE_NUMBERS = settings.not_off('APPLY_MORE_NUMBERS')
    run.FIGPAGES = {}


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


HEAD_ADDED = 'running head on a page no rule covers'


def prove_numbers(run: ApplyRun):
    """#227 (271r): before any step has hidden a line, so that a rule of the AI's never confirms another. Not on a remediated PDF that a person
    edited: what is hidden there was hidden by the last run, and stays so."""
    if (
        not run.MORE_NUMBERS
        or run.ROLE == 'handedit'
        and morenumbers.KEY not in run.wo
        and not inputrole.edited_original(run.SRC)
    ):
        return
    seen = {}

    def chain_of(p, sk, m):
        if (p, sk, m) not in seen:
            n = (
                run.owner.get((p, m))
                if sk is None
                else next((el for el, f in run.fowner.get((p, m)) or () if skey(f) == sk), None)
            )
            out = []
            while n is not None and is_elem(run, n) and n.objgen != run.st.objgen and len(out) < 200:
                out.append(mapped(run, S(n)))
                n = run.parent_of.get(n.objgen)
            seen[p, sk, m] = out or None
        return seen[p, sk, m]

    given = {i: str(p.label) for i, p in enumerate(run.pdf.pages, 1)} if '/PageLabels' in run.pdf.Root else None
    pages_ = [pagenums.edge_lines(run.PL.pages[p - 1], p, chain_of) for p in range(1, len(run.PL.pages) + 1)]
    run.CITED.update(pagenums.disputed({pg['page']: pagenums.edge_numbers_of(pg) for pg in pages_}, given))
    if run.CITED:
        run.log['label_says'] = {str(p): t for p, t in sorted(run.CITED.items())}
    ask = []
    run.PROVEN.update(
        pages=pages_, labels=given, numbers=pagenums.proof(pages_, given, len(run.PL.pages), ask)[0], ask=ask
    )


def op_artifacts(run: ApplyRun, spec):
    elems = []
    stack = [(k, run.st, None) for k in kids(run, run.st)]
    while stack:
        n, par, pg = stack.pop()
        if not is_elem(run, n):
            continue
        pg = run.pidx[n.Pg.objgen] if '/Pg' in n else pg
        for k in kids(run, n):
            if is_elem(run, k):
                stack.append((k, n, pg))
        elems.append((n, par, own_runs(run, n, pg)))  # (page, stream, MCID): page and form runs apart (#166)
    by_obj = {n.objgen: (n, par, ms) for n, par, ms in elems}
    targets = {}
    target_rule = {}  # 70c A-report: run -> the index of the band rule that targeted it
    # 147b: run -> the tag it is taken out of; run (None: no rule's) -> its refusals in take()
    released, shared = ({}, {})

    def take(n, par, ms, props, label, ri=None, at=None):
        """Targets element n's one run; returns why it can't (and rejects it), or None."""
        if len(ms) != 1 or len(kids(run, n)) != 1:
            rec = reject(
                run, f'artifact {label} {n.objgen}', 'element is not a single marked-content run', one_tag=True
            )
            shared.setdefault(None if ri is None else ms[0] if at is None else at, []).append(rec)
            return SHARED_TAG
        # #166: a form run only when it can be hidden in its form
        why = form_run_why(run, ms[0]) if ms[0][1] is not None else None
        if why:
            reject(run, f'artifact {label} {n.objgen}', why, one_tag=True)
            return why
        targets[ms[0]] = (n, par, props, label)
        if ri is not None:
            target_rule[ms[0]] = ri
        return None

    for item in spec.get('elements', []):
        o = obj(run, item['obj'])
        hit = by_obj.get(o.objgen)
        if hit is None:
            reject(run, f'artifact {item["obj"]}', 'not in the structure tree')
            continue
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
                continue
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
                continue
        take(
            *hit, pikepdf.Dictionary(Type=pikepdf.Name('/' + item.get('type', 'Layout'))), item.get('label', 'element')
        )
    owned_now = {pm for _, _, ms in elems for pm in ms}
    elems_at = collections.defaultdict(list)  # (page, stream, MCID) -> its owning entries of elems, in elems' order
    for e_ in elems:
        for pm in dict.fromkeys(e_[2]):
            elems_at[pm].append(e_)
    edges_ = {}

    def reach_of(band, top, pno):  # 137b Fix 1: lib/bands.py's one band area, from the visible page (CropBox)
        vt, vb = run.PL.pages[pno - 1].vis[1], run.PL.pages[pno - 1].vis[3]
        if pno not in edges_:
            edges_[pno] = bands.edge_tops(run.PL.pages[pno - 1].chars, vt, vb)
        return bands.reach(band, top, vt, vb, edges_[pno])

    def in_band(band, top, pno):
        return reach_of(band, top, pno) is not None

    # form objgen -> gone elements; page -> runs drawn by an artifacted form
    forms_done, form_mcids = ({}, collections.defaultdict(set))
    form_rule = {}  # such a run -> the index of the rule that hides it
    by_cache = {}

    def runs_by_cached(pno):
        if pno not in by_cache:
            by_cache[pno] = runs_by_key(run, pno)
        return by_cache[pno]

    def band_lines(pno, by, band, top_max, skip=()):
        """Multi-run visual lines in band ('top'/'bottom') clustered by vertical overlap (survey 5: split running heads)."""
        if band not in ('top', 'bottom'):
            return []
        items = []
        for m, cs in by.items():
            if m in skip or not any(c['text'].strip() for c in cs):
                continue
            top = min(c['top'] for c in cs)
            if top >= top_max or not in_band(band, top, pno):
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

    def rule_hits(rule, pno, by):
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
                and in_band(band, top, pno)
                and any(r.fullmatch(x) for r in rxs for x in (raw.strip(), norm_ws(raw), GT(run, cs)))
            ):
                out.add(m)
        for cl in band_lines(pno, by, band, top_max):
            if any(r.fullmatch(x) for r in rxs for x in cl['cands']):
                out.update(cl['ms'])
        kept = left_out(rule, pno, by, out)
        return out - kept, kept

    def left_out(rule, pno, by, hits):
        """The runs of these that make up a line the rule's exclusion leaves out ("(?!GATEWAY TO)"), drawn as several runs: each
        run, or the runs with a space between each two, may match on its own (187c item 1). The rule's own runs are asked too: a
        head beside a chapter's name that another rule reads is hidden as before."""
        rx, out = rule.get('regex', '.*'), set()
        if '(?!' not in rx:
            return out
        for cl in band_lines(pno, by, rule.get('band', 'any'), rule.get('top_max', 1e9)):
            own = [m for m in cl['ms'] if m in hits]
            if own and gaptext.excluded(rx, [GT(run, sorted((c for m in own for c in by[m]), key=lambda c: c['x0']))]):
                out.update(own)
        return out

    band_match = collections.defaultdict(set)  # page -> MCIDs any band rule matches: a running head may need two rules
    # (rule index, page) -> the MCIDs that rule matches there, and those its exclusion leaves out
    hits_of, excluded_of = ({}, {})
    for ri, rule in enumerate(spec.get('text_rules', [])):
        if rule.get('band', 'any') not in ('top', 'bottom'):
            continue
        for pno in pages_named(rule['pages']):
            hits_of[(ri, pno)], excluded_of[(ri, pno)] = rule_hits(rule, pno, runs_by_cached(pno))
            band_match[pno] |= hits_of[(ri, pno)]

    def line_blocker(pno, m, cs, allowed):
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

    lines_on, numbers_on = {}, {}

    def visible_lines(pno):
        if pno not in lines_on:
            lines_on[pno] = band_lines_of(run, pno)
        return lines_on[pno][0]

    def text_sizes(pno):
        """The type size of every letter that is still read on a page once the band rules have hidden their lines."""
        ks = band_match.get(pno) or ()
        return bandlines.letter_sizes(
            c
            for c in run.PL.pages[pno - 1].chars
            if c.get('tag') != 'Artifact' and (pno, c.get('mcs'), c.get('mcid')) not in ks
        )

    book_size = []

    def body_size(pno):
        """The usual type size of a page's text, or the book's for a page that holds nothing but the line (188r C2)."""
        sizes = text_sizes(pno)
        if sizes:
            return statistics.median(sizes)
        if not book_size:
            book_size.append(
                statistics.median([s for q in range(1, len(run.PL.pages) + 1) for s in text_sizes(q)] or [0])
            )
        return book_size[0]

    def section_titles():
        """#227 (187c item 2): {run: the rule that names it} for each whole line a band rule matches that is set as the section's
        title is, far larger than the rule's other lines and than the text (bandlines.outsized()). The title has the running
        head's words and place, so the pattern takes it too. A line that is an ordinary one for another rule is no title, nor is
        one of several such lines page after page: a part's larger running heads (192r F1, bandlines.in_a_row())."""
        found, usual_ = {}, set()
        for ri, rule in enumerate(spec.get('text_rules', [])):
            if rule.get('band', 'any') not in ('top', 'bottom') or rule.get('orphans'):
                continue  # what no tag owns is never read
            sizes, texts = {}, {}
            for pno in pages_named(rule['pages']):
                if not hits_of[(ri, pno)]:
                    continue
                for L in visible_lines(pno):
                    ks = tuple(L['keys'])
                    if L['untagged'] or not ks or not band_match[pno].issuperset(ks):
                        continue
                    own = bandlines.letter_sizes(
                        c for c in L['chars'] if (pno, c.get('mcs'), c.get('mcid')) in hits_of[(ri, pno)]
                    )
                    if len(own) >= bandlines.TITLE_LETTERS:
                        sizes[ks] = statistics.median(own)
                        # the whole line's: its number may be a run of its own
                        texts[ks] = GT(run, sorted(L['text_chars'], key=lambda c: c['x0']))
            big = bandlines.outsized(sizes, lambda ks: body_size(ks[0][0]))
            big -= bandlines.in_a_row({ks: (ks[0][0], sizes[ks], texts[ks]) for ks in big})
            for ks in big:
                found.setdefault(ks, ri)
            if len(sizes) > 1:
                usual_ |= sizes.keys() - big
        return {k: ri for ks, ri in found.items() if ks not in usual_ for k in ks}

    titles = section_titles()

    def lines_of(pno):
        visible_lines(pno)
        return lines_on[pno]

    def tags_of(ks):
        """The tags that hold these runs, and every tag above them."""
        out = {}
        for n in (e[0] for k in ks for e in elems_at.get(k, ())):
            while n is not None and is_elem(run, n) and n.objgen != run.st.objgen and n.objgen not in out:
                out[n.objgen] = n
                n = (by_obj.get(n.objgen) or (None, None))[1]
        return list(out.values())

    def type_after(n):
        """The tag's type once the work order's own decisions are made."""
        if 'made' not in later:
            later['made'] = {
                str(it.get('obj')): it.get('type') for it in run.wo.get('retype') or [] if isinstance(it, dict)
            } | {o: lv for o, (lv, _) in headgroups.retypes(run.wo).items()}
        return (
            later['made'].get(f'{n.objgen[0]} {n.objgen[1]}')
            or (run.wo.get('rolemap') or {}).get(S(n))
            or mapped(run, S(n))
        )

    later = {}

    def heading_after(ks):
        """as_text() wins over the work order's type."""
        return any(tag.objgen not in run.KEPT_AS_TEXT and type_after(tag) in HEADING_TYPES for tag in tags_of(ks))

    def as_text(ks):
        """A number a person kept is no heading, whatever the tagger or the work order makes of it: its own heading tag becomes a paragraph."""
        for n in tags_of(ks):
            if set(desc_runs(run, n, run.eff_pg.get(n.objgen))) <= set(ks):
                if type_after(n) in HEADING_TYPES:
                    n.S = pikepdf.Name('/P')
                    ok(run, 'kept line: a number, read as text')
                run.KEPT_AS_TEXT.add(n.objgen)

    asked = []  # those lines: (the log's row, the runs, hidden in the PDF already)
    # the runs of the lines a person wants hidden after all: no label among them stays, and none is named
    hide_again = set()
    kept_by = []
    for it, L, was in chosen_lines(run, lines_of):
        ks = L['keys'] if L else []
        row = {k: v for k, v in it.items() if k in keeplines.FIELDS}
        run.log.setdefault('lines_kept', []).append(row)
        row['found'] = bool(ks)
        if it.get('choice') == 'hide':
            hide_again.update(ks)
            asked.append((row, ks, was))
            continue
        if was or not ks or any(k in targets for k in ks):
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
        titles.update(dict.fromkeys(ks, KEPT))
        kept_by.append((it, L))
        run.KEPT_RUNS.update(ks)
        if keeplines.number_only(it['text']):
            as_text(ks)
        row['as'] = 'heading' if heading_after(ks) else 'text'

    def made_headings():
        """#227 (320): {run: MADE} for the lines a hiding rule matches in a tag that the work order makes a heading: the heading keeps its text.
        A line that is a running head or a page number (lib/topheads.py) is hidden all the same."""
        matched, out = collections.defaultdict(set), {}
        for (_ri, pno), ks in hits_of.items():
            if not spec['text_rules'][_ri].get('orphans'):
                matched[pno] |= ks
        heads = [
            (ms, {r[0] for r in ms})
            for n, _par, _own in elems
            if type_after(n) in HEADING_TYPES
            and (
                mapped(run, S(n)) not in HEADING_TYPES or f'{n.objgen[0]} {n.objgen[1]}' in later['made']
            )  # the tagger's own heading: only when the order names it (another level)
            and (
                ms := desc_runs(run, n, run.eff_pg.get(n.objgen))
            )  # its words may stand in a tag inside it, such as a Span or a Link
            and not any(r in targets or r in titles or r in hide_again for r in ms)
        ]
        on = {p for _ms, ps in heads for p in ps}
        for rule in spec.get('text_rules', []) if on else ():
            if rule.get('band', 'any') in ('top', 'bottom') or rule.get('orphans'):
                continue  # the first kind is in hits_of
            for pno in on.intersection(pages_named(rule['pages'])):
                matched[pno] |= rule_hits(rule, pno, runs_by_cached(pno))[0]
        heads = [ms for ms, _ps in heads if any(r in matched[r[0]] for r in ms)]
        if not heads:
            return out
        rows = collections.defaultdict(list)
        for pno, p in enumerate(run.PL.pages, 1):
            rows[pno] = edgelines.page_lines(p.chars, pno, p.vis, lambda sk, m: ()) + edgelines.hidden(
                p.chars, pno, p.vis
            )
        told = topheads.judge([x for xs in rows.values() for x in xs])
        for r in (r for ms in heads for r in ms):
            tops = [c['top'] for c in runs_by_cached(r[0]).get(r, ()) if c['text'].strip()]
            if topheads.of_tag(tops, rows[r[0]], told) not in ('running_head', 'page_number'):
                out[r] = MADE
        return out

    titles.update(made_headings())
    # drawn by a form: that form isn't hidden as one
    kept_forms = {k[1] for k, r in titles.items() if r < 0 and k[1] is not None}

    def kept_drawing(r):
        """This run is of a drawing that a line kept readable on another page is part of: why it is read here too, or None."""
        return SAME_DRAWING if r[1] is not None and r[1] in kept_forms else None

    def with_drawing(ri, ms_, text):
        """Runs of such a drawing on another page: they stay read, for the report under their rule, and nothing is left for a person."""
        run.log.setdefault('drawing_lines', []).append({'rule': ri + 1, 'page': ms_[0][0], 'text': norm_ws(text)})
        leave(ri, ms_, SAME_DRAWING)

    for k in titles:
        band_match[k[0]].discard(k)  # no rule hides it, or counts on it to hide the rest of a line

    def missing_heads(also=()):
        """#227 (224b H-1): the same running heads on pages no rule covers, as bandlines.more_heads() finds them among the top lines
        that are still read: [(the line, with its runs, why)]. What the AI or a person decided stands: a line that a rule's
        exclusion, or a rule the person took away, leaves out isn't asked, nor is one the work order makes a heading. also: runs of
        lines a person keeps readable, asked as if nobody had (every_line())."""
        rules, ai = spec.get('text_rules', []), ai_order(run)
        hidden, seen = [], []

        def read(L, pno):
            """The line as lib/bandlines.py compares it, or None: below the top band, or too few letters."""
            text = GT(run, sorted(L['text_chars'], key=lambda c: c['x0'])) if in_band('top', L['top'], pno) else ''
            return (
                bandlines.line(L['text_chars'], text, pno, L['top'] - run.PL.pages[pno - 1].vis[1])
                if sum(c.isalpha() for c in text) >= bandlines.TITLE_LETTERS
                else None
            )

        for pno in range(1, len(run.PL.pages) + 1):
            visible_lines(pno)
            hidden += [{**x, 'already': True} for L in lines_on[pno][1] if (x := read(L, pno))]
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
        for (_ri, p), ks in excluded_of.items():
            left[p] |= ks

        def heading(k):
            for e_ in elems_at.get(k, ()):
                while e_ is not None:
                    if e_[0].objgen in made or S(e_[0]) in styles:
                        return True
                    e_ = by_obj.get(e_[1].objgen)  # its parent; the tag tree's root has none
            return False

        for pno in range(1, len(run.PL.pages) + 1):
            lines, here = visible_lines(pno), None
            for i, L in enumerate(lines):
                ks = L['keys']
                if not in_band('top', L['top'], pno):
                    break
                if not ks or L['untagged'] or ks[0] in titles and ks[0] not in also or not (x := read(L, pno)):
                    continue
                x.update(under=len(lines) - i - 1, keys=ks)
                if band_match[pno].issuperset(ks):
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
                    not all(k in owned_now and k not in targets for k in ks)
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
        return bandlines.more_heads(seen, hidden, body_size)

    # each is hidden as a rule for its one line would hide it, with every check a rule has
    order, added = (spec, missing_heads())
    if not run.MORE_HEADS:
        added = []
    ROWS = len(order.get('text_rules', []))

    def rules_naming(page, line):
        """The numbers of the rules that match any of the line on its own page."""
        return [i for i in range(1, ROWS + 1) if not hits_of.get((i - 1, page), set()).isdisjoint(line['keys'])]

    # kept on a page no rule names
    unnamed = {key for it, line in kept_by if not rules_naming(it['page'], line) for key in line['keys']}
    kept_heads = set()  # which of them this step would have hidden
    if unnamed and run.MORE_HEADS:
        kept_heads = {key for head, _why in missing_heads(unnamed) for key in head['keys']} & unnamed
    if added:
        spec = {
            **order,
            'text_rules': order['text_rules']
            + [
                {
                    'label': HEAD_ADDED,
                    'regex': r'\s*'.join(re.escape(c) for c in x['text'] if not c.isspace()),
                    'pages': [x['page']] * 2,
                    'band': 'top',
                    'type': 'Pagination',
                    'subtype': 'Header',
                }
                for x, _why in added
            ],
        }
        for ri, (x, _why) in enumerate(added, ROWS):
            at = (ri, x['page'])
            hits_of[at], excluded_of[at] = rule_hits(spec['text_rules'][ri], x['page'], runs_by_cached(x['page']))
            band_match[x['page']] |= hits_of[at]

    def matched_numbers(pno):
        """The numbers any band rule matched on a page, raised ones aside, whatever else stands on their lines."""
        if pno not in numbers_on:
            ks = band_match.get(pno) or set()
            # a page past either end has none
            lines = [L for L in visible_lines(pno) if ks & set(L['keys'])] if ks else []
            numbers_on[pno] = {
                v for L in lines for v, runs, raised in line_numbers(pno, L) if runs <= ks and not raised
            }
        return numbers_on[pno]

    def furniture_line(pno, m, band):
        """#227 (172r): run m's line is a running head or page number although its tag also holds text that can't be hidden
        with it: it stands apart from the text, or a number on it goes on the page numbers matched on pages nearby. Such a line
        stays counted; any other is a body line with a note number on it, and so is a line apart from the text when the run is
        a raised number (a last line with a note number, above a wide space), or when the run is a number and none on the line
        goes on the numbers matched nearby (177r: "TABLE 8", a row of totals)."""
        L = next((x for x in visible_lines(pno) if m in x['keys']), None)
        if L is None:
            return True
        nums = line_numbers(pno, L)
        level = {v for v, _runs, raised in nums if not raised}
        near = [ns for q in range(pno - NUM_NEAR, pno + NUM_NEAR + 1) if q != pno and (ns := matched_numbers(q))]
        if sum(bool(level & ns) for ns in near) >= NUM_PAGES:
            return True
        if len(near) >= NUM_PAGES and runheads.value(''.join(c['text'] for c in runs_by_cached(pno)[m]).strip()):
            return False
        return stands_apart(L, visible_lines(pno), band == 'top') and not any(
            raised and m in runs for _v, runs, raised in nums
        )

    guard = run.log.setdefault('text_rule_guard', [])
    why_left = {}  # 70c A-report: (rule index, run) -> why a matched run was left visible
    guarded = set()  # runs on a body line the line guard kept (listed, never counted)

    def leave(ri, ms_, why):
        for r in ms_:
            why_left.setdefault((ri, r), why)

    before = len(run.log['rejected'])
    for ri, rule in enumerate(spec.get('text_rules', [])):
        if ri == ROWS:
            before = len(run.log['rejected'])  # what follows is no decision of the work order's
        rxs = gaptext.rule_patterns(rule.get('regex', '.*'))
        orphans = bool(rule.get('orphans'))  # as written, and with every space optional
        band = rule.get('band', 'any')
        label = rule.get('label', 'orphan rule' if orphans else 'text rule')
        matched = 0
        let = []
        props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Pagination')))
        if rule.get('subtype'):
            props.Subtype = pikepdf.Name('/' + rule['subtype'])
        for pno in pages_named(rule['pages']):
            by = runs_by_cached(pno)
            hit_on_page = set()
            not_its = excluded_of.get((ri, pno), ())
            if band == 'any':  # decoration drawn by a shared Form XObject (e.g. a junk text grid)
                for form in page_forms(run, pno, forms_done):
                    if form.objgen in forms_done:
                        form_mcids[pno] |= (
                            fk := {(pno, skey(form), m_) for m_ in form_runs(run, form, run.pages[pno - 1])}
                        )
                        form_rule.update(dict.fromkeys(fk, ri))
                        continue
                    if skey(form) in kept_forms:
                        continue
                    runs = {m: norm_ws(t) for m, t in form_runs(run, form, run.pages[pno - 1]).items()}
                    texts = [t for t in runs.values() if t]
                    if texts and all(any(r.fullmatch(t) for r in rxs) for t in texts):
                        forms_done[form.objgen] = artifact_form(run, form, props, label)
                        form_mcids[pno] |= {(pno, skey(form), m_) for m_ in runs}
                        form_rule.update({(pno, skey(form), m_): ri for m_ in runs})
                        matched += len(texts)
            for m, cs in by.items():
                raw = ''.join(c['text'] for c in cs)
                t = raw.strip()
                top = min(c['top'] for c in cs)
                cands = (t, norm_ws(raw), GT(run, cs))  # as found, spaces normalised, spaces from gaps
                if top >= rule.get('top_max', 1e9) or not any(r.fullmatch(x) for r in rxs for x in cands):
                    continue
                if not in_band(band, top, pno):
                    continue
                if titles.get(m) in (KEPT, MADE):
                    let.append(m)
                if (
                    m in form_mcids[pno]
                    or m in not_its
                    or m in titles
                    and (band in ('top', 'bottom') or titles[m] in (KEPT, MADE))
                ):
                    continue
                hit = [] if orphans else list(elems_at.get(m, ()))
                if band in ('top', 'bottom'):  # the rest of the line must be matched too (the run's own tag counts)
                    # but only those in the band
                    own = {
                        r
                        for _, _, ms_ in hit[:1]
                        for r in ms_
                        if r[0] == pno
                        and r in by  # its own tag's other runs count,
                        and in_band(band, min(c['top'] for c in by[r]), pno)
                    }
                    blocker = line_blocker(pno, m, cs, band_match[pno] | own)
                    # a tag that can't be hidden whole says nothing about its other runs on this line: a paragraph with a note
                    # number on its last line is no page number, however many of its runs stand in the band (#227, 172r)
                    if (
                        blocker is None
                        and own - band_match[pno]
                        and not (own == set(hit[0][2]) and len(kids(run, hit[0][0])) == len(own))
                    ):
                        blocker = line_blocker(pno, m, cs, band_match[pno])
                        if blocker is not None and furniture_line(pno, m, band):
                            blocker = None
                    if blocker is not None:
                        guard.append(
                            {'page': pno, 'rule': label, 'index': ri + 1, 'text': norm_ws(raw), 'line': blocker}
                        )
                        guarded.add(m)
                        continue
                    # review 04 M4: a line part of which is a matched form run that can't be hidden is held whole, so a
                    # running head is never half hidden (the page's half hidden, the form's half refused)
                    t0, b0 = min(c['top'] for c in cs), max(c['bottom'] for c in cs)
                    held = next(
                        (
                            r
                            for r in band_match[pno]
                            if r != m
                            and r[1] is not None
                            and r in by
                            and min(b0, max(c['bottom'] for c in by[r])) - max(t0, min(c['top'] for c in by[r])) > 0.05
                            and form_run_why(run, r)
                        ),
                        None,
                    )
                    if held is not None and kept_drawing(held):
                        let.append(m)
                        with_drawing(ri, [m, held], raw)
                        continue
                    if held is not None:  # 70c A-report: genuine furniture refused whole, counted (never a body line)
                        hw = f"part of its line is drawn inside a form that can't be changed: {form_run_why(run, held)}"
                        run.log.setdefault('text_rules_refused', []).append(
                            {'page': pno, 'rule': label, 'index': ri + 1, 'text': norm_ws(raw), 'why': hw}
                        )
                        leave(ri, [m, held], hw)
                        continue
                if m[1] is not None:  # #166: a run inside a form is hidden inside it, or refused (never counted
                    fwhy = form_run_why(run, m)  #   as matched when it can't be hidden)
                    if fwhy and kept_drawing(m):
                        let.append(m)
                        with_drawing(ri, [m], raw)
                        continue  # #227 (296r): nothing failed, a person chose it
                    if fwhy:
                        run.log.setdefault('text_rules_refused', []).append(
                            {'page': pno, 'rule': label, 'index': ri + 1, 'text': norm_ws(raw), 'why': fwhy}
                        )
                        leave(ri, [m], fwhy)
                        continue
                hit_on_page.add(m)
                if orphans:  # marked content that no tag-tree element owns
                    if m not in owned_now:
                        targets[m] = (None, None, props, label)
                        target_rule[m] = ri
                        matched += 1
                    else:
                        leave(ri, [m], 'a tag owns the run, and this rule is for runs no tag owns')
                    continue
                if len(hit) != 1:  # 70c (line 708): matched, but no single element to hide: counted as left visible
                    leave(ri, [m], 'no element owns the run' if not hit else 'the run is claimed by several elements')
                    continue
                n, par, ms = hit[0]
                if (
                    len(ms) > 1
                    and band != 'any'
                    and len(kids(run, n)) == len(ms)
                    and all(
                        r[0] == pno
                        and r in by
                        and r not in titles
                        and in_band(band, min(c['top'] for c in by[r]), pno)
                        and (r[1] is None or not form_run_why(run, r))
                        for r in ms
                    )
                ):
                    for pm in ms:
                        targets[pm] = (n, par, props, label)
                        target_rule[pm] = ri
                        hit_on_page.add(pm)  # a running head split into several runs, all in the band
                    matched += 1
                else:
                    tw = take(n, par, ms, props, label, ri, m)
                    if tw:
                        leave(ri, [m], tw)
                    else:
                        matched += 1
            # survey 5: running head split across runs
            for cl in band_lines(pno, by, band, rule.get('top_max', 1e9), skip=form_mcids[pno] | titles.keys()):
                if all(m in hit_on_page for m in cl['ms']) or any(m in not_its for m in cl['ms']):
                    continue
                if not any(r.fullmatch(x) for r in rxs for x in cl['cands']):
                    continue
                cl_set = set(cl['ms'])
                blocker = line_blocker(pno, None, cl['chars'], band_match[pno] | cl_set)
                if blocker is not None:
                    guard.append({'page': pno, 'rule': label, 'index': ri + 1, 'text': cl['text'], 'line': blocker})
                    guarded.update(cl['ms'])
                    continue
                held = next((m for m in cl['ms'] if m[1] is not None and form_run_why(run, m)), None)
                if held is not None and kept_drawing(held):
                    let += cl['ms']
                    with_drawing(ri, cl['ms'], cl['text'])
                    continue
                if held is not None:
                    run.log.setdefault('text_rules_refused', []).append(
                        {
                            'page': pno,
                            'rule': label,
                            'index': ri + 1,
                            'text': cl['text'],
                            'why': form_run_why(run, held),
                        }
                    )
                    leave(ri, cl['ms'], form_run_why(run, held))
                    continue
                if orphans:
                    if all(m not in owned_now for m in cl['ms']):
                        for m in cl['ms']:
                            targets[m] = (None, None, props, label)
                            target_rule[m] = ri
                            hit_on_page.add(m)
                        matched += 1
                    else:
                        leave(ri, cl['ms'], 'a tag owns part of the line, and this rule is for runs no tag owns')
                    continue
                hits_l = [list(elems_at.get(m, ())) for m in cl['ms']]
                if any(len(h) != 1 for h in hits_l):  # 70c (line 708): counted as left visible, with the reason
                    leave(
                        ri,
                        cl['ms'],
                        'part of the line belongs to no element'
                        if any(not h for h in hits_l)
                        else 'part of the line is claimed by several elements',
                    )
                    continue
                uniq_tags = {h[0][0].objgen: h[0] for h in hits_l}
                if all(
                    len(kids(run, n_)) == len(ms_)
                    and all(
                        r[0] == pno
                        and r in by
                        and in_band(band, min(c['top'] for c in by[r]), pno)
                        and (r[1] is None or not form_run_why(run, r))
                        and (r in cl_set or r in band_match[pno])
                        for r in ms_
                    )
                    for n_, par_, ms_ in uniq_tags.values()
                ):
                    for n_, par_, ms_ in uniq_tags.values():
                        for pm in ms_:
                            targets[pm] = (n_, par_, props, label)
                            target_rule[pm] = ri
                            hit_on_page.add(pm)
                    matched += 1
                else:  # 70c A-report: the line's tags hold more than its matched runs
                    leave(ri, cl['ms'], 'the line is split across tags that also hold other runs')
        if band in ('top', 'bottom'):
            continue  # 70c A-report: judged below, page by page, once every rule is planned
        rh_lbl = topics.clean_rh_label(label)
        rh_has = topics.has_rh_words(rh_lbl)
        # review 04 M4: it did match
        if matched == 0 and any(x['rule'] == label for x in run.log.get('text_rules_refused') or []):
            if not rh_lbl:
                run.log['deferred'].append(
                    {
                        'what': f'running heads could not be hidden on {rule_pages(run, rule["pages"])}',
                        'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                        'pages': list(pages_named(rule['pages'])),
                    }
                )
            elif rh_has:
                run.log['deferred'].append(
                    {
                        'what': f'"{rh_lbl}" could not be hidden on {rule_pages(run, rule["pages"])}',
                        'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                        'pages': list(pages_named(rule['pages'])),
                    }
                )
            else:
                run.log['deferred'].append(
                    {
                        'what': f'running head "{rh_lbl}" could not be hidden on {rule_pages(run, rule["pages"])}',
                        'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                        'pages': list(pages_named(rule['pages'])),
                    }
                )
        elif matched == 0 and let:
            # 249r: it did match
            run.log.setdefault('rules_kept', []).append(
                {
                    'rule': ri + 1,
                    'label': label,
                    'pages': sorted({m[0] for m in let}),
                    **(
                        {}
                        if any(
                            titles.get(m) == KEPT
                            or titles.get(m) is None
                            and any(r == KEPT and k[1] == m[1] for k, r in titles.items())
                            for m in let
                        )
                        else {'made': True}
                    ),
                }
            )
        # one entry for every rule with this label; its running heads still read are counted there, once
        # (structrows)
        elif matched == 0:
            rulemisses.add(
                run.log['deferred'],
                rh_lbl,
                ri + 1,
                pages_named(rule['pages']),
                rule_pages(run, rule['pages']),
                run.bind(pages_text),
            )

    def more_numbers():
        """#227 (271b part 1): the page numbers that the book confirms (PROVEN), for whole_lines() to hide with the rule nearest to each: the one whose
        pattern takes it, then the one for its edge, then by pages. Without a review every one; after a review only those a person saw and approved.
        Without such a rule, and for the numbers of PROVEN's `ask`, only a person hides them (part 2): each is a row of a `group`, `sure` (the book
        confirms it) or `unsure`, offered until they choose."""
        rules = [
            (i, r, gaptext.rule_patterns(r.get('regex', '.*')), list(pages_named(r['pages'])))
            for i, r in enumerate(order.get('text_rules', []))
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
            L = next((x for x in visible_lines(pno) if set(x['keys']) == ks), None)
            if any(titles.get(k) == KEPT for k in ks):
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
            if takes and r['band'] == c['zone'] and L and in_band(r['band'], L['top'], pno):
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
                if not titles.keys().isdisjoint(ks)
                else 'it is in a heading'
                if heading_after(ks)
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

    def naming(pno, L):
        """The numbers of the work order's rules that match everything printed on line L."""
        runs = {(pno, c.get('mcs'), c.get('mcid')) for c in L['text_chars'] if c['text'].strip()}
        found = []
        for number, rule in enumerate(order.get('text_rules', []), 1):
            if not runs or rule.get('orphans') or pno not in pages_named(rule['pages']):
                continue
            at = (number - 1, pno)
            hits = hits_of[at] if at in hits_of else rule_hits(rule, pno, runs_by_cached(pno))[0]
            if runs <= hits:
                found.append(number)
        return found

    def rules_taking(page, line, edge):
        """The numbers of the rules whose pattern and edge fit the line, whatever pages they name."""
        found = []
        for number, rule in enumerate(order.get('text_rules', []), 1):
            if (
                rule.get('orphans')
                or (rule.get('band') or 'any') not in (edge, 'any')
                or not pages_named(rule['pages'])
            ):
                continue
            if set(line['keys']) <= rule_hits(rule, page, runs_by_cached(page))[0]:
                found.append(number)
        return found

    def name_odd_lines():
        """#227: the hidden lines that look like neither a running head nor a page number (lib/oddlines.py), for a person to check. The
        label of a chapter or part among them stays readable: it is taken out of the lines to hide, when it can be by itself."""
        if not target_rule and not form_rule:
            return []
        hidden, others, labels = hidden_lines(run, targets, target_rule, form_rule, lines_of)
        out = []
        if run.ROLE == 'original':  # the publisher's own tags; a scan's headings are the automatic tagger's guess
            for x in hidden:
                x['heading'] = any(mapped(run, S(n)) in HEADING_TYPES for n in tags_of(x['L']['keys']))
        all_hidden.extend(hidden)
        for x, why in oddlines.strangers(hidden, others, labels):
            ks = x['L']['keys']
            row = {**line_row(x), 'why': why, **({'rule': x['rule']} if x['rule'] <= ROWS else {'added': True})}
            all_ = row['text']
            if not hide_again.isdisjoint(ks):
                continue
            if not row.get('untagged') and all_ == x['text'] and oddlines.stays(x, hidden + others) and set_free(ks):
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

    all_hidden = []

    def line_row(x):
        """A line of the page as the review page shows it: `part`, when only that is hidden, and what the line is read as when a person keeps it."""
        ks, all_ = x['L']['keys'], line_words(run, x['L'])
        return {
            'page': x['page'],
            'text': all_,
            'edge': x['edge'],
            'at': round(x['at'], 1),
            **({'part': x['text']} if re.sub(r'\s', '', all_) != re.sub(r'\s', '', x['text']) else {}),
            **({'untagged': True} if x['L']['untagged'] or any(not elems_at.get(k) for k in ks) else {}),
            'as': 'heading' if not keeplines.number_only(all_) and heading_after(ks) else 'text',
        }

    def every_line():
        """#227 (296): every line that a rule hides, for the list on its card (`card`: the rule's number), with those a person's choice keeps
        readable. A running head on a page no rule covers, hidden or kept, stands with the rule that hides the same one. The numbers of more_numbers() have a list of their own."""
        rules = order.get('text_rules', [])[:ROWS]
        pages_of = [list(pages_named(r['pages'])) for r in rules]
        mine = lambda x: [k for k in x['L']['keys'] if k in target_rule or k in form_rule]
        rows = [x for x in all_hidden if not (ks := mine(x)) or not number_runs.issuperset(ks)]
        by = {x['letters']: x['rule'] for x in reversed(rows) if x['letters'] and x['rule'] <= ROWS}
        for x in rows:
            n = (
                x['rule']
                if x['rule'] <= ROWS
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
                yield {**line_row(x), 'card': n, **({'added': True} if x['rule'] > ROWS else {})}
        # the other heads are hidden in the edited copy already, so there only a rule's pattern says whose
        # line this is
        edited = run.ROLE == 'handedit'
        for it, line in kept_by:
            page = it['page']
            edge, at = line_place(run, page, line)
            row = {'page': page, 'L': line, 'text': line_words(run, line), 'edge': edge, 'at': at}
            named, alike, taking = rules_naming(page, line), [], []
            a_head = not kept_heads.isdisjoint(line['keys'])
            if not named and a_head:
                letters = bandlines.line(line['text_chars'], row['text'], page, at)['letters']
                alike = sorted({x['rule'] for x in rows if letters and x['letters'] == letters and x['rule'] <= ROWS})
            if not named and (a_head or edited):
                taking = rules_taking(page, line, edge)
            card = ruleowners.card_of_kept(named, alike, taking, edited)
            if card:
                yield {**line_row(row), 'card': card, **({} if named else {'added': True})}

    def set_free(ks):
        """These runs are not hidden after all, if that changes no other line: a tag that goes whole must hold nothing else."""
        if any(k not in targets or k not in target_rule for k in ks):
            return False
        tags = {targets[k][0].objgen for k in ks if targets[k][0] is not None}
        others_ = [k for k, t in targets.items() if k not in ks and t[0] is not None and t[0].objgen in tags]
        if any(k not in number_runs or by_obj[elems_at[k][0][0].objgen][2] == [k] for k in others_):
            return False
        for k in others_:
            targets[k] = (None, None, *targets[k][2:])
            released[k] = elems_at[k][0][0]  # a page number leaves the label's tag, which stays
        for k in ks:
            del targets[k], target_rule[k]
            released.pop(k, None)
            titles[k] = LABEL_KEPT
        return True

    extra = {id(x) for x in run.log['rejected'][before:]} if added else set()
    numbers = more_numbers()
    whole_lines(
        run,
        spec,
        by_obj,
        elems_at,
        targets,
        target_rule,
        why_left,
        in_band,
        band_match,
        guard,
        guarded,
        released,
        [x for x in numbers if not x['why'] and (x.get('group') or not x.get('offered'))],
    )
    number_runs = set().union(*(x['runs'] for x in numbers if x.get('runs')))
    for x in numbers:  # named with the rule that hides it, for a person who rejects that rule
        if x.get('by_rule') and (n := min(target_rule.get(k, ROWS) for k in x['L']['keys']) + 1) <= ROWS:
            x['row']['rule'] = n
    # nothing to offer: it can't be hidden
    numbers = [
        x
        for x in numbers
        if not (x.get('group') and x.get('offered') and (x['why'] or x.get('by_rule') and not x['row']['rule']))
    ]
    for x in numbers:
        if x.get('L') and not x.get('runs') and set(targets).issuperset(x['L']['keys']):
            x.update(by_rule=True, why=None)  # hidden by the rule, whatever was chosen
    for x in numbers:
        hiding = (
            min((target_rule.get(key, ROWS) for key in x['L']['keys']), default=ROWS) + 1
            if x.get('by_rule')
            else ROWS + 1
        )
        if hiding > ROWS:
            continue
        covering = ruleowners.all_covering(hiding, naming(x['pno'], x['L']))
        if len(covering) > 1:  # with one of them rejected, the others still hide the number
            x['row']['rules'] = covering
    odd = name_odd_lines()
    for row, ks, was in asked:  # no rule names the line any more (rejected, or changed): the choice alone hides nothing
        if ks and not was and not all(k in targets or k in form_rule for k in ks):
            row['read'] = True
    run.log['hidden_lines'] = sorted(every_line(), key=lambda x: (x['page'], x['edge'] == 'bottom', x['at']))
    settled = targets.keys() | {k for k, r in titles.items() if r < 0}
    # refused by its tag, then hidden with its line, by whatever rule
    drop = {id(x) for k, xs in shared.items() if k in settled for x in xs}
    # one record for two runs: kept while one of them is still read
    drop -= {id(x) for k, xs in shared.items() if k not in settled for x in xs}
    drop |= extra
    # or path (154r F1): not a decision that wasn't applied
    run.log['rejected'][:] = [x for x in run.log['rejected'] if id(x) not in drop]
    if added:  # listed on their own: they have no number among the work order's rules
        for name in ('text_rule_guard', 'text_rules_refused'):
            if name in run.log:
                run.log[name][:] = [x for x in run.log[name] if x['index'] <= ROWS]
        heading_ = {
            n
            for x in run.log.get('band_lines_released') or []
            if x.get('heading') and not x.get('heading_removed')
            for n in x['rules']
        }
        for x in (run.log.get('band_lines_closed') or []) + (run.log.get('band_lines_released') or []):
            if any(n > ROWS for n in x['rules']):
                x['rules'] = [n for n in x['rules'] if n <= ROWS]
                x['added'] = True
        why_left = {k: w for k, w in why_left.items() if k[0] < ROWS}
    band_outcomes(
        run,
        order,
        targets,
        target_rule,
        why_left,
        form_mcids,
        in_band,
        guarded,
        reach_of,
        owned_now,
        titles,
        lines_on,
        number_runs,
    )
    if numbers:
        said = {'added': [], 'by_rule': [], 'left': [], 'offered': []}
        for x in numbers:
            said[
                'added'
                if x.get('runs')
                else 'by_rule'
                if x.get('by_rule')
                else 'offered'
                if x.get('offered')
                else 'left'
            ].append({**x['row'], **({'why': x['why']} if x['why'] else {})})
        told = [x for x in numbers if x.get('c') and (x.get('runs') or x.get('by_rule') or x.get('offered'))]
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
        rule_specs = ruleowners.specs(order.get('text_rules', []), said['by_rule'])
        if rule_specs:
            run.log['page_numbers']['rule_specs'] = rule_specs
    if added:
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
                **({} if all(k in targets for k in x['keys']) else {'read': True}),
                **({'heading': True} if n in heading_ else {}),
            }
            for n, (x, why) in enumerate(added, ROWS + 1)
            if titles.get(x['keys'][0], 0) >= 0
        ]
        run.log['heads_added'] = sorted(
            (x for x in heads_ if not x.get('read') or (x['page'], x['text']) not in told), key=lambda x: x['page']
        )
    if odd:
        run.log['hidden_odd'] = odd
        odd_what, why = oddlines.named(odd, run.bind(PG))
        run.log['deferred'].append({'what': odd_what, 'why': why, 'pages': sorted({x['page'] for x in odd})})
    gone = set().union(*forms_done.values()) if forms_done else set()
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
    for rule in spec.get('text_rules', []):  # report orphan runs a rule's band covered but its regex missed
        if not rule.get('orphans') or rule.get('band', 'any') == 'any':
            continue
        missed = []
        for pno in pages_named(rule['pages']):
            H = float(run.PL.pages[pno - 1].height)
            by = runs_by_key(run, pno, keep=lambda k: k not in owned_now)
            for m, cs in by.items():
                # 137b: the same area as the rules
                if in_band(rule['band'], min(c['top'] for c in cs), pno) and m not in targets:
                    missed.append((pno, excerpt(''.join(c['text'] for c in cs))))
        if missed:
            run.log['deferred'].append(
                {
                    'what': f'{len(missed)} orphan runs in the {rule["band"]} band were not matched by rule "{rule.get("label")}"',
                    'why': 'still unreachable: ' + '; '.join(f'{PG(run, p)} "{t}"' for p, t in missed),
                }
            )
    by_stream = collections.defaultdict(set)  # (page, stream) -> MCIDs: the page's own content, or one form (#166)
    for pg, sk, m in targets:
        by_stream[(pg, sk)].add(m)
    # leave_par: parent objgen -> (parent, the tags that leave it): each parent's kids are written once, at the
    # end
    done, leave_par = ([], {})
    try:
        for (pg, sk), ms in sorted(by_stream.items(), key=lambda kv: (kv[0][0], kv[0][1] is not None, str(kv[0][1]))):
            if sk is None:
                owner_, arr = run.pages[pg - 1], pt_arr(run, pg)
            else:
                owner_ = form_of(run, pg, sk)
                why = 'text inside a form that was not read' if owner_ is None else None
                if why:
                    for m in ms:
                        reject(run, f'artifact {PG(run, pg)} mcid {m}', why)
                    continue
                arr = pt_form_arr(run, owner_)
            out, hit = [], set()
            ores = (_inherited(owner_, '/Resources') or {}) if sk is None else owner_.get('/Resources')
            for ins in _parsed(run, owner_):
                # named too (H1)
                m_ = (
                    tagfix.bdc_mcid(ins.operands, ores)
                    if str(ins.operator) == 'BDC' and len(ins.operands) == 2
                    else None
                )
                if m_ is not None and m_ in ms and m_ not in hit:
                    m = m_
                    out.append(
                        pikepdf.ContentStreamInstruction(
                            [pikepdf.Name('/Artifact'), targets[(pg, sk, m)][2]], pikepdf.Operator('BDC')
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
                continue
            if sk is None:
                owner_.obj.Contents = run.pdf.make_stream(pikepdf.unparse_content_stream(out))
            else:
                owner_.write(pikepdf.unparse_content_stream(out))
                run._FINS.pop(owner_.objgen, None)
                run._FBYTES.pop(owner_.objgen, None)
            for m in hit:
                n, par, props, label = targets[(pg, sk, m)]
                if n is not None and (0, 0) in (n.objgen, par.objgen):
                    set_kids(run, par, without(kids(run, par), n))
                elif n is not None:
                    leave_par.setdefault(par.objgen, (par, set()))[1].add(n.objgen)
                elif (pg, sk, m) in released:  # 147b: only this run leaves its tag; the tag keeps its other text
                    n = released[(pg, sk, m)]
                    set_kids(
                        run,
                        n,
                        [
                            k
                            for k in kids(run, n)
                            if is_elem(run, k) or run_of(run, k, run.eff_pg.get(n.objgen)) != (pg, sk, m)
                        ],
                    )
                if arr is not None and m < len(arr):
                    arr[m] = None
                ok(run, f'artifact: "{label}"' if sk is None else f'artifact: "{label}" (inside a form)')
                done.append((pg, sk, m))
    finally:
        for par, ns in leave_par.values():
            set_kids(run, par, [k for k in kids(run, par) if getattr(k, 'objgen', None) not in ns])
    for pg, sk, m in done:  # the reader now sees these as artifacts too
        for c in run.RI.chars_at(pg, sk, m):
            c['mcid'] = None
            c['tag'] = 'Artifact'
        if sk is None or not any(c['mcid'] == m for c in run.RI.chars_at(pg, None, m)):
            run._HIDDEN.add((pg, m))
        run.RI.touch(pg)
    # the tags named one by one whose content is hidden now: a result that lists none says nothing about them
    # (lib/autoclear.py reconcile)
    if spec.get('elements'):
        hidden_ = {targets[k][0].objgen for k in done if targets[k][0] is not None}
        run.log['artifact_elements'] = sorted(
            {x['obj'] for x in spec['elements'] if obj(run, x['obj']).objgen in hidden_}
        )
    reindex(run)
    for rule in spec.get('untagged', []):
        untagged_rule(run, rule)
    reindex(run)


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
            inside = lambda c: any(
                b[0] - 2 <= c['x0'] and c['x1'] <= b[2] + 2 and b[1] - 2 <= c['top'] and c['bottom'] <= b[3] + 2
                for _, b in boxes
            )
            out = [c for c in U if not inside(c)]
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


def op_text_pages(run: ApplyRun, spec):
    """Page pictures a person treats as the text they show (lib/textpages.py): the Figure becomes decoration, and the page's own text is what is read.
    Its words are counted again here, after the steps that hide text: too few left, and the picture stays."""
    res = run.log['text_pages'] = {'as_text': [], 'refused': []}
    for it in spec:
        o = it.get('offer') if isinstance(it, dict) else None
        pno = o.get('page') if isinstance(o, dict) else None
        what = f'page treated as text, {PG(run, pno)}'

        def no(why):
            reject(run, what, why)
            res['refused'].append({'page': pno, 'why': why})

        why = approval_why(run, it, textpages.sha)
        if why:
            no(why)
            continue
        reindex(run)
        n = obj(run, o['obj'])
        if (
            it.get('obj') != o['obj']
            or not is_elem(run, n)
            or mapped(run, S(n)) != 'Figure'
            or run.eff_pg.get(n.objgen) != pno
        ):
            no('its picture is no longer in the tag tree')
            continue
        told = {
            (sk or 0, m)
            for e, _ in all_elems(run)
            if mapped(run, S(e)) != 'Figure'
            for p, sk, m in own_runs(run, e, run.eff_pg.get(e.objgen))
            if p == pno
        }
        why = textpages.still_text(
            textpages.reached(scantables.page_words(run.PL.pages[pno - 1].chars, run.PL.pages[pno - 1].vis), told)[0], o
        )
        if why:
            no(why.rstrip('.'))
            continue
        op_artifacts(
            run,
            {
                'elements': [
                    {
                        'obj': o['obj'],
                        'type': 'Layout',
                        'label': 'page picture treated as text by a person',
                        'why': 'approved in review',
                    }
                ]
            },
        )
        if n.objgen in run.parent_of:
            no('its picture could not be taken out')
            continue
        res['as_text'].append(
            {'page': pno, 'obj': o['obj'], **it['approved'], **({'restored': True} if o.get('restored') else {})}
        )
        if o.get('restored') and isinstance(run.wo.get('alt'), list):
            # no picture left to describe
            run.wo['alt'] = [x for x in run.wo['alt'] if not isinstance(x, dict) or x.get('obj') != o['obj']]


def restored_text_pages(run: ApplyRun):
    """#227, B1.1-6: the pages whose OCR text was put back and whose picture shows only that text, as entries of op_text_pages: the same step, the same second look."""
    out = []
    for pno, r in run.RESTORED_PAGES.items():
        if r.get('picture') != 'only_text':
            continue
        if not r['figure']:
            reject(
                run,
                f'page treated as text, {PG(run, pno)}',
                'its picture could not be told from other pictures on the page',
            )
            continue
        o = {'obj': r['figure'], 'page': pno, 'text_words': r['words'], 'source': SRC_SHA(run), 'restored': True}
        out.append(
            {
                'obj': r['figure'],
                'offer': o,
                'sha': textpages.sha(o),
                'approved': {'by': r.get('reviewer'), 'date': r.get('recorded'), 'session': r.get('session')},
            }
        )
    return out
