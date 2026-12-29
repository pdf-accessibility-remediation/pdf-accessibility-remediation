"""#121 (re-OCR keeping the page images): the pages REOCR reads (triage only), the old layer on record, the OCR-text gate,
and the app's choice in "Language of the Scanned Pages" with "Keep the existing OCR text" as the default. No Java, no
OCRmyPDF, no Tesseract here: the redo itself is an intake_cases --full case."""

import os, sys, json, gzip
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intake  # noqa: E402
from lib import glance  # noqa: E402
from webapp import lang as LG, books as BK, newrun as NR, jobs  # noqa: E402
from test_webapp import setup, settings, app  # noqa: E402,F401
from test_webapp_home import pdf_bytes  # noqa: E402


def test_reocr_pages_come_from_triage_only():
    kinds = {'text': [1], 'ocr-layer': [3, 2, 5], 'image-only': [4], 'blank': [6]}
    got = intake.reocr_pages(kinds, [4], 'auto')
    assert (
        got == {'reocr': [2, 3, 5], 'image': [4]} and 1 not in got['reocr'] + got['image']
    )  # never the born-digital cover
    assert intake.reocr_pages(kinds, [4], 'off')['image'] == []
    assert intake.reocr_pages({'text': [1, 2]}, [], 'auto') == {'reocr': [], 'image': []}


def test_the_old_layer_is_kept_on_record(tmp_path):
    pdf = pikepdf.new()
    font = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)
    )
    for t in (b'Hawai i first page', b'second page'):
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Page,
                    MediaBox=[0, 0, 300, 300],
                    Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                    Contents=pdf.make_stream(b'BT 3 Tr /F1 12 Tf 20 200 Td (' + t + b') Tj ET'),
                )
            )
        )
    p = str(tmp_path / 'a.pdf')
    pdf.save(p)
    rec = {
        'original': {'producer': 'Some OCR tool'},
        'ocr_layer_test': {'verdict': 'usable', 'median_cer': 0.03, 'diacritics': {'pages': [1]}},
    }
    r = intake.keep_old_layer(p, [1, 2], str(tmp_path), rec, 'mri+eng')
    assert r['pages'] == [1, 2] and r['producer'] == 'Some OCR tool' and r['language'] == 'mri+eng'
    assert r['layer_test']['diacritics'] == {'pages': [1]} and set(r['old_text_sha256']) == {'1', '2'}
    old = json.load(gzip.open(tmp_path / 'old_ocr_layer.json.gz', 'rt'))
    assert 'Hawai i first page' in old['1'] and 'second page' in old['2']


def test_a_layer_missing_cjk_needs_ocr_approval():
    assert glance.ocr_layer_flagged({'ocr_layer_test': {'verdict': 'usable', 'cjk_on_images': {'pages': [12]}}})
    assert not glance.ocr_layer_flagged({'ocr_layer_test': {'verdict': 'usable'}})
    assert glance.ocr_review_needed({'ocr': {'mode': 'redo', 'pages_with_ocr_text': [2, 3], 'reocr_pages': [2, 3]}})


def intake_json(R, **kw):
    (R / '_intake').mkdir(parents=True, exist_ok=True)
    j = {
        'status': 'done',
        'flags': [],
        'settings': {'REOCR': False},
        'triage': {'counts': {'ocr-layer': 120, 'text': 1}},
        'reocr_suggested': {'why': ['diacritics'], 'pages': [14, 30]},
        **kw,
    }
    (R / '_intake' / 'intake.json').write_text(json.dumps(j))


def test_the_reocr_question(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'mri', 'chi_tra'])
    s = settings(setup)
    R = setup / 'runs' / 'bk' / 'r1'
    intake_json(R)
    q = LG.question(s, str(R))
    assert LG.asks(str(R)) == 'reocr' and q['kind'] == 'reocr' and q['suggested'] == LG.KEEP and q['pages'] == 120
    assert q['choices'][0] == [LG.KEEP, 'Keep the existing OCR text'] and len(q['choices']) > 1
    assert q['evidence'] == ['The page images show accents or other marks that the existing OCR text lacks.']
    intake_json(R, reocr_suggested={'why': ['cjk'], 'pages': [3]})
    assert 'Chinese, Japanese or Korean' in LG.question(s, str(R))['evidence'][0]
    intake_json(R, settings={'REOCR': True})  # already read again: not asked
    assert LG.question(s, str(R)) is None and not LG.asks(str(R))
    intake_json(R, reocr_suggested=None)  # nothing suggested: not asked
    assert LG.question(s, str(R)) is None
    intake_json(R)
    (R / 'workorder.ai.json').write_text('{}')  # the AI has decided: too late to ask
    assert LG.question(s, str(R)) is None
    B = setup / 'runs' / 'batches' / 'b1' / 'bk'
    intake_json(B)  # a batch's PDF: not asked on the batch page yet
    assert LG.question(s, str(B)) is None


def test_keep_or_read_again(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'mri'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    j = NR.start_estimate(s, [], key, 'First')
    jobs.update(s['jobs'], j['id'], status='done')
    R = setup / 'runs' / 'bk' / 'First'
    intake_json(R)
    with pytest.raises(ValueError, match='Choose a language'):
        NR.answer_language(s, 'bk/First', str(R), 'xx')
    a = NR.answer_language(s, 'bk/First', str(R), 'mri+eng')  # read again with the Māori pack (Hawaiian marks)
    assert a['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'mri+eng', 'REOCR': '1'} and 'read again' in a['what']
    assert a['ocr_name'] == 'Hawaiian or Māori and English'
    jobs.update(s['jobs'], a['id'], status='done')
    assert NR.again_estimate(s, 'bk/First', str(R))['env_set']['REOCR'] == '1'  # the next estimate keeps it
    assert NR.answer_language(s, 'bk/First', str(R), LG.KEEP) is None  # Keep: no job, recorded
    assert (R / '_intake' / LG.KEEP_FILE).exists() and LG.question(s, str(R)) is None and not LG.asks(str(R))


def test_env_for():
    assert LG.env_for('eng') == {'ESTIMATE': '1'} and LG.env_for('eng', reocr=True) == {'ESTIMATE': '1', 'REOCR': '1'}


def stopped_json(R, **kw):
    intake_json(
        R,
        status='stopped',
        summary='CJK text the existing OCR text lacks (page 3): run again with REOCR=1 and OCR_LANG naming the language',
        flags=[{'what': 'OCR layer: CJK missing', 'why': '…', 'pages': [3], 'check': True}],
        reocr_suggested={'why': ['cjk'], 'pages': [3]},
        **{
            'ocr_layer_test': {
                'cjk_on_images': {
                    'pages': [3],
                    'cjk_characters': {'3': 14},
                    'cjk_distinct': {'3': 12},
                    'found_by': {'3': 'picture-like page'},
                }
            },
            **kw,
        },
    )


def test_the_reocr_stop_question(setup, monkeypatch):
    """Review 04 H2: CJK under an OCR layer that lacks it stops the run; the question offers the CJK languages and, since
    review 06 H1, "Keep the existing OCR text" with a person's name, and shows each page with its counts."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'mri', 'chi_tra', 'jpn'])
    s = settings(setup)
    R = setup / 'runs' / 'bk' / 'r1'
    stopped_json(R)
    q = LG.question(s, str(R))
    assert LG.asks(str(R)) == 'reocr' and q['kind'] == 'reocr' and q['stopped'] and q['suggested'] is None
    assert (
        q['choices'][0] == [LG.KEEP, 'Keep the existing OCR text'] and 'needs_name' not in q
    )  # Item 13: no name required at CJK stop
    assert len(q['choices']) > 1 and all(any(x in c[0] for x in LG.CJK) for c in q['choices'][1:])
    assert q['found'] == [
        {
            'page': 3,
            'characters': 14,
            'different': 12,
            'where': 'on a page that looks like a picture',
            'script': None,
            'image': False,
        }
    ]
    assert (
        not any('never guessed' in t for t in q['evidence']) and len(q['evidence']) == 2
    )  # review 08 C2: no stale line, no script recorded
    (R / '_intake' / 'cjk_page_3.png').write_bytes(b'\x89PNG')
    assert LG.question(s, str(R))['found'][0]['image']
    assert 'pictures of text' in q['evidence'][1]
    assert LG.check(s, str(R), LG.KEEP) == 'Keep the existing OCR text'
    stopped_json(R, settings={'REOCR': True})  # stopped again after a re-OCR: not this question
    assert LG.question(s, str(R)) is None
    B = setup / 'runs' / 'batches' / 'b1' / 'bk'
    stopped_json(B)  # review 08 C6: a batch's PDF is asked too (on its row)
    assert LG.question(s, str(B))['stopped'] and LG.asks(str(B)) == 'reocr'


def test_the_reocr_stop_answer(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'chi_tra'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    j = NR.start_estimate(s, [], key, 'First')
    jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    R = setup / 'runs' / 'bk' / 'First'
    stopped_json(R)
    (R / '_intake' / 'cjk_page_3.png').write_bytes(b'\x89PNG')
    a0 = NR.answer_language(s, 'bk/First', str(R), 'chi_tra+eng', confirmed=True)  # Item 13: succeeds without a name
    assert a0['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'chi_tra+eng', 'REOCR': '1'}
    k0 = json.loads((R / '_intake' / LG.STOP_ANSWER_FILE).read_text())
    assert k0['answer'] == 'chi_tra+eng' and k0['by'] == '' and k0['when'] and k0['stop_pages'] == [3]
    assert intake.stop_answer(str(R / '_intake'), 'chi_tra+eng', [3])['answer'] == 'chi_tra+eng'
    jobs.update(s['jobs'], a0['id'], status='failed', exit=3)
    a = NR.answer_language(s, 'bk/First', str(R), 'chi_tra+eng', ' Kim  Lee', True)
    assert a['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'chi_tra+eng', 'REOCR': '1'} and 'read again' in a['what']
    k = json.loads((R / '_intake' / LG.STOP_ANSWER_FILE).read_text())
    assert (
        k['answer'] == 'chi_tra+eng'
        and k['name'] == 'Chinese (Traditional) and English'
        and k['by'] == 'Kim Lee'
        and k['when']
        and k['stop_pages'] == [3]
    )
    assert (R / '_intake' / 'cjk_page_3.png').exists()  # review 08 C1: the page image stays for the rerun
    assert (
        intake.stop_answer(str(R / '_intake'), 'chi_tra+eng')['by'] == 'Kim Lee'
    )  # intake copies it into reocr_choice
    assert intake.stop_answer(str(R / '_intake'), 'chi_tra+eng', [3])['by'] == 'Kim Lee'
    assert intake.stop_answer(str(R / '_intake'), 'chi_tra+eng', [9]) is None  # review 10 nit: stop_pages must match
    assert intake.stop_answer(str(R / '_intake'), 'jpn+eng') is None  # only for the language it reads in
    assert intake.stop_answer(str(R / '_intake'), None) is None


def test_a_language_chosen_at_the_stop_shows_in_review_md_and_on_the_review_page(tmp_path):
    """Review 08 C5: intake's reocr_choice (answer, pages, by, when) is named in review.md's intake rows and in the review
    page's OCR Text section."""
    from review import ocr as RO

    it = {
        'status': 'done',
        'reocr_choice': {
            'answer': 'jpn+eng',
            'pages': [2, 3, 5],
            'by': 'Kim Lee',
            'when': '2026-12-04T10:00:00',
            'stop_pages': [3],
        },
    }
    w = RO.choice_words(it)
    assert w == (
        'Kim Lee chose Japanese and English at intake on December 4, 2026, after a check read Chinese, Japanese or Korean '
        'characters on PDF 3 that the book\'s existing OCR text lacked: the 3 pages with OCR text were read again in it ("Language of the Scanned Pages").'
    )
    assert (
        RO.choice_words({'reocr_choice': {'answer': 'keep', 'pages': [3], 'by': 'Kim'}}) is None
        and RO.choice_words({}) is None
    )
    assert RO.choice_name('jpn_vert+jpn+eng') == 'Japanese and English'
    src = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'report.py'), encoding='utf-8'
    ).read()  # report.py runs on import
    assert '"Language chosen at intake\'s CJK stop (checklist 3.7)"' in src and 'reocr_choice' in src


def test_keep_at_the_cjk_stop(setup, monkeypatch):
    """Review 06 H1: Keep at the CJK stop records the pages, the name, the date and the counts, and gets the estimate again
    with KEEP_CJK_PAGES; every later job of the run carries it (the next estimate, Try again, Spend), so intake is reused."""
    from webapp import config, spend as SP

    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'chi_tra'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    j = NR.start_estimate(s, [], key, 'First')
    jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    R = setup / 'runs' / 'bk' / 'First'
    stopped_json(R)
    a0 = NR.answer_language(s, 'bk/First', str(R), LG.KEEP, confirmed=True)  # Item 13: succeeds without a name
    assert a0['env_set'] == {'ESTIMATE': '1', 'KEEP_CJK_PAGES': '3'}
    k0 = json.loads((R / '_intake' / LG.CJK_KEEP_FILE).read_text())
    assert k0['pages'] == [3] and k0['by'] == '' and k0['at']
    jobs.update(s['jobs'], a0['id'], status='failed', exit=3)
    a = NR.answer_language(s, 'bk/First', str(R), LG.KEEP, '  Kim   Lee ', True)
    assert a['env_set'] == {'ESTIMATE': '1', 'KEEP_CJK_PAGES': '3'} and 'kept on page 3' in a['what']
    k = json.loads((R / '_intake' / LG.CJK_KEEP_FILE).read_text())
    assert (
        k['pages'] == [3]
        and k['by'] == 'Kim Lee'
        and k['at']
        and k['counts'] == {'3': {'cjk_characters': 14, 'cjk_distinct': 12}}
    )
    jobs.update(s['jobs'], a['id'], status='failed', exit=3)  # stopped again on another page: both are kept
    stopped_json(
        R,
        settings={'REOCR': False, 'KEEP_CJK_PAGES': [3]},
        ocr_layer_test={
            'cjk_on_images': {
                'pages': [9],
                'cjk_characters': {'9': 30},
                'cjk_distinct': {'9': 21},
                'found_by': {'9': 'picture-like page'},
            }
        },
    )
    a = NR.answer_language(s, 'bk/First', str(R), LG.KEEP, 'Kim', True)
    assert a['env_set']['KEEP_CJK_PAGES'] == '3,9'
    k = json.loads((R / '_intake' / LG.CJK_KEEP_FILE).read_text())
    assert k['pages'] == [3, 9] and set(k['counts']) == {'3', '9'}
    jobs.update(s['jobs'], a['id'], status='done')
    intake_json(R, settings={'REOCR': False, 'KEEP_CJK_PAGES': [3, 9]}, reocr_suggested=None)
    assert NR.again_estimate(s, 'bk/First', str(R))['env_set']['KEEP_CJK_PAGES'] == '3,9'
    assert 'KEEP_CJK_PAGES' in config.JOB_ENV
    assert config.child_env(s, {'KEEP_CJK_PAGES': '3,9'}).get('KEEP_CJK_PAGES') == '3,9'
    import inspect  # Spend and Try again: the same carry lists

    assert "'KEEP_CJK_PAGES')" in inspect.getsource(SP.authorize) and "'KEEP_CJK_PAGES')" in inspect.getsource(
        NR.start_rerun
    )


def test_kept_pages_are_skipped_by_the_cjk_check():
    """Review 06 H1: the samples are drawn as before and the kept pages left out (no other page probed in their place);
    every picture-like hit is found at once, so one Keep covers the book."""
    seen = []

    def probe(i):
        seen.append(i)
        return {35: (14, 12), 41: (30, 21), 50: (0, 0)}.get(i, (0, 0))

    pick = list(range(1, 31))
    pics = lambda: [5, 35, 41, 50, 60, 70, 80, 90, 100, 110]
    hit, by_, r = intake.layer_cjk_hits(pick, pics, set(), probe)
    assert hit == {35: (14, 12), 41: (30, 21)} and by_ == {35: 'picture-like page', 41: 'picture-like page'}
    assert (
        seen == [1, 11, 21, 5, 35, 41, 50, 60, 70, 80, 90]
        and r['picture_like_checked'] == 8
        and r['picture_like_pages'] == 10
    )
    seen.clear()
    hit, by_, r = intake.layer_cjk_hits(pick, pics, {35, 41}, probe)
    assert hit == {} and seen == [1, 11, 21, 5, 50, 60, 70, 80, 90] and r['kept_pages_skipped'] == [35, 41]
    seen.clear()
    hit, _, r = intake.layer_cjk_hits(pick, None, set(), probe)  # REOCR: the sample pages only
    assert seen == [1, 11, 21] and 'picture_like_pages' not in r
    seen.clear()
    hit, by_, _ = intake.layer_cjk_hits([35, 40, 45], pics, set(), probe)  # review 08 M2: a sample hit and a
    assert hit == {35: (14, 12), 41: (30, 21)} and by_ == {
        35: 'sample page',
        41: 'picture-like page',
    }  # picture-like hit: one stop
    assert seen == [35, 40, 45, 5, 41, 50, 60, 70, 80, 90]  # lists both; 35 is not read twice
    seen.clear()
    hit, _, _ = intake.layer_cjk_hits([35, 40, 45], None, set(), probe)  # REOCR: the sample stops at its first hit
    assert hit == {35: (14, 12)} and seen == [35]


def test_the_cjk_page_rule():
    """Review 04 M3: 20+ different CJK characters, or 10+ that are 60%+ of those read; misreads repeat a few shapes."""
    assert intake.cjk_page(12, 12) and intake.cjk_page(19, 17) and intake.cjk_page(560, 86)
    assert (
        not intake.cjk_page(40, 11)
        and not intake.cjk_page(30, 11)
        and not intake.cjk_page(16, 8)
        and not intake.cjk_page(7, 5)
    )
    assert not intake.cjk_page(9, 9)  # under CJK_PROBE_MIN characters


def test_a_language_answer_after_a_keep_keeps_the_pages(setup, monkeypatch):
    """Review 08 M1: after a Keep, the run asks "Language of the Scanned Pages" again; the answer's estimate still names
    the kept pages, so the CJK check doesn't stop on them again."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'chi_tra'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    j = NR.start_estimate(s, [], key, 'First')
    jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    R = setup / 'runs' / 'bk' / 'First'
    stopped_json(R)
    a = NR.answer_language(s, 'bk/First', str(R), LG.KEEP, 'Kim', True)
    jobs.update(s['jobs'], a['id'], status='failed', exit=3)
    stopped_json(
        R, settings={'REOCR': False, 'KEEP_CJK_PAGES': [3]}, ocr_layer_test={'cjk_kept': {'pages': [3]}}
    )  # stopped on the
    q = LG.question(s, str(R))  # diacritics question instead
    b = NR.answer_language(s, 'bk/First', str(R), 'chi_tra+eng', 'Kim', True)
    assert b['env_set']['KEEP_CJK_PAGES'] == '3' and b['env_set'].get('REOCR') == '1' and q['kind'] == 'reocr'


def test_keep_cjk_pages_takes_only_pages_the_stop_named(tmp_path):
    """Review 09 L-B: a comma list only, of pages the last CJK stop named (or kept before); anything else stops with a plain
    message. Checked before any OCR or tagging, so no Tesseract is needed here."""
    import subprocess

    pdf = tmp_path / 'b.pdf'
    pdf.write_bytes(pdf_bytes(5, 'A Book'))
    out = tmp_path / 'o'
    out.mkdir()

    def run(v, prior=None):
        if prior is not None:
            (out / 'intake.json').write_text(json.dumps(prior))
        env = {**os.environ, 'KEEP_CJK_PAGES': v}
        env.pop('REOCR', None)
        subprocess.run(
            [
                sys.executable,
                os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'intake.py'),
                str(pdf),
                str(out),
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        return json.loads((out / 'intake.json').read_text())

    stop_ = {
        'status': 'stopped',
        'original': {'sha256': intake.sha256(str(pdf))},
        'ocr_layer_test': {'cjk_on_images': {'pages': [2, 4]}, 'cjk_kept': {'pages': [1]}},
    }
    assert 'comma list' in run('2-4', stop_)['summary']
    j = run('3', stop_)
    assert (
        j['status'] == 'stopped'
        and 'page 3, which the last CJK stop of this run did not name (it named 1, 2, 4)' in j['summary']
    )
    assert 'pages 9' not in run('9', stop_)['summary'] and 'page 9' in run('9', stop_)['summary']  # outside the book
    j = run('2, 4,1', stop_)
    assert 'KEEP_CJK_PAGES' not in (j.get('summary') or '')  # named or kept before: accepted
    out = tmp_path / 'new'
    out.mkdir()  # review 11 M1: a new folder holds no stop, and the message says where to run
    j = run('2')
    assert (
        'no CJK stop is recorded in this run folder' in j['summary']
        and 'with RUN_DIR for a book of a batch' in j['summary']
    )


def test_a_keep_keeps_ocr_text_approval_required(tmp_path):
    """Review 09 M-A: pages kept at the CJK stop leave the OCR gate open (a typed name is not an approval of the text), and
    the review page's OCR Text section names them, who kept them and when."""
    from review import ocr as RO

    ck = {
        'pages': [35],
        'by': 'Kim Lee',
        'at': '2026-11-15T10:00:00',
        'counts': {'35': {'cjk_characters': 14, 'cjk_distinct': 12}},
    }
    it = {
        'status': 'done',
        'ocr_layer_test': {
            'verdict': 'usable',
            'pages': [{'page': 20, 'verdict': 'usable', 'cer': 0.01}],
            'cjk_kept': ck,
        },
        'triage': {'pages': {'ocr-layer': [20, 35]}},
    }
    assert glance.ocr_layer_flagged(it) and glance.ocr_review_needed(it)
    assert not glance.ocr_layer_flagged({'ocr_layer_test': {'verdict': 'usable'}})
    assert 35 in RO.listed_pages(it)
    w = RO.layer_words(it['ocr_layer_test'])
    assert (
        'On PDF 35, a check read Chinese, Japanese or Korean characters' in w
        and 'Kim Lee kept it on November 15, 2026' in w
    )
    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    (R / '_intake' / 'intake.json').write_text(json.dumps(it))
    sec = RO.section(str(R))
    f35 = next(p for p in sec['pages'] if p['page'] == 35)['findings']
    assert any('kept at the Chinese, Japanese or Korean check: 14 such characters' in x for x in f35)


def test_both_answers_at_the_cjk_stop_on_the_batch_page(setup, monkeypatch):
    """Review 08 C6: a batch PDF stopped for CJK its OCR text lacks is asked on its row: a language (with a name) goes into
    ocr_langs.tsv with REOCR=1 and its estimate reads the pages again; Keep (with a name) puts its pages there and its estimate
    carries KEEP_CJK_PAGES; "Use for all waiting PDFs" leaves both to their rows; batch_api.sh reads the columns per PDF."""
    from webapp import batches as BT
    import subprocess

    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra'])
    s = settings(setup)
    for n in ('a', 'b'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring')
    for j in js:
        jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    B = setup / 'runs' / 'batches' / 'Spring'
    stopped_json(B / 'a')
    stopped_json(B / 'b')
    st = BT.state(s, 'Spring')
    assert sorted(st['asking']) == ['a', 'b'] and all(b['language']['stopped'] for b in st['books'])
    with pytest.raises(ValueError, match="Choose on each one's row"):
        BT.answer_all(s, 'Spring', 'jpn+eng')  # each stopped PDF confirmed individually
    j = BT.answer_language(s, 'Spring', 'a', 'jpn+eng', confirmed=True)  # Item 13: no name required
    assert j['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'jpn+eng', 'REOCR': '1', 'RUN_DIR': str(B / 'a')}
    assert json.loads((B / 'a' / '_intake' / LG.STOP_ANSWER_FILE).read_text())['when']
    j = BT.answer_language(s, 'Spring', 'b', LG.KEEP, confirmed=True)
    assert j['env_set'] == {'ESTIMATE': '1', 'ASK_LANG': '1', 'RUN_DIR': str(B / 'b'), 'KEEP_CJK_PAGES': '3'}
    assert json.loads((B / 'b' / '_intake' / LG.CJK_KEEP_FILE).read_text())['at']
    meta = json.load(open(BT.meta_path(s, 'Spring')))
    assert meta['langs'] == {'a': 'jpn+eng'} and meta['reocr'] == {'a': True} and meta['keep'] == {'b': [3]}
    rows = [l for l in (B / 'ocr_langs.tsv').read_text().splitlines() if not l.startswith('#')]
    assert rows == ['a\tjpn+eng\t1\t-', 'b\t-\t-\t3']
    jobs.update(s['jobs'], j['id'], status='done')
    assert (
        BT.estimate_job(s, 'Spring', next(b for b in meta['books'] if b['name'] == 'b'))['env_set']['KEEP_CJK_PAGES']
        == '3'
    )  # kept on later estimates
    # batch_api.sh's per-PDF read of those rows (the same lines as in its each())
    src = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'batch_api.sh'), encoding='utf-8'
    ).read()
    i0 = src.index('if [[ -f $B/ocr_langs.tsv ]]; then while')
    body = src[i0 : src.index('fi', src.index('done < "$B/ocr_langs.tsv"')) + 2]
    body = body.replace(
        "$'" + '"' + "'" + '"' + "'\\t'" + '"' + "'" + '"' + "'", "$'\\t'"
    )  # the bash -c quoting, undone
    for name, want in (('a', 'L=jpn+eng R=1 K='), ('b', 'L= R= K=3'), ('c', 'L= R= K=')):
        out = subprocess.run(
            [
                'bash',
                '-c',
                'unset OCR_LANG REOCR KEEP_CJK_PAGES; '
                + body
                + '; echo "L=${OCR_LANG:-} R=${REOCR:-} K=${KEEP_CJK_PAGES:-}"',
            ],
            env={**os.environ, 'B': str(B), 'name': name},
            capture_output=True,
            text=True,
        ).stdout.strip()
        assert out == want, (name, out)


def test_the_stop_answer_needs_the_confirm_on_the_server(setup, monkeypatch):
    """Review 10 F6: at intake's CJK stop nothing starts unless the request says the person confirmed in the dialog, on a
    run's page and on a batch's row, for either answer; nothing is written before."""
    from webapp import batches as BT

    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    j = NR.start_estimate(s, [], BK.listing(s)[0]['key'], 'First')
    jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    R = setup / 'runs' / 'bk' / 'First'
    stopped_json(R)
    for lang in (LG.KEEP, 'jpn+eng'):
        for c in (False, None, 'true', 1):
            with pytest.raises(ValueError, match='Confirm your choice'):
                NR.answer_language(s, 'bk/First', str(R), lang, 'Kim', c)
    assert not (R / '_intake' / LG.CJK_KEEP_FILE).exists() and not (R / '_intake' / LG.STOP_ANSWER_FILE).exists()
    assert NR.answer_language(s, 'bk/First', str(R), 'jpn+eng', 'Kim', True)['env_set']['REOCR'] == '1'
    for n in ('a', 'b'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    js = BT.start(s, [], [b['key'] for b in BK.listing(s) if b['file'] in ('a.pdf', 'b.pdf')], 'Spring')
    for j in js:
        jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    B = setup / 'runs' / 'batches' / 'Spring'
    stopped_json(B / 'a')
    with pytest.raises(ValueError, match='Confirm your choice'):
        BT.answer_language(s, 'Spring', 'a', LG.KEEP, 'Kim')
    assert not (B / 'a' / '_intake' / LG.CJK_KEEP_FILE).exists() and 'keep' not in json.load(
        open(BT.meta_path(s, 'Spring'))
    )


def test_no_cjk_language_installed_at_the_stop(setup, monkeypatch):
    """Review 10 F7: with no Chinese, Japanese or Korean installed the stop offers only "Keep the existing OCR text" and
    says why; any other language is refused (English would leave OCR_LANG unset and record nothing)."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'mri'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    j = NR.start_estimate(s, [], BK.listing(s)[0]['key'], 'First')
    jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    R = setup / 'runs' / 'bk' / 'First'
    stopped_json(R)
    q = LG.question(s, str(R))
    assert q['choices'] == [[LG.KEEP, 'Keep the existing OCR text']] and q['evidence'][-1] == LG.NO_CJK
    with pytest.raises(ValueError, match='Choose a language'):
        NR.answer_language(s, 'bk/First', str(R), 'eng', 'Kim', True)
    with pytest.raises(ValueError, match='none of these languages is installed'):
        LG.check_stop(q, 'eng', True)
    with pytest.raises(ValueError, match='none of these languages is installed'):
        LG.check_stop(q, 'mri+eng', True)
    LG.check_stop(q, 'jpn+eng', True)
    LG.check_stop(q, LG.KEEP, True)
    LG.check_stop({'kind': 'first'}, 'eng', False)  # not at the stop: not asked
    assert NR.answer_language(s, 'bk/First', str(R), LG.KEEP, 'Kim', True)['env_set']['KEEP_CJK_PAGES'] == '3'


def test_the_batch_answer_and_the_spend_start_share_one_lock(setup, monkeypatch):
    """Review 10 F8: a PDF's answer holds the batch's lock from its first read to its estimate job, and the batch's spend
    start takes the same lock, so it can't read ocr_langs.tsv between the answer's files."""
    import threading, time
    from webapp import batches as BT

    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn'])
    s = settings(setup)
    for n in ('a', 'b'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring')
    for j in js:
        jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    stopped_json(setup / 'runs' / 'batches' / 'Spring' / 'a')
    seen = []
    real = LG.record_stop_answer

    def slow(*a, **k):
        seen.append('answer in')
        time.sleep(0.4)
        real(*a, **k)
        seen.append('answer out')

    monkeypatch.setattr(LG, 'record_stop_answer', slow)
    monkeypatch.setattr(BT, '_spend', lambda s_, l_, b_: seen.append('spend'))
    t = threading.Thread(target=BT.answer_language, args=(s, 'Spring', 'a', 'jpn+eng', 'Kim', True))
    t.start()
    while not seen:
        time.sleep(0.01)
    BT.spend(s, 'Spring', {})
    t.join()
    assert seen == ['answer in', 'answer out', 'spend']
    import inspect

    assert 'with meta_lock(s, label):' in inspect.getsource(BT.answer_language).split('LG.question')[0]


def test_a_post_without_the_confirm_is_refused(app):
    """Review 10 F6: the route itself refuses the stop's answer without confirmed: true (a page's dialog can be skipped)."""
    from test_webapp import get

    port, t = app['port'], app['t']
    R = t / 'runs' / 'bk' / 'Stopped'
    stopped_json(R)

    def post(body):
        st, b, _ = get(
            port,
            '/api/run/bk/Stopped/language',
            method='POST',
            headers={'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{port}'},
            body=json.dumps(body),
        )
        return st, json.loads(b or b'{}')

    assert post({'lang': LG.KEEP, 'by': 'Kim'}) == (409, {'error': LG.NOT_CONFIRMED})
    assert post({'lang': LG.KEEP, 'by': 'Kim', 'confirmed': 'yes'}) == (409, {'error': LG.NOT_CONFIRMED})
    st, b = post(
        {'lang': LG.KEEP, 'by': 'Kim', 'confirmed': True}
    )  # past the confirm: no estimate job to carry it here
    assert st == 409 and b['error'] != LG.NOT_CONFIRMED and 'home page' in b['error']
    assert not (R / '_intake' / LG.CJK_KEEP_FILE).exists()


def test_ai_lang_sampled_pages_served_and_part_b_ui_polish(app):
    """Part B (Items 9–15): ai-lang-page-N.jpg route serves up to 4 sampled pages only; UI/CSS/JS copy matches spec."""
    from test_webapp import get
    from lib import ocrlang

    port, t = app['port'], app['t']
    R = t / 'runs' / 'bk' / 'Stopped4'
    stopped_json(R)
    pdir = R / '_intake' / ocrlang.PAGES_DIR
    pdir.mkdir(parents=True)
    for pg in (3, 7, 12, 20, 25):
        (pdir / f'p{pg}.jpg').write_bytes(b'\xff\xd8\xff\xe0TESTJPG')
    (R / '_intake' / ocrlang.SAVED).write_text(
        json.dumps(
            {
                'outcome': 'done',
                'pdf_sha256': 'x',
                'lang': 'jpn+eng',
                'pages': [3, 7, 12, 20],
                'reason': 'Vertical Japanese text.',
                'cost_usd': 0.015,
            }
        ),
        encoding='utf-8',
    )
    # Sampled pages return 200; unsampled page (25) returns 404
    for pg in (3, 7, 12, 20):
        st, body, hdr = get(port, f'/run/bk/Stopped4/ai-lang-page-{pg}.jpg')
        assert st == 200 and body.startswith(b'\xff\xd8\xff\xe0') and hdr.get('Content-Type') == 'image/jpeg'
    st404, _, _ = get(port, '/run/bk/Stopped4/ai-lang-page-25.jpg')
    assert st404 == 404
    # ai_sampled_pages caps at 4
    samp = LG.ai_sampled_pages(str(R), [3, 7, 12, 20, 25])
    assert len(samp) == 4 and all(x['image'] for x in samp)

    # Check Items 9–15 in panel.js, panel.css, batch.js
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    panel = open(os.path.join(here, 'webapp', 'panel.js'), encoding='utf-8').read()
    css = open(os.path.join(here, 'webapp', 'panel.css'), encoding='utf-8').read()
    batch = open(os.path.join(here, 'webapp', 'batch.js'), encoding='utf-8').read()
    # Item 9: primary style + 2px margin-top
    assert 'class="pp-primary" id="pp-ai-lang"' in panel
    assert '#pp-ai-lang { margin-top: 2px; }' in css
    # Visual pass item 2: <select> text sits 1px higher / visually centered
    assert 'line-height: 1.3; min-height: 32px; padding: 1px 6px 3px;' in css
    # Visual pass item 3: leveled thumbnails, captions underneath, PDF N (printed page X), click-to-zoom modal
    assert 'function pdfPageCite(pg, label)' in panel and 'PDF ' in panel and ' (printed page ' in panel
    assert ': sampled page.' not in panel
    assert 'function openZoom(src, cap, opener)' in panel and 'pp-zoom-dlg' in panel and 'pp-zoom-dlg' in css
    assert 'pp-zoom-close' not in panel
    assert 'max-width: min(760px, 85vw); white-space: normal; overflow-wrap: break-word;' in css
    assert 'object-fit: contain; object-position: top center;' in css
    assert "items.push('<li>' + imgHtml + '<p>' + esc(cap) + '</p></li>');" in panel
    # Visual pass item 4: updated CJK-stop intro, helper wording, and post-AI verdict line
    for js in (panel, batch):
        assert (
            'From the pages below, see if they hold such text and choose its language. ' in js
            and "? 'The pages chosen' : 'The scanned pages')" in js
        )  # #227
        assert (
            ' are read again by OCR in that language; the page images stay exactly as they are. ' in js
            and "(q.weak ? 'may' : 'seem to')" in js
        )
        assert 'The new OCR text requires approval through "OCR Text Approval" before the PDF is ready to ship.' in js
        assert 'Choosing a language re-runs OCR on ' in js
        assert (
            'CJK pages are then read by the AI, with their cost shown before anything is spent, and the new text requires "OCR Text Approval".'
            in js
        )
        assert (
            '"Keep the existing OCR text" leaves the current OCR text untouched (choose this for cases where the PDF\\\'s text layer is already satisfactory or the flagged pages are false alarms, such as a map or chart).'
            in js
        )
        assert 'A language:' not in js
        assert 'Either answer requires your name' not in js
    # Post-AI verdict line strips trailing period and joins with ", check before selecting"
    assert "replace(/\\.+\\s*$/, '')" in panel
    assert ', check before selecting "Continue." AI\\\'s Verdict: ' in panel
    # a contradicted answer: its words unchanged, nothing selected, then the same verdict line
    assert (
        "if (a.state === 'contradicted') return '<p class=\"pp-note\" id=\"pp-ai-lang-said\">' + esc(a.words) + ' AI\\'s Verdict: ' + esc(a.name || a.lang || '') + '</p>';"
        in panel
    )
    # Item 12: cjkPreviewList renders up to 4 thumbnails
    assert 'function cjkPreviewList(q)' in panel and 'ai-lang-page-' in panel
    # Item 13: no Your Name input in langCard/batch CJK stop, but unrelated dialogs keep theirs
    assert 'q.needs_name' not in panel and "id + '-by'" not in panel
    assert 'pp-clear-by' in panel and 'pp-without-by' in panel
    # Item 14: scrollbar-gutter: stable + Re-run OCR? / Re-run OCR
    assert 'html { scrollbar-gutter: stable; }' in css
    for js in (panel, batch):
        assert "'Re-run OCR?'" in js and "'Re-run OCR'" in js
        assert 'read the pages again' not in js.lower()
    # Item 15: CJK pages + no Counted Toward This PDF
    assert "' CJK'" in panel and "' Hawaiian and CJK'" in panel
    assert 'Counted Toward This PDF' not in panel


def test_cjk_stop_immediate_four_previews_with_printed_labels_and_zoom_route(app, monkeypatch):
    """Visual pass item 3: CJK stop returns up to 4 preview pages immediately (before Suggest language with AI),
    attaches printed page labels when they differ from PDF page numbers, and serves /preview-page-N.jpg."""
    from test_webapp import get

    port, t = app['port'], app['t']
    s = settings(t)
    monkeypatch.setattr(BK, 'installed_langs', lambda s_: ['eng', 'jpn', 'chi_tra'])

    # 8-page PDF with /PageLabels: PDF 1-4 -> roman i..iv, PDF 5-8 -> decimal 1..4
    pdf_path = t / 'uploads' / 'labeled.pdf'
    pdf = pikepdf.new()
    for _ in range(8):
        pdf.add_blank_page(page_size=(300, 400))
    pdf.Root.PageLabels = pikepdf.Dictionary(
        Nums=pikepdf.Array(
            [
                0,
                pikepdf.Dictionary(S=pikepdf.Name.r, St=1),
                4,
                pikepdf.Dictionary(S=pikepdf.Name.D, St=1),
            ]
        )
    )
    pdf.save(str(pdf_path))
    pdf.close()

    key = BK.listing(s)[0]['key']
    j = NR.start_estimate(s, [], key, 'Labeled')
    jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    R = t / 'runs' / 'labeled' / 'Labeled'
    stopped_json(
        R,
        triage={'counts': {'ocr-layer': 8}, 'pages': {'ocr-layer': [1, 2, 3, 4, 5, 6, 7, 8]}},
    )
    q = LG.question(s, str(R))
    assert q and q.get('preview') and len(q['preview']) == 4
    assert 'The check reads Chinese, Japanese or Korean characters' in q['evidence'][0]
    assert q['found'][0]['page'] == 3 and q['found'][0]['label'] == 'iii'
    by_pg = {x['page']: x for x in q['preview']}
    # Neighbor-based page picking around flagged page 3 -> [1, 2, 3, 4]
    assert sorted(by_pg) == [1, 2, 3, 4]
    assert by_pg[3]['label'] == 'iii' and by_pg[3]['src'] == 'preview-page-3.jpg'
    # Verify neighbor picking on a 260-page book flagged at 137 matches AI search neighbors [135, 136, 137, 138]
    assert LG._pick_neighbor_pages([137], list(range(1, 261)), n=4) == [135, 136, 137, 138]
    # Fetch all 4 preview pages concurrently to verify pypdfium2 thread safety and valid JPEG bytes
    import concurrent.futures, io
    from PIL import Image

    def fetch_one(pg):
        return pg, get(port, f'/run/labeled/Labeled/preview-page-{pg}.jpg')

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(fetch_one, [x['page'] for x in q['preview']]))
    for pg, (st, body, hdr) in results:
        assert st == 200 and body.startswith(b'\xff\xd8\xff') and hdr.get('Content-Type') == 'image/jpeg', pg
        im = Image.open(io.BytesIO(body))
        im.verify()
    # Non-sampled page returns 404
    not_picked = next(p for p in range(1, 9) if p not in by_pg)
    st404, _, _ = get(port, f'/run/labeled/Labeled/preview-page-{not_picked}.jpg')
    assert st404 == 404
