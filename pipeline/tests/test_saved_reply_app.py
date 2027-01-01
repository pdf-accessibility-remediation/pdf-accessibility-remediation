"""test_saved_reply_app.py: "Finish from the saved reply" on a run's page and on a batch's (webapp/savedrun.py), for a PDF whose cost record is damaged.
It is offered only where it works, its job can send nothing, and everything that sends stays refused before and after it.

    python -m pytest tests/test_saved_reply_app.py -q
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs, damage, savedreply  # noqa: E402
from test_ai_retry import fake_env  # noqa: E402
from test_batches import body  # noqa: E402
from test_damage_messages import alone, credit, drawn  # noqa: E402
from test_damaged_details import kept_job, put  # noqa: E402
from test_saved_reply_only import paid_run  # noqa: E402,F401  (a fixture)
from test_unreadable_costs import nothing_is_sent, two_pdfs  # noqa: E402,F401  (a fixture)
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runmeta as RM  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import savedrun as SV  # noqa: E402

ORDER = '{"document": {"lang": "en"}}'


def answered(R, finish='stop', text=ORDER):
    """The folder of a PDF whose AI request was paid for and answered, before its review."""
    choice = {'message': {'content': text}, 'finish_reason': finish}
    source = {'sha256': RM.original(R)['sha256'] or BK.sha_file(RN.own_pdf(R))}  # the PDF that the answer is for
    run = {'model': 'anthropic/x', 'estimate': {}, 'usage': {'cost_usd': 1.14}, 'source': source}
    put(R, 'run.json', json.dumps(run))
    put(R, 'response.json', json.dumps({'model': 'anthropic/x', 'choices': [choice]}))


def sends_nothing(job):
    assert job['kind'] == 'rerun' and job['paid'] is False and job['then'] is None
    for env in (job['env'], job['env_set']):
        assert env[savedreply.NAME] == '1' and env['REVIEW'] == '1'
        assert not {'AUTO', 'ESTIMATE', 'ASK_LANG', 'AI_RETRY', 'DECIDE'} & set(env)
    assert job['env']['PAGE_READS'] == job['env']['LANG_TAGS'] == 'off'
    assert 'OPENROUTER_API_KEY' not in job['env']


def files(R):
    return {
        os.path.relpath(os.path.join(at, name), R): open(os.path.join(at, name), 'rb').read()
        for at, _, names in os.walk(R)
        for name in names
    }


# ------------------------------------------------------------------ one PDF
def test_one_pdf_is_offered_the_free_step_and_nothing_else(setup, tmp_path, monkeypatch):  # noqa: F811
    credit(monkeypatch, 50.0)
    s = settings(setup)
    R = alone(setup, s)
    answered(R)
    put(R, 'attempts.json', '{')
    st = RN.pending_state(s, 'Alone/one', R)
    card = st['costs_refused']
    assert card['finish'] is True and damage.FREE in card['todo'] and card['todo'].startswith('To finish this PDF from')
    assert 'At least $1.14 was spent on this PDF' in card['meaning']
    (html,) = drawn(tmp_path, 'pendingBlock', [st])
    assert re.findall('data-act="(.*?)"', html) == ['retry'] and f'>{damage.FINISH}</button>' in html
    with pytest.raises(ValueError, match='is damaged: '):
        NR.again_estimate(s, 'Alone/one', R)
    before = files(R)
    job = SV.retry(s, 'Alone/one', R)
    sends_nothing(job)
    assert job['what'] == damage.FINISH and files(R) == before  # the script keeps the damaged file, not the app
    with pytest.raises(ValueError, match='already waiting'):
        SV.retry(s, 'Alone/one', R)
    assert [j['kind'] for j in jobs.all_jobs(s['jobs']) if j['status'] == 'queued'] == ['rerun']


NOT_ENOUGH = {
    'no reply': lambda R: os.remove(os.path.join(R, 'response.json')),
    'an empty reply': lambda R: put(R, 'response.json', ''),
    'a reply that was cut off': lambda R: answered(R, finish='length'),
    'half a reply': lambda R: put(R, 'response.json', '{"choices": [{"mess'),
    'no answer in it': lambda R: answered(R, text=' '),
    'details that say nothing of a payment': lambda R: put(R, 'run.json', '{"estimate": {}}'),
    'its review waits': lambda R: put(R, 'workorder.ai.json', '{}'),
}


@pytest.mark.parametrize('what', NOT_ENOUGH)
def test_a_reply_that_is_not_enough_is_not_offered_and_starts_nothing(setup, what, monkeypatch):  # noqa: F811
    """Also when the reply changed after the page was shown."""
    credit(monkeypatch, 50.0)
    s = settings(setup)
    R = alone(setup, s)
    answered(R)
    put(R, 'attempts.json', '{')
    assert SV.offered(s, 'Alone/one', R)
    NOT_ENOUGH[what](R)
    made, before = len(jobs.all_jobs(s['jobs'])), files(R)
    assert not SV.offered(s, 'Alone/one', R) and 'saved reply' not in damage.pdf_costs(R).steps
    with pytest.raises(ValueError, match="can't be finished from a saved reply: .* Nothing was started or changed"):
        SV.start(s, 'Alone/one', R)
    assert len(jobs.all_jobs(s['jobs'])) == made and files(R) == before


def test_a_pdf_whose_costs_can_be_read_goes_the_usual_way(setup, monkeypatch):  # noqa: F811
    credit(monkeypatch, 50.0)
    s = settings(setup)
    R = alone(setup, s)
    answered(R)
    run = json.load(open(os.path.join(R, 'run.json'), encoding='utf-8'))
    put(R, 'run.json', json.dumps({**run, 'finish_reason': 'stop'}))
    assert not SV.offered(s, 'Alone/one', R) and SV.costs_card(s, 'Alone/one', R) is None
    job = SV.retry(s, 'Alone/one', R)
    assert job['kind'] == 'rerun' and savedreply.NAME not in job['env']


OTHER_FILE = {
    'another PDF': lambda R, pdf: open(pdf, 'ab').write(b'another'),
    'no PDF any more': lambda R, pdf: os.remove(pdf),
    'nothing says which PDF': lambda R, pdf: put(R, 'run.json', json.dumps({'usage': {'cost_usd': 1.14}})),
}


@pytest.mark.parametrize('damaged_costs', [True, False], ids=['the free finish', 'the usual second try'])
@pytest.mark.parametrize('what', OTHER_FILE)
def test_a_reply_for_another_file_is_not_offered_and_starts_nothing(setup, what, damaged_costs, tmp_path, monkeypatch):  # noqa: F811
    """Also when the file was replaced after the page was shown."""
    credit(monkeypatch, 50.0)
    s = settings(setup)
    R = alone(setup, s)
    answered(R)
    if damaged_costs:
        put(R, 'attempts.json', '{')
        assert SV.costs_card(s, 'Alone/one', R)['finish'] is True
    else:
        run = json.load(open(os.path.join(R, 'run.json'), encoding='utf-8'))
        put(R, 'run.json', json.dumps({**run, 'finish_reason': 'stop'}))
        put(R, 'workorder.json', ORDER)
    OTHER_FILE[what](R, os.path.join(s['samples'], 'alone.pdf'))
    if what == 'nothing says which PDF' and not damaged_costs:
        return  # the script says so and goes on: such a folder was made by hand
    made, before = len(jobs.all_jobs(s['jobs'])), files(R)
    if damaged_costs:
        card = SV.costs_card(s, 'Alone/one', R)
        assert card['finish'] is False and 'saved reply' not in card['todo'] and not SV.offered(s, 'Alone/one', R)
        assert card['todo'].startswith('To continue, start a new run of this PDF')
        (html,) = drawn(tmp_path, 'pendingBlock', [RN.pending_state(s, 'Alone/one', R)])
        assert 'data-act="retry"' not in html
    said = 'is no longer in its place' if what == 'no PDF any more' else 'was made for another file'
    with pytest.raises(ValueError, match=f'{said}.* Nothing was started or changed. To continue, start a new run'):
        SV.retry(s, 'Alone/one', R)
    assert len(jobs.all_jobs(s['jobs'])) == made and files(R) == before


@pytest.mark.parametrize(
    'kind,more',
    [
        ('spend', {'paid': True, 'fingerprint': 'f'}),
        ('batch', {'paid': True, 'fingerprint': 'f'}),
        ('ai-retry', {'paid': True, 'fingerprint': 'f'}),
        ('estimate', {}),
        ('review', {}),
        ('rerun', {'then': {'kind': 'summary', 'argv': ['true'], 'env': {}, 'env_set': {}}}),
        ('rerun', {'env': {savedreply.NAME: '1', 'AUTO': '1'}}),
    ],
    ids=lambda x: x if isinstance(x, str) else ' '.join(x),
)
def test_only_a_free_job_of_its_own_may_skip_the_check_of_the_costs(setup, kind, more, monkeypatch):  # noqa: F811
    credit(monkeypatch, 50.0)
    s = settings(setup)
    R = alone(setup, s)
    answered(R)
    put(R, 'attempts.json', '{')
    made = len(jobs.all_jobs(s['jobs']))
    with pytest.raises(ValueError):
        jobs.create(s['jobs'], kind, 'Alone/one', ['true'], **{'env': {savedreply.NAME: '1'}, 'R': R, **more})
    assert len(jobs.all_jobs(s['jobs'])) == made


def test_a_job_that_may_still_be_running_holds_the_free_step_too(setup, monkeypatch):  # noqa: F811
    credit(monkeypatch, 50.0)
    s = settings(setup)
    R = alone(setup, s, status='runing')
    answered(R)
    put(R, 'attempts.json', '{')
    with pytest.raises(ValueError, match="one of this PDF's jobs are damaged"):
        SV.start(s, 'Alone/one', R)


# ------------------------------------------------------------------ a batch
def test_a_batch_offers_it_for_the_pdfs_that_have_a_reply(two_pdfs, tmp_path):  # noqa: F811
    s, B, names = two_pdfs
    answered(os.path.join(B, names[0]))
    put(os.path.join(B, names[1]), 'attempts.json', '{')  # one PDF is damaged, another has the reply
    st = BT.state(s, 'bb')
    titles = {b['name']: b['book'] for b in st['books']}
    assert st['costs_refused']['finish'] == 1
    assert st['costs_refused']['todo'].startswith(f'To finish "{titles[names[0]]}" from the AI\'s saved reply, select ')
    html = body(tmp_path, st)
    assert re.findall('data-act="(.*?)"', html) == ['finish-saved'] and f'>{damage.FINISH}</button>' in html
    nothing_is_sent(s, B, names)
    made = {j['id'] for j in jobs.all_jobs(s['jobs'])}
    (job,) = SV.start_batch(s, 'bb')
    sends_nothing(job)
    assert job['run'] == f'batches/bb/{names[0]}' and job['env']['RUN_DIR'] == os.path.join(B, names[0])
    assert {j['id'] for j in jobs.all_jobs(s['jobs'])} - made == {job['id']}
    # while it is under way it is offered no more, and nothing else is started for it
    st = BT.state(s, 'bb')
    assert st['costs_refused']['finish'] == 0 and 'saved reply' not in st['costs_refused']['todo']
    with pytest.raises(ValueError, match='No PDF of this batch has a saved reply'):
        SV.start_batch(s, 'bb')
    jobs.update(s['jobs'], job['id'], status='done', exit=0)
    put(os.path.join(B, names[0]), 'workorder.ai.json', '{}')
    assert costs.batch_unreadable(B)
    nothing_is_sent(s, B, names[1:])


def test_all_of_a_batch_or_none(two_pdfs, monkeypatch):  # noqa: F811
    s, B, names = two_pdfs
    for name in names:
        answered(os.path.join(B, name))
        put(os.path.join(B, name), 'attempts.json', '{')
    assert BT.state(s, 'bb')['costs_refused']['finish'] == 2
    made = len(jobs.all_jobs(s['jobs']))
    real = savedreply.why_not
    # the second PDF's reply is gone after the list was made, before the jobs are
    monkeypatch.setattr(savedreply, 'why_not', lambda R: 'x' if R.endswith(names[1]) else real(R))
    monkeypatch.setattr(savedreply, 'ready', lambda R: True)
    with pytest.raises(ValueError, match="can't be finished from a saved reply"):
        SV.start_batch(s, 'bb')
    assert len(jobs.all_jobs(s['jobs'])) == made
    monkeypatch.undo()
    monkeypatch.setattr(BT.BK, 'installed_langs', lambda s: ['eng'])
    both = SV.start_batch(s, 'bb')
    assert {j['run'].split('/')[-1] for j in both} == set(names)
    for job in both:
        sends_nothing(job)


def test_a_batchs_pdf_that_was_replaced_is_left_out(two_pdfs):  # noqa: F811
    s, B, names = two_pdfs
    for name in names:
        answered(os.path.join(B, name))
        put(os.path.join(B, name), 'attempts.json', '{')
    open(RN.own_pdf(os.path.join(B, names[1])), 'ab').write(b'another')
    st = BT.state(s, 'bb')
    titles = {b['name']: b['book'] for b in st['books']}
    assert st['costs_refused']['finish'] == 1
    assert st['costs_refused']['todo'].startswith(f'To finish "{titles[names[0]]}" from ')
    open(RN.own_pdf(os.path.join(B, names[0])), 'ab').write(b'another')  # after the page was shown
    made = len(jobs.all_jobs(s['jobs']))
    with pytest.raises(ValueError, match='No PDF of this batch has a saved reply'):
        SV.start_batch(s, 'bb')
    assert len(jobs.all_jobs(s['jobs'])) == made


def test_a_batch_whose_own_files_are_damaged_offers_nothing(two_pdfs):  # noqa: F811
    s, B, names = two_pdfs
    answered(os.path.join(B, names[0]))
    put(os.path.join(B, names[0]), 'attempts.json', '{')
    put(s['jobs'], os.path.join('batches', 'bb.books.txt'), '')
    st = BT.state(s, 'bb')
    assert st['costs_refused']['finish'] == 0
    with pytest.raises(ValueError, match='list of PDFs is damaged'):
        SV.start_batch(s, 'bb')


def test_a_batch_whose_costs_can_be_read_has_no_such_step(two_pdfs):  # noqa: F811
    s, B, names = two_pdfs
    answered(os.path.join(B, names[0]))
    assert BT.state(s, 'bb')['costs_refused'] is None
    with pytest.raises(ValueError, match='can be read'):
        SV.start_batch(s, 'bb')


# ------------------------------------------------------------------ the job itself
def test_the_apps_own_job_reaches_the_review_and_sends_nothing(setup, paid_run, tmp_path, monkeypatch):  # noqa: F811
    """The job as the app starts it, against a fake AI service that writes down every request."""
    credit(monkeypatch, 50.0)
    src, paid = paid_run
    s = settings(setup)
    R = os.path.join(s['runs'], 'book', 'r1')
    shutil.copytree(paid, R)
    put(R, 'attempts.json', '{"cost_usd": 0.2')
    kept_job(s, 1, 'book/r1', argv=['bash', 'run_api.sh', src, 'book', 'r1'], status='done', exit=0)
    job = SV.retry(s, 'book/r1', R)
    sends_nothing(job)
    base = {k: v for k, v in fake_env(tmp_path).items() if k not in ('RUN_DIR', 'RUNS_DIR')}
    done = subprocess.run(
        job['argv'], cwd=HERE, env={**base, **job['env']}, capture_output=True, text=True, timeout=300
    )
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert not (tmp_path / 'calls.jsonl').exists()
    assert os.path.exists(os.path.join(R, 'workorder.ai.json')) and not os.path.exists(os.path.join(R, 'attempts.json'))
    assert [x for x in os.listdir(R) if x.startswith('attempts.json' + costs.UNREADABLE)]
    jobs.update(s['jobs'], job['id'], status='done', exit=0)
    # finished for free, and still not known: nothing that sends may start
    a = costs.actual(R)
    assert a['unreadable'] is True and a['usd'] > 0
    assert RN.waiting_state(s, 'book/r1', R)['waiting']['reviewed'] is False
    for kind in ('spend', 'ai-retry', 'ocr-lang'):
        with pytest.raises(ValueError, match='is damaged: '):
            jobs.create(s['jobs'], kind, 'book/r1', ['true'], {}, R=R, paid=True, fingerprint='f')
