"""test_conftest.py: tests/conftest.py's own checks, with one process and with pytest-xdist's workers (227-deferrals-audit, tests side by side).

    python -m pytest tests/test_conftest.py -q

A copy of conftest.py in a made-up repository, with small test files beside it, each run in a pytest of its own:
- a stop of apply.py written after the last test's own check fails the run, in a worker too (a worker's exit status is lost);
- a stop during a test fails that test and no other;
- a row in the real cost history fails the run where there was no file; beside a real run it is mentioned;
- the workers share the places for page work and the auto-tagger's slots, and each has its own record of stops;
- workers whose main process never loaded conftest.py stop the run.
"""

import os, re, shutil, subprocess, sys
import pytest
import conftest as C

HERE = os.path.dirname(os.path.abspath(__file__))
OK = 'def test_{}(): pass\n'
LATE = """import os, pytest
@pytest.fixture(scope='session', autouse=True)
def a_draft_that_ends_after_the_last_test():
    yield
    with open(os.environ['APPLY_TREE_STALE_LOG'], 'a') as f: f.write('TREE INDEX STALE: made up, used by a draft\\n')
def test_late(): pass
"""
DURING = """import os
def test_before(): pass
def test_stops():
    with open(os.environ['APPLY_TREE_STALE_LOG'], 'a') as f: f.write('TREE INDEX STALE: made up, used by a trial run\\n')
def test_after(): pass
"""
PAYS = """import os
def test_pays():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'runs'); os.makedirs(p, exist_ok=True)
    with open(os.path.join(p, '.cost-history.jsonl'), 'a') as f: f.write('{"kind": "made up"}\\n')
"""
SAYS = """import os
def test_says_{0}():
    with open(os.path.join(os.path.dirname(__file__), 'said-{0}'), 'w') as f:
        f.write('\\n'.join(os.environ[k] for k in ('PYTEST_XDIST_WORKER', 'PAGE_PLACES', 'INTAKE_TAGGER_LOCKS', 'APPLY_TREE_STALE_LOG')))
"""


def suite(root, conftest=os.path.join(HERE, 'conftest.py'), **files):
    T = root / 'pipeline' / 'tests'
    T.mkdir(parents=True)
    shutil.copy(conftest, T / 'conftest.py')
    (T.parent / 'webapp').mkdir()  # conftest.py guards the app's credit read for every test
    (T.parent / 'webapp' / 'credit.py').write_text('def check(timeout=30): ...\n')
    for n, text in files.items():
        (T / f'test_{n}.py').write_text(text)
    return T


def run(root, *args):
    """pytest in the made-up repository, as a person starts it: nothing of the run that this test belongs to."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTEST_', 'PDFREM_'))}
    r = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return r.returncode, r.stdout + r.stderr


WAYS = pytest.mark.parametrize('n', [(), ('-n', '2', '--dist', 'loadfile')], ids=['one process', 'two workers'])


@WAYS
def test_a_stop_after_the_last_test_fails_the_run(tmp_path, n):
    """The fault this file was written for: with workers, the run ended with 0."""
    suite(tmp_path, late=LATE, ok=OK.format('ok'))
    code, out = run(tmp_path, *n, 'pipeline/tests')
    assert '2 passed' in out and code == 1 and 'TREE INDEX STALE: made up, used by a draft' in out, out


@WAYS
def test_a_clean_run_ends_with_0(tmp_path, n):
    suite(tmp_path, a=OK.format('a'), b=OK.format('b'))
    code, out = run(tmp_path, *n, 'pipeline/tests')
    assert code == 0 and '2 passed' in out and 'STALE' not in out and 'cost history' not in out, out


@WAYS
def test_a_stop_during_a_test_fails_that_test_only(tmp_path, n):
    suite(tmp_path, during=DURING, **{f'x{k}': OK.format(k) for k in range(6)})
    code, out = run(tmp_path, *n, 'pipeline/tests')
    assert code == 1 and re.findall(r'^(?:ERROR|FAILED) \S+::(\w+)', out, re.M) == ['test_stops'], out


@WAYS
def test_a_row_in_the_real_cost_history_fails_the_run_where_there_was_none(tmp_path, n):
    suite(tmp_path, pays=PAYS, ok=OK.format('ok'))
    code, out = run(tmp_path, *n, 'pipeline/tests')
    assert '2 passed' in out and code == 1 and 'a test wrote to the real cost history' in out, out


@WAYS
def test_a_row_added_beside_a_real_run_is_mentioned(tmp_path, n):
    """A paid run on this computer writes its rows while the tests run: that failed them."""
    suite(tmp_path, pays=PAYS, ok=OK.format('ok'))
    (tmp_path / 'runs').mkdir()
    (tmp_path / 'runs' / '.cost-history.jsonl').write_text('{"kind": "older"}\n')
    code, out = run(tmp_path, *n, 'pipeline/tests')
    assert code == 0 and 'note: 1 row added to the real cost history' in out, out


@pytest.mark.parametrize(
    'was,now,wrong,said',
    [
        (None, None, False, ''),
        (None, b'', True, ''),
        (b'a\n', b'a\n', False, ''),
        (b'a\n', b'a\nb\nc\n', False, '2 rows'),
        (b'a\nb\n', b'a\n', True, ''),
        (b'a\n', b'x\nb\n', True, ''),
        (b'a\n', None, True, ''),
    ],
)
def test_what_counts_as_a_changed_cost_history(was, now, wrong, said):
    bad, note = C.ledger_faults(was, now)
    assert bool(bad) == wrong and (said in note if said else not note)


def test_the_workers_share_the_places_and_keep_their_own_record_of_stops(tmp_path):
    T = suite(tmp_path, a=SAYS.format('a'), b=SAYS.format('b'))
    code, out = run(tmp_path, '-n', '2', '--dist', 'loadfile', 'pipeline/tests')
    assert code == 0, out
    (w1, places1, slots1, log1), (w2, places2, slots2, log2) = ((T / f'said-{k}').read_text().split('\n') for k in 'ab')
    assert w1 != w2 and places1 == places2 and slots1 == slots2 and log1 != log2 and w1 in log1 and w2 in log2
    assert os.path.dirname(places1) == os.path.dirname(slots1) == os.path.dirname(log1) != os.path.dirname(C._STALE_LOG)


def test_workers_without_the_main_process_stop_the_run(tmp_path):
    """pytest -n started at the top without naming the tests: the main process doesn't load conftest.py, so nobody would read the workers' records."""
    suite(tmp_path, ok=OK.format('ok'))
    code, out = run(tmp_path, '-n', '2')
    assert code != 0 and 'passed' not in out and 'name the tests' in out, out


def test_the_tests_never_use_the_computers_own_places_and_slots():
    import intake
    from lib import places

    assert places.folder() == os.path.join(C._RUN, 'page-places') and intake.TAGGER_LOCKS == os.path.join(
        C._RUN, 'tagger-slots'
    )
