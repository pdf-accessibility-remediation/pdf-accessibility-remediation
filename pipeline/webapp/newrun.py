"""webapp/newrun.py: a single run started from the home page (#45, home interface): New Run's form, the free estimate
job, "Get a new estimate", "Try again" (decided from disk), "Spend" (through webapp/spend.py), and "New run from the
saved reply". Every command is run_api.sh's own; nothing here sends to the AI service except the spend job spend.py made.

    estimate     ESTIMATE=1 ASK_LANG=1 bash run_api.sh <book> <short name> <run name>   intake, audit, decide.py --dry-run; when pages
                 need OCR it stops first for "Language of the Scanned Pages" (D4), then ESTIMATE=1 [OCR_LANG=…] again
    spend        AUTO=1 MAX_USD=… MODEL=… REVIEW=1 [OCR_LANG] bash run_api.sh …           paid (spend.authorize)
    rerun        REVIEW=1 [OCR_LANG] bash run_api.sh …   free: only when a complete reply is saved (03 §2); a rerun that would
                 reach a new call stops at run_api.sh's y/N question (stdin is empty) and the page says to get a new estimate.
                 With SAVED_REPLY_ONLY=1, "Finish from the saved reply" (webapp/savedrun.py), it can't reach one
    replay       python3 review_workorder.py <run> --replay-to <new folder>, then INTAKE_REUSE=1 REPLY=… REVIEW=1 RUN_DIR=…
                 bash run_api.sh … (free; for a run that can no longer be reviewed)

The short name (runs/<name>/) comes from the book's file name and is unique per sha256: a folder already holding runs
of another book gets "-2", "-3"… (02 M4). The Run Name is the label; any folder or job that already names it is refused.
"""

import os, re, sys
from lib import costs, damage, savedreply
from lib.staffwords import PERSISTS, REPORT
from . import config, jobs, books as BK, spend as SP, runmeta as RM

RUN_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
E = None


def _load(p):
    """The file's object; {} for anything else."""
    return RM.record(p)


def clean_stem(file):
    return re.sub(r'[^A-Za-z0-9_-]+', '_', os.path.splitext(os.path.basename(file))[0]).strip('_-') or 'book'


def folder_shas(d, s=None):
    """The sha256s of the books whose runs are in runs/<name>/ (each label's intake or record, or its own PDF: R17), and
    whether every label could be read."""
    out, all_known = set(), True
    try:
        labels = [e.path for e in os.scandir(d) if e.is_dir() and not e.name.startswith('.')]
    except OSError:
        return out, True
    for L in labels:
        sha = (
            RM.original(L)['sha256']
            or RM.document(_load(os.path.join(L, 'record.json')))['sha256']
            or RM.sha(RM.record(os.path.join(L, 'review_stop.json')).get('sha256'))
        )
        if not sha and s is not None:
            from . import runs as RN

            sha = RN.own_sha(s, L)
        if sha:
            out.add(sha)
        elif os.listdir(L):
            all_known = False
    return out, all_known


def short_name(s, book, taken_jobs=None):
    """runs/<name>/ for this book: its cleaned file stem, unless that folder holds runs of another sha256 (then -2, -3…)."""
    base = clean_stem(book['path'])
    n = 1
    taken_jobs = (
        taken_jobs
        if taken_jobs is not None
        else {(j['run'].split('/')[0], j.get('book_sha')) for j in jobs.all_jobs(s['jobs']) if j.get('book_sha')}
    )
    while True:
        name = base if n == 1 else f'{base}-{n}'
        d = os.path.join(s['runs'], name)
        others = {sh for nm, sh in taken_jobs if nm == name and sh != book['key']}
        if name not in ('batches',) and not others:
            if not os.path.isdir(d):
                return name
            shas, known = folder_shas(d, s)
            if known and shas <= {book['key']}:
                return name
        n += 1


def run_taken(s, R):
    run = os.path.relpath(os.path.realpath(R), os.path.realpath(s['runs'])).replace(os.sep, '/')
    return (
        os.path.exists(R)
        or any(j.get('dir') == os.path.abspath(R) for j in jobs.all_jobs(s['jobs']))
        or jobs.names_run(s['jobs'], run)
    )


def check_untagged(s, setup, book):
    from . import checks

    if book.get('tagged') is False and not checks.untagged_ready(setup or []):
        raise ValueError(
            "Text recognition (OCR) isn't set up on this computer, and this PDF requires it. It must be installed before the PDF can be processed. "
            + REPORT
        )


# ------------------------------------------------------------------ the PDF a new run takes (R17, Patrick 2026-11-07)
def book_of_run(s, run):
    """ "New run of this PDF": the PDF of an existing run (its own copy, or for a run made before R17 the original found
    by sha256 in samples/ or uploads/), as a book entry {path, key, file, name, locked, protected, draft}, or None."""
    from . import home as HM, runs as RN, names as NM

    R = dict(HM.run_folders(s['runs'])).get(run)
    if not R:
        return None
    p = RN.own_pdf(R)
    if p:
        sha, file = RN.own_sha(s, R), os.path.basename(p)
    else:
        doc, o = RM.document(_load(os.path.join(R, 'record.json'))), RM.original(R)
        sha, file = doc['sha256'] or o['sha256'], doc['file'] or o['file']
        p = RN.find_original(s, sha, file) if sha else None
        if not p:
            return None
    m = BK.read_meta(p)
    return {
        'path': p,
        'key': sha,
        'file': BK.shown_file(file or os.path.basename(p)),
        'name': NM.book_name(s, sha, file or os.path.basename(p)),
        'locked': bool(m.get('locked')),
        'protected': bool(m.get('protected')),
        'draft': bool(m.get('draft')),
        'from_run': run,
    }


def take_pdf(s, book, R):
    """The new run's own PDF: the upload moved into <R>/source/ (rename; it leaves the upload list), or a copy when it
    comes from another run, or when a run made before R17 still reads that very upload (it then stays listed).
    Returns (path, 'moved' | 'copied'); raises ValueError in plain words, moving nothing."""
    from . import trash as TR

    try:
        if book.get('from_run'):
            return BK.copy_into(s, book['path'], book['key'], R), 'copied'
        with BK._uploads_lock(s['uploads']):
            if not os.path.isfile(book['path']) or BK.sha_file(book['path']) != book['key']:
                raise ValueError(
                    "This PDF's file has changed or is gone. Go back to the home page to see the list again."
                )
            if TR.upload_still_needed(s, book['path'], book['key']):
                return BK.copy_into(s, book['path'], book['key'], R), 'copied'
            return BK.move_into(s, book, R), 'moved'
    except BK.Refused as e:
        raise ValueError(e.words)


def give_back(s, p, mode, orig):
    """Undo take_pdf when the job can't be made: a moved PDF goes back to the upload list through take_back (under the
    uploads lock, a numbered name when its own is taken: never over a PDF uploaded meanwhile, 18-N1); a copy is removed."""
    try:
        if mode == 'moved':
            BK.take_back(s, p)
        else:
            os.remove(p)
        os.rmdir(os.path.dirname(p))
    except OSError:
        pass


# ------------------------------------------------------------------ the estimate (free)
def start_estimate(s, setup, key, plain, from_run=None):
    """New Run: the free estimate job. `plain`: the Run Name in the person's own words (optional); the folder label is
    derived from it (webapp/names.py label_for) and the plain name is kept by the app only. The run takes its PDF into
    its own folder first (take_pdf, R17). Returns the job; raises ValueError with the reason (plain words)."""
    from . import names as NM

    book = book_of_run(s, from_run) if from_run else BK.by_key(s, key)
    if not book:
        raise ValueError("This PDF's file has changed or is gone. Go back to the home page to see the list again.")
    if BK.cant_start(book):
        raise ValueError(BK.cant_start(book)[1])
    plain = NM.clean_name(plain)
    if not plain:
        raise ValueError('Enter a name for the run.')  # P10: required, no date fallback
    m = BK.read_meta(book['path'])
    book['tagged'] = m.get('tagged')
    check_untagged(s, setup, book)
    name = short_name(s, book)
    for _ in range(20):  # two requests can fold to the same free label at once (07 L1):
        run_name = NM.label_for(plain, 'run', lambda lab: run_taken(s, os.path.join(s['runs'], name, lab)))
        R = os.path.join(s['runs'], name, run_name)
        try:
            os.makedirs(R)
            break  #   the second derives it again ("_2")
        except FileExistsError:
            continue
    else:
        raise ValueError('A run with this name is being started right now. Try again in a moment.')
    try:
        path, mode = take_pdf(s, book, R)
    except ValueError:
        try:
            os.rmdir(os.path.join(R, 'source'))
        except OSError:
            pass
        try:
            os.rmdir(R)
        except OSError:
            pass
        raise
    if plain:
        NM.set_run_name(s, f'{name}/{run_name}', plain)
    env = {'ESTIMATE': '1', 'ASK_LANG': '1'}  # D4: the OCR language is asked only when pages need OCR (webapp/lang.py)
    argv = ['bash', 'run_api.sh', path, name, run_name]
    try:
        return jobs.create(
            s['jobs'],
            'estimate',
            f'{name}/{run_name}',
            argv,
            config.child_env(s, env),
            env_set=env,
            R=R,
            supersede_waiting=True,
            what='Get the estimate',
            book_sha=book['key'],
            book_file=book['file'],
            pdf=mode,
        )
    except Exception:
        give_back(s, path, mode, book['path'])
        try:
            os.rmdir(R)
        except OSError:
            pass
        raise


def answer_language(s, run, R, lang, by='', confirmed=False, body=None):
    """ "Language of the Scanned Pages" answered (D4): the estimate again, with that OCR language (English: unset).
    by: optional person name recorded with the choice at intake's CJK stop; confirmed: the request says the person
    confirmed in the dialog, required at intake's CJK stop (review 10 F6); body: the request, with the pages to read again there (#227)."""
    from . import lang as LG

    RM.refuse(R)
    jobs.refuse_held(s['jobs'], run)
    q = LG.question(s, R) or {}
    name = LG.check(s, R, lang)
    LG.check_stop(q, lang, confirmed)
    if (
        q.get('kind') == 'reocr' and lang == LG.KEEP and not q.get('stopped')
    ):  # #121: nothing to run; the estimate already shown stands
        LG.keep_layer(R)
        return None
    ej = [j for j in jobs.all_jobs(s['jobs']) if j['run'] == run and j['kind'] == 'estimate']
    if not ej:
        raise ValueError(
            "This run wasn't started from the home page, so its settings aren't known here. Start a new run from the home page."
        )
    e = ej[-1]
    if not e['argv']:
        raise damage.Refused(damage.earlier_job())  # refused before the answer is written into the run's folder
    if q.get('stopped'):  # intake's CJK stop: some pages read again, the whole PDF, or the text kept (lang.py answer)
        a = LG.answer(s, R, q, lang, name, body, by, e.get('env_set') or {})
        env = {'ESTIMATE': '1', **a['env']}
        keep = {k: e.get(k) for k in ('book_sha', 'book_file')}
        return jobs.create(
            s['jobs'],
            'estimate',
            run,
            e['argv'],
            config.child_env(s, env),
            env_set=env,
            R=R,
            supersede_waiting=True,
            what=f'Get the estimate ({a["words"]})',
            **({} if lang == LG.KEEP else {'ocr_name': name}),
            **keep,
        )
    env = {
        **LG.env_for(lang, reocr=q.get('kind') == 'reocr'),  # review 08 M1: pages kept before stay kept
        **{k: v for k, v in (e.get('env_set') or {}).items() if k == 'KEEP_CJK_PAGES'},
    }
    keep = {k: e.get(k) for k in ('book_sha', 'book_file')}
    return jobs.create(
        s['jobs'],
        'estimate',
        run,
        e['argv'],
        config.child_env(s, env),
        env_set=env,
        R=R,
        supersede_waiting=True,
        what=f'Get the estimate ({"OCR text read again: " if q.get("kind") == "reocr" else ""}{name})',
        ocr_name=name,
        **keep,
    )


def again_estimate(s, run, R):
    """ "Get a new estimate": the same settings as the run's last estimate job (never a form again)."""
    ej = [j for j in jobs.all_jobs(s['jobs']) if j['run'] == run and j['kind'] == 'estimate']
    if not ej:
        raise ValueError(
            "This run wasn't started from the home page, so its settings aren't known here. Start a new run from the home page."
        )
    if os.path.isfile(os.path.join(R, 'record.json')):
        raise ValueError('This run has finished.')
    if os.path.isfile(os.path.join(R, 'workorder.ai.json')):
        raise ValueError('The AI\'s decisions are waiting for a review: "Open the review page".')
    e = ej[-1]
    argv = list(e['argv'])
    if len(argv) > 2 and not os.path.isfile(argv[2]):  # #93 (review 09 M1): moved to the Trash, then uploaded again
        back = SP.uploaded_again(s, e)
        if back:
            argv[2] = back
        else:
            from . import runs as RN

            if RN.moved_words(s, e.get('book_sha')):
                raise ValueError(SP.MOVED)
    env = {
        k: v
        for k, v in (e.get('env_set') or {}).items()
        if k
        in (
            'ESTIMATE',
            'OCR_LANG',
            'ASK_LANG',
            'REOCR',
            'REOCR_PAGES',
            'KEEP_CJK_PAGES',
            'DICT_SCOPE',
            'DICT_LANG',
            'DICT_BRACKETS_AI',
        )
    }
    le = _load(os.path.join(R, 'language_estimate.json')) or {}
    ds = (
        le.get('dictionary_settings')
        if isinstance(le, dict) and isinstance(le.get('dictionary_settings'), dict)
        else None
    )
    if ds:
        if ds.get('scope') and 'DICT_SCOPE' not in env:
            env['DICT_SCOPE'] = str(ds['scope'])
        if ds.get('lang') and 'DICT_LANG' not in env:
            env['DICT_LANG'] = str(ds['lang'])
        if ds.get('brackets_ai') is not None and 'DICT_BRACKETS_AI' not in env:
            env['DICT_BRACKETS_AI'] = '1' if ds['brackets_ai'] else '0'
    keep = {k: e.get(k) for k in ('book_sha', 'book_name', 'book_file', 'run_name', 'ocr_name')}
    return jobs.create(
        s['jobs'],
        'estimate',
        run,
        argv,
        config.child_env(s, env),
        env_set=env,
        R=R,
        supersede_waiting=True,
        what='Get a new estimate',
        **keep,
    )


def dict_estimate(s, run, R, body):
    """#162 (M1): re-run name_languages.py --dry-run (free, no AI call) with updated dictionary-rule settings so the
    pending Estimate card shows the exact updated cost and fingerprint before Spend."""
    import subprocess
    from lib import langtag

    if os.path.isfile(os.path.join(R, 'record.json')) or os.path.isfile(os.path.join(R, 'workorder.ai.json')):
        raise ValueError('This run has moved past the estimate step.')
    RM.refuse(R)
    jobs.refuse_held(s['jobs'], run)
    if any(j['run'] == run and j['status'] in jobs.ACTIVE for j in jobs.all_jobs(s['jobs'])):
        raise ValueError('A job is already running for this PDF. Wait for it to finish first.')
    scope_raw = str((body or {}).get('scope') or 'entries').strip().lower()
    scope = {'entries_and_examples': 'entries', 'headwords_only': 'headwords', 'ai': 'off'}.get(scope_raw, scope_raw)
    if scope not in ('entries', 'headwords', 'off'):
        raise ValueError('Choose a valid Dictionary Language Rule scope.')
    lang_raw = str((body or {}).get('lang') or '').strip()
    lang = ''
    if lang_raw:
        cand = langtag.without_suppressed_script(langtag.shortest(lang_raw) or lang_raw)
        if langtag.valid_part(cand):
            lang = cand
        else:
            c2 = langtag.custom(lang_raw)
            if c2 and langtag.registered(c2):
                lang = c2
        if not lang:
            raise ValueError('Choose a valid target language.')
    brackets_ai = bool((body or {}).get('brackets_ai'))
    A = os.path.join(R, '_audit')
    if not os.path.isdir(A):
        raise ValueError('This run has no audit yet. Select "Get a new estimate" first.')
    pdf = os.path.join(R, '_intake', 'intake.pdf')
    if not os.path.isfile(pdf):
        from . import runs as RN

        pdf = RN.own_pdf(R)
        if not (pdf and os.path.isfile(pdf)):
            ej = [j for j in jobs.all_jobs(s['jobs']) if j['run'] == run and j['kind'] == 'estimate']
            if ej and len(ej[-1].get('argv') or []) > 2 and os.path.isfile(ej[-1]['argv'][2]):
                pdf = ej[-1]['argv'][2]
    if not (pdf and os.path.isfile(pdf)):
        raise ValueError('The PDF for this run was not found. Select "Get a new estimate" first.')
    L = costs.limits_of(s)
    extra = {
        'LANG_TAGS': 'on',
        'BOOK_MAX_USD': f'{L["per_book_usd"]:.2f}',
        'LANGUAGE_MAX_USD': f'{L["language_usd"]:.2f}',
        'DICT_SCOPE': scope,
        'DICT_BRACKETS_AI': '1' if brackets_ai else '0',
    }
    if lang:
        extra['DICT_LANG'] = lang
    argv = [
        sys.executable,
        'name_languages.py',
        A,
        R,
        '--pdf',
        pdf,
        '--dry-run',
        '--dict-scope',
        scope,
        '--dict-brackets-ai',
        '1' if brackets_ai else '0',
    ]
    if lang:
        argv += ['--dict-lang', lang]
    r = subprocess.run(
        argv, cwd=config.PIPELINE, env=config.child_env(s, extra), capture_output=True, text=True, timeout=60
    )
    if r.returncode != 0:
        raise ValueError('The language estimate could not be updated. Select "Get a new estimate".')
    return True


# ------------------------------------------------------------------ Try again, decided from disk (03 §2)
def retry_kind(R):
    """What "Try again" does for an unfinished run: 'rerun' (free: a complete reply is saved), 'apply' (the review stop),
    'estimate' (everything else: a new estimate, then Spend), or None (finished)."""
    if os.path.isfile(os.path.join(R, 'record.json')):
        return None
    if os.path.isfile(os.path.join(R, 'workorder.ai.json')):
        return 'apply'
    run = RM.record(os.path.join(R, 'run.json'))
    if RM.part(run, 'figure_passes').get('state') == 'calling':
        return 'estimate'  # stopped during its figure requests (#63): run_api.sh logs them, and the estimate covers the missing ones
    if os.path.isfile(os.path.join(R, 'workorder.json')) and os.path.isfile(os.path.join(R, 'response.json')):
        return 'rerun'
    if (
        os.path.isfile(os.path.join(R, 'response.json'))
        and RM.part(run, 'usage').get('cost_usd')
        and run.get('finish_reason') not in (None, 'length')
        and not run.get('error')
        and not run.get('response_from')
        and not RM.part(run, 'estimate').get('passes')
    ):
        return 'rerun'  # a planned book's figure requests would need new calls
    return 'estimate'


def last_start(s, run):
    """The job that a rerun takes its PDF and settings from, or None."""
    ej = [j for j in jobs.all_jobs(s['jobs']) if j['run'] == run and j['kind'] in ('estimate', 'spend', 'rerun')]
    return ej[-1] if ej else None


def pdf_of(job):
    """The PDF that a job of run_api.sh is started with, or None when it is no longer there."""
    argv = job['argv'] if job else []
    path = argv[2] if len(argv) > 2 and argv[1] == 'run_api.sh' else None
    return path if path and os.path.isfile(path) else None


def refuse_other_pdf(R, src, saved_only):
    """ValueError when the AI's saved answers can't be used for the PDF of the rerun, as run_api.sh refuses it once it starts."""
    if not src:
        said = "This PDF's file is no longer in its place, so it can't be processed."
    elif (savedreply.finish_other if saved_only else savedreply.other_pdf)(R, src):
        said = "The AI's saved reply can't be used: it was made for another file than the one this PDF has now."
    else:
        return
    raise ValueError(f'{said} {damage.NOTHING} To continue, {damage.NEW_RUN} {PERSISTS}')


def start_rerun(s, run, R, saved_only=False):
    """ "Try again" when a complete reply is saved: run_api.sh again, free (no AUTO, no ESTIMATE). saved_only: a part of what the PDF has cost can't be
    read, so run_api.sh may send nothing at all (webapp/savedrun.py; jobs.refuse_busy asks lib/savedreply.py whether the reply is enough)."""
    if not saved_only and retry_kind(R) != 'rerun':
        raise ValueError('A new AI request is needed. Get a new estimate first.')
    e = last_start(s, run)
    if not e:
        raise ValueError("This run wasn't started from the home page, so its settings aren't known here.")
    if not saved_only or savedreply.ready(R):  # else jobs.create says what the reply lacks
        refuse_other_pdf(R, pdf_of(e), saved_only)
    env = {
        k: v for k, v in (e.get('env_set') or {}).items() if k in ('OCR_LANG', 'REOCR', 'REOCR_PAGES', 'KEEP_CJK_PAGES')
    }  # #121, review 06: the intake it was estimated on
    env['REVIEW'] = '1'  # every app run stops for review (D2), whatever an older job file says
    if saved_only:
        env[savedreply.NAME] = '1'
    keep = {k: e.get(k) for k in ('book_sha', 'book_name', 'book_file', 'run_name', 'ocr_name')}
    return jobs.create(
        s['jobs'],
        'rerun',
        run,
        e['argv'],
        config.child_env(s, env),
        env_set=env,
        R=R,
        supersede_waiting=saved_only,  # a start left waiting by a restart: it can't be sent any more
        what=damage.FINISH if saved_only else 'Try again (the saved reply is reused)',
        **keep,
    )


# ------------------------------------------------------------------ Spend
def start_spend(s, run, R, body):
    try:
        a = SP.authorize(s, str(body.get('kind') or 'workorder'), run, R, str(body.get('fingerprint') or ''))
    except SP.Refused as e:
        raise ValueError(str(e))
    return jobs.create(
        s['jobs'],
        'spend',
        run,
        a['argv'],
        config.child_env(s, a['env_set']),
        env_set=a['env_set'],
        R=R,
        paid=True,
        what='AI Remediation' + (' (test: a saved reply)' if a['extra']['test'] else ''),
        **a['extra'],
    )


# ------------------------------------------------------------------ New run from the saved reply (decided 2026-10-28)
def start_replay(s, run, R, label):
    """A new run of the same book from this run's saved reply (free), for a run that can no longer be reviewed: the
    intake result and the reply are copied (review_workorder.py --replay-to), then run_api.sh with INTAKE_REUSE=1 REPLY=…
    REVIEW=1 in the new folder. The original PDF is found by its sha256."""
    from lib import release as REL

    if REL.cleared(R):
        raise ValueError("This PDF's working files were cleared, so its saved reply can't be used again.")
    rec = _load(os.path.join(R, 'record.json')) or {}
    if not rec.get('raw_reply'):
        raise ValueError('This run has no saved AI reply.')
    label = str(label or '').strip()
    if not RUN_NAME.fullmatch(label):
        raise ValueError(
            'A Run Name starts with a letter or digit and uses only letters, digits, "-" and "_" (at most 64).'
        )
    from . import runs as RN

    doc = rec.get('document') or {}
    src = (
        RN.own_pdf(R)
        if RN.own_sha(s, R) == doc.get('sha256')
        else RN.find_original(s, doc.get('sha256'), doc.get('file'))
    )
    if not src:
        raise ValueError("The book's original PDF wasn't found in the folder of original PDFs or of added books.")
    parent = (
        os.path.dirname(R)
        if not run.startswith('batches/')
        else os.path.join(s['runs'], short_name(s, {'path': src, 'key': doc.get('sha256')}))
    )  # 05 L2
    name = os.path.basename(parent)
    # the path as the jobs name it, so that a queued twin is found also when the runs folder is a link; where it leads is checked too
    D_ = os.path.abspath(os.path.join(parent, label))
    real = os.path.realpath(D_)
    # the Run Name passed RUN_NAME above: both paths stay inside the book's folder too
    if not D_.startswith(os.path.abspath(parent) + os.sep) or not real.startswith(os.path.realpath(parent) + os.sep):
        raise ValueError(
            'A Run Name starts with a letter or digit and uses only letters, digits, "-" and "_" (at most 64).'
        )
    if os.path.lexists(D_) or run_taken(s, D_) or run_taken(s, real) or os.path.lexists(D_ + '.reply.txt'):
        raise ValueError(f'A run named "{label}" already exists for this book. Choose another Run Name.')
    os.makedirs(D_)
    try:
        src = BK.copy_into(
            s, src, doc.get('sha256'), D_
        )  # R17: the new run carries its own copy (replay_to allows source/)
    except BK.Refused as e:
        import shutil

        shutil.rmtree(D_, ignore_errors=True)
        raise ValueError(e.words)
    reply = D_ + '.reply.txt'
    env = {'INTAKE_REUSE': '1', 'REPLY': reply, 'REVIEW': '1', 'RUN_DIR': D_}
    nxt = {
        'kind': 'replay',
        'argv': ['bash', 'run_api.sh', src, name, label],
        'env': config.child_env(s, env),
        'env_set': env,
        'extra': {
            'what': 'Run the book from the saved reply',
            'run_name': label,
            'book_sha': doc.get('sha256'),
            'book_file': doc.get('file'),
            'book_name': BK.name_of_sha(s, doc.get('sha256'), doc.get('file')),
        },
    }
    return jobs.create(
        s['jobs'],
        'replay-copy',
        f'{name}/{label}',
        [sys.executable, 'review_workorder.py', R, '--replay-to', D_],
        config.child_env(s),
        R=D_,
        then=nxt,
        what='Copy the saved reply and the intake result',
        run_name=label,
        book_sha=doc.get('sha256'),
        book_file=doc.get('file'),
        book_name=BK.name_of_sha(s, doc.get('sha256'), doc.get('file')),
    )


# ------------------------------------------------------------------ the New Run page
def runs_of(s, sha, but=None):
    """The runs a PDF already has (blind QA #11), newest first: [{run, name, words, url}]. but: the run the form was opened from."""
    from . import home as HM, names as NM, runs as RN

    if not sha:
        return []
    nm = NM.snapshot(s)
    return [
        {
            'run': r['run'],
            'name': nm.shown_run(r['run']),
            'words': r['words'],
            'batch': bool(r.get('batch')),
            'url': RN.run_url(s, os.path.join(s['runs'], *r['run'].split('/'))),
        }
        for r in HM.index(s, nm)['runs']
        if r.get('sha') == sha and r['run'] != but
    ]


def already_words(rows, E):
    """ "This PDF already has a run: t1 (Ready to Review). Open it", so the next step doesn't pay twice for one PDF by accident."""
    if not rows:
        return ''
    one = (
        lambda r: f'{"batch " if r["batch"] else ""}{E(r["name"])} ({E(r["words"])}). <a href="{E(r["url"])}">Open it<span class="vh">: {E(r["name"])}</span></a>'
    )
    if len(rows) == 1:
        return f'<p class="pp-warn-t nr-has">This PDF already has a run: {one(rows[0])}</p>'
    more = f'<li>{len(rows) - 5} more, on the home page</li>' if len(rows) > 5 else ''
    return (
        f'<div class="nr-has"><p class="pp-warn-t">This PDF already has {len(rows)} runs:</p><ul>'
        + ''.join(f'<li>{one(r)}</li>' for r in rows[:5])
        + more
        + '</ul></div>'
    )


def form_part(s, key, run=None):
    """New Run's pop-up (T4, Patrick 2026-11-07): its heading, the PDF and the form, for webapp/shared.js to put in a dialog
    on the page it was opened from; run: "New run of this PDF" (R17), the new run gets a copy of that run's PDF.
    "Get the estimate" starts only the free estimate (the paid step stays "Start remediation" on the run page)."""
    import html

    E = html.escape
    book = book_of_run(s, run) if run else BK.by_key(s, key)
    head = '<h2 id="dlg-h">New Run</h2>'
    if not book:
        return head + (
            "<p>This PDF's file has changed or is gone. Reload the page.</p>"
            '<div class="pp-row"><button type="button" data-cancel>Close</button></div>'
        )
    what = ''  # U1 (Patrick, 2026-11-07): "New run of this PDF" says what it does
    if run and run.startswith('batches/'):
        what = '<p class="mc-help nr-what">This makes a separate single run with its own copy of this PDF. The batch and its run are not changed.</p>'
    elif run:
        what = '<p class="mc-help nr-what">This makes a separate run with its own copy of this PDF. The run it comes from is not changed.</p>'
    return head + (
        f'<p class="mc-book"><span class="hm-book">{E(book["name"])}</span><span class="hm-file">Source PDF: {E(book["file"])}</span></p>{what}'
        + already_words(runs_of(s, book.get('key'), run), E)
        + '<form class="hm-form" data-api="/api/new/estimate" novalidate>'
        + (
            f'<input type="hidden" name="run" value="{E(run)}">'
            if run
            else f'<input type="hidden" name="book" value="{E(book["key"])}">'
        )
        + '<div class="mc-field"><label for="nr-name">Run Name</label>'
        '<input type="text" id="nr-name" name="run_name" maxlength="120" required data-field="name" aria-describedby="nr-name-e">'
        '<p class="pp-warn-t pp-field-e" id="nr-name-e" hidden></p></div>'
        '<p class="mc-help">"Get the estimate" prepares the PDF and calculates the expected cost of the AI request. It is free: nothing is sent to the AI '
        'until you select "Start remediation" on the next page.</p>'
        '<div class="pp-msg dlg-msg" tabindex="-1" hidden></div>'
        '<div class="pp-row"><button type="submit" class="pp-primary">Get the estimate</button><button type="button" data-cancel>Cancel</button></div>'
        '</form>'
    )
