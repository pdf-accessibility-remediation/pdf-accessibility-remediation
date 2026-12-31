"""webapp/savedrun.py: what a run's page and a batch's page offer while a damaged file keeps their PDFs from being sent.

    offered(s, run, R)          whether a PDF whose costs can't be read can be finished from the AI's saved reply, free (lib/savedreply.py)
    costs_card(s, run, R)       the card for such a PDF: what is damaged, and that step where it works; or None
    costs_words(run, R)         why the AI can't be asked again, on the card of a run with missing suggestions; or None
    batch_costs(s, label, …)    the message for a batch, its PDFs by the names on its page, and the PDFs that can be finished so
    held_card(s, run)           the card for a run that a damaged job file holds (webapp/jobholds.py), or None
    refused(s, run, R)          both cards, for a run page's state
    start(s, run, R)            the step for one PDF; retry(s, run, R): "Try again" and "Continue", whichever way on the run has
    start_batch(s, label)       the step for a batch's PDFs, all or none

Every job made here is free: it carries SAVED_REPLY_ONLY=1, with which run_api.sh sends nothing whatever the folder holds (jobs.from_saved).
"""

import os
from collections.abc import Mapping
from typing import Any

from lib import costs, damage, savedreply

from . import batchlist as BL
from . import config, jobs
from . import newrun as NR
from . import runmeta as RM


# ------------------------------------------------------------------ what can be offered
def _enough(R: str) -> bool:
    return not RM.reviewed(R) and not RM.damaged(R) and savedreply.ready(R)


def _ready(R: str, src: str | None) -> bool:
    """src: the PDF that the step would start with. The reply is only for the PDF it was made for."""
    return bool(src) and os.path.isfile(src) and _enough(R) and not savedreply.finish_other(R, src)


def _source(s: dict[str, Any], run: str) -> str | None:
    return NR.pdf_of(NR.last_start(s, run))


def offered(s: dict[str, Any], run: str, R: str) -> bool:
    return RM.costs_message(run, R) is not None and _ready(R, _source(s, run))


def costs_card(s: dict[str, Any], run: str, R: str) -> dict[str, Any] | None:
    lost = None if RM.reviewed(R) else RM.costs_message(run, R)
    if not lost:
        return None
    finish = _enough(R) and _ready(R, _source(s, run))
    if not RM.in_batch(run):
        lost = damage.pdf_costs(R, finish=finish)
    return {**lost.card(), 'finish': finish}


def costs_words(run: str, R: str) -> str | None:
    """For a run that waits for its review with some AI suggestions missing: its card has a step that sends nothing."""
    lost = RM.costs_message(run, R)
    return f'{lost.meaning} To continue, select "Review without the missing suggestions".' if lost else None


def _ready_names(s: dict[str, Any], label: str, B: str, busy: set[str]) -> list[str]:
    """Empty when the batch's own files can't be used, because nothing of it can be started then."""
    try:
        paths = BL.checked(s, label).paths
    except ValueError:
        return []
    names = [os.path.basename(R) for R in costs.pdf_folders(B)]
    return [name for name in names if name not in busy and _ready(os.path.join(B, name), paths.get(name))]


def batch_costs(
    s: dict[str, Any], label: str, B: str, titles: Mapping[str, str], busy: set[str]
) -> tuple[damage.Message, list[str]]:
    """busy: the short names of the PDFs that have a job under way."""
    ready = _ready_names(s, label, B, busy)
    free = [titles.get(os.path.join(B, name)) or name for name in ready]
    return damage.batch_costs(B, titles, free), ready


# ------------------------------------------------------------------ a job that may still be running
def held_card(s: dict[str, Any], run: str) -> dict[str, str] | None:
    held = jobs.held_message(s['jobs'], run)
    return held.card() if held else None


def refused(s: dict[str, Any], run: str, R: str) -> dict[str, Any]:
    return {'costs_refused': costs_card(s, run, R), 'job_held': held_card(s, run)}


# ------------------------------------------------------------------ the step itself
def start(s: dict[str, Any], run: str, R: str) -> dict[str, Any]:
    return NR.start_rerun(s, run, R, saved_only=True)


def retry(s: dict[str, Any], run: str, R: str) -> dict[str, Any]:
    if RM.costs_message(run, R) and _enough(R):  # start() says when the reply is for another PDF than the run's
        return start(s, run, R)
    return NR.start_rerun(s, run, R) if NR.retry_kind(R) == 'rerun' else NR.again_estimate(s, run, R)


def start_batch(s: dict[str, Any], label: str) -> list[dict[str, Any]]:
    from . import batches as BT

    B = BT.folder(s, label)
    with BT.meta_lock(s, label):
        jobs.refuse_held(s['jobs'], f'batches/{label}')
        if not costs.batch_unreadable(B):
            raise ValueError('The costs of this batch can be read, so it continues in the usual way. Reload the page.')
        BL.checked(s, label)  # the batch's own files, before what its PDFs have
        names = _ready_names(s, label, B, BT.under_way(label, jobs.all_jobs(s['jobs'])))
        found = BL.checked(s, label, names)
        books = [book for book in found.record['books'] if book['name'] in names]
        if not books:
            raise ValueError(f'No PDF of this batch has a saved reply from the AI to finish from. {damage.NOTHING}')
        return jobs.create_estimates(s['jobs'], [_finish(s, BT.estimate_of(s, label, book, found)) for book in books])


def _finish(s: dict[str, Any], estimate: dict[str, Any]) -> dict[str, Any]:
    """The free finish of a batch's PDF, on the intake that its estimate had."""
    kept = {key: value for key, value in estimate['env_set'].items() if key not in ('ESTIMATE', 'ASK_LANG')}
    env = {**kept, 'REVIEW': '1', savedreply.NAME: '1'}
    extra = {**estimate['extra'], 'what': damage.FINISH}
    return {**estimate, 'kind': 'rerun', 'env': config.child_env(s, env), 'env_set': env, 'extra': extra}
