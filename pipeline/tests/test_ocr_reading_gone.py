"""test_ocr_reading_gone.py: an AI reading that was rejected after a person's correction was saved leaves no word behind, also beside a word
the person typed and in a line without spaces (#224). Made-up words, synthetic pages, no model.

    python -m pytest tests/test_ocr_reading_gone.py -q
"""

import itertools
import os
import shutil
import pytest
import test_ocr_correction_start as correction_start
from lib import ocrwords
from test_ocr_word_pieces import heard as pieces_heard, layer
from test_ocr_correction_start import (
    O,
    finish,
    finished_run,
    readings_only,
    save,
    squeeze,
    BASE,
    KINDS,
    LINE_READ,
    READ,
    LINE,
    cjk_layer,
    corrected,
    go,
    heard,
    ocrfix,
    run_texts,
    unharmed,
)

OCR = 'na mea kahiko ka aina nui'.split()
START = 'nā mea kahiko\nka ʻāina nui'


def without_gone(ocr, start, text, readings=(), forms=()):
    """ocrfix.withdrawn with today's page readings (their texts) and word forms ((OCR form, reading) pairs), as apply.py calls it. A word given as
    "wai|4" is drawn in two pieces."""
    items = ocrfix.forms_now([{'text': form, 'reads': reads} for form, reads in forms])
    pieces, ocr, count = [word.split('|') for word in ocr], [word.replace('|', '') for word in ocr], itertools.count()
    now = ocrfix.readings_now(
        ocr,
        [[(next(count), 0, len(piece)) for piece in word] for word in pieces],
        [{'text': t} for t in readings],
        items,
        [piece for word in pieces for piece in word],
        [],
        [],
        quoted=ocrwords.quoted_words(ocr, [[] for _word in ocr]),
    )
    return ocrfix.withdrawn(ocr, start, text, now)


@pytest.mark.parametrize(
    'text, readings, want',
    [
        (
            'nā pua mea kahiko\nka ʻāina nui',
            [],
            ('na mea kahiko\nka aina nui', 'na pua mea kahiko\nka aina nui'),
        ),  # typed after it
        (
            'nā mea kahiko\nka hou ʻāina nui',
            [],
            ('na mea kahiko\nka aina nui', 'na mea kahiko\nka hou aina nui'),
        ),  # typed before it
        (
            'nā pua mea kahiko\nka ʻāina nui',
            ['nā mea kahiko ka ʻāina nui'],
            (START, 'nā pua mea kahiko\nka ʻāina nui'),
        ),  # approved: it stays
        (
            'nā pua mea kahiko\nka ʻāina nui',
            ['nā'],
            ('nā mea kahiko\nka aina nui', 'nā pua mea kahiko\nka aina nui'),
        ),  # one of the two rejected
        (
            'nāpua kahiko\nka ʻāina nui',
            [],
            ('nā mea kahiko\nka aina nui', 'nāpua kahiko\nka aina nui'),
        ),  # joined with it: the person's own word
        ('nā pua mea kahiko\nka ‘āina nui', ['nā mea kahiko ka ‘āina nui'], (START, 'nā pua mea kahiko\nka ‘āina nui')),
    ],
)  # another mark for the ʻokina is the same reading
def test_a_reading_that_is_gone_leaves_neither_text(text, readings, want):
    assert without_gone(OCR, START, text, readings) == (*want, [])


@pytest.mark.parametrize(
    'ocr, start, readings, forms',
    [
        (["k'e|3"], "k'ê3", [], [("k'e", "k'ê")]),
        (["wai|4|-k'e|1"], "wai4-k'ê1", [], [("k'e", "k'ê")]),  # a form is read between raised numbers
        (['2|Awaii'], '2Awaiʻi', [], [('Awaii', 'ʻAwaiʻi')]),
        (["2|'Awaii"], '2ʻAwaiʻi', [], [('Awaii', 'ʻAwaiʻi')]),  # the OCR text has the mark there
        (["'ohi'a"], 'ʻōhiʻa', [], [("ohi'a", 'ʻōhiʻa')]),
        (['Hawaii,'], 'Hawaiʻi,', [], [('Hawaii', 'Hawaiʻi')]),
        (['a', '0'], 'ao', ['ao nui'], []),
        (["!'aona"], '!ʻpaona', ['paona nui'], []),
    ],
)  # a page reading has the OCR's word breaks and marks
def test_a_reading_that_still_stands_is_kept(ocr, start, readings, forms):
    assert without_gone(ocr + ['nui'], start + ' nui', start + ' hou nui', readings, forms) == (
        start + ' nui',
        start + ' hou nui',
        [],
    )
    plain = ' '.join(ocr).replace('|', '')
    assert without_gone(ocr + ['nui'], start + ' nui', start + ' hou nui') == (plain + ' nui', plain + ' hou nui', [])


@pytest.mark.parametrize(
    'word, was, now',
    [
        ('2Awaii', '2ʻAwaiʻi', '2Awaii'),  # the number stands in the word's own piece: no form is read there
        ('2-Awaii', '2-ʻAwaiʻi', '2-Awaii'),
        ("wai4-k'e1", "wai4-k'ê1", "wai4-k'e1"),
        ('2|Awaii', '2ʻAwaiʻi', '2Awaiʻi'),  # read by itself, without the ʻokina that the OCR text has no mark for
        ('Awaii', 'ʻAwaiʻi', 'Awaiʻi'),
        ("'Alana'", "ʻAlana'", "'Alana'"),  # the mark opens a quotation
    ],
)
def test_a_reading_that_is_not_written_there_does_not_come_back_with_a_correction(word, was, now):
    """The start of the saved correction has it, from a PDF of before. The person's own word beside it stays, and so does one typed over it."""
    forms = [('Awaii', 'ʻAwaiʻi'), ("k'e", "k'ê"), ('Alana', 'ʻAlana')]
    assert without_gone(['the', word, 'lei'], f'the {was} lei', f'the {was} hou lei', forms=forms) == (
        f'the {now} lei',
        f'the {now} hou lei',
        [],
    )
    typed = without_gone(['the', word, 'lei'], f'the {was} lei', 'the ʻĀwaiʻī lei', forms=forms)
    assert typed[1:] == ('the ʻĀwaiʻī lei', [])


@pytest.mark.parametrize(
    'word, was, reads',
    [
        ('2|Awaii', '2ʻAwaiʻi', '2Awaiʻi'),
        ('2-Awaii', '2-ʻAwaiʻi', '2-Awaii'),
        ('2Awaii', '2ʻAwaiʻi', '2Awaii'),
        ('Awaii', 'ʻAwaiʻi', 'Awaiʻi'),
        ("'Awaii", 'ʻAwaiʻi', 'ʻAwaiʻi'),
    ],
)
def test_the_pdf_never_gets_an_okina_back_that_has_no_mark(tmp_path, word, was, reads):
    layer(str(tmp_path / 'src.pdf'), [['the', word, 'and', 'lei']])
    order = {'schema': 'workorder/0.2', 'ocr_words': [{'id': 1, 'text': 'Awaii', 'reads': 'ʻAwaiʻi', 'count': 1}]}
    _src, out, log, v = corrected(tmp_path, text=f'the {was} hou and lei', start=f'the {was} and lei', wo=order)
    unharmed(v)
    assert pieces_heard(out).split() == ['the', reads, 'hou', 'and', 'lei'] and not log['rejected']


def test_digits_whose_font_map_was_corrected_are_no_reading():
    assert without_gone(['a', '\uf731\uf732', 'viida'], 'a 12 vāda', 'a 12 new vāda') == (
        'a 12 viida',
        'a 12 new viida',
        [],
    )


@pytest.mark.parametrize(
    'ocr, start, text, readings, want',
    [
        (
            'na mea o na',
            'nā mea o nā',
            'nā hou mea o nā',
            ['ná mea o nā'],
            ('ná mea o nā', 'ná hou mea o nā'),
        ),  # the first of two was changed
        (
            'na mea o na',
            'nā mea o nā',
            'nā mea o hou nā',
            ['nā mea o ná'],
            ('nā mea o ná', 'nā mea o hou ná'),
        ),  # the last
        (
            'na mea o na',
            'nā mea o nā',
            'nā hou mea o nā',
            ['na mea o nā'],
            ('na mea o nā', 'na hou mea o nā'),
        ),  # the OCR's own word is right after all
        (
            'o Hawaii nei',
            'o Hawaiʻi nei',
            'o Hawaiʻi hou nei',
            ['o Hawaii nei'],
            ('o Hawaii nei', 'o Hawaii hou nei'),
        ),  # only the ʻokina went
        (
            'o Hawaii nei',
            'o Hawaiʻi nei',
            'o Hawaiʻi hou nei',
            ['ua Hawaii nei Hawaiʻi'],
            ('o Hawaii nei', 'o Hawaii hou nei'),
        ),
        ("ka 'ohu nei", 'ka ʻohu nei', 'ka ʻohu hou nei', [], ("ka 'ohu nei", "ka 'ohu hou nei")),
    ],
)  # a mark the OCR read as an apostrophe
def test_the_same_word_elsewhere_says_nothing_about_this_one(ocr, start, text, readings, want):
    assert without_gone(ocr.split(), start, text, readings) == (*want, [])


@pytest.mark.parametrize(
    'text, readings, unsure',
    [
        ('nā nā mea kahiko\nka ʻāina nui', [], ['nā']),  # one of the two is the person's: which one can't be told
        (
            'nā nā mea kahiko\nka ʻāina nui',
            ['nā mea kahiko ka ʻāina nui'],
            [],
        ),  # it doesn't matter while the reading stands
        ('nā nā mea kahiko\nka hou ʻāina nui', ['na mea kahiko ka ʻāina nui'], ['nā']),
    ],
)
def test_a_word_that_may_be_the_persons_or_the_readings_is_for_the_person(text, readings, unsure):
    assert without_gone(OCR, START, text, readings)[2] == unsure


def test_text_of_a_reading_that_falls_on_no_single_word_is_not_guessed():
    """One operator holds two words and the reading has three for them: a word the person typed beside one of them can't be compared."""
    ocr = ['圖書館', '每日', '開放']
    now = ocrfix.readings_now(ocr, [[(0, 0, 3)], [(1, 0, 2)], [(1, 3, 5)]], [], {}, ['圖書館', '每日 開放'], [], [])
    ocrfix._cjk_now(ocr, [[(0, 0, 3)], [(1, 0, 2)], [(1, 3, 5)]], ['圖書館', '每日 開放'], {1: '毎 日 開放'}, now)
    assert now.now == {} and now.places == [ocrfix.Place((1, 2), '毎 日 開放', True, True)]
    start = '圖書館 毎日 開放'
    assert ocrfix.withdrawn(ocr, start, '圖書館 毎日 今 開放', now) == (
        start,
        '圖書館 毎日 今 開放',
        [],
    )  # it is there once
    assert ocrfix.withdrawn(ocr, '圖書館 海日 開放', '圖書館 海日 今 開放', now)[2] == [
        '海日'
    ]  # it isn't: the person looks again
    assert ocrfix.withdrawn(ocr, '圖書館 海日 開放', '今 圖書館 海日 開放', now)[2] == []  # nobody touched it
    ocrfix._cjk_now(ocr, [[(0, 0, 3)], [(1, 0, 2)], [(1, 3, 5)]], ['圖書館', '每日 開放'], {1: '毎日 開始'}, now)
    assert now.now == {1: '毎日', 2: '開始'}  # two words for two


@pytest.mark.parametrize(
    'was, now, want',
    [
        ('放', '始', '圖書館每日開始'),
        ('毎日', '晚日', '圖書館晚日開放'),
        ('開放', '開放今', '圖書館每日開放今'),
        ('館', '管', '圖書管每日開放'),
    ],
)
def test_in_a_line_without_spaces_only_the_persons_letters_stay(was, now, want):
    old = [''.join(x) for x in LINE]
    assert without_gone(old, LINE_READ, LINE_READ.replace(was, now))[1] == want + '\n時間早上九黠'


@KINDS
@pytest.mark.parametrize(
    'was, now',
    [('nā', 'nā pua'), ('nā', 'pua nā'), ('ʻāina', 'ʻāina hou'), ('ʻāina', 'hou ʻāina'), ('Hawaiʻi', 'Hawaiʻi hou')],
)
def test_a_word_typed_beside_a_rejected_reading(tmp_path, kind, was, now):
    plain = {'nā': 'na', 'ʻāina': 'aina', 'Hawaiʻi': 'Hawaii'}[was]
    got, out, log = go(tmp_path, kind, READ.replace(was, now), wo={})
    for t in heard(out):
        assert t == ' '.join(BASE.replace(plain, now.replace(was, plain), 1).split())


def test_a_chinese_line_in_the_pdf(tmp_path):
    cjk_layer(str(tmp_path / 'src.pdf'), lines=LINE, spaced=True)
    src, out, log, v = corrected(tmp_path, text=LINE_READ.replace('放', '始'), start=LINE_READ, wo={})
    unharmed(v)
    assert ''.join(''.join(run_texts(out).values()).split()) == '圖書館每日開始時間早上九黠'


@pytest.mark.parametrize('now', ['nā pua', 'pua nā'])
def test_the_box_has_the_text_the_pdf_has(tmp_path, now):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    save(R, O.starting(R, 1).replace('nā', now))
    finish(R, tmp_path, 'approved')
    assert squeeze(O.opening(R, 1)[1]) == squeeze(READ.replace('nā', now))
    finish(R, tmp_path, 'rejected')
    start, text = O.opening(R, 1)
    assert squeeze(start) == squeeze(READ.replace('nā', 'na')) and squeeze(text) == squeeze(
        READ.replace('nā', now.replace('nā', 'na'))
    )
    finish(R, tmp_path, 'approved')
    assert squeeze(O.opening(R, 1)[1]) == squeeze(READ.replace('nā', now))  # approved again: it is back


# ------------------------------------------------------------------ 268r (a): a reading that was changed, not rejected; and the box of a first review
def now_reads(text):
    return {'page_readings': [{'page': 1, 'text': text}]}


@KINDS
@pytest.mark.parametrize('was, now', [('nā', 'nā pua'), ('nā', 'pua nā')])
def test_a_word_typed_beside_a_reading_changed_since_has_the_reading_of_now(tmp_path, kind, was, now):
    got, out, log = go(tmp_path, kind, READ.replace(was, now), wo=now_reads(READ.replace('nā', 'ná')))
    want = READ.replace(was, now).replace('nā', 'ná')
    for t in heard(out):
        assert t == squeeze(want)
    gone = log['ocr_corrections']['pages'][0]['readings_gone']
    assert (squeeze(gone['start']), squeeze(gone['text'])) == (squeeze(READ.replace('nā', 'ná')), squeeze(want))


def test_a_form_read_another_way_since_stands_beside_the_persons_word(tmp_path):
    got, out, log = go(
        tmp_path,
        'ocrmypdf',
        BASE.replace('aina', 'ʻāina hou'),
        wo={'ocr_words': [{'text': 'aina', 'reads': 'áina', 'count': 1}]},
        start=BASE.replace('aina', 'ʻāina'),
    )
    for t in heard(out):
        assert t == squeeze(BASE.replace('aina', 'áina hou'))


def test_the_word_the_person_put_back_or_retyped_is_not_filled(tmp_path):
    """Only a word the withdrawn reading stood in is filled: "na" put back by the person, and a word of their own, stay."""
    wo = now_reads(READ.replace('nā', 'ná').replace('ʻāina', 'áina'))
    got, out, log = go(tmp_path, 'ocrmypdf', READ.replace('nā', 'na').replace('ʻāina', 'zuvu'), wo=wo)
    for t in heard(out):
        assert t == squeeze(READ.replace('nā', 'na').replace('ʻāina', 'zuvu'))


def test_a_chinese_line_has_the_letter_the_reading_has_now(tmp_path):
    cjk_layer(str(tmp_path / 'src.pdf'), lines=LINE, spaced=True)
    now = LINE_READ.replace('毎', '海')
    src, out, log, v = corrected(
        tmp_path,
        text=LINE_READ.replace('放', '始'),
        start=LINE_READ,
        wo={'page_readings': [{'page': 1, 'kind': 'cjk', 'text': now}]},
    )
    unharmed(v)
    assert ''.join(''.join(run_texts(out).values()).split()) == ''.join(now.replace('放', '始').split())


# ------------------------------------------------------------------ Wave 1 review: each place by itself, not the whole page
TWO_LINES = [['na', 'mea', 'kahiko'], ['ka', 'aina', 'na'], ['o', 'Hawaii', 'nei']]
TWO_OCR = 'na mea kahiko\nka aina na\no Hawaii nei'
TWO_READ = 'nā mea kahiko\nka ʻāina nā\no Hawaiʻi nei'
FIRST_CHANGED = TWO_READ.replace('nā mea', 'ná mea')  # the reading of now has "ná" for the first of the two
ELSEWHERE = [
    ('nā mea', 'nā hou mea', FIRST_CHANGED, 'ná hou mea'),
    ('nā mea', 'hou nā mea', FIRST_CHANGED, 'hou ná mea'),
    ('Hawaiʻi', 'Hawaiʻi hou', TWO_READ.replace('Hawaiʻi', 'Hawaii'), 'Hawaii hou'),
]
ELSEWHERE_IDS = ['typed after', 'typed before', 'only the ʻokina went']


@pytest.fixture
def two(monkeypatch):
    """The synthetic page with "na" on it twice."""
    monkeypatch.setattr(correction_start, 'LINES', TWO_LINES)
    monkeypatch.setattr(correction_start, 'BASE', TWO_OCR)


@KINDS
@pytest.mark.parametrize('was, typed, now, stands', ELSEWHERE, ids=ELSEWHERE_IDS)
def test_a_reading_gone_here_does_not_stand_because_the_page_has_it_elsewhere(
    tmp_path, two, kind, was, typed, now, stands
):
    _got, out, log = go(tmp_path, kind, TWO_READ.replace(was, typed), wo=now_reads(now), start=TWO_READ)
    want = squeeze(now.replace(was.replace('nā', 'ná') if 'mea' in was else 'Hawaii', stands))
    assert heard(out) == [want, want]  # PDFium, pdfplumber
    assert squeeze(log['ocr_corrections']['pages'][0]['readings_gone']['text']) == want


def finished_with(R, tmp_path, now, name):
    """The run finished again with the reading of now and the saved correction."""
    (c,) = O.corrections(O.core.load(os.path.join(R, '_intake', 'intake.json')))
    _src, out, log, v = corrected(
        tmp_path, text=c['text'], start=c['start'], base=c['base'], wo=now_reads(now), name=name
    )
    unharmed(v)
    shutil.copy(out, os.path.join(R, 'b_remediated.pdf'))
    record = {
        'document': {'output': 'b_remediated.pdf'},
        'apply': {k: log[k] for k in ('page_readings', 'ocr_corrections') if log.get(k)},
    }
    O.core.save(os.path.join(R, 'record.json'), record)
    return out, log['ocr_corrections']['pages'][0]


@pytest.mark.parametrize('was, typed, now, stands', ELSEWHERE, ids=ELSEWHERE_IDS)
def test_the_box_and_the_draft_have_that_place_right_too(tmp_path, two, was, typed, now, stands):
    out, log = readings_only(tmp_path, 'ocrmypdf', wo=now_reads(TWO_READ))
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    save(R, O.starting(R, 1).replace(was, typed))
    want = squeeze(now.replace(was.replace('nā', 'ná') if 'mea' in was else 'Hawaii', stands))
    finished_with(R, tmp_path, now, 'again')
    start, text = O.opening(R, 1)
    assert (squeeze(start), squeeze(text)) == (squeeze(now), want)
    save(R, text.replace('kahiko', 'zuvu'))  # opened again and corrected once more
    out, row = finished_with(R, tmp_path, now, 'more')
    assert row['attached'] and heard(out) == [want.replace('kahiko', 'zuvu')] * 2
    draft, start, text = first_draft(tmp_path, R, now_reads(now))
    assert (squeeze(start), squeeze(text)) == (squeeze(now), want.replace('kahiko', 'zuvu')) and heard(draft)[
        0
    ] == squeeze(text)


def test_a_second_equal_word_typed_beside_one_that_is_gone_is_for_the_person(tmp_path, two):
    """ "nā nā": which of the two was the reading's can't be told once it is gone, so nothing is written and the page is named."""
    out, log = readings_only(tmp_path, 'ocrmypdf', wo=now_reads(TWO_READ))
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    save(R, O.starting(R, 1).replace('nā mea', 'nā nā mea'))
    out, row = finished_with(R, tmp_path, TWO_READ, 'stands')
    assert row['attached'] and heard(out)[0] == squeeze(TWO_READ.replace('nā mea', 'nā nā mea'))
    out, row = finished_with(R, tmp_path, FIRST_CHANGED, 'changed')
    assert (row['attached'], row['reason'], row['word']) == (False, 'not_certain', 'nā') and heard(out)[0] == squeeze(
        FIRST_CHANGED
    )
    assert 'nā nā mea' in squeeze(
        O.corrections(O.core.load(os.path.join(R, '_intake', 'intake.json')))[0]['text']
    )  # the person's text is kept


@pytest.mark.parametrize('typed', ['{} pua', 'pua {}'], ids=['after', 'before'])
@pytest.mark.parametrize(
    'wo, stands', [({}, 'na'), (now_reads(READ.replace('nā', 'ná')), 'ná')], ids=['rejected', 'changed']
)
def test_the_box_of_a_first_review_has_the_text_the_draft_has(tmp_path, wo, stands, typed):
    """The draft was written without the rejected reading, and the box still showed it."""
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    save(R, O.starting(R, 1).replace('nā', typed.format('nā')))
    draft, start, text = first_draft(tmp_path, R, wo)
    base = READ if wo else BASE
    first = base.split()[0]
    assert squeeze(text) == squeeze(base.replace(first, typed.format(stands), 1)) == heard(draft)[0] and squeeze(
        start
    ) == squeeze(base.replace(first, stands, 1))


def test_the_box_of_a_first_review_has_the_draft_s_chinese_line(tmp_path):
    cjk_layer(str(tmp_path / 'src.pdf'), lines=LINE, spaced=True)
    wo = {'page_readings': [{'page': 1, 'kind': 'cjk', 'text': LINE_READ}]}
    src, out, log, v = corrected(tmp_path, attach=False, wo=wo)
    R = finished_run(tmp_path, 'zh', out, log)
    assert squeeze(O.starting(R, 1)) == squeeze(LINE_READ)
    O.record_correction(
        R,
        {'page': 1, 'text': LINE_READ.replace('放', '始'), 'reviewer': 'Kim'},
        chr(10).join(''.join(x) for x in LINE),
        via='page',
        start=O.starting(R, 1),
    )
    draft, start, text = first_draft(tmp_path, R, {})
    assert squeeze(text) == '圖書館每日開始 時間早上九黠' and squeeze(start) == '圖書館每日開放 時間早上九黠'


def first_draft(tmp_path, R, wo):
    """The run as before its first apply, with a draft PDF of the saved correction: (the draft, the box's two texts)."""
    (c,) = O.corrections(O.core.load(os.path.join(R, '_intake', 'intake.json')))
    for f in ('record.json', 'b_remediated.pdf'):
        os.remove(os.path.join(R, f))
    _src, draft, _log, v = corrected(tmp_path, text=c['text'], start=c['start'], base=c['base'], wo=wo, name='draft')
    unharmed(v)
    return draft, *O.opening(R, 1, {'pdf': draft, 'held': {1: c['text_sha256']}, 'whole': []})
