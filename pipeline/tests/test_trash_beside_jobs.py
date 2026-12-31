"""test_trash_beside_jobs.py: a move to the Trash, a Recover and a "Remove from batch" while jobs are asked for and the queue runs (webapp/trash.py
_nothing_starts). A job starts only on files that are in their place for good: never between the first rename and the log's entry, nor before a move that
failed is undone. Before every rename, link and file write of a move, another thread asks for a job and lets the queue start it; and each of them fails
once. No book, no model.

    python -m pytest tests/test_trash_beside_jobs.py -q
"""

import contextlib
import json
import os
import re
import sys
import threading
from collections.abc import Callable

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from test_trash import S, jobs_done  # noqa: E402
from test_trash_whole import (  # noqa: E402,F401  (quiet: a fixture)
    CACHES,
    a_run,
    a_saved_batch,
    a_whole_batch,
    everything,
    part_of_a_batch,
    quiet,
    two_uploads,
)
from test_webapp import setup  # noqa: E402,F401  (fixture)
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import trash as TR  # noqa: E402

# what is asked for while each of them moves
ASKED = {
    a_run: ('Atlas/t1', 'estimate'),
    part_of_a_batch: ('batches/bb/a', 'review'),
    a_whole_batch: ('batches/bb/a', 'review'),
    a_saved_batch: ('batches/bb/a', 'batch-estimate'),
    two_uploads: ('Other/t1', 'estimate'),
}


class Beside:
    """The jobs' side while act() moves something in this thread."""

    def __init__(self, t, s, monkeypatch, run: str, kind: str, amiss: Callable[[], str]):
        self.t, self.s, self.J, self.run, self.kind, self.amiss = t, s, s['jobs'], run, kind, amiss
        self.R = str(t / 'runs' / run)
        self.mover, self.holder = threading.get_ident(), None
        self.reads = [b['path'] for b in BK.listing(s)] if run == 'Other/t1' else []
        self.first = {j['id'] for j in jobs.all_jobs(self.J)}
        os.makedirs(self.R, exist_ok=True)
        monkeypatch.setattr(jobs, '_start', self._start)
        monkeypatch.setattr(jobs, 'group_alive', lambda J, j: True)
        real = jobs.locked

        @contextlib.contextmanager
        def locked(J):
            me = threading.get_ident()
            assert me != self.holder, 'this thread would wait for itself'
            with real(J):
                self.holder = me
                try:
                    yield
                finally:
                    self.holder = None

        monkeypatch.setattr(jobs, 'locked', locked)
        self.monkeypatch = monkeypatch

    def _start(self, J, job):
        self.begun.append(self.amiss() or ('' if os.path.isdir(job['dir']) else 'its folder is gone'))
        jobs.save(J, {**job, 'status': 'running', 'started': jobs.now(), 'pgid': 99, 'pid': 99})

    def ask(self):
        with contextlib.suppress(ValueError):  # refused: something is busy, or has moved
            jobs.create(self.J, self.kind, self.run, ['true', *self.reads], {}, R=self.R, counted=False)
        jobs.tick(self.J, self.s)

    def during(self, act, asked_at=lambda step, moved: True, fails: int | None = None):
        """act() with a job asked for before each of its steps that asked_at() picks, and the step `fails` failing. Returns what act() gave or raised."""
        self.begun, self.steps, threads, moved = [], [], [], []

        def beside(name, real):
            def step(src, dst, *args, **kwargs):
                if threading.get_ident() != self.mover or os.path.basename(str(dst)).startswith(CACHES):
                    return real(src, dst, *args, **kwargs)
                number = len(self.steps)
                self.steps.append(f'{name} {os.path.basename(str(src))} -> {os.path.basename(str(dst))}')
                if asked_at(number, bool(moved)):
                    thread = threading.Thread(target=self.ask, daemon=True)
                    thread.start()
                    threads.append(thread)
                    if self.holder != self.mover:  # it isn't held back: all of it happens now
                        thread.join(30)
                        assert not thread.is_alive()
                if number == fails:
                    raise OSError(28, 'No space left on device')
                if name == 'rename':
                    moved.append(dst)
                return real(src, dst, *args, **kwargs)

            return step

        with self.monkeypatch.context() as m:
            for name in ('rename', 'replace', 'link'):
                m.setattr(os, name, beside(name, getattr(os, name)))
            try:
                out = act()
            except (TR.Refused, ValueError) as x:
                out = x
            for thread in threads:
                thread.join(30)
                assert not thread.is_alive()
        assert not any(self.begun), (self.begun, fails, self.steps)
        assert not self.amiss(), (self.amiss(), fails, self.steps)
        if any(j['status'] == 'running' for j in jobs.all_jobs(self.J)):
            assert os.path.isdir(self.R), self.steps
        return out

    def clear(self):
        """No job but those there were."""
        for j in jobs.all_jobs(self.J):
            if j['id'] not in self.first:
                os.remove(jobs.path(self.J, j['id']))


def amiss(t, s, kind) -> Callable[[], str]:
    """What isn't where the Trash's log says it is, or ''."""
    log_ = t / 'runs' / '.app' / 'trash-log.json'

    def look():
        here, moves = {}, {}
        for e in json.loads(log_.read_text()) if log_.is_file() else []:
            if e['what'] == 'put-back':
                here.update(dict.fromkeys(moves[e['move']], True))
            else:
                moves.setdefault(e['move'], []).append(e['from'])
                here[e['from']] = False
        wrong = [p for p, is_here in here.items() if os.path.lexists(p) != is_here]
        if kind is part_of_a_batch and here:
            listed = {b['name'] for b in BT.record_of(s, 'bb')['books']}
            wrong += [p for p, is_here in here.items() if (os.path.basename(p) in listed) != is_here]
        if kind is a_saved_batch:
            B = t / 'runs' / 'batches' / 'bb'
            is_here = here.get(str(B), True)
            wrong += [n for n in 'ab' if bool(RN.own_pdf(str(B / n))) != is_here]
            wrong += ['the upload list'] if is_here and BK.pdfs_in(s['uploads']) else []
        return ', '.join(map(os.path.basename, wrong))

    return look


BUSY = re.compile('being processed|review page is open|being read by a job')


def every_step(beside: Beside, t, act, again) -> int:
    """act() with each of its steps failing in turn and a job asked for before every step from the first rename on; then whole, with a job asked for
    before one step, each in turn. again(what act() gave): makes it as it was. Returns how often a job came first."""
    before, fails = everything(t), 0
    while True:
        out = beside.during(act, lambda step, moved: moved, fails)
        reached = len(beside.steps) > fails
        beside.clear()
        if isinstance(out, Exception):
            assert reached, out
            assert everything(t) == before, (beside.steps[fails], str(out))
        else:  # what failed wasn't needed, or nothing did
            again(out)
            beside.clear()
            before = everything(t)
        if not reached:
            break
        fails += 1
    assert fails >= 2
    kept = 0
    for at in range(fails):
        out = beside.during(act, lambda step, moved, at=at: step == at)
        if isinstance(out, Exception):  # the job came first, and it started
            assert beside.begun == [''] and BUSY.search(str(out)), (str(out), beside.steps)
            kept += 1
            beside.clear()
            assert everything(t) == before
        else:
            beside.clear()
            again(out)
            beside.clear()
            before = everything(t)
    return kept


@pytest.mark.parametrize('kind', list(ASKED))
def test_no_job_starts_between_the_first_rename_and_the_log(setup, monkeypatch, kind):  # noqa: F811
    s = S(setup)
    move = kind(setup, s)
    beside = Beside(setup, s, monkeypatch, *ASKED[kind], amiss(setup, s, kind))
    every_step(beside, setup, move, lambda done: TR.put_back(s, done['id']))


@pytest.mark.parametrize('kind', list(ASKED))
def test_no_job_starts_before_a_recovery_is_logged_or_undone(setup, monkeypatch, kind):  # noqa: F811
    s = S(setup)
    move = kind(setup, s)
    beside = Beside(setup, s, monkeypatch, *ASKED[kind], amiss(setup, s, kind))
    last = [move()['id']]
    beside.clear()
    again = lambda _: last.append(move()['id']) or last.pop(0)
    assert every_step(beside, setup, lambda: TR.put_back(s, last[0]), again) == 0  # it finds no folder there


@pytest.mark.parametrize('fails', [*range(6), None])
def test_no_job_starts_while_a_pdf_leaves_its_saved_batch(setup, monkeypatch, fails):  # noqa: F811
    s = S(setup)
    a_saved_batch(setup, s)
    B = setup / 'runs' / 'batches' / 'bb'

    def look():
        listed = {b['name'] for b in BT.record_of(s, 'bb')['books']}
        return ', '.join(n for n in 'ab' if (n in listed) != bool(RN.own_pdf(str(B / n))))

    beside = Beside(setup, s, monkeypatch, 'batches/bb/a', 'estimate', look)
    before = everything(setup)
    linked = lambda step, moved: step > 0  # a job asked for before its first step comes first
    out = beside.during(lambda: BT.remove_saved(s, 'bb', 'a'), linked, fails)
    beside.clear()
    if isinstance(out, Exception):
        assert everything(setup) == before and 'Nothing was changed' in str(out)
    else:
        assert [b['name'] for b in BT.books_of(s, 'bb')] == ['b'] and [b['file'] for b in BK.listing(s)] == ['a.pdf']
    if fails is None:
        assert not isinstance(out, Exception) and len(beside.steps) == 6  # each of them failed above


def test_a_recovery_that_stops_for_a_job_gives_the_pdfs_back(setup, monkeypatch):  # noqa: F811
    """A saved batch's PDFs are taken from the upload list first, which can be slow; then a job uses the batch's name."""
    s = S(setup)
    mid = a_saved_batch(setup, s)()['id']
    before, real = everything(setup), TR._name_free

    def late(*args, **kwargs):
        jobs.create(s['jobs'], 'estimate', 'batches/bb/a', ['true'], {}, R=None)
        return real(*args, **kwargs)

    monkeypatch.setattr(TR, '_name_free', late)
    with pytest.raises(TR.Refused, match='uses its old name right now'):
        TR.put_back(s, mid)
    [os.remove(jobs.path(s['jobs'], j['id'])) for j in jobs.all_jobs(s['jobs'])]
    assert everything(setup) == before


def test_a_pdf_is_taken_before_the_queue_is_held(setup, monkeypatch):  # noqa: F811
    """Reading or copying a large PDF takes time, and every job of the app waits for the queue's lock."""
    s = S(setup)
    move = a_saved_batch(setup, s)
    beside = Beside(setup, s, monkeypatch, 'batches/bb/a', 'batch-estimate', lambda: '')
    slow, real = [], BK.sha_file
    cache = setup / 'runs' / '.app' / 'sha256-cache.json'

    def read(path):
        slow.append(beside.holder == beside.mover)
        return real(path)

    monkeypatch.setattr(BK, 'sha_file', read)
    cache.unlink(missing_ok=True)  # nothing is known yet: every PDF is read
    mid = move()['id']
    cache.unlink()
    TR.put_back(s, mid)
    cache.unlink()
    BT.remove_saved(s, 'bb', 'a')
    assert slow and not any(slow)
    jobs_done(s)
