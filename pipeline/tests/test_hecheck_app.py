"""test_hecheck_app.py: the AI's check of a hand edit (#100) in the cost interface, the Spend gate, the app's routes and the
record's wording. No model, no network: every estimate and saved check here is synthetic, and no job here may send.

    python -m pytest tests/test_hecheck_app.py -q
"""

import os, sys, json, hashlib
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs, hecheck, origin  # noqa: E402
from webapp import config, jobs, spend as SP, runs as RN  # noqa: E402
from test_webapp import setup, settings, fake, wait, app  # noqa: E402,F401
from test_webapp_panel import post  # noqa: E402

MODEL, _ = SP.current_model_and_prompt()
PROMPT = SP.current_check_prompt()
EDITED = b'%PDF-1.4 edited'
EDITED_SHA = hashlib.sha256(EDITED).hexdigest()
APPROVED = [
    f'--pdf-sha256={EDITED_SHA}',
    '--plan=f1',
]  # what a paid check carries (estimate_file()'s fingerprint is f1)


def waiting_copy(t, name='bk', label='he1'):
    """An edited copy at its review stop, as far as the app can tell (synthetic files)."""
    R = t / 'runs' / name / label
    (R / '_handedit').mkdir(parents=True, exist_ok=True)
    (R / 'workorder.ai.json').write_text('{}')
    (R / '_handedit' / 'edited.pdf').write_bytes(EDITED)
    (R / '_handedit' / 'hand_edit.json').write_text(
        json.dumps(
            {
                'schema': 'hand_edit/1',
                'to': 'review',
                'by': 'Pat',
                'edited': {'file': 'edited.pdf', 'sha256': EDITED_SHA},
                'figures_changed': [{'page': 1, 'alt': 'x'}],
            }
        )
    )
    return R


def estimate_file(R, worst=0.03, model=MODEL, prompt=PROMPT, credit=14.3, **kw):
    e = {
        'schema': 'handedit-check-estimate/1',
        'model': model,
        'prompt_file': 'handedit_check_v3.md',
        'prompt_sha256': prompt,
        'fingerprint': 'f1',
        'figures': 2,
        'text_pages': 1,
        'input_est': 3000,
        'max_tokens': 3500,
        'worst_case_usd': worst,
        'cap_usd': 2.0,
        'price_per_million': [3.0, 15.0],
        'note': None,
        **kw,
    }
    if credit is not None:
        e['credit_available_usd'] = credit
    (R / '_handedit').mkdir(parents=True, exist_ok=True)
    (R / hecheck.ESTIMATE).write_text(json.dumps(e))
    return e


def saved_check(R, cost=0.02, outcome='done'):
    (R / '_handedit').mkdir(parents=True, exist_ok=True)
    (R / hecheck.SAVED).write_text(
        json.dumps(
            {
                'schema': hecheck.FORMAT,
                'cost_usd': cost,
                'outcome': outcome,
                'model': 'm',
                'prompt_file': 'handedit_check_v3.md',
                'prompt_sha256': 'abc',
                'date': '2026-11-18T10:00:00',
                'sent': {'figures': [{'obj': '1 0', 'page': 1}], 'text_pages': []},
                'kept': {'alt': [{'obj': '1 0', 'alt': 'A green square.'}]},
                'dropped': [],
            }
        )
    )


# ------------------------------------------------------------------ lib/costs.py
def test_the_estimate_has_the_shape_the_pages_read(setup):
    R = waiting_copy(setup)
    estimate_file(R)
    e = costs.estimate(str(R), 'handedit_check')
    assert (
        e['schema'] == 'cost-estimate/1'
        and e['kind'] == 'handedit_check'
        and e['ceiling_usd'] == 0.03
        and e['requests'] == 1
        and e['figures'] == 2
    )
    assert e['blocked'] is None and e['fits'] == {'per_call': True, 'per_book': True, 'credit': True}
    assert e['bounds'] == {'MAX_USD': 0.04, 'BOOK_MAX_USD': 0.04} and e['expected'] is None
    fp = e['fingerprint']
    estimate_file(R, credit=99.0)
    assert costs.estimate(str(R), 'handedit_check')['fingerprint'] == fp  # the credit is not covered
    estimate_file(R, fingerprint='f2')
    assert costs.estimate(str(R), 'handedit_check')['fingerprint'] != fp  # another request is


def test_no_estimate_file_is_no_estimate(setup):
    assert costs.estimate(str(waiting_copy(setup)), 'handedit_check') is None


@pytest.mark.parametrize(
    'kw,code',
    [
        ({'worst': 2.5}, 'per_call'),
        ({'credit': 0.001}, 'credit'),
        ({'credit': None}, 'no_credit'),
        ({'model': 'openai/gpt-5'}, 'model'),
    ],
)
def test_the_estimate_is_blocked_like_the_work_orders(setup, kw, code):
    R = waiting_copy(setup)
    estimate_file(
        R,
        **{('worst' if k == 'worst' else k): v for k, v in kw.items()}
        if 'worst' not in kw
        else {'worst_case_usd': kw['worst']},
    )
    assert costs.estimate(str(R), 'handedit_check')['blocked']['code'] == code


def test_the_check_counts_toward_the_pdfs_money_and_the_after_line(setup):
    R = waiting_copy(setup)
    (R / 'run.json').write_text(json.dumps({'no_model': 'no AI call: a PDF edited by hand', 'usage': {'cost_usd': 0}}))
    assert costs.book_spent(str(R)) == 0 and costs.after_line(str(R)) == 'AI Cost: ' + costs.NO_MODEL_WORDS
    saved_check(R, cost=0.02)
    a = costs.actual(str(R))
    assert (
        a['usd'] == 0.02
        and a['calls'] == 1
        and a['no_model']
        and a['check_usd'] == 0.02
        and costs.book_spent(str(R)) == 0.02
    )
    assert costs.after_line(str(R)) == f'AI Cost: $0.02 ({costs.CHECK_WORDS})'


def test_a_cut_off_check_that_was_charged_still_counts(setup):
    R = waiting_copy(setup)
    saved_check(R, cost=0.05, outcome='cut_off')
    assert hecheck.paid(str(R)) == 0.05 and costs.book_spent(str(R)) == 0.05


def test_a_finished_record_counts_the_check_once(tmp_path):
    rec = {
        'run': {'no_model': 'no AI call: a PDF edited by hand', 'usage': {'cost_usd': 0}},
        'cost_total_usd': 0.02,
        'document': {'pages': 4},
        'hand_edit': {'ai_check': {'cost_usd': 0.02, 'outcome': 'done'}},
    }
    a = costs.actual(str(tmp_path), rec)
    assert a['usd'] == 0.02 and a['calls'] == 1 and a['no_model']


# ------------------------------------------------------------------ lib/origin.py
def test_ai_call_shows_the_checks_cost_and_still_says_no_work_order_call():
    rec = {
        'run': {'no_model': 'no AI call: a PDF edited by hand'},
        'document': {'pages': 4},
        'hand_edit': {
            'ai_check': {
                'cost_usd': 0.021,
                'model': 'anthropic/x',
                'prompt_file': 'handedit_check_v3.md',
                'prompt_sha256': 'abc',
                'date': '2026-11-18',
            }
        },
    }
    ai = origin.summary(rec)
    assert ai['cost_usd'] == 0.021 and ai['no_model'] and ai['hand_edit_check']['model'] == 'anthropic/x'
    cost, model = origin.words(ai)
    assert (
        '$0.021' in cost
        and 'no AI call for the work order' in cost
        and 'handedit_check_v3' in model
        and 'None' not in cost + model
    )
    assert (
        origin.words(origin.summary({'run': {'no_model': 'no AI call: x'}}))[0] == '$0: no AI call'
    )  # no check: as before


# ------------------------------------------------------------------ webapp/spend.py
def test_authorize_binds_the_job_to_the_estimate_shown(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    estimate_file(R)
    fp = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
    a = SP.authorize(s, 'handedit_check', 'bk/he1', str(R), fp)
    assert a['argv'] == [sys.executable, 'handedit_check.py', str(R), *APPROVED, '--model', MODEL]
    assert (
        a['env_set'] == {'AUTO': '1', 'MAX_USD': '0.04', 'BOOK_MAX_USD': '0.04'}
        and a['extra']['fingerprint'] == fp
        and not a['extra']['test']
    )
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'handedit_check', 'bk/he1', str(R), 'not-the-fingerprint')
    assert str(e.value) == SP.CHANGED


def test_authorize_refuses_an_estimate_for_other_instructions_or_a_model_that_changed(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    for kw in ({'prompt': 'deadbeefdeadbeef'}, {'model': 'anthropic/not-the-default'}):
        estimate_file(R, **kw)
        fp = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
        with pytest.raises(SP.Refused) as e:
            SP.authorize(s, 'handedit_check', 'bk/he1', str(R), fp)
        assert str(e.value) == SP.OUT_OF_DATE


def test_authorize_refuses_what_the_limits_block(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    estimate_file(R, credit=0.001)
    fp = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
    with pytest.raises(SP.Refused, match='credit'):
        SP.authorize(s, 'handedit_check', 'bk/he1', str(R), fp)


def test_test_mode_uses_a_saved_reply_and_never_sends(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    estimate_file(R, credit=None)
    reply = setup / 'replies'
    reply.mkdir()
    s['test_reply_dir'] = str(reply)
    fp = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
    with pytest.raises(SP.Refused, match='no saved test reply'):
        SP.authorize(s, 'handedit_check', 'bk/he1', str(R), fp)
    (reply / 'handedit_check.txt').write_text('```json\n{}\n```')
    a = SP.authorize(s, 'handedit_check', 'bk/he1', str(R), fp)
    assert (
        a['argv'][-2:] == ['--reply', str(reply / 'handedit_check.txt')] and a['env_set'] == {} and a['extra']['test']
    )


# ------------------------------------------------------------------ webapp/runs.py
def test_the_estimate_job_is_free_and_the_spend_job_is_paid(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    j = RN.start_ai_check(s, 'bk/he1', str(R), 'estimate')
    assert (
        j['kind'] == 'ai-estimate'
        and not j['paid']
        and j['argv'][1:] == ['handedit_check.py', str(R), '--dry-run']
        and 'AUTO' not in j['env_set']
        and 'AUTO' not in j['env']
    )
    jobs.update(s['jobs'], j['id'], status='done')
    estimate_file(R)
    fp = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
    sp = RN.start_ai_check(s, 'bk/he1', str(R), 'spend', {'fingerprint': fp})
    assert (
        sp['kind'] == 'spend'
        and sp['paid']
        and sp['env_set']['AUTO'] == '1'
        and sp['fingerprint'] == fp
        and 'AI check' in sp['what']
    )
    assert (
        RN.heading(sp) == 'Processing: Draft with the AI' and sp['check'] is True
    )  # told by a field, not by the label's words
    sp['what'] = 'something else entirely'
    assert RN.heading(sp) == 'Processing: Draft with the AI'
    assert RN.heading(j) == 'Processing: Cost Estimate (Draft with the AI)'


def test_the_spend_job_needs_the_estimate_that_was_shown(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    estimate_file(R)
    with pytest.raises(ValueError, match='estimate changed'):
        RN.start_ai_check(s, 'bk/he1', str(R), 'spend', {'fingerprint': 'stale'})
    assert not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'spend']


def test_only_an_edited_copy_waiting_for_its_review_can_be_checked(setup):
    s = settings(setup)
    plain = setup / 'runs' / 'bk' / 'plain'
    plain.mkdir(parents=True)
    (plain / 'workorder.ai.json').write_text('{}')  # waiting, but not a hand edit
    with pytest.raises(ValueError, match='hand edit'):
        RN.start_ai_check(s, 'bk/plain', str(plain), 'estimate')
    done = waiting_copy(setup, label='he2')
    (done / 'record.json').write_text('{}')
    with pytest.raises(ValueError, match='hand edit'):
        RN.start_ai_check(s, 'bk/he2', str(done), 'estimate')
    rev = waiting_copy(setup, label='he3')
    (rev / 'review.json').write_text('{}')
    with pytest.raises(ValueError, match='review is finished'):
        RN.start_ai_check(s, 'bk/he3', str(rev), 'estimate')
    assert (
        RN.ai_check_view(s, str(plain)) is None
        and RN.ai_check_view(s, str(done)) is None
        and RN.ai_check_view(s, str(rev)) is None
    )


def test_the_run_page_offers_the_estimate_then_the_result(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    v = RN.ai_check_view(s, str(R))
    assert v == {'done': None, 'estimate': None}
    estimate_file(R)
    v = RN.ai_check_view(s, str(R))
    assert (
        v['estimate']['ceiling_usd'] == 0.03
        and v['estimate']['figures'] == 2
        and v['estimate']['blocked'] is None
        and v['done'] is None
    )
    saved_check(R)
    v = RN.ai_check_view(s, str(R))
    assert v['done']['outcome'] == 'done' and v['done']['cost_usd'] == 0.02 and 'None' not in v['done']['words']


def test_no_other_job_kind_may_carry_the_check_paid(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    with pytest.raises(ValueError):
        jobs.create(
            s['jobs'],
            'ai-estimate',
            'bk/he1',
            ['true'],
            config.child_env(s, {'AUTO': '1'}),
            env_set={'AUTO': '1'},
            R=str(R),
        )
    with pytest.raises(ValueError):
        jobs.create(s['jobs'], 'ai-estimate', 'bk/he1', ['true'], config.child_env(s), paid=True, R=str(R))


# ------------------------------------------------------------------ the routes, over HTTP
def test_the_routes_reach_an_edited_copy_that_waits_for_its_review(app):
    """A waiting run has no record.json, so find_run finds it only for the actions that ask for it (the first version of these
    routes did not, and answered 404 to every press of the buttons)."""
    port, t = app['port'], app['t']
    waiting_copy(t, name='book', label='he1')
    assert post(port, '/api/run/book/nope/ai-estimate')[0] == 404  # no such run
    st, b = post(port, '/api/run/book/r1/ai-estimate')  # a finished run that is not a copy
    assert st == 409 and 'hand edit' in b['error']
    st, b = post(port, '/api/run/book/he1/ai-check', {'fingerprint': 'x'})  # reached, and refused for its own reason
    assert st == 409 and 'no estimate' in b['error']
    st, b = post(port, '/api/run/book/he1/ai-estimate')
    assert st == 202 and b['job']['kind'] == 'ai-estimate'


# ------------------------------------------------------------------ trying again, and what a finished check job says
def test_a_check_that_gave_no_draft_may_be_asked_for_again(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    saved_check(R, outcome='cut_off', cost=0.05)
    v = RN.ai_check_view(s, str(R))['done']
    assert v['outcome'] == 'cut_off' and v['retry'] is True and v['cost_usd'] == 0.05
    saved_check(R)
    assert RN.ai_check_view(s, str(R))['done']['retry'] is False
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert (
        'const again = !c.done || c.done.retry;' in js
        and 'if (again) h += \'<button type="button" id="pp-ai-est"' in js
    )


def test_a_finished_check_job_never_reads_ready_for_review(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    estimate_file(R)  # workorder.ai.json exists, record.json does not
    fp = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
    j = RN.start_ai_check(s, 'bk/he1', str(R), 'spend', {'fingerprint': fp})
    j = jobs.update(s['jobs'], j['id'], status='done', ended='2026-11-18T10:00:00')
    saved_check(R)
    assert RN.result(str(R), j, {}).startswith('drafts ready')
    saved_check(R, outcome='cut_off')
    out = RN.result(str(R), j, {})
    assert out.startswith('finished, but it gave no draft') and 'cut off' in out and 'eady for review' not in out
    e = jobs.update(
        s['jobs'],
        RN.start_ai_check.__globals__['jobs'].create(
            s['jobs'], 'ai-estimate', 'bk/he1', ['true'], config.child_env(s), R=str(R)
        )['id'],
        status='done',
        ended='2026-11-18T10:00:00',
    )
    assert RN.result(str(R), e, {}).startswith('Ready') and 'review' not in RN.result(str(R), e, {})
    sp = dict(j, check=None)
    assert RN.result(str(R), sp, {}).startswith(
        'Ready for review'
    )  # the AI request itself: "AI Remediation → Ready for review"


# ------------------------------------------------------------------ the reviewer's requests (#179)
OBJ = '1 0'
ASKS = [{'kind': 'alt', 'target': OBJ, 'hint': 'placeholder for a map of Oʻahu'}, {'kind': 'reread', 'target': 1}]


def asked_check(R, outcome='done', defer=True):
    """A finished check that deferred the one figure (with its obj) and was unsure of the one changed page."""
    (R / '_handedit').mkdir(parents=True, exist_ok=True)
    kept = {'text_pages': [{'page': 1, 'verdict': 'unsure', 'why': 'a word changed'}]}
    if defer:
        kept['deferrals'] = [{'what': 'Cover', 'why': 'it may be a placeholder', 'pages': [1], 'obj': OBJ}]
    (R / hecheck.SAVED).write_text(
        json.dumps(
            {
                'schema': hecheck.FORMAT,
                'cost_usd': 0.02,
                'outcome': outcome,
                'model': 'm',
                'prompt_file': 'handedit_check_v3.md',
                'prompt_sha256': 'abc',
                'date': '2026-11-18T10:00:00',
                'sent': {'figures': [{'obj': OBJ, 'page': 1, 'edit': 'new_image'}], 'text_pages': [1]},
                'kept': kept if outcome == 'done' else None,
                'dropped': [],
            }
        )
    )


def ask_estimate_file(R, asks=ASKS, worst=0.02, **kw):
    e = estimate_file(R, worst=worst, asks=asks, figures=1, text_pages=1, **kw)
    (R / hecheck.ESTIMATE).unlink()
    (R / hecheck.ASK_ESTIMATE).write_text(json.dumps(e))
    return e


def ask_fp(s, R):
    return costs.estimate(str(R), 'handedit_ask', costs.limits_of(s))['fingerprint']


def test_requests_are_offered_only_after_a_finished_check_with_the_deferred_ones_ticked(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    assert 'asks' not in RN.ai_check_view(s, str(R))
    asked_check(R, outcome='cut_off')
    assert 'asks' not in RN.ai_check_view(s, str(R))
    asked_check(R)
    a = RN.ai_check_view(s, str(R))['asks']
    assert a['figures'] == [
        {
            'target': OBJ,
            'page': 1,
            'edit': 'new_image',
            'state': 'none',
            'why': 'it may be a placeholder',
            'asked': None,
            'ticked': True,
        }
    ]
    assert (
        a['pages'] == [{'page': 1, 'verdict': 'unsure', 'ticked': True}]
        and a['rounds'] == 0
        and a['unanswered'] == []
        and a['estimate'] is None
    )
    ask_estimate_file(R)
    e = RN.ai_check_view(s, str(R))['asks']['estimate']
    assert e['asks'] == ASKS and e['ceiling_usd'] == 0.02 and e['blocked'] is None and e['fingerprint'] == ask_fp(s, R)
    assert RN.ai_check_view(s, str(R))['estimate'] is None  # the check's own estimate is a different file


def test_a_drafted_figure_and_a_sure_page_are_not_ticked(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    saved_check(R)
    a = RN.ai_check_view(s, str(R))['asks']
    assert a['figures'][0]['state'] == 'drafted' and a['figures'][0]['ticked'] is False and a['pages'] == []


def test_the_request_estimate_job_is_free_and_writes_the_cleaned_requests(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    asked_check(R)
    j = RN.start_ai_check(s, 'bk/he1', str(R), 'ask-estimate', {'asks': ASKS + [{'kind': 'alt', 'target': '9 9'}]})
    af = str(R / hecheck.ASKS_FILE)
    assert (
        j['kind'] == 'ai-estimate'
        and not j['paid']
        and j['argv'][1:] == ['handedit_check.py', str(R), '--asks', af, '--dry-run']
        and 'AUTO' not in j['env']
    )
    assert json.load(open(af)) == ASKS and RN.heading(j) == 'Processing: Cost Estimate (Ask the AI for More)'
    jobs.update(s['jobs'], j['id'], status='done')
    with pytest.raises(ValueError, match='Nothing was asked'):
        RN.start_ai_check(s, 'bk/he1', str(R), 'ask-estimate', {'asks': []})
    with pytest.raises(ValueError, match='Nothing can be asked'):
        RN.start_ai_check(s, 'bk/he1', str(R), 'ask-estimate', {'asks': [{'kind': 'alt', 'target': '9 9'}]})
    asked_check(R, outcome='cut_off')
    with pytest.raises(ValueError, match='finished check'):
        RN.start_ai_check(s, 'bk/he1', str(R), 'ask-estimate', {'asks': ASKS})


def test_the_request_spend_job_is_bound_to_the_estimate_and_its_requests(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    asked_check(R)
    ask_estimate_file(R)
    fp = ask_fp(s, R)
    a = SP.authorize(s, 'handedit_ask', 'bk/he1', str(R), fp, ASKS)
    af = str(R / hecheck.ASKS_FILE)
    asked = ['--asks', af, f'--asks-sha256={hashlib.sha256(open(af, "rb").read()).hexdigest()}']
    assert (
        a['argv'] == [sys.executable, 'handedit_check.py', str(R), *APPROVED, *asked, '--model', MODEL]
        and a['env_set']['AUTO'] == '1'
        and 'AI requests' in a['extra']['what']
    )
    assert json.load(open(af)) == ASKS  # the estimate's own requests, written for the job
    for other in (ASKS[:1], [dict(ASKS[0], hint='another hint'), ASKS[1]], list(reversed(ASKS)), []):
        with pytest.raises(SP.Refused) as e:
            SP.authorize(s, 'handedit_ask', 'bk/he1', str(R), fp, other)
        assert str(e.value) == SP.CHANGED  # a changed tick or hint after the estimate
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'handedit_ask', 'bk/he1', str(R), 'stale', ASKS)
    assert str(e.value) == SP.CHANGED
    sp = RN.start_ai_check(s, 'bk/he1', str(R), 'ask', {'fingerprint': fp, 'asks': ASKS})
    assert (
        sp['kind'] == 'spend'
        and sp['paid']
        and sp['check'] is True
        and sp['ask'] is True
        and RN.heading(sp) == 'Processing: Ask the AI for More'
    )
    with pytest.raises(ValueError, match='estimate changed'):
        RN.start_ai_check(s, 'bk/he1', str(R), 'ask', {'fingerprint': fp, 'asks': ASKS[:1]})


def test_the_check_estimate_never_covers_the_requests_and_the_reverse(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    asked_check(R)
    estimate_file(R)
    fp = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
    with pytest.raises(SP.Refused, match='no estimate for these requests'):
        SP.authorize(s, 'handedit_ask', 'bk/he1', str(R), fp, ASKS)
    ask_estimate_file(R)
    fp2 = ask_fp(s, R)
    with pytest.raises(SP.Refused, match='no estimate for this check'):
        SP.authorize(s, 'handedit_check', 'bk/he1', str(R), fp2)  # the check's own file is not there


def test_request_test_mode_uses_its_own_saved_reply(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    asked_check(R)
    ask_estimate_file(R, credit=None)
    reply = setup / 'replies'
    reply.mkdir()
    s['test_reply_dir'] = str(reply)
    fp = ask_fp(s, R)
    (reply / 'handedit_check.txt').write_text('```json\n{}\n```')  # the check's reply is not the request's
    with pytest.raises(SP.Refused, match='no saved test reply for these requests'):
        SP.authorize(s, 'handedit_ask', 'bk/he1', str(R), fp, ASKS)
    (reply / 'handedit_ask.txt').write_text('```json\n{}\n```')
    a = SP.authorize(s, 'handedit_ask', 'bk/he1', str(R), fp, ASKS)
    assert a['argv'][-2:] == ['--reply', str(reply / 'handedit_ask.txt')] and a['env_set'] == {} and a['extra']['test']


def test_a_finished_request_job_reads_by_its_own_round(setup):
    s = settings(setup)
    R = waiting_copy(setup)
    asked_check(R)
    ask_estimate_file(R)
    j = RN.start_ai_check(s, 'bk/he1', str(R), 'ask', {'fingerprint': ask_fp(s, R), 'asks': ASKS})
    j = jobs.update(s['jobs'], j['id'], status='done', ended='2026-11-18T10:00:00')
    d = json.load(open(R / hecheck.SAVED))
    d['asks'] = [{'outcome': 'done', 'asks': ASKS, 'unanswered': []}]
    (R / hecheck.SAVED).write_text(json.dumps(d))
    assert RN.result(str(R), j, {}).startswith('answers ready')
    d['asks'] = [{'outcome': 'cut_off', 'asks': ASKS, 'unanswered': []}]
    (R / hecheck.SAVED).write_text(json.dumps(d))
    out = RN.result(str(R), j, {})
    assert out.startswith('finished, but the AI gave no answer') and 'earlier answers stay' in out


def test_the_request_routes_reach_an_edited_copy_that_waits_for_its_review(app):
    port, t = app['port'], app['t']
    R = waiting_copy(t, name='book', label='he1')
    assert post(port, '/api/run/book/nope/ai-ask-estimate', {'asks': ASKS})[0] == 404
    st, b = post(port, '/api/run/book/r1/ai-ask-estimate', {'asks': ASKS})
    assert st == 409 and 'hand edit' in b['error']
    st, b = post(port, '/api/run/book/he1/ai-ask-estimate', {'asks': ASKS})
    assert st == 409 and 'finished check' in b['error']  # no check yet
    asked_check(R)
    st, b = post(port, '/api/run/book/he1/ai-ask-estimate', {})
    assert st == 409 and 'Nothing was asked' in b['error']
    st, b = post(port, '/api/run/book/he1/ai-ask', {'fingerprint': 'x', 'asks': ASKS})
    assert st == 409 and 'no estimate' in b['error']
    st, b = post(port, '/api/run/book/he1/ai-ask-estimate', {'asks': ASKS})
    assert st == 202 and b['job']['kind'] == 'ai-estimate'


def test_the_panel_offers_ask_the_ai_for_more_only_for_a_finished_check_and_never_sends_by_itself():
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert "tc('Ask the AI for More')" in js and "c.done.outcome !== 'done'" in js  # only after a finished check
    assert 'data-act="ai-ask-estimate"' in js and 'data-act="ai-ask"' in js and "act === 'ai-ask'" in js
    assert (
        'askKey(l) === askKey(e.asks' in js and 'maxlength="\' + HINT_MAX' in js and 'HINT_MAX = 300' in js
    )  # Spend shows only for the estimate's own requests
    assert 'Alt Text and Long Description' in js and "'Nothing'" in js and "esc('Read again: PDF '" in js
