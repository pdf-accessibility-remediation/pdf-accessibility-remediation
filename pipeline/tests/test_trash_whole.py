"""test_trash_whole.py: a move to the Trash, a Recover and a "Remove from batch" happen whole or not at all (webapp/trash.py, webapp/allornone.py),
whichever write or rename fails, and no job is made or started between the check and the move. No book, no model.

    python -m pytest tests/test_trash_whole.py -q
"""

import contextlib
import json
import os
import re
import resource
import subprocess
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs  # noqa: E402
from review import sessions  # noqa: E402
from test_damaged_details import kept_job, put  # noqa: E402
from test_job_holds import alive, ended  # noqa: E402
from test_spend import MODEL, PROMPT  # noqa: E402
from test_trash import S, finished_run, in_trash, jobs_done, pdf_bytes, tree  # noqa: E402
from test_unreadable_costs import two_pdfs  # noqa: E402,F401  (fixture)
import app as APP  # noqa: E402
from test_webapp import free_port, settings, setup  # noqa: E402,F401  (setup: a fixture)
from test_webapp_panel import post  # noqa: E402
from webapp import allornone as AON  # noqa: E402
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import credit as CR  # noqa: E402
from webapp import home as HM  # noqa: E402
from webapp import jobholds, jobs  # noqa: E402
from webapp import server as W  # noqa: E402
from webapp import spend as SP  # noqa: E402
from webapp import trash as TR  # noqa: E402

CACHES = ('sha256-cache.json', 'books-cache.json', 'home-index.json')  # what the app can make again


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """The home list isn't refreshed in the background, so no file changes while a test compares them."""
    monkeypatch.setattr(HM, 'warm', lambda s: None)


# ------------------------------------------------------------------ the moves
def a_run(t, s):
    finished_run(t, 'Atlas', 't1')
    return lambda: TR.move_run(s, 'Atlas/t1')


def uploads(t, *names):
    for name in names:
        (t / 'uploads' / f'{name}.pdf').write_bytes(pdf_bytes(1, f'Book {name}'))
        (t / 'uploads' / f'{name}.json').write_text(json.dumps({'title': f'Book {name}'}))


def a_batch(t, s):
    uploads(t, 'a', 'b', 'c')
    BT.start(s, [], [b['key'] for b in BK.listing(s)], 'bb')
    jobs_done(s)
    B = t / 'runs' / 'batches' / 'bb'
    for name in 'abc':
        put(str(B / name), 'run.json', json.dumps({'usage': {'cost_usd': 0.25}}))
        (B / f'{name}.log').write_text(f'the log of {name}')
    put(str(B), 'ocr_langs.tsv', 'a\tjpn+eng\nc\tchi_sim+eng\n')
    return B


def part_of_a_batch(t, s):
    a_batch(t, s)
    return lambda: TR.move_batch(s, 'bb', ['a', 'c'])


def a_whole_batch(t, s):
    a_batch(t, s)
    return lambda: TR.move_batch(s, 'bb')


def a_saved_batch(t, s):
    uploads(t, 'a', 'b')
    BT.start(s, [], [b['key'] for b in BK.listing(s)], 'bb', estimate=False)
    return lambda: TR.move_batch(s, 'bb')


def two_uploads(t, s):
    uploads(t, 'a', 'b')
    return lambda: TR.move_pdfs(s, [b['key'] for b in BK.listing(s)])


MOVES = [a_run, part_of_a_batch, a_whole_batch, a_saved_batch, two_uploads]


def everything(t):
    """Every file of the app and of the Trash, with what it holds; without the locks, the caches and the folders that the first move makes."""
    made = ('Trash', 'runs/.app', 'runs/.app/jobs')
    return {
        k: v
        for k, v in tree(t).items()
        if not (os.path.basename(k).startswith(CACHES) or k.endswith('.lock') or k in made)
    }


@contextlib.contextmanager
def full_disk():
    """No file can grow, which shows only when it is closed; names can still change. What a full disk does."""
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


def each_write_fails(monkeypatch, t, act, least):
    """act() with its first write failing, then its second, and so on, each time from the same state; until it succeeds. Every failed one has to say
    so and leave everything as it was."""
    before, real, failed = everything(t), os.replace, 0
    while True:
        seen = []

        def replace(src, dst, *args, seen=seen, turn=failed, **kwargs):
            if str(src).endswith('.tmp') and not os.path.basename(str(dst)).startswith(CACHES):
                seen.append(dst)
                if len(seen) == turn + 1:
                    raise OSError(28, 'No space left on device')
            return real(src, dst, *args, **kwargs)

        with monkeypatch.context() as m:
            m.setattr(os, 'replace', replace)
            try:
                done = act()
            except TR.Refused as x:
                assert re.search(r'because the disk is full\. Nothing was (moved|changed)\. Make some space ', str(x))
            else:
                assert failed >= least, seen
                return done
        assert everything(t) == before, seen[-1]
        failed += 1


# ------------------------------------------------------------------ whole or not at all
@pytest.mark.parametrize(
    'kind,least,least_back',
    list(zip(MOVES, (1, 6, 1, 1, 1), (1, 4, 1, 1, 1))),
    ids=lambda x: getattr(x, '__name__', ''),
)
def test_a_write_that_fails_changes_nothing(setup, monkeypatch, kind, least, least_back):
    """The first write to fail, then the second, and so on, for the move and then for its Recover."""
    s = S(setup)
    move = kind(setup, s)
    start = everything(setup / 'runs' if kind is not two_uploads else setup / 'uploads')
    mid = each_write_fails(monkeypatch, setup, move, least)['id']
    jobs_done(s)
    each_write_fails(monkeypatch, setup, lambda: TR.put_back(s, mid), least_back)
    back = everything(setup / 'runs' if kind is not two_uploads else setup / 'uploads')
    ours = {k: v for k, v in back.items() if not k.startswith('.app')}
    assert ours == {k: v for k, v in start.items() if not k.startswith('.app')}


@pytest.mark.parametrize('kind', MOVES)
def test_a_full_disk_changes_nothing(setup, kind):
    s = S(setup)
    move = kind(setup, s)
    BK.listing(s)  # the sha256 of each PDF is known, as after any page
    before = everything(setup)
    with full_disk(), pytest.raises(TR.Refused, match=r'\. Nothing was moved\. '):
        move()
    assert everything(setup) == before
    mid = move()['id']
    jobs_done(s)
    before = everything(setup)
    with full_disk(), pytest.raises(TR.Refused, match=r'\. Nothing was changed\. '):
        TR.put_back(s, mid)
    assert everything(setup) == before


def test_a_file_cut_short_by_a_full_disk_never_takes_the_old_ones_place(tmp_path):
    path = str(tmp_path / 'x.json')
    AON.write_json(path, ['old'])
    with full_disk(), pytest.raises(OSError):
        AON.write_json(path, ['new'])
    assert json.load(open(path)) == ['old'] and os.listdir(tmp_path) == ['x.json']


def a_waiting_job(t, s):
    finished_run(t, 'Atlas', 't1')
    R = str(t / 'runs' / 'Atlas' / 't1')
    job = jobs.create(s['jobs'], 'estimate', 'Atlas/t1', ['true'], {}, R=R, counted=False)
    return job, jobs.path(s['jobs'], job['id'])


def test_a_job_that_cannot_be_saved_does_not_start(setup, monkeypatch):
    s = S(setup)
    job, path = a_waiting_job(setup, s)
    before, begun = open(path).read(), []
    monkeypatch.setattr(jobs.subprocess, 'Popen', lambda *a, **k: begun.append(a))
    with full_disk():
        jobs.tick(s['jobs'], s)
    assert begun == [] and open(path).read() == before  # whole, and it still waits


def test_a_job_whose_process_cannot_start_waits_again(setup, monkeypatch):
    s = S(setup)
    job, _ = a_waiting_job(setup, s)
    monkeypatch.setattr(jobs.subprocess, 'Popen', lambda *a, **k: (_ for _ in ()).throw(OSError(35, 'too many')))
    jobs.tick(s['jobs'], s)
    assert jobs.load(s['jobs'], job['id'])['status'] == 'queued'


def test_the_queue_goes_on_once_there_is_space_again(setup, monkeypatch):
    s = S(setup)
    job, _ = a_waiting_job(setup, s)
    begun = []
    monkeypatch.setattr(APP.runs, 'auto_apply', lambda s_: (_ for _ in ()).throw(OSError(28, 'full')))  # another error

    class Stop:
        """The disk is full for the first two passes."""

        def __init__(self):
            self.passes, self.full = 0, full_disk()

        def wait(self, seconds):
            self.passes += 1
            if self.passes == 1:
                self.full.__enter__()
            if self.passes == 3:
                self.full.__exit__(None, None, None)
                monkeypatch.setattr(jobs, '_start', lambda J, j: begun.append(j['id']))
                assert jobs.load(s['jobs'], job['id'])['status'] == 'queued'
            return self.passes > 3

    APP.dispatcher(s, Stop())
    assert begun == [job['id']]


def test_a_click_on_a_full_disk_is_answered_in_plain_words(setup, monkeypatch):
    s = settings(setup, port=free_port())
    uploads(setup, 'a')
    key = BK.listing(s)[0]['key']
    srv = W.make(s, [])
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]

        def click():
            return post(port, '/api/new/estimate', {'book': key, 'run_name': 'First'}, f'http://127.0.0.1:{port}')

        with full_disk():
            status, answer = click()
        assert (status, answer) == (500, {'error': W.ERROR_500})  # this limit isn't an error the app knows by name
        named = W.request_failed(s['jobs'], 'POST /', OSError(28, 'full'))
        assert named.startswith("The app couldn't do this because the disk is full. Make some space on this computer")
        assert [b['key'] for b in BK.listing(s)] == [key] and jobs.all_jobs(s['jobs']) == []  # nothing was taken
        monkeypatch.setattr(jobs, '_start', lambda J, j: (_ for _ in ()).throw(OSError(28, 'full')))
        status, answer = click()
        assert status == 202 and answer['job']['status'] == 'queued'  # it is saved, and it starts later
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_job_whose_number_cannot_be_saved_never_starts_twice(setup, monkeypatch):
    s = S(setup)
    job, path = a_waiting_job(setup, s)
    begun, real = [], AON.write_json

    class Started:
        pid = 99

        def __init__(self, *args, **kwargs):
            begun.append(args)
            monkeypatch.setattr(jobs.AON, 'write_json', lambda *a: (_ for _ in ()).throw(OSError(28, 'full')))

    monkeypatch.setattr(jobs.subprocess, 'Popen', Started)
    jobs.tick(s['jobs'], s)
    monkeypatch.setattr(jobs.AON, 'write_json', real)
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: True)
    jobs.tick(s['jobs'], s)
    assert len(begun) == 1 and jobs.load(s['jobs'], job['id'])['status'] == 'running'


def test_the_home_page_and_the_credit_need_no_room_on_the_disk(setup, monkeypatch):
    s = S(setup)
    finished_run(setup, 'Atlas', 't1')
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (7.0, None))
    SP.check_credit(s)
    kept = (setup / 'runs' / '.app' / 'credit.json').read_text()
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (5.0, None))
    with full_disk():
        assert [r['run'] for r in HM.index(s)['runs']] == ['Atlas/t1']
        assert SP.check_credit(s)['usd'] == 5.0
    assert (setup / 'runs' / '.app' / 'credit.json').read_text() == kept
    assert not [n for n in os.listdir(setup / 'runs' / '.app') if n.endswith('.tmp')]


def test_files_are_as_they_were_when_what_writes_them_fails(tmp_path):
    old, new, gone = (str(tmp_path / x) for x in ('old', 'new', 'gone'))
    AON.write_json(old, 1)
    AON.write_json(gone, 2)
    with pytest.raises(KeyError), AON.kept(old, new, gone):
        AON.write_json(old, 3)
        AON.write_json(new, 4)
        os.remove(gone)
        raise KeyError
    assert sorted(os.listdir(tmp_path)) == ['gone', 'old'] and json.load(open(old)) == 1 and json.load(open(gone)) == 2
    with AON.kept(old, new):
        AON.write_json(old, 5)
    assert sorted(os.listdir(tmp_path)) == ['gone', 'old'] and json.load(open(old)) == 5


# ------------------------------------------------------------------ the money of a batch
def second_try(s, B, name):
    try:
        SP.retry_check(s, f'batches/bb/{name}', os.path.join(B, name), 0.60, 0.60)
    except SP.Refused as x:
        return str(x)
    return 'allowed'


def no_way_back(m, s):
    """Nothing can be written to the log, and nothing leaves the Trash again."""
    rename = os.rename

    def to_the_trash_only(src, dst, *args, **kwargs):
        if str(src).startswith(TR.trash_dir(s)):
            raise OSError(5, 'Input/output error')
        return rename(src, dst, *args, **kwargs)

    m.setattr(os, 'rename', to_the_trash_only)
    m.setattr(TR, 'log', lambda *_: (_ for _ in ()).throw(OSError(28, 'No space left on device')))


@pytest.mark.parametrize('saved', ['{"usage": {"cost_usd": 1.14}}', '{'], ids=['known', 'unreadable'])
def test_what_a_pdf_has_cost_counts_even_when_its_move_can_be_neither_finished_nor_undone(two_pdfs, monkeypatch, saved):
    monkeypatch.setattr(SP, 'current_model_and_prompt', lambda: (MODEL, PROMPT))
    s, B, (one, two) = two_pdfs
    put(os.path.join(B, one), 'run.json', saved)
    before, refused = costs.batch_spent(B), second_try(s, B, two)
    assert refused != 'allowed'
    with monkeypatch.context() as m:
        no_way_back(m, s)
        with pytest.raises(TR.Refused, match=r"couldn't be undone.*batch - bb - ") as x:
            TR.move_batch(s, 'bb', [one])
    assert 'nothing was' not in str(x.value) and not os.path.isdir(os.path.join(B, one))
    after = costs.batch_spent(B)
    assert (after['usd'], after.get('unreadable')) == (before['usd'], before.get('unreadable'))
    assert second_try(s, B, two) != 'allowed'
    with pytest.raises(ValueError):
        BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    os.makedirs(os.path.join(B, one))  # another folder of its name says nothing about what the first one cost
    assert costs.batch_spent(B)['usd'] == before['usd'] and second_try(s, B, two) != 'allowed'
    os.rmdir(os.path.join(B, one))
    os.rename(
        os.path.join(TR.trash_dir(s), f'batch - bb - {one}'), os.path.join(B, one)
    )  # moved back by hand: counted once
    assert costs.batch_spent(B)['usd'] == before['usd']


def test_the_cost_is_written_before_the_folder_moves(two_pdfs, monkeypatch):
    s, B, (one, _) = two_pdfs
    real, seen = TR._rename, []

    def rename(s_, src, base):
        seen.append(
            ([x['name'] for x in json.load(open(os.path.join(B, 'trashed.json')))], costs.batch_spent(B)['usd'])
        )
        name = real(s_, src, base)
        seen.append(costs.batch_spent(B)['usd'])
        return name

    monkeypatch.setattr(TR, '_rename', rename)
    TR.move_batch(s, 'bb', [one])
    assert seen == [([one], 1.14), 1.14] and costs.batch_spent(B)['usd'] == 1.14


def test_a_recover_that_can_be_neither_finished_nor_undone_says_so(setup, monkeypatch):
    s = S(setup)
    mid = a_run(setup, s)()['id']
    rename = os.rename
    with monkeypatch.context() as m:
        m.setattr(TR, 'log', lambda *_: (_ for _ in ()).throw(OSError(28, 'No space left on device')))
        m.setattr(
            os,
            'rename',
            lambda a, b: rename(a, b) if str(b).startswith(str(setup / 'runs')) else os.stat('/no/such/file'),
        )
        with pytest.raises(TR.Refused, match='couldn\'t be recovered .* couldn\'t be returned to the Trash: "t1"'):
            TR.put_back(s, mid)


# ------------------------------------------------------------------ a job asked for while something moves
def meanwhile(act):
    """act() in another thread, begun now. Returns (the thread, what it gave or raised)."""
    out = []

    def run():
        try:
            out.append(act())
        except Exception as x:
            out.append(x)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, out


ASKED = {
    a_run: ('Atlas/t1', 'estimate'),
    part_of_a_batch: ('batches/bb/a', 'review'),
    a_whole_batch: ('batches/bb', 'summary'),
}


@pytest.mark.parametrize('kind', list(ASKED))
def test_a_job_asked_for_during_a_move_waits_and_finds_the_folder_gone(setup, monkeypatch, kind):
    s = S(setup)
    move = kind(setup, s)
    run, job = ASKED[kind]
    R = str(setup / 'runs' / run)
    real, asked = TR._rename, []

    def rename(s_, src, base):
        if not asked:
            asked.append(meanwhile(lambda: jobs.create(s['jobs'], job, run, ['true'], {}, R=R, counted=False)))
            asked[0][0].join(0.4)
            assert asked[0][0].is_alive() and not asked[0][1]  # it waits for the move
        return real(s_, src, base)

    monkeypatch.setattr(TR, '_rename', rename)
    move()
    thread, out = asked[0]
    thread.join(20)
    assert not thread.is_alive() and isinstance(out[0], ValueError), out
    assert 'no longer in their place' in str(out[0]) or 'waiting' in str(out[0])
    assert not os.path.exists(R) and not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == job and j['run'] == run]


@pytest.mark.parametrize('kind', [*ASKED, two_uploads])
def test_a_job_queued_just_before_a_move_keeps_everything(setup, monkeypatch, kind):
    """The queue starts it too, so it is running or waiting when the move asks for the last time."""
    s = S(setup)
    move = kind(setup, s)
    run, job = ASKED.get(kind, ('Other/t1', 'estimate'))
    R = str(setup / 'runs' / run)
    argv = ['true', *(b['path'] for b in BK.listing(s))]
    os.makedirs(R, exist_ok=True)
    real, before = TR._nothing_starts, tree(setup / 'runs' / run.split('/')[0])

    def late(*args):
        jobs.create(s['jobs'], job, run, argv, {}, R=R, counted=False)
        return real(*args)

    monkeypatch.setattr(TR, '_nothing_starts', late)
    with pytest.raises(TR.Refused, match='waiting to start|being read by a job'):
        move()
    assert in_trash(setup) == [] and tree(setup / 'runs' / run.split('/')[0]) == before


def test_the_queue_waits_for_a_move(setup, monkeypatch):
    s = S(setup)
    move = a_run(setup, s)
    started = []
    monkeypatch.setattr(jobs, '_start', lambda J, j: started.append(j['id']))
    real, asked = TR._rename, []

    def rename(s_, src, base):
        asked.append(meanwhile(lambda: jobs.tick(s['jobs'], s)))
        asked[0][0].join(0.4)
        assert asked[0][0].is_alive()
        return real(s_, src, base)

    monkeypatch.setattr(TR, '_rename', rename)
    move()
    asked[0][0].join(20)
    assert not asked[0][0].is_alive() and started == [] and in_trash(setup) == ['Atlas - t1']


def test_a_recover_waits_for_the_name_to_be_free(setup, monkeypatch):
    s = S(setup)
    mid = a_run(setup, s)()['id']
    before, real = everything(setup), TR._name_free

    def late(*args, **kwargs):
        jobs.create(s['jobs'], 'estimate', 'Atlas/t1', ['true'], {}, R=None)
        return real(*args, **kwargs)

    monkeypatch.setattr(TR, '_name_free', late)
    with pytest.raises(TR.Refused, match='uses its old name right now'):
        TR.put_back(s, mid)
    assert {k: v for k, v in everything(setup).items() if '/jobs/' not in k} == {
        k: v for k, v in before.items() if '/jobs/' not in k
    }


# ------------------------------------------------------------------ the list of processes can't be read
def broken_ps(monkeypatch, code, text):
    real = subprocess.run

    def run(args, *rest, **kwargs):
        return (
            subprocess.CompletedProcess(args, code, stdout=text, stderr='')
            if args[0] == 'ps'
            else real(args, *rest, **kwargs)
        )

    monkeypatch.setattr(subprocess, 'run', run)


@pytest.mark.parametrize('code,text', [(1, ''), (0, ''), (0, '\n'), (1, ' 1 /sbin/launchd\n')])
def test_a_job_may_be_running_when_the_processes_cannot_be_listed(setup, monkeypatch, code, text):
    s = S(setup)
    move = a_run(setup, s)
    jid = kept_job(s, 1, 'Atlas/t1', status='running')
    put(s['jobs'], os.path.join('jobs', f'{jid}.json'), '{')
    assert not jobs.held(s['jobs'], 'Atlas/t1')  # the list can be read, and no such job runs
    broken_ps(monkeypatch, code, text)
    assert jobholds.commands() is None and jobs.held(s['jobs'], 'Atlas/t1')
    with pytest.raises(TR.Refused):
        move()
    with pytest.raises(ValueError):
        jobs.create(s['jobs'], 'estimate', 'Atlas/t1', ['true'], {}, R=str(setup / 'runs' / 'Atlas' / 't1'))
    assert (setup / 'runs' / 'Atlas' / 't1').is_dir() and in_trash(setup) == []


def test_a_running_job_stays_running_when_ps_finds_nothing(setup, monkeypatch):
    s = S(setup)
    process = alive(s, 'its-id')
    try:
        job = {'id': 'its-id', 'argv': ['true'], 'status': 'running', 'pgid': process.pid, 'child_pid': process.pid}
        broken_ps(monkeypatch, 1, '')
        assert sessions.command_of(process.pid) is None and jobs.group_alive(s['jobs'], job)
    finally:
        ended(process)
    assert sessions.command_of(process.pid) == ''  # it has ended, and that needs no list


# ------------------------------------------------------------------ "Remove from batch"
def test_a_pdf_stays_in_its_saved_batch_while_a_job_may_use_it(setup):
    s = S(setup)
    a_saved_batch(setup, s)
    before = everything(setup / 'runs' / 'batches')
    jid = kept_job(s, 1, 'batches/bb/a', status='running', kind=None)
    process = alive(s, jid)
    try:
        with pytest.raises(ValueError, match='job'):
            BT.remove_saved(s, 'bb', 'a')
    finally:
        ended(process)
    assert everything(setup / 'runs' / 'batches') == before and BK.listing(s) == []


def test_a_pdf_that_cannot_be_removed_stays_in_its_saved_batch(setup, monkeypatch):
    s = S(setup)
    a_saved_batch(setup, s)
    before = everything(setup)
    with (
        full_disk(),
        pytest.raises(ValueError, match=r"couldn't be removed from the batch\. Nothing was changed\. Try again\. "),
    ):
        BT.remove_saved(s, 'bb', 'a')
    assert everything(setup) == before
    real = BT.BK.take_back_locked

    def late(s_, p):
        thread, out = meanwhile(
            lambda: jobs.create(
                s['jobs'], 'estimate', 'batches/bb/a', ['true'], {}, R=os.path.dirname(os.path.dirname(p))
            )
        )
        thread.join(0.4)
        assert thread.is_alive()
        asked.append((thread, out))
        return real(s_, p)

    asked = []
    monkeypatch.setattr(BT.BK, 'take_back_locked', late)
    BT.remove_saved(s, 'bb', 'a')
    asked[0][0].join(20)
    assert [b['name'] for b in BT.books_of(s, 'bb')] == ['b'] and [b['file'] for b in BK.listing(s)] == ['a.pdf']
    assert not asked[0][0].is_alive()
