"""lib/requestbudget.py: what an AI request of the work order can cost at most, and whether the dollar limits have room for it (decide.py,
batch_api.sh, run_api.sh).

The limits (MAX_USD for one request, BOOK_MAX_USD for a PDF) hold for every model. They need a price: read_rates() takes it from OpenRouter's
list of models, and refuses a model whose price is missing or not fixed, since no limit could be checked against it. bounded() then holds OpenRouter to
that price.

The token counts are Claude's, compared with its bills. Other models count text and images in their own way, so their input is given more room
(OTHER_MARGIN), and what OpenRouter lists beside the two token prices (a fee for each request or image, dearer reasoning) is added. That is a
margin, not a proof. The answer is bounded for every model by the request's max_tokens.

The PDFs of a batch run at once, each in a process of its own, so each gets a part of what the batch limit and the credit leave before the
first one starts (shares()), and that part is its BOOK_MAX_USD. The parts together are never more than what is left, so no second try,
whenever it is sent, can pass either limit, and nothing has to be kept in step between the processes. A charge that is not known counts at
its worst case (not_known()), so a batch that is started again has it too.

    python3 -m lib.requestbudget share <batch folder> <name> [limit]   the PDF's part, never above limit (batch_api.sh)
    python3 -m lib.requestbudget later <run folder> [limit]            the limit for the steps after the work order, when it is another (run_api.sh)
    python3 -m lib.requestbudget default                               the limit per PDF when none is given
"""

import json
import math
import os
import sys
from dataclasses import dataclass
from typing import Any

from lib import aisend, costs

# Over 232 Sonnet calls (to 2026-11-02) the billed input ran from 14% under the estimate to 14.4% over it, and every call was billed exactly at the
# listed prices (no cache or other items). The output can't pass max_tokens (reasoning included), so a call costs more than its worst case only if
# its input runs more than 25% over the estimate.
CLAUDE_MARGIN = 1.25
OTHER_MARGIN = 2.0  # not measured: no such model has been used for the work order
TOKEN_PRICE_MOST = 1e-4  # $100 per million tokens: a higher price for an image is the price of a whole one
ASSUMED = {'prompt': 3e-6, 'completion': 15e-6}  # for an estimate made offline: Sonnet's list price


class NoPrice(ValueError):
    """The model has no price that a limit could be checked against. Its text says why."""


def is_claude(model: str) -> bool:
    return model.startswith('anthropic/')


def _amount(pricing: dict[str, Any], name: str) -> float | None:
    """One price of the list in dollars, or None when it is not there. NoPrice when it is no amount: OpenRouter lists -1 where the price depends on
    the model that a request is passed on to."""
    value = pricing.get(name)
    if value is None or value == '':
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        amount = math.nan
    if isinstance(value, bool) or not math.isfinite(amount) or amount < 0:
        raise NoPrice(f'its {name} price is not a fixed amount ({value})')
    return amount


@dataclass(frozen=True)
class Rates:
    """What a model costs, in dollars: for each token in and out, and for each request and each image."""

    prompt: float
    completion: float
    request: float = 0.0
    image: float = 0.0
    margin: float = CLAUDE_MARGIN

    def worst(self, tokens: float, max_tokens: int, images: int = 0) -> float:
        """The most that one request can cost. tokens: the estimate of its input, images included."""
        return tokens * self.prompt * self.margin + max_tokens * self.completion + self.request + images * self.image


def _highest(pricing: dict[str, Any], name: str) -> float | None:
    """The highest of a model's prices by this name: a model can cost more past a length (`overrides`)."""
    more = pricing.get('overrides')
    rows = [pricing, *(row for row in (more if isinstance(more, list) else []) if isinstance(row, dict))]
    return max((amount for row in rows if (amount := _amount(row, name)) is not None), default=None)


def read_rates(model: str, listing: dict[str, Any]) -> Rates:
    """The rates of a model as OpenRouter lists it (GET /models). NoPrice when a limit can't be checked against them."""
    pricing = listing.get('pricing')
    if not isinstance(pricing, dict):
        raise NoPrice('OpenRouter lists no price for it')
    claude = is_claude(model)
    read = _amount if claude else _highest
    prompt, completion = read(pricing, 'prompt'), read(pricing, 'completion')
    if prompt is None or completion is None:
        raise NoPrice('OpenRouter lists no price for it')
    if claude:
        return Rates(prompt, completion)
    image = _highest(pricing, 'image') or 0.0  # for each image, or for each token of one: only its size tells
    return Rates(
        max(prompt, image if image < TOKEN_PRICE_MOST else 0.0),
        max(completion, _highest(pricing, 'internal_reasoning') or 0.0),
        _highest(pricing, 'request') or 0.0,
        image,
        OTHER_MARGIN,
    )


def assumed_rates(model: str) -> Rates:
    return Rates(**ASSUMED, margin=CLAUDE_MARGIN if is_claude(model) else OTHER_MARGIN)


def bounded(body: dict[str, Any], rates: Rates) -> dict[str, Any]:
    """The request with the price it was worked out for as its limit: OpenRouter then passes it on to no dearer provider, and to none that ignores
    max_tokens. A Claude request stays as it is: its bills have always been the listed prices. max_price: dollars per million tokens, per request
    and per image."""
    if is_claude(body['model']):
        return body
    most = {
        'prompt': round(rates.prompt * 1e6, 6),
        'completion': round(rates.completion * 1e6, 6),
        'request': rates.request,
        'image': rates.image,
    }
    return {**body, 'provider': {**body['provider'], 'require_parameters': True, 'max_price': most}}


def counted(usage: dict[str, Any] | None, worst: float) -> float:
    """What a request that was answered counts toward the limits: its cost, or its worst case when the reply doesn't say."""
    cost = (usage or {}).get('cost_usd')
    return worst if cost is None else cost


def room_to_send_again(spent: float, worst: float, total: float, limit: float) -> bool:
    """Whether the first request may be sent a second time when it is not known what the first try cost. spent: what the PDF had spent before, charges
    that are not known included; worst: one try at most; total: everything this start still has to send, that request included. Both tries and
    the requests after them have to fit."""
    return round(spent + worst + total, 6) <= limit


def within_credit(limit: float, spent: float, credit: float | None) -> float:
    """The PDF's limit, or what it had spent before and the credit there was then, when that is less. credit None: it could not be checked."""
    return limit if credit is None else min(limit, spent + credit)


def count_unpriced(request: dict[str, Any], call: dict[str, Any], budget: Any = None) -> None:
    """A later request's answer that does not say what it cost counts at its worst case (lib/figpasses.py on_call)."""
    if (call.get('usage') or {}).get('cost_usd') is None:
        worst = request['retry_worst'] if call.get('doubled') else request['worst']
        call['worst_usd'] = aisend.rounded_up(worst)
        if budget:
            budget.charge(worst)


# ------------------------------------------------------------------ what a run folder holds
def _json(folder: str, name: str) -> Any:
    try:
        with open(os.path.join(folder, name), encoding='utf-8') as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: Any) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _worst_of(rows: list[dict[str, Any]]) -> float:
    return sum(row.get('worst_usd') or 0 for row in rows)


def _run_not_known(run: dict[str, Any]) -> float:
    """The part of a run's own requests that costs.book_spent() does not have: charges that are not known, and what a request still on its way
    had paid for its first try."""
    if run.get('response_from') and not run.get('own_reply'):
        return 0.0
    figures = _dict(run.get('figure_passes'))
    flying = _rows(figures.get('in_flight')) + _rows(figures.get('stopped_in_flight'))
    total = _worst_of(flying) + sum(row.get('paid_usd') or 0 for row in flying)
    passes = [row for row in _rows(run.get('passes')) if not _dict(row.get('usage')).get('reused')]
    if passes:  # the first request's row has its own (decide.py first_row)
        return total + sum(_worst_of(_rows(row.get('calls'))) for row in passes)
    return total + (_dict(run.get('charge_not_known')).get('worst_usd') or 0)


def not_known(folder: str) -> float:
    """Every charge of a run folder that is not known, at its worst case: what costs.actual() leaves out. What an unfinished request of the
    page readings or the language step had paid (paid_usd) is known, so costs.actual() has it, and it isn't counted here."""
    record = _json(folder, 'record.json')
    if isinstance(record, dict):
        run, earlier = record.get('run'), record.get('earlier_attempts')
        pages, language = record.get('page_reads'), record.get('language_run')
    else:
        run, earlier = _json(folder, 'run.json'), _json(folder, 'attempts.json')
        pages, language = _json(folder, 'page_reads_run.json'), _json(folder, 'language_run.json')
    steps = costs.not_known(pages, 'pages') + costs.not_known(language)
    return round(_worst_of(_rows(earlier)) + _run_not_known(_dict(run)) + steps, 6)


def batch_not_known(folder: str) -> float:
    """not_known() of every PDF of a batch, whatever its state, and of those moved to the Trash (trashed.json keeps it). What
    costs.batch_spent() leaves out."""
    try:
        with os.scandir(folder) as entries:
            here = sum(not_known(e.path) for e in entries if e.is_dir() and not e.name.startswith('.'))
    except OSError:  # no folder yet: nothing was sent
        return 0.0
    return round(here + sum(row.get('not_known_usd') or 0 for row in costs.still_trashed(folder)), 6)


def run_not_known(folder: str) -> float:
    """The part of not_known() that costs.book_spent() leaves out: that of the work order's requests in run.json."""
    return round(_run_not_known(_dict(_json(folder, 'run.json'))), 6)


def after_work_order(folder: str, limit: float) -> float:
    """The limit per PDF for the page readings and the language step. They count what the folder has spent themselves (costs.book_spent), without the
    charges of the work order's requests that are not known: those come off the limit here."""
    return round(max(0.0, limit - run_not_known(folder)), 6)


# ------------------------------------------------------------------ a batch
def shares(jobs: dict[str, tuple[float, float]], left: float, limit: float) -> dict[str, float]:
    """The limit of each PDF of a batch, which its requests, second tries included, are held to. jobs: {name: (what counts for it so far, the most
    that this start can cost without second tries)}; left: what the batch limit and the credit leave for this start; limit: the limit per PDF.
    Each gets its own maximum. What is over goes first, in turn, to those that it lets send everything a second time, then to all alike.
    The new money of all of them together is never more than `left`."""
    over = left - sum(most for _, most in jobs.values())
    out = {name: spent + most for name, (spent, most) in jobs.items()}
    for name, (_, most) in jobs.items():
        more = min(most, limit - out[name])
        if 0 < more <= over:
            out[name] += more
            over -= more
    each = max(over, 0.0) / max(len(jobs), 1)
    return {name: _down(min(limit, amount + each)) for name, amount in out.items()}


def _down(amount: float) -> float:
    """To a millionth of a dollar, never up. The amounts it is made of have no more places than that."""
    return math.floor(round(amount * 1e6, 3)) / 1e6


SHARES = '.limits.json'  # in the batch's folder, for this start only


def write_shares(folder: str, could: dict[str, float], left: float) -> None:
    """could: {name: the most that this start can cost for it}. The limit per PDF is the higher of the two that a PDF can have: a second try with twice
    the room may have one of its own (docs/options.md). batch_api.sh holds each to its own."""
    given = [os.environ.get(name) for name in ('BOOK_MAX_USD', 'FIGURE_RETRY_BOOK_MAX_USD')]
    limit = max(float(given[0] or costs.DEFAULT_LIMITS['per_book_usd']), float(given[1] or 0))
    jobs = {}
    for name, most in could.items():
        at = os.path.join(folder, name)
        jobs[name] = (costs.actual(at)['usd'] + not_known(at), most)
    with open(os.path.join(folder, SHARES), 'w', encoding='utf-8') as file:
        json.dump(shares(jobs, left, limit), file, indent=1)


def _words(amount: float) -> str:
    """0.6 -> 0.60, 0.612345 -> 0.612345"""
    whole, _, part = f'{amount:.6f}'.partition('.')
    return f'{whole}.{part.rstrip("0").ljust(2, "0")}'


def main(args: list[str]) -> None:
    if args == ['default']:
        print(_words(costs.DEFAULT_LIMITS['per_book_usd']))
        return
    what, folder, *rest = args
    limit = float(rest[-1] or costs.DEFAULT_LIMITS['per_book_usd'])
    if what == 'share':
        print(_words(_down(min(_dict(_json(folder, SHARES))[rest[0]], limit))))  # a PDF without a part is not sent
    elif (now := after_work_order(folder, limit)) < limit:
        print(_words(now))


if __name__ == '__main__':
    main(sys.argv[1:])
