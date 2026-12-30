"""test_figure_requests_restart.py: run_api.sh on a folder whose figure requests did not all finish (issue #63; 04 cut 3, C3, C5).

    python -m pytest tests/test_figure_requests_restart.py -q

- A run stopped while its figure requests were being sent: every request it paid for is logged (the one in flight with
  its charge unknown), its state is removed, and a new estimate is shown (here: ESTIMATE=1, so it stops there). These runs
  are from before 2026-12-27, so none of their answers is used again; tests/test_resume_stopped_run.py has the newer ones.
- A run whose requests all finished and whose apply or report failed: its work order is applied with no new call, and
  its own calls stay this run's spending (not a replay: no response_from).
- A first request that was complete but unreadable, in a book planned with figure requests, is not re-read as a replay
  (that would leave the figure requests unsent): its cost is logged and the run starts over.
Synthetic book, network blocked, dummy key: nothing is sent.
"""

import json, shutil

import pytest

from lib import blankpics
from test_figure_requests_run import book, run_api  # noqa: F401  (book is a fixture)


def stopped_folder(book, tmp_path, state):
    R = tmp_path / 'r'
    shutil.copytree(book[1], R / '_audit')
    run = {
        'started': '2026-11-03T10:00:00',
        'usage': {'cost_usd': 0.9},
        'finish_reason': 'stop',
        'estimate': {'passes': [{}, {}]},
        'passes': [
            {'pass': '1', 'usage': {'cost_usd': 0.5}, 'finish_reason': 'stop'},
            {'pass': '2', 'usage': {'cost_usd': 0.4}, 'calls': [{'finish_reason': 'stop'}]},
        ],
        'figure_passes': {'requests': 2, 'state': state, **({'in_flight': '3'} if state == 'calling' else {})},
    }
    (R / 'run.json').write_text(json.dumps(run))
    (R / 'response.json').write_text('{}')
    return R


def test_a_run_stopped_during_its_figure_requests_logs_every_cost_and_shows_a_new_estimate(book, tmp_path):
    R = stopped_folder(book, tmp_path, 'calling')
    (R / 'passes.json').write_text('{}')
    r = run_api(book[0], R, ESTIMATE=1)
    assert 'was stopped while its figure requests were being sent: $0.900' in r.stdout, r.stdout + r.stderr
    att = json.load(open(R / 'attempts.json'))
    assert [(a['pass'], a['cost_usd']) for a in att] == [('1', 0.5), ('2', 0.4), ('3', None)] and all(
        a['stopped'] for a in att
    )
    assert not (R / 'passes.json').exists()
    new = json.load(open(R / 'run.json'))  # the new estimate: a fresh run, not a replay
    assert (
        new.get('response_from') is None and new['estimate']['spent_before_usd'] == 0.9
    )  # the book cap counts what was spent


def test_the_answers_a_stopped_run_had_paid_for_stay_as_a_saved_reply(book, tmp_path):
    """#227: the answers that had arrived are kept in a file of their own. This older run has no record of what each request asked, so the
    message doesn't promise that they are used again, and the costs are written whole or not at all."""
    R = stopped_folder(book, tmp_path, 'calling')
    run = json.load(open(R / 'run.json'))
    run['figure_passes']['requests'] = 0
    (R / 'run.json').write_text(json.dumps(run))
    (R / 'reply.txt').write_text('{}')
    (R / 'passes.json').write_text(
        json.dumps(
            {
                'first': {'fingerprint': 'f'},
                'passes': [{'pass': '2', 'fingerprint': 'g', 'outcome': 'done', 'reply': '{}'}],
            }
        )
    )
    r = run_api(book[0], R, ESTIMATE=1)
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'was stopped while its additional requests were being sent' in r.stdout and not (R / 'passes.json').exists()
    assert (
        'kept in stopped-1.txt: this older run did not record what they answer, so the estimate below counts every request'
        in r.stdout
    )
    assert 'starts over' not in r.stdout and 'REPLY=' not in r.stdout
    assert len(json.load(open(R / 'attempts.json'))) == 3 and not (R / 'attempts.json.part').exists()
    assert (R / 'stopped-1.txt.passes.json').exists() and json.load(open(R / 'stopped-1.txt.meta.json'))[
        'figure_passes'
    ]['requests'] == 1


def test_a_run_whose_requests_all_finished_is_applied_with_no_new_call(book, tmp_path):
    R = stopped_folder(book, tmp_path, 'merged')
    (R / 'workorder.json').write_text(json.dumps({'schema': 'workorder/0.2'}))
    r = run_api(book[0], R)
    assert 'applying its work order, no new AI request' in r.stdout, r.stdout + r.stderr
    assert '2/5' not in r.stdout and '3/5' not in r.stdout  # decide.py was never started
    run = json.load(open(R / 'record.json'))['run'] if (R / 'record.json').exists() else json.load(open(R / 'run.json'))
    assert run.get('response_from') is None and run['usage']['cost_usd'] == 0.9 and len(run['passes']) == 2


@pytest.mark.parametrize('recorded', [True, False])
def test_a_restart_hides_no_picture_that_lost_its_blank_proof(book, tmp_path, recorded):  # noqa: F811
    """The finished work order calls two pictures blank that the AI was not sent. Today's audit proves neither (they are coloured), so none is hidden. A
    decoration that the AI saw stays."""
    R = stopped_folder(book, tmp_path, 'merged')
    first, second, seen = [f for f in book[2]['figures'] if f.get('single_run')][:3]
    run = json.loads((R / 'run.json').read_text())
    run['prompt_file'] = 'workorder_v21.md'
    if recorded:
        run[blankpics.RECORD] = {'proof': 'p', 'pictures': [[f['obj'], f['page'], 1, 1] for f in (first, second)]}
    (R / 'run.json').write_text(json.dumps(run))
    rows = [
        {'obj': first['obj'], 'type': 'Layout', 'label': blankpics.LABEL},
        {'obj': second['obj'], 'type': 'Layout', 'label': blankpics.LABEL, 'found_by': 'pipeline'},
        {'obj': seen['obj'], 'type': 'Layout', 'label': 'ornament'},
    ]
    (R / 'workorder.json').write_text(json.dumps({'schema': 'workorder/0.2', 'artifacts': {'elements': rows}}))
    (R / 'validation.json').write_text(json.dumps({'dropped': [], 'context': {}}))
    r = run_api(book[0], R, KEEP=1)
    assert r.returncode == 0, r.stdout + r.stderr
    assert '2 pictures that the AI was not sent are not proven blank any more: left to a person' in r.stdout
    order = json.loads((R / 'workorder.json').read_text())
    assert [x['obj'] for x in order['artifacts']['elements']] == [seen['obj']]
    (entry,) = order['deferrals']
    assert entry['what'] == '2 pictures once found blank' and entry['pages'] == sorted({first['page'], second['page']})
    validation, run = (json.loads((R / name).read_text()) for name in ('validation.json', 'run.json'))
    assert [x['item']['obj'] for x in validation['dropped']] == [first['obj'], second['obj']]
    assert run['dropped_items'] == 2
    assert '2 pictures once found blank' in (R / 'review.md').read_text()


@pytest.mark.parametrize(
    'prompt, blank', [('workorder_v19.md', False), ('workorder_v20.md', True), ('workorder_v21.md', True)]
)
def test_an_order_with_nothing_to_withdraw_is_not_written_again(tmp_path, prompt, blank):
    """An older prompt sent every image, and a proof that still holds keeps its decision. A second look changes nothing either."""
    figure = {'obj': '7 0', 'page': 1, 'w': 1, 'h': 1, 'image': 'a.png', **({'blank': True} if blank else {})}
    files = {
        'digest.json': {'figures': [figure]},
        'run.json': {'prompt_file': prompt, blankpics.RECORD: {'pictures': [['7 0', 1, 1, 1]]}},
        'workorder.json': {'artifacts': {'elements': [{'obj': '7 0', 'label': blankpics.LABEL}]}},
        'validation.json': {'dropped': []},
    }
    for name, content in files.items():
        (tmp_path / name).write_text(json.dumps(content))
    before = (tmp_path / 'workorder.json').read_bytes()
    assert blankpics.again(str(tmp_path), str(tmp_path)) == 0 and (tmp_path / 'workorder.json').read_bytes() == before
    if blank:
        (tmp_path / 'digest.json').write_text(json.dumps({'figures': [{**figure, 'blank': False}]}))
        assert blankpics.again(str(tmp_path), str(tmp_path)) == 1
        once = (tmp_path / 'workorder.json').read_bytes(), (tmp_path / 'validation.json').read_bytes()
        assert blankpics.again(str(tmp_path), str(tmp_path)) == 1
        assert ((tmp_path / 'workorder.json').read_bytes(), (tmp_path / 'validation.json').read_bytes()) == once


def test_an_unreadable_first_reply_of_a_planned_book_is_not_replayed(book, tmp_path):
    R = tmp_path / 'r'
    shutil.copytree(book[1], R / '_audit')
    (R / 'run.json').write_text(
        json.dumps(
            {
                'started': '2026-11-03T10:00:00',
                'usage': {'cost_usd': 0.5},
                'finish_reason': 'stop',
                'estimate': {'passes': [{}, {}]},
                'parse_error': 'no JSON object in the reply',
            }
        )
    )
    (R / 'response.json').write_text('{}')
    r = run_api(book[0], R, ESTIMATE=1)
    assert 'previous attempt logged: $0.500' in r.stdout, r.stdout + r.stderr
    assert 'reading it again' not in r.stdout


def test_a_charge_not_known_counts_its_worst_case_toward_the_book_cap(book, tmp_path):
    """06 M1: the request in flight and a timed-out call are logged with their worst case, and the next estimate counts it."""
    R = stopped_folder(book, tmp_path, 'calling')
    run = json.load(open(R / 'run.json'))
    run['figure_passes']['in_flight_worst_usd'] = 0.47
    run['passes'][1]['calls'] = [{'error': {'code': 'timeout'}, 'worst_usd': 0.45}, {'finish_reason': 'stop'}]
    (R / 'run.json').write_text(json.dumps(run))
    r = run_api(book[0], R, ESTIMATE=1)
    assert r.returncode == 0, r.stdout + r.stderr
    att = {a['pass']: a for a in json.load(open(R / 'attempts.json'))}
    assert (
        att['2']['worst_usd'] == 0.45
        and att['3']['worst_usd'] == 0.47
        and att['3']['cost_usd'] is None
        and 'worst_usd' not in att['1']
    )
    assert (
        json.load(open(R / 'run.json'))['estimate']['spent_before_usd'] == 1.82
    )  # 0.5 + 0.4 known, 0.45 + 0.47 not known


def test_a_stop_during_the_doubled_retry_keeps_the_paid_cut_off(book, tmp_path):
    """review 04 M1: the cut-off's known cost and the retry's unknown charge are two rows. The limit counts both, the cost line
    the known one, and the folder remembers the cut-off without doubling the work order."""
    from lib import costs

    R = stopped_folder(book, tmp_path, 'calling')
    run = json.load(open(R / 'run.json'))
    run['figure_passes'].update(in_flight_paid_usd=0.25, in_flight_worst_usd=1.10, in_flight_cut_off=True)
    (R / 'run.json').write_text(json.dumps(run))
    r = run_api(book[0], R, ESTIMATE=1)
    assert r.returncode == 0, r.stdout + r.stderr
    att = json.load(open(R / 'attempts.json'))
    rows = [a for a in att if a['pass'] == '3']
    assert [(a['cost_usd'], a.get('worst_usd'), a.get('finish_reason')) for a in rows] == [
        (0.25, None, 'length'),
        (None, 1.1, None),
    ] and all('max_tokens' not in a for a in rows)
    e = json.load(open(R / 'run.json'))['estimate']
    assert (
        e['spent_before_usd'] == 2.25 and e['max_tokens'] == 48000 and e['expected'] == {'none': 'cut_off'}
    )  # 0.9 + 0.25 + 1.10; a figure request's cut-off doesn't double the work order
    assert costs.actual(str(R))['usd'] == 1.15


def test_several_requests_in_flight_are_each_logged_at_their_worst_case(book, tmp_path):
    """#135 (parallel requests), review 02 M3: decide.py's list of requests in flight, and those an interruption moved to
    stopped_in_flight: a row each, a paid cut-off's known cost apart from its retry's worst case, the spend summed, the line
    plural. The tests above keep the older single request's fields, which log_attempt still reads."""
    R = stopped_folder(book, tmp_path, 'calling')
    run = json.load(open(R / 'run.json'))
    run['figure_passes']['in_flight'] = [
        {'pass': '3', 'worst_usd': 0.47},
        {'pass': '4', 'paid_usd': 0.25, 'worst_usd': 1.1, 'cut_off': True},
    ]
    run['figure_passes']['stopped_in_flight'] = [{'pass': '5', 'worst_usd': 0.3, 'stopped': True}]
    (R / 'run.json').write_text(json.dumps(run))
    r = run_api(book[0], R, ESTIMATE=1)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (
        '$1.150 it spent on 2 request(s) is logged (and 3 requests were in flight; their charges are not known)'
        in r.stdout
    ), r.stdout
    rows = [(a['pass'], a['cost_usd'], a.get('worst_usd')) for a in json.load(open(R / 'attempts.json'))]
    assert rows == [
        ('1', 0.5, None),
        ('2', 0.4, None),
        ('3', None, 0.47),
        ('4', 0.25, None),
        ('4', None, 1.1),
        ('5', None, 0.3),
    ]
    assert (
        json.load(open(R / 'run.json'))['estimate']['spent_before_usd'] == 3.02
    )  # 0.9 + 0.25 known; 0.47 + 1.1 + 0.3 not known


def test_a_finished_request_with_a_cut_off_call_is_logged_as_cut_off(book, tmp_path):
    R = stopped_folder(book, tmp_path, 'calling')
    run = json.load(open(R / 'run.json'))
    run['passes'][1]['calls'] = [{'finish_reason': 'length'}, {'finish_reason': 'stop', 'doubled': True}]
    (R / 'run.json').write_text(json.dumps(run))
    assert run_api(book[0], R, ESTIMATE=1).returncode == 0
    assert {a['pass']: a.get('finish_reason') for a in json.load(open(R / 'attempts.json'))}['2'] == 'length'
    assert json.load(open(R / 'run.json'))['estimate']['expected'] == {'none': 'cut_off'}


def test_a_stop_between_workorder_and_run_json_is_not_replayed_as_one_reply(book, tmp_path):
    """06 L1: workorder.json written, run.json still "calling": every cost is logged and a new estimate is shown."""
    R = stopped_folder(book, tmp_path, 'calling')
    (R / 'workorder.json').write_text('{}')
    r = run_api(book[0], R, ESTIMATE=1)
    assert 'was stopped while its figure requests were being sent' in r.stdout, r.stdout + r.stderr
    assert 'reply was complete' not in r.stdout and not (R / 'workorder.json').exists()  # nor found by a later rerun
    assert json.load(open(R / 'run.json')).get('response_from') is None
