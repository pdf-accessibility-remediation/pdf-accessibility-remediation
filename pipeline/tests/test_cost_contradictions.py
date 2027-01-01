"""test_cost_contradictions.py: a saved file that contradicts itself about what was spent (lib/costread.py): its total is empty or 0 while the same file,
or the working file of a finished PDF, holds charges. Its cost can't be read then, and it is never $0.

    python -m pytest tests/test_cost_contradictions.py -q
"""

import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costread, costs, damage, requestbudget  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_unreadable_costs import nothing_is_sent, two_pdfs  # noqa: E402,F401  (a fixture)
from test_webapp import setup  # noqa: E402,F401  (a fixture)
from webapp import batches as BT  # noqa: E402

PAID = {'cost_usd': 1.14, 'prompt_tokens': 500}
RECORD = 'record.json'
SUGGESTION = '_intake/ai_lang_suggestion.json'


def contradicted(total):
    """{what: (its file, what it holds)}, with this total beside a charge of $1.14."""
    return {
        'the attempts': ('attempts.json', [{'cost_usd': total, 'usage': PAID}]),
        'the page readings': ('page_reads_run.json', {'cost_usd': total, 'pages': [{'cost_usd': 1.14}]}),
        'the language step': ('language_run.json', {'cost_usd': total, 'requests': [{'cost_usd': 1.14}]}),
        'the language check': (SUGGESTION, {'cost_usd': total, 'calls': [{'cost': 1.14}]}),
        'the passes': ('run.json', {'usage': {'cost_usd': total}, 'passes': [{'usage': PAID}]}),
        'the calls': ('run.json', {'usage': {'cost_usd': total}, 'passes': [{'calls': [{'usage': PAID}]}]}),
        'the own reply': (
            'run.json',
            {'usage': {'cost_usd': total}, 'response_from': 'x', 'own_reply': True, 'passes': [{'usage': PAID}]},
        ),
    }


CASES = [(what, total) for what in contradicted(0) for total in (None, 0)]
SENT = {'usage': {'cost_usd': None, 'prompt_tokens': 500, 'completion_tokens': 20}, 'finish_reason': 'stop'}


def lost(R):
    """The cost can't be read, whoever asks, and it isn't shown as $0."""
    a = costs.actual(str(R))
    assert a.get('unreadable') is True and costread.unreadable(str(R))
    assert 'damaged' in costs.after_line(str(R))
    with pytest.raises(costread.Unreadable, match='is damaged: '):
        costs.book_spent(str(R))
    return a


@pytest.mark.parametrize('what,total', CASES)
def test_a_total_that_its_own_charges_contradict(tmp_path, what, total):
    file, data = contradicted(total)[what]
    put(tmp_path, file, json.dumps(data))
    assert lost(tmp_path)['usd'] == pytest.approx(1.14)  # what the charges come to: "at least $1.14"
    assert damage.costs_reason(str(tmp_path)) == damage.AMOUNT


def test_tokens_without_a_cost_and_without_a_word_about_it(tmp_path):
    put(tmp_path, 'run.json', json.dumps(SENT))
    lost(tmp_path)
    assert damage.costs_reason(str(tmp_path)) == damage.INVALID


@pytest.mark.parametrize('what,total', CASES)
def test_the_same_in_a_record(tmp_path, what, total):
    file, data = contradicted(total)[what]
    key = next(source.key for source in costread.SOURCES if source.file == file)
    put(tmp_path, RECORD, json.dumps({'document': {'pages': 2}, 'run': {}, key: data}))
    assert costs.actual(str(tmp_path))['unreadable'] is True


@pytest.mark.parametrize('own', ['the attempts', 'the page readings', 'the language step', 'the passes'])
def test_a_record_that_hides_the_charges_of_its_own_files(tmp_path, own):
    """The record has the part, empty, and the file it was made from has a cost."""
    file, data = contradicted(1.14)[own]
    key = next(source.key for source in costread.SOURCES if source.file == file)
    empty = [] if isinstance(data, list) else {}
    put(tmp_path, file, json.dumps(data))
    put(tmp_path, RECORD, json.dumps({'document': {'pages': 2}, 'run': {}, key: empty}))
    assert costs.actual(str(tmp_path))['unreadable'] is True
    assert damage.costs_reason(str(tmp_path)) == damage.INVALID


INTACT = {
    'a total that is there': ('run.json', {'usage': PAID, 'passes': [{'usage': PAID}]}),
    'a charge that is not known': ('run.json', {**SENT, 'charge_not_known': {'worst_usd': 0.5}}),
    'an error that cost nothing': (
        'run.json',
        {'usage': {'cost_usd': 0, 'prompt_tokens': 118150}, 'finish_reason': 'error'},
    ),
    'a reply from elsewhere': (
        'run.json',
        {**SENT, 'response_from': 'other/response.json', 'passes': [{'usage': PAID}]},
    ),
    'answers used again': (
        'run.json',
        {'usage': {'cost_usd': 0}, 'passes': [{'usage': {**PAID, 'reused': 'the stopped run'}}]},
    ),
    'a run without the AI': ('run.json', {'no_model': 'none', 'usage': {'cost_usd': 0}}),
    'an attempt that is not known': ('attempts.json', [{'cost_usd': None, 'worst_usd': 0.4}]),
    'an answer of a stopped run': ('attempts.json', [{'cost_usd': 0, 'usage': {**PAID, 'reused': True}}]),
    'requests paid by an earlier start': (
        'language_run.json',
        {'cost_usd': 0, 'earlier_cost_usd': 1.14, 'requests': [{'cost_usd': 1.14}]},
    ),
    'saved language answers': (
        'language_run.json',
        {'cost_usd': 0, 'original_cost_usd': 1.14, 'response_from': 'x', 'requests': [{'cost_usd': 1.14}]},
    ),
    'no request yet': ('page_reads_run.json', {'cost_usd': 0, 'pages': []}),
}


@pytest.mark.parametrize('what', INTACT)
def test_shapes_that_agree_stay_readable(tmp_path, what):
    """The third is in the saved runs: a request that ended with an error and cost exactly $0."""
    file, data = INTACT[what]
    put(tmp_path, file, json.dumps(data))
    assert not costread.unreadable(str(tmp_path))


def test_a_record_without_a_part_is_no_contradiction(tmp_path):
    """The saved runs have one whose language step was sent again after the PDF was finished, outside the app: its record has no such part."""
    file, data = contradicted(1.14)['the language step']
    put(tmp_path, file, json.dumps(data))
    put(tmp_path, RECORD, json.dumps({'document': {'pages': 2}, 'run': {'usage': PAID}}))
    assert not costread.unreadable(str(tmp_path))


@pytest.mark.parametrize('name', ['1.14', None, 0, -1, True, 1.14])
def test_what_was_cleaned_is_whole_and_says_no_less(name):
    """keep_all() writes the cleaned value back: the next look at it must find nothing wrong, or the free finish is refused for good."""
    values = [(file, data) for file, data in contradicted(name).values()]
    values += [('run.json', {**SENT, 'usage': {**SENT['usage'], 'cost_usd': name}})]
    for file, data in values:
        source = next(x for x in costread.SOURCES if x.file == file)
        kept, _ = source.clean(data)
        assert source.clean(kept) == (kept, True), (file, data, kept)


def test_a_damaged_file_that_was_kept_goes_on_with_its_charges(tmp_path):
    put(tmp_path, 'run.json', json.dumps({'usage': PAID}))
    file, data = contradicted(None)['the language step']
    put(tmp_path, file, json.dumps(data))
    assert len(costread.keep_all(str(tmp_path))) == 1 and costread._not_kept(str(tmp_path)) == []
    assert lost(tmp_path)['usd'] == pytest.approx(2.28)


def test_a_reply_whose_total_is_empty_was_still_paid_for():
    assert costread.was_paid(contradicted(None)['the passes'][1])
    assert not costread.was_paid({'usage': {'cost_usd': 0}})


def test_an_older_request_in_flight_counts(tmp_path):
    """An older run has the number of its one request in flight, with the amounts beside it."""
    flying = {'state': 'calling', 'in_flight': '2', 'in_flight_worst_usd': 0.95, 'in_flight_paid_usd': 0.14}
    put(tmp_path, 'run.json', json.dumps({'usage': {'cost_usd': 0.05}, 'figure_passes': flying}))
    assert requestbudget.not_known(str(tmp_path)) == pytest.approx(1.09)
    assert not costread.unreadable(str(tmp_path))


@pytest.mark.parametrize('what', contradicted(0))
def test_nothing_of_the_batch_is_sent(two_pdfs, what):  # noqa: F811
    s, B, names = two_pdfs
    R = os.path.join(B, names[0])
    file, data = contradicted(None)[what]
    os.remove(os.path.join(R, 'run.json'))
    put(R, file, json.dumps(data))
    assert BT.state(s, 'bb')['costs_refused'] and costs.batch_unreadable(B)
    nothing_is_sent(s, B, names[1:])
