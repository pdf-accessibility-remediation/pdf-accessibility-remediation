"""test_intake_rows.py (#227): what intake found about the OCR text reaches review.md, the overview and the review page before the OCR text is
approved, every page counted once; nothing is said when nothing was found, and earlier records say no more than they hold. Synthetic; no network.

    python -m pytest tests/test_intake_rows.py -q
"""

import json, os, re, subprocess, sys, urllib.request
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
from ports import serving  # noqa: E402
from test_review_group_approval import HERE, run_api  # noqa: E402
from test_review_sessions import ai_order, digest, up  # noqa: E402
import report_html as H  # noqa: E402
from lib import auditrows, glance, hiddenlines, intakerows as I, topics  # noqa: E402
from review import core, ocr as O, sessions as S  # noqa: E402

pages = lambda ps: ', '.join(f'PDF {p}' for p in sorted(set(ps)))
turn = lambda d: {'direction': d, 'known_words': 20}
PACKS = ['eng', 'chi_sim', 'chi_tra', 'jpn', 'kor']


def flag(what, why='', ps=()):
    return {'what': what, 'why': why, 'pages': list(ps)}


def scan(**more):
    """A scan whose own OCR text was kept."""
    return {
        'status': 'done',
        'original': {'file': 'boats.pdf', 'pages': 80},
        'settings': {},
        'tools': {'tesseract_langs': PACKS},
        'flags': [],
        'ocr': {},
        'ocr_layer_test': {'verdict': 'usable', 'pages': [], 'sideways_checked': True},
        **more,
    }


def mixed():
    """Two pages read again, beside pages that kept their own text."""
    it = scan()
    it['ocr_layer_test']['sideways'] = {
        'pages': {'17': turn(90), '18': turn(180), '30': turn(270)},
        'unclear': [40],
        'upright': [41],
        'not_looked_at': [70],
    }
    it['ocr'] = {
        'pages_with_ocr_text': [30, 31],
        'sideways': {'pages': {'31': turn(90)}, 'unclear': [30], 'upright': [], 'not_looked_at': []},
    }
    it['reread'] = {
        'scope': 'pages',
        'read': [30, 31],
        'kept': [],
        'left': 60,
        'proposed': {'30': 'named by the check', '32': 'next to a named page'},
        'notes': {
            '30': {'lost': ['12', '13'], 'changed': []},
            '31': {'lost': [], 'changed': ['8 → 3'], 'not_compared': 2},
        },
        'notes_total': {'lost': 2, 'changed': 1, 'kept': 37, 'not_compared': 2},
        'not_repaired': {'30': {'seen': 46, 'written': 7}},
        'unclear': {'31': {'seen': 0, 'written': 12}},
    }
    it['hawaiian_beside_english'] = [22, 24]
    it['flags'] = [
        flag('Hawaiian beside English', 'x', [22, 24]),
        flag('OCR layer: pages printed sideways', 'x', [17, 18]),
        flag('New OCR text: text in pieces', 'x', [30]),
        flag('OCR text read again: note numbers lost', 'x', [30]),
        flag('OCR text read again: not repaired', 'x', [30]),
        flag('OCR language', 'no CJK pack named'),
        flag('Something else', 'kept'),
    ]
    return it


rows = lambda it: {f['name']: f for f in I.findings(it, pages)}


# ---- the rows
def test_each_finding_has_its_own_row_with_pages_counts_and_reasons():
    f = rows(mixed())
    assert tuple(f) == tuple(
        n for n in I.NAMES if n not in (I.FIT, I.MARKS)
    )  # FIT: tests/test_language_fit.py; MARKS: below
    assert f[I.SIDEWAYS]['detail'] == '3 pages (PDF 17, PDF 18, PDF 31)'  # 30's old text is gone
    assert [ps for _, ps in f[I.SIDEWAYS]['lines']] == [[17], [18], [31]]
    assert 'upside down' in f[I.SIDEWAYS]['lines'][1][0] and I.NEW in f[I.SIDEWAYS]['lines'][2][0]
    assert (
        f[I.PIECES]['detail'] == '4 pages (PDF 30, PDF 40, PDF 41, PDF 70)'
        and 'not checked, because too many' in f[I.PIECES]['lines'][1][0]
    )
    assert f[I.NOTES]['detail'] == '3 of 40 compared (PDF 30, PDF 31)'
    assert [t for t, _ in f[I.NOTES]['lines']] == [
        'PDF 30: 12 and 13 may be lost',
        'PDF 31: 8 → 3 may be misread; 2 could not be compared',
    ]
    assert (
        f[I.MISSING]['lines'][0][0] == 'PDF 30: the new text holds 7 of about 46 characters the check read on the page'
        and 'saw none' in f[I.MISSING]['lines'][1][0]
    )
    assert (
        f[I.HAWAIIAN]['detail'] == '2 pages (PDF 22, PDF 24)'
        and [ps for _, ps in f[I.HAWAIIAN]['lines']] == [[22], [24]]
        and 'kahakō' in I.page_notes(mixed())[24][0]
    )
    assert [ps for _, ps in f[I.COVER]['lines']] == [[32], []] and '60 scanned pages' in f[I.COVER]['lines'][1][0]


def test_a_page_is_never_in_two_kinds_of_the_same_text():
    for it in (
        mixed(),
        scan(ocr={'sideways': {'pages': {'5': turn(90)}, 'unclear': [5, 6], 'upright': [6], 'not_looked_at': []}}),
    ):
        for name in (I.SIDEWAYS, I.PIECES):
            ps = [p for _, x in rows(it).get(name, {'lines': []})['lines'] for p in x]
            assert len(ps) == len(set(ps))
    assert rows(it)[I.SIDEWAYS]['lines'][0][1] == [5] and rows(it)[I.PIECES]['lines'][0][1] == [6]


thin = lambda d: {**turn(d), 'little_text': True}


def side(pages, **more):
    return {'pages': pages, 'unclear': [], 'upright': [], 'not_looked_at': [], **more}


def test_sideways_pages_with_little_text_have_their_own_words():
    """#227 (185s item 5): one row for every page printed sideways, and only what is true of each kind is said."""
    it = scan(ocr={'pages_with_ocr_text': [9], 'image_pages_without_text': [8], 'sideways': side({'8': thin(90)})})
    it['ocr_layer_test']['sideways'] = side({'4': thin(90), '5': thin(180), '9': thin(90)})
    f = rows(it)[I.SIDEWAYS]
    assert f['detail'] == '3 pages (PDF 4, PDF 5, PDF 8)'  # 9 was read by OCR since
    assert (
        f['lines']
        == [(f'Printed sideways, {I.LITTLE}: PDF 4, PDF 8', [4, 8]), (f'Printed upside down, {I.LITTLE}: PDF 5', [5])]
        and 'letters and digits' not in f['intro']
        and f['intro'].startswith('They have little')
    )
    n = I.page_notes(it)
    assert n[4] == n[8] == [f'printed sideways, {I.LITTLE}'] and 'upside down' in n[5][0] and 9 not in n
    it['ocr_layer_test']['sideways']['pages']['6'] = turn(90)
    f = rows(it)[I.SIDEWAYS]
    assert (
        [ps for _, ps in f['lines']] == [[6], [4, 8], [5]]
        and 'letters and digits in no order' in f['intro']
        and 'Others have little or no text' in f['intro']
    )
    it['flags'] = [
        flag('OCR layer: sideways pages with little text', 'x', [4, 5]),
        flag('New OCR text: sideways pages with little text', 'x', [8]),
        flag('OCR layer: direction not checked', 'x', [70]),
    ]
    assert I.said(it) == it['flags'][:2]
    it['ocr_layer_test']['sideways']['little_text_not_looked_at'] = [70]
    f = rows(it)
    assert (
        [ps for _, ps in f[I.COVER]['lines']] == [[70]]
        and 'direction of print was not checked' in f[I.COVER]['lines'][0][0]
        and I.said(it) == it['flags']
        and I.PIECES not in f
    )


def marked(ps=(12, 40), **more):
    it = scan(flags=[flag('OCR layer: marks on sample pages', 'x', ps)], **more)
    it['ocr_layer_test']['marks_on_pages'] = {'pages': list(ps), 'compared': 9}
    return it


def test_sample_pages_that_lack_printed_marks_are_named_and_no_more_is_claimed():
    """#227 (185s item 7): a suspicion about single sample pages. The OCR text isn't flagged by it, so nothing more is asked before "Ready to Ship?"."""
    it = marked()
    (f,) = I.findings(it, pages)
    assert (
        f['name'] == I.MARKS
        and f['detail'] == '2 pages (PDF 12, PDF 40)'
        and [ps for _, ps in f['lines']] == [[12], [40]]
    )
    assert (
        f['intro'].startswith('on 2 of the 9 sample pages compared')
        and 'seems to show' in f['intro']
        and 'other pages may lack them too' in f['intro']
    )
    assert I.said(it) == it['flags'] and set(I.page_notes(it)) == {12, 40}
    assert (
        glance.ocr_layer_flagged(it) == glance.ocr_layer_flagged(scan())
        and glance.ocr_layer_finding(it) == glance.ocr_layer_finding(scan())
        and glance.marks_missing(it) is None
    )


def test_marks_on_pages_read_again_or_in_a_flagged_text_are_not_named():
    it = marked(reread={'read': [12]})
    assert [ps for _, ps in rows(it)[I.MARKS]['lines']] == [[40]] and set(I.page_notes(it)) == {40}
    assert I.MARKS not in rows(marked(ocr={'pages_with_ocr_text': [12, 40]}))
    it = marked()
    it['ocr_layer_test']['diacritics'] = {'marked_vowels_ocr': 90, 'marked_vowels_layer': 0, 'pages': [12]}
    assert I.MARKS not in rows(it)


def older(rows_):
    """An intake from before `marks_on_pages`: each sample page's own counts, (page, marked vowels in the new reading, in the text)."""
    it = scan()
    it['ocr_layer_test']['pages'] = [
        {'page': p, 'marked_vowels_ocr': a, 'marked_vowels_layer': b} for p, a, b in rows_
    ] + [{'page': 99, 'verdict': 'not scored'}]
    return it


def test_an_older_intake_gives_the_row_from_the_counts_it_saved():
    """#227 (273, D38): the row was lost whenever an old intake was used again."""
    it = older([(12, 5, 0), (40, 4, 0), (41, 30, 3), (42, 31, 3)])
    f = rows(it)[I.MARKS]
    assert (
        [ps for _, ps in f['lines']] == [[12], [42]]
        and f['intro'].startswith('on 2 of the 4 sample pages compared')
        and set(I.page_notes(it)) == {12, 42}
    )
    assert [ps for _, ps in next(f for f in I.findings(it, pages, skip=[12]) if f['name'] == I.MARKS)['lines']] == [
        [42]
    ] and set(I.page_notes(it, [12])) == {42}  # a math font: its signs are no marks
    it['reread'] = {'read': [12, 42]}
    assert I.MARKS not in rows(it)
    it = older([(12, 50, 0)])
    it['ocr_layer_test']['diacritics'] = {'pages': [12]}
    assert I.MARKS not in rows(it)


def test_marks_that_made_no_difference_to_the_reading_name_no_page():
    """#227 (273r): 5 marks read inside a drawing, on a page that prints none in its text."""
    it = older([(12, 5, 0), (40, 5, 0), (41, 5, 0)])
    for r, d, n in zip(it['ocr_layer_test']['pages'], (0, 0.003, 0), (1850, 1850, 9000)):
        r.update(cer=0.091, cer_with_marks=round(0.091 + d, 3), chars=n)
    assert [ps for _, ps in rows(it)[I.MARKS]['lines']] == [
        [40],
        [41],
    ] and 'a drawing can look like such marks' in rows(it)[I.MARKS]['intro']


def test_an_intake_that_made_the_check_and_found_nothing_stays_without_the_row():
    it = older([(12, 50, 0), (40, 4, 0)])
    for r in it['ocr_layer_test']['pages'][:2]:
        r['marks_in_words'] = 1
    assert I.MARKS not in rows(it) and I.page_notes(it) == {}
    import intake

    assert (I.MARKED_VOWELS, I.MARKS_LAYER_SHARE) == (intake.MARKED_VOWELS, intake.MARKS_LAYER_SHARE)


@pytest.mark.parametrize(
    'text, n',
    [
        ('mè mê më tọ ô ê', 0),
        ('ieKpÍK iôK iôW ôKọþ', 0),
        ('Nō Tökyð', 1),
        ('ʻŌhiʻa kīhei pāhoa KŌKUA', 4),
        ('Tōkyō Shōgun Katō', 4),
        ('Tōkyō', 2),
        ('Tokyo Shogun', 0),
    ],
)
def test_only_marks_in_ordinary_words_count_toward_naming_a_page(text, n):
    import intake

    assert intake.word_vowels(text) == n


def test_every_row_has_its_topic_and_plain_words():
    for name in I.NAMES:
        assert topics.for_check(name) == 'OCR and Text' and name in glance.FAIL_LABEL
    it = mixed()
    it['ocr_layer_test']['sideways'].update(little_text_not_looked_at=[72])
    it['ocr_layer_test']['sideways']['pages']['12'] = thin(90)
    it['tools']['tesseract_langs'] = ['eng']
    it['flags'].append(flag('CJK check not run'))
    said = json.dumps(list(rows(it).values()), ensure_ascii=False) + json.dumps(I.page_notes(it), ensure_ascii=False)
    assert not re.search(r'\b(we|We|None|unknown|tesseract|brew|chi_tra|jpn|OCR_LANG)\b', said), said


@pytest.mark.parametrize(
    'it',
    [
        scan(),
        scan(ocr_layer_test={}),
        {'status': 'done'},
        None,
        {'ocr': None, 'reread': None, 'flags': None, 'tools': None},
        scan(
            ocr={'sideways': {'pages': {}, 'unclear': [], 'upright': [], 'not_looked_at': [], 'seconds': 0}},
            reread={'read': [], 'notes': {}},
        ),
    ],
)
def test_nothing_found_says_nothing(it):
    assert I.findings(it, pages) == [] and I.page_notes(it) == {}


def test_a_run_from_before_the_note_list_gives_its_counts_and_no_more():
    f = rows(scan(ocr={'reocr_notes_lost': {'pages': {'16': 6, '17': 1}, 'lost': 7, 'compared': 90}}))
    assert list(f) == [I.NOTES] and f[I.NOTES]['detail'] == '7 of 90 compared (PDF 16, PDF 17)'
    assert [t for t, _ in f[I.NOTES]['lines']] == [
        'PDF 16: 6 note numbers may be lost or misread',
        'PDF 17: 1 note number may be lost or misread',
    ]


# ---- what the checks could not cover
def test_missing_language_packs_are_named_as_languages():
    it = scan(
        tools={'tesseract_langs': ['eng', 'jpn']},
        flags=[
            flag('OCR layer: CJK not checked'),
            flag('OCR language', 'Tesseract has no language pack for kor: OCR used what is installed (x)'),
        ],
    )
    a, b = [t for t, _ in rows(it)[I.COVER]['lines']]
    assert (
        a.startswith('Chinese (Traditional), Chinese (Simplified) and Korean text')
        and 'pack for Korean is not installed' in b
    )
    assert I.said(it) == it['flags']  # both are said here in full


def test_missing_packs_that_limited_nothing_are_not_mentioned():
    assert rows(scan(tools={'tesseract_langs': ['eng']})) == {}


def test_an_old_record_without_the_pack_list_makes_no_claim_about_packs():
    assert rows(scan(tools={}, ocr_layer_test={'verdict': 'usable'})) == {}
    assert (
        'English language pack'
        in rows(scan(tools={'tesseract_langs': ['jpn']}, ocr_layer_test={'verdict': 'usable'}))[I.COVER]['lines'][0][0]
    )


def test_unread_neighbours_and_kept_pages_are_listed_once():
    it = mixed()
    it['reread'].update(kept=[32, 50], left=2)
    (f,) = rows(it)[I.COVER]['lines']
    assert f == ('Kept by a person although the check found characters missing: PDF 32, PDF 50', [32, 50])


def test_only_notes_a_row_says_in_full_leave_the_intake_list():
    it = mixed()
    left = [f['what'] for f in it['flags'] if f not in I.said(it)]
    assert left == ['OCR language', 'Something else']
    assert (
        I.said(scan(flags=[flag('OCR layer: pages printed sideways', 'x', [3])])) == []
    )  # no page record behind it: the note is all there is


def test_pages_are_spelled_out_with_their_printed_numbers():
    assert (
        I.spell([35, 36, 37, 41], {35: '29', 36: '30', 37: '31', 41: '35'}) == 'PDF 35 to 37, 41 (printed 29 to 31, 35)'
    )
    assert I.spell([4, 5]) == 'PDF 4, 5' and I.spell([4], {4: '4'}) == 'PDF 4'


def test_a_weak_signal_is_worded_as_a_possibility():
    ol = {'cjk_on_images': {'pages': [4], 'signal': 'weak'}}
    assert 'possibly missing' in glance.ocr_layer_finding({'ocr_layer_test': ol}) and glance.ocr_layer_finding(
        {'ocr_layer_test': {'cjk_on_images': {'pages': [4]}}}
    ).startswith('missing Chinese')


# ---- review.md, the overview and the offline report
@pytest.fixture(scope='module')
def finished(tmp_path_factory):
    t = tmp_path_factory.mktemp('rows')
    langpdf.build(str(t / 'book.pdf'), [{'tag': 'H1', 'text': 'Chapter One'}, {'text': 'They read the book today.'}])
    (t / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'm',
                'choices': [
                    {
                        'message': {'content': json.dumps({'document': {'lang': 'en', 'title': 'Synthetic test'}})},
                        'finish_reason': 'stop',
                    }
                ],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3},
            }
        )
    )
    R = t / 'run'
    run_api(t, R, LANG_TAGS='off', KEEP='1')
    return t, R


def report(finished, it):
    t, R = finished
    (R / '_intake').mkdir(exist_ok=True)
    core.save(str(R / '_intake/intake.json'), it)
    dg = next(p for p in (R / '_audit/digest.json', R / 'reviews/_audit/digest.json') if p.exists())
    (out,) = R.glob('*_remediated.pdf')
    r = subprocess.run(
        [
            sys.executable,
            'report.py',
            str(R),
            str(dg.parent),
            f'--pdf={out}',
            f'--input={t / "book.pdf"}',
            '--lang-tags=off',
            '--keep',
        ],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    return (R / 'review.md').read_text(), json.loads((R / 'record.json').read_text()), (R / 'review.html').read_text()


def small():
    return {
        **scan(),
        'original': {'file': 'book.pdf', 'sha256': 'f' * 64, 'pages': 1},
        'summary': 'a scan',
        'result': {'pdf': 'book.pdf'},
        'ocr_layer_test': {
            'verdict': 'usable',
            'median_cer': 0.01,
            'scored': 5,
            'pages': [],
            'sideways_checked': True,
            'sideways': {'pages': {'1': turn(90)}, 'unclear': [], 'upright': [], 'not_looked_at': []},
        },
        'flags': [
            flag('OCR layer: pages printed sideways', 'the note intake wrote', [1]),
            flag('Something else', 'kept as it is'),
        ],
    }


def test_the_report_lists_a_finding_once_and_links_to_its_pages(finished):
    md, rec, page = report(finished, small())
    assert (
        f'| {I.SIDEWAYS} | **CHECK** | 1 page (PDF 1) |' in md
        and f'. {I.SECTION}' in md
        and f'- Printed sideways ({I.OLD}): PDF 1' in md
    )
    assert 'the note intake wrote' not in md and 'kept as it is' in md
    mine = [i for i in rec['glance']['issues'] if i['where']['title'] == I.SECTION]
    assert len(mine) == 1
    assert (
        mine[0]['pages'] == [1]
        and mine[0]['topic'] == 'OCR and Text'
        and mine[0]['item']
        and mine[0]['text'].startswith('Pages printed sideways')
    )
    assert 'Pages printed sideways, with OCR text missing or in no order' in page


def test_a_report_with_nothing_found_has_no_section_and_the_same_readiness(finished):
    it = small()
    del it['ocr_layer_test']['sideways']
    it['flags'] = []
    md, rec, _ = report(finished, it)
    assert I.SECTION not in md and not any(n in md for n in I.NAMES)
    md2, rec2, _ = report(finished, small())
    assert rec2['glance']['ready'] == rec['glance']['ready']  # the rows never change what Ready asks for


# ---- the review page
def test_the_section_shows_findings_before_approval_without_changing_what_approval_asks(tmp_path):
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    it = mixed()
    it['settings'] = {'OCR_LANG': 'eng'}
    core.save(str(R / '_intake/intake.json'), it)
    s = O.section(str(R))
    assert {p['page'] for p in s['pages']} == {17, 18, 22, 24, 30, 31, 40, 41, 70} and O.listed_pages(it) == [30, 31]
    by = {p['page']: p['findings'] for p in s['pages']}
    assert any('printed sideways' in x for x in by[17]) and any('12 and 13 may be lost' in x for x in by[30])
    assert [r['title'] for r in s['check']][:2] == ['Pages Printed Sideways', 'Pages Whose Text Is in Pieces'] and set(
        by
    ) <= set(O.showable_pages(it))
    plain = mixed()
    plain['ocr_layer_test'].pop('sideways')
    plain['ocr'].pop('sideways')
    plain['reread'] = {}
    assert O.languages(it, O.listed_pages(it)) == O.languages(plain, O.listed_pages(plain))


def test_a_book_that_needs_no_approval_still_shows_them_and_asks_for_none(tmp_path):
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    core.save(str(R / '_intake/intake.json'), small())
    assert O.section(str(R)) is None and [r['title'] for r in O.to_check(str(R))] == ['Pages Printed Sideways']
    core.save(str(R / '_intake/intake.json'), scan())
    assert O.to_check(str(R)) is None
    core.save(str(R / '_intake/intake.json'), {**small(), 'status': 'stopped'})
    assert O.to_check(str(R)) is None


HEADS = [
    {'obj': '50 0 R', 'page': 2, 'text': 'Boats', 'style': 'H2', 'level': 'H2', 'running_head': 'likely'},
    {'obj': '51 0 R', 'page': 3, 'text': 'The Boats', 'style': 'H2', 'level': 'H2', 'running_head': 'unclear'},
    {'obj': '52 0 R', 'page': 4, 'text': 'Harbors', 'style': 'H2', 'level': 'H2'},
]


def test_heading_cards_say_when_a_heading_looks_like_a_running_head():
    d = {
        **digest(),
        'headings': HEADS,
        'styles': [{'style': 'H2', 'count': 3, 'maps_to': 'H2', 'pages': [2, 4], 'samples': []}],
    }
    items = {
        i['id']: i['context'].get('notes') or []
        for i in core.build_items(
            {'retype': [{'obj': '50 0 R', 'type': 'H3'}, {'obj': '52 0 R', 'type': 'H3'}], 'rolemap': {'H2': 'H2'}}, d
        )
    }
    assert (
        'likely a running head' in items['retype:50 0 R'][0]
        and not items['retype:52 0 R']
        and items['rolemap:H2'][0].startswith('2 of these look like running heads')
    )
    more = {x['target']: x['context'].get('notes') or [] for x in core.addable({}, d)['retype']}
    assert 'may be the real heading' in more['51 0 R'][0] and not more['52 0 R']


def test_the_live_page_leaves_untagged_tables_and_omitted_lists_to_the_report(tmp_path):
    """#227 (332): nothing can be decided about them on the page, so its data doesn't hold them; the report does."""
    R = tmp_path / 'run'
    (R / '_audit').mkdir(parents=True)
    (R / '_intake').mkdir()
    dg = digest()
    ai = ai_order()
    dg.update(
        headings=HEADS,
        scan_tables=[{'page': 3, 'kind': 'table', 'rows': 4, 'cols': 2, 'why': ['a table title']}],
        left_out={'lists': {'total': 30, 'shown': 20, 'pages_not_shown': [[4, 5]]}},
    )
    core.save(str(R / '_audit/digest.json'), dg)
    core.save(str(R / '_intake/intake.json'), small())
    core.save(str(R / 'workorder.ai.json'), ai)
    got = auditrows.findings(dg, ai, {}, pages)
    assert {auditrows.LISTS, auditrows.TABLES} <= {f['name'] for f in got} and all(f['lines'] for f in got)
    S.save(
        str(R / 'review_items.json'),
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': core.build_items(ai, dg),
            'addable': core.addable(ai, dg),
        },
    )
    from review.server import serve

    port = serving(lambda port: serve(str(R), '2026-12-18', port, open_browser=False)).port
    up(port)
    with urllib.request.urlopen(f'http://127.0.0.1:{port}/') as r:
        html = r.read().decode()
    data = json.JSONDecoder().raw_decode(html, html.index('{"', html.index('const DATA')))[0]
    assert (
        data['ocr'] is None
        and not {'to_check', 'ocr_check'} & set(data)
        and O.to_check(str(R))[0]['title'] == 'Pages Printed Sideways'
    )


@pytest.mark.parametrize('scope', ['book', 'pages'])
@pytest.mark.parametrize(
    'compared, said',
    [
        (11, ['Only 11 of the 40 pages read again were compared with the page image for missing characters']),
        (0, ['The pages read again were not compared with the page image for missing characters']),
        (40, []),
        (None, []),
    ],
)
def test_pages_read_again_but_not_compared_are_said_before_approval(scope, compared, said):
    """A count that equals the total, or an older record without one, adds no line: not known is not none."""
    it = {
        'reread': {
            'scope': scope,
            'read': list(range(1, 41)),
            'kept': [],
            'left': 0,
            'proposed': {},
            **({} if compared is None else {'compared': compared}),
        }
    }
    f = rows(it).get(I.COVER)
    assert [t for t, _ in (f or {'lines': []})['lines']] == said


@pytest.mark.parametrize(
    'v, words',
    [
        ({'seen': 12, 'written': 16, 'different': 3}, 'the check saw only 3 different characters on the page'),
        ({'seen': 12, 'written': 16, 'different': 1}, 'saw only 1 different character on'),
        ({'seen': 4, 'written': 16, 'different': 2}, 'the check saw 4 on the page'),
        ({'seen': 0, 'written': 16, 'different': 0}, 'saw none on'),
        ({'seen': 4, 'written': 16}, 'saw 4 on'),
    ],
)
def test_a_page_of_repeated_characters_says_so_and_an_older_record_still_reads_right(v, words):
    it = {'reread': {'scope': 'book', 'read': [7], 'unclear': {'7': v}}}
    ((line, ps),) = rows(it)[I.MISSING]['lines']
    assert words in line and 'holds 16 characters' in line and ps == [7]
    assert words in I.page_notes(it)[7][0]


# ---- printed lines the auto-tagger hid like running heads (lib/hiddenlines.py): one row, the same in every view
HIDDEN = {
    'restored': [],
    'left': [{'page': 1, 'text': 'Drawn by the pilot', 'why': 'words'}, {'page': 1, 'text': 'o', 'why': 'short'}],
    'crowded': {},
}


def test_a_hidden_line_is_one_row_in_every_view_and_changes_no_requirement(finished):
    t, R = finished
    note = [{'what': w, 'why': y, 'pages': p, 'check': c} for w, y, p, c in hiddenlines.flags(HIDDEN)]
    it = {**small(), 'hidden_lines': HIDDEN}
    it['flags'] = [*it['flags'], *note]
    assert 'Drawn by the pilot' in str(note)
    _, before, _ = report(finished, small())
    md, rec, page = report(finished, it)  # a record from before intake kept `to_check`
    new = [
        i
        for i in rec['glance']['issues']
        if i['text'].startswith('Lines hidden by the automatic tagging that may be part of the text')
    ]
    assert len(new) == 1
    assert (
        new[0]['pages'] == [1]
        and new[0]['topic'] == 'Page Furniture'
        and new[0]['item']
        and new[0]['where']['title'] == auditrows.SECTION
    )
    assert new[0]['note'].startswith(
        "It doesn't look like a running head or a page number, so it may be part of the text"
    ) and new[0]['note'].endswith('If it belongs to the text, it requires a tag.')
    assert (
        f'| {auditrows.HIDDEN} | **CHECK** | 1 page |' in md
        and md.count('- "Drawn by the pilot": PDF 1') == 1
        and hiddenlines.TO_CHECK not in md
    )
    assert len(rec['glance']['issues']) == len(before['glance']['issues']) + 1 and auditrows.HIDDEN_ROW in page
    for k in ('ship', 'safety', 'ready'):
        assert rec['glance'][k] == before['glance'][k], k
    H.summary_html(str(t))
    n = rec['glance']['needs_person']['check_rows']
    assert n == before['glance']['needs_person']['check_rows'] + 1 and f'{n} automated check' in (
        t / 'summary.html'
    ).read_text(encoding='utf-8')


def test_a_hidden_line_only_a_speck_is_no_row(finished):
    md, rec, _ = report(finished, {**small(), 'hidden_lines': {**HIDDEN, 'left': HIDDEN['left'][1:]}})
    assert auditrows.HIDDEN not in md
