"""#227 (checklist 3.1, 3.7): from intake's stop to the pages read again: the stop's words for weak and strong signals, the pages offered, the person's
answer (webapp/lang.py answer) and what intake then accepts. intake.main runs for real up to its plan; Tesseract is replaced by made-up readings.
The reading itself is tested with the real tools in tools/intake_cases.py --full."""

import json, re, sys
import pikepdf, pytest
import intake
from lib import reread as RR
from webapp import lang as LG, failures as FL
from test_cjkpages import NOTHING, STRONG, WEAK, scanned_with_a_layer

PACKS = ('chi_tra', 'chi_sim', 'jpn', 'kor')
ENV = ('OCR_LANG', 'REOCR', 'REOCR_PAGES', 'KEEP_CJK_PAGES', 'INTAKE_REUSE', 'FORCE_OCR', 'OCR')


@pytest.fixture
def book(tmp_path, monkeypatch):
    """run(values, OCR_LANG=…) -> (exit code, intake.json) of a 12-page scan with an English OCR layer and one page of its own text (PDF 13)."""
    scanned_with_a_layer(tmp_path / 's.pdf', 12)
    with pikepdf.open(tmp_path / 's.pdf', allow_overwriting_input=True) as pdf:
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg.Resources = pikepdf.Dictionary(
            Font=pikepdf.Dictionary(
                F1=pikepdf.Dictionary(
                    Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica
                )
            )
        )
        pg.Contents = pdf.make_stream(
            b'BT /F1 11 Tf '
            + b''.join(
                b'1 0 0 1 72 %d Tm (this page was typeset and never scanned at all) Tj ' % (720 - 16 * k)
                for k in range(20)
            )
            + b'ET'
        )
        pdf.save()
    R = tmp_path / 'run'
    out = R / '_intake'
    R.mkdir()
    now = {'packs': PACKS, 'verdict': None}
    monkeypatch.setattr(
        intake,
        'tool_versions',
        lambda: {'tesseract': '5.5.3', 'tesseract_langs': sorted(('eng',) + tuple(now['packs']))},
    )
    monkeypatch.setattr(intake, 'run', lambda cmd, **kw: type('R', (), {'returncode': 0, 'stdout': '', 'stderr': ''})())
    monkeypatch.setattr(
        intake, 'scan_page_is_text', lambda doc, i: (False, 0)
    )  # every page looks like a picture: all are read
    monkeypatch.setattr(intake, 'LAYER_FIGURE_CJK_SAMPLE', 99)
    real = RR.whole_only
    monkeypatch.setattr(
        RR, 'whole_only', lambda t: real({'verdict': now['verdict'], 'scored': 5} if now['verdict'] else {})
    )

    def run(values, packs=PACKS, verdict=None, plan=True, **env):
        now.update(packs=packs, verdict=verdict)
        asked = []

        def probe_each(pages, img_of, langs, n):
            for i in pages:
                asked.append(i)
                yield i, values.get(i, NOTHING)

        monkeypatch.setattr(intake, 'probe_each', probe_each)
        for k in ENV:
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        monkeypatch.setattr(sys, 'argv', ['intake.py', str(tmp_path / 's.pdf'), str(out)] + ['--plan-only'] * plan)
        code = intake.main()
        run.read = asked
        return code, json.loads((out / 'intake.json').read_text(encoding='utf-8'))

    run.R = R
    run.out = out
    return run


def ask(book, monkeypatch, langs=('eng', 'chi_tra', 'jpn')):
    monkeypatch.setattr(LG.BK, 'installed_langs', lambda s: list(langs))
    return LG.question({}, str(book.R), js=[])


# ------------------------------------------------------------------ four weak pages (F8)
def test_three_weak_pages_are_a_notice_and_four_stop_the_run_with_may_show(book, monkeypatch):
    code, j = book({p: WEAK for p in (2, 5, 8)})
    assert (
        code == 0 and j['status'] == 'planned' and 'reread' not in j and not (j['ocr_layer_test'].get('cjk_on_images'))
    )
    assert [f['pages'] for f in j['flags'] if f['what'] == 'OCR layer: possible CJK'] == [[2, 5, 8]]
    code, j = book({p: WEAK for p in (2, 5, 8, 11)})
    c = j['ocr_layer_test']['cjk_on_images']
    assert (
        code == 3
        and c['signal'] == 'weak'
        and c['weak_pages'] == c['pages'] == [2, 5, 8, 11]
        and c['weak_together'] == 4
    )
    why = next(f['why'] for f in j['flags'] if f['what'] == 'OCR layer: CJK missing')
    assert 'may show' in why and 'weak' in why and '4 or more' in why
    assert 'may lack' in j['summary'] and 'the existing OCR text lacks' not in j['summary']
    q = ask(book, monkeypatch)
    said = ' '.join(q['evidence'])
    assert (
        q['weak']
        and 'may show' in said
        and 'this PDF has 4, and 4 or more do' in said
        and 'that the existing OCR text lacks. It can' not in said
        and all(f['weak'] for f in q['found'])
    )
    assert [c_[0] for c_ in q['choices']][0] == LG.KEEP and any(
        'jpn' in c_[0] for c_ in q['choices']
    )  # language and Keep stay


def test_one_page_read_twice_counts_once_and_a_weak_neighbor_is_not_counted(book):
    """Several characters or several searches on one page are one page; a weak page found only because it stands next to another isn't one of the four."""
    code, j = book({7: dict(WEAK, n60=48, d60=44)})
    assert code == 0
    h, _, rec = intake.layer_cjk_hits(
        [1, 7],
        lambda: [7, 1],
        set(),
        None,
        lambda pages: iter([(i, WEAK if i == 7 else NOTHING) for i in pages]),
        glossary=lambda: [7],
        marks=lambda: [7],
        layer=range(1, 13),
    )
    assert not h and rec['possible']['pages'] == [7]


def test_a_strong_page_is_told_apart_from_the_weak_ones_beside_it(book, monkeypatch):
    code, j = book({5: STRONG, 6: WEAK})
    c = j['ocr_layer_test']['cjk_on_images']
    q = ask(book, monkeypatch)
    assert code == 3 and c['signal'] == 'strong' and 'lacks' in j['summary'] and 'weak' not in q
    assert [f.get('weak', False) for f in q['found']] == ([False, True] if c['pages'] == [5, 6] else [False])


def test_kept_weak_pages_do_not_count_toward_the_four_again(book):
    weak = {p: WEAK for p in (2, 5, 8, 11)}
    assert book(weak)[0] == 3
    code, j = book({**weak, 3: WEAK}, KEEP_CJK_PAGES='2,5,8,11')
    assert (
        code == 0 and j['ocr_layer_test']['cjk_kept']['pages'] == [2, 5, 8, 11] and not {2, 5, 8, 11} & set(book.read)
    )


def test_without_the_language_packs_nothing_is_called_clean(book):
    code, j = book({p: STRONG for p in (2, 5)}, packs=())
    assert code == 0 and not book.read and any('CJK not checked' in f['what'] for f in j['flags'])


def test_a_record_of_an_earlier_version_is_still_asked_about(book, monkeypatch):
    book({p: WEAK for p in (2, 5, 8, 11)})
    p = book.out / 'intake.json'
    j = json.loads(p.read_text())
    j.pop('reread')
    c = j['ocr_layer_test']['cjk_on_images']
    for k in ('signal', 'weak_pages', 'weak_together'):
        c.pop(k, None)
    j['settings'].pop('REOCR_PAGES')
    p.write_text(json.dumps(j))
    q = ask(book, monkeypatch)
    assert (
        q['weak'] and q['reread']['offer'] == 'pages' and q['reread']['pages'] == '1-12'
    )  # round 2 kept possible_together
    j['ocr_layer_test']['cjk_probe'].pop('possible_together')
    p.write_text(json.dumps(j))
    assert 'weak' not in ask(book, monkeypatch)


def test_the_failure_card_says_may(book):
    book({p: WEAK for p in (2, 5, 8, 11)})
    src = open(FL.__file__, encoding='utf-8').read()
    assert "'C5w'" in src and 'CJK text the existing OCR text may lack' in src


# ------------------------------------------------------------------ the pages offered and the answer
def test_the_stop_offers_the_pages_found_with_their_neighbors(book, monkeypatch):
    code, j = book({5: STRONG, 9: STRONG})
    assert code == 3 and j['reread']['proposed'] == {
        '4': RR.NEXT,
        '5': RR.NAMED,
        '6': RR.NEXT,
        '8': RR.NEXT,
        '9': RR.NAMED,
        '10': RR.NEXT,
    }
    assert 'REOCR_PAGES=4-6,8-10' in j['summary'] and 'KEEP_CJK_PAGES=5,9' in j['summary']
    o = ask(book, monkeypatch)['reread']
    assert (o['offer'], o['pages'], o['whole'], o['last']) == (
        'pages',
        '4-6, 8-10',
        12,
        13,
    ) and 'PDF 5, 9: found by the check.' in o['lines'][0]


def answer(book, monkeypatch, lang, body, env_set=None):
    q = ask(book, monkeypatch)
    return LG.answer(None, str(book.R), q, lang, 'Chinese', body, 'Kim Lee', env_set)


def test_the_persons_pages_reach_intake(book, monkeypatch):
    v = {5: STRONG, 9: STRONG}
    book(v)
    a = answer(book, monkeypatch, 'chi_tra+eng', {'scope': 'pages', 'pages': '4-6, 8-10, 12'})
    assert a['env'] == {'OCR_LANG': 'chi_tra+eng', 'REOCR_PAGES': '4-6,8-10,12'} and 'pages 4-6, 8-10, 12' in a['words']
    code, j = book(v, **a['env'])
    assert (
        code == 0
        and j['plan']['ocr_mode'] == 'redo'
        and j['plan']['reocr_pages'] == [4, 5, 6, 8, 9, 10, 12] == j['settings']['REOCR_PAGES'] == j['reread']['asked']
    )
    assert intake.stop_answer(str(book.out), 'chi_tra+eng', [5, 9], [4, 5, 6, 8, 9, 10, 12])['by'] == 'Kim Lee'
    assert (
        intake.stop_answer(str(book.out), 'chi_tra+eng', [5, 9], [4, 5]) is None
        and intake.stop_answer(str(book.out), 'chi_tra+eng', [5, 9], []) is None
    )  # another selection, or the whole book
    assert intake.stop_answer(str(book.out), 'chi_tra+eng', [5, 9], [4, 5, 6, 8, 9, 10, 12], 'another file') is None


def test_a_page_taken_out_of_the_list_keeps_its_text(book, monkeypatch):
    v = {5: STRONG, 9: STRONG}
    book(v)
    a = answer(book, monkeypatch, 'chi_tra+eng', {'scope': 'pages', 'pages': '5'})
    assert (
        a['env'] == {'OCR_LANG': 'chi_tra+eng', 'REOCR_PAGES': '5', 'KEEP_CJK_PAGES': '9'}
        and 'kept on page 9' in a['words']
    )
    code, j = book(v, **a['env'])
    assert code == 0 and j['plan']['reocr_pages'] == [5] and j['reread']['kept'] == [9]


@pytest.mark.parametrize('how', ['pages', 'book'])
def test_a_kept_page_is_never_read_again_either_way(book, monkeypatch, how):
    v = {5: STRONG, 9: STRONG}
    book({5: STRONG})
    k = answer(book, monkeypatch, LG.KEEP, {})
    assert k['env'] == {'KEEP_CJK_PAGES': '5'}
    assert book(v, **k['env'])[0] == 3  # another page is found next
    with pytest.raises(ValueError, match='PDF 5 keeps its existing OCR text'):
        answer(book, monkeypatch, 'jpn+eng', {'scope': 'pages', 'pages': '5, 9'}, k['env'])
    a = answer(book, monkeypatch, 'jpn+eng', {'scope': how, 'pages': '8-10'}, k['env'])
    assert a['env']['KEEP_CJK_PAGES'] == '5' and (a['env'].get('REOCR') == '1') == (how == 'book')
    code, j = book(v, **a['env'])
    assert (
        code == 0
        and 5 not in j['plan']['reocr_pages']
        and j['plan']['reocr_pages'] == ([8, 9, 10] if how == 'pages' else [p for p in range(1, 13) if p != 5])
    )


@pytest.mark.parametrize(
    'body, why',
    [
        ({}, 'Choose which pages'),
        (None, 'Choose which pages'),
        ({'scope': 'all'}, 'Choose which pages'),
        ({'scope': 'pages'}, 'at least one page'),
        ({'scope': 'pages', 'pages': '5, 99'}, 'pages 1 to 13'),
        ({'scope': 'pages', 'pages': '5, 13'}, "PDF 13 isn't scanned"),
        ({'scope': 'pages', 'pages': 'five'}, "isn't a page number"),
    ],
)
def test_an_answer_that_cannot_be_followed_writes_nothing(book, monkeypatch, body, why):
    book({5: STRONG})
    before = sorted(p.name for p in book.out.iterdir())
    with pytest.raises(ValueError, match=re.escape(why)):
        answer(book, monkeypatch, 'jpn+eng', body)
    assert sorted(p.name for p in book.out.iterdir()) == before


def test_a_text_doubtful_throughout_is_read_again_as_a_whole(book, monkeypatch):
    v = {5: STRONG}
    code, j = book(v, verdict='doubtful')
    assert (
        code == 3 and j['reread']['offer'] == 'book' and 'REOCR=1' in j['summary'] and 'REOCR_PAGES' not in j['summary']
    )
    o = ask(book, monkeypatch)['reread']
    assert o['offer'] == 'book' and 'doubtful throughout' in o['why']
    with pytest.raises(ValueError, match='doubtful throughout'):
        answer(book, monkeypatch, 'jpn+eng', {'scope': 'pages', 'pages': '5'})
    assert answer(book, monkeypatch, 'jpn+eng', {'scope': 'book'})['env'] == {'OCR_LANG': 'jpn+eng', 'REOCR': '1'}
    code, j = book(v, verdict='doubtful', OCR_LANG='jpn+eng', REOCR_PAGES='5')
    assert code == 3 and 'only the whole PDF' in j['summary']


# ------------------------------------------------------------------ what intake refuses
@pytest.mark.parametrize(
    'env, why',
    [
        ({'REOCR_PAGES': '5'}, 'requires OCR_LANG'),
        ({'REOCR_PAGES': '5', 'OCR_LANG': 'jpn+eng', 'REOCR': '1'}, 'choose one'),
        ({'REOCR_PAGES': '5', 'OCR_LANG': 'jpn+eng', 'FORCE_OCR': '1'}, 'choose one'),
        ({'REOCR_PAGES': '99', 'OCR_LANG': 'jpn+eng'}, 'pages 1 to 13'),
        ({'REOCR_PAGES': '5-', 'OCR_LANG': 'jpn+eng'}, "isn't a page number"),
        ({'REOCR_PAGES': '13', 'OCR_LANG': 'jpn+eng'}, '13'),
        ({'REOCR_PAGES': '5', 'OCR_LANG': 'jpn+eng', 'KEEP_CJK_PAGES': '5'}, 'both'),
    ],
)
def test_a_selection_that_makes_no_sense_stops_before_any_work(book, env, why):
    book({5: STRONG})
    code, j = book({5: STRONG}, **env)
    assert (
        code == 3 and j['status'] == 'stopped' and why in j['summary'] and not (j.get('plan') or {}).get('reocr_pages')
    )


def test_another_choice_of_pages_never_uses_the_saved_intake(book, capsys):
    book({5: STRONG})
    p = book.out / 'intake.json'
    j = json.loads(p.read_text())
    j.update(status='done')
    j['settings'].update(OCR_LANG='jpn+eng', REOCR_PAGES=[5])
    j['result'] = {'pdf': None}
    p.write_text(json.dumps(j))
    code, _ = book({5: STRONG}, plan=False, INTAKE_REUSE='1', OCR_LANG='jpn+eng', REOCR_PAGES='5-6')
    assert code == 3 and 'another choice of pages (REOCR_PAGES)' in capsys.readouterr().out
    assert json.loads(p.read_text())['settings']['REOCR_PAGES'] == [5]  # the saved intake is as it was
    assert (
        book({5: STRONG}, plan=False, INTAKE_REUSE='1', OCR_LANG='jpn+eng', REOCR_PAGES='5')[0] == 0
        and book({5: STRONG}, plan=False, INTAKE_REUSE='1')[0] == 0
        and not book.read
    )


def test_the_record_of_another_pdf_allows_nothing(book):
    book({5: STRONG})
    p = book.out / 'intake.json'
    j = json.loads(p.read_text())
    j['original']['sha256'] = '0' * 64
    p.write_text(json.dumps(j))
    code, j = book({5: STRONG}, KEEP_CJK_PAGES='5')
    assert code == 3 and 'no CJK stop is recorded' in j['summary']
