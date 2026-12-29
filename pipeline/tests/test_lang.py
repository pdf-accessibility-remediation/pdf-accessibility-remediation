"""test_lang.py: "Language of the Scanned Pages" (#45 D4, part 1 of #37): intake.py's suggestion (suggest_language, the
--languages pass), the question and its plain-words evidence (webapp/lang.py), the answer for a single run and for a PDF in
a batch, and run_api.sh's ASK_LANG stop. No model.

    python -m pytest tests/test_lang.py -q
"""

import os, sys, json, shutil, subprocess, collections
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
import intake  # noqa: E402
from webapp import lang as LG, books as BK, newrun as NR, batches as BT, jobs  # noqa: E402
from test_webapp import setup, settings  # noqa: E402,F401
from test_webapp_home import pdf_bytes  # noqa: E402

C = collections.Counter


def pg(script, conf=10.0):
    return {'page': 1, 'script': script, 'orient_conf': conf, 'script_conf': 1.0}


@pytest.mark.parametrize(
    'sc,pages,viet,others,want,ask,found',
    [
        (C(latin=500), [], 0, None, 'eng', False, 'latin'),  # Latin script only: no question
        (C(), [pg('Latin')], 0, None, 'eng', False, 'latin'),
        (C(), [pg(None, None)], 0, None, 'eng', False, 'none'),  # no text found (a cover): no question
        (C(latin=500), [pg('Cyrillic', 1.21)], 0, None, 'eng', False, 'latin'),  # a picture read as "Cyrillic": no text
        (C(kana=40, han=200), [], 0, None, 'jpn+eng', True, 'cjk'),
        (C(), [pg('Japanese')], 0, None, 'jpn+eng', True, 'cjk'),
        (C(hangul=80), [], 0, None, 'kor+eng', True, 'cjk'),
        (C(), [pg('Korean', 12.76)], 0, None, 'kor+eng', True, 'cjk'),
        (C(han=300, latin=50), [], 0, None, None, True, 'cjk'),
        (C(), [pg('HanT')], 0, None, None, True, 'cjk'),  # never guessed
        (C(kana=5, hangul=5), [], 0, None, None, True, 'mixed'),
        (C(latin=900), [], 120, None, 'vie+eng', True, 'vietnamese'),
        (C(latin=900), [pg('Cyrillic')], 0, None, 'eng', True, 'other'),  # another script: asked, English preselected
        (C(), [pg(None)], 0, None, None, True, 'unknown'),  # text whose script couldn't be told: asked
        (C(latin=2000), [], 0, C(GREEK=60), 'eng', False, 'latin'),  # a math book's Greek letters (under 5%)
        (C(latin=500), [], 0, C(CYRILLIC=400), 'eng', True, 'other'),  # Russian text: asked
        (C(han=2, latin=500), [], 0, None, 'eng', False, 'latin'),  # a stray Chinese character
        (
            C(),
            [pg('Korean', 1.9), pg('Latin', 2.23)],
            0,
            None,
            'kor+eng',
            True,
            'cjk',
        ),  # R9: KTimes 1985 8 2, a low-resolution Korean scan
        (
            C(),
            [pg('Korean', 0.16), pg('Cyrillic', 3.4)],
            0,
            None,
            'eng',
            False,
            'none',
        ),  #   under 1.5 a CJK reading still counts as no text
        (C(), [pg('HanT', 2.0)], 0, None, None, True, 'cjk'),  #   and Han is never guessed
        (
            C(),
            [pg('Japanese', 2.0)],
            0,
            None,
            None,
            True,
            'cjk',
        ),  # 18-N2: a weak "Japanese" reading: Han, nothing preselected
        (C(), [pg('Japanese', 6.0)], 0, None, 'jpn+eng', True, 'cjk'),  #   a strong one still suggests Japanese
        (C(kana=40), [pg('Japanese', 2.0)], 0, None, 'jpn+eng', True, 'cjk'),
    ],
)  #   and kana in the text layer still does
def test_the_suggestion(sc, pages, viet, others, want, ask, found):
    r = intake.suggest_language(sc, viet, pages, others)
    assert (r['suggestion'], r['ask'], r['found']) == (want, ask, found)


def pgs(*spec):
    """Sampled pages from (script, count) pairs, numbered in order."""
    out = []
    for script, n in spec:
        out += [{'page': len(out) + i + 1, 'script': script, 'orient_conf': 10.0, 'script_conf': 1.0} for i in range(n)]
    return out


@pytest.mark.parametrize(
    'pages,want,ask,found,han_only,stray',
    [
        (
            pgs(('Latin', 11), ('Cyrillic', 1)),
            'eng',
            False,
            'latin',
            False,
            ['Cyrillic'],
        ),  # teika: one stray reading set aside
        (
            pgs(('HanT', 4), ('Korean', 1)),
            None,
            True,
            'cjk',
            True,
            ['hangul'],
        ),  # yao-intelligences: Han, nothing preselected
        (pgs(('HanS', 4), ('Japanese', 1)), None, True, 'cjk', True, ['kana']),  #   a stray kana reading the same
        (pgs(('Korean', 1), ('Latin', 1)), 'kor+eng', True, 'cjk', False, []),  # KTimes 1+1: still asked
        (pgs(('Latin', 2), ('HanT', 1), ('Cyrillic', 1)), None, True, 'cjk', True, []),  # majority under 4: unchanged
        (pgs(('Latin', 11), ('HanT', 1)), None, True, 'cjk', True, []),  # a lone CJK reading among Latin always counts
        (pgs(('Latin', 10), ('Cyrillic', 2)), None, True, 'other', False, []),  # two pages of the same script count
        (pgs(('Latin', 3), ('Cyrillic', 1)), None, True, 'other', False, []),  # a 3+1 split: unchanged
        (pgs(('HanT', 4), ('Cyrillic', 1)), None, True, 'cjk', True, []),
    ],
)  # a Han majority sets aside only kana/Hangul
def test_one_stray_reading_against_a_clear_majority(pages, want, ask, found, han_only, stray):
    """Review 06 M2: STRAY_MAJORITY_MIN. scan_scripts stays raw; stray_readings names the pages set aside."""
    r = intake.suggest_language(C(), 0, pages)
    assert (r['suggestion'], r['ask'], r['found'], r['han_only']) == (want, ask, found, han_only)
    assert [x['script'] for x in r['evidence']['stray_readings']] == stray
    assert sum(r['evidence']['scan_scripts'].values()) == len(pages)  # raw counts kept


def test_ipa_letters_are_latin():
    assert not intake.other_letters('ɛ ŋ ʔ ā ʻ') and intake.other_letters('Москва')['CYRILLIC'] == 6


def test_scan_sample_order_sizes_trim_and_spread():
    """#91: target = min(12, 5 + n // 25), front/back trim when pages remain to spare, midpoint fallback, 2x cap."""
    assert intake.scan_sample_order([]) == (0, 0, [])
    t, cap, order = intake.scan_sample_order([1, 2, 3])
    assert (t, cap, order) == (5, 3, [1, 2, 3])
    t, cap, order = intake.scan_sample_order(
        [1, 381, 382, 383, 384, 385, 386]
    )  # sojourners: cover & back skipped first
    assert (t, cap) == (5, 7) and order[:5] == [381, 382, 383, 384, 385] and set(order[5:]) == {1, 386}
    t, cap, order = intake.scan_sample_order(list(range(1, 55)))  # 54 scans: target 7, trim 3
    assert (t, cap) == (7, 14) and len(order) == 54 and len(set(order)) == 54
    assert all(4 <= p <= 51 for p in order[:7])  # first pass skips 1..3 and 52..54
    assert set(order[-6:]) == {1, 2, 3, 52, 53, 54}  # trimmed edges tried last
    assert order[7] > 15 and order[7] < 40  # midpoint fallback isn't clustered at start
    t, cap, order = intake.scan_sample_order(list(range(1, 501)))  # 500 scans: capped at 12 / 24 tries
    assert (t, cap) == (12, 24) and len(order) == 500 and len(set(order)) == 500


def test_scripts_seen_counts_only_readable_and_caps_picture_books(tmp_path, monkeypatch):
    """#91 + review 02 M1: picture/unreadable pages don't count toward the readable target and never feed osd/found_;
    all-picture books stop at max_tries (no Tesseract needed: CI-safe)."""
    monkeypatch.setattr(intake, 'render', lambda doc, idx, dpi, path: open(path, 'wb').close())
    monkeypatch.setenv(
        'TESSERACT_JOBS', '1'
    )  # the exact number of tries; several at once read ahead (test_tesseract_jobs.py)
    # 12 scanned pages: first pass has 2 unreadable noise hits (low-conf Japanese & Cyrillic) + 3 readable Latin,
    # fallback fills the remaining 2 readable Latin pages -> stops at 5 readable (7 tried total).
    noise = {
        5: {'script': 'Japanese', 'orient_conf': 0.5, 'script_conf': 0.1},  # under OSD_CJK_CONF (1.5)
        9: {'script': 'Cyrillic', 'orient_conf': 2.0, 'script_conf': 0.2},
    }  # under OSD_TEXT_CONF (4.0)
    called = []

    def fake_osd(img):
        p = int(os.path.basename(img).removeprefix('osd').removesuffix('.png'))
        called.append(p)
        return noise.get(p, {'script': 'Latin', 'orient_conf': 10.0, 'script_conf': 2.0})

    monkeypatch.setattr(intake, 'osd_detail', fake_osd)
    detail = []
    sc, viet, osd, found_ = intake.scripts_seen(None, [], list(range(1, 13)), str(tmp_path), detail=detail)
    assert len(called) == 7 and len(detail) == 7  # 5 readable + 2 unreadable checked
    assert osd == {'Latin': 5} and found_ == {'Latin': 5}  # M1: low-conf noise excluded from osd/found_
    assert any(d['page'] == 5 and d['script'] == 'Japanese' for d in detail)  # detail still keeps every checked page
    # All-picture book of 40 scanned pages (target 6, max_tries 12): stops at 12 tries with empty osd/found_
    called.clear()
    detail.clear()
    monkeypatch.setattr(
        intake,
        'osd_detail',
        lambda img: (called.append(img), {'script': 'Korean', 'orient_conf': 0.4, 'script_conf': 0.1})[1],
    )
    sc, viet, osd, found_ = intake.scripts_seen(None, [], list(range(1, 41)), str(tmp_path), detail=detail)
    assert len(called) == 12 and len(detail) == 12 and not osd and not found_
    r = intake.suggest_language(sc, viet, detail)
    assert r['found'] == 'none' and not r['ask'] and r['evidence']['scans_with_no_text'] == 12


def test_no_question_when_the_language_does_not_matter(setup):
    s = settings(setup)
    R = setup / 'runs' / 'bk' / 'r1'
    lj(R, ask=False, found='none', suggestion='eng')
    j = jobs.create(s['jobs'], 'estimate', 'bk/r1', ['true'], {}, R=str(R))
    jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    assert not LG.asks(str(R)) and LG.question(s, str(R)) is None


def lj(R, **kw):
    (R / '_intake').mkdir(parents=True, exist_ok=True)
    (R / '_intake' / 'languages.json').write_text(
        json.dumps({'needs_ocr': True, 'pages_to_ocr': 3, 'suggestion': None, 'han_only': False, 'evidence': {}, **kw})
    )


def test_the_question_and_its_words(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'kor', 'chi_tra', 'chi_sim'])
    s = settings(setup)
    R = setup / 'runs' / 'bk' / 'r1'
    R.mkdir(parents=True)
    assert LG.question(s, str(R)) is None and not LG.asks(str(R))
    j = jobs.create(s['jobs'], 'estimate', 'bk/r1', ['true'], {}, R=str(R))
    jobs.update(s['jobs'], j['id'], status='failed', exit=4)  # stopped to ask
    lj(
        R,
        suggestion='jpn+eng',
        evidence={
            'text_layer': {'kana': 1234, 'han': 20},
            'sampled_scans': 3,
            'scan_scripts': {'Japanese': 2, 'Latin': 1},
        },
    )
    q = LG.question(s, str(R))
    assert LG.asks(str(R)) and q['kind'] == 'first' and q['suggested'] == 'jpn+eng' and q['pages'] == 3
    assert "The PDF's text holds 1,234 Japanese kana characters." in q['evidence']
    assert 'Of the 3 scanned pages checked, 2 look like Japanese; 1 looks like Latin script.' in q['evidence']
    lj(R, han_only=True, evidence={'text_layer': {'han': 50}})
    q = LG.question(s, str(R))
    assert q['suggested'] is None and any('never' in x or "isn't chosen for you" in x for x in q['evidence'])
    lj(R, suggestion='vie+eng')  # not installed here: nothing preselected
    assert LG.question(s, str(R))['suggested'] is None
    (R / '_intake' / 'intake.json').write_text(
        json.dumps({'status': 'stopped', 'flags': [{'what': 'OCR language needed', 'pages': [4, 9]}]})
    )
    q = LG.question(s, str(R))
    assert q['kind'] == 'cjk' and q['suggested'] is None and all(any(x in c[0] for x in LG.CJK) for c in q['choices'])
    assert q['evidence'][0].startswith('Chinese, Japanese or Korean text was found on pages 4, 9')
    (R / '_intake' / 'intake.json').write_text(json.dumps({'status': 'done', 'flags': []}))
    assert LG.question(s, str(R)) is None and not LG.asks(str(R))


def test_an_answer_starts_the_estimate_again(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    j = NR.start_estimate(s, [], key, 'First')
    assert j['env_set'] == {'ESTIMATE': '1', 'ASK_LANG': '1'}
    R = setup / 'runs' / 'bk' / 'First'
    jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    lj(R, suggestion='eng')
    with pytest.raises(ValueError, match='Choose a language'):
        NR.answer_language(s, 'bk/First', str(R), 'xx')
    a = NR.answer_language(s, 'bk/First', str(R), 'eng')
    assert a['env_set'] == {'ESTIMATE': '1'} and a['ocr_name'] == 'English'  # English: as before this question
    jobs.update(s['jobs'], a['id'], status='done')
    assert LG.question(s, str(R)) is None  # answered: not asked again
    jobs.update(s['jobs'], a['id'], status='failed', exit=4)  # (as if it had stopped to ask once more)
    b = NR.answer_language(s, 'bk/First', str(R), 'jpn+eng')
    assert b['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'jpn+eng'}
    jobs.update(s['jobs'], b['id'], status='done')
    assert NR.again_estimate(s, 'bk/First', str(R))['env_set'] == {
        'ESTIMATE': '1',
        'OCR_LANG': 'jpn+eng',
    }  # never asked again


def test_a_batch_pdf_is_asked_on_its_row(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'kor'])
    s = settings(setup)
    for n in ('a', 'b'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring')
    for j in js:
        jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    B = setup / 'runs' / 'batches' / 'Spring'
    lj(B / 'a', suggestion='kor+eng')
    lj(B / 'b', suggestion='eng')
    st = BT.state(s, 'Spring')
    assert st['phase'] == 'language' and sorted(st['asking']) == ['a', 'b']
    assert {b['name']: b['status'] for b in st['books']} == {
        'a': 'Waiting for a Language',
        'b': 'Waiting for a Language',
    }
    j = BT.answer_language(s, 'Spring', 'a', 'kor+eng')
    assert j['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'kor+eng', 'RUN_DIR': str(B / 'a')}
    BT.answer_language(s, 'Spring', 'b', 'eng')
    assert [l for l in (B / 'ocr_langs.tsv').read_text().splitlines() if not l.startswith('#')] == [
        'a\tkor+eng'
    ]  # English: unset
    assert json.load(open(BT.meta_path(s, 'Spring')))['langs'] == {'a': 'kor+eng', 'b': 'eng'}
    with pytest.raises(ValueError, match='no such PDF'):
        BT.answer_language(s, 'Spring', 'zz', 'eng')


# #147: the first CJK font found, the same search as tools/intake_cases.py (INTAKE_CASES_FONT overrides) with the macOS
# font this test first used; None when there is none
KOREAN_FONT = next(
    (
        p
        for p in (
            os.environ.get('INTAKE_CASES_FONT') or '',
            '/System/Library/Fonts/AppleSDGothicNeo.ttc',
            '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
            '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
        )
        if p and os.path.exists(p)
    ),
    None,
)


def scan_pdf(tmp_path, text=None):
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new('RGB', (1240, 1754), 'white')
    if text:
        d = ImageDraw.Draw(im)
        f = ImageFont.truetype(KOREAN_FONT, 48)
        for k in range(14):
            d.text((100, 120 + k * 100), text, fill='black', font=f)
    pdf = tmp_path / 'scan.pdf'
    im.save(pdf, 'PDF', resolution=150)
    return pdf


def run_api(tmp_path, pdf):
    env = dict(os.environ, ASK_LANG='1', ESTIMATE='1', RUNS_DIR=str(tmp_path / 'runs'), VERAPDF='off')
    env.pop('OCR_LANG', None)
    r = subprocess.run(
        ['bash', 'run_api.sh', str(pdf), 'scan', 'l1'], cwd=HERE, env=env, capture_output=True, text=True, timeout=300
    )
    return r, tmp_path / 'runs' / 'scan' / 'l1'


@pytest.mark.skipif(not shutil.which('tesseract') or not KOREAN_FONT, reason='Tesseract and a Korean font are needed')
def test_run_api_stops_for_the_language_before_any_ocr(tmp_path):
    """ASK_LANG=1 with no OCR_LANG: intake.py --languages, then exit 4 before the full intake when the language matters."""
    r, R = run_api(tmp_path, scan_pdf(tmp_path, '한국어 문서의 내용입니다 대한민국'))
    assert r.returncode == 4, r.stdout + r.stderr
    d = json.load(open(R / '_intake' / 'languages.json'))
    assert d['needs_ocr'] and d['ask'] and d['suggestion'] == 'kor+eng' and not (R / '_intake' / 'intake.json').exists()


@pytest.mark.skipif(not shutil.which('tesseract'), reason='Tesseract is needed for the script detection')
def test_run_api_goes_on_when_the_scans_hold_no_text(tmp_path):
    """Patrick, 2026-11-07: a page with no text to read (a cover) doesn't ask; the run goes on as before."""
    r, R = run_api(tmp_path, scan_pdf(tmp_path))
    d = json.load(open(R / '_intake' / 'languages.json'))
    assert d['needs_ocr'] and not d['ask'] and d['found'] == 'none' and r.returncode != 4
    assert (
        '▶ 0/5 intake (local, no model)' in r.stdout
    )  # #147: it went on to the full intake (which then fails on this blank
    # page, finding nothing to tag, or with no OCRmyPDF: the exit code alone can't show it went on)
    assert (
        'Tesseract gave no orientation reading on any of the 1 sampled scans' in r.stdout
    )  # review 12 N1: said in the log


def test_use_for_all_waiting_pdfs(setup, monkeypatch):
    """R10 (Patrick's test, 2026-11-07): the language chosen on one row, for every PDF still waiting; a PDF whose question
    doesn't offer it (intake's CJK stop: CJK languages only) keeps its question; one being worked on is left alone."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'kor', 'jpn'])
    s = settings(setup)
    for n in ('a', 'b', 'c'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring')
    for j in js:
        jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    B = setup / 'runs' / 'batches' / 'Spring'
    lj(B / 'a', suggestion=None)
    lj(B / 'b', suggestion='eng')
    lj(B / 'c', suggestion=None)
    (B / 'c' / '_intake' / 'intake.json').write_text(
        json.dumps({'status': 'stopped', 'flags': [{'what': 'OCR language needed', 'pages': [1]}]})
    )
    r = BT.answer_all(s, 'Spring', 'eng')
    assert len(r['jobs']) == 2 and r['left'] == ['Book c']  # c offers only CJK languages
    assert json.load(open(BT.meta_path(s, 'Spring')))['langs'] == {'a': 'eng', 'b': 'eng'}
    assert sorted(BT.state(s, 'Spring')['asking']) == ['c']
    r = BT.answer_all(s, 'Spring', 'kor+eng')
    assert (
        len(r['jobs']) == 1
        and r['left'] == []
        and json.load(open(BT.meta_path(s, 'Spring')))['langs']['c'] == 'kor+eng'
    )
    with pytest.raises(ValueError, match='No PDF of this batch is waiting'):
        BT.answer_all(s, 'Spring', 'eng')


def test_the_batch_page_keeps_a_language_chosen_but_not_sent():
    """R9: the batch page's poll redrew its body every 2 s while other estimates ran, resetting a language chosen but not
    yet sent ("KTimes 1985 7 2", with nothing preselected, came back to "Choose a language"). Now a chosen value survives
    a redraw, no redraw happens while a language list has focus, and the lists are keyed by the PDF's name."""
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert (
        "if (bb && !(ae && (ae.tagName === 'SELECT' || (ae.closest && ae.closest('.pp-reread'))) && bb.contains(ae)))"
        in js
    )  # #227: nor while pages are typed
    assert (
        """if (db && !db.querySelector('.hm-rename, .hm-more[aria-expanded="true"]'))""" in js
    )  # the menu and the name box are in the dashboard now
    assert (
        "bb.querySelectorAll('select[data-book][data-chosen]').forEach(x => { chosen[x.dataset.book] = x.value; });"
        in js
    )
    assert "e.target.dataset.chosen = '1'" in js and "id = 'bt-lang-' + b.name" in js
    assert 'Use for all waiting PDFs' in js and '{ all: true, lang: v }' in js
    assert 'Its estimate has started (free).' not in js and 'New estimates have started (free).' not in js  # R11
