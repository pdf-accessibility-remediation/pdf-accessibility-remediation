"""test_webapp_held.py: #151 (App: hold the review when AI requests did not finish) in the app. A run stopped for its
review (REVIEW=1) whose AI steps did not finish is held: "Open the review page" is refused, the run page shows each
missing part with "Ask the AI again" (paid, through webapp/spend.py), "Get a new estimate" (free) and "Review without the
missing suggestions" (a name, then lib/aistatus.py set_override); the home and batch pages say "AI Suggestions Missing".

    python -m pytest tests/test_webapp_held.py -q

No book, no model, no network: the outcome files are synthetic, the credit is patched, and the one subprocess (the
estimate job's own command) runs against tests/fakeor's fake OpenRouter.
"""

import hashlib, os, sys, json, subprocess
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import aistatus as AS, applysource, costs  # noqa: E402
from webapp import jobs, runs, spend as SP, home as HM, logs, failures  # noqa: E402
from test_webapp import setup, settings, get, app, sha  # noqa: E402,F401  (fixtures)

CLAUDE = 'anthropic/claude-sonnet-5.5'


def held_run(t, part='language', expected=0.45, name='book', label='rv', base=None):
    """A REVIEW=1 stop whose language step (or page readings) stopped with an error, with run_api.sh's retry estimate."""
    W = (base or t / 'runs' / name) / label
    (W / '_intake').mkdir(parents=True)
    (W / '_audit').mkdir()
    src = t / 'samples' / f'{label}.pdf'
    src.write_bytes(b'%PDF-1.4 the original ' + label.encode())
    (W / '_intake' / 'intake.json').write_text(json.dumps({'original': {'file': f'{label}.pdf', 'sha256': sha(src)}}))
    (W / 'workorder.ai.json').write_text('{}')
    (W / 'review_items.json').write_text('{}')
    (W / 'review_stop.json').write_text(
        json.dumps(
            {'src': str(src), 'name': name, 'env': {'OCR_LANG': 'eng', 'MODEL': CLAUDE, 'LANGUAGE_MODEL': CLAUDE}}
        )
    )
    AS.create(str(W))
    x = {'expected': {'usd': expected}} if expected is not None else {}
    if part in ('language', 'both'):
        (W / 'language_estimate.json').write_text(json.dumps({'to_send': 2}))
        AS.record(str(W), 'language', 'error', AS.WORDS['error'], 'RuntimeError: boom')
        (W / 'language_retry_estimate.json').write_text(
            json.dumps(
                {
                    'schema': 'language-estimate/1',
                    'model': CLAUDE,
                    'prompt_sha256': SP.current_language_prompt(),
                    'to_send': 2,
                    'worst_case_usd': 0.8234,
                    'per_call_worst_usd': 0.42,
                    **x,
                }
            )
        )
    if part in ('pages', 'both'):
        (W / '_audit' / 'page_reads.json').write_text(
            json.dumps({'pages': [{'page': 3, 'image': 'p3.png'}, {'page': 4, 'image': 'p4.png'}]})
        )
        AS.record(str(W), 'pages', 'credit', AS.WORDS['credit'])
        (W / 'page_reads_retry_estimate.json').write_text(
            json.dumps(
                {
                    'schema': 'page-reads-estimate/1',
                    'model': CLAUDE,
                    'to_read': 2,
                    'worst_case_usd': 0.3101,
                    'per_page_worst_usd': 0.16,
                    **x,
                }
            )
        )
    return W, src


@pytest.fixture
def credit(monkeypatch):
    c = {'usd': 50.0}
    monkeypatch.setattr(SP, 'credit_read', lambda s: c['usd'])
    monkeypatch.setattr(SP, 'check_credit', lambda s: {'usd': c['usd']})
    return c


# ------------------------------------------------------------------ the card
def test_the_card_names_each_part_and_the_cost_shown(setup):
    s = settings(setup)
    W, _ = held_run(setup)
    h = runs.waiting_state(s, 'book/rv', str(W))['held']
    assert h['intro'] == "Some AI suggestions are missing, so the review can't start yet."
    assert h['parts'] == [
        {
            'heading': 'Language Suggestions Not Finished',
            'text': 'The step stopped with an error (2 requests not finished).',
            'detail': 'RuntimeError: boom',
        }
    ]
    assert (
        h['retry']['cost'] == 'This uses AI credit: Expected Cost: $0.45 · Max Estimated Cost: $0.83.'
        and h['retry']['note'] is None
    )
    assert h['retry']['fingerprint'] == SP.retry_fingerprint(str(W), 'language') and h['estimate'] and h['test'] is None
    assert (
        h['without']
        == '"Review without the missing suggestions" lets the review start without them. Your name is recorded with this choice.'
    )
    W2, _ = held_run(setup, label='rv2', expected=None)
    assert runs.held_view(s, 'book/rv2', str(W2))['retry']['cost'] == 'This uses AI credit: Max Estimated Cost: $0.83.'


def test_pages_go_first_and_say_why_the_language_waits(setup):
    s = settings(setup)
    W, _ = held_run(setup, part='both')
    h = runs.held_view(s, 'book/rv', str(W))
    assert [p['heading'] for p in h['parts']] == ['Language Suggestions Not Finished', 'Page Readings Not Finished']
    assert h['parts'][1]['text'] == 'There was not enough AI credit (2 pages not read).'
    assert (
        h['retry']['part'] == 'pages'
        and h['retry']['cost'] == 'This uses AI credit: Expected Cost: $0.45 · Max Estimated Cost: $0.32.'
    )
    assert h['retry']['note'] == (
        '"Ask the AI again" requests the page readings first. The language suggestions are estimated again afterward, '
        'because the readings change some of the words.'
    )


def test_a_part_left_out_for_its_cost_offers_only_the_override(setup):
    s = settings(setup)
    W, _ = held_run(setup)
    AS.record(str(W), 'language', 'cap', AS.WORDS['cap']['language'])
    h = runs.held_view(s, 'book/rv', str(W))
    assert h['parts'][0]['heading'] == 'Language Suggestions Not Made' and h['retry'] is None and not h['estimate']
    assert h['parts'][0]['text'] == AS.WORDS['cap']['language']


def test_a_missing_or_refused_estimate_offers_a_new_one(setup):
    s = settings(setup)
    W, _ = held_run(setup)
    (W / 'language_retry_estimate.json').unlink()
    h = runs.held_view(s, 'book/rv', str(W))
    assert h['retry'] is None and h['estimate'] and h['why'] == SP.NO_RETRY_ESTIMATE
    (W / 'language_retry_estimate.json').write_text(
        json.dumps(
            {'to_send': 2, 'worst_case_usd': 9, 'model': CLAUDE, 'refused': {'why': 'cap', 'words': 'Too much.'}}
        )
    )
    h = runs.held_view(s, 'book/rv', str(W))
    assert h['retry'] is None and h['estimate'] and h['why'] == 'Too much.'


# ------------------------------------------------------------------ the hold and the override
def test_the_first_review_is_refused_while_held_and_opens_after_the_override(setup):
    s = settings(setup)
    W, _ = held_run(setup)
    with pytest.raises(ValueError) as e:
        runs.start_first_review(s, 'book/rv', str(W), 8123)
    assert str(e.value) == (
        "The review can't start yet because some AI suggestions are missing. Language Suggestions Not Finished: The step "
        'stopped with an error (2 requests not finished). Select "Ask the AI again" or "Review without the missing suggestions".'
    )
    for by in ('', '   ', None):
        with pytest.raises(ValueError, match='Enter your name in "Your Name".'):
            runs.review_without(s, 'book/rv', str(W), by)
    assert not (W / 'ai_override.json').exists()
    d = runs.review_without(s, 'book/rv', str(W), ' Kim ')
    assert d['by'] == 'Kim' and json.load(open(W / 'ai_override.json'))['by'] == 'Kim'
    assert runs.waiting_state(s, 'book/rv', str(W))['held'] is None  # no card after the override
    assert runs.start_first_review(s, 'book/rv', str(W), 8123)['kind'] == 'review'
    with pytest.raises(ValueError, match='No AI suggestions are missing'):
        runs.review_without(s, 'book/rv', str(W), 'Kim')


def test_the_route_on_the_app(app):
    port, t = app['port'], app['t']
    W, _ = held_run(t)

    def post(path, body=None):
        st, b, _ = get(
            port,
            path,
            method='POST',
            headers={'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{port}'},
            body=json.dumps(body or {}),
        )
        return st, json.loads(b or b'{}')

    d = json.loads(get(port, '/api/run/book/rv')[1])
    assert d['mode'] == 'waiting' and d['held']['parts'][0]['heading'] == 'Language Suggestions Not Finished'
    st, b = post('/api/run/book/rv/review')
    assert st == 409 and b['error'].startswith("The review can't start yet because some AI suggestions are missing.")
    assert post('/api/run/book/rv/review-without', {'by': ''}) == (409, {'error': 'Enter your name in "Your Name".'})
    st, b = post('/api/run/book/rv/review-without', {'by': 'Kim'})
    assert st == 200 and b['override']['by'] == 'Kim'
    assert json.loads(get(port, '/api/run/book/rv')[1])['held'] is None
    st, b = post('/api/run/book/r1/ai-retry', {'fingerprint': 'x'})  # a finished run: nothing to ask again
    assert st == 409 and b['error'] == "This run isn't waiting for its review, so there is nothing to ask the AI again."


# ------------------------------------------------------------------ "Ask the AI again" and its Spend check
def test_ask_again_starts_a_bound_paid_job(setup, credit):
    s = settings(setup)
    W, src = held_run(setup)
    fp = runs.held_view(s, 'book/rv', str(W))['retry']['fingerprint']
    j = runs.start_ai_retry(s, 'book/rv', str(W), {'fingerprint': fp})
    assert (
        j['kind'] == 'ai-retry'
        and j['paid']
        and j['fingerprint'] == fp
        and j['argv'] == ['bash', 'run_api.sh', str(src), 'book', 'rv', f'--pdf-sha256={j["book_sha"]}']
        and j['book_sha'] == hashlib.sha256(open(src, 'rb').read()).hexdigest()
    )
    assert j['env_set'] == {
        'RUN_DIR': str(W),
        'OCR_LANG': 'eng',
        'AI_RETRY': '1',
        'AUTO': '1',
        'BOOK_MAX_USD': '50.00',
        'LANGUAGE_MODEL': CLAUDE,
        'LANGUAGE_MAX_USD': '0.83',
        'MODEL': CLAUDE,
    }
    assert j['env']['AI_RETRY'] == '1' and j['env']['LANGUAGE_MAX_USD'] == '0.83' and j['env']['PAGE_READS'] == 'off'
    v = runs.job_view(s, j)
    assert v['heading'] == 'Processing: Asking the AI Again' and v['action'] == 'Ask the AI again'
    W2, _ = held_run(setup, part='both', label='rv2')  # the page readings first
    j2 = runs.start_ai_retry(s, 'book/rv2', str(W2), {'fingerprint': SP.retry_fingerprint(str(W2), 'pages')})
    assert (
        j2['env_set']['PAGE_READS_MAX_USD'] == '0.32'
        and j2['env_set']['MODEL'] == CLAUDE
        and 'LANGUAGE_MAX_USD' not in j2['env_set']
    )


def test_ask_again_is_refused_when_the_run_is_not_waiting_not_held_or_overridden(setup, credit):
    s = settings(setup)
    W, _ = held_run(setup)
    fp = SP.retry_fingerprint(str(W), 'language')
    (W / 'record.json').write_text('{}')
    with pytest.raises(ValueError, match="isn't waiting for its review"):
        runs.start_ai_retry(s, 'book/rv', str(W), {'fingerprint': fp})
    W, _ = held_run(setup, label='ok')
    AS.record(str(W), 'language', 'done')
    (W / 'language_run.json').write_text(json.dumps({'estimate': {'requests': 0}, 'requests': []}))
    assert not AS.status(str(W))['held']
    with pytest.raises(ValueError, match=SP.NOTHING_TO_RETRY):
        runs.start_ai_retry(s, 'book/ok', str(W), {'fingerprint': SP.retry_fingerprint(str(W), 'language')})
    W, _ = held_run(setup, label='ov')
    AS.set_override(str(W), 'Kim')
    with pytest.raises(ValueError, match='opened without the missing suggestions'):
        runs.start_ai_retry(s, 'book/ov', str(W), {'fingerprint': SP.retry_fingerprint(str(W), 'language')})
    assert not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'ai-retry']


def test_a_changed_estimate_is_refused(setup, credit):
    s = settings(setup)
    W, _ = held_run(setup)
    fp = SP.retry_fingerprint(str(W), 'language')
    (W / 'language_run.json').write_text('{"requests": []}')  # the step's record changed since the card was shown
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'retry', 'book/rv', str(W), fp)
    assert (
        str(e.value) == 'The estimate changed since it was shown. Select "Get a new estimate" and look at the new cost.'
    )


def test_test_mode_refuses_ask_again_and_keeps_the_override(setup, credit):
    s = settings(setup, test_reply_dir=str(setup / 'replies'))
    W, _ = held_run(setup)
    h = runs.held_view(s, 'book/rv', str(W))
    assert h['retry'] is None and not h['estimate'] and h['test'] == '"Ask the AI again" isn\'t available in test mode.'
    with pytest.raises(SP.Refused, match="This isn't available in test mode."):
        SP.authorize(s, 'retry', 'book/rv', str(W), SP.retry_fingerprint(str(W), 'language'))
    assert runs.review_without(s, 'book/rv', str(W), 'Kim')['by'] == 'Kim'


def test_a_batch_pdf_must_fit_what_is_left_of_the_batch_limit(setup, credit, monkeypatch):
    s = settings(setup, limits={'per_batch_usd': 10})
    B = setup / 'runs' / 'batches' / 'b1'
    W, _ = held_run(setup, name='bk', label='bk', base=B)
    fp = SP.retry_fingerprint(str(W), 'language')
    monkeypatch.setattr(costs, 'batch_spent', lambda B_, rd=None, without=(): {'usd': 9.5})
    words = (
        "Asking the AI again could cost up to $0.83, more than the $0.50 left within this batch's limit of $10.00. "
        'The limit can be raised on the Settings page.'
    )
    with pytest.raises(SP.Refused) as e:
        SP.authorize(s, 'retry', 'batches/b1/bk', str(W), fp)
    assert str(e.value) == words
    card = runs.held_view(s, 'batches/b1/bk', str(W))  # said before the click too
    assert card['retry'] is None and card['why'] == words
    monkeypatch.setattr(costs, 'batch_spent', lambda B_, rd=None, without=(): {'usd': 1.0})
    a = SP.authorize(s, 'retry', 'batches/b1/bk', str(W), fp)
    assert (
        a['argv'][3:] == ['bk', 'b1', f'--pdf-sha256={a["extra"]["book_sha"]}']
        and a['env_set']['LANGUAGE_MAX_USD'] == '0.83'
    )


def test_the_credit_and_the_pdf_limit_are_checked(setup, credit):
    s = settings(setup)
    W, _ = held_run(setup)
    fp = SP.retry_fingerprint(str(W), 'language')
    credit['usd'] = 0.5
    with pytest.raises(SP.Refused, match=r'could cost up to \$0.83, more than the \$0.50 of credit left'):
        SP.authorize(s, 'retry', 'book/rv', str(W), fp)
    credit['usd'] = None
    with pytest.raises(
        SP.Refused, match="^Nothing was started. OpenRouter didn't give the credit. Select the button again"
    ):
        SP.authorize(s, 'retry', 'book/rv', str(W), fp)
    credit['usd'] = 50.0
    s2 = settings(setup, limits={'per_book_usd': 0.5})
    with pytest.raises(SP.Refused, match=r'This PDF could cost up to \$0.83, more than the limit of \$0.50 per PDF.'):
        SP.authorize(s2, 'retry', 'book/rv', str(W), fp)


def test_a_restart_leaves_ask_again_waiting_for_a_new_estimate(setup, credit):
    s = settings(setup)
    W, _ = held_run(setup)
    j = runs.start_ai_retry(s, 'book/rv', str(W), {'fingerprint': SP.retry_fingerprint(str(W), 'language')})
    jobs.recover(s['jobs'])
    assert jobs.load(s['jobs'], j['id'])['status'] == 'needs-spend'
    h = runs.held_view(s, 'book/rv', str(W))
    assert (
        h['retry'] is None
        and h['estimate']
        and h['restarted'].startswith('The app restarted before the AI request started')
    )
    e = runs.start_ai_retry_estimate(s, 'book/rv', str(W))
    assert (
        jobs.load(s['jobs'], j['id'])['status'] == 'superseded' and e['kind'] == 'ai-retry-estimate' and not e['paid']
    )
    assert e['argv'][1:] == [
        'name_languages.py',
        str(W / '_audit'),
        str(W),
        '--pdf',
        str(setup / 'samples' / 'rv.pdf'),
        '--dry-run',
        '--estimate-to',
        str(W / 'language_retry_estimate.json'),
        '--model',
        CLAUDE,
    ]
    assert 'AUTO' not in e['env'] and runs.job_view(s, e)['heading'] == 'Processing: New Cost Estimate'


def test_the_estimate_job_writes_only_the_retry_estimate(setup, tmp_path):
    """The job's own command, run as the job runs it (its environment), against tests/fakeor's fake OpenRouter."""
    from PIL import Image

    s = settings(setup)
    W, _ = held_run(setup, part='pages')
    for n in (3, 4):
        Image.new('RGB', (40, 60), 'white').save(W / '_audit' / f'p{n}.png')
    (W / 'page_reads_retry_estimate.json').unlink()
    before = {
        os.path.relpath(os.path.join(d, f), W): os.path.getmtime(os.path.join(d, f))
        for d, _, fs in os.walk(W)
        for f in fs
    }
    e = runs.start_ai_retry_estimate(s, 'book/rv', str(W))
    assert e['argv'][1:5] == ['read_pages.py', str(W / '_audit'), str(W), '--dry-run'] and '--outcome' not in e['argv']
    cfg = tmp_path / 'fake.json'
    cfg.write_text(json.dumps({'log': str(tmp_path / 'calls.jsonl')}))
    env = dict(
        e['env'],
        PYTHONPATH=os.path.join(HERE, 'tests', 'fakeor'),
        FAKE_OR=str(cfg),
        HTTPS_PROXY='http://127.0.0.1:9',
        https_proxy='http://127.0.0.1:9',
    )
    r = subprocess.run(e['argv'], cwd=HERE, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    after = {
        os.path.relpath(os.path.join(d, f), W): os.path.getmtime(os.path.join(d, f))
        for d, _, fs in os.walk(W)
        for f in fs
    }
    assert set(after) - set(before) == {'page_reads_retry_estimate.json'} and all(
        after[k] == v for k, v in before.items()
    )
    est = json.load(open(W / 'page_reads_retry_estimate.json'))
    assert est['to_read'] == 2 and est['model'] == CLAUDE and not (tmp_path / 'calls.jsonl').exists()  # no chat request


# ------------------------------------------------------------------ the home and batch pages, the log lines, the failures
def test_the_home_label_of_a_held_run(setup):
    s = settings(setup)
    W, _ = held_run(setup)
    assert [r['status'] for r in HM.index(s)['runs'] if r['run'] == 'book/rv'] == ['AI Suggestions Missing']
    AS.set_override(str(W), 'Kim')
    assert [r['status'] for r in HM.index(s)['runs'] if r['run'] == 'book/rv'] == [
        'Ready to Review'
    ]  # the cached row is read again


def test_the_retry_lines_are_run_api_shs():
    sh = open(os.path.join(HERE, 'run_api.sh'), encoding='utf-8').read()
    assert 'stage "retry: page readings via OpenRouter"' in sh and 'stage "retry: language tags via OpenRouter"' in sh
    assert 'stage "${RETRY:+retry: }review: page images (no model)"' in sh
    assert (
        "echo \"▶ asking the AI again for the unfinished $( [[ $RETRY_PART == pages ]] && echo 'page readings' || echo 'language suggestions' ) (the work order is not decided again)\""
        in sh
    )
    assert logs.plain('retry: page readings via OpenRouter') == 'sending pages to the AI for reading'
    assert logs.plain('retry: language tags via OpenRouter') == 'sending language tags to the AI'
    assert logs.plain('retry: review: page images (no model)') == 'preparing the review page'
    assert (
        logs.plain('asking the AI again for the unfinished language suggestions (the work order is not decided again)')
        == 'asking the AI again for the unfinished language suggestions'
    )


def test_a_failed_retry_explains_itself_on_the_card(setup, credit):
    s = settings(setup)
    W, _ = held_run(setup)
    j = runs.start_ai_retry(s, 'book/rv', str(W), {'fingerprint': SP.retry_fingerprint(str(W), 'language')})
    open(jobs.log_path(s['jobs'], j['id']), 'w').write(
        '▶ asking the AI again for the unfinished language suggestions (the work order is not decided again)\n'
        '▶ retry: language tags via OpenRouter\nTraceback (most recent call last):\nRuntimeError: x\n'
    )
    jobs.update(s['jobs'], j['id'], status='failed', exit=1)
    f = runs.held_view(s, 'book/rv', str(W))['failure']
    assert f['code'] == 'R1' and f['next'] == [] and f['details']['step'] == 'asking the AI again'
    assert HM.index(s)['runs'][0]['status'] == 'AI Suggestions Missing'  # never "Failed": the card says why


def test_a_held_pdf_in_a_batch_says_so_on_its_row(setup):
    from webapp import batches as BT

    s = settings(setup)
    B = setup / 'runs' / 'batches' / 'b1'
    W, _ = held_run(setup, name='bk', label='bk', base=B)
    row = BT._book_status(s, 'b1', {'name': 'bk'}, str(W), [], None)
    assert row['words'] == 'AI Suggestions Missing' and BT.tone(row, str(W)) == 'person'


def test_the_apps_retry_job_runs_run_api_sh(setup, credit, tmp_path):
    """The job "Ask the AI again" makes, run as the dispatcher would run it (its argv and its environment), against the fake
    OpenRouter: run_api.sh accepts the app's variables, sends only the failed request and the run is no longer held."""
    import test_ai_retry as TR

    src = TR.book(tmp_path)
    r, R, calls = TR.run(tmp_path, src, fail=(1, 2), REVIEW='1', AUTO='1', PAGE_READS='off')
    assert r.returncode == 0 and AS.status(str(R))['held'] and AS.retry_parts(AS.status(str(R))) == 'language', (
        r.stdout[-2000:]
    )
    s = settings(setup)
    j = runs.start_ai_retry(s, 'book/r1', str(R), {'fingerprint': SP.retry_fingerprint(str(R), 'language')})
    cfg = tmp_path / 'fake2.json'
    log = tmp_path / 'calls2.jsonl'
    cfg.write_text(json.dumps({'log': str(log)}))
    env = dict(
        j['env'],
        VERAPDF='off',
        PYTHONPATH=os.path.join(HERE, 'tests', 'fakeor'),
        FAKE_OR=str(cfg),
        OPENROUTER_API_KEY='test-not-a-key',
        HTTPS_PROXY='http://127.0.0.1:9',
        HTTP_PROXY='http://127.0.0.1:9',
        https_proxy='http://127.0.0.1:9',
        http_proxy='http://127.0.0.1:9',
        COST_HISTORY=str(tmp_path / 'ledger2.jsonl'),
        AI_PARALLEL='1',
        LANGUAGE_PARALLEL='1',
    )
    p = subprocess.run(j['argv'], cwd=HERE, env=env, capture_output=True, text=True, timeout=900)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-2000:]
    sent = [json.loads(l) for l in open(log, encoding='utf-8')]
    assert [c['kind'] for c in sent] == ['language'] and not AS.status(str(R))['held']
    assert '▶ retry: language tags via OpenRouter' in p.stdout


def test_the_batch_page_counts_held_pdfs_apart(setup):
    """review 29 M3: a batch's waiting PDFs with missing AI suggestions are counted apart, so the page doesn't tell them
    to "Finish review"."""
    from webapp import batches as BT

    settings(setup)
    B = setup / 'runs' / 'batches' / 'b1'
    held_run(setup, name='bk', label='bk', base=B)
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert (
        "' missing AI suggestions: open ' + (s.held === 1 ? 'it' : 'each') +" in js
        and "' to ask the AI again or to review without them.'" in js
    )
    src = open(os.path.join(HERE, 'webapp', 'batches.py'), encoding='utf-8').read()
    assert 'if HM.held(R): held_n += 1' in ' '.join(src.split()) and "'held': held_n" in src


def test_the_card_says_every_request_goes_again_when_the_instructions_changed(setup):
    """review 29 L1."""
    W, _ = held_run(setup)
    (W / 'language_run.json').write_text(
        json.dumps(
            {
                'estimate': {'requests': 3},
                'requests': [
                    {'n': 1, 'sha256': 'a', 'ids': ['1'], 'finish': 'stop'},
                    {'n': 2, 'sha256': 'b', 'ids': ['1'], 'error': {'code': 500}},
                ],
            }
        )
    )
    est = json.load(open(W / 'language_retry_estimate.json'))
    est.update(to_send=3, reused=0)
    (W / 'language_retry_estimate.json').write_text(json.dumps(est))
    assert (
        runs.all_again(str(W), 'language', est)
        == 'All 3 requests are sent again because the instructions for language suggestions have changed.'
    )
    est['reused'] = 1
    assert runs.all_again(str(W), 'language', est) is None


@pytest.mark.parametrize('model', [CLAUDE, 'anthropic/claude-sonnet-5'])
@pytest.mark.parametrize(
    'prompt,why',
    [
        ('older', 'the instructions for language suggestions have changed'),
        (None, 'the words to ask about, or the text around them, have changed'),
    ],
)
def test_the_card_says_what_changed_since_the_run(setup, model, prompt, why):
    """237c F1: which of the two it was. Another model is no reason (#227): it gets only what is missing."""
    W, _ = held_run(setup)
    (W / 'language_run.json').write_text(
        json.dumps(
            {
                'model': model,
                'prompt_sha256': prompt or SP.current_language_prompt(),
                'requests': [{'n': 1, 'sha256': 'a', 'ids': ['1'], 'finish': 'stop'}],
            }
        )
    )
    est = {**json.load(open(W / 'language_retry_estimate.json')), 'reused': 0}
    assert runs.all_again(str(W), 'language', est) == f'All 2 requests are sent again because {why}.'
    assert runs.all_again(str(W), 'language', {**est, 'to_send': 1}) == f'The request is sent again because {why}.'


def test_the_retry_estimate_job_uses_the_current_limit(setup):
    """review 29 M2: "Get a new estimate" runs under the step's limit from Settings (or the code's default), never the
    bound review_stop.json keeps."""
    s = settings(setup)
    W, _ = held_run(setup)
    st = json.load(open(W / 'review_stop.json'))
    st['env']['LANGUAGE_MAX_USD'] = '0.01'
    (W / 'review_stop.json').write_text(json.dumps(st))
    j = runs.start_ai_retry_estimate(s, 'book/rv', str(W))
    assert j['env_set'].get('LANGUAGE_MAX_USD') != '0.01'


def new_estimate(t, s, R):
    """ "Get a new estimate" for the run in R, its command run against tests/fakeor: the estimate it writes."""
    e = runs.start_ai_retry_estimate(s, 'book/r1', str(R))
    fake = dict(
        PYTHONPATH=os.path.join(HERE, 'tests', 'fakeor'),
        FAKE_OR=str(t / 'fake.json'),
        HTTPS_PROXY='http://127.0.0.1:9',
        https_proxy='http://127.0.0.1:9',
    )
    p = subprocess.run(e['argv'], cwd=HERE, env=dict(e['env'], **fake), capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
    return json.load(open(R / 'language_retry_estimate.json'))


def ask_again(s, R):
    """The settings "Ask the AI again" would send with, or Refused."""
    return SP.authorize(s, 'retry', 'book/r1', str(R), SP.retry_fingerprint(str(R), 'language'))['env_set']


@pytest.mark.parametrize('names', ['the stop', 'the run', 'a request'])
def test_a_new_estimate_after_a_model_that_is_not_claude_takes_the_default(setup, credit, names):
    """237c F7: a terminal retry named another model; the app's new estimate stayed with it, and "Ask the AI again" was refused.
    names: review_stop.json names it; or only the record does; or only its finished request (a later retry with Claude finished nothing)."""
    import test_ai_retry as T

    s = settings(setup)
    src = T.book(setup / 'samples')
    R = setup / 'run'
    other = 'openai/gpt-5'
    T.begun_with(setup, src, T.OLD, model=other)
    if names == 'a request':
        rec = json.load(open(R / 'language_run.json'))
        rec.update(model=T.OLD, earlier_models=[other])
        (R / 'language_run.json').write_text(json.dumps(rec))
    if names == 'the stop':
        st = json.load(open(R / 'review_stop.json'))
        st['env']['LANGUAGE_MODEL'] = other
        (R / 'review_stop.json').write_text(json.dumps(st))
    (setup / 'fake.json').write_text(json.dumps({**json.load(open(setup / 'fake.json')), 'more_models': [other]}))
    est = new_estimate(setup, s, R)
    assert est['model'] == SP.current_language_model() == T.NOW and (est['to_send'], est['reused']) == (
        1,
        1,
    )  # the other model's answer is kept (#227)
    assert runs.all_again(str(R), 'language', est) is None
    assert ask_again(s, R)['LANGUAGE_MODEL'] == T.NOW


def test_the_pages_left_go_to_claude_after_readings_by_another_model(setup, credit):
    """#227: the app's new estimate for the page readings, each kind of page by itself; the readings already made stay."""
    s = settings(setup)
    W, _ = held_run(setup, part='pages')
    other = 'google/gemini-3.8-flash'

    def argv(*rows, kept=CLAUDE):
        (W / 'page_reads_run.json').write_text(
            json.dumps(
                {
                    'pages': [
                        {'page': n, 'model': m, 'finish': 'stop', 'text': 'x', **({'kind': 'cjk'} if c else {})}
                        for n, (m, c) in enumerate(rows, 1)
                    ]
                }
            )
        )
        st = json.load(open(W / 'review_stop.json'))
        st['env'].pop('MODEL', None)
        st['env'].update({'MODEL': kept} if kept else {})
        (W / 'review_stop.json').write_text(json.dumps(st))
        j = runs.start_ai_retry_estimate(s, 'book/rv', str(W))
        a = j['argv']
        jobs.update(s['jobs'], j['id'], status='done', exit=0)
        return tuple(a[a.index(k) + 1] if k in a else None for k in ('--model', '--cjk-model'))

    today, cjk = SP.current_model_and_prompt()[0], SP.current_cjk_model()
    assert cjk == 'anthropic/claude-sonnet-5.6'
    assert argv() == argv((CLAUDE, True)) == (CLAUDE, None)
    assert argv((other, True)) == (CLAUDE, cjk)
    assert argv((other, False), kept=other) == argv((other, False), kept=None) == (today, None)


def test_ask_again_names_the_model_of_each_kind_of_page_it_sends(setup, credit):
    s = settings(setup)
    W, _ = held_run(setup, part='pages')
    other, p = 'google/gemini-3.8-flash', W / 'page_reads_retry_estimate.json'

    def sent(haw, cjk, cjk_to_read):
        p.write_text(
            json.dumps(
                {**json.load(open(p)), 'model': haw, 'models': {'haw': haw, 'cjk': cjk}, 'cjk_to_read': cjk_to_read}
            )
        )
        e = SP.authorize(s, 'retry', 'book/rv', str(W), SP.retry_fingerprint(str(W), 'pages'))['env_set']
        return e['MODEL'], e.get('PAGE_READS_CJK_MODEL')

    assert (
        sent(CLAUDE, CLAUDE, 1) == (CLAUDE, CLAUDE)
        and sent(CLAUDE, other, 0) == (CLAUDE, None)
        and sent(other, CLAUDE, 2) == (CLAUDE, CLAUDE)
    )
    for bad in ((CLAUDE, other, 1), (other, CLAUDE, 1)):
        with pytest.raises(SP.Refused, match="isn't one whose cost the app can check"):
            sent(*bad)


def test_a_model_that_finished_nothing_leaves_the_runs_own_for_the_new_estimate(setup):
    s = settings(setup)
    W, _ = held_run(setup)
    (W / 'language_run.json').write_text(json.dumps({'model': 'openai/gpt-5', 'requests': []}))
    argv = runs.start_ai_retry_estimate(s, 'book/rv', str(W))['argv']
    assert argv[argv.index('--model') + 1] == CLAUDE != SP.current_language_model()


def test_a_new_estimate_after_an_interrupted_terminal_retry_keeps_its_model(setup, credit):
    """237c F8: the retry finished a request with the model named on it and was interrupted before its stop: the app's new
    estimate went back to the run's first model."""
    import test_ai_retry as T

    s = settings(setup)
    src = T.book(setup / 'samples', 320)
    T.named_once(setup, src)
    R = setup / 'run'
    st = json.load(open(R / 'review_stop.json'))
    st['env']['LANGUAGE_MODEL'] = T.OLD
    (R / 'review_stop.json').write_text(json.dumps(st))  # as the first stop left it
    est = new_estimate(setup, s, R)
    assert (
        est['model'] == T.NOW
        and (est['to_send'], est['reused']) == (1, 2)
        and runs.all_again(str(R), 'language', est) is None
    )
    assert ask_again(s, R)['LANGUAGE_MODEL'] == T.NOW


def test_a_dictionarys_new_estimate_is_what_the_retry_sends(setup, credit):
    """237c F5: without the run's dictionary settings, "Get a new estimate" asked about every word again, at too high an
    amount, and said that the words had changed. The run, the estimate job and the retry, against tests/fakeor."""
    import test_ai_retry as T

    s = settings(setup)
    src = T.book(setup / 'samples', 400)
    R = setup / 'runs' / 'book' / 'r1'
    r, _, _ = T.run(
        setup,
        src,
        fail=(1, 2),
        RUN_DIR=str(R),
        REVIEW='1',
        AUTO='1',
        PAGE_READS='off',
        DICT_LANG='haw',
        DICT_SCOPE='headwords',
    )
    assert r.returncode == 0 and AS.status(str(R))['held'], r.stdout[-3000:] + r.stderr[-2000:]
    at_stop = json.load(open(R / 'language_retry_estimate.json'))
    (R / 'language_retry_estimate.json').unlink()
    est = new_estimate(setup, s, R)
    assert est['to_send'] == 1 and est['reused'] >= 1 and runs.all_again(str(R), 'language', est) is None
    assert est['worst_case_usd'] == at_stop['worst_case_usd']  # what run_api.sh's own estimate said, with the settings
    r2, _, calls = T.run(setup, src, RUN_DIR=str(R), AI_RETRY='1', AUTO='1', PAGE_READS='off')
    assert r2.returncode == 0 and [c['kind'] for c in calls] == ['language'], r2.stdout[-3000:]


def test_a_new_estimate_carries_only_the_settings_its_step_reads(setup):
    s = settings(setup)
    D = {'DICT_SCOPE': 'entries', 'DICT_LANG': 'haw', 'DICT_BRACKETS_AI': 'on'}

    def env(part, **more):
        W, _ = held_run(setup, part=part, label=f'{part}{len(more)}')
        st = json.load(open(W / 'review_stop.json'))
        st['env'].update(more)
        (W / 'review_stop.json').write_text(json.dumps(st))
        return runs.start_ai_retry_estimate(s, f'book/{part}{len(more)}', str(W))['env']

    assert {k: v for k, v in env('language', **D).items() if k.startswith('DICT_')} == D
    assert not [
        k for k in {**env('language'), **env('pages', **D)} if k.startswith('DICT_')
    ]  # a normal run's estimate is unchanged


def test_estimate_jobs_get_the_per_pdf_limit_from_settings(setup):
    """review 31 M1: an estimate job and "Get a new estimate" for a retry carry the per-PDF limit from Settings, since the
    language step fills to the room left in it; L1: every job carries the app's limits under their own names (APP_*), for
    run_api.sh's estimates at a review stop, and no job may set those."""
    from webapp import config

    s = settings(setup)
    for usd in (80, 20):
        s['limits'] = {'per_book_usd': usd, 'language_usd': 30}
        e = config.child_env(s, {'ESTIMATE': '1'})
        assert e['BOOK_MAX_USD'] == f'{usd:.2f}' and e['LANGUAGE_MAX_USD'] == '30.00'
        W, _ = held_run(setup, label=f'rv{usd}')
        j = runs.start_ai_retry_estimate(s, f'book/rv{usd}', str(W))
        assert j['env_set']['BOOK_MAX_USD'] == f'{usd:.2f}' and j['env']['BOOK_MAX_USD'] == f'{usd:.2f}'
        a = config.child_env(s, {'AUTO': '1', 'BOOK_MAX_USD': '3.17'})  # a paid job: the bound, and the limits apart
        assert (
            a['BOOK_MAX_USD'] == '3.17'
            and a['APP_BOOK_MAX_USD'] == f'{usd:.2f}'
            and a['APP_LANGUAGE_MAX_USD'] == '30.00'
        )
    with pytest.raises(ValueError):
        config.child_env(s, {'APP_BOOK_MAX_USD': '999'})


# ------------------------------------------------------------------ #159: the warning before money is spent
def held_back_estimate(W, n=2400, total=31127):
    (W / 'language_estimate.json').write_text(
        json.dumps(
            {
                'schema': 'language-estimate/1',
                'forms': total,
                'local': 0,
                'sent': total - n,
                'held_back': n,
                'held_back_why': 'dollars',
                'held_back_limit': {'usd': 25, 'which': 'step'},
                'to_send': 3,
                'worst_case_usd': 24.9,
            }
        )
    )


def test_the_run_page_warns_beside_the_cost_when_forms_are_held_back(setup):
    W = setup / 'runs' / 'book' / 'est'
    W.mkdir(parents=True)
    assert runs.held_back_view(str(W)) == {}
    held_back_estimate(W)
    v = runs.held_back_view(str(W))
    assert v['held_back_words'] == (
        "2,400 of 31,127 word forms will not be sent to the AI: they don't fit within the limit for language "
        "suggestions ($25). They will not be tagged, and the PDF can't be Ready until someone accepts that."
    )
    assert v['held_back_raise'].startswith(
        'To send more of them, raise the limit for language suggestions on the Settings page'
    )
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert '(e.held_back_words ? \'</p><p class="pp-warn-t" id="pp-held-back">\' + esc(e.held_back_words)' in js


def test_the_batch_estimate_lists_the_pdfs_that_hold_forms_back(setup):
    from webapp import batches as BT

    src = ' '.join(open(os.path.join(HERE, 'webapp', 'batches.py'), encoding='utf-8').read().split())
    assert (
        "held_back.append( {'name': titles[R], 'count': hb_['held_back_count'], 'which': hb_['held_back_which']} )"
        in src
        and "'held_back': held_back, }" in src
    )
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert 'heldBackLine(T.held_back)' in js
    # review 31 L4: the line names the limit that held each PDF's forms back (the page's own function, run through a JS engine)
    from test_dates import js_runner

    run = js_runner()
    if run is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    i = js.index('  function heldBackLine(hb) {')
    fn = js[i : js.index('\n  }\n', i) + 4]
    code = (
        "const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');\n"
        + fn
        + '\nconst out = '
        + json.dumps(
            [
                [{'name': 'A', 'count': 2400, 'which': 'step'}],
                [{'name': 'B', 'count': 5, 'which': 'book'}],
                [{'name': 'A', 'count': 2400, 'which': 'step'}, {'name': 'B', 'count': 5, 'which': 'book'}],
            ]
        )
        + '.map(heldBackLine);\n(typeof print === "function" ? print : console.log)(JSON.stringify(out));'
    )
    out = subprocess.run(run + [code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    a, b, both = json.loads(out.stdout)
    assert (
        "1 PDF holds word forms back because they don't fit within the limit for language suggestions: A (2,400)." in a
    )
    assert "because they don't fit within the room left in the limit per PDF: B (5)." in b
    assert (
        "2 PDFs hold word forms back because they don't fit within the limit for language suggestions or the room left in the "
        'limit per PDF: A (2,400), B (5).'
    ) in both


def test_the_retry_card_warns_when_the_retry_holds_forms_back(setup):
    """review 31 M3: "Ask the AI again" shows the retry estimate's held-back sentence and its advice line, before money is
    spent; none when the retry holds nothing back."""
    s = settings(setup)
    W, _ = held_run(setup)
    assert 'held_back_words' not in runs.held_view(s, 'book/rv', str(W))['retry']
    e = json.load(open(W / 'language_retry_estimate.json'))
    e.update(
        forms=900,
        local=0,
        sent=600,
        held_back=300,
        held_back_why='dollars',
        held_back_limit={'usd': 50, 'which': 'book'},
    )
    (W / 'language_retry_estimate.json').write_text(json.dumps(e))
    r = runs.held_view(s, 'book/rv', str(W))['retry']
    assert r['held_back_words'] == (
        "300 of 900 word forms will not be sent to the AI: they don't fit within the room left in this PDF's "
        "limit ($50 per PDF). They will not be tagged, and the PDF can't be Ready until someone accepts that."
    )
    assert r['held_back_raise'] == runs.HELD_BACK_RAISE_BOOK
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert '(r.held_back_words ? \'<p class="pp-warn-t" id="pp-retry-held-back">\' + esc(r.held_back_words)' in js


def test_run_api_sh_says_held_back_forms_before_each_question():
    """review 31 L2, M3: held_line prints the sentence from an estimate (nothing when none is held back, or when the
    step was left out), and run_api.sh calls it after the first estimate, at the language question and in the retry."""
    import re

    sh = open(os.path.join(HERE, 'run_api.sh'), encoding='utf-8').read()
    fn = re.search(r'^held_line\(\) \{.*?^\}', sh, re.S | re.M).group(0)
    assert sh.count('held_line "$R/language_estimate.json"') == 3
    first, ask = sh.index('held_line "$R/language_estimate.json"'), sh.index('Send to OpenRouter now? [y/N]')
    assert first < ask
    retry = sh.index('part_ok=y; held_line "$R/language_estimate.json"')
    assert retry < sh.index('Ask the AI again for the unfinished language suggestions now? [y/N]')

    def said(est, tmp):
        f = os.path.join(tmp, 'e.json')
        json.dump(est, open(f, 'w'))
        return subprocess.run(
            ['bash', '-c', fn + '\nheld_line "$1"', '_', f], cwd=HERE, capture_output=True, text=True
        ).stdout.strip()

    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        hb = {
            'forms': 10,
            'local': 0,
            'held_back': 1,
            'held_back_why': 'dollars',
            'held_back_limit': {'usd': 25, 'which': 'step'},
            'all_usd_about': 27.5,
        }
        assert said(hb, tmp) == (
            "language tags: 1 of 10 word forms will not be sent to the AI: they don't fit within the limit for language "
            "suggestions ($25). It will not be tagged, and the PDF can't be Ready until someone accepts that. To send them all "
            '(about $27.50 in all at most), raise the limit for this run: LANGUAGE_MAX_USD=…'
        )
        assert said({**hb, 'held_back': 0}, tmp) == '' and said({**hb, 'refused': {'why': 'book'}}, tmp) == ''


@pytest.mark.parametrize('env', [[], False, None, '', {'MODEL': 5}], ids=str)
def test_damaged_settings_refuse_ask_again_and_its_estimate(setup, credit, env):
    """They were read as no settings: the AI was asked with others, and the record could be written again as if it were whole."""
    s = settings(setup)
    W, _ = held_run(setup, part='pages')
    p, card = W / 'review_stop.json', SP.retry_fingerprint(str(W), 'pages')
    (W / 'run.json').write_text(json.dumps({'model': 'anthropic/claude-sonnet-5.6'}))
    p.write_text(json.dumps({**json.loads(p.read_text()), 'env': env}))
    before = p.read_bytes()
    with pytest.raises(SP.Refused) as refused:
        SP.authorize(s, 'retry', 'book/rv', str(W), card)
    with pytest.raises(ValueError) as no_estimate:
        runs.start_ai_retry_estimate(s, 'book/rv', str(W))
    assert str(refused.value) == str(no_estimate.value) == applysource.RETRY_DAMAGED
    assert p.read_bytes() == before and not jobs.all_jobs(s['jobs'])


@pytest.mark.parametrize('damaged', ['[1]', '"x"', '5', '{"src": 5}', '{"src": ["a.pdf"]}'])
def test_a_damaged_record_of_the_stop_breaks_no_page(setup, damaged):
    s = settings(setup)
    W, _ = held_run(setup)
    (W / '_intake' / 'intake.json').write_text('{}')
    (W / 'review_stop.json').write_text(damaged)
    assert runs.waiting_title('book/rv', str(W)) and HM.row_of(s, 'book/rv', str(W))
    from webapp import newrun

    assert newrun.folder_shas(str(W.parent), s)


def test_a_retry_counts_charges_that_are_not_known(setup, credit):
    """What the work order's request may have cost counts toward the limit per PDF, that of any PDF toward the batch's."""
    B = setup / 'runs' / 'batches' / 'bb'
    W, _ = held_run(setup, base=B, label='one')
    run = 'batches/bb/one'
    s = settings(setup, limits={'per_book_usd': 2.0, 'per_batch_usd': 3.0})
    ask = lambda: SP.authorize(s, 'retry', run, str(W), SP.retry_fingerprint(str(W), 'language'))
    assert ask()['env_set']['LANGUAGE_MAX_USD'] == '0.83'
    (W / 'run.json').write_text(json.dumps({'charge_not_known': {'worst_usd': 1.5}}))
    with pytest.raises(SP.Refused, match=r'up to \$1\.50 for earlier AI requests whose charge is not known, more than'):
        ask()
    (W / 'run.json').write_text('{}')
    (B / 'two').mkdir()
    (B / 'two' / 'attempts.json').write_text(json.dumps([{'cost_usd': None, 'worst_usd': 2.5}]))
    with pytest.raises(SP.Refused, match=r"more than the \$0\.50 left within this batch's limit"):
        ask()
