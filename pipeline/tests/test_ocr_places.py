"""One word form read place by place (a book can print "Hawaii" and "Hawaiʻi", and the OCR reads both alike), and one character for the ʻokina.

    python -m pytest tests/test_ocr_places.py -q

Synthetic pages through the real apply.py and verify.py; nothing is sent.
"""

import json
import os
import re
import sys

import pdfplumber
import pikepdf
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from lib import c2groups, langcands, morepasses, ocrfix, ocrwords, plumb_fix, topics  # noqa: E402, F401
from lib import workorder_check as wc  # noqa: E402
from lib.replayevidence import short  # noqa: E402
from review import core, ocrcover  # noqa: E402
from test_ocr_corrections import form_ops, run  # noqa: E402
from test_ocr_word_pieces import heard, layer, unharmed  # noqa: E402
from test_pagereads import hawaiian_pdf, spans  # noqa: E402

FORM = {'id': 1, 'text': 'Hawaii', 'reads': 'Hawaiʻi', 'count': 3}


# ------------------------------------------------------------------ one ʻokina
@pytest.mark.parametrize(
    'reading, want',
    [
        ("Hawai'i", 'Hawaiʻi'),
        ('Hawai‘i', 'Hawaiʻi'),
        ('Hawai’i', 'Hawaiʻi'),
        ('Hawai`i', 'Hawaiʻi'),
        ("Hawai'i's", "Hawaiʻi's"),
        ('Hawai‘i’s', 'Hawaiʻi’s'),
        ("O'ahu", 'Oʻahu'),
        ("Ka'a'awa", 'Kaʻaʻawa'),
        ("Kaua'i-O'ahu", 'Kauaʻi-Oʻahu'),
        ('ʻŌ‘ō', 'ʻŌʻō'),
    ],
)
def test_a_mark_that_stands_for_an_okina_is_written_as_one(reading, want):
    assert ocrwords.one_okina(reading) == want


@pytest.mark.parametrize(
    'reading',
    [
        'Hawaiʻi’s',
        "Hawaiʻi's",
        "Hawaii's",
        'Hawaii’s',
        "don't",
        'don’t',
        "Jun'ichi",
        "Xi'an",
        "Qur'an",
        "ma'am",
        "qu'il",
        "l'anno",
        'l’état',
        "o'clock",
        "I'm",
        "we're",
        '‘one',
        "'em",
        "kings'",
        'Hawaiʻi',
        'Hawaii',
        "rock'n'roll",
        "'tis",
        "Ma'mūn",
        "k'e",
        "O'Neill",
        "D'Angelo",
        '',
        "'",
        "Lee's",
    ],
)
def test_every_other_apostrophe_or_quote_stays(reading):
    assert ocrwords.one_okina(reading) == reading


def test_the_answer_is_changed_in_the_order_and_not_in_what_the_ai_sent():
    digest_ = digest([{'id': 1, 'text': 'Hawaii', 'count': 2, 'pages': [1]}], [])
    answer = {'1': "Hawai'i"}
    order = {'ocr_words': answer}
    assert wc.check(order, digest_, set(), {1}) == []
    assert order['ocr_words'][0]['reads'] == 'Hawaiʻi' and answer == {'1': "Hawai'i"}


# ------------------------------------------------------------------ which forms, and where
def test_the_rarest_forms_are_read_place_by_place_until_the_cap():
    ranked = [('Hawaii', 70), ("Hawaii's", 40), ('nibbiina', 30), ('ofHawaii', 15), ('Hawaiian', 9), ('Hawaiis', 1)]
    assert ocrwords.forms_by_place(ranked) == (['ofHawaii', 'Hawaiian'], ['Hawaii', "Hawaii's"])
    assert ocrwords.forms_by_place([("Hawaii's", 60)]) == (["Hawaii's"], []) and ocrwords.forms_by_place(
        [("Hawaii's", 61)]
    ) == ([], ["Hawaii's"])


def test_a_reply_for_the_list_that_todays_begins_with_is_used():
    first = {4: 'abc'}.get
    assert ocrwords.replay_verdict('abc', 'xyz', 4, 8, first) == ('same list', None)
    assert ocrwords.replay_verdict('abd', 'xyz', 4, 8, first)[0] == 'list changed'
    assert ocrwords.replay_verdict('abc', 'xyz', 8, 4, first)[0] == 'list changed'  # a list that lost forms
    assert ocrwords.replay_verdict(None, 'xyz', 4, 8, first)[0] == 'list changed'


def chars_of(path):
    with pdfplumber.open(path) as pdf:
        return pdf.pages[0].chars


def places_of(path, form='Hawaii', first=101):
    """The places of a form on the page, as audit.py lists them."""
    words = list(ocrwords.words(chars_of(path)))
    return [
        {'id': first + k, 'of': 1, 'text': form, 'page': 1, 'nth': nth, 'at': ocrwords.corner(words[n])}
        for k, (n, nth) in enumerate(
            (n, nth) for n, (text, nth) in enumerate(ocrwords.occurrences(words)) if text == form
        )
    ]


def applied(tmp_path, lines, readings, forms=(FORM,), change=None, page=None, **layer_options):
    """readings: {which place of "Hawaii": its reading}. change: a function on the places of the order. page: the AI's reading of the whole page."""
    src, out, order = (
        layer(str(tmp_path / 'src.pdf'), lines, **layer_options),
        str(tmp_path / 'out.pdf'),
        tmp_path / 'wo.json',
    )
    places = [{**p, 'reads': readings[p['nth']]} for p in places_of(src) if p['nth'] in readings]
    for p in places if change else ():
        change(p)
    whole = {'page_readings': [{'page': 1, 'text': page}]} if page else {}
    order.write_text(json.dumps({'schema': 'workorder/0.2', 'ocr_words': list(forms), 'ocr_places': places, **whole}))
    run('apply.py', src, order, out)
    run('verify.py', src, out)
    with open(out + '.log.json', encoding='utf-8') as log, open(out + '.verify.json', encoding='utf-8') as verified:
        return src, out, json.load(log), json.load(verified)


LINES = [['Hawaii', 'and', 'Hawaii'], ['the', 'Hawaii', 'sea']]


@pytest.mark.parametrize('rewritable', [True, False])
def test_two_readings_of_one_spelling_on_the_same_page(tmp_path, rewritable):
    src, out, log, verified = applied(tmp_path, LINES, {2: 'Hawaii'}, rewritable=rewritable)
    assert heard(out).split() == ['Hawaiʻi', 'and', 'Hawaii', 'the', 'Hawaiʻi', 'sea']
    (row,) = log['ocr_words']['by_form']
    assert (
        (row['found'], row['single_places']) == (2, 1)
        and [x['outcome'] for x in log['ocr_words']['by_place']] == ['kept']
        and not log.get('deferred')
    )
    unharmed(verified)


def test_a_place_is_read_where_its_form_has_no_reading(tmp_path):
    src, out, log, verified = applied(tmp_path, LINES, {3: 'Hawaiʻi'}, forms=())
    assert heard(out).split() == ['Hawaii', 'and', 'Hawaii', 'the', 'Hawaiʻi', 'sea']
    assert [x['outcome'] for x in log['ocr_words']['by_place']] == ['placed']
    unharmed(verified)


def test_a_form_whose_places_all_have_their_own_reading_is_not_called_missing(tmp_path):
    src, out, log, _ = applied(tmp_path, LINES, {1: 'Hawaii', 2: 'Hawaii', 3: 'Hawaii'})
    assert heard(out) == heard(src) and not log.get('deferred')
    assert 'Not found' not in ocrwords.placed_words(log['ocr_words']['by_form'][0])


def test_a_place_that_is_not_where_the_order_says_is_left_for_a_person(tmp_path):
    def move(place):
        place['at'] = [place['at'][0] + 3, place['at'][1]]

    src, out, log, _ = applied(tmp_path, LINES, {2: 'Hawaiʻī'}, change=move)
    assert [x['outcome'] for x in log['ocr_words']['by_place']] == ['not_found'] and 'Hawaiʻī' not in heard(out)
    (deferred,) = [x for x in log['deferred'] if 'reading of their own' in x['what']]
    assert deferred['pages'] == [1]


@pytest.mark.parametrize('rewritable', [True, False])
def test_where_a_place_cannot_be_found_its_page_keeps_the_ocr_spelling_of_the_words_that_may_be_it(
    tmp_path, rewritable
):
    """Three "Hawaii" on the page, each read by itself. The second one's corner has moved: its reading is not used, and nor is the form's, since the
    print may spell it the way the OCR does. The other two get what was read there."""

    def move(place):
        if place['nth'] == 2:
            place['at'] = [place['at'][0] + 3, place['at'][1]]

    src, out, log, verified = applied(
        tmp_path, LINES, {1: 'Hawaiʻi', 2: 'Hawaii', 3: 'Hawaiʻī'}, change=move, rewritable=rewritable
    )
    assert heard(out).split() == ['Hawaiʻi', 'and', 'Hawaii', 'the', 'Hawaiʻī', 'sea']
    assert [x['outcome'] for x in log['ocr_words']['by_place']] == ['placed', 'not_found', 'placed']
    (row,) = log['ocr_words']['by_form']
    assert (row['found'], row['not_placed'], row['not_placed_pages']) == (0, 1, [1])
    assert sorted(d['pages'] for d in log['deferred']) == [[1], [1]]
    unharmed(verified)
    assert verified['ocr_places'] == {'logged': 3, 'wrong': [], 'not_told': []}


@pytest.mark.parametrize('rewritable', [True, False])
def test_a_place_without_a_reading_keeps_its_ocr_text_beside_a_form_that_has_one(tmp_path, rewritable):
    def unread(place):
        if place['nth'] == 2:
            place['unread'] = ocrwords.PLACE_LEFT_OUT

    src, out, log, verified = applied(tmp_path, LINES, {2: 'Hawaii'}, change=unread, rewritable=rewritable)
    assert heard(out).split() == ['Hawaiʻi', 'and', 'Hawaii', 'the', 'Hawaiʻi', 'sea']
    (row,) = log['ocr_words']['by_form']
    assert (row['found'], row['unread_places'], row.get('single_places')) == (2, 1, None)
    (said,) = log['deferred']
    assert said['what'] == 'OCR words left with their OCR spelling in single places: 1' and said['pages'] == [1]
    assert topics.for_exec(said['what'], strict=True) == 'OCR and Text'
    assert '1 place was left as the OCR read it, without a reading of its own.' in ocrwords.placed_words(row)
    unharmed(verified)


# ------------------------------------------------------------------ verify.py: the reading stands at the place that was read
@pytest.mark.parametrize('rewritable', [True, False])
@pytest.mark.parametrize('nth', [1, 2])
def test_a_reading_is_found_at_its_own_place_when_the_line_has_the_word_twice(tmp_path, rewritable, nth):
    src, out, log, verified = applied(
        tmp_path, [['Hawaii', 'and', 'Hawaii']], {nth: 'Hawaiʻi', 3 - nth: 'Hawaii'}, forms=(), rewritable=rewritable
    )
    assert heard(out).split()[2 * nth - 2] == 'Hawaiʻi'
    unharmed(verified)
    assert verified['text_pages_changed'] == [] and verified['ocr_places'] == {'logged': 2, 'wrong': [], 'not_told': []}


def verified_with(src, out, log, **place):
    """verify.py again, with a log whose first place says something else."""
    log['ocr_words']['by_place'][0].update(place)
    with open(out + '.log.json', 'w', encoding='utf-8') as file:
        json.dump(log, file)
    run('verify.py', src, out)
    with open(out + '.verify.json', encoding='utf-8') as file:
        return json.load(file)


@pytest.mark.parametrize('rewritable', [True, False])
@pytest.mark.parametrize('lines, corrected, named', [(LINES, 3, 1), (LINES, 2, 1), (LINES, 1, 3)])
def test_a_log_that_names_another_occurrence_than_the_one_corrected_fails(
    tmp_path, rewritable, lines, corrected, named
):
    """Each word is a run of its own here, so the log names another run than the one the word stands in."""
    src, out, log, verified = applied(tmp_path, lines, {corrected: 'Hawaiʻi'}, forms=(), rewritable=rewritable)
    assert verified['ocr_places'] == {'logged': 1, 'wrong': [], 'not_told': []}
    other = places_of(src)[named - 1]
    again = verified_with(src, out, log, nth=other['nth'], at=other['at'])
    assert again['text_pages_changed'] == [1]
    assert [(x['page'], x['text'], x['found']) for x in again['ocr_places']['wrong']] == [(1, 'Hawaii', 'Hawaii')]


ONE_TEXT = 'BT /F1 11 Tf 72 500 Td (Hawaii na Hawaii) Tj ET'  # the whole line in one operator
APART = 'BT /F1 11 Tf 72 500 Td (Hawaii ) Tj (na ) Tj (Hawaii) Tj ET'


def one_run(tmp_path, words, readings, **log_says):
    """The three words in one run. readings: {place: its reading}. (source, result, log, what verify.py says)"""
    src, out, order = str(tmp_path / 'src.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'wo.json'
    hawaiian_pdf(src, True, words)
    places = [{**p, 'reads': readings[p['nth']]} for p in places_of(src) if p['nth'] in readings]
    order.write_text(json.dumps({'schema': 'workorder/0.2', 'ocr_words': [], 'ocr_places': places}))
    run('apply.py', src, order, out)
    with open(out + '.log.json', encoding='utf-8') as file:
        log = json.load(file)
    return src, out, log, verified_with(src, out, log, **log_says)


@pytest.mark.parametrize('words', [ONE_TEXT, APART], ids=['one operator', 'three operators'])
@pytest.mark.parametrize('corrected, other', [(1, 2), (2, 1)])
def test_inside_one_run_the_word_itself_is_compared(tmp_path, words, corrected, other):
    """The run holds both words, so its number says nothing. What is read at each word does, also where only spoken text was added."""
    src, out, log, verified = one_run(tmp_path, words, {corrected: 'Hawaiʻi', other: 'Hawaii'})
    assert [x['outcome'] for x in log['ocr_words']['by_place']] == (
        ['placed', 'kept'] if corrected == 1 else ['kept', 'placed']
    )
    assert spans(out) and verified['text_pages_changed'] == []
    assert verified['ocr_places'] == {'logged': 2, 'wrong': [], 'not_told': []}
    first, second = places_of(src)
    for row, place in zip(log['ocr_words']['by_place'], (second, first)):  # the log takes one for the other
        row.update(nth=place['nth'], at=place['at'])
    again = verified_with(src, out, log)
    assert again['text_pages_changed'] == [1]
    assert sorted(x['found'] for x in again['ocr_places']['wrong']) == ['Hawaii', 'Hawaiʻi']


def test_a_place_that_was_to_stay_and_is_spoken_otherwise_fails(tmp_path):
    src, out, log, _verified = one_run(tmp_path, ONE_TEXT, {1: 'Hawaiʻi'})
    (row,) = log['ocr_words']['by_place']
    again = verified_with(src, out, log, outcome='no_reading', reads='Hawaii', unread=ocrwords.PLACE_LEFT_OUT)
    assert [x['found'] for x in again['ocr_places']['wrong']] == ['Hawaiʻi']


def test_a_logged_place_that_is_nowhere_on_the_page_is_not_told(tmp_path):
    src, out, log, _verified = applied(tmp_path, LINES, {3: 'Hawaiʻi'}, forms=())
    again = verified_with(src, out, log, at=[400.0, 700.0])
    assert again['ocr_places'] == {
        'logged': 1,
        'wrong': [],
        'not_told': [{'page': 1, 'id': log['ocr_words']['by_place'][0]['id']}],
    }


def test_a_place_reading_that_adds_punctuation_is_refused(tmp_path):
    src, out, log, _ = applied(tmp_path, LINES, {2: 'Hawaii.'})
    assert [x['op'] for x in log['rejected']] == ['ocr_places 102'] and heard(out).split()[2] == 'Hawaiʻi'


def test_the_place_is_told_by_its_spot_when_the_words_come_in_another_order(tmp_path):
    src = layer(str(tmp_path / 'src.pdf'), LINES)
    second = places_of(src)[1]
    words = list(ocrwords.words(chars_of(src)))
    (found,) = ocrwords.single_readings(words[::-1], [second])
    assert words[::-1][found] is words[2]


# ------------------------------------------------------------------ a page that the AI also read whole
@pytest.mark.parametrize('rewritable', [True, False])
@pytest.mark.parametrize(
    'page, own, want, outcome',
    [
        ('Hawaii nā Hawaii', 'Hawaii', 'Hawaiʻi nā Hawaii', 'kept'),  # the reading of the form doesn't take this place
        ('Hawaii nā Hawaii', 'Hawaiʻī', 'Hawaiʻi nā Hawaiʻī', 'placed'),
        ('Hawaii nā Hawaiʻi', 'Hawaiʻi', 'Hawaiʻi nā Hawaiʻi', 'in_page_reading'),
        ('Hawaii nā Hawaiʻi', 'Hawaii', 'Hawaiʻi nā Hawaiʻi', 'page_differs'),
    ],
)
def test_a_place_on_a_page_read_whole_is_kept_or_named_to_a_person(tmp_path, rewritable, page, own, want, outcome):
    """The page's reading comes before the readings of single words, and rewrites only the words that it changes."""
    _src, out, log, verified = applied(tmp_path, [['Hawaii na Hawaii']], {2: own}, page=page, rewritable=rewritable)
    assert heard(out).split() == want.split()
    assert [x['outcome'] for x in log['ocr_words']['by_place']] == [outcome]
    named = [d for d in log['deferred'] if d['what'].startswith('OCR words that the AI read in two ways')]
    assert [d['pages'] for d in named] == ([[1]] if outcome == 'page_differs' else [])
    assert topics.for_exec('OCR words that the AI read in two ways: 1', strict=True) == 'OCR and Text'
    unharmed(verified)


@pytest.mark.parametrize(
    'page, own, outcome',
    [
        ('Hawaii nā Hawaii', 'Hawaii', 'in_page_reading'),
        ('Hawaii nā Hawaii', 'Hawaiʻi', 'page_differs'),
        ('Hawaii nā Hawaiʻi', 'Hawaii', 'page_differs'),
        ('Hawaii nā Hawaiʻi', 'Hawaiʻi', 'in_page_reading'),
    ],
)
def test_a_place_in_a_line_spoken_as_the_page_reading_is_never_overruled_in_silence(tmp_path, page, own, outcome):
    """In this font the whole line gets one spoken text, the page's reading, so no other reading can be put into it."""
    src, out, order = str(tmp_path / 'src.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'wo.json'
    hawaiian_pdf(src, True, 'BT /F1 11 Tf 72 500 Td (Hawaii na Hawaii) Tj ET')
    places = [{**p, 'reads': own} for p in places_of(src) if p['nth'] == 2]
    order.write_text(
        json.dumps(
            {
                'schema': 'workorder/0.2',
                'ocr_words': [FORM],
                'ocr_places': places,
                'page_readings': [{'page': 1, 'text': page}],
            }
        )
    )
    run('apply.py', src, order, out)
    with open(out + '.log.json', encoding='utf-8') as file:
        log = json.load(file)
    assert spans(out) == [page]
    assert [x['outcome'] for x in log['ocr_words']['by_place']] == [outcome]
    named = [d for d in log['deferred'] if d['what'].startswith('OCR words that the AI read in two ways')]
    assert len(named) == (outcome == 'page_differs')


@pytest.mark.parametrize(
    'page, own, want, outcome',
    [
        (
            'Hawaii nā Hawaii',
            'Hawaii',
            'Hawaiʻi nā Hawaii',
            'in_page_reading',
        ),  # the reading of the form doesn't take this place
        ('Hawaii nā Hawaii', 'Hawaiʻī', 'Hawaiʻi nā Hawaiʻī', 'placed'),
        ('Hawaii nā Hawaiʻi', 'Hawaiʻi', 'Hawaiʻi nā Hawaiʻi', 'in_page_reading'),
        ('Hawaii nā Hawaiʻi', 'Hawaii', 'Hawaiʻi nā Hawaiʻi', 'page_differs'),
    ],
)
def test_a_place_in_a_line_rewritten_whole_by_the_page_reading_keeps_its_own(tmp_path, page, own, want, outcome):
    """A negative font size under a turned matrix draws the letters as usual, but the line can't be measured, so the page's reading rewrites it as
    one text and the place is found in that text. verify.py's text check isn't asked: it names every line of this kind that two steps rewrote."""
    src, out, order = (
        layer(str(tmp_path / 'src.pdf'), [['Hawaii na Hawaii']], rewritable=True),
        str(tmp_path / 'out.pdf'),
        tmp_path / 'wo.json',
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        drawn = pdf.pages[0].Resources.XObject.OCR
        body, turned = re.subn(rb'72 (\d+) Td /F1 11 Tf', rb'-1 0 0 -1 72 \1 Tm /F1 -11 Tf', drawn.read_bytes())
        drawn.write(body)
        pdf.save(src)
    assert turned == 1
    places = [{**p, 'reads': own} for p in places_of(src) if p['nth'] == 2]
    whole = {'page_readings': [{'page': 1, 'text': page}]}
    order.write_text(json.dumps({'schema': 'workorder/0.2', 'ocr_words': [], 'ocr_places': [], **whole}))
    run('apply.py', src, order, out)
    assert [name for name, _args in form_ops(out)[0]].count('Tj') == 1 and heard(out).split() == page.split()
    order.write_text(json.dumps({'schema': 'workorder/0.2', 'ocr_words': [FORM], 'ocr_places': places, **whole}))
    run('apply.py', src, order, out)
    run('verify.py', src, out)
    with open(out + '.log.json', encoding='utf-8') as log, open(out + '.verify.json', encoding='utf-8') as verified:
        log, verified = json.load(log), json.load(verified)
    assert heard(out).split() == want.split()
    assert [x['outcome'] for x in log['ocr_words']['by_place']] == [outcome]
    named = [d for d in log['deferred'] if d['what'].startswith('OCR words that the AI read in two ways')]
    assert len(named) == (outcome == 'page_differs')
    assert verified['pixel_pages_differing'] == [] and verified['untagged_chars'] == 0


@pytest.mark.parametrize(
    'then, now, start, word',
    [
        ('Hawaii na Hawaii', 'Hawaiʻi nā Hawaii', 10, 'Hawaii'),
        ('Hawaii na Hawaii', 'Hawaiʻi nā Hawaii', 3, 'Hawaiʻi'),
        ('Hawaii na Hawaii', 'Hawaii nāHawaii', 10, None),  # two words became one
        ('Hawaii na', 'Hawaii na', 6, None),  # a space
    ],
)
def test_a_word_is_found_again_in_a_text_that_was_rewritten(then, now, start, word):
    found = ocrwords.word_now(then, now, start)
    assert (found and found.group(0)) == word


def test_a_place_that_cannot_be_compared_is_named_to_a_person():
    assert ocrwords.beside_page_reading({'text': 'Hawaii', 'reads': 'Hawaii'}, [None], True) == 'page_differs'
    assert (
        ocrwords.beside_page_reading({'text': 'Hawaii', 'reads': 'Hawaiʻi'}, [re.match(r'\S+', 'Hawaii')], False)
        == 'page_differs'
    )


# ------------------------------------------------------------------ a saved answer is used for the same places only
SPOT = {'id': 101, 'of': 1, 'text': 'Hawaii', 'page': 1, 'nth': 2, 'at': [40.0, 90.0]}


@pytest.mark.parametrize(
    'change', [{'at': [52.0, 90.0]}, {'nth': 1}, {'page': 2}, {'of': 3}, {'text': 'Hawaiian'}, {'id': 102}]
)
def test_a_place_that_moved_is_another_place(change):
    """A changed PDF can have the word at another spot, or the two places of one page the other way round, with the same words and ids."""
    moved = {**SPOT, **change}
    assert ocrwords.places_print([moved]) != ocrwords.places_print([SPOT]) == ocrwords.places_print([dict(SPOT)])
    assert morepasses.sig('ocr_words', moved) != morepasses.sig('ocr_words', SPOT)
    assert morepasses.sig('ocr_words', dict(SPOT)) == morepasses.sig('ocr_words', SPOT)


def test_the_saved_answers_about_forms_still_fit():
    """Their signature is the one that earlier runs stored: the word alone, wherever it stands."""
    form = {'id': 1, 'text': 'Hawaii', 'count': 3, 'pages': [1]}
    assert morepasses.sig('ocr_words', form) == [1, None, short(['Hawaii'])]


# ------------------------------------------------------------------ the check, the review page and the approval
def digest(forms, places):
    return {
        'source': {'pages': 3},
        'elements': [],
        'figures': [],
        'styles': [],
        'tables': [],
        'lists': [],
        'ocr_words': forms,
        'ocr_places': places,
    }


PLACES = [
    {'id': 2, 'of': 1, 'text': 'Hawaii', 'page': 2, 'nth': 1, 'at': [10.0, 20.0]},
    {'id': 3, 'of': 1, 'text': 'Hawaii', 'page': 2, 'nth': 2, 'at': [50.0, 20.0]},
]
BOOK = digest([{'id': 1, 'text': 'Hawaii', 'count': 2, 'pages': [2]}], PLACES)


def order_of(answers, sent=(1, 2, 3)):
    order = {'ocr_words': answers}
    return order, [x['why'] for x in wc.check(order, BOOK, set(), set(sent))]


def test_every_answer_about_a_place_is_kept():
    """Also one that reads as its form does: were it left out, nothing would tell it from a place without an answer."""
    order, why = order_of({'1': 'Hawaiʻi', '2': "Hawai'i", '3': 'Hawaii'})
    assert why == [] and [x['reads'] for x in order['ocr_words']] == ['Hawaiʻi']
    assert order['ocr_places'] == [{**PLACES[0], 'reads': 'Hawaiʻi'}, {**PLACES[1], 'reads': 'Hawaii'}]
    order, why = order_of({'2': 'Hawaiʻi', '3': 'Hawaii'})
    assert why == [] and 'ocr_words' not in order and [x['id'] for x in order['ocr_places']] == [2, 3]


@pytest.mark.parametrize(
    'answers, sent, reason, dropped',
    [
        ({'1': 'Hawaiʻi', '3': 'Hawaii'}, (1, 2, 3), ocrwords.PLACE_LEFT_OUT, []),
        ({'1': 'Hawaiʻi', '2': 'Tokyo', '3': 'Hawaii'}, (1, 2, 3), ocrwords.PLACE_REFUSED, [ocrwords.TOO_DIFFERENT]),
        (
            {'1': 'Hawaiʻi', '2': 'Hawaiʻi', '3': 'Hawaii'},
            (1, 3),
            ocrwords.PLACE_UNSENT,
            ['its word sheet was not sent'],
        ),
    ],
)
def test_a_place_without_a_usable_answer_never_takes_the_reading_of_its_form(answers, sent, reason, dropped):
    order, why = order_of(answers, sent)
    assert why == dropped
    assert order['ocr_places'] == [{**PLACES[0], 'reads': 'Hawaii', 'unread': reason}, {**PLACES[1], 'reads': 'Hawaii'}]


def test_a_place_without_an_answer_is_left_alone_when_no_form_reading_reaches_it():
    assert 'ocr_places' not in order_of({})[0]
    longer = digest(
        [
            {'id': 1, 'text': 'Hawaii', 'count': 1, 'pages': [2]},
            {'id': 2, 'text': "Hawaii's", 'count': 2, 'pages': [2]},
        ],
        [{'id': 3, 'of': 2, 'text': "Hawaii's", 'page': 2, 'nth': 1, 'at': [10.0, 20.0]}],
    )
    order = {'ocr_words': {'1': 'Hawaiʻi'}}  # apply.py reads "Hawaii" inside "Hawaii's" too
    wc.check(order, longer, set(), {1, 2, 3})
    assert [(x['id'], x['unread']) for x in order['ocr_places']] == [(3, ocrwords.PLACE_LEFT_OUT)]


def test_a_checked_order_passes_the_check_again_unchanged():
    order, _ = order_of({'1': 'Hawaiʻi', '3': 'Hawaii'})
    for as_typed in (False, True):
        again = json.loads(json.dumps(order))
        assert wc.check(again, BOOK, set(), {1, 2, 3}, as_typed=as_typed) == [] and again == order


MANY = {
    **digest(
        [
            {'id': 1, 'text': 'Hawaii', 'count': 59, 'pages': [1, 2]},
            {'id': 2, 'text': 'Hawaiian', 'count': 58, 'pages': [2]},
            {'id': 3, 'text': 'nibbiina', 'count': 70, 'pages': [3]},
        ],
        [],
    ),
    'ocr_forms_one_reading': [{'text': 'Hawaii', 'count': 59}, {'text': 'Hawaiian', 'count': 58}],
}
ALL_ALIKE = {'1': 'Hawaiʻi', '2': 'Hawaiʻian', '3': 'nibbāna'}


def test_a_form_with_too_many_places_to_read_keeps_its_ocr_text():
    """Nobody has looked at 59 and 58 places, and the print may spell them in two ways. Other forms take their one reading, however often they stand."""
    order = {'ocr_words': dict(ALL_ALIKE)}
    dropped = wc.check(order, MANY, set(), {1, 2, 3})
    assert [x['text'] for x in order['ocr_words']] == ['nibbiina'] and 'ocr_places' not in order
    assert [(x['text'], x['why']) for x in dropped] == [('Hawaii', ocrwords.TOO_MANY), ('Hawaiian', ocrwords.TOO_MANY)]
    entry = ocrwords.too_many_deferral(dropped)
    assert (
        entry['what'].endswith(': 2')
        and entry['pages'] == [1, 2]
        and '"Hawaii", first read as "Hawaiʻi"' in entry['why']
    )
    assert ocrwords.too_many_deferral([]) is None


def test_a_form_that_is_read_inside_one_with_too_many_places_gets_no_reading_either():
    """apply.py reads "Hawaii" in "Hawaii's" too, so a reading of "Hawaii" would be written at the 61 places of the longer word."""
    longer = digest(
        [
            {'id': 1, 'text': 'Hawaii', 'count': 2, 'pages': [2]},
            {'id': 4, 'text': "Hawaii's", 'count': 61, 'pages': [1]},
        ],
        PLACES,
    )
    longer['ocr_forms_one_reading'] = [{'text': "Hawaii's", 'count': 61}]
    order = {'ocr_words': {'1': 'Hawaiʻi', '2': 'Hawaiʻi', '3': 'Hawaii'}}
    assert [x['why'] for x in wc.check(order, longer, set(), {1, 2, 3, 4})] == [ocrwords.TOO_MANY]
    assert 'ocr_words' not in order and [x['reads'] for x in order['ocr_places']] == ['Hawaiʻi', 'Hawaii']


@pytest.mark.parametrize('whose', [{'every_caption': False}, {'as_typed': True}], ids=['an older prompt', 'a person'])
def test_an_older_answer_and_a_person_may_give_one_reading_to_many_places(whose):
    order = {'ocr_words': dict(ALL_ALIKE)}
    assert wc.check(order, MANY, set(), {1, 2, 3}, **whose) == [] and len(order['ocr_words']) == 3


def test_an_older_answer_was_not_asked_about_places():
    order = {'ocr_words': {'1': 'Hawaiʻi'}}
    wc.check(order, BOOK, set(), {1, 2, 3}, every_caption=False)
    assert 'ocr_places' not in order


@pytest.mark.parametrize(
    'ocr, marked, answer, reads',
    [
        ("O'ahu", False, "O'ahu", 'Oʻahu'),
        ("O'ahu", False, "‘O'ahu", 'Oʻahu'),  # ‘Oʻahu is an island: the quotation mark stands outside the word
        ("O'ahu", False, '‘O‘ahu', 'Oʻahu'),
        ('aina', False, '‘āina', 'āina'),
        ('aina', True, '‘āina', 'ʻāina'),  # the OCR text has "‘aina"
        ('aina', False, 'ʻāina', 'ʻāina'),  # the letter itself
        ('ʻaina', True, '‘āina', 'ʻāina'),
    ],
)
def test_a_quotation_mark_in_front_of_a_word_is_an_okina_only_where_the_ocr_has_a_mark(ocr, marked, answer, reads):
    noted = marked and not ocr.startswith(
        ocrwords.OKINA
    )  # there the mark is a letter of the form, so the audit notes nothing
    book = digest(
        [{'id': 1, 'text': ocr, 'count': 1, 'pages': [1], **({ocrwords.MARK_BEFORE: True} if noted else {})}], []
    )
    for every_caption in (None, False):  # an answer to an older prompt: its record lists no such mark
        order = {'ocr_words': {'1': answer}}
        why = [x['why'] for x in wc.check(order, book, set(), {1}, every_caption=every_caption)]
        assert [x['reads'] for x in order.get('ocr_words') or []] == [reads]
        listed = answer[0] in ocrwords.OKINA_LIKE and not marked and every_caption is None
        assert why == ([ocrwords.QUOTE_LEFT_OUT] if listed else [])


def test_the_spelling_that_a_person_typed_stays():
    book = digest([{'id': 1, 'text': 'Hawaii', 'count': 1, 'pages': [1]}], [])
    order = {'ocr_words': [{'id': 1, 'text': 'Hawaii', 'reads': 'Hawai‘i', 'count': 1}]}
    assert wc.check(order, book, set(), {1}, as_typed=True) == []
    assert order['ocr_words'][0]['reads'] == 'Hawai‘i'


def test_the_audit_says_where_a_mark_stands_before_a_word():
    assert [
        w for w in ('‘aina', "('aina)", 'ʻaina', 'aina', '(aina', '"aina', "aina'", '') if ocrwords.mark_before(w)
    ] == ['‘aina', "('aina)"]


def test_the_language_step_reads_the_places_own_spelling(tmp_path):
    src = layer(str(tmp_path / 'src.pdf'), [['(Hawaii)', 'and', 'Hawaii']])
    place, _other = places_of(src)
    spoken = {'forms': {}, 'places': [{**place, 'reads': 'Hawaiʻi'}]}
    chars = chars_of(src)
    _places, words = langcands.page_places(1, chars, lambda p: chars, spoken=spoken)
    assert [w.strip() for w in words if 'awai' in w] == ['(Hawaiʻi)', 'Hawaii']


def test_a_correction_keeps_the_places_own_reading():
    now = ocrfix.readings_now(
        ['Hawaii', 'and', 'Hawaii'], [[], [], []], [], {'Hawaii': 'Hawaiʻi'}, [], [], [], {2: ('Hawaii', 'Hawaii')}
    )
    assert now.now[0] == 'Hawaiʻi' and now.now.get(2, 'Hawaii') == 'Hawaii'


def cards_of(order):
    return {it['id']: it for it in core.build_items(order, BOOK) if it['key'].startswith('ocr_')}


def decided(order, **choices):
    """The order after a person's choices and the check that "Finish review" makes: {id: reading} of the forms, and of the places."""
    done = core.apply_decisions(
        order,
        list(cards_of(order).values()),
        {k.replace('_1', 's:1').replace('_p', '_places:'): v for k, v in choices.items()},
    )
    assert wc.check(done, BOOK, set(), {1, 2, 3}, as_typed=True) == []
    return [{x['id']: x['reads'] for x in done.get(key) or []} for key in ('ocr_words', 'ocr_places')], done


def test_a_place_read_as_its_form_has_no_card_and_follows_the_forms(tmp_path):
    order, _ = order_of({'1': 'Hawaiʻi', '2': 'Hawaiʻi', '3': 'Hawaii'})
    assert set(cards_of(order)) == {'ocr_words:1', 'ocr_places:3'}
    changed = {'ocr_word_1': {'status': 'changed', 'value': 'Hawaiʻī'}}
    assert decided(order, **changed)[0] == [{1: 'Hawaiʻī'}, {2: 'Hawaiʻī', 3: 'Hawaii'}]
    assert decided(order, ocr_word_1={'status': 'rejected'})[0] == [{}, {3: 'Hawaii'}]
    assert decided(order)[0] == [{1: 'Hawaiʻi'}, {2: 'Hawaiʻi', 3: 'Hawaii'}]
    for choice in (
        {'status': 'changed', 'value': 'Hawaiʻī'},
        {'status': 'rejected'},
    ):  # an approval sees the same readings, with the order and without it
        told = ocrcover._decided(order, {'ocr_words:1': choice}, [])
        assert {k: v for k, v in told.items() if v is not None} == ocrcover._attached(
            decided(order, ocr_word_1=choice)[1]
        )


def test_a_place_without_a_reading_has_a_card_that_a_person_decides():
    order, _ = order_of({'1': 'Hawaiʻi', '3': 'Hawaiʻi'})
    card = cards_of(order)['ocr_places:2']
    assert card['context']['unread'] == ocrwords.PLACE_LEFT_OUT
    kept, done = decided(order, ocr_p2={'status': 'approved'})
    assert kept[1] == {2: 'Hawaii', 3: 'Hawaiʻi'} and not any('unread' in x for x in done['ocr_places'])
    kept, done = decided(order, ocr_p2={'status': 'changed', 'value': 'Hawaiʻī'})
    assert kept[1] == {2: 'Hawaiʻī', 3: 'Hawaiʻi'} and not any('unread' in x for x in done['ocr_places'])
    assert decided(order, ocr_p2={'status': 'rejected'})[0][1] == {3: 'Hawaiʻi'}  # read as everywhere else
    assert [x.get('unread') for x in decided(order)[1]['ocr_places']] == [ocrwords.PLACE_LEFT_OUT, None]


def test_the_review_page_has_a_card_for_the_place(tmp_path):
    order, _ = order_of({'1': 'Hawaiʻi', '2': 'Hawaiʻi', '3': 'Hawaii'})
    cards = {it['id']: it for it in core.build_items(order, BOOK) if it['key'].startswith('ocr_')}
    assert (
        set(cards) == {'ocr_words:1', 'ocr_places:3'}
        and cards['ocr_places:3']['page'] == 2
        and cards['ocr_places:3']['context']['form_reads'] == 'Hawaiʻi'
    )
    rejected = core.apply_decisions(order, list(cards.values()), {'ocr_places:3': {'status': 'rejected'}})
    assert [x['id'] for x in rejected['ocr_places']] == [2] and rejected['ocr_words'] == order['ocr_words']
    changed = core.apply_decisions(
        order, list(cards.values()), {'ocr_places:3': {'status': 'changed', 'value': 'Hawaiʻī'}}
    )
    assert changed['ocr_places'][1]['reads'] == 'Hawaiʻī'


def test_a_form_with_a_place_of_its_own_is_not_approved_in_a_group():
    order, _ = order_of({'1': 'Hawaiʻi', '3': 'Hawaii'})
    why = {}
    cards = core.build_items(order, BOOK)
    cards[0]['context']['word'] = 'word/1.png'
    assert c2groups.word_groups(cards, {'Hawaii': [(2, None), (2, None)]}, set(), why) == []
    assert why == {'ocr_words:1': 'one of its places has a reading of its own'}


def test_an_approval_names_the_places_too():
    order, _ = order_of({'1': 'Hawaiʻi', '2': 'Hawaiʻi', '3': 'Hawaii'})
    form_only = {'ocr_words': order['ocr_words'], 'ocr_places': order['ocr_places'][:1]}
    assert list(ocrcover.inputs(order, {}, BOOK)['places']) == ['2'] and 'places' not in ocrcover.inputs(
        {'ocr_words': order['ocr_words']}, {}, BOOK
    )
    assert ocrcover._differ(ocrcover._attached(order), ocrcover._attached(form_only)) == [('w', '3')]


def test_a_reading_moved_to_the_other_occurrence_is_another_approval():
    """The same id, word and reading on the same page: only which of its two places it is has changed."""

    def covered(place):
        return ocrcover.inputs({'ocr_places': [{**place, 'id': 2, 'reads': 'Hawaiʻi'}]}, {}, BOOK)['places']

    first, second = PLACES
    assert covered(first) != covered(second)
    assert covered(first) != covered({**first, 'nth': 2}) and covered(first) != covered({**first, 'at': [50.0, 20.0]})
    assert covered(first) == covered(dict(first))
