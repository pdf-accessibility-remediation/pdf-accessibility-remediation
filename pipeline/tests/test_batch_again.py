"""A batch whose start ended before every PDF was finished: once "Get new estimates for the unfinished PDFs" has an estimate of each, it is ready for a
new approval, on its own page and on Home. The approval is for the unfinished PDFs alone, beside what the batch has spent."""

import json
import os
import re

import pytest
from test_batch_list import ready  # noqa: F401  (a fixture)
from test_batches import body
from test_damaged_details import put
from test_still_approved import started  # noqa: F401  (a fixture)
from test_webapp import setup  # noqa: F401  (a fixture)
from webapp import batches as BT
from webapp import home as HM
from webapp import jobs


def ended(s, job, status, **more):
    job = {
        **jobs.load(s['jobs'], job['id']),
        'status': status,
        'exit': 0 if status == 'done' else 1,
        'ended': jobs.now(),
        **more,
    }
    jobs.save(s['jobs'], job)
    return job


def sent(s, status='failed'):
    """The batch, started and ended."""
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    open(jobs.log_path(s['jobs'], job['id']), 'a').close()
    return ended(s, job, status)


def on_home(s) -> dict:
    return next(b for b in HM.index(s)['batches'] if b['label'] == 'bb')


@pytest.mark.parametrize('status', ['failed', 'interrupted', 'done'])
def test_the_batch_can_be_started_again_after_new_estimates(ready, started, tmp_path, status):  # noqa: F811
    s, names = ready
    sent(s, status)
    st = BT.state(s, 'bb')
    assert st['phase'] == 'stopped' and st['spend'] is None and st['again']
    made = BT.again(s, 'bb')
    assert len(made) == len(names) and BT.state(s, 'bb')['phase'] == 'estimating'
    ended(s, made[0], 'done')
    assert BT.state(s, 'bb')['phase'] == 'estimating'
    for job in made[1:]:
        ended(s, job, 'done')
    st = BT.state(s, 'bb')
    assert st['phase'] == 'ready' and st['spend']['ok'] and not st['again'] and st['not_started'] is None
    html = body(tmp_path, {**st, 'test': False})
    assert 'id="bt-spend"' in html and 'sends every PDF to the AI service' in html and 'Not Started' not in html
    assert on_home(s)['state'] == 'Estimate Ready' and on_home(s)['group'] == 'not-started'
    job = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    assert BT.state(s, 'bb')['phase'] == 'running'
    ended(s, job, 'failed')  # it ends again: only estimates made after this start count
    assert BT.state(s, 'bb')['phase'] == 'stopped' and on_home(s)['state'] == 'Stopped with a Problem'


def test_only_the_unfinished_pdfs_are_approved_again(ready, started, tmp_path):  # noqa: F811
    s, names = ready
    sent(s)
    first = os.path.join(BT.folder(s, 'bb'), names[0])
    run = json.load(open(os.path.join(first, 'run.json')))
    put(first, 'run.json', json.dumps({**run, 'usage': {'cost_usd': 0.02}}))
    put(first, 'workorder.ai.json', '{}')  # it waits for its review
    made = BT.again(s, 'bb')
    assert [j['run'] for j in made] == [f'batches/bb/{n}' for n in names[1:]]
    for job in made:
        ended(s, job, 'done')
    st = BT.state(s, 'bb')
    assert (
        st['phase'] == 'ready' and st['totals']['books_to_send'] == len(names) - 1 and st['totals']['spent_usd'] == 0.02
    )
    html = body(tmp_path, {**st, 'test': False})
    many = f'{len(names) - 1} PDFs' if len(names) > 2 else 'PDF'
    assert f'"Start remediation" sends only the {many} still to be processed to the AI service.' in html
    job = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    assert job['shown']['ceiling_usd'] == st['totals']['ceiling_usd']


def test_an_estimate_that_fails_again_names_its_pdf_and_the_next_step(ready, started, tmp_path):  # noqa: F811
    s, names = ready
    sent(s)
    made = BT.again(s, 'bb')
    for job in made[:-1]:
        ended(s, job, 'done')
    ended(s, made[-1], 'failed')
    st = BT.state(s, 'bb')
    title = next(b['book'] for b in st['books'] if b['name'] == names[-1])
    assert st['phase'] == 'missing' and st['missing'] == [title] and st['spend'] is None
    html = body(tmp_path, st)
    text = re.sub('<[^>]+>', '', html)
    assert f"The batch can't be sent, because 1 PDF has no usable estimate: {title}." in text
    assert '"Move selected to Trash" to take that PDF out of this batch' in text and html.count('id="bt-again"') == 1
    with pytest.raises(ValueError, match="isn't ready"):
        BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    for job in BT.again(s, 'bb'):  # the step that the page names
        ended(s, job, 'done')
    assert BT.state(s, 'bb')['phase'] == 'ready'


def test_a_pdf_that_goes_on_from_its_saved_reply_needs_no_credit(ready, started, tmp_path):  # noqa: F811
    """Stopped right after its paid work order: that answer is used again, free, so neither the credit nor the batch limit is asked about."""
    s, names = ready
    s = {**s, 'test_batch_from': None}
    B = BT.folder(s, 'bb')
    st = BT.state(s, 'bb')
    jobs.create(s['jobs'], 'batch', 'batches/bb', ['bash', 'batch_api.sh'], {}, R=B, paid=True, shown={'max_usd': 1.0})
    ended(s, jobs.all_jobs(s['jobs'])[-1], 'interrupted')
    for name in names:
        R = os.path.join(B, name)
        run = {**json.load(open(os.path.join(R, 'run.json'))), 'usage': {'cost_usd': 0.02}}
        put(R, 'run.json', json.dumps(run))
        put(R, 'workorder.json', '{}')
        put(R, 'response.json', '{}')
    for job in BT.again(s, 'bb'):
        ended(s, job, 'done')
    st = BT.state(s, 'bb')
    assert st['phase'] == 'ready' and st['totals']['credit_usd'] is None and st['totals']['ceiling_usd'] == 0
    assert st['spend']['ok'] and st['totals']['spent_usd'] == round(0.02 * len(names), 2)
    html = body(tmp_path, st)
    assert (
        '"Start remediation" sends nothing to the AI service.' in html
        and 'free' in html
        and 'Expected Cost' not in html
    )
    job = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    assert job['shown']['max_usd'] == 0


def test_an_older_estimate_does_not_make_an_ended_batch_ready(ready, started):  # noqa: F811
    """Those of the first start, and one PDF's own while another has none since."""
    s, names = ready
    job = sent(s)
    al = jobs.all_jobs(s['jobs'])
    assert jobs.new_estimates(al, 'bb', names, job) == {}
    made = BT.again(s, 'bb')
    for j in made:
        ended(s, j, 'done')
    os.remove(jobs.path(s['jobs'], made[0]['id']))
    assert BT.state(s, 'bb')['phase'] == 'stopped'
