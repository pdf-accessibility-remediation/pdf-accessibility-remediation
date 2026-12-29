"""test_places.py: lib/places.py, the places for page work that all PDFs on one Mac share (#227: the time per book).
- how many there are on 1 to 16 cores;
- never more at work than there are places, across processes and threads;
- a process that has no place is served although another one asks for places all the time;
- a process that stands in line itself still sees that another one waits, and knows that the places are shared;
- a process that is killed gives its places back; a folder that can't be used never stops the work, and the log says so once.
Each process writes down when it got and gave back a place, so nothing here depends on how fast the machine is.
"""

import os, signal, subprocess, sys, threading, time
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import places  # noqa: E402

# argv: folder, places, threads, seconds each place is held, pages, name. Writes "<name> + <time>" / "<name> - <time>" lines.
WORKER = """
import sys, threading, time
sys.path.insert(0, sys.argv[1])
from lib import places
places.count = lambda cores=None: int(sys.argv[2])
threads, hold, pages, name = int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
left, lock, out = list(range(pages)), threading.Lock(), []
def work():
    while True:
        with lock:
            if not left: return
            left.pop()
        with places.place():
            out.append(f"{name} + {time.monotonic()}"); time.sleep(hold); out.append(f"{name} - {time.monotonic()}")
print("ready", flush=True); sys.stdin.readline()
ts = [threading.Thread(target=work) for _ in range(threads)]
for t in ts: t.start()
for t in ts: t.join()
print("\\n".join(out), flush=True)
"""


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv('PAGE_PLACES', str(tmp_path / 'places'))


def start(n, threads, hold, pages, name):
    p = subprocess.Popen(
        [sys.executable, '-c', WORKER, HERE, str(n), str(threads), str(hold), str(pages), name],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert p.stdout.readline() == 'ready\n'
    return p


def go(*ps):
    """Lets the processes begin together; their lines in order of time: [(name, '+' or '-', time)]."""
    for p in ps:
        p.stdin.write('\n')
        p.stdin.flush()
    lines = [l.split() for p in ps for l in p.communicate(timeout=60)[0].splitlines()]
    return sorted(((n, s, float(t)) for n, s, t in lines), key=lambda x: (x[2], x[1] == '+'))


@pytest.mark.parametrize('cores,n', [(1, 1), (2, 1), (3, 2), (4, 3), (6, 4), (8, 6), (10, 6), (16, 6)])
def test_how_many_places_there_are(cores, n):
    assert places.count(cores) == n


def test_never_more_at_work_than_places_and_every_page_gets_one():
    ev = go(*(start(3, 5, 0.02, 12, f'book{k}') for k in range(3)))
    now = peak = 0
    for _, s, _ in ev:
        now += 1 if s == '+' else -1
        peak = max(peak, now)
    assert peak == 3 and sum(s == '+' for _, s, _ in ev) == 36


@pytest.mark.serial  # it compares how far two processes come in the same time
def test_a_second_book_is_served_while_a_first_one_asks_for_places_all_the_time():
    """The long book has five threads that ask again at once; the short one has a single page after another. It never waits for more
    than a few of the long book's pages, let alone for its end."""
    long_, short = start(2, 5, 0.03, 60, 'long'), start(2, 1, 0.03, 8, 'short')
    ev = go(long_, short)
    end_short = max(t for n, _, t in ev if n == 'short')
    starts = [t for n, s, t in ev if n == 'long' and s == '+']
    assert sum(t > end_short for t in starts) >= 20


def test_a_process_that_stands_in_line_itself_still_sees_that_another_one_waits(monkeypatch):
    """Two long books that both ask for one more place would otherwise keep theirs to the end, and a third book would wait until then."""
    import fcntl

    monkeypatch.setattr(places, 'count', lambda cores=None: 2)

    def until(true):
        end = time.monotonic() + 20
        while not true() and time.monotonic() < end:
            time.sleep(0.01)
        return true()

    done = threading.Event()
    with places.place():
        other = open(os.path.join(places.folder(), 'place1.lock'), 'a')
        fcntl.flock(other, fcntl.LOCK_EX)
        with open(os.path.join(places.folder(), 'turn.lock'), 'a') as line:  # another process is first in line
            fcntl.flock(line, fcntl.LOCK_EX)
            t = threading.Thread(target=lambda: places._take(done.is_set), daemon=True)
            t.start()
            assert until(places._mine.locked) and places.wanted() and places.shared()
        assert (
            until(lambda: places._first) and not places.wanted()
        )  # now this process is first: the other one is asked, not itself
        assert until(places.shared)  # but the places are still not its own alone
        done.set()
        t.join(20)
        other.close()
        assert not t.is_alive() and not places.wanted() and not places.shared()


def test_a_killed_process_gives_its_places_back():
    p = start(1, 1, 60, 1, 'killed')
    p.stdin.write('\n')
    p.stdin.flush()
    held = os.path.join(places.folder(), 'place0.lock')
    import fcntl

    def taken():
        try:
            with open(held, 'a') as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, FileNotFoundError):
            return os.path.exists(held)
        return False

    end = time.monotonic() + 30
    while not taken() and time.monotonic() < end:
        time.sleep(0.02)
    assert taken()
    p.send_signal(signal.SIGKILL)
    p.communicate()
    assert len(go(start(1, 1, 0, 2, 'next'))) == 4


def test_an_error_inside_gives_the_place_back(monkeypatch):
    monkeypatch.setattr(places, 'count', lambda cores=None: 1)
    with pytest.raises(ValueError):
        with places.place():
            raise ValueError
    done = []
    t = threading.Thread(target=lambda: done.append(places.place().__enter__()), daemon=True)
    t.start()
    t.join(10)
    assert len(done) == 1


def test_a_folder_that_cannot_be_used_never_stops_the_work_and_the_log_says_so_once(tmp_path, monkeypatch, capfd):
    monkeypatch.setattr(places, '_said', threading.Lock())  # as in a new process
    with places.place():
        pass
    assert capfd.readouterr().err == ''
    (tmp_path / 'file').write_text('')
    monkeypatch.setenv('PAGE_PLACES', str(tmp_path / 'file' / 'places'))
    done = []

    def work():
        for _ in range(3):
            with places.place():
                done.append(1)

    ts = [threading.Thread(target=work) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    err = capfd.readouterr().err
    assert (
        len(done) == 12
        and err.count('\n') == 1
        and "can't be used" in err
        and 'without that limit, with the same result' in err
    )
