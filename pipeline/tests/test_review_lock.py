"""test_review_lock.py: the review lock, reviews/.lock (#227): one holder at a time, freed however its holder ends, taken by --pin and by run_api.sh's
apply too. Made-up runs; no model, no network, no veraPDF.

    python -m pytest tests/test_review_lock.py -q

What is tested: a file left empty or cut off, a holder that is no review script, two starts at once on a lock left behind, two verdicts at the same moment, a holder that is killed while its
step goes on, --pin, a second start of run_api.sh (before anything runs, at the apply, and after the first has finished), an apply that is stopped, and a new
version whose move was interrupted.
"""

import json, os, signal, subprocess, sys, threading, time
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path[:0] = [HERE, PIPE]
import langpdf  # noqa: E402
from review import sessions as S  # noqa: E402
from webapp import jobs  # noqa: E402
from test_ocr_lost_evidence import cli  # noqa: E402
from test_review_sessions import run_folder  # noqa: E402


def lock(R):
    return S.P(str(R))['lock']


def left(R, text):
    os.makedirs(os.path.dirname(lock(R)), exist_ok=True)
    open(lock(R), 'w').write(text)


def until(f, s=60):
    end = time.monotonic() + s
    while not f():
        assert time.monotonic() < end, 'it did not happen in time'
        time.sleep(0.05)


def other(R, what='apply', then='time.sleep(120)'):
    """Another process that holds the run's lock, and whose command line names no review script."""
    p = subprocess.Popen(
        [
            sys.executable,
            '-c',
            f'import sys, time, subprocess; sys.path.insert(0, {PIPE!r})\nfrom review import sessions as S\nlk = S.Lock({str(R)!r}, {what!r}); print("held", flush=True)\n{then}',
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert p.stdout.readline() == 'held\n'
    return p


def files(R):
    return {
        os.path.relpath(os.path.join(d, n), R): open(os.path.join(d, n), 'rb').read()
        for d, _, ns in os.walk(R)
        for n in ns
        if n != '.lock'
    }


# ------------------------------------------------------------------ the lock itself
@pytest.mark.parametrize('text', ['', '{"pid": 1', '[]', '{}'])
def test_a_file_that_says_nothing_never_blocks_the_run(tmp_path, text):
    left(tmp_path, text)
    assert jobs.lock_holder(str(tmp_path)) is None
    with S.Lock(str(tmp_path), 'reopen'):
        assert json.load(open(lock(tmp_path)))['pid'] == os.getpid()
    assert not os.path.exists(lock(tmp_path))


def test_a_holder_that_is_no_review_script_is_never_taken_over(tmp_path):
    p = other(tmp_path)
    try:
        with pytest.raises(S.Refused, match=rf'another review of this run is running \(process {p.pid}, apply, since '):
            S.Lock(str(tmp_path), 'reopen')
        assert jobs.lock_holder(str(tmp_path))[:2] == (p.pid, 'apply') and jobs.lock_words(
            *jobs.lock_holder(str(tmp_path))[1:]
        ).startswith('This run is being applied')
        p.kill()
        p.wait()
        assert (
            os.path.exists(lock(tmp_path)) and jobs.lock_holder(str(tmp_path)) is None
        )  # left behind: nothing holds it
        S.Lock(str(tmp_path), 'reopen').release()
    finally:
        p.kill()
        p.wait()


def test_only_one_of_two_starts_takes_a_lock_left_behind(tmp_path):
    for k in range(60):
        left(tmp_path, json.dumps({'pid': 999999, 'what': 'reopen', 'since': ''}))
        got, no, b = [], [], threading.Barrier(2)

        def go():
            b.wait()
            try:
                got.append(S.Lock(str(tmp_path), 'apply'))
            except S.Refused as e:
                no.append(str(e))

        t = [threading.Thread(target=go) for _ in 'ab']
        [x.start() for x in t]
        [x.join() for x in t]
        assert (len(got), len(no)) == (1, 1), k
        got[0].release()


def test_two_verdicts_at_the_same_moment(tmp_path):
    """Both are recorded, one after the other, or the second is told that a review is running: never an error of the code (248r D10)."""
    from review import ocr as O
    import test_ocr_verdict as V

    R = V.run_folder(tmp_path)
    n = 0
    V.core.save(os.path.join(R, 'record.json'), {'document': {'file': 'book.pdf', 'pages': 3}, 'intake': {}})
    for k in range(30):
        ok, no, b = [], [], threading.Barrier(2)

        def go(who):
            b.wait()
            try:
                O.record(
                    R,
                    {'verdict': 'not approved', 'reviewer': who, 'reason': 'garbled'},
                    via='page',
                    say=lambda *a: None,
                )
                ok.append(who)
            except Exception as e:
                no.append(e)

        t = [threading.Thread(target=go, args=(w,)) for w in ('Kim', 'Lee')]
        [x.start() for x in t]
        [x.join() for x in t]
        assert ok and all(isinstance(e, S.Refused) and 'another review of this run is running' in str(e) for e in no), (
            k,
            no,
        )
        n += len(ok)
    rv = json.load(open(os.path.join(R, '_intake', 'intake.json')))['review']
    assert len(rv['history']) + 1 == n  # none is lost


def test_the_step_of_a_killed_holder_still_holds_it(tmp_path):
    """The step writes the new result: a start beside it would mix two results."""
    go = tmp_path / 'go'
    at = tmp_path / 'at'
    step = f'import os, time\nopen({str(at)!r}, "w").close()\nwhile not os.path.exists({str(go)!r}): time.sleep(.05)'
    p = other(tmp_path, then=f'S._run(["-c", {step!r}], lambda *a: None, "step")')
    try:
        until(at.exists)
        p.kill()
        p.wait()
        with pytest.raises(S.Refused, match='another review'):
            S.Lock(str(tmp_path), 'apply')
    finally:
        p.kill()
        p.wait()
        go.write_text('')  # the step ends, whatever failed above
    until(lambda: jobs.lock_holder(str(tmp_path)) is None)
    S.Lock(str(tmp_path), 'apply').release()


def test_the_holder_itself_is_not_told_that_someone_else_holds_it(tmp_path):
    with S.Lock(str(tmp_path), 'clear'):
        assert jobs.lock_holder(str(tmp_path)) is None
    assert not os.path.exists(os.path.dirname(lock(tmp_path)))  # the folder made for it goes too


# ------------------------------------------------------------------ --pin
def test_pin_is_refused_while_the_run_is_held_and_holds_it_itself(tmp_path, monkeypatch, capsys):
    import review_workorder as W

    R, *_ = run_folder(tmp_path)
    p = other(R, 'reopen')
    was = files(R)
    try:
        r = cli(R, '--pin')
    finally:
        p.kill()
        p.wait()
    assert r.returncode != 0 and 'another review of this run is running' in r.stderr and files(R) == was
    held = []
    monkeypatch.setattr(S, 'pin', lambda *a: held.append(json.load(open(lock(R)))['what']) or 'pinned')
    monkeypatch.setattr(sys, 'argv', ['review_workorder.py', str(R), '--pin'])
    W.main()
    assert (
        held == ['pin']
        and jobs.lock_holder(str(R)) is None
        and jobs.lock_words('pin', None).startswith('This run is being made ready to review again')
    )


# ------------------------------------------------------------------ run_api.sh
@pytest.fixture
def start(tmp_path):
    """start(name, stop) -> (process, reached(), go(), log()): run_api.sh on one made-up book in the folder run/, held just before the first command that names `stop`."""
    src = langpdf.build(str(tmp_path / 'book.pdf'), [{'font': 'F3', 'text': 'The temple of Onjōji and mappō.'}])
    bin_ = tmp_path / 'bin'
    bin_.mkdir()
    ps = []
    (tmp_path / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'none/none',
                'choices': [
                    {
                        'message': {'content': json.dumps({'document': {'lang': 'en', 'title': 'Synthetic'}})},
                        'finish_reason': 'stop',
                    }
                ],
                'usage': {'cost': 0},
            }
        )
    )
    (bin_ / 'python3').write_text(
        f'#!/bin/bash\nif [[ -n ${{HOLD_AT:-}} && "$*" == *"$HOLD_AT"* ]]; then touch "$HOLD.at"; while [[ ! -f $HOLD.go ]]; do sleep .05; done; fi\nexec {sys.executable!r} "$@"\n'
    )
    (bin_ / 'python3').chmod(0o755)

    def go(name, stop='apply.py'):
        h = tmp_path / name
        env = {k: v for k, v in os.environ.items() if k not in ('AUTO', 'FROM', 'LANG_REPLY', 'LANG_TAGS', 'REVIEW')}
        env.update(
            VERAPDF='off',
            RUN_DIR=str(tmp_path / 'run'),
            RUNS_DIR=str(tmp_path / 'runs'),
            REPLY=str(tmp_path / 'reply.txt'),
            INTAKE='off',
            OPENROUTER_API_KEY='test-not-a-key',
            PATH=f'{bin_}{os.pathsep}{os.environ["PATH"]}',
            HOLD=str(h),
            HOLD_AT=stop,
            **{k: 'http://127.0.0.1:9' for k in ('HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy', 'http_proxy')},
        )
        p = subprocess.Popen(
            ['bash', 'run_api.sh', src, 'book', 'l1'],
            cwd=PIPE,
            env=env,
            stdout=open(f'{h}.log', 'w'),
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        ps.append(p)
        return (
            p,
            lambda: until(lambda: os.path.exists(f'{h}.at') or p.poll() is not None, 300),
            lambda: open(f'{h}.go', 'w').close(),
            lambda: open(f'{h}.log').read(),
        )

    yield go
    for p in ps:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        p.wait()


def test_a_second_start_is_refused_while_the_first_applies(tmp_path, start):
    R = tmp_path / 'run'
    late, reached, go_late, late_log = start('late', '--response-file')
    reached()
    assert late.poll() is None, late_log()  # it has passed the first look
    p, reached, go, log = start('first')
    reached()
    assert p.poll() is None, log()
    assert jobs.lock_holder(str(R))[:2] == (p.pid, 'apply') and cli(R, '--pin').returncode != 0
    was = files(R)
    q, _, _, qlog = start('second', '')
    assert (
        q.wait(120) == 1
        and f'refused: another review of this run is running (process {p.pid}, apply' in qlog()
        and files(R) == was
    )
    go_late()
    assert late.wait(120) == 1 and 'Nothing was changed.' in late_log() and '4/5 apply' not in late_log(), (
        late_log()
    )  # and again at the apply
    go()
    assert p.wait(300) == 0, log()
    assert (R / 'record.json').exists() and not os.path.exists(lock(R))  # nothing left behind


def test_a_start_that_was_overtaken_leaves_the_finished_run_as_it_is(tmp_path, start):
    """The late one is at the door when the first one ends: the lock is free, and the run is finished."""
    R = tmp_path / 'run'
    late, reached, go_late, late_log = start('late', 'take_fd')
    reached()
    assert late.poll() is None, late_log()
    p, _, _, log = start('first', '')
    assert p.wait(300) == 0, log()
    was = files(R)
    go_late()
    assert (
        late.wait(120) == 1
        and 'already holds a finished run: it was applied while this start was getting ready' in late_log()
    ), late_log()
    assert files(R) == was and not os.path.exists(lock(R))


def test_a_stopped_apply_frees_the_run(tmp_path, start):
    R = tmp_path / 'run'
    p, reached, go, log = start('first')
    reached()
    assert jobs.lock_holder(str(R)), log()
    os.killpg(p.pid, signal.SIGKILL)
    p.wait()
    until(lambda: jobs.lock_holder(str(R)) is None)
    q, _, _, qlog = start('second', '')
    assert q.wait(300) == 0, qlog()
    assert (R / 'record.json').exists()


# ------------------------------------------------------------------ an interrupted save
def test_a_session_whose_result_was_moved_in_is_applied_once(tmp_path):
    R, rec, *_ = run_folder(tmp_path)
    R = str(R)
    W = S.P(R)['work']
    os.makedirs(W)
    S.save(os.path.join(W, 'record.json'), dict(rec, written='new'))
    open(os.path.join(W, 'book_remediated.pdf'), 'w').write('new result')
    S.save_session(R, {'id': '002', 'status': 'finished'})
    V = os.path.join(S.P(R)['versions'], 'ai')
    os.makedirs(V)
    S.save(os.path.join(V, 'record.json'), rec)
    S.save(S.P(R)['promoting'], {'to': '002', 'from': 'ai', 'out': 'book_remediated.pdf', 'stage': 'save old'})
    S.promote(R, None, None, say=lambda *a: None)
    s = S.session(R, '002')
    assert s['status'] == 'applied' and s['version'] == {
        'id': '002',
        'pdf_sha256': S.sha_file(os.path.join(R, 'book_remediated.pdf')),
    }
