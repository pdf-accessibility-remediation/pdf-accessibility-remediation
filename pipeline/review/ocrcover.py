"""review/ocrcover.py: which text an approval of the OCR text covers, and when it ends because other text is attached (#227).

A person approves the OCR text once for the run. Later applies can write other text into the same pages: a reading changed on
its card, another OCR word reading, a changed rule of the pipeline. So an approval is recorded with what it was given for
(verdict `covers`), and after every apply report.py compares the new PDF with it:

    covers = {'input':  sha256 of the PDF the run works on,
              'result': sha256 of the finished PDF the person had (absent: nothing was applied yet),
              'code':   fingerprint of the code that writes OCR text, as it was then,
              'readings' / 'corrections': {page: fingerprint of the text to be attached, as decided at that moment},
              'words':  {misread form: fingerprint of its reading},
              'drafts': {page: [fingerprint of each reading of it that was approved then]},
              'unattached': [the pages whose reading only waited for a choice then, and no one chose it],
              'replaced': {'from': where the list of replaced OCR words shown then came from (preview, result, none), 'pages': {page: its fingerprint}}}

A page stays approved when one of these holds (judge):
    same      its text in the new PDF is its text in the PDF the approval was given for (lib/ocrtext: every character a
              reader gets, spoken text included);
    draft     a reading of the whole page was approved, and the page now holds exactly that reading;
    decided   what is attached was already decided when the approval was given and hadn't been applied yet, it is
              still the same, and so is the code that places it (a first apply after the review).
Anything else is text nobody approved: the approval ends, as a correction ends it (#215). It moves to the history,
review.ocr_text_reset says why and names the pages, and OCR Text Approval reads Not Reviewed. While it waits for a new
verdict, every page that changes is added to the list, by a later apply or a correction, and none is taken off it: a page changed
back is still a page to look at again. An approval that still holds is bound to the new PDF, so the next apply is compared with that one.

The AI's whole-page readings of draft pages have approvals of their own, by page and exact wording (review.cjk_readings_approved:
{page: [{sha256, reviewer, date, recorded, reads, via}]}). They are what apply.py attaches by (review/ocr.py cjk_checked), so a correction on
another page leaves them alone. One ends for good, into review.cjk_readings_history, when an apply carries another wording for its page, when a
person corrects that page or leaves the reading out, and with a verdict other than approved: the same wording coming back later is
approved again or not attached (expire).

An approval can be given before the AI's readings are attached. The words they replace are then shown from the review's trial run. After
the apply the real list is compared with that one; where it wasn't shown or is another, the approval stays and says so
(verdict `replaced_since`, lib/glance.py replaced_notice) until a new verdict.

An approval that came with another run (the same intake PDF, other AI answers) has no PDF here. What it names is then looked for in what this run
attaches: an approved word, page reading or correction that is missing or another one ends it on its pages.

An approval from before this was recorded has no `covers`. Its PDF is looked for: the current result when it was given after
that result was made, else the version it was given for, kept in reviews/versions/ and unchanged since. The results are counted from everything that
names one (results: the kept versions, the sessions, the current record's list of them), so that one whose record or PDF is gone or damaged is
known to be missing, and no other is taken for it. What is left of it decides: the same fingerprint or the same text, approved; other text, or other
words and readings in its session, open; a later result whose text differs from the current one, open. With none of them it stays approved,
with a note that it couldn't be compared, and any page that a later apply changes ends it.

An earlier approval of a draft reading named its page only. Its wording is taken from the result it was given for, and from nowhere else
(recover); without that the person chooses again, and no page says that the next apply attaches it. After an apply, an approval that names an
AI reading of which no approval is left (not proved, or another wording or none was applied) ends for that page, the first apply as a later one.

Between applies such an approval is shown for what it was given for (current): every page and report takes the record through that one
function, so that none shows "Approved" over text that changed since, and none closes a good approval. When nothing tells, it carries the same note as
after an apply. Nothing it works out is stored.

Nothing here writes a PDF.
"""
import datetime, hashlib, json, os, re, sys, unicodedata
from . import core
from lib import cjkocr, ocrfix, ocrtext
from lib.glance import READ_OK, READ_LEFT, READ_HISTORY, SINCE, ended_approval, readings_gone

COVERS, NOTE, REPLACED, TEXT_CHANGED, LEFT_OUT = 'covers', 'covers_note', 'replaced_since', 'text changed', 'left out'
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

def covers(R, intake, rec, shown=None):
    """What an approval given now is given for. shown: the list of replaced words the person had on the page (review/ocr.py replaced_list), proved by the
    mark the page sent; None without one (a verdict from a terminal), and then no list is said to have been shown."""
    from . import ocr as O
    wo, digest = current_order(R, rec)
    out = {'input': file_sha(os.path.join(R, '_intake', 'intake.pdf')) or (wo.get('source') or {}).get('sha256'), 'code': code_sha(), **inputs(wo, intake, digest)}
    pdf = _result(R, rec)
    if pdf: out['result'] = file_sha(pdf)
    ok = {p: [x['sha256'] for x in xs] for p, xs in ((intake.get('review') or {}).get(READ_OK) or {}).items() if xs}
    if ok: out['drafts'] = ok
    out.update(_unattached((rec or {}).get('apply'), ok))
    out['replaced'] = {'from': shown['from'], 'pages': {str(r['page']): list_sha(r) for r in shown['rows']}} if shown and shown['from'] else {'from': 'none', 'pages': {}}
    return out

def _unattached(log, ok):
    """{'unattached': pages} of apply.py's log: a reading that only waited there, and that no one approved. {} without one."""
    ps = sorted({x['page'] for x in (log or {}).get('page_readings') or [] if isinstance(x, dict) and x.get('draft') and isinstance(x.get('page'), int)} - {int(p) for p in ok or {}})
    return {'unattached': ps} if ps else {}

def list_sha(r):
    """One page's list of replaced OCR words (review/ocr.py cjk_removed), as it is compared: the words, what is read instead and why."""
    return _sha(json.dumps([[w['word'], w['by'], w['why']] for w in r['words']] + [r['total']], ensure_ascii=False))[:16]

def _result(D, rec):
    n = ((rec or {}).get('document') or {}).get('output'); p = os.path.join(D, n) if n else None
    return p if p and os.path.isfile(p) else None

# ------------------------------------------------------------------ the PDF an approval was given for
def _made(rec): return str((rec or {}).get('written') or '')
def _load(p):
    """A JSON object from a file, or None: no file, a damaged one, or something else."""
    try: x = core.load(p)
    except (OSError, ValueError): return None
    return x if isinstance(x, dict) else None

class Result:
    """One applied result of a run, as far as what is left tells. sid: its session ('ai': without a review); D: its folder; rec: its record, None when it is
    gone, damaged, or not this result's; at: when it was made; sha: the fingerprint of its PDF; order: the work order it was made from; fixes: {page:
    fingerprint} of a person's corrections it carries, None when that isn't known; own: its record and its session name the same PDF."""
    def __init__(x, sid, D, rec, at, sha, order, fixes, own): x.sid, x.D, x.rec, x.at, x.sha, x.order, x.fixes, x.own, x._pdf = sid, D, rec, at, sha, order, fixes, own, ()
    def files(x):
        if x.rec: return [p for p in [_result(x.D, x.rec)] if p]
        return sorted(os.path.join(x.D, n) for n in os.listdir(x.D) if n.lower().endswith('.pdf')) if os.path.isdir(x.D) else []
    @property
    def pdf(x):
        """Its PDF, when the file is the one it made (a record from before 2026-11 has no fingerprint, and then only a session can say so). Hashed once, when asked."""
        if x._pdf == (): x._pdf = next((p for p in x.files() if x.sha and file_sha(p) == x.sha), None)
        return x._pdf

def results(R, upto=''):
    """Every result the run is known to have had, oldest first, the current one last. They are counted from the kept versions, the sessions and the
    current record's list of sessions, so that a result whose record, PDF or session is gone or damaged is in the list as well, with what is
    left of it: a number of a session below the current one that nothing describes is a result that may have been. upto: only those made up to then."""
    from . import ocr as O, sessions as S
    P = S.P(R); V = P['versions']; cur = _load(os.path.join(R, 'record.json')); here = S.current_id(cur) if cur else None
    kept = {n for n in os.listdir(V) if not n.startswith('.') and os.path.isdir(os.path.join(V, n))} if os.path.isdir(V) else set()
    ses = {n[:3]: _load(os.path.join(P['sessions'], n)) or {} for n in os.listdir(P['sessions']) if re.fullmatch(r'\d{3}\.json', n)} if os.path.isdir(P['sessions']) else {}
    rows = {str(w.get('id')): w for w in ((cur or {}).get('review') or {}).get('sessions') or [] if isinstance(w, dict)}; ids = set(kept)
    for i in (f'{k:03d}' for k in range(1, S.sid_n(here))) if cur else ():
        s, w = ses.get(i) or {}, rows.get(i) or {}
        if s.get('applied') or w.get('applied') or not s and not w: ids.add(i)
    if cur and here != 'ai' and (ses.get('001') or {}).get('input_sha256'): ids.add('ai')          # the first session was opened on a result: the one without a review
    ids.discard(here if cur else None); out, at = [], ''
    for i in sorted(ids, key=lambda n: (S.sid_n(n), n)) + ([here] if cur else []):
        now = bool(cur) and i == here; D = R if now else os.path.join(V, i); s, w = ses.get(i) or {}, rows.get(i) or {}; rec = cur if now else _load(os.path.join(D, 'record.json'))
        its, mine = (s.get('version') or {}).get('pdf_sha256'), ((rec or {}).get('document') or {}).get('output_sha256')
        if rec and not now and (S.current_id(rec) != i or its and mine and its != mine): rec = mine = None      # another result's record
        at = _made(rec) or str(s.get('applied') or w.get('applied') or '') or at                # not known: no earlier than the one before it
        if rec: order, fixes = rec.get('workorder'), O.attached(rec)
        else:
            order = _load(P['ai'] if i == 'ai' else os.path.join(P['sessions'], f'{i}.workorder.json')); want = (_load(P['basis']) or {}).get('workorder_ai_sha256') if i == 'ai' else s.get('workorder_sha256')
            if order is not None and (not want or S.sha_obj(order) != want): order = None
            fixes = {c['page']: c.get('text_sha256') for c in s.get('ocr_corrections') or [] if isinstance(c, dict) and isinstance(c.get('page'), int)} if s else None
        out.append(Result(i, D, rec, at, mine or its, order, fixes, bool(mine and mine == its)))
    return [x for x in out if not upto or x.at <= upto]

def _given(L, v):
    """(which of the results L an approval without `covers` is held against, whether it was given before any was made): the last one made before
    it, else the first. None when that can't be dated."""
    when = str(v.get('recorded') or '')
    if not when or not L: return None
    n = [k for k, x in enumerate(L) if x.at <= when]; return (n[-1], False) if n else (0, True)

def _came_along(R, v):
    """An approval older than the run's own first step: it came with the intake result of another run, which can have held other text."""
    from . import sessions as S
    made = (_load(S.P(R)['basis']) or {}).get('made'); return not made or str(v.get('recorded') or '') < str(made)

def base_of(R, v):
    """(the PDF the approval was given for or None, that Result, its covers): an approval with `covers` names its PDF; an
    earlier one is dated against the results (its time, and when each was made)."""
    c, L = v.get(COVERS), results(R)
    if c:
        if not c.get('result'):
            p = os.path.join(R, '_intake', 'intake.pdf'); return (p if file_sha(p) == c.get('input') else None), None, c
        for x in reversed(L):
            p = next((f for f in x.files() if file_sha(f) == c['result']), None)
            if p: return p, x, c
        return None, None, c
    g = _given(L, v); x = L[g[0]] if g and not g[1] else None
    if x and x.pdf:
        from . import ocr as O
        return x.pdf, x, {'drafts': {str(d['page']): [cjkocr.reading_sha(d['reading'])] for d in O.cjk_drafts(x.rec) if d['page'] in (v.get('cjk_drafts') or [])}}
    return None, None, None

# ------------------------------------------------------------------ the approved wording of draft readings
def wordings(wo):
    """{page: fingerprint} of the order's whole-page readings of Chinese, Japanese and Korean pages."""
    return {str(x['page']): cjkocr.reading_sha(x.get('text')) for x in (wo or {}).get('page_readings') or []
            if isinstance(x, dict) and x.get('kind') == 'cjk' and isinstance(x.get('page'), int) and not isinstance(x.get('page'), bool)}

def close_readings(rv, pages, why, when, keep=(), **by):
    """End the approvals of these pages' readings (all pages: None), keeping them in the history with the reason. keep: fingerprints that stay."""
    ok = rv.get(READ_OK) or {}
    for p in list(ok) if pages is None else [str(x) for x in pages]:
        stay = [x for x in ok.get(p) or [] if x.get('sha256') in keep]; gone = [x for x in ok.get(p) or [] if x.get('sha256') not in keep]
        rv.setdefault(READ_HISTORY, []).extend({'page': int(p), **x, 'ended': when, 'why': why, **by} for x in gone)
        if not rv[READ_HISTORY]: rv.pop(READ_HISTORY)
        if stay: ok[p] = stay
        else: ok.pop(p, None)

def expire(rv, wo, when, corrected=(), **by):
    """After an apply of wo: an approval of any wording but the one it carried is over, and so is one of a page a person corrected."""
    now = wordings(wo)
    for p in list(rv.get(READ_OK) or {}): close_readings(rv, [p], 'correction' if int(p) in corrected else 'wording changed', when, () if int(p) in corrected else (now.get(p),), **by)
    left = rv.get(READ_LEFT) or {}
    for p in list(left):
        left[p] = [x for x in left[p] if x.get('sha256') == now.get(p)]
        if not left[p]: del left[p]

def recover(R, rv, upto=''):
    """An approval of draft pages from before their wording was recorded (READ_OK missing): each page's wording as the result it was given for
    shows it. Not recovered, so the person chooses again (lib/glance.py readings_gone): no such result, or no record that is proved to be its own (by its PDF,
    or by its session), no "I read …", a wording that isn't the one the approval noted, a page corrected since, or another wording, or one that isn't
    known, in any result made after it. Writes into rv (the caller's copy); once.
    upto: only results made up to then count (a previous result's own page)."""
    from . import ocr as O
    if READ_OK in rv: return rv
    v, ended = rv.get('ocr_text_approved'), rv.get(O.RESET)
    if not v and isinstance(ended, dict): v = approval_of(rv)
    if not isinstance(v, dict) or not v.get('cjk_drafts'): return rv
    rv[READ_OK] = {}
    if v.get('verdict') != O.APPROVED or not v.get('reads'): return rv
    L = results(R, upto); g = _given(L, v)
    if not g or g[1]: return rv
    x = L[g[0]]; noted = (v.get(COVERS) or {}).get('drafts')
    if not x.rec or noted is None and not x.own and not x.pdf: return rv
    fixed = {c['page'] for c in O.corrections({'review': rv})}; later = [wordings(y.order) for y in L[g[0] + 1:]]
    for d in O.cjk_drafts(x.rec):
        p, s = str(d['page']), cjkocr.reading_sha(d['reading']); want = (noted or {}).get(p)
        if d['page'] not in v['cjk_drafts'] or d['page'] in fixed or noted is not None and s not in (want if isinstance(want, list) else ()) and text_sha(d['reading']) != want: continue
        if any(w.get(p) != s for w in later): continue
        rv[READ_OK][p] = [{'sha256': s, **{k: v[k] for k in ('reviewer', 'date', 'recorded', 'reads', 'via') if k in v}, 'recovered': True}]
    return rv

# ------------------------------------------------------------------ an approval from before it said what it covers, read for what it was given for
def own_readings(rv, wo, log):
    """{page: the reading} of the draft readings a result attached in a wording a person approved: that approval covers the page's text."""
    texts = {x.get('page'): x.get('text') for x in (wo or {}).get('page_readings') or [] if isinstance(x, dict) and x.get('kind') == 'cjk'}; ok = rv.get(READ_OK) or {}
    return {x['page']: texts[x['page']] for x in (log or {}).get('page_readings') or [] if isinstance(x, dict) and x.get('checked_draft') and texts.get(x.get('page'))
            and cjkocr.reading_sha(texts[x['page']]) in {a.get('sha256') for a in ok.get(str(x['page'])) or []}}

def _written(R, x):
    """What is known of what a Result's OCR pages hold beside the OCR's own text: ({page: fingerprints of its reading and correction}, {misread form: fingerprint of its
    reading}, {form: its pages}, the pages the log names for such words). Without a record, every reading of its order counts: which were attached isn't known."""
    from . import sessions as S
    digest = next((d for d in (_load(os.path.join(p, 'digest.json')) for p in (S.P(R)['audit'], os.path.join(R, '_audit'))) if d), {}); ap = (x.rec or {}).get('apply') or {}; what = inputs(x.order, None, digest)
    on = {e.get('page') for e in ap.get('page_readings') or [] if isinstance(e, dict) and not e.get('draft')}
    pages = {int(p): (s, None) for p, s in what['readings'].items() if not x.rec or int(p) in on}
    for p, s in (x.fixes or {}).items(): pages[p] = (None, s)                       # a correction takes the reading's place
    return pages, what['words'], {w.get('text'): w.get('pages') or [] for w in digest.get('ocr_words') or [] if isinstance(w, dict)}, (ap.get('ocr_words') or {}).get('pages') or []

def _compared(R, a, b, mine, pages):
    """(the pages whose text differs between the results a and b, whether the text itself was compared): the two PDFs, else what each was made to hold.
    None when neither can be compared. mine: the pages of b that an approval of their AI reading covers."""
    pb = _result(b.D, b.rec)
    if a.pdf and pb:
        try:
            with ocrtext.Reader(a.pdf) as old, ocrtext.Reader(pb) as new:
                return [p for p in pages if p <= len(new) and (p > len(old) or new.page(p)['all'] != old.page(p)['all']) and not (p in mine and new.page(p)['tagged'] == ocrtext.norm(mine[p]))], True
        except Exception: pass                                     # one can't be read: the decisions are left
    if a.order is None or b.order is None: return None
    (p0, w0, at0, n0), (p1, w1, at1, n1) = _written(R, a), _written(R, b)
    ask = {*p0, *p1} if a.rec else {p for p, x in p1.items() if x[1] is None or a.fixes is not None}      # without its record only what b holds can be asked about
    out = {p for p in ask if p0.get(p) != p1.get(p) and p not in mine}
    for f in {*w0, *w1}:
        if w0.get(f) != w1.get(f): out |= set(at1.get(f) or at0.get(f) or [*n0, *n1])
    return sorted(out & set(pages)), False

def moved(R, v, D, rec, rv, pages):
    """(the pages whose text in `rec`'s result, in folder D, isn't that of the result the approval v was given for, whether that is known). v has no `covers`.
    The first of the results from that one on that can be compared with this one decides; with another than the approved one only a change is known,
    never that there was none. A page that now holds an AI reading approved in its wording isn't one."""
    L = results(R, _made(rec)); n = next((k for k, x in enumerate(L) if x.rec and os.path.realpath(x.D) == os.path.realpath(D)), None); L = L[:n + 1] if n is not None else []; g = _given(L, v)
    if not g: return [], False
    a, b = L[g[0]], L[-1]; known = not (g[1] and _came_along(R, v)); mine = own_readings(rv, rec.get('workorder'), rec.get('apply'))
    if a is b: return [], known and bool(g[1] or b.pdf)
    if a.sha and a.sha == b.sha: return [], known
    for x in L[g[0]:-1]:
        got = _compared(R, x, b, mine, pages)
        if got: return got[0], got[1] and x is a and known
    return [], False

_READ = {}                                                # current()'s answers in this process: the key says everything they depend on
def _stamp(run):
    """The results of a run and its sessions by name, size and time, without opening one."""
    from . import sessions as S
    P = S.P(run); V = P['versions']; out = []
    for d in [run, P['sessions']] + ([os.path.join(V, n) for n in sorted(os.listdir(V))] if os.path.isdir(V) else []):
        if not os.path.isdir(d): continue
        with os.scandir(d) as it: out += [(e.path, s.st_size, s.st_mtime_ns) for e in it if (e.name == 'record.json' or e.name.endswith('.pdf') or d == P['sessions']) and e.is_file() for s in [e.stat()]]
    return tuple(sorted(out))

def current(R, rec, intake=None):
    """The record as the OCR approval in it stands now, for every place that shows it (Ready to Ship?, To-Do, the home, run, evaluation and review pages, the
    reports): rec itself, or a copy whose review has what an approval from an earlier version left out, worked out from the run and never stored: the
    wordings it approved (recover), the pages whose text changed since it (lib/glance.py SINCE, moved), or the note that it couldn't be compared. intake: the
    run's own intake.json when the caller read it. Nothing is opened for an approval that says what it covers, or that nothing was applied after: the
    common case, on the home page too. Writes nothing and never raises: when the run can't be read, the approval carries that note, and a reading it
    names is asked about."""
    from . import ocr as O
    from lib import release as REL
    out = rec if intake is None or not isinstance(rec, dict) else dict(rec, intake=intake); it = (out or {}).get('intake') if isinstance(out, dict) else None; rv = it.get('review') if isinstance(it, dict) else None
    if not isinstance(rv, dict): return out
    v = rv.get('ocr_text_approved'); said = v if isinstance(v, dict) else approval_of(rv)
    if not isinstance(said, dict) or said.get('verdict') != O.APPROVED: return out
    names = READ_OK not in rv and bool(said.get('cjk_drafts')); late = said is v and COVERS not in v and bool(v.get('recorded')) and _made(rec) > str(v['recorded'])
    if not names and not late: return out
    try:
        D = os.path.abspath(R); run = REL.run_dir_of(D); key = (D, _made(rec), state_sha(rv), _stamp(run))
        if key not in _READ:
            got = {k: x for k, x in rv.items()}
            if names: recover(run, got, _made(rec))
            since, known = moved(run, v, D, rec, got, O.showable_pages(it)) if late else ([], True)
            if len(_READ) > 500: _READ.clear()
            _READ[key] = got.get(READ_OK), since, known
        ok, since, known = _READ[key]
    except Exception as e:
        print(f'note: what an earlier approval of the OCR text covers could not be worked out ({type(e).__name__}: {e})', file=sys.stderr); ok, since, known = None, [], not late
    return dict(out, intake=dict(it, review={**rv, **({READ_OK: ok} if ok is not None else {}), **({SINCE: since} if since else {} if known else {'ocr_text_approved': {**v, NOTE: _made(rec)}})}))

# ------------------------------------------------------------------ an approval that ended, and what changed since
approval_of = ended_approval

def note_change(rv, event, pages):
    """Text changed on `pages`. With an approval in force it ends; with one that ended already the pages not on its list are added. With neither:
    nothing to say. event: {date, action, …}. Returns True when something was written."""
    from . import ocr as O
    v, r = rv.get('ocr_text_approved'), rv.get(O.RESET); pages = sorted(set(pages))
    if isinstance(v, dict) and v.get('verdict') == O.APPROVED:
        rv.setdefault('history', []).append(v); rv['ocr_text_approved'] = None
        rv[O.RESET] = {**event, **({} if 'page' in event else {'pages': pages}), 'approved': {k: v[k] for k in ('reviewer', 'date', 'recorded') if k in v}}
        return True
    if not isinstance(r, dict) or v: return False
    had = set(r.get('pages') or ([r['page']] if r.get('page') else [])); new = [p for p in pages if p not in had]
    if not new: return False
    r.setdefault('on', sorted(had)); r['pages'] = sorted(had | set(new)); r.setdefault('more', []).append({**event, 'pages': new}); return True

# ------------------------------------------------------------------ after an apply
def _approved_reading(c, k, text):
    """The whole-page reading of page k that the approval was given for: this text (an approval from before 2026-12-19 noted text_sha of one)."""
    want = (c.get('drafts') or {}).get(k)
    return text is not None and (cjkocr.reading_sha(text) in want if isinstance(want, list) else text_sha(text) == want)

def _on(x, source, p):
    """What order x (inputs, or an approval's covers) attaches to page p of the run's input: its reading, its correction and the words that the page holds."""
    k, text = str(p), source.page(p)['show']
    return {**{a: (x.get(a) or {}).get(k) for a in ('readings', 'corrections')}, **{w: s for w, s in (x.get('words') or {}).items() if w in text}}

def missing(c, now, pages, source, named):
    """The pages on which a word, reading or correction that an approval names isn't what the order just applied attaches: the text it was given for is
    gone there, also where the page now reads as the OCR left it. For an approval whose PDF isn't in the run (it came with another one). Not a reading that
    only waited then, nor the draft readings it approved by their wording (named), which have approvals of their own (readings_gone)."""
    out, waited = [], set(c.get('unattached') or [])
    for p in pages:
        if p > len(source) or str(p) in named: continue
        want, has = _on(c, source, p), _on(now, source, p)
        if any(s and has.get(k) != s for k, s in want.items() if not (k == 'readings' and p in waited)): out.append(p)
    return out

def judge(v, pages, new, base, source, now, was, c, code, held=None, bare=()):
    """([the pages whose text in `new` no one approved], [those whose text differs from `base` under the approval]). new, base, source:
    lib/ocrtext readers of the new PDF, the one the approval was given for, and the run's input. now: inputs() of the order just applied; was: of
    the order `base` was made from (None: base is the input); c: the approval's covers; held: the pages whose approved reading
    apply.py says it attached (None: not known, then the page's own text decides); bare: those whose approved reading it had nowhere to attach
    (no OCR words): the page's text is what it was, so no text was exchanged and the approval stands. lib/glance.py keeps the requirement open."""
    ticked, out, under = ({str(p) for p in v.get('cjk_drafts') or []} | set(c.get('drafts') or {})) - {str(p) for p in bare}, [], []
    for p in pages:
        if p > len(new) or p > len(base): continue
        a, b, k = new.page(p), base.page(p), str(p); reading = now['texts'].get(k)
        if k in ticked and k not in now['corrections'] and not (held is None and a['all'] == b['all']):
            on = _approved_reading(c, k, reading) and (held is None or p in held)      # the approved reading has to be there: without it the page holds the OCR's own text
            if not (on and (a['tagged'] == ocrtext.norm(reading) or c.get('code') == code)): out.append(p)
            continue
        if a['all'] == b['all']: continue
        if c.get('code') == code and 'readings' in c:
            m = _on(now, source, p)
            if any(m.values()) and m == _on(c, source, p) and (was is None or m != _on(was, source, p)): under.append(p); continue
        out.append(p)
    return out, under

def _replaced(R, v, c, under, wo, log):
    """The notice's numbers: {n, pages, why} of the OCR words replaced on pages whose list the person didn't have before approving, or None."""
    from . import ocr as O
    rows = [r for r in O.cjk_removed({'apply': log, 'workorder': wo}) if not all(w['why'] == 'draft' for w in r['words'])]      # a page read whole was compared whole
    saw = c.get('replaced')
    if saw is None:                                              # from before the list was recorded: early when it was given before any result
        first = results(R); early = not first or first[0].at > str(v.get('recorded') or '') or COVERS in v and not v[COVERS].get('result')
        rows = rows if early and not v.get(REPLACED) else []
    else: rows = [r for r in rows if r['page'] in under and (saw.get('pages') or {}).get(str(r['page'])) != list_sha(r)]
    old = v.get(REPLACED) or {}; at = {int(p): n for p, n in (old.get('by_page') or {}).items()} | {r['page']: r['total'] for r in rows}
    if not any(at.values()): return None
    return {'n': sum(at.values()), 'pages': sorted(p for p, n in at.items() if n), 'by_page': {str(p): n for p, n in sorted(at.items()) if n},
            'why': old.get('why') or ('not shown' if saw is None or saw.get('from') != 'preview' else 'another list')}

def settle(intake, wo, new_pdf, R, digest=None, session=None, now=None, log=None):
    """report.py, after an apply: the OCR review's state for the PDF just written, in `intake` (the caller's copy; store()
    puts it into the run's own). R: the run folder, with the result before this one still in it. log: apply.py's log. Returns what happened:
    None (no approval to look at), 'kept', 'ended', or 'added' (one that ended before: more pages changed). Never raises: text that can't be
    compared is said to be so."""
    from . import ocr as O
    rv = (intake or {}).get('review')
    if not isinstance(rv, dict): return None
    intake[SEEN] = state_sha(rv); when = now or datetime.datetime.now().isoformat(timespec='seconds'); by = {'session': session} if session else {}
    recover(R, rv); expire(rv, wo, when, {c['page'] for c in O.corrections(intake)}, **by)
    v = rv.get('ocr_text_approved'); over = None
    if not isinstance(v, dict) and isinstance(rv.get(O.RESET), dict): over = approval_of(rv)
    if not isinstance(over or v, dict) or (over or v).get('verdict') != O.APPROVED: return None
    v = over or v
    pages = O.showable_pages(intake); code = code_sha(); source = os.path.join(R, '_intake', 'intake.pdf'); readers = []
    def read(p): readers.append(ocrtext.Reader(p)); return readers[-1]
    x = {**inputs(wo, intake, digest), 'texts': {str(i['page']): i.get('text') for i in wo.get('page_readings') or [] if isinstance(i, dict) and isinstance(i.get('page'), int)}}
    held = None if log is None else {r['page'] for r in log.get('page_readings') or [] if isinstance(r, dict) and r.get('checked_draft')}
    bare = {r['page'] for r in (log or {}).get('page_readings') or [] if isinstance(r, dict) and r.get('not_attached')}
    note = why = c = None; changed, under = [], []
    try:
        src, new = read(source), read(new_pdf)
        path, base, c = base_of(R, v)
        if path:
            was = {**inputs(base.order, None, digest), 'corrections': {str(p): s[:16] for p, s in (base.fixes or {}).items() if s}} if base else None   # corrections it holds, not those saved since
            (changed, under), why = judge(v, pages, new, read(path), src, x, was, c, code, held, bare), 'changed'
        else:                                                          # its PDF isn't known, or is gone
            cur = _load(os.path.join(R, 'record.json')); p = _result(R, cur) or source; why = 'unknown'; known, early = True, False
            redone = os.path.exists(p) and os.path.samefile(p, new_pdf)                    # the same run made again in its folder: the earlier result is gone
            if redone: p = source
            away = None
            if c and c.get('input') not in (None, file_sha(source)): changed = pages          # given for another intake's text
            elif c: changed = away = missing(c, x, pages, src, {str(n) for n in v.get('cjk_drafts') or []} | set(c.get('drafts') or {}))      # it came with another run
            elif redone: known = False
            else:
                L = results(R) if cur else []; g = _given(L, v); early = not g or g[1]; known = not (early and _came_along(R, v))
                if g and g[1] and L[0].pdf: p = L[0].pdf                                   # given before any result was made: the first one is what it is held against
                elif cur: changed, sure = moved(R, v, R, cur, rv, pages); known = known and sure      # what current() says of the result before this one
            old = read(p); mine = own_readings(rv, wo, log)                                # an AI reading approved in this wording covers its page
            changed = sorted({*changed, *(n for n in pages if n <= len(new) and (n > len(old) or new.page(n)['all'] != old.page(n)['all']) and not (n in mine and new.page(n)['tagged'] == ocrtext.norm(mine[n])))})
            if changed and changed == away: why = 'changed'                                 # every one of them lacks words or a reading that were approved: known, not unproved
            if not changed and (not known or early and any(n <= len(new) and n <= len(src) and new.page(n)['all'] != src.page(n)['all'] for n in pages)): note = True
    except Exception as e: changed, why = pages, 'unreadable'; print(f'note: the approved OCR text could not be compared ({type(e).__name__}: {e})')
    finally:
        for r in readers: r.close()
    gone = readings_gone(rv)                                       # a reading this approval names, with no approval of its wording left: the first apply says so, as a later one would
    if gone and (not changed or why == 'unknown' and set(changed) <= set(gone)): why = 'gone'
    changed = sorted({*changed, *gone})
    event = {'date': when, 'action': TEXT_CHANGED, 'why': why, **by}
    if over: return 'added' if changed and note_change(rv, event, changed) else None
    if changed: note_change(rv, event, changed); return 'ended'
    v = rv['ocr_text_approved'] = json.loads(json.dumps(v))
    gone = _replaced(R, v, c or {}, under, wo, log) if log is not None else None
    if gone: v[REPLACED] = gone
    was = (c or {}).get('drafts') or {}                               # a wording noted in the old way is kept as it was: the page's own text was compared
    v[COVERS] = {'input': file_sha(source), 'result': file_sha(new_pdf), 'code': code, **{k: x[k] for k in ('readings', 'corrections', 'words')}, **({'drafts': was} if was else {}),
                 **({'replaced': c['replaced']} if 'replaced' in (c or {}) else {}), **_unattached(log, was)}
    if note: v[NOTE] = when
    return 'kept'

# ------------------------------------------------------------------ putting it into the run
SEEN = 'review_seen'                                     # intake.json's review as settle() read it, by fingerprint: whether a verdict or correction came meanwhile
def state_sha(rv): return _sha(json.dumps(rv, sort_keys=True, ensure_ascii=False))

def store(R, intake, again=None, say=print):
    """The OCR review's state settled by report.py, put into the run's _intake/intake.json (and intake.md beside it). again(intake): settles a
    newer state once more, when a verdict or a correction was recorded while the apply ran; `intake` then takes the result."""
    from . import ocr as O
    path = os.path.join(R, '_intake', 'intake.json')
    if not os.path.exists(path): return False
    with O.verdict_lock(R): return put(R, intake, again, say)

def put(R, intake, again=None, say=print):
    """store() for a caller that holds the verdict lock (a re-apply's promotion)."""
    from . import ocr as O
    path = os.path.join(R, '_intake', 'intake.json'); mine = core.load(path); seen = (intake or {}).pop(SEEN, None)
    if mine is None or seen is None: return False
    rv, got = mine.get('review') or {}, (intake or {}).get('review') or {}
    if rv == got: return False
    newer = state_sha(rv) != seen
    if newer:                                                    # it stands, and is looked at against this same PDF
        if again: again(mine); mine.pop(SEEN, None)
        intake['review'] = json.loads(json.dumps(mine.get('review') or {}))
        if not again: return False
    else: mine['review'] = json.loads(json.dumps(got))
    O.put_intake(R, mine, say); return True
