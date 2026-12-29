"""A chapter's label that stands alone above its title is joined to it without a decision of the AI (lib/labeljoin.py): what a label is, what speaks
against a pair, and a person's choice to keep the two apart. Made-up books only.

    python -m pytest tests/test_labeljoin.py -q
"""

import dataclasses
import datetime

import pytest
from test_joinheads import piece

from lib import labeljoin, workorder_check

DAY = '2026-12-29'


@pytest.mark.parametrize(
    'text',
    [
        'CHAPTER 3',
        'Chapter 12.',
        'Part Two',
        'PART II',
        'Part II.',
        'Appendix A',
        'APPENDIX 28',
        'Book IV',
        'Section 12:',
        'Unit five',
        'Volume  1',
        'Chapter iv',
    ],
)
def test_a_label_is_a_division_and_its_number(text):
    assert labeljoin.is_label(text)


@pytest.mark.parametrize(
    'text',
    [
        '',
        '12',
        'IV',
        'chapter 3',  # in the middle of a sentence
        'Chapter 3 The Harbor',
        'Chapter 1234',
        'Part IIII',
        'Part of',
        'Part a',
        'PartOne',
        'Figure 3',
        'MOKUNA 3',  # lib/joinheads.py takes it when the AI names it
        'See Chapter 3',
        'Chapter 3, 4',
    ],
)
def test_more_than_a_label_or_less_is_none(text):
    assert not labeljoin.is_label(text)


@pytest.mark.parametrize(
    'text', ['The Harbor', 'PROLOGUE', 'Part of the Sea', 'Book Reviews', 'Units of Measure', 'Section Leaders']
)
def test_a_title_has_words_of_its_own(text):
    assert labeljoin.is_title(text)


@pytest.mark.parametrize(
    'text',
    ['', '12', 'A', 'Part I', 'Part One of Two', 'Chapter 3: The Harbor', 'Section A. Notes', 'Appendix B – Tables'],
)
def test_a_heading_that_is_or_begins_with_a_label_is_no_title(text):
    assert not labeljoin.is_title(text)


# ------------------------------------------------------------------ what speaks against a pair
def pair(label='CHAPTER 3', title='The Harbor', **more):
    """A label in the line above its title, on a page 792 points high."""
    above = dataclasses.replace(piece('10 0', 0, 'P', text=label), box=(72, 100, 140, 112))
    below = dataclasses.replace(piece('11 0', 1, 'H2', text=title), box=(72, 130, 220, 150))
    boxes = {k: more.pop(k) for k in ('label_box', 'title_box') if k in more}
    above = dataclasses.replace(above, box=boxes.get('label_box', above.box))
    below = dataclasses.replace(below, box=boxes.get('title_box', below.box), kind=more.pop('kind', 'H2'))
    return labeljoin.Pair(5, above, below, ('10 0', '11 0'), ('P', 'Head'), 792, **more)


def why(order=None, tops=None, other=(), twice=(), **more):
    book = labeljoin.Book(order or {}, tops or {}, lambda page: page in other, frozenset(twice))
    return labeljoin.why_not(pair(**more), book)


def test_a_label_right_above_its_title_goes_into_it():
    assert why() is None
    assert why(label_box=(150, 100, 218, 112)) is None  # centered above it
    assert why(label_box=(72, 122, 140, 134)) is None  # the boxes of an OCR run a little into each other


@pytest.mark.parametrize(
    'more, reason',
    [
        ({'type_now': 'H3'}, labeljoin.NO_LABEL),
        ({'label': 'Chapter 3 of 9'}, labeljoin.NO_LABEL),
        ({'title': 'Part I'}, labeljoin.NO_TITLE),
        ({'title': 'Bibliography'}, labeljoin.SECTION),
        ({'title': 'INDEX OF NAMES'}, labeljoin.SECTION),
        ({'title': 'Notes'}, labeljoin.SECTION),
        ({'title': 'Notes to Chapter 3'}, labeljoin.SECTION),
        ({'title': 'About the Author'}, labeljoin.SECTION),
        ({'title': 'Notes on Method'}, None),
        ({'title': 'The Index of Refraction'}, None),
        ({'kind': 'P'}, labeljoin.NO_TITLE),
        ({'other': (5,)}, labeljoin.PART_OF_THE_BOOK),
        ({'twice': [(5, 'chapter3')]}, labeljoin.TWICE),
        ({'contained': True}, labeljoin.CONTAINER),
        ({'circular': True}, labeljoin.CIRCLE),
        ({'link': True}, labeljoin.LINKED),
        ({'spoken': True}, labeljoin.SPOKEN),
        ({'decided': True}, labeljoin.NAMED),
        ({'hidden': True}, labeljoin.HIDDEN),
        ({'head_running': True}, labeljoin.HEAD_RUNNING),
        ({'text_between': True}, labeljoin.TEXT_BETWEEN),
        ({'unread': True}, labeljoin.UNREAD),
        ({'label_box': None}, labeljoin.NO_PLACE),
        ({'label_box': (72, 160, 140, 172)}, labeljoin.NOT_ABOVE),  # printed below
        ({'label_box': (72, 131, 140, 149)}, labeljoin.NOT_ABOVE),  # beside it, on one line
        ({'title_box': (72, 340, 220, 360)}, labeljoin.NOT_ABOVE),  # more than a quarter of the page further down
        ({'label_box': (400, 100, 468, 112)}, labeljoin.COLUMN),
    ],
)
def test_each_doubt_leaves_the_two_apart(more, reason):
    assert why(**more) == reason


@pytest.mark.parametrize(
    'order, reason',
    [
        (
            {'retype': [{'obj': '11 0', 'type': 'H2'}], 'headings_kept': ['11 0'], 'deferrals': [{'objs': ['10 0']}]},
            None,
        ),
        ({'retype': [{'obj': '10 0', 'type': 'P'}]}, labeljoin.NAMED),
        ({'actual_text': [{'obj': '11 0', 'text': 'The Harbor'}]}, labeljoin.SPOKEN),
        ({'actual_text': [{'obj': '10 0', 'text': 'Chapter Three'}]}, labeljoin.NAMED),
        ({'join': [{'obj': '12 0', 'into': '11 0'}]}, labeljoin.NAMED),
        ({'join': [{'obj': '10 0', 'into': '9 0'}]}, labeljoin.NAMED),
        ({'merges': [{'style': 'Head', 'direction': 'next', 'with': ['Sub']}]}, labeljoin.NAMED),
        ({'merges': [{'style': 'Other', 'direction': 'next', 'with': ['Sub']}]}, None),
        ({'heading_groups': [{'level': 'H3', 'lines': [{'obj': '11 0'}]}]}, labeljoin.NAMED),
        ({'move_to_document_start': ['11 0']}, labeljoin.NAMED),
        ({'artifacts': {'elements': [{'obj': '10 0'}]}}, labeljoin.NAMED),
        ({'move_text': [{'page': 5, 'text': 'x'}]}, labeljoin.NAMED),
        ({'move_text': [{'page': 6, 'text': 'x'}]}, None),
        ({'rule_headings': [{'page': 5, 'text': 'The  Harbor'}]}, labeljoin.NAMED),
    ],
)
def test_a_decision_about_one_of_the_two_stands(order, reason):
    assert why(order) == reason


@pytest.mark.parametrize(
    'line, page, running',
    [
        (['CHAPTER', '3'], 7, True),
        (['CHAPTER', '3', '41'], 7, True),
        (['41', 'CHAPTER', '3'], 7, True),
        (['CHAPTER', '3'], 5, False),  # the label itself
        (['41', 'Chapter', '3'], 7, False),  # a running head of another look, which never stands above the title
        (['CHAPTER', '30'], 7, False),
        (['CHAPTER', '3', 'Boats'], 7, False),
    ],
)
def test_a_label_that_is_printed_at_the_top_of_another_page_may_be_a_running_head(line, page, running):
    assert why(tops={5: [], page: [['Some', 'line'], line]}) == (labeljoin.RUNNING if running else None)


@pytest.mark.parametrize(
    'label, lines, page, running',
    [
        ('CHAPTER 3', [['CHAPTER'], ['3']], 7, True),
        ('CHAPTER 3', [['41', 'CHAPTER'], ['3']], 7, True),
        ('CHAPTER 3', [['CHAPTER'], ['3', '41']], 7, True),
        ('PART II', [['41'], ['PART'], ['II']], 7, True),
        ('PART II', [['PART', '41'], ['II']], 7, True),
        ('PART II', [['PART'], ['II', '41']], 7, True),
        ('PART II', [['PART'], ['II', 'xii']], 7, True),
        ('CHAPTER 3', [['CHAPTER'], ['3']], 5, False),  # the label itself
        ('CHAPTER 3', [['CHAPTER'], ['30']], 7, False),
        ('CHAPTER 3', [['CHAPTER'], ['3', 'Boats']], 7, False),
        ('CHAPTER 3', [['CHAPTER', '4'], ['3']], 7, False),  # chapter 4, on a page 3 of its own
        ('CHAPTER 3', [['Chapter'], ['3']], 7, False),
        ('PART II', [['PART'], ['III']], 7, False),
    ],
)
def test_a_label_on_two_lines_at_the_top_of_another_page_may_be_a_running_head(label, lines, page, running):
    assert why(tops={5: [], page: lines}, label=label) == (labeljoin.RUNNING if running else None)


# ------------------------------------------------------------------ the report's list
def entry(number, *lines):
    """lines: (words, the runs that print them). As lib/structrows.py's page_entry() keeps them."""
    kept = [{'text': words, 'runs': [(None, run, False) for run in runs]} for words, runs in lines]
    labels = [
        (line, kept[i + 1] if i + 1 < len(kept) else None)
        for i, line in enumerate(kept)
        if labeljoin.is_label(line['text'])
    ]
    return {'page': number, 'labels': labels, 'lines': [(line['runs'], 0, None) for line in kept]}


def whole(pages, tags):
    """tags: {(page, run): its tag}."""
    found = labeljoin.whole_labels(pages, lambda page, _stream, run: tags.get((page, run)))
    return [(page['page'], line['text']) for page, line, _below in found]


def test_a_label_that_is_all_its_tag_says_is_listed():
    pages = [entry(4, ('Words before', [0]), ('Part II.', [1]), ('The Harbor', [2]))]
    assert whole(pages, {(4, 0): 'a', (4, 1): 'b', (4, 2): 'c'}) == [(4, 'Part II.')]


def test_the_last_line_of_a_paragraph_is_no_label():
    pages = [entry(4, *((f'Line {n}', [n]) for n in range(5)), ('Part II.', [5]), ('Part I', [6]))]
    assert whole(pages, {**{(4, n): 'a' for n in range(6)}, (4, 6): 'h'}) == []


def test_a_paragraph_that_comes_from_the_page_before_or_shares_a_run_is_no_label():
    before = entry(3, ('We come back to it in', [7]))
    page = entry(4, ('Part II.', [0]), ('Part I', [1]))
    assert whole([before, page], {(3, 7): 'a', (4, 0): 'a', (4, 1): 'h'}) == []
    one_run = entry(4, ('See the pages of', [0]), ('Part II.', [0]), ('Part I', [1]))
    assert whole([one_run], {(4, 0): 'a', (4, 1): 'h'}) == []


# ------------------------------------------------------------------ a person's choice
ROW = {'page': 5, 'text': 'CHAPTER 3', 'into': 'The Harbor', 'reads': 'CHAPTER 3 The Harbor', 'auto': True}
LOG = {'joined': [{'page': 2, 'text': 'x', 'into': 'y', 'reads': 'x y'}, {**ROW, 'source': 'tag'}]}


def offered(wo=None, log=LOG, late=None):
    return labeljoin.addable(labeljoin.offers(labeljoin.shown(log), wo, late), {5: '41'})


def test_only_the_automatic_pairs_are_offered():
    (item,) = offered()
    assert (item['kind'], item['page'], item['page_label'], item['before']) == ('label_join', 5, '41', 'join')
    assert item['context']['status'] == 'automatic' and item['options'] == ['join', 'separate']
    assert 'CHAPTER 3' in item['context']['note'] and item['id'] == f'add:label_join:{item["target"]}'


def test_the_two_are_kept_separate_and_joined_again():
    wo, (item,) = {}, offered()
    assert labeljoin.add(wo, item, {'choice': 'separate', 'by': 'Kim', 'on': DAY}) is None
    assert wo == {'keep_apart': [{'page': 5, 'text': 'CHAPTER 3', 'into': 'The Harbor', 'by': 'Kim', 'on': DAY}]}
    assert (
        why(wo) == labeljoin.KEPT
        and why(wo, label='CHAPTER  3') == labeljoin.KEPT
        and why(wo, label='CHAPTER 4') is None
    )
    (now,) = offered(wo)
    assert now['context']['status'] == 'separate' == now['before'] and now['earlier']['by'] == 'Kim'
    assert labeljoin.add(wo, now, {'choice': 'separate'}, 'Lee') is None and wo['keep_apart'][0]['by'] == 'Kim'
    assert labeljoin.add(wo, now, {'choice': 'join', 'by': 'Lee'}) is None and wo == {}
    assert labeljoin.add(wo, now, {'choice': 'hide'}) and labeljoin.add(wo, now, None) and wo == {}


def test_a_pair_kept_separate_stays_listed_when_nothing_else_shows_it():
    wo = {'keep_apart': [{'page': 8, 'text': 'Part II', 'into': 'Boats', 'by': 'Kim', 'on': DAY}]}
    assert [(x['page'], x['context']['status']) for x in offered(wo)] == [(5, 'automatic'), (8, 'separate')]


OLD = {'page': 5, 'text': 'CHAPTER 3', 'into': 'The Old Pier', 'by': 'Kim', 'on': DAY}


def test_a_choice_for_another_title_keeps_nothing_apart():
    wo = {'keep_apart': [OLD]}
    assert why(wo) is None and labeljoin.other_title(wo, 5, 'Chapter 3', 'The Harbor') == 'The Old Pier'
    assert why({'keep_apart': [{**OLD, 'into': 'THE  HARBOR'}]}) == labeljoin.KEPT
    assert why({'keep_apart': [{**OLD, 'into': ''}]}) == labeljoin.KEPT, 'an entry that names no title'


def test_a_choice_for_another_title_is_shown_as_history_only():
    wo = {'keep_apart': [dict(OLD)]}
    (item,) = labeljoin.addable(labeljoin.offers(labeljoin.shown(LOG), wo), ai=wo)
    assert (item['context']['status'], item['before'], item['offer']['into']) == ('automatic', 'join', 'The Harbor')
    assert 'earlier' not in item and 'stands' not in item
    assert item['context']['note'].endswith(
        ' An earlier choice kept this label separate from another title, “The Old Pier”. It no longer applies.'
    )
    said = []
    labeljoin.check_orders(wo, [item], lambda key, entry, reason: said.append(reason))
    assert said == [labeljoin.UNKNOWN] and 'keep_apart' not in wo
    # a new choice is the choice of who makes it now
    wo = {'keep_apart': [dict(OLD)]}
    assert labeljoin.add(wo, item, 'separate', 'Lee') is None
    assert [(x['into'], x['by']) for x in wo['keep_apart']] == [('The Harbor', 'Lee')]


def test_the_labels_of_hidden_lines_come_from_the_finished_run():
    given_back = {
        'page': 9,
        'text': 'APPENDIX 2',
        'done': True,
        'heading_join': {'into': '7 0', 'level': 2, 'reads': 'APPENDIX 2 Tide Tables'},
    }
    apart = {'page': 8, 'text': 'Part II', 'into': 'Boats', 'by': 'Kim', 'on': DAY}
    record = {
        'apply': {'restored_hidden_lines': [given_back, {'page': 9, 'text': 'Other', 'done': True}]},
        'workorder': {'keep_apart': [apart]},
    }
    late = labeljoin.late(record)
    rows = labeljoin.offers(None, {}, late)
    # started from the AI's own answer: the label kept apart in that run would be joined again
    assert [(r['text'], r['into'], r['status']) for r in rows] == [
        ('Part II', 'Boats', 'automatic'),
        ('APPENDIX 2', 'Tide Tables', 'automatic'),
    ]
    assert labeljoin.offers(None, record['workorder'], late)[0]['status'] == 'separate'
    assert labeljoin.offers(None, None, labeljoin.late(None)) == []


@pytest.mark.parametrize(
    'entry_, why_',
    [
        ({}, ''),
        ({'page': 6}, labeljoin.UNKNOWN),
        ({'text': 'CHAPTER 4'}, labeljoin.UNKNOWN),
        ({'into': 'The Pier'}, labeljoin.UNKNOWN),
        ({'by': ' '}, labeljoin.NOBODY),
        ({'text': None}, 'an entry without the words of its label'),
        ({'page': True}, 'an entry without the page of its label'),
    ],
)
def test_a_choice_must_be_one_that_this_review_offered(entry_, why_):
    wo, said = (
        {'keep_apart': [{'page': 5, 'text': 'CHAPTER 3', 'into': 'The Harbor', 'by': 'Kim', 'on': DAY, **entry_}]},
        [],
    )
    labeljoin.check_orders(wo, offered(), lambda key, item, reason: said.append(reason))
    assert said == ([why_] if why_ else []) and ('keep_apart' in wo) == (not why_)


def test_the_name_and_the_day_are_those_of_the_press():
    wo, (item,) = {}, offered()
    labeljoin.add(wo, item, {'choice': 'separate', 'on': '2999-01-01'}, 'Lee', {'_card': item['id']})
    (kept,) = wo['keep_apart']
    assert kept['by'] == 'Lee' and kept['on'] == datetime.date.today().isoformat() and kept['_card'] == item['id']


# ------------------------------------------------------------------ the order's check
DIGEST = {'source': {'pages': 8}, 'elements': [], 'figures': [], 'styles': []}


def checked(value, person=None, **more):
    wo = {'schema': 'workorder/0.2', 'keep_apart': value, **more}
    said = workorder_check.check(wo, DIGEST, set(), set(), person=person)
    return wo, said


GOOD = {'page': 5, 'text': 'CHAPTER 3', 'into': 'The Harbor', 'by': 'Kim', 'on': DAY}


def test_the_ai_can_not_keep_a_label_apart():
    wo, said = checked([GOOD], artifacts={'text_rules': [], 'keep_apart': [GOOD]})
    assert 'keep_apart' not in wo and 'keep_apart' not in wo['artifacts']
    assert [x['where'] for x in said] == ['keep_apart', 'artifacts.keep_apart']


def test_a_persons_choice_stays_when_it_names_a_label_of_the_book():
    wo, said = checked([GOOD, {**GOOD, 'page': 9}, 'x', {'page': 5}], person=lambda wo, drop: None)
    assert wo['keep_apart'] == [GOOD] and len(said) == 3
    assert 'keep_apart' not in checked('x', person=lambda wo, drop: None)[0]
