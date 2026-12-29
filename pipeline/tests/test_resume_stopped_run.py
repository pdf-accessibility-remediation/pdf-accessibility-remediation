"""test_resume_stopped_run.py: a paid run that stopped partway goes on from the answers it had received (lib/resumepass.py, decide.py).

    python -m pytest tests/test_resume_stopped_run.py -q

A stop here is an error raised in place of one request's answer. run_api.sh's own log_attempt then logs the cost and keeps the answers, as before a
restart, and decide.py runs again in the same folder: only the missing requests may go out, each the very one an undisturbed run sends, every known
charge counts once, and the work order is the undisturbed run's. When a kept answer doesn't fit, nothing is sent before an estimate has shown it.
Synthetic books only, a stand-in for the AI and a dummy key: nothing is sent.
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest
from test_decide_allowance import live, load, stop
from test_figure_requests_run import HERE, book, decide, env, run_api  # noqa: F401  (book is a fixture)
from test_more_requests import answers, heads, listed, table_audit, tables_of

sys.path.insert(0, HERE)
from lib import costs as C, morepasses as M, replies, resumepass  # noqa: E402

# the part run_api.sh runs before it starts again
LOG = re.search(
    r"^log_attempt\(\).*?<<'PY2'\n(.*?)\nPY2$",
    open(os.path.join(HERE, 'run_api.sh'), encoding='utf-8').read(),
    re.M | re.S,
).group(1)
CUT = {
    'choices': [{'message': {'content': '{"tables": ['}, 'finish_reason': 'length'}],
    'usage': {'prompt_tokens': 1000, 'completion_tokens': 32000, 'cost': 0.3},
}
EMPTY_CUT = {**CUT, 'choices': [{'message': {'content': ''}, 'finish_reason': 'length'}]}


@pytest.fixture(autouse=True)
def in_turn(monkeypatch):
    """The requests go out in their order, so a stop is always at the same place."""
    monkeypatch.setenv('AI_PARALLEL', '1')
    monkeypatch.setitem(M.MOST, 'tables', 80)


def log(R):
    return subprocess.run(
        [sys.executable, '-c', LOG, str(R)], cwd=HERE, env=env(PYTHONPATH=HERE), capture_output=True, text=True
    )


def logged(R):
    done = log(R)
    assert done.returncode == 0, done.stderr
    return done.stdout


def stopping(reply, at):
    """reply, except that the at-th request of this start never gets an answer: the run stops there."""
    return lambda body, n: RuntimeError('the run was stopped') if n == at else reply(body, n)


def interrupted(A, R, monkeypatch, at, first=heads, more=heads):
    """A run that stops at its at-th request."""
    with pytest.raises(RuntimeError):
        live(A, R, monkeypatch, reply=stopping(answers(first, more), at))
    assert load(R / 'run.json')['figure_passes']['state'] == 'calling'


def stopped(A, R, monkeypatch, at, first=heads, more=heads):
    """The same, logged as run_api.sh does it."""
    interrupted(A, R, monkeypatch, at, first, more)
    logged(R)


def later(reply):
    """The stand-in for a start that sends no first request: every request is a later one."""
    return lambda body, n: reply(body, n + 1)


def nothing(body, n):
    pytest.fail('a request was sent')


def shown(A, R, monkeypatch, *args):
    """The estimate that run_api.sh always makes before it sends anything."""
    calls, code = live(A, R, monkeypatch, '--dry-run', *args, reply=nothing)
    assert not code and calls == []


def go_on(A, R, monkeypatch, *args, first=heads, more=heads):
    """The next start, which has the first answer already. Returns the requests it sent."""
    calls, code = live(A, R, monkeypatch, *args, reply=later(answers(first, more)))
    assert code is None, code
    return plain(calls)


def undisturbed(A, tmp_path, monkeypatch, first=heads, more=heads):
    calls, code = live(A, tmp_path / 'whole', monkeypatch, reply=answers(first, more))
    assert code is None
    return plain(calls), tmp_path / 'whole'


def decided(R):
    return {key: value for key, value in load(R / 'workorder.json').items() if key != 'notes'}


def plain(calls):
    return [json.loads(call) for call in calls]


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def kept(R, number=1):
    return load(R / f'stopped-{number}.txt.meta.json')['resume']['requests']


def states(R, number=1):
    return {request: row['state'] for request, row in kept(R, number).items()}


# ------------------------------------------------------------------ only what is missing is sent
@pytest.mark.parametrize('at,left', [(2, 3), (3, 2), (4, 1)])
def test_only_the_missing_requests_are_sent_and_the_work_order_is_the_same(
    book, tmp_path, monkeypatch, capsys, at, left
):
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch)
    assert len(every) == 4
    stopped(A, R, monkeypatch, at)
    capsys.readouterr()
    assert go_on(A, R, monkeypatch) == every[-left:] and decided(R) == decided(whole)
    run, said, had = load(R / 'run.json'), capsys.readouterr().out, 4 - left
    assert (
        f'going on from the stopped run: {had} of its 4 answers {"is" if had == 1 else "are"} used again at no cost (stopped-1.txt), '
        f'and only the {left} missing request'
    ) in said
    assert '1 request got no answer when the run stopped: the charge is not known' in said
    assert run['figure_passes']['state'] == 'merged' and 'resume' not in run and 'resume_refused' not in run
    assert run['resumed']['answers'] == ['1', '2', '3'][:had] and run['resumed']['sent'] == ['2', '3', '4'][-left:]
    assert run['more_passes']['tables'] == load(whole / 'run.json')['more_passes']['tables']


def test_every_known_charge_counts_once_and_the_one_in_flight_at_its_most(book, tmp_path, monkeypatch):
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    _, whole = undisturbed(A, tmp_path, monkeypatch)
    usual = load(whole / 'run.json')['estimate']['passes'][3]['worst_case_usd']
    stopped(A, R, monkeypatch, 4)
    ledger = load(R / 'attempts.json')
    assert [(row['pass'], row['cost_usd']) for row in ledger] == [('1', 0.01), ('2', 0.01), ('3', 0.01), ('4', None)]
    assert ledger[3]['worst_usd'] == pytest.approx(usual, abs=1e-3) and len({row['id'] for row in ledger}) == 4
    go_on(A, R, monkeypatch)
    run, cost = load(R / 'run.json'), C.actual(str(R))
    assert (
        run['usage']['cost_usd'] == 0.01
        and cost['usd'] == pytest.approx(0.04)
        and cost['earlier_usd'] == pytest.approx(0.03)
    )
    assert cost['calls'] == 5  # four answers and the request that got none
    assert run['resumed'] == {
        'from': 'stopped-1.txt',
        'started': ledger[0]['started'],
        'cost_usd': 0.03,
        'answers': ['1', '2', '3'],
        'not_asked_again': [],
        'sent': ['4'],
    }
    estimate = run['estimate']
    assert (
        estimate['spent_before_usd'] == pytest.approx(0.03 + ledger[3]['worst_usd'], abs=1e-3)
        and estimate['requests'] == 1
    )
    assert [bool(row.get('answered')) for row in estimate['passes']] == [True, True, True, False]
    assert estimate['worst_case_total_usd'] == pytest.approx(usual, abs=1e-3)
    assert [(row['pass'], row['usage'].get('reused')) for row in run['passes']] == [
        (n, 'stopped-1.txt') for n in '123'
    ] + [('4', None)]


def test_a_run_can_stop_twice(book, tmp_path, monkeypatch):
    """The third start uses the answers of both, each with the cost it had in its own run; two starts in the same second don't mix them up."""
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch)
    stopped(A, R, monkeypatch, 3)  # the first two answers were there
    with pytest.raises(RuntimeError):  # the third came, the fourth didn't
        live(A, R, monkeypatch, reply=stopping(later(answers(heads, heads)), 2))
    run = load(R / 'run.json')
    run['started'] = load(R / 'attempts.json')[0]['started']
    write(R / 'run.json', run)
    logged(R)
    ledger = load(R / 'attempts.json')
    assert sum(row['cost_usd'] or 0 for row in ledger) == pytest.approx(0.03) and len(ledger) == 7
    assert states(R, 2) == {'1': 'complete', '2': 'complete', '3': 'complete', '4': 'unknown'}
    assert [kept(R, 2)[n]['attempts'] == kept(R, 1)[n]['attempts'] for n in '123'] == [True, True, False]
    assert go_on(A, R, monkeypatch) == every[-1:] and decided(R) == decided(whole)
    run, cost = load(R / 'run.json'), C.actual(str(R))
    assert run['resumed']['from'] == 'stopped-2.txt' and run['resumed']['cost_usd'] == 0.03
    assert cost['usd'] == pytest.approx(0.04) and cost['calls'] == 6  # four answers and two requests that got none


def test_figure_requests_are_resumed_too(book, tmp_path, monkeypatch):
    A, R = table_audit(book, tmp_path, 150, figures=130), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch)
    assert len(every) == 3
    stopped(A, R, monkeypatch, 3)  # the figure request was answered
    assert (
        go_on(A, R, monkeypatch) == every[-1:]
        and decided(R) == decided(whole)
        and len(load(R / 'workorder.json')['alt']) == 30
    )
    row = load(R / 'passes.json')['passes'][0]
    assert row['call'] == load(R / 'stopped-1.txt.passes.json')['passes'][0]['call'] and row['outcome'] == 'done'


@pytest.mark.parametrize('at', [3, 4])
def test_the_table_request_that_goes_first_is_used_for_the_others_examples(book, tmp_path, monkeypatch, at):
    """Without a table decision in the first answer, one additional request goes first and its decisions are the others' examples: also when its answer was kept."""
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch, first=None)
    stopped(A, R, monkeypatch, at, first=None)
    sent = go_on(A, R, monkeypatch, first=None)
    assert (
        len(every) == 4
        and sent == every[at - 1 :]
        and 'examples' in json.dumps(sent[-1])
        and decided(R) == decided(whole)
    )


def test_with_every_answer_there_nothing_is_sent_and_no_limit_or_key_is_needed(book, tmp_path, monkeypatch):
    """Stopped after the last answer, before the work order was written."""
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    _, whole = undisturbed(A, tmp_path, monkeypatch)

    def broken(*args, **kwargs):
        raise RuntimeError('the run was stopped')

    with monkeypatch.context() as patch:
        patch.setattr(M, 'merge', broken)
        with pytest.raises(RuntimeError):
            live(A, R, patch, reply=answers(heads, heads))
    logged(R)
    calls, code = live(A, R, monkeypatch, '--book-max-usd', '0.01', reply=nothing)
    assert code is None and calls == [] and decided(R) == decided(whole)
    run, cost = load(R / 'run.json'), C.actual(str(R))
    assert (
        run['estimate']['requests'] == 0
        and run['usage']['cost_usd'] == 0
        and cost['usd'] == pytest.approx(0.03)
        and cost['calls'] == 3
    )


# ------------------------------------------------------------------ complete, exhausted, unknown, pending
@pytest.mark.parametrize('answer', [CUT, EMPTY_CUT], ids=['cut off', 'cut off with no text'])
def test_an_answer_that_stayed_unusable_is_not_paid_for_a_third_time(book, tmp_path, monkeypatch, capsys, answer):
    """Also after the run has stopped again: the state goes along with the kept answers."""
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    interrupted(A, R, monkeypatch, 4, more=lambda x, k: answer)  # request 2 and its second try were cut off
    logged(R)
    assert (
        states(R) == {'1': 'complete', '2': 'exhausted', '3': 'unknown', '4': 'pending'}
        and kept(R)['2']['cost_usd'] == 0.6
    )
    with pytest.raises(RuntimeError):
        live(A, R, monkeypatch, reply=stopping(later(answers(heads, heads)), 2))
    logged(R)
    assert states(R, 2) == {'1': 'complete', '2': 'exhausted', '3': 'complete', '4': 'unknown'}
    capsys.readouterr()
    assert len(go_on(A, R, monkeypatch)) == 1 and len(tables_of(R)) == 260
    said = capsys.readouterr().out
    assert (
        '2 of its 4 answers are used again' in said
        and '1 request was asked twice with no usable answer: it is not asked again' in said
    )
    assert [(row['what'], row['why']) for row in listed(R)] == [('Headers for 80 tables', M.WHY['failed'])]


@pytest.mark.parametrize(
    'more',
    [lambda x, k: TimeoutError('timed out'), lambda x, k: TimeoutError('timed out') if k else CUT],
    ids=['no answer twice', 'cut off, then no answer to the second try'],
)
def test_a_request_whose_last_try_got_no_answer_is_sent_again_and_counts_at_its_most(book, tmp_path, monkeypatch, more):
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch)
    interrupted(A, R, monkeypatch, 4, more=more)  # request 2, twice; then the stop
    logged(R)
    row, ledger = kept(R)['2'], {line['id']: line for line in load(R / 'attempts.json')}
    assert (
        row['state'] == 'unknown'
        and row['worst_usd'] > 0
        and ledger[row['attempts'][0]]['worst_usd'] == row['worst_usd']
    )
    assert go_on(A, R, monkeypatch) == every[-3:] and decided(R) == decided(whole)
    spent = sum((line.get('worst_usd') or 0) + (line['cost_usd'] or 0) for line in ledger.values())
    assert load(R / 'run.json')['estimate']['spent_before_usd'] == pytest.approx(spent, abs=1e-3)


ANSWERED, NO_CONNECTION = (
    {'finish_reason': 'stop', 'why': 'the reply could not be read'},
    {'error': {'code': 'network'}},
)
NO_REPLY = {'error': {'code': 'timeout'}, 'worst_usd': 0.4}


@pytest.mark.parametrize(
    'outcome,calls,flying,state',
    [
        ('done', [{'finish_reason': 'stop'}], False, 'complete'),
        ('failed', [ANSWERED], False, 'pending'),
        ('failed', [ANSWERED, ANSWERED], False, 'exhausted'),
        ('failed', [ANSWERED, NO_CONNECTION], False, 'pending'),
        ('failed', [NO_CONNECTION, NO_CONNECTION], False, 'pending'),
        ('failed', [ANSWERED, NO_REPLY], False, 'unknown'),
        ('failed', [ANSWERED], True, 'unknown'),
    ],
)
def test_one_paid_try_that_failed_is_not_taken_for_two(outcome, calls, flying, state):
    assert resumepass.request_state({'pass': '2', 'outcome': outcome, 'calls': calls}, flying) == state


def test_several_requests_in_flight_are_all_unknown_and_all_counted(book, tmp_path, monkeypatch):
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch)
    interrupted(A, R, monkeypatch, 4)
    run = load(R / 'run.json')
    run['passes'] = run['passes'][:1]  # as if 2, 3 and 4 had gone out together; 3 with its second try
    flights = [{'pass': '2', 'worst_usd': 0.5}, {'pass': '3', 'paid_usd': 0.3, 'worst_usd': 0.9, 'cut_off': True}]
    run['figure_passes'].update(in_flight=flights, stopped_in_flight=[{'pass': '4', 'worst_usd': 0.5, 'stopped': True}])
    write(R / 'run.json', run)
    logged(R)
    assert states(R) == {'1': 'complete', '2': 'unknown', '3': 'unknown', '4': 'unknown'}
    assert (kept(R)['3']['cost_usd'], kept(R)['3']['worst_usd'], len(kept(R)['3']['attempts'])) == (0.3, 0.9, 2)
    assert go_on(A, R, monkeypatch) == every[1:] and decided(R) == decided(whole)
    assert load(R / 'run.json')['estimate']['spent_before_usd'] == pytest.approx(0.01 + 0.5 + 0.3 + 0.9 + 0.5)


# ------------------------------------------------------------------ the limits
def test_the_limits_count_only_what_is_still_to_be_sent(book, tmp_path, monkeypatch):
    A, R, B = table_audit(book, tmp_path, 340), tmp_path / 'r', tmp_path / 'b'
    stopped(A, R, monkeypatch, 4)
    shutil.copytree(R, B)
    ledger = load(R / 'attempts.json')
    spent, one = sum(row.get('worst_usd') or row['cost_usd'] for row in ledger), ledger[3]['worst_usd']
    assert len(go_on(A, R, monkeypatch, '--book-max-usd', spent + one + 0.01)) == 1
    calls, code = live(A, B, monkeypatch, '--book-max-usd', spent + one - 0.01, reply=nothing)
    assert calls == [] and 'the 1 request of this PDF that is still missing could cost up to' in code


def test_the_estimate_shows_only_the_missing_requests(book, tmp_path, monkeypatch, capsys):
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    stopped(A, R, monkeypatch, 3)
    shown(A, R, monkeypatch)
    assert 'going on from the stopped run' in capsys.readouterr().out
    page, run = C.estimate(str(R)), load(R / 'run.json')['estimate']
    assert page['requests'] == run['requests'] == page['additional']['requests'] == 2
    assert (
        page['ceiling_usd'] == pytest.approx(run['worst_case_total_usd'], abs=1e-3)
        and page['spent_before_usd'] == run['spent_before_usd']
    )
    assert (R / 'stopped-1.txt').exists()


# ------------------------------------------------------------------ when the answers can't be used
def reseal(R, edit):
    """Changes the kept later answers and gives the files the hashes of the change: only the requests themselves can tell now."""
    path, meta = R / 'stopped-1.txt.passes.json', load(R / 'stopped-1.txt.meta.json')
    side = load(path)
    edit(side['more']['requests'])
    path.write_text(json.dumps(side), encoding='utf-8')
    meta['resume']['files']['later'] = resumepass.text_sha256(path.read_text(encoding='utf-8'))
    write(R / 'stopped-1.txt.meta.json', meta)


def edit_json(path, edit):
    value = load(path)
    edit(value)
    write(path, value)


def changed_data(A, R, monkeypatch):
    edit_json(
        A / 'digest.json', lambda digest: digest['tables'][0]['first_rows'].__setitem__(1, 'something | else | 1')
    )


def changed_pdf(A, R, monkeypatch):
    edit_json(R / 'stopped-1.txt.meta.json', lambda meta: meta['resume'].update(source='0' * 64))


def changed_first_answer(A, R, monkeypatch):
    path = R / 'stopped-1.txt'
    path.write_text(
        path.read_text(encoding='utf-8').replace('"header_rows": 1', '"header_rows": 2', 1), encoding='utf-8'
    )


def changed_second_answer(A, R, monkeypatch):
    path = R / 'stopped-1.txt.passes.json'
    text = path.read_text(encoding='utf-8')
    assert 'header_rows' in text
    path.write_text(text.replace('header_rows', 'header_cols', 1), encoding='utf-8')


def changed_with_no_files_record(A, R, monkeypatch):
    changed_first_answer(A, R, monkeypatch)
    edit_json(R / 'stopped-1.txt.meta.json', lambda meta: meta['resume'].pop('files'))


def resealed_first_answer(A, R, monkeypatch):
    """The files' SHA-256 are those of the change: only the answer's own can tell."""
    changed_first_answer(A, R, monkeypatch)
    now = resumepass.text_sha256((R / 'stopped-1.txt').read_text(encoding='utf-8'))
    edit_json(R / 'stopped-1.txt.meta.json', lambda meta: meta['resume']['files'].update(first=now))


def crossed_files(A, R, monkeypatch):
    edit_json(R / 'stopped-1.txt.passes.json', lambda side: side['more']['requests'].pop())


def broken_file(A, R, monkeypatch):
    (R / 'stopped-1.txt.meta.json').write_text('{')


def another_model(A, R, monkeypatch):
    edit_json(R / 'stopped-1.txt.meta.json', lambda meta: meta.update(model='anthropic/another'))


def no_ledger(A, R, monkeypatch):
    (R / 'attempts.json').write_text('[]')


def too_little_in_the_ledger(A, R, monkeypatch):
    """$0.01 for the first request is on record, and the $0.30 of the other isn't."""
    ledger = load(R / 'attempts.json')
    assert [row['cost_usd'] for row in ledger[:2]] == [0.01, 0.3]
    write(R / 'attempts.json', ledger[:1])


def less_than_was_paid(A, R, monkeypatch):
    edit_json(R / 'attempts.json', lambda ledger: ledger[1].update(cost_usd=0.01))


def only_a_free_reuse(A, R, monkeypatch):
    edit_json(
        R / 'attempts.json',
        lambda ledger: ledger[0].update(cost_usd=0, usage={'cost_usd': 0, 'reused': 'stopped-0.txt'}),
    )


ON_RECORD, FILES = 'their cost is not on record in this folder', 'its files were changed after they were kept'
ANOTHER_REQUEST = "the PDF's data, the settings or the instructions to the AI changed since"


@pytest.mark.parametrize(
    'change,why',
    [
        (changed_data, ANOTHER_REQUEST),
        (changed_pdf, 'the PDF changed since'),
        (changed_first_answer, FILES),
        (changed_with_no_files_record, FILES),
        (resealed_first_answer, 'the first answer is not the one that arrived'),
        (changed_second_answer, FILES),
        (crossed_files, FILES),
        (broken_file, 'its files could not be read'),
        (another_model, 'another AI model is chosen now'),
        (no_ledger, ON_RECORD),
        (too_little_in_the_ledger, ON_RECORD),
        (less_than_was_paid, ON_RECORD),
        (only_a_free_reuse, ON_RECORD),
    ],
)
def test_answers_that_do_not_fit_are_never_used_and_nothing_is_sent_before_an_estimate_shows_it(
    book, tmp_path, monkeypatch, capsys, change, why
):
    def dear(body, n):
        answer = answers(heads, heads)(body, n)
        return {**answer, 'usage': {**answer['usage'], 'cost': 0.3}} if n == 2 else answer

    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    with pytest.raises(RuntimeError):
        live(A, R, monkeypatch, reply=stopping(dear, 3))
    logged(R)
    change(A, R, monkeypatch)
    capsys.readouterr()
    calls, code = live(A, R, monkeypatch, reply=nothing)
    said = capsys.readouterr().out
    assert (
        f"the answers kept from the stopped run can't be used again, because {why}: every request is sent again" in said
    )
    assert (
        calls == []
        and code.startswith('nothing was sent')
        and 'would send 3 requests, which could cost up to $' in code
    )
    calls, code = live(A, R, monkeypatch, reply=answers(heads, heads))  # the estimate has been shown now
    assert code is None and len(calls) == 3 and 'resumed' not in load(R / 'run.json')


# ------------------------------------------------------------------ runs from when run.json recorded a temperature
OMITTED = 'omitted: OpenRouter lists this model as not accepting a temperature setting'  # as those runs recorded it


@pytest.mark.parametrize('recorded', [OMITTED, None], ids=['the reason why none was sent', 'nothing'])
def test_a_run_that_sent_no_temperature_goes_on_whatever_its_record_says(book, tmp_path, monkeypatch, recorded):
    """Also after a second stop. No new record names a temperature."""
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch)
    assert all('temperature' not in body for body in every)
    interrupted(A, R, monkeypatch, 3)
    if recorded:
        edit_json(R / 'run.json', lambda run: run.update(temperature=recorded))
    logged(R)
    assert load(R / 'stopped-1.txt.meta.json').get('temperature') == recorded
    with pytest.raises(RuntimeError):  # the third answer came, the fourth didn't
        live(A, R, monkeypatch, reply=stopping(later(answers(heads, heads)), 2))
    logged(R)
    assert states(R, 2) == {'1': 'complete', '2': 'complete', '3': 'complete', '4': 'unknown'}
    assert go_on(A, R, monkeypatch) == every[-1:] and decided(R) == decided(whole)
    assert 'temperature' not in load(R / 'run.json') and 'temperature' not in load(R / 'stopped-2.txt.meta.json')


@pytest.mark.parametrize('recorded', [0, OMITTED, None], ids=['as it was', 'relabelled', 'removed'])
def test_a_run_that_sent_a_temperature_is_not_gone_on_from(book, tmp_path, monkeypatch, capsys, recorded):
    """Its request was another one, and its SHA-256 says so, also when the recorded setting was changed since. The kept files stay as they are."""
    usual = resumepass.request_body
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    with monkeypatch.context() as patch:
        patch.setattr(resumepass, 'request_body', lambda *args: {**usual(*args), 'temperature': 0})
        interrupted(A, R, patch, 3)
    edit_json(R / 'run.json', lambda run: run.update(temperature=0))
    logged(R)
    meta = R / 'stopped-1.txt.meta.json'
    assert load(meta)['temperature'] == 0 and states(R) == {'1': 'complete', '2': 'complete', '3': 'unknown'}
    if recorded is None:
        edit_json(meta, lambda kept_: kept_.pop('temperature'))
    elif recorded:
        edit_json(meta, lambda kept_: kept_.update(temperature=recorded))
    before = meta.read_bytes()
    capsys.readouterr()
    calls, code = live(A, R, monkeypatch, reply=nothing)
    assert f'because {ANOTHER_REQUEST}: every request is sent again' in capsys.readouterr().out
    assert calls == [] and code.startswith('nothing was sent') and 'would send 3 requests' in code
    calls, code = live(A, R, monkeypatch, reply=answers(heads, heads))  # the estimate has been shown now
    assert code is None and len(calls) == 3 and all('temperature' not in body for body in plain(calls))
    assert meta.read_bytes() == before and 'temperature' not in load(R / 'run.json')


def test_an_answer_that_changed_before_it_was_kept_is_asked_for_again(book, tmp_path, monkeypatch, capsys):
    """run.json has the SHA-256 of each answer as it arrived."""
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch)
    interrupted(A, R, monkeypatch, 3)
    path = R / 'passes.json'
    path.write_text(path.read_text(encoding='utf-8').replace('header_rows', 'header_cols', 1), encoding='utf-8')
    logged(R)
    assert states(R) == {'1': 'complete', '2': 'pending', '3': 'unknown'}
    shown(A, R, monkeypatch)
    assert (
        "1 answer kept from the stopped run can't be used again, because its answer is not the one that arrived"
        in capsys.readouterr().out
    )
    assert go_on(A, R, monkeypatch) == every[1:] and decided(R) == decided(whole)


def test_a_first_answer_that_changed_before_it_was_kept_makes_the_others_unusable(book, tmp_path, monkeypatch, capsys):
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    interrupted(A, R, monkeypatch, 3)
    path = R / 'reply.txt'
    path.write_text(
        path.read_text(encoding='utf-8').replace('"header_rows": 1', '"header_rows": 2', 1), encoding='utf-8'
    )
    logged(R)
    shown(A, R, monkeypatch)
    assert (
        'because the first answer is not the one that arrived: every request is sent again' in capsys.readouterr().out
    )


def test_the_estimate_of_a_dry_run_is_enough(book, tmp_path, monkeypatch):
    """run_api.sh shows the estimate, asks, and starts: it is not stopped a second time."""
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    stopped(A, R, monkeypatch, 3)
    no_ledger(A, R, monkeypatch)
    shown(A, R, monkeypatch)
    calls, code = live(A, R, monkeypatch, reply=answers(heads, heads))
    assert code is None and len(calls) == 3


def test_one_changed_table_is_asked_again_and_the_others_are_not(book, tmp_path, monkeypatch, capsys):
    """The first answer never saw the tables of the additional requests, so a change there costs only the request that shows it."""
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    stopped(A, R, monkeypatch, 4)
    edit_json(
        A / 'digest.json',
        lambda digest: digest['tables_not_shown'][3]['first_rows'].__setitem__(1, 'something | else | 1'),
    )
    shown(A, R, monkeypatch)
    assert (
        "1 answer kept from the stopped run can't be used again, because what the AI would be asked changed since: it is asked for again"
        in capsys.readouterr().out
    )
    sent = go_on(A, R, monkeypatch)
    assert len(sent) == 2 and load(R / 'run.json')['resumed']['answers'] == ['1', '3']
    assert 'something | else | 1' in json.dumps(sent[0]) and len(tables_of(R)) == 340


@pytest.mark.parametrize(
    'changed,left', [(0, 3), (1, 2)], ids=['the request the others took their examples from', 'the next one']
)
def test_an_answer_to_a_request_with_other_examples_is_not_used(book, tmp_path, monkeypatch, capsys, changed, left):
    """The plan is the same, the request that would really be sent isn't: the examples in it come from other answers. It is found before anything
    is sent, the new estimate is shown, and the start after that sends that request and those whose examples came from it."""
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    every, whole = undisturbed(A, tmp_path, monkeypatch, first=None)
    stopped(A, R, monkeypatch, 4, first=None)  # 2 went first and 3 was sent with its decisions
    lead = next(number for number, row in kept(R).items() if number != '1' and not row['after'])
    assert kept(R)['3' if lead == '2' else '2']['after'] == lead
    order = [lead, *(number for number in ('2', '3') if number != lead)]
    edit_json(
        R / 'stopped-1.txt.meta.json', lambda meta: meta['resume']['requests'][order[changed]].update(body='0' * 64)
    )
    capsys.readouterr()
    calls, code = live(A, R, monkeypatch, reply=nothing)
    assert calls == [] and code.startswith('nothing was sent') and f'would send {left} requests' in code
    assert 'because it would be asked with other examples now' in capsys.readouterr().out and 'passes' not in load(
        R / 'run.json'
    )
    sent = go_on(A, R, monkeypatch, first=None)
    assert len(sent) == left and all(body in every for body in sent) and decided(R) == decided(whole)


def test_a_changed_lead_answer_makes_the_answers_written_with_it_unusable(book, tmp_path, monkeypatch):
    A, R = table_audit(book, tmp_path, 340), tmp_path / 'r'
    stopped(A, R, monkeypatch, 4, first=None)
    lead = next(number for number, row in kept(R).items() if number != '1' and not row['after'])

    def other_decisions(rows):
        row = next(row for row in rows if row['pass'] == lead)
        row['reply'] = row['reply'].replace('"header_rows": 1', '"header_rows": 2')

    reseal(R, other_decisions)
    calls, code = live(A, R, monkeypatch, reply=nothing)
    assert (
        calls == [] and code.startswith('nothing was sent') and 'would send 3 requests' in code
    )  # the changed answer itself, the one written with it, and the missing one


def test_answers_kept_before_the_requests_were_recorded_stay_for_reply_only(book, tmp_path, monkeypatch, capsys):
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    interrupted(A, R, monkeypatch, 3)
    edit_json(R / 'run.json', lambda run: run.pop('resume'))
    logged(R)
    capsys.readouterr()
    again = decide(A, tmp_path / 'again', '--response-file', R / 'stopped-1.txt')
    assert again.returncode == 0, again.stderr
    calls, code = live(A, R, monkeypatch, reply=answers(heads, heads))
    assert code is None and len(calls) == 3 and 'stopped run' not in capsys.readouterr().out


def test_a_saved_reply_is_read_as_before(book, tmp_path, monkeypatch):
    A, R, again = table_audit(book, tmp_path, 250), tmp_path / 'r', tmp_path / 'again'
    stopped(A, R, monkeypatch, 3)
    replayed = decide(A, again, '--response-file', R / 'stopped-1.txt')
    assert replayed.returncode == 0, replayed.stderr
    assert len(tables_of(again)) == 175 and not {'resumed', 'resume'} & set(load(again / 'run.json'))


def test_a_finished_resumed_run_replays_to_the_same_work_order(book, tmp_path, monkeypatch):
    A, R, again, reply = table_audit(book, tmp_path, 250), tmp_path / 'r', tmp_path / 'again', tmp_path / 'reply.txt'
    stopped(A, R, monkeypatch, 3)
    go_on(A, R, monkeypatch)
    run = load(R / 'run.json')
    shutil.copy(R / 'reply.txt', reply)
    shutil.copy(R / 'passes.json', tmp_path / 'reply.txt.passes.json')
    write(tmp_path / 'reply.txt.meta.json', {key: run[key] for key in ('model', 'figure_passes', 'more_passes')})
    replayed = decide(A, again, '--response-file', reply)
    assert replayed.returncode == 0, replayed.stderr
    assert load(again / 'workorder.json')['tables'] == load(R / 'workorder.json')['tables']


# ------------------------------------------------------------------ a stop while the answers are being kept
@pytest.mark.parametrize('at', [1, 2, 3, 4], ids=['the costs', 'the later answers', 'their record', 'the first answer'])
def test_a_write_that_fails_leaves_everything_for_the_next_start(book, tmp_path, monkeypatch, at):
    """Nothing may be removed then, no charge may be counted twice, and the answers are used once they are safe."""
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    interrupted(A, R, monkeypatch, 3)
    real, done = os.replace, []

    def failing(source, target):
        done.append(target)
        if len(done) == at:
            raise OSError('no space left')
        real(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(os, 'replace', failing)
        with pytest.raises(SystemExit) as stop_:
            replies.keep_stopped(str(R), load(R / 'run.json'))
    assert 'nothing was removed and nothing is sent' in str(stop_.value) and not (R / 'stopped-1.txt').exists()
    logged(R)
    ledger = load(R / 'attempts.json')
    assert [(row['pass'], row['cost_usd']) for row in ledger] == [('1', 0.01), ('2', 0.01), ('3', None)]
    assert not (R / 'stopped-2.txt').exists() and len(go_on(A, R, monkeypatch)) == 1


def test_a_stop_before_the_cleanup_counts_and_keeps_nothing_twice(book, tmp_path, monkeypatch):
    """run_api.sh adds the costs and keeps the answers, and is stopped before it removes run.json: the next start does both again."""
    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    interrupted(A, R, monkeypatch, 3)
    before = {name: (R / name).read_bytes() for name in ('run.json', 'passes.json')}
    logged(R)
    ledger = load(R / 'attempts.json')
    for name, content in before.items():
        (R / name).write_bytes(content)
    logged(R)
    assert (
        load(R / 'attempts.json') == ledger
        and not (R / 'stopped-2.txt').exists()
        and len(go_on(A, R, monkeypatch)) == 1
    )


def test_a_cost_that_changed_before_the_cleanup_stops_it(book, tmp_path, monkeypatch):
    """$0.30 was paid for request 2 and attempts.json says $0.01 now: nothing is archived with either amount, removed or sent."""

    def dear(body, n):
        answer = answers(heads, heads)(body, n)
        return {**answer, 'usage': {**answer['usage'], 'cost': 0.3}} if n == 2 else answer

    A, R = table_audit(book, tmp_path, 250), tmp_path / 'r'
    with pytest.raises(RuntimeError):
        live(A, R, monkeypatch, reply=stopping(dear, 3))
    before = {name: (R / name).read_bytes() for name in ('run.json', 'passes.json')}
    logged(R)
    for name, content in before.items():
        (R / name).write_bytes(content)
    less_than_was_paid(A, R, monkeypatch)
    was = {path.name: path.read_bytes() for path in R.iterdir() if path.is_file()}
    done = log(R)
    assert (
        done.returncode != 0
        and 'nothing was removed and nothing is sent' in done.stderr
        and 'different costs for request 2' in done.stderr
    )
    assert {path.name: path.read_bytes() for path in R.iterdir() if path.is_file()} == was
    edit_json(R / 'attempts.json', lambda ledger: ledger[1].update(cost_usd=0.3))  # put right, it goes on
    logged(R)
    assert kept(R)['2']['cost_usd'] == 0.3 and len(go_on(A, R, monkeypatch)) == 1


@pytest.mark.parametrize(
    'change,fits',
    [
        ({}, True),
        ({'cost_usd': 0.3 + 1e-9}, True),
        ({'cost_usd': 0.01}, False),
        ({'cost_usd': None}, False),
        ({'pass': '3'}, False),
        ({'worst_usd': 0.4}, False),
        ({'worst_usd': 0}, False),
        ({'id': 'a#7'}, False),
        ({'id': 'b#2', 'cost_usd': 0.01}, True),
    ],
)
def test_every_row_the_run_has_already_is_compared(change, fits):
    mine = {'id': 'a#2', 'pass': '2', 'cost_usd': 0.3}
    if fits:
        assert resumepass.check_logged([{**mine, **change}], [mine], 'a') is None
        return
    with pytest.raises(ValueError):
        resumepass.check_logged([{**mine, **change}], [mine], 'a')


def test_a_charge_that_is_in_the_ledger_twice_stops_too():
    mine = {'id': 'a#2', 'pass': '2', 'cost_usd': 0.3}
    with pytest.raises(ValueError):
        resumepass.check_logged([mine, mine], [mine], 'a')


@pytest.mark.parametrize(
    'ledger,paid',
    [
        ([{'id': 'a#1', 'cost_usd': 0.01}], True),
        ([{'id': 'a#1', 'cost_usd': 0.01}] * 2, False),
        ([{'id': 'b#1', 'cost_usd': 0.01}], False),
        ([], False),
        ([{'id': 'a#1', 'cost_usd': 0.01, 'usage': {'cost_usd': 0, 'reused': 'stopped-1.txt'}}], False),
        ([{'id': 'a#1', 'cost_usd': 0.01, 'worst_usd': 0.4}], False),
    ],
    ids=['paid', 'twice', 'another run', 'none', 'a free reuse', 'another worst case'],
)
def test_an_answer_counts_as_paid_for_only_with_its_own_row(ledger, paid):
    row = {'state': 'complete', 'attempts': ['a#1'], 'cost_usd': 0.01, 'worst_usd': 0}
    assert resumepass.paid_for({'1': row}, ledger) is paid and not resumepass.paid_for(
        {'1': {**row, 'attempts': []}}, ledger
    )


def test_another_runs_equal_charge_is_not_taken_for_this_runs():
    run = {
        'started': 'now',
        'resume': {'id': 'b'},
        'passes': [{'pass': '1', 'usage': {'cost_usd': 0.01}, 'finish_reason': 'stop'}],
    }
    (mine,) = resumepass.attempt_rows(run, 'now')
    other, bare = {**mine, 'id': 'a#1'}, {key: value for key, value in mine.items() if key != 'id'}
    assert (
        resumepass.merged_ledger([other, bare, bare], [mine])
        == [other, mine]
        == resumepass.merged_ledger([other, mine], [mine])
    )


def test_run_api_removes_nothing_when_the_answers_cannot_be_kept(book, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    shutil.copytree(book[1], R / '_audit')
    with pytest.raises(RuntimeError):
        live(R / '_audit', R, monkeypatch, reply=stopping(lambda body, n: stop(body), 2))
    (R / 'passes.json').write_text('{')
    for _again in range(2):  # and the costs are still there once after a second try
        started = run_api(book[0], R, ESTIMATE=1)
        assert started.returncode != 0 and 'nothing was removed and nothing is sent' in started.stderr, (
            started.stdout + started.stderr
        )
        assert (
            load(R / 'run.json')['figure_passes']['state'] == 'calling'
            and (R / 'passes.json').exists()
            and (R / 'reply.txt').exists()
        )
        assert [(row['pass'], row['cost_usd']) for row in load(R / 'attempts.json')] == [('1', 0.01), ('2', None)]


# ------------------------------------------------------------------ the real start
def test_run_api_goes_on_by_itself(book, tmp_path, monkeypatch):
    """run_api.sh, ESTIMATE=1: it logs the stopped run and decide.py then plans only the missing requests, with nothing to type. That start has no
    network and so no list of what the model accepts: it asks the same all the same."""
    R = tmp_path / 'r'
    shutil.copytree(book[1], R / '_audit')
    with pytest.raises(RuntimeError):  # the first answer came, the figure request's didn't
        live(R / '_audit', R, monkeypatch, reply=stopping(lambda body, n: stop(body), 2))
    started = run_api(book[0], R, ESTIMATE=1)
    assert started.returncode == 0, started.stdout + started.stderr
    assert (
        'going on from the stopped run: 1 of its 2 answers is used again at no cost (stopped-1.txt), and only the 1 missing request is sent'
        in started.stdout
    ), started.stdout
    kept_line = 'its answers so far are kept in stopped-1.txt: the estimate below says which of them are used again and what is still to be sent'
    assert kept_line in started.stdout, started.stdout
    estimate = load(R / 'run.json')['estimate']
    assert estimate['requests'] == 1 and [bool(row.get('answered')) for row in estimate['passes']] == [True, False]


# ------------------------------------------------------------------ a long book, whose own data decide.py cuts to fit
def long_book(book, tmp_path, name):
    from test_digestfit import long_audit

    return long_audit(book, tmp_path, lines=5000, name=name)


def many_words(book, tmp_path, name):
    from test_digestfit import word_audit

    folder = tmp_path / name
    folder.mkdir()
    return word_audit(book, folder, 5000)


def one_heading(x):
    return {'retype': [{'obj': line['obj'], 'type': 'H1'} for line in (x.get('heading_candidates') or [])[:1]]}


def one_heading_and_word(x, k):
    return {
        'retype': [{'obj': line['obj'], 'type': 'H2'} for line in (x.get('heading_candidates') or [])[:1]],
        'ocr_words': {str(word['id']): word['text'].replace('kii', 'kiʻi') for word in (x.get('ocr_words') or [])[:1]},
    }


@pytest.mark.parametrize('make', [long_book, many_words], ids=['lines that look like headings', 'OCR word forms'])
def test_a_long_book_is_cut_the_same_way_again_so_its_answers_fit(book, tmp_path, monkeypatch, make):
    """The first start writes a shorter digest.json into the audit folder; the next start in that folder has to ask the same again."""
    cap, reply = ('--book-max-usd', '90'), answers(one_heading, one_heading_and_word)
    A, B, whole, R = make(book, tmp_path, 'a'), tmp_path / 'copy', tmp_path / 'whole', tmp_path / 'r'
    shutil.copytree(A, B)
    every, code = live(A, whole, monkeypatch, *cap, reply=reply)
    assert code is None and len(every) >= 3
    with pytest.raises(RuntimeError):
        live(B, R, monkeypatch, *cap, reply=stopping(answers(one_heading, one_heading_and_word), 3))
    logged(R)
    sent = go_on(B, R, monkeypatch, *cap, first=one_heading, more=one_heading_and_word)
    assert (
        load(R / 'run.json')['resumed']['answers'] == ['1', '2']
        and sent == plain(every)[2:]
        and decided(R) == decided(whole)
    )
