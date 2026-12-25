"""review/editedocr.py (#224): what a run made from an edited copy (handedit.py import) takes over about the OCR text from the run it came from.

The edited PDF is tagged, so intake has nothing to do in the new run and says nothing about its OCR text. The text is still the earlier run's:

    taken_over      {run, pages}: the earlier run, and the copy's pages whose OCR text requires approval (lib/ocrpages.py required); `gone` when the
                    earlier run is no longer there, and which pages have OCR text can't be known
    ocr, ocr_layer_test, cjk_probe, language       what the earlier run's intake found, with the copy's page numbers
    review          its verdicts, page by page: one stays for each page whose text the edit left alone. A page whose text changed is open and says
                    so (ENDED 'edit'); one that was open there, or that the edit added, is open here

    take_over(R, intake)      intake with these blocks; intake itself for every other run, and for one that has them already
    intake_of(R)              the run's own _intake/intake.json, read that way

intake.py stores them when the copy is made. A copy from before that has none: they are worked out when it is read, and stored with its next verdict or
apply. Nothing is read from a PDF unless a verdict is carried, and no PDF is written."""
import copy, json, os, sys
from . import core
from lib import editlinks, ocrpages as OP, ocrtext, release as REL

KEY = 'taken_over'
BLOCKS = (KEY, 'ocr', 'ocr_layer_test', 'cjk_probe', 'language')       # beside `review`
_SEEN = {}                                                          # compared pages in this process, by the two files' names, sizes and times

def _load(p):
    try: x = core.load(p)
    except (OSError, ValueError): return None
    return x if isinstance(x, dict) else None
def _ints(ps): return {p for p in ps or [] if isinstance(p, int) and not isinstance(p, bool)}

def intake_of(R, rec=None):
    p = os.path.join(R, '_intake', 'intake.json')
    return take_over(R, core.load(p), rec) if os.path.exists(p) else None

def take_over(R, intake, rec=None):
    """R: the run folder, or a previous result's; rec: its record ({}: there is none yet). Never raises: what can't be worked out leaves the requirement open, saying so."""
    if not isinstance(intake, dict) or KEY in intake: return intake
    rec = _load(os.path.join(R, 'record.json')) if rec is None else rec; run = REL.run_dir_of(R); he = editlinks.hand_edit(run, rec); par = editlinks.parent(run, rec) if he else None
    if not par or he.get('base') == 'original': return intake             # an edited original is an ordinary book: intake looks at it itself
    out = copy.deepcopy(intake)
    try: found = _found(R, run, par['run'], he, out, rec)
    except Exception as e: print(f'note: what the earlier run says about the OCR text could not be read ({type(e).__name__}: {e})', file=sys.stderr); found = None
    if found is None: found = _gone(run, par['run'], out)
    out.update(found); return out

def share(intake, other):
    """Put the blocks of `intake` into another copy of the same run's intake that has none (review/ocr.py mirror, ocrcover.put)."""
    if KEY not in intake or KEY in other: return
    for k in BLOCKS:
        if k in intake: other[k] = copy.deepcopy(intake[k])

def _gone(run, P, own):
    """The earlier run isn't there: whether the text is OCR text is only known from the copy's own pages. Every page is asked for, or none."""
    from lib import langfilter
    digest = next((d for d in (_load(os.path.join(run, *p, '_audit', 'digest.json')) for p in ((), ('reviews',))) if d), None)
    if digest and not langfilter.is_ocr_book(digest=digest): return {KEY: {'run': P, 'pages': []}}
    return {KEY: {'run': P, 'pages': [], 'gone': True}, 'ocr_layer_test': {**(own.get('ocr_layer_test') or {}), 'verdict': 'not enough pages scored'}}

def _found(R, run, P, he, own, rec):
    """The blocks from the earlier run P; None when it has no result left to ask."""
    from . import ocrcover as C
    prec = _load(os.path.join(P, 'record.json'))
    if not prec: return None
    prec = C.current(P, prec, _load(os.path.join(P, '_intake', 'intake.json')) or prec.get('intake')); it = prec.get('intake') or {}      # a copy of a copy: P takes over from its own first
    if (it.get(KEY) or {}).get('gone'): return None
    need, pm = OP.required(it), he.get('page_map') or {}; added = _ints(pm.get('added')); n = pm.get('before') or (it.get('original') or {}).get('pages') or max(need, default=0)
    to = dict(zip((p for p in range(1, n + 1) if p not in _ints(pm.get('removed'))), (p for p in range(1, (pm.get('after') or n) + 1) if p not in added)))      # pages in order: a moved one is removed and added
    on = lambda ps: sorted(to[p] for p in _ints(ps) if p in to)
    if not on(need): return {KEY: {'run': P, 'pages': []}}                 # no OCR text there, or the edit removed all of its pages
    out = {KEY: {'run': P, 'pages': sorted({*on(need), *added})}}
    ocr = on((it.get('ocr') or {}).get('pages_with_ocr_text'))
    if ocr: out['ocr'] = {**(own.get('ocr') or {}), 'pages_with_ocr_text': sorted({*ocr, *_ints((own.get('ocr') or {}).get('pages_with_ocr_text'))})}
    from lib.glance import ocr_layer_flagged
    if ocr_layer_flagged(it) and not ocr_layer_flagged(own): out['ocr_layer_test'] = _layer(it['ocr_layer_test'], to, on)
    probe = it.get('cjk_probe') or {}
    if probe.get('cjk_pages') and not own.get('cjk_probe'): out['cjk_probe'] = {**probe, 'cjk_pages': on(probe['cjk_pages'])}
    lang = (it.get('settings') or {}).get('OCR_LANG') or (it.get('language') or {}).get('ocr_lang')      # which languages a reader has to know
    if lang and not (own.get('language') or {}).get('ocr_lang'): out['language'] = {**(own.get('language') or {}), 'ocr_lang': lang}
    mine = own.get('review') or {}
    if not mine.get('ocr_text_approved') and not mine.get('ocr_text_reset'):
        rv = _review(R, run, P, he, it, prec, rec, to, set(out[KEY]['pages']))
        if rv: out['review'] = {**mine, **rv}
    return out

def _layer(ol, to, on):
    """The layer test's block with the copy's page numbers. A list with none of its pages left goes: an empty one would still flag the layer."""
    ol = copy.deepcopy(ol)
    if isinstance(ol.get('pages'), list): ol['pages'] = [{**p, 'page': to[p['page']]} for p in ol['pages'] if isinstance(p, dict) and p.get('page') in to]
    if ol.get('layer_pages'): ol['layer_pages'] = on(ol['layer_pages'])
    for k in ('cjk_kept', 'cjk_on_images'):
        x = ol.get(k); ps = on(x.get('pages') if isinstance(x, dict) else x if isinstance(x, list) else None)
        if not ps: ol.pop(k, None); continue
        ol[k] = {**x, 'pages': ps} if isinstance(x, dict) else ps
        if isinstance(x, dict) and isinstance(x.get('counts'), dict): ol[k]['counts'] = {str(to[int(p)]): c for p, c in x['counts'].items() if str(p).isdigit() and int(p) in to}
    return ol

def _open(it, rec):
    """The pages of the earlier run that have no approval of the text its PDF holds now; None: any of them."""
    from lib import glance as G
    rv = it.get('review') or {}; un = rv.get(G.UNSURE); v = OP.verdict_of(it) or G.ended_approval(rv)
    if isinstance(un, dict) and not un.get('pages') or any(x.get('covers_note') for x in OP.parts(v)): return None
    ds = G.draft_state(it, rec)
    return {*OP.waiting(it), *_ints(rv.get(G.SINCE)), *_ints((un or {}).get('pages')), *(p for ps in ds.values() for p in ps), *(p for ps in G.corrections_waiting(it, rec) for p in ps)}

def _review(R, run, P, he, it, prec, rec, to, need):
    """The earlier run's verdicts on the copy's pages. need: the pages that require approval there. {} when none is left."""
    from . import ocrcover as C
    from lib import glance as G
    rv = it.get('review') or {}; v = OP.verdict_of(it) or G.ended_approval(rv); open_ = _open(it, prec); every = OP.required(it); parts, taken = [], set()
    for x in OP.parts(v):
        yes = x.get('verdict') == OP.APPROVED; ps = OP.listed(x.get('pages')); ps = (every if ps is None else ps) - taken; taken |= ps
        if yes: ps = ps - open_ if open_ is not None else set()
        ps = {to[p] for p in ps if p in to} & need
        if ps: parts.append((x, yes, ps))
    if not parts: return {}
    source, out, was = C.source_of(run), C._result(R, rec), C._result(P, prec); said = _ints(x.get('page') for x in he.get('text_pages') or [] if isinstance(x, dict)) | _ints((he.get('page_map') or {}).get('place'))
    differ = _differ(was, out or source, to); changed = (set(to.values()) if differ is None else differ | said) & need
    parts = [(x, yes, q) for x, yes, ps in parts for q in [ps if yes else ps - changed] if q]      # a "not approved" says nothing about a changed page; an approval there ends, below
    if not parts: return {}
    def part(x, ps):
        y = {k: a for k, a in OP.part(x, ps).items() if k not in ('session', 'checked_on')}; on = sorted(to[p] for p in OP.listed(x.get('checked_on')) or () if p in to)
        if ps == need and not x.get('pages'): y.pop('pages')                 # it was for every page, and still is
        return {**y, **({'checked_on': OP.span(on)} if on else {})}
    now = part(parts[0][0], parts[0][2])
    if len(parts) > 1: now['earlier'] = [part(x, ps) for x, _, ps in parts[1:]]
    if any(yes for _, yes, _ in parts):                                     # for the text the edited PDF has: every reading and correction is part of it by now
        now[C.COVERS] = {'input': C.file_sha(source), 'code': C.code_sha(), 'readings': {}, 'corrections': {}, 'words': {}, **({'result': C.file_sha(out)} if out else {})}
    new = {'ocr_text_approved': now}
    if C.note_change(new, {'date': he.get('when'), 'action': C.TEXT_CHANGED, 'why': 'unknown' if differ is None else 'edit'}, changed):
        # the text approved there is not in the copy: an apply that leaves the page as the edit made it must not give the approval back
        for h in new.get('history') or []: h[C.COVERS]['result'] = C.file_sha(was) or 'not kept'
        for e in (new['ocr_text_approved'] or {}).get('ended') or []: e.pop(C.COVERS, None)
    return new

def _differ(a, b, to):
    """The copy's pages whose text is not the earlier PDF's (a: the earlier one, b: the copy's); None when the two can't be compared."""
    try: key = tuple((p, s.st_size, s.st_mtime_ns) for p in (a, b) for s in [os.stat(p)]) + (tuple(to.items()),)
    except (OSError, TypeError): return None
    if key not in _SEEN:
        try:
            with ocrtext.Reader(a) as old, ocrtext.Reader(b) as new: got = {q for p, q in to.items() if p > len(old) or q > len(new) or old.page(p)['all'] != new.page(q)['all']}
        except Exception as e: print(f'note: the edited PDF\'s text could not be compared with the earlier one ({type(e).__name__}: {e})', file=sys.stderr); got = None
        if len(_SEEN) > 200: _SEEN.clear()
        _SEEN[key] = got
    return _SEEN[key]
