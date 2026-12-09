"""test_language_parallel.py: #220, the language step's own number of requests at once (LANGUAGE_PARALLEL, default 32),
above 16 only within 96 across the books that may run together, never below 16 (BOOKS_AT_ONCE: batch_api.sh's JOBS, the app's "Single Runs").
No network, no key, no cost: the fake OpenRouter of tests/fakeor for the run, made-up words.
- the rule: LANGUAGE_PARALLEL read as a whole number of at least 1, never more than 96 // BOOKS_AT_ONCE; AI_PARALLEL
  doesn't touch it, and it doesn't touch AI_PARALLEL (figure requests and page readings stay at 16);
- name_languages.py sends with it, the other two steps with AI_PARALLEL;
- batch_api.sh and the app set BOOKS_AT_ONCE themselves, whatever the caller's environment says (TESSERACT_JOBS, set
  beside it: test_tesseract_jobs.py);
- the requests a run sends are byte-identical one at a time and at 32.
"""
import ast, os, sys, json, subprocess, pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import aisend  # noqa: E402
from webapp import jobs, config  # noqa: E402

def text(*path):
    with open(os.path.join(HERE, *path), encoding='utf-8') as f: return f.read()


# ------------------------------------------------------------------ the rule
@pytest.mark.parametrize('lp,books,n', [
    (None, None, 32), ('', '', 32), ('16', None, 16), ('1', None, 1), (' 8 ', None, 8), ('0', None, 1), ('-3', None, 1),
    ('thirty', None, 32), ('200', None, 96),                       # one book alone: never more than 96
    (None, '1', 32), (None, '3', 32), (None, '4', 24), (None, '5', 19), (None, '6', 16), (None, '7', 16),
    (None, '10', 16), (None, '16', 16), (None, '96', 16), (None, '500', 16),     # never below main's 16 (report 10)
    (None, '0', 32), (None, 'x', 32), ('64', '2', 48), ('8', '10', 8), ('1', '10', 1), ('24', '10', 16), ('12', '3', 12)])
def test_the_language_cap(lp, books, n):
    env = {k: v for k, v in (('LANGUAGE_PARALLEL', lp), ('BOOKS_AT_ONCE', books)) if v is not None}
    assert aisend.language_cap(env) == n

def test_never_below_main_and_never_past_96_when_a_book_gets_more_than_16():
    """Every number of books at once from 1 to 96, at seven settings: a book never gets fewer than main gave it
    (min(LANGUAGE_PARALLEL, 16)) nor more than LANGUAGE_PARALLEL; whenever one gets more than 16, all of them together
    stay at or under 96."""
    assert aisend.LANGUAGE_TOTAL == 96 and aisend.LANGUAGE_FLOOR == 16
    for books in range(1, 97):
        for lp in (1, 8, 16, 32, 64, 96, 500):
            c = aisend.language_cap({'LANGUAGE_PARALLEL': str(lp), 'BOOKS_AT_ONCE': str(books)})
            assert min(lp, 16) <= c <= lp
            if c > 16: assert books * c <= 96

def test_ai_parallel_and_the_language_setting_stay_apart():
    assert aisend.language_cap({'AI_PARALLEL': '1'}) == 32 and aisend.language_cap({'AI_PARALLEL': '64'}) == 32
    assert aisend.cap({'LANGUAGE_PARALLEL': '1', 'BOOKS_AT_ONCE': '10'}) == 16 == aisend.DEFAULT_CAP

def _run_caps(path):
    """The cap argument of every aisend.run(...) call in a file, as source text."""
    tree = ast.parse(text(path))
    return [ast.unparse(c.args[2]) for c in ast.walk(tree) if isinstance(c, ast.Call) and ast.unparse(c.func) == 'aisend.run']

def test_the_language_step_sends_with_its_own_cap_and_the_others_with_ai_parallel():
    assert _run_caps('name_languages.py') == ['aisend.language_cap()']
    assert _run_caps('read_pages.py') == ['aisend.cap()']
    assert _run_caps('lib/figpasses.py') == ['cap or aisend.cap()']


# ------------------------------------------------------------------ who sets BOOKS_AT_ONCE
def batch_lines(name):
    """batch_api.sh's lines that set `name`, among the few that follow JOBS's default (shared with test_tesseract_jobs.py)."""
    src = text('batch_api.sh').splitlines()
    i = next(k for k, l in enumerate(src) if l.startswith('JOBS=${JOBS:-3}'))
    lines = [l for l in src[i + 1:i + 8] if name + '=' in l and not l.startswith('#')]
    assert len(lines) == 1, lines
    return lines

@pytest.mark.parametrize('jobs_', ['1', '3', '10'])
def test_batch_api_sets_books_at_once_from_jobs(jobs_):
    """The line in batch_api.sh, run with a caller whose own BOOKS_AT_ONCE (7) would be wrong."""
    script = f'JOBS={jobs_}\n' + '\n'.join(batch_lines('BOOKS_AT_ONCE')) + '\necho "$BOOKS_AT_ONCE"'
    r = subprocess.run(['bash', '-c', script], env=dict(os.environ, BOOKS_AT_ONCE='7'), capture_output=True, text=True)
    assert r.stdout.split() == [jobs_]

def test_the_app_sets_books_at_once_at_a_jobs_start_from_the_settings_then():
    env = jobs.start_env({'PATH': '/bin', 'BOOKS_AT_ONCE': '40'}, {'max_jobs': 4})
    assert env['PATH'] == '/bin' and env['BOOKS_AT_ONCE'] == '4'
    assert jobs.start_env({}, {'max_jobs': 3})['BOOKS_AT_ONCE'] == '3'
    src = text('webapp', 'jobs.py')
    assert "j['env'] = start_env(j['env'], s, " in src and src.index("j['env'] = start_env(j['env'], s, ") < src.index("_start(J, j); busy_runs")

def test_a_childs_environment_keeps_language_parallel_and_never_inherits_books_at_once():
    assert 'LANGUAGE_PARALLEL' in config.BASE_ENV and 'BOOKS_AT_ONCE' not in config.BASE_ENV + config.JOB_ENV


# ------------------------------------------------------------------ the requests are the same
@pytest.mark.parametrize('limit,n', [(None, 3), ('0.40', 2)])
def test_the_requests_sent_are_byte_identical_one_at_a_time_and_at_32(tmp_path, limit, n):
    """run_api.sh twice on the same made-up book (320 candidate forms: three language requests) against the fake
    OpenRouter: LANGUAGE_PARALLEL=1, then the default (32). Every request file the step keeps is the same, byte for byte,
    and so are the forms held back. At a language limit with room for only two of the three requests ($0.40: the worst
    case is about $0.54), the dollar fill decides before anything is sent, so the same two go out either way."""
    import test_ai_retry as TR
    got = {}
    for name, lp in (('one', '1'), ('default', None)):
        d = tmp_path / name; d.mkdir()
        src = TR.book(d, n=320)
        r, R, calls = TR.run(d, src, AUTO='1', PAGE_READS='off', LANGUAGE_PARALLEL=lp, LANGUAGE_MAX_USD=limit)
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
        req = sorted((R / 'language_requests').glob('*.request.json'))
        held = json.loads((R / 'record.json').read_text(encoding='utf-8'))['language_run'].get('held_back')
        got[name] = ({p.name: p.read_bytes() for p in req}, sorted(tuple(c['ids']) for c in calls if c['kind'] == 'language'), held)
    assert len(got['one'][0]) == n and got['one'] == got['default']
    assert bool(got['one'][2]) == (limit is not None)

def test_a_started_job_carries_the_settings_current_at_its_start(tmp_path, monkeypatch):
    """The dispatcher (tick) gives a job BOOKS_AT_ONCE from "Single Runs" as it is when the job starts, not when it was
    queued; the job file keeps what the child got. The start itself is replaced: nothing runs."""
    import test_jobs_long_book as LB
    J, started = LB.setup(tmp_path, monkeypatch)
    small = LB.pdf(tmp_path / 'a.pdf', 3)
    jobs.create(J, 'run', 'a/x', ['bash', 'run_api.sh', small, 'a', 'x'], {'PATH': '/bin', 'BOOKS_AT_ONCE': '50'})
    jobs.tick(J, {'max_jobs': 2, 'runs': str(tmp_path / 'runs')})          # the setting changed to 2 while it waited
    j = next(j for j in jobs.all_jobs(J) if j['run'] == 'a/x')
    assert started == ['a/x'] and j['env']['PATH'] == '/bin' and j['env']['BOOKS_AT_ONCE'] == '2'
