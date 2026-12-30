"""Checklist 1.2, 3.7: Chinese, Japanese or Korean text in a PDF whose every page is read by OCR (FORCE_OCR=1 on an unusable text layer).

intake.main runs for real, on made-up pages: the choice of the language, the plan, and the check of the OCR text. Made up are Tesseract's
readings, the verdict on the text layer, and OCRmyPDF, whose PDF here is a copy of the original. A full run ends after its OCR checks."""

import shutil, sys, zlib
import pikepdf, pytest
import intake
from lib import prepinput
from lib.intake_language import OSD_CJK_CONF
from pikepdf import Dictionary, Name
from test_cjkpages import NOTHING, STRONG

ENV = ('OCR_LANG', 'REOCR', 'REOCR_PAGES', 'KEEP_CJK_PAGES', 'INTAKE_REUSE', 'FORCE_OCR', 'OCR')
ALL_PACKS = ('eng', 'fra', 'osd', 'chi_sim', 'chi_tra', 'jpn', 'kor')
ENGLISH = 'the harbor report lists every ship and its cargo for the year'
HAN = '東京港船山川大学'
SCAN, LAYER = object(), object()  # a page image alone, and one with an earlier tool's hidden text
FOUND = 'Chinese, Japanese or Korean text was found'


def unicode_font(pdf, text):
    """A font for text's characters, whose codes only its ToUnicode map explains: (the font, {character: its code})."""
    codes = {ch: k for k, ch in enumerate(sorted(set(text)), 1)}
    rows = ''.join(f'<{k:04x}> <{ch.encode("utf-16-be").hex()}>\n' for ch, k in codes.items())
    cmap = (
        '/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Made def /CMapType 2 def\n'
        f'1 begincodespacerange <0000> <ffff> endcodespacerange\n{len(codes)} beginbfchar\n{rows}endbfchar\n'
        'endcmap end end'
    )
    descendant = Dictionary(
        Type=Name.Font,
        Subtype=Name.CIDFontType2,
        BaseFont=Name.Made,
        CIDSystemInfo=Dictionary(Registry=b'Adobe', Ordering=b'Identity', Supplement=0),
        DW=600,
    )
    font = Dictionary(
        Type=Name.Font,
        Subtype=Name.Type0,
        BaseFont=Name.Made,
        Encoding=Name('/Identity-H'),
        DescendantFonts=pikepdf.Array([pdf.make_indirect(descendant)]),
        ToUnicode=pdf.make_stream(cmap.encode()),
    )
    return pdf.make_indirect(font), codes


def write_pdf(path, pages):
    """pages: a page's own text, SCAN or LAYER, in page order."""
    pdf = pikepdf.new()
    font, codes = unicode_font(pdf, ENGLISH + ''.join(p for p in pages if isinstance(p, str)))
    for page in pages:
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg.Resources = Dictionary(Font=Dictionary(F1=font))
        drawn = b''
        if not isinstance(page, str):
            pg.Resources.XObject = Dictionary(
                Im0=pdf.make_stream(
                    zlib.compress(b'\xff' * 30000),
                    Type=Name.XObject,
                    Subtype=Name.Image,
                    Width=100,
                    Height=100,
                    ColorSpace=Name.DeviceRGB,
                    BitsPerComponent=8,
                    Filter=Name.FlateDecode,
                )
            )
            drawn = b'q 612 0 0 792 0 0 cm /Im0 Do Q '
        if page is not SCAN:
            line = ''.join(f'{codes[ch]:04x}' for ch in (ENGLISH if page is LAYER else page)).encode()
            drawn += b'BT %d Tr /F1 10 Tf ' % (3 if page is LAYER else 0)
            drawn += b''.join(b'1 0 0 1 72 %d Tm <%s> Tj ' % (720 - 16 * k, line) for k in range(20)) + b'ET'
        pg.Contents = pdf.make_stream(drawn)
    pdf.save(path)


@pytest.fixture
def intake_of(tmp_path, monkeypatch):
    """run(pages, plan=…, …, OCR_LANG=…) -> the finished run (intake.IntakeRun), with its exit code as job.code and what
    prepinput.save was given as job.given."""
    made = []

    def run(pages, plan=True, verdict='unusable', packs=ALL_PACKS, osd=(None, None), probe=None, kept=None, **env):
        out = tmp_path / f'out{len(made)}'
        src = tmp_path / f's{len(made)}.pdf'
        write_pdf(src, pages)
        at = {'given': []}

        def tools():
            return {'tesseract': '5.5.3', 'tesseract_langs': sorted(packs), 'ocrmypdf': '17.0.0', 'java': 21}

        def render(doc, i, dpi, path, *a, **k):
            open(path, 'wb').close()

        def text_layer(job):
            at['job'] = job
            job.tt = job.rec['text_test'] = {'pages': [], 'verdict': verdict, 'median_cer': 0.4}

        def working_copy(job):
            job.cur = str(src)

        def ocr(job):
            job.ocr_out = str(tmp_path / f'ocr{len(made)}.pdf')
            shutil.copyfile(src, job.ocr_out)

        def sort_pages(job):
            sort_ocr_pages(job)
            if kept is not None:
                job.rec['ocr']['pages_with_ocr_text'] = kept

        def save(path, outd, dropped, cjk=None):
            at['given'].append(cjk)

        script, confidence = osd
        monkeypatch.setattr(intake, 'tool_versions', tools)
        monkeypatch.setattr(intake, 'render', render)
        monkeypatch.setattr(
            intake,
            'osd_detail',
            lambda img, env=None: {'script': script, 'orient_conf': confidence, 'script_conf': confidence},
        )
        monkeypatch.setattr(
            intake, 'probe_each', lambda ps, img_of, langs, n: ((p, (probe or {}).get(p, NOTHING)) for p in ps)
        )
        monkeypatch.setattr(intake.sideways, 'find', lambda *a, **k: None)
        monkeypatch.setattr(intake, 'check_text_layer', text_layer)
        monkeypatch.setattr(intake, 'check_ocr_layer', lambda job: None)
        monkeypatch.setattr(intake, 'make_working_copy', working_copy)
        monkeypatch.setattr(intake, 'run_ocr', ocr)
        monkeypatch.setattr(intake, 'sort_ocr_pages', sort_pages)
        monkeypatch.setattr(intake, 'compare_with_old_layer', lambda job: None)
        monkeypatch.setattr(intake, 'strip_ocr_layer', lambda path, ps: None)
        monkeypatch.setattr(intake, 'flag_hawaiian', lambda job: 0)  # the step after the OCR checks: the run ends here
        monkeypatch.setattr(prepinput, 'save', save)
        for k in ENV:
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        monkeypatch.setattr(sys, 'argv', ['intake.py', str(src), str(out)] + ['--plan-only'] * plan)
        made.append(out)
        code = intake.main()
        job = at['job']
        job.code, job.given = code, at['given']
        return job

    sort_ocr_pages = intake.sort_ocr_pages
    return run


def flags(job, what):
    return [f for f in job.rec['flags'] if f['what'] == what]


def warnings(job):
    """The "OCR language" flags about text found; one about a pack that isn't installed has the same name."""
    return [f for f in flags(job, 'OCR language') if f['why'].startswith(FOUND)]


both_runs = pytest.mark.parametrize('plan', [True, False], ids=['plan-only', 'full-run'])


# ------------------------------------------------------------------ every page read by OCR
@both_runs
@pytest.mark.parametrize('lang', [None, 'eng', 'fra', 'fra+eng'])
def test_chinese_characters_in_the_text_layer_are_flagged_on_every_page(intake_of, plan, lang):
    job = intake_of([ENGLISH, HAN, SCAN], plan, FORCE_OCR='1', **({'OCR_LANG': lang} if lang else {}))
    assert job.code == 0 and job.plan['ocr_mode'] == 'force'
    (f,) = warnings(job)
    assert f['pages'] == [1, 2, 3] and f['check'] is True
    assert f'({lang or "eng"})' in f['why']  # the language OCR uses, whatever it is
    assert len(flags(job, 'Force OCR')) == 1


def test_a_full_run_flags_only_the_pages_that_keep_ocr_text(intake_of):
    job = intake_of([HAN, ENGLISH, SCAN], plan=False, kept=[1, 3], FORCE_OCR='1')
    assert job.plan['ocr_pages'] == [1, 2, 3]
    assert [f['pages'] for f in warnings(job)] == [[1, 3]]


def test_the_warning_stays_on_record_when_the_check_after_ocr_stops_the_pdf(intake_of, monkeypatch):
    differs = {'page_count': None, 'pixels': [1], 'text': []}
    monkeypatch.setattr(intake, 'compare', lambda *a, **k: dict(differs))
    job = intake_of([HAN, ENGLISH], plan=False, FORCE_OCR='1')
    assert job.code == 1 and job.rec['status'] == 'failed'
    assert [f['pages'] for f in warnings(job)] == [[1, 2]]


@both_runs
@pytest.mark.parametrize('script', ['Japanese', 'Katakana', 'Korean', 'Hangul', 'Han'])
def test_a_script_read_on_a_scanned_page_is_flagged(intake_of, plan, script):
    job = intake_of([ENGLISH, SCAN], plan, osd=(script, OSD_CJK_CONF), FORCE_OCR='1')
    assert [f['pages'] for f in warnings(job)] == [[1, 2]]


@both_runs
@pytest.mark.parametrize('script', ['Japanese', 'Korean', 'Han'])
def test_a_script_read_with_too_little_confidence_is_not_flagged(intake_of, plan, script):
    job = intake_of([ENGLISH, SCAN], plan, osd=(script, OSD_CJK_CONF - 0.1), FORCE_OCR='1')
    assert job.plan['ocr_mode'] == 'force' and not warnings(job)


@both_runs
@pytest.mark.parametrize('lang', ['chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'])
def test_an_installed_pack_for_the_language_needs_no_warning(intake_of, plan, lang):
    job = intake_of([HAN, SCAN], plan, osd=('Korean', 9.0), FORCE_OCR='1', OCR_LANG=lang)
    assert job.plan['ocr_mode'] == 'force' and job.ocr_lang == lang and not flags(job, 'OCR language')


@both_runs
def test_a_pack_used_only_for_the_text_layer_test_does_not_count(intake_of, plan):
    job = intake_of([ENGLISH, SCAN], plan, osd=('Japanese', 9.0), FORCE_OCR='1')
    assert (job.score_lang, job.ocr_lang, job.cjk_pack) == ('eng+jpn', 'eng', True)
    assert len(warnings(job)) == 1


@both_runs
def test_a_pack_asked_for_but_not_installed_is_flagged_twice(intake_of, plan):
    job = intake_of([HAN], plan, packs=('eng', 'osd'), FORCE_OCR='1', OCR_LANG='jpn')
    assert job.ocr_lang == 'eng'
    (missing, found) = flags(job, 'OCR language')
    assert 'no language pack for jpn' in missing['why'] and 'pages' not in missing
    assert [found] == warnings(job) and found['pages'] == [1] and '(eng)' in found['why']


@both_runs
def test_a_pdf_without_such_text_has_no_warning(intake_of, plan):
    job = intake_of([ENGLISH, SCAN], plan, osd=('Latin', 12.0), FORCE_OCR='1')
    assert len(flags(job, 'Force OCR')) == 1 and not flags(job, 'OCR language')


def test_no_page_with_ocr_text_has_no_warning(intake_of):
    job = intake_of([HAN, ENGLISH], plan=False, kept=[], FORCE_OCR='1')
    assert job.cjk_found is True and not warnings(job)


# ------------------------------------------------------------------ the other ways: nothing of the above
def test_an_unusable_text_layer_without_the_setting_stops_as_before(intake_of):
    job = intake_of([HAN, SCAN])
    assert job.code == 3 and job.rec['status'] == 'stopped'
    assert flags(job, 'Text layer unusable') and not flags(job, 'Force OCR') and not warnings(job)


@both_runs
def test_a_usable_text_layer_is_never_replaced(intake_of, plan):
    job = intake_of([HAN, ENGLISH], plan, verdict='usable', FORCE_OCR='1')
    assert job.plan['ocr_mode'] is None and job.plan['ocr_pages'] == []
    assert job.cjk_found is True and not flags(job, 'Force OCR') and not warnings(job)


@pytest.mark.parametrize('force', [{}, {'FORCE_OCR': '1'}], ids=['not set', 'set'])
def test_a_doubtful_text_layer_is_never_replaced_and_nothing_says_that_it_could_be(intake_of, force):
    """FORCE_OCR=1 acts on an unusable text layer only."""
    job = intake_of([ENGLISH, ENGLISH], verdict='doubtful', **force)
    assert job.plan['ocr_mode'] is None and job.plan['ocr_pages'] == []
    ((why, check),) = [(f['why'], f['check']) for f in flags(job, 'Text layer') if 'partly disagree' in f['why']]
    assert check and why.endswith(': a person should compare a few pages')
    assert not any('FORCE_OCR' in f'{f["what"]} {f.get("why")}' for f in job.rec['flags'])


def test_ocr_turned_off_has_no_warning(intake_of):
    job = intake_of([HAN, SCAN], verdict='usable', OCR='off')
    assert job.plan['ocr_mode'] is None and flags(job, 'OCR off') and not warnings(job)


@pytest.mark.parametrize('force', [{}, {'FORCE_OCR': '1'}], ids=['unset', 'set'])
def test_ocr_of_the_scanned_pages_alone_keeps_the_count_of_each_page(intake_of, force):
    few = dict(NOTHING, cn=2, n60=1)  # below the check's own limit, and counted
    job = intake_of([HAN, SCAN, SCAN], plan=False, verdict='usable', probe={2: few}, **force)
    assert job.code == 0 and job.plan['ocr_mode'] == 'skip' and job.plan['ocr_pages'] == [2, 3]
    assert job.given == [{2: 2, 3: 0}] and job.cjk_found is True
    assert not flags(job, 'Force OCR') and not warnings(job)


def test_pages_read_again_keep_the_count_of_each_page(intake_of):
    job = intake_of(
        [ENGLISH, LAYER, SCAN], plan=False, verdict='usable', probe={2: STRONG}, REOCR='1', OCR_LANG='jpn+eng'
    )
    assert job.code == 0 and job.plan['ocr_mode'] == 'redo' and job.plan['reocr_pages'] == [2]
    assert job.given == [{2: 60, 3: 0}] and job.cjk_found is False
    assert not flags(job, 'Force OCR') and not warnings(job)


def test_counts_of_zero_are_no_text_found(intake_of):
    job = intake_of([ENGLISH, SCAN, SCAN], plan=False, verdict='usable')
    assert job.cjk_seen == {2: 0, 3: 0} and job.given == [job.cjk_seen]  # not empty, so true as a condition
    assert job.cjk_found is False
    intake.flag_language(job, [2, 3])
    assert not warnings(job)


def test_scanned_pages_with_such_text_still_stop_for_the_language(intake_of):
    job = intake_of([ENGLISH, SCAN], verdict='usable', probe={2: STRONG})
    assert job.code == 3 and [f['pages'] for f in flags(job, 'OCR language needed')] == [[2]]
    assert not warnings(job)
