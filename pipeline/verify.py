"""Verify work/remediated.pdf against the original. Read-only."""

import sys, json, re, collections, time
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vera
from lib import (
    latetext,
    plumb_fix,
    readorder,
    fontname,
    langtag,
    strays,
    tagfix,
    hyphens,
    gaptext,
    spokenwords,
    contrast,
    contentops as CO,
)  # noqa: F401  plumb_fix before pdfplumber reads a page: it patches pdfplumber
from lib import backmatter  # noqa: E402  review 08 §3 A: verify's own reading of a rebuilt section's lines
from lib import notelines  # noqa: E402  #227: verify's own reading of the endnotes built from their printed lines
from lib import keeplines  # noqa: E402  #227: the lines among them that a person kept readable
from lib import pagenums  # noqa: E402  70c B-report: number lines still read as text where page numbers stand
from lib import structrows  # noqa: E402  124b: the pipeline's own checks of what the AI reports only sometimes
from lib import restorecheck, restoreline  # noqa: E402  #227: lines that intake left hidden and apply.py gave back
from lib import autoclear  # noqa: E402  #227: the page numbers that were hidden automatically
from lib import linknames  # noqa: E402  the links that say only a web address
from lib import verifyhyphens  # noqa: E402  the words broken at a line end or split inside a line, and their marks
from lib import contents  # noqa: E402  #227 (193b): the contents pages built from their printed lines, read again
from lib import pagework, verifypages as VP  # noqa: E402  #227: every page's look and characters, read in several processes
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them
import pikepdf, pdfplumber, pypdfium2 as pdfium
import fontTools.cffLib, fontTools.ttLib  # noqa: F401  required: a font that can't be read must not pass as OK
from PIL import ImageDraw
from lib import inputrole, prepinput, support

# #223 (review 02 H2): the input's role (`--role=original|intake|handedit`, from run_api.sh and a session's re-apply) is
# recorded with the input's sha256; without one the role is null, and the report never reads that as the original
ROLE, _args = inputrole.take(sys.argv[1:], 'verify.py')
if len(_args) != 2:
    sys.exit('usage: verify.py INPUT.pdf RESULT.pdf [--role=original|intake|handedit]')
A, B = _args
LOOP = 'the tags lead back to a tag that they stand in, so they have no end; a person must repair the tag tree'


def stop_at_loop(path: str) -> None:
    """Exits when a tag of this PDF leads back to one that it stands in (a damaged file): no walk of the tags below would end. audit.py stops such
    a file too, but a direct call and a run with a saved audit don't pass it. A tag that merely stands in two places is no loop. The same for the
    index of the tags."""
    with pikepdf.open(path) as pdf_:
        prepinput.stop_at_index_loop(pdf_, 'verify')
        stack_ = [(pdf_.Root.get('/StructTreeRoot'), frozenset())]
        while stack_:
            n, above = stack_.pop()  # above: the tags that it stands in
            if not isinstance(n, (pikepdf.Dictionary, pikepdf.Array)):
                continue
            if n.is_indirect:  # every loop leads through an object with a number of its own
                if n.objgen in above:
                    support.stop('verify', LOOP)
                above |= {n.objgen}
            if isinstance(n, pikepdf.Array):
                stack_ += [(k, above) for i in range(len(n)) if not isinstance(k := n[i], int)]
            elif '/K' in n and ('/Type' not in n or str(n.Type) not in ('/MCR', '/OBJR')):
                stack_.append((n.K, above))


for _path in (A, B):
    stop_at_loop(_path)  # before anything is started: the checks that run alongside would go on without this one
out = {'input': {'role': ROLE, 'sha256': inputrole.sha256_file(A)}}
VERA = vera.start(B)  # veraPDF on the result runs alongside these checks; collected in 7
CON = contrast.start(B)  # and so does the contrast of its text (1.4.3), measured on the pages as they look
# 1 pixels, every page
_da = pdfium.PdfDocument(A)
_np = len(_da)
_da.close()
out['pixel_pages_differing'] = [
    n for n, same in enumerate(pagework.each(VP.same_look, (A, B), range(_np)), 1) if not same
]
# #227, B1.1: text a person asked for on a scanned page that intake left as a picture. The result is compared with the input as it is with that text back
# on its pages (made again here from the saved text, not read from apply.py's log); the look, above, stays compared with A itself.
_PREP = prepinput.prepare(A)
AT = _PREP.path if _PREP else A
# 2 text + marking
tdiff, untag, art, offp = [], 0, 0, {}
_alog = (
    json.load(open(B + '.log.json')) if os.path.exists(B + '.log.json') else {}
)  # apply.py's log: font-map corrections
FONTMAP = {(x['font'], x['old']): x['new'] for x in (_alog.get('font_maps') or {}).get('for_verify') or []}
REWRITES = {
    int(k): v for k, v in (_alog.get('ocr_text_rewritten') or {}).items()
}  # OCR words apply.py rewrote to their printed spelling (#49)
REWRITE_AT = {
    int(k): v for k, v in (_alog.get('ocr_text_rewritten_at') or {}).items()
}  # review 10 F10: per pair, [stream, MCID] of the run it was written in
ADDED = {
    int(k): v for k, v in (_alog.get('ocr_text_added') or {}).items()
}  # #215: words the OCR missed, written in the gap after an OCR word;


# each is in that word's REWRITES pair (its marked content reads both), checked as one
def _skey(stm):
    """A form's stream key as lib/plumb_fix writes it on each character (`mcs`): its object number, DIRECT for a form with
    none (review 10 F11); None for anything that is not a stream (the page's own content)."""
    if not isinstance(stm, pikepdf.Stream):
        return None
    return plumb_fix.DIRECT if stm.objgen == (0, 0) else stm.objgen[0]


rewritten_ok = []
# #224: the words each rewrite stands for, as the log gives them: a word form on every page, a page's reading and a person's correction on theirs
_SAID = [
    [x['text'], x['reads']]
    for x in (_alog.get('ocr_words') or {}).get('by_form') or []
    if x.get('text') and x.get('reads')
]
_SAID_AT = collections.defaultdict(list)
for x in [*(_alog.get('page_readings') or []), *((_alog.get('ocr_corrections') or {}).get('pages') or [])]:
    _SAID_AT[x.get('page')] += x.get('changes') or []
PLACES = collections.defaultdict(
    list
)  # {page: what the log says became of single places of a form}: held against the PDF
places_wrong, places_open = [], []
for x in (_alog.get('ocr_words') or {}).get('by_place') or []:  # one place of a form, with a reading of its own
    PLACES[x['page']].append(x)
    if x.get('outcome') == 'placed':
        _SAID_AT[x['page']].append([x['text'], x['reads']])
gaps_changed = []  # [{page, words: [[before, after], …]}]: words joined or split by a rewrite, which the text check can't see
nouni, pua = collections.Counter(), collections.Counter()
pua_pages = collections.Counter()  # 3.6, read-aloud text only
_CM = set()
_TXT = collections.defaultdict(list)  # per (page, MCID) in the result: its text
_ORD = {}  # per (page, MCID): its first character's index in the page's content order (#150)
_HYW = (_alog.get('hyphens') or {}).get(
    'written'
) or []  # #176: the pairs apply.py joined, and the runs whose characters their check reads
_SPL = _alog.get('spoken_text') or {}  # #180: the work order's spoken text, narrowed to the words that differ
_SPW = _SPL.get('written') or []
_SWL = _alog.get('split_words') or {}  # #177: words split by a marked space inside a line, joined
_SWW = _SWL.get('written') or []
_HYK = {
    (r['page'], m)
    for r in _HYW + _SPW + _SWW
    for m in (r.get('mcids') or []) + [x for ch in r.get('children') or [] for x in ch.get('mcids') or []]
}
_SPK = {(k[0], k[1], k[2]) for it in _SPL.get('items') or [] for k in it.get('keys') or [] if k[0]}
_SPC = collections.defaultdict(list)  # #180: the characters of those elements' runs, for a gap-aware reading
_HYC = collections.defaultdict(list)
_BMR = [
    r for r in ((_alog.get('backmatter') or {}).get('rebuilt') or []) if r.get('pages')
]  # review 08 §3 A: the sections apply rebuilt
_BMP = {p_ for r in _BMR for p_ in range(r['pages'][0], r['pages'][1] + 1)}
_NL = (
    _alog.get('note_lines') or {}
)  # #227: the endnotes apply built from their printed lines, and the pages it read them with
_NLE = _NL if _NL.get('chapters') else _NL.get('chapter_notes') or {}  # beside a range the AI named, or alone
_NLC = [
    s_ for s_ in _NLE.get('sections') or [] if s_.get('notes')
]  # the notes each chapter ends with: one section each, with its own pages
_NLP = (
    set(range(_NL['pages'][0], _NL['read_to'] + 1)) - set(_NL.get('left_out') or [])
    if _NL.get('notes') and not _NL.get('chapters')
    else set()
)
_NLCP = {p_ for s_ in _NLC for p_ in range(s_['pages'][0], s_['pages'][1] + 1)}
_BMP |= _NLP | _NLCP
_BMC, _BMPG = (
    collections.defaultdict(list),
    {},
)  # their pages' characters in the result: per (page, stream, MCID), and per page
_BMV = {}  # {page: the top and bottom of its visible area}, for the same pages
_TXS, _POSS = (
    collections.defaultdict(list),
    {},
)  # #166: the same per (page, stream, MCID): stream None for the page's content,
#   else the form's object number (lib/plumb_fix's `mcs`)
_UIN, _UADD, _CMA = {}, {}, set()  # #223: per page, the input's untagged characters, and those the run added
#   (count, opening text); the input's marked (page, MCID)s (review 02 L5)
_NUMLINES = []  # 70c B-report: every page's lines that hold only a number, in the zones
_EDGENUMS = {}  # {page: the numbers at its edges}, to hold the file's page labels against (lib/pagenums.py disputed)
_EQS = []  # #227 (181c): (page, numbered equation) on every page (lib/equations.py)
_MATHF = {}  # #227: {page: the MCIDs whose characters are printed with a math font}, decoration left out
_SRPAGES = []  # 124b: every page's first and last lines and runs (lib/structrows.py)
with pdfplumber.open(AT) as pa:
    _np = len(pa.pages)
# every page's characters, read by lib/verifypages.py in several processes; here the pages' results are put together, in page order
# the line-end hyphens of scanned pages first: only those proven here are taken for the hyphen the page prints
_SCAN = verifyhyphens.read_scan(AT, B, _alog.get('scan_hyphens') or {}, _np, REWRITES)
_LINE_ENDS = _SCAN.line_ends() if _SCAN else {}
_LOG = VP.Log(FONTMAP, REWRITES, REWRITE_AT, _SAID, dict(_SAID_AT), _BMP, _HYK, _SPK, dict(PLACES), _LINE_ENDS)
for pno, r in enumerate(pagework.each(VP.characters, (AT, B, _LOG), range(_np)), 1):
    if r.places_wrong or not (
        r.same or r.rewritten
    ):  # places_wrong: the log says that a word was corrected, and the text there says otherwise
        tdiff.append(pno)
    elif not r.same:
        rewritten_ok.append(pno)
    places_wrong += r.places_wrong
    places_open += [{'page': pno, 'id': i} for i in r.places_open]
    if r.gaps:
        gaps_changed.append({'page': pno, 'words': r.gaps})
    untag += r.untagged
    art += r.artifacts
    _CMA.update((pno, m) for m in r.marked_in)
    if r.untagged_in:
        _UIN[pno] = r.untagged_in
    if r.added:
        _UADD[pno] = r.added
    if r.off:
        offp[pno] = r.off
    if r.edge_numbers:
        _EDGENUMS[pno] = r.edge_numbers
    _NUMLINES.extend(r.numlines)
    _SRPAGES.append(r.entry)
    _EQS.extend((pno, x) for x in r.equations)
    if r.math:
        _MATHF[pno] = r.math
    if r.nouni:
        nouni[pno] += r.nouni
    if r.pua:
        pua.update(r.pua)
        pua_pages[pno] += sum(r.pua.values())
    if r.chars is not None:
        _BMPG[pno] = r.chars
        _BMC.update({(pno, *k): v for k, v in r.by_run.items()})
    if r.visible is not None:
        _BMV[pno] = r.visible
    _TXT.update({(pno, m): v for m, v in r.text.items()})
    _ORD.update({(pno, m): v for m, v in r.first.items()})
    _HYC.update({(pno, m): v for m, v in r.joined.items()})
    _SPC.update({(pno, *k): v for k, v in r.spoken.items()})
    _TXS.update({(pno, *k): v for k, v in r.runs_text.items()})
    _POSS.update({(pno, *k): v for k, v in r.runs.items()})
    _CM.update({(pno, m) for m in r.marked})
if _PREP or _alog.get('restored_text'):
    out['restored_text'] = _rst = prepinput.check(A, _PREP, _alog.get('restored_text'))
    tdiff = sorted(
        set(tdiff) | {x['page'] for x in _rst['problems'] if x['kind'] == 'text'}
    )  # a page whose text isn't the saved text is a page whose text changed
out['text_pages_changed'] = tdiff
out['untagged_chars'] = untag
out['artifact_chars'] = art
if REWRITES:
    out['ocr_text_rewritten'] = {
        'pages': rewritten_ok,
        'words': sum(len(v) for v in REWRITES.values()),
    }  # the only text changes allowed
if PLACES:
    out['ocr_places'] = {'logged': sum(map(len, PLACES.values())), 'wrong': places_wrong, 'not_told': places_open}
if gaps_changed:
    out['ocr_words_joined_or_split'] = gaps_changed
if ADDED:
    out['ocr_text_added'] = {
        'words': sum(len(w.split()) for v in ADDED.values() for _o, w in v),  # #215: and an addition outside
        'not_in_rewrites': sum(
            1
            for p_, v in ADDED.items()
            for o, w in v  #   its word's logged pair: 0
            if not any(o in x_ and w in n for x_, n in REWRITES.get(p_, []))
        ),
    }
out['offpage_chars_read_aloud'] = sum(offp.values())
out['offpage_pages'] = sorted(offp)
with pikepdf.open(B) as _p:  # pages with annotations, and those without /Tabs /S (WCAG 2.4.3)
    _ann = [i + 1 for i, pg in enumerate(_p.pages) if pg.obj.get('/Annots')]
    _nots = [i + 1 for i, pg in enumerate(_p.pages) if pg.obj.get('/Annots') and str(pg.obj.get('/Tabs')) != '/S']
out['tabs_missing'] = {'count': len(_nots), 'pages_with_annotations': len(_ann), 'pages': _nots}


def _ranges(counter):
    out_, run = [], []
    for o in sorted(counter) + [None]:
        if run and (o is None or o != run[-1] + 1):
            out_.append(
                {
                    'range': f'U+{run[0]:04X}' + (f'–U+{run[-1]:04X}' if len(run) > 1 else ''),
                    'count': sum(counter[x] for x in run),
                }
            )
            run = []
        if o is not None:
            run.append(o)
    return sorted(out_, key=lambda r: -r['count'])


out['no_unicode_chars'] = {'count': sum(nouni.values()), 'pages': sorted(nouni)}
out['private_use_chars'] = {'count': sum(pua.values()), 'pages': sorted(pua_pages), 'ranges': _ranges(pua)}


# 3 tree
def number_inline_tags(pdf_: pikepdf.Pdf, root: pikepdf.Object) -> int:
    """Gives every tag stored inside its parent an object number of its own, in memory only, and returns how many there were.
    Such tags all carry the number (0, 0), so the checks below, which find a tag again by its number, found none. This file is
    never saved. An index entry can't point at such a tag: its text still counts as missing from the index, or as mismatched."""
    count, stack_, seen = 0, [(root, False)], set()
    while stack_:
        par, par_was_inline = stack_.pop()
        if par.is_indirect:  # a tag stored in its parent has no number of its own: all of them say (0, 0)
            if par.objgen in seen:
                continue  # a damaged tree that leads back to a tag, or names one twice
            seen.add(par.objgen)
        k = par.get('/K')
        is_list = isinstance(k, pikepdf.Array)
        for at, kid in enumerate(list(k) if is_list else [k]):
            if not isinstance(kid, pikepdf.Dictionary) or '/S' not in kid:
                continue
            inline = not kid.is_indirect
            if inline:
                kid = pdf_.make_indirect(kid)
                if is_list:
                    k[at] = kid
                else:
                    par['/K'] = kid
                count += 1
            if (inline or par_was_inline) and (kid.get('/P') is None or not kid.P.is_indirect):
                kid['/P'] = par  # a tag inside such a tag can't name it: the way up follows the way down
            stack_.append((kid, inline))
    return count


pdf = pikepdf.open(B)
st = pdf.Root.StructTreeRoot
_inline = number_inline_tags(pdf, st)
pages = list(pdf.pages)
pidx = {p.obj.objgen: i + 1 for i, p in enumerate(pages)}


def nt_all(top, acc):
    for node in prepinput.index_nodes_or_stop(top, 'verify'):
        if '/Nums' in node:
            a = node.Nums
            for j in range(0, len(a), 2):
                acc[int(a[j])] = a[j + 1]
    return acc


PT = nt_all(st.ParentTree, {})
live = {a.objgen: i for i, p in enumerate(pages, 1) for a in (p.obj.get('/Annots') or [])}
RM = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (st.get('/RoleMap') or {}).items()}


def mapped(s):
    for _ in range(5):
        if s in RM:
            s = RM[s]
    return s


owner, objr_owner, stale, types, nested_links, seq = {}, {}, 0, collections.Counter(), 0, []
owner_stm = {}  # (form objgen, MCID) → tag, for MCRs that point into a form XObject
run_seq = {}  # #166: every run the tree names, (page, stream, MCID), in tree order →
#   its block (readorder.block) and whether it stands in a table (#227)
stm_page = {}  # (form objgen, MCID) → the page its /MCR … /Stm names (its /Pg, else its tag's page)
root_kids = [str(k.get('/S')) for k in (st.K if isinstance(st.K, pikepdf.Array) else [st.K])]
stack = [
    (k, st, None, False, (None, False)) for k in reversed(list(st.K) if isinstance(st.K, pikepdf.Array) else [st.K])
]
while stack:
    n, par, pg, in_link, blk = stack.pop()
    if isinstance(n, int):
        owner[(pg, n)] = par.objgen
        run_seq.setdefault((pg, None, n), blk)
        continue
    if not isinstance(n, pikepdf.Dictionary):
        continue
    t = str(n.get('/Type'))
    if t == '/MCR':
        if '/Stm' not in n:
            owner[(pidx[n.Pg.objgen] if '/Pg' in n else pg, int(n.MCID))] = (
                par.objgen
            )  # /Stm: numbered inside a form XObject
            run_seq.setdefault((pidx[n.Pg.objgen] if '/Pg' in n else pg, None, int(n.MCID)), blk)
        else:
            owner_stm[(n.Stm.objgen, int(n.MCID))] = par.objgen
            stm_page[(n.Stm.objgen, int(n.MCID))] = pidx.get(n.Pg.objgen) if '/Pg' in n else pg
            run_seq.setdefault(
                (pidx.get(n.Pg.objgen) if '/Pg' in n else pg, _skey(n.Stm), int(n.MCID)), blk
            )  # #166: form runs too
        continue
    if t == '/OBJR':
        if n.Obj.objgen in live:
            objr_owner[n.Obj.objgen] = par.objgen
        else:
            stale += 1
        continue
    s = mapped(str(n.get('/S')).lstrip('/'))
    types[s] += 1
    if re.fullmatch(r'H[1-6]', s):
        seq.append((int(s[1]), pidx.get(n.Pg.objgen) if '/Pg' in n else pg))
    if s == 'Link' and in_link:
        nested_links += 1
    pg = pidx[n.Pg.objgen] if '/Pg' in n else pg
    k = n.get('/K')
    blk = (readorder.block(blk[0], s, n.objgen), blk[1] or s == 'Table')
    for kid in reversed(list(k) if isinstance(k, pikepdf.Array) else ([k] if k is not None else [])):
        stack.append((kid, n, pg, in_link or s == 'Link', blk))
mism = missing = 0
for (pg, m), og in owner.items():
    arr = PT.get(int(pages[pg - 1].obj.get('/StructParents', -1)))
    got = arr[m] if arr is not None and m < len(arr) else None
    if got is None:
        missing += 1
    elif got.objgen != og:
        mism += 1
content_mcids = _CM  # collected in the single pass above


# A form XObject with its own /StructParents numbers its marked content itself (OCRmyPDF's text layer once tagged by
# OpenDataLoader is one). pdfplumber reports those MCIDs as if they were the page's, so they are counted here against
# the MCRs that point into the form (/Stm) instead. Files without such forms are not affected (no extra pass).
def _form_marks(doc, pages_):
    """(form_mc, page_mc_seen): the MCIDs inside forms that carry their own /StructParents, as (form objgen, page, MCID),
    and the page's own MCIDs, as (page, MCID); both empty when doc has no such form (no extra pass). Read for the result,
    and for the input when the result has marked text no tag owns (#223, review 02 L5)."""
    form_mc = set()
    page_mc_seen = set()
    if not any(
        isinstance(o, pikepdf.Stream) and o.get('/Subtype') == '/Form' and '/StructParents' in o for o in doc.objects
    ):
        return form_mc, page_mc_seen

    def _mc(owner_, res, pno, form, depth):
        owner_res = owner_.get('/Resources') if isinstance(owner_, pikepdf.Stream) else res
        try:
            ops = pikepdf.parse_content_stream(owner_, CO.MC_FILTER)  # BDC and Do only (#220, Decision 7a)
        except Exception:
            return
        for a, o in ops:
            o = str(o)
            mm = tagfix.bdc_mcid(a, owner_res) if o == 'BDC' else None  # a named property list too (review 04 H1)
            if mm is not None:
                (form_mc.add((form.objgen, pno, mm)) if form is not None else page_mc_seen.add((pno, mm)))
            elif o == 'Do' and depth < 4 and res is not None:
                x = (res.get('/XObject') or {}).get(a[0])
                if x is not None and x.get('/Subtype') == '/Form':
                    _mc(x, x.get('/Resources', res), pno, x if '/StructParents' in x else form, depth + 1)

    for i_, p_ in enumerate(pages_, 1):
        _mc(p_, p_.obj.get('/Resources'), i_, None, 0)
    return form_mc, page_mc_seen


def _in_forms_only(cm, form_mc, page_mc_seen):
    """The page MCIDs pdfplumber reported, without those that are a form's own numbers (and not also the page's)."""
    if not form_mc:
        return cm
    in_forms = {(pn, m) for _, pn, m in form_mc}  # built once: inside the comprehension it was rebuilt for every MCID
    return {x for x in cm if x in page_mc_seen or x not in in_forms}


form_mc, page_mc_seen = _form_marks(pdf, pages)
content_mcids = _in_forms_only(content_mcids, form_mc, page_mc_seen)
for fo, pn, m in form_mc:
    arr = PT.get(int(pdf.get_object(fo).StructParents))
    og = owner_stm.get((fo, m))
    got = arr[m] if arr is not None and m < len(arr) else None
    if og is not None and got is None:
        missing += 1
    elif og is not None and got.objgen != og:
        mism += 1
_ORPH = content_mcids - set(owner)  # #223 L5: marked text no tag owns, page runs by (page, MCID), form runs apart
_ORPH_F = {(fo, m) for fo, _, m in form_mc} - set(owner_stm)
unowned = len(_ORPH) + len(_ORPH_F)
annot_bad = [
    (live[og], og)
    for og in live
    if og not in objr_owner
    or (PT.get(int(pdf.get_object(og).get('/StructParent', -1))) is None)
    or PT[int(pdf.get_object(og).StructParent)].objgen != objr_owner[og]
]
no_contents = sum(1 for og in live if '/Contents' not in pdf.get_object(og))
out['tree'] = {
    'root_children': dict(collections.Counter(root_kids)),
    'types': dict(types.most_common()),
    'mcids_in_tree': len(owner),
    'content_mcids_not_in_tree': unowned,
    'parenttree_missing': missing,
    'parenttree_mismatched': mism,
    'stale_OBJRs': stale,
    'annotations_unresolved': len(annot_bad),
    'annotations_without_Contents': no_contents,
    'nested_Link_in_Link': nested_links,
}
if _inline:
    out['tree']['tags_stored_inline'] = _inline
out['tree'].update(
    strays.counts(pdf)
)  # #168: kids pointing at no drawn number, and drawn runs two kids name (lib/strays.py)
lv = [l for l, _ in seq]
out['headings'] = {
    'first': seq[0] if seq else None,
    'counts': dict(collections.Counter(f'H{l}' for l in lv)),
    'skipped_levels': [(a, b) for a, b in zip(lv, lv[1:]) if b > a + 1][:5],
    'skipped_level_pages': [p for (a, _), (b, p) in zip(seq, seq[1:]) if b > a + 1][:5],
    'h1_pages': [p for l, p in seq if l == 1],
}
figs = []
st2 = [st.K]
while st2:
    n = st2.pop()
    if isinstance(n, pikepdf.Array):
        st2.extend(list(n))
        continue
    if not isinstance(n, pikepdf.Dictionary) or str(n.get('/Type')) in ('/MCR', '/OBJR'):
        continue
    if mapped(str(n.get('/S')).lstrip('/')) == 'Figure':
        figs.append((str(n.get('/Alt', '')), str(n.get('/ActualText', ''))))
    if '/K' in n:
        st2.append(n.K)
out['figures'] = {
    'count': len(figs),
    'generic_or_empty': sum(
        1
        for a, at in figs
        if not at.strip() and re.fullmatch(r'(illustration|image|img|picture)?[\s_-]*\d*', a.strip(), re.I)
    ),
    'with_nul': sum('\x00' in a or '\x00' in at for a, at in figs),
}


def _ids(node, acc):
    if '/Names' in node:
        nm = node.Names
        acc += [bytes(nm[j]) for j in range(0, len(nm), 2)]
    for k in node.get('/Kids') or []:
        _ids(k, acc)
    return acc


keys = _ids(st.IDTree, []) if '/IDTree' in st else []
out['idtree'] = {
    'entries': len(keys),
    'sorted': keys == sorted(keys) if '/IDTree' in st and '/Names' in st.IDTree else 'name tree with Kids',
    'unique': len(keys) == len(set(keys)),
}


# Note tags: every Note needs a unique /ID, and the IDTree must lead to it
def _pairs(node, acc):
    if '/Names' in node:
        nm = node.Names
        acc.update(
            {bytes(nm[j]): nm[j + 1].objgen for j in range(0, len(nm), 2) if isinstance(nm[j + 1], pikepdf.Dictionary)}
        )
    for k in node.get('/Kids') or []:
        _pairs(k, acc)
    return acc


idmap = _pairs(st.IDTree, {}) if '/IDTree' in st else {}
id_count, notes = collections.Counter(), []
st3 = [st.K]
while st3:
    n = st3.pop()
    if isinstance(n, pikepdf.Array):
        st3.extend(list(n))
        continue
    if not isinstance(n, pikepdf.Dictionary) or str(n.get('/Type')) in ('/MCR', '/OBJR'):
        continue
    if '/ID' in n:
        id_count[bytes(n.ID)] += 1
    if mapped(str(n.get('/S')).lstrip('/')) == 'Note':
        notes.append(n)
    if '/K' in n:
        st3.append(n.K)
out['notes'] = {
    'count': len(notes),
    'without_ID': sum('/ID' not in n for n in notes),
    'duplicate_ID': sum(1 for n in notes if '/ID' in n and id_count[bytes(n.ID)] > 1),
    'not_in_IDTree': sum(1 for n in notes if '/ID' in n and idmap.get(bytes(n.ID)) != n.objgen),
}


def _count_outline():
    o = pdf.Root.get('/Outlines')
    if o is None or '/First' not in o:
        return 0
    with pdf.open_outline() as ol:

        def c(items):
            return sum(1 + c(i.children) for i in items)

        return c(ol.root)


out['bookmarks'] = {'items': _count_outline(), 'pages': len(pages)}
out['doc'] = {
    'title': str(pdf.docinfo.get('/Title', '')),
    'lang': str(pdf.Root.get('/Lang', '')),  # missing → '' (shown as not set)
    'DisplayDocTitle': bool((pdf.Root.get('/ViewerPreferences') or {}).get('/DisplayDocTitle', False)),
    'acroform': '/AcroForm' in pdf.Root,
    'encrypted': pdf.is_encrypted,
}
with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as m:
    out['doc']['xmp_title'] = str(m.get('dc:title'))
    out['doc']['pdfua_stamped'] = any('pdfuaid' in k for k in m.keys())
# 4 content that is neither tagged nor an artifact (text, paths, images), and font problems, in one pass over
#   every content stream. A form XObject is counted once, however many pages draw it (as checkers do).
import io

PAINT, SHOW, PATH = CO.PAINT, CO.SHOW, CO.PATH  # lib/contentops.py: the one list of operators this loop acts on


class _WalkState:
    """One walk's counts (#223, review 02 M3): the result's walk and the input's never share a counter.
    free / free_pages: untagged drawing operations by kind; font_use / font_obj: the fonts' use (read for the result only);
    lang / lang_f: the /Lang inside a run's own marks, (page, MCID) and (form objgen, MCID) (#165);
    n: (page, where, kind) -> images or paths of that kind seen there so far, tagged or not; loose: page -> the identity of
    each untagged drawing operation (review 02 M4): text by its font and shown strings, an image or a path by its place among
    the images or paths drawn in the same stream (where: the page's content (), or the form names from the page down);
    bad: pages whose content could not be read."""

    def __init__(self):
        self.free = collections.Counter()
        self.free_pages = collections.defaultdict(collections.Counter)
        self.seen_forms = set()
        self.font_use = collections.defaultdict(
            lambda: {'refs': 0, 'ops': 0, 'pages': set(), 'modes': collections.Counter()}
        )
        self.font_obj = {}
        self.lang = {}
        self.lang_f = {}
        self.n = collections.Counter()
        self.loose = collections.defaultdict(list)
        self.bad = set()


_RW = _WalkState()  # the result's walk: the names below are read further down as before
free, free_pages, seen_forms, font_use, font_obj = _RW.free, _RW.free_pages, _RW.seen_forms, _RW.font_use, _RW.font_obj
_BDC_LANG = _RW.lang  # (page, MCID) -> the /Lang inside that run's own marks (page content only)
_BDC_LANG_F = _RW.lang_f  # (form objgen, MCID) -> the same inside a form XObject's marks (#165)


def _walk(stream, pno, resources, inherited, tr=0, top=False, W=_RW, where=()):
    stack = []
    cur = None
    path = False
    gs = []
    shown = None
    fonts = {str(k): v for k, v in ((resources or {}).get('/Font') or {}).items()}
    xo = (resources or {}).get('/XObject') or {}
    for operands, op in pikepdf.parse_content_stream(
        stream, CO.FILTER
    ):  # only those operators (#93 C1): the rest never reach Python
        op = str(op)
        if op in ('BDC', 'BMC'):
            props = (
                tagfix.bdc_props(operands, resources) if op == 'BDC' else None
            )  # a named property list too (review 04 H1)
            if top and isinstance(props, pikepdf.Dictionary) and '/MCID' in props and '/Lang' in props:
                W.lang[(pno, int(props.MCID))] = str(props.Lang)
            elif (
                not top
                and isinstance(stream, pikepdf.Stream)
                and isinstance(props, pikepdf.Dictionary)
                and '/MCID' in props
                and '/Lang' in props
            ):
                W.lang_f[(stream.objgen, int(props.MCID))] = str(props.Lang)
            stack.append(
                'art'
                if str(operands[0]) == '/Artifact'
                else ('mc' if isinstance(props, pikepdf.Dictionary) and '/MCID' in props else 'x')
            )
            continue
        if op == 'EMC':
            if stack:
                stack.pop()
            continue
        state = inherited or next((x for x in reversed(stack) if x in ('art', 'mc')), None)
        if op == 'q':
            gs.append((tr, cur))
            continue
        if op == 'Q':
            if gs:
                tr, cur = gs.pop()
            continue
        if op == 'Tf':
            cur = str(operands[0])
            continue
        if op == 'Tr':
            tr = int(operands[0])
            continue
        if op in PATH:
            path = True
            continue
        if op == 'n':
            path = False
            continue
        kind = None
        if op in PAINT and path:
            kind = 'path'
            path = False
        elif op in SHOW:
            kind = 'text'
            f = fonts.get(cur)
            shown = [operands[-1]] if op != 'TJ' else [y for y in operands[0] if isinstance(y, pikepdf.String)]
            if f is not None:
                u = W.font_use[f.objgen]
                W.font_obj[f.objgen] = f
                u['ops'] += 1
                u['pages'].add(pno)
                u['modes'][tr] += 1
                two = str(f.get('/Subtype')) == '/Type0'
                for x in shown:
                    u['refs'] += len(bytes(x)) // (2 if two else 1)
        elif op == 'Do':
            x = xo.get(operands[0])
            if x is None:
                continue
            if str(x.get('/Subtype')) == '/Image':
                kind = 'image'
            elif x.objgen not in W.seen_forms:
                W.seen_forms.add(x.objgen)
                _walk(x, pno, x.get('/Resources') or resources, state, tr, W=W, where=where + (str(operands[0]),))
                continue
            else:
                continue
        elif op in ('sh', 'INLINE IMAGE'):
            kind = 'image'  # pikepdf names an inline image INLINE IMAGE, never BI
        if kind and kind != 'text':  # #223 M4: its place among the images or paths drawn here
            place = W.n[(pno, where, kind)]
            W.n[(pno, where, kind)] += 1
        if kind and state is None:
            W.free[kind] += 1
            W.free_pages[pno][kind] += 1
            W.loose[pno].append(
                ('text', where, cur, tuple(bytes(s_) for s_ in shown)) if kind == 'text' else (kind, where, place)
            )


for i, pg in enumerate(pages, 1):
    try:
        _walk(pg, i, pg.obj.get('/Resources'), None, top=True)
    except Exception:
        free['unreadable stream'] += 1
        _RW.bad.add(i)
out['untagged_paths'] = free.get('path', 0)  # a vector path drawn outside any tag and any artifact


# #165: which (page, MCID) is a run drawn inside a form, worked out here from this file alone (never apply.py's log), with
# apply.py's conditions: the page's own content has no MCID of that number; exactly one source on the page (its content, or a
# form reached from it at any depth) holds it; that form is drawn once in the whole document, directly from this page, and
# not inside marked content; an /MCR … /Stm names it, for this page; no page-level reference names it.
def _run_form():
    DO = re.compile(rb'/([^\s/\[\]<>(){}%]+)\s+Do\b')
    fb = {}

    def raw(x):
        if x.objgen not in fb:
            try:
                fb[x.objgen] = x.read_bytes()
            except Exception:
                fb[x.objgen] = b''
        return fb[x.objgen]

    def res_of(pg):
        n = pg.obj
        for _ in range(30):
            if n is None:
                return {}
            if '/Resources' in n:
                return n.Resources
            n = n.get('/Parent')
        return {}

    def forms(res):
        return {
            str(k): v
            for k, v in ((res or {}).get('/XObject') or {}).items()
            if isinstance(v, pikepdf.Stream) and str(v.get('/Subtype')) == '/Form'
        }

    uses = collections.Counter()

    def count(b, res, d):
        xs = forms(res)
        for nm in DO.findall(b):
            x = xs.get('/' + nm.decode('latin-1'))
            if x is None:
                continue
            uses[x.objgen] += 1
            if d < 4:
                count(raw(x), x.get('/Resources') or res, d + 1)

    per = {}
    for i, pg in enumerate(pages, 1):
        res = res_of(pg)
        try:
            ins = list(pikepdf.parse_content_stream(pg))
        except Exception:
            continue
        c = pg.obj.get('/Contents')
        try:
            count(
                b'' if c is None else b'\n'.join(x.read_bytes() for x in (c if isinstance(c, pikepdf.Array) else [c])),
                res,
                0,
            )
        except Exception:
            pass
        pm, direct, stack, xs = set(), {}, [], forms(res)
        for x in ins:
            op = str(x.operator)
            if op in ('BDC', 'BMC'):
                mm = (
                    tagfix.bdc_mcid(x.operands, res) if op == 'BDC' else None
                )  # a named property list too (review 04 H1)
                if mm is not None:
                    pm.add(mm)
                    stack.append('mc')
                else:
                    stack.append('art' if x.operands and str(x.operands[0]) == '/Artifact' else 'x')
            elif op == 'EMC':
                if stack:
                    stack.pop()
            elif op == 'Do' and x.operands:
                f = xs.get(str(x.operands[0]))
                if f is not None:
                    direct.setdefault(f.objgen, [f, False])[1] |= any(t in ('mc', 'art') for t in stack)
        src = collections.Counter(pm)
        where = {}
        seen = set(direct)

        def nest(f, r, d):
            for nm in DO.findall(raw(f)):
                g = forms(f.get('/Resources') or r).get('/' + nm.decode('latin-1'))
                if g is None or g.objgen in seen:
                    continue
                seen.add(g.objgen)
                src.update(
                    tagfix.form_mcids(g, g.get('/Resources') or f.get('/Resources') or r, raw(g))
                )  # named too (review 06 §2)
                if d < 4:
                    nest(g, g.get('/Resources') or r, d + 1)

        for og, (f, _in) in direct.items():
            ms = tagfix.form_mcids(f, f.get('/Resources') or res, raw(f))
            src.update(ms)
            for m in ms:
                where[m] = og
            nest(f, f.get('/Resources') or res, 1)
        per[i] = (pm, direct, src, where)
    out_ = {}
    for i, (pm, direct, src, where) in per.items():
        for m, og in where.items():
            if m in pm or src[m] != 1 or direct[og][1] or uses[og] != 1:
                continue
            if (og, m) not in owner_stm or stm_page.get((og, m)) != i or (i, m) in owner:
                continue
            out_[(i, m)] = og
    return out_


run_form = _run_form()


def own_of(k):
    """The tag over run k = (page, MCID): its page-level owner, or for a form run its /MCR … /Stm owner (#165)."""
    if k in owner:
        return owner[k]
    return owner_stm.get((run_form[k], k[1])) if k in run_form else None


def marks_lang(k):
    """The /Lang inside run k's own marks, in the page's content or, for a form run, in the form's (#165)."""
    if k in _BDC_LANG:
        return _BDC_LANG[k]
    return _BDC_LANG_F.get((run_form[k], k[1])) if k in run_form else None


# language tags (#118, WCAG 3.1.2): every Span apply.py tagged holds exactly its place's characters, carries its language,
# and no /Lang inside its marked content names another language (review 02, H1: a marked-content /Lang would override the
# element's). Publishers' own tags whose marks name another language are counted and listed, not ranked (they come from
# the book, and go to the language step as existing tags). Every /Lang on an element or in marks must be a BCP 47 tag.
def _lang_section():
    def same_lang(a, b):
        return scripts_primary(a) == scripts_primary(b)

    def scripts_primary(t):
        return re.split(r'[-_]', str(t or '').strip())[0].lower()

    written = (_alog.get('language_parts') or {}).get('spans') or []
    mism, by_lang = [], collections.Counter()
    first_at = _ORD

    def squash(t):
        return re.sub(r'\s+', '', t or '')

    for sp in written:
        k = (sp['page'], sp['mcid'])
        by_lang[sp['lang']] += 1
        if sp.get('segments'):  # one Span over several runs (#150, #161; review 02 M2): checked exactly, no walk up
            keys = [(sp['page'], x) for x in sp.get('mcids') or []]
            chil = sp.get('children') or []  # #170: letters-only child tags moved in whole, at their place in the Span
            ogs = {own_of(kk) for kk in keys}  #   (found by place and runs: the saved file numbers its objects anew)
            if not keys and chil:  # only children: the Span is the parent of the tag over the first one's run
                o_ = own_of((sp['page'], chil[0]['mcids'][0]))
                e0 = pdf.get_object(o_) if o_ else None
                ogs = {e0.P.objgen} if e0 is not None and isinstance(e0.get('/P'), pikepdf.Dictionary) else {None}
            el = pdf.get_object(next(iter(ogs))) if len(ogs) == 1 and None not in ogs else None
            elk_ = (
                (list(el.get('/K')) if isinstance(el.get('/K'), pikepdf.Array) else [el.get('/K')])
                if el is not None
                else []
            )
            ch_el = [
                (
                    ch,
                    elk_[ch['at']]
                    if 0 <= ch['at'] < len(elk_)
                    and isinstance(elk_[ch['at']], pikepdf.Dictionary)
                    and '/S' in elk_[ch['at']]
                    else None,
                )
                for ch in chil
            ]
            par = el.get('/P') if el is not None else None
            kk_ = el.get('/K') if el is not None else None
            # each kid as (stream, MCID): a page MCID, or an /MCR … /Stm into the form that draws the run (#165)
            kid_m = (
                [
                    (None, int(x)) if isinstance(x, int) else ((x.Stm.objgen if '/Stm' in x else None), int(x.MCID))
                    for x in (list(kk_) if isinstance(kk_, pikepdf.Array) else [kk_])
                    if isinstance(x, int) or (isinstance(x, pikepdf.Dictionary) and '/MCID' in x)
                ]
                if el is not None
                else []
            )
            ch_why = None
            if ch_el and el is not None:  # each child: at its place in the Span's /K, its /P the Span, its own runs
                elk = list(el.get('/K')) if isinstance(el.get('/K'), pikepdf.Array) else [el.get('/K')]
                for ch, e_ in ch_el:
                    ek = (
                        (list(e_.get('/K')) if isinstance(e_.get('/K'), pikepdf.Array) else [e_.get('/K')])
                        if e_ is not None
                        else []
                    )
                    em = [
                        int(x) if isinstance(x, int) else int(x.MCID)
                        for x in ek
                        if isinstance(x, int) or (isinstance(x, pikepdf.Dictionary) and '/MCID' in x)
                    ]
                    if e_ is None:
                        ch_why = 'a child tag is not where the place had it'
                        break
                    if any(isinstance(x, pikepdf.Dictionary) and '/S' in x for x in ek):
                        ch_why = 'a child tag holds another tag'
                        break  # #176 review 03 L2: one level
                    if (
                        not (isinstance(e_.get('/P'), pikepdf.Dictionary) and e_.P.objgen == el.objgen)
                        or em != ch['mcids']
                    ):
                        ch_why = 'a child tag holds other runs'
                        break
                order = []  # every run the Span reads, in its order: its own and its children's
                for x in elk:
                    if isinstance(x, int) or (isinstance(x, pikepdf.Dictionary) and '/MCID' in x):
                        order.append((sp['page'], int(x) if isinstance(x, int) else int(x.MCID)))
                    elif isinstance(x, pikepdf.Dictionary):
                        ch = next((c for c, e_ in ch_el if e_ is not None and e_.objgen == x.objgen), None)
                        if ch:
                            order += [(sp['page'], m_) for m_ in ch['mcids']]
                all_keys = order
            else:
                all_keys = keys
            pos_ = [first_at.get(kk) for kk in all_keys]
            got = ''.join(t for kk in all_keys for t in _TXT.get(kk, ()))
            why = None
            if el is None:
                why = 'not in the tag tree' if None in ogs else 'its runs sit under different tags'
            elif ch_why:
                why = ch_why
            elif str(el.get('/Lang', '')) != sp['lang']:
                why = f'its tag says {str(el.get("/Lang", "")) or "no language"}'
            elif kid_m != [(run_form.get(kk), kk[1]) for kk in keys]:
                why = 'its tag holds other runs'
            elif (
                par is None
                or (sp.get('parent_type') and str(par.get('/S', '')).lstrip('/') != sp['parent_type'])
                or not any(
                    isinstance(x, pikepdf.Dictionary) and x.objgen == el.objgen
                    for x in (list(par.get('/K')) if isinstance(par.get('/K'), pikepdf.Array) else [par.get('/K')])
                )
            ):
                why = 'its tag is not where the place was'
            elif None in pos_ or pos_ != sorted(pos_):
                why = 'its runs are not in reading order'
            elif squash(got) != squash(sp['text']):
                why = 'its marked content holds other text'
            elif any(marks_lang(kk) and not same_lang(marks_lang(kk), sp['lang']) for kk in all_keys):
                why = f'its marked content says {next(marks_lang(kk) for kk in all_keys if marks_lang(kk))}'
            if why:
                mism.append(
                    {'page': sp['page'], 'mcid': sp['mcid'], 'lang': sp['lang'], 'text': sp['text'][:80], 'why': why}
                )
            continue
        og = own_of(k)
        el = pdf.get_object(og) if og else None
        for _ in range(4):  # a run split under its Span: its first piece may sit in a part's Span below it
            if el is None or str(el.get('/Lang', '')) == sp['lang'] or not sp.get('mcids'):
                break
            el = el.get('/P')
        keys = [
            (sp['page'], x) for x in sp.get('mcids') or [sp['mcid']]
        ]  # a run tagged whole, then split under its Span
        got = ''.join(t for kk in keys for t in _TXT.get(kk, ()))
        why = None
        if el is None:
            why = 'not in the tag tree'
        elif str(el.get('/Lang', '')) != sp['lang']:
            why = f'its tag says {str(el.get("/Lang", "")) or "no language"}'
        elif got != sp['text']:
            why = 'its marked content holds other text'
        elif any(marks_lang(kk) and not same_lang(marks_lang(kk), sp['lang']) for kk in keys):
            why = f'its marked content says {next(marks_lang(kk) for kk in keys if marks_lang(kk))}'
        if why:
            mism.append(
                {'page': sp['page'], 'mcid': sp['mcid'], 'lang': sp['lang'], 'text': sp['text'][:80], 'why': why}
            )
    haw_el = ((_alog.get('haw_elements') or {}).get('elements')) or []
    mine = {(sp['page'], x) for sp in written for x in sp.get('mcids') or [sp['mcid']]} | {
        tuple(k) for e in haw_el for k in e.get('keys') or []
    }
    conflicts, invalid = [], collections.Counter()
    langs_seen = collections.Counter()
    for k, og in owner.items():
        el = pdf.get_object(og)
        if '/Lang' not in el:
            continue
        if k in mine:
            continue
        if k in _BDC_LANG and not same_lang(_BDC_LANG[k], el.Lang):
            conflicts.append({'page': k[0], 'mcid': k[1], 'tag': str(el.Lang), 'marks': _BDC_LANG[k]})
    for k, v in _BDC_LANG.items():
        langs_seen[v] += 1
        if langtag.norm(v) is None:
            invalid[v] += 1
    for og in set(owner.values()):
        el = pdf.get_object(og)
        if '/Lang' in el and langtag.norm(str(el.Lang)) is None:
            invalid[str(el.Lang)] += 1
    # whole elements tagged haw on page-read pages (apply.py haw_elements, review 08 H2): each still says haw, and no marks
    # under it name another language
    for e in haw_el:
        ks = [tuple(k) for k in e.get('keys') or []]
        og = own_of(ks[0]) if ks else None
        el = pdf.get_object(og) if og else None  # a form run too (#166)
        why = None
        if el is None:
            why = 'not in the tag tree'
        elif str(el.get('/Lang', '')) != 'haw':
            why = f'its tag says {str(el.get("/Lang", "")) or "no language"}'
        elif any(marks_lang(k) and not same_lang(marks_lang(k), 'haw') for k in ks):
            why = f'its marked content says {next(marks_lang(k) for k in ks if marks_lang(k))}'
        if why:
            mism.append(
                {
                    'page': e.get('page'),
                    'mcid': ks[0][1] if ks else None,
                    'lang': 'haw',
                    'text': str(e.get('text') or '')[:80],
                    'why': why,
                }
            )
    return {
        'spans_written': len(written),
        'haw_elements': len(haw_el),
        'not_in_tree': sum(
            1 for x in mism if x['why'] == 'not in the tag tree'
        ),  # content not tagged: a failed tagging safety check (Patrick, review 10 H1)
        'by_language': dict(by_lang),
        'all_match': not mism,
        'mismatches': len(mism),
        'mismatch_pages': sorted({x['page'] for x in mism if isinstance(x.get('page'), int)}),
        'mismatch_examples': mism[:20],
        'publisher_conflicts': len(conflicts),
        'publisher_conflict_examples': conflicts[:10],
        'marks_with_lang': sum(langs_seen.values()),
        'marks_languages': dict(langs_seen.most_common(8)),
        'invalid_values': dict(invalid),
    }


out['language'] = _lang_section()


def _span_mism(recs):
    """#176, #180: every Span apply.py wrote with its own spoken text (a line-end pair, or a heading's corrected words): in the
    tree, carrying the planned spoken text, holding exactly its runs (and the child tags it took in whole), under the
    element it was planned in (or a language Span there, case B), and its spoken text passing sponsor rule 1."""
    mism = []
    for r in recs:
        keys = [(r['page'], m) for m in r.get('mcids') or []]
        ogs = {own_of(k) for k in keys}
        if not keys and r.get(
            'children'
        ):  # every piece a child tag (halves tagged whole): the pair Span is their parent
            o_ = own_of((r['page'], r['children'][0]['mcids'][0]))
            e0 = pdf.get_object(o_) if o_ else None
            ogs = {e0.P.objgen} if e0 is not None and isinstance(e0.get('/P'), pikepdf.Dictionary) else {None}
        el = pdf.get_object(next(iter(ogs))) if len(ogs) == 1 and None not in ogs else None
        why = None
        if el is None:
            why = 'not in the tag tree' if None in ogs or not ogs else 'its runs sit under different tags'
        elif str(el.get('/ActualText', '')) != r['spoken']:
            why = 'its spoken text is not the joined word'
        elif mapped(str(el.get('/S', '')).lstrip('/')) != 'Span':
            why = 'its tag is not a Span'
        elif str(el.get('/Lang', '')) != str(r.get('lang') or ''):
            why = f'its tag says {str(el.get("/Lang", "")) or "no language"}'
        else:
            ks = list(el.get('/K')) if isinstance(el.get('/K'), pikepdf.Array) else [el.get('/K')]
            order, kid_m = [], []
            chil = {c_['at']: c_ for c_ in r.get('children') or []}
            for n_, x in enumerate(ks):
                if isinstance(x, int) or (isinstance(x, pikepdf.Dictionary) and '/MCID' in x):
                    m_ = int(x) if isinstance(x, int) else int(x.MCID)
                    kid_m.append(m_)
                    order.append((r['page'], m_))
                elif isinstance(x, pikepdf.Dictionary) and '/S' in x:
                    c_ = chil.get(n_)
                    ek = list(x.get('/K')) if isinstance(x.get('/K'), pikepdf.Array) else [x.get('/K')]
                    if c_ is None:
                        why = 'it holds a tag the pair did not have'
                        break
                    if '/Lang' in x and str(x.Lang) != str(r.get('lang') or ''):
                        why = f'a child tag says {x.Lang}'
                        break  # review 05 L2: wrapped halves
                    if any(isinstance(y, pikepdf.Dictionary) and '/S' in y for y in ek):
                        why = 'a child tag holds another tag'
                        break
                    em = [
                        int(y) if isinstance(y, int) else int(y.MCID)
                        for y in ek
                        if isinstance(y, int) or (isinstance(y, pikepdf.Dictionary) and '/MCID' in y)
                    ]
                    if em != c_['mcids'] or not (
                        isinstance(x.get('/P'), pikepdf.Dictionary) and x.P.objgen == el.objgen
                    ):
                        why = 'a child tag holds other runs'
                        break
                    order += [(r['page'], m_) for m_ in em]
            if why is None:
                par = el.get('/P')
                ptype = str(par.get('/S', '')).lstrip('/') if isinstance(par, pikepdf.Dictionary) else None
                if kid_m != (r.get('mcids') or []):
                    why = 'its tag holds other runs'
                elif ptype != r.get('parent_type') and not (
                    r.get('case') == 'B'
                    and isinstance(par, pikepdf.Dictionary)
                    and '/Lang' in par
                    and isinstance(par.get('/P'), pikepdf.Dictionary)
                    and str(par.P.get('/S', '')).lstrip('/') == r.get('parent_type')
                ):
                    why = 'its tag is not where the pair was'
                else:
                    cs = [c for k in order for c in _HYC.get(k, ())]
                    got = ''.join(c['text'] for c in cs)
                    if re.sub(r'\s+', '', got) != re.sub(r'\s+', '', r['text']):
                        why = 'its marked content holds other text'
                    elif not hyphens.spoken_matches_print(r['spoken'], cs):
                        why = 'its spoken text adds or changes words (sponsor rule 1)'
        if why:
            mism.append({'page': r['page'], 'word': r['text'], 'spoken': r['spoken'], 'why': why})
    return mism


_hy = verifyhyphens.hyphen_section(_alog.get('hyphens') or {}, _span_mism)
if _hy is not None:
    out['hyphens'] = _hy
_swv = verifyhyphens.split_section(_SWL, _span_mism)
if _swv is not None:
    out['split_words'] = _swv
out['untagged_objects'] = {
    'total': sum(free.values()),
    'by_kind': dict(free),
    'top_pages': [[p, dict(c)] for p, c in sorted(free_pages.items(), key=lambda kv: -sum(kv[1].values()))[:8]],
}


def _glyph_count(f):
    """Glyphs in an embedded font program; None if there is none; 'unreadable' if it can't be read."""
    d = f.get('/FontDescriptor')
    if str(f.get('/Subtype')) == '/Type0':
        d = f.DescendantFonts[0].get('/FontDescriptor')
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

            return TTFont(io.BytesIO(d.FontFile2.read_bytes())).getGlyphOrder().__len__()
    except Exception:
        return 'unreadable'
    return None


STD_ENC = {'/WinAnsiEncoding', '/MacRomanEncoding', '/MacExpertEncoding'}


def _unicode_from_encoding(f):
    """A simple, non-symbolic font whose encoding is WinAnsi, MacRoman or MacExpert with no /Differences: every code's
    character is fixed by that standard encoding, so no ToUnicode map is needed. Anything else needs one."""
    if str(f.get('/Subtype')) not in ('/Type1', '/TrueType', '/MMType1'):
        return False
    enc = f.get('/Encoding')
    if isinstance(enc, pikepdf.Name):
        std = str(enc) in STD_ENC
    elif isinstance(enc, pikepdf.Dictionary):
        std = '/Differences' not in enc and str(enc.get('/BaseEncoding')) in STD_ENC
    else:
        return False  # missing: the font program's own (possibly custom) encoding
    d = f.get('/FontDescriptor')
    return std and d is not None and not (int(d.get('/Flags', 0)) & 4)  # bit 3: symbolic


font_pages = {
    k: collections.defaultdict(set) for k in ('no_ToUnicode', 'not_embedded')
}  # of these font objects only: another of the same name may be sound
fonts_out = {'no_ToUnicode': [], 'not_embedded': [], 'only_notdef': [], 'no_ToUnicode_not_needed': [], 'unreadable': []}
for og, f in font_obj.items():
    name = fontname.short(f)
    u = font_use[og]
    d = f.DescendantFonts[0].get('/FontDescriptor') if str(f.get('/Subtype')) == '/Type0' else f.get('/FontDescriptor')
    embedded = d is not None and any(k in d for k in ('/FontFile', '/FontFile2', '/FontFile3'))
    if '/ToUnicode' not in f:
        fonts_out['no_ToUnicode_not_needed' if _unicode_from_encoding(f) else 'no_ToUnicode'].append(name)
    if '/ToUnicode' not in f:
        font_pages['no_ToUnicode'][name] |= u['pages']
    if not embedded:
        fonts_out['not_embedded'].append(name)
        font_pages['not_embedded'][name] |= u['pages']
    elif (gc := _glyph_count(f)) == 'unreadable':
        fonts_out['unreadable'].append({'font': name, 'render_modes': sorted(u['modes']), 'pages': len(u['pages'])})
    elif gc == 1:  # the program holds nothing but .notdef: every glyph it is asked for is undefined
        fonts_out['only_notdef'].append(
            {
                'font': name,
                'glyph_references': u['refs'],
                'text_operators': u['ops'],
                'pages': len(u['pages']),
                'first_pages': sorted(u['pages'])[:8],
                'render_modes': dict(u['modes']),
                'has_ToUnicode': '/ToUnicode' in f,
            }
        )
agg = collections.defaultdict(
    lambda: {
        'font': None,
        'glyph_references': 0,
        'text_operators': 0,
        'pages': set(),
        'render_modes': collections.Counter(),
        'has_ToUnicode': True,
    }
)
for x in fonts_out['only_notdef']:
    a = agg[x['font']]
    a['font'] = x['font']
    a['glyph_references'] += x['glyph_references']
    a['text_operators'] += x['text_operators']
    a['pages'] |= set(x['first_pages'])
    a['render_modes'].update(x['render_modes'])
    a['has_ToUnicode'] &= x['has_ToUnicode']
pages_by_font = collections.defaultdict(set)
for og, f in font_obj.items():
    pages_by_font[fontname.short(f)] |= font_use[og]['pages']
out['fonts'] = {
    'no_ToUnicode': sorted(set(fonts_out['no_ToUnicode'])),
    'not_embedded': sorted(set(fonts_out['not_embedded'])),
    'no_ToUnicode_not_needed': sorted(set(fonts_out['no_ToUnicode_not_needed'])),
    **{
        f'{k}_pages': ps
        for k in ('no_ToUnicode', 'not_embedded')
        if (ps := sorted({p for n in fonts_out[k] for p in font_pages[k][n]}))
    },  # #227: for the row a person reads
    'unreadable': fonts_out['unreadable'],
    'only_notdef': [
        {
            **{k: v for k, v in a.items() if k not in ('pages', 'render_modes')},
            'pages': len(pages_by_font[a['font']]),
            'first_pages': sorted(pages_by_font[a['font']])[:8],
            'render_modes': dict(a['render_modes']),
        }
        for a in agg.values()
    ],
}
# the hidden OCR layer of a scanned page (text drawn only in render mode 3) whose font program defines no glyph
out['fonts']['ocr_overlay_undefined'] = [
    {'font': a['font'], 'glyph_references': a['glyph_references'], 'pages': a['pages']}
    for a in out['fonts']['only_notdef']
    if set(a['render_modes']) == {3}
]


# 5 structure: empty tags, paragraphs holding nothing but figures, captions not grouped with a figure, URL-only links
def _kids(n):
    k = n.get('/K')
    return [] if k is None else (list(k) if isinstance(k, pikepdf.Array) else [k])


def _is_el(k):
    return (
        isinstance(k, pikepdf.Dictionary) and '/S' in k and str(k.get('/Type', '/StructElem')) not in ('/MCR', '/OBJR')
    )


# Pages for the rows a person reads: a tag's own /Pg. A tag that holds a figure or other content and has no /Pg of its own
# takes the page of the figure inside it, else of the first content inside it. An empty tag takes its parent's /Pg (one
# step up, never a Sect further up that only stores the page it starts on). None when that is missing too.
def _own_pg(n):
    try:
        return pidx.get(n.Pg.objgen) if '/Pg' in n else None
    except Exception:
        return None


def _first_pg(n, d=0):  # n's own page, else the page of the first content inside it, in tree order
    p = _own_pg(n)
    if p is not None or d > 60:
        return p
    for k in _kids(n):
        if not isinstance(k, pikepdf.Dictionary):
            continue
        t = str(k.get('/Type', ''))
        if t in ('/MCR', '/OBJR'):
            p = _own_pg(k)
            if p is None and t == '/OBJR':
                try:
                    p = pidx.get(k.Obj.P.objgen) if '/P' in k.Obj else None
                except Exception:
                    p = None
            if p is not None:
                return p
        elif _is_el(k) and (p := _first_pg(k, d + 1)) is not None:
            return p
    return None


def _first_figure(n, d=0):
    for k in _kids(n):
        if _is_el(k):
            if mapped(str(k.S).lstrip('/')) == 'Figure':
                return k
            if d < 60 and (f := _first_figure(k, d + 1)) is not None:
                return f
    return None


def _holder_pg(n):  # a tag that holds something
    p = _own_pg(n)
    if p is not None:
        return p
    f = _first_figure(n)
    if f is not None and (p := _first_pg(f)) is not None:
        return p
    return _first_pg(n)


def _empty_pg(n, par):  # a tag with nothing inside
    p = _own_pg(n)
    return p if p is not None or par is None else _own_pg(par)


el_type, empty_el, fig_only, cap_loose = {}, [], [], []
stk = [(k, None) for k in reversed(_kids(st))]
_SIB = {}
while stk:
    n, par = stk.pop()
    if not _is_el(n):
        continue
    s_ = mapped(str(n.S).lstrip('/'))
    el_type[n.objgen] = s_
    ks = _kids(n)
    els = [k for k in ks if _is_el(k)]
    if (
        not ks and '/Alt' not in n and '/ActualText' not in n and s_ not in ('TD', 'TH')
    ):  # an empty table cell is normal
        empty_el.append({'page': _empty_pg(n, par), 'tag': str(n.S).lstrip('/')})
    if s_ == 'P' and els and len(els) == len(ks) and all(mapped(str(k.S).lstrip('/')) == 'Figure' for k in els):
        fig_only.append({'page': _holder_pg(n), 'tag': str(n.S).lstrip('/'), 'figures': len(els)})
    if s_ == 'Caption':
        pt_ = mapped(str(par.S).lstrip('/')) if par is not None else 'root'
        if par is not None and par.objgen not in _SIB:  # #167: a parent's kid types once, not once per caption
            _SIB[par.objgen] = [mapped(str(k.S).lstrip('/')) for k in _kids(par) if _is_el(k)]
        sib = _SIB[par.objgen] if par is not None else []
        if pt_ not in ('Figure', 'Table', 'L', 'TOC', 'Formula') and not any(
            x in ('Figure', 'Table', 'Formula') for x in sib
        ):
            cap_loose.append({'page': _holder_pg(n), 'parent': pt_})
    for k in reversed(ks):
        stk.append((k, n))
url_links = linknames.only_addresses(
    (live[og], pdf.get_object(og)) for og in live if str(pdf.get_object(og).get('/Subtype')) == '/Link'
)
# #227: a "link object" link that apply.py named by its address: listed with the other new names, and no open work of its own
_BY_ADDRESS = collections.Counter(
    (p_, x['name']) for x in _alog.get('links_named') or [] for p_ in x.get('areas') or []
)


def _by_address(u):
    k = (u['page'], u['contents'])
    _BY_ADDRESS[k] -= 1
    return _BY_ADDRESS[k] >= 0


url_links = [u for u in url_links if not _by_address(u)]


# tables whose every cell is empty (empty cells inside a real table are normal and not counted above)
def _has_content(n, d=0):
    for k in _kids(n):
        if isinstance(k, int) or (isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) in ('/MCR', '/OBJR')):
            return True
        if _is_el(k) and (d > 60 or _has_content(k, d + 1)):
            return True
    return False


empty_tables = []
stk = [(k, None) for k in _kids(st)]
while stk:
    n, par = stk.pop()
    if not _is_el(n):
        continue
    if mapped(str(n.S).lstrip('/')) == 'Table' and not _has_content(n):
        empty_tables.append({'page': _empty_pg(n, par)})
    for k in _kids(n):
        stk.append((k, n))
# the tag-tree index must point only into the tree: a ParentTree or IDTree entry naming a tag that is not in the tree is
# dangling; an entry for marked content that is no longer drawn (or a key nothing uses) is stale
in_tree = set(el_type)
key_page = {int(p.obj['/StructParents']): i for i, p in enumerate(pages, 1) if '/StructParents' in p.obj}
key_annot = {
    int(a.StructParent)
    for p in pages
    for a in (p.obj.get('/Annots') or [])
    if isinstance(a, pikepdf.Dictionary) and '/StructParent' in a
}
key_form = {
    int(x.StructParents)
    for p in pages
    for x in (p.obj.get('/Resources', {}).get('/XObject') or {}).values()
    if isinstance(x, pikepdf.Stream) and '/StructParents' in x
}
dangling, stale = [], 0
drawn_cache = {}


def _drawn(i):
    if i not in drawn_cache:
        res_ = strays._res(pages[i - 1])  # the page's resources: a named property list too (review 04 H1)
        drawn_cache[i] = {
            m
            for m in (tagfix.bdc_mcid(ins.operands, res_) for ins in pikepdf.parse_content_stream(pages[i - 1], 'BDC'))
            if m is not None
        }
    return drawn_cache[i]


for key, v in PT.items():
    if isinstance(v, pikepdf.Array):
        for m, el in enumerate(v):
            if isinstance(el, pikepdf.Dictionary):
                if el.objgen not in in_tree:
                    dangling.append({'index': 'ParentTree', 'key': key, 'mcid': m, 'page': key_page.get(key)})
                elif (key in key_page and m not in _drawn(key_page[key])) or (
                    key not in key_page and key not in key_form
                ):
                    stale += 1
    elif isinstance(v, pikepdf.Dictionary):
        if v.objgen not in in_tree:
            dangling.append({'index': 'ParentTree', 'key': key, 'page': None})
        elif key not in key_annot:
            stale += 1
for idk, og in idmap.items():
    if og not in in_tree:
        dangling.append({'index': 'IDTree', 'id': idk.decode('latin-1'), 'page': None})


def _id_nulls(node, acc):  # an ID that maps to nothing at all
    if '/Names' in node:
        nm = node.Names
        acc += [
            bytes(nm[j]).decode('latin-1')
            for j in range(0, len(nm), 2)
            if not isinstance(nm[j + 1], pikepdf.Dictionary)
        ]
    for k in node.get('/Kids') or []:
        _id_nulls(k, acc)
    return acc


for idk in _id_nulls(st.IDTree, []) if '/IDTree' in st else []:
    dangling.append({'index': 'IDTree', 'id': idk, 'page': None})
out['index'] = {'dangling': len(dangling), 'dangling_examples': dangling, 'stale_entries': stale}
out['structure'] = {
    'empty_tags': len(empty_el),
    'empty_tag_examples': empty_el,
    'empty_tables': empty_tables,
    'paragraphs_holding_only_figures': fig_only,
    'captions_not_grouped': cap_loose,
    'links_url_only': url_links,
}


# #209: the bibliography entries and the index apply.py tagged (lib/backmatter), each where it belongs: a BibEntry inside a P or
# LBody, holding content and no BibEntry; an Index under a grouping element, holding content and no Index. Counted under the
# Document only (a publisher's Index tags at the root, around link annotations, are not the book's index). For a person's
# information: not one of the five safety checks, which already cover what the move could break (pages, text, tag-tree index).
def _bm_count(root, whole=False):
    """(BibEntry, Index) tags under a tag tree's Document (whole: anywhere in the tree)."""
    rm = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (root.get('/RoleMap') or {}).items()}

    def mp(s):
        for _ in range(5):
            s = rm.get(s, s)
        return s

    doc = next((k for k in _kids(root) if _is_el(k) and str(k.get('/S')) == '/Document'), None)
    n = {'BibEntry': 0, 'Index': 0}
    stack = _kids(root) if whole else (_kids(doc) if doc is not None else [])
    while stack:
        x = stack.pop()
        if not _is_el(x):
            continue
        t = mp(str(x.get('/S', '')).lstrip('/'))
        if t in n:
            n[t] += 1
        stack += _kids(x)
    return n['BibEntry'], n['Index']


def _backmatter_section():
    doc = next((k for k in _kids(st) if _is_el(k) and str(k.get('/S')) == '/Document'), None)
    bib = idx = 0
    probs = []
    stack = [(k, doc) for k in _kids(doc)] if doc is not None else []
    while stack:
        n, par = stack.pop()
        if not _is_el(n):
            continue
        t = mapped(str(n.get('/S', '')).lstrip('/'))
        pt = mapped(str(par.get('/S', '')).lstrip('/'))
        if t in ('BibEntry', 'Index'):
            if t == 'BibEntry':
                bib += 1
            else:
                idx += 1
            why = None
            if not _kids(n):
                why = 'it holds nothing'
            elif t == 'BibEntry' and pt not in ('P', 'LBody'):
                why = f'it sits in {pt}, not in a paragraph or list body'
            elif t == 'Index' and pt not in ('Document', 'Part', 'Art', 'Sect', 'Div', 'Story', 'Article'):
                why = f'it sits in {pt}, not in a section'
            else:
                st_ = [x for x in _kids(n) if _is_el(x)]
                while st_ and why is None:
                    x = st_.pop()
                    if mapped(str(x.get('/S', '')).lstrip('/')) == t:
                        why = f'it holds another {t}'
                    st_ += [y for y in _kids(x) if _is_el(y)]
            if why:
                probs.append({'tag': t, 'page': _first_pg(n), 'why': why})
        stack += [(k, n) for k in _kids(n)]
    with pikepdf.open(A) as src_:  # the publisher's own, anywhere in its tree (whole=True: fishers holds 25 Index
        #   tags, 2 at the root around off-page link annotations, which go with them,
        #   and 23 in its body, one empty and removed: 22 in the result, as intended)
        o_ = src_.Root.get('/StructTreeRoot')
        ob, oi = _bm_count(o_, whole=True) if o_ is not None else (0, 0)
    al = (
        _alog.get('backmatter') or {}
    )  # compared only when the original had none (apply moves or removes the publisher's);
    #   an index split over two holders is two Index tags (index_tags)
    same = (
        None
        if al.get('off') or 'bib_entries' not in al or ob or oi
        else (al['bib_entries'] == bib and al.get('index_tags', al['index_sections']) == idx)
    )
    rb = _bm_rebuilt_check(doc)
    probs += [p_ for r in rb for p_ in r['problems']]
    return {
        'bib_entries': bib,
        'index_sections': idx,
        'in_original': {'bib_entries': ob, 'index_sections': oi},
        'problems': len(probs),
        'problem_examples': probs[:20],
        'matches_apply': same,
        **({'rebuilt': rb} if rb else {}),
    }


def _bm_rebuilt_check(doc):
    """Review 08 §3 A: each section apply.py rebuilt from the lines, read again here from the result's own characters and
    tag tree (apply's record gives only where to look, and how many entries it could not move). The section is every
    paragraph on its pages from the first entry tag to the last (a BibEntry's paragraph; for an index, each paragraph inside
    the Index). Its lines are read as apply read them (backmatter.read_entries); then every printed entry must sit wholly in
    one entry tag (a BibEntry, or an index paragraph), no entry tag may hold two entries, and no run may be held twice.
    Review 10 F5: apply's record is not taken on trust for what it lets pass. Each entry left in a paragraph with no entry
    tag must be one apply recorded as not moved or not tagged, matched by its page and opening text (a record written
    before those lists: by count only); no more than backmatter.REBUILD_REFUSED_MAX (10%) of the entries read here may be
    loose; and an entry tag whose runs give no characters, or a section whose entry tags give no printed entry, is a
    problem (a reading blind spot, as form XObjects were before cad87f0, passes nothing). A section apply rebuilt and
    then did not tag (no entry tag on its pages) is reported with no entries read and no problem: apply's log says why.
    #227: a paragraph apply left out as prose or a list of names (`left_out`) is not read as an entry when it reads so here too."""
    if doc is None or not _BMR:
        return []
    blocks = []  # (leaf paragraph, its entry tag or None, page) in document order

    def first_pg(n, inh):
        return pidx.get(n.Pg.objgen) if '/Pg' in n and n.Pg.objgen in pidx else inh

    stack = [(k, doc, first_pg(doc, None), None) for k in reversed(_kids(doc))]
    while stack:
        n, par, pg, ix = stack.pop()
        if not _is_el(n):
            continue
        pg = first_pg(n, pg)
        t = mapped(str(n.get('/S', '')).lstrip('/'))
        if t == 'Index':
            ix = n
        sub = [
            k
            for k in _kids(n)
            if _is_el(k)
            and mapped(str(k.get('/S', '')).lstrip('/'))
            not in ('BibEntry', 'Span', 'Link', 'Lbl', 'Reference', 'Note', 'Quote', 'Em', 'Strong')
        ]
        lbl_only = (
            t == 'Lbl'
            and mapped(str(par.get('/S', '')).lstrip('/')) == 'LI'
            and not any(_is_el(k) and mapped(str(k.get('/S', '')).lstrip('/')) == 'LBody' for k in _kids(par))
        )  # as apply reads it
        if (t in ('P', 'LBody') and not sub) or lbl_only:
            be = next(
                (k for k in _kids(n) if _is_el(k) and mapped(str(k.get('/S', '')).lstrip('/')) == 'BibEntry'), None
            )
            blocks.append((n, be, pg, ix))
            continue
        for k in reversed(_kids(n)):
            stack.append((k, n, pg, ix))

    def runs(n, pg, acc, depth=0):
        for k in _kids(n):
            if isinstance(k, int):
                acc.append((pg, None, k))
            elif (
                isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR'
            ):  # a run in a form XObject by its stream
                acc.append(
                    (
                        pidx.get(k.Pg.objgen, pg) if '/Pg' in k else pg,  #   (OCRmyPDF's text layer, Sample T32)
                        _skey(k.get('/Stm')),
                        int(k.MCID),
                    )
                )
            elif _is_el(k) and depth < 20:
                runs(k, first_pg(k, pg), acc, depth + 1)
        return acc

    out_ = []
    for r in _BMR:
        p0, p1 = r['pages']
        on = [b for b in blocks if b[2] is not None and p0 <= b[2] <= p1]
        if r['kind'] == 'bib':
            idx_ = [i for i, b in enumerate(on) if b[1] is not None]
            sec = on[idx_[0] : idx_[-1] + 1] if idx_ else []
            lo_ = {(x.get('page'), x.get('starts') or '') for x in r.get('left_out') or []}

            def no_entry(b):  # #227: a paragraph apply left out of the section (prose, a list of names): only one
                if b[1] is not None:
                    return False  #   it recorded, and that reads so here too; any other is read as entries are
                cs = [c for k in runs(b[0], b[2], []) for c in _BMC.get(k, [])]
                t_ = backmatter.norm(gaptext.gap_text(cs, lambda p_: _BMPG.get(p_, [])))
                k_ = re.sub(r'\s+', '', t_)[:20]
                return (
                    bool(k_)
                    and any(p_ == b[2] and re.sub(r'\s+', '', s_)[:20] == k_ for p_, s_ in lo_)
                    and bool(backmatter.names_only(t_) or backmatter.prose_paragraph(t_))
                )

            if lo_:
                sec = [b for b in sec if not no_entry(b)]
            ent_of = [b[1] if b[1] is not None else None for b in sec]
        else:
            sec = [b for b in on if b[3] is not None]
            ent_of = [b[0] for b in sec]
        units, uent, seen, probs = [], [], collections.Counter(), []
        got = collections.defaultdict(int)  # per entry tag: the characters read from its runs (review 10 F5)
        for (n, be, pg, _), et in zip(sec, ent_of):
            for k in runs(n, pg, []):
                seen[k] += 1
                units.append(_BMC.get(k, []))
                uent.append(et)
                if et is not None:
                    got[id(et)] += len(units[-1])
        unread = sum(1 for v in got.values() if not v)
        twice = [k for k, v in seen.items() if v > 1]
        if twice:
            probs.append(
                {
                    'tag': 'BibEntry' if r['kind'] == 'bib' else 'Index',
                    'page': twice[0][0],
                    'why': f'{len(twice)} runs held twice',
                }
            )
        rd = backmatter.read_entries(
            r['kind'],
            units,
            lambda cs: gaptext.gap_text(cs, lambda p_: _BMPG.get(p_, [])),
            author_heads=bool(r.get('author_heads')),
            visual=set(r.get('visual_pages') or ()),
        )
        held = collections.defaultdict(set)
        loose = 0
        loose_at = []
        gt_ = lambda cs: gaptext.gap_text(cs, lambda p_: _BMPG.get(p_, []))
        for ei, e in enumerate(rd['entries']):
            if e['kind'] != 'entry':
                continue
            ets = {id(uent[u]) if uent[u] is not None else None for u, _, _ in e['parts']}
            if ets == {None}:
                loose += 1
                cs = [units[u][k] for u, f, l in e['parts'] for k in range(f, l + 1)]
                loose_at.append((next((c['pg'] for c in cs if c.get('pg')), None), gt_(cs)))
                continue
            if len(ets) > 1:
                probs.append(
                    {
                        'tag': 'BibEntry' if r['kind'] == 'bib' else 'P',
                        'page': p0,
                        'why': 'a printed entry split over two tags',
                    }
                )
                continue
            held[next(iter(ets))].add(ei)
        merged = sum(1 for v in held.values() if len(v) > 1)
        if merged:
            probs.append(
                {
                    'tag': 'BibEntry' if r['kind'] == 'bib' else 'P',
                    'page': p0,
                    'why': f'{merged} tags hold two printed entries',
                }
            )
        tag_ = 'BibEntry' if r['kind'] == 'bib' else 'P'
        printed = sum(1 for e in rd['entries'] if e['kind'] == 'entry')
        allowed = (r.get('cannot_move') or 0) + (
            r.get('not_tagged') or 0
        )  # entries not moved, and those the re-plan left untagged
        cap = backmatter.REBUILD_REFUSED_MAX
        listed = r.get('cannot_move_entries') is not None or r.get('not_tagged_entries') is not None
        if listed:  # each loose entry matched to one apply recorded, by page and opening text
            key = lambda t: re.sub(r'\s+', '', t or '')[:20]
            rec_ = collections.Counter(
                (x.get('page'), key(x.get('starts')))
                for x in (r.get('cannot_move_entries') or []) + (r.get('not_tagged_entries') or [])
            )
            unmatched = 0
            for pg_, t_ in loose_at:
                kt = key(t_)  # review 12 F16: require >= 4 chars on both sides so empty/short keys never match
                hit = next(
                    (
                        k
                        for k, v in rec_.items()
                        if v
                        and k[0] == pg_
                        and len(k[1]) >= 4
                        and len(kt) >= 4
                        and (k[1].startswith(kt) or kt.startswith(k[1]))
                    ),
                    None,
                )
                if hit is None:
                    unmatched += 1
                else:
                    rec_[hit] -= 1
            if unmatched:
                probs.append(
                    {
                        'tag': tag_,
                        'page': p0,
                        'why': f'{unmatched} printed entries in no entry tag that apply did not record as not moved or not tagged',
                    }
                )
        elif loose > allowed:
            probs.append(
                {'tag': tag_, 'page': p0, 'why': f'{loose} printed entries in no entry tag ({allowed} recorded)'}
            )
        if printed and loose > cap * printed:
            probs.append(
                {
                    'tag': tag_,
                    'page': p0,
                    'why': f'{loose} of {printed} printed entries in no entry tag (more than {cap:.0%})',
                }
            )
        if sec and printed == 0:  # entry tags there, and no printed entry read from them: a reading blind spot
            probs.append({'tag': tag_, 'page': p0, 'why': 'no printed entries read in a rebuilt section'})
        if unread:
            probs.append({'tag': tag_, 'page': p0, 'why': f'{unread} entry tags whose text was not read'})
        out_.append(
            {
                'kind': r['kind'],
                'heading': r['heading'],
                'pages': r['pages'],
                'printed_entries': printed,
                'entry_tags': len(held),
                'not_moved': loose,
                'problems': probs,
            }
        )
    return out_


out['backmatter'] = _backmatter_section()
_INLINE = {'Span', 'Link', 'Reference', 'Quote', 'Code', 'Em', 'Strong', 'Sub', 'Annot', 'Ruby', 'Warichu'}


def _note_lines_check(_NL=_NL, _NLP=_NLP, chapter=False):
    """#227: the notes apply.py built from their printed lines, read again here from the result's own characters and tag tree
    (apply's record gives only the pages, and the notes it left). Every printed note must sit wholly in one Note, no Note may
    hold two or none, no run may be held twice, and a printed note in no Note must be one apply recorded, by its page and
    opening text. The pages after the last one are read as apply read them: only the last note may run on there. A line a person
    kept readable is no part of the note it stands in, as for apply (keeplines.kept_units).
    chapter: _NL is one chapter's section, _NLP its pages; its heading and its end are found again here."""
    if not _NLP:
        return None
    p0, p1 = _NL['pages']
    units, heads, tag, owns, probs = [], {}, [], [], []
    stack = [(k, None, '', None, None) for k in reversed(_kids(st))]
    seen, ids = collections.Counter(), {}

    def problem(pg, why):
        probs.append({'tag': 'Note', 'page': pg, 'why': why})

    def put(pg, m, k, note, head, own):
        if pg not in _NLP:
            return
        seen[pg, m, k] += 1
        if head:
            heads[len(units)] = head
        units.append(_BMC.get((pg, m, k), []))
        tag.append(note)
        owns.append(own)

    while stack:
        n, pg, head, note, own = stack.pop()
        if isinstance(n, int):
            put(pg, None, n, note, head, own)
            continue
        if not isinstance(n, pikepdf.Dictionary):
            continue
        if '/Pg' in n and n.Pg.objgen in pidx:
            pg = pidx[n.Pg.objgen]
        if not _is_el(n):
            if '/MCID' in n:
                put(pg, _skey(n.get('/Stm')), int(n.MCID), note, head, own)
            continue
        t = mapped(str(n.get('/S', '')).lstrip('/'))
        if t in notelines.NOT_READ:
            continue
        if t == 'Note':
            if note is not None:
                problem(_first_pg(n), 'it sits in another Note')
            note = n.objgen
            ids[note] = _first_pg(n)
        if t not in _INLINE:
            own = n.objgen
        head = head or (t if re.fullmatch(r'H[1-6]?' if chapter else r'H[1-6]?|Title', t) else '')
        for k in reversed(_kids(n)):
            stack.append((k, pg, head, note, own))
    twice = [k for k, v in seen.items() if v > 1]
    if twice:
        problem(twice[0][0], f'{len(twice)} runs held twice')

    def said(cs):
        return gaptext.gap_text(cs, lambda p_: _BMPG.get(p_, []))

    alone = keeplines.kept_units(
        _alog.get('lines_kept') or [], units, {u for u, held_by in enumerate(tag) if held_by is not None}, _BMPG, _BMV
    )
    if chapter:
        size = collections.Counter()
        for cs, o in zip(units, owns):
            size[o] += sum(1 for c in cs if str(c.get('text') or '').strip())

        def whole(l):
            return len({owns[u] for u, _ in l['chars']}) == 1 and len(l['chars']) == size[owns[l['chars'][0][0]]]

        r = notelines.read_chapter(units, heads, said, p0, whole, repeats=alone)
        if r is None:
            problem(p0, 'its "Notes" heading was not found again')
            return {'pages': [p0, p1], 'printed_notes': 0, 'problems': probs}
    else:
        r = notelines.read_notes(units, heads, said, last=p1, ends_at=_NL.get('ends_at'), repeats=alone)
    if r['why']:
        problem(p0, f'the notes were not read again ({r["why"]})')
        return {'pages': [p0, p1], 'printed_notes': r['notes'], 'problems': probs}
    in_ = collections.defaultdict(set)  # each printed group's Note tags, and each Note's printed groups
    for (u, _), (g, _) in r['of'].items():
        in_[g].add(tag[u])
    held, loose = collections.defaultdict(set), []
    for g, ts_ in in_.items():
        x = r['groups'][g]
        for t in ts_ - {None}:
            held[t].add(g)
        if x['kind'] == 'beyond':
            continue  # looked at below: in a Note that starts before, or none of this check's
        if x['kind'] == 'note' and ts_ == {None}:
            loose.append((x['page'], r['line_text'][x['paras'][0][0]]))
        elif len(ts_) > 1:
            problem(x['page'], 'a printed note split over two tags')
        elif x['kind'] != 'note' and ts_ != {None}:
            problem(x['page'], 'text that is not one printed note is in a Note')
    held = {t: gs for t, gs in held.items() if any(r['groups'][g]['kind'] != 'beyond' for g in gs)}
    for t, gs in held.items():
        if any(r['groups'][g]['kind'] == 'beyond' for g in gs):
            problem(ids[t], 'it also holds text after the last note')
        elif len(gs) > 1:
            problem(ids[t], 'it holds two printed notes')
    for t, pg in ids.items():
        if p0 <= (pg or 0) <= p1 and pg in _NLP and t not in held:
            problem(pg, 'its text was not read')
    rec = collections.Counter((x['page'], re.sub(r'\s+', '', x['starts'])[:20]) for x in _NL.get('unsure') or [])
    for pg, t in loose:
        k = (pg, re.sub(r'\s+', '', t)[:20])
        if rec[k]:
            rec[k] -= 1
        else:
            problem(pg, 'a printed note in no Note that the build did not record')
    # a second count that doesn't use the reader's run of numbers: the printed lines in the notes that open with a number,
    # against the notes that start on the page
    line_g = {i: g for g, x in enumerate(r['groups']) for p in x['paras'] for i in p}
    more = collections.Counter()
    for i, t in enumerate(r['line_text']):
        g = line_g.get(i)
        if g is not None and r['groups'][g]['kind'] == 'note' and re.match(r'\d{1,3}\s?[a-d]?\s?[.)]\s', t):
            more[r['read'][i]['pg']] += 1
    more.subtract(collections.Counter(x['page'] for x in r['groups'] if x['kind'] == 'note'))
    for pg, n in sorted(more.items()):
        if n >= 3:
            problem(pg, f'{n} more lines open with a number than notes start on the page')
    if len(held) != _NL['notes']:
        problem(p0, f'{len(held)} Note tags where the build recorded {_NL["notes"]}')
    if chapter and held:  # no next number closes a chapter's last note
        for pg, t in _last_note(units, tag, said):
            problem(pg, f'the last note may hold another one, whose number was misread: "{t}"')
    return {
        'pages': [p0, p1],
        'printed_notes': r['notes'],
        'note_tags': len(held),
        'not_tagged': len(loose),
        'tag_pages': sorted({ids[t] for t in held if ids[t]}),
        'problems': probs,
    }


def _last_note(units, tag, said):
    """The lines in a section's last Note tag that open with a short mark where the notes' numbers stand, after a line that ends
    a sentence: told from the finished tags alone, not from the numbers the build read."""
    lines = backmatter.read_lines(units, visual={c['pg'] for cs in units for c in cs})
    text, by, first = (
        [said(backmatter.line_chars(l, units)).strip() for l in lines],
        collections.defaultdict(list),
        collections.defaultdict(list),
    )
    for i, l in enumerate(lines):
        t = collections.Counter(tag[u] for u, _ in l['chars']).most_common(1)[0][0]
        if t is not None:
            by[t].append(i)
    if not by:
        return []
    for ii in by.values():
        first[lines[ii[0]]['pg'], lines[ii[0]]['col']].append(lines[ii[0]]['x'])
    out_, ii = [], by[max(by, key=lambda t: by[t][0])]
    for a, b in zip(ii, ii[1:]):
        m = re.match(r'\W{0,2}([^\s.,;:()]{1,4}|\S \S)\s?[.)\]]\s*(\S)', text[b])
        xs = first.get((lines[b]['pg'], lines[b]['col']))
        if not m or m.group(1).lower() in notelines.NOT_NUMBERS or not re.search(r'[.!?]["”’\')\]]*$', text[a]):
            continue
        if re.fullmatch(r'[^\W\d_]{4}|[A-Z]', m.group(1)) or m.group(1).isalpha() and m.group(2).isdigit():
            continue  # a word, a person's initial, "c. 1920"
        if xs is None or min(abs(lines[b]['x'] - x) for x in xs) <= notelines.X_TOL:
            out_.append((lines[b]['pg'], text[b][:40]))
    return out_


_nl = _note_lines_check()
if _NLC:
    _nl = {
        **(_nl or {}),
        'chapters': [_note_lines_check(s_, set(range(s_['pages'][0], s_['pages'][1] + 1)), True) for s_ in _NLC],
    }
if _nl:
    out['note_lines'] = _nl
# 6 pages wrapped whole as one Figure, and pages with no tags at all that still hold drawn content
src = pikepdf.open(AT)


def _raw(p):
    c = p.obj.get('/Contents')
    if c is None:
        return b''
    return b'\n'.join(x.read_bytes() for x in c) if isinstance(c, pikepdf.Array) else c.read_bytes()


pf, uo_pages = [], []
owners_on = collections.defaultdict(
    set
)  # page -> the tags owning a run there, built once (not one scan of owner per page)
for (pg_, m), og in owner.items():
    owners_on[pg_].add(og)
for i, p in enumerate(pages, 1):
    raw = _raw(p)
    if raw.lstrip().startswith(b'/Figure <</MCID 0>> BDC'):
        figs_here = {og for og in owners_on.get(i, ()) if el_type.get(og) == 'Figure'}
        others = {og for og in owners_on.get(i, ()) if el_type.get(og) != 'Figure'}
        alt = any(str(pdf.get_object(og).get('/Alt', '')).strip() for og in figs_here)
        pf.append(
            {
                'page': i,
                'figures': len(figs_here),
                'other_tags': len(others),
                'alt': alt,
                'untagged_left': sum(free_pages[i].values()),
            }
        )
    elif free_pages.get(i) and i not in owners_on and b'/Artifact' not in raw:
        uo_pages.append({'page': i, 'untagged': dict(free_pages[i]), 'same_as_source': raw == _raw(src.pages[i - 1])})
out['page_figures'] = pf
out['untagged_only_pages'] = uo_pages


# 6b #223 (review 02 H2, M3, M4, L5): what the run itself left untagged, apart from what its input already left. The input's
#    untagged characters were counted in 2, each matched by its index on a page whose text is the same. Its untagged drawing
#    operations are read here with a walk of their own (its own counts: the result's stay as they are), on the pages where the
#    result has some: an image or a path is matched by its place among the images or paths drawn in the same stream (apply.py
#    never adds or removes one; where the number differs, none there can be matched, and every untagged one counts as added),
#    text by its font and shown strings. Marked text no tag owns counts as added when the input's same run was owned.
def _untagged_vs_input():
    import time

    t0 = time.time()
    P = sorted({p_ for p_, c in free_pages.items() if c} | _RW.bad)
    IW = _WalkState()
    for i in P:
        pg = src.pages[i - 1]
        try:
            _walk(pg, i, pg.obj.get('/Resources'), None, top=True, W=IW)
        except Exception:
            IW.bad.add(i)
    objs = {}
    for i in P:
        c = collections.Counter()
        if i in _RW.bad and i not in IW.bad:
            c['unreadable stream'] += 1
        have = collections.Counter(IW.loose.get(i, ()))
        for ident in _RW.loose.get(i, ()):
            kind = ident[0]
            if kind != 'text' and _RW.n[(i, ident[1], kind)] != IW.n[(i, ident[1], kind)]:
                c[kind] += 1
                continue
            if have[ident]:
                have[ident] -= 1
            else:
                c[kind] += 1
        if c:
            objs[i] = dict(c)
    orph, orph_f = set(), 0
    if _ORPH or _ORPH_F:  # L5: the input's own unowned runs (page content by (page, MCID); forms by count)
        ipidx = {p.obj.objgen: n_ + 1 for n_, p in enumerate(src.pages)}
        own_in, own_in_f = set(), set()
        sr = src.Root.get('/StructTreeRoot')
        stack_ = (
            [(k, None) for k in (list(sr.K) if isinstance(sr.get('/K'), pikepdf.Array) else [sr.get('/K')])]
            if sr is not None
            else []
        )
        seen_ = set()
        while stack_:
            n_, pg_ = stack_.pop()
            if isinstance(n_, int):
                if pg_:
                    own_in.add((pg_, n_))
                continue
            if not isinstance(n_, pikepdf.Dictionary):
                continue
            if n_.objgen != (0, 0):
                if n_.objgen in seen_:
                    continue
                seen_.add(n_.objgen)
            if str(n_.get('/Type')) == '/MCR':
                if '/Stm' in n_:
                    own_in_f.add((n_.Stm.objgen, int(n_.MCID)))
                else:
                    own_in.add((ipidx.get(n_.Pg.objgen) if '/Pg' in n_ else pg_, int(n_.MCID)))
                continue
            if str(n_.get('/Type')) == '/OBJR':
                continue
            pg_ = ipidx.get(n_.Pg.objgen, pg_) if '/Pg' in n_ else pg_
            k_ = n_.get('/K')
            stack_ += [
                (x, pg_) for x in (list(k_) if isinstance(k_, pikepdf.Array) else ([k_] if k_ is not None else []))
            ]
        fm_in, seen_in = _form_marks(src, list(src.pages))
        orph = _ORPH - (_in_forms_only(_CMA, fm_in, seen_in) - own_in)
        orph_f = max(0, len(_ORPH_F) - len({(fo, m) for fo, _, m in fm_in} - own_in_f))
    print(
        f'verify: the input read for what the run left untagged ({len(P)} pages): {time.time() - t0:.2f}s',
        file=sys.stderr,
        flush=True,
    )
    by_orph = collections.Counter(p_ for p_, _ in orph)
    pages_ = sorted(set(_UADD) | set(objs) | set(by_orph))
    out['untagged_input'] = {
        'chars': sum(_UIN.values()),
        'char_pages': [[p_, n_] for p_, n_ in sorted(_UIN.items())],
        # review 04 L-d: objects are counted on the pages read only (pages_read), chars on every page
        'objects_on_pages_read': dict(IW.free),
        'object_pages': [[p_, dict(IW.free_pages[p_])] for p_ in P if IW.free_pages.get(p_)],
        'pages_read': len(P),
    }
    out['untagged_added'] = {
        'chars': sum(n_ for n_, _ in _UADD.values()),
        'objects': sum(sum(v.values()) for v in objs.values()),
        'orphan_runs': len(orph) + orph_f,
        'pages': [
            {
                'page': p_,
                **({'chars': _UADD[p_][0], 'text': _UADD[p_][1]} if p_ in _UADD else {}),
                **({'objects': objs[p_]} if p_ in objs else {}),
                **({'orphan_runs': by_orph[p_]} if p_ in by_orph else {}),
            }
            for p_ in pages_
        ][:200],
    }
    if orph_f:
        out['untagged_added']['orphan_runs_in_forms'] = orph_f


_untagged_vs_input()


# 7 WCAG 2.2 AA checks veraPDF does not make. Each finds something for a person to look at, not a proven failure.
#   veraPDF itself (WCAG 2.2 machine profile, started at the top) is collected after 8.
def _el_text(
    n, pg=None, acc=None, d=0
):  # a tag's ActualText, else the text of the marked content inside it, in tree order
    acc = [] if acc is None else acc
    if d > 60:
        return acc
    if '/ActualText' in n:
        acc.append(str(n.ActualText))
        return acc
    pg = _own_pg(n) or pg
    for k in _kids(n):
        if isinstance(k, int):
            acc.extend(_TXS.get((pg, None, k), ()))  # #166: each run from its own stream
        elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR' and '/MCID' in k:
            acc.extend(_TXS.get((_own_pg(k) or pg, _skey(k.get('/Stm')), int(k.MCID)), ()))
        elif _is_el(k):
            _el_text(k, pg, acc, d + 1)
    return acc


def _text(n):
    return re.sub(r'\s+', ' ', ''.join(_el_text(n))).strip()


# #180 (Executor: spoken text on a whole heading hides the language of words inside it): the work order's spoken text,
# placed on the words that differ (narrowed), on nothing (not needed), or on the whole element (whole). For every item the
# element, read in tree order with a tag's spoken text where it has one and the printed characters elsewhere (gap-aware
# for an element with no space character at all), must read as the accepted spoken text, white space collapsed (review 02
# M3). The reading uses the characters pdfplumber reads: spoken text set inside the page content (the publisher's U+00AD
# spans, ocr_words) is not read, which is this check's limit. And no language, pair or heading Span apply.py wrote may sit
# under an element with its own spoken or alt text (H2), a case A Span's own spoken text excepted.
def _sp_chain(o):
    out = []
    while isinstance(o, pikepdf.Dictionary) and '/S' in o and len(out) < 300:
        out.append(o)
        o = o.get('/P')
    return out


def _sp_element(it):
    ows = [own_of((k[0], k[2])) for k in it.get('keys') or []]
    ows = [pdf.get_object(og) for og in ows if og]
    if not ows:
        return None
    chains = [_sp_chain(o) for o in ows]
    common = [x for x in chains[0] if all(any(y.objgen == x.objgen for y in ch) for ch in chains[1:])]
    for x in common:
        if str(x.get('/S', '')).lstrip('/') == it.get('S'):
            return x
    return None


def _sp_read(el):
    """The element as a reader gets it: (text, whether its characters hold no space at all)."""
    flat, spoken, n_sp = [], {}, [0]

    def walk(n, pg, d=0):
        if d > 60:
            return
        if '/ActualText' in n:
            n_sp[0] += 1
            spoken[n_sp[0]] = str(n.ActualText)
            for c in _sp_chars(n, pg):
                flat.append((c, n_sp[0]))
            if not _sp_chars(n, pg):
                flat.append(({'text': '', 'x0': 0, 'x1': 0, 'top': 0, 'bottom': 0, 'size': 1}, n_sp[0]))
            return
        pg = _own_pg(n) or pg
        for k in _kids(n):
            if isinstance(k, int):
                flat.extend((c, None) for c in _SPC.get((pg, None, k), ()))
            elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR' and '/MCID' in k:
                flat.extend((c, None) for c in _SPC.get((_own_pg(k) or pg, _skey(k.get('/Stm')), int(k.MCID)), ()))
            elif _is_el(k):
                walk(k, pg, d + 1)

    walk(el, None)
    cs = [c for c, _ in flat if c['text']]
    nospace = bool(cs) and not any(not c['text'].strip() for c in cs)
    brk = dict(zip(map(id, gaptext.breaks(cs)[0]), gaptext.breaks(cs)[1])) if nospace else {}
    out, done = [], set()
    for c, sid in flat:
        if brk.get(id(c)) and out and not out[-1].endswith(' '):
            out.append(' ')
        if sid is not None:
            if sid not in done:
                done.add(sid)
                out.append(spoken[sid])
        else:
            out.append(c['text'])
    return ''.join(out), nospace


def _sp_chars(n, pg, d=0):
    out = []
    pg = _own_pg(n) or pg
    for k in _kids(n):
        if isinstance(k, int):
            out += _SPC.get((pg, None, k), [])
        elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR' and '/MCID' in k:
            out += _SPC.get((_own_pg(k) or pg, _skey(k.get('/Stm')), int(k.MCID)), [])
        elif _is_el(k) and d < 60:
            out += _sp_chars(k, pg, d + 1)
    return out


def _sp_under_count():
    """Spans apply.py wrote (language, line-end pair, heading, word split inside a line) that sit under another element with its
    own spoken or alt text; a Span with spoken text that carries the same language (case A) may hold a language Span. Must be 0."""
    bad, seen = [], set()
    recs = [('lang', r) for r in (_alog.get('language_parts') or {}).get('spans') or []]
    recs += [('spoken', r) for r in _HYW + _SPW] + [('split', r) for r in _SWW]
    for kind, r in recs:
        ms = r.get('mcids') or [r.get('mcid')]
        og = own_of((r['page'], ms[0])) if ms and ms[0] is not None else None
        if not og and r.get('children'):
            og = own_of((r['page'], r['children'][0]['mcids'][0]))
        n = pdf.get_object(og) if og else None
        sp = None
        for x in _sp_chain(n):
            if kind == 'lang' and str(x.get('/Lang', '')) == r['lang']:
                sp = x
                break
            if kind != 'lang' and str(x.get('/ActualText', '')) == r['spoken']:
                sp = x
                break
        if sp is None or sp.objgen in seen:
            continue
        seen.add(sp.objgen)
        for x in _sp_chain(sp)[1:]:
            if '/Alt' in x or '/ActualText' in x:
                if (
                    '/ActualText' in x
                    and '/Lang' in x
                    and str(x.Lang) == str(sp.get('/Lang', ''))
                    and str(x.get('/S')) == '/Span'
                ):
                    continue
                bad.append({'page': r['page'], 'text': str(r.get('text') or '')[:60], 'kind': kind})
                break
    return bad


def _spoken_section(under):
    """under: what _sp_under_count found."""
    if not _SPL:
        return None
    mism = _span_mism(_SPW)
    inv = []
    for it in _SPL.get('items') or []:
        if it.get('outcome') == 'removed':
            continue  # #215: left out (a person corrected the words beneath): nothing to read
        el = _sp_element(it) if it.get('keys') else None
        if el is None:
            inv.append({'page': it.get('page'), 'spoken': it.get('spoken'), 'why': 'the element was not found'})
            continue
        got = str(el.ActualText) if it.get('outcome') == 'whole' and '/ActualText' in el else _sp_read(el)[0]
        if spokenwords.reads_as(got) != spokenwords.reads_as(it.get('spoken')):
            inv.append(
                {
                    'page': it.get('page'),
                    'spoken': it.get('spoken'),
                    'reads': got[:200],
                    'why': 'it reads otherwise than the accepted spoken text',
                }
            )
    oc = collections.Counter(it.get('outcome') for it in _SPL.get('items') or [])
    return {
        'items': len(_SPL.get('items') or []),
        'narrowed': oc.get('narrowed', 0),
        'not_needed': oc.get('not_needed', 0),
        'whole': oc.get('whole', 0),
        **({'removed': oc['removed']} if oc.get('removed') else {}),
        'whole_by_reason': dict(
            collections.Counter(it.get('why') for it in _SPL.get('items') or [] if it.get('outcome') == 'whole')
        ),
        'spans_written': len(_SPW),
        'span_mismatches': len(mism),
        'span_mismatch_examples': mism[:20],
        'reads_otherwise': len(inv),
        'reads_otherwise_examples': inv[:20],
        'under_spoken_text': len(under),
        'under_spoken_text_examples': under[:20],
        'all_match': not mism and not inv and not under,
    }


_under = _sp_under_count()
_spk = _spoken_section(_under)
# a book with no spoken text from the work order has such Spans too: the count is taken all the same, and given when it isn't 0
if out.get('split_words'):  # built above, before the tags could be asked
    out['split_words'] = verifyhyphens.with_tags_around(out['split_words'], [x for x in _under if x['kind'] == 'split'])
if _spk is None and _under:
    _spk = {'under_spoken_text': len(_under), 'under_spoken_text_examples': _under[:20], 'all_match': False}
if _spk is not None:
    out['spoken_text'] = _spk


def _tag_over(pno, form, m):
    """The tag over marked content m of the page's own content, or of the form with this number."""
    og = owner.get((pno, m)) if form is None else owner_stm.get((form, m))
    return pdf.get_object(og) if og else None


if _SCAN:
    out['scan_hyphens'] = verifyhyphens.scan_section(
        AT, B, _SCAN.log, _np, _tag_over, (_spk or {}).get('under_spoken_text', 0), _SCAN
    )
    out['text_pages_changed'] = verifyhyphens.changed_text(tdiff, out['scan_hyphens'])


def _mcids(n, pg=None, acc=None, d=0):
    acc = set() if acc is None else acc
    pg = _own_pg(n) or pg
    for k in _kids(n):
        if isinstance(k, int):
            acc.add((pg, k))
        elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR' and '/MCID' in k:
            acc.add((_own_pg(k) or pg, int(k.MCID)))
        elif _is_el(k) and d < 60:
            _mcids(k, pg, acc, d + 1)
    return acc


def _runs_s(n, pg=None, acc=None, d=0):
    """(page, stream, MCID) of every run under n, the stream None for the page's content, else the form's object number."""
    acc = set() if acc is None else acc
    pg = _own_pg(n) or pg
    for k in _kids(n):
        if isinstance(k, int):
            acc.add((pg, None, k))
        elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR' and '/MCID' in k:
            acc.add((_own_pg(k) or pg, _skey(k.get('/Stm')), int(k.MCID)))
        elif _is_el(k) and d < 60:
            _runs_s(k, pg, acc, d + 1)
    return acc


W = collections.defaultdict(list)
stk = list(reversed(_kids(st)))
while stk:
    n = stk.pop()
    if not _is_el(n):
        continue
    s_ = el_type.get(n.objgen) or mapped(str(n.S).lstrip('/'))
    W['H' if re.fullmatch(r'H[1-6]?', s_) else s_].append(n)
    stk.extend(reversed(_kids(n)))
wc = {}
# 1.1.1 alt text that is there but says nothing (empty and placeholder alt is counted in figures above)
FILE_ALT = re.compile(
    r'\.(jpe?g|png|gif|tiff?|bmp|eps|svg|psd|ai)\b|^(img|image|dsc|scan|fig|figure|untitled|picture)[\s_-]*\d*$', re.I
)
alts = [(n, str(n.get('/Alt', '')).strip()) for n in W['Figure'] + W['Formula']]
alt_n = collections.Counter(a for _, a in alts if a)
bad_alt = []
for n, a in alts:
    if a.lower() in ('', 'illustration', 'image'):
        continue
    why = (
        'looks like a file name'
        if FILE_ALT.search(a)
        else 'no letters or digits'
        if not re.search(r'\w', a)
        else f'the same alt text on {alt_n[a]} figures'
        if alt_n[a] >= 3
        else None
    )  # no length limit: WCAG sets none, and maps need long alt
    if why:
        bad_alt.append({'page': _first_pg(n), 'alt': a, 'why': why})  # the whole alt text
wc['alt_text'] = {'figures': len(alts), 'flagged': len(bad_alt), 'examples': bad_alt}


# 1.3.1 a table with no header cell: a screen reader can't say which column or row a cell belongs to
def _has_th(n, d=0):
    return any(_is_el(k) and (mapped(str(k.S).lstrip('/')) == 'TH' or (d < 8 and _has_th(k, d + 1))) for k in _kids(n))


wc['tables_without_header'] = [{'page': _first_pg(n)} for n in W['Table'] if _has_content(n) and not _has_th(n)]
# 1.3.2 reading order: on each page, follow the tagged text in tag-tree order and count jumps back UP the same column.
#   Notes, figures and captions are skipped: they are placed where they are referred to, not where they are drawn.
#   Endnotes built from their printed lines (#227) stand where they are printed: their pages stay checked.
placed = set()
for n in (x for t in readorder.PLACED_ELSEWHERE for x in W[t] if not (t == 'Note' and _first_pg(x) in _NLP | _NLCP)):
    _runs_s(n, acc=placed)  # by stream (review 04): a form run with a note's number stays
seq = collections.defaultdict(list)
for r, (blk, tab) in run_seq.items():  # tag-tree order (3), page and form runs (#166), each run once
    if r in _POSS and r not in placed and ''.join(_TXS[r]).strip():
        _POSS[r].tag, _POSS[r].table = blk, tab
        seq[r[0]].append(_POSS[r])
if _MOVED := [
    m for m in _alog.get(latetext.DONE) or [] if m.get('check')
]:  # #227 (row 14): a text a person gave a place is read there, after the last step too
    out['text_moves'] = {
        'checked': len(_MOVED),
        'problems': latetext.in_place(
            [(r[0], _POSS[r].x0, _POSS[r].top) for r in run_seq if r in _POSS and ''.join(_TXS[r]).strip()], _MOVED
        ),
    }
item_of = {
    r: n.objgen for n in W['TOCI'] for r in _runs_s(n)
}  # the innermost contents entry of each run (parents come first in W)
item_runs = collections.defaultdict(list)
for r in run_seq:
    if r in item_of and r in _POSS:
        item_runs[item_of[r]].append(r)
for rs in item_runs.values():  # #227: a page number read after the author's name under its title is no jump
    k = readorder.entry_number([''.join(_TXS[r]) for r in rs])
    if k is not None:
        _POSS[rs[k]].number = True
ro = readorder.page_jumps(seq)
ra = readorder.read_across(seq)  # read_across (#227): pages in columns read straight across them
apart_ = (
    collections.Counter()
)  # the text the order check leaves out, by page: in_order (#227) judges no page that holds much of it
for r in placed:
    if r in _POSS:
        apart_[r[0]] += _POSS[r].n
in_order_, in_doubt_ = readorder.in_order(seq, apart_)
wc['reading_order'] = {
    'pages_checked': len(seq),
    'flagged': ro,
    'flagged_count': len(ro),
    'read_across': ra,
    'in_order': in_order_,
    'in_doubt': in_doubt_,
}


# 1.3.2 across the book: a section (or Div) read away from its printed place among its siblings (lib/readorder.py),
#   in the result and in the original, so a person can tell what this run caused from what the book already had:
#   state new (not out of place in the original), moved (out of place there too, but now read somewhere else) or original
def _order(p):
    root = p.Root.get('/StructTreeRoot')
    if root is None:
        return [], []
    px = {g.obj.objgen: i for i, g in enumerate(p.pages, 1)}
    rm = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (root.get('/RoleMap') or {}).items()}

    def mp(s):
        for _ in range(5):
            if s in rm:
                s = rm[s]
        return s

    def pg(n):
        try:
            return px.get(n.Pg.objgen) if '/Pg' in n else None
        except Exception:
            return None

    def span(n, g, acc, d=0):
        g = pg(n) or g
        for k in _kids(n):
            if isinstance(k, int):
                acc.add(g)
            elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR':
                acc.add(pg(k) or g)
            elif _is_el(k) and d < 60:
                span(k, g, acc, d + 1)
        return acc

    es, nodes, stk = [], [], [(k, None, None, 0) for k in reversed(_kids(root))]
    while stk:
        n, above, g, d = stk.pop()
        if not _is_el(n) or d > 60:
            continue
        s_ = str(n.S).lstrip('/')
        g = pg(n) or g
        if readorder.is_container(s_, mp(s_)):
            ps = span(n, g, set()) - {None}
            es.append(
                {
                    'id': len(es),
                    'parent': above,
                    'style': s_,
                    'first': min(ps) if ps else None,
                    'last': max(ps) if ps else None,
                    'ranges': readorder.ranges(ps),
                    'depth': d,
                    'skip': readorder.skip(mp(s_), [mp(str(k.S).lstrip('/')) for k in _kids(n) if _is_el(k)]),
                }
            )
            nodes.append(n)
            above = len(es) - 1
        for k in reversed(_kids(n)):
            stk.append((k, above, g, d + 1))
    return es, nodes


_res, _res_nodes = _order(pdf)
_src_es = _order(src)[0]
_src = readorder.out_of_order(_src_es)


def _key(x):
    return (x['style'], x['first'], x['last'])  # sections matched by tag and pages: object numbers change on save


_alive = {_key(x) for x in _res if x['first'] is not None}


def _place(es, i):
    """Where entry i is read: its parent's tag and first page, and the nearest earlier sibling that still holds content in
    the result (a neighbour this run emptied, such as a page-number story now marked as decoration, does not count)."""
    e = es[i]
    par = es[e['parent']] if e['parent'] is not None else None
    sib = next(
        (
            _key(x)
            for x in reversed(es[:i])
            if x['parent'] == e['parent'] and x['first'] is not None and _key(x) in _alive
        ),
        None,
    )
    return ((par['style'], par['first']) if par else None, sib)


_was = {}
for x in _src:
    _was.setdefault(_key(_src_es[x['i']]), set()).add(_place(_src_es, x['i']))


def _first_text(n):
    return next((t for k in _kids(n) if _is_el(k) and (t := _text(k))), '')


so = []
for x in readorder.out_of_order(_res):
    e = _res[x['i']]
    k = _key(e)
    state = 'new' if k not in _was else 'original' if _place(_res, x['i']) in _was[k] else 'moved'
    so.append(
        {
            'page': x['first'],
            'last': x['last'],
            **{n: x[n] for n in ('prev', 'next', 'after') if n in x},
            'style': e['style'],
            'text': _first_text(_res_nodes[x['i']])[:80],
            'state': state,
            'new': state != 'original',
        }
    )
_late = [
    {
        'page': x['first'],
        'last': x['last'],
        'after': x['after'],
        'style': _res[x['i']]['style'],
        'figure': _first_figure(_res_nodes[x['i']]) is not None,
        'text': _first_text(_res_nodes[x['i']])[:80],
    }
    for x in readorder.read_late(_res)
]  # listed, never failed: overlapping stories are normal in InDesign
wc['section_order'] = {
    'containers': len(_res),
    'flat': len(_res) < 2,
    'flagged': so,
    'new_count': sum(x['new'] for x in so),
    'original_flagged': len(_src),
    'late': _late,
}
# 2.4.2 a title that is a file name or a placeholder
title = str(pdf.docinfo.get('/Title', '')).strip()
wc['title_generic'] = bool(title) and bool(
    re.search(
        r'\.(pdf|docx?|indd|qxd|rtf|txt)$|^untitled\b|^microsoft (word|powerpoint)\s*-|^document\s*\d*$|^[\d\s_.-]+$',
        title,
        re.I,
    )
)
# 2.4.4 link text that says nothing about where the link goes
GENERIC = re.compile(
    r'(click |tap )?(here|more|read more|learn more|link|this link|this|details|go|continue|website)\W*', re.I
)
wc['links_generic'] = [{'page': _first_pg(n), 'text': t} for n in W['Link'] if (t := _text(n)) and GENERIC.fullmatch(t)]
# 2.4.6 headings with no text, very long headings, and the same heading twice in a row
hs = [(n, _text(n)) for n in W['H']]
wc['headings'] = {
    'count': len(hs),
    'empty': [{'page': _first_pg(n)} for n, t in hs if not t and '/Alt' not in n],
    'long': [{'page': _first_pg(n), 'chars': len(t), 'text': t} for n, t in hs if len(t) > 200],
    'repeated': [
        {'page': _first_pg(b), 'text': tb} for (a, ta), (b, tb) in zip(hs, hs[1:]) if ta and ta.lower() == tb.lower()
    ],
}
out['wcag'] = wc


# 8 ActualText spans in page content and in the form XObjects pages draw (OCR words and page readings given their printed spelling)
def _spans(doc_pages):
    n, seen = 0, set()
    for p in doc_pages:
        n += _raw(p).count(b'/ActualText')
        for x in ((p.obj.get('/Resources') or {}).get('/XObject') or {}).values():
            if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form' and x.objgen not in seen:
                seen.add(x.objgen)
                n += x.read_bytes().count(b'/ActualText')
    return n


out['actual_text_spans'] = {'original': _spans(src.pages), 'result': _spans(pages)}
# 70c B-report: lines that hold only a number where page numbers stand and are still read as text, on the final tag tree, by
# group (lib/pagenums.py). A report only: nothing is hidden because of it. The printed labels are the input's own /PageLabels
_CHAIN = {}


def _chain_of(og):
    if og not in _CHAIN:
        n, out_c = pdf.get_object(og), []
        for _ in range(60):
            if not isinstance(n, pikepdf.Dictionary) or '/S' not in n:
                break
            out_c.append(mapped(str(n.S).lstrip('/')))
            n = n.get('/P')
        _CHAIN[og] = out_c
    return _CHAIN[og]


_labels = {n_ + 1: str(p.label) for n_, p in enumerate(src.pages)} if '/PageLabels' in src.Root else None
_pn = pagenums.find(_NUMLINES, lambda pg, sk, m: own_of((pg, m)), _chain_of, _labels)
out['page_numbers'] = {'labels': _labels is not None, 'lines': _pn}
_says = pagenums.disputed(
    _EDGENUMS, _labels
)  # pages whose label isn't the number they print: what a report cites instead ('': nothing)
if _says:
    out['page_numbers']['disputed'] = {str(p): t for p, t in sorted(_says.items())}
# 124b: the pipeline's own checks of problems the AI reports only sometimes (lib/structrows.py), on the final tag tree, from
# the lines already read above and the same owner lookup. A report only: report.py turns it into counted items. Pages verify
# already lists as untagged are left to those lists; only pages with nothing read are rendered (pypdfium2), to tell blank from ink
_t_sr = time.time()
_stm_on = collections.defaultdict(set)  # page -> the tags owning a run inside a form XObject drawn there (#165)
for (fo_, m_), og_ in owner_stm.items():
    if stm_page.get((fo_, m_)):
        _stm_on[stm_page[(fo_, m_)]].add(og_)


def _types_on(p_):
    return {(_chain_of(og) or [None])[0] for og in owners_on.get(p_, set()) | _stm_on.get(p_, set())}


_ink_doc, _levels = [], {}  # how much of each page drawn is how dark, so that a page is drawn once


def _ink(p_, dark=128, boxes=()):
    """The share of the page darker than `dark`, inside its outer 5%; boxes (x0, top, x1, bottom on the visible page, pt) are painted white first."""
    hist = None if boxes else _levels.get(p_)
    if hist is None:
        if not _ink_doc:
            _ink_doc.append(pdfium.PdfDocument(B))
        im = _ink_doc[0][p_ - 1].render(scale=0.5, grayscale=True).to_pil()
        w_, h_ = im.size
        if boxes:
            dr = ImageDraw.Draw(im)
            for a, b, c, d in boxes:
                dr.rectangle((int(a / 2) - 1, int(b / 2) - 1, int(c / 2) + 1, int(d / 2) + 1), fill=255)
        im = im.crop((int(w_ * 0.05), int(h_ * 0.05), int(w_ * 0.95), int(h_ * 0.95)))
        hist = im.histogram()
        if not boxes:
            _levels[p_] = hist
    return sum(hist[:dark]) / max(1, sum(hist))


_sr_own = lambda pg, sk, m: own_of((pg, m))
out['structure_rules'] = structrows.find(
    _SRPAGES, _sr_own, _chain_of, _types_on, skip={x['page'] for x in uo_pages} | set(_UADD), ink=_ink
)
restorecheck.without_given_back(
    out['structure_rules'], _alog, _SRPAGES
)  # #227: a line given back is text, not a running head to hide
if _alog.get(restoreline.LOG):
    try:
        out['restored_lines'] = {
            'checked': sum(bool(r.get('done')) for r in _alog[restoreline.LOG]),
            'problems': restorecheck.misread(B, _alog),
        }
    except Exception as e:
        out['restored_lines'] = {'checked': 0, 'problems': [], 'error': f'{type(e).__name__}: {e}'[:300]}
try:
    if _hidden := autoclear.check_numbers(
        pdf, B, _alog
    ):  # #227: the page numbers hidden without a rule, for report.py (autoclear.reconcile())
        out['hidden_numbers'] = _hidden
except Exception as e:
    out['hidden_numbers'] = {'checked': 0, 'problems': [], 'error': f'{type(e).__name__}: {e}'[:300]}
# #227 (181c): what stands on every page, so that report.py can say it beside an AI deferral about pages with no tagged text.
# Light grey counts here (200 of 255), since a faint picture must not be called blank
out['structure_rules']['page_state'] = structrows.page_states(
    _SRPAGES,
    _sr_own,
    lambda p_: {t for og in owners_on.get(p_, set()) | _stm_on.get(p_, set()) for t in _chain_of(og)},
    lambda p_, boxes: _ink(p_, 200, boxes),
)
if _ink_doc:
    _ink_doc[0].close()
# the pages in columns found in order, and every page where the order is in doubt: report.py says it beside an AI deferral about the reading order
out['structure_rules']['column_order'] = {
    'in_order': in_order_,
    'in_doubt': sorted(set(in_doubt_) | {x['page'] for x in ro + ra}),
}
# #227 (181c): contents items that appear to hold several entries. Only the pages that hold a contents item are read again
_ITEM = {}


def _item_of(og):
    """The nearest contents item (TOCI) over a tag, itself included, or None."""
    if og not in _ITEM:
        n = pdf.get_object(og) if 'TOCI' in _chain_of(og) else None
        while n is not None and mapped(str(n.S).lstrip('/')) != 'TOCI':
            n = n.get('/P')
        _ITEM[og] = None if n is None else n.objgen
    return _ITEM[og]


_tocp = sorted(
    p_
    for p_ in set(owners_on) | set(_stm_on)
    if any(_item_of(og) for og in owners_on.get(p_, set()) | _stm_on.get(p_, set()))
)
_tocc = []
if _tocp:
    with pdfplumber.open(B) as pb:
        for p_ in _tocp:
            for c in pb.pages[p_ - 1].chars:
                og = own_of((p_, c['mcid'])) if c.get('mcid') is not None and c.get('tag') != 'Artifact' else None
                if og is not None and _item_of(og):
                    _tocc.append((_item_of(og), p_, c))
            pb.pages[p_ - 1].close()
out['structure_rules']['items'] = structrows.crowded(_tocc, len(pages))


# #227 (181c): the pages with numbered equations, less the equations a person has already described on a Formula tag
def _described(og):
    n = pdf.get_object(og) if og is not None and 'Formula' in _chain_of(og) else None
    while n is not None:
        if mapped(str(n.S).lstrip('/')) == 'Formula' and any(
            str(n.get(k) or '').strip() for k in ('/Alt', '/ActualText')
        ):
            return True
        n = n.get('/P')
        if not isinstance(n, pikepdf.Dictionary) or '/S' not in n:
            break
    return False


_eqn = collections.Counter(
    p_ for p_, x in _EQS if not all(m_ is not None and _described(own_of((p_, m_))) for _, m_ in x['runs'])
)
out['structure_rules']['equations'] = [{'page': p_, 'equations': n_} for p_, n_ in sorted(_eqn.items())]
out['structure_rules']['math_fonts'] = [
    p_ for p_, ms_ in sorted(_MATHF.items()) if not all(m_ is not None and _described(own_of((p_, m_))) for m_ in ms_)
]
# #227: the contents pages apply.py built from their printed lines, read again from the finished file: each entry must stand in one
# item and each item must hold one entry. lib/contents.py reads both times, so this proves the writing, not the reading; the check
# of crowded items above is the independent one. A page apply.py left as it was joins the pages with no contents tags
_ctl = _alog.get('contents') or {}
_ctb = {x['page']: x for x in _ctl.get('built') or []}
_ctp = collections.defaultdict(list)
for it_, p_, c in _tocc:
    if p_ in _ctb:
        _ctp[p_].append((it_, c))
if _ctb:
    out['structure_rules']['built'] = []
    for p_, x in sorted(_ctb.items()):
        tocs_ = {}  # contents list -> {(item, run): its characters}
        for it_, c in _ctp[p_]:
            tocs_.setdefault(pdf.get_object(it_).P.objgen, {}).setdefault((it_, c.get('mcs'), c['mcid']), []).append(
                {**c, 'pg': p_}
            )
        keys_ = [list(us) for us in tocs_.values()]
        r_ = contents.read_page(
            [list(us.values()) for us in tocs_.values()],
            len(pages),
            gaptext.gap_text,
            bool(x.get('after')),
            under=x.get('under') or (),
        )
        held_, bad_ = collections.Counter(), []
        for si_, s_ in enumerate(r_.get('segments') or []):
            for e_ in s_:
                its_ = {keys_[si_][u][0] for u in e_['parts']}
                held_.update(its_)
                if len(its_) > 1:
                    bad_.append(f'an entry in {len(its_)} items: {e_["text"][:40]}')
        bad_ += [f'an item with {n_} entries' for n_ in held_.values() if n_ > 1] + (
            [f'not read again: {r_["why"]}'] if 'why' in r_ else []
        )
        out['structure_rules']['built'].append(
            {
                'page': p_,
                'items': len({it_ for it_, _ in _ctp[p_]}),
                'entries': x['entries'],
                'no_page': len(x['no_number']) + len(x['unread']),
                'problems': len(bad_),
                'examples': bad_[:5],
            }
        )
_ctr = {
    x['page']
    for x in _ctl.get('refused') or []
    if x['why'] not in ('too_many_pages', 'no_lines', 'own_heading', 'index_start', 'notes_pages')
    and (not x.get('between') or x.get('entries', 0) >= contents.ENTRIES_MIN)
} - set(_tocp)
if _ctr:
    out['structure_rules']['contents'] = sorted(_ctr | set(out['structure_rules'].get('contents') or []))


# #227: the endnotes apply.py built from their printed lines: how many, and what about them is left for a person
#   the notes at chapters' ends: `on` is every page they stand on, never the chapters between them
#   (a range the AI named and chapters outside it: 'at_chapters' holds the second part, in the same form)
def _notes_built(nl_, nls, nlr, at):
    _nlu, _nlb = [x for s_ in nls for x in s_.get('unsure') or []], [x for r_ in nlr for x in r_['problems']]
    return {
        'pages': [nlr[0]['pages'][0], nlr[-1]['pages'][1]],
        **({'on': sorted(_NLCP), 'chapters': len(nls)} if at else {}),
        'notes': nl_['notes'],
        'tag_pages': sorted({p_ for r_ in nlr for p_ in r_.get('tag_pages') or []}),
        'headed': all(s_.get('headed') for s_ in nls),
        'left': sorted(x['page'] for x in _nlu if not x.get('maybe')),
        'problems': len(_nlb),
        'problem_pages': sorted({x['page'] for x in _nlb if x.get('page')}),
        **{
            k: v
            for k, v in (
                ('after', nl_.get('after')),
                ('named', nl_.get('named')),
                ('stopped', nl_.get('stopped')),
                ('not_followed', bool(nl_.get('reach_failed'))),
                ('tagged_early', sorted({p_ for s_ in nls for p_ in s_.get('tagged_early') or []})),
                ('maybe', sorted(x['page'] for x in _nlu if x.get('maybe'))),
                ('goes_on', sorted({p_ for s_ in nls for p_ in s_.get('goes_on') or []})),
                ('last_note', sorted(s_['last_note']['also_page'] for s_ in nls if s_.get('last_note'))),
            )
            if v
        },
    }


if _nl:
    _nlb = [_notes_built(_NL, [_NL], [_nl], False)] if _NLP else []
    if _NLC:
        _nlb.append(_notes_built(_NLE, _NLC, _nl['chapters'], True))
    out['structure_rules']['notes_built'] = {**_nlb[0], **({'at_chapters': _nlb[1]} if _nlb[1:] else {})}
# 124b R2(a): page numbers in the book's page sequence that the zones above miss (OCR'd pages whose numbers drift in height) join
# the page-number report as one more group, so a line is listed once and the book keeps one page-number item
_have = {(x['page'], x['zone']) for x in _pn}
for x in out['structure_rules'].pop('numbers'):
    if (x['page'], x['zone']) in _have:
        continue
    _pn.append(
        {
            'page': x['page'],
            'text': x['text'],
            'label': None if _labels is None else _labels.get(x['page']),
            'zone': x['zone'],
            'band': False,
            'edges': pagenums.edges_words({'top': x['top'], 'bottom': x['bottom'], 'vh': x['vh']}),
            'group': 'structure' if set(x['chain']) & pagenums.STRUCTURE else 'sequence',
        }
    )
_pn.sort(key=lambda c: (c['page'], c['zone']))
out['structure_rules']['seconds'] = round(time.time() - _t_sr, 2)
out['verapdf'] = vera.finish(VERA)
print(vera.line(out['verapdf']), file=sys.stderr)
out['contrast'] = contrast.finish(CON, len(pages))
print(contrast.log_line(out['contrast']), file=sys.stderr)
json.dump(out, open(B + '.verify.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
