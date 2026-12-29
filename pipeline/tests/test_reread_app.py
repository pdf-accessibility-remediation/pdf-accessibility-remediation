"""#227: the pages a person chose at intake's stop reach every job: a run's page, a batch PDF's row, ocr_langs.tsv and batch_api.sh, the next
estimate, Spend's settings, and Put Back. stopped() is a record as intake writes it: made-up counts, no book content."""

import json, os, subprocess
import pytest
from lib import reread as RR
from webapp import batches as BT, books as BK, config, jobs, lang as LG, newrun as NR
from test_webapp import setup, settings  # noqa: F401
from test_webapp_home import pdf_bytes


def stopped(R, named=(5, 9), weak=(), verdict='usable', kept=(), pages=13):
    """intake.json of a 13-page PDF (PDF 13 has its own text) stopped because the old OCR text lacks characters on `named`."""
    layer = list(range(1, pages))
    test = {'verdict': verdict, 'scored': 5, 'pages': []}
    why = RR.whole_only(test)
    test['cjk_on_images'] = {
        'pages': sorted(named),
        'cjk_characters': {str(p): 14 for p in named},
        'cjk_distinct': {str(p): 12 for p in named},
        'found_by': {str(p): 'glossary page' for p in named},
        'signal': 'weak' if weak and set(weak) == set(named) else 'strong',
        **({'weak_pages': sorted(weak)} if weak else {}),
    }
    if weak:
        test['cjk_probe'] = {'possible_together': sorted(weak)}
    j = {
        'status': 'stopped',
        'summary': 'CJK text the existing OCR text lacks (page 5, 9)',
        'original': {'pages': pages, 'sha256': '0' * 64},
        'settings': {'REOCR': False, 'REOCR_PAGES': [], 'KEEP_CJK_PAGES': list(kept)},
        'triage': {
            'counts': {'ocr-layer': len(layer), 'text': 1},
            'pages': {'ocr-layer': layer, 'text': [pages], 'image-only': []},
        },
        'ocr_layer_test': test,
        'flags': [{'what': 'OCR layer: CJK missing', 'why': '…', 'pages': sorted(named), 'check': True}],
        'reocr_suggested': {'why': ['cjk'], 'pages': sorted(named)},
        'reread': {
            'offer': 'book' if why else 'pages',
            **({'offer_why': why} if why else {}),
            'proposed': {str(k): v for k, v in RR.proposal(named, layer, [], kept).items()},
            'asked': [],
            'kept': list(kept),
        },
    }
    (R / '_intake').mkdir(parents=True, exist_ok=True)
    (R / '_intake' / 'intake.json').write_text(json.dumps(j))


def one_run(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra'])
    s = settings(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    j = NR.start_estimate(s, [], BK.listing(s)[0]['key'], 'First')
    jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    R = setup / 'runs' / 'bk' / 'First'
    stopped(R)
    return s, R


def test_a_runs_page_sends_only_the_chosen_pages(setup, monkeypatch):
    s, R = one_run(setup, monkeypatch)
    say = lambda body, lang='chi_tra+eng': NR.answer_language(s, 'bk/First', str(R), lang, '', True, body)
    with pytest.raises(ValueError, match='Choose which pages'):
        say({})  # never the whole PDF by silence
    with pytest.raises(ValueError, match='Choose which pages'):
        say(None)
    assert not (R / '_intake' / LG.STOP_ANSWER_FILE).exists()
    a = say({'scope': 'pages', 'pages': '4-6, 9'})
    assert (
        a['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'chi_tra+eng', 'REOCR_PAGES': '4-6,9'}
        and 'pages 4-6, 9' in a['what']
        and 'REOCR' not in a['env_set']
    )
    jobs.update(s['jobs'], a['id'], status='done')
    assert NR.again_estimate(s, 'bk/First', str(R))['env_set']['REOCR_PAGES'] == '4-6,9'  # kept by the next estimate
    assert 'REOCR_PAGES' in config.JOB_ENV and config.child_env(s, {'REOCR_PAGES': '4-6,9'})['REOCR_PAGES'] == '4-6,9'


def test_the_whole_pdf_and_a_page_taken_out(setup, monkeypatch):
    s, R = one_run(setup, monkeypatch)
    a = NR.answer_language(s, 'bk/First', str(R), 'jpn+eng', '', True, {'scope': 'book'})
    assert a['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'jpn+eng', 'REOCR': '1'}
    jobs.update(s['jobs'], a['id'], status='failed', exit=3)
    a = NR.answer_language(s, 'bk/First', str(R), 'jpn+eng', '', True, {'scope': 'pages', 'pages': '5'})
    assert a['env_set'] == {'ESTIMATE': '1', 'OCR_LANG': 'jpn+eng', 'REOCR_PAGES': '5', 'KEEP_CJK_PAGES': '9'}
    k = json.loads((R / '_intake' / LG.CJK_KEEP_FILE).read_text())
    w = json.loads((R / '_intake' / LG.STOP_ANSWER_FILE).read_text())
    assert k['pages'] == [9] and (w['scope'], w['pages'], w['kept']) == ('pages', [5], [9])


def test_a_batch_row_carries_the_pages_to_the_batch_run_and_through_the_trash(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra'])
    s = settings(setup)
    for n in 'abc':
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'):
        jobs.update(s['jobs'], j['id'], status='failed', exit=3)
    B = setup / 'runs' / 'batches' / 'Spring'
    [stopped(B / n) for n in 'abc']
    with pytest.raises(ValueError, match='Choose which pages'):
        BT.answer_language(s, 'Spring', 'a', 'jpn+eng', '', True, {})
    ja = BT.answer_language(s, 'Spring', 'a', 'jpn+eng', '', True, {'scope': 'pages', 'pages': '4-5'})
    jb = BT.answer_language(s, 'Spring', 'b', 'jpn+eng', '', True, {'scope': 'book'})
    jc = BT.answer_language(s, 'Spring', 'c', LG.KEEP, '', True, {})
    assert (
        (ja['env_set'].get('REOCR_PAGES'), ja['env_set'].get('KEEP_CJK_PAGES'), 'REOCR' in ja['env_set'])
        == ('4-5', '9', False)
        and jb['env_set']['REOCR'] == '1'
        and jc['env_set']['KEEP_CJK_PAGES'] == '5,9'
    )
    meta = json.load(open(BT.meta_path(s, 'Spring')))
    assert (
        meta['reocr_pages'] == {'a': [4, 5]}
        and meta['reocr'] == {'b': True}
        and meta['keep'] == {'a': [9], 'c': [5, 9]}
    )
    rows = [l for l in (B / 'ocr_langs.tsv').read_text().splitlines() if not l.startswith('#')]
    assert rows == ['a\tjpn+eng\t-\t9\t4,5', 'b\tjpn+eng\t1\t-', 'c\t-\t-\t5,9']
    src = open(os.path.join(config.PIPELINE, 'batch_api.sh'), encoding='utf-8').read()
    i = src.index('if [[ -f $B/ocr_langs.tsv ]]; then while')
    part = src[i : src.index('fi', src.index('done < "$B/ocr_langs.tsv"')) + 2]
    part = part.replace("$'" + '"' + "'" + '"' + "'\\t'" + '"' + "'" + '"' + "'", "$'\\t'")
    for n, want in (('a', '-|9|4,5'), ('b', '1|-|-'), ('c', '-|5,9|-')):
        got = subprocess.run(
            [
                'bash',
                '-c',
                'unset OCR_LANG REOCR KEEP_CJK_PAGES REOCR_PAGES; '
                + part
                + '; echo "${REOCR:--}|${KEEP_CJK_PAGES:--}|${REOCR_PAGES:--}"',
            ],
            env={**os.environ, 'B': str(B), 'name': n},
            capture_output=True,
            text=True,
        ).stdout.strip()
        assert got == want
    jobs.update(
        s['jobs'], ja['id'], status='failed', exit=3
    )  # the other answer later: the first one doesn't stay beside it
    j2 = BT.answer_language(s, 'Spring', 'a', 'jpn+eng', '', True, {'scope': 'book'})
    assert j2['env_set']['REOCR'] == '1' and 'REOCR_PAGES' not in j2['env_set']
    jobs.update(s['jobs'], j2['id'], status='failed', exit=3)
    BT.answer_language(s, 'Spring', 'a', 'jpn+eng', '', True, {'scope': 'pages', 'pages': '5, 9'})
    saved = BT.book_lines(s, 'Spring', ['a', 'b'])
    mp = BT.meta_path(s, 'Spring')
    meta = json.load(open(mp))
    before = {k: dict(meta.get(k) or {}) for k in BT.STOP_ANSWERS}
    BT.forget_books(s, 'Spring', ['a', 'b'], [{'name': n, 'cost_usd': 0} for n in 'ab'])
    meta = json.load(open(mp))
    assert not any('a' in (meta.get(k) or {}) or 'b' in (meta.get(k) or {}) for k in BT.STOP_ANSWERS)
    BT.restore_books(s, 'Spring', saved)
    meta = json.load(open(mp))
    assert {k: meta.get(k) or {} for k in BT.STOP_ANSWERS} == before


def test_a_batch_refuses_one_books_pages_for_every_book(tmp_path):
    r = subprocess.run(
        ['bash', os.path.join(config.PIPELINE, 'batch_api.sh'), 'x', str(tmp_path)],
        env={**os.environ, 'AUTO': '1', 'REOCR_PAGES': '5', 'RUNS_DIR': str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert r.returncode == 1 and 'pages of one book' in r.stdout
