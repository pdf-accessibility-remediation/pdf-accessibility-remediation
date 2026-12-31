"""test_job_holds.py: a job that may still be alive keeps its folder (webapp/jobs.py held): a move to the Trash, a Recover, a start and the queue all ask
the same question, whatever list of jobs the caller had read. No book, no model.

    python -m pytest tests/test_job_holds.py -q
"""

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from test_batches import ready_batch, refill  # noqa: E402
from test_damaged_details import folder, kept_job, put, queue  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import home as HM  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runmeta as RM  # noqa: E402
from webapp import savedfiles as SF  # noqa: E402
from webapp import trash as TR  # noqa: E402

GOOD = {'status': 'done', 'original': {'file': 'The Atlas.pdf', 'sha256': 'a' * 64, 'pages': 12}}
BAD_GROUPS = [None, 0, False, [], {}, '', '4321', [4321], True, -1, 1, 2.5, 10**30, 'missing']
UNKNOWN = [{'status': x} for x in (None, '', 'runing', 'Running', 'ended', 3, True, ['running'], ['done'], {})]
UNKNOWN += [{'kind': x, 'status': 'running'} for x in (None, '', 3, [], ['estimate'])]
UNKNOWN += [{'id': 'other', 'status': 'running'}]


def cut(s, jid, key):
    """The job file without this value at all."""
    path = jobs.path(s['jobs'], jid)
    data = json.load(open(path, encoding='utf-8'))
    del data[key]
    put(s['jobs'], os.path.join('jobs', f'{jid}.json'), json.dumps(data))


def alive(s, jid):
    """A process that looks like the job's own wrapper."""
    return subprocess.Popen(
        [sys.executable, '-c', 'import time; time.sleep(60)', 'webapp/jobrun.py', s['jobs'], jid],
        start_new_session=True,
    )


def ended(process):
    process.kill()
    process.wait()


# ------------------------------------------------------------------ a running job whose group number can't be read
@pytest.mark.parametrize('pgid', BAD_GROUPS, ids=repr)
def test_a_running_job_without_a_readable_group_is_looked_for(setup, monkeypatch, pgid):
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    sent = []
    monkeypatch.setattr(os, 'killpg', lambda *a: sent.append(a))
    folder(setup, RM.INTAKE, json.dumps(GOOD))
    jid = kept_job(s, 1, 'The_Atlas/t1', status='running', pgid=pgid)
    if pgid == 'missing':
        cut(s, jid, 'pgid')
    process = alive(s, jid)
    try:
        jobs.tick(s['jobs'], s)
        assert jobs.load(s['jobs'], jid)['status'] == 'running'
        with pytest.raises(TR.Refused):
            TR.move_run(s, 'The_Atlas/t1')
        assert jobs.busy(s['jobs'], 'The_Atlas/t1', str(setup / 'runs' / 'The_Atlas' / 't1'))
        assert jobs.interrupt(s['jobs'], jid, s['runs'])[0] is False
    finally:
        ended(process)
    jobs.tick(s['jobs'], s)
    assert jobs.load(s['jobs'], jid)['status'] == 'interrupted' and sent == []  # gone: its run is free again
    assert jobs.busy(s['jobs'], 'The_Atlas/t1', str(setup / 'runs' / 'The_Atlas' / 't1')) is None


@pytest.mark.parametrize('pgid', [None, 0, False, [], 'missing'], ids=repr)
def test_a_job_that_ended_before_it_had_a_group_stays_ended(setup, pgid):
    """An older file, or one whose app stopped: known to have ended, so no process is looked for."""
    s = settings(setup)
    jid = kept_job(s, 1, 'odd/t1', status='interrupted', pgid=pgid)
    if pgid == 'missing':
        cut(s, jid, 'pgid')
    process = alive(s, jid)
    try:
        jobs.tick(s['jobs'], s)
        assert jobs.load(s['jobs'], jid)['status'] == 'interrupted'
    finally:
        ended(process)


# ------------------------------------------------------------------ a job whose state can't be told
def words_of(call):
    with pytest.raises((ValueError, TR.Refused)) as refused:
        call()
    return str(refused.value)


@pytest.mark.parametrize('changed', UNKNOWN, ids=repr)
def test_a_job_whose_state_cannot_be_told_holds_its_run(setup, monkeypatch, changed):
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    started = queue(s, monkeypatch)
    kept_job(s, 1, 'The_Atlas/t1', **changed)
    kept_job(s, 2, 'The_Atlas/t1')  # waiting, from before the damage
    kept_job(s, 3, 'Other/t1')
    whole = jobs.all_jobs(s['jobs'])
    assert [j['run'] for j in whole] == ['The_Atlas/t1', 'Other/t1']
    start, move = (jobs.held_message(s['jobs'], 'The_Atlas/t1', acted).text for acted in ('started', 'moved'))
    assert "one of this PDF's jobs are damaged" in start and 'Nothing was started' in start and 'moved' in move
    for al in (None, whole, []):  # a caller's own list never has it
        assert jobs.busy(s['jobs'], 'The_Atlas/t1', R, al=al) == start
        assert TR.why_busy(s, 'The_Atlas/t1', R, al) == move
    assert jobs.busy(s['jobs'], 'Other/t1', R + '-none') is not None  # its own job
    assert move in words_of(lambda: TR.move_run(s, 'The_Atlas/t1')) and os.path.isdir(R)
    assert words_of(lambda: jobs.create(s['jobs'], 'estimate', 'The_Atlas/t1', ['true'], {}, R=R)) == start
    jobs.tick(s['jobs'], s)
    assert started == ['Other/t1']  # the waiting job of the same run stays where it is, and the queue goes on
    assert HM.page(s)


@pytest.mark.parametrize('status', SF.ENDED)
@pytest.mark.parametrize('changed', [{'kind': None}, {'kind': 3}, {'id': 'other'}], ids=repr)
def test_a_damaged_job_that_says_it_ended_holds_nothing(setup, changed, status):
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    kept_job(s, 1, 'The_Atlas/t1', **{**changed, 'status': status})
    assert jobs.busy(s['jobs'], 'The_Atlas/t1', R) is None and TR.why_busy(s, 'The_Atlas/t1', R) is None
    TR.move_run(s, 'The_Atlas/t1')
    assert not os.path.isdir(R)


def test_a_job_that_names_no_run_holds_while_its_process_lives(setup):
    """Which run it works on can't be told, so nothing moves or starts until it stops. Without a process it holds nothing."""
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    for n, text in enumerate(('{', '[]', '{"run": 3, "status": "running"}', '', json.dumps({'status': 'running'}))):
        jid = f'20261230-09000{n}-000000-estimate'
        put(s['jobs'], os.path.join('jobs', f'{jid}.json'), text)
        assert jobs.busy(s['jobs'], 'The_Atlas/t1', R) is None and TR.why_busy(s, 'The_Atlas/t1', R) is None, text
        process = alive(s, jid)
        try:
            start = jobs.busy(s['jobs'], 'The_Atlas/t1', R)
            assert 'The saved details of a job are damaged' in start and 'which PDF the job is for' in start, text
            assert 'Nothing was moved.' in TR.why_busy(s, 'The_Atlas/t1', R, []), text
        finally:
            ended(process)


@pytest.mark.parametrize('changed', UNKNOWN[:6] + UNKNOWN[-6:], ids=repr)
def test_a_pdf_of_a_batch_holds_the_batch(setup, monkeypatch, changed):
    """And the batch's own job holds each of its PDFs: neither is moved, sent, estimated or put back meanwhile."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, test_batch_from='v8-p7a', trash_dir=str(setup / 'Trash'))
    ready_batch(setup, s)
    shown = BT.state(s, 'bb')
    first, second = [b['name'] for b in shown['books']]
    mid = TR.move_batch(s, 'bb', [second])['id']
    before = len(jobs.all_jobs(s['jobs']))
    for run in (f'batches/bb/{first}', 'batches/bb'):
        kept_job(s, 1, run, **changed)
        for names in ([first], None):
            assert 'Nothing was moved.' in words_of(lambda names=names: TR.move_batch(s, 'bb', names))
        start = jobs.held_message(s['jobs'], 'batches/bb', 'started').text
        assert "one of this batch's jobs are damaged" in start
        assert words_of(lambda: BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})) == start
        assert words_of(lambda: BT.again(s, 'bb')) == start
        if run == 'batches/bb':
            assert "a job of this PDF's batch are damaged" in TR.why_busy(s, f'batches/bb/{first}', None, [])
        assert words_of(lambda: TR.put_back(s, mid))
        assert [x['why'] for x in TR.listing(s) if x['id'] == mid] != [None]
    assert len(jobs.all_jobs(s['jobs'])) == before
    kept_job(s, 1, 'batches/bb', **{**changed, 'status': 'done'})
    TR.put_back(s, mid)
    assert BT.state(s, 'bb')['spend']['ok']


def test_a_label_named_by_a_held_job_is_not_given_to_another_run(setup, monkeypatch):
    s = settings(setup)
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    R = os.path.join(s['runs'], 'Two', 't1')
    kept_job(s, 1, 'Two/t1', status='odd', dir=os.path.abspath(R))
    assert NR.run_taken(s, R)
    refill(setup)
    kept_job(s, 2, 'batches/bb', status='odd')
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)][:2], 'bb')
    assert {j['run'].split('/')[1] for j in js} == {'bb_2'}


def test_an_uploaded_pdf_that_a_held_job_may_read_stays(setup, monkeypatch):
    """An upload has no folder of its own: the job names it by its path or by what it holds."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    book, other = BK.listing(s)[:2]
    odd = {'status': 'odd', 'run': 'Gone/t1'}
    for named in ({'argv': ['bash', 'run_api.sh', book['path'], 'x', 'y']}, {'book_sha': book['key']}):
        kept_job(s, 1, **{'own_run': 'Gone/t1', **{k: v for k, v in odd.items() if k != 'run'}, **named})
        assert TR.plan_pdf(s, book['key'])['refused'] and TR.plan_pdf(s, other['key'])['refused'] is None
        with pytest.raises(TR.Refused):
            TR.move_pdf(s, book['key'])
    kept_job(s, 1, 'Gone/t1', status='done', kind=3, book_sha=book['key'])
    assert TR.plan_pdf(s, book['key'])['refused'] is None


def test_the_rule_reads_each_file_of_the_jobs_once(setup, monkeypatch):
    """A page asks often: a file that hasn't changed isn't read again, and one that has is."""
    s = settings(setup)
    for n in range(1, 6):
        kept_job(s, n, f'odd/t{n}', status='done')
    jobs.all_jobs(s['jobs'])
    read = []
    real = RM.load
    monkeypatch.setattr(RM, 'load', lambda path: read.append(path) or real(path))
    assert jobs.held(s['jobs'], 'odd/t1') is False and read == []
    kept_job(s, 1, 'odd/t1', status='odd')
    assert jobs.held(s['jobs'], 'odd/t1') is True and jobs.held(s['jobs'], 'odd/t2') is False
    kept_job(s, 1, 'odd/t1', status='done')
    assert jobs.held(s['jobs'], 'odd/t1') is False


def test_every_status_the_app_writes_is_known():
    """One left out of the list would hold the folder of a whole job."""
    import re

    written = set()
    for name in ('jobs.py', 'jobrun.py', 'runs.py', 'server.py', 'lang.py', 'newrun.py', 'batches.py', 'trash.py'):
        source = open(os.path.join(HERE, 'webapp', name), encoding='utf-8').read()
        written |= set(re.findall(r"\bstatus='([a-z-]+)'", source))
    assert written and written <= set(SF.STATUSES)
