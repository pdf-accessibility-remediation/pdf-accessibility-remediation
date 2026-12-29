"""cost_backtest.py: how good is the expected cost? Each past AI request is estimated by the rule the app uses (lib/costhistory.py
expected()), from requests made before it and never from its own book. No model, no network; run folders are never read.

    python3 tools/cost_backtest.py [--ledger PATH]

Two histories, reported apart:
  - a new computer: the committed seed alone (lib/cost_seed.json);
  - this computer: the seed and its local history (--ledger, else COST_HISTORY or RUNS_DIR's; nothing when there is none).

Every request is priced at its own model's listed price (PRICES); a model without one is counted apart. The room for the answer is the one the
request had when the history holds it (`max_tokens`, recorded since #227 by decide.py). Older rows, page readings and language requests don't hold
it: today's rule is used for them, and they are counted as "room not recorded". A request that was sent again as it was counts once (separate()).

For each kind it prints how many were in the shown range, how far off the figure was, which way, the dearest tenth, a figure in which every
book counts the same, and the past bills above their recomputed ceiling. tests/test_costs.py asserts on these.
"""

import argparse, collections, os, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import costhistory as H, costs as C

# $ per token, in and out: what these requests were billed at. A new model needs a line here before its requests are judged
PRICES = {
    'anthropic/claude-sonnet-5.5': (2e-6, 10e-6),
    'anthropic/claude-sonnet-5.6': (2e-6, 10e-6),
    'anthropic/claude-opus-5.5': (4e-6, 20e-6),
    'google/gemini-3.8-flash': (0.825e-6, 4.125e-6),
}
KINDS = (
    ('workorder', 'work orders'),
    ('figure', 'figure requests'),
    ('additional', 'additional requests'),
    ('language', 'language requests'),
    ('page', 'page readings'),
)
PAGE_ROOM = 8000  # read_pages.py's --max-tokens
INPUT_MARGIN = 1.25  # the ceiling lets the input be this much over its estimate (decide.py)


def separate(rows):
    """The rows in date order, a request that was sent again as it was (same book, prompt, size) kept once, as its first call. Pages of one book can
    have the same size, so a page reading counts as repeated only when the history names its page. A PDF's language requests are sent together
    and carry one time: two of the same size at one time are two requests, and only a later run's are the same ones again."""
    out, seen, at = [], set(), collections.Counter()
    for r in sorted(rows, key=lambda r: r['date']):
        k = (
            r['kind'],
            r['model'],
            r.get('prompt'),
            r['book'],
            r['input_est'],
            r.get('images') or 0,
            r.get('forms') or 0,
        )
        if r['kind'] == 'page':
            k += (str(r['pass']),) if r.get('pass') else H._call_key(r)
        if r['kind'] == 'language':
            at[k, r['date']] += 1
            k += (at[k, r['date']],)
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def room(r):
    """(the most tokens this request's answer could have, whether the history holds it)"""
    if isinstance(r.get('max_tokens'), int) and r['max_tokens'] > 0:
        return r['max_tokens'], True
    if r['kind'] == 'page':
        return PAGE_ROOM, False
    if r['kind'] == 'additional':
        return C.allowance('additional'), False
    return C.allowance(
        r['kind'], r.get('forms') or 0, **({'rows': r['rows']} if r['kind'] == 'workorder' and r.get('rows') else {})
    ), False


def bill(r):
    p = PRICES[r['model']]
    return r['input_billed'] * p[0] + r['output'] * p[1]


def top(r):
    p = PRICES[r['model']]
    return r['input_est'] * p[0] * INPUT_MARGIN + room(r)[0] * p[1]


def _estimate(r, history):
    """One request's figure as the app would have shown it, or None when it had none. Page readings name their prompt (read_pages.py)."""
    p = PRICES[r['model']]
    x = H.expected(
        [
            {
                'kind': r['kind'],
                'input_est': r['input_est'],
                'max_tokens': room(r)[0],
                **({'prompt': r.get('prompt')} if r['kind'] == 'page' else {}),
            }
        ],
        r['model'],
        *p,
        ceiling=top(r),
        history=history,
    )
    if not x.get('usd'):
        return None
    return {
        'row': r,
        'expected': x['usd'],
        'low': x['low'],
        'high': x['high'],
        'actual': bill(r),
        'beyond': bool(x.get('beyond')),
        'earlier_model': bool(x.get('earlier_model')),
        'recorded': room(r)[1],
    }


def judged(rows, kind):
    return [r for r in separate(rows) if r['kind'] == kind and r['model'] in PRICES]


def forward(rows=None, kind='workorder', history=None):
    """[{row, expected, low, high, actual, beyond, earlier_model, recorded}] per request of a kind that had a figure. history: what it may learn from (default:
    the rows themselves), always only what was made before it, of other books."""
    rows = H.seed_rows() if rows is None else rows
    of = [t for t in (rows if history is None else history) if t['kind'] == kind]
    return [
        x
        for r in judged(rows, kind)
        if (x := _estimate(r, [t for t in of if t['date'] < r['date'] and t['book'] != r['book']]))
    ]


def held_out(rows=None, kind='figure'):
    """Each book held out in turn and estimated from all others, later ones too. Not what a person saw: for a kind with few books."""
    rows = H.seed_rows() if rows is None else rows
    of = [t for t in rows if t['kind'] == kind]
    return [x for r in judged(rows, kind) if (x := _estimate(r, [t for t in of if t['book'] != r['book']]))]


def bills_above_ceiling(rows=None):
    """Past requests billed above the ceiling: the input estimate × 1.25, and the room its answer had (room())."""
    return [r for r in (H.seed_rows() if rows is None else rows) if r['model'] in PRICES and bill(r) > top(r)]


def rate(F, test):
    return sum(1 for x in F if test(x)) / len(F) if F else 0.0


def inside(x):
    return x['low'] <= x['actual'] <= x['high']


def ratio(x):
    return x['actual'] / x['expected']


def off(x):
    return (
        abs(x['expected'] - x['actual']) / x['actual']
    )  # how far the figure was from the bill, as a share of the bill


def within(d):
    return lambda x: abs(ratio(x) - 1) <= d


def newest(F):
    return list({x['row']['book']: x for x in F}.values())


def dearest(F):
    return sorted(F, key=lambda x: -x['actual'])[: max(1, round(len(F) / 10))] if F else []


def by_book(F):
    """How far off the figure typically was, every book counting the same: the median over the books of each book's median."""
    d = collections.defaultdict(list)
    for x in F:
        d[x['row']['book']].append(off(x))
    return H._median([H._median(v) for v in d.values()]) if d else None


def lines(F, n, name):
    """The report's lines for one kind. n: how many separate requests there are, with and without a figure."""
    if not F:
        return [f'{name}: none of {n} could be estimated (too few requests before them)']
    T = dearest(F)
    over = [x for x in F if ratio(x) > 1]
    big = [x for x in F if x['beyond']]
    old = sum(1 for x in F if x['earlier_model'])
    out = [
        f'{name}: {len(F)} of {n} had a figure, from {len({x["row"]["book"] for x in F})} books',
        f'  in the range: {sum(map(inside, F))}/{len(F)} ({rate(F, inside):.0%}) · newest per book: {rate(newest(F), inside):.0%} · within 25% of the figure: {rate(F, within(0.25)):.0%} · within 50%: {rate(F, within(0.5)):.0%}',
        f'  typical error: {H._median([off(x) for x in F]):.1%} of the bill · every book the same: {by_book(F):.1%}',
        f'  direction: {len(over)} of {len(F)} billed above the figure ({len(over) / len(F):.0%}), at worst {max(map(ratio, F)):.2f} times · median bill/figure {H._median([ratio(x) for x in F]):.2f} · all together {sum(x["actual"] for x in F) / sum(x["expected"] for x in F):.2f}',
        f'  the dearest tenth ({len(T)}): typical error {H._median([off(x) for x in T]):.1%} · {sum(1 for x in T if ratio(x) > 1)} above the figure · all together {sum(x["actual"] for x in T) / sum(x["expected"] for x in T):.2f}',
        f'  room for the answer: recorded for {sum(1 for x in F if x["recorded"])}, not recorded for {sum(1 for x in F if not x["recorded"])}',
    ]
    if big:
        out.append(
            f'  larger than any learned at the time: {len(big)}, in the range {rate(big, inside):.0%}, median bill/figure {H._median([ratio(x) for x in big]):.2f}'
        )
    if old:
        out.append(f"  figure from an earlier model's results: {old}")
    return out


def section(title, rows, history=None):
    print(title)
    for kind, name in KINDS:
        if n := len(judged(rows, kind)):
            print('\n'.join('  ' + l for l in lines(forward(rows, kind, history), n, name)))
    unpriced = [r for r in rows if r['model'] not in PRICES]
    if unpriced:
        print(
            f'  not judged, no price on record for the model: {len(unpriced)} ({", ".join(sorted({r["model"] for r in unpriced}))})'
        )
    print(
        f'  sent again as they were, counted once: {len(rows) - len(separate(rows))} · past bills above their ceiling: {len(bills_above_ceiling(rows))}'
    )


def report(ledger=None):
    seed = H.seed_rows()
    section(
        f"A NEW COMPUTER: {len(seed)} requests of the committed seed, each estimated from the seed's earlier requests of other books",
        seed,
    )
    G = held_out(seed)
    if G:
        print(
            '  figure requests, each book held out in turn, later books allowed (rosier than what a person saw):\n'
            + '\n'.join('  ' + l for l in lines(G, len(judged(seed, 'figure')), 'figure requests')[1:5])
        )
    both = H.rows(ledger) if ledger and os.path.exists(ledger) else []
    if not both:
        print('THIS COMPUTER: no local history')
        return
    known = {H._call_key(r) for r in seed}
    own = [r for r in both if H._call_key(r) not in known]
    section(
        f'THIS COMPUTER: {len(own)} requests only its own history holds, estimated from the seed and that history',
        own,
        both,
    )
    section('THE SAME REQUESTS, estimated from the seed alone', own, seed)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--ledger', default=H.ledger_path())
    report(ap.parse_args().ledger)
