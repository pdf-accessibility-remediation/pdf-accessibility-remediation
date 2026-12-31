"""lib/requestbudget.py: what an AI request of the work order can cost at most, and whether the dollar limits have room for it (decide.py,
batch_api.sh, run_api.sh).

The limits (MAX_USD for one request, BOOK_MAX_USD for a PDF) hold for every model. They need a price: read_rates() takes it from OpenRouter's
list of models, and refuses a model whose price is missing or not fixed, since no limit could be checked against it. bounded() then holds OpenRouter to
that price.

The token counts are Claude's, compared with its bills. Other models count text and images in their own way, so their input is given more room
(OTHER_MARGIN), and what OpenRouter lists beside the two token prices (a fee for each request or image, dearer reasoning) is added. That is a
margin, not a proof. The answer is bounded for every model by the request's max_tokens.

Every check against a limit is made in millionths of a dollar: what may be spent and what was paid are rounded up (rounded_up()), and what is
left is rounded down (rounded_down()). What was paid is added up first and rounded once (lib/costs.py). A figure with
fewer places is only for showing (shown()), never for a check.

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
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from lib import aisend, costread, costs

# Over 232 Sonnet calls (to 2026-11-02) the billed input ran from 14% under the estimate to 14.4% over it, and every call was billed exactly at the
# listed prices (no cache or other items). The output can't pass max_tokens (reasoning included), so a call costs more than its worst case only if
# its input runs more than 25% over the estimate.
CLAUDE_MARGIN = 1.25
OTHER_MARGIN = 2.0  # not measured: no such model has been used for the work order
TOKEN_PRICE_MOST = 1e-4  # $100 per million tokens: a higher price for an image is the price of a whole one
ASSUMED = {'prompt': 3e-6, 'completion': 15e-6}  # for an estimate made offline: Sonnet's list price


class NoPrice(ValueError):
    """The model has no price that a limit could be checked against. Its text says why."""


# ------------------------------------------------------------------ amounts
NOISE = 12  # decimal places: past them there is only what adding floats leaves behind (0.1 + 0.2 is a hair over 0.3)


def rounded_up(amount: float) -> float:
    """What may be spent, in millionths of a dollar and never less than it is: as the records keep it."""
    return aisend.rounded_up(round(amount, NOISE))


def rounded_down(amount: float) -> float:
    """What there is to spend, in millionths of a dollar and never more than it is."""
    exact = round(amount, NOISE)
    kept = round(exact, 6)
    return kept if kept <= exact else round(kept - 1e-6, 6)


def fits(amount: float, limit: float) -> bool:
    """Whether this much may be spent where `limit` is left."""
    return rounded_up(amount) <= rounded_down(limit)


def shown(amount: float) -> float:
    """The four places that an estimate shows, never less than the amount."""
    return math.ceil(round(amount * 1e4, 6)) / 1e4


def exact_worst(estimate: dict[str, Any]) -> float:
    """The most that a PDF's requests can cost, from run.json's estimate: the amount that the limits are checked against. An estimate from before
    it was kept has only the one that was shown."""
    exact = estimate.get('worst_case_exact_usd')
    return estimate['worst_case_total_usd'] if exact is None else exact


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
        """The most that one request can cost, rounded up. tokens: the estimate of its input, images included."""
        text = tokens * self.prompt * self.margin + max_tokens * self.completion
        return rounded_up(text + self.request + images * self.image)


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
    return fits(spent + worst + total, limit)


def within_credit(limit: float, spent: float, credit: float | None) -> float:
    """The PDF's limit, or what it had spent before and the credit there was then, when that is less. credit None: it could not be checked."""
    return limit if credit is None else min(limit, rounded_down(spent + rounded_down(credit)))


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
    if figures.get('in_flight') and not isinstance(figures['in_flight'], list):
        # an older run has the number of its one request there
        flying.append({'worst_usd': figures.get('in_flight_worst_usd'), 'paid_usd': figures.get('in_flight_paid_usd')})
    total = _worst_of(flying) + sum(row.get('paid_usd') or 0 for row in flying)
    passes = [row for row in _rows(run.get('passes')) if not _dict(row.get('usage')).get('reused')]
    if passes:  # the first request's row has its own (decide.py first_row)
        return total + sum(_worst_of(_rows(row.get('calls'))) for row in passes)
    return total + (_dict(run.get('charge_not_known')).get('worst_usd') or 0)


def not_known(folder: str) -> float:
    """Every charge of a run folder that is not known, at its worst case: what costs.actual() leaves out. What an unfinished request of the
    page readings or the language step had paid (paid_usd) is known, so costs.actual() has it, and it isn't counted here. One that can't be read isn't
    either: whoever checks a limit also asks costs.unreadable()."""
    parts = costread.read(folder).parts
    steps = costs.not_known(parts['page_reads'], 'pages') + costs.not_known(parts['language_run'])
    return rounded_up(_worst_of(_rows(parts['earlier_attempts'])) + _run_not_known(_dict(parts['run'])) + steps)


def batch_not_known(folder: str, without: Iterable[str] = ()) -> float:
    """not_known() of every PDF of a batch, whatever its state, and of those moved to the Trash (trashed.json keeps it). What
    costs.batch_spent() leaves out. without: as there."""
    try:
        with os.scandir(folder) as entries:
            places = [e for e in entries if e.is_dir() and not e.name.startswith('.') and e.name not in without]
            here = sum(not_known(e.path) for e in places)
    except OSError:  # no folder yet: nothing was sent
        return 0.0
    return rounded_up(here + sum(row.get('not_known_usd') or 0 for row in costs.still_trashed(folder)))


def run_not_known(folder: str) -> float:
    """The part of not_known() that costs.book_spent() leaves out: that of the work order's requests in run.json."""
    return rounded_up(_run_not_known(_dict(costread.working(folder)['run'])))


def after_work_order(folder: str, limit: float) -> float:
    """The limit per PDF for the page readings and the language step. They count what the folder has spent themselves (costs.book_spent), without the
    charges of the work order's requests that are not known: those come off the limit here."""
    return rounded_down(max(0.0, limit - run_not_known(folder)))


# ------------------------------------------------------------------ a batch
def shares(jobs: dict[str, tuple[float, float]], left: float, limit: float) -> dict[str, float]:
    """The limit of each PDF of a batch, which its requests, second tries included, are held to. jobs: {name: (what counts for it so far, the most
    that this start can cost without second tries)}; left: what the batch limit and the credit leave for this start; limit: the limit per PDF.
    Each gets its own maximum. What is over goes first, in turn, to those that it lets send everything a second time, then to all alike.
    The new money of all of them together is never more than `left`."""
    over = rounded_down(left - sum(most for _, most in jobs.values()))
    out = {name: spent + most for name, (spent, most) in jobs.items()}
    for name, (_, most) in jobs.items():
        more = min(most, limit - out[name])
        if 0 < more <= over:
            out[name] += more
            over = rounded_down(over - more)
    each = max(over, 0.0) / max(len(jobs), 1)
    return {name: rounded_down(min(limit, amount + each)) for name, amount in out.items()}


SHARES = '.limits.json'  # in the batch's folder, for this start only


def _known(folder: str) -> float:
    """What counts for a PDF so far, as costs.batch_spent() and batch_not_known() add it up."""
    return rounded_up(costs.actual(folder)['exact_usd'] + not_known(folder))


def _counted(folder: str) -> float:
    """The same as decide.py counts it (its estimate has it), which can be some millionths more: it adds up what each step has spent, each
    rounded up. With the lower amount, a part that is exactly what the PDF needs would be too small for it."""
    before = _dict(_dict(_json(folder, 'run.json')).get('estimate')).get('spent_before_usd')
    return max(_known(folder), before if costread.is_cost(before) else 0)


def rounding(folder: str, names: Iterable[str]) -> float:
    """How much more the PDFs of this start count for themselves than the batch's sums have for them. It comes off what the batch has left, so
    that their parts together stay within it."""
    places = [os.path.join(folder, name) for name in names]
    return rounded_up(sum(_counted(at) - _known(at) for at in places))


def write_shares(folder: str, could: dict[str, float], left: float) -> None:
    """could: {name: the most that this start can cost for it}. The limit per PDF is the higher of the two that a PDF can have: a second try with twice
    the room may have one of its own (docs/options.md). batch_api.sh holds each to its own."""
    given = [os.environ.get(name) for name in ('BOOK_MAX_USD', 'FIGURE_RETRY_BOOK_MAX_USD')]
    limit = max(float(given[0] or costs.DEFAULT_LIMITS['per_book_usd']), float(given[1] or 0))
    jobs = {name: (_counted(os.path.join(folder, name)), most) for name, most in could.items()}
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
        print(
            _words(rounded_down(min(_dict(_json(folder, SHARES))[rest[0]], limit)))
        )  # a PDF without a part is not sent
    elif (now := after_work_order(folder, limit)) < limit:
        print(_words(now))


if __name__ == '__main__':
    main(sys.argv[1:])
