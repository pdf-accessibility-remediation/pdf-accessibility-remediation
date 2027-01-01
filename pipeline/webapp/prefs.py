"""webapp/prefs.py: the Settings page (#87): the app's spending limits, how many runs go at once, the batch and upload
sizes and a default reviewer name, seen and changed while the app runs, each change logged.

    page(s)                   the page's HTML (GET /settings; webapp/settings.js saves each field as it changes)
    change(s, key, value)     (value kept, None) or (None, the reason, for under the field): POST /api/settings {key, value}
    reset(s)                  "Reset to defaults": the settings files' values back, [log entry …]: POST /api/settings/reset
    set_theme(s, theme)       "Dark mode", the switch at the right of the page's title: POST /api/settings/theme
    machine()                 {'cores': n or None, 'memory_gb': n or None}: this computer, for the "at once" hint

What a change does: the value is checked (webapp/config.py check_value: the one rule, with its range), written to
<jobs>/settings-chosen.json, added to <jobs>/settings-log.json ({setting, old, new, date}), then set in the app's own
settings `s`, which every page and the dispatcher read when they next need it. Nothing restarts. A job made before the
change keeps the limits it was made with: they are in its own environment (config.child_env) and its Spend.

The light or dark look is not one of those settings: it changes how pages look and nothing a run does, so it has its own
small file (config.theme_path; review/theme.py reads it) and no line in the log, where each switch would push a changed
spending limit further down. "Reset to defaults" leaves it as it is (Patrick, 2026-12-22).

The OpenRouter key is never read here: the credit shown is the last "Check Again" (webapp/spend.py credit_saved), and
"Check Again" is the existing POST /api/credit, which answers with dollars and a reason only.
"""

import os, json, fcntl, datetime, contextlib
from lib import costs, dates as D
from lib.titles import title_case as TC
from review import theme as TH
from . import config, home as HM, spend as SP

E = HM.E
LOG = 'settings-log.json'
SHOWN = 20  # the log entries the page lists, newest first

# key: (label, explanation). Labels are Title Case (lib/titles.py), explanations sentence case. A limit's label is the name
# the refusals give it (lib/costs.py OVER_LIMIT: "the limit for language suggestions"), so a person told to raise it finds it.
WORDS = {
    'limits.per_call_usd': ('Per AI Request', 'The most a single request to the AI may cost.'),
    'limits.language_usd': (
        'Language Suggestions',
        "The most the AI's language suggestions (the language step) may cost for one PDF.",
    ),
    'limits.page_reads_usd': (
        'AI Reading of Scanned Pages',
        "The most the AI's reading of scanned pages may cost for one PDF.",
    ),
    'limits.per_book_usd': ('Per PDF', 'The most one PDF may cost, every step together.'),
    'limits.per_batch_usd': ('Per Batch', 'The most a batch may cost, including what it has already spent.'),
    'max_jobs': ('Single Runs', 'How many single runs go at once. A batch always runs on its own.'),
    'batch_estimate_jobs': (
        "A Batch's Estimates",
        'How many PDFs of a batch are estimated at once. The estimate is free.',
    ),
    'batch_jobs': (
        "A Batch's AI Step",
        'How many PDFs of a started batch are worked on at once. This is the paid step.',
    ),
    'max_books_per_batch': ('Most PDFs in a Batch', 'A batch with more PDFs than this is refused when it is made.'),
    'upload_max_mb': (
        'Largest PDF to Upload (MB)',
        'A larger PDF is refused when it is added, on the home page or as an edited PDF.',
    ),
    'reviewer_default': (
        'Default Reviewer Name',
        "The name the review page's Reviewer box starts with. The reviewer can change it there. Leave it empty for none.",
    ),
}
GROUPS = (
    ('Spending Limits (US Dollars)', [k for k in config.EDITABLE if k.startswith('limits.')]),
    ('Runs at the Same Time', ['max_jobs', 'batch_estimate_jobs', 'batch_jobs']),
    ('Batch Size', ['max_books_per_batch']),
    ('Upload Size', ['upload_max_mb']),
    ('Reviewer Name', ['reviewer_default']),
)
COUNTS = ('max_jobs', 'batch_estimate_jobs', 'batch_jobs')  # the ones the computer's size bears on
CEILING_LINE = (
    "These limits are checked by the app. The firm ceiling is the credit limit set on the app's OpenRouter key, "
    "which the key's owner sets on OpenRouter."
)
assert set(WORDS) == set(config.EDITABLE)


def machine():
    cores = os.cpu_count()
    try:
        mem = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')
    except (ValueError, OSError, AttributeError):
        mem = None
    return {'cores': cores or None, 'memory_gb': round(mem / 1024**3) if mem else None}


def machine_line(m):
    parts = [
        f'{m["cores"]} cores' if m['cores'] else None,
        f'{m["memory_gb"]} GB of memory' if m['memory_gb'] else None,
    ]
    have = [p for p in parts if p]
    if not have:
        return "This computer's cores and memory couldn't be read."
    line = 'This computer has ' + ' and '.join(have) + '.'
    if not m['cores']:
        line += " Its number of cores couldn't be read."
    elif not m['memory_gb']:
        line += " Its memory couldn't be read."
    return line


def too_many(m):
    """The hint shown under a count above the number of cores (advice only: the value is kept)."""
    return f'More than {m["cores"]} at once may slow this computer down while scans are read.' if m['cores'] else ''


def show(key, v):
    """A value as the page writes it ("not recorded" for one of the wrong kind, from a log edited by hand)."""
    if key == 'reviewer_default':
        return (v if v else 'no name') if isinstance(v, str) else 'not recorded'
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return 'not recorded'
    return f'${v:,.2f}' if key.startswith('limits.') else f'{v:,}'


def range_words(key):
    if key.startswith('limits.'):
        return f'Above $0, at most ${costs.LIMIT_CEILINGS[key[7:]]:,.0f}.'
    if key == 'reviewer_default':
        return f'At most {config.NAME_MAX} characters.'
    lo, hi = config.RANGES[key]
    return f'From {lo:,} to {hi:,}.'


# ------------------------------------------------------------------ the file, the log, under one lock
@contextlib.contextmanager
def _lock(s):
    os.makedirs(s['jobs'], exist_ok=True)
    with open(os.path.join(s['jobs'], 'settings.lock'), 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _write(p, d):
    tmp = p + f'.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)


def log_path(s):
    return os.path.join(s['jobs'], LOG)


def read_log(s):
    try:
        d = json.load(open(log_path(s), encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return []
    return [e for e in d if isinstance(e, dict)] if isinstance(d, list) else []


def _log(s, entries):
    _write(log_path(s), read_log(s) + entries)


def _now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def change(s, key, value):
    v, why = config.check_value(key, value)
    if why:
        return None, why
    with _lock(s):
        d, _ = config.read_chosen(s)  # a file that can't be used is started again from the valid values
        old = config.get(s, key)
        if v == old and not s.get('chosen_problem'):
            return v, None  # nothing changed: nothing logged
        if v == s['shipped'][key]:
            d.pop(key, None)  # back to the files' value: it follows the files again
        else:
            d[key] = v
        _write(config.chosen_path(s), d)
        if v != old:
            _log(s, [{'setting': key, 'old': old, 'new': v, 'date': _now()}])
        config.put(s, key, v)
        s['chosen_problem'] = None
    return v, None


def reset(s):
    with _lock(s):
        done = [
            {'setting': k, 'old': config.get(s, k), 'new': s['shipped'][k], 'date': _now(), 'reset': True}
            for k in config.EDITABLE
            if config.get(s, k) != s['shipped'][k]
        ]
        with contextlib.suppress(FileNotFoundError):
            os.remove(config.chosen_path(s))
        if done:
            _log(s, done)
        for e in done:
            config.put(s, e['setting'], e['new'])
        s['chosen_problem'] = None
    return done


def set_theme(s, theme):
    """The look for every page: 'light', 'dark', or None (as the computer is set). (kept, None) or (None, the reason)."""
    if theme is not None and not (isinstance(theme, str) and theme in TH.THEMES):
        return None, 'Dark mode can only be on or off.'
    with _lock(s):
        if theme is not None:
            _write(config.theme_path(s), {'theme': theme})
        else:
            with contextlib.suppress(FileNotFoundError):
                os.remove(config.theme_path(s))
    return theme, None


def values(s):
    """What the page's script needs after a change: each key's value and its default."""
    return {
        k: {
            'value': config.get(s, k),
            'default': s['shipped'][k],
            'shown': show(k, config.get(s, k)),
            'default_shown': show(k, s['shipped'][k]),
        }
        for k in config.EDITABLE
    }


# ------------------------------------------------------------------ the page
def _field(s, key, m):
    label, help_ = WORDS[key]
    v = config.get(s, key)
    dflt = s['shipped'][key]
    fid = 'st-' + key.replace('.', '-')
    kind = 'usd' if key.startswith('limits.') else 'name' if key == 'reviewer_default' else 'count'
    if kind == 'usd':
        top = costs.LIMIT_CEILINGS[key[7:]]
        inp = (
            f'<span class="st-unit" aria-hidden="true">$</span><input type="number" id="{fid}" name="{E(key)}" value="{v:.2f}" '
            f'min="0.01" max="{top:g}" step="0.01" inputmode="decimal"'
        )
    elif kind == 'count':
        lo, hi = config.RANGES[key]
        inp = f'<input type="number" id="{fid}" name="{E(key)}" value="{v}" min="{lo}" max="{hi}" step="1" inputmode="numeric"'
    else:
        inp = f'<input type="text" id="{fid}" name="{E(key)}" value="{E(v)}" maxlength="{config.NAME_MAX}" autocomplete="name"'
    hint = too_many(m) if key in COUNTS else ''
    over = bool(hint and isinstance(v, int) and v > m['cores'])
    desc = f'{fid}-help {fid}-range' + (f' {fid}-hint' if hint else '') + f' {fid}-err'
    return (
        f'<div class="st-field" data-key="{E(key)}"><label for="{fid}">{E(TC(label))}</label>'
        f'<p class="pp-note" id="{fid}-help">{E(help_)}</p>'
        f'<div class="st-in">{inp} aria-describedby="{desc}"> <span class="st-saved" id="{fid}-ok" aria-hidden="true"></span></div>'
        f'<p class="pp-note" id="{fid}-range">{E(range_words(key))} Default: <span class="st-dflt">{E(show(key, dflt))}</span>.</p>'
        + (f'<p class="st-hint" id="{fid}-hint"{"" if over else " hidden"}>{E(hint)}</p>' if hint else '')
        + f'<p class="pp-warn-t st-err" id="{fid}-err" hidden></p></div>'
    )


def _credit(s):
    c = SP.credit_saved(s)
    if c.get('usd') is not None:
        note = costs.credit_note(SP.credit_read(s)).get('credit_note')
        line = f'Credit: {"Up to " if note else ""}${c["usd"]:,.2f}{f" ({note})" if note else ""}, checked {D.when(c.get("at"))}.'
    elif c:
        line = SP.credit_words(s)
    else:
        line = "The credit hasn't been checked recently."
    return (
        '<section class="pp hm-card st-sec" aria-labelledby="st-credit-h"><h2 id="st-credit-h">AI Credit</h2>'
        '<p class="pp-note">The credit left on the app\'s OpenRouter key. Checking it is free and sends nothing from any PDF.</p>'
        f'<p id="st-credit">{E(line)}</p><div class="pp-row"><button type="button" id="st-credit-b">Check credit again</button></div></section>'
    )


def _log_table(s):
    """The latest SHOWN changes, newest first. An entry the page can't read (an unknown setting or a missing value, from a
    log edited by hand) is left out rather than shown as a raw key or "None"."""
    es = [e for e in reversed(read_log(s)) if e.get('setting') in WORDS and 'old' in e and 'new' in e][:SHOWN]
    if not es:
        return '<p class="pp-note" id="st-log-none">No setting has been changed on this page yet.</p>'
    rows = ''.join(
        f'<tr><td>{E(D.when(e.get("date")))}</td><td>{E(TC(WORDS[e["setting"]][0]))}</td>'
        f'<td>{E(show(e["setting"], e["old"]))}</td><td>{E(show(e["setting"], e["new"]))}'
        f'{" (Reset to defaults)" if e.get("reset") else ""}</td></tr>'
        for e in es
    )
    return (
        '<div class="pp-tw" tabindex="0" role="region" aria-label="Changes Made Here Table"><table class="st-log"><thead><tr><th scope="col">Date</th><th scope="col">Setting</th><th scope="col">From</th>'
        f'<th scope="col">To</th></tr></thead><tbody>{rows}</tbody></table></div>'
    )  # #203: scrolls in its own box when narrow


def page(s):
    m = machine()
    B = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Settings</title><link rel="stylesheet" href="/app/palette.css"><link rel="stylesheet" href="/app/panel.css">'
        '<script src="/app/settings.js"></script></head>'
        '<body class="pp-page st-page"><a class="skip" href="#main">Skip to the content</a>',
        HM.page_top('Settings', end=HM.theme_btn(TH.read(config.theme_path(s))))
        + '<main id="main" tabindex="-1"><p class="pp pp-warn-t" id="st-theme-err" hidden></p>',
    ]
    if s.get('test_reply_dir'):
        B.append('<p class="pp pp-bar">Test: saved replies, no AI request.</p>')
    B.append(
        '<div class="pp st-intro"><p>A change is saved as soon as you leave its box, and counts from the next run, '
        'estimate or batch. Anything already running keeps the settings it started with. Every change to a box is recorded at the '
        'bottom of this page.</p></div>'
    )
    if s.get('chosen_problem'):
        B.append(f'<p class="pp pp-warn-t" id="st-problem">{E(s["chosen_problem"])}</p>')
    for title, keys in GROUPS:
        gid = 'st-g-' + keys[0].replace('.', '-')
        B.append(f'<section class="pp hm-card st-sec" aria-labelledby="{gid}"><h2 id="{gid}">{E(TC(title))}</h2>')
        if title.startswith('Spending'):
            B.append(f'<p class="st-ceiling">{E(CEILING_LINE)}</p>')
        if title == 'Runs at the Same Time':
            B.append(f'<p class="pp-note" id="st-machine">{E(machine_line(m))}</p>')
        B.extend(_field(s, k, m) for k in keys)
        B.append('</section>')
    B.append(_credit(s))
    B.append(
        '<section class="pp hm-card st-sec" aria-labelledby="st-reset-h"><h2 id="st-reset-h">Default Settings</h2>'
        '<p class="pp-note">Puts back every value above as the app was set up. The change is recorded.</p>'
        '<div class="pp-row"><button type="button" id="st-reset">Reset to defaults</button> <span id="st-reset-msg"></span></div></section>'
    )
    B.append(
        '<section class="pp hm-card st-sec" aria-labelledby="st-log-h"><h2 id="st-log-h">Changes Made Here</h2>'
        f'<p class="pp-note">The latest {SHOWN} changes, newest first.</p><div id="st-log">{_log_table(s)}</div></section>'
    )
    B.append(
        '<dialog class="pp-dlg" id="st-confirm" aria-labelledby="st-confirm-h"><h2 id="st-confirm-h">Reset Every Setting to Its Default?</h2>'
        '<p>Every setting on this page goes back to the value the app was set up with. Runs already going are not changed.</p>'
        '<div class="pp-row"><button type="button" class="pp-primary" id="st-confirm-yes">Reset to defaults</button> '
        '<button type="button" id="st-confirm-no">Cancel</button></div></dialog>'
    )
    B.append(HM.first_answer('st-data', {'cores': m['cores'], 'counts': list(COUNTS)}))
    B.append(
        '</main><div id="st-live" class="pp-sr" role="status" aria-live="polite" aria-atomic="true"></div>'
        + HM.call('settings')
    )
    return ''.join(B) + '</body></html>'


def log_html(s):
    return _log_table(s)
