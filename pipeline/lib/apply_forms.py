"""apply_forms.py: which stream draws a marked run: the page's own content or a form XObject (#165), and what that stream holds.

run_at(run, page, mcid)          the element that owns a run, the form that draws it, or why it can't be used
drawn_here(run, page, mcid)      the run's characters in the page's own content
form_run_why(run, page, key)     why a form's run can't be changed, or None
run_marks(run, …), run_spoken(run, …)    what the marks around a run say: its language, its spoken text
"""

import collections

import pikepdf

from lib import mcsplit, plumb_fix, tagfix
from lib.apply_fonts import _inherited
from lib.apply_run import ApplyRun
from lib.apply_tree import CT_SPOKEN, FORM_GEN, _parsed, mcr, pt_form_arr, skey


def setup(run: ApplyRun) -> None:
    run._CONTENT = {}
    run._PCOUNT = {}
    run._FBYTES, run._FINS, run._PF, run._FORM_OBJ, run._FCOUNT, run._FPROPS = {}, {}, {}, {}, {}, {}
    run._FUSES = []
    run._STREAM = {}  # (page, MCID) -> None (the page's content) or the form XObject: where each run the language path touches is
    run._REWRITTEN_PAGES = {}
    run._MARKS = {}
    run._SPOKEN = {}


def form_of(run: ApplyRun, pno, sk):
    """The form drawn directly from page pno whose stream key is sk, or None."""
    return next((d['form'] for d in _page_forms(run, pno)['direct'].values() if skey(d['form']) == sk), None)


def form_run_why(run: ApplyRun, r):
    """#166: why form run r = (page, stream, MCID) can't become an artifact inside its form (#165's conditions: drawn once,
    directly from its page, outside the page's marked content, readable, no spoken text of its own), or None."""
    pno, sk, m = r
    if sk == FORM_GEN:
        return FORM_GEN
    if sk == plumb_fix.DIRECT:
        return 'text inside a form that was not read'
    f = form_of(run, pno, sk)
    if f is None:
        return 'the text is drawn inside a nested form'
    if '/BBox' not in f:
        return 'text inside a form that was not read'  # pdfminer skips a form with no /BBox (review 02, stage A)
    return _form_check(run, pno, m, f)


def drawn_here(run: ApplyRun, pno, m, n):
    """None when run m is drawn in the page's own content with exactly the n characters pdfplumber lists for it;
    otherwise why not. pdfplumber also lists text drawn inside a form XObject under the form's own MCIDs, which may
    share a number with a page run: a tag must never land on that other run (#118 stress run, sojourners). Read before
    any language edit (fix_language_parts runs later), so the page's content is the one pdfplumber read."""
    if pno not in run._CONTENT:
        try:
            run._CONTENT[pno] = _parsed(run, run.pages[pno - 1])
        except Exception:
            run._CONTENT[pno] = None
    if run._CONTENT[pno] is None:
        return 'page content not readable'
    if pno not in run._PCOUNT:  # #167: every run's count in one pass per page (count_all: count_codes' rules)
        res = _inherited(run.pages[pno - 1], '/Resources') or {}
        # named runs too (review 06 S1)
        run._PCOUNT[pno] = mcsplit.count_all(run._CONTENT[pno], res.get('/Font'), res.get('/XObject') or {}, res=res)
    got = run._PCOUNT[pno].get(m, 'the text is not drawn in the page content')
    if isinstance(got, str):  # a count only (review 06, M1): the split's own refusals stay with the split
        return (
            'this text is drawn inside a form XObject, not in the page'
            if got == 'the text is not drawn in the page content'
            else got
        )
    return None if count_fits(run, pno, m, got, n) else 'the characters do not line up with the text'


def count_fits(run: ApplyRun, pno, m, got, n):
    """The run's characters in its stream (got) are the n pdfplumber read from the source, or (#215) those n with the
    rewrite in place the log lists for this run: a whole-run tag stays on a word rewritten to another length."""
    return got == n or ((pno, m) in run._RUN_REWRITTEN and got == n + run._RUN_DELTA[(pno, m)])


# ------------------------------------------------------------------ #165: text drawn inside a form XObject
# A run keeps its name (page, MCID) everywhere (proposal 08 §2): the executor finds which stream draws it. A run is a form
# run only when (1) the page's own content has no MCID of that number, (2a) exactly one form reached from the page, at any
# depth, holds it, (3) that form is drawn once in the whole document, directly from this page, (4) an /MCR … /Stm names it,
# (5) the form's Do is outside any marked content on the page, (6) no page-level reference names the same (page, MCID), and
# (7) the form's own content shows exactly the characters pdfplumber lists for it. Anything else is refused, with its reason.
DO_RX, _xforms = tagfix.DO_RX, tagfix.xforms


# drawn, filled only by run_at() and by kid_key() for a phrase's blank runs; never a default (review 09)
def _fbytes(run: ApplyRun, x):
    if x.objgen not in run._FBYTES:
        try:
            run._FBYTES[x.objgen] = x.read_bytes()
        except Exception:
            run._FBYTES[x.objgen] = b''
    return run._FBYTES[x.objgen]


def _form_ins(run: ApplyRun, f):
    """The form's original instructions, parsed once (mcsplit never changes its input: each edit works on a copy)."""
    if f.objgen not in run._FINS:
        try:
            run._FINS[f.objgen] = _parsed(run, f)
        except Exception:
            run._FINS[f.objgen] = None
    run._FORM_OBJ[f.objgen] = f
    return run._FINS[f.objgen]


def _form_uses_all(run: ApplyRun):
    """How many times each form XObject is drawn in the whole document, from a page or from another form (any depth).
    Apart from _form_uses(), which counts page-level draws for _page_text_ops."""
    if not run._FUSES:
        run._FUSES.append(tagfix.form_draws(run.pages, run.bind(_fbytes)))
    return run._FUSES[0]


def _page_forms(run: ApplyRun, pno):
    """The page's MCIDs, the forms its content draws (each with its uses here and whether a Do sits inside marked content),
    the forms reached only through another form, and how many sources (the page, each form at any depth) hold each MCID."""
    if pno in run._PF:
        return run._PF[pno]
    info = {'ok': True, 'page_mcids': set(), 'direct': {}, 'nested': set(), 'sources': collections.Counter()}
    run._PF[pno] = info
    if pno not in run._CONTENT:
        try:
            run._CONTENT[pno] = _parsed(run, run.pages[pno - 1])
        except Exception:
            run._CONTENT[pno] = None
    if run._CONTENT[pno] is None:
        info['ok'] = False
        return info
    res = _inherited(run.pages[pno - 1], '/Resources') or {}
    xs, stack = _xforms(res), []
    pres = res
    for x in run._CONTENT[pno]:
        op = str(x.operator)
        if op in ('BDC', 'BMC'):
            # a named property list too (review 04 H1)
            props = tagfix.bdc_props(x.operands, pres) if op == 'BDC' else None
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
        for nm in DO_RX.findall(_fbytes(run, f)):
            g = _xforms(f.get('/Resources') or res_).get('/' + nm.decode('latin-1'))
            if g is None or g.objgen in seen:
                continue
            seen.add(g.objgen)
            info['nested'].add(g.objgen)
            for m in tagfix.form_mcids(g, g.get('/Resources') or f.get('/Resources') or res_, _fbytes(run, g)):
                info['sources'][m] += 1  # named too (review 06 §2)
            if depth < 4:
                nested(g, g.get('/Resources') or res_, depth + 1)

    for og, d in list(info['direct'].items()):
        for m in tagfix.form_mcids(d['form'], d['form'].get('/Resources') or res, _fbytes(run, d['form'])):
            info['sources'][m] += 1
        nested(d['form'], d['form'].get('/Resources') or res, 1)
    return info


def _form_check(run: ApplyRun, pno, m, f, n=None):
    """Why form f's run m can't be tagged on page pno (conditions 2a, 3, 5, 7, spoken text in its marks), or None."""
    info = _page_forms(run, pno)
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
    if _form_uses_all(run)[f.objgen] != 1:
        return 'the text is drawn inside a form used in more than one place'
    if m in info['page_mcids'] or info['sources'][m] != 1:
        return "the text's number is used twice on the page"
    if pt_form_arr(run, f) is None:
        return 'the form has no tag entry'
    ins = _form_ins(run, f)
    if ins is None:
        return "the form's content is not readable"
    if f.objgen not in run._FPROPS:  # each run's marks and character count, once per form (not one scan per run)
        props = {}
        res = f.get('/Resources') or _inherited(run.pages[pno - 1], '/Resources') or {}
        for x in ins:
            mm = mcsplit._mcid(x, res)  # a named property list too, through the form's own resources (review 06 §2)
            if mm is not None and mm not in props:
                props[mm] = mcsplit._props(x, res)
        run._FPROPS[f.objgen] = props
        run._FCOUNT[f.objgen] = mcsplit.count_all(ins, res.get('/Font'), res.get('/XObject') or {}, res=res)
    pr = run._FPROPS[f.objgen].get(m)
    if pr is not None and any(k in pr for k in ('/ActualText', '/Alt', '/E')):
        return 'the text has its own spoken text'
    if n is None:
        return None
    got = run._FCOUNT[f.objgen].get(m, 'the text is not drawn in the page content')
    if isinstance(got, str):
        return got
    return None if count_fits(run, pno, m, got, n) else 'the characters do not line up with the text'


def run_at(run: ApplyRun, pno, m, n=None):
    """(element, form or None, why) for run m on page pno. A page-level reference takes the page path (drawn_here, as
    before #165); an /MCR … /Stm the form path (_form_check); both at once are refused (condition 6, decision 5). n: the
    characters pdfplumber lists for the run, checked against the stream's own content when given."""
    p = run.owner.get((pno, m))
    fs = run.fowner.get((pno, m)) or []
    if p is not None and fs:
        return None, None, 'the tag tree names this text twice'
    if p is not None:
        why = drawn_here(run, pno, m, n) if n is not None else None
        if why is None:
            run._STREAM[(pno, m)] = None
        return p, None, why
    if not fs:
        return None, None, 'this text is not in the tag tree'
    if len({f.objgen for _, f in fs}) > 1:
        return None, None, "the text's number is used twice on the page"
    if len({o.objgen for o, _ in fs}) > 1:
        return None, None, 'the tag tree names this text twice'
    o, f = fs[0]
    why = _form_check(run, pno, m, f, n)
    if why is None:
        run._STREAM[(pno, m)] = f
    return o, f, why


def elem_of(run: ApplyRun, pno, m):
    """The element over run m, by either index (no conditions checked: for runs already resolved by run_at)."""
    if (pno, m) in run.owner:
        return run.owner[(pno, m)]
    fs = run.fowner.get((pno, m)) or []
    return fs[0][0] if len(fs) == 1 else None


def stream_key(f):
    return None if f is None else f.objgen


def kid_for(run: ApplyRun, pno, mc, f, tmpl):
    """A /K kid for new marked content mc, in the form of the kid it replaces: a page MCID (int when tmpl is an int, else
    an MCR naming the page), or an /MCR … /Stm into form f (with tmpl's /Pg when it had one)."""
    if f is None:
        return mc if isinstance(tmpl, int) else mcr(run, pno, mc)
    if isinstance(tmpl, pikepdf.Dictionary) and '/Pg' in tmpl:  # built whole, before it is in any /K (rule 1: no key
        # written on a tree object afterwards)
        return pikepdf.Dictionary(Type=pikepdf.Name('/MCR'), Stm=f, MCID=mc, Pg=tmpl.Pg)
    return pikepdf.Dictionary(Type=pikepdf.Name('/MCR'), Stm=f, MCID=mc)


def index_set(run: ApplyRun, pno, mc, el, f):
    """The kept index after a write: a page run in owner, a form run in fowner (never a form key in owner: review 09 R3)."""
    if f is None:
        run.owner[(pno, mc)] = el
    else:
        run.fowner[(pno, mc)] = [(el, f)]
    run._STREAM[(pno, mc)] = f


def rewritten_pages(run: ApplyRun):
    """The pages whose text was rewritten from OCR (#49 page readings, #173 CJK readings, #215 a person's corrections),
    worked out once (#167) and again after each rewrite (_forget_content). The hyphen step, split words and the narrowing
    of spoken text (#180) keep this page rule; language tags use the runs rewritten (_RUN_REWRITTEN, #215)."""
    if 'pages' not in run._REWRITTEN_PAGES:
        run._REWRITTEN_PAGES['pages'] = {run.pidx[k] for k, v in run._REWRITES.items() if v and k in run.pidx}
    return run._REWRITTEN_PAGES['pages']


def _run_ins(run: ApplyRun, pno, f):
    """The instructions of page pno's own content (f None) or of form f, None when they can't be read, and the resources they name."""
    if f is not None:
        return _form_ins(run, f), f.get('/Resources') or _inherited(run.pages[pno - 1], '/Resources') or {}
    if pno not in run._CONTENT:
        try:
            run._CONTENT[pno] = _parsed(run, run.pages[pno - 1])
        except Exception:
            run._CONTENT[pno] = None
    return run._CONTENT[pno], _inherited(run.pages[pno - 1], '/Resources') or {}


def run_marks(run: ApplyRun, pno, m, f):
    """#227 (192r F2): (any mark on, around or inside run m gives spoken text, the language its marks give where its text starts, or
    None). A run that can't be read counts as spoken."""
    key = (pno, None if f is None else f.objgen)
    if key not in run._MARKS:
        ins, res = _run_ins(run, pno, f)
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
        run._MARKS[key] = None if ins is None else (spoken, lang)
    return (True, None) if run._MARKS[key] is None else (m in run._MARKS[key][0], run._MARKS[key][1].get(m))


def run_spoken(run: ApplyRun, pno, m, f):
    """#170: run m (in the page's content, or in form f) has spoken text of its own in its marks, or sits inside a span that
    does (named property lists read too)."""
    key = (pno, None if f is None else f.objgen)
    if key not in run._SPOKEN:
        ins, res = _run_ins(run, pno, f)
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
        run._SPOKEN[key] = out if ins is not None else None
    return True if run._SPOKEN[key] is None else run._SPOKEN[key].get(m, False)


# #166: a run drawn inside a form keeps its index entry in the form's own ParentTree array. A move that carries it sets that
# entry; it can't when the form has no tag entry, or when the form is drawn in several places (its one array would name
# one element for every draw). One wording per cause across the steps (review 02, stage C).
def form_slot_why(run: ApplyRun, k):
    return tagfix.form_run_why(k.Stm, run.bind(pt_form_arr), run.bind(_form_uses_all))
