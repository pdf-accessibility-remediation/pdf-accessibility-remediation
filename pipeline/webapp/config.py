"""webapp/config.py: the app's settings, from one place, and the environment its children get.

Layers, later wins:  webapp/settings.json (committed, neutral) < webapp/settings.local.json (git-ignored, this machine:
VERAPDF, the Java path) < --config FILE < an exported VERAPDF. Relative paths are relative to pipeline/.

    host, port         where the app listens. Only a loopback address is accepted until the app has logins.
    runs, samples, uploads, jobs   the folders (jobs: the queue, logs and the dispatch lock)
    max_jobs           (3) single runs at once; a batch runs alone (nothing else counted starts while it runs: D1)
    batch_jobs         books of a batch in progress at once (batch_api.sh's JOBS, 10)
    max_books_per_batch   the most books New Batch accepts (the app only: batch_api.sh in a terminal has no cap)
    upload_max_mb      "Add a Book": the largest PDF accepted, in MB (default 1024)
    limits             dollars: per_call_usd (one AI call), language_usd (the language step), page_reads_usd (the page
                       readings, #49), per_book_usd (a PDF, #63), per_batch_usd (a batch); what the pages compare estimates
                       with, and the most a Spend may bind. An estimate job's dry runs get language_usd and page_reads_usd as
                       LANGUAGE_MAX_USD and PAGE_READS_MAX_USD (#155). Not set in settings.json: the defaults are
                       DEFAULT_LIMITS in lib/costs.py, the one place, and each value here is at most LIMIT_CEILINGS there
                       (ten times the default); set here only to override them on this computer
    tools              VERAPDF (path to the launcher) and path_prepend (folders put first on the children's PATH: Java)
    test_reply_dir     tests only, and only from --config: never from a committed or local settings file. Spend then runs
                       REPLY=<test_reply_dir>/<name>.txt instead of a paid call, and every page says "Test"
    test_batch_from    tests only, from --config only: a batch's Spend runs FROM=<label> (saved replies) instead of paid calls
    trash_dir          tests only, from --config only: where "Move to Trash" moves things instead of ~/.Trash (webapp/trash.py)

The app never runs with veraPDF off: VERAPDF=off is refused from any source.
"""
import os, sys, json, hashlib
from lib import costs

HERE = os.path.dirname(os.path.abspath(__file__))           # pipeline/webapp/
PIPELINE = os.path.dirname(HERE)                             # pipeline/
ROOT = os.path.dirname(PIPELINE)                             # the repo
FOLDERS = ('runs', 'samples', 'uploads', 'jobs')
# what a child inherits from the app's own environment (RUNS_DIR is always the app's runs folder); everything else (MODEL, REPLY, FROM, KEEP, RUN_DIR,
# INTAKE, OCR, FORCE_OCR, MAX_TOKENS, VERAPDF=off, …) is dropped, and a job adds only its own whitelisted variables
BASE_ENV = ('PATH', 'HOME', 'LANG', 'TMPDIR', 'USER', 'LOGNAME', 'SHELL',
            'APPLY_TREE_CHECK', 'APPLY_TREE_STALE_LOG',   # apply.py's check mode, set only by the tests (#93 C2)
            'AI_PARALLEL')                                # #135 (parallel requests): requests at once per PDF, as the app was started
JOB_ENV = ('REVIEW', 'AUTO', 'ESTIMATE', 'OCR_LANG', 'RUN_DIR', 'INTAKE_REUSE', 'REPLY', 'MAX_USD', 'INTAKE', 'OUT',
           'JOBS', 'BATCH_MAX_USD', 'BOOK_MAX_USD', 'RETRY', 'MODEL', 'FROM',    # #45: batches, the caps, the estimate's model
           'SUMMARY_ONLY', 'ASK_LANG',                                         # round 4: the batch summary rebuild (D3, D8), the language question (D4)
           'FIGURE_RETRY_MAX_USD', 'FIGURE_RETRY_BOOK_MAX_USD',                # #65: the person's real limits, for a figure request's doubled retry only
           'PAGE_READS', 'PAGE_READS_MAX_USD',                                 # #49: page readings, set by Spend from the estimate shown
           'LANG_TAGS', 'LANGUAGE_MAX_USD', 'LANGUAGE_MODEL',                  # #118: the language step, the same way
           'LANG_HELD_SHOWN',                                                  # review 33 F1: word forms the estimate shown held back
           'SHOWN_CEILING_USD', 'SHOWN_EXPECTED_USD',                           # round 20 of #176: the cost figures agreed to at the click
           'REOCR',                                                            # #121: read the existing OCR text again (keeps the page images)
           'KEEP_CJK_PAGES',                                                   # review 06 H1: pages kept at intake's CJK stop
           'AI_RETRY')                                                         # #151: "Ask the AI Again" (spend.py authorize_retry only)
# MODEL only as an anthropic/ id (the one the estimate used: 03 §5); FROM only in test mode (test_batch_from, --config);
# never FORCE_OCR (Q7: no "OCR Every Page Instead" in the app)

def entry(folder, name):
    """The path of folder's entry called `name`, taken from the folder's own listing, or None. A name from a request is
    never joined onto a path: it only picks one of the names that are already on disk."""
    try:
        with os.scandir(folder) as it:
            for e in it:
                if e.name == name: return e.path
    except OSError: pass
    return None

class Bad(Exception):
    """The settings cannot be used: the app does not start."""

def _read(path, required=False):
    if not os.path.exists(path):
        if required: raise Bad(f'no settings file: {path}')
        return {}
    try: d = json.load(open(path, encoding='utf-8'))
    except ValueError as e: raise Bad(f'{path} is not valid JSON: {e}')
    if not isinstance(d, dict): raise Bad(f'{path} is not a JSON object')
    return d

def _merge(a, b):
    out = dict(a)
    for k, v in b.items(): out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out

def load(config=None, base=HERE, environ=None):
    """The merged settings, checked, with absolute folders. Raises Bad with the reason."""
    environ = os.environ if environ is None else environ
    files = [os.path.join(base, 'settings.json'), os.path.join(base, 'settings.local.json')]
    if config and os.path.realpath(config) in {os.path.realpath(f) for f in files}:
        raise Bad(f'--config {config} is one of the settings files the app always reads: give a file of your own')
    layers = [('webapp/settings.json', _read(files[0], required=True), False), ('webapp/settings.local.json', _read(files[1]), False)]
    if config: layers.append((config, _read(os.path.abspath(config), required=True), True))
    s = {}
    for name, d, given in layers:
        for k in ('test_reply_dir', 'test_batch_from', 'trash_dir'):
            if k in d and not given: raise Bad(f'{k} is set in {name}: it may only come from --config')
        if str((d.get('tools') or {}).get('VERAPDF', '')).strip().lower() == 'off': raise Bad(f'{name} sets VERAPDF=off: the app always runs veraPDF')
        s = _merge(s, d)
    if 'VERAPDF' in environ:
        if environ['VERAPDF'].strip().lower() == 'off': raise Bad('VERAPDF=off is exported: the app always runs veraPDF (unset it, or export the launcher path)')
        s.setdefault('tools', {})['VERAPDF'] = environ['VERAPDF']
    if s.get('host') != '127.0.0.1':                         # the pages check Host against 127.0.0.1 / localhost
        raise Bad(f'host {s.get("host")!r}: the app has no logins yet, so it listens on 127.0.0.1 only')
    for k in ('port', 'max_jobs'):
        if not isinstance(s.get(k), int) or isinstance(s.get(k), bool) or s[k] < 1: raise Bad(f'{k} must be a whole number above 0: {s.get(k)!r}')
    for k, dflt in (('batch_jobs', 10), ('upload_max_mb', 1024), ('max_books_per_batch', 50)):
        s.setdefault(k, dflt)
        if not isinstance(s[k], int) or isinstance(s[k], bool) or s[k] < 1: raise Bad(f'{k} must be a whole number above 0: {s[k]!r}')
    check_limits(s.setdefault('limits', {}))
    for k in FOLDERS:
        if not isinstance(s.get(k), str) or not s[k]: raise Bad(f'{k} must name a folder')
        s[k] = os.path.normpath(os.path.join(PIPELINE, os.path.expanduser(s[k])))
    if not os.path.isdir(s['runs']): raise Bad(f'the runs folder does not exist: {s["runs"]}')
    if not os.path.isdir(s['samples']): raise Bad(f'the samples folder does not exist: {s["samples"]}')
    t = s.setdefault('tools', {})
    t['VERAPDF'] = os.path.expanduser(str(t.get('VERAPDF') or ''))
    t['path_prepend'] = [os.path.expanduser(p) for p in t.get('path_prepend') or []]
    if s.get('trash_dir'): s['trash_dir'] = os.path.normpath(os.path.join(PIPELINE, os.path.expanduser(s['trash_dir'])))
    if s.get('test_reply_dir'): s['test_reply_dir'] = os.path.normpath(os.path.join(PIPELINE, os.path.expanduser(s['test_reply_dir'])))   # as the folders
    s['sha'] = fingerprint(s)
    return s

CODE = ('app.py', 'webapp', 'review', 'lib/titles.py', 'lib/glance.py')   # what the running app is made of (its pages included)

def check_limits(lim):
    """The `limits` setting: the keys of lib/costs.py's DEFAULT_LIMITS, each above 0 and at most its LIMIT_CEILINGS (ten
    times the default: a typo's extra zero is caught, every figure the collection's survey produced fits; review 26, M3)."""
    if not isinstance(lim, dict): raise Bad('limits must be an object: ' + json.dumps({k: int(v) for k, v in costs.DEFAULT_LIMITS.items()}))
    for k, v in lim.items():
        if k not in costs.LIMIT_CEILINGS: raise Bad(f'limits: unknown key {k!r} (known: {", ".join(costs.LIMIT_CEILINGS)})')
        top = costs.LIMIT_CEILINGS[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 < v <= top: raise Bad(f'limits.{k} must be a number of dollars above 0 and at most {top:g}: {v!r}')

def code_fingerprint():
    """The app's code on disk now: sha256 over app.py, every .py/.js/.css/.html file in webapp/ and review/, and the lib/
    modules they import for what the pages show (titles.py, glance.py). A running
    app keeps the one it started with, so a second start can tell that the code changed under it."""
    h = hashlib.sha256()
    for c in CODE:
        p = os.path.join(PIPELINE, c)
        files = [p] if os.path.isfile(p) else sorted(os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs
                                                     if f.endswith(('.py', '.js', '.css', '.html')) and '__pycache__' not in d)
        for f in files:
            h.update(os.path.relpath(f, PIPELINE).encode() + b'\0' + open(f, 'rb').read() + b'\0')
    return h.hexdigest()[:16]

def fingerprint(s):
    """Same folders and tools = the same app (the port is left out: --port starts a second server on purpose)."""
    return hashlib.sha256(json.dumps({k: v for k, v in s.items() if k not in ('port', 'sha')}, sort_keys=True).encode()).hexdigest()[:16]

def child_env(s, job_env=None, environ=None):
    """A child's whole environment: the base variables, PATH with the venv's bin/ and the settings' folders first,
    VERAPDF from the settings, and the job's own whitelisted variables. Nothing else from the app's environment."""
    environ = os.environ if environ is None else environ
    env = {k: environ[k] for k in BASE_ENV if k in environ}
    env.update({k: v for k, v in environ.items() if k.startswith('LC_')})
    env['PATH'] = os.pathsep.join([os.path.dirname(sys.executable)] + s['tools']['path_prepend'] + [environ.get('PATH', '/usr/bin:/bin')])
    if s['tools']['VERAPDF']: env['VERAPDF'] = s['tools']['VERAPDF']
    env['PYTHONUNBUFFERED'] = '1'                            # the log fills as the tools print
    env['RUNS_DIR'] = os.path.abspath(s['runs'])             # run_api.sh and batch_api.sh write where the app reads (a --config's own runs folder too)
    # page readings (#49): an estimate prices them (page_reads_estimate.json, in lib/costs.py's total); only a Spend that
    # showed them sends them (PAGE_READS=1 and PAGE_READS_MAX_USD from spend.py); every other job reads no pages
    env['PAGE_READS'] = '1' if 'ESTIMATE' in (job_env or {}) else 'off'
    env['LANG_TAGS'] = 'on' if 'ESTIMATE' in (job_env or {}) else 'off'      # #118: the language step, the same rule
    L = costs.limits_of(s)
    if 'ESTIMATE' in (job_env or {}):                        # #155: an estimate's dry runs judge the two optional steps by the app's limits,
        #   so a raised limit counts at the next "Get a New Estimate" (a job's own value wins); review 31 M1: the per-PDF
        #   limit too, since the language step fills to the room left in it (#159)
        env['LANGUAGE_MAX_USD'], env['PAGE_READS_MAX_USD'] = f'{L["language_usd"]:.2f}', f'{L["page_reads_usd"]:.2f}'
        env['BOOK_MAX_USD'] = f'{L["per_book_usd"]:.2f}'
    # review 31 L1: the app's limits under their own names, for the estimates run_api.sh makes at a review stop ("Ask the
    # AI Again"'s amount). A paid job's LANGUAGE_MAX_USD, PAGE_READS_MAX_USD and BOOK_MAX_USD are bounds (the amount a
    # Spend showed), never the limits; these are never a job's to set (not in JOB_ENV) and nothing spends under them
    env['APP_LANGUAGE_MAX_USD'], env['APP_PAGE_READS_MAX_USD'] = f'{L["language_usd"]:.2f}', f'{L["page_reads_usd"]:.2f}'
    env['APP_BOOK_MAX_USD'] = f'{L["per_book_usd"]:.2f}'
    for k, v in (job_env or {}).items():
        if k not in JOB_ENV: raise ValueError(f'{k} is not a variable a job may set')
        if k in ('MODEL', 'LANGUAGE_MODEL') and not str(v).startswith('anthropic/'): raise ValueError(f'{k} {v!r}: the app sends only to a Claude model whose cost it can check')
        if k == 'FROM' and not s.get('test_batch_from'): raise ValueError('FROM is for test mode only (test_batch_from, from --config)')
        env[k] = str(v)
    return env
