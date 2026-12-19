"""review/ocrcover.py: which text an approval of the OCR text covers, and when it ends because other text is attached (#227).

A person approves the OCR text once for the run. Later applies can write other text into the same pages: a reading changed on
its card, another OCR word reading, a changed rule of the pipeline. So an approval is recorded with what it was given for
(verdict `covers`), and after every apply report.py compares the new PDF with it:

    covers = {'input':  sha256 of the PDF the run works on,
              'result': sha256 of the finished PDF the person had (absent: nothing was applied yet),
              'code':   fingerprint of the code that writes OCR text, as it was then,
              'readings' / 'corrections': {page: fingerprint of the text to be attached, as decided at that moment},
              'words':  {misread form: fingerprint of its reading},
              'drafts': {page: fingerprint of the reading shown beside the box that was ticked}}

A page stays approved when one of these holds (judge):
    same      its text in the new PDF is its text in the PDF the approval was given for (lib/ocrtext: every character a
              reader gets, spoken text included);
    draft     its reading was approved by its box, and the page now holds exactly that reading;
    decided   what is attached was already decided when the approval was given and hadn't been applied yet, it is
              still the same, and so is the code that places it (a first apply after the review).
Anything else is text nobody approved: the approval ends, as a correction ends it (#215). It moves to the history,
review.ocr_text_reset says why and names the pages, and OCR Text Approval reads Not Reviewed. An approval that still holds is
bound to the new PDF, so the next apply is compared with that one.

An approval from before this was recorded has no `covers`. Its PDF is looked for: the current result when it was given after
that result was made, else the version it was given for, kept in reviews/versions/ and unchanged since. With none of them, a
page whose text is what the PDF already held is left approved, with a note that it couldn't be compared, and any other page
ends the approval.

Nothing here writes a PDF or changes what apply.py attaches: a draft that was attached stays attached after its approval
ended (review/ocr.py cjk_checked), as the finished PDF has it, while Ready to Ship waits for the new approval.
"""
import datetime, hashlib, json, os, unicodedata
from . import core
from lib import ocrfix, ocrtext

COVERS, NOTE, TEXT_CHANGED = 'covers', 'covers_note', 'text changed'
HERE = core.HERE
# the code that decides and writes OCR text; a change in any of it can place the same reading differently
CODE_FILES = ('apply.py',) + tuple(f'lib/{n}.py' for n in ('cjkocr', 'gaptext', 'ocrfix', 'ocrgap', 'ocrwords', 'pagereads', 'langcands', 'tagfix'))

def _sha(x): return hashlib.sha256(x.encode('utf-8') if isinstance(x, str) else x).hexdigest()
def file_sha(path):
    try:
        with open(path, 'rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()
    except OSError: return None
def text_sha(t): return _sha(unicodedata.normalize('NFC', str(t or '')).strip())[:16]

def code_sha():
    h = hashlib.sha256()
    for n in CODE_FILES:
        p = os.path.join(HERE, n)
        h.update(n.encode() + b'\0')
        if os.path.exists(p):
            with open(p, 'rb') as f: h.update(f.read())
        h.update(b'\0')
    return h.hexdigest()[:16]

# ------------------------------------------------------------------ what is to be attached
def inputs(wo, intake, digest=None):
    """The texts an apply of this order attaches to OCR pages, by fingerprint: {readings, corrections, words}."""
    from . import ocr as O
    ids = {w.get('id'): w.get('text') for w in (digest or {}).get('ocr_words') or [] if isinstance(w, dict)}
    rd = {str(x['page']): text_sha(x.get('text')) for x in (wo or {}).get('page_readings') or [] if isinstance(x, dict) and isinstance(x.get('page'), int)}
    words = {w.get('text') or ids.get(w.get('id')): text_sha(w.get('reads')) for w in (wo or {}).get('ocr_words') or [] if isinstance(w, dict)}
    return {'readings': rd, 'corrections': {str(c['page']): ocrfix.sha(c['text'])[:16] for c in O.corrections(intake)}, 'words': {k: v for k, v in words.items() if k}}

def _folder(R, rec):
    from . import sessions as S
    return S.P(R)['dir'] if rec else R

def current_order(R, rec):
    """(the work order as decided at this moment, the digest): an open review's auto-saved choices, a finished review that
    waits to be applied, else the order the finished result was made from (before any: the AI's)."""
    from . import sessions as S
    W = _folder(R, rec); digest = core.load(os.path.join(W, '_audit', 'digest.json')) or {}
    data, ai = core.load(os.path.join(W, 'review_items.json')), core.load(os.path.join(W, 'workorder.ai.json'))
    if data and ai:                                                    # a review is open (run_api.sh's stop counts: its page may not be open yet)
        d = core.load(os.path.join(W, 'review_decisions.json')) or {}
        wo = core.apply_decisions(ai, data.get('items') or [], d.get('decisions') or {})
        core.add_entries(wo, [a for a in d.get('additions') or [] if isinstance(a, dict) and a.get('kind') == 'ocr_words'], data.get('addable') or {})
        return wo, digest
    if rec:
        cur = str((rec.get('review') or {}).get('session') or '')
        waiting = [s for s in S.sessions(R) if s.get('status') == 'finished' and str(s['id']) > cur]
        wo = core.load(os.path.join(S.P(R)['sessions'], f'{waiting[-1]["id"]}.workorder.json')) if waiting else None
        return wo or rec.get('workorder') or {}, digest
    return core.load(os.path.join(R, 'workorder.json')) or ai or {}, digest

def covers(R, intake, rec, drafts=()):
    """What an approval given now is given for. drafts: the draft pages whose box was ticked."""
    from . import ocr as O
    wo, digest = current_order(R, rec)
    out = {'input': file_sha(os.path.join(R, '_intake', 'intake.pdf')) or (wo.get('source') or {}).get('sha256'), 'code': code_sha(), **inputs(wo, intake, digest)}
    pdf = _result(R, rec)
    if pdf: out['result'] = file_sha(pdf)
    shown = {d['page']: text_sha(d['reading']) for d in O.cjk_drafts(rec)}                    # the reading beside the box, not a newer one on its card
    if drafts: out['drafts'] = {str(p): shown[p] for p in drafts if p in shown}
    return out

def _result(D, rec):
    n = ((rec or {}).get('document') or {}).get('output'); p = os.path.join(D, n) if n else None
    return p if p and os.path.isfile(p) else None

# ------------------------------------------------------------------ the PDF an approval was given for
def _made(rec): return str((rec or {}).get('written') or '')
def _is(path, rec):
    """The file is the one its record describes (a record from before 2026-11 has no fingerprint: not known)."""
    want = ((rec or {}).get('document') or {}).get('output_sha256')
    return bool(path and want and file_sha(path) == want)

def _versions(R):
    """Every finished result still described, oldest first: [(folder, its record)]."""
    from . import sessions as S
    V = S.P(R)['versions']; out = []
    for n in sorted(os.listdir(V)) if os.path.isdir(V) else []:
        r = core.load(os.path.join(V, n, 'record.json'))
        if r: out.append((os.path.join(V, n), r))
    cur = core.load(os.path.join(R, 'record.json'))
    if cur: out.append((R, cur))
    return sorted(out, key=lambda x: _made(x[1]))

def base_of(R, v):
    """(the PDF the approval was given for or None, that result's record, its covers): an approval with `covers` names its PDF; an
    earlier one is dated against the results (its time, and when each was made)."""
    c, all_ = v.get(COVERS), _versions(R)
    if c:
        if not c.get('result'):
            p = os.path.join(R, '_intake', 'intake.pdf'); return (p if file_sha(p) == c.get('input') else None), None, c
        for D, r in reversed(all_):
            p = _result(D, r)
            if p and file_sha(p) == c['result']: return p, r, c
        return None, None, c
    when = str(v.get('recorded') or '')
    before = [x for x in all_ if when and _made(x[1]) and _made(x[1]) <= when]
    if before:
        D, r = before[-1]; p = _result(D, r)
        if _is(p, r):
            from . import ocr as O
            return p, r, {'drafts': {str(d['page']): text_sha(d['reading']) for d in O.cjk_drafts(r)}}
    return None, None, None

# ------------------------------------------------------------------ after an apply
def judge(v, pages, new, base, source, now, was, c, code):
    """[the pages whose text in `new` no one approved]. new, base, source: lib/ocrtext readers of the new PDF, the one the
    approval was given for, and the run's input. now: inputs() of the order just applied; was: of the order `base` was made
    from (None: base is the input); c: the approval's covers."""
    ticked, out = {str(p) for p in v.get('cjk_drafts') or []}, []
    def mine(x, p, k):                                           # what order x attaches to page p
        text = source.page(p)['show']
        return {**{a: (x.get(a) or {}).get(k) for a in ('readings', 'corrections')}, **{w: s for w, s in (x.get('words') or {}).items() if w in text}}
    for p in pages:
        if p > len(new) or p > len(base): continue
        a, b, k = new.page(p), base.page(p), str(p)
        if a['all'] == b['all']: continue
        reading = now['texts'].get(k); want = (c.get('drafts') or {}).get(k)
        if k in ticked and want and reading is not None and text_sha(reading) == want \
           and (a['tagged'] == ocrtext.norm(reading) or c.get('code') == code): continue
        if c.get('code') == code and 'readings' in c and (k not in ticked or k in now['corrections']):      # a ticked draft holds for the reading beside its box only
            m = mine(now, p, k)
            if any(m.values()) and m == mine(c, p, k) and (was is None or m != mine(was, p, k)): continue
        out.append(p)
    return out

def settle(intake, wo, new_pdf, R, digest=None, session=None, now=None):
    """report.py, after an apply: the OCR review's state for the PDF just written, in `intake` (the caller's copy; store()
    puts it into the run's own). R: the run folder, with the result before this one still in it. Returns what happened:
    None (no approval to look at), 'kept' or 'ended'. Never raises: text that can't be compared is said to be so."""
    from . import ocr as O
    rv = (intake or {}).get('review') or {}; v = rv.get('ocr_text_approved')
    if not isinstance(v, dict) or v.get('verdict') != O.APPROVED: return None
    pages = O.showable_pages(intake); code = code_sha(); source = os.path.join(R, '_intake', 'intake.pdf'); readers = []
    def read(p): readers.append(ocrtext.Reader(p)); return readers[-1]
    x = {**inputs(wo, intake, digest), 'texts': {str(i['page']): i.get('text') for i in wo.get('page_readings') or [] if isinstance(i, dict) and isinstance(i.get('page'), int)}}
    note = why = None; changed = []
    try:
        src, new = read(source), read(new_pdf)
        path, rec, c = base_of(R, v)
        if path:
            was = {**inputs(rec.get('workorder') or {}, None, digest), 'corrections': {str(p): s[:16] for p, s in O.attached(rec).items() if s}} if rec else None   # corrections it holds, not those saved since
            changed, why = judge(v, pages, new, read(path), src, x, was, c, code), 'changed'
        else:                                                          # its PDF isn't known, or is gone
            cur = core.load(os.path.join(R, 'record.json')); p = _result(R, cur) or source
            old = read(p); why = 'unknown'
            changed = [n for n in pages if n <= len(new) and (n > len(old) or new.page(n)['all'] != old.page(n)['all'])]
            if not changed and any(n <= len(new) and n <= len(src) and new.page(n)['all'] != src.page(n)['all'] for n in pages): note = True
    except Exception as e: changed, why = pages, 'unreadable'; print(f'note: the approved OCR text could not be compared ({type(e).__name__}: {e})')
    finally:
        for r in readers: r.close()
    when = now or datetime.datetime.now().isoformat(timespec='seconds')
    if changed:
        rv.setdefault('history', []).append(v); rv['ocr_text_approved'] = None
        rv[O.RESET] = {'date': when, 'action': TEXT_CHANGED, 'why': why, 'pages': changed, **({'session': session} if session else {}),
                       'approved': {k: v[k] for k in ('reviewer', 'date', 'recorded', 'reads', 'cjk_drafts', 'verdict') if k in v}}
        return 'ended'
    v = rv['ocr_text_approved'] = json.loads(json.dumps(v))
    drafts = {str(p): (c or {}).get('drafts', {}).get(str(p)) for p in v.get('cjk_drafts') or []}
    v[COVERS] = {'input': file_sha(source), 'result': file_sha(new_pdf), 'code': code, **{k: x[k] for k in ('readings', 'corrections', 'words')},
                 **({'drafts': {p: s for p, s in drafts.items() if s}} if any(drafts.values()) else {})}
    if note: v[NOTE] = when
    return 'kept'

def store(R, intake, say=print):
    """The OCR review's state settled by report.py, put into the run's _intake/intake.json (and intake.md beside it). Only while
    the approval recorded there is the one that was looked at: a newer verdict or correction stands, and `intake` takes it."""
    from . import ocr as O
    path = os.path.join(R, '_intake', 'intake.json')
    if not os.path.exists(path): return False
    with O.verdict_lock(R): return put(R, intake, say)

def put(R, intake, say=print):
    """store() for a caller that holds the verdict lock (a re-apply's promotion)."""
    from . import ocr as O
    path = os.path.join(R, '_intake', 'intake.json'); mine = core.load(path)
    if mine is None: return False
    rv, got = mine.setdefault('review', {}), (intake or {}).get('review') or {}
    at = lambda r: next((x.get('recorded') for x in [r.get('ocr_text_approved')] + (r.get('history') or [])[::-1] if isinstance(x, dict)), None)
    if rv.get('ocr_text_approved') == got.get('ocr_text_approved') and rv.get(O.RESET) == got.get(O.RESET): return False
    if not isinstance(rv.get('ocr_text_approved'), dict) or at(rv) != at(got): intake['review'] = json.loads(json.dumps(rv)); return False
    for k in ('ocr_text_approved', 'history', O.RESET):
        if k in got: rv[k] = json.loads(json.dumps(got[k]))
        else: rv.pop(k, None)
    O.put_intake(R, mine, say); return True
