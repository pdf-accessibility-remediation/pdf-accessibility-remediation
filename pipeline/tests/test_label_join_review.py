"""A chapter label joined to its title automatically, on its way through a review: offered as a card, kept separate by a person, written to the final
decisions, kept in the next session, taken back there, and carried onto a PDF edited by hand.

    python -m pytest tests/test_label_join_review.py -q
"""

import datetime
import json
import os
import re
import urllib.request

import pytest
from ports import serving
from test_carryover import BOOK, book_sides
from test_handedit import run_title, title_case
from test_restore_lines import body
from test_review_sessions import run_folder, up

from lib import carryover, labeljoin
from review import core, server, sessions
from review.decisions import add_entries
from review.edited import carried_words
from review.items import ADD_KINDS, OWN_CARDS
from review.problems import FIX

FIRST = {
    'page': 3,
    'text': 'CHAPTER 1',
    'into': 'The Harbor',
    'reads': 'CHAPTER 1 The Harbor',
    'auto': True,
    'source': 'tag',
}
SECOND = {**FIRST, 'page': 5, 'text': 'CHAPTER 2', 'into': 'The Market', 'reads': 'CHAPTER 2 The Market'}
GIVEN_BACK = {
    'page': 4,
    'text': 'PART II',
    'role': 'P',
    'done': True,
    'by': 'rule',
    'heading_join': {'into': '30 0', 'level': 1, 'reads': 'PART II The Town'},
}
BY_AI = {'page': 2, 'text': 'A title in', 'into': 'two lines', 'reads': 'A title in two lines'}


def trial(*rows):
    return core.trial_result({'joined': list(rows), 'applied': {}}, 1.0, {})


def cards(*rows, order=None, record=None):
    return labeljoin.addable(labeljoin.offers(trial(*rows).get(labeljoin.LOG), order, labeljoin.late(record)))


def pressed(card, choice, **more):
    return {'id': card['id'], 'kind': card['kind'], 'target': card['target'], 'value': {'choice': choice, **more}}


# ------------------------------------------------------------------ what a review offers
def test_a_trial_run_lists_only_the_labels_joined_without_a_decision():
    assert trial(BY_AI, FIRST)[labeljoin.LOG] == {
        'joined': [{k: v for k, v in FIRST.items() if k != 'auto'}],
        'kept_apart': [],
    }
    assert labeljoin.LOG not in trial(BY_AI)
    assert labeljoin.LOG not in trial({**FIRST, 'source': 'restored'})


def test_every_pair_is_one_card_with_its_state():
    one, late, two = cards(SECOND, FIRST, record={'apply': {'restored_hidden_lines': [GIVEN_BACK]}})
    assert [c['page'] for c in (one, late, two)] == [3, 4, 5]
    assert {c['kind'] for c in (one, late, two)} == {labeljoin.KIND} <= ADD_KINDS.keys()
    assert {c['context']['status'] for c in (one, late, two)} == {'automatic'}
    assert late['offer']['into'] == 'The Town' and '“PART II” and “The Town”' in late['context']['note']
    kept = {labeljoin.KEY: [{'page': 3, 'text': 'CHAPTER 1', 'into': 'The Harbor', 'by': 'Kim', 'on': '2026-12-27'}]}
    again = cards(SECOND, FIRST, order=kept)
    assert [c['context']['status'] for c in again] == ['separate', 'automatic']
    assert again[0]['id'] == one['id'] and again[0]['earlier'] == {
        'choice': 'separate',
        'by': 'Kim',
        'on': '2026-12-27',
    }


def test_a_line_a_person_gave_back_is_no_automatic_pair():
    by_person = {k: v for k, v in GIVEN_BACK.items() if k != 'heading_join'}
    assert cards(record={'apply': {'restored_hidden_lines': [by_person, {**GIVEN_BACK, 'done': False}]}}) == []


def test_the_words_of_a_review_know_the_choice():
    assert labeljoin.KEY in OWN_CARDS
    assert carried_words(labeljoin.KEY, []) == 'chapter labels kept separate from their titles'
    assert {labeljoin.NOBODY, labeljoin.UNKNOWN} <= FIX.keys()
    entry = {'page': 3, 'text': 'CHAPTER 1', 'into': 'The Harbor', 'by': 'Kim'}
    assert core.diff({}, {labeljoin.KEY: [entry]}) == [
        {'where': labeljoin.KEY, 'change': 'added', 'person': {'page': 3, 'text': 'CHAPTER 1'}}
    ]


# ------------------------------------------------------------------ what a person chooses
def entries(order, card, value):
    refused = add_entries(order, [pressed(card, **value)], {labeljoin.KIND: [card]}, 'Lee')
    return order.get(labeljoin.KEY), refused


def test_a_choice_that_is_none_is_refused():
    (card,) = cards(FIRST)
    kept, refused = entries({}, card, {'choice': 'maybe'})
    assert kept is None and len(refused) == 1


# ------------------------------------------------------------------ through the server and into the next session
@pytest.fixture
def served(tmp_path):
    folder, record, ai, digest = run_folder(tmp_path)
    sessions.check_basis(folder, record)
    at = sessions.P(folder)
    offered = {**core.addable(ai, digest), labeljoin.KIND: cards(FIRST, SECOND)}
    sessions.save(
        at['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': core.build_items(ai, digest),
            'addable': offered,
            'reading_order': {'dryrun': trial(FIRST, SECOND)},
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'},
        },
    )
    thread = serving(lambda port: server.serve(at['dir'], '2026-12-27', port, open_browser=False, run_dir=folder))
    up(thread.port)

    def call(path, sent=None):
        data = None if sent is None else json.dumps(sent).encode()
        request = urllib.request.Request(
            f'http://127.0.0.1:{thread.port}{path}', data=data, headers={'Content-Type': 'application/json'}
        )
        with urllib.request.urlopen(request, timeout=20) as answer:
            raw = answer.read()
        return raw.decode() if path == '/' else json.loads(raw)

    yield call, at, thread, offered[labeljoin.KIND]
    if thread.is_alive():
        call('/finish', body(59, accept_unreviewed=True))
        thread.join(5)


def test_a_pair_kept_separate_reaches_the_final_decisions(served):
    call, at, thread, (one, two) = served
    page = call('/')
    assert one['id'] in page and two['id'] in page
    base = re.search(r'"base": "([0-9a-f.]+)"', page).group(1)
    today = datetime.date.today().isoformat()
    choices = [pressed(one, 'separate', by='Kim', on=today), pressed(two, 'join', by='Kim', on=today)]
    assert call('/keep', body(1, base, additions=choices))['kept']
    assert sessions.load(at['draft'])['additions'] == choices
    # another person finishes: the choice keeps the name of who made it
    assert call('/finish', body(9, reviewer='Lee', additions=choices, accept_unreviewed=True))['finished']
    thread.join(5)
    order = sessions.load(os.path.join(at['dir'], 'workorder.json'))
    (kept,) = order[labeljoin.KEY]
    assert {k: kept[k] for k in ('page', 'text', 'into', 'by', 'on')} == {
        'page': 3,
        'text': 'CHAPTER 1',
        'into': 'The Harbor',
        'by': 'Kim',
        'on': today,
    }


def opened(tmp_path, monkeypatch, apply_log):
    """The review page's data of the session after one in which Kim kept the first label separate, its draft, and the folder."""
    folder, record, ai, digest = run_folder(tmp_path)
    sessions.check_basis(folder, record)
    at = sessions.P(folder)
    first = {'id': '001', 'from': 'ai', 'status': 'open', 'started': 'x', 'start': {}}
    sessions.save_session(folder, first)
    (card,) = cards(FIRST)
    choices = [pressed(card, 'separate', by='Kim', on='2026-12-27')]
    order = json.loads(json.dumps(ai))
    add_entries(order, choices, {labeljoin.KIND: [card]}, 'Kim')
    sessions.save(at['items'], {'items': core.build_items(ai, digest)})
    sessions.save(at['draft'], {'decisions': {}, 'additions': choices})
    sessions.save(os.path.join(at['dir'], 'review.json'), {'reviewer': 'Kim', 'method': 'page', 'additions': choices})
    sessions.save(os.path.join(at['dir'], 'workorder.json'), order)
    sessions.finish_session(folder, first, record)
    record = {**record, 'workorder': order, 'apply': apply_log}
    data = {
        'items': core.build_items(ai, digest),
        'addable': core.addable(ai, digest),
        'reading_order': {'dryrun': trial(FIRST, SECOND)},  # of the AI's own order, which has no such choice
    }
    monkeypatch.setattr(core, 'prepare', lambda folder, pdf: data)
    monkeypatch.setattr(sessions, 'render_figures', lambda *args: None)
    sessions.open_session(folder, record, '001', say=lambda *args: None)
    return sessions.load(at['items']), sessions.load(at['draft']), order


def test_the_next_session_starts_with_the_choice_and_can_take_it_back(tmp_path, monkeypatch):
    data, draft, before = opened(tmp_path, monkeypatch, {'restored_hidden_lines': [GIVEN_BACK]})
    one, late, two = data['addable'][labeljoin.KIND]
    assert [c['context']['status'] for c in (one, late, two)] == ['separate', 'automatic', 'automatic']
    assert one['earlier']['by'] == 'Kim'
    (kept,) = [a for a in draft['additions'] if a['kind'] == labeljoin.KIND]
    assert (kept['target'], kept['value']['choice']) == (one['target'], 'separate')

    # left as it is, it stays Kim's
    order = {}
    same, refused = entries(order, one, {'choice': 'separate'})
    assert not refused and [(it['by'], it['on']) for it in same] == [('Kim', '2026-12-27')]
    dropped = []
    labeljoin.check_orders(order, [one, late, two], lambda key, it, why: dropped.append(why))
    assert not dropped and order[labeljoin.KEY] == same
    # taken back, the label is joined again
    assert entries(json.loads(json.dumps(before)), one, {'choice': 'join'}) == (None, [])


# ------------------------------------------------------------------ onto a PDF edited by hand
KEPT = [
    {'page': 3, 'text': 'CHAPTER 1', 'into': 'The Harbor', 'by': 'Kim', 'on': '2026-12-27'},
    {'page': 5, 'text': 'CHAPTER 2', 'into': 'The Market', 'by': 'Kim', 'on': '2026-12-27'},
]


def test_a_choice_moves_with_its_page(tmp_path):
    base, edited = book_sides(tmp_path, ['A new page', *BOOK])
    order, carried = carryover.carry({labeljoin.KEY: KEPT}, base, edited)
    assert order[labeljoin.KEY] == [{**it, 'page': it['page'] + 1} for it in KEPT]
    assert labeljoin.KEY in carried['keys'] and carried['not_carried'] == []


def test_a_choice_for_a_removed_page_is_listed(tmp_path):
    base, edited = book_sides(tmp_path, BOOK[:2] + BOOK[3:])
    order, carried = carryover.carry({labeljoin.KEY: KEPT}, base, edited)
    assert order[labeljoin.KEY] == [{**KEPT[1], 'page': 4}]
    (lost,) = carried['not_carried']
    assert (lost['key'], lost['page'], lost['by']) == (labeljoin.KEY, 3, 'Kim')
    assert lost['why'] == 'the edit removed its page' and 'CHAPTER 1' in lost['label']


@pytest.mark.parametrize('title', ['The Harbor', 'Another Title'])
def test_a_choice_is_kept_in_an_edited_result_whatever_its_title(tmp_path, title):
    """A result edited by hand has the label apart, as the person wanted; without the choice the next run would join it."""
    case = title_case(tmp_path, title)
    case['rec']['workorder'][labeljoin.KEY] = KEPT
    case['he']['page_map'] = {'before': 10, 'after': 9, 'removed': [3], 'added': []}
    part, carried = carryover.title_part(case['he'], case['rec'], case['dg'], str(case['R']))
    assert part[labeljoin.KEY] == [{**KEPT[1], 'page': 4}]
    assert ('document' in part) == (title == 'The Harbor')
    assert [(row['page'], row['why']) for row in carried['not_carried']] == [(3, 'the edit removed its page')]
    order, run = run_title(case)  # and in the decisions of the run itself, as the command line makes them
    assert order[labeljoin.KEY] == part[labeljoin.KEY] and run['carry']['not_carried'] == carried['not_carried']


def test_a_choice_is_listed_when_the_pages_cannot_be_matched(tmp_path):
    case = title_case(tmp_path)  # 10 pages before, 9 after, and nothing says which
    case['rec']['workorder'][labeljoin.KEY] = KEPT
    part, carried = carryover.title_part(case['he'], case['rec'], case['dg'], str(case['R']))
    assert labeljoin.KEY not in part and part['document'] == {'title': 'The Harbor'}
    assert len(carried['not_carried']) == 2
