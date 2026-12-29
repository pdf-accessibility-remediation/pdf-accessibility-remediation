"""test_repotests.py: how the unit tests are started: tools/repotests.sh, tools/shard_tests.py and the CI files that use them
(227-deferrals-audit, tests side by side).

    python -m pytest tests/test_repotests.py -q

repotests.sh runs in a made-up pipeline/ with small test files:
- no test file, or a name that doesn't exist, starts nothing; more than 70 files need --full;
- the numbers of tests and files it says; pytest's own exit code, with workers too;
- with -n, the tests marked "serial" run after the others and in no worker.
shard_tests.py: every test file is in exactly one part, and the parts take about the same time.
ports.py: a review page that never starts is ended.
"""

import os, re, shutil, signal, subprocess, sys, textwrap
import pytest
from ports import printed_port

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from tools import shard_tests as S  # noqa: E402

CONF = 'def pytest_configure(config): config.addinivalue_line("markers", "serial: alone")\n'
SAYS = """import os, pytest
def said(n): open(os.path.join(os.path.dirname(__file__), 'said'), 'a').write(n + ' ' + os.environ.get('PYTEST_XDIST_WORKER', 'alone') + '\\n')
@pytest.mark.serial
def test_first(): said('serial')
def test_second(): said('other')
"""
OK, BAD = 'def test_{}(): pass\n', 'def test_bad(): assert 0\n'
BAD_ALONE = 'import pytest\n@pytest.mark.serial\ndef test_bad(): assert 0\ndef test_ok(): pass\n'


@pytest.fixture
def pipe(tmp_path):
    P = tmp_path / 'pipeline'
    (P / 'tools').mkdir(parents=True)
    (P / 'tests').mkdir()
    shutil.copy(os.path.join(HERE, 'tools', 'repotests.sh'), P / 'tools')
    (P / 'tests' / 'conftest.py').write_text(CONF)
    return P


def put(P, **files):
    for n, text in files.items():
        (P / 'tests' / f'test_{n}.py').write_text(text)


def go(P, *args):
    """The script started from another folder, as a person starts it: nothing of the run that this test belongs to."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTEST_', 'PDFREM_'))}
    env['PATH'] = os.path.dirname(sys.executable) + os.pathsep + env['PATH']
    r = subprocess.run(
        ['bash', str(P / 'tools' / 'repotests.sh'), *args],
        cwd=P.parent,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return r.returncode, r.stdout, r.stderr


# ------------------------------------------------------------------ what it refuses
@pytest.mark.parametrize('args', [(), ('--full',), ('-n', '4', '--dist', 'loadfile'), ('--full', '-q', '-k', 'tests')])
def test_an_empty_list_starts_nothing(pipe, args):
    """pytest without a file runs the whole suite."""
    put(pipe, a=OK.format('a'))
    code, out, err = go(pipe, *args)
    assert (code, out) == (64, '') and 'name the test files' in err


def test_a_name_that_does_not_exist_starts_nothing(pipe):
    put(pipe, a=OK.format('a'))
    code, out, err = go(pipe, 'tests/test_a.py', 'tests/test_b.py')
    assert (code, out) == (64, '') and 'no such test file: tests/test_b.py' in err


def test_more_than_70_files_need_full(pipe):
    put(pipe, **{f'n{k:02d}': OK.format(k) for k in range(71)})
    code, out, err = go(pipe, 'tests')
    assert code == 64 and out == '71 tests in 71 files\n' and '71 test files are more than 70: add --full' in err
    code, out, _ = go(pipe, '--full', '-q', 'tests')
    assert code == 0 and '71 passed' in out
    (pipe / 'tests' / 'test_n70.py').unlink()
    code, out, _ = go(pipe, '-q', 'tests')
    assert code == 0 and '70 passed' in out


def test_m_and_n_are_not_taken_together(pipe):
    put(pipe, a=SAYS)
    code, out, err = go(pipe, '-n', '2', '-m', 'serial', 'tests/test_a.py')
    assert (code, out) == (64, '') and '-m cannot be used with -n' in err


@pytest.mark.parametrize(
    'how',
    [('--junitxml', 'out.xml'), ('--junit-xml', 'out.xml'), ('--junitxml=out.xml',), ('--junit-xml=out.xml',)],
    ids=' '.join,
)
def test_a_report_and_n_are_not_taken_together(pipe, how):
    """The second run's report would replace the first's, failures included. Without -n there is one run."""
    put(pipe, a=BAD_ALONE)
    code, out, err = go(pipe, '-n', '2', *how, 'tests/test_a.py')
    assert (code, out) == (64, '') and '--junitxml cannot be used with -n' in err and not (pipe / 'out.xml').exists()
    assert go(pipe, *how, 'tests/test_a.py')[0] == 1 and 'failures="1"' in (pipe / 'out.xml').read_text()


@pytest.mark.parametrize('option', ['--junitxml', '--junit-xml', '--confcutdir', '--log-file', '--log-level', '-r'])
def test_the_value_of_an_option_is_not_a_test_file(pipe, option):
    """Even when a file has its name."""
    put(pipe, a=OK.format('a'))
    (pipe / 'INFO').write_text('')
    code, out, err = go(pipe, '--full', option, 'INFO')
    assert (code, out) == (64, '') and 'name the test files' in err


def test_a_value_after_an_option_it_does_not_know_is_refused_with_the_way_to_write_it(pipe):
    put(pipe, a=OK.format('a'))
    code, out, err = go(pipe, '--log-cli-level', 'INFO', 'tests/test_a.py')
    assert (code, out) == (64, '') and 'no such test file: INFO' in err and '--option=value' in err
    for how in (('--log-cli-level=INFO',), ('--log-level', 'INFO')):
        code, out, _ = go(pipe, *how, 'tests/test_a.py')
        assert code == 0 and '1 passed' in out, out


# ------------------------------------------------------------------ what it says and gives back
def test_it_counts_the_tests_and_the_files(pipe):
    put(pipe, a=OK.format('a') + OK.format('b'), b=OK.format('a'))
    for how in ('-q', '-v', '-qq'):
        code, out, _ = go(pipe, how, 'tests/test_a.py', 'tests/test_b.py')
        assert code == 0 and out.startswith('3 tests in 2 files\n'), out
    code, out, _ = go(pipe, 'tests/test_a.py::test_b')
    assert code == 0 and out.startswith('1 tests in 1 files\n'), out


def test_it_counts_files_with_a_space_in_the_path(pipe):
    D = pipe / 'tests' / 'more tests'
    D.mkdir()
    for k in range(71):
        (D / f'test_n{k:02d}.py').write_text(
            OK.format('a') + 'import pytest\n@pytest.mark.parametrize("x", ["b c.py::d"])\ndef test_x(x): pass\n'
        )
    code, out, err = go(pipe, 'tests')
    assert code == 64 and out == '142 tests in 71 files\n' and '71 test files are more than 70' in err


WAYS = pytest.mark.parametrize('n', [(), ('-n', '2')], ids=['one process', 'two workers'])


@WAYS
@pytest.mark.parametrize(
    'text,want',
    [(OK.format('a'), 0), (BAD, 1), (BAD_ALONE, 1), ('import nothing_like_it\n', 2)],
    ids=['passes', 'fails', 'a serial test fails', 'cannot be read'],
)
def test_the_exit_code_is_pytests_own(pipe, n, text, want):
    put(pipe, a=text, b=OK.format('b'))
    code, out, _ = go(pipe, *n, 'tests/test_a.py', 'tests/test_b.py')
    assert code == want, out


@WAYS
def test_a_choice_that_fits_no_test_is_not_a_pass(pipe, n):
    put(pipe, a=OK.format('a'))
    assert go(pipe, *n, '-k', 'nothing_like_it', 'tests/test_a.py')[0] == 5


def test_the_serial_tests_run_after_the_others_and_in_no_worker(pipe):
    put(pipe, a=SAYS)
    code, out, _ = go(pipe, '-n', '2', '--dist', 'loadfile', 'tests/test_a.py')
    assert code == 0, out
    first, second = (pipe / 'tests' / 'said').read_text().splitlines()
    assert re.fullmatch(r'other gw\d', first) and second == 'serial alone'


# ------------------------------------------------------------------ the parts
@pytest.mark.parametrize('n', [1, 2, 3, 7])
def test_every_file_is_in_exactly_one_part(n):
    parts = S.shards(S.files(), n)
    assert len(parts) == n and all(parts) and sorted(p for x in parts for p in x) == S.files()


def test_the_files_are_those_of_the_folder():
    """pytest would also find a file in a subfolder, or one named x_test.py: CI would never run it. Put it in tests/ as test_x.py."""
    found = [
        os.path.relpath(os.path.join(d, n), HERE)
        for d, _, names in os.walk(os.path.join(HERE, 'tests'))
        for n in names
        if n.endswith('_test.py') or n.startswith('test_') and n.endswith('.py')
    ]
    assert sorted(found) == S.files() and len(S.files()) > 280


def test_the_two_parts_take_about_the_same_time_the_longest_files_first():
    a, b = ([S.seconds(p) for p in x] for x in S.shards(S.files(), 2))
    assert abs(sum(a) - sum(b)) <= 0.05 * sum(a) and a == sorted(a, reverse=True) and b == sorted(b, reverse=True)


def test_every_time_is_of_a_file_that_exists():
    """A file renamed or taken away: change its line in SECONDS too."""
    assert [n for n in S.SECONDS if f'tests/test_{n}.py' not in S.files()] == []


@pytest.mark.parametrize('args', [(), ('0/2',), ('3/2',), ('1',), ('a/b',), ('1/2', '2/2')])
def test_a_part_that_does_not_exist_is_refused(args):
    r = subprocess.run(
        [sys.executable, 'tools/shard_tests.py', *args], cwd=HERE, capture_output=True, text=True, timeout=30
    )
    assert r.returncode == 1 and r.stdout == '' and 'usage' in r.stderr


# ------------------------------------------------------------------ a review page that never starts (ports.py)
def test_a_process_that_prints_no_port_is_ended():
    """It would keep its test, and a check in CI, waiting for hours."""
    with subprocess.Popen(['sh', '-c', 'echo preparing; exec sleep 60'], stdout=subprocess.PIPE, text=True) as p:
        with pytest.raises(AssertionError) as e:
            printed_port(p, seconds=1)
        assert (
            p.returncode == -signal.SIGKILL
            and str(e.value) == 'the process ended without a review page (stopped after 1 s):\npreparing\n'
        )


def test_a_process_that_ends_without_a_port_is_not_called_stopped():
    with subprocess.Popen(['sh', '-c', 'echo preparing'], stdout=subprocess.PIPE, text=True) as p:
        with pytest.raises(AssertionError) as e:
            printed_port(p)
        assert p.returncode == 0 and str(e.value) == 'the process ended without a review page:\npreparing\n'


# ------------------------------------------------------------------ the CI files
def workflow(n):
    with open(os.path.join(HERE, '..', '.github', 'workflows', n), encoding='utf-8') as f:
        return f.read()


def test_ci_runs_every_part():
    parts = re.findall(r'"(\d+)/(\d+)"', re.search(r'part: \[(.*)\]', workflow('unit-tests.yml'))[1])
    n = len(parts)
    assert n > 1 and parts == [(str(k + 1), str(n)) for k in range(n)]
    assert ' '.join(f'{k}/{of}' for k, of in parts) in re.search(r'for part in (.*); do', workflow('ci.yml'))[1]


def test_ci_names_the_failed_the_broken_and_the_skipped_tests_and_ends_a_part_that_hangs():
    """pytest's -r replaces its own list, failed and errors: -rs alone names only the skipped."""
    t = workflow('unit-tests.yml')
    assert 'bash tools/repotests.sh --full -n 4 --dist loadfile -q -rfEs $files' in t and re.search(
        r'\n    timeout-minutes: \d+\b', t
    )


@pytest.mark.parametrize('n', ['ci.yml', 'codeql.yml', 'pdf-validation.yml'])
def test_ci_runs_once_per_push_and_never_stops_a_run_on_main(n):
    t = workflow(n)
    assert (
        re.search(r'\n  push:\n    branches: (.*?) *(#.*)?\n', t)[1] == '[main]'
        and '\n  pull_request:' in t
        and '\n  workflow_dispatch:' in t
    )
    assert re.search(r'\n  group: (\S+)-\$\{\{ github\.event\.pull_request\.number \|\| github\.run_id \}\}\n', t)
    assert "\n  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n" in t


def test_ci_keeps_the_names_of_the_required_checks_and_never_skips_them():
    job = workflow('ci.yml').split('\n  validate:')[1].split('\n  intake-cases:')[0]
    assert 'name: validate (Python ${{ matrix.python }})' in job and re.findall(
        r'- python: "(.*)"\n +tests: (.*)', job
    ) == [('3.13', 'tests-313'), ('3.14', 'tests-314')]
    assert (
        'needs: [tests-313, tests-314, format-check]' in job
        and '\n    if: always() ' in job
        and 'RESULT: ${{ needs[matrix.tests].result }}' in job
        and 'FORMAT: ${{ needs.format-check.result }}' in job
    )


@pytest.mark.parametrize('tests', ['success', 'failure', 'cancelled', 'skipped'])
@pytest.mark.parametrize('layout', ['success', 'failure', 'cancelled', 'skipped'])
def test_a_required_check_passes_only_with_the_tests_and_the_format_check(tests, layout):
    """The step's own script, run with what GitHub would hand it."""
    job = workflow('ci.yml').split('\n  validate:')[1].split('\n  format-check:')[0]
    script = textwrap.dedent(job.split('        run: |\n')[1])
    env = {'PATH': os.environ['PATH'], 'RESULT': tests, 'FORMAT': layout, 'PYTHON': '3.13', 'RUN': '1', 'REPO': 'a/b'}
    r = subprocess.run(['bash', '-e', '-c', script], env=env, capture_output=True, text=True)
    assert (r.returncode == 0) == (tests == layout == 'success'), r.stdout + r.stderr
    assert ('gh run rerun 1 --failed' in r.stdout) == (tests != 'success')
    assert ('The job format-check says' in r.stdout) == (layout != 'success')
