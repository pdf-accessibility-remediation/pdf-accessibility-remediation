"""test_pagework.py: lib/pagework.py, pages worked on in several processes (#227: the time per book).
- the results come back in page order and are the same as in one process;
- a helper that dies, or fails where this process doesn't, costs nothing but time, and the log says so;
- a page's own error is raised as it is without helpers, after the pages before it;
- few pages, or one place, start no helper; no more helpers than places, over two callers too;
- none is left when the caller stops early, or is killed.
The work is made up here: this file is the module that the helpers import.
"""

import contextlib, os, signal, subprocess, sys, time
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import pagework, places  # noqa: E402

PARENT = os.getpid()


@contextlib.contextmanager
def squares(folder, mode=''):
    """Writes down who opened it and who closed it; the result of page n names the process, so that a test can count them."""
    me = os.getpid()
    helper = 'PAGEWORK_TEST' in os.environ and os.environ['PAGEWORK_TEST'] != str(me)
    open(os.path.join(folder, f'opened-{me}'), 'w').close()
    if mode == 'no start' and helper:
        raise ValueError('it cannot be opened here')

    def one(n):
        if mode == 'dies' and helper and n == 50:
            os._exit(7)
        if mode == 'fails' and helper and n == 50:
            raise MemoryError('too large')
        if mode == 'bad page' and n == 50:
            raise ZeroDivisionError('page 50')
        if mode == 'talks':
            print('a line from page', n)
            os.write(1, b'and another\n')
        if mode == 'slow':
            time.sleep(0.02)
        if mode == 'stands still' and helper and n == 50:
            time.sleep(3600)
        return n, n * n, me

    yield one
    open(os.path.join(folder, f'closed-{me}'), 'w').close()


@pytest.fixture(autouse=True)
def own_places(tmp_path, monkeypatch):
    monkeypatch.setenv('PAGE_PLACES', str(tmp_path / 'places'))
    monkeypatch.setenv('PAGE_HELPERS', '3')
    monkeypatch.setenv('PAGEWORK_TEST', str(os.getpid()))
    monkeypatch.setenv('PYTHONPATH', os.path.dirname(os.path.abspath(__file__)))
    monkeypatch.setattr(places, 'count', lambda cores=None: 3)


def run(tmp_path, pages, mode='', **k):
    return list(pagework.each(squares, (str(tmp_path), mode), pages, **k))


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def opened(tmp_path):
    return {int(p.name.split('-')[1]) for p in tmp_path.glob('opened-*')}


def gone(pids, seconds=20):
    end = time.monotonic() + seconds
    while any(map(alive, pids)) and time.monotonic() < end:
        time.sleep(0.05)
    return not any(map(alive, pids))


def test_the_results_come_in_page_order_from_several_processes(tmp_path):
    pages = list(range(200, 0, -1)) + [7, 7]
    got = run(tmp_path, pages, 'slow')
    assert [(n, s) for n, s, _ in got] == [(n, n * n) for n in pages]
    assert 2 <= len({p for _, _, p in got}) <= 3 and os.getpid() not in {p for _, _, p in got}
    assert gone(opened(tmp_path) - {os.getpid()})


@pytest.mark.parametrize('pages,n', [(range(10), '3'), (range(100), '1'), ([], '3')])
def test_few_pages_or_one_place_start_no_helper(tmp_path, monkeypatch, pages, n):
    monkeypatch.setenv('PAGE_HELPERS', n)
    assert {p for _, _, p in run(tmp_path, pages)} <= {os.getpid()} and (tmp_path / f'closed-{os.getpid()}').exists()


@pytest.mark.parametrize('mode,said', [('dies', 'it ended early (exit 7)'), ('fails', 'MemoryError: too large')])
def test_a_failed_helpers_pages_are_worked_on_again_here(tmp_path, capfd, mode, said):
    got = run(tmp_path, range(100), mode)
    assert [(n, s) for n, s, _ in got] == [(n, n * n) for n in range(100)]
    assert got[50][2] == os.getpid()
    err = capfd.readouterr().err
    assert err.count('a helper process failed') == 1 and said in err and 'pages 50 to 54' in err


def test_a_helper_that_never_answers_is_ended_and_its_pages_are_worked_on_here(tmp_path, monkeypatch, capfd):
    monkeypatch.setattr(pagework, 'LIMIT', 3)
    got = run(tmp_path, range(100), 'stands still')
    assert [(n, s) for n, s, _ in got] == [(n, n * n) for n in range(100)] and got[50][2] == os.getpid()
    err = capfd.readouterr().err
    assert 'no answer after 3 seconds' in err  # on a slow machine another helper may be late too
    assert gone(opened(tmp_path) - {os.getpid()})


def test_when_no_helper_can_start_everything_is_done_here(tmp_path, capfd):
    got = run(tmp_path, range(100), 'no start')
    assert got == [(n, n * n, os.getpid()) for n in range(100)]
    assert 'it cannot be opened here' in capfd.readouterr().err


def test_a_pages_own_error_is_raised_after_the_pages_before_it(tmp_path, capfd):
    got = []
    with pytest.raises(ZeroDivisionError, match='page 50'):
        for r in pagework.each(squares, (str(tmp_path), 'bad page'), range(100)):
            got.append(r[0])
    assert got == list(range(50)) and 'a helper process failed' not in capfd.readouterr().err
    assert gone(opened(tmp_path) - {os.getpid()})


def test_what_the_work_prints_goes_to_the_log_not_between_the_answers(tmp_path, capfd):
    assert [r[0] for r in run(tmp_path, range(60), 'talks')] == list(range(60))
    out, err = capfd.readouterr()
    assert out == '' and err.count('a line from page') == 60 and err.count('and another') == 60


def test_a_caller_that_stops_early_leaves_no_helper(tmp_path):
    it = pagework.each(squares, (str(tmp_path), 'slow'), range(1000))
    assert next(it)[0] == 0
    it.close()
    assert gone(opened(tmp_path) - {os.getpid()})


CALLER = """
import os, sys
sys.path[:0] = sys.argv[1:3]
os.environ["PAGEWORK_TEST"] = str(os.getpid())
import test_pagework as T
from lib import pagework, places
places.count = lambda cores=None: 3
for r in pagework.each(T.squares, (sys.argv[3], "slow"), range(int(sys.argv[4]))): print(r[2], flush=True)
"""


def caller(tmp_path, pages):
    return subprocess.Popen(
        [sys.executable, '-c', CALLER, HERE, os.path.dirname(os.path.abspath(__file__)), str(tmp_path), str(pages)],
        stdout=subprocess.PIPE,
        text=True,
    )


def test_a_killed_caller_leaves_no_helper(tmp_path):
    p = caller(tmp_path, 100000)
    assert p.stdout.readline().strip().isdigit()
    p.send_signal(signal.SIGKILL)
    p.communicate()
    assert opened(tmp_path) and gone(opened(tmp_path))


@pytest.mark.serial  # it counts processes that are ending: slow ones would be more
def test_two_callers_share_the_places_and_both_finish(tmp_path, monkeypatch):
    monkeypatch.setattr(pagework, 'SLICE', 0.2)
    ps = []
    for k in 'ab':
        (tmp_path / k).mkdir()
        ps.append(caller(tmp_path / k, 300))
    most = 0
    while any(p.poll() is None for p in ps):
        most = max(most, sum(map(alive, (opened(tmp_path / 'a') | opened(tmp_path / 'b')))))
        time.sleep(0.02)
    for p in ps:
        assert len(p.communicate()[0].split()) == 300 and p.returncode == 0
    assert 1 <= most <= 3 + 2  # at most 2 that have given their place back and are ending


def test_a_helper_does_not_write_the_steps_peak_memory(tmp_path, monkeypatch):
    monkeypatch.setenv('PEAK_FILE', str(tmp_path / 'peak'))
    run(tmp_path, range(60))
    assert not (tmp_path / 'peak').exists()
