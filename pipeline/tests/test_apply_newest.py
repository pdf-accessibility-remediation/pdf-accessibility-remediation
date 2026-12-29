"""test_apply_newest.py: review_workorder.py --apply applies the newest finished review only, and never an older one over a newer result (#227).
An invented scanned book (tests/scanbook.py) through the real steps; no model, no OCR, no veraPDF.

    python -m pytest tests/test_apply_newest.py -q

What is tested: a finished review that a later one replaced (nothing is applied, nothing on disk changes, and the way to use it again is named), one
that waits to be applied, one that waits beside an older one, a save that was interrupted, and a newer review whose record can't be read.
"""

import os, shutil, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from scanbook import Book, S, core, quiet  # noqa: E402
from test_ocr_lost_evidence import cli, cut, pending  # noqa: E402


def finished_only(b):
    """A review finished and not applied, as a failed apply leaves it. -> its id"""
    s = S.open_session(b.R, b.rec, None, say=quiet)
    b.finish(b.desk)
    return S.finish_session(b.R, s, b.rec)['id']


@pytest.fixture(scope='module')
def books(tmp_path_factory):
    """{'waits': session 2 finished, not applied; 'replaced': the same, then session 3 applied}"""
    d = tmp_path_factory.mktemp('newest')
    b = Book(d, [[['one', 'line']]], {})
    b.first()
    assert finished_only(b) == '002'
    shutil.copytree(b.R, d / 'waits')
    b.again()
    assert S.current_id(b.rec) == '003' and status(b.R, '002') == 'finished'
    return {'waits': d / 'waits', 'replaced': b.R}


@pytest.fixture
def run(books, tmp_path):
    return lambda name: shutil.copytree(books[name], tmp_path / 'run')


def status(R, sid):
    return core.load(os.path.join(R, 'reviews', 'sessions', f'{sid}.json'))['status']


def current(R):
    return S.current_id(core.load(os.path.join(R, 'record.json')))


def files(R):
    return {
        os.path.relpath(os.path.join(d, n), R): open(os.path.join(d, n), 'rb').read()
        for d, _, ns in os.walk(R)
        for n in ns
        if n != '.lock'
    }


def test_a_replaced_review_is_never_applied_over_the_newer_result(run):
    R = run('replaced')
    was = files(R)
    r = cli(R, '--apply')
    assert (
        r.returncode == 0
        and 'a newer result is already in place (session 3)' in r.stdout
        and '--reopen --from 002' in r.stdout
    )
    assert files(R) == was and current(R) == '003' and status(R, '002') == 'finished'


def test_a_review_that_waits_is_applied(run):
    R = run('waits')
    r = cli(R, '--apply')
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'done: session 2 is the current result' in r.stdout and current(R) == '002' and status(R, '002') == 'applied'
    was = files(R)
    r = cli(R, '--apply')
    assert r.returncode != 0 and 'no finished session waiting' in r.stderr and files(R) == was  # once


def test_the_newest_of_two_waiting_reviews_is_applied(run, books):
    R = run('replaced')
    b = Book.__new__(Book)
    b.R = str(R)
    assert finished_only(b) == '004'
    r = cli(R, '--apply')
    assert r.returncode == 0 and current(R) == '004' and status(R, '002') == 'finished', r.stdout + r.stderr


@pytest.mark.parametrize('stage', ['save old', 'remirror'])
def test_an_interrupted_save_is_finished_and_nothing_older_follows(run, stage):
    R = run('replaced')
    s = core.load(os.path.join(R, 'reviews', 'sessions', '003.json'))
    core.save(os.path.join(R, 'reviews', 'sessions', '004.json'), {**s, 'id': '004', 'status': 'finished'})
    pending(str(R), stage, '004', '003')
    r = cli(R, '--apply')
    assert (
        r.returncode == 0
        and 'completing an interrupted promotion' in r.stdout
        and 'saved: session 4 is the current result' in r.stdout
    ), r.stdout + r.stderr
    assert current(R) == '004' and status(R, '002') == 'finished' and 'done:' not in r.stdout


def test_a_newer_review_that_cant_be_read_stops_it(run):
    """The one that can't be read could be the one to apply: nothing older goes in its place."""
    R = run('replaced')
    shutil.copy2(os.path.join(R, 'reviews', 'sessions', '003.json'), os.path.join(R, 'reviews', 'sessions', '004.json'))
    cut(os.path.join(R, 'reviews', 'sessions', '004.json'))
    was = files(R)
    r = cli(R, '--apply')
    assert (
        r.returncode != 0
        and 'The record of Session 4' in r.stderr
        and 'newer result' not in r.stdout
        and files(R) == was
    )


def test_the_terminal_counts_every_choice_carried_into_a_new_review(books, tmp_path, monkeypatch, capsys):
    """#227: "Lines That Look Like Headings" is kept as an addition, so a review that carried only that said "0 choices preloaded"."""
    import review_workorder as RW

    R = shutil.copytree(books['replaced'], tmp_path / 'run')
    opened = S.open_session
    monkeypatch.setattr(RW.server, 'serve', lambda *a, **k: None)
    for n, said in ((0, ': 0 choices preloaded'), (1, ': 1 choice preloaded'), (2, ': 2 choices preloaded')):
        monkeypatch.setattr(
            S, 'open_session', lambda *a, **k: dict(opened(*a, **k), carried=0, start_additions=[{'kind': 'x'}] * n)
        )
        monkeypatch.setattr(sys, 'argv', ['review_workorder.py', str(R), '--reopen', '--no-browser', '--discard-open'])
        RW.main()
        assert said in capsys.readouterr().out
