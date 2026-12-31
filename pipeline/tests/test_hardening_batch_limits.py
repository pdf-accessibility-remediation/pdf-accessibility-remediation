"""A batch never risks more than its limit and the credit, second tries, PDFs side by side and later starts included (batch_api.sh, run_api.sh,
lib/requestbudget.py). The scripts run as they are, against a made-up OpenRouter; nothing is sent."""

import json
import math
import os
import random
import re
import subprocess

import pytest

from lib import costs, damage, figpasses, firstrequest
from lib import requestbudget as RB
from test_figure_requests_run import HERE, env, figures_pdf

MODEL = 'anthropic/claude-sonnet-5.6'
# on PYTHONPATH: every python of the run gets this in place of the network. BATCH_FAKE: {log, credit, does: what a request ends in, price: of a token written}
FAKE = """
import os
if os.environ.get('BATCH_FAKE'):
    import io, json, time, urllib.error, urllib.request
    cfg = json.load(open(os.environ['BATCH_FAKE']))

    class Resp(io.BytesIO):
        status = 200

    def urlopen(req, timeout=None, *a, **k):
        url = req.full_url if hasattr(req, 'full_url') else req
        said = lambda d: Resp(json.dumps(d).encode())
        if url.endswith('/models'):
            return said({'data': [{'id': MODEL, 'pricing': cfg['price'], 'context_length': 1000000,
                                   'architecture': {'input_modalities': ['text', 'image']}, 'top_provider': {'max_completion_tokens': 128000}}]})
        if url.endswith('/key'):
            return said({'data': {'limit_remaining': cfg['credit']}})
        if url.endswith('/credits'):
            return said({'data': {'total_credits': 1000, 'total_usage': 0}})
        with open(cfg['log'], 'a') as f:
            f.write('sent\\n')
        if cfg['does'] == 'dies':
            os._exit(1)
        if cfg['does'] == '504':
            raise urllib.error.HTTPError(url, 504, 'x', {}, io.BytesIO(b'{"error": {"message": "too late"}}'))
        if cfg['does'] == 'busy':
            raise urllib.error.HTTPError(url, 429, 'x', {}, io.BytesIO(b'{"error": {"message": "busy"}}'))
        raise urllib.error.URLError(BrokenPipeError(32, 'broken'))

    urllib.request.urlopen = urlopen
    time.sleep = lambda s: None
""".replace('MODEL', repr(MODEL))


class Batch:
    """A batch of `n` PDFs of the same size in a folder of its own."""

    def __init__(self, at, n):
        self.at, self.runs = at, at / 'runs'
        self.folder = self.runs / 'batches' / 'bx'
        (at / 'site').mkdir()
        (at / 'site' / 'sitecustomize.py').write_text(FAKE)
        pdf = figures_pdf(at / 'p.pdf', n=2)
        (at / 'books.txt').write_text(''.join(f'b{i} {pdf}\n' for i in range(n)))
        self.log = at / 'sent.log'
        self.log.write_text('')
        self.price = {'prompt': '0.000002', 'completion': '0.00001'}

    def start(self, limit, *, credit=100, does='breaks', **more):
        """One start of the batch. Returns (what it said, how many requests went out)."""
        before = self.sent()
        (self.at / 'fake.json').write_text(
            json.dumps({'log': str(self.log), 'credit': credit, 'does': does, 'price': self.price})
        )
        kw = {'RUNS_DIR': self.runs, 'AUTO': 1, 'INTAKE': 'off', 'BATCH_MAX_USD': f'{limit:.6f}', 'JOBS': 4, 'KEEP': 1}
        kw |= {'PYTHONPATH': self.at / 'site', 'BATCH_FAKE': self.at / 'fake.json', 'MODEL': MODEL}
        e = env(**{**kw, **more})
        for name in ('https_proxy', 'http_proxy', 'HTTPS_PROXY', 'HTTP_PROXY', 'FROM', 'REVIEW'):
            e.pop(name, None)
        r = subprocess.run(
            ['bash', 'batch_api.sh', 'bx', str(self.at / 'books.txt')],
            cwd=HERE,
            env=e,
            capture_output=True,
            text=True,
            timeout=300,
        )
        return r.stdout + r.stderr, self.sent() - before

    def sent(self):
        return len(self.log.read_text().splitlines())

    def risked(self):
        return costs.batch_spent(str(self.folder))['usd'] + RB.batch_not_known(str(self.folder))

    def worst(self):
        """What one request can cost: an estimate, stopped by a limit that is too low."""
        said, sent = self.start(0.01)
        assert sent == 0 and 'more than the limit of $0.01 per batch' in said, said
        return json.loads((self.folder / 'b0' / 'run.json').read_text())['estimate']['worst_case_exact_usd']


@pytest.fixture
def batch(tmp_path, monkeypatch):
    monkeypatch.delenv('BOOK_MAX_USD', raising=False)  # the usual $50 for each PDF
    return lambda n: Batch(tmp_path, n)


# ------------------------------------------------------------------ the scripts
def test_a_lost_request_is_not_sent_again_past_the_batch_limit(batch):
    """One PDF of about $0.50 in a batch of 1.7 times that, $50 for each PDF: a second try would risk twice the PDF."""
    b = batch(1)
    worst = b.worst()
    said, sent = b.start(1.7 * worst)
    assert sent == 1, said
    assert 'the limits have no room for another try' in (b.folder / 'b0.log').read_text()
    assert b.risked() == pytest.approx(worst, abs=1e-9)
    # started again: what the lost request may have cost still counts
    said, sent = b.start(1.7 * worst, RETRY=1)
    assert sent == 0 and 'for earlier AI requests whose charge is not known, more than the limit' in said, said
    said, sent = b.start(2.7 * worst, RETRY=1)
    assert sent == 1 and 'Charges Not Known: Up to $' in said and b.risked() == pytest.approx(2 * worst, abs=1e-9), said


@pytest.mark.parametrize(
    'text', ['{', '3', '{}', '[{"name": "gone", "cost_usd": "1"}]', '[{"name": "gone", "cost_usd": null}]']
)
def test_nothing_is_sent_when_the_costs_in_the_trash_cannot_be_read(batch, text):
    """The script's own check: a batch may be started by hand, or wait in the app's list while the file is damaged."""
    b = batch(1)
    b.folder.mkdir(parents=True)
    trashed = b.folder / 'trashed.json'
    trashed.write_text(text)
    said, sent = b.start(200)
    why = damage.batch_costs(str(b.folder), terminal=True).text
    assert sent == 0 and f'stopped: {why}' in said and 'Traceback' not in said, said
    trashed.write_text('[{"name": "gone", "cost_usd": 0.1}]')
    said, sent = b.start(200, RETRY=1)
    assert sent == 2 and 'Already Spent in This Batch: $0.10' in said, said  # the request and its second try


def test_the_apps_own_batch_limit_lets_a_batch_go_on_after_a_lost_request(batch):
    """The app sets BATCH_MAX_USD to what it showed (costs.batch()), and batch_api.sh checks it with the lost request counted."""
    b = batch(2)
    worst = b.worst()
    b.start(2 * worst)
    assert b.sent() == 2 and b.risked() == pytest.approx(2 * worst, abs=1e-9)
    said, sent = b.start(0.01, RETRY=1)  # its new estimate
    assert sent == 0, said
    shown = costs.batch([str(b.folder / n) for n in ('b0', 'b1')], limit=50, folder=str(b.folder))
    assert shown['not_known_usd'] == pytest.approx(2 * worst, abs=1e-9) and shown['spent_usd'] == 0
    bounds = {k: f'{v:.2f}' for k, v in shown['bounds'].items() if v is not None and k != 'BATCH_MAX_USD'}
    said, sent = b.start(shown['bounds']['BATCH_MAX_USD'], RETRY=1, **bounds)
    assert sent == 2 and b.risked() == pytest.approx(4 * worst, abs=1e-9), said
    assert b.risked() <= shown['bounds']['BATCH_MAX_USD']


def test_a_lost_request_is_sent_again_when_the_batch_has_room(batch):
    b = batch(1)
    worst = b.worst()
    said, sent = b.start(2 * worst)
    assert sent == 2 and b.risked() == pytest.approx(2 * worst, abs=1e-9), said


def test_a_request_turned_down_for_now_is_sent_again_without_room(batch):
    b = batch(1)
    said, sent = b.start(b.worst(), does='busy')
    assert sent == 2 and b.risked() == 0, said


@pytest.mark.parametrize('tight', ['batch', 'credit'])
def test_pdfs_side_by_side_share_the_batch_limit_and_the_credit(batch, tight):
    """Four at once, each losing every request, with room for one second try and a half."""
    b = batch(4)
    worst = b.worst()
    room = 5.5 * worst
    said, sent = b.start(room if tight == 'batch' else 200, credit=room if tight == 'credit' else 100)
    assert sent == 5 and b.risked() == pytest.approx(5 * worst, abs=1e-9) and b.risked() <= room, said


@pytest.mark.parametrize('tight', ['batch', 'credit'])
@pytest.mark.parametrize(
    'each, pdfs, room, sends',
    [
        (0.00004, 1, 0.00006, 1),
        (0.600049, 1, 0.6, 0),
        (0.600049, 1, 1.20006, 1),
        (0.600049, 1, 1.200098, 2),
        (0.600049, 2, 1.800146, 2),
        (0.600049, 2, 1.800147, 3),
    ],
)
def test_the_parts_hold_to_the_millionth(batch, each, pdfs, room, sends, tight):
    """What each PDF can cost is not rounded to fewer places on its way from decide.py to its part and back."""
    b = batch(pdfs)
    b.price = {'prompt': '0', 'completion': repr(each / 48000)}  # 48,000 tokens for each work order
    said, sent = b.start(room if tight == 'batch' else 200, credit=room if tight == 'credit' else 100)
    assert sent == sends, said
    assert b.risked() == pytest.approx(sends * each, abs=1e-9) and b.risked() <= room
    if sends:
        assert json.loads((b.folder / 'b0' / 'run.json').read_text())['estimate']['worst_case_exact_usd'] == each
    else:
        assert 'stopped: this batch could cost up to $0.61, more than the' in said, said


@pytest.mark.parametrize('pdfs, cap, sends', [(1, 1.0, 0), (1, 1.000001, 1), (2, 2.0, 0), (2, 2.000001, 2)])
def test_what_a_batch_spent_before_is_never_rounded_down(batch, pdfs, cap, sends):
    """A charge can have more places than six: 0.9999604 + 0.00004 is over $1.00. Two of them are 2.0000008, so $2.000001 has room."""
    b = batch(pdfs)
    b.price = {'prompt': '0', 'completion': repr(0.00004 / 48000)}
    said, sent = b.start(0.00001)
    assert sent == 0, said
    for i in range(pdfs):
        (b.folder / f'b{i}' / 'attempts.json').write_text(json.dumps([{'cost_usd': 0.9999604}]))
    said, sent = b.start(cap, RETRY=1)
    assert sent == sends, said
    assert round(pdfs * 0.9999604 + RB.batch_not_known(str(b.folder)), 9) <= cap


def paid_before(at, state, cost):
    """A PDF of the batch that is not sent again: finished (record.json, with the total rounded, as older ones have it) or waiting for review. Only what the
    limits read is there: the summary, after the requests, can't be written from it."""
    run = {'usage': {'cost_usd': cost}}
    if state == 'finished':
        folder(at, record={'run': run, 'cost_total_usd': round(cost, 6), 'document': {}, 'earlier_attempts': []})
    else:
        folder(at, run=run, response={}, **{'workorder.ai': {}})


@pytest.mark.parametrize('state', ['finished', 'waiting for review'])
@pytest.mark.parametrize(
    'before, cost, each, cap, sends',
    [
        (1, 0.9999604, 0.00004, 1.0, 0),
        (1, 0.9999604, 0.00004, 1.000001, 1),
        (1, 0.99996, 0.00004, 1.0, 1),  # an exact fit
        (3, 0.1333174, 0.600049, 1.0, 0),
        (3, 0.1333174, 0.600049, 1.000002, 1),
        (3, 0.1333004, 0.30005, 1.0, 1),
        (3, 0.1333004, 0.30005, 1.000001, 1),
        (3, 0.1333004, 0.30005, 1.000002, 2),
        (3, 0.1333004, 0.30005, 1.000003, 2),
        (3, 0.1333, 0.30005, 1.0, 2),  # an exact fit, its second try included
    ],
)
def test_what_the_other_pdfs_paid_counts_to_the_last_place(batch, state, before, cost, each, cap, sends):
    """PDFs that this start skips: their charges are added up as they were and rounded up once. Every request ends in a 504."""
    b = batch(before + 1)
    b.price = {'prompt': '0', 'completion': repr(each / 48000)}
    for i in range(1, before + 1):
        paid_before(b.folder / f'b{i}', state, cost)
    said, sent = b.start(cap, does='504', RETRY=1)
    assert said.count('already finished' if state == 'finished' else 'waiting for review, skipped') == before, said
    assert sent == sends, said
    assert RB.not_known(str(b.folder / 'b0')) == pytest.approx(sends * each, abs=1e-9)
    assert round(before * cost + sends * each, 9) <= cap
    if not sends:
        assert f'more than the limit of ${cap:.2f} per batch' in said, said


@pytest.mark.parametrize('fee, counted, sends', [(0.0099600004, 0.999961, 0), (0.00996, 0.99996, 1)])
def test_a_charge_to_the_providers_own_account_counts_to_the_last_place(batch, fee, counted, sends):
    """A key that bills the AI provider's own account: OpenRouter's fee and the provider's $0.99 are added up as they are. The request would
    cost $0.00004, and only an exact fit has room for it."""
    usage = {'cost': fee, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 0.99}}
    cost = firstrequest.usage_of(usage)['cost_usd']
    assert cost == pytest.approx(fee + 0.99, abs=1e-12) and RB.rounded_up(cost) == counted
    b = batch(2)
    b.price = {'prompt': '0', 'completion': repr(0.00004 / 48000)}
    paid_before(b.folder / 'b1', 'waiting for review', cost)
    said, sent = b.start(1.0, does='504', RETRY=1)
    assert sent == sends, said
    assert round(fee + 0.99 + sends * 0.00004, 12) <= 1.0


STEPS = {
    'page readings': ('page_reads_run.json', lambda paid: {'cost_usd': paid, 'pages': []}),
    'language step': ('language_run.json', lambda paid: {'cost_usd': paid, 'requests': []}),
    'language of the scans': (
        '_intake/ai_lang_suggestion.json',  # its cost_usd has six places, the call itself all of them
        lambda paid: {'cost_usd': round(paid, 6), 'calls': [{'attempt': 1, 'cost': paid}]},
    ),
}


@pytest.mark.parametrize('step', STEPS)
@pytest.mark.parametrize('paid, limit, sends', [(0.9999604, 1.0, 0), (0.9999604, 1.000001, 1), (0.99996, 1.0, 1)])
def test_what_the_pdfs_other_steps_paid_counts_to_the_last_place(batch, step, paid, limit, sends):
    b = batch(1)
    b.price = {'prompt': '0', 'completion': repr(0.00004 / 48000)}
    name, made = STEPS[step]
    (b.folder / 'b0' / name).parent.mkdir(parents=True)
    (b.folder / 'b0' / name).write_text(json.dumps(made(paid)))
    said, sent = b.start(50, does='504', RETRY=1, BOOK_MAX_USD=f'{limit:.6f}')
    assert sent == sends, said
    estimate = json.loads((b.folder / 'b0' / 'run.json').read_text())['estimate']
    assert estimate['spent_before_usd'] == RB.rounded_up(paid) == costs.actual(str(b.folder / 'b0'))['usd']
    if not sends:
        log = (b.folder / 'b0.log').read_text()
        assert 'refusing' in log and 'more than' in log, log


def test_a_run_that_was_killed_keeps_its_worst_case(batch):
    b = batch(1)
    worst = b.worst()
    said, sent = b.start(1.5 * worst, does='dies')
    assert sent == 1 and b.risked() == pytest.approx(worst, abs=1e-9), said
    said, sent = b.start(1.5 * worst, RETRY=1)
    assert sent == 0 and 'charge is not known' in said, said
    assert b.risked() == pytest.approx(worst, abs=1e-9)


def test_the_real_limits_of_a_second_try_with_twice_the_room_stay_within_the_part(batch):
    """The app gives a cut-off request's second try the limit per PDF of the Settings page (FIGURE_RETRY_BOOK_MAX_USD)."""
    b = batch(1)
    worst = b.worst()
    b.start(1.5 * worst, FIGURE_RETRY_BOOK_MAX_USD='50.00', BOOK_MAX_USD=f'{worst:.6f}')
    log = (b.folder / 'b0.log').read_text()
    assert (
        f'the ${worst:.6f}'.rstrip('0') in log and json.loads((b.folder / RB.SHARES).read_text())['b0'] <= 1.5 * worst
    )


def test_without_its_part_a_pdf_is_not_sent(batch, tmp_path):
    """The lines of batch_api.sh themselves, on a batch folder without the file."""
    sh = open(os.path.join(HERE, 'batch_api.sh'), encoding='utf-8').read()
    block = re.search(r'\n( +most=\$\(python3.*?)\n +export APP_BOOK_MAX_USD', sh, re.S).group(1)
    script = f'B={tmp_path}; name=b0; log=$B/b0.log; BOOK_MAX_USD=50\n{block}\necho sent'
    r = subprocess.run(['bash', '-c', script], cwd=HERE, env=env(), capture_output=True, text=True)
    assert 'FAILED' in r.stdout and 'sent' not in r.stdout and 'not started' in (tmp_path / 'b0.log').read_text()


# ------------------------------------------------------------------ the parts
def test_a_pdf_never_gets_a_second_try_that_the_batch_cannot_hold():
    assert RB.shares({'a': (0.0, 0.6)}, 1.0, 50) == {'a': 1.0}
    assert not RB.room_to_send_again(0.0, 0.6, 0.6, RB.shares({'a': (0.0, 0.6)}, 1.0, 50)['a'])


def test_the_parts_are_never_more_than_what_is_left():
    rnd = random.Random(7)
    for _ in range(3000):
        names = [f'b{i}' for i in range(rnd.randint(1, 12))]
        jobs = {n: (round(rnd.choice([0, rnd.random() * 5]), 6), round(rnd.random() * 3, 4)) for n in names}
        most = sum(m for _, m in jobs.values())
        left, limit = round(most + rnd.choice([0, rnd.random() * 10]), 6), 60.0
        parts = RB.shares(jobs, left, limit)
        assert sum(parts[n] - jobs[n][0] for n in names) <= left + 1e-9
        assert all(parts[n] >= round(sum(jobs[n]), 6) - 1e-9 for n in names)  # its first tries always fit


def test_the_parts_hold_amounts_of_six_places_exactly():
    rnd = random.Random(11)
    for _ in range(3000):
        jobs = {f'b{i}': (rnd.randrange(10**6) / 1e6, rnd.randrange(1, 10**6) / 1e6) for i in range(rnd.randint(1, 9))}
        needed = sum(round(most * 1e6) for _, most in jobs.values())
        left = needed + rnd.choice([0, 1, rnd.randrange(10**6)])
        parts = RB.shares(jobs, left / 1e6, 60.0)
        new = {name: round(parts[name] * 1e6) - round(jobs[name][0] * 1e6) for name in jobs}
        assert sum(new.values()) <= left
        assert all(new[name] >= round(most * 1e6) for name, (_, most) in jobs.items())


def test_the_part_has_room_for_what_the_pdf_counts_itself(tmp_path, monkeypatch):
    """decide.py and lib/costs.py both round what was spent up, so the first try still fits its part."""
    monkeypatch.delenv('BOOK_MAX_USD', raising=False)
    monkeypatch.delenv('FIGURE_RETRY_BOOK_MAX_USD', raising=False)
    run = {'estimate': {'worst_case_total_usd': 0.6001, 'worst_case_exact_usd': 0.600049, 'spent_before_usd': 0.012346}}
    folder(tmp_path / 'a', run=run, attempts=[{'cost_usd': 0.0123454}])
    assert costs.actual(str(tmp_path / 'a'))['usd'] == 0.012346
    RB.write_shares(str(tmp_path), {'a': 0.600049}, 0.600049)
    part = json.loads((tmp_path / RB.SHARES).read_text())['a']
    assert part == 0.612395 and RB.fits(0.012346 + 0.600049, part)
    assert not RB.room_to_send_again(0.012346, 0.600049, 0.600049, part)


def test_a_part_is_never_more_than_the_limit_per_pdf():
    assert RB.shares({'a': (0.0, 0.6), 'b': (4.8, 0.6)}, math.inf, 5) == {'a': 5, 'b': 5}


def test_the_credit_is_a_limit_too():
    assert RB.within_credit(5, 1.0, None) == 5 and RB.within_credit(5, 1.0, 0.5) == 1.5
    assert RB.within_credit(5, 1.0, 0.5000009) == 1.5  # never rounded up


@pytest.mark.parametrize(
    'amount, up, down, four',
    [
        (0, 0, 0, 0),
        (0.0000004, 0.000001, 0, 0.0001),
        (0.00004, 0.00004, 0.00004, 0.0001),
        (0.600049, 0.600049, 0.600049, 0.6001),
        (0.6000499, 0.60005, 0.600049, 0.6001),
        (0.1 + 0.2, 0.3, 0.3, 0.3),  # a hair over in floating point
        (100 - 99.4, 0.6, 0.6, 0.6),  # and a hair under
        (math.inf, math.inf, math.inf, None),
    ],
)
def test_an_amount_is_rounded_to_the_safe_side(amount, up, down, four):
    assert (RB.rounded_up(amount), RB.rounded_down(amount)) == (up, down)
    if four is not None:
        assert RB.shown(amount) == four
        assert RB.rounded_up(up) == up == RB.rounded_down(up)  # the record of an estimate is the same amount


def test_an_estimate_from_before_the_exact_amount_was_kept_is_read():
    assert RB.exact_worst({'worst_case_total_usd': 0.6001}) == 0.6001
    assert RB.exact_worst({'worst_case_total_usd': 0.6001, 'worst_case_exact_usd': 0.600049}) == 0.600049
    assert RB.exact_worst({'worst_case_total_usd': 0.0, 'worst_case_exact_usd': 0.0}) == 0


def test_a_part_has_room_for_steps_that_are_each_rounded_up(tmp_path, monkeypatch):
    """decide.py adds up what each step has spent, each rounded up: here 0.000004 for 0.0000016. The part starts from that."""
    monkeypatch.delenv('BOOK_MAX_USD', raising=False)
    monkeypatch.delenv('FIGURE_RETRY_BOOK_MAX_USD', raising=False)
    little = {'cost_usd': 0.0000004}
    at = folder(tmp_path / 'a', attempts=[little], page_reads_run=little, language_run=little)
    folder(tmp_path / 'a' / '_intake', ai_lang_suggestion=little)
    counted = RB.rounded_up(0.0000004 + costs.pages_paid(at) + costs.language_paid(at) + costs.ocr_lang_paid(at))
    folder(tmp_path / 'a', run={'estimate': {'worst_case_exact_usd': 0.6, 'spent_before_usd': counted}})
    assert (counted, costs.actual(at)['usd'], RB.rounding(str(tmp_path), ['a'])) == (0.000004, 0.000002, 0.000002)
    assert costs.book_spent(at) == counted
    RB.write_shares(str(tmp_path), {'a': 0.6}, 0.6)
    assert json.loads((tmp_path / RB.SHARES).read_text())['a'] == 0.600004


@pytest.mark.parametrize('cost, total', [(0.1333004, 0.399902), (0.1333174, 0.399953), (0.1333, 0.3999)])
def test_a_batch_adds_up_what_was_paid_before_it_rounds(tmp_path, cost, total):
    """A finished PDF, one waiting for review, and one stopped before its answer: rounded for each, it would be 0.399903 or 0.3999."""
    folder(
        tmp_path / 'a', record={'run': {'usage': {'cost_usd': cost}}, 'cost_total_usd': round(cost, 6), 'document': {}}
    )
    folder(tmp_path / 'b', run={'usage': {'cost_usd': cost}})
    folder(tmp_path / 'c', attempts=[{'cost_usd': cost}])
    folder(tmp_path / 'd', run={'usage': {'cost_usd': 9}, 'response_from': 'elsewhere'})  # not paid for here
    places = [str(tmp_path / n) for n in 'abcd']
    assert costs.batch_spent(str(tmp_path))['usd'] == total == costs.batch(places)['spent_usd']
    at = costs.batch(places, limit=total, folder=str(tmp_path))
    assert at['spent_usd'] == at['could_cost_usd'] == total and at['fits']['batch']
    assert not costs.batch(places, limit=RB.rounded_down(total - 1e-6), folder=str(tmp_path))['fits']['batch']


@pytest.mark.parametrize('estimate', [None, '', '{"schema": ', '[]'], ids=['missing', 'empty', 'cut off', 'a list'])
def test_only_a_pdf_with_its_saved_answer_adds_nothing(tmp_path, estimate):
    """A batch over its limit goes on when the PDFs left send nothing. One whose estimate is missing or can't be read may send something."""
    folder(tmp_path / 'done', record={'run': {'usage': {'cost_usd': 2}}, 'cost_total_usd': 2, 'document': {}})
    saved, unknown = folder(tmp_path / 'saved', workorder={}, response={}), folder(tmp_path / 'unknown')
    if estimate is not None:
        (tmp_path / 'unknown' / 'estimate.json').write_text(estimate)
    free = costs.batch([saved], limit=1, folder=str(tmp_path))
    assert (free['spent_usd'], free['sends'], free['fits']['batch']) == (2, False, True)
    for left in ([unknown], [saved, unknown]):
        at = costs.batch(left, limit=1, folder=str(tmp_path))
        assert at['books'][-1]['adds_usd'] is None and at['sends'] and not at['fits']['batch']


def test_several_requests_are_added_up_from_their_own_charges(tmp_path):
    """run.usage and each later request's row are rounded up (figpasses.add_usage); the calls are not, and report.py's total isn't either. Here
    the third request was sent twice."""
    one = {'cost_usd': 0.1000004}
    rows = [{'pass': '1', 'usage': one}]
    for number, tries in (('2', 1), ('3', 2)):
        usage = {}
        for _ in range(tries):
            usage = figpasses.add_usage(usage, one)
        rows.append({'pass': number, 'usage': usage, 'calls': [{'attempt': i + 1, 'usage': one} for i in range(tries)]})
    assert [row['usage']['cost_usd'] for row in rows[1:]] == [0.100001, 0.200002]  # never less than was paid
    total = {}
    for row in rows:
        total = figpasses.add_usage(total, row['usage'])
    assert total == {'cost_usd': 0.400004}
    reused = {'pass': '4', 'usage': {'cost_usd': 0, 'reused': 'x'}, 'calls': [{'usage': {'cost_usd': 9}}]}
    run = {'usage': total, 'passes': [*rows, reused]}
    at = folder(tmp_path / 'a', run=run)
    done = folder(tmp_path / 'b', record={'run': run, 'cost_total_usd': 0.4000016, 'document': {}})
    assert costs.actual(at)['usd'] == costs.actual(done)['usd'] == costs.book_spent(at) == 0.400002  # 0.4000016
    other = folder(tmp_path / 'c', run={'usage': {'cost_usd': 0.7}, 'passes': rows})  # rows that don't add up to it
    assert costs.actual(other)['usd'] == costs.book_spent(other) == 0.7


# ------------------------------------------------------------------ what is not known
def folder(at, **files):
    at.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        (at / f'{name}.json').write_text(json.dumps(value))
    return str(at)


def test_every_charge_that_is_not_known_counts_once(tmp_path):
    calls = [{'worst_usd': 0.3}, {'usage': {'cost_usd': 0.1}}]
    passes = [{'pass': '1', 'usage': {'reused': 'x'}, 'calls': [{'worst_usd': 9}]}, {'pass': '2', 'calls': calls}]
    flying = {'in_flight': [{'pass': '3', 'worst_usd': 0.5, 'paid_usd': 0.02}]}
    rows = [{'cost_usd': None, 'worst_usd': 0.4}, {'cost_usd': 0.7}]
    pages, language = {'pages': [{'worst_usd': 0.05}]}, {'requests': [{'worst_usd': 0.06}]}
    run = {'passes': passes, 'figure_passes': flying}
    want = pytest.approx(0.3 + 0.52 + 0.4 + 0.05 + 0.06)
    a = folder(tmp_path / 'a', run=run, attempts=rows, page_reads_run=pages, language_run=language)
    record = {'run': run, 'earlier_attempts': rows, 'page_reads': pages, 'language_run': language}
    b = folder(tmp_path / 'b', record=record)
    assert RB.not_known(a) == RB.not_known(b) == want
    assert RB.batch_not_known(str(tmp_path)) == pytest.approx(2 * 1.33)
    c = folder(tmp_path / 'c', run={'charge_not_known': {'worst_usd': 0.6}, 'response_from': 'elsewhere'})
    assert RB.not_known(c) == 0 and RB.not_known(folder(tmp_path / 'd')) == 0


def test_the_steps_after_the_work_order_have_that_much_less(tmp_path, capsys):
    at = folder(tmp_path / 'a', run={'charge_not_known': {'worst_usd': 0.6}}, attempts=[{'worst_usd': 0.4}])
    assert RB.after_work_order(at, 5) == 4.4  # attempts.json is in costs.book_spent() already
    RB.main(['later', at, '5'])
    RB.main(['later', folder(tmp_path / 'b', run={'usage': {'cost_usd': 1}}), '5'])
    RB.main(['default'])
    assert capsys.readouterr().out == '4.40\n50.00\n'
