"""lib/savedreply.py: finishing a PDF from the AI's reply that is already saved in its run folder, when a part of what the PDF has cost can't be read.
Such a PDF sends nothing more (lib/costread.py), but a reply that is paid for and whole needs no AI request. The app and run_api.sh
(SAVED_REPLY_ONLY=1) ask here, so the page never offers what the script would refuse.

    why_not(R)      None when the saved reply is enough to go on, else the reason, in words for a person
    ready(R)        whether it is

    python3 -m lib.savedreply start <run folder>   exits with the reason and leaves the folder as it is; else every damaged file of costs is kept under
                                                   another name (costread.keep_all), before anything of the folder is written over

Enough means that no answer is missing: the reply itself, and the answers of the PDF's figure and additional requests, which are all in the work order
once they are merged. When run.json can't be read, nothing says whether such requests were planned, so the answer is no.
"""

import json
import os
import sys
from typing import Any

from lib import costread, figpasses, firstrequest

NAME = 'SAVED_REPLY_ONLY'
NO_REPLY = 'there is no saved reply from the AI'
_PARTS = {
    'source': dict,
    'estimate': dict,
    'usage': dict,
    'figure_passes': dict,
    'charge_not_known': dict,
    'original_call': dict,
    'first_request': dict,
    'passes': list,
    'response_from': str,
    'own_reply': bool,
}


def _there(R: str, name: str) -> bool:
    return costread.there(os.path.join(R, name))


def _run_why(run: Any) -> str | None:
    """Why run.json doesn't say that every AI request of the work order was answered and paid for here."""
    if not isinstance(run, dict) or any(
        run.get(key) is not None and not isinstance(run[key], kind) for key, kind in _PARTS.items()
    ):
        return "the run's own details can't be read"
    state = (run.get('figure_passes') or {}).get('state')
    # merged: the amount may have been left out since, when a review was applied (costread.keep_all)
    if (
        not (costread.was_paid(run) or state == 'merged')
        or run.get('response_from')
        and run.get('own_reply') is not True
    ):
        return "the saved reply isn't from this run's own AI request"
    if run.get('error'):
        return 'the last AI request ended with an error'
    if state != 'merged' and (state or (run.get('estimate') or {}).get('passes')):
        return 'some of its AI requests were not finished'
    return None


def _reply_why(R: str) -> str | None:
    try:
        with open(os.path.join(R, 'response.json'), encoding='utf-8') as file:
            reply = json.load(file)
        choice = reply['choices'][0]
        text, finish = figpasses.text_of(choice), choice.get('finish_reason')
    except FileNotFoundError:
        return NO_REPLY
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        return "the saved reply can't be read"
    if reply.get('error') or choice.get('error') or not text.strip():
        return 'the saved reply holds no answer'
    if finish in (None, 'length'):
        return 'the saved reply was cut off'
    try:
        order = firstrequest.read_order(text)[0]
    except (ValueError, RecursionError):
        order = None
    return None if order else 'the saved reply holds no work order that can be read'


def why_not(R: str) -> str | None:
    if _there(R, costread.RECORD):
        return 'the run is finished'
    if _there(R, 'workorder.ai.json'):
        return 'the run is waiting for its review'
    if not _there(R, 'run.json'):
        return NO_REPLY
    run = costread.load(os.path.join(R, 'run.json'))
    why = _run_why(run)
    if why:
        return why
    if (run.get('figure_passes') or {}).get('state') == 'merged':
        order = costread.load(os.path.join(R, 'workorder.json'))
        return None if order and isinstance(order, dict) else "the work order with every answer can't be read"
    return _reply_why(R)


def ready(R: str) -> bool:
    return why_not(R) is None


def main(args: list[str]) -> None:
    if len(args) != 2 or args[0] != 'start':
        sys.exit('usage: python3 -m lib.savedreply start <run folder>')
    R = args[1]
    why = why_not(R)
    if why:
        sys.exit(f"refused: {why}, so this PDF can't be finished from a saved reply. Nothing was sent or changed.")
    costread.keep_or_stop(R)


if __name__ == '__main__':
    main(sys.argv[1:])
