"""review/hawaiian.py: a person who reads Hawaiian says the pages the AI read match the scan (#227). No model, nothing sent.

    pages(rec)                  the pages that ask for it: read by the AI as Hawaiian, or named by that check's row
    section(R)                  what the review page shows: each page's text in the finished PDF, the words the AI changed, the tick
    record(R, fields, ...)      the tick, or taking it back: the same locks and the same write path as a verdict (review/ocr.py)
    settle(rv, pdf, when)       after an apply: the tick ends when a page it was given for reads differently now

Optional: it closes those pages' rows on the "Deferred" list (lib/glance.py) and never decides Ready to ship. It is kept in the OCR
review, intake.json's `review`: `hawaiian_checked` {reviewer, date, recorded, via, session, pages: {page: fingerprint of its text}}; one that
ended or was taken back goes to `hawaiian_history`."""

import os, datetime, hashlib, traceback
import pikepdf
from . import core, ocr as O, ocrcover
from lib import glance as G, ocrtext


def _haw(r):
    return isinstance(r, dict) and r.get('kind') != 'cjk' and isinstance(r.get('page'), int)


def pages(rec):
    return G.hawaiian_pages(rec or {})


def _texts(pdf, ps):
    with ocrtext.Reader(pdf) as r:
        return {p: r.page(p) for p in ps if 1 <= p <= len(r)}


def _sha(x):
    return ocrcover.text_sha(x['all'])


def _reads_as(x, sha):
    """The page x reads as the one with this fingerprint did, as lib/ocrtext.same tells it: a page with a hidden soft hyphen that isn't as it should be
    never does, and one that verify.py proved since reads as it did before."""
    if x.get('unsure'):
        return False
    return sha in (_sha(x), ocrcover.text_sha(x.get('drawn') or x['all']))


UNREADABLE = 'The finished PDF could not be read, so these pages cannot be checked here. Ask the person who looks after this app to check the file.'
APP_ERROR = 'These pages cannot be shown because of an error in the app. The finished PDF itself may be sound. Ask the person who looks after this app to look at its log.'


def _why(e, did):
    """The sentence for a failed read, and its line in the log: a file that can't be opened or read, or a fault of the app, with where it happened."""
    file = isinstance(e, (pikepdf.PdfError, pikepdf.PasswordError, pikepdf.DataDecodingError, OSError))
    print(
        f'note: the pages in Hawaiian could not be {did} ({type(e).__name__}: {e})'
        + ('' if file else '\n' + ''.join(traceback.format_exception(e))),
        flush=True,
    )
    return UNREADABLE if file else APP_ERROR


def section(R, texts=None):
    """The review page's section for run folder R; None when no page asks for it, or nothing is finished yet: the tick is for a finished PDF's text.
    With `unreadable`, a sentence, the finished PDF could not be opened: the section says so and offers no box."""
    rec = core.load(os.path.join(R, 'record.json'))
    ps = pages(rec)
    pdf = ocrcover._result(R, rec) if ps else None
    if not pdf:
        return None
    try:
        texts = _texts(pdf, ps) if texts is None else texts
    except Exception as e:  # #227: the rest of the review page still opens
        return {'unreadable': _why(e, 'read'), 'state': None, 'tick': None, 'ended': None, 'pages': []}
    read = {r['page']: r for r in (rec.get('apply') or {}).get('page_readings') or [] if _haw(r)}
    labels = core._index(
        core.load(os.path.join(R, '_audit', 'digest.json'))
        or core.load(os.path.join(R, 'reviews', '_audit', 'digest.json'))
        or {}
    )[0]
    rv = ((core.load(os.path.join(R, '_intake', 'intake.json')) or {}).get('review')) or {}
    v = rv.get(G.HAW_OK)
    past = [x for x in rv.get(G.HAW_HISTORY) or [] if isinstance(x, dict)]
    return {
        'state': state(texts),
        'tick': {k: v.get(k) for k in ('reviewer', 'date')} if G.hawaiian_checked({'review': rv}, ps) else None,
        'ended': {k: past[-1].get(k) for k in ('reviewer', 'date', 'why')}
        if past and not v and past[-1].get('why') != 'taken back'
        else None,
        'pages': [
            {
                'page': p,
                'label': labels.get(p),
                'text': (texts.get(p) or {}).get('show') or '',
                'read': p in read,
                'changes': [c for c in (read.get(p) or {}).get('changes') or [] if isinstance(c, list) and len(c) == 2],
            }
            for p in ps
        ],
    }


def state(texts):
    return hashlib.sha256('\n'.join(f'{p}:{_sha(x)}' for p, x in sorted(texts.items())).encode()).hexdigest()[:16]


def end(rv, why, when, **by):
    """The tick goes to the history with why it ended. True when there was one."""
    v = rv.pop(G.HAW_OK, None)
    if not isinstance(v, dict):
        return False
    rv.setdefault(G.HAW_HISTORY, []).append({**v, 'why': why, 'ended': when, **by})
    return True


def record(R, fields, via, held=False, session=None, date=None, say=print, wait=None):
    """fields: tick (True or False), reviewer, state (what the page showed). Returns the tick now standing, or None."""
    R = os.path.abspath(R)
    now = datetime.datetime.now().isoformat(timespec='seconds')

    def go(intake, rec):
        ps = pages(rec)
        pdf = ocrcover._result(R, rec) if ps else None
        if not pdf:
            raise ValueError('this book has no pages in Hawaiian to check')
        who = O.one_line("the reviewer's name", fields.get('reviewer'), O.WHO_MAX, required=True)
        try:
            texts = _texts(pdf, ps)
        except Exception as e:
            raise O.refusal(f'the finished PDF could not be read ({type(e).__name__})', _why(e, 'read'))
        if fields.get('state') != state(texts):
            raise O.refusal(
                'the text of these pages changed since it was shown',
                'The text of these pages changed since this page was loaded. Reload the page, then tick the box again.',
            )
        rv = intake.setdefault('review', {})
        end(rv, 'recorded again' if fields.get('tick') else 'taken back', now, ended_by=who)
        if fields.get('tick'):
            rv[G.HAW_OK] = {
                'reviewer': who,
                'date': date or now[:10],
                'recorded': now,
                'via': via,
                **({'session': session} if session else {}),
                'pages': {str(p): _sha(texts[p]) for p in ps if p in texts},
            }
        O._store(R, intake, rec, lambda r: None, say, mirror=lambda r: O.mirror(intake, r))
        return rv.get(G.HAW_OK)

    return O._locked(R, held, wait, 'hawaiian check', go, always=True)


def settle(rv, pdf, when, **by):
    v = rv.get(G.HAW_OK)
    if not isinstance(v, dict):
        return
    was = v.get('pages') or {}
    try:
        now = _texts(pdf, [int(p) for p in was])
    except Exception as e:
        _why(e, 'compared')
        end(rv, 'unreadable', when, **by)
        return
    if len(now) != len(was) or not all(_reads_as(x, was[str(p)]) for p, x in now.items()):
        end(rv, 'changed', when, **by)
