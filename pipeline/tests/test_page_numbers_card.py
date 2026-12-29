"""#227 (271b, 271r): the page numbers that the AI's page-number rule missed, on the card of that rule: which are shown first, what "Approve", the tick and
"Reject" write, and that a list that changed is asked again. Every book is made up.

    python -m pytest tests/test_page_numbers_card.py -q
"""

import copy, json, os, shutil
import pytest
from lib import morenumbers as M
from review import core, sessions as S
from test_band_rules import artifacts
from test_contents_headings import report
from test_hyphens import run
from test_page_numbers_added import NUM, OPEN, numbered

PIPE, DAY = os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '2026-12-20'
HEAD = {'label': 'running head', 'regex': 'Songs', 'band': 'top', 'pages': [1, 30]}
AI = {'schema': 'workorder/0.1', 'artifacts': {'text_rules': [HEAD, dict(NUM)]}}


def row(p, way='hidden', near=8, at=30.0, **more):
    return {'page': p, 'text': str(p + 40), 'edge': 'bottom', 'at': at, 'rule': 2, 'way': way, 'near': near, **more}


def trial(rows, **more):
    return {'added': rows, 'rules': {'2': {'already': 25, 'labels': True}}, **more}


def offers(rows=None, ai=AI, **more):
    return {
        M.KIND: M.addable(
            trial(rows if rows is not None else [row(p) for p in (12, 13, 20, 21)], **more), ai, {12: 'xii'}
        )
    }


def press(t, choice='hide', **more):
    return {
        'kind': M.KIND,
        'target': t['target'],
        'value': {'choice': choice, 'sha': t['sha'], 'by': 'Kim', 'on': DAY, **more},
    }


def added(adds, *presses, wo=None, who='Lee'):
    wo = wo or copy.deepcopy(AI)
    return wo, core.add_entries(wo, list(presses), adds, who)


def checked(wo, adds):
    said = []
    M.check_orders(wo, adds[M.KIND], lambda key, it, why: said.append(why))
    return said


# ------------------------------------------------------------------ what the card shows
def test_the_card_of_the_rule_gets_every_number_and_the_least_certain_first():
    adds = offers([row(20, at=30.5), row(12), row(13, way='label'), row(21, near=2), row(22, way='place'), row(23)])
    t = adds[M.KIND][0]
    assert (t['target'], t['label'], t['page_label']) == ('2', '6 additional page numbers', 'xii') and [
        n['page'] for n in t['offer']['numbers']
    ] == [12, 13, 20, 21, 22, 23]
    assert [t['offer']['numbers'][i]['page'] for i in t['offer']['first']] == [
        13,
        21,
        22,
    ]  # confirmed by the numbers around it, by a label, then the one with the fewest hidden numbers nearby
    assert (
        t['offer']['already'] == 25
        and t['offer']['labels']
        and not t['offer']['tagger']
        and offers(tagger=True)[M.KIND][0]['offer']['tagger']
    )


def test_the_rules_of_a_number_come_along_and_change_nothing_that_was_chosen():
    """Row 34: one number alone that two rules hide is offered with both. Its list has the same mark (`sha`), so a saved choice stays."""
    specs = {
        '1': {'regex': 'Songs', 'band': 'top', 'pages': [1, 30]},
        '2': {key: NUM[key] for key in ('regex', 'band', 'pages')},
        '3': {'regex': 'x'},
    }
    (one,) = M.addable({'by_rule': [row(12)]}, AI)
    (two,) = M.addable({'by_rule': [row(12, rules=[1, 2])], 'rule_specs': specs}, AI)
    assert (two['target'], two['sha']) == ('r2', one['sha'])
    assert two['offer']['numbers'] == [{**one['offer']['numbers'][0], 'rules': [1, 2]}]
    assert two['offer']['rule_specs'] == {'1': specs['1'], '2': specs['2']} and 'rule_specs' not in one['offer']
    adds = {M.KIND: [two]}
    wo, bad = added(adds, press(two, seen=[0]), wo={'schema': 'workorder/0.1', 'artifacts': {'text_rules': []}})
    assert bad == [] and checked(wo, adds) == [] and wo[M.KEY][0]['numbers'] == [M.spec(row(12))]


def test_a_number_that_names_only_its_several_rules_belongs_to_the_last():
    alone = {key: value for key, value in row(12, rules=[2, 1]).items() if key != 'rule'}
    (t,) = M.addable({'by_rule': [alone]}, AI)
    assert (t['target'], t['offer']['rejected'], t['offer']['numbers'][0]['rules']) == ('r2', 2, [1, 2])


@pytest.mark.parametrize('rules', [None, [], [2], '12', ['1', '2'], [True, 2], [0, 2]])
def test_rules_that_are_not_several_numbers_say_nothing(rules):
    (t,) = M.addable({'by_rule': [row(12, rules=rules)], 'rule_specs': []}, AI)
    assert t['target'] == 'r2' and 'rules' not in t['offer']['numbers'][0] and 'rule_specs' not in t['offer']


def test_the_one_at_an_odd_height_is_shown_first():
    t = offers([row(p, at=30 + (p == 25) * 9) for p in range(12, 30)])[M.KIND][0]
    assert 25 in [t['offer']['numbers'][i]['page'] for i in t['offer']['first']]


@pytest.mark.parametrize('said', [None, {}, {'added': [row(12) | {'rule': 9}]}, {'left': [row(12)]}])
def test_no_card_offers_what_is_not_there(said):
    assert M.addable(said, AI) == []


# ------------------------------------------------------------------ what a choice writes
def test_approve_writes_exactly_the_numbers_shown_with_name_and_day():
    adds = offers()
    wo, refused = added(adds, press(adds[M.KIND][0]))
    (it,) = wo[M.KEY]
    assert (
        not refused and [n['page'] for n in it['numbers']] == [12, 13, 20, 21] and set(it['numbers'][0]) == set(M.SPEC)
    )
    assert (
        (it['rule'], it['choice'], it['by'], it['on']) == (2, 'hide', 'Kim', DAY)
        and not checked(wo, adds)
        and wo[M.KEY] == [it]
    )
    wo, _ = added(adds, press(adds[M.KIND][0], 'leave', by=None, on='x'))
    (it,) = wo[M.KEY]
    assert (it['choice'], it['by']) == ('leave', 'Lee') and it['on'] != 'x'  # no name at the press: the reviewer's


def test_a_list_that_changed_is_asked_again():
    old = press(offers()[M.KIND][0])
    adds = offers([row(p) for p in (12, 13, 20, 21, 22)])
    wo, refused = added(adds, old)
    assert M.KEY not in wo and M.AGAIN in str(refused) and 'has changed since it was approved' in core.FIX[M.AGAIN]


def test_a_request_by_hand_for_another_number_is_refused():
    adds = offers()
    wo, _ = added(adds, press(adds[M.KIND][0]))
    wo[M.KEY][0]['numbers'][0]['page'] = 14
    assert checked(wo, adds) == [M.UNKNOWN] and M.KEY not in wo
    wo, refused = added(adds, press(adds[M.KIND][0]) | {'target': '1'})
    assert refused and M.KEY not in wo
    wo, refused = added(adds, press(adds[M.KIND][0], 'maybe'))
    assert refused and M.KEY not in wo


@pytest.mark.parametrize(
    'change',
    [
        lambda rs: rs.pop(1),
        lambda rs: rs[1].update(pages=[5]),
        lambda rs: rs[1].update(regex='x'),
        lambda rs: rs[1].update(band='top'),
    ],
)
def test_reject_or_change_takes_the_numbers_with_the_rule(change):
    adds = offers()
    wo, _ = added(adds, press(adds[M.KIND][0]))
    change(wo['artifacts']['text_rules'])
    assert not checked(wo, adds) and M.KEY not in wo


def test_a_rule_that_moved_up_keeps_its_numbers():
    adds = offers()
    wo, _ = added(adds, press(adds[M.KIND][0]))
    wo['artifacts']['text_rules'].pop(0)
    assert not checked(wo, adds) and len(wo[M.KEY]) == 1


SONGS = {'regex': 'Songs', 'band': 'top', 'pages': [1, 30]}


def shared(ai=AI, **more):
    """The group of rule 2: rule 1 names the numbers on pages 13 and 20 too."""
    rows = [row(12), row(13, rules=[1, 2]), row(20, rules=[1, 2]), row(21)]
    specs = {'1': SONGS, '2': {key: NUM[key] for key in ('regex', 'band', 'pages')}}
    return {M.KIND: M.addable({'by_rule': rows, 'rule_specs': specs, **more}, ai)}


def with_rules(*rules, **more):
    return {'schema': 'workorder/0.1', 'artifacts': {'text_rules': [dict(rule) for rule in rules]}, **more}


@pytest.mark.parametrize(
    'rules, choice, off, numbers, left',
    [
        ([], 'hide', [], [12, 13, 20, 21], []),
        ([SONGS], 'hide', [], [12, 21], []),
        ([SONGS], 'leave', [], [12, 21], []),
        ([{'regex': 'x'}, SONGS], 'hide', [], [12, 21], []),  # the rule has another place in the order now
        (
            [{**SONGS, 'pages': [1, 5]}],
            'hide',
            [],
            [12, 13, 20, 21],
            [],
        ),  # changed: apply.py is what tells whether it still hides them
        ([SONGS], 'hide', [0, 1], [21], [12]),
        ([NUM], 'hide', [], None, None),
    ],
)
def test_a_number_that_another_rule_still_hides_leaves_the_group(rules, choice, off, numbers, left):
    adds = shared()
    seen = [0, 3] if SONGS in rules else [0, 1, 2, 3]  # what the page shows with these rules
    wo, bad = added(adds, press(adds[M.KIND][0], choice, seen=seen, **{'except': off}), wo=with_rules(*rules))
    for _again in range(2):  # saved, and checked again when the review is finished
        assert bad == [] and checked(wo, adds) == []
        (entry,) = wo.get(M.KEY) or [None]
        assert (entry and [n['page'] for n in entry['numbers']]) == numbers
        assert (entry and [n['page'] for n in entry.get('left', [])]) == left


def test_hiding_none_of_the_numbers_shown_is_no_choice():
    adds = shared()
    wo, bad = added(
        adds, press(adds[M.KIND][0], seen=[0, 3], **{'except': [0, 3]}), wo=with_rules(SONGS)
    )  # the page sends "leave" then
    assert M.UNKNOWN in str(bad) and M.KEY not in wo


@pytest.mark.parametrize('choice, off', [('hide', []), ('leave', []), ('hide', [0])])
def test_a_choice_never_takes_in_a_number_that_was_not_shown(choice, off):
    """Rules 1 and 2 hide PDF 13 and 20, rule 2 alone PDF 12 and 21. Rule 2 is rejected and the group is decided; then rule 1 is rejected too."""
    adds = shared()
    (group,) = adds[M.KIND]
    wo, bad = added(adds, press(group, choice, seen=[0, 3], **{'except': off}), wo=with_rules(SONGS))
    assert bad == [] and checked(wo, adds) == [] and M.KEY in wo
    wo['artifacts']['text_rules'].clear()
    assert checked(wo, adds) == [M.AGAIN] and M.KEY not in wo  # asked again: nobody chose anything for 13 and 20


def test_a_choice_for_every_number_is_asked_again_when_a_rule_takes_some_back():
    adds = shared()
    (group,) = adds[M.KIND]
    wo, _ = added(adds, press(group, seen=[0, 1, 2, 3]), wo=with_rules())
    assert checked(wo, adds) == [] and len(wo[M.KEY][0]['numbers']) == 4
    wo['artifacts']['text_rules'].append(dict(SONGS))
    assert checked(wo, adds) == [M.AGAIN] and M.KEY not in wo


@pytest.mark.parametrize('seen', [None, [], [4], [-1], [True], ['0'], 'all', {'0': 1}])
def test_a_choice_in_a_shared_group_says_which_numbers_were_shown(seen):
    adds = shared()
    more = {} if seen is None else {'seen': seen}
    wo, bad = added(adds, press(adds[M.KIND][0], **more), wo=with_rules())
    assert M.AGAIN in str(bad) and M.KEY not in wo


def test_a_choice_from_an_edited_pdf_loses_the_numbers_another_rule_hides_too():
    came = {**carried((12, 13, 20, 21)), 'id': 'nr2', 'rule': 0}
    adds = shared(ai={**copy.deepcopy(AI), M.KEY: [came]})
    wo = with_rules(SONGS, page_numbers=[copy.deepcopy(came)])
    for _again in range(2):
        assert checked(wo, adds) == [] and [n['page'] for n in wo[M.KEY][0]['numbers']] == [12, 21]
    wo = with_rules(page_numbers=[copy.deepcopy(came)])
    assert checked(wo, adds) == [] and wo[M.KEY] == [came]


def test_a_log_without_the_rules_takes_them_from_the_order_it_ran():
    ai = with_rules(SONGS, NUM)
    adds = shared(ai=ai, rule_specs=None)
    assert adds[M.KIND][0]['offer']['rule_specs'] == shared()[M.KIND][0]['offer']['rule_specs']


# ------------------------------------------------------------------ an edited PDF
def carried(pages, **more):
    return {
        'id': 'n2',
        'rule': 2,
        'choice': 'hide',
        'numbers': [M.spec(row(p)) for p in pages],
        'by': 'Kim',
        'on': DAY,
        **more,
    }


def test_an_edited_pdf_brings_the_choice_back_and_a_new_one_takes_its_place():
    ai = {**copy.deepcopy(AI), M.KEY: [carried((12, 13, 20, 21))]}
    adds = offers(ai=ai)
    t = adds[M.KIND][0]
    assert t['earlier'] == {'choice': 'hide', 'same': True}
    wo = copy.deepcopy(ai)
    assert not checked(wo, adds) and wo[M.KEY] == ai[M.KEY]  # nobody chose anew: it stands
    wo, _ = added(adds, press(t, 'leave'), wo=copy.deepcopy(ai))
    (it,) = wo[M.KEY]
    assert it['choice'] == 'leave'
    ai[M.KEY] = [carried((12, 13))]
    t = offers(ai=ai)[M.KIND][0]
    assert t['earlier']['same'] is False


def test_an_entry_that_matches_nothing_now_stays_for_the_report():
    ai = {**copy.deepcopy(AI), M.KEY: [carried((40, 41))]}
    adds = {M.KIND: M.addable({}, ai)}
    (t,) = adds[M.KIND]
    assert t['target'] == '0' and 'offer' not in t
    wo = copy.deepcopy(ai)
    assert not checked(wo, adds) and len(wo[M.KEY]) == 1
    assert added(adds, press(t))[1]


# ------------------------------------------------------------------ the record and the report
def test_review_md_lists_the_numbers_and_who_approved_them(tmp_path):
    empty = {
        'part': [],
        'left': [],
        'nothing': [],
        'already': [],
        'visible_in_band': [],
        'outside': [],
        'pages': [1, 30],
    }
    log = {
        'band_rules': [
            {'rule': 1, 'band': 'top', 'hidden': {'4': 1}, **empty},
            {'rule': 2, 'band': 'bottom', 'hidden': {'5': 1}, **empty},
        ],
        'page_numbers': trial([row(12, by='Kim', on=DAY), row(13, by='Kim', on=DAY)], left=[row(20, why=M.CHANGED)]),
    }
    md, rec = report(tmp_path, AI['artifacts']['text_rules'], log)
    assert (
        f'2 additional page numbers hidden, approved by Kim on {DAY}' in md
        and M.CHANGED in md
        and 'PDF 20' in md
        and rec['apply']['page_numbers'] == log['page_numbers']
    )


def test_two_sessions(tmp_path, monkeypatch):
    """Session 1 approves the rule with its numbers: the result hides them. Session 2, by another person, opens with that choice and keeps it. Then the
    rule is rejected: neither its own numbers nor the additional ones are hidden."""
    monkeypatch.setenv('VERAPDF', 'off')
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    inp = str(R / '_intake' / 'intake.pdf')
    shutil.copy(numbered(tmp_path), inp)
    ai = {'schema': 'workorder/0.1', 'source': {'sha256': S.sha_file(inp)}, 'artifacts': {'text_rules': [dict(NUM)]}}

    def result(order, name):
        d = tmp_path / name
        d.mkdir()
        S.save(str(d / 'workorder.json'), order)
        S.save(str(d / 'workorder.ai.json'), ai)
        run('apply.py', inp, d / 'workorder.json', d / 'out.pdf', '--role=intake')
        return json.load(open(d / 'out.pdf.log.json')), [p for p in range(1, 31) if not artifacts(d / 'out.pdf', p)]

    log, read = result(ai, 'first')
    assert not read and log['page_numbers']['tagger']
    run('audit.py', inp, R / '_audit', '--role=intake')
    os.makedirs(R / 'reviews')
    shutil.move(str(R / '_audit'), str(R / 'reviews' / '_audit'))
    dp = str(R / 'reviews' / '_audit' / 'digest.json')
    p = S.P(str(R))
    S.save(p['basis'], S.new_basis(str(R), inp, S.sha_file(inp), dp, ai, 'test'))
    (R / 'b_remediated.pdf').write_bytes(b'old')
    rec = {
        'schema': 'record/0.1',
        'written': '2026-12-20T10:00:00',
        'document': {'file': 'b.pdf', 'output': 'b_remediated.pdf'},
        'intake': {'result': {'pdf': 'intake.pdf'}},
        'workorder': ai,
        'run': {
            'digest_sha256': S.sha_file(dp)[:16],
            'model': 'm',
            'prompt_file': 'workorder_v17.md',
            'prompt_sha256': 'abc',
            'usage': {'cost_usd': 0},
        },
        'cost_total_usd': 0,
        'apply': log,
    }
    S.save(str(R / 'record.json'), rec)
    card = 'artifacts.text_rules:0'
    for n, (who, status) in enumerate((('Kim', 'approved'), ('Another Person', 'approved'), ('Kim', 'rejected')), 1):
        s = S.open_session(str(R), rec, None, say=lambda *a: None)
        data = core.load(p['items'])
        draft = core.load(p['draft'])
        t = data['addable'][M.KIND][0]
        assert (
            [x['page'] for x in t['offer']['numbers']] == [*OPEN]
            and t['target'] == '1'
            and any(it['id'] == card for it in data['items'])
        )
        adds = [press(t)] if n == 1 else draft['additions']
        assert (
            n == 1 or adds[0]['value']['sha'] == t['sha'] and adds[0]['value']['by'] == 'Kim'
        )  # what session 1 approved is what session 2 shows
        dec = {card: {'status': status}}
        wo = core.apply_decisions(ai, data['items'], dec)
        assert core.add_entries(wo, adds, data['addable'], who) == []
        S.save(p['draft'], {**draft, 'reviewer': who, 'decisions': dec, 'additions': adds})
        core.finish(
            p['dir'],
            ai,
            wo,
            who,
            '2026-12-24',
            'page',
            decisions=dec,
            items=data['items'],
            additions=adds,
            gap_default='a test',
        )
        S.finish_session(str(R), S.session(str(R), s['id']), rec)
        order = core.load(os.path.join(p['sessions'], f'{s["id"]}.workorder.json'))
        log, read = result(order, f'after{n}')
        if status == 'approved':
            assert not read and {(x['by'], x['on']) for x in log['page_numbers']['added']} == {('Kim', DAY)}
        else:
            assert (
                read == [5, 6, *OPEN]
                and [x['page'] for x in log['page_numbers']['offered']] == read
                and 'added' not in log['page_numbers']
            )  # offered as a group, nothing hidden
        rec = {**rec, 'apply': log, 'workorder': order}
        S.save(str(R / 'record.json'), rec)


# ------------------------------------------------------------------ the page
def test_the_page_shows_the_numbers_before_the_choice_and_names_nobody():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('const MOREN = ') : page.index('// end of the additional page numbers')]
    for w in (
        'found by a comparison with the',
        'not by the AI',
        'Also hide the ',
        "'Approved, with '",
        'numbers count on from them, at the same place on the page.',
        'the automatic tagging has hidden',
        'already hidden in the original PDF',
        'The page labels stored in the PDF show the same numbers.',
        'No other number.',
        'Additional Page Numbers',
    ):
        assert w in part, w
    assert (
        'Chosen by' not in part
        and 'approved by' not in part.lower()
        and 'further' not in part
        and "(moreValue(t) || 'hide')" in part
        and "'page_numbers'" in page[page.index('const OWN_PLACE') :][:260]
    )
