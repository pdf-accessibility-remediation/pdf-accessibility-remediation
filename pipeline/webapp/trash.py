"""webapp/trash.py: "Move to Trash" (#45 D8, Patrick 2026-11-06): a single run, a whole batch or chosen PDFs in it (from
My Workspace and the batch page), and PDFs added through "Upload a PDF" (the PDF list: one, or those ticked in it); and
"Recover" (#96, "Put Back" before 2026-12-23: the code keeps that name): the home page's Trash view lists what the app
moved, and puts an item back where it was. Nothing is ever deleted outright.

How a move works:
    Every item goes to the macOS Trash (~/.Trash; `trash_dir` from a --config only, for tests) with os.rename, under a
    unique name ("name", "name 2", …): never copied then deleted. Another disk is refused in plain words. Finder's
    "Put Back" doesn't know these items (Finder remembers only its own moves): the app's own "Recover" does.
    runs/.app/trash-log.json records each move: what, from where, to which name, when, the item's inode in the Trash
    (`ino`: the same item, never another one given its name after the Trash was emptied), and what Put Back needs (a
    run's or batch's plain name, a partial batch move's lines of the batch's records, a saved batch's PDFs given back).
    Every entry of one move carries the move's id (`move`); a partial batch move, and a move of several PDFs from the PDF
    list, write one entry per PDF. The run page
    reads the log to say an original PDF was moved.
    A move is whole or it isn't made: an error in a rename, in the log or in the batch's records returns what moved and
    leaves every file as it was (_undone, allornone.kept). What a batch's PDFs have cost is written into its trashed.json
    before their folders move, so a move that can be neither finished nor undone still counts their cost.

Refused, with a plain reason, while anything affected is processing, waiting to start or waiting for a new estimate, has a
review page open, or is between "Finish review" and its apply (review.json written, no result yet). Asked once for the
page, and again under the jobs' lock, which is held until the move is in the log, or undone, so no job is made or started
in between (_nothing_starts). A job asked for meanwhile waits, and then finds the folder gone (jobs.refuse_busy).

What stays where it is: the run's job files in runs/.app/jobs (home rows come from folders, so nothing is listed for a
moved run, and its label stays taken in the app); a run's or batch's plain name moves from run-names.json into the log,
so a later run reusing the label from a terminal never shows it; the home page's cache is dropped.

How Put Back works (#96): one move at a time, all or nothing. Every check is made again under the Trash lock: the item
is still in the Trash under its logged name and is the same item, its old place is free, and no job uses its name or its
batch. A saved batch's PDFs are taken back from the upload list first, into its folder in the Trash. Then, under the jobs'
lock: each item is renamed back to its old path, a partial move's lines of the batch's records are restored (book list,
record, OCR language, trashed.json), and the log gets a "put-back" entry naming the move. An error up to there renames
back what moved, still under that lock. Last,
and never a reason to fail: the plain name, the summary job and the home page's cache. A move logged before #96 can be
put back when the log says enough (a run, a whole batch, an uploaded PDF); a partial batch move from then cannot, and the
view says so.

Locks: runs/.app/trash.lock around every move, every Put Back and every write of the log (re-entrant in a thread, the
first in the order); then the batch's lock (batches.meta_lock), held over the whole move or Put Back of its PDFs; then the
names lock and the uploads lock; then each run's record lock, once, in path order (lib/runlock.py: not re-entrant); and
last the jobs' lock, from the last check until the log's entry (or the undoing) is written. Nothing waits for another lock
while it holds that one, and no PDF is read or copied under it: the whole queue waits for it.

    plan_run / plan_batch / plan_pdf / plan_pdfs   what a confirmation names, and the refusal if one applies now
    move_run / move_batch / move_pdf / move_pdfs   the move (the same checks again, under the locks); returns its id
    moved_pdf(s, sha)                     the log's entry for an original PDF in the Trash (not put back), or None
    pdfs_in_trash(s)                      the sha256 of every original PDF in the Trash (not put back): one read of the log
    listing(s, nm)                        the Trash view's items, newest first: [{id, what, name, detail, came_from, at, why}]
    put_back(s, mid)                      Recover (and the message's Undo): the move named by its id
"""

import os, re, errno, fcntl, glob, secrets, datetime, threading, contextlib
from lib import runlock, costs, damage, plainerrors, requestbudget, release as REL, staffwords
from . import allornone as AON, config, jobs, books as BK, names as NM, home as HM, runmeta as RM, savedfiles as SF

SIDE = '_batch-files'  # in a PDF's folder in the Trash: its files that were beside it in the batch's folder
CONFIRM_NONE = 'It has no remediated PDF, report or review yet.'


def _and(xs):
    return ' and '.join([', '.join(xs[:-1]), xs[-1]] if len(xs) > 1 else xs)


def _has(R):
    """What a run folder really holds, so the pop-up names nothing else (blind QA #25): 'pdf', 'report', 'review'."""
    from . import runs as RN

    d = lambda *p: os.path.exists(os.path.join(R, *p))
    doc = RM.part(RN.load(os.path.join(R, 'record.json')), 'document')
    try:
        files = os.listdir(R)
    except OSError:
        return set()  # a batch's PDF that never got a folder
    pdf = d(doc['output']) if RM.text(doc.get('output')) else any(f.lower().endswith('_remediated.pdf') for f in files)
    review = any(
        d(*x)
        for x in (
            ('review.json',),
            ('review_decisions.json',),
            ('reviews', 'sessions'),
            ('reviews', 'review_decisions.json'),
        )
    )
    return {k for k, v in (('pdf', pdf), ('report', d('review.html')), ('review', review)) if v}


def run_words(R):
    """ "The remediated PDF and its report go with it.": only what the run has."""
    has = _has(R)
    names = [w for k, w in (('pdf', 'remediated PDF'), ('report', 'report'), ('review', 'review')) if k in has]
    if not names:
        return CONFIRM_NONE
    said = 'The ' + _and([names[0]] + [('its ' if 'pdf' in has else '') + w for w in names[1:]])
    return f'{said} go{"es" if len(names) == 1 else ""} with it.'


def batch_words(Rs, whole):
    """The same for the PDFs of a batch: what one or more of them have."""
    from . import runs as RN

    has = set().union(*(_has(R) for R in Rs)) if Rs else set()
    names = (['original PDF'] if any(RN.own_pdf(R) for R in Rs) else []) + [
        w for k, w in (('pdf', 'remediated PDF'), ('report', 'report'), ('review', 'review')) if k in has
    ]
    head = (
        f"Each one's {_and(names)} go{'es' if len(names) == 1 else ''} with it"
        + (
            ''
            if len(Rs) == 1 or all(_has(R) == has for R in Rs)
            else ', if it has one'
            if len(names) == 1
            else ', if it has them'
        )
        + '.'
        if names
        else CONFIRM_NONE.replace('It has', 'They have' if len(Rs) > 1 else 'It has')
    )
    return head + (" The batch's dashboard goes too." if whole else '')


SAVED_BACK = (
    'Nothing was run in this batch, so its PDFs go back to the upload list, not to the Trash. '
    'Only the batch itself goes to the Trash.'
)  # S7
CONFIRM_OWN = "Its original PDF goes with it too (it was kept in the run's folder)."  # R17
CONFIRM_SHIPPED = 'This run was shipped. Its record of what was shipped and who approved it goes with it.'
CONFIRM_USED = 'These runs keep their remediated PDF, report and downloads.'  # R7 (Patrick's test, 2026-11-07)
STILL_WORKS = '"Review again" still works: the run kept its own copy.'
STILL_ELSEWHERE = '"Review again" still works: the run uses another copy of the PDF.'
ALREADY_LOST = '"Review again" already doesn\'t work for this run: its own copy of the PDF is missing. Moving this PDF doesn\'t change that.'
ALREADY_UNKNOWN = (
    '"Review again" already doesn\'t work for this run: its record doesn\'t say which PDF it was made from. '
    "Moving this PDF doesn't change that."
)
NEEDS_BACK = (
    '"Review again" will require this PDF: it can be recovered from Trash in My Workspace on the home page.'  # #96
)
APPLY_NEEDS = 'Applying its reviewed decisions will require this PDF: it can be recovered from Trash in My Workspace on the home page.'
GO_ON_NEEDS = None  # R7: a run before its result gets no line (removed by Patrick, 2026-11-07)
OTHER_DISK = "The Trash is on another disk than the app's folders, so this can't be moved there from the app. It can only be moved by hand, outside the app."

# Why an item can't be recovered (#96), in plain words; the view shows them in place of "Recover"
EMPTIED = "Emptied from the Trash, or taken out of it: it can't be recovered."
OTHER_ITEM = "Emptied from the Trash: another item has its name there now, so it can't be recovered."
CHANGED = "The file in the Trash has changed since it was moved, so it can't be recovered."
ELSEWHERE = "It came from a folder the app no longer uses, so it can't be recovered from here."
OLD_LOG = (
    "It was moved before the app could recover PDFs into a batch, so it can't be recovered from here. "
    'It can only be put back by hand, outside the app.'
)
TAKEN_RUN = "A run with its old name is in its place now, so it can't be recovered."
TAKEN_BATCH = "A batch with its old name is in its place now, so it can't be recovered."
TAKEN_PDF = "The batch has a PDF of the same short name now, so it can't be recovered."
TAKEN_FILE = "The upload list has another file with its old file name now, so it can't be recovered."
DONE = 'It was recovered already.'
NEVER_DELETES = (
    "The app never deletes anything. What it moves stays in the computer's Trash, and can be recovered, "
    'until that Trash is emptied.'
)  # #203: the Trash view says it once, above its table
NO_SUCH = 'There is no such item in the Trash. Reload the page.'


# A move that failed and couldn't be undone (_undone): {why} its cause when it is known (lib/plainerrors.py), {names} what isn't where it was
STUCK_IN_TRASH = (
    "The files couldn't be moved to the Trash{why}, and the move couldn't be undone. In the computer's Trash, but not listed here: {names}. "
    + staffwords.REPORT
)
STUCK_UPLOADS = (
    "The files couldn't be moved to the Trash{why}, and the move couldn't be undone. In the upload list, and no longer in the batch: {names}. "
    + staffwords.REPORT
)
STUCK_BACK = (
    "The files couldn't be recovered{why}, and those that had already moved couldn't be returned to the Trash: {names}. "
    + staffwords.REPORT
)


class Refused(Exception):
    """Nothing was moved, or a move that failed couldn't be undone: the reason in plain words."""


def trash_dir(s):
    return os.path.abspath(os.path.expanduser(s.get('trash_dir') or '~/.Trash'))


def _log_path(s):
    return os.path.join(s['jobs'], 'trash-log.json')


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


ID = re.compile(r'[0-9A-Za-z-]{1,40}')


def new_id():
    return f'{datetime.datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}'


def _load(p):
    return RM.load(p)


_held = threading.local()


@contextlib.contextmanager
def _log_lock(s):
    """runs/.app/trash.lock: one move, Put Back or log write at a time, across threads and processes. Re-entrant in a
    thread (a move logs while it holds it); never taken while a record, names, uploads or batch lock is held."""
    os.makedirs(s['jobs'], exist_ok=True)
    p = os.path.realpath(os.path.join(s['jobs'], 'trash.lock'))
    held = getattr(_held, 'paths', None)
    if held is None:
        held = _held.paths = {}
    if held.get(p):
        held[p] += 1
        try:
            yield
        finally:
            held[p] -= 1
        return
    with open(p, 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        held[p] = 1
        try:
            yield
        finally:
            held.pop(p, None)
            fcntl.flock(f, fcntl.LOCK_UN)


def _log(s):
    """The log as it is, an entry of another kind included: an older entry's id is its place in the list (_with_ids). [] for anything but a list."""
    return RM.whole_list(_load(_log_path(s)))


def log(s, *entries):
    """These entries into the log in one write: all of them, or (an error) none. A log that can't be read is kept beside the new one, never lost: it
    says where the items in the Trash came from."""
    with _log_lock(s):
        p = _log_path(s)
        if os.path.lexists(p) and not isinstance(_load(p), list):
            os.replace(p, f'{p}.unreadable-{new_id()}')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        d = [*_log(s), *({**e, 'at': now()} for e in entries)]
        AON.write_json(p, d)


def _ino(p):
    try:
        return os.lstat(p).st_ino
    except OSError:
        return None


def moved_pdf(s, sha):
    """The log's entry for this original PDF while it is in the Trash: the last move of it, unless it was put back."""
    log_ = _log(s)
    back = _put_back_ids(log_)
    return next(
        (
            e
            for i, e in reversed(_with_ids(log_))
            if e.get('what') == 'pdf' and e.get('sha256') == sha and i not in back
        ),
        None,
    )


# My Workspace's Trash is a filter of the view the switch has pressed (demo, 2026-12-07): Single Runs' Trash holds the
# runs and the uploaded PDFs (a single run is made from one), Batches' Trash the batches and the PDFs taken from a batch
VIEW_KINDS = {'runs': ('run', 'pdf'), 'batches': ('batch', 'batch-pdfs')}


def count(s, view='runs'):
    """How many moves that view's Trash lists (the home page's "Trash (N)"), from one read of the log: the moves that
    listing() has, without its per-item checks."""
    groups, back = _groups(_log(s))
    return sum(1 for _ in _listed(groups, back, view))


def pdfs_in_trash(s):
    """The sha256 of every original PDF in the Trash, not put back (#203: the home page's "New run of this PDF"), from one
    read of the log."""
    log_ = _log(s)
    back = _put_back_ids(log_)
    return {e['sha256'] for i, e in _with_ids(log_) if e['what'] == 'pdf' and RM.sha(e.get('sha256')) and i not in back}


def _rename(s, src, base):
    """src → the Trash, under base (then "base 2", "base 3"…, before a .pdf or .json extension); returns its name there."""
    T = trash_dir(s)
    os.makedirs(T, exist_ok=True)
    base = re.sub(r'[/\x00]', '-', base).strip() or 'moved'
    stem, ext = os.path.splitext(base)
    if ext.lower() not in ('.pdf', '.json'):
        stem, ext = base, ''  # a file keeps its extension: "ilokano 2.pdf" (review 10 L2)
    for n in range(1, 1000):
        name = base if n == 1 else f'{stem} {n}{ext}'
        dst = os.path.join(T, name)
        if os.path.lexists(dst):
            continue
        try:
            os.rename(src, dst)
        except OSError as e:
            if e.errno == errno.EXDEV:
                raise Refused(OTHER_DISK)
            if e.errno in (errno.EEXIST, errno.ENOTEMPTY):
                continue
            raise
        return name
    raise Refused('The Trash already holds too many items of this name. Empty the Trash, then try again.')


def _drop_home_cache(s):
    """After a move: the home list drops the moved folders by itself (it lists what is on disk), so its cache is kept
    and only refreshed in the background (U3: a whole rebuild took 3 s on 750 runs)."""
    HM.warm(s)


def _name_of(s, kind, key):
    """A run's or batch's plain name in run-names.json, for the log."""
    return NM.name_in(NM.table(NM._load(NM._p(s, 'run-names.json')), kind).get(key))


def _drop_name(s, kind, key):
    """That name out of run-names.json, once the move is logged. Best effort: the log has the name."""
    with contextlib.suppress(OSError), NM.locked(s):
        d = NM._load(NM._p(s, 'run-names.json'))
        names = NM.table(d, kind)
        if names.pop(key, None) is not None:
            NM._save(NM._p(s, 'run-names.json'), {**d, kind: names})


@contextlib.contextmanager
def _nothing_starts(s, why):
    """The last check, the renames, and the log's entry or the undoing of them, under the jobs' lock: no job is made or started before all of it is
    done. why(the jobs, _held(s)), both read here: a reason to refuse, or None. The last lock in the order: nothing in it may make or change a job,
    wait for another lock, or read or copy a PDF."""
    with jobs.locked(s['jobs']):
        reason = why(jobs.all_jobs(s['jobs']), _held(s))
        if reason:
            raise Refused(reason)
        yield


def _undone(x, pairs, stuck_words, stuck=()):
    """After an error, whatever moved goes back: pairs [(where it is now, where it was)], in the order they moved. Returns what to raise: the error
    itself, or, when something couldn't go back, a message that says so. stuck: the names of what the caller couldn't return."""
    stuck = list(stuck)
    for at, was in reversed(pairs):
        try:
            if os.path.lexists(was):
                raise FileExistsError(errno.EEXIST, 'its old place is taken', was)
            os.rename(at, was)
        except OSError:
            stuck.append(os.path.basename(at))
    return _stuck(x, stuck_words, stuck) if stuck else x


def _stuck(x, stuck_words, names):
    plainerrors.note("a move to or from the Trash failed and couldn't be undone", x)
    return Refused(stuck_words.format(why=plainerrors.because(x), names=_names(f'"{n}"' for n in names)))


def _not_moved(x):
    """The error of a move that was undone, in plain words."""
    if not isinstance(x, OSError):
        return x
    plainerrors.note('a move to the Trash failed and was undone', x)
    return Refused(
        f"The files couldn't be moved to the Trash{plainerrors.because(x)}. Nothing was moved. {plainerrors.again(x)}"
    )


# ------------------------------------------------------------------ what blocks a move
BEING_PROCESSED = 'It is being processed right now. Try again when it stops.'


def _held(s):
    """The jobs that can't be read and may be alive (webapp/jobholds.py), read once for several items."""
    return jobs.JH.Held(jobs.folder(s['jobs']))


def why_busy(s, run, R, al=None, summary_ok=False, held=None):
    """The plain reason this run can't be moved now, or None. al: the jobs as the caller read them; summary_ok (Put
    Back): a batch's summary job waiting to start doesn't count (it runs after, and reads the folders as they are then).
    held: _held(s) as the caller read it. A job that can't be read is never in al."""
    h = jobs.lock_holder(R) if R else None
    if h:
        return (
            'A review page is open for it. Close the review first.'
            if h[1] in ('reopen', 'ocr review')
            else BEING_PROCESSED
        )
    may_run = (held or _held(s)).message(run, 'moved')
    if may_run:
        return may_run.text
    for j in al if al is not None else jobs.all_jobs(s['jobs']):
        if not jobs.related(j['run'], run):
            continue
        if summary_ok and j['kind'] == 'summary' and j['status'] == 'queued':
            continue
        if j['status'] == 'running' and j['kind'] in jobs.PERSON:
            return 'A review page is open for it. Close the review first.'
        if j['status'] == 'running':
            return BEING_PROCESSED
        if j['status'] == 'queued':
            return 'It is waiting to start. Try again when it has run, or once it is stopped.'
        if j['status'] == 'needs-spend':  # #151: "Ask the AI again" left waiting by a restart has no "Dismiss"
            return (
                'It is waiting for a new estimate. Select '
                + ('"Get a new estimate"' if j['kind'] == 'ai-retry' else '"Dismiss"')
                + ' on its page first.'
            )
    if R and os.path.isfile(os.path.join(R, 'review.json')) and not os.path.isfile(os.path.join(R, 'record.json')):
        return (
            'Its review was just finished and its decisions are about to be applied. Try again when the apply is done.'
        )
    return None


def _shipped(R):
    try:
        return bool(REL.load(R)['shipped'])
    except (OSError, ValueError, KeyError):
        return False


@contextlib.contextmanager
def _locks(Rs):
    with contextlib.ExitStack() as st:
        for R in sorted({os.path.realpath(R) for R in Rs}):
            try:
                st.enter_context(runlock.record_lock(R, runlock.REQUEST_WAIT))
            except runlock.Busy:
                raise Refused(runlock.BUSY)
        yield


def _run_dir(s, run):
    """A run folder the home page lists: under the runs folder, no part starting with "." (runs/.app is the app's own),
    holding a run's own files (HM.is_run); else Refused."""
    parts = run.split('/')
    if any(not x or x.startswith('.') for x in parts):
        raise Refused('There is no such run.')
    base = os.path.realpath(s['runs'])
    R = base
    for x in parts:  # each part picked from the folder's own listing (CodeQL py/path-injection)
        R = config.entry(R, x)
        if R is None:
            raise Refused('There is no such run.')
    R = os.path.realpath(R)
    if not R.startswith(base + os.sep) or not os.path.isdir(R) or not HM.is_run(R):
        raise Refused('There is no such run.')
    return R


def _linked(R):
    """The runs whose dashboards name R (#98): the run it was made from by a hand edit, and its own edited copies whose
    folders are there. Read before the move: afterwards R's files are in the Trash."""
    from lib import editlinks as EL

    par = EL.parent(R, RM.record(os.path.join(R, 'record.json')) or None)
    return [x for x in ([par['run']] if par else []) + [c['run'] for c in EL.copies(R) if c['state'] != 'removed'] if x]


def _refresh_linked(Rs):
    """Each linked run's review.html (and its batch's summary.html) drawn again after a move, with every lock of the move
    released (the record lock is the last in the order): a copy moved to the Trash then reads "Its folder is no longer
    there" on its parent's page. Best effort: a note in the app's log, never a refused move."""
    if not Rs:
        return
    try:
        import report_html
    except Exception:
        return
    for P in sorted(set(Rs)):
        report_html.refresh_page(P, lambda m: None)


# ------------------------------------------------------------------ a single run
def plan_run(s, run):
    p = run.split('/')
    if len(p) != 2 or p[0] == 'batches':
        raise Refused('There is no such run.')
    R = _run_dir(s, run)
    row = HM.row_of(s, run, R)
    return {
        'what': 'run',
        'run': run,
        'name': NM.shown_run(s, run),
        'pdf': NM.book_name(s, row.get('sha'), row.get('file')) if row.get('sha') else row['book'],
        'file': row.get('file'),
        'shipped': _shipped(R),
        'words': [run_words(R)]
        + ([CONFIRM_OWN] if __import__('webapp.runs', fromlist=['x']).own_pdf(R) else [])
        + ([CONFIRM_SHIPPED] if _shipped(R) else []),
        'refused': why_busy(s, run, R),
    }


def move_run(s, run):
    mid = new_id()
    with _log_lock(s):
        pl = plan_run(s, run)
        if pl['refused']:
            raise Refused(pl['refused'])
        R = _run_dir(s, run)
        linked = _linked(R)
        entry = {
            'what': 'run',
            'move': mid,
            'run': run,
            'from': R,
            'name': _name_of(s, 'runs', run),
            'shipped': pl['shipped'],
            'pdf': pl['pdf'],
            'file': pl['file'],
        }
        with _locks([R]):
            with _nothing_starts(s, lambda al, held: why_busy(s, run, R, al, held=held)):
                moved = []
                try:
                    name = _rename(
                        s, R, f'{os.path.basename(os.path.dirname(R))} - {os.path.basename(R)}'
                    )  # the checked folder's own names
                    to = os.path.join(trash_dir(s), name)
                    moved.append((to, R))
                    log(s, {**entry, 'to': to, 'ino': _ino(to)})
                except Exception as x:
                    raise _not_moved(_undone(x, moved, STUCK_IN_TRASH)) from x
        _drop_name(s, 'runs', run)
    _drop_home_cache(s)
    _refresh_linked(linked)
    return {'moved': name, 'id': mid}


# ------------------------------------------------------------------ a batch, whole or in part
def _batch(s, label):
    from . import batches as BT

    if not label or label.startswith('.') or '/' in label:
        raise Refused('There is no such batch.')
    B = os.path.realpath(BT.folder(s, label))
    if not B.startswith(os.path.realpath(os.path.join(s['runs'], 'batches')) + os.sep) or not os.path.isdir(B):
        raise Refused('There is no such batch.')
    return B


def plan_batch(s, label, names=None):
    from . import batches as BT

    B = _batch(s, label)
    st = BT.state(s, label)
    books = {b['name']: b for b in st['books']}
    pick = (
        list(dict.fromkeys(names)) if names is not None else list(books)
    )  # [] is nothing selected, never the whole batch
    if not pick:
        raise Refused('Select one or more PDFs first.')
    bad = [n for n in pick if n not in books]
    if bad:
        raise Refused('A selected PDF is no longer in this batch. Reload the page.')
    shipped = [books[n]['book'] for n in pick if _shipped(os.path.join(B, n))]
    whole = set(pick) == set(books)
    if BT.saved(s, label):  # S7: never run, so its PDFs go back to the upload list
        if not whole:
            raise Refused('This batch hasn\'t started: take a PDF out with "Remove from batch" on its page.')
        return {
            'what': 'batch',
            'label': label,
            'name': NM.shown_run(s, f'batches/{label}'),
            'whole': True,
            'saved': True,
            'pdfs': [{'name': n, 'pdf': books[n]['book'], 'file': books[n]['file']} for n in pick],
            'words': [SAVED_BACK],
            'shipped': [],
            'refused': why_busy(s, f'batches/{label}', None),
        }
    held = _held(s)
    why = next((w for w in (why_busy(s, f'batches/{label}', None, held=held),) if w), None) or next(
        (
            f'"{books[n]["book"]}": ' + w[0].lower() + w[1:]
            for n in pick
            for w in [why_busy(s, f'batches/{label}/{n}', os.path.join(B, n), held=held)]
            if w
        ),
        None,
    )
    return {
        'what': 'batch',
        'label': label,
        'name': NM.shown_run(s, f'batches/{label}'),
        'whole': whole,
        'pdfs': [{'name': n, 'pdf': books[n]['book'], 'file': books[n]['file']} for n in pick],
        'words': (
            [batch_words([os.path.join(B, n) for n in pick], whole)]
            + (
                [
                    f'{len(shipped)} of them {"was" if len(shipped) == 1 else "were"} shipped. The record of what was shipped and who approved it goes with '
                    + ('it.' if len(shipped) == 1 else 'them.')
                ]
                if shipped
                else []
            )
        ),
        'shipped': shipped,
        'refused': why,
    }


def _batch_lock(s, label):
    """The batch's own lock, while its PDFs, its list and its record change: a start reads all of them before or after, never between."""
    from . import batches as BT

    _batch(s, label)  # refuses a label that is no batch's
    return BT.meta_lock(s, label)


def move_batch(s, label, names=None):
    refresh = []  # linked runs' pages, drawn again once every lock is released
    try:
        with _log_lock(s), _batch_lock(s, label):
            return _move_batch(s, label, names, new_id(), refresh)
    finally:
        _refresh_linked(refresh)


def _move_batch(s, label, names, mid, refresh):
    from . import batches as BT

    pl = plan_batch(s, label, names)
    if pl['refused']:
        raise Refused(pl['refused'])
    B = _batch(s, label)
    picked = [x['name'] for x in pl['pdfs']]
    linked = {n: _linked(os.path.join(B, n)) for n in picked if os.path.isdir(os.path.join(B, n))}
    move = _whole_batch if pl['whole'] else _some_of_batch
    r = move(s, B, label, pl, mid)
    if not pl['whole']:
        BT.summary_again(s, label)
    _drop_home_cache(s)
    refresh.extend(P for v in linked.values() for P in v)
    return r


def _busy_in(s, label, B, names, al, held):
    """why_busy() for the batch and then for each of these PDFs."""
    asked = [(f'batches/{label}', None), *((f'batches/{label}/{n}', os.path.join(B, n)) for n in names)]
    return next((w for run, R in asked for w in [why_busy(s, run, R, al, held=held)] if w), None)


def _whole_batch(s, B, label, pl, mid):
    from . import batches as BT

    picked, given = [x['name'] for x in pl['pdfs']], []
    uploads = BK._uploads_lock(s['uploads']) if pl.get('saved') else contextlib.nullcontext()
    with uploads, _locks([os.path.join(B, n) for n in picked if os.path.isdir(os.path.join(B, n))]):
        listed = BT.listed_already(s, label, B) if pl.get('saved') else set()  # it can read whole PDFs
        entry = {
            'what': 'batch',
            'move': mid,
            'label': label,
            'from': B,
            'name': _name_of(s, 'batches', label),
            'pdfs': picked,
            'books': pl['pdfs'],
            'saved': bool(pl.get('saved')),
            'cost_usd': round(sum(costs.actual(os.path.join(B, n))['usd'] or 0 for n in picked), 6),
            **({'cost_unreadable': True} if any(costs.unreadable(os.path.join(B, n)) for n in picked) else {}),
        }
        with _nothing_starts(s, lambda al, held: _busy_in(s, label, B, picked, al, held)):
            moved = []
            try:
                name = _rename(s, B, f'batch - {label}')
                to = os.path.join(trash_dir(s), name)
                moved.append((to, B))
                if pl.get('saved'):  # S7, 18-L1: back to the upload list only once the folder has moved
                    BT.give_back_all(s, label, to, given, listed)
                log(s, {**entry, 'to': to, 'ino': _ino(to), 'given_back': [x for _, x in given]})
            except Exception as x:
                left = BT.take_again(s, given)
                error = _undone(x, moved, STUCK_IN_TRASH)
                if left and error is x:
                    error = _stuck(x, STUCK_UPLOADS, left)
                raise _not_moved(error) from x
        BT.gave_back(given)
    _drop_name(s, 'batches', label)
    return {'moved': name, 'whole': True, 'id': mid}


def _cost_row(R, n, pdf):
    """What a PDF of a batch has cost, for the batch's trashed.json: read before it moves."""
    damaged_costs = damage.costs_reason(R)
    return {
        'name': n,
        'ino': _ino(R),
        'cost_usd': round(costs.actual(R)['usd'] or 0, 6),
        'not_known_usd': requestbudget.not_known(R),
        **({'cost_unreadable': True, 'cost_damage': damaged_costs, 'pdf': pdf} if damaged_costs else {}),
    }


def _pdf_out(s, B, label, n, pairs):
    """One PDF's folder to the Trash, with its files in the batch's folder. Each rename goes into pairs, for _undone()."""
    dst = os.path.join(trash_dir(s), _rename(s, os.path.join(B, n), f'batch - {label} - {n}'))
    pairs.append((dst, os.path.join(B, n)))
    side = os.path.join(dst, SIDE)
    os.makedirs(side, exist_ok=True)
    for f in sorted(os.listdir(B)):
        if f in (f'{n}.reply.txt', f'{n}.reply.txt.meta.json', f'{n}.log', f'{n}.estimate.log'):
            os.rename(os.path.join(B, f), os.path.join(side, f))
            pairs.append((os.path.join(side, f), os.path.join(B, f)))
    return dst


def _some_of_batch(s, B, label, pl, mid):
    """All or nothing (review 10 H1): every picked PDF's record lock up front (sorted, folders that exist), and every check again under them. Their
    costs go into the batch's trashed.json before anything moves (batches.count_trashed), so nothing that fails afterwards leaves a PDF out of what
    the batch has cost; then the folders, the log and the batch's records. An error returns the folders, and the files as they were; the costs stay
    written when a folder can't be returned. A picked PDF with no folder (its estimate failed before run_api.sh made one) has nothing to move: it is
    only taken out of the batch. What forget_books takes out of the batch's records is read first and logged with each PDF, for Put Back (#96)."""
    from . import batches as BT

    shown = {x['name']: x for x in pl['pdfs']}
    have = [n for n in sorted(shown) if os.path.isdir(os.path.join(B, n))]
    absent = [n for n in sorted(shown) if n not in have]
    files = BT.record_files(s, label)
    pairs, to = [], {}

    def busy(al, held):
        return _busy_in(s, label, B, shown, al, held)

    with _locks([os.path.join(B, n) for n in have]):
        failed = None
        try:
            with _nothing_starts(s, busy), AON.kept(*files):  # kept() returns the files before a job can start
                lines = BT.book_lines(s, label, list(shown))
                rows = {n: _cost_row(os.path.join(B, n), n, shown[n]['pdf']) for n in have}  # no job adds to them now
                if rows:
                    BT.count_trashed(s, label, list(rows.values()))
                try:
                    for n in have:
                        to[n] = _pdf_out(s, B, label, n, pairs)
                    went = have + absent
                    entries = [_pdf_entry(B, label, mid, shown[n], lines[n], rows.get(n), to.get(n)) for n in went]
                    with AON.kept(_log_path(s), *files):
                        log(s, *entries)
                        BT.forget_books(s, label, list(shown), list(rows.values()))
                except Exception as x:
                    error = _undone(x, pairs, STUCK_IN_TRASH)
                    for n in have:
                        with contextlib.suppress(OSError):
                            os.rmdir(os.path.join(B, n, SIDE))  # the move made it
                    if error is x:
                        raise  # nothing moved: trashed.json as it was
                    failed = error  # a folder is still in the Trash: its cost stays in trashed.json
        except OSError as x:
            raise _not_moved(x) from x
        if failed:
            raise failed
    return {'moved': have, 'forgotten': absent, 'whole': False, 'id': mid}


def _pdf_entry(B, label, mid, shown, lines, row, to):
    """The log's entry for one PDF of a batch; row and to: None for one with no folder."""
    where = (
        {
            'from': os.path.join(B, shown['name']),
            'to': to,
            'ino': _ino(to),
            'cost_usd': row['cost_usd'],
            **({'cost_unreadable': True} if row.get('cost_unreadable') else {}),
        }
        if to
        else {'from': None, 'to': None, 'note': 'no folder: taken out of the batch only'}
    )
    return {
        'what': 'batch-pdf',
        'move': mid,
        'label': label,
        'pdf': shown['name'],
        **where,
        'book': shown['pdf'],
        'file': shown['file'],
        'books': lines,
    }


# ------------------------------------------------------------------ a PDF added through "Upload a PDF"
def runs_using(s, sha):
    """Every run (single or in a batch) made from this content: [{run, name, date, status, R}]: a run whose records name
    it, and a run the app started from it that has no record yet (its jobs name it: an estimate in progress)."""
    rows = {r['run']: r for r in HM.index(s)['runs']}
    first = {}
    for j in jobs.all_jobs(s['jobs']):
        if j.get('book_sha') == sha and j['kind'] != 'batch':
            first.setdefault(j['run'], j.get('created'))
    out = []
    for run in sorted({r for r, x in rows.items() if x.get('sha') == sha} | set(first)):
        r = rows.get(run) or {'run': run, 'when': first.get(run), 'words': 'Not started'}
        out.append(
            {
                'run': run,
                'name': NM.shown_run(s, run) if run.startswith('batches/') else r.get('name') or NM.shown_run(s, run),
                'date': r.get('when'),
                'status': r.get('words'),
                'R': os.path.join(s['runs'], *run.split('/')),
            }
        )
    return out


def upload_still_needed(s, path, sha):
    """A run made before R17 that still needs this very upload, or None (Patrick, 2026-11-07: a new run takes its PDF into
    its own folder; when an older run still reads the upload, the new run gets a copy and the upload stays listed):
    an unfinished run whose job command names it (an estimate, a waiting "Start remediation", a first apply), an older
    batch's book list naming it for a PDF not finished, or a finished or waiting run that would find no other copy."""
    from . import runs as RN, batches as BT

    rp = os.path.realpath(path)
    for j in jobs.all_jobs(s['jobs']):
        R = jobs.run_dir(j, s['runs'])
        if (
            R
            and os.path.isdir(R)
            and any(jobs.path_in(a, path) for a in j.get('argv') or [])
            and not os.path.isfile(os.path.join(R, 'record.json'))
        ):
            return j['run']  # a run moved to the Trash (its folder gone) needs nothing
    BD = os.path.join(s['jobs'], 'batches')
    try:
        lists = sorted(f for f in os.listdir(BD) if f.endswith('.books.txt'))
    except OSError:
        lists = []
    for f in lists:
        label = f[: -len('.books.txt')]
        try:
            lines = open(os.path.join(BD, f), encoding='utf-8', errors='surrogateescape').read().splitlines()
        except OSError:
            continue
        for line in lines:
            if line.startswith('#') or ' ' not in line:
                continue
            name, p = line.split(' ', 1)
            bd = os.path.join(
                BT.folder(s, label), name
            )  # a batch moved to the Trash leaves its book list: its folder is gone
            if os.path.realpath(p) == rp and os.path.isdir(bd) and not os.path.isfile(os.path.join(bd, 'record.json')):
                return f'batches/{label}/{name}'
    for u in runs_using(s, sha):
        R = u['R']
        if RN.own_pdf(R):
            continue
        rec = RN.load(os.path.join(R, 'record.json'))
        if rec and not RM.damaged(R):
            i = RN.input_of(R, rec)
            if (i['kind'] == 'path' and os.path.realpath(i['path']) == rp or i['kind'] == 'find') and not _other_copy(
                s, sha, path
            ):
                return u['run']
        elif (RN.waiting(R) or RM.damaged(R)) and not _other_copy(s, sha, path):
            return u['run']
    return None


def _other_copy(s, sha, path):
    """Another file with the same content in samples/ or uploads/ (the app finds an original by sha256)."""
    others = [
        p for p in BK.pdfs_in(s['samples']) + BK.pdfs_in(s['uploads']) if os.path.realpath(p) != os.path.realpath(path)
    ]
    return any(h == sha for h in BK.hashes(s, others).values())


def effect(s, u, sha, path):
    """What moving this PDF changes for one run, in a sentence (Patrick, 2026-11-07: never claim "Review again" fails for
    a run that kept its own copy): a finished run needs the original only when it has no intake copy and its review
    doesn't read another file (runs.input_of: a tagged PDF's review reads the original itself, review 12 M2);
    a run waiting for its first apply always needs one; a run before its result needs the very file it was started from."""
    from . import runs as RN

    R = u['R']
    rec = RN.load(os.path.join(R, 'record.json'))
    if rec and not RM.damaged(R):
        i = RN.input_of(R, rec)
        if i['kind'] == 'copy':
            return STILL_WORKS
        if i['kind'] == 'path' and os.path.realpath(i['path']) != os.path.realpath(path):
            return STILL_ELSEWHERE
        if i['kind'] == 'lost':
            return ALREADY_LOST  # review 12 N2: putting the PDF back wouldn't help these two
        if i['kind'] == 'unknown':
            return ALREADY_UNKNOWN
        # Its review reads this very file (review 12 M2: a tagged PDF's basis names the original itself), or finds the
        # original by sha256: it needs this PDF unless another file with the same content is in the app's folders.
        return (
            STILL_WORKS.replace('the run kept its own copy', "another copy of the PDF is in the app's folders")
            if _other_copy(s, sha, path)
            else NEEDS_BACK
        )
    if RN.waiting(R):
        return (
            APPLY_NEEDS
            if not _other_copy(s, sha, path)
            else STILL_WORKS.replace(
                '"Review again" still works: the run kept its own copy',
                "Applying its reviewed decisions still works: another copy of the PDF is in the app's folders",
            )
        )
    return GO_ON_NEEDS


def jobs_reading(s, path, al=None):
    """A running or queued job whose command names this file (an estimate, a run or a batch reading it), or None. al: the jobs as the caller read
    them."""
    return next(
        (
            j
            for j in (jobs.all_jobs(s['jobs']) if al is None else al)
            if j['status'] in jobs.ACTIVE and any(jobs.path_in(a, path) for a in j.get('argv') or [])
        ),
        None,
    )


def _used_by(s, sha):
    """The runs that a move of this PDF affects: one with its own PDF isn't touched by it (R17)."""
    from . import runs as RN

    return [u for u in runs_using(s, sha) if not RN.own_pdf(u['R'])]


def _pdf_busy(s, key, path, used, al, held):
    """The plain reason this uploaded PDF can't be moved now, or None. used: _used_by()."""
    for u in used:
        why = why_busy(s, u['run'], u['R'], al, held=held)
        if why:
            return f'The run "{u["name"]}": ' + why[0].lower() + why[1:]
    if jobs_reading(s, path, al):
        return 'It is being read by a job right now. Try again when the job has stopped.'
    about = held.about(lambda text: text == key or jobs.path_in(text, path), 'moved')
    return about.text if about else None


def plan_pdf(s, key):
    b = BK.by_key(s, key)
    if not b:
        raise Refused("This PDF's file has changed or is gone. Reload the page.")
    U = os.path.realpath(s['uploads'])
    if not os.path.realpath(b['path']).startswith(U + os.sep):
        raise Refused('Only a PDF added through "Upload a PDF" can be moved from here.')
    used = _used_by(s, key)
    why = _pdf_busy(s, key, b['path'], used, jobs.all_jobs(s['jobs']), _held(s))
    from lib import dates as D

    return {
        'what': 'pdf',
        'key': key,
        'pdf': b['name'],
        'file': b['file'],
        'runs': [
            {
                'name': u['name'],
                'date': D.day(u['date']) if u['date'] else 'date not recorded',
                'status': u['status'],
                'effect': effect(s, u, key, b['path']),
            }
            for u in used
        ],
        'words': [CONFIRM_USED] if used else [],
        'refused': why,
    }


def plan_pdfs(s, keys):
    """The PDFs ticked in the PDF list (Patrick, 2026-12-23): each one's own plan; one that can't be moved refuses them all,
    named when there are several."""
    keys = list(dict.fromkeys(keys))
    if not keys:
        raise Refused('Select one or more PDFs first.')
    if len(keys) > 1 and not all(BK.by_key(s, k) for k in keys):
        raise Refused('The file of a selected PDF has changed or is gone. Reload the page.')
    pls = [plan_pdf(s, k) for k in keys]
    return {
        'what': 'pdfs',
        'pdfs': pls,
        'words': [CONFIRM_USED] if any(p['runs'] for p in pls) else [],
        'refused': next((_of(pls, p['pdf'], p['refused']) for p in pls if p['refused']), None),
    }


def _of(several, name, why):
    """A reason that holds for one PDF of a move, with its name when the move has several."""
    return why if len(several) == 1 else f'"{name}": ' + why[0].lower() + why[1:]


def move_pdf(s, key):
    r = move_pdfs(s, [key])
    return {'moved': r['moved'][0], 'id': r['id']}


def move_pdfs(s, keys):
    """One move, one id (one "Undo"), an entry in the log per PDF. All or nothing: an error halfway, or in writing the log,
    returns those moved."""
    mid, T, done = new_id(), trash_dir(s), []  # done: (its plan, its old path, its place in the Trash, its note's)
    pairs = []
    with _log_lock(s):
        with BK._uploads_lock(s['uploads']):
            pl = plan_pdfs(s, keys)
            if pl['refused']:
                raise Refused(pl['refused'])
            paths = [BK.by_key(s, p['key'])['path'] for p in pl['pdfs']]
            asked = [(p, path, _used_by(s, p['key'])) for p, path in zip(pl['pdfs'], paths)]

            def busy(al, held):
                whys = ((p, _pdf_busy(s, p['key'], path, used, al, held)) for p, path, used in asked)
                return next((_of(asked, p['pdf'], why) for p, why in whys if why), None)

            with _nothing_starts(s, busy):
                try:
                    for p, path in zip(pl['pdfs'], paths):
                        name = _rename(s, path, os.path.basename(path))
                        done.append([p, path, os.path.join(T, name), None])
                        pairs.append((done[-1][2], path))
                        note = path[:-4] + '.json'  # its note from "Upload a PDF" goes with it
                        if os.path.isfile(note):
                            its = name[:-4] + '.json' if name.lower().endswith('.pdf') else name + '.json'
                            done[-1][3] = os.path.join(T, _rename(s, note, its))
                            pairs.append((done[-1][3], note))
                    log(
                        s,
                        *(
                            {
                                'what': 'pdf',
                                'move': mid,
                                'sha256': p['key'],
                                'file': os.path.basename(path),
                                'name': p['pdf'],
                                'from': path,
                                'to': to,
                                'ino': _ino(to),
                                'note_to': noted,
                                'runs': [r['name'] for r in p['runs']],
                            }
                            for p, path, to, noted in done
                        ),
                    )
                except Exception as x:
                    raise _not_moved(_undone(x, pairs, STUCK_IN_TRASH)) from x
        for _, path, to, _ in done:
            BK._seed(s, path, to)  # its sha256 stays known in the Trash: Recover checks it without a second read
    _drop_home_cache(s)
    return {'moved': [os.path.basename(to) for _, _, to, _ in done], 'id': mid}


# ------------------------------------------------------------------ the Trash view and Put Back (#96)
KIND = {'run': 'run', 'batch': 'batch', 'batch-pdf': 'batch-pdfs', 'pdf': 'pdf'}
SHOWN = 3  # PDFs named in a row or a message; the rest counted
BUSY_NAME = 'A job of the app uses its old name right now. Try again when it has stopped.'


def _with_ids(log_):
    """[(move id, entry)] for every move in the log, in its order. An entry logged before #96 has no id: its own is
    "log-<index>" (the log is only ever added to, so it stays the same), and the PDFs of one partial batch move logged
    then share the first one's (same batch, same second)."""
    out, first = [], {}
    for i, e in enumerate(log_):
        if not isinstance(e, dict) or not isinstance(e.get('what'), str) or e['what'] not in KIND:
            continue
        mid = e.get('move')
        if not (isinstance(mid, str) and ID.fullmatch(mid)):
            mid = (
                first.setdefault((str(e.get('label')), str(e.get('at'))), f'log-{i}')
                if e.get('what') == 'batch-pdf'
                else f'log-{i}'
            )
        out.append((mid, e))
    return out


def _put_back_ids(log_):
    return {
        e['move']
        for e in log_
        if isinstance(e, dict) and e.get('what') == 'put-back' and isinstance(e.get('move'), str)
    }


def _groups(log_):
    """({move id: [its entries]} in the log's order, the ids put back)."""
    g = {}
    for mid, e in _with_ids(log_):
        g.setdefault(mid, []).append(e)
    return g, _put_back_ids(log_)


def _readable(e):
    """Whether the view can show this entry of the log: a damaged one, with something else where a text or a list belongs, is left out (it stays in
    the log)."""
    texts = all(
        e.get(k) is None or isinstance(e[k], str) for k in ('label', 'run', 'from', 'to', 'pdf', 'file', 'sha256')
    )
    return texts and isinstance(e.get('pdfs') or [], list)


def _listed(groups, back, view=None):
    """(the move's position, its id, its kind, its entries) for every move that the Trash lists: known, readable and not put back. The one rule for
    count() and listing(), so that "Trash (N)" is the number of rows."""
    for k, (mid, es) in enumerate(groups.items()):
        what = KIND[es[0]['what']]
        if mid not in back and (not view or what in VIEW_KINDS[view]) and all(_readable(e) for e in es):
            yield k, mid, what, es


def _norm(p):
    return os.path.normpath(p) if isinstance(p, str) and p else None


def _names(xs):
    """ "A", "A and B", "A, B and C", "A, B, C and 2 more"."""
    xs = [str(x) for x in xs]
    if len(xs) > SHOWN:
        return ', '.join(xs[:SHOWN]) + f' and {len(xs) - SHOWN} more'
    return ' and '.join(xs) if len(xs) < 3 else ', '.join(xs[:-1]) + ' and ' + xs[-1]


def _folder_book(nm, R):
    """(book name, source file) from a run folder's own records (a run moved before #96 logged neither)."""
    held = []
    for path, key in (
        (os.path.join(R, 'record.json'), 'document'),
        (os.path.join(R, '_intake', 'intake.json'), 'original'),
    ):
        rec = _load(path)
        part = rec.get(key) if isinstance(rec, dict) else None
        held.append(part if isinstance(part, dict) else {})
    f, sha = (next((x[k] for x in held if x.get(k) and isinstance(x[k], str)), None) for k in ('file', 'sha256'))
    f = f or ''
    return (nm.book_name(sha, f) if sha or f else None), (BK.shown_file(f) if f else '')


def _batch_name(nm, label, groups):
    """A batch's plain name: run-names.json's, else the one a later move of the whole batch took into the log, else its label."""
    n = nm.batch_name(label)
    if n:
        return n
    for es in reversed(list(groups.values())):
        e = es[0]
        if e.get('what') == 'batch' and e.get('label') == label and e.get('name'):
            return e['name']
    return label


def _shown(s, what, es, nm, groups):
    """The view's words for one move: {name, kind, book, file, came_from, names}."""
    e = es[0]
    if what == 'run':
        book, file = (e.get('pdf'), e.get('file') or '') if e.get('pdf') else _folder_book(nm, e.get('to') or '')
        return {
            'name': e.get('name') or str(e.get('run') or '').split('/')[-1],
            'kind': 'Single Run',
            'book': book,
            'file': file,
            'came_from': 'Single Runs',
            'names': None,
        }
    if what == 'batch':
        n = len(e.get('pdfs') or [])
        return {
            'name': e.get('name') or e.get('label'),
            'kind': f'Batch · {n} PDF{"" if n == 1 else "s"}'
            + (' · never run: its PDFs went back to the upload list' if e.get('saved') else ''),
            'book': None,
            'file': '',
            'came_from': 'Batches',
            'names': None,
        }
    if what == 'batch-pdfs':
        bs = [x.get('book') or _folder_book(nm, x.get('to') or '')[0] or x.get('pdf') for x in es]
        return {
            'name': _names(bs),
            'kind': 'PDF from a Batch' if len(es) == 1 else f'{len(es)} PDFs from a Batch',
            'book': None,
            'file': ', '.join(BK.shown_file(x['file']) for x in es[:SHOWN] if x.get('file'))
            if len(es) <= SHOWN
            else '',
            'came_from': f'The Batch "{_batch_name(nm, e.get("label") or "", groups)}"',
            'names': bs,
        }
    bs = [x.get('name') or nm.book_name(x.get('sha256'), x.get('file') or '') for x in es]
    return {
        'name': _names(bs),
        'kind': 'Uploaded PDF' if len(es) == 1 else f'{len(es)} Uploaded PDFs',
        'book': None,
        'file': ', '.join(BK.shown_file(x.get('file') or '') for x in es) if len(es) <= SHOWN else '',
        'came_from': 'The Upload List',
        'names': bs,
    }


def _later(groups):
    """to → the position of the last move that names it, so a move logged before inodes were kept (#96) is known to
    have lost its name in the Trash to a later one."""
    at = {}
    for k, es in enumerate(groups.values()):
        for e in es:
            if _norm(e.get('to')):
                at[_norm(e['to'])] = k
    return at


def _in_trash(s, e, k, later):
    """Why this entry's item isn't in the Trash as it was moved, or None."""
    to = _norm(e.get('to'))
    if not to or os.path.realpath(os.path.dirname(to)) != os.path.realpath(trash_dir(s)) or not os.path.lexists(to):
        return EMPTIED
    if e.get('ino') is not None:
        return OTHER_ITEM if _ino(to) != e['ino'] else None
    return OTHER_ITEM if later.get(to, k) > k else None


def _why(s, what, es, k, later, al, nm, groups, held):
    """Why this move can't be put back now, in plain words, or None. Cheap: no PDF is read (Put Back reads a PDF's
    sha256 again, under the lock). held: _held(s)."""
    from . import batches as BT

    e = es[0]
    runs = os.path.realpath(s['runs'])
    if what in ('run', 'batch'):
        parts = ['batches', str(e.get('label') or '')] if what == 'batch' else str(e.get('run') or '').split('/')
        if (
            len(parts) != 2
            or any(not x or x.startswith('.') or '/' in x for x in parts)
            or (what == 'run' and parts[0] == 'batches')
        ):
            return ELSEWHERE
        dest = os.path.join(runs, *parts)
        if _norm(e.get('from')) != dest:
            return ELSEWHERE
        why = _in_trash(s, e, k, later)
        if why:
            return why
        if os.path.lexists(dest):
            return TAKEN_RUN if what == 'run' else TAKEN_BATCH
        may_run = held.message('/'.join(parts), 'recovered')
        if may_run:
            return may_run.text
        if why_busy(s, '/'.join(parts), None, al, held=held):
            return BUSY_NAME
        if what == 'batch' and e.get('saved'):
            kept = BT.meta_path(s, parts[1])
            if SF.batch_damaged(kept):
                why = damage.the_file(damage.file_reason(kept) or damage.INVALID)
                return (
                    f"The saved details of this batch are damaged: {why}. {damage.CAUSE} It can't be recovered. "
                    'Its PDFs are in the upload list: to continue, start a new batch with them.'
                )
            listed = {b['key'] for b in BK.listing(s, nm)}
            for b in SF.batch(BT.meta_path(s, parts[1])).get('books') or []:
                if b.get('key') not in listed:
                    return (
                        f'Its PDF "{b.get("book") or b.get("name")}" is no longer in the upload list, so the batch can\'t be recovered. '
                        'Recover that PDF, or upload it again with "Choose PDFs", then try again.'
                    )
        return None
    if what == 'batch-pdfs':
        label = str(e.get('label') or '')
        if not label or label.startswith('.') or '/' in label:
            return ELSEWHERE
        B = os.path.join(runs, 'batches', label)
        if any(not isinstance(x.get('books'), dict) for x in es):
            return OLD_LOG
        if not os.path.isdir(B):
            return "Its batch isn't in My Workspace now (it may be in the Trash): recover the batch first."
        for x in es:
            if not x.get('to'):
                continue  # a PDF that had no folder: only its lines come back
            if _norm(x.get('from')) != os.path.join(B, str(x.get('pdf') or '')) or '/' in str(x.get('pdf') or ''):
                return ELSEWHERE
            why = _in_trash(s, x, k, later)
            if why:
                return why
            if os.path.lexists(x['from']):
                return TAKEN_PDF
            try:
                side = os.listdir(os.path.join(x['to'], '_batch-files'))
            except OSError:
                side = []
            if any(os.path.lexists(os.path.join(B, f)) for f in side):
                return TAKEN_PDF
        w = why_busy(s, f'batches/{label}', None, al, summary_ok=True, held=held)
        if w:
            return f'The batch "{_batch_name(nm, label, groups)}" is busy: ' + w[0].lower() + w[1:]
        return None
    U = os.path.realpath(s['uploads'])
    listed = None
    for e in es:
        src = _norm(e.get('from'))
        d = os.path.realpath(os.path.dirname(src)) if src else None
        if not d or not (d == U or d.startswith(U + os.sep)):
            return ELSEWHERE
        why = _in_trash(s, e, k, later) or (TAKEN_FILE if os.path.lexists(src) else None)
        if not why:
            if listed is None:
                listed = {b['key']: b['name'] for b in BK.listing(s, nm)}
            why = _same_listed(listed, e)
        if why:
            return _of(es, e.get('name') or e.get('file'), why)
    return None


def _same_listed(listed, e):
    n = listed.get(e.get('sha256'))
    return (
        f'The same PDF is in the upload list already, as "{n}", so this copy stays in the Trash.'
        if n is not None
        else None
    )


def listing(s, nm=None, q='', view=None):
    """The Trash view (#96): every move not put back, newest first, each {id, what, name, kind, book, file, came_from, at,
    why} (why: None when "Recover" is offered, else the reason in plain words). q: only the items whose words hold it.
    view: 'runs' or 'batches', only that view's kinds (VIEW_KINDS). A move whose item was emptied from the Trash stays
    listed, saying so."""
    nm = nm or NM.snapshot(s)
    groups, back = _groups(_log(s))
    later, al, held, out = _later(groups), nm.jobs(), _held(s), []
    for k, mid, what, es in _listed(groups, back, view):
        try:
            it = {
                'id': mid,
                'what': what,
                'at': es[0].get('at'),
                **_shown(s, what, es, nm, groups),
                'why': _why(s, what, es, k, later, al, nm, groups, held),
            }
        except Exception:
            continue  # an entry the log can't explain is left out, never fails the page
        out.append(it)
    out.reverse()
    ql = (q or '').strip().casefold()
    if ql:
        out = [
            x
            for x in out
            if any(ql in str(x.get(f) or '').casefold() for f in ('name', 'kind', 'book', 'file', 'came_from'))
        ]
    return out


def can_undo(s, mid):
    """The message after a move offers "Undo" (#96) while that move is in the log and not put back."""
    if not isinstance(mid, str) or not ID.fullmatch(mid):
        return False
    groups, back = _groups(_log(s))
    return mid in groups and mid not in back


def _rename_back(src, dst):
    """One item from the Trash to its old place (never over anything: the place was checked free under the lock)."""
    if os.path.lexists(dst):
        raise Refused("Something now has its old name, so it can't be recovered.")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.rename(src, dst)
    except OSError as e:
        if e.errno == errno.EXDEV:
            raise Refused(OTHER_DISK.replace('moved there', 'recovered from there'))
        raise


def _restore_name(s, kind, key, name):
    """The plain name the move took into the log, back in run-names.json, unless a name was given meanwhile. Best effort: the item is back already."""
    if not name:
        return
    with contextlib.suppress(OSError), NM.locked(s):
        d = NM._load(NM._p(s, 'run-names.json'))
        names = NM.table(d, kind)
        if not NM.name_in(names.get(key)):
            names[key] = {'name': name, 'at': NM.now()}
            NM._save(NM._p(s, 'run-names.json'), {**d, kind: names})


def _name_free(s, run, summary_ok=False):
    """_nothing_starts() for a place that something comes back to: no job uses its name."""

    def why(al, held):
        return BUSY_NAME if why_busy(s, run, None, al, summary_ok, held) else None

    return _nothing_starts(s, why)


def _back_run(s, es, refresh, record):
    e = es[0]
    dest = _norm(e['from'])
    with _name_free(s, e['run']):
        _rename_back(e['to'], dest)
        try:
            record({'to': dest})
        except Exception as x:
            raise _undone(x, [(dest, e['to'])], STUCK_BACK) from x
    _restore_name(s, 'runs', e['run'], e.get('name'))
    refresh.extend(_linked(dest))


def _take_saved(s, label, folder, dest, taken):
    """A saved batch's PDFs from the upload list into its folder, which is still in the Trash: this can read or copy large PDFs, and nothing uses the
    folder there. dest: the batch's own place. taken gets (its path now, 'moved' | 'copied', where it was listed) for each."""
    from . import batches as BT, newrun as NR

    listed = {}  # the book list names each PDF's own path: <batch>/<name>/source/<file>
    if os.path.isfile(BT.list_path(s, label)):
        with open(BT.list_path(s, label), encoding='utf-8', errors='surrogateescape') as lines:
            for line in lines:
                if not line.startswith('#') and ' ' in line:
                    listed[line.split(' ', 1)[0]] = line.rstrip('\n').split(' ', 1)[1]
    for b in SF.batch(BT.meta_path(s, label)).get('books') or []:
        book = BK.by_key(s, b.get('key'))
        if not book:
            raise Refused(
                f'Its PDF "{b.get("book") or b.get("name")}" is no longer in the upload list, so the batch can\'t be recovered.'
            )
        p, mode = NR.take_pdf(s, book, os.path.join(folder, b['name']))
        taken.append((p, mode, book['path']))
        own = _norm(listed.get(b['name']))  # given back under a numbered name ("bk-2.pdf"): its own name again,
        want = os.path.join(folder, os.path.relpath(own, dest)) if own else None  # so the book list finds it
        if (
            want
            and want != p
            and not os.path.lexists(want)
            and os.path.realpath(os.path.dirname(want)) == os.path.realpath(os.path.dirname(p))
        ):
            os.rename(p, want)
            taken[-1] = (want, mode, book['path'])
            BK._seed(s, p, want)
            if os.path.isfile(p[:-4] + '.json') and not os.path.lexists(want[:-4] + '.json'):
                os.rename(p[:-4] + '.json', want[:-4] + '.json')


def _back_batch(s, es, refresh, record):
    """A whole batch. A saved one (S7) first takes its PDFs back from the upload list into their folders as New Batch took them
    (newrun.take_pdf: moved, or copied when an older run still reads the upload); any failure returns the folder to the Trash under its name, and
    then gives them back."""
    from . import newrun as NR

    e = es[0]
    label, folder, dest = e['label'], e['to'], _norm(e['from'])
    taken = []

    def at(p, base):
        return os.path.join(base, os.path.relpath(p, folder))

    try:
        if e.get('saved'):
            _take_saved(s, label, folder, dest, taken)
        with _name_free(s, f'batches/{label}'):
            _rename_back(folder, dest)
            try:
                record({'to': dest, 'taken': [at(p, dest) for p, _, _ in taken]})
            except Exception as x:
                raise _undone(x, [(dest, folder)], STUCK_BACK) from x
    except Exception as x:
        stuck = not os.path.lexists(folder)  # it couldn't be returned to the Trash, and x says so
        now_at = [(at(p, dest) if stuck else p, mode, orig) for p, mode, orig in taken]
        for p, mode, orig in reversed(now_at):
            NR.give_back(s, p, mode, orig)
        for source in glob.glob(os.path.join(glob.escape(dest if stuck else folder), '*', 'source')):
            with contextlib.suppress(OSError):
                os.rmdir(source)  # made for a PDF that couldn't be taken
        kept = [os.path.basename(p) for p, mode, _ in now_at if mode == 'moved' and os.path.lexists(p)]
        if kept and not stuck:
            raise _stuck(x, STUCK_BACK, kept) from x
        raise (Refused(str(x)) if isinstance(x, ValueError) else x) from x.__cause__
    for p, _, _ in taken:
        BK._seed(s, p, at(p, dest))
    _restore_name(s, 'batches', label, e.get('name'))
    try:
        subs = sorted(x.name for x in os.scandir(dest) if x.is_dir() and not x.name.startswith('.'))
    except OSError:
        subs = []
    refresh.extend(P for n in subs for P in _linked(os.path.join(dest, n)))


def _back_pdfs(s, es, refresh, record):
    """PDFs of a partial batch move: each folder back into the batch, its files from _batch-files back beside it, then the
    batch's records (batches.restore_books). An error halfway puts every one moved back into the Trash as it was."""
    from . import batches as BT

    label = es[0]['label']
    B = BT.folder(s, label)
    places = [(x['to'], _norm(x['from'])) for x in es if x.get('to')]
    pairs = []
    with _name_free(s, f'batches/{label}', summary_ok=True):
        try:
            for src, dst in places:
                _rename_back(src, dst)
                pairs.append((dst, src))
                side = os.path.join(dst, SIDE)
                for f in sorted(os.listdir(side)) if os.path.isdir(side) else []:
                    if os.path.lexists(os.path.join(B, f)):
                        raise Refused(TAKEN_PDF)
                    os.rename(os.path.join(side, f), os.path.join(B, f))
                    pairs.append((os.path.join(B, f), os.path.join(side, f)))
            with AON.kept(_log_path(s), *BT.record_files(s, label)):
                BT.restore_books(s, label, {x['pdf']: x['books'] for x in es})
                record({'pdfs': [x['pdf'] for x in es]})
        except Exception as x:
            raise _undone(x, pairs, STUCK_BACK) from x
    for _, dst in places:
        with contextlib.suppress(OSError):
            os.rmdir(os.path.join(dst, SIDE))  # empty: the move made it
    BT.summary_again(s, label)
    refresh.extend(P for _, dst in places for P in _linked(dst))


def _back_pdf(s, es, refresh, record):
    """Each uploaded PDF of the move back into the upload list under its old file name, with its note when the note is its
    own. An error halfway puts every one moved back into the Trash as it was."""
    done = []  # (its old place, where it was in the Trash)
    with BK._uploads_lock(s['uploads']):
        listed = {b['key']: b['name'] for b in BK.listing(s)}
        shas = BK.hashes(s, [e['to'] for e in es])
        for e in es:
            why = _same_listed(listed, e) or (CHANGED if shas.get(e['to']) != e.get('sha256') else None)
            if why:
                raise Refused(_of(es, e.get('name') or e.get('file'), why))
        with jobs.locked(s['jobs']):  # a run made before each had its own PDF reads the upload
            try:
                for e in es:
                    src, dest = e['to'], _norm(e['from'])
                    _rename_back(src, dest)
                    done.append((dest, src))
                record({'to': done[0][0]} if len(done) == 1 else {'pdfs': [e.get('file') for e in es]})
            except Exception as x:
                raise _undone(x, done, STUCK_BACK) from x
        for e, (dest, src) in zip(es, done):
            BK._seed(s, src, dest)
            nt, note = e.get('note_to'), dest[:-4] + '.json'
            if (
                nt
                and os.path.isfile(nt)
                and not os.path.lexists(note)
                and RM.record(nt).get('sha256') in (None, e.get('sha256'))
            ):
                try:
                    os.rename(nt, note)
                except OSError:
                    pass  # the note is a convenience: the PDF itself is what counts


def _lock_of(s, what, es):
    from . import batches as BT

    label = es[0].get('label')
    if (
        what not in ('batch', 'batch-pdfs') or not label or label.startswith('.') or '/' in label
    ):  # _why refuses such a label
        return contextlib.nullcontext()
    return BT.meta_lock(s, label)


def put_back(s, mid):
    """Put Back (and the message's Undo) of the move named by its id, all or nothing, every check made again under the
    lock. Returns {put_back: the name shown, what, id, names}; raises Refused with the reason, changing nothing."""
    mid = str(mid or '')
    if not ID.fullmatch(mid):
        raise Refused(NO_SUCH)
    refresh = []
    try:
        with _log_lock(s):
            groups, back = _groups(_log(s))
            if mid in back:
                raise Refused(DONE)
            es = groups.get(mid)
            what = KIND.get(es[0].get('what')) if es else None
            if not what or not all(_readable(e) for e in es):
                raise Refused(NO_SUCH)
            nm = NM.snapshot(s)
            k = list(groups).index(mid)
            with _lock_of(s, what, es):
                why = _why(s, what, es, k, _later(groups), jobs.all_jobs(s['jobs']), nm, groups, _held(s))
                if why:
                    raise Refused(why)
                shown = _shown(s, what, es, nm, groups)
                back = {'run': _back_run, 'batch': _back_batch, 'batch-pdfs': _back_pdfs, 'pdf': _back_pdf}[what]
                try:
                    back(s, es, refresh, lambda done: log(s, {'what': 'put-back', 'move': mid, 'kind': what, **done}))
                except OSError as x:
                    plainerrors.note('a recovery from the Trash failed and was undone', x)
                    raise Refused(
                        f"The files couldn't be recovered{plainerrors.because(x)}. Nothing was changed. {plainerrors.again(x)}"
                    ) from x
    finally:
        _refresh_linked(refresh)
    _drop_home_cache(s)
    return {'put_back': shown['name'], 'what': what, 'id': mid, 'names': shown.get('names') or [shown['name']]}
