"""test_retry_credit.py: what the page readings (read_pages.py) and the language step (name_languages.py) may send a second time.

    python -m pytest tests/test_retry_credit.py -q

- A request stopped during its second try keeps both amounts, each once: what the first try cost (paid_usd, money spent) and the
  second try's worst case (worst_usd, not known). The PDF's limit, the batch, the Trash and the finished record count them alike.
- A second try needs room in the credit that OpenRouter reports, like in every other limit. So do those of "Suggest language with AI"
  (suggest_ocr_lang.py) and of the check of a hand edit (handedit_check.py).
- The report's cost is the one that the limits count.
- A charge that is not known counts however small it is, and no record keeps less than it. A refusal that costs nothing stays at 0.

Synthetic files only, against a fake OpenRouter (urlopen replaced, the key a dummy): nothing is ever sent.
"""

import io
import json
import os
import subprocess
import sys
import urllib.error

import pytest

import handedit_check
import suggest_ocr_lang
import test_name_languages as LANGUAGE
import test_ocr_lang_suggest as SUGGEST
import test_page_costs as PAGES
from lib import aisend, costs, requestbudget
from test_band_whole_lines import report
from test_decide_allowance import Resp
from test_hecheck import copy, waiting  # noqa: F401  (fixtures)
from test_trash import S, TR, batch, setup  # noqa: F401  (setup is a fixture)

FILES = {'pages': 'page_reads_run.json', 'language': 'language_run.json'}
STATES = ('in_flight', 'stopped_in_flight')
DOWN = urllib.error.URLError('down')
both_steps = pytest.mark.parametrize('kind', FILES)
both_states = pytest.mark.parametrize('state', STATES)


def money(R):
    """(spent, not known, both as the PDF's limit counts them)"""
    R = str(R)
    return costs.actual(R)['usd'], requestbudget.not_known(R), costs.book_spent(R)


def unfinished(kind, state, paid=0.2, worst=0.6, **more):
    """The step's record of a request that stopped during its second try: nothing of it is in cost_usd yet."""
    row = {'page' if kind == 'pages' else 'n': 1, 'paid_usd': paid, 'worst_usd': worst}
    return {'cost_usd': 0, 'pages' if kind == 'pages' else 'requests': [], state: [row], **more}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


class Step:
    """One step on a small PDF that needs one request, started as run_api.sh starts it."""

    def __init__(self, kind, tmp_path, monkeypatch):
        self.kind, self.patch = kind, monkeypatch
        self.credit = 100  # what the key's limit leaves (None: it has none), or the error that OpenRouter gives
        self.account = 100  # the same for the account's balance
        self.price = 1  # what the model's two prices are multiplied by
        self.replies = []  # for each request in turn, a function from the usual reply to the one that comes; then the usual ones
        module = PAGES if kind == 'pages' else LANGUAGE
        usual = module.fake

        def fake(calls, reply, **kwargs):
            opened = usual(calls, lambda body, n: self.answer(reply(body, n)), **kwargs)

            def urlopen(req, timeout=None):
                name = str(getattr(req, 'full_url', req)).rsplit('/', 1)[1]
                if name == 'models':
                    listed = json.load(opened(req, timeout))
                    for model in listed['data']:
                        model['pricing'] = {k: repr(float(v) * self.price) for k, v in model['pricing'].items()}
                    return Resp(listed)
                if name not in ('key', 'credits'):
                    return opened(req, timeout)
                left = self.credit if name == 'key' else self.account
                if isinstance(left, Exception):
                    raise left
                return Resp(
                    {'data': {'limit_remaining': left} if name == 'key' else {'total_credits': left, 'total_usage': 0}}
                )

            return urlopen

        monkeypatch.setattr(module, 'fake', fake)
        monkeypatch.setattr('time.sleep', lambda seconds: None)
        if kind == 'pages':
            self.audit, self.R = PAGES.audit_with_pages(tmp_path, n=1), tmp_path / 'run'
        else:
            text = [{'font': 'F3', 'text': 'The temple of Onjōji stood.'}]
            self.src, self.audit, self.R = LANGUAGE.folders(tmp_path, text)
        self.file = self.R / FILES[kind]

    def answer(self, usual):
        return self.replies.pop(0)(usual) if self.replies else usual

    def run(self, *args, replies=()):
        """How many requests it sent."""
        self.replies = list(replies)
        if self.kind == 'pages':
            return len(PAGES.read(self.audit, self.R, self.patch, *map(str, args)))
        return len(LANGUAGE.run(self.src, self.audit, self.R, self.patch, *args))

    def worst(self):
        """The most that its one request can cost."""
        assert self.run('--dry-run') == 0
        name = 'page_reads_estimate.json' if self.kind == 'pages' else 'language_estimate.json'
        return json.loads((self.R / name).read_text())['worst_case_usd']

    def costing(self, amount):
        """Sets the prices so that its one request can cost up to about this amount. Returns the list that gets the exact one of each request."""
        seen, usual = [], aisend.call

        def call(send, body, key, worst, *args, **kwargs):
            seen.append(worst)
            return usual(send, body, key, worst, *args, **kwargs)

        self.patch.setattr(aisend, 'call', call)
        self.run()
        self.price = amount / seen.pop()
        self.file.unlink()
        return seen

    def record(self):
        return json.loads(self.file.read_text())

    def entry(self):
        (entry,) = self.record()['pages' if self.kind == 'pages' else 'requests']
        return entry

    def unusable(self, reply):
        """A reply that is paid for and makes the step send the same request again: a page cut off, word forms that can't be read."""
        if self.kind == 'pages':
            reply['choices'][0]['finish_reason'] = 'length'
        else:
            reply['choices'][0]['message']['content'] = 'no decisions here'
        reply['usage']['cost'] = 0.01
        return reply


@pytest.fixture(params=FILES)
def step(request, tmp_path, monkeypatch):
    return Step(request.param, tmp_path, monkeypatch)


def lost(reply):
    return urllib.error.HTTPError('u', 504, 'Gateway Timeout', {}, io.BytesIO(b'{"error": {"message": "timed out"}}'))


def refused(reply):
    return urllib.error.HTTPError('u', 429, 'Too Many Requests', {}, io.BytesIO(b'{"error": {"message": "wait"}}'))


def interrupted(reply):
    raise KeyboardInterrupt


# ------------------------------------------------------------------ both amounts, each once
@both_steps
@both_states
def test_what_the_first_try_cost_counts_beside_the_second_trys_worst_case(tmp_path, kind, state):
    B = tmp_path / 'batch'
    write(B / 'a' / FILES[kind], unfinished(kind, state))
    assert money(B / 'a') == (0.2, 0.6, 0.8)
    assert costs.actual(str(B / 'a'))['calls'] == 1  # one request was paid for
    # and in the finished run's record, where the report puts the step's file
    write(
        B / 'b' / 'record.json',
        {'run': {}, 'page_reads' if kind == 'pages' else 'language_run': unfinished(kind, state)},
    )
    assert money(B / 'b')[:2] == (0.2, 0.6)
    assert costs.batch_spent(str(B))['usd'] == 0.4 and requestbudget.batch_not_known(str(B)) == 1.2
    shown = costs.batch([str(B / 'a'), str(B / 'b')], limit=50, folder=str(B))
    assert (shown['spent_usd'], shown['not_known_usd'], shown['could_cost_usd']) == (0.4, 1.2, 1.6)


@both_steps
def test_a_finished_request_counts_once(tmp_path, kind):
    """Its row is gone and cost_usd has all of it: the first try's 0.20 and the second one's 0.30."""
    entry = {'page' if kind == 'pages' else 'n': 1, 'cost_usd': 0.5}
    write(tmp_path / FILES[kind], {'cost_usd': 0.5, 'pages' if kind == 'pages' else 'requests': [entry]})
    assert money(tmp_path) == (0.5, 0, 0.5) and costs.actual(str(tmp_path))['calls'] == 1


@both_states
def test_a_saved_replys_record_keeps_what_this_folder_paid(tmp_path, state):
    """Language decisions from elsewhere cost nothing here. The request that this folder had begun before does."""
    saved = unfinished('language', state, cost_usd=0.9, response_from='/elsewhere/language_run.json')
    write(tmp_path / FILES['language'], saved)
    assert money(tmp_path) == (0.2, 0.6, 0.8)


@both_steps
@both_states
def test_a_pdf_in_the_trash_keeps_both_amounts(setup, kind, state):  # noqa: F811
    s = S(setup)
    B = batch(setup, s)
    (B / 'b' / 'record.json').unlink()
    before = costs.batch_spent(str(B))['usd']
    write(B / 'b' / FILES[kind], unfinished(kind, state))

    def counted():
        return costs.batch_spent(str(B))['usd'], requestbudget.batch_not_known(str(B))

    want = pytest.approx((before + 0.2, 0.6))
    assert counted() == want
    TR.move_batch(s, 'Spring', ['b'])
    (gone,) = json.loads((B / 'trashed.json').read_text())
    assert (gone['cost_usd'], gone['not_known_usd']) == (0.2, 0.6) and counted() == want
    os.rename(setup / 'Trash' / 'batch - Spring - b', B / 'b')  # put back
    assert counted() == want


# ------------------------------------------------------------------ the report
REPORT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'report.py')


@both_states
@pytest.mark.parametrize('kinds', [['pages'], ['language'], ['pages', 'language']], ids='+'.join)
def test_the_reports_cost_is_the_one_the_limits_count(tmp_path, state, kinds):
    """$0.50 for the work order, and for each step $0.10 for what it finished and $0.20 for a try before the one that stopped."""
    report(tmp_path, [], {}, run={'usage': {'cost_usd': 0.5}})
    R, want = tmp_path / 'run', round(0.5 + 0.3 * len(kinds), 6)
    for kind in kinds:
        done = {'page' if kind == 'pages' else 'n': 2, 'cost_usd': 0.1}
        more = {'cost_usd': 0.1, 'pages' if kind == 'pages' else 'requests': [done]}
        write(R / FILES[kind], unfinished(kind, state, **more))
    for name in ('from the steps', 'from the earlier record'):
        more = [f'--from-record={tmp_path / "earlier.json"}'] if name == 'from the earlier record' else []
        subprocess.run(
            [sys.executable, REPORT, R, tmp_path / 'audit', '--keep', *more], check=True, capture_output=True
        )
        record, text = json.loads((R / 'record.json').read_text()), (R / 'review.md').read_text()
        assert record['cost_total_usd'] == costs.actual(str(R))['usd'] == want, name
        assert f'${want:.3f}' in text and f'up to ${0.6 * len(kinds):.3f} more for {len(kinds)} AI request(s)' in text
        write(tmp_path / 'earlier.json', record)
        for kind in kinds:  # a later apply has only the record
            (R / FILES[kind]).unlink(missing_ok=True)


# ------------------------------------------------------------------ the steps themselves
@both_states
def test_the_limit_per_pdf_has_no_room_for_another_try(step, state):
    """$0.20 paid and up to $0.60 not known: a limit of $1.20 refuses another $0.60, one of $1.40 has room for it."""
    unit = step.worst() / 0.6  # the same proportions at this small request's price
    write(step.file, unfinished(step.kind, state, paid=0.2 * unit, worst=0.6 * unit))
    cent = 0.02 * unit  # past the rounding of the amounts
    assert step.run('--book-max-usd', 1.2 * unit + cent) == 0
    assert step.run('--book-max-usd', 1.4 * unit + cent) == 1


def test_a_step_stopped_during_a_second_try_keeps_both_amounts_when_it_runs_again(step, tmp_path):
    killed = tmp_path / 'killed'

    def seen(reply):  # what a process that is killed now would leave
        write(killed / FILES[step.kind], step.record())
        return interrupted(reply)

    with pytest.raises(KeyboardInterrupt):
        step.run(replies=[step.unusable, seen])
    (flying,), (stopped,) = (
        json.loads((killed / FILES[step.kind]).read_text())['in_flight'],
        step.record()['stopped_in_flight'],
    )
    worst = stopped['worst_usd']
    assert flying['paid_usd'] == stopped['paid_usd'] == 0.01 and flying['worst_usd'] == worst > 0
    assert money(killed) == money(step.R) == pytest.approx((0.01, worst, 0.01 + worst))
    write(step.file, json.loads((killed / FILES[step.kind]).read_text()))
    for sent in (1, 0):  # read now, then nothing is left to ask
        assert step.run() == sent
        new = step.entry()['cost_usd']
        assert money(step.R) == pytest.approx((0.01 + new, worst, 0.01 + new + worst))


def test_a_second_try_that_comes_back_counts_once(step):
    assert step.run(replies=[step.unusable]) == 2
    record = step.record()
    assert not [k for k in STATES if k in record]
    assert (
        money(step.R) == (record['cost_usd'], 0, record['cost_usd'])
        and record['cost_usd'] == step.entry()['cost_usd'] > 0.01
    )


def test_language_decisions_used_again_keep_both_amounts(tmp_path, monkeypatch):
    step = Step('language', tmp_path, monkeypatch)
    step.run()
    paid = step.record()['cost_usd']
    row = unfinished('language', 'in_flight')['in_flight']
    write(step.file, {**step.record(), 'in_flight': row})
    want = pytest.approx((paid + 0.2, 0.6, paid + 0.8))
    assert money(step.R) == want
    assert step.run('--reuse') == 0 and money(step.R) == want
    other = tmp_path / 'other.json'
    write(other, {**step.record(), 'stopped_in_flight': [], 'cost_usd': 0.9})
    assert step.run('--response-file', other) == 0 and money(step.R) == want


# ------------------------------------------------------------------ the credit
@pytest.mark.parametrize('credit, sent', [(1.0, 1), (1.5, 2), (None, 2)])
def test_the_credit_is_a_limit_of_the_second_try(credit, sent):
    """A request of up to $0.60 that a 504 answers: it may have been charged."""
    calls = []
    budget = aisend.Budget({'step': (50.0, 0.0), 'per-PDF': (50.0, 0.0), 'credit': (credit, 0.0)}, {'1': 0.6})

    def send(body):
        calls.append(body)
        return {'resp': None, 'code': 504, 'message': 'timed out'}

    r = aisend.call(send, {}, '1', 0.6, budget, label='x', say=lambda *a: None, sleep=lambda s: None)
    assert len(calls) == sent and r['worst_usd'] == pytest.approx(0.6 * sent)
    assert ('the credit limit has no room for it' in r['final'].get('why', '')) == (sent == 1)


@pytest.mark.parametrize(
    'credit, account, sent',
    [(1.0, 100, 1), (1.5, 100, 2), (None, 1.0, 1), (None, 1.5, 2), (100, 1.0, 1), (1.0, DOWN, 1), (DOWN, 1.0, 1)],
    ids=str,
)
def test_a_step_run_alone_sends_nothing_twice_past_the_credit(step, credit, account, sent):
    """credit: what the key's limit leaves; account: its balance. The smaller one counts, and one that can't be read leaves the other."""
    unit = step.worst() / 0.6
    step.credit, step.account = (x * unit if isinstance(x, float) else x for x in (credit, account))
    assert step.run(replies=[lost, lost]) == sent
    assert step.entry()['worst_usd'] == pytest.approx(0.6 * unit * sent, abs=2e-4)


def test_a_reply_cut_off_is_asked_for_again_only_within_the_credit(step):
    """Pages: twice the room. Word forms: those that the reply never reached."""

    def cut_off(reply):
        reply['choices'][0].update(finish_reason='length', message={'content': ''})
        reply['usage']['cost'] = worst
        return reply

    worst = step.worst()
    step.credit = worst + 0.0005
    assert step.run(replies=[cut_off]) == 1
    entry = step.entry()
    said = entry['calls'][0]['why'] if step.kind == 'pages' else entry['resend']
    assert 'the credit limit has no room for' in said
    step.file.unlink()
    step.credit = 4 * worst
    assert step.run(replies=[cut_off]) == 2


@pytest.mark.parametrize('answer', ['not a number', DOWN], ids=str)
def test_a_credit_that_is_not_known_is_no_limit(step, answer):
    step.credit = step.account = answer
    assert step.run(replies=[lost]) == 2 and step.entry()['finish'] == 'stop'


@pytest.mark.parametrize('short', ['credit', 'account'])
def test_the_first_try_still_has_to_fit_the_credit(step, short):
    setattr(step, short, step.worst() / 2)
    assert step.run() == 0 and not step.file.exists()


# ------------------------------------------------------------------ very small amounts
def sent_twice(worst, limits, others=0.0, code=504):
    """One request that gets the same error each time. others: what the step's other requests have reserved.
    Returns (how many times it went out, its result, the budget)."""
    sent = []
    budget = aisend.Budget({k: (v, 0.0) for k, v in limits.items()}, {'1': worst, 'others': others})

    def send(body):
        sent.append(body)
        return {'resp': None, 'code': code, 'message': 'no answer'}

    r = aisend.call(send, {}, '1', worst, budget, label='x', say=lambda *a: None, sleep=lambda s: None)
    return len(sent), r, budget


@pytest.mark.parametrize(
    'limits, others',
    [({'step': 50.0, 'per-PDF': 50.0, 'credit': 1.0}, 0.99994), ({'step': 0.00006}, 0.0)],
    ids=['the credit beside other requests', 'one limit'],
)
def test_a_very_small_charge_that_is_not_known_takes_its_room(limits, others):
    """$0.00004 that a 504 may have charged: the $0.00002 that is left has no room for it again."""
    sent, r, budget = sent_twice(0.00004, limits, others)
    assert sent == 1 and 'has no room for it' in r['final']['why']
    assert r['worst_usd'] == r['final']['worst_usd'] == budget.spent == 0.00004 and r['cost_usd'] == 0
    assert budget.spent + others <= min(limits.values())


def test_a_very_small_charge_is_sent_again_when_there_is_room():
    sent, r, budget = sent_twice(0.00004, {'credit': 0.00008})
    assert sent == 2 and r['worst_usd'] == budget.spent == 0.00008


@pytest.mark.parametrize('code', [429, 402, 'network'])
def test_a_refusal_that_costs_nothing_stays_at_0(code):
    sent, r, budget = sent_twice(0.00004, {'credit': 0.00006}, code=code)
    assert sent == 2 and r['worst_usd'] == r['cost_usd'] == budget.spent == 0
    assert not [c for c in r['calls'] if 'worst_usd' in c]


@pytest.mark.parametrize('worst', [0.600049, 0.6000494, 0.00004, 4e-7, 1e-13, 0.07, 0.1 + 0.2])
def test_a_charge_that_is_not_known_is_never_kept_as_less(tmp_path, worst):
    """At most a millionth of a dollar more, and what reads the record keeps all of it."""
    kept = sent_twice(worst, {'credit': worst})[1]['worst_usd']
    assert worst <= kept < worst + 1.000001e-6 and aisend.rounded_up(kept) == kept
    write(tmp_path / FILES['pages'], unfinished('pages', 'in_flight', paid=0, worst=kept))
    assert money(tmp_path) == (0, kept, kept)


def test_two_charges_that_are_not_known_add_up_to_the_requests_own():
    sent, r, budget = sent_twice(0.2397162, {'credit': 1.0})
    assert sent == 2 and [c['worst_usd'] for c in r['calls']] == [0.239717] * 2
    assert r['worst_usd'] == 0.479434 >= budget.spent == 2 * 0.2397162


def test_an_amount_with_few_places_is_kept_as_it_is():
    assert [aisend.rounded_up(x) for x in (0.0, 0.07, 0.6, 0.600049, 25.0)] == [0, 0.07, 0.6, 0.600049, 25]


SMALL = pytest.mark.parametrize('amount', [0.600049, 0.6000494, 0.00004, 4e-7])


@SMALL
def test_a_step_sends_a_very_small_request_once_when_the_credit_ends_there(step, amount):
    exact = step.costing(amount)
    step.credit = 1.5 * amount
    assert step.run(replies=[lost, lost]) == 1
    assert exact[0] == pytest.approx(amount) and step.entry()['worst_usd'] >= exact[0]
    assert money(step.R)[1] >= exact[0]
    step.credit = 100
    assert step.run() == 1  # asked again: what the first run may have cost is still counted
    assert money(step.R)[1] >= exact[0]


@SMALL
def test_a_stopped_step_keeps_all_of_a_very_small_amount(step, tmp_path, amount):
    exact, killed = step.costing(amount), []

    def seen(reply):  # what a process that is killed now would leave
        killed.append(step.record()['in_flight'][0]['worst_usd'])
        return interrupted(reply)

    for replies in ([seen], [step.unusable, seen]):  # during its first try, and during its second
        with pytest.raises(KeyboardInterrupt):
            step.run(replies=replies)
        (stopped,) = step.record()['stopped_in_flight']
        assert stopped['worst_usd'] == killed[-1] >= exact[-1] > 0
        assert step.run() == 1 and money(step.R)[1] >= exact[-1]  # and when it runs again
        step.file.unlink()


@SMALL
def test_a_page_read_with_twice_the_room_keeps_all_of_a_very_small_amount(tmp_path, monkeypatch, amount):
    step = Step('pages', tmp_path, monkeypatch)
    exact = step.costing(amount)
    assert step.run(replies=[step.unusable, lost]) == 2
    first, longer = exact
    assert longer > first and step.entry()['worst_usd'] >= longer and money(step.R)[1] >= longer


def test_a_step_that_is_refused_keeps_nothing(step):
    step.costing(0.00004)
    assert step.run(replies=[refused, refused]) == 2
    assert 'worst_usd' not in step.entry() and money(step.R) == (0, 0, 0)


# ------------------------------------------------------------------ the two small checks
@pytest.fixture(params=['language of the scans', 'hand edit'])
def small_check(request, tmp_path, monkeypatch):
    """(the script's module, its arguments, where its estimate goes)"""
    monkeypatch.setenv('OCR_LANG_SEARCH', 'off')
    if request.param == 'hand edit':
        R = request.getfixturevalue('copy')
        args = [R, '--model', SUGGEST.MODEL]
        return handedit_check, args, os.path.join(R, handedit_check.hecheck.ESTIMATE)
    R, pdf = SUGGEST.first_run(tmp_path)
    args = [str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng,chi_tra+eng', '--max-usd', '1']
    return suggest_ocr_lang, args, R / '_intake' / suggest_ocr_lang.OL.ESTIMATE


@pytest.mark.parametrize(
    'credit, account, sent',
    [
        (1.5, 100, 1),
        (2.5, 100, 2),
        (None, 1.5, 1),
        (None, 2.5, 2),
        (100, 1.5, 1),
        (DOWN, DOWN, 2),
        (0.5, 100, 0),
        (None, 0.5, 0),
    ],
    ids=str,
)
def test_a_small_check_sends_nothing_twice_past_the_credit(small_check, monkeypatch, credit, account, sent):
    """The amounts with a point are in worst cases of its one request. A 504 answers it: it may have been charged."""
    script, args, estimate = small_check
    calls, left = [], {'key': 100, 'credits': 100}

    def get(url, key=None):
        name = url.rsplit('/', 1)[1]
        if name == 'models':
            prices = {'prompt': '3e-6', 'completion': '15e-6'}
            takes = {'input_modalities': ['text', 'image']}
            return {'data': [{'id': SUGGEST.MODEL, 'architecture': takes, 'pricing': prices}]}
        amount = left[name]
        if isinstance(amount, Exception):
            raise amount
        return {'data': {'limit_remaining': amount} if name == 'key' else {'total_credits': amount, 'total_usage': 0}}

    def send(body):
        calls.append(body)
        return {'resp': None, 'code': 504, 'message': 'timed out'}

    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-key')
    monkeypatch.setattr('time.sleep', lambda seconds: None)
    monkeypatch.setattr(script, 'get', get)
    monkeypatch.setattr(script.aisend, 'openrouter', lambda key, timeout: send)
    assert script.main([*args, '--dry-run']) == 0 and not calls
    with open(estimate, encoding='utf-8') as f:
        worst = json.load(f)['worst_case_usd']
    for name, amount in (('key', credit), ('credits', account)):
        left[name] = amount * worst if isinstance(amount, float) else amount
    if sent:
        assert script.main([*args, '--yes']) == 1  # no reply
    else:
        with pytest.raises(SystemExit, match='of credit left'):
            script.main([*args, '--yes'])
    assert len(calls) == sent
