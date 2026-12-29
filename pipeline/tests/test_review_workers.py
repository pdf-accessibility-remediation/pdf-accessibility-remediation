"""The review server's background work ends in order (review/workers.py), and what it makes is shown only while it is wanted."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import ports
import pytest
from ports import serving
from test_review_acrobat import R, stop  # noqa: F401
from test_review_ahead import get, jobs, until  # noqa: F401

from lib import c2groups, headgroups
from review import boxes, core, server
from review.workers import Workers


def sleeper() -> subprocess.Popen:
    return subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])


# ------------------------------------------------------------------ the workers
def test_nothing_starts_after_closing_and_everything_is_waited_for():
    workers, ended = Workers(), []

    def work(name: str) -> None:
        until(workers.closing)
        ended.append(name)

    assert workers.start(work, 'a') and workers.start(work, 'b')
    assert workers.join(0.1) is False and ended == []  # both still work
    workers.close()
    assert workers.join(5) and sorted(ended) == ['a', 'b']
    assert workers.closing() and workers.start(work, 'c') is False and len(ended) == 2


def test_closing_stops_the_processes_also_one_that_comes_late():
    workers, early, late = Workers(), sleeper(), sleeper()
    workers.hold('boxes', early)
    workers.close()
    assert early.poll() is not None
    workers.hold('boxes', late)
    assert late.wait(5) != 0


# ------------------------------------------------------------------ the server
def ask(port: int, path: str, host: str | None = None, whole: bool = True) -> int:
    request = urllib.request.Request(f'http://127.0.0.1:{port}{path}', headers={'Host': host or f'127.0.0.1:{port}'})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            if whole:
                answer.read()
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


@pytest.fixture
def long_page(tmp_path, monkeypatch) -> None:
    """A page longer than what the system keeps for a slow reader, so that a browser that goes away always cuts it off."""
    page = tmp_path / 'long.html'
    with open(server.PAGE, encoding='utf-8') as f:
        page.write_text(f.read() + f'<!--{"x" * 20_000_000}-->', encoding='utf-8')
    monkeypatch.setattr(server, 'PAGE', str(page))


def test_a_server_that_a_test_leaves_running_is_ended_with_it(R, jobs):  # noqa: F811
    """Left alone, it would start its heavy jobs 20 seconds later, in the middle of another test."""
    before = ports.running()
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    assert (
        t in ports.running() and ports.stop_left([*before, t]) == [] and t.is_alive()
    )  # one that was there before the test stays
    assert ports.stop_left(before) == [] and not t.is_alive() and t not in ports.running() and jobs == []


def test_a_closed_review_refuses_a_late_request_at_once(R, jobs):  # noqa: F811
    """Its port was still open after Finish, so another window's request waited for an answer that never came."""
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    kept = [
        srv for thread, srv in ports._served if thread is t
    ]  # held here, so that no cleaning up of memory closes it
    stop(t.port, t)
    assert kept and not t.is_alive()
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(('127.0.0.1', t.port), timeout=5)


def test_a_page_that_was_refused_or_cut_off_is_no_first_page(R, jobs, long_page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, 'FIRST_PAGE_WAIT', 60)
    monkeypatch.setattr(server, 'QUIET', 0.1)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    try:
        assert ask(t.port, '/', host='elsewhere.example') == 403
        assert ask(t.port, '/', whole=False) == 200  # the browser goes away while the page is on its way
        time.sleep(0.6)
        assert jobs == []
        assert ask(t.port, '/') == 200 and ask(t.port, '/') == 200
        assert until(lambda: {'boxes', 'suggested'} <= set(jobs))
        assert (jobs.count('boxes'), jobs.count('suggested')) == (1, 1)
    finally:
        stop(t.port, t)


def test_the_suggested_groups_wait_for_the_lines_that_look_like_headings(R, jobs, monkeypatch):  # noqa: F811
    """A run from before the audit kept these lines: they are read in the background, and the groups are made with them."""
    lines, reading, seen = {'lines': []}, threading.Event(), []
    monkeypatch.setattr(core, 'group_lines', lambda R: lines if reading.is_set() else None)

    def read_lines(*a, **k) -> bool:
        time.sleep(0.5)
        reading.set()
        return True

    monkeypatch.setattr(core, 'group_lines_file', read_lines)
    real = core.suggested_job
    monkeypatch.setattr(core, 'suggested_job', lambda *a, **k: (seen.append(reading.is_set()), real(*a, **k))[1])
    monkeypatch.setattr(headgroups, 'addable', lambda *a, **k: [])
    monkeypatch.setattr(headgroups, 'widen', lambda *a, **k: None)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    try:
        assert (
            json.loads(get(t.port, '/suggested-groups'))['state'] == 'preparing'
        )  # asked for first, and the request itself doesn't wait
        assert until(lambda: json.loads(get(t.port, '/suggested-groups'))['state'] == 'ready') and seen == [True]
        assert json.loads(get(t.port, '/heading-groups'))['state'] == 'ready'
    finally:
        stop(t.port, t)


def test_the_groups_come_also_when_the_lines_cannot_be_read(R, jobs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, 'group_lines', lambda R: None)
    monkeypatch.setattr(core, 'group_lines_file', lambda *a, **k: False)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    try:
        assert until(lambda: json.loads(get(t.port, '/suggested-groups'))['state'] == 'ready')
        assert json.loads(get(t.port, '/heading-groups'))['state'] == 'failed'
    finally:
        stop(t.port, t)


def test_closing_waits_for_the_work_before_its_folder_goes(R, jobs, monkeypatch):  # noqa: F811
    said, folder = [], []

    def slow(job: str, at: str, hold=None) -> dict:
        folder.append(os.path.dirname(job))
        process = sleeper()
        hold(process)
        process.wait()
        time.sleep(0.3)
        said.append(os.path.isdir(folder[0]))
        return {'groups': [], 'outline': []}

    monkeypatch.setattr(c2groups, 'apart', slow)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False, start_at_once=True))
    assert until(lambda: folder)
    time.sleep(0.2)
    stop(t.port, t)
    t.join(10)
    assert not t.is_alive() and said == [True] and not os.path.exists(folder[0])


def test_boxes_of_an_older_state_never_replace_newer_ones(R, jobs, monkeypatch):  # noqa: F811
    """The boxes of the first state take long; meanwhile a choice is saved, so they are those of a state that is gone."""
    go, made = threading.Event(), []

    def worked(kind, pdf, before, spots, rects, folder, hold):
        made.append(kind)
        if len(made) == 1:
            go.wait(10)
        return {'pages': {}, 'not_shown': {}, 'skipped_pages': [], 'dashed': True, 'flags': {'n': len(made)}}, {
            boxes.FRAMES: {}
        }

    monkeypatch.setattr(boxes, 'apart', worked)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False, start_at_once=True))
    try:
        assert until(lambda: made)
        core.save(
            os.path.join(str(R), 'review_decisions.json'),
            {'reviewer': 'Kim', 'decisions': {}, 'additions': [], 'saved_at': '2026-12-27T10:00:00.000Z'},
        )
        go.set()
        assert until(lambda: json.loads(get(t.port, '/boxes')).get('state') == 'ready')
        assert len(made) == 2  # worked out again for what is saved now
    finally:
        go.set()
        stop(t.port, t)


def test_an_answer_that_nobody_reads_holds_no_lock(R, jobs, monkeypatch):  # noqa: F811
    """One window presses a button and doesn't take the answer, which holds all the saved choices. What another window asks for is answered meanwhile."""
    core.save(
        os.path.join(str(R), 'review_decisions.json'),
        {'reviewer': 'Kim', 'decisions': {}, 'additions': [], 'session_notes': 'y' * 20_000_000},
    )  # more than the system keeps for a slow reader
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    raw = json.dumps({'reviewer': 'Kim', 'group': 'g'}).encode()
    head = f'POST /suggested HTTP/1.0\r\nHost: 127.0.0.1:{t.port}\r\nContent-Type: application/json\r\nContent-Length: {len(raw)}\r\n\r\n'.encode()
    with socket.create_connection(('127.0.0.1', t.port)) as slow:
        slow.sendall(head + raw)
        slow.recv(100)  # it began to answer
        start = time.monotonic()
        request = urllib.request.Request(
            f'http://127.0.0.1:{t.port}/version?typing=B', headers={'Host': f'127.0.0.1:{t.port}'}
        )  # takes the same lock
        with urllib.request.urlopen(request, timeout=10) as answer:
            assert answer.status == 200 and time.monotonic() - start < 5
    stop(t.port, t)
