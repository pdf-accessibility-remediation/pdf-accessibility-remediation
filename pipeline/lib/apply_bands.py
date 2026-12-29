"""apply_bands.py: the lines at the top and bottom of a page that a hiding rule names: which runs belong to a line, and what is said of a
line that stays.

    band_lines_of(run, page)         the page's lines, each with its runs
    band_outcomes(run, …)            what became of each rule's lines, for review.md
"""

import collections, itertools, re

from lib import bandlines, gaptext, langjoin, runheads, structrows, topics
from lib.apply_run import PGR, ApplyRun
from lib.apply_text import GT
from lib.apply_tree import norm_ws
from lib.sections import excerpt
from lib.workorder_check import pages_named


def pages_text(run: ApplyRun, ps):
    """PDF page numbers as runs: "PDF 3, PDF 5–9" (PGR's wording for each run)."""
    ps, out, i = sorted(set(ps)), [], 0
    while i < len(ps):
        j = i
        while j + 1 < len(ps) and ps[j + 1] == ps[j] + 1:
            j += 1
        out.append(PGR(run, ps[i], ps[j]))
        i = j + 1
    return ', '.join(out)


def band_lines_of(run: ApplyRun, pno):
    """70c: (visible lines, artifact lines) of page pno, the characters clustered by vertical overlap, whitespace left out (as
    the band rules see a line). Each line: {top, chars, keys (its marked runs, page and form apart), untagged (a visible
    character in no marked content)}."""
    vis, art = [], []
    for c in sorted((c for c in run.PL.pages[pno - 1].chars if c['text'].strip()), key=lambda c: (c['top'], c['x0'])):
        L = art if c.get('tag') == 'Artifact' else vis
        if L and min(L[-1]['bot'], c['bottom']) - max(L[-1]['top'], c['top']) > 0.05:
            x = L[-1]
            x['chars'].append(c)
            x['top'] = min(x['top'], c['top'])
            x['bot'] = max(x['bot'], c['bottom'])
        else:
            L.append({'top': c['top'], 'bot': c['bottom'], 'chars': [c]})
    for x in vis + art:
        x['keys'] = list(dict.fromkeys((pno, c.get('mcs'), c['mcid']) for c in x['chars'] if c.get('mcid') is not None))
    for x in vis:
        x['untagged'] = any(c.get('mcid') is None for c in x['chars'])
    for x in art:
        x['untagged'] = False
    # the spaces between a line's glyphs, for its text only
    sp = [c for c in run.PL.pages[pno - 1].chars if not c['text'].strip()]
    for xs, art_ in ((vis, False), (art, True)):
        for x in xs:
            x0, x1 = min(c['x0'] for c in x['chars']), max(c['x1'] for c in x['chars'])
            x['text_chars'] = x['chars'] + [
                c
                for c in sp
                if x0 < c['x0'] < x1
                and (c.get('tag') == 'Artifact') == art_
                and min(x['bot'], c['bottom']) - max(x['top'], c['top']) > 0.05
            ]
    return vis, art


def stands_apart(L, lines, top):
    """The line is farther from the next line on the text's side than the page's lines usually are from each other: a
    paragraph's own first or last line (a year alone on it) is not."""
    tops = sorted(x['top'] for x in lines)
    steps = sorted(b - a for a, b in zip(tops[1:-1], tops[2:-1]))
    near = (
        min((x for x in lines if x['top'] > L['top']), key=lambda x: x['top'], default=None)
        if top
        else max((x for x in lines if x['top'] < L['top']), key=lambda x: x['top'], default=None)
    )
    if near is None:
        return True
    a, b = (L, near) if top else (near, L)
    return (
        b['top'] - a['top'] > 1.1 * steps[len(steps) // 2]
        if len(steps) > 2
        else b['top'] - a['bot'] > 0.5 * (L['bot'] - L['top'])
    )


NOTE_NEAR = 3  # how near a raised number is to a letter to be its note number, in the letter's size


def line_numbers(pno, L):
    """The numbers on line L that could be its page's number: [(its kind, arabic or roman, and how far it is from the page's
    place in the file; its runs; raised?)]. They are the word at either end of the line and any number that fills its own runs
    (OCR can draw each digit in a run of its own: the digits side by side are one number). A raised one near a letter looks
    like a note number."""

    def key(c):
        return (pno, c.get('mcs'), c.get('mcid'))

    cs = sorted(L['text_chars'], key=lambda c: c['x0'])
    words, in_run = [], collections.Counter()
    for c, brk in zip(*gaptext.breaks(cs)):
        if brk or not c['text'].strip() or not words:
            words.append([])
        if c['text'].strip():
            words[-1].append(c)
            in_run[key(c)] += 1
    words = [w for w in words if any(c['text'].isalnum() for c in w)]
    parts = [
        list(g) for w in words for digit, g in itertools.groupby(w, key=lambda c: c['text'].isdigit()) if digit
    ] + words[1:-1]
    parts = [w for w in parts if len(w) == sum(in_run[k] for k in {key(c) for c in w})]
    out = []
    for w in words[:1] + words[-1:] + parts:
        v = runheads.value(''.join(c['text'] for c in w))
        if not v:
            continue
        x0, x1 = w[0]['x0'], w[-1]['x1']
        mine = {id(c) for c in w}
        gap, near = min(
            ((max(x0 - c['x1'], c['x0'] - x1), c) for c in L['chars'] if id(c) not in mine and c['text'].isalpha()),
            key=lambda g: g[0],
            default=(None, None),
        )
        size = near and (near.get('size') or 1)
        out.append(
            (
                (v[0], v[1] - pno),
                {key(c) for c in w},
                near is not None
                and gap < NOTE_NEAR * size
                and w[0]['bottom'] < near['bottom'] - langjoin.NOTE_RISE * size,
            )
        )
    return out


WITHDRAWN = 'part of the line is in another tag, so the whole line stays visible'  # a target given up, all or none


SHARED_TAG = 'its tag holds other text too'


# 149r M2: a lone number needs this many pages, within this many each way, numbered in its sequence
NUM_PAGES, NUM_NEAR = (2, 8)


def band_outcomes(
    run: ApplyRun,
    spec,
    targets,
    target_rule,
    why_left,
    form_mcids,
    in_band,
    guarded=frozenset(),
    reach_of=None,
    owned=None,
    titles=None,
    lines_on=None,
    numbers=frozenset(),
):
    """70c A-report (64c section 2, 69a section 4): what each top or bottom band rule did, page by page, judged from the
    evidence once every rule is planned and before any page changes. Writes log['band_rules'] (one entry per rule, keyed by
    its 1-based index in the order's text rules) and one counted executor deferral per rule that left a line it matched
    visible, or that hid nothing while other text stands visible in its band. A line is:
      hidden          every run on it is a target of this rule (a line another rule hides is that rule's);
      already hidden  every glyph of a line the rule matches is an artifact in this run's input: positive evidence;
      its part        the rule hid its runs of a line (or they were kept visible with the whole line, all or none) whose
                      other runs another rule matched and could not hide: that rule counts the line, so it is counted once;
      left visible    the rule matches the whole line, but it stays readable, with the reason recorded where it was
                      refused (or "half hidden" when only part of it is a target), counted;
    and a page with none of these "matched nothing". A matched run on a body line (the line guard) is listed, never counted:
    it is no page furniture. 137b: a line hidden only because it is the page's first (last) line inside lib/bands.py's wider
    area, not inside the fixed 70 pt (60 pt), is also listed under 'zone' (page and text), for a person to check; not counted.
    owned: the runs a tag owns. #227: with it, a rule's lines on pages outside its range are listed too (off_range()).
    titles: the runs of the lines kept as the section's title, each with its rule: under 'titles' there, and nowhere else.
    lines_on: {page: band_lines_of(page)} for the pages read already.
    numbers: the runs of the page numbers hidden because the book confirms them: no rule hid them, and none left them visible."""
    # titles: also the lines KEPT, LABEL_KEPT and MADE keep readable
    cache, out, titles = (lines_on if lines_on is not None else {}, [], titles or {})
    pats = [gaptext.rule_patterns(r.get('regex', '.*')) for r in spec.get('text_rules', [])]
    hid = collections.defaultdict(list)  # rule -> the lines it hid, as lib/bandlines.py reads them
    left_by = collections.defaultdict(set)  # run -> the rules that matched it and could not hide it
    for r_, k_ in why_left:
        left_by[k_].add(r_)

    def forms_of(cs):
        cs = sorted(cs, key=lambda c: c['x0'])
        raw = ''.join(c['text'] for c in cs)
        return (raw.strip(), norm_ws(raw), GT(run, cs)), re.sub(r'\s+', '', raw)

    def as_line(L, text, band, pno):
        vt, vb = run.PL.pages[pno - 1].vis[1], run.PL.pages[pno - 1].vis[3]
        return bandlines.line(L['text_chars'], text, pno, L['top'] - vt if band == 'top' else vb - L['top'])

    for ri, rule in enumerate(spec.get('text_rules', [])):
        band = rule.get('band', 'any')
        if band not in ('top', 'bottom'):
            continue
        label = rule.get('label', 'orphan rule' if rule.get('orphans') else 'text rule')
        tmax = rule.get('top_max', 1e9)
        res = {
            'rule': ri + 1,
            'label': label,
            'band': band,
            'pages': list(rule['pages']),
            'hidden': {},
            'already': {},
            'part': [],
            'left': [],
            'nothing': [],
            'visible_in_band': [],
        }
        for pno in pages_named(rule['pages']):
            if pno not in cache:
                cache[pno] = band_lines_of(run, pno)
            vis, art = cache[pno]
            seen = other = False
            for L in art:
                if L['top'] >= tmax or not in_band(band, L['top'], pno):
                    continue
                f, sq = forms_of(L['text_chars'])
                if any(r.fullmatch(x) for r in pats[ri] for x in f):
                    res['already'][str(pno)] = res['already'].get(str(pno), 0) + 1
                    seen = True
            for L in vis:
                if L['top'] >= tmax or not in_band(band, L['top'], pno):
                    continue
                f, sq = forms_of(L['text_chars'])
                full = any(r.fullmatch(x) for r in pats[ri] for x in f)
                spaced = not full and any(r.fullmatch(sq) for r in pats[ri])
                keys = L['keys']
                tk = [k for k in keys if k in targets or k in form_mcids[pno]]
                whole = bool(keys) and len(tk) == len(keys) and not L['untagged']
                mine = [k for k in tk if target_rule.get(k) == ri]
                run_by_run = (
                    bool(keys)
                    and not L['untagged']
                    and all(target_rule.get(k) == ri or (ri, k) in why_left for k in keys)
                )
                # it matched a run here and could not hide it
                refused_here = not whole and any((ri, k) in why_left for k in keys)
                if keys and numbers.issuperset(keys):
                    seen = True
                    continue
                # the section's title: named once, by the rule it was found with
                if keys and keys[0] in titles and not tk:
                    if titles[keys[0]] == ri:
                        res.setdefault('titles', []).append({'page': pno, 'text': excerpt(f[2])})
                    if titles[keys[0]] < 0:  # #227: kept readable by a person, or as the label of a chapter or part
                        if (
                            full
                            or spaced
                            or any(
                                rx.fullmatch(x)
                                for rx in pats[ri]
                                for k in keys
                                for x in forms_of([c for c in L['chars'] if (pno, c.get('mcs'), c.get('mcid')) == k])[0]
                            )
                        ):
                            if titles[keys[0]] == MADE:
                                res.setdefault('titles', []).append({'page': pno, 'text': excerpt(f[2]), 'made': True})
                            else:
                                res.setdefault('kept', []).append(
                                    {
                                        'page': pno,
                                        'text': excerpt(f[2]),
                                        'by': 'label' if titles[keys[0]] == LABEL_KEPT else 'person',
                                    }
                                )
                    seen = True
                    continue
                if guarded & set(keys) and not mine:
                    continue  # a body line the line guard kept: listed there, never counted
                # run_by_run: the rule matched each run on its own
                if not (full or spaced or mine or run_by_run or refused_here):
                    if not whole:
                        other = True  # visible text in its band this rule doesn't account for: no evidence it's empty
                    continue
                if whole:  # hidden, by this rule or by another one whose line this rule matches too
                    if mine or full or spaced:
                        res['hidden'][str(pno)] = res['hidden'].get(str(pno), 0) + 1
                        seen = True
                        hid[ri].append(as_line(L, f[2], band, pno))
                        # 137b: for a person to check
                        if mine and reach_of is not None and reach_of(band, L['top'], pno) == 'zone':
                            # only when there is one
                            res.setdefault('zone', []).append({'page': pno, 'text': excerpt(f[2])})
                    continue
                seen = True
                rest = [k for k in keys if k not in tk and ri not in left_by[k]]  # runs that aren't this rule's
                # its targets, withdrawn with the line
                wd = [k for k in keys if why_left.get((ri, k), '').startswith(WITHDRAWN)]
                if (
                    (mine or wd)
                    and rest
                    and not L['untagged']
                    and all(k in tk or k in wd for k in keys if k not in rest)
                    and all(left_by[k] for k in rest)
                    and any(not why_left[(r_, k)].startswith(WITHDRAWN) for k in rest for r_ in left_by[k])
                ):
                    res['part'].append(
                        {
                            'page': pno,
                            'state': 'withdrawn' if wd else 'hidden',
                            'rules': sorted({r_ + 1 for k in rest for r_ in left_by[k]}),
                        }
                    )
                    continue  # its own runs done with; the rest is the other rule's, counted there
                why = next((why_left[(ri, k)] for k in keys if (ri, k) in why_left), None)
                if why == SAME_DRAWING and not tk:
                    res.setdefault('kept', []).append({'page': pno, 'text': excerpt(f[2]), 'by': 'drawing'})
                    continue
                if tk:
                    why = 'half hidden: ' + (why or 'part of the line is in a tag the rule did not reach')
                elif why is None:
                    why = (
                        "its spacing differs from the rule's pattern"
                        if spaced
                        else 'the rule matched it, but it was not hidden'
                    )
                res['left'].append({'page': pno, 'text': excerpt(f[2]), 'why': why})  # spaces from gaps (GT)
            if not seen:
                res['nothing'].append(pno)
            if other:
                res['visible_in_band'].append(pno)
        # the wording is anchored on "(rule N)": lib/topics.py EXEC_PATTERNS
        lbl = topics.clean_rh_label(label) or label
        if res['left']:
            ps = sorted({x['page'] for x in res['left']})
            whys = collections.Counter(x['why'] for x in res['left'])
            why = '; '.join(f'{w} ({n} line{"" if n == 1 else "s"})' for w, n in whys.most_common())
            if band == 'top':
                run.log['deferred'].append(
                    {
                        'what': f'running head "{lbl}" (rule {ri + 1}) left visible on {pages_text(run, ps)}',
                        'why': why,
                        'pages': ps,
                        'rule': ri + 1,
                    }
                )
            else:
                run.log['deferred'].append(
                    {
                        'what': f'running foot "{lbl}" (rule {ri + 1}) left visible on {pages_text(run, ps)}',
                        'why': why,
                        'pages': ps,
                        'rule': ri + 1,
                    }
                )
        elif (
            not res['hidden']
            and not res['already']
            and not res['part']
            and not res.get('kept')
            and not any(x.get('made') for x in res.get('titles') or [])
            and res['visible_in_band']
        ):
            ps = res['visible_in_band']
            why = 'other text stands visible in its band on these pages; check the rule against the page (spacing, split runs)'
            if band == 'top':
                run.log['deferred'].append(
                    {
                        'what': f'running head "{lbl}" (rule {ri + 1}) hid nothing on {pages_text(run, ps)}',
                        'why': why,
                        'pages': ps,
                        'rule': ri + 1,
                    }
                )
            else:
                run.log['deferred'].append(
                    {
                        'what': f'running foot "{lbl}" (rule {ri + 1}) hid nothing on {pages_text(run, ps)}',
                        'why': why,
                        'pages': ps,
                        'rule': ri + 1,
                    }
                )
        out.append(res)
    if out:
        run.log['band_rules'] = out
    if out and owned is not None:
        off_range(
            run,
            spec.get('text_rules', []),
            pats,
            out,
            hid,
            cache,
            {**targets, **titles},
            form_mcids,
            in_band,
            guarded,
            owned,
            forms_of,
            as_line,
        )


def rule_pages(run: ApplyRun, ps):
    # a hiding rule's pages in words: a range, or the pages it lists
    return PGR(run, *ps) if len(ps) == 2 else pages_text(run, ps)


NONSENSE = ('Qzx jjq wvu', 'QZX JJQ WVU')  # a pattern that takes these takes any words: it names no head


def off_range(
    run: ApplyRun, rules, pats, out, hid, cache, targets, form_mcids, in_band, guarded, owned, forms_of, as_line
):
    """#227 (169d Gap 6): a rule's running head still read aloud on pages its range leaves out. Nothing is hidden and no range is
    changed: each such line is listed with its rule (log['band_rules'], 'outside'), and one counted item per book names the rules
    and pages. A line is one when the rule's pattern takes it, in the rule's band; every run on it is read; no rule covers it on
    its own page; it stands within lib/bandlines.py's HEIGHT of the lines the rule hid, and has their words. A rule that hid nothing is
    compared with every line hidden in its band. The section's own title has a head's words and place too: a line that shows signs of
    being one is said to be that (bandlines.signs()), and never as a head the rule missed. A line whose number the line guard kept is
    listed too, unless that is a raised note number; when no number on it fits the heads' page numbers, it may be the title (177r)."""
    by = {r['rule'] - 1: r for r in out}
    seek = [
        ri
        for ri in by
        if rules[ri].get('regex')
        and not rules[ri].get('orphans')
        and not any(rx.fullmatch(t) for rx in pats[ri] for t in NONSENSE)
    ]
    pool = {b: [x for ri, xs in hid.items() if by[ri]['band'] == b for x in xs] for b in ('top', 'bottom')}
    seek = [ri for ri in seek if pool[by[ri]['band']]]

    def takes(ri, words):
        return any(rx.fullmatch(w) for rx in pats[ri] for w in words)

    on_ = [frozenset(pages_named(r['pages'])) for r in rules]

    def covers(ri, pno):
        return pno in on_[ri]

    found = collections.defaultdict(list)
    for pno in range(1, len(run.PL.pages) + 1):
        here = [ri for ri in seek if not covers(ri, pno)]
        if not here:
            continue
        if pno not in cache:
            cache[pno] = band_lines_of(run, pno)
        for L in cache[pno][0]:
            bands_ = {b for b in ('top', 'bottom') if in_band(b, L['top'], pno)}
            ks = L['keys']
            if (
                not bands_
                or not ks
                or L['untagged']
                or not all(k in owned and k not in targets and k not in form_mcids[pno] for k in ks)
            ):
                continue
            # the line guard kept a run of it: with a raised note number it's a body line
            kept = not guarded.isdisjoint(ks)
            if kept and any(raised and not guarded.isdisjoint(runs) for _v, runs, raised in line_numbers(pno, L)):
                continue
            f, sq = forms_of(L['text_chars'])
            bare = structrows.strip_num(f[2]) if sum(c.isalpha() for c in f[2]) > 2 else ''
            if not bare:
                continue
            printed = (*f, sq)
            words = (*printed, bare, re.sub(r'\s+', '', bare))
            reach = {'any', *bands_}  # bare: the page number can have a rule of its own
            if any(
                covers(ri, pno) and (r.get('band') or 'any') in reach and takes(ri, printed)
                for ri, r in enumerate(rules)
            ):
                continue
            for ri in here:
                if by[ri]['band'] in bands_ and L['top'] < rules[ri].get('top_max', 1e9) and takes(ri, words):
                    found[ri].append({**as_line(L, f[2], by[ri]['band'], pno), 'kept': kept})
    own = {b: bandlines.usual(xs)['own'] for b, xs in pool.items() if xs}
    usual, best = {}, {}
    for ri in found:
        mine = hid.get(ri) or []
        u = usual[ri] = bandlines.usual(mine or pool[by[ri]['band']])
        fit = u['own'] | own[by[ri]['band']]
        found[ri] = [
            x
            for x in found[ri]
            if abs(x['at'] - u['at']) <= bandlines.HEIGHT
            and (not mine or any(bandlines.alike(x, y, fit) for y in mine))
        ]
        for x in found[ri]:  # a line two rules take is the nearest one's, a rule that hid something first
            rank = (not mine, min(abs(p - x['page']) for p in on_[ri]), ri)
            at = (x['page'], x['text'], by[ri]['band'])
            best[at] = min(best.get(at, rank), rank)
    for ri in found:
        res, mine, u = by[ri], hid.get(ri) or [], usual[ri]
        found[ri] = [x for x in found[ri] if best[(x['page'], x['text'], res['band'])][2] == ri]
        pages_ = {x['page'] for x in (*mine, *found[ri])}
        fit = u['own'] | own[res['band']]
        for x in found[ri]:
            s = bandlines.signs(x, u, pages_)
            if x['kept'] and not s and not any(n['off'] in fit for n in x['numbers']):
                s = ['other number']  # 177r: "3 The Old Town", a chapter's number
            res.setdefault('outside', []).append(
                {
                    'page': x['page'],
                    'text': excerpt(x['text']),
                    **({'title': 'likely' if bandlines.clear(s) else 'unclear', 'signs': s} if s else {}),
                }
            )
    missed, unclear = (
        {
            r['rule']: ps
            for r in out
            if (ps := sorted({x['page'] for x in r.get('outside') or [] if x.get('title') == t}))
        }
        for t in (None, 'unclear')
    )
    if not missed and not unclear:
        return

    def named(rs):
        return '; '.join(
            f'rule {n} ("{topics.clean_rh_label(by[n - 1]["label"]) or by[n - 1]["label"]}", {rule_pages(run, by[n - 1]["pages"])}) on {pages_text(run, ps)}'
            for n, ps in rs.items()
        )

    title = "each has a running head's words but may be the section's title. Mark it as decoration only if it is a running head"
    pages = sorted({p for rs in (missed, unclear) for ps in rs.values() for p in ps})
    if missed:
        run.log['deferred'].append(
            {
                'what': f'Running heads still read aloud on pages their hiding rule leaves out: {named(missed)}',
                'why': "the same words stand at the same height as the running heads that were hidden, but the rule's pages don't include these. Check them on the page and "
                'mark them as decoration' + (f'; also check {named(unclear)}: {title}' if unclear else ''),
                'pages': pages,
                'off_range': True,
            }
        )
    else:
        run.log['deferred'].append(
            {
                'what': f'Lines to check on pages a hiding rule leaves out: {named(unclear)}',
                'why': title,
                'pages': pages,
                'off_range': True,
            }
        )


SAME_DRAWING = 'one drawing puts this line on several pages, and screen readers read it on one of them'  # #227 (296r): why a rule left it, which is no failure


# in op_artifacts' titles, in a rule's place: a line a person keeps readable, a chapter's or part's label that stays
# so, and a line the work order makes a heading
KEPT, LABEL_KEPT, MADE = (-1, -2, -3)
