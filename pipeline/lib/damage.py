"""lib/damage.py: what a person reads about a damaged file, in one form for the app's pages, its refusals and the terminal. These runs cost money, so
each message says, in this order: which saved file is damaged and what is wrong with it, that the cause isn't known, what it means for the money, and
the next step that works. A file that is missing, or that an older version wrote, is never called damaged.

    Message                          heading, meaning, steps; .text for an error or the terminal, .card() for a page
    Refused                          a ValueError with a Message
    pdf_costs(R), batch_costs(B)     the saved cost record of a PDF, or of a batch's PDFs
    run_details(...), earlier_job()  the saved details of a run, or of the job a new one would be made from
    batch_runs(...)                  a batch that holds PDFs with damaged run details
    batch_details(...), batch_list(...), batch_file(...)      a batch's own details, its list of PDFs, and one PDF's file
    job(...)                         a job that may still be running (webapp/jobholds.py)
    file_reason(path)                what is wrong with a file that isn't the JSON it should be

Names in it are as a person knows them (a PDF's title), as plain text: a page escapes them. The terminal's messages give the folder too.
"""

import json
import os
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from lib import costread, costs, savedreply
from lib.staffwords import CHARGES, PAID_AGAIN, PERSISTS, REPORT

EMPTY = 'it is empty'
CUT = 'it is incomplete'
UNREADABLE = "it is incomplete or can't be read"
AMOUNT = "it holds an amount that isn't valid"
INVALID = "it holds information that isn't valid"
DIFFERENT = "it holds two amounts for the same AI request that don't match"
MISSING = 'required information is missing'
NOT_WHOLE = "required information is missing or isn't valid"
SEVERAL = 'more than one part of it is damaged'
AT_FINISH = 'a part of it was damaged when the run finished'
AT_MOVE = 'a part of it was damaged when the PDF was moved'
REASONS = (
    EMPTY,
    CUT,
    UNREADABLE,
    AMOUNT,
    INVALID,
    DIFFERENT,
    MISSING,
    SEVERAL,
    AT_FINISH,
)  # what a PDF's costs may keep (costs_reason)
CAUSE = "The app can't tell what caused this."
NOTHING = 'Nothing was started or changed.'
NEW_RUN = f'start a new run of this PDF from the home page. {PAID_AGAIN}'
CHARGED_AGAIN = 'A PDF that was already sent to the AI is charged again.'
NEW_BATCH = f'To continue, upload its PDFs again and start a new batch. {CHARGED_AGAIN} {PERSISTS}'
FINISH = 'Finish from the saved reply'  # the button, on a run's page and on a batch's
FREE = 'This is free: nothing is sent to the AI service.'

COSTS_HEADING = 'Cost Record Damaged'
RUN_HEADING = 'Run Details Unavailable'
BATCH_HEADING = 'Batch Details Unavailable'
JOB_HEADING = 'Job Details Unavailable'
MOST_NAMES = 5  # in one sentence


class Message(NamedTuple):
    heading: str
    meaning: str
    steps: str

    @property
    def text(self) -> str:
        return f'{self.meaning} {self.steps}'

    def card(self) -> dict[str, str]:
        """As the app's pages show it (webapp/panel.js failureCard, webapp/batch.js card)."""
        return {'heading': self.heading, 'meaning': self.meaning, 'todo': self.steps}


class Refused(ValueError):
    def __init__(self, message: Message) -> None:
        super().__init__(message.text)
        self.message = message


# ------------------------------------------------------------------ what is wrong with a file
def _ends_early(text: str, error: json.JSONDecodeError) -> bool:
    """Whether the text stops before its JSON is complete."""
    rest = text[error.pos :].strip()
    return (
        not rest or error.msg.startswith('Unterminated') or any(x.startswith(rest) for x in ('true', 'false', 'null'))
    )


def file_reason(path: str) -> str | None:
    """None when the file is JSON with something in it: what is wrong with that is the caller's to say."""
    try:
        with open(path, 'rb') as file:
            data = file.read()
    except OSError:
        return UNREADABLE
    if not data.strip():
        return EMPTY
    try:
        text = data.decode('utf-8')
        return MISSING if json.loads(text) is None else None
    except json.JSONDecodeError as error:
        return CUT if _ends_early(text, error) else UNREADABLE
    except (ValueError, RecursionError):
        return UNREADABLE


def _bad_amount(held: Any, good: Any, key: str = '') -> bool:
    """Whether what was left out of `held` to get `good` is an amount of money."""
    if held is good:
        return False
    if isinstance(held, dict) and isinstance(good, dict):
        return any(_bad_amount(value, good.get(name), str(name)) for name, value in held.items())
    if isinstance(held, list) and isinstance(good, list):
        return len(held) == len(good) and any(_bad_amount(a, b, key) for a, b in zip(held, good))
    return held != good and (key == 'cost' or key.endswith('_usd'))


def _one(reasons: Iterable[str]) -> str:
    found = list(dict.fromkeys(reasons))
    return found[0] if len(found) == 1 else SEVERAL


def _two_amounts(fault: costread.Fault) -> bool:
    """Whether it is the copy of a sound run.json that lib/savedreply.py kept beside the reply's, because the reply names another cost."""
    name, _, stamp = os.path.basename(fault.path).partition(costread.UNREADABLE)
    reply = os.path.join(os.path.dirname(fault.path), f'response.json{costread.UNREADABLE}{stamp}')
    return name == 'run.json' and bool(stamp) and fault.held == fault.good and os.path.isfile(reply)


def _fault_reason(fault: costread.Fault) -> str:
    if fault.held is None:
        return file_reason(fault.path) or INVALID
    if _two_amounts(fault):
        return DIFFERENT
    return AMOUNT if _bad_amount(fault.held, fault.good) else INVALID


def costs_reason(R: str) -> str | None:
    """What is wrong with a PDF's saved cost record, None when nothing is."""
    if not costread.unreadable(R):
        return None
    faults = costread.faults(R)
    return _one(_fault_reason(x) for x in faults) if faults else AT_FINISH


# ------------------------------------------------------------------ costs
def _spent(usd: float, where: str) -> str:
    amount = f'{usd:.2f}' if usd >= 0.005 else f'{usd:.4f}'
    if float(amount):
        return f"At least ${amount} was spent {where}, but the full amount isn't known"
    return f"The amount spent {where} isn't known"


def _money(usd: float, where: str, limit: str) -> str:
    return f"{_spent(usd, where)}, so {limit} can't be checked and no additional AI requests can be sent. {CHARGES}"


def pdf_costs(R: str, terminal: bool = False, finish: bool | None = None) -> Message:
    """finish: whether the PDF can be finished from its saved reply, where the PDF of the run is known too (webapp/savedrun.py)."""
    what = f'The saved cost record of this PDF is damaged: {costs_reason(R)}. {CAUSE}'
    money = _money(costs.actual(R)['usd'], 'on this PDF', 'its cost limit')
    ready = savedreply.ready(R) if finish is None else finish
    if terminal:
        free = (
            f'To finish it from its saved reply, at no cost, put {savedreply.NAME}=1 before the same command. '
            if ready
            else ''
        )
        steps = f'{free}To process it again, give it another run name, which is charged again if it uses the AI. {R} stays as it is.'
        return Message(COSTS_HEADING, f'{what} {money}', steps)
    free = (
        f'To finish this PDF from the AI\'s saved reply, select "{FINISH}". {FREE} Otherwise, '
        if ready
        else 'To continue, '
    )
    return Message(COSTS_HEADING, f'{what} {money}', f'{free}{NEW_RUN} {PERSISTS}')


def _listed(names: list[str]) -> str:
    more = len(names) - MOST_NAMES
    shown = names if more <= 0 else [*names[:MOST_NAMES], f'{more} more']
    return shown[0] if len(shown) == 1 else f'{", ".join(shown[:-1])} and {shown[-1]}'


def the_file(reason: str) -> str:
    """The reason beside a word in the plural ("the saved details … are damaged: the file is empty")."""
    return reason.replace('it ', 'the file ', 1) if reason.startswith('it ') else reason


def _are_damaged(kind: str, found: list[tuple[str, str]]) -> str:
    """kind: 'cost record' or 'run details'. found: each PDF as it is named, and what is wrong."""
    record = kind == 'cost record'
    if len(found) == 1:
        name, why = found[0]
        return f'The saved {kind} of {name} {f"is damaged: {why}" if record else f"are damaged: {the_file(why)}"}.'
    names = _listed([f'{name.removesuffix(",")} ({why})' for name, why in found])
    return f'The saved {kind}{"s" if record else ""} of {len(found)} PDFs are damaged: {names}.'


def _trash_damage(B: str) -> tuple[list[tuple[str, str]], str]:
    """The PDFs in the Trash whose cost record was damaged when they were moved, and what is wrong with the batch's own list of them."""
    pdfs = []
    for row in costs.still_trashed(B):
        if row.get('cost_unreadable'):
            why = row.get('cost_damage')
            pdfs.append(
                (f'"{row.get("pdf") or row["name"]}", which is in the Trash,', why if why in REASONS else AT_MOVE)
            )
    if not costs.trash_list_damaged(B):
        return pdfs, ''
    path = os.path.join(B, costs.TRASH_COSTS)
    kept = [os.path.join(B, name) for name in costs.trash_lists_kept(B)]
    why = _one((file_reason(x) or NOT_WHOLE) for x in ([path] if costs.trash_file_damaged(B) else []) + kept)
    return pdfs, why


def batch_costs(
    B: str, titles: Mapping[str, str] | None = None, free: Iterable[str] = (), terminal: bool = False
) -> Message:
    """titles: what the page calls each PDF, by its folder. free: the titles of those that can be finished from their saved reply."""
    names = titles or {}
    pdfs = [(R, why) for R in costs.pdf_folders(B) for why in [costs_reason(R)] if why]
    found = [(f'"{names.get(R) or os.path.basename(R)}"', why) for R, why in pdfs]
    trashed, trash_list = _trash_damage(B)
    said = [_are_damaged('cost record', found + trashed)] if found or trashed else []
    if trash_list:
        said.append(f"The saved cost record of this batch's PDFs in the Trash is damaged: {trash_list}.")
    money = _money(costs.batch_spent(B)['usd'], 'in this batch', 'the batch limit')
    meaning = f'{" ".join(said)} {CAUSE} {money}'
    if terminal:
        steps = f'To continue, run the remaining PDFs as a new batch, under another name. {CHARGED_AGAIN} {B} stays as it is.'
        return Message(COSTS_HEADING, meaning, steps)
    ready = [f'"{name}"' for name in free]
    first = f'To finish {_listed(ready)} from the AI\'s saved reply, select "{FINISH}". {FREE} ' if ready else ''
    steps = (
        f'{first}To continue with the remaining PDFs, select "New run of this PDF" in the "⋯" menu of each one, or upload them again and start a new '
        f'batch. {CHARGED_AGAIN} {PERSISTS}'
    )
    return Message(COSTS_HEADING, meaning, steps)


# ------------------------------------------------------------------ the details of a run
def run_details(R: str, reason: str, batch: bool = False, acted: bool = True) -> Message:
    """batch: a PDF of a batch. acted: the answer to something a person did, not what a page says on its own."""
    said = f'The saved details of this run are damaged: {the_file(reason)}. {CAUSE}'
    if costread.unreadable(R):
        said += f' {_spent(costs.actual(R)["usd"], "on this PDF")}. {CHARGES}'
    said += f' {NOTHING}' if acted else ' Nothing can be started, sent or shipped from here.'
    if batch:
        steps = f'To continue, move this PDF to the Trash on the batch page, then upload it again and start a new run. {PAID_AGAIN} {PERSISTS}'
    else:
        steps = f'To continue, {NEW_RUN} {PERSISTS}'
    return Message(RUN_HEADING, said, steps)


def earlier_job() -> Message:
    """Its command can't be used. An older version of the app may have written it, so it isn't called damaged."""
    said = f"The saved details of an earlier job of this PDF can't be used: {NOT_WHOLE}. {NOTHING}"
    return Message(JOB_HEADING, said, f'To continue, {NEW_RUN} {PERSISTS}')


def batch_runs(found: list[tuple[str, str]], others: bool = True) -> Message:
    """found: [(title, what is wrong)]. others: whether the batch has PDFs that can still be sent once these are gone."""
    quoted = [(f'"{name}"', why) for name, why in found]
    said = f'{_are_damaged("run details", quoted)} {CAUSE}'
    them = 'it' if len(found) == 1 else 'them'
    steps = (
        f'To continue, move {them} to the Trash, then start the batch again. {PERSISTS}'
        if others
        else f'To continue, move {them} to the Trash, then upload {them} again and start a new batch. {CHARGED_AGAIN} {PERSISTS}'
    )
    return Message(RUN_HEADING, f'{said} No AI requests can be sent for this batch.', steps)


# ------------------------------------------------------------------ a batch's own files
def batch_details(reason: str | None) -> Message:
    """reason None: the file is gone."""
    said = f'are damaged: {the_file(reason)}. {CAUSE}' if reason else 'are missing.'
    return Message(BATCH_HEADING, f'The saved details of this batch {said} {NOTHING}', NEW_BATCH)


def batch_list(reason: str | None = None, missing: bool = False) -> Message:
    """Neither: the list can be read, and names other PDFs than the batch's details."""
    if missing:
        said = "This batch's list of PDFs is missing."
    elif reason:
        said = f"This batch's list of PDFs is damaged: {reason}. {CAUSE}"
    else:
        said = f"This batch's saved details are damaged: they don't match its list of PDFs. {CAUSE}"
    return Message(BATCH_HEADING, f'{said} {NOTHING}', NEW_BATCH)


def batch_file(title: str, missing: bool) -> Message:
    said = 'is missing.' if missing else 'is not the one this batch was made with.'
    return Message(BATCH_HEADING, f'The PDF file of "{title}" {said} {NOTHING}', NEW_BATCH)


# ------------------------------------------------------------------ a job that may still be running
def job(reason: str, whose: str, sends: bool, acted: str = '') -> Message:
    """whose: 'batch', 'pdf', 'its batch' (a PDF whose batch has the job), or '' when the file doesn't say. sends: whether it can send AI requests,
    or that isn't known. acted: 'started', 'moved' or 'recovered' for the answer to something a person did, '' for what a page says on its own."""
    of = {
        'batch': "one of this batch's jobs",
        'pdf': "one of this PDF's jobs",
        'its batch': "a job of this PDF's batch",
    }.get(whose, 'a job')
    tell = ' or whether the job' if whose else ', which PDF the job is for, or whether it'
    said = f"The saved details of {of} are damaged: {the_file(reason)}. The app can't tell what caused this{tell} is still running."
    if sends:
        said += ' It may still be sending AI requests.'
    it = 'this batch' if whose == 'batch' else 'this PDF'
    said += {
        'started': f' {NOTHING}',
        'moved': ' Nothing was moved.',
        'recovered': ' Nothing can be recovered here for now.',
        '': f" For now, nothing can be started for {it}, and it can't be moved.",
    }[acted]
    if not whose:
        return Message(JOB_HEADING, said, f'Try again later. {PERSISTS}')
    if acted in ('moved', 'recovered'):
        return Message(JOB_HEADING, said, REPORT)
    if whose != 'batch':
        return Message(JOB_HEADING, said, f'To continue, {NEW_RUN} {PERSISTS}')
    steps = f'To continue, select "New run of this PDF" in the "⋯" menu of each PDF, or upload them again and start a new batch. {CHARGED_AGAIN} {PERSISTS}'
    return Message(JOB_HEADING, said, steps)
