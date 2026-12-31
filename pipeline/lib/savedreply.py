"""lib/savedreply.py: which AI answers saved in a run folder may be used again, and for which PDF.

1. Finishing a PDF from its saved reply when a part of what the PDF has cost can't be read. Such a PDF sends nothing more (lib/costread.py), but a
reply that is paid for and whole needs no AI request. The app and run_api.sh (SAVED_REPLY_ONLY=1) ask here, so the page never offers what the script
would refuse.

    why_not(R)      None when the saved reply is enough to go on, else the reason, in words for a person
    ready(R)        whether it is

Enough means that no answer is missing: the reply itself, and the answers of the PDF's figure and additional requests, which are all in the work order
once they are merged. When run.json can't be read, nothing says whether such requests were planned, so the answer is no.

2. Answers are used only for the PDF they were made for. They name its tags, pictures and words, so on another file they would change the wrong ones.
run_api.sh asks before it writes anything, however it was started, and again once it knows which file the steps work on.

    other_pdf(R, src, reply)     None when the folder's answers may be used for this original PDF, or a start would use none; else the reason
    other_input(R, pdf, reply)   the same for the file the steps work on (the copy that intake prepared, when there is one)

    python3 -m lib.savedreply start <run folder> <PDF> [input]    both checks for SAVED_REPLY_ONLY=1: exits with the reason and leaves the folder as it is;
                                                                  else every damaged file of costs is kept under another name (costread.keep_all), before
                                                                  anything of the folder is written over. input: the file the steps will work on, if known
    python3 -m lib.savedreply pdf <run folder> <PDF> [REPLY=]     other_pdf() for every other start
    python3 -m lib.savedreply input <run folder> <PDF> [REPLY=]   other_input()
"""

import hashlib
import json
import os
from pathlib import Path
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


# ------------------------------------------------------------------ the PDF that the answers were made for
def _part(details: Any, key: str) -> dict[str, Any]:
    part = details.get(key) if isinstance(details, dict) else None
    return part if isinstance(part, dict) else {}


def _hash(R: str, name: str, key: str = 'source') -> str | None:
    """The SHA-256 that a file of the folder gives for its `key`."""
    named = _part(costread.load(os.path.join(R, name)), key).get('sha256')
    return named if isinstance(named, str) and named else None


def _file_hash(path: str) -> str:
    with open(path, 'rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def _used_again(R: str, reply: str = '') -> bool:
    """Whether the next start of run_api.sh would use answers that are saved in the folder. reply: its REPLY=, which takes the place of the folder's
    own answers unless it is in the folder too. A start that asks the AI anew (after an estimate, or a reply that was cut off) uses none."""
    if _there(R, 'workorder.ai.json'):
        return True
    if reply:
        return Path(os.path.realpath(reply)).is_relative_to(os.path.realpath(R))
    run = costread.load(os.path.join(R, 'run.json'))
    if _part(run, 'figure_passes').get('state') in ('merged', 'calling'):
        return True
    if not _there(R, 'response.json'):
        return False
    if _there(R, 'workorder.json'):
        return True
    return (
        isinstance(run, dict)
        and costread.was_paid(run)
        and run.get('finish_reason') not in (None, 'length')
        and not (run.get('error') or run.get('response_from') or _part(run, 'estimate').get('passes'))
    )


def _made_for(R: str, reply: str = '') -> set[str]:
    """The SHA-256 of each file that the saved answers were made for, as they say themselves: what the AI was shown, so the copy that intake
    prepared when there is one. When they say nothing, the file that was audited."""
    stopped = _part(costread.load(reply + '.meta.json'), 'resume').get('source') if reply else None  # lib/resumepass.py
    if stopped:
        return {stopped}
    named = {_hash(R, name) for name in ('run.json', 'workorder.ai.json', 'workorder.json')} - {None}
    return named or {_hash(R, os.path.join('_audit', 'digest.json'))} - {None}


def _why_other(R: str, src: str, reply: str = '') -> str | None:
    mine, name = _file_hash(src), os.path.basename(src)
    original = _hash(R, os.path.join('_intake', 'intake.json'), 'original')
    if original:
        return None if original == mine else f"{name} is not the original this run's intake was made from"
    fits, edit = {mine}, os.path.join('_handedit', 'hand_edit.json')
    if (
        _hash(R, edit, 'edited') == mine
    ):  # brought back from an edit: the steps may work on its copy without the old alt texts
        fits.add(_hash(R, edit, 'input') or mine)
    if _made_for(R, reply) <= fits:  # or nothing is on record: main() says so
        return None
    return f"this run's AI work order was written for a different file than {name}"


def other_pdf(R: str, src: str, reply: str = '') -> str | None:
    """Why the answers saved in the folder can't be used for this original PDF, in words for a person, or None. None too when a start would use none."""
    return _why_other(R, src, reply) if _used_again(R, reply) else None


def other_input(R: str, pdf: str, reply: str = '') -> str | None:
    """The same for the file the steps work on: the original, or the copy that intake or an edit made of it."""
    if not _used_again(R, reply) or _made_for(R, reply) <= {_file_hash(pdf)}:
        return None
    return (
        "this run's AI work order was written for a different file: another copy of this PDF, made by OCR and tagging"
    )


def refuse(why: str, changed: str) -> None:
    """On standard output, as run_api.sh's own refusals are: the app reads the reason there (webapp/failures.py)."""
    print(
        f"refused: {why}. The AI's answers for one file are never used for another. {changed}\n"
        'To continue, start this run again with its own PDF and settings, or start a new run of this PDF. If the problem persists, report the issue '
        "to the app's developers."
    )
    sys.exit(1)


def main(args: list[str]) -> None:
    command, *rest = args or ['']
    if command not in ('start', 'pdf', 'input') or len(rest) not in (2, 3):
        sys.exit(
            'usage: python3 -m lib.savedreply start <run folder> <PDF> [input] | pdf|input <run folder> <PDF> [REPLY=]'
        )
    R, pdf, *more = rest
    if command == 'input':
        why = other_input(R, pdf, *more)
        if why:
            refuse(why, 'Nothing was sent or applied.')
        return
    if command == 'pdf':
        why = other_pdf(R, pdf, *more)
        if why:
            refuse(why, 'Nothing was sent or changed.')
        if _used_again(R, *more) and not _made_for(R, *more):  # a folder made by hand: every run has recorded its PDF
            print(
                "note: this run doesn't say which PDF its AI answers were made for, so that could not be checked",
                file=sys.stderr,
            )
        return
    why = why_not(R)
    if why:
        sys.exit(f"refused: {why}, so this PDF can't be finished from a saved reply. Nothing was sent or changed.")
    if not _made_for(R):
        refuse("this run doesn't say which PDF its AI answers were made for", 'Nothing was sent or changed.')
    why = _why_other(R, pdf) or (other_input(R, more[0]) if more and more[0] else None)
    if why:
        refuse(why, 'Nothing was sent or changed.')
    costread.keep_or_stop(R)


if __name__ == '__main__':
    main(sys.argv[1:])
