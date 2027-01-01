"""A run that stopped after its main AI reply and before its language tags or page readings goes on from that reply, free. What was never asked isn't
lost: the review holds, and "Ask the AI again" offers it. In a batch such a PDF is shown as $0.00, so nothing is sent for it.

The scripts run as a person or the app starts them, against tests/fakeor. No network, no key, no cost."""

import json
import subprocess

import pytest
from lib import aistatus
from test_ai_retry import book, run
from test_batch_names import HERE, run_batch
from test_before_sending import batch_env, calls_of
from test_damaged_details import put
from test_page_costs import audit_with_pages

STOPPED = {'REVIEW': '1', 'AUTO': '1', 'PAGE_READS': 'off'}


def back_to_the_reply(R):
    """The run folder as a stop right after the paid work order leaves it."""
    for name in ('workorder.ai.json', 'review_items.json', 'review_stop.json', 'language_run.json'):
        (R / name).unlink(missing_ok=True)
    marker = R / aistatus.NAME
    marker.write_text(json.dumps({'schema': aistatus.SCHEMA}))


def unread_pages(top, R):
    """Scanned pages that the audit lists, with an estimate to read them."""
    made = audit_with_pages(top, n=2)
    (made / 'page_reads').rename(R / '_audit' / 'page_reads')
    (made / 'page_reads.json').replace(R / '_audit' / 'page_reads.json')
    put(str(R), 'page_reads_estimate.json', json.dumps({'to_read': 2, 'worst_case_usd': 0.1}))


@pytest.mark.parametrize('retry', [{}, {'LANG_TAGS': 'off'}], ids=['the same command', '"Try again" in the app'])
def test_language_tags_that_were_never_asked_for_are_offered(tmp_path, retry):
    src = book(tmp_path, n=16)
    assert run(tmp_path, src, ESTIMATE='1')[0].returncode == 0
    done, R, _ = run(tmp_path, src, **STOPPED)
    assert done.returncode == 0, done.stdout[-3000:]
    back_to_the_reply(R)

    done, _, calls = run(tmp_path, src, **STOPPED, **retry)
    assert done.returncode == 0 and calls == [] and 'reusing it, no new AI request' in done.stdout, done.stdout[-3000:]
    status = aistatus.status(str(R))
    assert status['held'] and status['steps']['language']['retry'], status
    assert json.loads((R / 'language_retry_estimate.json').read_text())['to_send'] == 1

    done, _, calls = run(tmp_path, src, AI_RETRY='1', AUTO='1', PAGE_READS='off')
    assert done.returncode == 0 and [call['kind'] for call in calls] == ['language'], done.stdout[-3000:]
    assert not aistatus.status(str(R))['held']


@pytest.mark.parametrize('how', ['the step is off', 'a free finish'])
def test_a_step_that_was_not_to_run_holds_nothing(tmp_path, how):
    src = book(tmp_path, n=16)
    off = {'LANG_TAGS': 'off'} if how == 'the step is off' else {}
    assert run(tmp_path, src, ESTIMATE='1', **off)[0].returncode == 0
    done, R, _ = run(tmp_path, src, **STOPPED, **off)
    back_to_the_reply(R)
    done, _, calls = run(tmp_path, src, **(STOPPED | off if off else {'SAVED_REPLY_ONLY': '1', 'REVIEW': '1'}))
    assert done.returncode == 0 and calls == [], done.stdout[-3000:] + done.stderr[-2000:]
    assert not aistatus.status(str(R))['held']


def test_try_again_keeps_a_failed_language_request_held(tmp_path):
    """The app's "Try again" runs with the language step off. The request that failed before can still be asked for."""
    src = book(tmp_path)
    done, R, _ = run(tmp_path, src, fail=(1, 2), **STOPPED)
    assert done.returncode == 0 and aistatus.status(str(R))['held'], done.stdout[-3000:]
    for name in ('workorder.ai.json', 'review_items.json', 'review_stop.json'):
        (R / name).unlink()
    done, _, calls = run(tmp_path, src, LANG_TAGS='off', **STOPPED)
    status = aistatus.status(str(R))
    assert done.returncode == 0 and calls == [] and status['steps']['language']['retry'], status
    wo = json.loads((R / 'workorder.ai.json').read_text())
    assert (wo.get('language_parts') or {}).get('forms')  # what was answered and paid for is still in the work order


def test_pages_that_were_never_read_are_offered(tmp_path):
    src = book(tmp_path, n=16)
    done, R, _ = run(tmp_path, src, LANG_TAGS='off', **STOPPED)
    assert done.returncode == 0, done.stdout[-3000:]
    back_to_the_reply(R)
    unread_pages(tmp_path / 'made', R)
    done, _, calls = run(tmp_path, src, LANG_TAGS='off', **STOPPED)
    assert done.returncode == 0 and calls == [], done.stdout[-3000:]
    status = aistatus.status(str(R))
    assert status['held'] and status['steps']['pages'] == {**status['steps']['pages'], 'count': 2, 'retry': True}


def test_a_batch_sends_nothing_for_a_pdf_it_showed_as_free(tmp_path):
    """The batch reads pages with the AI, for its other PDFs. This one goes on from its own reply, and its page readings weren't in the cost shown."""
    books = tmp_path / 'books.txt'
    books.write_text(f'one {book(tmp_path, n=16)}\n')
    done = run_batch(tmp_path, books)
    assert done.returncode == 0 and calls_of(tmp_path) == ['workorder'], (done.stdout + done.stderr)[-3000:]
    R = tmp_path / 'runs' / 'batches' / 'bx' / 'one'
    back_to_the_reply(R)
    unread_pages(tmp_path / 'made', R)
    env = batch_env(tmp_path, PAGE_READS='1', RETRY='1')
    args = ['bash', 'batch_api.sh', 'bx', str(books)]
    done = subprocess.run(args, cwd=HERE, env=env, capture_output=True, text=True, timeout=300)
    said = done.stdout + done.stderr
    assert done.returncode == 0 and '$0.00: reuses its previous complete reply' in said, said[-3000:]
    assert calls_of(tmp_path) == [] and (R / 'workorder.ai.json').exists()
    assert aistatus.status(str(R))['steps']['pages']['retry']
