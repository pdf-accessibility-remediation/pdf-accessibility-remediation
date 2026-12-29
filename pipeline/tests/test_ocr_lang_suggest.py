"""test_ocr_lang_suggest.py: "Suggest language with AI" (#211 (Intake: suggest OCR language with a small vision-AI check when
local detection cannot tell Chinese from Japanese)): the pages sent, the reply's reading, the estimate and the Spend gate, the
money counted, and the run page's words before and after an answer. No network, no OCRmyPDF or Tesseract: every request
here is a fake, every reply is saved text.

    python -m pytest tests/test_ocr_lang_suggest.py -q
"""

import os, sys, json, hashlib
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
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
            font = p.make_indirect(
                pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)
            )
            for i in text_pages:
                pg = p.pages[i - 1]
                if '/Font' not in pg.Resources:
                    pg.Resources.Font = pikepdf.Dictionary()
                pg.Resources.Font.F1 = font
                pg.contents_add(p.make_stream(b'BT /F1 12 Tf 72 72 Td (Some text) Tj ET'))
            p.save(path)
    return path


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


@pytest.fixture(autouse=True)
def _no_search(monkeypatch):
    """The CJK page search probes with Tesseract: off here, on in the search tests below (a mocked probe)."""
    monkeypatch.setenv('OCR_LANG_SEARCH', 'off')


# ------------------------------------------------------------------ which pages
def test_four_flagged_pages_are_spread_evenly():
    assert OL.pick_pages([3, 5, 9, 12, 20, 31, 40], range(1, 50)) == [3, 9, 20, 40]


def test_fewer_flagged_pages_are_topped_up_from_the_interior():
    assert OL.pick_pages([20], range(1, 41)) == [4, 20, 21, 37]  # 3 pages trimmed at each end, the rest spread
    assert OL.pick_pages([], range(1, 41), skip=[4]) == [5, 16, 26, 37]  # a page known to hold no text is never picked
    assert OL.pick_pages([], [7, 8]) == [7, 8]  # fewer pages than four: all of them


def test_the_pages_of_each_question(tmp_path):
    R = tmp_path / 'r'
    I = R / '_intake'
    I.mkdir(parents=True)
    pdf = scan_pdf(tmp_path / 'b.pdf', 12, text_pages=(1, 2))
    (I / 'languages.json').write_text(
        json.dumps(
            {
                'evidence': {
                    'scan_pages': [
                        {'page': 5, 'script': 'HanT'},
                        {'page': 7, 'script': 'Latin'},
                        {'page': 9, 'script': None},
                        {'page': 10, 'script': 'Japanese'},
                    ]
                }
            }
        )
    )
    fl, sc, sk = OL.pages_for(str(R), 'first', str(pdf))
    assert fl == [5, 10] and sc == list(range(3, 13)) and sk == [9]
    assert OL.pick_pages(fl, sc, sk) == [5, 6, 8, 10]  # 9 read as no script: skipped
    (I / 'intake.json').write_text(
        json.dumps(
            {
                'status': 'stopped',
                'flags': [{'what': 'OCR language needed', 'pages': [4, 6, 8]}],
                'plan': {'ocr_pages': list(range(3, 13))},
                'ocr_layer_test': {'cjk_on_images': {'pages': [11]}},
                'triage': {'pages': {'ocr-layer': [10, 11, 12]}},
            }
        )
    )
    assert OL.pages_for(str(R), 'cjk', str(pdf)) == ([4, 6, 8], list(range(3, 13)), [])
    assert OL.pages_for(str(R), 'reocr', str(pdf)) == ([11], [10, 11, 12], [])


def test_the_images_are_150_dpi_capped_and_the_same_each_time(tmp_path):
    pdf = scan_pdf(tmp_path / 'b.pdf', 3)
    a = OL.render(str(pdf), [1, 3], str(tmp_path / 'r' / '_intake' / OL.PAGES_DIR))
    assert [x['page'] for x in a] == [1, 3] and a[0]['file'] == os.path.join('_intake', OL.PAGES_DIR, 'p1.jpg')
    assert (a[0]['width'], a[0]['height']) == (
        1158,
        1500,
    )  # 8.5 x 11 in at 150 DPI is 1275 x 1650: scaled to 1,500 px high
    b = OL.render(str(pdf), [1, 3], str(tmp_path / 'r' / '_intake' / OL.PAGES_DIR))
    assert [x['sha256'] for x in a] == [x['sha256'] for x in b]  # the fingerprint covers these: stable


# ------------------------------------------------------------------ the reply
ALLOWED = ['chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng']


@pytest.mark.parametrize(
    'text,lang,note',
    [
        ('{"lang": "jpn+eng", "reason": "Kana on every page."}', 'jpn+eng', None),
        ('```json\n{"lang": "kor+eng", "reason": "Hangul."}\n```', 'kor+eng', None),
        ('{"lang": null, "reason": "Both Chinese and Japanese entries appear."}', None, None),
        ('{"lang": "chi+eng", "reason": "x"}', None, 'not one of those offered'),  # an unknown code
        (
            '{"lang": "vie+eng", "reason": "x"}',
            None,
            'not one of those offered',
        ),  # a real code, not offered (not installed)
        ('The pages are Japanese.', None, 'not in the form asked for'),
        ('', None, 'empty reply'),
        ("I can't help identify text from these pages; they may be copyrighted.", None, 'declined'),
    ],
)
def test_the_reply_is_one_offered_code_or_none(text, lang, note):
    r = OL.parse(text, ALLOWED)
    assert r['lang'] == lang and ((note is None and r['note'] is None) or note in (r['note'] or ''))


def test_the_prompt_lists_the_languages_offered():
    t = OL.prompt_text(
        open(OL.prompt_path(HERE), encoding='utf-8').read(), [('jpn+eng', 'Japanese and English'), ('eng', 'English')]
    )
    assert (
        '- "jpn+eng": Japanese and English\n- "eng": English' in t
        and '{CHOICES}' not in t
        and 'data_collection' not in t
    )


# ------------------------------------------------------------------ the script
def first_run(tmp_path):
    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    pdf = scan_pdf(tmp_path / 'b.pdf', 10)
    (R / '_intake' / 'languages.json').write_text(
        json.dumps({'needs_ocr': True, 'han_only': True, 'evidence': {'scan_pages': [{'page': 6, 'script': 'Han'}]}})
    )
    return R, pdf


def fake_openrouter(monkeypatch, price=(3e-6, 15e-6), credit=10.0):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-key')

    def get(url, key=None):
        if url.endswith('/models'):
            return {
                'data': [
                    {
                        'id': m,
                        'architecture': {'input_modalities': ['text', 'image']},
                        'pricing': {'prompt': str(price[0]), 'completion': str(price[1])},
                    }
                    for m in (MODEL, BEFORE)
                ]
            }
        return {'data': {'limit_remaining': credit}}

    monkeypatch.setattr(SOL, 'get', get)


def test_a_dry_run_saves_the_estimate_and_sends_nothing(tmp_path, monkeypatch):
    R, pdf = first_run(tmp_path)
    fake_openrouter(monkeypatch)
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-key')
    monkeypatch.setattr(SOL.aisend, 'openrouter', lambda *a: pytest.fail('a dry run never sends'))
    assert (
        SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng,chi_tra+eng', '--dry-run'])
        == 0
    )
    e = json.load(open(R / '_intake' / OL.ESTIMATE))
    assert (
        e['pages'] == [4, 5, 6, 7] and e['model'] == MODEL and e['choices'] == ['jpn+eng', 'chi_tra+eng']
    )  # a Han question: CJK only
    assert e['scope'] == 'cjk' and e['prompt_file'] == OL.PROMPT_CJK
    assert (
        0 < e['worst_case_usd'] < OL.DEFAULT_MAX_USD
        and e['cap_usd'] == OL.DEFAULT_MAX_USD
        and e['credit_available_usd'] == 10.0
    )
    assert e['plan_sha256'] == OL.plan_sha(e) and not (R / '_intake' / OL.SAVED).exists()


def test_the_request_denies_data_collection_and_its_answer_is_kept(tmp_path, monkeypatch):
    R, pdf = first_run(tmp_path)
    fake_openrouter(monkeypatch)
    sent = []
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-test')
    monkeypatch.setenv('AUTO', '1')

    def openrouter(key, timeout):
        def send(body):
            sent.append(body)
            return {
                'resp': {
                    'choices': [
                        {
                            'finish_reason': 'stop',
                            'message': {
                                'content': '{"lang": "jpn+eng", "reason": "Kanji glossary with Hepburn romanization."}'
                            },
                        }
                    ],
                    'usage': {'cost': 0.0161, 'prompt_tokens': 9000, 'completion_tokens': 90},
                },
                'seconds': 4.6,
            }

        return send

    monkeypatch.setattr(SOL.aisend, 'openrouter', openrouter)
    assert SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng,chi_tra+eng']) == 0
    b = sent[0]
    assert (
        len(sent) == 1
        and b['provider'] == {'data_collection': 'deny'}
        and 'temperature' not in b
        and b['model'] == MODEL
    )
    assert sum(1 for c in b['messages'][0]['content'] if c['type'] == 'image_url') == 4
    d = OL.saved(str(R))
    assert (
        d['lang'] == 'jpn+eng'
        and d['cost_usd'] == 0.0161
        and d['pdf_sha256'] == sha(pdf)
        and d['data_collection'] == 'deny'
    )
    assert OL.current(str(R), sha(pdf)) == d and OL.current(str(R), 'other') is None
    assert costs.book_spent(str(R)) == 0.0161 and costs.ocr_lang_paid(str(R)) == 0.0161


def test_a_changed_plan_is_refused_before_any_request(tmp_path, monkeypatch):
    R, pdf = first_run(tmp_path)
    fake_openrouter(monkeypatch)
    monkeypatch.setattr(SOL.aisend, 'openrouter', lambda *a: pytest.fail('never sent'))
    with pytest.raises(SystemExit, match='changed since the estimate'):
        SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng', '--plan', 'x' * 64])


def test_a_code_the_app_does_not_offer_is_refused(tmp_path):
    R, pdf = first_run(tmp_path)
    with pytest.raises(SystemExit, match='not an OCR language'):
        SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,klingon'])


def test_a_saved_reply_costs_nothing_and_a_bad_one_is_none(tmp_path):
    R, pdf = first_run(tmp_path)
    rp = tmp_path / 'reply.txt'
    rp.write_text('{"lang": "kor+eng", "reason": "Hangul."}')  # Korean is not offered by this question
    assert SOL.main([str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng', '--reply', str(rp)]) == 0
    d = OL.saved(str(R))
    assert d['lang'] is None and 'not one of those offered' in d['note'] and d['cost_usd'] == 0


# ------------------------------------------------------------------ the estimate and the money
def estimate_file(
    R, worst=0.05, model=MODEL, credit=12.0, pdf_sha='a' * 64, kind='first', choices=('eng', 'jpn+eng'), **kw
):
    (R / '_intake').mkdir(parents=True, exist_ok=True)
    e = {
        'schema': 'ocr-lang-estimate/1',
        'pdf_sha256': pdf_sha,
        'kind': kind,
        'pages': [3, 6, 9, 12],
        'images': [{'sha256': 'i'}] * 4,
        'model': model,
        'prompt_sha256': SP.current_ocr_lang(str(R), kind)[1],
        'choices': list(choices),
        'max_tokens': 2048,
        'input_est': 9000,
        'plan_sha256': 'p' * 64,
        'price_per_million': [3.0, 15.0],
        'worst_case_usd': worst,
        'cap_usd': 0.10,
        **kw,
    }
    if credit is not None:
        e['credit_available_usd'] = credit
    (R / '_intake' / OL.ESTIMATE).write_text(json.dumps(e))
    return e


def test_the_estimate_has_the_shape_the_pages_read(tmp_path):
    R = tmp_path / 'r'
    estimate_file(R)
    e = costs.estimate(str(R), 'ocr_lang')
    assert (
        e['kind'] == 'ocr_lang'
        and e['ceiling_usd'] == 0.05
        and e['pages'] == [3, 6, 9, 12]
        and e['blocked'] is None
        and e['requests'] == 1
    )
    assert e['bounds'] == {
        'OCR_LANG_MAX_USD': 0.06,
        'BOOK_MAX_USD': 0.06,
    }  # rounded up, as the other steps' bounds and e['limits']['per_call_usd'] == 0.10
    fp = e['fingerprint']
    estimate_file(R, credit=99.0)
    assert costs.estimate(str(R), 'ocr_lang')['fingerprint'] == fp  # the credit isn't covered
    estimate_file(R, plan_sha256='q' * 64)
    assert costs.estimate(str(R), 'ocr_lang')['fingerprint'] != fp  # what is sent is


@pytest.mark.parametrize(
    'kw,code',
    [
        ({'worst': 0.11}, 'per_call'),
        ({'credit': 0.01}, 'credit'),
        ({'credit': None}, 'no_credit'),
        ({'model': 'google/gemini-3.8-flash'}, 'model'),
    ],
)
def test_the_estimate_is_blocked_by_its_cap_the_limits_and_the_credit(tmp_path, kw, code):
    R = tmp_path / 'r'
    estimate_file(R, **kw)
    assert costs.estimate(str(R), 'ocr_lang')['blocked']['code'] == code


def test_the_check_counts_toward_the_pdf_and_the_cost_after(tmp_path):
    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps(
            {'outcome': 'done', 'lang': 'jpn+eng', 'cost_usd': 0.016, 'earlier_cost_usd': 0.004, 'worst_usd': 0.01}
        )
    )
    (R / 'run.json').write_text(json.dumps({'model': MODEL, 'usage': {'cost_usd': 0.5}}))
    assert costs.book_spent(str(R)) == 0.53
    a = costs.actual(str(R))
    assert a['usd'] == 0.53 and a['ocr_lang_usd'] == 0.03 and a['calls'] == 2
    (R / 'record.json').write_text(
        json.dumps(
            {
                'run': {'model': MODEL, 'usage': {'cost_usd': 0.5}},
                'cost_total_usd': 0.53,
                'ocr_lang_ai': {'cost_usd': 0.016, 'earlier_cost_usd': 0.004, 'worst_usd': 0.01},
            }
        )
    )
    a = costs.actual(str(R))
    assert a['usd'] == 0.53 and a['ocr_lang_usd'] == 0.03


# ------------------------------------------------------------------ the run page and the Spend
def waiting_first(setup, monkeypatch, key=True, test_reply=False):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: CJK)
    s = settings(setup)
    s['ai_key_set'] = key
    if test_reply:
        d = setup / 'replies'
        d.mkdir(exist_ok=True)
        s['test_reply_dir'] = str(d)
    R = setup / 'runs' / 'bk' / 'r1'
    (R / '_intake').mkdir(parents=True)
    pdf = scan_pdf(setup / 'uploads' / 'bk.pdf', 10)
    j = jobs.create(
        s['jobs'],
        'estimate',
        'bk/r1',
        [sys.executable, 'run_api.sh', str(pdf), 'bk', 'r1'],
        {},
        R=str(R),
        book_sha=sha(pdf),
    )
    jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    (R / '_intake' / 'languages.json').write_text(
        json.dumps(
            {
                'needs_ocr': True,
                'pages_to_ocr': 10,
                'ask': True,
                'found': 'cjk',
                'suggestion': None,
                'han_only': True,
                'evidence': {'text_layer': {'han': 50}, 'scan_pages': [{'page': 6, 'script': 'Han'}]},
            }
        )
    )
    return s, R, pdf


def test_the_offer_points_to_the_button_and_needs_a_key(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['ai'] == {'state': 'offer', 'estimate': None, 'sampled': [], 'failed': False} and q['suggested'] is None
    assert any('select "Suggest language with AI" to check sample pages' in t for t in q['evidence'])
    assert not any("isn't chosen for you" in t for t in q['evidence'])
    assert any('(used in Chinese, and as kanji in Japanese and hanja in Korean)' in t for t in q['evidence'])
    s['ai_key_set'] = False
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['ai']['state'] == 'no_key' and 'no AI key is set' in q['ai']['words']
    assert any("so the language isn't chosen for you" in t for t in q['evidence'])  # today's wording, unchanged


def test_an_answer_is_preselected_with_its_reason(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps(
            {
                'outcome': 'done',
                'pdf_sha256': sha(pdf),
                'lang': 'jpn+eng',
                'pages': [3, 6, 8],
                'reason': 'Kanji terms with Hepburn romanization such as waka.',
                'cost_usd': 0.016,
            }
        )
    )
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] == 'jpn+eng' and q['ai']['state'] == 'suggested'
    assert (
        q['ai']['words'] == 'Suggested by AI from pages 3, 6 and 8: Kanji terms with Hepburn romanization such as waka.'
    )
    assert not any("isn't chosen" in t or 'Suggest language with AI' in t for t in q['evidence'])
    with pytest.raises(ValueError, match='already checked'):
        LG.start_ai(s, 'bk/r1', str(R), 'estimate')


def test_a_null_answer_leaves_the_list_unselected_and_says_why(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps(
            {
                'outcome': 'done',
                'pdf_sha256': sha(pdf),
                'lang': None,
                'pages': [4, 6],
                'reason': 'Both Japanese and Chinese place names appear in the glossary.',
                'cost_usd': 0.016,
            }
        )
    )
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] is None and q['ai']['words'] == (
        "The AI check couldn't pick one language from pages 4 and 6: Both Japanese and Chinese "
        'place names appear in the glossary. Choose the main language below.'
    )


NO_ANSWER_CASES = [  # Patrick, 2026-12-05: which kind of no answer, through parse() and the run page's words
    (
        "I can't help with transcribing this copyrighted material.",
        'stop',
        'declined',
        'The AI declined to answer for pages 4 and 6. This can happen when a page looks like copyrighted text. Nothing is selected. '
        'Choose the main language below.',
    ),
    (
        '',
        'content_filter',
        'declined',
        'The AI declined to answer for pages 4 and 6. This can happen when a page looks like copyrighted text. Nothing is selected. '
        'Choose the main language below.',
    ),
    (
        '',
        'stop',
        'empty',
        'The AI check returned no answer for pages 4 and 6. Nothing is selected. Choose the main language below.',
    ),
    (
        '{"lang": "jpn+eng", "reason": ',
        'stop',
        'unreadable',
        "The AI check's answer for pages 4 and 6 couldn't be read. Nothing is selected. Choose the main language below.",
    ),
]


@pytest.mark.parametrize('text,finish,kind,words', NO_ANSWER_CASES)
def test_a_reply_with_no_answer_says_which_kind(setup, monkeypatch, text, finish, kind, words):
    r = OL.parse(text, ['chi_tra+eng', 'jpn+eng'], finish)
    assert r['lang'] is None and r['no_answer'] == kind and OL.summary(r)['no_answer'] == kind
    assert r.get('raw_head', '') == text[: OL.RAW_KEPT] and OL.summary(r).get('raw_head') == (
        text[: OL.RAW_KEPT] or None
    )
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps({'outcome': 'done', 'pdf_sha256': sha(pdf), 'pages': [4, 6], 'cost_usd': 0.01, **r})
    )
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] is None and q['ai']['state'] == 'none' and q['ai']['words'] == words
    assert not text.strip() or text[:20] not in q['ai']['words']  # the raw reply stays in the record only


def test_a_long_refusal_keeps_only_its_start():
    r = OL.parse("I can't transcribe these pages. " + 'x' * 900, ['jpn+eng'])
    assert r['no_answer'] == 'declined' and len(r['raw_head']) == OL.RAW_KEPT


def test_a_null_answer_whose_reason_mentions_copyright_is_not_a_refusal():
    r = OL.parse('{"lang": null, "reason": "A copyrighted glossary mixing Chinese and Japanese."}', ['jpn+eng'])
    assert r['lang'] is None and r['note'] is None and 'no_answer' not in r


def test_valid_json_wins_over_content_filter_and_bare_copyright_is_unreadable():
    """review 10 F9: parse reads a valid JSON answer before checking finish == 'content_filter'; an unreadable reply
    mentioning a bare 'copyright' (e.g. a copyright page) is 'unreadable', not 'declined'."""
    r = OL.parse('{"lang": "jpn+eng", "reason": "Hiragana on page 4."}', ['jpn+eng'], finish='content_filter')
    assert r['lang'] == 'jpn+eng' and r['note'] is None and 'no_answer' not in r
    r2 = OL.parse('This looks like a copyright page in English.', ['jpn+eng'], finish='stop')
    assert r2['lang'] is None and r2['no_answer'] == 'unreadable'


def test_the_script_passes_the_finish_reason(tmp_path):
    import suggest_ocr_lang as SO

    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    p = {
        'choices': ['jpn+eng'],
        'pdf_sha256': 'a' * 64,
        'kind': 'reocr',
        'pages': [2],
        'model': MODEL,
        'prompt_file': 'x',
        'prompt_sha256': 'y',
        'plan_sha256': 'z',
    }
    d = SO.answered(str(R), p, '', 0.01, 0.0, None, 'done', 'content_filter')
    assert d['no_answer'] == 'declined' and OL.saved(str(R))['no_answer'] == 'declined'


@pytest.mark.parametrize(
    'named,words',
    [
        ('vie+eng', 'it named Vietnamese and English, which is not one of the languages offered for this question'),
        ('zh-Hant', 'it named a language that is not one of those offered for this question'),
    ],
)
def test_a_language_not_offered_is_named_never_coded(setup, monkeypatch, named, words):
    """Review 06 M1: parse()'s note keeps the code for the record; the page shows a language name or plain words."""
    s, R, pdf = waiting_first(setup, monkeypatch)
    r = OL.parse(json.dumps({'lang': named, 'reason': 'Han characters.'}), ['chi_tra+eng', 'jpn+eng'])
    assert r['lang'] is None and r['named'] == named and f'({named})' in r['note'] and OL.summary(r)['named'] == named
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps({'outcome': 'done', 'pdf_sha256': sha(pdf), 'pages': [4, 6], 'cost_usd': 0.016, **r})
    )
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['ai']['state'] == 'none' and words in q['ai']['words'] and named not in q['ai']['words']
    old = {k: v for k, v in r.items() if k != 'named'}  # a record saved before 'named' existed
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps({'outcome': 'done', 'pdf_sha256': sha(pdf), 'pages': [4, 6], 'cost_usd': 0.016, **old})
    )
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert named not in q['ai']['words'] and 'not one of those offered for this question' in q['ai']['words']


def test_a_stale_answer_is_never_shown(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps(
            {
                'outcome': 'done',
                'pdf_sha256': 'b' * 64,
                'lang': 'jpn+eng',
                'pages': [3],
                'reason': 'x',
                'cost_usd': 0.01,
            }
        )
    )
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] is None and q['ai']['state'] == 'offer'


def test_the_estimate_job_is_free_and_the_spend_is_gated(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    j = LG.start_ai(s, 'bk/r1', str(R), 'estimate')
    assert (
        j['kind'] == 'ocr-lang-estimate'
        and not j['paid']
        and 'AUTO' not in j['env_set']
        and j['argv'][1:3] == ['suggest_ocr_lang.py', str(R)]
    )
    assert (
        j['argv'][-1] == '--dry-run'
        and j['argv'][j['argv'].index('--choices') + 1] == 'chi_tra+eng,chi_sim+eng,jpn+eng,kor+eng'
    )  # Han: CJK only
    jobs.update(s['jobs'], j['id'], status='done')
    assert LG.question(s, str(R))['kind'] == 'first'  # the estimate job never answers the language question
    e = estimate_file(R, pdf_sha=sha(pdf), choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'))
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    est = q['ai']['estimate']
    assert est['pages'] == [3, 6, 9, 12] and est['ceiling_usd'] == 0.05 and est['blocked'] is None
    with pytest.raises(ValueError, match='changed since it was shown'):
        LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': 'nope'})
    j = LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': est['fingerprint']})
    assert (
        j['kind'] == 'ocr-lang'
        and j['paid']
        and j['env_set'] == {'AUTO': '1', 'OCR_LANG_MAX_USD': '0.06', 'BOOK_MAX_USD': '0.06'}
    )
    assert (
        j['argv'][j['argv'].index('--plan') + 1] == e['plan_sha256']
        and j['argv'][j['argv'].index('--model') + 1] == MODEL
    )
    assert RN.heading(j) == 'Processing: AI Language Check'


def test_a_stale_or_other_questions_estimate_is_refused(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    e = costs.estimate(str(R / '_'), 'ocr_lang')  # (none yet)
    assert e is None
    estimate_file(
        R, pdf_sha='b' * 64, choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng')
    )  # made for another PDF
    assert LG.ai_view(s, str(R), LG.question(s, str(R)))['ai']['estimate'] is None
    fp = costs.estimate(str(R), 'ocr_lang')['fingerprint']
    with pytest.raises(ValueError, match='out of date'):
        LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fp})


BEFORE = 'anthropic/claude-sonnet-5.5'  # the default until 2026-12-24 (#227)


def test_an_estimate_made_before_the_switch_is_not_shown_or_sent(setup, monkeypatch):
    monkeypatch.delenv('OCR_LANG_AI_MODEL', raising=False)
    s, R, pdf = waiting_first(setup, monkeypatch)
    cjk = ('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng')
    assert MODEL == SP.current_ocr_lang(str(R), 'first')[0] == 'anthropic/claude-sonnet-5.6'
    estimate_file(R, model=BEFORE, pdf_sha=sha(pdf), choices=cjk)
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['ai']['state'] == 'offer' and q['ai']['estimate'] is None  # the button again, for a new estimate
    n = len(jobs.all_jobs(s['jobs']))
    fp = costs.estimate(str(R), 'ocr_lang')['fingerprint']
    with pytest.raises(ValueError, match='out of date'):
        LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fp})  # a page left open
    assert len(jobs.all_jobs(s['jobs'])) == n
    estimate_file(R, pdf_sha=sha(pdf), choices=cjk)
    assert LG.ai_view(s, str(R), LG.question(s, str(R)))['ai']['estimate']['pages'] == [3, 6, 9, 12]
    monkeypatch.setenv('OCR_LANG_AI_MODEL', BEFORE)  # the setting still wins, for the page too
    assert LG.ai_view(s, str(R), LG.question(s, str(R)))['ai']['estimate'] is None


def test_a_plan_made_before_the_switch_is_refused_before_any_request(tmp_path, monkeypatch):
    monkeypatch.delenv('OCR_LANG_AI_MODEL', raising=False)
    monkeypatch.setenv('AUTO', '1')
    R, pdf = first_run(tmp_path)
    fake_openrouter(monkeypatch)
    monkeypatch.setattr(SOL.aisend, 'openrouter', lambda *a: pytest.fail('never sent'))
    a = [str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'jpn+eng,chi_tra+eng']
    assert SOL.main(a + ['--dry-run', '--model', BEFORE]) == 0
    e = json.load(open(R / '_intake' / OL.ESTIMATE))
    assert e['model'] == BEFORE
    assert OL.plan_sha({**e, 'model': MODEL}) != e['plan_sha256']  # the model alone changes it
    with pytest.raises(SystemExit, match='changed since the estimate'):
        SOL.main(a + ['--plan', e['plan_sha256']])
    assert not (R / '_intake' / OL.SAVED).exists()


def test_an_answer_from_before_the_switch_is_kept_and_names_its_model(setup, monkeypatch):
    monkeypatch.delenv('OCR_LANG_AI_MODEL', raising=False)
    s, R, pdf = waiting_first(setup, monkeypatch)
    f = R / '_intake' / OL.SAVED
    f.write_text(
        json.dumps(
            {
                'outcome': 'done',
                'pdf_sha256': sha(pdf),
                'lang': 'jpn+eng',
                'pages': [3, 6],
                'reason': 'Kana.',
                'model': BEFORE,
                'cost_usd': 0.016,
            }
        )
    )
    was = f.read_bytes()
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] == 'jpn+eng' and q['ai']['state'] == 'suggested'
    for step in ('estimate', 'spend'):
        with pytest.raises(ValueError, match='already checked'):
            LG.start_ai(s, 'bk/r1', str(R), step, {'fingerprint': 'x'})
    assert (
        f.read_bytes() == was and OL.summary(OL.saved(str(R)))['model'] == BEFORE
    )  # record.json's ocr_lang_ai (report.py)


def test_test_mode_uses_the_saved_reply(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch, test_reply=True)
    est = estimate_file(R, pdf_sha=sha(pdf), choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'), credit=None)
    fp = costs.estimate(str(R), 'ocr_lang')['fingerprint']
    with pytest.raises(ValueError, match='no saved test reply'):
        LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fp})
    (setup / 'replies' / 'ocr_lang.txt').write_text('{"lang": "jpn+eng", "reason": "x"}')
    j = LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fp})
    assert (
        j['env_set'] == {}
        and j['argv'][-2:] == ['--reply', str(setup / 'replies' / 'ocr_lang.txt')]
        and '--plan' in j['argv']
    )


def test_only_the_spend_makes_a_paid_job(setup):
    s = settings(setup)
    assert 'ocr-lang' in jobs.PAID_KINDS and 'ocr-lang-estimate' not in jobs.PAID_KINDS
    with pytest.raises(ValueError):
        jobs.create(s['jobs'], 'ocr-lang-estimate', 'bk/r1', ['true'], {}, paid=True)
    with pytest.raises(ValueError):
        jobs.create(
            s['jobs'], 'ocr-lang', 'bk/r1', ['true'], {'AUTO': '1'}, env_set={'AUTO': '1'}, paid=True
        )  # no fingerprint
    with pytest.raises(ValueError):
        jobs.create(s['jobs'], 'ocr-lang-estimate', 'bk/r1', ['true'], {'AUTO': '1'}, env_set={'AUTO': '1'})


def test_a_batch_pdf_is_never_offered_the_check(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: CJK)
    s = settings(setup)
    s['ai_key_set'] = True
    R = setup / 'runs' / 'batches' / 'b1' / 'x'
    R.mkdir(parents=True)
    with pytest.raises(ValueError, match='single run'):
        LG.start_ai(s, 'batches/b1/x', str(R), 'estimate')


def test_the_cjk_stop_offers_only_its_languages(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    (R / '_intake' / 'intake.json').write_text(
        json.dumps(
            {
                'status': 'stopped',
                'original': {'sha256': sha(pdf)},
                'flags': [{'what': 'OCR language needed', 'pages': [4, 6]}],
                'plan': {'ocr_pages': list(range(1, 11))},
            }
        )
    )
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert (
        q['kind'] == 'cjk'
        and q['ai']['state'] == 'offer'
        and any('Suggest language with AI' in t for t in q['evidence'])
    )
    j = LG.start_ai(s, 'bk/r1', str(R), 'estimate')
    assert (
        j['argv'][j['argv'].index('--choices') + 1] == 'chi_tra+eng,chi_sim+eng,jpn+eng,kor+eng'
        and j['argv'][j['argv'].index('--kind') + 1] == 'cjk'
    )


# ------------------------------------------------------------------ the split by question (handoff 05): CJK questions offer the CJK packs only
ALL11 = [
    'eng',
    'chi_tra+eng',
    'chi_sim+eng',
    'jpn+eng',
    'jpn_vert+jpn+eng',
    'kor+eng',
    'mri+eng',
    'vie+eng',
    'fra+eng',
    'deu+eng',
    'spa+eng',
]
CJK5 = ['chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'jpn_vert+jpn+eng', 'kor+eng']


def lang_run(tmp_path, **lj):
    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    (R / '_intake' / 'languages.json').write_text(
        json.dumps({'needs_ocr': True, 'ask': True, 'suggestion': None, **lj})
    )
    return str(R)


@pytest.mark.parametrize(
    'kind,lj,want',
    [
        ('first', {'found': 'cjk', 'han_only': True}, 'cjk'),  # Han characters with no kana or Hangul
        ('first', {'found': 'mixed', 'han_only': False}, 'cjk'),  # kana and Hangul both
        ('first', {'found': 'other', 'han_only': False}, 'all'),  # another script (KTimes-1985-7-2: OSD read Arabic)
        ('first', {'found': 'unknown', 'han_only': False}, 'all'),  # no script told
        ('cjk', {}, 'cjk'),
        ('reocr', {}, 'cjk'),
    ],
)  # intake's CJK stop, CJK under an existing OCR layer
def test_each_question_gets_its_languages(tmp_path, kind, lj, want):
    R = lang_run(tmp_path, **lj)
    assert OL.scope(R, kind) == want and OL.prompt_file(want) == (OL.PROMPT_CJK if want == 'cjk' else OL.PROMPT_FILE)
    assert OL.offered(want, ALL11) == (CJK5 if want == 'cjk' else ALL11)


def test_the_app_narrows_only_the_ais_languages(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    monkeypatch.setattr(
        BK,
        'installed_langs',
        lambda s: ['eng', 'jpn', 'jpn_vert', 'kor', 'chi_tra', 'chi_sim', 'mri', 'vie', 'fra', 'deu', 'spa'],
    )
    q = LG.question(s, str(R))
    assert [c[0] for c in q['choices']] == ALL11  # the person's list is unchanged
    assert [c[0] for c in LG.ai_choices(q, str(R))] == CJK5
    lj = json.loads((R / '_intake' / 'languages.json').read_text())
    lj.update(found='other', han_only=False)
    (R / '_intake' / 'languages.json').write_text(json.dumps(lj))
    assert [c[0] for c in LG.ai_choices(LG.question(s, str(R)), str(R))] == ALL11
    j = LG.start_ai(s, 'bk/r1', str(R), 'estimate')
    assert j['argv'][j['argv'].index('--choices') + 1] == ','.join(ALL11)


def test_the_reocr_stop_offers_the_cjk_packs_without_keep(setup, monkeypatch):
    s, R, pdf = waiting_first(setup, monkeypatch)
    monkeypatch.setattr(
        BK,
        'installed_langs',
        lambda s: ['eng', 'jpn', 'jpn_vert', 'kor', 'chi_tra', 'chi_sim', 'mri', 'vie', 'fra', 'deu', 'spa'],
    )
    (R / '_intake' / 'intake.json').write_text(
        json.dumps(
            {
                'status': 'stopped',
                'original': {'sha256': sha(pdf)},
                'flags': [{'what': 'OCR layer: CJK missing', 'pages': [4]}],
                'ocr_layer_test': {'cjk_on_images': {'pages': [4]}},
            }
        )
    )
    q = LG.question(s, str(R))
    assert q['kind'] == 'reocr' and q['stopped'] and q['choices'][0][0] == LG.KEEP
    assert [c[0] for c in LG.ai_choices(q, str(R))] == CJK5


def stop_with_script(R, pdf, script):
    (R / '_intake' / 'intake.json').write_text(
        json.dumps(
            {
                'status': 'stopped',
                'original': {'sha256': sha(pdf)},
                'flags': [{'what': 'OCR layer: CJK missing', 'pages': [4]}],
                'ocr_layer_test': {
                    'cjk_on_images': {
                        'pages': [4],
                        'cjk_characters': {'4': 40},
                        'cjk_distinct': {'4': 30},
                        **({'cjk_script': {'4': script}} if script else {}),
                    }
                },
            }
        )
    )


def ai_said(R, pdf, lang):
    (R / '_intake' / OL.SAVED).write_text(
        json.dumps(
            {
                'outcome': 'done',
                'pdf_sha256': sha(pdf),
                'lang': lang,
                'pages': [4],
                'reason': 'Vertical text with kana.',
                'cost_usd': 0.016,
            }
        )
    )


@pytest.mark.parametrize(
    'script,lang,chosen',
    [
        ('kana', 'jpn+eng', 'jpn+eng'),
        ('hangul', 'kor+eng', 'kor+eng'),  # agreement: preselected
        ('han', 'chi_tra+eng', 'chi_tra+eng'),
        ('han', 'jpn+eng', 'jpn+eng'),  # Han only: any Chinese or Japanese answer stands
        (None, 'chi_sim+eng', 'chi_sim+eng'),  # nothing recorded (an older intake): no contradiction
        ('kana', 'chi_tra+eng', None),
        ('hangul', 'jpn+eng', None),
        ('han', 'kor+eng', None),
    ],
)  # contradiction: nothing selected
def test_the_stop_preselects_the_ais_answer_unless_the_script_read_contradicts_it(
    setup, monkeypatch, script, lang, chosen
):
    """Patrick, 2026-12-04 (review 08 C3)."""
    s, R, pdf = waiting_first(setup, monkeypatch)
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'kor', 'chi_tra', 'chi_sim'])
    stop_with_script(R, pdf, script)
    ai_said(R, pdf, lang)
    q = LG.ai_view(s, str(R), LG.question(s, str(R)))
    assert q['suggested'] == chosen
    if chosen:
        assert q['ai']['state'] == 'suggested'
    else:
        assert q['ai']['state'] == 'contradicted' and q['ai']['words'].startswith('The AI suggested ')
        assert 'so nothing is selected. Choose the language below.' in q['ai']['words'] and 'page 4' in q['ai']['words']
    want = {
        'kana': 'Japanese kana were read on page 4.',
        'hangul': 'Korean Hangul letters were read on page 4.',
        'han': 'Only Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) were read on page 4, which can be Chinese or Japanese.',
    }
    assert (
        (want[script] in q['evidence']) if script else len(q['evidence']) == 2
    )  # review 08 C2: the script read, in words


def test_a_cjk_questions_english_answer_is_read_as_none(tmp_path):
    R = lang_run(tmp_path, found='cjk', han_only=True, evidence={'scan_pages': [{'page': 6, 'script': 'Han'}]})
    pdf = scan_pdf(tmp_path / 'b.pdf', 10)
    for code in ('eng', 'mri+eng', 'vie+eng'):
        rp = tmp_path / 'reply.txt'
        rp.write_text(json.dumps({'lang': code, 'reason': 'Mostly English pages.'}))
        assert (
            SOL.main([R, '--pdf', str(pdf), '--kind', 'first', '--choices', ','.join(ALL11), '--reply', str(rp)]) == 0
        )
        d = OL.saved(R)
        assert d['lang'] is None and f'not one of those offered here ({code})' in d['note']
        assert d['choices'] == CJK5 and d['scope'] == 'cjk' and d['prompt_file'] == OL.PROMPT_CJK
        assert d['prompt_sha256'] == OL.prompt_sha(open(OL.prompt_path(HERE, OL.PROMPT_CJK), encoding='utf-8').read())


def test_another_scripts_question_keeps_every_language(tmp_path):
    R = lang_run(tmp_path, found='other', han_only=False, evidence={'scan_pages': [{'page': 6, 'script': 'Arabic'}]})
    pdf = scan_pdf(tmp_path / 'b.pdf', 10)
    rp = tmp_path / 'reply.txt'
    rp.write_text('{"lang": "vie+eng", "reason": "Tone marks on most words."}')
    assert SOL.main([R, '--pdf', str(pdf), '--kind', 'first', '--choices', ','.join(ALL11), '--reply', str(rp)]) == 0
    d = OL.saved(R)
    assert (
        d['lang'] == 'vie+eng' and d['choices'] == ALL11 and d['scope'] == 'all' and d['prompt_file'] == OL.PROMPT_FILE
    )
    s_ = OL.summary(d)
    assert s_['prompt_file'] == OL.PROMPT_FILE and s_['prompt_sha256'] == d['prompt_sha256'] and s_['scope'] == 'all'


def test_the_cjk_prompt_lists_only_its_packs_and_keeps_the_null_rule():
    tpl = open(OL.prompt_path(HERE, OL.PROMPT_CJK), encoding='utf-8').read()
    assert 'null if' in tpl and 'NO East Asian characters' in tpl and '{CHOICES}' in tpl
    txt = OL.prompt_text(tpl, [(c, dict(BK.OCR_CHOICES)[c]) for c in CJK5])
    assert '"eng"' not in txt and '"mri+eng"' not in txt and all(f'"{c}"' in txt for c in CJK5)
    assert 'Latin-script' not in tpl and 'kahakō' not in tpl  # the Latin-script rule is the other prompt's


# ------------------------------------------------------------------ the CJK page search (review 06 M3), a mocked probe
def test_the_search_order_neighbours_then_the_tail_then_the_rest():
    order = OL.search_order([50], range(1, 101), skip=[49], done=[51, 98])
    assert order[:2] == [48, 52]  # ±1 then ±2 (49 skipped, 51 already probed)
    tail = order[2:11]
    assert set(tail) == set(range(91, 101)) - {98} and tail[0] == 95  # the last 10%, middle first
    assert sorted(order) == sorted(set(range(1, 101)) - {49, 50, 51, 98})  # every other page once
    assert order[11:13] == [25, 75]  # then the rest spread (50 is flagged)


def test_the_stop_probed_pages_are_rebuilt_from_intake_json():
    ps = list(range(3, 103))
    ij = {'plan': {'ocr_pages': ps}, 'cjk_probe': {'mode': 'until the first CJK page', 'pages_checked': 10}}
    sample = sorted({ps[int(k * 99 / 7)] for k in range(8)})
    assert sample[0] == 3 and OL.stop_probed(ij, 8) == sample + [4, 5]
    assert OL.stop_probed({'plan': {'ocr_pages': ps}, 'cjk_probe': {'mode': 'sample', 'pages_checked': 8}}, 8) == sample
    assert OL.stop_probed({'plan': {'ocr_pages': [5, 6, 7]}, 'cjk_probe': {'mode': 'all', 'pages_checked': 3}}, 8) == [
        5,
        6,
        7,
    ]
    assert OL.stop_probed({}, 8) == []
    import ast
    import intake  # one order: intake's stop calls the same function
    import pipesrc

    trees = [pipesrc.parsed(text) for text in pipesrc.under('intake.py', 'lib').values() if 'cjk_probe_todo' in text]
    calls = [
        n for tree in trees for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
    ]
    probes = [ast.unparse(n) for n in calls if n.func.attr == 'cjk_probe_todo']
    assert probes == ['ocrlang.cjk_probe_todo(ps, mode, PROBE_SAMPLE)'] and intake.PROBE_SAMPLE == 8


class Clock:
    def __init__(self, step):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def test_the_search_stops_at_enough_pages_or_either_cap(tmp_path):
    R = str(tmp_path / 'r')
    strong = {48, 52, 99}
    calls = []

    def probe(p):
        calls.append(p)
        return {'strong': p in strong, 'cn': 30 if p in strong else 0}

    d = OL.search(R, 'a' * 64, 'cjk', [50], range(1, 101), [], probe, clock=Clock(0.01))
    assert d['found'] == [48, 52, 99] and d['stopped'] == 'enough' and not d['reused'] and calls[:4] == [49, 51, 48, 52]
    os.remove(os.path.join(R, '_intake', OL.SEARCH))
    calls.clear()
    d = OL.search(
        R,
        'a' * 64,
        'cjk',
        [50],
        range(1, 101),
        [],
        lambda p: (calls.append(p), {'strong': False})[1],
        max_probes=5,
        clock=Clock(0.01),
    )
    assert len(calls) == 5 and d['stopped'] == 'probes' and d['found'] == []
    os.remove(os.path.join(R, '_intake', OL.SEARCH))
    calls.clear()
    d = OL.search(
        R,
        'a' * 64,
        'cjk',
        [50],
        range(1, 101),
        [],
        lambda p: (calls.append(p), {'strong': False})[1],
        max_seconds=90,
        clock=Clock(10),
    )
    assert d['stopped'] == 'seconds' and len(calls) == 8  # 10 s a probe: the ninth would start past 90 s


def test_the_search_is_reused_and_a_stale_one_ignored(tmp_path):
    R = str(tmp_path / 'r')
    calls = []

    def probe(p):
        calls.append(p)
        return {'strong': p in (6, 9, 12)}

    a = OL.search(R, 'a' * 64, 'cjk', [10], range(1, 31), [], probe)
    n = len(calls)
    b = OL.search(R, 'a' * 64, 'cjk', [10], range(1, 31), [], probe)  # a second estimate, the paid job
    assert b['reused'] and len(calls) == n and b['found'] == a['found']
    c = OL.search(R, 'b' * 64, 'cjk', [10], range(1, 31), [], probe)  # another PDF: probed again
    assert not c['reused'] and len(calls) > n
    d = OL.search(R, 'b' * 64, 'cjk', [10, 11], range(1, 31), [], probe)  # other flagged pages: probed again
    assert not d['reused']


def test_the_plan_takes_the_found_pages_and_its_hash_follows_them(tmp_path, monkeypatch):
    """suggest_ocr_lang.py plan(): a CJK question's pages and plan hash include the found pages; the status line names the search."""
    monkeypatch.delenv('OCR_LANG_SEARCH')
    R = tmp_path / 'r'
    I = R / '_intake'
    I.mkdir(parents=True)
    pdf = scan_pdf(tmp_path / 'b.pdf', 30)
    (I / 'intake.json').write_text(
        json.dumps(
            {
                'status': 'stopped',
                'flags': [{'what': 'OCR language needed', 'pages': [20]}],
                'plan': {'ocr_pages': list(range(1, 31))},
                'cjk_probe': {'mode': 'until the first CJK page', 'pages_checked': 9},
            }
        )
    )
    found = {'set': {19, 22, 28}}
    monkeypatch.setattr(
        SOL,
        'cjk_prober',
        lambda pdf_: (lambda p: {'strong': p in found['set']}, 'chi_tra+chi_sim+jpn+kor', lambda: None),
    )
    ch = [('chi_tra+eng', 'x'), ('jpn+eng', 'y')]
    p1, _ = SOL.plan(str(R), str(pdf), 'cjk', ch, 'm', 'T {CHOICES}', 'f.md', 'cjk')
    assert (
        p1['pages'] == [19, 20, 22, 28] and p1['cjk_search']['found'] == [19, 22, 28] and not p1['cjk_search']['reused']
    )
    sv = json.load(open(I / OL.SEARCH))
    assert 20 not in [x['page'] for x in sv['probed']] and sv['skipped_as_probed'] == 9
    assert not any(x['page'] in OL.stop_probed(json.load(open(I / 'intake.json')), 8) for x in sv['probed'])
    p2, _ = SOL.plan(str(R), str(pdf), 'cjk', ch, 'm', 'T {CHOICES}', 'f.md', 'cjk')
    assert p2['cjk_search']['reused'] and p2['plan_sha256'] == p1['plan_sha256']
    os.remove(I / OL.SEARCH)
    found['set'] = {18, 19, 21, 28}  # 21 is in the stop's sample: never probed again
    p3, _ = SOL.plan(str(R), str(pdf), 'cjk', ch, 'm', 'T {CHOICES}', 'f.md', 'cjk')
    assert p3['pages'] == [18, 19, 20, 28] and p3['plan_sha256'] != p1['plan_sha256']
    pa, _ = SOL.plan(str(R), str(pdf), 'cjk', ch, 'm', 'T {CHOICES}', 'f.md', 'all')  # not a CJK question: no search
    assert 'cjk_search' not in pa


def test_the_search_status_line_is_plain_words():
    from webapp import logs

    st = logs.steps('▶ cjk page search\n')
    assert logs.now_step('ocr-lang-estimate', st)['words'] == 'looking for pages with Chinese, Japanese or Korean text'


def test_no_search_without_the_cjk_packs(tmp_path, monkeypatch):
    monkeypatch.delenv('OCR_LANG_SEARCH')
    monkeypatch.setattr(SOL, 'cjk_prober', lambda pdf_: (None, 'Tesseract is not installed', None))
    assert SOL.find_cjk_pages(str(tmp_path), 'x.pdf', 'cjk', [3], [1, 2, 3, 4, 5], []) == {
        'found': [],
        'not_run': 'Tesseract is not installed',
    }
    assert (
        SOL.find_cjk_pages(str(tmp_path), 'x.pdf', 'cjk', [1, 2, 3, 4], [1, 2, 3, 4, 5], []) is None
    )  # four flagged: none needed
