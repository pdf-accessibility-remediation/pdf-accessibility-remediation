"""lib/savedreply.py: which AI answers saved in a run folder may be used again, and for which PDF; and what the saved reply cost.

1. Finishing a PDF from its saved reply when a part of what the PDF has cost can't be read. Such a PDF sends nothing more (lib/costread.py), but a
reply that is paid for and whole needs no AI request. The app and run_api.sh (SAVED_REPLY_ONLY=1) ask here.

    why_not(R)      None when the saved reply is enough to go on, else the reason, in words for a person
    ready(R)        whether it is. It doesn't know which PDF the run would be started with: whoever offers this asks finish_other() too (2)

Enough means that no answer is missing: the reply itself, which must have ended by itself, and the answers of the PDF's figure and additional
requests, which are all in the work order once they are merged. When run.json can't be read, nothing says whether such requests were planned, so the
answer is no.

2. Answers are used only for the PDF they were made for. They name its tags, pictures and words, so on another file they would change the wrong ones.
run_api.sh asks before it writes anything, however it was started, and again once it knows which file the steps work on.

    other_pdf(R, src, reply)     None when the folder's answers may be used for this original PDF, or a start would use none; else the reason
    other_input(R, pdf, reply)   the same for the file the steps work on (the copy that intake prepared, when there is one)
    finish_other(R, src, given)  the same for finishing the PDF from its saved reply (1)
    original_of(R)               the SHA-256 of the original PDF that the run was started with, or None
    audited(R, sha, A)           whether the run's audit is of this original, or of the copy that intake or an edit made of it. A: the audit's folder,
                                 when it isn't the run's own

3. A run's own reply costs what the run was charged for it. The reply names that amount too, and reading it again never takes the place of the one on
record. When the two differ, nothing says which is right: both files are kept under another name, which makes the cost one that can't be read, so
nothing more is sent (lib/costread.py).

    charge(run, usage)      (run.usage as it stays, or None when run.json has no amount to keep; whether the reply names another amount)
    usage_of(run, usage)    run.usage for a reply that decide.py has just read
    keep_both(R)            keeps run.json and response.json when they differ

    python3 -m lib.savedreply start <run folder> <PDF> [input]    the checks for SAVED_REPLY_ONLY=1: exits with the reason and leaves the folder as it is;
                                                                  else every damaged file of costs is kept under another name (costread.keep_all), before
                                                                  anything of the folder is written over. input: the file the steps will work on, if known
    python3 -m lib.savedreply pdf <run folder> <PDF> [REPLY=]     other_pdf() for every other start
    python3 -m lib.savedreply input <run folder> <PDF> [REPLY=]   other_input()
    python3 -m lib.savedreply charge <run folder>                 exits with the refusal when the two amounts differ, once both files are kept
"""

import datetime
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any

from lib import aisend, booklist, costread, figpasses, firstrequest

NAME = 'SAVED_REPLY_ONLY'
NO_REPLY = 'there is no saved reply from the AI'
WHOLE = 'stop'  # the finish reason of an answer that ended by itself; every other one ("content_filter", "error", …) can be a part of an answer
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
    return _ended_why(run.get('finish_reason')) if state == 'merged' and 'finish_reason' in run else None


def _ended_why(finish: Any) -> str | None:
    if finish in (None, 'length'):
        return 'the saved reply was cut off'
    return None if finish == WHOLE else 'the saved reply is not complete'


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
    if why := _ended_why(finish):
        return why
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
DIGEST = os.path.join('_audit', 'digest.json')
INTAKE, EDIT = os.path.join('_intake', 'intake.json'), os.path.join('_handedit', 'hand_edit.json')
COPIES = (
    (INTAKE, 'original', 'result'),
    (EDIT, 'edited', 'input'),
)  # what each says of the PDF it got, and of the copy it made


def _part(details: Any, key: str) -> dict[str, Any]:
    part = details.get(key) if isinstance(details, dict) else None
    return part if isinstance(part, dict) else {}


def _hash(R: str, name: str, key: str = 'source') -> str | None:
    """The SHA-256 that a file of the folder gives for its `key`."""
    named = _part(costread.load(os.path.join(R, name)), key).get('sha256')
    return named if isinstance(named, str) and named else None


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
    return named or {_hash(R, DIGEST)} - {None}


def _why_other(R: str, src: str, reply: str = '') -> str | None:
    mine, name = booklist.content(src), os.path.basename(src)
    original = _hash(R, INTAKE, 'original')
    if original:
        return None if original == mine else f"{name} is not the original this run's intake was made from"
    fits = {mine}
    if (
        _hash(R, EDIT, 'edited') == mine
    ):  # brought back from an edit: the steps may work on its copy without the old alt texts
        fits.add(_hash(R, EDIT, 'input') or mine)
    if _made_for(R, reply) <= fits:  # or nothing is on record: main() says so
        return None
    return f"this run's AI work order was written for a different file than {name}"


def other_pdf(R: str, src: str, reply: str = '') -> str | None:
    """Why the answers saved in the folder can't be used for this original PDF, in words for a person, or None. None too when a start would use none."""
    return _why_other(R, src, reply) if _used_again(R, reply) else None


def other_input(R: str, pdf: str, reply: str = '') -> str | None:
    """The same for the file the steps work on: the original, or the copy that intake or an edit made of it."""
    if not _used_again(R, reply) or _made_for(R, reply) <= {booklist.content(pdf)}:
        return None
    return "this run's AI work order was written for a different file: another version of this PDF (before or after OCR and tagging)"


def finish_other(R: str, src: str, given: str = '') -> str | None:
    """other_pdf() for finishing a PDF from its saved reply (SAVED_REPLY_ONLY=1), which uses the reply whatever run.json says of it, so the folder has
    to say which PDF it is for. given: the file the steps will work on, if known."""
    if not _made_for(R):
        return "this run doesn't say which PDF its AI answers were made for"
    return _why_other(R, src) or (other_input(R, given) if given else None)


def original_of(R: str) -> str | None:
    """For the words of a refusal: a folder without an intake record may give the prepared copy that it worked on."""
    original = _hash(R, INTAKE, 'original') or _hash(R, EDIT, 'edited')
    return original or _hash(R, 'run.json') or _hash(R, DIGEST)


def audited(R: str, sha: str, A: str | None = None) -> bool:
    copies = {_hash(R, name, made) for name, first, made in COPIES if _hash(R, name, first) == sha}
    return (_hash(A, 'digest.json') if A else _hash(R, DIGEST)) in {sha, *copies} - {None}


# ------------------------------------------------------------------ what the reply cost
def _own(run: Any) -> bool:
    return (
        isinstance(run, dict)
        and costread.was_paid(run)
        and (not run.get('response_from') or bool(run.get('own_reply')))
    )


def charge(run: dict[str, Any], usage: Any) -> tuple[dict[str, Any] | None, bool]:
    """run: run.json of a request that was paid for here. usage: the saved reply's own."""
    kept = run.get('usage')
    if not isinstance(kept, dict) or not (kept.get('cost_usd') is None or costread.is_cost(kept['cost_usd'])):
        return None, False
    rows = run.get('passes')  # with later requests, run.usage has the sum of them all, and the reply is the first one's
    first = _part(rows[0], 'usage') if isinstance(rows, list) and rows else kept
    if first.get('reused'):  # the stopped run that paid for it has it on record
        return kept, False
    # an older version took `cost` alone where a provider's own account is billed too (costs.reply_cost)
    alone = {**usage, 'is_byok': False} if isinstance(usage, dict) else None
    named = [cost for cost in map(aisend.reported_cost, (usage, alone)) if costread.is_cost(cost)]
    return kept, bool(named) and first.get('cost_usd') not in named


def usage_of(own_run: dict[str, Any] | None, usage: Any) -> dict[str, Any]:
    """run.usage for a reply that was just read. own_run: run.json of the request that was paid for here, when it is this folder's own reply."""
    kept = charge(own_run, usage)[0] if own_run else None
    return kept or firstrequest.usage_of(usage if isinstance(usage, dict) else {})


def _differs(R: str) -> bool:
    run, reply = (costread.load(os.path.join(R, name)) for name in ('run.json', 'response.json'))
    if isinstance(run, dict) and run.get(
        'error'
    ):  # it brought no reply: response.json can be an earlier try's, which attempts.json has on record
        return False
    return _own(run) and isinstance(reply, dict) and charge(run, reply.get('usage'))[1]


def _usage_in(path: str) -> Any:
    reply = costread.load(path)
    return reply.get('usage') if isinstance(reply, dict) else None


def keep_both(R: str) -> None:
    """When the two amounts differ. Once: a reply that is read again later still differs."""
    names = ('run.json', 'response.json')
    kept = [os.path.join(R, x) for x in os.listdir(R) if x.startswith(names[1] + costread.UNREADABLE)]
    if not _differs(R) or any(_usage_in(copy) == _usage_in(os.path.join(R, names[1])) for copy in kept):
        return
    stamp = costread.UNREADABLE + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    copies = [os.path.join(R, name + stamp) for name in names]
    try:
        for name, copy in zip(names, copies):
            shutil.copy2(os.path.join(R, name), copy)
    except OSError as e:
        for copy in copies:
            Path(copy).unlink(missing_ok=True)
        sys.exit(
            f"refused: the saved reply names another cost than the run's record, and they can't be kept ({e.strerror}). Nothing was changed."
        )
    print(
        f"note: the saved reply names another cost than this run's record; both are kept as {' and '.join(map(os.path.basename, copies))}"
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
    if command == 'charge' and len(rest) == 1:
        if _differs(rest[0]):
            keep_both(rest[0])
            from lib import damage

            sys.exit(f'refused: {damage.pdf_costs(rest[0], terminal=True).text}')
        return
    if command not in ('start', 'pdf', 'input') or len(rest) not in (2, 3):
        sys.exit(
            'usage: python3 -m lib.savedreply start <run folder> <PDF> [input] | pdf|input <run folder> <PDF> [REPLY=] | charge <run folder>'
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
    why = finish_other(R, pdf, *more)
    if why:
        refuse(why, 'Nothing was sent or changed.')
    keep_both(R)
    costread.keep_or_stop(R)


if __name__ == '__main__':
    main(sys.argv[1:])
