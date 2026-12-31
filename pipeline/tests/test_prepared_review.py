"""A run whose job was stopped after the AI's answers and before its review page was prepared: "Open the review page" prepares it first, free
(webapp/firstreview.py, review/prepared.py). The scripts and the review page's server run for real, against tests/fakeor. No network, no key, no cost.

    python -m pytest tests/test_prepared_review.py -q
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import aistatus, costs  # noqa: E402
from review import core, prepared  # noqa: E402
from test_ai_retry import book, fake_env  # noqa: E402
from test_before_sending import batch_env, calls_of  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_handedit import env as plain_env, parent_run, sh, swap_image  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (setup: a fixture)
from webapp import failures, firstreview, jobs, logs, runs  # noqa: E402

STOP = {'REVIEW': '1', 'AUTO': '1', 'PAGE_READS': 'off', 'LANG_TAGS': 'on'}


def killed(args, env, *folders):
    """The command, ended with everything it started as soon as one of the folders holds the AI's finished order."""
    process = subprocess.Popen(
        args, cwd=HERE, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
    )
    until = time.time() + 240
    while time.time() < until and process.poll() is None:
        if any((folder / prepared.ORDER).exists() for folder in folders):
            break
        time.sleep(0.005)
    os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def ended_job(s, kind, run, R):
    """The job that asked the AI, as the app has it after the computer was started again."""
    env = {'LANG_TAGS': 'on', 'AUTO': '1'}
    more = {'fingerprint': 'f', 'shown': {'max_usd': 1.0}}
    job = jobs.create(s['jobs'], kind, run, ['true'], env, env_set=env, R=str(R), paid=True, **more)
    jobs.update(s['jobs'], job['id'], status='interrupted', started=jobs.now(), ended=jobs.now())


def single(t, s):
    (t / 'samples').mkdir(exist_ok=True)
    src = book(t / 'samples', n=16)
    R = t / 'runs' / 'book' / 'r1'
    killed(['bash', 'run_api.sh', src, 'book', 'r1'], {**fake_env(t), **STOP, 'RUN_DIR': str(R)}, R)
    ended_job(s, 'spend', 'book/r1', R)
    return 'book/r1', R


def in_a_batch(t, s):
    src = book(t / 'samples', n=16)
    (t / 'books.txt').write_text(f'one {src}\n')
    B = t / 'runs' / 'batches' / 'bx'
    env = batch_env(t, LANG_TAGS='on')
    killed(['bash', 'batch_api.sh', 'bx', str(t / 'books.txt')], env, B / 'one')
    ended_job(s, 'batch', 'batches/bx', B)
    return 'batches/bx/one', B / 'one'


def child(job, t):
    """The job's command as the app would run it, with nothing it could send to."""
    fake = {key: value for key, value in fake_env(t).items() if key not in ('RUN_DIR', 'INTAKE')}
    return {**fake, **job['env'], 'VERAPDF': 'off', 'COST_HISTORY': str(t / 'ledger.jsonl')}


def finished(job, t):
    """Opens the review as its job does and finishes it as the page does: (the job's log, the time the page opened after)."""
    log = t / 'review.log'
    with open(log, 'w', encoding='utf-8') as out:
        process = subprocess.Popen(job['argv'], cwd=HERE, env=child(job, t), stdout=out, stderr=subprocess.STDOUT)
    try:
        url = None
        for _ in range(1200):
            url = logs.review_url(log.read_text())
            if url or process.poll() is not None:
                break
            time.sleep(0.1)
        assert url, log.read_text()[-3000:]
        base = url.split('/?')[0].rstrip('/')
        body = {
            'reviewer': 'Kim',
            'decisions': {},
            'additions': [],
            'accept_unreviewed': True,
            'gaps_ack': {},
            'accept_held_back': True,
        }
        for _ in range(60):
            headers = {'Content-Type': 'application/json', 'Origin': base}
            request = urllib.request.Request(f'{base}/finish', data=json.dumps(body).encode(), headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=120) as answer:
                    said = json.loads(answer.read())
            except urllib.error.HTTPError as error:
                said = json.loads(error.read())
            if said.get('needs') == 'gaps':
                body['gaps_ack'] = {gap['id']: 'later' for gap in said['gaps']}
            elif said.get('finished') is False:
                time.sleep(0.5)
            else:
                break
        assert said.get('finished'), said
        assert process.wait(120) == 0, log.read_text()[-3000:]
    finally:
        if process.poll() is None:
            process.kill()
    return log.read_text()


def opened(s, run, R):
    return runs.start_first_review(s, run, str(R), 8123)


def is_over(s, job):
    jobs.update(s['jobs'], job['id'], status='done', exit=0, ended=jobs.now())


@pytest.mark.parametrize('stopped', [single, in_a_batch])
def test_it_opens_finishes_and_applies_with_no_request(setup, stopped):  # noqa: F811
    s = settings(setup)
    run, R = stopped(setup, s)
    assert (R / prepared.ORDER).exists() and not (R / prepared.ITEMS).exists() and not (R / 'review_stop.json').exists()
    asked, cost = calls_of(setup), costs.actual(str(R))['exact_usd']
    assert asked == ['workorder', 'language'] and cost > 0
    assert runs.waiting_state(s, run, str(R))['held'] is None
    job = opened(s, run, R)
    said = finished(job, setup)
    assert '✓ review: page images (no model)' in said, said
    is_over(s, job)
    apply = runs.start_first_apply(s, run, str(R))
    env = child(apply, setup)
    done = subprocess.run(apply['argv'], cwd=HERE, env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    record = json.loads((R / 'record.json').read_text())
    # the calls of the first job alone: fake_env() begins a new log for each of these commands, and none of them wrote one
    assert calls_of(setup) == [] and costs.actual(str(R))['exact_usd'] == cost
    assert record['run']['decision_settings']['language_mode'] == 'on', 'what "Apply" goes on with'
    assert not (R / prepared.ITEMS).exists()


@pytest.fixture(scope='module')
def once(tmp_path_factory):
    """One such run, for the tests that change it afterwards."""
    t = tmp_path_factory.mktemp('once')
    src = book(t, n=16)
    R = t / 'runs' / 'book' / 'r1'
    killed(['bash', 'run_api.sh', src, 'book', 'r1'], {**fake_env(t), **STOP, 'RUN_DIR': str(R)}, R)
    assert (R / prepared.ORDER).exists() and not (R / prepared.ITEMS).exists()
    return src, R


@pytest.fixture
def stopped(setup, once):  # noqa: F811
    """(the app's settings, the run's name, its folder)."""
    src, was = once
    shutil.copy2(src, setup / 'samples' / 'book.pdf')
    R = setup / 'runs' / 'book' / 'r1'
    shutil.copytree(was, R)
    s = settings(setup)
    ended_job(s, 'spend', 'book/r1', R)
    return s, 'book/r1', R


def test_two_clicks_at_once_start_one_job(stopped):
    s, run, R = stopped
    gate, got = threading.Barrier(4), []

    def click():
        gate.wait()
        got.append(opened(s, run, R)['id'])

    threads = [threading.Thread(target=click) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    reviews = [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'review']
    assert len(got) == 4 and len(set(got)) == 1 and len(reviews) == 1
    assert reviews[0]['env']['LANG_TAGS'] == 'on' and 'AUTO' not in reviews[0]['env'] and not reviews[0]['paid']
    jobs.update(s['jobs'], got[0], status='running', started=jobs.now())
    (R / prepared.ITEMS).write_text('{}')  # prepared, and its page isn't served yet
    assert opened(s, run, R)['id'] == got[0]


def test_nothing_starts_while_a_job_may_still_work_on_it(stopped, monkeypatch):
    s, run, R = stopped
    al = jobs.all_jobs(s['jobs'])
    batch = {**al[0], 'kind': 'batch', 'run': 'batches/bx', 'dir': str(R.parents[1] / 'batches' / 'bx')}
    inside = R.parents[1] / 'batches' / 'bx' / 'one'
    shutil.copytree(R, inside)
    for where, folder, job in (
        (run, R, {**al[0], 'status': 'running', 'ended': None}),
        (run, R, {**al[0], 'status': 'interrupted', 'exit': None, 'pgid': 99}),  # marked by mistake: it is alive
        (run, R, {**al[0], 'kind': 'bring_back', 'run': 'book/parent', 'child': run, 'status': 'running'}),
        ('batches/bx/one', inside, {**batch, 'status': 'running', 'ended': None}),
    ):
        jobs.save(s['jobs'], job)
        monkeypatch.setattr(jobs, 'group_alive', lambda J, j: True)
        with pytest.raises(ValueError) as said:
            opened(s, where, folder)
        assert str(said.value) == firstreview.WAIT and 'To continue, wait until it has finished' in firstreview.WAIT
        assert len(jobs.all_jobs(s['jobs'])) == 1
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: False)
    jobs.save(s['jobs'], al[0])
    put(s['jobs'], 'jobs/20261230-090000-000000-spend.json', json.dumps({'run': run, 'status': 'running', 'pgid': '?'}))
    monkeypatch.setattr(
        jobs.JH, 'commands', lambda: None
    )  # a job file that can't be used, and whether it runs isn't known
    with pytest.raises(ValueError):
        opened(s, run, R)
    os.remove(os.path.join(s['jobs'], 'jobs', '20261230-090000-000000-spend.json'))
    moved = R.with_name('gone')
    R.rename(moved)
    with pytest.raises(ValueError):
        opened(s, run, R)
    assert not R.exists()
    moved.rename(R)
    assert opened(s, run, R)['status'] == 'queued'


def cut(path):
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])


@pytest.mark.parametrize('name', [prepared.ORDER, prepared.ITEMS, 'both', '_audit/dryrun.json', 'nothing'])
def test_a_file_that_was_left_half_written_is_made_again(stopped, name):
    s, run, R = stopped
    final = json.loads((R / prepared.FINAL).read_text())
    if name != prepared.ORDER:
        prepared.make(str(R), str(R.parents[2] / 'samples' / 'book.pdf'))
        whole = (R / prepared.ITEMS).read_bytes()
        assert prepared.ready(str(R))
        os.remove(R / prepared.ITEMS)
        if name in (prepared.ITEMS, 'both'):
            (R / prepared.ITEMS).write_bytes(whole[: len(whole) // 2])
    for path in {prepared.ORDER: [prepared.ORDER], 'both': [prepared.ORDER]}.get(name, [name] if '/' in name else []):
        cut(R / path)
    assert not prepared.ready(str(R))
    job = opened(s, run, R)
    assert job['argv'][-1] == f'--original={R.parents[2] / "samples" / "book.pdf"}'
    prepared.make(str(R), job['argv'][-1].split('=', 1)[1])
    assert prepared.ready(str(R)) and json.loads((R / prepared.ORDER).read_text()) == final
    data = json.loads((R / prepared.ITEMS).read_text())
    assert data['items'] and data['session']['key'].endswith(':001')


def test_answers_that_came_after_the_first_stop_are_in_the_review(stopped):
    """ "Ask the AI again" was stopped before its own stop: the order and the page of the first one are there, without the new answers."""
    s, run, R = stopped
    original = str(R.parents[2] / 'samples' / 'book.pdf')
    prepared.make(str(R), original)
    order = json.loads((R / prepared.FINAL).read_text())
    asked = order.pop('language_parts')
    (R / prepared.ORDER).write_text(json.dumps(order))
    (R / prepared.ITEMS).write_text(json.dumps({'items': []}))
    time.sleep(0.02)
    os.utime(R / 'language_run.json')
    assert not prepared.ready(str(R))
    prepared.make(str(R), original)
    assert json.loads((R / prepared.ORDER).read_text())['language_parts'] == asked
    assert any(item['kind'] == core.LANG_KIND for item in json.loads((R / prepared.ITEMS).read_text())['items'])
    assert not aistatus.status(str(R))['held']


@pytest.mark.parametrize('why', ['another PDF', 'a fault', 'a full disk'])
def test_a_page_that_cannot_be_prepared_says_why_and_what_works(stopped, monkeypatch, capsys, why):
    s, run, R = stopped
    original = R.parents[2] / 'samples' / 'book.pdf'
    was = original.read_bytes()
    with monkeypatch.context() as m:
        if why == 'another PDF':
            original.write_bytes(b'%PDF-1.4 another')
        elif why == 'a fault':
            m.setattr(core, 'build_items', lambda *a, **k: {}['x'])
        else:

            def full(path, data):
                raise OSError(28, 'No space left on device')

            m.setattr(core, 'save', full)
        with pytest.raises(SystemExit) as end:
            prepared.make(str(R), str(original))
    said = str(end.value)
    words = {'another PDF': "isn't the one that the decisions were made for", 'a full disk': 'because the disk is full'}
    assert said.startswith('refused: The review page c') and words.get(why, "couldn't be prepared.") in said
    assert '\n' not in said and 'To continue, ' in said and not re.search(r'Error|\.json|refused: .*refused', said)
    job = opened(s, run, R) if why != 'another PDF' else None
    if job:
        with open(jobs.log_path(s['jobs'], job['id']), 'w') as log:
            log.write(f'▶ review: page images (no model)\nnote: x\n{said}\n')
        jobs.update(s['jobs'], job['id'], status='failed', exit=1, started=jobs.now(), ended=jobs.now())
        assert runs.job_view(s, jobs.load(s['jobs'], job['id']))['reason'] == said.removeprefix('refused: ')
    original.write_bytes(was)
    prepared.make(str(R), str(original))  # the step that the words name
    assert prepared.ready(str(R)) and opened(s, run, R)['status'] == 'queued'


def test_the_page_says_that_it_is_prepared_and_what_to_do_when_it_stopped(stopped):
    s, run, R = stopped
    job = opened(s, run, R)
    with open(jobs.log_path(s['jobs'], job['id']), 'w') as log:
        log.write('▶ review: page images (no model)\n')
    jobs.update(s['jobs'], job['id'], status='running', started=jobs.now())
    assert runs.job_view(s, jobs.load(s['jobs'], job['id']))['step']['words'] == 'preparing the review page'
    for status in ('failed', 'interrupted'):  # its process was ended: it said nothing itself
        jobs.update(s['jobs'], job['id'], status=status, exit=-9 if status == 'failed' else None, ended=jobs.now())
        said = runs.job_view(s, jobs.load(s['jobs'], job['id']))['reason']
        assert 'stopped' in said and 'To continue, select "Open the review page" again.' in said, said
    assert (
        failures.stop_reason('▶ review: page images (no model)', 'spend')
        == 'It stopped while preparing the review page.'
    )


def test_an_original_in_the_trash_is_named_with_the_way_back(stopped, monkeypatch):
    s, run, R = stopped
    (R.parents[2] / 'samples' / 'book.pdf').unlink()
    with pytest.raises(ValueError, match="wasn't found in the folder of original PDFs"):
        opened(s, run, R)
    monkeypatch.setattr(runs, 'moved_words', lambda s, sha: runs.MOVED)
    with pytest.raises(ValueError, match='Preparing the review page requires it: to continue, recover it from Trash'):
        opened(s, run, R)


def test_a_pdf_edited_by_hand_goes_on_too(tmp_path):
    """No AI request made its order, and its original is only in its own folder."""
    _src, parent = parent_run(tmp_path)
    copy, edited = str(tmp_path / 'copy.pdf'), tmp_path / 'edited.pdf'
    assert sh([sys.executable, 'handedit.py', 'export', parent, '--to', copy, '--by', 'Pat']).returncode == 0
    swap_image(copy, edited)
    R = tmp_path / 'runs' / 'book' / 'he1'
    args = [
        sys.executable,
        'handedit.py',
        'import',
        parent,
        str(edited),
        '--by',
        'Pat',
        '--note',
        'n',
        '--label',
        'he1',
    ]
    killed(args, plain_env(), R)
    assert (R / prepared.ORDER).exists() and not (R / prepared.ITEMS).exists()
    for name in ('samples', 'uploads'):
        (tmp_path / name).mkdir()
    cfg = {name: str(tmp_path / name) for name in ('runs', 'samples', 'uploads')} | {
        'jobs': str(tmp_path / 'runs' / '.app')
    }
    (tmp_path / 'app.json').write_text(json.dumps(cfg))
    s = settings(tmp_path)
    job = opened(s, 'book/he1', R)
    assert job['argv'][-1] == f'--original={R / "_handedit" / "edited.pdf"}'
    finished(job, tmp_path)
    is_over(s, job)
    apply = runs.start_first_apply(s, 'book/he1', str(R))
    done = subprocess.run(
        apply['argv'], cwd=HERE, env=child(apply, tmp_path), capture_output=True, text=True, timeout=600
    )
    assert done.returncode == 0 and (R / 'record.json').exists(), done.stdout[-3000:] + done.stderr[-2000:]
