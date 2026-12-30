"""lib/pagereads.py (#227, checklist 3.1, 3.5): passages of running Hawaiian on a page of another language, and a page reading that
can only change the passage's own words. The lines are made up for these tests from everyday words; no book is quoted."""

import json
import pytest
from lib import pagereads as G
from lib import reportoutcomes
import test_page_costs as T

ENGLISH = [
    'The chant below was sung at the opening of the house, and the',
    'guests answered each line before they came in from the rain.',
]
CHANT = ['E komo mai i ka hale nei', 'O ka makani ke aloha o ka aina', 'Ua ala ka manu i ke kai']


# ------------------------------------------------------------------ choosing
def test_a_chant_on_an_english_page_is_found_and_the_english_around_it_is_not():
    assert G.passages(ENGLISH + CHANT + ENGLISH) == [(2, 4)]
    assert G.passages(ENGLISH * 8) == []


BESIDE = [
    'Ua ala ka manu nui The large bird is awake',
    'Ke kani nei ka pahu And the drum is sounding',
    'E komo i ka hale nei Come into this house',
    'Ua malu ke kula The field is quiet now',
    'He wai no ka mahina Water for the moon',
    'E hele aku kaua i uka Let us walk upland',
]


def test_hawaiian_beside_its_english_is_listed_for_a_person():
    """The two halves of a line: no running passage, so no reading is chosen, and a person is told. Other lists and an English page with a few Hawaiian words aren't."""
    assert (
        G.passages(BESIDE) == []
        and G.beside_english(ENGLISH + BESIDE + ENGLISH)
        and G.unread_hawaiian('\r\n'.join(BESIDE + ENGLISH))
    )
    assert not G.beside_english(BESIDE[:5]) and G.beside_english(
        BESIDE[:3] + ['Second verse'] + BESIDE[3:]
    )  # six lines at least, with a line or two between them
    assert not G.beside_english(BESIDE[:3] + ENGLISH * 2 + BESIDE[3:])
    assert not G.beside_english(ENGLISH * 8) and not G.beside_english(CHANT * 4)  # one language only
    assert not G.beside_english(
        ['Ka Pua o ka Lanai The flower, 22', 'Ke Kai o ka Ua The rainy sea, 23'] * 4
    )  # an index
    assert not G.beside_english(
        ['Kalani Keola and his brother', 'Leilani Makana came too late', 'Kona Hilo the two towns'] * 3
    )  # names in English lines
    assert not G.beside_english(
        ['Make home time more like work', 'Here are the old red boats'] * 5
    )  # English words of Hawaiian shape
    assert not G.unread_hawaiian('') and not G.unread_hawaiian(
        '\n'.join(BESIDE + CHANT)
    )  # a passage on the page is read anyway


def test_one_long_line_is_enough_and_one_short_one_is_not():
    assert G.passages(ENGLISH + ['O ka makani ke aloha o ka aina nei'] + ENGLISH) == [(2, 2)]
    assert G.passages(ENGLISH + ['Ke aloha nei'] + ENGLISH) == []


@pytest.mark.parametrize(
    'lines',
    [
        ['Ka Pua o ka Lanai, 2207', 'Ke Kai o ka Mahina, 2208', 'Ka Nani o ka Ua, 315, 318'],  # an index of titles
        ['4071 Ka Pua o ka Lanai o ka Mahina', '4072 Ke Kai o ka Ua i ka Po'],  # numbered catalog entries
        ['He hale no Ma-ku-lo-a (Ma-ku-lo-a) i ke kai o ka la'],  # a word respelled for its sound
        ['Ka mahina (ka ma«hi na) o ke kai', 'He pua (he pu.a) i ka ua nui'],  # each word respelled for its sound
        ['ke lu nei mao', 'ke lu nei mao'],  # two lines of another language, the same words
        ['mahi.na kapu.a moku.a o ka lani', 'hale.a lani.o ke kula i ka po'],  # a syllable drill
        ['Ka Lua o ka Mahina, Ka 7 C4', 'Ke Kula o ka Manu, Wa 30 B2'],  # place names with map references
        ['Ka Moolelo a ke Keiki i ke Kula 58', 'He Pule no ka Ua a me ka Makani 204'],  # a contents page
        ['ao hana i ka ke kino la manu', 'e hale i ke keiki lani ma nui'],  # words in alphabetical order
        ['Lani-i-ke-kai, Lani-o-ka-ua', 'Moku-o-ka-la, Pua-i-ka-ao, Kalo'],  # names joined by hyphens
        ['Lanai, Kauai, Maui, Oahu', 'Puna, Kau, Hilo, Kona'],  # place names: no particle
        ['Kalani Keola Makana Leilani Nohea', 'Kaimana Kalea Malia Pualani'],  # people
        ['IOi iOO OiO O i IO OO', 'iOOi OIi O i OOi Oi iO'],  # a table's zeros and ones
        ['o o o o o o o o', 'i i i i i i i i'],
    ],
)  # a page read sideways
def test_lists_drills_names_and_noise_are_not_passages(lines):
    assert G.passages(ENGLISH + lines + ENGLISH) == []


def test_a_tahitian_song_is_not_hawaiian_even_where_two_of_its_lines_look_it():
    alike = ['mai ia noa ana e', 'e pua hina e ia nei iho']
    song = ['te fare rahi e tiare', 'aita vau e rere', *alike, 'te pape e tahe i te ru', 'aita ra i para']
    assert G.passages(song) == []
    assert G.passages(ENGLISH + alike + ENGLISH) != []  # the lines around it are what tell


def test_an_english_line_that_names_a_maori_place_does_not_hide_the_hawaiian_below_it():
    assert G.passages(
        ['The singers of Te Roto and Tiramoa, of Te Ara and Ngatiroa, stood beside us at the door', *CHANT]
    ) == [(1, 3)]


def test_a_translation_printed_under_each_line_is_not_in_the_passage():
    lines = [
        x
        for pair in zip(
            CHANT, ['Come into this house', 'The wind is the love of the land', 'The birds rise by the sea']
        )
        for x in pair
    ]
    assert G.passages(lines) == [(0, 0), (2, 2), (4, 4)]


def test_early_hawaiian_printed_with_t_and_r_is_still_hawaiian():
    assert (
        G.passages(
            ['Taroa ke keiki', 'no ka moku o Mahina nei', 'Rutama ke kane a ke kahuna', 'ua hele i ka la 22', 'Tirahai']
        )
        != []
    )  # names with t and r around it


# ------------------------------------------------------------------ words to lines, as the audit has them
def page(lines, height=10):
    """A page's words as ocrwords.words gives them (one character stands for a word)."""
    return [
        [{'text': w, 'x0': 72 + 40 * k, 'x1': 100 + 40 * k, 'top': 100 + 14 * n, 'bottom': 100 + 14 * n + height}]
        for n, x in enumerate(lines)
        for k, w in enumerate(x.split())
    ]


def test_the_audits_choice_gives_the_passage_with_its_neighbors():
    c = G.page_choice(iter(page(ENGLISH * 3 + CHANT + ENGLISH)))  # ocrwords.words yields its words once
    assert not c['whole'] and len(c['passages']) == 1
    p = c['passages'][0]
    assert (
        p['text'] == ' '.join(CHANT)
        and p['before'] == ' '.join(ENGLISH[1].split()[-8:])
        and p['after'] == ' '.join(ENGLISH[0].split()[:8])
    )


def test_a_page_of_hawaiian_is_chosen_whole_as_before():
    c = G.page_choice(page(CHANT * 6))
    assert c['whole'] and c['passages'] == [] and c['share'] >= G.SHARE_MIN


# ------------------------------------------------------------------ writing: nothing outside the passage can change
@pytest.mark.parametrize(
    'listed, noun, says',
    [
        (
            [{'page': 7, 'passages': [{}]}],
            'page with Hawaiian text',
            '1 scanned page holds a passage in Hawaiian (PDF 7); its OCR has no ʻokina or kahakō, and it was not read by the AI',
        ),
        ([{'page': 3}], 'mostly Hawaiian page', '1 scanned page looks mostly Hawaiian (PDF 3); its OCR'),
        (
            [{'page': 3}, {'page': 4}],
            'mostly Hawaiian pages',
            '2 scanned pages look mostly Hawaiian (PDF 3, 4); their OCR has no ʻokina or kahakō, and they were not read by the AI',
        ),
        (
            [{'page': 3}, {'page': 7, 'passages': [{}]}, {'page': 9, 'passages': [{}]}],
            'pages with Hawaiian text',
            '1 scanned page looks mostly Hawaiian (PDF 3) and 2 scanned pages hold a passage in Hawaiian (PDF 7, 9); their OCR',
        ),
    ],
    ids=['a passage', 'a whole page', 'whole pages', 'both'],
)
def test_the_report_names_a_page_with_a_passage_apart_from_a_hawaiian_page(listed, noun, says):
    assert G.listed_noun(listed) == noun
    pages = lambda ns: 'PDF ' + ', '.join(map(str, ns))
    words = G.unread_words(listed, pages, reportoutcomes.NOT_READ)
    assert words.startswith(says) and 'or the step ended with an error' in words
    again = G.unread_words(listed, pages, reportoutcomes.REUSED)
    assert again.startswith(says) and '(reused saved reply)' in again and 'error' not in again


def choice(lines, a, b):
    t = [w for x in lines for w in x.split()]
    first = sum(len(x.split()) for x in lines[:a])
    return t, G.passage_record(t, first, first + sum(len(x.split()) for x in lines[a : b + 1]) - 1)


def test_a_change_inside_is_taken_and_the_same_kind_of_change_outside_is_refused():
    lines = ['See the aina and the hale of', *CHANT, 'where the aina is named again']
    ocr, p = choice(lines, 1, 3)
    ai = ' '.join(lines).replace('aina', 'ʻāina').replace('nei', 'nēia').split()
    ch, n = G.align_passages(ocr, ai, [p])
    inside = range(7, 7 + len(' '.join(CHANT).split()))
    assert {ocr[i]: r for i, r in ch.items()} == {'aina': 'ʻāina'} and all(i in inside for i in ch)
    assert n['outside_kept'] == 2 and n['changed'] == 1 and n['ties'] == 0
    assert len(G.align(ocr, ai)[0]) == 3  # the whole-page rule would have changed all three


def test_the_word_before_and_the_word_after_stay_as_they_are():
    lines = ['the hale', 'O ka makani ke aloha o ka aina', 'ka hale']
    ocr, p = choice(lines, 1, 1)
    ai = 'the hāle Ō ka makani ke aloha o ka ʻāina kā hale'.split()
    ch, _ = G.align_passages(ocr, ai, [p])
    assert sorted(ch.values()) == ['Ō', 'ʻāina'] and min(ch) == 2 and max(ch) == 9


def test_old_spelling_printed_without_marks_stays_as_printed():
    ocr, p = choice(CHANT, 0, 2)
    assert G.align_passages(ocr, ocr, [p])[0] == {}


def test_a_line_printed_twice_changes_only_where_it_was_chosen():
    """The same line in the English text and in the chant: its words are told apart by the words around them."""
    line = 'O ka makani ke aloha o ka aina'
    lines = ['He wrote', line, 'in his letter and later', line, 'Ua ala ka manu']
    ocr, p = choice(lines, 3, 3)
    ai = ' '.join(lines).replace('aina', 'ʻāina').split()
    ch, n = G.align_passages(ocr, ai, [p])
    assert list(ch) == [2 + 8 + 5 + 7] and n['outside_kept'] == 1


def test_the_same_lines_with_the_same_neighbors_are_refused():
    ocr = ('ka la ' + 'O ka makani ke aloha o ka aina ka la ' * 3).split()
    p = G.passage_record(ocr, 2, 9)
    p = dict(p, before='ka la', after='ka la')
    assert G.locate(ocr, p) is None
    ch, n = G.align_passages(ocr, [w.replace('aina', 'ʻāina') for w in ocr], [p])
    assert ch == {} and n['passages_refused'] == 1


def test_a_tie_between_two_places_in_the_reading_leaves_the_word():
    """The reading holds the line twice, the OCR once: forward and backward pair it with different copies."""
    ocr, p = choice(['E ala ka manu nui i ke kai'], 0, 0)
    ai = 'E ala kā manu nui i ke kai E ala ka manu nui i kē kai'.split()
    ch, n = G.align_passages(ocr, ai, [p])
    assert ch == {} and n['ties'] >= 1


def test_a_reading_without_the_passage_changes_nothing():
    ocr, p = choice(ENGLISH + CHANT, 2, 4)
    ch, n = G.align_passages(ocr, ' '.join(ENGLISH).split() + 'a short summary of three Hawaiian lines'.split(), [p])
    assert ch == {} and n['passages_refused'] == 1


def test_a_passage_that_is_not_on_the_page_or_no_longer_on_word_edges_is_refused():
    ocr, p = choice(CHANT, 1, 1)
    assert G.locate(ocr, dict(p, text='he mele hou')) is None and G.locate(ocr, dict(p, text='')) is None
    assert G.locate(['xO', *ocr[8:]], p) is None
    assert G.locate(['O', 'kamakani', 'ke', 'aloha', 'o', 'ka', 'aina'], p) == (
        0,
        7,
    )  # the executor split the words differently: still found


def test_a_mixed_page_keeps_every_english_word():
    lines = [ENGLISH[0], CHANT[0], ENGLISH[1], CHANT[1]]
    ocr, p = choice(lines, 1, 1)
    q = choice(lines, 3, 3)[1]
    ai = [w.replace('aina', 'ʻāina').replace('hale', 'hāle').replace('house', 'houses') for w in ocr]
    ch, n = G.align_passages(ocr, ai, [p, q])
    assert sorted(ch.values()) == ['hāle', 'ʻāina'] and n['in_passages'] == 15 and n['outside_kept'] == 1


# ------------------------------------------------------------------ one entry point, and the paid step's record
def test_word_changes_is_the_one_way_in_and_a_broken_passages_value_changes_nothing():
    lines = ['the aina', CHANT[1], 'the aina']
    ocr, p = choice(lines, 1, 1)
    text = ' '.join(lines).replace('aina', 'ʻāina')
    whole, n, _ = G.word_changes(ocr, {'text': text})
    assert len(whole) == 3 and 'in_passages' not in n
    assert len(G.word_changes(ocr, {'text': text, 'passages': [p]})[0]) == 1
    for bad in (None, [], 'x', [None], [{}], {'text': 'a'}):
        assert G.word_changes(ocr, {'text': text, 'passages': bad})[0] == {}


def test_read_pages_keeps_the_passages_with_the_reading_and_takes_todays_on_a_reuse(tmp_path, monkeypatch):
    """The paid step against a fake OpenRouter: the request for a passage is the same as for a whole page, and the work order's reading
    carries the passages of this audit, also when the reading itself is reused and never paid for again."""
    A = T.audit_with_pages(tmp_path)
    L = A / 'page_reads.json'
    R = tmp_path / 'r'
    p, q = [{'text': 'he mele', 'before': '', 'after': ''}], [{'text': 'he mele hou', 'before': '', 'after': ''}]

    def listing(passages):
        d = json.loads(L.read_text())
        d['pages'][0].pop('passages', None)
        if passages:
            d['pages'][0]['passages'] = passages
        L.write_text(json.dumps(d))

    T.w(R / 'workorder.json', {})
    listing(p)
    calls = T.read(A, R, monkeypatch, ledger=tmp_path / 'l.jsonl')
    assert len(calls) == 2
    got = lambda: {
        x['page']: x.get('passages') for x in json.loads((R / 'workorder.json').read_text())['page_readings']
    }
    assert got() == {1: p, 2: None}
    bodies = sorted((json.loads(c) for c in calls), key=T.page_of)
    assert all(
        {k: v for k, v in b.items() if k != 'messages'} == {k: v for k, v in bodies[0].items() if k != 'messages'}
        for b in bodies
    )
    assert 'he mele' not in json.dumps(bodies)  # the passage is never sent: the model reads the page as it is
    listing(q)
    assert T.read(A, R, monkeypatch, ledger=tmp_path / 'l.jsonl') == [] and got() == {1: q, 2: None}
    listing(None)
    assert T.read(A, R, monkeypatch, ledger=tmp_path / 'l.jsonl') == [] and got() == {1: None, 2: None}


# ------------------------------------------------------------------ a word written by several text operators (an Acrobat OCR layer)
def test_words_are_put_together_across_operators():
    texts = ['Lanter', 'n', ' oi', 'l', " pu'", 'u ', '“O', 'l', 'elo.” ', 'ke', 'ao']
    words = ['Lantern', 'oil', "pu'u", '“Olelo.”', 'ke', 'ao']  # the audit splits ke and ao at the gap between them
    got = G.op_words(texts, iter(words))
    assert [w for w, _ in got] == ['Lantern', 'oil', "pu'u", 'Olelo', 'ke', 'ao']
    assert got[2][1] == [(4, 1, 4), (5, 0, 1)] and got[3][1] == [(6, 1, 2), (7, 0, 1), (8, 0, 3)]
    assert all(''.join(texts[k][a:b] for k, a, b in p) == w for w, p in got)
    assert G.op_words(['a la nui'], ['a', 'lanui']) == [
        ('a', [(0, 0, 1)]),
        ('lanui', [(0, 2, 4), (0, 5, 8)]),
    ]  # a space the audit doesn't see stays outside the pieces


def test_different_characters_or_order_give_none():
    assert (
        G.op_words(['ka', 'la'], ['ka', 'ala']) is None
        and G.op_words(['ka', 'la'], ['la', 'ka']) is None
        and G.op_words([], []) == []
    )


@pytest.mark.parametrize(
    'parts, reading, out',
    [
        (["pu'", 'u'], 'puʻu', ['puʻ', 'u']),
        (['pu', "'u"], 'puʻu', ['pu', 'ʻu']),
        (['oh', 'a'], 'ʻohā', ['ʻoh', 'ā']),
        (['n', 'a'], 'nā', ['n', 'ā']),
        (['Lanter', 'n'], 'Lanterns', None),
        (['aina'], 'ʻāina', ['ʻāina']),
        (['mo', 'o'], 'moʻo', ['mo', 'ʻo']),
    ],
)
def test_a_reading_is_shared_out_letter_by_letter(parts, reading, out):
    assert G.split_reading(parts, reading) == out
