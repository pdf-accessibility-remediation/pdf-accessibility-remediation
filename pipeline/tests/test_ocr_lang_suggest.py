"""test_ocr_lang_suggest.py: "Suggest Language with AI" (#211 (Intake: suggest OCR language with a small vision-AI check when
local detection cannot tell Chinese from Japanese)): the pages sent, the reply's reading, the estimate and the Spend gate, the
money counted, and the run page's words before and after an answer. No network, no OCRmyPDF or Tesseract: every request
here is a fake, every reply is saved text.

    python -m pytest tests/test_ocr_lang_suggest.py -q
"""
import os, sys, json, hashlib
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))            # pipeline/
sys.path.insert(0, HERE)
from lib import ocrlang as OL, costs  # noqa: E402
from webapp import lang as LG, books as BK, jobs, spend as SP, runs as RN  # noqa: E402
from test_webapp import setup, settings  # noqa: E402,F401
import suggest_ocr_lang as SOL  # noqa: E402

CJK = ['eng', 'jpn', 'kor', 'chi_tra', 'chi_sim']
MODEL = OL.DEFAULT_MODEL

def scan_pdf(path, n=12, text_pages=()):
    """n pages; the pages in text_pages carry a line of text, the others are pictures only (as a scan)."""
    from PIL import Image
    import pikepdf
    ims = [Image.new('RGB', (850, 1100), 'white') for _ in range(n)]
    ims[0].save(path, 'PDF', resolution=100, save_all=True, append_images=ims[1:])
    if text_pages:
        with pikepdf.open(path, allow_overwriting_input=True) as p:
            font = p.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
            for i in text_pages:
                pg = p.pages[i - 1]
                if '/Font' not in pg.Resources: pg.Resources.Font = pikepdf.Dictionary()
                pg.Resources.Font.F1 = font
                pg.contents_add(p.make_stream(b'BT /F1 12 Tf 72 72 Td (Some text) Tj ET'))
            p.save(path)
    return path

def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()

# ------------------------------------------------------------------ which pages
def test_four_flagged_pages_are_spread_evenly():
    assert OL.pick_pages([3, 5, 9, 12, 20, 31, 40], range(1, 50)) == [3, 9, 20, 40]

def test_fewer_flagged_pages_are_topped_up_from_the_interior():
    assert OL.pick_pages([20], range(1, 41)) == [4, 20, 21, 37]        # 3 pages trimmed at each end, the rest spread
    assert OL.pick_pages([], range(1, 41), skip=[4]) == [5, 16, 26, 37]  # a page known to hold no text is never picked
    assert OL.pick_pages([], [7, 8]) == [7, 8]                            # fewer pages than four: all of them

def test_the_pages_of_each_question(tmp_path):
    R = tmp_path / 'r'; I = R / '_intake'; I.mkdir(parents=True)
    pdf = scan_pdf(tmp_path / 'b.pdf', 12, text_pages=(1, 2))
    (I / 'languages.json').write_text(json.dumps({'evidence': {'scan_pages': [
        {'page': 5, 'script': 'HanT'}, {'page': 7, 'script': 'Latin'}, {'page': 9, 'script': None}, {'page': 10, 'script': 'Japanese'}]}}))
    fl, sc, sk = OL.pages_for(str(R), 'first', str(pdf))
    assert fl == [5, 10] and sc == list(range(3, 13)) and sk == [9]
    assert OL.pick_pages(fl, sc, sk) == [5, 6, 8, 10]                 # 9 read as no script: skipped
    (I / 'intake.json').write_text(json.dumps({'status': 'stopped', 'flags': [{'what': 'OCR language needed', 'pages': [4, 6, 8]}],
                                               'plan': {'ocr_pages': list(range(3, 13))},
                                               'ocr_layer_test': {'cjk_on_images': {'pages': [11]}}, 'triage': {'pages': {'ocr-layer': [10, 11, 12]}}}))
    assert OL.pages_for(str(R), 'cjk', str(pdf)) == ([4, 6, 8], list(range(3, 13)), [])
    assert OL.pages_for(str(R), 'reocr', str(pdf)) == ([11], [10, 11, 12], [])

def test_the_images_are_150_dpi_capped_and_the_same_each_time(tmp_path):
    pdf = scan_pdf(tmp_path / 'b.pdf', 3)
    a = OL.render(str(pdf), [1, 3], str(tmp_path / 'r' / '_intake' / OL.PAGES_DIR))
    assert [x['page'] for x in a] == [1, 3] and a[0]['file'] == os.path.join('_intake', OL.PAGES_DIR, 'p1.jpg')
    assert (a[0]['width'], a[0]['height']) == (1158, 1500)                        # 8.5 x 11 in at 150 DPI is 1275 x 1650: scaled to 1,500 px high
    b = OL.render(str(pdf), [1, 3], str(tmp_path / 'r' / '_intake' / OL.PAGES_DIR))
    assert [x['sha256'] for x in a] == [x['sha256'] for x in b]                 # the fingerprint covers these: stable

# ------------------------------------------------------------------ the reply
ALLOWED = ['chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng']
@pytest.mark.parametrize('text,lang,note', [
    ('{"lang": "jpn+eng", "reason": "Kana on every page."}', 'jpn+eng', None),
    ('```json\n{"lang": "kor+eng", "reason": "Hangul."}\n```', 'kor+eng', None),
    ('{"lang": null, "reason": "Both Chinese and Japanese entries appear."}', None, None),
    ('{"lang": "chi+eng", "reason": "x"}', None, 'not one of those offered'),          # an unknown code
    ('{"lang": "vie+eng", "reason": "x"}', None, 'not one of those offered'),          # a real code, not offered (not installed)
    ('The pages are Japanese.', None, 'not in the form asked for'),
    ('', None, 'empty reply')])
def test_the_reply_is_one_offered_code_or_none(text, lang, note):
    r = OL.parse(text, ALLOWED)
    assert r['lang'] == lang and ((note is None and r['note'] is None) or note in (r['note'] or ''))

def test_the_prompt_lists_the_languages_offered():
    t = OL.prompt_text(open(OL.prompt_path(HERE), encoding='utf-8').read(), [('jpn+eng', 'Japanese and English'), ('eng', 'English')])
    assert '- "jpn+eng": Japanese and English\n- "eng": English' in t and '{CHOICES}' not in t and 'data_collection' not in t

# ------------------------------------------------------------------ the script
def first_run(tmp_path):
    R = tmp_path / 'r'; (R / '_intake').mkdir(parents=True)
    pdf = scan_pdf(tmp_path / 'b.pdf', 10)
    (R / '_intake' / 'languages.json').write_text(json.dumps({'needs_ocr': True, 'han_only': True, 'evidence': {'scan_pages': [{'page': 6, 'script': 'Han'}]}}))
    return R, pdf

def fake_openrouter(monkeypatch, price=(3e-6, 15e-6), credit=10.0):
    def get(url, key=None):
        if url.endswith('/models'): return {'data': [{'id': MODEL, 'architecture': {'input_modalities': ['text', 'image']}, 'pricing': {'prompt': str(price[0]), 'completion': str(price[1])}}]}
        return {'data': {'limit_remaining': credit}}
    monkeypatch.setattr(SOL, 'get', get)

def test_a_dry_run_saves_the_estimate_and_sends_nothing(tmp_path, monkeypatch):
    R, pdf = first_run(tmp_path); fake_openrouter(monkeypatch)
    monkeypatch.setattr(SOL.aisend, 'openrouter', lambda *a: pytest.fail('a dry run never sends'))
    assert SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng,chi_tra+eng', '--dry-run']) == 0
    e = json.load(open(R / '_intake' / OL.ESTIMATE))
    assert e['pages'] == [4, 5, 6, 7] and e['model'] == MODEL and e['choices'] == ['jpn+eng', 'chi_tra+eng']   # a Han question: CJK only
    assert e['scope'] == 'cjk' and e['prompt_file'] == OL.PROMPT_CJK
    assert 0 < e['worst_case_usd'] < OL.DEFAULT_MAX_USD and e['cap_usd'] == OL.DEFAULT_MAX_USD and e['credit_available_usd'] == 10.0
    assert e['plan_sha256'] == OL.plan_sha(e) and not (R / '_intake' / OL.SAVED).exists()

def test_the_request_denies_data_collection_and_its_answer_is_kept(tmp_path, monkeypatch):
    R, pdf = first_run(tmp_path); fake_openrouter(monkeypatch); sent = []
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-test'); monkeypatch.setenv('AUTO', '1')
    def openrouter(key, timeout):
        def send(body):
            sent.append(body)
            return {'resp': {'choices': [{'finish_reason': 'stop', 'message': {'content': '{"lang": "jpn+eng", "reason": "Kanji glossary with Hepburn romanization."}'}}],
                             'usage': {'cost': 0.0161, 'prompt_tokens': 9000, 'completion_tokens': 90}}, 'seconds': 4.6}
        return send
    monkeypatch.setattr(SOL.aisend, 'openrouter', openrouter)
    assert SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng,chi_tra+eng']) == 0
    b = sent[0]
    assert len(sent) == 1 and b['provider'] == {'data_collection': 'deny'} and b['temperature'] == 0 and b['model'] == MODEL
    assert sum(1 for c in b['messages'][0]['content'] if c['type'] == 'image_url') == 4
    d = OL.saved(str(R))
    assert d['lang'] == 'jpn+eng' and d['cost_usd'] == 0.0161 and d['pdf_sha256'] == sha(pdf) and d['data_collection'] == 'deny'
    assert OL.current(str(R), sha(pdf)) == d and OL.current(str(R), 'other') is None
    assert costs.book_spent(str(R)) == 0.0161 and costs.ocr_lang_paid(str(R)) == 0.0161

def test_a_changed_plan_is_refused_before_any_request(tmp_path, monkeypatch):
    R, pdf = first_run(tmp_path); fake_openrouter(monkeypatch)
    monkeypatch.setattr(SOL.aisend, 'openrouter', lambda *a: pytest.fail('never sent'))
    with pytest.raises(SystemExit, match='changed since the estimate'):
        SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng', '--plan', 'x' * 64])

def test_a_code_the_app_does_not_offer_is_refused(tmp_path):
    R, pdf = first_run(tmp_path)
    with pytest.raises(SystemExit, match='not an OCR language'): SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,klingon'])

def test_a_saved_reply_costs_nothing_and_a_bad_one_is_none(tmp_path):
    R, pdf = first_run(tmp_path); rp = tmp_path / 'reply.txt'
    rp.write_text('{"lang": "kor+eng", "reason": "Hangul."}')                 # Korean is not offered by this question
    assert SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng', '--reply', str(rp)]) == 0
    d = OL.saved(str(R)); assert d['lang'] is None and 'not one of those offered' in d['note'] and d['cost_usd'] == 0

# ------------------------------------------------------------------ the estimate and the money
def estimate_file(R, worst=0.05, model=MODEL, credit=12.0, pdf_sha='a' * 64, kind='first', choices=('eng', 'jpn+eng'), **kw):
    (R / '_intake').mkdir(parents=True, exist_ok=True)
    e = {'schema': 'ocr-lang-estimate/1', 'pdf_sha256': pdf_sha, 'kind': kind, 'pages': [3, 6, 9, 12], 'images': [{'sha256': 'i'}] * 4,
         'model': model, 'prompt_sha256': SP.current_ocr_lang(str(R), kind)[1], 'choices': list(choices), 'max_tokens': 2048, 'input_est': 9000,
         'plan_sha256': 'p' * 64, 'price_per_million': [3.0, 15.0], 'worst_case_usd': worst, 'cap_usd': 0.10, **kw}
    if credit is not None: e['credit_available_usd'] = credit
    (R / '_intake' / OL.ESTIMATE).write_text(json.dumps(e)); return e

def test_the_estimate_has_the_shape_the_pages_read(tmp_path):
    R = tmp_path / 'r'; estimate_file(R)
    e = costs.estimate(str(R), 'ocr_lang')
    assert e['kind'] == 'ocr_lang' and e['ceiling_usd'] == 0.05 and e['pages'] == [3, 6, 9, 12] and e['blocked'] is None and e['requests'] == 1
    assert e['bounds'] == {'OCR_LANG_MAX_USD': 0.06, 'BOOK_MAX_USD': 0.06}               # rounded up, as the other steps' bounds and e['limits']['per_call_usd'] == 0.10
    fp = e['fingerprint']
    estimate_file(R, credit=99.0); assert costs.estimate(str(R), 'ocr_lang')['fingerprint'] == fp          # the credit isn't covered
    estimate_file(R, plan_sha256='q' * 64); assert costs.estimate(str(R), 'ocr_lang')['fingerprint'] != fp   # what is sent is

@pytest.mark.parametrize('kw,code', [({'worst': 0.11}, 'per_call'), ({'credit': 0.01}, 'credit'), ({'credit': None}, 'no_credit'),
                                     ({'model': 'google/gemini-3.8-flash'}, 'model')])
def test_the_estimate_is_blocked_by_its_cap_the_limits_and_the_credit(tmp_path, kw, code):
    R = tmp_path / 'r'; estimate_file(R, **kw)
    assert costs.estimate(str(R), 'ocr_lang')['blocked']['code'] == code

def test_the_check_counts_toward_the_pdf_and_the_cost_after(tmp_path):
    R = tmp_path / 'r'; (R / '_intake').mkdir(parents=True)
    (R / '_intake' / OL.SAVED).write_text(json.dumps({'outcome': 'done', 'lang': 'jpn+eng', 'cost_usd': 0.016, 'earlier_cost_usd': 0.004, 'worst_usd': 0.01}))
    (R / 'run.json').write_text(json.dumps({'model': MODEL, 'usage': {'cost_usd': 0.5}}))
    assert costs.book_spent(str(R)) == 0.53
    a = costs.actual(str(R)); assert a['usd'] == 0.53 and a['ocr_lang_usd'] == 0.03 and a['calls'] == 2
    (R / 'record.json').write_text(json.dumps({'run': {'model': MODEL, 'usage': {'cost_usd': 0.5}}, 'cost_total_usd': 0.53,
                                               'ocr_lang_ai': {'cost_usd': 0.016, 'earlier_cost_usd': 0.004, 'worst_usd': 0.01}}))
    a = costs.actual(str(R)); assert a['usd'] == 0.53 and a['ocr_lang_usd'] == 0.03

# ------------------------------------------------------------------ the run page and the Spend
def waiting_first(setup, monkeypatch, key=True, test_reply=False):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: CJK)
    s = settings(setup); s['ai_key_set'] = key
    if test_reply:
        d = setup / 'replies'; d.mkdir(exist_ok=True); s['test_reply_dir'] = str(d)
    R = setup / 'runs' / 'bk' / 'r1'; (R / '_intake').mkdir(parents=True)
    pdf = scan_pdf(setup / 'uploads' / 'bk.pdf', 10)
    j = jobs.create(s['jobs'], 'estimate', 'bk/r1', [sys.executable, 'run_api.sh', str(pdf), 'bk', 'r1'], {}, R=str(R), book_sha=sha(pdf))
    jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    (R / '_intake' / 'languages.json').write_text(json.dumps({'needs_ocr': True, 'pages_to_ocr': 10, 'ask': True, 'found': 'cjk', 'suggestion': None,
                                                              'han_only': True, 'evidence': {'text_layer': {'han': 50}, 'scan_pages': [{'page': 6, 'script': 'Han'}]}}))
    return s, R, pdf

def test_the_offer_points_to_the_button_and_needs_a_key(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['ai'] == {'state': 'offer', 'estimate': None, 'failed': False} and q['suggested'] is None
    assert any('select "Suggest Language with AI" to check sample pages' in t for t in q['evidence'])
    assert not any("isn't chosen for you" in t for t in q['evidence'])
    assert any('(used in Chinese, and as kanji in Japanese and hanja in Korean)' in t for t in q['evidence'])
    s['ai_key_set'] = False
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['ai']['state'] == 'no_key' and 'no AI key is set' in q['ai']['words']
    assert any("so the language isn't chosen for you" in t for t in q['evidence'])          # today's wording, unchanged

def test_an_answer_is_preselected_with_its_reason(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / OL.SAVED).write_text(json.dumps({'outcome': 'done', 'pdf_sha256': sha(pdf), 'lang': 'jpn+eng', 'pages': [3, 6, 8],
                                                       'reason': 'Kanji terms with Hepburn romanization such as waka.', 'cost_usd': 0.016}))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] == 'jpn+eng' and q['ai']['state'] == 'suggested'
    assert q['ai']['words'] == 'Suggested by AI from pages 3, 6 and 8: Kanji terms with Hepburn romanization such as waka.'
    assert not any("isn't chosen" in t or 'Suggest Language with AI' in t for t in q['evidence'])
    with pytest.raises(ValueError, match='already checked'): LG.start_ai(s, 'bk/r1', str(R), 'estimate')

def test_a_null_answer_leaves_the_list_unselected_and_says_why(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / OL.SAVED).write_text(json.dumps({'outcome': 'done', 'pdf_sha256': sha(pdf), 'lang': None, 'pages': [4, 6],
                                                       'reason': 'Both Japanese and Chinese place names appear in the glossary.', 'cost_usd': 0.016}))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] is None and q['ai']['words'] == ('The AI check couldn\'t pick one language from pages 4 and 6: Both Japanese and Chinese '
                                                           'place names appear in the glossary. Choose the main language below.')

@pytest.mark.parametrize('named,words', [
    ('vie+eng', 'it named Vietnamese and English, which is not one of the languages offered for this question'),
    ('zh-Hant', 'it named a language that is not one of those offered for this question')])
def test_a_language_not_offered_is_named_never_coded(setup, monkeypatch, named, words):
    """Review 06 M1: parse()'s note keeps the code for the record; the page shows a language name or plain words."""
    s, R, pdf = waiting_first(setup, monkeypatch)
    r = OL.parse(json.dumps({'lang': named, 'reason': 'Han characters.'}), ['chi_tra+eng', 'jpn+eng'])
    assert r['lang'] is None and r['named'] == named and f'({named})' in r['note'] and OL.summary(r)['named'] == named
    (R / '_intake' / OL.SAVED).write_text(json.dumps({'outcome': 'done', 'pdf_sha256': sha(pdf), 'pages': [4, 6], 'cost_usd': 0.016, **r}))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['ai']['state'] == 'none' and words in q['ai']['words'] and named not in q['ai']['words']
    old = {k: v for k, v in r.items() if k != 'named'}                          # a record saved before 'named' existed
    (R / '_intake' / OL.SAVED).write_text(json.dumps({'outcome': 'done', 'pdf_sha256': sha(pdf), 'pages': [4, 6], 'cost_usd': 0.016, **old}))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert named not in q['ai']['words'] and 'not one of those offered for this question' in q['ai']['words']

def test_a_stale_answer_is_never_shown(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / OL.SAVED).write_text(json.dumps({'outcome': 'done', 'pdf_sha256': 'b' * 64, 'lang': 'jpn+eng', 'pages': [3], 'reason': 'x', 'cost_usd': 0.01}))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] is None and q['ai']['state'] == 'offer'

def test_the_estimate_job_is_free_and_the_spend_is_gated(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    j = LG.start_ai(s, 'bk/r1', str(R), 'estimate')
    assert j['kind'] == 'ocr-lang-estimate' and not j['paid'] and 'AUTO' not in j['env_set'] and j['argv'][1:3] == ['suggest_ocr_lang.py', str(R)]
    assert j['argv'][-1] == '--dry-run' and j['argv'][j['argv'].index('--choices') + 1] == 'chi_tra+eng,chi_sim+eng,jpn+eng,kor+eng'   # Han: CJK only
    jobs.update(s['jobs'], j['id'], status='done')
    assert LG.question(s, str(R))['kind'] == 'first'                           # the estimate job never answers the language question
    e = estimate_file(R, pdf_sha=sha(pdf), choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    est = q['ai']['estimate']; assert est['pages'] == [3, 6, 9, 12] and est['ceiling_usd'] == 0.05 and est['blocked'] is None
    with pytest.raises(ValueError, match='changed since it was shown'): LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': 'nope'})
    j = LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': est['fingerprint']})
    assert j['kind'] == 'ocr-lang' and j['paid'] and j['env_set'] == {'AUTO': '1', 'OCR_LANG_MAX_USD': '0.06', 'BOOK_MAX_USD': '0.06'}
    assert j['argv'][j['argv'].index('--plan') + 1] == e['plan_sha256'] and j['argv'][j['argv'].index('--model') + 1] == MODEL
    assert RN.heading(j) == 'Processing: AI Language Check'

def test_a_stale_or_other_questions_estimate_is_refused(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    e = costs.estimate(str(R / '_'), 'ocr_lang')                               # (none yet)
    assert e is None
    estimate_file(R, pdf_sha='b' * 64, choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'))   # made for another PDF
    assert LG.ai_view(s, str(R), LG.question(s, str(R)))['ai']['estimate'] is None
    fp = costs.estimate(str(R), 'ocr_lang')['fingerprint']
    with pytest.raises(ValueError, match='out of date'): LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fp})

def test_test_mode_uses_the_saved_reply(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch, test_reply=True)
    est = estimate_file(R, pdf_sha=sha(pdf), choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'), credit=None)
    fp = costs.estimate(str(R), 'ocr_lang')['fingerprint']
    with pytest.raises(ValueError, match='no saved test reply'): LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fp})
    (setup / 'replies' / 'ocr_lang.txt').write_text('{"lang": "jpn+eng", "reason": "x"}')
    j = LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fp})
    assert j['env_set'] == {} and j['argv'][-2:] == ['--reply', str(setup / 'replies' / 'ocr_lang.txt')] and '--plan' in j['argv']

def test_only_the_spend_makes_a_paid_job(setup):
    s = settings(setup)
    assert 'ocr-lang' in jobs.PAID_KINDS and 'ocr-lang-estimate' not in jobs.PAID_KINDS
    with pytest.raises(ValueError): jobs.create(s['jobs'], 'ocr-lang-estimate', 'bk/r1', ['true'], {}, paid=True)
    with pytest.raises(ValueError): jobs.create(s['jobs'], 'ocr-lang', 'bk/r1', ['true'], {'AUTO': '1'}, env_set={'AUTO': '1'}, paid=True)   # no fingerprint
    with pytest.raises(ValueError): jobs.create(s['jobs'], 'ocr-lang-estimate', 'bk/r1', ['true'], {'AUTO': '1'}, env_set={'AUTO': '1'})

def test_a_batch_pdf_is_never_offered_the_check(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: CJK)
    s = settings(setup); s['ai_key_set'] = True
    R = setup / 'runs' / 'batches' / 'b1' / 'x'; R.mkdir(parents=True)
    with pytest.raises(ValueError, match='single run'): LG.start_ai(s, 'batches/b1/x', str(R), 'estimate')

def test_the_cjk_stop_offers_only_its_languages(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / 'intake.json').write_text(json.dumps({'status': 'stopped', 'original': {'sha256': sha(pdf)},
                                                           'flags': [{'what': 'OCR language needed', 'pages': [4, 6]}], 'plan': {'ocr_pages': list(range(1, 11))}}))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['kind'] == 'cjk' and q['ai']['state'] == 'offer' and any('Suggest Language with AI' in t for t in q['evidence'])
    j = LG.start_ai(s, 'bk/r1', str(R), 'estimate')
    assert j['argv'][j['argv'].index('--choices') + 1] == 'chi_tra+eng,chi_sim+eng,jpn+eng,kor+eng' and j['argv'][j['argv'].index('--kind') + 1] == 'cjk'

# ------------------------------------------------------------------ the split by question (handoff 05): CJK questions offer the CJK packs only
ALL11 = ['eng', 'chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'jpn_vert+jpn+eng', 'kor+eng', 'mri+eng', 'vie+eng', 'fra+eng', 'deu+eng', 'spa+eng']
CJK5 = ['chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'jpn_vert+jpn+eng', 'kor+eng']

def lang_run(tmp_path, **lj):
    R = tmp_path / 'r'; (R / '_intake').mkdir(parents=True)
    (R / '_intake' / 'languages.json').write_text(json.dumps({'needs_ocr': True, 'ask': True, 'suggestion': None, **lj}))
    return str(R)

@pytest.mark.parametrize('kind,lj,want', [
    ('first', {'found': 'cjk', 'han_only': True}, 'cjk'),        # Han characters with no kana or Hangul
    ('first', {'found': 'mixed', 'han_only': False}, 'cjk'),     # kana and Hangul both
    ('first', {'found': 'other', 'han_only': False}, 'all'),     # another script (KTimes-1985-7-2: OSD read Arabic)
    ('first', {'found': 'unknown', 'han_only': False}, 'all'),   # no script told
    ('cjk', {}, 'cjk'), ('reocr', {}, 'cjk')])                   # intake's CJK stop, CJK under an existing OCR layer
def test_each_question_gets_its_languages(tmp_path, kind, lj, want):
    R = lang_run(tmp_path, **lj)
    assert OL.scope(R, kind) == want and OL.prompt_file(want) == (OL.PROMPT_CJK if want == 'cjk' else OL.PROMPT_FILE)
    assert OL.offered(want, ALL11) == (CJK5 if want == 'cjk' else ALL11)

def test_the_app_narrows_only_the_ais_languages(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'jpn_vert', 'kor', 'chi_tra', 'chi_sim', 'mri', 'vie', 'fra', 'deu', 'spa'])
    q = LG.question(s, str(R))
    assert [c[0] for c in q['choices']] == ALL11                                       # the person's list is unchanged
    assert [c[0] for c in LG.ai_choices(q, str(R))] == CJK5
    lj = json.loads((R / '_intake' / 'languages.json').read_text()); lj.update(found='other', han_only=False)
    (R / '_intake' / 'languages.json').write_text(json.dumps(lj))
    assert [c[0] for c in LG.ai_choices(LG.question(s, str(R)), str(R))] == ALL11
    j = LG.start_ai(s, 'bk/r1', str(R), 'estimate')
    assert j['argv'][j['argv'].index('--choices') + 1] == ','.join(ALL11)

def test_the_reocr_stop_offers_the_cjk_packs_without_keep(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'jpn_vert', 'kor', 'chi_tra', 'chi_sim', 'mri', 'vie', 'fra', 'deu', 'spa'])
    (R / '_intake' / 'intake.json').write_text(json.dumps({'status': 'stopped', 'original': {'sha256': sha(pdf)},
                                                           'flags': [{'what': 'OCR layer: CJK missing', 'pages': [4]}],
                                                           'ocr_layer_test': {'cjk_on_images': {'pages': [4]}}}))
    q = LG.question(s, str(R))
    assert q['kind'] == 'reocr' and q['stopped'] and q['choices'][0][0] == LG.KEEP
    assert [c[0] for c in LG.ai_choices(q, str(R))] == CJK5

def test_a_cjk_questions_english_answer_is_read_as_none(tmp_path):
    R = lang_run(tmp_path, found='cjk', han_only=True, evidence={'scan_pages': [{'page': 6, 'script': 'Han'}]})
    pdf = scan_pdf(tmp_path / 'b.pdf', 10)
    for code in ('eng', 'mri+eng', 'vie+eng'):
        rp = tmp_path / 'reply.txt'; rp.write_text(json.dumps({'lang': code, 'reason': 'Mostly English pages.'}))
        assert SOL.main([R, '--pdf', str(pdf), '--kind', 'first', '--choices', ','.join(ALL11), '--reply', str(rp)]) == 0
        d = OL.saved(R)
        assert d['lang'] is None and f'not one of those offered here ({code})' in d['note']
        assert d['choices'] == CJK5 and d['scope'] == 'cjk' and d['prompt_file'] == OL.PROMPT_CJK
        assert d['prompt_sha256'] == OL.prompt_sha(open(OL.prompt_path(HERE, OL.PROMPT_CJK), encoding='utf-8').read())

def test_another_scripts_question_keeps_every_language(tmp_path):
    R = lang_run(tmp_path, found='other', han_only=False, evidence={'scan_pages': [{'page': 6, 'script': 'Arabic'}]})
    pdf = scan_pdf(tmp_path / 'b.pdf', 10)
    rp = tmp_path / 'reply.txt'; rp.write_text('{"lang": "vie+eng", "reason": "Tone marks on most words."}')
    assert SOL.main([R, '--pdf', str(pdf), '--kind', 'first', '--choices', ','.join(ALL11), '--reply', str(rp)]) == 0
    d = OL.saved(R)
    assert d['lang'] == 'vie+eng' and d['choices'] == ALL11 and d['scope'] == 'all' and d['prompt_file'] == OL.PROMPT_FILE
    s_ = OL.summary(d); assert s_['prompt_file'] == OL.PROMPT_FILE and s_['prompt_sha256'] == d['prompt_sha256'] and s_['scope'] == 'all'

def test_the_cjk_prompt_lists_only_its_packs_and_keeps_the_null_rule():
    tpl = open(OL.prompt_path(HERE, OL.PROMPT_CJK), encoding='utf-8').read()
    assert 'null if' in tpl and 'NO East Asian characters' in tpl and '{CHOICES}' in tpl
    txt = OL.prompt_text(tpl, [(c, dict(BK.OCR_CHOICES)[c]) for c in CJK5])
    assert '"eng"' not in txt and '"mri+eng"' not in txt and all(f'"{c}"' in txt for c in CJK5)
    assert 'Latin-script' not in tpl and 'kahakō' not in tpl                              # the Latin-script rule is the other prompt's
