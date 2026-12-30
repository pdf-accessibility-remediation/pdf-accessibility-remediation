"""The dollar limits of the work order's requests, for every model (lib/requestbudget.py, decide.py). Synthetic books; nothing is sent."""

import json
import math

import pytest

import test_decide_allowance as TD
from lib import requestbudget as RB
from test_decide_allowance import Resp, live, load, stop
from test_figure_requests_run import MODEL, book, decide, small_audit  # noqa: F401  (book is a fixture)

OTHER = 'maker/model'
PLAIN = {'prompt': '0.000002', 'completion': '0.00001'}


def listing(**pricing):
    return {'id': OTHER, 'pricing': {**PLAIN, **pricing}}


# ------------------------------------------------------------------ the prices
def test_a_claude_request_costs_what_it_did():
    rates = RB.read_rates(MODEL, {'pricing': {**PLAIN, 'image': '0.0048', 'request': '0', 'internal_reasoning': '1'}})
    assert (rates.prompt, rates.completion, rates.request, rates.image, rates.margin) == (2e-6, 1e-5, 0.0, 0.0, 1.25)
    assert rates.worst(1000, 500, 9) == 1000 * 2e-6 * 1.25 + 500 * 1e-5


def test_another_model_gets_more_room_and_every_fee():
    rates = RB.read_rates(OTHER, listing(request='0.01', image='0.004', internal_reasoning='0.00002'))
    assert rates.worst(1000, 500, 3) == pytest.approx(1000 * 2e-6 * 2 + 500 * 2e-5 + 0.01 + 3 * 0.004)


def test_a_price_for_an_image_token_raises_the_input():
    rates = RB.read_rates(OTHER, listing(image='0.000005'))
    assert rates.prompt == 5e-6


def test_the_dearest_of_a_models_prices_counts():
    long = {'min_prompt_tokens': 200000, 'prompt': '0.000006', 'completion': '0.00003'}
    rates = RB.read_rates(OTHER, listing(overrides=[long]))
    assert (rates.prompt, rates.completion) == (6e-6, 3e-5)


@pytest.mark.parametrize('name', ['prompt', 'completion'])
@pytest.mark.parametrize('value', ['-1', -1, 'NaN', 'inf', 'free', True, None, ''])
@pytest.mark.parametrize('model', [MODEL, OTHER])
def test_a_price_that_is_no_fixed_amount_is_refused(model, name, value):
    with pytest.raises(RB.NoPrice):
        RB.read_rates(model, listing(**{name: value}))


@pytest.mark.parametrize('name', ['request', 'image', 'internal_reasoning'])
def test_a_fee_that_is_no_fixed_amount_is_refused(name):
    with pytest.raises(RB.NoPrice):
        RB.read_rates(OTHER, listing(**{name: '-1'}))


@pytest.mark.parametrize('entry', [{}, {'pricing': None}, {'pricing': {}}, {'pricing': []}])
def test_a_model_without_a_price_is_refused(entry):
    with pytest.raises(RB.NoPrice):
        RB.read_rates(OTHER, entry)


def test_a_model_that_is_free_costs_nothing():
    assert RB.read_rates(OTHER, listing(prompt='0', completion='0')).worst(1e6, 48000, 50) == 0


def test_only_another_models_request_names_its_highest_price():
    body = {'model': MODEL, 'provider': {'data_collection': 'deny'}}
    rates = RB.read_rates(OTHER, listing(request='0.01'))
    assert RB.bounded(body, rates) is body
    other = RB.bounded({**body, 'model': OTHER}, rates)
    assert other['provider'] == {
        'data_collection': 'deny',
        'require_parameters': True,
        'max_price': {'prompt': 2.0, 'completion': 10.0, 'request': 0.01, 'image': 0.0},
    }


def test_a_reply_without_a_cost_counts_at_its_worst_case():
    assert RB.counted({'cost_usd': None}, 0.5) == RB.counted({}, 0.5) == RB.counted(None, 0.5) == 0.5
    assert RB.counted({'cost_usd': 0}, 0.5) == 0


def test_a_second_try_fits_up_to_the_limit_itself():
    assert RB.room_to_send_again(0.1, 0.2, 0.2, 0.5)  # 0.1 + 0.2 + 0.2 is a hair over 0.5 in floating point
    assert not RB.room_to_send_again(0.1, 0.2, 0.2, 0.499999)
    assert not RB.room_to_send_again(0.0, 0.2, 0.6, 0.7)  # the later requests are held back too
    assert not RB.room_to_send_again(math.nan, 0.2, 0.2, 5)


# ------------------------------------------------------------------ decide.py
@pytest.fixture(autouse=True)
def _limits(limits_of_2026_11):
    """$5 per PDF (conftest.py)."""


def other_model(A, R, monkeypatch, *args, pricing=None, **kw):
    """A real run with a model that is not Claude, at the prices given. Returns (the requests' bodies, the exit code or None)."""
    usual = TD.fake

    def priced(*a, **k):
        opened = usual(*a, **{**k, 'more': (OTHER,)})

        def urlopen(req, timeout=None):
            r = opened(req, timeout)
            if str(getattr(req, 'full_url', req)).endswith('/models') and pricing is not None:
                models = json.loads(r.read())['data']
                for one in models:
                    one['pricing'] = pricing
                return Resp({'data': models})
            return r

        return urlopen

    monkeypatch.setattr(TD, 'fake', priced)
    calls, code = live(A, R, monkeypatch, '--model', OTHER, *args, **kw)
    return [json.loads(c) for c in calls], code


def test_another_model_is_held_to_the_limit_for_a_request(book, tmp_path, monkeypatch):
    A = small_audit(book, tmp_path, 3)
    calls, code = other_model(A, tmp_path / 'r', monkeypatch, '--max-usd', 0.05)
    assert calls == [] and 'refusing: this request could cost up to $' in code


def test_another_model_is_held_to_the_limit_for_a_pdf(book, tmp_path, monkeypatch):
    calls, code = other_model(book[1], tmp_path / 'r', monkeypatch, '--book-max-usd', 0.6)  # two requests
    assert calls == [] and "this PDF's 2 requests could cost up to $" in code


def test_another_model_within_the_limits_is_sent_with_its_highest_price(book, tmp_path, monkeypatch):
    R = tmp_path / 'r'
    calls, code = other_model(book[1], R, monkeypatch)
    assert code is None and len(calls) == 2
    assert all(c['provider']['max_price']['completion'] == 10.0 for c in calls)
    estimate = load(R / 'run.json')['estimate']
    assert estimate['approximate'] is False and (estimate['cap_usd'], estimate['book_cap_usd']) == (2, 5)


def test_a_figure_request_of_another_model_is_held_to_the_limits_when_it_is_sent_again(book, tmp_path, monkeypatch):
    calls, _ = other_model(book[1], tmp_path / 'r', monkeypatch, '--figure-retry-max-usd', 0.4, reply=TD.cut_second)
    assert len(calls) == 2  # twice the room could cost $0.64
    calls, _ = other_model(book[1], tmp_path / 's', monkeypatch, reply=TD.cut_second)
    assert len(calls) == 3


@pytest.mark.parametrize('pricing', [{}, {'prompt': '-1', 'completion': '-1'}, {**PLAIN, 'request': '-1'}])
def test_a_model_without_a_fixed_price_is_never_sent(book, tmp_path, monkeypatch, pricing):
    A = small_audit(book, tmp_path, 3)
    for i, args in enumerate(((), ('--dry-run',))):
        calls, code = other_model(A, tmp_path / str(i), monkeypatch, *args, pricing=pricing)
        assert calls == [] and "can't be held to the dollar limits" in code


def test_a_saved_reply_needs_no_price(book, tmp_path, monkeypatch):
    A = small_audit(book, tmp_path, 3)
    saved = tmp_path / 'saved.json'
    saved.write_text(json.dumps(stop({'messages': [{}, {'content': []}]}, text='```json\n{"alt": []}\n```')))
    calls, code = other_model(A, tmp_path / 'r', monkeypatch, '--response-file', saved, pricing={})
    assert calls == [] and code is None


def test_a_claude_request_has_no_new_fields(book, tmp_path, monkeypatch):
    calls, _ = live(small_audit(book, tmp_path, 3), tmp_path / 'r', monkeypatch)
    assert set(json.loads(calls[0])['provider']).isdisjoint({'max_price', 'require_parameters'})
