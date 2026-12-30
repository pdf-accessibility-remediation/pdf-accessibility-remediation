"""The work order request is sent once more when the first try brings nothing that can be used (lib/firstrequest.py, decide.py, run_api.sh).
Every reply is made up; nothing is sent."""

import http.client
import io
import json
import shutil
import urllib.error

import pytest

from lib import costs, costhistory, firstrequest
from test_decide_allowance import live, load, stop
from test_figure_requests_run import book, run_api, small_audit  # noqa: F401  (book is a fixture)

BAD = '```json\n{"alt": [\n```'
UNSENT = urllib.error.URLError(ConnectionRefusedError('refused'))
LOST = [
    TimeoutError('timed out'),
    urllib.error.URLError(TimeoutError('timed out')),
    ConnectionResetError('reset'),
    http.client.IncompleteRead(b'{"cho'),
    http.client.RemoteDisconnected('closed'),
    json.JSONDecodeError('x', '', 0),
]


@pytest.fixture(autouse=True)
def _limits(limits_of_2026_11):
    """$5 per PDF (conftest.py)."""


@pytest.fixture
def small(book, tmp_path):
    return small_audit(book, tmp_path, 3)


def refused(code, words='no'):
    return urllib.error.HTTPError('u', code, 'x', {}, io.BytesIO(json.dumps({'error': {'message': words}}).encode()))


def turns(*replies):
    """The replies in turn: an exception, a reply, or None for a good one. The last one stays."""
    return lambda body, n: replies[min(n, len(replies)) - 1] or stop(body, cost=0.02)


def bad(**kw):
    return stop({'messages': [{}, {'content': []}]}, **{'cost': 0.3, 'text': BAD, **kw})


def run_of(R):
    return load(R / 'run.json')


def rows_of(R):
    path = R / 'attempts.json'
    return load(path) if path.exists() else []


def amounts(R):
    return [(r['attempt'], r['cost_usd'], r.get('worst_usd')) for r in rows_of(R)]


# ------------------------------------------------------------------ the second try brings the answer
def test_a_request_that_never_went_out_is_sent_again_at_no_cost(small, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    calls, code = live(small, R, monkeypatch, '--book-max-usd', 0.8, reply=turns(UNSENT, None))
    assert code is None and len(calls) == 2 and calls[0] == calls[1]
    run = run_of(R)
    assert rows_of(R) == [] and 'charge_not_known' not in run and 'error' not in run
    assert run['usage']['cost_usd'] == 0.02 == costs.book_spent(str(R))
    assert [t['outcome'] for t in run['first_request']['tries']] == ['unsent', 'done']


@pytest.mark.parametrize('fails', LOST, ids=lambda e: type(e).__name__)
def test_a_request_without_a_reply_is_sent_again_and_counted(small, tmp_path, monkeypatch, fails):
    R = tmp_path / 'r'
    calls, code = live(small, R, monkeypatch, reply=turns(fails, None))
    assert code is None and len(calls) == 2
    run, (row,) = run_of(R), rows_of(R)
    worst = run['estimate']['worst_case_total_usd']
    assert amounts(R) == [(1, None, worst)] and row['stopped'] and 'any charge is not known' in row['note']
    assert run['usage']['cost_usd'] == 0.02 and 'charge_not_known' not in run
    assert costs.book_spent(str(R)) == pytest.approx(worst + 0.02)


@pytest.mark.parametrize('text', [BAD, 'I am sorry.', '', '```json\n[1]\n```', '[' * 100000 + '{}'])
def test_an_answer_that_cannot_be_read_is_asked_for_again(small, tmp_path, monkeypatch, text):
    R, ledger = tmp_path / 'r', tmp_path / 'ledger.jsonl'
    if text.startswith('[['):
        text = '{"a": ' + text  # nested deeper than the reader goes
    calls, code = live(small, R, monkeypatch, reply=turns(bad(text=text), None), ledger=ledger)
    assert code is None and len(calls) == 2
    (row,) = rows_of(R)
    assert amounts(R) == [(1, 0.3, None)] and 'stopped' not in row and row['finish_reason'] == 'stop'
    assert run_of(R)['usage']['cost_usd'] == 0.02 and load(R / 'response.json')['usage']['cost'] == 0.02
    assert 'parse_error' not in run_of(R)
    assert [json.loads(line)['attempt'] for line in ledger.read_text().splitlines()] == [1, 2]
    assert costs.book_spent(str(R)) == pytest.approx(0.32)


def inside(code, cost=None, choices=None):
    """An error that OpenRouter sends inside a normal response."""
    return {
        'error': {'code': code, 'message': 'busy'},
        **({'choices': choices} if choices else {}),
        **({'usage': {'cost': cost}} if cost else {}),
    }


HALF = [
    {'message': {'content': 'so far'}, 'finish_reason': 'error'}
]  # a provider that failed in the middle of its answer
BUSY = [
    (lambda: refused(429), 429, 60),
    (lambda: refused(500), 500, 20),
    (lambda: refused(503), 503, 20),
    (lambda: inside(429), 429, 60),
    (lambda: inside('502'), 502, 20),
]


@pytest.mark.parametrize('busy, code, wait', BUSY, ids=['429', '500', '503', '429 inside', '502 inside'])
def test_a_request_turned_down_for_now_is_sent_again_at_no_cost(small, tmp_path, monkeypatch, busy, code, wait):
    """After the same pause as the later requests. The limit holds one try, which is enough: the refused one cost nothing."""
    worst = run_of_estimate(small, tmp_path / 'e', monkeypatch)['worst']
    R, waits, pause = tmp_path / 'r', [], firstrequest.aisend.pause

    def noted(code_given):
        waits.append(pause(code_given))
        return waits[-1]

    monkeypatch.setattr(firstrequest.aisend, 'pause', noted)
    calls, said = live(small, R, monkeypatch, '--book-max-usd', worst + 0.0002, reply=turns(busy(), None))
    assert said is None and len(calls) == 2 and calls[0] == calls[1]
    run = run_of(R)
    first, second = run['first_request']['tries']
    assert (
        (first['code'], second['outcome']) == (code, 'done') and str(code) in first['why'] and 'cost_usd' not in first
    )
    assert rows_of(R) == [] and 'charge_not_known' not in run and 'error' not in run
    assert costs.book_spent(str(R)) == run['usage']['cost_usd'] == 0.02
    assert waits == [wait]


@pytest.mark.parametrize('code, hint', [(429, 'OpenRouter error 429'), (503, 'OpenRouter error 503')])
def test_a_request_turned_down_twice_stops_the_run_at_no_cost(small, tmp_path, monkeypatch, code, hint):
    R = tmp_path / 'r'
    calls, said = live(small, R, monkeypatch, reply=lambda body, n: refused(code))
    assert len(calls) == 2 and hint in said and 'first try' not in said
    assert rows_of(R) == [] and 'charge_not_known' not in run_of(R) and costs.book_spent(str(R)) == 0


@pytest.mark.parametrize('over, sends', [(-0.0002, 1), (0.31, 2)])
@pytest.mark.parametrize('choices', [None, HALF], ids=['no answer', 'half an answer'])
def test_an_error_with_a_cost_needs_room_for_both(small, tmp_path, monkeypatch, over, sends, choices):
    worst = run_of_estimate(small, tmp_path / 'e', monkeypatch)['worst']
    R = tmp_path / 'r'
    first = inside(503, cost=0.3, choices=choices)
    limit = 2 * worst + over
    calls, _ = live(small, R, monkeypatch, '--book-max-usd', limit, reply=turns(first, None))
    assert len(calls) == sends
    if sends == 2:
        assert amounts(R) == [(1, 0.3, None)] and costs.book_spent(str(R)) == pytest.approx(0.32)


def test_the_estimate_says_that_a_request_can_be_sent_twice(small, tmp_path, monkeypatch, capsys):
    live(small, tmp_path / 'r', monkeypatch, '--dry-run')
    said = capsys.readouterr().out
    assert said.count(firstrequest.TWICE_NOTE) == 1
    assert said.index('Max Estimated Cost') < said.index(firstrequest.TWICE_NOTE)


@pytest.mark.parametrize('choices', [[], None, ['x'], [{}], [{'message': None}]])
@pytest.mark.parametrize('cost', [0.3, None])
def test_a_reply_without_its_answer_is_asked_for_again(small, tmp_path, monkeypatch, choices, cost):
    R = tmp_path / 'r'
    broken = {'choices': choices, 'usage': {'cost': cost} if cost else {}}
    calls, code = live(small, R, monkeypatch, reply=turns(broken, None))
    assert code is None and len(calls) == 2
    worst = run_of(R)['estimate']['worst_case_total_usd']
    assert amounts(R) == [(1, 0.3, None) if cost else (1, None, worst)]


def test_the_later_requests_count_the_first_try(book, tmp_path, monkeypatch):
    """The figure request's own second try no longer fits after a lost first try, and does without one."""

    def reply(first):
        def f(body, n):
            if n == 1 and first:
                return first
            return stop(body, cost=0.3, finish='length', text=BAD) if body['max_tokens'] == 32000 else stop(body)

        return f

    base = run_of_estimate(book[1], tmp_path / 'e', monkeypatch)
    limit = base['worst'] + base['total'] + 0.01
    lost, _ = live(book[1], tmp_path / 'a', monkeypatch, '--book-max-usd', limit, reply=reply(TimeoutError()))
    kept, _ = live(book[1], tmp_path / 'b', monkeypatch, '--book-max-usd', limit, reply=reply(None))
    assert [json.loads(c)['max_tokens'] for c in lost] == [48000, 48000, 32000]
    assert [json.loads(c)['max_tokens'] for c in kept] == [48000, 32000, 64000]


def run_of_estimate(A, R, monkeypatch):
    live(A, R, monkeypatch, '--dry-run')
    estimate = run_of(R)['estimate']
    passes = estimate.get('passes') or [{'worst_case_usd': estimate['worst_case_total_usd']}]
    return {'worst': passes[0]['worst_case_usd'], 'total': estimate['worst_case_total_usd']}


# ------------------------------------------------------------------ both tries fail
def test_two_lost_tries_stop_the_run_and_both_count(small, book, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    shutil.copytree(small, R / '_audit')
    calls, code = live(small, R, monkeypatch, reply=turns(TimeoutError()))
    run = run_of(R)
    worst = run['estimate']['worst_case_total_usd']
    assert len(calls) == 2 and 'no usable reply' in code and 'whether the first try was charged' in code
    assert amounts(R) == [(1, None, worst)] and run['charge_not_known']['worst_usd'] == worst
    assert run['error']['code'] == 'timeout'
    for _ in range(2):  # the next command logs the second one; one more adds nothing
        run_api(book[0], R, ESTIMATE=1)
        assert [(r['cost_usd'], r['worst_usd']) for r in rows_of(R)] == [(None, worst)] * 2
        assert run_of(R)['estimate']['spent_before_usd'] == pytest.approx(2 * worst)


def test_two_unsent_tries_cost_nothing(small, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    calls, code = live(small, R, monkeypatch, reply=turns(UNSENT))
    assert len(calls) == 2 and 'Nothing was charged' in code
    assert rows_of(R) == [] and run_of(R)['error']['code'] == 'network' and costs.book_spent(str(R)) == 0


def test_two_unreadable_answers_are_both_paid_for(small, book, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    shutil.copytree(small, R / '_audit')
    calls, code = live(small, R, monkeypatch, reply=turns(bad(), bad(cost=0.2)))
    assert len(calls) == 2 and 'could not parse a JSON work order' in code and 'The first try cost $0.3000' in code
    assert amounts(R) == [(1, 0.3, None)] and run_of(R)['usage']['cost_usd'] == 0.2
    assert load(R / 'response.json')['usage']['cost'] == 0.2
    run_api(book[0], R, ESTIMATE=1)  # it still can't be read: its cost is logged, once
    assert [r['cost_usd'] for r in rows_of(R)] == [0.3, 0.2]
    assert run_of(R)['estimate']['spent_before_usd'] == 0.5


@pytest.mark.parametrize('second', [TimeoutError(), UNSENT, refused(429), refused(500)], ids=lambda e: type(e).__name__)
def test_a_paid_answer_stays_when_the_second_try_brings_none(small, tmp_path, monkeypatch, second):
    R = tmp_path / 'r'
    calls, code = live(small, R, monkeypatch, reply=turns(bad(), second))
    run, worst = run_of(R), run_of(R)['estimate']['worst_case_total_usd']
    assert len(calls) == 2 and 'could not parse a JSON work order' in code
    assert run['usage']['cost_usd'] == 0.3 and load(R / 'response.json')['usage']['cost'] == 0.3
    assert 'error' not in run and 'charge_not_known' not in run and run['finish_reason'] == 'stop'
    lost = isinstance(second, TimeoutError)
    assert amounts(R) == ([(2, None, worst)] if lost else [])
    assert costs.book_spent(str(R)) == pytest.approx(0.3 + (worst if lost else 0))


def test_a_paid_answer_that_a_later_reader_can_read_is_used_at_no_cost(small, book, tmp_path, monkeypatch):
    """run_api.sh reads response.json again: here the answer that was kept is whole on disk, as with a reader that has improved."""
    R = tmp_path / 'r'
    shutil.copytree(small, R / '_audit')
    live(small, R, monkeypatch, reply=turns(bad(), TimeoutError()))
    kept = load(R / 'response.json')
    kept['choices'][0]['message']['content'] = '```json\n{"alt": []}\n```'
    (R / 'response.json').write_text(json.dumps(kept))
    before = costs.book_spent(str(R))
    said = run_api(book[0], R, ESTIMATE=1).stdout
    assert 'reading it again (no cost)' in said and (R / 'workorder.json').exists(), said
    assert run_of(R)['usage']['cost_usd'] == 0.3 and costs.book_spent(str(R)) == before


@pytest.mark.parametrize('first', [TimeoutError(), bad()], ids=['lost', 'unreadable'])
def test_the_record_has_both_tries_once(small, book, tmp_path, monkeypatch, first):
    """The rest of the run, on this folder's own reply, up to record.json."""
    R = tmp_path / 'r'
    shutil.copytree(small, R / '_audit')
    live(small, R, monkeypatch, reply=turns(first, None))
    tries, worst = run_of(R)['first_request'], run_of(R)['estimate']['worst_case_total_usd']
    done = run_api(book[0], R)
    record = load(R / 'record.json')
    (row,) = record['earlier_attempts']
    paid = 0.3 if isinstance(first, dict) else 0
    assert (row['attempt'], row['cost_usd'], row.get('worst_usd')) == (1, paid or None, None if paid else worst), done
    assert record['cost_total_usd'] == pytest.approx(paid + 0.02) and record['run']['usage']['cost_usd'] == 0.02
    assert record['run']['first_request'] == tries and tries['attempt'] == 2
    assert costs.actual(str(R))['usd'] == pytest.approx(paid + 0.02)


# ------------------------------------------------------------------ when it is not sent again
@pytest.mark.parametrize('fails', [TimeoutError(), bad()], ids=['lost', 'unreadable'])
@pytest.mark.parametrize('over, sends', [(-0.0002, 1), (0.0002, 2)])
def test_the_limit_for_the_pdf_has_to_hold_both_tries(small, tmp_path, monkeypatch, fails, over, sends):
    worst = run_of_estimate(small, tmp_path / 'e', monkeypatch)['worst']
    R = tmp_path / 'r'
    calls, _ = live(small, R, monkeypatch, '--book-max-usd', 2 * worst + over, reply=turns(fails, None))
    assert len(calls) == sends and ('first_request' in run_of(R)) == (sends == 2)
    if sends == 1:
        assert rows_of(R) == []  # logged by the next command, as before


@pytest.mark.parametrize('spent, sends', [(0.0, 2), (0.5, 1)])
def test_what_was_spent_before_counts(small, tmp_path, monkeypatch, spent, sends):
    worst = run_of_estimate(small, tmp_path / 'e', monkeypatch)['worst']
    R = tmp_path / 'r'
    R.mkdir()
    (R / 'attempts.json').write_text(json.dumps([{'cost_usd': spent / 2}, {'worst_usd': spent / 2}]))
    limit = 2 * worst + 0.4
    calls, _ = live(small, R, monkeypatch, '--book-max-usd', limit, reply=turns(TimeoutError(), None))
    assert len(calls) == sends


@pytest.mark.parametrize('code', [400, 401, 402, 403, 404])
def test_a_refused_request_is_not_sent_again(small, tmp_path, monkeypatch, code):
    R = tmp_path / 'r'
    calls, said = live(small, R, monkeypatch, reply=turns(refused(code), None))
    assert len(calls) == 1 and f'OpenRouter error {code}' in said
    assert rows_of(R) == [] and 'charge_not_known' not in run_of(R) and 'first_request' not in run_of(R)


@pytest.mark.parametrize(
    'answer',
    [
        {'error': {'code': 402, 'message': 'no credit'}},
        bad(finish='length'),
        bad(finish='content_filter'),
        bad(finish='error'),
    ],
    ids=['error', 'length', 'content_filter', 'failed'],
)
def test_an_error_or_a_cut_off_answer_is_not_asked_for_again(small, tmp_path, monkeypatch, answer):
    calls, code = live(small, tmp_path / 'r', monkeypatch, reply=turns(answer, None))
    assert len(calls) == 1 and code


def test_a_refused_second_try_ends_it(small, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    calls, code = live(small, R, monkeypatch, reply=turns(TimeoutError(), refused(401)))
    assert len(calls) == 2 and 'OpenRouter error 401' in code and 'whether the first try was charged' in code
    assert len(rows_of(R)) == 1 and 'charge_not_known' not in run_of(R)


def test_a_run_that_needs_one_try_has_no_new_record(small, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    calls, code = live(small, R, monkeypatch)
    assert code is None and len(calls) == 1 and 'first_request' not in run_of(R) and rows_of(R) == []


# ------------------------------------------------------------------ a stop in between
@pytest.mark.parametrize('first, spent', [(TimeoutError(), None), (bad(), 0.3)], ids=['lost', 'unreadable'])
@pytest.mark.parametrize('when', ['during the pause', 'during the second try'])
def test_a_stop_between_the_tries_counts_each_charge_once(small, book, tmp_path, monkeypatch, first, spent, when):
    R = tmp_path / 'r'
    shutil.copytree(small, R / '_audit')

    def stopped(*_):
        raise KeyboardInterrupt

    if when == 'during the pause':
        monkeypatch.setattr(firstrequest.aisend, 'pause', stopped)
    with pytest.raises(KeyboardInterrupt):
        live(small, R, monkeypatch, reply=lambda b, n: first if n == 1 else stopped())
    worst = run_of(R)['estimate']['worst_case_total_usd']
    want = [(spent, None if spent else worst)] + ([(None, worst)] if when == 'during the second try' else [])
    for _ in range(2):
        run_api(book[0], R, ESTIMATE=1)
        assert [(r['cost_usd'], r.get('worst_usd')) for r in rows_of(R)] == want


@pytest.mark.parametrize('write', [1, 2, 3, 4, 5, 6, 7, 8])
@pytest.mark.parametrize('first', [TimeoutError(), bad()], ids=['lost', 'unreadable'])
def test_a_stop_at_any_write_counts_each_charge_once(small, book, tmp_path, monkeypatch, first, write):
    """The run stops right after each file it writes. The next command finds each charge once: never one lost, never one twice."""
    R = tmp_path / 'r'
    shutil.copytree(small, R / '_audit')
    real, done, sent = firstrequest.resumepass.write_atomic, [], []

    def stops(path, text):
        real(path, text)
        done.append(path)
        if len(done) == write:
            raise KeyboardInterrupt

    def reply(body, n):
        sent.append(n)
        return first if n == 1 else TimeoutError()

    with monkeypatch.context() as m:
        m.setattr(firstrequest.resumepass, 'write_atomic', stops)
        try:
            live(small, R, monkeypatch, reply=reply)
        except KeyboardInterrupt:
            pass
    worst = run_of(R)['estimate']['worst_case_total_usd']
    run_api(book[0], R, ESTIMATE=1)
    spent = run_of(R)['estimate'].get('spent_before_usd') or 0
    one = 0.3 if isinstance(first, dict) else worst
    least = {0: 0, 1: one, 2: one + worst}[len(sent)]
    # stopped just before a try went out, its worst case counts too: run.json can't tell
    assert spent in (pytest.approx(least), pytest.approx(least + worst if len(sent) < 2 else least))


# ------------------------------------------------------------------ the parts
def test_the_costs_of_both_tries_reach_the_history(small, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(costhistory, 'append', seen.append)
    live(small, tmp_path / 'r', monkeypatch, reply=turns(bad(), None))
    assert [(x['attempt'], x['output']) for x in seen] == [(1, 100), (2, 100)]


def test_the_last_block_of_an_answer_counts():
    read = firstrequest.read_order
    two = '```json\n{"a": 1, "b": 1}\n```\nCorrection:\n```json\n{"a": 2, "b": 1}\n```'
    order, error, blocks = read(two)
    assert (order, error) == ({'a': 2, 'b': 1}, None)
    assert blocks == {
        'count': 2,
        'used': 2,
        'readable': [True, True],
        'model_text_before_last': 'Correction:',
        'keys_changed_from_previous': ['a'],
    }
    assert read('```json\n{"a": 1}\n```\n```json\n{"a": [\n```')[0] is None  # never the earlier one in its place
    assert read('```json\n{"a": 1}\n```\n```json\n{"a": 2}')[0] == {'a': 2}  # the last block left unclosed
    assert read('so: {"a": 3} there')[::2] == ({'a': 3}, None)
    assert read('nothing')[:2] == (None, 'no JSON object in the reply')
