"""test_ai_retry.py: #151 (App: hold the review when AI requests did not finish) through run_api.sh, against a fake
OpenRouter put into every subprocess by tests/fakeor/sitecustomize.py (no network, no key, no cost).

    python -m pytest tests/test_ai_retry.py -q

1. A paid run (REVIEW=1, AUTO=1) whose first language request fails twice stops held, with one request to send again;
   AI_RETRY=1 sends only that request, and the run is no longer held; timing.json keeps the first call's steps.
2. review 26 M1: a replay of the folder's own reply keeps the outcomes: a step left out for its cost stays held, and a
   language step with a failed request, replayed with --reuse, stays held.
A synthetic tagged book of 170 made-up candidate words (two language requests: up to 150 forms each); veraPDF off.
"""

import os, sys, json, shutil, subprocess, urllib.parse, urllib.request
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import aistatus, applysource, costs, requestbudget  # noqa: E402


def words(n):
    """n distinct made-up words with a macron (class marks): candidate forms, no book text."""
    out, a = [], 'bdkmnprst'
    for i in range(n):
        out.append(a[i % 9] + 'ō' + a[(i // 9) % 9] + 'a' + a[(i // 81) % 9] + 'i')
    return out


def book(tmp_path, n=170):
    ws = words(n)
    lines = [' and '.join(ws[i : i + 5]) for i in range(0, n, 5)]  # each word its own form, never a passage
    return langpdf.build(str(tmp_path / 'book.pdf'), [{'font': 'F3', 'text': t} for t in lines], step=20)


NO_CHARGE = {'fail_code': 402}  # a failed request that costs nothing for sure: a server error may have been charged


def fake_env(tmp_path, **fake):
    cfg = tmp_path / 'fake.json'
    log = tmp_path / 'calls.jsonl'
    cfg.write_text(json.dumps({'log': str(log), **fake}))
    if log.exists():
        log.unlink()
    return dict(
        os.environ,
        VERAPDF='off',
        RUN_DIR=str(tmp_path / 'run'),
        INTAKE='off',
        OPENROUTER_API_KEY='test-not-a-key',
        FAKE_OR=str(cfg),
        PYTHONPATH=os.path.join(HERE, 'tests', 'fakeor'),
        AI_PARALLEL='1',
        LANGUAGE_PARALLEL='1',
        COST_HISTORY=str(tmp_path / 'ledger.jsonl'),
        HTTPS_PROXY='http://127.0.0.1:9',
        HTTP_PROXY='http://127.0.0.1:9',
        https_proxy='http://127.0.0.1:9',
        http_proxy='http://127.0.0.1:9',
        RUNS_DIR=str(tmp_path / 'runs'),
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )


def run(tmp_path, src, fail=(), fake=None, **extra):
    env = fake_env(tmp_path, **{'fail_language': list(fail), **(fake or {})})
    log = tmp_path / 'calls.jsonl'
    env.update(extra)
    for k in ('FROM', 'REPLY', 'LANG_REPLY', 'LANG_TAGS', 'ESTIMATE', 'OUT'):
        if k not in extra:
            env.pop(k, None)
    for k in [k for k, v in env.items() if v is None]:
        env.pop(k)  # None: left unset (a terminal call with no settings)
    r = subprocess.run(
        ['bash', 'run_api.sh', src, 'book', 'r1'], cwd=HERE, env=env, capture_output=True, text=True, timeout=900
    )
    calls = [json.loads(l) for l in open(log, encoding='utf-8')] if log.exists() else []
    return r, tmp_path / 'run', calls


def test_a_failed_request_holds_and_the_retry_sends_only_it(tmp_path):
    src = book(tmp_path)
    r, R, calls = run(tmp_path, src, fail=(1, 2), REVIEW='1', AUTO='1', PAGE_READS='off')
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    lang = [c for c in calls if c['kind'] == 'language']
    assert len(lang) == 3  # request 1 twice (500, its one retry), request 2 once
    s = aistatus.status(str(R))
    assert s['held'] and s['steps']['language']['count'] == 1 and aistatus.outcome(str(R), 'language')['why'] == 'done'
    assert 'the review will hold: some AI suggestions are missing' in r.stdout
    assert (
        os.path.exists(R / 'language_retry_estimate.json')
        and json.load(open(R / 'language_retry_estimate.json'))['to_send'] == 1
    )
    first = json.load(open(R / 'timing.json'))
    r2, R, calls2 = run(tmp_path, src, AI_RETRY='1', AUTO='1', PAGE_READS='off')
    assert r2.returncode == 0, r2.stdout[-3000:] + r2.stderr[-2000:]
    lang2 = [c for c in calls2 if c['kind'] == 'language']
    assert len(lang2) == 1 and not [
        c for c in calls2 if c['kind'] == 'workorder'
    ]  # only the failed request; no new work order
    assert sorted(lang2[0]['ids']) == sorted(lang[0]['ids'])
    assert not aistatus.status(str(R))['held']
    assert json.load(open(R / 'workorder.ai.json')) == json.load(open(R / 'workorder.json'))
    t = json.load(open(R / 'timing.json'))
    assert all(t[k] == v for k, v in first.items()) and 'retry: language tags via OpenRouter' in t
    assert json.load(open(R / 'review_stop.json'))['src'] == src


def test_a_server_error_counts_at_its_worst_case(tmp_path):
    """Two of HTTP 500 for one request: each may have been charged, so both count toward the limits. The money spent names neither."""
    r, R, _ = run(tmp_path, book(tmp_path), fail=(1, 2), REVIEW='1', AUTO='1', PAGE_READS='off')
    failed, whole = lang_rec(R)['requests']
    each = failed['calls'][0]['worst_usd']
    assert r.returncode == 0 and failed['error']['code'] == '500' and each > 0
    assert failed['worst_usd'] == pytest.approx(2 * each) and not failed['cost_usd']
    assert lang_rec(R)['cost_usd'] == whole['cost_usd'] == 0.004
    assert costs.language_paid(str(R)) == pytest.approx(0.004 + 2 * each)
    assert requestbudget.not_known(str(R)) == pytest.approx(2 * each)


DAMAGED = ([], False, None, '', {'MODEL': 5})


@pytest.mark.parametrize('env', DAMAGED, ids=str)
def test_damaged_settings_are_never_written_again(tmp_path, env):
    """Another model finished the pages, so keep_models() has one to add: it wrote {"env": {"MODEL": …}} over the damaged settings."""
    (tmp_path / 'run.json').write_text(json.dumps({'model': OLD}))
    (tmp_path / 'page_reads_run.json').write_text(
        json.dumps({'pages': [{'page': 1, 'model': NOW, 'finish': 'stop', 'text': 'x'}]})
    )
    p = tmp_path / 'review_stop.json'
    p.write_text(json.dumps({'src': '/x/book.pdf', 'name': 'book', 'env': {}}))
    aistatus.keep_models(str(tmp_path))
    assert json.loads(p.read_text())['env'] == {'MODEL': NOW}  # a record that is whole
    p.write_text(json.dumps({'src': '/x/book.pdf', 'name': 'book', 'env': env}))
    before = p.read_bytes()
    with pytest.raises(ValueError, match="so the AI can't be asked again"):
        aistatus.keep_models(str(tmp_path))
    assert p.read_bytes() == before


def test_a_retry_with_damaged_settings_sends_nothing(tmp_path):
    """run_api.sh read them as no settings and asked the AI with today's own."""
    src = book(tmp_path)
    r, R, _ = run(tmp_path, src, fail=(1, 2), REVIEW='1', AUTO='1', PAGE_READS='off')
    assert r.returncode == 0, r.stdout[-3000:]
    p = R / 'review_stop.json'
    p.write_text(json.dumps({**json.loads(p.read_text()), 'env': []}))
    before = p.read_bytes()
    r, _, calls = run(tmp_path, src, AI_RETRY='1', AUTO='1', PAGE_READS='off')
    assert r.returncode == 1 and calls == [] and p.read_bytes() == before
    assert applysource.RETRY_DAMAGED in r.stdout and 'Traceback' not in r.stdout + r.stderr


def test_an_answer_that_breaks_off_is_asked_for_once_more_and_the_other_requests_go_on(tmp_path):
    """#227: an answer that ended halfway (http.client.IncompleteRead) ended the whole language step. The first request's answer breaks
    off twice, the second's never: the first one's word forms are left to a person, and what may have been charged counts at its worst case."""
    r, R, calls = run(tmp_path, book(tmp_path), fake={'break_language': [1, 2]}, REVIEW='1', AUTO='1', PAGE_READS='off')
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert (
        len([c for c in calls if c['kind'] == 'language']) == 3
        and aistatus.outcome(str(R), 'language')['why'] == 'done'
    )
    broke, whole = lang_rec(R)['requests']
    assert broke['worst_usd'] > 0 and not broke.get('cost_usd') and whole['cost_usd'] == 0.004
    assert (
        'the reply broke off or could not be read; any charge' in json.dumps(broke)
        and 'IncompleteRead' in json.dumps(broke)
        and aistatus.status(str(R))['steps']['language']['count'] == 1
    )


OLD, NOW = (
    'anthropic/claude-sonnet-5.5',
    'anthropic/claude-sonnet-5.6',
)  # the two models the stand-in for OpenRouter lists


def begun_with(tmp_path, src, first, fail=(1, 2), **change):
    """A run with one language request finished and one not, begun when `first` was the default: nothing in the folder names a model of a
    person's choice. fail=(1, 2, 3, 4): neither finished."""
    r, R, _ = run(
        tmp_path, src, fail=fail, fake=NO_CHARGE, REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=first
    )
    assert r.returncode == 0 and json.load(open(R / 'language_run.json'))['model'] == first, r.stdout[-3000:]
    stop = json.load(open(R / 'review_stop.json'))
    stop['env'].pop('LANGUAGE_MODEL', None)
    (R / 'review_stop.json').write_text(json.dumps(stop))
    if change:
        rec = {**json.load(open(R / 'language_run.json')), **change}
        if 'model' in change:
            rec['requests'] = [{**x, 'model': change['model']} for x in rec['requests']]  # each request names its own
        (R / 'language_run.json').write_text(json.dumps(rec))


def retried(tmp_path, src, **extra):
    r, R, calls = run(
        tmp_path,
        src,
        **{'AI_RETRY': '1', 'AUTO': '1', 'PAGE_READS': 'off', 'LANGUAGE_MODEL': None, 'MODEL': None, **extra},
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    return [c['model'] for c in calls if c['kind'] == 'language'], json.load(open(R / 'language_run.json'))


def test_a_retry_goes_on_with_the_model_of_the_runs_own_requests(tmp_path):
    """237c F1: the default changed since the run began: what is left still goes to the model that answered the rest."""
    src = book(tmp_path)
    begun_with(tmp_path, src, OLD)
    sent, rec = retried(tmp_path, src)
    assert sent == [OLD] and rec['model'] == OLD and not rec.get('earlier_cost_usd')


def test_a_named_model_wins_and_a_changed_prompt_takes_todays_default(tmp_path):
    src = book(tmp_path)
    begun_with(tmp_path, src, OLD)
    assert retried(tmp_path, src, LANGUAGE_MODEL=NOW)[0] == [NOW]  # only what is missing (#227)
    shutil.rmtree(tmp_path / 'run')
    begun_with(tmp_path, src, OLD, prompt_sha256='older')
    assert retried(tmp_path, src)[0] == [NOW, NOW]  # nothing to reuse
    shutil.rmtree(tmp_path / 'run')
    begun_with(tmp_path, src, OLD, model='anthropic/retired')
    sent, rec = retried(tmp_path, src)
    assert sent == [NOW] and (rec['model'], rec['earlier_models']) == (
        NOW,
        ['anthropic/retired'],
    )  # no longer on OpenRouter: its answers stay


def test_a_run_with_no_finished_request_takes_todays_default(tmp_path):
    src = book(tmp_path)
    begun_with(tmp_path, src, OLD, fail=(1, 2, 3, 4))
    assert not [
        r
        for r, rs in aistatus.pairs(json.load(open(tmp_path / 'run' / 'language_run.json')))
        if aistatus.finished(r, rs)
    ]
    assert retried(tmp_path, src)[0] == [NOW, NOW]


def stop_env(tmp_path):
    return json.load(open(tmp_path / 'run' / 'review_stop.json'))['env']


def named_once(tmp_path, src, fail=(2, 3)):
    """A run of three requests (book of 320 words) begun with OLD, which finished the last; asked again with NOW named: by default one of the
    other two finishes and one doesn't."""
    r, _, _ = run(tmp_path, src, fail=(1, 2, 3, 4), REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=OLD)
    assert r.returncode == 0 and stop_env(tmp_path)['LANGUAGE_MODEL'] == OLD, r.stdout[-3000:]
    r, R, calls = run(
        tmp_path, src, fail=fail, AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW, MODEL=None
    )
    assert r.returncode == 0 and {c['model'] for c in calls} == {NOW} and aistatus.status(str(R))['held'], r.stdout[
        -3000:
    ]
    return json.load(open(R / 'language_run.json'))


def test_the_next_retry_keeps_the_model_named_on_this_one(tmp_path):
    """237c F6: it took the run's first model again."""
    src = book(tmp_path, 320)
    before = named_once(tmp_path, src)
    assert stop_env(tmp_path)['LANGUAGE_MODEL'] == NOW and before['cost_usd'] == 0.008
    sent, rec = retried(tmp_path, src)
    assert sent == [NOW] and rec['cost_usd'] == 0.012 and not aistatus.status(str(tmp_path / 'run'))['held']


def test_a_retry_interrupted_before_its_stop_keeps_its_model_too(tmp_path):
    src = book(tmp_path, 320)
    named_once(tmp_path, src)
    p = tmp_path / 'run' / 'review_stop.json'
    stop = json.load(open(p))
    stop['env']['LANGUAGE_MODEL'] = OLD
    p.write_text(json.dumps(stop))  # as the first call left it
    assert retried(tmp_path, src)[0] == [NOW]


def test_a_named_model_that_finished_nothing_is_not_kept(tmp_path):
    src = book(tmp_path, 320)
    named_once(tmp_path, src, fail=(1, 2, 3, 4))
    assert stop_env(tmp_path)['LANGUAGE_MODEL'] == OLD


def test_ai_retry_refuses_when_nothing_is_unfinished(tmp_path):
    src = book(tmp_path, n=16)
    r, R, _ = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off')
    assert r.returncode == 0 and not aistatus.status(str(R))['held']
    r2, R, calls = run(tmp_path, src, AI_RETRY='1', AUTO='1')
    assert r2.returncode == 1 and 'nothing that the AI can be asked again is unfinished' in r2.stdout and calls == []


def own_replay(tmp_path, src, setup):
    """A paid run that stopped after its AI steps (a later step failed: no review stop), changed by setup(R), then the
    same command again with REVIEW=1: line 156 reuses the folder's own reply (review 26 M1)."""
    r, R, _ = run(tmp_path, src, AUTO='1', PAGE_READS='off', REVIEW='1')
    assert r.returncode == 0, r.stdout[-3000:]
    for f in ('workorder.ai.json', 'review_items.json', 'review_stop.json'):
        (R / f).unlink()  # as if it had failed after the AI steps
    setup(R)
    return run(tmp_path, src, PAGE_READS='off', REVIEW='1')


def test_an_own_replay_keeps_a_left_out_step_held(tmp_path):
    src = book(tmp_path, n=16)

    def setup(R):
        (R / 'language_run.json').unlink()
        aistatus.record(str(R), 'language', 'book', aistatus.WORDS['book']['language'])

    r, R, calls = own_replay(tmp_path, src, setup)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert 'reusing it, no new AI request' in r.stdout and calls == []
    s = aistatus.status(str(R))
    assert s['held'] and s['steps']['language']['state'] == 'left_out'


def test_an_own_replay_with_reuse_keeps_a_failed_request_held(tmp_path):
    src = book(tmp_path)

    def setup(R):
        run_ = json.load(open(R / 'language_run.json'))
        run_['requests'][0] = {k: v for k, v in run_['requests'][0].items() if k not in ('text', 'finish')} | {
            'error': {'code': 500, 'message': 'x'}
        }
        json.dump(run_, open(R / 'language_run.json', 'w'))

    r, R, calls = own_replay(tmp_path, src, setup)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert "language tags: this run's own decisions (no cost)" in r.stdout and calls == []
    assert aistatus.outcome(str(R), 'language')['why'] == 'done'  # `saved` never replaces `done` (26 M1)
    s = aistatus.status(str(R))
    assert s['held'] and s['steps']['language']['count'] == 1
    r2, R, calls2 = run(tmp_path, src, AI_RETRY='1', AUTO='1', PAGE_READS='off')
    assert r2.returncode == 0, r2.stdout[-3000:] + r2.stderr[-2000:]
    assert len([c for c in calls2 if c['kind'] == 'language']) == 1 and not aistatus.status(str(R))['held']


def test_the_terminal_review_page_is_held_and_an_override_opens_it(tmp_path):
    src = book(tmp_path, n=16)
    r, R, _ = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off')
    aistatus.record(str(R), 'language', 'cap', aistatus.WORDS['cap']['language'])
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert rw.returncode == 1 and 'this run is held' in rw.stderr and 'Language Suggestions Not Made' in rw.stderr
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim', '--override', 'Kim'],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert rw.returncode == 0, rw.stdout + rw.stderr
    assert json.load(open(R / 'review.json'))['ai_override']['by'] == 'Kim'


REFUSED = {
    'schema': 'language-estimate/1',
    'to_send': 1,
    'refused': {'why': 'book', 'words': "The language step would pass this PDF's limit."},
}


def test_a_run_whose_estimate_left_the_language_step_out_stops_held(tmp_path):
    """review 24 M2/M3: the Spend runs with the step off (LANG_TAGS=off); line 248 records the estimate's refusal before
    it removes the file, and says so; the run stops held with the left-out card, never `not_run`."""
    src = book(tmp_path, n=16)
    R = tmp_path / 'run'
    R.mkdir()
    (R / 'language_estimate.json').write_text(json.dumps(REFUSED))
    r, R, calls = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off', LANG_TAGS='off')
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert 'language tags: left out for their cost by an earlier estimate in this folder' in r.stdout
    assert not [c for c in calls if c['kind'] == 'language'] and not os.path.exists(R / 'language_estimate.json')
    s = aistatus.status(str(R))
    assert (
        s['held']
        and s['steps']['language']['state'] == 'left_out'
        and aistatus.outcome(str(R), 'language')['why'] == 'book'
    )


def test_a_one_book_batch_whose_language_step_was_left_out_stops_held(tmp_path):
    """review 24 M2: every book's step left out, so the batch runs with LANG_TAGS=off; its estimate step keeps the refused
    estimate (an estimate records nothing), and the book's run records it: held."""
    src = book(tmp_path, n=16)
    B = tmp_path / 'runs' / 'batches' / 'b1'
    (B / 'book').mkdir(parents=True)
    (B / 'book' / 'language_estimate.json').write_text(json.dumps(REFUSED))
    cfg = tmp_path / 'fake.json'
    cfg.write_text(json.dumps({'log': str(tmp_path / 'calls.jsonl')}))
    env = dict(
        os.environ,
        VERAPDF='off',
        INTAKE='off',
        OPENROUTER_API_KEY='test-not-a-key',
        FAKE_OR=str(cfg),
        AUTO='1',
        REVIEW='1',
        PAGE_READS='off',
        PYTHONPATH=os.path.join(HERE, 'tests', 'fakeor'),
        COST_HISTORY=str(tmp_path / 'ledger.jsonl'),
        RUNS_DIR=str(tmp_path / 'runs'),
        JOBS='1',
        HTTPS_PROXY='http://127.0.0.1:9',
        https_proxy='http://127.0.0.1:9',
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )
    for k in ('FROM', 'REPLY', 'LANG_REPLY', 'LANG_TAGS', 'ESTIMATE', 'RUN_DIR', 'RETRY'):
        env.pop(k, None)
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'b1', src], cwd=HERE, env=env, capture_output=True, text=True, timeout=900
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    s = aistatus.status(str(B / 'book'))
    assert s['held'] and s['steps']['language']['state'] == 'left_out', open(B / 'book.log').read()[-3000:]


def page_held(tmp_path, n=20):
    """A run whose language step finished and whose one page reading failed (the page listed by hand: a synthetic tagged
    book has no scanned page)."""
    from PIL import Image

    src = book(tmp_path, n=n)
    r, R, _ = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off')
    assert r.returncode == 0 and not aistatus.status(str(R))['held']
    A = R / '_audit'
    (A / 'page_reads').mkdir(exist_ok=True)
    Image.new('RGB', (200, 260), 'white').save(A / 'page_reads' / 'p1.png')
    (A / 'page_reads.json').write_text(json.dumps({'pages': [{'page': 1, 'image': 'page_reads/p1.png'}]}))
    (R / 'page_reads_run.json').write_text(
        json.dumps(
            {'schema': 'page-reads/1', 'pages': [{'page': 1, 'error': {'code': 500, 'message': 'x'}}], 'cost_usd': 0}
        )
    )
    aistatus.record(str(R), 'pages', 'done')
    s = aistatus.status(str(R))
    assert s['held'] and aistatus.retry_parts(s) == 'pages' and 'language' not in s['steps']
    return src, R


def test_the_page_part_goes_first_and_alone(tmp_path):
    """review 25 §2.4: the first AI_RETRY reads only the unfinished page and sends no language request. On this tagged
    page the reading replaces no word the language step read (readings replace words on scanned pages), so its re-estimate
    reuses every answer: the language step stays `done` and the hold clears."""
    src, R = page_held(tmp_path)
    r1, R, calls1 = run(tmp_path, src, AI_RETRY='1', AUTO='1')
    assert r1.returncode == 0, r1.stdout[-3000:] + r1.stderr[-2000:]
    assert [c['kind'] for c in calls1] == ['page']
    assert json.load(open(R / 'workorder.ai.json'))['page_readings'] == [
        {'page': 1, 'text': 'Ua hele mai ka wahine i ka hale'}
    ]
    assert json.load(open(R / 'language_retry_estimate.json'))['to_send'] == 0
    assert aistatus.outcome(str(R), 'language')['why'] == 'done' and not aistatus.status(str(R))['held']


def test_the_next_page_retry_keeps_the_model_named_on_this_one(tmp_path):
    """237c F6, the page readings: the next retry took the work order's model again instead of the one named on this one. A
    CJK page has its own model, so its reading names none for the others."""
    src, R = page_held(tmp_path)
    f = R / '_audit' / 'page_reads.json'
    f.write_text(json.dumps({'pages': [{'page': n, 'image': 'page_reads/p1.png'} for n in (1, 2)]}))
    assert json.load(open(R / 'run.json'))['model'] == NOW and 'MODEL' not in stop_env(tmp_path)
    r, R, calls = run(tmp_path, src, fake={'fail_page': [2, 3]}, AI_RETRY='1', AUTO='1', MODEL=OLD)
    assert r.returncode == 0 and [(c['kind'], c['model']) for c in calls] == [('page', OLD)] * 3, r.stdout[-3000:]
    assert aistatus.status(str(R))['held'] and stop_env(tmp_path)['MODEL'] == OLD
    r, R, calls = run(tmp_path, src, AI_RETRY='1', AUTO='1', MODEL=None)
    assert (
        r.returncode == 0
        and [(c['kind'], c['model']) for c in calls] == [('page', OLD)]
        and not aistatus.status(str(R))['held']
    ), r.stdout[-3000:]
    p = R / 'review_stop.json'
    stop = json.load(open(p))
    stop['env'].pop('MODEL')
    p.write_text(json.dumps(stop))
    pr = json.load(open(R / 'page_reads_run.json'))
    [x.update(kind='cjk') for x in pr['pages']]
    (R / 'page_reads_run.json').write_text(json.dumps(pr))
    aistatus.keep_models(str(R))
    assert 'MODEL' not in stop_env(tmp_path)


def test_a_page_reading_is_kept_whichever_model_made_it(tmp_path):
    """#227: a retry with another model read a finished page again, and when that failed the good reading was gone. Three pages, one read by
    OLD; then NOW fails on both others, reads one, is interrupted before its stop, and reads the last. Each reading is paid for once."""
    src, R = page_held(tmp_path)
    page = lambda: json.load(open(R / 'page_reads_run.json'))
    wo = lambda: json.load(open(R / 'workorder.json'))
    (R / '_audit' / 'page_reads.json').write_text(
        json.dumps({'pages': [{'page': n, 'image': 'page_reads/p1.png'} for n in (1, 2, 3)]})
    )

    def again(model, *fail, **fake):
        r, _, calls = run(
            tmp_path, src, fake={'fail_page': list(fail), **NO_CHARGE, **fake}, AI_RETRY='1', AUTO='1', MODEL=model
        )
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
        return r.stdout, [c['model'] for c in calls if c['kind'] == 'page']

    again(OLD, 2, 3, 4, 5)
    assert (
        [x.get('finish') for x in page()['pages']][0] == 'stop'
        and page()['cost_usd'] == 0.004
        and 'earlier_models' not in page()
    )
    out, sent = again(NOW, 1, 2, 3, 4)
    rec = page()
    assert (
        sent == [NOW] * 4
        and (rec['pages'][0]['model'], bool(rec['pages'][0]['text'])) == (OLD, True)
        and rec['cost_usd'] == 0.004
    )
    assert (
        [x['page'] for x in wo()['page_readings']] == [1]
        and (rec['model'], rec['earlier_models']) == (NOW, [OLD])
        and stop_env(tmp_path)['MODEL'] == OLD
    )
    assert f'3 Hawaiian pages · {NOW} (earlier pages: {OLD}) (1 already read)' in out
    _, sent = again(NOW, 2, 3, prices={OLD: 50})
    assert sent == [NOW] * 3 and stop_env(tmp_path)['MODEL'] == NOW and page()['cost_usd'] == 0.008
    est = json.load(open(R / 'page_reads_retry_estimate.json'))  # only the page left, at NOW's price
    assert (est['to_read'], est['reused'], est['model']) == (1, 2, NOW) and 0.08 < est['worst_case_usd'] < 0.2
    p = R / 'review_stop.json'
    stop = json.load(open(p))
    stop['env']['MODEL'] = OLD
    p.write_text(json.dumps(stop))  # interrupted before its stop
    _, sent = again(None)
    rec = page()
    assert (
        sent == [NOW]
        and [x['model'] for x in rec['pages']] == [OLD, NOW, NOW]
        and rec['cost_usd'] == 0.012 == costs.pages_paid(str(R))
    )
    assert not aistatus.status(str(R))['held'] and [x['page'] for x in wo()['page_readings']] == [1, 2, 3]
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert rw.returncode == 0, rw.stderr
    r, _, calls = run(tmp_path, src, PAGE_READS='off')
    assert r.returncode == 0 and calls == [], r.stdout[-3000:]
    kept = json.load(open(R / 'record.json'))['page_reads']
    assert (kept['model'], kept['earlier_models'], kept['cost_usd']) == (NOW, [OLD], 0.012) and (
        R / 'review.md'
    ).exists()


def test_a_page_reading_is_kept_when_only_the_instructions_changed(tmp_path):
    """#227: a finished page was read again after the page prompt had changed, and lost when that failed. It stays and is not sent; the
    record names the earlier prompt beside today's. Another page image still means reading the page again."""
    from PIL import Image

    src, R = page_held(tmp_path)
    page = lambda: json.load(open(R / 'page_reads_run.json'))
    wo = lambda: json.load(open(R / 'workorder.json')).get('page_readings') or []
    (R / '_audit' / 'page_reads.json').write_text(
        json.dumps({'pages': [{'page': n, 'image': f'page_reads/p{n}.png'} for n in (1, 2)]})
    )
    Image.new('RGB', (200, 260), 'grey').save(R / '_audit' / 'page_reads' / 'p2.png')

    def again(*fail):
        r, _, calls = run(tmp_path, src, fake={'fail_page': list(fail)}, AI_RETRY='1', AUTO='1')
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
        return len([c for c in calls if c['kind'] == 'page'])

    again(2, 3)
    rec = page()
    today = rec['prompt_sha256']
    assert [x.get('finish') == 'stop' for x in rec['pages']] == [True, False] and 'earlier_prompts' not in rec
    rec['pages'][0].update(prompt_sha256='older', text='The reading made first')
    (R / 'page_reads_run.json').write_text(json.dumps(rec))
    assert again(1, 2) == 2
    rec = page()  # page 2 alone, asked twice
    assert (rec['pages'][0]['text'], rec['pages'][0]['prompt_sha256'], rec['cost_usd']) == (
        'The reading made first',
        'older',
        0.004,
    )
    assert (rec['prompt_sha256'], rec['earlier_prompts']) == (today, ['older']) and wo() == [
        {'page': 1, 'text': 'The reading made first'}
    ]
    est = json.load(open(R / 'page_reads_retry_estimate.json'))
    assert (est['to_read'], est['reused']) == (1, 1) and aistatus.status(str(R))['held']
    before = (R / 'page_reads_run.json').read_text()
    assert again() == 1
    rec = page()
    assert (
        [x['prompt_sha256'] for x in rec['pages']] == ['older', today]
        and rec['earlier_prompts'] == ['older']
        and rec['cost_usd'] == 0.008
    )
    assert [x['page'] for x in wo()] == [1, 2] and not aistatus.status(str(R))['held']
    (R / 'page_reads_run.json').write_text(before)
    aistatus.record(str(R), 'pages', 'done')  # page 1's image changed: both pages are read
    Image.new('RGB', (200, 260), 'black').save(R / '_audit' / 'page_reads' / 'p1.png')
    assert again() == 2
    rec = page()
    assert (
        [x['prompt_sha256'] for x in rec['pages']] == [today] * 2
        and 'earlier_prompts' not in rec
        and wo()[0]['text'] != 'The reading made first'
    )


def test_a_language_answer_is_kept_whichever_model_made_it(tmp_path):
    """#227: a retry with another model sent the finished requests again, and when one of those failed its decisions were gone (150 word
    forms became 20). Three requests, one answered by OLD; then NOW fails on both others, answers one, is interrupted before its stop,
    and answers the last. Then the review, the record and a rerun from it (FROM=)."""
    src = book(tmp_path, 320)
    R = tmp_path / 'run'
    rec = lambda: json.load(open(R / 'language_run.json'))

    def again(model, *fail, **fake):
        r, _, calls = run(
            tmp_path,
            src,
            fail=fail,
            fake={**NO_CHARGE, **fake},
            AI_RETRY='1',
            AUTO='1',
            PAGE_READS='off',
            LANGUAGE_MODEL=model,
            MODEL=None,
        )
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
        return r.stdout, [c['model'] for c in calls]

    begun_with(tmp_path, src, OLD, fail=(2, 3, 4, 5))
    first = rec()['decisions']
    assert (len(first), rec()['cost_usd'], rec()['not_decided']) == (150, 0.004, 170) and 'earlier_models' not in rec()
    out, sent = again(NOW, 1, 2, 3, 4)
    x = rec()
    assert sent == [NOW] * 4 and x['decisions'] == first and x['cost_usd'] == 0.004 == costs.language_paid(str(R))
    assert (x['model'], x['earlier_models'], x['requests'][0]['model']) == (NOW, [OLD], OLD)
    assert f'320 in 3 requests (1 answered before) · {NOW} (earlier requests: {OLD})' in out
    _, sent = again(NOW, 2, 3, prices={OLD: 50})
    x = rec()
    assert sent == [NOW] * 3 and x['cost_usd'] == 0.008 and first.items() <= x['decisions'].items()
    est = json.load(open(R / 'language_retry_estimate.json'))  # only the request left, at NOW's price
    assert (est['to_send'], est['reused'], est['model']) == (1, 2, NOW) and 0.03 < est['worst_case_usd'] < 0.1
    p = R / 'review_stop.json'
    stop = json.load(open(p))
    stop['env']['LANGUAGE_MODEL'] = OLD
    p.write_text(json.dumps(stop))  # interrupted before its stop
    _, sent = again(None)
    x = rec()
    assert (
        sent == [NOW]
        and sorted(q['model'] for q in x['requests']) == [OLD, NOW, NOW]
        and (x['model'], x['earlier_models']) == (NOW, [OLD])
    )
    assert (
        (len(x['decisions']), x['not_decided'], x['cost_usd']) == (320, 0, 0.012)
        and costs.language_paid(str(R)) == 0.012
        and not aistatus.status(str(R))['held']
    )
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert rw.returncode == 0, rw.stderr
    r, _, calls = run(tmp_path, src, PAGE_READS='off')
    assert r.returncode == 0 and calls == [], r.stdout[-3000:]
    done = json.load(open(R / 'record.json'))
    kept = done['language_run']
    assert (kept['model'], kept['earlier_models'], sorted(q['model'] for q in kept['requests'])) == (
        NOW,
        [OLD],
        [OLD, NOW, NOW],
    )
    assert (
        done['cost_total_usd'] == 0.016 and (R / 'review.md').exists()
    )  # the work order's request and three language requests, once each
    from lib import replay

    replay.export(done, tmp_path / 'saved.txt')
    r, _, calls = run(
        tmp_path, src, REPLY=str(tmp_path / 'saved.txt'), REPLAY_REQUIRED='1', RUN_DIR=str(tmp_path / 'rerun')
    )
    assert r.returncode == 0 and calls == [], r.stdout[-3000:] + r.stderr[-2000:]
    again_ = json.load(open(tmp_path / 'rerun' / 'record.json'))
    x = again_['language_run']
    assert (x['model'], x['earlier_models'], x['decisions']) == (NOW, [OLD], kept['decisions']) and not again_[
        'cost_total_usd'
    ]
    assert (
        again_['workorder']['language_parts'] == done['workorder']['language_parts']
        and len(done['workorder']['language_parts']['forms']) == 320
    )


def lang_rec(R):
    return json.load(open(R / 'language_run.json'))


def suggested(R):
    """{form: its language} of the word forms with a suggestion in the work order."""
    return {
        f['form']: f['lang']
        for f in (json.load(open(R / 'workorder.json')).get('language_parts') or {}).get('forms') or []
        if f.get('lang')
    }


def older_kept(rec):
    return {k for k, e in (rec.get('older_answers') or {}).items() if e.get('used')}


CHANGES = {
    'instructions': lambda d: d.update(prompt_sha256='older', prompt_file='older.md'),
    'words': lambda d: d['requests'][0].update(sha256='other words'),
    'cut off': lambda d: d['requests'][0].update(finish='length'),
}


def half_done(tmp_path, change, fail=(2, 3)):
    """A run whose first request (150 word forms) finished and whose second (20) didn't, after `change` made the first one count as not asked."""
    src = book(tmp_path)
    r, R, _ = run(tmp_path, src, fail=fail, fake=NO_CHARGE, REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=OLD)
    assert r.returncode == 0 and len(suggested(R)) == 150, r.stdout[-3000:]
    d = lang_rec(R)
    CHANGES[change](d)
    (R / 'language_run.json').write_text(json.dumps(d))
    return src, R


def ask_again(tmp_path, src, *fail, **fake):
    r, R, calls = run(tmp_path, src, fail=fail, fake=fake, AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    return r.stdout, len(calls)


@pytest.mark.parametrize('change', CHANGES)
def test_an_older_answer_stays_until_a_new_one_arrives(tmp_path, change):
    """#227: the finished request is sent again (its instructions or words changed, or its reply was cut off). Its 150 suggestions stay while
    every new request fails, twice; they count as missing all the same, and each goes when a new one comes."""
    src, R = half_done(tmp_path, change)
    first = suggested(R)
    for _ in range(2):  # the third try still finds the first one's
        out, n = ask_again(tmp_path, src, 1, 2, 3, 4, **NO_CHARGE)
        d = lang_rec(R)
        s = aistatus.status(str(R))
        assert (
            n == 4
            and suggested(R) == first
            and len(older_kept(d)) == 150
            and d['decisions'] == {}
            and d['not_decided'] == 170
        )
        assert {(e['model'], e['prompt_file'] == 'older.md') for e in d['older_answers'].values()} == {
            (OLD, change == 'instructions')
        }
        assert (
            s['held']
            and s['steps']['language']['count'] == 2
            and aistatus.lines(s)[0].endswith('150 word forms keep the suggestion from an earlier try.')
        )
        assert (
            '170 not decided; 150 of them keep the answers of an earlier try' in out
            and costs.language_paid(str(R)) == 0.004
        )
        est = json.load(open(R / 'language_retry_estimate.json'))
        assert (est['to_send'], est['reused']) == (2, 0)
    ask_again(tmp_path, src, 2, 3, language='haw')
    d = lang_rec(R)  # the first 150 come, the other 20 don't
    assert (
        suggested(R) == {k: 'haw' for k in first}
        and 'older_answers' not in d
        and len(d['decisions']) == 150
        and d['not_decided'] == 20
    )
    assert aistatus.status(str(R))['held'] and 'older' not in aistatus.status(str(R))['steps']['language']


def test_what_a_cut_off_reply_finished_stays_until_a_whole_one_comes(tmp_path):
    """The credit runs out (HTTP 402) after a cut-off reply: 75 of its 150 word forms came, the request for the rest failed. The 75 stay while
    every retry fails, then make way, one by one, for what a later reply brings, itself cut off, and all of them for a whole one."""
    src = book(tmp_path)
    r, R, calls = run(
        tmp_path,
        src,
        fail=(2, 3),
        fake={'cut_language': [1], 'fail_code': 402},
        REVIEW='1',
        AUTO='1',
        PAGE_READS='off',
        LANGUAGE_MODEL=OLD,
    )
    assert r.returncode == 0 and [len(c['ids']) for c in calls if c['kind'] == 'language'] == [150, 75, 75, 20], (
        r.stdout[-3000:]
    )
    first = suggested(R)
    d = lang_rec(R)
    cut = set(d['requests'][0]['id_keys'].values()) & set(d['decisions'])
    assert (
        len(first) == 95
        and len(cut) == 75
        and 'older_answers' not in d
        and aistatus.status(str(R))['steps']['language']['count'] == 1
    )
    d['decisions']['Latn|gone|'] = d['decisions'][min(cut)]
    (R / 'language_run.json').write_text(json.dumps(d))  # a word form the finder doesn't find now
    for _ in range(2):
        out, n = ask_again(tmp_path, src, 1, 2, fail_code=402)
        d = lang_rec(R)
        s = aistatus.status(str(R))
        assert (
            n == 2
            and suggested(R) == first
            and older_kept(d) == cut
            and len(d['decisions']) == 20
            and d['not_decided'] == 150
        )
        assert (
            {e['model'] for e in d['older_answers'].values()} == {OLD}
            and s['held']
            and s['steps']['language']['count'] == 1
            and '75 of them keep' in out
        )
        assert costs.language_paid(str(R)) == 0.008  # the two replies of the first try, once each
        assert 'Latn|gone|' in d['older_answers']  # not used, and there while something is missing
    run(
        tmp_path, src, fake={'kill_language': [1]}, AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW
    )  # ended while the request is out
    assert suggested(R) == first and older_kept(lang_rec(R)) == cut
    ask_again(tmp_path, src, 2, 3, cut_language=[1], cut_after=30, language='haw')
    d = lang_rec(R)
    got = suggested(R)
    assert (
        sorted(got.values()) == ['haw'] * 30 + ['ja-Latn'] * 65
        and got.keys() == first.keys()
        and len(older_kept(d)) == 45
        and aistatus.status(str(R))['held']
    )
    ask_again(tmp_path, src, 1, 2)
    assert suggested(R) == got and {e['model'] for e in lang_rec(R)['older_answers'].values()} == {OLD, NOW}
    ask_again(tmp_path, src, language='mi')
    d = lang_rec(R)
    assert (
        len(suggested(R)) == 170
        and sum(v == 'mi' for v in suggested(R).values()) == 150
        and 'older_answers' not in d
        and d['not_decided'] == 0
    )
    assert not aistatus.status(str(R))['held']


def test_an_answer_for_a_word_form_held_back_is_there_when_it_is_sent(tmp_path):
    """The next try has room for 100 of the 150 word forms: the other 50 are listed as not sent and take no suggestion. Their answers stay in the
    record for the try after it, when they are sent and nothing comes."""
    src, R = half_done(tmp_path, 'instructions')
    first = suggested(R)
    go = dict(AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW)
    r, _, _ = run(tmp_path, src, fake={'language': 'haw'}, LANGUAGE_MAX_FORMS='100', **go)
    d = lang_rec(R)
    assert r.returncode == 0 and set(suggested(R).values()) == {'haw'} and len(suggested(R)) == 100, r.stdout[-3000:]
    assert not older_kept(d) and len(d['older_answers']) == 50
    p = subprocess.run(
        [sys.executable, 'name_languages.py', str(R / '_audit'), str(R), '--pdf', src, '--model', NOW],
        cwd=HERE,
        capture_output=True,
        text=True,
        env=fake_env(tmp_path, fail_language=[1, 2, 3, 4]),
    )
    assert p.returncode == 0, p.stdout + p.stderr
    got = suggested(R)
    assert sum(v == 'haw' for v in got.values()) == 100 and sum(first.get(k) == v for k, v in got.items()) == 50


def test_an_older_answer_not_needed_now_is_there_for_the_next_try(tmp_path):
    """The cut-off request of the first try comes back whole and the other fails; then the instructions change and nothing comes: every
    answer of the try before stays."""
    src, R = half_done(tmp_path, 'cut off')
    ask_again(tmp_path, src, 2, 3)
    d = lang_rec(R)
    assert len(d['decisions']) == 150 and 'older_answers' not in d
    d['prompt_sha256'] = 'older'
    (R / 'language_run.json').write_text(json.dumps(d))
    ask_again(tmp_path, src, 1, 2, 3, 4)
    assert len(suggested(R)) == 150 and {e['model'] for e in lang_rec(R)['older_answers'].values()} == {NOW}


def test_an_interrupted_try_keeps_the_older_answers(tmp_path):
    """Ctrl-C while the first of the new requests is out: the step stops, what it had stays."""
    src, R = half_done(tmp_path, 'instructions')
    first = suggested(R)
    run(tmp_path, src, fake={'stop_language': [1]}, AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW)
    d = lang_rec(R)
    assert (
        suggested(R) == first
        and len(older_kept(d)) == 150
        and aistatus.status(str(R))['held']
        and d['language_parts']['forms']
    )


def test_review_md_names_the_suggestions_from_an_earlier_try(tmp_path):
    """Reviewed without the missing suggestions: a person sees which come from an earlier try, whose they are, and that the instructions were
    others; a rerun from the record (FROM=) gives the same work order and the same line."""
    src, R = half_done(tmp_path, 'instructions')
    first = suggested(R)
    ask_again(tmp_path, src, 1, 2, 3, 4)
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim', '--override', 'Kim'],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert rw.returncode == 0, rw.stderr
    r, _, calls = run(tmp_path, src, PAGE_READS='off')
    assert r.returncode == 0 and calls == [], r.stdout[-3000:]
    said = (
        f'**Suggestions from an earlier try (150 word forms):** the last request to the AI brought no suggestion for them, so the one from an earlier try was kept. '
        f'Made by `{OLD}` with earlier instructions.'
    )
    md = (R / 'review.md').read_text(encoding='utf-8')
    done = json.load(open(R / 'record.json'))
    assert (
        '**Reviewed without missing AI suggestions:** Kim on ' in md
        and '150 word forms keep the suggestion from an earlier try.' in md
    )
    assert (
        said in md
        and md.index('Reviewed without missing') < md.index(said)
        and f'"{next(iter(first))}"' in md[md.index(said) :]
    )
    from lib import replay

    replay.export(done, tmp_path / 'saved.txt')
    r, _, calls = run(
        tmp_path, src, REPLY=str(tmp_path / 'saved.txt'), REPLAY_REQUIRED='1', RUN_DIR=str(tmp_path / 'rerun')
    )
    assert r.returncode == 0 and calls == [], r.stdout[-3000:] + r.stderr[-2000:]
    again_ = json.load(open(tmp_path / 'rerun' / 'record.json'))
    assert said in (tmp_path / 'rerun' / 'review.md').read_text(encoding='utf-8')
    forms = lambda d: [
        {k: v for k, v in f.items() if k != 'no_answer'} for f in d['workorder']['language_parts']['forms']
    ]  # why a request brought nothing isn't in a rerun
    assert (
        forms(again_) == forms(done) and older_kept(again_['language_run']) == older_kept(done['language_run']) != set()
    )


def test_a_new_answer_that_is_refused_leaves_the_older_one(tmp_path):
    """The new requests all finish, one with a tag that isn't one: nothing is missing, so the review isn't held, and review.md says it alone."""
    src, R = half_done(tmp_path, 'instructions')
    first = suggested(R)
    r, _, _ = run(
        tmp_path, src, fake={'refuse_language': [1]}, AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW
    )
    assert r.returncode == 0, r.stdout[-3000:]
    kept = older_kept(lang_rec(R))
    assert len(kept) == 150 and first.items() <= suggested(R).items() and not aistatus.status(str(R))['held']
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert rw.returncode == 0, rw.stderr
    r, _, _ = run(tmp_path, src, PAGE_READS='off')
    assert r.returncode == 0, r.stdout[-3000:]
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert 'Suggestions from an earlier try (150 word forms)' in md and 'Reviewed without missing' not in md


def test_a_run_asked_again_can_be_reviewed_again(tmp_path):
    """The retry's answers change the AI's work order after the first stop wrote reviews/basis.json: once the run is finished, the basis names the
    order that was reviewed (the run id stays), so "Review again" opens it. A run finished before that was so opens too, since its record keeps
    the same order. An order changed after the review is still refused."""
    from review import sessions

    src, R = half_done(tmp_path, 'instructions')
    first = sessions.basis(str(R))
    r, _, _ = run(tmp_path, src, AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW)
    assert r.returncode == 0, r.stdout[-3000:]
    ai = json.load(open(R / 'workorder.ai.json'))
    assert sessions.sha_obj(ai) != first['workorder_ai_sha256']
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert rw.returncode == 0, rw.stderr
    r, _, _ = run(tmp_path, src, PAGE_READS='off')
    assert r.returncode == 0, r.stdout[-3000:]
    rec, b = json.load(open(R / 'record.json')), sessions.basis(str(R))
    got, _, order = sessions.check_basis(str(R), rec)
    assert (
        order == ai
        and got == b == {**first, 'workorder_ai_sha256': sessions.sha_obj(ai)}
        and sessions.sessions(str(R))[0]['basis']['workorder_ai_sha256'] == b['workorder_ai_sha256']
    )
    s1, kept, no = (
        R / 'reviews' / 'sessions' / '001.json',
        R / 'reviews' / 'workorder.ai.json',
        'not the one the basis recorded',
    )
    new = json.load(open(s1))
    old = {
        **new,
        'basis': {**new['basis'], 'workorder_ai_sha256': first['workorder_ai_sha256']},
    }  # as such a run was left before

    def left(s=old, order=ai):
        for f, x in ((R / 'reviews' / 'basis.json', first), (s1, s), (kept, order)):
            f.write_text(json.dumps(x))

    left()
    assert sessions.check_basis(str(R), rec)[0] == b == sessions.basis(str(R)) and json.load(open(s1)) == new
    left(new)
    assert sessions.check_basis(str(R), rec)[0] == b  # stopped between the two files
    for s, order in (
        (old, {**ai, 'decided_by': 'another'}),
        ({**old, 'basis': {**old['basis'], 'workorder_ai_sha256': 'x'}}, ai),
    ):
        left(s, order)
        with pytest.raises(sessions.Refused, match=no):
            sessions.check_basis(str(R), rec)
        assert json.load(open(s1)) == s and sessions.basis(str(R)) == first
    left()
    kept.write_text(json.dumps({**ai, 'decided_by': 'another'}))
    (R / 'reviews' / 'basis.json').write_text(json.dumps(b))
    s1.write_text(json.dumps(new))
    with pytest.raises(sessions.Refused, match=no):
        sessions.check_basis(str(R), rec)


def page_rows(R, how):
    """{form: its row} of the review page's "Languages" section, from its own server (how: '--serve' or, a finished run, '--reopen')."""
    from ports import printed_port
    from test_review_sessions import up

    rows = {}
    p = subprocess.Popen(
        [sys.executable, 'review_workorder.py', str(R), how, '--no-browser', '--port', '0'],
        cwd=HERE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        port = printed_port(p)
        url = f'http://127.0.0.1:{port}'
        up(port, 60)
        page = urllib.request.urlopen(url, timeout=60).read().decode()
        data = json.JSONDecoder().raw_decode(page, page.index('{"book"'))[0]
        for g in data['languages']['groups']:
            for at in range(0, g['count'], data['languages']['page']):
                q = urllib.parse.urlencode({'group': g['group'], 'start': at})
                rows.update(
                    {
                        x['form_key']: x
                        for x in json.load(urllib.request.urlopen(f'{url}/languages.json?{q}', timeout=60))['rows']
                    }
                )
    finally:
        p.terminate()
        p.wait(30)
    return rows


def older_line(rows, folder):
    """The form keys whose row, as page.html draws it, holds the line about an earlier try."""
    from test_dates import js_runner, js_file_cmd

    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    page = open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8').read()
    i = page.index("    (r.older ? '")
    line = page[i : page.index(' +   //', i)]
    code = f'const out = {json.dumps(list(rows.values()))}.filter(r => {line.strip()}).map(r => [r.form_key, {line.strip()}]);\n(typeof print === "function" ? print : console.log)(JSON.stringify(out));'
    r = subprocess.run(js_file_cmd(code, folder), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    out = dict(json.loads(r.stdout))
    assert set(out.values()) <= {
        '<div class="lang-meta">Suggested in an earlier try. The last request to the AI brought no usable answer for this word form.</div>'
    }
    return set(out)


def test_the_review_page_says_which_suggestions_are_from_an_earlier_try(tmp_path):
    """F11: every request of the retry finishes, but the answers to 150 of the 170 word forms can't be used, so nothing holds the review. The
    rows of those 150 say so, and no other row, while the run waits and when it is reviewed again; none says so once a new answer came."""
    src, R = half_done(tmp_path, 'instructions')
    first = set(suggested(R))
    go = dict(AI_RETRY='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL=NOW)
    r, _, _ = run(tmp_path, src, fake={'refuse_language': [1]}, **go)
    assert r.returncode == 0 and not aistatus.status(str(R))['held'], r.stdout[-3000:]
    kept = older_kept(lang_rec(R))
    new = tmp_path / 'new'
    shutil.copytree(R, new)
    rows = page_rows(R, '--serve')
    assert len(rows) == 170 and len(kept) == 150 and {x['form'] for k, x in rows.items() if k in kept} == first
    assert {k for k, x in rows.items() if x.get('older')} == kept == older_line(rows, tmp_path)
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert rw.returncode == 0, rw.stderr
    r, _, _ = run(tmp_path, src, PAGE_READS='off')
    assert r.returncode == 0 and not (R / 'language_run.json').exists(), r.stdout[-3000:]
    rows = page_rows(R, '--reopen')
    assert len(rows) == 170 and older_line(rows, tmp_path) == kept
    d = lang_rec(new)
    d['prompt_sha256'] = 'older'
    (new / 'language_run.json').write_text(json.dumps(d))  # asked again: every answer comes
    p = subprocess.run(
        [sys.executable, 'name_languages.py', str(new / '_audit'), str(new), '--pdf', src, '--model', NOW],
        cwd=HERE,
        capture_output=True,
        text=True,
        env=fake_env(tmp_path),
    )
    from review import core

    assert p.returncode == 0 and len(lang_rec(new)['decisions']) == 170 and core.language_older(str(new)) == set(), (
        p.stdout + p.stderr
    )


def test_the_older_answers_survive_a_reuse_of_the_folders_own_record(tmp_path):
    """name_languages.py --reuse (after a later step failed) writes the same word forms again, with no request."""
    src, R = half_done(tmp_path, 'instructions')
    ask_again(tmp_path, src, 1, 2, 3, 4)
    before, first = lang_rec(R), suggested(R)
    p = subprocess.run(
        [sys.executable, 'name_languages.py', str(R / '_audit'), str(R), '--pdf', src, '--reuse'],
        cwd=HERE,
        capture_output=True,
        text=True,
        env=dict(os.environ, VERAPDF='off'),
    )
    d = lang_rec(R)
    assert p.returncode == 0, p.stdout + p.stderr
    assert (
        suggested(R) == first
        and d['older_answers'] == before['older_answers']
        and d['not_decided'] == before['not_decided'] == 170
    )


def test_after_the_page_part_changed_words_hold_for_a_second_part(tmp_path):
    """review 26 M2: when the language step's re-estimate after the page part has requests to send, the outcome is
    pages_changed and the run stays held for the language part, which the second AI_RETRY sends. On a scanned page the new
    reading changes the words; here the change is simulated by making the saved answers unusable (another prompt)."""
    src, R = page_held(tmp_path)
    lr = json.load(open(R / 'language_run.json'))
    lr['prompt_sha256'] = 'another-prompt'
    json.dump(lr, open(R / 'language_run.json', 'w'))
    r1, R, calls1 = run(tmp_path, src, AI_RETRY='1', AUTO='1')
    assert r1.returncode == 0, r1.stdout[-3000:] + r1.stderr[-2000:]
    assert [c['kind'] for c in calls1] == ['page'] and aistatus.outcome(str(R), 'language')['why'] == 'pages_changed'
    assert 'the new page readings changed some words' in r1.stdout
    s = aistatus.status(str(R))
    assert s['held'] and 'pages' not in s['steps'] and aistatus.retry_parts(s) == 'language'
    assert aistatus.lines(s) == [
        'Language Suggestions Not Finished: New page readings changed some words (1 request not finished).'
    ]
    r2, R, calls2 = run(tmp_path, src, AI_RETRY='1', AUTO='1')
    assert r2.returncode == 0, r2.stdout[-3000:] + r2.stderr[-2000:]
    assert [c['kind'] for c in calls2] == ['language'] and not aistatus.status(str(R))['held']


def test_a_reply_from_elsewhere_stops_without_a_hold(tmp_path):
    """23 §3.2: a saved reply from elsewhere (FROM=, the app's test mode) was never to send anything: not_run, never held."""
    src = book(tmp_path, n=16)
    (tmp_path / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'anthropic/claude-sonnet-5.5',
                'choices': [
                    {
                        'message': {'content': json.dumps({'document': {'lang': 'en', 'title': 'T'}})},
                        'finish_reason': 'stop',
                    }
                ],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3},
            }
        )
    )
    r, R, calls = run(tmp_path, src, REVIEW='1', REPLY=str(tmp_path / 'reply.txt'))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert (
        calls == [] and aistatus.outcome(str(R), 'language')['why'] == 'not_run' and not aistatus.status(str(R))['held']
    )


def test_the_override_is_listed_in_review_md_and_survives_the_tidy(tmp_path):
    src = book(tmp_path, n=16)
    r, R, _ = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off')
    aistatus.record(str(R), 'pages', 'cap', aistatus.WORDS['cap']['pages'])
    (R / '_audit' / 'page_reads.json').write_text(json.dumps({'pages': [{'page': 1, 'image': 'x.png'}]}))
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim', '--override', 'Kim'],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert rw.returncode == 0, rw.stdout + rw.stderr
    r2, R, calls = run(tmp_path, src, PAGE_READS='off')  # the apply after the review
    assert r2.returncode == 0, r2.stdout[-3000:] + r2.stderr[-2000:]
    md = open(R / 'review.md', encoding='utf-8').read()
    rec = json.load(open(R / 'record.json'))
    assert '**Reviewed without missing AI suggestions:** Kim on ' in md and 'Page Readings Not Made' in md
    assert (
        rec['ai_override']['by'] == 'Kim'
        and os.path.exists(R / aistatus.OVERRIDE)
        and not os.path.exists(R / aistatus.NAME)
    )


def test_a_terminal_retry_keeps_the_runs_settings(tmp_path):
    """review 29 M1: AI_RETRY=1 with no settings, on a run stopped with OUT and INTAKE=off, takes them from review_stop.json:
    no intake runs, and review_stop.json is left as the first call wrote it."""
    src = book(tmp_path)
    r, R, _ = run(tmp_path, src, fail=(1, 2), REVIEW='1', AUTO='1', PAGE_READS='off', OUT='mine.pdf')
    assert r.returncode == 0 and aistatus.status(str(R))['held'], r.stdout[-2000:]
    stop = json.load(open(R / 'review_stop.json'))
    assert stop['env']['OUT'] == 'mine.pdf' and stop['env']['INTAKE'] == 'off'
    r2, R, calls = run(tmp_path, src, AI_RETRY='1', AUTO='1', INTAKE=None)  # the printed command: no settings
    assert r2.returncode == 0, r2.stdout[-3000:] + r2.stderr[-2000:]
    assert (
        "INTAKE=off (from this run's review stop)" in r2.stdout
        and "OUT=mine.pdf (from this run's review stop)" in r2.stdout
    )
    assert '0/5 intake' not in r2.stdout and json.load(open(R / 'review_stop.json')) == stop


def test_a_retry_is_estimated_under_the_current_limit_and_can_be_asked_again(tmp_path):
    """review 29 M2: the app's retry job runs with the language limit bound to the amount shown. When it leaves a request
    unfinished again and prices have risen, the stop's new estimate is made under the current limit, never that bound,
    so it isn't refused, and a second retry sends the request."""
    src = book(tmp_path)
    r, R, _ = run(tmp_path, src, fail=(1, 2), REVIEW='1', AUTO='1', PAGE_READS='off')
    first = json.load(open(R / 'language_retry_estimate.json'))
    bound = f'{first["worst_case_usd"] + 0.01:.2f}'
    cfg = tmp_path / 'fake.json'
    r2, R, calls2 = run(tmp_path, src, fail=(1, 2), AI_RETRY='1', AUTO='1', LANGUAGE_MAX_USD=bound)  # fails again
    assert r2.returncode == 0 and aistatus.status(str(R))['held'], r2.stdout[-3000:]
    # prices rise by half, then "Get a new estimate" (the stop's estimate again, with the job's bound still in its env)
    cfg.write_text(json.dumps({'log': str(tmp_path / 'calls.jsonl'), 'price_mult': 1.5}))
    env = dict(
        os.environ,
        FAKE_OR=str(cfg),
        PYTHONPATH=os.path.join(HERE, 'tests', 'fakeor'),
        OPENROUTER_API_KEY='test-not-a-key',
        LANGUAGE_MAX_USD=bound,
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )  # python3 below: this one, as for run_api.sh
    p = subprocess.run(
        [
            'bash',
            '-c',
            'env -u LANGUAGE_MAX_USD python3 name_languages.py "$1" "$2" --pdf "$3" --dry-run --estimate-to "$2/language_retry_estimate.json"',
            '_',
            str(R / '_audit'),
            str(R),
            src,
        ],
        cwd=HERE,
        env=env,
        capture_output=True,
        text=True,
    )
    est = json.load(open(R / 'language_retry_estimate.json'))
    assert p.returncode == 0 and est['worst_case_usd'] > float(bound) and 'refused' not in est, p.stdout + p.stderr
    r3, R, calls3 = run(tmp_path, src, AI_RETRY='1', AUTO='1')
    assert r3.returncode == 0 and [c['kind'] for c in calls3] == ['language'] and not aistatus.status(str(R))['held']


def test_a_model_lookup_that_fails_is_recorded_and_held(tmp_path):
    """review 29 §3: the run-path dry run records `lookup` (a model the service doesn't list); the run holds with
    "Ask the AI again" offered."""
    src = book(tmp_path, n=16)
    r, R, calls = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MODEL='anthropic/not-a-model')
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    o = aistatus.outcome(str(R), 'language')
    assert (
        o['why'] == 'lookup'
        and 'not on OpenRouter' in o['detail']
        and not [c for c in calls if c['kind'] == 'language']
    )
    s = aistatus.status(str(R))
    assert s['held'] and aistatus.retry_parts(s) == 'language'


def test_a_kept_refused_estimate_never_counts_as_cost(tmp_path):
    """review 29 §3 (23 L5): a refused language estimate kept in the folder leaves "Expected Cost" and the cost lines as a
    folder without it."""
    from lib import costs

    src = book(tmp_path, n=16)
    r, R, _ = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off')
    p = R / 'language_estimate.json'
    if p.exists():
        p.unlink()
    without = (costs.after_line(str(R)), json.dumps(costs.estimate(str(R), 'workorder'), sort_keys=True, default=str))
    # a step that still doesn't fit today's per-PDF limit ($60 against $50 since #155): costs.estimate works the refusal out again
    # from today's limits (fit_optional), so a refused step that fits now would count, and would no longer be left out
    p.write_text(
        json.dumps(
            {
                'schema': 'language-estimate/1',
                'to_send': 3,
                'worst_case_usd': 60.0,
                'expected': {'usd': 36.0},
                'refused': {'why': 'book', 'words': 'left out'},
            }
        )
    )
    withref = (costs.after_line(str(R)), json.dumps(costs.estimate(str(R), 'workorder'), sort_keys=True, default=str))
    assert withref[0] == without[0]
    a, b = json.loads(without[1]), json.loads(withref[1])
    if a and b:
        assert (a.get('ceiling_usd'), a.get('expected'), a.get('language')) == (
            b.get('ceiling_usd'),
            b.get('expected'),
            b.get('language'),
        )


# ------------------------------------------------------------------ #159: word forms the limits hold back
EVIL = 'kō<ra&"mi'  # a made-up held-back form: escaped wherever it is shown (review 29 L5)


def held_back_run(tmp_path, limit='0.0001'):
    src = book(tmp_path, n=16)
    r, R, calls = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MAX_USD=limit)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    return src, r, R, calls


def test_the_terminal_says_what_is_held_back_before_sending(tmp_path):
    src, r, R, calls = held_back_run(tmp_path)
    assert (
        "word forms will not be sent to the AI: they don't fit within the limit for language suggestions ($0.00)."
        in r.stdout
    )
    assert 'raise the limit for this run: LANGUAGE_MAX_USD=' in r.stdout
    assert r.stdout.index('will not be sent to the AI') < r.stdout.index('AUTO=1: naming languages without asking')
    assert (
        not [c for c in calls if c['kind'] == 'language'] and not aistatus.status(str(R))['held']
    )  # never refused, never held


def test_nothing_is_said_when_nothing_is_held_back(tmp_path):
    src = book(tmp_path, n=16)
    r, R, _ = run(tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off')
    assert 'will not be sent to the AI' not in r.stdout


def english_book(tmp_path):
    """16 made-up candidate words in 4 lines, and 25 lines of ordinary English that are no candidates in an English
    document; in a Japanese one every Latin-script line is (langcands.py), so the work order's language adds forms."""
    ws, plain = (
        words(16),
        ['river', 'house', 'garden', 'morning', 'window', 'table', 'letter', 'market', 'harbor', 'island'],
    )
    lines = [' and '.join(ws[i : i + 4]) for i in range(0, 16, 4)] + [
        f'the {a} near the {b}' for a in plain[:5] for b in plain[5:]
    ]
    return langpdf.build(str(tmp_path / 'book.pdf'), [{'font': 'F3', 'text': t} for t in lines], step=20)


def test_more_forms_after_the_estimate_hold_the_review_with_the_warning(tmp_path):
    """Review 33 F1: an English book whose work order names Japanese finds every Latin word again after the estimate, so
    more word forms would be held back than were shown. With nobody at the keyboard (AUTO=1, as every app job) nothing is
    sent: the review holds with forms_changed, and "Ask the AI again" shows the new estimate with its warning."""
    src = english_book(tmp_path)
    r, R, calls = run(
        tmp_path,
        src,
        fake={'doc_lang': 'ja'},
        REVIEW='1',
        AUTO='1',
        PAGE_READS='off',
        LANGUAGE_MAX_USD='0.0001',
        APP_LANGUAGE_MAX_USD='0.0001',
    )  # the app's Settings: the stop's retry estimate holds back too
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert not [c for c in calls if c['kind'] == 'language']
    o = aistatus.outcome(str(R), 'language')
    assert o['why'] == 'forms_changed' and o['words'] == 'More word forms were found after the estimate.'
    assert 'more word forms would be held back than the estimate showed (29 against 16): nothing sent' in r.stdout
    s = aistatus.status(str(R))
    assert s['held'] and s['steps']['language']['retry'] and aistatus.retry_parts(s) == 'language'
    assert s['steps']['language']['count'] == 0  # requests: under the Settings limit every form is held back
    assert aistatus.lines(s) == ['Language Suggestions Not Finished: More word forms were found after the estimate.']
    sys.path.insert(0, HERE)
    from webapp import runs as WR

    v = WR.held_back_view(str(R), 'language_retry_estimate.json')  # the retry card's warning (review 31 M3)
    assert v['held_back_count'] == 29 and '29 word forms will not be sent to the AI' in v['held_back_words']


def test_a_batch_pdf_with_no_estimate_shown_holds(tmp_path):
    """Review 33 F1 with F2: a batch PDF whose language estimate was missing runs bound to $0.00 with LANG_HELD_SHOWN=0.
    Its own first dry run holds every form back, but none was shown, so the review holds with forms_changed."""
    src = english_book(tmp_path)
    r, R, calls = run(
        tmp_path, src, REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MAX_USD='0.00', LANG_HELD_SHOWN='0'
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert aistatus.outcome(str(R), 'language')['why'] == 'forms_changed' and not [
        c for c in calls if c['kind'] == 'language'
    ]
    assert '(16 against 0): nothing sent' in r.stdout and aistatus.status(str(R))['held']
    (tmp_path / 'b').mkdir()  # all 16 shown: a fresh run sends as before
    r, R, calls = run(
        tmp_path / 'b', src, REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MAX_USD='0.00', LANG_HELD_SHOWN='16'
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert aistatus.outcome(str(R), 'language')['why'] == 'done' and not aistatus.status(str(R))['held']


def test_the_same_forms_after_the_estimate_send_as_before(tmp_path):
    """Review 33 F1: when the work order's language finds the same word forms, the run sends as before (no hold)."""
    src = english_book(tmp_path)
    r, R, calls = run(
        tmp_path, src, fake={'doc_lang': 'en-US'}, REVIEW='1', AUTO='1', PAGE_READS='off', LANGUAGE_MAX_USD='0.0001'
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert (
        aistatus.outcome(str(R), 'language')['why'] == 'done'
    )  # sent as before: everything held back by the same limit
    assert 'more word forms would be held back' not in r.stdout and not aistatus.status(str(R))['held']
    assert (
        'AUTO=1: naming languages without asking' in r.stdout
        and json.load(open(R / 'language_run.json'))['held_back_count'] == 16
    )


def test_held_back_forms_reach_the_record_the_line_and_review_md_and_html(tmp_path):
    src, r, R, _ = held_back_run(tmp_path)
    lr = json.load(open(R / 'language_run.json'))
    lr['held_back'][0] = EVIL
    json.dump(lr, open(R / 'language_run.json', 'w'))
    from review import core

    hb = core.held_back_info(str(R))  # the first review reads language_run.json
    assert hb['count'] == lr['held_back_count'] and EVIL in hb['forms'] and hb['accepted'] is None
    assert (
        ' were not sent to the AI: ' in hb['sentence'] and 'They are not tagged' in hb['sentence']
    )  # review 31 L3: past tense after the run
    assert all(k[0][:1].isupper() for k in hb['by_kind'])  # review 31 L3: lines in sentence case
    rw = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert rw.returncode == 0, rw.stdout + rw.stderr
    r2, R, _ = run(tmp_path, src, PAGE_READS='off')  # the apply
    assert r2.returncode == 0, r2.stdout[-3000:] + r2.stderr[-2000:]
    rec = json.load(open(R / 'record.json'))
    st = rec['language_status']['held_back']
    assert (
        st['count'] == lr['held_back_count']
        and st['why'] == 'dollars'
        and st['sha'] == lr['held_back_sha']
        and EVIL in st['forms']
    )
    line = next(x for x in rec['glance']['ship'] if x['what'] == 'Language tags')
    assert line['ok'] is False and 'were not sent: more than the limit for language suggestions' in line['text']
    md = open(R / 'review.md', encoding='utf-8').read()
    assert (
        f'**Word forms not sent ({st["count"]}):** more than the limit for language suggestions; they are not tagged.'
        in md
        and f'"{EVIL}"' in md
    )
    html = open(R / 'review.html', encoding='utf-8').read()
    assert EVIL not in html and 'kō&lt;ra&amp;' in html
    # "Review again": language_run.json is gone; the list comes from record.json, and an acceptance names these forms
    assert not os.path.exists(R / 'language_run.json')
    hb2 = core.held_back_info(str(R))
    assert hb2['count'] == st['count'] and hb2['sha'] == st['sha'] and EVIL in hb2['forms']


def test_an_acceptance_names_the_forms_and_review_again_keeps_it(tmp_path, monkeypatch):
    """#159 Part 1, review 29 L2: "Accept without the word forms not sent" is recorded with the reviewer's name, the count
    and the forms' hash; a later session carries it while the same forms are held back, and a different set reopens it."""
    from review import core
    from lib import glance as G

    monkeypatch.setattr(core, 'check', lambda R_, wo: [])
    R = tmp_path
    (R / '_audit').mkdir()
    (R / '_audit' / 'digest.json').write_text('{}')
    hb = {
        'count': 2,
        'sha': 'abcd',
        'why': 'dollars',
        'limit': {'usd': 25, 'which': 'step'},
        'by_kind': {'unknown': 2},
        'forms': ['a', 'b'],
    }
    (R / 'record.json').write_text(
        json.dumps({'language_status': {'candidates': 5, 'state': 'decided', 'held_back': hb}})
    )
    wo = {'document': {'lang': 'en', 'title': 'T'}}
    v = core.finish(
        str(R),
        wo,
        dict(wo),
        'Kim',
        '2026-11-18',
        'page',
        held_back=core.held_back_info(str(R)),
        accept_held_back=True,
        gap_default='t',
    )
    acc = v['language']['held_back_accepted']
    assert acc == {'by': 'Kim', 'date': '2026-11-18', 'count': 2, 'sha': 'abcd'}
    rec = {
        'workorder': {'language_parts': {'version': 2, 'forms': []}},
        'language_status': {'candidates': 5, 'state': 'decided', 'held_back': hb},
        'language_review': v['language'],
    }
    assert G.language_line(rec) == (
        True,
        'Approved (Kim on November 18, 2026 · 2 word forms not sent, accepted by Kim)',
    )
    (R / 'record.json').write_text(json.dumps(rec))  # the next session ("Review again") carries it
    v2 = core.finish(
        str(R), wo, dict(wo), 'Lee', '2026-11-19', 'page', held_back=core.held_back_info(str(R)), gap_default='t'
    )
    assert v2['language']['held_back_accepted']['by'] == 'Kim'
    rec['language_status']['held_back'] = {**hb, 'sha': 'other'}  # another set of the same size: open again
    assert G.language_line(rec)[0] is False
    (R / 'record.json').write_text(json.dumps(rec))
    assert core.held_back_info(str(R))['accepted'] is None


def test_the_line_says_both_when_forms_wait_for_decisions_too():
    from lib import glance as G

    rec = {
        'workorder': {
            'language_parts': {'version': 2, 'forms': [{'form': 'x', 'lang': 'haw', 'confidence': 'high', 'tag': True}]}
        },
        'language_status': {
            'candidates': 5,
            'state': 'decided',
            'held_back': {'count': 2400, 'sha': 's', 'why': 'dollars', 'limit': {'which': 'step'}},
        },
        'language_review': {'not_reviewed': 3200, 'forms': {}},
    }
    assert (
        G.language_line(rec)[1]
        == 'Not Reviewed (3,200 word forms to decide on the review page; 2,400 not sent: more than the limit for language suggestions)'
    )
    rec['language_status']['held_back']['why'] = 'forms'
    assert 'more than the set number of word forms' in G.language_line(rec)[1]
