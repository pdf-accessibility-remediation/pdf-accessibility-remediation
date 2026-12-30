"""lib/requestbudget.py: what an AI request of the work order can cost at most, and whether the dollar limits have room for it (decide.py).

The limits (MAX_USD for one request, BOOK_MAX_USD for a PDF) hold for every model. They need a price: read_rates() takes it from OpenRouter's
list of models, and refuses a model whose price is missing or not fixed, since no limit could be checked against it. bounded() then holds OpenRouter to
that price.

The token counts are Claude's, compared with its bills. Other models count text and images in their own way, so their input is given more room
(OTHER_MARGIN), and what OpenRouter lists beside the two token prices (a fee for each request or image, dearer reasoning) is added. That is a
margin, not a proof. The answer is bounded for every model by the request's max_tokens.
"""

import math
from dataclasses import dataclass
from typing import Any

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
