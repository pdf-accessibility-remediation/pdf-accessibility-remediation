"""lib/firstrequest.py: sends the work order request, once more when the first try brought nothing that can be used, and reads its answer (decide.py).

A try that never went out costs nothing and is sent again. So is one that OpenRouter turned down for now (too many requests, 429, or a server
error, 5xx), after the same pause as the later requests (lib/aisend.py). A try that may have been charged (no reply in time, a reply that broke
off, an answer without a readable work order, an error with a cost) is sent again only when the PDF's limit has room for both tries and for every
request after them. Any other refusal (the key, the credit, the data policy, a bad request) and an answer that was cut off at its length are not
sent again. There are two tries at most.

The costs, so that each charge counts once also when the run stops in between:
- run.json has the reply that response.json holds, and while a try is on the way, its worst case (charge_not_known).
- attempts.json has the other try, written before the second one goes out. `attempt` tells run_api.sh's log_attempt that it is there already.
- run.json's first_request lists both tries. It is there only when the request was sent twice.
"""

import datetime
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from lib import aisend, costs, figpasses, resumepass

REPLY, LOST, UNSENT, REFUSED = 'reply', 'lost', 'unsent', 'refused'
NEVER_AGAIN = (
    'length',
    'content_filter',
    'error',
)  # how an answer ended when the same request would end so again, or gave its own reason
# said with every estimate, by decide.py and batch_api.sh: "Max Estimated Cost" counts one try
TWICE_NOTE = 'If the first AI request of a PDF fails, it can be sent once more. A second try can cost more than this estimate, but never more than the limit per PDF (BOOK_MAX_USD).'


@dataclass
class Try:
    """One try. kind: REPLY (resp is there; why: what is wrong with it), LOST (sent, its charge is not known), UNSENT, or REFUSED (code, error_text;
    why: only when it may go through a little later)."""

    kind: str
    why: str | None = None
    resp: dict[str, Any] | None = None
    code: int | None = None
    error_text: str = ''
    seconds: float = 0.0
    attempt: int = 1

    @property
    def usage(self) -> dict[str, Any]:
        """The tokens and the cost of the reply, as run.json has them."""
        given = (self.resp or {}).get('usage')
        return usage_of(given if isinstance(given, dict) else {})

    @property
    def answered(self) -> bool:
        return bool((self.resp or {}).get('choices'))

    @property
    def finish_reason(self) -> str | None:
        choices = (self.resp or {}).get('choices')
        return choices[0].get('finish_reason') if choices else None


@dataclass
class Sent:
    """What the tries came to: the one that counts, and what the other one cost (its worst case when that is not known)."""

    kept: Try
    other: Try | None = None
    other_usd: float = 0.0
    other_words: str = ''  # for a stop's message

    def finished(self) -> list[Try]:
        """The tries whose answer came to its own end, for the cost history."""
        tries = [one for one in (self.other, self.kept) if one is not None and one.finish_reason == 'stop']
        return sorted(tries, key=lambda one: one.attempt)


# ------------------------------------------------------------------ the answer
def usage_of(usage: dict[str, Any]) -> dict[str, Any]:
    """run.usage from OpenRouter's usage. The output tokens are split into reasoning and visible ones when it tells."""
    prompt, completion = usage.get('prompt_tokens'), usage.get('completion_tokens')
    out = {'prompt_tokens': prompt, 'completion_tokens': completion, 'cost_usd': costs.reply_cost(usage)}
    reasoning = (usage.get('completion_tokens_details') or {}).get('reasoning_tokens')
    if reasoning is not None and completion is not None:
        out.update(reasoning_tokens=reasoning, visible_tokens=completion - reasoning)
    return out


def _blocks(reply: str) -> list[tuple[int, int, str]]:
    """The JSON blocks of a reply: (start, end, text). They are found by their fences, not by their content, so a broken block is still seen as a
    block (and is never skipped over to reach an earlier one, or run together with the next)."""
    blocks = [
        (b.start(), b.end(), b.group(1).strip())
        for b in re.finditer(r'```[^\n`]*\n(.*?)```', reply, re.S)
        if b.group(1).lstrip().startswith('{')
    ]
    if blocks:  # an opening fence after the last closed block (a block left unclosed) is the final one
        end = blocks[-1][1]
        rest = re.search(r'```[^\n`]*\n(\s*\{.*)', reply[end:], re.S)
        return blocks + ([(end + rest.start(), len(reply), rest.group(1).strip())] if rest else [])
    whole = re.search(r'(\{.*\})', reply, re.S)  # no fences: the whole object
    return [(whole.start(), whole.end(), whole.group(1))] if whole else []


def _read(text: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        value = json.loads(text)
    except (ValueError, RecursionError) as error:
        return None, str(error)
    return (value, None) if isinstance(value, dict) else (None, 'not a JSON object')


def read_order(reply: str) -> tuple[dict[str, Any] | None, str | None, dict[str, Any] | None]:
    """(the work order or None, why it could not be read, run.json's reply_blocks when there is more than one block).

    One fenced JSON block is the normal reply. A model sometimes writes a work order, then a sentence such as "Correction: …" and a second, complete
    one: then the LAST block is used, as written (its final answer; never an earlier draft, never a merge). If the last block cannot be read there
    is no work order, even when an earlier one could be read."""
    blocks = _blocks(reply)
    read = [_read(text) for _, _, text in blocks]
    order, error = read[-1] if read else (None, 'no JSON object in the reply')
    if len(blocks) < 2:
        return order, error, None
    earlier = [value for value, _ in read[:-1] if value is not None]
    changed = None
    if earlier and order is not None:
        changed = sorted(k for k in set(earlier[-1]) | set(order) if earlier[-1].get(k) != order.get(k))
    return (
        order,
        error,
        {
            'count': len(blocks),
            'used': len(blocks) if order is not None else None,
            'readable': [why is None for _, why in read],
            'model_text_before_last': reply[blocks[-2][1] : blocks[-1][0]].strip()[:600],
            'keys_changed_from_previous': changed,
        },
    )


# ------------------------------------------------------------------ one try
def _for_now(code: Any) -> str | None:
    """Why OpenRouter turned a request down, when the same request may go through a little later; None for every other code."""
    if str(code) == '429':
        return 'OpenRouter 429, too many requests'
    return f'OpenRouter {code}, a server error' if re.fullmatch(r'5\d\d', str(code)) else None


def _error_reply(resp: dict[str, Any], error: dict[str, Any]) -> Try:
    """An error that OpenRouter sent inside a normal response."""
    why = _for_now(error.get('code'))
    return Try(REPLY, why, resp, code=int(error['code']) if why else None)


def _judged(resp: dict[str, Any]) -> Try:
    """A reply that arrived whole: what is wrong with it, if anything."""
    choices = resp.get('choices')
    first = choices[0] if isinstance(choices, list) and choices else None
    if not isinstance(first, dict) or not isinstance(first.get('message'), dict):
        resp.pop('choices', None)
        if resp.get('error'):  # OpenRouter can send an error (e.g. 429) inside a normal response
            return _error_reply(resp, resp['error'] if isinstance(resp['error'], dict) else {})
        if Try(REPLY, resp=resp).usage['cost_usd'] is None:
            return Try(LOST, 'the reply broke off or could not be read (it holds no answer)')
        return Try(REPLY, 'the reply holds no answer', resp)
    if failed := aisend.failed_reply(resp):
        return _error_reply(resp, failed)
    if first.get('finish_reason') in NEVER_AGAIN:
        return Try(REPLY, resp=resp)
    order, error, _ = read_order(figpasses.text_of(first))
    return Try(REPLY, None if order is not None else f'its answer has no readable work order ({error})', resp)


def _post(request: urllib.request.Request, timeout: float) -> Try:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as opened:
            resp = json.load(opened)
        if not isinstance(resp, dict):
            raise ValueError('not a reply')
    except urllib.error.HTTPError as error:  # before URLError, which it is a kind of
        try:
            text = error.read().decode('utf-8', 'replace')
        except (OSError, http.client.HTTPException):
            text = ''
        return Try(REFUSED, _for_now(error.code), code=error.code, error_text=text)
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as error:
        reason = getattr(error, 'reason', error)
        if isinstance(reason, TimeoutError):
            return Try(LOST, 'no reply in time')
        if isinstance(error, urllib.error.URLError):
            return Try(UNSENT, str(reason))
        return Try(LOST, f'the reply broke off or could not be read ({type(error).__name__})')
    return _judged(resp)


# ------------------------------------------------------------------ the tries and their costs
def _row(run: dict[str, Any], one: Try, worst: float) -> dict[str, Any] | None:
    """The try's row for attempts.json, or None when it cost nothing."""
    if one.kind in (UNSENT, REFUSED):
        return None
    cost = one.usage['cost_usd'] if one.kind == REPLY else None
    if one.kind == REPLY and not one.answered and cost is None:  # an error that OpenRouter reported, without a charge
        return None
    return {
        'started': run.get('started'),
        'pass': '1',
        'attempt': one.attempt,
        'cost_usd': cost,
        **({'worst_usd': round(worst, 4), 'stopped': True} if cost is None else {}),
        'finish_reason': one.finish_reason,
        'max_tokens': (run.get('estimate') or {}).get('max_tokens'),
        **({'usage': one.usage} if one.kind == REPLY else {}),
        'note': f'{one.why}; any charge is not known' if cost is None else one.why,
        'logged': datetime.datetime.now().isoformat(timespec='seconds'),
    }


def _write(folder: str, name: str, value: Any, indent: int = 1) -> None:
    resumepass.write_atomic(os.path.join(folder, name), json.dumps(value, ensure_ascii=False, indent=indent))


def _rows(folder: str) -> list[dict[str, Any]]:
    path = os.path.join(folder, 'attempts.json')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as file:
        return json.load(file)


def _outcome(one: Try, row: dict[str, Any] | None) -> dict[str, Any]:
    """One line of run.json's first_request."""
    return {
        'attempt': one.attempt,
        'outcome': one.kind if one.why or one.kind != REPLY else 'done',
        'seconds': one.seconds,
        **({'why': one.why} if one.why else {}),
        **({'code': one.code} if one.code else {}),
        **({key: row[key] for key in ('cost_usd', 'worst_usd') if key in row} if row else {}),
    }


def _on_the_way(folder: str, run: dict[str, Any], worst: float) -> None:
    """Until a reply says what it cost, the request counts at its worst case (run_api.sh log_attempt reads this, also after a stop)."""
    run['charge_not_known'] = {'worst_usd': round(worst, 4)}
    _write(folder, 'run.json', run)


def _try(
    request: urllib.request.Request, timeout: float, folder: str, run: dict[str, Any], worst: float, attempt: int
) -> Try:
    _on_the_way(folder, run, worst)
    start = time.time()
    one = _post(request, timeout)
    one.seconds, one.attempt = round(time.time() - start, 1), attempt
    return one


def _arrived(run: dict[str, Any], one: Try) -> None:
    if one.kind != LOST:
        run.pop('charge_not_known', None)


def _keep_first(folder: str, run: dict[str, Any], first: Try, second: dict[str, Any] | None) -> None:
    """The second try brought no reply, so the first one's stays this run's: paid for, and read again at no cost by the next command. The charges
    change places: the second try's goes into attempts.json, then the first one's into run.json, then its row leaves."""
    if second:
        _write(folder, 'attempts.json', [*_rows(folder), second])
    run.pop('charge_not_known', None)
    run['first_request']['attempt'] = 1
    run.update(usage=first.usage, seconds=first.seconds, finish_reason=first.finish_reason)
    _write(folder, 'response.json', first.resp)
    _write(folder, 'run.json', run)
    mine = ('1', 1, run.get('started'))
    left = [r for r in _rows(folder) if (r.get('pass'), r.get('attempt'), r.get('started')) != mine]
    if left:
        _write(folder, 'attempts.json', left)
    else:
        os.remove(os.path.join(folder, 'attempts.json'))


def _counts(row: dict[str, Any] | None) -> float:
    """What a try's row counts toward the limits."""
    return ((row.get('cost_usd') or 0) + (row.get('worst_usd') or 0)) if row else 0.0


def _cost_words(row: dict[str, Any] | None, which: str) -> str:
    if row is None:
        return ''
    if row['cost_usd'] is None:
        return f" It is not known whether the {which} try was charged: up to ${costs.up(row['worst_usd']):.2f} counts toward this PDF's limit."
    return f' The {which} try cost ${row["cost_usd"]:.4f}.'


def send(
    request: urllib.request.Request,
    timeout: float,
    folder: str,
    run: dict[str, Any],
    worst: float,
    room: bool,
    say: Callable[[str], None] = print,
) -> Sent:
    """Sends the request, and once more when that is safe. room: the PDF's limit has room for another try after one that may have been charged.
    run.json keeps charge_not_known only when the try that counts was LOST; the caller writes the rest of that try's outcome."""
    first = _try(request, timeout, folder, run, worst, 1)
    _arrived(run, first)
    if not first.why:
        return Sent(first)
    row = _row(run, first, worst)
    if row and not room:  # a try that cost nothing leaves the room that decide.py found for one
        say(f"  work order request: {first.why}; not sent again: the PDF's limit has no room for another try")
        return Sent(first)
    if row:
        _write(folder, 'attempts.json', [*_rows(folder), row])
    run.pop('charge_not_known', None)
    run['first_request'] = {'attempt': 2, 'tries': [_outcome(first, row)]}
    _write(folder, 'run.json', run)
    wait = aisend.pause(first.code)
    say(f'  work order request: {first.why}; sending it once more in {wait} s')
    time.sleep(wait)
    second = _try(request, timeout, folder, run, worst, 2)
    row_2 = _row(run, second, worst)
    run['first_request']['tries'].append(_outcome(second, row_2))
    if first.answered and not second.answered:
        _keep_first(folder, run, first, row_2)
        say(f'  work order request: the second try brought no reply either ({second.why or second.code or "an error"})')
        return Sent(first, second, _counts(row_2), _cost_words(row_2, 'second'))
    _arrived(run, second)
    return Sent(second, first, _counts(row), _cost_words(row, 'first'))
