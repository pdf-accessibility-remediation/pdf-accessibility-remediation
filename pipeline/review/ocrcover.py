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
verdict, every page that changes is added to the list, by a later apply or a correction. A page comes off it, and the approval is in force again
when none is left, in two cases: a correction that no apply has seen is removed again, of a page the approval covered without it (give_back, #224), and
the PDF just written holds the approved text again, compared with the very PDF the approval was given for (settle). So does a page whose approval ended
beside another verdict: the verdict's `ended` says which pages, whose approval, and with `covers` for what text. A page is never given back on a guess: an
approval without `covers`, or one that couldn't be compared, stays ended.
An approval that still holds is bound to the new PDF, so the next apply is compared with that one.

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
words and readings in its session, open; a later result whose text differs from the current one, open. With none of them the reviews after it
can still tell (later, 56b F1): the session after it started from its readings, so where those aren't the ones the current result was made from,
open; a review that went back past it, a session that changed a reading from readings that aren't known, a session's record that names another PDF
than its result's, a link between sessions that can't be trusted, a result on the way whose session's record is gone, or one that can't be read, open,
saying that it couldn't be compared. Only with none of these (or with the approved readings proved the same) it stays approved, with a note that
it couldn't be compared, and any page that a later apply changes ends it. The note is never evidence: an approval that has it is looked at again in
the same way at every apply and on every page.

An earlier approval of a draft reading named its page only. Its wording is taken from the result it was given for, and from nowhere else
(recover); without that the person chooses again, and no page says that the next apply attaches it. After an apply, an approval that names an
AI reading of which no approval is left (not proved, or another wording or none was applied) ends for that page, the first apply as a later one.

Between applies such an approval is shown for what it was given for (current): every page and report takes the record through that one
function, so that none shows "Approved" over text that changed since, and none closes a good approval. When nothing tells, it carries the same note as
after an apply. Nothing it works out is stored.

An approval can name pages (lib/ocrpages.py). It then covers those only, and a change on another page leaves it alone. The next verdict that names
pages keeps in `earlier` what this one says about the others, as far as their text is provably what was approved (carry): its own `covers` stands for
all of them from then on.

Nothing here writes a PDF.
"""

import datetime, hashlib, json, os, sys, unicodedata
from . import core, editedocr
from lib import cjkocr, ocrfix, ocrpages as OP, ocrtext, ocrwords, prepinput
from lib.glance import (
    restored_pages as G_restored,
    READ_OK,
    READ_LEFT,
    READ_HISTORY,
    SINCE,
    UNSURE,
    ended_approval,
    readings_gone,
)

COVERS, NOTE, REPLACED, TEXT_CHANGED, LEFT_OUT = 'covers', 'covers_note', 'replaced_since', 'text changed', 'left out'
HERE = core.HERE
# the code that decides and writes OCR text; a change in any of it can place the same reading differently
CODE_FILES = ('apply.py',) + tuple(
    f'lib/{n}.py'
    for n in (
        # every part of apply.py: their steps share the tag tree and the page's content
        *sorted(f[:-3] for f in os.listdir(os.path.join(HERE, 'lib')) if f.startswith('apply_') and f.endswith('.py')),
        'settings',
        'cjkocr',
        'gaptext',
        'hidfont',
        'ocrfix',
        'ocrgap',
        'ocrwords',
        'opwords',
        'pagereads',
        'langcands',
        'tagfix',
        'prepinput',
    )
)


def _sha(x):
    return hashlib.sha256(x.encode('utf-8') if isinstance(x, str) else x).hexdigest()


def file_sha(path):
    try:
        with open(path, 'rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest()
    except OSError:
        return None


def text_sha(t):
    return _sha(unicodedata.normalize('NFC', str(t or '')).strip())[:16]


def code_sha():
    h = hashlib.sha256()
    for n in CODE_FILES:
        p = os.path.join(HERE, n)
        h.update(n.encode() + b'\0')
        if os.path.exists(p):
            with open(p, 'rb') as f:
                h.update(f.read())
        h.update(b'\0')
    return h.hexdigest()[:16]


# ------------------------------------------------------------------ what is to be attached
def inputs(wo, intake, digest=None):
    """The texts an apply of this order attaches to OCR pages, by fingerprint: {readings, corrections, words}."""
    from . import ocr as O

    ids = {w.get('id'): w.get('text') for w in (digest or {}).get('ocr_words') or [] if isinstance(w, dict)}
    rd = {
        str(x['page']): text_sha(x.get('text'))
        for x in (wo or {}).get('page_readings') or []
        if isinstance(x, dict) and isinstance(x.get('page'), int)
    }
    words = {
        w.get('text') or ids.get(w.get('id')): text_sha(w.get('reads'))
        for w in (wo or {}).get('ocr_words') or []
        if isinstance(w, dict)
    }
    back = {
        str(p): text_sha(ocrtext.norm(prepinput.saved(intake, p).get('text'))) for p in OP.with_choice(intake, OP.TEXT)
    }  # B1.1: the text put back on a page that intake left without
    return {
        'readings': rd,
        'corrections': {str(c['page']): ocrfix.sha(c['text'])[:16] for c in O.corrections(intake)},
        'words': {k: v for k, v in words.items() if k},
        **({'restored': back} if back else {}),
        **_places(wo),
    }


def _places(wo: dict | None) -> dict[str, dict[str, str]]:
    """{'places': {page: fingerprint}} of the readings an order gives to single places of a word form, or {} when it gives none."""
    by: dict[str, list] = {}
    for x in (wo or {}).get('ocr_places') or []:
        by.setdefault(str(x['page']), []).append([x['id'], x['text'], x['nth'], x['at'], x['reads']])
    return (
        {'places': {p: text_sha(json.dumps(sorted(rows), ensure_ascii=False)) for p, rows in by.items()}} if by else {}
    )


def restored_in(rec):
    """The same of the pages a finished result holds such text on."""
    return {'restored': {str(p): text_sha(ocrtext.norm(r.get('text'))) for p, r in G_restored(rec).items()}}


def _folder(R, rec):
    from . import sessions as S

    return S.P(R)['dir'] if rec else R


def current_order(R, rec):
    """(the work order as decided at this moment, the digest): an open review's auto-saved choices, a finished review that
    waits to be applied, else the order the finished result was made from (before any: the AI's)."""
    from . import sessions as S

    W = _folder(R, rec)
    digest = core.load(os.path.join(W, '_audit', 'digest.json')) or {}
    data, ai = core.load(os.path.join(W, 'review_items.json')), core.load(os.path.join(W, 'workorder.ai.json'))
    if data and ai:  # a review is open (run_api.sh's stop counts: its page may not be open yet)
        d = core.load(os.path.join(W, 'review_decisions.json')) or {}
        wo = core.apply_decisions(ai, data.get('items') or [], d.get('decisions') or {})
        core.add_entries(
            wo,
            [a for a in d.get('additions') or [] if isinstance(a, dict) and a.get('kind') == 'ocr_words'],
            data.get('addable') or {},
        )
        return wo, digest
    if rec:
        cur = str((rec.get('review') or {}).get('session') or '')
        good, bad = S.read_all(R)
        if any(i > cur for i in bad):
            raise S.Damaged(
                [i for i in bad if i > cur]
            )  # it may be the review that waits: no older order is taken for it
        waiting = [s for s in good if s.get('status') == 'finished' and str(s['id']) > cur]
        wo = core.load(os.path.join(S.P(R)['sessions'], f'{waiting[-1]["id"]}.workorder.json')) if waiting else None
        return wo or rec.get('workorder') or {}, digest
    return core.load(os.path.join(R, 'workorder.json')) or ai or {}, digest


def source_of(R):
    """The PDF the run works on: what intake wrote, else a hand-edited copy as it was brought back (handedit.py import: intake has nothing to do there)."""
    p = os.path.join(R, '_intake', 'intake.pdf')
    if os.path.isfile(p):
        return p
    H = os.path.join(R, '_handedit')
    name = ((_load(os.path.join(H, 'hand_edit.json')) or {}).get('edited') or {}).get('file')
    return next(
        (
            q
            for n in ('input.pdf', os.path.basename(str(name or '')))
            if n
            for q in [os.path.join(H, n)]
            if os.path.isfile(q)
        ),
        p,
    )


def covers(R, intake, rec, shown=None):
    """What an approval given now is given for. shown: the list of replaced words the person had on the page (review/ocr.py replaced_list), proved by the
    mark the page sent; None without one (a verdict from a terminal), and then no list is said to have been shown."""
    from . import ocr as O

    wo, digest = current_order(R, rec)
    out = {
        'input': file_sha(source_of(R)) or (wo.get('source') or {}).get('sha256'),
        'code': code_sha(),
        **inputs(wo, intake, digest),
    }
    pdf = _result(R, rec)
    if pdf:
        out['result'] = file_sha(pdf)
    ok = {p: [x['sha256'] for x in xs] for p, xs in ((intake.get('review') or {}).get(READ_OK) or {}).items() if xs}
    if ok:
        out['drafts'] = ok
    out.update(_unattached((rec or {}).get('apply'), ok))
    out['replaced'] = (
        {'from': shown['from'], 'pages': {str(r['page']): list_sha(r) for r in shown['rows']}}
        if shown and shown['from']
        else {'from': 'none', 'pages': {}}
    )
    return out


def kept(R, intake, rec, now=None, but=()):
    """(the verdict before the next one, or the approval a change ended; the pages whose approval in it stands beside a next verdict that names
    others): those proved to hold the approved text. None, set() without one. now: covers() at this moment; but: the pages the next one names."""
    from . import ocr as O
    from lib import glance as G

    rv = intake.get('review') or {}
    r, old = rv.get(O.RESET), rv.get('ocr_text_approved')
    reset = r if not isinstance(old, dict) and isinstance(r, dict) else None
    if reset:
        old = approval_of(rv)
    if not isinstance(old, dict):
        return None, set()
    a, c = OP.approved(old), old.get(COVERS)
    ps = (OP.required(intake) if a is None else a) - set(but)
    if not ps or not isinstance(c, dict) or old.get(NOTE):
        return old, set()
    now = now or covers(R, intake, rec)
    if c.get('input') != now.get('input') or not reset and c.get('result') != now.get('result'):
        return old, set()
    ds = G.draft_state(intake, rec)
    ps -= {
        *ds['unconfirmed'],
        *ds['leaving'],
        *ds['asked'],
        *((reset or {}).get('pages') or [(reset or {}).get('page')]),
    }
    return old, _same(R, rec, c, now, ps) if ps else ps


def carry(R, intake, rec, v, now):
    """What the verdict before v, or the approval a change ended, still says about the pages v doesn't name: v's `earlier`, each part with its own pages.
    now: covers() at this moment. A page that isn't proved to hold the approved text is left out, so it asks for an approval again; one whose approval ended
    goes on as such (`ended`), so that it can still come back (give_back, settle). Changes v."""
    from . import ocr as O

    rv = intake.get('review') or {}
    ended = not isinstance(rv.get('ocr_text_approved'), dict) and isinstance(rv.get(O.RESET), dict)
    mine = OP.listed(v.get('pages'))
    old, keep = kept(R, intake, rec, now, mine) if mine else (None, set())
    if not old:
        return
    every, out = OP.required(intake), []
    for x in OP.parts(old):
        ps = (every if not x.get('pages') else OP.listed(x['pages'])) - mine
        if x.get('verdict') == O.APPROVED:
            ps &= keep
        if ps:
            out.append(OP.part(x, ps))
            mine = mine | ps
    if out:
        v['earlier'] = out
    ends = [e for x in open_ends(old) + (_of_reset(rv, old) if ended else []) for e in [_less(x, mine)] if e]
    if ends:
        v['ended'] = ends
    ps = sorted({*(v.get('cjk_drafts') or []), *(p for p in old.get('cjk_drafts') or [] if p in keep)})
    if ps:
        v['cjk_drafts'] = ps
    had = {
        p: n for p, n in ((old.get(REPLACED) or {}).get('by_page') or {}).items() if int(p) in keep
    }  # the notice about their replaced words goes on with them
    if had:
        v[REPLACED] = {
            'n': sum(had.values()),
            'pages': sorted(map(int, had)),
            'by_page': had,
            'why': old[REPLACED].get('why'),
        }


def _same(R, rec, c, now, pages):
    """Those of the pages for which an approval (c: its covers) was given for the text that is attached now, by the same code or in the current PDF."""
    from . import ocr as O

    parts = ('readings', 'corrections', 'words', 'restored', 'places')
    digest = current_order(R, rec)[1]
    if all((c.get(k) or {}) == (now.get(k) or {}) for k in parts) and c.get('code') == now.get('code'):
        return pages
    has = {
        **inputs((rec or {}).get('workorder'), None, digest),
        'corrections': {str(p): s[:16] for p, s in O.attached(rec).items() if s},
        **restored_in(rec),
    }
    try:
        with _input(R) as src:
            return {
                p
                for p in pages
                if p <= len(src)
                for m in [_on(now, src, p)]
                if m == _on(c, src, p) and (c.get('code') == now.get('code') or m == _on(has, src, p))
            }
    except Exception as e:
        print(f'note: the pages approved earlier could not be compared ({type(e).__name__}: {e})', file=sys.stderr)
        return set()


def _input(R):
    """A reader of the run's input as apply.py reads it: with the text back on the pages where a person asked for it (lib/prepinput.py)."""
    p = source_of(R)
    got = prepinput.prepare(p) if os.path.isfile(p) else None
    if not got:
        return ocrtext.Reader(p)
    r = ocrtext.Reader(got.path)
    shut = r.close

    def close():
        shut()
        got.close()

    r.close = close
    return r


def _unattached(log, ok):
    """{'unattached': pages} of apply.py's log: a reading that only waited there, and that no one approved. {} without one."""
    ps = sorted(
        {
            x['page']
            for x in (log or {}).get('page_readings') or []
            if isinstance(x, dict) and x.get('draft') and isinstance(x.get('page'), int)
        }
        - {int(p) for p in ok or {}}
    )
    return {'unattached': ps} if ps else {}


def list_sha(r):
    """One page's list of replaced OCR words (review/ocr.py cjk_removed), as it is compared: the words, what is read instead and why; and its
    lines across columns, when it has any (the mark of a list without them stays what it was)."""
    across = [
        [[p['ocr'], p['by'], p['line']] for p in r.get('parts') or []],
        [[w['word'], w['line']] for w in r.get('stayed') or []],
    ]
    return _sha(
        json.dumps(
            [[w['word'], w['by'], w['why']] for w in r['words']] + [r['total']] + (across if any(across) else []),
            ensure_ascii=False,
        )
    )[:16]


def _result(D, rec):
    n = ((rec or {}).get('document') or {}).get('output')
    p = os.path.join(D, n) if n else None
    return p if p and os.path.isfile(p) else None


# ------------------------------------------------------------------ the PDF an approval was given for
def _made(rec):
    return str((rec or {}).get('written') or '')


def _load(p):
    """A JSON object from a file, or None: no file, a damaged one, or something else."""
    try:
        x = core.load(p)
    except (OSError, ValueError):
        return None
    return x if isinstance(x, dict) else None


class Result:
    """One applied result of a run, as far as what is left tells. sid: its session ('ai': without a review); D: its folder; rec: its record, None when it is
    gone, damaged, or not this result's; at: when it was made; sha: the fingerprint of its PDF; order: the work order it was made from; fixes: {page:
    fingerprint} of a person's corrections it carries, None when that isn't known; own: its record and its session name the same PDF; damaged: its session's
    record is there and can't be read (never taken for a missing one)."""

    def __init__(x, sid, D, rec, at, sha, order, fixes, own, damaged=False):
        x.sid, x.D, x.rec, x.at, x.sha, x.order, x.fixes, x.own, x.damaged, x._pdf = (
            sid,
            D,
            rec,
            at,
            sha,
            order,
            fixes,
            own,
            damaged,
            (),
        )

    def files(x):
        if x.rec:
            return [p for p in [_result(x.D, x.rec)] if p]
        return (
            sorted(os.path.join(x.D, n) for n in os.listdir(x.D) if n.lower().endswith('.pdf'))
            if os.path.isdir(x.D)
            else []
        )

    @property
    def pdf(x):
        """Its PDF, when the file is the one it made (a record from before 2026-11 has no fingerprint, and then only a session can say so). Hashed once, when asked."""
        if x._pdf == ():
            x._pdf = next((p for p in x.files() if x.sha and file_sha(p) == x.sha), None)
        return x._pdf


def results(R, upto=''):
    """Every result the run is known to have had, oldest first, the current one last. They are counted from the kept versions, the sessions and the
    current record's list of sessions, so that a result whose record, PDF or session is gone or damaged is in the list as well, with what is
    left of it: a number of a session below the current one that nothing describes is a result that may have been. upto: only those made up to then."""
    from . import ocr as O, sessions as S

    P = S.P(R)
    V = P['versions']
    cur = _load(os.path.join(R, 'record.json'))
    here = S.current_id(cur) if cur else None
    kept = (
        {n for n in os.listdir(V) if not n.startswith('.') and os.path.isdir(os.path.join(V, n))}
        if os.path.isdir(V)
        else set()
    )
    good, bad = S.read_all(R)
    ses = {**{i: {} for i in bad}, **{s['id']: s for s in good}}
    rows = {str(w.get('id')): w for w in ((cur or {}).get('review') or {}).get('sessions') or [] if isinstance(w, dict)}
    ids = set(kept)
    for i in (f'{k:03d}' for k in range(1, S.sid_n(here))) if cur else ():
        s, w = ses.get(i) or {}, rows.get(i) or {}
        if s.get('applied') or w.get('applied') or not s and not w:
            ids.add(i)
    if cur and here != 'ai' and (ses.get('001') or {}).get('input_sha256'):
        ids.add('ai')  # the first session was opened on a result: the one without a review
    ids.discard(here if cur else None)
    out, at = [], ''
    for i in sorted(ids, key=lambda n: (S.sid_n(n), n)) + ([here] if cur else []):
        now = bool(cur) and i == here
        D = R if now else os.path.join(V, i)
        s, w = ses.get(i) or {}, rows.get(i) or {}
        rec = cur if now else _load(os.path.join(D, 'record.json'))
        its, mine = (s.get('version') or {}).get('pdf_sha256'), ((rec or {}).get('document') or {}).get('output_sha256')
        if rec and not now and (S.current_id(rec) != i or its and mine and its != mine):
            rec = mine = None  # another result's record
        at = (
            _made(rec) or str(s.get('applied') or w.get('applied') or '') or at
        )  # not known: no earlier than the one before it
        if rec:
            order, fixes = rec.get('workorder'), O.attached(rec)
        else:
            order = _load(P['ai'] if i == 'ai' else os.path.join(P['sessions'], f'{i}.workorder.json'))
            want = (_load(P['basis']) or {}).get('workorder_ai_sha256') if i == 'ai' else s.get('workorder_sha256')
            if order is not None and (not want or S.sha_obj(order) != want):
                order = None
            fixes = (
                {
                    c['page']: c.get('text_sha256')
                    for c in s.get('ocr_corrections') or []
                    if isinstance(c, dict) and isinstance(c.get('page'), int)
                }
                if s
                else None
            )
        out.append(Result(i, D, rec, at, mine or its, order, fixes, bool(mine and mine == its), i in bad))
    return [x for x in out if not upto or x.at <= upto]


def _given(L, v):
    """(which of the results L an approval without `covers` is held against, whether it was given before any was made): the last one made before
    it, else the first. None when that can't be dated."""
    when = str(v.get('recorded') or '')
    if not when or not L:
        return None
    n = [k for k, x in enumerate(L) if x.at <= when]
    return (n[-1], False) if n else (0, True)


def _came_along(R, v):
    """An approval older than the run's own first step: it came with the intake result of another run, which can have held other text."""
    from . import sessions as S

    made = (_load(S.P(R)['basis']) or {}).get('made')
    return not made or str(v.get('recorded') or '') < str(made)


def base_of(R, v):
    """(the PDF the approval was given for or None, that Result, its covers): an approval with `covers` names its PDF; an
    earlier one is dated against the results (its time, and when each was made)."""
    c, L = v.get(COVERS), results(R)
    if c:
        if not c.get('result'):
            p = source_of(R)
            return (p if file_sha(p) == c.get('input') else None), None, c
        for x in reversed(L):
            p = next((f for f in x.files() if file_sha(f) == c['result']), None)
            if p:
                return p, x, c
        return None, None, c
    g = _given(L, v)
    x = L[g[0]] if g and not g[1] else None
    if x and x.pdf:
        from . import ocr as O

        return (
            x.pdf,
            x,
            {
                'drafts': {
                    str(d['page']): [cjkocr.reading_sha(d['reading'])]
                    for d in O.cjk_drafts(x.rec)
                    if d['page'] in (v.get('cjk_drafts') or [])
                }
            },
        )
    return None, None, None


# ------------------------------------------------------------------ the approved wording of draft readings
def wordings(wo):
    """{page: fingerprint} of the order's whole-page readings of Chinese, Japanese and Korean pages."""
    return {
        str(x['page']): cjkocr.reading_sha(x.get('text'))
        for x in (wo or {}).get('page_readings') or []
        if isinstance(x, dict)
        and x.get('kind') == 'cjk'
        and isinstance(x.get('page'), int)
        and not isinstance(x.get('page'), bool)
    }


def close_readings(rv, pages, why, when, keep=(), **by):
    """End the approvals of these pages' readings (all pages: None), keeping them in the history with the reason. keep: fingerprints that stay."""
    ok = rv.get(READ_OK) or {}
    for p in list(ok) if pages is None else [str(x) for x in pages]:
        stay = [x for x in ok.get(p) or [] if x.get('sha256') in keep]
        gone = [x for x in ok.get(p) or [] if x.get('sha256') not in keep]
        rv.setdefault(READ_HISTORY, []).extend({'page': int(p), **x, 'ended': when, 'why': why, **by} for x in gone)
        if not rv[READ_HISTORY]:
            rv.pop(READ_HISTORY)
        if stay:
            ok[p] = stay
        else:
            ok.pop(p, None)


def expire(rv, wo, when, corrected=(), **by):
    """After an apply of wo: an approval of any wording but the one it carried is over, and so is one of a page a person corrected."""
    now = wordings(wo)
    for p in list(rv.get(READ_OK) or {}):
        close_readings(
            rv,
            [p],
            'correction' if int(p) in corrected else 'wording changed',
            when,
            () if int(p) in corrected else (now.get(p),),
            **by,
        )
    left = rv.get(READ_LEFT) or {}
    for p in list(left):
        left[p] = [x for x in left[p] if x.get('sha256') == now.get(p)]
        if not left[p]:
            del left[p]


def recover(R, rv, upto=''):
    """An approval of draft pages from before their wording was recorded (READ_OK missing): each page's wording as the result it was given for
    shows it. Not recovered, so the person chooses again (lib/glance.py readings_gone): no such result, or no record that is proved to be its own (by its PDF,
    or by its session), no "I read …", a wording that isn't the one the approval noted, a page corrected since, or another wording, or one that isn't
    known, in any result made after it. Writes into rv (the caller's copy); once.
    upto: only results made up to then count (a previous result's own page)."""
    from . import ocr as O

    if READ_OK in rv:
        return rv
    v, ended = rv.get('ocr_text_approved'), rv.get(O.RESET)
    if not v and isinstance(ended, dict):
        v = approval_of(rv)
    if not isinstance(v, dict) or not v.get('cjk_drafts'):
        return rv
    rv[READ_OK] = {}
    if v.get('verdict') != O.APPROVED or not v.get('reads'):
        return rv
    L = results(R, upto)
    g = _given(L, v)
    if not g or g[1]:
        return rv
    x = L[g[0]]
    noted = (v.get(COVERS) or {}).get('drafts')
    if not x.rec or noted is None and not x.own and not x.pdf:
        return rv
    fixed = {c['page'] for c in O.corrections({'review': rv})}
    later = [wordings(y.order) for y in L[g[0] + 1 :]]
    for d in O.cjk_drafts(x.rec):
        p, s = str(d['page']), cjkocr.reading_sha(d['reading'])
        want = (noted or {}).get(p)
        if (
            d['page'] not in v['cjk_drafts']
            or d['page'] in fixed
            or noted is not None
            and s not in (want if isinstance(want, list) else ())
            and text_sha(d['reading']) != want
        ):
            continue
        if any(w.get(p) != s for w in later):
            continue
        rv[READ_OK][p] = [
            {
                'sha256': s,
                **{k: v[k] for k in ('reviewer', 'date', 'recorded', 'reads', 'via') if k in v},
                'recovered': True,
            }
        ]
    return rv


# ------------------------------------------------------------------ an approval from before it said what it covers, read for what it was given for
def own_readings(rv, wo, log):
    """{page: the reading} of the draft readings a result attached in a wording a person approved: that approval covers the page's text."""
    texts = {
        x.get('page'): x.get('text')
        for x in (wo or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('kind') == 'cjk'
    }
    ok = rv.get(READ_OK) or {}
    return {
        x['page']: texts[x['page']]
        for x in (log or {}).get('page_readings') or []
        if isinstance(x, dict)
        and x.get('checked_draft')
        and texts.get(x.get('page'))
        and cjkocr.reading_sha(texts[x['page']]) in {a.get('sha256') for a in ok.get(str(x['page'])) or []}
    }


def _written(R, x):
    """What is known of what a Result's OCR pages hold beside the OCR's own text: ({page: fingerprints of its reading and correction}, {misread form: fingerprint of its
    reading}, {form: its pages}, the pages the log names for such words). Without a record, every reading of its order counts: which were attached isn't known."""
    from . import sessions as S

    digest = next(
        (d for d in (_load(os.path.join(p, 'digest.json')) for p in (S.P(R)['audit'], os.path.join(R, '_audit'))) if d),
        {},
    )
    ap = (x.rec or {}).get('apply') or {}
    what = inputs(x.order, None, digest)
    on = {e.get('page') for e in ap.get('page_readings') or [] if isinstance(e, dict) and not e.get('draft')}
    pages = {int(p): (s, None) for p, s in what['readings'].items() if not x.rec or int(p) in on}
    for p, s in (x.fixes or {}).items():
        pages[p] = (None, s)  # a correction takes the reading's place
    single = {f'place on {p}': s for p, s in (what.get('places') or {}).items()}  # no form holds a space
    return (
        pages,
        {**what['words'], **single},
        {
            **{w.get('text'): w.get('pages') or [] for w in digest.get('ocr_words') or [] if isinstance(w, dict)},
            **{k: [int(k.rsplit(' ', 1)[1])] for k in single},
        },
        (ap.get('ocr_words') or {}).get('pages') or [],
    )


def _compared(R, a, b, mine, pages):
    """(the pages whose text differs between the results a and b, whether the text itself was compared): the two PDFs, else what each was made to hold.
    None when neither can be compared. mine: the pages of b that an approval of their AI reading covers."""
    pb = _result(b.D, b.rec)
    if a.pdf and pb:
        try:
            with ocrtext.Reader(a.pdf) as old, ocrtext.Reader(pb) as new:
                return [
                    p
                    for p in pages
                    if p <= len(new)
                    and (p > len(old) or new.page(p)['all'] != old.page(p)['all'])
                    and not (p in mine and new.page(p)['tagged'] == ocrtext.norm(mine[p]))
                ], True
        except Exception:
            pass  # one can't be read: the decisions are left
    if a.order is None or b.order is None:
        return None
    (p0, w0, at0, n0), (p1, w1, at1, n1) = _written(R, a), _written(R, b)
    ask = (
        {*p0, *p1} if a.rec else {p for p, x in p1.items() if x[1] is None or a.fixes is not None}
    )  # without its record only what b holds can be asked about
    out = {p for p in ask if p0.get(p) != p1.get(p) and p not in mine}
    for f in {*w0, *w1}:
        if w0.get(f) != w1.get(f):
            out |= set(at1.get(f) or at0.get(f) or [*n0, *n1])
    return sorted(out & set(pages)), False


def moved(R, v, D, rec, rv, pages):
    """(the pages whose text in `rec`'s result, in folder D, isn't that of the result the approval v was given for, whether that is known, why): v has no
    `covers`, or has the note that it couldn't be compared (NOTE: its `covers` is then of a later PDF, never evidence of what was approved).
    The first of the results from that one on that can be compared with this one decides; with another than the approved one only a change is known,
    never that there was none. A page that now holds an AI reading approved in its wording isn't one. When the approved result can't be compared, what
    the later reviews recorded can still tell (later): why is then 'changed' (a reading applied after it is another), 'unknown' (one was changed and the
    approved one isn't known), 'records' (the records of the later reviews are incomplete or disagree), 'restart' (a review went back past it) or 'damaged'
    (a session's record from it on can't be read); else None. A result made in the same second as the approval may have come after it: then the one
    before it is asked about too, and a change from that one keeps the approval open as 'unknown'."""
    L = results(R, _made(rec))
    n = next((k for k, x in enumerate(L) if x.rec and os.path.realpath(x.D) == os.path.realpath(D)), None)
    L = L[: n + 1] if n is not None else []
    g = _given(L, v)
    if not g:
        return [], False, None
    got = _moved(R, v, L, g, rec, rv, pages)
    if not got[0] and not g[1] and g[0] > 0 and L[g[0]].at == str(v.get('recorded') or ''):
        other = _moved(R, v, L, (g[0] - 1, False), rec, rv, pages)
        if other[0]:
            return other[0], False, 'unknown'
    return got


def _moved(R, v, L, g, rec, rv, pages):
    a, b = L[g[0]], L[-1]
    known = not (g[1] and _came_along(R, v))
    mine = own_readings(rv, rec.get('workorder'), rec.get('apply'))
    if a is b:
        return [], known and bool(g[1] or b.pdf), None
    if a.sha and a.sha == b.sha:
        return [], known, None
    for x in L[g[0] : -1]:  # an approval with the note too: its `covers` is no evidence
        got = _compared(R, x, b, mine, pages)
        if got and (got[0] or x is a):
            return got[0], got[1] and x is a and known, None
        if got:
            break  # another result holds this text: what came between is asked of the reviews
    return later(R, L, g, pages)


# ------------------------------------------------------------------ what the later reviews tell, when the approved result can't be compared (56b F1)
def _decided(ai, decs, adds):
    """{('w', word id) | ('p', page): the reading an order attaches, None for none} of the AI's order with these choices: an approved or untouched
    item is the AI's, a changed one its value, a rejected one none (review/core.py apply_decisions); a note or a group button changes nothing."""
    out = {}

    def one(ai_value, d):
        st = (d or {}).get('status')
        return d.get('value') if st == 'changed' else None if st == 'rejected' else ai_value

    for key in ('ocr_words', 'ocr_places'):  # a place's id is no form's
        for w in ai.get(key) or []:
            if isinstance(w, dict):
                out[('w', str(w.get('id')))] = one(w.get('reads'), decs.get(f'{key}:{w.get("id")}'))
    form_reads = {w.get('id'): w.get('reads') for w in ai.get('ocr_words') or [] if isinstance(w, dict)}
    for w in ai.get('ocr_places') or []:
        if isinstance(w, dict) and ocrwords.as_its_form(
            w, form_reads
        ):  # no card of its own: the form's choice holds there
            out[('w', str(w.get('id')))] = out[('w', str(w['of']))]
    for i, r in enumerate(ai.get('page_readings') or []):
        if isinstance(r, dict) and isinstance(r.get('page'), int):
            out[('p', str(r['page']))] = one(r.get('text'), decs.get(f'page_readings:{i}'))
    for a in adds or []:
        if isinstance(a, dict) and a.get('kind') == 'ocr_words':
            out[('w', str(a.get('target')))] = a.get('value')
    return out


def _attached(wo):
    """The same map of an order as written (a result's own)."""
    out = {
        ('w', str(w.get('id'))): w.get('reads')
        for key in ('ocr_words', 'ocr_places')
        for w in (wo or {}).get(key) or []
        if isinstance(w, dict)
    }
    out.update(
        {
            ('p', str(r['page'])): r.get('text')
            for r in (wo or {}).get('page_readings') or []
            if isinstance(r, dict) and isinstance(r.get('page'), int)
        }
    )
    return out


def _moves(start, end):
    """The ids of the OCR word and page reading choices that may attach another reading, read without the AI's order: approved and untouched are
    the same (the AI's), a note or a group button changes nothing."""

    def one(d):
        st = (d or {}).get('status')
        return (
            ('changed', text_sha(d.get('value'))) if st == 'changed' else ('rejected',) if st == 'rejected' else ('ai',)
        )

    return sorted(
        k
        for k in {*start, *end}
        if str(k).startswith(('ocr_words:', 'ocr_places:', 'page_readings:')) and one(start.get(k)) != one(end.get(k))
    )


def _ocr_adds(adds):
    return sorted(
        (str(a.get('target')), text_sha(a.get('value')))
        for a in adds or []
        if isinstance(a, dict) and a.get('kind') == 'ocr_words'
    )


def _differ(a, b):
    return sorted(
        k
        for k in {*a, *b}
        if (None if a.get(k) is None else text_sha(a[k])) != (None if b.get(k) is None else text_sha(b[k]))
    )


def _start(s):
    """(the choices a session started from, its additions then) as its record keeps them, or None: `start` (a review opened again), else what
    `since_start` says it changed, put back. Older records have neither; then only a choice set in it shows (set_in), and what it was isn't known."""
    if isinstance(s.get('start'), dict):
        return s['start'], s.get('start_additions') or []
    if isinstance(s.get('since_start'), list):
        decs = {k: dict(d) for k, d in (s.get('decisions') or {}).items() if isinstance(d, dict)}
        adds = s.get('additions') or []
        for e in s['since_start']:
            if not isinstance(e, dict):
                continue
            if e.get('id') == 'additions':
                return None  # only the counts are kept: the earlier additions aren't known
            if e.get('id') == 'left_as_is':
                continue  # #227 (leftasis.KEY): a count too, and no decision on the AI's order
            if e.get('was') is None:
                decs.pop(e.get('id'), None)
            else:
                decs[e.get('id')] = e['was']
        return decs, adds
    return None


def _sid_ok(x):
    from . import sessions as S

    return isinstance(x, str) and bool(S.SID.fullmatch(x))


def later(R, L, g, pages):
    """(pages, False, why) when what the reviews after the approved result recorded shows that the text attached later may not be the one approved,
    else ([], False, None). L: the results up to the one looked at (last), g: _given. Read along the sessions that made the last result, from it back
    to the approved one (each session's `from`, or the record's list of sessions where its record is gone):
      damaged   a session's record from the approved result on can't be read: it may hold the change (every OCR page);
      restart   a review went back past the approved result ("Review again from" an earlier one: every OCR page);
      records   (every OCR page) a link that can't be trusted: a session's `from` that is missing, disagrees with the record's row, isn't a session
                number, or points at itself or later; a session's record that names another PDF than its result's record does; a result on the way
                whose session's record is gone (its row alone, or nothing), unless the approved readings are proved the same as the last result's;
      unknown   (its pages) the approved readings aren't known (the session after it isn't bound to its result, or kept no start) and a later
                session changed a reading;
      changed   the readings the session after the approved result started from (the approved ones) aren't those the last result was made from
                (their pages), that session bound to its result.
    The approval keeps its note only when every link back to it was read and nothing shows a change, or when the readings it was given for are
    proved to be the last result's. A reading changed and changed back is no change here. A name, a number, a time or a count alone never shows a
    change and never proves sameness, and text changed by the code alone, with every trace of the approved result gone, isn't seen."""
    from . import sessions as S
    from lib import release as REL

    held, last = L[g[0]], L[-1]
    P = S.P(R)
    good, bad = S.read_all(R)
    ses = {s['id']: s for s in good}
    rows = {}
    for r in (last.rec, _load(os.path.join(R, 'record.json'))):
        rows.update(
            {
                str(w.get('id')): w
                for w in ((r or {}).get('review') or {}).get('sessions') or []
                if isinstance(w, dict) and str(w.get('id')) not in rows
            }
        )
    lo, hi = S.sid_n(held.sid), S.sid_n(last.sid)
    hurt = sorted(i for i in bad if lo <= S.sid_n(i) <= hi)
    if hurt:
        return list(pages), False, 'damaged'
    digest = next(
        (d for d in (_load(os.path.join(p, 'digest.json')) for p in (P['audit'], os.path.join(R, '_audit'))) if d), {}
    )
    at = {
        str(w.get('id')): [p for p in w.get('pages') or [w.get('page')] if p in pages]
        for key in ('ocr_words', 'ocr_places')
        for w in digest.get(key) or []
        if isinstance(w, dict)
    }

    def where(keys):
        return sorted(
            {p for t, k in keys for p in (at.get(k) or [] if t == 'w' else [int(k)] if int(k) in pages else [])}
        )

    # the sessions that made the last result, newest first, back to the approved one
    chain, i, how, top, gone = (
        [],
        last.sid,
        None,
        (None, 'ai', 'summary'),
        [],
    )  # top: where a review starts (the AI's order, or a review kept before sessions)
    while True:
        if i == held.sid or i in top and held.sid == 'ai':
            how = 'reached'
            break
        if i in top or S.sid_n(i) < lo:
            how = 'past'
            break
        if not _sid_ok(i) or i in chain:
            how = 'untrusted'
            break  # no session has such a number, or the links go round
        s, w = ses.get(i), rows.get(i)
        if s is None:
            gone.append(i)  # a result known to be on the way, its session's record gone
        if s is None and w is None:
            how = 'absent'
            break
        f = s.get('from', ()) if s is not None else w.get('from', ())
        if (
            f == ()
            or s is not None
            and w is not None
            and 'from' in w
            and w['from'] != f
            or f not in top
            and (not _sid_ok(f) or S.sid_n(f) >= S.sid_n(i))
        ):
            how = 'untrusted'
            break  # its link is missing, disagrees with the record's, or points at itself or later
        chain.append(i)
        i = f
    if how == 'untrusted':
        return list(pages), False, 'records'  # a link that can't be trusted proves nothing: every OCR page
    if how == 'past':
        return list(pages), False, 'restart'
    ai = _load(P['ai']) or {}
    want = (_load(P['basis']) or {}).get('workorder_ai_sha256')
    ok_ai = bool(want) and S.sha_obj(ai) == want
    gone_pdfs = {str(r.get('version')): r.get('sha256') for r in REL.removed(R) if isinstance(r, dict)}

    def bound(i):
        """Whether session i's record is the one of its result: True when the PDF it says it made is the one that result's record, or its removal by
        "Clean up space", names; False when they name different ones, or it was made from another AI order; None when nothing is left to tell."""
        s = ses.get(i) or {}
        x = next((y for y in L if y.sid == i), None)
        its = (s.get('version') or {}).get('pdf_sha256')
        if (s.get('basis') or {}).get('workorder_ai_sha256') not in (None, want):
            return False
        if x is None:
            return (
                True if s.get('status') == 'finished' else None
            )  # only taken up again ("Review again from"), never applied
        names = {n for n in (((x.rec or {}).get('document') or {}).get('output_sha256'), gone_pdfs.get(i)) if n}
        if not its or not names:
            return None
        return names == {its}

    for i in chain:
        if ses.get(i) and bound(i) is False:
            return list(pages), False, 'records'  # its records disagree: nothing it says is taken

    def own(i):
        """{reading: …} the session i started from and the one it ended with, or None when they aren't known."""
        s = ses.get(i)
        if not s or not ok_ai:
            return None
        st = _start(s)
        if st is None or any(
            str(m.get('id', '')).startswith(('ocr_words:', 'ocr_places:', 'page_readings:'))
            for m in s.get('not_carried') or []
            if isinstance(m, dict)
        ):
            return None
        return _decided(ai, st[0], st[1]), _decided(ai, s.get('decisions') or {}, s.get('additions') or [])

    def key(k):
        """A choice's id as a reading's key: ('w', word id), ('p', page); None for a page reading whose page isn't known."""
        if k.startswith(('ocr_words:', 'ocr_places:')):
            return ('w', k.split(':', 1)[1])
        n = k.split(':', 1)[1]
        rs = ai.get('page_readings') or [] if ok_ai else []
        return (
            ('p', str(rs[int(n)]['page']))
            if n.isdigit()
            and int(n) < len(rs)
            and isinstance(rs[int(n)], dict)
            and isinstance(rs[int(n)].get('page'), int)
            else None
        )

    first = own(chain[-1]) if how == 'reached' and chain else None
    if first is not None:  # the approved readings are known: they are compared with the last result's
        other = _differ(first[0], _attached((last.rec or {}).get('workorder')))
        if other:
            return where(other) or list(pages), False, 'changed' if bound(chain[-1]) else 'unknown'
        return [], False, None  # the same readings: proved, whatever else is gone on the way
    if gone:
        return (
            list(pages),
            False,
            'records',
        )  # a result on the way lost its session's record, and nothing proves its readings
    seen = set()
    for i in chain:  # a change recorded after the approved result, against readings that aren't known
        x = own(i)
        if x:
            seen |= set(_differ(*x))
            continue
        s = ses.get(i)
        if (
            s and not ok_ai and _start(s) is not None
        ):  # the AI's order can't be checked: a choice that may attach another reading
            st = _start(s)
            ks = [key(k) for k in _moves(st[0], s.get('decisions') or {})] + (
                [None] if _ocr_adds(st[1]) != _ocr_adds(s.get('additions')) else []
            )
            if None in ks:
                return list(pages), False, 'unknown'
            seen |= set(ks)
        if s and ok_ai and _start(s) is None:  # an older record: a choice of a reading set in it, from what isn't known
            ks = [
                key(k)
                for k, d in (s.get('decisions') or {}).items()
                if isinstance(d, dict)
                and d.get('set_in') == i
                and k.startswith(('ocr_words:', 'ocr_places:', 'page_readings:'))
            ]
            if None in ks:
                return list(pages), False, 'unknown'
            seen |= set(ks)
    return (where(seen) or list(pages), False, 'unknown') if seen else ([], False, None)


def _its_pages(intake, v):
    """The pages with OCR text that the approval is for: no other page's text is compared for it."""
    from . import ocr as O

    a = OP.approved(v)
    return [p for p in O.showable_pages(intake) if a is None or p in a]


_READ = {}  # current()'s answers in this process: the key says everything they depend on


def _stamp(run):
    """The results of a run and its sessions by name, size and time, without opening one; with the AI's order, the basis and the record of removed PDFs
    that later() reads."""
    from . import sessions as S

    P = S.P(run)
    V = P['versions']
    out = []
    for d in [run, P['sessions']] + ([os.path.join(V, n) for n in sorted(os.listdir(V))] if os.path.isdir(V) else []):
        if not os.path.isdir(d):
            continue
        with os.scandir(d) as it:
            out += [
                (e.path, s.st_size, s.st_mtime_ns)
                for e in it
                if (e.name == 'record.json' or e.name.endswith('.pdf') or d == P['sessions']) and e.is_file()
                for s in [e.stat()]
            ]
    for p in (P['ai'], P['basis'], os.path.join(run, 'release', 'removed.json')):
        try:
            s = os.stat(p)
            out.append((p, s.st_size, s.st_mtime_ns))
        except OSError:
            out.append((p, None, None))
    return tuple(sorted(out, key=str))


def current(R, rec, intake=None):
    """The record as the OCR approval in it stands now, for every place that shows it (Ready to Ship?, To-Do, the home, run, evaluation and review pages, the
    reports): rec itself, or a copy whose review has what an approval from an earlier version left out, worked out from the run and never stored: the
    wordings it approved (recover), the pages whose text changed since it (lib/glance.py SINCE, moved), or the note that it couldn't be compared. intake: the
    run's own intake.json when the caller read it. Nothing is opened for an approval that says what it covers, or that nothing was applied after: the
    common case, on the home page too. An approval with the note is looked at again every time: its `covers` was written without a comparison. Writes
    nothing and never raises: when the run can't be read, the approval is open, saying so (UNSURE 'error'), and a reading it names is asked about."""
    from . import ocr as O
    from lib import release as REL

    out = rec if intake is None or not isinstance(rec, dict) else dict(rec, intake=intake)
    it = (out or {}).get('intake') if isinstance(out, dict) else None
    if (more := editedocr.take_over(R, it, rec)) is not it:
        out = dict(out, intake=more)
        it = more  # #224: an edited copy brought back before it took its OCR approval over
    rv = it.get('review') if isinstance(it, dict) else None
    if not isinstance(rv, dict):
        return out
    v = rv.get('ocr_text_approved')
    said = v if isinstance(v, dict) else approval_of(rv)
    if not OP.standing(said):
        return out
    names = READ_OK not in rv and bool(said.get('cjk_drafts'))
    late = (
        said is v
        and (COVERS not in v or bool(v.get(NOTE)))
        and bool(v.get('recorded'))
        and _made(rec) >= str(v['recorded'])
    )  # the same second: maybe after it
    if not names and not late:
        return out
    try:
        D = os.path.abspath(R)
        run = REL.run_dir_of(D)
        key = (D, _made(rec), state_sha(rv), _stamp(run))
        if key not in _READ:
            got = {k: x for k, x in rv.items()}
            if names:
                recover(run, got, _made(rec))
            since, known, why = moved(run, v, D, rec, got, _its_pages(it, v)) if late else ([], True, None)
            if len(_READ) > 500:
                _READ.clear()
            _READ[key] = got.get(READ_OK), since, known, why
        ok, since, known, why = _READ[key]
    except Exception as e:
        print(
            f'note: what an earlier approval of the OCR text covers could not be worked out ({type(e).__name__}: {e})',
            file=sys.stderr,
        )
        ok, since, known, why = None, [], not late, 'error' if late else None
    if why in ('unknown', 'records', 'restart', 'damaged', 'error'):
        add = {UNSURE: {'pages': since, 'why': why}}  # only a possible change is known: open, saying so
    elif since:
        add = {SINCE: since}
    else:
        add = {} if known else {'ocr_text_approved': {**v, NOTE: v.get(NOTE) or _made(rec)}}
    return dict(out, intake=dict(it, review={**rv, **({READ_OK: ok} if ok is not None else {}), **add}))


# ------------------------------------------------------------------ an approval that ended, and what changed since
approval_of = ended_approval


def note_change(rv, event, pages):
    """Text changed on `pages`. With an approval in force it ends; with one that ended already the pages not on its list are added. With neither:
    nothing to say, and nothing on a page the approval isn't for. A "not approved" or "sent" verdict that keeps earlier approvals stays, without
    these pages. event: {date, action, …}. Returns True when something was written."""
    from . import ocr as O

    v, r = rv.get('ocr_text_approved'), rv.get(O.RESET)
    said = v if isinstance(v, dict) else approval_of(rv) if isinstance(r, dict) else None
    a = OP.approved(said) if said else None
    pages = sorted(p for p in set(pages) if a is None or p in a)
    if not pages:
        return False
    hit = [
        x
        for x in OP.parts(said)
        if x.get('verdict') == O.APPROVED and (not x.get('pages') or OP.listed(x['pages']) & set(pages))
    ]
    if isinstance(v, dict) and v.get('verdict') == O.APPROVED:
        rv.setdefault('history', []).append(v)
        rv['ocr_text_approved'] = None
        who = hit[0] if len(hit) == 1 else v
        rv[O.RESET] = {
            **event,
            **({} if 'page' in event else {'pages': pages}),
            'approved': {k: x[k] for k, x in (('reviewer', who), ('date', who), ('recorded', v)) if k in x},
        }
        return True
    if isinstance(v, dict) and hit:
        gone = [OP.part(x, OP.listed(x['pages']) & set(pages)) for x in hit]
        less = [
            OP.part(x, ps)
            for x in v['earlier']
            for ps in [OP.listed(x['pages']) - (set(pages) if x in hit else set())]
            if ps
        ]
        v = rv['ocr_text_approved'] = {
            **{k: x for k, x in v.items() if k != 'earlier'},
            **({'earlier': less} if less else {}),
            'ended': [
                *(v.get('ended') or []),
                {
                    **event,
                    'pages': pages,
                    'parts': gone,
                    **({COVERS: v[COVERS]} if COVERS in v and not v.get(NOTE) else {}),
                },
            ],
        }
        if not OP.standing(v):
            v.pop(COVERS, None)
        return True
    if not isinstance(r, dict) or v:
        return False
    had = set(r.get('pages') or ([r['page']] if r.get('page') else []))
    new = [p for p in pages if p not in had]
    if not new:
        return False
    r.setdefault('on', sorted(had))
    r['pages'] = sorted(had | set(new))
    r.setdefault('more', []).append({**event, 'pages': new})
    return True


def _events(r):
    """What put pages on the reset's list, oldest first, each with its own pages."""
    on = r.get('on') or r.get('pages') or [r.get('page')]
    return [{**{a: b for a, b in r.items() if a not in ('on', 'pages', 'more', 'approved')}, 'pages': on}] + [
        dict(e) for e in r.get('more') or []
    ]


def _relist(rv, left):
    """The reset with these events only."""
    from . import ocr as O

    first, more = left[0], left[1:]
    rv[O.RESET] = {
        **{a: b for a, b in first.items() if a != 'pages' or 'page' not in first or more},
        'approved': rv[O.RESET]['approved'],
        **(
            {'on': first['pages'], 'pages': sorted({p for x in left for p in x['pages']}), 'more': more} if more else {}
        ),
    }


def open_ends(v):
    """The ends of earlier approvals in this verdict (note_change, carry) whose pages can still get theirs back: each says what it was given for."""
    return [
        e
        for e in (v or {}).get('ended') or []
        if isinstance(e, dict) and isinstance(e.get(COVERS), dict) and not e.get('returned')
    ]


def _of_reset(rv, old):
    """The same of an approval that a change ended whole (old, from the history), page list by page list. Not a page whose AI reading was approved with
    it, which has an approval of its own, nor one that a notice about replaced words names."""
    from . import ocr as O

    c = old.get(COVERS)
    if not isinstance(c, dict) or old.get(NOTE):
        return []
    a = OP.approved(old)
    no = {
        *(old.get('cjk_drafts') or []),
        *map(int, c.get('drafts') or {}),
        *map(int, (old.get(REPLACED) or {}).get('by_page') or {}),
    }
    out = []
    for e in _events(rv[O.RESET]):
        ps = {p for p in e['pages'] if isinstance(p, int) and (a is None or p in a)} - no
        parts = [
            OP.part(x, q)
            for x in OP.parts(old)
            if x.get('verdict') == O.APPROVED
            for q in [ps if not x.get('pages') else ps & OP.listed(x['pages'])]
            if q
        ]
        if parts:
            out.append({**{k: x for k, x in e.items() if k != 'page'}, 'pages': sorted(ps), 'parts': parts, COVERS: c})
    return out


def _less(e, pages):
    """An end without these pages; None when none is left."""
    ps = sorted(set(e['pages']) - set(pages))
    return (
        {**e, 'pages': ps, 'parts': [OP.part(x, q) for x in e['parts'] for q in [OP.listed(x['pages']) & set(ps)] if q]}
        if ps
        else None
    )


def _rejoin(rv, e, pages, when, **how):
    """These pages of an end (open_ends) have their approvals again, in the verdict in force. The end keeps what is left of it; what came back stays beside it,
    with when and why, without its fingerprints."""
    v = rv['ocr_text_approved']
    key = lambda x: tuple(x.get(k) for k in ('verdict', 'reviewer', 'recorded'))
    parts = [dict(x) for x in v.get('earlier') or []]
    for x in e['parts']:
        q = OP.listed(x['pages']) & set(pages)
        has = next((y for y in parts if key(y) == key(x)), None)
        if q and has:
            has['pages'] = OP.span(OP.listed(has['pages']) | q)
        elif q:
            parts.append(OP.part(x, q))
    v['earlier'] = sorted(parts, key=lambda x: str(x.get('recorded') or ''), reverse=True)
    rest = _less(e, pages)
    back = {
        **{k: x for k, x in _less(e, set(e['pages']) - set(pages)).items() if k != COVERS},
        'returned': {'date': when, **how},
    }
    v['ended'] = [y for x in v['ended'] for y in (([rest] if rest else []) + [back] if x is e else [x])]


def _unused(rv, rec, e, c, page, drafts=()):
    """A correction put this page on the list (e), the approval covered its text without one (c: its covers), and nothing can have carried the correction since:
    no result was made since then (the same second counts), and no AI reading of the page was approved (the correction ended that one for good)."""
    k = str(page)
    if (
        e is None
        or not isinstance(c, dict)
        or k in (c.get('corrections') or {})
        or k in (c.get('drafts') or {})
        or page in drafts
    ):
        return False
    if rec and (not _made(rec) or _made(rec) >= str(e.get('date') or '')):
        return False
    return not any(
        x.get('page') == page and str(x.get('ended') or '') >= str(e['date'])
        for x in rv.get(READ_HISTORY) or []
        if isinstance(x, dict)
    )


def give_back(rv, rec, page, who, when):
    """#224: a removed correction takes its page off the list again, and the approval comes back when no page is left on it. Only where the approval
    covered the page's text without the correction, and nothing can have carried the correction since (_unused). The history keeps the approval with its end
    and its return. #227: with a verdict in force that ended or kept only this page's approval, the page gets that one back. Call it when rv's
    corrections are already without this one. Returns 'approved' (it is in force again), 'listed' (other pages are left), 'part' (this page has its approval
    again, beside the verdict in force), or None: nothing changed."""
    from . import ocr as O

    r, v = rv.get(O.RESET), approval_of(rv)
    mine = lambda es: next(
        (x for x in es if x['pages'] == [page] and x.get('action') in ('saved', 'edited', 'removed')), None
    )
    if rv.get('ocr_text_approved'):
        return _page_back(rv, rec, page, mine(open_ends(rv['ocr_text_approved'])[::-1]), who, when)
    if not isinstance(r, dict) or not v or v.get(NOTE):
        return None
    c = v.get(COVERS)
    listed = _events(r)
    e = mine(listed)
    if not _unused(rv, rec, e, c, page, v.get('cjk_drafts') or ()):
        return None
    left = [x for x in listed if x is not e]
    if left:
        _relist(rv, left)
        return 'listed'
    a = OP.approved(v)
    its = lambda d: {p: s for p, s in d.items() if a is None or int(p) in a}
    if its({str(x['page']): ocrfix.sha(x['text'])[:16] for x in O.corrections({'review': rv})}) != its(
        c.get('corrections') or {}
    ):
        return None
    at = next(i for i in reversed(range(len(rv['history']))) if rv['history'][i] is v)
    rv['history'][at] = {**v, 'returned': {'ended': e['date'], 'page': page, 'date': when, 'reviewer': who}}
    rv['ocr_text_approved'] = v
    rv.pop(O.RESET)
    return 'approved'


def _page_back(rv, rec, page, e, who, when):
    """give_back for one page beside a verdict in force. Other approvals that stand in it say with one `covers` what they were given for: this page's has to be
    the same (the PDF, the words, its reading, the code), else the next apply compares the text itself (settle)."""
    if not _unused(rv, rec, e, (e or {}).get(COVERS), page):
        return None
    v, c, k = rv['ocr_text_approved'], e[COVERS], str(page)
    now = v.get(COVERS) if OP.standing(v) else None
    if now and (
        v.get(NOTE)
        or any(now.get(f) != c.get(f) for f in ('input', 'result', 'code'))
        or (now.get('words') or {}) != (c.get('words') or {})
        or (now.get('places') or {}) != (c.get('places') or {})
        or (now.get('readings') or {}).get(k) != (c.get('readings') or {}).get(k)
    ):
        return None
    v[COVERS] = json.loads(json.dumps(now or c))
    (v[COVERS].get('corrections') or {}).pop(k, None)
    _rejoin(rv, e, [page], when, page=page, reviewer=who)
    return 'part'


SINCE_MAX = 40  # a page's changed words listed on its card; the rest are counted


def _ended_pages(rv):
    """#227: {page: (its end, the approval it had)} of the pages whose approval ended beside a verdict on others (`ended`) and that have none again."""
    v = rv.get('ocr_text_approved') or approval_of(rv)
    return {
        p: (e, x)
        for e in (v or {}).get('ended') or []
        if isinstance(e, dict) and not e.get('returned')
        for x in e.get('parts') or []
        for p in OP.listed(x.get('pages')) or ()
    }


def since_pages(rv):
    """#224: the pages whose text changed after the approval of the OCR text that they still wait for a new one of. rv: the review as it stands (current)."""
    from . import ocr as O

    r = rv.get(O.RESET)
    v = rv.get('ocr_text_approved')
    return sorted(
        {
            *(
                (r.get('pages') or ([r['page']] if r.get('page') else []))
                if isinstance(r, dict) and not v
                else rv.get(SINCE) or []
            ),
            *_ended_pages(rv),
        }
    )


def _approved_flow(R, n, rv, v):
    """(the text of page n an approval was given for, or None when it isn't kept; the PDF it is from): the PDF's, unless a correction or a reading
    of the whole page that was approved then hadn't been written into it yet (no PDF then)."""
    from . import ocr as O

    path, base, c = (None, None, None) if v.get(NOTE) else base_of(R, v)
    c, k = c or {}, str(n)
    fix = (c.get('corrections') or {}).get(k)
    if fix and str(((base and base.fixes) or {}).get(n) or '')[:16] != fix:
        return next(
            (
                x['text']
                for x in O.corrections({'review': rv}) + (rv.get(O.CORR_HISTORY) or [])[::-1]
                if x.get('page') == n and ocrfix.sha(x.get('text'))[:16] == fix
            ),
            None,
        ), None
    want = (
        []
        if fix
        else (c.get('drafts') or {}).get(k)
        or ([(c.get('readings') or {}).get(k)] if n not in (c.get('unattached') or []) else [])
    )
    of = lambda wo: [
        x.get('text')
        for x in (wo or {}).get('page_readings') or []
        if isinstance(x, dict)
        and x.get('page') == n
        and {cjkocr.reading_sha(x.get('text')), text_sha(x.get('text'))}
        & set(want if isinstance(want, list) else [want])
    ]
    if any(want) and not (base and of(base.order)):
        return next(
            (
                t
                for wo in (
                    (_load(os.path.join(R, 'record.json')) or {}).get('workorder'),
                    _load(os.path.join(R, 'workorder.ai.json')),
                )
                for t in of(wo)
            ),
            None,
        ), None
    return (O.finished_flow(path, n), path) if path else (None, None)


def words_since(R, n, text):
    """#224: what a page's card says of an approval that no longer covers it: {reviewer, date, words: [[before, now]], more: how many aren't listed}, or
    None when the page isn't one of those. text: the page's text as it stands, a saved correction included. words is None when the approved text isn't
    kept. A word whose reading the approval already named, and that was only written since, isn't one."""
    rec, intake = _load(os.path.join(R, 'record.json')), editedocr.intake_of(R) or {}
    rv = ((current(R, rec, intake) if rec else {'intake': intake}).get('intake') or {}).get('review') or {}
    if n not in since_pages(rv):
        return None
    v = rv.get('ocr_text_approved') or approval_of(rv)
    if not isinstance(v, dict):
        return None
    e, x = _ended_pages(rv).get(n) or (
        None,
        next(
            (
                x
                for x in OP.parts(v)
                if x.get('verdict') == OP.APPROVED and (not x.get('pages') or n in OP.listed(x['pages']))
            ),
            v,
        ),
    )  # #227: whose approval was this page's
    if e:
        v = {
            'recorded': x.get('recorded'),
            **({COVERS: e[COVERS]} if isinstance(e.get(COVERS), dict) else {NOTE: True}),
        }
    out = {'reviewer': x.get('reviewer'), 'date': x.get('date'), 'words': None, 'more': 0}
    from . import ocr as O

    try:
        was, path = _approved_flow(R, n, rv, v)
        now = _result(R, rec)
        found = [] if was is None else ocrfix.changed(was, text)
        # a page number hidden since isn't a word taken out; where `text` still has it, as an earlier correction's does, the full comparison is the shorter one
        if found and now:
            found = min(
                found,
                ocrfix.changed(O.without_numbers(n, now, path, was), text),
                key=lambda ws: sum(len(a) + len(b) for a, b in ws),
            )
    except Exception as e:
        print(f'note: the approved OCR text of PDF {n} could not be read ({type(e).__name__}: {e})', file=sys.stderr)
        return out
    if was is None:
        return out
    named = (v.get(COVERS) or {}).get('words') or {}
    bare = lambda w: w.strip('.,;:!?()[]"“”‘’\'')
    ws = [
        [a, b]
        for a, b in found
        if not any(f in named and named[f] == text_sha(t) for f, t in ((a, b), (bare(a), bare(b))))
    ]
    return {**out, 'words': ws[:SINCE_MAX], 'more': max(0, len(ws) - SINCE_MAX)}


def changed_words(intake, wo, digest):
    """#224: the pages of the misread words whose reading in this order isn't the one the approval in force was given for: the apply writes other
    text there and ends it, so the Finish dialog says so first. {pages, more: a word is printed more often than the digest names pages for (its first
    three)}; no page without an approval that names its words."""
    v = ((intake or {}).get('review') or {}).get('ocr_text_approved')
    a = OP.approved(v)
    was = (v.get(COVERS) or {}).get('words') if OP.standing(v) else None
    if was is None:
        return {'pages': [], 'more': False}
    all_now = inputs(wo, intake, digest)
    now = all_now['words']
    differ = {w for w in {*was, *now} if was.get(w) != now.get(w)}
    ws = [w for w in (digest or {}).get('ocr_words') or [] if isinstance(w, dict) and w.get('text') in differ]
    old, new = v[COVERS].get('places') or {}, all_now.get('places') or {}
    single = {int(p) for p in {*old, *new} if old.get(p) != new.get(p)}
    return {
        'pages': sorted(
            {p for w in ws for p in w.get('pages') or [] if a is None or p in a}
            | {p for p in single if a is None or p in a}
        ),
        'more': any(len(w.get('pages') or []) >= 3 and (w.get('count') or 0) > 3 for w in ws),
    }


# ------------------------------------------------------------------ after an apply
def _approved_reading(c, k, text):
    """The whole-page reading of page k that the approval was given for: this text (an approval from before 2026-12-19 noted text_sha of one)."""
    want = (c.get('drafts') or {}).get(k)
    return text is not None and (cjkocr.reading_sha(text) in want if isinstance(want, list) else text_sha(text) == want)


def _on(x, source, p):
    """What order x (inputs, or an approval's covers) attaches to page p of the run's input: its reading, its correction and the words that the page holds."""
    k, text = str(p), source.page(p)['show']
    return {
        **{a: (x.get(a) or {}).get(k) for a in ('readings', 'corrections', 'restored', 'places')},
        **{w: s for w, s in (x.get('words') or {}).items() if w in text},
    }


def missing(c, now, pages, source, named):
    """The pages on which a word, reading or correction that an approval names isn't what the order just applied attaches: the text it was given for is
    gone there, also where the page now reads as the OCR left it. For an approval whose PDF isn't in the run (it came with another one). Not a reading that
    only waited then, nor the draft readings it approved by their wording (named), which have approvals of their own (readings_gone)."""
    out, waited = [], set(c.get('unattached') or [])
    for p in pages:
        if p > len(source) or str(p) in named:
            continue
        want, has = _on(c, source, p), _on(now, source, p)
        if any(s and has.get(k) != s for k, s in want.items() if not (k == 'readings' and p in waited)):
            out.append(p)
    return out


def judge(v, pages, new, base, source, now, was, c, code, held=None, bare=()):
    """([the pages whose text in `new` no one approved], [those whose text differs from `base` under the approval]). new, base, source:
    lib/ocrtext readers of the new PDF, the one the approval was given for, and the run's input. now: inputs() of the order just applied; was: of
    the order `base` was made from (None: base is the input); c: the approval's covers; held: the pages whose approved reading
    apply.py says it attached (None: not known, then the page's own text decides); bare: those whose approved reading it had nowhere to attach
    (no OCR words): the page's text is what it was, so no text was exchanged and the approval stands. lib/glance.py keeps the requirement open."""
    ticked, out, under = (
        ({str(p) for p in v.get('cjk_drafts') or []} | set(c.get('drafts') or {})) - {str(p) for p in bare},
        [],
        [],
    )
    for p in pages:
        if p > len(new) or p > len(base):
            continue
        a, b, k = new.page(p), base.page(p), str(p)
        reading = now['texts'].get(k)
        if k in ticked and k not in now['corrections'] and not (held is None and a['all'] == b['all']):
            on = _approved_reading(c, k, reading) and (
                held is None or p in held
            )  # the approved reading has to be there: without it the page holds the OCR's own text
            if not (on and (a['tagged'] == ocrtext.norm(reading) or c.get('code') == code)):
                out.append(p)
            continue
        if a['all'] == b['all']:
            continue
        if c.get('code') == code and 'readings' in c:
            m = _on(now, source, p)
            if any(m.values()) and m == _on(c, source, p) and (was is None or m != _on(was, source, p)):
                under.append(p)
                continue
        out.append(p)
    return out, under


def _replaced(R, v, c, under, wo, log):
    """The notice's numbers: {n, pages, why} of the OCR words replaced on pages whose list the person didn't have before approving, or None."""
    from . import ocr as O

    rows = [
        r for r in O.cjk_removed({'apply': log, 'workorder': wo}) if not all(w['why'] == 'draft' for w in r['words'])
    ]  # a page read whole was compared whole; one listed only for its lines across columns has no word replaced
    saw = c.get('replaced')
    if saw is None:  # from before the list was recorded: early when it was given before any result
        first = results(R)
        early = not first or first[0].at > str(v.get('recorded') or '') or COVERS in v and not v[COVERS].get('result')
        rows = rows if early and not v.get(REPLACED) else []
    else:
        rows = [r for r in rows if r['page'] in under and (saw.get('pages') or {}).get(str(r['page'])) != list_sha(r)]
    old = v.get(REPLACED) or {}
    at = {int(p): n for p, n in (old.get('by_page') or {}).items()} | {r['page']: r['total'] for r in rows}
    if not any(at.values()):
        return None
    return {
        'n': sum(at.values()),
        'pages': sorted(p for p, n in at.items() if n),
        'by_page': {str(p): n for p, n in sorted(at.items()) if n},
        'why': old.get('why') or ('not shown' if saw is None or saw.get('from') != 'preview' else 'another list'),
    }


def settle(intake, wo, new_pdf, R, digest=None, session=None, now=None, log=None):
    """report.py, after an apply: the OCR review's state for the PDF just written, in `intake` (the caller's copy; store()
    puts it into the run's own). R: the run folder, with the result before this one still in it. log: apply.py's log. Returns what happened:
    None (no approval to look at), 'kept', 'ended', 'added' (one that ended before: more pages changed), or 'returned' (one that ended has pages back that hold
    the approved text again). Never raises: text that can't be compared is said to be so."""
    from . import ocr as O, hawaiian

    rv = (intake or {}).get('review')
    if not isinstance(rv, dict):
        return None
    intake[SEEN] = state_sha(rv)
    when = now or datetime.datetime.now().isoformat(timespec='seconds')
    by = {'session': session} if session else {}
    recover(R, rv)
    expire(rv, wo, when, {c['page'] for c in O.corrections(intake)}, **by)
    hawaiian.settle(rv, new_pdf, when, **by)
    v = rv.get('ocr_text_approved')
    over = None
    if not isinstance(v, dict) and isinstance(rv.get(O.RESET), dict):
        over = approval_of(rv)
    v = over or v
    stands = OP.standing(v)
    ends = [] if over else open_ends(v)
    if not stands and not ends:
        return None
    pages = _its_pages(intake, v)
    code = code_sha()
    source = source_of(R)
    readers = []

    def read(p):
        readers.append(ocrtext.Reader(p))
        return readers[-1]

    x = {
        **inputs(wo, intake, digest),
        'texts': {
            str(i['page']): i.get('text')
            for i in wo.get('page_readings') or []
            if isinstance(i, dict) and isinstance(i.get('page'), int)
        },
    }
    held = (
        None
        if log is None
        else {r['page'] for r in log.get('page_readings') or [] if isinstance(r, dict) and r.get('checked_draft')}
    )
    bare = {r['page'] for r in (log or {}).get('page_readings') or [] if isinstance(r, dict) and r.get('not_attached')}
    note = why = c = None
    changed, under, back, again = [], [], [], []

    def against(
        v, pages, path, base, c
    ):  # judge, and which of the pages hold the text v's approval was given for, whatever happened between
        was = (
            {
                **inputs(base.order, None, digest),
                'corrections': {str(p): s[:16] for p, s in (base.fixes or {}).items() if s},
                **restored_in(base.rec),
            }
            if base
            else None
        )  # corrections it holds, not those saved since
        old = read(path)
        no, yes = judge(v, pages, new, old, src, x, was, c, code, held, bare)
        since = str(v.get('recorded') or '')
        fixes = c.get('corrections') or {}
        lost = {
            r.get('page')
            for r in rv.get(READ_HISTORY) or []
            if isinstance(r, dict) and str(r.get('ended') or '') >= since
        }
        return (
            no,
            yes,
            [
                p
                for p in pages
                if p not in no
                and p not in lost
                and p <= min(len(new), len(old))
                and x['corrections'].get(str(p)) == fixes.get(str(p))
            ],
        )

    try:
        src, new = _input(R), read(new_pdf)
        readers.append(src)
        for e in ends:  # an approval of some pages that ended beside another verdict: is its text there again?
            path, base, c = base_of(R, e)
            if path:
                _, yes, ps = against(
                    {'recorded': min(str(q.get('recorded') or '') for q in e['parts'])}, e['pages'], path, base, c
                )
                if ps:
                    again.append((e, ps))
                    under += yes
        path, base, c = base_of(R, v) if stands else (None, None, again[0][0][COVERS] if again else None)
        if not stands:
            pass
        elif path:
            (changed, yes, same), why = against(v, pages, path, base, c), 'changed'
            under += yes
            back = same if over and COVERS in v and not v.get(NOTE) else []
            cur = _load(os.path.join(R, 'record.json')) if v.get(NOTE) else None
            if cur:  # its covers was written without a comparison: what the reviews since the approval tell
                ev, sure, ew = moved(
                    R, v, R, cur, rv, pages
                )  # sure with no warning: the approved result itself was compared
                if ev:
                    changed, why = (
                        sorted({*changed, *ev}),
                        'changed' if ew == 'changed' or ew is None and sure else 'unknown',
                    )
        else:  # its PDF isn't known, or is gone
            cur = _load(os.path.join(R, 'record.json'))
            p = _result(R, cur) or source
            why = 'unknown'
            known, early = True, False
            ev, ew = [], None
            redone = os.path.exists(p) and os.path.samefile(
                p, new_pdf
            )  # the same run made again in its folder: the earlier result is gone
            if redone:
                p = source
            away = None
            if c and c.get('input') not in (None, file_sha(source)):
                changed = pages  # given for another intake's text
            elif c:
                changed = away = missing(
                    c, x, pages, src, {str(n) for n in v.get('cjk_drafts') or []} | set(c.get('drafts') or {})
                )  # it came with another run
            elif redone:
                known = False
            else:
                L = results(R) if cur else []
                g = _given(L, v)
                early = not g or g[1]
                known = not (early and _came_along(R, v))
                if g and g[1] and L[0].pdf:
                    p = L[0].pdf  # given before any result was made: the first one is what it is held against
                elif cur:
                    changed, sure, ew = moved(R, v, R, cur, rv, pages)
                    known = known and sure
                    ev = changed if ew else []  # what current() says of the result before this one
            old = read(p)
            mine = own_readings(rv, wo, log)  # an AI reading approved in this wording covers its page
            changed = sorted(
                {
                    *changed,
                    *(
                        n
                        for n in pages
                        if n <= len(new)
                        and (n > len(old) or new.page(n)['all'] != old.page(n)['all'])
                        and not (n in mine and new.page(n)['tagged'] == ocrtext.norm(mine[n]))
                    ),
                }
            )
            if changed and changed == away:
                why = 'changed'  # every one of them lacks words or a reading that were approved: known, not unproved
            if changed and ew == 'changed' and set(changed) <= set(ev):
                why = 'changed'  # the reviews since show another reading on each of them
            if not changed and (
                not known
                or early
                and any(n <= len(new) and n <= len(src) and new.page(n)['all'] != src.page(n)['all'] for n in pages)
            ):
                note = True
    except Exception as e:
        changed, why, back, again = pages if stands else [], 'unreadable', [], []
        print(f'note: the approved OCR text could not be compared ({type(e).__name__}: {e})')
    finally:
        for r in readers:
            r.close()
    gone = (
        readings_gone(rv) if stands else []
    )  # a reading this approval names, with no approval of its wording left: the first apply says so, as a later one would
    if gone and (not changed or why == 'unknown' and set(changed) <= set(gone)):
        why = 'gone'
    changed = sorted({*changed, *gone})
    event = {'date': when, 'action': TEXT_CHANGED, 'why': why, **by}
    if over:
        added = bool(changed) and note_change(rv, event, changed)
        back = set(back) - set(gone)
        left = [
            {**e, 'pages': ps} for e in _events(rv[O.RESET]) for ps in [[p for p in e['pages'] if p not in back]] if ps
        ]
        some = sum(len(e['pages']) for e in left) < sum(len(e['pages']) for e in _events(rv[O.RESET]))
        if left and some:
            _relist(rv, left)
        if left:
            return 'added' if added else 'returned' if some else None
        at = next(
            i for i in reversed(range(len(rv['history']))) if rv['history'][i] is v
        )  # every page on its list holds the approved text again: it is in force
        rv['history'][at] = {
            **v,
            'returned': {
                'ended': rv[O.RESET].get('date'),
                'pages': sorted(back),
                'date': when,
                'why': 'same text',
                **by,
            },
        }
        rv['ocr_text_approved'] = v
        rv.pop(O.RESET)
    elif changed:
        note_change(rv, event, changed)
    if again and rv.get('ocr_text_approved'):
        for e, ps in again:
            _rejoin(rv, e, ps, when, why='same text', **by)
    v = rv.get('ocr_text_approved')
    if not OP.standing(v):
        return (
            'ended' if changed else None
        )  # else: earlier approvals of other pages still stand in it, for this PDF from now on
    v = rv['ocr_text_approved'] = json.loads(json.dumps(v))
    gone = _replaced(R, v, c or {}, under, wo, log) if log is not None else None
    if gone:
        v[REPLACED] = gone
    was = (c or {}).get(
        'drafts'
    ) or {}  # a wording noted in the old way is kept as it was: the page's own text was compared
    v[COVERS] = {
        'input': file_sha(source),
        'result': file_sha(new_pdf),
        'code': code,
        **{k: x[k] for k in ('readings', 'corrections', 'words', 'restored', 'places') if k in x},
        **({'drafts': was} if was else {}),
        **({'replaced': c['replaced']} if 'replaced' in (c or {}) else {}),
        **_unattached(log, was),
    }
    if note:
        v[NOTE] = when
    return 'returned' if over or again and not changed else 'ended' if changed else 'kept'


# ------------------------------------------------------------------ putting it into the run
SEEN = 'review_seen'  # intake.json's review as settle() read it, by fingerprint: whether a verdict or correction came meanwhile


def state_sha(rv):
    return _sha(json.dumps(rv, sort_keys=True, ensure_ascii=False))


def store(R, intake, again=None, say=print):
    """The OCR review's state settled by report.py, put into the run's _intake/intake.json (and intake.md beside it). again(intake): settles a
    newer state once more, when a verdict or a correction was recorded while the apply ran; `intake` then takes the result."""
    from . import ocr as O

    path = os.path.join(R, '_intake', 'intake.json')
    if not os.path.exists(path):
        return False
    with O.verdict_lock(R):
        return put(R, intake, again, say)


def put(R, intake, again=None, say=print):
    """store() for a caller that holds the verdict lock (a re-apply's promotion)."""
    from . import ocr as O

    path = os.path.join(R, '_intake', 'intake.json')
    mine = core.load(path)
    seen = (intake or {}).pop(SEEN, None)
    if mine is None or seen is None:
        return False
    first = editedocr.KEY not in mine
    mine = editedocr.take_over(R, mine) if editedocr.KEY in intake else mine
    rv, got = mine.get('review') or {}, (intake or {}).get('review') or {}
    if rv == got and not (first and editedocr.KEY in mine):
        return False
    newer = state_sha(rv) != seen
    if newer:  # it stands, and is looked at against this same PDF
        if again:
            again(mine)
            mine.pop(SEEN, None)
        intake['review'] = json.loads(json.dumps(mine.get('review') or {}))
        if not again:
            return False
    else:
        mine['review'] = json.loads(json.dumps(got))
    O.put_intake(R, mine, say)
    return True
