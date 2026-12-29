"""test_credit.py: "Check credit again" and the credit's reasons (U8, #45, Patrick 2026-11-07). No network: webapp/credit.py's
HTTP calls are replaced; no key is read or printed.

    python -m pytest tests/test_credit.py -q
"""

import os, sys, json, io, urllib.error
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs  # noqa: E402
from webapp import credit as CR  # noqa: E402
from webapp import spend as SP, batches as BT, books as BK, jobs  # noqa: E402
from test_webapp import setup, settings  # noqa: E402,F401
from test_spend import run_folder  # noqa: E402


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


@pytest.mark.parametrize(
    'raise_,want',
    [
        (urllib.error.HTTPError('u', 401, 'Unauthorized', {}, None), 'refused'),
        (urllib.error.URLError('no route'), 'unreachable'),
        (TimeoutError(), 'unreachable'),
        (urllib.error.HTTPError('u', 500, 'Server', {}, None), 'error'),
    ],
)
def test_why_the_credit_couldnt_be_read(monkeypatch, raise_, want):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-test')

    def boom(*a, **k):
        raise raise_

    monkeypatch.setattr(CR.urllib.request, 'urlopen', boom)
    assert CR.check() == (None, want)


def test_the_credit_is_the_smaller_of_the_two(monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-test')
    answers = iter([{'data': {'limit_remaining': 7.5}}, {'data': {'total_credits': 30, 'total_usage': 9.11}}])
    monkeypatch.setattr(CR.urllib.request, 'urlopen', lambda *a, **k: Resp(json.dumps(next(answers)).encode()))
    assert CR.check() == (7.5, None)


def test_the_keys_limit_alone_is_said_to_be_that(setup, monkeypatch):
    """OpenRouter gives the account's balance to some keys only (HTTP 403 to the others). The key's limit is then all that is
    known: the figure still counts in every check, and each page says what it is. A balance that was read adds no words."""
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-test')
    s = settings(setup)

    def answer(req, timeout=None):
        if req.full_url.endswith('/key'):
            return Resp(json.dumps({'data': {'limit_remaining': 30.35}}).encode())
        raise urllib.error.HTTPError('u', 403, 'Forbidden', {}, None)

    monkeypatch.setattr(CR.urllib.request, 'urlopen', answer)
    assert CR.check() == (30.35, None) and isinstance(CR.check()[0], costs.KeyLimit)
    SP.check_credit(s)
    said = "Up to $30.35 (the limit of the app's key; the account may hold less)"
    from webapp import prefs as PF
    import html

    assert f'Credit: {said}, checked ' in html.unescape(PF.page(s))
    R = run_folder(setup, credit=None)
    est = costs.estimate(str(R), credit_read=SP.credit_read(s))  # the app's own read
    assert est['credit_usd'] == 30.35 and est['blocked'] is None and est['credit_note'] == costs.KEY_LIMIT_NOTE
    whole = costs.estimate(str(run_folder(setup, label='l2', credit=30.35)))
    assert 'credit_note' not in whole
    marked = costs.estimate(
        str(run_folder(setup, label='l3', credit=30.35, credit_is_key_limit=True))
    )  # the estimate's own read
    assert marked['credit_note'] == costs.KEY_LIMIT_NOTE and marked['fingerprint'] == whole['fingerprint']
    assert json.loads(json.dumps(marked))['credit_usd'] == 30.35
    both = costs.batch([str(setup / 'runs' / 'bk' / 'l3')])
    assert both['credit_usd'] == 30.35 and both['credit_note'] == costs.KEY_LIMIT_NOTE
    assert 'credit_note' not in costs.batch([str(setup / 'runs' / 'bk' / 'l2')])
    for f, calls in (
        ('panel.js', ('credit(e.credit_usd, e)', 'credit(d.usd, d)')),
        ('batch.js', ('credit(T.credit_usd, T)', 'credit(d.usd, d)')),
    ):
        js = open(os.path.join(HERE, 'webapp', f), encoding='utf-8').read()
        assert (
            all(c in js for c in calls)
            and "d.credit_note ? 'Up to ' + usd(x) + ' (' + d.credit_note + ')' : usd(x)" in js
        )


BYOK = {
    'limit': 50,
    'limit_remaining': 30,
    'include_byok_in_limit': True,
    'byok_usage': 20,
    'usage': 0,
    'effective_budget': {
        'scope': 'key_limit',
        'limit_usd': 50,
        'spend_usd': 20,
        'remaining_usd': 30,
        'include_byok': True,
    },
}
EMPTY = {'total_credits': 0, 'total_usage': 0.01}


@pytest.mark.parametrize(
    'key,account,usd,limit_only',
    [
        (BYOK, EMPTY, 30, True),
        ({'limit_remaining': 30, 'include_byok_in_limit': True}, EMPTY, 30, True),  # each sign of BYOK alone
        ({'limit_remaining': 30, 'effective_budget': {'include_byok': True}}, EMPTY, 30, True),
        ({'limit_remaining': 30, 'byok_usage': 20}, EMPTY, 30, True),
        (
            {'limit_remaining': 30, 'byok_usage': 20},
            {'total_credits': 5, 'total_usage': 5.01},
            30,
            True,
        ),  # prepaid credit used up
        (
            BYOK,
            {'total_credits': 10, 'total_usage': 5},
            30,
            True,
        ),  # the provider is billed: a small balance doesn't hold it
        (
            {'limit_remaining': 30, 'include_byok_in_limit': True, 'byok_usage': 0},
            {'total_credits': 10, 'total_usage': 5},
            5,
            False,
        ),  # the setting alone, on a prepaid key
        (
            {'limit_remaining': 30, 'include_byok_in_limit': True, 'byok_usage': 0},
            {'total_credits': 5, 'total_usage': 5.01},
            0,
            False,
        ),
        ({**BYOK, 'limit_remaining': -0.004}, EMPTY, 0, True),
        ({**BYOK, 'limit_remaining': -0.0}, EMPTY, 0, True),
        (
            {'limit_remaining': None, 'byok_usage': 20},
            {'total_credits': 10, 'total_usage': 5},
            5,
            False,
        ),  # no limit: the balance is the only figure
        ({'limit_remaining': 50}, {'total_credits': 5, 'total_usage': 0}, 5, False),  # ordinary prepaid keys, as before
        ({'limit_remaining': None}, {'total_credits': -0.0, 'total_usage': 0}, 0, False),
        (
            {'limit_remaining': 50, 'include_byok_in_limit': False, 'byok_usage': 0, 'effective_budget': None},
            {'total_credits': 10, 'total_usage': 9.5},
            0.5,
            False,
        ),
        ({'limit_remaining': None}, {'total_credits': 10, 'total_usage': 9.5}, 0.5, False),
        ({'limit_remaining': 50}, EMPTY, 0, False),
    ],
)
def test_an_own_provider_key_isnt_held_to_an_empty_prepaid_balance(setup, monkeypatch, key, account, usd, limit_only):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-test')
    s = settings(setup)
    monkeypatch.setattr(
        CR.urllib.request,
        'urlopen',
        lambda req, timeout=None: Resp(
            json.dumps({'data': key if req.full_url.endswith('/key') else account}).encode()
        ),
    )
    got, why = CR.check()
    assert (
        got == pytest.approx(usd)
        and why is None
        and isinstance(got, costs.KeyLimit) is limit_only
        and not f'{got:.2f}'.startswith('-')
    )
    SP.check_credit(s)
    est = costs.estimate(str(run_folder(setup, worst=0.8, credit=None)), credit_read=SP.credit_read(s))
    assert (est['blocked'] is None) is (usd >= 0.8) and est.get('credit_note') == (
        costs.KEY_LIMIT_NOTE if limit_only else None
    )


@pytest.mark.parametrize(
    'key',
    [
        {'limit': None, 'limit_remaining': None, 'byok_usage': 20},
        {'limit_remaining': None, 'include_byok_in_limit': True},
    ],
)
@pytest.mark.parametrize('account', [EMPTY, {'total_credits': 0, 'total_usage': 0}, None])
def test_an_own_provider_key_without_a_limit_has_no_figure(setup, monkeypatch, key, account):
    """Nothing says what is left: never "$0.00", and the app still holds a paid run back, with a reason of its own."""
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-test')
    s = settings(setup)

    def answer(req, timeout=None):
        if account is None and not req.full_url.endswith('/key'):
            raise urllib.error.HTTPError('u', 403, 'Forbidden', {}, None)  # the balance isn't given to every key
        return Resp(json.dumps({'data': key if req.full_url.endswith('/key') else account}).encode())

    monkeypatch.setattr(CR.urllib.request, 'urlopen', answer)
    assert CR.check() == (None, 'no_limit')
    SP.check_credit(s)
    assert SP.credit_read(s) is None
    said = SP.credit_words(s)
    assert said == SP.CREDIT_WHY['no_limit'] and 'no spending limit' in said and '$0' not in said and 'BYOK' not in said
    assert (
        costs.estimate(str(run_folder(setup, worst=0.8, credit=None)), credit_read=SP.credit_read(s))['blocked']['code']
        == 'no_credit'
    )


def test_the_command_lines_credit_keeps_an_answer_without_a_limit():
    """decide.py reads the two answers as webapp/credit.py does (the module can't be imported: it runs)."""
    same = "name = url.rsplit('/', 1)[1] data[name] = d v = pick(d)"  # three lines of the source
    for f in ('decide.py', 'webapp/credit.py'):
        assert same in ' '.join(open(os.path.join(HERE, f), encoding='utf-8').read().split()), f


def test_no_key(monkeypatch):
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    monkeypatch.setattr(CR, 'HERE', '/')  # no .env above /
    assert CR.check() == (None, 'no_key')


def test_check_credit_again_lets_a_batch_start(setup, monkeypatch):
    """A batch whose estimates couldn't read the credit: the page says why and offers "Check credit again"; a read that
    works (and fits) brings "Start remediation" back, through the same checks; the fingerprint doesn't change."""
    s = settings(setup)
    for n in ('a', 'b'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(b'%PDF-1.4 ' + n.encode())
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)], 'B2')
    for j in js:
        R = run_folder(setup, name='batches', label='B2/' + j['run'].split('/')[-1], worst=0.5, credit=None)
        jobs.update(s['jobs'], j['id'], status='done')
    st = BT.state(s, 'B2')
    assert st['phase'] == 'ready' and st['spend'] == {'ok': False, 'why': SP.CREDIT_WHY[None], 'code': 'no_credit'}
    fp = st['fingerprint']
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (None, 'refused'))
    SP.check_credit(s)
    assert BT.state(s, 'B2')['spend']['why'] == SP.CREDIT_WHY['refused'] and 'revoked' in SP.CREDIT_WHY['refused']
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (20.89, None))
    SP.check_credit(s)
    st = BT.state(s, 'B2')
    assert (
        st['spend'] == {'ok': True, 'why': None, 'code': None}
        and st['totals']['credit_usd'] == 20.89
        and st['fingerprint'] == fp
    )
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (0.6, None))  # not enough: the paid rule still refuses
    SP.check_credit(s)
    assert BT.state(s, 'B2')['spend']['code'] == 'credit'


def test_the_advice_fits_the_reason():
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert (
        "s.spend.code === 'no_credit'" in js
        and 'Check credit again' in js
        and 'raise the limit or add credit' not in js
    )
    pj = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert (
        "s.spend.code === 'no_credit'" in pj
        and 'id="pp-credit" data-act="credit">Check credit again' in pj
        and "batch: 'Batch'" in pj
    )


# ------------------------------------------------------------------ U4: designed stops, and codes only under "Details"
def test_designed_stops_are_never_failed(setup):
    from webapp import runs as RN

    s = settings(setup)
    R = setup / 'runs' / 'bk' / 'r1'
    R.mkdir(parents=True)

    def view(**kw):
        j = jobs.create(s['jobs'], kw.pop('kind', 'estimate'), 'bk/r1', ['true'], {}, R=str(R))
        jobs.update(s['jobs'], j['id'], **kw)
        return RN.job_view(s, jobs.load(s['jobs'], j['id']))

    a = view(status='failed', exit=4)  # stopped to ask the language
    assert (
        a['status'] == 'done'
        and a['reason'] is None
        and a['detail'] is None
        and 'stopped to ask the language' in a['result']
    )
    b = view(status='failed', exit=3)  # intake stopped the PDF for a person
    assert (
        b['status'] == 'stopped'
        and b['reason'] is None
        and 'stopped for a person' in b['result']
        and 'failed' not in b['title']
    )
    c = view(status='failed', exit=1)  # a real error: its code and log folded
    assert c['status'] == 'failed' and c['reason'] == 'The command ended with an error.' and 'exit' not in c['reason']
    assert c['detail'] == {'exit': 1, 'log': c['log']}
    d = view(kind='apply', status='failed', exit=4)  # exit 4 is a stop only for an estimate
    assert d['status'] == 'failed'
    pj = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert (
        "' Log: ' + esc(j.log)" not in pj
        and "is saved in ' + esc(j.log)" not in pj
        and '<details class="pp-details"><summary>Details</summary>' in pj
    )


def test_test_mode_keeps_a_failed_read_as_no_credit(setup, monkeypatch):
    """21-L1: in test mode a refused read is stored as it is (no credit, with its reason), never $0.00, so a run whose
    estimate has no credit stays no_credit and "Start remediation" is allowed (test mode lets no_credit through)."""
    from webapp import runs as RN

    s = settings(setup, test_reply_dir=str(setup / 'replies'))
    R = run_folder(setup, name='bk', label='l1', credit=None)
    monkeypatch.setattr(CR, 'check', lambda timeout=30: (None, 'refused'))
    d = SP.check_credit(s)
    assert d['usd'] is None and d['why'] == 'refused' and SP.credit_read(s) is None
    est = costs.estimate(str(R), 'workorder', costs.limits_of(s), credit_read=SP.credit_read(s))
    assert est['blocked']['code'] == 'no_credit'
    j = jobs.create(s['jobs'], 'estimate', 'bk/l1', ['bash', 'run_api.sh', 'x.pdf', 'bk', 'l1'], {}, R=str(R))
    jobs.update(s['jobs'], j['id'], status='done')
    st = RN.pending_state(s, 'bk/l1', str(R))
    assert st['spend']['ok'] is True  # test mode: allowed


# ------------------------------------------------------------------ V1, V2
@pytest.mark.parametrize(
    'label,want',
    [
        ('3/5 anthropic/claude-sonnet-5.5 via OpenRouter', 'sending to the AI (Claude Sonnet 5.5)'),
        ('3/5 anthropic/claude-opus-5.5 via OpenRouter', 'sending to the AI (Claude Opus 5.5)'),
        ('3/5 openai/gpt-4o via OpenRouter', 'sending to the AI (GPT-4o)'),
        ('3/5 openai/o3 via OpenRouter', 'sending to the AI (OpenAI o3)'),
        ('4/5 apply (no model)', 'applying the decisions'),
    ],
)
def test_the_ai_step_names_its_model_in_plain_words(label, want):
    """V2: the AI step names the run's own model (from its log's label, never the settings' current one) by its display name."""
    from webapp import logs

    assert logs.plain(label) == want
    assert (
        logs.now_step(
            'spend', [{'label': '3/5 anthropic/claude-sonnet-5.5 via OpenRouter', 'state': 'running', 'time': None}]
        )['words']
        == 'sending to the AI (Claude Sonnet 5.5)'
    )


def test_the_batch_running_line():
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    line = "'<p>You can leave this page while processing continues in the background.</p>'"  # a run's page and a batch's say the same
    assert (
        js.count(line) == 2 and open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read().count(line) == 1
    )
    assert (
        'being sent to the AI' not in js and 'is in the list of PDFs' not in js
    )  # each PDF's own status says where it is


def test_step_words_are_capitalized_after_running():
    """V2: "Running: Sending to the AI (Claude Sonnet 5.5)": sentence case after the label, on every page that shows it."""
    hj = open(os.path.join(HERE, 'webapp', 'home.js'), encoding='utf-8').read()
    pj = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    bp = open(os.path.join(HERE, 'webapp', 'batches.py'), encoding='utf-8').read()
    assert 'j.step.words.charAt(0).toUpperCase() + j.step.words.slice(1)' in hj
    assert 'const stepWords = j => j.step ? cap(j.step.words)' in pj
    assert """f': {st["words"][:1].upper()}{st["words"][1:]}'""" in bp
