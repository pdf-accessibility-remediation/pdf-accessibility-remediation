"""apply_bands.py: the lines at the top and bottom of a page that a hiding rule names: which runs belong to a line, whether the whole line
can be hidden, and what is said of a line that stays.

    whole_lines(run, …)              every such line is hidden whole or not at all
    band_outcomes(run, …)            what became of each rule's lines, for review.md
"""

import collections, itertools, re

import pikepdf

from lib import bandlines, gaptext, langjoin, morenumbers, runheads, structrows, tagfix, topics
from lib.apply_fonts import _inherited
from lib.apply_forms import form_of, form_run_why
from lib.apply_parts import HEADING_TYPES
from lib.apply_run import PGR, ApplyRun
from lib.apply_text import GT, desc_runs
from lib.apply_tree import S, _parsed, _type, is_elem, kids, mapped, norm_ws, own_runs, pt_arr, pt_form_arr
from lib.sections import excerpt
from lib.workorder_check import pages_named


def setup(run: ApplyRun) -> None:
    run._MARK_ALT = {}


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


# 70c A-executor: an element closure may take, and its descendants' types
CLOSE_TYPES = {'P', 'Span', 'NonStruct', 'Private'}


# never above or inside it
CLOSE_NO = {
    'TOC',
    'TOCI',
    'L',
    'LI',
    'Lbl',
    'LBody',
    'Table',
    'TR',
    'TD',
    'TH',
    'THead',
    'TBody',
    'TFoot',
    'Note',
    'Link',
    'Reference',
    'BibEntry',
    'Annot',
    'Form',
    'Figure',
    'Caption',
    'Index',
    'Quote',
    'BlockQuote',
    'Code',
    'Formula',
}


WITHDRAWN = 'part of the line is in another tag, so the whole line stays visible'  # a target given up, all or none


RELEASE_TYPES = {'P', 'Span', 'NonStruct', 'Private'} | HEADING_TYPES  # 147b: a tag a line's runs may be taken out of


SHARED_TAG = 'its tag holds other text too'


NOT_ALONE = ('no single element holds the whole line', 'the element that holds the line also holds text off the line')


# 149r M1: a head in a heading tag needs this many other pages with one of its type size (within 25 %) and height
HEAD_PAGES, HEAD_SIZE, HEAD_PT = (3, 0.25, 12)


# 149r M2: a lone number needs this many pages, within this many each way, numbered in its sequence
NUM_PAGES, NUM_NEAR = (2, 8)


def marked_alt(run: ApplyRun, pno):
    """MCIDs of page pno's own content whose marks carry /ActualText, /Alt or /E (a named property list too)."""
    if pno not in run._MARK_ALT:
        res = _inherited(run.pages[pno - 1], '/Resources') or {}
        props = res.get('/Properties') or {}
        out = set()
        for ins in _parsed(run, run.pages[pno - 1]):
            if str(ins.operator) != 'BDC' or len(ins.operands) != 2:
                continue
            m = tagfix.bdc_mcid(ins.operands, res)
            d = ins.operands[1]
            if isinstance(d, pikepdf.Name):
                d = props.get(d)
            if (
                m is not None
                and isinstance(d, pikepdf.Dictionary)
                and any(k in d for k in ('/ActualText', '/Alt', '/E'))
            ):
                out.add(m)
        run._MARK_ALT[pno] = out
    return run._MARK_ALT[pno]


def whole_lines(
    run: ApplyRun,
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
    numbers=(),
):
    """70c A-executor (64c section 2, 69a section 3): every band line hidden whole or not at all, planned before any page changes.
    For each line in a top or bottom band that a band rule targets in part, or that one matched whole but left split across
    tags, the line is closed: the lowest element whose descendant runs are exactly that line's runs (its visible runs and the
    whitespace runs whose glyphs stand on it) becomes the one target, when every check holds:
      - every run lies in the page's own content or in a form that can be changed (form_run_why, 147b), owned by one element
        forward, and by the same one in the ParentTree;
      - nothing on the line is untagged;
      - the element and its descendants are of CLOSE_TYPES (role map resolved), nothing above or inside is of CLOSE_NO;
      - no /Alt, /ActualText or /E on it, above it, inside it, or in any run's marks; no object reference inside;
      - nothing but its parent, the ParentTree and the IDTree points to it or into it (no outline item, /Ref or annotation),
        and no /Headers list names its /ID (an /ID alone is no reference: fix_index drops its IDTree entry with the tag).
    When no element holds the line alone, release() may take just the line's runs out of a tag that keeps its other text (147b).
    Otherwise every target on the line is withdrawn (the whole line stays readable) and the line is left visible with the
    reason, counted. A line whose every run is a target, but part of whose text no band rule matched (a tag that holds a
    page number and the body words beside it), is a body line: its targets are withdrawn and it is listed with the line
    guard's, not counted. No new reach: only lines a band rule already matched. Returns nothing; changes targets.
    numbers: the page numbers the book itself confirms (#227, more_numbers()): each is hidden with these checks too, all but the one that its line
    stands apart from the text, which the proof replaces. Every one gets `runs` when it is hidden, or `why` not. One that is only offered to a
    person (`offered`) is checked last, beside those that are hidden, and stays readable: it gets `why` when it couldn't be hidden."""
    band_rules = [(ri, r) for ri, r in enumerate(spec.get('text_rules', [])) if r.get('band') in ('top', 'bottom')]
    if not band_rules and not numbers:
        return
    rule_pages = collections.defaultdict(list)
    for ri, r in band_rules:
        for pno in pages_named(r['pages']):
            rule_pages[pno].append((ri, r))
    split_runs = collections.defaultdict(set)  # page -> runs a band rule matched whole but left split across tags
    for (ri, k), w in why_left.items():
        if w in ('the line is split across tags that also hold other runs', SHARED_TAG):
            split_runs[k[0]].add((ri, k))
    pages_ = sorted({k[0] for k in target_rule} | set(split_runs))
    se = set()  # objgens any outline item points at

    def walk_ol(it, d=0):
        while isinstance(it, pikepdf.Dictionary) and d < 10000:
            if isinstance(it.get('/SE'), pikepdf.Dictionary):
                se.add(it.SE.objgen)
            if '/First' in it:
                walk_ol(it.First, d + 1)
            it = it.get('/Next')
            d += 1

    ol = run.pdf.Root.get('/Outlines')
    if isinstance(ol, pikepdf.Dictionary) and '/First' in ol:
        walk_ol(ol.First)
    other_ = []

    def others():
        """(objgens of tags something points at other than a parent's /K, a child's /P, the ParentTree and the IDTree;
        the IDs any /Headers list names). One pass over the file, made only when a line gets this far."""
        if other_:
            return other_[0]

        def is_se(d):
            return isinstance(d, pikepdf.Dictionary) and '/S' in d and '/P' in d

        skip = set()

        def tree(node, nums):
            if node.is_indirect:
                skip.add(node.objgen)
            if nums and '/Nums' in node:
                a = node.Nums
                for j in range(1, len(a), 2):
                    if isinstance(a[j], pikepdf.Array) and a[j].is_indirect:
                        skip.add(a[j].objgen)
            for k in node.get('/Kids') or []:
                tree(k, nums)

        if '/ParentTree' in run.st:
            tree(run.st.ParentTree, True)
        if '/IDTree' in run.st:
            tree(run.st.IDTree, False)

        def children_array(a):  # a tag's children held as their own array object (its kids, in order)
            ds = [x for x in a if isinstance(x, pikepdf.Dictionary)]
            p = ds[0].get('/P') if ds and is_se(ds[0]) else None
            return isinstance(p, pikepdf.Dictionary) and [
                x.objgen for x in kids(run, p) if isinstance(x, pikepdf.Dictionary)
            ] == [x.objgen for x in ds]

        refd, heads = set(), set()

        def scan(o, root, se_):
            for k, v in o.items() if isinstance(o, pikepdf.Dictionary) else ((None, v) for v in o):
                if k == '/P' or (k == '/K' and (se_ or root)) or (root and k in ('/ParentTree', '/IDTree')):
                    continue
                if k == '/Headers':
                    # one ID or a list
                    heads.update(
                        bytes(x) for x in (v if isinstance(v, pikepdf.Array) else [v]) if isinstance(x, pikepdf.String)
                    )
                if isinstance(v, (pikepdf.Dictionary, pikepdf.Array)):
                    if v.is_indirect:
                        refd.add(v.objgen)
                    else:
                        scan(v, False, False)

        later = []
        for o in run.pdf.objects:
            if isinstance(o, pikepdf.Array) and children_array(o):
                later.append(o)
                continue
            if isinstance(o, (pikepdf.Dictionary, pikepdf.Array)) and o.objgen not in skip:
                scan(o, o.objgen == run.st.objgen, is_se(o))
        for o in later:  # a children array that a key other than /K holds too (a /Ref): its tags
            if o.objgen in refd and o.objgen not in skip:
                scan(o, False, False)  # are referred to (131r L2)
        other_.append((refd, heads))
        return other_[0]

    def parent(n):
        return (by_obj.get(n.objgen) or (None, None, None))[1]

    def chain_up(n):
        out = []
        for _ in range(200):
            p = parent(n)
            if p is None or not is_elem(run, p) or p.objgen == run.st.objgen:
                break
            out.append(p)
            n = p
        return out

    def subtree(n, acc=None, d=0):
        acc = [] if acc is None else acc
        acc.append(n)
        for k in kids(run, n):
            if is_elem(run, k) and d < 50:
                subtree(k, acc, d + 1)
        return acc

    def line_runs(pno, L):
        """(the line's visible runs and the whitespace runs whose glyphs stand on it, its page's glyphs by run)."""
        top, bot = L['top'], L['bot']
        runs = set(L['keys'])
        ws = collections.defaultdict(list)  # whitespace-only runs, proven on the line by their glyphs
        for c in run.PL.pages[pno - 1].chars:
            if c.get('mcid') is None or c.get('tag') == 'Artifact':
                continue
            ws[(pno, c.get('mcs'), c['mcid'])].append(c)
        for k, cs in ws.items():
            if k in runs or any(c['text'].strip() for c in cs):
                continue
            if all(min(bot, c['bottom']) - max(top, c['top']) > 0.05 for c in cs):
                runs.add(k)
        return runs, ws

    def owners_of(pno, runs):
        """{run: the one tag that owns it, by the tag tree and by its index (the page's array, or the form's own)}, or (None, why)."""
        owners, arrs = {}, {}
        for k in runs:
            if k[1] not in arrs:
                f = None if k[1] is None else form_of(run, pno, k[1])
                arrs[k[1]] = pt_arr(run, pno) if k[1] is None else (pt_form_arr(run, f) if f is not None else None)
            # #166: a form run only when it can be hidden in its form
            why = form_run_why(run, k) if k[1] is not None else None
            if why:
                return None, f"part of the line is drawn inside a form that can't be changed: {why}"
            fw = elems_at.get(k) or []
            arr = arrs[k[1]]
            if len(fw) != 1:
                return (
                    None,
                    'no element owns part of the line' if not fw else 'part of the line is claimed by several elements',
                )
            rv = arr[k[2]] if arr is not None and k[2] < len(arr) else None
            if not isinstance(rv, pikepdf.Dictionary) or rv.objgen != fw[0][0].objgen:
                return None, 'the tag tree and its index disagree about who owns part of the line'
            owners[k] = fw[0][0]
        if marked_alt(run, pno) & {k[2] for k in runs if k[1] is None}:
            return None, 'a run on the line carries its own spoken or alternate text'
        return owners, None

    def rule_reads(pno, L, bands_):
        """The band rules that read the whole line: one rule, or two that read its left and right part (a head and its page
        number). A row of numbers a page-number rule matched one by one is no running head."""
        rs = []
        for ri, r in rule_pages.get(pno) or []:
            if r['band'] in bands_ and L['top'] < r.get('top_max', 1e9):
                rs.append((ri, gaptext.rule_patterns(r.get('regex', '.*'))))

        def by(cs):
            raw = ''.join(c['text'] for c in cs)
            return {
                ri for ri, rx in rs if any(x.fullmatch(t) for x in rx for t in (raw.strip(), norm_ws(raw), GT(run, cs)))
            }

        cs = sorted(L['text_chars'], key=lambda c: c['x0'])
        words = GT(run, cs).split()
        if len(words) > 1 and all(w.isdigit() for w in words):
            return False
        if by(cs):
            return True
        solid = [c for c in cs if c['text'].strip()]
        for a, b in zip(solid, solid[1:]):
            if (a.get('mcs'), a['mcid']) == (b.get('mcs'), b['mcid']):
                continue
            i = next(j for j, c in enumerate(cs) if c is b)
            l_, r_ = by(cs[:i]), by(cs[i:])
            if l_ and r_ and len(l_ | r_) > 1:
                return True
        return False

    def in_heading(n):
        return any(mapped(run, S(x)) in HEADING_TYPES for x in [n] + chain_up(n))

    def look(pno, L, band):
        """(type size, distance from the page's edge) of a line."""
        vt, vb = run.PL.pages[pno - 1].vis[1], run.PL.pages[pno - 1].vis[3]
        sizes = sorted(c.get('size') or 0 for c in L['chars'])
        return sizes[len(sizes) // 2], L['top'] - vt if band == 'top' else vb - L['bot']

    def numbered(pno, words):
        """How far each number at the start or end of a line is from its page's place in the file: {(arabic or roman, distance)}.
        Words with no letter or digit don't count: "- 46 -" starts and ends with its number (154r F2)."""
        words = [w for w in words if any(c.isalnum() for c in w)]
        vs = [runheads.value(w) for w in {words[0], words[-1]}] if words else []
        return {(v[0], v[1] - pno) for v in vs if v}

    found_ = {}

    def matched_lines(pno):
        """The lines of a page band rules matched whole: [(band, look, numbered, part of it in a heading tag)]. Read only for the
        pages a heading or a lone number asks about."""
        if pno not in found_:
            found_[pno] = []
            for L in band_lines_of(run, pno)[0] if band_match.get(pno) else []:
                bs = [b for b in ('top', 'bottom') if in_band(b, L['top'], pno)]
                if L['untagged'] or not all(k in band_match[pno] for k in L['keys']) or not rule_reads(pno, L, bs):
                    continue
                words = GT(run, sorted(L['text_chars'], key=lambda c: c['x0'])).split()
                head = any(in_heading(e[0]) for k in L['keys'] for e in elems_at.get(k) or [])
                found_[pno] += [(b, look(pno, L, b), numbered(pno, words), head) for b in bs]
        return found_[pno]

    def head_elsewhere(pno, L, bands_):
        """149r M1: HEAD_PAGES other pages have a running head or folio of this type size at this height. One that is in a
        heading tag itself is no evidence: chapter openers that look alike would speak for each other."""
        mine = {b: look(pno, L, b) for b in bands_}
        seen = 0
        for q in sorted((q for q in band_match if q != pno), key=lambda q: abs(q - pno)):
            seen += any(
                not head
                and b in mine
                and abs(size - mine[b][0]) <= HEAD_SIZE * mine[b][0]
                and abs(at - mine[b][1]) <= HEAD_PT
                for b, (size, at), _n, head in matched_lines(q)
            )
            if seen == HEAD_PAGES:
                return True
        return False

    def in_sequence(pno, words):
        """149r M2: the pages nearby carry numbers of the same sequence, in either band (a chapter's first page often has its folio at the foot)."""
        mine = numbered(pno, words)
        return (
            sum(
                any(mine & n for _b, _l, n, _h in matched_lines(q))
                for q in range(pno - NUM_NEAR, pno + NUM_NEAR + 1)
                if q != pno
            )
            >= NUM_PAGES
        )

    def release(pno, L, bands_, lines):
        """227 (147b): the line's runs, each to be taken out of a tag that also holds other text, or why they can't be. A line
        that is first in its tag and set apart can also be a title's first line or a sentence's last word (149r), so a line in a
        heading must look like the running heads of other pages, and a lone number must fit the page numbers around it."""
        if L['untagged']:
            return None, 'part of the line is in no tag'
        if not stands_apart(L, lines, 'top' in bands_):
            return None, 'the line does not stand apart from the text'
        if not all(k in band_match[pno] for k in L['keys']):
            return None, 'a rule matched only part of the line'
        if not rule_reads(pno, L, bands_):
            return None, 'no rule reads the whole line'
        runs, glyphs = line_runs(pno, L)
        if any(
            min(L['bot'], c['bottom']) - max(L['top'], c['top']) <= 0.05
            for k in runs
            for c in glyphs[k]
            if c['text'].strip()
        ):
            return None, 'a run on the line goes on past it'
        owners, why = owners_of(pno, runs)
        if owners is None:
            return None, why
        tags = {n.objgen: n for n in owners.values()}
        for n in tags.values():
            up = chain_up(n)
            if mapped(run, S(n)) not in RELEASE_TYPES:
                return None, 'the line is in a structure that is not plain text'
            if any(mapped(run, S(x)) in CLOSE_NO for x in up):
                return None, 'the line is inside the contents, a list, a table, a note or a link'
            if any(k_ in x for x in [n] + up for k_ in ('/Alt', '/ActualText', '/E')):
                return None, 'its tag carries spoken or alternate text'
            # the tag's own runs on this page, in reading order; text in a tag inside it (a Span before the head) isn't seen here,
            # which costs nothing: only the line's own runs ever leave the tag (149r L3)
            on = [r for r in own_runs(run, n, run.eff_pg.get(n.objgen) or pno) if r[0] == pno]
            at = [i for i, r in enumerate(on) if r in runs]
            if at[-1] - at[0] + 1 != len(at) or not (at[0] == 0 if 'top' in bands_ else at[-1] == len(on) - 1):
                return None, 'the line stands in the middle of its tag'
        # "- 12 -", "1 2": 12
        solid = re.sub(r'[\W_]+', '', ''.join(c['text'] for c in sorted(L['text_chars'], key=lambda c: c['x0'])))
        if (solid.isnumeric() or runheads.value(solid)) and not in_sequence(pno, [solid]):
            return None, 'the number does not fit the page numbers around it'
        if any(in_heading(n) for n in tags.values()) and not head_elsewhere(pno, L, bands_):
            return None, 'it is part of a heading and does not look like the running heads on other pages'
        return owners, None

    under = {}  # tag -> (its runs, one of them has no page of its own): read once, no tag changes here

    def runs_under(n, pno):
        if n.objgen not in under:
            rs = set(desc_runs(run, n, run.eff_pg.get(n.objgen)))
            under[n.objgen] = rs, any(r[0] is None for r in rs)
        return set(desc_runs(run, n, pno)) if under[n.objgen][1] else under[n.objgen][0]

    def close(pno, L, rules_on_line):
        """The element that holds exactly this line, or why there is none."""
        if L['untagged']:
            return None, 'part of the line is in no tag'
        runs, _ = line_runs(pno, L)
        owners, why = owners_of(pno, runs)
        if owners is None:
            return None, why
        e = next(iter(owners.values()))
        for _ in range(200):  # up to the lowest element holding every run of the line
            if runs <= runs_under(e, pno):
                break
            e = parent(e)
            if e is None or not is_elem(run, e) or e.objgen == run.st.objgen:
                return None, 'no single element holds the whole line'
        if runs_under(e, pno) != runs:
            return None, 'the element that holds the line also holds text off the line'
        return whole_tag(e, runs, CLOSE_TYPES)

    def whole_tag(e, runs, types, above=()):
        """Tag e, all of whose runs are to be hidden, as a target to take out whole, or why it can't be. above: types of CLOSE_NO it may stand in."""
        sub = subtree(e)
        up = chain_up(e)
        if any(mapped(run, S(x)) not in types for x in sub):
            return None, 'the line is in a structure that is not plain text'
        if any(mapped(run, S(x)) in CLOSE_NO and mapped(run, S(x)) not in above for x in up):
            return None, 'the line is inside the contents, a list, a table, a note or a link'
        if any(k_ in x for x in sub + up for k_ in ('/Alt', '/ActualText', '/E')):
            return None, 'its tag carries spoken or alternate text'
        if any(isinstance(k, pikepdf.Dictionary) and str(_type(run, k)) == '/OBJR' for x in sub for k in kids(run, x)):
            return None, 'its tag holds an object such as a link'
        if any(x.objgen in se for x in sub):
            return None, 'a bookmark points to its tag'
        refd, heads = others()  # an /ID alone is no reference: the IDTree entry goes with the tag
        if any(x.objgen in refd for x in sub):
            return None, 'another part of the PDF points to its tag'
        if any('/ID' in x and bytes(x.ID) in heads for x in sub):
            return None, 'a table names its tag as a header'
        par = parent(e)
        if par is None:
            return None, 'its tag is not in the structure tree'
        return (e, par, runs), None

    log_cl = run.log.setdefault('band_lines_closed', [])
    rel = []
    left_rule = {}  # a run a rule matched but could not hide: credited to that rule if closed
    for r_, k_ in why_left:
        left_rule.setdefault(k_, r_)
    # page -> its band targets, in order (131r L3: not every target of the book per line)
    on_page = collections.defaultdict(dict)
    for k_ in target_rule:
        on_page[k_[0]][k_] = None

    def same_tags(pno, tk, gone_el):  # the line's targets and every other target in the same tags
        return [
            k
            for k in on_page[pno]
            if k in target_rule
            and k in targets
            and (k in tk or (targets[k][0] is not None and targets[k][0].objgen in gone_el))
        ]

    def withdraw(pno, tk, gone_el, split, why, keys, untagged=False):
        """The line stays readable: its targets go (with every other run of the same tags), and each run gets its reason. Only a
        run that was a target is "withdrawn" (149r M3): band_outcomes tells by it which rule counts the line. A line that one tag
        owns whole is not "split across tags" (154r F3): that tag holds other text too, or the reason stands alone."""
        for k in same_tags(pno, tk, gone_el):
            targets.pop(k, None)
            r_ = target_rule.pop(k, None)
            if r_ is not None:
                why_left[(r_, k)] = f'{WITHDRAWN} ({why})'
        own = [[e[0].objgen for e in elems_at.get(k) or []] for k in keys]
        whole = not untagged and all(len(o) == 1 and o == own[0] for o in own)
        more = why.removeprefix(NOT_ALONE[1] + '; ')
        said = (
            f'the line is split across tags ({why})' if not whole else f'{SHARED_TAG} ({more})' if more != why else why
        )
        for r_, k in split:
            why_left[(r_, k)] = f'{WITHDRAWN} ({why})' if k in tk else said

    for pno in pages_:
        rp = rule_pages.get(pno) or []
        if not rp:
            continue
        vis, _art = band_lines_of(run, pno)
        for L in vis:
            bands_ = [b for b in ('top', 'bottom') if in_band(b, L['top'], pno)]
            if not bands_:
                continue
            keys = L['keys']
            tk = [k for k in keys if k in targets and k in target_rule]
            split = [(ri, k) for ri, k in split_runs.get(pno, ()) if k in keys]
            if not tk and not split:
                continue
            # spaces from gaps, as the rules read it
            line_text = excerpt(GT(run, sorted(L['text_chars'], key=lambda c: c['x0'])))
            if tk and len(tk) == len(keys) and not L['untagged']:
                if all(k in band_match[pno] for k in keys):
                    continue  # the whole line is a target already, and all of it matched
                ri0 = target_rule[tk[0]]  # body words in the head's tag: a body line
                gone_el = {targets[k][0].objgen for k in tk if targets[k][0] is not None}
                for k in same_tags(pno, tk, gone_el):
                    target_rule.pop(k, None)
                    targets.pop(k, None)
                guard.append(
                    {
                        'page': pno,
                        'rule': spec['text_rules'][ri0].get('label', 'text rule'),
                        'index': ri0 + 1,
                        'text': line_text,
                        'line': line_text,
                    }
                )
                guarded.update(keys)
                continue
            ri = target_rule[tk[0]] if tk else split[0][0]
            got, why = close(pno, L, rp)
            if got:
                e, par, runs = got
                by_rule = {}  # each run stays with the rule that matched it; a space run with the line's rule
                for k in runs:
                    r_ = target_rule[k] if k in tk else left_rule.get(k, ri)
                    rule = spec['text_rules'][r_]
                    if r_ not in by_rule:
                        props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Pagination')))
                        if rule.get('subtype'):
                            props.Subtype = pikepdf.Name('/' + rule['subtype'])
                        by_rule[r_] = props
                    targets[k] = (e, par, by_rule[r_], rule.get('label', 'text rule'))
                    target_rule[k] = r_
                    on_page[k[0]][k] = None
                log_cl.append(
                    {
                        'page': pno,
                        'rules': sorted(r_ + 1 for r_ in by_rule),
                        'text': line_text,
                        'element': mapped(run, S(e)),
                        'runs': len(runs),
                    }
                )
                continue
            if why in NOT_ALONE:  # 147b: no tag holds the line alone; any other refusal stands
                owners, why2 = release(pno, L, bands_, vis)
                if owners:
                    rel.append({'pno': pno, 'owners': owners, 'tk': tk, 'ri': ri, 'text': line_text, 'bands': bands_})
                    continue
                why = f'{why}; {why2}'
            # all or none: every target on the line goes,
            gone_el = {targets[k][0].objgen for k in tk if targets[k][0] is not None}
            withdraw(pno, tk, gone_el, split, why, keys, L['untagged'])

    def number_alone(x):
        """The owners of a confirmed number's runs, or why it can't be hidden: release()'s checks but for its place on the page."""
        pno, L = x['pno'], x['L']
        runs, glyphs = line_runs(pno, L)
        if L['untagged']:
            return None, 'part of the line is in no tag'
        if any(
            min(L['bot'], c['bottom']) - max(L['top'], c['top']) <= 0.05
            for k in runs
            for c in glyphs[k]
            if c['text'].strip()
        ):
            return None, 'a run on the line goes on past it'
        owners, why = owners_of(pno, runs)
        if owners is None:
            return None, why
        for n in {n.objgen: n for n in owners.values()}.values():
            up = chain_up(n)
            if mapped(run, S(n)) not in RELEASE_TYPES | x['in']:
                return None, 'the line is in a structure that is not plain text'
            if any(mapped(run, S(y)) in CLOSE_NO - x['in'] for y in up):
                return None, 'the line is inside the contents, a list, a table, a note or a link'
            if any(k_ in y for y in [n] + up for k_ in ('/Alt', '/ActualText', '/E')):
                return None, 'its tag carries spoken or alternate text'
            on = [r for r in own_runs(run, n, run.eff_pg.get(n.objgen) or pno) if r[0] == pno]
            at = [i for i, r in enumerate(on) if r in runs]
            if at[-1] - at[0] + 1 != len(at) or at[0] and at[-1] != len(on) - 1:
                return None, 'the line stands in the middle of its tag'
        return owners, None

    taken = set(targets).union(*(x['owners'] for x in rel))
    offer = []
    for x in numbers:
        if taken.issuperset(x['L']['keys']):
            x['by_rule'] = True
            continue  # the rule itself hides it
        owners, x['why'] = (
            (None, 'part of the line is hidden by a rule') if not taken.isdisjoint(x['L']['keys']) else number_alone(x)
        )
        if owners:
            (offer if x.get('offered') else rel).append({'pno': x['pno'], 'owners': owners, 'number': x})

    # a tag every run of which is hidden, line by line, would stay as an empty tag: it is taken out whole, or its lines stay
    def tags_out(rel):
        """({run: (the tag taken out, its parent)}, None), or (…, (a line whose tag can't go, why, the runs under that tag))."""
        off = {k for x in rel for k in x['owners']} | set(targets)
        emptied = {}
        for x in rel:
            more = x['number']['in'] if 'number' in x else frozenset()
            for k, n in x['owners'].items():
                if k in targets:
                    continue
                e = None
                up_ = n
                while (
                    up_ is not None
                    and is_elem(run, up_)
                    and up_.objgen != run.st.objgen
                    and runs_under(up_, x['pno']) <= off
                ):
                    e = up_
                    up_ = parent(up_)
                    if up_ is None or mapped(run, S(up_)) not in RELEASE_TYPES | more:
                        break
                if e is None:
                    continue
                got, why = whole_tag(e, None, CLOSE_TYPES | RELEASE_TYPES | more, more)
                if not got:
                    return emptied, (x, why, runs_under(e, x['pno']))
                emptied[k] = got[:2]
        return emptied, None

    while (tried := tags_out(rel))[1]:
        x, why, with_ = tried[1]
        # a number is given up first: what the rule itself matched is hidden as it would be without the numbers
        if nums := [y for y in rel if 'number' in y and (y is x or not with_.isdisjoint(y['owners']))]:
            for y in nums:
                y['number']['why'] = why
            rel = [y for y in rel if not any(y is z for z in nums)]
            continue
        rel = [y for y in rel if y is not x]
        withdraw(
            x['pno'],
            x['tk'],
            {targets[k][0].objgen for k in x['tk'] if k in targets and targets[k][0] is not None},
            [(r_, k) for r_, k in split_runs.get(x['pno'], ()) if k in x['owners']],
            why,
            x['owners'],
        )
    emptied = tried[0]
    while offer and (bad := tags_out(rel + offer)[1]):
        gone = [y for y in offer if y is bad[0] or not bad[2].isdisjoint(y['owners'])] or offer
        for y in gone:
            y['number']['why'] = bad[1]
        offer = [y for y in offer if not any(y is z for z in gone)]
    for x in rel:
        if 'number' in x:  # no rule's target: listed on its own (log['page_numbers'])
            rule = x['number']['rule']
            props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Pagination')))
            if rule.get('subtype'):
                props.Subtype = pikepdf.Name('/' + rule['subtype'])
            for k, n in x['owners'].items():
                e, par = emptied.get(k, (None, None))
                targets[k] = (
                    e,
                    par,
                    props,
                    morenumbers.UNPROVEN if x['number'].get('group') == 'unsure' else morenumbers.LABEL,
                )
                if e is None:
                    released[k] = n
            x['number']['runs'] = set(x['owners'])
            continue
        by_rule = {}
        for k, n in x['owners'].items():
            if k in targets:
                continue  # its own tag, hidden whole already
            r_ = left_rule.get(k, x['ri'])
            rule = spec['text_rules'][r_]
            if r_ not in by_rule:
                props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Pagination')))
                if rule.get('subtype'):
                    props.Subtype = pikepdf.Name('/' + rule['subtype'])
                by_rule[r_] = props
            e, par = emptied.get(k, (None, None))
            targets[k] = (e, par, by_rule[r_], rule.get('label', 'text rule'))
            target_rule[k] = r_
            if e is None:
                released[k] = n
        # the headings the line was in, each with whether its tag goes with the line (154r F4): it does when the tag taken out is it or above it
        heads = [
            targets[k][0] is not None and any(y.objgen == targets[k][0].objgen for y in [h] + chain_up(h))
            for k, n in x['owners'].items()
            for h in [n] + chain_up(n)
            if mapped(run, S(h)) in HEADING_TYPES
        ]
        run.log.setdefault('band_lines_released', []).append(
            {
                'page': x['pno'],
                'rules': sorted({target_rule[k] + 1 for k in x['owners']}),
                'text': x['text'],
                'band': x['bands'][0],
                'elements': sorted({mapped(run, S(n)) for n in x['owners'].values()}),
                'runs': len(x['owners']),
                **({'heading': True} if heads else {}),
                **({'heading_removed': True} if heads and all(heads) else {}),
            }
        )
    if not log_cl:
        run.log.pop('band_lines_closed', None)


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
