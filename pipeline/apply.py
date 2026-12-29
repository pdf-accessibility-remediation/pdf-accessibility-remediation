"""apply.py — the executor.  No model calls, no decisions of its own.

    python apply.py ORIGINAL.pdf WORKORDER.json OUT.pdf

Reads the original PDF and a work order (the decisions), applies every decision with
pikepdf in ONE pass, and writes OUT.pdf plus OUT.log.json. The original is opened
read-only and never saved over. Element references in the work order are object numbers
in the ORIGINAL file ("1234 0"), which stay valid because everything happens in memory
before a single save.

Safety: every operation is guarded. An operation that fails, or whose target does not
look the way the work order assumes, is skipped and logged under "rejected" — it never
stops the run and never half-applies.

APPLY_DRAFT=1 (set by the review page's Build a draft PDF, review/core.py draft_pdf): the output also gets a
/RemediationDraft entry in its document information, which says it is not final. Screen readers never read it (the
title and the tags are the same as without it); Acrobat shows it under Properties > Custom. The same mark is in the
XMP metadata (pdfx:RemediationDraft), so a copy saved by a program that drops one of the two is still known as a draft
(lib/support.py draft()). A finished PDF has neither.
"""

import sys, os, json, re, bisect, collections, decimal, hashlib, itertools, statistics, unicodedata, difflib
from collections.abc import Callable, Iterator
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (
    plumb_fix,
    listrule,
    gaptext,
    langtag,
    plpages,
    readorder,
    scripts,
    fontname,
    tablegrid,
    pagereads,
    mcsplit,
    langreq,
    keptscans,
    strays,
    tagfix,
    langjoin,
    hyphens,
    ocrwords,
    spokenwords,
    tablecells,
    glyphtext,
    backmatter,
    ocrfix,
    ocrgap,
    opwords,
    hidfont,
    latefig,
)  # plumb_fix first: it patches pdfplumber
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them
from lib import tablereview, textpages, scantables  # #227: what a person approved beside the page
from lib import (
    pagefig,
    inputrole,
    bands,
    topics,
    runheads,
)  # #223: the one page-figure test; the input's role, band rule, and running-head labels
from lib import (
    edgelines,
    topheads,
)  # #227: whether a line that a rule hides and the work order makes a heading is a running head
from lib import bandlines, structrows  # #227: a running head's whole line, and its words without the page number
from lib import (
    contents,
    contentsheads,
)  # #227: a contents page read from its printed lines (fix_contents), and the headings it names
from lib import orphans  # #227: where on its page a text that no tag owns is read (op_adopt_orphans)
from lib import (
    headlist,
)  # #227: every heading of the result in reading order, for the review page's check of the levels
from lib import headgroups  # #227: lines that a person made headings, many in one step (op_heading_groups)
from lib import joinheads  # #227: a chapter's label or subtitle folded into its title (op_join)
from lib import (
    captionlevels,
)  # #227: captions with the level that other headings with their words have (settle_caption_levels)
from lib import (
    rulemisses,
    unhiddenheads,
)  # #227: the hiding rules that hid nothing, and the headings they were written for (op_unhidden_heads)
from lib import ruleheads  # #227: what a person chose for the headings that a rule added or changed (fix_rule_headings)
from lib import (
    oddlines,
    keeplines,
)  # #227: hidden lines that look like neither a running head nor a page number, and what a person chose for them
from lib import pagenums, morenumbers  # #227: page numbers that the book confirms and the AI's rule missed
from lib import ruleowners  # #227: which hiding rules a line belongs to (more_numbers, every_line)
from lib import latetext  # #227: text read far after its page, and the place a person gives it (op_move_text)
from lib import plainwhy  # #227: why a section was not moved, in words
from lib import affixes  # #227: an affix the book cites with its hyphen, at a line's end (_op_hyphens)
from lib import linkalts  # #227: a link's alt text that says less than its printed words (links_as_they_were)
from lib import linknames  # #227: what a link in a contents entry says (name_contents_links)
from lib import listkids  # #227: tags directly in a list that need an item of their own (fix_list_kids)
from lib import hiddenlines, restoreline  # #227: lines that intake left hidden, read aloud again (restore_hidden_lines)
from lib import (
    licencelinks,
)  # the printed name of a Creative Commons licence, for a link that says only its address (describe_url_links)
from lib import dropcaps  # #227: a paragraph's large first letter in a tag of its own
from lib import settings  # the environment variables
from lib import apply_run, apply_tree  # what the run keeps, and the tag tree
from lib import apply_notes  # #227: endnotes read from their printed lines
from lib.apply_tree import BLOCK_PARENTS, FORM_GEN, GROUPING, S, _og, norm_ws, same, skey, without
from lib.sections import excerpt
from lib.workorder_check import STANDARD_TYPES, pages_named
import pikepdf, pdfplumber
import fontTools.cffLib, fontTools.ttLib, fontTools.fontBuilder  # noqa: F401  required: reads font programs (no silent skip)

# The run (lib/apply_run.py): the arguments and the work order checked, the PDF open, the tag tree repaired and indexed. What
# the run keeps has a name of its own here too, for the steps below. Only what is never replaced does: the names that
# lib/apply_run.py lists as set again during a run are always read from the run.
run = apply_run.start(sys.argv[1:])
apply_tree.setup(run)

ROLE, TRIAL, SRC, WO, OUT, READ = run.ROLE, run.TRIAL, run.SRC, run.WO, run.OUT, run.READ
wo, SIGNED, PREPARED = run.wo, run.SIGNED, run.PREPARED
pdf, pages, pidx, labels, CITED = run.pdf, run.pages, run.pidx, run.labels, run.CITED
st, PL, RI, log = run.st, run.PL, run.RI, run.log
eff_pg, parent_of, owner, fowner = run.eff_pg, run.parent_of, run.owner, run.fowner
RMAP, JOIN_STARTS, STRAY_EMPTIED = run.RMAP, run.JOIN_STARTS, run.STRAY_EMPTIED
NOTES, TOC_PAGES, INDEX_FROM = run.NOTES, run.TOC_PAGES, run.INDEX_FROM

PG = run.bind(apply_run.PG)
PGR = run.bind(apply_run.PGR)
_stale = run.bind(apply_run._stale)
guarded = run.bind(apply_run.guarded)
obj = run.bind(apply_run.obj)
ok = run.bind(apply_run.ok)
reject = run.bind(apply_run.reject)
rule_fix = run.bind(apply_run.rule_fix)

KidSets = run.bind(apply_tree.KidSets)
_index_add = run.bind(apply_tree._index_add)
_index_drop = run.bind(apply_tree._index_drop)
_index_without = run.bind(apply_tree._index_without)
_parsed = run.bind(apply_tree._parsed)
_type = run.bind(apply_tree._type)
all_elems = run.bind(apply_tree.all_elems)
artifact_form = run.bind(apply_tree.artifact_form)
block_of = run.bind(apply_tree.block_of)
detach = run.bind(apply_tree.detach)
elem_text = run.bind(apply_tree.elem_text)
form_runs = run.bind(apply_tree.form_runs)
index_fresh = run.bind(apply_tree.index_fresh)
is_container = run.bind(apply_tree.is_container)
is_elem = run.bind(apply_tree.is_elem)
is_mcr = run.bind(apply_tree.is_mcr)
is_objr = run.bind(apply_tree.is_objr)
is_pmcr = run.bind(apply_tree.is_pmcr)
kid_key = run.bind(apply_tree.kid_key)
kids = run.bind(apply_tree.kids)
kids_kept = run.bind(apply_tree.kids_kept)
last_on_pages = run.bind(apply_tree.last_on_pages)
mapped = run.bind(apply_tree.mapped)
mc_entry_index = run.bind(apply_tree.mc_entry_index)
mc_text = run.bind(apply_tree.mc_text)
mcr = run.bind(apply_tree.mcr)
new_elem = run.bind(apply_tree.new_elem)
nt_find = run.bind(apply_tree.nt_find)
own_mcids = run.bind(apply_tree.own_mcids)
own_runs = run.bind(apply_tree.own_runs)
page_forms = run.bind(apply_tree.page_forms)
pt_arr = run.bind(apply_tree.pt_arr)
pt_form_arr = run.bind(apply_tree.pt_form_arr)
pt_set = run.bind(apply_tree.pt_set)
pt_set_key = run.bind(apply_tree.pt_set_key)
pt_set_mcid = run.bind(apply_tree.pt_set_mcid)
reindex = run.bind(apply_tree.reindex)
run_of = run.bind(apply_tree.run_of)
set_kids = run.bind(apply_tree.set_kids)
tree_set = run.bind(apply_tree.tree_set)


# ================================================================== 1. artifacts (the only page-content edit)
def runs_by_key(pno, keep=None):
    """{(page, stream, MCID): its characters in page order} for page pno: the band rules' runs, page and form apart (#166)."""
    by = collections.defaultdict(list)
    for c in PL.pages[pno - 1].chars:
        if c.get('mcid') is not None:
            k = (pno, c.get('mcs'), c['mcid'])
            if keep is None or keep(k):
                by[k].append(c)
    return by


def form_of(pno, sk):
    """The form drawn directly from page pno whose stream key is sk, or None."""
    return next((d['form'] for d in _page_forms(pno)['direct'].values() if skey(d['form']) == sk), None)


def form_run_why(r):
    """#166: why form run r = (page, stream, MCID) can't become an artifact inside its form (#165's conditions: drawn once,
    directly from its page, outside the page's marked content, readable, no spoken text of its own), or None."""
    pno, sk, m = r
    if sk == FORM_GEN:
        return FORM_GEN
    if sk == plumb_fix.DIRECT:
        return 'text inside a form that was not read'
    f = form_of(pno, sk)
    if f is None:
        return 'the text is drawn inside a nested form'
    if '/BBox' not in f:
        return 'text inside a form that was not read'  # pdfminer skips a form with no /BBox (review 02, stage A)
    return _form_check(pno, m, f)


_HIDDEN = set()  # (page, MCID): text this run hid from screen readers (a running head, text off the page)


def misfit(pno, m):
    """Why a language place has fewer characters than it was found with (#227): the run was hidden earlier in this run, so
    there is nothing left to tag, or its characters really don't line up."""
    return (
        langreq.HIDDEN_WHY
        if (pno, m) in _HIDDEN and not run_chars(pno, m)
        else 'the characters do not line up with the text'
    )


def pages_text(ps):
    """PDF page numbers as runs: "PDF 3, PDF 5–9" (PGR's wording for each run)."""
    ps, out, i = sorted(set(ps)), [], 0
    while i < len(ps):
        j = i
        while j + 1 < len(ps) and ps[j + 1] == ps[j] + 1:
            j += 1
        out.append(PGR(ps[i], ps[j]))
        i = j + 1
    return ', '.join(out)


def band_lines_of(pno):
    """70c: (visible lines, artifact lines) of page pno, the characters clustered by vertical overlap, whitespace left out (as
    the band rules see a line). Each line: {top, chars, keys (its marked runs, page and form apart), untagged (a visible
    character in no marked content)}."""
    vis, art = [], []
    for c in sorted((c for c in PL.pages[pno - 1].chars if c['text'].strip()), key=lambda c: (c['top'], c['x0'])):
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
    sp = [
        c for c in PL.pages[pno - 1].chars if not c['text'].strip()
    ]  # the spaces between a line's glyphs, for its text only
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


CLOSE_TYPES = {
    'P',
    'Span',
    'NonStruct',
    'Private',
}  # 70c A-executor: an element closure may take, and its descendants' types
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
}  # never above or inside it
WITHDRAWN = 'part of the line is in another tag, so the whole line stays visible'  # a target given up, all or none
HEADING_TYPES = {'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6'}
RELEASE_TYPES = {'P', 'Span', 'NonStruct', 'Private'} | HEADING_TYPES  # 147b: a tag a line's runs may be taken out of
SHARED_TAG = 'its tag holds other text too'
NOT_ALONE = ('no single element holds the whole line', 'the element that holds the line also holds text off the line')
HEAD_PAGES, HEAD_SIZE, HEAD_PT = (
    3,
    0.25,
    12,
)  # 149r M1: a head in a heading tag needs this many other pages with one of its type size (within 25 %) and height
NUM_PAGES, NUM_NEAR = (
    2,
    8,
)  # 149r M2: a lone number needs this many pages, within this many each way, numbered in its sequence
_MARK_ALT = {}


def marked_alt(pno):
    """MCIDs of page pno's own content whose marks carry /ActualText, /Alt or /E (a named property list too)."""
    if pno not in _MARK_ALT:
        res = _inherited(pages[pno - 1], '/Resources') or {}
        props = res.get('/Properties') or {}
        out = set()
        for ins in _parsed(pages[pno - 1]):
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
        _MARK_ALT[pno] = out
    return _MARK_ALT[pno]


def whole_lines(
    spec, by_obj, elems_at, targets, target_rule, why_left, in_band, band_match, guard, guarded, released, numbers=()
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

    ol = pdf.Root.get('/Outlines')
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

        if '/ParentTree' in st:
            tree(st.ParentTree, True)
        if '/IDTree' in st:
            tree(st.IDTree, False)

        def children_array(a):  # a tag's children held as their own array object (its kids, in order)
            ds = [x for x in a if isinstance(x, pikepdf.Dictionary)]
            p = ds[0].get('/P') if ds and is_se(ds[0]) else None
            return isinstance(p, pikepdf.Dictionary) and [
                x.objgen for x in kids(p) if isinstance(x, pikepdf.Dictionary)
            ] == [x.objgen for x in ds]

        refd, heads = set(), set()

        def scan(o, root, se_):
            for k, v in o.items() if isinstance(o, pikepdf.Dictionary) else ((None, v) for v in o):
                if k == '/P' or (k == '/K' and (se_ or root)) or (root and k in ('/ParentTree', '/IDTree')):
                    continue
                if k == '/Headers':
                    heads.update(
                        bytes(x) for x in (v if isinstance(v, pikepdf.Array) else [v]) if isinstance(x, pikepdf.String)
                    )  # one ID or a list
                if isinstance(v, (pikepdf.Dictionary, pikepdf.Array)):
                    if v.is_indirect:
                        refd.add(v.objgen)
                    else:
                        scan(v, False, False)

        later = []
        for o in pdf.objects:
            if isinstance(o, pikepdf.Array) and children_array(o):
                later.append(o)
                continue
            if isinstance(o, (pikepdf.Dictionary, pikepdf.Array)) and o.objgen not in skip:
                scan(o, o.objgen == st.objgen, is_se(o))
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
            if p is None or not is_elem(p) or p.objgen == st.objgen:
                break
            out.append(p)
            n = p
        return out

    def subtree(n, acc=None, d=0):
        acc = [] if acc is None else acc
        acc.append(n)
        for k in kids(n):
            if is_elem(k) and d < 50:
                subtree(k, acc, d + 1)
        return acc

    def line_runs(pno, L):
        """(the line's visible runs and the whitespace runs whose glyphs stand on it, its page's glyphs by run)."""
        top, bot = L['top'], L['bot']
        runs = set(L['keys'])
        ws = collections.defaultdict(list)  # whitespace-only runs, proven on the line by their glyphs
        for c in PL.pages[pno - 1].chars:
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
                f = None if k[1] is None else form_of(pno, k[1])
                arrs[k[1]] = pt_arr(pno) if k[1] is None else (pt_form_arr(f) if f is not None else None)
            why = (
                form_run_why(k) if k[1] is not None else None
            )  # #166: a form run only when it can be hidden in its form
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
        if marked_alt(pno) & {k[2] for k in runs if k[1] is None}:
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
            return {ri for ri, rx in rs if any(x.fullmatch(t) for x in rx for t in (raw.strip(), norm_ws(raw), GT(cs)))}

        cs = sorted(L['text_chars'], key=lambda c: c['x0'])
        words = GT(cs).split()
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
        return any(mapped(S(x)) in HEADING_TYPES for x in [n] + chain_up(n))

    def look(pno, L, band):
        """(type size, distance from the page's edge) of a line."""
        vt, vb = PL.pages[pno - 1].vis[1], PL.pages[pno - 1].vis[3]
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
            for L in band_lines_of(pno)[0] if band_match.get(pno) else []:
                bs = [b for b in ('top', 'bottom') if in_band(b, L['top'], pno)]
                if L['untagged'] or not all(k in band_match[pno] for k in L['keys']) or not rule_reads(pno, L, bs):
                    continue
                words = GT(sorted(L['text_chars'], key=lambda c: c['x0'])).split()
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
            if mapped(S(n)) not in RELEASE_TYPES:
                return None, 'the line is in a structure that is not plain text'
            if any(mapped(S(x)) in CLOSE_NO for x in up):
                return None, 'the line is inside the contents, a list, a table, a note or a link'
            if any(k_ in x for x in [n] + up for k_ in ('/Alt', '/ActualText', '/E')):
                return None, 'its tag carries spoken or alternate text'
            # the tag's own runs on this page, in reading order; text in a tag inside it (a Span before the head) isn't seen here,
            # which costs nothing: only the line's own runs ever leave the tag (149r L3)
            on = [r for r in own_runs(n, eff_pg.get(n.objgen) or pno) if r[0] == pno]
            at = [i for i, r in enumerate(on) if r in runs]
            if at[-1] - at[0] + 1 != len(at) or not (at[0] == 0 if 'top' in bands_ else at[-1] == len(on) - 1):
                return None, 'the line stands in the middle of its tag'
        solid = re.sub(
            r'[\W_]+', '', ''.join(c['text'] for c in sorted(L['text_chars'], key=lambda c: c['x0']))
        )  # "- 12 -", "1 2": 12
        if (solid.isnumeric() or runheads.value(solid)) and not in_sequence(pno, [solid]):
            return None, 'the number does not fit the page numbers around it'
        if any(in_heading(n) for n in tags.values()) and not head_elsewhere(pno, L, bands_):
            return None, 'it is part of a heading and does not look like the running heads on other pages'
        return owners, None

    under = {}  # tag -> (its runs, one of them has no page of its own): read once, no tag changes here

    def runs_under(n, pno):
        if n.objgen not in under:
            rs = set(desc_runs(n, eff_pg.get(n.objgen)))
            under[n.objgen] = rs, any(r[0] is None for r in rs)
        return set(desc_runs(n, pno)) if under[n.objgen][1] else under[n.objgen][0]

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
            if e is None or not is_elem(e) or e.objgen == st.objgen:
                return None, 'no single element holds the whole line'
        if runs_under(e, pno) != runs:
            return None, 'the element that holds the line also holds text off the line'
        return whole_tag(e, runs, CLOSE_TYPES)

    def whole_tag(e, runs, types, above=()):
        """Tag e, all of whose runs are to be hidden, as a target to take out whole, or why it can't be. above: types of CLOSE_NO it may stand in."""
        sub = subtree(e)
        up = chain_up(e)
        if any(mapped(S(x)) not in types for x in sub):
            return None, 'the line is in a structure that is not plain text'
        if any(mapped(S(x)) in CLOSE_NO and mapped(S(x)) not in above for x in up):
            return None, 'the line is inside the contents, a list, a table, a note or a link'
        if any(k_ in x for x in sub + up for k_ in ('/Alt', '/ActualText', '/E')):
            return None, 'its tag carries spoken or alternate text'
        if any(isinstance(k, pikepdf.Dictionary) and str(_type(k)) == '/OBJR' for x in sub for k in kids(x)):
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

    log_cl = log.setdefault('band_lines_closed', [])
    rel = []
    left_rule = {}  # a run a rule matched but could not hide: credited to that rule if closed
    for r_, k_ in why_left:
        left_rule.setdefault(k_, r_)
    on_page = collections.defaultdict(
        dict
    )  # page -> its band targets, in order (131r L3: not every target of the book per line)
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
        vis, _art = band_lines_of(pno)
        for L in vis:
            bands_ = [b for b in ('top', 'bottom') if in_band(b, L['top'], pno)]
            if not bands_:
                continue
            keys = L['keys']
            tk = [k for k in keys if k in targets and k in target_rule]
            split = [(ri, k) for ri, k in split_runs.get(pno, ()) if k in keys]
            if not tk and not split:
                continue
            line_text = excerpt(
                GT(sorted(L['text_chars'], key=lambda c: c['x0']))
            )  # spaces from gaps, as the rules read it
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
                        'element': mapped(S(e)),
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
            gone_el = {
                targets[k][0].objgen for k in tk if targets[k][0] is not None
            }  # all or none: every target on the line goes,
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
            if mapped(S(n)) not in RELEASE_TYPES | x['in']:
                return None, 'the line is in a structure that is not plain text'
            if any(mapped(S(y)) in CLOSE_NO - x['in'] for y in up):
                return None, 'the line is inside the contents, a list, a table, a note or a link'
            if any(k_ in y for y in [n] + up for k_ in ('/Alt', '/ActualText', '/E')):
                return None, 'its tag carries spoken or alternate text'
            on = [r for r in own_runs(n, eff_pg.get(n.objgen) or pno) if r[0] == pno]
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
                while up_ is not None and is_elem(up_) and up_.objgen != st.objgen and runs_under(up_, x['pno']) <= off:
                    e = up_
                    up_ = parent(up_)
                    if up_ is None or mapped(S(up_)) not in RELEASE_TYPES | more:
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
            if mapped(S(h)) in HEADING_TYPES
        ]
        log.setdefault('band_lines_released', []).append(
            {
                'page': x['pno'],
                'rules': sorted({target_rule[k] + 1 for k in x['owners']}),
                'text': x['text'],
                'band': x['bands'][0],
                'elements': sorted({mapped(S(n)) for n in x['owners'].values()}),
                'runs': len(x['owners']),
                **({'heading': True} if heads else {}),
                **({'heading_removed': True} if heads and all(heads) else {}),
            }
        )
    if not log_cl:
        log.pop('band_lines_closed', None)


def band_outcomes(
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
    cache, out, titles = (
        lines_on if lines_on is not None else {},
        [],
        titles or {},
    )  # titles: also the lines KEPT, LABEL_KEPT and MADE keep readable
    pats = [gaptext.rule_patterns(r.get('regex', '.*')) for r in spec.get('text_rules', [])]
    hid = collections.defaultdict(list)  # rule -> the lines it hid, as lib/bandlines.py reads them
    left_by = collections.defaultdict(set)  # run -> the rules that matched it and could not hide it
    for r_, k_ in why_left:
        left_by[k_].add(r_)

    def forms_of(cs):
        cs = sorted(cs, key=lambda c: c['x0'])
        raw = ''.join(c['text'] for c in cs)
        return (raw.strip(), norm_ws(raw), GT(cs)), re.sub(r'\s+', '', raw)

    def as_line(L, text, band, pno):
        vt, vb = PL.pages[pno - 1].vis[1], PL.pages[pno - 1].vis[3]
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
                cache[pno] = band_lines_of(pno)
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
                refused_here = not whole and any(
                    (ri, k) in why_left for k in keys
                )  # it matched a run here and could not hide it
                if keys and numbers.issuperset(keys):
                    seen = True
                    continue
                if (
                    keys and keys[0] in titles and not tk
                ):  # the section's title: named once, by the rule it was found with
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
                if not (
                    full or spaced or mine or run_by_run or refused_here
                ):  # run_by_run: the rule matched each run on its own
                    if not whole:
                        other = True  # visible text in its band this rule doesn't account for: no evidence it's empty
                    continue
                if whole:  # hidden, by this rule or by another one whose line this rule matches too
                    if mine or full or spaced:
                        res['hidden'][str(pno)] = res['hidden'].get(str(pno), 0) + 1
                        seen = True
                        hid[ri].append(as_line(L, f[2], band, pno))
                        if (
                            mine and reach_of is not None and reach_of(band, L['top'], pno) == 'zone'
                        ):  # 137b: for a person to check
                            res.setdefault('zone', []).append(
                                {'page': pno, 'text': excerpt(f[2])}
                            )  # only when there is one
                    continue
                seen = True
                rest = [k for k in keys if k not in tk and ri not in left_by[k]]  # runs that aren't this rule's
                wd = [
                    k for k in keys if why_left.get((ri, k), '').startswith(WITHDRAWN)
                ]  # its targets, withdrawn with the line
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
        lbl = (
            topics.clean_rh_label(label) or label
        )  # the wording is anchored on "(rule N)": lib/topics.py EXEC_PATTERNS
        if res['left']:
            ps = sorted({x['page'] for x in res['left']})
            whys = collections.Counter(x['why'] for x in res['left'])
            why = '; '.join(f'{w} ({n} line{"" if n == 1 else "s"})' for w, n in whys.most_common())
            if band == 'top':
                log['deferred'].append(
                    {
                        'what': f'running head "{lbl}" (rule {ri + 1}) left visible on {pages_text(ps)}',
                        'why': why,
                        'pages': ps,
                        'rule': ri + 1,
                    }
                )
            else:
                log['deferred'].append(
                    {
                        'what': f'running foot "{lbl}" (rule {ri + 1}) left visible on {pages_text(ps)}',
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
                log['deferred'].append(
                    {
                        'what': f'running head "{lbl}" (rule {ri + 1}) hid nothing on {pages_text(ps)}',
                        'why': why,
                        'pages': ps,
                        'rule': ri + 1,
                    }
                )
            else:
                log['deferred'].append(
                    {
                        'what': f'running foot "{lbl}" (rule {ri + 1}) hid nothing on {pages_text(ps)}',
                        'why': why,
                        'pages': ps,
                        'rule': ri + 1,
                    }
                )
        out.append(res)
    if out:
        log['band_rules'] = out
    if out and owned is not None:
        off_range(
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


def rule_pages(ps):
    return (
        PGR(*ps) if len(ps) == 2 else pages_text(ps)
    )  # a hiding rule's pages in words: a range, or the pages it lists


NONSENSE = ('Qzx jjq wvu', 'QZX JJQ WVU')  # a pattern that takes these takes any words: it names no head


def off_range(rules, pats, out, hid, cache, targets, form_mcids, in_band, guarded, owned, forms_of, as_line):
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
    for pno in range(1, len(PL.pages) + 1):
        here = [ri for ri in seek if not covers(ri, pno)]
        if not here:
            continue
        if pno not in cache:
            cache[pno] = band_lines_of(pno)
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
            kept = not guarded.isdisjoint(
                ks
            )  # the line guard kept a run of it: with a raised note number it's a body line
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
            f'rule {n} ("{topics.clean_rh_label(by[n - 1]["label"]) or by[n - 1]["label"]}", {rule_pages(by[n - 1]["pages"])}) on {pages_text(ps)}'
            for n, ps in rs.items()
        )

    title = "each has a running head's words but may be the section's title. Mark it as decoration only if it is a running head"
    pages = sorted({p for rs in (missed, unclear) for ps in rs.values() for p in ps})
    if missed:
        log['deferred'].append(
            {
                'what': f'Running heads still read aloud on pages their hiding rule leaves out: {named(missed)}',
                'why': "the same words stand at the same height as the running heads that were hidden, but the rule's pages don't include these. Check them on the page and "
                'mark them as decoration' + (f'; also check {named(unclear)}: {title}' if unclear else ''),
                'pages': pages,
                'off_range': True,
            }
        )
    else:
        log['deferred'].append(
            {
                'what': f'Lines to check on pages a hiding rule leaves out: {named(unclear)}',
                'why': title,
                'pages': pages,
                'off_range': True,
            }
        )


SAME_DRAWING = 'one drawing puts this line on several pages, and screen readers read it on one of them'  # #227 (296r): why a rule left it, which is no failure
KEPT, LABEL_KEPT, MADE = (
    -1,
    -2,
    -3,
)  # in op_artifacts' titles, in a rule's place: a line a person keeps readable, a chapter's or part's label that stays so, and a line the work order makes a heading


def line_place(pno, L):
    """('top' or 'bottom', how far line L stands from that edge of the visible page)."""
    vt, vb = PL.pages[pno - 1].vis[1], PL.pages[pno - 1].vis[3]
    return ('top', L['top'] - vt) if L['top'] - vt < vb - L['top'] else ('bottom', vb - L['top'])


def line_words(L):
    return norm_ws(GT(sorted(L['text_chars'], key=lambda c: c['x0'])))


def chosen_lines(lines_of):
    """#227 (249r section 4): the lines a person keeps readable or hides again (the work order's keep_lines): [(entry, the line or None,
    whether the PDF hides it already)]. A faulty entry is refused by itself, so it never stops the hiding step."""
    items, out = wo.get(keeplines.KEY) or [], []
    if not isinstance(items, list):
        reject(keeplines.KEY, 'not a list of lines')
        return out
    for it in items:
        if bad := keeplines.faulty(it):
            reject(keeplines.KEY, bad)
            continue
        best = None
        for was, Ls in enumerate(lines_of(it['page']) if 1 <= it['page'] <= len(PL.pages) else ()):
            for L in Ls:
                rank = keeplines.rank(it, line_words(L), *line_place(it['page'], L))
                if rank is not None and (best is None or (was, rank) < best[0]):
                    best = ((was, rank), L)
        out.append((it, best and best[1], bool(best and best[0][0])))
    return out


def hidden_lines(targets, target_rule, form_rule, lines_of):
    """#227: (the lines the hiding rules hide, those with a number near the top or bottom that stay as they are, {page: the label
    the PDF gives it}) as lib/oddlines.py compares them. Each keeps its line of the page under 'L'; a line only part of which is
    hidden is judged by that part."""
    hidden, others = [], []
    for pno in range(1, len(PL.pages) + 1):
        for was, Ls in enumerate(lines_of(pno)):
            for L in Ls:
                edge, at = line_place(pno, L)
                at_ = {'edge': edge, 'L': L}
                mine = (
                    {} if was else {k: r for k in L['keys'] if (r := target_rule.get(k, form_rule.get(k))) is not None}
                )
                if not mine:
                    if (
                        at <= oddlines.EDGE
                        and (x := bandlines.line(L['text_chars'], line_words(L), pno, at))['numbers']
                    ):
                        others.append({**x, **at_})
                    continue
                whole = not L['untagged'] and all(k in targets or k in form_rule for k in L['keys'])
                cs = [c for c in L['text_chars'] if whole or (pno, c.get('mcs'), c.get('mcid')) in mine]
                if any(c['text'].strip() for c in cs):
                    hidden.append(
                        {
                            **bandlines.line(cs, norm_ws(GT(sorted(cs, key=lambda c: c['x0']))), pno, at),
                            **at_,
                            'rule': min(mine.values()) + 1,
                        }
                    )
    return hidden, others, {n: str(p.label) for n, p in enumerate(pdf.pages, 1)} if '/PageLabels' in pdf.Root else {}


KEPT_RUNS = set()  # the runs of the lines a person kept readable (_nl_kept)
KEPT_AS_TEXT = set()  # tags of a number a person kept readable: a paragraph, whatever the work order makes of them
MORE_HEADS = settings.not_off('APPLY_MORE_HEADS')
HEAD_ADDED = 'running head on a page no rule covers'
HEADS_AT = []  # how far from its page's top each hidden running head stands (fix_contents_heads)


def ai_order():
    """The AI's own work order: this one, or the one kept beside it when a person reviewed it. {} when that one isn't there."""
    try:
        return json.load(
            open(os.path.join(os.path.dirname(os.path.abspath(WO)), 'workorder.ai.json'), encoding='utf-8')
        )
    except (OSError, ValueError):
        return {} if wo.get('reviewed_by') else wo


PROVEN = {}  # the page numbers that the book confirms, worked out on the PDF as it came in (prove_numbers)
MORE_NUMBERS = settings.not_off('APPLY_MORE_NUMBERS')


def prove_numbers():
    """#227 (271r): before any step has hidden a line, so that a rule of the AI's never confirms another. Not on a remediated PDF that a person
    edited: what is hidden there was hidden by the last run, and stays so."""
    if not MORE_NUMBERS or ROLE == 'handedit' and morenumbers.KEY not in wo and not inputrole.edited_original(SRC):
        return
    seen = {}

    def chain_of(p, sk, m):
        if (p, sk, m) not in seen:
            n = (
                owner.get((p, m))
                if sk is None
                else next((el for el, f in fowner.get((p, m)) or () if skey(f) == sk), None)
            )
            out = []
            while n is not None and is_elem(n) and n.objgen != st.objgen and len(out) < 200:
                out.append(mapped(S(n)))
                n = parent_of.get(n.objgen)
            seen[p, sk, m] = out or None
        return seen[p, sk, m]

    given = {i: str(p.label) for i, p in enumerate(pdf.pages, 1)} if '/PageLabels' in pdf.Root else None
    pages_ = [pagenums.edge_lines(PL.pages[p - 1], p, chain_of) for p in range(1, len(PL.pages) + 1)]
    CITED.update(pagenums.disputed({pg['page']: pagenums.edge_numbers_of(pg) for pg in pages_}, given))
    if CITED:
        log['label_says'] = {str(p): t for p, t in sorted(CITED.items())}
    ask = []
    PROVEN.update(pages=pages_, labels=given, numbers=pagenums.proof(pages_, given, len(PL.pages), ask)[0], ask=ask)


def op_artifacts(spec):
    elems = []
    stack = [(k, st, None) for k in kids(st)]
    while stack:
        n, par, pg = stack.pop()
        if not is_elem(n):
            continue
        pg = pidx[n.Pg.objgen] if '/Pg' in n else pg
        for k in kids(n):
            if is_elem(k):
                stack.append((k, n, pg))
        elems.append((n, par, own_runs(n, pg)))  # (page, stream, MCID): page and form runs apart (#166)
    by_obj = {n.objgen: (n, par, ms) for n, par, ms in elems}
    targets = {}
    target_rule = {}  # 70c A-report: run -> the index of the band rule that targeted it
    released, shared = (
        {},
        {},
    )  # 147b: run -> the tag it is taken out of; run (None: no rule's) -> its refusals in take()

    def take(n, par, ms, props, label, ri=None, at=None):
        """Targets element n's one run; returns why it can't (and rejects it), or None."""
        if len(ms) != 1 or len(kids(n)) != 1:
            rec = reject(f'artifact {label} {n.objgen}', 'element is not a single marked-content run', one_tag=True)
            shared.setdefault(None if ri is None else ms[0] if at is None else at, []).append(rec)
            return SHARED_TAG
        why = (
            form_run_why(ms[0]) if ms[0][1] is not None else None
        )  # #166: a form run only when it can be hidden in its form
        if why:
            reject(f'artifact {label} {n.objgen}', why, one_tag=True)
            return why
        targets[ms[0]] = (n, par, props, label)
        if ri is not None:
            target_rule[ms[0]] = ri
        return None

    for item in spec.get('elements', []):
        o = obj(item['obj'])
        hit = by_obj.get(o.objgen)
        if hit is None:
            reject(f'artifact {item["obj"]}', 'not in the structure tree')
            continue
        if S(hit[0]) == 'Figure' and not glyphtext.is_person_decision(
            SIGNED, item
        ):  # #125 (H1): never artifact inline glyph images automatically
            pg_g = eff_pg.get(hit[0].objgen) or min((p for p, _sk, _m in hit[2] if p), default=None)
            if pg_g and glyph_in_text_figure(hit[0], pg_g):
                reject(
                    f'artifact {item["obj"]}',
                    f'tiny glyph image inside running text on {PG(pg_g)} (Figure {item["obj"]}) refused as decoration; left for a person',
                )
                log.setdefault('artifact_refused_glyph_in_text', []).append(
                    {'obj': item['obj'], 'page': pg_g, 'label': item.get('label') or 'glyph'}
                )
                continue
        if (
            UNREADABLE and S(hit[0]) == 'Figure' and not glyphtext.is_person_decision(SIGNED, item)
        ):  # #227 (231b): the page's text can't stand in for it
            pg_u = eff_pg.get(hit[0].objgen) or min((p for p, _sk, _m in hit[2] if p), default=None)
            if pg_u in UNREADABLE and page_scan_figure(hit[0], pg_u):
                why = keptscans.UNREADABLE_WHY[UNREADABLE[pg_u]]
                reject(
                    f'artifact {item["obj"]}',
                    f'the page scan of {PG(pg_u)} (Figure {item["obj"]}) refused as decoration: {why}; left for a person',
                )
                log.setdefault('artifact_refused_unreadable_page', []).append(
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
        vt, vb = PL.pages[pno - 1].vis[1], PL.pages[pno - 1].vis[3]
        if pno not in edges_:
            edges_[pno] = bands.edge_tops(PL.pages[pno - 1].chars, vt, vb)
        return bands.reach(band, top, vt, vb, edges_[pno])

    def in_band(band, top, pno):
        return reach_of(band, top, pno) is not None

    forms_done, form_mcids = (
        {},
        collections.defaultdict(set),
    )  # form objgen -> gone elements; page -> runs drawn by an artifacted form
    form_rule = {}  # such a run -> the index of the rule that hides it
    by_cache = {}

    def runs_by_cached(pno):
        if pno not in by_cache:
            by_cache[pno] = runs_by_key(pno)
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
            out.append({'ms': ms_s, 'chars': ordered, 'cands': (GT(ordered), sp_j, cat_j), 'text': sp_j})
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
                and any(r.fullmatch(x) for r in rxs for x in (raw.strip(), norm_ws(raw), GT(cs)))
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
            if own and gaptext.excluded(rx, [GT(sorted((c for m in own for c in by[m]), key=lambda c: c['x0']))]):
                out.update(own)
        return out

    band_match = collections.defaultdict(set)  # page -> MCIDs any band rule matches: a running head may need two rules
    hits_of, excluded_of = (
        {},
        {},
    )  # (rule index, page) -> the MCIDs that rule matches there, and those its exclusion leaves out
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
        for c in PL.pages[pno - 1].chars:  # every stream's characters, by position (#166: a line half in a form)
            key = (pno, c.get('mcs'), c.get('mcid'))
            if key == m or not c['text'].strip() or c.get('tag') == 'Artifact':
                continue
            if min(bot, c['bottom']) - max(top, c['top']) <= 0.05:
                continue  # any vertical overlap: a superscript barely touches its line
            if c.get('mcid') is None or key not in allowed:
                line = [d for d in PL.pages[pno - 1].chars if min(bot, d['bottom']) - max(top, d['top']) > 0.05]
                return GT(sorted(line, key=lambda d: d['x0']))  # the whole line (review.md shows an excerpt)
        return None

    lines_on, numbers_on = {}, {}

    def visible_lines(pno):
        if pno not in lines_on:
            lines_on[pno] = band_lines_of(pno)
        return lines_on[pno][0]

    def text_sizes(pno):
        """The type size of every letter that is still read on a page once the band rules have hidden their lines."""
        ks = band_match.get(pno) or ()
        return bandlines.letter_sizes(
            c
            for c in PL.pages[pno - 1].chars
            if c.get('tag') != 'Artifact' and (pno, c.get('mcs'), c.get('mcid')) not in ks
        )

    book_size = []

    def body_size(pno):
        """The usual type size of a page's text, or the book's for a page that holds nothing but the line (188r C2)."""
        sizes = text_sizes(pno)
        if sizes:
            return statistics.median(sizes)
        if not book_size:
            book_size.append(statistics.median([s for q in range(1, len(PL.pages) + 1) for s in text_sizes(q)] or [0]))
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
                        texts[ks] = GT(
                            sorted(L['text_chars'], key=lambda c: c['x0'])
                        )  # the whole line's: its number may be a run of its own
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
            while n is not None and is_elem(n) and n.objgen != st.objgen and n.objgen not in out:
                out[n.objgen] = n
                n = (by_obj.get(n.objgen) or (None, None))[1]
        return list(out.values())

    def type_after(n):
        """The tag's type once the work order's own decisions are made."""
        if 'made' not in later:
            later['made'] = {
                str(it.get('obj')): it.get('type') for it in wo.get('retype') or [] if isinstance(it, dict)
            } | {o: lv for o, (lv, _) in headgroups.retypes(wo).items()}
        return later['made'].get(f'{n.objgen[0]} {n.objgen[1]}') or (wo.get('rolemap') or {}).get(S(n)) or mapped(S(n))

    later = {}

    def heading_after(ks):
        """as_text() wins over the work order's type."""
        return any(tag.objgen not in KEPT_AS_TEXT and type_after(tag) in HEADING_TYPES for tag in tags_of(ks))

    def as_text(ks):
        """A number a person kept is no heading, whatever the tagger or the work order makes of it: its own heading tag becomes a paragraph."""
        for n in tags_of(ks):
            if set(desc_runs(n, eff_pg.get(n.objgen))) <= set(ks):
                if type_after(n) in HEADING_TYPES:
                    n.S = pikepdf.Name('/P')
                    ok('kept line: a number, read as text')
                KEPT_AS_TEXT.add(n.objgen)

    asked = []  # those lines: (the log's row, the runs, hidden in the PDF already)
    hide_again = (
        set()
    )  # the runs of the lines a person wants hidden after all: no label among them stays, and none is named
    kept_by = []
    for it, L, was in chosen_lines(lines_of):
        ks = L['keys'] if L else []
        row = {k: v for k, v in it.items() if k in keeplines.FIELDS}
        log.setdefault('lines_kept', []).append(row)
        row['found'] = bool(ks)
        if it.get('choice') == 'hide':
            hide_again.update(ks)
            asked.append((row, ks, was))
            continue
        if was or not ks or any(k in targets for k in ks):
            row['found'] = False
            log['deferred'].append(
                {
                    'what': f'{PG(it["page"])}: line chosen to be read by screen readers not found',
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
        KEPT_RUNS.update(ks)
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
                mapped(S(n)) not in HEADING_TYPES or f'{n.objgen[0]} {n.objgen[1]}' in later['made']
            )  # the tagger's own heading: only when the order names it (another level)
            and (
                ms := desc_runs(n, eff_pg.get(n.objgen))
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
        for pno, p in enumerate(PL.pages, 1):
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
    kept_forms = {
        k[1] for k, r in titles.items() if r < 0 and k[1] is not None
    }  # drawn by a form: that form isn't hidden as one

    def kept_drawing(r):
        """This run is of a drawing that a line kept readable on another page is part of: why it is read here too, or None."""
        return SAME_DRAWING if r[1] is not None and r[1] in kept_forms else None

    def with_drawing(ri, ms_, text):
        """Runs of such a drawing on another page: they stay read, for the report under their rule, and nothing is left for a person."""
        log.setdefault('drawing_lines', []).append({'rule': ri + 1, 'page': ms_[0][0], 'text': norm_ws(text)})
        leave(ri, ms_, SAME_DRAWING)

    for k in titles:
        band_match[k[0]].discard(k)  # no rule hides it, or counts on it to hide the rest of a line

    def missing_heads(also=()):
        """#227 (224b H-1): the same running heads on pages no rule covers, as bandlines.more_heads() finds them among the top lines
        that are still read: [(the line, with its runs, why)]. What the AI or a person decided stands: a line that a rule's
        exclusion, or a rule the person took away, leaves out isn't asked, nor is one the work order makes a heading. also: runs of
        lines a person keeps readable, asked as if nobody had (every_line())."""
        rules, ai = spec.get('text_rules', []), ai_order()
        hidden, seen = [], []

        def read(L, pno):
            """The line as lib/bandlines.py compares it, or None: below the top band, or too few letters."""
            text = GT(sorted(L['text_chars'], key=lambda c: c['x0'])) if in_band('top', L['top'], pno) else ''
            return (
                bandlines.line(L['text_chars'], text, pno, L['top'] - PL.pages[pno - 1].vis[1])
                if sum(c.isalpha() for c in text) >= bandlines.TITLE_LETTERS
                else None
            )

        for pno in range(1, len(PL.pages) + 1):
            visible_lines(pno)
            hidden += [{**x, 'already': True} for L in lines_on[pno][1] if (x := read(L, pno))]
        if not also:
            HEADS_AT.extend(x['at'] for x in hidden)
        if not ai or not any(r.get('band') == 'top' for r in rules):
            return []  # not ai: reviewed, and the rules the person took away aren't known
        gone = (
            [
                (r, gaptext.rule_patterns(r['regex']))
                for r in (ai.get('artifacts') or {}).get('text_rules') or []
                if r.get('regex')
            ]
            if wo.get('reviewed_by')
            else []
        )
        said = gone + [(r, gaptext.rule_patterns(r.get('regex', '.*'))) for r in rules if not r.get('orphans')]
        text_types = HEADING_TYPES | {'Caption'}
        made = {
            obj(it['obj']).objgen for o in (wo, ai) for it in o.get('retype') or [] if it['type'] in text_types
        } | group_lines()
        styles = {s for o in (wo, ai) for s, to in (o.get('rolemap') or {}).items() if to in text_types}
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

        for pno in range(1, len(PL.pages) + 1):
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
                        HEADS_AT.append(x['at'])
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

    order, added = (
        spec,
        missing_heads(),
    )  # each is hidden as a rule for its one line would hide it, with every check a rule has
    if not MORE_HEADS:
        added = []
    ROWS = len(order.get('text_rules', []))

    def rules_naming(page, line):
        """The numbers of the rules that match any of the line on its own page."""
        return [i for i in range(1, ROWS + 1) if not hits_of.get((i - 1, page), set()).isdisjoint(line['keys'])]

    unnamed = {
        key for it, line in kept_by if not rules_naming(it['page'], line) for key in line['keys']
    }  # kept on a page no rule names
    kept_heads = set()  # which of them this step would have hidden
    if unnamed and MORE_HEADS:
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
            lines = (
                [L for L in visible_lines(pno) if ks & set(L['keys'])] if ks else []
            )  # a page past either end has none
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

    guard = log.setdefault('text_rule_guard', [])
    why_left = {}  # 70c A-report: (rule index, run) -> why a matched run was left visible
    guarded = set()  # runs on a body line the line guard kept (listed, never counted)

    def leave(ri, ms_, why):
        for r in ms_:
            why_left.setdefault((ri, r), why)

    before = len(log['rejected'])
    for ri, rule in enumerate(spec.get('text_rules', [])):
        if ri == ROWS:
            before = len(log['rejected'])  # what follows is no decision of the work order's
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
                for form in page_forms(pno, forms_done):
                    if form.objgen in forms_done:
                        form_mcids[pno] |= (fk := {(pno, skey(form), m_) for m_ in form_runs(form, pages[pno - 1])})
                        form_rule.update(dict.fromkeys(fk, ri))
                        continue
                    if skey(form) in kept_forms:
                        continue
                    runs = {m: norm_ws(t) for m, t in form_runs(form, pages[pno - 1]).items()}
                    texts = [t for t in runs.values() if t]
                    if texts and all(any(r.fullmatch(t) for r in rxs) for t in texts):
                        forms_done[form.objgen] = artifact_form(form, props, label)
                        form_mcids[pno] |= {(pno, skey(form), m_) for m_ in runs}
                        form_rule.update({(pno, skey(form), m_): ri for m_ in runs})
                        matched += len(texts)
            for m, cs in by.items():
                raw = ''.join(c['text'] for c in cs)
                t = raw.strip()
                top = min(c['top'] for c in cs)
                cands = (t, norm_ws(raw), GT(cs))  # as found, spaces normalised, spaces from gaps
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
                    own = {
                        r
                        for _, _, ms_ in hit[:1]
                        for r in ms_
                        if r[0] == pno
                        and r in by  # its own tag's other runs count,
                        and in_band(band, min(c['top'] for c in by[r]), pno)
                    }  # but only those in the band
                    blocker = line_blocker(pno, m, cs, band_match[pno] | own)
                    # a tag that can't be hidden whole says nothing about its other runs on this line: a paragraph with a note
                    # number on its last line is no page number, however many of its runs stand in the band (#227, 172r)
                    if (
                        blocker is None
                        and own - band_match[pno]
                        and not (own == set(hit[0][2]) and len(kids(hit[0][0])) == len(own))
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
                            and form_run_why(r)
                        ),
                        None,
                    )
                    if held is not None and kept_drawing(held):
                        let.append(m)
                        with_drawing(ri, [m, held], raw)
                        continue
                    if held is not None:  # 70c A-report: genuine furniture refused whole, counted (never a body line)
                        hw = f"part of its line is drawn inside a form that can't be changed: {form_run_why(held)}"
                        log.setdefault('text_rules_refused', []).append(
                            {'page': pno, 'rule': label, 'index': ri + 1, 'text': norm_ws(raw), 'why': hw}
                        )
                        leave(ri, [m, held], hw)
                        continue
                if m[1] is not None:  # #166: a run inside a form is hidden inside it, or refused (never counted
                    fwhy = form_run_why(m)  #   as matched when it can't be hidden)
                    if fwhy and kept_drawing(m):
                        let.append(m)
                        with_drawing(ri, [m], raw)
                        continue  # #227 (296r): nothing failed, a person chose it
                    if fwhy:
                        log.setdefault('text_rules_refused', []).append(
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
                    and len(kids(n)) == len(ms)
                    and all(
                        r[0] == pno
                        and r in by
                        and r not in titles
                        and in_band(band, min(c['top'] for c in by[r]), pno)
                        and (r[1] is None or not form_run_why(r))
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
            for cl in band_lines(
                pno, by, band, rule.get('top_max', 1e9), skip=form_mcids[pno] | titles.keys()
            ):  # survey 5: running head split across runs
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
                held = next((m for m in cl['ms'] if m[1] is not None and form_run_why(m)), None)
                if held is not None and kept_drawing(held):
                    let += cl['ms']
                    with_drawing(ri, cl['ms'], cl['text'])
                    continue
                if held is not None:
                    log.setdefault('text_rules_refused', []).append(
                        {'page': pno, 'rule': label, 'index': ri + 1, 'text': cl['text'], 'why': form_run_why(held)}
                    )
                    leave(ri, cl['ms'], form_run_why(held))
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
                    len(kids(n_)) == len(ms_)
                    and all(
                        r[0] == pno
                        and r in by
                        and in_band(band, min(c['top'] for c in by[r]), pno)
                        and (r[1] is None or not form_run_why(r))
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
        if matched == 0 and any(
            x['rule'] == label for x in log.get('text_rules_refused') or []
        ):  # review 04 M4: it did match
            if not rh_lbl:
                log['deferred'].append(
                    {
                        'what': f'running heads could not be hidden on {rule_pages(rule["pages"])}',
                        'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                        'pages': list(pages_named(rule['pages'])),
                    }
                )
            elif rh_has:
                log['deferred'].append(
                    {
                        'what': f'"{rh_lbl}" could not be hidden on {rule_pages(rule["pages"])}',
                        'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                        'pages': list(pages_named(rule['pages'])),
                    }
                )
            else:
                log['deferred'].append(
                    {
                        'what': f'running head "{rh_lbl}" could not be hidden on {rule_pages(rule["pages"])}',
                        'why': "matched text drawn inside a form that can't be changed (listed with each reason)",
                        'pages': list(pages_named(rule['pages'])),
                    }
                )
        elif matched == 0 and let:
            log.setdefault('rules_kept', []).append(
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
            )  # 249r: it did match
        elif (
            matched == 0
        ):  # one entry for every rule with this label; its running heads still read are counted there, once (structrows)
            rulemisses.add(
                log['deferred'], rh_lbl, ri + 1, pages_named(rule['pages']), rule_pages(rule['pages']), pages_text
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
        out, kept, want = [], [], morenumbers.asked(SIGNED)
        for it in (wo.get(morenumbers.KEY) or []) if want is not None else ():
            if bad := morenumbers.faulty(it):
                reject(morenumbers.KEY, bad)
        for c, group in [(c, None if rules else 'sure') for c in PROVEN.get('numbers') or ()] + [
            (c, 'unsure' if c['way'] == 'unsure' else 'sure') for c in PROVEN.get('ask') or ()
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
                    'x': round((c['x0'] + c['x1']) / 2 - PL.pages[pno - 1].vis[0], 1),
                    'way': c['way'],
                    'near': c['near'],
                    'rule': i + 1,
                    **({'group': group} if group else {}),
                },
                'group': group,
            }
            if takes and r['band'] == c['zone'] and L and in_band(r['band'], L['top'], pno):
                x['row']['fits'] = True  # the rule with more pages would hide it
            x['in'] = frozenset(
                pagenums.LAST_IN if c['way'] == 'hidden' else ()
            )  # with this proof it may stand in a list or index (pagenums.proof)
            if want is None and group:
                x['offered'] = True
            if want is not None:
                hit = next(
                    (
                        (n, e, how)
                        for how in morenumbers.CHOICES
                        for n, e in want[how]
                        if morenumbers.same(n, x['row']) and not (group and e.get('rule'))
                    ),
                    None,
                )  # approved with a rule that is gone: they went with it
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
        hidden, others, labels = hidden_lines(targets, target_rule, form_rule, lines_of)
        out = []
        if ROLE == 'original':  # the publisher's own tags; a scan's headings are the automatic tagger's guess
            for x in hidden:
                x['heading'] = any(mapped(S(n)) in HEADING_TYPES for n in tags_of(x['L']['keys']))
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
                    if name in log:
                        log[name][:] = [y for y in log[name] if (y['page'], y['text']) != (x['page'], excerpt(all_))]
                    if not log.get(name):
                        log.pop(name, None)
            out.append(row)
        return out

    all_hidden = []

    def line_row(x):
        """A line of the page as the review page shows it: `part`, when only that is hidden, and what the line is read as when a person keeps it."""
        ks, all_ = x['L']['keys'], line_words(x['L'])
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
        edited = (
            ROLE == 'handedit'
        )  # the other heads are hidden in the edited copy already, so there only a rule's pattern says whose line this is
        for it, line in kept_by:
            page = it['page']
            edge, at = line_place(page, line)
            row = {'page': page, 'L': line, 'text': line_words(line), 'edge': edge, 'at': at}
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

    extra = {id(x) for x in log['rejected'][before:]} if added else set()
    numbers = more_numbers()
    whole_lines(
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
    numbers = [
        x
        for x in numbers
        if not (x.get('group') and x.get('offered') and (x['why'] or x.get('by_rule') and not x['row']['rule']))
    ]  # nothing to offer: it can't be hidden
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
    log['hidden_lines'] = sorted(every_line(), key=lambda x: (x['page'], x['edge'] == 'bottom', x['at']))
    settled = targets.keys() | {k for k, r in titles.items() if r < 0}
    drop = {
        id(x) for k, xs in shared.items() if k in settled for x in xs
    }  # refused by its tag, then hidden with its line, by whatever rule
    drop -= {
        id(x) for k, xs in shared.items() if k not in settled for x in xs
    }  # one record for two runs: kept while one of them is still read
    drop |= extra
    log['rejected'][:] = [
        x for x in log['rejected'] if id(x) not in drop
    ]  # or path (154r F1): not a decision that wasn't applied
    if added:  # listed on their own: they have no number among the work order's rules
        for name in ('text_rule_guard', 'text_rules_refused'):
            if name in log:
                log[name][:] = [x for x in log[name] if x['index'] <= ROWS]
        heading_ = {
            n
            for x in log.get('band_lines_released') or []
            if x.get('heading') and not x.get('heading_removed')
            for n in x['rules']
        }
        for x in (log.get('band_lines_closed') or []) + (log.get('band_lines_released') or []):
            if any(n > ROWS for n in x['rules']):
                x['rules'] = [n for n in x['rules'] if n <= ROWS]
                x['added'] = True
        why_left = {k: w for k, w in why_left.items() if k[0] < ROWS}
    band_outcomes(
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
        far = pagenums.across(PROVEN['pages'], [x['c'] for x in told])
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
            n: dict(zip(('already', 'labels'), pagenums.confirmed_by(PROVEN['pages'], PROVEN['labels'], cs)))
            for n, cs in rules_.items()
        }
        log['page_numbers'] = {
            **{k: v for k, v in said.items() if v},
            **({'rules': rules_} if rules_ else {}),
            **({'tagger': True} if rules_ and ROLE == 'intake' else {}),
        }  # tagger: what was hidden before is the automatic tagging's
        rule_specs = ruleowners.specs(order.get('text_rules', []), said['by_rule'])
        if rule_specs:
            log['page_numbers']['rule_specs'] = rule_specs
    if added:
        told = {
            (x['page'], x['text'])
            for b in log.get('band_rules') or []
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
        log['heads_added'] = sorted(
            (x for x in heads_ if not x.get('read') or (x['page'], x['text']) not in told), key=lambda x: x['page']
        )
    if odd:
        log['hidden_odd'] = odd
        odd_what, why = oddlines.named(odd, PG)
        log['deferred'].append({'what': odd_what, 'why': why, 'pages': sorted({x['page'] for x in odd})})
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

        clear(st.ParentTree)
    for rule in spec.get('text_rules', []):  # report orphan runs a rule's band covered but its regex missed
        if not rule.get('orphans') or rule.get('band', 'any') == 'any':
            continue
        missed = []
        for pno in pages_named(rule['pages']):
            H = float(PL.pages[pno - 1].height)
            by = runs_by_key(pno, keep=lambda k: k not in owned_now)
            for m, cs in by.items():
                if (
                    in_band(rule['band'], min(c['top'] for c in cs), pno) and m not in targets
                ):  # 137b: the same area as the rules
                    missed.append((pno, excerpt(''.join(c['text'] for c in cs))))
        if missed:
            log['deferred'].append(
                {
                    'what': f'{len(missed)} orphan runs in the {rule["band"]} band were not matched by rule "{rule.get("label")}"',
                    'why': 'still unreachable: ' + '; '.join(f'{PG(p)} "{t}"' for p, t in missed),
                }
            )
    by_stream = collections.defaultdict(set)  # (page, stream) -> MCIDs: the page's own content, or one form (#166)
    for pg, sk, m in targets:
        by_stream[(pg, sk)].add(m)
    done, leave_par = (
        [],
        {},
    )  # leave_par: parent objgen -> (parent, the tags that leave it): each parent's kids are written once, at the end
    try:
        for (pg, sk), ms in sorted(by_stream.items(), key=lambda kv: (kv[0][0], kv[0][1] is not None, str(kv[0][1]))):
            if sk is None:
                owner_, arr = pages[pg - 1], pt_arr(pg)
            else:
                owner_ = form_of(pg, sk)
                why = 'text inside a form that was not read' if owner_ is None else None
                if why:
                    for m in ms:
                        reject(f'artifact {PG(pg)} mcid {m}', why)
                    continue
                arr = pt_form_arr(owner_)
            out, hit = [], set()
            ores = (_inherited(owner_, '/Resources') or {}) if sk is None else owner_.get('/Resources')
            for ins in _parsed(owner_):
                m_ = (
                    tagfix.bdc_mcid(ins.operands, ores)
                    if str(ins.operator) == 'BDC' and len(ins.operands) == 2
                    else None
                )  # named too (H1)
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
                    f'artifact {PG(pg)} mcid {m}',
                    'marked content not found in page stream' if sk is None else 'marked content not found in its form',
                )
            if not hit:
                continue
            if sk is None:
                owner_.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
            else:
                owner_.write(pikepdf.unparse_content_stream(out))
                _FINS.pop(owner_.objgen, None)
                _FBYTES.pop(owner_.objgen, None)
            for m in hit:
                n, par, props, label = targets[(pg, sk, m)]
                if n is not None and (0, 0) in (n.objgen, par.objgen):
                    set_kids(par, without(kids(par), n))
                elif n is not None:
                    leave_par.setdefault(par.objgen, (par, set()))[1].add(n.objgen)
                elif (pg, sk, m) in released:  # 147b: only this run leaves its tag; the tag keeps its other text
                    n = released[(pg, sk, m)]
                    set_kids(n, [k for k in kids(n) if is_elem(k) or run_of(k, eff_pg.get(n.objgen)) != (pg, sk, m)])
                if arr is not None and m < len(arr):
                    arr[m] = None
                ok(f'artifact: "{label}"' if sk is None else f'artifact: "{label}" (inside a form)')
                done.append((pg, sk, m))
    finally:
        for par, ns in leave_par.values():
            set_kids(par, [k for k in kids(par) if getattr(k, 'objgen', None) not in ns])
    for pg, sk, m in done:  # the reader now sees these as artifacts too
        for c in RI.chars_at(pg, sk, m):
            c['mcid'] = None
            c['tag'] = 'Artifact'
        if sk is None or not any(c['mcid'] == m for c in RI.chars_at(pg, None, m)):
            _HIDDEN.add((pg, m))
        RI.touch(pg)
    if spec.get(
        'elements'
    ):  # the tags named one by one whose content is hidden now: a result that lists none says nothing about them (lib/autoclear.py reconcile)
        hidden_ = {targets[k][0].objgen for k in done if targets[k][0] is not None}
        log['artifact_elements'] = sorted({x['obj'] for x in spec['elements'] if obj(x['obj']).objgen in hidden_})
    reindex()
    for rule in spec.get('untagged', []):
        untagged_rule(rule)
    reindex()


TEXT_OPS = {'Tj', 'TJ', "'", '"'}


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


FIGPAGES = {}


def untagged_rule(rule):
    """Untagged text (in no marked-content sequence at all) that the work order says is decoration: a page notice that
    the regex fully matches, or text lying entirely inside Figures that carry alt text. Each page is all-or-nothing:
    every untagged character on it must qualify, and then every free text-showing operator on it is wrapped as an artifact."""
    label = rule.get('label', 'untagged text')
    where = rule.get('where')
    rxs = gaptext.rule_patterns(rule['regex']) if rule.get('regex') else None
    props = pikepdf.Dictionary(Type=pikepdf.Name('/' + rule.get('type', 'Layout')))
    for pno in pages_named(rule['pages']):
        U = [c for c in PL.pages[pno - 1].chars if c.get('mcid') is None and c.get('tag') != 'Artifact']
        if not U:
            continue
        if rxs is not None:
            if not any(r.fullmatch(x) for r in rxs for x in (norm_ws(''.join(c['text'] for c in U)), GT(U))):
                reject(f'untagged {PG(pno)}', f'the untagged text on the page does not fully match the rule "{label}"')
                continue
        elif where == 'in_figure':
            if 'figs' not in FIGPAGES:  # #167: each Figure's pages once, not every Figure measured on every page
                FIGPAGES['figs'] = [
                    (f, {p_ for p_, _m in desc_mcids(f, eff_pg.get(f.objgen))})
                    for f, _ in all_elems()
                    if mapped(S(f)) == 'Figure'
                ]
            boxes = [(f, box_of(f, pno)) for f, ps in FIGPAGES['figs'] if pno in ps]
            boxes = [(f, b) for f, b in boxes if b is not None]
            if not boxes:
                reject(
                    f'untagged {PG(pno)}',
                    'no Figure tag on this page: the drawing and its text are untagged; a person must tag it as a Figure with alt text first',
                )
                continue
            inside = lambda c: any(
                b[0] - 2 <= c['x0'] and c['x1'] <= b[2] + 2 and b[1] - 2 <= c['top'] and c['bottom'] <= b[3] + 2
                for _, b in boxes
            )
            out = [c for c in U if not inside(c)]
            if out:
                reject(f'untagged {PG(pno)}', f'{len(out)} untagged characters lie outside every Figure')
                continue
            if not all(str(f.get('/Alt', '')).strip() for f, _ in boxes):
                reject(f'untagged {PG(pno)}', 'a Figure on this page has no alt text to carry what its text says')
                continue
        else:
            reject(f'untagged {PG(pno)}', 'rule needs "regex" or "where": "in_figure"')
            continue
        page = pages[pno - 1]
        xo = page.obj.get('/Resources', {}).get('/XObject') or {}
        if any(str(x.get('/Subtype')) == '/Form' and form_has_free_text(x) for x in xo.values()):
            reject(f'untagged {PG(pno)}', 'some untagged text is inside a form XObject; not changed')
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
        page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
        for c in U:
            c['tag'] = 'Artifact'
        ok(f'artifact: "{label}" (untagged text)', len(U))
        log.setdefault('untagged_artifacts', []).append({'page': pno, 'label': label, 'chars': len(U)})


# ================================================================== always: text outside the visible page area
OFFPAGE_GAP = 2.0  # em: a wider gap along a line splits it (a cover spread: back cover and front cover side by side)
OFFPAGE_LIST = 300  # a page with more off-page characters than this has each line listed in review.md (a cropped cover)


def _glyph_bytes(font):
    """Bytes per glyph in a text string of this font: 1 for simple fonts, 2 for Identity-encoded Type0, else unknown."""
    if not isinstance(font, pikepdf.Dictionary):
        return None
    if str(font.get('/Subtype')) == '/Type0':
        return 2 if str(font.get('/Encoding')) in ('/Identity-H', '/Identity-V') else None
    return 1


def _shown(op, operands):
    if op == 'TJ':
        return [bytes(x) for x in operands[0] if isinstance(x, pikepdf.String)]
    return [bytes(operands[-1])]


def _offpage_lines(chars):
    """Lines of characters, split at a gap wider than OFFPAGE_GAP em (lib/bands.py, shared with the leftover-text step)."""
    return bands.char_lines(chars, OFFPAGE_GAP)


_offpage_text = bands.line_text  # the characters as one readable string (lib/bands.py)


def fix_offpage_text(_spec=None):
    """Text lying entirely outside the visible page area (CropBox): a printer's slug in the margin, or the back cover
    and spine of a cover spread cropped to its front. Nobody sees it on screen or in print, but a screen reader reads
    it. It becomes an artifact (/Page: production aids outside the page itself). A line counts only as a whole: a line
    that starts inside the page and runs past the edge is real content and is left, and listed. Before a page is
    changed, its text-showing operators are matched one for one with the characters the reader found (count and marked
    content); any mismatch leaves the page exactly as it was."""
    res = log['offpage'] = {'artifacted': [], 'left': [], 'rejected': [], 'already': []}
    props = pikepdf.Dictionary(Type=pikepdf.Name('/Page'))
    for pno, page in enumerate(pages, 1):
        chars = PL.pages[pno - 1].chars
        if not chars:
            continue
        vx0, vt, vx1, vb = PL.pages[pno - 1].vis

        def outside(c):
            return c['x1'] <= vx0 or c['x0'] >= vx1 or c['bottom'] <= vt or c['top'] >= vb

        def live(i):
            return chars[i]['text'].strip() and chars[i].get('tag') != 'Artifact'

        hidden = [c for c in chars if c['text'].strip() and c.get('tag') == 'Artifact' and outside(c)]
        if len(hidden) > OFFPAGE_LIST:  # already decoration (e.g. by the auto-tagger), but worth listing:
            res['already'].append(
                {
                    'page': pno,
                    'chars': len(hidden),  # a cropped cover's hidden back and spine
                    'lines': [
                        l for l in (_offpage_text(hidden, seg) for seg in sorted(_offpage_lines(hidden), key=min)) if l
                    ],
                }
            )
        if not any(outside(chars[i]) for i in range(len(chars)) if live(i)):
            continue
        off = set()
        for seg in _offpage_lines(chars):
            vis = [i for i in seg if live(i)]
            o = [i for i in vis if outside(chars[i])]
            if not o:
                continue
            if len(o) == len(vis):
                off.update(seg)
            else:
                res['left'].append(
                    {
                        'page': pno,
                        'why': 'a line that starts on the page and runs past its edge: real content, left as it is',
                        'text': _offpage_text(chars, seg),
                    }
                )
        off = {i for i in off if chars[i].get('tag') != 'Artifact'}
        if not any(chars[i]['text'].strip() for i in off):
            continue
        # match operators to characters
        ops = list(pikepdf.parse_content_stream(page))
        res_ = page.obj.get('/Resources') or pikepdf.Dictionary()
        pos = [0]
        op_chars, ctx, form_chars, form_art = {}, {}, set(), set()

        def walk(seq, resources, top, depth):
            fonts = resources.get('/Font') or {}
            xo = resources.get('/XObject') or {}
            font, fstack, mc = None, [], []
            for idx, ins in enumerate(seq):
                o = str(ins.operator)
                a = ins.operands
                if o == 'q':
                    fstack.append(font)
                elif o == 'Q':
                    font = fstack.pop() if fstack else font
                elif o == 'Tf':
                    font = fonts.get(str(a[0]))
                elif o in ('BDC', 'BMC'):
                    m = (
                        tagfix.bdc_mcid(a, resources) if o == 'BDC' else None
                    )  # a named property list too (review 04 H1)
                    mc.append((str(a[0]), m))
                elif o == 'EMC':
                    if mc:
                        mc.pop()
                elif o == 'Do':
                    x = xo.get(a[0])
                    if x is not None and str(x.get('/Subtype')) == '/Form':
                        if depth >= 4:
                            raise ValueError('forms nested too deeply')
                        start = pos[0]
                        walk(list(pikepdf.parse_content_stream(x)), x.get('/Resources') or resources, False, depth + 1)
                        if any(t == '/Artifact' for t, _ in mc):
                            form_art.update(range(start, pos[0]))  # the whole form drawn as decoration
                        form_chars.update(range(start, pos[0]))
                elif o in TEXT_OPS:
                    gb = _glyph_bytes(font)
                    if gb is None:
                        raise ValueError('a font whose strings are not 1 or 2 bytes per glyph')
                    n = sum(len(s) for s in _shown(o, a)) // gb
                    take = list(range(pos[0], pos[0] + n))
                    pos[0] += n
                    if pos[0] > len(chars):
                        raise ValueError('more glyphs than characters')
                    cur = next((m for _, m in reversed(mc) if m is not None), None)
                    if not top and any(t == '/Artifact' for t, _ in mc):
                        form_art.update(take)  # already decoration inside a form
                    if top:
                        for i in take:
                            if chars[i].get('mcid') != cur:
                                raise ValueError('characters and marked content do not line up')
                        op_chars[idx] = take
                        ctx[idx] = (cur, any(t == '/Artifact' for t, _ in mc))

        try:
            walk(ops, res_, True, 0)
            if pos[0] != len(chars):
                raise ValueError(f'{pos[0]} glyphs drawn, {len(chars)} characters read')
        except Exception as e:
            res['rejected'].append({'page': pno, 'why': f'not changed: {e}'})
            reject(f'off-page text {PG(pno)}', str(e))
            continue
        bdc_at = {}
        for idx, ins in enumerate(ops):
            m_ = tagfix.bdc_mcid(ins.operands, res_) if str(ins.operator) == 'BDC' else None  # named too (review 04 H1)
            if m_ is not None:
                bdc_at[m_] = idx
        runs = collections.defaultdict(list)
        for idx, (m, art) in ctx.items():
            if m is not None and not art:
                runs[m] += op_chars[idx]

        def real(ix):
            return [i for i in ix if chars[i]['text'].strip()]

        art_runs, wrap_ops, done = [], [], set()
        for m, ix in runs.items():
            hit = [i for i in real(ix) if i in off]
            if not hit:
                continue
            if len(hit) == len(real(ix)) and m in bdc_at:
                art_runs.append(m)
                done.update(ix)
            else:
                res['left'].append(
                    {
                        'page': pno,
                        'why': 'a tagged run that holds both visible and off-page text: left as it is',
                        'text': _offpage_text(chars, hit),
                    }
                )
        for idx, (m, art) in ctx.items():
            if m is not None or art:
                continue
            ix = real(op_chars[idx])
            hit = [i for i in ix if i in off]
            if not hit:
                continue
            if len(hit) == len(ix):
                wrap_ops.append(idx)
                done.update(op_chars[idx])
            else:
                res['left'].append(
                    {
                        'page': pno,
                        'why': 'one text operation draws both visible and off-page text: left as it is',
                        'text': _offpage_text(chars, hit),
                    }
                )
        inform = [i for i in off if i in form_chars and i not in form_art]
        if any(chars[i]['text'].strip() for i in inform):
            res['left'].append(
                {
                    'page': pno,
                    'why': 'off-page text inside a form XObject (shared drawing): left as it is',
                    'text': _offpage_text(chars, inform),
                }
            )
        if not art_runs and not wrap_ops:
            continue
        out, wrap, arts = [], set(wrap_ops), {bdc_at[m] for m in art_runs}
        for idx, ins in enumerate(ops):
            if idx in arts:
                out.append(
                    pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC'))
                )
            elif idx in wrap:
                out.append(
                    pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC'))
                )
                out.append(ins)
                out.append(pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')))
            else:
                out.append(ins)
        page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
        arr = pt_arr(pno)
        for m in art_runs:
            el = owner.get((pno, m))
            if el is not None:
                j = mc_entry_index(el, pno, m)
                if j is not None:
                    set_kids(el, [k for n_, k in enumerate(kids(el)) if n_ != j])
            if arr is not None and m < len(arr):
                arr[m] = None
        _HIDDEN.update((pno, chars[i]['mcid']) for i in done)
        for i in done:
            chars[i]['mcid'] = None
            chars[i]['tag'] = 'Artifact'
        RI.touch(pno)
        n = sum(1 for i in done if chars[i]['text'].strip())
        sub = [chars[i] for i in sorted(done)]
        lines = [_offpage_text(sub, seg) for seg in sorted(_offpage_lines(sub), key=min)]
        res['artifacted'].append(
            {
                'page': pno,
                'chars': n,
                'tagged_runs': len(art_runs),
                'untagged_operations': len(wrap_ops),
                'lines': [l for l in lines if l] if n > OFFPAGE_LIST else [l for l in lines if l][:1],
            }
        )
        ok("artifact: text outside the visible page area (printer's slug, cropped-away cover)", n)
    reindex()


# ================================================================== always, first: text the original leaves outside the tags
# #223 (Report page: make the page cleaner and easier to read), Part A step 3; review 02 H1, H3, H4, M2, M5, L3, L4.
LT_TOP, LT_BOTTOM = (
    bands.TOP,
    bands.BOTTOM,
)  # the fixed part of op_artifacts' bands, from the visible page area: heads and folios
LT_SHORT, LT_INDENT = 15, 5  # a line ending this far short of its column's right edge ends a paragraph; an indent


def _tree_runs():
    """Every run the tag tree names, in reading order: [(page, MCID or None for a form's run, element)]: each element's own
    runs and its child elements in /K order, as verify.py's run_seq reads them."""
    out, stack, end = [], [(iter(kids(st)), None, None)], object()
    while stack:
        it, el, pg = stack[-1]
        k = next(it, end)
        if k is end:
            stack.pop()
            continue
        if el is not None:
            r = run_of(k, pg)
            if r is not None:
                out.append((r[0], r[2] if r[1] is None else None, el))
                continue
        if is_elem(k):
            stack.append((iter(kids(k)), k, pidx.get(k.Pg.objgen, pg) if '/Pg' in k else pg))
    return out


def _subtree_ogs(el):
    out, stack = set(), [el]
    while stack:
        e = stack.pop()
        if is_elem(e) and e.objgen not in out:
            out.add(e.objgen)
            stack += kids(e)
    return out


def _leftover_anchor(a, b, runs):
    """Where pages a..b (none of them tagged) go in reading order (H1): (host, the block they follow or None for the start
    of host, the previous run's element, why not, the boundary's index in runs or None, the first tagged page after b or
    None). runs: _tree_runs(), kept by the step across its groups (review 04 L-g). The boundary in tree order where a run
    on the last tagged page before a is directly followed by a run on the first tagged page after b, used only when there
    is exactly one, it lies between two blocks, and the block before ends there and the block after begins there. No
    tagged page before: first in the Document. Otherwise why says the place is not clear and nothing is tagged."""
    have = {r[0] for r in runs if r[0]}
    P = max((p for p in have if p < a), default=None)
    N = min((p for p in have if p > b), default=None)
    if P is None:
        return run.DOC, None, None, None, None, N
    at = [i for i in range(len(runs)) if runs[i][0] == P and (runs[i + 1][0] == N if i + 1 < len(runs) else N is None)]
    nxt = f'{PG(N)}' if N is not None else 'the end of the tags'

    def no(why):
        return None, None, None, f'its place in the reading order is not clear: {why}', None, N

    if len(at) != 1:
        return no(f'the tags go from {PG(P)} straight to {nxt} {"nowhere" if not at else f"in {len(at)} places"}')
    i = at[0]
    ei = runs[i][2]
    Bi = block_of(ei)
    Bj = block_of(runs[i + 1][2]) if i + 1 < len(runs) else None
    if Bi is None or (Bj is not None and same(Bi, Bj)):
        return no(f'one tag holds text from {PG(P)} and {nxt}')
    si = _subtree_ogs(Bi)
    if any(runs[k][2].objgen in si for k in range(i + 1, len(runs))):
        return no(f'the tag that ends on {PG(P)} goes on later')
    if Bj is not None:
        sj = _subtree_ogs(Bj)
        if any(runs[k][2].objgen in sj for k in range(0, i + 1)):
            return no(f'the tag that starts on {nxt} starts earlier')
    return parent_of[Bi.objgen], Bi, runs[i], None, i, N


def _folios(q):
    return {str(labels.get(q) or ''), str(q)} - {''}


def _band_texts(q, band):
    """The decoration lines in band ('top' or 'bottom') on page q, each without its folio (the page's label or number)."""
    if q < 1 or q > len(pages):
        return set()
    return bands.deco_texts(PL.pages[q - 1].chars, PL.pages[q - 1].vis, band, _folios(q), OFFPAGE_GAP)


def _no_folio(text, q):
    return bands.no_folio(text, _folios(q))


def _near_block(pno):
    """The text block of the tagged pages near pno (lib/bands.py near_block), or None: the gap test then decides."""
    return bands.near_block(pno, len(pages), lambda q: (PL.pages[q - 1].chars, PL.pages[q - 1].vis))


def _leftover_page(pno):
    """Page pno's untagged text, read for the leftover-text step: {why} when the page is left as it is, else {ops, lines,
    res}: the page's operators and its lines of untagged text, each {ops (operator indices), chars, top, bottom, x0, x1,
    size, band, text}, its spans and the span of each operation in one. Spans (review 04, M2 relaxed): a top-level marked
    sequence whose properties are only /ActualText and/or /Lang (no MCID, not an artifact or optional content), starting
    and ending in the same text object and the same q block (counted: review 06 R7), holding text and no other marks or drawings: its operations
    go inside one new run, around the span, so its spoken form and language are kept. Left (M2): text inside any other
    marked content that carries properties (optional content, nested spans), in render mode 3 (a hidden OCR layer) or 7
    (a clipping path), inside a form XObject, or operators and characters that don't line up. Text outside the visible
    page area is left to the off-page step."""
    page = pages[pno - 1]
    chars = PL.pages[pno - 1].chars
    ops = list(pikepdf.parse_content_stream(page))
    res_ = _inherited(page, '/Resources') or pikepdf.Dictionary()
    pos, op_chars, info, bad = [0], {}, {}, []
    spans, op_span = {}, {}  # the publisher's spoken-text and language spans (review 04): sid -> {bdc, emc, ops, bt, q}

    def walk(seq, resources, top, depth):
        fonts = resources.get('/Font') or {}
        xo = resources.get('/XObject') or {}
        font, mode, gs, mc, in_bt = None, 0, [], [], False  # mc: (tag, has MCID, property keys, span id or None)
        n_bt, n_q, qids = 0, 0, []  # review 06 R7: which text object and which q block, counted, not by flags
        for idx, ins in enumerate(seq):
            o = str(ins.operator)
            a = ins.operands
            if o == 'q':
                gs.append((font, mode))
                n_q += 1
                qids.append(n_q)
            elif o == 'Q':
                font, mode = gs.pop() if gs else (font, mode)
                if qids:
                    qids.pop()
            elif o == 'BT':
                in_bt = True
                n_bt += 1
            elif o == 'ET':
                in_bt = False
            elif o == 'Tf':
                font = fonts.get(str(a[0]))
            elif o == 'Tr':
                mode = int(a[0])
            elif o in ('BDC', 'BMC'):
                p_ = tagfix.bdc_props(a, resources) if o == 'BDC' else None
                keys = sorted(str(k) for k in p_.keys()) if isinstance(p_, pikepdf.Dictionary) else []
                sid = None
                if top and any(e[3] is not None for e in mc):
                    bad.append('a span of spoken text or language (ActualText, Lang) holds other marks inside it')
                elif (
                    top
                    and not mc
                    and o == 'BDC'
                    and str(a[0]) not in ('/Artifact', '/OC')
                    and keys
                    and set(keys) <= {'/ActualText', '/Lang'}
                ):  # only these spans go inside the new runs
                    sid = len(spans)
                    spans[sid] = {'bdc': idx, 'emc': None, 'ops': [], 'bt': n_bt if in_bt else None, 'q': tuple(qids)}
                mc.append((str(a[0]), p_ is not None and '/MCID' in p_, keys, sid))
            elif o == 'EMC':
                if mc:
                    e = mc.pop()
                    if e[3] is not None:
                        s = spans[e[3]]
                        s['emc'] = idx
                        if s['bt'] != (n_bt if in_bt else None) or s['q'] != tuple(qids):
                            bad.append(
                                'a span of spoken text or language (ActualText, Lang) starts and ends in different parts of the drawing'
                            )
            elif o == 'Do':
                x = xo.get(a[0])
                if top and any(e[3] is not None for e in mc):
                    bad.append('a span of spoken text or language (ActualText, Lang) holds a drawing inside it')
                if x is not None and str(x.get('/Subtype')) == '/Form':
                    if depth >= 4:
                        raise ValueError('forms nested too deeply')
                    start = pos[0]
                    walk(list(pikepdf.parse_content_stream(x)), x.get('/Resources') or resources, False, depth + 1)
                    if not any(e[0] == '/Artifact' for e in mc) and any(
                        chars[i]['text'].strip() and chars[i].get('mcid') is None and chars[i].get('tag') != 'Artifact'
                        for i in range(start, pos[0])
                    ):
                        bad.append('some of its untagged text is drawn inside a shared drawing (a form XObject)')
            elif o in TEXT_OPS:
                gb = _glyph_bytes(font)
                if gb is None:
                    raise ValueError('a font whose strings are not 1 or 2 bytes per glyph')
                n = sum(len(s) for s in _shown(o, a)) // gb
                take = list(range(pos[0], pos[0] + n))
                pos[0] += n
                if pos[0] > len(chars):
                    raise ValueError('more glyphs than characters')
                if top:
                    op_chars[idx] = take
                    info[idx] = (list(mc), mode)
                    sid = next((e[3] for e in mc if e[3] is not None), None)
                    if sid is not None:
                        spans[sid]['ops'].append(idx)
                        op_span[idx] = sid

    try:
        walk(ops, res_, True, 0)
        if pos[0] != len(chars):
            raise ValueError(f'{pos[0]} glyphs drawn, {len(chars)} characters read')
    except Exception as e:
        return {
            'why': f'the text it draws and the text read from it do not match, so it could not be marked safely ({e})'
        }
    if any(s['emc'] is None for s in spans.values()):
        bad.append('a span of spoken text or language (ActualText, Lang) is not closed')
    if bad:
        return {'why': bad[0]}
    vx0, vt, vx1, vb = PL.pages[pno - 1].vis

    def off(c):
        return c['x1'] <= vx0 or c['x0'] >= vx1 or c['bottom'] <= vt or c['top'] >= vb

    free, blank = [], []
    for idx, take in op_chars.items():
        mc, mode = info[idx]
        if any(e[0] == '/Artifact' for e in mc) or not take:
            continue
        if any(e[1] for e in mc):
            return {'why': 'part of the page is marked as tagged text'}
        if mc and not (len(mc) == 1 and mc[0][3] is not None):  # a span alone around it: it goes inside the new run
            t, _m, keys_, _s = mc[-1]
            if '/ActualText' in keys_:
                return {
                    'why': 'some of its text already has its own spoken form (ActualText): tagging it would change what is read'
                }
            if t == '/OC' or '/OC' in keys_:
                return {'why': 'some of its text shows only in some views of the PDF (optional content)'}
            return {'why': f'some of its text is inside other marks that change how it is read ({t.lstrip("/")} marks)'}
        if mode == 3:
            return {
                'why': 'its text is hidden behind the page image (render mode 3, an OCR layer): the page is a scan, not text to tag'
            }
        if mode == 7:
            return {'why': 'some of its text is not shown but used only as a clipping shape (render mode 7)'}
        vis = [i for i in take if chars[i]['text'].strip()]
        if not vis:
            blank.append(idx)
            continue
        o_ = [i for i in vis if off(chars[i])]
        if o_ and len(o_) < len(vis):
            return {'why': 'one piece of its text runs off the edge of the page'}
        if o_:
            continue  # wholly off the page: the off-page step's
        free.append(idx)
    kept = set(free) | set(blank)
    spans = {sid: s for sid, s in spans.items() if s['ops']}  # a span with no text in it is left as it is
    if any(not set(s['ops']) <= kept for s in spans.values()):
        return {'why': 'a span of spoken text or language (ActualText, Lang) holds text off the page or already marked'}
    if not free:
        return {'why': None}
    boxes = []  # an operation joins the line it overlaps, in content order
    for idx in free:
        vis = [i for i in op_chars[idx] if chars[i]['text'].strip()]
        boxes.append(
            (
                idx,
                min(chars[i]['top'] for i in vis),
                max(chars[i]['bottom'] for i in vis),
                min(chars[i]['x0'] for i in vis),
                max(chars[i]['x1'] for i in vis),
                max(float(chars[i].get('size') or 0) for i in vis),
            )
        )
    lines = bands.group(boxes)
    for idx in blank:  # spaces drawn on their own: with the line they sit on
        cs_ = [chars[i] for i in op_chars[idx]]
        t, b = min(c['top'] for c in cs_), max(c['bottom'] for c in cs_)
        hit = next((L for L in lines if min(b, L['bottom']) - max(t, L['top']) > 0.05), None)
        (hit['ops'] if hit is not None else lines[-1]['ops']).append(idx)
    for L in lines:
        L['rest'] = _no_folio(_offpage_text(chars, [i for idx in L['ops'] for i in op_chars[idx]]), pno)
    # Heads and folios (lib/bands.py, review 04 N2): a zone line that is a decoration line two pages away, or the folio
    # alone, whatever its distance from the text; else the text block of the tagged pages nearby; else the gap test. The
    # pages of a run of leftover pages are matched against each other's band lines too (op_leftover_text), then finished.
    bands.classify(
        lines,
        PL.pages[pno - 1].vis,
        {z: _band_texts(pno - 2, z) | _band_texts(pno + 2, z) for z in ('top', 'bottom')},
        _near_block(pno),
    )
    return {
        'ops': ops,
        'lines': lines,
        'op_chars': op_chars,
        'why': None,
        'spans': spans,
        'op_span': {i: s for i, s in op_span.items() if s in spans},
    }


def _leftover_finish(g):
    """A page's lines once their bands are final: lines in the same band at the same height are one line (a folio and a
    running head far apart), decoration only when every piece matched (so a line is never half decoration); each line's
    characters and text, in content order, and its column's right edge."""
    chars, lines = PL.pages[g['page'] - 1].chars, g['lines']
    for L in lines:
        L['deco'] = L['how'] == 'match'
    for z in ('top', 'bottom'):  # one band line per height
        bl = [L for L in lines if L['band'] == z]
        for L in bl:
            if L.get('gone'):
                continue
            for M in bl:
                if M is not L and not M.get('gone') and min(L['bottom'], M['bottom']) - max(L['top'], M['top']) > 0.05:
                    L['ops'] += M['ops']
                    M['gone'] = True
                    L['deco'] = L['deco'] and M['deco']
                    L['top'], L['bottom'] = min(L['top'], M['top']), max(L['bottom'], M['bottom'])
                    L['x0'], L['x1'], L['size'] = (
                        min(L['x0'], M['x0']),
                        max(L['x1'], M['x1']),
                        max(L['size'], M['size']),
                    )
    lines = g['lines'] = [L for L in lines if not L.get('gone')]
    for L in lines:
        L['ops'].sort()
        L['chars'] = [i for idx in L['ops'] for i in g['op_chars'][idx]]
        L['text'] = _offpage_text(chars, L['chars'])
    lines.sort(key=lambda L: L['ops'][0])
    for L in lines:  # its column's right edge, from the other lines beside it (None: no other line, so no evidence)
        L['right'] = (
            max(
                (
                    M['x1']
                    for M in lines
                    if M is not L and M['band'] is None and M['x0'] < L['x1'] and L['x0'] < M['x1']
                ),
                default=None,
            )
            if L['band'] is None
            else None
        )


def op_leftover_text(_spec=None):
    """Text the original leaves outside the tags (no marked content at all, not decoration), on a page where nothing else is
    tagged: a page the publisher added after tagging (a copyright page, a corrected page). Tagged here with no AI, before
    every other step, so the work order's text rules, the language step, the hyphens and the links read it as any text:
      - only on the original (H3): intake's leftovers are the pipeline's own, and a hand edit is the person's to finish;
      - each text operation becomes its own marked run; lines become paragraphs where a line ends short of its column's right
        edge (op_adopt_orphans' rule); a paragraph runs on from one such page to the next, and from the tagged paragraph
        before it, when the last line ran to the margin and the next one isn't indented;
      - heads and folios (H4, review 04 N2; lib/bands.py): a line in the top or bottom zone is decoration when its text,
        without the folio, is a decoration line on a page two before or after (a running head; on a leftover page there,
        its band line), or it is the page's folio alone, whatever its distance from the text; any other zone line is a
        band line (a paragraph of its own, never joined, so a later text rule can hide it) when it lies outside the text
        block of the tagged pages nearby, or, with no such page, when it stands apart from the text; a zone line only the
        gap test called text is never joined across pages;
      - the page group is placed at the one boundary in tree order between the tagged pages around it (H1), else left;
      - no headings (checklist 7.4) and no images (8.1): a page with larger type is listed for a person, and images stay
        as they are;
      - the publisher's ActualText and Lang spans go whole inside one new run each (review 04), so what is read and its
        language don't change; a span cut between two paragraphs, or between a head and the text, leaves its group;
      - pages left: part of the page tagged, text in other marked content with properties, hidden or clipping text, text
        inside a form (M2), a page the work order names in its untagged-text rules (listed, N4), a page that is a drawing
        (page_figure_check, L4).
    Every page tagged or left is logged for review.md (M5)."""
    res = log['leftover_text'] = {'role': ROLE, 'tagged': [], 'left': []}
    if ROLE != 'original':
        res['off'] = {
            None: 'no input role was given',
            'intake': "the input is intake's result: what it left untagged is the pipeline's own",
            'handedit': "the input is a hand-edited PDF: what it leaves untagged is the person's to finish",
        }[ROLE]
        return
    named = set()
    for rule in (wo.get('artifacts') or {}).get('untagged') or []:
        try:
            named |= set(pages_named([int(p) for p in rule['pages']]))
        except Exception:
            pass  # a malformed range names no page here (the work-order check drops it, logged)
    cand = []
    for pno in range(1, len(pages) + 1):
        if not any(
            c['text'].strip() and c.get('mcid') is None and c.get('tag') != 'Artifact' for c in PL.pages[pno - 1].chars
        ):
            continue
        if pno in named:  # the work order's (pearl's blank-page notices): listed (N4)
            res['left'].append(
                {
                    'page': pno,
                    'why': "the work order's rules for untagged text name this page: they decide it",
                    'named': True,
                }
            )
            continue
        pc = PL.pages[pno - 1]
        if any(c.get('mcid') is not None for c in pc.chars + pc.images) or _page_inventory(pages[pno - 1])['mcid']:
            res['left'].append(
                {
                    'page': pno,
                    'why': 'part of the page is tagged: where the rest goes in the reading order is for a person to decide',
                }
            )
            continue
        why, _n = page_figure_check(pno)
        if why is None:
            continue  # a drawing: fix_page_figures wraps it (L4)
        got = _leftover_page(pno)
        if got.get('why') is not None:
            res['left'].append({'page': pno, 'why': got['why']})
            continue
        if not got.get('lines'):
            continue
        got['page'] = pno
        cand.append(got)
    # In a run of leftover pages the pages two away are not decoration yet (N2 step 4): a zone line is also matched against
    # their band lines, as classified on their own pages, before each page is finished.
    btext = {
        g['page']: {z: {L['rest'] for L in g['lines'] if L['band'] == z and L['rest']} for z in ('top', 'bottom')}
        for g in cand
    }
    for g in cand:
        for L in g['lines']:
            if (
                L['zone']
                and L['how'] != 'match'
                and any(L['rest'] in btext.get(g['page'] + d, {}).get(L['zone'], ()) for d in (-2, 2))
            ):
                L['band'], L['how'] = L['zone'], 'match'
        _leftover_finish(g)
    groups = []
    for g in cand:
        if groups and groups[-1][-1]['page'] == g['page'] - 1:
            groups[-1].append(g)
        else:
            groups.append([g])
    runs = None  # the tree's runs, walked once and kept up to date across the groups (review 04 L-g)
    for grp in groups:
        reindex()
        if runs is None:
            runs = _tree_runs()
        elif run.TREE_CHECK and [(p, m, e.objgen) for p, m, e in runs] != [
            (p, m, e.objgen) for p, m, e in _tree_runs()
        ]:
            _stale("the leftover-text step's kept run list differs from a new walk")
        a, b = grp[0]['page'], grp[-1]['page']
        host, after, prev_run, why, at, N = _leftover_anchor(a, b, runs)
        if why:
            for g in grp:
                res['left'].append({'page': g['page'], 'why': why})
            continue
        added = _leftover_write(grp, host, after, prev_run, res, N)
        if at is None:
            runs = None  # placed first in the Document: walked again for the next group
        else:
            runs[at + 1 : at + 1] = added


def _tail(text, n=50):
    """The end of an element's text for review.md's "read after" line: about its last n characters, starting at a word
    (review 04 L-b), with "…" when it was cut."""
    t = norm_ws(text)
    if len(t) <= n:
        return t
    s = t[-n:]
    if t[-n - 1] != ' ':  # cut inside a word: start at the next word
        j = s.find(' ')
        s = s[j + 1 :] if 0 <= j < len(s) - 1 else s
    return '…' + s.lstrip()


def _span_split(g):
    """Why one of page g's spans (the publisher's ActualText or Lang marks) would be cut between two runs, or None: its text
    lies in two lines that are not one paragraph's (a head or folio line and a text line, or a paragraph break between
    them). Such a page is left as it is (review 04: a span goes whole inside one new run)."""
    if not g.get('spans'):
        return None
    lines = g['lines']
    line_of = {i: k for k, L in enumerate(lines) for i in L['ops']}
    body = [k for k, L in enumerate(lines) if L['band'] is None]
    at = {k: j for j, k in enumerate(body)}
    for s in g['spans'].values():
        ks = sorted({line_of[i] for i in s['ops']})
        if len(ks) == 1:
            continue
        if any(lines[k]['band'] is not None for k in ks):
            return 'a span of spoken text or language (ActualText, Lang) lies partly in a running head or page number and partly in the text'
        js = sorted(at[k] for k in ks)
        if js != list(range(js[0], js[-1] + 1)) or any(
            lines[body[j]]['right'] is not None and lines[body[j]]['x1'] < lines[body[j]]['right'] - LT_SHORT
            for j in js[:-1]
        ):
            return 'a span of spoken text or language (ActualText, Lang) lies in two paragraphs'
    return None


def _leftover_write(grp, host, after, prev_run, res, N):
    """Marks and tags one group of consecutive leftover pages, placed after block `after` in host (None: first in host).
    N: the first tagged page after the group, or None. Returns the group's runs in tree order [(page, MCID, element)], as
    _tree_runs gives them, for the step's kept run list: the runs joined to `after`, then the new paragraphs'."""
    split = {g['page']: w for g in grp if (w := _span_split(g))}
    if split:  # a span would be cut between two runs: the group is left (review 04)
        p0 = min(split)
        for g in grp:
            res['left'].append(
                {'page': g['page'], 'why': split.get(g['page']) or f'it is read with {PG(p0)}, which is left as it is'}
            )
        return []
    units, recs = [], []  # units: [P being built: [(page, mcid)]]; band paragraphs are units of their own
    joined_prev, last_body = None, None  # runs joined to the tagged paragraph before; the index of the last body unit
    for gi, g in enumerate(grp):
        pno, chars = g['page'], PL.pages[g['page'] - 1].chars
        lines = g['lines']
        body = [L for L in lines if L['band'] is None]
        sizes = collections.Counter(
            round(float(chars[i].get('size') or 0), 1) for L in body for i in L['chars'] if chars[i]['text'].strip()
        )
        body_size = sizes.most_common(1)[0][0] if sizes else 0
        left_x = min((L['x0'] for L in body), default=0)
        rec = {
            'page': pno,
            'label': labels.get(pno),
            'chars': sum(1 for L in lines for i in L['chars'] if chars[i]['text'].strip()),
            'paragraphs': 0,
            'decoration': [],
            'band_paragraphs': [],
            'joined_previous': False,
            'continues_on': None,
            'larger_type': any(L['size'] > body_size * 1.15 for L in body),
        }
        art_ops, p_ops, m_next, span_m = {}, {}, [0], {}

        def run_of_line(L):  # one marked run per text operation; a span's operations share one run (around the span)
            ms = []
            for idx in L['ops']:
                sid = g['op_span'].get(idx)
                if sid is not None and sid in span_m:
                    p_ops[idx] = span_m[sid]
                    continue
                p_ops[idx] = m_next[0]
                ms.append((pno, m_next[0]))
                if sid is not None:
                    span_m[sid] = m_next[0]
                m_next[0] += 1
            return ms

        page_units = []
        for L in [L for L in lines if L['band'] == 'top'] + [L for L in lines if L['band'] == 'bottom']:
            if L['deco']:  # a decoration line two pages away, or the folio alone (lib/bands.py)
                art_ops.update({idx: L['band'] for idx in L['ops']})
                rec['decoration'].append(norm_ws(L['text']))
            else:
                rec['band_paragraphs'].append(norm_ws(L['text']))
                page_units.append(('band-' + L['band'], run_of_line(L)))
        paras, cur, prev = [], [], None
        for L in body:
            if prev is not None and prev['right'] is not None and prev['x1'] < prev['right'] - LT_SHORT:
                paras.append(cur)
                cur = []
            cur += run_of_line(L)
            prev = L
        if cur:
            paras.append(cur)
        # cross-page joins read body lines only, and never a zone line the text block did not place (H4, N2 step 3)
        first_runs_on = body[0]['x0'] <= left_x + LT_INDENT and bands.joinable(body[0]) if body else False
        if paras:
            if gi == 0 and prev_run is not None and first_runs_on and _ran_to_margin(prev_run, after):
                joined_prev = paras.pop(0)
                rec['joined_previous'] = True
            elif gi > 0 and first_runs_on and last_body is not None and recs[-1].get('_ends_full'):
                units[last_body][1].extend(paras.pop(0))
                rec['joined_previous'] = True
        rec['_ends_full'] = (
            bool(body)
            and bands.joinable(body[-1])
            and body[-1]['right'] is not None
            and body[-1]['x1'] >= body[-1]['right'] - LT_SHORT
        )
        top_units = [u for u in page_units if u[0] == 'band-top']
        bot_units = [u for u in page_units if u[0] == 'band-bottom']
        units += top_units + [('body', p) for p in paras]
        if paras or (rec['joined_previous'] and gi > 0):
            last_body = len(units) - 1 if paras else last_body
        units += bot_units
        rec['paragraphs'] = len(paras) + len(top_units) + len(bot_units)
        g['p_ops'], g['art_ops'], g['n_mcid'] = p_ops, art_ops, m_next[0]
        recs.append(rec)
    if recs and recs[-1].pop('_ends_full', False) and N is not None:
        recs[-1]['continues_on'] = N
    for r in recs:
        r.pop('_ends_full', None)
    where = (
        'start of the document'
        if after is None
        # read before the join adds to it
        else (
            f'"{_tail(elem_text(after))}" ' + (f'on {PG(max(pp(after)))}' if pp(after) else '(page: not on this tag)')
        )
    )
    # write: each page's content, its index array, the elements, the reader's characters
    elem_of = {}
    new = []
    for kind, ms in units:
        pg0 = ms[0][0]
        el = new_elem('P', host, [m if p == pg0 else mcr(p, m) for p, m in ms], pg=pg0)
        new.append(el)
        for k in ms:
            elem_of[k] = el
    if joined_prev:
        set_kids(after, kids(after) + [mcr(p, m) for p, m in joined_prev])
        for k in joined_prev:
            elem_of[k] = after
    for g in grp:
        pno, page = g['page'], pages[g['page'] - 1]
        props = {
            'top': pikepdf.Dictionary(Type=pikepdf.Name('/Pagination'), Subtype=pikepdf.Name('/Header')),
            'bottom': pikepdf.Dictionary(Type=pikepdf.Name('/Pagination'), Subtype=pikepdf.Name('/Footer')),
        }
        out = []
        sp_open = {s['bdc']: s['ops'][0] for s in g['spans'].values()}
        sp_close = {s['emc'] for s in g['spans'].values()}
        for idx, ins in enumerate(g['ops']):
            if idx in sp_open:  # the new run goes around the publisher's span, its BDC through its EMC (review 04)
                o0 = sp_open[idx]
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/P'), pikepdf.Dictionary(MCID=g['p_ops'][o0])], pikepdf.Operator('BDC')
                    )
                    if o0 in g['p_ops']
                    else pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/Artifact'), props[g['art_ops'][o0]]], pikepdf.Operator('BDC')
                    ),
                    ins,
                ]
            elif idx in sp_close:
                out += [ins, pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC'))]
            elif idx in g['op_span']:
                out.append(ins)
            elif idx in g['p_ops']:
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/P'), pikepdf.Dictionary(MCID=g['p_ops'][idx])], pikepdf.Operator('BDC')
                    ),
                    ins,
                    pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')),
                ]
            elif idx in g['art_ops']:
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/Artifact'), props[g['art_ops'][idx]]], pikepdf.Operator('BDC')
                    ),
                    ins,
                    pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')),
                ]
            else:
                out.append(ins)
        page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
        arr = pt_arr(pno) if '/StructParents' in page.obj else None
        if arr is None:
            arr = pdf.make_indirect(pikepdf.Array())
            page.obj.StructParents = pt_new_key(arr)
        while len(arr) < g['n_mcid']:
            arr.append(None)
        for idx, m in g['p_ops'].items():
            arr[m] = elem_of[(pno, m)]
        chars = PL.pages[pno - 1].chars
        for idx, m in g['p_ops'].items():
            for i in g['op_chars'][idx]:
                chars[i]['mcid'] = m
                chars[i]['tag'] = 'P'
                chars[i]['mcs'] = None
        for idx in g['art_ops']:
            for i in g['op_chars'][idx]:
                chars[i]['mcid'] = None
                chars[i]['tag'] = 'Artifact'
        RI.touch(pno)
    ks = kids(host)
    j = next((i for i, k in enumerate(ks) if same(k, after)), None) if after is not None else -1
    set_kids(host, ks[: j + 1] + new + ks[j + 1 :])
    for el in new:
        _index_add(el, host)
    if joined_prev:
        _index_add(after, parent_of[after.objgen])
    index_fresh()
    for k, r in enumerate(recs):  # the group's later pages are read after the page before them
        r['after'] = where if k == 0 else f'{PG(recs[k - 1]["page"])}'
        res['tagged'].append(r)
        ok('leftover text: untagged text on a page with no tags, tagged as paragraphs', r['paragraphs'])
        if r['decoration']:
            ok('leftover text: running heads and folios made decoration', len(r['decoration']))
    return [(p, m, after) for p, m in joined_prev or []] + [
        (p, m, elem_of[(p, m)]) for _kind, ms in units for p, m in ms
    ]


def _ran_to_margin(prev_run, el):
    """True when the tagged block el is a paragraph whose last line on the page of prev_run (outside the bands) runs to its
    column's right edge: its paragraph goes on onto the next page."""
    if el is None or mapped(S(el)) != 'P':
        return False
    pno = prev_run[0]
    if not pno:
        return False
    pv = PL.pages[pno - 1].vis

    def body(c):
        return pv[1] + LT_TOP <= c['top'] <= pv[3] - LT_BOTTOM and c['text'].strip()

    own = [
        c
        for p_, sk, m in desc_runs(el, eff_pg.get(el.objgen))
        if p_ == pno and sk is None
        for c in RI.chars(pno, m)
        if body(c)
    ]
    if not own:
        return False
    last = max(own, key=lambda c: c['bottom'])
    line = [c for c in own if min(c['bottom'], last['bottom']) - max(c['top'], last['top']) > 0.05]
    x0, x1 = min(c['x0'] for c in line), max(c['x1'] for c in line)
    # the column's edge from its other lines (a line is not its own margin): the tagged lines that overlap this one across
    rows = collections.defaultdict(list)
    for c in PL.pages[pno - 1].chars:
        if (
            c.get('mcid') is not None
            and body(c)
            and not min(c['bottom'], last['bottom']) - max(c['top'], last['top']) > 0.05
        ):
            rows[round(c['top'])].append(c)
    edges = [
        max(c['x1'] for c in r) for r in rows.values() if min(c['x0'] for c in r) < x1 and x0 < max(c['x1'] for c in r)
    ]
    return bool(edges) and x1 >= max(edges) - LT_SHORT


# ================================================================== orphans: real content adopted into the tree


def op_adopt_orphans(spec):
    """Marked content that no tag owns, on pages the work order names as real content (notes, bibliography, body text):
    added to the tree as P elements. A text follows the tagged text drawn just before it when the page confirms that place
    (#227, B1.4: lib/orphans.py, a footnote's text after its number); any other goes, in the order it is drawn on the page, right after
    the last block on that page (or on an earlier page) that already holds tagged content. Lines are joined into one P until a line ends
    short of the right margin, which is where a paragraph ends."""
    reindex()
    LAST = {}  # #167: the last element on each page, one walk for the step, not one per page

    def anchor_for(pno):
        if 'map' not in LAST:
            LAST['map'] = last_on_pages()
        if run.TREE_CHECK and _og(LAST['map'].get(pno)) != _og(last_on_pages().get(pno)):
            _stale(f'the kept last-on-page map differs (page {pno})')
        return block_of(LAST['map'].get(pno))

    def held(e, anc):
        """The place stands in a contents page, a table, an index, a picture or a list, whose own steps decide what they hold (a note in one
        is a place like any other)."""
        host, x, inside = parent_of[anc.objgen], e, True
        while isinstance(x, pikepdf.Dictionary) and x.objgen in parent_of:
            t = mapped(S(x))
            if (
                t in ('TOC', 'TOCI', 'Table', 'Index')
                or inside
                and t in ('L', 'LI', 'LBody', 'Figure', 'Formula')
                and S(host) != 'Note'
            ):
                return True
            if x.objgen == host.objgen:
                inside = False
            x = parent_of[x.objgen]
        return False

    SEEN = {}  # {'pdf': the source, opened once, and only when a page needs it}

    def drawn(pno, tagged, by, res):
        """{a tagged mark without printed characters, or a form's own marked picture: the box of what it draws, or None}: the characters
        don't show where a picture stands. A mark that holds only spaces and draws nothing stays a text."""
        out = {m: None for m in tagged if not any(c['text'].strip() for c in by.get(m) or [])}
        if not out and not any(x.get('/Subtype') == '/Form' for x in (res.get('/XObject') or {}).values()):
            return out
        if 'pdf' not in SEEN:
            import pdfplumber

            SEEN['pdf'] = pdfplumber.open(READ)
        p = SEEN['pdf'].pages[pno - 1]
        for o in (*p.images, *p.rects, *p.lines, *p.curves):
            m = o.get('mcid') if o.get('mcs') is None else (o['mcs'], o.get('mcid'))
            if m is None or not isinstance(m, tuple) and m not in out:
                continue
            b, w = (o['x0'], o['top'], o['x1'], o['bottom']), out.get(m)
            out[m] = b if w is None else (min(w[0], b[0]), min(w[1], b[1]), max(w[2], b[2]), max(w[3], b[3]))
        p.close()
        return {m: b for m, b in out.items() if b is not None or not by.get(m)}

    def place(pno, a, ms, seq, by, tagged, art):
        """The block the runs ms follow, or None: the page confirms it, and nothing the page prints before them is read after them."""
        if a is None or not orphans.fits(a, ms, seq, by, tagged, art):
            return None
        anc = block_of(owner[(pno, a)])
        if anc is None or held(owner[(pno, a)], anc):
            return None
        els = {n.objgen: i for i, (n, _) in enumerate(all_elems())}
        end, stack, at = 0, [anc], {m: i for i, m in enumerate(seq)}
        while stack:  # the block's own text: none of it is drawn after ms, or on a later page
            n = stack.pop()
            end = max(end, els.get(n.objgen, 0))
            if any(
                p_ > pno or p_ == pno and at.get(m_, -1) > at[ms[-1]]
                for p_, m_ in own_mcids(n, eff_pg.get(n.objgen))
                if p_
            ):
                return None
            stack += [k for k in kids(n) if is_elem(k)]
        later = [
            m
            for m in tagged
            if els.get(owner[(pno, m)].objgen, 0) > end and not (m in art and orphans.beside(a, ms, by))
        ]  # a note's text stays at its number, wherever a picture is read
        return None if orphans.crossed(ms, later, by, art) else anc

    def adopt(pno, anc, paras):
        host = parent_of[anc.objgen] if anc is not None else run.DOC
        new = [new_elem('P', host, list(ms), pg=pno) for ms in paras]
        ks = kids(host)
        j = next((i for i, k in enumerate(ks) if anc is not None and same(k, anc)), len(ks) - 1)
        set_kids(host, ks[: j + 1] + new + ks[j + 1 :])
        for el, ms in zip(new, paras):
            for m in ms:
                owner[(pno, m)] = el
        for el in new:
            _index_add(el, host)  # #167: the new paragraphs indexed, not the whole tree walked again
        index_fresh()
        return new

    for rule in spec:
        label = rule.get('label', 'orphan content')
        for pno in pages_named(rule['pages']):
            pres = (
                _inherited(pages[pno - 1], '/Resources') or {}
            )  # only the page's own marked content, never a form XObject's
            seq = list(
                dict.fromkeys(
                    m_
                    for m_ in (
                        tagfix.bdc_mcid(ins.operands, pres)
                        for ins in pikepdf.parse_content_stream(pages[pno - 1], 'BDC')
                    )
                    if m_ is not None
                )
            )
            in_stream, order, by, forms = set(seq), [], collections.defaultdict(list), False
            for c in PL.pages[pno - 1].chars:
                m = c.get('mcid')
                if m is None:
                    continue
                forms = forms or c.get('mcs') is not None  # marked text in a form: its place on the page isn't in seq
                if m not in in_stream:
                    continue
                if m not in by and (pno, m) not in owner:
                    order.append(m)
                by[m].append(c)
            if not order:
                continue
            right = max(c['x1'] for m in order for c in by[m])
            tagged = {m for m in seq if (pno, m) in owner}
            placed, rest, n_in = [], [], 0
            found = orphans.segments(seq, by, tagged) if tagged and not forms else []
            art = drawn(pno, tagged, by, pres) if any(a is not None for a, _ in found) else {}
            for a, ms in found:
                anc = place(pno, a, ms, seq, by, tagged, art)
                (placed if anc is not None else rest).append((anc, ms))
            for anc, ms in placed:
                n_in += len(adopt(pno, anc, orphans.paragraphs(ms, by, right)))
            if placed:
                LAST.pop('map', None)
            #   ^ a page with no confirmed place keeps all its text in the order it is drawn, joined over the tagged text between
            paras = (
                [x for _, ms in rest for x in orphans.paragraphs(ms, by, right)]
                if placed
                else orphans.paragraphs(order, by, right)
            )
            if paras:
                anc = None
                q = pno
                while anc is None and q >= 1:
                    anc = anchor_for(q)
                    q -= 1
                new = adopt(pno, anc, paras)
                if 'map' in LAST:
                    LAST['map'][pno] = new[-1]  # they are the last on their page (inserted after its anchor)
            ok(f'orphans: adopted as paragraphs ("{label}")', n_in + len(paras))
            log.setdefault('adopted', []).append(
                {
                    'page': pno,
                    'label': label,
                    'runs': len(order),
                    'paragraphs': n_in + len(paras),
                    'first': norm_ws(''.join(c['text'] for c in by[order[0]])),
                    **({'unclear': len(paras)} if paras and (tagged or forms) else {}),
                }
            )
    if SEEN:
        SEEN['pdf'].close()


# ================================================================== 2. document properties
def op_document(spec):
    if 'title' in spec:
        pdf.docinfo['/Title'] = spec['title']
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            meta['dc:title'] = spec['title']
        ok('document: title')
    if spec.get('display_doc_title', True):
        if '/ViewerPreferences' not in pdf.Root:
            pdf.Root.ViewerPreferences = pikepdf.Dictionary()
        pdf.Root.ViewerPreferences.DisplayDocTitle = True
        ok('document: DisplayDocTitle')
    if 'lang' in spec:
        pdf.Root.Lang = pikepdf.String(spec['lang'])
        ok('document: /Lang')
    if (
        spec.get('remove_empty_acroform')
        and '/AcroForm' in pdf.Root
        and len(pdf.Root.AcroForm.get('/Fields') or []) == 0
    ):
        del pdf.Root['/AcroForm']
        ok('document: empty AcroForm removed')


# ================================================================== 2b. what a person approved beside the page (#227)
IN_TABLE = set()  # elements whose text a person's table took whole: a later step may still name them


def approval_why(it, offer_sha):
    """Why this approval can't be used, or None. Checked here too, whatever checked the work order before: the offer was read from this very file, it is
    the one that was approved, and a person is named."""
    o = it.get('offer') if isinstance(it, dict) else None
    if not isinstance(o, dict):
        return "it doesn't say what was approved"
    if not str((it.get('approved') or {}).get('by') or '').strip():
        return 'no person approved it'
    if it.get('sha') != offer_sha(o):
        return 'what it shows has changed since it was approved'
    if o.get('source') != SRC_SHA():
        return 'it was approved for another version of this PDF'
    return None


_src_sha = []


def SRC_SHA():
    if not _src_sha:
        with open(SRC, 'rb') as f:
            _src_sha.append(hashlib.sha256(f.read()).hexdigest())
    return _src_sha[0]


def op_tables_from_scans(spec):
    """Tables a person approved, one by one, beside the scan (lib/tablereview.py). Runs after every step that hides text or gives a word its spoken text
    and before the steps that read paragraphs, lists and headings. build() refuses before its first change, so a table is built whole or left as it was."""
    res = log['tables_from_scans'] = {'built': [], 'refused': []}
    for it in spec:
        o = it.get('offer') if isinstance(it, dict) else None
        pno = o.get('page') if isinstance(o, dict) else None
        what = f'table approved on {PG(pno)}'

        def no(why):
            reject(what, why)
            res['refused'].append({'page': pno, 'why': why})

        why = approval_why(it, tablereview.sha)
        if why:
            no(why)
            continue
        reindex()
        had = {g for g, p in eff_pg.items() if p == pno}
        words = {(m[0] or 0, m[1]) for row in o['rows'] for c in row for m in c['runs']}
        if any(
            p == pno and (sk or 0, m) in words
            for og, P in _SP_PENDING.items()
            for p, sk, m in desc_runs(P['el'], eff_pg.get(og))
        ):  # its spoken text is placed later (op_spoken_words): build() can't see it
            no('a line of this table was given its own spoken text, which would be lost in the table')
            continue
        run.TREE_V += 1  # build() writes the tag tree itself: the kept index is stale from here,
        try:
            r = tablereview.build(pdf, pno, o, it.get('header_rows'), it.get('header_cols'))
        except tablereview.Refused as e:
            no(str(e).rstrip('.'))
            continue
        except Exception as e:  # not a refusal: part of the tags may be written, so no PDF is
            sys.exit(
                f'apply.py stopped: the table approved on {PG(pno)} could not be built ({type(e).__name__}: {e}). Nothing was written. Take that approval back on the review page and run again.'
            )
        finally:
            run.TREE_V += 1  #   and after it, however it ended
        reindex()
        IN_TABLE.update(had - eff_pg.keys())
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
        ok('table built from a scan, approved by a person')


def op_text_pages(spec):
    """Page pictures a person treats as the text they show (lib/textpages.py): the Figure becomes decoration, and the page's own text is what is read.
    Its words are counted again here, after the steps that hide text: too few left, and the picture stays."""
    res = log['text_pages'] = {'as_text': [], 'refused': []}
    for it in spec:
        o = it.get('offer') if isinstance(it, dict) else None
        pno = o.get('page') if isinstance(o, dict) else None
        what = f'page treated as text, {PG(pno)}'

        def no(why):
            reject(what, why)
            res['refused'].append({'page': pno, 'why': why})

        why = approval_why(it, textpages.sha)
        if why:
            no(why)
            continue
        reindex()
        n = obj(o['obj'])
        if it.get('obj') != o['obj'] or not is_elem(n) or mapped(S(n)) != 'Figure' or eff_pg.get(n.objgen) != pno:
            no('its picture is no longer in the tag tree')
            continue
        told = {
            (sk or 0, m)
            for e, _ in all_elems()
            if mapped(S(e)) != 'Figure'
            for p, sk, m in own_runs(e, eff_pg.get(e.objgen))
            if p == pno
        }
        why = textpages.still_text(
            textpages.reached(scantables.page_words(PL.pages[pno - 1].chars, PL.pages[pno - 1].vis), told)[0], o
        )
        if why:
            no(why.rstrip('.'))
            continue
        op_artifacts(
            {
                'elements': [
                    {
                        'obj': o['obj'],
                        'type': 'Layout',
                        'label': 'page picture treated as text by a person',
                        'why': 'approved in review',
                    }
                ]
            }
        )
        if n.objgen in parent_of:
            no('its picture could not be taken out')
            continue
        res['as_text'].append(
            {'page': pno, 'obj': o['obj'], **it['approved'], **({'restored': True} if o.get('restored') else {})}
        )
        if o.get('restored') and isinstance(wo.get('alt'), list):
            wo['alt'] = [
                x for x in wo['alt'] if not isinstance(x, dict) or x.get('obj') != o['obj']
            ]  # no picture left to describe


def restored_text_pages():
    """#227, B1.1-6: the pages whose OCR text was put back and whose picture shows only that text, as entries of op_text_pages: the same step, the same second look."""
    out = []
    for pno, r in RESTORED_PAGES.items():
        if r.get('picture') != 'only_text':
            continue
        if not r['figure']:
            reject(f'page treated as text, {PG(pno)}', 'its picture could not be told from other pictures on the page')
            continue
        o = {'obj': r['figure'], 'page': pno, 'text_words': r['words'], 'source': SRC_SHA(), 'restored': True}
        out.append(
            {
                'obj': r['figure'],
                'offer': o,
                'sha': textpages.sha(o),
                'approved': {'by': r.get('reviewer'), 'date': r.get('recorded'), 'session': r.get('session')},
            }
        )
    return out


# ================================================================== a table's own children
# A table holds rows, groups of rows and a caption (PDF/UA 7.2-3). When a decision makes its caption something else (a heading, a
# paragraph, a note), that tag leaves the table and is read beside it. Every step that changes types calls settle_tables() at its
# end, and fix_table_kids() looks at the finished tree once more. Only what this run changed is moved.
IN_A_TABLE = {'TR', 'THead', 'TBody', 'TFoot', 'Caption'}
KIDS_WERE = {}  # {a table's child in the input: (its tag, what the role map made of it)}
KEPT_CAPTIONS = set()  # captions that no place beside the table could be found for: they stay captions
REMAPPED_KIDS = set()  # captions the publisher's role map called something else, and no decision named
LEFT_TABLE = {}  # {table: {'at': {child: its place}, 'before': [...], 'after': [...]}}: what left it


def live_types():
    """A function: tag → its type through the role map as it stands now (mapped() keeps the input's for a style a decision maps anew)."""
    rm, kept = _rm(), {}

    def to(t):
        if t not in kept:
            seen, x = set(), t
            while x in rm and x not in seen:
                seen.add(x)
                x = rm[x]
            kept[t] = x
        return kept[t]

    return to


def wrong_kids():
    """[(table, child, its type now)] for each child of a table that has no place in one."""
    now, is_table, out = live_types(), {}, []
    for e, par in all_elems():
        if par.objgen not in is_table:
            is_table[par.objgen] = now(S(par)) == 'Table'
        if is_table[par.objgen] and now(S(e)) not in IN_A_TABLE:
            out.append((par, e, now(S(e))))
    return out


def tables_as_they_were():
    now = live_types()
    for e, par in all_elems():
        if now(S(par)) == 'Table':
            KIDS_WERE[e.objgen] = (S(e), now(S(e)))


def changed_here(e):
    """Whether this run gave a table's child the type that has no place there (else it came that way with the file)."""
    if e.objgen not in KIDS_WERE:
        return True
    if e.objgen in REMAPPED_KIDS or e.objgen in KEPT_CAPTIONS and S(e) in IN_A_TABLE:
        return False
    tag, was = KIDS_WERE[e.objgen]
    return was in IN_A_TABLE or tag in IN_A_TABLE and (S(e) != tag or tag in log['rolemap'])


BESIDE = 3  # points a caption may reach into its table's box and still stand above or below it


def beside(table, e, gone):
    """('before' or 'after', how it was told) for child e of a table that the tags `gone` leave, or (None, None). The page decides:
    above the table or below it, in the same column, with no row on a page before or after. When it can't (side by side, on another
    page, no text found), e's place among the children does."""
    ks = kids(table)
    at = next(i for i, k in enumerate(ks) if same(k, e))
    stays = [not (is_elem(k) and k.objgen in gone) for k in ks]
    now = live_types()
    body = [k for k, s_ in zip(ks, stays) if s_ and is_elem(k) and now(S(k)) != 'Caption']
    own = {p for p, _sk, _m in desc_runs(e, eff_pg.get(e.objgen)) if p}
    if len(own) == 1 and body:
        pg = next(iter(own))
        a, b = box_of(e, pg), box_of_all(body, pg)
        rows = {p for k in body for p, _sk, _m in desc_runs(k, eff_pg.get(k.objgen)) if p}
        if (
            a and b and a[0] < b[2] and b[0] < a[2]
        ):  # beside another column's table, higher or lower says nothing of the order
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


def leave_table(table, e, side):
    """Moves child e of a table to stand beside it, whole: its content, spoken text and index entries stay its own, and what it took
    from the table (page, language) is written on it. Two that leave one table on the same side keep their order."""
    par = parent_of[table.objgen]
    left = LEFT_TABLE.setdefault(table.objgen, {'at': {}, 'before': [], 'after': []})
    at = left['at']
    for i, k in enumerate(kids(table)):
        if is_elem(k):
            at.setdefault(k.objgen, i)
    if '/Lang' in table and '/Lang' not in e:
        up = par
        while up is not None and '/Lang' not in up and up.objgen in parent_of:
            up = parent_of[up.objgen]
        if str(up.Lang if up is not None and '/Lang' in up else pdf.Root.get('/Lang', '')) != str(table.Lang):
            e.Lang = table.Lang
    pg = eff_pg.get(e.objgen)
    run._kept['index'] = None
    _index_drop(e)
    if '/Pg' not in e and pg is not None and pg != eff_pg.get(par.objgen):
        tree_set(e, '/Pg', pages[pg - 1].obj)
    detach_from(table, e)
    tree_set(e, '/P', par)
    ks = kids(par)
    where = {k.objgen: i for i, k in enumerate(ks) if is_elem(k)}
    i = where[table.objgen]
    if side == 'before':
        i = min([i] + [where[o] for o in left['before'] if o in where and at[o] > at[e.objgen]])
    else:
        i = max([i] + [where[o] for o in left['after'] if o in where and at[o] < at[e.objgen]]) + 1
    set_kids(par, ks[:i] + [e] + ks[i:])
    left[side].append(e.objgen)
    _index_add(e, par)
    index_fresh()


def settle_tables(step, wait=()):
    """After a step that changed types: each child that no longer has a place in its table leaves it. One that can't be placed is
    a caption again. Returns those, as [(tag, why, the type it had been given)]. wait: tags that a later decision names, which decides."""
    reindex()
    todo, back = {}, []
    for table, e, t in wrong_kids():
        if e.objgen not in wait and changed_here(e):
            todo.setdefault(table.objgen, (table, []))[1].append((e, t))
    for table, es in todo.values():
        gone = {e.objgen for e, _ in es}
        sides = [(e, t, *beside(table, e, gone)) for e, t in es]
        for e, t, side, how in sides:
            tag, was = KIDS_WERE.get(e.objgen, (None, None))
            row = {
                'obj': f'{e.objgen[0]} {e.objgen[1]}',
                'page': min(pages_of(e, eff_pg.get(e.objgen)) - {None}, default=None),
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
                row['text'] = excerpt(elem_gaptext(e))
                leave_table(table, e, side)
                log.setdefault('table_kids', {}).setdefault('moved', []).append({**row, 'side': side, 'by': how})
                ok('table: tag that is no longer its caption read beside it')
                continue
            if tag is None:
                continue  # made by this run, so there is nothing to go back to: fix_table_kids() lists it
            e.S = pikepdf.Name('/' + (was if was in TABLE_PARTS else 'Caption'))
            KEPT_CAPTIONS.add(e.objgen)
            back.append((e, why, t))
            log.setdefault('table_kids', {}).setdefault('kept', []).append({**row, 'why': why})
    return back


def later_retypes():
    return {obj(it['obj']).objgen for it in wo.get('retype') or []}


def kept_caption(what, back):
    for e, why, t in back:
        reject(
            f'{what} {e.objgen[0]} {e.objgen[1]}',
            f'{t} has no place inside a table, and the tag was not moved out: {why}',
        )


def fix_table_kids():
    """The finished tree, after the last step that changes types: what this run left inside a table leaves it, and what came that way
    with the file is listed for a person."""
    n = len((log.get('table_kids') or {}).get('moved', []))
    kept_caption('table', settle_tables('check'))
    new = (log.get('table_kids') or {}).get('moved', [])[n:]
    if new:
        first = log.get('empty_tags') or {}
        fix_empty_tags()  # a table may have nothing left in it now
        log['empty_tags'] = {k: v if k == 'kept' else (first.get(k) or []) + v for k, v in log['empty_tags'].items()}
        if any(re.fullmatch('H[1-6]?', x['type']) for x in new):
            fix_outline()
    by_page = collections.defaultdict(list)
    for _table, e, t in wrong_kids():
        by_page[min(pages_of(e, eff_pg.get(e.objgen)) - {None}, default=None)].append(t)
    if by_page:
        log.setdefault('table_kids', {})['found'] = [
            {'page': p, 'types': dict(collections.Counter(ts))} for p, ts in by_page.items()
        ]
    for p, ts in sorted(by_page.items(), key=lambda x: x[0] or 0):
        log['deferred'].append(
            {
                'what': f'{len(ts)} tag{"" if len(ts) == 1 else "s"} directly inside a table, but not a row or a caption',
                'why': 'move each out of its table',
                **({'page': p} if p else {}),
            }
        )


def _set_parent(tag: pikepdf.Dictionary, parent: pikepdf.Dictionary) -> None:
    tree_set(tag, '/P', parent)


def fix_list_kids() -> None:
    """#227 (301q): a paragraph, a note or another tag directly in a list gets a list item of its own (lib/listkids.py). After every step that reads
    lists, so none takes these items for the file's. A list with an unclear part stays, and veraPDF still names it."""
    now = live_types()

    def role(tag):
        return now(S(tag))

    done = listkids.repair(all_elems(), listkids.Tree(role, kids, is_elem, new_elem, set_kids, _set_parent))
    for tag in done.given:
        page = min(pages_of(tag, eff_pg.get(tag.objgen)) - {None}, default=None)
        rule_fix('7.2-19', 1, f'{role(tag)} on {PG(page)}' if page else role(tag))
    for _list, count in done.changed:
        ok('list: tag that stood directly in it given a list item', count)
    if done.left:
        pages_left = [min(pages_of(tag, eff_pg.get(tag.objgen)) - {None}, default=None) for tag in done.left]
        log['lists_left'] = [{'page': page} for page in pages_left]
    if done.changed:
        reindex()


# ================================================================== what a figure said, once it is text or has a new alt text
FIGURES = {}  # {a tag that is a figure in the input: the tag}


def figures_as_they_were():
    now = live_types()
    FIGURES.update({e.objgen: e for e, _ in all_elems() if now(S(e)) == 'Figure'})


readable = linkalts.readable  # not a space or an invisible character, and one that a reader can say


def drawn_start(text, cs):  # what is printed, after a first letter that is only drawn ("H" as a picture, then "ello")
    t = text.strip()
    return any(t[:n].strip() and spoken_matches_print(t[n:], cs) for n in (1, 2))


def drop_figure_speech(wait=()):
    """#227: a figure that a decision made text. A reader would say its old alt or spoken text and never the printed words, so the alt
    text goes, and so does a spoken text that isn't what is printed there (sponsor rule 1). A tag keeps both where most of its characters
    can't be read, or none is there (a drawn initial), and where they add only a drawn first letter to the print: the page can't replace
    them. wait: the tags that a later decision names."""
    now = live_types()
    for og, e in list(FIGURES.items()):
        if og in wait or og not in parent_of or now(S(e)) in ('Figure', 'Formula'):
            continue
        del FIGURES[og]
        gone = {}
        cs = [c for c in elem_chars(e) if c['text'].strip()]
        spoken = str(e.get('/ActualText', ''))
        if (
            2 * sum(map(readable, cs)) <= len(cs)
            or og not in SPOKEN_OF
            and drawn_start(spoken if spoken.strip() else str(e.get('/Alt', '')), cs)
        ):
            continue
        if '/ActualText' in e and og not in SPOKEN_OF and not spoken_matches_print(spoken, cs):
            gone['spoken'] = spoken
            del e['/ActualText']
        if '/Alt' in e:
            gone['alt'] = str(e.Alt)
            del e['/Alt']
        if gone:
            log.setdefault('figure_speech', []).append(
                {
                    'obj': f'{og[0]} {og[1]}',
                    'page': min(pages_of(e, eff_pg.get(og)) - {None}, default=None),
                    'type': now(S(e)),
                    **gone,
                }
            )
            ok('figure made text: its old alt or spoken text taken away')


def drop_late_figure_speech():
    """Figures that a step after the retypes made text (a caption, a list item, a note). One made a Div only holds a picture and its caption."""
    now = live_types()
    drop_figure_speech({og for og, e in FIGURES.items() if now(S(e)) == 'Div'})


ALT_GOES = {}  # {a link with printed text that its alt text would hide from a reader: (the tag, that alt text, why)}


def _page_of_tag(tag: pikepdf.Dictionary, above: int | None) -> int | None:
    return eff_pg.get(tag.objgen, above)


def _chars_of_run(run: tuple) -> list[dict]:
    return RI.chars_at(*run)


def _why_alt_goes(link: pikepdf.Dictionary) -> str:
    """linkalts.why_it_goes() for a tag of the PDF as it stands now, as long as its text can be read by its marks (before fix_language_parts)."""
    return linkalts.why_it_goes(link, eff_pg.get(link.objgen), linkalts.Reader(_page_of_tag, run_of, _chars_of_run))


def links_as_they_were() -> None:
    """#227 (301q row 10, 304r): before any step, the links whose alt text says less than their printed words (lib/linkalts.py). It goes at the end
    of the run; until then every step treats the link's words as read (unspoken_owner). settle_link_alts() asks again before anything is written."""
    now = live_types()
    links = [e for e, _parent in all_elems() if '/Alt' in e and now(S(e)) == 'Link']
    places = collections.Counter(e.objgen for e in links)
    for e in links:
        why = _why_alt_goes(e) if places[e.objgen] == 1 else ''
        if why:
            ALT_GOES[e.objgen] = (e, str(e.Alt), why)


def alt_goes(n: pikepdf.Dictionary) -> bool:
    """The alt text of this link goes at the end of the run, and no step wrote another one since."""
    return n.objgen in ALT_GOES and '/Alt' in n and str(n.Alt) == ALT_GOES[n.objgen][1]


def settle_link_alts() -> None:
    """Right before the language step writes its Spans, when every step that moves or hides text is done and the text can still be read by its marks:
    each alt text of links_as_they_were() is asked about again, as the tags stand now. One that stays after all (its words were hidden, another
    step gave the link a name, the tag is a figure now) hides its words, so nothing may be written for them: what is planned there is refused, and
    a whole run's language tag is taken back. After this the answer is final: a trial, the language step and the end of the run go by it."""
    reindex()
    now = live_types()
    for og, (link, _alt, why) in list(ALT_GOES.items()):
        in_tree = og in parent_of
        if in_tree and alt_goes(link) and now(S(link)) not in ('Figure', 'Formula') and _why_alt_goes(link):
            if why == 'placeholder' and now(S(link)) == 'Link' and not names_a_link(said_without_alt(link)):
                NAMED_BY_PICTURE.add(og)
            continue
        del ALT_GOES[og]
        if in_tree and '/Alt' in link:
            _nothing_said_under(link)
    for link, _parent in all_elems():
        if '/Alt' in link and now(S(link)) == 'Link' and is_placeholder(str(link.Alt)) and not alt_goes(link):
            _keep_entry(link, now)


def _keep_entry(link: pikepdf.Dictionary, now: Callable[[str], str]) -> None:
    """For name_links(): the printed text of the contents entry that this link stands in, as long as it can be read by its marks."""
    up = parent_of.get(link.objgen)
    while up is not None and up.objgen in parent_of and now(S(up)) not in ('TOCI', 'TOC'):
        up = parent_of[up.objgen]
    if up is not None and now(S(up)) == 'TOCI':
        ENTRY_OF[link.objgen] = elem_text(up)


def _nothing_said_under(link: pikepdf.Dictionary) -> None:
    """Take back or refuse what the language, hyphen and split-word steps placed under a link whose alt text is read instead (as spoken_whole does
    for a heading's own spoken text). Before fix_language_parts, so nothing but whole-run tags is written yet."""
    why = langreq.SPOKEN_WHY
    for phrase in _HY_PHRASES:
        if HY_ON.get(phrase['hyphen']) and _sp_under(phrase['owner'], link):
            hy_off(phrase['hyphen'], why)
    for (pno, mcid), parts in _LANG_SPLITS.items():
        if not _sp_under(elem_of(pno, mcid), link):
            continue
        for part in parts:
            if 'hyphen' in part or part.get('spoken_refused') or not _on(part):
                continue
            part['spoken_refused'] = True
            if 'phrase' not in part:  # a phrase is refused once, below
                lang_refuse(pno, mcid, why, part)
    for phrase in _LANG_PHRASES:
        if phrase.get('spoken_refused') or not _on(phrase) or not _sp_under(phrase['owner'], link):
            continue
        phrase['spoken_refused'] = True
        place = phrase.get('place') or {}
        refused = {'text': phrase['form'], 'lang': phrase['lang'], 'key': place.get('key'), 'pid': place.get('pid')}
        if place.get('pieces'):
            refused.update(piece=place['piece'], pieces=place['pieces'])
        lang_refuse(phrase['page'], phrase['segs'][0][0], why, refused)
    for pno, mcid in [run for run in _LANG_UNDO if _sp_under(elem_of(*run), link)]:
        undo_whole_tag(pno, mcid, why)


def drop_link_alts() -> None:
    """The alt texts that settle_link_alts() let go, and no others, last, so that no step sees a change. Asked by the tags as they are now: a link
    whose words are all hidden since keeps its alt text, and then nothing was written for them either. "link object" is counted by itself (#227),
    and name_links() takes it from a link that only a picture names, and gives a name to the links that still say it."""
    reindex()
    placeholders, gone = [], []
    for og, (link, alt, why) in ALT_GOES.items():
        if og in NAMED_BY_PICTURE or og not in parent_of or not alt_goes(link) or not desc_runs(link, eff_pg.get(og)):
            continue
        del link['/Alt']
        page = min(pages_of(link, eff_pg.get(og)) - {None}, default=None)
        if why == 'placeholder':
            placeholders.append(page)
        else:
            gone.append({'page': page, 'alt': linkalts.shown(alt), 'why': why})
    if placeholders:
        log['link_placeholders'] = {'count': len(placeholders), 'pages': sorted(set(placeholders) - {None})}
        ok('link: placeholder alt text taken away', len(placeholders))
    if gone:
        log['link_alts'] = sorted(gone, key=lambda x: x['page'] or 0)
        ok('link: alt text that said less than the printed words taken away', len(gone))


NAMED_BY_PICTURE = set()  # the "link object" links without printed text whose picture says something
ENTRY_OF = {}  # {a link that still says "link object": the printed text of the contents entry it stands in}
is_placeholder, names_a_link = linkalts.placeholder, linkalts.names


def said_without_alt(e, depth=0):
    """What a reader says for a tag without its alt text: the spoken text of the tag or of a tag inside it goes before the print."""
    if '/ActualText' in e or depth > 30:
        return str(e.get('/ActualText', ''))
    pg = eff_pg.get(e.objgen)
    runs = [k if is_elem(k) else run_of(k, pg) for k in kids(e)]
    return ' '.join(
        said_without_alt(k, depth + 1) if is_elem(k) else ''.join(c['text'] for c in RI.chars_at(*k) if readable(c))
        for k in runs
        if is_elem(k) or k and k[0]
    )


def link_target(a):
    """Where a link leads: its web address, its page in the book, or None: missing, outside the book, a script or a file, or two places."""
    act = a.get('/A')
    uri = str(act.get('/URI', '')).strip() if act is not None and str(act.get('/S')) == '/URI' else ''
    try:
        dp = dest_page(a)
        if act is None or '/Dest' not in a:
            return uri or dp
        d = dest_page(pikepdf.Dictionary(Dest=a.Dest))
        return dp if dp == d and not uri else None
    except Exception:
        return None  # a target written in a way that can't be read


def own_entry(said, entry):
    """A contents link's description without the words of the entry above that its area touches: said ends with the whole entry the link stands in."""
    m = re.fullmatch(r'(.*), page (\w+)', said, re.S)
    full, own = (f'{m[1]} {m[2]}' if m else said), ''.join(entry.split())
    if not any(map(str.isalpha, own)) or not ''.join(full.split()).endswith(own):
        return said
    at = len(full)
    left = len(own)
    while left:
        at -= 1
        left -= not full[at].isspace()
    return said[at:] if at < len(m[1] if m else said) else said


def name_links():
    """#227, levels 2 and 3: a link that still says "link object" has no printed words. A picture in it with an alt text of its own names
    it; else its description does, where the link leads somewhere that can be read. A web link whose description doesn't hold its
    address takes the address as both: the words under its area are often parts of other lines. The other links stay as they are and
    are listed."""
    now, unnamed, on_page, unsaid = live_types(), [], {}, []

    def told(e):
        return any(
            is_elem(k) and (any(names_a_link(str(k[x])) for x in ('/Alt', '/ActualText') if x in k) or told(k))
            for k in kids(e)
        )

    for og in [og for og, (e, _) in NAMED_LINKS.items() if og not in parent_of]:
        del NAMED_LINKS[og]  # its page part was hidden or taken out since
    for e, _ in all_elems():
        lost = (
            e.objgen != (0, 0) and e.objgen in NAMED_LINKS and not desc_runs(e, eff_pg.get(e.objgen))
        )  # its words were hidden since
        if not lost and not ('/Alt' in e and now(S(e)) == 'Link' and is_placeholder(str(e.Alt))):
            continue
        NAMED_LINKS.pop(e.objgen, None)
        on = [k.Obj for k in kids(e) if is_objr(k)]
        if not on_page:
            on_page.update({a.objgen: q for q, pg in enumerate(pages, 1) for a in pg.obj.get('/Annots') or []})
        p = on and on_page.get(on[0].objgen) or eff_pg.get(e.objgen)
        if told(e):
            del e['/Alt']
            NAMED_LINKS[e.objgen] = (e, {'page': p, 'name': None, 'from': 'picture'})
            continue
        to = {link_target(a) for a in on}
        to = to.pop() if len(to) == 1 else None
        if to is None:
            unnamed.append({'page': p})
            continue
        name = ' '.join(dict.fromkeys(re.sub(r'\s+', ' ', str(a.get('/Contents', ''))).strip() for a in on))
        if not names_a_link(name):
            name = f'Go to page {labels.get(to, to)}' if isinstance(to, int) else to
        web = (
            isinstance(to, str)
            and re.match(r'(?:https?://|www\.)', to, re.I)
            and to not in name
            and not licencelinks.says(name, to)
        )
        new = to if web else own_entry(name, ENTRY_OF.get(e.objgen, ''))
        if new != name:
            name = new
            for a in on:
                a.Contents = pikepdf.String(name)
                unsaid.append(SENTENCE_OF.get(a.objgen))
        e.Alt = pikepdf.String(name)
        NAMED_LINKS[e.objgen] = (
            e,
            {
                'page': p,
                'name': name,
                **({'from': 'address', 'areas': [on_page.get(a.objgen) for a in on]} if web else {'from': 'target'}),
            },
        )
    if NAMED_LINKS:
        log['links_named'] = sorted((r for _, r in NAMED_LINKS.values()), key=lambda r: r['page'] or 0)
        ok('link: given a name', len(NAMED_LINKS))
    if unnamed:
        log['links_unnamed'] = unnamed
    if any(unsaid):
        log['link_descriptions'] = [
            x for x in log['link_descriptions'] if not any(x is y for y in unsaid)
        ]  # what a link no longer says isn't listed


def _entry_pieces(tag: pikepdf.Dictionary, depth: int = 0) -> Iterator[str | list[dict]]:
    """What a contents entry reads, in tag order, without an entry inside it: the characters of each run, or a part's spoken text."""
    for kid in kids(tag):
        if not is_elem(kid):
            run = run_of(kid, eff_pg.get(tag.objgen))
            if run and run[0]:
                yield [c for c in RI.chars_at(*run) if readable(c)]
        elif _bm_type(kid) in ('TOC', 'TOCI') or depth > 30:
            continue
        elif '/ActualText' in kid:
            yield str(kid.ActualText)
        else:
            yield from _entry_pieces(kid, depth + 1)


def _entry_words(entry: pikepdf.Dictionary) -> str | None:
    """A contents entry's own words in tag order, with spaces from gaps, without those of an entry inside it. A part with spoken text reads as
    that; None when such a part stands in an entry without space characters, where the gap beside it can't be told."""
    if '/ActualText' in entry or '/Alt' in entry:
        return None
    parts, chars = [], []
    for piece in _entry_pieces(entry):
        if isinstance(piece, list):
            chars += piece
            continue
        if chars:
            parts.append(GT(chars))
            chars = []
        parts.append(piece)
    if chars:
        parts.append(GT(chars))
    return ''.join(parts) if len(parts) < 2 or ' ' in ''.join(parts) else None


def _is_link_area(kid: Any) -> bool:
    """Whether a tag's kid is the clickable area of a link."""
    return is_objr(kid) and isinstance(kid.get('/Obj'), pikepdf.Dictionary) and str(kid.Obj.get('/Subtype')) == '/Link'


def name_contents_links() -> None:
    """#227: a link in a contents entry says that entry and its page, where the entry proves the page itself (lib/linknames.py). After name_links()
    and after the steps that build the entries: until now a link says the words under its area, which can be parts of the lines around it."""
    now = live_types()
    entries = [e for e, _parent in all_elems() if now(S(e)) == 'TOCI']
    found = [(e, linknames.links_of(e, kids, is_elem, _is_link_area, lambda tag: now(S(tag)))) for e in entries]
    times = collections.Counter(a.objgen for _entry, areas in found for _tag, a in areas)
    fixes = (wo.get('links') or {}).get('toc_text_fixes') or []
    numbers = {CITED.get(p, label) for p, label in labels.items()} - {''}
    ours = {
        a.objgen for _pno, a, _text, _fix in LINK_SAID
    }  # the links whose name this run wrote; op_links() keeps the others of an edited PDF
    ours |= {
        k.Obj.objgen for e, said in NAMED_LINKS.values() if said['from'] == 'target' for k in kids(e) if is_objr(k)
    }
    changed, kept, above = [], [], None
    for entry, areas in found:
        leads = {(link_target(a), dest_place(a)) if times[a.objgen] == 1 else (None, None) for _tag, a in areas}
        to = leads.pop()[0] if len(leads) == 1 else None
        words = _entry_words(entry) if isinstance(to, int) else None
        if words is None:
            continue
        for wrong, right in fixes:
            words = re.sub(wrong, right, words)
        printed = CITED.get(to, labels.get(to))
        new = linknames.said(words, printed)
        if new is None:
            continue
        unclear, above = linknames.several(words, numbers, above), printed
        if unclear:
            kept.append({'page': eff_pg.get(entry.objgen), 'entry': words, 'why': 'several'})
            continue
        for tag, area in areas:
            was = str(area.get('/Contents', ''))
            if area.objgen not in ours and linknames.stays(was, printed):
                continue
            name = linknames.with_own_words(was, new)
            if name == was:
                continue
            area.Contents = pikepdf.String(name)
            if '/Alt' in tag and str(tag.Alt) == was:  # name_links() gave it the same words
                tag.Alt = pikepdf.String(name)
                if tag.objgen in NAMED_LINKS:
                    NAMED_LINKS[tag.objgen][1]['name'] = name
            changed.append({'page': eff_pg.get(tag.objgen), 'was': was, 'now': name})
    if kept:
        log['links_entries_unclear'] = kept
    if changed:
        log['links_by_entry'] = changed
        ok('links: named by their own contents entry', len(changed))


# ================================================================== 3. headings
STD_HEADINGS = {'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'P', 'Span', 'Caption', 'Note', 'Div'}
# STANDARD_TYPES (lib/workorder_check.py): a RoleMap entry may not remap one of these, so a decision like
# "H1 → H3" for a publisher style literally named H1 is carried out as a retype of every element with that tag.
PENDING_STD = {}
CAPTION_KEPT = "its table or list can't be taken apart, so it stays the caption"
MADE_TEXT: set[tuple[int, int]] = (
    set()
)  # headings that _make_text() made paragraphs: a new level for every P is not meant for them
TYPE_GIVEN: dict[
    tuple[int, int], str
] = {}  # {tag: the type that this order gives it}: what the file's role map says of that type is meant for the file's own tags


def give_type(el: pikepdf.Dictionary, kind: str) -> None:
    el.S = pikepdf.Name('/' + kind)
    TYPE_GIVEN[el.objgen] = kind


def op_rolemap(spec):
    if '/RoleMap' not in st:
        st.RoleMap = pikepdf.Dictionary()
    RM = st.RoleMap
    for k, v in spec.items():
        if v not in STD_HEADINGS:
            reject(f'rolemap {k}', f'{v} is not an allowed target')
            continue
        if '/' + k not in RM:
            if k in STANDARD_TYPES and k != v:
                PENDING_STD[k] = v
                continue  # done by op_rolemap_standard, after merges
            if k in STANDARD_TYPES:
                reject(f'rolemap {k}', 'already this standard tag')
                continue
            n = sum(1 for e, _ in all_elems() if S(e) == k)
            if not n:
                reject(f'rolemap {k}', 'style not in RoleMap and no element carries it')
                continue
            RM['/' + k] = pikepdf.Name('/' + v)
            RMAP[k] = v
            ok('role map: style with no mapping mapped')  # veraPDF 7.1-5
            log['rolemap'][k] = {'to': v, 'how': 'RoleMap (added: the style had no mapping)', 'elements': n}
            continue
        n = sum(1 for e, _ in all_elems() if S(e) == k)
        if str(RM['/' + k]) != '/' + v:
            RM['/' + k] = pikepdf.Name('/' + v)
            ok('heading: RoleMap level')
        log['rolemap'][k] = {'to': v, 'how': 'RoleMap', 'elements': n}
    kept_caption('rolemap', settle_tables('rolemap', later_retypes()))
    drop_figure_speech(later_retypes())


def op_rolemap_standard(_spec):
    """Carry out RoleMap decisions on standard tags (e.g. H1 → H3) as retypes. All targets are collected first, so
    H1 → H2 and H2 → H3 in the same work order do not chain."""
    if not PENDING_STD:
        return
    reindex()
    as_they_are = KEPT_AS_TEXT | RESTORED_OG | MADE_TEXT
    todo = [(e, PENDING_STD[S(e)]) for e, _ in all_elems() if S(e) in PENDING_STD and e.objgen not in as_they_are]
    stays = captions_of_flattened()[1] if 'Caption' in PENDING_STD else set()
    for e, v in todo:
        if e.objgen in stays:
            reject(f'rolemap Caption → {v}, {e.objgen[0]} {e.objgen[1]}', CAPTION_KEPT)
    todo = [(e, v) for e, v in todo if e.objgen not in stays]
    held = {e.objgen: (e, v) for e, v in todo if e.objgen in NOT_JOINED and v not in HEADING_LEVEL}
    for e, v in held.values():
        reject(f'rolemap {S(e)} → {v}, {e.objgen[0]} {e.objgen[1]}', joinheads.SKIPS)
    todo = [(e, v) for e, v in todo if e.objgen not in held]
    cnt = collections.Counter()
    for e, v in todo:
        cnt[(S(e), v)] += 1
        give_type(e, v)
    for k, v in PENDING_STD.items():
        n = cnt.get((k, v), 0)
        log['rolemap'][k] = {'to': v, 'how': 'retype (standard tag)', 'elements': n}
        if n:
            ok(f'heading: standard tag {k} → {v} (retyped)', n)
        elif k not in {S(e) for e, _v in held.values()}:
            reject(f'rolemap {k}', 'no element carries this tag')
    kept_caption('rolemap', settle_tables('rolemap', later_retypes()))
    drop_figure_speech(later_retypes())
    reindex()


@guarded('merge')
def merge(el, direction, allowed):
    par = parent_of[el.objgen]
    ks = kids(par)
    i = next(j for j, k in enumerate(ks) if same(k, el))
    other = (ks[i + 1] if i + 1 < len(ks) else None) if direction == 'next' else (ks[i - 1] if i > 0 else None)
    if not (is_elem(other) and S(other) in allowed):
        reject(f'merge {S(el)} {el.objgen}', f'{direction} sibling is not one of {allowed}')
        return
    why = stm_refusal(kids(el))  # #166: a form run moves only when its form's index entry can follow
    if why:
        reject(f'merge {S(el)} {el.objgen}', why)
        return
    fold(el, other, direction == 'next')
    ok(f'heading: merged into {direction}')


def fold(el: pikepdf.Dictionary, other: pikepdf.Dictionary, first: bool) -> None:
    """Everything in el becomes part of other, at its start (first) or its end, and el leaves the tree. stm_refusal(kids(el)) is asked before."""
    par, opar = parent_of[el.objgen], parent_of[other.objgen]
    spg, moved = eff_pg[el.objgen], []
    run._kept['index'] = None
    _index_drop(el)
    _index_drop(other)  # #167: no whole walk per merged element (index_fresh below)
    for k in kids(el):
        if isinstance(k, int):
            moved.append(mcr(spg, k))
            pt_set_mcid(spg, k, other)
        elif is_pmcr(k):
            p = pidx[k.Pg.objgen] if '/Pg' in k else spg
            moved.append(mcr(p, int(k.MCID)))
            pt_set_mcid(p, int(k.MCID), other)
        elif is_mcr(k):  # form-XObject content keeps its own reference, and its form's
            moved.append(k)  #   index entry now names the element it joined (#166)
            if isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
                form_slot_set(k, other)
        else:
            if is_elem(k):
                tree_set(k, '/P', other)
            moved.append(k)
    set_kids(other, moved + kids(other) if first else kids(other) + moved)
    set_kids(par, without(kids(par), el))
    _index_add(other, opar)
    index_fresh()


def op_merges(spec):
    for rule in spec:
        for el, par in all_elems():
            if S(el) == rule['style']:
                merge(el, rule['direction'], tuple(rule['with']))


JOINED: set[tuple[int, int]] = set()  # the tags that op_join folded into a heading
NOT_JOINED: set[tuple[int, int]] = (
    set()
)  # headings that the order joins and makes text, by tag or by style: the join is refused, and the heading below needs them


def _types_to_come() -> dict[tuple[int, int], str]:
    """{tag: the type that a later step gives it}, one by one."""
    out = {}
    for row in wo.get('retype') or []:
        out[obj(row['obj']).objgen] = row['type']
    for group in wo.get('heading_groups') or []:
        out.update({obj(r['obj']).objgen: group['level'] for r in group['lines'] if not r.get('cut')})
    return out


def _type_in_the_end(el: pikepdf.Dictionary, new: dict[tuple[int, int], str]) -> str:
    if el.objgen in MADE_TEXT and el.objgen not in new:
        return 'P'
    return (
        new.get(el.objgen) or PENDING_STD.get(S(el)) or _style_becomes(S(el)) or mapped(S(el))
    )  # what the order says is final (fix_standard_remaps)


def _leaves_outline(el: pikepdf.Dictionary, new: dict[tuple[int, int], str]) -> bool:
    """Whether a step after the headings makes a tag a contents entry, a note or a list item (op_toc, op_notes, op_lists): then it is no heading in the end."""
    style = new.get(el.objgen) or PENDING_STD.get(S(el)) or S(el)
    if style in ((wo.get('notes') or {}).get('styles') or []) or any(
        rule.get('first_style') == style for rule in wo.get('lists') or []
    ):
        return True
    spec = wo.get('toc')
    if (
        not spec or not toc_range_fits(spec) or (not spec.get('pages') and style in STANDARD_TYPES)
    ):  # op_toc refuses these
        return False
    return is_toc_entry(el, style, spec)


def _style_becomes(style: str) -> str | None:
    """The type that this order gives a style of the publisher's own (op_rolemap has written it into the RoleMap; mapped() still says what it was)."""
    target = (wo.get('rolemap') or {}).get(style)
    return target if style not in STANDARD_TYPES and target in STD_HEADINGS else None


def _keep_its_level(line: joinheads.Piece, was: dict[tuple[int, int], int]) -> None:
    """A line whose join was refused, and that the same order makes text, stays the heading it was: the heading below it would skip a level."""
    NOT_JOINED.add(line.tag)
    el = pdf.get_object(line.tag)
    target = _style_becomes(S(el))
    if target and target not in HEADING_LEVEL:  # the style as a whole is text now: this one tag gets its level by name
        reject(f'rolemap {S(el)} → {target}, {line.tag[0]} {line.tag[1]}', joinheads.SKIPS)
        give_type(el, f'H{was[line.tag]}')


def _why_held(el: pikepdf.Dictionary) -> str | None:
    """Why the words of a tag can't become part of another one, or can't take others."""
    if any(k in el for k in ('/ActualText', '/Alt', '/E')):
        return 'it has spoken text or a description of its own'
    if '/ID' in el:
        return 'other parts of the file can point at its tag'
    if any(is_objr(k) or is_elem(k) and mapped(S(k)) not in HEAD_KIDS for k in kids(el)):
        return 'it holds more than its line'
    return stm_refusal(kids(el))


def _holds_link(el: pikepdf.Dictionary) -> bool:
    """Whether an annotation stands anywhere under a tag."""
    return any(is_objr(k) or is_elem(k) and _holds_link(k) for k in kids(el))


def _usual_size() -> float:
    """The size of most letters of the book."""
    sizes = collections.Counter(round(c['size'], 1) for page in PL.pages for c in page.chars if c['text'].strip())
    return sizes.most_common(1)[0][0] if sizes else 0


def _outline_levels(
    new: dict[tuple[int, int], str],
) -> tuple[list[tuple[tuple[int, int], int]], dict[tuple[int, int], int]]:
    """[(tag, its level in the end, 0 for none)] of every tag that is or becomes a heading, in reading order, and {tag: the level it has now}."""
    levels, was = [], {}
    for el, _parent in all_elems():
        then, now = HEADING_LEVEL.get(mapped(S(el)), 0), HEADING_LEVEL.get(_type_in_the_end(el, new), 0)
        if now and _leaves_outline(el, new):
            now = 0
        if then:
            was[el.objgen] = then
        if then or now:
            levels.append((el.objgen, now))
    return levels, was


def _make_text(el: pikepdf.Dictionary, was: int, **why: Any) -> None:
    """A heading becomes a paragraph, and stays one; report.py lists it with the reason. was: the level it would have had."""
    el.S = pikepdf.Name('/P')
    MADE_TEXT.add(el.objgen)
    log.setdefault('made_text', []).append(
        {
            'obj': f'{el.objgen[0]} {el.objgen[1]}',
            'page': eff_pg.get(el.objgen),
            'text': excerpt(elem_gaptext(el)),
            'was': f'H{was}',
            **why,
        }
    )


def _heading_line(el: pikepdf.Dictionary, runs: list[tuple], level: int, decided: bool) -> unhiddenheads.Line:
    """A heading on one page, with the runs that print something and the edges of the page where it stands."""
    page = runs[0][0]
    printed = {
        (stream or 0, mcid): [c for c in RI.chars_at(page, stream, mcid) if c['text'].strip()]
        for _page, stream, mcid in runs
    }
    tops = [c['top'] for chars in printed.values() for c in chars]
    bands_ = unhiddenheads.bands_of(PL.pages[page - 1], min(tops)) if tops else frozenset()
    return unhiddenheads.Line(
        el.objgen,
        page,
        elem_gaptext(el),
        level,
        decided,
        frozenset(run for run, chars in printed.items() if chars),
        bands_,
    )


def op_unhidden_heads(_spec: Any) -> None:
    """A running head that a hiding rule names and could not hide becomes ordinary text (lib/unhiddenheads.py says which). Runs after `merges`, which can
    take the book's other H1 away."""
    missed = rulemisses.missed(log['deferred'])
    if not missed or not unhiddenheads.is_scan(PL.pages, str(pdf.docinfo.get('/Producer', ''))):
        return
    reindex()
    new = _types_to_come()
    levels, _was = _outline_levels(new)
    level = dict(levels)
    named = set(wo.get('headings_kept') or []) | {row.get(k) for row in wo.get('join') or [] for k in ('obj', 'into')}
    lines = []
    for el, _parent in all_elems():
        runs = desc_runs(el, eff_pg.get(el.objgen)) if level.get(el.objgen) else []
        if len({page for page, _stream, _mcid in runs}) == 1:
            decided = f'{el.objgen[0]} {el.objgen[1]}' in named or el.objgen in new or not KEPT_RUNS.isdisjoint(runs)
            lines.append(_heading_line(el, runs, level[el.objgen], decided))
    rules = (wo.get('artifacts') or {}).get('text_rules') or []
    for line, number in unhiddenheads.find(
        lines, rules, missed, lambda asked: unhiddenheads.likely(asked, PL.pages), levels
    ):
        _make_text(pdf.get_object(line.tag), line.level, how='running_head', rule=number)
        ok('heading: a running head that its rule could not hide made ordinary text')


def _join_piece(name: str, new: dict[tuple[int, int], str], usual: float) -> joinheads.Piece | None:
    try:
        el = obj(name)
    except Exception:
        return None
    parent = parent_of.get(el.objgen)
    if parent is None:
        return None
    pages_ = frozenset(p for p, _stream, _mcid in desc_runs(el, eff_pg.get(el.objgen)))
    box = box_of(el, next(iter(pages_))) if len(pages_) == 1 else None
    at = next(i for i, k in enumerate(kids(parent)) if same(k, el))
    lang = str(el['/Lang']) if '/Lang' in el else None
    return joinheads.Piece(
        el.objgen,
        parent.objgen,
        at,
        pages_,
        _type_in_the_end(el, new),
        box,
        lang,
        _why_held(el),
        elem_gaptext(el),
        _in_cells(el),
        _level_is_given(el, name, new),
        joinheads.look(elem_chars(el), usual),
    )


def _level_is_given(el: pikepdf.Dictionary, name: str, new: dict[tuple[int, int], str]) -> bool:
    """Whether the work order says the level of this heading: a new one by its tag or its style, or that the one it has is right."""
    level = new.get(el.objgen) or (wo.get('rolemap') or {}).get(S(el))
    return level in HEADING_LEVEL or name in (wo.get('headings_kept') or [])


def _in_cells(el: pikepdf.Dictionary) -> bool:
    """Whether a table or a list holds this tag, at any depth."""
    above = parent_of.get(el.objgen)
    while above is not None and is_elem(above):
        if mapped(S(above)) in joinheads.CELLS:
            return True
        above = parent_of.get(above.objgen)
    return False


def _says_nothing(parent: tuple[int, int], i: int) -> bool:
    """Whether a screen reader has nothing to say at this place among a tag's children."""
    k = kids(pdf.get_object(parent))[i]
    return (
        is_elem(k)
        and not desc_runs(k, eff_pg.get(k.objgen))
        and not _holds_link(k)
        and not any(x in k for x in ('/ActualText', '/Alt'))
    )


def bookmarks_follow(survivor: dict[tuple[int, int], tuple[int, int]]) -> None:
    """A bookmark that points at a tag which became part of another one (/SE) points at that one. survivor: {the folded tag: the one that took it}."""
    outline = pdf.Root.get('/Outlines')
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
            item['/SE'] = pdf.get_object(survivor[tag.objgen])
            ok('bookmark: points at the heading that its line was joined to')


def op_join(spec: list[dict]) -> None:
    """A chapter's label and subtitle become part of its title (lib/joinheads.py says which can)."""
    reindex()
    new = _types_to_come()
    named = {x for row in spec for x in (row.get('obj'), row.get('into')) if isinstance(x, str)}
    usual = _usual_size()
    pieces = {name: piece for name in named if (piece := _join_piece(name, new, usual))}
    levels, was = _outline_levels(new)
    joins, refused = joinheads.plan(spec, pieces, _says_nothing, levels, was)
    gone = {tag for join in joins for tag in (*join.before, *join.after)}
    for row, why in refused:
        reject(f'join {row.get("obj")} into {row.get("into")}', why)
        line = pieces.get(row.get('obj'))
        if (
            line
            and line.tag not in gone
            and line.tag in was
            and line.kind not in HEADING_LEVEL
            and joinheads.strands(line.tag, levels, was, gone)
        ):
            _keep_its_level(line, was)
    decided = set(wo.get('headings_kept') or []) | {
        name for name, piece in pieces.items() if new.get(piece.tag) in HEADING_LEVEL
    }
    for name, title in joinheads.second_titles(refused, pieces, levels, was, gone, decided):
        _make_text(pdf.get_object(pieces[name].tag), 1, how='title', into=excerpt(pieces[title].text))
        ok('heading: a part of the title that could not be joined to it made ordinary text')
    for join in joins:
        head = pdf.get_object(join.into)
        words = {tag: elem_gaptext(pdf.get_object(tag)) for tag in (*join.before, join.into, *join.after)}
        for tag in (*join.before[1:], join.into, *join.after):
            JOIN_STARTS.add(desc_runs(pdf.get_object(tag), eff_pg.get(tag))[0])
        for tag, first in [(t, True) for t in reversed(join.before)] + [(t, False) for t in join.after]:
            fold(pdf.get_object(tag), head, first)
            JOINED.add(tag)
            log.setdefault('joined', []).append(
                {
                    'page': eff_pg.get(join.into),
                    'text': words[tag],
                    'into': words[join.into],
                    'reads': elem_gaptext(head),
                }
            )
            ok('heading: a label or subtitle joined to its title')
    if joins:
        bookmarks_follow({tag: join.into for join in joins for tag in (*join.before, *join.after)})


HIDDEN_GONE = set()  # 137b: tags the artifacts step took out of the tree because all their text became page furniture


def superseded(what, o):
    """True (and counted as done) when o left the tree because the artifacts step hid its text as page furniture: a later
    decision on it (a retype of a running head the auto-tagger made a heading) is moot, never a rejection."""
    if o.objgen in JOINED:
        ok(f'{what}: not needed, its text is part of the heading it was joined to')
        return True
    if o.objgen not in HIDDEN_GONE:
        return False
    ok(f'{what}: not needed, its text is hidden as page furniture')
    return True


@guarded('set')
def set_attr(item, key, value):
    o = obj(item['obj'])
    if o.objgen not in parent_of:
        if not superseded('retype' if key == '/S' else f'set {key.lstrip("/")}', o):
            reject(f'{key} {item["obj"]}', 'not in the structure tree')
        return False
    o[key] = value
    return True


def GT(cs):
    return gaptext.gap_text(cs, lambda pg: PL.pages[pg - 1].chars)


def elem_chars(el, depth=0):
    """The element's characters, in content order (its own marked content, then its children's)."""
    if depth > 30:
        return []
    pg = eff_pg.get(el.objgen)
    out = []
    for k in kids(el):
        if is_elem(k):
            out += elem_chars(k, depth + 1)
            continue
        r = run_of(k, pg)  # #166: page and form runs, each from its own stream; marked content with no
        if r and r[0]:
            out += RI.chars_at(*r)  #   page in the tag tree can't be found: no characters
    return out


def elem_gaptext(el):
    return GT(elem_chars(el))


HYPH_ANY = hyphens.HYPH_ANY
spoken_matches_print = hyphens.spoken_matches_print  # sponsor rule 1, one copy for apply.py and verify.py (#176)
# #180 (Executor: spoken text on a whole heading hides the language of words inside it): the work order's spoken text goes
# on the words that differ from the print (lib/spokenwords), not on the whole element, so the element's other words keep
# their own text and the language step can tag them. Phase 1 (op_actual_text) decides per item: "not needed" (the
# characters already read as the spoken text), "narrowed" (each group planned in phase 2, op_spoken_words, and written in
# fix_language_parts' late pass as a Span with its own spoken text), or "whole" (today's spoken text on the element, with
# the reason). Every refusal of a narrowed item, at any stage and for any reason, falls back to "whole" and takes back
# what was placed under the element (spoken_whole; review 02 H1, H2), so nothing heard gets worse than today.
SPOKEN = log['spoken_text'] = {
    'items': [],
    'written': [],
    'narrowed': 0,
    'not_needed': 0,
    'whole': collections.Counter(),
    'groups': 0,
    'case_a': 0,
    'case_b': 0,
    'planned': 0,
    'language_refused': 0,
}
_SP_PENDING = {}  # element objgen -> {'el', 'spoken', 'item', 'hids'}: narrowed items not yet written or fallen back
_SP_EL = {}  # item obj -> its element (the runs verify finds it by)
SPOKEN_OF = {}  # element objgen -> the accepted spoken text (bookmark titles, review 02 L4: all three outcomes)
SP_WHY = {
    'link': 'the words sit inside a link',
    'picture': 'it holds a picture or a link description',
    'pages': 'its words run across pages',
    'ocr': 'its page text was rewritten from OCR',
    'untagged': 'part of it is not tagged',
    'rotated': 'its text is rotated or vertical',
    'separate': 'the text could not be separated',
    'match': 'the spoken text could not be matched to the words',
    'look': 'the page would look different',
    'read': 'the page would read differently',
    'other': 'the words could not be changed safely',
}
SP_ROLE = {
    'H': 'heading',
    'P': 'paragraph',
    'TOCI': 'contents entry',
    'TOC': 'contents',
    'LI': 'list item',
    'Lbl': 'label',
    'TD': 'table cell',
    'TH': 'table cell',
    'Caption': 'caption',
    'Span': 'text',
}


def sp_role(o):
    """The element's role in plain words, through the file's role map as it stands now (the work order's rolemap changes it)."""
    rm = st.get('/RoleMap') or {}
    t, seen = S(o), set()
    while ('/' + t) in rm and t not in seen and not re.fullmatch(r'H\d?|P|TOCI?|LI|Lbl|TD|TH|Caption|Span', t):
        seen.add(t)
        t = str(rm['/' + t]).lstrip('/')
    return 'heading' if re.fullmatch(r'H\d?', t) else SP_ROLE.get(t, 'element')


def _sp_why(why):
    """A refusal reason as review.md and the review page show it (plain words)."""
    w = str(why or '')
    for k, v in (('look different', 'look'), ('read differently', 'read'), ('link', 'link'), ('Link', 'link')):
        if k in w:
            return SP_WHY[v]
    return w if w in SP_WHY.values() else SP_WHY['separate'] if w else SP_WHY['other']


def spoken_phase1(o, spoken, cs):
    """('whole', why) | ('not_needed', None) | ('narrow', None) for the element o with the accepted spoken text: the checks
    that don't depend on the language step (review 02 M2: a picture or anything with its own alt text inside keeps the
    whole spoken text, so nothing heard changes; P1, Patrick: text under a link keeps it too, on this branch)."""
    if spoken_link_whole(o):
        return 'whole', SP_WHY['link']
    stack = [k for k in kids(o) if is_elem(k)]
    while stack:
        e = stack.pop()
        blank_at = (
            '/ActualText' in e and str(e.ActualText).replace('\xad', '').strip() == ''
        )  # a publisher's line-break or soft-hyphen Span
        if mapped(S(e)) in ('Figure', 'Formula') or '/Alt' in e or ('/ActualText' in e and not blank_at):
            return 'whole', SP_WHY['picture']
        stack += [k for k in kids(e) if is_elem(k)]
    runs = desc_runs(o, eff_pg.get(o.objgen))
    if not runs:
        return 'whole', SP_WHY['untagged']
    if len({p_ for p_, _sk, _m in runs}) != 1:
        return 'whole', SP_WHY['pages']
    pno = runs[0][0]
    if pno in rewritten_pages() or any((p_, m) in CORR_RUNS for p_, _sk, m in runs):
        return 'whole', SP_WHY['ocr']  # #215
    if any(c.get('mcid') is None for c in cs):
        return 'whole', SP_WHY['untagged']
    if any(c.get('upright') is False for c in cs):
        return 'whole', SP_WHY['rotated']
    fs = set()
    for _p, sk, m in runs:
        o_, f_, why = run_at(pno, m, len(run_chars(pno, m)))
        if o_ is None or why:
            return 'whole', SP_WHY['separate']
        fs.add(stream_key(f_))
    if len(fs) != 1:
        return 'whole', SP_WHY['separate']
    an = spokenwords.analyse(cs, spoken, lambda pg: PL.pages[pg - 1].chars)
    if an is None:
        return 'whole', SP_WHY['match']
    if not an['differ'] and not an['missing']:
        return 'not_needed', None
    return 'narrow', None


def spoken_link_whole(o):
    """Step 6 (review 04 §5.2; Patrick, 2026-12-01): the links that keep an element's whole spoken text. A Link inside it
    that holds its words is narrowed like any other text (the Span goes inside the Link, its annotation stays there). It
    stays whole when it sits under a Link, holds a link's annotation directly, or holds a Link with no words of its own
    (an empty link: today's spoken text hides it, and narrowing would let a reader announce it)."""
    n = parent_of.get(o.objgen)
    for _ in range(200):
        if n is None or not is_elem(n):
            break
        if mapped(S(n)) == 'Link':
            return True
        n = parent_of.get(n.objgen)
    if any(is_objr(k) for k in kids(o)):
        return True
    stack = [k for k in kids(o) if is_elem(k)]
    while stack:
        e = stack.pop()
        if mapped(S(e)) == 'Link' and not desc_runs(e, eff_pg.get(e.objgen)):
            return True
        stack += [k for k in kids(e) if is_elem(k)]
    return False


def spoken_owner_moved(P):
    """The pre-late-pass check: a planned group whose runs no longer sit under the element it was planned in (a section
    move, figure order), or an element that now sits in or holds a link that keeps it whole."""
    el = P['el']
    if el.objgen not in parent_of:
        return SP_WHY['other']
    if spoken_link_whole(el):
        return SP_WHY['link']
    for h in P['hids']:
        ph = _HY_BY.get(h)
        if ph is None:
            continue
        for m, _a, _b, _w in ph['segs']:
            e_ = elem_of(ph['page'], m)
            if e_ is None or not (same(e_, ph['owner']) or same(parent_of.get(e_.objgen), ph['owner'])):
                return SP_WHY['other']
    return None


def elem_run_chars(el, depth=0):
    """[(page, MCID, its characters)] of the element's runs, in content order (elem_chars, run by run)."""
    if depth > 30:
        return []
    pg = eff_pg.get(el.objgen)
    out = []
    for k in kids(el):
        if is_elem(k):
            out += elem_run_chars(k, depth + 1)
            continue
        r = run_of(k, pg)
        if r and r[0]:
            out.append((r[0], r[2], RI.chars_at(*r)))
    return out


def _fold_spoken(t):
    """Text as rule 1 compares it: ligatures as their letters (NFKC); case, white space and hyphens left out."""
    return re.sub(r'[\s\-\u00ad\u2010\u2011]+', '', unicodedata.normalize('NFKC', str(t or ''))).casefold()


def corrected_spoken(o, spoken):
    """#215: an element's accepted spoken text (rule 1: the printed words, differing only in spacing, letter case and
    line-end hyphens) over words a person's correction changed (CORR_RUNS). -> (the spoken text with each changed run's
    words put in place of the OCR's, or None, why). Each changed run's characters are found in the spoken text by
    lining up their letters (case, spaces and hyphens aside); its words replace them, in capitals where the spoken text
    had capitals for lower-case print. Unchanged: (spoken, None)."""
    runs = elem_run_chars(o)
    if not any((p_, m) in CORR_RUNS for p_, m, _cs in runs):
        return spoken, None
    P, owner_ = [], []  # the printed letters (spaces and hyphens aside) and the run of each
    for k, (p_, m, cs) in enumerate(runs):
        for c in cs:
            for ch in unicodedata.normalize('NFKC', c['text']):  # rule 1 reads a ligature as its letters
                if not re.fullmatch(r'[\s\-\u00ad\u2010\u2011]', ch):
                    P.append(ch.casefold())
                    owner_.append(k)
    S_ = [(j, ch) for j, ch in enumerate(spoken) if not re.fullmatch(r'[\s\-\u00ad\u2010\u2011]', ch)]
    sm = difflib.SequenceMatcher(
        None, P, [unicodedata.normalize('NFKC', ch).casefold() for _j, ch in S_], autojunk=False
    )
    pos = {}  # printed letter index -> spoken letter index, where they agree
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for d in range(i2 - i1):
                pos[i1 + d] = j1 + d
    subs = []
    for k, (p_, m, cs) in enumerate(runs):
        if (p_, m) not in CORR_RUNS:
            continue
        idx = [i for i, w in enumerate(owner_) if w == k]
        new = ' '.join(run_text_now(p_, m, ''.join(c['text'] for c in cs)).split())
        if not idx:
            return None, 'the corrected words could not be found in the spoken text'
        if idx != list(range(idx[0], idx[-1] + 1)) or idx[0] not in pos or idx[-1] not in pos:
            return None, 'the corrected words could not be found in the spoken text'
        a, b = S_[pos[idx[0]]][0], S_[pos[idx[-1]]][0] + 1
        was = spoken[a:b]
        printed = ''.join(c['text'] for c in cs).strip()
        if unicodedata.normalize('NFKC', was) == was:
            new = unicodedata.normalize('NFKC', new)  # spelled-out ligatures stay so
        if was.isupper() and not printed.isupper():
            new = new.upper()
        subs.append((a, b, new))
    out = spoken
    for a, b, new in sorted(subs, reverse=True):
        out = out[:a] + new + out[b:]
    words_now = ''.join(run_text_now(p_, m, ''.join(c['text'] for c in cs)) for p_, m, cs in runs)
    if _fold_spoken(out) != _fold_spoken(words_now):
        return None, 'the spoken text could not be matched to the corrected words'
    return out, None


def op_actual_text(spec):
    res = log.setdefault('actual_text_checked', {'accepted_different': [], 'rejected': []})
    for it in spec:
        try:
            o = obj(it['obj'])
        except Exception:
            reject(f'actual_text {it.get("obj")}', 'not an object in the file')
            continue
        cs = elem_chars(o) if o.objgen in parent_of else []
        printed = ''.join(c['text'] for c in cs)
        spoken = str(it.get('text', ''))
        shown = GT(cs)  # for people: a space where the print breaks onto a new line
        page = eff_pg.get(o.objgen)
        if not cs:
            if (
                S(o) == 'Figure' and page and glyph_in_text_figure(o, page)
            ):  # #125 (H1/M3): person-entered ActualText on a glyph-in-text Figure
                if glyphtext.is_person_decision(SIGNED, it):
                    set_attr(it, '/ActualText', pikepdf.String(spoken))
                    ok('figure: ActualText (glyph in text)')
                    SPOKEN_OF[o.objgen] = spoken
                    continue
                reject(
                    f'actual_text {it["obj"]}',
                    'ActualText on a tiny glyph image requires a person in review (sponsor rule 1)',
                )
                res['rejected'].append({'obj': it['obj'], 'page': page, 'printed': '', 'spoken': spoken})
                continue
            reject(
                f'actual_text {it["obj"]}', 'no printed text found under this element to compare with (sponsor rule 1)'
            )
            res['rejected'].append({'obj': it['obj'], 'page': page, 'printed': '', 'spoken': spoken})
            continue
        if not spoken_matches_print(spoken, cs):
            reject(
                f'actual_text {it["obj"]}',
                f'the spoken text adds or changes words or punctuation (sponsor rule 1): the text '
                f'in the PDF reads "{excerpt(shown)}", the spoken text "{spoken}"',
            )
            res['rejected'].append({'obj': it['obj'], 'page': page, 'printed': shown, 'raw': printed, 'spoken': spoken})
            continue
        if CORR_RUNS:  # #215: the words beneath were corrected by a person
            fixed, why_ = corrected_spoken(o, spoken)
            if fixed is None:
                item = {
                    'obj': it['obj'],
                    'page': page,
                    'role': sp_role(o),
                    'printed': shown,
                    'spoken': spoken,
                    'outcome': 'removed',
                    'why': f'a person corrected its words, and {why_}',
                }
                SPOKEN['items'].append(item)
                SPOKEN['removed'] = SPOKEN.get('removed', 0) + 1
                ok('heading: spoken text left out (its words were corrected by a person)')
                continue
            if fixed != spoken:
                res.setdefault('corrected', []).append({'obj': it['obj'], 'page': page, 'spoken': spoken, 'now': fixed})
                spoken = fixed
                ok("heading: spoken text carries a person's correction")
        SPOKEN_OF[o.objgen] = spoken
        _SP_EL[it['obj']] = o
        how, why = spoken_phase1(o, spoken, cs)
        item = {
            'obj': it['obj'],
            'page': page,
            'role': sp_role(o),
            'printed': shown,
            'spoken': spoken,
            'outcome': how if how != 'narrow' else 'narrowed',
        }
        if how == 'whole':
            set_attr(it, '/ActualText', pikepdf.String(spoken))
            ok('heading: ActualText')
            item['why'] = why
            SPOKEN['whole'][why] += 1
        elif how == 'not_needed':
            SPOKEN['not_needed'] += 1
            ok('heading: spoken text not needed')
        else:
            _SP_PENDING[o.objgen] = {'el': o, 'spoken': spoken, 'item': item, 'hids': []}
        SPOKEN['items'].append(item)
        if norm_ws(spoken) != norm_ws(printed):
            res['accepted_different'].append(
                {'obj': it['obj'], 'page': page, 'printed': shown, 'raw': printed, 'spoken': spoken}
            )


def _own_captions(group: pikepdf.Dictionary) -> set[tuple[int, int]]:
    return {k.objgen for k in kids(group) if is_elem(k) and mapped(S(k)) == 'Caption'}


def _captions_that_stay(tag: pikepdf.Dictionary, apart: set[tuple[int, int]], depth: int = 0) -> set[tuple[int, int]]:
    """The captions of a list that can't be taken apart, and of the lists and tables inside it, except those taken apart by their own name."""
    if depth > 40 or tag.objgen in apart:
        return set()
    out = _own_captions(tag) if mapped(S(tag)) in ('L', 'Table') else set()
    for k in kids(tag):
        if is_elem(k):
            out |= _captions_that_stay(k, apart, depth + 1)
    return out


def captions_of_flattened() -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """(the captions whose table or list this order takes apart, those that would have gone with a list that can't be): the first get their tag
    where they stand, the second stay captions."""
    spec = wo.get('flatten') or []
    refused = flatten_refusals(spec) if spec else {}
    groups = {}
    for it in spec:
        try:
            group = obj(it['obj'])
        except Exception:
            continue  # op_flatten reports it
        if mapped(S(group)) in ('L', 'Table'):
            groups[group.objgen] = group
    apart = groups.keys() - refused.keys()
    goes = {c for g in apart for c in _own_captions(groups[g])}
    stays = {c for g in groups.keys() & refused.keys() for c in _captions_that_stay(groups[g], apart)}
    return goes, stays


def op_retype(spec):
    caption_goes, caption_stays = captions_of_flattened()
    for it in spec:
        if caption_stays and obj(it['obj']).objgen in caption_stays:
            reject(f'retype {it["obj"]}', CAPTION_KEPT)
            continue
        if IN_TABLE and obj(it['obj']).objgen in IN_TABLE:
            reject(f'retype {it["obj"]}', 'its text is now in a table a person approved')
            continue  # #227
        if it['type'] not in STD_HEADINGS | {'Figure'}:
            reject(f'retype {it["obj"]}', 'type not allowed')
            continue
        if NOT_JOINED and it['type'] not in HEADING_LEVEL and obj(it['obj']).objgen in NOT_JOINED:
            reject(f'retype {it["obj"]}', joinheads.SKIPS)
            continue
        if KEPT_AS_TEXT and obj(it['obj']).objgen in KEPT_AS_TEXT:
            ok('retype: not needed, a number a person kept readable is read as text')
            continue
        if set_attr(it, '/S', pikepdf.Name('/' + it['type'])):  # 137b: counted only when written
            TYPE_GIVEN[obj(it['obj']).objgen] = it['type']
            ok(f'retype → {it["type"]}')
    back = settle_tables('retype', caption_goes)
    kept_caption('retype', back)
    for _e, _why, t in back:
        log['applied'][f'retype → {t}'] -= 1  # set back to a caption, so not one that was written
    log['applied'] += collections.Counter()  # no line with a 0
    drop_figure_speech()


SPLIT_HEADS = {}  # F4a: paragraph's objgen -> the heading tag that was separated from it (separate())


def group_lines():
    """The tags a person made headings, many in one step. A choice names a heading in the same paragraph as its text by its paragraph: the heading is a new
    tag, and the paragraph isn't one of them, before the two are separated or after."""
    joined = {r['obj'] for g in wo.get('heading_groups') or [] for r in g['lines'] if r.get('cut')}
    return {obj(o).objgen for o in headgroups.retypes(wo) if o not in joined} | {h.objgen for h in SPLIT_HEADS.values()}


def _same_line(r):
    o = obj(r['obj'])
    cs = [c for c in elem_chars(o) if c['text'].strip() and c['pg'] == r['page']]
    t = elem_gaptext(o)
    return bool(cs) and headgroups.alike({'text': t, **headgroups.spot(t, cs, PL.pages[r['page'] - 1])}, r)


HG_OTHER = {
    r['obj']
    for g in wo.get('heading_groups') or []
    for r in g['lines']
    if not r.get('cut') and obj(r['obj']).objgen in parent_of and not _same_line(r)
}  # read before any step changes the text
HEAD_KIDS = listrule.INLINE - {'Annot', 'BibEntry'} | {
    'Lbl',
    'NonStruct',
}  # tags that may go into a heading with its words


def separate(o, r, level):
    """F4a: a heading and its text are one paragraph o. The heading's own parts of it (its first runs, and the tags among them, whole) go into a new heading tag
    directly before it; the paragraph keeps its number, its attributes and the rest. Returns why not, before anything is written, or None. Everything is
    looked at as it is now: the steps before may have joined, hidden or corrected something. The words are compared as they are printed, so a
    correction of a misread letter doesn't end the choice."""
    if mapped(S(o)) != 'P':
        return headgroups.RETAGGED
    par = parent_of[o.objgen]
    n = par
    while n is not None and n.objgen in parent_of:
        if w := headgroups.PLACES.get(mapped(S(n))):
            return headgroups.INSIDE_NOW.format(w)
        n = parent_of.get(n.objgen)
    if not is_container(par) and mapped(S(par)) not in BLOCK_PARENTS:
        return headgroups.INSIDE_NOW.format('another tag')
    n = o
    while n is not None and n.objgen in parent_of:
        if n.objgen in _SP_PENDING or any(k in n for k in ('/ActualText', '/Alt', '/E')):
            return headgroups.SPOKEN
        n = parent_of.get(n.objgen)
    ks, epg = kids(o), eff_pg.get(o.objgen)

    def printed(k):
        x = None if is_elem(k) else run_of(k, epg)
        return [
            c for c in (elem_chars(k) if is_elem(k) else RI.chars_at(*x) if x and x[0] else []) if c['text'].strip()
        ]

    parts = [printed(k) for k in ks]
    at = headgroups.cut_at(parts, r['text'])
    if at is None:
        return headgroups.MOVED_ON
    head = [c for p in parts[:at] for c in p]
    if head[0]['pg'] != r['page'] or not headgroups.alike(
        {'text': r['text'], **headgroups.spot(r['text'], head, PL.pages[r['page'] - 1])}, r
    ):
        return headgroups.MOVED_ON
    mine, stack = ks[:at], [k for k in ks[:at] if is_elem(k)]
    while stack:
        e = stack.pop()
        if mapped(S(e)) not in HEAD_KIDS:
            return headgroups.NOT_SAFE
        stack += [k for k in kids(e) if is_elem(k)]
    if why := stm_refusal(mine):
        return why
    lang = o.get('/Lang')
    h = new_elem(level, par, mine, epg, **({'Lang': lang} if lang is not None else {}))
    at_ = next(i for i, k in enumerate(kids(par)) if same(k, o))
    set_kids(o, ks[at:])
    lk = kids(par)
    set_kids(par, lk[:at_] + [h] + lk[at_:])
    for k in mine:
        if is_elem(k):
            tree_set(k, '/P', h)
    TYPE_GIVEN[h.objgen] = level
    point_at(h, mine, epg)
    SPLIT_HEADS[o.objgen] = h
    _index_add(h, par)  # the others of the same choice read the index; the walk comes at the end
    return None


def op_heading_groups(spec):
    """#227 (283): lines that a person made headings, many in one step (lib/headgroups.py). Only the type of each tag changes. One that is no longer
    there, that is part of a table by now, or whose words or place are not those the person saw is left as it is and listed. A heading in the same
    paragraph as its text (`cut`) gets a tag of its own first (separate())."""
    res = log['heading_groups'] = {'done': [], 'left': []}
    for it in spec:
        did, was = [], {}
        for r in it['lines']:
            said = {k: r[k] for k in ('obj', 'page', 'text', 'by', 'on', 'cut') if r.get(k) is not None}
            o = obj(r['obj'])
            why = (
                headgroups.IN_TABLE
                if o.objgen in IN_TABLE
                else headgroups.GONE
                if o.objgen not in parent_of
                else headgroups.OTHER
                if r['obj'] in HG_OTHER
                else separate(o, r, it['level'])
                if r.get('cut')
                else None
            )
            if why:
                reject(f'heading_groups {r["obj"]}', why)
                res['left'].append({**said, 'why': why})
                continue
            if r.get('cut'):
                did.append(said)
                ok('heading: a line that a person made a heading, separated from its text')
                continue
            w = mapped(S(o))
            give_type(o, it['level'])
            did.append({**said, **({'was': w} if w in HEADING_TYPES else {})})
            ok('heading: a line that a person made a heading')
        if did:
            res['done'].append(
                {'id': it['id'], 'level': it['level'], 'lines': did, 'kept_as_text': len(it.get('left') or [])}
            )
    if SPLIT_HEADS:
        reindex()


# 212b L3: an auto-tagger makes most headings H1, and the AI moves each to its level: one it missed stays a second title. When the
# same page holds headings with the same tag, font and size that all took one level, the missed one takes it too. A heading the AI or
# a person decided is never changed: one they named, one whose style they set, or one whose change a person turned down.
H1_WAS = {e.objgen: S(e) for e, _ in all_elems() if mapped(S(e)) == 'H1'} if ROLE == 'intake' else {}
H1_SIZE = 0.03  # a size within this share of the other's is the same size


def op_missed_h1(_spec):
    now = [e for e, _ in all_elems() if mapped(S(e)) == 'H1' and e.objgen not in RESTORED_OG]
    if len(now) < 2 or not H1_WAS:
        return
    ai = ai_order()
    if not ai:
        return  # reviewed, and what the person turned down isn't known
    gave, said = ({obj(it['obj']).objgen for it in x.get('retype') or []} for x in (wo, ai))
    gave |= group_lines()
    said |= gave
    styles = {*(wo.get('rolemap') or {}), *(ai.get('rolemap') or {})}

    def look(e):
        cs = [c for c in elem_chars(e) if c['text'].strip()]
        return cs and (
            collections.Counter(c['fontname'].split('+')[-1] for c in cs).most_common(1)[0][0],
            statistics.median(c['size'] for c in cs),
        )

    on = collections.defaultdict(list)  # the headings the work order decided, by page
    for e, _ in all_elems():
        if e.objgen in gave and e.objgen in H1_WAS:
            on[eff_pg.get(e.objgen)].append(e)
    for e in now[1:]:
        pg, was = eff_pg.get(e.objgen), H1_WAS.get(e.objgen)
        if was is None or e.objgen in said or was in styles or e.objgen in IN_TABLE or not on.get(pg):
            continue
        a = look(e)
        like = [
            o
            for o in on[pg]
            if H1_WAS[o.objgen] == was and a and (b := look(o)) and a[0] == b[0] and abs(a[1] - b[1]) <= H1_SIZE * a[1]
        ]
        lv = {S(o) if TYPE_GIVEN.get(o.objgen) == S(o) else mapped(S(o)) for o in like}
        if len(lv) != 1 or not re.fullmatch('H[2-6]', to := lv.pop()):
            continue
        give_type(e, to)
        ok('heading: second H1 given the level of the same kind of heading on its page')
        row = {
            'obj': f'{e.objgen[0]} {e.objgen[1]}',
            'page': pg,
            'text': excerpt(elem_gaptext(e)),
            'to': to,
            'like': excerpt(elem_gaptext(like[0])),
        }
        log.setdefault('missed_h1', []).append(row)
        RULE_ROWS.append({'step': 'missed_h1', 'row': row, 'el': e, 'was': 'P'})


RULE_ROWS = []  # each heading a rule added or changed, for fix_rule_headings(): its log row, its tag, and the type "Not a Heading" gives it
RESTORED_TAGS = {
    x for r_ in (PREPARED.rows if PREPARED else ()) for x in r_['tags']
}  # #227: numbered after SRC's own tags, by which pages were asked for
RESTORED_OG = {
    tuple(map(int, x.split())) for x in RESTORED_TAGS
}  # their level is the person's: no style's new level, and no rule, changes it
INPUT_TAGS = {
    e.objgen for e, _ in all_elems()
} - RESTORED_OG  # tags with an object number that stays the same from result to result

# ================================================================== 4. figures
KEPT_SCANS = keptscans.from_intake(SRC)  # review 06 H2: page scans intake kept as figures (lib/keptscans.py)
RESTORED_PAGES = {
    r_['page']: r_ for r_ in (PREPARED.rows if PREPARED else ())
}  # #227, B1.1: pages whose OCR text a person asked for (lib/prepinput.py)
UNREADABLE = keptscans.unreadable(
    SRC
)  # #227: pages whose text intake found unusable: their page scan isn't hidden on the AI's word (op_artifacts)


def page_scan_figure(o, pg):
    """The Figure's images cover PAGE_SCAN_AREA or more of the visible page: the audit's test for the figure it marks
    kept_by_picture_test (audit.py), so the guard applies to that figure only, not to another figure on the page. Images
    only, at the audit's rounding (keptscans.covers_page, review 11 L1): a Figure of a small image and page-wide text is
    not the page scan."""
    rs = {(sk, m) for p, sk, m in desc_runs(o, eff_pg.get(o.objgen)) if p == pg}  # #166: by stream
    ims = [i for i in PL.pages[pg - 1].images if (i.get('mcs'), i.get('mcid')) in rs]
    if not ims:
        return False
    return keptscans.covers_page(
        (
            min(i['x0'] for i in ims),
            min(i['top'] for i in ims),
            max(i['x1'] for i in ims),
            max(i['bottom'] for i in ims),
        ),
        PL.pages[pg - 1].vis,
    )


def glyph_in_text_figure(o, pg):
    """#125: True when Figure o on page pg draws a tiny image (<=18 pt) sitting inline with running text."""
    rs = {(sk, m) for p, sk, m in desc_runs(o, eff_pg.get(o.objgen)) if p == pg}
    ims = [i for i in PL.pages[pg - 1].images if (i.get('mcs'), i.get('mcid')) in rs]
    if not ims:
        return False
    box = [
        min(i['x0'] for i in ims),
        min(i['top'] for i in ims),
        max(i['x1'] for i in ims),
        max(i['bottom'] for i in ims),
    ]
    return glyphtext.is_glyph_in_text(box, PL.pages[pg - 1].chars)


def op_alt(spec):
    for it in spec:
        o = obj(it['obj'])
        if S(o) != 'Figure':
            reject(f'alt {it["obj"]}', 'not a Figure')
            continue
        if o.objgen in STRAY_EMPTIED and not kids(o):  # #168: it pointed only at a blank page image the tagger left out
            reject(
                f'alt {it["obj"]}', 'the figure holds nothing: its only reference pointed at no drawn content (removed)'
            )
            continue
        if KEPT_SCANS or RESTORED_PAGES:
            pg = eff_pg.get(o.objgen) or min((p for p, m in desc_mcids(o) if p), default=None)
            if (pg in KEPT_SCANS or pg in RESTORED_PAGES) and page_scan_figure(
                o, pg
            ):  # the kept page scan itself (review 08 H1: not another figure on the
                text = ''.join(c['text'] for c in PL.pages[pg - 1].chars)  # page): its alt must not copy
                kind, why = keptscans.alt_verdict(it['alt'], text)  # the page's text (rule 1)
                share, (run, _), copied, _ = keptscans.copied_runs(
                    it['alt'], text
                )  # copied: how many characters, for the report's order
                own = glyphtext.is_person_decision(
                    SIGNED, it
                )  # a person's addition or change stands; noted when it still copies as much (#227)
                who = (
                    (keptscans.persons(it) if keptscans.still_copies(it['alt'], text) else None)
                    if own
                    else keptscans.decision(it, text)
                    if SIGNED.get('reviewed_by')
                    else None
                )
                if who:  # #227: a person kept, approved or wrote this very text: a note, not one to check
                    log.setdefault('alt_quotes_page_text', []).append(
                        {
                            'obj': it['obj'],
                            'page': pg,
                            'why': why,
                            'alt': it['alt'],
                            'decision': who[0],
                            'by': who[1],
                            'session': who[2],
                            'repeats': keptscans.repeats(share, run),
                            'copied': copied,
                        }
                    )
                elif own:
                    pass
                elif (
                    kind == 'refused' and pg in RESTORED_PAGES
                ):  # B1.1-6: the person said that the picture shows more than its text, so it never goes without a
                    log.setdefault('alt_quotes_page_text', []).append(
                        {'obj': it['obj'], 'page': pg, 'why': why, 'alt': it['alt'], 'copied': copied, 'restored': True}
                    )  # description: written, and listed to shorten
                elif kind == 'refused':
                    reject(
                        f'alt {it["obj"]}',
                        f'alt text on the page scan of {PG(pg)} (Figure {it["obj"]}) refused: {why}; the figure is left without alt text for a person',
                    )
                    log.setdefault('alt_refused_copied_text', []).append(
                        {'obj': it['obj'], 'page': pg, 'why': why, 'alt': it['alt']}
                    )
                    continue
                elif kind == 'check':  # 102c: a short quoted phrase is written, and listed for a person
                    log.setdefault('alt_quotes_page_text', []).append(
                        {'obj': it['obj'], 'page': pg, 'why': why, 'alt': it['alt'], 'copied': copied}
                    )
        alt, spoken = (norm_ws(str(o.get(k, ''))) for k in ('/Alt', '/ActualText'))
        wrote = set_attr(it, '/Alt', pikepdf.String(it['alt']))
        ok('figure: alt text')
        if (
            wrote and len(spoken) > 2 and spoken == alt != norm_ws(it['alt']) and o.objgen not in SPOKEN_OF
        ):  # #227: a reader would say the old alt text, which stood in the spoken text too (one or two characters: a drawn initial or a tiny glyph image, a letter of a word)
            del o['/ActualText']
            ok('figure: old alt text taken out of its spoken text')
            log.setdefault('alt_speech', []).append(
                {
                    'obj': it['obj'],
                    'page': eff_pg.get(o.objgen) or min((p for p, m in desc_mcids(o) if p), default=None),
                    'spoken': spoken,
                }
            )


def op_move_to_document_start(spec):
    for ref in spec:
        o = obj(ref)
        if any(same(k, o) for k in kids(st)):
            set_kids(st, without(kids(st), o))
        elif o.objgen in parent_of and not same(parent_of[o.objgen], run.DOC):
            detach(o)
        elif o.objgen in parent_of and same(kids(run.DOC)[0], o):
            continue  # already first
        elif o.objgen in parent_of:
            set_kids(run.DOC, without(kids(run.DOC), o))
        else:
            reject(f'move {ref}', 'not in the structure tree')
            continue
        tree_set(o, '/P', run.DOC)
        set_kids(run.DOC, [o] + kids(run.DOC))
        ok('figure: moved into Document, first')
    reindex()


def desc_runs(n, pg=None, acc=None):
    """(page, stream, MCID) of every run under an element, its children included, page and form (#166)."""
    acc = [] if acc is None else acc
    if not isinstance(n, pikepdf.Dictionary):
        return acc
    pg = pidx[n.Pg.objgen] if '/Pg' in n else pg
    for k in kids(n):
        if is_elem(k):
            desc_runs(k, pg, acc)
            continue
        r = run_of(k, pg)
        if r is not None:
            acc.append(r)
    return acc


def desc_mcids(n, pg=None, acc=None):
    """(page, mcid) of every run under an element, its children included, page and form (#166)."""
    out = [(p_, m) for p_, _sk, m in desc_runs(n, pg)]
    if acc is not None:
        acc += out
        return acc
    return out


def box_of(el, pno):
    return box_of_all([el], pno)


def box_of_all(els, pno):
    """Bounding box (x0, top, x1, bottom) of the elements' text and images on one page, or None."""
    rs = {(sk, m) for el in els for p, sk, m in desc_runs(el, eff_pg.get(el.objgen)) if p == pno}  # #166: by stream
    ids = {id(c) for sk, m in rs for c in RI.chars_at(pno, sk, m)}
    pts = [c for c in PL.pages[pno - 1].chars if id(c) in ids] + [
        i for i in PL.pages[pno - 1].images if (i.get('mcs'), i.get('mcid')) in rs
    ]
    if not pts:
        return None
    return (
        min(p['x0'] for p in pts),
        min(p['top'] for p in pts),
        max(p['x1'] for p in pts),
        max(p['bottom'] for p in pts),
    )


CLAIMED = set()


def pick_figure(cap, cpg, figs):
    """On a page with several figures: the one figure right next to the caption (directly above or below, at most 40 pt
    away, overlapping it horizontally). None when no figure fits, when two fit about equally well, or when the caption
    sits inside a figure's area (a panel letter such as "a" or "b"): those stay with a person."""
    cb = box_of(cap, cpg)
    if cb is None:
        return None
    cand = []
    for f in figs:
        fb = box_of(f, cpg)
        if fb is None:
            continue
        if fb[0] < cb[2] and cb[0] < fb[2] and fb[1] < cb[3] and cb[1] < fb[3]:
            return None  # caption inside a figure
        if f.objgen in CLAIMED:
            continue
        overlap = min(fb[2], cb[2]) - max(fb[0], cb[0])
        if overlap <= 0.3 * min(fb[2] - fb[0], cb[2] - cb[0]):
            continue
        gap = cb[1] - fb[3] if fb[3] <= cb[1] + 3 else (fb[1] - cb[3] if fb[1] >= cb[3] - 3 else None)
        if gap is not None and gap <= 40:
            cand.append((gap, f))
    cand.sort(key=lambda x: x[0])
    if not cand or (len(cand) > 1 and cand[1][0] - cand[0][0] < 6):
        return None
    return cand[0][1]


@guarded('caption')
def tie_caption(cap, wrapper_style):
    cpg = eff_pg.get(cap.objgen) or min((p for p, m in desc_mcids(cap) if p), default=None)
    if cpg is None:
        reject(f'caption {cap.objgen}', 'caption has no content on any page')
        return
    cap.S = pikepdf.Name('/Caption')
    par = parent_of[cap.objgen]
    ks = kids(par)
    i = next(j for j, k in enumerate(ks) if same(k, cap))
    prv = ks[i - 1] if i > 0 else None
    if is_elem(prv) and wrapper_style and S(prv) == wrapper_style:
        run._kept['index'] = None
        _index_drop(cap)  # #167: the index updated, not walked again
        prv.S = pikepdf.Name('/Div')
        detach_from(par, cap)
        tree_set(cap, '/P', prv)
        set_kids(prv, kids(prv) + [cap])
        _index_add(cap, prv)
        index_fresh()
        FIGS.moved(cap)
        ok('figure: caption tied (existing wrapper → Div)')
        return
    if figure_holder_for(prv, cap, cpg):
        run._kept['index'] = None
        _index_drop(cap)
        prv.S = pikepdf.Name('/Div')
        detach_from(par, cap)
        tree_set(cap, '/P', prv)
        set_kids(prv, kids(prv) + [cap])
        _index_add(cap, prv)
        index_fresh()
        FIGS.moved(cap)
        ok('figure: caption tied (figure holder just before it → Div)')
        if len(kids(prv)) > 2:
            log.setdefault('captions_grouped', []).append(
                {'page': cpg, 'figures': len(kids(prv)) - 1, 'caption': norm_ws(elem_text(cap))}
            )
        return
    fig = FIGS.on(cpg)
    if len(fig) == 1:
        f = fig[0]
    else:
        f = pick_figure(cap, cpg, fig) if fig else None
        if f is None:
            ok('figure: caption retyped only')
            log['deferred'].append({'page': cpg, 'what': 'caption', 'why': f'{len(fig)} figures on page'})
            return
        ok('figure: caption paired by position (several figures on the page)')
        log.setdefault('captions_paired', []).append({'page': cpg, 'caption': norm_ws(elem_text(cap))})
    CLAIMED.add(f.objgen)
    fpar = parent_of[f.objgen]
    blk = fpar if not (is_container(fpar) or S(fpar) == 'Document') else f
    bpar = parent_of[blk.objgen]
    anchor = next((j for j, k in enumerate(kids(bpar)) if same(k, blk)), len(kids(bpar)))
    run._kept['index'] = None
    _index_drop(f)
    _index_drop(cap)  # #167: the index updated, not walked again
    detach_from(fpar, f)
    detach_from(par, cap)
    if is_container(par) and not kids(par):
        gp = parent_of[par.objgen]
        _index_drop(par)
        detach_from(gp, par)
    div = new_elem('Div', bpar, [f, cap], pg=cpg)
    tree_set(f, '/P', div)
    tree_set(cap, '/P', div)
    ks2 = kids(bpar)
    if same(blk, f):
        j = None
    else:
        j = next((j for j, k in enumerate(ks2) if same(k, blk)), -1)
        if j == -1:
            j = (
                min(anchor, len(ks2)) - 1
            )  # the figure sat inside the caption itself: the pair takes the caption's place
    set_kids(bpar, ks2 + [div] if j is None else ks2[: j + 1] + [div] + ks2[j + 1 :])
    _index_add(div, bpar)
    index_fresh()
    FIGS.moved(div)
    ok('figure: caption tied (figure moved out of its paragraph)')
    if not same(blk, f) and blk.objgen in parent_of:  # the paragraph that held the figure may now be empty
        if 'refs' not in REFS:
            REFS['refs'] = struct_refs()
        if provably_empty(blk, REFS['refs']):
            run._kept['index'] = None
            _index_drop(blk)
            set_kids(bpar, without(kids(bpar), blk))
            index_fresh()
            FIGS.moved(blk, gone=True)
            ok('figure: empty figure-holder paragraph removed (proven empty)')
            log.setdefault('empty_holders_removed', []).append({'page': cpg, 'tag': S(blk)})


REFS = {}


def figure_holder_for(prv, cap, cpg):
    """The element just before a caption is its figures' group when it holds nothing but Figures (no text or content of
    its own), those figures are on the caption's page, and the caption sits below them."""
    if (
        not is_elem(prv)
        or is_container(prv)
        or S(prv) in ('Document', 'Div', 'Figure')
        or mapped(S(prv)) in ('Figure', 'Table', 'L', 'TOC')
    ):
        return False
    ks = kids(prv)
    if not ks or not all(is_elem(k) and mapped(S(k)) == 'Figure' for k in ks):
        return False
    if any(k in prv for k in ('/Alt', '/ActualText')):
        return False
    if any(eff_pg.get(k.objgen) != cpg for k in ks):
        return False
    cb = box_of(cap, cpg)
    fbs = [box_of(k, cpg) for k in ks]
    if cb is None or any(b is None for b in fbs):
        return False
    return cb[1] >= max(b[3] for b in fbs) - 2


class FigureMap:
    """#167: {page: the Figures on it, in tree order}, made once per op_captions instead of a walk of every element per
    caption. A tie moves a figure (and its caption) under a new Div: moved() re-reads the pages of the Figures in that
    subtree from the kept index, and keeps the order they had (a figure moves only next to the block it sat in)."""

    def __init__(self):
        self.by, self.page = None, {}

    def build(self):
        self.by, self.page = collections.defaultdict(list), {}
        for e, _ in all_elems():
            if S(e) == 'Figure':
                self.by[eff_pg.get(e.objgen)].append(e)
                self.page[e.objgen] = eff_pg.get(e.objgen)

    def on(self, pg):
        if self.by is None:
            self.build()
        out = list(self.by.get(pg, ()))
        if run.TREE_CHECK and sorted(x.objgen for x in out) != sorted(
            e.objgen for e, _ in all_elems() if S(e) == 'Figure' and eff_pg.get(e.objgen) == pg
        ):
            _stale(
                f'the kept figure map differs from a new walk (page {pg})'
            )  # as a set: a figure moved out of its paragraph may
        return out  #   come after one still in it (sands PDF 85), and
        #   pick_figure doesn't depend on their order

    def moved(self, n, gone=False):
        if self.by is None:
            return
        stack = [n]
        while stack:
            e = stack.pop()
            if not is_elem(e):
                continue
            if S(e) == 'Figure' and e.objgen in self.page:
                old, new = self.page[e.objgen], (None if gone else eff_pg.get(e.objgen))
                if old != new or gone:
                    self.by[old] = [x for x in self.by[old] if x.objgen != e.objgen]
                    if not gone:
                        self.by[new].append(e)
                        self.page[e.objgen] = new
                    else:
                        self.page.pop(e.objgen, None)
            stack += [k for k in kids(e) if is_elem(k)]


FIGS = FigureMap()


def detach_from(par, el):
    set_kids(par, without(kids(par), el))


def has_its_group(el: pikepdf.Dictionary) -> bool:
    """Whether a tag is the caption of a table or list that stays: no decision about its style takes it out (those taken apart are gone by now)."""
    group = parent_of.get(el.objgen)
    return is_elem(group) and mapped(S(group)) in ('L', 'Table') and mapped(S(el)) == 'Caption'


def op_captions(spec):
    reindex()
    FIGS.build()
    for cap in [e for e, _ in all_elems() if S(e) == spec['style'] and not has_its_group(e)]:
        tie_caption(cap, spec.get('wrapper_style'))
    kept_caption('caption', settle_tables('captions'))


# ================================================================== 5. lists, contents, notes
@guarded('list')
def build_list(first, rule):
    par = parent_of[first.objgen]
    ks = kids(par)
    i = next(j for j, k in enumerate(ks) if same(k, first))
    run = []
    for k in ks[i:]:
        if is_elem(k) and S(k).startswith(rule['item_prefix']):
            run.append(k)
            if S(k) == rule.get('last_style'):
                break
        else:
            break
    texts = [elem_text(k).strip() for k in run]
    if rule.get('numbering') == 'Decimal' and not all(re.match(r'^\d+\.', t) for t in texts):
        reject('list', 'items do not all start with a number')
        return
    L = new_elem(
        'L',
        par,
        [],
        pg=eff_pg.get(first.objgen),
        A=pikepdf.Dictionary(O=pikepdf.Name('/List'), ListNumbering=pikepdf.Name('/' + rule.get('numbering', 'None'))),
    )
    items = []
    for k in run:
        li = new_elem('LI', L, [k])
        tree_set(k, '/P', li)
        k.S = pikepdf.Name('/LBody')
        items.append(li)
    set_kids(L, items)
    set_kids(par, ks[:i] + [L] + ks[i + len(run) :])
    ok('list: built')


def op_lists(spec):
    for rule in spec:
        reindex()
        for el in [e for e, _ in all_elems() if S(e) == rule['first_style'] and not has_its_group(e)]:
            build_list(el, rule)
    kept_caption('list', settle_tables('lists'))


def toc_range_fits(spec: dict) -> bool:
    """Whether the `toc` decision names no page range, or one of this book."""
    if 'pages' not in spec:
        return True
    pr = spec['pages']
    return (
        isinstance(pr, list)
        and len(pr) == 2
        and all(isinstance(p, int) and not isinstance(p, bool) for p in pr)
        and 1 <= pr[0] <= pr[1] <= len(pages)
    )


def is_toc_entry(el: pikepdf.Dictionary, style: str, spec: dict) -> bool:
    """Whether the `toc` decision chooses a tag with this style as a contents entry. The page range must fit (toc_range_fits)."""
    prefix = spec.get('item_prefix')
    if not (style in (spec.get('item_styles') or []) or (prefix and style.startswith(prefix))) or has_its_group(el):
        return False
    if not spec.get('pages'):
        return True
    on = pp(el)
    return bool(on) and spec['pages'][0] <= min(on) and max(on) <= spec['pages'][1]


TOC_MADE = set()  # the contents lists op_toc makes: fix_contents() may write these again, never another tool's


@guarded('toc')
def op_toc(spec):
    """Contents entries → TOC/TOCI. Entries are chosen by style (item_styles list, or item_prefix) and optionally limited
    to a page range; each run of consecutive sibling entries becomes one TOC (a contents page split over two pages, or
    interrupted by its heading, gives two). Refused whole, before any tag changes, when it would reach the book's own text
    (#227: `P` with no page range made a book's paragraphs contents entries): a bad page range, a standard tag with no
    page range, or entries on more pages than a contents has."""
    pr = spec.get('pages')
    if not toc_range_fits(spec):
        reject('toc', 'bad page range')
        return
    reindex()
    styles = set(spec.get('item_styles') or [])
    entries = [e for e, _ in all_elems() if is_toc_entry(e, S(e), spec)]
    if not pr and (styles & STANDARD_TYPES or any(S(e) in STANDARD_TYPES for e in entries)):
        reject('toc', 'standard tag style requires a page range')
        return
    if not entries:
        reject('toc', 'no entries with those styles on those pages')
        return
    on = {
        p for e in entries for p in pp(e)
    }  # the longest real contents measured: 9 pages, 85 entries, always with a range
    if len(on) > 25 or (len(pages) >= 20 and len(on) > max(10, len(pages) // 4)) or (not pr and len(entries) > 200):
        reject('toc', f'{len(entries)} entries on {len(on)} pages: more than a table of contents')
        return
    entries = toc_items(entries)
    chosen = {e.objgen for e in entries}
    done = set()
    built = 0
    for first in entries:
        if first.objgen in done or first.objgen not in parent_of:
            continue
        par = parent_of[first.objgen]
        ks = kids(par)
        i = next(j for j, k in enumerate(ks) if same(k, first))
        in_list = mapped(S(par)) == 'L'
        run = []
        for k in ks[i:]:
            if is_elem(k) and (k.objgen in chosen or in_list and all_entries(k, chosen)):
                run.append(k)
            else:
                break
        items = [k for k in run if k.objgen in chosen]
        done |= {k.objgen for k in items}
        if in_list:  # a list can't hold contents entries, nor an entry a list item's body
            why = toc_from_list(par, run, items)
            if why:
                reject(f'toc {first.objgen[0]} {first.objgen[1]}', why, one_tag=True)
                continue
        else:
            toc = new_elem('TOC', par, [], pg=eff_pg.get(first.objgen))
            TOC_MADE.add(toc.objgen)
            for k in run:
                as_entry(k)
                tree_set(k, '/P', toc)
            set_kids(toc, run)
            set_kids(par, ks[:i] + [toc] + ks[i + len(run) :])
        reindex()
        built += 1
        ok('contents: TOC entries', len(items))
    drop_continued()
    ok('contents: TOC built', built)
    kept_caption('toc', settle_tables('toc'))


# #227: the AI may name a list's items as the contents entries. A list may hold only items, lists and a caption, an item's body
# stands only in an item, and an entry only in a contents list (veraPDF 7.2-17 to 7.2-20, 7.2-26 to 7.2-28), so the
# contents list takes the list's place, whole or around the items that become entries, and each item's body is opened.
TOC_LISTS = set()  # of TOC_MADE, those that took a list's place
TOC_ITEMS = (
    set()
)  # the list items that became entries: op_toc_finalize() leaves an inner contents list beside the Reference
TOC_IDS = set()  # the IDs of the lists that are none any more: no list can say it goes on from one


def toc_items(entries):
    """The entries, with a list item for its own label or body, and a list's items for the list. In the same order, each once.
    The one paragraph of an item that is an entry itself is no entry inside it."""
    out, seen, inside = [], set(), collections.Counter()

    def item_of(e):
        """The nearest list item around e that is an entry too (its objgen), or None."""
        while e is not None and e.objgen in parent_of:
            e = parent_of[e.objgen]
            if e is not None and e.objgen in seen and mapped(S(e)) == 'LI':
                return e.objgen
        return None

    def add(e):
        if e.objgen not in seen:
            seen.add(e.objgen)
            out.append(e)

    for e in entries:
        t, par = mapped(S(e)), parent_of.get(e.objgen)
        if t in ('Lbl', 'LBody') and par is not None and mapped(S(par)) == 'LI':
            add(par)
        elif t == 'L':
            for k in kids(e):
                if is_elem(k) and mapped(S(k)) == 'LI':
                    add(k)
        else:
            add(e)
    held = {e.objgen: item_of(e) for e in out if mapped(S(e)) != 'LI'}
    inside.update(v for v in held.values() if v)
    return [e for e in out if inside[held.get(e.objgen)] != 1]


def as_entry(e):
    li = mapped(S(e)) == 'LI'
    e.S = pikepdf.Name('/TOCI')
    if li:
        list_attributes(e, lambda a: None)
        open_body(e)
        TOC_ITEMS.add(e.objgen)


def all_entries(l, chosen):
    """Whether l is a list whose every item is an entry, in the lists inside it too: it goes with the entries around it."""
    if mapped(S(l)) != 'L':
        return False
    ks = kids(l)
    cap = len(ks) > 0 and is_elem(ks[0]) and mapped(S(ks[0])) == 'Caption'
    ks = ks[1:] if cap else ks
    return bool(ks) and all(is_elem(k) and (k.objgen in chosen or all_entries(k, chosen)) for k in ks)


def list_attributes(n, change):
    """n's /A with each attribute object that a list owns replaced by change(it), or left out for None (with the revision
    number after it). New objects: tags may share one."""
    if '/A' not in n:
        return
    many = isinstance(n.A, pikepdf.Array)
    out, kept, changed = [], True, False
    for old in list(n.A) if many else [n.A]:
        a = old
        if isinstance(a, pikepdf.Dictionary) and str(a.get('/O', '')) == '/List':
            a = change(a)
            kept = a is not None
        elif isinstance(a, (pikepdf.Dictionary, pikepdf.Stream)):
            kept = True
        if kept:
            out.append(a)
        changed = changed or not kept or a is not old
    if not changed:
        return
    if not out:
        del n['/A']
    else:
        n.A = pikepdf.Array(out) if many else out[0]


def not_continued(a):
    return pikepdf.Dictionary({k: v for k, v in a.items() if k not in ('/ContinuedFrom', '/ContinuedList')})


def no_list(l, tag):
    """l is no list any more but a tag of that type. It stays the same object, so its ID, language, spoken text and whatever
    points at it stay with it; what only a list can say goes (its numbering, the list it goes on from): the printed numbers stay."""
    l.S = pikepdf.Name('/' + tag)
    list_attributes(l, lambda a: None)
    if isinstance(l.get('/ID'), pikepdf.String):
        TOC_IDS.add(bytes(l.ID))


def split_refusal(l, run):
    """Why l, or a list it stands in, can't be split around run, or None (also when nothing needs a split)."""
    lo, hi, cut = run[0], run[-1], [False, False]
    while l is not None and mapped(S(l)) == 'L':
        ks = kids(l)
        i, j = (next(x for x, k in enumerate(ks) if same(k, e)) for e in (lo, hi))
        before, after = ks[:i], ks[j + 1 :]
        if len(before) == 1 and is_elem(before[0]) and mapped(S(before[0])) == 'Caption':
            before = []
        cut = [cut[0] or bool(before), cut[1] or bool(after)]
        if any(cut) and any(k in l for k in CT_SPOKEN):
            return 'only some of the items of a list with a spoken text of its own are contents entries'
        why = stm_refusal(after) if all(cut) else None
        if why:
            return why
        lo = hi = l
        l = parent_of.get(l.objgen)
    return None


def toc_from_list(l, run, items):
    """run (some of the list l's kids, one after another) becomes a contents list: l itself when it holds nothing else,
    otherwise one of its own between the two parts of l. Returns why not, before any tag changes. A caption at l's start goes
    with the entries when they follow it."""
    ks = kids(l)
    i = next(j for j, k in enumerate(ks) if same(k, run[0]))
    before, after = ks[:i], ks[i + len(run) :]
    if len(before) == 1 and is_elem(before[0]) and mapped(S(before[0])) == 'Caption':
        run, before = before + run, []
    why = split_refusal(l, run) if items else None  # for the lists around l too, so that no list is left half done
    if why:
        return why
    parts = [p for p in (before, after) if p]
    around = parent_of.get(l.objgen)
    if on := {p for k in items for p in pages_of(k, eff_pg.get(k.objgen)) if p}:
        log['toc_lists'] = sorted({*log.get('toc_lists', []), *on})  # review.md names them
    for k in items:
        as_entry(k)
    if not parts:
        no_list(l, 'TOC')
        toc = l
    else:
        epg = eff_pg.get(l.objgen)
        lang = {'Lang': l.Lang} if '/Lang' in l else {}
        toc = run[0] if len(run) == 1 and S(run[0]) == 'TOC' else new_elem('TOC', l, run, pg=epg, **lang)
        if not same(toc, run[0]):
            for k in run:
                tree_set(k, '/P', toc)
        rest = [l]
        if len(parts) == 2:  # the items after the entries: a list of their own, numbered the same way
            more = {k: l['/' + k] for k in ('A', 'C') if '/' + k in l}
            l2 = new_elem('L', l, after, pg=epg, **lang, **more)
            list_attributes(l2, not_continued)
            for k in after:
                if is_elem(k):
                    tree_set(k, '/P', l2)
            point_at(l2, after, epg)
            rest.append(l2)
        set_kids(l, parts[0])
        for r in rest:  # a part with no item left is a plain group
            if any(is_elem(k) and mapped(S(k)) in ('LI', 'L') for k in kids(r)):
                continue
            no_list(r, 'Div')
            for k in kids(r):
                if is_elem(k) and mapped(S(k)) == 'Caption':
                    k.S = pikepdf.Name('/P')
        new = ([l] if before else []) + [toc] + (rest[-1:] if after else [])
        up = kids(around)
        j = next(x for x, k in enumerate(up) if same(k, l))
        for k in new:
            tree_set(k, '/P', around)
        set_kids(around, up[:j] + new + up[j + 1 :])
    TOC_MADE.add(toc.objgen)
    TOC_LISTS.add(toc.objgen)
    if items:
        ok(
            'contents: a list became the contents list'
            if not parts
            else 'contents: a list was split around the contents list'
        )
    if mapped(S(around)) == 'L':  # it stood in another list, which can't hold it either
        reindex()
        toc_from_list(around, [toc], [])


def open_body(li):
    """What stands in the item's body goes straight into the entry, its index entries with it. A body with something of its own
    (an ID, a language, a spoken text), one that is pointed at, or one whose content can't be moved stays, as a plain tag."""
    epg = pidx.get(li.Pg.objgen) if '/Pg' in li else None
    out = []  # its own page only: with none, each content names its page
    for b in kids(li):
        if not (is_elem(b) and mapped(S(b)) == 'LBody'):
            out.append(b)
            continue
        ks = kids(b)
        list_attributes(b, lambda a: None)
        if any(k in b for k in (*CT_SPOKEN, '/Lang', '/ID')) or stm_refusal(ks) or pointed_at(b):
            b.S = pikepdf.Name('/Div' if any(is_elem(k) and _bm_listtype(k) not in CT_INLINE for k in ks) else '/Span')
            out.append(b)
            continue
        ks = moved_kids(b, epg)
        point_at(li, ks, epg)
        for k in ks:
            if is_elem(k):
                tree_set(k, '/P', li)
        out += ks
    set_kids(li, out)


TOC_REFS = {}  # what refers to a tag besides the ParentTree, read once, when first asked


def pointed_at(el):
    if not TOC_REFS:
        TOC_REFS['refs'] = {
            og for og, ws in _reference_map()[0].items() if any(not w.startswith('ParentTree') for w in ws)
        }
    return el.objgen in TOC_REFS['refs']


def drop_continued():
    """A list that says it goes on from one that is no list any more says so no longer."""
    if not TOC_IDS:
        return

    def change(a):
        f = a.get('/ContinuedFrom')
        return not_continued(a) if isinstance(f, pikepdf.String) and bytes(f) in TOC_IDS else a

    for el, _ in all_elems():
        if mapped(S(el)) == 'L' and '/A' in el:
            list_attributes(el, change)


# ------------------------------------------------------------------ Note tags: proof of emptiness, unique IDs
def struct_refs():
    """objgens of everything referred to from anywhere except a structure element's own /K (its children) or /P
    (its parent): ParentTree entries, IDTree entries, /Ref, … A Note shell is removed only if nothing here points at it."""
    refs = set()

    def is_se(d):
        return isinstance(d, pikepdf.Dictionary) and (
            '/S' in d and '/P' in d or str(d.get('/Type')) == '/StructTreeRoot'
        )

    def scan(o, skip_k):
        for k, v in o.items() if isinstance(o, pikepdf.Dictionary) else ((None, v) for v in o):
            if k == '/P' or (k == '/K' and skip_k and not (isinstance(v, pikepdf.Array) and v.is_indirect)):
                continue
            if isinstance(v, (pikepdf.Dictionary, pikepdf.Array)):
                if v.is_indirect:
                    refs.add(v.objgen)
                else:
                    scan(v, False)

    for o in pdf.objects:
        if isinstance(o, (pikepdf.Dictionary, pikepdf.Array)):
            scan(o, is_se(o))
    return refs


def provably_empty(el, refs):
    """True only if the element and everything under it hold no content (no marked content, no annotation), carry no
    text of their own (Alt, ActualText, E, ID), and nothing in the file but their parent refers to them."""
    stack = [el]
    while stack:
        n = stack.pop()
        if n.objgen in refs or any(k in n for k in ('/Alt', '/ActualText', '/E', '/ID')):
            return False
        for k in kids(n):
            if isinstance(k, int) or is_mcr(k) or is_objr(k):
                return False
            if isinstance(k, pikepdf.Dictionary) and k.is_indirect and '/S' in k:
                stack.append(k)
            else:
                return False  # anything unexpected counts as content
    return True


def op_notes(spec):
    reindex()

    def id_pairs(node, acc):
        if '/Names' in node:
            nm = node.Names
            acc += [(bytes(nm[j]), nm[j + 1]) for j in range(0, len(nm), 2)]
        for k in node.get('/Kids') or []:
            id_pairs(k, acc)
        return acc

    old_pairs = id_pairs(st.IDTree, []) if '/IDTree' in st else []
    existing = {k for k, _ in old_pairs}
    new_ids, n_no = [], 0
    refs = struct_refs()
    for el, par in all_elems():
        if S(el) not in spec['styles']:
            continue
        ks = kids(el)
        keep = []
        for k in ks:
            if is_elem(k) and mapped(S(k)) == 'Note' and provably_empty(k, refs):
                ok('notes: empty Note shell removed')
                log['empty_notes_removed'].append({'obj': f'{k.objgen[0]} {k.objgen[1]}', 'in': S(el)})
                continue
            keep.append(k)
        if len(keep) != len(ks):
            set_kids(el, keep)
        n_no += 1
        nid = f'{spec.get("id_prefix", "note-")}{n_no:04d}'.encode()
        while nid in existing:
            nid += b'x'
        el.S = pikepdf.Name('/Note')
        el.ID = pikepdf.String(nid)
        new_ids.append((nid, el))
        ok('notes: Note with /ID')
    if new_ids:
        pairs = old_pairs + new_ids  # rewritten as one flat, sorted name array (Kids-based trees too)
        st.IDTree = pikepdf.Dictionary(Names=pikepdf.Array())
        pairs.sort(key=lambda x: x[0])
        flat = []
        for k, v in pairs:
            flat += [pikepdf.String(k), v]
        st.IDTree.Names = pikepdf.Array(flat)
    kept_caption('notes', settle_tables('notes'))


# ------------------------------------------------------------------ a paragraph's large first letter in a tag of its own (always)
def op_drop_caps(_spec=None):
    """#227: a paragraph's large first letter that the auto-tagger put in its own P ("T", then "his …", sometimes earlier in the
    order) joins its paragraph: its content goes to the front of the paragraph, the emptied P goes, the ParentTree follows.
    lib/dropcaps.py decides from the page and the word the two make. Tags only: no text, font or page changes. Every check comes
    before the first write; a pair a tag stands against is left as it is, and both kinds are listed for a person."""
    from lib import sideways, langcands

    reindex()
    res = log['drop_caps'] = {'moved': [], 'left': []}
    vocab = []

    def known(w):
        if langcands.in_english(w):
            return True
        if not vocab:
            vocab.append(
                sideways.vocabulary(gaptext.gap_text(p.chars) for p in PL.pages)
            )  # the book's own words: read once, only when asked
        return w.lower() in vocab[0]

    holders = GROUPING | {'Document', 'Div', 'BlockQuote'}  # not in a table, a list, a note or a picture

    def up(n):
        """n and the tags around it, from the inside out (the tag tree's root left out)."""
        while n is not None and n.objgen in parent_of:
            yield n
            n = parent_of[n.objgen]

    def down(n):
        """The tags inside n."""
        for k in kids(n):
            if is_elem(k):
                yield k
                yield from down(k)

    def marks(pg, chars):
        """What the marks of these characters' runs say: is any spoken, and the languages they are read in (192r F2)."""
        spoken, langs = False, set()
        for sk, m in dict.fromkeys((c.get('mcs'), c['mcid']) for c in chars):
            f = None if sk is None else next(f for _o, f in fowner[(pg, m)] if skey(f) == sk)
            own, lang = run_marks(pg, m, f)
            spoken = spoken or own
            langs.add(
                scripts.primary(
                    lang
                    or next((n.Lang for n in up(run_owner(pg, (sk, m))) if '/Lang' in n), pdf.Root.get('/Lang', ''))
                )
            )  # "en-US" is "en" (194r R2)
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
        drawn = [[c for c in elem_chars(n) if c['text'].strip()] for n in (cap, par)]
        (sa, wa), (sb, wb) = marks(pg, drawn[0]), marks(pg, drawn[1][: len(word)])  # the letter, and the word it joins
        if sa or sb:
            return 'the text there is marked with spoken text of its own'
        if len(wa | wb) > 1:
            return 'the letter and the rest of its word are marked in different languages'
        return stm_refusal(kids(cap))

    found = []
    for pg in range(1, len(pages) + 1):
        chars = PL.pages[pg - 1].chars
        size = dropcaps.body_size(chars)
        if size is None:
            continue
        here, blocks = {id(c) for c in chars}, {}
        for r in dict.fromkeys((c.get('mcs'), c['mcid']) for c in chars if c.get('mcid') is not None):
            n = run_owner(pg, r)
            while n is not None and mapped(S(n)) in listrule.INLINE and n.objgen in parent_of:
                n = parent_of[n.objgen]
            if n is not None and n.objgen in parent_of and n.objgen not in blocks:
                blocks[n.objgen] = (n, mapped(S(n)), elem_chars(n))
        starting = [
            b for b in blocks.values() if next((id(c) in here for c in b[2] if c['text'].strip()), False)
        ]  # not one that goes on from the page before
        for cap, par, letter, word in dropcaps.pairs(starting, size, GT, known):
            if all(mapped(S(n)) in holders for x in (cap, par) for n in list(up(x))[1:]):
                found.append((pg, cap, par, letter, word))
    for pg, cap, par, letter, word in found:
        entry = {'obj': f'{par.objgen[0]} {par.objgen[1]}', 'page': pg, 'letter': letter, 'word': word}
        why, epg = why_left(pg, cap, par, word), eff_pg.get(par.objgen)
        if why or epg is None:
            res['left'].append({**entry, 'why': why or 'a tag there names no page'})
            continue
        new, holder = moved_kids(cap, epg), parent_of[cap.objgen]
        for k in new:
            if is_elem(k):
                tree_set(k, '/P', par)
        set_kids(par, new + kids(par))
        point_at(par, new, epg)
        set_kids(holder, without(kids(holder), cap))
        res['moved'].append(entry)
        ok('large first letter joined to its paragraph (rule)')
    reindex()


# ================================================================== 6. language
# #118 (language tagging): a tag on a whole run is written here (structure only); a tag on part of a run waits for
# fix_language_parts, after fix_paths, which makes every content edit in one late pass: the splits, and removing the /Lang
# that most born-digital books put inside every run's marks ('en-US'), which would override the tag (review 02, H1).
_LANG_WHOLE = []  # (page, mcid): runs tagged whole, whose marks lose their /Lang
_LANG_SPLITS = collections.defaultdict(list)  # (page, mcid) -> parts to split out of that run
_LANG_DROP = []  # (page, mcid): runs whose marks lose a publisher's /Lang a person removed
_LANG_PHRASES = []  # #150, #161: places across several runs, planned in op_language, written only in
# fix_language_parts' last step, after their group passed every check (review 04 H3a)
LANG = log['language_parts'] = {
    'record': 2,  # review 25: every refusal with its word form (key, pid) or source, no limit; spans' source
    'spans': [],
    'whole': 0,
    'split': 0,
    'refused': collections.Counter(),
    'refused_places': [],
    'retried_pages': [],
    'restored_pages': [],
    'marks_lang_removed': 0,
}
_LANG_UNDO = {}  # (page, mcid) -> how tag_run's tag over that whole run is taken back (review 09, L3)
_LANG_UNSET = []  # (page, mcid, element or None, value, 'remove' or 'kept'): remove_existing's decisions


def lang_refuse(pno, m, why, part=None, source=None):
    """A language tag not placed. Every place is recorded (review 25 B: no limit), with its word form's key and place id
    (langreq.expand's `key`, `pid`) when it comes from one, else its source (review 25 C): 'rule' (kana or hangul, the fixed
    rule), 'explicit' (a v10 run), 'removal' (a publisher's tag a person removed or kept), 'other'."""
    LANG['refused'][why] += 1
    part = part or {}
    LANG['refused_places'].append(
        {
            'page': pno,
            'mcid': m,
            'why': why,
            **(
                {
                    'text': part.get('text') if part.get('text') is not None else part.get('form'),
                    'lang': part.get('lang'),
                }
                if part
                else {}
            ),  # review 27 E
            **(
                {'key': part['key'], 'pid': part.get('pid')}
                if part.get('key')
                else {'source': part.get('source') or source or 'other'}
            ),
            **({'piece': part['piece'], 'pieces': part['pieces']} if part.get('pieces') else {}),
        }
    )  # review 27 A: one of a place's pieces


_RULE_HELD = collections.defaultdict(
    list
)  # review 27 L1: (page, mcid) -> word form places inside a fixed rule's run, until it is tagged


def run_refusal(pno, m):
    """Why the fixed rule's run (pno, m) was not tagged: its own refusal's reason, else 'this text is not in the tag tree'
    (the one path that rejects without a refusal)."""
    return next(
        (
            x['why']
            for x in reversed(LANG['refused_places'])
            if x['page'] == pno and x['mcid'] == m and x.get('source') in ('rule', 'explicit')
        ),
        'this text is not in the tag tree',
    )


def rule_held_refused(pno, m, why, held=None):
    """The fixed rule's run (pno, m) was not tagged: the word form places (or #172's pieces) it would have held are refused
    with its reason."""
    for x in held if held is not None else _RULE_HELD.pop((pno, m), []):
        lang_refuse(
            pno,
            m,
            why,
            {
                'text': x.get('text'),
                'lang': x.get('form_lang'),
                'key': x.get('key'),
                'pid': x.get('pid'),
                **({'piece': x['piece'], 'pieces': x['pieces']} if x.get('pieces') else {}),
            },
        )


def rule_held_done(pno, m):
    """After the page's rule loop tagged or refused the run (pno, m): its held places are the rule's, or refused."""
    if (pno, m) not in _RULE_HELD:
        return
    if (pno, m) in _LANG_WHOLE:
        LANG.setdefault('local_rule_places', []).extend(_RULE_HELD.pop((pno, m)))
    else:
        rule_held_refused(pno, m, run_refusal(pno, m))


def unspoken_owner(o):
    """Why a tag under this element would never be heard: it or an ancestor has its own spoken text or alt text, or is a
    Figure or Formula (review 02, M9.3). None when a tag there is read. A link's alt text that goes at the end of the run counts as gone."""
    n = o
    for _ in range(200):
        if n is None or not is_elem(n):
            return None
        if '/ActualText' in n or '/Alt' in n and not alt_goes(n):
            return 'under an element with its own spoken or alt text'
        if mapped(S(n)) in ('Figure', 'Formula'):
            return f'inside a {mapped(S(n))}'
        n = parent_of.get(n.objgen)
    return None


def run_chars(pno, m):
    return RI.chars(pno, m)


def whole_part(pno, m, lang, text=None):
    """A refused whole-run tag as review.md lists it (its words and language), like a refused part."""
    return {'text': text if text is not None else ''.join(c['text'] for c in run_chars(pno, m)), 'lang': lang}


def whole_tag_line(kind: str, lang: str) -> str:
    """The line of log['applied'] that counts a tag_run() tag, when it is written and when it is taken back. kind: as in _LANG_UNDO."""
    return f'language: {lang} on existing Span' if kind == 'lang' else f'language: {lang} Span'


def tag_run(pno, m, lang, text=None, part=None, source=None):
    if (pno, m) not in _STREAM:  # every caller resolves the run first; a direct call resolves it here (#165)
        o, f, why = run_at(pno, m, len(run_chars(pno, m)))
        if o is None or why:
            reject(f'lang {PG(pno)} m{m}', why or 'run not in tree')
            return
    o, f = elem_of(pno, m), _STREAM[(pno, m)]
    if o is None:
        reject(f'lang {PG(pno)} m{m}', 'run not in tree')
        return
    why = unspoken_owner(o)
    who = (
        {'key': part['key'], 'pid': part.get('pid')} if part and part.get('key') else {'source': source or 'other'}
    )  # review 25 C
    if why:
        reject(f'lang {PG(pno)} m{m}', why)
        lang_refuse(pno, m, why, {**whole_part(pno, m, lang, text), **who})
        return
    if S(o) == 'Span' and len(kids(o)) == 1:
        _LANG_UNDO[(pno, m)] = ('lang', o, str(o.Lang) if '/Lang' in o else None, f)
        o.Lang = pikepdf.String(lang)
        ok(whole_tag_line('lang', lang))
    else:
        i = mc_entry_index(o, pno, m, stream_key(f))
        if i is None:
            reject(f'lang {PG(pno)} m{m}', 'entry not found')
            return
        ks = kids(o)
        old = ks[i]
        if f is None:
            sp = new_elem(
                'Span',
                o,
                [m if isinstance(ks[i], int) else ks[i]],
                pg=pno if isinstance(ks[i], int) else None,
                Lang=pikepdf.String(lang),
            )
            if isinstance(ks[i], int) and eff_pg.get(o.objgen) != pno:
                tree_set(sp, '/K', pikepdf.Array([mcr(pno, m)]))
        else:  # an /MCR … /Stm kid moves under the Span, which names the page (#165)
            sp = new_elem('Span', o, [ks[i]], pg=pno, Lang=pikepdf.String(lang))
        ks[i] = sp
        set_kids(o, ks)
        pt_set(pno, m, sp, f)
        index_set(pno, m, sp, f)
        eff_pg[sp.objgen] = pno
        _LANG_UNDO[(pno, m)] = (
            'wrap',
            o,
            (old, sp),
            f,
        )  # the Span itself: links may since own the run inside it (review 15, L1)
        ok(whole_tag_line('wrap', lang))
    _LANG_WHOLE.append((pno, m))
    LANG['whole'] += 1
    text = text if text is not None else mc_text(pno, m)
    if (pno, m) in _RUN_REWRITTEN:
        text = run_text_now(pno, m, text)  # #215: the run as rewritten, which verify reads
    LANG['spans'].append(
        {
            'page': pno,
            'mcid': m,
            'lang': lang,
            'text': text,
            'whole': True,
            **who,
            **({'script': part['script']} if part and part.get('script') else {}),
        }
    )


_CONTENT = {}
_PCOUNT = {}


def drawn_here(pno, m, n):
    """None when run m is drawn in the page's own content with exactly the n characters pdfplumber lists for it;
    otherwise why not. pdfplumber also lists text drawn inside a form XObject under the form's own MCIDs, which may
    share a number with a page run: a tag must never land on that other run (#118 stress run, sojourners). Read before
    any language edit (fix_language_parts runs later), so the page's content is the one pdfplumber read."""
    if pno not in _CONTENT:
        try:
            _CONTENT[pno] = _parsed(pages[pno - 1])
        except Exception:
            _CONTENT[pno] = None
    if _CONTENT[pno] is None:
        return 'page content not readable'
    if pno not in _PCOUNT:  # #167: every run's count in one pass per page (count_all: count_codes' rules)
        res = _inherited(pages[pno - 1], '/Resources') or {}
        _PCOUNT[pno] = mcsplit.count_all(
            _CONTENT[pno], res.get('/Font'), res.get('/XObject') or {}, res=res
        )  # named runs too (review 06 S1)
    got = _PCOUNT[pno].get(m, 'the text is not drawn in the page content')
    if isinstance(got, str):  # a count only (review 06, M1): the split's own refusals stay with the split
        return (
            'this text is drawn inside a form XObject, not in the page'
            if got == 'the text is not drawn in the page content'
            else got
        )
    return None if count_fits(pno, m, got, n) else 'the characters do not line up with the text'


def count_fits(pno, m, got, n):
    """The run's characters in its stream (got) are the n pdfplumber read from the source, or (#215) those n with the
    rewrite in place the log lists for this run: a whole-run tag stays on a word rewritten to another length."""
    return got == n or ((pno, m) in _RUN_REWRITTEN and got == n + _RUN_DELTA[(pno, m)])


# ------------------------------------------------------------------ #165: text drawn inside a form XObject
# A run keeps its name (page, MCID) everywhere (proposal 08 §2): the executor finds which stream draws it. A run is a form
# run only when (1) the page's own content has no MCID of that number, (2a) exactly one form reached from the page, at any
# depth, holds it, (3) that form is drawn once in the whole document, directly from this page, (4) an /MCR … /Stm names it,
# (5) the form's Do is outside any marked content on the page, (6) no page-level reference names the same (page, MCID), and
# (7) the form's own content shows exactly the characters pdfplumber lists for it. Anything else is refused, with its reason.
DO_RX, _xforms = tagfix.DO_RX, tagfix.xforms
_FBYTES, _FINS, _PF, _FORM_OBJ, _FCOUNT, _FPROPS = {}, {}, {}, {}, {}, {}
_FUSES = []
_STREAM = {}  # (page, MCID) -> None (the page's content) or the form XObject: where each run the language path touches is


# drawn, filled only by run_at() and by kid_key() for a phrase's blank runs; never a default (review 09)
def _fbytes(x):
    if x.objgen not in _FBYTES:
        try:
            _FBYTES[x.objgen] = x.read_bytes()
        except Exception:
            _FBYTES[x.objgen] = b''
    return _FBYTES[x.objgen]


def _form_ins(f):
    """The form's original instructions, parsed once (mcsplit never changes its input: each edit works on a copy)."""
    if f.objgen not in _FINS:
        try:
            _FINS[f.objgen] = _parsed(f)
        except Exception:
            _FINS[f.objgen] = None
    _FORM_OBJ[f.objgen] = f
    return _FINS[f.objgen]


def _form_uses_all():
    """How many times each form XObject is drawn in the whole document, from a page or from another form (any depth).
    Apart from _form_uses(), which counts page-level draws for _page_text_ops."""
    if not _FUSES:
        _FUSES.append(tagfix.form_draws(pages, _fbytes))
    return _FUSES[0]


def _page_forms(pno):
    """The page's MCIDs, the forms its content draws (each with its uses here and whether a Do sits inside marked content),
    the forms reached only through another form, and how many sources (the page, each form at any depth) hold each MCID."""
    if pno in _PF:
        return _PF[pno]
    info = {'ok': True, 'page_mcids': set(), 'direct': {}, 'nested': set(), 'sources': collections.Counter()}
    _PF[pno] = info
    if pno not in _CONTENT:
        try:
            _CONTENT[pno] = _parsed(pages[pno - 1])
        except Exception:
            _CONTENT[pno] = None
    if _CONTENT[pno] is None:
        info['ok'] = False
        return info
    res = _inherited(pages[pno - 1], '/Resources') or {}
    xs, stack = _xforms(res), []
    pres = res
    for x in _CONTENT[pno]:
        op = str(x.operator)
        if op in ('BDC', 'BMC'):
            props = (
                tagfix.bdc_props(x.operands, pres) if op == 'BDC' else None
            )  # a named property list too (review 04 H1)
            if isinstance(props, pikepdf.Dictionary) and '/MCID' in props:
                info['page_mcids'].add(int(props.MCID))
                stack.append('mc')
            else:
                stack.append('art' if x.operands and str(x.operands[0]) == '/Artifact' else 'x')
        elif op == 'EMC':
            if stack:
                stack.pop()
        elif op == 'Do' and x.operands:
            f = xs.get(str(x.operands[0]))
            if f is None:
                continue
            d = info['direct'].setdefault(f.objgen, {'form': f, 'uses': 0, 'in_mc': False})
            d['uses'] += 1
            d['in_mc'] = d['in_mc'] or any(t in ('mc', 'art') for t in stack)
    for m in info['page_mcids']:
        info['sources'][m] += 1
    seen = set(info['direct'])

    def nested(f, res_, depth):
        for nm in DO_RX.findall(_fbytes(f)):
            g = _xforms(f.get('/Resources') or res_).get('/' + nm.decode('latin-1'))
            if g is None or g.objgen in seen:
                continue
            seen.add(g.objgen)
            info['nested'].add(g.objgen)
            for m in tagfix.form_mcids(g, g.get('/Resources') or f.get('/Resources') or res_, _fbytes(g)):
                info['sources'][m] += 1  # named too (review 06 §2)
            if depth < 4:
                nested(g, g.get('/Resources') or res_, depth + 1)

    for og, d in list(info['direct'].items()):
        for m in tagfix.form_mcids(d['form'], d['form'].get('/Resources') or res, _fbytes(d['form'])):
            info['sources'][m] += 1
        nested(d['form'], d['form'].get('/Resources') or res, 1)
    return info


def _form_check(pno, m, f, n=None):
    """Why form f's run m can't be tagged on page pno (conditions 2a, 3, 5, 7, spoken text in its marks), or None."""
    info = _page_forms(pno)
    if not info['ok']:
        return 'page content not readable'
    d = info['direct'].get(f.objgen)
    if d is None:
        return (
            'the text is drawn inside a nested form'
            if f.objgen in info['nested']
            else "the text's form is not drawn on its page"
        )
    if d['in_mc']:
        return 'the form is drawn inside marked content on the page'
    if _form_uses_all()[f.objgen] != 1:
        return 'the text is drawn inside a form used in more than one place'
    if m in info['page_mcids'] or info['sources'][m] != 1:
        return "the text's number is used twice on the page"
    if pt_form_arr(f) is None:
        return 'the form has no tag entry'
    ins = _form_ins(f)
    if ins is None:
        return "the form's content is not readable"
    if f.objgen not in _FPROPS:  # each run's marks and character count, once per form (not one scan per run)
        props = {}
        res = f.get('/Resources') or _inherited(pages[pno - 1], '/Resources') or {}
        for x in ins:
            mm = mcsplit._mcid(x, res)  # a named property list too, through the form's own resources (review 06 §2)
            if mm is not None and mm not in props:
                props[mm] = mcsplit._props(x, res)
        _FPROPS[f.objgen] = props
        _FCOUNT[f.objgen] = mcsplit.count_all(ins, res.get('/Font'), res.get('/XObject') or {}, res=res)
    pr = _FPROPS[f.objgen].get(m)
    if pr is not None and any(k in pr for k in ('/ActualText', '/Alt', '/E')):
        return 'the text has its own spoken text'
    if n is None:
        return None
    got = _FCOUNT[f.objgen].get(m, 'the text is not drawn in the page content')
    if isinstance(got, str):
        return got
    return None if count_fits(pno, m, got, n) else 'the characters do not line up with the text'


def run_at(pno, m, n=None):
    """(element, form or None, why) for run m on page pno. A page-level reference takes the page path (drawn_here, as
    before #165); an /MCR … /Stm the form path (_form_check); both at once are refused (condition 6, decision 5). n: the
    characters pdfplumber lists for the run, checked against the stream's own content when given."""
    p = owner.get((pno, m))
    fs = fowner.get((pno, m)) or []
    if p is not None and fs:
        return None, None, 'the tag tree names this text twice'
    if p is not None:
        why = drawn_here(pno, m, n) if n is not None else None
        if why is None:
            _STREAM[(pno, m)] = None
        return p, None, why
    if not fs:
        return None, None, 'this text is not in the tag tree'
    if len({f.objgen for _, f in fs}) > 1:
        return None, None, "the text's number is used twice on the page"
    if len({o.objgen for o, _ in fs}) > 1:
        return None, None, 'the tag tree names this text twice'
    o, f = fs[0]
    why = _form_check(pno, m, f, n)
    if why is None:
        _STREAM[(pno, m)] = f
    return o, f, why


def elem_of(pno, m):
    """The element over run m, by either index (no conditions checked: for runs already resolved by run_at)."""
    if (pno, m) in owner:
        return owner[(pno, m)]
    fs = fowner.get((pno, m)) or []
    return fs[0][0] if len(fs) == 1 else None


def stream_key(f):
    return None if f is None else f.objgen


def kid_for(pno, mc, f, tmpl):
    """A /K kid for new marked content mc, in the form of the kid it replaces: a page MCID (int when tmpl is an int, else
    an MCR naming the page), or an /MCR … /Stm into form f (with tmpl's /Pg when it had one)."""
    if f is None:
        return mc if isinstance(tmpl, int) else mcr(pno, mc)
    if isinstance(tmpl, pikepdf.Dictionary) and '/Pg' in tmpl:  # built whole, before it is in any /K (rule 1: no key
        return pikepdf.Dictionary(
            Type=pikepdf.Name('/MCR'), Stm=f, MCID=mc, Pg=tmpl.Pg
        )  # written on a tree object afterwards)
    return pikepdf.Dictionary(Type=pikepdf.Name('/MCR'), Stm=f, MCID=mc)


def index_set(pno, mc, el, f):
    """The kept index after a write: a page run in owner, a form run in fowner (never a form key in owner: review 09 R3)."""
    if f is None:
        owner[(pno, mc)] = el
    else:
        fowner[(pno, mc)] = [(el, f)]
    _STREAM[(pno, mc)] = f


def remove_existing(lp):
    """The PDF's own language tags a person decided on the review page (language_parts version 2: forms with `current`).
    Removed ('remove'): the element that carries that value over the run loses its /Lang, and the run's marks lose theirs
    (in the late pass). Kept ('kept', "Keep the tag", review 08 M5): when an element over the run carries the value, the
    run's marks lose their own /Lang (an en-US in the marks would be read instead of the kept tag, 02 H1); a value carried
    by the marks alone stays as it is. A tag a person changed is tagged anew like any other part (expand)."""
    if not langreq.has_forms(lp):
        return
    forms = lp.get('forms') or []
    for pno, segs, fi in langreq.rows(lp):
        f = forms[fi]
        if not (f.get('current') and f.get('decided') in ('remove', 'kept')):
            continue
        for m, _a, _b in segs:  # an existing tag's place is one run; a row of several is read run by run
            el, _f, why = run_at(pno, m)  # its stream: a form run's marks are edited in the form (#165)
            if why == 'this text is not in the tag tree':
                if (
                    m not in _page_forms(pno)['page_mcids']
                ):  # not drawn in the page's own content: a removal there would do nothing
                    lang_refuse(pno, m, why, {'text': mc_text(pno, m), 'lang': f.get('current')}, source='removal')
                    continue  # (review 11, L2)
                el = None
                _STREAM[(pno, m)] = None  # marks in the page, as before #165
            elif why:
                lang_refuse(pno, m, why, {'text': mc_text(pno, m), 'lang': f.get('current')}, source='removal')
                continue
            carrier = None
            for _ in range(8):
                if el is None or not is_elem(el):
                    break
                if '/Lang' in el and str(el.Lang).strip() == str(f['current']).strip():
                    carrier = el
                    break
                el = parent_of.get(el.objgen)
            if f['decided'] == 'kept':
                if carrier is not None:
                    _LANG_DROP.append((pno, m))
                    LANG['existing_kept'] = LANG.get('existing_kept', 0) + 1
                    _LANG_UNSET.append((pno, m, None, str(f['current']), 'kept'))
                continue
            _LANG_UNSET.append(
                (pno, m, carrier, str(carrier.Lang) if carrier is not None else str(f['current']), 'remove')
            )
            if carrier is not None:
                del carrier['/Lang']
                ok('language: a tag in the PDF removed')
            _LANG_DROP.append((pno, m))
            LANG['existing_removed'] = LANG.get('existing_removed', 0) + 1


def language_parts(parts):
    """The language step's tags (workorder.json `language_parts`, checked by workorder_check.check_language_parts): a
    place that covers its whole run (no letter or digit outside it) is tagged as a run; any other is queued for a split.
    Returns the (page, mcid) runs the parts covered, so the CJK rules below leave them alone."""
    done = set()
    for p in parts:
        pno, m, f, l, lang = p['page'], p['mcid'], p['first'], p['last'], p['lang']
        if not (1 <= pno <= len(pages)):
            lang_refuse(pno, m, 'page not in the book', p)
            continue
        cs = run_chars(pno, m)
        if l >= len(cs):
            lang_refuse(pno, m, misfit(pno, m), p)
            continue
        keep_ = langtag.english_month_end(
            ''.join(c['text'] for c in cs[f : l + 1]), lang
        )  # #227: an English date after a title is no part of it
        if keep_ is not None:
            n_ = 0
            for k in range(f, l + 1):
                n_ += len(cs[k]['text'])
                if n_ >= keep_:
                    break
            LANG.setdefault('month_ends', []).append(
                {
                    'page': pno,
                    'mcid': m,
                    'key': p.get('key'),
                    'pid': p.get('pid'),
                    'left_out': ''.join(c['text'] for c in cs[k + 1 : l + 1]),
                }
            )
            l = k
            p = {**p, 'last': l}
        rest = ''.join(c['text'] for k, c in enumerate(cs) if k < f or k > l)
        text = ''.join(c['text'] for c in cs[f : l + 1])
        done.add((pno, m))
        o, _f, why = run_at(pno, m, len(cs))  # the page's content or a form's (#165)
        if o is None or why:
            lang_refuse(pno, m, why or 'this text is not in the tag tree', p)
            continue
        if not re.search(r'[^\W_]', rest):
            tag_run(pno, m, lang, ''.join(c['text'] for c in cs), part=p)
            continue
        why = unspoken_owner(o)
        if why:
            lang_refuse(pno, m, why, p)
            continue
        if (pno, m) in _RUN_REWRITTEN and not _RUN_MAP.get((pno, m)):
            lang_refuse(pno, m, 'text rewritten from OCR: whole pieces of text only', p)
            continue  # #215: that run only
        if any(
            c.get('upright') is False for c in cs
        ):  # rotated or vertical text: not covered yet (#118 stress run, sands)
            lang_refuse(pno, m, 'rotated or vertical text: whole pieces of text only', p)
            continue
        _LANG_SPLITS[(pno, m)].append({**p, 'text': text, **crossing(p)})
    return done


_CODE_ASKED = {}


def crossing(p):
    """Whether a place may be cut where the PDF draws it in two text objects (#227): yes ('cross'), unless its language
    code is one its own explanations contradict and no person has decided it. Such a place was never tagged before, so it
    waits ('ask') rather than gain a tag in question; places that need no such cut keep the tag, flagged for a person."""
    if 'of' not in _CODE_ASKED:
        fs_ = (wo.get('language_parts') or {}).get('forms') if langreq.has_forms(wo.get('language_parts')) else None
        _CODE_ASKED['of'] = {(fs_[i].get('key') or f'form{i}') for x in langtag.code_conflicts(fs_) for i in x['forms']}
    return {'ask': True} if p.get('key') in _CODE_ASKED['of'] else {'cross': True}


_REWRITTEN_PAGES = {}


def rewritten_pages():
    """The pages whose text was rewritten from OCR (#49 page readings, #173 CJK readings, #215 a person's corrections),
    worked out once (#167) and again after each rewrite (_forget_content). The hyphen step, split words and the narrowing
    of spoken text (#180) keep this page rule; language tags use the runs rewritten (_RUN_REWRITTEN, #215)."""
    if 'pages' not in _REWRITTEN_PAGES:
        _REWRITTEN_PAGES['pages'] = {pidx[k] for k, v in _REWRITES.items() if v and k in pidx}
    return _REWRITTEN_PAGES['pages']


run.CHILD_RULE = langjoin.ChildRule(
    pdf
)  # #170: the finder's own rule for a letters-only child tag (lib/langjoin); rebuilt in op_language


def _run_ins(pno, f):
    """The instructions of page pno's own content (f None) or of form f, None when they can't be read, and the resources they name."""
    if f is not None:
        return _form_ins(f), f.get('/Resources') or _inherited(pages[pno - 1], '/Resources') or {}
    if pno not in _CONTENT:
        try:
            _CONTENT[pno] = _parsed(pages[pno - 1])
        except Exception:
            _CONTENT[pno] = None
    return _CONTENT[pno], _inherited(pages[pno - 1], '/Resources') or {}


_MARKS = {}


def run_marks(pno, m, f):
    """#227 (192r F2): (any mark on, around or inside run m gives spoken text, the language its marks give where its text starts, or
    None). A run that can't be read counts as spoken."""
    key = (pno, None if f is None else f.objgen)
    if key not in _MARKS:
        ins, res = _run_ins(pno, f)
        spoken, lang, stack = set(), {}, []  # stack: (MCID, spoken, language) of each open mark
        for x in ins or []:
            op = str(x.operator)
            if op == 'BMC':
                stack.append((None, False, None))
            elif op == 'BDC':
                pr = tagfix.bdc_props(x.operands, res)
                pr = {} if pr is None else pr
                stack.append(
                    (
                        int(pr['/MCID']) if '/MCID' in pr else None,
                        any(k in pr for k in CT_SPOKEN),
                        str(pr['/Lang']) if '/Lang' in pr else None,
                    )
                )
                if any(s for _m, s, _l in stack):
                    spoken.update(m_ for m_, _s, _l in stack if m_ is not None)
            elif op == 'EMC' and stack:
                stack.pop()
            elif op in ('Tj', 'TJ', "'", '"'):
                now = next((l for _m, _s, l in reversed(stack) if l is not None), None)
                for m_, _s, _l in stack:
                    if m_ is not None:
                        lang.setdefault(m_, now)
        _MARKS[key] = None if ins is None else (spoken, lang)
    return (True, None) if _MARKS[key] is None else (m in _MARKS[key][0], _MARKS[key][1].get(m))


_SPOKEN = {}


def run_spoken(pno, m, f):
    """#170: run m (in the page's content, or in form f) has spoken text of its own in its marks, or sits inside a span that
    does (named property lists read too)."""
    key = (pno, None if f is None else f.objgen)
    if key not in _SPOKEN:
        ins, res = _run_ins(pno, f)
        out, stack = {}, []
        for x in ins or []:
            op = str(x.operator)
            if op == 'BMC':
                stack.append(False)
            elif op == 'BDC':
                pr = tagfix.bdc_props(x.operands, res)
                own = pr is not None and '/ActualText' in pr
                if pr is not None and '/MCID' in pr:
                    out.setdefault(int(pr.MCID), own or any(stack))
                stack.append(own)
            elif op == 'EMC' and stack:
                stack.pop()
        _SPOKEN[key] = out if ins is not None else None
    return True if _SPOKEN[key] is None else _SPOKEN[key].get(m, False)


# #172: a grown place (title growth joined words across runs) that apply.py refuses is not lost whole: it is split at its
# "word" breaks (the finder's `breaks`, review 02 M6) and each group goes on as a place of its own, one run through the
# single-run path (language_parts: its own rules still refuse what applies to a piece), several joined inside a word all
# or nothing. A word joined across runs ("inside") is never split. An old row without breaks has no fallback.
FB = {'parts': [], 'phrases': [], 'late': [], 'ctx': None, 'second': False}


def fallback_groups(p):
    segs, brk = p['segments'], p.get('breaks') or []
    if 'word' not in brk or len(brk) != len(segs) - 1:
        return None
    groups = [[segs[0]]]
    for i, b in enumerate(brk):
        if b == 'word':
            groups.append([segs[i + 1]])
        else:
            groups[-1].append(segs[i + 1])
    return groups


def queue_fallback(p, why, when):
    """Queues the groups of refused place p; True when it had "word" breaks (and so was not refused whole)."""
    groups = fallback_groups(p)
    if groups is None:
        return False
    explicit, doc_lang, spec = FB['ctx']
    pno = p['page']
    kept = []
    n = len(groups)  # review 27 A: each piece names its place (key, pid) and its index of n
    for i, g in enumerate(groups):
        if len(g) == 1:
            m, a, b = g[0]
            t = ''.join(c['text'] for c in run_chars(pno, m))
            k = scripts.kind(t)
            what, val = (
                ('tag', explicit[(pno, m)])
                if (pno, m) in explicit
                else (scripts.action(k, t, doc_lang, spec.get('kana_runs')) if k else (None, None))
            )
            if what == 'tag':  # a fixed rule (kana, hangul, an explicit run) tags that run itself
                x_ = {
                    'page': pno,
                    'mcid': m,
                    'key': p.get('key'),
                    'pid': p.get('pid'),
                    'text': p.get('form'),
                    'lang': val,
                    'form_lang': p.get('lang'),
                    'piece': i,
                    'pieces': n,
                }
                if any(
                    sp['page'] == pno
                    and sp['mcid'] == m
                    and sp.get('whole')
                    and sp.get('source') in ('rule', 'explicit')
                    for sp in LANG['spans']
                ):
                    LANG.setdefault('local_rule_places', []).append(x_)  # its run is tagged already
                elif FB['second'] or any(
                    x['page'] == pno and x['mcid'] == m and x.get('source') in ('rule', 'explicit')
                    for x in LANG['refused_places']
                ):
                    rule_held_refused(
                        pno, m, run_refusal(pno, m), [x_]
                    )  # review 29 L1: its run was refused: so is the piece
                else:
                    _RULE_HELD[(pno, m)].append(x_)  # the page's rule loop decides its run later: held until then
                continue
            FB['parts'].append(
                {k_: v for k_, v in p.items() if k_ not in ('segments', 'breaks')}
                | {'mcid': m, 'first': a, 'last': b, 'fallback': True, 'piece': i, 'pieces': n}
            )
        else:
            FB['phrases'].append(
                dict(
                    p,
                    segments=g,
                    breaks=['inside'] * (len(g) - 1),
                    mcid=g[0][0],
                    first=g[0][1],
                    last=g[0][2],
                    piece=i,
                    pieces=n,
                )
            )
        kept.append(len(g))
    LANG.setdefault('fallback', []).append(
        {'page': pno, 'text': p.get('form'), 'lang': p.get('lang'), 'why': why, 'when': when, 'groups': kept}
    )
    return True


def plan_phrase(p, explicit, doc_lang, spec):
    """A place across several runs (#150, #161; language_parts version 3), checked before any edit. Nothing is written into
    the tree here (review 04 H3a): the place is recorded in _LANG_PHRASES, its partial first or last segment queued for a
    split flagged with the phrase, and fix_language_parts writes one Span over all of it, or nothing. Refused whole, and
    listed once, when: a run is not in the tree, not drawn in the page, rotated, or on a page rewritten from OCR; a run is
    one a fixed rule tags (kana, hangul, an explicit run: that rule tags it, as without the phrase); the runs have different
    elements, or the element has spoken text; they are not next to each other in its /K (only blank runs between); or
    letters other than the place's sit between its pieces."""
    pno, segs, lang = p['page'], p['segments'], p['lang']
    m0 = segs[0][0]

    def no(why):
        if why != 'page not in the book' and FB['ctx'] is not None and queue_fallback(p, why, 'planning'):
            return None  # #172
        lang_refuse(
            pno,
            m0,
            why,
            {
                'text': p.get('form'),
                'lang': lang,
                'key': p.get('key'),
                'pid': p.get('pid'),
                **({'piece': p['piece'], 'pieces': p['pieces']} if p.get('pieces') else {}),
            },
        )
        LANG['phrases_refused'] = LANG.get('phrases_refused', 0) + 1
        return None

    if not (1 <= pno <= len(pages)):
        return no('page not in the book')
    os_, texts, fs_ = [], [], {}
    for n_, (m, a, b) in enumerate(segs):
        cs = run_chars(pno, m)
        if b >= len(cs):
            return no(misfit(pno, m))
        if (
            (pno, m) in _RUN_REWRITTEN
            and not _RUN_MAP.get((pno, m))
            and (
                (n_ == 0 and re.search(r'[^\W_]', ''.join(c['text'] for c in cs[:a])))
                or (n_ == len(segs) - 1 and re.search(r'[^\W_]', ''.join(c['text'] for c in cs[b + 1 :])))
            )
        ):
            return no('text rewritten from OCR: whole pieces of text only')  # #215: only a part of a rewritten run
        if any(c.get('upright') is False for c in cs):
            return no('rotated or vertical text: whole pieces of text only')
        o, f, why = run_at(pno, m, len(cs))  # the page's content or a form's (#165)
        if o is None or why:
            return no(why or 'this text is not in the tag tree')
        t = ''.join(c['text'] for c in cs)
        k = scripts.kind(t)
        what = (
            'tag' if (pno, m) in explicit else (scripts.action(k, t, doc_lang, spec.get('kana_runs'))[0] if k else None)
        )
        if what == 'tag':
            return no('text inside it is tagged by a fixed rule')
        os_.append(o)
        texts.append(''.join(c['text'] for c in cs[a : b + 1]))
        fs_[stream_key(f)] = f
    if len(fs_) != 1:
        return no('its words sit in different content streams')
    ((sk, fx),) = fs_.items()
    children = {}  # #170: a letters-only child tag of the place's element is one slot of it
    if len({o_.objgen for o_ in os_}) != 1:

        def slot_owner(o_):
            par = parent_of.get(o_.objgen)
            if par is None or run.CHILD_RULE.why(o_):
                return o_
            return par if len(own_runs(o_, eff_pg.get(o_.objgen))) == len(kids(o_)) else o_

        sos = [slot_owner(o_) for o_ in os_]
        if len({x.objgen for x in sos}) != 1:
            return no('its words sit under different tags')
        for (m, _a, _b), o_, so in zip(segs, os_, sos):
            if o_.objgen != so.objgen:
                children.setdefault(o_.objgen, (o_, []))[1].append(m)
        o = sos[0]
        if o.objgen in children:
            return no('its words sit under different tags')
        for og_, (e_, ms_) in children.items():
            rs = [r for r in own_runs(e_, eff_pg.get(e_.objgen))]
            if sorted(r[2] for r in rs) != sorted(ms_) or any(
                r[0] != pno or r[1] != (None if fx is None else skey(fx)) for r in rs
            ):
                return no('the child tag holds more than this word')
            if not langjoin.letters_only(''.join(c['text'] for m_ in ms_ for c in run_chars(pno, m_)).strip()):
                return no('the child tag holds more than letters')
            if any(run_spoken(pno, m_, fx) for m_ in ms_):
                return no("the child tag's text has its own spoken text")
    else:
        o = os_[0]
    why = unspoken_owner(o)
    if why:
        return no(why)
    ks = kids(o)

    def slot_at(m):  # (index in the element's /K, index inside a child or -1)
        for og_, (e_, ms_) in children.items():
            if m in ms_:
                i_ = next((j for j, k in enumerate(ks) if is_elem(k) and k.objgen == og_), None)
                return None if i_ is None else (i_, mc_entry_index(e_, pno, m, sk))
        i_ = mc_entry_index(o, pno, m, sk)
        return None if i_ is None else (i_, -1)

    idx = [slot_at(m) for m, _, _ in segs]
    if None in idx or any(x is None for t in idx for x in t) or any(b_ <= a_ for a_, b_ in zip(idx, idx[1:])):
        return no('its pieces of text are not next to each other in the tag tree')
    blank = []
    info = _page_forms(pno) if fx is not None else None
    for (i0, _), (i1, _) in zip(idx, idx[1:]):
        for k in ks[i0 + 1 : i1]:
            kk = kid_key(o, k, pno)  # a blank run between the pieces, in the same stream (review 09, R1)
            if kk is None or kk[0] != sk or mc_text(pno, kk[1]).strip():
                return no('its pieces of text are not next to each other in the tag tree')
            if info is not None and (kk[1] in info['page_mcids'] or info['sources'][kk[1]] != 1):
                return no("the text's number is used twice on the page")
            blank.append(kk[1])
            _STREAM[(pno, kk[1])] = fx
    plan, texts = [], []
    in_child = {m for _e, ms_ in children.values() for m in ms_}
    for n_, (m, a, b) in enumerate(segs):
        cs = run_chars(pno, m)
        before, after = ''.join(c['text'] for c in cs[:a]), ''.join(c['text'] for c in cs[b + 1 :])
        if (n_ > 0 and before.strip()) or (n_ < len(segs) - 1 and after.strip()):
            return no('other text sits between its pieces')
        # a piece is its whole run when nothing outside it is a letter or digit: the single-run rule (language_parts), so a
        # title ending "isshu." covers its run, period and all, with no split (review 02 §4: teika PDF 216's render refusal)
        whole = not re.search(r'[^\W_]', before) and not re.search(r'[^\W_]', after)
        if m in in_child and not whole:
            return no('the child tag holds more than this word')  # #170: the child is covered whole
        plan.append((m, a, b, whole))
        texts.append(text_now(pno, m, *((0, len(cs) - 1) if whole else (a, b))))
    ph = {
        'gid': len(_LANG_PHRASES),
        'page': pno,
        'owner': o,
        'segs': plan,
        'blank': blank,
        'lang': lang,
        'form': p.get('form'),
        'text': ''.join(texts),
        'stream': sk,
        'fx': fx,
        'place': p,
        'children': {og_: ms_ for og_, (_e, ms_) in children.items()},
    }
    for m, a, b, whole in plan:
        if not whole:
            _LANG_SPLITS[(pno, m)].append(
                {
                    **{k: v for k, v in p.items() if k != 'segments'},
                    'mcid': m,
                    'first': a,
                    'last': b,
                    **crossing(p),
                    'text': ''.join(c['text'] for c in run_chars(pno, m)[a : b + 1]),
                    'phrase': ph['gid'],
                }
            )
    _LANG_PHRASES.append(ph)
    return ph


def run_fallbacks():
    """Plans the queued fallback groups (#172): several runs joined inside a word as one place (never split again), one run
    through language_parts. Returns the (page, MCID) runs they touch."""
    touched = set()
    explicit, doc_lang, spec = FB['ctx']
    while FB['phrases']:
        ph = plan_phrase(FB['phrases'].pop(0), explicit, doc_lang, spec)
        if ph:
            touched |= {(ph['page'], m) for m, _, _, _ in ph['segs']} | {(ph['page'], m) for m in ph['blank']}
    parts, FB['parts'] = FB['parts'], []
    if parts:
        touched |= language_parts(parts)
    return touched


def op_language(spec):
    """CJK runs (lib/scripts.py): a run in the document's own language needs no tag (Han-only text in a Chinese, Japanese
    or Korean document; hangul in a Korean one; kana in a Japanese one). Otherwise hangul runs get ko, kana runs the AI's
    kana_runs (ja when it gave none), explicit runs the AI's language; Han-only runs are listed for a person (never
    guessed). Runs on every book (ALWAYS), with or without a `language` key, so no CJK run is left unlisted (3.1.2)."""
    spec = spec or {}
    reindex()
    run.CHILD_RULE = langjoin.ChildRule(
        pdf
    )  # review 06 S2: built here, so it reads the role map op_rolemap left, not the source's
    explicit = {(r['page'], r['mcid']): r['lang'] for r in spec.get('runs', [])}
    lp_ = wo.get('language_parts') if isinstance(wo.get('language_parts'), dict) else {}
    fs_ = lp_.get('forms') or [] if langreq.has_forms(lp_) else []
    decided = {(pg_, m_) for pg_, segs_, fi_ in langreq.rows(lp_) if fs_[fi_].get('decided') for m_, _, _ in segs_}
    for k in decided & set(explicit):  # a person's decision on a form wins over a v10 explicit run (review 08, L2)
        explicit.pop(k)
        LANG['explicit_overridden'] = LANG.get('explicit_overridden', 0) + 1
    doc_lang = str(pdf.Root.get('/Lang', ''))  # set by op_document, which runs before this step
    han, counts = [], collections.Counter()
    # The language step's parts (#118). The local rule comes first on the runs they touch (review 06, H1): a run it tags
    # whole today (kana → ja, hangul → ko) is tagged whole again; an AI part in that run with the same language, or one
    # covering the whole run, adds nothing and is dropped; a part in another language stays, split out under the new
    # Span. Han the AI left untagged in a run the local rule defers goes on the deferred list, as without the step.
    by_run = collections.defaultdict(list)
    phrases = []
    for p in langreq.expand(wo.get('language_parts')):  # versions 2 and 3: the rows of forms marked to tag
        if p.get('segments'):
            phrases.append(p)  # across several runs (#150, #161): planned below, never through tag_run
        else:
            by_run[(p['page'], p['mcid'])].append(p)
    remove_existing(wo.get('language_parts'))
    keep, local_tag, local_defer = [], {}, {}
    for (pno, m), ps in by_run.items():
        cs = run_chars(pno, m) if 1 <= pno <= len(pages) else []
        t = ''.join(c['text'] for c in cs)
        k = scripts.kind(t)
        what, val = scripts.action(k, t, doc_lang, spec.get('kana_runs')) if k else (None, None)
        if (pno, m) in explicit:
            what, val = 'tag', explicit[(pno, m)]
        if what == 'tag':
            local_tag[(pno, m)] = (k, val)
            for p in ps:
                rest = ''.join(c['text'] for i, c in enumerate(cs) if i < p['first'] or i > p['last'])
                if scripts.primary(p['lang']) == scripts.primary(val) or not re.search(r'[^\W_]', rest):
                    LANG['dropped_by_local_rule'] = LANG.get('dropped_by_local_rule', 0) + 1
                    _RULE_HELD[(pno, m)].append(
                        {
                            'page': pno,
                            'mcid': m,
                            'key': p.get('key'),
                            'pid': p.get('pid'),
                            'text': p.get('form'),  # review 25 D, 27 L1:
                            'lang': val,
                            'form_lang': p.get('lang'),
                        }
                    )  # recorded once the run is tagged
                    continue
                keep.append(p)
        else:
            keep += ps
            if what == 'defer':
                local_defer[(pno, m)] = (k, val, t, ps)
    for (pno, m), (k, val) in sorted(local_tag.items()):
        counts[f'{k or "explicit"}: tag'] += 1
        o_, _f, why = run_at(pno, m, len(run_chars(pno, m)))  # the page's content or a form's (#165)
        if (
            o_ is None and why == 'this text is not in the tag tree'
        ):  # as before #165; review 29 M1: its held places refused too
            reject(f'lang {PG(pno)} m{m}', 'run not in tree')
            rule_held_refused(pno, m, 'this text is not in the tag tree')
            continue
        src = 'explicit' if (pno, m) in explicit else 'rule'
        if why:
            reject(f'lang {PG(pno)} m{m}', why)
            lang_refuse(pno, m, why, whole_part(pno, m, val), source=src)
            rule_held_refused(pno, m, why)
            continue
        tag_run(pno, m, val, source=src, part={'script': k} if src == 'rule' else None)
        if (pno, m) in _LANG_WHOLE:
            LANG.setdefault('local_rule_places', []).extend(_RULE_HELD.pop((pno, m), []))  # review 27 L1: tagged
        else:
            rule_held_refused(pno, m, run_refusal(pno, m))
    for pno, m in list(_RULE_HELD):  # review 29 M1: a safety net, nothing held is left unrecorded
        rule_held_refused(pno, m, run_refusal(pno, m))
    language_parts(keep)
    phrase_runs = set()
    FB['ctx'] = (explicit, doc_lang, spec)
    for p in phrases:  # after tag_run and the splits of single runs: a run either touched is refused
        ph = plan_phrase(p, explicit, doc_lang, spec)
        if ph:
            phrase_runs |= {(ph['page'], m) for m, _, _, _ in ph['segs']} | {(ph['page'], m) for m in ph['blank']}
    phrase_runs |= run_fallbacks()  # #172: the groups of refused grown places
    queued = {(pno, m): [(p['first'], p['last']) for p in ps] for (pno, m), ps in _LANG_SPLITS.items()}
    tagged_whole = {(sp['page'], sp['mcid']) for sp in LANG['spans'] if sp.get('whole')}
    for (pno, m), (k, val, t, ps) in sorted(local_defer.items()):
        counts[f'{k}: defer'] += 1
        if (pno, m) in tagged_whole:
            continue
        cs = run_chars(pno, m)
        spans_ = queued.get((pno, m), [])
        left = [
            i for i, c in enumerate(cs) if scripts.CJK.search(c['text']) and not any(a <= i <= b for a, b in spans_)
        ]
        if not left:
            continue
        if k == 'han_only':
            han.append(
                {'page': pno, 'mcid': m}
            )  # round 18 (Patrick): the page and run only; a person decides them on the review page
        else:
            log['deferred'].append({'page': pno, 'mcid': m, 'what': val})
    covered = set(by_run) | phrase_runs
    for pno in range(1, len(pages) + 1):
        by, n_chars = collections.defaultdict(str), collections.Counter()
        for c in PL.pages[pno - 1].chars:
            if c.get('mcid') is not None:
                by[c['mcid']] += c['text']
                n_chars[c['mcid']] += 1

        def ok_here(m, lang):  # never a run drawn in a form under a page run's number; a form's
            o_, _f, why = run_at(pno, m, n_chars[m])  # own run only through its /MCR … /Stm (#165)
            if o_ is None and why == 'this text is not in the tag tree':
                reject(f'lang {PG(pno)} m{m}', 'run not in tree')
                return False  # as before #165
            if why:
                reject(f'lang {PG(pno)} m{m}', why)
                lang_refuse(
                    pno, m, why, {'text': by[m], 'lang': lang}, source='explicit' if (pno, m) in explicit else 'rule'
                )
            return why is None

        for m, t in by.items():
            if (pno, m) in covered:
                continue  # the language step decided this run
            if (pno, m) in explicit:
                if ok_here(m, explicit[(pno, m)]):
                    tag_run(pno, m, explicit[(pno, m)], source='explicit')
                rule_held_done(pno, m)  # review 29 L1
                continue
            k = scripts.kind(t)
            if k is None:
                continue
            what, val = scripts.action(k, t, doc_lang, spec.get('kana_runs'))
            counts[f'{k}: {what}'] += 1
            if what == 'tag' and ok_here(m, val):
                tag_run(pno, m, val, source='rule', part={'script': k})
            if what == 'tag':
                rule_held_done(pno, m)  # review 29 L1: #172's pieces held for this run
            elif what == 'defer' and k == 'han_only':
                han.append(
                    {'page': pno, 'mcid': m}
                )  # round 18 (Patrick): the page and run only; a person decides them on the review page
            elif what == 'defer':
                log['deferred'].append({'page': pno, 'mcid': m, 'what': val})
    for pno_, m_ in list(_RULE_HELD):
        rule_held_done(pno_, m_)  # review 29 M1, L1: nothing held is left unrecorded
    if han:
        log['deferred'].append({'what': 'Han-only runs (ja vs zh)', 'count': len(han)})
    log['han_only'] = han
    log['language_runs'] = {'document_lang': doc_lang, 'runs': dict(counts)}


# ================================================================== 7. links
NAMED = {}


def _walk_names(node):
    if '/Names' in node:
        a = node.Names
        for j in range(0, len(a), 2):
            NAMED[bytes(a[j])] = a[j + 1]
    for k in node.get('/Kids') or []:
        _walk_names(k)


if '/Names' in pdf.Root and '/Dests' in pdf.Root.Names:
    _walk_names(pdf.Root.Names.Dests)
if '/Dests' in pdf.Root:
    for k, v in pdf.Root.Dests.items():
        NAMED[str(k).lstrip('/').encode()] = v


def dest_of(a: pikepdf.Dictionary) -> pikepdf.Array | None:
    """The place in this PDF that a link leads to, as the list that names its page, or None."""
    act, d = a.get('/A'), None
    if act is not None and str(act.get('/S')) == '/GoTo':
        d = act.get('/D')
    elif '/Dest' in a:
        d = a.Dest
    if isinstance(d, pikepdf.String):
        d = NAMED.get(bytes(d))
    elif isinstance(d, pikepdf.Name):
        d = NAMED.get(str(d).lstrip('/').encode())
    if isinstance(d, pikepdf.Dictionary) and '/D' in d:
        d = d.D
    return d if isinstance(d, pikepdf.Array) and len(d) and isinstance(d[0], pikepdf.Dictionary) else None


def dest_page(a: pikepdf.Dictionary) -> int | None:
    """The page that a link leads to in this PDF, or None."""
    d = dest_of(a)
    return None if d is None else pidx.get(d[0].objgen)


def dest_place(a: pikepdf.Dictionary) -> tuple | None:
    """The page and the place on it that a link leads to: two links to different places of one page differ here."""
    d = dest_of(a)
    return (
        None
        if d is None
        else (
            pidx.get(d[0].objgen),
            *(round(float(x), 1) if isinstance(x, (int, float, decimal.Decimal)) else str(x) for x in list(d)[1:]),
        )
    )


def rect_chars(pno, a):
    H = float(PL.pages[pno - 1].height)
    r = [float(v) for v in a.Rect]
    x0, x1 = sorted((r[0], r[2]))
    y0, y1 = sorted((r[1], r[3]))
    return [
        c
        for c in PL.pages[pno - 1].chars
        if x0 <= (c['x0'] + c['x1']) / 2 <= x1 and y0 <= H - (c['top'] + c['bottom']) / 2 <= y1
    ]


def side_by_side(o, pno, runs):
    """({each run (stream, MCID): its form or None}, its index in o's /K, True when they stand side by side there and can all go
    into a link: a run in a form only when the form's own tag entry can be written)."""
    fm = {r: (form_of(pno, r[0]) if r[0] is not None else None) for r in runs}
    idxs = [mc_entry_index(o, pno, r[1], fm[r].objgen if fm[r] is not None else None) for r in runs]
    movable = all(
        r[0] is None or (fm[r] is not None and not form_slot_why(kid_for(pno, r[1], fm[r], None))) for r in runs
    )
    return fm, idxs, movable and None not in idxs and sorted(idxs) == list(range(min(idxs), min(idxs) + len(idxs)))


def runs_into(W, o, pno, runs, fm, idxs):
    """The runs of o as children for link W (the caller writes W's /K and o's), with the tag index naming W."""
    ks = kids(o)
    out = [mcr(pno, r[1]) if fm[r] is None else kid_for(pno, r[1], fm[r], ks[i]) for r, i in zip(runs, idxs)]
    for r in runs:
        if fm[r] is None:
            pt_set_mcid(pno, r[1], W)
            owner[(pno, r[1])] = W
        else:
            pt_set(pno, r[1], W, fm[r])
            index_set(pno, r[1], W, fm[r])  # #166: the form's own entry
    return out


LINK_SAID = []  # each link with the words its description was made from (_nl_links)


def contents_for(pno, a, text, fix, notes=NOTES):
    t = re.sub(r'\s+', ' ', text).strip()
    act = a.get('/A')
    if act is not None and str(act.get('/S')) == '/URI':
        return t or str(act.URI)
    dp = dest_page(a)
    if pno in TOC_PAGES:
        r = [float(v) for v in a.Rect]
        H = float(PL.pages[pno - 1].height)
        top, bot = H - max(r[1], r[3]), H - min(r[1], r[3])
        sel = [
            c
            for c in PL.pages[pno - 1].chars
            if c.get('tag') != 'Artifact' and top - 3 <= (c['top'] + c['bottom']) / 2 <= bot + 3
        ]
        rows = []
        for c in sorted(sel, key=lambda c: c['bottom']):
            if rows and abs(rows[-1][0] - c['bottom']) < 6:
                rows[-1][1].append(c)
            else:
                rows.append([c['bottom'], [c]])
        order = {id(c): i for i, c in enumerate(PL.pages[pno - 1].chars)}
        full = ' '.join(
            ''.join(x['text'] for x in sorted(cs, key=lambda x: (round(x['x0']), order[id(x)]))) for _, cs in rows
        )
        full = re.sub(r'\s+', ' ', full).strip()
        for f_, r_ in fix:
            full = re.sub(f_, r_, full)
        m = re.match(r'^(.*?)\s*([0-9]+|[ivxlc]+)$', full)
        if m and m.group(1):
            return f'{m.group(1)}, page {m.group(2)}'
        if full:
            return full
    if pno in notes and dp is not None and dp not in notes:
        n = re.search(r'(\d+)\.?\s*$', t)
        if n:
            return f'Note {n.group(1)}: back to the reference in the text'
    if dp in notes and pno not in notes:
        n = re.search(r'(\d+)\s*$', t)
        if n:
            return f'Note {n.group(1)}'
    if pno >= INDEX_FROM:
        u = t.strip(' .,;:')
        nn = re.fullmatch(r'(\d+)n(\d+)', u)
        if nn:
            return f'Page {nn.group(1)}, note {nn.group(2)}'
        if re.fullmatch(r'[\divxlc]+', u):
            return f'Page {u}'
        if re.fullmatch(r'[\divxlc]+\s*[–-]\s*[\divxlc]+', u):
            return f'Pages {u}'
        if dp:
            return f'Page {labels.get(dp, dp)}'
    t = re.sub(r'^((?:figure|chapter) \d+)\)$', r'\1', t)
    if t:
        return t
    return f'Go to page {labels.get(dp, dp)}' if dp else 'Link'


NAMED_LINKS = {}  # {a link that said "link object": (its tag, what review.md lists about its new name)}
NOTE_MARK = re.compile(r'\W?(?:\d{1,4}|[*†‡§¶#]+)\W?')


def _printed_run(k, o, pno):
    """(run, k when k is a Span around it and nothing else) for a child k of o that is one whole run on page pno, or None."""
    if not is_elem(k):
        r = run_of(k, eff_pg.get(o.objgen))
        return (r, None) if r and r[0] == pno else None
    if mapped(S(k)) != 'Span' or '/Alt' in k or '/ActualText' in k or len(kids(k)) != 1 or is_elem(kids(k)[0]):
        return None
    r = run_of(kids(k)[0], eff_pg.get(k.objgen))
    return (r, k) if r and r[0] == pno else None


def _own_spoken(r):
    """Why the marks of run r = (page, stream, MCID) can't be read or carry a spoken text of their own, or None."""
    n = len(RI.chars_at(*r))
    f = form_of(r[0], r[1]) if r[1] is not None else None
    if r[1] is not None and f is None:
        return 'the text is drawn inside a nested form'
    return (
        (drawn_here(r[0], r[2], n) if f is None else _form_check(r[0], r[2], f, n)) or run_spoken(r[0], r[2], f) or None
    )


def op_link_text(_=None):
    """#227, level 1: a link that holds nothing but its area and says "link object", with its printed words right beside it. The words
    go into the link, in their order, and the placeholder goes at once: before the language step, which passes over text under a
    tag with an alt text, and before every step that plans a change by the tag a run is in."""
    reindex()
    now = live_types()
    empty = [
        e
        for e, _ in all_elems()
        if '/Alt' in e and now(S(e)) == 'Link' and is_placeholder(str(e.Alt)) and kids(e) and all(map(is_objr, kids(e)))
    ]
    if not empty:
        return
    on = {
        a.objgen: (pno, a)
        for pno, p in enumerate(pages, 1)
        for a in (p.obj.get('/Annots') or [])
        if str(a.get('/Subtype')) == '/Link' and '/Rect' in a
    }

    @guarded('link')
    def fill(L):
        o = parent_of.get(L.objgen)
        mine = [on.get(k.Obj.objgen) for k in kids(L)]
        if o is None or None in mine or len({p for p, _ in mine}) != 1:
            return
        pno = mine[0][0]
        n, why = o, unspoken_owner(o)
        while n is not None and not why:
            why = n.objgen in _SP_PENDING
            n = parent_of.get(n.objgen)  # its spoken text is placed later
        if why:
            return
        letters = lambda cs: {id(c) for c in cs if c['text'].strip() and c.get('tag') != 'Artifact'}
        area = set().union(*(letters(rect_chars(pno, a)) for _, a in mine))
        ks = kids(o)
        at = next(i for i, k in enumerate(ks) if same(k, L))
        units = {}
        for step in (-1, 1):
            blank, i = [], at + step
            while 0 <= i < len(ks):
                u = _printed_run(ks[i], o, pno)
                if u is None or _own_spoken(u[0]):
                    break
                cs = RI.chars_at(*u[0])
                own = letters(cs)
                if not own and cs and not any(c['text'].strip() for c in cs):
                    blank.append((i, u))  # a space between two of its words
                elif own and len(own & area) >= 0.9 * len(own):
                    units.update(blank)
                    units[i] = u
                    blank = []
                else:
                    break
                i += step
        words = {c for r, _ in units.values() for c in letters(RI.chars_at(*r))}
        if not words or area - words:
            return
        if any(
            letters(rect_chars(pno, a)) & words
            for q, a in on.values()
            if q == pno and a.objgen not in {x.objgen for _, x in mine}
        ):
            return  # another link's words too
        order = sorted(units)
        mc = [units[i][0][1:] for i in order if units[i][1] is None]
        fm = {r: side_by_side(o, pno, [r]) for r in mc}
        if not all(t[2] for t in fm.values()):
            return
        text = re.sub(r'\s+', ' ', GT([c for i in order for c in RI.chars_at(*units[i][0])])).strip()
        if not names_a_link(text):
            return
        dp = dest_page(mine[0][1])
        into = dict(
            zip(mc, runs_into(L, o, pno, mc, {r: t[0][r] for r, t in fm.items()}, [t[1][0] for t in fm.values()]))
        )
        for i in order:
            sp = units[i][1]
            if sp is None:
                continue
            if '/Pg' not in sp:
                tree_set(sp, '/Pg', pages[pno - 1].obj)  # it had its page from o
            tree_set(sp, '/P', L)
            parent_of[sp.objgen] = L
        set_kids(L, [units[i][1] if units[i][1] is not None else into[units[i][0][1:]] for i in order] + kids(L))
        del L['/Alt']
        ks = [k for i, k in enumerate(ks) if i not in units]
        if (
            dp in NOTES
            and pno not in NOTES
            and pno not in TOC_PAGES
            and S(o) != 'Reference'
            and NOTE_MARK.fullmatch(text)
        ):  # as op_links ties a new link to a note
            R = new_elem('Reference', o, [L], pg=pno)
            tree_set(L, '/P', R)
            parent_of[L.objgen] = R
            parent_of[R.objgen] = o
            ks = [R if same(k, L) else k for k in ks]
        set_kids(o, ks)
        NAMED_LINKS[L.objgen] = (L, {'page': pno, 'name': text, 'from': 'words'})

    for L in empty:
        fill(L)
    reindex()


def op_links(spec):
    reindex()
    fix = [(f, r) for f, r in spec.get('toc_text_fixes', [])]
    live = [
        (pno, a)
        for pno, p in enumerate(pages, 1)
        for a in (p.obj.get('/Annots') or [])
        if str(a.get('/Subtype')) == '/Link'
    ]
    live_ids = {a.objgen for _, a in live}
    own_names = ROLE == 'handedit' and inputrole.edited_result(
        SRC
    )  # an edited result: its links have the earlier run's names, or a person's
    wrapper = {}
    for k in kids(st):
        if is_elem(k) and S(k) in ('Link', 'Index'):
            for g in kids(k):
                if is_objr(g):
                    wrapper[g.Obj.objgen] = k
    objr_home = {}  # annotation -> element inside the Document that already holds it
    for el, par in all_elems():
        if same(par, st):
            continue
        for g in kids(el):
            if is_objr(g):
                objr_home[g.Obj.objgen] = el

    def pt_all_keys(node, acc):
        if '/Nums' in node:
            acc += [int(node.Nums[j]) for j in range(0, len(node.Nums), 2)]
        for k in node.get('/Kids') or []:
            pt_all_keys(k, acc)
        return acc

    def add_struct_parent(a):
        """Give an annotation that has none a new ParentTree key (appended at the end of the number tree)."""
        key = max([int(st.get('/ParentTreeNextKey', 0))] + [k + 1 for k in pt_all_keys(st.ParentTree, [])])
        node = st.ParentTree
        path = [node]
        while '/Kids' in node and len(node.Kids):
            node = node.Kids[len(node.Kids) - 1]
            path.append(node)
        if '/Nums' not in node:
            node.Nums = pikepdf.Array()
        node.Nums.append(key)
        node.Nums.append(None)
        for n in path:
            if '/Limits' in n:
                n.Limits = pikepdf.Array([n.Limits[0], key])
        a.StructParent = key
        st.ParentTreeNextKey = key + 1

    def link_ancestor(el):
        for _ in range(5):
            if el is None or same(el, st) or is_container(el) or S(el) in ('Document', 'Div'):
                return None
            if mapped(S(el)) == 'Link' and not same(parent_of.get(el.objgen), st):
                return el
            el = parent_of.get(el.objgen)

    @guarded('link')
    def place(pno, a):
        chars = rect_chars(pno, a)
        pagechars = PL.pages[pno - 1].chars

        def rk(c):
            return (c.get('mcs'), c['mcid'])  # #166: a run is its stream and its MCID

        under = []
        for c in chars:
            if c.get('mcid') is not None and rk(c) not in under:
                under.append(rk(c))
        inside = {id(c) for c in chars}

        def whole_run(r):
            return all(id(c) in inside for c in pagechars if c.get('mcid') is not None and rk(c) == r)

        wholly = [r for r in under if whole_run(r)]
        if wholly:
            under = wholly
            text = ''.join(c['text'] for c in pagechars if c.get('mcid') is not None and rk(c) in wholly)
        else:
            text = ''.join(c['text'] for c in chars)
        to = dest_page(a)
        if own_names and linknames.stays(str(a.get('/Contents', '')), CITED.get(to, labels.get(to))):
            ok('links: the description in the edited PDF kept')  # the earlier run's, or one that a person wrote
        else:
            a.Contents = pikepdf.String(contents_for(pno, a, text, fix))
            ok('links: /Contents set')
            LINK_SAID.append((pno, a, text, fix))
        W = wrapper.get(a.objgen)
        if '/StructParent' not in a:
            add_struct_parent(a)
        home = next((h for h in (link_ancestor(run_owner(pno, r)) for r in under) if h is not None), None)
        if home is not None:
            ks = [k for k in kids(home) if not (is_objr(k) and k.Obj.objgen not in live_ids)]
            if not any(is_objr(k) and k.Obj.objgen == a.objgen for k in ks):
                ks.append(pikepdf.Dictionary(Type=pikepdf.Name('/OBJR'), Obj=a, Pg=pages[pno - 1].obj))
            set_kids(home, ks)
            pt_set_key(int(a.StructParent), home)
            if W is not None:
                set_kids(st, without(kids(st), W))
            prev = objr_home.get(a.objgen)  # another element inside the document held it too
            if prev is not None and not same(prev, home):
                set_kids(prev, [k for k in kids(prev) if not (is_objr(k) and k.Obj.objgen == a.objgen)])
            objr_home[a.objgen] = home
            ok('links: joined existing Link')
            return
        if W is None:
            h = objr_home.get(a.objgen)
            if h is not None and mapped(S(h)) == 'Link':
                pt_set_key(int(a.StructParent), h)
                ok('links: already tied to a Link inside the document')
                return
            W = new_elem('Link', st, [])
            pt_set_key(int(a.StructParent), W)
            ok('links: new Link element created')
        W.S = pikepdf.Name('/Link')
        tree_set(W, '/Pg', pages[pno - 1].obj)
        objr = pikepdf.Dictionary(Type=pikepdf.Name('/OBJR'), Obj=a, Pg=pages[pno - 1].obj)
        set_kids(st, without(kids(st), W))
        if under and not all(run_owner(pno, r) is not None for r in under):  # the link's text is not in the tag tree
            log['deferred'].append(
                {
                    'page': pno,
                    'what': 'link on text that is missing from the tag tree',
                    'why': f'tied to the nearest tagged text instead: "{excerpt(text)}"',
                }
            )
            under = []
        whole = bool(under) and all(whole_run(r) for r in under)
        if under:
            o = run_owner(pno, under[-1])
            if o is None:
                raise ValueError('no owner for MCID under link')
            same_owner = all(same(run_owner(pno, r), o) for r in under)
            fm, idxs, together = side_by_side(o, pno, under)
            if whole and same_owner and together:
                ks = kids(o)
                lo, hi = min(idxs), max(idxs)
                tree_set(W, '/K', pikepdf.Array(runs_into(W, o, pno, under, fm, idxs) + [objr]))
                dp = dest_page(a)
                if dp in NOTES and pno not in NOTES and S(o) != 'Reference':
                    R = new_elem('Reference', o, [W], pg=pno)
                    tree_set(W, '/P', R)
                    ks[lo : hi + 1] = [R]
                    ok('links: note reference wrapped')
                else:
                    tree_set(W, '/P', o)
                    ks[lo : hi + 1] = [W]
                    ok('links: wraps its text')
                set_kids(o, ks)
                parent_of[W.objgen] = o
                eff_pg[W.objgen] = pno
                return
            i = max(x for x in idxs if x is not None) if any(x is not None for x in idxs) else len(kids(o)) - 1
            tree_set(W, '/K', pikepdf.Array([objr]))
            tree_set(W, '/P', o)
            ks = kids(o)
            ks.insert(i + 1, W)
            set_kids(o, ks)
            parent_of[W.objgen] = o
            ok('links: placed after shared text')
            return
        H = float(PL.pages[pno - 1].height)
        x0, y0, x1, y1 = [float(v) for v in a.Rect]
        cy = H - (y0 + y1) / 2
        near = min(
            (c for c in pagechars if c.get('mcid') is not None and run_owner(pno, rk(c)) is not None),
            key=lambda c: abs(c['top'] - cy) + abs(c['x0'] - x0) / 10,
            default=None,
        )
        npg = pno
        if near is None:  # nothing tagged on this page: last tagged text before it, else first after
            for d in [x for k in range(1, len(pages)) for x in (-k, k)]:
                q = pno + d
                if not 1 <= q <= len(pages):
                    continue
                cs = [c for c in PL.pages[q - 1].chars if c.get('mcid') is not None and run_owner(q, rk(c)) is not None]
                if cs:
                    near, npg = (cs[-1] if d < 0 else cs[0]), q
                    break
            if near is None:
                raise ValueError('no tagged text in the document')
            log['deferred'].append(
                {'page': pno, 'what': 'link on a page with no tagged text', 'why': f'tied to tagged text on {PG(npg)}'}
            )
        o = run_owner(npg, rk(near))
        nf = form_of(npg, near.get('mcs')) if near.get('mcs') is not None else None
        i = mc_entry_index(o, npg, near['mcid'], nf.objgen if nf is not None else None)
        tree_set(W, '/K', pikepdf.Array([objr]))
        tree_set(W, '/P', o)
        ks = kids(o)
        ks.insert((i if i is not None else len(ks) - 1) + 1, W)
        set_kids(o, ks)
        parent_of[W.objgen] = o
        ok('links: placed beside nearest text')

    for pno, a in live:
        place(pno, a)
    stale = 0  # references to annotations that sit on no page: nothing to read
    for el, _ in all_elems():
        ks = kids(el)
        keep = [k for k in ks if not (is_objr(k) and k.Obj.objgen not in live_ids)]
        if len(keep) != len(ks):
            stale += len(ks) - len(keep)
            set_kids(el, keep)
    if stale:
        ok('links: references to off-page annotations removed', stale)
    reindex()
    for el, par in all_elems():
        if (
            S(el) == 'Reference'
            and not elem_text(el).strip()
            and kids(el)
            and all(
                is_elem(k) and S(k) == 'Link' and all(is_objr(g) and g.Obj.objgen not in live_ids for g in kids(k))
                for k in kids(el)
            )
        ):
            set_kids(par, without(kids(par), el))
            ok('links: dead Reference shell removed')
    reindex()
    describe_url_links(live)


URL_ONLY = re.compile(r'\s*(?:https?://|www\.)\S+\s*')
INLINE = listrule.INLINE - {'Annot'} | {'Note', 'Lbl'}
# Review 06 R2 as Patrick settled it (07): a URL that ended its sentence "where the remaining words only point to it" is
# listed for a person. The words that only point or fill in such a sentence; any other word (a name, "record", "license",
# a title) says where the link goes, and the sentence stays the description.
POINTING_ONLY = {
    'see',
    'at',
    'visit',
    'from',
    'via',
    'here',
    'for',
    'details',
    'detail',
    'more',
    'further',
    'information',
    'info',
    'please',
    'go',
    'to',
    'available',
    'online',
    'can',
    'be',
    'found',
    'is',
    'are',
    'also',
    'click',
    'and',
    'or',
    'the',
    'a',
    'an',
    'this',
    'link',
    'links',
    'website',
    'web',
    'site',
    'page',
    'on',
}


def whole_sentence(pno, blk, text):
    """blk's text with the paragraphs before it on this page while it starts inside a sentence, or inside a bracket that the one before opened: a
    tagger can cut one printed paragraph in two."""
    while blk.objgen in parent_of and (text.lstrip()[:1].islower() or re.match(r'[^()]{0,30}\)', text.lstrip())):
        ks = [k for k in kids(parent_of[blk.objgen]) if is_elem(k)]
        at = next((i for i, k in enumerate(ks) if same(k, blk)), 0)
        blk = next((k for k in reversed(ks[:at]) if elem_text(k).strip()), None)
        if blk is None or mapped(S(blk)) != 'P' or pages_of(blk) - {None} != {pno}:
            break
        was = elem_text(blk).rstrip()
        if not text.lstrip()[:1].islower() and was.count('(') <= was.count(')'):
            break
        text = was + ' ' + text
    return text


def licence_name(pno, a, el, blk, text, uri):
    """The licence's printed name for a link that says only a Creative Commons address, or None (lib/licencelinks.py). The link's description and its
    Link tag's alt text both have to be that address, or missing on the tag: a name that anyone gave stays."""
    if not licencelinks.ADDRESS.fullmatch(uri) or str(a.get('/Contents', '')).strip() != uri:
        return None
    if (
        not isinstance(el, pikepdf.Dictionary)
        or S(el) != 'Link'
        or any(link_target(k.Obj) != uri for k in kids(el) if is_objr(k))
    ):
        return None
    cs = PL.pages[pno - 1].chars
    rows = []
    for c in sorted(
        (c for c in cs if c['text'].strip()), key=lambda c: (c['top'], c['x0'])
    ):  # by line, and below in drawing order
        if rows and min(rows[-1][1], c['bottom']) - max(rows[-1][0], c['top']) > 0.3 * (c['bottom'] - c['top']):
            rows[-1][2].append(c)
        else:
            rows.append((c['top'], c['bottom'], [c]))
    by_line = '\n'.join(''.join(c['text'] for c in sorted(r[2], key=lambda c: c['x0'])) for r in rows)
    others = [
        str((x.get('/A') or {}).get('/URI', ''))
        for x in pages[pno - 1].obj.get('/Annots') or []
        if isinstance(x, pikepdf.Dictionary) and isinstance(x.get('/A', None), pikepdf.Dictionary)
    ]
    name = licencelinks.name(
        uri, whole_sentence(pno, blk, text) if text else '', [by_line, ''.join(c['text'] for c in cs)], others
    )
    return (
        name
        if name
        and ('/Alt' not in el or str(el.Alt).strip() in (uri, name) or is_placeholder(str(el.Alt)) or alt_goes(el))
        else None
    )


SENTENCE_OF = {}  # {a link's area: what review.md lists about its description that was only a URL}


def describe_url_links(live):
    """A link whose description is only a URL gets the book's own sentence around it, with the URL removed: no new words.
    In a caption the whole caption is used. If no words are left, the description stays and the link is listed for a
    person. A link address that looks broken (an unmatched closing bracket or trailing punctuation) is listed, not changed.
    A link to a Creative Commons licence takes the licence's name as the page prints it (licence_name)."""
    out = log.setdefault('link_descriptions', [])
    # 07 (the 19-book rerun): one reading per block. Pearl's 20 URL-only links share one 562,052-character Story, read
    # twice per link (text, then spaces from gaps): +16 s. This loop writes only the annotations' /Contents, which neither
    # elem_text nor elem_chars reads, so a block's text and gap text stay the same across its links.
    memo = {}
    for pno, a in live:
        act = a.get('/A')
        uri = str(act.get('/URI', '')) if act is not None and str(act.get('/S')) == '/URI' else ''
        if uri and (uri.count(')') > uri.count('(') or uri.count(']') > uri.count('[') or re.search(r'[.,;:]$', uri)):
            log.setdefault('link_addresses_suspect', []).append(
                {
                    'page': pno,
                    'uri': uri,
                    'why': 'the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken',
                }
            )
        cur = str(a.get('/Contents', ''))
        if not URL_ONLY.fullmatch(cur) and not (uri and cur.strip(' .,;:()') == uri.strip(' .,;:()')):
            continue
        el = None
        if '/StructParent' in a:
            r = nt_find(st.ParentTree, int(a.StructParent))
            el = r[0].Nums[r[1]] if r else None
        blk = el if isinstance(el, pikepdf.Dictionary) else None
        while blk is not None and blk.objgen in parent_of and mapped(S(blk)) in INLINE:
            blk = parent_of[blk.objgen]
        entry = SENTENCE_OF[a.objgen] = {'page': pno, 'url': uri or cur.strip(), 'description': None}
        if blk is not None and blk.objgen in parent_of and blk.objgen in memo:
            text = memo[blk.objgen]
        else:
            text = elem_text(blk) if blk is not None and blk.objgen in parent_of else ''
            if text:  # #223: a page that draws no spaces (words placed apart): spaces from gaps,
                gt = elem_gaptext(blk)  # taken only when they differ from the text in spacing alone (L-e)
                if len(gt.split()) > 2 * len(text.split()) and re.sub(r'\s+', '', gt) == re.sub(r'\s+', '', text):
                    text = gt
            if blk is not None and blk.objgen in parent_of:
                memo[blk.objgen] = text
        licence = licence_name(pno, a, el, blk, text, uri)
        if licence:
            a.Contents = pikepdf.String(licence)
            el.Alt = pikepdf.String(licence)
            entry.update(description=licence, how='licence')
            out.append(entry)
            ok('links: named by the licence printed beside them')
            continue
        printed = ''.join(c['text'] for c in rect_chars(pno, a))
        hit = None

        def trim(u):  # a closing bracket the URL has no opening for belongs to the sentence
            u = u.rstrip('.,;:')
            while u.endswith(')') and u.count(')') > u.count('('):
                u = u[:-1].rstrip('.,;:')
            return u

        for cand in sorted(
            {trim(re.sub(r'\s+', '', printed)), trim(uri), trim(cur.strip())} - {''}, key=len, reverse=True
        ):
            hit = re.search(
                r'[\s\u00ad\u2010-]*'.join(map(re.escape, cand)), text
            )  # the printed URL may break across lines
            if hit:
                break
        if hit is None:
            entry['why'] = 'the URL was not found in the text around the link'
            out.append(entry)
            continue
        t = text[: hit.start()] + '\x00' + text[hit.end() :]
        t = re.sub(r'\s+', ' ', t).strip()
        if mapped(S(blk)) != 'Caption':
            parts = re.split(
                r'(?<=[.!?])\s+(?=[A-Z\u00C0-\u024F\u201c"(\[]|\d{1,3}\.\s)', t
            )  # also before a note number
            t = next(p for p in parts if '\x00' in p)
        pre, post = t.split('\x00', 1)  # review 06 R2: the URL ended its sentence, and the words left only
        pre = re.sub(r'(?:https?://|www\.)\S+', '', pre).strip()  # point to it ("For details, see <url>."): no words
        if (
            not re.search(r'[^\W_]', post)
            and re.search(r'(?:\b(?:see|at|visit|from|via|here)|:)$', pre.rstrip(' ([<'), re.I)
            and all(w.lower() in POINTING_ONLY for w in re.findall(r'[^\W\d_]+', pre))
        ):  # 07: every word only points;
            # "LC record available at", "TRaNS: … DOI:" name where the link goes
            entry['why'] = 'the sentence around the URL only points to it; a person must write the description'
            out.append(entry)
            continue
        t = t.replace('\x00', '')
        t = re.sub(r'(?:https?://|www\.)\S+', '', t)  # other URLs in the same sentence: removed too, never rewritten
        t = re.sub(r'\(\s*\)|\[\s*\]|<\s*>', '', t)
        t = re.sub(r'\s+([.,;:!?)])', r'\1', re.sub(r'\s+', ' ', t)).strip()
        t = re.sub(r'([.,;:])[.,;:]+', r'\1', t).strip(' ,;:')
        t = re.sub(r'([.!?][\u201d"\u2019])[.,]', r'\1', t)
        t = re.sub(r'(?<=[.!?])\s+\d{1,3}\.$', '', t)  # the next note's number
        if not re.search(r'[^\W\d_]{2,}', t):
            entry['why'] = 'no words around the URL in its sentence; a person must write the description'
            out.append(entry)
            continue
        a.Contents = pikepdf.String(t)
        entry['description'] = t
        out.append(entry)
        ok('links: URL-only description replaced by the sentence around it')


# ================================================================== 8. reading order
def pages_of(n, pg=None, acc=None):
    acc = set() if acc is None else acc
    if isinstance(n, int):
        acc.add(pg)
        return acc
    if not isinstance(n, pikepdf.Dictionary):
        return acc
    t = str(n.get('/Type'))
    if t == '/MCR':
        acc.add(pidx[n.Pg.objgen] if '/Pg' in n else pg)
        return acc
    if t == '/OBJR':
        return acc
    pg = pidx[n.Pg.objgen] if '/Pg' in n else pg
    for k in kids(n):
        pages_of(k, pg, acc)
    return acc


def pp(n):
    return pages_of(n) - {None}


def containers():
    out, stack = [], [run.DOC]
    while stack:
        n = stack.pop()
        for k in kids(n):
            if is_elem(k) and is_container(k):
                out.append((k, n))
                stack.append(k)
    return out


def op_move_section(_spec):
    """Each section move in the order listed (one, or up to readorder.MAX_MOVES), each matched on the tree as the earlier
    ones left it. Where each went: log section_moves (report.py checks them against the review page's preview);
    section_move is the first, as before."""
    with kids_kept():
        _move_sections(readorder.moves(wo))


PLACED = set()  # #227: the sections a person chose a place for: the figure step leaves them there


def _move_sections(ms):
    F = None  # the reading order, read once and again after each move
    kept = {}  # a tag's pages, until the next move: every search reads the whole tree
    placed = [
        (tuple(x['pages']), x.get('before_page')) for x in latefig.review(wo)[2]
    ]  # #227: a person chose where it goes

    def pp(n):
        if n.objgen == (0, 0):
            return pages_of(n) - {None}
        if n.objgen not in kept:
            kept[n.objgen] = pages_of(n) - {None}
        return kept[n.objgen]

    for i, spec in enumerate(ms, 1):
        a, b = spec['pages']
        before = spec['before_page']
        tag = f'move {i} (PDF {a}–{b}): ' if len(ms) > 1 else ''
        sec, host = readorder.section_move(
            run.DOC,
            lambda n: [k for k in kids(n) if is_elem(k) and is_container(k)],
            lambda c: [min(pp(k)) for k in kids(c) if is_elem(k) and pp(k)],
            lambda c: (min(pp(c)), max(pp(c))) if pp(c) else None,
            a,
            b,
            before,
        )
        if len(sec) != 1 or host is None:
            reject('move_section', tag + plainwhy.section_why(len(sec), host is not None))
            log.setdefault('section_moves', []).append(None)
            continue
        s, spar = sec[0]
        to = None
        chosen = ((a, b), before) in placed
        if max(pp(s)) - min(pp(s)) < latefig.SMALL:  # #227: a small section never lands inside a sentence
            F = F or Flow()
            mine = _inside(F, s)
            at, now, why = figure_place(F, s)
            late = not chosen and now is not None and now > min(pp(s)) + 1
            covered = latefig.host(F.blocks, min(pp(s)), {b['id'] for b in mine})[0] is not None
            if late and covered and at is None:
                reject('move_section', tag + why)
                log.setdefault('section_moves', []).append(None)
                continue
            if late and at is not None:  # it goes back to its page as the figure step puts a figure there
                done = {'pages': [min(pp(s)), max(pp(s))], 'own_place': True}
                put_after(F, s, spar, at, min(pp(s)))
                kept.clear()
                host = at['par']
                hk = kids(host)
                i_ = next(x for x, k in enumerate(hk) if same(k, s))
                ok('order: section moved')
                done.update(
                    host=S(host),
                    host_pages=[min(pp(host)), max(pp(host))],
                    after_page=at['pages'][-1],
                    **_two_pages(at['el'], pp),
                    before_page=next((min(pp(k)) for k in hk[i_ + 1 :] if is_elem(k) and pp(k)), before),
                )
                log.setdefault('section_moves', []).append(done)
                log.setdefault('section_move', done)
                continue
            ids = {b['id'] for b in mine}
            tos = [k for k in kids(host) if is_elem(k) and pp(k) and min(pp(k)) >= before]
            for to in (
                [k for k in tos if min(pp(k)) <= before + 1] or tos[:1] if chosen else tos[:1]
            ):  # a person's page: its first place between two whole paragraphs
                z = next((b for b in _inside(F, to) if b['kind'] == 'text'), None)
                y = z and next(
                    (
                        b
                        for b in reversed(F.blocks[: z['at']])
                        if b['kind'] == 'text' and b['pages'] and b['id'] not in ids
                    ),
                    None,
                )
                cut = z and (latefig.runs_on(F.text(z)) or y and latefig.cut_short(F.text(y)))
                if not cut:
                    break
            if cut:
                reject('move_section', f'{tag}it would land inside a sentence')
                log.setdefault('section_moves', []).append(None)
                continue
            if late and y and y['pages'][-1] > max(pp(s)) + 1:
                reject('move_section', f'{tag}no place between two whole paragraphs at its page')
                log.setdefault('section_moves', []).append(None)
                continue
        set_kids(spar, without(kids(spar), s))
        hk = kids(host)
        j = next(
            i
            for i, k in enumerate(hk)
            if is_elem(k) and (same(k, to) if to is not None else pp(k) and min(pp(k)) >= before)
        )
        set_kids(host, hk[:j] + [s] + hk[j:])
        tree_set(s, '/P', host)
        ok('order: section moved')
        kept.clear()
        if F:
            F.read(spar, host)
        if chosen:
            PLACED.add(s.objgen)
        before_ = next((k for k in reversed(hk[:j]) if is_elem(k) and pp(k)), None)
        prev = max(pp(before_)) if before_ is not None else None
        done = {
            'pages': [min(pp(s)), max(pp(s))],
            'host': S(host),
            'host_pages': [min(pp(host)), max(pp(host))],
            'before_page': min(pp(hk[j])),
            'after_page': prev,
            **_two_pages(before_, pp),
        }
        log.setdefault('section_moves', []).append(done)
        log.setdefault('section_move', done)


def _two_pages(n, pp):
    """{'after_first': the first page of the paragraph that tag n ends with} when it goes on over a page (#227), for the report's words."""
    while n is not None and _boxes(n):
        n = next((k for k in reversed(kids(n)) if is_elem(k) and pp(k)), None)
    return {'after_first': min(pp(n))} if n is not None and mapped(S(n)) == 'P' and min(pp(n)) < max(pp(n)) else {}


def _figure_div(n):
    return 'Div' in (S(n), mapped(S(n))) and any(
        is_elem(k) and mapped(S(k)) in ('Figure', 'Table', 'Caption') for k in kids(n)
    )


def _boxes(n):
    return not _figure_div(n) and (S(n) == 'Document' or readorder.is_container(S(n), mapped(S(n))))


def _holds(el, types):
    return any(is_elem(k) and (mapped(S(k)) in types or _holds(k, types)) for k in kids(el))


def _own_text(el):
    return ''.join(
        _own_text(k) if is_elem(k) else elem_text_of(el, k)
        for k in kids(el)
        if not (is_elem(k) and mapped(S(k)) in ('Figure', 'Table', 'Caption'))
    )


def elem_text_of(el, k):
    r = run_of(k, eff_pg.get(el.objgen))
    return ''.join(c['text'] for c in RI.chars_at(*r)) if r and r[0] else ''


def left_a_table(el):
    return any(el.objgen in t['before'] or el.objgen in t['after'] for t in LEFT_TABLE.values())


def fig_kind(el):
    """latefig.kind of a tag: a figure or table (its caption and panel letters with it), a caption alone, or text."""
    m = mapped(S(el))
    if m in ('Figure', 'Table', 'Caption'):
        return latefig.kind(m, None)
    if left_a_table(el):
        return 'cap'  # a heading or paragraph that stood in the table: read with it
    if _boxes(el) or _figure_div(el):
        return (
            'text' if any(not is_elem(k) for k in kids(el)) else latefig.kind(m, str, [fig_kind(k) for k in kids(el)])
        )
    if _holds(el, ('Table',)):
        return 'fig'  # InDesign's paragraph around a table
    k = latefig.kind(m, lambda: _own_text(el))
    return 'fig' if k == 'cap' and _holds(el, ('Figure',)) else k


class Flow:
    """The tag tree as lib/latefig.py's blocks, in reading order, read again after each move. A block's pages and text are kept: a
    move changes neither."""

    def __init__(self):
        self.pages, self.texts, self.kinds, self.kept, self.edges = {}, {}, {}, {}, {}
        self.read()

    def lines(self, p, el=None):
        """[(x0, x1, y)]: the printed lines of one tag on a page, or of the page's text. A caption beside the text, a running head and
        words off the page don't say where the text begins. A wide gap (between two columns) ends a line."""
        if el is None:
            return [
                l
                for b in self.blocks
                if b['kind'] == 'text' and p in b['pages'] and self.kind(b['el']) == 'text'
                for l in self.lines(p, b['el'])
            ]
        cs, rows, out = [c for r in desc_runs(el, eff_pg.get(el.objgen)) if r[0] == p for c in RI.chars_at(*r)], [], []
        for c in sorted((c for c in cs if c['text'].strip() and c.get('upright', True)), key=lambda c: c['bottom']):
            if rows and rows[-1][1] - max(rows[-1][0], c['top']) > (c['bottom'] - c['top']) / 2:
                r = rows[-1]
                r[0], r[1] = min(r[0], c['top']), c['bottom']
                r[2].append(c)  # a raised note number is of its line
            else:
                rows.append([c['top'], c['bottom'], [c]])
        for _top, y, cs in rows:
            for i, c in enumerate(sorted(cs, key=lambda c: c['x0'])):
                if i and c['x0'] - out[-1][1] <= 1.5 * c['size']:
                    out[-1][1] = max(out[-1][1], c['x1'])
                else:
                    out.append([c['x0'], c['x1'], y])
        return out

    def edge(self, p):
        """(the left edges of the page's columns, how far the paragraphs around it set in their first line), or None: no clear edge."""
        if p not in self.edges:
            raw = lambda q: latefig.left_edge(self.lines(q)) if 1 <= q <= len(pages) else None
            ls = self.lines(p)
            x = latefig.left_edge(ls, (raw(p - 2), raw(p + 2)))
            self.edges[p] = None
            if x is not None:
                es, usual = latefig.columns(ls, x), collections.Counter()
                for b in self.blocks:
                    if (
                        b['kind'] != 'text'
                        or b['heading']
                        or b['list']
                        or not any(abs(q - p) <= 2 for q in b['pages'][:1])
                    ):
                        continue
                    own = self.lines(b['pages'][0], b['el'])
                    if len(own) > 1:
                        usual[round(own[0][0] - min(l[0] for l in own[1:]))] += 1
                self.edges[p] = es, next((d for d, _ in usual.most_common() if d > latefig.IN), 0)
        return self.edges[p]

    def inset(self, a, z):
        """lib/latefig.py's inset for the last lines of block a and the first ones of block z."""
        at = []
        for b, p in ((a, a['pages'][-1]), (z, z['pages'][0])):
            e, ls = self.edge(p), self.lines(p, b['el'])
            at.append(latefig.set_in(ls, e[0], len(b['pages']) == 1) if e and ls else None)
        return latefig.inset(*at, usual=(self.edge(a['pages'][-1]) or (0, 0))[1])

    def pp(self, n):
        if n.objgen not in self.pages:
            self.pages[n.objgen] = sorted(pages_of(n, eff_pg.get(n.objgen)) - {None})
        return self.pages[n.objgen]

    def kind(self, n):
        if n.objgen not in self.kinds:
            self.kinds[n.objgen] = fig_kind(n)
        return self.kinds[n.objgen]

    def text(self, b):
        """A block's words. A list has one line for each of its items (latefig.landing asks whether the last one is whole)."""
        if b['id'] not in self.texts:
            self.texts[b['id']] = (
                '\n'.join(elem_text(k).strip() for k in kids(b['el']) if is_elem(k))
                if b['list']
                else elem_text(b['el'])
            )
        return self.texts[b['id']]

    def what(self, n, rm):
        """None for a section, else what a block's own tag says. Kept by read(): a move changes only the two tags it names there."""
        if _boxes(n):
            return None
        h, seen = S(n), set()
        while h in rm and h not in seen:
            seen.add(h)
            h = rm[h]
        m = mapped(S(n))
        f = m in ('Figure', 'Table', 'Caption') or _figure_div(n) or m == 'P' and _holds(n, ('Table',))
        return {
            'pages': self.pp(n),
            'kind': 'fig' if f else 'cap' if left_a_table(n) else 'text',
            'heading': bool(re.fullmatch(r'H[1-6]?|Title', h)),
            'list': m in ('L', 'TOC', 'Index'),
            'style': S(n),
        }

    def read(self, *changed):
        for c in changed:  # what is kept of the two tags and of the sections around them is read again
            while is_elem(c) and c.objgen != (0, 0):
                for d in (self.kept, self.pages, self.kinds):
                    d.pop(c.objgen, None)
                if same(c, run.DOC) or '/P' not in c:
                    break
                c = c.P
        self.blocks, stack, rm = (
            [],
            [(run.DOC, None, ())],
            _rm(),
        )  # the role map as it is now: mapped() doesn't know the styles the AI made headings
        while stack:
            n, par, path = stack.pop()
            i = getattr(n, 'objgen', None)
            if i not in self.kept or i == (0, 0):
                if not is_elem(n):
                    continue
                self.kept[i] = self.what(n, rm)
            w = self.kept[i]
            if w is None:
                stack += [(k, n, path + (i,)) for k in reversed(kids(n))]
            else:
                self.blocks.append({'id': i, 'el': n, 'par': par, 'path': path, 'at': len(self.blocks), **w})
        for i, b in enumerate(self.blocks):  # a paragraph beside a figure that begins "Figure 3" is its caption
            if (
                b['kind'] == 'text'
                and any(
                    0 <= j < len(self.blocks)
                    and self.blocks[j]['kind'] == 'fig'
                    and self.blocks[j]['par'].objgen == b['par'].objgen
                    for j in (i - 1, i + 1)
                )
                and latefig.named(self.text(b))
            ):
                b['kind'] = 'cap'


def figure_units(F):
    """The figures, tables and captions that may be read away from their page, in reading order: (tag, its parent, kind). A section of
    at most latefig.SMALL pages with nothing else in it, whole; its one tag when it holds only that; or a figure that stands alone."""
    out, stack = [], [(run.DOC, None)]
    while stack:
        n, par = stack.pop()
        if not is_elem(n):
            continue
        if (
            _boxes(n)
            and par is not None
            and F.pp(n)
            and F.pp(n)[-1] - F.pp(n)[0] < latefig.SMALL
            and F.kind(n) in ('fig', 'cap')
        ):
            while _boxes(n) and len(kids(n)) == 1:
                n, par = kids(n)[0], n
            out.append((n, par, F.kind(n)))
        elif _boxes(n):
            for k in reversed(kids(n)):
                stack.append((k, n))
        elif S(n) == 'Div' and any(is_elem(k) and S(k) == 'Figure' for k in kids(n)):
            out.append((n, par, 'fig'))  # as before: with other text too
        elif (
            F.pp(n)
            and F.pp(n)[-1] - F.pp(n)[0] < latefig.SMALL
            and (mapped(S(n)) in latefig.FIGURES or _figure_div(n) or _holds(n, ('Table',)))
            and F.kind(n) == 'fig'
        ):
            out.append((n, par, 'fig'))
    return out


def own_captions(F, U):
    """The captions that stand directly beside the lone figures of U, or beside such a caption: (tag, its parent, 'own')."""
    have, out = {n.objgen for n, *_ in U}, []
    for n, par, kd in U:
        if kd != 'fig' or _boxes(n) or not F.pp(n):
            continue
        ks = kids(par)
        i = next((x for x, k in enumerate(ks) if same(k, n)), None)
        for by in (1, -1):
            j = i + by
            while 0 <= j < len(ks) and is_elem(ks[j]) and F.pp(ks[j])[:1] == F.pp(n)[:1]:
                k = ks[j]
                j += by
                if k.objgen in have or left_a_table(k):
                    continue  # what left the table comes along by itself (bring_what_left)
                if _boxes(k) or mapped(S(k)) != 'Caption' and not latefig.named(elem_text(k)):
                    break
                have.add(k.objgen)
                out.append((k, par, 'own'))
    return out


def _inside(F, n):
    return [b for b in F.blocks if b['id'] == n.objgen or n.objgen in b['path']]


def page_text_beside(F, n, par):
    """The text read just before or just after a figure, in the same section, is of the figure's own page."""
    ids = [b['id'] for b in _inside(F, n)]
    row = [
        b
        for b in F.blocks
        if b['path'] and b['path'][-1] == par.objgen and b['pages'] and (b['kind'] == 'text' or b['id'] in ids)
    ]
    at = [i for i, b in enumerate(row) if b['id'] in ids]
    return bool(at) and any(0 <= i < len(row) and F.pp(n)[0] in row[i]['pages'] for i in (at[0] - 1, at[-1] + 1))


CHAPTER_OVER = (
    'the text of its chapter ends near its page, and only a figure read after later text of its own chapter is moved'
)


def read_past(F: Any, n: pikepdf.Dictionary) -> int | None:
    """The last page of the text read between a figure's own section and the figure, or None: a figure of a chapter's last pages, read after a later
    chapter. Nothing of its own section says that it is late, so figure_place(), asked just before, finds no move."""
    mine = _inside(F, n)
    aside = {block['id'] for block in mine} | MOVED_TEXT.keys()
    at = mine[0]['at']
    own = max((block['at'] for block in F.host or () if block['at'] < at), default=None)
    if own is None:
        return None
    between = [
        block
        for block in F.blocks[own + 1 : at]
        if block['kind'] == 'text' and block['pages'] and block['id'] not in aside
    ]
    return max((block['pages'][-1] for block in between), default=None)


def figure_place(F, n):
    """(the block a figure is put after, the last page read before it now, None) or (None, that page, why): lib/latefig.py's rule."""
    mine = _inside(F, n)
    ids = {b['id'] for b in mine} | MOVED_TEXT.keys()
    at = mine[0]['at']
    fp = F.pp(n)[0]  # a text a person placed: the figure is placed as if it weren't there
    d, why = latefig.host(F.blocks, fp, ids)
    F.host = d
    now = max(
        (b['pages'][-1] for b in d or F.blocks if b['at'] < at and b['pages'] and b['kind'] == 'text'), default=None
    )
    if d is None:
        return None, now, why
    a, why = latefig.landing(F.blocks, d, fp, F.text, ids, F.inset)
    return a, now, why


def put_after(F, n, par, a, fp):
    """Tag n moved to read after block a, after the figures of its page or an earlier one already there. Sections left empty go."""
    set_kids(par, without(kids(par), n))
    tp = a['par']
    tk = kids(tp)
    j = next(x for x, k in enumerate(tk) if same(k, a['el'])) + 1
    while (
        j < len(tk)
        and is_elem(tk[j])
        and F.pp(tk[j])
        and F.pp(tk[j])[0] <= fp
        and (F.kind(tk[j]) != 'text' or _figure_div(tk[j]))
    ):
        j += 1
    set_kids(tp, tk[:j] + [n] + tk[j:])
    tree_set(n, '/P', tp)
    _drop_empty(par)
    F.read(par, tp)


def put_first(F, n, par, fp):
    """Tag n moved to the start of the book, with its section when it is alone there, after the figures of an earlier page."""
    while not same(par, run.DOC) and len(kids(par)) == 1:
        n, par = par, par.P
    set_kids(par, without(kids(par), n))
    tk = kids(run.DOC)
    j = 0
    while j < len(tk) and is_elem(tk[j]) and F.pp(tk[j]) and F.pp(tk[j])[-1] <= fp:
        j += 1
    set_kids(run.DOC, tk[:j] + [n] + tk[j:])
    tree_set(n, '/P', run.DOC)
    _drop_empty(par)
    F.read(par, run.DOC)


def put_beside(F, c, par, n, tp, after):
    """Caption c moved right after its figure n, in tp, or right before it."""
    set_kids(par, without(kids(par), c))
    tk = kids(tp)
    j = next(x for x, k in enumerate(tk) if same(k, n)) + bool(after)
    set_kids(tp, tk[:j] + [c] + tk[j:])
    tree_set(c, '/P', tp)
    _drop_empty(par)
    F.read(par, tp)


def bring_what_left(F, n, par):
    """The headings and paragraphs that left table n in this run and stood beside it in par: beside it again, in the same order."""
    left = LEFT_TABLE.get(n.objgen) or {}
    for side, after in (('before', False), ('after', True)):
        ks = [k for k in kids(par) if is_elem(k) and k.objgen in left.get(side, ())]
        for c in reversed(ks) if after else ks:
            put_beside(F, c, par, n, n.P, after)


def _drop_empty(c):
    while _boxes(c) and not same(c, run.DOC) and not kids(c):
        up = c.P
        set_kids(up, without(kids(up), c))
        c = up


def _mark(n):
    """The tag a move is known by, for a person's choice to leave it: the first figure, table or caption tag in it, else the tag itself."""
    stack = [n]
    while stack:
        k = stack.pop()
        if mapped(S(k)) in ('Figure', 'Table', 'Caption'):
            return k
        stack += [x for x in reversed(kids(k)) if is_elem(x)]
    return n


def _name(n):
    """What its caption calls a figure or table ("Figure 8.1"), or None."""
    stack = [n]
    while stack:
        k = stack.pop()
        m = mapped(S(k))
        t = latefig.label(elem_gaptext(k).strip()) if m not in ('Figure', 'Table') and not _boxes(k) else None
        if t:
            return t
        stack += [x for x in reversed(kids(k)) if is_elem(x) and mapped(S(x)) not in ('TR', 'THead', 'TBody', 'TFoot')]
    left = LEFT_TABLE.get(n.objgen) or {
        'before': [],
        'after': [],
    }  # a caption the AI made a heading, beside its table now
    return (
        next(
            (
                t
                for k in kids(n.P)
                if is_elem(k) and k.objgen in left['before'] + left['after']
                for t in [_name(k)]
                if t
            ),
            None,
        )
        if left['before'] or left['after']
        else None
    )


def _cut(t, end=False, n=60):
    """The first n characters of a text, or its last ones, in whole words."""
    t = ' '.join(t.split())
    if len(t) <= n:
        return t
    return '…' + t[-n:].split(' ', 1)[-1] if end else t[:n].rsplit(' ', 1)[0] + '…'


def _drawn_box(el, p):
    """box_of with the lines and shapes of a drawing: a map or a chart is often nothing else."""
    rs = {(sk, m) for q, sk, m in desc_runs(el, eff_pg.get(el.objgen)) if q == p}
    b = [box_of(el, p)]
    with pdfplumber.open(READ, pages=[p]) as one:  # PL keeps no lines or shapes
        pg = one.pages[0]
        b += [
            (o['x0'], o['top'], o['x1'], o['bottom'])
            for o in pg.rects + pg.lines + pg.curves
            if (o.get('mcs'), o.get('mcid')) in rs
        ]
    b = [x for x in b if x]
    return (min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)) if b else None


def _printed_beside(c, els, p):
    """Note c is printed directly above or below one of the tags els on page p: at most three of its lines away, and over or under it."""
    b = box_of(c, p)
    size = max((x['size'] for r in desc_runs(c, eff_pg.get(c.objgen)) if r[0] == p for x in RI.chars_at(*r)), default=0)
    for e in els:
        f = _drawn_box(e, p)
        if (
            b
            and f
            and min(b[2], f[2]) > max(b[0], f[0])
            and max(b[1] - f[3], f[1] - b[3]) <= 3.6 * size
            and (b[1] >= f[3] - size or b[3] <= f[1] + size)
        ):
            return True
    return False


# ---- #227 (row 14): text that is read far after its page, and the place a person gives it (lib/latetext.py has the rules)
class _Late:
    """The reading order as lib/latetext.py's blocks, and what it asks of a tag. A caption, or a paragraph that only holds a figure's words, is no text
    of its own: the figure step places it."""

    def __init__(self):
        reindex()
        self.F = Flow()
        self.kept = {}
        self.read()

    def read(self):
        self.blocks = [
            {
                **b,
                'kind': 'cap' if b['kind'] == 'text' and self.F.kind(b['el']) != 'text' else b['kind'],
                'note': mapped(S(b['el'])) == 'Note',
            }
            for b in self.F.blocks
        ]
        self.by = {b['id']: b for b in self.blocks}
        self.tags = {b['id']: b['el'] for b in self.blocks}
        for b in (
            self.blocks
        ):  # and the sections around them: a tag that stands in a list, a table or a note is none of these
            n = b['par']
            while is_elem(n) and n.objgen not in self.tags and not same(n, run.DOC):
                self.tags[n.objgen] = n
                n = n.P

    def text(self, b):
        return self.F.text(b)

    def words(self, el):
        return ''.join(c['text'] for r in desc_runs(el, eff_pg.get(el.objgen)) if r[0] for c in RI.chars_at(*r))

    def ref(self, el):
        """lib/latetext.py's ref of a tag. Kept: a move changes neither its words nor its place on the page."""
        og = el.objgen
        if og not in self.kept:
            ps = self.F.pp(el)
            b = box_of(el, ps[0]) if ps else None
            self.kept[og] = {
                **latetext.ref(
                    S(el),
                    ps[0] if ps else None,
                    b and b[1],
                    self.words(el),
                    f'{og[0]} {og[1]}' if og in INPUT_TAGS else None,
                ),
                'text': latetext.cut(
                    elem_gaptext(el)
                    if not _boxes(el)
                    else ' '.join(elem_gaptext(b_['el']) for b_ in _inside(self.F, el))
                ),
            }
        return self.kept[og]

    def find(self, r):
        """The one tag a ref names, a block of text or a section with a page. None: it is gone, changed, or inside a list, a table or a note."""
        if r.get('obj'):
            els = [e for og, e in self.tags.items() if og in INPUT_TAGS and f'{og[0]} {og[1]}' == r['obj']]
        else:
            els = [
                e
                for og, e in self.tags.items()
                if og not in INPUT_TAGS and S(e) == r['type'] and self.F.pp(e)[:1] == [r['page']]
            ]
        i = latetext.found(r, [self.ref(e) for e in els])
        return None if i is None else els[i]


def _late_offers():
    """The texts read too late, with the places a person can choose from (written into the log, for the review page)."""
    T = _Late()
    out = []
    got = latetext.late(T.blocks)
    away = {b['id'] for g, _ in got for b in g}
    for g, reach in got:
        tops = [t for t, _ in latetext.whole(T.blocks, g)]
        parts = _side_by_side([T.tags[t] for t in tops])
        for els in parts:
            mine = {b['id'] for e in els for b in _inside(T.F, e)}
            bs = [b for b in T.blocks if b['id'] in mine and b['pages']]
            tx = [b for b in bs if b['kind'] == 'text']
            if not tx:
                continue
            p = min(b['pages'][0] for b in bs)
            say = tx[0]
            box = box_of_all(els, p)
            sp = latetext.spots(T.blocks, mine, p, T.text, away)
            at = latetext.nearest(sp, box, [box_of(b['el'], p) if p in b['pages'] else None for _, b in sp])
            places = []
            for i, (side, b) in enumerate(sp):
                n = _outermost(b['el'], b['par'], side)
                t = elem_gaptext(b['el'])
                m = mapped(S(b['el']))
                places.append(
                    {
                        'id': f'p{i + 1}',
                        'side': side,
                        'page': b['pages'][-1 if side == 'after' else 0],
                        'kind': 'heading'
                        if b['heading']
                        else 'table'
                        if m == 'Table' or b['kind'] == 'fig' and _holds(b['el'], ('Table',))
                        else {'fig': 'figure', 'cap': 'caption'}.get(b['kind'], 'text'),
                        'words': latetext.cut(t, 60, side == 'after' and not b['heading']),
                        'next_to': T.ref(n),
                    }
                )
            r = [T.ref(e) for e in els]
            id_ = f'{r[0]["page"]}-{r[0]["sum"]}'
            same_ = sum(x['id'].startswith(id_) for x in out)  # the same words twice on a page: two texts
            out.append(
                {
                    'id': f'{id_}-{same_ + 1}' if same_ else id_,
                    'page': p,
                    'label': labels.get(p),
                    'after_page': reach,
                    'text': latetext.cut(T.text(say)),
                    'ends': latetext.cut(T.text(tx[-1]), 60, True) if len(tx) > 1 else None,
                    'paragraphs': len(tx),
                    'tags': r,
                    'box': [round(x, 1) for x in box] if box else None,
                    'places': places,
                    'suggested': places[at]['id'] if at is not None else None,
                }
            )
    return out


def _side_by_side(els):
    """These tags as groups that stand next to each other in one section (an empty tag between two of them is no gap)."""
    out = []
    for e in els:
        if out and same(out[-1][-1].P, e.P):
            ks = kids(e.P)
            a, z = (next(i for i, k in enumerate(ks) if same(k, x)) for x in (out[-1][-1], e))
            if all(is_elem(k) and not pp(k) for k in ks[min(a, z) + 1 : max(a, z)]):
                out[-1].append(e)
                continue
        out.append([e])
    return out


def _outermost(el, par, side):
    """The tag a text is placed beside: the Div that el ends (or begins), when it stands in one, so that no text goes into the Divs of a table's cells."""
    while (
        'Div' in (S(par), mapped(S(par)))
        and not same(par, run.DOC)
        and _boxes(par)
        and same([k for k in kids(par) if not is_elem(k) or pp(k)][-1 if side == 'after' else 0], el)
    ):
        el, par = par, par.P
    return el


def _lang_above(el):
    while is_elem(el) and '/Lang' not in el and el.objgen in parent_of:
        el = parent_of[el.objgen]
    return str(el.Lang) if is_elem(el) and '/Lang' in el else str(pdf.Root.get('/Lang', ''))


MOVED_TEXT = {}  # the blocks of a text a person moved: the back matter step never takes them for its entries (_bm_collect)


def op_move_text(spec):
    """#227 (row 14): each text that a person gave a place (work order key move_text) is read there: one tag, or tags that stand next to each other, whole
    and in their order. Everything is asked before anything is written; one that can't be moved stays as it is and is listed. After the section moves,
    so that a section's move takes no text back, and before the figure step, which may put a figure of the page beside it."""
    with kids_kept():
        log[latetext.LOG] = (
            _late_offers()
        )  # for the review page, before the moves: the same offers whatever the person chose. In both kinds of trial run, and in a run's own apply, which review/core.py's keep_trial() takes for one
        good, bad = latetext.asked({latetext.KEY: spec})
        for m in bad:
            reject('move_text', 'the entry is not a choice from the review page')
        if not good:
            return
        T = _Late()
        todo, taken = [], set()
        for m in good:
            why, els = None, [T.find(r) for r in m['tags']]
            n = T.find(m['to']['next_to'])
            mine = {b['id'] for e in els if e is not None for b in _inside(T.F, e)}
            held = lambda r: any(
                f'{og[0]} {og[1]}' == r.get('obj') for og in eff_pg if og in INPUT_TAGS and og not in T.tags
            )  # there, but in a list, a table or a note
            if None in els or not mine:
                why = latetext.INSIDE if any(e is None and held(r) for e, r in zip(els, m['tags'])) else latetext.GONE
            elif n is None:
                why = latetext.PLACE_INSIDE if held(m['to']['next_to']) else latetext.NO_PLACE
            elif len(_side_by_side(els)) != 1:
                why = latetext.APART
            elif not all(_boxes(e.P) for e in (*els, n)) or any(e.objgen in IN_TABLE for e in els):
                why = latetext.INSIDE
            elif mine & taken:
                why = latetext.TWICE
            elif {b['id'] for b in _inside(T.F, n)} & mine:
                why = latetext.SELF
            if why:
                reject(f'move_text PDF {m["page"]}', why)
                continue
            taken |= mine
            todo.append((m, els, n, mine))
        for x in list(todo):
            m, els, n, mine = x
            at = _inside(T.F, n)
            i = at[-1]['at'] + 1 if m['to']['side'] == 'after' else at[0]['at']
            read = lambda bs: next((b for b in bs if b['kind'] == 'text' and b['pages'] and b['id'] not in taken), None)
            why = (
                latetext.BOTH
                if {b['id'] for b in at} & taken
                else latetext.SENTENCE
                if latetext.in_sentence(read(reversed(T.blocks[:i])), read(T.blocks[i:]), T.text)
                else None
            )
            if why:
                reject(f'move_text PDF {m["page"]}', why)
                todo.remove(x)
        put = {}  # the last text put after a tag: the next one for the same place is read after it
        for m, els, n, mine in sorted(todo, key=lambda x: min(T.by[i]['at'] for i in x[3])):
            par, tp, side = els[0].P, n.P, m['to']['side']
            was = max(
                (
                    b['pages'][-1]
                    for b in T.blocks[: min(T.by[i]['at'] for i in mine)]
                    if b['pages'] and b['kind'] == 'text' and b['id'] not in mine
                ),
                default=None,
            )
            for e in els:  # its page and its language may come from the section it leaves
                epg, la = eff_pg.get(e.objgen), _lang_above(e)
                if '/Pg' not in e and epg:
                    tree_set(e, '/Pg', pages[epg - 1].obj)
                if '/Lang' not in e and la != _lang_above(tp):
                    e.Lang = pikepdf.String(la)
            ids = {e.objgen for e in els}
            set_kids(par, [k for k in kids(par) if not (is_elem(k) and k.objgen in ids)])
            ks = kids(tp)
            j = next(i for i, k in enumerate(ks) if same(k, put.get((n.objgen, side), n))) + (side == 'after')
            set_kids(tp, ks[:j] + els + ks[j:])
            for e in els:
                tree_set(e, '/P', tp)
            if side == 'after':
                put[(n.objgen, side)] = els[-1]
            _drop_empty(par)
            T.F.read(par, tp)
            reindex()
            for e in els:
                PLACED.add(e.objgen)
                MOVED_TEXT.update({b['id']: b['el'] for b in _inside(T.F, e)})
            ok('order: text moved to the place a person chose')
            r = m['to']['next_to']
            log.setdefault(latetext.DONE, []).append(
                {
                    'id': m.get('id'),
                    'page': m['page'],
                    'label': labels.get(m['page']),
                    'text': m.get('text') or els and T.ref(els[0])['text'],
                    'tags': len(els),
                    'was_after_page': was,
                    'side': side,
                    'next_to': {
                        'page': T.F.pp(n)[-1 if side == 'after' else 0],
                        'text': latetext.cut(r.get('text') or ''),
                        'type': S(n),
                    },
                    'by': m['by'],
                    **{k: m[k] for k in ('on', 'session') if m.get(k)},
                    '_els': els,
                    '_n': n,
                }
            )


def _check_text_moves():
    """After the figure step: each moved text still stands next to the tag the person chose, with nothing but figures, tables, captions and other moved text
    between them. The marked text it is read next to, of any type, is written into the log, for verify.py to find again in the finished PDF."""
    ms = [
        (m, m.pop('_els'), m.pop('_n')) for m in log.get(latetext.DONE) or [] if '_els' in m
    ]  # tags: out of the log before anything can fail
    if not ms:
        return
    T = _Late()

    def areas(b):
        out = []
        for p, sk, k in desc_runs(b['el'], eff_pg.get(b['id'])):
            cs = RI.chars_at(p, sk, k) if p else []
            if any(c['text'].strip() for c in cs):
                out.append(
                    [
                        p,
                        *(
                            round(f(c[k_] for c in cs), 1)
                            for f, k_ in ((min, 'x0'), (min, 'top'), (max, 'x1'), (max, 'bottom'))
                        ),
                    ]
                )
        return out

    for m, els, n in ms:
        after = m['side'] == 'after'
        mine = {b['id'] for e in els for b in _inside(T.F, e)}
        own = [b for b in T.blocks if b['id'] in mine]
        at = [i for i, b in enumerate(T.blocks) if b['id'] in mine]
        to = [b['at'] for b in _inside(T.F, n)]
        gap = T.blocks[to[-1] + 1 : at[0]] if after else T.blocks[at[-1] + 1 : to[0]]
        if (
            not at
            or not to
            or (to[-1] > at[0] if after else at[-1] > to[0])
            or any(b['kind'] == 'text' and b['pages'] and b['id'] not in MOVED_TEXT for b in gap)
        ):
            reject(
                f'move_text PDF {m["page"]}', 'after the later steps it was not next to the text that the person chose'
            )
            continue
        near = next(
            (
                b
                for b in (reversed(T.blocks) if after else T.blocks)
                if b['id'] not in MOVED_TEXT and areas(b) and (b['at'] < at[0] if after else b['at'] > at[-1])
            ),
            None,
        )
        between = [
            {
                'kind': 'table'
                if mapped(S(b['el'])) == 'Table' or _holds(b['el'], ('Table',))
                else 'caption'
                if b['kind'] == 'cap'
                else 'figure',
                'pages': b['pages'],
            }
            for b in gap
            if b['pages'] and b['id'] not in MOVED_TEXT
        ]
        others = [
            o['page']
            for o, es, _n in ms
            if o is not m and {b['id'] for e in es for b in _inside(T.F, e)} & {b['id'] for b in gap}
        ]
        if between or others:
            m['between'] = between + [
                {'kind': 'moved text', 'pages': [p]} for p in others
            ]  # for the report: what is read between the two
        m['check'] = {
            'side': m['side'],
            'mine': [a for b in own for a in areas(b)],
            'beside': near and areas(near)[-1 if after else 0],
        }


def op_fix_figure_order(_spec):
    """Figures and tables read away from their page go back to it (lib/latefig.py says where, or why not), but for the ones a person
    left where they are (work order key figures_stay). The step before this rule took the last block before the first one of a later
    page, whatever section it stood in: still used for a figure's Div when the rule finds no section for its page."""
    with kids_kept():
        F = Flow()
        U = figure_units(F)
        gone, moved, stay = set(), [], {}
        first = lambda n: min((b['at'] for b in _inside(F, n)), default=0)
        if own := own_captions(F, U):
            U = sorted(U + own, key=lambda u: first(u[0]))
        ends = [[f([b['at'] for b in _inside(F, n)], default=0) for f in (min, max)] for n, *_ in U]

        def touch(i, j):
            return not any(
                b['kind'] == 'text' for b in F0[ends[min(i, j)][1] + 1 : ends[max(i, j)][0]]
            )  # as the book was read before any move

        F0 = F.blocks
        of, row_ = {}, []  # {a caption: its figure}, in each row of figures and captions of one page
        what = (
            lambda i: 'fig'
            if U[i][2] == 'fig'
            else 'cap'
            if latefig.label(_own_text(U[i][0]).strip())
            or not latefig.named(_own_text(U[i][0]))
            and mapped(S(_mark(U[i][0]))) == 'Caption'
            else 'note'
        )
        for i in range(len(U) + 1):
            if row_ and (i == len(U) or F.pp(U[i][0])[:1] != F.pp(U[i - 1][0])[:1] or not touch(i - 1, i)):
                of.update({row_[c]: row_[f] for c, f in latefig.pairs([what(x) for x in row_]).items()})
                row_ = []
            row_.append(i)
        shown, refused, chosen_ = latefig.review(wo)
        seen = None if shown is None else set()
        if (
            shown
        ):  # the moves the review page listed: by their tags, else by the page when it has no more units than rows left
            by = {}
            for i, (n, _, kd) in enumerate(U):
                if kd != 'own' and F.pp(n):
                    by.setdefault(F.pp(n)[0], []).append(i)
            for p, us in by.items():
                rows = [r['obj'] for r in shown if r['page'] == p]
                hit = [i for i in us if '%d %d' % _mark(U[i][0]).objgen in rows]
                rest = [i for i in us if i not in hit and U[i][2] == 'fig']
                seen.update(hit)
                seen.update(rest if len(rest) <= len(rows) - len(hit) else [])
                if seen & set(us):
                    seen.update(i for i in us if U[i][2] == 'cap')  # a caption goes with the figure of its page
        for r in latefig.stays(wo):  # by its tag, else the one figure of that page
            on = [i for i, (n, _, kd) in enumerate(U) if kd != 'own' and F.pp(n)[:1] == [r['page']]]
            it = [i for i in on if '%d %d' % _mark(U[i][0]).objgen == r['obj']] or on
            if len(it) == 1:
                stay[it[0]] = r
            else:
                reject(f'figures_stay PDF {r["page"]}', 'the figure to leave where it is was not found')

        def left(i, fp, was):
            if (
                i not in stay
            ):  # after a review, only what its page listed is moved: any other one stays, and the report names it
                if seen is not None and i in seen:
                    return False
                r, own_ = (
                    next((x for x in xs if x['pages'][0] <= fp <= x['pages'][1]), None) for xs in (refused, chosen_)
                )
                if r is None and own_ is None and seen is None:
                    return False
                log.setdefault('figures_left', []).append(
                    {
                        'page': fp,
                        'label': labels.get(fp),
                        'after_page': was,
                        'name': _name(U[i][0]),
                        'reviewed': True,
                        **({'refused': True, 'by': r.get('by'), 'session': r.get('session')} if r else {}),
                        'why': 'its move was rejected'
                        if r
                        else 'it could not be moved to the place that a person chose'
                        if own_
                        else 'the review page did not list it, because another decision changed it',
                    }
                )
                return True
            log.setdefault('figures_kept', []).append(
                {
                    'page': fp,
                    'label': labels.get(fp),
                    'after_page': was,
                    'name': _name(U[i][0]),
                    'by': stay[i].get('by'),
                    'session': stay[i].get('session'),
                }
            )
            return True

        def note_move(n, row):
            moved.append((n, row))
            log.setdefault('figure_moves', []).append(row)

        for i, (n, par, kd) in enumerate(U):
            if kd != 'fig' or not F.pp(n):
                continue
            fp = F.pp(n)[0]
            at = _inside(F, n)[0]['at']
            old = S(n) == 'Div'
            prev = next((b['pages'] for b in reversed(F.blocks[:at]) if b['pages']), [fp])
            was = prev[-1]
            a, now, why = figure_place(F, n)
            late = now is not None and now > fp + 1
            if PLACED & {o for b in _inside(F, n) for o in b['path'] + (b['id'],)}:
                continue
            if not (late or old and was > fp + 1):
                past = read_past(F, n)
                if past and past > fp + 1 and not (i in stay and left(i, fp, past)):
                    why_left = (
                        'it stands beside other text of its page' if page_text_beside(F, n, par) else CHAPTER_OVER
                    )
                    log.setdefault('figures_left', []).append(
                        {'page': fp, 'label': labels.get(fp), 'after_page': past, 'why': why_left}
                    )
                continue
            if page_text_beside(F, n, par):  # a boxed text with its own figure: the two stay together
                if late:
                    log.setdefault('figures_left', []).append(
                        {
                            'page': fp,
                            'label': labels.get(fp),
                            'after_page': max(was, now),
                            'why': 'it stands beside other text of its page',
                        }
                    )
                continue
            if (
                a is not None
                and at
                and not any(b['kind'] == 'text' for b in F.blocks[min(a['at'], at) + 1 : max(a['at'], at)])
                and a['at'] < at
            ):
                continue  # it stands there now
            how = None
            if (
                a is None
                and late
                and not any(b['pages'] and b['pages'][0] <= fp for b in F.blocks if b['kind'] != 'fig')
            ):  # a cover: no text on or before its page
                if left(i, fp, max(was, now)):
                    continue
                put_first(F, n, par, fp)
                bring_what_left(F, n, par)
                ok('order: figure moved to its page')
                note_move(
                    n,
                    {
                        'page': fp,
                        'label': labels.get(fp),
                        'was_after_page': max(was, now),
                        'now_after_page': None,
                        'first': True,
                    },
                )
                continue
            if a is None and old and was > fp + 1:
                for b in F.blocks:
                    if b['id'] == n.objgen or not b['pages']:
                        continue
                    if b['pages'][0] <= fp and b['kind'] != 'fig':
                        a = b
                    if b['pages'][0] > fp:
                        break
                how = why
            if a is None:
                if late:
                    log.setdefault('figures_left', []).append(
                        {'page': fp, 'label': labels.get(fp), 'after_page': max(was, now or 0), 'why': why}
                    )
                if old and was > fp + 1:
                    reject(f'figure order {PG(fp)}', 'no target block')
                continue
            row = {
                'page': fp,
                'label': labels.get(fp),
                'was_after_page': max(was, now or 0) if late else was,
                'now_after_page': a['pages'][-1],
                **(
                    {'table': True}
                    if mapped(S(n)) == 'Table' or not _holds(n, ('Figure',)) and mapped(S(n)) != 'Figure'
                    else {}
                ),
                **({'as_before': how} if how else {}),
            }
            if left(i, fp, row['was_after_page']):
                continue
            put_after(F, n, par, a, fp)
            bring_what_left(F, n, par)
            ok('order: figure moved to its page')
            mine = [j for j in of if of[j] == i and j not in gone]
            for j in [j for j in mine if j < i] + [
                j for j in reversed(mine) if j > i
            ]:  # its own captions, read right beside it
                if not latefig.note(_own_text(U[j][0])) or _printed_beside(U[j][0], [n], fp):
                    put_beside(F, *U[j][:2], n, a['par'], j > i)
                    gone.add(j)
                    row['caption'] = True
                    row.setdefault('name', _name(U[j][0]))
            note_move(n, row)
        for j, (c, par, kd) in enumerate(
            U
        ):  # a caption, or the note printed under one, still read far away: to the one figure of its page
            if kd != 'cap' or j in gone or not F.pp(c) or not latefig.named(_own_text(c)):
                continue
            p, at = F.pp(c)[0], _inside(F, c)[0]['at']
            before = [b for b in F.blocks[:at] if b['pages']]
            figs = [b for b in F.blocks if b['kind'] == 'fig' and mapped(S(b['el'])) != 'Caption' and p in b['pages']]
            if len(figs) != 1 or figs[0]['at'] > at or before[-1]['pages'][-1] <= p + 1:
                continue
            to = figs[0]
            tk = kids(to['par'])
            i = i0 = next(x for x, k in enumerate(tk) if same(k, to['el']))
            while i + 1 < len(tk) and is_elem(tk[i + 1]) and F.kind(tk[i + 1]) == 'cap' and p in F.pp(tk[i + 1]):
                i += 1
            if latefig.note(_own_text(c)) and not _printed_beside(c, tk[i0 : i + 1], p):
                continue  # the note of an index, with an ornament on its page
            if left(j, p, before[-1]['pages'][-1]):
                continue
            put_beside(F, c, par, tk[i], to['par'], True)
            ok('order: caption moved to its figure')
            note_move(
                c,
                {
                    'page': p,
                    'label': labels.get(p),
                    'was_after_page': before[-1]['pages'][-1],
                    'now_after_page': p,
                    'alone': True,
                    **({'note': True} if latefig.note(_own_text(c)) else {}),
                },
            )
        for n, row in moved:  # for the review page, once every figure stands where it is read
            mine = _inside(F, n)
            row['obj'] = '%d %d' % _mark(n).objgen
            row['name'] = row.get('name') or _name(n)
            y = next((b for b in reversed(F.blocks[: mine[0]['at']]) if b['kind'] == 'text' and b['pages']), None)
            z = next((b for b in F.blocks[mine[-1]['at'] + 1 :] if b['kind'] == 'text' and b['pages']), None)
            h = next(
                (b for b in reversed(F.blocks[: mine[0]['at']]) if b['heading'] and not left_a_table(b['el'])), None
            )
            row.update(
                after=_cut(elem_gaptext(y['el']), True) if y else None,
                before=_cut(elem_gaptext(z['el'])) if z else None,
                under=_cut(elem_gaptext(h['el']), n=80) if h else None,
            )


def op_toc_finalize(_spec):
    stack = [run.DOC]
    while stack:
        n = stack.pop()
        for k in kids(n):
            if not is_elem(k):
                continue
            if S(k) == 'Link' and S(n) == 'TOCI' and not any(is_objr(g) for g in kids(k)):
                k.S = pikepdf.Name('/Span')
                ok('contents: annotation-less Link → Span')
            stack.append(k)
    stack = [run.DOC]
    while stack:
        n = stack.pop()
        for k in kids(n):
            if not is_elem(k):
                continue
            if S(k) == 'TOCI' and not (len(kids(k)) == 1 and is_elem(kids(k)[0]) and S(kids(k)[0]) == 'Reference'):
                why = stm_refusal(kids(k))  # #166: left unwrapped when its form runs' index entry can't follow
                if why:
                    reject(f'contents entry {k.objgen}', f'not wrapped in a Reference: {why}')
                    stack.append(k)
                    continue
                pg = pidx[k.Pg.objgen] if '/Pg' in k else None
                new, ref, moved = (
                    [],
                    None,
                    [],
                )  # new: the entry's Reference, and beside it the contents list of a list inside its item (#227)
                for g in kids(k):
                    if k.objgen in TOC_ITEMS and is_elem(g) and S(g) == 'TOC':
                        new.append(g)
                        ref = None
                        continue
                    if ref is None:
                        ref = pdf.make_indirect(
                            pikepdf.Dictionary(
                                Type=pikepdf.Name('/StructElem'),
                                S=pikepdf.Name('/Reference'),
                                P=k,
                                K=pikepdf.Array([]),
                                **({'Pg': k.Pg} if '/Pg' in k else {}),
                            )
                        )
                        new.append(ref)
                        moved.append((ref, []))
                    moved[-1][1].append(g)
                    if isinstance(g, int):
                        pt_set_mcid(pg, g, ref)
                    elif is_pmcr(g):
                        pt_set_mcid(pidx[g.Pg.objgen] if '/Pg' in g else pg, int(g.MCID), ref)
                    elif is_mcr(g):
                        if isinstance(g.get('/Stm'), pikepdf.Stream) and '/MCID' in g:
                            form_slot_set(g, ref)
                    elif is_objr(g):
                        if '/StructParent' in g.Obj:
                            pt_set_key(int(g.Obj.StructParent), ref)
                    elif is_elem(g):
                        tree_set(g, '/P', ref)
                if not moved:
                    stack.append(k)
                    continue
                for r, gs in moved:
                    tree_set(r, '/K', pikepdf.Array(gs))
                tree_set(k, '/K', pikepdf.Array(new))
                ok('contents: entry wrapped in Reference')
            stack.append(k)


def op_remove_empty_containers(_spec):
    for _ in range(3):
        for c, p in containers():
            if not kids(c):
                set_kids(p, without(kids(p), c))
                ok('order: empty container removed')


# ================================================================== 0. always: one Document root, tagged flag, title shown
def fix_root():
    roots = [k for k in kids(st) if is_elem(k) and S(k) == 'Document']
    if not roots:  # Auto-Tag output often has Part/Sect/Figure at the root
        others = [k for k in kids(st) if is_elem(k)]
        run.DOC = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name('/StructElem'), S=pikepdf.Name('/Document'), P=st, K=pikepdf.Array(others)
            )
        )
        for k in others:
            tree_set(k, '/P', run.DOC)
        set_kids(st, [run.DOC] + [k for k in kids(st) if not is_elem(k)])
        ok('document: Document root created')
    else:
        run.DOC = roots[0]
        for extra_doc in roots[1:]:  # a second Document root: fold its content into the first
            why = stm_refusal(kids(extra_doc))  # #166: never half-moved: its form runs' entries must follow
            if why:
                reject(f'document root {extra_doc.objgen}', f'second Document root not merged: {why}')
                continue
            reindex()
            dpg = eff_pg.get(extra_doc.objgen)
            moved = []
            for k in kids(extra_doc):
                if isinstance(k, int):
                    moved.append(mcr(dpg, k))
                    pt_set_mcid(dpg, k, run.DOC)
                elif is_pmcr(k):
                    p = pidx[k.Pg.objgen] if '/Pg' in k else dpg
                    moved.append(mcr(p, int(k.MCID)))
                    pt_set_mcid(p, int(k.MCID), run.DOC)
                elif is_mcr(k):
                    moved.append(k)
                    if isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
                        form_slot_set(k, run.DOC)  # #166
                elif is_objr(k):
                    moved.append(k)
                    if '/StructParent' in k.Obj:
                        pt_set_key(int(k.Obj.StructParent), run.DOC)
                else:
                    if is_elem(k):
                        tree_set(k, '/P', run.DOC)
                    moved.append(k)
            set_kids(run.DOC, kids(run.DOC) + moved)
            set_kids(st, without(kids(st), extra_doc))
            ok('document: second Document root merged')
    reindex()


def fix_flags():
    if '/MarkInfo' not in pdf.Root:
        pdf.Root.MarkInfo = pikepdf.Dictionary()
    if not pdf.Root.MarkInfo.get('/Marked', False):
        pdf.Root.MarkInfo.Marked = True
        ok('document: marked as tagged')
        rule_fix('6.2-1', 1)
    if '/ViewerPreferences' not in pdf.Root:
        pdf.Root.ViewerPreferences = pikepdf.Dictionary()
    if not pdf.Root.ViewerPreferences.get('/DisplayDocTitle', False):
        pdf.Root.ViewerPreferences.DisplayDocTitle = True
        ok('document: DisplayDocTitle')
        rule_fix('7.1-10', 1)
    if '/Metadata' in pdf.Root and b'pdfuaid' in pdf.Root.Metadata.read_bytes():
        log['deferred'].append(
            {
                'what': 'the source file already claims PDF/UA conformance',
                'why': 'not verified by this pipeline; check it with PAC before relying on it',
                'scope': 'pdfua',
            }
        )  # PDF/UA only: review.md keeps it; review.html and its counts leave it out


# ================================================================== flatten: false lists and false tables become plain paragraphs
BLOCK = {'P', 'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'L', 'Table', 'Div', 'BlockQuote', 'Figure', 'Note', 'TOC'}


def flatten_refusals(spec):
    """{objgen: why} for the lists of spec that can't be taken apart while the list around them stays one (#227): no item of that list would
    be left with anything of its own, or the inner list stands in it without an item, so plain paragraphs would stand between its items."""
    reindex()
    flat, tables_, why = {}, set(), {}
    for it in spec:
        try:
            o = obj(it['obj'])
        except Exception:
            continue  # op_flatten reports it
        if o.objgen not in parent_of:
            continue
        if mapped(S(o)) == 'L':
            flat[o.objgen] = o
        elif mapped(S(o)) == 'Table':
            tables_.add(o.objgen)

    def around(o):
        p = parent_of.get(o.objgen)
        while p is not None and mapped(S(p)) != 'L' and p.objgen not in tables_:
            p = parent_of.get(p.objgen)
        return p

    def own(n, depth=0):
        return depth < 40 and any(not is_elem(k) or k.objgen not in flat and own(k, depth + 1) for k in kids(n))

    while True:
        now, left = {}, {}
        for g, o in flat.items():
            outer = around(o)
            if outer is None or outer.objgen in flat or outer.objgen in tables_:
                continue
            if outer.objgen not in left:
                left[outer.objgen] = any(own(k) for k in kids(outer) if is_elem(k) and mapped(S(k)) == 'LI')
            if parent_of[g].objgen == outer.objgen:
                now[g] = WHY_BETWEEN_ITEMS
            elif not left[outer.objgen]:
                now[g] = WHY_NO_ITEM_LEFT
        if not now:
            return why
        why.update(now)
        for g in now:
            del flat[g]  # it stays a list, so a list inside it is judged by it, and it is content of the list around it


WHY_NO_ITEM_LEFT = (
    'the list around it would have no item left; flatten the outer list instead, which takes this one with it'
)
WHY_BETWEEN_ITEMS = 'it stands between the items of another list, not inside one; flatten the outer list instead, which takes this one with it'


def lists_kept_inside(spec: list[Any]) -> set[tuple[int, int]]:
    """#227 (295r): the lists that the work order keeps. One inside a flattened list stays a list, unless it is flattened by name."""
    named = {str(it.get('obj')) for it in spec if isinstance(it, dict)}
    kept = set()
    for it in wo.get('keep_lists') or []:
        try:
            tag = obj(it['obj'])
        except Exception:
            continue  # op_list_rule reports it
        if str(it['obj']) not in named and mapped(S(tag)) == 'L':
            kept.add(tag.objgen)
    return kept


def op_flatten(spec):
    kept = lists_kept_inside(spec)

    def convert(n, depth=0):
        if depth > 40:
            return
        if n.objgen in kept:
            ok('flatten: list inside kept as a list (work order)')
            return
        t = mapped(S(n))
        for k in kids(n):
            if is_elem(k):
                convert(k, depth + 1)
        if t in ('L', 'LI', 'Table', 'TR', 'THead', 'TBody', 'TFoot'):
            new = 'Div'
        elif t in ('LBody', 'TD', 'TH'):
            new = 'Div' if any(is_elem(k) and mapped(S(k)) in BLOCK | {'Div'} for k in kids(n)) else 'P'
        elif t == 'Lbl':
            new = 'Span'
        elif (
            t == 'Caption' and depth and mapped(S(parent_of[n.objgen])) in ('L', 'Table')
        ):  # its table or list goes, and nothing gave it a tag
            new = 'Div' if any(is_elem(k) and mapped(S(k)) in BLOCK | {'Div'} for k in kids(n)) else 'P'
            log.setdefault('flattened_captions', []).append(
                {'obj': f'{n.objgen[0]} {n.objgen[1]}', 'page': eff_pg.get(n.objgen), 'text': excerpt(elem_gaptext(n))}
            )
        else:
            return
        FLAT_ORIG[n.objgen] = t  # the back-matter rebuild reads a flattened list as the list it was
        n.S = pikepdf.Name('/' + new)
        if '/A' in n:
            del n['/A']  # list / table attributes no longer apply

    done = set()
    refused = flatten_refusals(spec)

    def mark(n, depth=0):
        if n.objgen in kept:
            return
        done.add(n.objgen)
        if depth < 40:
            for k in kids(n):
                if is_elem(k):
                    mark(k, depth + 1)

    for it in spec:
        o = obj(it['obj'])
        if o.objgen in done:
            ok('flatten: nested list/table already flattened with its parent')
            continue
        if o.objgen in LIST_RULE:
            ok('flatten: already a paragraph by the one-item list rule')
            continue
        if o.objgen not in parent_of:
            if not superseded('flatten', o):
                reject(f'flatten {it["obj"]}', 'not in the structure tree')
            continue
        if mapped(S(o)) not in ('L', 'Table'):
            reject(f'flatten {it["obj"]}', f'{S(o)} is not a list or table')
            continue
        if o.objgen in refused:
            reject(f'flatten {it["obj"]}', refused[o.objgen])
            continue
        mark(o)
        kind = mapped(S(o))
        convert(o)
        ok(f'flatten: false {"list" if kind == "L" else "table"} → paragraphs')
    FLATTENED.update(done)
    reindex()


def moved_kids(part, epg):
    """part's kids, ready to sit under a tag whose page is epg: a bare MCID from another page becomes an MCR naming its
    page, and an MCR or tag without /Pg gets its page (it would otherwise take epg from its new parent)."""
    ppg = eff_pg.get(part.objgen)
    out = []
    for k in kids(part):
        if isinstance(k, int):
            out.append(k if ppg == epg or ppg is None else mcr(ppg, k))  # no page known: left as it is
        else:
            if (is_mcr(k) or is_elem(k)) and '/Pg' not in k and ppg != epg and ppg:
                tree_set(k, '/Pg', pages[ppg - 1].obj)
            out.append(k)
    return out


# #166: a run drawn inside a form keeps its index entry in the form's own ParentTree array. A move that carries it sets that
# entry; it can't when the form has no tag entry, or when the form is drawn in several places (its one array would name
# one element for every draw). One wording per cause across the steps (review 02, stage C).
def form_slot_why(k):
    return tagfix.form_run_why(k.Stm, pt_form_arr, _form_uses_all)


def run_owner(pno, r):
    """The element over run r = (stream, MCID) on page pno: its page kid's (stream None), or the one element whose
    /MCR … /Stm into that form names it (#166); None when none, or two, do."""
    sk, m = r
    if sk is None:
        return owner.get((pno, m))
    els = {o.objgen: o for o, f in fowner.get((pno, m)) or [] if skey(f) == sk}
    return next(iter(els.values())) if len(els) == 1 else None


def stm_refusal(ks):
    """Why a move can't carry these kids' form runs (their form's index entry can't be set), or None."""
    return next(
        (w for w in (form_slot_why(k) for k in ks if is_mcr(k) and isinstance(k.get('/Stm'), pikepdf.Stream)) if w),
        None,
    )


def form_slot_set(k, el):
    """The form's index entry for /MCR … /Stm kid k names el (padded); counted as refused, with its reason, when it can't."""
    why = form_slot_why(k)
    if why:
        log.setdefault('form_runs_refused', collections.Counter())[why] += 1
        return why
    pt_set(None, int(k.MCID), el, k.Stm)
    return None


def point_at(el, ks, epg):
    """The ParentTree names el for its content kids ks (epg: el's page): page MCIDs, annotations (OBJR), and content
    drawn inside a form XObject (an MCR with /Stm), which has its own ParentTree array."""
    for k in ks:
        if isinstance(k, int):
            pt_set_mcid(epg, k, el)
        elif is_pmcr(k):
            pt_set_mcid(pidx[k.Pg.objgen] if '/Pg' in k else epg, int(k.MCID), el)
        elif is_objr(k) and '/StructParent' in k.Obj:
            pt_set_key(int(k.Obj.StructParent), el)
        elif is_mcr(k) and isinstance(k.get('/Stm'), pikepdf.Stream) and '/MCID' in k:
            form_slot_set(k, el)  # #166


FLATTENED = set()  # everything inside a list or table the work order flattened
FLAT_ORIG = {}  # of those, each list or table part's type before it was flattened (objgen: type)
LIST_RULE = set()  # lists the one-item list rule turned into paragraphs


def op_list_rule(_spec=None):
    """One-item lists that are really paragraphs: OpenDataLoader sometimes takes a paragraph's first word ("as", "at",
    a year) for a list label. An L with exactly one LI made of one Lbl and one LBody, whose label is not a list marker
    (listrule.py), becomes one P holding the label and body content in reading order. When the body goes on with blocks of its
    own (a list of chapters under "Part I"), the label and the text before them become a P, and the blocks follow it unchanged
    in a plain group (#227). listrule.plan() decides, for the audit too. Always runs; a list the work order names in keep_lists
    stays a list, and one it flattens is left to op_flatten when the rule would open it or leave it. The list keeps its ID;
    the ParentTree points its content at the new P."""
    reindex()
    keep = set()
    for it in wo.get('keep_lists') or []:
        try:
            keep.add(obj(it['obj']).objgen)
        except Exception:
            reject(f'keep_lists {it}', 'not an object in the file')
    asked = set()  # what the work order flattens: that takes everything inside with it
    for it in wo.get('flatten') or []:
        try:
            asked.add(obj(it['obj']).objgen)
        except Exception:
            pass  # op_flatten reports it
    asked -= set(flatten_refusals(wo.get('flatten') or []))  # one that can't be taken apart is still the rule's
    for num, gen in sorted(
        keep & asked
    ):  # both at once: `flatten` names it, so it doesn't stay a list, and the log says so once
        reject(f'keep_lists {num} {gen}', 'the work order flattens this list too')
    keep -= asked

    def by_work_order(n):
        while n is not None and n.objgen not in asked and n.objgen not in keep:
            n = parent_of.get(n.objgen)
        return n is not None and n.objgen in asked  # inside a list that is kept, op_flatten takes nothing (#227)

    res = log['list_rule'] = {'flattened': [], 'opened': [], 'kept': [], 'skipped': []}
    for el, par in all_elems():
        if mapped(S(el)) != 'L':
            continue
        plan = listrule.plan(
            el,
            mapped(S(par)),
            kids,
            is_elem,
            lambda n: mapped(S(n)),
            elem_text,
            stm_refusal,  # #166: its form runs' index entry must follow them
            lambda n: eff_pg.get(n.objgen) in PICTURE_PAGES,
        )
        if plan is None:
            continue
        li, lbl, body, epg = plan.li, plan.lbl, plan.body, eff_pg.get(el.objgen)
        entry = {'obj': f'{el.objgen[0]} {el.objgen[1]}', 'page': epg, 'label': plan.label}
        if el.objgen in keep:
            res['kept'].append(entry)
            ok('one-item list kept as a list (work order)')
            continue
        if plan.case != listrule.PARAGRAPH and asked and by_work_order(el):
            res.setdefault('by_work_order', []).append(entry)
            continue
        if plan.case == listrule.LEAVE:
            res['skipped'].append({**entry, 'why': plan.why})
            continue
        if plan.case == listrule.PARAGRAPH:
            new = moved_kids(lbl, epg) + moved_kids(body, epg)
            tops = [el]
            for k in new:
                if is_elem(k):
                    tree_set(k, '/P', el)
            set_kids(el, new)
            el.S = pikepdf.Name('/P')
            point_at(el, new, epg)
        else:
            lpg, bpg = eff_pg.get(li.objgen), eff_pg.get(body.objgen)
            lead = moved_kids(lbl, lpg) + moved_kids(body, lpg)[: plan.cut]
            blocks = kids(body)[plan.cut :]
            for k in blocks:  # tags only: one without its own page takes the body's with it
                if '/Pg' not in k and bpg and bpg != epg:
                    tree_set(k, '/Pg', pages[bpg - 1].obj)
                tree_set(k, '/P', el)
            for k in lead:
                if is_elem(k):
                    tree_set(k, '/P', li)
            set_kids(li, lead)
            li.S = pikepdf.Name('/P')
            point_at(li, lead, lpg)
            set_kids(el, [li] + blocks)
            el.S = pikepdf.Name('/Div')
            tops = [li, *blocks]
        for x in (el, li):
            if '/A' in x:
                del x['/A']
        if plan.lang:  # the tag that named the language is gone: each piece keeps it
            for x in tops:
                if x.objgen in (el.objgen, li.objgen) or '/Lang' not in x:
                    x.Lang = pikepdf.String(plan.lang)
        if plan.case == listrule.PARAGRAPH:
            LIST_RULE.add(el.objgen)
            res['flattened'].append({**entry, 'text': elem_gaptext(el)})
            ok('one-item list → paragraph (rule)')
        else:
            res['opened'].append({**entry, 'text': elem_gaptext(li)})
            ok('one-item list → paragraph and what it holds (rule)')
    reindex()


# ================================================================== tables: header cells (work order) and their direction (always)
def table_rows(t):
    rows = []
    for k in kids(t):
        if not is_elem(k):
            continue
        if mapped(S(k)) == 'TR':
            rows.append(k)
        elif mapped(S(k)) in ('THead', 'TBody', 'TFoot'):
            rows += [r for r in kids(k) if is_elem(r) and mapped(S(r)) == 'TR']
    return rows


def row_cells(r):
    return [c for c in kids(r) if is_elem(c) and mapped(S(c)) in ('TD', 'TH')]


_table_dicts, table_attr = (
    tablecells.table_dicts,
    tablecells.table_attr,
)  # lib/tablecells.py: the one rule audit.py's layout uses too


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


def cell_empty(c):
    """Nothing to read in it: a gap between columns, say. Such a cell never heads anything."""
    return tablecells.cell_empty(c, elem_gaptext, kids, lambda k: mapped(S(k)))


def rebuild_idtree():
    first = {}
    for el, _ in all_elems():
        if '/ID' in el:
            first.setdefault(bytes(el.ID), el)
    flat = []
    for k in sorted(first):
        flat += [pikepdf.String(k), first[k]]
    st.IDTree = pikepdf.Dictionary(Names=pikepdf.Array(flat))


def table_row_out(t, row):
    """Take a row out of its table; a THead, TBody or TFoot it leaves empty goes too."""
    host = parent_of[row.objgen]
    set_kids(host, without(kids(host), row))
    if not same(host, t) and not kids(host):
        set_kids(t, without(kids(t), host))


BLOCKS = {'P', 'H', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'Div', 'L', 'BlockQuote', 'Note', 'Code', 'Figure', 'Formula'}


def op_tables(spec):
    """Real tables: the work order reads their rows ({obj, title_rows, note_rows, header_rows, header_cols, group_rows,
    repeat_rows}; lib/tablegrid.py works out who heads what). Header cells become TH with a Scope, and data cells list
    their headers by ID where a Scope can't say it. A TH the reading doesn't name goes back to TD, and an empty cell never
    heads anything. The title rows become the table's one Caption (a table that already has one is rejected) and each
    note row a paragraph after it; a cell that names a header which left the table or became a data cell stops naming
    it. Only the tags change, never the content; a reading that doesn't fit the table is rejected for a person (WCAG 1.3.1)."""
    reindex()
    relinked = ids_gone = False
    for it in spec or []:
        what = f'tables {it.get("obj")}'
        try:
            t = obj(it['obj'])
        except Exception:
            reject(what, 'no such object')
            continue
        if not is_elem(t) or mapped(S(t)) != 'Table':
            reject(what, 'not a table (or it was flattened)')
            continue
        rows = table_rows(t)
        grid = [row_cells(r) for r in rows]
        reading = {k: int(it.get(k, 0)) for k in ('title_rows', 'note_rows', 'header_rows', 'header_cols')}
        # #227 (Pearl): column names the file prints again on a later page, which the reading doesn't name, stay headers; the same words
        # in the middle of a page are left as data and listed for a person
        told = [
            [tablegrid.Text(elem_gaptext(c), span(c, '/ColSpan'), mapped(S(c)) == 'TH', cell_page(c)) for c in cells]
            for cells in grid
        ]
        again, ask = tablegrid.kept_headers(
            told, **reading, group_rows=it.get('group_rows') or (), repeat_rows=it.get('repeat_rows') or ()
        )
        cells_ = [
            [tablegrid.Cell(span(c, '/ColSpan'), span(c, '/RowSpan'), cell_empty(c)) for c in cells] for cells in grid
        ]

        def planned(repeat):
            return tablegrid.plan(cells_, group_rows=it.get('group_rows') or (), repeat_rows=repeat, **reading)

        try:
            plan = planned(it.get('repeat_rows') or ())
        except tablegrid.Refused as e:
            reject(what, str(e))
            continue
        if again:
            try:
                plan = planned(sorted({*(it.get('repeat_rows') or ()), *again}))
                it = {**it, 'repeat_rows': sorted({*(it.get('repeat_rows') or ()), *again})}
            except tablegrid.Refused:
                ask, again = (
                    sorted({*ask, *again}),
                    [],
                )  # the reading stands as it was given; a person looks at the rows
        leaving = plan['title'] + plan['note']
        facts = {r: tablecells.row_facts(rows[r], grid[r], kids, lambda c: eff_pg.get(c.objgen)) for r in leaving}
        try:
            tablegrid.check_leaving(
                plan,
                any(is_elem(k) and mapped(S(k)) == 'Caption' for k in kids(t)),
                *[[r for r in leaving if facts[r][f]] for f in ('other', 'link', 'nopage')],
            )
        except tablegrid.Refused as e:
            reject(what, str(e))
            continue
        why = stm_refusal(
            [k for r in leaving for c in grid[r] for k in kids(c)]
        )  # #166: the moved text's form entry must follow
        if why:
            reject(what, f'a title or note row stays in the table: {why}')
            continue
        page0 = cell_page(t)
        n = demoted = linked = unlinked = 0
        for (r, j), info in plan['cells'].items():
            c = grid[r][j]
            if info['th']:
                if mapped(S(c)) != 'TH':
                    c.S = pikepdf.Name('/TH')
                    n += 1
                want = pikepdf.Name('/' + info['scope'])
                if table_attr(c, '/Headers') is None and table_attr(c, '/Scope') != want:
                    set_table_attr(c, '/Scope', want)
            elif mapped(S(c)) == 'TH':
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
        host = parent_of[t.objgen]

        def is_block(k):
            return is_elem(k) and mapped(S(k)) in BLOCKS

        def adopt(el, items, pg):
            set_kids(el, items)
            for k in items:
                if is_elem(k):
                    tree_set(k, '/P', el)
            point_at(el, items, pg)
            return el

        def cell_items(cells, pg):
            """The cells' content, ready to move, each piece on its own page. A cell's ActualText, Alt or Lang stays with
            its own content, on a tag around it: a Div when it holds paragraphs (a Span can't), else a Span."""
            out = []
            for c in cells:
                ks = moved_kids(c, pg)
                keep = {k[1:]: c[k] for k in ('/ActualText', '/Alt', '/Lang') if k in c}
                if keep and ks:
                    out.append(
                        adopt(new_elem('Div' if any(is_block(k) for k in ks) else 'Span', t, [], pg=pg, **keep), ks, pg)
                    )
                else:
                    out += ks
            return out

        def first_page(cells):
            return next((eff_pg[c.objgen] for c in cells if eff_pg.get(c.objgen)), None)

        caption = None
        if plan['title']:
            cells = [c for r in plan['title'] for c in grid[r]]
            pg = first_page(cells)
            caption = adopt(new_elem('Caption', t, [], pg=pg), cell_items(cells, pg), pg)
        notes = []
        for r in plan['note']:
            # a paragraph (or other block) in a note row moves out as it is; loose text around it becomes a paragraph of
            # its own, so no P ever holds a P
            pg = first_page(grid[r])
            run = []

            def flush():
                if run:
                    notes.append(adopt(new_elem('P', host, [], pg=pg), list(run), pg))
                    run.clear()

            for k in cell_items(grid[r], pg):
                if not is_block(k):
                    run.append(k)
                    continue
                flush()
                kpg = eff_pg.get(k.objgen) or pg
                if '/Pg' not in k and kpg:
                    tree_set(k, '/Pg', pages[kpg - 1].obj)  # it would take the page of its new parent
                tree_set(k, '/P', host)
                notes.append(k)
            flush()
        for r in leaving:
            table_row_out(t, rows[r])
        if caption is not None:
            set_kids(t, [caption] + kids(t))
        if notes:
            ks = kids(host)
            at = next(i for i, k in enumerate(ks) if same(k, t))
            set_kids(host, ks[: at + 1] + notes + ks[at + 1 :])
        if leaving:
            reindex()  # the next table's parent and page lookups
        ok('table: header cells marked (work order)', n)
        if demoted:
            ok('table: cells wrongly tagged as headers set back to data cells', demoted)
        if linked:
            ok('table: data cells tied to their headers by ID', linked)
        if unlinked:
            ok('table: cells no longer naming a header that left the table or became a data cell', unlinked)
        if plan['title']:
            ok('table: caption made from the title rows')  # one per table: several title rows make one Caption
        if plan['note']:
            ok('table: note row → paragraph after the table', len(plan['note']))
        if again:
            ok('table: column names printed again on a later page kept as headers', len(again))
        if ask:
            log.setdefault('table_rows_to_check', []).append({'obj': it['obj'], 'page': page0, 'rows': ask})
        log.setdefault('tables', []).append(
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
        rebuild_idtree()
        reindex()


def cell_page(c):
    return min(pages_of(c, eff_pg.get(c.objgen)) - {None}, default=None)


def fix_th_scope():
    """veraPDF 7.5-1/2 (WCAG 1.3.1): a header cell needs a direction (Scope) unless Headers/IDs give it. Set only where
    the table says it plainly: a row of nothing but TH (a header row, at the top or repeated further down, or one cell
    spanning the width) → Column; a row whose only TH is its first cell → Row. Any other TH is listed for a person.
    A table whose body rows have no header above them is the work order's decision (tables), not this fix."""
    reindex()
    n, unclear = 0, []
    for t, _ in all_elems():
        if mapped(S(t)) != 'Table':
            continue
        for r in table_rows(t):
            cells = row_cells(r)
            ths = [mapped(S(x)) == 'TH' for x in cells]
            for j, c in enumerate(cells):
                if not ths[j] or table_attr(c, '/Scope') is not None or table_attr(c, '/Headers') is not None:
                    continue
                if all(ths):
                    scope = '/Column'
                elif j == 0 and not any(ths[1:]):
                    scope = '/Row'
                else:
                    unclear.append(cell_page(c))
                    continue
                set_table_attr(c, '/Scope', pikepdf.Name(scope))
                n += 1
    if n:
        ok('table: header cells given a direction (Scope)', n)
    rule_fix('7.5-1', n)
    for p in sorted({p for p in unclear if p is not None}) + ([None] if None in unclear else []):
        log['deferred'].append(
            {
                'what': f'{unclear.count(p)} header cell(s) (TH) whose direction is unclear: give each a Scope or Headers',
                'page': p,
            }
        )


# ================================================================== role map: loops, and standard tags remapped (always)
def _rm():
    return {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (st.get('/RoleMap') or {}).items()}


def fix_rolemap_cycles():
    """veraPDF 7.1-6: a RoleMap chain that loops never reaches a standard tag. The loop is cut where it closes, by
    mapping that style to P (or, for a standard tag, removing its entry), and listed for a person."""
    if '/RoleMap' not in st:
        return
    rm, n = _rm(), 0
    for k in list(rm):
        seen, t = [k], rm.get(k)
        while t in rm and t not in seen:
            seen.append(t)
            t = rm[t]
        if t not in seen:
            continue
        if t in STANDARD_TYPES:
            del st.RoleMap['/' + t]
            rm.pop(t)
        else:
            st.RoleMap['/' + t] = pikepdf.Name('/P')
            rm[t] = 'P'
        n += 1
        log['deferred'].append(
            {
                'what': f'the role map looped ({" → ".join(seen + [t])}); {t} now maps to {"itself" if t in STANDARD_TYPES else "P"}',
                'why': 'check what these tags should be',
            }
        )
    if n:
        RMAP.clear()
        RMAP.update(_rm())
        ok('role map: loop cut', n)
    rule_fix('7.1-6', n)


def _way(kind: str) -> list[str]:
    """What the role map makes of a type, step by step: [the type, …, what it is in the end]. The level that this order gives a style is final."""
    way = [kind]
    while way[-1] in RMAP and RMAP[way[-1]] not in way:
        way.append(RMAP[way[-1]])
        if way[-2] in log['rolemap']:
            break
    return way


def fix_standard_remaps():
    """veraPDF 7.1-7: a standard tag may not be remapped (a Caption mapped to P). Each element with that tag is retyped to
    what the RoleMap already made it, and the entry is removed: a screen reader hears the same thing as before. A style that led
    there through such a tag is mapped to what it was in the end. That is said of the file's own tags and styles: a decision about a
    heading (TYPE_GIVEN, log['rolemap']) is final, and a heading that this run made a paragraph stays one (MADE_TEXT). Runs before
    the first step that reads the finished headings."""
    if '/RoleMap' not in st:
        return
    RMAP.clear()
    RMAP.update(_rm())
    ways = {k: _way(k) for k in RMAP}
    todo = {k: way[-1] for k, way in ways.items() if k in STANDARD_TYPES and way[-1] in STANDARD_TYPES and way[-1] != k}
    if not todo:
        return
    through = {
        k: next(t for t in way[1:-1] if t in todo)
        for k, way in ways.items()
        if k not in STANDARD_TYPES and todo.keys() & set(way[1:-1])
    }
    cnt = collections.Counter()
    now = live_types()
    caption_of = collections.Counter()
    stayed = set()
    for e, par in all_elems():
        if S(e) in through and now(S(par)) == 'Table' and ways[S(e)][-1] not in IN_A_TABLE:
            ends = [k for k in kids(par) if is_elem(k)]
            if through[S(e)] == 'Caption' and not caption_of[par.objgen] and (same(e, ends[0]) or same(e, ends[-1])):
                e.S = pikepdf.Name('/Caption')
                caption_of[par.objgen] += 1
                stayed.add(e.objgen)  # as a tag Caption there does
            else:
                REMAPPED_KIDS.add(e.objgen)
            continue
        if S(e) not in todo:
            continue
        if e.objgen in MADE_TEXT or TYPE_GIVEN.get(e.objgen) == S(e):
            stayed.add(e.objgen)
            continue
        if now(S(par)) == 'Table' and todo[S(e)] not in IN_A_TABLE:  # a table has no place for the new type
            ends = [k for k in kids(par) if is_elem(k)]
            if S(e) == 'Caption' and (
                e.objgen in KEPT_CAPTIONS or not caption_of[par.objgen] and (same(e, ends[0]) or same(e, ends[-1]))
            ):
                caption_of[par.objgen] += 1
                stayed.add(e.objgen)
                continue  # it stands where a caption stands, so it stays one
            REMAPPED_KIDS.add(e.objgen)
        cnt[S(e)] += 1
        e.S = pikepdf.Name('/' + todo[S(e)])
    if caption_of:
        ok("role map: a table's caption stays a caption", sum(caption_of.values()))
    for style in through:
        st.RoleMap['/' + style] = pikepdf.Name('/' + ways[style][-1])
        RMAP[style] = ways[style][-1]
    for k, t in todo.items():
        del st.RoleMap['/' + k]
        RMAP.pop(k, None)
        ok(f'role map: standard tag {k} was remapped to {t}; retyped', cnt[k])
        rule_fix('7.1-7', cnt[k] or 1, f'{k} → {t} ({cnt[k]} tags)')
    for sp_ in (
        LANG['spans'] + HYR['written'] + SPOKEN['written'] + SPLITR['written']
    ):  # a Span in a tag retyped here (clans' Sub → Span,
        if sp_.get('parent_type') in todo:
            sp_['parent_type'] = todo[sp_['parent_type']]  # sands' Caption → P): record names what verify finds
    for it_ in SPOKEN['items']:
        if it_.get('S') in todo:
            it_['S'] = todo[it_['S']]
    reindex()
    _bm_refresh_parents(stayed)


def fix_lang_values():
    """veraPDF 7.2-29: a /Lang value must be a language tag. Spelling only is tidied (en_US → en-US, case, spaces); an
    empty /Lang on a tag is removed (it inherits); anything else is listed for a person, never guessed."""
    reindex()
    n, named, bad, misfit, names = 0, 0, [], [], {}

    def tidy(d, where, page, root=False):
        nonlocal n, named
        v = d.get('/Lang')
        if v is None:
            return
        raw = str(v)
        if not raw.strip():
            if not root:
                del d['/Lang']
                n += 1
            else:
                bad.append((where, raw, page))
            return
        tag = langtag.norm(raw)
        if tag is None and langtag.from_name(
            raw
        ):  # a language's name with one certain code (#118): "Hawaiian", "Marshallese "
            code = langtag.from_name(raw)
            text = '' if root else elem_gaptext(d)
            why = langtag.name_misfit(code, text)
            if why:  # review 08, M4: "Hungarian" on a Hawaiian name stays for a person
                misfit.append((where, raw, code, why, text, page))
                return
            d.Lang = pikepdf.String(code)
            named += 1
            c = names.setdefault(
                (raw.strip(), code), {'value': raw.strip(), 'code': code, 'count': 0, 'samples': [], 'pages': []}
            )  # "Marshallese " is "Marshallese" (review 10)
            c['count'] += 1
            if text.strip() and len(c['samples']) < 5 and text.strip()[:40] not in c['samples']:
                c['samples'].append(text.strip()[:40])
            if page and page not in c['pages'] and len(c['pages']) < 8:
                c['pages'].append(page)
            return
        if tag is not None:
            tag = langtag.shortest(tag)  # the shortest form: jpn → ja (#118, review 02 L2)
        if tag is None:
            bad.append((where, raw, page))
        elif tag != raw:
            d.Lang = pikepdf.String(tag)
            n += 1

    tidy(pdf.Root, 'document', None, root=True)
    for e, _ in all_elems():
        tidy(e, S(e), eff_pg.get(e.objgen))
    if n:
        ok('language: /Lang spelling tidied', n)
    if named:
        ok('language: a language name written as /Lang replaced by its code', named)
    n += named
    if names:
        LANG['names_converted'] = sorted(
            names.values(), key=lambda c: -c['count']
        )  # review.md lists each (review 08, M4)
    if misfit:
        LANG['names_not_converted'] = [
            {'value': r, 'code': c, 'why': w, 'text': t.strip()[:60], 'page': p} for _, r, c, w, t, p in misfit[:50]
        ]
    for where, raw, code, why, text, page in misfit[:20]:
        where_w = ' on the document' if where == 'document' else ''
        log['deferred'].append(
            {
                'what': f'Language tag "{raw[:40]}"{where_w} names {langtag.name(code) or code}, but {why}: "{text.strip()[:40]}"',
                'why': 'set the right tag (e.g. haw, en), or remove it',
                **({'page': page} if page else {}),
            }
        )
    if len(misfit) > 20:
        log['deferred'].append(
            {
                'what': f'{len(misfit) - 20} more language names whose words look like another language',
                **({'pages': ps} if (ps := sorted({x[5] for x in misfit[20:] if x[5]})) else {}),
            }
        )
    rule_fix('7.2-29', n)
    for where, raw, page in bad[:20]:
        where_w = ' on the document' if where == 'document' else ''
        log['deferred'].append(
            {
                'what': f'Language tag "{raw[:40]}"{where_w} is not a valid language tag',
                'why': 'set the right tag (e.g. en, ja, zh-Hant)',
                **({'page': page} if page else {}),
            }
        )
    if len(bad) > 20:
        log['deferred'].append({'what': f'{len(bad) - 20} more invalid language tags'})


# ================================================================== always, near the end: every Note has a unique ID
def fix_notes():
    """Mechanical, whatever the work order says: Note tags proven empty are removed; every other Note gets a unique
    /ID (kept if it already has one nobody else uses), and the IDTree is rebuilt from the tree when anything changed."""
    reindex()
    notes = [(el, par) for el, par in all_elems() if mapped(S(el)) == 'Note']
    if not notes:
        return
    refs = struct_refs()
    removed = 0
    ks = KidSets()
    for el, par in notes:
        if provably_empty(el, refs) and ks.has(par, el):
            set_kids(par, without(kids(par), el))
            removed += 1
            ks.drop(par, el)
            log['empty_notes_removed'].append({'obj': f'{el.objgen[0]} {el.objgen[1]}', 'in': S(par)})
            ok('notes: empty Note tag removed (no content; nothing refers to it)')
    seen, added, n = set(), 0, 0
    for el, _ in all_elems():
        cur = bytes(el.ID) if '/ID' in el else None
        if mapped(S(el)) == 'Note' and (cur is None or cur in seen):
            while True:
                n += 1
                nid = f'note-auto-{n:04d}'.encode()
                if nid not in seen:
                    break
            el.ID = pikepdf.String(nid)
            cur = nid
            added += 1
            ok('notes: unique /ID added')
        if cur is not None:
            seen.add(cur)
    if added or removed:
        rebuild_idtree()


# ================================================================== always: tags proven empty are removed (source's or the run's)
TABLE_PARTS = {'TR', 'TH', 'TD', 'THead', 'TBody', 'TFoot'}
PARAGRAPH_ENDS = (
    GROUPING | HEADING_TYPES | TABLE_PARTS | {'P', 'L', 'LI', 'Table', 'Caption', 'BlockQuote', 'TOC', 'TOCI'}
)  # no word goes on past one
NOTABLE_EMPTY = {'Caption', 'Figure', 'Link', 'LI', 'Lbl', 'LBody', 'TOCI', 'Note', 'Reference'}


def _drawn_mcids(o):
    """The MCIDs the page or form o may draw: those of its own content, and of any form it draws that has no index entries of
    its own. None when that can't be told: a content that can't be read or is damaged (qpdf hands out the part it could read
    and only warns), a property list that is missing, or an object that is neither a page of the book nor a form."""
    if isinstance(o, pikepdf.Stream):
        todo = [(o, o.get('/Resources'))]
    elif o.objgen in pidx:
        todo = [(o, _inherited(pages[pidx[o.objgen] - 1], '/Resources'))]
    else:
        return None
    out, seen = set(), set()
    pdf.get_warnings()  # reading the warnings empties the list
    try:
        while todo:
            x, res = todo.pop()
            res = res or {}
            c = x if isinstance(x, pikepdf.Stream) else x.get('/Contents')
            if c is None or x.objgen in seen:
                continue
            seen.add(x.objgen)
            for part in c if isinstance(c, pikepdf.Array) else [c]:
                out |= {int(m) for m in tagfix.MCID_RX.findall(part.read_bytes())}
            for ins in pikepdf.parse_content_stream(x, 'BDC Do'):
                if str(ins.operator) == 'Do':
                    f = (res.get('/XObject') or {}).get(ins.operands[0])
                    if (
                        isinstance(f, pikepdf.Stream)
                        and str(f.get('/Subtype')) == '/Form'
                        and '/StructParents' not in f
                    ):
                        todo.append((f, f.get('/Resources') or res))
                    continue
                p = tagfix.bdc_props(ins.operands, res)  # a named property list too (review 04 H1)
                if p is None:
                    return None
                if '/MCID' in p:
                    out.add(int(p.MCID))
    except Exception:
        return None
    return None if pdf.get_warnings() else out


def _reference_map(about=()):
    """(refs, ids, dests, stale). refs: {objgen: [what refers to it]} for every reference to a structure element other than its
    parent's /K and its children's /P: ParentTree entries and any other object (a /Ref, a bookmark, an annotation, …).
    ids: {objgen: [the names the IDTree gives it]}. dests: the IDs that structure destinations name. stale: {objgen: those of
    its refs that are ParentTree entries nothing uses}: no object the file still reaches gives the entry's key (saving drops
    the others: a link on no page whose last reference the run took away), or every page and form that gives it was read and
    none draws that marked content. Whatever can't be told counts as in use. Only the entries of the tags in `about`
    (objgens) are judged, so only the pages they name are read; every other entry counts as in use."""
    refs, ids, dests, stale = (
        collections.defaultdict(list),
        collections.defaultdict(list),
        set(),
        collections.defaultdict(set),
    )
    skip, entries = set(), []  # entries: (tag's objgen, ParentTree key, MCID or None)
    users = collections.defaultdict(list)  # ParentTree key -> every object in the file that gives it
    key_annot = {}
    for i, p in enumerate(pages, 1):
        for a in p.obj.get('/Annots') or []:
            if isinstance(a, pikepdf.Dictionary) and '/StructParent' in a:
                key_annot[int(a.StructParent)] = (i, str(a.get('/Subtype', '')).lstrip('/'))

    def pt_walk(node):
        skip.add(node.objgen) if node.is_indirect else None
        if '/Nums' in node:
            a = node.Nums
            for j in range(0, len(a), 2):
                key, v = int(a[j]), a[j + 1]
                if isinstance(v, pikepdf.Array):
                    if v.is_indirect:
                        skip.add(v.objgen)
                    entries.extend(
                        (el.objgen, key, m)
                        for m, el in enumerate(v)
                        if isinstance(el, pikepdf.Dictionary) and el.is_indirect
                    )
                elif isinstance(v, pikepdf.Dictionary) and v.is_indirect:
                    entries.append((v.objgen, key, None))
        for k in node.get('/Kids') or []:
            pt_walk(k)

    drawn, form_page, reached = {}, {}, set()

    def in_file(u):
        """Whether the file still reaches u: a page of the book, or anything a walk from the trailer finds (walked once, when
        first asked). A direct object counts as reached."""
        if not u.is_indirect or u.objgen in pidx:
            return True
        if not reached:
            todo = [pdf.trailer]
            while todo:
                o = todo.pop()
                for v in o if isinstance(o, pikepdf.Array) else o.values():
                    if isinstance(v, (pikepdf.Dictionary, pikepdf.Array, pikepdf.Stream)):
                        if v.is_indirect:
                            if v.objgen in reached:
                                continue
                            reached.add(v.objgen)
                        todo.append(v)
        return u.objgen in reached

    def judge(key, m):
        """(what the entry is, whether it is stale)."""
        if m is None and key in key_annot:
            return f'ParentTree key {key} (a {key_annot[key][1]} annotation on {PG(key_annot[key][0])})', False
        us = [u for u in users.get(key, []) if in_file(u)]
        if m is None:
            return (
                (f'ParentTree key {key} (an object in the file uses this key)', False)
                if us
                else (f'ParentTree key {key} (stale: no annotation uses this key)', True)
            )
        if not us:
            return f'ParentTree key {key}, MCID {m} (stale: no page or form uses this key)', True
        for u in us:
            if u.objgen not in drawn:
                drawn[u.objgen] = _drawn_mcids(u) if u.is_indirect else None
        if not form_page:
            form_page[None] = None
            for i, p in enumerate(pages, 1):
                for x in ((_inherited(p, '/Resources') or {}).get('/XObject') or {}).values():
                    if isinstance(x, pikepdf.Stream):
                        form_page.setdefault(x.objgen, i)
        at = next((n for n in (pidx.get(u.objgen) or form_page.get(u.objgen) for u in us) if n), None)
        what = f'ParentTree key {key}, MCID {m}' + (f' on {PG(at)}' if at else '')
        ds = [drawn[u.objgen] for u in us]
        if any(d and m in d for d in ds):
            return what, False
        if any(d is None for d in ds):
            return what + ' (what is drawn there could not be read)', False
        return what + ' (stale: that marked content is not drawn there)', True

    if '/ParentTree' in st:
        pt_walk(st.ParentTree)

    def id_walk(node):
        skip.add(node.objgen) if node.is_indirect else None
        if '/Names' in node:
            nm = node.Names
            for j in range(0, len(nm), 2):
                if isinstance(nm[j + 1], pikepdf.Dictionary) and nm[j + 1].is_indirect:
                    ids[nm[j + 1].objgen].append(bytes(nm[j]))
        for k in node.get('/Kids') or []:
            id_walk(k)

    if '/IDTree' in st:
        id_walk(st.IDTree)

    def is_se(d):
        return isinstance(d, pikepdf.Dictionary) and '/S' in d and '/P' in d

    def holder_name(o):
        if is_se(o):
            return f'{S(o)} tag' + (f' on {PG(pidx.get(o.Pg.objgen))}' if '/Pg' in o and o.Pg.objgen in pidx else '')
        if isinstance(o, pikepdf.Dictionary):
            if str(o.get('/Type')) == '/Annot' or '/Subtype' in o and '/Rect' in o:
                return f'a {str(o.get("/Subtype", "")).lstrip("/")} annotation'
            if '/Title' in o and ('/Parent' in o or '/First' in o):
                return 'a bookmark'
            return f'a {str(o.get("/Type", "object")).lstrip("/")}'
        return 'a stream' if isinstance(o, pikepdf.Stream) else 'an array'

    def dest(a):  # [ID /Fit …]: a structure destination, wherever it stands
        if (
            isinstance(a, pikepdf.Array)
            and len(a) > 1
            and isinstance(a[0], pikepdf.String)
            and isinstance(a[1], pikepdf.Name)
            and str(a[1]).startswith(('/Fit', '/XYZ'))
        ):
            dests.add(bytes(a[0]))

    def scan(o, skip_k, holder):
        items = ((None, v) for v in o) if isinstance(o, pikepdf.Array) else o.items()
        dest(o)
        for k, v in items:
            if k in ('/StructParent', '/StructParents') and not isinstance(v, pikepdf.Object):
                users[int(v)].append(o)
            if k == '/SD':  # the same in a GoTo action or a named destination, its fit left out too
                a = v[0] if isinstance(v, pikepdf.Array) and len(v) else v
                if isinstance(a, pikepdf.String):
                    dests.add(bytes(a))
            if k == '/P' or (k == '/K' and skip_k and not (isinstance(v, pikepdf.Array) and v.is_indirect)):
                continue
            if (
                k in ('/ParentTree', '/IDTree')
                and isinstance(o, pikepdf.Dictionary)
                and str(o.get('/Type')) == '/StructTreeRoot'
            ):
                continue
            if isinstance(v, (pikepdf.Dictionary, pikepdf.Array)):
                if v.is_indirect:
                    if is_se(v) and holder is not None:
                        refs[v.objgen].append(f'{k or "an entry"} of {holder}')
                else:
                    scan(v, False, holder)

    for o in pdf.objects:
        if isinstance(o, (pikepdf.Dictionary, pikepdf.Array, pikepdf.Stream)) and o.objgen not in skip:
            st_root = isinstance(o, pikepdf.Dictionary) and str(o.get('/Type')) == '/StructTreeRoot'
            scan(o, is_se(o) or st_root, holder_name(o) if not st_root else None)
    index = collections.defaultdict(list)  # after the scan, which finds who gives each key
    for og, key, m in entries:
        if og in about:
            what, gone = judge(key, m)
        else:
            what, gone = f'ParentTree key {key}' + ('' if m is None else f', MCID {m}'), False
        index[og].append(what)
        if gone:
            stale[og].add(what)
    for og, w in index.items():
        refs[og][:0] = w
    return refs, ids, dests, stale


def _ids_named():
    """{ID: the tags (objgen; None for the class map) with an attribute that names it} (a cell's /Headers, one ID or a list; a
    list's /ContinuedFrom), from the tag's own /A or the class map: each string in them, so one too many, never one too few."""
    out = collections.defaultdict(set)

    def strings(o, who, depth=0):
        if isinstance(o, pikepdf.String):
            out[bytes(o)].add(who)
        elif depth < 8 and isinstance(o, pikepdf.Array):
            for v in o:
                strings(v, who, depth + 1)
        elif depth < 8 and isinstance(o, (pikepdf.Dictionary, pikepdf.Stream)):
            for v in o.values():
                strings(v, who, depth + 1)

    if '/ClassMap' in st:
        strings(st.ClassMap, None)
    for el, _ in all_elems():
        if '/A' in el:
            strings(el.A, el.objgen)
    return out


def fix_empty_tags():
    """A tag is removed when it is proven empty: nothing under it holds content (marked content, an annotation), it
    carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID (an
    attribute of a tag, the class map or a structure destination); the ID index alone doesn't, and fix_index drops its entry
    after. A ParentTree entry nothing uses (_reference_map's `stale`) doesn't either: it is cleared with the tag and
    recorded. Nor does ActualText of white space only, unless it is what keeps two words of a paragraph apart (or that can't
    be told). This holds whether the source or the run emptied it, and repeats until nothing changes (removing a child can
    empty its parent). Table cells and rows are never removed one by one; a table goes only when every part of it is empty,
    and on its cells and rows any ID and any entry counts. A tag that is empty but kept is reported with what keeps it (an
    attribute, or the exact reference)."""
    reindex()
    full = set()  # the tags that hold content, and every tag above them
    for el, _ in all_elems():
        if all(is_elem(k) for k in kids(el)):
            continue
        up = el
        while is_elem(up) and up.objgen not in full:
            full.add(up.objgen)
            up = parent_of.get(up.objgen)
    refs, ids, dests, stale = _reference_map({el.objgen for el, _ in all_elems()} - full)
    res = log['empty_tags'] = {
        'removed': [],
        'tables_removed': [],
        'kept': [],
        'headings': [],
        'notable': [],
        'index_entries': [],
    }
    removed_ids = {}  # each removed tag's page, by its objgen
    named = []  # _ids_named() of this pass, once, when an ID needs it

    def ends(n):
        return mapped(S(n)) in PARAGRAPH_ENDS and n.objgen in full  # an empty one can go too, so it ends nothing

    def edge(k, pg, last):
        """The last (or first) character of kid k: '' when it has no text, None when a paragraph ends there, '?' when that can't be told."""
        if is_objr(k):
            return ''
        if not is_elem(k):
            r = run_of(k, pg)
            if not r or not r[0] or run_spoken(r[0], r[2], k.Stm if r[1] is not None else None):
                return '?'
            cs = RI.chars_at(*r)  # drawn right to left, the order drawn need not be the order read
            if not cs or any(unicodedata.bidirectional(x) in ('R', 'AL') for c in cs for x in c['text']):
                return '?'
            return cs[-1 if last else 0]['text'][-1 if last else 0 :][:1] or '?'
        said = [t for t in (str(k[x]) for x in ('/ActualText', '/Alt', '/E') if x in k) if t]
        if not said and '/ActualText' in k:
            return ''  # spoken text of nothing: what it holds is not heard, a space neither
        c = said[0][-1 if last else 0] if said else ''
        for x in [] if said else kids(k)[:: -1 if last else 1]:
            c = edge(x, eff_pg.get(k.objgen), last)
            if c != '':
                break
        return None if c and ends(k) else c

    def beside(n, last):
        """What stands before (last) or after the tag n in its paragraph, in the order of the tags: as edge(), '' for nothing."""
        while is_elem(up := parent_of.get(n.objgen)):
            ks = kids(up)
            at = next((i for i, k in enumerate(ks) if same(k, n)), None)
            if at is None:
                return '?'
            for k in ks[:at][::-1] if last else ks[at + 1 :]:
                c = edge(k, eff_pg.get(up.objgen), last)
                if c is None:
                    return ''
                if c:
                    return c
            if ends(up):
                return ''
            n = up
        return ''

    def says_nothing(n):
        """n's spoken text is nothing at all, or white space only and its paragraph's words stay apart without it."""
        t = str(n.ActualText)
        return not t or not t.strip() and any(not c or c.isspace() for c in (beside(n, True), beside(n, False)))

    def blockers(n):
        cell = mapped(S(n)) in TABLE_PARTS
        why = [
            f'carries {k} "{str(n[k])}"'
            for k in ('/Alt', '/ActualText', '/E')
            if k in n and (k != '/ActualText' or cell or not says_nothing(n))
        ]
        by_id = ([f'carries /ID "{str(n.ID)}"'] if '/ID' in n else []) + [
            f'IDTree "{x.decode("latin-1")}"' for x in ids.get(n.objgen, [])
        ]
        if cell:
            return why + by_id + refs.get(n.objgen, [])
        if by_id:
            if not named:
                named.append(set(_ids_named()) | dests)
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
        for k in kids(n):
            if isinstance(k, int) or is_mcr(k) or is_objr(k):
                acc['content'] = True
            elif is_elem(k):
                scan_subtree(k, acc, depth + 1)
            else:
                acc['content'] = True
        return acc

    def count_parts(n):
        return 1 + sum(count_parts(k) for k in kids(n) if is_elem(k))

    def record(n, par):
        t = mapped(S(n))
        pgn = eff_pg.get(n.objgen)
        item = {'tag': S(n), 'type': t, 'page': pgn, 'from_flatten': n.objgen in FLATTENED}
        res['removed'].append(item)
        removed_ids[n.objgen] = pgn
        if t == 'Table':  # its parts go with it, and so do their entries
            todo = [k for k in kids(n) if is_elem(k)]
            while todo:
                k = todo.pop()
                removed_ids[k.objgen] = eff_pg.get(k.objgen)
                todo += [x for x in kids(k) if is_elem(x)]
        if re.fullmatch(r'H[1-6]?', t):
            found = None
            for e, _ in all_elems():
                if e.objgen == n.objgen or not re.fullmatch(r'H[1-6]?', mapped(S(e))):
                    continue
                if pgn in pp(e):
                    txt = norm_ws(elem_text(e))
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
        ks = KidSets()  # one set per parent for this pass
        was, out = all_elems(), []  # the tags before this pass, and those it removes
        for el, par in was:
            if same(el, run.DOC) or el.objgen not in parent_of or not ks.has(par, el):
                continue
            t = mapped(S(el))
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
                        'page': eff_pg.get(el.objgen),
                        'why': [
                            f'{S(n)} inside it: {w}' if not same(n, el) else w for n, ws in acc['blocked'] for w in ws
                        ][:6],
                    }
                    continue
                n = count_parts(el)
                record(el, par)
                res['tables_removed'].append({'page': eff_pg.get(el.objgen), 'parts': n})
                set_kids(par, without(kids(par), el))
                changed = True
                ks.drop(par, el)
                out.append(el)
                ok('structure: empty table removed (every part proven empty)')
                continue
            if kids(el):
                continue
            b = blockers(el)
            if b:
                kept_seen[el.objgen] = {'tag': S(el), 'type': t, 'page': eff_pg.get(el.objgen), 'why': b}
                continue
            record(el, par)
            set_kids(par, without(kids(par), el))
            changed = True
            ks.drop(par, el)
            out.append(el)
            ok('structure: empty tag removed (proven empty)')
        if changed:
            _index_without(was, out)
    res['kept'] = [v for og, v in kept_seen.items() if og not in removed_ids]
    # in the same pass: no ParentTree entry may point at a removed tag. The ones found stale are expected and recorded; any other
    # is an error. An ID-index entry is expected too: fix_index drops and records it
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

    if removed_ids and '/ParentTree' in st:
        find(st.ParentTree)
    for a, j in idle:
        a[j] = None  # only now: two keys may share one list, and each key's entry is counted
    if res['index_entries']:
        ok('structure: unused index entries of removed empty tags cleared', len(res['index_entries']))
    if cleared:
        log['failed'].append(
            {
                'op': 'fix_empty_tags',
                'error': f'{cleared} index entries pointed at tags proven unreferenced; cleared (this should not happen)',
            }
        )


# ================================================================== always: bookmarks from the heading tags, when the file has none
HEADING_LEVEL = {'H1': 1, 'H2': 2, 'H3': 3, 'H4': 4, 'H5': 5, 'H6': 6}
OUTLINE_OF = {}  # heading -> (title, page, place) of its bookmark
OUTLINE_MADE_OF: list[
    tuple[tuple[int, int], int]
] = []  # [(tag, its level)] of the headings that the bookmarks were last built from


def headings_now() -> list[tuple[pikepdf.Dictionary, int]]:
    """[(tag, its level)] of every heading in the tag tree, in reading order. Only after fix_standard_remaps(): from then on a tag is what its type says."""
    type_now = live_types()
    levels = ((el, HEADING_LEVEL.get(type_now(S(el)))) for el, _parent in all_elems())
    return [(el, level) for el, level in levels if level]


def finish_outline() -> None:
    """The bookmarks that fix_outline() built are built again when a later step added, removed or changed a heading."""
    if (log['bookmarks'] or {}).get('built') and [
        (el.objgen, level) for el, level in headings_now()
    ] != OUTLINE_MADE_OF:
        fix_outline()


def fix_outline():
    """Only when the file has heading tags and no bookmarks at all: build them from the headings, in tag-tree order,
    nested by level. Title = the heading's ActualText if it has one, else its text (as a reader gets it: the OCR rewrites
    and a person's corrections made, #215); target = the heading's page and top.
    An existing bookmark tree is never touched. Called again for the headings fix_contents_heads() makes: the bookmarks
    made before keep the title and place they have, read before the language step moved any text."""
    ol_root = pdf.Root.get('/Outlines')
    if ol_root is not None and '/First' in ol_root and not (log['bookmarks'] or {}).get('built'):
        log['bookmarks'] = {'built': False, 'why': 'the file already has bookmarks'}
        return
    reindex()
    heads = []
    tree = headings_now()
    OUTLINE_MADE_OF[:] = [(el.objgen, level) for el, level in tree]
    for el, lvl in tree:
        if el.objgen in OUTLINE_OF:
            heads.append((lvl, *OUTLINE_OF[el.objgen]))
            continue
        title = (
            norm_ws(SPOKEN_OF[el.objgen])
            if el.objgen in SPOKEN_OF
            else norm_ws(str(el.get('/ActualText')))
            if '/ActualText' in el
            else norm_ws(elem_text(el, now=True))
        )  # #180 L4; #215: corrected words
        ms = desc_mcids(el, eff_pg.get(el.objgen))
        pg = eff_pg.get(el.objgen) or min((p for p, _ in ms if p), default=None)
        if not title or pg is None:
            continue
        tops = [
            c['top'] for p_, sk, m in desc_runs(el, eff_pg.get(el.objgen)) if p_ == pg for c in RI.chars_at(pg, sk, m)
        ]  # #166: by stream
        pc = PL.pages[pg - 1]
        top = min(tops, default=pc.mediabox[1])  # no text: the page's top
        x, _, _, y = plpages.in_pdf(pc, pc.mediabox[0], top, pc.mediabox[2], top)
        above = -4 if pc.rotation in (90, 180) else 4
        OUTLINE_OF[el.objgen] = (
            title[:200],
            pg,
            {'left': x + above} if pc.rotation in (90, 270) else {'top': y + above},
        )  # a page on its side: its height is the PDF's x
        heads.append((lvl, *OUTLINE_OF[el.objgen]))
    if not heads:
        if (log['bookmarks'] or {}).get('built'):  # a person turned the last heading into a paragraph
            with pdf.open_outline() as outline:
                outline.root.clear()
        log['bookmarks'] = {'built': False, 'why': 'no heading tags with text'}
        return
    with pdf.open_outline() as outline:
        outline.root.clear()
        stack = []  # (level, OutlineItem)
        for lvl, title, pg, at in heads:
            item = pikepdf.OutlineItem(title, pg - 1, 'XYZ', **at)
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            (stack[-1][1].children if stack else outline.root).append(item)
            stack.append((lvl, item))
    ok('bookmarks: built from heading tags', len(heads) - (log['bookmarks'] or {}).get('items', 0))
    log['bookmarks'] = {'built': True, 'items': len(heads)}


# ================================================================== #227: lines that intake left hidden, read aloud again (lib/restoreline.py)
def _hidden_by_order(pno: int, text: str) -> bool:
    """Whether a hiding rule of the work order names this printed line on this page."""
    for rule in (wo.get('artifacts') or {}).get('text_rules') or []:
        if pno in pages_named(rule.get('pages') or []) and any(
            rx.fullmatch(text) for rx in gaptext.rule_patterns(rule.get('regex', '.*'))
        ):
            return True
    return False


def _characters_follow(line: restoreline.Restored, pno: int) -> None:
    """The characters of a line given back get its tag and numbers in the kept reading of the page too, for the steps after this one."""
    for c in PL.pages[pno - 1].chars:
        mcid = line.chars.get(restoreline.spot(c))
        if mcid is not None and c.get('tag') == 'Artifact':
            c['mcid'], c['tag'], c['mcs'] = mcid, S(line.tag), None if line.form is None else skey(line.form)
    RI.touch(pno)


def _give_role(line: restoreline.Restored) -> bool:
    """The heading level that a person chose for a line, where the level skips none. Such a line has a tag of its own. Returns whether it has the level."""
    row = line.rows[0]
    if all(r['role'] == 'P' for r in line.rows):
        return False
    order = [(e.objgen, HEADING_LEVEL.get(mapped(S(e)))) for e, _parent in all_elems()]
    at = next(i for i, (og, _level) in enumerate(order) if og == line.tag.objgen)
    before = next((level for _og, level in reversed(order[:at]) if level), None)
    after = next((level for _og, level in order[at + 1 :] if level), None)
    if restoreline.skips(before, HEADING_LEVEL[row['role']], after):
        row['role'], row['note'] = 'P', restoreline.SKIPS
        return False
    line.tag.S = pikepdf.Name('/' + row['role'])
    return True


def restore_hidden_lines() -> None:
    """The lines that intake would have given back had it not used an earlier intake again, and those that a person chose to have read aloud. After every
    step that changes tags and before the links get their last names; the bookmarks are made again when one of the lines is a heading."""
    record = keptscans._record(SRC) if ROLE == 'intake' else None
    listed = record.get('hidden_lines') if record and keptscans._this_file(SRC, record) else None
    rows = restoreline.wanted(listed if isinstance(listed, dict) else None, wo.get(restoreline.KEY), _hidden_by_order)
    if not rows:
        return
    log[restoreline.LOG] = rows
    lines = restoreline.apply_restores(pdf, rows, tree_set, pt_new_key, SRC)
    reindex()
    heading = False
    for line in lines:
        _characters_follow(line, line.runs[0][0])
        heading = _give_role(line) or heading
    if heading:
        reindex()
        fix_outline()
    if lines:
        ok('hidden line read aloud again', sum(len(line.rows) for line in lines))
    for row in rows:
        if row['why'] and row['by'] == 'person':
            reject(f'{restoreline.KEY} {row["id"]}', restoreline.words(row['why']))


# ================================================================== #227: captions whose level the pipeline set (lib/captionlevels.py)
def _captions_set_here() -> dict[tuple[int, int], dict[str, Any]]:
    """{tag: its `retype`} of the captions whose level the pipeline set, without those that a person decided in another way."""
    decided = group_lines() | {obj(row['obj']).objgen for row in wo.get(ruleheads.KEY) or [] if row.get('obj')}
    return {
        tag: row
        for row in wo.get('retype') or []
        if captionlevels.set_here(row) and (tag := obj(row['obj']).objgen) not in decided
    }


def settle_caption_levels() -> None:
    """Such a caption gets the AI's level back when its own would skip a level at the heading that is read before or after it in the finished tag tree.
    Runs before the bookmarks are made, and again after the last step that changes a tag: the steps between them add and remove headings. Both times the
    file's role map is carried out already, so the levels are those of the PDF."""
    rows = _captions_set_here()
    if not rows:
        return
    tree = headings_now()
    tags = {el.objgen: el for el, _level in tree}
    headings = [(el.objgen, level) for el, level in tree]
    given = {
        tag: HEADING_LEVEL[rows[tag][captionlevels.AI_LEVEL]]
        for tag, level in headings
        if tag in rows and level == HEADING_LEVEL[rows[tag]['type']]
    }
    back = captionlevels.taken_back(headings, given)
    said = log.setdefault(captionlevels.LOG, {'kept': [], 'reverted': []})
    page_of = {
        tag: next((page for page, _stream, _mcid in desc_runs(tags[tag], eff_pg.get(tag))), eff_pg.get(tag))
        for tag in given
    }
    said['kept'] = [
        {'obj': rows[tag]['obj'], 'page': page_of[tag], 'type': rows[tag]['type']} for tag in given if tag not in back
    ]
    for tag in back:
        was, now = rows[tag]['type'], rows[tag][captionlevels.AI_LEVEL]
        tags[tag].S = pikepdf.Name('/' + now)
        said['reverted'].append({'obj': rows[tag]['obj'], 'page': page_of[tag], 'was': was, 'now': now})
        log['applied'][f'retype → {was}'] -= 1
        ok(f'retype → {now}')
        for item in SPOKEN['items']:  # verify.py finds a tag with spoken text by its type too
            if item['obj'] == rows[tag]['obj']:
                item['S'] = now
    if not back:
        return
    log['applied'] += collections.Counter()  # no line with a 0
    reindex()
    _bm_refresh_parents(set(back))


def other_types() -> list[dict[str, str]]:
    """The tags with a decision of their own (`retype`) that are in the finished tag tree with another type than the decision gave them."""
    out = []
    for row in wo.get('retype') or []:
        el = obj(row['obj'])
        if el.objgen in parent_of and mapped(S(el)) != row['type']:
            out.append({'obj': row['obj'], 'type': row['type'], 'now': mapped(S(el))})
    return out


# ================================================================== always: a page with no tags at all that holds a drawing becomes one Figure
def _page_inventory(page):
    """What a page draws, through its form XObjects: marked content, decoration, images, painted paths, and text shown
    painted or invisible (render mode 3: neither filled nor stroked, the usual hidden OCR layer). Mode 7 text is a
    clipping shape for what is painted next (e.g. map labels filled with a texture), so it counts as drawn."""
    inv = collections.Counter()

    def walk(stream, res, tr, depth=0):
        if depth > 12:
            return
        xo = (res or {}).get('/XObject') or {}
        gs = []
        path = False
        for ins in pikepdf.parse_content_stream(stream):
            op, ops = str(ins.operator), ins.operands
            if op in ('BDC', 'BMC'):
                if str(ops[0]) == '/Artifact':
                    inv['artifact'] += 1
                if op == 'BDC' and tagfix.bdc_mcid(ops, res) is not None:
                    inv['mcid'] += 1  # named too (review 06 M1)
            elif op == 'q':
                gs.append(tr)
            elif op == 'Q':
                tr = gs.pop() if gs else tr
            elif op == 'Tr':
                tr = int(ops[0])
            elif op in PATH_OPS:
                path = True
            elif op == 'n':
                path = False
            elif op in PAINT_OPS and path:
                inv['paths'] += 1
                path = False
            elif op in TEXT_OPS:
                inv['hidden_text' if tr == 3 else 'text'] += 1
            elif op in ('BI', 'INLINE IMAGE', 'sh'):
                inv['images'] += 1
            elif op == 'Do':
                x = xo.get(ops[0])
                if x is None:
                    continue
                if str(x.get('/Subtype')) == '/Image':
                    inv['images'] += 1
                elif str(x.get('/Subtype')) == '/Form':
                    walk(x, x.get('/Resources') or res, tr, depth + 1)

    walk(page, strays._res(page), 0)  # inherited resources too, so a named property list resolves
    return inv


PF_LAST = {}


def _anchor_for(pno):
    """The block holding the last tagged content on this page (climbing out of inline elements), or None. #167: from one
    map of the last element on each page, made once for fix_page_figures and updated as it wraps pages."""
    if 'map' not in PF_LAST:
        PF_LAST['map'] = last_on_pages()
    if run.TREE_CHECK and _og(PF_LAST['map'].get(pno)) != _og(last_on_pages().get(pno)):
        _stale(f'the kept last-on-page map differs (page {pno})')
    return block_of(PF_LAST['map'].get(pno))


PF_SKIP = ('tagged', 'blank')  # page_figure_check's answers that are not listed: nothing to wrap
_PF_TEXT = {}  # page -> pagefig.text_outside's answer on the original (SRC)


def page_figure_check(pno):
    """(why not, printed characters): why is None when the page would be wrapped whole as one Figure by fix_page_figures:
    nothing on it tagged or marked as decoration, no annotations, no hidden text layer, at least one image or painted path,
    and every visible character inside the drawing (lib/pagefig.py, #223 A2, review 02 M1). One test for fix_page_figures
    and the leftover-text step, which leaves such a page to it (review 02 L4). why is one of PF_SKIP when there is nothing
    to wrap."""
    page = pages[pno - 1]
    pc = PL.pages[pno - 1]
    if any(c.get('mcid') is not None or c.get('tag') == 'Artifact' for c in pc.chars + pc.images):
        return 'tagged', 0
    inv = _page_inventory(page)
    if inv['mcid'] or inv['artifact']:
        return 'tagged', 0  # something on it is tagged or decoration
    if not (inv['images'] or inv['paths'] or inv['text'] or inv['hidden_text']):
        return 'blank', 0
    if inv['hidden_text']:
        return (
            f'hidden text layer ({inv["hidden_text"]} text operators in render mode 3, e.g. OCR): the page is text, not a figure',
            0,
        )
    if page.obj.get('/Annots'):
        return f'has {len(page.obj.Annots)} annotation(s) (links)', 0
    if not (inv['images'] or inv['paths']):
        return 'only text is drawn (no image or path): real text, not a figure', 0
    if pno not in _PF_TEXT:  # read from the original, so one answer per page for the run (review 04 L-g)
        with pdfplumber.open(READ, pages=[pno]) as one:
            _PF_TEXT[pno] = pagefig.text_outside(one.pages[0])
    out, printed = _PF_TEXT[pno]
    if out:
        return (
            f'{len(out):,} of {len(printed):,} printed characters lie outside the drawing: a page of text, not a figure'
        ), len(printed)
    return None, len(printed)


def fix_page_figures():
    """A page on which nothing is tagged and nothing is marked as decoration, with no annotations, no hidden text layer,
    and at least one image or painted path (a full-page map, plate or cover) with every printed character inside it
    (page_figure_check) is wrapped whole in one Figure: one
    marked-content sequence around its content stream, with a bounding box, placed in reading order after the block
    holding the last tagged content before it (a paragraph that runs across the page goes first), or first in the
    Document when nothing comes before it. Nothing on the page is changed or removed. Alt text comes only from the
    work order (page_figures); without it the Figure has no alt and review.md asks a person to write one. A wrapped
    page's printed characters are read only through that alt text: the log counts them (review 02 D2)."""
    reindex()
    alts = {}
    for item in wo.get('page_figures') or []:
        try:
            alts[int(item['page'])] = str(item.get('alt') or '').strip()
        except Exception:
            reject(f'page_figures {item}', 'needs a page number')
    res = log['page_figures'] = {'wrapped': [], 'left': []}
    for pno in range(1, len(pages) + 1):
        page = pages[pno - 1]
        pc = PL.pages[pno - 1]
        why, printed = page_figure_check(pno)
        if why in PF_SKIP:
            continue
        inv = _page_inventory(page)
        if why:
            res['left'].append({'page': pno, 'label': labels.get(pno), 'why': why})
            if pno in alts:
                reject(f'page_figures {PG(pno)}', f'page not wrapped: {why}')
            continue
        with pdfplumber.open(READ, pages=[pno]) as one:
            pg = one.pages[0]
            L, T, R, B = (float(v) for v in pg.mediabox)
            objs = pg.chars + pg.images + pg.rects + pg.lines + pg.curves
            if not objs:
                objs = [{'x0': L, 'x1': R, 'top': T, 'bottom': B}]  # e.g. only a shading: the whole page
            x0 = max(L, min(o['x0'] for o in objs))
            x1 = min(R, max(o['x1'] for o in objs))
            top = max(T, min(o['top'] for o in objs))
            bot = min(B, max(o['bottom'] for o in objs))
            bbox = pikepdf.Array([round(float(v), 2) for v in plpages.in_pdf(pg, x0, top, x1, bot)])
        c = page.obj.Contents
        data = b'\n'.join(x.read_bytes() for x in c) if isinstance(c, pikepdf.Array) else c.read_bytes()
        page.obj.Contents = pdf.make_stream(b'/Figure <</MCID 0>> BDC\n' + data + b'\nEMC\n')
        anc, q = None, pno - 1
        while anc is None and q >= 1:
            anc = _anchor_for(q)
            q -= 1
        host = parent_of[anc.objgen] if anc is not None else run.DOC
        extra = {'A': pikepdf.Dictionary(O=pikepdf.Name('/Layout'), BBox=bbox, Placement=pikepdf.Name('/Block'))}
        if alts.get(pno):
            extra['Alt'] = pikepdf.String(alts[pno])
        fig = new_elem('Figure', host, [0], pg=pno, **extra)
        ks = kids(host)
        if anc is None:
            set_kids(host, [fig] + ks)
        else:
            j = next(i for i, k in enumerate(ks) if same(k, anc))
            set_kids(host, ks[: j + 1] + [fig] + ks[j + 1 :])
        for o in pc.chars + pc.images:
            o['mcid'] = 0
        RI.touch(pno)
        _index_add(fig, host)
        index_fresh()  # #167: the new Figure indexed, not the whole tree walked again
        if 'map' in PF_LAST:
            PF_LAST['map'][pno] = fig  # nothing else on its page was tagged
        res['wrapped'].append(
            {
                'page': pno,
                'label': labels.get(pno),
                'alt': bool(alts.get(pno)),
                'after': 'start of the document'
                if anc is None
                else f'"{norm_ws(elem_text(anc))[-50:]}" '
                + (f'on {PG(max(pp(anc)))}' if pp(anc) else '(page: not on this tag)'),
                'objects': {k: inv[k] for k in ('images', 'paths', 'text')},
                'printed_chars': printed,
            }
        )
        ok('figure: whole page wrapped as one Figure')
        if alts.get(pno):
            ok('figure: alt text from the work order (page figure)')
    for p in alts:
        if not any(w['page'] == p for w in res['wrapped']) and not any(l['page'] == p for l in res['left']):
            reject(f'page_figures {PG(p)}', 'page has tagged content or decoration (or nothing drawn); not wrapped')


# ================================================================== always: untagged paths that carry no content become decoration
PAINT_OPS = {'S', 's', 'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'}
PATH_OPS = {'m', 'l', 'c', 'v', 'y', 're', 'h', 'W', 'W*'}
STROKES, FILLS = {'S', 's', 'B', 'B*', 'b', 'b*'}, {'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'}
PATH_LEAVE = {  # why an untagged path was left alone, in the order the tests run
    'rotated': 'page is rotated: positions not checked',
    'props': 'inside marked content that carries properties (ActualText, optional content)',
    'pattern': 'painted with a pattern (a pattern can draw text or images)',
    'annot': 'overlaps a link or other annotation',
    'drawing': 'part of an untagged drawing (touches untagged text or images): a person should tag it as a Figure with alt text',
    'tagged': 'in a shared form that is also drawn inside tagged content',
}


def _mul(a, b):
    return [
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    ]


def _pt(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _touch(b, boxes, pad=1.0):
    return any(b[0] - pad < x1 and x0 < b[2] + pad and b[1] - pad < y1 and y0 < b[3] + pad for x0, y0, x1, y1 in boxes)


def fix_paths():
    """A vector path (a rule, border, box or line) drawn outside any tag and outside any artifact is marked as decoration
    when nothing ties it to content: it is not inside marked content that carries properties, it is not painted with a
    pattern, it does not overlap an annotation, and it does not touch untagged text or untagged images on its page (that
    would make it part of an untagged drawing, which needs a Figure tag instead). A path in a shared form XObject is
    changed only if it qualifies everywhere the form is drawn; the form is edited once."""
    parsed, streams, rec, spans, under = {}, {}, collections.defaultdict(list), {}, collections.defaultdict(int)

    def instrs(key, stream):
        if key not in parsed:
            parsed[key] = _parsed(stream)
            streams[key] = stream
        return parsed[key]

    def page_ctx(pno):
        page = pages[pno - 1]
        mb = [float(v) for v in page.mediabox]
        pc = PL.pages[pno - 1]

        def place(c):  # from the sheet's lower left corner, as the paths and annotations below
            b = plpages.in_pdf(pc, c['x0'], c['top'], c['x1'], c['bottom'])
            return b[0] - mb[0], b[1] - mb[1], b[2] - mb[0], b[3] - mb[1]

        free = [c for c in pc.chars if c.get('mcid') is None and c.get('tag') != 'Artifact']
        free += [i for i in pc.images if i.get('mcid') is None and i.get('tag') != 'Artifact']
        boxes = [place(c) for c in free]
        tagged = [place(c) for c in pc.chars if c.get('mcid') is not None]
        annots = []
        for a in page.obj.get('/Annots') or []:
            if isinstance(a, pikepdf.Dictionary) and '/Rect' in a:
                r = [float(v) for v in a.Rect]
                annots.append(
                    (min(r[0], r[2]) - mb[0], min(r[1], r[3]) - mb[1], max(r[0], r[2]) - mb[0], max(r[1], r[3]) - mb[1])
                )
        return {
            'boxes': boxes,
            'tagged': tagged,
            'annots': annots,
            'rotated': pc.rotation != 0,
            'ctm': [1, 0, 0, 1, -mb[0], -mb[1]],
            'thin': [],
        }

    def underline(b, tagged):
        """A thin horizontal stroke sitting under one run of tagged text, no wider than the text: listed for a person,
        because an underline can carry meaning (emphasis, a sound in a romanization)."""
        if b[3] - b[1] > 1.5 or b[2] - b[0] < 2:
            return False
        above = sorted(
            (t for t in tagged if t[0] < b[2] and b[0] < t[2] and t[1] - 3 <= b[3] <= t[1] + 0.4 * (t[3] - t[1])),
            key=lambda t: t[0],
        )
        if not above:
            return False
        if any(y[0] - x[2] > 6 for x, y in zip(above, above[1:])):
            return False
        covered = sum(max(0, min(b[2], t[2]) - max(b[0], t[0])) for t in above)
        return above[0][0] - 3 <= b[0] and b[2] <= above[-1][2] + 3 and covered >= 0.6 * (b[2] - b[0])

    def scan(key, stream, ctm, pno, res, outer, ctx, depth=0):
        if depth > 12:
            return
        stack, gs, m, fpat, spat, start, pts = [], [], ctm, False, False, None, []
        xo = (res or {}).get('/XObject') or {}
        for i, ins in enumerate(instrs(key, stream)):
            op, ops = str(ins.operator), ins.operands
            if start is not None and op not in PATH_OPS and op not in PAINT_OPS and op != 'n':
                start, pts = None, []  # something other than path building inside a path: leave that path alone
            if op in ('BDC', 'BMC'):
                props = (
                    (tagfix.bdc_props(ops, res) or (ops[1] if len(ops) > 1 else None)) if op == 'BDC' else None
                )  # named too (H1)
                stack.append(
                    'art'
                    if str(ops[0]) == '/Artifact'
                    else 'mc'
                    if isinstance(props, pikepdf.Dictionary) and '/MCID' in props
                    else 'props'
                    if props is not None
                    else 'plain'
                )
                continue
            if op == 'EMC':
                if stack:
                    stack.pop()
                continue
            if op == 'q':
                gs.append((m, fpat, spat))
                continue
            if op == 'Q':
                if gs:
                    m, fpat, spat = gs.pop()
                continue
            if op == 'cm':
                m = _mul([float(v) for v in ops], m)
                continue
            if op in ('cs', 'g', 'rg', 'k', 'sc'):
                fpat = False
                continue
            if op in ('CS', 'G', 'RG', 'K', 'SC'):
                spat = False
                continue
            if op == 'scn':
                fpat = bool(ops) and isinstance(ops[-1], pikepdf.Name)
                continue
            if op == 'SCN':
                spat = bool(ops) and isinstance(ops[-1], pikepdf.Name)
                continue
            if op in PATH_OPS:
                if start is None:
                    start = i
                if op in ('m', 'l'):
                    pts.append(_pt(m, float(ops[0]), float(ops[1])))
                elif op == 'c':
                    pts += [_pt(m, float(ops[k]), float(ops[k + 1])) for k in (0, 2, 4)]
                elif op in ('v', 'y'):
                    pts += [_pt(m, float(ops[k]), float(ops[k + 1])) for k in (0, 2)]
                elif op == 're':
                    x, y, w, h = (float(v) for v in ops)
                    pts += [_pt(m, x, y), _pt(m, x + w, y), _pt(m, x, y + h), _pt(m, x + w, y + h)]
                continue
            if op == 'n':
                start, pts = None, []
                continue
            if op in PAINT_OPS:
                if start is not None and pts and not ('art' in stack or 'mc' in stack) and outer != 'art':
                    if outer == 'mc':
                        rec[(key, i)].append('tagged')
                    else:
                        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                        b = (min(xs), min(ys), max(xs), max(ys))
                        v = (
                            'rotated'
                            if ctx['rotated']
                            else 'props'
                            if 'props' in stack
                            else 'pattern'
                            if (fpat and op in FILLS) or (spat and op in STROKES)
                            else 'annot'
                            if _touch(b, ctx['annots'], 0)
                            else 'drawing'
                            if _touch(b, ctx['boxes'])
                            else 'ok'
                        )
                        rec[(key, i)].append(v)
                        spans[(key, i)] = start
                        if v == 'ok' and b[3] - b[1] <= 1.5:
                            ctx['thin'].append(b)
                        if v == 'ok' and underline(b, ctx['tagged']):
                            under[(key, i, pno)] = b
                start, pts = None, []
                continue
            if op == 'Do':
                x = xo.get(ops[0])
                if x is not None and str(x.get('/Subtype')) == '/Form':
                    inner = outer or ('art' if 'art' in stack else 'mc' if 'mc' in stack else None)
                    fm = [float(v) for v in x.get('/Matrix', [1, 0, 0, 1, 0, 0])]
                    scan(('form', x.objgen), x, _mul(fm, m), pno, x.get('/Resources') or res, inner, ctx, depth + 1)

    for pno in range(1, len(pages) + 1):
        page = pages[pno - 1]
        ctx = page_ctx(pno)
        scan(('page', pno), page, ctx['ctm'], pno, page.obj.get('/Resources'), None, ctx)
        for k in [
            k for k in under if k[2] == pno
        ]:  # a segment of a longer ruled line (a table rule) is not an underline
            b = under[k]
            if any(
                t is not b and abs(t[1] - b[1]) < 0.75 and (abs(t[0] - b[2]) < 1.5 or abs(b[0] - t[2]) < 1.5)
                for t in ctx['thin']
            ):
                del under[k]
    take = collections.defaultdict(dict)
    left = collections.Counter()
    left_pages = collections.defaultdict(set)
    first_page = {}
    for key, i, pno in under:
        first_page.setdefault((key, i), pno)
    for (key, i), vs in rec.items():
        if all(v == 'ok' for v in vs):
            take[key][i] = spans[(key, i)]
        else:
            why = next(k for k in PATH_LEAVE if k in vs)
            left[why] += 1
            if key[0] == 'page':
                left_pages[why].add(key[1])
    props = pikepdf.Dictionary(Type=pikepdf.Name('/Layout'))
    n = 0
    for key, paints in take.items():
        starts = set(paints.values())
        out = []
        for i, ins in enumerate(parsed[key]):
            if i in starts:
                out.append(
                    pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC'))
                )
            out.append(ins)
            if i in paints:
                out.append(pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')))
                n += 1
        data = pikepdf.unparse_content_stream(out)
        if key[0] == 'page':
            pages[key[1] - 1].obj.Contents = pdf.make_stream(data)
        else:
            streams[key].write(data)
    ul = collections.Counter(p for (key, i, p) in under if i in take.get(key, {}))
    if n:
        ok('artifact: untagged path with no content (rule, border, line)', n)
    log['paths'] = {
        'artifacted': n,
        'in_forms': sum(len(v) for k, v in take.items() if k[0] == 'form'),
        'left': {PATH_LEAVE[k]: c for k, c in left.items()},
        'left_pages': {PATH_LEAVE[k]: sorted(v)[:12] for k, v in left_pages.items()},
        'underlines': [{'page': p, 'count': c} for p, c in sorted(ul.items())],
    }


# ================================================================== OCR words: a misread word given its printed spelling as ActualText
def _tounicode(f):
    """{code bytes: text} from a font's ToUnicode CMap (bfchar and bfrange entries); None if it has none."""
    tu = f.get('/ToUnicode')
    if not isinstance(tu, pikepdf.Stream):
        return None
    data = tu.read_bytes().decode('latin-1')
    m = {}

    def hx(h):
        return bytes.fromhex(h if len(h) % 2 == 0 else '0' + h)

    def u16(b):
        return b.decode('utf-16-be', 'replace')

    for block in re.findall(r'beginbfchar(.*?)endbfchar', data, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>', block):
            m[hx(a)] = u16(hx(b))
    for block in re.findall(r'beginbfrange(.*?)endbfrange', data, re.S):
        for a, b, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])', block):
            lo, hi, n = int(a, 16), int(b, 16), len(hx(a))
            if hi < lo or hi - lo > 65535:
                continue
            if dst.startswith('['):
                for k, d in enumerate(re.findall(r'<([0-9A-Fa-f]*)>', dst)):
                    m[(lo + k).to_bytes(n, 'big')] = u16(hx(d))
            else:
                base = hx(dst[1:-1])
                v = int.from_bytes(base, 'big')
                for k in range(hi - lo + 1):
                    m[(lo + k).to_bytes(n, 'big')] = u16((v + k).to_bytes(len(base), 'big'))
    return m


def _decoder(f):
    """bytes shown with font f → text, the way text extraction reads it (ToUnicode first, then the encoding). None if it
    can't be read (a CID font with no ToUnicode map)."""
    cm = _tounicode(f)
    if str(f.get('/Subtype')) == '/Type0':
        if cm is None:
            return None
        return lambda b: ''.join(cm.get(b[i : i + 2], '�') for i in range(0, len(b) - 1, 2))
    enc = f.get('/Encoding')
    diffs = {}
    name = (
        enc
        if isinstance(enc, pikepdf.Name)
        else enc.get('/BaseEncoding')
        if isinstance(enc, pikepdf.Dictionary)
        else None
    )
    if isinstance(enc, pikepdf.Dictionary) and '/Differences' in enc:
        from fontTools import agl

        code = 0
        for x in enc.Differences:
            if isinstance(x, int):
                code = int(x)
            else:
                diffs[code] = agl.toUnicode(str(x).lstrip('/'))
                code += 1
    codec = {'/WinAnsiEncoding': 'cp1252', '/MacRomanEncoding': 'mac_roman'}.get(str(name), 'latin-1')

    def dec(b):
        return ''.join(
            cm[bytes([c])]
            if cm is not None and bytes([c]) in cm
            else diffs[c]
            if c in diffs
            else bytes([c]).decode(codec, 'replace')
            for c in b
        )

    return dec


def _page_words(pno, words, cand, conts, st, sp=()):
    """#224: where each of a page's words (lists of its source characters) is drawn. cand, conts, st, sp: _page_text_ops' candidates,
    containers, state and spanned operators. -> ([(word, [(letter, operator, offset), …] or None)], loose, done). Operators are
    numbered through cand, then sp. loose: those of a run whose characters aren't its operators' text (lib/opwords), so no letter
    has a place there. done: {operator: its source text} for those a step before rewrote or added; an offset there is in that text."""
    ops = cand + list(sp)
    gen = pages[pno - 1].obj.objgen
    done = {k: _SOURCE[(gen, ck)][i] for k, (ck, i, t) in enumerate(ops) if _SOURCE.get((gen, ck), {}).get(i, t) != t}
    runs_ = [(None if ck == 'page' else skey(conts[ck][0]), st[(ck, i)][3]) for ck, i, _t in ops]
    order = sorted(
        range(len(ops)), key=lambda k: (str(ops[k][0]), ops[k][1])
    )  # spanned operators back among the others
    at, bad = opwords.places(PL.pages[pno - 1].chars, [(*runs_[k], done.get(k, ops[k][2])) for k in order])
    at = {c: [(order[j], x) for j, x in ps] for c, ps in at.items()}
    bad = set(bad)
    return (
        [(''.join(ch for c in w for ch in c['text'] if not ch.isspace()), opwords.pieces(w, at)) for w in words],
        {k for k, r in enumerate(runs_) if r in bad},
        done,
    )


def _put(t, xs):
    """t with each (start, end, new text) of xs put in, from the end, so earlier offsets hold."""
    for a, b, r in sorted(xs, reverse=True):
        t = t[:a] + r + t[b:]
    return t


def _respelled(cand, conts, st, subs, words, loose=()):
    """subs: {operator: [(start, end, new text)]} -> _write_fixes' wrap. A reader takes neighbouring pieces for one word only when each has
    ActualText (ISO 32000-1, 14.9.4), so a word with one piece in a span has them all in spans, the unchanged ones with their own
    text. For the same reason two neighbours in spans that are different words get a space between them where the text has none."""
    new, hy = {}, '-‐­'

    def rewrites(k):  # _write_fixes gives it new text in place: no span
        ck, i, _t = cand[k]
        f, tr = st[(ck, i)][:2]
        return (
            tr == 3
            and str(conts[ck][1][i].operator) == 'Tj'
            and _ocr_font_map(f) is not None
            or _hidden(conts[ck][1][i], st[(ck, i)]) is not None
        )

    for k, xs in subs.items():
        t = _put(cand[k][2], xs)
        if t != cand[k][2] or not rewrites(k):
            new[k] = t
    if not new:
        return {}
    drawn = [list(dict.fromkeys(k for _ch, k, _x in p)) for _w, p in words if p]
    todo = [ks for ks in drawn if len(ks) > 1]
    grew = True
    while grew:  # an operator can end one word and begin the next: that word's pieces too
        grew = False
        for ks in todo:
            if not any(k in new and not rewrites(k) for k in ks):
                continue
            for k in ks:
                if k < len(cand) and k not in new and not rewrites(k):
                    new[k] = cand[k][2]
                    grew = True
    inside = {x for ks in todo for x in zip(ks, ks[1:])}
    for k in sorted(new):
        a, b = new[k], new.get(k + 1)
        if not a or not b or (k, k + 1) in inside or k in loose or k + 1 in loose or rewrites(k) or rewrites(k + 1):
            continue
        if (
            not a[-1].isspace()
            and not b[0].isspace()
            and a[-1] not in hy
            and not scripts.CJK.match(a[-1])
            and not scripts.CJK.match(b[0])
        ):
            new[k] = a + ' '
    wrap = collections.defaultdict(dict)
    for k, t in new.items():
        wrap[cand[k][0]][cand[k][1]] = t or ' '
    return wrap


def _fit(cand, subs, words):
    """#224: what _write_fixes needs to change only the words that differ: {(container key, instruction index): {'subs': its [(start, end, new
    text)], 'edges': the offsets where the page's words begin and end in it, 'next': the operator its last word goes on in, 'prev': the one its first comes from, or None}}.
    words: [(word, [(operator, start, end), …])]; a word given no place adds no edge."""
    out = {cand[k][:2]: {'subs': xs, 'edges': set(), 'next': None, 'prev': None} for k, xs in subs.items()}
    for _w, rs in words:
        rs = [r for r in rs if r[0] < len(cand)]
        for k, x in [(rs[0][0], rs[0][1]), (rs[-1][0], rs[-1][2])] if rs else ():
            if k in subs:
                out[cand[k][:2]]['edges'].add(x)
        for (k, *_), (n, *_) in zip(rs, rs[1:]):
            if k != n and k in subs:
                out[cand[k][:2]]['next'] = cand[n][:2]
            if k != n and n in subs:
                out[cand[n][:2]]['prev'] = cand[k][:2]
    return out


_drawn = lambda words: [(w, opwords.runs(p)) for w, p in words if p]
COMMON = 20  # a word the OCR ran together with a form must stand alone this often in the book
GLUE, GLUED = (
    ('the', 'of', 'and'),
    5,
)  # split only after one of these words, and only from a form of this many letters (161r)


def places_read() -> dict[int, list[dict[str, Any]]]:
    """{page: [place]}: the places of a word form that have a reading of their own (lib/ocrwords.py), a note number put back as for a form."""
    out = collections.defaultdict(list)
    for it in wo.get('ocr_places') or []:
        if not ocrwords.added_marks(it['text'], it['reads']):
            out[it['page']].append({**it, 'reads': pagereads.with_note(it['text'], it['reads'])})
    return out


def _spoken_there(ins_list: list[Any], i: int, res: Any) -> str | None:
    """The ActualText of the innermost span around text operator i. None when it has none, or when the span holds other text too."""
    spans, found, alone = [], None, True
    for j, ins in enumerate(ins_list):
        op = str(ins.operator)
        if op in ('BDC', 'BMC'):
            props = tagfix.bdc_props(ins.operands, res) if op == 'BDC' else None
            text = str(props.ActualText) if props is not None and '/ActualText' in props else None
            spans.append({'text': text, 'operators': []})
        elif op == 'EMC' and spans:
            span = spans.pop()
            if span['text'] is not None and i in span['operators']:
                found, alone = span['text'], span['operators'] == [i]
                break
        elif op in TEXT_OPS:
            for span in spans:
                span['operators'].append(j)
    return found if alone else None


def op_ocr_words(spec):
    """Each work-order item names an OCR word form ("nibbiina") and how the scan prints it ("nibbāna"). The page's words are the
    audit's (ocrwords.words), each followed to the text operators that draw it (_page_words, #224): one operator or several, a
    word that is the form is respelled in all of them (_respelled), punctuation, a note number and a possessive kept. An
    operator is wrapped in /Span <</ActualText (…)>> BDC … EMC or, in an OCR layer that allows it, rewritten (_write_fixes).
    Only operators inside marked content with an MCID, not inside an artifact and not already inside an ActualText span are
    changed: on the page, or in a form XObject drawn from that one place (_page_text_ops: OCRmyPDF 17's OCR layer). A place
    that can't be followed is counted by page (not_placed). A form run together with a common word is listed: split
    from it when that is sure (run_together), else left as it is (run_together_left)."""
    fixes = {
        it['text']: it['reads'] for it in spec or [] if isinstance(it, dict) and it.get('text') and it.get('reads')
    }
    fixes = {
        t: r for t, r in fixes.items() if pagereads.with_note(t, r) != t
    }  # only its note number was left out: the OCR's text is right
    for t in [
        t for t, r in fixes.items() if ocrwords.added_marks(t, r)
    ]:  # a work order that skipped lib/workorder_check.py
        reject(
            f'ocr_words "{t}"',
            f'the reading "{fixes.pop(t)}" adds a punctuation mark the OCR text does not have: the word keeps its OCR text',
        )
    for it in wo.get('ocr_places') or []:
        if ocrwords.added_marks(it['text'], it['reads']):
            reject(
                f'ocr_places {it["id"]}',
                f'the reading "{it["reads"]}" adds a punctuation mark the OCR text does not have: the word keeps its OCR text',
            )
    single = places_read()
    if not fixes and not single:
        return
    by_place, apart_, left_ = (
        [],
        collections.Counter(),
        collections.Counter(),
    )  # what became of each single place; how many a form has with a reading of their own, and without one
    expected = {it['text']: it.get('count') for it in spec if isinstance(it, dict) and it.get('text') in fixes}
    reads = {t: pagereads.with_note(t, r) for t, r in fixes.items()}
    found, covered, hidden, exact = (
        collections.Counter() for _ in range(4)
    )  # covered: met in text a page reading or a person already gave its spelling
    missed, glued, whole, per_page, no_decoder = collections.defaultdict(collections.Counter), [], [], {}, set()
    n_rewritten = n_split = n_places = n_spans = 0
    span_why = collections.Counter()
    chars_of = lambda pg: PL.pages[pg - 1].chars

    def form(t):
        """The form the word t is: (form, start, end) of the part to respell, or None."""
        c = ocrwords.core(t)
        a = t.find(c) if c else 0
        if (
            c not in fixes
        ):  # "viida).26" (a note number; OCR also turns letters into digits, so only as a second try), "viida's"
            m = re.match(r'^(\W*)(.*?)(\W+\d+\W*)$', t, re.S) or re.match(r"^(\W*)(.*?)(['’]s\W*)$", t, re.S)
            if not m or m.group(2) not in fixes:
                return None
            c, a = m.group(2), len(m.group(1))
        return (
            c,
            a - bool(reads[c].startswith(ocrwords.OKINA) and a and t[a - 1] in pagereads.OKINA_LIKE),
            a + len(c),
        )  # ‘ina → ʻāina, never ‘ʻāina

    def apart(t, p):
        """A word that isn't a form, as the parts between the raised tone or note numbers drawn on their own beside them ("3", "k'e", "4"; the
        compound "hsi", "1", "-k'e", "4"), each compared by itself. A number inside the word parts it only before a hyphen, and digits in a
        letter's own piece never do: the OCR makes them of letters."""
        if p is None or form(t):
            return [(t, p)]
        at, out, cur = 0, [], None
        for _k, x, y in opwords.runs(p):
            a, at = at, at + y - x
            s = t[a:at]
            if any(ch.isalpha() for ch in s):
                cur = (cur[0] if cur else a, at)
            elif cur and any(ch.isdigit() for ch in s) and t[at : at + 1] in ('-', '‐'):
                out.append(cur)
                cur = None
        if cur:
            out.append(cur)
        return [(t[a:b], p[a:b]) for a, b in out] or [(t, p)]

    seen, ends = None, tuple(fixes)

    def run_together(t):
        """A form at the start or end of a longer word whose rest is a word the book has COMMON times or more ("thejhiinas"): (form, its start,
        its end, that word, whether the two are surely two words), or None. Real words look the same ("aniitman" is anātman, not "an ātman"), so
        sure (161r) is only one of GLUE in front of a form of GLUED letters or more, when no other form fits and the book has the longer word once."""
        nonlocal seen
        c = ocrwords.core(t)
        if not c.startswith(ends) and not c.endswith(ends):
            return None
        if seen is None:
            seen = collections.Counter(
                ocrwords.core(''.join(x['text'] for x in w)).lower()
                for pg in range(1, len(pages) + 1)
                for w in ocrwords.words(chars_of(pg), chars_of)
            )
        a = t.find(c)
        fits = [(f, a, a + len(f), c[len(f) :]) for f in fixes if c.startswith(f)] + [
            (f, a + len(c) - len(f), a + len(c), c[: -len(f)]) for f in fixes if c.endswith(f)
        ]
        fits = sorted(
            (x for x in fits if len(x[3]) > 1 and x[3].isalpha() and seen[x[3].lower()] >= COMMON),
            key=lambda x: -len(x[0]),
        )
        if not fits:
            return None
        f, x, y, w = fits[0]
        return (
            f,
            x,
            y,
            w,
            len(fits) == 1
            and x > a
            and w.lower() in GLUE
            and sum(ch.isalpha() for ch in f) >= GLUED
            and seen[c.lower()] == 1,
        )

    for pno, page in enumerate(pages, 1):
        sp, st = [], {}
        cand, conts = _page_text_ops(page, no_decoder, sp, st)
        hid = [{**c, 'mcid': 0 if c.get('tag') == 'Artifact' else None} for c in chars_of(pno)]
        hidden_words = list(ocrwords.words(hid)) if any(c['mcid'] == 0 for c in hid) else []
        for w in hidden_words:
            f = form(''.join(c['text'] for c in w))
            if f:
                hidden[f[0]] += 1
        wcs = list(ocrwords.words(chars_of(pno), chars_of))
        words, loose, done = _page_words(pno, wcs, cand, conts, st, sp)
        subs, here, un = collections.defaultdict(list), collections.Counter(), collections.Counter()
        persons, held = _persons(
            pno, wcs, words, loose, done, cand + sp, conts, st
        )  # a word a person corrected or set back to the OCR's spelling is theirs
        owns, unsure = (
            ocrwords.single_readings(wcs, single.get(pno, [])),
            set(),
        )  # unsure: forms with a place here that can't be followed
        astray = [row_ for row_ in single.get(pno, []) if not any(row_ is o for o in owns.values())]
        gone_ids = {o['id'] for o in ocrwords.single_readings(hidden_words, astray).values()}  # in text this run hid
        by_place += [{**row_, 'outcome': 'hidden' if row_['id'] in gone_ids else 'not_found'} for row_ in astray]
        away = {
            row_['text'] for row_ in astray if row_['id'] not in gone_ids
        }  # any other word here with this text may be that place: none gets the reading of its form
        texts = [t for _ck, _i, t in cand + sp]
        written = []  # [(its row in the log, its operators)] of the places that get their reading here
        settled, unclear = (
            set(),
            set(),
        )  # in a text that a page reading rewrote: (operator, start) of a place decided here, (operator, form) of one that can't be told
        for n_, own in owns.items():  # one place with a reading of its own: the reading of its form isn't used there
            t, p = words[n_]
            c = own['text']
            a = t.find(c)
            b = a + len(c)
            exact[c] += 1
            a -= bool(own['reads'].startswith(ocrwords.OKINA) and a and t[a - 1] in pagereads.OKINA_LIKE)
            rs = opwords.runs(p[a:b]) if p is not None else []
            parts = (
                opwords.share_out([cand[k][2][x:y] for k, x, y in rs], own['reads'])
                if rs and all(k < len(cand) for k, *_ in rs)
                else None
            )
            how = (
                'person'
                if persons[n_]
                else 'no_reading'
                if own.get('unread')
                else 'not_placed'
                if parts is None
                else 'kept'
                if own['reads'] == c
                else 'placed'
            )
            if not persons[n_] and any(
                k >= len(cand) or k in done for k, *_ in rs
            ):  # on a page read whole: what stands there now is the page's reading
                now = [(k, ocrwords.word_now(done.get(k, texts[k]), texts[k], x)) for k, x, _y in rs]
                said = []  # as a reader gives it: a spoken text stands for the characters of its operator
                for (k, x, _y), (_k, m) in zip(rs, now):
                    if k >= len(cand):
                        ck, i, _t = sp[k - len(cand)]
                        m = ocrwords.word_now(
                            done.get(k, texts[k]), _spoken_there(conts[ck][1], i, st[(ck, i)][4]['res']) or '', x
                        )
                    said.append(m)
                alone = len(rs) == 1 and rs[0][0] < len(cand) and rs[0][0] not in held
                how = 'in_page_reading' if own.get('unread') else ocrwords.beside_page_reading(own, said, alone)
                settled |= {(k, m.start()) for k, m in now if m}
                unclear |= {(k, c) for k, m in now if not m}
                if how == 'placed':
                    k, m = now[0]
                    x = m.start() + m.group(0).find(c)
                    before = own['reads'].startswith(ocrwords.OKINA) and texts[k][max(0, x - 1) : x] in tuple(
                        pagereads.OKINA_LIKE
                    )
                    rs, parts = [(k, x - before, x + len(c))], [own['reads']]
            by_place.append({**own, 'outcome': how})
            if how == 'placed':
                written.append((by_place[-1], [cand[k][:2] for k, *_ in rs]))
            (left_ if how == 'no_reading' else apart_)[c] += 1
            if how in ('not_placed', 'no_reading') and parts is None:
                unsure.add(c)
            if how != 'placed':
                continue
            for (k, x, y), s_ in zip(rs, parts):
                subs[k].append((x, y, s_))
            n_split += len(rs) > 1
            n_places += 1
        for t, p, theirs in (
            (*x, f_) for n_, (w, f_) in enumerate(zip(words, persons)) if n_ not in owns for x in apart(*w)
        ):
            f = form(t)
            glue = None
            if theirs:
                if f and p is not None:
                    exact[f[0]] += f[0] == ocrwords.core(t)
                    here[f[0]] += 1
                continue
            if not f:
                glue = run_together(t)
                if not glue:
                    continue
                f = glue[:3]
            c, a, b = f
            exact[c] += c == ocrwords.core(t)
            rs = opwords.runs(p[a:b]) if p is not None else []
            if any(k >= len(cand) or k in done for k, *_ in rs):
                here[c] += not glue
                continue
            if ocrwords.core(t) in away:
                un[c] += 1
                continue
            parts = opwords.share_out([cand[k][2][x:y] for k, x, y in rs], reads[c]) if rs else None
            if glue:
                (glued if glue[4] and parts else whole).append(
                    {'page': pno, 'text': ocrwords.core(t), 'form': c, 'word': glue[3]}
                )
                if not glue[4] or parts is None:
                    continue
                parts[0] = ' ' + parts[0]
            if parts is None:
                un[c] += 1
                continue
            for (k, x, y), s_ in zip(rs, parts):
                subs[k].append((x, y, s_))
            found[c] += 1
            n_split += len(rs) > 1
        # an operator whose run can't be followed letter by letter is read on its own, as is the text a page reading left as it was
        for k, (_ck, _i, t) in enumerate(cand + sp):
            if k not in loose and (k not in done or k >= len(cand) or k in held):
                continue
            for m in re.finditer(r'\S+', t):
                f = form(m.group(0))
                if not f:
                    continue
                c, a, b = f
                n = un if k in loose else here
                if (
                    k in loose and c in unsure or (k, c) in unclear
                ):  # it may be the place with a reading of its own: a person looks at it
                    continue
                if ocrwords.core(m.group(0)) in away:
                    if k not in loose and here[c]:  # a page's reading left it as the OCR had it
                        here[c] -= 1
                        un[c] += 1
                    continue
                if (k, m.start()) in settled:
                    continue
                if n[c]:
                    n[c] -= 1
                if k >= len(cand) or k in held:
                    covered[c] += 1
                    continue
                subs[k].append((m.start() + a, m.start() + b, reads[c]))
                found[c] += 1
        covered.update(here)
        for c, n in un.items():
            if n:
                missed[c][pno] = n
        wrap = _respelled(cand, conts, st, subs, words, loose)
        if wrap:
            rw, sp_n = _write_fixes(
                page, conts, wrap, st, olds={(ck, i): t for ck, i, t in cand}, fit=_fit(cand, subs, _drawn(words))
            )
            per_page[pno] = sum(len(w) for w in wrap.values())
            n_rewritten += rw
            n_spans += sp_n
            span_why.update(_SPAN_WHY if sp_n else {})
        for row_, ops in written:  # verify.py holds the run and the word against the place
            row_['runs'] = [
                list(x)
                for x in dict.fromkeys((None if ck == 'page' else skey(conts[ck][0]), st[(ck, i)][3]) for ck, i in ops)
            ]

    def row(t, r):
        gone = min(hidden[t], max(0, (expected.get(t) or 0) - exact[t]))  # on running heads and other text this run hid
        return {
            'text': t,
            'reads': r,
            'found': found[t],
            'expected': expected.get(t),
            **({'in_page_readings': covered[t]} if covered[t] else {}),
            **({'single_places': apart_[t]} if apart_[t] else {}),
            **({'unread_places': left_[t]} if left_[t] else {}),
            **({'note': reads[t]} if reads[t] != r else {}),
            **({'hidden': gone} if gone else {}),
            **({'not_placed': sum(missed[t].values()), 'not_placed_pages': sorted(missed[t])} if missed[t] else {}),
        }

    log['ocr_words'] = {
        'forms': len(fixes),
        'operators': sum(per_page.values()),
        'pages': sorted(per_page),
        'by_form': [row(t, r) for t, r in fixes.items()],
        'rewritten': n_rewritten,
        **({'spans': n_spans, 'spans_why': dict(span_why)} if n_spans else {}),  # #224: why a place got spoken text
        **({'by_place': sorted(by_place, key=lambda x: x['id'])} if by_place else {}),
        'fonts_without_map': sorted(no_decoder),
        **({'words_in_pieces': n_split} if n_split else {}),
        **({'run_together': glued} if glued else {}),
        **({'run_together_left': whole} if whole else {}),
    }
    if per_page:
        ok(
            'OCR words: printed spelling written into the OCR text'
            if n_rewritten
            else 'OCR words: printed spelling given as ActualText',
            sum(found.values()) + n_places,
        )
    lost = [x for x in by_place if x['outcome'] in ('not_found', 'not_placed')]
    if lost:
        log['deferred'].append(
            {
                'what': f'OCR words with a reading of their own that were not corrected: {len(lost)}',
                'why': "the pipeline can't follow the text there; a person checks each against the scan: "
                + ', '.join(f'"{x["text"]}", read as "{x["reads"]}" (PDF {x["page"]})' for x in lost),
                'pages': sorted({x['page'] for x in lost}),
            }
        )
    unread = [x for x in by_place if x['outcome'] == 'no_reading']
    if unread:
        log['deferred'].append(
            {
                'what': f'OCR words left with their OCR spelling in single places: {len(unread)}',
                'why': 'the scan may print these words in two ways, and the AI gave no usable reading of these places. The reading of the same word elsewhere '
                'was not used here. A person checks each against the scan: '
                + ', '.join(f'"{x["text"]}" (PDF {x["page"]})' for x in unread),
                'pages': sorted({x['page'] for x in unread}),
            }
        )
    other = [x for x in by_place if x['outcome'] == 'page_differs']
    if other:
        log['deferred'].append(
            {
                'what': f'OCR words that the AI read in two ways: {len(other)}',
                'why': "the AI read each of these words from its own crop and once more with its whole page. The page's reading stands, and it is another one "
                "or can't be compared, so a person checks the word against the scan: "
                + ', '.join(f'"{x["text"]}", from its crop "{x["reads"]}" (PDF {x["page"]})' for x in other),
                'pages': sorted({x['page'] for x in other}),
            }
        )
    rows = log['ocr_words']['by_form']
    short = [x for x in rows if x.get('not_placed')]
    missing = [
        x['text'] for x in rows if not x['found'] and not any(x.get(k) for k in ocrwords.MET)
    ]  # met only on pages read whole, or hidden: handled there
    if short:
        log['deferred'].append(
            {
                'what': f'OCR word forms not corrected in every place: {len(short)}',
                'why': "the pipeline can't follow the text there; a person checks each page against the scan: "
                + ', '.join('{} ({} of {} places)'.format(x['text'], *ocrwords.placed(x)) for x in short),
                'pages': sorted({p for x in short for p in x['not_placed_pages']}),
            }
        )
    if missing:
        log['deferred'].append(
            {
                'what': f'{len(missing)} OCR word forms with a reading were not found in the page text',
                'why': "each may be drawn in a form several pages share, or in text the pipeline can't follow; a person checks them: "
                + ', '.join(missing),
            }
        )


# ================================================================== page readings: each OCR word on a Hawaiian page given its printed spelling at its own place
_FORM_USES = None


def _form_uses():
    """How many times each form XObject is drawn from a page (by object), counted once per run."""
    global _FORM_USES
    if _FORM_USES is None:
        _FORM_USES = collections.Counter()
        for pg in pages:
            for ins in _parsed(pg):
                if str(ins.operator) == 'Do':
                    x = ((pg.obj.get('/Resources') or {}).get('/XObject') or {}).get(ins.operands[0])
                    if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form':
                        _FORM_USES[x.objgen] += 1
    return _FORM_USES


def _page_text_ops(page, no_decoder=None, spanned=None, state=None, other=None):
    """The page's OCR text in drawing order: [(container, instruction index, text)] for each text-showing operator in
    tagged content (an MCID, not an artifact, not already in an ActualText span), and {container key: (container,
    instructions)}. A form XObject drawn from only this one place is followed (OCRmyPDF 17 draws each page's OCR layer
    in its own form, with its own MCIDs); a shared form is not, since a change there would show wherever it is drawn.
    spanned: a list that gets the operators already inside an ActualText span, in the same shape (to count, not change).
    state: a dict that gets {(container key, instruction index): (font, text render mode, horizontal scaling, MCID of its run,
    {fs, tc, tw: the font size, letter and word spacing; name: the font's resource name; res: the resources it is in})} per candidate.
    other: a list that gets the page's remaining text operators (decoration, untagged, already in a span), in the same shape."""
    conts, cand, decs = {}, [], {}

    def walk(c, ckey, res, depth, tr=0, tz=100.0, more=(0.0, 0.0, 0.0, None)):
        fs, tc, tw, fname = more
        fonts = (res.get('/Font') or {}) if res is not None else {}
        xobjs = (res.get('/XObject') or {}) if res is not None else {}
        ins_list = _parsed(c)
        conts[ckey] = (c, ins_list)
        stack, gs, cur, mcs = [], [], None, []
        for i, ins in enumerate(ins_list):
            op, ops = str(ins.operator), ins.operands
            if op == 'Tr' and ops:
                tr = int(ops[0])
            elif op == 'Tz' and ops:
                tz = float(ops[0])
            elif op == 'Tc' and ops:
                tc = float(ops[0])
            elif op == 'Tw' and ops:
                tw = float(ops[0])
            elif op == '"' and len(ops) > 2:
                tw, tc = float(ops[0]), float(ops[1])
            if op in ('BDC', 'BMC'):
                props = tagfix.bdc_props(ops, res) if op == 'BDC' else None  # a named property list too (review 04 H1)
                stack.append(
                    'art'
                    if str(ops[0]) == '/Artifact'
                    else 'at'
                    if props is not None and '/ActualText' in props
                    else 'mc'
                    if props is not None and '/MCID' in props
                    else 'x'
                )
                mcs.append(
                    int(props.MCID) if props is not None and '/MCID' in props and isinstance(props.MCID, int) else None
                )
            elif op == 'EMC':
                if stack:
                    stack.pop()
                if mcs:
                    mcs.pop()
            elif op == 'q':
                gs.append((cur, tr, tz, fs, tc, tw, fname))
            elif op == 'Q':
                if gs:
                    cur, tr, tz, fs, tc, tw, fname = gs.pop()
            elif op == 'Tf':
                cur = fonts.get(ops[0])
                fs, fname = float(ops[1]), str(ops[0])
            elif op == 'Do' and depth < 3 and 'art' not in stack and 'at' not in stack:
                x = xobjs.get(ops[0])
                if (
                    isinstance(x, pikepdf.Stream)
                    and str(x.get('/Subtype')) == '/Form'
                    and _form_uses()[x.objgen] == 1
                    and x.objgen not in conts
                ):
                    walk(x, x.objgen, x.get('/Resources') or res, depth + 1, tr, tz, (fs, tc, tw, fname))
            elif (
                op in TEXT_OPS
                and cur is not None
                and 'mc' in stack
                and 'art' not in stack
                and ('at' not in stack or spanned is not None)
            ):
                key = cur.objgen if cur.objgen != (0, 0) else id(cur)
                if key not in decs:
                    decs[key] = _decoder(cur)
                if decs[key] is None:
                    if no_decoder is not None:
                        no_decoder.add(_font_name(cur))
                    continue
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                (spanned if 'at' in stack else cand).append((ckey, i, ''.join(decs[key](bytes(s)) for s in strs)))
                if state is not None:
                    state[(ckey, i)] = (
                        cur,
                        tr,
                        tz,
                        next((m for m in reversed(mcs) if m is not None), None),
                        {'fs': fs, 'tc': tc, 'tw': tw, 'name': fname, 'res': res},
                    )
            elif other is not None and op in TEXT_OPS and cur is not None:
                key = cur.objgen if cur.objgen != (0, 0) else id(cur)
                if key not in decs:
                    decs[key] = _decoder(cur)
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                if decs[key] is not None:
                    other.append((ckey, i, ''.join(decs[key](bytes(s)) for s in strs)))

    walk(page, 'page', page.obj.get('/Resources'), 0)
    return cand, conts


_FONT_MAPS = {}  # font objgen -> its ToUnicode as {code: text} and back, with codes added


def _ocr_font_map(f):
    """The text map of an OCR layer font whose text can be rewritten in place, or None. Only the shape OCRmyPDF writes:
    Type0, Identity-H, a ToUnicode CMap of single codes only (bfchar) and a CIDToGIDMap stream (new codes get a real glyph,
    never .notdef: PDF/UA 7.21.8). Widths come from /W and /DW, so a rewritten word keeps its width by its Tz."""
    if f is None or f.objgen == (0, 0):
        return None
    if f.objgen in _FONT_MAPS:
        return _FONT_MAPS[f.objgen]
    m = None
    try:
        d = (
            f.DescendantFonts[0]
            if str(f.get('/Subtype')) == '/Type0' and str(f.get('/Encoding')) == '/Identity-H'
            else None
        )
        tu = f.get('/ToUnicode')
        if d is not None and isinstance(tu, pikepdf.Stream) and isinstance(d.get('/CIDToGIDMap'), pikepdf.Stream):
            src = tu.read_bytes().decode('latin-1')
            if 'bfrange' not in src and 'beginbfchar' in src:
                cmap = {}
                for blk in re.findall(r'beginbfchar(.*?)endbfchar', src, re.S):
                    for a, b in re.findall(r'<([0-9A-Fa-f]{4})>\s*<([0-9A-Fa-f]+)>', blk):
                        cmap[int(a, 16)] = bytes.fromhex(b).decode('utf-16-be')
                widths, W = {}, list(d.get('/W') or [])
                k = 0
                while k < len(W):
                    a = int(W[k])
                    if isinstance(W[k + 1], pikepdf.Array):
                        for j, w in enumerate(W[k + 1]):
                            widths[a + j] = float(w)
                        k += 2
                    else:
                        for c in range(a, int(W[k + 1]) + 1):
                            widths[c] = float(W[k + 2])
                        k += 3
                if cmap:
                    m = {
                        'font': f,
                        'cmap': cmap,
                        'rev': {v: k for k, v in sorted(cmap.items(), reverse=True)},
                        'added': {},
                        'widths': widths,
                        'dw': float(d.get('/DW', 1000)),
                    }
    except Exception:
        m = None
    _FONT_MAPS[f.objgen] = m
    return m


def _encode(m, text):
    """text as 2-byte codes of the font m, adding a code (and its ToUnicode entry) for each character it lacks."""
    out = bytearray()
    for ch in text:
        if ch not in m['rev']:
            code = max(m['cmap']) + 1
            if code > 0xFFFF:
                return None
            m['cmap'][code] = ch
            m['rev'][ch] = code
            m['added'][code] = ch
            base = unicodedata.normalize('NFD', ch)[
                0
            ]  # the width of the letter without its mark (ō as o), else the default
            m['widths'][code] = (
                float(hidfont.width(ch))
                if m.get('hidden')
                else m['widths'].get(m['rev'][base], m['dw'])
                if base in m['rev'] and base != ch
                else m['dw']
            )
        out += m['rev'][ch].to_bytes(2, 'big')
    return bytes(out)


def _width(m, codes):
    return sum(m['widths'].get(c, m['dw']) for c in codes)


def _finish_font_maps():
    """Writes each changed OCR font's ToUnicode (bfchar blocks of 100) and gives its new codes a real glyph: the glyph of
    the letter without its mark (ō → o), else the font's first non-empty glyph. The text is invisible: only the code's
    meaning matters, and PDF/UA forbids .notdef."""
    for m in _FONT_MAPS.values():
        if not m or not m['added']:
            continue
        f = m['font']
        d = f.DescendantFonts[0]
        g = bytearray(d.CIDToGIDMap.read_bytes())
        gid = lambda c: int.from_bytes(g[2 * c : 2 * c + 2], 'big') if 2 * c + 2 <= len(g) else 0
        first = next((gid(c) for c in sorted(m['cmap']) if c not in m['added'] and gid(c)), 1)
        for code, ch in sorted(m['added'].items()):
            base = unicodedata.normalize('NFD', ch)[0]
            want = (
                hidfont.glyph(ch)
                if m.get('hidden')
                else gid(m['rev'][base])
                if base in m['rev'] and m['rev'][base] not in m['added']
                else 0
            )
            if len(g) < 2 * code + 2:
                g += b'\x00' * (2 * code + 2 - len(g))
            g[2 * code : 2 * code + 2] = (want or first).to_bytes(2, 'big')
        d.CIDToGIDMap.write(bytes(g))
        if '/W' in d or any(m['widths'][c] != m['dw'] for c in m['added']):
            W = d.get('/W') or pikepdf.Array()
            for code in sorted(m['added']):
                W.append(code)
                W.append(pikepdf.Array([m['widths'][code]]))
            d.W = W
        items = sorted(m['cmap'].items())
        blocks = []
        for k in range(0, len(items), 100):
            part = items[k : k + 100]
            blocks.append(
                f'{len(part)} beginbfchar\n'
                + ''.join(f'<{c:04X}> <{t.encode("utf-16-be").hex().upper()}>\n' for c, t in part)
                + 'endbfchar\n'
            )
        f.ToUnicode.write(
            (
                '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo\n<</Registry (Adobe)\n/Ordering (UCS)\n'
                '/Supplement 0\n>> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\n'
                'endcodespacerange\n'
                + ''.join(blocks)
                + 'endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
            ).encode('latin-1')
        )
        m['added'] = {}


_REWRITTEN = collections.defaultdict(list)  # page objgen -> the original text of each operator rewritten in place
_REWRITES = collections.defaultdict(
    list
)  # page objgen -> [old text, new text] per operator rewritten, in drawing order
_REWRITE_AT = collections.defaultdict(
    list
)  # page objgen -> [stream, MCID] of each of those operators' runs (review 10 F10), and
# True after them where the text is part of a longer word of its run (#224: a word in pieces)
# #215: per run (page, MCID), what the OCR rewrites and spoken-text fixes changed there, for the steps that read the run later
_RUN_DELTA = collections.Counter()  # (page, MCID) -> character codes added (+) or taken out (-) by a rewrite in place
_RUN_REWRITTEN = set()  # (page, MCID) runs whose OCR text was rewritten in place
_RUN_SUBS = collections.defaultdict(
    list
)  # (page, MCID) -> [(old text, new text)] per operator changed (rewritten or spoken text)
# #224: which of the source's characters each code of a run stands for, so that the language step still finds its places in a run
# with corrected words: (page, MCID) -> [(first source character, last, the character now, or None where it is the source's own)],
# or None: not known. A word the OCR missed stands for none: '\0' before its character
_RUN_MAP = {}


def _map_stretch(was, codes, new):
    """The codes of a changed stretch: word by word when both hold as many words, else the whole stretch. was: their entries before;
    codes: their text; new: the text now."""
    old = ''.join(codes)
    at = [k for k, c in enumerate(codes) for _ in c]
    a, b = [x.span() for x in re.finditer(r'\S+', old)], [x.span() for x in re.finditer(r'\S+', new)]
    lo, hi = was[0][0], was[-1][1]
    if len(a) != len(b) or not a:
        return [(lo, hi, ch) for ch in new]
    out = []
    for j, ch in enumerate(new):
        k = next((k for k, (x, y) in enumerate(b) if x <= j < y), None)
        if k is not None:
            g = was[at[a[k][0]] : at[a[k][1] - 1] + 1]
        else:
            n = sum(1 for x, y in b if y <= j)
            g = was[at[a[n - 1][1] - 1] + 1 if n else 0 : at[a[n][0]] if n < len(a) else len(was)] or [
                was[-1] if n else was[0]
            ]
        out.append((g[0][0], g[-1][1], ch))
    return out


def now_cut(pno, m, f, l):
    """(first, last) of the run's codes now for the source's characters f to l, a word cut in the middle taken whole, or None."""
    mp, rc = _RUN_MAP[(pno, m)], run_chars(pno, m)
    f0, l0 = f, l
    while True:
        cut = [
            (lo, hi)
            for lo, hi, ch in mp
            if hi < len(rc) and (lo < f <= hi or lo <= l < hi) and not (ch or '').startswith('\0')
        ]
        if not cut:
            break
        f, l = min(f, *(x for x, _ in cut)), max(l, *(y for _, y in cut))
    for g in (''.join(c['text'] for c in rc[f:f0]).lstrip(), ''.join(c['text'] for c in rc[l0 + 1 : l + 1]).rstrip()):
        if any(ch.isalnum() for ch in g) and any(ch.isspace() for ch in g):
            return None
    us = [k for k, (lo, hi, _ch) in enumerate(mp) if lo >= f and hi <= l]
    return (us[0], us[-1]) if us and us[-1] - us[0] + 1 == len(us) else None


def now_chars(pno, m):
    rc = run_chars(pno, m)
    return [rc[lo]['text'] if c is None else c.lstrip('\0') for lo, _hi, c in _RUN_MAP[(pno, m)]]


def text_now(pno, m, a, b):
    """The source's characters a to b of a run as the output has them."""
    g = now_cut(pno, m, a, b) if _RUN_MAP.get((pno, m)) else None
    return (
        ''.join(now_chars(pno, m)[g[0] : g[1] + 1]) if g else ''.join(c['text'] for c in run_chars(pno, m)[a : b + 1])
    )


def run_text_now(pno, m, text):
    """The run's text as a reader now gets it: text (its characters as read from the source) with each operator's change
    made (#215: bookmarks follow a person's correction and the AI's page reading)."""
    at = 0  # #224: in drawing order, so a short piece ("a") is found at its own place
    for sub in _RUN_SUBS.get((pno, m), []):
        if sub is None:
            at = 0
            continue
        old, new = sub
        o, n = old.strip(), new.strip()
        if o and o in text:
            j = text.find(o, at)
            j = text.find(o) if j < 0 else j
            if new[-1:] == ' ' and not text[j + len(o) : j + len(o) + 1].isspace():
                n += ' '  # the space written after a word on its side (_write_fixes)
            text = text[:j] + n + text[j + len(o) :]
            at = j + len(n)
        elif not o or len(_RUN_SUBS[(pno, m)]) == 1:
            text = new
            at = 0
    return text


# #224: the hidden font (lib/hidfont.py). An OCR layer not in OCRmyPDF's shape has no room in its own font for new letters, and
# spoken text reaches few readers there: a corrected word is written in a blank font of the pipeline's own, at the old word's place
_HID, _HID_DEC = {}, {}  # vertical? -> the font's map; layer font -> its decoder
STRETCH = 1.25  # a short word is stretched no further over the old word's room, the rest stays empty: Preview takes the gap after wide letters for no space


def _hidden_map(vertical):
    if vertical not in _HID:
        f = hidfont.blank_font(pdf, vertical)
        w = 1000.0 if vertical else float(hidfont.CELL)
        _HID[vertical] = _FONT_MAPS[f.objgen] = {
            'font': f,
            'cmap': {1: ' '},
            'rev': {' ': 1},
            'added': {1: ' '},
            'widths': {1: w if vertical else float(hidfont.width(' '))},
            'dw': w,
            'hidden': not vertical,
        }
    return _HID[vertical]


def _hidden(ins, st):
    """(the operator's codes, does its text run down the page) when its words can be written in the hidden font, or None: visible text, a
    font whose letters or widths can't be followed, text that runs backwards."""
    if not st or len(st) < 5 or st[0] is None or st[1] != 3 or st[2] <= 0 or st[4]['fs'] <= 0:
        return None
    f = st[0]
    key = f.objgen if f.objgen != (0, 0) else id(f)
    if key not in _HID_DEC:
        _HID_DEC[key] = (_decoder(f), hidfont.widths(f), f)
    dec, wd, _f = _HID_DEC[key]
    g = hidfont.glyphs(ins, dec, wd, st[4]) if dec else None
    if not g or not g[0]:
        return None
    way = -1 if g[1] else 1
    if any(x[2] * way < -0.5 * st[4]['fs'] for x in g[0]) or sum(x[2] for x in g[0]) * way <= 0.001 * st[4]['fs']:
        return None
    return g


def _hidden_name(fonts, m):
    """The name m's font has in these resources: never one the page already uses for another font (a remediated PDF used as a source has /HC0)."""
    nm = 'HCV' if str(m['font'].Encoding) == '/Identity-V' else 'HC'
    k = next(k for k in itertools.count() if f'/{nm}{k}' not in fonts or fonts[f'/{nm}{k}'].objgen == m['font'].objgen)
    fonts[f'/{nm}{k}'] = m['font']
    return f'/{nm}{k}'


_ins = lambda ops, op: pikepdf.ContentStreamInstruction(ops, pikepdf.Operator(op))


def _hidden_text(text, adv, tail, vertical, st, whole=False, spaced=1.0):
    """The instructions that draw text in the hidden font over a stretch adv wide (before Tz; tail of it is the spacing after its last letter),
    the layer's font and spacing put back, the pen at the stretch's end. whole: the text goes on at once after it, so it fills the stretch.
    spaced: how far apart the old letters stood, as a share of their own widths."""
    tz, x = st[2], st[4]
    m = _hidden_map(vertical)
    nm = _hidden_name(x['res']['/Font'], m)
    c = _encode(m, text)
    n = len(c) // 2
    rest = 0
    fs = (
        min(x['fs'], round(-adv / n, 4)) if vertical else x['fs']
    )  # down the page Tz does nothing: smaller letters where more must fit
    out = [_ins([pikepdf.Name(nm), fs], 'Tf')]
    if vertical:
        out.append(_ins([round((adv + n * fs) / n, 5)], 'Tc'))
    else:
        w = hidfont.units(text) / 1000 * x['fs']
        inner = adv - tail
        z = inner / w if whole else min(inner / w, STRETCH * (spaced if spaced > 1.5 else 1))
        rest = adv - z * w
        out += [_ins([0], 'Tc'), _ins([round(z * tz, 4)], 'Tz')]
    if x['tw']:
        out.append(_ins([0], 'Tw'))
    out += [_ins([pikepdf.String(c)], 'Tj'), _ins([pikepdf.Name(x['name']), x['fs']], 'Tf'), _ins([x['tc']], 'Tc')]
    if not vertical:
        out.append(_ins([tz], 'Tz'))
    if x['tw']:
        out.append(_ins([x['tw']], 'Tw'))
    if abs(rest) > 0.001 * x['fs']:
        out.append(_ins([pikepdf.Array([round(-rest / x['fs'] * 1000, 4)])], 'TJ'))
    return out, n


def _hidden_sideways(text, adv, st, tlm, at, whole, size):
    """The instructions that draw Latin words turned a quarter to the right, down a column, over a stretch adv long that begins at down the
    line from its matrix tlm; the layer's font, the line's matrix and the pen are put back. whole: as _hidden_text (Chrome's engine reads a space in the room left).
    size: the matrix's first two numbers, or those of the piece the word goes on in."""
    tz, x = st[2], st[4]
    fs = x['fs']
    m = _hidden_map(False)
    nm = _hidden_name(x['res']['/Font'], m)
    c = _encode(m, text)
    a, b_, c_, d, e, f = tlm
    dx = -0.35 * fs  # the column's middle runs through the words'
    turn = [-c_, -d, *size, e + dx * size[0] + at * c_, f + dx * size[1] + at * d]
    w = hidfont.units(text) / 1000 * fs
    out = [
        _ins([pikepdf.Name(nm), fs], 'Tf'),
        _ins([0], 'Tc'),
        _ins([round((-adv / w if whole else min(-adv / w, STRETCH)) * 100, 4)], 'Tz'),
    ] + ([_ins([0], 'Tw')] if x['tw'] else [])
    out += [
        _ins([round(v, 5) for v in turn], 'Tm'),
        _ins([pikepdf.String(c)], 'Tj'),
        _ins([pikepdf.Name(x['name']), fs], 'Tf'),
        _ins([x['tc']], 'Tc'),
        _ins([tz], 'Tz'),
    ]
    if x['tw']:
        out.append(_ins([x['tw']], 'Tw'))
    return out + [
        _ins([round(v, 5) for v in tlm], 'Tm'),
        _ins([pikepdf.Array([pikepdf.String(b''), round(-(at + adv) / fs * 1000, 4)])], 'TJ'),
    ], len(c) // 2


def _hidden_kept(g, st):
    """The instructions that draw the letters g of a line printed down the page as they are, each at its own place, in the hidden font: PDFium
    (Chrome) reads no text down the page in most layers' own fonts, and a corrected word alone, without its line, says little."""
    x = st[4]
    fs = x['fs']
    m = _hidden_map(True)
    nm = _hidden_name(x['res']['/Font'], m)
    arr = []
    for y in g:
        arr += [pikepdf.String(_encode(m, y[1])), round(-(y[2] + fs) / fs * 1000, 4)]
    return (
        [_ins([pikepdf.Name(nm), fs], 'Tf'), _ins([0], 'Tc')]
        + ([_ins([0], 'Tw')] if x['tw'] else [])
        + [_ins([pikepdf.Array(arr)], 'TJ'), _ins([pikepdf.Name(x['name']), fs], 'Tf'), _ins([x['tc']], 'Tc')]
        + ([_ins([x['tw']], 'Tw')] if x['tw'] else [])
    )


def _hidden_ops(gl, vertical, st, segs, goes_on=False, tlm=None, side={}):
    """The instructions that draw segs (hidfont.segments): [(instruction, its source text or None, codes added, the stretch's number)]. Kept
    stretches stay in the layer's font, changed ones go into the hidden font. goes_on: the operator's last word goes on in the next operator.
    side: {a stretch that lies on its side, from the line's matrix tlm: its size, as _hidden_sideways takes it}."""
    out = []
    fs = st[4]['fs']
    for j, (a, b, t) in enumerate(segs):
        g = gl[a:b]
        was = ''.join(y[1] for y in g)
        adv, tail = hidfont.room(g)
        if t is None and vertical and all(len(y[1]) == 1 for y in g):
            out += [(x, was if str(x.operator) == 'TJ' else None, 0, j) for x in _hidden_kept(g, st)]
        elif t is None:
            arr, buf = [], b''
            for y in g:
                buf += y[0]
                if y[3]:
                    arr += ([pikepdf.String(buf)] if buf else []) + [round(y[3], 4)]
                    buf = b''
            if buf:
                arr.append(pikepdf.String(buf))
            out.append(
                (
                    _ins([pikepdf.Array(arr)], 'TJ') if any(y[3] for y in g) else _ins([pikepdf.String(buf)], 'Tj'),
                    was,
                    0,
                    j,
                )
            )
        elif not t:
            out.append(
                (
                    _ins([pikepdf.Array([pikepdf.String(b'')] * vertical + [round(-adv / fs * 1000, 4)])], 'TJ'),
                    was,
                    -sum(1 for y in g if y[0]),
                    j,
                )
            )  # taken out: only its room
        else:
            after = next(
                (x for x in (u if u is not None else ''.join(y[1] for y in gl[c:d]) for c, d, u in segs[j + 1 :]) if x),
                None,
            )
            on = goes_on if after is None else not after[0].isspace() and tail <= fs / 6
            if vertical:
                tail = 0
            if j in side:
                ops, n = _hidden_sideways(t, adv, st, tlm, sum(y[2] for y in gl[:a]), on, side[j])
            else:
                ops, n = _hidden_text(
                    t,
                    adv,
                    min(tail, 0) if on else tail,
                    vertical,
                    st,
                    whole=on or bool(scripts.CJK.match(t.rstrip()[-1:] or ' ')),
                    spaced=(adv - tail) / (sum(abs(y[4]) for y in g) or adv),
                )
            for x in ops:
                out.append(
                    (
                        x,
                        was if str(x.operator) == 'Tj' else None,
                        n - sum(1 for y in g if y[0]) if str(x.operator) == 'Tj' else 0,
                        j,
                    )
                )
    return out


def _forget_content(pno, c, ckey):
    """A container's text was written: the counts and reads kept for the language step are read again from it (#215)."""
    _REWRITTEN_PAGES.clear()
    if ckey == 'page':
        for d in (_CONTENT, _PCOUNT):
            d.pop(pno, None)
        _SPOKEN.pop((pno, None), None)
    else:
        for d in (_FINS, _FBYTES, _FCOUNT, _FPROPS):
            d.pop(c.objgen, None)
        _SPOKEN.pop((pno, c.objgen), None)


_ADDED = collections.defaultdict(list)  # #215: page objgen -> [OCR word, words written in the gap after it]
_RW_KEYS = set()  # (container key, instruction index) rewritten in place by the last _write_fixes
_SPAN_WHY = (
    collections.Counter()
)  # why the last _write_fixes wrapped an operator in spoken text: 'draft', 'visible', 'font'
_SOURCE = {}  # #224: (page objgen, container key) -> {instruction index: the source's text of an operator rewritten or added}
_PAIR = {}  # #224: as _SOURCE, for the stretches kept of an operator that was split: (its [old, new] in _REWRITES, that text's parts,
#   the list this stretch is in, its place there). A later step's change of it goes into the same pair, so verify has one pair a source operator
_flat = lambda p: p if isinstance(p, str) else ''.join(map(_flat, p))


def _log_rewrites():
    """log['ocr_text_rewritten']: {page: [[old, new], …]}, what verify.py allows to differ in the page text. A word the OCR
    missed, written in the gap after an OCR word (#215), is in that word's pair (its marked content reads both), and listed
    again in log['ocr_text_added']: {page: [[OCR word, added words], …]}."""
    num = {p.obj.objgen: n for n, p in enumerate(pages, 1)}
    log['ocr_text_rewritten'] = {str(num[k]): v for k, v in sorted(_REWRITES.items(), key=lambda kv: num[kv[0]]) if v}
    log['ocr_text_rewritten_at'] = {
        str(num[k]): _REWRITE_AT[k] for k, v in sorted(_REWRITES.items(), key=lambda kv: num[kv[0]]) if v
    }
    if _ADDED:
        log['ocr_text_added'] = {str(num[k]): v for k, v in sorted(_ADDED.items(), key=lambda kv: num[kv[0]]) if v}


def _text_units(m, text):
    """text's glyph widths (1/1000 em) in the OCR font m, as _encode would write it, without adding any code."""
    out = 0.0
    for ch in text:
        if ch in m['rev']:
            out += m['widths'].get(m['rev'][ch], m['dw'])
            continue
        base = unicodedata.normalize('NFD', ch)[0]
        out += m['widths'].get(m['rev'][base], m['dw']) if base in m['rev'] and base != ch else m['dw']
    return out


def _gap_after(page, conts, cand, ci, st, text, lays):
    """#215: the gap the OCR left after candidate ci's word on its line, wide enough for text (lib/ocrgap), or (None, why).
    The word must be invisible text apply.py can write: in its own OCR font (_ocr_font_map) or in the hidden font (_hidden, #224: across
    the page only); lays caches each container's layout."""
    ckey, i, _t = cand[ci]
    f, tr, _tz = (tuple(st.get((ckey, i)) or (None, 0, 100.0)))[:3]
    m = _ocr_font_map(f) if tr == 3 and str(conts[ckey][1][i].operator) == 'Tj' else None
    hid = _hidden(conts[ckey][1][i], st.get((ckey, i))) if m is None else None
    if m is None and (hid is None or hid[1]):
        return None, "its font can't be written"
    j = next((cand[k][1] for k in range(ci + 1, len(cand)) if cand[k][0] == ckey and cand[k][2].strip()), None)
    if j is None:
        return None, 'no word after it on the line'
    lay = _ocr_layout(page, conts, ckey, lays)
    g, why = ocrgap.gap(lay, i, j, _text_units(m, text) if m else hidfont.units(text))
    if g:
        g.update(a=lay[i]['tlm'][0], fs=lay[i]['fs'], tc=lay[i]['tc'])
    return g, why


def _ocr_layout(page, conts, ckey, lays):
    """Where each text operator of a container stands (lib/ocrgap.layout); lays caches it."""
    if ckey not in lays:
        c = conts[ckey][0]
        res = (
            (_inherited(page, '/Resources') or {})
            if ckey == 'page'
            else (c.get('/Resources') or _inherited(page, '/Resources') or {})
        )

        def width(font, b):
            fm = _ocr_font_map(font)
            if fm is None:  # #224: another program's layer, by its font's own widths
                wd = hidfont.widths(font) if font is not None else None
                if wd is None or wd[2] or len(b) % wd[0]:
                    return None
                cs = [int.from_bytes(b[k : k + wd[0]], 'big') for k in range(0, len(b), wd[0])]
                return sum(map(wd[1], cs)), len(cs), cs.count(32) if wd[0] == 1 else 0
            if len(b) % 2:
                return None
            cs = [int.from_bytes(b[k : k + 2], 'big') for k in range(0, len(b), 2)]
            return _width(fm, cs), len(cs)

        lays[ckey] = ocrgap.layout(conts[ckey][1], {str(k): v for k, v in (res.get('/Font') or {}).items()}, width)
    return lays[ckey]


def _ocr_places(L, cand, page, conts, lays):
    """#227: one OCR line's words with their places, as cjkocr.stretches takes them: [(text, x0, x1, type size)], None where the layout
    doesn't know the place or the text matrix turns the line. An upright line OCRmyPDF turned with cm has its places down the column."""
    out = []
    for ci in L:
        ckey, i, t = cand[ci]
        g = _ocr_layout(page, conts, ckey, lays).get(i)
        out.append(
            (t.strip(), g['x0'], g['x1'], g['fs'] * g['tlm'][0])
            if g and not g['skew']
            else (t.strip(), None, None, None)
        )
    return out


def _run_map(pno, m, ins_list, res, at):
    """Read the run m for _RUN_MAP as its codes stand now; at gets {instruction index: [m, its first code's number in the run, codes]}."""
    try:
        a, z = mcsplit.find_run(ins_list, m, res)
        s = mcsplit._scan_state(ins_list, 0, a, [0, None, []], res.get('/Font'))
        us = mcsplit._run_segs_units(ins_list, res.get('/Font'), a, z, s, s[0] > 0)[1]
    except (mcsplit.Refuse, TypeError):
        _RUN_MAP[(pno, m)] = None
        return
    mp = _RUN_MAP.setdefault((pno, m), [(k, k, None) for k in range(len(us))])
    if mp is not None and len(mp) != len(us):
        _RUN_MAP[(pno, m)] = None
    for k, u in enumerate(us):
        at.setdefault(u['i'], [m, k, 0])[2] += 1


def _write_fixes(page, conts, wrap, state, spans=False, olds=None, adds=None, fit=None):
    """wrap: {container key: {instruction index: printed spelling}}. An operator of an invisible OCR layer (render mode 3)
    in a font _ocr_font_map can rewrite gets the printed spelling as its own text, at the same width (Tz around it):
    every reader then has it (Acrobat's Read Out Loud and selection skip a word whose ActualText span sits inside its
    marked content in this layer, issue #49). In another program's OCR layer the words that change go into the hidden font
    (_hidden_ops, #224), the rest of the operator stays as it was. Any other operator is wrapped in /Span <</ActualText (…)>> BDC … EMC,
    and _SPAN_WHY counts why: 'draft', 'visible' text, a 'font' whose letters can't be followed.
    spans: every operator is wrapped, none rewritten (#119 4b: a person's approved draft is spoken text only).
    olds: {(container key, instruction index): the operator's text}, for the
    run's text as read later (bookmarks). fit: _fit's places, for the hidden font. Each changed operator's run is noted (_RUN_SUBS; a rewrite also in _RUN_DELTA and
    _RUN_REWRITTEN; one in the hidden font in _RUN_MAP), and what the language step read from the container is read again.
    adds: {(container key, instruction index): {text, tx, width, a, fs, tc}} (#215): words the OCR missed, written after
    that operator (inside its marked content) as a Tj of their own in its OCR font, moved by tx to the gap's start and
    scaled (Tz) to fill its width (lib/ocrgap), the line matrix and Tz then put back; in the hidden font, from where the pen stands and
    back. The operator's run notes them as part of its text (_RUN_SUBS, _RUN_DELTA, _REWRITES' pair for it) and _ADDED lists them.
    -> (operators rewritten, operators wrapped)."""
    n_rw = n_sp = 0
    pno = pidx.get(page.obj.objgen)
    adds = adds or {}
    _RW_KEYS.clear()
    _SPAN_WHY.clear()

    def put_added(out, ckey, i, st_, mc, rewritten):
        ad = adds.get((ckey, i))
        n_out = len(out) - 1
        if not ad:
            return
        m = _ocr_font_map(st_[0])
        tz = st_[2]
        before = (olds or {}).get((ckey, i), '')
        text = ad['text']
        if m is None:
            # a space on both sides, whatever the layer has there: the next word may stand in the same run
            text = ('' if wrap.get(ckey, {}).get(i, before)[-1:].isspace() else ' ') + text.strip() + ' '
            W = ad['width'] / ad['a'] / (tz / 100.0)
            ops, n = _hidden_text(text, W, 0, False, st_, whole=True)
            k = next(k for k, x in enumerate(ops) if str(x.operator) == 'Tj')
            src[len(out) + k] = ''
            out += ops + [_ins([pikepdf.Array([round(W / st_[4]['fs'] * 1000, 4)])], 'TJ')]
        else:
            codes_ = _encode(m, text)
            if not codes_:
                return
            cs = [int.from_bytes(codes_[k : k + 2], 'big') for k in range(0, len(codes_), 2)]
            n = len(cs)
            adv = (_width(m, cs) / 1000.0 * ad['fs'] + ad['tc'] * n) * ad['a']
            if adv <= 0:
                return
            out += [
                _ins([round(ad['tx'], 4), 0], 'Td'),
                _ins([round(100.0 * ad['width'] / adv, 4)], 'Tz'),
                _ins([pikepdf.String(codes_)], 'Tj'),
                _ins([tz], 'Tz'),
                _ins([round(-ad['tx'], 4), 0], 'Td'),
            ]
            src[len(out) - 3] = ''  # words the source doesn't have
        mp = _RUN_MAP.get((pno, mc))
        if mp and i in at_:
            if m:
                _RUN_MAP[(pno, mc)] = None
            else:
                k = at_[i][1] + at_[i][2]
                h = mp[k - 1][1]
                edits_[mc].append((k, k, [(h, h + 1, '\0' + ch) for ch in text]))
        if rewritten and i in noted:
            pair, all_, in_, j = noted[i]
            in_[j] = [in_[j], text]
            pair[1] = _flat(all_)
        elif rewritten:
            _REWRITES[page.obj.objgen][-1][1] += text
        elif i in noted:
            pair, all_, in_, j = noted[i]
            in_[j] = [in_[j], text]
            pair[1] = _flat(all_)
            keeps[n_out] = (pair, all_, in_[j], 0)
        else:
            pair = [before, before + text]
            _REWRITES[page.obj.objgen].append(pair)
            all_ = [before, text]
            keeps[n_out] = (pair, all_, all_, 0)
            _REWRITE_AT[page.obj.objgen].append(
                [None if ckey == 'page' else skey(conts[ckey][0]), mc]
            )  # #215 review 03 L4: keep len(at) == len(pairs)
        _ADDED[page.obj.objgen].append([before.strip(), text.strip()])
        if mc is not None and pno:
            if i in wrap.get(ckey, {}):
                _RUN_SUBS[(pno, mc)][-1] = (_RUN_SUBS[(pno, mc)][-1][0], _RUN_SUBS[(pno, mc)][-1][1] + text)
            else:
                _RUN_SUBS[(pno, mc)].append((before, before + text))
            _RUN_DELTA[(pno, mc)] += n
            _RUN_REWRITTEN.add((pno, mc))

    for ckey in list(wrap) + [k for k in dict.fromkeys(ck for ck, _ in adds) if k not in wrap]:
        w = wrap.get(ckey, {})
        c, ins_list = conts[ckey]
        out = []
        src, prev = {}, _SOURCE.get((page.obj.objgen, ckey), {})
        keeps, noted = {}, dict(_PAIR.get((page.obj.objgen, ckey), {}))
        run_ = lambda i: (tuple(state.get((ckey, i)) or ()) + (None,) * 4)[3]
        hit = (
            {run_(i) for i in [*w, *(k for ck, k in adds if ck == ckey)]} - {None} if pno else set()
        )  # the runs changed here
        at_, edits_ = {}, collections.defaultdict(list)
        seq_ = sorted(i for ck, i in olds or {} if ck == ckey and olds[(ck, i)])

        def place(i, mc, was, l='', r=''):
            """verify.py's note of where a text was written: its run, and whether letters touch it there (l, r: its neighbours in its own operator)."""
            k = bisect.bisect_left(seq_, i)
            before = seq_[k - 1 : k]
            after = [j for j in seq_[k : k + 2] if j != i][:1]
            l = l or ''.join(olds[(ckey, j)][-1] for j in before if run_(j) == mc)
            r = r or ''.join(olds[(ckey, j)][0] for j in after if run_(j) == mc)
            inside = bool(l and was[:1].isalpha() and l[-1].isalpha() or r and was[-1:].isalpha() and r[0].isalpha())
            return [None if ckey == 'page' else skey(c), mc, *([True] if inside else [])]

        res_ = (
            (_inherited(page, '/Resources') or {})
            if ckey == 'page'
            else (c.get('/Resources') or _inherited(page, '/Resources') or {})
        )
        for m_ in hit:
            _run_map(pno, m_, ins_list, res_, at_)
            if _RUN_SUBS.get((pno, m_)):
                _RUN_SUBS[(pno, m_)].append(None)  # changed before: run_text_now starts from the run's beginning again
        for i, ins in enumerate(ins_list):
            if i not in w:
                out.append(ins)
                if i in prev:
                    src[len(out) - 1] = prev[i]
                if i in noted:
                    keeps[len(out) - 1] = noted[i]
                if run_(i) in hit and (ckey, i) not in adds and (olds or {}).get((ckey, i), '').strip():
                    _RUN_SUBS[(pno, run_(i))].append((olds[(ckey, i)],) * 2)  # unchanged: run_text_now steps past it
                if (ckey, i) in adds:
                    st_ = tuple(state.get((ckey, i)) or (None, 0, 100.0))
                    put_added(out, ckey, i, st_, st_[3] if len(st_) > 3 else None, False)
                continue
            st_ = tuple(state.get((ckey, i)) or (None, 0, 100.0))
            f, tr, tz = st_[:3]
            mc = st_[3] if len(st_) > 3 else None
            m = _ocr_font_map(f) if tr == 3 and str(ins.operator) == 'Tj' and not spans else None
            # #224: several words in one operator (OCRmyPDF writes one in each): only the changed ones are written, so a later step can follow the others
            if (
                m
                and (ckey, i) in (fit or {})
                and len((olds or {}).get((ckey, i), '').split()) > 1
                and _hidden(ins, st_) is not None
            ):
                m = None
            old = bytes(ins.operands[0]) if m else b''
            new = _encode(m, w[i]) if m and len(old) % 2 == 0 and old else None
            hid = _hidden(ins, st_) if m is None and not spans else None
            if mc is not None and pno:
                _RUN_SUBS[(pno, mc)].append(((olds or {}).get((ckey, i), ''), w[i]))
            if new:
                was = ''.join(m['cmap'].get(int.from_bytes(old[k : k + 2], 'big'), '') for k in range(0, len(old), 2))
                _REWRITTEN[page.obj.objgen].append(was)
                if i in noted:
                    pair, all_, in_, j = noted[i]
                    in_[j] = w[i]
                    pair[1] = _flat(all_)
                else:
                    pair = [was, w[i]]
                    all_ = [w[i]]
                    noted[i] = (pair, all_, all_, 0)
                    _REWRITES[page.obj.objgen].append(pair)
                    _REWRITE_AT[page.obj.objgen].append(place(i, mc, was))  # verify finds the pair at its own run
                if mc is not None and pno:
                    _RUN_MAP[(pno, mc)] = None
                    _RUN_DELTA[(pno, mc)] += len(new) // 2 - len(old) // 2
                    _RUN_REWRITTEN.add((pno, mc))
                    if not (olds or {}).get((ckey, i)):
                        _RUN_SUBS[(pno, mc)][-1] = (was, w[i])
                codes = lambda b: [int.from_bytes(b[k : k + 2], 'big') for k in range(0, len(b), 2)]
                scale = tz * _width(m, codes(old)) / (_width(m, codes(new)) or 1)
                out += [
                    pikepdf.ContentStreamInstruction([round(scale, 4)], pikepdf.Operator('Tz')),
                    pikepdf.ContentStreamInstruction([pikepdf.String(new)], pikepdf.Operator('Tj')),
                    pikepdf.ContentStreamInstruction([tz], pikepdf.Operator('Tz')),
                ]
                src[len(out) - 2] = prev.get(i, was)
                n_rw += 1
                _RW_KEYS.add((ckey, i))
                put_added(out, ckey, i, st_, mc, True)
            elif hid:
                gl, vert = hid
                op = str(ins.operator)
                was = ''.join(g[1] for g in gl)
                fx = (fit or {}).get((ckey, i)) or {}
                nx = fx.get('next')
                if op == '"':
                    out += [_ins([ins.operands[0]], 'Tw'), _ins([ins.operands[1]], 'Tc')]
                if op in ("'", '"'):
                    out.append(_ins([], 'T*'))
                segs = hidfont.segments(gl, w[i], fx.get('subs'), fx.get('edges', ()))
                goes_on = (
                    bool(nx) and not (wrap.get(nx[0], {}).get(nx[1], (olds or {}).get(nx, '')) or ' ')[0].isspace()
                )
                lay = _ocr_layout(page, conts, ckey, {}) if vert else {}
                tlm = lay[i]['tlm'] if i in lay and lay[i]['moved'] else None  # the pen's place is known only there
                side = {k: tlm[:2] for k, (_a, _b, t) in enumerate(segs) if tlm and t and hidfont.sideways(t)}
                for k, b, before in (
                    (0, fx.get('prev'), True),
                    (len(segs) - 1, nx, False),
                ):  # one letter whose word goes on in the piece b lies as it does, in its size
                    t = segs[k][2]
                    o = wrap.get(b[0], {}).get(b[1], '') if b else ''
                    if tlm and t and len(t) == 1 and hidfont.joined(*((o, t) if before else (t, o))):
                        g = lay.get(b[1]) if b[0] == ckey else None
                        side[k] = [v * g['fs'] / st_[4]['fs'] for v in g['tlm'][:2]] if g and g['moved'] else tlm[:2]
                if len(segs) - 1 in side and not goes_on:
                    segs[-1] = (
                        *segs[-1][:2],
                        segs[-1][2].rstrip() + ' ',
                    )  # Preview joins a word on its side to the next line's without it
                texts = [''.join(g[1] for g in gl[a:b]) if t is None else t for a, b, t in segs]
                now = ''.join(texts)
                _REWRITTEN[page.obj.objgen].append(was)
                # a soft hyphen keeps its own code, which pdfplumber reads as a space: only the stretches that change are listed
                split_ = '\xad' in was and i not in noted
                if i in noted:
                    pair, all_, in_, j = noted[i]
                    in_[j] = texts
                    pair[1] = _flat(all_)
                for a, b, t in (
                    () if i in noted else [(0, len(gl), now)] if not split_ else [x for x in segs if x[2] is not None]
                ):
                    x = ''.join(g[1] for g in gl[a:b])
                    pair = [x, t]
                    _REWRITES[page.obj.objgen].append(pair)
                    if not split_:
                        all_ = [texts]
                        noted[i] = (pair, all_, all_, 0)
                    _REWRITE_AT[page.obj.objgen].append(
                        place(i, mc, x, ''.join(g[1] for g in gl[:a])[-1:], ''.join(g[1] for g in gl[b:])[:1])
                    )
                if mc is not None and pno:
                    _RUN_SUBS[(pno, mc)][-1] = (_RUN_SUBS[(pno, mc)][-1][0] or was, now)
                mp = _RUN_MAP.get((pno, mc))
                if mp and i in at_:
                    n_ = lambda k: at_[i][1] + sum(1 for g in gl[:k] if g[0])
                    for a, b, t in segs:
                        if t is not None and n_(b) > n_(a):
                            edits_[mc].append(
                                (
                                    n_(a),
                                    n_(b),
                                    _map_stretch(mp[n_(a) : n_(b)], [g[1] or ' ' for g in gl[a:b] if g[0]], t),
                                )
                            )
                for x, s_, d_, j in _hidden_ops(gl, vert, st_, segs, goes_on, tlm, side):
                    out.append(x)
                    if segs[j][2] is None and not split_:
                        keeps[len(out) - 1] = (pair, all_, texts, j)
                    if s_ is not None:
                        src[len(out) - 1] = prev.get(i, s_) if len(segs) == 1 else s_
                    if mc is not None and pno:
                        _RUN_DELTA[(pno, mc)] += d_
                if mc is not None and pno:
                    _RUN_REWRITTEN.add((pno, mc))
                n_rw += 1
                _RW_KEYS.add((ckey, i))
                put_added(out, ckey, i, st_, mc, True)
            else:
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/Span'), pikepdf.Dictionary(ActualText=pikepdf.String(w[i]))],
                        pikepdf.Operator('BDC'),
                    ),
                    ins,
                    pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')),
                ]
                if i in prev:
                    src[len(out) - 2] = prev[i]
                n_sp += 1
                _SPAN_WHY['draft' if spans else 'visible' if tr != 3 else 'font'] += 1
                put_added(out, ckey, i, st_, mc, False)
        for m_, es in edits_.items():
            if _RUN_MAP.get((pno, m_)):
                for a, b, xs in sorted(es, key=lambda e: e[:2], reverse=True):
                    _RUN_MAP[(pno, m_)][a:b] = xs
        _SOURCE[(page.obj.objgen, ckey)] = src
        _PAIR[(page.obj.objgen, ckey)] = keeps
        data = pikepdf.unparse_content_stream(out)
        if ckey == 'page':
            c.obj.Contents = pdf.make_stream(data)
        else:
            c.write(data)
        _forget_content(pno, c, ckey)
    _finish_font_maps()
    _log_rewrites()
    return n_rw, n_sp


HAW_SHARE, HAW_MIN = 0.6, 3  # a line or element is Hawaiian when 60% of its words, and at least 3, have Hawaiian shape
HAW_BLOCKS = {
    'P',
    'H',
    'H1',
    'H2',
    'H3',
    'H4',
    'H5',
    'H6',
    'LI',
    'LBody',
    'Lbl',
    'TD',
    'TH',
    'Caption',
    'BlockQuote',
    'Quote',
    'Note',
    'Span',
}


def haw_elements(pnos, readings=None):
    """L6 of 03 (#118): on scanned pages read whole by the AI (page readings, Hawaiian pages), the local rule tags a whole
    element haw when most of its words (60%, at least 3) have Hawaiian shape (lib/ocrwords.hawaiian_shape) and one of
    them is not in the English list (SCOWL lists ka, hale, wahine), as langcands's run rule: one /Lang on the element (a P,
    a list item, a cell), never a Span per word. Elements with a /Lang already, or in a Hawaiian document, are left alone.
    The letter guard (review 08, H2): an element with any word outside the English list that uses a letter Hawaiian lacks
    (te, fiefia, whare: Māori, Tongan, Samoan …) is not tagged. Reads the OCR text, with each word the page reading
    changed read as the reading has it (readings: {page: {OCR word: reading}}), so an OCR misreading such as rnaikai does
    not trip the guard. Each element tagged is listed (log['haw_elements']['elements']) for the Hawaiian reader."""
    from lib import ocrwords, langcands

    out = {'pages': sorted(pnos), 'tagged': 0, 'ruled_out': 0, 'elements': []}
    log['haw_elements'] = out
    if not pnos or str(pdf.Root.get('/Lang') or '').lower().startswith('haw'):
        return
    readings = readings or {}
    for n, _par in all_elems():
        if mapped(S(n)) not in HAW_BLOCKS or '/Lang' in n or any(is_elem(k) for k in kids(n)):
            continue
        pg = eff_pg.get(n.objgen)
        own = own_mcids(n, pg)
        if not own or any(p not in pnos for p, _ in own):
            continue
        fix = readings.get(pg) or {}
        words = [
            fix.get(c, c)
            for c in (re.sub(r"^[^\w‘’ʻ']+|[^\w‘’ʻ']+$", '', w) for w in elem_gaptext(n).split())
            if len(c) >= 2 and any(ch.isalpha() for ch in c)
        ]
        haw = [w for w in words if ocrwords.hawaiian_shape(w)]
        if len(haw) >= HAW_MIN and len(haw) >= HAW_SHARE * len(words) and any(not langcands.in_english(w) for w in haw):
            bad = [w for w in words if ocrwords.not_hawaiian_letters(w)]
            if bad:
                out['ruled_out'] += 1
                continue
            n.Lang = pikepdf.String('haw')
            out['tagged'] += 1
            out['elements'].append(
                {
                    'page': pg,
                    'type': mapped(S(n)),
                    'words': len(words),
                    'hawaiian': len(haw),
                    'text': ' '.join(words[:12]),
                    'keys': [[p, m] for p, m in own],
                }
            )  # verify.py finds the element again by its marked content
    if out['tagged']:
        ok('Hawaiian lines on page-read pages tagged haw (whole element)', out['tagged'])


def _ocr_lines(cand, conts):
    """The page's OCR text operators grouped into lines: OCRmyPDF writes each line as its own text object (BT … ET), so a
    line is the candidates between one BT and the next, in drawing order. -> [[candidate index, …], …]."""
    bts = {ck: [i for i, x in enumerate(ins) if str(x.operator) == 'BT'] for ck, (_, ins) in conts.items()}
    lines = collections.OrderedDict()
    for ci, (ckey, idx, _t) in enumerate(cand):
        lines.setdefault((ckey, bisect.bisect_right(bts.get(ckey) or [], idx) - 1), []).append(ci)
    return list(lines.values())


def _line_sizes(lines, cand, conts):
    """The font size each OCR line is drawn at (OCRmyPDF sets it from Tesseract's line height): the last Tf before the
    line's first word, within its text object. None where none is found."""
    out = []
    for L in lines:
        ckey, idx, _t = cand[L[0]]
        ins = conts[ckey][1]
        size = None
        for i in range(idx, -1, -1):
            op = str(ins[i].operator)
            if op == 'Tf' and len(ins[i].operands) > 1:
                try:
                    size = float(ins[i].operands[1])
                except (TypeError, ValueError):
                    size = None
                break
            if op == 'BT':
                break
        out.append(size)
    return out


# #119 4b: draft readings a person who reads the language approved on the OCR approval ("I read …"), as <page>:<sha256 of the
# reading's exact text>, …; review/sessions.py reapply() passes them from the run's own record (review/ocr.py cjk_checked).
# #227: a page number alone approves nothing, since the wording on a page can change after the approval
CJK_CHECKED = collections.defaultdict(set)
for _x in os.environ.get('APPLY_CJK_CHECKED', '').split(','):
    _p, _, _s = _x.strip().partition(':')
    if _p.isdigit() and re.fullmatch('[0-9a-f]{64}', _s):
        CJK_CHECKED[int(_p)].add(_s)


def cjk_checked_draft(it, page, cand, conts, lines, st):
    """#119 4b: a draft page (too few lines matched) whose reading a person who reads the language approved on the OCR
    approval (CJK_CHECKED: exactly this wording). Attached as spoken text, never as a replacement for the OCR text: the reading's lines are
    spread over the OCR's lines in order, as evenly as their counts allow; each OCR line's first word is wrapped in an
    ActualText span carrying its share, and the line's other words in spans of a single space, so a screen reader reads
    the approved text in order near where it is printed. The OCR text, its fonts and the page image stay as they were."""
    rl = [x.strip() for x in it['text'].split('\n') if x.strip()]
    share_of = collections.defaultdict(list)
    for i, x in enumerate(rl):
        share_of[min(len(lines) - 1, i * len(lines) // len(rl))].append(x)
    wrap = collections.defaultdict(dict)
    changes, at = [], []
    for li, L in enumerate(lines):
        new = ' '.join(share_of.get(li) or [])
        for k, ci in enumerate(L):
            ckey, idx, t = cand[ci]
            nw = new if k == 0 else ''
            if nw == t.strip():
                continue
            wrap[ckey][idx] = (nw + ' ') if nw else ' '
            changes.append([t.strip(), nw])
            at.append([li, 'draft'])
    n_rw, n_sp = _write_fixes(page, conts, wrap, st, spans=True) if wrap else (0, 0)
    if changes:
        ok('CJK page readings: a reading approved by a person attached as spoken text', len(changes))
    return {
        'checked_draft': True,
        'changed': len(changes),
        'operators': n_rw + n_sp,
        'rewritten': n_rw,
        'spans': n_sp,
        **_word_list(changes, at, cand, lines),
    }


def _word_list(changes, at, cand, lines, also=()):
    """#227: every OCR word a CJK reading replaced or took out, none left off: changes [[OCR word, what is read instead], …], changed_at
    [[OCR line number, why], …] in the same order (replaced, blanked, furigana, draft), and those lines' OCR text, with that of the lines in
    also. For the list a person compares with the page (review/ocr.py cjk_removed). Only recorded: nothing in the PDF depends on it."""
    named = sorted({a for a, _ in at} | set(also))
    return {
        'changes': changes,
        **({'changed_at': at} if changes else {}),
        **({'ocr_lines': {str(li): ''.join(cand[ci][2] for ci in lines[li]).strip() for li in named}} if named else {}),
    }


def cjk_page_reading(it, page):
    """#119: a CJK page's AI reading (read_pages.py, kind cjk) matched to the page's OCR lines (lib/cjkocr.align_page:
    order kept, each pair similar enough); each matched line's reading is split over the line's OCR words by character
    alignment (cjkocr.split_line) and written into each word's hidden text (_write_fixes: rewritten in place, else an
    ActualText span). A word the reading has no characters for keeps a single space. A page where too few lines match
    (cjkocr.MATCH_MIN: a map, a newspaper, lines the OCR never found) is left as it was: its reading is a draft for a
    person who reads the language. The page image never changes.
    #227: each result says how many of the reading's Chinese, Japanese and Korean characters the finished page doesn't hold
    (cjkocr.unplaced: reading_chars, unplaced, unplaced_lines): a reading line with no OCR line, characters a word kept out.
    Counting only: nothing is written for it, it makes no page a draft and it asks for no approval.
    An OCR line across two columns takes more than one line of the reading (cjkocr.side_by_side): parts lists [OCR line, the reading line's
    number, words] for each stretch, parts_text [the OCR's text of those words, what they read now] in the same order, kept_elsewhere_list
    [OCR line, word] for each word that stays, its characters written nowhere else. A person compares them with the page (review/ocr.py)."""
    from lib import cjkocr

    st, other = {}, []
    cand, conts = _page_text_ops(page, state=st, other=other)
    held, given = (
        set(),
        {},
    )  # #224: the operators with a person's words, left as they are; given: what the reading has for them
    if it['page'] in OCR_MINE:
        st_, sp_ = {}, []
        cand_, conts_ = _page_text_ops(page, state=st_, spanned=sp_)
        wcs = ocrfix.flow_words(PL.pages[it['page'] - 1].chars)
        words_, loose_, done_ = _page_words(it['page'], wcs, cand_, conts_, st_, sp_)
        held = _persons(it['page'], wcs, words_, loose_, done_, cand_ + sp_, conts_, st_)[1]
    # the reading is paired with the OCR's own words, a person's or not: paired with the person's, their neighbour's characters could go to theirs
    own = {ci: cand[ci][2] for ci in held if ci < len(cand)}
    cand = [(ck, i, done_.get(ci, t) if ci in own else t) for ci, (ck, i, t) in enumerate(cand)]
    added = {ci for ci in own if not cand[ci][2]}  # words the OCR missed
    lines = [L for L in ([ci for ci in L if ci not in added] for L in _ocr_lines(cand, conts)) if L]
    beside = [''.join(other[k][2] for k in L) for L in _ocr_lines(other, conts)] + [own[ci] for ci in sorted(added)]
    texts = [''.join(cand[ci][2] for ci in L) for L in lines]
    where = {}
    read, unused, share = cjkocr.align_page(texts, it['text'], where=where)
    r = {
        'page': it['page'],
        'kind': 'cjk',
        'lines': len(lines),
        'matched': len(read),
        'share': round(share, 3),
        'unused_lines': len(unused),
    }

    def missing(pieces, now):  # pieces: page_words'; now(ci): a word's finished text
        paired = collections.defaultdict(str)
        for li, ix, n, _new in pieces:
            paired[n] += ''.join(
                now(lines[li][k]) for k in ix
            )  # added to: a part's line can also be paired with an OCR line whose words can't take it
        n, gone, rows = cjkocr.unplaced(
            it['text'], paired, [''.join(map(now, L)) for li, L in enumerate(lines) if li not in read] + beside
        )
        return {'reading_chars': n, 'unplaced': gone, **({'unplaced_lines': rows} if rows else {})}

    draft, sha = not lines or share < cjkocr.MATCH_MIN, cjkocr.reading_sha(it['text'])
    if draft and it['page'] in OCR_MINE:
        return None  # nothing of it is attached: the page has the person's text
    if lines and draft and sha in CJK_CHECKED.get(it['page'], ()):
        return {
            **r,
            'reading_sha256': sha,
            **cjk_checked_draft(it, page, cand, conts, lines, st),
            'reading_chars': len(cjkocr.letters(it['text'])),
            'unplaced': 0,
        }  # the whole reading is attached
    if draft:  # other_wording: a reading of this page is approved, but not this one; not_attached: this one is, and the page has nothing to carry it
        ok_ = CJK_CHECKED.get(it['page']) or ()
        as_paired = [(li, range(len(lines[li])), where[li], None) for li in read]
        return {
            **r,
            'draft': True,
            **(
                {'reading_sha256': sha, 'not_attached': 'no OCR words'}
                if sha in ok_
                else {'other_wording': True}
                if ok_
                else {}
            ),
            'changed': 0,
            'operators': 0,
            'rewritten': 0,
            'spans': 0,
            'changes': [],
            **missing(as_paired, lambda ci: cand[ci][2]),
        }
    wrap = collections.defaultdict(dict)
    changes, at, n_chars, n_ais, skipped_latin, kept_mixed = [], [], 0, 0, 0, []
    lays = {}
    places = [_ocr_places(L, cand, page, conts, lays) for L in lines]
    pieces, parts, kept = cjkocr.page_words(places, read, where, it['text'])
    kept_words = [[li, places[li][k][0]] for li in read for k in sorted(kept.get(li, ()))]
    source = it['text'].split('\n')
    for li, ix, n, new in pieces:
        L = [lines[li][k] for k in ix]
        words = [cand[ci][2] for ci in L]
        reading = source[n].strip()
        cores = [w.strip() for w in words]
        # each word keeps its own trailing space: dropping it where the reading has none (two OCR boxes of one printed word)
        # made pdfium drop characters whose box overlaps the next word's (measured on a real OCRmyPDF layer, 2026-11-22)
        for ci, w, core, nw in zip(L, words, cores, new):
            if nw == core:
                continue
            if (
                ci in held
            ):  # a person's; what the AI changed in it and the person left is still the AI's, and listed as such
                given[ci] = nw
                ais = _left_of(core, nw, own[ci].strip()) if ci in own else []
                changes += ais
                at += [[li, 'replaced'] for _ in ais]
                n_chars += sum(cjkocr.lev(a, b) for a, b in ais)
                n_ais += bool(ais)
                continue
            if not (cjkocr.CJK.search(core) or cjkocr.CJK.search(nw)):
                skipped_latin += 1
                continue  # only CJK words: the reading's
                #   other words (quotes straightened, Markdown asterisks, a quote read as a
                #   note number: Sample T38) keep the OCR text, never AI-written Latin
            if not cjkocr.keeps_print(core, nw, line=reading):
                kept_mixed.append([core, nw])
                continue  # review 10 F4, 12 F15: inside a CJK word, only
            ckey, idx, _t = cand[ci]  #   its CJK characters change ("“Tang唐”", "首都3" keep their quotes and digits)
            wrap[ckey][idx] = (nw + (' ' if w.endswith(' ') else '')) or ' '
            changes.append([core, nw])
            at.append([li, 'replaced' if nw else 'blanked'])
            n_chars += cjkocr.lev(core, nw)
    # furigana the OCR read as its own line (much smaller type, mostly kana) and the reading left out: blanked, so a screen
    # reader doesn't read the word twice (今日きょう). Only on a page whose reading was attached; logged like every rewrite.
    sizes = _line_sizes(lines, cand, conts)
    known = sorted(x for x in sizes if x)
    med = known[len(known) // 2] if known else None
    ruby = 0
    for li, L in enumerate(lines):
        if li in read or not med or not sizes[li]:
            continue
        if cjkocr.is_ruby(texts[li], sizes[li], med):
            ruby += 1
            for ci in L:
                ckey, idx, t = cand[ci]
                if t.strip() and ci not in held:
                    wrap[ckey][idx] = ' '
                    changes.append([t.strip(), ''])
                    at.append([li, 'furigana'])
    now = lambda ci: own[ci] if ci in own else (wrap.get(cand[ci][0]) or {}).get(cand[ci][1], cand[ci][2])
    lost = missing(
        pieces, lambda ci: given.get(ci, cand[ci][2]) if ci in own else now(ci)
    )  # a person settled those words: the reading isn't short of them
    recovered = [[li, n, ix] for li, xs in sorted(parts.items()) for ix, n in xs]
    whole = lambda li, ix, read_as: ' '.join(''.join(read_as(lines[li][k]) for k in ix).split())
    n_rw, n_sp = _write_fixes(page, conts, wrap, st, olds={(ck, i): t for ck, i, t in cand}) if wrap else (0, 0)
    if changes:
        ok('CJK page readings: printed text written into the OCR text', len(changes))
    return {
        **r,
        'changed': len(changes),
        'chars_changed': n_chars,
        'furigana_lines': ruby,
        'operators': n_rw + n_sp,
        'rewritten': n_rw,
        'spans': n_sp,
        'latin_kept': skipped_latin,
        **({'corrected_by_person': len(given) - n_ais} if len(given) > n_ais else {}),
        **({'cjk_words_kept': len(kept_mixed), 'cjk_words_kept_list': kept_mixed} if kept_mixed else {}),
        **(
            {
                'parts': [[li, n, len(ix)] for li, n, ix in recovered],
                'parts_text': [[whole(li, ix, lambda ci: cand[ci][2]), whole(li, ix, now)] for li, _n, ix in recovered],
            }
            if recovered
            else {}
        ),
        **({'kept_elsewhere': len(kept_words), 'kept_elsewhere_list': kept_words} if kept_words else {}),
        **lost,
        **_word_list(changes, at, cand, lines, also=[x[0] for x in recovered + kept_words]),
    }


# ================================================================== #210: a person's corrections of a page's OCR text
# Typed beside the page image on the review page (review/ocr.py record_correction) and named by APPLY_OCR_CORRECTIONS:
# the run's _intake/intake.json (its review.ocr_corrections), or a list of {page, text, base}. Not part of the work order.
OCR_CORRECTED = set()  # pages whose correction was attached
OCR_MINE = {}  # #224: {page: {the number of each source character in the person's words: what the box held of its word that the person left}}. The other words of such a page
#   keep the AI's readings; a corrected page not named here (a correction with no `start`) is the person's whole
CORR_RUNS = set()  # #215: (page, MCID) runs whose words a person's correction changed
_run_of = lambda op, conts, st: (
    None if op[0] == 'page' else skey(conts[op[0]][0]),
    st[op[:2]][3],
)  # the marked run an operator stands in, as a character names it (mcs, mcid)


def _persons(pno, wcs, words, loose, done, ops, conts, st):
    """#224: what a person's correction settled on a page: ([(the words of it the person left as the box had them,) for each word of wcs that is the person's, else False], the operators that hold one).
    wcs: the page's words as lists of its characters; words, loose, done: what _page_words made of them; ops: cand, then sp."""
    if pno not in OCR_CORRECTED:
        return [False] * len(wcs), set()
    if pno not in OCR_MINE:
        return [False] * len(wcs), set(done)
    cs = PL.pages[pno - 1].chars
    mine = {id(cs[i]): (left,) for i, left in OCR_MINE[pno].items()}
    runs_ = {(cs[i].get('mcs'), cs[i]['mcid']) for i in OCR_MINE[pno]}
    is_ = [next((mine[id(c)] for c in w if id(c) in mine), False) for w in wcs]
    return is_, (
        {k for f, (_w, p) in zip(is_, words) if f and p for _ch, k, _x in p}
        | {k for k, s in done.items() if not s}  # words added: no source text
        | {k for k in loose if _run_of(ops[k], conts, st) in runs_}
    )


def _left_of(ocr, read, now):
    """What an AI reading changed in an OCR word that a person then changed as well, where the AI's letters still stand in it: [[the OCR's letters, the AI's]]."""
    edits = lambda b: {
        (i1, i2): b[j1:j2]
        for t, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ocr, b, autojunk=False).get_opcodes()
        if t != 'equal'
    }
    if now == read:
        return [[ocr, read]] if ocr != read else []
    x = edits(now)
    return [[ocr[i1:i2], t] for (i1, i2), t in edits(read).items() if t and i2 > i1 and x.get((i1, i2)) == t]


def _left_words(pno, cand, conts, st, sp):
    """#224: a page's words, for the AI's reading of it, on a page a person corrected in part or whose text isn't its operators' in order: ([(the word without its outer punctuation, [(operator,
    start, end), …], what _persons says of it)], loose, _drawn's words with their punctuation). A word the reading can't change has no operators; it stays in its place among the others."""
    chars_ = lambda pg: PL.pages[pg - 1].chars
    ops = cand + list(sp)
    wcs = list(ocrwords.words(chars_(pno), chars_))
    words, loose, done = _page_words(pno, wcs, cand, conts, st, sp)
    is_, held = _persons(pno, wcs, words, loose, done, ops, conts, st)
    out = []

    def put(w, f, where, key_):
        a, b = re.match(r'^\W*(.*?)\W*$', w, re.S).span(1)
        if b > a:
            rs = where(a, b)
            out.append((key_, (w[a:b], [] if f or any(k >= len(cand) or k in done for k, *_ in rs) else rs, f)))

    for n, (f, (w, p)) in enumerate(zip(is_, words)):
        if p:
            put(
                w,
                f,
                lambda a, b: opwords.runs(p[a:b]),
                (str(ops[p[0][1]][0]), ops[p[0][1]][1], p[0][2]) if loose else n,
            )
    for k in loose:  # a run that can't be followed letter by letter: its operators' own words, in their place
        for m in re.finditer(r'\S+', ops[k][2]):
            put(
                m.group(0),
                k in held,
                lambda a, b: [(k, m.start() + a, m.start() + b)],
                (str(ops[k][0]), ops[k][1], m.start()),
            )
    return [x for _k, x in sorted(out, key=lambda x: x[0])], loose, _drawn(words)


def _ocr_corrections():
    p = os.environ.get('APPLY_OCR_CORRECTIONS')
    if not p:
        return []
    d = json.load(open(p, encoding='utf-8'))
    xs = (
        d
        if isinstance(d, list)
        else ((d.get('review') or {}).get('ocr_corrections') or [])
        if isinstance(d, dict)
        else []
    )
    return sorted(
        (
            x
            for x in xs
            if isinstance(x, dict)
            and isinstance(x.get('page'), int)
            and not isinstance(x.get('page'), bool)
            and 1 <= x['page'] <= len(pages)
            and isinstance(x.get('text'), str)
            and x['text'].strip()
        ),
        key=lambda x: x['page'],
    )


CORR_WHY = {  # why a page's correction was not attached (log `reason`): each page is told its own
    'no_text': 'the page has no tagged OCR text',
    'other_text': "the page's OCR text is not the text the correction was made from",
    'not_ocr_text': 'a change falls on text that is no OCR word here, such as a running head or a page number that is hidden from screen readers',
    'not_certain': "a changed word can't be matched to one word of the page's OCR text with certainty, so nothing is written on the page",
    'not_followed': "the letters of the page's OCR text can't be followed to the text operators that draw them",
}
CORR_DO = {  # and what can help (#224: "corrects it again" can't, when the page is refused each time)
    'no_text': 'the correction is removed on the review page: the page has nothing it can be attached to',
    'other_text': 'a person checks the page against the scan and corrects it again from the text it has now',
    'not_ocr_text': 'a person corrects the page again and leaves the text that is hidden as it was',
    'not_certain': 'a person opens the correction again, puts back the word the review page names and saves the rest',
    'not_followed': 'correcting it again does not help: the correction is removed on the review page, and the page listed as one to repair outside the pipeline',
}


def _without_gone(item: dict, at: list, cand: list, conts: dict) -> tuple[str, str, list[str]]:
    """A saved correction without the AI readings that are gone: ocrfix.withdrawn's (start, text, unsure). at: op_ocr_corrections' OCR words."""
    readings = [
        x
        for x in wo.get('page_readings') or []
        if isinstance(x, dict) and x.get('page') == item['page'] and isinstance(x.get('text'), str)
    ]
    lines, places, layouts = [], [], {}
    if any(x.get('kind') == 'cjk' for x in readings):
        lines = _ocr_lines(cand, conts)
        places = [_ocr_places(line, cand, pages[item['page'] - 1], conts, layouts) for line in lines]
    old = [word for _runs, word, _chars in at]
    single = ocrwords.single_readings([chars for _runs, _word, chars in at], places_read().get(item['page'], []))
    now = ocrfix.readings_now(
        old,
        [runs for runs, _word, _chars in at],
        readings,
        ocrfix.forms_now(wo.get('ocr_words')),
        [text for _key, _index, text in cand],
        lines,
        places,
        {n: (p['text'], p['reads']) for n, p in single.items()},
    )
    return ocrfix.withdrawn(old, item['start'], item['text'], now)


def op_ocr_corrections(_spec=None):
    """Each correction is a page's text as a person typed it from the scan. The page's OCR words (its characters' words as
    the review page's editor has them, each followed to the operators that draw it, one or several: _page_words, #224) are
    aligned with the corrected words (lib/ocrfix.plan): a word both have is left alone, and each text operator whose words
    changed gets its share of the corrected words (a word taken out: a single space, so it is not read). #215: written into the
    OCR text itself (_write_fixes: an OCRmyPDF layer's word at the same width; #224: any other layer's in the hidden font, in the
    old word's place), however long it is, as the AI's page readings are (#49), so search, selection, copying and every reader
    give the person's words too. Only visible text, and a font whose letters can't be followed, is wrapped in
    /Span <</ActualText (…)>> BDC … EMC instead (log spans_why). The page image and the tag tree stay as they were. Runs before the
    headings' spoken text (op_actual_text corrects it from these words), the page readings and OCR words. #224: the box starts from
    the finished PDF's text, the AI's readings in it, saved as `start`; only what differs from it is the person's (ocrfix.from_start,
    OCR_MINE; kept_ocr: the words set back to the OCR's own spelling), and the AI's steps have the page's other words. With no
    `start` (an older correction, a page with an approved draft) the whole page is the person's and its reading isn't attached. A
    page whose OCR words are not the text the correction was made from (lib/ocrfix.stale) is left as it was, and deferred.
    Words the OCR missed (lib/ocrfix.parts: added after an OCR word, Patrick's answer 2 to 01-builder-proposal): where the
    OCR left a gap for them on the line (lib/ocrgap), they are written in it as hidden text of their own, inside the word
    before's marked content, so search highlights them where they are printed (log missed_in_gaps); with no such gap they
    stay in the word before's share, written into its width (log missed_off_print: their highlight is that word's)."""
    items = _ocr_corrections()
    if not items:
        return
    res = []
    for it in items:
        page = pages[it['page'] - 1]
        r = {
            'page': it['page'],
            'reviewer': it.get('reviewer'),
            'date': it.get('date'),
            'text_sha256': ocrfix.sha(it['text']),
            'base_sha256': ocrfix.sha(it.get('base')),
            **({'start_sha256': ocrfix.sha(it['start'])} if it.get('start') else {}),
        }
        st, sp = {}, []
        cand, conts = _page_text_ops(page, spanned=sp, state=st)
        cs = PL.pages[it['page'] - 1].chars
        wcs = ocrfix.flow_words(cs)
        words, loose, _done = _page_words(it['page'], wcs, cand, conts, st, sp)
        whose = [(w, p, x) for (w, p), x in zip(words, wcs) if p and all(k < len(cand) for _ch, k, _x in p)]
        words = [x[:2] for x in whose]
        in_run = lambda k: [c for c in cs if (c.get('mcs'), c.get('mcid')) == _run_of(cand[k], conts, st)]
        # #224: the page's words as the person saw them, each with its piece in every operator that draws it and its characters; an operator
        # that can't be followed letter by letter gives its own words, in its place among them, with the characters of its whole run
        at = sorted(
            [(opwords.runs(p), w, x) for w, p, x in whose]
            + [
                ([(k, m.start(), m.end())], m.group(0), in_run(k))
                for k in sorted(loose)
                if k < len(cand)
                for m in re.finditer(r'\S+', cand[k][2])
            ],
            key=lambda x: x[0][0][:2],
        )
        old = [w for _, w, _x in at]
        if not old:
            res.append({**r, 'attached': False, 'reason': 'no_text', 'why': CORR_WHY['no_text']})
            continue
        if ocrfix.stale(old, ocrfix.words(it.get('base'))):
            c = 'not_followed' if any(k < len(cand) for k in loose) else 'other_text'
            res.append({**r, 'attached': False, 'reason': c, 'why': CORR_WHY[c]})
            continue
        if it.get('start'):  # #224: an AI reading rejected since is in neither text
            started, corrected, unsure = _without_gone(
                it, at, cand, conts
            )  # and one changed since stands there as it is now
            if unsure:  # it can't be told whether the word beside the person's is still the AI's
                res.append(
                    {**r, 'attached': False, 'reason': 'not_certain', 'why': CORR_WHY['not_certain'], 'word': unsure[0]}
                )
                continue
            if (started, corrected) != (it['start'], it['text']):
                r['readings_gone'] = {'start': started, 'text': corrected}
                it = {**it, 'start': started, 'text': corrected}
        start = ocrfix.words(it.get('start'))
        mine = ()
        no = []
        if start:
            planned, mine = ocrfix.from_start(old, start, ocrfix.words(it['text']), no) or (
                None,
                (),
            )  # #224: only what differs from the text the box started with is the person's
        else:
            planned = ocrfix.parts_change(old, ocrfix.words(it.get('base')), ocrfix.words(it['text']))
        if (
            planned is None
        ):  # a change on words apply meets as no OCR word, or on one whose OCR word isn't certain (#224: word, as the box showed it)
            c, word = no or ('not_ocr_text', '')
            res.append({**r, 'attached': False, 'reason': c, 'why': CORR_WHY[c], **({'word': word} if word else {})})
            continue
        kept_ocr = [
            at[n][1] for n in sorted(mine) if planned[n][0] == [at[n][1]]
        ]  # words the person set back to the OCR's own spelling: the AI's readings leave them alone
        whole = collections.Counter()
        for rs, w, _x in at:
            whole[rs[0][0]] += len(w) if len(rs) == 1 else 0
        in_pieces = {
            k for rs, _w, _x in at for k, *_ in rs if whole[k] != len(''.join(cand[k][2].split()))
        }  # operators holding more than whole words
        per, own, added, last = collections.defaultdict(list), collections.defaultdict(list), {}, {}
        missed = collections.Counter()
        of = collections.defaultdict(list)
        for n, ((rs, w, _x), (share, add)) in enumerate(zip(at, planned)):
            # an operator of whole words takes its words' shares together; one that holds a piece, word by word
            u = rs[0][0] if rs[0][0] not in in_pieces else (n,)
            per[u].extend(share)
            own[u].append(w)
            last[u] = n
            missed[u] += len(add)
            of[u].append([*rs[0][1:], w, share])
            if add:
                added[u] = (n, add)
        # subs: each operator's new text; fine: the same word by word, so the hidden font takes only the words that change (_fit)
        subs, fine, changes, adds, lays = collections.defaultdict(list), collections.defaultdict(list), [], {}, {}
        in_gap, off_print, no_gap = [], [], collections.Counter()
        for u in sorted(per, key=lambda u: last[u]):
            rs = at[u[0]][0] if isinstance(u, tuple) else [(u, 0, len(cand[u][2]))]
            ci, _x, end = rs[-1]
            ckey, i, t = cand[ci]
            share = per[u]
            full = ' '.join(share)
            was = ' '.join(own[u])
            typed = share  # all of it: the part before a gap is taken from share below
            ad = added.get(u)
            if (
                ad and ad[0] == last[u] and not t[end:].strip()
            ):  # #215: words the OCR missed after this word: in the gap it left, if any
                sep = ' ' if t[-1:].isspace() else ''
                g, why = _gap_after(page, conts, cand, ci, st, ' '.join(ad[1]) + sep, lays)
                if g:
                    adds[(ckey, i)] = {**g, 'text': ' '.join(ad[1]) + sep}
                    share = share[: len(share) - len(ad[1])]
                    in_gap.append([was, ' '.join(ad[1])])
                    missed[u] -= len(ad[1])
                    of[u][-1][3] = of[u][-1][3][: len(of[u][-1][3]) - len(ad[1])]
                else:
                    no_gap[why] += 1
            new = ' '.join(share)
            if full == was:
                continue
            # 268r F2: a word the OCR set letter by letter, with no space in its own text ("T h e"), typed the same way, is one word: verify.py took it for words run together
            spaced = not isinstance(u, tuple) and ocrfix.letter_by_letter(own[u], typed, cand[u][2])
            changes.append([was, ''.join(typed) if spaced else full])
            CORR_RUNS.update(
                (it['page'], m) for m in ((st.get(cand[k][:2]) or (None,) * 4)[3] for k, *_ in rs) if m is not None
            )
            if new == was:
                continue  # only words added after it, in the gap
            if isinstance(u, tuple):
                was_ = [cand[k][2][a:b] for k, a, b in rs]
                parts = (opwords.share_out(was_, new) if new else None) or [new] + [''] * (len(rs) - 1)
                # #224: letters shared over pieces of very different size read with a space inside: the whole word in its first piece, a Chinese or Japanese line letter by letter
                if any(not 1 / 1.5 <= len(s_) / (b - a) <= 1.5 for (k, a, b), s_ in zip(rs, parts)):
                    parts = (opwords.share_line(was_, new) if new and scripts.CJK.search(new) else None) or [new] + [
                        ''
                    ] * (len(rs) - 1)
                for (k, a, b), s_ in zip(rs, parts):
                    subs[k].append((a, b, s_))
                    fine[k].append((a, b, s_))
            else:
                subs[u].append(
                    (len(t) - len(t.lstrip()), end, new + (' ' if t[-1:].isspace() else '')) if new else (0, end, ' ')
                )  # " Period": its own space before the word stays (161r)
                fine[u] = (
                    [(a, b if s_ else b + (t[b : b + 1].isspace()), ' '.join(s_)) for a, b, w, s_ in of[u] if s_ != [w]]
                    if new
                    else [(0, end, ' ')]
                )
            # more words than it read: words the OCR missed, or a run of them it read as fewer. One word it ran together, split again, is neither (#224)
            if (
                missed[u]
                or len(share) > len(own[u])
                and difflib.SequenceMatcher(None, ''.join(own[u]), ''.join(share), autojunk=False).ratio() < 0.75
            ):
                off_print.append(((ckey, i), [was, new]))
        wrap = _respelled(cand, conts, st, subs, words, loose)
        olds = {(ckey, i): t for ckey, i, t in cand}
        n_rw, n_sp = (
            _write_fixes(page, conts, wrap, st, olds=olds, adds=adds, fit=_fit(cand, fine, _drawn(words)))
            if (wrap or adds)
            else (0, 0)
        )
        off_print = [
            x for k, x in off_print if k in _RW_KEYS
        ]  # rewritten into the word's width: its highlight is the word's
        OCR_CORRECTED.add(it['page'])
        if start:
            ids = {id(c): [w for w in planned[n][0] if w in start] for n in mine for c in at[n][2]}
            OCR_MINE[it['page']] = {i: ids[id(c)] for i, c in enumerate(cs) if id(c) in ids}
        res.append(
            {
                **r,
                'attached': True,
                'changed': len(changes),
                'operators': n_rw + n_sp,
                'rewritten': n_rw,
                'spans': n_sp,
                **({'ai_kept': True} if start else {}),
                **({'kept_ocr': kept_ocr} if kept_ocr else {}),
                **({'spans_why': dict(_SPAN_WHY)} if n_sp else {}),
                **({'missed_in_gaps': len(in_gap), 'missed_words': in_gap} if in_gap else {}),
                **(
                    {'missed_off_print': len(off_print), 'off_print_words': off_print, 'no_gap': dict(no_gap)}
                    if off_print
                    else {}
                ),
                'changes': changes,
            }
        )
        if n_rw:
            ok('OCR text corrected by a person: written into the OCR text', n_rw)
        if n_sp:
            ok('OCR text corrected by a person: attached as spoken text', n_sp)
        if in_gap:
            ok(
                'OCR text corrected by a person: missed words written in the gap the OCR left',
                sum(len(x[1].split()) for x in in_gap),
            )
    log['ocr_corrections'] = {'pages': res}
    left = [x['page'] for x in res if not x['attached']]
    if left:
        why = [
            (f'{w} (PDF {{}}): {CORR_DO[c]}', [x['page'] for x in res if not x['attached'] and x['reason'] == c])
            for c, w in CORR_WHY.items()
        ]
        log['deferred'].append(
            {
                'what': f'{len(left)} correction{"" if len(left) == 1 else "s"} of the OCR text by a person not attached',
                'why': '; '.join(w.format(', '.join(map(str, ps))) for w, ps in why if ps),
                'pages': left,
            }
        )


def op_page_readings(spec):
    """Each item is a whole-page AI reading of a scanned page (read_pages.py, issue #49): {page, text}. The page's OCR
    words (_page_text_ops) are paired with the reading's words in order (lib/pagereads.py); an OCR word whose reading
    differs only by its marks, or by a misreading ocr_words would also accept, gets that reading. Each changed operator
    is rewritten in the OCR text or, where it can't be, wrapped in /Span <</ActualText (…)>> BDC … EMC with its own text
    respelled (_write_fixes). Per place, not per form: na and nā are both right, each where the page prints it. Runs before
    ocr_words, which leaves operators already in a span alone. On a page a person corrected (#210), the words that are the
    person's stay as they left them and the reading has the others (#224: OCR_MINE, counted as corrected_by_person). A correction
    made before the box started from the finished text is the person's whole page: its reading is not attached, nor is a draft
    of any corrected page (log ocr_corrections.page_readings_not_attached)."""
    items = [
        it
        for it in spec or []
        if isinstance(it, dict) and isinstance(it.get('page'), int) and 1 <= it['page'] <= len(pages)
    ]
    not_attached = {it['page'] for it in items if it['page'] in OCR_CORRECTED and it['page'] not in OCR_MINE}
    items = [it for it in items if it['page'] not in not_attached]
    res, read_as = [], {}
    for it in items:
        page = pages[it['page'] - 1]
        mine = it['page'] in OCR_MINE
        persons, loose, whole = {}, (), []
        if it.get('kind') == 'cjk':
            r = cjk_page_reading(it, page)
            if r is None:
                not_attached.add(it['page'])
            else:
                res.append(r)
            continue
        st, sp = {}, []
        cand, conts = _page_text_ops(page, state=st, spanned=sp)
        # every word of the page's OCR text: (core, [(candidate index, start, end)]). Words as the audit has them, so one that
        # several operators write is one word (#227); where the two don't hold the same characters, letter by letter (#224), as on
        # a page a person corrected: the reading then reaches the same words with a correction and without
        chars_ = lambda pg: PL.pages[pg - 1].chars
        words = (
            None
            if mine
            else pagereads.op_words(
                [t for _, _, t in cand],
                (''.join(c['text'] for c in w) for w in pagereads.ocrwords.words(chars_(it['page']), chars_)),
                whole,
            )
        )
        if words is None:  # #224: the words a person corrected or set back are theirs; the reading has the others
            words, loose, whole = _left_words(it['page'], cand, conts, st, sp)
            persons = {n: w[2] for n, w in enumerate(words) if w[2]}
            words = [w[:2] for w in words]
        changes, n, slip = pagereads.word_changes(
            [w[0] for w in words], it
        )  # #227: on a page read for a passage, that passage's words only
        by_cand = collections.defaultdict(list)
        before = {y[:2]: x for _w, rs in whole for x, y in zip(rs, rs[1:])}  # the run of its word before each run
        for wi, reading in list(changes.items()):
            if not words[wi][1]:
                if isinstance(persons.get(wi), tuple) and reading in map(pagereads.ocrwords.core, persons[wi][0]):
                    continue  # a word was added beside it: the reading is there, and the AI's
                k_ = 'corrected_by_person' if wi in persons else 'split_left'
                del changes[wi]
                n['changed'] -= 1
                n[k_] = n.get(k_, 0) + 1
                continue
            parts = pagereads.split_reading([cand[ci][2][a:b] for ci, a, b in words[wi][1]], reading)
            if parts is None:
                del changes[wi]
                n['changed'] -= 1
                n['split_left'] = n.get('split_left', 0) + 1
                continue  # its letters don't fit the operators
            for (ci, a, b), part in zip(words[wi][1], parts):
                if part.startswith(pagereads.ocrwords.OKINA) and cand[ci][2][max(0, a - 1) : a] in tuple(
                    pagereads.OKINA_LIKE
                ):
                    a -= 1  # the OCR's quote mark was the ʻokina the reading now has: ‘o → ʻo, never ‘ʻo
                elif (
                    part.startswith(pagereads.ocrwords.OKINA) and (ci, a) in before
                ):  # #224: the mark drawn by the operator before the word's
                    k, _x, y = before[ci, a]
                    if k < len(cand) and cand[k][2][y - 1 : y] in tuple(pagereads.OKINA_LIKE):
                        by_cand[k].append((y - 1, y, ''))
                by_cand[ci].append((a, b, part))
        drawn = [(w, [(None, ci, a) for ci, a, _b in ps]) for w, ps in words if ps]
        wrap = _respelled(cand, conts, st, by_cand, drawn, loose)  # container key -> {instruction index: ActualText}
        # its words here are without their punctuation; where a word begins and ends in the text is the whole word's (#224: a layer that parts
        # its words by moving the pen has no space there, and they ran together)
        n_rw, n_sp = _write_fixes(
            page, conts, wrap, st, olds={(ck, i): t for ck, i, t in cand}, fit=_fit(cand, by_cand, whole)
        )
        examples = [[words[wi][0], r] for wi, r in sorted(changes.items())]
        res.append(
            {
                'page': it['page'],
                **n,
                'operators': n_rw + n_sp,
                'rewritten': n_rw,
                'spans': n_sp,
                **({'spans_why': dict(_SPAN_WHY)} if n_sp else {}),
                'changes': examples,
                **({'okina_slip': slip} if slip else {}),
            }
        )
        read_as[it['page']] = {words[wi][0]: r for wi, r in changes.items()}
        if n['changed']:
            ok('page readings: printed spelling written into the OCR text', n['changed'])
    log['page_readings'] = res
    if not_attached:
        log.setdefault('ocr_corrections', {'pages': []})['page_readings_not_attached'] = sorted(not_attached)
    haw_elements({r['page'] for r in res if r.get('kind') != 'cjk'}, read_as)
    haw_ = [r for r in res if r.get('kind') != 'cjk']
    cjk_ = [r for r in res if r.get('kind') == 'cjk' and not r.get('draft')]
    drafts = [r for r in res if r.get('kind') == 'cjk' and r.get('draft')]
    if haw_:
        log['deferred'].append(
            {
                'what': f'{len(haw_)} pages read by the AI',
                'why': 'AI text is a draft: a person who reads Hawaiian checks each page against the scan before the book ships',
                'pages': [r['page'] for r in haw_],
            }
        )
    if cjk_:
        log['deferred'].append(
            {
                'what': f'{len(cjk_)} CJK pages read by the AI',
                'why': 'AI text is a draft: a person who reads the language checks each page against the scan before the book ships',
                'pages': [r['page'] for r in cjk_],
            }
        )
    part = [r for r in cjk_ if r.get('unplaced')]
    if part:
        log['deferred'].append(
            {
                'what': f'Characters of AI readings not placed ({len(part)} page{"" if len(part) == 1 else "s"})',
                'why': "part of the AI's reading could not be placed in these pages' OCR text, so a screen reader doesn't read it: "
                + '; '.join(
                    f'PDF {r["page"]}, {r["unplaced"]} of {r["reading_chars"]} Chinese, Japanese or Korean characters'
                    for r in part
                ),
                'pages': [r['page'] for r in part],
            }
        )
    if drafts:
        log['deferred'].append(
            {
                'what': f'CJK OCR: needs a person ({len(drafts)} pages)',
                'why': "the AI's reading of these pages did not match the OCR's lines (a map, a newspaper, lines the OCR missed): "
                'it is kept as a draft, not attached; a person who reads the language checks the page against the scan',
                'pages': [r['page'] for r in drafts],
            }
        )
        other = [r['page'] for r in drafts if r.get('other_wording')]
        if other:  # #227: the approval was of other wording
            log['deferred'].append(
                {
                    'what': f'Changed AI readings waiting for approval ({len(other)} page{"" if len(other) == 1 else "s"})',
                    'why': 'the wording of this reading changed after a person approved it, so it is not attached: a person who reads '
                    'the language approves the new wording in the review page\'s "OCR Text" section',
                    'pages': other,
                }
            )
        bare = [r['page'] for r in drafts if r.get('not_attached')]
        if bare:  # #227 (38c): the approved wording itself, with no OCR word on the page to carry it
            log['deferred'].append(
                {
                    'what': f'Approved AI readings that could not be attached ({len(bare)} page{"" if len(bare) == 1 else "s"})',
                    'why': 'OCR found no words on this page, so there is nothing to attach the approved reading to, and another try gives the same '
                    'result: choose "Leave it out" in the review page\'s "OCR Text" section. A screen reader doesn\'t read this page\'s '
                    'text until a person adds it to the PDF',
                    'pages': bare,
                }
            )
    if CJK_CHECKED:
        log['cjk_checked'] = sorted(
            (f'{p}:{s}' for p, ss in CJK_CHECKED.items() for s in ss), key=lambda x: (int(x.split(':')[0]), x)
        )  # #227: the approved wordings this apply was given


# ================================================================== always: an invisible OCR text layer whose font defines no glyphs
OCR_FONT_NAMES = {'HiddenHorzOCR', 'HiddenVertOCR', 'GlyphLessFont'}


def _font_name(f):
    return fontname.short(f)


def _glyph_count(f):
    """Glyphs in the embedded font program of a font; None if it has none; 'unreadable' if it can't be read."""
    import io

    d = f.DescendantFonts[0].get('/FontDescriptor') if str(f.get('/Subtype')) == '/Type0' else f.get('/FontDescriptor')
    if d is None:
        return None
    try:
        if '/FontFile3' in d:
            data = d.FontFile3.read_bytes()
            if str(d.FontFile3.get('/Subtype')) == '/OpenType':
                from fontTools.ttLib import TTFont

                return len(TTFont(io.BytesIO(data)).getGlyphOrder())
            from fontTools.cffLib import CFFFontSet, Index  # bare CFF: count the CharStrings index itself, which

            f = io.BytesIO(data)
            cff = CFFFontSet()
            cff.decompile(f, None)  # also works with a predefined charset
            f.seek(cff.topDictIndex[0].rawDict['CharStrings'])
            return len(Index(f, isCFF2=False))
        if '/FontFile2' in d:
            from fontTools.ttLib import TTFont

            return len(TTFont(io.BytesIO(d.FontFile2.read_bytes())).getGlyphOrder())
        if '/FontFile' in d:
            return None
    except Exception:
        return 'unreadable'
    return None


def _blank_truetype(advances, box=False):
    """A tiny TrueType font: .notdef plus one empty (but defined) glyph per advance width, 1000 units per em. box: each glyph goes out and back
    along one line: a box but no ink. PDFium (Chrome) reads no letter down the page whose glyph has no box."""
    import io
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    order = ['.notdef'] + [f'blank{k}' for k in range(len(advances))]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({})
    fb.updateHead(
        created=0x7C259DC0, modified=0x7C259DC0
    )  # #220: a fixed date (0x7C259DC0, fontTools' own "January 1, 1970" mark), not the clock: the same input gives the same bytes
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 1))
    pen.lineTo((1, 1))
    pen.closePath()
    glyphs = {'.notdef': pen.glyph()}
    glyphs.update({g: TTGlyphPen(None).glyph() for g in order[1:]})
    if box:
        for g, a in zip(order[1:], advances):
            pen = TTGlyphPen(None)
            pen.moveTo((0, 0))
            pen.lineTo((a, 750))
            pen.closePath()
            glyphs[g] = pen.glyph()
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({'.notdef': (max(advances), 0), **{g: (a, 0) for g, a in zip(order[1:], advances)}})
    fb.setupHorizontalHeader(ascent=1000, descent=-250)
    fb.setupNameTable({'familyName': 'GlyphLessOverlay', 'styleName': 'Regular'})
    fb.setupOS2()
    fb.setupPost()
    b = io.BytesIO()
    fb.save(b)
    return b.getvalue()


def _cid_widths(cf):
    """{cid: width} from a CIDFont's /W array, and its default width."""
    dw = int(round(float(cf.get('/DW', 1000))))
    out = {}
    W = list(cf.get('/W') or [])
    i = 0
    while i < len(W):
        if isinstance(W[i + 1], pikepdf.Array):
            for k, w in enumerate(W[i + 1]):
                out[int(W[i]) + k] = int(round(float(w)))
            i += 2
        else:
            for c in range(int(W[i]), int(W[i + 1]) + 1):
                out[c] = int(round(float(W[i + 2])))
            i += 3
    return out, dw


def fix_ocr_fonts():
    """The hidden OCR layer of a scanned page is text drawn in render mode 3 (invisible). Some OCR tools embed a font
    program for it that holds only .notdef, so every character is undefined (PDF/UA 7.21.8, whatever the render mode).
    A font qualifies when its name is HiddenHorzOCR, HiddenVertOCR or GlyphLessFont, every use of it is in render mode 3,
    and its embedded program really holds only .notdef. Its program is swapped for a blank TrueType one in which every
    character code maps to a defined, empty glyph of the same width. Nothing else changes: same character codes, same
    ToUnicode map (so the same text is read aloud), same widths, still render mode 3. The swap is kept only if a replay
    shows no page looks different and no page's text changed; otherwise it is undone and reported."""
    import io

    use, fobj = collections.defaultdict(lambda: {'modes': collections.Counter(), 'pages': set(), 'refs': 0}), {}

    def walk(stream, pno, res, tr, depth=0):
        if depth > 12:
            return
        fonts = (res or {}).get('/Font') or {}
        xo = (res or {}).get('/XObject') or {}
        cur = None
        gs = []
        for ins in _parsed(stream):
            op, ops = str(ins.operator), ins.operands
            if op == 'q':
                gs.append((tr, cur))
            elif op == 'Q':
                if gs:
                    tr, cur = gs.pop()
            elif op == 'Tf':
                cur = fonts.get(ops[0])
            elif op == 'Tr':
                tr = int(ops[0])
            elif op in TEXT_OPS and cur is not None and _font_name(cur) in OCR_FONT_NAMES:
                u = use[cur.objgen]
                fobj[cur.objgen] = cur
                u['modes'][tr] += 1
                u['pages'].add(pno)
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                u['refs'] += sum(len(bytes(s)) for s in strs) // (2 if str(cur.get('/Subtype')) == '/Type0' else 1)
            elif op == 'Do':
                x = xo.get(ops[0])
                if x is not None and str(x.get('/Subtype')) == '/Form':
                    walk(x, pno, x.get('/Resources') or res, tr, depth + 1)

    for pno, page in enumerate(pages, 1):
        walk(page, pno, page.obj.get('/Resources'), 0)
    if not fobj:
        return
    res_log = log['ocr_fonts'] = {'replaced': [], 'left': []}
    todo = []
    for og, f in fobj.items():
        u, name = use[og], _font_name(f)
        if set(u['modes']) != {3}:
            res_log['left'].append(
                {'font': name, 'why': f'also drawn visibly (render modes {sorted(u["modes"])}); not changed'}
            )
            continue
        if str(f.get('/Subtype')) != '/Type0':
            res_log['left'].append({'font': name, 'why': 'not a Type0 (CID) font; not changed'})
            continue
        g = _glyph_count(f)
        if g == 'unreadable':
            res_log['left'].append({'font': name, 'why': 'its embedded font program could not be read; not changed'})
            continue
        if g != 1:
            continue  # no program (exempt in mode 3), or it already defines glyphs: nothing to fix
        todo.append(f)
    if not todo:
        _group_left(res_log)
        return
    before = io.BytesIO()
    pdf.save(before)
    undo = []
    try:
        _swap_and_replay(todo, use, undo, before, res_log)
    except Exception:
        for f, d, bf in undo:
            f.DescendantFonts = d
            f.BaseFont = bf
        raise


def _swap_and_replay(todo, use, undo, before, res_log):
    import io

    f_name, shared, down = {}, {}, set()  # down: the pages with such a font whose text runs down the page
    for f in todo:
        cf = f.DescendantFonts[0]
        widths, dw = _cid_widths(cf)
        advances = sorted({dw, *widths.values()})
        gid = {a: k + 1 for k, a in enumerate(advances)}
        cmap = bytearray(gid[dw].to_bytes(2, 'big') * 65536)
        for c, w in widths.items():
            if 0 <= c < 65536:
                cmap[2 * c : 2 * c + 2] = gid[w].to_bytes(2, 'big')
        v = str(f.get('/Encoding')) == '/Identity-V'
        k = (v, *advances)
        if v:
            down |= use[f.objgen]['pages']
        if k not in shared:  # fonts with the same widths share one program and one map
            ttf = pdf.make_stream(_blank_truetype(advances, box=v))
            ttf.Length1 = len(ttf.read_bytes())
            shared[k] = ttf
        ttf = shared[k]
        mk = hashlib.sha256(bytes(cmap)).hexdigest()
        if mk not in shared:
            shared[mk] = pdf.make_stream(bytes(cmap))
        od = cf.get('/FontDescriptor') or pikepdf.Dictionary()
        desc = pikepdf.Dictionary(
            Type=pikepdf.Name('/FontDescriptor'),
            FontName=pikepdf.Name('/GlyphLessOverlay'),
            Flags=4,
            FontBBox=pikepdf.Array([0, -250, max(advances), 1000]),
            ItalicAngle=0,
            Ascent=1000,
            Descent=-250,
            CapHeight=1000,
            StemV=80,
            FontFile2=ttf,
        )
        nd = pikepdf.Dictionary(
            Type=pikepdf.Name('/Font'),
            Subtype=pikepdf.Name('/CIDFontType2'),
            BaseFont=pikepdf.Name('/GlyphLessOverlay'),
            CIDSystemInfo=cf.CIDSystemInfo,
            FontDescriptor=pdf.make_indirect(desc),
            CIDToGIDMap=shared[mk],
            DW=dw,
        )
        for k in ('/W', '/W2', '/DW2'):
            if k in cf:
                nd[k] = cf[k]
        undo.append((f, f.DescendantFonts, f.BaseFont))
        f_name[f.objgen] = _font_name(f)
        f.DescendantFonts = pikepdf.Array([pdf.make_indirect(nd)])
        f.BaseFont = pikepdf.Name('/GlyphLessOverlay')
    after = io.BytesIO()
    pdf.save(after)
    check = sorted(set().union(*(use[f.objgen]['pages'] for f in todo)))
    import pypdfium2 as pdfium

    A, B, differ, changed = pdfium.PdfDocument(before.getvalue()), pdfium.PdfDocument(after.getvalue()), [], []
    for pno in check:
        a, b = A[pno - 1], B[pno - 1]
        if a.render(scale=1).to_pil().tobytes() != b.render(scale=1).to_pil().tobytes():
            differ.append(pno)
        ta, tb = a.get_textpage(), b.get_textpage()
        if ta.get_text_range() == tb.get_text_range():
            continue
        na, nb = (
            collections.Counter(''.join(t.get_text_range().replace('\ufffe', '-').split())) for t in (ta, tb)
        )  # U+FFFE: PDFium's own mark for a hyphen at a line's end
        if pno not in down or na - nb:
            changed.append(pno)  # text down the page is read now where it wasn't before: nothing of it may be lost
    A.close()
    B.close()
    if differ or changed:
        for f, d, bf in undo:
            f.DescendantFonts = d
            f.BaseFont = bf
        log['deferred'].append(
            {
                'what': 'invisible OCR-layer font with no defined glyphs: blank-glyph replacement undone',
                'why': f'the replay showed {len(differ)} pages looking different ({", ".join(map(PG, differ))}) and {len(changed)} pages with changed text ({", ".join(map(PG, changed))}); a person must fix the font',
            }
        )
        res_log['left'] += [
            {'font': f_name[f.objgen], 'why': 'replay showed a change; replacement undone'} for f, _, _ in undo
        ]
        _group_left(res_log)
        return
    names = collections.Counter(f_name[f.objgen] for f, _, _ in undo)
    for nm, c in names.items():
        fs = [f for f, _, _ in undo if f_name[f.objgen] == nm]
        res_log['replaced'].append(
            {
                'font': nm,
                'font_objects': c,
                'pages': len(set().union(*(use[f.objgen]['pages'] for f in fs))),
                'glyph_references': sum(use[f.objgen]['refs'] for f in fs),
                'pages_replayed': len(check),
            }
        )
    ok('fonts: invisible OCR-layer font given defined blank glyphs', len(undo))
    _group_left(res_log)


def _group_left(res_log):
    c = collections.Counter((x['font'], x['why']) for x in res_log['left'] if 'font_objects' not in x)
    res_log['left'] = [x for x in res_log['left'] if 'font_objects' in x] + [
        {'font': f, 'why': w, 'font_objects': n} for (f, w), n in c.items()
    ]


# ================================================================== always, last: the tag-tree index matches the tree
def pt_new_key(value):
    """A new key in the tag-tree index (ParentTree) holding value, after every key in use; returns the key. Shared by
    fix_parenttree and the leftover-text step (#223), which gives a page its first index array."""

    def keys(node, acc):
        if '/Nums' in node:
            acc += [int(node.Nums[j]) for j in range(0, len(node.Nums), 2)]
        for k in node.get('/Kids') or []:
            keys(k, acc)
        return acc

    if '/ParentTree' not in st:
        st.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array()))
    key = max([int(st.get('/ParentTreeNextKey', 0))] + [k + 1 for k in keys(st.ParentTree, [])])
    node = st.ParentTree
    path = [node]
    while '/Kids' in node and len(node.Kids):
        node = node.Kids[len(node.Kids) - 1]
        path.append(node)
    if '/Nums' not in node:
        node.Nums = pikepdf.Array()
    node.Nums.append(key)
    node.Nums.append(value)
    for n in path:
        if '/Limits' in n:
            n.Limits = pikepdf.Array([n.Limits[0], key])
    st.ParentTreeNextKey = key + 1
    run._NTC.pop(st.ParentTree.objgen, None)  # nt_find's map of the tree: made again on next use
    return key


def fix_parenttree():
    reindex()
    new_key = pt_new_key
    by_page = collections.defaultdict(list)
    for (pg, m), el in owner.items():
        if pg:
            by_page[pg].append((m, el))
    fixed = 0
    for pg, items in by_page.items():
        page = pages[pg - 1].obj
        arr = pt_arr(pg) if '/StructParents' in page else None
        if arr is None:
            arr = pdf.make_indirect(pikepdf.Array())
            page.StructParents = new_key(arr)
            arr = pt_arr(pg)
        for m, el in items:
            while len(arr) <= m:
                arr.append(None)
            cur = arr[m]
            if not (isinstance(cur, pikepdf.Dictionary) and cur.objgen == el.objgen):
                arr[m] = el
                fixed += 1
                if len(log.setdefault('parenttree_repaired', [])) < 200:
                    log['parenttree_repaired'].append(
                        {
                            'page': pg,
                            'mcid': m,
                            'was': None
                            if cur is None
                            else S(cur)
                            if isinstance(cur, pikepdf.Dictionary)
                            else str(cur)[:20],
                            'now': S(el),
                        }
                    )
    if fixed:
        ok('tag tree index: entries repaired', fixed)
    # #166: the forms' own arrays too, for a form drawn once (a form drawn in several places has one array for every draw):
    # each run one element names gets that element; a slot naming an element that holds no run of that number is cleared
    held, forms_, ffixed, fcleared = collections.defaultdict(dict), {}, 0, 0
    for (pg, m), lst in fowner.items():
        for o, f in lst:
            forms_[f.objgen] = f
            held[f.objgen].setdefault(m, set()).add(o.objgen)
    for og, f in forms_.items():
        if _form_uses_all().get(og, 0) != 1 or '/StructParents' not in f:
            continue
        arr = pt_form_arr(f)
        if arr is None:
            continue
        for m, els in held[og].items():
            if len(els) != 1:
                continue
            el = pdf.get_object(next(iter(els)))
            while len(arr) <= m:
                arr.append(None)
            if not (isinstance(arr[m], pikepdf.Dictionary) and arr[m].objgen == el.objgen):
                arr[m] = el
                ffixed += 1
        for i in range(len(arr)):
            if isinstance(arr[i], pikepdf.Dictionary) and arr[i].objgen not in held[og].get(i, set()):
                arr[i] = None
                fcleared += 1
    if ffixed:
        ok('tag tree index: form entries repaired', ffixed)
    if fcleared:
        ok('tag tree index: form entries naming an element that no longer holds the text cleared', fcleared)


# ================================================================== always, after the index is rebuilt: no entry may point outside the tree
def fix_index():
    """ParentTree and IDTree entries that point at a tag no longer reachable from the StructTreeRoot (dangling) are
    cleared: a ParentTree entry becomes null (its key stays, so no page, form or annotation loses its index), and the
    IDTree is rewritten without the dangling names. Nothing on a page, no text and no reachable tag changes."""
    tree = set()
    stack = list(kids(st))
    while stack:
        n = stack.pop()
        if is_elem(n):
            tree.add(n.objgen)
            stack += kids(n)
    key_page = {int(p.obj['/StructParents']): i + 1 for i, p in enumerate(pages) if '/StructParents' in p.obj}
    res = log['index_cleanup'] = {'parenttree': [], 'idtree': []}

    def walk(node):
        if '/Nums' in node:
            a = node.Nums
            for j in range(1, len(a), 2):
                key, v = int(a[j - 1]), a[j]
                if isinstance(v, pikepdf.Array):
                    for m in range(len(v)):
                        el = v[m]
                        if isinstance(el, pikepdf.Dictionary) and el.objgen not in tree:
                            res['parenttree'].append(
                                {'key': key, 'mcid': m, 'page': key_page.get(key), 'tag': S(el) if '/S' in el else '?'}
                            )
                            v[m] = None
                elif isinstance(v, pikepdf.Dictionary) and v.objgen not in tree:
                    res['parenttree'].append({'key': key, 'page': None, 'tag': S(v) if '/S' in v else '?'})
                    a[j] = None
        for k in node.get('/Kids') or []:
            walk(k)

    if '/ParentTree' in st:
        walk(st.ParentTree)
    if '/IDTree' in st:
        pairs = []

        def idw(node):
            if '/Names' in node:
                nm = node.Names
                for j in range(0, len(nm), 2):
                    pairs.append((bytes(nm[j]), nm[j + 1]))
            for k in node.get('/Kids') or []:
                idw(k)

        idw(st.IDTree)
        keep = []
        for k, v in pairs:
            if isinstance(v, pikepdf.Dictionary) and v.objgen in tree:
                keep.append((k, v))
            else:
                res['idtree'].append(
                    {
                        'id': k.decode('latin-1'),
                        'tag': (S(v) if '/S' in v else 'not a tag')
                        if isinstance(v, pikepdf.Dictionary)
                        else 'null: points at nothing',
                    }
                )
        if res['idtree']:
            flat = []
            for k, v in sorted(keep, key=lambda kv: kv[0]):
                flat += [pikepdf.String(k), v]
            st.IDTree = pikepdf.Dictionary(Names=pikepdf.Array(flat))
    if res['parenttree']:
        ok('tag tree index: entries pointing outside the tree cleared (ParentTree)', len(res['parenttree']))
    if res['idtree']:
        ok('tag tree index: entries pointing outside the tree removed (IDTree)', len(res['idtree']))


def fix_form_keys():
    """A form drawn in several places that claims a place in the tag-tree index and holds nothing tagged (a cover motif)
    loses the claim: veraPDF's 7.20-2 fails it for that alone. Every condition is in tagfix.idle_form_keys; a form that
    holds tagged text keeps its key, and its fault. Nothing on a page, no text and no tag changes."""
    out = log['form_keys_removed'] = []
    for f, where in tagfix.idle_form_keys(pdf, pages):
        del f['/StructParents']
        out.append({'pages': sorted(set(where)), 'draws': len(where)})
    if out:
        ok('tag tree index: unused claims of reused graphics removed', len(out))
        rule_fix('7.20-2', len(out))


def fix_tabs():
    """Every page with annotations (links, notes) gets /Tabs /S: the keyboard and a screen reader move through them in
    the order of the tag structure, not by position or by the order they were added (PDF/UA, WCAG 2.4.3)."""
    n = 0
    for page in pages:
        if page.obj.get('/Annots') and str(page.obj.get('/Tabs')) != '/S':
            page.obj.Tabs = pikepdf.Name('/S')
            n += 1
    if n:
        ok('tab order: /Tabs /S set on pages with annotations', n)
    log['tabs_set'] = n
    rule_fix('7.18.3-1', n)


# ================================================================== always: font maps (3.6)
DIGIT_PUA = {
    **{0xF730 + n: n for n in range(10)},  # Adobe old-style digits zerooldstyle…nineoldstyle
    0xF639: 0,
    0xF6DC: 1,
    **{0xF63A + k: k + 2 for k in range(8)},
}  # Minion Pro lining digits (identified by rendering)
NAME_DIGIT = {
    w: n for n, w in enumerate(('zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'))
}
DIGIT_CONF, DIGIT_CTX_CONF, DASH_MIN_EM, DASH_MAX_EM = 90, 60, 2.5, 0.15


def _cmap_entries(data):
    """code -> Unicode hex string, from a ToUnicode CMap (bfchar and bfrange, both range forms)."""
    s = data.decode('latin-1')
    m = {}
    for blk in re.findall(r'beginbfchar(.*?)endbfchar', s, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>', blk):
            m[int(a, 16)] = b.upper()
    for blk in re.findall(r'beginbfrange(.*?)endbfrange', s, re.S):
        for a, b, rest in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]+>)', blk):
            lo, hi = int(a, 16), int(b, 16)
            if rest.startswith('['):
                for k, v in zip(range(lo, hi + 1), re.findall(r'<([0-9A-Fa-f]+)>', rest)):
                    m[k] = v.upper()
            else:
                v0 = rest.strip('<>')
                start = int(v0, 16)
                for k in range(lo, hi + 1):
                    m[k] = f'{start + k - lo:0{len(v0)}X}'
    space = re.search(r'begincodespacerange(.*?)endcodespacerange', s, re.S)
    return m, (space.group(1).strip() if space else '<00> <FF>')


def _cmap_stream(entries, space):
    items = sorted(entries.items())
    out = [
        '/CIDInit /ProcSet findresource begin',
        '12 dict begin',
        'begincmap',
        '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
        '/CMapName /Adobe-Identity-UCS def',
        '/CMapType 2 def',
        f'{len(space.splitlines())} begincodespacerange',
        space,
        'endcodespacerange',
    ]
    for i in range(0, len(items), 100):
        chunk = items[i : i + 100]
        out.append(f'{len(chunk)} beginbfchar')
        out += [f'<{k:02X}> <{v}>' for k, v in chunk]
        out.append('endbfchar')
    out += ['endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end']
    return pdf.make_stream('\n'.join(out).encode('latin-1'))


def _render_glyph(font, codes, size=200):
    """The glyphs (one code or a list) set alone on a scratch page at 1 px per point, cropped to their ink with a margin."""
    import pypdfium2 as pdfium, io

    codes = codes if isinstance(codes, list) else [codes]
    tmp = pikepdf.new()
    f = tmp.copy_foreign(font)
    tmp.add_blank_page(page_size=(size * (len(codes) + 2) + 200, size * 2))
    tmp.pages[0].obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F=f))
    tmp.pages[0].obj.Contents = tmp.make_stream(
        f'BT /F {size} Tf 60 {size // 2} Td <{"".join(f"{c:02X}" for c in codes)}> Tj ET'.encode()
    )
    buf = io.BytesIO()
    tmp.save(buf)
    buf.seek(0)
    img = pdfium.PdfDocument(buf)[0].render(scale=1, grayscale=True).to_pil()
    box = img.point(lambda v: 255 if v < 128 else 0).getbbox()
    return img.crop((box[0] - 30, box[1] - 30, box[2] + 30, box[3] + 30)) if box else img


def _read_digits(img):
    """Tesseract's reading of a one-line image, digits only: (text, mean word confidence)."""
    import subprocess, tempfile, csv, io
    from lib.places import place  # #227: one of the computer's places, as for every page that Tesseract reads

    with tempfile.TemporaryDirectory() as d, place():
        pth = os.path.join(d, 'g.png')
        img.save(pth)
        r = subprocess.run(
            ['tesseract', pth, 'stdout', '--psm', '7', '-c', 'tessedit_char_whitelist=0123456789', 'tsv'],
            capture_output=True,
            text=True,
        )
    rows = [
        w
        for w in csv.DictReader(io.StringIO(r.stdout), delimiter='\t', quoting=csv.QUOTE_NONE)
        if (w.get('text') or '').strip()
    ]
    return ''.join(w['text'].strip() for w in rows), (sum(float(w['conf']) for w in rows) / len(rows) if rows else 0.0)


DIGIT_CACHE = {}


def _check_digits(font, cand):
    """cand: {code: (expected digit, glyph name)}. A glyph alone is often misread (an old-style 0 looks like o, a 1 like I),
    so each one is read between two other digit glyphs of the same font ("2?2", "3?3"): both lines must read exactly as
    expected, at least one of them with DIGIT_CTX_CONF confidence (Tesseract sometimes reports 0 for an exact reading). The context glyphs are taken from those whose name agrees with their expected digit, so a wrongly mapped
    glyph never serves as context: a wrong mapping can only make a glyph "not confirmed", never a false pass.
    Returns {code: (confirmed, what was read, best confidence, contradicted: read cleanly as another digit)}."""
    fd = font.get('/FontDescriptor')
    prog = next((fd[k] for k in ('/FontFile', '/FontFile2', '/FontFile3') if fd is not None and k in fd), None)
    key = prog.objgen if prog is not None and prog.is_indirect else None

    def stated(nm):
        return next((n for w, n in NAME_DIGIT.items() if nm.startswith(w)), None)

    good = [c for c, (want, nm) in cand.items() if stated(nm) in (None, want)]
    order = sorted(good, key=lambda c: (cand[c][0] not in (2, 3, 4, 5, 6, 7), c))  # digits that read well alone first
    out = {}
    for code, (want, nm) in cand.items():
        ctx = []
        for c in order:  # up to four context glyphs other than this one, distinct digits
            if c != code and cand[c][0] not in [cand[a][0] for a in ctx]:
                ctx.append(c)
            if len(ctx) == 4:
                break
        ck = (key, code, tuple(ctx)) if key else None
        if ck and ck in DIGIT_CACHE:
            out[code] = DIGIT_CACHE[ck]
            continue
        if len(ctx) < 2:  # too few digits in the font for context: read it alone
            t, cf = _read_digits(_render_glyph(font, code))
            r = (t == str(want) and cf >= DIGIT_CONF, t, round(cf), t != str(want) and len(t) == 1 and cf >= DIGIT_CONF)
        else:
            exact, contra, reads, confs = 0, False, [], []
            for a in ctx:  # two exact readings confirm; Tesseract sometimes drops or swaps one
                t, cf = _read_digits(_render_glyph(font, [a, code, a]))
                d = str(cand[a][0])
                reads.append(t)
                confs.append(cf)
                if t == f'{d}{want}{d}':
                    exact += 1
                elif len(t) == 3 and t[0] == t[2] == d and t[1] != str(want) and cf >= DIGIT_CTX_CONF:
                    contra = True  # clean: another digit
                if exact == 2 or contra:
                    break
            r = (
                exact >= 2 and not contra and max(confs) >= DIGIT_CTX_CONF,
                ' / '.join(reads),
                round(max(confs)),
                contra,
            )
        out[code] = r
        if ck:
            DIGIT_CACHE[ck] = r
    return out


def _dash_shape(img, size=200):
    """Width and height of the glyph's ink in em: a three-em dash is one bar about 3 em wide and very thin."""
    box = img.point(lambda v: 255 if v < 128 else 0).getbbox()
    return ((box[2] - box[0]) / size, (box[3] - box[1]) / size) if box else (0.0, 0.0)


def fix_font_maps():
    """Characters whose font maps them to the wrong Unicode value (3.6): private-use digits (Adobe old-style U+F730–F739,
    Minion lining U+F639–F641/F6DC) become 0–9, and a glyph named threeemdash with no map entry becomes three em dashes.
    Every glyph is confirmed by rendering it alone: a digit must be read as that digit by Tesseract (and agree with the
    digit its glyph name states, if it states one); the dash must be one bar at least 2.5 em wide and under 0.15 em tall.
    Only the font's ToUnicode map changes (a new copy per font), never the page content, so pages look exactly the same.
    Without Tesseract the step is skipped with a note."""
    import shutil

    res = log['font_maps'] = {'fonts': [], 'for_verify': [], 'review': []}
    fonts, seen = [], set()
    for page in pages:
        for res_ in [page.obj.get('/Resources') or {}] + [
            x.get('/Resources') or {}
            for x in ((page.obj.get('/Resources') or {}).get('/XObject') or {}).values()
            if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form'
        ]:
            for f in (res_.get('/Font') or {}).values():
                if isinstance(f, pikepdf.Dictionary) and f.objgen not in seen:
                    seen.add(f.objgen)
                    fonts.append(f)
    todo = []
    for f in fonts:
        if str(f.get('/Subtype')) not in ('/Type1', '/TrueType', '/MMType1') or '/ToUnicode' not in f:
            continue
        try:
            entries, space = _cmap_entries(f.ToUnicode.read_bytes())
        except Exception:
            continue
        names = {}
        enc = f.get('/Encoding')
        if isinstance(enc, pikepdf.Dictionary) and '/Differences' in enc:
            code = 0
            for x in enc.Differences:
                if isinstance(x, int) or (hasattr(x, '_type_code') and x._type_code == pikepdf.ObjectType.integer):
                    code = int(x)
                else:
                    names[code] = str(x).lstrip('/')
                    code += 1
        cand = {}
        for code, v in entries.items():
            if len(v) == 4 and int(v, 16) in DIGIT_PUA:
                cand[code] = ('digit', DIGIT_PUA[int(v, 16)], v)
        for code, nm in names.items():
            if nm == 'threeemdash' and (code not in entries or not entries[code] or int(entries[code][:4], 16) < 32):
                cand[code] = ('dash', None, entries.get(code))
        if cand:
            todo.append((f, entries, space, names, cand))
    if not todo:
        return
    if not shutil.which('tesseract'):
        res['skipped'] = (
            'Tesseract is not installed: font maps not checked (private-use digits and three-em dashes left as they are)'
        )
        log['deferred'].append({'what': 'font maps not checked (3.6)', 'why': res['skipped']})
        return
    # one decision per font (BaseFont), map value and glyph name, across all its objects (the same glyph in every copy):
    # corrected when at least one copy confirms it and contradictions are at most a quarter of the confirmations
    verdict = collections.defaultdict(lambda: {'ok': 0, 'contra': 0})  # copies that confirm / contradict
    checked = {}
    for f, entries, space, names, cand in todo:
        bf = fontname.base(f)
        checked[f.objgen] = _check_digits(
            f, {c: (want, names.get(c, '')) for c, (kind, want, _) in cand.items() if kind == 'digit'}
        )
        for c, (confirmed, _, _, contra) in checked[f.objgen].items():
            v = verdict[(bf, cand[c][2], names.get(c, ''))]
            v['ok'] += bool(confirmed)
            v['contra'] += bool(contra)
    for f, entries, space, names, cand in todo:
        bf = fontname.base(f)
        fixed, failed = {}, []

        def agreed(v):
            return v['ok'] > 0 and v['contra'] * 4 <= v['ok']  # Tesseract can misread one copy confidently

        digits = {
            c: (agreed(verdict[(bf, cand[c][2], names.get(c, ''))]), r[1], r[2], r[3])
            for c, r in checked[f.objgen].items()
        }
        for code, (kind, want, old) in sorted(cand.items()):
            nm = names.get(code, '')
            if kind == 'digit':
                confirmed, read, conf, _ = digits[code]
                stated = next((n for w, n in NAME_DIGIT.items() if nm.startswith(w)), None)
                if confirmed and stated in (None, want):
                    fixed[code] = f'{0x30 + want:04X}'
                else:
                    item = {
                        'font': bf,
                        'code': code,
                        'glyph': nm,
                        'expected': str(want),
                        'read': read,
                        'confidence': conf,
                        'mapped_to': f'U+{old}',
                    }
                    failed.append(item)
                    if stated is not None:
                        res['review'].append(
                            {
                                **item,
                                'why': 'the glyph name states a different digit than the map'
                                if stated != want
                                else 'the glyph name states this digit but rendering did not confirm it',
                            }
                        )
            else:
                w, h = _dash_shape(_render_glyph(f, code))
                if w >= DASH_MIN_EM and h <= DASH_MAX_EM:
                    fixed[code] = '201420142014'
                else:
                    failed.append(
                        {
                            'font': bf,
                            'code': code,
                            'glyph': nm,
                            'expected': 'three-em dash',
                            'read': f'{w:.2f} × {h:.2f} em',
                            'mapped_to': old and f'U+{old}' or 'nothing',
                        }
                    )
        for code in [
            c
            for c in fixed
            if any(o != c and entries.get(o) == entries.get(c) and fixed.get(o) != fixed[c] for o in entries)
        ]:
            failed.append(
                {
                    'font': bf,
                    'code': code,
                    'glyph': names.get(code, ''),
                    'expected': bytes.fromhex(fixed[code]).decode('utf-16-be'),
                    'read': 'confirmed',
                    'mapped_to': f'U+{entries.get(code)}',
                }
            )
            res['review'].append(
                {
                    **failed[-1],
                    'why': 'another code in this font has the same map value and is not corrected the same way',
                }
            )
            del fixed[code]  # verify could not tell the two apart: leave both as they are
        if fixed:
            new = dict(entries)
            new.update(fixed)
            f.ToUnicode = _cmap_stream(new, space)
            for code, v in fixed.items():
                oldv = entries.get(code)
                new_text = bytes.fromhex(v).decode('utf-16-be')
                res['for_verify'].append(
                    {
                        'font': bf,
                        'old': chr(int(oldv, 16))
                        if oldv and len(oldv) == 4 and int(oldv, 16) >= 32
                        else f'(cid:{code})',
                        'new': new_text,
                    }
                )
            ok(f'font map: {len(fixed)} characters corrected in {bf}', 1)
        res['fonts'].append(
            {
                'font': bf,
                'obj': f'{f.objgen[0]} {f.objgen[1]}',
                'checked': len(cand),
                'passed': len(fixed),
                'failed': failed,
                'fixed': {str(c): bytes.fromhex(v).decode('utf-16-be') for c, v in fixed.items()},
            }
        )


# ================================================================== after fix_paths: the language step's content edits (#118)
_inherited = tagfix.inherited


def _render_pages(items, texts=None):
    """[RGB image at verify.py's scale] for (page, contents[, {form objgen: content bytes}]) items, in order, drawn from a
    scratch PDF holding only those pages (their size, rotation, resources and the given contents). A form given new content
    is replaced in the scratch page's resources only (#165): the real file is untouched. texts: a list to fill with each
    page's text as pdfium reads it, invisible text included (review 09, R7)."""
    import io, pypdfium2 as pdfium

    if not items:
        return []  # no page's content changes (a Span over whole runs, nothing in the marks to
    scratch = pikepdf.new()  # edit): pdfium can't open a PDF with no pages (proposal 20 (b)'s test 6)
    for it in items:
        page, contents = it[0], it[1]
        forms = it[2] if len(it) > 2 and it[2] else {}
        res = _inherited(page, '/Resources') or pikepdf.Dictionary()
        if forms:
            res = pikepdf.Dictionary({k: v for k, v in res.items()})
            xo = pikepdf.Dictionary({k: v for k, v in (res.get('/XObject') or {}).items()})
            for name, x in list(xo.items()):
                if isinstance(x, pikepdf.Stream) and x.objgen in forms:
                    y = pdf.make_stream(forms[x.objgen])
                    for k, v in x.items():
                        if k not in ('/Length', '/Filter', '/DecodeParms'):
                            y[k] = v
                    xo[name] = y
            res['/XObject'] = xo
        held = {'/Type': pikepdf.Name.Page, '/Contents': contents, '/Resources': res}
        for k in ('/MediaBox', '/CropBox', '/Rotate', '/UserUnit'):
            v = _inherited(page, k)
            if v is not None:
                held[k] = v
        # copy_foreign takes indirect objects only: the page's parts go across inside one holder (never saved: nothing
        # in this file refers to it)
        scratch.pages.append(pikepdf.Page(scratch.copy_foreign(pdf.make_indirect(pikepdf.Dictionary(held)))))
    buf = io.BytesIO()
    scratch.save(buf)
    doc = pdfium.PdfDocument(buf.getvalue())
    try:
        if texts is not None:
            for i in range(len(items)):
                tp = doc[i].get_textpage()
                try:
                    texts.append(tp.get_text_range())
                finally:
                    tp.close()
        return [doc[i].render(scale=1.2).to_pil().convert('RGB') for i in range(len(items))]
    finally:
        doc.close()


def _same_image(a, b):
    from PIL import ImageChops

    return ImageChops.difference(a, b).getbbox() is None


def write_new(pno, new):
    """An edit's content written: the page's content stream, and each form's own content (#165). None: nothing."""
    if new is None:
        return
    if new['page'] is not None:
        pages[pno - 1].obj.Contents = new['page']
    for og, data in new['forms'].items():
        _FORM_OBJ[og].write(data)


# ================================================================== 6b. line-end hyphens (#176)
# #176 (Executor: join words broken by a line-end hyphen for screen readers; sponsor checklist 3.3): a word broken at a real
# line end ("anthol-" | "ogy") gets one Span over both halves (and the hyphen, or the publisher's hyphen Span, between
# them) with the joined word as its spoken text ("anthology"). The spoken text differs from print only by the line-end
# hyphen (sponsor rule 1), and no AI decides it, so no person's approval is needed. Planned here, after "language", and
# written in fix_language_parts' late pass beside the language places, as a phrase of its own kind (review 09 H1): one
# content edit and one render check per page for both. A pair never costs a language tag (review 03 H1): a unit refused
# while it holds a pair is tried again without the pair's cuts, a word whose language tag moved onto the pair gets it
# back, and a pair refused beside a place #172 retries waits for that second pass. APPLY_HYPHENS=off turns the step off
# (measurement and the NVDA control files only).
HY_STEP = os.environ.get('APPLY_HYPHENS', '') != 'off'
HYR = log['hyphens'] = {
    'line_end': 0,
    'planned': 0,
    'joined': 0,
    'case_a': 0,
    'case_b': 0,
    'left': collections.Counter(),
    'refused': collections.Counter(),
    'waited': 0,
    'written': [],
    'left_examples': [],
    'retried_pages': [],
    'restored_pages': [],
}
_HY_PHRASES = []  # this pass's planned pairs, phrase-shaped (gid ('h', hid)); cleared with _LANG_PHRASES by #172's second pass
_HY_BY = {}  # hid -> its plan
HY_ON = {}  # hid -> True while the pair may still be written in this pass
HY_OFF = {}  # hid -> why it was taken out
HY_DONE = set()  # hids written
PAIR_SPANS = set()  # objgens of the pair Spans written
HY_CAND = {}  # hid -> (page, the finder's pair): what a second pass plans again
HY_WAIT = []  # hids waiting for #172's second pass: kept apart from what that pass clears (review 03 L2)
_HY_INVIS = {}


def hy_left(pno, why, r=None, detail=None):
    HYR['left'][why] += 1
    if len(HYR['left_examples']) < 200 and why not in ('mid_line', 'keep', 'same_line_next', 'not_line_end'):
        HYR['left_examples'].append(
            {
                'page': pno,
                'why': why,
                'word': f'{(r or {}).get("a", "")}-{(r or {}).get("b", "")}',
                **({'detail': detail} if detail else {}),
            }
        )
    return None


def _hy_invisible(pno, f):
    """The MCIDs drawn as invisible text (an OCR layer) in the page's content or in form f."""
    key = (pno, stream_key(f))
    if key not in _HY_INVIS:
        if f is None:
            if pno not in _CONTENT:
                try:
                    _CONTENT[pno] = _parsed(pages[pno - 1])
                except Exception:
                    _CONTENT[pno] = None
            ins, res = _CONTENT[pno], _inherited(pages[pno - 1], '/Resources') or {}
        else:
            ins, res = _form_ins(f), f.get('/Resources') or _inherited(pages[pno - 1], '/Resources') or {}
        _HY_INVIS[key] = hyphens.invisible_mcids(ins or [], res)
    return _HY_INVIS[key]


def _hy_letters(pno, m, a, b):
    rc = run_chars(pno, m)
    return {j for j in range(a, b + 1) if j < len(rc) and re.search(r'[^\W_]', rc[j]['text'])}


def plan_pair(pno, r, again=False):
    """One finder pair to a planned phrase of its own kind, or None (left as printed, counted). Checks, before any edit:
    tagged, upright text not rewritten from OCR and not invisible (asked before the runs' shape, so that OCR text is counted
    as OCR text), not printed over a page picture, no URL; one, two or three runs (the second, a
    publisher's hyphen Span: review 03 M1's admission); every run placeable in one stream; both halves under one element
    with no spoken text above it and no Link; the pieces next to each other in its /K (blank runs between); and how the
    language step's places lie over the word (cases A and B, review 09; 10 §2)."""
    hid = len(HY_CAND)
    HY_CAND[hid] = (pno, r)

    def left(why, detail=None):
        return hy_left(pno, why, r, detail)

    first, second, hy = r['first'], r['second'], r['hy']
    cs = first + second
    if any(c.get('mcid') is None for c in cs):
        return left('untagged')
    if any(c.get('upright') is False for c in cs):
        return left('rotated')
    if pno in rewritten_pages():
        return left('ocr_rewritten')
    if ocrwords.URL.search(r.get('words') or r['text']):
        return left('url')
    if not hyphens.spoken_matches_print(r['spoken'], cs):
        return left('rule1')
    for m in {c['mcid'] for c in cs}:
        o_, f_, why = run_at(pno, m, len(run_chars(pno, m)))
        if o_ is not None and not why and m in _hy_invisible(pno, f_):
            return left('ocr_invisible')
    if r['over_picture']:
        return left('over_picture')
    keys = []
    for c in cs:
        k = (c['mcid'], c.get('mcs'))
        if not keys or keys[-1] != k:
            keys.append(k)
    hk = (hy['mcid'], hy.get('mcs'))
    if len(set(keys)) != len(keys) or len(keys) > 3:
        return left('halves_runs')
    if len(keys) == 3:
        if keys[1] != hk or ''.join(c['text'] for c in run_chars(pno, hk[0])).strip() != hy['text']:
            return left('halves_runs')
        segkeys, child_m = [keys[0], keys[2]], hk[0]
    else:
        if len(keys) == 2 and hk != keys[0]:
            return left('halves_runs')
        segkeys, child_m = keys, None
    ms = [k[0] for k in segkeys] + ([child_m] if child_m is not None else [])
    if len(set(ms)) != len(ms):
        return left('halves_runs')
    own_, fs_ = {}, {}
    for m in ms:
        o_, f_, why = run_at(pno, m, len(run_chars(pno, m)))
        if o_ is None or why:
            return left('not_placeable', why)
        own_[m], fs_[m] = o_, f_
    if len({stream_key(f_) for f_ in fs_.values()}) != 1:
        return left('streams')
    fx = fs_[ms[0]]
    sk = stream_key(fx)
    if child_m is not None and (pno, child_m) in _LANG_UNDO:
        return left('language_whole_run')
    # a half tag_run tagged as a whole run (teika's italic romanized words): its language Span moves into the pair Span
    # as a child, keeping its /Lang; the pair Span carries the same language (case A, without withdrawing anything)
    wrapped = {}
    in_pair = {id(c_) for c_ in cs}  # round 20 (step times): built once, not per character
    for k in segkeys:
        m = k[0]
        if (pno, m) not in _LANG_UNDO:
            continue
        kind_, o_, x_, _f = _LANG_UNDO[(pno, m)]
        sp_ = x_[1] if kind_ == 'wrap' else o_
        rc = run_chars(pno, m)
        if not same(sp_, own_[m]) or '/Lang' not in sp_:
            return left('language_whole_run', 'the tag is not over the half alone')
        outside = ''.join(c['text'] for c in rc if id(c) not in in_pair).strip()
        if re.search(r'[^\W_]', outside):
            return left('language_whole_run', f'its run holds more: "{outside[:20]}"')
        wrapped[m] = sp_
    if wrapped and any(id(c) not in in_pair and c['text'].strip() for m in wrapped for c in run_chars(pno, m)):
        # punctuation beside a half tagged whole ("suki."): the pair covers the whole runs, and its spoken text keeps the punctuation
        allc = []
        for k in keys:
            allc += run_chars(pno, k[0])
        r = dict(r, spoken=hyphens.spoken_of(allc, r['hy']), text=''.join(c['text'] for c in allc))
        cs = [c for c in allc if c['text'].strip()]
        if not hyphens.spoken_matches_print(r['spoken'], cs):
            return left('rule1')
        HY_CAND[hid] = (pno, r)

    def owner_of(m):
        return parent_of.get(wrapped[m].objgen) if m in wrapped else own_[m]

    o = owner_of(segkeys[0][0])
    if o is None or any(not same(owner_of(k[0]), o) for k in segkeys):
        return left('different_elements')
    if wrapped and (len(wrapped) != len(segkeys) or len({str(x.Lang) for x in wrapped.values()}) != 1):
        return left('language_part_of_word')
    children, e = {sp_.objgen: [m] for m, sp_ in wrapped.items()}, None
    if child_m is not None:  # review 03 M1: the publisher's hyphen Span
        e = own_[child_m]
        why = langjoin.why_hyphen(run.CHILD_RULE, e)
        if why is None and not same(parent_of.get(e.objgen), o):
            why = "the hyphen's tag is not in the halves' element"
        if why is None and [x[2] for x in own_runs(e, eff_pg.get(e.objgen))] != [child_m]:
            why = "the hyphen's tag holds other text"
        if why is None and any(
            x[0] != pno or x[1] != (None if fx is None else skey(fx)) for x in own_runs(e, eff_pg.get(e.objgen))
        ):
            why = "the hyphen's tag is on another page or stream"
        if why is None:
            info = _page_forms(pno)
            if info['sources'][child_m] != 1 or (fx is not None and child_m in info['page_mcids']):
                why = "the text's number is used twice on the page"
        if why:
            return left('hyphen_tag', why)
        children[e.objgen] = [child_m]
    return plan_spoken_span(
        pno,
        hid,
        o,
        segkeys,
        cs,
        fx,
        sk,
        wrapped,
        children,
        e,
        left,
        again,
        HYR,
        {'form': f'{r["a"]}-{r["b"]}', 'text': r['text'], 'spoken': r['spoken']},
    )


def in_its_link(link: pikepdf.Dictionary, o: pikepdf.Dictionary, kind: str) -> bool:
    """Words of tag o may get a spoken text inside this link: a heading group in its own Link (step 6), words op_link_text put there (#227), and a
    split word or a word broken at a line's end where the link's alt text, which hid all its words, goes at the end (304r)."""
    if same(link, o) and (kind == 'heading' or link.objgen in NAMED_LINKS):
        return True
    return kind != 'heading' and alt_goes(link)


def plan_spoken_span(
    pno, hid, o, segkeys, cs, fx, sk, wrapped, children, e, left, again, tally, fields, kind='pair', part_extra=None
):
    """#180 (refactor of #176's plan_pair): one Span with its own spoken text over the characters cs, which lie in the runs
    segkeys [(MCID, stream)] of the element o, planned as a phrase of its own kind in fix_language_parts' late pass. Shared
    by a line-end pair (kind 'pair') and a heading's corrected words (#180, kind 'heading'). Checks: no spoken text above o
    and no Link; the pieces next to each other in o's /K (blank runs between); each run's share contiguous, with nothing
    but space outside the pieces between runs; and how the language step's places lie over the characters (cases A and B,
    #176 review 09; 10 §2). wrapped: {MCID: the language Span tag_run wrote over that whole run}; children: {objgen:
    [MCID]} child tags the Span takes in whole; e: the publisher's hyphen Span (pairs only). tally: the counters to add to
    (HYR for pairs). fields: form, text and spoken text. None when left (counted by `left`), else the plan."""
    if unspoken_owner(o):
        return left('spoken_owner')
    n_ = o
    for _ in range(200):
        if n_ is None or not is_elem(n_):
            break
        if mapped(S(n_)) == 'Link' and not in_its_link(n_, o, kind):
            return left('link')
        n_ = parent_of.get(n_.objgen)
    ks = kids(o)

    def elem_at(el):
        return next((j for j, k in enumerate(ks) if is_elem(k) and same(k, el)), None)

    def slot(m):
        return elem_at(wrapped[m]) if m in wrapped else mc_entry_index(o, pno, m, sk)

    idx = (
        [slot(segkeys[0][0])]
        + ([elem_at(e)] if e is not None else [])
        + ([slot(segkeys[1][0])] if len(segkeys) > 1 else [])
    )
    if None in idx or any(b_ <= a_ for a_, b_ in zip(idx, idx[1:])):
        return left('not_next')
    blank = []
    info = _page_forms(pno) if fx is not None else None
    for i0, i1 in zip(idx, idx[1:]):
        for k in ks[i0 + 1 : i1]:
            kk = kid_key(o, k, pno)
            if kk is None or kk[0] != sk or mc_text(pno, kk[1]).strip():
                return left('not_next')
            if info is not None and (kk[1] in info['page_mcids'] or info['sources'][kk[1]] != 1):
                return left('not_next')
            blank.append(kk[1])
            _STREAM[(pno, kk[1])] = fx
    plan, letters, cover = [], {}, {id(c) for c in cs}
    for i, (m, _s) in enumerate(segkeys):
        rc = run_chars(pno, m)
        at = [j for j, c in enumerate(rc) if id(c) in cover]
        if not at or at != list(range(at[0], at[-1] + 1)):
            return left('halves_runs')
        a_, b_ = at[0], at[-1]
        before, after = ''.join(c['text'] for c in rc[:a_]), ''.join(c['text'] for c in rc[b_ + 1 :])
        if len(segkeys) > 1 and ((i > 0 and before.strip()) or (i < len(segkeys) - 1 and after.strip())):
            return left('text_between')
        whole = (
            not before.strip() and not after.strip()
        )  # spoken text: the piece is its whole run only when nothing but space is outside it
        plan.append((m, a_, b_, whole))
        letters[m] = _hy_letters(pno, m, a_, b_)
    # the language step's places over the word (10 §2): none, exactly over it (A), wider (B), or over part of it (left)
    lang, case, wider, withdrawn = None, None, None, []
    over = []
    if wrapped:
        lang, case = str(next(iter(wrapped.values())).Lang), 'A'
        plan = [(m, a_, b_, True) if m in wrapped else (m, a_, b_, w_) for m, a_, b_, w_ in plan]
    for m in [p_[0] for p_ in plan]:
        for p_ in _LANG_SPLITS.get((pno, m), []):
            if 'phrase' in p_ or p_.get('withdrawn_by') is not None or p_.get('spoken_refused'):
                continue
            got = _hy_letters(pno, m, p_['first'], p_['last'])
            if got & letters[m]:
                over.append(('part', p_, {m: got}))
    for ph in _LANG_PHRASES:
        if ph['page'] != pno or ph.get('withdrawn_by') is not None or ph.get('spoken_refused'):
            continue
        got = {}
        for m, a_, b_, w_ in ph['segs']:
            rc = run_chars(pno, m)
            got[m] = _hy_letters(pno, m, 0, len(rc) - 1) if w_ else _hy_letters(pno, m, a_, b_)
        if any(got.get(m, set()) & letters[m] for m in letters):
            over.append(('phrase', ph, got))
    if over and wrapped:
        return left('language_part_of_word')
    if over:
        pair_letters = {(m, j) for m, js in letters.items() for j in js}
        item_letters = [{(m, j) for m, js in g.items() for j in js} for _k, _x, g in over]
        langs = {x['lang'] for _k, x, _g in over}
        union = set().union(*item_letters)
        kinds = [k for k, _x, _g in over]
        if (
            len(langs) == 1
            and all(il <= pair_letters for il in item_letters)
            and union >= pair_letters
            and (all(k == 'part' for k in kinds) or kinds == ['phrase'])
        ):
            case, lang = 'A', next(iter(langs))
        elif (
            kinds == ['phrase']
            and item_letters[0] > pair_letters
            and not over[0][1].get('children')
            and e is None
            and same(over[0][1]['owner'], o)
        ):
            ph = over[0][1]
            segm = {m_: (a_, b_, w_) for m_, a_, b_, w_ in ph['segs']}
            ok_ = True
            for m, a_, b_, _w in plan:
                if m not in segm:
                    ok_ = False
                    break
                pa, pb, pw = segm[m]
                if not pw and not (pa <= a_ and pb >= b_):
                    ok_ = False
                    break
            if not ok_:
                return left('language_part_of_word')
            case, lang, wider = 'B', None, ph
        else:
            return left('language_part_of_word')
    gid = ('h', hid)
    ph_ = {
        'gid': gid,
        'page': pno,
        'owner': o,
        'segs': plan,
        'blank': blank,
        'lang': lang,
        'form': fields['form'],
        'text': fields['text'],
        'stream': sk,
        'fx': fx,
        'place': None,
        'children': children,
        'hyphen': hid,
        'spoken': fields['spoken'],
        'case': case,
        'in_phrase': wider['gid'] if wider is not None else None,
        'wrapped': bool(wrapped),
    }
    if kind != 'pair':
        ph_['kind'] = kind
    if case == 'A' and wrapped and not again:
        tally['case_a'] += 1
    elif case == 'A':  # the pair Span carries the language: the places over the word step back while it is on
        ph_['lang_places'] = [
            x if k_ == 'part' else (x.get('place') or {}) for k_, x, _g in over
        ]  # review 27 B: the word form's places it stands for
        for k_, x, _g in over:
            x['withdrawn_by'] = hid
            withdrawn.append(x)
            if k_ == 'phrase':
                for m_, _a, _b, _w in x['segs']:
                    for p_ in _LANG_SPLITS.get((pno, m_), []):
                        if p_.get('phrase') == x['gid']:
                            p_['withdrawn_by'] = hid
        if not again:
            tally['case_a'] += 1
    for m, a_, b_, whole in plan:
        if whole:
            continue
        if case == 'B':  # review 03 M2: the phrase's part is cut at the pair's boundaries
            for p_ in list(_LANG_SPLITS.get((pno, m), [])):
                if p_.get('phrase') != wider['gid'] or p_.get('cut_for') is not None or p_.get('cut_by') is not None:
                    continue
                p_['cut_for'] = hid
                if p_['first'] < a_:
                    _LANG_SPLITS[(pno, m)].append(
                        dict(
                            p_,
                            last=a_ - 1,
                            cut_for=None,
                            cut_by=hid,
                            text=''.join(c['text'] for c in run_chars(pno, m)[p_['first'] : a_]),
                        )
                    )
                if p_['last'] > b_:
                    _LANG_SPLITS[(pno, m)].append(
                        dict(
                            p_,
                            first=b_ + 1,
                            cut_for=None,
                            cut_by=hid,
                            text=''.join(c['text'] for c in run_chars(pno, m)[b_ + 1 : p_['last'] + 1]),
                        )
                    )
        _LANG_SPLITS[(pno, m)].append(
            {
                'page': pno,
                'mcid': m,
                'first': a_,
                'last': b_,
                'lang': lang,
                'phrase': gid,
                'hyphen': hid,
                'text': ''.join(c['text'] for c in run_chars(pno, m)[a_ : b_ + 1]),
                **(part_extra or {}),
            }
        )
    if case == 'B':
        wider.setdefault('pairs', []).append(hid)
        if not again:
            tally['case_b'] += 1
    _HY_PHRASES.append(ph_)
    _HY_BY[hid] = ph_
    HY_ON[hid] = True
    if not again:
        tally['planned'] += 1  # review 05 L6: a pair planned again in the second pass is counted once
    return ph_


def op_hyphens(spec):
    """Plans every line-end pair the finder (lib/hyphens) decides to join. Runs on every book (ALWAYS); writes nothing."""
    if not HY_STEP or spec is False:
        HYR['off'] = True
        return
    with kids_kept():
        _op_hyphens()


def _op_hyphens():
    import time

    t0 = time.time()
    reindex()
    ws_ = {}
    texts = []
    for pno in range(1, len(pages) + 1):
        ch = PL.pages[pno - 1].chars
        ws_[pno] = hyphens.words(ch)
        texts += [''.join(c['text'] for c in w) for w in ws_[pno]]
    whole, inner = hyphens.spellings(texts)
    cited = sum(map(affixes.cited, ws_.values()), collections.Counter())
    for pno, ws in ws_.items():
        pg = PL.pages[pno - 1]
        for r in hyphens.page_pairs(pg.chars, ws, pg.images, whole, inner):
            HYR['line_end'] += 1
            if r['why'] == 'ok' and affixes.keeps(r['a'], r['b'], cited):
                r['why'] = 'keep'  # 321r: "ma-" | "in the infinitive", an affix the book cites
            if r['why'] != 'ok':
                hy_left(pno, r['why'], r)
                continue
            plan_pair(pno, r)
    HYR['plan_seconds'] = round(time.time() - t0, 2)


# ------------------------------------------------------------------ #180 phase 2: each narrowed item's groups, planned
SP_LANG_WHY = 'inside a word given its spoken text'  # Q4 (Patrick): a language place over part of a corrected word
WROTE = {}  # objgen of a Span the late pass wrote -> (kind, [its records], stream): what a late fallback takes back


def _sp_under(o, el):
    """Whether element o is el or under it, by the tree's own /P (the late pass writes split Spans with no parent_of entry)."""
    n = o
    for _ in range(300):
        if n is None or not is_elem(n):
            return False
        if same(n, el):
            return True
        n = parent_of.get(n.objgen) or n.get('/P')
    return False


def undo_whole_tag(pno, m, why):
    """tag_run's whole-run tag on run (pno, m) taken back and listed as refused (as take_back does for one run)."""
    if (pno, m) not in _LANG_UNDO:
        return
    kind, o, x, f = _LANG_UNDO.pop((pno, m))
    if kind == 'lang':
        if x is None:
            del o['/Lang']
        else:
            o.Lang = pikepdf.String(x)
    else:
        old, sp = x
        par = parent_of.get(sp.objgen) or o
        ks = kids(par)
        i = next((j for j, k in enumerate(ks) if is_elem(k) and same(k, sp)), None)
        sk_ = kids(sp)
        only = len(sk_) == 1 and (
            (isinstance(sk_[0], int) and sk_[0] == m) or (is_mcr(sk_[0]) and sk_[0].get('/MCID') == m)
        )
        if i is None or not only:
            if '/Lang' in sp:
                del sp['/Lang']
        else:
            ks[i] = old
            set_kids(par, ks)
            pt_set(pno, m, par, f)
            index_set(pno, m, par, f)
            parent_of.pop(sp.objgen, None)
            eff_pg.pop(sp.objgen, None)
    for sp_ in [r for r in LANG['spans'] if r.get('whole') and r['page'] == pno and r['mcid'] == m]:
        LANG['spans'].remove(sp_)
        LANG['whole'] -= 1
        unok(whole_tag_line(kind, sp_['lang']))
        lang_refuse(pno, m, why, sp_)
        for x in (
            [x for x in LANG.get('local_rule_places') or [] if x['page'] == pno and x['mcid'] == m]
            if sp_.get('source') == 'rule'
            else []
        ):
            LANG['local_rule_places'].remove(
                x
            )  # review 04 M3: the fixed rule's run taken back: its word forms' places too (as take_back)
            lang_refuse(
                pno,
                m,
                why,
                {
                    'text': x.get('text'),
                    'lang': x.get('form_lang'),
                    'key': x.get('key'),
                    'pid': x.get('pid'),
                    **({'piece': x['piece'], 'pieces': x['pieces']} if x.get('pieces') else {}),
                },
            )


def unok(k, n=1):
    """review 04 L2: an applied count taken back with what it counted (a Span unwrapped by a late fallback)."""
    log['applied'][k] -= n
    if log['applied'][k] <= 0:
        del log['applied'][k]


def lang_refuse_rec(r, why):
    """A written language record listed as refused: by each of its places' ids when it stood for several (a case A
    pair, heading group or split word carries 'pids'; review 04 M1), else as it is."""
    if r.get('key') and r.get('pids'):
        for pid in r['pids']:
            lang_refuse(r['page'], r['mcid'], why, {k: v for k, v in r.items() if k != 'pids'} | {'pid': pid})
    else:
        lang_refuse(r['page'], r['mcid'], why, r)


def unwrap_span(og, why):
    """A Span the late pass wrote under an element that fell back to its whole spoken text: its kids put back in its place,
    its records taken out and listed as refused (review 02 H2: the records count exactly what was tagged)."""
    kind, recs, f = WROTE.pop(og)
    sp = pdf.get_object(og)
    par = parent_of.get(og) or sp.get('/P')
    if par is None or not is_elem(par):
        return
    pno = eff_pg.get(og) or (pidx[sp.Pg.objgen] if '/Pg' in sp else None)
    ks = kids(par)
    i = next((j for j, k in enumerate(ks) if is_elem(k) and same(k, sp)), None)
    if i is None:
        return
    sk_ = kids(sp)
    ks[i : i + 1] = sk_
    set_kids(par, ks)
    for k in sk_:
        if isinstance(k, int):
            pt_set(pno, k, par, None)
            index_set(pno, k, par, None)
        elif is_mcr(k):
            p_ = pidx[k.Pg.objgen] if '/Pg' in k and k.Pg.objgen in pidx else pno
            ff = k.Stm if isinstance(k.get('/Stm'), pikepdf.Stream) else None
            pt_set(p_, int(k.MCID), par, ff)
            index_set(p_, int(k.MCID), par, ff)
        elif is_elem(k):
            tree_set(k, '/P', par)
            parent_of[k.objgen] = par
    parent_of.pop(og, None)
    eff_pg.pop(og, None)
    PAIR_SPANS.discard(og)
    for r in recs:
        if r in LANG['spans']:
            LANG['spans'].remove(r)
            if r.get('hyphen'):
                LANG['hyphen_spans'] = LANG.get('hyphen_spans', 0) - 1  # case A: counted with its Span below
            elif r.get('segments'):
                LANG['phrases'] = LANG.get('phrases', 0) - 1
                unok(f'language: {r["lang"]} Span (a place across {r["segments"]} runs)')
            else:
                LANG['split'] -= 1
                unok(f'language: {r["lang"]} Span (part of a run)')
            lang_refuse_rec(r, why)
        if r in HYR['written']:
            HYR['written'].remove(r)
            HYR['joined'] -= 1
            HYR['refused'][why] += 1
            unok('hyphens: word joined across a line end (spoken text)')
        if r in SPOKEN['written']:
            SPOKEN['written'].remove(r)
            unok('spoken text: placed on the corrected words')
        if r in SPLITR['written']:
            SPLITR['written'].remove(r)
            SPLITR['joined'] -= 1
            SPLITR['refused'][why] += 1
            unok('split words: word joined inside a line (spoken text)')


def spoken_whole(og, why, late=False):
    """#180: a narrowed item falls back to today's spoken text on the whole element (review 02 H1), and everything placed
    or planned under that element is taken back or refused with today's reason (H2): language places (whole-run tags,
    split places, phrases), line-end pairs, and the Spans the late pass already wrote. late: after the late pass, where
    every plan was written (taken back here) or refused already (recorded with its own reason), so plans are not swept."""
    P = _SP_PENDING.pop(og, None)
    if P is None:
        return
    el = P['el']
    el['/ActualText'] = pikepdf.String(P['spoken'])
    ok('heading: ActualText')
    P['item'].update(outcome='whole', why=_sp_why(why))
    P['item'].pop('groups', None)
    SPOKEN['whole'][_sp_why(why)] += 1
    for h in P['hids']:
        hy_off(h, why)
    sw = langreq.SPOKEN_WHY
    for ph in (
        [] if late else _HY_PHRASES
    ):  # review 04 M2: pairs and split words under it go first, so the places a case A
        if ph.get('kind') != 'heading' and HY_ON.get(ph['hyphen']) and _sp_under(ph['owner'], el):
            hy_off(ph['hyphen'], sw)  # one withdrew are swept too
    for (pno, m), parts in [] if late else _LANG_SPLITS.items():
        if not _sp_under(elem_of(pno, m), el):
            continue
        for p in parts:
            if 'hyphen' in p or not _on(p) or p.get('spoken_refused'):
                continue
            p['spoken_refused'] = True
            if 'phrase' not in p:
                lang_refuse(pno, m, sw, p)
    for ph in [] if late else _LANG_PHRASES:
        if ph.get('spoken_refused') or not _on(ph) or not _sp_under(ph['owner'], el):
            continue
        ph['spoken_refused'] = True
        pl_ = ph.get('place') or {}
        lang_refuse(
            ph['page'],
            ph['segs'][0][0],
            sw,
            {
                'text': ph['form'],
                'lang': ph['lang'],
                'key': pl_.get('key'),
                'pid': pl_.get('pid'),
                **({'piece': pl_['piece'], 'pieces': pl_['pieces']} if pl_.get('pieces') else {}),
            },
        )
    keep = []
    for p, w in FB['late']:
        if _sp_under(elem_of(p['page'], p['segments'][0][0]), el):
            lang_refuse(
                p['page'],
                p['segments'][0][0],
                sw,
                {'text': p.get('form'), 'lang': p.get('lang'), 'key': p.get('key'), 'pid': p.get('pid')},
            )
        else:
            keep.append((p, w))
    FB['late'][:] = keep
    for og_ in [g for g in WROTE if _sp_under(pdf.get_object(g), el) and g != el.objgen]:
        unwrap_span(og_, sw)
    for pno, m in [k for k in _LANG_UNDO if _sp_under(elem_of(*k), el)]:
        undo_whole_tag(pno, m, sw)


def _sp_lang_letters(pno, ms):
    """{(MCID, index)} of the letters the language step's planned places hold in runs ms (whole runs tag_run tagged
    included), for choosing where a missing space goes (review 02 L2)."""
    out = set()
    for m in ms:
        if (pno, m) in _LANG_UNDO:
            out |= {(m, j) for j in _hy_letters(pno, m, 0, len(run_chars(pno, m)) - 1)}
        for p in _LANG_SPLITS.get((pno, m), []):
            if 'hyphen' in p or not _on(p) or p.get('spoken_refused'):
                continue
            out |= {(m, j) for j in _hy_letters(pno, m, p['first'], p['last'])}
    for ph in _LANG_PHRASES:
        if ph['page'] != pno or not _on(ph) or ph.get('spoken_refused'):
            continue
        for m, a_, b_, w_ in ph['segs']:
            if m in ms and w_:
                out |= {(m, j) for j in _hy_letters(pno, m, 0, len(run_chars(pno, m)) - 1)}
    return out


def op_spoken_words(_spec):
    """#180 phase 2: every narrowed item's groups planned as Spans with their own spoken text (plan_spoken_span), after the
    language step and the line-end pairs. Runs on every book (ALWAYS); writes nothing but the fallbacks."""
    if not _SP_PENDING:
        return
    with kids_kept():
        reindex()
        for og in list(_SP_PENDING):
            try:
                why = plan_heading_spoken(og)
            except Exception as e:
                why = SP_WHY['other']
                log['failed'].append({'op': f'spoken_words {og}', 'error': f'{type(e).__name__}: {e}'[:300]})
            if why:
                spoken_whole(og, why)


def plan_heading_spoken(og):
    """One narrowed item's groups: None when every group is planned, else the reason (the caller falls back)."""
    P = _SP_PENDING[og]
    el, spoken = P['el'], P['spoken']
    if spoken_link_whole(el):
        return SP_WHY['link']  # step 6: links op_links built (planning runs after it)
    runs = desc_runs(el, eff_pg.get(el.objgen))
    if not runs or len({p_ for p_, _s, _m in runs}) != 1:
        return SP_WHY['pages']
    pno = runs[0][0]
    cs = elem_chars(el)
    an = spokenwords.analyse(cs, spoken, lambda pg: PL.pages[pg - 1].chars)
    if an is None:
        return SP_WHY['match']
    ac = an['chars']
    pos = {}
    run_ms = []
    for _p, sk, m in runs:
        if m in run_ms:
            continue
        run_ms.append(m)
        for j, c in enumerate(run_chars(pno, m)):
            pos[id(c)] = (m, j)
    if any(id(c) not in pos for c in ac):
        return SP_WHY['separate']
    tagged = _sp_lang_letters(pno, run_ms)

    def letters(a, b):
        return {pos[id(ac[q])] for q in range(a, b + 1) if re.search(r'[^\W_]', ac[q]['text'])}

    def run_span(m):
        idx = [q for q in range(len(ac)) if pos[id(ac[q])][0] == m]
        return (idx[0], idx[-1])

    # intervals over ac: the differing words' groups, and a carrier for each missing space (policy S, review 02 L2)
    iv = []
    for g in spokenwords.groups_of(an):
        ix = [q for w in g for q in an['words'][w]]
        iv.append([min(ix), max(ix)])
    carried = []
    for p, i in an['missing']:
        mp, mi = pos[id(ac[p])][0], pos[id(ac[i])][0]
        wp, wi = an['words'][an['word'][p]], an['words'][an['word'][i]]
        cands = ([(run_span(mp), 'trail'), (run_span(mi), 'lead')] if mp != mi else []) + [
            ((wp[0], wp[-1]), 'trail'),
            ((wi[0], wi[-1]), 'lead'),
        ]
        pick = next(((ab, side) for ab, side in cands if not (letters(*ab) & tagged)), cands[-2])
        iv.append([pick[0][0], pick[0][1]])
        carried.append((p, i, pick[1]))
    iv.sort()
    merged = []
    for a, b in iv:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])

    def owner_of_run(m):  # a run's element, a whole-run language Span counting as its parent's
        u = _LANG_UNDO.get((pno, m))
        if u is not None and u[0] == 'wrap':
            return parent_of.get(u[2][1].objgen) or elem_of(pno, m)
        return elem_of(pno, m)

    pieces = []  # step 6 (review 04 §5.2 B): a group across an owner boundary (a Link that holds
    for a, b in merged:  #   part of it) is cut there, on a word boundary only, one Span per owner
        lead = any(side == 'lead' and i == a for p, i, side in carried)
        trail = any(side == 'trail' and p == b for p, i, side in carried)
        cuts_, prev = [a], None
        for q in range(a, b + 1):
            if not ac[q]['text'].strip():
                continue
            o_ = owner_of_run(pos[id(ac[q])][0])
            if prev is not None and o_ is not None and prev[1] is not None and not same(o_, prev[1]):
                pq = prev[0]
                if an['word'][pq] == an['word'][q] and not any(not ac[x]['text'].strip() for x in range(pq + 1, q)):
                    return SP_WHY['link'] if any(mapped(S(x)) == 'Link' for x in (o_, prev[1])) else SP_WHY['separate']
                cuts_.append(q)
            prev = (q, o_)
        bounds = list(zip(cuts_, [c - 1 for c in cuts_[1:]] + [b]))
        for n_, (pa, pb) in enumerate(bounds):
            la = lead if n_ == 0 else False
            tb = trail if n_ == len(bounds) - 1 else False
            if n_ < len(bounds) - 1:  # an inner boundary: the space the spoken text has there goes on the first piece
                lastq = max(q for q in range(pa, pb + 1) if ac[q]['text'].strip() and q in an['span'])
                nxtq = min(
                    q
                    for q in range(bounds[n_ + 1][0], bounds[n_ + 1][1] + 1)
                    if ac[q]['text'].strip() and q in an['span']
                )
                tb = tb or (
                    spoken[an['span'][lastq][1] : an['span'][nxtq][0]].strip() == ''
                    and an['span'][lastq][1] < an['span'][nxtq][0]
                )
            pieces.append((pa, pb, la, tb))
    groups = []
    for a, b, lead, trail in pieces:
        sp_trail = trail  # Policy S's direction, before whole-run edge whitespace is preserved
        cover_ = {id(ac[q]) for q in range(a, b + 1)}
        m0 = pos[id(ac[a])][0]
        rc0 = run_chars(pno, m0)
        at0 = [j for j, c in enumerate(rc0) if id(c) in cover_]
        if (
            at0
            and not ''.join(c['text'] for c in rc0[: at0[0]]).strip()
            and not ''.join(c['text'] for c in rc0[at0[-1] + 1 :]).strip()
        ):
            lead = lead or at0[0] > 0  # plan_spoken_span wraps the whole run: keep its leading space in the spoken text
        m1 = pos[id(ac[b])][0]
        rc1 = run_chars(pno, m1)
        at1 = [j for j, c in enumerate(rc1) if id(c) in cover_]
        if (
            at1
            and not ''.join(c['text'] for c in rc1[: at1[0]]).strip()
            and not ''.join(c['text'] for c in rc1[at1[-1] + 1 :]).strip()
        ):
            trail = trail or at1[-1] + 1 < len(
                rc1
            )  # likewise a trailing space outside [a, b] in the same run (performing, teika PDF 8)
        lead = lead or not ac[a]['text'].strip()  # white space the Span covers at its edge is spoken as one space
        trail = trail or not ac[b]['text'].strip()
        idx = [q for q in range(a, b + 1) if ac[q]['text'].strip()]
        if not idx:
            continue
        gsp = spokenwords.slice_of(an, spoken, idx, lead, trail)
        gcs = [ac[q] for q in idx]
        if not gcs or not hyphens.spoken_matches_print(gsp, gcs):
            return SP_WHY['match']
        only_space = not any(
            an['word'][q] in an['differ'] for q in range(a, b + 1) if an['word'][q] is not None
        )  # review 04 L4
        groups.append((a, b, gsp, ('after' if sp_trail else 'before') if only_space else None))
    hids = []
    sp_kind = {}
    for a, b, gsp, space in groups:
        gall = ac[a : b + 1]
        keys = []
        for c in gall:
            k = (c['mcid'], c.get('mcs'))
            if not keys or keys[-1] != k:
                keys.append(k)
        if len(set(keys)) != len(keys):
            return SP_WHY['separate']
        own_, fs_ = {}, {}
        for m, _s in keys:
            o_, f_, why = run_at(pno, m, len(run_chars(pno, m)))
            if o_ is None or why:
                return SP_WHY['separate']
            own_[m], fs_[m] = o_, f_
        if len({stream_key(f_) for f_ in fs_.values()}) != 1:
            return SP_WHY['separate']
        fx = fs_[keys[0][0]]
        sk = stream_key(fx)
        if any(m in _hy_invisible(pno, fx) for m, _s in keys):
            return SP_WHY['separate']
        gl = letters(a, b)
        # Q4 (Patrick): a whole-run tag that the group covers only in part is taken back; whole runs it covers ride along
        wrapped = {}
        for m, _s in keys:
            if (pno, m) not in _LANG_UNDO:
                continue
            kind_, o_, x_, _f = _LANG_UNDO[(pno, m)]
            sp_ = x_[1] if kind_ == 'wrap' else o_
            rl = {(m, j) for j in _hy_letters(pno, m, 0, len(run_chars(pno, m)) - 1)}
            if rl <= gl and same(sp_, own_[m]) and '/Lang' in sp_:
                wrapped[m] = sp_
            else:
                undo_whole_tag(pno, m, SP_LANG_WHY)
                SPOKEN['language_refused'] += 1
        if wrapped and (len(wrapped) != len(keys) or len({str(x.Lang) for x in wrapped.values()}) != 1):
            for m in list(wrapped):
                undo_whole_tag(pno, m, SP_LANG_WHY)
                SPOKEN['language_refused'] += 1
            wrapped = {}
        o = parent_of.get(wrapped[keys[0][0]].objgen) if keys[0][0] in wrapped else own_[keys[0][0]]
        if o is None or any(
            not same(parent_of.get(wrapped[m].objgen) if m in wrapped else own_[m], o) for m, _s in keys
        ):
            return SP_WHY['separate']
        # Q4: language places over the group that are neither exactly its letters (case A) nor one phrase around it (case B)
        over = []
        for m, _s in keys:
            for p in _LANG_SPLITS.get((pno, m), []):
                if 'phrase' in p or 'hyphen' in p or not _on(p) or p.get('spoken_refused'):
                    continue
                got = {(m, j) for j in _hy_letters(pno, m, p['first'], p['last'])}
                if got & gl:
                    over.append(('part', p, got, m))
        for ph in _LANG_PHRASES:
            if ph['page'] != pno or not _on(ph) or ph.get('spoken_refused'):
                continue
            got = set()
            for m, a_, b_, w_ in ph['segs']:
                got |= {
                    (m, j)
                    for j in (_hy_letters(pno, m, 0, len(run_chars(pno, m)) - 1) if w_ else _hy_letters(pno, m, a_, b_))
                }
            if got & gl:
                over.append(('phrase', ph, got, None))
        if over:
            langs = {x['lang'] for _k, x, _g, _m in over}
            union = set().union(*[g_ for _k, _x, g_, _m in over])
            case_a = (
                len(langs) == 1
                and all(g_ <= gl for _k, _x, g_, _m in over)
                and union >= gl
                and (all(k == 'part' for k, *_ in over) or [k for k, *_ in over] == ['phrase'])
            )
            case_b = (
                [k for k, *_ in over] == ['phrase']
                and over[0][2] > gl
                and same(over[0][1]['owner'], o)
                and not over[0][1].get('children')
            )
            if not (case_a or case_b) or wrapped:
                for k, x, _g, m in over:
                    x['spoken_refused'] = True
                    SPOKEN['language_refused'] += 1
                    if k == 'part':
                        lang_refuse(pno, m, SP_LANG_WHY, x)
                    else:
                        pl_ = x.get('place') or {}
                        lang_refuse(
                            pno,
                            x['segs'][0][0],
                            SP_LANG_WHY,
                            {'text': x['form'], 'lang': x['lang'], 'key': pl_.get('key'), 'pid': pl_.get('pid')},
                        )
        # Q5 (Patrick): a line-end pair over these letters gives way: the work order's spelling wins
        for ph in _HY_PHRASES:  # step 6: split words too, since op_split_words now runs before this planning
            if ph.get('kind') == 'heading' or ph['page'] != pno or not HY_ON.get(ph['hyphen']):
                continue
            pl = {(m, j) for m, a_, b_, w_ in ph['segs'] for j in _hy_letters(pno, m, a_, b_)}
            if pl & gl:
                hy_off(ph['hyphen'], "a heading's spoken text covers the word")
        hid = len(HY_CAND)
        HY_CAND[hid] = ('heading', pno)
        fail = []
        printed = ''.join(c['text'] for c in gall)
        shown = GT([c for c in gall]).strip() or printed.strip()  # review 04 L5: quoted as the gap text reads it
        r_ = plan_spoken_span(
            pno,
            hid,
            o,
            keys,
            gall,
            fx,
            sk,
            wrapped,
            {sp_.objgen: [m] for m, sp_ in wrapped.items()},
            None,
            lambda why, detail=None: fail.append(why),
            False,
            SPOKEN,
            {'form': shown, 'text': printed, 'spoken': gsp},
            kind='heading',
            part_extra={'cross': True},
        )
        if r_ is None:
            P['hids'] = hids
            P['item']['detail'] = fail[0] if fail else None
            return {'link': SP_WHY['link'], 'spoken_owner': SP_WHY['picture']}.get(
                fail[0] if fail else '', SP_WHY['separate']
            )
        r_['element'] = og
        hids.append(hid)
        sp_kind[hid] = space
    P['hids'] = hids
    P['item']['groups'] = [
        {
            'printed': _HY_BY[h]['form'],
            'spoken': _HY_BY[h]['spoken'],
            **({'space': sp_kind[h]} if sp_kind.get(h) else {}),
        }
        for h in hids
    ]
    SPOKEN['groups'] += len(hids)
    return None


# ------------------------------------------------------------------ #177: words split by a marked space inside a line
# #177 (Executor: join words split by a space inside a line for screen readers; sponsor checklist 3.3–3.5): a publisher
# draws a space glyph inside a word ("Japa nese") and marks it with silent spoken text (a span with spoken text U+00AD,
# no MCID), often each piece and the space in a text object of its own. NVDA was heard reading such words in pieces. Each
# such word gets one Span over its pieces with the joined word as its spoken text ("Japanese"), which differs from print
# only in spacing (sponsor rule 1), so no person's approval is needed; so does a compound drawn with a marked space after
# its hyphen ("thirty- one" read as "thirty-one", SW_HYPHENS). The J way of the probe (handoff/176 02, §4),
# planned with plan_spoken_span (crossing cuts, one per text object) and written in the late pass like a line-end pair.
# A word that can't be joined is left as printed and counted by reason. APPLY_SPLITWORDS=off turns the step off (the
# final NVDA listen's control file). That listen (2026-12-05, NVDA's Speech Viewer, teika PDF 11) heard the publisher's
# marking whole on some words and in pieces on others in one paragraph ("predecessor" whole, "Lit er a ture." in
# pieces), so the step is needed; the word in pieces was one the finder had glued to the next line (see _sw_words).
# A second listen to the fixed output heard it, and the run-edge space case (plan_split_word), read whole.
SW_STEP = os.environ.get('APPLY_SPLITWORDS', '') != 'off'
SPLITR = log['split_words'] = {
    'found': 0,
    'found_compounds': 0,
    'marks': collections.Counter(),
    'planned': 0,
    'joined': 0,
    'case_a': 0,
    'case_b': 0,
    'left': collections.Counter(),
    'refused': collections.Counter(),
    'written': [],
    'left_examples': [],
}


def sw_left(pno, why, word=''):
    SPLITR['left'][why] += 1
    if len(SPLITR['left_examples']) < 200:
        SPLITR['left_examples'].append({'page': pno, 'why': why, 'word': word})
    return None


def _sw_glyphs(ins, res):
    """[(soft span number or None, MCID or None)] per character code drawn in these instructions, in content order (a
    soft span: marked content with spoken text U+00AD and no MCID, the publisher's silent space)."""
    out, stack, font, nsoft = [], [], None, 0
    fonts = (res or {}).get('/Font') or {}
    for x in ins:
        op = str(x.operator)
        if op in ('BDC', 'BMC'):
            p = tagfix.bdc_props(x.operands, res) if op == 'BDC' else None
            soft = isinstance(p, pikepdf.Dictionary) and '/MCID' not in p and str(p.get('/ActualText', '')) == '\xad'
            if soft:
                nsoft += 1
            stack.append(
                (nsoft if soft else None, int(p.MCID) if isinstance(p, pikepdf.Dictionary) and '/MCID' in p else None)
            )
        elif op == 'EMC':
            if stack:
                stack.pop()
        elif op == 'Tf':
            font = fonts.get(x.operands[0])
        elif op in ('Tj', 'TJ', "'", '"'):
            try:
                nb = mcsplit.code_bytes(font)
            except mcsplit.Refuse:
                nb = 1  # a font the splitter refuses: the count then won't line up, and the stream is left
            ss = [x.operands[-1]] if op != 'TJ' else [a for a in x.operands[0] if isinstance(a, pikepdf.String)]
            soft = next((s for s, _m in reversed(stack) if s is not None), None)
            m = next((m for _s, m in reversed(stack) if m is not None), None)
            for s in ss:
                out += [(soft, m)] * (len(bytes(s)) // (nb or 1))
    return out


SW_GAP_EM = 0.15  # review 04 M4: wider than this, the letters either side of a marked space are two words


def sw_same_line(c1, c2):
    """Two characters on one line: their tops less than half the type size apart."""
    size = max(float(c1.get('size') or 0), float(c2.get('size') or 0), 1.0)
    return abs(float(c2['top']) - float(c1['top'])) < 0.5 * size


def sw_close(c1, c2):
    """The letters either side of a marked space sit on one line (their tops less than half the type size apart) with a gap
    under SW_GAP_EM of it: one word the publisher split, not two words (a line change, a table cell, a real space)."""
    size = max(float(c1.get('size') or 0), float(c2.get('size') or 0), 1.0)
    return sw_same_line(c1, c2) and float(c2['x0']) - float(c1['x1']) < SW_GAP_EM * size


# #177, the probe of 2026-12-03 (teika, migrant): about one marked space in seven follows a hyphen inside a line, in a
# compound the publisher drew with a space after its hyphen ("thirty- one", "Go- Toba", "boom- and- bust", "200- mile").
# It is joined like a split word, its hyphen kept ("thirty-one"): only the spacing differs from print (sponsor rule 1).
# A hyphen with a space before it ("study - finds") is a separator, and one at a line end is the line-end step's (#176).
SW_HYPHENS = '-‐‑'
SW_LETTER = re.compile(r'[^\W\d_]')  # a letter
SW_ALNUM = re.compile(r'[^\W_]')  # a letter or a digit
# The publisher's marked spaces, by what sits either side (the checklist's count of each pattern, 3.3–3.5). The first two
# are joined; the rest sit between words or over printed text and need no change.
SW_MARKS = (
    'inside_word',
    'after_hyphen',
    'beside_space',
    'after_line_end_hyphen',
    'apart',
    'after_punctuation',
    'over_text',
    'edge',
    'other',
    'empty',
    'unread',
)


def sw_mark(cs, ks):
    """The pattern of one marked space (the indexes ks of its characters in cs), one of SW_MARKS."""
    if ''.join(cs[k]['text'] for k in ks).strip():
        return 'over_text'
    a, z = ks[0] - 1, ks[-1] + 1
    if a < 0 or z >= len(cs):
        return 'edge'
    prev, nxt = cs[a]['text'][-1:], cs[z]['text'][:1]
    if not prev.strip() or not nxt.strip():
        return 'beside_space'
    if SW_LETTER.match(prev) and SW_LETTER.match(nxt):
        return 'inside_word' if sw_close(cs[a], cs[z]) else 'apart'
    if prev in SW_HYPHENS and a > 0 and SW_ALNUM.match(cs[a - 1]['text'][-1:] or '') and SW_ALNUM.match(nxt):
        if sw_close(cs[a], cs[z]):
            return 'after_hyphen'
        return 'apart' if sw_same_line(cs[a], cs[z]) else 'after_line_end_hyphen'
    return 'other' if SW_ALNUM.match(prev) and SW_ALNUM.match(nxt) else 'after_punctuation'  # other: a digit beside it


def _sw_words(cs, gm):
    """The words to join in one stream: [[character indexes]] of each stretch between real white space that holds a
    marked space with a letter on each side (the probe's "inside a word" class) or after a compound's hyphen; the indexes
    of those spaces; the indexes of the ones after a hyphen; and a Counter of every marked space by pattern (SW_MARKS)."""
    groups = collections.OrderedDict()
    for k, (soft, _m) in enumerate(gm):
        if soft is not None:
            groups.setdefault(soft, []).append(k)
    inside, hyph, marks = set(), set(), collections.Counter()
    for ks in groups.values():
        mark = sw_mark(cs, ks)
        marks[mark] += 1
        if mark in ('inside_word', 'after_hyphen'):
            inside |= set(ks)
        if mark == 'after_hyphen':
            hyph |= set(ks)
    out, k = [], 0
    while k < len(cs):
        if not cs[k]['text'].strip() and k not in inside:
            k += 1
            continue
        j, has = k, False
        # A word stops at a line change too: a paragraph's last word and the next line's first often have no space
        # character between them ("Lit er a ture.At", teika PDF 11, heard in pieces in the final listen; inside one tag
        # the joined word took in the next line's word). A marked space at a line change is never inside a word (sw_mark).
        while j < len(cs) and (cs[j]['text'].strip() or j in inside) and (j == k or sw_same_line(cs[j - 1], cs[j])):
            has |= j in inside
            j += 1
        if has:
            out.append(list(range(k, j)))
        k = j
    return out, inside, hyph, marks


def op_split_words(spec):
    """#177: finds and plans every word split by a marked space inside a line (page content, and forms the page draws
    once). Runs on every book (ALWAYS) before links and heading spoken text (op_spoken_words runs after op_links);
    writes nothing."""
    if not SW_STEP or spec is False:
        SPLITR['off'] = True
        return
    import time

    t0 = time.time()
    with kids_kept():
        reindex()
        for pno in range(1, len(pages) + 1):
            try:
                _sw_page(pno)
            except Exception as e:
                log['failed'].append({'op': f'split_words page {pno}', 'error': f'{type(e).__name__}: {e}'[:300]})
    SPLITR['plan_seconds'] = round(time.time() - t0, 2)


def _sw_page(pno):
    if pno not in _CONTENT:
        try:
            _CONTENT[pno] = _parsed(pages[pno - 1])
        except Exception:
            _CONTENT[pno] = None
    if _CONTENT[pno] is None:
        return
    res = _inherited(pages[pno - 1], '/Resources') or {}
    streams = [(None, _CONTENT[pno], res, None)]
    info = _page_forms(pno)
    for og, d in (info.get('direct') or {}).items():
        f = d['form']
        fi = _form_ins(f)
        if fi is None:
            continue
        streams.append((og[0], list(fi), f.get('/Resources') or res, d['uses']))
    pchars = PL.pages[pno - 1].chars
    taken = {
        (m, j)
        for ph in _HY_PHRASES
        if ph['page'] == pno and HY_ON.get(ph['hyphen']) and ph.get('kind') != 'heading'
        for m, a_, b_, _w in ph['segs']
        for j in range(a_, b_ + 1)
    }
    for mk, ins, sres, uses in streams:
        nsoft = sum(
            1
            for x in ins
            if str(x.operator) == 'BDC'
            and x.operands
            and isinstance(tagfix.bdc_props(x.operands, sres), pikepdf.Dictionary)
            and '/MCID' not in tagfix.bdc_props(x.operands, sres)
            and str(tagfix.bdc_props(x.operands, sres).get('/ActualText', '')) == '\xad'
        )
        if not nsoft:
            continue
        gm = _sw_glyphs(ins, sres)
        cs = [c for c in pchars if c.get('mcs') == mk]
        if len(gm) != len(cs):  # nothing to count reliably: the stream is left as it is
            SPLITR['marks']['unread'] += nsoft
            sw_left(pno, 'glyphs')
            continue
        words, inside, hyph, marks = _sw_words(cs, gm)
        marks['empty'] += nsoft - sum(marks.values())  # a marked span that draws no character
        SPLITR['marks'].update(marks)
        if uses is not None and uses != 1:
            for w in words:
                SPLITR['found'] += 1
                sw_left(pno, 'form_twice', ''.join(cs[k]['text'] for k in w))
            continue
        for w in words:
            SPLITR['found'] += 1
            if any(k in hyph for k in w):
                SPLITR['found_compounds'] += 1
            plan_split_word(pno, [cs[k] for k in w], {id(cs[k]) for k in w if k in inside}, taken)


def plan_split_word(pno, wcs, spaces, taken):
    """One word (its characters, marked spaces included) to a planned Span with the joined word as spoken text, or left."""
    printed = ''.join(c['text'] for c in wcs)
    spoken = ''.join(c['text'] for c in wcs if id(c) not in spaces)

    def left(why, detail=None):
        return sw_left(pno, why, printed)

    if any(c.get('mcid') is None for c in wcs):
        return left('untagged')
    if any(c.get('upright') is False for c in wcs):
        return left('rotated')
    if pno in rewritten_pages():
        return left('ocr_rewritten')
    if not hyphens.spoken_matches_print(spoken, [c for c in wcs if c['text'].strip()]):
        return left('rule1')
    keys = []
    for c in wcs:
        k = (c['mcid'], c.get('mcs'))
        if not keys or keys[-1] != k:
            keys.append(k)
    if len(set(keys)) != len(keys):
        return left('runs')
    pos = {}
    for m, _s in keys:
        for j, c in enumerate(run_chars(pno, m)):
            pos[id(c)] = (m, j)
    if any(id(c) not in pos for c in wcs):
        return left('runs')
    if any(pos[id(c)] in taken for c in wcs):
        return left('pair')
    hl = {
        (m, j)
        for ph in _HY_PHRASES
        if ph.get('kind') == 'heading' and ph['page'] == pno and HY_ON.get(ph['hyphen'])
        for m, a_, b_, _w in ph['segs']
        for j in range(a_, b_ + 1)
    }
    if any(pos[id(c)] in hl for c in wcs):
        return left('heading')
    own_, fs_ = {}, {}
    for m, _s in keys:
        o_, f_, why = run_at(pno, m, len(run_chars(pno, m)))
        if o_ is None or why:
            return left('not_placeable')
        own_[m], fs_[m] = o_, f_
    if len({stream_key(f_) for f_ in fs_.values()}) != 1:
        return left('streams')
    fx = fs_[keys[0][0]]
    sk = stream_key(fx)
    if any(m in _hy_invisible(pno, fx) for m, _s in keys):
        return left('rule1')
    wrapped = {}
    in_word = {id(c) for c in wcs}
    for m, _s in keys:
        if (pno, m) not in _LANG_UNDO:
            continue
        kind_, o_, x_, _f = _LANG_UNDO[(pno, m)]
        sp_ = x_[1] if kind_ == 'wrap' else o_
        outside = ''.join(c['text'] for c in run_chars(pno, m) if id(c) not in in_word).strip()
        if not same(sp_, own_[m]) or '/Lang' not in sp_ or re.search(r'[^\W_]', outside):
            return left('language_whole_run')
        wrapped[m] = sp_
    if wrapped and (len(wrapped) != len(keys) or len({str(x.Lang) for x in wrapped.values()}) != 1):
        return left('language_part_of_word')
    o = parent_of.get(wrapped[keys[0][0]].objgen) if keys[0][0] in wrapped else own_[keys[0][0]]
    if o is None or any(not same(parent_of.get(wrapped[m].objgen) if m in wrapped else own_[m], o) for m, _s in keys):
        return left('different_elements')

    # plan_spoken_span takes in a whole run when only space lies outside the word in it: that space is kept in the spoken
    # text, or the word runs into its neighbour (teika PDF 11's running head, "x" + " Acknowl edgments" read "xAcknowledgments").
    # The same rule as a heading's spoken text (plan_heading_spoken's lead and trail).
    def edges(m):
        rc = run_chars(pno, m)
        at = [j for j, c in enumerate(rc) if id(c) in in_word]
        bef, aft = ''.join(c['text'] for c in rc[: at[0]]), ''.join(c['text'] for c in rc[at[-1] + 1 :])
        return (bef != '' and not bef.strip() and not aft.strip(), aft != '' and not aft.strip() and not bef.strip())

    lead, trail = edges(keys[0][0])[0], edges(keys[-1][0])[1]
    spoken = (' ' if lead else '') + spoken + (' ' if trail else '')
    hid = len(HY_CAND)
    HY_CAND[hid] = ('split', pno)
    r_ = plan_spoken_span(
        pno,
        hid,
        o,
        keys,
        wcs,
        fx,
        sk,
        wrapped,
        {sp_.objgen: [m] for m, sp_ in wrapped.items()},
        None,
        left,
        False,
        SPLITR,
        {'form': printed, 'text': printed, 'spoken': spoken},
        kind='split',
        part_extra={'cross': True},
    )
    if r_ is not None:
        for c in wcs:
            taken.add(pos[id(c)])
    return r_


def spoken_finish():
    """#180, after the late pass: a narrowed item every group of which was written stays narrowed; any other falls back
    to the whole element's spoken text (review 02 H1: whatever refused a group, a render check or not), taking back the
    Spans already written under it. Then the counts, and each item's outcome on actual_text_checked (review.md, the
    review page)."""
    for og, P in list(_SP_PENDING.items()):
        if P['hids'] and all(h in HY_DONE for h in P['hids']):
            SPOKEN['narrowed'] += 1
            _SP_PENDING.pop(og)
            continue
        why = next((HY_OFF[h] for h in P['hids'] if h in HY_OFF), None) or SP_WHY['other']
        spoken_whole(og, why, late=True)
    SPOKEN['whole'] = dict(SPOKEN['whole'])
    for it in SPOKEN[
        'items'
    ]:  # where verify finds the element: its runs now, and its type (objects are numbered anew on save)
        el = _SP_EL.get(it['obj'])
        if el is None:
            continue
        it['S'] = S(el)
        it['role'] = sp_role(el)  # its role after retypes and role maps (a styled P becomes a heading)
        it['keys'] = [
            [p_, (sk[0] if isinstance(sk, tuple) else sk), m] for p_, sk, m in desc_runs(el, eff_pg.get(el.objgen))
        ]
    by_obj = {x['obj']: x for x in SPOKEN['items']}
    for x in (log.get('actual_text_checked') or {}).get('accepted_different') or []:
        it = by_obj.get(x['obj'])
        if it:
            x.update({k: it[k] for k in ('outcome', 'why', 'groups', 'role') if k in it})
    if not SPOKEN['items']:
        log.pop('spoken_text', None)
    SPLITR['marks'] = {
        k: SPLITR['marks'][k] for k in SW_MARKS if SPLITR['marks'].get(k)
    }  # #177: every marked space, by pattern
    if SPLITR.get('off'):
        log['split_words'] = {'off': True}  # the listen's control file: review.md says the step was off
    elif not SPLITR['found'] and not SPLITR['left']:
        log.pop('split_words', None)  # #177: no marked word in the book


def _on(x):
    """Whether a planned part or phrase takes part in this pass: a pair's own, while the pair is on; a language place a
    case A pair stands in for (withdrawn_by), or a phrase part a case B pair cut (cut_for), while it is off; the cut pieces
    (cut_by) while it is on. #180: a place refused for a heading's spoken text (spoken_refused) never does."""
    if x.get('spoken_refused') or x.get('cut_off'):
        return False  # cut_off (#227): left out while its unit is tried cut by cut
    h = x.get('hyphen')
    if h is not None:
        return bool(HY_ON.get(h))
    for k, want in (('withdrawn_by', False), ('cut_for', False), ('cut_by', True)):
        h = x.get(k)
        if h is not None:
            return bool(HY_ON.get(h)) == want
    return True


def splits_first(ons):
    """#177: of a refused unit's spoken phrases, the split words alone when it holds any (a pair is taken out only if the
    unit still fails without them), else all of them."""
    sp = [ph for ph in ons if ph.get('kind') == 'split']
    return sp or ons


def hy_on(hid):
    """A phrase taken out while its unit was tried, put back (review 04 M5)."""
    HY_ON[hid] = True
    HY_OFF.pop(hid, None)


def hy_off(hid, why):
    if HY_ON.get(hid):
        HY_ON[hid] = False
        HY_OFF[hid] = why


def PHR(gid):
    return _HY_BY[gid[1]] if isinstance(gid, tuple) else _LANG_PHRASES[gid]


def gid_order(g):
    return (1, g[1]) if isinstance(g, tuple) else (0, g)  # main's numeric order for language groups, pairs' after


def unit_order(u):
    return (u[0],) + gid_order(u[1])


def fix_language_parts():
    """The content edits of the language step, in two phases (review 02, M9.1). First, on every page with work: remove the
    /Lang inside the marks of each run tagged whole (H1), and split each run that holds a tagged place (lib/mcsplit.py).
    Then each such page is drawn before and after at verify.py's scale. A page that differs by one pixel is tried again
    unit by unit: the marks edits (which draw nothing) and every unit that leaves the page the same on its own are kept,
    the others are listed as not tagged; if the page still differs, it gets its original content back. Only then is the
    structure written, for what passed: a Span with the language per place, and the run's new pieces in the owner's /K
    and the tag-tree index.
    A unit is a run with splits, or a phrase group (#150, #161, review 02 H3): the runs a place across several runs touches,
    closed over places that share a run. A group is kept or refused whole, at every check (a split refused, the pixel
    retry, a lost tag entry, the planning step): a refused group takes back only its own marks edits (the /Lang in its
    whole runs' and blank runs' marks, review 04 H3b), never tag_run's or remove_existing's, and leaves no Span. Its Span,
    its pieces in the tree and the tag-tree index are written only in the last step, after the group passed (H3a).
    #176: a line-end pair (op_hyphens) is a phrase of its own kind in these groups. Before a group that holds a pair is
    refused at any check, it is tried again with its pairs taken out (review 03 H1): a pair never costs a language tag.
    Then #172's second pass, for the places it retries, and for the pairs that wait for it."""
    with kids_kept():
        reindex()
        for og, P in list(
            _SP_PENDING.items()
        ):  # #180: a narrowed item whose groups' runs moved since planning keeps its whole
            why = spoken_owner_moved(
                P
            )  #   spoken text (step 6: links are planned for, op_spoken_words runs after op_links)
            if why:
                spoken_whole(og, why)
        _fix_language_parts()


def _fix_language_parts():
    _fix_language_pass()
    for ph in _HY_PHRASES:  # this pass's pairs: written, waiting, or refused with their reason
        h = ph['hyphen']
        if ph.get('kind') == 'heading':
            continue  # #180: a heading's group is settled in spoken_finish (written, or the whole element)
        if ph.get('kind') == 'split':  # #177: a word split inside a line, written or left as printed with its reason
            if h not in HY_DONE:
                SPLITR['refused'][HY_OFF.get(h) or 'not written'] += 1
            continue
        if h in HY_DONE or (h in HY_WAIT and not FB['second']):
            continue
        HYR['refused'][HY_OFF.get(h) or 'not written'] += 1
        if len(HYR.setdefault('refused_examples', [])) < 200:
            HYR['refused_examples'].append(
                {'page': ph['page'], 'word': ph['text'], 'why': HY_OFF.get(h) or 'not written'}
            )
    if (
        (FB['late'] or HY_WAIT) and not FB['second'] and FB['ctx'] is not None
    ):  # #172: the late refusals' groups, in one more,
        late, FB['late'], FB['second'] = FB['late'], [], True  # smaller pass, whether or not this pass edited a
        # page (review 05 H1: main lost them unlisted)
        waiting = list(dict.fromkeys(HY_WAIT))
        HY_WAIT.clear()
        _LANG_WHOLE.clear()
        _LANG_DROP.clear()
        _LANG_SPLITS.clear()
        _LANG_PHRASES.clear()
        _HY_PHRASES.clear()
        for p, why in late:
            if not queue_fallback(p, why, 'late check'):
                lang_refuse(
                    p['page'],
                    p['segments'][0][0],
                    why,
                    {'text': p.get('form'), 'lang': p.get('lang'), 'key': p.get('key'), 'pid': p.get('pid')},
                )
        run_fallbacks()
        HYR['waited'] += len(waiting)
        for h in waiting:  # planned again against the second pass's own places (review 03 H1.3)
            pno_, r_ = HY_CAND[h]
            plan_pair(pno_, r_, again=True)
        _fix_language_parts()


def _fix_language_pass():
    """One pass of fix_language_parts (its answer, whether it reached its end, is no longer used: review 05 H1)."""
    import time

    t0 = time.time()
    _FINS.clear()  # each form is parsed again from its current content (review 11 §3): fix_paths may have marked rules in it
    # as artifacts since op_language read it; the cached counts and marks stay right (no MCID or text moved)
    jobs = collections.defaultdict(lambda: {'drop': set(), 'split': {}, 'groups': {}, 'of': {}})
    for pno, m in _LANG_WHOLE + _LANG_DROP:
        jobs[pno]['drop'].add(m)
    for (pno, m), parts in _LANG_SPLITS.items():
        jobs[pno]['split'][m] = sorted(parts, key=lambda p: p['first'])
    by_page = collections.defaultdict(list)
    for ph in _LANG_PHRASES + _HY_PHRASES:
        by_page[ph['page']].append(ph)
    for pno, phs in by_page.items():  # phrase groups: union of phrases that share a run
        job, root = jobs[pno], {}

        def find(x):
            while root[x] != x:
                root[x] = root[root[x]]
                x = root[x]
            return x

        runs_of = {ph['gid']: {m for m, _, _, _ in ph['segs']} | set(ph['blank']) for ph in phs}
        for g in runs_of:
            root[g] = g
        owner_run = {}
        for g, rs in runs_of.items():
            for m in rs:
                if m in owner_run:
                    root[find(g)] = find(owner_run[m])
                else:
                    owner_run[m] = g
        for ph in phs:
            g = find(ph['gid'])
            grp = job['groups'].setdefault(g, {'phrases': [], 'runs': set()})
            grp['phrases'].append(ph)
            grp['runs'] |= runs_of[ph['gid']]
        for g, grp in job['groups'].items():
            for m in grp['runs']:
                job['of'][m] = g
    if not jobs:
        return True
    reindex()
    owned_on = collections.defaultdict(
        set
    )  # page -> its MCIDs in the tag tree, once: owner changes only in the write loop below
    for pg_, mm_ in owner:
        owned_on[pg_].add(mm_)
    fowned_on = collections.defaultdict(set)  # the same for runs drawn inside a form (fowner, #165)
    for pg_, mm_ in fowner:
        fowned_on[pg_].add(mm_)
    whole_at = collections.defaultdict(
        list
    )  # (page, MCID) -> the Spans tag_run wrote over that whole run (none are added below)
    for sp_ in LANG['spans']:
        if sp_.get('whole'):
            whole_at[(sp_['page'], sp_['mcid'])].append(sp_)

    def unit(job, m):
        return ('g', job['of'][m]) if m in job['of'] else ('r', m)

    def units(pno):
        job = jobs[pno]
        return {unit(job, m) for m in job['split']} | {('g', g) for g in job['groups']}

    def on_pairs(pno, u):
        if u[0] != 'g':
            return []
        return [ph for ph in jobs[pno]['groups'][u[1]]['phrases'] if 'hyphen' in ph and HY_ON.get(ph['hyphen'])]

    def pdrop_of(grp):
        """A group's own marks edits, for what takes part now (review 04 H3b; #176 review 03 M2: a pair that carries a
        language (case A), or sits inside one (case B), takes the /Lang out of its whole runs' and its child's marks)."""
        out = set()
        for ph in grp['phrases']:
            if not _on(ph):
                continue
            if 'hyphen' in ph and not ph.get('lang') and ph.get('case') != 'B':
                continue
            out |= {m for m, _, _, whole in ph['segs'] if whole} | set(ph['blank'])
            if 'hyphen' in ph:
                out |= {m for ms_ in (ph.get('children') or {}).values() for m in ms_}
        return out

    def lang_in(pno, act):
        """Whether the page's active work holds any language place (else only pairs: counted in the hyphen record, M2)."""
        job = jobs[pno]
        if job['drop']:
            return True
        for u in act:
            if u[0] == 'r':
                return True
            grp = job['groups'][u[1]]
            if any(('hyphen' not in ph or ph.get('kind')) and _on(ph) for ph in grp['phrases']):
                return True
            if any('phrase' not in p and _on(p) for m in grp['runs'] for p in job['split'].get(m, [])):
                return True
        return False

    def refuse_phrase(pno, ph, why):
        """One language place across runs not placed; True when #172 tries it again as its groups, after this pass."""
        if not FB['second'] and fallback_groups(ph['place']) is not None:
            FB['late'].append((ph['place'], why))
            return True
        pl_ = ph['place'] or {}
        lang_refuse(
            pno,
            ph['segs'][0][0],
            why,
            {
                'text': ph['form'],
                'lang': ph['lang'],
                'key': pl_.get('key'),
                'pid': pl_.get('pid'),
                **({'piece': pl_['piece'], 'pieces': pl_['pieces']} if pl_.get('pieces') else {}),
            },
        )
        LANG['phrases_refused'] = LANG.get('phrases_refused', 0) + 1
        return False

    def refuse_unit(pno, u, why):
        job = jobs[pno]
        if u[0] == 'g':
            grp = job['groups'][u[1]]
            for ph in grp['phrases']:  # its pairs go first: what they stood in for takes part again (H1.2)
                if 'hyphen' in ph:
                    hy_off(ph['hyphen'], why)
            late = False
            for ph in grp['phrases']:
                if 'hyphen' in ph or not _on(ph):
                    continue
                late = refuse_phrase(pno, ph, why) or late
            if (
                late and not FB['second']
            ):  # review 03 H1.3: a pair refused beside a place #172 retries waits for that pass
                for ph in grp['phrases']:
                    if 'hyphen' in ph and not ph.get('kind') and ph['hyphen'] not in HY_DONE:
                        HY_WAIT.append(ph['hyphen'])
            for m in grp['runs']:  # a single-run place split in the same run goes with the group
                for p in job['split'].get(m, []):
                    if 'phrase' not in p and _on(p):
                        lang_refuse(pno, m, why, p)
        else:
            for p in job['split'].get(u[1], []):
                if 'phrase' not in p and _on(p):
                    lang_refuse(pno, u[1], why, p)

    def edit(pno, active=None):
        """(new contents or None, plans, marks edits, {unit: why refused}, {unit: [(mcid, orig_part, why), ...]}) for page pno:
        the marks edits, and the splits and phrase groups of the `active` units (all when None). new: {'page': a content stream
        or None, 'forms': {form objgen: content bytes}}: a run is edited in the stream that draws it (#165), each parsed from its
        original content. `skipped` holds single-run places dropped from a run whose remaining places still split cleanly."""
        page, job = pages[pno - 1], jobs[pno]
        act = units(pno) if active is None else set(active)
        try:
            pins = _parsed(page)
        except Exception:
            return None, [], 0, {u: 'page content not readable' for u in act}, {}
        res = _inherited(page, '/Resources') or {}
        streams, fobj, changed = {None: pins}, {}, set()

        def key_of(m):  # the stream drawing run m; 'unknown' never defaults to the page (review 09)
            if (pno, m) not in _STREAM:
                return 'unknown'
            f = _STREAM[(pno, m)]
            if f is None:
                return None
            if f.objgen not in streams:
                fi = _form_ins(f)
                if fi is None:
                    return 'unknown'
                streams[f.objgen] = list(fi)
                fobj[f.objgen] = f
            return f.objgen

        def sres(k):
            return (
                res if k is None else (fobj[k].get('/Resources') or res)
            )  # the stream's resources (named runs, review 06 §2)

        dropped = 0
        drop = set(job['drop'])
        for g, grp in job['groups'].items():
            if ('g', g) in act:
                drop |= pdrop_of(grp)  # a phrase group's own marks edits, only while it is kept (review 04 H3b)
        by_stream = collections.defaultdict(list)
        for m in sorted(drop):
            k = key_of(m)
            if k == 'unknown':
                LANG['marks_stream_unknown'] = LANG.get('marks_stream_unknown', 0) + 1
                continue
            by_stream[k].append(m)
        for k, ms in by_stream.items():  # one pass per stream (a form's runs number in the thousands)
            streams[k], ch = mcsplit.drop_lang_many(streams[k], ms, res=sres(k))
            dropped += ch
            if ch:
                changed.add(k)
        plans, refused, skipped = [], {}, {}
        todo = {}
        for m, ps in job['split'].items():
            if unit(job, m) not in act:
                continue
            ps = [p for p in ps if _on(p)]
            if ps:
                todo[m] = ps
        if todo:
            # new MCIDs avoid every number on the page (its content, every form it reaches, both indexes), since pdfplumber
            # and verify key characters by (page, MCID), and land past the target stream's index array (review 09, R4)
            used = set(_page_forms(pno)['sources']) | mcsplit.drawn_mcids(pins, res) | owned_on[pno] | fowned_on[pno]
            nxt = [max(used | {-1}) + 1]
            bidx = {}  # review 05 M2: each stream's BDCs indexed once, positions kept up to date
            sstate = {}  # round 21: each stream's scan state kept from one split to the next

            def hint(k, m):  # (split_run checks the hint and scans the stream itself if it is off)
                if k not in bidx:
                    bidx[k] = mcsplit.bdc_index(streams[k], sres(k))
                return bidx[k].get(m)

            def shifted(k, end, d):
                if d and k in bidx:
                    for mm, pos in bidx[k].items():
                        if pos > end:
                            bidx[k][mm] = pos + d

            for m, parts in sorted(todo.items()):
                k = key_of(m)
                if k == 'unknown':
                    refused[unit(job, m)] = "the text's place in the content was not found"
                    continue
                arr = pt_arr(pno) if k is None else pt_form_arr(fobj[k])
                if arr is None:
                    refused[unit(job, m)] = 'page has no tag-tree index' if k is None else 'the form has no tag entry'
                    continue
                nxt[0] = max(nxt[0], len(arr))

                def new_mcid(arr=arr):
                    while nxt[0] < len(arr) and arr[nxt[0]] is not None:
                        nxt[0] += 1
                    m_ = nxt[0]
                    nxt[0] += 1
                    assert m_ >= len(arr) or arr[m_] is None, 'a new MCID would land on a used index entry'
                    return m_

                fonts = res.get('/Font') if k is None else (fobj[k].get('/Resources') or res).get('/Font')
                rc_texts = [c['text'] for c in run_chars(pno, m)]
                if _RUN_MAP.get(
                    (pno, m)
                ):  # #224: the run holds words in the hidden font: its places by the characters it has now
                    rc_texts = now_chars(pno, m)
                    now_, bad = [], None
                    for p in parts:
                        g = now_cut(pno, m, p['first'], p['last'])
                        if g:
                            now_.append(dict(p, first=g[0], last=g[1], text=''.join(rc_texts[g[0] : g[1] + 1])))
                        elif 'phrase' in p or p.get('hyphen') is not None:
                            bad = 'a boundary falls inside a corrected word'
                        else:
                            skipped.setdefault(unit(job, m), []).append(
                                (m, p, 'a boundary falls inside a corrected word')
                            )
                    if bad:
                        refused[unit(job, m)] = bad
                        continue
                    parts = now_
                    if not parts:
                        continue
                skip_w = {i for i, p in enumerate(parts) if 'phrase' in p or p.get('hyphen') is not None}
                wid_cuts = mcsplit.widen_cuts(
                    streams[k],
                    fonts,
                    m,
                    [(p['first'], p['last']) for p in parts],
                    rc_texts,
                    res=sres(k),
                    hint=hint(k, m),
                    state=sstate.setdefault(k, {}),
                    skip=skip_w,
                )
                cur_parts = [
                    dict(p, first=nf, last=nl, text=''.join(rc_texts[nf : nl + 1]))
                    if (nf, nl) != (p['first'], p['last'])
                    else p
                    for p, (nf, nl) in zip(parts, wid_cuts)
                ]
                orig_parts = list(parts)
                dropped_here = []
                ins2 = pieces = None
                while cur_parts:
                    try:
                        sp_ = []
                        ins2, pieces = mcsplit.split_run(
                            streams[k],
                            fonts,
                            m,
                            [(p['first'], p['last']) for p in cur_parts],
                            new_mcid,
                            expect_n=len(rc_texts),
                            res=sres(k),
                            hint=hint(k, m),
                            span=sp_,
                            state=sstate.setdefault(k, {}),
                            cross={i for i, p in enumerate(cur_parts) if p.get('cross')},
                        )  # #180: a spoken word across text objects
                        if sp_:
                            shifted(k, sp_[1], sp_[2])
                        break
                    except mcsplit.Refuse as e:
                        if (
                            e.cut is not None
                            and 0 <= e.cut < len(cur_parts)
                            and cur_parts[e.cut].get('ask')
                            and 'two text objects' in str(e)
                        ):
                            e = mcsplit.Refuse(
                                langreq.CODE_WHY, e.cut
                            )  # #227: it could be cut, once a person settles its language
                        # #223 M1 part 2: when one single-run place can't be cut, drop just that place and retry the run
                        if (
                            e.cut is not None
                            and 0 <= e.cut < len(cur_parts)
                            and 'phrase' not in cur_parts[e.cut]
                            and cur_parts[e.cut].get('hyphen') is None
                            and len(cur_parts) > 1
                        ):
                            dropped_here.append((m, orig_parts.pop(e.cut), str(e)))
                            cur_parts.pop(e.cut)
                            continue
                        refused[unit(job, m)] = str(e)
                        if e.cut is not None and e.cut < len(cur_parts) and cur_parts[e.cut].get('hyphen') is not None:
                            blame[unit(job, m)] = cur_parts[e.cut][
                                'hyphen'
                            ]  # review 04 M5: the spoken phrase whose own cut failed
                        ins2 = None
                        break
                if ins2 is None:
                    continue
                if dropped_here:
                    skipped.setdefault(unit(job, m), []).extend(dropped_here)
                # the blank pieces a phrase's split leaves inside it (after its first segment, before its last) lose their /Lang too
                for k_, (mc, kind, ci) in enumerate(pieces):
                    if kind != 'span' or 'phrase' not in cur_parts[ci]:
                        continue
                    ph = PHR(cur_parts[ci]['phrase'])
                    if 'hyphen' in ph and not ph.get('lang') and ph.get('case') != 'B':
                        continue  # #176 M2: a pair with no language keeps the book's marks
                    pos_ = [sm for sm, _, _, _ in ph['segs']].index(m)
                    inner = pieces[k_ + 1 :] if pos_ < len(ph['segs']) - 1 else []
                    inner += pieces[:k_] if pos_ > 0 else []
                    for mc2, kind2, _ in inner:
                        if kind2 == 'run':
                            ins2, ch = mcsplit.drop_lang(ins2, mc2, res=sres(k))
                            dropped += ch
                streams[k] = ins2
                changed.add(k)
                plans.append((m, pieces, cur_parts))
        if not changed:
            return None, plans, dropped, refused, skipped
        new = {
            'page': pdf.make_stream(pikepdf.unparse_content_stream(streams[None])) if None in changed else None,
            'forms': {og: pikepdf.unparse_content_stream(streams[og]) for og in changed if og is not None},
        }
        return new, plans, dropped, refused, skipped

    def settle(pno, active=None):
        """edit(), with every group a split refused taken out whole and the page edited again without it. A group that holds
        a pair is first tried again with its pairs taken out (#176, review 03 H1.1)."""
        act = units(pno) if active is None else set(active)
        while True:
            new, plans, dropped, refused, skipped = edit(pno, act)
            bad = {u for u in refused if u[0] == 'g' and u in act}
            if not bad:
                return new, plans, dropped, refused, act, skipped
            for u in bad:
                ons = on_pairs(pno, u)
                h_ = blame.pop(u, None)
                if h_ is not None and HY_ON.get(h_):
                    hy_off(h_, refused[u])  # review 04 M5: only the phrase whose cut failed
                elif ons:
                    for ph in splits_first(ons):
                        hy_off(ph['hyphen'], refused[u])  # #177: a split word goes before a line-end pair
                else:
                    refuse_unit(pno, u, refused[u])
                    act.discard(u)

    blame = {}  # unit -> the spoken phrase (hid) whose own cut split_run refused (review 04 M5)
    LINK_LOST = set()  # (page, group) refused at the last check for a Link above its pieces

    def take_back(pno, why):
        """The page keeps its original content (review 09, L3): tag_run's whole-run tags on it are taken back out of the tree
        and listed as refused, and a publisher's /Lang that remove_existing took off an element is put back, since the marks
        edits they rely on are not written."""
        for (pg_, m), (kind, o, x, f) in list(_LANG_UNDO.items()):
            if pg_ != pno:
                continue
            if (x[1] if kind == 'wrap' else o).objgen in parent_of and parent_of[
                (x[1] if kind == 'wrap' else o).objgen
            ].objgen in PAIR_SPANS:
                continue  # review 05 L3: a half a first-pass pair Span holds; the pair keeps the language
            if kind == 'lang':
                if x is None:
                    del o['/Lang']
                else:
                    o.Lang = pikepdf.String(x)
            else:
                old, sp = x
                ks = kids(o)  # sp: the Span tag_run wrote, not the run's owner now (review 15, L1)
                i = next((j for j, k in enumerate(ks) if is_elem(k) and same(k, sp)), None)
                sk = kids(sp)  # still only the run's kid (its MCID, or an MCR naming it)? A link
                only = len(sk) == 1 and (
                    (isinstance(sk[0], int) and sk[0] == m)  # wrapped inside it holds the Link instead,
                    or (
                        isinstance(sk[0], pikepdf.Dictionary)
                        and str(sk[0].get('/Type')) == '/MCR'
                        and sk[0].get('/MCID') == m
                    )
                )
                if i is None or not only:  # moved since (links, section moves), or holding more than the run: it
                    if '/Lang' in sp:
                        del sp['/Lang']  # stays, without its language, and is refused like the others (review 11
                else:  # L1; review 17 L1-b: unwrapping would drop the Link and name the run twice)
                    ks[i] = old
                    set_kids(o, ks)
                    pt_set(pno, m, o, f)
                    index_set(pno, m, o, f)
            for sp_ in [r for r in LANG['spans'] if r.get('whole') and r['page'] == pno and r['mcid'] == m]:
                LANG['spans'].remove(sp_)
                LANG['whole'] -= 1
                unok(whole_tag_line(kind, sp_['lang']))
                lang_refuse(pno, m, why, sp_)
                for x in (
                    [x for x in LANG.get('local_rule_places') or [] if x['page'] == pno and x['mcid'] == m]
                    if sp_.get('source') == 'rule'
                    else []
                ):
                    LANG['local_rule_places'].remove(
                        x
                    )  # review 27 L1: the rule's run taken back: its word forms' places too
                    lang_refuse(
                        pno,
                        m,
                        why,
                        {
                            'text': x.get('text'),
                            'lang': x.get('form_lang'),
                            'key': x.get('key'),
                            'pid': x.get('pid'),
                            **({'piece': x['piece'], 'pieces': x['pieces']} if x.get('pieces') else {}),
                        },
                    )  # review 31 L1
            del _LANG_UNDO[(pg_, m)]
        for t in [t for t in _LANG_UNSET if t[0] == pno]:
            _pg, m, el, val, how = t
            if el is not None:
                el.Lang = pikepdf.String(val)
                unok('language: a tag in the PDF removed')
            key = 'existing_removed' if how == 'remove' else 'existing_kept'
            LANG[key] = LANG.get(key, 1) - 1
            lang_refuse(pno, m, why, {'text': mc_text(pno, m), 'lang': val}, source='removal')
            _LANG_UNSET.remove(t)

    edited = {}
    for pno in sorted(jobs):
        new, plans, dropped, refused, act, skipped = settle(pno)
        for u, why in refused.items():
            if u[0] == 'r':
                refuse_unit(pno, u, why)
        act = {u for u in act if u not in refused}
        groups_on = {u[1] for u in act if u[0] == 'g'}
        if new is not None or groups_on:
            old = pages[pno - 1].obj.get('/Contents')
            edited[pno] = (old, new, plans, dropped, act, skipped)
    if not edited:
        return False
    order = sorted(edited)
    changed = [p for p in order if edited[p][1] is not None]

    def item(pno, new, old):  # the page drawn with its new content, and its forms' (#165)
        if new is None:
            return (pages[pno - 1], old)
        return (pages[pno - 1], new['page'] if new['page'] is not None else old, new['forms'])

    def formed(new):
        return bool(new and new['forms'])

    bt, at = [], []
    before = dict(zip(changed, _render_pages([(pages[p - 1], edited[p][0]) for p in changed], texts=bt)))
    after = dict(zip(changed, _render_pages([item(p, edited[p][1], edited[p][0]) for p in changed], texts=at)))
    before_text, after_text = dict(zip(changed, bt)), dict(zip(changed, at))
    LANG['pages_checked'] = LANG.get('pages_checked', 0) + len(changed)  # summed over #172's second, smaller pass
    hook = os.environ.get(
        'APPLY_TEST_PIXEL_FAIL_RUN', ''
    )  # tests only: 'page:mcid', a split of that run "looks different"
    hook = tuple(int(x) for x in hook.split(':')) if re.fullmatch(r'\d+:\d+', hook) else None
    page_hook = os.environ.get(
        'APPLY_TEST_PIXEL_FAIL_PAGE', ''
    )  # tests only: that page "looks different" whatever is on it (review 09, L3)
    thook = os.environ.get(
        'APPLY_TEST_TEXT_FAIL_RUN', ''
    )  # tests only: 'page:mcid', a split of that run "reads differently" (R7)
    thook = tuple(int(x) for x in thook.split(':')) if re.fullmatch(r'\d+:\d+', thook) else None
    bhook = os.environ.get(
        'APPLY_TEST_PAIR_WITH_LANG', ''
    )  # tests only: the page whose pair and language splits differ together
    chook = [
        set(x.split('+')) for x in os.environ.get('APPLY_TEST_CUT_FAIL', '').split('|') if x
    ]  # tests only: places that "look different" when all are cut ('a+b|c')
    phook = os.environ.get(
        'APPLY_TEST_PAIR_FAIL', ''
    )  # tests only: the joined spelling of a pair whose split "looks different"
    WHY = {'look': 'the page would look different', 'read': 'the page would read differently'}

    def squash(t):
        return re.sub(r'\s+', '', t or '')

    def check(pno, img, plans, text=None, form_edit=False):
        """None when the page draws the same and, where a form was edited, reads the same; else 'look' or 'read'. A form's
        text is often invisible (3 Tr), so a broken split there draws nothing a pixel check can see (review 09, R7). The text
        is compared with all whitespace removed: pdfium may read a space or line break where a run was split, with nothing
        added, lost or moved (review 11 §2; Patrick: counted in the log, never a refusal)."""
        if page_hook == str(pno):
            return 'look'
        if form_edit:
            if squash(text) != squash(before_text.get(pno)):
                return 'read'
            if thook and thook[0] == pno and any(m == thook[1] for m, _, _ in plans):
                return 'read'
        if not _same_image(before[pno], img) or (hook and hook[0] == pno and any(m == hook[1] for m, _, _ in plans)):
            return 'look'
        if phook and any(
            p_.get('hyphen') is not None and _HY_BY[p_['hyphen']]['spoken'] == phook
            for _m, _pcs, parts_ in plans
            for p_ in parts_
        ):
            return 'look'  # tests only: a pair's split "looks different" (review 03 H1)
        if chook:
            cut_ = {
                PHR(p_['phrase']).get('form') if 'phrase' in p_ else p_.get('text')
                for _m, _pcs, parts_ in plans
                for p_ in parts_
            }
            if any(x <= cut_ for x in chook):
                return 'look'
        if (
            bhook == str(pno)
            and any(p_.get('hyphen') is not None for _m, _pcs, ps_ in plans for p_ in ps_)
            and any(p_.get('hyphen') is None for _m, _pcs, ps_ in plans for p_ in ps_)
        ):
            return 'look'  # tests only: a pair and a language place, each fine alone, differ together (review 05 M1)
        return None

    spacing = LANG.setdefault(
        'text_whitespace_only', []
    )  # pages kept whose text differs only in whitespace (review 11 §2)

    def note_spacing(pno, text, form_edit):
        if (
            form_edit
            and text is not None
            and text != before_text.get(pno)
            and squash(text) == squash(before_text.get(pno))
        ):
            spacing.append(pno)

    def alone(pno, old, us):
        tt = []
        trial = [edit(pno, {u}) for u in us]
        ims = _render_pages([item(pno, t[0], old) for t in trial], texts=tt)
        return {u: check(pno, im, t[1], tx, formed(t[0])) for u, im, tx, t in zip(us, ims, tt, trial)}

    def cuts_of(pno, u):
        """A unit's language places, in reading order: a place across runs is one cut, with every part it has in the unit's
        runs, so it is kept or left out whole. [(where, the place or phrase, every record of it)]"""
        job = jobs[pno]
        ms = job['groups'][u[1]]['runs'] if u[0] == 'g' else [u[1]]
        out = [
            ((m, p['first'], p['last']), p, [p])
            for m in ms
            for p in job['split'].get(m, [])
            if 'phrase' not in p and p.get('hyphen') is None and _on(p)
        ]
        for ph in job['groups'][u[1]]['phrases'] if u[0] == 'g' else []:
            if 'hyphen' not in ph and _on(ph):
                out.append(
                    (
                        tuple(ph['segs'][0][:3]),
                        ph,
                        [ph] + [p for m in ms for p in job['split'].get(m, []) if p.get('phrase') == ph['gid']],
                    )
                )
        return sorted(out, key=lambda c: c[0])

    def keep_passing(pno, old, u):
        """#227: a unit that looks different is tried again with fewer of its cuts, each time built from the page's original
        content: every cut alone, then those that pass together, or one by one in reading order when together they differ.
        The others are left out (cut_off) and returned with their reasons; None when nothing passes, or when leaving a place
        out would stop #172 trying its words in a run that is now cut."""
        cs = cuts_of(pno, u)
        if len(cs) < 2:
            return None

        def off(keep):
            for i, c in enumerate(cs):
                for x in c[2]:
                    if i in keep:
                        x.pop('cut_off', None)
                    else:
                        x['cut_off'] = True

        def tried(sets):
            got = []
            for s in sets:
                off(s)
                got.append(edit(pno, {u}))
            tt = []
            ims = _render_pages([item(pno, t[0], old) for t in got], texts=tt)
            LANG['cut_trials'] = LANG.get('cut_trials', 0) + len(got)
            return [t[3].get(u) or check(pno, im, t[1], tx, formed(t[0])) for t, im, tx in zip(got, ims, tt)]

        why = dict(enumerate(tried([{i} for i in range(len(cs))])))
        ok_ = [i for i, w in why.items() if w is None]
        kept = set(ok_)
        if ok_ and (len(ok_) == len(cs) or tried([kept])[0] is not None):
            kept = {ok_[0]}
            for i in ok_[1:]:
                w = tried([kept | {i}])[0]
                if w is None:
                    kept.add(i)
                else:
                    why[i] = w
        out = [(i, c) for i, c in enumerate(cs) if i not in kept]
        runs = {
            m
            for i in kept
            for m in (
                [m for m, *_ in cs[i][1]['segs']] + list(cs[i][1]['blank']) if 'segs' in cs[i][1] else [cs[i][0][0]]
            )
        }
        again_ = [
            c[1] for _, c in out if 'segs' in c[1] and not FB['second'] and fallback_groups(c[1]['place']) is not None
        ]
        if (
            not kept
            or any(runs & ({m for m, *_ in ph['segs']} | set(ph['blank'])) for ph in again_)
            or (again_ and any('hyphen' in ph for ph in jobs[pno]['groups'][u[1]]['phrases']))
        ):
            off(set(range(len(cs))))
            return None
        off(kept)
        LANG.setdefault('kept_cuts', []).append({'page': pno, 'kept': len(kept), 'of': len(cs)})
        return [(c, WHY.get(why[i], why[i])) for i, c in out]

    for pno in changed:
        fe = formed(edited[pno][1])
        why0 = check(pno, after[pno], edited[pno][2], after_text[pno], fe)
        if why0 is None:
            note_spacing(pno, after_text[pno], fe)
            continue
        old, _, plans, _, act, _ = edited[pno]
        (LANG if lang_in(pno, act) else HYR)['retried_pages'].append(
            pno
        )  # tried again unit by unit (#176 M2: pairs only, in its record)
        us = sorted(act, key=unit_order)
        why_of = alone(pno, old, us)
        again = [u for u in us if why_of[u] is not None and on_pairs(pno, u)]
        taken = {}
        for u in again:  # review 03 H1.1: a unit that differs with its pairs is tried without them
            offs = splits_first(on_pairs(pno, u))
            taken[u] = [ph for ph in offs if ph.get('kind') == 'split']  # (#177: its split words first)
            for ph in offs:
                hy_off(ph['hyphen'], WHY[why_of[u]])
        if again:
            why_of.update(alone(pno, old, again))
        again2 = [
            u for u in again if why_of[u] is not None and on_pairs(pno, u)
        ]  # still differs without its split words: its pairs
        for u in again2:  #   go, and the split words come back (review 04 M5)
            for ph in on_pairs(pno, u):
                hy_off(ph['hyphen'], WHY[why_of[u]])
            for ph in taken.get(u, []):
                hy_on(ph['hyphen'])
        if again2:
            why_of.update(alone(pno, old, again2))
        again3 = [
            u for u in again2 if why_of[u] is not None and on_pairs(pno, u)
        ]  # and if it still differs, they go again
        for u in again3:
            for ph in on_pairs(pno, u):
                hy_off(ph['hyphen'], WHY[why_of[u]])
        if again3:
            why_of.update(alone(pno, old, again3))
        left = []  # #227: the cuts left out of a unit that keeps its others
        for u in us:
            if why_of[u] is None:
                continue
            out = keep_passing(pno, old, u)
            if out is not None:
                why_of[u] = None
                left += out
        good = {u for u, w in why_of.items() if w is None}
        last = why0
        for keep in (
            good,
            'no pairs',
            set(),
        ):  # review 05 M1: the units that drew the same alone, then the same with every
            if keep == 'no pairs':  #   pair taken out (what they stood in for back in), then nothing
                ons = [ph for u in good for ph in on_pairs(pno, u)]
                if not ons:
                    continue
                for ph in ons:
                    hy_off(ph['hyphen'], WHY[last])
                keep = good
            new, plans2, dropped, refused2, act2, skipped2 = settle(pno, keep)
            act2 = {u for u in act2 if u not in refused2}
            tx = []
            img = _render_pages([item(pno, new, old)], texts=tx)[0] if new is not None else before[pno]
            w = check(pno, img, plans2, tx[0] if tx else before_text[pno], formed(new))
            if w is None:
                note_spacing(pno, tx[0] if tx else None, formed(new))
                edited[pno] = (old, new, plans2, dropped, act2, skipped2)
                break
            last = w
        else:
            edited[pno] = (old, None, [], 0, set(), {})
            (LANG if lang_in(pno, act) else HYR)['restored_pages'].append(pno)
            take_back(pno, WHY[last])  # even the marks-only page differs: no tag on it may rely on its marks
        for u in act - edited[pno][4]:
            refuse_unit(pno, u, WHY[why_of.get(u) or last])
        for (where, x, _), why in left:
            if 'segs' in x:
                refuse_phrase(pno, x, why)
            else:
                lang_refuse(pno, where[0], why, x)
    lose = {
        int(x) for x in os.environ.get('APPLY_TEST_LOSE_ENTRY', '').split(',') if x.strip().isdigit()
    }  # tests only (review 06, M6)
    hy_fail = {
        int(x) for x in os.environ.get('APPLY_TEST_HYPHEN_FAIL_PAGE', '').split(',') if x.strip().isdigit()
    }  # tests only: a pair's tree plan fails

    def group_order_ok(job, g, pno):
        """Each phrase's runs still in its element's /K, in order, with only blank runs between (links, section moves and
        figure order may have moved entries since op_language)."""
        for ph in job['groups'][g]['phrases']:
            if not _on(ph):
                continue
            o, sk = ph['owner'], ph['stream']
            chil = ph.get('children') or {}  # #170: a child tag's runs sit in the child, which sits in the owner
            ks = kids(o)

            def slot(m):
                for og_, ms_ in chil.items():
                    if m in ms_:
                        i_ = next((j for j, k in enumerate(ks) if is_elem(k) and k.objgen == og_), None)
                        e_ = elem_of(pno, m)
                        if i_ is None or e_ is None or e_.objgen != og_:
                            return None
                        return (i_, mc_entry_index(e_, pno, m, sk))
                e_ = elem_of(pno, m)
                if e_ is None or not same(e_, o):
                    return None
                i_ = mc_entry_index(o, pno, m, sk)
                return None if i_ is None else (i_, -1)

            seq = [m for m, _, _, _ in ph['segs']]
            if 'hyphen' in ph:  # the publisher's hyphen Span between the halves
                mid = [m for ms_ in chil.values() for m in ms_ if m not in seq]
                seq = seq[:1] + mid + seq[1:]
            idx = [slot(m) for m in seq]
            if None in idx or any(x is None for t in idx for x in t) or any(b_ <= a_ for a_, b_ in zip(idx, idx[1:])):
                return False
            for (i0, _), (i1, _) in zip(idx, idx[1:]):
                for k in ks[i0 + 1 : i1]:
                    kk = kid_key(o, k, pno)
                    if kk is None or kk[0] != sk or kk[1] not in ph['blank']:
                        return False
            if 'hyphen' in ph:  # review 09 M1: a half under a Link (links ran after planning); step 6: a
                n_ = o  #   heading group planned in its own Link is the one exception
                for _ in range(200):
                    if n_ is None or not is_elem(n_):
                        break
                    if mapped(S(n_)) == 'Link' and not in_its_link(n_, o, ph.get('kind')):
                        LINK_LOST.add((pno, g))
                        return False
                    n_ = parent_of.get(n_.objgen)
        return True

    def without_pairs(pno, act, old, why):
        """review 03 H1.1 at the last checks: every pair on the page taken out, the page edited again and drawn again.
        (new, plans, dropped, act, skipped) when it still draws the same, else None."""
        for u in act:
            for ph in on_pairs(pno, u):
                hy_off(ph['hyphen'], why)
        new2, plans2, dropped2, refused2, act2, skipped2 = settle(pno, act)
        for u, w in refused2.items():
            if u[0] == 'r':
                refuse_unit(pno, u, w)
        act2 = {u for u in act2 if u not in refused2}
        if new2 is not None:
            if pno not in before:
                bt2 = []
                before[pno] = _render_pages([(pages[pno - 1], old)], texts=bt2)[0]
                before_text[pno] = bt2[0]
            tx = []
            img = _render_pages([item(pno, new2, old)], texts=tx)[0]
            if check(pno, img, plans2, tx[0], formed(new2)) is not None:
                return None
        return new2, plans2, dropped2, act2, skipped2

    def page_has_pairs(pno, act):
        return any(on_pairs(pno, u) for u in act)

    for pno in order:
        old, new, plans, dropped, act, skipped = edited[pno]
        job = jobs[pno]
        for attempt in (0, 1):
            groups_on = sorted((u[1] for u in act if u[0] == 'g'), key=gid_order)
            if new is None and not groups_on:
                break
            # resolve every run's tag entry before the page's content is written (review 06, M6): a run whose entry moved
            # since op_language (links, section moves, figure order) is refused, and the page keeps only its marks edits
            lost = [
                m
                for m, _, _ in plans
                if pno in lose
                or elem_of(pno, m) is None
                or mc_entry_index(elem_of(pno, m), pno, m, stream_key(_STREAM.get((pno, m)))) is None
            ]
            LINK_LOST.clear()
            lost_g = [g for g in groups_on if pno in lose or not group_order_ok(job, g, pno)]
            moved_why = (
                'inside a link'
                if lost_g and not lost and all((pno, g) in LINK_LOST for g in lost_g)
                else "the text's tag entry moved before the split was written"
            )  # review 04 §5.2 D: a link refusal says so
            if (lost or lost_g) and attempt == 0 and page_has_pairs(pno, act):
                r_ = without_pairs(pno, act, old, moved_why)
                if r_ is not None:
                    new, plans, dropped, act, skipped = r_
                    continue
            if lost or lost_g:
                for u in act:
                    refuse_unit(pno, u, moved_why)
                new, plans, dropped, _, skipped = edit(pno, set())
                groups_on = []
                act = set()
                if new is None:
                    break
            try:  # first the page's whole plan, with nothing in the tree changed yet (review 08, L1)
                built = []  # (owner, entry index, its new kids, [(mcid, element)], [Span records], run, pieces)
                phrase_mc = collections.defaultdict(
                    dict
                )  # phrase id -> {run: its phrase pieces' MCIDs, in order (#180: one per text object a crossing cut reaches)}
                if os.environ.get('APPLY_FAIL_LANG_PAGE') == str(pno):
                    raise RuntimeError('test: a failure while the page is planned')  # tests only
                for m, pieces, parts in plans:
                    o, f = elem_of(pno, m), _STREAM[(pno, m)]
                    i = mc_entry_index(o, pno, m, stream_key(f)) if o is not None else None
                    if i is None:
                        raise ValueError(f'run {m}: its tag entry is gone')
                    tmpl = kids(o)[i]  # the kid the pieces replace: int, page MCR, or /MCR … /Stm (#165)
                    new_k, maps, recs = [], [], []
                    part_span = {}  # #227: a place cut across text objects is one Span over its pieces, in order
                    for mc, kind, ci in pieces:
                        if (
                            kind == 'run' or 'phrase' in parts[ci]
                        ):  # a phrase's piece, or a pair's (#176 M2: 'phrase' names either)
                            new_k.append(kid_for(pno, mc, f, tmpl))
                            maps.append((mc, o))
                            if kind != 'run':
                                phrase_mc[parts[ci]['phrase']].setdefault(m, []).append(mc)
                        else:
                            part = parts[ci]
                            if ci in part_span:
                                sp, r_ = part_span[ci]
                                set_kids(sp, kids(sp) + [mc if f is None else kid_for(pno, mc, f, tmpl)])
                                maps.append((mc, sp))
                                r_.setdefault('mcids', [r_['mcid']]).append(mc)
                                continue
                            sp = new_elem(
                                'Span',
                                o,
                                [mc if f is None else kid_for(pno, mc, f, tmpl)],
                                pg=pno,
                                Lang=pikepdf.String(part['lang']),
                            )  # not in any /K until written below
                            new_k.append(sp)
                            maps.append((mc, sp))
                            recs.append(
                                {
                                    'page': pno,
                                    'mcid': mc,
                                    'lang': part['lang'],
                                    'text': part['text'],
                                    'whole': False,
                                    **({'key': part['key'], 'pid': part.get('pid')} if part.get('key') else {}),
                                }
                            )  # review 25 C
                            part_span[ci] = (sp, recs[-1])
                            if _SP_PENDING:
                                WROTE[sp.objgen] = ('lang', [recs[-1]], f)  # #180: what a late fallback may take back
                    built.append((o, i, new_k, maps, recs, m, pieces, f))
                pair_plans, phrase_plans = (
                    [],
                    [],
                )  # (phrase, its tokens from first to last, as they will stand in the owner's /K)
                pair_inside = {}

                def toks_of(ph):
                    o = ph['owner']
                    toks = []
                    split_of = {m: pieces for (m, pieces, _), (oo, *_r) in zip(plans, built) if same(oo, o)}
                    chil = ph.get('children') or {}  # #170: a letters-only child tag is one token, ('el', its objgen)
                    for k in kids(o):  # an element may run across pages: an MCID counts only on this page,
                        if is_elem(k) and k.objgen in chil:
                            toks.append(('el', k.objgen))
                            continue
                        kk = kid_key(o, k, pno)  # and only in the phrase's own stream (review 09, R1)
                        mm = kk[1] if kk is not None and kk[0] == ph['stream'] else None
                        toks += [x for x, _, _ in split_of[mm]] if mm in split_of else [mm]
                    return toks, split_of

                def plan_one(ph, collapse):
                    toks, split_of = toks_of(ph)
                    gid = ph['gid']
                    chil = ph.get('children') or {}
                    tok_of = {m: ('el', og_) for og_, ms_ in chil.items() for m in ms_}
                    extra = set()
                    for h in collapse:  # case B: the pair's tokens are one token, ('pair', hid)
                        pt_ = pair_inside[h]
                        if not pt_ or pt_[0] not in toks:
                            raise ValueError(f'phrase on page {pno}: a pair inside it is missing')
                        j = toks.index(pt_[0])
                        if toks[j : j + len(pt_)] != pt_:
                            raise ValueError(f'phrase on page {pno}: a pair inside it is not whole')
                        toks[j : j + len(pt_)] = [('pair', h)]
                        extra.add(('pair', h))

                    def end(seg, first_end):
                        m, _a, _b, w = seg
                        if m in tok_of:
                            return tok_of[m]
                        if w and m not in split_of:
                            return m
                        ps = {x for x, _, _ in split_of.get(m, [])} or {m}
                        own_mc = set(phrase_mc[gid].get(m, ()))
                        # a whole run a case B pair cut, or a part split into this phrase's own pieces plus a case B pair inside it
                        cand = [
                            t
                            for t in toks
                            if (w and t in ps)
                            or (not w and t in own_mc)
                            or (isinstance(t, tuple) and t[0] == 'pair' and set(pair_inside[t[1]]) & ps)
                        ]
                        return (cand[0] if first_end else cand[-1]) if cand else None

                    first, last = end(ph['segs'][0], True), end(ph['segs'][-1], False)
                    if first is None or last is None or first not in toks or last not in toks:
                        raise ValueError(f'phrase on page {pno}: a piece is missing')
                    i0, i1 = toks.index(first), toks.index(last)
                    inside = toks[i0 : i1 + 1]
                    allowed = (
                        {x for m, _, _, _ in ph['segs'] for x in phrase_mc[gid].get(m, [None])}
                        | {m for m, _, _, w in ph['segs'] if w}
                        | set(ph['blank'])
                        | set(tok_of.values())
                        | extra
                    )
                    for m, _, _, w in ph['segs']:  # the blank pieces a split leaves inside the phrase
                        if not w:
                            allowed |= {x for x, kind, _ in split_of.get(m, []) if kind == 'run'}
                        else:
                            allowed |= {
                                x for x, _, _ in split_of.get(m, [])
                            }  # a whole run a case B pair cut (review 03 M2)
                    if i1 < i0 or any(x is None or x not in allowed for x in inside):
                        raise ValueError(
                            f'phrase on page {pno}: its pieces are not next to each other ({[x for x in inside if x is None or x not in allowed][:5]} between {first} and {last})'
                        )
                    return inside

                for g in groups_on:
                    for ph in job['groups'][g]['phrases']:
                        if 'hyphen' not in ph or not _on(ph):
                            continue
                        if pno in hy_fail:
                            raise RuntimeError("test: a pair's plan fails")  # tests only
                        inside = plan_one(ph, ())
                        pair_inside[ph['hyphen']] = inside
                        pair_plans.append((ph, inside))
                for g in groups_on:
                    for ph in job['groups'][g]['phrases']:
                        if 'hyphen' in ph or not _on(ph):
                            continue
                        inner = [h for h in ph.get('pairs') or [] if HY_ON.get(h) and h in pair_inside]
                        phrase_plans.append((ph, plan_one(ph, inner)))
            except (
                Exception
            ) as e:  # one page's failure stays on that page (review 06, M6; review 09 §2): every split and
                if attempt == 0 and page_has_pairs(
                    pno, act
                ):  # review 03 H1.1: first the page again with its pairs taken out
                    r_ = without_pairs(pno, act, old, 'the page could not be planned')
                    if r_ is not None:
                        new, plans, dropped, act, skipped = r_
                        continue
                (LANG if lang_in(pno, act) else HYR)['restored_pages'].append(
                    pno
                )  # phrase on it refused, and only its marks edits written, as on the lost-entry path,
                for u in act:
                    refuse_unit(pno, u, 'the page could not be planned')  # so tag_run's and remove_existing's tags hold
                log['failed'].append(
                    {'op': f'fix_language_parts page {pno}', 'error': f'{type(e).__name__}: {e}'[:300]}
                )
                new, _p, dropped, _r, _sk = edit(pno, set())
                if new is not None:
                    write_new(pno, new)
                    LANG['marks_lang_removed'] += dropped
                break
            write_new(pno, new)  # then all of it: the content (page and form), each owner's /K, the index, the records
            LANG['marks_lang_removed'] += dropped
            for u_ in sorted(act, key=unit_order):
                for m_, p_, why_ in skipped.get(u_, ()):
                    lang_refuse(pno, m_, why_, p_)
            kc = {}  # review 05 M2: each owner's /K edited as a list, written once at the page's end

            def kl(o):
                if o.objgen not in kc:
                    kc[o.objgen] = (o, kids(o))
                return kc[o.objgen][1]

            def kidx(o, m, sk):
                return next((j for j, k in enumerate(kl(o)) if kid_key(o, k, pno) == (sk, m)), None)

            for o, _i, new_k, maps, recs, m, pieces, f in built:
                i = kidx(
                    o, m, stream_key(f)
                )  # on the /K as it is now: an earlier split of this owner moved its entries (review 10, H1)
                ks = kl(o)
                ks[i : i + 1] = new_k
                for mc, el in maps:
                    pt_set(pno, mc, el, f)
                    index_set(pno, mc, el, f)
                    if el is not o:
                        eff_pg[el.objgen] = pno
                for r in recs:
                    LANG['spans'].append(r)
                    LANG['split'] += 1
                    ok(f'language: {r["lang"]} Span (part of a run)')
                for sp in whole_at.get(
                    (pno, m), ()
                ):  # a run tagged whole and split under its Span: the Span holds every piece
                    sp['mcids'] = [mc for mc, _, _ in pieces]
            pair_span = {}

            def write_span(ph, inside, **extra):
                o, sk, fx = ph['owner'], ph['stream'], ph['fx']
                ks = kl(o)

                def at(t):  # a token's index in the owner's /K: a run's entry, a child tag (#170), a pair (#176)
                    if isinstance(t, tuple) and t[0] == 'pair':
                        return next(j for j, k in enumerate(ks) if is_elem(k) and same(k, pair_span[t[1]]))
                    if isinstance(t, tuple):
                        return next(j for j, k in enumerate(ks) if is_elem(k) and k.objgen == t[1])
                    return kidx(o, t, sk)

                i0, i1 = at(inside[0]), at(inside[-1])
                tmpl = next((ks[at(t)] for t in inside if not isinstance(t, tuple)), None)
                els = {
                    t: (pair_span[t[1]] if t[0] == 'pair' else pdf.get_object(t[1]))
                    for t in inside
                    if isinstance(t, tuple)
                }
                sp = new_elem(
                    'Span',
                    o,
                    [els[t] if isinstance(t, tuple) else kid_for(pno, t, fx, tmpl) for t in inside],
                    pg=pno,
                    **extra,
                )
                ks[i0 : i1 + 1] = [sp]
                for t in inside:
                    if isinstance(t, tuple):
                        tree_set(els[t], '/P', sp)
                        parent_of[els[t].objgen] = sp  # the child moves in whole: its runs
                    else:
                        pt_set(pno, t, sp, fx)
                        index_set(pno, t, sp, fx)  #   and their entries stay its own
                eff_pg[sp.objgen] = pno
                parent_of[sp.objgen] = o
                mc_list = [t for t in inside if not isinstance(t, tuple)]
                chil_rec = []
                for n_, t in enumerate(inside):
                    if not isinstance(t, tuple):
                        continue
                    if t[0] == 'pair':
                        chil_rec.append(
                            {
                                'obj': f'{pair_span[t[1]].objgen[0]} {pair_span[t[1]].objgen[1]}',
                                'mcids': pair_mcids[t[1]],
                                'at': n_,
                                'hyphen': True,
                            }
                        )
                    else:
                        chil_rec.append(
                            {'obj': f'{t[1][0]} {t[1][1]}', 'mcids': list((ph.get('children') or {})[t[1]]), 'at': n_}
                        )
                return sp, mc_list, chil_rec

            pair_mcids = {}
            for (
                ph,
                inside,
            ) in pair_plans:  # #176: each pair's Span first, so a wider language phrase can hold it (case B)
                extra = {'ActualText': pikepdf.String(ph['spoken'])}
                if ph.get('lang'):
                    extra['Lang'] = pikepdf.String(ph['lang'])
                sp, mc_list, chil_rec = write_span(ph, inside, **extra)
                h = ph['hyphen']
                pair_span[h] = sp
                pair_mcids[h] = mc_list
                HY_DONE.add(h)
                PAIR_SPANS.add(sp.objgen)
                rec = {
                    'page': pno,
                    'mcids': mc_list,
                    'spoken': ph['spoken'],
                    'text': ph['text'],
                    'parent_type': S(ph['owner']),
                    'case': ph.get('case'),
                    **({'lang': ph['lang']} if ph.get('lang') else {}),
                    **({'children': chil_rec} if chil_rec else {}),
                }
                if ph.get('kind') == 'heading':  # #180: a heading's corrected words, spoken text on them only
                    SPOKEN['written'].append(rec)
                    ok('spoken text: placed on the corrected words')
                elif ph.get('kind') == 'split':  # #177: a word split by a marked space inside a line
                    SPLITR['written'].append(rec)
                    SPLITR['joined'] += 1
                    ok('split words: word joined inside a line (spoken text)')
                else:
                    HYR['written'].append(rec)
                    HYR['joined'] += 1
                    ok('hyphens: word joined across a line end (spoken text)')
                if _SP_PENDING:
                    WROTE[sp.objgen] = ('heading' if ph.get('kind') else 'pair', [rec], ph['fx'])
                if ph.get('lang') and not ph.get(
                    'wrapped'
                ):  # case A: the pair Span is the word's language tag (verify reads it as a phrase);
                    # halves tag_run tagged whole keep their own records (their Spans move in whole)
                    lp_ = [(x.get('key'), x.get('pid')) for x in ph.get('lang_places') or [] if x.get('key')]
                    LANG['spans'].append(
                        {
                            'page': pno,
                            'mcid': mc_list[0] if mc_list else ph['segs'][0][0],
                            'mcids': mc_list,
                            'lang': ph['lang'],
                            'text': ph['text'],
                            'whole': False,
                            'segments': len(ph['segs']),
                            'parent_type': S(ph['owner']),
                            'hyphen': True,
                            'spoken': ph['spoken'],
                            **({'children': chil_rec} if chil_rec else {}),
                            **(
                                {'key': lp_[0][0], 'pids': sorted({pid for _k, pid in lp_ if pid})}
                                if lp_ and len({k for k, _ in lp_}) == 1
                                else {}
                            ),
                        }
                    )  # review 27 B
                    LANG['hyphen_spans'] = LANG.get('hyphen_spans', 0) + 1
                    if sp.objgen in WROTE:
                        WROTE[sp.objgen][1].append(LANG['spans'][-1])
            for ph, inside in phrase_plans:  # one Span over the phrase, at its first piece's place in the owner's /K
                sp, mc_list, chil_rec = write_span(ph, inside, Lang=pikepdf.String(ph['lang']))
                LANG['spans'].append(
                    {
                        'page': pno,
                        'mcid': mc_list[0] if mc_list else ph['segs'][0][0],
                        'mcids': mc_list,
                        'lang': ph['lang'],
                        'text': ph['text'],
                        'whole': False,
                        'segments': len(ph['segs']),
                        'parent_type': S(ph['owner']),
                        **({'children': chil_rec} if chil_rec else {}),
                        **(
                            {'key': ph['place']['key'], 'pid': ph['place'].get('pid')}
                            if (ph.get('place') or {}).get('key')
                            else {}
                        ),
                    }
                )
                if _SP_PENDING:
                    WROTE[sp.objgen] = ('lang', [LANG['spans'][-1]], ph['fx'])
                LANG['phrases'] = LANG.get('phrases', 0) + 1
                ok(f'language: {ph["lang"]} Span (a place across {len(ph["segs"])} runs)')
            for o_, ks_ in kc.values():
                set_kids(o_, ks_)  # one write per owner per page
            break
    LANG['render_check_seconds'] = round(LANG.get('render_check_seconds', 0) + time.time() - t0, 2)
    if _HY_PHRASES:
        HYR['late_pass_seconds'] = round(
            HYR.get('late_pass_seconds', 0) + time.time() - t0, 2
        )  # the language late pass, with its pairs
    return True


# ================================================================== #209: bibliography entries and the index (lib/backmatter)
# #209 (Executor: recognize Index and Bibliography structure by shape and tag Index / BibEntry). Runs after every Span is
# written (fix_language_parts, spoken_finish: review 02 H1) and after the RoleMap fixes, before the tag-tree index is
# rebuilt: each bibliography entry's content moves into a BibEntry inside its P (or LBody), and an index's heading and entries
# into one Index under the grouping element that holds them. Every section is checked whole before anything is written, and
# one entry that can't be moved refuses its whole section (nothing is half-tagged). The Spans the language, hyphen, split-word
# and spoken-text steps wrote inside a wrapped entry keep their place; their records name BibEntry as their parent, as verify
# finds it. APPLY_BACKMATTER=off turns the step off.
BM_STEP = os.environ.get('APPLY_BACKMATTER', '') != 'off'
BM_REBUILD = (
    os.environ.get('APPLY_BACKMATTER_REBUILD', '') != 'off'
)  # review 08 §3 A: entries rebuilt from the lines (off: as before)
BM_SKIP = {
    'TOC',
    'TOCI',
    'Table',
    'TR',
    'TH',
    'TD',
    'Figure',
    'Caption',
    'Note',
    'BibEntry',
    'Index',
    'Lbl',
    'Formula',
    'Form',
    'Artifact',
}
BM_HEADS = {'H': None, 'H1': 1, 'H2': 2, 'H3': 3, 'H4': 4, 'H5': 5, 'H6': 6}
BM_HOLDERS = {'Document', 'Part', 'Art', 'Sect', 'Div'} | set(GROUPING)


def _bm_type(n):
    t = mapped(S(n))
    return t if t in STANDARD_TYPES or t in BM_HEADS else S(n)


def _bm_listtype(n):
    """_bm_type, but a list part the work order flattened (op_flatten: L and LI to Div, Lbl to Span, LBody to P or Div)
    reads as the part it was: the rebuild takes such a list apart like an auto-tagger's (Sample T18: a label left in a
    Span under a Div held an index entry's last page number)."""
    return FLAT_ORIG.get(n.objgen) or _bm_type(n)


def _bm_refresh_parents(bm_new):
    """After fix_backmatter() dissolves lists (L/LI/LBody -> P) and/or wraps entries in BibEntry or Index and reindexes,
    refresh r['parent_type'] for every span record in LANG/HYR/SPOKEN/SPLITR whose actual new parent (or Case B
    grandparent outside a /Lang Span) is an element fix_backmatter() created (`bm_new`), so verify.py checks the real tree."""
    if not bm_new:
        return
    for r in LANG['spans'] + HYR['written'] + SPOKEN['written'] + SPLITR['written']:
        if not r.get('parent_type') or not r.get('page'):
            continue
        ms = list(r.get('mcids') or ([r['mcid']] if r.get('mcid') is not None else []))
        if ms:
            el = owner.get((r['page'], ms[0]))
            if el is None:
                fo = fowner.get((r['page'], ms[0])) or []
                el = fo[0][0] if fo else None
        elif r.get('children'):
            m0 = r['children'][0]['mcids'][0]
            e0 = owner.get((r['page'], m0))
            if e0 is None:
                fo = fowner.get((r['page'], m0)) or []
                e0 = fo[0][0] if fo else None
            el = parent_of.get(e0.objgen) if e0 is not None else None
        else:
            continue
        if not isinstance(el, pikepdf.Dictionary):
            continue
        par = parent_of.get(el.objgen)
        if not isinstance(par, pikepdf.Dictionary) or par.objgen == st.objgen:
            continue
        if par.objgen in bm_new:
            r['parent_type'] = S(par)
        elif r.get('case') == 'B' and '/Lang' in par:
            gpar = parent_of.get(par.objgen)
            if isinstance(gpar, pikepdf.Dictionary) and gpar.objgen != st.objgen and gpar.objgen in bm_new:
                r['parent_type'] = S(gpar)


BM_INDEX_GROUPS = 4  # an index split into more places than this is refused (mixed_container)


def _bm_has_index(e, depth=0):
    if mapped(S(e)) == 'Index':
        return True
    return depth < 40 and any(_bm_has_index(k, depth + 1) for k in kids(e) if is_elem(k))


def _bm_index_groups(h, M, under, depth=0, E=frozenset()):
    """Where an index's blocks M sit under holder h: [(holder, lo, hi)], each a run of h's kids that holds index blocks and
    nothing else (kids with no blocks, such as figures or running heads left out, go with the run they sit inside). A kid
    holding index blocks and other text is a holder split in turn (fishers, #209 fix 4: the index's start shares a Div with
    the last chapters and the bibliography); anything else that mixes them, or more than BM_INDEX_GROUPS places, is None.
    E: index blocks with no text (fishers: four paragraphs at the Document's root holding only an off-page link), counted as
    holding nothing, so they never make a place of their own."""
    out, run = [], None  # run: [lo, hi, holds a member]

    def close():
        if run and run[2]:
            out.append((h, run[0], run[1]))

    lk = kids(h)
    for p_, k in enumerate(lk):
        u = under.get(k.objgen, set()) - E if is_elem(k) else set()
        if u and u <= M:
            run = [run[0], p_, True] if run else [p_, p_, True]
        elif not u:
            if run:
                run[1] = p_
        else:
            close()
            run = None
            if u & M:
                if depth > 20 or (mapped(S(k)) not in BM_HOLDERS and S(k) not in BM_HOLDERS):
                    return None
                sub = _bm_index_groups(k, M, under, depth + 1, E)
                if sub is None:
                    return None
                out += sub
    close()
    out = [(h_, lo, _trim(h_, lo, hi, under, E)) for h_, lo, hi in out]
    return out if 0 < len(out) <= BM_INDEX_GROUPS else None


def _trim(h, lo, hi, under, E=frozenset()):
    """A run's trailing kids with no blocks (taken in while it might go on) are left where they are."""
    lk = kids(h)
    while hi > lo and not (is_elem(lk[hi]) and under.get(lk[hi].objgen, set()) - E):
        hi -= 1
    return hi


BM_NOWRAP = set()  # paragraphs a rebuild made for a subheading between entries: never wrapped
BM_REBUILT = set()  # paragraphs a rebuild left as entries (new or kept): its section's own, never cut by R3's run rule
BM_READ = set()  # of those, the new ones: one printed entry each, read from the lines (lined up by the read)
BM_WORK = {}  # of those, an author's block in an author-date list (#227): (its longest work's length, the


#   text that was measured, for the check mode)
def _bm_work(n):
    """{'work': the length kept for a paragraph a rebuild made} ({}: none), good only while the paragraph holds the text it was measured on."""
    got = BM_WORK.get(n.objgen)
    if got is None:
        return {}
    if run.TREE_CHECK and got[1] != _bm_letters(elem_chars(n)):
        _stale(f'the kept length of a longest work differs from its paragraph ({n.objgen})')
    return {'work': got[0]}


def _bm_letters(cs):
    return sorted(c['text'] for c in cs if c['text'].strip())


def _bm_collect():
    """The blocks lib/backmatter reads (headings, paragraphs and list bodies, in document order), their elements, the
    running heads left out, and text(i)."""
    reindex()
    els = all_elems()
    inside, bad, spoken, has_block = {run.DOC.objgen}, set(), set(), set()
    for n, par in reversed(els):  # children before parents: does an element hold a block below it?
        if not isinstance(par, pikepdf.Dictionary):
            continue
        t = _bm_type(n)
        if t == 'P' or t == 'LBody' or t in BM_HEADS or n.objgen in has_block:
            has_block.add(par.objgen)
    blocks, belem = [], []
    for n, par in els:  # document order
        pog = par.objgen if isinstance(par, pikepdf.Dictionary) else None
        if pog not in inside:
            continue
        og = n.objgen
        inside.add(og)
        t = _bm_type(n)
        lbl_only = (
            t == 'Lbl'
            and isinstance(par, pikepdf.Dictionary)
            and _bm_type(par) == 'LI'
            and not any(is_elem(k) and _bm_type(k) == 'LBody' for k in kids(par))
        )
        #   ^ a list item left with only its label (its empty LBody removed: Sample T3's years as labels, each work's text in
        #     paragraphs of its own): the label is read as a paragraph, so its year reaches the plan and the rebuild
        if pog in bad or (t in BM_SKIP or S(n) in BM_SKIP) and not lbl_only or og in MOVED_TEXT and t not in BM_HEADS:
            bad.add(og)
            continue  # #227: a text a person placed is no entry
        if pog in spoken or '/ActualText' in n or '/Alt' in n:
            spoken.add(og)
        pg = eff_pg.get(og)
        if t in BM_HEADS:
            blocks.append(
                {
                    'kind': 'head',
                    'level': BM_HEADS[t],
                    'style': S(n),
                    'custom': False,
                    'page': pg,
                    'spoken': og in spoken,
                }
            )
            belem.append(n)
        elif ((t == 'P' or t == 'LBody') and og not in has_block) or lbl_only:
            blocks.append(
                {
                    'kind': 'entry',
                    'level': None,
                    'style': S(n),
                    'custom': S(n) not in STANDARD_TYPES and t == 'P',
                    'page': pg,
                    'spoken': og in spoken,
                    **({'nowrap': True} if og in BM_NOWRAP or lbl_only else {}),
                    **({'own': True} if any(is_elem(k) and S(k) == 'BibEntry' for k in kids(n)) else {}),
                    **({'rebuilt': True} if og in BM_REBUILT else {}),
                    **({'read': True} if og in BM_READ else {}),
                    **_bm_work(n),
                }
            )
            belem.append(n)
    TX = {}

    def etext(e):
        if e.objgen not in TX:
            TX[e.objgen] = elem_gaptext(e)  # spaces from gaps: words drawn as runs of their own read apart
        return TX[e.objgen]

    keep, rheads = [], []  # rheads: the running heads left out, (page, text), for plan()
    for i, b in enumerate(blocks):  # a P that reads "Bibliography" or "Index" is a heading too; one with the page
        if b['kind'] == 'head' or (
            b['kind'] == 'entry' and mapped(S(belem[i])) == 'P' and not b['custom']
        ):  #   number beside it
            cs_ = elem_chars(belem[i])  #   is a running head: left out, a heading too ("422 Index" tagged H1 by an
            if len(cs_) > 80:
                keep.append(i)
                continue  #   auto-tagger: #209 testing ground); too long for either: read only
            tx_ = TX[belem[i].objgen] = GT(cs_)  #   if a section needs it
            if backmatter.running_head(tx_):
                rheads.append((b.get('page'), tx_))
                continue
            if b['kind'] == 'entry' and backmatter.heading_kind(tx_):
                b['kind'] = 'head'
        keep.append(i)
    blocks, belem = [blocks[i] for i in keep], [belem[i] for i in keep]

    def text(i):
        return etext(belem[i])

    return blocks, belem, rheads, text


BM_LIST_PARTS = ('Lbl', 'LBody')
BM_HDR = None  # the IDs table cells name in /Headers (_bm_lists), read once


def _bm_lists(E, belem, apart=()):
    """Review 08 §3 A (T3's and Sample T14's author-date layout): the lists an auto-tagger made inside a section (years as
    Lbl, the rest in LBody, items cutting across the printed entries). A list is dissolved by the rebuild only when its
    items hold only Lbl and LBody (an LBody only runs, Spans, Links, paragraphs of those, or a list of the same shape
    (Sample T15, T1: one nested list), taken apart with it), nothing in the chain carries spoken text, alt text, an ID or
    a language of its own, and every item lies inside the section, or after its last paragraph (Sample T1: a numbered
    list whose last item the section's trim left out; the rebuilt book must then take those entries too, or nothing is
    written). apart: the paragraphs plan() set apart as prose or names (#227): one that is an item of such a list goes with
    it, since the auto-tagger's item may be a piece of an entry. Returns ({outermost L objgen: {'L', 'first': its first paragraph, 'blocks', 'lang'}}, paragraphs after the
    section to take in, None) or (None, None, why)."""
    bidx, Es = {e.objgen: i for i, e in enumerate(belem)}, set(E)
    lists, extra, plain = {}, set(), set()
    CHAIN = ('L', 'LI', 'LBody', 'Lbl', 'P')
    T_ = _bm_listtype

    def top(e):  # the outermost L above a list paragraph
        cur, found = e, None
        for _ in range(12):
            par = parent_of.get(cur.objgen)
            if not isinstance(par, pikepdf.Dictionary) or T_(par) not in CHAIN:
                break
            if T_(par) == 'L':
                found = par
            cur = par
        return found

    global BM_HDR
    if BM_HDR is None:  # IDs a table cell's /Headers names: an element holding one is never removed
        BM_HDR = set()
        for n_, _ in all_elems():
            h_ = table_attr(n_, '/Headers')
            if isinstance(h_, pikepdf.Array):
                BM_HDR |= {bytes(x) for x in h_ if isinstance(x, pikepdf.String)}

    def bad(n_):  # an /ID nothing names (an auto-tagger's, Sample T15, T28) goes with the list;
        return any(k_ in n_ for k_ in ('/ActualText', '/Alt', '/E')) or (
            '/ID' in n_ and bytes(n_.ID) in BM_HDR
        )  # fix_index clears it

    def check(L, langs, inside, depth=0):
        if bad(L):
            return 'list_spoken_text'
        langs.add(str(L.get('/Lang', '')))
        for li in kids(L):
            if not is_elem(li) or T_(li) != 'LI':
                return 'list_shape'
            if bad(li):
                return 'list_spoken_text'
            langs.add(str(li.get('/Lang', '')))
            for part in kids(li):
                if not is_elem(part) or T_(part) not in BM_LIST_PARTS:
                    return 'list_shape'
                if bad(part):
                    return 'list_spoken_text'
                langs.add(str(part.get('/Lang', '')))
                inside.append(part)
                for k in kids(part):
                    if is_elem(k) and T_(k) == 'P':
                        if bad(k):
                            return 'list_spoken_text'
                        if any(is_elem(k2) and T_(k2) not in ('Span', 'Link') for k2 in kids(k)):
                            return 'list_shape'
                        langs.add(str(k.get('/Lang', '')))
                        inside.append(k)
                    elif is_elem(k) and T_(k) == 'L':
                        if depth >= 2:
                            return 'list_shape'
                        why = check(k, langs, inside, depth + 1)
                        if why:
                            return why
                    elif is_elem(k) and T_(k) not in ('Span', 'Link'):
                        return 'list_shape'
        return None

    last = max(E)
    for m in E:
        e = belem[m]
        L = top(e)
        if L is None:
            if _bm_type(e) != 'P':
                return None, None, 'list_items'
            continue
        if L.objgen in plain:
            continue
        if L.objgen in lists:
            lists[L.objgen]['blocks'].add(m)
            continue
        langs, inside = set(), []
        why = check(L, langs, inside)
        bl = {bidx[x.objgen] for x in inside if x.objgen in bidx}
        out_ = bl - Es
        if why is None and len(langs - {''}) > 1:
            why = 'list_languages'  # two languages in one list's chain
        if why is None and any(x < last and x not in apart for x in out_):
            why = 'list_outside_section'  # an item of it lies before or among others
        if why and L.objgen in FLAT_ORIG:  # a list the work order flattened that can't be taken apart: its
            plain.add(L.objgen)
            continue  #   paragraphs are rebuilt as paragraphs, as before (nothing refused for it)
        if why:
            return None, None, why
        extra |= out_
        lists[L.objgen] = {'L': L, 'first': min(bl | {m}), 'blocks': bl | {m}, 'lang': next(iter(langs - {''}), '')}
    return lists, extra, None


def _bm_units(belem, E, lists=None):
    """The content of paragraphs E, kid by kid in order: {'block', 'kid', 'chars', 'atomic', 'pg'}. An element kid (a Span, a
    Link), an annotation or a run drawn in a form moves whole (atomic); a page run may be cut (stage d). A list from
    _bm_lists gives its items' Lbl and LBody content (a paragraph inside an LBody opened, a nested list taken item by
    item), all under its first paragraph, with 'anchor': the outermost L (the rebuilt paragraphs take its place). 'in': the
    element the kid stands in."""
    units, done, lst_of = [], set(), {}
    for li in (lists or {}).values():
        for m in li['blocks']:
            lst_of[m] = li
    bidx = {e.objgen: i for i, e in enumerate(belem)}

    def unit(m, k, pg, el, anchor=None, orig=None):
        if is_elem(k):
            units.append(
                {
                    'block': m,
                    'kid': k,
                    'chars': elem_chars(k),
                    'atomic': True,
                    'pg': pg,
                    'in': el,
                    'anchor': anchor,
                    'orig': orig,
                }
            )
            return
        r = run_of(k, pg)
        units.append(
            {
                'block': m,
                'kid': k,
                'chars': RI.chars_at(*r) if r and r[0] else [],
                'atomic': r is None or r[1] is not None,
                'pg': pg,
                'in': el,
                'anchor': anchor,
                'orig': orig,
            }
        )

    def emit(L, li, top_):
        for it in kids(L):  # orig: the item's own paragraph (its LBody, or the first paragraph in it)
            body = next((p_ for p_ in kids(it) if is_elem(p_) and _bm_listtype(p_) == 'LBody'), None)
            orig = (
                None
                if body is None
                else bidx.get(
                    body.objgen, next((bidx[k.objgen] for k in kids(body) if is_elem(k) and k.objgen in bidx), None)
                )
            )
            for part in kids(it):
                ppg = eff_pg.get(part.objgen) or eff_pg.get(it.objgen) or eff_pg.get(L.objgen)
                for k in kids(part):
                    if is_elem(k) and _bm_listtype(k) == 'P':
                        for k2 in kids(k):
                            unit(li['first'], k2, eff_pg.get(k.objgen) or ppg, k, top_, orig)
                    elif is_elem(k) and _bm_listtype(k) == 'L':
                        emit(k, li, top_)
                    else:
                        unit(li['first'], k, ppg, part, top_, orig)

    for m in E:
        li = lst_of.get(m)
        if li is not None:
            if li['L'].objgen in done:
                continue
            done.add(li['L'].objgen)
            emit(li['L'], li, li['L'])
            continue
        e = belem[m]
        pg = eff_pg.get(e.objgen)
        for k in kids(e):
            unit(m, k, pg, e)
    return units


def _bm_printed(units, ents, grp):
    """The units' indexes with each new group's units in printed order (read_entries' 'order'; a unit with no characters
    after the unit before it) and every other unit where it was. One pass: each group's units gathered, then sorted."""
    members, pos, last = collections.defaultdict(list), {}, collections.defaultdict(lambda: -1.0)
    for u in range(len(units)):
        g_ = grp(u)
        if g_[0] != 'new':
            continue
        if g_[1] not in pos:
            pos[g_[1]] = {v: n for n, v in enumerate(ents[g_[1]].get('order') or [])}
        k = pos[g_[1]].get(u)
        last[g_] = float(k) if k is not None else last[g_] + 0.001
        members[g_].append((last[g_], u))
    out, placed = [], set()
    for u in range(len(units)):
        g_ = grp(u)
        if g_[0] != 'new':
            out.append(u)
            continue
        if g_ in placed:
            continue
        placed.add(g_)
        out += [v for _, v in sorted(members[g_])]
    return out


def _bm_in_columns(groups, ents, units, visual, parent):
    """The rebuilt entries that start on a page read top to bottom, column by column (read_entries' 'visual_pages'), in that
    printed order (#227: an auto-tagger's paragraphs cut across the columns left the right column's entry before the left
    one's last). Only the entries change places among themselves, under one parent; every old paragraph stays where it was."""
    slots = collections.defaultdict(list)
    for i, (g_, m) in enumerate(groups):
        if not visual or g_[0] != 'new':
            continue
        pg = next((c['pg'] for u in ents[g_[1]].get('order') or [] for c in units[u]['chars'] if c.get('pg')), None)
        par = parent(m)
        if pg in visual and isinstance(par, pikepdf.Dictionary):
            slots[pg, par.objgen].append(i)
    out = list(groups)
    for at in slots.values():
        for i, e_ in zip(at, sorted(groups[i][0][1] for i in at)):
            out[i] = (('new', e_), groups[i][1])
    return out


BM_KEPT = (
    collections.Counter()
)  # #220, check mode only: kept per-parent answers compared again, by answer, and direct-object parents


def _bm_left_out(apart, blocks, text):
    """The paragraphs of a bibliography that are no entries (#227: a note of prose at the head of a part, a list of names),
    as plan() told them: each by its page and opening text, for the record and for verify's own reading of the section."""
    return (
        {
            'left_out': [
                {'page': blocks[m].get('page'), 'starts': text(m)[:40], 'why': why} for m, why in sorted(apart.items())
            ]
        }
        if apart
        else {}
    )


def _bm_whole_notes(r, units, notes, belem):
    """read_entries' answer r, with each paragraph of notes (prose or names inside a list, set apart by plan()) that it cut at its
    lines put together again as one entry marked 'note' (#227). A note set flush left, or with only its first line set in, has its
    lines on the margin where entries start, so each line would become an entry of its own. A piece of an entry isn't one: its lines
    are turnovers, or what starts in it opens as an entry does."""
    ents, at = r['entries'], {belem[m].objgen: m for m in notes}
    us_of = collections.defaultdict(list)
    for u, un in enumerate(units):
        if un['in'].objgen in at and un['chars']:
            us_of[at[un['in'].objgen]].append(u)
    for m, us in us_of.items():
        mine = set(us)
        on = [e for e in ents if not mine.isdisjoint(e['order'])]
        starts = [
            backmatter.norm(GT([units[u]['chars'][k] for u, f, l in e['parts'] for k in range(f, l + 1)]))
            for e in on
            if e['order'][0] in mine
        ]
        no = sum(not backmatter.opens_entry(t) for t in starts)
        if 2 * no <= len(starts) or len(starts) == 1 and not starts[0][:1].islower():
            continue
        note = {
            'kind': 'entry',
            'lines': 1,
            'note': m,
            'parts': [(u, 0, len(units[u]['chars']) - 1) for u in us],  # one line: never too long
            'order': list(dict.fromkeys(u for e in on for u in e['order'] if u in mine)),
        }
        before = next(i for i, e in enumerate(ents) if e is on[0]) + (
            on[0]['order'][0] not in mine
        )  # its first line may have gone to the entry above it
        tangled = [ents[i] for i in r['tangled']]
        for e in on:
            e['parts'] = [x for x in e['parts'] if x[0] not in mine]
            e['order'] = [u for u in e['order'] if u not in mine]
        ents = [e for e in (*ents[:before], note, *ents[before:]) if e['parts']]
        r = {**r, 'entries': ents, 'tangled': [i for i, e in enumerate(ents) if any(e is x for x in tangled)]}
    return r


def _bm_rebuild(cands, blocks, belem, text, rheads):
    """Review 08 §3 A: the sections whose paragraphs don't follow the printed entries (an auto-tagger's), read again from
    their lines (backmatter.read_entries) and written as one paragraph per printed entry, the marked content moved, never
    changed. Every gate is checked, and the book planned again with the rebuilt paragraphs in place (plan() must then take
    the section), before anything is written. An entry whose run also holds another entry's text keeps its old paragraph,
    with that other entry (both listed); past REBUILD_REFUSED_MAX of the entries, the section stays as it was.
    Returns {'written': sections written, 'records': [...], 'failed': [...]}."""
    out = {'written': 0, 'records': [], 'failed': [], 'created': set()}
    todo, bmc = [], _bm_chars(belem)
    for cd in cands:
        rec = {'kind': cd['kind'], 'heading': text(cd['head']), 'page': blocks[cd['head']].get('page')}

        def fail(why, **kw):
            out['failed'].append({**rec, 'why': why, **kw})

        E = [m for m in cd['entries'] if blocks[m]['kind'] == 'entry']
        if not E:
            continue
        if cd['kind'] == 'index':  # a publisher-tagged index already carries Index tags: never rebuild it
            # #220: one answer per parent for this check (an auto-tagged index's paragraphs share one parent, often the
            # Document: each one read every kid of it again, 250 s on a scanned book). Nothing in this check loop writes
            # to the tag tree (the rebuilds are written after it, in the `for … in todo` loop), so a parent's answer
            # can't change while it is kept; the dict is new for each candidate all the same. A direct-object parent
            # (objgen (0, 0), which objgen can't tell apart) is never kept. Check mode (APPLY_TREE_CHECK=1) reads every
            # kept answer again and stops on a difference, as kids()' kept /K does.
            _par_idx = {}

            def _par_has_index(par_):
                return any(_bm_has_index(k) for k in kids(par_) if is_elem(k))

            def _in_idx(e_):
                cur_ = e_
                while isinstance(cur_, pikepdf.Dictionary) and cur_.objgen != st.objgen:
                    if mapped(S(cur_)) == 'Index':
                        return True
                    cur_ = parent_of.get(cur_.objgen)
                par_ = parent_of.get(e_.objgen)
                if not isinstance(par_, pikepdf.Dictionary):
                    return False
                if par_.objgen == (0, 0):
                    if run.TREE_CHECK:
                        BM_KEPT['direct'] += 1
                    return _par_has_index(par_)
                if par_.objgen not in _par_idx:
                    _par_idx[par_.objgen] = _par_has_index(par_)
                    if run.TREE_CHECK:
                        BM_KEPT['read_yes' if _par_idx[par_.objgen] else 'read_no'] += 1
                elif run.TREE_CHECK:
                    BM_KEPT['kept_yes' if _par_idx[par_.objgen] else 'kept_no'] += 1
                    if _par_idx[par_.objgen] != _par_has_index(par_):
                        _stale('a kept back-matter parent answer differs')
                return _par_idx[par_.objgen]

            if any(_in_idx(belem[m]) for m in E):
                continue
        apart = cd.get('apart') or {}
        lists, extra, why_ = _bm_lists(E, belem, apart)
        if why_:
            fail(why_)
            continue
        back = {
            m for m in extra if m in apart and m < max(E)
        }  # #227: set apart by plan(), but an item of a list of entries:
        #   read with them, and judged again below as part of what it belongs to
        if extra:
            E = sorted(set(E) | extra)  # a list's last items past the section's trim: taken in, judged by the re-plan
        if any(blocks[m].get('spoken') for m in E):
            fail('spoken_text')
            continue
        units = _bm_units(belem, E, lists)
        ah = cd['kind'] == 'bib' and any(
            blocks[m]['kind'] == 'head' and backmatter.AUTHOR_NAME.match(backmatter.norm(text(m)))
            for m in cd['members']
        )  # authors' names tagged as headings (Sample T3)
        rec.update(
            {
                **({'author_heads': True} if ah else {}),
                **_bm_left_out({m: w for m, w in apart.items() if m not in back}, blocks, text),
            }
        )
        r = backmatter.read_entries(cd['kind'], [u['chars'] for u in units], GT, author_heads=ah)
        if apart:
            r = _bm_whole_notes(r, units, extra & set(apart), belem)
        ents = r['entries']
        if not ents:
            fail('no_lines')
            continue
        uent = collections.defaultdict(set)
        for ei, e_ in enumerate(ents):
            for u, _, _ in e_['parts']:
                uent[u].add(ei)
        own = {u: min(es_) for u, es_ in uent.items()}
        last = {}  # a kid with no characters goes with its paragraph's previous kid, else its next
        for u, un in enumerate(units):
            if u in own:
                last[un['block']] = own[u]
            elif un['block'] in last:
                own[u] = last[un['block']]
        nxt_ = {}
        for u in range(len(units) - 1, -1, -1):
            un = units[u]
            if u in own:
                nxt_[un['block']] = own[u]
            else:
                own[u] = nxt_.get(un['block'], 'old')
        per_block = collections.defaultdict(set)
        for u, o in own.items():
            per_block[units[u]['block']].add(o)
        same = all(len(per_block[m]) == 1 for m in E) and len(set(own.values())) == len(E)
        if same:
            continue  # the paragraphs already are the printed entries: nothing to rebuild
        n_ent = sum(1 for e_ in ents if e_['kind'] == 'entry')
        if r['fit'] < backmatter.ALIGN_MIN:
            fail('lines_not_aligned', lines=r['lines'], fit=round(r['fit'], 3))
            continue
        lmax = backmatter.REBUILD_LINES_MAX_INDEX if cd['kind'] == 'index' else backmatter.REBUILD_LINES_MAX
        too_long = {ei for ei, e_ in enumerate(ents) if e_['kind'] == 'entry' and e_.get('longest', e_['lines']) > lmax}
        #   ^ an entry read longer than REBUILD_LINES_MAX lines (author-date: per work): its lines were misread (Sample T3: years
        #     the auto-tagger put in list labels away from their works); it keeps its old paragraphs, counted against the limit
        if len(too_long) > backmatter.REBUILD_REFUSED_MAX * len(ents):
            fail(
                'entry_too_long',
                lines=max(ents[ei].get('longest', ents[ei]['lines']) for ei in too_long),
                entries=len(too_long),
            )
            continue
        stay = set(r['tangled']) | too_long
        for u, es_ in uent.items():
            if len(es_) > 1:
                stay |= es_  # a run across an entry boundary: its entries keep their old paragraph
        ms_of = collections.defaultdict(
            set
        )  # an entry joining paragraphs of different languages, or of different kinds
        for u, o in own.items():
            if o != 'old':
                ms_of[o].add(units[u]['block'])
        lfirst = {
            li['first']: li for li in (lists or {}).values()
        }  # a dissolved list's content: paragraphs, in its language

        def lang_(m):
            return lfirst[m]['lang'] if m in lfirst else str(belem[m].get('/Lang', ''))

        def kind_(m):
            return 'P' if m in lfirst else S(belem[m])

        for ei, ms in ms_of.items():
            if len({lang_(m) for m in ms}) > 1 or len({kind_(m) for m in ms}) > 1:
                stay.add(ei)
        if len(stay) > backmatter.REBUILD_REFUSED_MAX * len(ents):
            fail('entries_cannot_move', entries=n_ent, cannot_move=len(stay))
            continue

        def grp(u):
            o = own[u]
            return ('old', units[u]['block']) if o == 'old' or o in stay else ('new', o)

        xonly = {
            ei
            for ei in range(len(ents))
            if extra and all(units[u].get('orig') in extra for u, es_ in uent.items() if ei in es_)
        }
        #   ^ entries made only of a list's items taken in from past the section: plain paragraphs if the re-plan leaves them out
        xonly |= {ei for ei, e_ in enumerate(ents) if 'note' in e_}
        for ei in (
            sorted(xonly) if back else ()
        ):  # one made of items set apart by plan(): prose or names once its lines are read
            was = {
                apart[m]
                for m in (
                    [ents[ei]['note']]
                    if 'note' in ents[ei]
                    else [units[u]['orig'] for u, es_ in uent.items() if ei in es_]
                )
                if m in back
            }  #   together too,
            if not was:
                continue  #   a plain paragraph, recorded for verify; else an entry like any other
            cs = [units[u]['chars'][k] for u, f, l in ents[ei]['parts'] for k in range(f, l + 1)]
            t_ = GT(cs)
            why = (
                'prose'
                if backmatter.prose_paragraph(t_)
                else 'names'
                if 'names' in was and backmatter.names_only(t_)
                else None
            )
            if why is None:
                xonly.discard(ei)
                continue
            rec.setdefault('left_out', []).append(
                {'page': next((c['pg'] for c in cs if c.get('pg')), None), 'starts': t_[:40], 'why': why}
            )
        if any(un.get('anchor') is not None and grp(u)[0] == 'old' for u, un in enumerate(units)):
            fail('list_cannot_move', entries=n_ent)
            continue  # a dissolved list leaves nothing behind
        groups, seen_ = [], set()
        for u in range(len(units)):
            g_ = grp(u)
            if g_ not in seen_:
                seen_.add(g_)
                groups.append((g_, units[u]['block']))
        groups = _bm_in_columns(
            groups,
            ents,
            units,
            r.get('visual_pages') or (),
            lambda m: parent_of.get((lfirst[m]['L'] if m in lfirst else belem[m]).objgen),
        )
        gchars = collections.defaultdict(list)
        for u in _bm_printed(units, ents, grp):
            un, g_ = units[u], grp(u)
            if g_[0] == 'new':
                gchars[g_] += [un['chars'][k] for uu, f, l in ents[g_[1]]['parts'] if uu == u for k in range(f, l + 1)]
            else:
                gchars[g_] += un['chars']
        Es = set(E)
        vb, vc, vg = [], [], {}  # the book planned again, the rebuilt paragraphs in place
        for i, b in enumerate(blocks):
            if i not in Es:
                vb.append(b)
                vc.append(None)
                continue
            for g_, m in groups:
                if m != i:
                    continue
                cs = gchars[g_]
                head_ = g_[0] == 'new' and ents[g_[1]]['kind'] == 'head'
                vb.append(
                    {
                        'kind': 'entry',
                        'level': None,
                        'style': 'P',
                        'custom': False,
                        'spoken': False,
                        'page': next((c['pg'] for c in cs if c.get('pg')), b.get('page')),
                        **(
                            {'nowrap': True}
                            if head_
                            else ({} if g_[0] == 'new' and g_[1] in xonly else {'rebuilt': True})
                        ),
                        **({'read': True} if g_[0] == 'new' and not head_ else {}),
                        **({'work': ents[g_[1]]['work']} if g_[0] == 'new' and 'work' in ents[g_[1]] else {}),
                    }
                )
                vc.append(cs)
                vg[len(vb) - 1] = g_
        vt, orig_of = {}, {id(b): i for i, b in enumerate(blocks)}

        def vtext(i, vb=vb, vc=vc, vt=vt, orig_of=orig_of):
            if vc[i] is None:
                return text(orig_of[id(vb[i])])
            if i not in vt:
                vt[i] = GT(vc[i])
            return vt[i]

        def vchars(i, vb=vb, vc=vc, orig_of=orig_of):
            return vc[i] if vc[i] is not None else bmc(orig_of[id(vb[i])])

        vpl = backmatter.plan(vb, len(pages), vtext, TOC_PAGES, chars=vchars, running=rheads)
        hit = next(
            (
                s_
                for s_ in vpl['sections']
                if s_['kind'] == cd['kind']
                and s_['heading'] == rec['heading']
                and (s_['pages'] or [None])[0] == rec['page']
            ),
            None,
        )
        if hit is None:
            why = next(
                (
                    r_['why']
                    for r_ in vpl['refused']
                    if r_['kind'] == cd['kind'] and r_['heading'] == rec['heading'] and r_['page'] == rec['page']
                ),
                'not_taken',
            )
            fail('still_refused', refused=why, entries=n_ent)
            continue
        mine = {i for i, b in enumerate(vb) if b.get('rebuilt') and vc[i] is not None}
        took = set(
            hit['wrap'] if cd['kind'] == 'bib' else hit['members']
        )  # a bibliography: the entries that get a BibEntry
        left = mine - took  # a rebuilt paragraph left untagged: allowed only after the section's last
        if (
            left
            and cd['kind'] == 'bib'
            and took
            and min(left) > max(took)
            and all(backmatter.bio_like(vtext(i)) for i in left)
        ):
            xonly = xonly | {vg[i][1] for i in left if vg[i][0] == 'new'}
            left = set()  #   entry, reading as a contributor's note
        nt = [
            {
                'page': vb[i].get('page'),
                'chars': len(vtext(i)),
                'starts': vtext(i)[:40],
                'why': 'outside_section'
                if i not in hit['members']
                else ('too_long' if len(backmatter.norm(vtext(i))) > backmatter.BIB_LONG else 'too_short')
                if not backmatter.wrappable(vtext(i), vb[i].get('work'))
                else 'before_first_citation'
                if i < min(took or [i + 1])
                else 'not_lined_up',
            }
            for i in sorted(left)
        ]
        if left and len(left) + len(stay) <= backmatter.REBUILD_REFUSED_MAX * len(
            ents
        ):  # a few the re-plan leaves out (a
            rec.update(not_tagged=len(left), not_tagged_entries=nt)
            left = set()  #   subheading, a year alone): plain
            #   paragraphs, counted with the entries not moved under the same 10%
        if left:  # every rebuilt entry tagged in the section planned again, or nothing is written
            fail('section_cut', entries=n_ent, taken=len(mine & took), not_tagged=nt[:5])
            continue
        stay_e = [
            ei for ei in sorted(stay) if ents[ei]['kind'] == 'entry'
        ]  # review 10 F5: each entry not moved, by page and opening
        if stay_e:  #   text, so verify can match the ones it finds loose

            def ech(ei):
                return [units[u]['chars'][k] for u, f, l in ents[ei]['parts'] for k in range(f, l + 1)]

            rec['cannot_move_entries'] = [
                {'page': next((c['pg'] for c in ech(ei) if c.get('pg')), None), 'starts': GT(ech(ei))[:40]}
                for ei in stay_e
            ]
        why_f = stm_refusal(
            [
                units[u]['kid']
                for u in range(len(units))
                if grp(u)[0] == 'new' and isinstance(units[u]['kid'], pikepdf.Dictionary)
            ]
        )
        if why_f:
            fail('stm_refusal', form=why_f, entries=n_ent)
            continue  # review 10 F2: a moved form run whose index entry
            #   can't be set (a shared form, no /StructParents), checked before any write

        def plain(m):  # a paragraph set apart that stays one: not a piece of an entry read with it (a list's last item)
            us = [u for u, un in enumerate(units) if (un['block'] if un.get('orig') is None else un['orig']) == m]
            return not us or any(grp(u)[0] == 'old' or grp(u)[1] in xonly for u in us)

        told = {m: w for m, w in apart.items() if m not in back}
        late = rec.pop('left_out', [])[len(told) :]  # those of back, judged above
        if said := _bm_left_out({m: w for m, w in told.items() if plain(m)}, blocks, text).get('left_out', []) + late:
            rec['left_out'] = said
        todo.append((cd, rec, E, units, ents, own, stay, groups, n_ent, r, lists, xonly, gchars))
    for (
        cd,
        rec,
        E,
        units,
        ents,
        own,
        stay,
        groups,
        n_ent,
        r,
        lists,
        xonly,
        gchars,
    ) in todo:  # every check made: now the writes

        def grp(u):
            o = own[u]
            return ('old', units[u]['block']) if o == 'old' or o in stay else ('new', o)

        newp, us_of, keep_of = {}, collections.defaultdict(list), collections.defaultdict(list)
        for u in _bm_printed(units, ents, grp):  # a rebuilt paragraph's runs in printed order (an OCR layer may write a
            g_ = grp(u)
            us_of[g_].append(u)  #   work's year after its text: Sample T3); an old one's as they were
            if g_[0] == 'old':
                keep_of[units[u]['block']].append(units[u]['kid'])
        for g_, m in groups:
            if g_[0] != 'new':
                continue
            us = us_of[g_]
            old = units[us[0]].get('anchor') or belem[units[us[0]]['block']]
            par = parent_of.get(old.objgen)
            ks = []
            for u in us:
                k = units[u]['kid']
                if isinstance(k, int):
                    k = mcr(units[u].get('pg') or eff_pg.get(belem[units[u]['block']].objgen), k)
                ks.append(k)
            pg0 = next((c['pg'] for u in us for c in units[u]['chars'] if c.get('pg')), eff_pg.get(old.objgen))
            for u, k in zip(us, ks):  # a kid (run, annotation, tag) with no page of its own took its old paragraph's:
                upg = units[u].get(
                    'pg'
                )  #   under a paragraph set on another page (an entry carried over a page), it gets its page
                if isinstance(k, pikepdf.Dictionary) and '/Pg' not in k and upg and upg != pg0:
                    tree_set(k, '/Pg', pages[upg - 1].obj)
                #   ^ Sample T14: runs drawn in page 227's form, moved under a paragraph of page 226, read as page 226's
            np_ = new_elem('P', par, ks, pg=pg0, **({'Lang': old.Lang} if '/Lang' in old else {}))
            for k in ks:
                if is_elem(k):
                    tree_set(k, '/P', np_)
            point_at(np_, [k for k in ks if not is_elem(k)], pg0)
            newp[g_] = np_
            out['created'].add(np_.objgen)
            if ents[g_[1]]['kind'] == 'head':
                BM_NOWRAP.add(np_.objgen)
            elif g_[1] not in xonly:
                BM_REBUILT.add(np_.objgen)
            if ents[g_[1]]['kind'] != 'head':
                BM_READ.add(np_.objgen)
            if 'work' in ents[g_[1]]:
                BM_WORK[np_.objgen] = (ents[g_[1]]['work'], _bm_letters(gchars[g_]))
        repl_of = collections.defaultdict(list)
        for g_, mm in groups:
            repl_of[mm].append(g_)
        lst_of = {m: li for li in lists.values() for m in li['blocks']}
        for m in dict.fromkeys(E):
            li = lst_of.get(m)
            if li is not None and m != li['first']:
                continue  # a dissolved list: replaced once, at its first paragraph
            e = li['L'] if li is not None else belem[m]
            par = parent_of.get(e.objgen)
            keep = keep_of.get(m, []) if li is None else []
            repl = [newp[g_] if g_[0] == 'new' else e for g_ in repl_of[m]]
            if keep:
                set_kids(e, keep)
                BM_REBUILT.add(e.objgen)  # an old paragraph left holding entries that couldn't move
            lk = kids(par)
            eg = e.objgen  # #220: the object number first, is_elem only on a match (same answer)
            pos = next(i for i, k in enumerate(lk) if getattr(k, 'objgen', None) == eg and is_elem(k))
            set_kids(par, lk[:pos] + repl + lk[pos + 1 :])
        out['written'] += 1
        out['records'].append(
            {
                **rec,
                'paragraphs': len(E),
                'entries': n_ent,
                'subheadings': sum(1 for e_ in ents if e_['kind'] == 'head'),
                'lines': r['lines'],
                'fit': round(r['fit'], 3),
                **({'cannot_move': len(stay)} if stay else {}),
                **({'lists_dissolved': len(lists)} if lists else {}),
                **({'layout': r['layout']} if r.get('layout') else {}),
                **({'visual_pages': r['visual_pages']} if r.get('visual_pages') else {}),
            }
        )
    return out


def _bm_chars(belem):
    """chars(i) for backmatter.plan: a paragraph's characters, with its list item's label in front when it is an LBody (or
    the first paragraph inside one): the line-up check reads the lines as printed, so a numbered list whose turnovers sit
    under the text (Sample T1: "(1) T. Eichten, …") lines up instead of reading each first line as indented."""

    def lbl(e):
        body = e if _bm_type(e) == 'LBody' else parent_of.get(e.objgen)
        if not isinstance(body, pikepdf.Dictionary) or _bm_type(body) != 'LBody':
            return []
        first = next((k for k in kids(body) if is_elem(k)), None)
        if body is not e and (first is None or first.objgen != e.objgen):
            return []  # not the LBody's first paragraph
        li = parent_of.get(body.objgen)
        if not isinstance(li, pikepdf.Dictionary) or _bm_type(li) != 'LI':
            return []
        out_ = []
        for k in kids(li):
            if is_elem(k) and k.objgen == body.objgen:
                break
            if is_elem(k) and _bm_type(k) == 'Lbl':
                out_ += elem_chars(k)
        return out_

    return lambda i: lbl(belem[i]) + elem_chars(belem[i])


# ================================================================== #227: contents pages built from their printed lines (lib/contents)
# op_toc makes whole tags into entries, so a contents page that an auto-tagger read as lists or many-line paragraphs gets no
# contents tags, or items holding several entries. Here each such page is read from its printed lines and written again as TOC >
# TOCI > Reference: the marked content is moved, never changed, and the page looks the same. Every check comes before the first
# write; a page that fails one keeps its tags and is listed for a person. APPLY_CONTENTS=off turns the step off.
CT_STEP = os.environ.get('APPLY_CONTENTS', '') != 'off'
CT_CHAIN = {
    'TOC',
    'TOCI',
    'Reference',
    'L',
    'LI',
    'Lbl',
    'LBody',
    'P',
}  # tags taken apart; what stands in them moves whole
CT_INLINE = {'Span', 'Link', 'Reference', 'Quote', 'Code'}
CT_SPOKEN = ('/ActualText', '/Alt', '/E')
CT_SAID = 120  # an item named in the report: its text is cut after this many characters


def _ct_holder(n):
    t = _bm_listtype(n)
    return t in BM_HOLDERS and n.objgen not in FLAT_ORIG and not (t == 'Div' and any(not is_elem(x) for x in kids(n)))


def _ct_blocks(e, out, lang, spoken):
    """The document's blocks in reading order: {'e': tag, 'par': its parent, 'kind', 'lang', 'spoken'}. kind: 'chain' (can be
    taken apart) or 'other' (a heading, a figure, a table: left where it is, and a boundary between two parts of a contents
    page). lang: the language the tags around it give it; spoken: one of those tags carries spoken text, alt text or an expansion."""
    for k in kids(e):
        if not is_elem(k):
            continue
        if _ct_holder(k):
            _ct_blocks(k, out, str(k.get('/Lang', '')) or lang, spoken or any(x in k for x in CT_SPOKEN))
            continue
        out.append(
            {
                'e': k,
                'par': e,
                'kind': 'chain' if _bm_listtype(k) in ('TOC', 'L', 'P') else 'other',
                'lang': lang,
                'spoken': spoken,
            }
        )
    return out


def _ct_units(top):
    """The content of one block, kid by kid: ([{'kid', 'chars', 'pg', 'page', 'item', 'lang'}], the tags taken apart, None) or
    (None, None, why). item: the number of the block's own child it stands in (a list's item), so that a list can keep the items
    of another page; lang: a language set inside the block."""
    units, tags, why = [], [], []

    def go(n, pg, lang, item, depth):
        if depth > 12 or any(k in n for k in CT_SPOKEN):
            why.append('spoken_text')
            return
        pg = eff_pg.get(n.objgen) or pg
        lang = str(n.get('/Lang', '')) or lang
        tags.append(n)
        for j, k in enumerate(kids(n)):
            it = j if depth == 0 and S(top) != 'P' else item
            if is_elem(k) and _bm_listtype(k) in CT_CHAIN:
                go(k, pg, lang, it, depth + 1)
                continue
            if is_elem(k):
                if _bm_listtype(k) not in CT_INLINE:
                    why.append('holds_other_tags')
                    return
                cs = elem_chars(k)
                page = next((c['pg'] for c in cs if c.get('pg')), eff_pg.get(k.objgen) or pg)
            else:
                r = run_of(k, pg)
                cs = RI.chars_at(*r) if r and r[0] else []
                page = r[0] if r and r[0] else pg
            units.append({'kid': k, 'chars': cs, 'pg': pg, 'page': page, 'item': it, 'lang': lang})

    go(top, eff_pg.get(top.objgen), '', 0, 0)
    return (None, None, why[0]) if why else (units, tags, None)


def _ct_top_line(p):
    """The page's first printed line with words, whether it is tagged or hidden as a running head: "INDEX" names the page either way."""
    cs = [{**c, 'pg': p} for c in PL.pages[p - 1].chars]
    for l in contents.rows([cs]):
        t = ' '.join(GT(backmatter.line_chars(l, [cs])).split())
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


def fix_contents():
    out = log['contents'] = {'built': [], 'refused': []}
    if not CT_STEP:
        out['off'] = True
        return
    if run.DOC is None:
        return
    page_no = lambda p: isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= len(pages)
    pr = (wo.get('toc') or {}).get('pages') if isinstance(wo.get('toc'), dict) else None
    want = {p for p in TOC_PAGES if page_no(p)}
    if (
        isinstance(pr, list)
        and len(pr) == 2
        and all(page_no(p) for p in pr)
        and 0 <= pr[1] - pr[0] < contents.PAGES_MAX
    ):
        want |= set(range(pr[0], pr[1] + 1))
    if not want:
        return
    if len(want) > contents.PAGES_MAX or len(pages) >= 20 and len(want) > max(10, len(pages) // 4):
        out['refused'] = [{'page': p, 'why': 'too_many_pages'} for p in sorted(want)]
        return
    between = {
        p for p in range(1, len(pages) + 1) if p not in want and p - 1 in want and p + 1 in want
    }  # a page left out of the middle
    reindex()
    lang0, blocks, on = (
        str(run.DOC.get('/Lang', '')) or str(pdf.Root.get('/Lang', '')),
        [],
        collections.defaultdict(list),
    )  # on: page -> the numbers of its blocks, in reading order
    for b in _ct_blocks(run.DOC, [], lang0, any(k in run.DOC for k in CT_SPOKEN)):
        e = b['e']
        ps = pp(e) & (want | between)
        if not ps:
            continue
        b.update(
            units=[], tags=[], why='spoken_text' if b['spoken'] else None, made=e.objgen in TOC_MADE - TOC_LISTS
        )  # a contents list made of a list is read again like the list it was
        if S(e) == 'TOC' and e.objgen not in TOC_MADE:
            b['kind'], b['why'] = 'other', 'own_contents'  # the publisher's, or another tool's
        elif b['kind'] == 'chain':
            us, tags, why = _ct_units(e)
            b['why'] = b['why'] or why
            if us is not None:
                b['units'], b['tags'] = us, tags
                ps = {u['page'] for u in us} & (want | between)
        blocks.append(b)
        for p in ps:
            on[p].append(len(blocks) - 1)
    plan, refused, stands, nums, after, under = (
        {},
        {},
        set(),
        {},
        None,
        (),
    )  # stands: op_toc's result is kept; nums: a page's own page numbers; under: the names under the titles of the page before

    def has(bi, p):
        return [u for u in blocks[bi]['units'] if u['page'] == p]

    for p in sorted(want | between):
        bs = on.get(p, [])
        bad = [blocks[i]['why'] for i in bs if blocks[i]['why']]
        if 'own_contents' in bad:
            continue
        if p >= INDEX_FROM or p in NOTES:
            refused[p] = {'why': 'index_start' if p >= INDEX_FROM else 'notes_pages'}
            continue
        if bad:
            refused[p] = {'why': bad[0]}
            continue
        segs, cur, heads = [], [], [(_ct_top_line(p), 0)]  # [[(block, unit)]]: the page's content between its headings
        for i in bs:
            if blocks[i]['kind'] == 'other':
                if cur:
                    segs.append(cur)
                cur = []
                if _bm_type(blocks[i]['e']) in BM_HEADS:
                    heads.append((' '.join(elem_gaptext(blocks[i]['e']).split()), len(segs)))
            else:
                cur += [(i, u) for u in has(i, p)]
        if cur:
            segs.append(cur)
        r = contents.read_page(
            [[[c for c in u['chars'] if c.get('pg') == p] for _, u in s] for s in segs],
            len(pages),
            GT,
            after == p - 1,
            heads,
            p,
            before := under if after == p - 1 else (),
        )
        if 'why' in r:
            refused[p] = {k: r[k] for k in ('why', 'kind', 'entries', 'items', 'lines') if k in r}
            continue
        nums[p], under = r['numbers'], r['under']
        made = [i for i in bs if blocks[i]['made']]
        if made:  # op_toc's own result stands when each of its items holds one entry
            held = {id(u) for i in made for u in has(i, p)}
            loose = sum(
                1
                for si, s in enumerate(r['segments'])
                for it in s
                if it['kind'] == 'entry' and not any(id(segs[si][u][1]) in held for u in it['parts'])
            )
            crowd = structrows.crowded(
                [((i, u['item']), p, c) for i in made for u in has(i, p) for c in u['chars']], len(pages)
            )
            if not crowd and loose < contents.ENTRIES_MIN:
                stands.add(p)
                after = p
                continue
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
            tongue = lambda u: (us[u][1]['lang'] or blocks[us[u][0]]['lang']).lower()
            leads = _ct_leads(s, us, blocks)  # an item in two languages, or one that would move under another language
            if leads is None or any(
                len({(blocks[us[u][0]]['lang'].lower(), tongue(u)) for u in it['order']}) > 1 for it in s
            ):
                why = 'mixed_languages'
                break
            if stm_refusal([u['kid'] for _, u in us if isinstance(u['kid'], pikepdf.Dictionary)]):
                why = 'form_content'
                break
            got += [{'item': it, 'us': [us[u] for u in it['order']], 'at': bi, 'seg': si} for it, bi in zip(s, leads)]
        if why:
            refused[p] = {'why': why, 'entries': r['entries'], **x}
            continue
        plan[p] = {'r': r, 'got': got, 'heads': heads, 'after': after == p - 1, 'under': [list(x) for x in before]}
        after = p

    def leave(p, why):
        refused[p] = {'why': why, 'entries': plan.pop(p)['r']['entries']}

    refs, _, dests, _ = _reference_map() if plan else ({}, None, set(), None)
    named = _ids_named() if plan else {}

    def going():  # the tags that are taken apart whole: a list that says it goes on from another names nothing once both go
        return {
            n.objgen for b in blocks if b['units'] and all(u['page'] in plan for u in b['units']) for n in b['tags']
        }

    def named_by(
        n, gone
    ):  # by a bookmark, a tag that stays or a destination: it must stay (the ParentTree follows by itself)
        i = bytes(n.ID) if '/ID' in n else None
        return (
            i is not None
            and (i in dests or bool(named.get(i, set()) - gone))
            or any(not x.startswith('ParentTree') for x in refs.get(n.objgen, ()))
        )

    # a page between two others goes with them; and a list or paragraph that also stands on a page not built: the list keeps that
    # page's items, at its start or end, anything else refuses the page. One page refused can refuse the next: until none is
    def left_out():
        for p in sorted(plan):
            near = [q in plan or q in stands for q in (p - 1, p + 1)]
            if p in between and not (all(near) and contents.carries_on(nums[p], nums[p - 1], nums[p + 1])):
                return [p], 'not_carrying_on'
            if not near[0] and plan[p]['r']['entries'] < contents.ENTRIES_MIN:
                return [p], 'few_entries'
        gone = going()
        for b in blocks:
            mine = {u['page'] for u in b['units']} & set(plan)
            if not mine:
                continue
            if any(named_by(n, gone) for n in b['tags']):
                return sorted(mine), 'named_elsewhere'
            by = collections.defaultdict(set)
            for u in b['units']:
                by[u['item']].add(u['page'] in plan)
            flags = [min(v) for _, v in sorted(by.items())]
            if any(len(v) > 1 for v in by.values()) or sum(a != c for a, c in zip(flags, flags[1:])) > 1:
                return sorted(mine), 'shared_tag'
        return [], None

    ps, why = left_out()
    while ps:
        for p in ps:
            leave(p, why)
        ps, why = left_out()
    gone = going()
    new, at = set(), collections.defaultdict(list)  # at: block -> the new tags that take its place, in order
    for p in sorted(plan):
        for g in plan[p]['got']:
            us, par = g['us'], blocks[g['at']]['par']
            ks = []
            pg0 = next((c['pg'] for _, u in us for c in u['chars'] if c.get('pg')), p)
            for _, u in us:
                k = u['kid']
                if isinstance(k, int):
                    k = mcr(u['pg'], k)
                elif '/Pg' not in k and u['pg'] and u['pg'] != pg0:
                    tree_set(k, '/Pg', pages[u['pg'] - 1].obj)
                ks.append(k)
            lang = next((u['lang'] for _, u in us if u['lang']), '')
            ex = {'Lang': pikepdf.String(lang)} if lang else {}  # set inside the block: kept on the item
            if g['item']['kind'] == 'keep':
                el = hold = new_elem('P', par, ks, pg=pg0, **ex)
            else:
                el = new_elem('TOCI', par, [], pg=pg0, **ex)
                hold = new_elem('Reference', el, ks, pg=pg0)
                set_kids(el, [hold])
                new.add(hold.objgen)
            for k in ks:
                if is_elem(k):
                    tree_set(k, '/P', hold)
            point_at(hold, [k for k in ks if not is_elem(k)], pg0)
            new.add(el.objgen)
            at[g['at']].append(el)
    pars = {}
    for bi, b in enumerate(blocks):
        if not any(u['page'] in plan for u in b['units']):
            continue
        e, par = b['e'], b['par']
        here = []
        pars[par.objgen] = par
        for el in at.get(bi, []):  # entries side by side stand in one TOC; a page number or running head stays out
            if S(el) == 'P':
                here.append(el)
                continue
            if not (here and S(here[-1]) == 'TOC'):
                here.append(new_elem('TOC', par, [], pg=pidx[el.Pg.objgen]))
                new.add(here[-1].objgen)
            tree_set(el, '/P', here[-1])
            set_kids(here[-1], kids(here[-1]) + [el])
        stay = {u['item'] for u in b['units'] if u['page'] not in plan}
        if stay:
            first_ = min(u['item'] for u in b['units'] if u['page'] in plan) > max(stay)
            set_kids(e, [k for j, k in enumerate(kids(e)) if j in stay])
            here = [e] + here if first_ else here + [e]
        lk = kids(par)
        pos = next(i for i, k in enumerate(lk) if is_elem(k) and k.objgen == e.objgen)
        set_kids(par, lk[:pos] + here + lk[pos + 1 :])
    for par in pars.values():  # contents that go on from one page to the next, side by side: one TOC
        lk, res = kids(par), []
        for k in lk:
            if (
                res
                and is_elem(k)
                and k.objgen in new
                and S(k) == 'TOC'
                and is_elem(res[-1])
                and res[-1].objgen in new
                and S(res[-1]) == 'TOC'
            ):
                for t in kids(k):
                    tree_set(t, '/P', res[-1])
                set_kids(res[-1], kids(res[-1]) + kids(k))
            else:
                res.append(k)
        if len(res) != len(lk):
            set_kids(par, res)
        while (
            not kids(par) and _bm_type(par) in BM_HOLDERS and par.objgen != run.DOC.objgen and not named_by(par, gone)
        ):  # its whole content moved to the entries before it
            up = parent_of[par.objgen]
            set_kids(up, without(kids(up), par))
            par = up  #   fix_index drops its ID, if it had one
    if plan:
        reindex()
        _bm_refresh_parents(new)
    said = lambda t: t if len(t) <= CT_SAID else t[:CT_SAID].rstrip() + '…'
    in_list = contentsheads.in_lists(
        [(p, plan[p]['heads'], [(g['seg'], g['item']) for g in plan[p]['got']]) for p in sorted(plan)]
    )
    for p in sorted(plan):
        its = [g['item'] for g in plan[p]['got'] if g['item']['kind'] != 'keep']
        n = sum(i['kind'] == 'entry' for i in its)
        out['built'].append(
            {
                'page': p,
                'entries': n,
                'no_number': [said(i['text']) for i in its if i['kind'] == 'heading'],
                'unread': [said(i['text']) for i in its if i['unread']],
                'layout': plan[p]['r']['layout'],
                **{k: True for k, on_ in (('after', plan[p]['after']), ('between', p in between)) if on_},
                **(
                    {'near': near}
                    if (near := [{'line': said(t), 'with': said(i['text'])} for i in its for t in i.get('near', [])])
                    else {}
                ),
                **({'under': plan[p]['under']} if plan[p]['under'] else {}),
            }
        )
        ok('contents: entries built from the printed lines', n)
        CT_ITEMS.extend(
            {
                'page': p,
                'text': g['item']['text'],
                'number': g['item']['number'],
                'unread': bool(g['item']['unread']),
                'starts': g['item']['starts'],
                'in_list': id(g['item']) in in_list,
                'x': min(float(c['x0']) for _, u in g['us'] for c in u['chars'] if c['text'].strip()),
            }
            for g in plan[p]['got']
            if g['item']['kind'] != 'keep'
        )
    out['refused'] = [
        {'page': p, **x, **({'between': True} if p in between else {})}
        for p, x in sorted(refused.items())
        if not (p in between and x['why'] == 'no_lines')
    ]


CT_ITEMS = []  # the entries built above, for the next step
CT_HEADS = os.environ.get('APPLY_CONTENTS_HEADS', '') != 'off'


def fix_contents_heads():
    """#227 (224b H-2): a paragraph that is a title the contents page names, on the page the entry points to, becomes a heading, in a
    book tagged at intake (lib/contentsheads.py). What the AI or a person decided stands: a tag whose type the work order sets, by
    itself or by its style, one whose text is in a table a person made, or one whose change a person turned down (225r C4). A list it took apart
    ("flatten") was judged to be no list, which leaves open what its line is."""
    if ROLE != 'intake' or not CT_HEADS or not CT_ITEMS:
        return
    ai = ai_order()
    if not ai:
        return  # reviewed, and what the person turned down isn't known
    said = (
        {obj(it['obj']).objgen for o in (wo, ai) for it in o.get('retype') or []}
        | group_lines()
        | IN_TABLE
        | RESTORED_OG
    )
    styles = {*(wo.get('rolemap') or {}), *(ai.get('rolemap') or {})}
    reindex()
    lines, els, plain = (
        [],
        [],
        {run.DOC.objgen},
    )  # plain: the document, its sections, and Divs: a paragraph anywhere else is part of something
    for e, par in all_elems():
        t = _bm_type(e)
        og = e.objgen
        inside = isinstance(par, pikepdf.Dictionary) and par.objgen in plain
        if inside and (is_container(e) or t == 'Div') and '/ActualText' not in e and '/Alt' not in e:
            plain.add(og)
        if t not in BM_HEADS and t != 'P':
            continue
        cs = [c for c in elem_chars(e) if c['text'].strip()]
        if not cs:
            continue
        pg = eff_pg.get(og) or cs[0].get('pg')
        short = len(cs) <= contentsheads.LINE_MAX
        lines.append(
            {
                'page': pg,
                'text': elem_gaptext(e) if short else '',
                'level': (BM_HEADS[t] or 0) if t in BM_HEADS else None,
                'at': min(c['top'] for c in cs) - PL.pages[pg - 1].vis[1] if pg else 0,
                'free': bool(pg)
                and inside
                and og not in said
                and S(e) not in styles
                and '/ActualText' not in e
                and '/Alt' not in e
                and not any(is_elem(k) and _bm_type(k) not in CT_INLINE for k in kids(e)),
            }
        )
        els.append(e)
    r = contentsheads.plan(CT_ITEMS, lines, lambda p: _ct_top_line(p) if 1 <= p <= len(pages) else '', HEADS_AT)

    def told(i):
        og = els[i].objgen
        return {
            **({'obj': f'{og[0]} {og[1]}'} if og in INPUT_TAGS else {}),
            'page': lines[i]['page'],
            'text': excerpt(lines[i]['text']),
        }

    log['contents_heads'] = {
        **r,
        'made': [{**told(i), 'to': f'H{n}'} for i, n in r['made']],
        'level': [told(i) for i in r['level']],
    }
    for i, row in zip(
        [*(i for i, _ in r['made']), *r['level']], [*log['contents_heads']['made'], *log['contents_heads']['level']]
    ):
        RULE_ROWS.append({'step': 'contents_heads', 'row': row, 'el': els[i], 'was': S(els[i])})
        if 'obj' not in row and (b_ := box_of(els[i], row['page'])):
            row['y'] = round(b_[1] - PL.pages[row['page'] - 1].vis[1], 1)  # how it is found again
    for i, n in r['made']:
        els[i].S = pikepdf.Name(f'/H{n}')
        ok('heading: a title that the contents page names')
    if not r['made']:
        return
    reindex()
    _bm_refresh_parents({els[i].objgen for i, _ in r['made']})
    fix_outline()


def heading_list():
    """#227 (283): every heading of the result in reading order, and each line that a rule named, heading or not (lib/headlist.py)."""
    reindex()
    rs = ruleheads.rows(log)
    hits = ruleheads.match([x['row'] | {'step': x['step']} for x in RULE_ROWS], rs)
    mine = {RULE_ROWS[i]['el'].objgen: rs[n] for n, i in hits.items()}
    out = []
    of = {
        h.objgen: p for p, h in SPLIT_HEADS.items()
    }  # F4a: a heading separated from its text goes by its paragraph's number, as the choice does
    for e, _ in all_elems():
        now, r = mapped(S(e)), mine.get(e.objgen)
        if r is None and not re.fullmatch('H[1-6]', now):
            continue
        pg = next((p for p, _s, _m in desc_runs(e, eff_pg.get(e.objgen))), eff_pg.get(e.objgen))
        og = of.get(e.objgen, e.objgen)
        x = headlist.entry(
            pg,
            elem_gaptext(e),
            S(e),
            now,
            f'{og[0]} {og[1]}' if og in INPUT_TAGS else None,
            *((r['id'], r['now']) if r else ()),
        )
        if r and pg and (b := box_of(e, pg)):
            x.update(
                box=[round(v, 1) for v in b], vis=[round(v, 1) for v in PL.pages[pg - 1].vis]
            )  # where the page's picture shows it
        out.append(x)
    return out


def fix_rule_headings():
    """#227 (259): what a person chose for a heading that the two steps above added or changed ("Not a Heading", "Change Level"; lib/ruleheads.py).
    It comes after both, so that every other heading of theirs stays as it was. A decided one leaves their lists, which hold what is still to
    check. A choice about a heading the rules didn't touch this time changes nothing, and the log says so."""
    spec = wo.get('rule_headings') or []
    if not spec:
        return
    res = log['rule_headings'] = {'done': [], 'left': []}
    hits = ruleheads.match([x['row'] | {'step': x['step']} for x in RULE_ROWS], spec)
    touched = set()
    for n, it in enumerate(spec):
        said = {k: it[k] for k in (*ruleheads.SPEC, 'by', 'on') if it.get(k) is not None}

        def left(why):
            reject(f'rule_headings {it.get("text") or it.get("id")}', why)
            res['left'].append({**said, 'why': why})

        if n not in hits:
            left('the rule did not add or change this heading this time, so there was nothing to decide')
            continue
        x = RULE_ROWS[hits[n]]
        e, row = x['el'], x['row']
        to = it.get('type')
        if to != 'P' and not re.fullmatch('H[1-6]', str(to)):
            left('not a heading level')
            continue
        if mapped(S(e)) != (row.get('to') or 'P'):
            left('another step changed this tag afterwards')
            continue
        new = x['was'] if to == 'P' else to
        if S(e) != new:
            e.S = pikepdf.Name('/' + new)
            touched.add(e.objgen)
        ok("heading: a rule's heading decided by a person")
        res['done'].append(
            {**said, **{k: row[k] for k in ('obj', 'page', 'text', 'like') if k in row}, 'was': row.get('to'), 'to': to}
        )
        rows = (
            log['missed_h1']
            if x['step'] == 'missed_h1'
            else log['contents_heads']['made' if row.get('to') else 'level']
        )
        rows[:] = [r for r in rows if r is not row]
    if touched:
        reindex()
        _bm_refresh_parents(touched)
        fix_outline()


def fix_backmatter():
    import time

    t0 = time.time()
    if not BM_STEP:
        log['backmatter'] = {'off': True}
        return
    if run.DOC is None:
        return
    blocks, belem, rheads, text = _bm_collect()
    pl = backmatter.plan(blocks, len(pages), text, TOC_PAGES, chars=_bm_chars(belem), running=rheads)
    rb = (
        _bm_rebuild(pl.pop('rebuild', []), blocks, belem, text, rheads)
        if BM_REBUILD
        else {'written': 0, 'records': [], 'failed': [], 'created': set()}
    )
    if rb['written']:  # planned again on the rebuilt paragraphs, then tagged as any section
        blocks, belem, rheads, text = _bm_collect()
        pl = backmatter.plan(blocks, len(pages), text, TOC_PAGES, chars=_bm_chars(belem), running=rheads)
    pl.pop('rebuild', None)
    for r_ in rb['records']:  # the section's pages as planned again: where verify reads the lines
        s_ = next(
            (
                s_
                for s_ in pl['sections']
                if (s_['kind'], s_['heading'], (s_['pages'] or [None])[0]) == (r_['kind'], r_['heading'], r_['page'])
            ),
            None,
        )
        r_['pages'] = s_['pages'] if s_ else None
    for f_ in rb['failed']:  # a rebuild tried and refused: its reason on the section's refusal
        r_ = next(
            (
                r_
                for r_ in pl['refused']
                if (r_['kind'], r_['heading'], r_['page']) == (f_['kind'], f_['heading'], f_['page'])
            ),
            None,
        )
        if r_ is not None:
            r_['rebuild'] = {k: v for k, v in f_.items() if k not in ('kind', 'heading', 'page')}
    res = log['backmatter'] = {
        'bib_entries': 0,
        'index_sections': 0,
        'index_tags': 0,
        'sections': [],
        'refused': pl['refused'],
        **({'rebuilt': rb['records']} if rb['records'] else {}),
    }

    def refuse(sec, why):
        res['refused'].append(
            {
                'kind': sec['kind'],
                'tier': sec['tier'],
                'heading': sec['heading'],
                'page': (sec['pages'] or [None])[0],
                'why': why,
                'entries': sec['entries'],
            }
        )

    def ancestors(e):
        out_ = [e]
        while True:
            p_ = parent_of.get(out_[-1].objgen)
            if not isinstance(p_, pikepdf.Dictionary) or p_.objgen == st.objgen:
                return out_
            out_.append(p_)

    under = {}  # element -> the blocks below it (or itself)
    for i_, e_ in enumerate(belem):
        for x in ancestors(e_):
            under.setdefault(x.objgen, set()).add(i_)
    bib_todo, idx_todo = [], []
    for sec in pl['sections']:
        if sec['kind'] == 'bib':
            res.setdefault('untagged_entries', []).extend(
                sec.get('untagged') or []
            )  # printed entries that get no tag: listed for a person
            ents = [belem[i] for i in sec['wrap'] if not any(is_elem(k) and S(k) == 'BibEntry' for k in kids(belem[i]))]
            if not ents:
                continue
            why = next((w for w in (stm_refusal(kids(e)) for e in ents) if w), None)
            if why:
                refuse(sec, 'stm_refusal')
                continue
            bib_todo.append((sec, ents))
        else:
            mem = [belem[i] for i in sec['members']]
            chains = [ancestors(e) for e in mem]
            common = set(x.objgen for x in chains[0])
            for c in chains[1:]:
                common &= {x.objgen for x in c}
            lca = next((x for x in chains[0] if x.objgen in common), None)
            while lca is not None and mapped(S(lca)) not in BM_HOLDERS and S(lca) not in BM_HOLDERS:
                lca = parent_of.get(lca.objgen)
                if not isinstance(lca, pikepdf.Dictionary) or lca.objgen == st.objgen:
                    lca = None
            if lca is None or any(mapped(S(x)) == 'Index' for x in ancestors(lca)):
                refuse(sec, 'mixed_container')
                continue
            M = set(sec['members'])
            grp = _bm_index_groups(lca, M, under, E=frozenset(i for i in M if not text(i).strip()))
            if grp is None:
                refuse(sec, 'mixed_container')
                continue
            grp = [
                (h, lo, hi)
                for h, lo, hi in grp
                if not any(_bm_has_index(k) for k in kids(h)[lo : hi + 1] if is_elem(k))
            ]
            if not grp:
                continue  # the publisher's own Index tags already hold it
            if any(stm_refusal([k for k in kids(h)[lo : hi + 1] if not is_elem(k)]) for h, lo, hi in grp):
                refuse(sec, 'stm_refusal')
                continue
            idx_todo.append((sec, grp))
    # every check made: now the writes, then one rebuild of the tag-tree index and parent_type refresh
    bm_new = set(rb.get('created') or ())
    for sec, ents in bib_todo:
        for e in ents:
            ks = kids(e)
            epg = eff_pg.get(e.objgen)
            be = new_elem(
                'BibEntry',
                e,
                list(ks),
                pg=pidx.get(e.Pg.objgen) if '/Pg' in e else None,
                **({'Lang': e.Lang} if '/Lang' in e else {}),
            )
            bm_new.add(be.objgen)
            # (the entry's /Lang repeated: the runs' owner is now the BibEntry, and checks that read a run's language from its
            #  owner (verify: whole elements tagged haw, publisher conflicts) find the same language there)
            for k in ks:
                if is_elem(k):
                    tree_set(k, '/P', be)
            point_at(be, [k for k in ks if not is_elem(k)], epg)
            set_kids(e, [be])
        res['bib_entries'] += len(ents)
        ok('back matter: bibliography entry tagged BibEntry', len(ents))
        res['sections'].append(
            {
                'kind': 'bib',
                'tier': sec['tier'],
                'heading': sec['heading'],
                'pages': sec['pages'],
                'entries': len(ents),
                **({'aligned': sec['aligned']} if sec.get('aligned') else {}),
                **_bm_left_out(sec.get('apart'), blocks, text),
            }
        )
    for sec, grp in idx_todo:
        res['index_sections'] += 1
        res['index_tags'] += len(grp)
        ok('back matter: index wrapped in Index')
        res['sections'].append(
            {
                'kind': 'index',
                'tier': sec['tier'],
                'heading': sec['heading'],
                'pages': sec['pages'],
                'entries': sec['entries'],
                **({'index_tags': len(grp)} if len(grp) > 1 else {}),
            }
        )
    # later places first in each holder: an earlier one's place stays right (holders never overlap: a holder that is split is
    # never inside another group's slice)
    for h, lo, hi in sorted((g for _, grp in idx_todo for g in grp), key=lambda g: -g[1]):
        lk = kids(h)
        sl = lk[lo : hi + 1]
        ix = new_elem('Index', h, list(sl))
        bm_new.add(ix.objgen)
        for k in sl:
            if is_elem(k):
                tree_set(k, '/P', ix)
        point_at(ix, [k for k in sl if not is_elem(k)], eff_pg.get(h.objgen))
        set_kids(h, lk[:lo] + [ix] + lk[hi + 1 :])
    res['sections'].sort(key=lambda s_: (s_['pages'] or [0])[0])
    if not res.get('untagged_entries'):
        res.pop('untagged_entries', None)
    if bib_todo or idx_todo or rb['written']:
        reindex()  # review 10 F2: also after a rebuild whose sections were then refused
        _bm_refresh_parents(bm_new)  # #223 survey 23 item 1: refresh parent_type from actual post-backmatter tree
    res['seconds'] = round(time.time() - t0, 2)


apply_notes.setup(run)

# What still stands in this file and is needed in lib/apply_*.py
run.provide(
    BM_HEADS=BM_HEADS,
    BM_HOLDERS=BM_HOLDERS,
    CT_ITEMS=CT_ITEMS,
    GT=GT,
    KEPT_RUNS=KEPT_RUNS,
    LINK_SAID=LINK_SAID,
    _bm_collect=_bm_collect,
    _bm_lists=_bm_lists,
    _bm_refresh_parents=_bm_refresh_parents,
    _bm_type=_bm_type,
    _bm_units=_bm_units,
    _ct_top_line=_ct_top_line,
    _ids_named=_ids_named,
    _reference_map=_reference_map,
    contents_for=contents_for,
    elem_chars=elem_chars,
    fix_notes=fix_notes,
    pages_of=pages_of,
    point_at=point_at,
    run_text_now=run_text_now,
    stm_refusal=stm_refusal,
)

# ================================================================== run, in a fixed order
STEPS = [
    ('leftover_text', op_leftover_text),
    ('artifacts', op_artifacts),
    ('offpage', fix_offpage_text),
    ('document', op_document),
    ('adopt_orphans', op_adopt_orphans),
    ('rolemap', op_rolemap),
    ('merges', op_merges),
    ('unhidden_heads', op_unhidden_heads),
    ('join', op_join),
    ('ocr_corrections', op_ocr_corrections),
    ('actual_text', op_actual_text),
    ('page_readings', op_page_readings),
    ('ocr_words', op_ocr_words),
    ('tables_from_scans', op_tables_from_scans),
    ('text_pages', op_text_pages),
    ('rolemap', op_rolemap_standard),
    ('retype', op_retype),
    ('heading_groups', op_heading_groups),
    ('missed_h1', op_missed_h1),
    ('list_rule', op_list_rule),
    ('flatten', op_flatten),
    ('tables', op_tables),
    ('alt', op_alt),
    ('move_to_document_start', op_move_to_document_start),
    ('captions', op_captions),
    ('lists', op_lists),
    ('toc', op_toc),
    ('notes', op_notes),
    ('drop_caps', op_drop_caps),
    ('link_text', op_link_text),
    ('language', op_language),
    ('hyphens', op_hyphens),
    ('split_words', op_split_words),
    ('links', op_links),
    ('spoken_words', op_spoken_words),
    ('move_section', op_move_section),
    ('move_text', op_move_text),
    ('fix_figure_order', op_fix_figure_order),
    ('toc', op_toc_finalize),
    ('remove_empty_containers', op_remove_empty_containers),
]
wo.setdefault('links', {})  # links are always tied to their text and described
if wo.get('ocr_places'):
    wo.setdefault('ocr_words', [])  # one step writes the readings of forms and of single places
if RESTORED_PAGES and (_rtp := restored_text_pages()):
    wo['text_pages'] = [*(wo.get('text_pages') or []), *_rtp]
PICTURE_PAGES = {eff_pg.get(el.objgen) for el, _ in all_elems() if mapped(S(el)) == 'Figure'} - {
    None
}  # as audit.py read them: a step may hide a picture before op_list_rule asks
tables_as_they_were()
figures_as_they_were()  # before any step changes a type (settle_tables, drop_figure_speech)
try:
    links_as_they_were()
except Exception as e:
    ALT_GOES.clear()
    log['failed'].append({'op': 'links_as_they_were', 'error': f'{type(e).__name__}: {e}'[:300]})
for fn in (fix_root, fix_flags):
    try:
        fn()
    except Exception as e:
        log['failed'].append({'op': fn.__name__, 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    prove_numbers()
except Exception as e:
    log['failed'].append({'op': 'prove_numbers', 'error': f'{type(e).__name__}: {e}'[:300]})
ALWAYS = {
    'leftover_text',
    'offpage',
    'unhidden_heads',
    'missed_h1',
    'list_rule',
    'drop_caps',
    'link_text',
    'language',
    'hyphens',
    'spoken_words',
    'split_words',
    'ocr_corrections',
    'move_text',
}  # mechanical: run whether or not the work order asks (#176: hyphens; #210: a person's corrections, from APPLY_OCR_CORRECTIONS)
ON_UNLESS_FALSE = {'fix_figure_order'}  # runs unless the work order turns it off for this book (false)
if wo.get('fix_figure_order') is False:
    log['figure_order_off'] = True


def trial_stop(mode):
    """#220: the trial run's stop (TRIAL == mode): the log written as at the end (the moves and the language entry are
    final here: nothing after this point writes them), no PDF, exit 0. In check mode (APPLY_TREE_CHECK=1, the tests) the
    later steps still run, each checked as before, then a save into memory that is thrown away; the log on disk stays the
    one written here."""
    if TRIAL != mode:
        return
    log['trial'] = mode
    with open(OUT + '.log.json', 'w') as lf_:
        json.dump({**log, 'applied': dict(log['applied'])}, lf_, ensure_ascii=False, indent=1)
    if not run.TREE_CHECK:
        print(f"trial ({mode}): stopped once the review page's result was final; no PDF written", flush=True)
        sys.exit(0)
    print(f'trial ({mode}): log written; check mode runs the later steps (no PDF written)', flush=True)


for key, fn in STEPS:
    if (
        key in ALWAYS
        or (key in ON_UNLESS_FALSE and wo.get(key) is not False)
        or (key in wo and wo[key] not in (None, False))
        or (key == 'artifacts' and wo.get(key) is None and (PROVEN.get('numbers') or PROVEN.get('ask')))
    ):
        before_ = {e.objgen for e, _ in all_elems()} if key == 'artifacts' else None
        try:
            fn({} if key == 'artifacts' and wo.get(key) is None else wo.get(key))
        except Exception as e:
            log['failed'].append({'op': key, 'error': f'{type(e).__name__}: {e}'[:300]})
        if key == 'artifacts' and wo.get(key) is None:
            HEADS_AT.clear()  # #227: only page numbers were asked for: nothing else changes
        if before_ is not None:
            HIDDEN_GONE.update(before_ - {e.objgen for e, _ in all_elems()})  # 137b: tags hiding removed
    if key == 'fix_figure_order':
        try:
            _check_text_moves()
        except Exception as e:
            log['failed'].append({'op': 'move_text', 'error': f'{type(e).__name__}: {e}'[:300]})
        trial_stop('moves')
try:
    fix_page_figures()
except Exception as e:
    log['failed'].append({'op': 'fix_page_figures', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_notes()
except Exception as e:
    log['failed'].append({'op': 'fix_notes', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_empty_tags()
except Exception as e:
    log['failed'].append({'op': 'fix_empty_tags', 'error': f'{type(e).__name__}: {e}'[:300]})
for fn in (
    fix_rolemap_cycles,
    fix_standard_remaps,
    settle_caption_levels,
    fix_outline,
):  # what the role map says of a standard tag is carried out before
    try:  # anything reads the finished headings: their levels, the bookmarks
        fn()
    except Exception as e:
        log['failed'].append({'op': fn.__name__, 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_paths()
except Exception as e:
    log['failed'].append({'op': 'fix_paths', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    drop_late_figure_speech()  # #227: before the language step splits marked content too
except Exception as e:
    log['failed'].append({'op': 'drop_late_figure_speech', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    settle_link_alts()  # #227: the last step before the language step writes: which of the links' alt texts go is final from here
except Exception as e:  # what it didn't get to goes by the first answer, as every step before did
    log['failed'].append({'op': 'settle_link_alts', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_language_parts()  # after every step that reads text by MCID from PL (the source): review 02, Notes
except Exception as e:
    log['failed'].append({'op': 'fix_language_parts', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    spoken_finish()  # #180: narrowed items whose groups were not all written keep their whole spoken text
except Exception as e:
    log['failed'].append({'op': 'spoken_finish', 'error': f'{type(e).__name__}: {e}'[:300]})
for fn in (fix_th_scope, fix_lang_values):  # veraPDF rules the executor fixes by itself
    try:
        fn()
    except Exception as e:
        log['failed'].append({'op': fn.__name__, 'error': f'{type(e).__name__}: {e}'[:300]})
if not (
    LANG['spans']
    or LANG['refused']
    or LANG.get('existing_removed')
    or LANG.get('existing_kept')
    or LANG.get('names_converted')
    or LANG.get('names_not_converted')
    or LANG.get('restored_pages')
    or LANG.get('explicit_overridden')
    or LANG.get('fallback')
) and not any(f['op'].startswith('fix_language_parts') for f in log['failed']):
    log.pop('language_parts')  # nothing tagged, refused or converted (fix_lang_values, M4 of 08): no entry
trial_stop('lang')
try:
    fix_contents()  # #227: before the back matter, so that its step finds the contents pages' tags as they stay
except Exception as e:
    log['failed'].append({'op': 'fix_contents', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_contents_heads()  # #227: right after the entries it reads, and before the steps that look for headings
except Exception as e:
    log['failed'].append({'op': 'fix_contents_heads', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_rule_headings()  # #227: a person's choices for the headings that the rules made
except Exception as e:
    log['failed'].append({'op': 'rule_headings', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    # #227: after the contents pages, which it leaves out, and before the bibliography and the index
    apply_notes.fix_note_lines(run)
except Exception as e:
    log['failed'].append({'op': 'fix_note_lines', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_backmatter()  # #209: after every Span is written (review 02 H1), before the tag-tree index is rebuilt
except Exception as e:
    log['failed'].append({'op': 'fix_backmatter', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_table_kids()  # #227: after the last step that changes a tag's type
except Exception as e:
    log['failed'].append({'op': 'fix_table_kids', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_list_kids()  # #227: after the last step that reads or changes lists
except Exception as e:
    log['failed'].append({'op': 'fix_list_kids', 'error': f'{type(e).__name__}: {e}'[:300]})
for fn in (
    restore_hidden_lines,
    settle_caption_levels,
    finish_outline,
    drop_link_alts,
    name_links,
    name_contents_links,
):
    try:
        fn()
    except (
        hiddenlines.HalfWritten
    ) as e:  # the open PDF holds a change that failed its check: nothing may be published from it
        sys.exit(f'apply.py stopped, and no PDF was written: {e}')
    except Exception as e:
        log['failed'].append({'op': fn.__name__, 'error': f'{type(e).__name__}: {e}'[:300]})
# #220: what the check compared, for the tests and regression.py (stderr, check mode only)
if run.TREE_CHECK and BM_KEPT:
    print(
        'tree check: back-matter kept answers compared: ' + ', '.join(f'{k} {v}' for k, v in sorted(BM_KEPT.items())),
        file=sys.stderr,
        flush=True,
    )
try:
    fix_parenttree()
except Exception as e:
    log['failed'].append({'op': 'fix_parenttree', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_index()
except Exception as e:
    log['failed'].append({'op': 'fix_index', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_form_keys()  # after the index is rebuilt: an entry that named a tag no longer there is empty by now
except Exception as e:
    log['failed'].append({'op': 'fix_form_keys', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_ocr_fonts()
except Exception as e:
    log['failed'].append({'op': 'fix_ocr_fonts', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_tabs()
except Exception as e:
    log['failed'].append({'op': 'fix_tabs', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    fix_font_maps()
except Exception as e:
    log['failed'].append({'op': 'fix_font_maps', 'error': f'{type(e).__name__}: {e}'[:300]})
left = [S(k) for k in kids(st) if is_elem(k) and not same(k, run.DOC)]
if left:
    log['deferred'].append({'what': 'elements still outside the Document', 'count': len(left)})
if settings.is_one('APPLY_DRAFT'):
    pdf.docinfo['/RemediationDraft'] = (
        'Not final: built during review, not verified, no review record. Finish makes the real result.'
    )
    try:
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            meta['{http://ns.adobe.com/pdfx/1.3/}RemediationDraft'] = 'Not final'
    except Exception as e:
        log['failed'].append(
            {'op': 'draft_mark', 'error': f'{type(e).__name__}: {e}'[:300]}
        )  # the entry above still says it
if TRIAL:  # check mode only (production stopped at trial_stop): the save runs, into memory
    import io

    pdf.save(io.BytesIO())
    print(
        f'trial ({TRIAL}): check mode ran the later steps and the save; the log is the one written at the stop',
        flush=True,
    )
    sys.exit(0)
try:
    log[headlist.KEY] = heading_list()
except Exception as e:
    log['failed'].append({'op': 'heading_list', 'error': f'{type(e).__name__}: {e}'[:300]})
try:
    if changed_later := other_types():
        log[captionlevels.OTHER_TYPES] = changed_later
except Exception as e:
    log['failed'].append({'op': 'other_types', 'error': f'{type(e).__name__}: {e}'[:300]})
pdf.save(
    OUT, deterministic_id=True
)  # #220: /ID's second part from the file's content, not the clock: the same input gives the same bytes
log['applied'] = dict(log['applied'])
json.dump(log, open(OUT + '.log.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(log['applied'], indent=1, ensure_ascii=False))
print(
    'rejected:',
    len(log['rejected']),
    '| failed:',
    len(log['failed']),
    '| deferred:',
    [d.get('what') for d in log['deferred']][:6],
)
