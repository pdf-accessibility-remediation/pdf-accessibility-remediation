"""test_workorder_check.py: the checks every work order goes through, one test per reason an item is dropped.

    python -m pytest tests/test_workorder_check.py -q

The expected results follow docs/work-order.md and docs/ocr-words.md, not the code's current output.
"""

import copy, json
import pytest
from lib import morepasses
from lib import workorder_check as wc


def digest():
    """A minimal digest: 10 pages, one text element, two figures (obj 2 a single run), two styles, two OCR word forms,
    one table and one list the one-item rule flattens."""
    return {
        'source': {'pages': 10},
        'elements': [{'obj': 1}],
        'figures': [{'obj': 2, 'single_run': True}, {'obj': 3}],
        'headings': [],
        'styles': [{'style': 'Body'}, {'style': 'Heading 1'}],
        'ocr_words': [
            {'id': 1, 'text': 'Maiiana', 'count': 3},
            {'id': 2, 'text': 'Kaimuki', 'count': 1},
            {'id': 3, 'text': 'xxxxxefghijkl', 'count': 1},
            {'id': 4, 'text': 'xxxxefghijkl', 'count': 1},
        ],
        'tables': [{'obj': 20}, {'obj': 21}],
        'lists': [{'obj': 30, 'flattened_by_rule': True}, {'obj': 31}],
    }


def check(wo, not_sent=(), words_sent=(1, 3, 4)):
    return wc.check(wo, digest(), set(not_sent), set(words_sent))


def whys(dropped, where=None):
    return [d['why'] for d in dropped if where is None or d['where'] == where]


# distance: OCR junk is cheap, diacritics are free, a different letter costs 1
def test_distance_junk_is_a_quarter():
    assert wc.distance('ii', 'ñ') == 0.5  # ñ read as "ii": change one i, drop the other
    assert wc.distance('l;l', 'ṇ') == 0.75


def test_distance_ignores_diacritics():
    assert wc.distance('n', 'ṇ') == 0 and wc.distance('Hawaii', 'Hawaiʻi'.replace('ʻ', '')) == 0


def test_distance_real_letter_costs_one():
    assert wc.distance('cat', 'bat') == 1 and wc.distance('cat', 'cats') == 1


# ocr_words readings
def readings(wo):
    return {it['id']: it['reads'] for it in wo.get('ocr_words', [])}


def test_ocr_word_kept_as_executor_list():
    wo = {'ocr_words': {'1': 'Mañana'}}
    assert check(wo) == []
    assert wo['ocr_words'] == [{'id': 1, 'text': 'Maiiana', 'reads': 'Mañana', 'count': 3}]


@pytest.mark.parametrize(
    'item, why',
    [
        ({'id': 99, 'reads': 'x'}, 'unknown id'),
        ({'id': 'abc', 'reads': 'x'}, 'unknown id'),
        ({'id': 2, 'reads': 'Kaimukī'}, 'its word sheet was not sent'),
        ({'id': 1, 'reads': '  '}, 'empty'),
        ({'id': 1, 'reads': 'Ma ñana'}, 'not one word'),
        ({'id': 1, 'reads': 'M' * 81}, 'not one word'),
        ({'id': 1, 'reads': 'Maiiana'}, 'same as the OCR text'),
        ({'id': 1, 'reads': 'Tomorrow'}, 'too different from the OCR text to be a misreading of it'),
    ],
)
def test_ocr_word_dropped(item, why):
    wo = {'ocr_words': [item]}
    assert whys(check(wo)) == [why] and 'ocr_words' not in wo


def test_ocr_word_one_third_limit():
    """A 12-letter reading may differ in up to 0.34 x 12 = 4.08 letters: 4 real changes pass, 5 do not."""
    wo = {'ocr_words': {'4': 'abcdefghijkl', '3': 'abcdefghijkl'}}
    dropped = check(wo)
    assert readings(wo) == {4: 'abcdefghijkl'}
    assert [(d['item']['id'], d['why']) for d in dropped] == [
        ('3', 'too different from the OCR text to be a misreading of it')
    ]


def test_ocr_word_short_reading_may_differ_by_two():
    wo = {'ocr_words': {'1': 'Mañanu'}}  # 0.5 for the junk + 1 for the last letter: under the floor of 2
    assert check(wo) == [] and readings(wo) == {1: 'Mañanu'}


# #224: an AI reading never adds punctuation
ADDED = 'adds a punctuation mark the OCR text does not have'
MARKS = [
    ('viida', 'vada.', True),
    ('coop', 'co-op', True),
    ('dont', "don't", True),
    ('dont', 'don’t', True),
    ('Hawaiis', 'Hawaii’s', True),
    ('letat', "l'état", True),
    ('letat', 'l’état', True),
    ('Hawaii', "Hawai'i", True),
    ('viida', '‘vāda', True),
    ('viida', '(vāda)', True),
    ('don;t', "don't", False),
    ('don`t', 'don’t', False),
    ('co–op', 'co-op', False),
    ('put;l¢arlka', 'puṇḍarīka', False),
    ('a;bcd', 'a.bcd', False),
    ('Hawaii', 'Hawaiʻi', False),
    ('Hawaii', 'Hawai‘i', False),
    ('aina', '‘Āina', False),
    ('Hawai‘i', 'Hawaiʻi', False),
    ('Mamiin', 'Maʼmūn', False),
    ('Abdiil', 'ʿAbdūl', False),
    ('viida', 'vāda', False),
    ('kappanii).11', 'kappanā)', False),
    ("Koke'e", 'Kōkeʻe.', True),
    ("Koke'e", 'Kōkeʻe,', True),
    ('Koke`e', 'Kōke‘e.', True),
    ("Hawai'is", 'Hawaiʻi’s', True),  # the apostrophe became the ʻokina
    ("Koke'e", 'Kōkeʻe', False),
    ("Lana'i,", 'Lānaʻi,', False),
    ('Lanai,', 'Lānaʻi,', False),
    ("Hawaii's", 'Hawaiʻi’s', False),
    ('Koke;e', 'Kōkeʻe', False),
]


@pytest.mark.parametrize('ocr, reads, refused', MARKS)
def test_a_reading_that_adds_punctuation(ocr, reads, refused):
    """As the AI's reply (decide.py) and, from "Finish review", as a person's choice on the card (review/core.py): the same check."""
    from lib import ocrwords

    assert ocrwords.added_marks(ocr, reads) is refused
    d = dict(digest(), ocr_words=[{'id': 1, 'text': ocr, 'count': 1}])
    wo = {'ocr_words': {'1': reads}}
    refused = refused and ocrwords.one_okina(reads) == reads  # "Hawai'i" is taken as "Hawaiʻi"
    quoted = (
        [ocrwords.QUOTE_LEFT_OUT] if ocrwords.opens_with_a_quote(reads) else []
    )  # "‘Āina" is taken as "Āina": the OCR text has no mark there
    assert whys(wc.check(wo, d, set(), {1})) == ([ADDED] if refused else quoted) and ('ocr_words' in wo) is not refused


def test_finish_review_refuses_added_punctuation_and_the_card_says_what_to_do(tmp_path):
    from review import core

    (tmp_path / '_audit').mkdir()
    (tmp_path / '_audit' / 'digest.json').write_text(json.dumps(digest()), encoding='utf-8')
    wo = {
        'ocr_words': [
            {'id': 1, 'text': 'Maiiana', 'reads': 'Mañana.', 'count': 3},
            {'id': 2, 'text': 'Kaimuki', 'reads': 'Kaimukī', 'count': 1},
        ]
    }
    assert whys(core.check(str(tmp_path), wo)) == [ADDED] and readings(wo) == {2: 'Kaimukī'}
    assert core.FIX[ADDED] == (
        'This adds a punctuation mark that the OCR text does not have. Remove the mark. If the page image shows it, '
        'use "Correct the text" on that page under "OCR Text".'
    )


# the other drops
def test_unknown_key_dropped_pipeline_keys_kept():
    wo = {'schema': 'workorder/0.1', 'bogus': 1, 'decided_by': 'model', 'reviewed_by': 'person'}
    assert whys(check(wo)) == ['unknown key']
    assert set(wo) == {'schema', 'decided_by', 'reviewed_by'}


def test_unknown_obj_dropped():
    wo = {
        'actual_text': [{'obj': 1, 'text': 'x'}, {'obj': 99, 'text': 'y'}],
        'retype': [{'obj': 1, 'type': 'H2'}, {'obj': 1, 'type': 'Table'}],
    }
    dropped = check(wo)
    assert whys(dropped, 'actual_text') == ['unknown obj'] and wo['actual_text'] == [{'obj': 1, 'text': 'x'}]
    assert whys(dropped, 'retype') == ['type not allowed'] and wo['retype'] == [{'obj': 1, 'type': 'H2'}]


def test_alt():
    wo = {
        'alt': [
            {'obj': 2, 'alt': 'A wave'},
            {'obj': 3, 'alt': 'Unseen'},
            {'obj': 1, 'alt': 'Text'},
            {'obj': 2, 'alt': ' '},
        ]
    }
    dropped = check(wo, not_sent=[3])
    assert wo['alt'] == [{'obj': 2, 'alt': 'A wave'}]
    assert whys(dropped) == [
        'not a figure or empty alt',
        'not a figure or empty alt',
        'its image was not sent (over --max-images), so the alt was written unseen',
    ]


def test_rolemap():
    wo = {'rolemap': {'Body': 'P', 'Heading 1': 'Figure', 'Nope': 'P'}}
    assert sorted(whys(check(wo))) == ['target not allowed', 'unknown style']
    assert wo['rolemap'] == {'Body': 'P'}


def test_artifact_rules():
    wo = {
        'artifacts': {
            'elements': [{'obj': 2}, {'obj': 3}, {'obj': 99}],
            'text_rules': [
                {'regex': '^Preface$', 'pages': [1, 10], 'band': 'top'},
                {'regex': '(', 'pages': [1, 2]},
                {'regex': 'x', 'pages': [1, 11]},
                {'regex': 'x', 'pages': [1, 2], 'band': 'middle'},
            ],
        }
    }
    dropped = check(wo)
    assert wo['artifacts']['elements'] == [{'obj': 2}]
    assert whys(dropped, 'artifacts.elements') == ['not a single-run figure listed in the digest', 'unknown obj']
    assert len(wo['artifacts']['text_rules']) == 1
    assert whys(dropped, 'artifacts.text_rules') == ['bad regex', 'bad page range', 'band must be top, bottom or any']


def test_tables():
    wo = {
        'flatten': [{'obj': 21}],
        'tables': [
            {'obj': 20, 'header_rows': 1},
            {'obj': 20, 'header_rows': 1},
            {'obj': 21, 'header_rows': 1},
            {'obj': 20, 'header_rows': 4},
            {'obj': 20, 'header_rows': True},
            {'obj': 20, 'header_rows': 0},
            {'obj': 99, 'header_rows': 1},
        ],
    }
    dropped = check(wo)
    assert wo['tables'] == [{'obj': 20, 'header_rows': 1}]
    assert whys(dropped, 'tables') == [
        'also flattened',
        'header_rows and header_cols must be whole numbers 0-3',
        'header_rows and header_cols must be whole numbers 0-3',
        'no header rows or columns',
        'not a table listed in the digest',
        'the same table twice',
    ]


def test_keep_lists():
    wo = {'keep_lists': [{'obj': 30}, {'obj': 31}]}
    assert whys(check(wo)) == ['not a list the one-item rule would flatten'] and wo['keep_lists'] == [{'obj': 30}]


def test_keep_lists_names_a_list_inside_a_flattened_one():
    """#227 (295r): at any depth, unless it is flattened itself or the list around it stays."""
    dg = {
        **digest(),
        'lists': [
            {'obj': 31},
            {'obj': 32, 'inside': 31},
            {'obj': 33, 'inside': 32},
            {'obj': 40},
            {'obj': 41, 'inside': 40},
        ],
    }
    wo = {'flatten': [{'obj': 31}, {'obj': 32}], 'keep_lists': [{'obj': o} for o in (31, 32, 33, 41)]}
    assert (
        whys(wc.check(wo, dg, set(), set())) == [wc.LIST_FLATTENED] * 2 + ['not a list the one-item rule would flatten']
        and wo['keep_lists'] == [{'obj': 33}]
        and len(wo['flatten']) == 2
    )


@pytest.mark.parametrize('first', ['flatten', 'keep_lists'])
@pytest.mark.parametrize('cut', [(), (32,), (33,), (31, 32, 33)], ids=str)
def test_keep_lists_and_flatten_from_two_requests(first, cut):
    """The digest had no room for some of the lists, so one request decides the outer list and another the one inside."""
    rows = [{'obj': 31}, {'obj': 32, 'inside': 31}, {'obj': 33, 'inside': 32}]
    dg = {
        **digest(),
        'lists': [row for row in rows if row['obj'] not in cut],
        'lists_not_shown': [row for row in rows if row['obj'] in cut],
        'not_shown_objects': {'lists': list(cut)},
    }
    parts = {'flatten': [{'obj': 31}], 'keep_lists': [{'obj': 33}]}
    second = 'keep_lists' if first == 'flatten' else 'flatten'
    wo = {first: parts[first]}
    morepasses.merge(wo, [{'outcome': 'done', 'kept': {second: parts[second]}}])
    assert wc.check(wo, dg, set(), set()) == [] and wo == parts


@pytest.mark.parametrize(
    'dg',
    [
        {'lists': [{'obj': 30, 'flattened_by_rule': True}]},
        {'lists': [], 'not_shown_objects': {'settled_lists': [30]}},
        {'lists': [{'obj': 30, 'inside': 31}, {'obj': 31}]},
        {
            'lists': [],
            'lists_not_shown': [{'obj': 30, 'inside': 31}, {'obj': 31}],
            'not_shown_objects': {'lists': [30, 31]},
        },
    ],
    ids=['settled', 'settled and not shown', 'inside', 'inside and not shown'],
)
def test_a_list_cannot_be_kept_and_flattened(dg):
    """The list is flattened: `flatten` names it, and keeping it would say the opposite."""
    around = [{'obj': 31}] if any('inside' in row for row in dg['lists'] + dg.get('lists_not_shown', [])) else []
    wo = {'flatten': [*around, {'obj': 30}], 'keep_lists': [{'obj': 30}]}
    dropped = wc.check(wo, {**digest(), **dg}, set(), set())
    assert [(x['where'], x['item']) for x in dropped] == [('keep_lists', {'obj': 30})] and wo == {
        'flatten': [*around, {'obj': 30}],
        'keep_lists': [],
    }


def test_keep_lists_with_lists_that_name_each_other():
    dg = {**digest(), 'lists': [{'obj': 31, 'inside': 32}, {'obj': 32, 'inside': 31}, {'obj': 33}]}
    assert (
        len(wc.check({'flatten': [{'obj': 33}], 'keep_lists': [{'obj': 31}, {'obj': [31]}, 7]}, dg, set(), set())) == 3
    )


def test_language_tidied_or_dropped():
    wo = {'document': {'lang': 'en_US'}}
    assert check(wo) == [] and wo['document']['lang'] == 'en-US'
    wo = {'document': {'lang': 'english', 'title': 'T'}}
    assert whys(check(wo)) == ['not a BCP 47 language tag'] and wo['document'] == {'title': 'T'}


def test_deferral_pages():
    wo = {'deferrals': [{'what': 'a', 'pages': [2, 0, 11]}, {'what': 'b', 'pages': 'x'}]}
    assert whys(check(wo)) == ['not PDF page numbers in range'] * 2
    assert wo['deferrals'] == [{'what': 'a', 'pages': [2]}, {'what': 'b'}]


# move_section: one move (prompt v8) or a list of up to 3 (v9), each checked; the shape is kept
def test_a_single_move_stays_a_single_move():
    wo = {'move_section': {'pages': [2, 3], 'before_page': 5}}
    assert check(wo) == [] and wo['move_section'] == {'pages': [2, 3], 'before_page': 5}
    wo = {'move_section': {'pages': [2, 30], 'before_page': 5}}
    assert whys(check(wo), 'move_section') == ['bad pages'] and 'move_section' not in wo


def test_moves_past_the_third_are_dropped():
    wo = {'move_section': [{'pages': [p, p], 'before_page': p + 1} for p in (1, 3, 5, 7)]}
    assert whys(check(wo), 'move_section') == ['more than 3 section moves'] and len(wo['move_section']) == 3


def test_moves_that_overlap_or_land_inside_another_are_dropped():
    wo = {
        'move_section': [
            {'pages': [2, 4], 'before_page': 8},
            {'pages': [4, 5], 'before_page': 9},
            {'pages': [6, 6], 'before_page': 3},
            {'pages': [9, 9], 'before_page': 1},
        ]
    }
    assert whys(check(wo), 'move_section') == [
        'its pages overlap another section move',
        'it lands inside the pages of another section move',
    ]
    assert [m['pages'] for m in wo['move_section']] == [[2, 4], [9, 9]]


def test_a_bad_move_in_a_list_is_dropped_alone():
    wo = {'move_section': [{'pages': [2], 'before_page': 5}, {'pages': [6, 6], 'before_page': 8}]}
    assert whys(check(wo), 'move_section') == ['bad pages'] and wo['move_section'] == [
        {'pages': [6, 6], 'before_page': 8}
    ]


# a move is kept only where the audit finds a section read out of place (prompt v9 replies held moves that fixed nothing)
def order_digest(lines):
    d = digest()
    d['reading_order'] = lines
    return d


LINES = [
    'Part pp1-10 depth1: Book',
    'Sect pp1-2 depth2: Front',
    'Sect pp5-8 depth2: Body',
    'Sect pp3-4 depth2: Preface',
]  # PDF 3-4 read after 5-8


def test_a_move_over_a_section_read_out_of_place_is_kept():
    wo = {'move_section': [{'pages': [3, 4], 'before_page': 5}]}
    assert wc.check(wo, order_digest(LINES), set(), set()) == [] and len(wo['move_section']) == 1


def test_a_move_the_audit_gives_no_reason_for_is_dropped():
    wo = {'move_section': [{'pages': [3, 4], 'before_page': 5}, {'pages': [5, 8], 'before_page': 9}]}
    assert whys(wc.check(wo, order_digest(LINES), set(), set()), 'move_section') == [
        'the audit finds no section read out of place in these pages or where it lands'
    ]
    assert wo['move_section'] == [{'pages': [3, 4], 'before_page': 5}]
    wo = {'move_section': {'pages': [3, 4], 'before_page': 5}}  # nothing out of place at all: dropped
    assert whys(wc.check(wo, order_digest(LINES[:3]), set(), set()), 'move_section') and 'move_section' not in wo


def test_a_move_landing_before_the_flagged_one_of_a_swapped_pair_is_kept():
    wo = {'move_section': [{'pages': [5, 8], 'before_page': 3}]}  # moves Body before the flagged Preface
    assert wc.check(wo, order_digest(LINES), set(), set()) == []


def test_the_full_order_is_used_when_given_and_no_order_keeps_the_move():
    full = [
        {'id': 'a', 'parent': None, 'style': 'Sect', 'first': 1, 'last': 2, 'depth': 1, 'text': '', 'skip': False},
        {'id': 'b', 'parent': None, 'style': 'Sect', 'first': 5, 'last': 8, 'depth': 1, 'text': '', 'skip': False},
        {'id': 'c', 'parent': None, 'style': 'Sect', 'first': 3, 'last': 4, 'depth': 1, 'text': '', 'skip': False},
    ]
    wo = {'move_section': {'pages': [3, 4], 'before_page': 5}}
    assert (
        wc.check(wo, order_digest(LINES[:3]), set(), set(), order=full) == []
    )  # the full order flags PDF 3, the lines don't
    wo = {'move_section': {'pages': [9, 9], 'before_page': 10}}
    assert check(wo) == [] and wo['move_section']['pages'] == [9, 9]  # an older digest with no order: not judged


def test_table_row_readings_are_checked():
    digest_ = dict(digest(), tables=[{'obj': 20, 'rows': 6}, {'obj': 21}])
    wo = {
        'tables': [
            {'obj': 20, 'title_rows': 1, 'header_rows': 1, 'group_rows': [2, 4], 'repeat_rows': [5], 'note_rows': 1},
            {'obj': 21, 'title_rows': 4, 'header_rows': 1},
            {'obj': 21, 'note_rows': -1, 'header_rows': 1},
            {'obj': 21, 'group_rows': 'all', 'header_rows': 1},
            {'obj': 20, 'group_rows': [6], 'header_rows': 1},
            {'obj': 21, 'repeat_rows': [True], 'header_rows': 1},
            {'obj': 21, 'title_rows': 1},
        ]
    }
    dropped = wc.check(wo, digest_, set(), set())
    assert [it['obj'] for it in wo['tables']] == [20]
    assert whys(dropped, 'tables') == ['title_rows and note_rows must be whole numbers 0-3'] * 2 + [
        'group_rows and repeat_rows must list row numbers in the table'
    ] * 3 + ['no header rows or columns']


# #82: a reading tried on the table's real cells (fulltext.json's table_layout), as apply.py's op_tables will see them
def layout(rows, caption=False, other=(), link=(), nopage=()):
    """rows: one string per table row, one character per cell: x a cell with text, . an empty cell, W a wide one (ColSpan 2), T a tall one (RowSpan 2)."""
    cell = {'x': [1, 1, False], '.': [1, 1, True], 'W': [2, 1, False], 'T': [1, 2, False]}
    return {
        'rows': [[cell[c] for c in r] for r in rows],
        'caption': caption,
        'other_rows': list(other),
        'link_rows': list(link),
        'nopage_rows': list(nopage),
    }


def table_check(reading, lay, with_layout=True):
    wo = {'tables': [dict({'obj': 20}, **reading)]}
    dropped = wc.check(
        wo, dict(digest(), tables=[{'obj': 20, 'rows': 6}]), set(), set(), tables={20: lay} if with_layout else None
    )
    return wo, dropped


def test_a_table_reading_that_does_not_fit_the_cells_is_dropped_with_its_code_and_row():
    four = layout(['xx', 'xx', 'xx', 'xx'])
    for reading, lay, code, row in (
        ({'header_rows': 3, 'title_rows': 1, 'note_rows': 1}, four, 'no_data_rows', None),
        ({'header_rows': 1, 'title_rows': 1}, four, 'not_one_thing', 0),
        ({'header_rows': 1, 'group_rows': [5]}, four, 'row_not_in_table', 5),
        ({'header_rows': 1, 'group_rows': [0]}, layout(['x', 'xx', 'xx', 'xx']), 'outside_data_rows', 0),
        ({'header_rows': 1, 'note_rows': 1}, layout(['xx', 'xx', 'xT', 'x']), 'span_into_removed_row', 2),
        ({'header_cols': 1, 'header_rows': 1}, layout(['xx', 'xx', 'x', 'xx']), 'too_few_columns', 2),
        ({'header_cols': 1, 'header_rows': 1}, layout(['xx', 'xx', 'W', 'xx']), 'span_across_header_cols', 2),
        ({'header_rows': 1, 'title_rows': 1}, layout(['x', 'xx', 'xx'], other=[0]), 'not_only_cells', 0),
        ({'header_rows': 1, 'title_rows': 1}, layout(['x', 'xx', 'xx'], link=[0]), 'link_in_removed_row', 0),
        ({'header_rows': 1, 'title_rows': 1}, layout(['x', 'xx', 'xx'], caption=True), 'has_caption', 0),
        ({'header_rows': 1, 'note_rows': 1}, layout(['xx', 'xx', 'x'], nopage=[2]), 'no_page_in_removed_row', 2),
    ):
        wo, dropped = table_check(reading, lay)
        assert not wo['tables'] and [(d['where'], d['code'], d['row']) for d in dropped] == [('tables', code, row)], (
            reading
        )
        assert dropped[0]['why'] and dropped[0]['item']['obj'] == 20


def test_a_table_reading_that_fits_is_kept_and_one_without_a_layout_is_judged_as_before():
    lay = layout(['x', 'xx', 'xx', 'x'])
    wo, dropped = table_check({'title_rows': 1, 'header_rows': 1, 'note_rows': 1}, lay)
    assert len(wo['tables']) == 1 and not dropped
    for reading in (
        {'header_rows': 1},
        {'header_rows': 3, 'title_rows': 1, 'note_rows': 1},
    ):  # the second fits no table of 4 rows
        wo, dropped = table_check(reading, lay, with_layout=False)
        assert len(wo['tables']) == 1 and not dropped  # no layout: left to apply.py
    wo = {'tables': [{'obj': 21, 'header_rows': 1}]}
    assert (
        wc.check(wo, digest(), set(), set(), tables={20: lay}) == [] and len(wo['tables']) == 1
    )  # a table the layout doesn't list
    for bad in ({'rows': 'x'}, {'rows': [[[1, 1, False, 9]]]}, {}):  # a layout this version can't read
        assert len(table_check({'header_rows': 1}, bad)[0]['tables']) == 1


def test_a_reading_dropped_by_an_older_rule_is_not_tried_on_the_layout():
    wo, dropped = table_check({'header_rows': 0, 'header_cols': 0}, layout(['xx', 'xx']))
    assert whys(dropped) == ['no header rows or columns'] and 'code' not in dropped[0]


# #59: values that make a worse PDF than doing nothing
def test_an_empty_title_is_refused_and_a_real_one_kept():
    for t in ('', '   ', None):
        wo = {'document': {'title': t, 'lang': 'en'}}
        assert whys(check(wo), 'document.title') == ['empty title'] and wo['document'] == {'lang': 'en'}
    wo = {'document': {'title': 'A Title'}}
    assert check(wo) == [] and wo['document']['title'] == 'A Title'


def test_empty_spoken_text_is_refused():
    wo = {'actual_text': [{'obj': 1, 'text': ' '}, {'obj': 1}, {'obj': 1, 'text': 'one'}]}
    assert whys(check(wo), 'actual_text') == ['empty spoken text'] * 2 and wo['actual_text'] == [
        {'obj': 1, 'text': 'one'}
    ]


@pytest.mark.parametrize(
    'wo, where',
    [
        ({'artifacts': {'text_rules': [{'regex': 'x', 'pages': [5, 3]}]}}, 'artifacts.text_rules'),
        ({'artifacts': {'untagged': [{'regex': 'x', 'pages': [5, 3]}]}}, 'artifacts.untagged'),
        ({'adopt_orphans': [{'pages': [9, 2]}]}, 'adopt_orphans'),
        ({'toc': {'item_styles': ['Body'], 'pages': [4, 1]}}, 'toc'),
        ({'sections': {'notes_pages': [8, 7]}}, 'sections'),
        ({'move_section': {'pages': [6, 4], 'before_page': 2}}, 'move_section'),
    ],
)
def test_a_page_range_running_backwards_is_refused(wo, where):
    assert 'the first page is after the last' in whys(check(wo), where)
    assert 'toc' not in wo  # #227: never kept without its pages, which would reach the whole book


# #227: a contents entry with no page limit
def toc_check(toc):
    """The check on one `toc`, in a book that also uses the standard tags P and LI and two contents styles."""
    d = digest()
    d['styles'] += [{'style': s} for s in ('P', 'LI', 'TOC 1', 'TOC 2')]
    wo = {'toc': toc}
    return wo, [x['why'] for x in wc.check(wo, d, set(), set())]


@pytest.mark.parametrize('pages', [[8], [], None, [1, 2, 3], [0, 3], [3, 11], [True, 3], ['1', '3'], 8, {'first': 1}])
@pytest.mark.parametrize('style', ['P', 'TOC 1'])
def test_a_contents_with_a_bad_page_range_is_dropped_whole(pages, style):
    wo, why = toc_check({'item_styles': [style], 'pages': pages})
    assert 'toc' not in wo and why == ['bad page range']  # one page is never read as a range of one


@pytest.mark.parametrize(
    'toc',
    [
        ['P'],
        'P',
        None,
        3,
        {'item_styles': 3},
        {'item_styles': 'TOC 1'},
        {'item_styles': {'TOC 1': 1}, 'pages': [2, 3]},
        {'item_prefix': 3},
        {'item_prefix': ['TOC ']},
        {'item_styles': ['TOC 1'], 'item_prefix': 3},
    ],
)
def test_a_contents_that_is_no_object_or_names_no_styles_is_dropped(toc):
    wo, why = toc_check(toc)
    assert 'toc' not in wo and why == ['not a contents entry']


@pytest.mark.parametrize('bad', [['TOC 2'], {'style': 'TOC 2'}, 3, None])
def test_a_contents_style_that_is_no_name_is_dropped_and_the_rest_kept(bad):
    wo, why = toc_check({'item_styles': ['TOC 1', bad]})
    assert why == ['unknown styles'] and wo['toc'] == {'item_styles': ['TOC 1']}
    wo, why = toc_check({'item_styles': [bad]})
    assert why == ['unknown styles', 'no such style'] and 'toc' not in wo


@pytest.mark.parametrize(
    'toc',
    [
        {'item_styles': ['P']},
        {'item_styles': ['LI']},
        {'item_styles': ['TOC 1', 'P']},
        {'item_prefix': 'P'},
        {'item_styles': ['TOC 1'], 'item_prefix': 'L'},
    ],
)
def test_a_standard_tag_in_the_contents_requires_its_pages(toc):
    wo, why = toc_check(dict(toc))
    assert 'toc' not in wo and why == ['standard tag style in toc requires a pages range']
    wo, why = toc_check({**toc, 'pages': [2, 3]})
    assert why == [] and wo['toc'] == {**toc, 'pages': [2, 3]}


@pytest.mark.parametrize('toc', [{'item_styles': ['TOC 1', 'TOC 2']}, {'item_prefix': 'TOC '}])
def test_a_contents_by_the_publishers_own_styles_may_leave_out_its_pages(toc):
    wo, why = toc_check(dict(toc))
    assert why == [] and wo['toc'] == toc


def test_an_unknown_contents_style_is_dropped_and_the_rest_kept():
    wo, why = toc_check({'item_styles': ['TOC 1', 'TOC 9'], 'pages': [2, 3]})
    assert why == ['unknown styles'] and wo['toc'] == {'item_styles': ['TOC 1'], 'pages': [2, 3]}
    wo, why = toc_check({'item_styles': ['TOC 9'], 'pages': [2, 3]})
    assert why == ['unknown styles', 'no such style'] and 'toc' not in wo


def test_page_ranges_in_order_are_kept():
    wo = {
        'artifacts': {'text_rules': [{'regex': 'x', 'pages': [3, 3]}]},
        'adopt_orphans': [{'pages': [2, 9]}],
        'sections': {'notes_pages': [7, 8]},
        'toc': {'item_styles': ['Body'], 'pages': [1, 4]},
    }
    assert check(wo) == [] and wo['toc']['pages'] == [1, 4] and wo['sections']['notes_pages'] == [7, 8]


@pytest.mark.parametrize('before', [4, 5, 6])
def test_a_section_moved_before_itself_is_refused(before):
    wo = {'move_section': {'pages': [4, 6], 'before_page': before}}
    assert whys(check(wo), 'move_section') == ['it lands inside its own pages'] and 'move_section' not in wo


def test_alt_for_a_figure_the_same_order_hides_is_refused():
    wo = {'artifacts': {'elements': [{'obj': 2}]}, 'alt': [{'obj': 2, 'alt': 'A map'}, {'obj': 3, 'alt': 'A chart'}]}
    assert whys(check(wo), 'alt') == ['the same order marks this figure as decoration'] and wo['alt'] == [
        {'obj': 3, 'alt': 'A chart'}
    ]
    assert wo['artifacts']['elements'] == [{'obj': 2}]


# #223 proposal 12 + review 13 P4: deferral topics
def test_deferral_topics_checked_on_v14_and_silent_on_older_replies():
    from lib import topics as TP

    assert (
        TP.expects_topic('workorder_v14.md') is True
        and TP.expects_topic('workorder_v15.md') is True
        and TP.expects_topic('workorder_v16.md') is True
        and TP.expects_topic('workorder_v17.md') is True
        and TP.expects_topic('workorder_v19.md') is True
    )
    assert (
        TP.expects_topic('workorder_v13.md') is False
        and TP.expects_topic('workorder_v8.md') is False
        and TP.expects_topic(None) is False
    )
    # v14+: missing or unknown -> kept, set to Other, drop note logged; mis-cased/extra-spaced -> normalized
    wo14 = {
        'deferrals': [
            {'what': 'a', 'why': 'w', 'topic': '  page   furniture '},
            {'what': 'b', 'why': 'w'},
            {'what': 'c', 'why': 'w', 'topic': 'Not a Real Topic'},
            {'what': 'd', 'why': 'w', 'topic': 'Links'},
        ]
    }
    dropped = wc.check(wo14, digest(), set(), set(), check_topics=True)
    assert [d['topic'] for d in wo14['deferrals']] == ['Page Furniture', 'Other', 'Other', 'Links']
    assert [(d['where'], d['item']['what'], d['why']) for d in dropped] == [
        ('deferrals.topic', 'b', 'not one of the topics'),
        ('deferrals.topic', 'c', 'not one of the topics'),
    ]
    # older reply (check_topics=False, P4): no drop note; missing topic untouched, unknown -> Other silently
    wo_old = {
        'deferrals': [
            {'what': 'a', 'why': 'w'},
            {'what': 'b', 'why': 'w', 'topic': 'Bogus'},
            {'what': 'c', 'why': 'w', 'topic': 'links'},
        ]
    }
    assert wc.check(wo_old, digest(), set(), set(), check_topics=False) == []
    assert (
        'topic' not in wo_old['deferrals'][0]
        and wo_old['deferrals'][1]['topic'] == 'Other'
        and wo_old['deferrals'][2]['topic'] == 'Links'
    )


def test_figpasses_and_decide_deferrals_carry_fixed_topics(tmp_path):
    import json, os, subprocess, sys
    from lib import figpasses as F

    assert F.deferral(2, 'failed', [4])['topic'] == 'Figures and Alt Text'
    wo = {'deferrals': [{'what': 'first', 'why': 'w', 'topic': 'Links'}]}
    F.merge(
        wo,
        [{'pass': '2', 'outcome': 'done', 'kept': {'deferrals': [{'what': 'fig issue', 'why': 'w'}]}}],
        {'100 0': '2'},
    )
    assert wo['deferrals'][1]['topic'] == 'Figures and Alt Text'
    # decide.py --response-file: v8 reply gets 0 deferrals.topic drops; v14 reply gets 1; decide's own deferrals get fixed topics
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ad = tmp_path / 'audit'
    ad.mkdir()
    dg = {
        'source': {'file': 'b.pdf', 'sha256': '0' * 64, 'pages': 4},
        'document': {},
        'elements': [],
        'figures': [{'obj': '2 0', 'page': 1, 'crop': 'f1.jpg'}],
        'headings': [],
        'styles': [],
        'page_map': ['1|1|hi'],
    }
    (ad / 'digest.json').write_text(json.dumps(dg), encoding='utf-8')
    reply = {
        'choices': [
            {
                'message': {
                    'content': '```json\n{"schema":"workorder/0.2","deferrals":[{"what":"Check this","why":"unsure"}]}\n```'
                }
            }
        ]
    }
    for tag, pf, expect_drops in (
        ('v8', 'workorder_v8.md', 0),
        ('v14', 'workorder_v14.md', 1),
        ('v15', 'workorder_v15.md', 1),
        ('v16', 'workorder_v16.md', 1),
        ('v17', 'workorder_v17.md', 1),
        ('v19', 'workorder_v19.md', 1),
        ('v20', 'workorder_v20.md', 1),
        ('v21', 'workorder_v21.md', 1),
    ):
        rf = tmp_path / f'{tag}_reply.json'
        rf.write_text(json.dumps(reply), encoding='utf-8')
        (tmp_path / f'{tag}_reply.json.meta.json').write_text(
            json.dumps(
                {
                    'model': 'anthropic/claude-sonnet-5.5',
                    'original_call': {
                        'cost_usd': 0.01,
                        'model': 'anthropic/claude-sonnet-5.5',
                        'prompt_file': pf,
                        'prompt_sha256': 'abcd',
                        'date': '2026-10-20',
                    },
                }
            ),
            encoding='utf-8',
        )
        rd = tmp_path / f'run_{tag}'
        r = subprocess.run(
            [sys.executable, os.path.join(here, 'decide.py'), str(ad), str(rd), '--response-file', str(rf)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert r.returncode == 0, r.stderr + r.stdout
        val = json.loads((rd / 'validation.json').read_text(encoding='utf-8'))
        topic_drops = [d for d in val['dropped'] if d['where'] == 'deferrals.topic']
        assert len(topic_drops) == expect_drops
    # decide.py's own deferrals carry fixed topics
    with open(os.path.join(here, 'decide.py'), encoding='utf-8') as f:
        src = f.read()
    assert "'topic': 'OCR and Text'" in src and "'topic': 'Figures and Alt Text'" in src


FULL = {
    'document': {'title': 'A', 'lang': 'en'},
    'rolemap': {'Body': 'P'},
    'captions': {'style': 'Body'},
    'toc': {'item_styles': ['Body'], 'pages': [1, 2]},
    'notes': {'styles': ['Body']},
    'artifacts': {
        'elements': [{'obj': 2}],
        'text_rules': [{'regex': '^x$', 'band': 'top', 'pages': [1, 3]}],
        'untagged': [{'regex': 'x', 'pages': [1, 2]}],
    },
    'sections': {'notes_pages': [1, 2], 'toc_pages': [1], 'index_from': 3},
    'language': {'runs': [{'page': 1, 'mcid': 0, 'lang': 'fr'}]},
    'actual_text': [{'obj': 1, 'text': 'a b'}],
    'retype': [{'obj': 1, 'type': 'H2'}],
    'alt': [{'obj': 3, 'alt': 'A map.'}],
    'flatten': [{'obj': 31}],
    'keep_lists': [{'obj': 30}],
    'tables': [{'obj': 20, 'header_rows': 1, 'group_rows': [2]}, {'obj': 21, 'header_cols': 1}],
    'merges': [{'style': 'Body', 'direction': 'next', 'with': ['Body']}],
    'headings_kept': [1],
    'move_to_document_start': [1],
    'adopt_orphans': [{'pages': [1, 2]}],
    'lists': [{'first_style': 'Body'}],
    'page_readings': [{'page': 1, 'text': 'a'}],
    'ocr_words': {'1': 'Mañana'},
    'deferrals': [{'what': 'w', 'why': 'y', 'pages': [1], 'page_range': [1, 2], 'topic': 'OCR and Text'}],
    'notes_for_reviewer': 'n',
}
ODD = (['x'], [['x']], {'a': 1}, None, True, 1.5)


def spots(x, at=()):
    """Every place in a work order, the whole fields first."""
    for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
        yield (*at, k)
        yield from spots(v, (*at, k))


def test_the_full_order_passes_every_check():
    assert check(copy.deepcopy(FULL)) == []


@pytest.mark.parametrize('at', list(spots(FULL)), ids=lambda at: '.'.join(map(str, at)))
def test_an_odd_value_anywhere_stops_nothing_and_costs_only_its_own_field(at):
    """#227: the AI's answer is paid for by the time it is checked."""
    good = copy.deepcopy(FULL)
    check(good)
    for odd in ODD:
        wo = copy.deepcopy(FULL)
        x = wo
        for k in at[:-1]:
            x = x[k]
        x[at[-1]] = copy.deepcopy(odd)
        json.dumps(check(wo))
        if at[0] not in (
            'artifacts',
            'flatten',
        ):  # these two decide about other fields too: decoration has no alt text, a flattened table no headers
            assert {k: v for k, v in wo.items() if k != at[0]} == {k: v for k, v in good.items() if k != at[0]}, odd


def test_an_odd_entry_goes_alone_and_an_empty_field_goes_without_a_note():
    wo = {'alt': [{'obj': 3, 'alt': 'A map.'}, {'obj': [3], 'alt': 'x'}, 7], 'retype': None, 'tables': True}
    d = check(wo)
    assert wo == {'alt': [{'obj': 3, 'alt': 'A map.'}]} and sorted((x['where'], x['why']) for x in d) == [
        ('alt', wc.WRONG_KIND)
    ] * 2 + [('tables', wc.WRONG_KIND)]
    wo = {'deferrals': {'what': 'One', 'why': 'outside a list'}}
    assert check(wo) == [] and wo['deferrals'][0]['what'] == 'One'


def test_deferral_page_range_validation():
    """#223 round 22 L6: deferrals.page_range is validated as [first, last] in range; bad ranges drop page_range while keeping the deferral."""
    wo = {
        'deferrals': [
            {'what': 'good range', 'why': 'w', 'topic': 'OCR and Text', 'page_range': [2, 10]},
            {'what': 'backwards', 'why': 'w', 'topic': 'OCR and Text', 'page_range': [10, 2]},
            {'what': 'out of bounds', 'why': 'w', 'topic': 'OCR and Text', 'page_range': [1, 999]},
            {'what': 'wrong shape', 'why': 'w', 'topic': 'OCR and Text', 'page_range': [2, 3, 4]},
            {'what': 'legacy pages only', 'why': 'w', 'pages': [3, 5]},
        ]
    }
    dropped = wc.check(wo, digest(), set(), set(), check_topics=False)
    assert wo['deferrals'][0]['page_range'] == [2, 10]
    assert all('page_range' not in wo['deferrals'][i] for i in (1, 2, 3, 4))
    assert wo['deferrals'][4]['pages'] == [3, 5]
    assert [(d['where'], d['item']['what'], d['why']) for d in dropped] == [
        ('deferrals.page_range', 'backwards', 'the first page is after the last'),
        ('deferrals.page_range', 'out of bounds', 'bad page range'),
        ('deferrals.page_range', 'wrong shape', 'bad page range'),
    ]
