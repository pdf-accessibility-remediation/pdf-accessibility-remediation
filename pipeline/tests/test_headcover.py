"""#227 (row 49): the headings an answer leaves out are asked for once more, and what is open then is listed (lib/headcover.py). Made-up books, a
stand-in for the AI's answers: nothing leaves this process and the key is a dummy."""

import json
import os
import subprocess
import sys

import pytest

from lib import figpasses, headcover, morepasses, replies, topics, workorder_check
from test_decide_allowance import live, load
from test_figure_requests_run import book, decide, small_audit  # noqa: F401  (book is a fixture)
from test_hyphens import PIPE
from test_more_requests import answers, extract, is_more
from test_table_kids import E, make

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
V19 = os.path.join(ROOT, 'prompts', 'workorder_v19.md')


def head(i, level='H2', style='H2', **keys):
    return {'obj': f'{500 + i} 0', 'style': style, 'level': level, 'page': i + 1, 'text': f'Heading {i}', **keys}


def digest(*heads):
    return {
        'source': {'pages': 200},
        'headings': list(heads),
        'styles': [{'style': 'H2'}, {'style': 'Head-A'}],
        'elements': [],
        'figures': [],
    }


def numbers(heads):
    return [int(h['obj'].split()[0]) for h in heads]


def left(book_digest, wo):
    return numbers(headcover.omitted(book_digest, wo))


# ------------------------------------------------------------------ which headings are named
@pytest.mark.parametrize(
    'wo, still_open',
    [
        ({}, [500, 501, 502]),
        ({'headings_kept': ['500 0', '501 0', '502 0']}, []),
        ({'retype': [{'obj': '501 0', 'type': 'P'}]}, [500, 502]),
        ({'rolemap': {'Head-A': 'H3'}}, [500, 501]),
        (
            {'merges': [{'style': 'Head-A', 'direction': 'prev', 'with': ['H2']}]},
            [500, 501, 502],
        ),  # no H2 on its page: nothing is folded
        ({'join': [{'obj': '501 0', 'into': '500 0'}]}, [502]),
        ({'toc': {'item_prefix': 'Head'}}, [500, 501]),
        ({'notes': {'styles': ['Head-A']}}, [500, 501]),
        ({'artifacts': {'elements': [{'obj': '500 0'}]}}, [501, 502]),
    ],
)
def test_every_way_to_name_a_heading(wo, still_open):
    assert left(digest(head(0), head(1), head(2, 'H3', 'Head-A')), wo) == still_open


@pytest.mark.parametrize(
    'rule, still_open',
    [
        ({'regex': 'Heading 1', 'pages': [1, 9]}, [500]),
        ({'regex': 'Heading 1', 'pages': [5, 9]}, [500, 501]),
        ({'pages': [1, 9], 'band': 'top'}, [500, 501]),  # takes the lines of a band, whatever they say
        ({'regex': '.*', 'pages': [1, 9], 'band': 'top'}, [500, 501]),
    ],
)
def test_a_hiding_rule_names_the_headings_it_is_written_for(rule, still_open):
    assert left(digest(head(0), head(1)), {'artifacts': {'text_rules': [rule]}}) == still_open


@pytest.mark.parametrize('odd', ['x', 7, None, [7], ['x'], [['x']], {'a': 1}, [{'obj': [1]}], [{'obj': {}}]])
def test_odd_values_stop_nothing(odd):
    for key in (
        'headings_kept',
        'retype',
        'rolemap',
        'merges',
        'join',
        'toc',
        'notes',
        'captions',
        'artifacts',
        'deferrals',
        'heading_groups',
    ):
        assert left(digest(head(0)), {key: odd}) == [500]
    assert left(digest(head(0)), {'artifacts': {'text_rules': odd, 'elements': odd}}) == [500]


@pytest.mark.parametrize(
    'beside, direction, covered',
    [
        (['H2', 'P'], 'prev', True),
        (['H2', 'P'], 'next', False),  # the title stands on the other side
        (['P', 'H2'], 'prev', False),
        (['P', 'H2'], 'next', True),
        (['P', 'P'], 'prev', False),  # a title on the same page, but not next to it
        (None, 'prev', False),  # an audit that doesn't say what stands beside it
    ],
)
def test_a_merge_covers_a_heading_only_beside_a_tag_it_goes_into(beside, direction, covered):
    book_digest = digest(head(0), {**head(1, 'H3', 'Head-A'), 'page': 1})
    if beside:
        book_digest['heading_siblings'] = {'500 0': [None, 'P'], '501 0': beside}
    wo = {'merges': [{'style': 'Head-A', 'direction': direction, 'with': ['H2']}]}
    assert left(book_digest, wo) == ([500] if covered else [500, 501])


def test_the_audit_says_what_stands_beside_a_heading(tmp_path):
    tree = [
        E('ChapterNumber', 'CHAPTER 1', at=(1, 40, 72)),
        E('ChapterTitle', 'Boats', at=(1, 60, 72)),
        E('P', 'text', at=(1, 100, 72)),
    ]
    at = make(str(tmp_path / 'b.pdf'), tree, {'ChapterNumber': 'H3', 'ChapterTitle': 'H2'})
    subprocess.run(
        [sys.executable, 'audit.py', str(tmp_path / 'b.pdf'), str(tmp_path / 'a')],
        cwd=PIPE,
        check=True,
        capture_output=True,
        env={**os.environ, 'VERAPDF': 'off'},
    )
    found = load(tmp_path / 'a' / 'digest.json')
    assert found['heading_siblings'] == {at['CHAPTER 1']: [None, 'ChapterTitle'], at['Boats']: ['ChapterNumber', 'P']}
    wo = {'merges': [{'style': 'ChapterNumber', 'direction': 'next', 'with': ['ChapterTitle']}]}
    assert [h['obj'] for h in headcover.omitted(found, wo)] == [at['Boats']]


# ------------------------------------------------------------------ a heading that the answer leaves to a person
def deferred(**named):
    return {'deferrals': [{'what': 'The level of one heading is unclear', 'why': 'w', **named}]}


@pytest.mark.parametrize(
    'named, dropped, still_open',
    [
        ({'pages': [3], 'objs': ['502 0']}, [], [500, 501]),
        ({'page_range': [2, 4], 'objs': ['501 0', '502 0']}, [], [500]),
        ({'objs': ['502 0', '502 0']}, [], [500, 501]),
        ({'pages': [3]}, [], [500, 501, 502]),
        ({'pages': [9], 'objs': ['502 0']}, [workorder_check.HEADING_ELSEWHERE], [500, 501, 502]),
        ({'pages': [3], 'objs': ['77 0', 7, '502 0']}, ['unknown obj'] * 2, [500, 501]),
        ({'pages': [3], 'objs': '502 0'}, [], [500, 501]),
    ],
)
def test_a_heading_left_to_a_person_is_named_by_its_obj(named, dropped, still_open):
    book_digest, wo = digest(head(0, 'H1'), head(1, 'H2'), head(2, 'H4')), deferred(**named)
    assert [d['why'] for d in workorder_check.check(wo, book_digest, set(), set())] == dropped
    assert left(book_digest, wo) == still_open
    assert (
        wo['deferrals'][0]['what'] == 'The level of one heading is unclear'
    )  # the entry itself always reaches a person


HEADS = 'Headings and Contents'
LEVEL = 'The level of “Heading 2” is unclear'


@pytest.mark.parametrize(
    'named, still_open',
    [
        ({'what': LEVEL, 'pages': [3]}, [500, 501]),
        ({'what': LEVEL, 'page_range': [2, 4]}, [500, 501]),
        ({'what': 'Check "HEADING  2" and \'heading 1.\'', 'pages': [2, 3]}, [500]),  # in other capitals
        ({'what': LEVEL, 'pages': [2]}, [500, 501, 502]),  # stands on another page
        ({'what': LEVEL}, [500, 501, 502]),  # no page
        ({'what': LEVEL, 'pages': [3], 'topic': 'OCR and Text'}, [500, 501, 502]),  # not about its level
        ({'what': 'The level of Heading 2 is unclear', 'pages': [3]}, [500, 501, 502]),  # no quotation
        ({'what': 'The level of “Heading” is unclear', 'pages': [3]}, [500, 501, 502]),  # a part of its words
        ({'what': 'The level of “Heading 2 and 3” is unclear', 'pages': [3]}, [500, 501, 502]),  # more than its words
        ({'what': 'One level is unclear', 'why': 'It follows “Heading 2”', 'pages': [3]}, [500, 501, 502]),
        ({'what': LEVEL, 'pages': [2, 3], 'objs': ['501 0']}, [500, 502]),  # an obj says which one is meant
    ],
)
def test_a_heading_left_to_a_person_is_named_by_its_page_and_words(named, still_open):
    book_digest, wo = digest(head(0, 'H1'), head(1, 'H2'), head(2, 'H4')), deferred(**{'topic': HEADS, **named})
    assert workorder_check.check(wo, book_digest, set(), set()) == []
    assert left(book_digest, wo) == still_open


@pytest.mark.parametrize('hidden_one', [False, True])
def test_two_headings_with_the_same_words_on_one_page_both_stay_open(hidden_one):
    """Also when the AI was never shown the second one."""
    wo = deferred(what=LEVEL, pages=[3], topic=HEADS)
    again = {**head(5, 'H3'), 'page': 3, 'text': 'Heading  2'}
    book_digest = digest(head(2, 'H4'), *([] if hidden_one else [again]))
    if hidden_one:
        book_digest['headings_not_shown'] = [again]
    assert left(book_digest, wo) == ([502] if hidden_one else [502, 505])
    assert numbers(headcover.omitted(book_digest, wo, [again])) == ([502, 505] if hidden_one else [502, 505, 505])
    again['page'] = 4
    assert 502 not in left(book_digest, wo)


def test_a_heading_left_to_a_person_by_its_words_is_not_listed_a_second_time():
    book_digest, wo = digest(head(1), head(2, 'H4')), deferred(what=LEVEL, pages=[3], topic=HEADS)
    assert headcover.still_open(book_digest, wo, ['501 0', '502 0'], {}) == {'501 0'}


def test_an_older_answer_with_such_a_field_is_read_as_before():
    wo = deferred(objs=['77 0'])
    assert workorder_check.check(wo, digest(head(0)), set(), set(), every_caption=False) == []
    assert wo == deferred(objs=['77 0'])


def asked(heads, wo=None, **limit):
    book_digest = digest(*heads)
    return numbers(headcover.ask(book_digest, wo or {}, headcover.omitted(book_digest, wo or {}), **limit))


def test_an_outline_without_a_fault_is_not_asked_about():
    assert asked([head(0, 'H1'), head(1, 'H2'), head(2, 'H3')]) == []
    assert asked([head(0, 'H1'), head(1, 'H2'), head(2, 'H3'), head(3, 'H2'), head(4, 'H3')]) == []


@pytest.mark.parametrize(
    'levels, wo, questions',
    [
        (['H1', 'H2', 'H4', 'H4'], {}, [502]),  # the first H4 skips a level; the one after it stands beside it
        (
            ['H1', 'H2', 'H4'],
            {'headings_kept': ['502 0']},
            [501],
        ),  # it is as right as it is: then the one before it may be wrong
        (['H1', 'H2', 'H4'], {'retype': [{'obj': '502 0', 'type': 'H3'}]}, []),
        (['H1', 'H2', 'H3'], {'retype': [{'obj': '501 0', 'type': 'P'}]}, [502]),  # the decision itself makes the gap
        (['H1', 'H2', 'H1'], {}, [500, 502]),  # two titles
        (['H1', 'H2', 'H1'], {'headings_kept': ['500 0']}, [502]),
        (['H1', 'H2', 'H1'], {'retype': [{'obj': '502 0', 'type': 'H2'}]}, []),
    ],
)
def test_only_what_breaks_the_outline_is_asked_about(levels, wo, questions):
    assert asked([head(i, level) for i, level in enumerate(levels)], wo) == questions


def test_past_the_limit_the_first_ones_are_asked_about():
    heads = [head(0, 'H1'), *(head(i, 'H2' if i % 2 else 'H4') for i in range(1, 20)), head(20, running_head='likely')]
    gaps = [500 + i for i in range(2, 20, 2)]
    assert asked(heads) == [*gaps, 520]
    assert asked(heads, most=3) == gaps[:3]


def test_a_heading_whose_decision_was_refused_is_open_again():
    rejected = [
        {'op': 'retype 500 0 -> P', 'why': 'w'},
        {'op': 'join 501 0 into 500 0', 'why': 'w'},
        {'op': 'join 502 0 into 500 0', 'why': 'w'},
        {'op': 'alt 503 0', 'why': 'w'},
        {'why': 'w'},
    ]
    book_digest = digest(*(head(i) for i in range(4)), head(4, 'H3', 'Head-A'), head(5, 'H3', 'Head-A'))
    assert headcover.refused(rejected, {'headings_kept': ['502 0']}, book_digest) == {'500 0', '501 0'}
    rejected += [{'op': f'merge Head-A ({number}, 0)', 'why': 'w'} for number in (504, 505)]
    assert headcover.refused(rejected, {'headings_kept': ['502 0', '505 0']}, book_digest) == {
        '500 0',
        '501 0',
        '504 0',
    }


def test_the_check_accepts_the_names_of_headings():
    wo = {'headings_kept': ['500 0', '77 0', 3]}
    dropped = workorder_check.check(wo, digest(head(0)), set(), set())
    assert [d['why'] for d in dropped] == ['unknown obj', 'unknown obj']
    assert wo == {'headings_kept': ['500 0']}


def test_an_additional_request_keeps_its_own_headings_only():
    answer = {
        'headings_kept': ['500 0', '501 0', [1]],
        'retype': [{'obj': '502 0', 'type': 'H3'}],
        'deferrals': [{'what': 'w', 'objs': ['503 0']}],
        'alt': [],
    }
    kept, dropped, named = morepasses.scope(answer, 'headings', [head(0), head(2), head(3)], '2')
    assert kept['headings_kept'] == ['500 0']
    assert kept['retype'] == [{'obj': '502 0', 'type': 'H3'}]
    assert named == {'503 0'}
    assert [d['where'] for d in dropped] == ['headings_kept', 'headings_kept', 'alt']


@pytest.mark.parametrize('kind', ['headings', 'heading_candidates'])
def test_an_additional_request_may_join_its_own_lines(kind):
    """The title may have been decided in the first answer: the check of the whole order looks at it."""
    answer = {'join': [{'obj': '500 0', 'into': '501 0'}, {'obj': '501 0', 'into': '500 0'}, 'x']}
    kept, dropped, _ = morepasses.scope(answer, kind, [head(0)], '2')
    assert kept == {'join': [{'obj': '500 0', 'into': '501 0'}]}
    assert len(dropped) == 2


def test_the_first_answer_joins_no_line_that_it_was_not_shown():
    pairs = [{'obj': f'{a} 0', 'into': f'{b} 0'} for a, b in ((500, 501), (501, 502), (503, 504))]
    wo = {'join': list(pairs)}
    dropped = morepasses.leave_out(wo, {'headings': ['502 0', '503 0']})
    assert wo == {'join': pairs[:1]}
    assert [d['item'] for d in dropped] == pairs[1:]


def test_a_request_about_headings_says_how_to_join_only_with_a_prompt_that_knows_it():
    book_digest = {**digest(head(0), head(1), head(2)), 'document': {}}
    first = {'join': [{'obj': '502 0', 'into': '501 0'}]}
    old = morepasses.context('headings', [head(1)], book_digest, book_digest, first)
    new = morepasses.context('headings', [head(1)], book_digest, book_digest, first, joins=True)
    assert [h['text'] for h in old['headings_around']] == [
        'Heading 0',
        'Heading 1',
    ]  # the folded line is no heading of its own
    assert 'obj' not in old['headings_around'][0]
    assert [h['obj'] for h in new['headings_around']] == ['500 0', '501 0']

    def told(kind, joins):
        return morepasses.messages('', kind, {}, joins=joins)[1]['content'][1]['text']

    assert morepasses.JOIN_TELL in told('headings', True)
    assert morepasses.JOIN_TELL in told('heading_candidates', True)
    assert morepasses.JOIN_TELL not in told('headings', False) + told('tables', True)


def test_the_entry_for_a_person():
    entry = headcover.deferral([head(0), head(4, 'H3')], lambda page: f'PDF {page}')
    assert entry['what'] == 'Headings without a decision by the AI: 2 headings'
    assert entry['pages'] == [1, 5]
    assert 'PDF 5: "Heading 4" (H3)' in entry['why']
    assert topics.for_exec(entry['what']) == 'Headings and Contents'


def test_the_entry_for_a_person_stays_short():
    """91 headings: the first 20 stand there by name, and the pages of the others."""
    entry = headcover.deferral([head(i) for i in range(91)], lambda page: f'PDF {page}')
    assert entry['what'].endswith(': 91 headings')
    assert entry['why'].count('"Heading ') == 20
    assert entry['why'].endswith('; and 71 more, PDF 21 to PDF 91')
    assert entry['pages'] == list(range(1, 92))


def test_a_rest_on_one_page_names_that_page_once():
    entry = headcover.deferral([head(i) for i in range(21)], lambda page: f'PDF {page}')
    assert entry['why'].endswith('; and 1 more, PDF 21')


# ------------------------------------------------------------------ the one request
OPEN = ['503 0', '504 0', '505 0']  # what first_three leaves out


def heads_audit(book, folder, figures=3, heads=None):  # noqa: F811
    """The small book with six headings; the last three look like running heads."""
    audit = small_audit(book, folder, figures)
    changed = load(audit / 'digest.json')
    changed['headings'] = heads or [head(i, **({'running_head': 'likely'} if i > 2 else {})) for i in range(6)]
    changed['styles'] = [*(changed.get('styles') or []), {'style': 'H2', 'count': 6, 'pages': [1, 6], 'samples': []}]
    (audit / 'digest.json').write_text(json.dumps(changed))
    return audit


def first_three(shown):
    return {'headings_kept': [h['obj'] for h in shown['headings'][:3]]}


def keep_all(shown, _call=None):
    return {'headings_kept': [h['obj'] for h in shown['headings']]}


def attempts(run_folder):
    path = run_folder / 'attempts.json'
    return load(path) if path.exists() else []


def test_headings_left_out_are_asked_for_once(book, tmp_path, monkeypatch):  # noqa: F811
    audit, out = heads_audit(book, tmp_path), tmp_path / 'r'
    during = {}

    def second(shown, _call):
        during['attempts'] = attempts(out)
        during['usage'] = load(out / 'run.json')['usage']
        a, b, c = shown['headings']
        assert {'obj': '502 0', 'level': 'H2'}.items() <= shown['headings_around'][2].items()
        return {
            'retype': [{'obj': a['obj'], 'type': 'H3'}],
            'headings_kept': [b['obj'], '500 0'],
            'document': {'title': 'No'},
            'deferrals': [{'what': 'One heading', 'why': 'unclear', 'objs': [c['obj']]}],
        }

    calls, code = live(audit, out, monkeypatch, reply=answers(first_three, second))
    assert code is None
    assert len(calls) == 2
    sent = json.loads(calls[1])
    assert is_more(sent)
    assert [h['obj'] for h in extract(sent)['headings']] == OPEN
    assert morepasses.TELL[headcover.AGAIN] in sent['messages'][1]['content'][1]['text']

    wo, run = load(out / 'workorder.json'), load(out / 'run.json')
    assert wo['headings_kept'] == ['500 0', '501 0', '502 0', '504 0']
    assert wo['retype'] == [{'obj': '503 0', 'type': 'H3'}]
    assert (wo.get('document') or {}).get('title') != 'No'
    assert [d['pages'] for d in wo['deferrals'] if d['what'] == 'One heading'] == [[6]]
    assert run['headings_left'] == []
    assert run['more_passes'][headcover.AGAIN] == {'pass': '2', 'headings': 3, 'outcome': 'done', 'deferred': ['505 0']}
    assert [p['pass'] for p in run['passes']] == ['1', '2']

    # while it was out, its worst case and the first answer's cost were on record; afterwards the run's own cost is
    limit = run['estimate']['worst_case_total_usd']
    assert len(during['attempts']) == 1
    held = during['attempts'][0]
    assert held['cost_usd'] is None
    assert 0 < held['worst_usd'] <= limit - during['usage']['cost_usd']
    assert during['usage']['cost_usd'] == 0.01
    assert not attempts(out)
    assert run['usage']['cost_usd'] == 0.02 <= limit
    assert 'requests' not in run['estimate']


def test_an_answer_that_names_all_brings_no_request(book, tmp_path, monkeypatch):  # noqa: F811
    out = tmp_path / 'r'
    calls, _ = live(heads_audit(book, tmp_path), out, monkeypatch, reply=answers(keep_all))
    run = load(out / 'run.json')
    assert len(calls) == 1
    assert run['headings_left'] == []
    assert not {'passes', 'more_passes', 'figure_passes'} & set(run)
    assert not (out / 'passes.json').exists()


def test_headings_left_out_of_a_sound_outline_are_listed_and_not_asked_about(book, tmp_path, monkeypatch):  # noqa: F811
    out = tmp_path / 'r'
    audit = heads_audit(book, tmp_path, heads=[head(0, 'H1'), head(1, 'H2'), head(2, 'H3')])
    calls, _ = live(audit, out, monkeypatch, reply=answers(lambda _shown: {}))
    assert len(calls) == 1
    assert load(out / 'run.json')['headings_left'] == ['500 0', '501 0', '502 0']


@pytest.mark.parametrize(
    'what, more, twice, named',
    [
        ('The level of one heading is unclear', {'objs': ['502 0']}, False, True),
        ('The level of "Heading 2" is unclear', {}, False, True),
        ('The level of "Heading 7" is unclear', {}, False, False),
        ('The level of "Heading 2" is unclear', {}, True, False),  # which of the two is meant?
    ],
    ids=['by its obj', 'by its page and words', 'other words', 'the same words twice'],
)
def test_a_heading_that_the_first_answer_left_to_a_person_is_not_asked_about(
    book,  # noqa: F811
    tmp_path,
    monkeypatch,
    what,
    more,
    twice,
    named,
):
    """An H4 right after an H2. Its obj in the deferral settles it, and so do its page and words when no other heading of the page has them."""
    out = tmp_path / 'r'
    again = [{**head(3, 'H2'), 'page': 3, 'text': 'HEADING 2'}] if twice else []
    audit = heads_audit(book, tmp_path, heads=[head(0, 'H1'), head(1, 'H2'), head(2, 'H4'), *again])
    entry = {'what': what, 'why': 'w', 'topic': 'Headings and Contents', 'pages': [3], **more}
    first = {'headings_kept': ['500 0', '501 0', *(h['obj'] for h in again)], 'deferrals': [entry]}
    calls, _ = live(audit, out, monkeypatch, reply=answers(lambda _shown: first, lambda _shown, _call: {}))
    assert len(calls) == (1 if named else 2)
    assert load(out / 'run.json')['headings_left'] == ([] if named else ['502 0'])
    assert load(out / 'workorder.json')['deferrals'][0] == entry


@pytest.mark.parametrize('to_a_person', [True, False])
def test_a_heading_that_a_later_request_left_to_a_person_is_not_asked_about_again(
    book, tmp_path, monkeypatch, to_a_person
):  # noqa: F811
    """More headings than one request holds. One of them, an H4 under an H2, is in a later request, whose answer defers it or says nothing about it."""
    out, many = tmp_path / 'r', 5000
    heads = [
        {
            **head(i, 'H1' if not i else 'H2'),
            'page': 1 + i // 50,
            'text': f'Heading {i} of a very long book about boats',
        }
        for i in range(many)
    ]
    for i, level in ((2, 'H3'), (3, 'H4'), (2525, 'H4')):  # the first request shows every level once
        heads[i] = {**heads[i], 'level': level}
    odd = heads[2525]['obj']

    def later(shown, _call):
        answer = {'headings_kept': [h['obj'] for h in shown['headings'] if h['obj'] != odd]}
        if to_a_person and odd in [h['obj'] for h in shown['headings']]:
            answer['deferrals'] = [{'what': 'One heading', 'why': 'its level is unclear', 'objs': [odd]}]
        return answer

    calls, code = live(
        heads_audit(book, tmp_path, heads=heads),
        out,
        monkeypatch,
        '--max-usd',
        '9',
        '--book-max-usd',
        '90',
        reply=answers(keep_all, later),
    )
    assert code is None
    shown = [[h['obj'] for h in extract(json.loads(call)).get('headings') or []] for call in calls]
    assert odd not in shown[0]
    assert sum(odd in part for part in shown) == (
        1 if to_a_person else 2
    )  # left without a word, it is asked about once more
    assert load(out / 'run.json')['headings_left'] == ([] if to_a_person else [odd])


def test_a_decision_that_is_dropped_names_no_heading(book, tmp_path, monkeypatch):  # noqa: F811
    """The answer gives the H4 a level that does not exist. The heading is asked about like one that the answer left out."""
    out = tmp_path / 'r'
    audit = heads_audit(book, tmp_path, heads=[head(0, 'H1'), head(1, 'H2'), head(2, 'H4')])
    first = {'headings_kept': ['500 0', '501 0'], 'retype': [{'obj': '502 0', 'type': 'H8'}]}
    second = {'retype': [{'obj': '502 0', 'type': 'H3'}]}
    calls, _ = live(audit, out, monkeypatch, reply=answers(lambda _shown: first, lambda _shown, _call: second))
    assert len(calls) == 2
    assert [h['obj'] for h in extract(json.loads(calls[1]))['headings']] == ['502 0']
    order = load(out / 'workorder.json')
    assert order['retype'] == [{'obj': '502 0', 'type': 'H3'}]
    assert load(out / 'run.json')['headings_left'] == []
    assert [d['item'] for d in load(out / 'validation.json')['dropped'] if d['where'] == 'retype'] == first['retype']


def test_the_older_prompt_brings_no_request(book, tmp_path, monkeypatch):  # noqa: F811
    out = tmp_path / 'r'
    calls, _ = live(heads_audit(book, tmp_path), out, monkeypatch, '--prompt', V19, reply=answers())
    assert len(calls) == 1
    assert 'headings_left' not in load(out / 'run.json')


CUT_OFF = {
    'choices': [{'message': {'content': '{"retype": ['}, 'finish_reason': 'length'}],
    'usage': {'prompt_tokens': 9, 'completion_tokens': 9, 'cost': 0.1},
}


@pytest.mark.parametrize(
    'broken', [ConnectionResetError('reset'), CUT_OFF, {}], ids=['broke off', 'cut off', 'says nothing']
)
def test_a_request_that_fails_is_never_sent_again_and_its_headings_are_listed(book, tmp_path, monkeypatch, broken):  # noqa: F811
    out = tmp_path / 'r'
    calls, code = live(
        heads_audit(book, tmp_path), out, monkeypatch, reply=answers(first_three, lambda _shown, _call: broken)
    )
    run = load(out / 'run.json')
    assert code is None
    assert len(calls) == 2
    assert run['headings_left'] == OPEN
    assert 'failed' not in run['more_passes']
    assert not attempts(out)
    deferrals = load(out / 'workorder.json').get('deferrals') or []
    assert not [d for d in deferrals if d['why'] in morepasses.WHY.values()]


def test_it_is_not_sent_past_what_the_estimate_said(book, tmp_path, monkeypatch):  # noqa: F811
    out = tmp_path / 'r'
    answer = answers(first_three)

    def dear(body, number):
        return {**answer(body, number), 'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'cost': 99}}

    calls, code = live(heads_audit(book, tmp_path), out, monkeypatch, reply=dear)
    assert code is None
    assert len(calls) == 1
    assert load(out / 'run.json')['headings_left'] == OPEN
    assert not attempts(out)


def test_a_run_stopped_while_it_is_out_keeps_its_worst_case_and_the_first_answer(book, tmp_path, monkeypatch):  # noqa: F811
    audit, out = heads_audit(book, tmp_path), tmp_path / 'r'

    def stopped(_shown, _call):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        live(audit, out, monkeypatch, reply=answers(first_three, stopped))
    rows = attempts(out)
    assert len(rows) == 1
    assert rows[0]['worst_usd'] > 0
    assert rows[0]['cost_usd'] is None
    assert load(out / 'run.json')['usage']['cost_usd'] == 0.01

    again = decide(
        audit, out, '--response-file', out / 'response.json'
    )  # run_api.sh reads this folder's own answer again
    assert again.returncode == 0, again.stderr
    run = load(out / 'run.json')
    assert run['own_reply']
    assert run['headings_left'] == OPEN
    assert len(attempts(out)) == 1


def test_beside_other_later_requests(book, tmp_path, monkeypatch):  # noqa: F811
    out = tmp_path / 'r'
    calls, code = live(heads_audit(book, tmp_path, figures=130), out, monkeypatch, reply=answers(first_three, keep_all))
    run, side = load(out / 'run.json'), load(out / 'passes.json')
    assert code is None
    assert len(calls) == 3
    assert run['headings_left'] == []
    assert [p['pass'] for p in run['passes']] == ['1', '2', '3']
    assert len(side['passes']) == 1
    assert run['figure_passes']['fingerprint'] == figpasses.side_fingerprint(side)
    assert run['figure_passes']['state'] == 'merged'
    assert run['usage']['cost_usd'] == pytest.approx(0.03)
    assert not attempts(out)
    assert 'resume' not in run


def test_a_replay_uses_the_saved_answer_and_sends_nothing(book, tmp_path, monkeypatch):  # noqa: F811
    audit, out, again = heads_audit(book, tmp_path), tmp_path / 'r', tmp_path / 'again'
    live(audit, out, monkeypatch, reply=answers(first_three, lambda _shown, _call: {'headings_kept': OPEN[:2]}))
    run = load(out / 'run.json')
    reply = tmp_path / 'reply.txt'
    reply.write_text((out / 'reply.txt').read_text())
    meta = replies.write({'run': run, 'raw_reply_passes': load(out / 'passes.json')}, str(reply))
    meta['original_call'] = {'prompt_file': run['prompt_file'], 'model': run['model'], 'cost_usd': 0.02}
    (tmp_path / 'reply.txt.meta.json').write_text(json.dumps(meta))

    replayed = decide(audit, again, '--response-file', reply)  # the network is blocked here
    assert replayed.returncode == 0, replayed.stderr
    kept = ['500 0', '501 0', '502 0', '503 0', '504 0']
    assert load(out / 'workorder.json')['headings_kept'] == kept
    assert load(again / 'workorder.json')['headings_kept'] == kept
    second = load(again / 'run.json')
    assert second['headings_left'] == run['headings_left'] == ['505 0']
    assert second['more_passes'][headcover.AGAIN]['headings'] == 3
    assert second['more_passes']['items'] == {}
