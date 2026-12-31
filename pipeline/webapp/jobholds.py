"""webapp/jobholds.py: the job files that can't be used and don't say that their job has ended. Such a job may still be running, so its run, and the
batch the run is in, are neither moved, restored, started nor sent until the file is put right.

    Held(folder)              those files, read once: for one page, one action or one pass of the queue
      .blocks(run)            whether one of them may be a job of this run, or of one related to it
      .message(run, acted)    the words for it, or None
      .sending(batch)         whether one of them may be sending for a PDF of this batch now, or of one that can't be told, by an amount that can't
                              be read
      .names(run)             whether one of them says that it is: for choosing a label that no job has
      .mentions(test)         whether one of them has a text for which test(text) is true (an uploaded PDF's path, or its fingerprint)
      .about(test, acted)     the words for that one, or None
    related(a, b)             the same run, or one inside the other
    batch_known(job)          whether a job's file says which batch it draws on, if any
    may_send(id, job)         whether the job can send AI requests, or that isn't known
    wrapper(id)               the process group of the job's wrapper; None when it doesn't run, or that can't be told
    commands()                every process's (group, command line), or None when they can't be listed
    remember(path)            a job file as it was read, for the next Held

A file that doesn't say which run it is for (it can't be read at all, or its `run` isn't text) holds everything while its wrapper runs, and nothing
after that: every job runs under webapp/jobrun.py, which has the job's id in its command line. No list that a caller has read already can answer
these questions, because a job that can't be used is in none (jobs.all_jobs).

A file that can be used but was altered (savedfiles.altered) stays in those lists. While its job runs, it also holds the run that its folder names.
"""

import os
import subprocess
from collections.abc import Callable, Iterator
from typing import Any

from lib import damage

from . import runmeta as RM
from . import savedfiles as SF

WRAPPER_NAME = 'webapp/jobrun.py'
PAID_KINDS = (
    'spend',
    'batch',
    'ai-retry',
    'ocr-lang',
)  # the only jobs that may send to the AI service (03 §2; #151: "Ask the AI again"; #211: "Suggest language with AI")
_WHOLE = object()  # a file that holds nothing
_SEEN: dict[
    str, tuple[tuple[int, int, int], Any]
] = {}  # path: (the file as it was, what it held), so an unchanged file is read once
_REASONS: dict[str, tuple[tuple[int, int, int] | None, str]] = {}  # the same, for what is wrong with it


class _Listed(dict[str, Any]):
    """An altered job that every list of jobs has too: it holds only while its wrapper runs."""


def related(a: str, b: str) -> bool:
    """The same run, or one inside the other (a batch and its books): never two jobs of them at once."""
    return a == b or a.startswith(b + '/') or b.startswith(a + '/')


def commands() -> list[tuple[str, str]] | None:
    try:
        done = subprocess.run(['ps', '-A', '-ww', '-o', 'pgid=,command='], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    if done.returncode or not done.stdout.strip():  # this very process is always there, so an empty list is none either
        return None
    rows = (line.strip().partition(' ') for line in done.stdout.splitlines())
    return [(group, command) for group, _, command in rows]


def wrapper(jid: str) -> int | None:
    groups = [group for group, text in commands() or [] if WRAPPER_NAME in text and f' {jid}' in text]
    return int(groups[0]) if groups and groups[0].isdigit() else None


def _id(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def _state(path: str) -> tuple[int, int, int] | None:
    try:
        at = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return (0, 0, 0)
    return at.st_ino, at.st_mtime_ns, at.st_size


def remember(path: str) -> dict[str, Any] | None:
    """The job in this file as every reader may use it (savedfiles.job), or None."""
    state = _state(path)  # before it is read: a file that changes meanwhile is read again
    data = SF.checked(RM.load(path))
    job = SF.job(data, _id(path))
    if job is None:
        held = _WHOLE if SF.has_ended(data) else data
    elif not SF.altered(job):
        held = _WHOLE
    elif _elsewhere(job):
        held = _Listed(
            job, run=None
        )  # every list has it under its `run`: here it holds the other one, which its folder names
    else:
        held = _WHOLE if job['status'] in ('queued', 'running') else _Listed(job)  # it says that it doesn't run
    known = _SEEN.get(path)
    if isinstance(held, _Listed) and known and known[0] == state and known[1] is _WHOLE:
        return job  # Held() found that its job is over
    if state:
        _SEEN[path] = (state, held)
    return job


def _held_data(path: str) -> Any:
    """What the file holds when it can't be used and doesn't say that its job has ended, or was altered so that the lists don't tell enough
    (remember); else _WHOLE."""
    state = _state(path)
    if state is None:
        return _WHOLE  # gone since the folder was listed
    seen = _SEEN.get(path)
    if seen is None or seen[0] != state or state == (0, 0, 0):
        remember(path)
        seen = _SEEN.get(path)
    return seen[1] if seen else _WHOLE


def _texts(value: Any) -> Iterator[str]:
    """Every text in a value read from a file."""
    left = [value]
    while left:
        item = left.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            left.extend(item.values())
        elif isinstance(item, list):
            left.extend(item)


def _names(data: Any, run: str) -> bool | None:
    """Whether the file is for this run or a related one: by its run, else by its folder. None when it says neither."""
    name = data.get('run') if isinstance(data, dict) else None
    if isinstance(name, str) and name:
        return related(name, run)
    where = data.get('dir') if isinstance(data, dict) else None
    if not isinstance(where, str) or not where:
        return None
    parts, at = run.split('/'), where.rstrip('/') + '/'
    outer = ['/'.join(parts[:n]) for n in range(2, len(parts))]  # the batch it is in
    return f'/{run}/' in at or any(at.endswith(f'/{name}/') for name in outer)


def _place(job: dict[str, Any]) -> list[str]:
    where = job.get('dir')
    return where.rstrip('/').split('/') if isinstance(where, str) else []


def _elsewhere(job: dict[str, Any]) -> bool:
    """Whether the job's folder is another run's than its `run`. "bb/one" isn't the run of …/batches/bb/one."""
    parts, place = job['run'].split('/'), _place(job)
    of_a_batch = len(parts) == 2 and parts[0] != 'batches' and place[-3:-2] == ['batches']
    return any(place) and (place[-len(parts) :] != parts or of_a_batch)


def batch_known(job: dict[str, Any]) -> bool:
    """Whether the job's `run` says which batch it draws on, if any: the job's folder ends with it. Without a folder, it looks as such a run does.
    Nothing in an altered file says it."""
    run, place = job.get('run'), _place(job)
    if not isinstance(run, str) or SF.altered(job):
        return False
    parts = run.split('/')
    if any(place):
        return place[-len(parts) :] == parts
    return all(parts) and len(parts) == (3 if parts[0] == 'batches' and job.get('kind') != 'batch' else 2)


def _draws_on(data: Any, batch: str | None) -> bool | None:
    """Whether a file that can't be used is for a job that draws on this batch. None when it doesn't say, or says two things."""
    if not isinstance(data, dict) or SF.altered(data):
        return None
    if isinstance(data.get('run'), str) and data['run']:
        return bool(batch) and related(data['run'], batch) if batch_known(data) else None
    place = _place(data)
    for own in (place[-3:-1], place[-2:]):  # a PDF's folder, and the batch's own
        if len(own) == 2 and own[0] == 'batches':
            return '/'.join(own) == batch
    return None


def _reason(path: str) -> str:
    """What is wrong with a file that can't be used (damage.file_reason), looked for once for each version of the file."""
    state = _state(path)
    kept = _REASONS.get(path)
    if kept is None or kept[0] != state or state in (None, (0, 0, 0)):
        kept = _REASONS[path] = (state, damage.file_reason(path) or damage.NOT_WHOLE)
    return kept[1]


def may_send(jid: str, data: Any) -> bool:
    """Whether the job can send AI requests, or that isn't known: its kind is in the file and in the file's name, and both have to say the same."""
    kind = data.get('kind') if isinstance(data, dict) else None
    return kind in PAID_KINDS or not isinstance(kind, str) or jid.split('-', 3)[-1] != kind


class Held:
    def __init__(self, folder: str) -> None:
        self.folder = folder
        names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        paths = [os.path.join(folder, name) for name in names if name.endswith('.json')]
        self.rows = [(_id(path), data) for path in paths for data in [_held_data(path)] if data is not _WHOLE]
        self._alive: dict[str, bool] = {}
        over = [jid for jid, data in self.rows if isinstance(data, _Listed) and not self._runs(jid)]
        for path in paths:  # a job that is over stays so: this version of its file needs no second look
            if _id(path) in over and path in _SEEN:
                _SEEN[path] = (_SEEN[path][0], _WHOLE)
        self.rows = [row for row in self.rows if row[0] not in over]

    def _runs(self, jid: str) -> bool:
        """Whether this job's wrapper is running. True when it can't be told."""
        if jid not in self._alive:
            found = commands()
            for own, _ in self.rows:
                self._alive[own] = found is None or any(WRAPPER_NAME in text and f' {own}' in text for _, text in found)
        return self._alive[jid]

    def names(self, run: str) -> bool:
        """blocks(), for choosing a free label: a file that says no run would make every label a taken one."""
        return any(_names(data, run) for _, data in self.rows)

    def _first(self, run: str) -> tuple[str, Any, bool] | None:
        """The first of them that may be a job of this run: (its id, what its file holds, whether it says so)."""
        for jid, data in self.rows:
            named = _names(data, run)
            if named or (named is None and self._runs(jid)):
                return jid, data, bool(named)
        return None

    def blocks(self, run: str) -> bool:
        return self._first(run) is not None

    def sending(self, batch: str | None) -> bool:
        """Whether one of them may be sending AI requests now for a PDF of this batch, or of one that can't be told: what it may still spend can't be read
        either. batch: None for a run that is in none. A job of the test mode sends nothing."""
        return any(
            may_send(jid, data)
            and not (isinstance(data, dict) and data.get('test') is True and not SF.altered(data))
            and _draws_on(data, batch) is not False
            and self._runs(jid)
            for jid, data in self.rows
        )

    def _say(self, jid: str, data: Any, whose: str, acted: str) -> damage.Message:
        return damage.job(_reason(os.path.join(self.folder, f'{jid}.json')), whose, may_send(jid, data), acted)

    def message(self, run: str, acted: str = '') -> damage.Message | None:
        """What a person reads while one of them holds this run (damage.job, for `acted` too), or None."""
        found = self._first(run)
        if not found:
            return None
        jid, data, named = found
        if not named:
            whose = ''
        elif run.startswith('batches/') and run.count('/') == 1:
            whose = 'batch'
        else:
            whose = 'its batch' if run.startswith(f'{data.get("run")}/') else 'pdf'
        return self._say(jid, data, whose, acted)

    def _mention(self, test: Callable[[str], bool]) -> tuple[str, Any, bool] | None:
        for jid, data in self.rows:
            named = any(test(text) for text in _texts(data))
            if named or (not isinstance(data, dict) and self._runs(jid)):
                return jid, data, named
        return None

    def mentions(self, test: Callable[[str], bool]) -> bool:
        return self._mention(test) is not None

    def about(self, test: Callable[[str], bool], acted: str) -> damage.Message | None:
        """message(), for an uploaded PDF: the job of the first file with such a text."""
        found = self._mention(test)
        return self._say(found[0], found[1], 'pdf' if found[2] else '', acted) if found else None
