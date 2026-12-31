"""test_job_checksum.py: a job file that reads well but was changed by something else than the app (webapp/savedfiles.py `altered`), every writer that
has to keep a sound file sound, and a job that ends while the credit is read. No book, no model.

    python -m pytest tests/test_job_checksum.py -q
"""

import json
import os
import re
import signal
import sys
import time
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from test_job_holds import alive, ended  # noqa: E402
from test_shared_money import Batch, refused, single, started  # noqa: E402
from test_spend import spend_setup  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from webapp import credit as CR  # noqa: E402
from webapp import jobholds as JH  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import savedfiles as SF  # noqa: E402
from webapp import sharedmoney as SM  # noqa: E402
from webapp import spend as SP  # noqa: E402

GONE = object()
VALUES = (GONE, None, [], {}, 0, 1, -1, '', 'x', True, False)


def raw(J, jid):
    return json.loads(open(jobs.path(J, jid), encoding='utf-8').read())


def change(J, jid, **values):
    """The file itself, as damage would: what the app writes would match again."""
    data = raw(J, jid)
    for field, value in values.items():
        data.pop(field, None)
        if value is not GONE:
            data[field] = value
    with open(jobs.path(J, jid), 'w', encoding='utf-8') as file:
        file.write(json.dumps(data))


def sound(J):
    """Every job file there is matches its checksum. How many there are."""
    names = [name[:-5] for name in os.listdir(jobs.folder(J)) if name.endswith('.json')]
    for jid in names:
        data = raw(J, jid)
        assert re.fullmatch('[0-9a-f]{64}', data[SF.CHECKSUM]) and not SF.altered(SF.checked(data)), data
        assert not SF.altered(jobs.load(J, jid))
    return len(names)


@pytest.fixture
def running(setup, monkeypatch):  # noqa: F811
    """A batch with a running job of $0.60 and a limit of $1."""
    batch = Batch(setup, monkeypatch, ('a', 'b'), 1.0)
    monkeypatch.setattr(JH, 'commands', lambda: [('99', f'python webapp/jobrun.py jobs {jid}') for jid in batch.live])
    batch.job = batch.ask('a', 0.6)
    batch.tick()
    assert batch.live == {batch.job['id']} and sound(batch.J) == 1
    return batch


# ------------------------------------------------------------------ an altered file
def altered_values(data):
    """Each field with values of every kind, and with those that look right."""
    for field in data:
        if field == SF.CHECKSUM:
            yield from ({field: value} for value in VALUES if value is not GONE)  # without it, the file is an older one
        else:
            yield from ({field: value} for value in VALUES if value is GONE or value is not data[field])
    start, shown = data['spent_at_start'], data['shown']
    yield {'run': 'bb/a'}  # the last part of its folder
    yield {'run': 'batches/bb/b'}
    yield {'run': 'x/r', 'dir': '/runs/x/r'}
    yield {'spent_at_start': {**start, 'counted_usd': -1}}
    yield {'spent_at_start': {**start, 'paid_usd': 5}}
    yield {'shown': {**shown, 'max_usd': 0}}
    yield {'shown': {**shown, 'max_usd': 0.01}}
    yield {'test': True}
    yield {'kind': 'review', 'paid': False, 'env': {}, 'env_set': {}}
    yield from ({'status': status} for status in SF.STATUSES if status != data['status'])
    yield {'a field that nobody reads': 1}


def test_an_altered_file_holds_every_paid_start_until_its_job_ends(running, setup):  # noqa: F811
    J, jid = running.J, running.job['id']
    good, seen = raw(J, jid), 0
    for values in altered_values(good):
        same = all(json.dumps(good.get(k, 'none')) == json.dumps(v) for k, v in values.items() if v is not GONE)
        if same and GONE not in values.values():
            continue
        change(J, jid, **values)
        assert refused(lambda: running.ask('b', 0.1)), values
        assert refused(lambda: single(running.s, setup, 'x/r', 0.1, None)), values
        change(J, jid, **good, **{k: GONE for k in values if k not in good})
        seen += 1
    assert seen > 250
    running.ask('b', 0.1)  # put right, it counts as it did before
    single(running.s, setup, 'x/r', 0.1, None)


@pytest.mark.parametrize('values', [{'run': 'bb/a'}, {'shown': {'max_usd': 0}}, {'test': True}, {'pgid': 5}], ids=str)
def test_it_stays_altered_whatever_is_saved_and_its_end_ends_the_hold(running, setup, values):  # noqa: F811
    J, jid = running.J, running.job['id']
    change(J, jid, **values)
    jobs.update(J, jid, child_pid=7)  # the wrapper
    running.tick()
    jobs.recover(J)
    assert SF.altered(jobs.load(J, jid)) and raw(J, jid)[SF.CHECKSUM] is False
    assert refused(lambda: running.ask('b', 0.1))
    running.end(running.job)
    assert jobs.load(J, jid)['status'] == 'done' and SF.altered(jobs.load(J, jid))
    running.ask('b', 0.1)
    single(running.s, setup, 'x/r', 0.1, None)


def test_an_altered_job_that_waits_is_never_started(setup, monkeypatch):  # noqa: F811
    batch = Batch(setup, monkeypatch, ('a', 'b'), 1.0)
    job = batch.ask('a', 0.6)
    change(batch.J, job['id'], argv=['rm', '-r', 'x'])
    batch.tick()
    assert batch.live == set() and jobs.load(batch.J, job['id'])['status'] == 'failed'
    batch.ask('b', 0.9)


@pytest.mark.parametrize('field', ['then', 'run', 'dir', 'note'])
def test_what_follows_an_altered_job_is_never_queued(setup, monkeypatch, field):  # noqa: F811
    s = settings(setup)
    J, R = s['jobs'], setup / 'runs' / 'a' / 'r'
    R.mkdir(parents=True)
    then = {'kind': 'apply', 'argv': ['true'], 'env': {}}
    job = jobs.create(J, 'rerun', 'a/r', ['true'], {}, R=str(R), then=then)
    jobs.update(J, job['id'], status='done', exit=0, ended=jobs.now())
    change(J, job['id'], **{field: {**then, 'argv': ['rm', '-r', 'x']} if field == 'then' else 'x/r'})
    for _ in range(2):
        jobs.tick(J, s)
    (left,) = jobs.all_jobs(J)
    assert left['then_job'] == 'refused' and raw(J, job['id'])[SF.CHECKSUM] is False


@pytest.mark.parametrize('values', [{'run': 'bb/a'}, {'run': 'x/r'}, {'status': 'done'}, {'status': 'needs-spend'}])
def test_the_run_of_an_altered_job_is_held_while_its_wrapper_runs(running, monkeypatch, values):
    J, jid = running.J, running.job['id']
    change(J, jid, **values)
    jobs.all_jobs(J)
    assert jobs.held(J, 'batches/bb/a') and jobs.held(J, 'batches/bb') and not jobs.held(J, 'batches/bb/b')
    running.live.clear()
    jobs.all_jobs(J)
    assert not jobs.held(J, 'batches/bb/a')
    asked = []
    monkeypatch.setattr(JH, 'commands', lambda: asked.append(1) or [])
    for _ in range(3):  # its job is over for good: the processes aren't listed again for it
        jobs.all_jobs(J)
        assert not jobs.held(J, 'batches/bb/a')
    assert asked == []


def test_an_altered_process_number_never_stops_or_hides_a_job(setup, monkeypatch):  # noqa: F811
    s, sent = settings(setup), []
    job = single(s, setup, 'a/r', 0.6, None)
    process = alive(s, job['id'])
    try:
        jobs.update(s['jobs'], job['id'], status='running', started=jobs.now(), pgid=process.pid, pid=process.pid)
        change(s['jobs'], job['id'], pgid=2**30)
        for _ in range(100):
            if JH.wrapper(job['id']):
                break
            time.sleep(0.05)
        jobs.tick(s['jobs'], s)
        assert jobs.load(s['jobs'], job['id'])['status'] == 'running'
        monkeypatch.setattr(os, 'killpg', lambda group, number: sent.append((group, number)))
        assert jobs.interrupt(s['jobs'], job['id']) == (True, None)
        assert (process.pid, signal.SIGINT) in sent and {number for group, number in sent if group != process.pid} <= {
            0
        }
    finally:
        monkeypatch.undo()
        ended(process)
    jobs.tick(s['jobs'], s)
    assert jobs.load(s['jobs'], job['id'])['status'] == 'interrupted'


# ------------------------------------------------------------------ a file from before there were checksums
def test_an_older_file_is_read_and_saved_as_before(running):
    J, jid = running.J, running.job['id']
    change(J, jid, **{SF.CHECKSUM: GONE})
    job = jobs.load(J, jid)
    assert job == raw(J, jid) and not SF.altered(job) and JH.batch_known(job) and SM.approved(job) == 0.6
    change(J, jid, note='x')
    jobs.update(J, jid, child_pid=7)
    assert SF.CHECKSUM not in raw(J, jid)  # nothing is known about it, so it is never vouched for
    running.ask('b', 0.4)


# ------------------------------------------------------------------ every writer
def test_only_one_place_writes_a_job_file():
    folder = os.path.join(HERE, 'webapp')
    text = {n: open(os.path.join(folder, n), encoding='utf-8').read() for n in os.listdir(folder) if n.endswith('.py')}
    assert [n for n, t in text.items() for _ in re.findall(r'write_\w+\(\s*(?:jobs\.)?path\(', t)] == ['jobs.py']
    assert not any(re.search(r'\bjobs\.path\(', t) for t in text.values())  # nobody else asks where one is


ODD = {
    'note': 'ʻokina 日本 \u2028 \x00',
    'pair': (1, 2.0),
    'map': {1: 0.1 + 0.2, 'b': 1e-7, 'a': 10**20},
    'shown': {'x_usd': 0.30000000000000004},
}


def test_whatever_is_saved_reads_as_sound(setup):  # noqa: F811
    s = settings(setup)
    job = single(s, setup, 'a/r', 0.6, None, **{k: v for k, v in ODD.items() if k != 'shown'})
    for more in (ODD, {'env': {'B': 'é', 'A': ''}}, {'exit': -9}, {'url': None, 'then_job': 'refused'}):
        jobs.update(s['jobs'], job['id'], **more)
        assert sound(s['jobs']) == 1


def wait(s, jid):
    for _ in range(400):
        jobs.tick(s['jobs'], s)
        job = jobs.load(s['jobs'], jid)
        if job['status'] not in jobs.ACTIVE:
            return job
        time.sleep(0.05)
    raise AssertionError(job)


def test_the_queue_and_the_wrapper_keep_a_file_sound(setup, monkeypatch):  # noqa: F811
    """Real processes: a job and what follows it, one that fails, one whose command can't start, and one whose start failed."""
    s = settings(setup)
    J, env, R = s['jobs'], dict(os.environ), setup / 'runs' / 'a' / 'r'
    R.mkdir(parents=True)

    def ask(argv, **more):
        return jobs.create(J, 'rerun', 'a/r', argv, env, R=str(R), **more)

    then = {'kind': 'apply', 'argv': [sys.executable, '-c', 'pass'], 'env': env}
    first = wait(s, ask([sys.executable, '-c', 'print("é")'], then=then)['id'])
    assert first['status'] == 'done'
    assert wait(s, first['then_job'])['status'] == 'done' and sound(J) == 2
    assert wait(s, ask([sys.executable, '-c', 'raise SystemExit(3)'])['id'])['exit'] == 3 and sound(J) == 3
    assert wait(s, ask(['/no such command'])['id'])['exit'] == 127 and sound(J) == 4
    job = ask([sys.executable, '-c', 'pass'])
    with monkeypatch.context() as m:
        m.setattr(jobs.subprocess, 'Popen', lambda *a, **kw: (_ for _ in ()).throw(OSError('no room')))
        jobs.tick(J, s)
    assert jobs.load(J, job['id'])['status'] == 'queued' and sound(J) == 5
    assert wait(s, job['id'])['status'] == 'done' and sound(J) == 5


def test_every_other_change_keeps_a_file_sound(setup, monkeypatch):  # noqa: F811
    s = settings(setup)
    J, live = s['jobs'], set()
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: j['id'] in live)
    one = single(s, setup, 'a/r', 0.6, None)
    jobs.recover(J)  # a restart of the app
    assert jobs.load(J, one['id'])['status'] == 'needs-spend' and sound(J) == 1
    assert jobs.dismiss(J, 'a/r') == 1 and sound(J) == 1
    two = single(s, setup, 'a/r', 0.6, None)
    jobs.update(J, two['id'], status='running', started=jobs.now(), pgid=99)
    jobs.tick(J, s)
    assert jobs.load(J, two['id'])['status'] == 'interrupted' and sound(J) == 2
    live.add(two['id'])
    jobs.tick(J, s)
    assert jobs.load(J, two['id'])['status'] == 'running' and sound(J) == 2
    B = setup / 'runs' / 'batches' / 'bb'
    wanted = []
    for name in ('p', 'q'):
        (B / name).mkdir(parents=True)
        more = {'kind': 'batch-estimate', 'run': f'batches/bb/{name}', 'argv': ['true'], 'env': {}, 'env_set': {}}
        wanted.append({**more, 'R': str(B / name), 'extra': {'book_sha': 'x'}})
    assert len(jobs.create_estimates(J, wanted)) == 2 and sound(J) == 4
    for n, files in enumerate(([], ['review.json'], ['record.json'])):  # a finished review and what follows it
        R = setup / 'runs' / 'c' / f'r{n}'
        R.mkdir(parents=True)
        job = jobs.create(J, 'review', f'c/r{n}', ['true'], {}, R=str(R), counted=False, auto_apply=True)
        jobs.update(J, job['id'], status='done', started=jobs.now(), ended=jobs.now(), exit=0)
        for name in files:
            (R / name).write_text('{}')
    RN.auto_apply(s)
    assert [jobs.load(J, j['id'])['then_job'] is not None for j in jobs.all_jobs(J) if j.get('auto_apply')] == [
        True
    ] * 3
    assert sound(J) >= 7


# ------------------------------------------------------------------ a job that ends while the credit is read
@pytest.fixture
def click(setup, monkeypatch):  # noqa: F811
    """(settings, start(), reads): a run of up to $0.62 beside two running ones of $0.60. reads: what each credit read does before it answers."""
    s, R, est = spend_setup(setup)
    others = []
    for run in ('a/r', 'b/r'):
        others.append(single(s, setup, run, 0.6, None))
        started(s, others[-1], '2026-01-01T00:00:00')
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: j['status'] == 'running')
    reads, asked = [], []

    def check(timeout=30):
        n = len(asked)
        asked.append(1)
        return (reads[n]() if n < len(reads) else None) or 1.0, None

    monkeypatch.setattr(CR, 'check', check)

    def start():
        asked.clear()
        return NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']})

    def end(n, paid=0.0, left=None):
        def ending():
            if paid:
                R = others[n]['dir']
                with open(os.path.join(R, 'run.json'), 'w', encoding='utf-8') as file:
                    file.write(json.dumps({'usage': {'cost_usd': paid}}))
            jobs.update(s['jobs'], others[n]['id'], status='failed', exit=1, ended=jobs.now())
            return left

        return ending

    return s, start, reads, asked, end


def test_a_job_that_ends_during_the_read_costs_no_second_click(click):
    s, start, reads, asked, end = click
    end(1)()
    reads.append(end(0))
    assert start()['kind'] == 'spend' and len(asked) == 2


def test_two_jobs_that_end_one_after_the_other_during_both_reads(click):
    s, start, reads, asked, end = click
    reads.extend([end(0), end(1)])
    with pytest.raises(ValueError) as x:
        start()
    assert str(x.value) == SM.MOVED and len(asked) == 2
    assert not re.search('waiting|running|changed', SM.MOVED) and 'Nothing was started.' in SM.MOVED
    assert all(j['kind'] != 'spend' or j['status'] == 'failed' for j in jobs.all_jobs(s['jobs']))
    reads.clear()
    assert start()['kind'] == 'spend'


def test_a_job_that_still_runs_is_the_reason_when_it_is_one(click):
    s, start, reads, asked, end = click
    reads.append(end(0))
    with pytest.raises(
        ValueError, match=r'Another \$0.60 is held for another run or batch whose AI requests are waiting or running'
    ):
        start()


def test_a_charge_that_the_first_read_missed_is_never_lost(click):
    s, start, reads, asked, end = click
    end(1)()
    reads.extend([end(0, paid=0.55, left=1.0), lambda: 0.45])  # the first answer was made before the charge
    with pytest.raises(ValueError, match=r'more than the \$0.45 of credit left\.$'):
        start()
    assert len(asked) == 2


def test_a_job_that_ends_between_the_last_look_and_the_queue(click, monkeypatch):
    s, start, reads, asked, end = click
    end(1)()
    end(0)()
    create = jobs.create

    def late(*args, **more):
        monkeypatch.setattr(jobs, 'create', create)
        other = single(s, Path(s['runs']).parent, 'd/r', 0.6, None)
        started(s, other, jobs.now())
        jobs.update(s['jobs'], other['id'], status='failed', exit=1, ended=jobs.now())
        return create(*args, **more)

    monkeypatch.setattr(jobs, 'create', late)
    with pytest.raises(ValueError) as x:
        start()
    assert str(x.value) == SM.MOVED
    assert start()['kind'] == 'spend'


@pytest.mark.parametrize(
    'first', [None, 0.65, 1.0], ids=['no read works', 'the first has one charge', 'the first has none']
)
def test_a_charge_is_never_missed_when_the_credit_cannot_be_read(click, monkeypatch, first):
    """One job ends during each read, each charged $0.35: $0.30 of $1.00 is left. The last read fails."""
    s, start, reads, asked, end = click
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (1.0, None))
    SP.check_credit(s)
    left = [first] if first else []

    def check(timeout=30):
        n = len(asked)
        asked.append(1)
        if n < 2:
            end(n, paid=0.35)()
        return (left.pop(), None) if left else (None, 'unreachable')

    monkeypatch.setattr(CR, 'check', check)
    for reads_now in (len(left) + 1, 1):  # the second click has an older figure only: refused again
        with pytest.raises(ValueError) as x:
            start()
        assert str(x.value) == SP.credit_unread('unreachable') and len(asked) == reads_now
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (0.3, None))
    with pytest.raises(ValueError, match=r'more than the \$0.30 of credit left\.$'):
        start()


def test_a_running_job_counts_at_its_maximum_when_the_credit_cannot_be_read(click, monkeypatch):
    """What it was charged since the last figure isn't in that figure: $0.35 of it is gone, and it may still cost $0.25."""
    s, start, reads, asked, end = click
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (1.0, None))
    end(1)()
    SP.check_credit(s)
    (Path(s['runs']) / 'a' / 'r' / 'run.json').write_text(json.dumps({'usage': {'cost_usd': 0.35}}))
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (None, 'unreachable'))
    with pytest.raises(ValueError, match=r'more than the \$0.40 of credit left\. Another \$0.60 is held'):
        start()
