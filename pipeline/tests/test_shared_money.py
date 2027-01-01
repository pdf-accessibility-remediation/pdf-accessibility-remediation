"""test_shared_money.py: paid jobs that share a limit never pass it together, whatever the order they are asked for, start and end in
(webapp/sharedmoney.py). No book, no model: tests/fakeor answers the requests.

    python -m pytest tests/test_shared_money.py -q
"""

import ast
import itertools
import json
import math
import os
import random
import re
import subprocess
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
import test_ai_retry as AR  # noqa: E402
import test_hecheck_app as HE  # noqa: E402
import test_ocr_lang_suggest as OCR  # noqa: E402
from lib import costs, requestbudget  # noqa: E402
from test_batches import body, ready_batch, refill  # noqa: E402
from test_job_holds import alive, ended  # noqa: E402
from test_spend import MODEL, PROMPT, spend_setup  # noqa: E402
from test_still_approved import PLAIN, click  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from test_webapp_held import held_run  # noqa: E402
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import credit as CR  # noqa: E402
from webapp import failures as F  # noqa: E402
from webapp import jobholds as JH  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import lang as LG  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import savedfiles as SF  # noqa: E402
from webapp import sharedmoney as SM  # noqa: E402
from webapp import spend as SP  # noqa: E402


def counted(B):
    return costs.batch_spent(str(B))['usd'] + requestbudget.batch_not_known(str(B))


# ------------------------------------------------------------------ with the real scripts
@pytest.mark.parametrize('failed', [AR.NO_CHARGE, {}], ids=['refused at no charge', 'may have been charged'])
def test_two_retries_asked_for_before_either_ran_stay_within_the_batch_limit(setup, monkeypatch, failed):  # noqa: F811
    """Each fits alone, and only one of them fits."""
    monkeypatch.setattr(SP, 'credit_read', lambda s: 50.0)
    B, most, each = setup / 'runs' / 'batches' / 'bb', 0, 0
    for i, name in enumerate(('one', 'two')):
        own, R = setup / name, B / name
        own.mkdir()
        settings_ = {'AUTO': '1', 'REVIEW': '1', 'PAGE_READS': 'off', 'RUN_DIR': str(R)}
        out, _, _ = AR.run(own, AR.book(own, n=169 + i), fail=(1, 2), fake=failed, **settings_)
        assert out.returncode == 0, out.stderr[-2000:]
        est = SP.retry_estimate(str(R), 'language')
        most, each = max(most, est['worst_case_usd']), est['per_call_worst_usd'] * 0.8
    limit = math.ceil((counted(B) + most + 0.00001) * 100) / 100
    s = settings(setup, limits={'per_batch_usd': limit}, max_jobs=1)

    def ask(name):
        R = str(B / name)
        return RN.start_ai_retry(s, f'batches/bb/{name}', R, {'fingerprint': SP.retry_fingerprint(R, 'language')})

    def run(job):
        started = []
        with monkeypatch.context() as m:
            m.setattr(jobs, '_start', lambda J, j: started.append(j['id']))
            jobs.tick(s['jobs'], s)
        assert started == [job['id']]
        env = AR.fake_env(setup, cost=each)
        env.update(job['env_set'])
        out = subprocess.run(job['argv'], cwd=HERE, env=env, capture_output=True, text=True)
        jobs.update(s['jobs'], job['id'], status='done', exit=out.returncode)
        assert out.returncode == 0, out.stderr[-2000:]
        assert [c['kind'] for c in map(json.loads, open(setup / 'calls.jsonl'))] == ['language']

    first = ask('one')
    with pytest.raises(ValueError, match='is held for another PDF in this batch'):
        ask('two')
    run(first)
    assert counted(B) <= limit
    with pytest.raises(ValueError, match=r"within this batch's limit of \$[\d.]+\. The limit can be raised"):
        ask('two')
    s['limits']['per_batch_usd'] = limit = counted(B) + most  # it fits to the last part of a cent
    second = ask('two')
    assert most <= float(second['env_set']['LANGUAGE_MAX_USD']) <= most + 0.000001
    run(second)
    assert counted(B) <= limit


# ------------------------------------------------------------------ jobs that only write what they cost
class Batch:
    """A batch whose paid jobs are played: each writes what it was charged into its folder's run.json, as the steps do."""

    def __init__(self, t, monkeypatch, names, limit, **more):
        self.s = settings(t, limits={'per_batch_usd': limit}, max_jobs=2, **more)
        self.J, self.B, self.names = self.s['jobs'], t / 'runs' / 'batches' / 'bb', names
        self.live = set()
        for name in names:
            (self.B / name).mkdir(parents=True)
            self.cost(name)
        monkeypatch.setattr(jobs, '_start', self._start)
        monkeypatch.setattr(jobs, 'group_alive', lambda J, j: j['id'] in self.live)

    def _start(self, J, job):
        self.live.add(job['id'])
        job.update(status='running', started=jobs.now(), pgid=99, pid=99)
        jobs.save(J, job)

    def cost(self, name, paid=0.0, unknown=0.0):
        run = {'usage': {'cost_usd': paid}, 'charge_not_known': {'worst_usd': unknown}}
        (self.B / name / 'run.json').write_text(json.dumps(run))

    def paid(self, name):
        run = json.loads((self.B / name / 'run.json').read_text())
        return run['usage']['cost_usd'], run['charge_not_known']['worst_usd']

    def ask(self, name, most, kind='ai-retry', credit=None, **more):
        env = {'AUTO': '1'}
        extra = {'fingerprint': 'f', 'shown': {'max_usd': most}, **more}
        money = {'limits': costs.limits_of(self.s), 'credit': credit}
        run, R = f'batches/bb/{name}', str(self.B / name)
        return jobs.create(
            self.J, kind, run, ['true'], env, env_set=env, R=R, paid=True, counted=False, money=money, **extra
        )

    def tick(self):
        jobs.tick(self.J, self.s)

    def end(self, job, status='done', **more):
        self.live.discard(job['id'])
        jobs.update(self.J, job['id'], status=status, ended=jobs.now(), **more)


def test_two_clicks_at_the_same_moment_never_both_pass(setup, monkeypatch):  # noqa: F811
    batch, out = Batch(setup, monkeypatch, ('a', 'b', 'c', 'd'), 1.0), []
    gate = threading.Barrier(4)

    def one(name):
        gate.wait()
        try:
            out.append(batch.ask(name, 0.6)['run'])
        except ValueError as x:
            out.append(x)

    threads = [threading.Thread(target=one, args=(name,)) for name in batch.names]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert len(out) == 4 and sum(isinstance(x, str) for x in out) == 1


@pytest.mark.parametrize('seed', range(12))
def test_no_order_of_events_passes_the_limit_or_leaves_money_held(setup, monkeypatch, seed):  # noqa: F811
    """What was charged, what may have been and what the unfinished jobs may still spend are added up here on their own, after every step. A job is
    accepted exactly when it fits."""
    turn, limit = random.Random(seed), 3.0
    batch = Batch(setup, monkeypatch, [f'p{i}' for i in range(5)], limit)
    left, going = {}, {}  # what each unfinished job may still spend; its record
    seen = {'accepted': 0, 'refused': 0, 'failed': 0}

    def total():
        return sum(sum(batch.paid(n)) for n in batch.names) + sum(left.values())

    for _ in range(70):
        what = turn.choice(('ask', 'ask', 'tick', 'charge', 'charge', 'end', 'cancel', 'back'))
        running = [i for i, j in going.items() if (jobs.load(batch.J, i) or {})['status'] == 'running']
        if what == 'ask' and (free := [n for n in batch.names if n not in {j['name'] for j in going.values()}]):
            name, most = turn.choice(free), round(turn.uniform(0.05, 1.4), 6)
            fits = round(total() + most, 6) <= limit
            try:
                job = batch.ask(name, most)
            except ValueError as x:
                assert not fits, (str(x), total(), most)
                seen['refused'] += 1
            else:
                assert fits, (total(), most)
                left[job['id']], going[job['id']] = most, {**job, 'name': name}
                seen['accepted'] += 1
        elif what == 'tick':
            batch.tick()
        elif what == 'charge' and running:  # a request: held at its worst case first, then charged or left as not known
            i = turn.choice(running)
            name, worst = going[i]['name'], round(turn.uniform(0, left[i]), 6)
            paid, unknown = batch.paid(name)
            batch.cost(name, paid, round(unknown + worst, 6))
            left[i] = round(left[i] - worst, 6)
            assert round(total(), 6) <= limit
            if turn.random() < 0.7:  # it cost less: the rest may be spent again
                cost = round(worst * turn.random(), 6)
                batch.cost(name, round(paid + cost, 6), unknown)
                left[i] = round(left[i] + worst - cost, 6)
        elif what in ('end', 'cancel', 'back') and running:
            i = turn.choice(running)
            if (
                what == 'back'
            ):  # marked interrupted by mistake: it still runs, so it still holds its money until the next pass marks it running
                jobs.update(batch.J, i, status='interrupted', ended=jobs.now())
                continue
            batch.end(going[i], *(['done'] if what == 'end' else ['interrupted']), exit=0 if what == 'end' else None)
            seen['failed'] += what == 'cancel'
            del left[i], going[i]
        assert round(total(), 6) <= limit
    for i in list(going):
        batch.end(going[i], 'failed', exit=1)
    al = jobs.all_jobs(batch.J)
    assert SM.unfinished(al, lambda j: j['id'] in batch.live) == []
    room = SM.batch_room(SM.asked('ai-retry', 'batches/bb/p0', str(batch.B / 'p0'), 0.1), [], limit)
    assert room.held == 0 and room.used == pytest.approx(sum(sum(batch.paid(n)) for n in batch.names))
    if room.left > 0:
        batch.ask('p0', room.left)  # all that is left can be used again
    assert seen['accepted'] and seen['refused']


def test_a_running_job_never_counts_twice(setup, monkeypatch):  # noqa: F811
    batch = Batch(setup, monkeypatch, ('a', 'b', 'c'), 2.0)
    first = batch.ask('a', 1.0)
    batch.tick()
    assert jobs.load(batch.J, first['id'])['spent_at_start'] == {'paid_usd': 0.0, 'counted_usd': 0.0}
    batch.cost('a', 0.7, 0.2)  # most of its amount is recorded already: together still 1.0
    with pytest.raises(ValueError, match=re.escape('Up to $0.10 of the limit is held for another PDF in this batch')):
        batch.ask('b', 1.01)
    batch.ask('b', 1.0)
    batch.end(first)  # it cost 0.9
    with pytest.raises(ValueError, match='more than the \\$0.10 left'):
        batch.ask('c', 0.11)
    batch.ask('c', 0.1)


@pytest.mark.parametrize('how', ['done', 'failed', 'interrupted', 'superseded', 'needs-spend', 'removed'])
def test_a_job_that_is_over_holds_nothing(setup, monkeypatch, how):  # noqa: F811
    batch = Batch(setup, monkeypatch, ('a', 'b'), 1.0)
    job = batch.ask('a', 0.9)
    with pytest.raises(ValueError):
        batch.ask('b', 0.9)
    if how == 'needs-spend':
        jobs.recover(batch.J)  # the app was restarted: it never starts by itself
    elif how == 'removed':
        os.remove(jobs.path(batch.J, job['id']))
    else:
        batch.end(job, how)
    batch.ask('b', 0.9)


def test_free_jobs_and_saved_replies_hold_nothing(setup, monkeypatch):  # noqa: F811
    batch = Batch(setup, monkeypatch, ('a', 'b', 'c'), 1.0)
    batch.ask('a', 50.0, test=True)
    jobs.create(batch.J, 'review', 'batches/bb/b', ['true'], {}, R=str(batch.B / 'b'), counted=False)
    batch.ask('c', 1.0)


# ------------------------------------------------------------------ when its turn comes
@pytest.mark.parametrize('first', [0.9, 0.4], ids=['no room', 'room'])
def test_the_limit_is_looked_at_again_when_a_job_starts(setup, monkeypatch, first):  # noqa: F811
    """The limit was lowered while both waited: the older one goes first."""
    batch = Batch(setup, monkeypatch, ('a', 'b'), 2.0)
    one, two = batch.ask('a', first), batch.ask('b', 0.6)
    batch.s['limits']['per_batch_usd'] = 1.0
    batch.tick()
    states = [jobs.load(batch.J, j['id'])['status'] for j in (one, two)]
    assert states == ['running', 'failed' if first == 0.9 else 'running']
    if first == 0.9:
        card = F.explain(batch.s, str(batch.B / 'b'), jobs.load(batch.J, two['id']))
        assert card['code'] == 'P9' and 'Nothing was sent' in card['meaning'] and 'Settings page' in card['todo']
        assert not PLAIN.search(' '.join((card['headline'], card['meaning'], card['todo'])))


def test_money_spent_outside_the_app_counts_at_the_start(setup, monkeypatch):  # noqa: F811
    batch = Batch(setup, monkeypatch, ('a', 'b'), 1.0)
    job = batch.ask('a', 0.6)
    batch.cost('b', 0.5)  # a run in a terminal
    batch.tick()
    assert jobs.load(batch.J, job['id'])['status'] == 'failed'


@pytest.mark.parametrize('kind', ['ai-retry', 'spend'])
@pytest.mark.parametrize('what', ['credit', 'unread'])
def test_the_card_of_a_job_that_no_longer_fits(setup, kind, what):  # noqa: F811
    log = {
        'credit': 'this step could cost up to $1.00, more than the $0.50 of credit left beside the other jobs',
        'unread': "the approved amount of another job can't be read",
    }[what]
    assert log.replace('$1.00', '').split('more than')[0].split('could')[0] in open(SM.__file__).read()
    s = settings(setup)
    job = {'id': 'x', 'kind': kind, 'run': 'bk/l1', 'status': 'failed', 'exit': 127, 'env_set': {}}
    os.makedirs(jobs.folder(s['jobs']), exist_ok=True)
    open(jobs.log_path(s['jobs'], 'x'), 'w').write(f'could not start: {log}\n')
    card = F.explain(s, str(setup / 'runs' / 'bk' / 'l1'), job)
    assert card['code'] == {'credit': 'P10', 'unread': 'P11'}[what] + ('r' if kind == 'ai-retry' else '')
    assert ('Ask the AI again' in card['todo']) is (kind == 'ai-retry') and 'Nothing was sent' in card['meaning']
    assert not PLAIN.search(' '.join((card['headline'], card['meaning'], card['todo'])))
    if kind == 'spend':  # a hand edit's check has this one line, and no card
        assert F.stop_reason(f'could not start: {log}\n') == f'{card["meaning"]} {card["todo"]}'


@pytest.mark.parametrize(
    'log',
    [
        "more than the $0.50 left within the batch's limit of $1.00",
        'more than the $0.50 of credit left beside the other jobs',
        "the approved amount of another job can't be read",
    ],
    ids=['limit', 'credit', 'unread'],
)
def test_the_card_of_a_batch_that_no_longer_fits(two_ready, tmp_path, log):
    s = two_ready
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    jobs._end_not_started(s['jobs'], job, f'this step could cost up to $1.21, {log}')
    st = BT.state(s, 'bb')
    card = st['not_started']
    assert card['heading'] == F.NOT_STARTED and 'Nothing was sent' in card['meaning']
    assert F.AGAIN in card['todo'] and st['again']  # the button it names is there
    if 'limit' in log:  # new estimates alone would meet the same limit
        assert card['todo'].startswith('To continue, raise the limit per batch on the Settings page. Then select')
    assert not PLAIN.search(' '.join((card['heading'], card['meaning'], card['todo'])))


# ------------------------------------------------------------------ amounts that can't be read
def test_an_amount_that_cannot_be_read_holds_the_batch_until_its_job_ends(setup, monkeypatch):  # noqa: F811
    batch = Batch(setup, monkeypatch, ('a', 'b'), 1.0)
    job = batch.ask('a', 0.1)
    jobs.update(batch.J, job['id'], shown={'max_usd': 'much'})
    with pytest.raises(ValueError, match="can't be read"):
        batch.ask('b', 0.1)
    batch.end(job)
    batch.ask('b', 0.1)


def test_a_damaged_job_file_of_another_pdf_holds_the_batch_while_it_runs(setup):  # noqa: F811
    s = settings(setup)
    for name in 'ab':
        (setup / 'runs' / 'batches' / 'bb' / name).mkdir(parents=True)
    jid = '20260101-000000-000001-ai-retry'
    os.makedirs(jobs.folder(s['jobs']), exist_ok=True)
    data = {'id': jid, 'kind': 'ai-retry', 'run': 'batches/bb/a', 'status': 5}
    open(jobs.path(s['jobs'], jid), 'w').write(json.dumps(data))
    env = {'AUTO': '1'}
    more = {'fingerprint': 'f', 'shown': {'max_usd': 0.1}, 'env_set': env, 'paid': True}

    def ask():
        R = str(setup / 'runs' / 'batches' / 'bb' / 'b')
        return jobs.create(s['jobs'], 'ai-retry', 'batches/bb/b', ['true'], env, R=R, **more)

    process = alive(s, jid)
    try:
        with pytest.raises(ValueError) as x:
            ask()
        assert str(x.value) == SM.UNREAD
    finally:
        ended(process)
    ask()


# ------------------------------------------------------------------ a running job whose own details were damaged
MISSING = object()
ELSEWHERE = '/elsewhere'  # named so in the values and the tests' ids; placed() gives the folder that is used


def placed(top, values):
    """The values with a folder of the test's own for ELSEWHERE, alone in its parent: what "/" holds, and whether it can be read, depends on the
    computer."""
    folder = top / 'apart' / 'elsewhere'
    folder.mkdir(parents=True, exist_ok=True)
    return {field: str(folder) if value == ELSEWHERE else value for field, value in values.items()}


DAMAGE = {
    'env': [[], 5, {'AUTO': 1}, {}, None, MISSING],
    'env_set': [[], 5, {'AUTO': 1}, {}, None, MISSING],
    'argv': [42, [], [1], None, MISSING],
    'dir': [None, 5, '', ELSEWHERE, MISSING],
    'test': ['0', 1, [], None, MISSING],
    'paid': [None, 0, 1, 'yes', MISSING],
    'shown': [[], {}, {'max_usd': '?'}, {'max_usd': '?', 'ceiling_usd': 0.01}, {'ceiling_usd': 0.01}, None, MISSING],
    'run': [None, 5, '', 'zzz', 'batches/cc/a', 'batches/bb', MISSING],
    'kind': [None, 5, 'review', MISSING],
    'fingerprint': [None, 5, MISSING],
}


@pytest.fixture
def damaged(setup, monkeypatch):  # noqa: F811
    """(the batch, spoil({field: value}): its running job of $0.60 gets these values, and is given back with its ending)."""
    batch = Batch(setup, monkeypatch, ('a', 'b'), 1.0)
    monkeypatch.setattr(JH, 'commands', lambda: [('99', f'python webapp/jobrun.py jobs {jid}') for jid in batch.live])

    def spoil(values, **more):
        job = batch.ask('a', 0.6, **more)
        batch.tick()
        assert batch.live == {job['id']}
        path = jobs.path(batch.J, job['id'])
        data = json.loads(open(path).read())
        del data[SF.CHECKSUM]  # a file from before there were any; the others are in test_job_checksum.py
        for field, value in placed(setup, values).items():
            data.pop(field, None)
            if value is not MISSING:
                data[field] = value
        open(path, 'w').write(json.dumps(data))

        def end():
            batch.live.clear()
            open(path, 'w').write(json.dumps(data | {'status': 'failed', 'exit': 1, 'ended': '2026-01-01T00:00:00'}))

        return end

    return batch, spoil


def refused(call):
    try:
        call()
    except ValueError:
        return True
    return False


@pytest.mark.parametrize('field', DAMAGE)
def test_a_running_job_counts_whatever_is_damaged(damaged, field):
    batch, spoil = damaged
    for value in DAMAGE[field]:
        end = spoil({field: value})
        assert refused(lambda: batch.ask('b', 0.6)), (field, value)
        batch.tick()
        assert len(batch.live) == 1, (field, value)
        end()
        done = batch.ask('b', 0.6)  # it has ended, so it holds nothing
        os.remove(jobs.path(batch.J, done['id']))


def test_two_damaged_details_never_let_a_job_out(damaged):
    batch, spoil = damaged
    for one, two in itertools.combinations(DAMAGE, 2):
        for values in ((0, 0), (-1, -1), (1, 2)):
            bad = {one: DAMAGE[one][values[0]], two: DAMAGE[two][values[1]]}
            end = spoil(bad)
            assert refused(lambda: batch.ask('b', 0.6)), bad
            end()
    end = spoil({field: values[0] for field, values in DAMAGE.items()})
    assert refused(lambda: batch.ask('b', 0.6))
    end()
    batch.ask('b', 0.6)


@pytest.mark.parametrize('field', ['env', 'argv', 'dir', 'paid', 'shown', 'run', 'kind'])
def test_a_free_job_that_says_so_holds_nothing_when_damaged(damaged, field):
    batch, spoil = damaged
    asked = SM.asked('ai-retry', 'batches/bb/b', str(batch.B / 'b'), 0.6)
    for value in DAMAGE[field]:
        end = spoil({field: value}, test=True)
        limits = costs.limits_of(batch.s)
        assert jobs.beside_others(batch.J, asked, jobs.all_jobs(batch.J), limits, SM.figure(0.6)) is None, value
        end()


@pytest.mark.parametrize(
    'values, known',
    [
        ({'env': []}, True),
        ({'argv': 42, 'paid': None}, True),
        ({'dir': None}, True),
        ({'run': None}, True),  # its folder says it
        ({'run': 'batches/cc/a'}, False),  # its folder says another one
        ({'dir': ELSEWHERE}, False),
        ({'run': 'zzz', 'dir': None}, False),
        ({'run': None, 'dir': None}, False),
        ({'run': 'batches/bb', 'dir': None}, False),  # only the batch's own job has such a run
    ],
    ids=str,
)
def test_only_a_job_whose_batch_is_not_known_holds_every_paid_start(damaged, setup, values, known):  # noqa: F811
    batch, spoil = damaged
    end = spoil(values)
    assert refused(lambda: batch.ask('b', 0.6))
    assert refused(lambda: single(batch.s, setup, 'x/r', 0.1, None)) is not known
    end()
    single(batch.s, setup, 'y/r', 0.1, None)


@pytest.mark.parametrize('field', ['env', 'argv', 'dir', 'test', 'paid'])
def test_a_damaged_job_counts_for_the_credit_too(damaged, setup, field):  # noqa: F811
    batch, spoil = damaged
    for value in DAMAGE[field]:
        end = spoil({field: value})
        assert refused(lambda: single(batch.s, setup, 'x/r', 0.5, SM.figure(1.0))), value
        end()


UNSURE = [{'dir': None}, {'dir': ELSEWHERE}, {'shown': {'max_usd': '?'}}, {'paid': None, 'shown': None}]


@pytest.mark.parametrize('values', UNSURE, ids=str)
def test_a_waiting_job_that_cannot_be_checked_is_never_started(damaged, setup, values):  # noqa: F811
    batch, _ = damaged
    job = batch.ask('a', 0.6)
    jobs.update(batch.J, job['id'], **placed(setup, values))
    batch.tick()
    job = jobs.load(batch.J, job['id'])
    assert batch.live == set() and job['status'] == 'failed'
    if 'paid' not in values:  # the card gives this reason only for a job whose file says that it is paid
        assert F.explain(batch.s, str(batch.B / 'a'), job)['code'] == 'P11r'


def test_costs_that_cannot_be_read_beside_the_folder_of_a_waiting_job_stop_it_first(damaged, setup):  # noqa: F811
    """The costs are looked at before the batch is. A damaged file can't be read by anyone, where a locked folder opens for root."""
    batch, _ = damaged
    job = batch.ask('a', 0.6)
    values = placed(setup, {'dir': ELSEWHERE})
    neighbour = setup / 'apart' / 'neighbour'
    neighbour.mkdir()
    (neighbour / 'run.json').write_text('{')
    jobs.update(batch.J, job['id'], **values)
    batch.tick()
    job = jobs.load(batch.J, job['id'])
    assert batch.live == set() and job['status'] == 'failed'
    assert F.explain(batch.s, str(batch.B / 'a'), job)['code'] == 'P5r'


# ------------------------------------------------------------------ the credit, which every run shares
def single(s, t, run, most, credit, **more):
    R = t / 'runs' / run
    R.mkdir(parents=True, exist_ok=True)
    env = {'AUTO': '1'}
    money = {'limits': costs.limits_of(s), 'credit': credit}
    extra = {'fingerprint': 'f', 'shown': {'ceiling_usd': most}, 'money': money, **more}
    return jobs.create(s['jobs'], 'spend', run, ['true'], env, env_set=env, R=str(R), paid=True, **extra)


def started(s, job, t):
    jobs.update(s['jobs'], job['id'], status='running', started=t, spent_at_start={'paid_usd': 0, 'counted_usd': 0})


def test_runs_that_wait_share_the_credit(setup):  # noqa: F811
    s, credit = settings(setup), SM.figure(5.0)
    first = single(s, setup, 'a/r', 3.0, credit)
    with pytest.raises(ValueError) as x:
        single(s, setup, 'b/r', 3.0, credit)
    assert str(x.value) == (
        'This run could cost up to $3.00, more than the $2.00 of credit left. Another $3.00 is held for another run or batch whose AI requests are '
        'waiting or running. To continue, wait until it has finished, then reload the page.'
    )
    single(s, setup, 'b/r', 2.0, credit)
    jobs.update(s['jobs'], first['id'], status='failed', ended=jobs.now())  # it never started: it cost nothing
    single(s, setup, 'c/r', 3.0, credit)


def test_a_charge_that_the_figure_has_already_counts_once(setup, monkeypatch):  # noqa: F811
    s = settings(setup)
    first = single(s, setup, 'a/r', 3.0, SM.figure(10.0))
    started(s, first, '2026-01-01T00:00:00')
    (setup / 'runs' / 'a' / 'r' / 'run.json').write_text(json.dumps({'usage': {'cost_usd': 2.5}}))
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (7.5, None))  # 2.5 of it is off already, so 0.5 is still held
    SP.check_credit(s)
    credit = SM.last_credit(s['jobs'])
    assert credit['sent'] == {first['id']: 2.5}
    with pytest.raises(ValueError, match=r'\$7.00 of credit left. Another \$0.50 is held'):
        single(s, setup, 'b/r', 7.01, credit)
    single(s, setup, 'b/r', 7.0, credit)


def test_a_figure_from_before_another_runs_charges_is_read_again(setup, monkeypatch):  # noqa: F811
    """The estimate read 50 dollars; since then another run was charged."""
    s, R, est = spend_setup(setup)
    other = single(s, setup, 'a/r', 3.0, None)
    ends = jobs.datetime.datetime.now() + jobs.datetime.timedelta(seconds=2)
    jobs.update(s['jobs'], other['id'], status='done', started='2026-01-01T00:00:00', ended=ends.isoformat())
    asked = []

    def start(left):
        monkeypatch.setattr(CR, 'check', lambda timeout=30: asked.append(1) or (left, None))
        return NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']})

    with pytest.raises(ValueError, match=r'could cost up to \$0.62, more than the \$0.10 of credit left\.$'):
        start(0.1)
    assert asked == [1]
    assert start(20.0)['kind'] == 'spend'


@pytest.mark.parametrize('ends', ['before the read', 'during the read', 'after the read'])
def test_a_job_that_ends_in_the_second_of_the_credit_read(setup, monkeypatch, ends):  # noqa: F811
    """The clock of the job files knows only whole seconds."""
    s = settings(setup)
    first = single(s, setup, 'a/r', 3.0, None)
    started(s, first, '2026-01-01T00:00:00')
    now = '2026-06-01T12:00:00'
    monkeypatch.setattr(SP.time, 'time', lambda: jobs.datetime.datetime.fromisoformat(now).timestamp() + 0.4)

    def end():
        jobs.update(s['jobs'], first['id'], status='failed', exit=1, ended=now)

    def check(timeout=30):
        if ends == 'during the read':
            end()
        return 1.0, None

    monkeypatch.setattr(CR, 'check', check)
    if ends == 'before the read':
        end()
    SP.check_credit(s)
    if ends == 'after the read':
        end()
    credit, al = SM.last_credit(s['jobs']), jobs.all_jobs(s['jobs'])
    assert SM.stale(al, credit) is (ends != 'before the read')
    if ends == 'before the read':
        single(s, setup, 'b/r', 0.62, credit)
    else:  # it may have been charged since
        with pytest.raises(ValueError, match='^Another job finished while the app was checking the credit'):
            single(s, setup, 'b/r', 0.62, credit)


def test_a_job_marked_as_interrupted_while_it_runs_counts_after_the_read(setup, monkeypatch):  # noqa: F811
    s, now = settings(setup), '2026-06-01T12:00:00'
    first = single(s, setup, 'a/r', 3.0, None)
    monkeypatch.setattr(SP.time, 'time', lambda: jobs.datetime.datetime.fromisoformat(now).timestamp())
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: True)
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (1.0, None))
    jobs.update(s['jobs'], first['id'], status='interrupted', started=now, ended=now, pgid=99)
    SP.check_credit(s)
    jobs.update(s['jobs'], first['id'], status='failed', exit=1, ended=now)
    with pytest.raises(ValueError, match='^Another job finished while the app was checking the credit'):
        single(s, setup, 'b/r', 0.62, SM.last_credit(s['jobs']))


def test_a_credit_that_cannot_be_read_again_never_stops_a_click(setup, monkeypatch):  # noqa: F811
    s, R, est = spend_setup(setup)
    other = single(s, setup, 'a/r', 3.0, None)
    started(s, other, '2026-01-01T00:00:00')
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (None, 'unreachable'))
    assert NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']})


def test_the_credit_is_looked_at_again_when_a_job_starts(setup, monkeypatch):  # noqa: F811
    s, begun = settings(setup, max_jobs=3), []
    monkeypatch.setattr(jobs, '_start', lambda J, j: begun.append(j['run']))
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: True)
    first = single(s, setup, 'a/r', 3.0, None)
    started(s, first, '2026-01-01T00:00:00')
    second = single(s, setup, 'b/r', 3.0, None)
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (5.0, None))  # some of it was spent elsewhere
    SP.check_credit(s)
    jobs.tick(s['jobs'], s)
    assert begun == [] and jobs.load(s['jobs'], second['id'])['status'] == 'failed'
    assert F.explain(s, second['dir'], jobs.load(s['jobs'], second['id']))['code'] == 'P10'


# ------------------------------------------------------------------ every button that sends
@pytest.fixture
def two_ready(setup, monkeypatch):  # noqa: F811
    """Settings with a batch of two PDFs that can be started."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    monkeypatch.setattr(SP, 'current_model_and_prompt', lambda: (MODEL, PROMPT))
    refill(setup)
    s = settings(setup)
    ready_batch(setup, s)
    return s


def a_spend(t, monkeypatch):
    s, R, est = spend_setup(t)
    return s, lambda: NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']}), R


def a_check(ask):
    def make(t, monkeypatch):
        s, R = settings(t), HE.waiting_copy(t)
        return s, lambda: click(s, R, ask), R

    return make


def a_language(t, monkeypatch):
    s, R, pdf = OCR.waiting_first(t, monkeypatch)
    OCR.estimate_file(R, pdf_sha=OCR.sha(pdf), choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'))
    fingerprint = costs.estimate(str(R), 'ocr_lang')['fingerprint']
    return s, lambda: LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fingerprint}), R


def a_retry(part):
    def make(t, monkeypatch):
        s, (R, _) = settings(t), held_run(t, part=part)
        return (
            s,
            lambda: RN.start_ai_retry(s, 'book/rv', str(R), {'fingerprint': SP.retry_fingerprint(str(R), part)}),
            R,
        )

    return make


def a_batch(t, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    monkeypatch.setattr(SP, 'current_model_and_prompt', lambda: (MODEL, PROMPT))
    refill(t)
    s = settings(t)
    ready_batch(t, s)
    return s, lambda: BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']}), None


BUTTONS = {
    'start remediation': a_spend,
    'check of a hand edit': a_check(False),
    'requests for a hand edit': a_check(True),
    'suggest language': a_language,
    'ask again: language': a_retry('language'),
    'ask again: pages': a_retry('pages'),
    'batch': a_batch,
}


@pytest.mark.parametrize('running', [False, True], ids=['none runs', 'one runs'])
@pytest.mark.parametrize('ended', [False, True], ids=['none ended', 'one ended'])
@pytest.mark.parametrize('button', BUTTONS)
def test_every_button_when_the_credit_cannot_be_read(setup, monkeypatch, button, ended, running):  # noqa: F811
    """A job that ended since the last figure may have been charged, so nothing is started. One that runs counts at its maximum."""
    s, go, _ = BUTTONS[button](setup, monkeypatch)
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: j['status'] == 'running')
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (50.0, None))
    SP.check_credit(s)  # the last figure
    later = (jobs.datetime.datetime.now() + jobs.datetime.timedelta(seconds=2)).isoformat()
    if ended:
        other = single(s, setup, 'other/r', 3.0, None)
        jobs.update(s['jobs'], other['id'], status='done', started=jobs.now(), ended=later)
    if running:
        started(s, single(s, setup, 'third/r', 3.0, None), jobs.now())
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (None, 'unreachable'))
    before = len(jobs.all_jobs(s['jobs']))
    if not ended:
        assert SM.draws(go())
        return
    for _ in range(2):  # the failed read is saved, and never makes room for the next click
        with pytest.raises(ValueError) as x:
            go()
        assert str(x.value) == (
            "Nothing was started. OpenRouter couldn't be reached. Check this computer's connection, then select the button again."
        )
    assert len(jobs.all_jobs(s['jobs'])) == before
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (47.0, None))
    assert SM.draws(go())


@pytest.mark.parametrize('why', [*SP.CREDIT_WHY, 'something new'])
def test_the_words_for_a_credit_that_cannot_be_read_name_no_missing_button(why):
    words = SP.credit_unread(why)
    assert words.startswith('Nothing was started. ') and words.count('elect the button again') == 1
    assert 'Check credit again' not in words and 'when the estimate was made' not in words


def test_a_batch_that_sends_nothing_needs_no_credit(setup, monkeypatch):  # noqa: F811
    s = settings(setup)
    other = single(s, setup, 'a/r', 3.0, None)
    later = (jobs.datetime.datetime.now() + jobs.datetime.timedelta(seconds=2)).isoformat()
    jobs.update(s['jobs'], other['id'], status='done', started=jobs.now(), ended=later)
    monkeypatch.setattr(CR, 'check', lambda timeout=30: pytest.fail('the credit was read'))
    job = SM.asked('batch', 'batches/bb', str(setup / 'runs' / 'batches' / 'bb'), 0.0)
    assert SP.beside_others(s, job, {'argv': [], 'env_set': {}, 'extra': {'test': False}}, 1.0, 0.0)


@pytest.mark.parametrize('button', BUTTONS)
def test_every_button_leaves_the_credit_that_another_run_may_still_need(setup, monkeypatch, button):  # noqa: F811
    s, go, _ = BUTTONS[button](setup, monkeypatch)
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (50.0, None))
    other = single(s, setup, 'other/r', 49.99, None)
    with pytest.raises(ValueError) as x:
        go()
    assert re.search(
        r'could cost up to \$[\d.]+, more than the \$0\.01 of credit left\. Another \$49\.99 is held for another run or batch',
        str(x.value),
    )
    assert str(x.value).endswith('To continue, wait until it has finished, then reload the page.')
    jobs.update(s['jobs'], other['id'], status='failed', ended=jobs.now())
    job = go()
    assert SM.draws(job) and SM.approved(job) > 0 and 'money' not in job


def test_the_pages_say_it_before_the_click(setup, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(SP, 'credit_read', lambda s: 50.0)
    s, _, _ = a_spend(setup, monkeypatch)
    other = single(s, setup, 'other/r', 49.99, None)
    shown = RN.pending_state(s, 'bk/l1', str(setup / 'runs' / 'bk' / 'l1'))['spend']
    assert (shown['ok'], shown['code']) == (False, 'held') and 'Another $49.99 is held' in shown['why']
    W, _ = held_run(setup)
    card = RN.held_view(s, 'book/rv', str(W))
    assert card['retry'] is None and 'Another $49.99 is held' in card['why'] and card['estimate']
    jobs.update(s['jobs'], other['id'], status='done', ended=jobs.now())
    assert RN.pending_state(s, 'bk/l1', str(setup / 'runs' / 'bk' / 'l1'))['spend']['ok']
    assert RN.held_view(s, 'book/rv', str(W))['retry']


def test_the_batch_page_says_it_before_the_click(two_ready, setup, tmp_path):  # noqa: F811
    s = two_ready
    assert BT.state(s, 'bb')['spend']['ok']
    left = BT.state(s, 'bb')['totals']['credit_usd']
    single(s, setup, 'other/r', left - 0.5, None)
    st = BT.state(s, 'bb')
    assert st['spend']['code'] == 'held' and 'more than the $0.50 of credit left' in st['spend']['why']
    html = body(tmp_path, st)
    assert 'wait until it has finished' in html and 'says more' not in html and 'bt-spend' not in html


def test_a_pdf_of_a_batch_says_it_before_the_click(setup, monkeypatch):  # noqa: F811
    monkeypatch.setattr(SP, 'credit_read', lambda s: 50.0)
    batch = Batch(setup, monkeypatch, ('a',), 1.0)
    W, _ = held_run(setup, name='bb', label='b', base=batch.B)
    assert RN.held_view(batch.s, 'batches/bb/b', str(W))['retry']
    job = batch.ask('a', 0.5)
    card = RN.held_view(batch.s, 'batches/bb/b', str(W))
    assert card['retry'] is None and card['why'] == (
        "Asking the AI again could cost up to $0.83, more than the $0.50 left within this batch's limit of $1.00. Up to $0.50 of the limit is held "
        'for another PDF in this batch whose AI request is waiting or running. To continue, wait until it has finished, then reload the page.'
    )
    batch.end(job)
    assert RN.held_view(batch.s, 'batches/bb/b', str(W))['retry']


def test_every_paid_job_is_made_with_the_limits_of_its_click():
    """A new button that sends has to go through spend.beside_others(): jobs.create() would otherwise check the default limits."""
    tree = ast.parse(open(SP.__file__, encoding='utf-8').read())
    approvals = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name.startswith('authorize')]
    assert len(approvals) == 5
    for f in approvals:
        ends = [x for x in ast.walk(f) if isinstance(x, ast.Return)]
        assert ends and all(ast.unparse(x.value).startswith(('beside_others(', 'authorize_')) for x in ends), f.name
    seen = []
    for name in sorted(os.listdir(os.path.dirname(SP.__file__))):
        if name.endswith('.py') and name not in ('jobs.py', 'sharedmoney.py'):
            tree = ast.parse(open(os.path.join(os.path.dirname(SP.__file__), name), encoding='utf-8').read())
            for call in (x for x in ast.walk(tree) if isinstance(x, ast.Call)):
                if 'paid=True' in [ast.unparse(k) for k in call.keywords]:
                    seen.append(name)
                    given = [ast.unparse(k.value) for k in call.keywords if k.arg is None]  # **extra
                    assert any('extra' in x for x in given), (name, ast.unparse(call)[:200])
    assert set(seen) == {'batches.py', 'lang.py', 'newrun.py', 'runs.py'}
