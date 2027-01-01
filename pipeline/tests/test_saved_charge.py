"""test_saved_charge.py: what a PDF's own AI reply cost stays on record when the reply is read again, and which replies count as whole
(lib/savedreply.py, decide.py); and what a batch's summary says of a cost that can't be read (batch_api.sh).

The scripts run for real on made-up books, against the fake OpenRouter of tests/fakeor (no network, no key, no cost).

    python -m pytest tests/test_saved_charge.py -q
"""

import json
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs, damage, savedreply  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_refused_starts import start  # noqa: E402
from test_saved_reply_only import copies, damaged, free, go, paid_run, stopped  # noqa: E402,F401  (two fixtures)
from test_unreadable_costs import all_of  # noqa: E402

LANGUAGE = 0.004  # what the fake service charges for each request


def paid(R, usd=1.14, reply=None):
    """The run was charged this much for its work order; reply: the usage in the saved reply now (None: the same amount)."""
    run = json.loads((R / 'run.json').read_text())
    run['usage']['cost_usd'] = usd
    (R / 'run.json').write_text(json.dumps(run))
    response = json.loads((R / 'response.json').read_text())
    response['usage'] = {**response['usage'], 'cost': usd}
    if reply is not None:
        response['usage'] = reply
    (R / 'response.json').write_text(json.dumps(response))


def both_kept(R, run, reply):
    (one,), (other,) = copies(R, 'run.json'), copies(R, 'response.json')
    assert (one.read_bytes(), other.read_bytes()) == (run, reply)


NO_AMOUNT = {
    'none': {},
    'false': {'cost': False},
    'a text': {'cost': '1.14'},
    'less than nothing': {'cost': -1},
    'null': {'cost': None},
    'no object': [],
}


@pytest.mark.parametrize('alone', [False, True], ids=['the work order too', 'the reply alone'])
@pytest.mark.parametrize('reply', NO_AMOUNT)
def test_the_recorded_charge_stays_when_the_saved_reply_names_none(stopped, tmp_path, reply, alone):  # noqa: F811
    """It became $0.00."""
    src, R = stopped
    paid(R, reply=NO_AMOUNT[reply])
    if alone:
        (R / 'workorder.json').unlink()
    usage = json.loads((R / 'run.json').read_text())['usage']
    done, calls, _ = go(tmp_path, src, R, REVIEW='1')
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    assert json.loads((R / 'run.json').read_text())['usage'] == usage
    spent = costs.actual(str(R))
    assert spent['usd'] == pytest.approx(1.14 + LANGUAGE) and not spent.get('unreadable') and not copies(R, 'run.json')


@pytest.mark.parametrize('cost', [0, 0.5, 2])
def test_two_amounts_that_differ_are_both_kept_and_nothing_is_sent(stopped, tmp_path, cost):  # noqa: F811
    src, R = stopped
    paid(R, reply={'cost': cost})
    (R / 'language_run.json').unlink()  # so the start would ask for the language again
    run, reply = (R / 'run.json').read_bytes(), (R / 'response.json').read_bytes()
    done, calls, _ = go(tmp_path, src, R, REVIEW='1')
    said = done.stdout + done.stderr
    assert done.returncode != 0 and calls == '' and 'Traceback' not in said, said[-3000:]
    assert f'The saved cost record of this PDF is damaged: {damage.DIFFERENT}. ' in said
    assert 'At least $1.14 was spent on this PDF' in said
    both_kept(R, run, reply)
    damaged(R, 'attempts.json', '[{"cost_usd": 0.2')
    assert damage.costs_reason(str(R)) == damage.SEVERAL
    (R / 'attempts.json').unlink()
    assert costs.unreadable(str(R)) and costs.batch_unreadable(str(R.parent)) and savedreply.ready(str(R))
    before = all_of(R)
    for env in ({}, {'ESTIMATE': '1'}):
        done, calls, _ = go(tmp_path, src, R, **env)
        assert done.returncode != 0 and calls == '' and all_of(R) == before
    for _ in range(2):  # the free finish, and once more
        done, calls, _ = free(tmp_path, src, R)
        assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
        both_kept(R, run, reply)
        assert costs.actual(str(R))['usd'] == pytest.approx(1.14) and costs.unreadable(str(R))
        for name in ('workorder.ai.json', 'review_items.json', 'review_stop.json'):
            (R / name).unlink()


def test_the_free_finish_keeps_the_charge_beside_another_damaged_file(stopped, tmp_path):  # noqa: F811
    src, R = stopped
    paid(R, reply={'cost': False})
    damaged(R, 'attempts.json', '[{"cost_usd": 0.2')
    done, calls, _ = free(tmp_path, src, R)
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    spent = costs.actual(str(R))
    assert spent['usd'] == pytest.approx(1.14 + LANGUAGE) and spent['unreadable'] is True


def test_the_whole_charge_of_several_requests_stays(stopped, tmp_path):  # noqa: F811
    """The reply is the first request's alone, so its amount is compared with that request's."""
    src, R = stopped
    paid(R, usd=1.0)
    run = json.loads((R / 'run.json').read_text())
    run.update(
        usage={**run['usage'], 'cost_usd': 1.5},
        figure_passes={'state': 'merged', 'requests': 0, 'figures': 0},
        passes=[{'pass': '1', 'usage': {'cost_usd': 1.0}}, {'pass': '2', 'usage': {'cost_usd': 0.5}, 'calls': []}],
    )
    (R / 'run.json').write_text(json.dumps(run))
    done, calls, _ = go(tmp_path, src, R, REVIEW='1', REPLY=str(R / 'response.json'))
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    assert costs.actual(str(R))['usd'] == pytest.approx(1.5 + LANGUAGE) and not costs.unreadable(str(R))
    assert json.loads((R / 'run.json').read_text())['passes'] == run['passes']


def test_which_amounts_differ():
    def differs(usage, reply, **run):
        return savedreply.charge({'usage': usage, **run}, reply)[1]

    one = {'cost_usd': 1.14}
    assert not differs(one, {'cost': 1.14}) and not differs(one, None) and not differs(one, 'x')
    assert differs(one, {'cost': 1.15}) and differs(one, {'cost': 0})
    assert not differs(
        {'cost_usd': 0.03}, {'cost': 0.03, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 1}}
    )
    assert not differs(
        {'cost_usd': 1.03}, {'cost': 0.03, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 1}}
    )
    assert differs({'cost_usd': None}, {'cost': 1}, charge_not_known={'worst_usd': 2})
    assert not differs({'cost_usd': None}, {'cost': None}, charge_not_known={'worst_usd': 2})
    assert not differs({'cost_usd': '1'}, {'cost': 1})  # one that can't be read has a refusal of its own
    again = {'passes': [{'usage': {'cost_usd': 0, 'reused': 'stopped-1.txt'}}]}
    assert not differs({'cost_usd': 0.4}, {'cost': 1}, **again)  # paid by the run that stopped, which has it on record


def test_the_reply_of_an_earlier_try_is_not_compared(stopped, tmp_path):  # noqa: F811
    """The first try was cut off and logged, and the second one ended in an error that was charged: response.json is still the first one's."""
    src, R = stopped
    paid(R, usd=0.5)
    (R / 'workorder.json').unlink()
    (R / 'language_run.json').unlink()
    changed = {'error': {'code': 502, 'message': 'x'}, 'usage': {'cost_usd': 0.3}, 'finish_reason': None}
    run = json.loads((R / 'run.json').read_text())
    (R / 'run.json').write_text(json.dumps({**run, **changed}))
    damaged(R, 'attempts.json', json.dumps([{'cost_usd': 0.5, 'finish_reason': 'length'}]))
    done, calls, _ = go(tmp_path, src, R, REVIEW='1')
    assert done.returncode == 0 and '"workorder"' in calls, (done.stdout + done.stderr)[-3000:]
    assert not costs.unreadable(str(R)) and not copies(R, 'run.json') and not copies(R, 'response.json')
    assert costs.actual(str(R))['usd'] == pytest.approx(0.8 + 2 * LANGUAGE)


# ------------------------------------------------------------------ a reply that is whole
@pytest.mark.parametrize('reason', ['content_filter', 'error', 'tool_calls', 'length', None, 'x', 5])
def test_only_an_answer_that_ended_by_itself_is_finished_free(stopped, tmp_path, reason):  # noqa: F811
    src, R = stopped
    response = json.loads((R / 'response.json').read_text())
    response['choices'][0]['finish_reason'] = reason
    (R / 'response.json').write_text(json.dumps(response))
    assert not savedreply.ready(str(R))
    before = all_of(R)
    done, calls, _ = free(tmp_path, src, R)
    said = done.stdout + done.stderr
    why = 'was cut off' if reason in ('length', None) else 'is not complete'
    assert done.returncode != 0 and calls == '' and f'the saved reply {why}' in said and all_of(R) == before
    run = json.loads((R / 'run.json').read_text())
    run.update(finish_reason=reason, figure_passes={'state': 'merged'})
    (R / 'run.json').write_text(json.dumps(run))
    assert not savedreply.ready(str(R))


# ------------------------------------------------------------------ the summary of a batch
def finished(B, name, usd, pages=2, ai=None, **more):
    record = {
        'run': {'usage': {'cost_usd': usd}, 'model': 'm'},
        'document': {'pages': pages, 'output': 'x.pdf'},
        'ai_call': {'cost_usd': usd, 'cost_per_page_usd': usd / pages, **(ai or {})},
        **more,
    }
    put(str(B / name), 'record.json', json.dumps(record))
    put(str(B / name), 'review.md', '')


def summary(B):
    done = start(B, SUMMARY_ONLY='1')
    assert done.returncode == 0, done.stdout + done.stderr
    text = (B / 'summary.md').read_text()
    return text, next(line for line in text.splitlines() if 'books done' in line)


def test_the_cost_per_page_leaves_out_what_cant_be_read(tmp_path):
    B = tmp_path / 'runs' / 'batches' / 'bx'
    finished(B, 'one', 0.5)
    finished(B, 'two', 0.0, ai={'cost_not_all_read': True})
    finished(B, 'three', 3.0)
    put(str(B / 'three'), 'attempts.json.unreadable-20261230-101010-1', '{')
    text, line = summary(B)
    assert 'AI requests $0.250 per page over 2 pages' in line, line
    rows = {name: next(x for x in text.splitlines() if x.startswith(f'| {name} |')) for name in ('one', 'two', 'three')}
    assert '$0.250' in rows['one'] and 'per page' not in rows['two'] and '| not known |' in rows['two']
    assert '| not known |' in rows['three'] and '$1.500' not in rows['three']


def test_there_is_no_cost_per_page_when_no_pdf_has_one(tmp_path):
    B = tmp_path / 'runs' / 'batches' / 'bx'
    finished(B, 'one', 0.0)
    put(str(B / 'one'), 'attempts.json.unreadable-20261230-101010-1', '{')
    _, line = summary(B)
    assert 'per page' not in line and costs.NOT_ALL_READ in line, line


@pytest.mark.parametrize('damage', [None, 'its own', 'an earlier one'])
def test_a_refused_request_is_never_free_beside_a_cost_that_cant_be_read(tmp_path, damage):
    B = tmp_path / 'runs' / 'batches' / 'bx'
    run = {'error': {'code': 429, 'message': 'busy'}, **({'usage': {'cost_usd': True}} if damage == 'its own' else {})}
    put(str(B / 'one'), 'run.json', json.dumps(run))
    if damage == 'an earlier one':
        put(str(B / 'one'), 'attempts.json', '[')
    text, _ = summary(B)
    row = next(x for x in text.splitlines() if x.startswith('| one |'))
    assert 'OpenRouter 429' in row and ('nothing charged' in row) is (damage is None), row
    assert (costs.COST_NOT_KNOWN in row) is (damage is not None)


def test_the_estimate_of_a_batch_says_which_pdf_cant_use_its_reply(stopped, tmp_path):  # noqa: F811
    """It said "$0.00: reuses its previous complete reply", and then the PDF was refused."""
    src, R = stopped
    other = tmp_path / 'other.pdf'
    other.write_bytes(b'%PDF-1.4 other')
    books = tmp_path / 'books.txt'
    books.write_text(f'one {other}\n')
    env = {k: v for k, v in go_env(tmp_path).items() if k != 'RUN_DIR'}
    done = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(books)], cwd=HERE, env=env, capture_output=True, text=True, timeout=600
    )
    row = next(line for line in done.stdout.splitlines() if re.match(r'  one +(?!✗)', line))
    assert 'not finished' in row and 'different file' in row and 'reuses' not in row, done.stdout
    assert not (tmp_path / 'calls.jsonl').exists() and not (R / 'record.json').exists()


def go_env(tmp_path):
    from test_ai_retry import fake_env

    return {**fake_env(tmp_path), 'AUTO': '1', 'RETRY': '1', 'LANG_TAGS': 'off', 'RUNS_DIR': str(tmp_path)}
