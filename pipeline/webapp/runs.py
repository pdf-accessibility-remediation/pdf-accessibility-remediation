"""webapp/runs.py: a finished run as the panel shows it, and the commands its buttons start. Everything comes from the
run folder (record.json, review.md, reviews/) and the job files; the commands are review_workorder.py's own.

    Review again                  review_workorder.py <run> --reopen [--pdf P] --no-browser --return-to <run page>
    … from session N / the AI     the same with --from N / --from ai (and --discard-open after the person confirms)
    Apply session N               review_workorder.py <run> --apply [--pdf P]
    (before the first review of an unpinned run) review_workorder.py <run> --pin [--pdf P], then the review

--pdf is added only when the run's input is not where the pipeline can find it: a tagged book never pinned (the record
names no path), or a basis whose path no longer holds the file. The original is then found by its sha256 in samples/
and uploads/ (read only; sha256s cached in <jobs>/sha256-cache.json by path, size and mtime).
"""

import os, re, sys, json, signal, hashlib, datetime, urllib.parse
from review import sessions as S
from lib import dates as D, release as REL, costs
from . import config, failures, jobs, logs, books as BK


def load(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ ready to ship, never None or "unknown"
READY_MD = re.compile(
    r'^\*\*Ready to ship\?\*\*(?: (Yes|No))?\s*$', re.I
)  # older runs: "… Yes|No"; from 2026-11 the label alone
STATUS_MD = re.compile(r'^\*\*Status:\*\* (.*?)\s*$')


def ready(R, rec):
    """{'answer': 'Yes' | 'No' | None, 'lines': [...], 'source': ...}: the record's glance, else review.md's Overview, else
    'not recorded for this run'."""
    g = (rec or {}).get('glance')
    if isinstance(g, dict) and isinstance(g.get('ship'), list):
        try:  # never a stored `ready`: the PAC and screen-reader lines, ready and the status are
            from lib import glance as G  # worked out now from release/ (cheap: no PDF is opened)
            from . import manualpage  # as the evaluation page reads it: a changed file is never Ready (K1)

            g = (
                manualpage.app_glance(R, rec, g) if R and os.path.isdir(R) else G.with_release(g, rec, REL.load(R, rec))
            )  # (no run folder: nothing to look in)
        except (ValueError, KeyError, TypeError, OSError):  # release/ unreadable: never Ready, and never says so (J2)
            g = dict(
                g,
                ready=False,
                status={
                    'name': 'Not Ready',
                    'text': 'Not Ready (the evaluation records could not be read)',
                    'current': {'name': 'Not Ready', 'issues': 0},
                },
            )  # the Ship gate reads it too (L3)
        return {
            'answer': 'Yes' if g['ready'] else 'No',
            'lines': [f'{x["what"]}: {x["text"]}' for x in g.get('ship') or []],
            'status': (g.get('status') or {}).get('text'),
            'current': ((g.get('status') or {}).get('current') or {}).get('name') or 'Not Ready',
            'source': 'record.json',
        }  # current: the current version's own status (the Ship gate, stage 4; L3)
    try:
        md = open(os.path.join(R, 'review.md'), encoding='utf-8').read().splitlines()
    except OSError:
        md = []
    for i, l in enumerate(md):
        m = READY_MD.match(l)
        if m:
            lines = []
            for x in md[i + 1 :]:
                if not x.startswith('- '):
                    break
                lines.append(x[2:].removeprefix('✓ '))
            st = next((s.group(1) for x in reversed(md[:i]) if (s := STATUS_MD.match(x))), None)
            # no Yes/No after the label: the status line above it says (Yes only when the status is Ready, as glance's `ready`)
            ans = m.group(1) or ('Yes' if st and st.split(' · ')[0] == 'Ready' else 'No' if st else None)
            return {'answer': ans, 'lines': lines, 'status': st, 'source': 'review.md'}
    return {'answer': None, 'lines': [], 'source': None, 'text': 'not recorded for this run'}


# ------------------------------------------------------------------ the original, by sha256
def find_original(s, sha, name=None):
    """A PDF in samples/ or uploads/ whose sha256 is sha (files named `name` are tried first), or None. Dot-folders are
    left out (uploads/.incoming holds unfinished uploads); hashes come from the shared cache (webapp/books.py hashes)."""
    from . import books

    cands = books.pdfs_in(s['samples']) + books.pdfs_in(s['uploads'])
    cands.sort(key=lambda p: (os.path.basename(p) != name, p))
    found = []
    books.hashes(s, cands, stop=lambda p, h: h == sha and not found.append(p))
    return found[0] if found else None


def own_pdf(R):
    """The run's own original PDF (R17: <run>/source/), or None: a run made before R17 finds its original by sha256."""
    return S.own_source(R)


def own_sha(s, R):
    p = own_pdf(R)
    if not p:
        return None
    from . import books as BK

    return BK.hashes(s, [p]).get(p)


def input_of(R, rec):
    """Where this run's next review reads its PDF from, before any search (shared by pdf_needed and the Trash's per-run
    warning, webapp/trash.py effect): {'kind': 'copy'} its own intake copy; {'kind': 'path', 'path'} the existing file its
    review basis names (for a tagged PDF, the original itself); {'kind': 'lost', 'why'} its own intake result is missing;
    {'kind': 'unknown', 'why'} its record names no sha256; {'kind': 'find', 'sha', 'name'} the original, found by sha256."""
    b = S.basis(R)
    if b and os.path.exists(os.path.join(S.P(R)['audit'], 'digest.json')):
        if os.path.isfile(os.path.join(R, '_intake', 'intake.pdf')):
            return {'kind': 'copy'}
        inp = b.get('input') or {}
        if inp.get('path') and os.path.isfile(inp['path']):
            return {'kind': 'path', 'path': inp['path']}
        sha = inp.get('sha256')
        if (
            inp.get('path') and os.path.basename(os.path.dirname(inp['path'])) == '_intake'
        ):  # the run's own intake result
            return {
                'kind': 'lost',
                'why': (
                    f"this run's input, {inp['path']} (its intake result, sha256 {(sha or '')[:16]}), is missing: it was made by "
                    'intake and is not in samples/; the run cannot be reviewed again without it'
                ),
            }
    else:
        if ((rec.get('intake') or {}).get('result') or {}).get('pdf'):
            return {'kind': 'copy'}
        sha = ((rec.get('workorder') or {}).get('source') or {}).get('sha256') or (rec.get('document') or {}).get(
            'sha256'
        )
    if not sha:
        return {
            'kind': 'unknown',
            'why': "This run's record doesn't say which PDF it was made from, so its original PDF can't be found.",
        }
    return {'kind': 'find', 'sha': sha, 'name': (rec.get('document') or {}).get('file')}


def pdf_needed(s, R, rec):
    """(--pdf path or None, refusal or None) for this run's next review command."""
    i = input_of(R, rec)
    if i['kind'] in ('copy', 'path'):
        return None, None
    if i['kind'] in ('lost', 'unknown'):
        return None, i['why']
    sha, name = i['sha'], i['name']
    if own_sha(s, R) == sha:
        return own_pdf(R), None  # R17: the run's own copy
    p = find_original(s, sha, name)
    if p:
        return p, None
    if moved_words(s, sha):
        return None, moved_words(s, sha)
    return None, not_found_words(name)


def not_found_words(name):
    return (
        f"The book's original PDF ({name or 'its file'}) wasn't found in the folder of original PDFs or of uploads. "
        'Put a copy of it in one of them, then try again.'
    )


BACK_WAY = (
    'recover it from Trash in My Workspace on the home page, or upload the same PDF again with "Choose PDFs"'  # #96
)
MOVED = (
    'The original PDF was moved to the Trash. "Review again" requires it: to continue, '
    + BACK_WAY
    + ', then try again.'
)


# #93: an upload is found again by its content; #96: Recover
def moved_words(s, sha):
    """The plain sentence for an original PDF a person moved to the Trash (#45 D8), when the app's move log says so."""
    from . import trash as TR

    return MOVED if sha and TR.moved_pdf(s, sha) else None


# ------------------------------------------------------------------ the panel's view of a run
def live_review(s, run, al=None):
    """The run's open review page: a work-order review, or the OCR-only page (review_ocr.py --serve). al: the jobs as the
    caller already read them (#93)."""
    for j in reversed(al if al is not None else jobs.all_jobs(s['jobs'])):
        if j['run'] == run and j['kind'] in jobs.PERSON and j['status'] == 'running':
            return j
    return None


SEEN_MAX = 500  # ids a lighter check reads (the parameter is cut at 40 characters each)
JOB_ID = re.compile(r'[0-9A-Za-z_-]{1,64}')


def view_context(s, nm=None):
    """One answer's view of the queue (#93, fix 1): the jobs read once (through the request's names snapshot nm), each queued
    job's place in line (1-based, in the jobs folder's order, as jobs.position() and tick() count it: every job, not only
    the ones the answer shows), the running batch and the running counted jobs (what a queued job waits for)."""
    from . import names as NM

    nm = nm or NM.snapshot(s)
    al = nm.jobs()
    return {
        'nm': nm,
        'pos': jobs.places(al),
        'batch': next((x for x in al if x['status'] == 'running' and x['kind'] == 'batch'), None),
        'running': [x for x in al if x['status'] == 'running' and x.get('counted', True)],
    }


def changing_jobs(al, seen=''):
    """The home page's lighter check (#93, fix 3; review 02 H1): every job whose status can still change (jobs.can_change),
    and every job named in seen (the ids the page last saw in one of those statuses), in the jobs' own order. seen is cut
    at SEEN_MAX × 40 characters before it is split, only its first SEEN_MAX ids are read, each must be job-id characters,
    and an id is only compared with the jobs' own (never joined onto a path)."""
    want = {x for x in str(seen or '')[: SEEN_MAX * 40].split(',')[:SEEN_MAX] if JOB_ID.fullmatch(x)}
    return [j for j in al if jobs.can_change(j) or j['id'] in want]


def job_view(s, j, with_text=False, offset=0, ctx=None):
    """A job for the page: no environment, no log lines and no command (the page shows none: the log stays on disk, at
    `log`); its steps in plain words, the step running now, its title (what happened), and for a failure the reason.
    ctx: the answer's view_context() (the jobs check), so the queue and the names are read once for every job in it."""
    from . import names as NM

    nm = ctx['nm'] if ctx else NM.snapshot(s)
    text = jobs.read_log(s['jobs'], j['id'], job=j if ctx else None)[0]
    R = jobs.run_dir(j, s['runs'])
    v = {
        k: j.get(k)
        for k in (
            'id',
            'kind',
            'run',
            'status',
            'created',
            'started',
            'ended',
            'exit',
            'url',
            'paid',
            'after',
            'then_job',
            'note',
            'what',
            'first',
            'book_name',
            'run_name',
        )
    }
    if j['kind'] in ('estimate', 'batch-estimate') and j['status'] == 'failed' and j.get('exit') == 4:
        v['status'] = 'done'  # D4: stopped to ask the language (run_api.sh exit 4), not a failure
    if j.get('child'):  # Bring back an edited PDF: the new run it made, once there is one
        C = os.path.join(s['runs'], *str(j['child']).split('/'))
        v['child_url'] = run_url(s, C) if os.path.isdir(C) else None
    steps = logs.steps(text)
    v.update(
        position=ctx['pos'].get(j['id']) if ctx else jobs.position(s['jobs'], j['id']),
        steps=[dict(x, words=logs.plain(x['label'])) for x in steps],
        outcome=logs.outcome(text),
        log=shown_path(jobs.log_path(s['jobs'], j['id'])),
    )
    if j['kind'] in jobs.PERSON and j['status'] == 'running':  # the OCR-only page has no Finish
        v['past_finish'] = j['kind'] == 'review' and jobs.review_past_finish(R, j.get('started'))
    if j['status'] == 'interrupted' and j['kind'] in ('apply', 'review', 'ocr'):
        v['interrupted'] = after_interrupt(R, j)
    v['step'] = logs.now_step(j['kind'], steps) if j['status'] == 'running' else None
    v['title'] = title(R, j, v)
    v['action'] = action(j)
    v['heading'] = heading(j)
    v['result'] = result(R, j, v)
    if v.get('past_finish') and R:
        v['heading'], v['applying_since'] = applying(R, j)  # its card is the apply's from Finish on
    if j.get('book_sha'):
        v['book_name'] = nm.book_name(j['book_sha'], j.get('book_file'))
    elif j['kind'] == 'batch' or (j['run'].startswith('batches/') and j['run'].count('/') == 1):
        v['book_name'] = 'Batch ' + nm.shown_run(j['run'])
    elif not v['book_name'] and R:
        v['book_name'] = book_of(s, j['run'], R, [], nm)[0]  # a job made without it: never the run's folder
    v['run_name'] = nm.shown_run(j['run'])
    if j['status'] == 'queued':  # what it waits for, by its plain name (Patrick, 2026-11-06)
        if ctx:
            cur = ctx['batch'] or next((x for x in ctx['running'] if jobs.related(x['run'], j['run'])), None)
        else:
            al = nm.jobs()  # a batch runs alone (D1): a run waits for it by name;
            cur = next((x for x in al if x['status'] == 'running' and x['kind'] == 'batch'), None) or next(
                (
                    x
                    for x in al
                    if x['status'] == 'running' and x.get('counted', True) and jobs.related(x['run'], j['run'])
                ),
                None,
            )
        if cur:
            v['waiting_for'] = (
                'the batch ' if cur['kind'] == 'batch' or cur['run'].startswith('batches/') else 'the run '
            ) + f'"{nm.shown_run(cur["run"])}"'  #   else its place in line (3 runs at once)
    ds = designed_stop(j)  # U4: a designed stop is never Failed
    if ds:
        v['status'] = 'done' if ds == 'asked' else 'stopped'
    v['reason'] = reason(v, text) if v['status'] in ('failed', 'interrupted') else None
    v['detail'] = (
        {'exit': j.get('exit'), 'log': v.get('log')} if v['status'] in ('failed', 'interrupted') else None
    )  # folded "Details" only
    if with_text:
        t, nxt = jobs.read_log(s['jobs'], j['id'], offset)
        v.update(text=t, next=nxt)
    return v


def applying(R, j):
    """(heading, start time) of a review job past Finish: the heading an apply's own job has, and when the review was
    finished (the job's start is when the page was opened, which can be hours earlier)."""
    ss = [
        x
        for x in S.sessions(R)
        if x and x.get('status') in ('finished', 'applied') and (x.get('finished') or '') >= (j.get('started') or '')
    ]
    if ss:
        return heading({'kind': 'apply', 'what': f'Apply {S.label(ss[-1]["id"])}'}), ss[-1]['finished']
    try:
        at = datetime.datetime.fromtimestamp(os.path.getmtime(os.path.join(R, 'review.json'))).isoformat(
            timespec='seconds'
        )
    except OSError:
        at = None  # a re-apply whose session is not written yet
    return heading({'kind': 'apply', 'what': 'Apply', 'first': True}), at


def dropped(rv):
    """A finished review's decisions its last check did not accept ([{where, why}]), which the apply leaves out: the run
    page says so (the review page closes at once after Finish)."""
    return [
        {'where': str(x.get('where') or ''), 'why': str(x.get('why') or '')}
        for x in (rv or {}).get('dropped_on_check') or []
        if isinstance(x, dict)
    ]


def dropped_now(R, rec, ss):
    """dropped() of the newest review that counts: a finished one not applied yet, else the current result's."""
    new = S.newer(R, rec)['finished']
    if new:
        return dropped(new.get('review'))
    cur = next((x for x in ss if x and x.get('id') == S.current_id(rec)), None)
    return dropped((cur or {}).get('review') or (rec.get('review') or {}).get('workorder'))


def apply_running(js, live, lock):
    """Whether an apply of this run really runs now: its own job, a review past Finish, or the run's lock held by an apply
    (one started in a terminal). A queued, failed or stopped one is not running."""
    return (
        any(j['kind'] == 'apply' and j['status'] == 'running' for j in js)
        or bool((live or {}).get('past_finish'))
        or bool(lock and lock[1] == 'apply')
    )


def shown_path(p):
    """A file's path as a person reads it: from the repo root (runs/.app/jobs/…) when it is inside it, else absolute."""
    p = os.path.abspath(p)
    return os.path.relpath(p, config.ROOT) if p.startswith(config.ROOT + os.sep) else p


SESSION_IN = re.compile(r'session (\d+)')


def action(j):
    """The job's action, as it was asked for: "Review again from session 2"."""
    return shown(
        j.get('what')
        or {
            'apply': 'Apply',
            'review': 'Review',
            'pin': 'Pin',
            'ocr': 'Review OCR text',
            'estimate': 'Get the estimate',
            'spend': 'AI Remediation',
            'ai-estimate': 'Get an estimate for the AI draft',
            'rerun': 'Try again',
            'batch': 'Run the batch',
            'ai-retry': 'Ask the AI again',
            'ai-retry-estimate': 'Get a new estimate',
            'ocr-lang-estimate': 'Get an estimate for the AI language check',
            'ocr-lang': 'The AI language check of the scanned pages',
        }.get(j['kind'], j['kind'])
    )


def heading(j):
    """A job card's heading (Patrick, round 24 of #118): a job that processes the PDF reads "Processing: …"; a person's own
    action (a review, the OCR page, a discard) keeps its action. "Previous Jobs" keeps action()."""
    a, k = action(j), j['kind']
    test = (
        ' (test: a saved reply)'
        if '(test: a saved reply)' in a
        else ' (test: saved replies)'
        if '(test: saved replies)' in a
        else ''
    )
    if k == 'spend' and j.get('ask'):
        return 'Processing: Ask the AI for More' + test  # #179; #203: the run page's own words
    if k == 'spend' and j.get('check'):
        return 'Processing: Draft with the AI' + test  # #100
    if k == 'ai-estimate' and j.get('ask'):
        return 'Processing: Cost Estimate (Ask the AI for More)'
    if k == 'ai-estimate':
        return 'Processing: Cost Estimate (Draft with the AI)'
    if k == 'spend':
        return 'Processing: AI Request' + test
    if k == 'ai-retry':
        return 'Processing: Asking the AI Again'  # #151
    if k == 'ai-retry-estimate':
        return 'Processing: New Cost Estimate'
    if k == 'ocr-lang-estimate':
        return 'Processing: Cost Estimate (AI Language Check)'  # #211
    if k == 'ocr-lang':
        return 'Processing: AI Language Check' + test
    if k in ('estimate', 'batch-estimate'):
        m = re.match(r'Get the estimate (\(.*\))$', a)  # "Get the estimate (Hawaiian)": the OCR language chosen
        return (
            'Processing: '
            + ('New Cost Estimate' if a == 'Get a new estimate' else 'Cost Estimate')
            + (f' {m.group(1)}' if m else '')
        )
    if k == 'apply':
        m = re.match(r'Apply (Session \d+)$', a)
        return 'Processing: Applying the Reviewed Decisions' + (f' ({m.group(1)})' if m and not j.get('first') else '')
    if k == 'rerun':
        return 'Processing: Trying Again (the saved reply is reused)'
    if k == 'replay':
        return 'Processing: PDF from the Saved Reply'
    if k == 'replay-copy':
        return 'Processing: Copying the Saved Reply and the Intake Result'
    if k == 'batch':
        return 'Processing: Batch' + test
    if k == 'summary':
        return 'Processing: Batch Summary'
    if k == 'bring_back':
        return 'Processing: Bringing Back an Edited PDF'
    if k == 'pin':
        return 'Processing: Getting the Run Ready to Review Again'  # #203: no "pin" or "re-audit" on the page
    return a


def shown(t):
    """A job line as the panel shows it, formatted when shown (so jobs recorded before the rule read the same): a session
    is "Session N", the OCR button is "Review OCR text" (a job recorded before 2026-12-24 has "Review OCR Text"), and the AI
    request of "Start remediation" is "AI Remediation" (before 2026-12-26: "Start remediation: the AI request")."""
    t = re.sub(r'\bsession (\d+)', r'Session \1', str(t)).replace(
        'the AI call', 'the AI request'
    )  # a job recorded before the wording changed
    t = t.replace('Start remediation: the AI request', 'AI Remediation')
    return t.replace('Review OCR Text', 'Review OCR text').replace(
        'Bring Back an Edited PDF', 'Bring back an edited PDF'
    )


def ocr_recorded(R, since=''):
    """The OCR verdict recorded since a time (a job's start), for its outcome line: "approved (Kim, 19:30)"; None."""
    v = (
        (((load(os.path.join(R, '_intake', 'intake.json')) or {}).get('review') or {}).get('ocr_text_approved'))
        if R
        else None
    )
    if not isinstance(v, dict) or (v.get('recorded') or '') < (since or ''):
        return None
    from lib import ocrpages

    return f'{v.get("verdict")}{" for " + ocrpages.named(v["pages"]) if v.get("pages") else ""} ({v.get("reviewer")}, {D.clock(v.get("recorded"))})'


def result(R, j, v):
    """What came of a job that has ended, in sentence case: "session 3 applied (Kim, 18:19)"; None while it is active."""
    st, out = j['status'], v.get('outcome') or ''
    at = D.clock(j.get('ended')) if D.parse(j.get('ended')) else ''
    when = f' ({at})' if at else ''
    lost = st == 'interrupted' and (v.get('interrupted') or {}).get('state') == 'done'
    if st in ('queued', 'running', 'needs-spend'):
        return None
    if st == 'superseded':
        return ('dismissed' if j.get('note') == 'dismissed' else 'replaced by a new estimate') + when
    if j['kind'] in ('estimate', 'batch-estimate') and j['status'] == 'failed' and j.get('exit') == 4:
        return 'stopped to ask the language of the scanned pages' + when
    if designed_stop(j) == 'stopped':
        return 'stopped for a person (see why on this page)' + when
    if st == 'failed':
        return 'failed' + when
    if (
        j['kind'] in ('estimate', 'batch-estimate', 'ai-retry-estimate', 'ai-estimate', 'ocr-lang-estimate')
        and st == 'done'
    ):
        return 'Ready' + when
    if j['kind'] == 'ocr-lang' and st == 'done':  # #211: what the AI answered, never "finished" alone
        from lib import ocrlang

        sv = ocrlang.saved(R) if R else None
        return (
            'language suggested'
            if sv and sv.get('lang')
            else 'no single language suggested'
            if sv
            else 'finished, but no answer was recorded'
        ) + when
    if (
        j['kind'] == 'spend' and j.get('check') and st == 'done'
    ):  # #100: the check of a hand edit, never "Ready for review"
        from lib import hecheck

        sv = hecheck.saved(R) if R else None
        if j.get('ask'):  # #179: a request's own outcome; the check's answers stay either way
            r = ((sv or {}).get('asks') or [{}])[-1]
            return (
                'answers ready'
                if r.get('outcome') == 'done'
                else 'finished, but the AI gave no answer, so the earlier answers stay'
            ) + when
        return (
            'drafts ready'
            if sv and sv.get('outcome') == 'done'
            else 'finished, but it gave no draft: ' + (hecheck.words(sv) or 'no answer was recorded')
        ) + when
    if j['kind'] in ('spend', 'rerun', 'replay', 'ai-retry') and st == 'done':
        return (
            'Ready for review'
            if R
            and os.path.isfile(os.path.join(R, 'workorder.ai.json'))
            and not os.path.isfile(os.path.join(R, 'record.json'))
            else 'finished'
        ) + when
    if st == 'interrupted' and not lost:
        return 'stopped without finishing' + when
    if j['kind'] == 'pin':
        return 'pinned' + when
    if j['kind'] == 'bring_back':  # the new run waits for its review (or was applied since)
        lab = str(j.get('child') or '').split('/')[-1] or 'a new run'
        return f'brought back as {lab}' + when
    if j['kind'] == 'discard':
        return 'discarded' + when
    if j['kind'] == 'ocr':
        got = ocr_recorded(R, j.get('started'))
        return 'closed' + when + (f'; OCR verdict recorded: {got}' if got else '; no verdict recorded')
    if j.get('first') and j['kind'] == 'review':  # a waiting run's first review: Finish writes review.json
        rv = load(os.path.join(R, 'review.json')) if R else None
        tj = j.get('then_job') or ''
        if (
            rv is None and R and (tj == 'refused' or re.fullmatch(r'\d{8}-\d{6}-\d+-apply', tj))
        ):  # its apply ran ("Try again" after 'refused'), and the report took review.json into Session 1
            try:
                rv = S.session(R, '001')
            except S.Damaged:
                rv = None
            rv = rv or {'reviewer': ((load(os.path.join(R, 'record.json')) or {}).get('review') or {}).get('reviewer')}
        after = (
            '; its apply started'
            if re.fullmatch(r'\d{8}-\d{6}-\d+-apply', tj)
            else "; its apply couldn't start"
            if tj == 'refused'
            else ', applied next'
            if j.get('auto_apply') and tj in ('', 'starting')
            else ', not applied yet'
        )  # D3
        return (
            f'review finished ({(rv or {}).get("reviewer") or "reviewer not recorded"}{", " + at if at else ""}){after}'
            if rv
            else 'closed without "Finish review"' + when
        )
    if out.startswith('saved: '):  # 85a N2: the job finished an interrupted save; nothing else was applied
        return shown('interrupted save finished: ' + out[len('saved: ') :]) + when
    m = SESSION_IN.search(out if out else (v.get('interrupted') or {}).get('text', ''))
    if not m and j.get('first') and j['kind'] == 'apply' and R and os.path.isfile(os.path.join(R, 'record.json')):
        m = SESSION_IN.search('session 1')
    if not m:
        return 'done' + when
    sid = f'{int(m.group(1)):03d}'
    try:
        who = ((S.session(R, sid) or {}).get('reviewer') if R else None) or 'reviewer not recorded'
    except S.Damaged:
        who = 'reviewer not recorded'
    done = 'left open' if out.endswith('stays open') else 'applied'
    return shown(
        f'{S.label(sid)} {done} (' + (f'{who}, {at}' if done == 'applied' else at or 'time not recorded') + ')'
    )


STOP_KINDS = ('estimate', 'batch-estimate', 'spend', 'rerun', 'replay')


def designed_stop(j):
    """A job that ended by design, not by an error (U4, Patrick 2026-11-07): 'asked' (run_api.sh exit 4: stopped to ask the
    language of the scanned pages) or 'stopped' (exit 3: intake stopped the PDF for a person, e.g. no page to tag, a
    password, PDF 2.0); None otherwise. Never shown or counted as Failed."""
    if j.get('status') != 'failed' or j.get('kind') not in STOP_KINDS:
        return None
    return (
        {4: 'asked', 3: 'stopped'}.get(j.get('exit'))
        if j['kind'] in ('estimate', 'batch-estimate') or j.get('exit') == 3
        else None
    )


def title(R, j, v):
    """What the job did, in one line (sentence case, for "Previous Jobs"):
    "Review again from session 2 → session 3 applied (Kim, 18:19)". A job card shows the two halves apart."""
    r = result(R, j, v)
    return action(j) + (f' → {r}' if r else '')


def reason(v, text=''):
    """A failed or interrupted job's reason, in the tool's own words where it gave one, never log lines."""
    if v.get('interrupted'):
        return v['interrupted']['text']
    if v['status'] == 'interrupted':
        return 'The job stopped without finishing (the computer restarted, or the job was stopped).'
    out = v.get('outcome') or ''
    if S.FALLBACK.split('.')[0] in out:
        return S.FALLBACK_PAGE  # the pin refused: the command stays in the job's log
    if out.startswith('refused: '):  # the tool's own words, without its exit code (under "Details", U4)
        x = re.sub(r'\s*\(exit \d+\)', '', out[len('refused: ') :])
        return x[:1].upper() + x[1:]
    return (
        failures.stop_reason(text) or 'The command ended with an error.'
    )  # the step it had reached (blind QA #16); its exit code and log are under "Details" (U4)


def after_interrupt(R, j):
    """An interrupted apply or review: what is left, from the run's state on disk, not from the job status (a killed wrapper
    can leave its command to finish alone). {state: apply | done | continue | none, text}."""
    if j['kind'] == 'ocr':  # nothing to finish: a verdict is written whole or not at all
        got = ocr_recorded(R, j.get('started'))
        return {
            'state': 'none',
            'text': 'The OCR Text Review page was closed without "Close without a verdict"'
            + (f'; the verdict recorded is kept: {got}.' if got else '; no verdict was recorded.'),
        }
    ss = S.read_all(R)[0] if R else []
    since = j.get('started') or ''
    applied = [x for x in ss if x.get('status') == 'applied' and (x.get('applied') or '') >= since]
    why = (
        S.history_blocked(R, load(os.path.join(R, 'record.json')) or {}) if R else None
    )  # 81a: no "Try again" or "Continue" the server refuses
    if why and os.path.exists(os.path.join(R, 'reviews', 'promoting.json')):
        return {'state': 'none', 'text': S.SAVE_WAITING}
    if why:
        return {'state': 'none', 'text': damaged_words(S.read_all(R)[1]) if S.read_all(R)[1] else LOST_PAGE}
    if os.path.exists(os.path.join(R, 'reviews', 'promoting.json')):
        return {
            'state': 'apply',
            'text': 'The apply stopped partway. "Try again" finishes it; it may apply the '
            'session again. Previous results stay in reviews/versions/.',
        }
    if applied:
        return {
            'state': 'done',
            'text': f'done (the app lost track of the job): {S.label(applied[-1]["id"])} is the current result',
        }
    u = unapplied(R)
    if u:
        return {
            'state': 'apply',
            'text': f'{u["label"].capitalize()} is finished and not applied: "Try again" applies it.',
        }
    op = [x for x in ss if x.get('status') == 'open']
    if j['kind'] == 'review' and op:
        return {
            'state': 'continue',
            'text': f'{S.label(op[-1]["id"]).capitalize()} stays open: Continue review carries on with it.',
        }
    return {'state': 'none', 'text': 'The run shows no change from this job: start it again.'}


def run_path(run):
    return os.path.join(*run.split('/'))


def original_for_edit(s, R, rec):
    """(path, None) or (None, words): the run's original PDF for Bring back an edited PDF made from the original (#194), found by
    the app and never named by the request. Tried in order: the run's own copy (source/), the copy a hand-edit child keeps
    (_handedit/), the review basis's input, then samples/ and uploads/ by sha256. A file counts only when its sha256 is the
    record's document.sha256; handedit.py checks it again."""
    from lib import editlinks as EL

    doc = rec.get('document') or {}
    want = doc.get('sha256')
    if not want:
        return None, "This run's record doesn't say which PDF it was made from, so its original PDF can't be found."
    he = EL.hand_edit(R, rec) or {}
    cands = [own_pdf(R)]
    ef = (he.get('edited') or {}).get('file') if isinstance(he.get('edited'), dict) else None
    if isinstance(ef, str) and ef:
        cands.append(os.path.join(R, '_handedit', ef))  # a hand-edit child's own source
    cands.append(((S.basis(R) or {}).get('input') or {}).get('path'))
    seen, differs = set(), False
    for p in cands:
        if not p or p in seen or not os.path.isfile(p):
            continue
        seen.add(p)
        if BK.hashes(s, [p]).get(p) == want:
            return p, None
        differs = differs or p == cands[0]
    p = find_original(s, want, doc.get('file'))
    if p:
        return p, None
    if moved_words(s, want):
        return None, moved_words(s, want)
    if differs:
        return None, (
            "This run's copy of its original PDF is not the file the run was made from, and no other copy was found in the folder "
            'of original PDFs or of uploads. Put the right copy in one of them, then try again.'
        )
    return None, not_found_words(doc.get('file'))


# ------------------------------------------------------------------ a PDF edited by hand (handedit.py, docs/hand-edits.md)
def edited_dir(s):
    """Where Bring back an edited PDF keeps its uploads: the uploads folder's .edited/, a dot-folder, so an edited copy is
    never listed as a book to remediate, searched as an original or offered by the Trash (webapp/books.py pdfs_in)."""
    return os.path.join(s['uploads'], '.edited')


def run_url(s, P):
    """The app's page of a run folder under the runs folder, or None (outside it)."""
    rel = os.path.relpath(os.path.abspath(P), os.path.abspath(s['runs']))
    if rel == '.' or rel.startswith('..'):
        return None
    return '/run/' + '/'.join(urllib.parse.quote(x, safe='') for x in rel.split(os.sep)) + '/'


def alt_changes(R, rec):
    """The alt text an edit changed on figures it left in place (lib/handedit.py changed()), for the run page of an edited copy: {'changed':
    [{page, before, after}], 'unpaired': [{page, before: [], after: []}]}, None (or an entry of None) meaning no alt text; None when nothing changed.
    A changed row whose figure got another spoken text has spoken_before and spoken_after too."""
    from lib import editlinks as EL

    he = EL.hand_edit(R, rec) or {}
    rows = lambda k: [
        {
            **{f: x.get(f) for f in ('page', 'before', 'after')},
            **{f: x[f] for f in ('spoken_before', 'spoken_after') if f in x},
        }
        for x in he.get(k) or []
        if isinstance(x, dict)
    ]
    out = {'changed': rows('alt_changed'), 'unpaired': rows('alt_unpaired')}
    return out if any(out.values()) else None


def hand_edits(s, R, rec, al=None):
    """The runs made from edited copies of this one (its hand_edits.json children), and the run this one was made from (its
    hand_edit), each with its page; None for a run with neither. al: the jobs as the caller already read them (#93). The
    states are lib/editlinks.py's, as review.html shows them; "being prepared" (a queued or running job) is the app's own."""
    from lib import editlinks as EL
    from . import names as NM

    kids = []
    nm = NM.Snapshot(s)
    shown = (
        lambda P, label: nm.shown_run(
            os.path.relpath(os.path.abspath(P), os.path.abspath(s['runs'])).replace(os.sep, '/')
        )
        if P
        else label
    )
    busy = {
        str(j.get('child'))
        for j in (al if al is not None else jobs.all_jobs(s['jobs']))
        if j['kind'] == 'bring_back' and j['status'] in ('queued', 'running')
    }
    for c in EL.copies(R):
        P = c['run'] or ''
        st = c['state']
        rel = os.path.relpath(os.path.abspath(P), os.path.abspath(s['runs'])).replace(os.sep, '/') if P else ''
        if st == 'not started' and rel in busy:
            st = 'being prepared'
        to = (load(os.path.join(P, '_handedit', 'hand_edit.json')) or {}).get('to') if st == 'not started' else None
        kids.append(
            {
                'label': c['label'],
                'shown': shown(P, c['label']),
                'when': c['when'],
                'by': c['by'],
                'base': c.get('base'),
                'note': c['note'],
                'state': st,
                'url': run_url(s, P) if st in ('finished', 'waiting for its review') else None,
                'startable': st == 'not started' and to == 'review',
            }
        )
    par = EL.parent(R, rec)
    named = shown(par['run'], '') if par and NM.EDITED.match(os.path.basename(par['label'])) else ''
    parent = (
        {
            'label': par['label'],
            **({'shown': named} if named else {}),
            'url': run_url(s, par['run']) if par['state'] != 'removed' else None,
        }
        if par
        else None
    )
    alt = alt_changes(R, rec)
    return {'children': kids, 'parent': parent, **({'alt': alt} if alt else {})} if kids or parent or alt else None


def resume_bring_back(s, run, R, label):
    """Start, for an edited copy brought back but never run (handedit.py import --no-run, or a job that failed or was stopped):
    the same import again, which carries on in its folder (same file, same mode). Only a review child: a paid run stays a
    terminal command. The label must be one of this run's children; it is never used as a path on its own."""
    rec = load(os.path.join(R, 'record.json'))
    if not rec:
        raise ValueError('This run is not finished.')
    if REL.cleared(R):
        raise ValueError("This PDF's working files were cleared, so an edited copy can't be compared with its result.")
    kid = next((c for c in (hand_edits(s, R, rec) or {}).get('children') or [] if c['label'] == label), None)
    if not kid:
        raise ValueError('No edited copy of this run has that name.')
    if kid['state'] != 'not started':
        raise ValueError(f'"{label}" is {kid["state"]}: there is nothing to start.')
    P = next(
        c.get('run')
        for c in (load(os.path.join(R, 'hand_edits.json')) or {}).get('children') or []
        if os.path.basename(os.path.normpath(c.get('run') or '')) == label
    )
    he = load(os.path.join(P, '_handedit', 'hand_edit.json')) or {}
    if he.get('to') != 'review':
        raise ValueError(
            f'"{label}" was brought back for the full pipeline (a paid AI call): start it in a terminal with handedit.py.'
        )
    f = os.path.join(P, '_handedit', (he.get('edited') or {}).get('file') or '')
    if not os.path.isfile(f):
        raise ValueError(f'The edited PDF of "{label}" is missing from its folder: bring it back again.')
    argv = [
        sys.executable,
        'handedit.py',
        'import',
        R,
        f,
        '--by',
        he.get('by') or '',
        '--note',
        he.get('note') or '',
        '--label',
        label,
    ]
    if he.get('base') == 'original':  # the same base again, with the original found afresh (#194)
        op, why = original_for_edit(s, R, rec)
        if not op:
            raise ValueError(why)
        argv += ['--base', 'original', '--base-pdf', op]
    return jobs.create(
        s['jobs'],
        'bring_back',
        run,
        argv,
        config.child_env(s),
        R=R,
        what='Bring back an edited PDF',
        child=os.path.relpath(P, s['runs']).replace(os.sep, '/'),
    )


class NeedsConfirm(ValueError):
    """A request that is done only after the person says yes to a question (server.py answers 409 with needs: 'confirm' and the question's heading)."""

    def __init__(self, words, title):
        super().__init__(words)
        self.title = title


MATCH_LIMIT = 120  # seconds allowed for comparing the pages (a 377-page book takes about 4)


def edited_match(base_pdf, edited):
    """lib/handedit.matched in a process of its own (a damaged PDF can't stop the app); None when it could not be done (it took too
    long, or a page can't be read): the person is asked then too."""
    import subprocess

    try:
        r = subprocess.run(
            [sys.executable, '-m', 'lib.handedit', base_pdf, edited],
            cwd=config.PIPELINE,
            capture_output=True,
            text=True,
            timeout=MATCH_LIMIT,
        )
        m = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return m if isinstance(m, dict) and 'different' in m else None


def start_bring_back(s, run, R, name, by, note, base='output', confirmed=False):
    """Bring back an edited PDF: handedit.py import of a PDF in the uploads folder, as a new run beside this one that stops for
    its review (no AI call, $0; a paid run stays a terminal command). base: 'output' (the edit was made from the run's result) or
    'original' (#194: from its original, which the app finds by sha256 and passes as --base-pdf). Refused, with words for the
    dialog, before anything runs. A PDF that shares fewer than half its pages with that file raises NeedsConfirm, unless the person
    said to bring it back anyway (confirmed), and so does one whose pages can't be compared: another book's PDF chosen by mistake must not take over this book's decisions."""
    rec = load(os.path.join(R, 'record.json'))
    if not rec:
        raise ValueError('This run is not finished: bring an edited PDF back to a finished run.')
    if REL.cleared(R):
        raise ValueError("This PDF's working files were cleared, so an edited copy can't be compared with its result.")
    from . import manualpage as MP

    ds = MP.disk_state(R, rec)
    if ds['missing']:
        raise ValueError("This run's remediated PDF is missing, so an edited copy can't be compared with it.")
    if ds['same'] is False:
        raise ValueError(
            "This run's own PDF was changed after the run made it. Bring back an edited copy instead, and keep the run's PDF as it was made."
        )
    for v, what in ((by, 'who edited the PDF'), (note, 'what was changed')):
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f'Say {what}.')
        if '\n' in v.strip() or len(v.strip()) > 200:
            raise ValueError(f'Say {what} in one line of at most 200 characters.')
    if base not in ('output', 'original'):
        raise ValueError('Say which PDF the edit was made from: the remediated PDF or the original.')
    if not isinstance(name, str) or not name.lower().endswith('.pdf'):
        raise ValueError('Choose the edited PDF from the uploads folder.')
    p = (
        config.entry(edited_dir(s), name) if s.get('uploads') else None
    )  # a name from the folder's listing only, never a path
    if not p or not os.path.isfile(p):
        raise ValueError(f'"{name}" is not in the uploads folder: save it there, then try again.')
    meta = BK.read_meta(p)
    if meta['locked']:
        raise ValueError(
            f'"{name}" is locked with a password. Save an unlocked copy of the edited PDF, then try again.'
        )
    if meta['protected']:
        raise ValueError(
            f'"{name}" is protected: its settings restrict how it may be used. Save an unprotected copy of the edited PDF, then try again.'
        )
    if meta.get('draft'):
        raise ValueError(
            f'"{name}" is a draft from a review. Edit the finished PDF or the original instead, then try again.'
        )
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    orig = None
    if base == 'original':
        orig, why = original_for_edit(s, R, rec)
        if not orig:
            raise ValueError(why)
        if h.hexdigest() == (rec.get('document') or {}).get('sha256'):
            raise ValueError(f'"{name}" is the same file as this run\'s original: nothing was edited.')
    elif h.hexdigest() == (ds['sha'] or (rec.get('document') or {}).get('output_sha256')):
        raise ValueError(f'"{name}" is the same file as this run\'s result: nothing was edited.')
    import handedit as HE
    from lib import handedit as HD

    if confirmed is not True:
        why = jobs.busy(s['jobs'], run, R)  # said before the pages are compared, which takes seconds
        if why:
            raise ValueError(why)
        m = edited_match(orig or os.path.join(R, (rec.get('document') or {}).get('output') or ''), p)
        if m is None and meta['unreadable']:
            raise ValueError(
                f'"{name}" can\'t be opened: it may be damaged. Save it again from Acrobat, then try again.'
            )
        if m is None:
            raise NeedsConfirm(
                "Its pages could not be compared with the book's pages. Check that you chose the right PDF. Bring it back anyway?",
                'This PDF Could Not Be Compared With This Book',
            )
        if m['different']:
            raise NeedsConfirm(
                f'{HD.match_words(m)} Bring it back anyway?', 'This PDF Does Not Look Like an Edited Copy of This Book'
            )
    stem = 'handedit-' + datetime.datetime.now().strftime('%Y%m%d-%H%M')
    label, n = stem, 1
    while os.path.exists(HE.child_dir(R, rec, label)[0]):
        n += 1
        label = f'{stem}-{n}'
    C = HE.child_dir(R, rec, label)[0]
    argv = [sys.executable, 'handedit.py', 'import', R, p, '--by', by.strip(), '--note', note.strip(), '--label', label]
    if orig:
        argv += ['--base', 'original', '--base-pdf', orig]
    if confirmed is True:
        argv.append('--confirm-different')
    return jobs.create(
        s['jobs'],
        'bring_back',
        run,
        argv,
        config.child_env(s),
        R=R,
        what='Bring back an edited PDF',
        child=os.path.relpath(C, s['runs']).replace(os.sep, '/'),
    )


def discard_edited(s, name):
    """Removes a PDF uploaded for "Bring Back an Edited PDF" that is not brought back after all (the person selected "Cancel", or it was refused).
    True when it is gone. Kept when any job names it: one that waits, runs or can be started again reads it."""
    p = (
        config.entry(edited_dir(s), name) if s.get('uploads') and isinstance(name, str) else None
    )  # a name from the folder's listing only, never a path
    if not p or not name.lower().endswith('.pdf') or os.path.islink(p) or not os.path.isfile(p):
        return False
    if any(
        os.path.basename(str(a)) == name
        for j in jobs.all_jobs(s['jobs'])
        if j.get('kind') == 'bring_back'
        for a in j.get('argv') or []
    ):
        return False
    try:
        os.remove(p)
    except OSError:
        return False
    return True


def cleared_view(R):
    """A cleared book's note for the panel: when, by whom, the shipment, the space freed; or None."""
    c = REL.cleared(R)
    if not c:
        return None
    return {
        'state': c.get('state'),
        'day': D.day(c.get('cleared') or c.get('planned')),
        'by': c.get('by'),
        'shipment': c.get('shipment'),
        'mb': round((c.get('freed_bytes') or 0) / 1e6, 1),
    }


def clear_offer(s, run, R, rec, al=None):
    """ "Clear this PDF's files" (#45, review/clear.py): offered only when its gate is open (never prompted elsewhere), with
    what goes and what stays in words and sizes. Hashes come from the app's display cache; the clear itself hashes afresh
    (and reads the jobs afresh). al: the jobs as the page already read them (#93)."""
    from review import clear as CL
    from . import manualpage

    try:
        g = CL.gate(R, rec, sha=manualpage.disk_sha, busy=lambda: jobs.busy(s['jobs'], run, R, al=al))
        if not g['ok']:
            return None
        items = (
            CL.plan(R, g['sha'], sha=manualpage.disk_sha, rec=rec)
            if not g.get('resume')
            else (REL.cleared(R) or {}).get('files') or []
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {
        'shipment': g['shipment'],
        'resume': bool(g.get('resume')),
        'confirm': CL.CONFIRM,
        'goes': [
            {'what': x['what'], 'files': x['files'], 'size': f'{x["bytes"] / 1e6:.1f} MB'} for x in CL.summary(items)
        ],
        'size': f'{sum(x["bytes"] for x in items) / 1e6:.1f} MB',
    }


def replay_offer(s, run, R, al=None):
    """ "New run from the saved reply" (decided 2026-10-28) is offered once a review of this run was refused because the
    run can no longer be reviewed (review/sessions.py FALLBACK), and the run has a saved reply and is not cleared. al: the
    jobs as the page already read them (#93)."""
    rj = [
        j
        for j in (al if al is not None else jobs.all_jobs(s['jobs']))
        if j['run'] == run and j['kind'] in ('pin', 'review')
    ]
    if not rj or rj[-1]['status'] != 'failed':
        return None
    if S.FALLBACK.split('.')[0] not in (logs.outcome(jobs.read_log(s['jobs'], rj[-1]['id'])[0]) or ''):
        return None
    if REL.cleared(R) or not (load(os.path.join(R, 'record.json')) or {}).get('raw_reply'):
        return None
    import datetime

    return {'label': f'replay-{datetime.datetime.now():%Y-%m-%d-%H%M}'}


def prune_plan(R):
    """ "Clean up space": the previous versions whose PDF may be removed (review/prune.py plan, hashed through the app's
    display cache), or None when there are none. Sizes in words; each chosen version's hash goes back with the POST, so a
    changed one is refused."""
    from review import prune
    from . import manualpage

    try:
        items = prune.plan(R, sha=manualpage.disk_sha)
    except (OSError, ValueError):
        return None
    if not items:
        return None
    from lib import dates as D

    mb = lambda n: f'{n / 1e6:.1f} MB'
    return {
        'versions': [
            {
                'id': x['id'],
                'sha256': x['sha256'],
                'label': x['label'] + (f', applied on {D.day(x["applied"])}' if x.get('applied') else ''),
                'size': mb(x['bytes']),
                'bytes': x['bytes'],
            }
            for x in items
        ]
    }


def manual_strip(R, rec):
    """The Manual Checks strip after "Ready to Ship?" (webapp/manualpage.py strip()); None for a run it cannot read."""
    from . import manualpage

    try:
        return manualpage.strip(R, rec)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def damaged_words(ids):
    """The run page's line for review sessions whose record can't be read (review/sessions.py Damaged)."""
    n = [f'Session {int(i)}' for i in ids]
    one = len(n) == 1
    return (
        f"The record of {n[0] if one else ', '.join(n[:-1]) + ' and ' + n[-1]} of this book can't be read, so {'it is' if one else 'they are'} not in the "
        'list of sessions below. Until '
        + ('it is' if one else 'they are')
        + ' restored, "Continue review", "Review again", "Discard" and "Apply" aren\'t '
        'offered, and a shipment that depends on '
        + ('it' if one else 'them')
        + ' is refused. Whoever looks after the app can check it.'
    )


def unapplied(R, rec=None):
    """The session Apply is offered for (review/sessions.py newer(), the rule the manual checks' refusal shares): the
    newest finished session newer than the current result, when no applied one is newer. A finished session that a later
    one replaced (its apply failed, then the person reviewed again) is never offered."""
    x = S.newer(R, rec)['finished']
    return {'id': x['id'], 'label': S.label(x['id']), 'finished': x.get('finished')} if x else None


def state(s, run, R, nm=None):
    """The run page panel's view of a finished run (GET /api/run/<run>, and the page's own first answer). nm: the request's
    names snapshot (#93): the names files and the jobs are read once for the page and its panel together."""
    from . import names as NMS

    snap = nm or NMS.snapshot(s)
    ctx = view_context(s, snap)
    al = snap.jobs()
    rec = load(os.path.join(R, 'record.json')) or {}
    ss, bad = S.read_all(R)
    cur = S.current_id(rec)  # a record that can't be read is said above the table, never left out silently
    vers = S.P(R)['versions']
    gone = {str(x.get('version')) for x in REL.removed(R)}  # "Clean up space" took their PDF: the row stays, marked
    rows, no_ai = [], S.no_model(R)  # no AI call (a PDF edited by hand): "the beginning", never "the AI's"
    for x in ss:
        r = S.summary_row(x)
        if x.get('status') == 'open':
            r.update(S.name_notes(load(S.P(R)['draft']), x['id']))  # the open session: as last saved
        v = os.path.join(vers, x['id'])
        rows.append(
            {
                **r,
                'current': x['id'] == cur,
                'from_label': S.from_label(r['from'], no_ai),
                'label': S.label(x['id']),
                'pdf_removed': x['id'] in gone,
                'result': (
                    f'reviews/versions/{x["id"]}/'
                    + ('review.html' if os.path.isfile(os.path.join(v, 'review.html')) else 'review.md')
                )
                if os.path.isdir(v) and x['id'] != cur
                else None,
            }
        )
    ai_v = os.path.join(vers, 'ai')
    op = [x for x in ss if x.get('status') == 'open']
    done = [x for x in ss if x.get('status') in ('finished', 'applied')]
    rj = [j for j in al if j['run'] == run]
    live = live_review(s, run, al)
    live_v = job_view(s, live, ctx=ctx) if live else None
    h = jobs.lock_holder(R)
    rel = os.path.relpath(R, config.PIPELINE)
    from lib import costs

    out = {
        'run': run,
        'mode': 'finished',
        'run_name': snap.shown_run(run),
        'file': BK.shown_file((rec.get('document') or {}).get('file') or ''),
        'cost': costs.actual(R, rec or None),
        'cleared': cleared_view(R),
        'clear': clear_offer(s, run, R, rec, al),
        'replay': replay_offer(s, run, R, al),
        'title': (rec.get('document') or {}).get('file') or run,
        'review_html': os.path.isfile(os.path.join(R, 'review.html')),
        'review_md': os.path.isfile(os.path.join(R, 'review.md')),
        'ready': ready(R, rec),
        'current': {'id': cur, 'label': S.label(cur)},
        'pending': (rec.get('review') or {}).get('pending'),
        'pinned': bool(S.basis(R)) and os.path.exists(os.path.join(S.P(R)['audit'], 'digest.json')),
        'legacy_review': bool((rec.get('review') or {}).get('workorder'))
        and not ss
        and not bad
        and S.never_had_sessions(R, rec),
        'sessions_lost': LOST_PAGE if not ss and not bad and not S.never_had_sessions(R, rec) else None,
        'sessions': rows,
        'ai_result': 'reviews/versions/ai/'
        + ('review.html' if os.path.isfile(os.path.join(ai_v, 'review.html')) else 'review.md')
        if os.path.isdir(ai_v) and cur != 'ai'
        else None,
        'open': {'id': op[-1]['id'], 'label': S.label(op[-1]['id']), 'started': op[-1].get('started')} if op else None,
        'latest': {'id': done[-1]['id'], 'label': S.label(done[-1]['id'])} if done else None,
        'unapplied': unapplied(R, rec),
        'applying': apply_running(rj, live_v, h),
        'dropped': dropped_now(R, rec, ss),
        'ocr': ocr_state(R, rec),
        'manual': manual_strip(R, rec),
        'prune': prune_plan(R),
        'hand_edits': hand_edits(s, R, rec, al),
        'no_model': no_ai,
        'lock': {'pid': h[0], 'what': h[1], 'since': h[2], 'words': jobs.lock_words(h[1], h[2])} if h else None,
        'live_review': live_v,
        'jobs': [
            job_view(s, j, ctx=ctx) for j in rj
        ],  # every job of the run: the page folds the earlier ones, none drop off
        'commands': {
            'reopen': f'python3 review_workorder.py {rel} --reopen',
            'sessions': f'python3 review_workorder.py {rel} --sessions',
        },
        'batch': run.split('/')[1]
        if run.startswith('batches/')
        and len(run.split('/')) == 3
        and os.path.isfile(os.path.join(os.path.dirname(R), 'summary.html'))
        else None,
    }
    sha = (rec.get('document') or {}).get('sha256')  # D8: its original PDF moved to the Trash
    if sha and moved_words(s, sha) and not find_original(s, sha, (rec.get('document') or {}).get('file')):
        need = pdf_needed(s, R, rec)[1]
        out['pdf_moved'] = {
            'text': 'The original PDF was moved to the Trash.'
            + (
                ' "Review again" requires it: to continue, ' + BACK_WAY + '.'
                if need
                else ' "Review again" still works: it uses the copy the app made when it prepared the PDF.'
            ),
            'needed': bool(need),
        }  # #203: the panel then hides "Review again" (the review would be refused)
    if bad:
        out['damaged'] = {'ids': bad, 'text': damaged_words(bad)}
    if os.path.exists(S.P(R)['promoting']) and S.history_blocked(R, rec):
        out['save_waiting'] = S.SAVE_WAITING  # 81a L2: a save that waits for the records
    if out['batch']:
        out['batch_name'] = snap.shown_run(f'batches/{out["batch"]}')  # 07 L4
    out['facts'] = header_facts(s, run, R, nm=snap)
    return out


# ------------------------------------------------------------------ a run started from the home page, before any result (#45)
PENDING_MARKS = (
    'run.json',
    os.path.join('_intake', 'intake.json'),
    os.path.join('_intake', 'languages.json'),
    os.path.join('_audit', 'digest.json'),
)


def pending(s, R, nm=None):
    """A run folder with no result yet and not stopped for its review: estimating, estimate ready, running, stopped or
    failed. It holds one of run_api.sh's own files, or an app job names it (a run queued a moment ago is an empty folder).
    nm: the request's names snapshot (its job list: the page's path checks each parent folder, #93)."""
    if os.path.isfile(os.path.join(R, 'record.json')) or waiting(R):
        return False
    if any(os.path.exists(os.path.join(R, m)) for m in PENDING_MARKS):
        return True
    R = os.path.abspath(R)
    return any(
        j.get('dir') == R and j['kind'] not in ('batch', 'summary')
        for j in (nm.jobs() if nm else jobs.all_jobs(s['jobs']))
    )  # a batch's own jobs name its folder


def book_of(s, run, R, js=None, nm=None):
    """(display name, file name) of a run's book: from the app's job, else intake's record or the estimate's source.
    js: the run's jobs; nm: the request's names snapshot (its job list too)."""
    from . import books as BK

    if js is None:
        js = [j for j in (nm.jobs() if nm else jobs.all_jobs(s['jobs'])) if j['run'] == run]
    for j in reversed(js):
        if j.get('book_sha') or j.get('book_name'):  # resolved now: a rename shows at once (not the job's snapshot)
            return (
                BK.name_of_sha(s, j.get('book_sha'), j.get('book_file'), nm) if j.get('book_sha') else j['book_name']
            ), BK.shown_file(j.get('book_file') or '')
    o = (
        (load(os.path.join(R, '_intake', 'intake.json')) or {}).get('original')
        or (load(os.path.join(R, 'record.json')) or {}).get('document')
        or (load(os.path.join(R, 'run.json')) or {}).get('source')
        or {}
    )
    f = BK.shown_file(o.get('file') or '')
    return (BK.name_of_sha(s, o.get('sha256'), f, nm) if o.get('sha256') else None) or BK.stem_name(
        f or run.split('/')[-1]
    ), f


MODEL_NAMES = {
    'gpt-4o': 'GPT-4o',
    'gpt-4o-mini': 'GPT-4o mini',
    'gpt-4.1': 'GPT-4.1',
    'gpt-4.1-mini': 'GPT-4.1 mini',
    'o3': 'OpenAI o3',
    'o3-mini': 'OpenAI o3-mini',
    'o4-mini': 'OpenAI o4-mini',
}  # names the rule below reads badly (V2)


def model_words(m):
    """A model's display name from its id: "anthropic/claude-sonnet-5.5" → "Claude Sonnet 5.5" (no provider, no id): the
    table above for names the rule reads badly, else each part capitalized. A new model's name is checked when it is
    adopted (docs/app-jobs.md)."""
    if not m:
        return None
    k = str(m).split('/')[-1].split(':')[0]
    if k in MODEL_NAMES:
        return MODEL_NAMES[k]
    w = k.replace('_', '-').split('-')
    up = {'gpt': 'GPT', 'ai': 'AI', 'xl': 'XL'}
    return ' '.join(up.get(x.lower(), x if x[:1].isdigit() else x[:1].upper() + x[1:]) for x in w if x)


LONG_BOOK = 1000  # intake.TAGGER_LONG (tests/test_webapp_long.py keeps them equal)


def long_book(s, run, R, js=None, nm=None):
    """The page count of an unfinished run's book when it is over LONG_BOOK pages (M6, review 04: the run page says
    processing can take over an hour), else None: intake's count, else the count read at upload (the books cache)."""
    if os.path.isfile(os.path.join(R, 'record.json')):
        return None
    n = ((load(os.path.join(R, '_intake', 'intake.json')) or {}).get('original') or {}).get('pages')
    if not n:
        from . import books as BK

        if js is None:
            js = [j for j in (nm.jobs() if nm else jobs.all_jobs(s['jobs'])) if j['run'] == run]
        sha = next((j.get('book_sha') for j in reversed(js) if j.get('book_sha')), None)
        n = BK.cached_pages(s, sha, nm)
    return n if isinstance(n, int) and n > LONG_BOOK else None


def long_words(n):
    return f'This is a long book ({n:,} pages). Processing can take over an hour.'


def details(s, run, R, pages=None, nm=None):
    """The run page header's line (Patrick's test, 2026-11-07, Q6, R5): "mm · 321 pages · Run on November 6, 2026,
    at 9:29 PM · AI Model: Claude Sonnet 5.5 · AI Cost: $0.27 (expected $0.31, max estimated $0.67)", in plain words; a part with nothing
    recorded is left out, and "AI" and "AI Cost" only once an AI reply exists (a saved one: "AI Cost: none (a saved reply
    was used)"). The model is the original call's (lib/origin.py), never an id or a file name."""
    from lib import dates as D, costs, origin
    from . import names as NM

    rec = load(os.path.join(R, 'record.json'))
    runj = load(os.path.join(R, 'run.json')) or {}
    if not pages:
        pages = ((rec or {}).get('document') or {}).get('pages') or (
            (load(os.path.join(R, '_intake', 'intake.json')) or {}).get('original') or {}
        ).get('pages')
    try:
        pages = int(str(pages).replace(',', '')) if pages else None
    except ValueError:
        pages = None
    when = ((rec or {}).get('run') or {}).get('started') or runj.get('started')
    out = (
        [(nm or NM.snapshot(s)).shown_run(run)]
        + ([f'{pages:,} page{"" if pages == 1 else "s"}'] if pages else [])
        + ([f'Run on {D.when(when)}'] if when and D.parse(when) else [])
    )
    called = (
        bool(rec)
        or os.path.isfile(os.path.join(R, 'workorder.ai.json'))
        or bool(runj.get('usage') or runj.get('response_from'))
    )
    if called:
        model = (
            (origin.summary(rec).get('model') if rec else None)
            or ((rec or {}).get('run') or {}).get('model')
            or runj.get('model')
        )
        if model_words(model):
            out.append(f'AI Model: {model_words(model)}')
        c = costs.actual(R)
        r_ = (rec or {}).get('run') or runj
        if c['reused']:
            out.append('AI Cost: none (a saved reply was used)')  # L1 (review 15): labels in Title Case
        elif c.get('no_model') and not c['usd']:
            out.append('AI Cost: ' + costs.NO_MODEL_WORDS)  # a PDF edited by hand: never "$0.00"
        elif (
            (rec or {}).get('cost_total_usd') is None
            and (r_.get('usage') or {}).get('cost_usd') is None
            and not c['usd']
        ):
            out.append('AI Cost: not recorded')  # never a "$0.00" that was not measured
        else:
            out.append('AI Cost: ' + costs.cost_words(c))  # one wording with the batch page and the terminal
    return out


def facts(s, run, R, pages=None, nm=None):
    """#223 B3: the header's facts as (label, value, note): "Run Name", "Pages", "Run Date", "AI Model", "AI Cost" (the
    estimate as its note), from details(), so every word of that line is kept."""
    import re as _re

    out = []
    for i, p in enumerate(details(s, run, R, pages, nm)):
        if i == 0:
            out.append(('Run Name', p, ''))
        elif _re.fullmatch(r'[\d,]+ pages?', p):
            out.append(('Pages', p.split()[0], ''))
        elif p.startswith('Run on '):
            out.append(('Run Date', p[len('Run on ') :], ''))
        elif ': ' in p:
            k, v = p.split(': ', 1)
            m = _re.fullmatch(r'(\$[\d.,]+) (\(.*\))', v)
            out.append((k, m.group(1), m.group(2)) if m else (k, v, ''))
        else:
            out.append(('', p, ''))
    return out


def header_facts(s, run, R, pages=None, nm=None, file=None):
    """The run page header's facts as the page shows them, [label, value, note]: "Source PDF", then facts(). "AI Cost" is the
    cost alone: its estimate is under "Record" → "Run Record" (server.py with_cost_in_record). Drawn by server.py app_header()
    and sent with /api/run/…, so panel.js keeps the header's facts current while a job runs (#227). file: the source PDF's
    name, when the caller has already read it."""
    if file is None:
        file = book_of(s, run, R, nm=nm)[1]
    return ([['Source PDF', file, '']] if file else []) + [
        [k, v, '' if k == 'AI Cost' else n] for k, v, n in facts(s, run, R, pages, nm)
    ]


def sent_words(est):
    """What leaves the computer with the AI call, in words (02 M9): the parts counted from the estimate, a zero part left out."""
    figs = max(0, (est.get('images') or 0) - (est.get('sheets') or 0))
    sh = est.get('sheets') or 0
    parts = ["the book's structure and much of its text"]
    if figs:
        parts.append(f'{figs} figure image{"" if figs == 1 else "s"}')
    if sh:
        parts.append(f'{sh} image{"" if sh == 1 else "s"} of hard-to-read scanned words')
    return (
        'Sent to the AI (Claude, through OpenRouter): '
        + (
            ', '.join(parts[:-1]) + (',' if len(parts) > 2 else '') + ' and ' + parts[-1]
            if len(parts) > 1
            else parts[0]
        )
        + '.'
    )


def pending_state(s, run, R, nm=None):
    """The run page's view of a run started from the home page before its result: the estimate, Spend, the jobs, and what
    "Try again" does (decided from disk). nm: the request's names snapshot (#93, as state())."""
    from lib import costs
    from . import newrun, failures, names as NM

    snap = nm or NM.snapshot(s)
    ctx = view_context(s, snap)
    js = [j for j in snap.jobs() if j['run'] == run]
    name, file = book_of(s, run, R, js, nm=snap)
    from . import spend as SP

    try:
        est = costs.estimate(R, 'workorder', costs.limits_of(s), credit_read=SP.credit_read(s))  # U8
    except Exception:
        est = None
    test = bool(s.get('test_reply_dir'))
    active = [j for j in js if j['status'] in jobs.ACTIVE]
    needs = [j for j in js if j['status'] == 'needs-spend']
    retry = newrun.retry_kind(R)
    fail = None if active else failures.explain(s, R, js[-1] if js else None)
    from . import lang as LG

    lq = None if active else LG.question(s, R, js)  # D4: "Language of the Scanned Pages"
    batch_ = run.startswith('batches/') and len(run.split('/')) == 3
    if lq and not batch_:
        lq = LG.ai_view(s, R, lq, js)  # #211: "Suggest language with AI", a single run's page only
    phase = (
        'active'
        if active
        else 'needs-spend'
        if needs
        else 'language'
        if lq
        else 'stopped'
        if fail
        else 'saved-reply'
        if retry == 'rerun'
        else 'estimate'
        if est
        else 'new'
    )
    from_app = any(j['kind'] == 'estimate' for j in js)
    batch = run.split('/')[1] if run.startswith('batches/') and len(run.split('/')) == 3 else None
    if phase != 'active' and batch:
        phase = 'batch'  # a batch's book: its Spend is the batch's, on the batch page
    elif phase != 'active' and not from_app:
        phase = 'outside'  # made from the terminal: its settings aren't known here
    spend = None
    if phase == 'estimate' and est:
        b = est['blocked']
        ok = not b or (test and b['code'] in ('offline', 'no_credit'))
        spend = {
            'ok': ok,
            'why': None if ok else (SP.credit_words(s) if b['code'] == 'no_credit' else b['words']),
            'code': None if ok else b['code'],
        }
    if batch and not active and not fail:  # blind QA #10: the reason is in the batch's own log of this PDF
        fail = failures.of_batch(
            s,
            R,
            next((j for j in reversed(snap.jobs()) if j['kind'] == 'batch' and j['run'] == f'batches/{batch}'), None),
        )
    if lq:
        fail = None
    if est:
        est = {**est, **held_back_view(R)}  # #159: word forms the limits hold back, said beside the cost
    note = (
        LG.reread_note(R) if phase == 'estimate' and est else None
    )  # #227: before anything is spent on text read in the wrong language
    if note:
        est['reread_note'] = note
    dict_langs = None
    if est and est.get('dictionary_hint'):
        from lib import langtag

        seen_c = set(langtag.NAMES)
        extra_c = {}
        for c in (
            (est.get('dictionary_hint') or {}).get('suggested_lang'),
            (est.get('dictionary_hint') or {}).get('lang'),
            (est.get('dictionary_settings') or {}).get('lang'),
        ):
            if c and c not in seen_c:
                extra_c[c] = langtag.name(c) or c
        dict_langs = sorted(([t, n] for t, n in {**langtag.NAMES, **extra_c}.items() if t != 'qaa'), key=lambda x: x[1])
    return {
        'run': run,
        'mode': 'pending',
        'title': name,
        'file': file,
        'run_name': snap.shown_run(run),
        'phase': phase,
        'language': lq,
        'estimate': est,
        'sent': sent_words(est) if est else None,
        'spend': spend,
        'retry': retry,
        'failure': fail,
        'test': test,
        **({'dict_languages': dict_langs} if dict_langs else {}),
        'facts': header_facts(s, run, R, nm=snap, file=file or ''),
        'from_app': from_app,
        'batch': batch,
        'batch_name': snap.shown_run(f'batches/{batch}') if batch else None,
        'jobs': [job_view(s, j, ctx=ctx) for j in js],
    }


# ------------------------------------------------------------------ a run stopped for its first review (REVIEW=1)
def waiting(R):
    """A run run_api.sh stopped for its first review (REVIEW=1): the AI's decisions kept, nothing applied, no record yet."""
    from lib import editlinks as EL

    return EL.waiting(R)


def first_original(s, R):
    """(the original PDF, None) for a waiting run's first apply, or (None, refusal). The path run_api.sh kept at the stop
    (review_stop.json) when it still holds the same file; else the file with the same sha256 in samples/ or uploads/."""
    intake = load(os.path.join(R, '_intake', 'intake.json')) or {}
    o = intake.get('original') or {}
    sha, name = o.get('sha256'), o.get('file')
    if not sha:  # intake off: the audit was made from the original itself
        src = (load(os.path.join(R, '_audit', 'digest.json')) or {}).get('source') or {}
        sha, name = src.get('sha256'), src.get('file')
    if not sha:
        return None, "This run doesn't say which PDF it was made from, so its original PDF can't be found."
    p = (load(os.path.join(R, 'review_stop.json')) or {}).get('src')
    if p and os.path.isfile(p) and S.sha_file(p) == sha:
        return p, None
    if own_sha(s, R) == sha:
        return own_pdf(R), None  # R17: the run's own copy
    p = find_original(s, sha, name)
    if p:
        return p, None
    if moved_words(s, sha):
        return None, moved_words(s, sha).replace('"Review again" requires', 'Applying the reviewed decisions requires')
    return None, not_found_words(name)


def waiting_title(run, R):
    """A waiting run's heading: the original's file name (intake's record, else the path kept at the stop), else the run."""
    o = (load(os.path.join(R, '_intake', 'intake.json')) or {}).get('original') or {}
    from . import books as BK

    return BK.shown_file(
        o.get('file') or os.path.basename((load(os.path.join(R, 'review_stop.json')) or {}).get('src') or '') or run
    )


def waiting_state(s, run, R, nm=None):
    """The panel's view of a waiting run: whether its review is finished (review.json), and its jobs. No result, no
    sessions and no evaluation yet: those come with the first apply. nm: the request's names snapshot (#93, as state())."""
    from . import names as NMS

    snap = nm or NMS.snapshot(s)
    ctx = view_context(s, snap)
    al = snap.jobs()  # in the order they were made (job ids are timestamps)
    rv = load(os.path.join(R, 'review.json')) or {}
    live = live_review(s, run, al)
    name, file = book_of(s, run, R, nm=snap)
    rj = [j for j in al if j['run'] == run and j['kind'] == 'review' and j.get('first')]
    last = rj[-1] if rj else {}
    auto = None  # D3: what became of the apply "Finish review" starts
    if rv and last.get('auto_apply'):
        tj = last.get('then_job')
        # The newest first apply made after this review (review 12 L3): "Try again" makes a new one, and the page follows
        # it (the spinner while it is queued or running, the card with its own reason if it fails), never the first one's.
        aj = next(
            (
                j
                for j in reversed(al)
                if j['run'] == run and j['kind'] == 'apply' and j.get('first') and j['id'] > last['id']
            ),
            None,
        )
        if aj and aj['status'] in ('failed', 'interrupted'):  # review 10 M1: the apply ended without a result
            v = job_view(s, aj, ctx=ctx)
            auto = {
                'state': 'failed',
                'why': v.get('reason') or 'The apply stopped before it finished.',
                'job': aj['id'],
            }
        elif not aj and tj == 'refused':
            auto = {'state': 'refused', 'why': last.get('then_why')}
        else:
            auto = {'state': 'starting'}
    return {
        'run': run,
        'mode': 'waiting',
        'title': waiting_title(run, R),
        'book': name,
        'file': file,
        'facts': header_facts(s, run, R, nm=snap, file=file or ''),
        'waiting': {
            'reviewed': bool(rv),
            'reviewer': rv.get('reviewer'),
            'date': rv.get('date'),
            'auto': auto,
            'dropped': dropped(rv),
            'prepared': os.path.isfile(os.path.join(R, 'review_items.json')),
        },
        'ai_check': ai_check_view(s, R),
        'no_model': S.no_model(R),  # #203: a PDF edited by hand: "the edited PDF", never "the AI's decisions"
        'held': None if rv else held_view(s, run, R, [j for j in al if j['run'] == run]),  # #151
        'live_review': job_view(s, live, ctx=ctx) if live else None,
        'jobs': [job_view(s, j, ctx=ctx) for j in al if j['run'] == run],
    }


def ai_check_view(s, R):
    """What the run page offers for the AI's check of a hand edit (#100): for an edited copy waiting for its first review, the check
    already made ({words, cost_usd, outcome}) and the estimate on disk ({ceiling_usd, fingerprint, blocked, figures, text_pages, order_pages, tables}).
    None for every other run."""
    from lib import editlinks as EL, hecheck, costs
    from . import spend as SP

    if not EL.waiting(R) or not isinstance(EL.hand_edit(R), dict) or os.path.isfile(os.path.join(R, 'review.json')):
        return None
    sv = hecheck.saved(R)
    out = {'done': None, 'estimate': None}
    if sv:
        out['done'] = {
            'words': hecheck.words(sv),
            'cost_usd': hecheck.total(sv),
            'outcome': sv.get('outcome'),
            'retry': sv.get('outcome') != 'done',
        }  # retry: it gave no draft, so it may be asked again
    try:
        e = costs.estimate(R, 'handedit_check', costs.limits_of(s), credit_read=SP.credit_read(s))
    except Exception:
        e = None
    if e:
        out['estimate'] = {
            'ceiling_usd': costs.up(e['ceiling_usd']),
            'fingerprint': e['fingerprint'],
            'blocked': (e['blocked'] or {}).get('words'),
            'figures': e.get('figures'),
            'text_pages': e.get('text_pages'),
            'order_pages': e.get('order_pages'),
            'tables': e.get('tables'),
            'note': e.get('note'),
        }
    if sv and sv.get('outcome') == 'done':
        out['asks'] = asks_view(s, R, sv)
    return out


def asks_view(s, R, sv):
    """Ask the AI for More (#179), after a finished check: one row per figure the check sent ({target, page, edit, state, why, ticked}) and one
    per page of changed text it sent ({page, verdict, ticked}), the requests of earlier rounds that got no answer, and the estimate
    on disk for requests ({ceiling_usd, fingerprint, blocked, asks, figures, text_pages, note}). A figure with no draft and not called
    decoration is ticked (the AI left it to a person), and so is a page the AI was unsure of."""
    from lib import hecheck, costs
    from . import spend as SP

    a = hecheck.answers(sv)
    sent = sv.get('sent') or {}
    figs = []
    for f in sent.get('figures') or []:
        name = str(f.get('obj'))
        drafted = name in a['alt'] or (name.startswith('page ') and int(name[5:] or 0) in a['page_figures'])
        state = 'drafted' if drafted else 'decoration' if name in a['decoration'] else 'none'
        figs.append(
            {
                'target': name,
                'page': f.get('page'),
                'edit': f.get('edit'),
                'state': state,
                'why': a['why_deferred'].get(name),
                'asked': a['asked'].get(name),
                'ticked': state == 'none',
            }
        )
    pages = [
        {
            'page': pg,
            'verdict': (a['text'].get(pg) or {}).get('verdict'),
            'ticked': (a['text'].get(pg) or {}).get('verdict') == 'unsure',
        }
        for pg in sent.get('text_pages') or []
    ]
    out = {
        'figures': figs,
        'pages': pages,
        'rounds': len(sv.get('asks') or []),
        'unanswered': a['unanswered'],
        'estimate': None,
    }
    try:
        e = costs.estimate(R, 'handedit_ask', costs.limits_of(s), credit_read=SP.credit_read(s))
    except Exception:
        e = None
    if e:
        out['estimate'] = {
            'ceiling_usd': costs.up(e['ceiling_usd']),
            'fingerprint': e['fingerprint'],
            'blocked': (e['blocked'] or {}).get('words'),
            'asks': e.get('asks') or [],
            'figures': e.get('figures'),
            'text_pages': e.get('text_pages'),
            'note': e.get('note'),
        }
    return out


def start_ai_check(s, run, R, step, body=None):
    """The AI's check of a hand edit (#100). step 'estimate': handedit_check.py --dry-run (free). step 'spend': the one paid job, only
    through webapp/spend.py with the estimate shown (jobs.paid_rule). Refused, with words for the page, for any other run."""
    from lib import editlinks as EL
    from . import spend as SP

    if not EL.waiting(R) or not isinstance(EL.hand_edit(R), dict):
        raise ValueError('The AI check is for a PDF brought back from a hand edit that waits for its review.')
    if os.path.isfile(os.path.join(R, 'review.json')):
        raise ValueError('The review is finished: the AI check comes before it.')
    if REL.cleared(R):
        raise ValueError("This PDF's working files were cleared, so the edit can't be checked.")
    if step in ('ask-estimate', 'ask'):  # #179: the reviewer's requests, after a finished check
        from lib import hecheck

        try:
            asks, refused = hecheck.clean_asks((body or {}).get('asks'), hecheck.saved(R))
        except hecheck.Stop as e:
            raise ValueError(str(e).capitalize() + '.')
        if not asks:
            raise ValueError(
                'Nothing was asked for.'
                if not refused
                else 'Nothing can be asked: ' + '; '.join(r['why'] for r in refused[:3]) + '.'
            )
        if step == 'ask-estimate':
            with open(os.path.join(R, hecheck.ASKS_FILE), 'w', encoding='utf-8') as f:
                json.dump(asks, f, ensure_ascii=False, indent=1)
            return jobs.create(
                s['jobs'],
                'ai-estimate',
                run,
                [sys.executable, 'handedit_check.py', R, '--asks', os.path.join(R, hecheck.ASKS_FILE), '--dry-run'],
                config.child_env(s),
                R=R,
                what='Get an estimate for the AI requests for the hand edit',
                ask=True,
            )
        try:
            a = SP.authorize(s, 'handedit_ask', run, R, str((body or {}).get('fingerprint') or ''), asks)
        except SP.Refused as e:
            raise ValueError(str(e))
        extra = dict(a['extra'])
        what = extra.pop('what')
        return jobs.create(
            s['jobs'],
            'spend',
            run,
            a['argv'],
            config.child_env(s, a['env_set']),
            env_set=a['env_set'],
            R=R,
            paid=True,
            what=what,
            check=True,
            ask=True,
            **extra,
        )
    if step == 'estimate':
        return jobs.create(
            s['jobs'],
            'ai-estimate',
            run,
            [sys.executable, 'handedit_check.py', R, '--dry-run'],
            config.child_env(s),
            R=R,
            what='Get an estimate for the AI draft',
        )
    try:
        a = SP.authorize(s, 'handedit_check', run, R, str((body or {}).get('fingerprint') or ''))
    except SP.Refused as e:
        raise ValueError(str(e))
    extra = dict(a['extra'])
    what = extra.pop('what')
    return jobs.create(
        s['jobs'],
        'spend',
        run,
        a['argv'],
        config.child_env(s, a['env_set']),
        env_set=a['env_set'],
        R=R,
        paid=True,
        what=what,
        check=True,
        **extra,
    )  # check: not the work order's request


def start_first_review(s, run, R, port, app_pid=None):
    """Open the review page for a waiting run: review_workorder.py <run> --serve, as the terminal's step 1. Refused while
    the run is held (#151): some AI suggestions are missing and no one chose to review without them."""
    if os.path.isfile(os.path.join(R, 'review.json')):
        raise ValueError('The review is finished: its decisions are being applied.')
    why = held_refusal(s, R)
    if why:
        raise ValueError(why)
    if not os.path.isfile(os.path.join(R, 'review_items.json')):
        raise ValueError(
            "The review page was not prepared when this run stopped, so it can't be opened. Run the book again."
        )
    back = (
        f'http://127.0.0.1:{port}/run/'
        + '/'.join(urllib.parse.quote(x, safe='') for x in run.split('/'))
        + '/?after=finish'
    )
    argv = [sys.executable, 'review_workorder.py', R, '--serve', '--no-browser', '--return-to', back] + reviewer_arg(s)
    return jobs.create(
        s['jobs'],
        'review',
        run,
        argv,
        config.child_env(s),
        counted=False,
        R=R,
        what='Review the edited PDF' if S.no_model(R) else "Review the AI's decisions",
        reuse_same=True,
        app_pid=app_pid,
        first=True,
        auto_apply=True,
    )


def reviewer_arg(s):
    """#87: the Settings page's default reviewer name for a review page the app opens, read when the job is made."""
    return (
        [f'--reviewer-default={s["reviewer_default"]}'] if s.get('reviewer_default') else []
    )  # one argument: a name may start with -


def auto_apply(s):
    """ "Finish review" applies at once (D3, Patrick 2026-11-06): after each dispatcher pass, a first review that has ended
    with a review.json written since it started gets its apply (start_first_apply: the original is looked up now, never a
    path kept from when the review opened). Only review jobs made with auto_apply (from this change on): an older review
    finished before it is never applied by itself. The claim is made under the jobs lock, so two app servers never
    both apply; the job records the apply's id, or why it could not start (then_why, shown with "Try again")."""
    J = s['jobs']
    for j in jobs.all_jobs(J):
        if j['kind'] != 'review' or not j.get('auto_apply') or j['status'] in jobs.ACTIVE or j.get('then_job'):
            continue
        R = j.get('dir') or os.path.join(s['runs'], *j['run'].split('/'))
        rv = os.path.join(R, 'review.json')
        with jobs.locked(J):
            cur = jobs.load(J, j['id']) or {}
            if cur.get('then_job'):
                continue
            if os.path.isfile(os.path.join(R, 'record.json')):
                cur['then_job'] = 'applied'
            elif not (os.path.isfile(rv) and os.path.getmtime(rv) >= (jobs._at(j.get('started')) or 0) - 1):
                cur['then_job'] = 'not-finished'
            else:
                cur['then_job'] = 'starting'
            jobs.save(J, cur)
        if cur['then_job'] != 'starting':
            continue
        try:
            a = start_first_apply(s, j['run'], R)
        except ValueError as e:
            jobs.update(J, j['id'], then_job='refused', then_why=str(e))
            continue
        except Exception as e:  # review 10 L1: never left at 'starting'
            jobs.update(
                J,
                j['id'],
                then_job='refused',
                then_why=f"The apply couldn't start because of a problem in the app ({type(e).__name__}). Try again.",
            )
            continue
        jobs.update(J, j['id'], then_job=a['id'])


def start_first_apply(s, run, R):
    """Apply for a waiting run, after Finish review: run_api.sh's second call (the same command the terminal is told to
    run), in this run's folder (RUN_DIR) with the settings it stopped with (review_stop.json)."""
    if not os.path.isfile(os.path.join(R, 'review.json')):
        raise ValueError('Finish the review first: "Open the review page", then "Finish review".')
    src, why = first_original(s, R)
    if why:
        raise ValueError(why)
    stop = load(os.path.join(R, 'review_stop.json')) or {}
    env = {
        'RUN_DIR': R,
        **{
            k: v for k, v in (stop.get('env') or {}).items() if k in ('OCR_LANG', 'INTAKE_REUSE', 'INTAKE', 'OUT') and v
        },
    }
    name_, label_ = stop.get('name') or os.path.basename(os.path.dirname(R)), os.path.basename(R)
    p_ = run.split('/')
    if p_[0] == 'batches' and len(p_) == 3:
        name_, label_ = p_[2], p_[1]  # a batch's book: runs/batches/<label>/<name>
    argv = ['bash', 'run_api.sh', src, name_, label_]
    then = None
    if p_[0] == 'batches' and len(p_) == 3:  # a batch's book (D2a): its batch's summary is written again after
        then = {
            'kind': 'summary',
            'argv': ['bash', 'batch_api.sh', p_[1]],
            'env': config.child_env(s, {'SUMMARY_ONLY': '1'}),
            'env_set': {'SUMMARY_ONLY': '1'},
            'counted': False,
            'extra': {'what': 'Write the batch summary again'},
        }
    return jobs.create(
        s['jobs'],
        'apply',
        run,
        argv,
        config.child_env(s, env),
        env_set=env,
        R=R,
        what='Apply session 1',
        first=True,
        then=then,
    )


# ------------------------------------------------------------------ a run held at its review stop (#151)
# lib/aistatus.py says which AI steps did not finish; while it holds the run, "Open the review page" is refused and the run
# page shows each missing part, "Ask the AI again" (through spend.py authorize_retry, bound to the estimate shown), "Get
# a new estimate" (free) and "Review without the missing suggestions" (a name, then aistatus.set_override).
RETRY_JOBS = ('ai-retry', 'ai-retry-estimate')
HELD_INTRO = "Some AI suggestions are missing, so the review can't start yet."
HELD_WITHOUT = '"Review without the missing suggestions" lets the review start without them. Your name is recorded with this choice.'
HELD_TEST = '"Ask the AI again" isn\'t available in test mode.'
HELD_RESTARTED = (
    'The app restarted before the AI request started, so nothing was sent. Select "Get a new estimate", then '
    '"Ask the AI again".'
)
PAGES_FIRST = (
    '"Ask the AI again" requests the page readings first. The language suggestions are estimated again afterward, '
    'because the readings change some of the words.'
)
HELD_STEP = {'Language Suggestions': 'language', 'Page Readings': 'pages'}


def _held_text(t):
    """aistatus.lines()'s sentence after the colon (its counts already in plain words: "… (2 requests not finished).")."""
    return t.strip()


HELD_BACK_RAISE = 'To send more of them, raise the limit for language suggestions on the Settings page; then select "Get a new estimate".'
HELD_BACK_RAISE_BOOK = (
    'To send more of them, raise the limit per PDF on the Settings page; then select "Get a new estimate".'
)


def held_back_view(R, name='language_estimate.json'):
    """#159 (Patrick's decision: a warning before money is spent, never a refusal): the estimate's held-back word forms
    as the run page says them, {held_back_words, held_back_raise}, or {} when none are held back. `name`: the run's
    estimate, or the retry's (language_retry_estimate.json, review 31 M3)."""
    from lib import aistatus as AS

    try:
        e = json.load(open(os.path.join(R, name), encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    w = AS.held_back_words(e) if isinstance(e, dict) and not e.get('refused') else None
    if not w:
        return {}
    raise_ = (
        None
        if e.get('held_back_why') == 'forms'
        else HELD_BACK_RAISE_BOOK
        if (e.get('held_back_limit') or {}).get('which') == 'book'
        else HELD_BACK_RAISE
    )
    which = (
        'forms'
        if e.get('held_back_why') == 'forms'
        else 'book'
        if (e.get('held_back_limit') or {}).get('which') == 'book'
        else 'step'
    )
    return {
        'held_back_words': w,
        **({'held_back_raise': raise_} if raise_ else {}),
        'held_back_count': int(e.get('held_back') or 0),
        'held_back_which': which,
    }


def all_again(R, part, est):
    """review 29 L1: a language retry estimate that reuses nothing although the step had finished requests: the card says every request is
    sent again, and what changed since the run (237c F1): the instructions, or else the words asked about (another model sends nothing again,
    #227)."""
    if part != 'language' or int(est.get('reused') or 0) or not int(est.get('to_send') or 0):
        return None
    try:
        run_ = json.load(open(os.path.join(R, 'language_run.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return None
    from lib import aistatus as AS

    if not any(AS.finished(o, r_) for o, r_ in AS.pairs(run_)):
        return None
    n = int(est['to_send'])
    why = (
        'the instructions for language suggestions have changed'
        if run_.get('prompt_sha256') != est.get('prompt_sha256')
        else 'the words to ask about, or the text around them, have changed'
    )
    return (f'All {n:,} requests are' if n != 1 else 'The request is') + f' sent again because {why}.'


def held_parts(R, st):
    """[{heading, text, detail}] for each held part, from aistatus.lines(); the step's own `detail` (a tool's words) only
    for the folded "Details"."""
    from lib import aistatus as AS

    out = []
    for line in AS.lines(st):
        head, _, text = line.partition(': ')
        step = next((v for k, v in HELD_STEP.items() if head.startswith(k)), None)
        detail = (AS.outcome(R, step).get('detail') or None) if step else None
        out.append({'heading': head, 'text': _held_text(text), 'detail': detail})
    return out


def retry_cost_words(est):
    """'This uses AI credit: Expected Cost: $0.45 · Max Estimated Cost: $0.83.' (the expected figure only when known); the
    maximum is the limit the job is bound to (lib/costs.py round_up)."""
    from lib import costs

    x = est.get('expected') if isinstance(est.get('expected'), dict) else {}
    usd = x.get('usd') if isinstance(x.get('usd'), (int, float)) and not isinstance(x.get('usd'), bool) else None
    return (
        'This uses AI credit: '
        + (f'Expected Cost: ${usd:.2f} · ' if usd is not None else '')
        + f'Max Estimated Cost: ${costs.round_up(float(est.get("worst_case_usd") or 0)):.2f}.'
    )


def held_view(s, run, R, js=None):
    """The run page's card for a waiting run that is held, or None (not held)."""
    from lib import aistatus as AS
    from . import spend as SP, failures

    try:
        st = AS.status(R)
    except Exception:
        return None  # unreadable outcome files never hide the review: the review page checks again
    if not st['held']:
        return None
    js = js if js is not None else [j for j in jobs.all_jobs(s['jobs']) if j['run'] == run]
    part = AS.retry_parts(st)
    test = bool(s.get('test_reply_dir') or s.get('test_batch_from'))
    restarted = any(j['kind'] == 'ai-retry' and j['status'] == 'needs-spend' for j in js)
    retry, why = None, None
    if part and not test and not restarted:
        est = SP.retry_estimate(R, part)
        n = int((est or {}).get('to_read' if part == 'pages' else 'to_send') or 0)
        if est and isinstance(est.get('refused'), dict):
            why = est['refused'].get('words') or 'Asking the AI again was left out for its cost.'
        elif not est or not n:
            why = SP.NO_RETRY_ESTIMATE
        else:
            retry = {
                'part': part,
                'cost': retry_cost_words(est),
                'fingerprint': SP.retry_fingerprint(R, part),
                'note': PAGES_FIRST
                if part == 'pages' and (st['steps'].get('language') or {}).get('retry')
                else all_again(R, part, est),
                **(held_back_view(R, SP.RETRY_FILES['language']) if part == 'language' else {}),
            }  # review 31 M3: the warning here too
    last = js[-1] if js else None
    fail = (
        failures.explain(s, R, last)
        if last and last['kind'] in RETRY_JOBS and last['status'] in ('failed', 'interrupted')
        else None
    )
    return {
        'intro': HELD_INTRO,
        'parts': held_parts(R, st),
        'retry': retry,
        'why': why,
        'estimate': bool(part) and not test,
        'test': HELD_TEST if part and test else None,
        'restarted': HELD_RESTARTED if part and restarted and not test else None,
        'failure': fail,
        'without': HELD_WITHOUT,
    }


def held_refusal(s, R):
    """Why the first review can't start (#151), in plain words, or None."""
    from lib import aistatus as AS

    st = AS.status(R)
    if not st['held']:
        return None
    parts = ' '.join(f'{p["heading"]}: {p["text"]}' for p in held_parts(R, st))
    can = AS.retry_parts(st) and not (s.get('test_reply_dir') or s.get('test_batch_from'))
    return (
        "The review can't start yet because some AI suggestions are missing. "
        + parts
        + ' Select '
        + ('"Ask the AI again" or ' if can else '')
        + '"Review without the missing suggestions".'
    )


def start_ai_retry(s, run, R, body):
    """ "Ask the AI again" (#151): paid, through spend.py's one gate."""
    from . import spend as SP

    try:
        a = SP.authorize(s, 'retry', run, R, str((body or {}).get('fingerprint') or ''))
    except SP.Refused as e:
        raise ValueError(str(e))
    return jobs.create(
        s['jobs'],
        'ai-retry',
        run,
        a['argv'],
        config.child_env(s, a['env_set']),
        env_set=a['env_set'],
        R=R,
        paid=True,
        what='Ask the AI again',
        **a['extra'],
    )


def start_ai_retry_estimate(s, run, R):
    """ "Get a new estimate" for "Ask the AI again" (#151, free): the dry run run_api.sh's stop makes, into the part's
    retry estimate file only. It ends a retry left waiting by a restart (needs-spend), as a run's new estimate does."""
    from lib import aistatus as AS
    from . import spend as SP

    why = SP.retry_refusal(R)
    if why:
        raise ValueError(why)
    st = AS.status(R)
    part = AS.retry_parts(st)
    if not st['held'] or not part:
        raise ValueError(SP.NOTHING_TO_RETRY)
    AS.keep_models(R)  # 237c F8: a terminal retry interrupted before its stop, as run_api.sh reads it
    stop = load(os.path.join(R, 'review_stop.json')) or {}
    se = stop.get('env') if isinstance(stop.get('env'), dict) else {}
    A, out = os.path.join(R, '_audit'), os.path.join(R, SP.RETRY_FILES[part])
    if part == 'pages':
        argv = [sys.executable, 'read_pages.py', A, R, '--dry-run', '--estimate-to', out]
        model, cap = se.get('MODEL'), 'PAGE_READS_MAX_USD'
        done = (
            load(os.path.join(R, 'page_reads_run.json')) or {}
        )  # as for the language step below, for each kind of page
        ran = model or AS.page_model(done) or (load(os.path.join(R, 'run.json')) or {}).get('model')
        if ran and not str(ran).startswith('anthropic/'):
            model = SP.current_model_and_prompt()[0]
        if not str(AS.page_model(done, cjk=True) or 'anthropic/').startswith('anthropic/'):
            argv += ['--cjk-model', SP.current_cjk_model()]
    else:
        psrc = os.path.join(R, '_intake', 'intake.pdf')
        if not os.path.isfile(psrc):
            psrc, why = first_original(s, R)
            if why:
                raise ValueError(why.replace('Applying the reviewed decisions requires', 'A new estimate requires'))
        argv = [sys.executable, 'name_languages.py', A, R, '--pdf', psrc, '--dry-run', '--estimate-to', out]
        model, cap = se.get('LANGUAGE_MODEL'), 'LANGUAGE_MAX_USD'
        ran = model or AS.language_model(
            load(os.path.join(R, 'language_run.json'))
        )  # 237c F7: the app sends only to a Claude model, so
        if ran and not str(ran).startswith('anthropic/'):
            model = SP.current_language_model()  # what is left goes to the default
    if str(model or '').startswith('anthropic/'):
        argv += ['--model', model]
    env = {}  # review 29 M2: the step's current limit (Settings, else the code's default),
    L = costs.limits_of(s)  #   never the bound review_stop.json keeps
    lim = L.get('page_reads_usd' if cap == 'PAGE_READS_MAX_USD' else 'language_usd')
    if lim:
        env[cap] = f'{float(lim):.2f}'
    env['BOOK_MAX_USD'] = (
        f'{L["per_book_usd"]:.2f}'  # review 31 M1: the language step fills to the room left in the PDF's limit
    )
    if part == 'language':  # 237c F5: the dictionary settings decide which words are sent, and the retry runs with them
        env.update({k: str(se[k]) for k in ('DICT_SCOPE', 'DICT_LANG', 'DICT_BRACKETS_AI') if se.get(k)})
    return jobs.create(
        s['jobs'],
        'ai-retry-estimate',
        run,
        argv,
        config.child_env(s, env),
        env_set=env,
        R=R,
        supersede_waiting=True,
        what='Get a new estimate',
        part=part,
    )


def review_without(s, run, R, by):
    """ "Review without the missing suggestions" (#151): a person's name, then aistatus.set_override (ai_override.json): the
    hold is cleared and the review can start. A retry left waiting by a restart ends (superseded)."""
    from lib import aistatus as AS

    if os.path.isfile(os.path.join(R, 'review.json')):
        raise ValueError('The review is finished: its decisions are being applied.')
    if not AS.status(R)['held']:
        raise ValueError('No AI suggestions are missing in this run. Reload the page.')
    by = by.strip() if isinstance(by, str) else ''
    if not by:
        raise ValueError('Enter your name in "Your Name".')
    if '\n' in by or len(by) > 120:
        raise ValueError('Enter your name in one line of at most 120 characters.')
    J = s['jobs']
    with jobs.locked(J):
        for j in jobs.all_jobs(J):
            if j['run'] == run and j['kind'] == 'ai-retry' and j['status'] == 'needs-spend':
                j.update(status='superseded', ended=jobs.now(), superseded_by='review-without', note='dismissed')
                jobs.save(J, j)
        busy = jobs.busy(J, run, R, 'review')
        if busy:
            raise ValueError(busy)
        return AS.set_override(R, by, datetime.date.today().isoformat())


# ------------------------------------------------------------------ starting jobs
LOST_PAGE = (
    'The records of this book\'s earlier review sessions are missing, so "Review again" can\'t start a review: it would have no history to '
    'rest on. Whoever looks after the app can restore them from a backup.'
)  # the run page's line; the refusal itself is sessions.LOST


def start_review(s, run, R, port, src=None, discard_open=False, app_pid=None):
    """Queue Review again (with a pin first when the run has no basis yet). Returns the first job; raises ValueError. Refused before any pin or
    job when the review itself would be (sessions.may_reopen, 75b section 4a): nothing is queued or written then."""
    rec = load(os.path.join(R, 'record.json')) or {}
    if src not in (None, 'ai') and not re.fullmatch(r'\d{1,3}', str(src)):
        raise ValueError(f'no such session: {src}')
    try:
        S.not_cleared(R)
        S.may_reopen(R, rec, src, discard_open)
    except S.Refused as e:
        raise ValueError(str(e))
    pdf, why = pdf_needed(s, R, rec)
    if why:
        raise ValueError(why)
    back = (
        f'http://127.0.0.1:{port}/run/'
        + '/'.join(urllib.parse.quote(x, safe='') for x in run.split('/'))
        + '/?after=finish'
    )
    py = [sys.executable, 'review_workorder.py', R]
    argv = (
        py
        + ['--reopen']
        + (['--from', str(src)] if src else [])
        + (['--discard-open'] if discard_open else [])
        + (['--pdf', pdf] if pdf else [])
        + ['--no-browser', '--return-to', back]
        + reviewer_arg(s)
    )
    ss = S.sessions(R)
    op = [x for x in ss if x.get('status') == 'open']
    done = [x for x in ss if x.get('status') in ('finished', 'applied')]
    start = 'the beginning' if S.no_model(R) else "the AI's decisions"  # no AI call: a PDF edited by hand
    what = (
        f'Review again from {start}'
        if src == 'ai'
        else f'Review again from {S.label(f"{int(src):03d}")}'
        if src
        else f'Continue review ({S.label(op[-1]["id"]).capitalize()})'
        if op
        else f'Review again from {S.label(done[-1]["id"])}'
        if done
        else f'Review again from {start}'
    )
    review = {
        'kind': 'review',
        'argv': argv,
        'env': config.child_env(s),
        'counted': False,
        'extra': {'what': what, 'app_pid': app_pid},
    }
    pinned = S.basis(R) and os.path.exists(os.path.join(S.P(R)['audit'], 'digest.json'))
    if pinned:
        return jobs.create(
            s['jobs'],
            'review',
            run,
            argv,
            review['env'],
            counted=False,
            R=R,
            what=what,
            reuse_same=True,
            app_pid=app_pid,
        )
    return jobs.create(
        s['jobs'],
        'pin',
        run,
        py + ['--pin'] + (['--pdf', pdf] if pdf else []),
        config.child_env(s),
        R=R,
        then=review,
        reuse_same=True,
        what='Get the run ready (a free check), then ' + what[0].lower() + what[1:],
    )


def ocr_state(R, rec=None):
    """{needed, verdict, recorded, replaced, missing, changed, left} for the panel: Review OCR text is offered when needed; `recorded` changing tells the run
    page that its report is older than the verdict. None when the run has no intake. replaced (#227): the OCR words replaced after
    the approval was given, {n, pages}, or None. The report says it in the approval's own line, so the panel only links to the list.
    missing (#227): an AI reading a person chose is not in the PDF, so the verdict alone is not the whole answer; the pages are in "To-Do".
    changed (#227): the PDF holds text that the approval in force doesn't cover, so the panel says Not Reviewed, as every other place does; `verdict` stays
    the one on record. left (#227): "PDF 6-10 still require approval", only there when a verdict names some of the pages or a later change ended an approval;
    name: what OCR Text Approval reads then. pages (#227): the pages the verdict on record names, only there when it names some."""
    from lib import glance, ocrpages as OP
    from review import editedocr, ocr as O, ocrcover

    intake = editedocr.intake_of(R, rec)
    if not intake:
        return None
    v = (intake.get('review') or {}).get('ocr_text_approved')
    late = glance.ocr_replaced_notice(intake)
    now = ocrcover.current(R, rec, intake)['intake'] if rec else None
    past = bool(rec and glance.ocr_not_covered(now, rec))
    miss = bool(rec and not past and glance.readings_missing(now, rec))
    it = now or intake
    need = OP.left(it)
    v_now = OP.verdict_of(it)
    left = (
        '; '.join(glance.pages_left(it))
        if isinstance(v, dict)
        else OP.still(OP.waiting(intake))
        if glance.ended_approval(intake.get('review') or {})
        else ''
    )
    return {
        'needed': O.needed(intake),
        'verdict': v.get('verdict') if isinstance(v, dict) else None,
        'recorded': v.get('recorded') if isinstance(v, dict) else None,
        'replaced': late and {'n': late['n'], 'pages': late['pages']},
        'missing': miss,
        'changed': past,
        **({'left': left, 'name': glance.left_name(v_now, need) if v_now and need else 'Not Reviewed'} if left else {}),
        **({'pages': v['pages']} if isinstance(v, dict) and v.get('pages') else {}),
    }


def start_ocr(s, run, R, port, app_pid=None):
    """Queue Review OCR text: the OCR-only page (review_ocr.py --serve), which waits on a person, so it is not counted in
    max_jobs. Refused when the book needs no OCR approval, or when the run has no intake.pdf and no original is found."""
    st = ocr_state(R)
    if not st or not st['needed']:
        raise ValueError('This book has no OCR text that needs approval.')
    rec = load(os.path.join(R, 'record.json')) or {}
    argv = [
        sys.executable,
        'review_ocr.py',
        R,
        '--serve',
        '--no-browser',
        '--return-to',
        f'http://127.0.0.1:{port}/run/' + '/'.join(urllib.parse.quote(x, safe='') for x in run.split('/')) + '/',
    ]
    from review import ocrcover

    if not os.path.isfile(ocrcover.source_of(R)):
        doc = rec.get('document') or {}
        pdf = find_original(s, doc.get('sha256'), doc.get('file'))
        if not pdf:
            raise ValueError(
                f"The book's original PDF ({doc.get('file') or 'its file'}) wasn't found in the folder of original PDFs, "
                "so its pages can't be shown."
            )
        argv += ['--pdf', pdf]
    return jobs.create(
        s['jobs'],
        'ocr',
        run,
        argv,
        config.child_env(s),
        counted=False,
        R=R,
        what='Review OCR text',
        reuse_same=True,
        app_pid=app_pid,
    )


def start_apply(s, run, R):
    rec = load(os.path.join(R, 'record.json')) or {}
    why = os.path.exists(S.P(R)['promoting']) and S.history_blocked(
        R, rec
    )  # 81a L2: a save that waits for the records, said before any job
    if why:
        raise ValueError(why + ' ' + S.SAVE_WAITING)
    ss = S.sessions(R)
    u = unapplied(R, rec)
    if not u:
        fin = [x for x in ss if x.get('status') == 'finished']
        if not fin:
            raise ValueError('no finished session is waiting to be applied')
        newer = [x for x in ss if x.get('status') == 'applied' and S.sid_n(x['id']) > S.sid_n(fin[-1]['id'])]
        raise ValueError(
            f'{S.label(fin[-1]["id"])} was replaced by {S.label(newer[-1]["id"]) if newer else "a later session"}: '
            'Apply is offered only for the newest session'
        )
    pdf, why = pdf_needed(s, R, rec)
    if why:
        raise ValueError(why)
    argv = [sys.executable, 'review_workorder.py', R, '--apply'] + (['--pdf', pdf] if pdf else [])
    return jobs.create(s['jobs'], 'apply', run, argv, config.child_env(s), R=R, what=f'Apply {u["label"]}')


def start_discard(s, run, R):
    """Discard Session N: the open session marked abandoned (review_workorder.py --discard-open on its own; nothing
    deleted, the current result unchanged). Refused while its review page is open (Stop it first) or past Finish."""
    j = live_review(s, run)
    if j:
        if jobs.review_past_finish(jobs.run_dir(j, s['runs']), j.get('started')):
            raise ValueError('This review is past "Finish review" and is being applied: it can\'t be discarded now.')
        op = [x for x in S.sessions(R) if x.get('status') == 'open']
        raise ValueError(
            'The review page is open: select "Stop reviewing" first, then "'
            + (f'Discard {S.label(op[-1]["id"]).capitalize()}' if op else 'Discard')
            + '."'
        )
    op = [x for x in S.sessions(R) if x.get('status') == 'open']
    if not op:
        raise ValueError('no session is open')
    argv = [sys.executable, 'review_workorder.py', R, '--discard-open']
    return jobs.create(
        s['jobs'], 'discard', run, argv, config.child_env(s), R=R, what=f'Discard {S.label(op[-1]["id"])}'
    )


def stop_review(s, run, R):
    """Stop reviewing: Ctrl+C to the live review child, only while it is before Finish (decided from disk)."""
    j = live_review(s, run)
    if not j:
        raise ValueError('no review page is open for this run')
    ok, why = jobs.interrupt(s['jobs'], j['id'], s['runs'])
    if not ok:
        raise ValueError(why)
    return j


STOPPABLE = ('reopen', 'ocr review')  # lock holders that serve a review page (Ctrl+C closes it, nothing lost)


def stop_other(s, run, R):
    """Stop the other review: Ctrl+C to the review process holding reviews/.lock that the app did not start (a terminal's
    review_workorder.py --reopen or review_ocr.py --serve), as Stop does for the app's own; refused past Finish, for an
    apply or a discard, and when the app's own job holds it (its card has Stop)."""
    if live_review(s, run):
        raise ValueError('This review was started here: use "Stop reviewing" on its card.')
    h = jobs.lock_holder(R)
    if not h:
        raise ValueError('No other review of this run is open now.')
    pid, what, since = h
    if what not in STOPPABLE:
        raise ValueError(jobs.lock_words(what, since))
    if jobs.review_past_finish(R, since):
        raise ValueError('This review is past "Finish review" and is being applied: it can\'t be stopped now.')
    from review import sessions as S

    try:
        if not S.review_process(pid):
            raise OSError  # it ended and a step it started still runs, or its number is another program's now
        os.kill(int(pid), signal.SIGINT)
    except (OSError, TypeError, ValueError):
        raise ValueError('The other review could not be reached; it may have just ended.')
    return {'pid': pid, 'what': what}
