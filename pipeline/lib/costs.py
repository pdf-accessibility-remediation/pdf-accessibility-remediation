"""lib/costs.py: what a paid AI step may cost before it runs, and what it cost after: one place for the pages (the home
page, the run page, the batch page) and, later, for run_api.sh and batch_api.sh. No web code, no network, no writing.

    estimate(R, kind='workorder', limits=None)  → the estimate of the step `kind` in run folder R (schema cost-estimate/1)
    actual(R, rec=)                             → what the run's AI calls cost: {usd, earlier_usd, calls, per_page_usd, original_call}
    batch(Rs, limit, folder=B)                  → the books of a batch added up; `folder` makes the money already spent the whole batch's
    batch_spent(B)                              → every book folder of a batch plus its PDFs moved to the Trash: the one definition of "spent"
    unreadable(R), batch_unreadable(B)          → whether a part of what a PDF or a batch has cost can't be read (lib/costread.py). The amounts above
                                                  are then only the part that can, with 'unreadable': True, and nothing more may be sent
    bound(x, limit)                             → a dollar cap for the step: the worst case rounded up to the cent, never above
                                                  the limit (02 M2)
    allowance(kind, forms, rows)                → a request's normal max tokens (decide.py; every kind has one line here)
    cost_words(a), after_line(R)                → "AI Cost: …" after a run, one wording for the pages and the terminal
    estimate(R, 'handedit_check')               → the AI's check of a hand edit (#100): handedit_check.py's estimate file, in the same shape
    estimate(R, 'ocr_lang')                     → "Suggest language with AI" (#211): suggest_ocr_lang.py's estimate file, in the same shape

The estimate reads the run.json decide.py --dry-run wrote. Two shapes are read: main's (one request: worst_case_total_usd)
and #63's (alt text past 100 images: estimate.passes, book_cap_usd, spent_before_usd, input_margin). `kind` names the paid
step; each kind has a reader for its part of the run folder and says what its fingerprint covers, so a later paid step
adds a reader, not a new page.

Page readings (#49: scanned, mostly Hawaiian pages read whole by read_pages.py) run in the same Spend as the work order,
so the 'workorder' estimate includes them when the estimate job wrote page_reads_estimate.json: their worst case is added
to the book's (ceiling_usd, the per-book and credit checks) and to the fingerprint, and Spend binds them with their own
cap (bounds.PAGE_READS_MAX_USD). MAX_USD and BOOK_MAX_USD stay the work order's own (decide.py's caps).

`expected` (#65, costs in dollars and an expected cost) is what decide.py stored at the estimate (lib/costhistory.py, the figure
people read first). It stays out of the fingerprint, like the credit, and a page never reads the history itself: {usd, low, high,
basis}, or {none: reason} ("Not Available Yet"); an estimate made before it has no such key and no "Expected Cost" line.
"""

import os, json, math, hashlib
from collections.abc import Callable
from typing import Any
from lib import costhistory, costread
from lib.costread import MOST_COST, UNREADABLE, amount, is_cost, unreadable  # noqa: F401  (the app reads them here)

SCHEMA = 'cost-estimate/1'
# the one place: decide.py, read_pages.py, name_languages.py, run_api.sh, batch_api.sh and the app read these (#155 (costs:
# set the default limits from the collection's estimates), Patrick's decision: set from the survey's 107 estimated books;
# before: $2 per AI request, $6 for the language step, $3 for the page readings, $8 per PDF, $10 per batch)
DEFAULT_LIMITS = {
    'per_call_usd': 2.0,  # MAX_USD: one AI request (the survey's largest: $1.05)
    'language_usd': 25.0,  # LANGUAGE_MAX_USD: the language step
    'page_reads_usd': 25.0,  # PAGE_READS_MAX_USD: the page readings (#49)
    'per_book_usd': 50.0,  # BOOK_MAX_USD: a PDF, every step together
    'per_batch_usd': 250.0,
}  # BATCH_MAX_USD: a batch, with what it has spent
# the most the app's settings accept for each (webapp/config.py): ten times each default, to catch a typo (review 26, M3)
LIMIT_CEILINGS = {k: v * 10 for k, v in DEFAULT_LIMITS.items()}
DEFAULT_LANGUAGE_USD = DEFAULT_LIMITS[
    'language_usd'
]  # an alias for older readers; DEFAULT_LIMITS['language_usd'] is the one to read
OFFLINE = 'ASSUMED'  # decide.py's price_source when OpenRouter could not be reached


def allowance(kind, forms=0, rows=0):
    """A request's normal max tokens. The cap only checks it: it is never lowered to fit (the run stops before spending).
    The work order has room for the reasoning and a reading per OCR word form (Buddhist used ~37 each), and for each row past the numbers one
    request showed before (#227, lib/digestfit.py): a decision took about 59 tokens for a heading and 55 for a list, reasoning included (155 paid answers)."""
    if kind == 'workorder':
        return max(48000, 16000 + 45 * forms) + 60 * rows
    if kind == 'figure':
        return 32000
    if kind == 'additional':
        return max(32000, 16000 + forms * rows)  # forms items of rows tokens each (lib/morepasses.py)
    if kind == 'language':  # name_languages.py (#118; raised in round 17, Patrick's decision)
        # 58 of 1,040 replies in round 15's experiment hit 300 + 100 x forms. Finished replies: a fixed overhead up to
        # 489 tokens on 1-2 forms, at most 140 a form from 7 forms; the whole-book v1 test, 84 a form at 150 forms. So:
        # 800, plus 200 a form for the first 20 forms and 130 for each additional one; every finished reply of the
        # experiment sits under 56% of it. Output is billed as used: this only raises the worst-case estimate.
        return 800 + 200 * min(forms, 20) + 130 * max(0, forms - 20)
    raise ValueError(f'unknown kind: {kind}')


def _load(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return None


def _sha(p):
    try:
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
        return h.hexdigest()
    except OSError:
        return None


def limits_of(s=None):
    """The app's `limits` setting over the defaults (the five keys of DEFAULT_LIMITS); numbers only."""
    out = dict(DEFAULT_LIMITS)
    for k, v in ((s or {}).get('limits') or {}).items():
        if k in out and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            out[k] = float(v)
    return out


def round_up(x):
    """Up to the cent, from a stored value that decide.py rounded to 4 decimals: the stored value plus 0.0001 first, so a
    true 0.62004 stored as 0.6200 gives 0.63, never 0.62 (02 M2)."""
    return math.ceil(round((x + 0.0001) * 100, 6)) / 100


def own_language_bound(est_path, cap=None):
    """review 31 L4: a batch PDF's language step bound to its own estimate shown (round_up of its worst case, never above
    the batch's cap or the default), as "$X" text for batch_api.sh. '' only for a refused estimate (the real run refuses
    on its own, and the batch's value stands); a missing, unreadable or empty estimate showed no language cost, so it
    binds "0.00" (review 33 F2): forms found later are held back, and the run-time check holds the review (F1)."""
    try:
        e = json.load(open(est_path, encoding='utf-8'))
    except (OSError, ValueError):
        return '0.00'
    if not isinstance(e, dict):
        return '0.00'
    if e.get('refused'):
        return ''
    try:
        n = int(e.get('to_send') or 0)
    except (TypeError, ValueError):
        return '0.00'
    if not n:
        return '0.00'
    lim = float(cap) if cap not in (None, '') else DEFAULT_LIMITS['language_usd']
    return f'{bound(float(e.get("worst_case_usd") or 0), lim):.2f}'


def bound(x, limit):
    """The cap passed to the paid step: round_up(x), never above the limit."""
    return min(round_up(x), limit) if limit is not None else round_up(x)


# ------------------------------------------------------------------ kinds
# The optional steps (page readings, language tags) never stop the work order (review 08, H1). Each writes its estimate
# file; one over its own cap is marked refused there by the step itself ({'refused': {'why': 'cap', …}}), and one that
# doesn't fit the PDF's limit together with the work order is marked by decide.py ({'why': 'book', …}). A refused
# estimate is never counted, and the step refuses itself with the reason recorded.
OPTIONAL = (('page_reads', 'page_reads_estimate.json', 'to_read'), ('language', 'language_estimate.json', 'to_send'))
# staff words, the panel's own (panel.js's estimate lines), no names in quotes: none of these is a name on a screen (review 12, L1)
OPTIONAL_WORDS = {
    'page_reads': ('The AI reading of scanned pages is', 'the AI reading of its scanned pages', 'it'),
    'language': ('Language tags from the AI are', 'language tags from the AI', 'them'),
}


def _optional(R, kind, book=True):
    """An optional step's estimate in R when it has something to send, else None. book=False keeps one decide.py left out
    for the PDF's limit, so the app can fit it again against its own limit; one over its own cap is never kept."""
    name, n = {k: (f, c) for k, f, c in OPTIONAL}[kind]
    e = _load(os.path.join(R, name))
    if not (isinstance(e, dict) and isinstance(e.get('worst_case_usd'), (int, float)) and e.get(n)):
        return None
    ref = e.get('refused')
    if isinstance(ref, dict) and (book or ref.get('why') != 'book'):
        return None
    return e


def page_estimate(R, book=True):
    """read_pages.py's estimate in run folder R when it has pages to read (the ones read before cost nothing) and was not
    refused, else None."""
    return _optional(R, 'page_reads', book)


def fit_optional(spent, wo_total, steps, per_book):
    """Which optional steps fit the PDF's limit together with the work order (review 08, H1): steps is [(kind, estimate or
    None)] in order (page readings first: they change the text the rest reads). The work order always counts; a step that
    doesn't fit is left out, never the work order. per_book None (no limit: not a Claude model) keeps every step.
    Returns (kept {kind: estimate}, left_out [{kind, worst_case_usd, could_usd, limit_usd, words}])."""
    kept, out, room = {}, [], None if per_book is None else per_book - spent - wo_total
    for kind, e in steps:
        if not e:
            continue
        w = float(e['worst_case_usd'])
        if room is None or w <= room + 1e-9:
            kept[kind] = e
            if room is not None:
                room -= w
            continue
        could = spent + wo_total + sum(float(x['worst_case_usd']) for x in kept.values()) + w
        out.append(
            {
                'kind': kind,
                'worst_case_usd': round(w, 4),
                'could_usd': round(could, 4),
                'limit_usd': per_book,
                'words': f'{OPTIONAL_WORDS[kind][0]} left out of this run: with {OPTIONAL_WORDS[kind][2]}, this PDF could cost up to ${up(could):.2f}, more '
                f'than the limit of ${per_book:.2f} per PDF. The PDF is processed without {OPTIONAL_WORDS[kind][1]}. '
                f'To include {OPTIONAL_WORDS[kind][2]}, raise the limit per PDF on the Settings page.',
            }
        )
    return kept, out


# each optional step's own limit: its key in DEFAULT_LIMITS, its name on the Settings page (webapp/prefs.py), its name in the terminal
STEP_LIMIT = {
    'page_reads': ('page_reads_usd', 'AI Reading of Scanned Pages', 'PAGE_READS_MAX_USD'),
    'language': ('language_usd', 'Language Suggestions', 'LANGUAGE_MAX_USD'),
}


def raise_to(x):
    """The amount to raise a limit to so that x fits: whole dollars, never under x ($36.00 → 36, $36.20 → 37)."""
    return math.ceil(x)


def _worst(R, steps=None):
    """({kind: estimate}, {kind: its worst case}) of the optional steps with something to send, refused ones too. steps: only these."""
    es = {}
    for kind, name, n in OPTIONAL:
        e = _load(os.path.join(R, name))
        if (
            (steps is None or kind in steps)
            and isinstance(e, dict)
            and isinstance(e.get('worst_case_usd'), (int, float))
            and e.get(n)
        ):
            es[kind] = e
    listed = _load(os.path.join(R, '_audit', 'page_reads.json'))
    if (
        isinstance(listed, dict)
        and not listed.get('pages')
        and ((es.get('page_reads') or {}).get('refused') or {}).get('why') == 'cap'
    ):
        es.pop('page_reads')  # run_api.sh keeps a refused estimate though no page is listed any more
    # the refusal keeps the exact worst case: the estimate's own is rounded, and could name an amount a hair too low
    return es, {k: float((e.get('refused') or {}).get('worst_usd') or e['worst_case_usd']) for k, e in es.items()}


def _whole(kind, base, worst, limits=None):
    """What the whole PDF could cost with this step: base (spent and the work order), the step and the other one, so a limit raised
    to it leaves neither out. limits (the app, where Settings has a highest limit): the other step counts only when it can be
    included itself, and when both together pass the highest limit, the amount is this step's alone (240r F1)."""
    alone, others = base + worst[kind], {k: w for k, w in worst.items() if k != kind}
    if limits:
        top = LIMIT_CEILINGS['per_book_usd']
        others = {k: w for k, w in others.items() if raise_to(w) <= LIMIT_CEILINGS[STEP_LIMIT[k][0]]}
        # the page readings are fitted first: within their own limit already, they would take the room the language step's own amount
        # makes, or the limit set now when that is higher (240r F9)
        room = max(raise_to(round(alone, 6)), limits['per_book_usd'])
        first = (
            kind == 'language'
            and 'page_reads' in others
            and worst['page_reads'] <= limits['page_reads_usd']
            and base + worst['page_reads'] <= room
        )
        if raise_to(round(alone + sum(others.values()), 6)) > top and not first:
            others = {}
    return round(alone + sum(others.values()), 6)


def over_own_limit(R, spent, wo_total, per_book, limits=None, steps=None):
    """The optional steps left out because they cost more than their own limit, said before payment (240): [{kind, why: 'cap',
    worst_case_usd, limit_usd, could_usd, words, terminal}]. Words only: nothing here is counted, bound or in the fingerprint,
    and it is never part of fit_optional's return, which decide.py marks as left out for the PDF's limit. limits: today's
    (the app's Settings), so the words fit a limit changed since the estimate; None: the limit the estimate was made with
    (the terminal). per_book None: no limit per PDF. could_usd: _whole's. steps: the kinds this run has (None: both)."""
    (es, worst), out = _worst(R, steps), []
    for kind, e in es.items():
        if (e.get('refused') or {}).get('why') != 'cap':
            continue
        key, setting, var = STEP_LIMIT[kind]
        was, could = e.get('cap_usd'), _whole(kind, spent + wo_total, worst, limits)
        lim = limits[key] if limits else was if was is not None else DEFAULT_LIMITS[key]
        w, them = worst[kind], kind == 'language'
        it, its = ('they', 'their') if them else ('it', 'its')
        over, over_pdf = w > lim, per_book is not None and could > per_book
        why = (
            f'{it} could cost up to ${up(w):.2f}, more than {its} limit of ${lim:.2f}.'
            if over
            else f'with {"them" if them else it}, this PDF could cost up to ${up(could):.2f}, more than the limit of ${per_book:.2f} per PDF.'
            if over_pdf
            else f'{it} could cost up to ${up(w):.2f}, more than {its} limit when the estimate was made'
            + (f' (${was:.2f}).' if was is not None else '.')
        )
        said = f'{OPTIONAL_WORDS[kind][0]} left out of this run: {why} The PDF is processed without {"them" if them else it}'
        own = (setting, raise_to(w), LIMIT_CEILINGS[key], var)
        need = [own] * over + [('Per PDF', raise_to(could), LIMIT_CEILINGS['per_book_usd'], 'BOOK_MAX_USD')] * over_pdf
        to = f'To include {"them" if them else it}, '
        top = next((x for x in need if x[1] > x[2]), None)  # the Settings page accepts no more
        advice = (
            f'The most the Settings page accepts for "{top[0]}" is ${top[2]:.0f}, so {it} can\'t be included.'
            if top
            else to
            + 'raise '
            + ' and '.join(f'"{x[0]}" to at least ${x[1]}' for x in need)
            + ' on the Settings page, then get a new estimate.'
            if need
            else to + 'get a new estimate.'
        )
        out.append(
            {
                'kind': kind,
                'why': 'cap',
                'worst_case_usd': round(w, 4),
                'limit_usd': lim,
                'could_usd': round(could, 4),
                'words': f"{said}, and {it} can't be added to this run later. {advice}",
                'terminal': f'{said}. {to}raise the limit{"s" if len(need) > 1 else ""} for this run: '
                + ' '.join(f'{x[3]}={x[1]}' for x in need or [own]),
            }
        )
    return out


def step_on(kind, env=None):
    """Whether an optional step can still send something in this run: run_api.sh and batch_api.sh export PAGE_READS and LANG_TAGS
    (LANG_REPLY: saved language decisions, no request). An estimate that was refused stays in the folder when its step is
    turned off, and says nothing then."""
    env = os.environ if env is None else env
    if kind == 'language' and env.get('LANG_REPLY'):
        return False
    return (env.get({'page_reads': 'PAGE_READS', 'language': 'LANG_TAGS'}[kind]) or '') not in ('off', '0', 'no')


def left_out_lines(R, spent, wo_total, per_book, env=None):
    """The terminal's lines before payment for the optional steps left out of the run, by the PDF's limit and by their own. Both name
    the same BOOK_MAX_USD: the whole PDF with every optional step of this run (240r F2)."""
    kept, book = fit_optional(spent, wo_total, [(k, _optional(R, k, book=False)) for k, _, _ in OPTIONAL], per_book)
    steps = [
        k for k, _, _ in OPTIONAL if step_on(k, env) or k in kept
    ]  # one kept is counted in this run's total, on or off
    worst = _worst(R, steps)[1]
    out = []
    for x in book:
        if not step_on(x['kind'], env):
            continue
        could, it = _whole(x['kind'], spent + wo_total, worst), OPTIONAL_WORDS[x['kind']][2]
        out.append(
            f'  ⚠ {OPTIONAL_WORDS[x["kind"]][0]} left out of this run: with {it}, this PDF could cost up to ${up(could):.2f}, more than the limit of '
            f'${per_book:.2f} per PDF. The PDF is processed without {it}. To include {it}, raise the limit for this run: BOOK_MAX_USD={raise_to(could)}'
        )
    return out + [
        f'  ⚠ {x["terminal"]}'
        for x in over_own_limit(R, spent, wo_total, per_book, steps=steps)
        if step_on(x['kind'], env)
    ]


def mark_refused(R, kind, why, words):
    """Record in the step's own estimate file that it will not run (why: 'cap' or 'book'), so it is never counted and the step
    refuses itself with these words; why None lifts a 'book' refusal. Nothing is written when there is no estimate file."""
    name = {k: f for k, f, _ in OPTIONAL}[kind]
    p = os.path.join(R, name)
    e = _load(p)
    if not isinstance(e, dict):
        return
    if why is None:  # fits now (a higher limit): the earlier 'book' refusal is lifted
        if (e.get('refused') or {}).get('why') != 'book':
            return
        e.pop('refused')
    else:
        e['refused'] = {'why': why, 'words': words}
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(e, f, indent=1)


def kept_refusal(R, kind, est):
    """A dry run rewrites its estimate file; decide.py's 'book' refusal in it is kept when the step is the same (model and
    prompt), so the dry run run_api.sh makes before asking never lifts it (review 08, H1). The worst case is not compared:
    the work order's title and language, set in between, move it by cents (review 10, M1). Only decide.py lifts a mark.
    {} or {'refused': …}."""
    old = _load(os.path.join(R, {k: f for k, f, _ in OPTIONAL}[kind]))
    ref = old.get('refused') if isinstance(old, dict) else None
    if not (isinstance(ref, dict) and ref.get('why') == 'book'):
        return {}
    same = all(old.get(k) == est.get(k) for k in ('model', 'prompt_sha256'))
    return {'refused': ref} if same else {}


def refused(R, kind):
    """The refusal recorded in an optional step's estimate file ({why, words}), else None."""
    e = _load(os.path.join(R, {k: f for k, f, _ in OPTIONAL}[kind]))
    r = e.get('refused') if isinstance(e, dict) else None
    return r if isinstance(r, dict) else None


def _rounded_up(amount: float) -> float:
    """What was paid, as every limit counts it: in millionths of a dollar and never less than it was. A charge can have more places than
    six, so a sum is rounded once, here, and its parts are added up as they are."""
    from lib import requestbudget  # here, because it reads the costs from this file

    return requestbudget.rounded_up(amount)


def _check_fields(saved: Any) -> float:
    """What a saved AI check has cost, not rounded: the amounts that hecheck.total() and ocrlang.total() add up."""
    if not isinstance(saved, dict):
        return 0.0
    return sum(float(saved.get(name) or 0) for name in ('cost_usd', 'worst_usd', 'earlier_cost_usd'))


def _run_paid(run: dict[str, Any]) -> float:
    """What a run's own requests have cost. lib/figpasses.py (add_usage) rounds up the cost of each later request and their sum in run.usage to
    six places, so they are added up again from the calls, which have each charge as it was. The sum counts as it is when they don't add up
    to it: when it is more than a millionth for each charge away from theirs. A saved reply from elsewhere cost nothing here: its usage is
    what the original run paid."""
    run = costread.RUN(run)[0] or {}  # report.py gives it run.json as it is
    if run.get('response_from') and not run.get('own_reply'):
        return 0.0
    total = (run.get('usage') or {}).get('cost_usd') or 0.0
    charges: list[float] = []
    for row in _paid_rows(run.get('passes')):
        calls = [(call.get('usage') or {}).get('cost_usd') for call in row.get('calls') or []]
        paid = [cost for cost in calls if cost is not None]
        charges += paid or [
            (row.get('usage') or {}).get('cost_usd') or 0
        ]  # the first request's row has no calls with a cost
    again = sum(charges)
    return again if charges and abs(again - total) <= 1e-6 * len(charges) else total


def not_known(rec, entries='requests'):
    """The worst cases a step's record counts for charges that are not known (#135 (parallel requests), review 02 M2): its
    requests in flight (between steps, an entry still in flight means the step stopped), those an interruption stopped or an
    earlier attempt left, and its calls with no reply in time. Counted toward the limits, never shown as money spent."""
    if not isinstance(rec, dict):
        return 0.0
    xs = list(rec.get('in_flight') or []) + list(rec.get('stopped_in_flight') or []) + list(rec.get(entries) or [])
    return _rounded_up(sum(x.get('worst_usd') or 0 for x in xs if isinstance(x, dict)))


def _paid_in_flight(rec: Any) -> list[float]:
    """What a step's requests that didn't finish had paid when their second try went out (paid_usd), one amount for each. The
    step's cost_usd gets it only when the request finishes, and its row is gone then, so it counts once. It is money spent:
    not_known() has only the second try's worst case."""
    if not isinstance(rec, dict):
        return []
    rows = [*(rec.get('in_flight') or []), *(rec.get('stopped_in_flight') or [])]
    return [row['paid_usd'] for row in rows if isinstance(row, dict) and row.get('paid_usd')]


def pages_paid(R):
    """What the page readings of an unfinished run have cost so far (page_reads_run.json), with every charge not known at
    its worst case (not_known); report.py moves it into the record."""
    return _pages_paid(costread.working(R)['page_reads'])


def _pages_paid(pr):
    return _rounded_up(_page_money(pr)[0] + not_known(pr, 'pages'))


def language_estimate(R, book=True):
    """name_languages.py's estimate in run folder R when it has requests to send (#118) and was not refused, else None."""
    return _optional(R, 'language', book)


def language_local(R):
    """Word forms the language step decides by the reading printed beside them (#123), at no cost, from its estimate in R:
    0 when there is none or the step was refused. A book whose forms are all decided this way has nothing to send, so no
    language estimate counts; the step still runs, for free (webapp/spend.py language_env)."""
    e = _load(os.path.join(R, 'language_estimate.json'))
    if not isinstance(e, dict) or isinstance(e.get('refused'), dict):
        return 0
    n = e.get('local')
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0


def language_paid(R):
    """What the language step of an unfinished run has cost so far (language_run.json; a saved reply from elsewhere
    costs nothing here), with what an earlier attempt in this folder paid (earlier_cost_usd) and every charge not known at
    its worst case (not_known, counted whatever the record's origin); report.py moves it into the record."""
    return _language_paid(costread.working(R)['language_run'])


def _language_paid(lr):
    return _rounded_up(_language_money(lr)[0] + not_known(lr))


def ocr_lang_paid(R):
    """What "Suggest language with AI" (#211) has cost this run folder (_intake/ai_lang_suggestion.json): every check, a charge
    not known at its worst case; report.py keeps it in the record (ocr_lang_ai)."""
    from lib import ocrlang

    return ocrlang.paid(R)


def _check_money(saved):
    """(paid, calls) of a saved AI check: that of a hand edit (#100) or of the scanned pages' language (#211). Not rounded."""
    paid = _check_fields(saved)
    return paid, 1 if paid else 0


def _attempts_paid(rows):
    """Earlier attempts, a charge not known at its worst case."""
    return sum((a.get('cost_usd') or 0) + (a.get('worst_usd') or 0) for a in rows or [])


def _before_work_order(parts):
    from lib import ocrlang

    return (
        _attempts_paid(parts['earlier_attempts'])
        + _pages_paid(parts['page_reads'])
        + _language_paid(parts['language_run'])
        + ocrlang.total(ocrlang.exact(parts['ocr_lang_ai']))
    )


def before_work_order(R):
    """What this folder has spent when decide.py starts: earlier attempts, page readings, language tags and the check of the scanned pages'
    language, every charge not known at its worst case. costread.Unreadable when a part of it can't be read."""
    costread.refuse(R)
    return _rounded_up(_before_work_order(costread.working(R)))


def _known_spent(R):
    parts = costread.working(R)
    run = _run_paid(parts['run'] or {})
    return _rounded_up(_before_work_order(parts) + run + _rounded_up(_check_fields(parts['ai_check'])))


def book_spent(R):
    """What this run folder has spent toward the PDF's limit so far, for every paid step's book check (review 06, M2):
    earlier attempts (a charge not known counts at its worst case), the work order's own paid call (run.json, unless its
    reply came from elsewhere), the page readings and the language step (their own files, this folder's money only).
    costread.Unreadable when a part of it can't be read: no limit can be checked then."""
    costread.refuse(R)
    return _known_spent(R)


def _costs_blocked(R: str) -> dict[str, str]:
    """Why an estimate can't be sent while a part of what its PDF has cost can't be read."""
    from lib import damage

    return {'code': 'costs', 'words': damage.pdf_costs(R).text}


def _workorder(R):
    """The work-order call (decide.py): run.json's estimate; the fingerprint covers the estimate without the credit,
    request.json's sha256, the digest's sha256, the model and the prompt's sha256."""
    parts = costread.working(R)
    run = parts['run'] or {}
    e = run.get('estimate')
    if not isinstance(e, dict) or not is_cost(e.get('worst_case_total_usd')):
        return None
    passes = e.get('passes') if isinstance(e.get('passes'), list) else None
    if any(not isinstance(p, dict) or not is_cost(p.get('worst_case_usd') or 0) for p in passes or []):
        return None  # an estimate with an amount that isn't one is no estimate
    per_call = max((p.get('worst_case_usd') or 0) for p in passes) if passes else e['worst_case_total_usd']
    spent = e.get('spent_before_usd')
    if not is_cost(spent):
        spent = _rounded_up(_before_work_order(parts))  # decide.py's sum: a charge not known counts at its worst case
    covered = {
        'estimate': {
            k: v for k, v in e.items() if k not in ('credit_available_usd', 'credit_is_key_limit', 'expected')
        },
        'request': _sha(os.path.join(R, 'request.json')),
        'digest': _sha(os.path.join(R, '_audit', 'digest.json')),
        'model': run.get('model'),
        'prompt': run.get('prompt_sha256'),
    }
    sheets = (run.get('ocr_words') or {}).get('sheets') if isinstance(run.get('ocr_words'), dict) else None
    pr = page_estimate(R, book=False)  # fitted against the limit in estimate() (review 08, H1)
    if pr:
        covered['page_reads'] = {
            k: v for k, v in pr.items() if k != 'expected'
        }  # the expected figure stays out, like the credit
    le = language_estimate(R, book=False)
    if le:
        covered['language'] = {k: v for k, v in le.items() if k != 'expected'}
    le_raw = _load(os.path.join(R, 'language_estimate.json'))
    dict_settings = (
        le_raw.get('dictionary_settings')
        if isinstance(le_raw, dict) and isinstance(le_raw.get('dictionary_settings'), dict)
        else None
    )
    dict_hint = (
        le_raw.get('dictionary_hint')
        if isinstance(le_raw, dict) and isinstance(le_raw.get('dictionary_hint'), dict)
        else None
    )
    lang_excl = (
        le_raw.get('excluded') if isinstance(le_raw, dict) and isinstance(le_raw.get('excluded'), dict) else None
    )
    lang_mis = (
        le_raw.get('ocr_misreads')
        if isinstance(le_raw, dict) and isinstance(le_raw.get('ocr_misreads'), dict)
        else None
    )
    local = language_local(R)
    if local:
        covered['language_local'] = local
    if dict_settings:
        covered['dictionary_settings'] = dict_settings  # #162 (M1): fingerprint covers pre-spend dictionary choice
    return {
        'run': run,
        'e': e,
        'passes': passes,
        'per_call': per_call,
        'spent_before': spent,
        'covered': covered,
        'sheets': sheets if isinstance(sheets, int) else None,
        'page_reads': pr,
        'language': le,
        'language_local': local,
        'dictionary_hint': dict_hint,
        'dictionary_settings': dict_settings,
        'language_excluded': lang_excl,
        'language_misreads': lang_mis,
    }


KINDS = {'workorder': _workorder}


def _expected(x):
    """What decide.py stored at the estimate, with the page readings to come added: {usd, low, high, basis}, {none: reason}, or
    None (an estimate made before #65)."""
    v = x['e'].get('expected')
    return (
        costhistory.with_language(costhistory.with_pages(v, x.get('page_reads')), x.get('language'))
        if isinstance(v, dict) and (v.get('usd') is not None or v.get('none'))
        else None
    )


def up(x):
    """A dollar figure in a sentence that says "up to": never rounded down."""
    return math.ceil(round(x * 100, 6)) / 100


# over_limit_words: what each limit is called on the pages (the app's names, no variable names), what its sentence
# calls the thing it limits, and what setting it would allow (#155, proposal 25 §3.2)
OVER_LIMIT = {
    'per_call': ('One AI request', 'per AI request', 'To send it'),
    'per_book': ('This PDF', 'per PDF', 'To run it'),
    'per_batch': ('This batch', 'per batch', 'To run the whole batch'),
    'language': ('The language suggestions', 'for language suggestions', 'To include them'),
    'page_reads': ('The AI reading of scanned pages', 'for the AI reading of scanned pages', 'To include it'),
}


def over_limit_words(kind, worst, limit, spent=0, unknown=0):
    """One sentence for a refusal for a limit (#155): which limit, the most it could cost (worst plus what was spent, and plus
    `unknown`, earlier requests whose charge is not known, at their worst case), and
    the amount to set, the worst case rounded up to the next whole dollar ($31.20 → $32, $25.00 → $25). It ends by saying
    where the limit is raised: the app's Settings page (#87; before it, only whoever looked after the app could, review 26,
    L2). The terminal keeps its own lines ("refusing …")."""
    what, name, to = OVER_LIMIT[kind]
    could = up(worst + (spent or 0) + (unknown or 0))
    return (
        f'{what} could cost up to ${could:.2f}'
        + (f', including ${spent:.2f} already spent' if spent else '')
        + (f', including up to ${up(unknown):.2f} for earlier AI requests whose charge is not known' if unknown else '')
        + f', more than the limit of ${limit:.2f} {name}. {to}, the limit {name} must be at least ${math.ceil(could)}. '
        'It can be raised on the Settings page.'
    )


def _later(passes):
    """The requests of one kind after the first, with what they could cost; None without any."""
    return (
        {'requests': len(passes), 'ceiling_usd': round(sum(float(p.get('worst_case_usd') or 0) for p in passes), 4)}
        if passes
        else None
    )


class KeyLimit(float):
    """A credit figure that is only what the key's own limit leaves: OpenRouter gives the account's balance to some keys only, and
    an own-provider key (BYOK) isn't paid from that balance. The account that pays may hold less. The checks use it as any other
    figure; the pages say what it is (credit_note)."""


KEY_LIMIT_NOTE = "the limit of the app's key; the account may hold less"


def _amount(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0


def credit_left(vals, data):
    """The credit left, for decide.py and webapp/credit.py: the smaller of the key's remaining limit (vals['key']) and the prepaid
    balance (vals['credits']), never below 0; None when neither was read. data: OpenRouter's answers, by the same names (also one
    without a limit). A key that bills an AI provider's own account (BYOK) isn't paid from the prepaid balance:
    - with a limit, the limit is all that counts once it has billed the provider, or when no prepaid credit was ever bought (a KeyLimit, as
      when the balance wasn't read). The setting alone, on a key with prepaid credit, changes nothing
    - without a limit, an empty prepaid balance says nothing about what it can still pay: None, never "$0.00"."""
    if not vals:
        return None
    limit, k, a = vals.get('key'), data.get('key') or {}, data.get('credits') or {}
    used, none_bought = _amount(k.get('byok_usage')) > 0, _amount(a.get('total_credits')) <= 0
    if limit is None:
        return (
            None
            if own_provider(k) and (none_bought or (used and vals['credits'] <= 0))
            else max(vals['credits'], 0.0) + 0.0
        )  # + 0.0: never "-0.00"
    if 'credits' not in vals or used or (own_provider(k) and none_bought):
        return KeyLimit(max(limit, 0.0) + 0.0)
    return max(min(vals.values()), 0.0) + 0.0


def own_provider(k):
    """Whether a key bills an AI provider's own account (BYOK), by any sign in OpenRouter's answer about it."""
    budget = k.get('effective_budget')
    return (
        _amount(k.get('byok_usage')) > 0
        or k.get('include_byok_in_limit') is True
        or (isinstance(budget, dict) and budget.get('include_byok') is True)
    )


def reply_cost(usage):
    """What an AI request cost, from the `usage` of OpenRouter's reply; None when it doesn't say. Every reader of a reply uses this.
    A key that bills an AI provider's own account (BYOK): `cost` is OpenRouter's fee alone, and the provider's charge is
    cost_details.upstream_inference_cost, so both count. Any other key: `cost` is the whole charge, and the provider's charge
    may be stated beside it, so it is never added. Not rounded: the limits round up what was paid once, in their own sum."""
    if not isinstance(usage, dict):
        return None
    if usage.get('is_byok') is not True:
        return usage.get('cost')
    more = usage.get('cost_details')
    parts = [
        x
        for x in (usage.get('cost'), more.get('upstream_inference_cost') if isinstance(more, dict) else None)
        if isinstance(x, (int, float)) and not isinstance(x, bool)
    ]
    return sum(parts) if parts else None


def credit_note(usd):
    """{'credit_note': words} for a figure shown as "Up to $X (words)", or {} for a credit that was read whole."""
    return {'credit_note': KEY_LIMIT_NOTE} if isinstance(usd, KeyLimit) else {}


WORD_SIGN_PCT = 15  # the share of pages from which lib/langfilter.py detect_dictionary takes word signs as strong


def _layout_alone(hint: dict[str, Any]) -> bool:
    """True when the hint's own signals say that only the page layout looked like a dictionary: no title or heading word for one, and
    part-of-speech labels and verb tables on too few pages. Ordinary prose can have such a layout. A hint without its signals, or
    with signals that can't be read, isn't known to be one: the warning stays, since it blocks nothing."""
    signals = hint.get('signals')
    if not isinstance(signals, dict) or signals.get('layout') is not True or signals.get('title') is not False:
        return False
    shares = [signals.get('pos_pages_pct'), signals.get('verb_pages_pct')]
    return all(type(share) in (int, float) and share < WORD_SIGN_PCT for share in shares)


def caution_of(hint: Any, excluded: Any) -> str | None:
    """The kind of PDF to warn about before the AI is paid: "dictionary" or "catalog", or None. Only what the free language step
    wrote counts (hint: its dictionary_hint, unless the page layout is its only sign; excluded: its count of the word forms not
    sent, whatever the total). Words only: no limit, amount, fingerprint or gate reads it."""
    if isinstance(hint, dict) and hint and not _layout_alone(hint):
        return 'dictionary'
    if isinstance(excluded, dict) and excluded.get('catalog_mode') is True:
        return 'catalog'
    return None


def estimate(R, kind='workorder', limits=None, credit_read=None):
    """The estimate of the paid step `kind` in run folder R, or None when there is none yet. limits: limits_of(settings).
    credit_read: a fresher credit read ("Check credit again", U8) used when the estimate's own couldn't be read; the same checks
    apply to it, and the fingerprint never covers the credit."""
    if kind == 'handedit_check':
        return handedit_estimate(R, limits, credit_read)
    if kind == 'handedit_ask':
        return handedit_estimate(R, limits, credit_read, ask=True)
    if kind == 'ocr_lang':
        return ocr_lang_estimate(R, limits, credit_read)
    if kind not in KINDS:
        raise ValueError(f'unknown kind: {kind}')
    x = KINDS[kind](R)
    if x is None:
        return None
    L = limits or limits_of()
    run, e = x['run'], x['e']
    model = run.get('model') or ''
    claude = model.startswith('anthropic/')
    prices = bool(run.get('price_source')) and not str(run.get('price_source')).startswith(OFFLINE)
    wo_total = float(e['worst_case_total_usd'])  # the work order's own: decide.py's caps bind it
    to_send = [
        p for p in x['passes'] or [] if not p.get('answered')
    ]  # without the answers a stopped run had received (decide.py)
    costs_lost = unreadable(R)
    credit = amount(e.get('credit_available_usd'))
    if credit is not None and e.get('credit_is_key_limit'):
        credit = KeyLimit(credit)
    if credit is None and credit_read is not None:
        credit = credit_read
    book_cap = e.get(
        'book_cap_usd'
    )  # present on #63's shape; the app's own limit is the one that binds (Spend passes it as BOOK_MAX_USD)
    per_book = L['per_book_usd']
    # an optional step counts only when it fits the PDF's limit with the work order; otherwise it alone is left out (review 08, H1)
    kept, left_out = fit_optional(
        x['spent_before'],
        wo_total,
        [('page_reads', x.get('page_reads')), ('language', x.get('language'))],
        per_book if book_cap is not None else None,
    )
    pr, le = kept.get('page_reads'), kept.get('language')
    pr_total = float(pr['worst_case_usd']) if pr else 0.0
    le_total = float(le['worst_case_usd']) if le else 0.0
    total = wo_total + pr_total + le_total
    per_call = max(
        x['per_call'],
        float(pr.get('per_page_worst_usd') or 0) if pr else 0,
        float(le.get('per_call_worst_usd') or 0) if le else 0,
    )
    fits = {
        'per_call': per_call <= L['per_call_usd'],
        'per_book': (total + x['spent_before']) <= per_book and not costs_lost,
        'credit': None if credit is None else total <= credit,
    }
    blocked = None
    if costs_lost:
        blocked = _costs_blocked(R)
    elif not claude:
        blocked = {
            'code': 'model',
            'words': "The AI model set for the app isn't one whose cost the app can check, so it can't be sent from here.",
        }
    elif not prices:
        blocked = {'code': 'offline', 'words': "Prices and credit couldn't be checked, so the cost isn't known yet."}
    elif fits['per_call'] is False:
        blocked = {
            'code': 'per_call',
            'words': over_limit_words('per_call', per_call, L['per_call_usd']),
        }  # every step's largest request
    elif fits['per_book'] is False:
        blocked = {'code': 'per_book', 'words': over_limit_words('per_book', total, per_book, x['spent_before'])}
    elif fits['credit'] is False:
        blocked = {
            'code': 'credit',
            'words': f'This run could cost up to ${up(total):.2f}, more than the ${credit:.2f} of credit left.',
        }
    elif credit is None:
        blocked = {
            'code': 'no_credit',
            'words': "The credit couldn't be checked, so the cost can't be compared with it.",
        }
    fp = hashlib.sha256(json.dumps(x['covered'], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    caution = caution_of(x.get('dictionary_hint'), x.get('language_excluded'))
    return {
        'schema': SCHEMA,
        'kind': kind,
        'model': model,
        'claude': claude,
        'prices_checked': prices,
        'prompt_sha256': run.get('prompt_sha256'),
        'requests': (len(to_send) if x['passes'] else int(e.get('requests') or 1))
        + (int(pr['to_read']) if pr else 0)
        + (int(le['to_send']) if le else 0),
        'images': int(e.get('images') or 0),
        'sheets': x['sheets'],
        'input_tokens': e.get('input_tokens'),
        'ceiling_usd': round(total, 4),
        'per_call_ceiling_usd': x['per_call'],
        'spent_before_usd': x['spent_before'],
        # the figure requests after the first one (#63): the extra alt-text requests, named on the run page (round 24)
        'figures': _later([p for p in to_send if str(p.get('pass', '')) != '1' and not p.get('kind')]),
        # and the additional ones, for what the first request has no room for (#227, lib/morepasses.py)
        **({'additional': more} if (more := _later([p for p in to_send if p.get('kind')])) else {}),
        'page_reads': {
            'pages': int(pr['to_read']),
            'ceiling_usd': pr_total,
            **({'cjk': int(pr['cjk_to_read'])} if pr.get('cjk_to_read') else {}),
        }
        if pr
        else None,
        'language': {
            'forms': int(le.get('sent') or 0),
            'requests': int(le['to_send']),
            'ceiling_usd': le_total,
            'model': le.get('model'),
            'prompt_sha256': le.get('prompt_sha256'),
            'local': int(le.get('local') or 0),
        }
        if le
        else None,
        'language_local': x.get('language_local') or 0,  # #123/#162: forms handled locally, at no cost
        **({'caution': caution} if caution else {}),
        **({'dictionary_hint': x['dictionary_hint']} if x.get('dictionary_hint') else {}),
        **({'dictionary_settings': x['dictionary_settings']} if x.get('dictionary_settings') else {}),
        **(
            {
                'language_excluded': {
                    'total': int(x['language_excluded'].get('total') or 0),
                    'by_kind': x['language_excluded'].get('by_kind') or {},
                    'catalog_mode': bool(x['language_excluded'].get('catalog_mode')),
                }
            }
            if x.get('language_excluded') and x['language_excluded'].get('total')
            else {}
        ),
        **(
            {'language_misreads': {'count': int(x['language_misreads'].get('count') or 0)}}
            if x.get('language_misreads') and x['language_misreads'].get('count')
            else {}
        ),
        'limits': {'per_call_usd': L['per_call_usd'], 'per_book_usd': per_book if book_cap is not None else None},
        'credit_usd': credit,
        **credit_note(credit),
        'fits': fits,
        'blocked': blocked,
        'expected': _expected({**x, 'page_reads': pr, 'language': le}),
        'fingerprint': fp,
        # a step over its own limit is said here too, as words only (240)
        'left_out': left_out
        + over_own_limit(R, x['spent_before'], wo_total, per_book if book_cap is not None else None, L),
        'bounds': {
            'MAX_USD': bound(x['per_call'], L['per_call_usd']),
            # the steps kept count here too: decide.py, read_pages.py and name_languages.py check the PDF's total against it
            'BOOK_MAX_USD': bound(total + x['spent_before'], per_book) if book_cap is not None else None,
            **({'PAGE_READS_MAX_USD': bound(pr_total, per_book)} if pr else {}),
            **({'LANGUAGE_MAX_USD': bound(le_total, per_book)} if le else {}),
        },
    }


def handedit_estimate(R, limits=None, credit_read=None, ask=False):
    """The estimate of the AI's check of a hand edit (#100) in cost-estimate/1's shape, from the estimate file handedit_check.py
    --dry-run wrote (_handedit/ai_check_estimate.json), or None when there is none. One request: its worst case is the per-request
    and the PDF's addition, held to the same limits and the credit as the work order. The fingerprint covers the file's request
    (figures, pages, model, instructions) and the money already spent, never the credit. ask (#179): the estimate of the reviewer's
    requests after a finished check (_handedit/ai_ask_estimate.json), which also holds the requests, so the fingerprint covers them."""
    from lib import hecheck

    e = _load(os.path.join(R, hecheck.ASK_ESTIMATE if ask else hecheck.ESTIMATE))
    if not isinstance(e, dict) or not isinstance(e.get('worst_case_usd'), (int, float)):
        return None
    L = limits or limits_of()
    worst, model = float(e['worst_case_usd']), e.get('model') or ''
    claude = model.startswith('anthropic/')
    prices = bool(e.get('price_per_million'))
    credit = e.get('credit_available_usd')
    if credit is None and credit_read is not None:
        credit = credit_read
    spent, costs_lost = _known_spent(R), unreadable(R)
    fits = {
        'per_call': worst <= L['per_call_usd'],
        'per_book': (worst + spent) <= L['per_book_usd'] and not costs_lost,
        'credit': None if credit is None else worst <= credit,
    }
    blocked = None
    if costs_lost:
        blocked = _costs_blocked(R)
    elif not claude:
        blocked = {
            'code': 'model',
            'words': "The AI model set for the app isn't one whose cost the app can check, so it can't be sent from here.",
        }
    elif not prices:
        blocked = {'code': 'offline', 'words': "Prices and credit couldn't be checked, so the cost isn't known yet."}
    elif fits['per_call'] is False:
        blocked = {
            'code': 'per_call',
            'words': f'This check could cost up to ${up(worst):.2f}, more than the limit of ${L["per_call_usd"]:.2f} per AI request.',
        }
    elif fits['per_book'] is False:
        blocked = {
            'code': 'per_book',
            'words': f'This PDF could cost up to ${up(worst + spent):.2f}'
            + (f', including ${spent:.2f} already spent' if spent else '')
            + f', more than the limit of ${L["per_book_usd"]:.2f} per PDF.',
        }
    elif fits['credit'] is False:
        blocked = {
            'code': 'credit',
            'words': f'This check could cost up to ${up(worst):.2f}, more than the ${credit:.2f} of credit left.',
        }
    elif credit is None:
        blocked = {
            'code': 'no_credit',
            'words': "The credit couldn't be checked, so the cost can't be compared with it.",
        }
    covered = {'estimate': {k: v for k, v in e.items() if k not in ('credit_available_usd', 'cap_usd')}, 'spent': spent}
    return {
        'schema': SCHEMA,
        'kind': 'handedit_ask' if ask else 'handedit_check',
        'model': model,
        'claude': claude,
        'prices_checked': prices,
        'prompt_sha256': e.get('prompt_sha256'),
        'requests': 1,
        'images': int(e.get('figures') or 0)
        + int(e.get('text_pages') or 0)
        + int(e.get('order_pages') or 0)
        + int(e.get('tables') or 0),
        'figures': int(e.get('figures') or 0),
        'text_pages': int(e.get('text_pages') or 0),
        'order_pages': int(e.get('order_pages') or 0),
        'tables': int(e.get('tables') or 0),
        'input_tokens': e.get('input_est'),
        'ceiling_usd': round(worst, 4),
        'per_call_ceiling_usd': worst,
        'spent_before_usd': spent,
        'limits': {'per_call_usd': L['per_call_usd'], 'per_book_usd': L['per_book_usd']},
        'credit_usd': credit,
        'fits': fits,
        'blocked': blocked,
        'expected': None,
        'note': e.get('note'),
        'plan': e.get('fingerprint'),  # what would be sent, as handedit_check.py knows it
        **({'asks': e.get('asks') or []} if ask else {}),
        'fingerprint': hashlib.sha256(json.dumps(covered, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        'bounds': {'MAX_USD': bound(worst, L['per_call_usd']), 'BOOK_MAX_USD': bound(worst + spent, L['per_book_usd'])},
    }


def ocr_lang_estimate(R, limits=None, credit_read=None):
    """ "Suggest language with AI" (#211) in cost-estimate/1's shape, from the estimate suggest_ocr_lang.py --dry-run wrote
    (_intake/ai_lang_estimate.json), or None when there is none. One request: its worst case is held to the check's own cap
    (OCR_LANG_MAX_USD, kept in the file as cap_usd), the per-request limit, the PDF's limit with what it spent so far, and the
    credit. Only an Anthropic model's cost is checked here (the work order's guard). The fingerprint covers what would be
    sent (plan_sha256: the PDF, pages, images, model, prompt and languages offered) and the money already spent, never the credit."""
    from lib import ocrlang

    e = ocrlang.estimate_file(R)
    if not isinstance(e, dict) or not isinstance(e.get('worst_case_usd'), (int, float)):
        return None
    L = limits or limits_of()
    worst, model = float(e['worst_case_usd']), e.get('model') or ''
    cap = float(e.get('cap_usd') or ocrlang.DEFAULT_MAX_USD)
    claude = model.startswith('anthropic/')
    prices = bool(e.get('price_per_million'))
    credit = e.get('credit_available_usd')
    if credit is None and credit_read is not None:
        credit = credit_read
    spent, costs_lost = _known_spent(R), unreadable(R)
    fits = {
        'per_call': worst <= min(cap, L['per_call_usd']),
        'per_book': (worst + spent) <= L['per_book_usd'] and not costs_lost,
        'credit': None if credit is None else worst <= credit,
    }
    blocked = None
    if costs_lost:
        blocked = _costs_blocked(R)
    elif not claude:
        blocked = {
            'code': 'model',
            'words': "The AI model set for this check isn't one whose cost the app can check, so it can't be sent from here.",
        }
    elif not prices:
        blocked = {'code': 'offline', 'words': "Prices and credit couldn't be checked, so the cost isn't known yet."}
    elif fits['per_call'] is False:
        blocked = {
            'code': 'per_call',
            'words': f'This check could cost up to ${up(worst):.2f}, more than its limit of ${min(cap, L["per_call_usd"]):.2f}.',
        }
    elif fits['per_book'] is False:
        blocked = {
            'code': 'per_book',
            'words': f'This PDF could cost up to ${up(worst + spent):.2f}'
            + (f', including ${spent:.2f} already spent' if spent else '')
            + f', more than the limit of ${L["per_book_usd"]:.2f} per PDF.',
        }
    elif fits['credit'] is False:
        blocked = {
            'code': 'credit',
            'words': f'This check could cost up to ${up(worst):.2f}, more than the ${credit:.2f} of credit left.',
        }
    elif credit is None:
        blocked = {
            'code': 'no_credit',
            'words': "The credit couldn't be checked, so the cost can't be compared with it.",
        }
    covered = {'plan': e.get('plan_sha256'), 'worst': worst, 'cap': cap, 'spent': spent}
    return {
        'schema': SCHEMA,
        'kind': 'ocr_lang',
        'model': model,
        'claude': claude,
        'prices_checked': prices,
        'prompt_sha256': e.get('prompt_sha256'),
        'requests': 1,
        'images': len(e.get('images') or []),
        'pages': list(e.get('pages') or []),
        'kind_of_question': e.get('kind'),
        'choices': list(e.get('choices') or []),
        'pdf_sha256': e.get('pdf_sha256'),
        'plan_sha256': e.get('plan_sha256'),
        'input_tokens': e.get('input_est'),
        'ceiling_usd': round(worst, 4),
        'per_call_ceiling_usd': worst,
        'spent_before_usd': spent,
        'limits': {'per_call_usd': min(cap, L['per_call_usd']), 'per_book_usd': L['per_book_usd']},
        'credit_usd': credit,
        'fits': fits,
        'blocked': blocked,
        'expected': None,
        'fingerprint': hashlib.sha256(json.dumps(covered, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        'bounds': {
            'OCR_LANG_MAX_USD': bound(worst, min(cap, L['per_call_usd'])),
            'BOOK_MAX_USD': bound(worst + spent, L['per_book_usd']),
        },
    }


# ------------------------------------------------------------------ after the run
def _retry_usd(run):
    """What the doubled retries of figure requests cut off cost (figure_passes.cut_off_retries)."""
    fp = run.get('figure_passes') if isinstance(run.get('figure_passes'), dict) else {}
    return round(sum((x.get('cost_usd') or 0) for x in fp.get('cut_off_retries') or [] if isinstance(x, dict)), 6)


def _lang_est(lr):
    """The language step's estimate (name_languages.py's), when it had requests to send: the record's language_run or
    language_run.json."""
    e = (lr or {}).get('estimate') if isinstance(lr, dict) else None
    return e if isinstance(e, dict) and e.get('to_send') else None


def shown_from_env(env):
    """Round 20 (Patrick: cost figures must be accurate): the Expected Cost and Max Estimated Cost the run page showed and the
    person agreed to with "Start remediation" (the app passes them: SHOWN_EXPECTED_USD, SHOWN_CEILING_USD). decide.py
    records them into run.json as `shown`, so the cost line after the run compares with those, never with figures worked
    out again while sending. None without them (the terminal, a batch, a replay)."""

    def num(k):
        try:
            return round(float(env[k]), 4) if env.get(k) else None
        except ValueError:
            return None

    c, e = num('SHOWN_CEILING_USD'), num('SHOWN_EXPECTED_USD')
    return {'ceiling_usd': c, 'expected_usd': e} if c is not None else None


def _shown(run, k):
    """Round 20: the figure the person saw and agreed to at "Start remediation" (run.json `shown`, decide.py), when recorded."""
    v = (run.get('shown') or {}).get(k) if isinstance(run.get('shown'), dict) else None
    return v if isinstance(v, (int, float)) else None


def _expected_usd(run, pr=None, le=None):
    """The expected figure that was shown, for the whole run (round 18, Patrick: the work order's alone was compared with a
    cost that included the language step). pr: the page readings' estimate, when they were read; le: the language step's."""
    if _shown(run, 'ceiling_usd') is not None:
        return _shown(run, 'expected_usd')  # round 20: what was shown (None: no figure was)
    x = costhistory.with_language(costhistory.with_pages((run.get('estimate') or {}).get('expected'), pr), le)
    return x.get('usd') if isinstance(x, dict) else None


def _estimate_usd(run, pr=None, le=None):
    """The Max Estimated Cost that was shown: the work order's and figure requests', with the pages that were to be read and
    the language step's requests (round 18), as decide.py showed it before sending."""
    if _shown(run, 'ceiling_usd') is not None:
        return _shown(run, 'ceiling_usd')  # round 20: the maximum shown at the click
    c = (run.get('estimate') or {}).get('worst_case_total_usd')
    if c is None:
        return c
    if isinstance(pr, dict) and pr.get('to_read'):
        c += pr.get('worst_case_usd') or 0
    if le:
        c += le.get('worst_case_usd') or 0
    return round(c, 4)


def _language_money(lr):
    """(paid, requests paid for) of the language step: the record's language_run or language_run.json. A saved reply from
    elsewhere costs nothing here. Not rounded."""
    if not isinstance(lr, dict):
        return 0.0, 0
    unfinished = _paid_in_flight(lr)  # this folder's own, whatever the reply's origin, like the earlier attempt's
    earlier = (lr.get('earlier_cost_usd') or 0) + sum(unfinished)  # what an earlier attempt here paid
    if lr.get('response_from') and not lr.get('own_reply'):
        return earlier, len(unfinished)
    return (lr.get('cost_usd') or 0) + earlier, len(unfinished) + sum(
        1 for r in lr.get('requests') or [] if isinstance(r, dict) and r.get('cost_usd')
    )


def _page_money(pr):
    """(paid, requests paid for, the estimate shown) of the page readings: the record's page_reads or page_reads_run.json. cost_usd
    is the step's running total, and a page read before keeps its one charge, so this counts every page once. Not rounded."""
    if not isinstance(pr, dict):
        return 0.0, 0, None
    unfinished = _paid_in_flight(pr)
    return (
        (pr.get('cost_usd') or 0) + sum(unfinished),
        len(unfinished) + sum(1 for p in pr.get('pages') or [] if isinstance(p, dict) and p.get('cost_usd')),
        pr.get('estimate'),
    )


def _paid_rows(rows: list[Any] | None) -> list[Any]:
    """The rows of run.passes or attempts.json that stand for a call of their own. A run that went on from a stopped one also lists the answers it
    used again (usage.reused: decide.py); their calls are counted, and paid, once: in the stopped run's rows."""
    return [
        row
        for row in rows or []
        if not (isinstance(row, dict) and isinstance(row.get('usage'), dict) and row['usage'].get('reused'))
    ]


def _own_calls(run: dict[str, Any], otherwise: int) -> int:
    """How many requests this run sent for its decisions; otherwise: without a row for each (one request)."""
    return len(_paid_rows(run['passes'])) if run.get('passes') else otherwise


_READ = object()  # actual()'s rec when the caller didn't read it


def actual(R, rec=_READ, rd=None, call=True):
    """What the run's AI calls cost: the record's (with earlier cut-off attempts), else run.json's and attempts.json's for
    a run that has not finished. A reply reused from elsewhere costs nothing new: its original call's cost is reported apart. A
    reply this folder paid for and read again is different (run.own_reply, decided by decide.py when it reads it): that money was
    spent on this run, so it counts like any other. Page readings (#49) are this folder's own money at every stage: from
    page_reads_run.json until report.py moves them into the record, then from the record, once. retry_usd: the
    part that retried a figure request cut off; expected_usd and estimate_usd: what was shown before it was sent. no_model:
    run.no_model, set for a run with no AI request at all (decide.py --no-model: a PDF edited by hand), whose calls are 0.
    usd is what the limits count (_rounded_up); exact_usd is the same before it is rounded, for a sum of several PDFs.
    unreadable is there, and True, when a part of it can't be read (lib/costread.py): every amount is then only the part that can.
    rec: record.json as the caller already read it (None: there is none), so a page reads it once (#93); never changed here.
    rd: the caller's JSON reader, for the same reason. call=False: original_call is left out (None), which reads other runs' records."""
    found = costread.read(R, rd=rd) if rec is _READ else costread.read(R, rec, rd)
    rec, parts, lost = found.record, found.parts, {} if found.whole else {'unreadable': True}
    chk, chk_calls = _check_money(
        parts['ai_check']
    )  # the AI's check of a hand edit (#100): this folder's own money too
    if rec:  # a record that is something else tells no cost: what the run's own files say counts
        run = rec.get('run') or {}
        nm = run.get('no_model') or None
        own = bool(run.get('own_reply'))
        saved = bool(run.get('response_from')) and not own
        pages, page_calls, pr = _page_money(rec.get('page_reads'))
        lang, lang_calls = _language_money(rec.get('language_run'))
        pages, page_calls = pages + lang, page_calls + lang_calls  # the language step is this folder's own money too
        pages, page_calls = pages + chk, page_calls + chk_calls
        ol, ol_calls = _check_money(rec.get('ocr_lang_ai'))  # #211: the AI's check of the scanned pages' language
        pages, page_calls = pages + ol, page_calls + ol_calls
        reused = saved and not pages
        earlier = sum((a.get('cost_usd') or 0) for a in rec.get('earlier_attempts') or [])
        this = pages + (0.0 if saved else _run_paid(run))
        if not saved and not own and rec.get('cost_total_usd') is not None:
            this = max(
                rec['cost_total_usd'] - earlier, this
            )  # report.py's sum; a re-apply's record from before the page readings were kept in it has less
        call = call and reused
        try:
            from lib import origin

            ai = origin.summary(rec) if call else {}
        except Exception:
            ai = {}
        doc = rec.get('document')
        doc_pages = doc.get('pages') if isinstance(doc, dict) else None
        doc_pages = (
            doc_pages if isinstance(doc_pages, int) else None
        )  # a count that isn't a number gives no cost per page
        return {
            'usd': _rounded_up(this + earlier),
            'exact_usd': this + earlier,
            'earlier_usd': round(earlier, 6),
            'calls': (0 if saved or nm else _own_calls(run, 1))
            + len(_paid_rows(rec.get('earlier_attempts')))
            + page_calls,
            'per_page_usd': round((this + earlier) / doc_pages, 6) if doc_pages and (this + earlier) else None,
            'reused': reused,
            'original_call': {'usd': ai.get('cost_usd'), 'date': ai.get('date')} if call else None,
            'finished': True,
            'estimate_usd': _estimate_usd(run, pr, _lang_est(rec.get('language_run'))),
            'expected_usd': None if reused else _expected_usd(run, pr, _lang_est(rec.get('language_run'))),
            'retry_usd': 0.0 if saved else _retry_usd(run),
            'no_model': nm,
            'check_usd': _rounded_up(chk),
            'ocr_lang_usd': _rounded_up(ol),
            **lost,
        }
    from lib import ocrlang

    run, att = parts['run'] or {}, parts['earlier_attempts'] or []
    saved = bool(run.get('response_from')) and not run.get('own_reply')
    pages, page_calls, pr = _page_money(parts['page_reads'])
    lr = parts['language_run']
    lang, lang_calls = _language_money(lr)
    pages, page_calls = pages + lang, page_calls + lang_calls
    pages, page_calls = pages + chk, page_calls + chk_calls
    ol, ol_calls = _check_money(ocrlang.exact(parts['ocr_lang_ai']))  # #211
    pages, page_calls = pages + ol, page_calls + ol_calls
    reused = saved and not pages
    decided = 0.0 if saved else _run_paid(run)
    this = decided + pages
    earlier = sum((a.get('cost_usd') or 0) for a in att)
    return {
        'usd': _rounded_up(this + earlier),
        'exact_usd': this + earlier,
        'earlier_usd': round(earlier, 6),
        'calls': _own_calls(run, 1 if decided else 0) + len(_paid_rows(att)) + page_calls,
        'per_page_usd': None,
        'reused': reused,
        'original_call': None,
        'finished': False,
        'estimate_usd': _estimate_usd(run, pr, _lang_est(lr)),
        'expected_usd': None if reused else _expected_usd(run, pr, _lang_est(lr)),
        'retry_usd': 0.0 if saved else _retry_usd(run),
        'no_model': run.get('no_model') or None,
        'check_usd': _rounded_up(chk),
        'ocr_lang_usd': _rounded_up(ol),
        **lost,
    }


NOT_ALL_READ = 'not including some charges in a damaged record'  # after every amount that is only a part of the cost
COST_NOT_KNOWN = 'not known (damaged record)'  # in place of an amount when no part of it can be read
NO_MODEL_WORDS = 'none (no AI request: a PDF edited by hand)'  # "AI Cost: …" for a run with no AI request at all
CHECK_WORDS = (
    "the AI's check of a hand edit; no AI request for the decisions"  # #100: a hand edit that was checked by the AI
)


def cost_words(a, so_far=False):
    """The words after "AI Cost:" or "Total Cost:", one source for the run page, the batch page and the terminal. a: {usd,
    earlier_usd, retry_usd, expected_usd, estimate_usd, unreadable}. "Max Estimated Cost" describes what was shown before sending, so when
    a previous attempt or a doubled retry was paid for the total is shown as an addition and says what the maximum leaves out."""
    words = _cost_words(a, so_far)
    return f'{words}, {NOT_ALL_READ}' if a.get('unreadable') else words


def _cost_words(a, so_far):
    total = round(a.get('usd') or 0, 2)
    retry = min(round(a.get('retry_usd') or 0, 2), total)
    prev = min(
        round(a.get('earlier_usd') or 0, 2), round(total - retry, 2)
    )  # never a part larger than the whole, so none is negative
    ceiling, exp = a.get('estimate_usd'), a.get('expected_usd')
    amount = f'${total:.2f}' + (' so far' if so_far else '')
    if prev or retry:
        new = round(total - prev - retry, 2)  # nothing spent yet by this send (a batch sent again): no "$0.00 +"
        parts = (
            ([f'${new:.2f}'] if new else [])
            + ([f'${prev:.2f} for previous attempts'] if prev else [])
            + ([f'${retry:.2f} to retry an answer that was cut off'] if retry else [])
        )
        s = f'{amount} ({" + ".join(parts)})'
        if retry and not prev and exp is not None:
            s += f' · Expected: ${exp:.2f}'
        left_out = ' or '.join((['previous attempts'] if prev else []) + (['the retry'] if retry else []))
        return s + (f' · Max Estimated Cost: ${ceiling:.2f}, not including {left_out}' if ceiling else '')
    shown = ([f'expected ${exp:.2f}'] if exp is not None else []) + (
        [f'max estimated ${ceiling:.2f}'] if ceiling else []
    )
    return amount + (f' ({", ".join(shown)})' if shown else '')


def after_line(R):
    """The terminal's line after a run, in the run page's words."""
    a = actual(R)
    if a.get('unreadable'):
        return 'AI Cost: ' + cost_words(a)
    if a.get('no_model') and not a['usd']:
        return 'AI Cost: ' + NO_MODEL_WORDS
    if a.get('no_model') and a.get('check_usd'):
        return f'AI Cost: ${a["usd"]:.2f} ({CHECK_WORDS})'
    return 'AI Cost: none (a saved reply was used)' if a['reused'] else 'AI Cost: ' + cost_words(a)


TRASH_COSTS = 'trashed.json'  # in the batch's folder: its PDFs in the Trash and what each has cost
TRASH_NOT_KNOWN = "The AI cost of this batch's PDFs in the Trash isn't known: their cost record is damaged"


def _trash_entry(row: Any) -> bool:
    """Whether an entry of trashed.json says which PDF it is and what it has cost. cost_unreadable: true says that its amounts are only the part
    that could be read when it was moved."""
    return (
        isinstance(row, dict)
        and isinstance(row.get('name'), str)
        and is_cost(row.get('cost_usd'))
        and is_cost(row.get('not_known_usd', 0))
        and type(row.get('cost_unreadable', False)) is bool
    )


def trash_file_damaged(B: str) -> bool:
    """Whether the batch has a trashed.json that can't be read, or with an entry that can't."""
    path = os.path.join(B, TRASH_COSTS)
    if not os.path.lexists(path):
        return False
    data = _load(path)
    return not isinstance(data, list) or not all(_trash_entry(row) for row in data)


def trash_lists_kept(B: str) -> list[str]:
    """The damaged ones that were kept beside a new one (webapp/savedfiles.py). OSError when the batch's folder can't be looked into."""
    try:
        return sorted(name for name in os.listdir(B) if name.startswith(TRASH_COSTS + UNREADABLE))
    except (FileNotFoundError, NotADirectoryError):  # no folder yet
        return []


def trash_list_damaged(B: str) -> bool:
    """Whether the batch's list of what its PDFs in the Trash have cost can't be read, now or before."""
    try:
        return bool(trash_lists_kept(B)) or trash_file_damaged(B)
    except OSError:
        return True


def trash_costs_damaged(B: str) -> bool:
    """Whether what the batch's PDFs in the Trash have cost can't be read: that list, or the costs of one when it was moved. It counts toward the
    batch limit, so nothing of the batch is sent then."""
    return trash_list_damaged(B) or any(row.get('cost_unreadable') for row in still_trashed(B))


def batch_unreadable(B: str, rd: costread.Reader | None = None, each: Callable[[str], bool] | None = None) -> bool:
    """Whether a part of what the whole batch has cost can't be read: of a PDF in it, whatever its state, or of one in the Trash. Whoever would send
    something of the batch asks this first. each(R): unreadable(R), from a caller that remembers it."""
    return trash_costs_damaged(B) or any(each(R) if each else unreadable(R, rd) for R in pdf_folders(B))


def pdf_folders(B: str) -> list[str]:
    try:
        return sorted(e.path for e in os.scandir(B) if e.is_dir() and not e.name.startswith('.'))
    except OSError:  # no folder yet; or it can't be looked into: trash_costs_damaged() says so
        return []


def trash_shown(B: str) -> dict[str, Any]:
    """The batch's PDFs in the Trash, for whoever shows them: {n: how many, cost_usd: what can be read of their cost}, and, when not all of it can,
    unread: for how many it can't (None: that can't be told)."""
    rows = still_trashed(B)
    shown = {'n': len(rows), 'cost_usd': round(sum(row['cost_usd'] for row in rows), 6)}
    if not trash_costs_damaged(B):
        return shown
    data = _load(os.path.join(B, TRASH_COSTS))
    if not isinstance(data, list) or trash_lists_kept(B):
        return {**shown, 'unread': None}
    here = {os.path.basename(R) for R in pdf_folders(B)}
    lost = [x for x in data if not _trash_entry(x) and not (isinstance(x, dict) and x.get('name') in list(here))]
    return {**shown, 'n': len(rows) + len(lost), 'unread': len(lost) + sum(1 for x in rows if x.get('cost_unreadable'))}


def trash_line(B: str, counted: bool) -> str:
    """summary.md's line about the batch's PDFs in the Trash, '' without any. counted: whether the cost above it includes theirs."""
    shown = trash_shown(B)
    n, unread = shown['n'], shown.get('unread', 0)
    if not n:
        return '' if unread == 0 else TRASH_NOT_KNOWN
    moved = f'{n} PDF{"" if n == 1 else "s"} moved to the Trash'
    if unread == n and not shown['cost_usd']:
        return f'{moved} (AI cost {COST_NOT_KNOWN})'
    part = '; some of their cost records are damaged' if unread is None else ''
    if unread:
        part = f'; the cost record{" of 1 is" if unread == 1 else f"s of {unread} are"} damaged'
    return f'{moved} (AI cost ${shown["cost_usd"]:.3f}{part}), {"counted" if counted else "not counted"} above'


def still_trashed(B: str) -> list[dict[str, Any]]:
    """The entries of a batch's trashed.json whose PDF is still in the Trash. One dragged back has its folder here again, and that
    folder counts it; another folder of its name (`ino`, the folder that moved: kept since 2026-12-31) doesn't. The one filter behind the
    batch's spent money, its page and summary.md. An entry that can't be read is left out: whoever adds these up also asks
    trash_costs_damaged(), so what is missing is never taken for $0."""
    try:
        here = {e.name: e.inode() for e in os.scandir(B) if e.is_dir()}
    except OSError:
        here = {}
    data = _load(os.path.join(B, TRASH_COSTS))
    if not isinstance(data, list):
        return []
    return [
        x for x in data if _trash_entry(x) and (x['name'] not in here or x.get('ino') not in (None, here[x['name']]))
    ]


def batch_spent(B, rd=None, without=()):
    """What the whole batch has spent: every book folder in it, whatever its state (waiting for review, finished, stopped), and
    the PDFs moved to the Trash (their folders are gone; trashed.json keeps their cost). The one definition behind the batch
    limit, the page's "Total Cost" and batch_api.sh's check. {usd, earlier_usd, retry_usd, trashed_usd}. usd is rounded up
    once, after adding up what was paid, so nothing is lost for each PDF. rd: a page's JSON reader (path → data or None), so each record is
    read once per page (#93). unreadable is there, and True, when a part of the cost can't be read, of a PDF in the batch or in the Trash: usd is
    then only the least it was. without: the names of PDFs in it that the caller counts itself (webapp/sharedmoney.py)."""
    usd = earlier = retry = 0.0
    lost = trash_costs_damaged(B)
    for R in pdf_folders(B):
        if os.path.basename(R) in without:
            continue
        a = actual(R, rd(os.path.join(R, 'record.json'))) if rd else actual(R)
        lost = lost or 'unreadable' in a
        usd += a['exact_usd']
        earlier += a['earlier_usd']
        retry += a['retry_usd']
    trashed = sum((x.get('cost_usd') or 0) for x in still_trashed(B))
    return {
        'usd': _rounded_up(usd + trashed),
        'earlier_usd': round(earlier, 6),
        'retry_usd': round(retry, 6),
        'trashed_usd': round(trashed, 6),
        **({'unreadable': True} if lost else {}),
    }


def shown_words(B, shown, so_far=False, rd=None):
    """The batch's total, in the page's words. shown: what was agreed before this send ({ceiling_usd, expected_usd, spent_usd, retry_usd}).
    rd: as batch_spent()."""
    sp = batch_spent(B, rd)
    return cost_words(
        {
            **sp,
            'earlier_usd': shown.get('spent_usd') or 0,
            'retry_usd': max(0, sp['retry_usd'] - (shown.get('retry_usd') or 0)),
            'expected_usd': shown.get('expected_usd'),
            'estimate_usd': shown.get('ceiling_usd'),
        },
        so_far=so_far,
    )


def progress_words(B, name):
    """What batch_api.sh prints after each PDF: its cost and the batch's running total."""
    shown = _load(os.path.join(B, '.shown.json')) or {}
    a = actual(os.path.join(B, name))
    part = f', {NOT_ALL_READ}' if a.get('unreadable') else ''
    return f' · AI Cost: ${a["usd"]:.2f}{part} · Total Cost: {shown_words(B, shown, so_far=True)}'


def retry_env(L):
    """The limits a doubled figure-request retry may use: the person's real ones, for that retry only. The first send of every
    request stays bound to the estimate shown (MAX_USD, BOOK_MAX_USD)."""
    return {'FIGURE_RETRY_MAX_USD': f'{L["per_call_usd"]:.2f}', 'FIGURE_RETRY_BOOK_MAX_USD': f'{L["per_book_usd"]:.2f}'}


WORDS = {2: 'two', 3: 'three', 4: 'four', 5: 'five', 6: 'six', 7: 'seven', 8: 'eight', 9: 'nine'}


def batch_advice(fit_n):
    """What a person can do about a batch over its limit. fit_n counts the smallest PDFs first, so the sentence says the smallest."""
    who = (
        ''
        if not fit_n
        else 'Only the smallest PDF in this batch'
        if fit_n == 1
        else f'Only the {WORDS.get(fit_n, fit_n)} smallest PDFs in this batch'
    )
    return 'You can also start a batch with fewer PDFs.' + (
        f' {who} would fit within the current limit.' if who else ''
    )  # after batch_over_words, which names who can raise the limit


def batch_over_words(total):
    """Why a batch over its limit is refused: the most it could cost (with what it already spent, and what earlier requests may
    have cost), the limit named, and the amount to set (over_limit_words). Or that what it has spent can't be read."""
    if total.get('unreadable'):
        from lib import damage

        return damage.batch_costs(total['folder']).text
    return over_limit_words(
        'per_batch', total['ceiling_usd'], total['limit_usd'], total['spent_usd'], total['not_known_usd']
    )


def batch(Rs, limit=None, limits=None, credit_read=None, folder=None, rd=None):
    """The books of a batch added up: the worst case of every book still to send (one with a complete saved reply adds
    nothing), what was spent so far, and whether spent + worst case fits the batch limit, and the worst case the credit.
    not_known_usd: what earlier requests may have cost beside that. It counts toward the batch limit, as in batch_api.sh's own
    check, and never as money spent. When a part of what was spent can't be read, it never fits (unreadable says so).
    folder: the batch's folder, so "spent" is the whole batch's (batch_spent), not only these books'. rd: as batch_spent()."""
    from lib import requestbudget  # here, because it reads the costs from this file

    L = limits or limits_of()
    lim = L['per_batch_usd'] if limit is None else limit
    books, ceiling, credit, per_call, blocked = [], 0.0, None, 0.0, []
    requests, per_book, pr_book, le_book = (
        0,
        None,
        None,
        None,
    )  # every AI request of the books to send, and the largest book's bounds (#63's shape, #49's page readings)
    local = 0  # #123: word forms decided by a printed reading, in books to send
    exp_usd, exp_n, exp_of, exp_seen, adds, exp_none = 0.0, 0, 0, False, [], set()
    for R in Rs:
        if os.path.isfile(os.path.join(R, 'record.json')) or (
            os.path.isfile(os.path.join(R, 'workorder.json')) and os.path.isfile(os.path.join(R, 'response.json'))
        ):
            books.append({'R': R, 'estimate': None, 'adds_usd': 0.0})
            continue
        e = estimate(R, limits=L, credit_read=credit_read)
        if e:
            # 115c: each book's language step is held to its worst case rounded up (own_language_bound), so the batch counts that
            # bound, as batch_api.sh's own check does; otherwise a batch this page agreed to could be refused there by cents
            lg = e.get('language') or {}
            up_ = round(round_up(lg['ceiling_usd']) - lg['ceiling_usd'], 4) if lg.get('ceiling_usd') else 0.0
            ceiling += e['ceiling_usd'] + up_
            per_call = max(per_call, e['per_call_ceiling_usd'])
            requests += e['requests']
            adds.append(e['ceiling_usd'] + up_)
            if e['bounds']['BOOK_MAX_USD'] is not None:
                per_book = max(per_book or 0, e['bounds']['BOOK_MAX_USD'])
            if e['bounds'].get('PAGE_READS_MAX_USD') is not None:
                pr_book = max(pr_book or 0, e['bounds']['PAGE_READS_MAX_USD'])
            if e['bounds'].get('LANGUAGE_MAX_USD') is not None:
                le_book = max(le_book or 0, e['bounds']['LANGUAGE_MAX_USD'])
            if not any((x or {}).get('kind') == 'language' for x in e.get('left_out') or []):
                local += e.get('language_local') or 0
            if e['credit_usd'] is not None:
                credit = e['credit_usd'] if credit is None else min(credit, e['credit_usd'])
            if e['blocked'] and e['blocked']['code'] not in ('credit', 'no_credit'):
                blocked.append((R, e['blocked']))
            x = e['expected']
            exp_of += 1
            if x is not None:
                exp_seen = True
            if isinstance(x, dict) and x.get('none'):
                exp_none.add(x['none'])
            if x is not None and x.get('usd') is not None:
                exp_usd += x['usd']
                exp_n += 1
        books.append({'R': R, 'estimate': e, 'adds_usd': round(e['ceiling_usd'] + up_, 4) if e else None})
    sp = (
        batch_spent(folder, rd)
        if folder
        else {
            'usd': _rounded_up(sum(actual(R)['exact_usd'] for R in Rs)),
            'retry_usd': round(sum(actual(R)['retry_usd'] for R in Rs), 6),
        }
    )
    spent = sp['usd']
    unknown = (
        requestbudget.batch_not_known(folder) if folder else _rounded_up(sum(requestbudget.not_known(R) for R in Rs))
    )
    could = _rounded_up(spent + unknown + ceiling)
    room, fit_n = lim - spent - unknown, 0
    for c in sorted(adds):
        if c > room:
            break
        room -= c
        fit_n += 1
    costs_lost = bool(sp.get('unreadable')) or any(unreadable(R, rd) for R in Rs)
    # False: every PDF left goes on from its complete saved reply, free, so no limit or credit is in its way. One without an estimate may send
    sends = any(b['estimate'] or b['adds_usd'] is None for b in books)
    return {
        'schema': SCHEMA,
        'books': books,
        'ceiling_usd': round(ceiling, 4),
        'per_call_ceiling_usd': per_call,
        'expected': {
            'usd': round(exp_usd, 4) if exp_n else None,
            'books': exp_n,
            'of': exp_of,
            **(
                {'none': next(r for r in ('cut_off', 'too_few') if r in exp_none)}
                if not exp_n and exp_none & {'cut_off', 'too_few'}
                else {}
            ),
        }
        if exp_seen
        else None,
        'requests': requests,
        'spent_usd': spent,
        'not_known_usd': unknown,
        'retry_usd': sp['retry_usd'],
        'could_cost_usd': could,
        'fit_n': 0 if costs_lost else fit_n,
        **({'unreadable': True, 'folder': folder or os.path.dirname(Rs[0])} if costs_lost else {}),
        'credit_usd': credit,
        **credit_note(credit),
        'limit_usd': lim,
        'language_local': local,
        'sends': sends,
        'fits': {
            'batch': (could <= lim or not sends) and not costs_lost,
            'credit': None if credit is None else ceiling <= credit,
        },
        'blocked': blocked,
        'bounds': {
            'MAX_USD': bound(per_call, L['per_call_usd']) if per_call else None,
            'BATCH_MAX_USD': bound(could, lim),
            **({'BOOK_MAX_USD': per_book} if per_book is not None else {}),
            **({'PAGE_READS_MAX_USD': pr_book} if pr_book is not None else {}),
            **({'LANGUAGE_MAX_USD': le_book} if le_book is not None else {}),
        },
    }
