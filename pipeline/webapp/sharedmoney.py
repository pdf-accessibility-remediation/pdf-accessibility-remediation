"""webapp/sharedmoney.py: the money that paid jobs share. Two jobs of one batch draw on its limit, and every paid job draws on the same credit. So
what the others may still spend counts before one more is queued, and again when its turn comes.

    recorded charges + reservations + what every waiting or running paid job may still spend + the new job's maximum  <=  the limit

    why_not(job, al, ...)       a Refusal while `job` doesn't fit beside the others, or None
    batch_room(job, others, limit)      what is left of its batch's limit
    credit_room(job, others, credit)    what is left of the credit
    at_start(job)               what its folder had cost when it started: jobs.tick() keeps it in the job
    sent_so_far(al)             what each running job has been charged, for a credit figure that is about to be read
    stale(al, credit)           whether a paid job was charged since the credit figure, by an amount that can't be told apart

Nothing is stored for a waiting job. Its amount is worked out from the job list each time, so it is free as soon as the job has ended, however it
ended. Whoever acts on the answer holds the jobs' lock (jobs.create, jobs.tick). A page may ask without it, for what it says before a click.

A running job counts as the higher of two sums: what its folder had cost at its start plus its maximum, and what the folder has cost by now. A
charge that was recorded already is in the first sum too, so it never counts twice, and one that is recorded while this reads is never missed.
"""

import datetime
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from lib import costs, requestbudget

from . import jobholds as JH
from . import runmeta as RM
from . import savedfiles as SF

Job = dict[str, Any]
UNREAD = (
    "The approved amount of an AI request that is waiting or running can't be read, so the app can't tell whether this one fits beside it. "
    'To continue, wait until it has finished, then reload the page.'
)
MOVED = (
    "Another job finished while the app was checking the credit, so the app couldn't confirm how much credit is left. Nothing was started. "
    'To continue, select the button again.'
)


@dataclass(frozen=True)
class Room:
    """What is left of a limit. used: what has been spent, and what earlier requests may have cost; held: what the other waiting and running jobs may
    still spend; others: how many they are."""

    limit: float
    used: float
    held: float
    others: int

    @property
    def left(self) -> float:
        return requestbudget.rounded_down(self.limit - self.used - self.held)

    def fits(self, most: float) -> bool:
        return requestbudget.fits(self.used + self.held + most, self.limit)

    def only_others(self, most: float) -> bool:
        """Whether it would fit once the others have ended, at no cost."""
        return bool(self.others) and not self.fits(most) and requestbudget.fits(self.used + most, self.limit)


@dataclass(frozen=True)
class Refusal:
    """words: for the person who asked; log: for the job's log, when its turn came (webapp/failures.py knows it); held: whether only the others are
    in the way; credit: whether it is the credit, not the batch's limit."""

    words: str
    log: str
    held: bool = False
    credit: bool = False


# ------------------------------------------------------------------ the jobs
def _sends(job: Job) -> bool:
    return any('AUTO' in (job.get(key) or {}) for key in ('env_set', 'env'))


def asked(kind: str, run: str, R: str, most: float | None, check: bool = False) -> Job:
    """The job that a click would make, as why_not() looks at it. check: the AI's check of a hand edit, or the requests after it."""
    job = {'id': '', 'kind': kind, 'run': run, 'dir': os.path.abspath(R), 'paid': True, 'env_set': {'AUTO': '1'}}
    return {**job, 'shown': {'max_usd': most}, 'check': check}


def draws(job: Job) -> bool:
    """Whether the job may be charged. One that runs may go on however damaged its file is, so it counts unless the file says that it is free: a job
    of the test mode, whose replies are saved ones, of a kind that never sends, or not a paid one, with settings that send nothing. An altered file
    says none of that: only the kind counts, which the file's name has too."""
    if SF.altered(job):
        return JH.may_send(job['id'], job)
    if job.get('test') is True or not JH.may_send(job['id'], job):
        return False
    return job.get('paid') is not False or _sends(job) or not isinstance(job.get('env'), dict)


def can_send(job: Job) -> bool:
    """Whether the job sends AI requests when it is started. Settings that can be read and lack AUTO send nothing: each script asks a person first."""
    return draws(job) and (_sends(job) or not isinstance(job.get('env'), dict))


def approved(job: Job) -> float | None:
    """The most that the job may spend, as it was approved. None when that can't be read, or its file was altered: a batch or a retry may spend more
    than its estimate says (ceiling_usd), so the estimate never stands in for their own maximum."""
    if SF.altered(job):
        return None
    shown = job.get('shown') or {}
    own = 'max_usd' in shown or job['kind'] in ('batch', 'ai-retry')
    amount = costs.amount(shown.get('max_usd' if own else 'ceiling_usd'))
    return None if amount is None or amount < 0 else float(amount)


def batch_of(run: str) -> str | None:
    parts = run.split('/')
    return '/'.join(parts[:2]) if parts[0] == 'batches' and len(parts) in (2, 3) else None


def _whole(job: Job) -> bool:
    return job['run'] == batch_of(job['run'])


def unfinished(al: Iterable[Job], alive: Callable[[Job], bool]) -> list[Job]:
    """The paid jobs that may still be charged. One that was marked interrupted by mistake may still be running (jobs.tick), and one with an altered
    file whatever it says."""
    return [
        j
        for j in al
        if draws(j)
        and (
            j['status'] in ('queued', 'running')
            or (SF.altered(j) and alive(j))
            or (j['status'] == 'interrupted' and j.get('exit') is None and j.get('pgid') and alive(j))
        )
    ]


def _time(text: Any) -> float | None:
    try:
        return datetime.datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


# ------------------------------------------------------------------ what a job has spent
def _folder(job: Job, without: Iterable[str] = ()) -> tuple[float, float]:
    """(what was charged, what counts toward a limit) for the job's folder. What isn't known is read first: a request that is answered in between is
    then in both, never in neither."""
    folder = job.get('dir')
    if not folder:
        return 0.0, 0.0
    if _whole(job):
        unknown = requestbudget.batch_not_known(folder, without)
        paid = costs.batch_spent(folder, without=without)['usd']
    else:
        unknown = requestbudget.not_known(folder)
        paid = costs.actual(folder)['exact_usd']
    return paid, paid + unknown


def at_start(job: Job) -> dict[str, float]:
    paid, counted = _folder(job)
    return {'paid_usd': requestbudget.rounded_up(paid), 'counted_usd': requestbudget.rounded_up(counted)}


def _start(job: Job, key: str) -> float | None:
    start = job.get('spent_at_start')
    return costs.amount(start.get(key)) if isinstance(start, dict) else None


def sent_so_far(al: Iterable[Job]) -> dict[str, float]:
    """{job: what it has been charged since it started}, for the running ones. Read before the credit is: a charge in between is then left off, and
    counts once too often rather than not at all."""
    out = {}
    for job in al:
        start = _start(job, 'paid_usd') if job['status'] == 'running' and draws(job) else None
        if start is not None:
            out[job['id']] = max(0.0, requestbudget.rounded_down(_folder(job)[0] - start))
    return out


# ------------------------------------------------------------------ a batch's limit
def batch_room(job: Job, others: list[Job], limit: float) -> Room | None:
    """What the batch that `job` belongs to has left. None when another job's amount can't be read. `others` may name jobs of other runs."""
    batch = batch_of(job['run'])
    folder = job['dir'] if _whole(job) else os.path.dirname(job['dir'])
    mine = [j for j in others if batch_of(j['run']) == batch]
    if any(approved(j) is None for j in mine):
        return None
    mine = [{**j, 'dir': folder if _whole(j) else os.path.join(folder, os.path.basename(j['run']))} for j in mine]
    running = [j for j in mine if j['status'] != 'queued']
    alone = [os.path.basename(j['dir']) for j in running if not _whole(j)]
    used = _folder({'run': batch, 'dir': folder}, alone)[1]
    held = sum(approved(j) or 0.0 for j in mine if j['status'] == 'queued')
    for j in running:
        now = _folder(j)[1]
        start = _start(j, 'counted_usd')
        most = (now if start is None else start) + (approved(j) or 0.0)
        used += 0.0 if _whole(j) else now  # the batch's own job: its folder is in the sum already
        held += max(0.0, most - now)
    return Room(limit, used, held, len(mine))


def _of_the_limit(room: Room) -> str:
    many = room.others > 1
    return (
        f'Up to ${costs.up(room.held):.2f} of the limit is held for '
        + (f'{room.others} other PDFs' if many else 'another PDF')
        + f' in this batch whose AI request{"s are" if many else " is"} waiting or running.'
    )


# ------------------------------------------------------------------ the credit
CREDIT_FILE = 'credit.json'  # in the jobs folder (webapp/spend.py check_credit)
CREDIT_FRESH = 600  # a credit read counts for 10 minutes


def saved_credit(J: str) -> dict[str, Any]:
    """The last credit read, as it was saved: {usd, why, at, t, sent, over}; or {} (none, or older than CREDIT_FRESH)."""
    d = SF.credit(RM.load(os.path.join(J, CREDIT_FILE)))
    return d if d and 0 <= time.time() - d['t'] <= CREDIT_FRESH else {}


def figure(usd: Any, t: float | None = None, sent: Any = None, over: Any = None) -> dict[str, Any] | None:
    """A credit figure as why_not() takes it: when it was read (t None: now), and sent_so_far() and just_over() of that moment."""
    if costs.amount(usd) is None:
        return None
    known = {k: v for k, v in sent.items() if costs.amount(v) is not None} if isinstance(sent, dict) else {}
    ended = [jid for jid in over if isinstance(jid, str)] if isinstance(over, list) else []
    return {'usd': float(usd), 't': time.time() if t is None else t, 'sent': known, 'over': ended}


def read_figure(d: dict[str, Any]) -> dict[str, Any] | None:
    """The figure of a credit read as it is saved (webapp/spend.py check_credit)."""
    return figure(d.get('usd'), d.get('t'), d.get('sent'), d.get('over'))


def last_credit(J: str) -> dict[str, Any] | None:
    return read_figure(saved_credit(J))


def _since(job: Job, credit: dict[str, Any]) -> bool:
    """Whether the job was charged, or may have been, after the credit figure was read, and has ended."""
    ended = _time(job.get('ended'))
    return (
        draws(job)
        and job['status'] not in ('queued', 'running', 'needs-spend')
        and bool(job.get('started'))
        and ended is not None
        and ended >= int(credit['t'])
        and job['id'] not in (credit.get('over') or [])
    )


def ended_since(al: Iterable[Job], credit: dict[str, Any]) -> list[Job]:
    return [j for j in al if _since(j, credit)]


def just_over(al: Iterable[Job], t: float, alive: Callable[[Job], bool]) -> list[str]:
    """The jobs that had ended by t, although their files, which know only whole seconds, don't tell: a credit read that begins now has their charges.
    Asked under the jobs' lock, which every job takes to say that it has ended."""
    ended = [j for j in al if _since(j, {'t': t})]
    going = [j['id'] for j in unfinished(ended, alive)]
    return [j['id'] for j in ended if j['id'] not in going]


def stale(al: Iterable[Job], credit: dict[str, Any]) -> bool:
    """Whether what the paid jobs were charged can't be told from this figure: one has ended since, or one was running that it knows nothing of."""
    for job in al:
        started = _time(job.get('started'))
        ran = job['status'] == 'running' and draws(job) and started is not None and started < credit['t']
        if _since(job, credit) or (ran and job['id'] not in (credit.get('sent') or {})):
            return True
    return False


def credit_room(others: Iterable[Job], credit: dict[str, Any], least: bool = False) -> Room | None:
    """What the credit has left beside the other jobs. credit: {usd, t, sent}: the figure, when it was read, and sent_so_far() of that moment. least:
    a running job counts for what it may still be charged from now on, for a page that must never refuse what the click would allow."""
    held, n = 0.0, 0
    sent = credit.get('sent') or {}
    for job in others:
        most = approved(job)
        if most is None:
            return None
        gone = sent.get(job['id'], 0.0)
        start = _start(job, 'paid_usd')
        if least and job['status'] != 'queued' and start is not None:
            gone = max(gone, _folder(job)[0] - start)
        held += max(0.0, most - gone)
        n += 1
    return Room(float(credit['usd']), 0.0, held, n)


def _of_the_credit(room: Room) -> str:
    many = room.others > 1
    return (
        f'Another ${costs.up(room.held):.2f} is held for '
        + (f'{room.others} other runs or batches' if many else 'another run or batch')
        + ' whose AI requests are waiting or running.'
    )


# ------------------------------------------------------------------ both
def _who(job: Job) -> str:
    if job['kind'] == 'ai-retry':
        return 'Asking the AI again'
    if job['kind'] == 'batch':
        return 'This batch'
    return 'This check' if job['kind'] == 'ocr-lang' or job.get('check') else 'This run'


def _wait(room: Room) -> str:
    return f' To continue, wait until {"they have" if room.others > 1 else "it has"} finished, then reload the page.'


def _batch_refusal(job: Job, room: Room, most: float) -> Refusal:
    left = f'${max(0.0, int(round(room.left * 100, 6)) / 100):.2f}'
    held = room.only_others(most)
    log = f"this step could cost up to ${costs.up(most):.2f}, more than the {left} left within the batch's limit of ${room.limit:.2f}"
    words = f"{_who(job)} could cost up to ${costs.up(most):.2f}, more than the {left} left within this batch's limit of ${room.limit:.2f}."
    words += f' {_of_the_limit(room)}{_wait(room)}' if held else ' The limit can be raised on the Settings page.'
    return Refusal(words, log, held)


def _credit_refusal(job: Job, room: Room, most: float) -> Refusal:
    left = f'${max(0.0, int(round(room.left * 100, 6)) / 100):.2f}'
    held = room.only_others(most)
    log = f'this step could cost up to ${costs.up(most):.2f}, more than the {left} of credit left beside the other jobs'
    could = f'{_who(job)} could cost up to ${costs.up(most):.2f}'
    if not held:
        return Refusal(f'{could}, more than the ${room.limit:.2f} of credit left.', log, credit=True)
    words = f'{could}, more than the {left} of credit left. {_of_the_credit(room)}{_wait(room)}'
    return Refusal(words, log, True, True)


def why_not(
    job: Job,
    al: Iterable[Job],
    limits: dict[str, float],
    credit: dict[str, Any] | None,
    alive: Callable[[Job], bool],
    when: str = 'asked',
) -> Refusal | None:
    """Why `job` may not be queued, or started, beside the other paid jobs of `al`; or None. credit None: the figure isn't checked here (each step
    reads the credit itself before it sends). when: 'asked' at the click; 'turn' when its turn has come: only the running jobs and those that were
    asked for earlier count, so the oldest goes first; 'page' for what a page says before the click."""
    if not can_send(job):
        return None
    al = list(al)
    most = approved(job)
    if most is None:
        return Refusal(UNREAD, "this step's approved amount can't be read")
    if not most:
        return None  # it goes on from saved replies: nothing is sent
    if not job.get('dir') or (when == 'turn' and not JH.batch_known(job)):  # at the click, the app itself names both
        return Refusal(UNREAD, "this step's approved amount can't be read for its batch")
    others = [j for j in unfinished(al, alive) if j['id'] != job['id']]
    if when == 'turn':
        others = [j for j in others if j['status'] != 'queued' or j['id'] < job['id']]
    if not all(map(JH.batch_known, others)):
        return Refusal(UNREAD, "the approved amount of another job can't be read for its batch")
    if batch_of(job['run']):
        room = batch_room(job, others, limits['per_batch_usd'])
        if room is None:
            return Refusal(UNREAD, "the approved amount of another job of the batch can't be read")
        if not room.fits(most):
            return _batch_refusal(job, room, most)
    if credit is None or (when == 'turn' and stale(al, credit)):
        return None
    room = credit_room(others, credit, least=when == 'page')
    if room is None:
        return Refusal(UNREAD, "the approved amount of another job can't be read")
    if not room.fits(most):
        return _credit_refusal(job, room, most)
    ended = [j for j in ended_since(al, credit) if j['id'] != job['id'] and j not in others] if when == 'asked' else []
    room = credit_room([*others, *ended], credit)
    if ended and not (room and room.fits(most)):  # the figure may lack their charges
        return Refusal(MOVED, 'another job finished while the credit was being checked', credit=True)
    return None
