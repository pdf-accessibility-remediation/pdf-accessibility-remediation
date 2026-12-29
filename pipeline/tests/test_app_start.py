"""test_app_start.py: the home list at the app's start (#227): one pass over the runs at a time, which a page waits for; the
rows several processes work out beside the setup checks (webapp/ahead.py), the same as one process's, and never needed; and
a start that is refused. Synthetic folders only: no book, no model.

    python -m pytest tests/test_app_start.py -q
"""

import os, sys, json, signal, socket, builtins, threading, subprocess, collections
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs  # noqa: E402
from webapp import ahead as A, home as HM, names as NM  # noqa: E402
from test_webapp import setup, settings, stub_vera, wait  # noqa: E402,F401  (fixtures)
from test_webapp_home import pdf_bytes  # noqa: E402


def put(R, name, x):
    p = R / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x))
    return p


def record(n, **kw):
    return {
        'document': {'file': f'b{n}.pdf', 'sha256': f'{n:064d}', 'pages': n + 1},
        'run': {'started': f'2026-11-01T10:{n % 60:02d}:00', 'usage': {'cost_usd': n / 100}, **kw},
    }


def some_runs(t):
    """One run of each kind the list tells apart, by its folder alone."""
    r = t / 'runs'
    for n in range(12):
        put(r / 'bk' / f'r{n:02d}', 'record.json', record(n))
    put(r / 'bk' / 'r01', 'record.json', {**record(1), 'raw_reply': 'a reply'})
    put(
        r / 'bk' / 'again',
        'record.json',
        {**record(20, response_from=str(r / 'bk' / 'r01' / 'x.reply.txt')), 'raw_reply': 'a reply'},
    )  # its original call is in r01's record
    put(
        r / 'bk' / 'estimate',
        'run.json',
        {
            'started': '2026-11-02T10:00:00',
            'estimate': {'cost_usd': 1},
            'source': {'file': 'e.pdf', 'sha256': 'e' * 64},
        },
    )
    put(r / 'bk' / 'estimate', 'attempts.json', [{'cost_usd': 0.25}])
    put(r / 'bk' / 'failed', 'run.json', {'error': 'no answer'})
    put(
        r / 'bk' / 'stopped',
        '_intake/intake.json',
        {'status': 'stopped', 'original': {'file': 's.pdf', 'sha256': 's' * 64, 'pages': 4}},
    )
    put(
        r / 'bk' / 'cjk',
        '_intake/intake.json',
        {
            'status': 'stopped',
            'flags': [{'what': 'OCR language needed'}],
            'original': {'file': 'c.pdf', 'sha256': 'c' * 64},
        },
    )
    put(r / 'bk' / 'first', '_intake/languages.json', {'needs_ocr': [1]})
    put(r / 'batches' / 'b1' / 'x', 'record.json', record(30))
    put(r / 'bk' / 'cut', 'run.json', {}).write_text('{"started": ')  # cut off: read as nothing


def rows(s):
    return {r['run']: r for r in HM.index(s)['runs']}


def files(t):
    return sorted((str(p), p.stat().st_mtime_ns) for p in t.rglob('*'))


@pytest.fixture
def s(setup, monkeypatch):
    some_runs(setup)
    monkeypatch.setattr(HM, '_ahead', None)
    monkeypatch.setattr(A, 'MANY', 2)
    monkeypatch.setattr(A.os, 'cpu_count', lambda: 6)
    return settings(setup)


@pytest.fixture
def drawn(monkeypatch):
    """The runs whose rows this process works out, in order."""
    L, real = [], HM.row_of
    monkeypatch.setattr(HM, 'row_of', lambda s_, run, *a, **k: (L.append(run), real(s_, run, *a, **k))[1])
    return L


# ------------------------------------------------------------------ one pass at a time
class Held:
    """The list's first pass, in the background, held at its last row until go()."""

    def __init__(self, s, monkeypatch, fail=None):
        self.at, self.on, self.drawn = threading.Event(), threading.Event(), []
        last, real, first = [run for run, _ in HM.run_folders(s['runs'])][-1], HM.row_of, threading.Event()

        def row_of(s_, run, *a, **k):
            self.drawn.append(run)
            if run == last and not first.is_set():
                first.set()
                self.at.set()
                assert self.on.wait(30)
            return real(s_, run, *a, **k)

        monkeypatch.setattr(HM, 'row_of', row_of)
        HM.warm(s)
        assert self.at.wait(30)

    def page(self, s):
        """A page asked for while the pass runs: it has to wait. Returns what gives the page after go()."""
        got = []
        t = threading.Thread(target=lambda: got.append(HM.page(s, n=100)), daemon=True)
        t.start()
        t.join(0.4)
        assert t.is_alive() and got == []

        def end():
            self.on.set()
            t.join(30)
            assert got
            return got[0]

        return end


def test_a_page_waits_for_the_pass_and_works_nothing_out_again(s, monkeypatch):
    h = Held(s, monkeypatch)
    page = h.page(s)()
    assert sorted(h.drawn) == sorted(run for run, _ in HM.run_folders(s['runs'])) and 'bk/r05' in page


def test_what_changes_during_the_pass_is_on_the_page(s, setup, monkeypatch):
    """A run read again, one made, one taken away, and names given: all after the pass had read them."""
    (setup / 'uploads' / 'u.pdf').write_bytes(pdf_bytes(1))
    h = Held(s, monkeypatch)
    end = h.page(s)
    r = setup / 'runs' / 'bk'
    n = len(h.drawn)
    assert 'bk/r05' in h.drawn
    put(r / 'r05', 'record.json', {**record(5), 'document': {'file': 'b5.pdf', 'sha256': f'{5:064d}', 'pages': 777}})
    put(r / 'made', 'record.json', record(40))
    os.remove(r / 'r06' / 'record.json')
    NM.set_run_name(s, 'bk/r07', 'Named Meanwhile')
    NM.set_book_name(s, f'{8:064d}', 'A Book Named Meanwhile')
    page = end()
    assert (
        sorted(h.drawn[n:]) == ['bk/made', 'bk/r05'] and '>Named Meanwhile' in page and 'A Book Named Meanwhile' in page
    )
    assert '<td>777</td>' in page and 'bk/made' in page and 'bk/r06' not in page


@pytest.mark.parametrize('how', ['folders', 'save'])
def test_a_pass_that_fails_leaves_the_page_whole(s, monkeypatch, how):
    """The page waits, then works the rows out itself."""
    want = rows(s)
    os.remove(os.path.join(s['jobs'], 'home-index.json'))
    real, n = (HM.run_folders, HM.os.replace)[how == 'save'], []
    at, on = threading.Event(), threading.Event()

    def once(*a, **k):
        if (how == 'folders' or str(a[1]).endswith('home-index.json')) and not n:
            n.append(1)
            at.set()
            assert on.wait(30)
            raise OSError('disk')
        return real(*a, **k)

    monkeypatch.setattr(*((HM, 'run_folders') if how == 'folders' else (HM.os, 'replace')), once)
    HM.warm(s)
    assert at.wait(30)
    got = []
    t = threading.Thread(target=lambda: got.append(HM.page(s, n=100)), daemon=True)
    t.start()
    t.join(0.3)
    assert t.is_alive()
    on.set()
    t.join(30)
    assert got and 'bk/r05' in got[0] and rows(s) == want and not HM._pass.locked()


def test_a_row_reads_each_file_once(s, setup, monkeypatch):
    c, real = collections.Counter(), builtins.open
    monkeypatch.setattr(builtins, 'open', lambda p, *a, **k: (c.update([str(p)]), real(p, *a, **k))[1])
    HM.index(s)
    runs = {p: n for p, n in c.items() if p.startswith(str(setup / 'runs') + os.sep) and '.app' not in p}
    assert len(runs) > 20 and [p for p, n in runs.items() if n > 1] == []


def test_the_cost_of_a_reused_reply_still_names_its_own_call(s, setup):
    """The list leaves it out; the run page doesn't."""
    R = str(setup / 'runs' / 'bk' / 'again')
    a, b = costs.actual(R), costs.actual(R, call=False)
    assert (
        a['original_call']['usd'] == 0.01
        and b['original_call'] is None
        and {**a, 'original_call': 0} == {**b, 'original_call': 0}
    )


# ------------------------------------------------------------------ several processes
def test_several_processes_give_the_same_rows_and_write_nothing(s, setup, drawn):
    want = rows(s)
    kept = json.load(open(os.path.join(s['jobs'], 'home-index.json')))
    os.remove(os.path.join(s['jobs'], 'home-index.json'))
    drawn.clear()
    was = files(setup)
    HM.start_ahead(s)
    a = HM._ahead
    got = a.rows()
    assert len(a.procs) == 4 and files(setup) == was
    assert got == kept
    assert rows(s) == want and drawn == [] and HM._ahead is None
    assert json.load(open(os.path.join(s['jobs'], 'home-index.json'))) == kept


def test_a_run_changed_after_a_process_read_it_is_read_again(s, setup, drawn):
    HM.start_ahead(s)
    HM._ahead.wait()
    put(setup / 'runs' / 'bk' / 'r05', 'record.json', {**record(5), 'document': {'file': 'other.pdf', 'pages': 77}})
    assert rows(s)['bk/r05']['pages'] == 77 and drawn == ['bk/r05']


def test_a_run_known_only_by_its_own_pdf_is_left_to_the_pass(s, setup, drawn):
    """Its PDF's sha256 is saved when it is worked out, and a refused start writes nothing."""
    R = setup / 'runs' / 'bk' / 'own'
    put(R, 'run.json', {})
    (R / 'source').mkdir()
    (R / 'source' / 'own.pdf').write_bytes(pdf_bytes(2))
    was = files(setup)
    HM.start_ahead(s)
    HM._ahead.wait()
    assert files(setup) == was
    assert rows(s)['bk/own']['sha'] and drawn == ['bk/own']


@pytest.mark.parametrize('how', ['exits 1', 'nonsense', 'a list', 'never ends', 'cannot start', 'one core'])
def test_processes_that_fail_only_leave_the_work_to_the_pass(s, setup, drawn, monkeypatch, how):
    want = rows(s)
    os.remove(os.path.join(s['jobs'], 'home-index.json'))
    drawn.clear()
    p = setup / 'bin' / 'py'
    p.write_text(
        '#!/bin/sh\n'
        + {'exits 1': 'exit 1', 'nonsense': 'echo "{"', 'a list': 'echo "[1]"', 'never ends': 'exec sleep 60'}.get(
            how, ''
        )
    )
    p.chmod(0o700)
    if how == 'one core':
        monkeypatch.setattr(A.os, 'cpu_count', lambda: None)
    else:
        monkeypatch.setattr(A.sys, 'executable', str(p) if how != 'cannot start' else str(setup / 'none'))
    if how == 'never ends':
        monkeypatch.setattr(A, 'WAIT', 0.3)
    HM.start_ahead(s)
    a = HM._ahead
    assert rows(s) == want and len(drawn) == len(want)
    assert wait(lambda: all(q.poll() is not None for q in a.procs), 10) and len(a.procs) == {
        'cannot start': 0,
        'one core': 0,
    }.get(how, 4)
    if how == 'never ends':
        assert {q.returncode for q in a.procs} == {
            -signal.SIGKILL
        }  # ended by the app: the page didn't wait for their minute


@pytest.mark.serial  # each process has 5 s for its first row
def test_a_process_that_stops_answering_keeps_the_rows_it_gave(s, setup, drawn, monkeypatch):
    """The page waits only while rows still come, and works out the others."""
    want = rows(s)
    os.remove(os.path.join(s['jobs'], 'home-index.json'))
    drawn.clear()
    real = sys.executable
    code = 'import sys, json, time; from webapp import ahead as A; d = json.load(sys.stdin); print(json.dumps(next(A.work(d["s"], d["runs"]))), flush=True); time.sleep(60)'
    p = setup / 'bin' / 'py'
    p.write_text(f"#!/bin/sh\nexec {real} -c '{code}'\n")
    p.chmod(0o700)
    monkeypatch.setattr(A.sys, 'executable', str(p))
    monkeypatch.setattr(A, 'WAIT', 5)
    HM.start_ahead(s)
    a = HM._ahead
    assert rows(s) == want and len(a.got) == 4 and len(drawn) == len(want) - 4
    assert wait(lambda: all(q.poll() is not None for q in a.procs), 10) and {q.returncode for q in a.procs} == {
        -signal.SIGKILL
    }  # ended by the app, not after their minute


def test_no_process_for_a_few_rows_and_no_folder_read_for_a_kept_list(s, setup, monkeypatch):
    HM.index(s)
    assert A.missing(s) == []
    put(setup / 'runs' / 'bk' / 'r05', 'release/shipped.json', {})
    assert A.missing(s) == []  # its key tells the pass
    with monkeypatch.context() as m:
        m.setattr(HM, 'run_folders', lambda *a: 1 / 0)
        assert A.missing(s) == []
    monkeypatch.setattr(HM, 'code', lambda: 'another version')
    n = len(list(HM.run_folders(s['runs'])))
    assert len(A.missing(s)) == n
    monkeypatch.setattr(A, 'MANY', n + 1)
    HM.start_ahead(s)
    HM._ahead.wait()
    assert HM._ahead.procs == []


# ------------------------------------------------------------------ a start that is refused
def test_the_processes_end_with_the_app(s, setup):
    """However it ends, a refused start's sys.exit included: these would run for a minute."""
    p = setup / 'bin' / 'py'
    p.write_text(f'#!/bin/sh\necho $$ >> {setup}/pids\nexec sleep 60\n')
    p.chmod(0o700)
    pids = setup / 'pids'
    code = f"""import sys, os, json, time; from webapp import ahead as A; A.MANY = 2; A.os.cpu_count = lambda: 6; A.sys.executable = {str(p)!r}
A.Ahead(json.loads({json.dumps(s)!r}))
while not os.path.exists({str(pids)!r}) or len(open({str(pids)!r}).read().split()) < 4: time.sleep(.05)
sys.exit('refused')"""
    r = subprocess.run([sys.executable, '-c', code], cwd=HERE, stderr=subprocess.PIPE, text=True, timeout=30)
    assert (r.returncode, r.stderr) == (1, 'refused\n')

    def alive(q):
        return subprocess.run(['ps', '-o', 'stat=', '-p', q], capture_output=True, text=True).stdout.strip()[
            :1
        ] not in ('', 'Z')

    assert wait(lambda: not any(alive(q) for q in pids.read_text().split()), 10)


def ours():
    """The processes of webapp/ahead.py on this computer."""
    out = subprocess.run(['ps', '-axo', 'pid=,command='], capture_output=True, text=True).stdout
    return {l.split()[0] for l in out.splitlines() if l.endswith(' -m webapp.ahead')}


def start(t, **kw):
    env = {k: v for k, v in os.environ.items() if k != 'VERAPDF'}
    return subprocess.run(
        [sys.executable, 'app.py', '--config', str(t / 'app.json'), '--no-browser'],
        cwd=HERE,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.serial  # it looks for the app's processes on the whole computer
@pytest.mark.parametrize('why', ['a tool is missing', 'the port is taken'])
def test_a_refused_start_says_the_same_and_leaves_nothing(setup, why):
    """Once without runs, once with enough for several processes."""
    t = setup
    was = ours()
    if why == 'a tool is missing':
        s = settings(t, tools={'VERAPDF': stub_vera(str(t), answer='nope')})
    else:
        s = settings(t)
    with socket.socket() as k:
        if why == 'the port is taken':
            k.bind(('127.0.0.1', s['port']))
            k.listen()
        few = start(t)
        for n in range(A.MANY + 20):
            put(t / 'runs' / 'bk' / f'n{n:03d}', 'record.json', record(n))
        many = start(t)
    assert few.returncode == many.returncode == 1 and (few.stdout, few.stderr) == (many.stdout, many.stderr)
    assert (
        'veraPDF missing' if why == 'a tool is missing' else 'the app cannot listen on'
    ) in many.stderr and 'Traceback' not in many.stderr
    assert not os.path.exists(os.path.join(s['jobs'], 'home-index.json')) and wait(lambda: ours() <= was, 10)
    if why == 'a tool is missing':
        assert not os.path.exists(s['jobs'])
