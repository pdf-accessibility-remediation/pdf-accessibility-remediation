"""webapp/jobholds.py: the job files that can't be used and don't say that their job has ended. Such a job may still be running, so its run, and the
batch the run is in, are neither moved, restored, started nor sent until the file is put right.

    Held(folder)              those files, read once: for one page, one action or one pass of the queue
      .blocks(run)            whether one of them may be a job of this run, or of one related to it
      .names(run)             whether one of them says that it is: for choosing a label that no job has
      .mentions(test)         whether one of them has a text for which test(text) is true (an uploaded PDF's path, or its fingerprint)
    related(a, b)             the same run, or one inside the other
    commands()                every process's (group, command line), or None when they can't be listed
    remember(path)            a job file as it was read, for the next Held

A file that doesn't say which run it is for (it can't be read at all, or its `run` isn't text) holds everything while its wrapper runs, and nothing
after that: every job runs under webapp/jobrun.py, which has the job's id in its command line. No list that a caller has read already can answer
these questions, because a job that can't be used is in none (jobs.all_jobs).
"""

import os
import subprocess
from collections.abc import Callable, Iterator
from typing import Any

from . import runmeta as RM
from . import savedfiles as SF

WRAPPER_NAME = 'webapp/jobrun.py'
_WHOLE = object()  # a file that holds nothing
_SEEN: dict[
    str, tuple[tuple[int, int, int], Any]
] = {}  # path: (the file as it was, what it held), so an unchanged file is read once


def related(a: str, b: str) -> bool:
    """The same run, or one inside the other (a batch and its books): never two jobs of them at once."""
    return a == b or a.startswith(b + '/') or b.startswith(a + '/')


def commands() -> list[tuple[str, str]] | None:
    try:
        out = subprocess.run(
            ['ps', '-A', '-ww', '-o', 'pgid=,command='], capture_output=True, text=True, timeout=10
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    rows = (line.strip().partition(' ') for line in out.splitlines())
    return [(group, command) for group, _, command in rows]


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
    data = RM.load(path)
    job = SF.job(data, _id(path))
    if state:
        _SEEN[path] = (state, data if job is None and not SF.has_ended(data) else _WHOLE)
    return job


def _held_data(path: str) -> Any:
    """What the file holds when it can't be used and doesn't say that its job has ended, else _WHOLE."""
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


class Held:
    def __init__(self, folder: str) -> None:
        names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        paths = [os.path.join(folder, name) for name in names if name.endswith('.json')]
        self.rows = [(_id(path), data) for path in paths for data in [_held_data(path)] if data is not _WHOLE]
        self._alive: dict[str, bool] = {}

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

    def blocks(self, run: str) -> bool:
        for jid, data in self.rows:
            named = _names(data, run)
            if named or (named is None and self._runs(jid)):
                return True
        return False

    def mentions(self, test: Callable[[str], bool]) -> bool:
        for jid, data in self.rows:
            if any(test(text) for text in _texts(data)) or (not isinstance(data, dict) and self._runs(jid)):
                return True
        return False
