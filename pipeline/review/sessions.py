"""review/sessions.py: the review loop's records, with no web server and no HTML (review_workorder.py is its command line).

A finished run keeps its current result at the top of its folder (record.json, review.md, review.html, the PDF). What a
later review needs is kept beside it, in reviews/:

    reviews/basis.json            what every session is checked against: the run id (the review page's browser-draft key),
                                  the pipeline input (path, sha256), the digest's fingerprint (decide.py's run.digest_sha256),
                                  the AI's validated work order's sha256, decided_by
    reviews/_audit/               digest.json, fulltext.json (when the audit that pinned it reproduced the digest), ocr_words/ (books with OCR words);
                                  never the figure crops: they are re-rendered from the input PDF when a review opens
    reviews/workorder.ai.json     the AI's validated work order (written when a review opens; reviewed runs keep it)
    reviews/sessions/NNN.json     one per review: who, when, from which session, every choice (status, value, note, the AI
                                  value it was judged against, the session that set it), what changed since its start,
                                  the review (as review.json had it), the OCR verdict at finish, the version it produced
    reviews/sessions/NNN.workorder.json   the reviewed order that session produced (what apply.py was given)
    reviews/versions/<id>/        an earlier result, moved here when a later one replaced it (<id>: its session, or "ai"
                                  for the result applied without review); its record.json, review.md and PDF are never edited
    reviews/.lock                 held (flock) while a review is open or being applied, by --pin and by run_api.sh's apply
                                  (one at a time per run)

The basis check refuses, never re-matches: the input file's sha256, the kept digest's fingerprint and the AI order's
sha256 must all be the ones the run was made with (handoff/fix-ocr-word-replay: ids are only meaningful against the list
they were written for). A choice is carried into a new session only onto the item with the same id and the same AI value.
"""

import os, re, sys, copy, json, uuid, fcntl, shutil, hashlib, datetime, subprocess, tempfile, threading, time
from . import core, ahead, approvals, leftasis, madetext, notices, restorelines
from lib import (
    digestfit,
    headgroups,
    headlist,
    ruleheads,
    keeplines,
    labeljoin,
    latetext,
    ocrpages,
    plainerrors,
    tablereview,
    textpages,
    topics,
    morenumbers,
    autoclear,
    c2groups,
)
from lib.staffwords import PERSISTS, REPORT
from lib import captionlevels  # #227: a caption whose level differs from its card in the current result

HERE = core.HERE  # pipeline/
SINCE = '2026-10-27'  # per-decision choices are recorded from this date (branch review-loop)
OUT_FILES = ('record.json', 'review.md', 'review.html')  # a version: these and the remediated PDF


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def say_(*a):
    print(*a, flush=True)


def load(p, default=None):
    return core.load(p, default)


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    core.save(p, obj)


def sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def sha_obj(o):
    return hashlib.sha256(
        json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    ).hexdigest()


def norm(x):
    return json.loads(json.dumps(x, ensure_ascii=False))


def sid_n(sid):
    return int(sid) if str(sid).isdigit() else 0


def label(sid):
    return (
        f'session {int(sid)}'
        if str(sid).isdigit()
        else 'the result applied without review'
        if sid == 'ai'
        else str(sid)
    )


NO_AI_START = 'the beginning (no AI call)'  # a PDF edited by hand, brought back for review (decide.py --no-model)


def from_label(src, no_model=False):
    return (
        (NO_AI_START if no_model else "the AI's decisions")
        if src in ('ai', None)
        else 'the recorded summary of a previous review'
        if src == 'summary'
        else label(src)
    )


def no_model(R):
    """A run whose work order was not made by an AI (decide.py --no-model: a PDF edited by hand, brought back for review):
    its "AI's decisions" are an empty order, so the page and the panel say "the beginning" instead."""
    rec = load(os.path.join(R, 'record.json')) or {}
    if (rec.get('run') or {}).get('no_model') or (load(os.path.join(R, 'run.json')) or {}).get('no_model'):
        return True
    return str((basis(R) or {}).get('decided_by') or '').startswith('no AI call')


def P(R):
    """The paths in a run folder's reviews/."""
    b = os.path.join(R, 'reviews')
    return {
        'dir': b,
        'basis': os.path.join(b, 'basis.json'),
        'audit': os.path.join(b, '_audit'),
        'ai': os.path.join(b, 'workorder.ai.json'),
        'sessions': os.path.join(b, 'sessions'),
        'versions': os.path.join(b, 'versions'),
        'lock': os.path.join(b, '.lock'),
        'work': os.path.join(b, 'work'),
        'promoting': os.path.join(b, 'promoting.json'),
        'items': os.path.join(b, 'review_items.json'),
        'draft': os.path.join(b, 'review_decisions.json'),
    }


CLEARED = (
    "This PDF's working files were cleared after it shipped, so it can't be changed here. To work on it again, start a new "
    'run of the PDF from the home page.'
)


def not_cleared(R):
    """Refused when the run's working files were cleared (or a clear is under way: release/cleared.json in either state;
    review/clear.py, #45). Every command that writes a new version or result checks it, from the app or the terminal."""
    from lib import release as REL

    if REL.cleared(R):
        raise Refused(CLEARED)


class Refused(Exception):
    """A check failed: nothing was written."""


class Damaged(Refused, ValueError):
    """A session's record (reviews/sessions/NNN.json) can't be read: cut off, not JSON, or not a session. It is never read as missing, never written
    over and its number is never given again; what depends on it is refused in these words (a ValueError too, so the app's pages show them)."""

    def __init__(x, sids):
        x.sids = sorted(sids, key=sid_n)
        n = [f'Session {int(i)}' for i in x.sids]
        super().__init__(
            f"The record of {' and '.join([', '.join(n[:-1]), n[-1]] if len(n) > 1 else n)} of this book can't be read, so this can't be done now. "
            f'Nothing was changed. {REPORT}'
        )


# what to do when a run can no longer be reviewed (its audit is not today's): a new run of the book from its saved reply
FALLBACK = (
    "this run cannot be reviewed again. A new run of the book on today's code can be (it is not a review of this "
    'result): python3 review_workorder.py <this run> --replay-to <new run folder> copies its _intake/ and saved reply, '
    'then run the command it prints (INTAKE_REUSE=1 REPLY=… REVIEW=1, no AI request)'
)
# the same for the app's pages (library staff): no command there; it is in the job's log and in docs/review-again.md
FALLBACK_PAGE = (
    "This run can't be reviewed again: the pipeline has changed since it was made. A new run of the book from "
    'its saved AI reply is required instead (free, no AI request): select "New run from the saved reply". ' + PERSISTS
)


def readable(fn, *a):
    """fn(*a) on the kept digest; a digest this version of the review step cannot read is refused, not a traceback."""
    try:
        return fn(*a)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        raise Refused(
            f'the kept digest cannot be read by this version of the review step ({type(e).__name__}: {e}): {FALLBACK}'
        )


# ------------------------------------------------------------------ the basis
def ai_order(rec):
    """The AI's validated work order of a finished run, from its record; None when it cannot be recovered."""
    if rec.get('workorder_ai') is not None:
        return rec['workorder_ai']
    rv = (rec.get('review') or {}).get('workorder')
    if rv and rv.get('changes'):
        return None  # changed in review, and the AI's version was not kept
    wo = copy.deepcopy(rec.get('workorder') or {})
    wo.pop('reviewed_by', None)
    wo.pop('figure_review', None)
    wo.pop(restorelines.KEY, None)
    return morenumbers.without_auto(wo)


def input_of(R, rec, pdf=None):
    """The file the pipeline worked on: _intake/intake.pdf when intake made one, else the original (pdf). Its sha256 must be
    the one the work order was written for."""
    want = ((rec.get('workorder') or {}).get('source') or {}).get('sha256')
    intake = rec.get('intake') or {}
    if (intake.get('result') or {}).get('pdf'):
        p = os.path.join(R, '_intake', 'intake.pdf')
        if not os.path.isfile(p):
            raise Refused(f'{p} is missing: the intake result this run worked on')
    else:
        if not pdf:
            raise Refused(
                'this book had no intake result: give --pdf <the original PDF> (its sha256 is checked against the record)'
            )
        p = os.path.abspath(pdf)
        if not os.path.isfile(p):
            raise Refused(f'no such PDF: {p}')
    got = sha_file(p)
    if want and got != want:
        raise Refused(f'{p} is not the file this run worked on (sha256 {got[:16]}, the work order names {want[:16]})')
    return p, got


def basis(R):
    return load(P(R)['basis'])


def new_basis(R, inp, inp_sha, digest_path, ai, made_by):
    d = sha_file(digest_path)
    return {
        'schema': 'reviews/1',
        'run_id': uuid.uuid4().hex[:12],
        'made': now(),
        'made_by': made_by,
        'input': {'path': inp, 'sha256': inp_sha},
        'digest_sha256': d[:16],
        'digest_file_sha256': d,
        'workorder_ai_sha256': sha_obj(ai) if ai is not None else None,
        'decided_by': (ai or {}).get('decided_by'),
    }


def audit_env():
    """audit.py's environment: veraPDF (its failed rules are part of the digest) and Java."""
    env = dict(os.environ)
    java = '/opt/homebrew/opt/openjdk@21/bin'
    if os.path.isdir(java) and java not in env.get('PATH', ''):
        env['PATH'] = java + os.pathsep + env.get('PATH', '')
    return env


def reaudit(inp, out):
    # AUDIT_AGAIN: the run exists already, so a protected original doesn't stop it (lib/support.py)
    r = subprocess.run(
        [sys.executable, os.path.join(HERE, 'audit.py'), inp, out],
        cwd=HERE,
        env=dict(audit_env(), AUDIT_AGAIN='1'),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if r.returncode != 0 or not os.path.exists(os.path.join(out, 'digest.json')):
        raise Refused(f'the re-audit failed (exit {r.returncode}): ' + (r.stdout or '').strip()[-400:])


def cut_like(out, rows):
    """rows: how many the AI's request had no room for (lib/digestfit.py). The new audit's digest is cut the same way, so the two can be compared."""
    if rows:
        digestfit.save(out, digestfit.split(digestfit.load(out, restore=False), rows)[0])


def cut_of(p):
    return (load(os.path.join(p['audit'], 'digest.json')) or {}).get('cut_to_fit')


def top_up(R, pdf=None, say=say_):
    """A run pinned before --pin kept fulltext.json: add it, only when today's audit reproduces the kept digest byte for
    byte. A kept fulltext.json from before #82 has no table_layout (each table's cells, which the review page's check
    needs): that one key is added, and nothing else in the file changes. Writes only reviews/_audit/fulltext.json.
    Returns what happened, as a sentence."""
    p = P(R)
    b = basis(R)
    ft = os.path.join(p['audit'], 'fulltext.json')
    kept = load(ft) if os.path.exists(ft) else None
    if kept is not None and (not isinstance(kept, dict) or 'table_layout' in kept):
        return 'already pinned'
    inp = (b.get('input') or {}).get('path')
    if pdf or not inp or not os.path.isfile(inp) or sha_file(inp) != (b.get('input') or {}).get('sha256'):
        inp = input_of(R, load(os.path.join(R, 'record.json')) or {}, pdf)[0]
    tmp = tempfile.mkdtemp(prefix='pin-')
    what = 'fulltext.json' if kept is None else 'the table layout'
    try:
        say(
            f'  already pinned, without {what}: re-auditing {os.path.relpath(inp, R) if inp.startswith(R) else inp} (no model)…'
        )
        reaudit(inp, tmp)
        cut_like(tmp, cut_of(p))
        if sha_file(os.path.join(tmp, 'digest.json')) != sha_file(os.path.join(p['audit'], 'digest.json')):
            return f"already pinned; {what} not kept: today's audit does not reproduce the kept digest"
        if not os.path.exists(os.path.join(tmp, 'fulltext.json')):
            return 'already pinned; the audit wrote no fulltext.json'
        if kept is None:
            shutil.copy2(os.path.join(tmp, 'fulltext.json'), ft)
            return 'already pinned; fulltext.json added'
        layout = (load(os.path.join(tmp, 'fulltext.json')) or {}).get('table_layout')
        if layout is None:
            return 'already pinned; the audit wrote no table layout'
        save(ft, {**kept, 'table_layout': layout})
        return 'already pinned; the table layout added to fulltext.json'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def pin(R, pdf=None, say=say_):
    """Re-audit a finished run's input, check the digest's fingerprint against the record, and keep the digest, fulltext.json
    (the whole texts review.md quotes) and the OCR word sheets with a basis record. Writes only reviews/basis.json and
    reviews/_audit/{digest.json, fulltext.json, ocr_words/}; never touches record.json, review.md, review.html or the PDF.
    A run already pinned without fulltext.json gets it added (top_up). Returns what happened; raises Refused."""
    not_cleared(R)
    R = os.path.abspath(R)
    p = P(R)
    if os.path.exists(p['basis']) and os.path.exists(os.path.join(p['audit'], 'digest.json')):
        return top_up(R, pdf, say)
    old = basis(R)  # a basis with no digest (a KEEP=1 review run): keep its run id
    rec = load(os.path.join(R, 'record.json'))
    if rec is None:
        raise Refused(f'{R} is not a finished run (no record.json)')
    want = (rec.get('run') or {}).get('digest_sha256')
    if not want:
        raise Refused(
            'the record has no digest fingerprint (run.digest_sha256): the audit the AI decided on cannot be checked'
        )
    ai = ai_order(rec)
    if ai is None:
        raise Refused("the record keeps no copy of the AI's work order (reviewed with changes, no workorder_ai)")
    inp, inp_sha = input_of(R, rec, pdf)
    tmp = tempfile.mkdtemp(prefix='pin-')
    try:
        say(f'  re-auditing {os.path.relpath(inp, R) if inp.startswith(R) else inp} (no model)…')
        reaudit(inp, tmp)
        cut_like(tmp, (rec.get('run') or {}).get('rows_left_out'))
        got = sha_file(os.path.join(tmp, 'digest.json'))[:16]
        if got != want:
            raise Refused(
                f'the audit changed since the AI decided: digest {got}, the record says {want} (audit code, veraPDF or '
                f'Python); nothing was kept, so {FALLBACK}'
            )
        os.makedirs(p['audit'], exist_ok=True)
        shutil.copy2(os.path.join(tmp, 'digest.json'), os.path.join(p['audit'], 'digest.json'))
        if os.path.exists(os.path.join(tmp, 'fulltext.json')):
            shutil.copy2(os.path.join(tmp, 'fulltext.json'), os.path.join(p['audit'], 'fulltext.json'))
        if os.path.isdir(os.path.join(tmp, 'ocr_words')):
            shutil.copytree(os.path.join(tmp, 'ocr_words'), os.path.join(p['audit'], 'ocr_words'))
        b = new_basis(R, inp, inp_sha, os.path.join(p['audit'], 'digest.json'), ai, 'pin')
        if old and old.get('run_id'):
            b['run_id'] = old['run_id']
        save(p['basis'], b)
        return 'pinned'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def replay_to(R, D):
    """The fallback for a run that can no longer be reviewed: what a new run of the same book needs to reuse this run's
    intake result and saved reply (no API call), as batch_api.sh FROM= does. Writes D/_intake/ (intake.json, intake.pdf),
    and beside D the reply (<D>.reply.txt) and its meta (model, temperature, the OCR-word list it was written for).
    Without the intake copy, run_api.sh would redo OCR and auto-tagging and the reply's ids could name other elements.
    The new run is on today's code: it is not a review of R's result. Returns (reply path, the command to run)."""
    not_cleared(R)
    R, D = os.path.abspath(R), os.path.abspath(D)
    rec = load(os.path.join(R, 'record.json'))
    if not rec or not rec.get('raw_reply'):
        raise Refused(f'{R} has no record.json with a saved reply (raw_reply)')
    if os.path.exists(D) and [f for f in os.listdir(D) if f != 'source']:
        raise Refused(f'{D} is not empty: give a new run folder')  # source/: its own PDF (R17)
    reply = D.rstrip(os.sep) + '.reply.txt'
    if os.path.exists(reply):
        raise Refused(f'{reply} exists already')
    from lib import replay

    os.makedirs(D, exist_ok=True)
    try:
        replay.export(rec, reply)
        replay.copy_intake(os.path.join(R, '_intake'), os.path.join(D, '_intake'))
    except OSError as exc:
        raise Refused(plainerrors.failed("The saved reply couldn't be copied into the new run", exc)) from exc
    except (ValueError, TypeError, KeyError) as exc:
        raise Refused(str(exc)) from exc
    import shlex

    doc = rec.get('document') or {}
    cmd = (
        f'REPLAY_REQUIRED=1 INTAKE_REUSE=1 REPLY={shlex.quote(reply)} REVIEW=1 RUN_DIR={shlex.quote(D)} bash run_api.sh <the original PDF: {doc.get("file")}, '
        f'sha256 {str(doc.get("sha256"))[:16]}…> <name> {os.path.basename(D)}'
    )
    return reply, cmd


def offer_crops(offer: dict) -> list[str]:
    """The pictures that an offer shows: its own, and those of its `parts` when a table goes on over several pages."""
    parts = [x for x in offer.get('parts') or [] if isinstance(x, dict)]
    return list(dict.fromkeys(x['crop'] for x in (offer, *parts) if isinstance(x.get('crop'), str)))


def offered_pictures(audit: str) -> set[str]:
    """The files under an audit folder that its offers show: tables on scans and pages that a person may treat as text (#227)."""
    kept = [load(os.path.join(audit, name)) or {} for name in (tablereview.FILE, textpages.FILE)]
    return {crop for d in kept for offer in d.get('offers') or [] for crop in offer_crops(offer)}


def keep_audit(R, A, ai, inp=None, made_by='report'):
    """report.py's tidy: keep the digest, fulltext.json and the OCR word sheets in reviews/_audit (not the crops), and write
    the basis when there is none yet. inp: the pipeline input's path (run_api.sh passes it; else _intake/intake.pdf)."""
    p = P(R)
    os.makedirs(p['audit'], exist_ok=True)
    for n in ('digest.json', 'fulltext.json', 'dryrun.json', headgroups.FILE):
        if os.path.exists(os.path.join(A, n)):
            shutil.copy2(os.path.join(A, n), os.path.join(p['audit'], n))
    if os.path.isdir(os.path.join(A, 'ocr_words')):
        shutil.rmtree(os.path.join(p['audit'], 'ocr_words'), ignore_errors=True)
        shutil.copytree(os.path.join(A, 'ocr_words'), os.path.join(p['audit'], 'ocr_words'))
    for n in (
        tablereview.FILE,
        textpages.FILE,
    ):  # #227: what a person may approve, each with the very picture its approval covers (never redrawn: its hash is part of it)
        d = load(os.path.join(A, n))
        if d is None:
            continue
        shutil.copy2(os.path.join(A, n), os.path.join(p['audit'], n))
        for o in d.get('offers') or []:
            for crop in offer_crops(o):
                f = os.path.join(A, crop)
                if os.path.isfile(f):
                    os.makedirs(os.path.dirname(os.path.join(p['audit'], crop)), exist_ok=True)
                    shutil.copy2(f, os.path.join(p['audit'], crop))
    b = basis(R)
    if b is None:
        digest = load(os.path.join(A, 'digest.json')) or {}
        inp = os.path.abspath(inp) if inp else os.path.join(R, '_intake', 'intake.pdf')
        if not os.path.isfile(inp) or sha_file(inp) != (digest.get('source') or {}).get('sha256'):
            inp = None  # path not known: --pdf when reopened
        b = new_basis(
            R, inp, (digest.get('source') or {}).get('sha256'), os.path.join(p['audit'], 'digest.json'), ai, made_by
        )
        save(p['basis'], b)
    return b


def first_basis(R, inp):
    """The first review (REVIEW=1, then --serve): the basis is written when run_api.sh stops for review, so the page's
    browser draft has the run id from the start. The audit is still in R/_audit; report.py moves it later."""
    b = basis(R)
    if b:
        return b
    ai = load(os.path.join(R, 'workorder.ai.json'))
    b = new_basis(R, os.path.abspath(inp), sha_file(inp), os.path.join(R, '_audit', 'digest.json'), ai, 'review')
    save(P(R)['basis'], b)
    return b


def order_reviewed(R, b, ai):
    """The basis with the AI order the first review was done on: "Ask the AI again" changes it after the first stop wrote the basis (#227)."""
    b = {**b, 'workorder_ai_sha256': sha_obj(ai), 'decided_by': ai.get('decided_by')}
    save(P(R)['basis'], b)
    return b


def own_source(R):
    """The run's own copy of its original PDF (R17, #45: <run>/source/<file>.pdf, moved or copied there by the app), or None."""
    d = os.path.join(R, 'source')
    try:
        fs = sorted(f for f in os.listdir(d) if f.lower().endswith('.pdf') and not f.startswith('.'))
    except OSError:
        return None
    return os.path.join(d, fs[0]) if fs else None


def check_basis(R, rec, pdf=None):
    """Every reopen and re-apply: the input, the kept digest and the AI order must be the ones the run was made with.
    Returns (basis, input path, the AI order). Raises Refused, naming what differs."""
    p = P(R)
    b = basis(R)
    if b is None:
        raise Refused('no reviews/basis.json')
    dg = os.path.join(p['audit'], 'digest.json')
    if not os.path.exists(dg):
        raise Refused('reviews/_audit/digest.json is missing')
    if sha_file(dg)[:16] != b['digest_sha256'] or (
        (rec.get('run') or {}).get('digest_sha256') not in (None, b['digest_sha256'])
    ):
        raise Refused(
            f'the kept digest is not the one the AI decided on ({sha_file(dg)[:16]}; basis {b["digest_sha256"]}, '
            f'record {(rec.get("run") or {}).get("digest_sha256")}): {FALLBACK}'
        )
    want = {(b.get('input') or {}).get('sha256'), ((rec.get('workorder') or {}).get('source') or {}).get('sha256')} - {
        None
    }
    own = os.path.join(R, '_intake', 'intake.pdf')  # the run's own intake result first: a run folder can be moved
    src = own_source(R)  # then its own original (R17): it moves with the folder too
    inp = (
        os.path.abspath(pdf)
        if pdf
        else own
        if os.path.isfile(own) and sha_file(own) in want
        else src
        if src and sha_file(src) in want
        else (b.get('input') or {}).get('path')
    )
    if not inp or not os.path.isfile(inp):
        raise Refused(
            'the input PDF is not where the basis says'
            + (f' ({inp})' if inp else '')
            + ': give --pdf <the original PDF>'
        )
    got = sha_file(inp)
    if got not in want:
        raise Refused(f'{inp} is not the file this run worked on (sha256 {got[:16]})')
    if b.get('input', {}).get('path') != inp or not b.get('input', {}).get('sha256'):
        b['input'] = {'path': inp, 'sha256': got}
        save(p['basis'], b)
    ai = load(p['ai']) if os.path.exists(p['ai']) else ai_order(rec)
    if ai is None:
        raise Refused("the AI's work order cannot be recovered from the record")
    if b.get('workorder_ai_sha256') and sha_obj(ai) != b['workorder_ai_sha256']:
        ss = sessions(R)
        s = (
            ss[0] if len(ss) == 1 else {}
        )  # #227: a first review finished before order_reviewed() was there; the record's own copy vouches for the order
        if (
            rec.get('workorder_ai') != ai
            or s.get('id') != '001'
            or s.get('status') != 'applied'
            or (s.get('basis') or {}).get('workorder_ai_sha256') not in (b['workorder_ai_sha256'], sha_obj(ai))
        ):
            raise Refused("the AI's work order is not the one the basis recorded: nothing was changed")
        s['basis']['workorder_ai_sha256'] = sha_obj(ai)
        save_session(R, s)
        b = order_reviewed(R, b, ai)
    if not os.path.exists(p['ai']):
        save(p['ai'], ai)
    return b, inp, ai


# ------------------------------------------------------------------ sessions
# the fields of a session's record whose shape every reader relies on; each may be absent (older records) or null, never another type
SHAPES = {
    'from': str,
    'status': str,
    'version': dict,
    'decisions': dict,
    'start': dict,
    'since_start': list,
    'additions': list,
    'start_additions': list,
    'not_carried': list,
    'ocr_corrections': list,
    'review': dict,
    'basis': dict,
    leftasis.KEY: dict,
    autoclear.OUT: dict,
    c2groups.PRESSES: list,
    restorelines.KEY: list,
}
ENTRIES = ('decisions', 'start', 'since_start')  # and their entries: a choice is an object
STATUSES = (
    'open',
    'finished',
    'applied',
    'abandoned',
)  # every record has one (73a: a record reduced to its id is no record of a review)
SID = re.compile(r'[0-9]{3}', re.ASCII)  # a session's number: three ASCII digits; 999 is the last (next_id)


def _shaped(x):
    """Whether a record's known fields have their types (60b section 2: a string for `version` failed a Finish after it had written files) and its
    status is one a session has. Checked on 2026-12-20 against the 14 real session records in one sample book's runs (75b section 4) and the shapes
    the code writes; older real records beyond those weren't read."""
    if x.get('status') not in STATUSES:
        return False
    for k, t in SHAPES.items():
        if x.get(k) is not None and not isinstance(x[k], t):
            return False
    for k in ENTRIES:
        v = x.get(k)
        if v and not all(isinstance(e, dict) for e in (v.values() if isinstance(v, dict) else v)):
            return False
    return True


def _read(p, sid):
    """A session's record, or None when its file can't be read as one (cut off, not JSON, another id, a known field of another type, …)."""
    try:
        x = load(p)
    except (OSError, ValueError):
        return None
    return x if isinstance(x, dict) and str(x.get('id')) == sid and _shaped(x) else None


def read_all(R):
    """(the sessions whose records can be read, oldest first, [the ids of those that can't]). Never raises: for the pages that show them."""
    d = P(R)['sessions']
    if not os.path.isdir(d):
        return [], []
    good, bad = [], []
    for n in sorted(os.listdir(d)):
        if not (n.endswith('.json') and SID.fullmatch(n[:-5])):
            continue
        x = _read(os.path.join(d, n), n[:3])
        (good.append(x) if x else bad.append(n[:3]))
    return good, bad


def sessions(R):
    """Every session, oldest first. Raises Damaged when one can't be read: what is done with the list would otherwise pass over it."""
    good, bad = read_all(R)
    if bad:
        raise Damaged(bad)
    return good


def session(R, sid):
    """Session sid's record; None without one. Raises Damaged when its file can't be read."""
    p = os.path.join(P(R)['sessions'], f'{sid}.json')
    if not os.path.exists(p):
        return None
    x = _read(p, str(sid))
    if x is None:
        raise Damaged([str(sid)])
    return x


def save_session(R, s):
    p = os.path.join(P(R)['sessions'], f'{s["id"]}.json')
    if os.path.exists(p) and _read(p, str(s['id'])) is None:
        raise Damaged([str(s['id'])])  # a damaged record is kept as it is
    save(p, s)


def next_id(R):
    """The next session's number, after every number anything still names: the records (one that can't be read keeps its number), their reviewed
    orders, the kept versions and the current record's list of sessions. A session whose record was lost is never given its number again. Refused
    after 999 (73a): the readers know three digits only, so a 1000th session would be a number nothing reads, and the next would reuse it."""
    p = P(R)
    ns = [0]
    for d, pat in ((p['sessions'], r'([0-9]{3,})(\.workorder)?\.json'), (p['versions'], r'([0-9]{3,})')):
        if os.path.isdir(d):
            ns += [int(m.group(1)) for m in map(lambda n: re.fullmatch(pat, n, re.ASCII), os.listdir(d)) if m]
    try:
        rv = (load(os.path.join(R, 'record.json')) or {}).get('review') or {}
    except (OSError, ValueError):
        rv = {}
    if isinstance(rv, dict):
        ns += [
            int(x)
            for x in [
                rv.get('session'),
                (rv.get('pending') or {}).get('session') if isinstance(rv.get('pending'), dict) else None,
            ]
            + [w.get('id') for w in rv.get('sessions') or [] if isinstance(w, dict)]
            if isinstance(x, str) and re.fullmatch(r'[0-9]{3,}', x, re.ASCII)
        ]
    if max(ns) >= 999:
        raise Refused(FULL)
    return f'{max(ns) + 1:03d}'


FULL = (
    "This book has 999 review sessions, the most one book can keep, so a new one can't be started. Nothing was changed. "
    + REPORT
)
LOST = (
    "The records of this book's earlier review sessions are missing, so a new review can't start: it would have no history to rest on. "
    'Nothing was changed. The records can only be restored from a backup, outside the app. ' + REPORT
)


def never_had_sessions(R, rec):
    """Whether nothing shows that this run ever had a review session (64b section 4a): no session record, reviewed order or kept version, no
    session named in its record (current, listed or pending). Only then is a run without session records one reviewed before sessions were kept
    (its recorded review becomes Session 1) or never reviewed. An empty folder alone proves nothing: records can be lost. One test for the
    review step and the run page."""
    p = P(R)
    rv = (rec or {}).get('review') or {}
    if not isinstance(rv, dict) or rv.get('session') or rv.get('sessions') or rv.get('pending'):
        return False
    for d in (p['sessions'], p['versions']):
        if os.path.isdir(d) and any(not n.startswith('.') for n in os.listdir(d)):
            return False
    return True


def readable_all(R):
    """Refused (Damaged) when any session's record can't be read: called first by every command that changes a review, before anything is written."""
    bad = read_all(R)[1]
    if bad:
        raise Damaged(bad)


def current_id(rec):
    """Which session produced a record: review.session; a run reviewed before sessions were kept: 001; else 'ai'."""
    rv = rec.get('review') or {}
    if rv.get('session'):
        return rv['session']
    return '001' if rv.get('workorder') else 'ai'


def newer(R, rec=None):
    """The sessions newer than the current result (record.json's session, current_id(): a run reviewed before sessions
    were kept is 001, an unreviewed one 'ai', 0): {'finished': the newest finished one, when no applied session is newer
    (what Apply applies, also a failed apply), 'open': the newest open one}, each a session or None. A finished session
    older than the current result, or replaced by a later applied one, is never in it. The one rule for the app's Apply
    offer, the manual checks' refusal and the status's "Newer version" line. A newer session whose record can't be read could be either, so then
    neither is named and 'damaged' is ({'id': the first such}): nothing older is offered in its place, and nothing ships. Never raises for one."""
    if rec is None:
        rec = load(os.path.join(R, 'record.json')) or {}
    cur = sid_n(current_id(rec))
    good, bad = read_all(R)
    bad = [i for i in bad if sid_n(i) > cur]
    if bad:
        return {'finished': None, 'open': None, 'damaged': {'id': bad[0]}}
    ss = [x for x in good if sid_n(x.get('id')) > cur]
    done = [x for x in ss if x.get('status') in ('finished', 'applied')]
    op = [x for x in ss if x.get('status') == 'open']
    return {
        'finished': done[-1] if done and done[-1].get('status') == 'finished' else None,
        'open': op[-1] if op else None,
    }


def reviewers(R, sids, what='reviewer'):
    """{session id: its reviewer} of these sessions, '' for one that can't be read or has no name. what='finished': its date instead."""
    out = {}
    for i in {str(x) for x in sids if x}:
        try:
            v = (session(R, i) or {}).get(what)
        except Damaged:
            v = None
        out[i] = v.strip() if isinstance(v, str) else ''
    return out


def pressed_in(d):
    """The session in which a choice was made (#227): `by_in`, or the one that set it, as a note added later moves only `set_in`."""
    return str((d or {}).get('by_in') or (d or {}).get('set_in') or '')


def pressed_ids(decisions):
    """The sessions the choices were set in or made in, for reviewers()."""
    return {
        x for d in (decisions or {}).values() if isinstance(d, dict) for x in (d.get('set_in'), d.get('by_in')) if x
    }


def add_names(R, data):
    """#227: who made the choices a reopened review carries on, and when, in the page's session block, read anew whenever the page is served."""
    s = data.get('session')
    if not s:
        return
    ids = set((s.get('set_in') or {}).values()) | pressed_ids(s.get('start'))
    s['set_by'], s['set_on'] = reviewers(R, ids), reviewers(R, ids, 'finished')
    s['quote_unseen'] = core.quotes_unseen(data.get('items') or [], s)
    add_notices(R, data)


def result_version(R: str, rec: dict) -> tuple[str, str | None]:
    """The current result's name, and the sha256 that the session it came from recorded for its PDF (None: none was)."""
    sid = current_id(rec)
    return label(sid), ((session(R, sid) or {}).get('version') or {}).get('pdf_sha256')


def add_notices(R: str, data: dict) -> None:
    """What a reopened review says about the finished PDF (notices.py), read anew: the file can be replaced after the review was opened."""
    s = data.get('session')
    if isinstance(s, dict):
        s.update(notices.now(R, lambda rec: result_version(R, rec)) if s.get('reopened') else notices.none())


def read_anew(folder: str, R: str, data: dict) -> None:
    """What can have changed since the review was opened, put into the page's data each time the page is served. folder: the review's own."""
    core.hand_edit_ai(folder, data)
    add_notices(R, data)


def decision_list(items, decisions, by=None, now=None, auto=()):
    """record.json review.decisions: one row per item, for review.html's per-decision status. by: {session id: its reviewer}, for the
    name of the person who kept the AI's own text (#227, `kept_by`), with the session it was kept in when that isn't this one (now, `kept_in`).
    auto: the cards applied automatically (review.json `local_auto`)."""
    out = []
    auto = {x['id'] for x in auto}
    for it in items:
        d = decisions.get(it['id']) or {}
        if (it.get('context') or {}).get('suggest') and not d.get('status'):
            continue  # #227 (291): a suggestion nobody decided
        st = core._status(it, d, auto)
        lab = it['label'] if isinstance(it['label'], str) else json.dumps(it['label'], ensure_ascii=False)
        if it.get('key') in ('artifacts', 'adopt_orphans'):
            lab = topics.staff_label(lab) or lab  # a review opened before its cards had the rule's name in plain words
        own = it.get('key') == 'alt' and d.get('kept') is True and d.get('value') == it.get('ai')
        sid = pressed_in(d)
        kept = (
            {
                **({'kept_by': n} if (n := core.press_name(d) or (by or {}).get(sid)) else {}),
                **({'kept_in': sid} if sid and sid != str(now or sid) else {}),
            }
            if own
            else {}
        )
        if core.is_carried(it, d):
            kept = {
                'approved_before': {k: v for k, v in core.approved_before(it).items() if k != 'title'}
            }  # the name of the person who approved it, never this review's
        out.append(
            {
                'id': it['id'],
                'kind': it['kind'],
                'label': lab[:90] + ('…' if len(lab) > 90 else ''),
                'page': it['page'],
                'page_label': it.get('page_label'),
                'status': st,
                **kept,
                **({'set_in': d['set_in']} if d.get('set_in') else {}),
                **({'inferred': True} if d.get('inferred') else {}),
                **({'note': d['note']} if d.get('note') else {}),
            }
        )
    return out


def note_rows(rv, decisions=None, items=None):
    """review.md's "Reviewer notes": [(label, id, note)], each note named by its card's label (from the session's
    decision list, else from review_items.json); an addition by its kind and target; else None (the id alone)."""
    labels = {it['id']: it['label'] for it in items or [] if isinstance(it.get('label'), str)}
    labels.update({d['id']: d['label'] for d in decisions or [] if d.get('label')})
    out = []
    for k, t in ((rv or {}).get('notes') or {}).items():
        lab = labels.get(k)
        if lab is None and k.startswith('add:'):
            kind, _, target = k[4:].partition(':')
            lab = f'Your addition: {core.ADD_KINDS.get(kind, kind).lower()}, {target}'
        out.append((lab, k, t))
    return out


def name_notes(draft, sid):
    """{name, notes} from a page draft (review_decisions.json), as a session record keeps them: only what is set. A draft
    with text over the limits (written by hand) keeps nothing rather than failing the finish."""
    try:
        name, notes = core.session_fields(draft or {}, sid)
    except ValueError:
        return {}
    return {**({'name': name} if name else {}), **({'notes': notes} if notes else {})}


def summary_row(s):
    """One line of the session table (record.json review.sessions)."""
    rv = s.get('review') or {}
    return {
        'id': s['id'],
        'name': s.get('name'),
        'notes': s.get('notes'),
        'from': s.get('from'),
        'status': s.get('status'),
        'reviewer': s.get('reviewer') or rv.get('reviewer'),
        'date': rv.get('date'),
        'started': s.get('started'),
        'finished': s.get('finished'),
        'applied': s.get('applied'),
        'method': s.get('method') or rv.get('method'),
        'summary_only': bool(s.get('summary_only')),
        'inferred': bool(s.get('inferred')),
        'counts': rv.get('counts'),
        'changes': len(rv.get('changes') or []),
        'since_start': len(s.get('since_start') or []),
        'carried': s.get('carried'),
        'not_carried': len(s.get('not_carried') or []),
        'version': (s.get('version') or {}).get('id'),
    }


def summary_text(s):
    """'Session 1 (summary only): 159 approved, 8 seen, no changes; per-decision choices weren't recorded before …'"""
    from lib import glance

    rv = s.get('review') or {}
    c = rv.get('counts') or {}
    parts = [t for t in [glance.counts_text(c)] if t] + [
        (lambda n: f'{n} change{"s" if n != 1 else ""} from the AI')(len(rv['changes']))
        if rv.get('changes')
        else 'no changes'
    ]
    return (
        f'Session {int(s["id"])} (summary only): '
        + ', '.join(parts)
        + f'; per-decision choices were not recorded before {SINCE}'
        + ('' if not s.get('inferred') else ' (rebuilt from the recorded changes and counts, marked inferred)')
    )


# ------------------------------------------------------------------ a review made before sessions were kept
def _walk(wo, loc):
    x = wo
    for k in loc:
        if isinstance(x, list):
            x = x[k] if isinstance(k, int) and k < len(x) else None
        elif isinstance(x, dict):
            x = x.get(k)
        else:
            return None
    return x


MISSING = object()


def _find_final(ai, final, loc):
    """The final order's entry for the AI's entry at loc (list entries are matched by identity, as core.diff does)."""
    parent_ai, parent_f = _walk(ai, loc[:-1]), _walk(final, loc[:-1])
    if isinstance(parent_ai, list):
        entry = parent_ai[loc[-1]]
        if not isinstance(parent_f, list):
            return MISSING
        i = core._ident(entry)
        ia, ib = [core._ident(x) for x in parent_ai], [core._ident(x) for x in parent_f]
        if ia.count(i) == 1 and ib.count(i) <= 1:
            return parent_f[ib.index(i)] if i in ib else MISSING
        return entry if entry in parent_f else MISSING  # no usable identity: a whole-item match only
    if isinstance(parent_ai, dict):
        if not isinstance(parent_f, dict) or loc[-1] not in parent_f:
            return MISSING
        return parent_f[loc[-1]]
    return MISSING


ADD_FROM = {
    'retype': ('obj', 'type'),
    'alt': ('obj', 'alt'),
    'page_figures': ('page', 'alt'),
    'ocr_words': ('id', 'reads'),
}


def from_summary(ai, final, rv, digest):
    """A review made before sessions were kept: rebuild per-card choices from the final order, then keep them only if the
    rebuilt order gives exactly the recorded changes and counts. Returns (decisions, additions) or None (summary only)."""
    c = rv.get('counts')
    if rv.get('method') != 'page' or not c or c.get('accepted_unreviewed') or c.get(autoclear.COUNT):
        return None  # what nobody decided one by one is never made a person's choice
    items = core.build_items(ai, digest)
    adds = core.addable(ai, digest)
    final = copy.deepcopy(final)
    final.pop('reviewed_by', None)
    decisions = {}
    for it in items:
        if (it.get('context') or {}).get('suggest'):
            continue  # #227 (291): newer than such a review
        if it['key'] in core.SEEN_ONLY:
            decisions[it['id']] = {'status': 'seen'}
            continue
        f = _find_final(ai, final, it['loc'])
        e = _walk(ai, it['loc'])
        if f is MISSING:
            decisions[it['id']] = {'status': 'rejected'}
            continue
        if norm(f) == norm(e):
            decisions[it['id']] = {'status': 'approved'}
            continue
        if not it['edit']:
            return None
        if it['edit'] == 'table':
            v = core.table_value(f)
        elif it['field']:
            v = (f or {}).get(it['field']) if isinstance(f, dict) else None
        else:
            v = f
        decisions[it['id']] = {'status': 'changed', 'value': v}
    additions = []
    for k, (tk, vk) in ADD_FROM.items():
        mine = {core._ident(x) for x in ai.get(k) or []}
        for x in final.get(k) or []:
            if isinstance(x, dict) and core._ident(x) not in mine:
                additions.append({'kind': k, 'target': x.get(tk), 'value': x.get(vk)})
    mine = {core._ident(x) for x in ai.get('tables') or []}
    additions += [
        {'kind': 'tables', 'target': x.get('obj'), 'value': core.table_value(x)}
        for x in final.get('tables') or []
        if isinstance(x, dict) and core._ident(x) not in mine
    ]
    for k in ('rolemap', 'document'):
        additions += [
            {'kind': k, 'target': t, 'value': v} for t, v in (final.get(k) or {}).items() if t not in (ai.get(k) or {})
        ]
    for n in rv.get('notes') or {}:
        if n in decisions:
            decisions[n]['note'] = rv['notes'][n]
    for a in additions:
        n = (rv.get('notes') or {}).get(f'add:{a["kind"]}:{a["target"]}')
        if n:
            a['note'] = n
    # the proof: the same changes and counts as recorded
    wo = core.apply_decisions(ai, items, decisions)
    if core.add_entries(wo, additions, adds, rv.get('reviewer') or ''):
        return None
    from lib import workorder_check

    workorder_check.check(
        wo,
        digest,
        set(),
        {w['id'] for key in ('ocr_words', 'ocr_places') for w in digest.get(key) or []},
        as_typed=True,
    )
    kept = [
        c for c in rv.get('changes') or [] if not str(c.get('where') or '').startswith('language_parts')
    ]  # recorded before review 12's M2
    if norm(core.diff(ai, wo)) != norm(kept):
        return None
    st = [
        core._status(it, decisions.get(it['id'])) for it in items if it.get('kind') != core.LANG_KIND
    ]  # as finish(): cards only (review 08, M2)
    counts = {s: st.count(s) for s in ('approved', 'changed', 'rejected', 'seen', 'accepted_unreviewed')}
    if additions:
        counts['added'] = len(additions)
    if counts != c:
        return None
    return decisions, additions


def adopt_summary(R, rec, ai, digest):
    """Session 001 for a run reviewed before sessions were kept: its recorded review, with per-card choices when they can
    be rebuilt exactly (marked inferred), else the summary only."""
    rv = (rec.get('review') or {}).get('workorder')
    s = {
        'id': '001',
        'from': 'summary',
        'summary_only': True,
        'status': 'applied',
        'started': None,
        'finished': rv.get('recorded'),
        'applied': rec.get('written'),
        'reviewer': rv.get('reviewer'),
        'method': rv.get('method'),
        'review': rv,
        'version': {'id': '001', 'pdf_sha256': None},
        'decisions': {},
        'additions': [],
    }
    got = from_summary(ai, rec.get('workorder') or {}, rv, digest)
    if got:
        items = core.build_items(ai, digest)
        by = {it['id']: it for it in items}
        s['inferred'] = True
        s['decisions'] = {k: {**d, 'ai': by[k]['ai'], 'set_in': '001', 'inferred': True} for k, d in got[0].items()}
        s['additions'] = got[1]
    save_session(R, s)
    return s


# ------------------------------------------------------------------ opening a session
def carry(items, src):
    """The choices of an earlier session that land on today's items: same id, same AI value. Returns (carried, not carried)."""
    by = {it['id']: it for it in items}
    carried, missed = {}, []
    for k, d in (src or {}).items():
        it = by.get(k)
        if it is None:
            missed.append({'id': k, 'why': 'no such decision in this review'})
            continue
        if norm(it['ai']) != norm(d.get('ai')):
            missed.append({'id': k, 'why': 'the AI value is not the one this choice was made for'})
            continue
        carried[k] = d
    return carried, missed


def ticked_before(items, start, order):
    """#227 (291r): {card id: places} of the choices of a session finished before the ticked places were kept with a choice: its reviewed order still
    has them (`picked`; none ticked: decided 'untagged'). Without them the next session would tag every place."""
    forms = ((order or {}).get('language_parts') or {}).get('forms') or []
    by = {f.get('key') or f.get('form'): f for f in forms if isinstance(f, dict)}
    out = {}
    for it in items:
        d = start.get(it['id'])
        f = by.get((it.get('context') or {}).get('form_key')) if it.get('kind') == core.LANG_KIND else None
        if (
            not d
            or not f
            or 'places' in d
            or d.get('status') not in ('approved', 'changed')
            or f.get('rule') == 'dictionary'
        ):
            continue
        if isinstance(f.get('picked'), list):
            out[it['id']] = list(f['picked'])
        elif (it.get('ai') or d['status'] == 'changed') and f.get('decided') == 'untagged':
            out[it['id']] = []
    return out


KEPT = (
    'status',
    'value',
    'places',
    'note',
    'bulk',
    'press',
    'kept',
    'stay',
    'by',
    'by_in',
    core.CARRIED,
)  # #227 (291): `places`, the ones a person ticked for a word form
# (dropped, the next session tagged every place again); review 33 F3: a group approval's button (`bulk`, #124) is kept with its choice; #227: `kept`, "Keep this text
# as my choice"; `stay`: the figures left where they are read; `by` and `by_in`: who made the choice on such a card, in which session (a note never changes them)
NAMED = (
    lambda it: it.get('key') == 'alt' or it.get('id') == 'reading_order:figures'
)  # the cards whose choice names the person (page.html pressed)


def signed(d, same, st, names, sid, reviewer):
    """#227: a finished session's choice on a NAMED card with the name of who made it (`by`) and that session (`by_in`): as before while it is still
    the earlier session's choice (same: st, a note added since or not), '' when that session's record can't be read; else the name at the press."""
    if same:
        return {**d, 'by': core.press_name(st) or names.get(pressed_in(st)) or '', 'by_in': pressed_in(st)}
    return {**d, 'by': core.press_name(d) or str(reviewer or '').strip(), 'by_in': sid}


def page_decisions(ds):
    """The page's own format: {status, value?, places?, note?, bulk?, kept?, stay?, by?, by_in?} (set_in, ai and inferred stay in the session record)."""
    return {k: {x: d[x] for x in KEPT if x in d} for k, d in ds.items()}


def preloaded(start):
    """A reopened session's preloaded choices as the page holds them, for its "Set in a Previous Session" view (#58): the
    page lists a card while its choice is still this one (finish_session's test: the same status, value and note)."""
    return page_decisions({k: d for k, d in (start or {}).items() if d.get('set_in')})


def ocr_info(R, rec):
    """The OCR verdict for the page's banner: the current one (one per run, the latest wins) and each session's snapshot."""
    from . import editedocr

    intake = editedocr.intake_of(R, rec) or rec.get('intake') or {}
    from lib.glance import ocr_layer_flagged

    needed = (
        bool((intake.get('ocr') or {}).get('pages_with_ocr_text'))
        or ocr_layer_flagged(intake)
        or bool(ocrpages.undecided(intake))
    )  # B1.1: a scanned page without text waits too
    cur = (intake.get('review') or {}).get('ocr_text_approved')
    if not needed and not cur:
        return None
    return {
        'needed': needed,
        'current': cur if isinstance(cur, dict) else None,
        'snapshots': [{'session': s['id'], 'verdict': s.get('ocr_verdict')} for s in sessions(R) if 'ocr_verdict' in s],
    }


def render_figures(inp, digest, out):
    """The figure crops the review page shows, re-rendered from the input PDF as audit.py makes them (crops are not kept)."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix, plpages  # noqa: F401

    want = {}
    for f in (digest.get('figures') or []) + (digest.get('page_figures') or []):
        img = f.get('image')
        if not img or not f.get('page'):
            continue
        whole = img.endswith('_page.png') or f in (digest.get('page_figures') or [])
        if whole or f.get('bbox_pt'):
            want[img] = (f['page'], None if whole else f['bbox_pt'])
    if not want:
        return 0
    os.makedirs(os.path.join(out, 'figures'), exist_ok=True)
    PL = plpages.Pages(inp)
    doc = pdfium.PdfDocument(inp)
    renders = {}
    try:
        for img, (pg, box) in want.items():
            path = os.path.join(out, img)
            if os.path.exists(path):
                continue
            if pg not in renders:
                renders[pg] = doc[pg - 1].render(scale=2).to_pil()
            im = renders[pg]
            vx0, vt, vx1, vb = PL.pages[pg - 1].vis
            box = box or [vx0, vt, vx1, vb]
            x0, t, x1, b = max(box[0], vx0), max(box[1], vt), min(box[2], vx1), min(box[3], vb)
            if x1 <= x0 or b <= t:
                continue
            x0, t, x1, b = [v * 2 for v in (x0 - vx0, t - vt, x1 - vx0, b - vt)]
            c = im.crop((max(0, x0 - 4), max(0, t - 4), min(im.width, x1 + 4), min(im.height, b + 4)))
            if max(c.size) > 800:
                c.thumbnail((800, 800))
            c.convert('RGB').save(path)
    finally:
        doc.close()
    return len(want)


def tidy_open(R):
    """Remove an open session's working files (the draft is kept in the session record first). The pictures of the offers stay: they are never
    drawn again (keep_audit)."""
    p = P(R)
    for n in ('review_items.json', 'review_decisions.json', 'review.json', 'workorder.json'):
        if os.path.exists(os.path.join(p['dir'], n)):
            os.remove(os.path.join(p['dir'], n))
    shutil.rmtree(os.path.join(p['dir'], 'review_pages'), ignore_errors=True)
    figures, offered = os.path.join(p['audit'], 'figures'), offered_pictures(p['audit'])
    if not offered:
        shutil.rmtree(figures, ignore_errors=True)
    for name in os.listdir(figures) if os.path.isdir(figures) else ():
        if (
            f'figures/{name}' not in offered
        ):  # an approval covers the very picture that was shown: without it the next review has no offer
            os.remove(os.path.join(figures, name))


def abandon(R, s, say=say_):
    """An open session marked abandoned: its draft (the choices so far) is kept in its record, the open working files
    are removed; nothing else changes (the current result stays)."""
    p = P(R)
    s['draft'] = load(p['draft'])
    s.update(name_notes(s['draft'], s['id']))  # its name and notes stay with it
    s['status'] = 'abandoned'
    s['abandoned'] = now()
    save_session(R, s)
    tidy_open(R)
    say(f'  {label(s["id"])} marked abandoned (kept in reviews/sessions/{s["id"]}.json)')


def discard_open(R, say=say_):
    """--discard-open on its own: every open session marked abandoned, no new session opened. Returns their ids."""
    op = [s for s in sessions(R) if s.get('status') == 'open']
    if not op:
        raise Refused('no session is open')
    for s in op:
        abandon(R, s, say)
    return [s['id'] for s in op]


def history_blocked(R, rec):
    """Why no review step can build on this run's review history now (81a): a session's record can't be read (Damaged's words), or every record is
    lost while traces of sessions remain (LOST). None otherwise. Read only: the terminal asks it before it completes an interrupted promotion or pins
    (a promotion waits, its marker kept, until the records are restored), and the app before it offers or queues a step."""
    good, bad = read_all(R)
    if bad:
        return str(Damaged(bad))
    if not good and not never_had_sessions(R, rec):
        return LOST
    return None


SAVE_WAITING = (
    "Saving a new version of this book was interrupted, and it waits until the book's review records can be read again. The save finishes "
    "once they are restored. Until then this version can't be marked as shipped."
)


def may_reopen(R, rec, src=None, discard_open=False):
    """Whether a review can be opened from src now, read only, before anything is written or queued (64b section 4a, 75b section 4a): the one test
    for open_session(), the app's "Review again" (webapp/runs.py start_review, before a pin or a job) and review_workorder.py --reopen (before its
    pin). Raises Refused (Damaged: a record can't be read; LOST: every record is gone while traces of sessions remain; the current result's own
    record missing or incomplete when no source is chosen; a chosen source that isn't a readable finished or applied session; past 999).
    Returns whether the run never had sessions (never_had_sessions())."""
    readable_all(R)
    good, legacy = read_all(R)[0], never_had_sessions(R, rec)
    if not good and not legacy:
        raise Refused(LOST)  # no review is made up in place of the lost ones, from any source
    cur = current_id(rec)  # 60b: the current result's session lost or incomplete: no older one is taken for it unasked
    if (
        src is None
        and str(cur).isdigit()
        and (rec.get('review') or {}).get('sessions')
        and (session(R, cur) or {}).get('status') not in ('applied', 'finished')
    ):
        raise Refused(
            f"The record of Session {int(cur)}, which made the current result, is missing or incomplete, so a review can't carry on from it. "
            f'Nothing was changed. A review can still start from a previous session or from the beginning. {PERSISTS}'
        )
    if src is not None and src != 'ai':
        want = f'{int(src):03d}' if str(src).isdigit() else str(src)
        if not (legacy and want == '001') and not any(
            s['id'] == want and s.get('status') in ('finished', 'applied') for s in good
        ):
            raise Refused(f'no finished session {want} (see --sessions)')
    if not (src is None and not discard_open and any(s.get('status') == 'open' for s in good)):
        next_id(R)  # a new session: its number exists
    return legacy


def forms_signed(additions, reviewer):
    """An added word form with no name stored at its press keeps the name its own session's order gave it: the reviewer who finished (#227)."""
    for a in additions:
        if isinstance(a, dict) and a.get('kind') == 'language_form' and reviewer and not core.press_name(a):
            a['by'] = reviewer


def open_session(R, rec, src=None, pdf=None, discard_open=False, say=say_):
    """Open a review of a finished run: a new session preloaded from src ('ai', an earlier session id, or None: the latest
    finished or applied one), or the open one carried on. Writes reviews/review_items.json (with the page's session
    block) and reviews/review_decisions.json for review/server.py. Returns the session record."""
    not_cleared(R)
    legacy = may_reopen(R, rec, src, discard_open)
    p = P(R)
    b, inp, ai = check_basis(R, rec, pdf)
    digest = load(os.path.join(p['audit'], 'digest.json'))
    readable(core.build_items, ai, digest)
    readable(core.addable, ai, digest)  # before anything is written
    ss = sessions(R)
    if (
        not ss and legacy and (rec.get('review') or {}).get('workorder')
    ):  # reviewed before sessions were kept: that review is Session 1
        s1 = readable(adopt_summary, R, rec, ai, digest)
        ss = [s1]
        say('  ' + summary_text(s1))
    op = [s for s in ss if s.get('status') == 'open']
    if op and src is None and not discard_open:
        s = op[-1]
        say(f'  carrying on with the open {label(s["id"])} (started {s.get("started")})')
    else:
        if op and not discard_open:
            raise Refused(
                f'{label(op[-1]["id"])} is open: run --reopen without --from to carry on with it, or add --discard-open'
            )
        for s in op:
            abandon(R, s, say)
        done = [s for s in sessions(R) if s.get('status') in ('finished', 'applied')]
        if src is None:
            src = done[-1]['id'] if done else 'ai'
        if src != 'ai':
            src = f'{int(src):03d}' if str(src).isdigit() else src
            if not any(s['id'] == src for s in done):
                raise Refused(f'no finished session {src} (see --sessions)')
        s = {
            'id': next_id(R),
            'from': src,
            'status': 'open',
            'started': now(),
            'basis': {k: b.get(k) for k in ('run_id', 'digest_sha256', 'workorder_ai_sha256')},
            'input_sha256': b['input']['sha256'],
        }
        data = readable(core.prepare, p['dir'], inp)
        items = data['items']
        s['items_sha256'] = sha_obj([[it['id'], it['ai']] for it in items])
        start, additions, gaps_ack, missed, left = {}, [], {}, [], {}
        dict_rule_draft, out, presses, hidden = None, {}, [], []
        if src != 'ai':
            sv = session(R, src)
            start, missed = carry(items, sv.get('decisions'))
            for k, ps in ticked_before(
                items, start, load(os.path.join(p['sessions'], f'{src}.workorder.json'))
            ).items():
                start[k] = {**start[k], 'places': ps}
            additions = copy.deepcopy(sv.get('additions') or [])
            forms_signed(additions, sv.get('reviewer'))
            out = {
                k: True for k, v in (sv.get(autoclear.OUT) or {}).items() if v is True
            }  # what a person took over stays a person's
            presses = c2groups.held(
                sv.get(c2groups.PRESSES), start, additions
            )  # and what a group's button approved keeps saying so
            start, additions = c2groups.verified_rows(start, additions, presses)
            hidden = restorelines.signed(
                copy.deepcopy(sv.get(restorelines.KEY)), sv.get('reviewer'), (sv.get('review') or {}).get('date')
            )  # whoever chose stays named
            left = leftasis.draft(
                sv.get(leftasis.KEY) or {}, additions
            )  # with the name and the day of the person who chose; the page asks again about a changed item
            gaps_ack = {g['id']: g['reason'] for g in (sv.get('review') or {}).get('gaps') or [] if g.get('reason')}
            s['approved_before'] = approvals.before(
                load(os.path.join(p['sessions'], f'{src}.workorder.json'))
            )  # #227: an approval carried over keeps its own approver and date
            dict_rule_draft = (
                copy.deepcopy(sv.get('dictionary_rule')) if isinstance(sv.get('dictionary_rule'), dict) else None
            )
            if dict_rule_draft is None:  # M4: infer from prior session's reviewed work order if not on session record
                prev_wo = load(os.path.join(p['sessions'], f'{src}.workorder.json')) or {}
                pdr = (prev_wo.get('language_parts') or {}).get('dictionary_rule')
                if isinstance(pdr, dict):
                    ovs = {}
                    for i_, f_ in enumerate((prev_wo.get('language_parts') or {}).get('forms') or []):
                        if isinstance(f_, dict) and f_.get('rule') == 'dictionary' and f_.get('dict_override'):
                            k_ = f_.get('key') or f'form{i_}'
                            ovs[k_] = (
                                {
                                    'action': 'change',
                                    'lang': f_.get('lang'),
                                    **({'places': f_['picked']} if isinstance(f_.get('picked'), list) else {}),
                                }
                                if f_.get('tag') and f_.get('lang')
                                else {'action': 'untag'}
                            )
                    dict_rule_draft = {
                        'confirmed': bool(pdr.get('confirmed')),
                        'declined': bool(pdr.get('declined')),
                        'lang': pdr.get('lang'),
                        'overrides': ovs,
                        **({'sample_shown': pdr['sample_shown']} if pdr.get('sample_shown') else {}),
                    }
        s.update(
            start=start,
            start_additions=additions,
            carried=len(start),
            not_carried=missed,
            gaps_ack=gaps_ack,
            **({leftasis.KEY: left} if left else {}),
            **({autoclear.OUT: out} if out else {}),
            **({c2groups.PRESSES: presses} if presses else {}),
            **({restorelines.KEY: hidden} if hidden else {}),
        )
        save_session(R, s)
        save(
            p['draft'],
            {
                'reviewer': '',
                'decisions': page_decisions(start),
                'additions': additions,
                **({'dictionary_rule': dict_rule_draft} if dict_rule_draft else {}),
                **({leftasis.KEY: left} if left else {}),
                **({autoclear.OUT: out} if out else {}),
                **({c2groups.PRESSES: presses} if presses else {}),
                **({restorelines.KEY: hidden} if hidden else {}),
                'saved_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
            },
        )
    data = load(p['items'])
    if data is None:
        data = readable(core.prepare, p['dir'], inp)
    render_figures(inp, digest, p['audit'])
    src_s = session(R, s['from']) if s['from'] not in ('ai', None) else None
    data['run'] = os.path.relpath(R, os.path.dirname(HERE))
    for it in (x for k in approvals.KINDS for x in (data.get('addable') or {}).get(k) or []):
        if it['id'] in (s.get('approved_before') or {}):
            it['earlier'] = s['approved_before'][it['id']]
    order = load(os.path.join(p['sessions'], f'{s["from"]}.workorder.json')) if s['from'] not in ('ai', None) else None
    was = order or (
        ruleheads.order_of(rec.get('apply')) if s['from'] not in ('ai', None) else None
    )  # #227: the headings that a rule added to the current result, read anew each time
    offered = ruleheads.offers(rec.get('apply'), was)
    data.setdefault('addable', {})[ruleheads.KIND] = ruleheads.addable(offered, core._index(digest)[0])
    data['add_kinds'] = core.ADD_KINDS
    ai = core.load(p['ai']) or {}
    trial = (
        (data.get('reading_order') or {}).get('dryrun') or {}
    )  # #227: the lines that hiding rules name, in the AI's own order and in the current result, and all that they hide in the AI's own
    data['hidden_lines'] = isinstance(trial.get('hidden_lines'), list)
    data['addable'][keeplines.KIND] = keeplines.addable(
        keeplines.offers(
            [
                trial.get('hidden_odd'),
                keeplines.renumber((rec.get('apply') or {}).get('hidden_odd'), rec.get('workorder'), ai),
            ],
            order or ai,
            trial.get('hidden_lines'),
        ),
        core._index(digest)[0],
        ai,
    )
    chosen = (load(p['draft']) or {}).get('additions')
    data['addable'][morenumbers.KIND] = core.number_offers(
        trial, ai, digest, inp, chosen, bool(data.get('hand_edit'))
    )  # #227: always for the AI's own rules, which the cards show
    data['addable'][latetext.KIND] = latetext.addable(latetext.rows(trial))
    # the chapter labels joined to their titles: those of the AI's own order, those that the current result got from hidden lines, and those kept separate
    data['addable'][labeljoin.KIND] = labeljoin.addable(
        labeljoin.offers(trial.get(labeljoin.LOG), order or ai, labeljoin.late(rec)), core._index(digest)[0], ai
    )
    # the headings made ordinary text: in the AI's own order, and in the current result
    madetext.show(data, digest, ai, order, rec, chosen)
    lp, lv = (
        os.path.join(p['dir'], headlist.FILE),
        headlist.basis(rec.get('apply'), rec.get('workorder'), offered),
    )  # #227 (283): the result's headings, for the check of their levels
    if lv:
        save(
            lp,
            {
                **lv,
                'place': headlist.places(
                    inp,
                    {
                        *core._index(digest)[1],
                        *(r['obj'] for r in lv['rows'] if r.get('obj')),
                        *headgroups.retypes(was),
                        *(x['obj'] for x in (core.group_lines(p['dir']) or {}).get('lines') or []),
                    },
                ),
            },
        )
    elif os.path.exists(lp):
        os.remove(lp)
    data['heading_levels'] = bool(lv)
    captionlevels.note_on_cards(data['items'], rec.get('apply'))
    data['addable'][headgroups.KIND] = headgroups.addable(
        core.group_lines(p['dir']), was=was, **core.group_basis(ai, digest, rec, was)
    )  # and the lines that look alike, with their levels as they are now
    data['session'] = {
        'key': f'{b["run_id"]}:{s["id"]}',
        'id': s['id'],
        'from': s['from'],
        'name_default': f'Session {int(s["id"])}',
        'from_name': (src_s or {}).get('name'),
        'from_notes': (src_s or {}).get('notes'),  # shown read-only
        'from_text': (
            from_label('ai', no_model(R))
            if s['from'] == 'ai'
            else (summary_text(src_s) if src_s and src_s.get('summary_only') else label(s['from']).capitalize())
        ),
        'carried': s.get('carried', 0),
        'carried_additions': len(s.get('start_additions') or []),
        'not_carried': s.get('not_carried') or [],
        'gaps_ack': s.get('gaps_ack') or {},
        'set_in': {k: d.get('set_in') for k, d in (s.get('start') or {}).items() if d.get('set_in')},
        'start': preloaded(s.get('start')),
        'inferred': {k: d['status'] for k, d in (s.get('start') or {}).items() if d.get('inferred')},
        'current': label(current_id(rec)),
        'result': 'result/review.html',
        'ocr': ocr_info(R, rec),
        'reopened': True,
    }
    add_notices(R, data)
    save(p['items'], data)
    core.auto_rows(p['dir'], data, ai, digest, R)  # read now, so that the page opens at once
    ahead.ready(p['dir'], R, groups=False)  # a person is waiting for the page
    return s


def finish_session(R, s, rec):
    """After the page's Finish: the session record gets every choice (with the session that set it), what changed since
    its start, the review and the OCR verdict; the reviewed order is kept as NNN.workorder.json."""
    session(R, s['id'])  # its record damaged meanwhile: refused before anything is moved
    p = P(R)
    v = load(os.path.join(p['dir'], 'review.json'))
    draft = load(p['draft']) or {}
    items = (load(p['items']) or {}).get('items') or []
    start = s.get('start') or {}
    got = draft.get('decisions') or {}
    dec, since, names = {}, [], reviewers(R, pressed_ids(start))
    for it in items:
        d, st = got.get(it['id']) or {}, start.get(it['id'])
        if not d.get('status'):
            if st:
                since.append({'id': it['id'], 'was': page_decisions({0: st})[0], 'now': None})
            continue
        same = st is not None and core.same_choice(st, d)
        dec[it['id']] = {
            **{x: d[x] for x in KEPT if x in d},
            'ai': it['ai'],
            'set_in': st['set_in'] if same and st.get('set_in') else s['id'],
            **({'inferred': True} if same and st.get('inferred') else {}),
        }
        if NAMED(it):
            dec[it['id']] = signed(
                dec[it['id']],
                st is not None and core.same_choice(st, d, note=False),
                st,
                names,
                s['id'],
                v.get('reviewer'),
            )
        if not same:
            since.append(
                {'id': it['id'], 'was': page_decisions({0: st})[0] if st else None, 'now': page_decisions({0: d})[0]}
            )
    adds = draft.get('additions') or []
    if norm(adds) != norm(s.get('start_additions') or []):
        since.append({'id': 'additions', 'was': len(s.get('start_additions') or []), 'now': len(adds)})
    left, was = leftasis.again(v.get(leftasis.KEY)), s.pop(leftasis.KEY, None) or {}
    if left != was:
        since.append({'id': leftasis.KEY, 'was': len(was), 'now': len(left)})
    hidden, was = draft.get(restorelines.KEY) or [], s.pop(restorelines.KEY, None) or []
    if hidden != was:
        since.append({'id': restorelines.KEY, 'was': len(was), 'now': len(hidden)})
    intake = load(os.path.join(R, '_intake', 'intake.json'))
    for k in ('name', 'notes'):
        s.pop(k, None)
    s.update(name_notes(draft, s['id']))
    s.update(
        status='finished',
        finished=now(),
        reviewer=v.get('reviewer'),
        method=v.get('method'),
        review=v,
        decisions=dec,
        additions=adds,
        **({leftasis.KEY: left} if left else {}),
        **({autoclear.OUT: draft[autoclear.OUT]} if draft.get(autoclear.OUT) else {}),
        **({c2groups.PRESSES: draft[c2groups.PRESSES]} if draft.get(c2groups.PRESSES) else {}),
        **({restorelines.KEY: hidden} if hidden else {}),
        **({'dictionary_rule': draft['dictionary_rule']} if isinstance(draft.get('dictionary_rule'), dict) else {}),
        since_start=since,
        carried=sum(1 for d in dec.values() if d['set_in'] != s['id']),
        ocr_verdict=((intake or {}).get('review') or {}).get('ocr_text_approved') if intake else None,
        **ocr_corrections_at(intake),
    )
    shutil.move(os.path.join(p['dir'], 'workorder.json'), os.path.join(p['sessions'], f'{s["id"]}.workorder.json'))
    s['workorder_sha256'] = sha_obj(load(os.path.join(p['sessions'], f'{s["id"]}.workorder.json')))
    save_session(R, s)
    tidy_open(R)
    return s


def ocr_corrections_at(intake):
    """#210: the corrections of the OCR text a session's apply carries ({ocr_corrections: [{page, reviewer, date,
    text_sha256}]}), as the session ends; {} when there are none. The texts stay in intake.json."""
    from . import ocr as O

    cs = O.corrections(intake)
    return (
        {'ocr_corrections': [{k: c.get(k) for k in ('page', 'reviewer', 'date', 'text_sha256')} for c in cs]}
        if cs
        else {}
    )


# ------------------------------------------------------------------ the record's view of the sessions
def first_session(R, A, PDF):
    """report.py, first review (REVIEW=1): session 001 from the run folder's review files, moved into reviews/. Returns
    the record's review block, or None when this run had no review."""
    v = load(os.path.join(R, 'review.json'))
    if v is None:
        return None
    p = P(R)
    draft = load(os.path.join(R, 'review_decisions.json')) or {}
    data = load(os.path.join(R, 'review_items.json')) or {}
    items = data.get('items') or []
    if basis(R) is None:
        inp = data.get('pdf') if data.get('pdf') and os.path.isfile(data['pdf']) else None
        if inp:
            first_basis(R, inp)
    ai, b = load(os.path.join(R, 'workorder.ai.json')), basis(R)
    if ai is not None and b and b.get('workorder_ai_sha256') != sha_obj(ai):
        order_reviewed(R, b, ai)  # #227
    again = [
        x for x in sessions(R) if (x.get('review') or {}).get('recorded') == v.get('recorded')
    ]  # report.py run again
    sid = again[0]['id'] if again else next_id(R)
    s = {'id': sid, 'from': 'ai', 'started': (basis(R) or {}).get('made')}
    got = draft.get('decisions') or {}
    by = {it['id']: it for it in items}
    dec = {
        k: {**{x: d[x] for x in KEPT if x in d}, 'ai': by[k]['ai'], 'set_in': sid}
        for k, d in got.items()
        if (d or {}).get('status') and k in by
    }
    dec = {
        k: signed(d, False, None, {}, sid, v.get('reviewer')) if by[k].get('key') == 'alt' else d
        for k, d in dec.items()
    }
    intake = load(os.path.join(R, '_intake', 'intake.json'))
    s.update(name_notes(draft, sid))
    s.update(
        status='applied',
        finished=v.get('recorded'),
        applied=now(),
        reviewer=v.get('reviewer'),
        method=v.get('method'),
        review=v,
        decisions=dec,
        additions=draft.get('additions') or [],
        **({leftasis.KEY: leftasis.again(v[leftasis.KEY])} if v.get(leftasis.KEY) else {}),
        **({autoclear.OUT: draft[autoclear.OUT]} if draft.get(autoclear.OUT) else {}),
        **({c2groups.PRESSES: draft[c2groups.PRESSES]} if draft.get(c2groups.PRESSES) else {}),
        **({restorelines.KEY: draft[restorelines.KEY]} if draft.get(restorelines.KEY) else {}),
        carried=0,
        since_start=[],
        ocr_verdict=((intake or {}).get('review') or {}).get('ocr_text_approved') if intake else None,
        **ocr_corrections_at(intake),
        version={
            'id': sid,
            'pdf_sha256': sha_file(os.path.join(R, PDF)) if os.path.exists(os.path.join(R, PDF)) else None,
        },
        basis={k: (basis(R) or {}).get(k) for k in ('run_id', 'digest_sha256', 'workorder_ai_sha256')},
    )
    if os.path.exists(os.path.join(R, 'workorder.json')):
        os.makedirs(p['sessions'], exist_ok=True)
        shutil.copy2(os.path.join(R, 'workorder.json'), os.path.join(p['sessions'], f'{sid}.workorder.json'))
        s['workorder_sha256'] = sha_obj(load(os.path.join(R, 'workorder.json')))
    s.pop('start', None)
    save_session(R, s)
    return {
        'session': sid,
        'sessions': [summary_row(x) for x in sessions(R)],
        'decisions': decision_list(items, dec, {sid: s.get('reviewer')}, sid, autoclear.of(v)) if items else None,
        'run_id': (basis(R) or {}).get('run_id'),
        'run': os.path.relpath(R, HERE),
    }


def keep_first(R, A):
    """report.py's tidy after a first review: the AI's order goes to reviews/ (the review files are in the session)."""
    p = P(R)
    if os.path.exists(os.path.join(R, 'workorder.ai.json')):
        os.makedirs(p['dir'], exist_ok=True)
        shutil.copy2(os.path.join(R, 'workorder.ai.json'), p['ai'])


# ------------------------------------------------------------------ the lock
REVIEW_SCRIPTS = ('review_workorder.py', 'review_ocr.py')  # the processes that serve a review page


def command_of(pid):
    """The command line of a live process, '' when it has ended, None when it cannot be told (no ps)."""
    if not _there(pid):
        return ''
    try:
        r = subprocess.run(
            ['ps', '-p', str(int(pid)), '-ww', '-o', 'command='], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    found = r.stdout.strip() if r.returncode == 0 else ''
    return found or (None if _there(pid) else '')  # ps found nothing: it ended meanwhile, or ps itself failed


def _there(pid):
    """Whether the system has a process of this number (one that ended and wasn't collected yet included)."""
    try:
        os.kill(int(pid), 0)
    except (ProcessLookupError, TypeError, ValueError, OverflowError):
        return False
    except PermissionError:
        pass
    return True


def review_process(pid):
    """A process is alive and a pipeline review process (its command line names a review script), so a pid the system has
    reused for something else is never signalled, nor blocks a run (an older lock). When the command line cannot be read,
    alive counts."""
    cmd = command_of(pid)
    return cmd is None or any(s in cmd for s in REVIEW_SCRIPTS)


class Lock:
    """reviews/.lock: one review (open, or being applied) per run. The file is held with flock, as lib/runlock.py's, so the
    system frees it when its holder ends, however it ends, and only one start can hold it. Its text says who holds it
    ({pid, since, what, held: 'flock'}), for the messages; an empty text or one left behind means nothing. It refuses, never
    waits (a page that only looks holds the file for an instant: holder()). A text without `held` was written before
    2026-12-24, by a process that may still be open: it counts while that process lives and is a review process."""

    def __init__(self, R, what):
        self.path = P(R)['lock']
        self.made = not os.path.isdir(os.path.dirname(self.path))
        for _ in range(20):
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_RDWR)
            except FileNotFoundError:
                continue  # the folder was taken away between the two lines
            ok = False
            try:
                ok = take_fd(R, fd, what)
            finally:
                if not ok:
                    os.close(fd)
            if ok:
                self.fd = fd
                HELD[fd] = (os.path.realpath(self.path), threading.get_ident())
                return
        raise Refused('could not take the review lock')

    def release(self):
        if self.fd is None:
            return
        fd, self.fd = self.fd, None
        try:
            os.remove(self.path)  # while it is still held: no other start can have it
        except FileNotFoundError:
            pass
        HELD.pop(fd, None)
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        if self.made:  # a run that had no reviews/: none is left behind
            try:
                os.rmdir(os.path.dirname(self.path))
            except OSError:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.release()


HELD = {}  # this process's open review locks: {fd: (path, thread)}


def take_fd(R, fd, what, pid=None):
    """Take the review lock on its already open file (run_api.sh opens it itself, so the script holds it until it ends).
    True; False when the file was removed meanwhile (open it again); raises Refused while someone else holds it."""
    path = P(R)['lock']
    end = time.monotonic() + 0.5
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= end:
                raise Refused(taken(_read_lock(path)))
            time.sleep(0.05)
    try:
        same = os.path.samestat(os.fstat(fd), os.stat(path))
    except FileNotFoundError:
        same = False
    if not same:
        return False
    old = _read_lock(path)
    if 'held' not in old and old.get('pid') is not None and review_process(old['pid']):
        fcntl.flock(fd, fcntl.LOCK_UN)
        raise Refused(taken(old))
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, json.dumps({'pid': pid or os.getpid(), 'since': now(), 'what': what, 'held': 'flock'}).encode())
    return True


def _read_lock(path):
    try:
        d = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def taken(d):
    who = f' (process {d.get("pid")}, {d.get("what")}, since {d.get("since")})' if d.get('pid') is not None else ''
    return f'another review of this run is running{who}'


def holder(R):
    """Who holds the run's review lock now, {pid, what, since}, or None: free, left behind, or held by this very thread
    (which asks while it holds it: review/clear.py's gate). Takes nothing."""
    path = P(R)['lock']
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        if (os.path.realpath(path), threading.get_ident()) in HELD.values():
            return None
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            free = True
        except BlockingIOError:
            free = False
        d = _read_lock(path)
    finally:
        os.close(fd)
    if free and ('held' in d or d.get('pid') is None or not review_process(d['pid'])):
        return None
    return {'pid': d.get('pid'), 'what': d.get('what'), 'since': d.get('since')}


# ------------------------------------------------------------------ re-apply and promotion
def fulltext_for(R, inp, say=say_):
    """fulltext.json for review.md's whole texts: kept for runs made on this branch; for a pinned run, taken from a fresh
    audit only when that audit is the same as the kept one (else review.md quotes the digest's shortened texts)."""
    p = P(R)
    ft = os.path.join(p['audit'], 'fulltext.json')
    if os.path.exists(ft):
        return True
    tmp = tempfile.mkdtemp(prefix='fulltext-')
    try:
        say('  fulltext.json not kept with this run: re-auditing the input for it (no model)…')
        try:
            reaudit(inp, tmp)
            cut_like(tmp, cut_of(p))
        except Refused as e:
            say(f'  note: {e}')
            return False
        if sha_file(os.path.join(tmp, 'digest.json')) != sha_file(os.path.join(p['audit'], 'digest.json')):
            say("  note: today's audit differs from the kept one: review.md quotes the digest's shortened texts")
            return False
        shutil.copy2(os.path.join(tmp, 'fulltext.json'), ft)
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run(args, say, what, quiet=False, env=None):
    t = time.time()
    say(f'▶ {what}')
    r = subprocess.run(
        [sys.executable] + args,
        cwd=HERE,
        env={**audit_env(), **(env or {})},
        stdout=subprocess.DEVNULL if quiet else None,
        pass_fds=tuple(HELD),
    )  # the step holds the review lock too: a start after this process died waits for it
    d = time.time() - t
    if r.returncode != 0:
        raise Refused(
            f'{what} failed (exit {r.returncode}): the current result is unchanged; the session stays finished (run --apply again)'
        )
    say(f'  ✓ {what}: {d:.1f}s')
    return round(d, 1)


def original_again(rec, inp, W, t, say=say_):
    """#227: the run's veraPDF result on its input was made with another set of rules than today's, so a fault that only
    today's rules find would read as made by the run. veraPDF then checks the input again; report.py saves the new result
    with the version, so this happens once per book. Returns its path in W, or None: up to date, never made, or veraPDF
    can't check the input now (report.py then compares nothing and says so)."""
    import vera

    if not vera.outdated(((rec or {}).get('verapdf') or {}).get('before')):
        return None
    path = os.path.join(W, 'verapdf_before.json')
    try:
        t['4/5 veraPDF on the original again (its set of rules has changed)'] = _run(
            ['vera.py', inp, path], say, 'veraPDF on the original again (its set of rules has changed)', quiet=True
        )
    except Refused as e:
        say(f'  veraPDF could not check the original again: {e}')
        return None
    new = load(path)
    if vera.verarules.ran(new):
        return path
    say(f'  veraPDF could not check the original again: {(new or {}).get("not_run") or "no result"}')
    return None


def reapply(R, s, pdf=None, say=say_):
    """Apply session s's reviewed order to the run's input (no AI call), verify, report, and make it the current version.
    The current version is moved to reviews/versions/<its id>/ only after all three succeed."""
    not_cleared(R)
    readable_all(R)
    R = os.path.abspath(R)
    p = P(R)
    rec = load(os.path.join(R, 'record.json'))
    b, inp, ai = check_basis(R, rec, pdf)
    wo_path = os.path.join(p['sessions'], f'{s["id"]}.workorder.json')
    wo = load(wo_path)
    if wo is None or (s.get('workorder_sha256') and sha_obj(wo) != s['workorder_sha256']):
        raise Refused(f'{wo_path} is missing or not the one the session recorded')
    if (wo.get('source') or {}).get('sha256') != b['input']['sha256']:
        raise Refused('the reviewed order was written for another file (source.sha256)')
    out = (rec.get('document') or {}).get('output')
    if not out:
        raise Refused('the record does not name its remediated PDF (document.output)')
    W = p['work']
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(W)
    shutil.copy2(wo_path, os.path.join(W, 'workorder.json'))
    save(os.path.join(W, 'review.json'), s['review'])
    shutil.copy2(p['ai'], os.path.join(W, 'workorder.ai.json'))
    fulltext_for(R, inp, say)
    # the run's own steps before any review (intake, audit, the AI call, the page images) are carried from the current record,
    # so a version's "Total runtime" is the whole run's (webapp/downloads.py _runtime); applying and checks are this version's
    t = {k: v for k, v in ((rec or {}).get('timing_seconds') or {}).items() if not k.startswith('4/5')}
    from . import ocr as O  # #119 4b: CJK drafts approved on the OCR approval are attached by apply.py

    ij = os.path.join(R, '_intake', 'intake.json')
    intake = load(ij)
    checked = O.cjk_checked(R, intake)  # #227: by page and exact wording
    fixes = {
        'APPLY_OCR_CORRECTIONS': ij if O.corrections(intake) else ''
    }  # #210: a person's corrections of the OCR text, as spoken text
    from lib import inputrole  # #223 (review 02 H2): what the input is, from sha256 (none: the role is left out)

    role = inputrole.of_run(R, inp)
    t['4/5 apply (no model)'] = _run(
        ['apply.py', inp, os.path.join(W, 'workorder.json'), os.path.join(W, out)]
        + ([f'--role={role}'] if role else []),
        say,
        'apply (no model)',
        env={'APPLY_CJK_CHECKED': ','.join(checked), **fixes},
    )
    t['4/5 verify (no model)'] = _run(
        ['verify.py', inp, os.path.join(W, out)] + ([f'--role={role}'] if role else []),
        say,
        'verify (no model)',
        quiet=True,
    )
    vb = original_again(rec, inp, W, t, say)
    save(os.path.join(W, 'timing.json'), t)
    dg = load(os.path.join(p['audit'], 'digest.json'))
    ro = readable(core.reading_order_for, p['audit'], dg, ai)
    items = readable(
        core.build_items, ai, dg, ro['entries'], ro
    )  # the same cards the page showed, reading-order checks too
    s2 = dict(s, status='applied')
    info = {
        'session': s['id'],
        'sessions': [summary_row(x if x['id'] != s['id'] else s2) for x in sessions(R)],
        'decisions': decision_list(
            items,
            s.get('decisions') or {},
            reviewers(R, pressed_ids(s.get('decisions'))),
            s['id'],
            autoclear.of(s.get('review')),
        ),
        'run_id': b['run_id'],
        'run': os.path.relpath(R, HERE),
    }
    save(os.path.join(W, 'review_session.json'), info)
    _run(
        [
            'report.py',
            W,
            p['audit'],
            '--keep',
            f'--pdf={out}',
            f'--from-record={os.path.join(R, "record.json")}',
            f'--intake={os.path.join(R, "_intake")}',
        ]
        + ([f'--vera-before={vb}'] if vb else []),
        say,
        'report',
    )
    for n in os.listdir(W):  # a version is its outputs only
        if n not in OUT_FILES and n != out:
            (shutil.rmtree if os.path.isdir(os.path.join(W, n)) else os.remove)(os.path.join(W, n))
    promote(R, s['id'], out, say)
    s = session(R, s['id'])
    rebuild_batch(R, say)
    return s


def promote(R, sid, out, say=say_):
    """The new result (reviews/work/) becomes the top level; the old one goes to reviews/versions/<its id>/. A marker
    (promoting.json) lets an interrupted promotion be completed: a record.json is at the top level at every moment.
    Stages: save old, move new, remirror (release/ read again and the glance, the Overview, review.html and record.json's
    mirror rewritten: report.py read release/ minutes earlier), all under the record lock (lib/runlock.py); then banner
    (the replaced version's own review.html, which no other writer touches), after the lock is released."""
    import contextlib
    from lib import runlock
    from . import ocr as O, ocrcover

    p = P(R)
    verdict = (
        O.verdict_lock(R) if os.path.exists(os.path.join(R, '_intake', 'intake.json')) else contextlib.nullcontext()
    )  # before the record lock, as every verdict writer
    try:
        with verdict, runlock.record_lock(R, runlock.COMMAND_WAIT):
            m = load(p['promoting'])
            if m is None:
                old = load(os.path.join(R, 'record.json'))
                m = {'to': sid, 'from': current_id(old), 'out': out, 'stage': 'save old'}
                save(p['promoting'], m)
            V = os.path.join(p['versions'], m['from'])
            if m['stage'] == 'save old':
                os.makedirs(V, exist_ok=True)
                if not os.path.exists(os.path.join(V, 'record.json')):
                    shutil.copy2(os.path.join(R, 'record.json'), os.path.join(V, 'record.json'))
                for n in (m['out'],) + OUT_FILES[1:]:
                    if os.path.exists(os.path.join(R, n)) and not os.path.exists(os.path.join(V, n)):
                        shutil.move(os.path.join(R, n), os.path.join(V, n))
                m['stage'] = 'move new'
                save(p['promoting'], m)
            if m['stage'] == 'move new':
                W = p['work']
                for n in (m['out'],) + OUT_FILES[1:]:
                    if os.path.exists(os.path.join(W, n)):
                        shutil.move(os.path.join(W, n), os.path.join(R, n))
                if os.path.exists(os.path.join(W, 'record.json')):
                    os.replace(os.path.join(W, 'record.json'), os.path.join(R, 'record.json'))
                m['stage'] = 'remirror'
                save(p['promoting'], m)
            if m['stage'] == 'remirror':
                from .manual import write_run

                rec = load(os.path.join(R, 'record.json'))
                if isinstance(
                    rec.get('intake'), dict
                ):  # #227: an approval ended by the new text, or bound to it; a verdict recorded meanwhile is looked at against this PDF
                    ocrcover.put(
                        R,
                        rec['intake'],
                        lambda it: ocrcover.settle(
                            it,
                            rec.get('workorder') or {},
                            os.path.join(R, m['out']),
                            R,
                            session=sid,
                            log=rec.get('apply') or {},
                        ),
                        say,
                    )
                write_run(R, rec, say)
                m['stage'] = 'banner'
                save(p['promoting'], m)
    except runlock.Busy as e:
        raise Refused(str(e))
    V = os.path.join(p['versions'], m['from'])
    if m['stage'] == 'banner':
        try:
            replaced_banner(V, m['from'], m['to'], R)
        except Exception as e:
            say(f"  note: the replaced version's review.html was not rebuilt ({type(e).__name__}: {e})")
        shutil.rmtree(p['work'], ignore_errors=True)
        mark_applied(
            R, m['to'], m['out']
        )  # before the marker goes: a save finished later marks it too, so it is never applied twice
        os.remove(p['promoting'])
    say(f'  current result: {label(m["to"])}; {label(m["from"])} kept in reviews/versions/{m["from"]}/')


def mark_applied(R, sid, out):
    """The session whose result is now the current one, marked so (no session: nothing)."""
    s = session(R, sid)
    if not s or s.get('status') != 'finished':
        return
    pdf = os.path.join(R, out)
    s.update(
        status='applied',
        applied=now(),
        version={'id': sid, 'pdf_sha256': sha_file(pdf) if os.path.exists(pdf) else None},
    )
    save_session(R, s)


def replaced_banner(V, old, new, R):
    import report_html as H

    rec = load(os.path.join(V, 'record.json'))
    rel = os.path.relpath(os.path.join(R, 'review.html'), V)
    H.review_html(
        V,
        rec,
        None,
        None,
        banner=f'This result ({label(old)}) was replaced by {label(new)}. <a href="{rel}">Open the current result</a>.',
    )


def rebuild_batch(R, say=say_):
    """A book in a batch folder: rebuild the batch's summary.html (summary.md stays the batch run's own record)."""
    try:
        import report_html as H
    except Exception as e:
        return say(f'  note: summary.html not rebuilt ({type(e).__name__}: {e})')
    H.rebuild_batch(R, say)


def mark_pending(R, s):
    """record.json review.pending: a session that is open, or finished and not applied (ready to ship then says No), and the
    Overview and review.html refreshed, under the record lock, every file written whole. None clears it."""
    from lib import runlock
    from .manual import write_run

    rj = os.path.join(R, 'record.json')
    try:
        with runlock.record_lock(R, runlock.COMMAND_WAIT):
            rec = load(rj)
            if rec is None:
                return
            rv = rec.setdefault('review', {})
            if s is None:
                rv.pop('pending', None)
            else:
                rv['pending'] = {
                    'session': s['id'],
                    'status': s['status'],
                    'since': s.get('finished') or s.get('started'),
                    'reviewer': s.get('reviewer'),
                }
            if not rv:
                rec.pop('review')
            write_run(R, rec)
    except runlock.Busy as e:
        raise Refused(str(e))
