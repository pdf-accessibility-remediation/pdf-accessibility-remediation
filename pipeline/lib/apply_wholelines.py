"""apply_wholelines.py: a line at the top or bottom of a page is hidden whole or not at all.

    whole_lines(run, …)              closes the plan of lib/apply_hiding.py, before any page changes

Its helpers share one _Work, made anew on each call. The runs of a line are (page, stream, MCID).
"""

import collections, re
from collections.abc import Callable
from typing import Any

import pikepdf

from lib import gaptext, morenumbers, runheads, tagfix
from lib.apply_bands import NUM_NEAR, NUM_PAGES, SHARED_TAG, WITHDRAWN, band_lines_of, stands_apart
from lib.apply_fonts import _inherited
from lib.apply_forms import form_of, form_run_why
from lib.apply_parts import HEADING_TYPES
from lib.apply_run import ApplyRun
from lib.apply_text import GT, desc_runs
from lib.apply_tree import S, _parsed, _type, is_elem, kids, mapped, norm_ws, own_runs, pt_arr, pt_form_arr
from lib.sections import excerpt
from lib.workorder_check import pages_named


def setup(run: ApplyRun) -> None:
    run._MARK_ALT = {}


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


RELEASE_TYPES = {'P', 'Span', 'NonStruct', 'Private'} | HEADING_TYPES  # 147b: a tag a line's runs may be taken out of


NOT_ALONE = ('no single element holds the whole line', 'the element that holds the line also holds text off the line')


# 149r M1: a head in a heading tag needs this many other pages with one of its type size (within 25 %) and height
HEAD_PAGES, HEAD_SIZE, HEAD_PT = (3, 0.25, 12)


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


class _Work:
    """What one call of whole_lines works on. The first eleven are lib/apply_hiding.py's own (its _Plan): whole_lines changes them."""

    spec: dict[str, Any]
    by_obj: dict[tuple, tuple]
    elems_at: dict[tuple, list]
    targets: dict[tuple, tuple]
    target_rule: dict[tuple, int]
    why_left: dict[tuple, str]
    in_band: Callable[..., bool]
    band_match: dict[int, set]
    guard: list[dict]
    guarded: set[tuple]
    released: dict[tuple, Any]
    rule_pages: dict[int, list]  # page -> [(index, rule)] of the band rules that name it
    split_runs: dict[int, set]  # page -> runs a band rule matched whole but left split across tags
    se: set[tuple]  # objgens any outline item points at
    other_: list[tuple]  # _others(), once a line has asked for it
    found_: dict[int, list]  # page -> _matched_lines()
    under: dict[tuple, tuple]  # tag -> (its runs, one of them has no page of its own): read once, no tag changes here
    log_cl: list[dict]  # log['band_lines_closed']
    rel: list[dict]  # the lines to take out of a tag that keeps its other text
    left_rule: dict[tuple, int]  # a run a rule matched but could not hide: credited to that rule if closed
    on_page: dict[int, dict]  # page -> its band targets, in order
    emptied: dict[tuple, tuple]  # run -> (the tag that leaves with it, its parent)

    def __init__(
        self, spec, by_obj, elems_at, targets, target_rule, why_left, in_band, band_match, guard, guarded, released
    ):
        self.spec = spec
        self.by_obj = by_obj
        self.elems_at = elems_at
        self.targets = targets
        self.target_rule = target_rule
        self.why_left = why_left
        self.in_band = in_band
        self.band_match = band_match
        self.guard = guard
        self.guarded = guarded
        self.released = released


def _list_bookmarked(run: ApplyRun, work: _Work):
    """The tags that bookmarks point at."""
    work.se = set()  # objgens any outline item points at

    ol = run.pdf.Root.get('/Outlines')
    if isinstance(ol, pikepdf.Dictionary) and '/First' in ol:
        _walk_ol(work, ol.First)


def _walk_ol(work: _Work, it, d=0):
    while isinstance(it, pikepdf.Dictionary) and d < 10000:
        if isinstance(it.get('/SE'), pikepdf.Dictionary):
            work.se.add(it.SE.objgen)
        if '/First' in it:
            _walk_ol(work, it.First, d + 1)
        it = it.get('/Next')
        d += 1


def _others(run: ApplyRun, work: _Work):
    """(objgens of tags something points at other than a parent's /K, a child's /P, the ParentTree and the IDTree;
    the IDs any /Headers list names). One pass over the file, made only when a line gets this far."""
    if work.other_:
        return work.other_[0]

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
    work.other_.append((refd, heads))
    return work.other_[0]


def _parent(work: _Work, n):
    return (work.by_obj.get(n.objgen) or (None, None, None))[1]


def _chain_up(run: ApplyRun, work: _Work, n):
    out = []
    for _ in range(200):
        p = _parent(work, n)
        if p is None or not is_elem(run, p) or p.objgen == run.st.objgen:
            break
        out.append(p)
        n = p
    return out


def _subtree(run: ApplyRun, n, acc=None, d=0):
    acc = [] if acc is None else acc
    acc.append(n)
    for k in kids(run, n):
        if is_elem(run, k) and d < 50:
            _subtree(run, k, acc, d + 1)
    return acc


def _line_runs(run: ApplyRun, pno, L):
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


def _owners_of(run: ApplyRun, work: _Work, pno, runs):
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
        fw = work.elems_at.get(k) or []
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


def _rule_reads(run: ApplyRun, work: _Work, pno, L, bands_):
    """The band rules that read the whole line: one rule, or two that read its left and right part (a head and its page
    number). A row of numbers a page-number rule matched one by one is no running head."""
    rs = []
    for ri, r in work.rule_pages.get(pno) or []:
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


def _in_heading(run: ApplyRun, work: _Work, n):
    return any(mapped(run, S(x)) in HEADING_TYPES for x in [n] + _chain_up(run, work, n))


def _look(run: ApplyRun, pno, L, band):
    """(type size, distance from the page's edge) of a line."""
    vt, vb = run.PL.pages[pno - 1].vis[1], run.PL.pages[pno - 1].vis[3]
    sizes = sorted(c.get('size') or 0 for c in L['chars'])
    return sizes[len(sizes) // 2], L['top'] - vt if band == 'top' else vb - L['bot']


def _numbered(pno, words):
    """How far each number at the start or end of a line is from its page's place in the file: {(arabic or roman, distance)}.
    Words with no letter or digit don't count: "- 46 -" starts and ends with its number (154r F2)."""
    words = [w for w in words if any(c.isalnum() for c in w)]
    vs = [runheads.value(w) for w in {words[0], words[-1]}] if words else []
    return {(v[0], v[1] - pno) for v in vs if v}


def _matched_lines(run: ApplyRun, work: _Work, pno):
    """The lines of a page band rules matched whole: [(band, look, numbered, part of it in a heading tag)]. Read only for the
    pages a heading or a lone number asks about."""
    if pno not in work.found_:
        work.found_[pno] = []
        for L in band_lines_of(run, pno)[0] if work.band_match.get(pno) else []:
            bs = [b for b in ('top', 'bottom') if work.in_band(b, L['top'], pno)]
            if (
                L['untagged']
                or not all(k in work.band_match[pno] for k in L['keys'])
                or not _rule_reads(run, work, pno, L, bs)
            ):
                continue
            words = GT(run, sorted(L['text_chars'], key=lambda c: c['x0'])).split()
            head = any(_in_heading(run, work, e[0]) for k in L['keys'] for e in work.elems_at.get(k) or [])
            work.found_[pno] += [(b, _look(run, pno, L, b), _numbered(pno, words), head) for b in bs]
    return work.found_[pno]


def _head_elsewhere(run: ApplyRun, work: _Work, pno, L, bands_):
    """149r M1: HEAD_PAGES other pages have a running head or folio of this type size at this height. One that is in a
    heading tag itself is no evidence: chapter openers that look alike would speak for each other."""
    mine = {b: _look(run, pno, L, b) for b in bands_}
    seen = 0
    for q in sorted((q for q in work.band_match if q != pno), key=lambda q: abs(q - pno)):
        seen += any(
            not head
            and b in mine
            and abs(size - mine[b][0]) <= HEAD_SIZE * mine[b][0]
            and abs(at - mine[b][1]) <= HEAD_PT
            for b, (size, at), _n, head in _matched_lines(run, work, q)
        )
        if seen == HEAD_PAGES:
            return True
    return False


def _in_sequence(run: ApplyRun, work: _Work, pno, words):
    """149r M2: the pages nearby carry numbers of the same sequence, in either band (a chapter's first page often has its folio at the foot)."""
    mine = _numbered(pno, words)
    return (
        sum(
            any(mine & n for _b, _l, n, _h in _matched_lines(run, work, q))
            for q in range(pno - NUM_NEAR, pno + NUM_NEAR + 1)
            if q != pno
        )
        >= NUM_PAGES
    )


def _release(run: ApplyRun, work: _Work, pno, L, bands_, lines):
    """227 (147b): the line's runs, each to be taken out of a tag that also holds other text, or why they can't be. A line
    that is first in its tag and set apart can also be a title's first line or a sentence's last word (149r), so a line in a
    heading must look like the running heads of other pages, and a lone number must fit the page numbers around it."""
    if L['untagged']:
        return None, 'part of the line is in no tag'
    if not stands_apart(L, lines, 'top' in bands_):
        return None, 'the line does not stand apart from the text'
    if not all(k in work.band_match[pno] for k in L['keys']):
        return None, 'a rule matched only part of the line'
    if not _rule_reads(run, work, pno, L, bands_):
        return None, 'no rule reads the whole line'
    runs, glyphs = _line_runs(run, pno, L)
    if any(
        min(L['bot'], c['bottom']) - max(L['top'], c['top']) <= 0.05
        for k in runs
        for c in glyphs[k]
        if c['text'].strip()
    ):
        return None, 'a run on the line goes on past it'
    owners, why = _owners_of(run, work, pno, runs)
    if owners is None:
        return None, why
    tags = {n.objgen: n for n in owners.values()}
    for n in tags.values():
        up = _chain_up(run, work, n)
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
    if (solid.isnumeric() or runheads.value(solid)) and not _in_sequence(run, work, pno, [solid]):
        return None, 'the number does not fit the page numbers around it'
    if any(_in_heading(run, work, n) for n in tags.values()) and not _head_elsewhere(run, work, pno, L, bands_):
        return None, 'it is part of a heading and does not look like the running heads on other pages'
    return owners, None


def _runs_under(run: ApplyRun, work: _Work, n, pno):
    if n.objgen not in work.under:
        rs = set(desc_runs(run, n, run.eff_pg.get(n.objgen)))
        work.under[n.objgen] = rs, any(r[0] is None for r in rs)
    return set(desc_runs(run, n, pno)) if work.under[n.objgen][1] else work.under[n.objgen][0]


def _close(run: ApplyRun, work: _Work, pno, L, rules_on_line):
    """The element that holds exactly this line, or why there is none."""
    if L['untagged']:
        return None, 'part of the line is in no tag'
    runs, _ = _line_runs(run, pno, L)
    owners, why = _owners_of(run, work, pno, runs)
    if owners is None:
        return None, why
    e = next(iter(owners.values()))
    for _ in range(200):  # up to the lowest element holding every run of the line
        if runs <= _runs_under(run, work, e, pno):
            break
        e = _parent(work, e)
        if e is None or not is_elem(run, e) or e.objgen == run.st.objgen:
            return None, 'no single element holds the whole line'
    if _runs_under(run, work, e, pno) != runs:
        return None, 'the element that holds the line also holds text off the line'
    return _whole_tag(run, work, e, runs, CLOSE_TYPES)


def _whole_tag(run: ApplyRun, work: _Work, e, runs, types, above=()):
    """Tag e, all of whose runs are to be hidden, as a target to take out whole, or why it can't be. above: types of CLOSE_NO it may stand in."""
    sub = _subtree(run, e)
    up = _chain_up(run, work, e)
    if any(mapped(run, S(x)) not in types for x in sub):
        return None, 'the line is in a structure that is not plain text'
    if any(mapped(run, S(x)) in CLOSE_NO and mapped(run, S(x)) not in above for x in up):
        return None, 'the line is inside the contents, a list, a table, a note or a link'
    if any(k_ in x for x in sub + up for k_ in ('/Alt', '/ActualText', '/E')):
        return None, 'its tag carries spoken or alternate text'
    if any(isinstance(k, pikepdf.Dictionary) and str(_type(run, k)) == '/OBJR' for x in sub for k in kids(run, x)):
        return None, 'its tag holds an object such as a link'
    if any(x.objgen in work.se for x in sub):
        return None, 'a bookmark points to its tag'
    refd, heads = _others(run, work)  # an /ID alone is no reference: the IDTree entry goes with the tag
    if any(x.objgen in refd for x in sub):
        return None, 'another part of the PDF points to its tag'
    if any('/ID' in x and bytes(x.ID) in heads for x in sub):
        return None, 'a table names its tag as a header'
    par = _parent(work, e)
    if par is None:
        return None, 'its tag is not in the structure tree'
    return (e, par, runs), None


def _same_tags(work: _Work, pno, tk, gone_el):  # the line's targets and every other target in the same tags
    return [
        k
        for k in work.on_page[pno]
        if k in work.target_rule
        and k in work.targets
        and (k in tk or (work.targets[k][0] is not None and work.targets[k][0].objgen in gone_el))
    ]


def _withdraw(work: _Work, pno, tk, gone_el, split, why, keys, untagged=False):
    """The line stays readable: its targets go (with every other run of the same tags), and each run gets its reason. Only a
    run that was a target is "withdrawn" (149r M3): band_outcomes tells by it which rule counts the line. A line that one tag
    owns whole is not "split across tags" (154r F3): that tag holds other text too, or the reason stands alone."""
    for k in _same_tags(work, pno, tk, gone_el):
        work.targets.pop(k, None)
        r_ = work.target_rule.pop(k, None)
        if r_ is not None:
            work.why_left[(r_, k)] = f'{WITHDRAWN} ({why})'
    own = [[e[0].objgen for e in work.elems_at.get(k) or []] for k in keys]
    whole = not untagged and all(len(o) == 1 and o == own[0] for o in own)
    more = why.removeprefix(NOT_ALONE[1] + '; ')
    said = f'the line is split across tags ({why})' if not whole else f'{SHARED_TAG} ({more})' if more != why else why
    for r_, k in split:
        work.why_left[(r_, k)] = f'{WITHDRAWN} ({why})' if k in tk else said


def _close_line(run: ApplyRun, work: _Work, pno, rp, vis, L):
    """One line of a band: a target whole already, closed into one tag, to be taken out of its tag (rel), or left readable."""
    bands_ = [b for b in ('top', 'bottom') if work.in_band(b, L['top'], pno)]
    if not bands_:
        return
    keys = L['keys']
    tk = [k for k in keys if k in work.targets and k in work.target_rule]
    split = [(ri, k) for ri, k in work.split_runs.get(pno, ()) if k in keys]
    if not tk and not split:
        return
    # spaces from gaps, as the rules read it
    line_text = excerpt(GT(run, sorted(L['text_chars'], key=lambda c: c['x0'])))
    if tk and len(tk) == len(keys) and not L['untagged']:
        if all(k in work.band_match[pno] for k in keys):
            return  # the whole line is a target already, and all of it matched
        ri0 = work.target_rule[tk[0]]  # body words in the head's tag: a body line
        gone_el = {work.targets[k][0].objgen for k in tk if work.targets[k][0] is not None}
        for k in _same_tags(work, pno, tk, gone_el):
            work.target_rule.pop(k, None)
            work.targets.pop(k, None)
        work.guard.append(
            {
                'page': pno,
                'rule': work.spec['text_rules'][ri0].get('label', 'text rule'),
                'index': ri0 + 1,
                'text': line_text,
                'line': line_text,
            }
        )
        work.guarded.update(keys)
        return
    ri = work.target_rule[tk[0]] if tk else split[0][0]
    got, why = _close(run, work, pno, L, rp)
    if got:
        e, par, runs = got
        by_rule = {}  # each run stays with the rule that matched it; a space run with the line's rule
        for k in runs:
            r_ = work.target_rule[k] if k in tk else work.left_rule.get(k, ri)
            rule = work.spec['text_rules'][r_]
            if r_ not in by_rule:
                props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Pagination')))
                if rule.get('subtype'):
                    props.Subtype = pikepdf.Name('/' + rule['subtype'])
                by_rule[r_] = props
            work.targets[k] = (e, par, by_rule[r_], rule.get('label', 'text rule'))
            work.target_rule[k] = r_
            work.on_page[k[0]][k] = None
        work.log_cl.append(
            {
                'page': pno,
                'rules': sorted(r_ + 1 for r_ in by_rule),
                'text': line_text,
                'element': mapped(run, S(e)),
                'runs': len(runs),
            }
        )
        return
    if why in NOT_ALONE:  # 147b: no tag holds the line alone; any other refusal stands
        owners, why2 = _release(run, work, pno, L, bands_, vis)
        if owners:
            work.rel.append({'pno': pno, 'owners': owners, 'tk': tk, 'ri': ri, 'text': line_text, 'bands': bands_})
            return
        why = f'{why}; {why2}'
    # all or none: every target on the line goes,
    gone_el = {work.targets[k][0].objgen for k in tk if work.targets[k][0] is not None}
    _withdraw(work, pno, tk, gone_el, split, why, keys, L['untagged'])


def _number_alone(run: ApplyRun, work: _Work, x):
    """The owners of a confirmed number's runs, or why it can't be hidden: release()'s checks but for its place on the page."""
    pno, L = x['pno'], x['L']
    runs, glyphs = _line_runs(run, pno, L)
    if L['untagged']:
        return None, 'part of the line is in no tag'
    if any(
        min(L['bot'], c['bottom']) - max(L['top'], c['top']) <= 0.05
        for k in runs
        for c in glyphs[k]
        if c['text'].strip()
    ):
        return None, 'a run on the line goes on past it'
    owners, why = _owners_of(run, work, pno, runs)
    if owners is None:
        return None, why
    for n in {n.objgen: n for n in owners.values()}.values():
        up = _chain_up(run, work, n)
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


def _place_numbers(run: ApplyRun, work: _Work, numbers):
    """The confirmed page numbers no rule hides: each joins the lines to take out (rel), or those only offered to a person."""
    taken = set(work.targets).union(*(x['owners'] for x in work.rel))
    offer = []
    for x in numbers:
        if taken.issuperset(x['L']['keys']):
            x['by_rule'] = True
            continue  # the rule itself hides it
        owners, x['why'] = (
            (None, 'part of the line is hidden by a rule')
            if not taken.isdisjoint(x['L']['keys'])
            else _number_alone(run, work, x)
        )
        if owners:
            (offer if x.get('offered') else work.rel).append({'pno': x['pno'], 'owners': owners, 'number': x})
    return offer


def _tags_out(run: ApplyRun, work: _Work, rel):
    """({run: (the tag taken out, its parent)}, None), or (…, (a line whose tag can't go, why, the runs under that tag))."""
    off = {k for x in rel for k in x['owners']} | set(work.targets)
    emptied = {}
    for x in rel:
        more = x['number']['in'] if 'number' in x else frozenset()
        for k, n in x['owners'].items():
            if k in work.targets:
                continue
            e = None
            up_ = n
            while (
                up_ is not None
                and is_elem(run, up_)
                and up_.objgen != run.st.objgen
                and _runs_under(run, work, up_, x['pno']) <= off
            ):
                e = up_
                up_ = _parent(work, up_)
                if up_ is None or mapped(run, S(up_)) not in RELEASE_TYPES | more:
                    break
            if e is None:
                continue
            got, why = _whole_tag(run, work, e, None, CLOSE_TYPES | RELEASE_TYPES | more, more)
            if not got:
                return emptied, (x, why, _runs_under(run, work, e, x['pno']))
            emptied[k] = got[:2]
    return emptied, None


def _settle_tags(run: ApplyRun, work: _Work, offer):
    """Which tags leave whole with their lines (emptied). A line whose tag cannot go stays readable, a number before any other."""
    while (tried := _tags_out(run, work, work.rel))[1]:
        x, why, with_ = tried[1]
        # a number is given up first: what the rule itself matched is hidden as it would be without the numbers
        if nums := [y for y in work.rel if 'number' in y and (y is x or not with_.isdisjoint(y['owners']))]:
            for y in nums:
                y['number']['why'] = why
            work.rel = [y for y in work.rel if not any(y is z for z in nums)]
            continue
        work.rel = [y for y in work.rel if y is not x]
        _withdraw(
            work,
            x['pno'],
            x['tk'],
            {work.targets[k][0].objgen for k in x['tk'] if k in work.targets and work.targets[k][0] is not None},
            [(r_, k) for r_, k in work.split_runs.get(x['pno'], ()) if k in x['owners']],
            why,
            x['owners'],
        )
    work.emptied = tried[0]
    while offer and (bad := _tags_out(run, work, work.rel + offer)[1]):
        gone = [y for y in offer if y is bad[0] or not bad[2].isdisjoint(y['owners'])] or offer
        for y in gone:
            y['number']['why'] = bad[1]
        offer = [y for y in offer if not any(y is z for z in gone)]


def _hide_line(run: ApplyRun, work: _Work, x):
    """One line taken out of a tag that keeps its other text, or a confirmed page number: now a target."""
    if 'number' in x:  # no rule's target: listed on its own (log['page_numbers'])
        rule = x['number']['rule']
        props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Pagination')))
        if rule.get('subtype'):
            props.Subtype = pikepdf.Name('/' + rule['subtype'])
        for k, n in x['owners'].items():
            e, par = work.emptied.get(k, (None, None))
            work.targets[k] = (
                e,
                par,
                props,
                morenumbers.UNPROVEN if x['number'].get('group') == 'unsure' else morenumbers.LABEL,
            )
            if e is None:
                work.released[k] = n
        x['number']['runs'] = set(x['owners'])
        return
    by_rule = {}
    for k, n in x['owners'].items():
        if k in work.targets:
            continue  # its own tag, hidden whole already
        r_ = work.left_rule.get(k, x['ri'])
        rule = work.spec['text_rules'][r_]
        if r_ not in by_rule:
            props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Pagination')))
            if rule.get('subtype'):
                props.Subtype = pikepdf.Name('/' + rule['subtype'])
            by_rule[r_] = props
        e, par = work.emptied.get(k, (None, None))
        work.targets[k] = (e, par, by_rule[r_], rule.get('label', 'text rule'))
        work.target_rule[k] = r_
        if e is None:
            work.released[k] = n
    # the headings the line was in, each with whether its tag goes with the line (154r F4): it does when the tag taken out is it or above it
    heads = [
        work.targets[k][0] is not None
        and any(y.objgen == work.targets[k][0].objgen for y in [h] + _chain_up(run, work, h))
        for k, n in x['owners'].items()
        for h in [n] + _chain_up(run, work, n)
        if mapped(run, S(h)) in HEADING_TYPES
    ]
    run.log.setdefault('band_lines_released', []).append(
        {
            'page': x['pno'],
            'rules': sorted({work.target_rule[k] + 1 for k in x['owners']}),
            'text': x['text'],
            'band': x['bands'][0],
            'elements': sorted({mapped(run, S(n)) for n in x['owners'].values()}),
            'runs': len(x['owners']),
            **({'heading': True} if heads else {}),
            **({'heading_removed': True} if heads and all(heads) else {}),
        }
    )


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
    work = _Work(spec, by_obj, elems_at, targets, target_rule, why_left, in_band, band_match, guard, guarded, released)
    band_rules = [(ri, r) for ri, r in enumerate(work.spec.get('text_rules', [])) if r.get('band') in ('top', 'bottom')]
    if not band_rules and not numbers:
        return
    work.rule_pages = collections.defaultdict(list)
    for ri, r in band_rules:
        for pno in pages_named(r['pages']):
            work.rule_pages[pno].append((ri, r))
    work.split_runs = collections.defaultdict(set)  # page -> runs a band rule matched whole but left split across tags
    for (ri, k), w in work.why_left.items():
        if w in ('the line is split across tags that also hold other runs', SHARED_TAG):
            work.split_runs[k[0]].add((ri, k))
    pages_ = sorted({k[0] for k in work.target_rule} | set(work.split_runs))
    _list_bookmarked(run, work)
    work.other_ = []

    work.found_ = {}

    work.under = {}  # tag -> (its runs, one of them has no page of its own): read once, no tag changes here

    work.log_cl = run.log.setdefault('band_lines_closed', [])
    work.rel = []
    work.left_rule = {}  # a run a rule matched but could not hide: credited to that rule if closed
    for r_, k_ in work.why_left:
        work.left_rule.setdefault(k_, r_)
    # page -> its band targets, in order (131r L3: not every target of the book per line)
    work.on_page = collections.defaultdict(dict)
    for k_ in work.target_rule:
        work.on_page[k_[0]][k_] = None

    for pno in pages_:
        rp = work.rule_pages.get(pno) or []
        if not rp:
            continue
        vis, _art = band_lines_of(run, pno)
        for L in vis:
            _close_line(run, work, pno, rp, vis, L)

    offer = _place_numbers(run, work, numbers)

    # a tag every run of which is hidden, line by line, would stay as an empty tag: it is taken out whole, or its lines stay

    _settle_tags(run, work, offer)
    for x in work.rel:
        _hide_line(run, work, x)
    if not work.log_cl:
        run.log.pop('band_lines_closed', None)
