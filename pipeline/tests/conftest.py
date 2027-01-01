"""conftest.py: puts pipeline/ on sys.path, so the tests import the shared modules as the scripts do (from lib import X).

    cd pipeline && python -m pytest tests -q                          one process
    cd pipeline && tools/repotests.sh -n 4 tests/test_x.py …          several (pytest-xdist), then the `serial` tests alone

With several processes, the main one makes the run's folder and reads the workers' records at the end; it runs no test itself.
"""

import os, signal, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# A script's background command starts with Ctrl+C ignored, and so would every process the tests start: the Ctrl+C tests then
# failed, and a test that didn't stop its process left it running for days.
if signal.getsignal(signal.SIGINT) is signal.SIG_IGN:
    signal.signal(signal.SIGINT, signal.default_int_handler)

import glob, tempfile, urllib.request, pytest

# One folder for the whole run. pytest-xdist's workers take it over from the main process, which has loaded this file before it
# starts them. A worker without it (pytest started where this file isn't found first) stops: what it finds would reach nobody.
_WORKER = os.environ.get('PYTEST_XDIST_WORKER')
if not _WORKER:
    os.environ['PDFREM_TEST_RUN'] = tempfile.mkdtemp(prefix='pdfrem-tests-')
elif not os.environ.get('PDFREM_TEST_RUN'):
    raise RuntimeError(
        'with -n, name the tests (pytest -n 4 pipeline/tests), so that the main process loads tests/conftest.py'
    )
_RUN, _ME = os.environ['PDFREM_TEST_RUN'], _WORKER or 'main'

# No test may add to the real cost history (runs/.cost-history.jsonl: lib/costhistory.py). Set here, at import, so it covers a
# paid call driven in this process against the fake OpenRouter as well as every child process. ledger_faults() proves it.
_REAL_LEDGER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'runs', '.cost-history.jsonl'
)
os.environ['COST_HISTORY'] = os.path.join(_RUN, f'cost-history-{_ME}.jsonl')

# The tests have places for page work of their own (lib/places.py): they never wait for a run on this computer, and no run waits
# for them. The same for the auto-tagger's slots (intake.py). All workers share the two folders, so four of them start no more
# helpers and taggers than one.
os.environ['PAGE_PLACES'] = os.path.join(_RUN, 'page-places')
os.environ['INTAKE_TAGGER_LOCKS'] = os.path.join(_RUN, 'tagger-slots')

# apply.py's check mode (#93 (improve performance: home and batch pages, first-time "Review Again", and PDF pipeline step
# timing), Part 3, C2) for the whole suite, every child process included: wherever apply.py would use its kept tag-tree
# index, it walks again and compares, and stops with the line "TREE INDEX STALE: …" on any difference. Each stop is also
# written to the file below, so a stop inside a trial run, a draft or a pipeline a test only half reads still fails the
# session (review 12 M3). Production runs never set these. Each worker has a file of its own, so a stop fails the test it
# belongs to; the main process reads all of them at the end.
_STALE_LOG = os.path.join(_RUN, f'tree-index-stale-{_ME}.log')
os.environ['APPLY_TREE_CHECK'] = '1'
os.environ['APPLY_TREE_STALE_LOG'] = _STALE_LOG


def _read(path, mode='r'):
    if not os.path.exists(path):
        return b'' if 'b' in mode else ''
    with open(path, mode, encoding=None if 'b' in mode else 'utf-8') as f:
        return f.read()


def pytest_configure(config):
    config.addinivalue_line(
        'markers',
        'serial: measures time or looks at the whole computer, so nothing else may run beside it (tools/repotests.sh runs these last, alone)',
    )


@pytest.fixture(autouse=True)
def apply_never_used_a_stale_tree_index():
    """Fails the test during which any apply.py it started stopped in the check mode."""
    before = len(_read(_STALE_LOG))
    yield
    new = _read(_STALE_LOG)[before:]
    assert not new, 'apply.py stopped in its check mode (TREE INDEX STALE):\n' + new


_URLOPEN = urllib.request.urlopen


@pytest.fixture(autouse=True)
def no_real_credit_read(monkeypatch):
    """A paid click can read the credit again (webapp/spend.py beside_others). No test may ask the real service, with the key of this computer."""
    from webapp import credit

    check = credit.check

    def guarded(timeout=30):
        assert urllib.request.urlopen is not _URLOPEN or not credit._key(), 'this test would read the real credit'
        return check(timeout)

    monkeypatch.setattr(credit, 'check', guarded)


def _ports():
    """tests/ports.py, under each name that a test imported it by: Python keeps a copy of its own for each."""
    return [sys.modules[name] for name in ('ports', 'tests.ports') if name in sys.modules]


@pytest.fixture(autouse=True)
def no_review_page_left_running():
    """Ends the review pages that the test started and didn't stop (tests/ports.py). One that a fixture of the whole file started before stays."""
    before = [thread for ports in _ports() for thread in ports.running()]
    yield
    left = [port for ports in _ports() for port in ports.stop_left(before)]
    assert not left, f'a review page that the test started does not end (port {left})'


def ledger_faults(was, now):
    """(what is wrong, what to mention) about the real cost history: its content when the tests began (None: no file) and now. Without
    a file, as in CI, any row is a test's. With one, a real run on this computer may add rows meanwhile: they are mentioned, and
    only a file whose earlier rows changed is wrong."""
    if was is None:
        return ('a test wrote to the real cost history (runs/.cost-history.jsonl)' if now is not None else ''), ''
    if now is None or not now.startswith(was):
        return 'the rows that the real cost history (runs/.cost-history.jsonl) had before the tests changed', ''
    n = now[len(was) :].count(b'\n')
    return (
        '',
        f'{n} row{"s" if n > 1 else ""} added to the real cost history (runs/.cost-history.jsonl) during the tests: by a run on this computer, or by a test. Without such a run, find the test.'
        if n
        else '',
    )


def _ledger():
    return _read(_REAL_LEDGER, 'rb') if os.path.exists(_REAL_LEDGER) else None


_LEDGER_WAS = None if _WORKER else _ledger()  # this run's own copy


@pytest.hookimpl(trylast=True)  # after pytest-xdist has ended its workers
def pytest_sessionfinish(session, exitstatus):
    """review 14 L3: a stop written after the last test's own check (a draft or trial run still finishing in another
    thread or process when its test ended) fails the session too: the stale logs must be empty at the very end. A worker's
    exit status is lost, so the main process reads every worker's log."""
    if _WORKER:
        return
    wrong = []
    for f in sorted(glob.glob(os.path.join(_RUN, 'tree-index-stale-*.log'))):
        if _read(f):
            wrong.append(
                f'apply.py stopped in its check mode (TREE INDEX STALE) during the session ({os.path.basename(f)[17:-4]}):\n{_read(f)}'
            )
    bad, said = ledger_faults(_LEDGER_WAS, _ledger())
    if bad:
        wrong.append(bad + '\n')
    if wrong:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    if wrong or said:
        sys.stderr.write('\n' + ''.join(wrong) + (said and f'note: {said}\n'))


@pytest.fixture(autouse=True)
def own_cost_history(tmp_path, monkeypatch):
    """Each test its own ledger, so one test's fake paid calls never enter the 80-call window of the next."""
    monkeypatch.setenv('COST_HISTORY', str(tmp_path / '.cost-history.jsonl'))


@pytest.fixture
def limits_of_2026_11(monkeypatch):
    """The limits these tests' scenarios were written for: $5 per PDF and $4 for the language step (the defaults until
    2026-11-14; then $8 and $6; since #155 $50 and $25, tested in test_costs.py). In this process (DEFAULT_LIMITS and its
    alias DEFAULT_LANGUAGE_USD, a copy taken at import) and, through BOOK_MAX_USD and LANGUAGE_MAX_USD, in every child it
    starts."""
    from lib import costs

    monkeypatch.setitem(costs.DEFAULT_LIMITS, 'per_book_usd', 5.0)
    monkeypatch.setitem(costs.DEFAULT_LIMITS, 'language_usd', 4.0)
    monkeypatch.setattr(costs, 'DEFAULT_LANGUAGE_USD', 4.0)
    monkeypatch.setenv('BOOK_MAX_USD', '5')
    monkeypatch.setenv('LANGUAGE_MAX_USD', '4')
