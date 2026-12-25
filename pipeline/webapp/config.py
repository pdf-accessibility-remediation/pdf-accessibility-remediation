"""webapp/config.py: the app's settings, from one place, and the environment its children get.

Layers, later wins:  webapp/settings.json (committed, neutral) < webapp/settings.local.json (git-ignored, this machine:
VERAPDF, the Java path) < --config FILE < an exported VERAPDF. Relative paths are relative to pipeline/.

    host, port         where the app listens. Only a loopback address is accepted until the app has logins.
    runs, samples, uploads, jobs   the folders (jobs: the queue, logs and the dispatch lock)
    max_jobs           (3) single runs at once; a batch runs alone (nothing else counted starts while it runs: D1)
    batch_jobs         books of a batch in progress at once (batch_api.sh's JOBS, 10)
    batch_estimate_jobs   a batch's free estimates at once (#87; when not set, batch_jobs, as before the two were split)
    max_books_per_batch   the most books New Batch accepts (the app only: batch_api.sh in a terminal has no cap)
    upload_max_mb      "Add a Book": the largest PDF accepted, in MB (default 1024)
    reviewer_default   the name the review page's Reviewer box starts with when its draft has none (#87; default empty)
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

The Settings page (#87, webapp/prefs.py) changes the EDITABLE keys while the app runs. What it saves is a last layer,
<jobs>/settings-chosen.json, read for those keys only and only within RANGES (the files' own values are checked as
before, more loosely); s['shipped'] keeps what the files give, for "Reset to defaults". The EDITABLE keys are not part of
the fingerprint, so a changed limit is still "the same app" for a second start.
"""
import os, sys, json, math, hashlib
from lib import costs

HERE = os.path.dirname(os.path.abspath(__file__))           # pipeline/webapp/
PIPELINE = os.path.dirname(HERE)                             # pipeline/
ROOT = os.path.dirname(PIPELINE)                             # the repo
FOLDERS = ('runs', 'samples', 'uploads', 'jobs')
# what a child inherits from the app's own environment (RUNS_DIR is always the app's runs folder); everything else (MODEL, REPLY, FROM, KEEP, RUN_DIR,
# INTAKE, OCR, FORCE_OCR, MAX_TOKENS, VERAPDF=off, …) is dropped, and a job adds only its own whitelisted variables
BASE_ENV = ('PATH', 'HOME', 'LANG', 'TMPDIR', 'USER', 'LOGNAME', 'SHELL',
            'APPLY_TREE_CHECK', 'APPLY_TREE_STALE_LOG',   # apply.py's check mode, set only by the tests (#93 C2)
            'AI_PARALLEL',                                # #135 (parallel requests): requests at once per PDF, as the app was started
            'LANGUAGE_PARALLEL')                          # #220: the language step's own (BOOKS_AT_ONCE, TESSERACT_JOBS: set at a job's start)
JOB_ENV = ('REVIEW', 'AUTO', 'ESTIMATE', 'OCR_LANG', 'RUN_DIR', 'INTAKE_REUSE', 'REPLY', 'MAX_USD', 'INTAKE', 'OUT',
           'JOBS', 'BATCH_MAX_USD', 'BOOK_MAX_USD', 'RETRY', 'MODEL', 'FROM',    # #45: batches, the caps, the estimate's model
           'SUMMARY_ONLY', 'ASK_LANG',                                         # round 4: the batch summary rebuild (D3, D8), the language question (D4)
           'FIGURE_RETRY_MAX_USD', 'FIGURE_RETRY_BOOK_MAX_USD',                # #65: the person's real limits, for a figure request's doubled retry only
           'PAGE_READS', 'PAGE_READS_MAX_USD',                                 # #49: page readings, set by Spend from the estimate shown
           'PAGE_READS_CJK_MODEL',                                             # #227: CJK pages' own model, set by "Ask the AI again" the same way
           'LANG_TAGS', 'LANGUAGE_MAX_USD', 'LANGUAGE_MODEL',                  # #118: the language step, the same way
           'DICT_SCOPE', 'DICT_LANG', 'DICT_BRACKETS_AI',                      # #162: dictionary language rule settings from Estimate card / Spend
           'LANG_HELD_SHOWN',                                                  # review 33 F1: word forms the estimate shown held back
           'SHOWN_CEILING_USD', 'SHOWN_EXPECTED_USD',                           # round 20 of #176: the cost figures agreed to at the click
           'REOCR',                                                            # #121: read the existing OCR text again (keeps the page images)
           'REOCR_PAGES',                                                      # #227: the same, only on the pages a person chose
           'KEEP_CJK_PAGES',                                                   # review 06 H1: pages kept at intake's CJK stop
           'AI_RETRY',                                                         # #151: "Ask the AI again" (spend.py authorize_retry only)
           'OCR_LANG_MAX_USD')                                                 # #211: "Suggest language with AI", the bound Spend shows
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
    s.setdefault('batch_estimate_jobs', s.get('batch_jobs', 10))   # #87: split from batch_jobs, which set both before
    for k, dflt in (('batch_jobs', 10), ('upload_max_mb', 1024), ('max_books_per_batch', 50)):
        s.setdefault(k, dflt)
    for k in ('batch_jobs', 'batch_estimate_jobs', 'upload_max_mb', 'max_books_per_batch'):
        if not isinstance(s[k], int) or isinstance(s[k], bool) or s[k] < 1: raise Bad(f'{k} must be a whole number above 0: {s[k]!r}')
    if not isinstance(s.setdefault('reviewer_default', ''), str) or len(s['reviewer_default']) > NAME_MAX:
        raise Bad(f'reviewer_default must be a name of at most {NAME_MAX} characters: {s["reviewer_default"]!r}')
    check_limits(s.setdefault('limits', {}))
    for k in FOLDERS:
        if not isinstance(s.get(k), str) or not s[k]: raise Bad(f'{k} must name a folder')
        s[k] = os.path.normpath(os.path.join(PIPELINE, os.path.expanduser(s[k])))
    s['shipped'] = {k: get(s, k) for k in EDITABLE}         # what "Reset to defaults" puts back: the files' values
    chosen(s)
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
    """Same folders and tools = the same app (the port is left out: --port starts a second server on purpose; so are the
    Settings page's keys, which change while the app runs, #87)."""
    skip = {'port', 'sha', 'shipped', 'chosen_problem'} | {k.split('.')[0] for k in EDITABLE}
    return hashlib.sha256(json.dumps({k: v for k, v in s.items() if k not in skip}, sort_keys=True).encode()).hexdigest()[:16]

# ------------------------------------------------------------------ the Settings page's keys (#87)
# In the page's order. A dollar limit is 'limits.<key>' (lib/costs.py DEFAULT_LIMITS); its range is above 0 and at most
# LIMIT_CEILINGS. The counts' and sizes' ranges are the page's only (a settings file may go outside them, as before).
EDITABLE = tuple(f'limits.{k}' for k in costs.DEFAULT_LIMITS) + ('max_jobs', 'batch_estimate_jobs', 'batch_jobs',
                                                                'max_books_per_batch', 'upload_max_mb', 'reviewer_default')
RANGES = {'max_jobs': (1, 8), 'batch_estimate_jobs': (1, 16), 'batch_jobs': (1, 16), 'max_books_per_batch': (2, 200), 'upload_max_mb': (1, 4096)}
NAME_MAX = 80
CHOSEN = 'settings-chosen.json'                              # in the jobs folder: what the Settings page saved
THEME = 'settings-theme.json'                                # beside it: "Dark mode" on or off (none: as the computer is set)

def get(s, key):
    """A Settings page key's value in the settings `s` (a dollar limit as limits_of gives it, the default when unset)."""
    if key.startswith('limits.'): return costs.limits_of(s)[key[7:]]
    return s.get(key)

def put(s, key, v):
    """Set one key in `s`, in place, replacing each value whole (the dispatcher thread reads `s` while the server runs):
    `limits` gets a new dict."""
    if key.startswith('limits.'): s['limits'] = {**(s.get('limits') or {}), key[7:]: v}
    else: s[key] = v

def check_value(key, v):
    """(the value to keep, None) or (None, the reason in the page's words) for one Settings page key."""
    if key not in EDITABLE: return None, 'This is not a setting the page can change.'
    if key.startswith('limits.'):
        top = costs.LIMIT_CEILINGS[key[7:]]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or not 0 < round(v, 2) <= top:
            return None, f'Enter an amount above $0 and at most ${top:,.0f}.'
        return round(float(v), 2), None
    if key == 'reviewer_default':
        if not isinstance(v, str): return None, 'Enter a name, or leave the box empty.'
        v = ' '.join(v.split())
        if len(v) > NAME_MAX: return None, f'Enter a name of at most {NAME_MAX} characters.'
        return v, None
    lo, hi = RANGES[key]
    if isinstance(v, float) and v.is_integer(): v = int(v)
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi: return None, f'Enter a whole number from {lo:,} to {hi:,}.'
    return v, None

def chosen_path(s): return os.path.join(s['jobs'], CHOSEN)

def theme_path(s):
    """The light or dark look chosen on the Settings page (review/theme.py). Its own file: a key an older version of the
    app doesn't know in settings-chosen.json would make that version drop every saved setting, spending limits included."""
    return os.path.join(s['jobs'], THEME)

def read_chosen(s):
    """The Settings page's saved values: ({key: value}, None), or ({}, why) when the file can't be used (then none of it is)."""
    p = chosen_path(s)
    if not os.path.exists(p): return {}, None
    try: d = json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError): return {}, 'The settings saved on this page could not be read, so the settings files\' values are in use.'
    if not isinstance(d, dict): return {}, 'The settings saved on this page could not be read, so the settings files\' values are in use.'
    out = {}
    for k, v in d.items():
        keep, why = check_value(k, v)
        if why: return {}, 'A setting saved on this page is outside its range, so the settings files\' values are in use.'
        out[k] = keep
    return out, None

def chosen(s):
    """Lay the Settings page's saved values over `s` (in place). A file that can't be used is noted in s['chosen_problem']
    (the page says so) and the app still starts."""
    d, why = read_chosen(s)
    s['chosen_problem'] = why
    for k, v in d.items(): put(s, k, v)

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
    env['APP_THEME_FILE'] = os.path.abspath(theme_path(s))   # the review page's own server shows the app's light or dark look (review/theme.py)
    # page readings (#49): an estimate prices them (page_reads_estimate.json, in lib/costs.py's total); only a Spend that
    # showed them sends them (PAGE_READS=1 and PAGE_READS_MAX_USD from spend.py); every other job reads no pages
    env['PAGE_READS'] = '1' if 'ESTIMATE' in (job_env or {}) else 'off'
    env['LANG_TAGS'] = 'on' if 'ESTIMATE' in (job_env or {}) else 'off'      # #118: the language step, the same rule
    L = costs.limits_of(s)
    if 'ESTIMATE' in (job_env or {}):                        # #155: an estimate's dry runs judge the two optional steps by the app's limits,
        #   so a raised limit counts at the next "Get a new estimate" (a job's own value wins); review 31 M1: the per-PDF
        #   limit too, since the language step fills to the room left in it (#159)
        env['LANGUAGE_MAX_USD'], env['PAGE_READS_MAX_USD'] = f'{L["language_usd"]:.2f}', f'{L["page_reads_usd"]:.2f}'
        env['BOOK_MAX_USD'] = f'{L["per_book_usd"]:.2f}'
    # review 31 L1: the app's limits under their own names, for the estimates run_api.sh makes at a review stop ("Ask the
    # AI again"'s amount). A paid job's LANGUAGE_MAX_USD, PAGE_READS_MAX_USD and BOOK_MAX_USD are bounds (the amount a
    # Spend showed), never the limits; these are never a job's to set (not in JOB_ENV) and nothing spends under them
    env['APP_LANGUAGE_MAX_USD'], env['APP_PAGE_READS_MAX_USD'] = f'{L["language_usd"]:.2f}', f'{L["page_reads_usd"]:.2f}'
    env['APP_BOOK_MAX_USD'] = f'{L["per_book_usd"]:.2f}'
    for k, v in (job_env or {}).items():
        if k not in JOB_ENV: raise ValueError(f'{k} is not a variable a job may set')
        if k in ('MODEL', 'LANGUAGE_MODEL', 'PAGE_READS_CJK_MODEL') and not str(v).startswith('anthropic/'): raise ValueError(f'{k} {v!r}: the app sends only to a Claude model whose cost it can check')
        if k == 'FROM' and not s.get('test_batch_from'): raise ValueError('FROM is for test mode only (test_batch_from, from --config)')
        env[k] = str(v)
    return env
