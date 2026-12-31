"""webapp/jobs.py: the app's jobs, kept on disk only, so a stopped and restarted app loses nothing.

    <jobs>/jobs/<id>.json   kind, run, argv, the child's full environment, status, times, exit, pid/pgid, then, paid
    <jobs>/jobs/<id>.log    the command's own output (the command writes straight into it: no pipe through the app)
    <jobs>/dispatch.lock    flock around every read-modify-write of the job files, so two app servers on one jobs
                            folder count and claim under one lock (max_jobs holds across both)

Status: queued → running → done | failed (exit ≠ 0) | interrupted (the whole process group is gone without an exit
recorded: a reboot, or a kill). A paid job still queued when the app starts goes to needs-spend: a paid call never
starts from a click made before a restart. A needs-spend job ends as superseded when a new estimate (or "Dismiss") is
made for its run (03 §1), so a restart never leaves a run blocked.

The paid path (#45, 03 §2), enforced in create(), the one place jobs are made: AUTO (send without asking) only in a
spend or batch job that is paid and carries the estimate's fingerprint; paid only for
those kinds; and never as a `then` (a paid job always comes from its own Spend click; tick() refuses an older file's).

Runs are related (one blocks the other) when they are the same run or one is inside the other: a batch
(batches/<label>) and its books (batches/<label>/<name>), in busy() and in tick(). Every counted job takes one place of
max_jobs (3: up to three single runs at once), except a batch's estimates, which take up to batch_estimate_jobs places
of their own (10, R12 of Patrick's test 2026-11-07; split from batch_jobs by #87); a batch runs alone, with its own batch_jobs books at a time: it starts
only when no counted job runs, and nothing counted starts while it runs (D1, Patrick 2026-11-06). Jobs start oldest
first, so nothing is passed over: a queued batch holds every newer job behind it until the runs before it end. Not
queued: "Review again"'s apply, which runs inside its own review process after "Finish review" (accepted, 08 D1).

Each job runs under webapp/jobrun.py, started in a new session (its own process group), so Ctrl+C on the app does not
reach it. Liveness is the process group: os.killpg(pgid, 0), and a process in that group whose command line is the
wrapper or the job's own script (a reused process-group id is not mistaken for the job).
"""

import os, sys, json, fcntl, signal, datetime, subprocess, contextlib
from . import (
    allornone as AON,
    logs,
    config,
    jobholds as JH,
    runmeta as RM,
    savedfiles as SF,
    sharedmoney as SM,
    stillapproved,
)
from .jobholds import PAID_KINDS, related
from lib import costs, damage, dates as D, plainerrors, savedreply

ACTIVE = ('queued', 'running')


def can_change(j):
    """Can this job's status still change? Queued, running and needs-spend can; an interrupted one only while it may be
    alive after all (no exit recorded and a process group: tick's fix-up, or its wrapper's own end), so jobs interrupted for
    good (the app stopped, the machine restarted) drop out of the home page's check (review 04 L-B)."""
    st = j.get('status')
    return st in ('queued', 'running', 'needs-spend') or (
        st == 'interrupted' and j.get('exit') is None and bool(j.get('pgid'))
    )


# the jobs of one PDF that send, or write a new estimate over its files: never while a part of what it has cost can't be read (run_api.sh and the
# steps refuse the same)
COSTS_FIRST = (
    'spend',
    'ai-retry',
    'ocr-lang',
    'rerun',
    'estimate',
    'batch-estimate',
    'ai-estimate',
    'ai-retry-estimate',
    'ocr-lang-estimate',
)


def _sends(x):
    return 'AUTO' in (x.get('env_set') or {}) or 'AUTO' in (x.get('env') or {})


def from_saved(env):
    """Whether this child may only finish from the AI's saved reply: run_api.sh then sends nothing, whatever the folder holds (lib/savedreply.py)."""
    return (env or {}).get(savedreply.NAME) == '1'


def paid_rule(kind, paid, env, env_set, then, extra):
    """Refuses (ValueError) a job that could reach a paid call without its own Spend."""
    x = {'env': env, 'env_set': env_set}
    if paid and kind not in PAID_KINDS:
        raise ValueError(f'a {kind} job cannot be paid: only "Start remediation" makes a paid job')
    if from_saved(env) and (kind != 'rerun' or paid or then or _sends(x)):
        raise ValueError('a job that finishes a PDF from its saved reply is a free one of its own')
    if _sends(x) and not (kind in PAID_KINDS and paid and extra.get('fingerprint')):
        raise ValueError('a job that sends to the AI service needs its own start, with the estimate it was shown')
    t = then
    while t:
        if t.get('paid') or _sends(t):
            raise ValueError('a paid job never follows another job: it needs its own "Start remediation"')
        t = t.get('then')


WRAPPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jobrun.py')
PIPELINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def folder(J):
    return os.path.join(J, 'jobs')


def path(J, jid):
    return os.path.join(folder(J), f'{jid}.json')


def log_path(J, jid):
    return os.path.join(folder(J), f'{jid}.log')


@contextlib.contextmanager
def locked(J):
    os.makedirs(folder(J), exist_ok=True)
    with open(os.path.join(J, 'dispatch.lock'), 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _read(p):
    """The job in this file (savedfiles.job), or None."""
    return JH.remember(p)


def load(J, jid):
    """A job by id. The file is picked from the jobs folder's own listing (an id from a request is never joined onto a
    path), so the job and its id come from the disk."""
    p = config.entry(folder(J), f'{jid}.json')
    return _read(p) if p else None


def save(J, job):
    """The only place that writes a job file."""
    AON.write_json(path(J, job['id']), SF.sealed(job))


def all_jobs(J):
    F = folder(J)
    if not os.path.isdir(F):
        return []
    return [j for j in (_read(os.path.join(F, n)) for n in sorted(os.listdir(F)) if n.endswith('.json')) if j]


def held(J, run):
    """Whether a job that may still be alive, and can't be told more about, holds this run (webapp/jobholds.py). all_jobs() has no such job, so
    whatever moves, restores, starts or sends a run asks here too."""
    return JH.Held(folder(J)).blocks(run)


def held_message(J, run, acted=''):
    """The words for such a run (jobholds.Held.message), or None. It reads no job file that hasn't changed since it was last read."""
    return JH.Held(folder(J)).message(run, acted)


def refuse_held(J, run):
    """ValueError for such a run, before anything of it is written."""
    why = held_message(J, run, 'started')
    if why:
        raise damage.Refused(why)


def names_run(J, run):
    """Whether a job that can't be read says it is for this run: its label is taken."""
    return JH.Held(folder(J)).names(run)


def names_file(J, kind, name):
    """Whether a job of this kind, whatever its state, has a file of this name in its command, or a job that can't be read has it anywhere."""
    if any(os.path.basename(str(a)) == name for j in all_jobs(J) if j['kind'] == kind for a in j['argv']):
        return True
    return JH.Held(folder(J)).mentions(lambda text: os.path.basename(text) == name)


def update(J, jid, **kw):
    with locked(J):
        job = load(J, jid)
        if job is None:
            return None
        job.update(kw)
        save(J, job)
        return job


# ------------------------------------------------------------------ liveness
def _case_blind(p):
    """Does the volume holding p ignore letter case (macOS by default)? Then ~/downloads and ~/Downloads are one folder."""
    head = p
    while head and not os.path.exists(head):
        head = os.path.dirname(head)
    if not head or head == os.path.dirname(head):
        return sys.platform == 'darwin'
    other = head.swapcase()
    try:
        return other != head and os.path.exists(other) and os.path.samefile(head, other)
    except OSError:
        return False


def path_in(cmd, p):
    """Is the folder p named in the command line cmd, compared the way the filesystem compares paths: as given, resolved
    (symlinks), and without regard to case on a case-blind volume (the app may have been started from ~/downloads while
    the job's command line says ~/Downloads)."""
    ps = {p, os.path.realpath(p)}
    if any(x in cmd for x in ps):
        return True
    return _case_blind(p) and any(x.casefold() in cmd.casefold() for x in ps)


def _marks(job):
    """What a process of this job has in its command line, each a tuple of parts that must all be there: the wrapper
    with this job's id (unique; no folder to spell); the command's script with the run folder (when the command names
    it). A ('path', folder) part is matched by path_in()."""
    m = [('webapp/jobrun.py', f' {job["id"]}')]
    for a in job['argv'][:3]:
        if a.endswith(('.py', '.sh')):
            m.append(
                (os.path.basename(a), ('path', job['dir']))
                if job.get('dir') and job['dir'] in job['argv']
                else (os.path.basename(a),)
            )
    return m


def _matches(cmd, mark):
    return all(path_in(cmd, p[1]) if isinstance(p, tuple) else p in cmd for p in mark)


def group_alive(J, job):
    """Is any process of this job still running? Never calls a live job ended: the job's own command (its child pid,
    recorded by the wrapper) or any process of its group whose command line is this job's; and when ps shows no process
    of a group the system says exists, it cannot tell, so alive. A group whose processes are all something else (a
    reused process-group id) is not this job. When its number can't be read, the job's wrapper is looked for by the job's id: a running job
    always has one (_start), so an empty number is damage too. One that ended without a number has ended."""
    from review import sessions as S

    if SF.altered(job) and (JH.wrapper(job['id']) or JH.commands() is None):
        return True  # whatever its file says about its state and its numbers
    if not job.get('pgid') and job.get('status') != 'running':
        return False
    pg = SF.process(job.get('pgid'))
    cp = SF.process(job.get('child_pid'))
    if cp:  # the command itself, by its own pid
        cmd = S.command_of(cp)
        if cmd is None or (cmd and any(_matches(cmd, m) for m in _marks(job)[1:])):
            return True
    try:
        if pg:
            os.killpg(pg, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    found = JH.commands()
    if found is None:
        return True  # cannot tell: never call a live job interrupted
    marks, seen = (
        _marks(job) if pg else _marks(job)[:1],
        False,
    )  # among every process, only the wrapper's id is this job's alone
    for g, cmd in found:
        if pg and g != str(pg):
            continue
        seen = True
        if any(_matches(cmd, m) for m in marks) or (pg and not job['argv']):
            return True  # without its command, any process of the group may be its own
    return not seen  # the group exists but ps shows none of it: cannot tell, so alive


# ------------------------------------------------------------------ the run's own state
def _at(since):
    try:
        return datetime.datetime.fromisoformat(since).timestamp() if since else None
    except (TypeError, ValueError, OverflowError):
        return None


def review_past_finish(R, since=None):
    """A review child is past Finish (it records the session, then applies): never signal it from then on. From disk only,
    and only what appeared since the job started (a failed apply leaves reviews/work/ behind; an old review.json is not
    this review's Finish): the review's review.json (written when Finish is accepted), the work folder or promotion
    marker of a re-apply, or a session finished since then."""
    if not R:
        return True  # the run is not known: never signal
    t = _at(since)

    def new(p):
        try:
            return os.path.exists(p) and (t is None or os.path.getmtime(p) >= t)
        except OSError:
            return False

    rv = os.path.join(R, 'reviews')
    if any(new(os.path.join(rv, n)) for n in ('review.json', 'work', 'promoting.json')):
        return True
    if not os.path.exists(os.path.join(R, 'record.json')) and new(os.path.join(R, 'review.json')):
        return True  # a first review
    sd = os.path.join(rv, 'sessions')
    if os.path.isdir(sd):
        ns = sorted(
            n for n in os.listdir(sd) if n[:3].isdigit() and n.endswith('.json') and not n.endswith('.workorder.json')
        )
        if ns:
            s = RM.record(os.path.join(sd, ns[-1]))
            at = s.get('finished') or ''
            if s.get('status') in ('finished', 'applied') and (
                since is None or not isinstance(at, str) or at >= since
            ):  # finished at a time that can't be read: never signalled
                return True
    return False


def lock_holder(R):
    """reviews/.lock held by someone else now: (pid, what, since); else None (review/sessions.py holder: a lock left behind
    by a process that has ended is not held)."""
    from review import sessions as S

    h = S.holder(R)
    return (h['pid'], h['what'], h['since']) if h else None


LOCK_WORDS = {
    'reopen': 'Someone is already reviewing this run',
    'ocr review': "Someone is already reviewing this run's OCR text",
    'ocr verdict': 'An OCR verdict is being recorded for this run',
    'ocr correction': "A correction of this run's OCR text is being recorded",
    'apply': 'This run is being applied',
    'pin': 'This run is being made ready to review again',
    'discard': 'A session of this run is being discarded',
    'clean up space': "PDFs of this run's previous versions are being removed",
    'clear': "This PDF's files are being cleared",
}


def lock_words(what, since):
    """The run's review lock in plain words for the pages: who or what holds it and since when, no process id."""
    at = D.clock(since) if D.parse(since) else ''  # a time only when there is one to show
    return (
        LOCK_WORDS.get(what, 'Someone is already working on this run')
        + (f' (since {at})' if at else '')
        + '. Try again when '
        + ("they're" if what in ('reopen', 'ocr review') else "it's")
        + ' done.'
    )


AFTER_STOP = ('review', 'ocr', 'apply')


def stopped_in_batch(run, R, other, kind):
    """A PDF of a batch that stopped for its review (workorder.ai.json): the batch never touches it again, so its review
    may open, and its apply be queued, while the batch's own job (`other`) still runs (Patrick, 2026-11-06: a review
    finished while the batch runs shows "Queued" until the batch ends; tick() keeps the apply waiting)."""
    return (
        kind in AFTER_STOP
        and other.startswith('batches/')
        and other.count('/') == 1
        and run.startswith(other + '/')
        and bool(R)
        and os.path.isfile(os.path.join(R, 'workorder.ai.json'))
    )


def busy(J, run, R, kind=None, al=None):
    """Why nothing new may start for this run now, or None (in plain words: the pages show it). al: the jobs as a page
    already read them (#93: what the page offers); every action that starts something reads them afresh (al None). A job that can't be read is
    in no such list, so it is always asked for."""
    h = lock_holder(R)
    if h:
        return lock_words(h[1], h[2])
    why = held_message(J, run, 'started')
    if why:
        return why.text
    for j in al if al is not None else all_jobs(J):
        if j['kind'] == 'batch' and stopped_in_batch(run, R, j['run'], kind):
            continue
        if related(j['run'], run) and j['status'] in ACTIVE + ('needs-spend',):
            at = D.clock(j.get('started') or j['created']) if D.parse(j.get('started') or j['created']) else ''
            return (
                f'A job for this run is already {"waiting" if j["status"] != "running" else "running"}'
                + (f' (since {at})' if at else '')
                + '. One job at a time per run.'
            )
    return None


# ------------------------------------------------------------------ queue
def supersede(J, run, by):
    """Inside locked(J): every needs-spend job of this run (or a related one) ends as superseded."""
    n = 0
    for j in all_jobs(J):
        if related(j['run'], run) and j['status'] == 'needs-spend':
            j.update(
                status='superseded',
                ended=now(),
                superseded_by=by,
                note='dismissed' if by == 'dismissed' else f'replaced by a new estimate ({by})',
            )
            save(J, j)
            n += 1
    return n


def dismiss(J, run):
    """ "Dismiss" on a needs-spend card: the waiting paid job ends; nothing is sent."""
    with locked(J):
        return supersede(J, run, 'dismissed')


def create(
    J,
    kind,
    run,
    argv,
    env,
    env_set=None,
    counted=True,
    then=None,
    paid=False,
    R=None,
    supersede_waiting=False,
    slots=1,
    reuse_same=False,
    money=None,
    **extra,
):
    """A queued job, refused (ValueError with the reason) when the run is busy or the job breaks the paid-path rule. env
    is the child's whole environment (config.child_env); env_set the variables the job itself set. supersede_waiting: a new
    estimate (or Dismiss) ends the run's needs-spend jobs first, under the same lock (03 §1). reuse_same: when an active
    job of the same run, kind, argv and then-argv already exists (and is not a review past Finish), return it instead of
    refusing (checked before busy() so an active review server holding reviews/.lock is reused cleanly; review 02 L1).
    money: {limits, credit} as the click checked them (webapp/spend.py beside_others), not kept in the job: a paid job has to fit them together with
    the other waiting and running ones, and that is looked at under this lock."""
    if not argv:
        raise damage.Refused(damage.earlier_job())  # made from an earlier job whose command can't be read
    paid_rule(kind, paid, env, env_set, then, extra)
    argv_ = list(argv)
    then_argv = (then or {}).get('argv') if isinstance(then, dict) else None
    with locked(J):
        if reuse_same and R is not None:
            for j in all_jobs(J):
                if (
                    j['run'] == run
                    and j['kind'] == kind
                    and j['status'] in ACTIVE
                    and j.get('argv') == argv_
                    and ((j.get('then') or {}).get('argv') if isinstance(j.get('then'), dict) else None) == then_argv
                ):
                    if kind == 'review' and j['status'] == 'running' and review_past_finish(R, j.get('started')):
                        continue
                    return j
        if R is not None:
            refuse_busy(J, run, R, kind, supersede_waiting, free=from_saved(env))
        else:
            refuse_held(J, run)
        job = _new(J, kind, run, argv_, env, env_set, counted, then, paid, R, slots, extra)
        if paid:
            money = money or {}
            over = beside_others(J, job, all_jobs(J), money.get('limits') or costs.limits_of(), money.get('credit'))
            if over:
                raise ValueError(over.words)
        if supersede_waiting:
            supersede(J, run, job['id'])
        save(J, job)
        return job


def refuse_busy(J, run, R, kind, supersede_waiting=False, al=None, free=False):
    """ValueError with the reason when no job of this kind may be queued for the run now. Inside locked(J); it writes nothing.
    supersede_waiting: a job that waits for a new estimate doesn't count: this one is that estimate. free: the job finishes the PDF from the AI's
    saved reply and sends nothing (from_saved()), so it needs that reply and not the costs."""
    refuse_held(J, run)
    # A move holds this lock around its last check and its renames (trash._nothing_starts), so a job asked for meanwhile gets here when the folder has
    # gone, and would make it again. Only an estimate may be the first to make its PDF's folder, in a batch that is there.
    if not os.path.isdir(R) and not (kind == 'batch-estimate' and os.path.isdir(os.path.dirname(R))):
        whose = 'batch' if run.startswith('batches/') and run.count('/') == 1 else 'PDF'
        raise ValueError(
            f"This {whose}'s files are no longer in their place. They may have been moved to the Trash. Reload the page."
        )
    al = all_jobs(J) if al is None else al
    why = busy(J, run, R, kind, al=[j for j in al if not (supersede_waiting and j['status'] == 'needs-spend')])
    if why:
        raise ValueError(why)
    RM.refuse(R)  # no job of any kind on a run whose own details can't be used, whatever asked for it
    if free:
        no_reply = savedreply.why_not(R)
        if no_reply:
            raise ValueError(f"This PDF can't be finished from a saved reply: {no_reply}. {damage.NOTHING}")
        return
    lost = _costs_refuse(run, R, kind)
    if lost:
        raise damage.Refused(lost)


def _costs_refuse(run, R, kind):
    """The words that refuse a job of this kind while a part of what was spent can't be read, or None."""
    if kind == 'batch':
        return damage.batch_costs(R) if costs.batch_unreadable(R) else None
    if kind not in COSTS_FIRST or RM.reviewed(R):
        return None
    if kind == 'batch-estimate':  # one for each PDF, after batches.estimate_jobs() has looked at the whole batch once
        return damage.pdf_costs(R) if costs.unreadable(R) else None
    return RM.costs_message(run, R)


def _new(J, kind, run, argv, env, env_set, counted, then, paid, R, slots, extra):
    """The queued job, not saved yet."""
    jid = f'{datetime.datetime.now():%Y%m%d-%H%M%S-%f}-{kind}'
    job = {
        'id': jid,
        'kind': kind,
        'run': run,
        'dir': os.path.abspath(R) if R is not None else None,
        'argv': argv,
        'env': env,
        'env_set': env_set or {},
        'counted': counted,
        'then': then,
        'paid': paid,
        'status': 'queued',
        'created': now(),
        'started': None,
        'ended': None,
        'exit': None,
        'pid': None,
        'pgid': None,
        'log': os.path.basename(log_path(J, jid)),
        **extra,
        SF.CHECKSUM: None,  # save() fills it in
    }
    if slots != 1:
        job['slots'] = int(slots)
    if counted and kind != 'batch':
        n_pages = book_pages(argv, R, ROOTS or [os.path.realpath(os.path.dirname(os.path.abspath(J)))])
        if n_pages:
            job['pages'] = n_pages
    return job


def new_estimates(al: list[dict], label: str, names: list[str], batch_job: dict | None) -> dict[str, dict]:
    """The newest free estimate job of each of these PDFs of a batch, {name: job}, without those made before batch_job, the batch's last start. No
    estimate is made while that job waits or runs, so one with a later id was made after it had ended."""
    of = {f'batches/{label}/{name}': name for name in names}
    after = batch_job['id'] if batch_job else ''
    return {of[j['run']]: j for j in al if j['kind'] == 'batch-estimate' and j['run'] in of and j['id'] > after}


def create_estimates(J, wanted):
    """The free estimates of several PDFs of a batch, all or none. wanted: [{kind, run, argv, env, env_set, R, extra}]. Each ends the jobs of its
    run that wait for a new estimate, as create() does with supersede_waiting."""
    with locked(J):
        al, made, saved = all_jobs(J), [], []
        for x in wanted:
            if not x['argv'] or not all(isinstance(a, str) for a in x['argv']):
                raise damage.Refused(damage.earlier_job())
            paid_rule(x['kind'], False, x['env'], x['env_set'], None, x['extra'])
            refuse_busy(J, x['run'], x['R'], x['kind'], True, al, from_saved(x['env']))
        for x in wanted:
            job = _new(
                J, x['kind'], x['run'], x['argv'], x['env'], x['env_set'], True, None, False, x['R'], 1, x['extra']
            )
            while any(job['id'] == other['id'] for other in made):  # two within a millionth of a second
                job['id'] = f'{datetime.datetime.now():%Y%m%d-%H%M%S-%f}-{x["kind"]}'
                job['log'] = os.path.basename(log_path(J, job['id']))
            made.append(job)
        try:
            for job in made:
                saved.append(job['id'])
                save(J, job)
        except BaseException:
            for jid in saved:
                with contextlib.suppress(OSError):
                    os.remove(path(J, jid))
            raise
        for job in made:
            supersede(J, job['run'], job['id'])
        return made


LONG_PAGES = 1000  # #167: a single run of a book over this many pages runs alone (the page loader keeps
#   about 0.8 MB a page per step, so three such books at once can outgrow a 16 GB machine)
ROOTS = []  # the app's own folders (runs, samples, uploads, jobs), real paths: set_roots() at start


def set_roots(s):
    """The folders book_pages may read in: the app's own, from its settings (server.make)."""
    ROOTS[:] = [os.path.realpath(s[k]) for k in config.FOLDERS if s.get(k)]


def _pdf_pages(f):
    try:
        import pikepdf
        from lib import pikeloops  # noqa: F401

        with pikepdf.open(f) as p:
            return len(p.pages)
    except Exception:
        return None


def _run_pages(R):
    """The run folder's own page count: its record, its intake, its digest's page map, or its intake PDF; None when none says."""
    for f, get in (
        ('record.json', lambda d: RM.document(d)['pages']),
        (RM.INTAKE, lambda d: RM.pages(RM.part(d, 'original').get('pages'))),
        (os.path.join('_audit', 'digest.json'), lambda d: len(RM.whole_list(d.get('page_map'))) or None),
    ):
        try:
            n = RM.pages(get(json.load(open(os.path.join(R, f), encoding='utf-8'))))
            if n:
                return n
        except Exception:
            pass
    f = os.path.join(R, '_intake', 'intake.pdf')
    return _pdf_pages(f) if os.path.isfile(f) else None


def book_pages(argv, R=None, roots=()):
    """The page count of the first PDF named in argv that exists; when argv names none (an "Apply session N" whose input is a
    copy, review_workorder.py --pin, …), the run folder's own count (review 04 M5). None when nothing says. Read once, when
    the job is made. A PDF or run folder is read only when its real path lies inside roots (the app's own folders, each a
    real path): CodeQL py/path-injection, report 07 §7."""
    for a in argv or []:
        if not (isinstance(a, str) and a.lower().endswith('.pdf')):
            continue
        f = os.path.realpath(a)
        for r in roots:
            if f.startswith(r + os.sep) and os.path.isfile(f):
                return _pdf_pages(f)
    if not R:
        return None
    R = os.path.realpath(R)
    for r in roots:
        if R.startswith(r + os.sep) and os.path.isdir(R):
            return _run_pages(R)
    return None


def long_book(j):
    return j['kind'] != 'batch' and (RM.pages(j.get('pages')) or 0) > LONG_PAGES


PERSON = ('review', 'ocr')  # jobs that open a page and wait on a person (the work-order review, the OCR-only page)


def run_dir(job, runs=None):
    return job.get('dir') or (os.path.join(runs, *job['run'].split('/')) if runs else None)


def counts(job, runs):
    """The places of max_jobs a running job takes: a work job its slots (1; a batch its JOBS), a review job one once it is
    past Finish (it is applying), else none."""
    if job.get('counted'):
        return 1  # a batch too: one place, whatever its JOBS (Patrick, 2026-11-06)
    return 1 if job['kind'] == 'review' and review_past_finish(run_dir(job, runs), job.get('started')) else 0


def start_env(env, s):
    """#220: the setting a job's child reads at its start, from the settings current then (a job may wait in the queue
    while they change): BOOKS_AT_ONCE, the "Single Runs" setting (max_jobs), so the language step sends more than 16 at once
    only within 96 across the runs that may go at once (lib/aisend.py language_cap; a batch's batch_api.sh sets its own JOBS).
    How many pages Tesseract reads at once is no setting of a job: the runs share the Mac's places (#227, lib/places.py)."""
    return dict(env, BOOKS_AT_ONCE=str(max(1, int(s.get('max_jobs') or 1))))


def _unreadable(job):
    """Whether a queued job's file was altered, its command or settings can't be read, or it would send without its own Spend: tick() never starts
    it. What follows it is looked at when it is done."""
    if SF.altered(job) or not job['argv'] or not isinstance(job.get('env'), dict):
        return True
    try:
        paid_rule(job['kind'], job.get('paid'), job['env'], job.get('env_set'), None, job)
    except ValueError:
        return True
    return False


def _end_not_started(J, job, why="this job's saved details can't be read"):
    """Such a job ends as one whose command could not start (jobrun.py), so its run can be started again and the queue goes on."""
    with open(log_path(J, job['id']), 'ab') as log:
        log.write(f'could not start: {why}\n'.encode())
    job.update(status='failed', exit=127, ended=now())
    save(J, job)


def _costs_lost(job, runs):
    """The words that keep a job that can send from starting, or None: a file with the costs of its PDF, or of another in its batch, can have been
    damaged while the job waited. Asked right before the start, and never for a free finish."""
    if from_saved(job.get('env')) or not (job.get('paid') or _sends(job)):
        return None
    lost = _costs_refuse(job['run'], run_dir(job, runs), job['kind'])
    return lost.text if lost else None


def beside_others(J, job, al, limits, credit, when='asked'):
    """Why this paid job doesn't fit its batch's limit or the credit together with the other waiting and running ones (sharedmoney.why_not), or
    None. Inside locked(J) for whoever acts on it. Nothing new counts while a job of the batch, or of one that can't be told, may be sending and
    can't be read."""
    if SM.can_send(job) and JH.Held(folder(J)).sending(SM.batch_of(job['run'])):
        return SM.Refusal(SM.UNREAD, "the approved amount of another job of the batch can't be read")
    return SM.why_not(job, al, limits, credit, lambda j: group_alive(J, j), when)


def _start(J, job):
    """It is saved as running before it runs: on a full disk nothing starts, so no job is ever left waiting, to be started again, while it runs. When
    only its number can't be saved, its wrapper is found by the job's id (group_alive)."""
    lp = log_path(J, job['id'])
    open(lp, 'ab').close()
    save(J, {**job, 'status': 'running', 'started': now()})
    try:
        p = subprocess.Popen(
            [sys.executable, WRAPPER, J, job['id']],
            cwd=PIPELINE,
            env=job['env'],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        save(J, job)  # nothing runs: it waits again
        raise
    job.update(status='running', started=now(), pid=p.pid, pgid=p.pid)
    save(J, job)


@contextlib.contextmanager
def _next_pass():
    """A job file that can't be written (a full disk) ends this pass of the queue, and the next one tries again. A click whose job is saved by then
    has done its part: its page must not say that it failed."""
    try:
        yield
    except OSError as x:
        plainerrors.note("the queue couldn't go on; it tries again", x)


def tick(J, s):
    """One pass of the dispatcher: mark ended and interrupted jobs, queue each finished job's `then`, start queued jobs
    oldest first while max_jobs allows (one job at a time per run). Reads and writes only the job files."""
    with _next_pass(), locked(J):
        jobs = all_jobs(J)
        for j in jobs:
            if j['status'] == 'running' and (SF.altered(j) or not j.get('ended')) and not group_alive(J, j):
                j.update(status='interrupted', ended=now())
                save(J, j)
            elif j['status'] == 'interrupted' and j.get('exit') is None and j.get('pgid') and group_alive(J, j):
                j.update(status='running', ended=None)
                save(J, j)  # marked by mistake (its wrapper never wrote an exit): alive after all
            if (
                j['kind'] in PERSON and j['status'] == 'running' and not j.get('url')
            ):  # the review page is up: keep its URL
                u = logs.review_url(read_log(J, j['id'])[0])
                if u:
                    j['url'] = u
                    save(J, j)
            if j['status'] == 'done' and j.get('then') and not j.get('then_job'):
                t = j['then']
                try:
                    paid_rule(
                        t['kind'],
                        t.get('paid', False),
                        t.get('env'),
                        t.get('env_set'),
                        t.get('then'),
                        t.get('extra') or {},
                    )
                except ValueError:  # an older job file asking for a paid job: never queued
                    j['then_job'] = 'refused'
                    save(J, j)
                    continue
                if SF.altered(j) or t.get('paid') or _sends(t):  # a new file would vouch for what an altered one says
                    j['then_job'] = 'refused'
                    save(J, j)
                    continue
                nxt = {
                    'id': f'{datetime.datetime.now():%Y%m%d-%H%M%S-%f}-{t["kind"]}',
                    'kind': t['kind'],
                    'run': j['run'],
                    'dir': j.get('dir'),
                    'argv': t['argv'],
                    'env': t['env'],
                    'env_set': t.get('env_set') or {},
                    'counted': t.get('counted', True),
                    'then': t.get('then'),
                    'paid': t.get('paid', False),
                    'status': 'queued',
                    'created': now(),
                    'started': None,
                    'ended': None,
                    'exit': None,
                    'pid': None,
                    'pgid': None,
                    'after': j['id'],
                    **(t.get('extra') or {}),
                    SF.CHECKSUM: None,
                }
                nxt['log'] = os.path.basename(log_path(J, nxt['id']))
                save(J, nxt)
                j['then_job'] = nxt['id']
                save(J, j)
                jobs.append(nxt)
        running = [j for j in jobs if j['status'] == 'running']
        # Two pools (R12, Patrick's test 2026-11-07): a batch's estimates take up to batch_estimate_jobs places (10, #87:
        # its own setting, read at each pass, so a change on the Settings page counts at once); everything else counted takes up to max_jobs (3). A batch still runs alone (D1): nothing counted starts
        # while it runs, and it starts only when nothing counted runs.
        est = lambda j: j['kind'] == 'batch-estimate'
        n = sum(counts(j, s['runs']) for j in running if not est(j))
        n_est = sum(counts(j, s['runs']) for j in running if est(j))
        batch_on = any(j['kind'] == 'batch' for j in running)  # a batch runs alone (D1, Patrick 2026-11-06)
        long_on = any(long_book(j) and counts(j, s['runs']) for j in running)  # #167: so does a book over LONG_PAGES
        busy_runs = [j['run'] for j in running]
        unreadable = JH.Held(folder(J))
        held = held_est = False  # once a counted job waits for a place, newer ones of its pool wait behind it
        for j in sorted((j for j in jobs if j['status'] == 'queued'), key=lambda j: j['id']):
            if _unreadable(j):
                _end_not_started(J, j)
                continue
            if unreadable.blocks(j['run']):
                continue  # it waits for a job that may be running; the others go on
            if any(
                related(j['run'], r)
                and not (j['kind'] in PERSON and stopped_in_batch(j['run'], run_dir(j, s['runs']), r, j['kind']))
                for r in busy_runs
            ):
                continue  # a stopped PDF's review page opens while its batch runs; its apply waits
            if j.get('counted', True):
                if est(j):
                    if (
                        held_est
                        or batch_on
                        or long_on
                        or n_est + 1 > s.get('batch_estimate_jobs', s.get('batch_jobs', 10))
                    ):
                        held_est = True
                        continue
                    n_est += 1
                else:
                    alone = j['kind'] == 'batch'
                    lone = long_book(j)  # #167: a book over LONG_PAGES takes every place, as a batch does
                    if held or batch_on or long_on or n + 1 > s['max_jobs'] or ((alone or lone) and n + n_est > 0):
                        held = True  # oldest first: a newer counted job never passes an older one
                        if alone or lone:
                            held_est = True  # a waiting batch (or long book) holds every newer job, estimates too
                        continue
                    n += 1
                    batch_on = batch_on or alone
                    long_on = long_on or lone
            lost = _costs_lost(j, s['runs']) or stillapproved.changed(J, j)
            if not lost and SM.can_send(j):  # the limits as they are now, and what the others have spent meanwhile
                over = beside_others(J, j, jobs, costs.limits_of(s), SM.last_credit(J), 'turn')
                lost = over.log if over else None
            if lost:  # the place it had is free again at the next pass
                _end_not_started(J, j, lost)
                continue
            if SM.draws(j):
                j['spent_at_start'] = SM.at_start(j)
            j['env'] = start_env(j['env'], s)  # #220: what the child gets, kept in the job file
            _start(J, j)
            busy_runs.append(j['run'])


def recover(J):
    """At app start: a paid job still queued needs its Spend click again; a "Finish review" claim left at 'starting'
    is given its apply if one was made, else unclaimed (runs.auto_apply starts it on its next pass)."""
    with locked(J):
        js = all_jobs(J)
        for j in js:
            if j['status'] == 'queued' and j.get('paid'):
                j.update(
                    status='needs-spend',
                    note='the app was restarted before this paid job started: get a new estimate, then "Start remediation" again',
                )
                save(J, j)
            if (
                j['kind'] == 'review' and j.get('then_job') == 'starting'
            ):  # review 10 L1: the app stopped between the claim and the apply
                ap = next(
                    (
                        x
                        for x in js
                        if x['kind'] == 'apply'
                        and x['run'] == j['run']
                        and x['created'] >= (j.get('ended') or j['created'])
                    ),
                    None,
                )
                j['then_job'] = ap['id'] if ap else None  # its apply, or unclaimed: the next pass starts it
                save(J, j)


def position(J, jid):
    """1-based place in line among queued jobs, or None."""
    return places(all_jobs(J)).get(jid)


def places(js):
    """Each queued job's 1-based place in line, by id. js: every job (all_jobs), in its order."""
    return {jid: i + 1 for i, jid in enumerate(j['id'] for j in js if j['status'] == 'queued')}


def queued_words(place=None):
    """A queued job's status in words, the same on every page: "Queued (#2)", or "Queued" with no place in line."""
    return f'Queued (#{place})' if place else 'Queued'


def read_log(J, jid, offset=0, limit=256 * 1024, job=None):
    """(text, next offset) from byte offset; whole lines only while the job may still write. jid is a loaded job's own id
    (from the disk, never from a request: /api/job/<id> finds the job with load() first). job: the job as the caller
    already read it (the jobs check, #93), instead of loading it again after the log is read; its status is then the one
    read just before the log, so only a job that went from interrupted back to running in between can show an unfinished
    last line, for one check (review 02 L5)."""
    lp = os.path.realpath(log_path(J, jid))
    if not lp.startswith(os.path.realpath(folder(J)) + os.sep):
        return '', offset
    try:
        with open(lp, 'rb') as f:
            f.seek(max(0, int(offset)))
            b = f.read(limit)
    except OSError:
        return '', offset
    if job is None:
        job = load(J, jid) or {}
    if job.get('status') in ACTIVE and b and not b.endswith(b'\n'):
        cut = b.rfind(b'\n')
        b = b[: cut + 1] if cut >= 0 else b''
    try:
        b.decode('utf-8')
    except UnicodeDecodeError as e:  # a character cut at the read limit: leave it for the next read
        if e.start >= len(b) - 3:
            b = b[: e.start]
    return b.decode('utf-8', 'replace'), int(offset) + len(b)


def interrupt(J, jid, runs=None):
    """Ctrl+C (SIGINT) to a job's process group, as the terminal's Ctrl+C. (True, None), or (False, why). A review job
    past Finish is never signalled (it is recording its session or applying it); the check is here, so no caller can
    skip it."""
    job = load(J, jid)
    if not job or job['status'] != 'running' or not group_alive(J, job):
        return False, 'the job is not running'
    if job['kind'] == 'review' and review_past_finish(run_dir(job, runs), job.get('started')):
        return False, 'this review is past Finish and is being applied: it cannot be stopped now'
    try:
        pg = JH.wrapper(jid) if SF.altered(job) else SF.process(job.get('pgid'))  # never another program's group
        if not pg:
            return False, "the job could not be reached (its process number can't be read)"
        os.killpg(pg, signal.SIGINT)
        return True, None
    except OSError as e:
        plainerrors.note('the job could not be reached', e)
        return False, 'the job could not be reached'
