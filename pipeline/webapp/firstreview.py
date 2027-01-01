"""webapp/firstreview.py: what "Open the review page" runs for a run that waits for its first review (runs.start_first_review).

    command(s, run, R, argv, find_original)   (the command, the settings it needs). argv: the command that opens a prepared review page

An interruption after the AI's answers and before the review page was prepared left a run that says "Ready to Review" and has nothing to open. The job
then prepares the page first (review/prepared.py: local, free, no AI request) and opens it, in one: so a second click finds the same job, and whatever
moves or starts the run sees that it is busy.
"""

import os
from collections.abc import Callable
from typing import Any

from lib import editlinks, replay
from review import prepared

from . import config, jobs, runmeta as RM

STARTED_BY = ('spend', 'rerun', 'ai-retry')  # the jobs that bring a run to its review, by themselves
WAIT = (
    "The review page isn't prepared yet, and a job for this PDF is still running. To continue, wait until it has finished, then select "
    '"Open the review page" again.'
)
STOPPED = (
    'The job stopped without finishing (the computer restarted, or the job was stopped). The choices that were saved are kept. To continue, select '
    '"Open the review page" again.'
)


def _batch(run: str) -> str | None:
    parts = run.split('/')
    return '/'.join(parts[:2]) if parts[0] == 'batches' and len(parts) == 3 else None


def _may_run(J: str, job: dict[str, Any]) -> bool:
    """A job that was marked interrupted by mistake may still be running (jobs.tick)."""
    if job['status'] in jobs.ACTIVE:
        return True
    return (
        job['status'] == 'interrupted'
        and job.get('exit') is None
        and bool(job.get('pgid'))
        and jobs.group_alive(J, job)
    )


def _edited(R: str) -> str | None:
    """The copy that a PDF edited by hand is worked on from: only its own folder has it."""
    edited = (editlinks.hand_edit(R) or {}).get('edited')
    name = edited.get('file') if isinstance(edited, dict) else None
    path = os.path.join(R, '_handedit', os.path.basename(name)) if isinstance(name, str) and name else ''
    return path if os.path.isfile(path) and replay.sha(path) == edited.get('sha256') else None


def _settings(R: str, run: str, al: list[dict[str, Any]]) -> dict[str, str]:
    """The settings that the interrupted step would have noted for "Apply" (lib/replay.py stop), when it hadn't yet: those of the job that asked the AI,
    or for a run made in a terminal whether it has a language step."""
    if RM.part(RM.record(os.path.join(R, 'run.json')), 'decision_settings'):
        return {}
    asked = [
        j for j in al if j['run'] == run and j['kind'] in STARTED_BY or j['run'] == _batch(run) and j['kind'] == 'batch'
    ]
    if asked:
        kept = asked[-1].get('env_set') or {}
        return {
            name: kept[name]
            for name in ('LANG_TAGS', 'PAGE_READS', *replay.OPTIONS)
            if name in kept and name in config.JOB_ENV
        }
    return {'LANG_TAGS': 'on'} if os.path.isfile(os.path.join(R, 'language_run.json')) else {}


def command(
    s: dict[str, Any], run: str, R: str, argv: list[str], find_original: Callable[[], tuple[str | None, str | None]]
) -> tuple[list[str], dict[str, str]]:
    al = jobs.all_jobs(s['jobs'])
    for job in al:  # this review is being prepared or opened already: jobs.create() gives that job back
        if (
            job['run'] == run
            and job['kind'] == 'review'
            and job['status'] in jobs.ACTIVE
            and job['argv'][: len(argv)] == argv
        ):
            return job['argv'], _settings(R, run, al)
    if prepared.ready(R):
        return argv, {}
    for job in al:
        if (jobs.related(job['run'], run) or job.get('child') == run) and _may_run(s['jobs'], job):
            raise ValueError(WAIT)
    original, why = _edited(R), None
    if original is None:
        original, why = find_original()
    if why:
        raise ValueError(why.replace('Applying the reviewed decisions requires', 'Preparing the review page requires'))
    return [*argv, f'--original={original}'], _settings(R, run, al)
