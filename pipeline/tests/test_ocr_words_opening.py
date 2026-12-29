"""test_ocr_words_opening.py: Hawaiian words whose only mark is the ʻokina they begin with ("'Ohana"), which an OCR program prints as a quote mark.

    python -m pytest tests/test_ocr_words_opening.py -q

What is tested: which words are found, how the audit counts and orders them, and that the ʻokina is written only over a mark that stands in the
OCR text. Synthetic pages through the real audit.py, apply.py and verify.py; nothing is sent.
"""

import collections
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
import scanbook  # noqa: E402
from lib import apply_ocrwords, ocrwords, topics  # noqa: E402
from lib import workorder_check as wc  # noqa: E402
from test_ocr_corrections import run, word  # noqa: E402
from test_ocr_places import digest, places_of  # noqa: E402
from test_ocr_word_pieces import heard, layer, unharmed, words_run  # noqa: E402

BARE = 'OCR word forms not corrected in every place, where the ʻokina at the start was left out: '


# ------------------------------------------------------------------ which words
@pytest.mark.parametrize(
    'word, found',
    [
        ("'Olena", True),
        ("'Ulu,", True),
        ('‘Oli', True),
        ('(`Olapa).', True),
        ("'Olena's", True),
        ("'Ohana-based", True),
        ('Olena', False),
        ('"Olena', False),
        ("'one", False),
        ("'One-sided", False),
        ("'One's", False),
        ("'Ape", False),
        ("'Kealoha", False),
        ("'em", False),
        ("'ii", False),
        ("'aloha'", False),
        ("'aloha',", False),
        ("'aloha.’", False),
        ('ʻOlena', False),
        ("'", False),
        ('', False),
    ],
)
def test_a_word_that_may_begin_with_an_okina(word, found):
    assert ocrwords.opening_okina(word) is found


@pytest.mark.parametrize(
    'word, following, closed',
    [
        ("'Alana", ["Kealoha'"], True),
        ("'Alana", ["Kealoha,'", 'a', 'singer'], True),
        ("'Alana", ['Kealoha’38,'], True),  # a page number of an index right after the mark
        ("'Alana'", [], True),
        ("'Alana", ['a', 'b', 'c', 'd', "e'"], True),
        ("'Alana", ['a', 'b', 'c', 'd', 'e', "f'"], False),
        ("'Olena", ["Keola's", 'don’t', "'Oli", 'lei'], False),
        ("'Olena", [], False),
    ],
)
def test_a_closing_quotation_mark_near_the_word(word, following, closed):
    assert ocrwords.has_closing_quote_ahead(word, following) is closed


@pytest.mark.parametrize(
    'text, form, reading, quotation, want',
    [
        ("'Olena", 'Olena', 'ʻOlena', False, (0, 'ʻOlena')),
        ("('Olena)", 'Olena', 'ʻOlena', False, (1, 'ʻOlena')),
        ('Olena', 'Olena', 'ʻOlena', False, (0, 'Olena')),
        ('(Aina)', 'Aina', 'ʻĀina', False, (1, 'Āina')),
        ("'Alana", 'Alana', 'ʻAlana', True, (1, 'Alana')),
        ('Olena', 'Olena', '‘Olena', False, (0, 'Olena')),  # a person typed the quote mark
        ("'Olena", 'Olena', '‘Olena', False, (0, '‘Olena')),
        (
            '‘ʻaina',
            'ʻaina',
            'ʻāina',
            False,
            (1, 'ʻāina'),
        ),  # the ʻokina is a letter of the form, the mark a quotation mark
        ("'nibbiina", 'nibbiina', 'nibbāna', False, (1, 'nibbāna')),
        ('Olena', 'Olena', 'ʻ', False, (0, 'Olena')),
    ],
)
def test_an_okina_is_written_only_over_a_mark(text, form, reading, quotation, want):
    start = text.find(form)
    assert ocrwords.at_its_mark(text, start, start + len(form), reading, quotation) == want


# ------------------------------------------------------------------ the audit
def audited(tmp_path, pages):
    source = scanbook.layer(str(tmp_path / 'book.pdf'), pages)
    run('audit.py', source, tmp_path / 'audit')
    with open(tmp_path / 'audit' / 'digest.json', encoding='utf-8') as file:
        return json.load(file)


def test_the_audit_counts_every_place_and_lists_these_words_after_the_others(tmp_path):
    listed = audited(
        tmp_path,
        [
            [['The', 'Ohelo', 'by', 'the', 'sea'], ['one', "'Olena", 'lei', 'and', "'Olena,"]],
            [["'Ohelo", 'and', 'nibbiina', "Hawai'i"], ['a', "'one", 'day', "'Olena"]],
            [["'Alana", "Kealoha'", 'sang'], ['the', "'Ulu", 'tree', "Hawai'i", 'Hawaii']],
        ],
    )
    words = listed['ocr_words']
    assert [(w['id'], w['text'], w['count']) for w in words] == [
        (1, "Hawai'i", 2),
        (2, 'nibbiina', 1),
        (3, 'Hawaii', 1),
        (4, 'Olena', 3),
        (5, 'Ohelo', 2),
        (6, 'Ulu', 1),
    ]
    assert {w['text']: w.get(ocrwords.MARK_BEFORE) for w in words[3:]} == {'Olena': True, 'Ohelo': None, 'Ulu': True}
    assert all(set(w) <= {'id', 'text', 'count', 'pages', ocrwords.MARK_BEFORE} for w in words)
    # the crop shows the first place with the mark, and the review page opens the first page named
    assert [w['pages'] for w in words[3:]] == [[1, 2], [2, 1], [3]]


def test_a_quotation_is_no_mark_of_an_okina_in_the_count(tmp_path):
    listed = audited(tmp_path, [[["'Alana", 'sang', 'to', 'us', 'all'], ["'Alana", "Kealoha'", 'sang']]])
    (word,) = listed['ocr_words']
    assert (word['text'], word['count'], word.get(ocrwords.MARK_BEFORE)) == ('Alana', 2, None)


def test_words_with_a_mark_in_front_leave_the_other_numbers_alone(tmp_path):
    lines = [['nibbiina', 'Hawaii', 'and', 'Hawaii'], ['the', 'riipa', 'riipa', 'of', 'tathiigata']]
    (tmp_path / 'a').mkdir()
    (tmp_path / 'b').mkdir()
    before = audited(tmp_path / 'a', [lines])
    after = audited(tmp_path / 'b', [[["'Ulu", "'Ulu", "'Ulu", "'Oli"], *lines]])
    assert after['ocr_words'][: len(before['ocr_words'])] == before['ocr_words']
    assert [w['text'] for w in after['ocr_words'][len(before['ocr_words']) :]] == ['Ulu', 'Oli']
    assert [(p['of'], p['text'], p['nth']) for p in after['ocr_places']] == [
        (p['of'], p['text'], p['nth']) for p in before['ocr_places']
    ]


def test_the_answer_for_such_a_word_passes_the_check():
    book = digest([{'id': 1, 'text': 'Olena', 'count': 1, 'pages': [1], ocrwords.MARK_BEFORE: True}], [])
    order = {'ocr_words': {'1': '‘Olena'}}
    assert wc.check(order, book, set(), {1}) == [] and order['ocr_words'][0]['reads'] == 'ʻOlena'


# ------------------------------------------------------------------ what is written
def bare_entries(log):
    return [x for x in log.get('deferred') or [] if x['what'].startswith(BARE)]


@pytest.mark.parametrize('rewritable', [True, False])
def test_the_okina_takes_the_place_of_the_mark_and_is_never_added(tmp_path, rewritable):
    src, out, log, by, v = words_run(
        tmp_path,
        [["'Olena", 'and', 'Olena', "('Olena)"], ["'|Ole|na", 'Olena.', 'lei']],
        {'Olena': 'ʻOlena'},
        rewritable=rewritable,
        counts={'Olena': 5},
    )
    assert heard(out).split() == ['ʻOlena', 'and', 'Olena', '(ʻOlena)', 'ʻOlena', 'Olena.', 'lei']
    assert by['Olena'] == {'text': 'Olena', 'reads': 'ʻOlena', 'found': 3, 'expected': 5, 'no_mark': 2}
    (entry,) = bare_entries(log)
    assert entry['pages'] == [1] and '"Olena" (PDF 1)' in entry['why']
    assert topics.for_exec(entry['what'], strict=True) == 'OCR and Text'
    assert ocrwords.placed_words(by['Olena']) == (
        'Corrected in 3 places. No ʻokina was added in front of the word in 2 places: the OCR text has no mark for one there.'
    )
    unharmed(v)


@pytest.mark.parametrize(
    'word, want',
    [
        ("'Olena's", "ʻOlena's"),
        ("Olena's", "Olena's"),
        ("'Olena).26", 'ʻOlena).26'),
        ('Olena).26', 'Olena).26'),
        ("'Olena", 'ʻOlena'),
        ('Olena', 'Olena'),
    ],
)
def test_a_possessive_or_a_note_number_gets_no_okina_without_a_mark_either(tmp_path, word, want):
    src, out, log, by, v = words_run(tmp_path, [['the', word, 'lei']], {'Olena': 'ʻOlena'})
    assert heard(out).split() == ['the', want, 'lei']
    assert bool(bare_entries(log)) is (word == want)
    unharmed(v)


@pytest.mark.parametrize('typed', ['ʻOlena', '‘Olena'])
def test_a_reading_that_a_person_typed_gets_no_mark_of_its_own_either(tmp_path, typed):
    src, out, log, by, v = words_run(tmp_path, [["'Olena", 'and', 'Olena']], {'Olena': typed})
    assert heard(out).split() == [typed, 'and', 'Olena']
    unharmed(v)


def test_the_rest_of_a_reading_is_written_without_the_okina(tmp_path):
    src, out, log, by, v = words_run(tmp_path, [["O'opu", 'and', "'O'opu"]], {"O'opu": 'ʻOʻopu'}, counts={"O'opu": 2})
    assert heard(out).split() == ['Oʻopu', 'and', 'ʻOʻopu']
    assert (by["O'opu"]['found'], by["O'opu"]['no_mark']) == (2, 1) and len(bare_entries(log)) == 1
    unharmed(v)


def test_a_quotation_keeps_its_mark(tmp_path):
    """The mark in front of a word opens a quotation when a closing one follows on the line: also where the answer gives an ʻokina."""
    lines = [["'Alana", "Kealoha'", 'sang'], ["'Alana", 'sang', 'of', 'the', 'green', 'sea', "'aloha'"]]
    src, out, log, by, v = words_run(tmp_path, lines, {'Alana': 'ʻAlana', 'aloha': 'ʻaloha'})
    assert heard(out).split() == [
        "'Alana", "Kealoha'", 'sang', 'ʻAlana', 'sang', 'of', 'the', 'green', 'sea', "'aloha'",
    ]  # fmt: skip
    assert (by['Alana']['found'], by['Alana']['no_mark']) == (1, 1)
    unharmed(v)


@pytest.mark.parametrize(
    'lines, written, bare, missed',
    [
        ([["'Alana", "Kealoha'", 'sang']], [], 1, 0),
        ([["'Alana", 'sang']], [(0, "'Alana", 'ʻAlana')], 0, 0),
        # the two can't be told apart in such text: neither is written, and the open one is listed as not corrected
        ([["'Alana", "Kealoha'"], ["'Alana", 'sang']], [], 1, 1),
    ],
)
def test_a_quotation_keeps_its_mark_where_the_text_cannot_be_followed(monkeypatch, lines, written, bare, missed):
    """Each word drawn by an operator of its own, in a run whose letters can't be followed: the closing mark stands in another operator."""
    texts = [w for line in lines for w in line]
    job = apply_ocrwords._Words()
    job.fixes = job.reads = {'Alana': 'ʻAlana'}
    job.ends, job.seen = (), None
    job.found, job.covered, job.hidden, job.exact = (collections.Counter() for _ in range(4))
    job.bare, job.missed = (collections.defaultdict(collections.Counter) for _ in range(2))
    job.without = collections.Counter()
    subs = collections.defaultdict(list)

    def read_words(_run, _job, sheet):
        sheet.wcs = [word(w, 10 + 80 * i, 100 + 20 * n) for n, line in enumerate(lines) for i, w in enumerate(line)]
        sheet.words, sheet.persons = [(w, None) for w in texts], [None] * len(texts)
        sheet.cand, sheet.sp = [('page', i, w) for i, w in enumerate(texts)], []
        sheet.loose, sheet.done, sheet.held, sheet.owns, sheet.subs = set(range(len(texts))), {}, set(), {}, subs
        sheet.here, sheet.un = collections.Counter(), collections.Counter()
        sheet.unsure, sheet.away, sheet.settled, sheet.unclear, sheet.quoted = (set() for _ in range(5))

    monkeypatch.setattr(apply_ocrwords, '_read_words', read_words)
    monkeypatch.setattr(apply_ocrwords, '_write_words', lambda *_: None)
    apply_ocrwords._respell_page(None, job, 1, None)
    assert [(k, texts[k][a:b], new) for k, xs in subs.items() for a, b, new in xs] == written
    assert (job.found['Alana'], job.bare['Alana'][1], job.missed['Alana'][1]) == (len(written), bare, missed)


def test_a_place_with_a_reading_of_its_own_gets_no_okina_without_a_mark(tmp_path):
    src = layer(str(tmp_path / 'src.pdf'), [["'Awaii", 'and', 'Awaii', 'Awaii']])
    places = places_of(src, form='Awaii')
    for place, reads in zip(places, ['ʻAwaiʻi', 'ʻAwaiʻi', 'ʻAwaii']):
        place['reads'] = reads
    order, out = tmp_path / 'wo.json', str(tmp_path / 'out.pdf')
    order.write_text(json.dumps({'schema': 'workorder/0.2', 'ocr_words': [], 'ocr_places': places}))
    run('apply.py', src, order, out)
    run('verify.py', src, out)
    with open(out + '.log.json', encoding='utf-8') as log, open(out + '.verify.json', encoding='utf-8') as verified:
        log, verified = json.load(log), json.load(verified)
    assert heard(out).split() == ['ʻAwaiʻi', 'and', 'Awaiʻi', 'Awaii']
    assert [(x['reads'], x['outcome']) for x in log['ocr_words']['by_place']] == [
        ('ʻAwaiʻi', 'placed'),
        ('Awaiʻi', 'placed'),
        ('Awaii', 'kept'),
    ]
    assert not verified['ocr_places']['wrong'] and len(bare_entries(log)) == 1
    unharmed(verified)


def test_a_word_known_by_its_mark_alone_is_never_looked_for_inside_another(tmp_path):
    """ "Ulu" stands at the end of "Honolulu" and "the" + "ulu" would look like two words run together."""
    lines = [['the', 'Hono'] * 5] * 4 + [["'ulu", 'theulu', 'Honoulu', 'ulus']]
    src, out, log, by, v = words_run(tmp_path, lines, {'ulu': 'ʻulu'})
    assert heard(out).split()[-4:] == ['ʻulu', 'theulu', 'Honoulu', 'ulus']
    assert not {'run_together', 'run_together_left'} & set(log['ocr_words']) and not log.get('deferred')
    unharmed(v)
