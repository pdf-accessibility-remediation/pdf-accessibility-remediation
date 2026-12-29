"""test_okina_not_written.py: where the OCR text has no mark for the ʻokina that a reading begins with, apply.py leaves it out (lib/ocrwords.at_its_mark).
Whoever asks later what stands there says the same: the comparison with a person's correction (lib/ocrfix.py), the language step's words
(lib/langcands.py), and the report. Made-up words, synthetic pages, no model.

    python -m pytest tests/test_okina_not_written.py -q
"""

import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from lib import glance, langcands, ocrfix, ocrwords  # noqa: E402
from test_ocr_corrections import run, word  # noqa: E402
from test_ocr_places import chars_of, places_of  # noqa: E402
from test_ocr_word_pieces import heard, layer, words_run  # noqa: E402

OLENA = {'Olena': 'ʻOlena'}


# ------------------------------------------------------------------ which words stand in quotation marks
def test_the_words_that_begin_with_a_quotation_mark():
    lines = [["'Alana", 'and', "Kealoha'", "'Olena"], ['lei'], ["'Olapa"], ["sang'"]]
    texts = [text for line in lines for text in line]
    chars = [word(text, 10 + 80 * i, 100 + 20 * n) for n, line in enumerate(lines) for i, text in enumerate(line)]
    assert ocrwords.quoted_words(texts, chars) == {0}, 'a mark that closes on another line closes nothing'
    assert ocrwords.quoted_words(["'aloha'", '', "'Alana", "Kealoha'"], [[], [], [], []]) == {0, 2}


# ------------------------------------------------------------------ the comparison with a person's correction
def now(ocr, forms=None, quoted=(), single=None, readings=()):
    found = ocrfix.readings_now(
        ocr,
        [[(n, 0, len(text))] for n, text in enumerate(ocr)],
        list(readings),
        forms or {},
        ocr,
        [],
        [],
        single,
        quoted,
    )
    return [found.now.get(n) for n in range(len(ocr))]


def test_a_correction_is_compared_with_what_was_written():
    ocr = ["'Olena", 'Olena', "('Olena).26", 'Olena).26', "Olena's", "O'opu", 'lei']
    assert now(ocr, {**OLENA, "O'opu": 'ʻOʻopu'}) == [
        'ʻOlena', 'Olena', '(ʻOlena).26', 'Olena).26', "Olena's", 'Oʻopu', None,
    ]  # fmt: skip


def test_a_quotation_keeps_its_mark_there_too():
    forms = {'Alana': 'ʻAlana', "Ala'ula": 'ʻAlaʻula'}
    assert now(["'Alana", "Kealoha'"], forms, {0}) == ["'Alana", None]
    assert now(["'Ala'ula", "Kealoha'"], forms, {0}) == ['ʻAlaʻula', None], (
        'its letters look misread: written as before'
    )


def test_a_place_with_a_reading_of_its_own_is_compared_the_same_way():
    single = {0: ('Awaii', 'ʻAwaiʻi'), 1: ('Awaii', 'ʻAwaiʻi')}
    assert now(["'Awaii", 'Awaii'], {}, {0}, single) == ['ʻAwaiʻi', 'Awaiʻi']


def test_the_reading_of_a_whole_page_still_adds_the_okina():
    """op_page_readings writes it: that reading has each place's own spelling."""
    ocr = ['ka', 'aina', 'nui', "'aina"]
    assert now(ocr, readings=[{'text': 'ka ʻāina nui ʻāina'}]) == [None, 'ʻāina', None, 'ʻāina']


def test_a_reading_that_is_gone_leaves_no_word_behind():
    """A person typed "hou" on a page with an unmarked "Olena". The form's reading was never written there, so nothing of it is taken back."""
    ocr = ['ka', 'Olena', 'nui']
    readings = ocrfix.readings_now(ocr, [[(n, 0, len(w))] for n, w in enumerate(ocr)], [], OLENA, ocr, [], [])
    assert ocrfix.withdrawn(ocr, 'ka Olena nui', 'ka Olena hou nui', readings) == (
        'ka Olena nui',
        'ka Olena hou nui',
        [],
    )


# ------------------------------------------------------------------ the language step
def words_read(tmp_path, line, spoken):
    chars = chars_of(layer(str(tmp_path / 'src.pdf'), [line]))
    places, words = langcands.page_places(1, chars, lambda _page: chars, spoken=spoken)
    return [w.strip() for w in words], {p['form'] for p in places}


def test_the_language_step_reads_what_was_written(tmp_path):
    words, forms = words_read(tmp_path, ['the', "'aina", 'and', 'aina', 'lei'], {'forms': {'aina': 'ʻāina'}})
    assert [w for w in words if 'ina' in w] == ["'ʻāina", 'āina'] and {'ʻāina', 'āina'} <= forms


def test_the_language_step_leaves_a_quotation_alone(tmp_path):
    words, _forms = words_read(tmp_path, ["'Alana", "Kealoha'", 'sang'], {'forms': {'Alana': 'ʻAlana'}})
    assert words[0] == "'Alana"


def test_the_language_step_reads_a_single_place_the_same_way(tmp_path):
    src = layer(str(tmp_path / 'src.pdf'), [["'Awaii", 'and', 'Awaii']])
    places = [{**place, 'reads': 'ʻAwaiʻi'} for place in places_of(src, form='Awaii')]
    chars = chars_of(src)
    _places, words = langcands.page_places(1, chars, lambda _page: chars, spoken={'forms': {}, 'places': places})
    assert [w.strip() for w in words if 'wai' in w] == ["'ʻAwaiʻi", 'Awaiʻi']


# ------------------------------------------------------------------ the report
def reported(tmp_path, src, order):
    """(the row about OCR words, the table and the notes of review.md, record.json) of a run with this work order."""
    folder, audit = tmp_path / 'run', tmp_path / 'audit'
    folder.mkdir()
    audit.mkdir()
    path = folder / 'workorder.json'
    path.write_text(json.dumps({'schema': 'workorder/0.2', 'source': {'file': 'src.pdf'}, **order}))
    run('audit.py', src, audit)
    run('apply.py', src, path, folder / 'book.pdf')
    run('verify.py', src, folder / 'book.pdf')
    run('report.py', folder, audit, '--keep')
    text = (folder / 'review.md').read_text(encoding='utf-8')
    row = next(x for x in text.split('\n') if x.startswith(f'| {glance.OCRW_ROW} |'))
    return row, text, json.loads((folder / 'record.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize(
    'line, says, where',
    [
        (["'Olena", 'lei', "'Olena"], None, '| Olena | ʻOlena | AI | 2 |'),
        (
            ["'Olena", 'lei', 'Olena'],
            '1 places · no ʻokina added in 1 place: PDF 1',
            '| Olena | ʻOlena | AI | 1, 1 without the ʻokina, since the OCR text has no mark for it |',
        ),
        (
            ['Olena', 'lei', 'Olena'],
            '0 places · no ʻokina added in 2 places: PDF 1',
            '| Olena | ʻOlena | AI | 2 without the ʻokina, since the OCR text has no mark for it |',
        ),
    ],
    ids=['every place has the mark', 'one has none', 'none has it'],
)
def test_the_report_never_says_ok_where_an_okina_was_left_out(tmp_path, line, says, where):
    src = layer(str(tmp_path / 'src.pdf'), [line])
    order = {'ocr_words': [{'id': 1, 'text': 'Olena', 'reads': 'ʻOlena', 'count': 2}]}
    row, text, record = reported(tmp_path, src, order)
    assert ('| OK |' in row) is (says is None) and ('**CHECK**' in row) is (says is not None), row
    assert says is None or says in row
    assert where in text and '**not found**' not in text
    if says:
        items = [
            x for x in record['glance']['issues'] if 'OCR' in x['text'] and 'corrected in every place' in x['text']
        ]
        rows = [x for x in record['glance']['issues'] if x['text'].startswith(glance.FAIL_LABEL[glance.OCRW_ROW])]
        assert len(items) == 1 and not rows, 'the row and the item of the pipeline count once'


def test_a_single_place_without_a_mark_is_no_ok_either(tmp_path):
    """Its form has no reading of its own, so by_form has no row for it."""
    src = layer(str(tmp_path / 'src.pdf'), [["'Awaii", 'and', 'Awaii']])
    places = [{**place, 'reads': 'ʻAwaiʻi'} for place in places_of(src, form='Awaii')]
    row, _text, record = reported(tmp_path, src, {'ocr_words': [], 'ocr_places': places})
    words = record['apply']['ocr_words']
    assert words['by_form'] == [] and words['no_mark'] == {'places': 1, 'pages': [1]}
    assert '**CHECK**' in row and 'no ʻokina added in 1 place: PDF 1' in row


def test_the_log_counts_every_place_once(tmp_path):
    _src, out, log, by, _v = words_run(tmp_path, [["'Olena", 'Olena', 'Olena']], OLENA, verify=False)
    assert heard(out).split() == ['ʻOlena', 'Olena', 'Olena']
    assert (
        log['ocr_words']['no_mark'] == {'places': by['Olena']['no_mark'], 'pages': [1]} == {'places': 2, 'pages': [1]}
    )


def test_the_end_of_the_row():
    pages = lambda ns: ', '.join(f'PDF {n}' for n in ns)  # noqa: E731
    row = {'not_placed': 3, 'not_placed_pages': [4, 6]}
    assert ocrwords.left_words({'by_form': [{'found': 1}]}, pages) == ocrwords.left_words({}, pages) == ''
    assert ocrwords.left_words({'by_form': [row]}, pages) == ' · not corrected in 3 more places: PDF 4, PDF 6'
    both = ocrwords.left_words({'by_form': [row], 'no_mark': {'places': 1, 'pages': [9]}}, pages)
    assert both == ' · not corrected in 3 more places: PDF 4, PDF 6 · no ʻokina added in 1 place: PDF 9'
