"""test_spend.py: the cost estimate interface (lib/costs.py), the one spend gate (webapp/spend.py), the paid-path rule and
the needs-spend way out (webapp/jobs.py), New Run's names and "Try again" (webapp/newrun.py). #45, 03 §1–§7. No model:
every run.json here is synthetic, and no job here may send.

    python -m pytest tests/test_spend.py -q
"""

import ast, os, sys, json, time, hashlib, shutil, subprocess
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs  # noqa: E402
from webapp import config, jobs, spend as SP, newrun as NR, runs as RN  # noqa: E402
from test_webapp import setup, settings, fake, wait  # noqa: E402,F401

MODEL, PROMPT = SP.current_model_and_prompt()


def run_folder(
    t,
    name='bk',
    label='l1',
    worst=0.6200,
    credit=14.3,
    model=MODEL,
    prompt=PROMPT,
    passes=None,
    price='openrouter /models',
    **e,
):
    R = t / 'runs' / name / label
    (R / '_audit').mkdir(parents=True, exist_ok=True)
    (R / '_audit' / 'digest.json').write_text('{"source": {}}')
    (R / 'request.json').write_text('{"r": 1}')
    est = {
        'input_tokens': 20000,
        'images': 12,
        'image_tokens': 9000,
        'input_usd': 0.06,
        'worst_case_output_usd': 0.56,
        'worst_case_total_usd': worst,
        'cap_usd': 2.0,
        'max_tokens': 48000,
        'approximate': False,
        **e,
    }
    if credit is not None:
        est['credit_available_usd'] = credit
    if passes:
        est['passes'] = passes
    (R / 'run.json').write_text(
        json.dumps(
            {
                'model': model,
                'prompt_sha256': prompt,
                'price_source': price,
                'estimate': est,
                'ocr_words': {'sheets': 4},
            }
        )
    )
    return R


# ------------------------------------------------------------------ lib/costs.py
@pytest.mark.parametrize(
    'x,want', [(0.62, 0.63), (0.6200, 0.63), (0.61991, 0.63), (0.6198, 0.62), (1.2, 1.21), (0.0, 0.01)]
)
def test_round_up_from_the_stored_value(x, want):
    assert costs.round_up(x) == want


def test_bound_never_above_the_limit():
    assert costs.bound(0.62, 2.0) == 0.63 and costs.bound(1.999, 2.0) == 2.0 and costs.bound(5.0, 2.0) == 2.0


def test_estimate_main_shape(setup):
    R = run_folder(setup)
    e = costs.estimate(str(R))
    assert (
        e['schema'] == 'cost-estimate/1'
        and e['ceiling_usd'] == 0.62
        and e['per_call_ceiling_usd'] == 0.62
        and e['images'] == 12
        and e['sheets'] == 4
    )
    assert (
        e['blocked'] is None
        and e['fits'] == {'per_call': True, 'per_book': True, 'credit': True}
        and e['expected'] is None
    )
    assert e['bounds'] == {'MAX_USD': 0.63, 'BOOK_MAX_USD': None} and e['limits']['per_book_usd'] is None
    fp = e['fingerprint']
    (R / 'request.json').write_text('{"r": 2}')
    assert costs.estimate(str(R))['fingerprint'] != fp  # the request is covered
    R2 = run_folder(setup, label='l2', credit=99.0)  # the credit is not
    assert costs.estimate(str(R2))['fingerprint'] == fp


def test_estimate_of_63s_shape(setup):
    """#63 (alt text past 100 images): passes, a book cap and money spent before in this folder."""
    R = run_folder(
        setup,
        worst=1.9,
        passes=[{'pass': '1', 'worst_case_usd': 0.8}, {'pass': '2', 'worst_case_usd': 1.1}],
        book_cap_usd=5.0,
        spent_before_usd=0.3,
    )
    e = costs.estimate(str(R))
    assert e['per_call_ceiling_usd'] == 1.1 and e['requests'] == 2 and e['spent_before_usd'] == 0.3
    assert e['bounds'] == {'MAX_USD': 1.11, 'BOOK_MAX_USD': 2.21} and e['limits']['per_book_usd'] == 5.0


@pytest.mark.parametrize(
    'kw,code',
    [
        ({'worst': 2.5}, 'per_call'),
        ({'credit': 0.1}, 'credit'),
        ({'credit': None}, 'no_credit'),
        ({'model': 'openai/gpt-5'}, 'model'),
        ({'price': 'ASSUMED $3 / $15 per million tokens (offline)'}, 'offline'),
    ],
)
def test_estimate_blocked(setup, kw, code):
    assert costs.estimate(str(run_folder(setup, **kw)))['blocked']['code'] == code


def test_expected_is_shown_when_present(setup, monkeypatch):
    """#65 (costs in dollars and an expected cost): one function fills `expected`; the page shows the figure, the ceiling second, and no range."""
    monkeypatch.setattr(costs, '_expected', lambda x: {'usd': 0.25, 'low': 0.18, 'high': 0.36, 'basis': 'test'})
    assert costs.estimate(str(run_folder(setup)))['expected']['usd'] == 0.25
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert (
        "'Expected Cost: ' + (x.usd != null ? usd(x.usd) : 'Not Available Yet' + noneWhy(x)) + '<br>'" in js
        and "'Max Estimated Cost: ' + usd(e.ceiling_usd)" in js
    )
    assert (
        'usually' not in js.split('function costLines')[1].split('const NEXT')[0]
        and 'Worst-case' not in js
        and 'About ' not in js.split('function costLines')[1].split('const NEXT')[0]
    )


def line_of(js, start):
    """The source of one function, for the wording tests."""
    return js[js.index(start) :]


def test_the_run_pages_cost_wording():
    """The wording Patrick decided (handoff/cost-estimates/03's brief): every state the run page can show, in its source."""
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    for w in (
        "' for ' + esc(e.requests) + ' AI requests'",
        "' · Credit: '",
        "' · Credit: Not Checked'",
        '"Start remediation" sends the PDF to the AI service. "Expected Cost" is based on the PDF\\\'s content and may vary. "Max Estimated Cost" is the estimated cost ceiling; it must fit within your spending limits and available credit. The actual cost is usually much lower.',
    ):
        assert w in js, w
    assert 'Counted Toward This PDF' not in js


def test_no_cost_line_on_a_page_says_tokens_or_the_old_words():
    for f in ('panel.js', 'batch.js'):
        js = open(os.path.join(HERE, 'webapp', f), encoding='utf-8').read()
        cost = [l for l in js.splitlines() if ('Cost' in l or 'Remediation' in l) and 'token' in l.lower()]
        assert (
            not cost
            and 'Worst-case' not in js
            and 'At Most' not in js
            and 'Estimated Cost:' not in js.replace('Max Estimated Cost', '')
        )


def page_reads_estimate(R, worst=0.42, per_page=0.07, to_read=6, **kw):
    (R / 'page_reads_estimate.json').write_text(
        json.dumps(
            {
                'schema': 'page-reads-estimate/1',
                'model': MODEL,
                'prompt_sha256': 'p',
                'pages': to_read,
                'to_read': to_read,
                'reused': 0,
                'expected_usd': 0.2,
                'worst_case_usd': worst,
                'per_page_worst_usd': per_page,
                'cap_usd': 3,
                'images': {'5': 'abc'},
                **kw,
            }
        )
    )


def test_estimate_adds_the_page_readings(setup):
    """#49: the pages read whole run in the same Spend, so their worst case is in the book's total, its checks and its
    fingerprint, with a cap of their own; the work order's caps stay its own."""
    R = run_folder(setup)
    fp = costs.estimate(str(R))['fingerprint']
    page_reads_estimate(R)
    e = costs.estimate(str(R))
    assert e['ceiling_usd'] == 1.04 and e['page_reads'] == {'pages': 6, 'ceiling_usd': 0.42} and e['fingerprint'] != fp
    assert e['bounds'] == {'MAX_USD': 0.63, 'BOOK_MAX_USD': None, 'PAGE_READS_MAX_USD': 0.43}
    page_reads_estimate(R, images={'5': 'changed'})
    assert costs.estimate(str(R))['fingerprint'] != e['fingerprint']  # a page image that changed is a new estimate
    page_reads_estimate(R, to_read=0, worst=0.0)  # every page read before: nothing added
    assert costs.estimate(str(R))['fingerprint'] == fp and costs.estimate(str(R))['page_reads'] is None


def test_page_readings_count_toward_the_credit_and_the_book(setup):
    R = run_folder(setup, credit=0.9)
    page_reads_estimate(R)
    assert costs.estimate(str(R))['blocked']['code'] == 'credit'  # 0.62 fits, 1.04 does not
    R = run_folder(setup, label='l2', worst=1.9, passes=[{'pass': '1', 'worst_case_usd': 1.9}], book_cap_usd=5.0)
    page_reads_estimate(R, worst=3.5)
    e = costs.estimate(str(R))  # the readings don't fit with the work order: they alone are left out (review 08, H1)
    assert (
        e['blocked'] is None
        and e['page_reads'] is None
        and e['bounds']['BOOK_MAX_USD'] == 1.91
        and 'PAGE_READS_MAX_USD' not in e['bounds']
    )
    assert [x['kind'] for x in e['left_out']] == ['page_reads'] and 'left out of this run' in e['left_out'][0]['words']
    page_reads_estimate(R, worst=1.0)  # fits: counted, and the PDF's bound includes it
    e = costs.estimate(str(R))
    assert e['left_out'] == [] and e['ceiling_usd'] == 2.9 and e['bounds']['BOOK_MAX_USD'] == 2.91


def language_estimate(R, worst, **kw):
    (R / 'language_estimate.json').write_text(
        json.dumps(
            {
                'schema': 'language-estimate/1',
                'model': MODEL,
                'prompt_sha256': 'p',
                'sent': 40,
                'to_send': 2,
                'worst_case_usd': worst,
                'per_call_worst_usd': worst / 2,
                **kw,
            }
        )
    )


def test_the_language_step_never_blocks_spend(setup):
    """review 08, H1, for the app: over its own cap it is never counted; over the PDF's limit with the work order it alone is
    left out, and Spend runs the work order without it."""
    R = run_folder(setup, label='l3', worst=0.62, passes=[{'pass': '1', 'worst_case_usd': 0.62}], book_cap_usd=5.0)
    language_estimate(R, 4.50, refused={'why': 'cap', 'words': 'over its limit'})
    e = costs.estimate(str(R))
    assert (
        e['blocked'] is None
        and e['language'] is None
        and [(x['kind'], x['why']) for x in e['left_out']] == [('language', 'cap')]
        and e['ceiling_usd'] == 0.62
    )
    language_estimate(R, 4.39)  # fits its own cap, not the PDF with the work order
    e = costs.estimate(str(R))
    assert e['blocked'] is None and e['language'] is None and [x['kind'] for x in e['left_out']] == ['language']
    assert SP.language_env(e) == {} and e['bounds']['BOOK_MAX_USD'] == 0.63
    language_estimate(
        R, 4.39, refused={'why': 'book', 'words': 'decide.py, at $5'}
    )  # decide.py's refusal is fitted again against the app's limit
    e = costs.estimate(str(R), limits=costs.limits_of({'limits': {'per_book_usd': 6.0}}))
    assert (
        e['language']['ceiling_usd'] == 4.39
        and e['bounds']['BOOK_MAX_USD'] == 5.02
        and SP.language_env(e)['LANGUAGE_MAX_USD'] == '4.40'
    )


def test_spend_passes_the_held_back_count_the_run_page_showed(setup):
    """Review 33 F1: a Spend with the language step passes the count of word forms the run page showed held back
    (LANG_HELD_SHOWN), so run_api.sh can hold the review when more turn up after the work order."""
    s, R, est = spend_setup(setup)
    assert (
        'LANG_HELD_SHOWN' not in SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])['env_set']
    )  # no language step
    language_estimate(R, 0.2, held_back=7, forms=40, prompt_sha256=SP.current_language_prompt())
    est = costs.estimate(str(R), limits=costs.limits_of(s))
    a = SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert a['env_set']['LANG_TAGS'] == 'on' and a['env_set']['LANG_HELD_SHOWN'] == '7'
    j = NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']})
    assert j['env']['LANG_HELD_SHOWN'] == '7'


def test_batch_binds_the_largest_books_page_readings(setup):
    a, b = run_folder(setup, label='a'), run_folder(setup, label='b')
    page_reads_estimate(a, worst=0.3)
    page_reads_estimate(b, worst=0.55)
    t = costs.batch([str(a), str(b)])
    assert t['ceiling_usd'] == round(0.62 * 2 + 0.3 + 0.55, 4) and t['bounds']['PAGE_READS_MAX_USD'] == 0.56


def test_batch_counts_each_books_language_bound_as_batch_api_does(setup):
    """115c: each book's language step is held to its worst case rounded up (own_language_bound); the app's batch total counts that
    bound, so the BATCH_MAX_USD it passes is never below what batch_api.sh's own check adds up (a few cents a book otherwise)."""
    books = [run_folder(setup, label=f'l{i}', worst=0.5) for i in range(30)]
    for R in books:
        language_estimate(R, 1.2341)
    t = costs.batch([str(R) for R in books])
    own = float(costs.own_language_bound(str(books[0] / 'language_estimate.json')))
    assert (
        own == 1.24
        and t['ceiling_usd'] == pytest.approx(30 * (0.5 + own))
        and t['bounds']['BATCH_MAX_USD'] >= 30 * (0.5 + own)
    )
    assert t['books'][0]['adds_usd'] == pytest.approx(0.5 + own) and costs.estimate(str(books[0]))[
        'ceiling_usd'
    ] == pytest.approx(0.5 + 1.2341)  # the book's own figure as before


def test_batch_sums(setup):
    a, b = run_folder(setup, label='a', worst=0.5), run_folder(setup, label='b', worst=0.7, credit=1.0)
    c = setup / 'runs' / 'bk' / 'c'
    c.mkdir()
    (c / 'workorder.json').write_text('{}')
    (c / 'response.json').write_text('{}')
    t = costs.batch([str(a), str(b), str(c)])
    assert t['ceiling_usd'] == 1.2 and t['credit_usd'] == 1.0 and t['fits'] == {'batch': True, 'credit': False}
    assert t['bounds'] == {'MAX_USD': 0.71, 'BATCH_MAX_USD': 1.21} and t['books'][2]['adds_usd'] == 0.0


# ------------------------------------------------------------------ the paid-path rule (03 §2)
def test_auto_only_in_a_paid_spend_or_batch(setup):
    s = settings(setup)
    J = s['jobs']
    env = config.child_env(s, {'AUTO': '1'})
    for kind in ('estimate', 'rerun', 'apply', 'replay', 'review'):
        with pytest.raises(ValueError):
            jobs.create(J, kind, 'a/r', ['true'], env, env_set={'AUTO': '1'})
    with pytest.raises(ValueError):
        jobs.create(J, 'spend', 'a/r', ['true'], env, env_set={'AUTO': '1'}, paid=True)  # no fingerprint
    with pytest.raises(ValueError):
        jobs.create(J, 'spend', 'a/r', ['true'], env, env_set={'AUTO': '1'}, fingerprint='f')
    with pytest.raises(ValueError):
        jobs.create(J, 'apply', 'a/r', ['true'], config.child_env(s), paid=True)
    os.makedirs(setup / 'runs' / 'a' / 'r')
    agreed = {'fingerprint': 'f', 'shown': {'ceiling_usd': 0.1}, 'R': str(setup / 'runs' / 'a' / 'r')}
    j = jobs.create(J, 'spend', 'a/r', ['true'], env, env_set={'AUTO': '1'}, paid=True, **agreed)
    assert j['paid'] and j['env_set'] == {'AUTO': '1'}


def test_a_paid_job_is_never_a_then(setup):
    s = settings(setup)
    J = s['jobs']
    for then in (
        {'kind': 'spend', 'argv': ['true'], 'env': config.child_env(s), 'paid': True},
        {'kind': 'rerun', 'argv': ['true'], 'env': config.child_env(s, {'AUTO': '1'}), 'env_set': {'AUTO': '1'}},
        {
            'kind': 'pin',
            'argv': ['true'],
            'env': config.child_env(s),
            'then': {'kind': 'spend', 'argv': ['true'], 'env': {}, 'paid': True},
        },
    ):
        with pytest.raises(ValueError):
            jobs.create(J, 'apply', 'a/r', ['true'], config.child_env(s), then=then)
    # an older job file whose then asks for a paid job: tick() never queues it
    j = fake(setup, s, 'b/r', 0.05)
    raw = json.load(open(jobs.path(J, j['id'])))
    del raw['checksum']  # an older file has none
    raw['then'] = {'kind': 'spend', 'argv': ['true'], 'env': {'AUTO': '1'}, 'paid': True}
    json.dump(raw, open(jobs.path(J, j['id']), 'w'))
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, j['id']).get('then_job'))[1])
    assert jobs.load(J, j['id'])['then_job'] == 'refused' and not [x for x in jobs.all_jobs(J) if x['kind'] == 'spend']


def test_every_route_job_keeps_the_rule():
    """The app's own job makers: only spend.py's (spend, batch, #151's ai-retry and #211's AI language check) put AUTO in a job, and
    each passes paid and the tick."""
    for f in ('runs.py', 'newrun.py', 'batches.py', 'lang.py'):
        p = os.path.join(HERE, 'webapp', f)
        if os.path.exists(p):
            assert "'AUTO'" not in open(p, encoding='utf-8').read(), f
    sp = open(os.path.join(HERE, 'webapp', 'spend.py'), encoding='utf-8').read()
    assert (
        sp.count("'AUTO': '1'") == 6 and 'personal' not in sp
    )  # the tick was removed (Patrick, 2026-11-06); #151's retry, #100's check of a hand edit and #211's AI language check are the newest three


# ------------------------------------------------------------------ needs-spend has a way out (03 §1)
def test_restart_needs_spend_then_a_new_estimate_then_spend(setup):
    s = settings(setup)
    J = s['jobs']
    R = setup / 'runs' / 'a' / 'r'
    R.mkdir(parents=True)
    paid = fake(setup, s, 'a/r', kind='spend', paid=True)
    jobs.recover(J)
    assert jobs.load(J, paid['id'])['status'] == 'needs-spend'
    with pytest.raises(ValueError):
        fake(setup, s, 'a/r', R=str(R))  # blocked while it waits
    est = jobs.create(J, 'estimate', 'a/r', ['true'], config.child_env(s), R=str(R), supersede_waiting=True)
    old = jobs.load(J, paid['id'])
    assert (
        old['status'] == 'superseded' and est['id'] in old['note'] and jobs.busy(J, 'a/r', str(R))
    )  # the estimate itself is active
    jobs.update(J, est['id'], status='done')
    j = jobs.create(J, 'spend', 'a/r', ['true'], config.child_env(s), R=str(R), paid=True, fingerprint='f')
    assert j['status'] == 'queued'


def test_dismiss(setup):
    s = settings(setup)
    J = s['jobs']
    paid = fake(setup, s, 'a/r', kind='spend', paid=True)
    jobs.recover(J)
    assert (
        jobs.dismiss(J, 'a/r') == 1
        and jobs.load(J, paid['id'])['status'] == 'superseded'
        and jobs.busy(J, 'a/r', str(setup)) is None
    )


# ------------------------------------------------------------------ batches: related runs and slots (02 M4)
@pytest.mark.parametrize(
    'a,b,want',
    [
        ('batches/x', 'batches/x/bikol', True),
        ('batches/x/bikol', 'batches/x', True),
        ('batches/x', 'batches/x2', False),
        ('batches/x/a', 'batches/x/b', False),
        ('a/r', 'a/r', True),
        ('a/r', 'a/r2', False),
    ],
)
def test_related(a, b, want):
    assert jobs.related(a, b) is want


def test_busy_by_prefix_both_ways(setup):
    s = settings(setup)
    J = s['jobs']
    fake(setup, s, 'batches/x/bikol', 5)
    assert jobs.busy(J, 'batches/x', str(setup)) and not jobs.busy(J, 'batches/x2', str(setup))
    with pytest.raises(ValueError):
        jobs.create(J, 'batch', 'batches/x', ['true'], config.child_env(s), R=str(setup), paid=True, fingerprint='f')


def test_three_runs_at_once_and_a_batch_runs_alone(setup):
    """D1 (Patrick, 2026-11-06): up to max_jobs (3) single runs at once; a batch runs alone (batch_jobs 10 books): a New
    Run's estimate queued behind a running batch says what it waits for, by its plain name, and starts when the batch
    ends; a queued batch waits for the single runs before it and holds every newer one; nothing starves."""
    from webapp import names as NM

    s = settings(setup, max_jobs=3, batch_jobs=10, test_batch_from='v8-p7a')
    J = s['jobs']
    sleep = lambda x: [sys.executable, '-c', f'import time; time.sleep({x})']
    b = jobs.create(
        J,
        'batch',
        'batches/x',
        sleep(1.5),
        config.child_env(s, {'JOBS': '10'}),
        env_set={'JOBS': '10'},
        paid=True,
        fingerprint='f',
    )
    NM.set_run_name(s, 'x', 'Spring backlist', kind='batches')
    jobs.tick(J, s)
    assert jobs.load(J, b['id'])['status'] == 'running'
    e = [fake(setup, s, f'bk/r{i}', 1.0, f'e{i}', kind='estimate') for i in range(4)]
    jobs.tick(J, s)
    v = RN.job_view(s, jobs.load(J, e[0]['id']))
    assert v['status'] == 'queued' and v['waiting_for'] == 'the batch "Spring backlist"'
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, e[2]['id'])['status'] == 'running')[1], 30)
    assert jobs.load(J, b['id'])['status'] == 'done'  # they started only once the batch had ended
    assert [jobs.load(J, x['id'])['status'] for x in e[:3]] == ['running'] * 3 and jobs.load(J, e[3]['id'])[
        'status'
    ] == 'queued'
    b2 = jobs.create(
        J,
        'batch',
        'batches/y',
        sleep(0.5),
        config.child_env(s, {'JOBS': '10'}),
        env_set={'JOBS': '10'},
        paid=True,
        fingerprint='f',
    )
    late = fake(setup, s, 'bk/late', 0.1, 'late', kind='estimate')
    jobs.tick(J, s)
    assert jobs.load(J, b2['id'])['status'] == 'queued' and jobs.load(J, late['id'])['status'] == 'queued'
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, b2['id'])['status'] in ('running', 'done'))[1], 30)
    assert all(
        jobs.load(J, x['id'])['status'] == 'done' for x in e
    )  # the batch began only when every run before it ended
    assert jobs.load(J, late['id'])['status'] in ('queued', 'done')
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, late['id'])['status'] == 'done')[1], 30)
    assert jobs.load(J, late['id'])['started'] >= jobs.load(J, b2['id'])['ended']  # and the newer run after it


def test_a_batch_runs_ten_books_at_once(setup):
    s = settings(setup, max_jobs=3, batch_jobs=10)
    total = costs.batch([str(run_folder(setup, name='batches', label='b/a', worst=0.5))])
    a = SP.authorize_batch(s, 'b', '/x/books.txt', total, 'f', '0' * 64, '1' * 64)
    assert a['env_set']['JOBS'] == '10' and 'slots' not in a['extra']


# ------------------------------------------------------------------ child_env: MODEL and FROM (03 §5, L2)
def test_child_env_model_and_from(setup):
    s = settings(setup)
    assert config.child_env(s, {'MODEL': 'anthropic/claude-x'})['MODEL'] == 'anthropic/claude-x'
    with pytest.raises(ValueError):
        config.child_env(s, {'MODEL': 'openai/gpt-5'})
    with pytest.raises(ValueError):
        config.child_env(s, {'FROM': 'v8-p7a'})
    with pytest.raises(ValueError):
        config.child_env(s, {'FORCE_OCR': '1'})
    s2 = settings(setup, test_batch_from='v8-p7a')
    assert config.child_env(s2, {'FROM': 'v8-p7a'})['FROM'] == 'v8-p7a'


def test_test_batch_from_only_from_config(setup):
    b = setup / 'base'
    b.mkdir()
    (b / 'settings.json').write_text(
        json.dumps(
            {
                'host': '127.0.0.1',
                'port': 8760,
                'runs': str(setup / 'runs'),
                'samples': str(setup / 'samples'),
                'uploads': 'u',
                'jobs': 'j',
                'max_jobs': 2,
                'test_batch_from': 'x',
            }
        )
    )
    with pytest.raises(config.Bad):
        config.load(None, base=str(b), environ={})


# ------------------------------------------------------------------ the spend gate (03 §5, §6)
def spend_setup(setup, **kw):
    s = settings(setup, **kw)
    J = s['jobs']
    src = setup / 'samples' / 'bk.pdf'
    src.write_bytes(b'%PDF-1.4 book')
    R = run_folder(setup)
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    e = jobs.create(
        J,
        'estimate',
        'bk/l1',
        ['bash', 'run_api.sh', str(src), 'bk', 'l1'],
        config.child_env(s, {'ESTIMATE': '1', 'OCR_LANG': 'eng'}),
        env_set={'ESTIMATE': '1', 'OCR_LANG': 'eng'},
        R=str(R),
        book_sha=sha,
        review_first=True,
    )
    jobs.update(J, e['id'], status='done')
    return s, R, costs.estimate(str(R), limits=costs.limits_of(s))


def test_spend_binds_the_estimate_shown(setup):
    s, R, est = spend_setup(setup)
    a = SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert a['env_set'] == {
        'OCR_LANG': 'eng',
        'REVIEW': '1',
        'AUTO': '1',
        'MAX_USD': '0.63',
        'MODEL': MODEL,
        'FIGURE_RETRY_MAX_USD': '2.00',
        'FIGURE_RETRY_BOOK_MAX_USD': '5.00',
        'SHOWN_CEILING_USD': f'{est["ceiling_usd"]:.4f}',
        **(
            {'SHOWN_EXPECTED_USD': f'{est["expected"]["usd"]:.4f}'}
            if (est['expected'] or {}).get('usd') is not None
            else {}
        ),
    }  # round 20
    assert (
        a['argv'][1:]
        == ['run_api.sh', str(setup / 'samples' / 'bk.pdf'), 'bk', 'l1', f'--pdf-sha256={a["extra"]["book_sha"]}']
        and a['extra']['fingerprint'] == est['fingerprint']
    )
    j = NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']})
    assert j['paid'] and j['kind'] == 'spend' and j['env']['MAX_USD'] == '0.63'


def test_spend_sends_page_readings_only_as_shown(setup):
    """#49: an estimate job prices the pages read whole; Spend sends them, bound to the estimate shown, only when it showed
    them; every other job reads no pages."""
    s, R, est = spend_setup(setup)
    assert (
        config.child_env(s, {'ESTIMATE': '1'})['PAGE_READS'] == '1'
        and config.child_env(s, {'REVIEW': '1'})['PAGE_READS'] == 'off'
    )
    assert (
        SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])['env_set'].get('PAGE_READS') is None
    )  # none shown: off
    page_reads_estimate(R)
    est = costs.estimate(str(R), limits=costs.limits_of(s))
    a = SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert (
        a['env_set']['PAGE_READS'] == '1'
        and a['env_set']['PAGE_READS_MAX_USD'] == '0.43'
        and a['env_set']['MAX_USD'] == '0.63'
    )
    j = NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']})
    assert j['env']['PAGE_READS'] == '1' and j['env']['PAGE_READS_MAX_USD'] == '0.43'


@pytest.mark.parametrize(
    'change,words',
    [
        ('fingerprint', 'changed since it was shown'),
        ('model', 'out of date'),
        ('prompt', 'out of date'),
        ('limit', 'limit of $0.50'),
        ('file', 'changed or is gone'),
    ],
)
def test_spend_refusals(setup, change, words):
    s, R, est = spend_setup(setup, **({'limits': {'per_call_usd': 0.5}} if change == 'limit' else {}))
    fp = est['fingerprint']
    if change == 'fingerprint':
        fp = 'x' * 64
    if change in ('model', 'prompt'):
        orig = SP.current_model_and_prompt
        SP.current_model_and_prompt = (
            (lambda: ('anthropic/other', PROMPT)) if change == 'model' else (lambda: (MODEL, '0' * 16))
        )
    if change == 'file':
        (setup / 'samples' / 'bk.pdf').write_bytes(b'%PDF-1.4 changed')
    try:
        with pytest.raises(SP.Refused) as e:
            SP.authorize(s, 'workorder', 'bk/l1', str(R), fp)
        assert words in str(e.value)
        assert not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'spend']  # nothing queued
    finally:
        if change in ('model', 'prompt'):
            SP.current_model_and_prompt = orig


def moved_to_trash(s, setup):
    """bk.pdf moved to the Trash by the app (its move log names its sha256): (its bytes, its sha256)."""
    from webapp import trash as TR

    src = setup / 'samples' / 'bk.pdf'
    data = src.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    src.unlink()
    TR.log(s, {'what': 'pdf', 'sha256': sha, 'file': 'bk.pdf', 'from': str(src), 'to': 'x'})
    return data, sha


def test_spend_goes_on_with_the_pdf_uploaded_again_under_another_name(setup):
    """#93 (review 09 M1): after "Move to Trash", the same PDF uploaded again under another name ("bk 2.pdf", the name the
    Trash gives on a clash) is found by its content and sent; the instruction is never given twice."""
    s, R, est = spend_setup(setup)
    data, sha = moved_to_trash(s, setup)
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert str(e.value) == SP.MOVED
    os.makedirs(s['uploads'], exist_ok=True)
    back = os.path.join(s['uploads'], 'bk 2.pdf')
    open(back, 'wb').write(data)
    a = SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert (
        a['argv'][1:] == ['run_api.sh', back, 'bk', 'l1', f'--pdf-sha256={sha}']
        and a['extra']['fingerprint'] == est['fingerprint']
        and a['extra']['book_sha'] == sha
    )
    j = NR.start_spend(s, 'bk/l1', str(R), {'kind': 'workorder', 'fingerprint': est['fingerprint']})
    assert j['paid'] and j['argv'][2] == back
    assert last_estimate_argv(s) == str(setup / 'samples' / 'bk.pdf')  # the estimate job itself is never changed


def last_estimate_argv(s):
    return SP.last_estimate_job(s, 'bk/l1')['argv'][2]


def test_spend_goes_on_with_the_pdf_back_under_its_own_name(setup):
    s, R, est = spend_setup(setup)
    data, sha = moved_to_trash(s, setup)
    with pytest.raises(SP.Refused):
        SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    (setup / 'samples' / 'bk.pdf').write_bytes(data)  # back at the estimate's own path
    assert SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])['argv'][2] == str(
        setup / 'samples' / 'bk.pdf'
    )


def test_spend_never_takes_another_pdf_for_the_one_moved(setup, monkeypatch):
    """A file with other content is never used, and a copy found through a stale cached hash is checked afresh."""
    s, R, est = spend_setup(setup)
    data, sha = moved_to_trash(s, setup)
    os.makedirs(s['uploads'], exist_ok=True)
    other = os.path.join(s['uploads'], 'bk 2.pdf')
    open(other, 'wb').write(b'%PDF-1.4 another book')
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert str(e.value) == SP.MOVED
    monkeypatch.setattr(RN, 'find_original', lambda s_, sha_, name=None: other)  # as if the cache said it matched
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert str(e.value) == SP.MOVED and not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'spend']


def test_a_new_estimate_uses_the_pdf_uploaded_again(setup):
    """ "Get a new estimate" after the move: refused in the same words until the PDF is back, then made from the copy."""
    s, R, est = spend_setup(setup)
    data, sha = moved_to_trash(s, setup)
    with pytest.raises(ValueError) as e:
        NR.again_estimate(s, 'bk/l1', str(R))
    assert str(e.value) == SP.MOVED
    os.makedirs(s['uploads'], exist_ok=True)
    back = os.path.join(s['uploads'], 'bk 2.pdf')
    open(back, 'wb').write(data)
    assert NR.again_estimate(s, 'bk/l1', str(R))['argv'][2] == back


def test_model_and_prompt_come_from_decides_source():
    src = open(os.path.join(HERE, 'decide.py'), encoding='utf-8').read()
    assert f"DEFAULT_MODEL = '{MODEL}'" in src and MODEL.startswith('anthropic/') and len(PROMPT) == 16
    assert (
        'hashlib.sha256(prompt.encode()).hexdigest()[:16]' in src
        and "prompt = open(args.prompt, encoding='utf-8').read()" in src
    )
    assert 'import decide' not in open(os.path.join(HERE, 'webapp', 'spend.py'), encoding='utf-8').read()


def test_test_mode_spend_is_a_saved_reply(setup):
    rd = setup / 'replies'
    rd.mkdir()
    s, R, est = spend_setup(setup, test_reply_dir=str(rd))
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert 'no saved test reply' in str(e.value)
    (rd / 'bk.txt').write_text('{}')
    a = SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    assert (
        'AUTO' not in a['env_set']
        and a['env_set']['REPLY'] == str(rd / 'bk.txt')
        and a['env_set']['INTAKE_REUSE'] == '1'
    )
    R2 = run_folder(
        setup, label='l2', price='ASSUMED $3 / $15 per million tokens (offline)'
    )  # offline prices: allowed in test mode only
    assert costs.estimate(str(R2))['blocked']['code'] == 'offline'


def test_run_api_wires_each_cap_once():
    """#63 (figure requests past 100 images): MAX_USD and BOOK_MAX_USD are checked as numbers and passed on, once each."""
    sh = open(os.path.join(HERE, 'run_api.sh'), encoding='utf-8').read()
    assert (
        sh.count('--max-usd "$MAX_USD"') == 1 and sh.count('--book-max-usd "$BOOK_MAX_USD"') == 4
    )  # decide.py, read_pages.py, name_languages.py (review 06 M2), and #151's retry of the language step
    assert (
        sh.count('--figure-retry-max-usd "$FIGURE_RETRY_MAX_USD"') == 1
        and sh.count('--figure-retry-book-max-usd "$FIGURE_RETRY_BOOK_MAX_USD"') == 1
    )
    assert (
        'for v in MAX_USD BOOK_MAX_USD FIGURE_RETRY_MAX_USD FIGURE_RETRY_BOOK_MAX_USD; do' in sh
        and '$v must be a number of dollars' in sh
    )
    assert (
        '# MAX_USD=3 bash run_api.sh …   the limit on what one AI request could cost, in dollars (default 2, lib/costs.py)'
        in sh
    )
    assert (
        'the \\$${BOOK_MAX_USD:-$L_BOOK} limit per PDF' in sh and 'MAX_TOKENS=' not in sh.split('set -euo pipefail')[0]
    )


# ------------------------------------------------------------------ New Run's names and Try again
def test_short_name_is_unique_per_sha(setup):
    s = settings(setup)
    book = {'path': '/x/My Book!.pdf', 'key': 'a' * 64}
    assert NR.short_name(s, book) == 'My_Book'
    d = setup / 'runs' / 'My_Book' / 'l1' / '_intake'
    d.mkdir(parents=True)
    (d / 'intake.json').write_text(json.dumps({'original': {'sha256': 'b' * 64}}))
    assert NR.short_name(s, book) == 'My_Book-2'
    (d / 'intake.json').write_text(json.dumps({'original': {'sha256': 'a' * 64}}))
    assert NR.short_name(s, book) == 'My_Book'
    assert NR.short_name(s, {'path': '/x/日本.pdf', 'key': 'c' * 64}) == 'book'


@pytest.mark.parametrize(
    'files,run,want',
    [
        ({'record.json': {}}, None, None),
        ({'workorder.ai.json': {}}, None, 'apply'),
        ({'workorder.json': {}, 'response.json': {}}, None, 'rerun'),
        ({'response.json': {}}, {'usage': {'cost_usd': 0.2}, 'finish_reason': 'stop'}, 'rerun'),
        ({'response.json': {}}, {'usage': {'cost_usd': 0.2}, 'finish_reason': 'length'}, 'estimate'),
        (
            {'response.json': {}},
            {'usage': {'cost_usd': 0.2}, 'finish_reason': 'stop', 'error': {'code': 429}},
            'estimate',
        ),
        ({}, {'estimate': {}}, 'estimate'),
        ({}, None, 'estimate'),
    ],
)
def test_try_again_is_decided_from_disk(tmp_path, files, run, want):
    for n, d in files.items():
        (tmp_path / n).write_text(json.dumps(d))
    if run is not None:
        (tmp_path / 'run.json').write_text(json.dumps(run))
    assert NR.retry_kind(str(tmp_path)) == want


def test_run_name_rules():
    for ok in ('a', 'run-2026-11-05-1430', 'A_1'):
        assert NR.RUN_NAME.fullmatch(ok)
    for bad in ('-a', '_a', 'a b', 'a/b', '', 'x' * 65, '..'):
        assert not NR.RUN_NAME.fullmatch(bad)


# ------------------------------------------------------------------ New run from the saved reply (free)
def test_replay_is_a_free_two_step_job(setup):
    s = settings(setup)
    src = setup / 'samples' / 'bk.pdf'
    src.write_bytes(b'%PDF-1.4 book')
    R = setup / 'runs' / 'bk' / 'old'
    R.mkdir(parents=True)
    (R / 'record.json').write_text(
        json.dumps(
            {'raw_reply': '{}', 'document': {'file': 'bk.pdf', 'sha256': hashlib.sha256(src.read_bytes()).hexdigest()}}
        )
    )
    j = NR.start_replay(s, 'bk/old', str(R), 'again1')
    D = setup / 'runs' / 'bk' / 'again1'
    assert (
        j['kind'] == 'replay-copy'
        and j['argv'][1:] == ['review_workorder.py', str(R), '--replay-to', str(D)]
        and not j['paid']
    )
    t = j['then']
    assert t['kind'] == 'replay' and t['env_set'] == {
        'INTAKE_REUSE': '1',
        'REPLY': str(D) + '.reply.txt',
        'REVIEW': '1',
        'RUN_DIR': str(D),
    }
    assert 'AUTO' not in t['env'] and t['argv'][1:] == [
        'run_api.sh',
        str(D / 'source' / 'bk.pdf'),
        'bk',
        'again1',
    ]  # R17: its own copy
    assert (D / 'source' / 'bk.pdf').read_bytes() == src.read_bytes() and src.is_file()  # samples/ only read
    with pytest.raises(ValueError):
        NR.start_replay(s, 'bk/old', str(R), 'again1')  # the name is taken now
    (R / 'release').mkdir()
    (R / 'release' / 'cleared.json').write_text(json.dumps({'state': 'done'}))
    with pytest.raises(ValueError, match='cleared'):
        NR.start_replay(s, 'bk/old', str(R), 'again2')


@pytest.mark.parametrize('linked', [False, True])
def test_a_replay_is_found_as_its_own_twin_when_the_runs_folder_is_a_link(setup, linked):
    """The jobs name a run by the path the app uses. The new run's path stays in those words, so the name of a queued one is taken there too."""
    s = settings(setup)
    if linked:
        os.rename(setup / 'runs', setup / 'elsewhere')
        os.symlink(setup / 'elsewhere', setup / 'runs')
    src = setup / 'samples' / 'bk.pdf'
    src.write_bytes(b'%PDF-1.4 book')
    R = setup / 'runs' / 'bk' / 'old'
    R.mkdir(parents=True)
    document = {'file': 'bk.pdf', 'sha256': hashlib.sha256(src.read_bytes()).hexdigest()}
    (R / 'record.json').write_text(json.dumps({'raw_reply': '{}', 'document': document}))
    D = setup / 'runs' / 'bk' / 'again'
    job = NR.start_replay(s, 'bk/old', str(R), 'again')
    assert job['argv'][-1] == str(D) == job['then']['env_set']['RUN_DIR']
    shutil.rmtree(D)  # queued, its folder gone: the job still has the name
    with pytest.raises(ValueError, match='already exists'):
        NR.start_replay(s, 'bk/old', str(R), 'again')
    os.symlink(setup / 'nowhere', D.with_name('dangling'))
    with pytest.raises(ValueError, match='already exists|A Run Name'):
        NR.start_replay(s, 'bk/old', str(R), 'dangling')
    (setup / 'outside').mkdir()
    os.symlink(setup / 'outside', D.with_name('leads-out'))
    with pytest.raises(ValueError, match='A Run Name'):
        NR.start_replay(s, 'bk/old', str(R), 'leads-out')
    assert not (setup / 'nowhere').exists() and not list((setup / 'outside').iterdir())


def test_a_run_made_outside_the_app_offers_no_buttons(setup):
    """A terminal's estimate-only folder (a run.json, no job of the app): no Spend, Get a new estimate, Try again or Dismiss,
    which could only refuse; a batch's book points to its batch page, and a single-run Spend of it is refused."""
    s = settings(setup)
    R = run_folder(setup, name='bk', label='term')
    st = RN.pending_state(s, 'bk/term', str(R))
    assert st['phase'] == 'outside' and st['spend'] is None and not st['from_app']
    B = run_folder(setup, name='batches', label='b1/bk')
    j = jobs.create(
        s['jobs'],
        'batch-estimate',
        'batches/b1/bk',
        ['bash', 'run_api.sh', '/x.pdf', 'bk', 'b1'],
        config.child_env(s),
        R=str(B),
    )
    jobs.update(s['jobs'], j['id'], status='done')
    st = RN.pending_state(s, 'batches/b1/bk', str(B))
    assert st['phase'] == 'batch' and st['batch'] == 'b1' and st['spend'] is None
    from webapp import names as NM

    NM.set_run_name(s, 'b1', 'Spring backlist', kind='batches')  # 07 L4: named by its plain name
    assert RN.pending_state(s, 'batches/b1/bk', str(B))['batch_name'] == 'Spring backlist'
    with pytest.raises(SP.Refused, match='no estimate'):
        SP.authorize(s, 'workorder', 'batches/b1/bk', str(B), st['estimate']['fingerprint'])
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert "s.phase === 'outside'" in js and 'Open the batch page' in js


def test_the_prompt_check_fails_closed(setup):
    """05 M5: when decide.py's prompt can't be read, Spend is refused (it was skipped)."""
    s, R, est = spend_setup(setup)
    orig = SP.current_model_and_prompt
    SP.current_model_and_prompt = lambda: (MODEL, None)
    try:
        with pytest.raises(SP.Refused, match='out of date'):
            SP.authorize(s, 'workorder', 'bk/l1', str(R), est['fingerprint'])
    finally:
        SP.current_model_and_prompt = orig


def test_the_prompt_check_is_written_to_fail_closed():
    import pipesrc

    for name, text in pipesrc.under('webapp').items():  # unparse: every statement on one line, whatever the layout
        assert 'prompt' not in text or 'prompt and prompt' not in ast.unparse(pipesrc.parsed(text)), name
    assert pipesrc.holding('not prompt or prompts - {prompt}', 'webapp') == ['webapp/spend.py']


def test_file_names_are_cleaned_on_every_page(setup):
    """05 M4: a record's file name with a control or direction character is cleaned before any page shows it."""
    s = settings(setup)
    R = setup / 'runs' / 'bk' / 'fin'
    R.mkdir(parents=True)
    (R / 'record.json').write_text(json.dumps({'document': {'file': 'a‮b\u0007.pdf', 'output': 'x.pdf'}}))
    assert RN.state(s, 'bk/fin', str(R))['file'] == 'ab.pdf'
    W = setup / 'runs' / 'bk' / 'w'
    (W / '_intake').mkdir(parents=True)
    (W / '_intake' / 'intake.json').write_text(json.dumps({'original': {'file': 'c‏d.pdf'}}))
    assert RN.waiting_title('bk/w', str(W)) == 'cd.pdf' and RN.book_of(s, 'bk/w', str(W))[1] == 'cd.pdf'


def test_replay_of_a_batch_book_never_lands_in_another_books_folder(setup):
    """05 L2: the new folder for a batch book's replay is short_name(), so runs/<stem>/ of another book is not used."""
    s = settings(setup)
    src = setup / 'samples' / 'bk.pdf'
    src.write_bytes(b'%PDF-1.4 book')
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    other = setup / 'runs' / 'bk' / 'x' / '_intake'
    other.mkdir(parents=True)
    (other / 'intake.json').write_text(json.dumps({'original': {'sha256': 'f' * 64}}))
    R = setup / 'runs' / 'batches' / 'b1' / 'bk'
    R.mkdir(parents=True)
    (R / 'record.json').write_text(json.dumps({'raw_reply': '{}', 'document': {'file': 'bk.pdf', 'sha256': sha}}))
    j = NR.start_replay(s, 'batches/b1/bk', str(R), 'again1')
    assert j['run'] == 'bk-2/again1'


def test_auto_without_a_fingerprint_is_still_refused(setup):
    """With the personal-information tick removed (Patrick, 2026-11-06), the kind, paid and the fingerprint still hold."""
    s = settings(setup)
    J = s['jobs']
    env = config.child_env(s, {'AUTO': '1'})
    with pytest.raises(ValueError, match='its own start'):
        jobs.create(J, 'spend', 'a/r', ['true'], env, env_set={'AUTO': '1'}, paid=True)
    with pytest.raises(ValueError):
        jobs.create(J, 'spend', 'a/r', ['true'], env, env_set={'AUTO': '1'}, paid=True, fingerprint='')
    with pytest.raises(ValueError):
        jobs.create(J, 'batch', 'b/r', ['true'], env, env_set={'AUTO': '1'}, paid=True)
    os.makedirs(setup / 'runs' / 'a' / 'r')
    agreed = {'fingerprint': 'f', 'shown': {'ceiling_usd': 0.1}, 'R': str(setup / 'runs' / 'a' / 'r')}
    assert jobs.create(J, 'spend', 'a/r', ['true'], env, env_set={'AUTO': '1'}, paid=True, **agreed)['paid']


def python_strings(source):
    """Every string a script holds, in any quotes, the text of its f-strings too, but no docstring and no comment."""
    tree = ast.parse(source)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node, clean=False) is not None:
                docs.add(id(node.body[0].value))
    texts = [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    return [n.value for n in texts if id(n) not in docs]


def test_start_remediation_is_described_by_its_worst_case_line():
    """Patrick, 2026-11-06: "Spend" became "Start remediation" (visible words only: the kind, routes and ids stay 'spend'),
    and the button is described by the worst-case line. No visible "Spend" is left in the pages' strings."""
    import re

    pj = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    bj = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert (
        'aria-describedby="\' + costIds(e) + \'">Start remediation</button>' in pj
        and "return ['pp-cost', " in pj
        and '<p id="pp-cost">' in pj
    )
    assert (
        'aria-describedby="\' + costIds + \'">Start remediation</button>' in bj and "const costIds = ['bt-cost', " in bj
    )  # and every warning above the button: test_left_out.py
    assert (
        "facts_id='bt-cost'" in open(os.path.join(HERE, 'webapp', 'batches.py'), encoding='utf-8').read()
    )  # the batch's facts, under its name
    for f in (
        'panel.js',
        'batch.js',
        'home.js',
        'failures.py',
        'newrun.py',
        'batches.py',
        'runs.py',
        'home.py',
        'jobs.py',
        'spend.py',
    ):
        src = open(os.path.join(HERE, 'webapp', f), encoding='utf-8').read()
        if f.endswith('.py'):
            strings = python_strings(src)
        else:
            code = '\n'.join(l.split('//')[0] for l in src.splitlines())
            strings = re.findall(r"""'[^'\n]*'|"[^"\n]*\"""", code)  # in either quotes
        assert not [s for s in strings if re.search(r'\bSpend\b', s)], f


def test_a_job_writes_into_the_apps_runs_folder(setup):
    """Round 4: a single run's run_api.sh used its default ../runs even when the settings named another runs folder; every
    child now gets RUNS_DIR, the app's own runs folder."""
    s = settings(setup)
    assert config.child_env(s)['RUNS_DIR'] == os.path.abspath(s['runs'])
    assert config.child_env(s, {'OCR_LANG': 'eng'}, environ={'RUNS_DIR': '/elsewhere'})['RUNS_DIR'] == os.path.abspath(
        s['runs']
    )


def test_a_stopped_pdfs_review_opens_while_its_batch_runs_and_its_apply_waits(setup):
    """Patrick, 2026-11-06 (D2a): a PDF stopped for review may be reviewed while its batch still runs; its apply shows
    "Queued" until the batch's job ends."""
    s = settings(setup, max_jobs=3)
    J = s['jobs']
    B = setup / 'runs' / 'batches' / 'b1'
    R = B / 'bk'
    R.mkdir(parents=True)
    (R / 'workorder.ai.json').write_text('{}')
    b = jobs.create(
        J,
        'batch',
        'batches/b1',
        [sys.executable, '-c', 'import time; time.sleep(2)'],
        config.child_env(s),
        R=str(B),
        paid=True,
        fingerprint='f',
    )
    jobs.tick(J, s)
    assert jobs.load(J, b['id'])['status'] == 'running'
    other = setup / 'runs' / 'batches' / 'b1' / 'other'
    other.mkdir()
    with pytest.raises(ValueError, match='already'):
        jobs.create(J, 'estimate', 'batches/b1/other', ['true'], config.child_env(s), R=str(other))
    rv = fake(setup, s, 'batches/b1/bk', 0.2, 'rv', kind='review', counted=False, R=str(R))
    jobs.tick(J, s)
    assert (
        jobs.load(J, rv['id'])['status'] in ('running', 'done') and jobs.load(J, b['id'])['status'] == 'running'
    )  # opened beside the batch
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, rv['id'])['status'] == 'done')[1], 30)
    ap = fake(setup, s, 'batches/b1/bk', 0.1, 'ap', kind='apply', R=str(R))  # what "Finish review" starts
    jobs.tick(J, s)
    assert jobs.load(J, b['id'])['status'] == 'running' and jobs.load(J, ap['id'])['status'] == 'queued'
    assert RN.job_view(s, jobs.load(J, ap['id']))['waiting_for'] == 'the batch "b1"'
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, ap['id'])['status'] == 'done')[1], 30)
    assert jobs.load(J, ap['id'])['started'] >= jobs.load(J, b['id'])['ended']


def test_a_batchs_estimates_run_ten_at_once(setup):
    """R12 (Patrick's test, 2026-11-07): a batch's estimates take up to batch_jobs places (here 4) of their own, while
    single runs keep max_jobs (2); a paid batch still runs alone and waits for both pools."""
    s = settings(setup, max_jobs=2, batch_jobs=4)
    J = s['jobs']
    be = [fake(setup, s, f'batches/x/b{i}', 1.0, f'b{i}', kind='batch-estimate') for i in range(6)]
    se = [fake(setup, s, f'bk/r{i}', 1.0, f'r{i}', kind='estimate') for i in range(3)]
    jobs.tick(J, s)
    st = lambda xs: [jobs.load(J, x['id'])['status'] for x in xs]
    assert st(be) == ['running'] * 4 + ['queued'] * 2 and st(se) == ['running'] * 2 + ['queued']
    sleep = lambda x: [sys.executable, '-c', f'import time; time.sleep({x})']
    b = jobs.create(
        J,
        'batch',
        'batches/y',
        sleep(0.2),
        config.child_env(s, {'JOBS': '4'}),
        env_set={'JOBS': '4'},
        paid=True,
        fingerprint='f',
    )
    late = fake(setup, s, 'batches/z/c', 0.1, 'late', kind='batch-estimate')
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, b['id'])['status'] in ('running', 'done'))[1], 30)
    assert all(x == 'done' for x in st(be + se))  # the batch began after both pools emptied
    assert jobs.load(J, late['id'])['status'] in ('queued', 'done')  # and held the newer estimate behind it
    assert wait(lambda: (jobs.tick(J, s), jobs.load(J, late['id'])['status'] == 'done')[1], 30)
    assert jobs.load(J, late['id'])['started'] >= jobs.load(J, b['id'])['ended']


# ------------------------------------------------------------------ figure requests (#63, figure requests past 100 images)
PASSES = [
    {'pass': '1', 'worst_case_usd': 0.9},
    {'pass': '2', 'worst_case_usd': 0.45},
    {'pass': '3', 'worst_case_usd': 0.46},
]


def test_the_book_limit_is_the_apps_and_binds_the_books_total(setup):
    R = run_folder(setup, worst=6.2, passes=[{'pass': '1', 'worst_case_usd': 0.9}], book_cap_usd=5.0)
    e = costs.estimate(str(R))
    assert e['blocked']['code'] == 'per_book' and e['limits']['per_book_usd'] == 5.0  # the default: $5
    e = costs.estimate(
        str(R), limits=costs.limits_of({'limits': {'per_book_usd': 10}})
    )  # the app's setting can raise it
    assert e['blocked'] is None and e['limits']['per_book_usd'] == 10 and e['bounds']['BOOK_MAX_USD'] == 6.21
    e = costs.estimate(
        str(run_folder(setup, label='l2', worst=1.81, passes=PASSES, book_cap_usd=5.0)),
        limits=costs.limits_of({'limits': {'per_book_usd': 1.5}}),
    )
    assert e['blocked']['code'] == 'per_book'  # and lower it


def test_a_batch_adds_every_request_and_binds_the_largest_book(setup):
    a = run_folder(setup, label='a', worst=1.81, passes=PASSES, book_cap_usd=5.0, spent_before_usd=0.2)
    b = run_folder(setup, label='b', worst=0.5)
    t = costs.batch([str(a), str(b)])
    assert t['requests'] == 4 and t['ceiling_usd'] == 2.31 and t['per_call_ceiling_usd'] == 0.9
    assert t['bounds'] == {'MAX_USD': 0.91, 'BATCH_MAX_USD': 2.32, 'BOOK_MAX_USD': 2.02}


def test_actual_counts_every_request(setup):
    R = run_folder(setup, label='done', worst=1.0)
    (R / 'record.json').write_text(
        json.dumps(
            {
                'cost_total_usd': 1.5,
                'document': {'pages': 300},
                'run': {'usage': {'cost_usd': 1.5}, 'passes': [{}] * 6},
                'earlier_attempts': [],
            }
        )
    )
    assert costs.actual(str(R))['calls'] == 6


@pytest.mark.parametrize(
    'files,run,want',
    [
        (
            {'response.json': {}},
            {'usage': {'cost_usd': 0.9}, 'finish_reason': 'stop', 'figure_passes': {'state': 'calling'}},
            'estimate',
        ),
        (
            {'workorder.json': {}, 'response.json': {}},
            {'usage': {'cost_usd': 0.9}, 'figure_passes': {'state': 'calling'}},
            'estimate',
        ),
        (
            {'workorder.json': {}, 'response.json': {}},
            {'usage': {'cost_usd': 0.9}, 'figure_passes': {'state': 'merged'}},
            'rerun',
        ),
        (
            {'response.json': {}},
            {'usage': {'cost_usd': 0.5}, 'finish_reason': 'stop', 'estimate': {'passes': [{}, {}]}},
            'estimate',
        ),
    ],
)
def test_try_again_with_figure_requests(tmp_path, files, run, want):
    for n, d in files.items():
        (tmp_path / n).write_text(json.dumps(d))
    (tmp_path / 'run.json').write_text(json.dumps(run))
    assert NR.retry_kind(str(tmp_path)) == want


def test_the_pages_name_the_number_of_requests():
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert "' for ' + esc(e.requests) + ' AI requests'" in js
    bj = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert (
        "T.requests + ' AI requests)'" in bj and "'</dt><dd>' + esc(f[1]) + '</dd>" in bj
    )  # escaped with its fact (#93, CodeQL)


@pytest.fixture(autouse=True)
def _limits(limits_of_2026_11):
    """These scenarios were written for $5 per PDF and $4 for the language step (conftest.py)."""
