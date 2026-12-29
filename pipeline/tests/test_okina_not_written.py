"""test_okina_not_written.py: where the OCR text has no mark for the ʻokina that a reading begins with, apply.py leaves it out (lib/ocrwords.at_its_mark).
Whoever asks later what stands there says the same: the comparison with a person's correction (lib/ocrfix.py), the language step's words
(lib/langcands.py), and the report. Made-up words, synthetic pages, no model.

    python -m pytest tests/test_okina_not_written.py -q
"""

import collections
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from lib import glance, langcands, ocrfix, ocrwords, okinaplaces  # noqa: E402
from test_ocr_corrections import corrected, run, word  # noqa: E402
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
    assert [w for w in words if 'ina' in w] == ['ʻāina', 'āina'] and {'ʻāina', 'āina'} <= forms


def test_the_language_step_leaves_a_quotation_alone(tmp_path):
    words, _forms = words_read(tmp_path, ["'Alana", "Kealoha'", 'sang'], {'forms': {'Alana': 'ʻAlana'}})
    assert words[0] == "'Alana"


def test_the_language_step_keeps_the_marks_around_the_okina(tmp_path):
    line = ['the', '("\'aina),', "'ʻaina", 'lei']
    words, _forms = words_read(tmp_path, line, {'forms': {'aina': 'ʻāina', 'ʻaina': 'ʻāina'}})
    assert words[1:4] == ['("ʻāina', '),', "'ʻāina"], 'a mark in front of a real ʻokina stays'


def test_the_language_step_reads_the_reading_of_a_page_the_same_way(tmp_path):
    """op_page_readings writes the ʻokina over the mark that stands there."""
    line = ['the', "'aina", 'and', 'aina', 'lei']
    words, _forms = words_read(tmp_path, line, {'reading': {'text': 'the ʻāina and ʻāina lei'}})
    assert words == ['the', 'ʻāina', 'and', 'ʻāina', 'lei']


@pytest.mark.parametrize('typed, says', [('ʻāina', 'ʻāina'), ("'ʻāina'", "'ʻāina"), ('hou', "'hou")])
def test_the_language_step_reads_a_correction_as_it_was_typed(tmp_path, typed, says):
    line = ['the', "'aina", 'and', 'lei']
    correction = {'text': f'the {typed} and lei', 'base': "the 'aina and lei"}
    words, _forms = words_read(tmp_path, line, {'forms': {'aina': 'ʻāina'}, 'correction': correction})
    assert words[1] == says


@pytest.mark.parametrize(
    'typed, says',
    [
        (('ʻāina', "'ʻāina'"), ['ʻāina', "'ʻāina"]),
        (("'ʻāina'", 'ʻāina'), ["'ʻāina", 'ʻāina']),
        (('ʻāina', "'ʻāinaloa'"), ['ʻāina', "'ʻāinaloa"]),
        (("'ʻāinaloa'", 'ʻāina'), ["'ʻāinaloa", 'ʻāina']),
        (('ʻāina', '("ʻāina")'), ['ʻāina', 'ʻāina']),
    ],
    ids=['the second in quotes', 'the first in quotes', 'a longer word', 'a longer word first', 'other marks'],
)
def test_the_marks_of_one_corrected_word_say_nothing_about_another(tmp_path, typed, says):
    line = ['the', "'aina", 'and', "'aina", 'lei']
    correction = {'text': 'the {} and {} lei'.format(*typed), 'base': ' '.join(line)}
    chars = chars_of(layer(str(tmp_path / 'src.pdf'), [line]))
    spoken = {'forms': {'aina': 'ʻāina'}, 'correction': correction}
    places, words = langcands.page_places(1, chars, lambda _page: chars, spoken=spoken)
    assert [w.strip() for w in words if 'ina' in w] == says
    assert [(p['text'], p['mcid'], p['first'], p['last']) for p in places] == [('aina', 1, 1, 4), ('aina', 3, 1, 4)]


@pytest.mark.parametrize(
    'typed, says', [(('ʻāina', "'ʻāinaloa'"), 1), (("'ʻāinaloa'", 'ʻāina'), 0)], ids=['second', 'first']
)
def test_the_same_holds_for_a_correction_that_began_with_the_readings(tmp_path, typed, says):
    line = ['the', "'aina", 'and', "'aina", 'lei']
    correction = {
        'text': 'the {} and {} lei'.format(*typed), 'base': ' '.join(line), 'start': 'the ʻāina and ʻāina lei',
    }  # fmt: skip
    words, _forms = words_read(tmp_path, line, {'forms': {'aina': 'ʻāina'}, 'correction': correction})
    found = [w for w in words if 'ina' in w]
    assert found[says] == "'ʻāinaloa" and found[1 - says] == 'ʻāina'


@pytest.mark.parametrize(
    'typed, says',
    [
        (('ʻāina', "'ʻāina'"), ['ʻāina', "'ʻāina"]),
        (("'ʻāina'", 'ʻāina'), ["'ʻāina", 'ʻāina']),
        (("'ʻāina'", "'ʻāina'"), ["'ʻāina", "'ʻāina"]),
        (('ʻāina', 'ʻāina'), ['ʻāina', 'ʻāina']),
        (('ʻāina', '"ʻāina"'), ['ʻāina', 'ʻāina']),
    ],
    ids=['the second', 'the first', 'both', 'none', 'double marks'],
)
def test_quotation_marks_put_around_a_reading_are_read_beside_it(tmp_path, typed, says):
    """The box began with the readings, and the person typed no letter: the PDF gets the marks, and the reading stays the AI's."""
    line = ['the', "'aina", 'and', "'aina", 'lei']
    text, start = 'the {} and {} lei'.format(*typed), 'the ʻāina and ʻāina lei'
    order = {'schema': 'workorder/0.2', 'ocr_words': [{'id': 1, 'text': 'aina', 'reads': 'ʻāina', 'count': 2}]}
    layer(str(tmp_path / 'src.pdf'), [line])
    src, out, _log, _verified = corrected(tmp_path, text=text, wo=order, start=start)
    assert heard(out).split() == text.split()
    chars = chars_of(str(src))
    spoken = {'forms': {'aina': 'ʻāina'}, 'correction': {'text': text, 'base': ' '.join(line), 'start': start}}
    places, words = langcands.page_places(1, chars, lambda _page: chars, spoken=spoken)
    assert [w.strip() for w in words if 'ina' in w] == says
    assert [(p['form'], p['mcid'], p['first'], p['last']) for p in places] == [('ʻāina', 1, 1, 4), ('ʻāina', 3, 1, 4)]


def test_two_marks_in_front_of_a_word_lose_the_one_that_the_okina_replaced(tmp_path):
    correction = {'text': "the 'ʻāina lei", 'base': "the ''aina lei"}
    words, _forms = words_read(tmp_path, ['the', "''aina", 'lei'], {'forms': {}, 'correction': correction})
    assert words[1] == "'ʻāina"


def test_the_places_of_the_words_stay_where_they_were(tmp_path):
    line = ['the', "'aina", 'and', 'aina', 'lei']
    chars = chars_of(layer(str(tmp_path / 'src.pdf'), [line]))
    places, _words = langcands.page_places(1, chars, lambda _page: chars, spoken={'forms': {'aina': 'ʻāina'}})
    found = [(p['form'], p['text'], p['mcid'], p['first'], p['last']) for p in places]
    assert found == [('ʻāina', 'aina', 1, 1, 4), ('āina', 'aina', 3, 0, 3)], 'the letters as the OCR text has them'


def test_the_language_step_reads_a_single_place_the_same_way(tmp_path):
    src = layer(str(tmp_path / 'src.pdf'), [["'Awaii", 'and', 'Awaii']])
    places = [{**place, 'reads': 'ʻAwaiʻi'} for place in places_of(src, form='Awaii')]
    chars = chars_of(src)
    _places, words = langcands.page_places(1, chars, lambda _page: chars, spoken={'forms': {}, 'places': places})
    assert [w.strip() for w in words if 'wai' in w] == ['ʻAwaiʻi', 'Awaiʻi']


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
    assert '**CHECK**' in row and 'in 0 places and 1 place read one by one' in row
    assert 'corrected except for the ʻokina in 1 place: PDF 1' in row and 'no ʻokina added' not in row
    said = [okinaplaces.place_says(place, {'placed': 'Corrected.'}) for place in words['by_place']]
    assert said == ['Corrected.', okinaplaces.PLACE[okinaplaces.PARTIAL]]


SAYS = {
    'ʻAwaiʻi': 'Corrected in this place except for the ʻokina: the OCR text has no mark for one there.',
    'ʻAwaii': 'Left as the OCR read it: the OCR text has no mark for the ʻokina there.',
}


@pytest.mark.parametrize('second, written', [('ʻAwaiʻi', 'Awaiʻi'), ('ʻAwaii', 'Awaii')], ids=['partial', 'unchanged'])
@pytest.mark.parametrize('form', [None, 'ʻAwaiʻi', 'Awaiʻi'], ids=['no shared form', 'the same reading', 'without it'])
def test_the_line_of_a_place_quotes_its_crop_and_says_what_was_left_out(tmp_path, form, second, written):
    """The log keeps what was written, which verify.py holds against the PDF, and beside it what the crop was read as."""
    src = layer(str(tmp_path / 'src.pdf'), [["'Awaii", 'Awaii']])
    places = [{**p, 'reads': reads} for p, reads in zip(places_of(src, form='Awaii'), ['ʻAwaiʻi', second])]
    forms = [{'id': 1, 'text': 'Awaii', 'reads': form, 'count': 2}] if form else []
    _row, review, record = reported(tmp_path, src, {'ocr_words': forms, 'ocr_places': places})
    assert heard(str(tmp_path / 'run' / 'book.pdf')).split() == ['ʻAwaiʻi', written]
    whole, left = record['apply']['ocr_words']['by_place']
    assert okinaplaces.ASKED not in whole and (left['reads'], left[okinaplaces.ASKED]) == (written, second)
    lines = [x for x in review.split('\n') if 'of this word on the page' in x]
    says = '- PDF 1: "Awaii", number {} of this word on the page, was read from its own crop, as "{}". {}'
    assert lines[-1] == says.format(2, second, SAYS[second])
    assert lines[:-1] == ([] if form == 'ʻAwaiʻi' else [says.format(1, 'ʻAwaiʻi', 'Corrected in this place.')])


def test_the_line_of_a_place_from_an_older_log_quotes_what_it_has():
    row = {'text': 'Awaii', 'nth': 2, 'reads': 'Awaiʻi', 'outcome': 'placed', okinaplaces.KEY: okinaplaces.PARTIAL}
    line = okinaplaces.place_line(row, 'Awaiʻi', ocrwords.PLACE_SAYS)
    assert line.endswith(f'as "Awaiʻi". {SAYS["ʻAwaiʻi"]}')
    row = {'text': 'Awaii', 'nth': 1, 'reads': 'Awaii', 'outcome': 'no_reading', 'unread': 'none'}
    line = okinaplaces.place_line(row, None, ocrwords.PLACE_SAYS)
    assert line.endswith(f'has no reading of its own. {ocrwords.PLACE_SAYS["no_reading"]}')


@pytest.mark.parametrize(
    'line, reading, heard_, raw, row_says, table, card',
    [
        (
            ["'aina", 'aina'],
            ('aina', 'ʻāina'),
            ['ʻāina', 'āina'],
            (2, 1),
            'in 1 places · corrected except for the ʻokina in 1 place: PDF 1 ·',
            '1, 1 corrected except for the ʻokina, since the OCR text has no mark for it',
            'Corrected in 1 place. Corrected except for the ʻokina in 1 place: the OCR text has no mark for one there.',
        ),
        (
            ["'Olena", 'Olena'],
            ('Olena', 'ʻOlena'),
            ['ʻOlena', 'Olena'],
            (1, 1),
            'in 1 places · no ʻokina added in 1 place: PDF 1 ·',
            '1, 1 without the ʻokina, since the OCR text has no mark for it',
            'Corrected in 1 place. No ʻokina was added in front of the word in 1 place: the OCR text has no mark for one there.',
        ),
        (
            ["'Alana", "Kealoha'", 'Alana'],
            ('Alana', 'ʻAlana'),
            ["'Alana", "Kealoha'", 'Alana'],
            (0, 2),
            'in 0 places · no ʻokina added in 2 places: PDF 1 ·',
            '1 without the ʻokina, since the OCR text has no mark for it, 1 without the ʻokina, since the mark there opens a quotation',
            'No ʻokina was added in front of the word in 1 place: the OCR text has no mark for one there. '
            'No ʻokina was added in front of the word in 1 place: the mark there opens a quotation and was kept.',
        ),
        (
            ["'Alania", "Kealoha'", 'sang', 'Alania'],
            ('Alania', 'ʻAlānia'),
            ["'Alānia", "Kealoha'", 'sang', 'Alānia'],
            (2, 2),
            'in 0 places · corrected except for the ʻokina in 2 places: PDF 1 ·',
            '1 corrected except for the ʻokina, since the OCR text has no mark for it, 1 corrected except for the ʻokina, since the mark there opens a quotation',
            'Corrected except for the ʻokina in 1 place: the OCR text has no mark for one there. '
            'Corrected except for the ʻokina in 1 place: the mark there opens a quotation and was kept.',
        ),
    ],
    ids=['partly corrected', 'unchanged', 'a quotation', 'a quotation, partly corrected'],
)
def test_each_place_is_said_once_with_what_became_of_it(tmp_path, line, reading, heard_, raw, row_says, table, card):
    text, reads = reading
    src = layer(str(tmp_path / 'src.pdf'), [line])
    order = {'ocr_words': [{'id': 1, 'text': text, 'reads': reads, 'count': 2}]}
    row, review, record = reported(tmp_path, src, order)
    assert heard(str(tmp_path / 'run' / 'book.pdf')).split() == heard_
    words = record['apply']['ocr_words']
    (form,) = words['by_form']
    assert (form['found'], form['no_mark']) == raw, 'what was written, which verify.py holds against the PDF'
    assert '**CHECK**' in row and row_says in row, row
    assert f'| {text} | {reads} | AI | {table} |' in review
    assert ocrwords.placed_words(form, words) == card
    done, all_ = okinaplaces.counts(form, words)
    assert (done, all_) == (sum(x.startswith('ʻ') for x in heard_), 2)
    items = [x for x in record['glance']['issues'] if 'corrected in every place' in x['text']]
    rows = [x for x in record['glance']['issues'] if x['text'].startswith(glance.FAIL_LABEL[glance.OCRW_ROW])]
    assert len(items) == 1 and not rows


@pytest.mark.parametrize(
    'second, heard_, table, card',
    [
        (
            'ʻAwaiʻi',
            'Awaiʻi',
            '1, 1 read one by one, 2 corrected except for the ʻokina, since the OCR text has no mark for it',
            'Corrected in 1 place. 1 place was read one by one. '
            'Corrected except for the ʻokina in 2 places: the OCR text has no mark for one there.',
        ),
        (
            'ʻAwaii',
            'Awaii',
            '1, 1 read one by one, 1 corrected except for the ʻokina, since the OCR text has no mark for it, '
            '1 without the ʻokina, since the OCR text has no mark for it',
            'Corrected in 1 place. 1 place was read one by one. '
            'Corrected except for the ʻokina in 1 place: the OCR text has no mark for one there. '
            'No ʻokina was added in front of the word in 1 place: the OCR text has no mark for one there.',
        ),
    ],
)
def test_a_place_read_one_by_one_is_said_once_too(tmp_path, second, heard_, table, card):
    """Four places of one form: the first two have readings of their own, the other two get the form's."""
    src = layer(str(tmp_path / 'src.pdf'), [["'Awaii", 'Awaii', "'Awaii", 'Awaii']])
    places = [{**p, 'reads': reads} for p, reads in zip(places_of(src, form='Awaii'), ['ʻAwaiʻi', second])]
    order = {'ocr_words': [{'id': 1, 'text': 'Awaii', 'reads': 'ʻAwaiʻi', 'count': 4}], 'ocr_places': places}
    row, review, record = reported(tmp_path, src, order)
    assert heard(str(tmp_path / 'run' / 'book.pdf')).split() == ['ʻAwaiʻi', heard_, 'ʻAwaiʻi', 'Awaiʻi']
    words = record['apply']['ocr_words']
    (form,) = words['by_form']
    assert (form['found'], form['single_places'], form['no_mark']) == (2, 2, 2)
    assert f'| Awaii | ʻAwaiʻi | AI | {table} |' in review
    assert sum(int(part.split()[0]) for part in table.split(', ') if part[0].isdigit()) == 4
    assert ocrwords.placed_words(form, words) == card
    assert 'in 1 places and 1 place read one by one ·' in row


def test_the_list_of_the_pipeline_names_each_word_with_its_pages_once():
    counted = collections.Counter(
        {
            ('aina', 7, okinaplaces.PARTIAL, okinaplaces.NO_MARK): 3,
            ('aina', 4, okinaplaces.PARTIAL, okinaplaces.NO_MARK): 1,
            ('aina', 7, okinaplaces.PARTIAL, okinaplaces.QUOTATION): 1,
            ('Olena', 7, okinaplaces.UNCHANGED, okinaplaces.NO_MARK): 2,
        }
    )
    log = {okinaplaces.KEY: okinaplaces.log_rows(counted), 'by_form': [{'text': 'aina', 'found': 9}]}
    why = okinaplaces.reasons(okinaplaces.left_out(log))
    for part in (
        'Corrected except for the ʻokina, since the OCR text has no mark for it: "aina" (PDF 4, PDF 7).',
        'Corrected except for the ʻokina, since the mark there opens a quotation: "aina" (PDF 7).',
        'Not changed, since the OCR text has no mark for it: "Olena" (PDF 7).',
    ):
        assert why.count(part) == 1
    pages = lambda ns: ', '.join(f'PDF {n}' for n in ns)  # noqa: E731
    assert okinaplaces.row_end(log, pages) == (
        ' · corrected except for the ʻokina in 5 places: PDF 4, PDF 7 · no ʻokina added in 2 places: PDF 7'
    )
    assert okinaplaces.full(log) == 4 and okinaplaces.left_out({}) == []


def test_a_log_from_before_says_what_it_knows():
    form = {'text': 'Olena', 'reads': 'ʻOlena', 'found': 3, 'no_mark': 2}
    log = {'by_form': [form], 'no_mark': {'places': 2, 'pages': [1]}}
    assert ocrwords.placed_words(form, log) == ocrwords.placed_words(form)
    assert ocrwords.placed_words(form).startswith('Corrected in 3 places. No ʻokina was added')
    assert okinaplaces.table_cell(form, log) == '3, 2 without the ʻokina, since the OCR text has no mark for it'
    assert okinaplaces.row_end(log, lambda ns: f'PDF {ns[0]}') == ' · no ʻokina added in 2 places: PDF 1'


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
