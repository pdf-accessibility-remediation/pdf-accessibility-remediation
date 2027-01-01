"""webapp/home.py: the home page (#45, home interface): the books, the runs in progress, every earlier run and batch, each
with its status, date and AI cost, and a button that opens it. Listing a run never changes it.

    index(s)            {'runs': [row …], 'batches': [row …]}, newest first; rows are cached in runs/.app/home-index.json by
                        the run's path and the mtimes of its records (record.json, run.json, workorder.ai.json, review.json,
                        _intake/intake.json, release/*.json), and the app's jobs are laid over them when read (03 §12 L3).
                        One pass over the runs at a time (#227): a page waits for the one under way, then makes its own
    start_ahead(s)      at the app's start: the rows several processes work out beside the setup checks (webapp/ahead.py)
    page(s, q, n)       the home page's HTML (home.js adds the drop zone, the "⋯" menus, Edit name, New Batch's selection and the live "Active Work")

What is listed: runs/<name>/<label>/ and runs/batches/<label>/<name>/ holding record.json, workorder.ai.json, run.json,
_intake/intake.json or _intake/languages.json; runs/.app and dot-folders are skipped. A row's status uses one vocabulary (03 §12 L5): Not Ready,
Pending Evaluation, Ready, Shipped (each with "· N issues noted"), Ready to Review, Queued, Estimating, Estimate Ready,
Running, Stopped: Needs a Person, Failed, Cleared. A finished run's status is worked out from its glance and release/
(lib/glance.py with_release), without hashing any PDF: the run page does the full check.
"""

import os, json, html, hashlib, contextlib, threading, datetime, urllib.parse
from typing import Any
from lib import applysource, dates as D, costs, release as REL
from . import allornone as AON, books as BK, jobs, lang as LG, runmeta as RM, savedfiles as SF

E = html.escape
MARKS = (
    'record.json',
    'run.json',
    'workorder.ai.json',
    'review.json',
    os.path.join('_intake', 'intake.json'),
    os.path.join('_intake', 'languages.json'),
)
RELEASE = ('checks.json', 'shipped.json', 'cleared.json')
HELD_MARKS = (
    'ai_outcome.json',
    'ai_override.json',
    'language_run.json',
    'page_reads_run.json',
)  # #151: what the hold is read from
ACT_LINE = 'View ongoing processes and open reviews. Select "Open" to return to an item.'  # #203: under "Active Work"
HELD_WORDS = 'AI Suggestions Missing'  # a waiting run held because AI suggestions are missing (#151)
WORDED = (
    'Queued',
    RM.UNAVAILABLE,
)  # the statuses a run's row in My Workspace says in their own words, not by their group's name


def _load(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return None


# 15 (Patrick, 2026-11-11: page changes in one step): each script that draws part of a page's first view is loaded in the
# page's head (a plain blocking script: kept by the browser by its version, server.py versioned()) and only defines; the
# page calls it right after the elements it fills, so the drawing happens while the page is read, before the browser can
# show a frame of it, in every browser. These calls are the only inline scripts the app adds (server.py csp() allows
# exactly these, by their hashes).
CALLS = (
    'panel',
    'strip',
    'version',
    'batchNav',
    'batchPage',
    'homeActive',
    'homeAdded',
    'home',
    'checks',
    'settings',
    'theme',
)


def call(name):
    """The page's call to one of its scripts' drawing functions (window.Pdfrem.<name>), as an inline script."""
    assert name in CALLS, name
    return f'<script>Pdfrem.{name}()</script>'


def first_answer(eid, obj):
    """A panel's first answer, in its page (#93, Patrick's test of the app): the JSON its first request would get, so the
    panel draws filled on first load, with no "Loading…" (Active Work, Run Actions and the evaluation strip, This
    Batch). The page's script reads it once; every later update is a request, as before. A JSON data block is never run
    (server.py csp() counts only real scripts); <, > and & are written as \\u escapes, so no text in it can end the block."""
    j = json.dumps(obj, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    return f'<script type="application/json" id="{E(eid)}">{j}</script>'


def active_jobs(s, nm):
    """ "Active Work"'s first answer: what GET /api/jobs?active=1 gives a page that has seen no job yet, or None when it
    can't be worked out (the page then asks for it)."""
    try:
        from . import runs

        ctx = runs.view_context(s, nm)
        return [runs.job_view(s, j, ctx=ctx) for j in reversed(runs.changing_jobs(ctx['nm'].jobs(), ''))]
    except Exception:
        return None


def _mt(p):
    try:
        return os.stat(p).st_mtime_ns
    except OSError:
        return None


def has_source(R):
    """A run folder holding only its own PDF (R17): just started, or saved in a batch for later, or its estimate failed
    before intake wrote anything. It is a run, so its PDF is never hidden."""
    try:
        return any(f.lower().endswith('.pdf') for f in os.listdir(os.path.join(R, 'source')))
    except OSError:
        return False


def is_run(R):
    return any(
        os.path.isfile(os.path.join(R, m))
        for m in (
            'record.json',
            'run.json',
            'workorder.ai.json',
            os.path.join('_intake', 'intake.json'),
            os.path.join('_intake', 'languages.json'),
        )
    ) or has_source(R)  # D4; R17


def run_folders(runs):
    """[(run name, folder)] of every run folder: runs/<name>/<label>/ and runs/batches/<label>/<name>/."""
    out = []

    def subdirs(d):
        try:
            return sorted(
                e.name for e in os.scandir(d) if e.is_dir(follow_symlinks=False) and not e.name.startswith('.')
            )
        except OSError:
            return []

    for a in subdirs(runs):
        for b in subdirs(os.path.join(runs, a)):
            R = os.path.join(runs, a, b)
            if a == 'batches':
                for c in subdirs(R):
                    if is_run(os.path.join(R, c)):
                        out.append((f'batches/{b}/{c}', os.path.join(R, c)))
            elif is_run(R):
                out.append((f'{a}/{b}', R))
    return out


def _kept(R):
    """The kept versions' records and PDFs by name, size and time: an older approval of the OCR text is read against them (#227). One string: the key is
    saved in the list's file, and the batch page looks rows up by it."""
    V, out = os.path.join(R, 'reviews', 'versions'), []
    try:
        ds = sorted(e.path for e in os.scandir(V) if e.is_dir())
    except OSError:
        return ''
    for d in ds:
        try:
            out += sorted(
                [os.path.relpath(e.path, V), e.stat().st_size, e.stat().st_mtime_ns]
                for e in os.scandir(d)
                if e.name == 'record.json' or e.name.lower().endswith('.pdf')
            )
        except OSError:
            continue
    return json.dumps(out) if out else ''


def _sessions(R):
    """The sessions' records by name, size and time (#227): one that is cut off, put back or taken away changes what an older approval of the OCR text
    rests on, also when the folder itself doesn't change. One string, as _kept()."""
    try:
        return json.dumps(
            sorted(
                [e.name, e.stat().st_size, e.stat().st_mtime_ns]
                for e in os.scandir(os.path.join(R, 'reviews', 'sessions'))
                if e.name.endswith('.json')
            )
        )
    except OSError:
        return ''


def _pdfs(R):
    """The run folder's own PDFs, by size and time: one changed or removed by hand makes its row be worked out again."""
    try:
        return json.dumps(
            sorted(
                [e.name, e.stat().st_size, e.stat().st_mtime_ns]
                for e in os.scandir(R)
                if e.name.lower().endswith('.pdf')
            )
        )
    except OSError:
        return ''


def key_of(R):
    return (
        [_pdfs(R)]
        + [_mt(os.path.join(R, m)) for m in MARKS + HELD_MARKS]
        + [_mt(os.path.join(R, 'release', f)) for f in RELEASE + ('removed.json',)]
        + [_mt(os.path.join(R, 'reviews', 'sessions'))]
        + [_kept(R), _sessions(R)]
        + [_mt(os.path.join(R, 'reviews', f)) for f in ('workorder.ai.json', 'basis.json')]
    )  # #203: a session opened or closed; #227: what ocrcover.later() reads


_CODE = None


def code():
    """The version of the code that decides a row: the report's (pages.code_version) and the app's own files, by their contents, read once per start. A row saved
    by another version is worked out again (#227): its files say nothing about what that version made of them."""
    global _CODE
    if _CODE is None:
        from . import pages

        h, d = hashlib.sha256(pages.code_version().encode()), os.path.dirname(os.path.abspath(__file__))
        for n in sorted(os.listdir(d)):
            if n.endswith('.py'):
                with open(os.path.join(d, n), 'rb') as f:
                    h.update(n.encode() + b'\0' + f.read() + b'\0')
        _CODE = h.hexdigest()[:16]
    return _CODE


def session_open(R):
    """A finished run with a Review again session left open (#203: Ready to Review); never raises."""
    try:
        from review import sessions as S

        return any(x.get('status') == 'open' for x in S.sessions(R))
    except Exception:
        return False


def _status_of_record(R, rec):
    """A finished run's status words, from its glance and release/. Its PDF is hashed only when the words would say that nothing is wrong with
    it (Ready, Pending Evaluation, Shipped): a PDF changed since, or missing, is Not Ready here too, as on its run page (webapp/manualpage.wrong_file)."""
    cl = _load(os.path.join(R, 'release', 'cleared.json'))
    if isinstance(cl, dict) and cl.get('state') in ('planned', 'done'):
        n = cl.get('shipment')
        return 'Cleared', f'Cleared on {D.day(cl.get("cleared") or cl.get("planned"))}' + (
            f' · shipped as Shipment {n}' if n else ''
        )
    g = rec.get('glance')
    if isinstance(g, dict) and isinstance(g.get('ship'), list):
        try:
            from lib import glance as G
            from review import ocrcover

            st = (
                G.with_release(g, ocrcover.current(R, rec), REL.load(R, rec)).get('status') or {}
            )  # #227: an older approval opens its own run's results, no other does
            if st.get('name') in (REL.READY, REL.PENDING, REL.SHIPPED):
                from . import manualpage as MP

                wrong = MP.wrong_file(R, rec)
                if wrong:
                    if st['name'] == REL.SHIPPED:
                        return REL.SHIPPED, REL.with_issues(REL.SHIPPED, st.get('issues') or 0) + ' · ' + wrong[1]
                    return REL.NOT_READY, wrong[0]
            return st.get('name') or REL.NOT_READY, REL.with_issues(
                st.get('name') or REL.NOT_READY, st.get('issues') or 0
            )
        except Exception:
            pass
    return REL.NOT_READY, REL.NOT_READY


def held(R):
    """A waiting run held because some AI suggestions are missing (#151, lib/aistatus.py); never raises."""
    try:
        from lib import aistatus

        return aistatus.status(R)['held']
    except Exception:
        return False


def row_of(s, run, R, rd=None, nm=None):
    """One run's row (without the jobs laid over it). rd: the request's reader (one read of each file per request: a
    batch page's, #93); nm: the request's names snapshot."""
    rd = rd or _load
    if RM.damaged(R, rd):
        return unavailable_row(s, run, R, rd, nm)
    rec = rd(os.path.join(R, 'record.json'))
    intake = RM.intake(R, rd)
    runj = RM.record(os.path.join(R, 'run.json'), rd)
    ask = None if rec else LG.asks(R, rd)
    if rec:
        doc = RM.document(rec)
        file, sha = doc['file'], doc['sha256']
        name, words = _status_of_record(R, rec)
        when = RM.text(RM.part(rec, 'run').get('started')) or RM.text(rec.get('generated'))
    else:
        o, src = RM.original(R, rd), RM.source(runj)
        stopped = applysource.source_of(rd(os.path.join(R, 'review_stop.json')))
        file, sha = o['file'] or os.path.basename(stopped) or src['file'], o['sha256'] or src['sha256']
        if not sha and has_source(R):  # R17: its own PDF says which book it is
            from . import runs as RN

            p = RN.own_pdf(R)
            sha = RN.own_sha(s, R)
            file = file or os.path.basename(p)
        when = RM.text(runj.get('started')) or RM.text(intake.get('written'))
        if os.path.isfile(os.path.join(R, 'workorder.ai.json')):
            name = words = (
                'Queued'
                if os.path.isfile(os.path.join(R, 'review.json'))
                else HELD_WORDS
                if held(R)
                else 'Ready to Review'
            )  # reviewed: its apply comes next (D3)
        elif ask:
            name = words = 'Waiting for a Language'  # D4 (a 'first' one is checked against the jobs in over())
        elif intake.get('status') == 'stopped':
            name, words = 'Stopped', 'Stopped: Needs a Person'
        elif intake.get('status') == 'failed' or runj.get('error') or runj.get('parse_error'):
            name = words = 'Failed'
        elif isinstance(runj.get('estimate'), dict) and not runj.get('usage'):
            name = words = 'Estimate Ready'
        elif not intake and not runj and has_source(R):
            name = words = 'Not Started'  # R17: only its own PDF so far
        else:
            name, words = 'Stopped', 'Stopped Before It Finished'
    when = when or folder_time(R)
    a = costs.actual(
        R, rec, rd=rd, call=False
    )  # the record read above: once (#93); a reused reply's own call isn't shown here (#227)
    parts = run.split('/')
    pages = RM.document(rec)['pages'] or RM.original(R, rd)['pages'] or RM.pages(BK.cached_pages(s, sha, nm))
    return {
        'run': run,
        'lang_kind': ask,
        'sha': sha,
        'book': (BK.name_of_sha(s, sha, file, nm) if sha else None) or BK.stem_name(file or RM.folder_name(run)),
        'file': BK.shown_file(file) if file else '',
        'status': name,
        'words': words,
        'when': when,
        'cost': a['usd'],
        'reused': a['reused'],
        'batch': parts[1] if parts[0] == 'batches' else None,
        'finished': bool(rec),
        'session_open': bool(rec) and session_open(R),
        'pages': pages,
    }


def folder_time(R):
    try:
        return datetime.datetime.fromtimestamp(os.path.getmtime(R)).isoformat(timespec='seconds')
    except OSError:
        return ''


def unavailable_row(s, run, R, rd=None, nm=None):
    """The row of a run whose details can't be used (webapp/runmeta.py damaged): it stays in the list, under the best name its files still give it,
    and says so. No cost, pages or finished result are claimed: none of them is known."""
    o, parts = RM.known(R, rd), run.split('/')
    file, sha = o['file'] or '', o['sha256']
    try:
        if not file and has_source(R):
            from . import runs as RN

            file = os.path.basename(RN.own_pdf(R) or '')
        book = BK.name_of_sha(s, sha, file, nm) if sha else None
    except Exception:
        book = None  # the names files too: the run's own name is always there
    return {
        'run': run,
        'lang_kind': None,
        'sha': sha,
        'book': book or BK.stem_name(file or RM.folder_name(run)),
        'file': file,
        'status': RM.UNAVAILABLE,
        'words': RM.UNAVAILABLE,
        'when': folder_time(R),
        'cost': None,
        'reused': False,
        'batch': parts[1] if parts[0] == 'batches' else None,
        'finished': False,
        'session_open': False,
        'pages': None,
    }


def reader():
    """One request's JSON reader (#93): each file read once, later reads given the same object (never changed by a reader:
    rows are built from it, never written into it). Made per request and dropped with it, never kept."""
    memo = {}

    def rd(p):
        if p not in memo:
            memo[p] = _load(p)
        return memo[p]

    return rd


def key(R):
    return [code()] + key_of(R)


_pass = threading.Lock()  # one pass over the runs at a time: the next one starts from the list it saved (#227)
_ahead = None  # the rows being worked out since before the start was accepted (webapp/ahead.py)


def start_ahead(s):
    """At app.py's start, beside the setup checks: the rows this version hasn't worked out yet, by several processes. Nothing is saved before the first pass."""
    global _ahead
    from . import ahead

    _ahead = ahead.Ahead(s)


def settled():
    """Waits for a pass that is under way (#227). A page then reads its names and jobs, and its own pass finds what changed meanwhile."""
    with _pass:
        if _ahead:
            _ahead.wait()


ROW_KINDS: dict[tuple[str, ...], tuple[type, ...]] = {
    ('run', 'book', 'file', 'status', 'words', 'when'): (str,),
    ('sha', 'batch', 'lang_kind'): (str, type(None)),
    ('finished', 'session_open'): (bool,),
    ('cost',): (int, float, type(None)),
}


def _whole(entry: Any) -> bool:
    """Whether an entry of home-index.json is one ({'key': [code, …], 'row': row_of()'s}): a row of another shape is worked out again."""
    if not isinstance(entry, dict) or not isinstance(entry.get('key'), list) or not entry['key']:
        return False
    row = entry.get('row')
    if not isinstance(row, dict) or 'pages' not in row:  # a row cached before Q5 has no pages
        return False
    if any(not isinstance(row.get(name), kinds) for names, kinds in ROW_KINDS.items() for name in names):
        return False
    return not isinstance(row['cost'], bool) and (
        row['pages'] is None or type(row['pages']) is int and row['pages'] > 0
    )


def kept_rows(s: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """home-index.json's rows by run, without what isn't one; {} when the file is missing or can't be used."""
    kept = _load(os.path.join(s['jobs'], 'home-index.json'))
    return {run: x for run, x in kept.items() if _whole(x)} if isinstance(kept, dict) else {}


def index(s, nm=None):
    """Every run's row (cached by its records' mtimes and the version of the code that worked it out), newest first, with the app's jobs laid over them, and the batches.
    nm: the request's names snapshot (webapp/names.py), which reads each names file and the job files once."""
    global _ahead
    from . import names as NM

    cp = os.path.join(s['jobs'], 'home-index.json')
    with _pass:
        a, _ahead = _ahead, None
        more = a.rows() if a else {}
        nm = nm or NM.snapshot(s)
        cache = kept_rows(s)
        have = {**cache, **more}
        rows, fresh = [], {}
        for run, R in run_folders(s['runs']):
            k = key(R)
            c = have.get(run)
            if c and c.get('key') == k:
                row = c['row']
            else:
                try:
                    row = row_of(s, run, R, rd=reader(), nm=nm)  # the row's own reader: what it read goes with it
                except (
                    Exception
                ):  # never fails the page, and never hides the run; not kept, so the next pass looks again
                    rows.append(unavailable_row(s, run, R))
                    continue
            fresh[run] = {'key': k, 'row': row}
            rows.append(dict(row))
        if fresh != cache:
            with contextlib.suppress(OSError):  # a full disk: the rows are read again next time
                os.makedirs(os.path.dirname(cp), exist_ok=True)
                AON.write_text(cp, json.dumps(fresh, ensure_ascii=False))
    over(s, rows, nm)
    for r in rows:  # names resolved now: a rename shows at once (Patrick, 2026-11-06)
        if r.get('sha'):
            r['book'] = nm.book_name(r['sha'], r.get('file'))
        r['name'] = nm.shown_run(r['run'])
    rows.sort(key=lambda r: r['when'] or '', reverse=True)
    return {'runs': rows, 'batches': batches(s, rows, nm)}


_warming = threading.Lock()


def warm(s, wait=False):
    """Bring the home list's cache up to date in the background (U3, Patrick 2026-11-07): after a job ends or a move, so
    the next click on "Home page" is served from a ready list. Only rows whose records changed are read again."""

    def go():
        if not _warming.acquire(blocking=False):
            return  # one at a time; a later pass catches up
        try:
            index(s)
        except Exception:
            pass
        finally:
            _warming.release()

    if wait:
        go()
    else:
        threading.Thread(target=go, daemon=True).start()


ACTIVE_WORDS = {
    'estimate': 'Estimating',
    'spend': 'Running',
    'rerun': 'Running',
    'replay': 'Running',
    'apply': 'Running',
    'review': 'Ready to Review',
    'pin': 'Running',
    'ocr': 'Ready to Review',
    'discard': 'Running',
    'batch': 'Running',
    'ai-retry': 'Running',
    'ai-retry-estimate': 'Estimating',  # #151
    'ocr-lang': 'Running',
    'ocr-lang-estimate': 'Estimating',
}  # #211


def over(s, rows, nm=None):
    """The app's jobs laid over the rows: a run with a job queued or running says so; a job's failure the record cannot
    show (an estimate that stopped) says Failed. A queued job's row keeps its place in line too (`place`), when it has one.
    nm: the request's names snapshot (its job list)."""
    from . import names as NM

    last = {}
    js = (nm or NM.snapshot(s)).jobs()
    pos = jobs.places(js)
    for j in js:
        last[j['run']] = j
    for r in rows:
        j = last.get(r['run'])
        if (
            r['status'] == 'Queued' and not r['finished'] and not (j and j['status'] in jobs.ACTIVE)
        ):  # reviewed, not applied
            if not (j and j['kind'] == 'review' and j.get('auto_apply') and j.get('then_job') in (None, 'starting')):
                r['status'], r['words'] = (
                    'Reviewed',
                    (
                        "Reviewed: The Apply Couldn't Start"
                        if j and j.get('then_job') == 'refused'
                        else 'Reviewed, Not Applied'
                    ),
                )
        if not j:
            continue
        if j['status'] in jobs.ACTIVE:
            past = (
                j['kind'] == 'review'
                and j['status'] == 'running'
                and jobs.review_past_finish(jobs.run_dir(j, s['runs']), j.get('started'))
            )  # review 02 M2
            if j['kind'] in jobs.PERSON and not past:
                r['status'] = r['words'] = ACTIVE_WORDS.get(j['kind'], 'Ready to Review')
            else:
                r['status'] = r['words'] = (
                    'Running'
                    if past
                    else (ACTIVE_WORDS.get(j['kind'], 'Running') if j['status'] == 'running' else 'Queued')
                )
                if r['status'] == 'Queued':
                    r['place'] = pos.get(j['id'])
                    r['words'] = jobs.queued_words(r['place'])
                r['active'] = True
        elif r['status'] == RM.UNAVAILABLE:
            pass  # an earlier job's end says nothing that can be acted on
        elif j['status'] == 'needs-spend' and j['kind'] != 'ai-retry':
            r['status'], r['words'] = 'Estimate Ready', 'Waiting: open it and select "Get a new estimate"'  # 05 M2
        elif (
            j['status'] in ('failed', 'interrupted')
            and not r['finished']
            and r['status'] not in ('Stopped', 'Ready to Review', HELD_WORDS)
            and not (
                r['status'] == 'Waiting for a Language'
                and (r.get('lang_kind') in ('cjk', 'reocr') or LG.stopped_to_ask(j))
            )
        ):  # a later failure shows
            r['status'] = r['words'] = 'Failed' if j['status'] == 'failed' else 'Stopped Before It Finished'


GROUPS = (
    ('not-started', 'Not Started'),
    ('processing', 'Processing'),
    ('waiting-review', 'Ready to Review'),
    ('in-progress', 'In Progress'),
    ('done', 'Done'),
    ('failed', 'Failed'),
)
GROUP_NAMES = dict(GROUPS)


def group_of(r):
    """A run's status group on the home page (D6, Patrick 2026-11-06): Not Started (an estimate, nothing paid), Processing
    (a job running or queued), Ready to Review (#203: its review or OCR review page waits, it is held for missing
    AI suggestions, or a Review again session is open), In Progress (waiting for a language, reviewed and not applied,
    stopped, interrupted, Not Ready, Pending Evaluation), Done (Ready or Shipped only), Failed (the last job ended with an
    error). The exact status is shown beside it."""
    st = r.get('status') or ''
    if r.get('active') or st == 'Queued':
        return 'processing'
    if st == 'Failed':
        return 'failed'
    if st in ('Ready to Review', HELD_WORDS) or (r.get('session_open') and st != 'Cleared'):
        return 'waiting-review'
    if st in ('Ready', 'Shipped', 'Cleared'):
        return 'done'
    if st in ('Estimate Ready', 'Not Started'):
        return 'not-started'
    return 'in-progress'


def pages_words(n, missing=0):
    """A Pages cell: "321", "not counted", or a batch's total with the PDFs it leaves out said ("1,195 (1 PDF not counted)")."""
    if not n:
        return 'not counted'
    return f'{n:,}' + (f' ({missing} PDF{"" if missing == 1 else "s"} not counted)' if missing else '')


def pill(g, words=None):
    """The group's pill (its name in words: color is never the only signal), and the exact status beside it. A queued run
    or batch has its own pill with its place in line; the filter still counts it under "Processing"."""
    if words and words.startswith('Queued'):
        return f'<span class="hm-pill hm-g-queued">{E(words)}</span>'
    if words == RM.UNAVAILABLE:
        return f'<span class="hm-pill hm-g-{g}">{E(words)}</span>'
    name = GROUP_NAMES[g]
    return f'<span class="hm-pill hm-g-{g}">{E(name)}</span>' + (
        f' <span class="hm-st">{E(words)}</span>' if words and words != name else ''
    )


def batches(s, rows, nm=None):
    """Every batch folder: its books, state, group, date and cost. nm: the request's names snapshot (its job list too)."""
    from . import names as NM

    nm = nm or NM.snapshot(s)
    js = nm.jobs()
    pos = jobs.places(js)
    BB = os.path.join(s['runs'], 'batches')
    try:
        labels = sorted(e.name for e in os.scandir(BB) if e.is_dir() and not e.name.startswith('.'))
    except OSError:
        labels = []
    by = {}
    for r in rows:
        if r['batch']:
            by.setdefault(r['batch'], []).append(r)
    last = {}
    for j in js:
        if j['kind'] == 'batch':
            last[j['run']] = j
    out = []
    for lb in labels:
        bs = by.get(lb, [])
        kept = os.path.join(s['jobs'], 'batches', f'{lb}.json')
        meta = SF.batch(kept)
        if not bs and not meta and not SF.batch_damaged(kept):
            continue
        done = sum(1 for r in bs if r['finished'])
        lj = last.get(f'batches/{lb}')
        gs = [group_of(r) for r in bs]
        sends = [r['run'].split('/')[-1] for r in bs if r['status'] == 'Estimate Ready']
        renewed = bool(lj and sends) and len(jobs.new_estimates(js, lb, sends, lj)) == len(
            sends
        )  # since that start: it can be approved again
        g = (
            'processing'
            if (lj and lj['status'] in jobs.ACTIVE) or 'processing' in gs
            else 'failed'
            if lj and lj['status'] == 'failed' and not renewed
            else 'waiting-review'
            if 'waiting-review' in gs
            else 'done'
            if gs and all(x == 'done' for x in gs)
            else 'not-started'
            if (not lj or renewed) and all(x == 'not-started' for x in gs)
            else 'in-progress'
        )
        n_done = sum(1 for x in gs if x == 'done')
        going = [r for r, x in zip(bs, gs) if x == 'processing']  # queued: its own job, or every PDF of it that has one
        places = (
            [pos.get(lj['id'])]
            if lj and lj['status'] == 'queued'
            else [r.get('place') for r in going]
            if going and not (lj and lj['status'] in jobs.ACTIVE) and all(r['status'] == 'Queued' for r in going)
            else None
        )
        state = {
            'processing': 'Running'
            if places is None
            else jobs.queued_words(min((p for p in places if p), default=None)),
            'failed': 'Stopped with a Problem',
            'waiting-review': f'{gs.count("waiting-review")} of {len(bs)} Ready to Review',
            'done': f'All {len(bs)} Ready or Shipped',
            'not-started': 'Estimate Ready'
            if bs and all(r['status'] == 'Estimate Ready' for r in bs)
            else 'Not Started',
            'in-progress': 'Stopped'
            if bs and all(r['status'] == 'Stopped' for r in bs)
            else f'{n_done} of {len(bs)} Ready or Shipped',
        }[g]
        stopped = sum(
            1 for r in bs if r['status'] in ('Stopped', 'Failed', RM.UNAVAILABLE)
        )  # blind QA #10: a PDF that stopped is said beside the ones that didn't
        if stopped and g in ('waiting-review', 'in-progress') and state != 'Stopped':
            state += f' · {stopped} stopped'
        when = meta.get('created') or min((r['when'] for r in bs if r['when']), default='') or ''
        n_books = len(bs) or len(meta.get('books') or [])
        known = [r['pages'] for r in bs if r.get('pages')]
        out.append(
            {
                'label': lb,
                'name': nm.batch_name(lb) or lb,
                'books': n_books,
                'done': done,
                'state': state,
                'saved': bool(meta.get('saved'))
                and not lj
                and not any(jobs.related(j['run'], f'batches/{lb}') for j in js),
                'group': g,
                'when': when,
                'cost': round(sum(r['cost'] or 0 for r in bs), 6),
                'pages': sum(known) if known else None,
                'pages_missing': n_books - len(known),
            }
        )
    out.sort(key=lambda b: b['when'] or '', reverse=True)
    return out


# ------------------------------------------------------------------ the page
def can_new_run(s, r, trashed):
    """#203: offer "New run of this PDF" only when the pop-up can find the PDF: the run's own copy (R17: <run>/source/),
    or, for a run made before it, its sha256 with that PDF not in the Trash (trashed: TR.pdfs_in_trash). A cheap check
    when the menu is drawn (one folder listing); the pop-up still finds the original by sha256 (newrun.book_of_run)."""
    from review import sessions as S

    if S.own_source(os.path.join(s['runs'], *r['run'].split('/'))):
        return True
    return bool(r.get('sha')) and r['sha'] not in trashed


def run_href(run):
    return '/run/' + '/'.join(urllib.parse.quote(x, safe='') for x in run.split('/')) + '/'


def menu(mid, name, items):
    """A row's "⋯" menu (Patrick's test, 2026-11-07, Q4): a real menu button (aria-haspopup, aria-expanded, named "More
    actions for <name>"); home.js gives it arrow keys, Esc (focus back on the button), Tab and a click outside to close.
    Each item is a button with its data- attributes (trash.js and home.js act on them)."""

    def attrs(d):
        return ''.join(f' {k}="{E(str(v))}"' for k, v in d.items())

    return (
        f'<span class="hm-menu"><button type="button" class="hm-more" aria-haspopup="menu" aria-expanded="false" aria-controls="{mid}" '
        f'aria-label="More actions for {E(name)}"><span aria-hidden="true">⋯</span></button>'
        f'<span class="hm-mlist" role="menu" id="{mid}" aria-label="More actions for {E(name)}" hidden>'
        + ''.join(f'<button type="button" role="menuitem" tabindex="-1"{attrs(d)}>{E(w)}</button>' for w, d in items)
        + '</span></span>'
    )


def book_cell(name, file):
    """A PDF as every page names it: its display name, and under it the one file name the pages show (Q6)."""
    return f'<span class="hm-book">{E(name)}</span>' + (
        f'<span class="hm-file">Source PDF: {E(file)}</span>' if file else ''
    )


def qs(**kw):
    return '/?' + urllib.parse.urlencode({k: v for k, v in kw.items() if v not in (None, '', 25)})


def page(
    s,
    q='',
    n=25,
    test=False,
    added=None,
    bn=25,
    renamed=None,
    view='runs',
    group='',
    trashed=None,
    opened=None,
    undo=None,
    restored=None,
    trashed_more=None,
    restored_more=None,
):
    """The home page. opened: {url, html} of the pop-up a saved batch's address opens (?open=, server.py), carried by the
    page so the pop-up comes with it, filled (15). view: 'runs' or 'batches' (the switch); group: a status group, or
    'trash' (#96: what the app moved to the Trash, of that view's kind; an older address's view='trash' is Single Runs'
    Trash). trashed: the name of what was moved, or up to three names (?trashed=, trashed_more: how many more); undo: the
    move's id (?undo=): the message offers "Undo" while that move can still be recovered; restored, restored_more: the
    same after "Recover" or "Undo" ("Recovered: <name>.")."""
    from . import trash as TR

    try:
        n = max(25, min(int(n), 100000))
    except (TypeError, ValueError):
        n = 25
    try:
        bn = max(25, min(int(bn), 100000))
    except (TypeError, ValueError):
        bn = 25
    q = (q or '').strip()[:200]
    if view == 'trash':
        view, group = 'runs', 'trash'  # an address from before the Trash became a filter
    view = view if view == 'batches' else 'runs'
    group = group if group in GROUP_NAMES or group == 'trash' else ''
    in_trash = group == 'trash'
    from . import names as NM

    settled()  # first: what is read below is then as new as the rows
    nm = NM.snapshot(s)  # #93: each names file and the job files read once for the page
    bk = BK.listing(s, nm)  # first: it reads each PDF's Title, which the rows' names use
    idx = index(s, nm)
    active = any(j['status'] in jobs.ACTIVE for j in nm.jobs())
    B = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>PDF Accessibility Remediation</title><link rel="stylesheet" href="/app/palette.css"><link rel="stylesheet" href="/app/panel.css">'
        '<script src="/app/shared.js"></script><script src="/app/home.js"></script></head>',  # 15: in the head; the calls below draw
        '<body class="pp-page hm-page" data-home="1"><a class="skip" href="#main">Skip to the content</a>',
        '<header class="top hm-top"><div class="hm-top-t"><h1>PDF Accessibility Remediation</h1>'
        '<p>Preparing PDFs for WCAG 2.1 AA and ADA Title II</p></div><nav aria-label="Settings">'
        f'<a class="pp-btn hd-home" href="/settings" title="Settings">{GEAR}<span class="vh">Settings</span></a></nav></header>'  # #87: Settings
        '<main id="main" tabindex="-1">',
    ]
    if test:
        B.append('<p class="pp pp-bar">Test: saved replies, no AI request.</p>')
    # the PDFs added through the drop zone (samples/ is never listed: P3). Patrick's test, 2026-11-07 (Q1, Q3, Q4): one
    # drop zone for several PDFs; a new PDF comes first, highlighted, with its name box open (home.js); Edit name in place.
    new = [k for k in (added or '').split(',') if k] if added else []
    bk = sorted(bk, key=lambda b: b['key'] not in new)  # the PDFs just added first, in the list's own order otherwise
    B.append(
        '<section class="pp hm-card" aria-labelledby="hm-books-h"><h2 id="hm-books-h">Upload a PDF</h2>'
        '<div class="hm-drop" id="hm-drop"><svg class="hm-drop-i" aria-hidden="true" focusable="false" viewBox="0 0 24 24" width="28" height="28">'
        '<path d="M12 16V4m0 0-5 5m5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg><div class="hm-drop-t"><div class="hm-drop-r">'
        '<button type="button" id="hm-choose" class="pp-primary">Choose PDFs</button> <span>or drag PDFs here</span></div>'
        '<p class="pp-note" id="hm-drop-n">A copy goes into the app\'s folder; the file you choose is not changed.</p></div>'
        '<input type="file" id="hm-file" accept="application/pdf,.pdf" multiple hidden tabindex="-1" aria-hidden="true"></div>'
        '<div id="hm-msg" class="pp-msg" tabindex="-1" hidden></div>'
    )
    ab = [b for b in bk if b['key'] in new]
    if ab:
        B.append(
            '<p id="hm-added" hidden>'
            + (f'Added "{E(ab[0]["name"])}"' if len(ab) == 1 else f'Added {len(ab)} PDFs')
            + '</p>'
        )  # R7: shown only with an upload's problems, else announced (home.js)
    elif renamed and next((b for b in bk if b['key'] == renamed), None):
        B.append(
            f'<p id="hm-added" hidden>The PDF is now named "{E(next(b for b in bk if b["key"] == renamed)["name"])}".</p>'
        )
    elif trashed or restored:
        from . import batches as BT

        names = lambda x: [x] if isinstance(x, str) else x
        if trashed:  # #93 (Patrick's test of the app): what was moved, by its name
            u = undo if TR.can_undo(s, undo) else None  # #96: the message offers "Undo" for this very move
            line = BT.trashed_line(names(trashed), trashed_more)
        else:
            u, line = (
                None,
                BT.trashed_line(names(restored), restored_more, said='Recovered'),
            )  # #96: after "Recover" or "Undo", what came back
        if line:
            B.append('<p id="hm-added" hidden' + (f' data-undo="{E(u)}"' if u else '') + f'>{line}</p>')
    B.append('<form id="hm-batch" method="get" action="/new-batch">')
    if bk:
        B.append(
            '<div class="pp-tw" tabindex="0" role="region" aria-labelledby="hm-books-h"><table class="hm-t hm-pdfs"><thead><tr>'
            '<th scope="col" class="hm-sel">Select</th><th scope="col">PDF</th><th scope="col">Pages</th><th scope="col">Size</th><th scope="col">Action</th></tr></thead><tbody>'
        )
        for i, b in enumerate(bk):
            cid = f'hm-sel-{i}'
            cant = BK.cant_start(b)
            note = (
                f' <span class="pp-note">{cant[0]}</span>'
                if cant
                else ' <span class="pp-note">This PDF couldn\'t be read.</span>'
                if b['unreadable']
                else ''
            )
            act = (
                ''
                if cant
                else f'<button type="button" data-dialog="/api/form?what=run&amp;book={E(b["key"])}" aria-describedby="{cid}-n">New run</button> '
            ) + menu(
                f'{cid}-m',
                b['name'],
                [
                    ('Edit name', {'data-edit': 'pdf', 'data-key': b['key']}),
                    ('Move to Trash', {'data-trash': 'pdf', 'data-key': b['key']}),
                ],
            )
            sel = (
                ''
                if cant
                else f'<input type="checkbox" name="book" value="{E(b["key"])}" id="{cid}" aria-labelledby="{cid}-n">'
            )
            B.append(
                '<tr'
                + (' class="hm-new" data-new="1"' if b['key'] in new else '')
                + f'><td class="hm-sel">{sel}</td><th scope="row" id="{cid}-n">'
                f'{book_cell(b["name"], b["file"])}{note}</th>'
                f'<td>{b["pages"] if b["pages"] is not None else "not counted"}</td><td class="pp-nw">{E(BK.size_words(b["size"]))}</td><td class="hm-acts">{act}</td></tr>'
            )
        B.append('</tbody></table></div>')
        B.append(
            '<div class="pp-row"><button type="submit" id="hm-batch-b">New batch</button>'
            '<span class="pp-note" id="hm-batch-n">Select two or more PDFs first.</span>'
            # shown while a PDF is ticked (home.js), at the row's right end; trash.js moves the ticked ones
            '<button type="button" id="hm-bulk" class="pp-btn hd-home" data-trash="pdfs" aria-label="Move selected PDFs to Trash" '
            f'title="Move selected PDFs to Trash" hidden>{TRASH}</button></div>'
        )
    B.append('</form></section>' + call('homeAdded'))
    first = active_jobs(
        s, nm
    )  # #93: the list drawn from the page itself, no "Loading…"; #203: after Upload a PDF, so adding a PDF comes first
    B.append(
        '<section class="pp hm-card" id="hm-act-sec" aria-labelledby="hm-act-h"'
        + ('' if active else ' hidden')
        + '><h2 id="hm-act-h">Active Work</h2><p class="pp-note">'
        + E(ACT_LINE)
        + '</p><div id="hm-active">'
        + ('' if first is not None else '<p>Loading…</p>')
        + '</div></section>'
        '<div id="hm-live" class="pp-sr" role="status" aria-live="polite" aria-atomic="true"></div>'
        + (first_answer('hm-first', first) if first is not None else '')
        + call('homeActive')
    )
    # My Workspace: single runs or batches, searched and filtered by status group
    ql = q.casefold()
    runs_ = [r for r in idx['runs'] if not r['batch']]
    if q:
        runs_ = [
            r
            for r in runs_
            if ql in (r['book'] or '').casefold()
            or ql in (r['file'] or '').casefold()
            or ql in r['run'].casefold()
            or ql in (r.get('name') or '').casefold()
        ]  # the plain name and the label both match
    bs = idx['batches']
    if q:
        bs = [b for b in bs if ql in b['label'].casefold() or ql in b['name'].casefold()]  # both names match
    for r in runs_:
        r['group'] = group_of(r)
    items = runs_ if view == 'runs' else bs
    counts = {g: sum(1 for x in items if x.get('group') == g) for g in GROUP_NAMES}
    if in_trash:
        items = TR.listing(s, nm, q, view)  # #96: the Trash of the pressed view's kind, searched by name
    elif group:
        items = [x for x in items if x['group'] == group]
    # Demo, 2026-12-07: "Trash (N)" ends the status row (grey top bar), a filter like the status groups: the Trash of the
    # view the switch has pressed, N its whole count (no search); the switch keeps its pressed button there
    vq = view if view != 'runs' else None
    tr_link = (
        f'<a class="pp-btn hm-f hm-f-trash" href="{E(qs(view=vq, q=q, group="trash"))}" aria-current="{"true" if in_trash else "false"}">'
        f'Trash ({TR.count(s, view)})</a>'
    )
    B.append(
        '<section class="pp hm-card hm-c-ws" aria-labelledby="hm-runs-h"><h2 id="hm-runs-h">My Workspace</h2>'
        '<form method="get" action="/" class="hm-ws" role="search" aria-label="My Workspace">'
        f'<input type="hidden" name="group" value="{E(group)}">'
        '<div class="hm-switch" role="group" aria-label="Show">'
        + ''.join(
            f'<button type="submit" name="view" value="{v}" aria-pressed="{"true" if view == v else "false"}">{w}</button>'
            for v, w in (('runs', 'Single Runs'), ('batches', 'Batches'))
        )
        + '</div>'
        f'<div class="hm-search"><label for="hm-q">Search by {"Name" if in_trash else "PDF or Run Name" if view == "runs" else "Batch Name"}</label> '
        f'<input type="search" id="hm-q" name="q" value="{E(q)}"> <button type="submit" name="view" value="{view}">Search</button></div></form>'
        '<div class="hm-filter" role="group" aria-label="Filter by Status">'
        + f'<a class="pp-btn" href="{E(qs(view=vq, q=q))}" aria-current="{"true" if not group else "false"}">All ({sum(counts.values())})</a>'
        + ''.join(
            f'<a class="pp-btn hm-f hm-f-{g}" href="{E(qs(view=vq, q=q, group=g))}" aria-current="{"true" if group == g else "false"}">'
            f'{E(w)} ({counts[g]})</a>'
            for g, w in GROUPS
        )
        + tr_link
        + '</div>'
    )
    what = 'item' if in_trash else {'runs': 'run', 'batches': 'batch'}[view]
    plural = (
        lambda k: f'{k} {what}'
        + ('' if k == 1 else 'es' if what == 'batch' else 's')
        + (' in the Trash' if in_trash else '')
    )
    lim = bn if view == 'batches' else n
    shown = items[:lim]
    # T1 (Patrick, 2026-11-07): parts joined by a middle dot: "7 runs · Not Started", "3 batches matching "x" · Done"
    B.append(
        f'<p class="pp-note">{plural(len(items))}'
        + (f' matching "{E(q)}"' if q else '')
        + (f' · {GROUP_NAMES[group]}' if group and not in_trash else '')
        + (f' · the newest {len(shown)} are shown' if len(shown) < len(items) else '')
        + '</p>'
    )
    if in_trash:
        B.append(f'<p class="pp-note">{E(TR.NEVER_DELETES)}</p>')  # #203: even when it is empty
    if shown and in_trash:
        B.append(trash_table(shown))
    elif shown and view == 'runs':
        trashed = TR.pdfs_in_trash(s)  # #203: one read of the log for every row's menu
        B.append(
            '<div class="pp-tw" tabindex="0" role="region" aria-label="Single Runs Table"><table class="hm-t"><thead><tr><th scope="col">Run</th>'
            '<th scope="col">Status</th><th scope="col">Pages</th><th scope="col">Date Created</th><th scope="col">Action</th></tr></thead><tbody>'
        )
        for r in shown:  # Q5 (Patrick's test, 2026-11-07): the pill alone; Pages; no AI Cost (it is on the run page)
            label = r.get('name') or r['run'].split('/')[-1]
            rid = 'hm-r-' + hashlib.sha1(r['run'].encode()).hexdigest()[:10]
            B.append(
                f'<tr><th scope="row" id="{rid}"><span class="hm-run">{E(label)}</span>{book_cell(r["book"], r["file"])}</th><td>{pill(r["group"], r["words"] if r["status"] in WORDED else None)}</td>'
                f'<td>{E(pages_words(r.get("pages")))}</td><td class="pp-nw">{E(D.day(r["when"]) if r["when"] else "date not recorded")}</td>'
                f'<td class="hm-acts"><a class="pp-btn" href="{E(run_href(r["run"]))}" aria-describedby="{rid}">Open</a> '
                + menu(
                    f'{rid}-m',
                    label,
                    (
                        [
                            (
                                'New run of this PDF',
                                {'data-dialog': '/api/form?what=run&run=' + urllib.parse.quote(r['run'])},
                            )
                        ]
                        if can_new_run(s, r, trashed)
                        else []
                    )
                    + [
                        ('Edit name', {'data-edit': 'run', 'data-run': r['run']}),
                        ('Move to Trash', {'data-trash': 'run', 'data-run': r['run']}),
                    ],
                )
                + '</td></tr>'
            )
        B.append('</tbody></table></div>')
    elif shown:
        B.append(
            '<div class="pp-tw" tabindex="0" role="region" aria-label="Batches Table"><table class="hm-t"><thead><tr><th scope="col">Batch</th>'
            '<th scope="col">Status</th><th scope="col">Pages</th><th scope="col">Date Created</th><th scope="col">Action</th></tr></thead><tbody>'
        )
        for b in shown:
            bid = 'hm-b-' + hashlib.sha1(b['label'].encode()).hexdigest()[:10]
            B.append(
                f'<tr><th scope="row" id="{bid}"><span class="hm-run">{E(b["name"])}</span></th><td>{pill(b["group"], b["state"])}</td>'
                f'<td>{E(pages_words(b.get("pages"), b.get("pages_missing") or 0))}</td><td class="pp-nw">{E(D.day(b["when"]) if b["when"] else "date not recorded")}</td>'
                f'<td class="hm-acts">'
                + (
                    f'<button type="button" data-dialog="/api/form?what=batch&amp;saved={E(urllib.parse.quote(b["label"], safe=""))}" '  # T4: a saved
                    f'aria-describedby="{bid}">Open</button> '
                    if b.get('saved')
                    #   batch opens its pop-up
                    else f'<a class="pp-btn" href="/batch/{E(urllib.parse.quote(b["label"], safe=""))}/" aria-describedby="{bid}">Open</a> '
                )
                + menu(
                    f'{bid}-m',
                    b['name'],
                    [
                        ('Edit name', {'data-edit': 'batch', 'data-label': b['label']}),
                        ('Move to Trash', {'data-trash': 'batch', 'data-label': b['label']}),
                    ],
                )
                + '</td></tr>'
            )
        B.append('</tbody></table></div>')
    if len(items) > lim:
        more = qs(
            view=view if view != 'runs' else None,
            q=q,
            group=group,
            n=n + 25 if view != 'batches' else n,
            bn=bn + 25 if view == 'batches' else bn,
        )
        B.append(
            f'<p><a class="pp-btn" href="{E(more)}#hm-more" id="hm-more">Show more {"from the Trash" if in_trash else "runs" if view == "runs" else "batches"}</a></p>'
        )
    B.append(
        '</section></main>'
        + (first_answer('hm-open', opened) if opened else '')
        + call('home')
        + '<script src="/app/trash.js" defer></script></body></html>'
    )  # trash.js draws nothing until it is used
    return '\n'.join(B)


def trash_table(items):
    """The Trash view's table (#96): what was moved and what it was, where it came from in plain words, when, and "Recover"
    (named by its row, as "Open" is), or why it can't be recovered. trash.js acts on data-putback."""
    B = [
        '<div class="pp-tw" tabindex="0" role="region" aria-label="Trash Table"><table class="hm-t"><thead><tr><th scope="col">Item</th>'
        '<th scope="col">Moved From</th><th scope="col">Date Moved</th><th scope="col">Action</th></tr></thead><tbody>'
    ]
    for it in items:
        tid = 'hm-t-' + hashlib.sha1(it['id'].encode()).hexdigest()[:10]
        what = (
            book_cell(it['book'], it['file'])
            if it.get('book')
            else f'<span class="hm-file">Source PDF: {E(it["file"])}</span>'
            if it.get('file')
            else ''
        )
        act = (
            f'<button type="button" data-putback="{E(it["id"])}" aria-describedby="{tid}">Recover</button>'
            if not it.get('why')
            else f'<span class="pp-note hm-why">{E(it["why"])}</span>'
        )
        B.append(
            f'<tr><th scope="row" id="{tid}"><span class="hm-run">{E(it["name"])}</span><span class="hm-file">{E(it["kind"])}</span>{what}</th>'
            f'<td>{E(it["came_from"])}</td><td class="pp-nw">{E(D.when(it["at"]) if it.get("at") else "date not recorded")}</td>'
            f'<td class="hm-acts">{act}</td></tr>'
        )
    B.append('</tbody></table></div>')
    return ''.join(B)


def page_top(h1, facts=None, extra='', rest='', facts_id='', end=''):
    """The top of every page but the home page and the Review Page (Patrick, 2026-12-22: no bar across the page): "Home
    page" and right below it the page's other button (`extra`: the way back to the run, the PDF list's button), the page's
    name beside them, and its facts under the name. The buttons are the app bar's own nav, so with_appbar adds none.
    h1, facts (a <dl>'s contents, or None: no facts), rest (lines under the facts) and end (a button at the right end of the
    name's row, over the cards' right edge: the Settings page's "Dark mode"): escaped HTML."""
    return (
        f'<header class="top pp-head pp-hd pp-run-hd hdr-bl"><div class="hd-in"><div class="hd-row">{appbar(extra=extra)}<h1>{h1}</h1>{end}</div>'
        + (
            f'<dl class="hd-facts"{f" id={chr(34)}{facts_id}{chr(34)}" if facts_id else ""}>{facts}</dl>'
            if facts is not None
            else ''
        )
        + rest
        + '</div></header>'
    )


HOME_IN_BAR = 'data-appbar="bar"'  # on the bar of a page whose own bar holds "Home page" (server.py with_appbar)

HOUSE = (
    '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">'
    '<path d="M3 11.2 12 4l9 7.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M5.5 9.5V20h5v-5.5h3V20h5V9.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>'
)


def home_btn(id_=''):
    """#223 B3: "Home page" as an outlined house button (34 px square), its name spoken and shown on hover; the same in
    every place the app draws it (panel.js and review/page.html draw the same markup)."""
    return (
        f'<a class="pp-btn hd-home" href="/" title="Home page"{f" id={chr(34)}{id_}{chr(34)}" if id_ else ""}>'
        f'{HOUSE}<span class="vh">Home page</span></a>'
    )


RUNPAGE = (
    '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">'
    '<path d="M6 3.5h8l4 4V20.5H6z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M14 3.5v4h4" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M9 12.5h6M9 16h4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'
)


def run_btn(base):
    """ "Back to the run page" as an outlined page button, the house's size, its name spoken and shown on hover: beside the
    house on the evaluation page and review.md's page. `base`: the run's address."""
    return (
        f'<a class="pp-btn hd-home hd-run" href="{E(base)}" title="Back to the run page">'
        f'{RUNPAGE}<span class="vh">Back to the run page</span></a>'
    )


GEAR = (
    '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 '
    '1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 '
    '1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 '
    '1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 '
    '1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>'
)  # the home page's "Settings"
SUN = (
    '<svg class="st-sun" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>'
)
MOON = (
    '<svg class="st-moon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true" focusable="false"><path d="M20.5 13.2A8.5 8.5 0 1 1 10.8 3.5a6.8 6.8 0 0 0 9.7 9.7z"/></svg>'
)


def theme_btn(theme):
    """The Settings page's "Dark mode" switch, at the right end of its title's row (Patrick, 2026-12-24: moved from the home
    page; the only one, and it sets every page). `theme`: the saved choice, or None (the computer's own setting, which only
    the browser knows: settings.js theme(), called right after the button, sets the switch from it before the first frame)."""
    on = theme == 'dark'
    return (
        f'<button type="button" class="pp-btn hd-home st-theme" id="st-theme" role="switch" aria-checked="{"true" if on else "false"}" '
        f'title="Switch to {"light" if on else "dark"} mode">{SUN}{MOON}<span class="vh">Dark mode</span></button>'
        + call('theme')
    )


TRASH = (
    '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true" focusable="false"><path d="M4 6.5h16"/><path d="M9 6.5V4.5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>'
    '<path d="M6 6.5l.8 13a1 1 0 0 0 1 1h8.4a1 1 0 0 0 1-1l.8-13"/><path d="M10 11v5.5M14 11v5.5"/></svg>'
)  # the PDF list's "Move selected PDFs to Trash"
LIST = (
    '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">'
    '<path d="M4 6.5h16M4 12h16M4 17.5h16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'
)  # "Show/Hide the PDF list" (batches.py)


def appbar(extra=''):
    """The app bar on every page the app serves except the home page itself (P1), right after the skip link: "Home page"
    as a button (P5; a house from #223), and after it the page's other button (`extra`), as the batch page's PDF list."""
    return '<nav class="pp-appbar" aria-label="App">' + home_btn() + extra + '</nav>'
