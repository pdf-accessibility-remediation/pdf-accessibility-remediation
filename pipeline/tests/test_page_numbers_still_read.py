"""#227 (271b part 2, 271r): page numbers that no rule of the AI hides are offered in groups, and only a person hides them. Every book is made up.

python -m pytest tests/test_page_numbers_still_read.py -q
"""

import copy, json, os, sys
import pypdfium2 as pdfium, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import morenumbers as M
from test_band_rules import apply, artifacts  # noqa: E402
from test_page_numbers_added import DAY, NUM, OPEN, numbered, said  # noqa: E402
from test_page_numbers_card import AI, PIPE, added, checked, press, row  # noqa: E402

BARE = {'schema': 'workorder/0.1'}
FIVE = [5, 6, *OPEN]


def log_of(src, tmp_path, monkeypatch, rules=(), **more):
    return apply(tmp_path, src, list(rules), monkeypatch, **more)


def look(pdf):
    return [p.render(scale=0.5).to_numpy().tobytes() for p in pdfium.PdfDocument(str(pdf))]


def offers(log, ai=BARE):
    return {M.KIND: M.addable(log['page_numbers'], ai, {})}


def entries(log, *presses, ai=BARE):
    adds = offers(log, ai)
    wo, bad = added(adds, *[p(adds) for p in presses], wo=copy.deepcopy(ai))
    assert bad == [] and checked(wo, adds) == []
    return wo[M.KEY]


# ------------------------------------------------------------------ the executor
def test_without_a_rule_the_confirmed_numbers_are_offered_and_nothing_changes(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    log, out = log_of(src, tmp_path, monkeypatch)
    rows = log['page_numbers']['offered']
    assert (
        said(log) == {'offered': FIVE}
        and {x['group'] for x in rows} == {'sure'}
        and log['page_numbers']['rules'] == {'sure': {'already': 25, 'labels': False}}
    )
    assert not any(artifacts(out, p) for p in FIVE) and look(out) == look(src)


def test_a_person_hides_a_group_except_one(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    log, _ = log_of(src, tmp_path, monkeypatch)
    es = entries(log, lambda a: press(a[M.KIND][0], **{'except': [1]}))
    assert [
        (e['id'], e['rule'], e['choice'], [n['page'] for n in e['numbers']], [n['page'] for n in e['left']]) for e in es
    ] == [('nsure', 0, 'hide', [5, *OPEN], [6])]
    log, out = log_of(src, tmp_path, monkeypatch, name='after', reviewed_by='Lee', page_numbers=es)
    assert (
        said(log) == {'added': [5, *OPEN], 'offered': [6]}
        and [p for p in FIVE if not artifacts(out, p)] == [6]
        and {x['by'] for x in log['page_numbers']['offered']} == {'Kim'}
        and not log['failed']
    )


def test_numbers_that_nothing_confirms_are_a_group_of_their_own(tmp_path, monkeypatch):
    src = numbered(
        tmp_path, {p: 'P' for p in range(9, 14)} | {p: 'no' for p in range(1, 31) if not 9 <= p < 14}, plus=-8
    )
    log, _ = log_of(src, tmp_path, monkeypatch)
    assert said(log) == {'offered': [9, 10, 11, 12, 13]} and {x['group'] for x in log['page_numbers']['offered']} == {
        'unsure'
    }
    (t,) = offers(log)[M.KIND]
    assert (t['target'], t['offer']['group']) == ('unsure', 'unsure')
    log, out = log_of(
        src,
        tmp_path,
        monkeypatch,
        name='after',
        reviewed_by='Lee',
        page_numbers=entries(log, lambda a: press(a[M.KIND][0])),
    )
    assert said(log) == {'added': [9, 10, 11, 12, 13]} and artifacts(out, 9)


def test_the_numbers_of_a_rejected_rule_are_offered_and_hidden_without_it(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    ai = {**BARE, 'artifacts': {'text_rules': [dict(NUM)]}}
    log, _ = log_of(src, tmp_path, monkeypatch, [NUM])
    adds = offers(log, ai)
    one, back = adds[M.KIND]
    assert (
        one['target'],
        back['target'],
        back['offer']['rejected'],
        [n['page'] for n in back['offer']['numbers']],
    ) == ('1', 'r1', 1, FIVE)
    wo, bad = added(adds, press(back), wo={**BARE, 'artifacts': {'text_rules': []}})
    assert bad == [] and checked(wo, adds) == []
    log, out = log_of(src, tmp_path, monkeypatch, name='after', reviewed_by='Lee', page_numbers=wo[M.KEY])
    assert said(log) == {'added': FIVE} and all(artifacts(out, p) for p in FIVE)
    wo, bad = added(adds, press(back), wo=copy.deepcopy(ai))
    assert (
        bad == [] and checked(wo, adds) == [] and M.KEY not in wo
    )  # the rule wasn't rejected after all: the group is gone


def test_a_rejected_rule_hands_over_the_numbers_that_nothing_confirms_too(tmp_path, monkeypatch):
    """Only the AI's rule hid them, and nothing in the book says that they are page numbers. They are a group with the caution at once, not after the next "Review again"."""
    src = numbered(tmp_path, dict.fromkeys(range(1, 31), 'P'))
    r = dict(NUM, pages=[3, 30])
    ai = {**BARE, 'artifacts': {'text_rules': [r]}}
    log, _ = log_of(src, tmp_path, monkeypatch, [r])
    adds = offers(log, ai)
    back = next(t for t in adds[M.KIND] if t['offer'].get('rejected'))
    assert (back['target'], back['offer']['group'], [n['page'] for n in back['offer']['numbers']]) == (
        'r1u',
        'unsure',
        [*range(3, 31)],
    )
    wo, bad = added(adds, press(back, **{'except': [0]}), wo=copy.deepcopy(BARE))
    assert bad == [] and checked(wo, adds) == [] and wo[M.KEY][0]['id'] == 'nr1u'
    log, out = log_of(src, tmp_path, monkeypatch, name='after', reviewed_by='Lee', page_numbers=wo[M.KEY])
    assert said(log) == {'added': [*range(4, 31)], 'offered': [1, 2, 3]}
    assert (
        log['applied'][f'artifact: "{M.UNPROVEN}"'] == 27
        and f'artifact: "{M.LABEL}"' not in log['applied']
        and all(x['rejected'] for x in log['page_numbers']['added'])
    )
    log, out = log_of(src, tmp_path, monkeypatch, name='none', reviewed_by='Lee')
    assert said(log) == {'offered': [*range(1, 31)]} and not any(
        artifacts(out, p) for p in range(1, 31)
    )  # rejected, and nothing pressed
    wo, _ = added(adds, press(back), wo=copy.deepcopy(ai))
    checked(wo, adds)
    assert M.KEY not in wo  # the rule wasn't rejected after all


def groups_of(log, ai):
    return {
        t['target']: [n['page'] for n in t['offer']['numbers']]
        for t in offers(log, ai)[M.KIND]
        if t['offer'].get('group')
    }


def test_a_number_that_two_rules_name_says_both_rules(tmp_path, monkeypatch):
    """288r2: with one of the two rejected the other still hides it, so its row names both and what they are. It stays in one group, that of the rule that
    hides it (the last), so that it can be offered once both are rejected."""
    src = numbered(tmp_path)
    two = [dict(NUM), dict(NUM, label='numbers again', pages=[6, 6])]
    ai = {**BARE, 'artifacts': {'text_rules': two}}
    log, _ = log_of(src, tmp_path, monkeypatch, two)
    by = {x['page']: x for x in log['page_numbers']['by_rule']}
    assert (by[5]['rule'], by[6]['rule'], by[6]['rules']) == (1, 2, [1, 2]) and 'rules' not in by[5]
    assert log['page_numbers']['rule_specs'] == {
        str(i): {k: r[k] for k in ('regex', 'band', 'pages')} for i, r in enumerate(two, 1)
    }
    assert groups_of(log, ai) == {'r1': [5, *OPEN], 'r2': [6]}
    offer = next(t for t in offers(log, ai)[M.KIND] if t['target'] == 'r2')['offer']
    assert (
        offer['numbers'][0]['rules'] == [1, 2] and offer['rule_specs'] == log['page_numbers']['rule_specs']
    )  # for the review page
    adds = offers(log, ai)
    for left, stands in (
        (two[:1], False),
        (two[1:], False),
        (two, False),
        ([], True),
    ):  # saved with these rules left in the order
        press_ = press(next(t for t in adds[M.KIND] if t['target'] == 'r2'), seen=[0])
        wo, bad = added(adds, press_, wo={**BARE, 'artifacts': {'text_rules': copy.deepcopy(left)}})
        assert bad == [] and checked(wo, adds) == [] and (M.KEY in wo) is stands, left
    for i, r in enumerate(two):  # the other rule hides it
        log, out = log_of(src, tmp_path, monkeypatch, [r], name=f'one{i}', reviewed_by='Lee')
        assert artifacts(out, 6)
    log, out = log_of(src, tmp_path, monkeypatch, name='none', reviewed_by='Lee')
    assert not artifacts(out, 6) and 6 in said(log)['offered']


def test_one_number_that_only_two_rules_together_hide_is_not_lost(tmp_path, monkeypatch):
    src = numbered(tmp_path, {6: 'P'})
    two = [dict(NUM, pages=[6, 6]), dict(NUM, label='numbers again', pages=[6, 6])]
    log, _ = log_of(src, tmp_path, monkeypatch, two)
    assert groups_of(log, {**BARE, 'artifacts': {'text_rules': two}}) == {'r2': [6]}


def test_a_group_of_a_rejected_rule_says_what_confirms_it(tmp_path, monkeypatch):
    """The rule missed no number, so it has no card of its own numbers. Its group still names what was hidden before."""
    src = numbered(tmp_path, {5: 'P', 6: 'P'})
    log, _ = log_of(src, tmp_path, monkeypatch, [NUM])
    (t,) = offers(log, {**BARE, 'artifacts': {'text_rules': [dict(NUM)]}})[M.KIND]
    assert (t['target'], t['offer']['already'], t['offer']['labels']) == ('r1', 28, False)


def test_a_line_kept_readable_is_not_hidden_with_its_group(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    log, _ = log_of(src, tmp_path, monkeypatch, [NUM])
    back = offers(log, {**BARE, 'artifacts': {'text_rules': [dict(NUM)]}})[M.KIND][1]
    n, *_ = ns = [M.spec(x) for x in back['offer']['numbers']]
    group = {'id': 'nr1', 'rule': 0, 'choice': 'hide', 'numbers': ns, 'by': 'Kim', 'on': DAY}
    log, out = log_of(
        src,
        tmp_path,
        monkeypatch,
        name='after',
        reviewed_by='Lee',
        page_numbers=[group],
        keep_lines=[{'id': 'k', 'page': n['page'], 'text': n['text'], 'choice': 'keep', 'by': 'Kim', 'on': DAY}],
    )
    assert (
        not artifacts(out, n['page'])
        and said(log)['added'] == FIVE[1:]
        and [x['why'] for x in log['page_numbers']['left']] == [M.KEPT]
    )  # the report names the real reason


def test_a_number_that_cannot_be_hidden_is_not_offered(tmp_path, monkeypatch):
    log, _ = log_of(numbered(tmp_path, {5: 'P', 6: 'H2', 12: 'P', 13: 'P', 20: 'P'}), tmp_path, monkeypatch)
    assert said(log) == {'offered': [5, *OPEN]}


# ------------------------------------------------------------------ what the page may send
def group(name='sure', rows=None):
    return {M.KIND: M.addable({'offered': [row(p, group=name) | {'rule': 0} for p in (rows or (12, 13, 20))]}, AI, {})}


@pytest.mark.parametrize('out, want', [([0, 1, 2], M.UNKNOWN), ('x', None), ([7], None), ([], None)])
def test_a_request_by_hand(out, want):
    adds = group()
    (t,) = adds[M.KIND]
    wo, bad = added(adds, press(t, **{'except': out}))
    assert (bad[0]['why'] if bad else None) == want or want in str(bad)
    if want is None:
        assert 'left' not in wo[M.KEY][0] and checked(wo, adds) == []


def test_a_number_that_was_not_offered_is_dropped():
    adds = group()
    (t,) = adds[M.KIND]
    wo, _ = added(adds, press(t))
    wo[M.KEY][0]['left'] = [M.spec(row(25))]
    assert checked(wo, adds) == [M.UNKNOWN] and M.KEY not in wo


def test_an_edited_pdf_brings_the_numbers_left_out_along():
    e = {
        'id': 'nsure',
        'rule': 0,
        'choice': 'hide',
        'numbers': [M.spec(row(12)), M.spec(row(20))],
        'left': [M.spec(row(13))],
        'by': 'Kim',
        'on': DAY,
    }
    (kept,), lost = M.carry([e], lambda p: (None, None, 'taken out') if p == 12 else (p - 1, 'text', None))
    assert [n['page'] for n in kept['numbers'] + kept['left']] == [19, 12] and lost == [('taken out', [12], 'hide')]
    (t,) = M.addable({'offered': [row(p, group='sure') | {'rule': 0} for p in (12, 13, 20)]}, {**BARE, M.KEY: [e]})
    assert t['earlier'] == {'choice': 'hide', 'except': [1], 'same': True}


# ------------------------------------------------------------------ the report and the page
def test_the_report_says_who_hid_them_and_where_they_are_offered():
    say = lambda **kw: M.report(kw, lambda p: f'PDF {p}', lambda ps: 'PDF ' + ', '.join(map(str, ps)))
    n = lambda *ps, **more: [row(p, **more) for p in ps]
    assert say(added=n(12, 13, group='sure', by='Kim', on=DAY))[0].startswith(
        f'2 page numbers hidden, approved by Kim on {DAY}: PDF 12, 13. No rule of the AI named them. '
    )
    assert 'Nothing else in the book confirms' in say(added=n(12, group='unsure', by='Kim', on=DAY))[0]
    a, b = say(
        added=n(12, group='sure', by='Kim', on=DAY, rejected=True)
        + n(13, group='unsure', by='Kim', on=DAY, rejected=True)
    )
    assert (
        "PDF 12. The AI's rule for them was rejected. They were found by" in a
        and "PDF 13. The AI's rule for them was rejected. Nothing else in the book confirms" in b
        and 'No rule' not in a + b
    )
    assert say(offered=n(20, group='sure')) == [
        '1 page number still read aloud: offered under "Page Numbers Still Read Aloud" in "Review again", not hidden, on PDF 20.'
    ]


def test_the_page_asks_twice_when_nothing_confirms_the_numbers():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('const PNG = ') : page.index('// end of the page numbers still read aloud')]
    for w in (
        'Page Numbers Still Read Aloud',
        'Nothing in this book confirms that ',
        "'They are page numbers: let screen readers skip them'",
        "'Let screen readers skip ' + these(n)",
        "what === 'hide' && t.offer.group === 'unsure') pnAsk = t.id",
        'Not decided: ',
        'Hidden numbers stay on the page. Only screen readers skip them.',
    ):
        assert w in part, w
    assert 'Chosen by' not in part and 'further' not in part and '<section id="page-numbers"' in page


def test_the_page_keeps_what_was_taken_out_and_gives_each_line_one_choice(tmp_path):
    """The group of a rejected rule: a page taken out of it before "Let screen readers skip these ..." is still out after a reload, and a line kept with "Let screen readers read this line" is out too, also
    when it is kept after its group was hidden. The two lists give the line's height at different sides of it (38 and 28 pt here)."""
    from test_hidden_lines_list import ran  # here, since that file imports this one

    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('const PNG = ') : page.index('const pnList = ')]
    group = {
        'id': 'add:page_numbers:r1',
        'target': 'r1',
        'sha': 'abc',
        'offer': {
            'group': 'sure',
            'rejected': 1,
            'numbers': [{'page': p, 'text': str(p), 'edge': 'bottom', 'at': 28} for p in range(1, 5)],
        },
    }
    lines = [
        {'id': f'l{p}{at}', 'page': p, 'offer': {'text': str(p), 'edge': e, 'at': at}}
        for p in range(1, 5)
        for e, at in (('bottom', 38), ('top', 28))
    ]
    start = """const ADDABLE = %s, state = {decisions: {'artifacts.text_rules:0': {status: 'rejected'}}, additions: [], pn_out: %%s}, made = {}, kept = new Set(%%s);
        const added = t => made[t.id], moreValue = t => (made[t.id] || {value: {}}).value.choice || null, hlChoice = l => kept.has(l.id) ? {choice: 'keep'} : null,
              autoNow = () => new Set();
        const moreSet = (t, choice, out) => { made[t.id] = {value: {choice, except: out}}; };""" % json.dumps(
        {'page_numbers': [group], 'keep_line': lines}
    )
    tail = """const g = PNG[0], said = [pnGoneList(g)]; pnOut(g).add(3); pnHold(); said.push(state.pn_out); moreSet(g, 'hide', pnGoneList(g)); pnHold(); said.push(state.pn_out);
        kept.add('l138'); pnSync(); said.push(made[g.id].value,ADDABLE.keep_line.filter(pnHides).map(l => l.id)); (typeof print === 'undefined' ? console.log : print)(JSON.stringify(said));"""
    go = lambda out, kept=(), tail=tail: json.loads(
        ran(tmp_path, start % (json.dumps(out), json.dumps(list(kept))) + part + tail)[0]
    )
    # another window hid the group, all but its first page, while the third was taken out here: this window then holds both, so its next click hides neither
    draw = page[
        page.index("  for (const k of keys) if (k.startsWith('decision:'))") : page.index(
            '  sName.value = state.session_name || NAME_DEFAULT; sNotes.value = padNotes.value'
        )
    ]
    assert go(
        {},
        (),
        """const g = PNG[0], VTICK = {}, said = [pnGoneList(g)], keys = ['added:' + g.id, 'pnout:r1']; pnOut(g).add(2); pnHold(); made[g.id] = {value: {choice: 'hide', except: [0]}};
        %s said.push(made[g.id].value); (typeof print === 'undefined' ? console.log : print)(JSON.stringify(said));"""
        % draw,
    ) == [[], {'choice': 'hide', 'except': [0, 2]}]
    assert go({'r1': {'sha': 'abc', 'except': [1]}}, ['l338']) == [
        [1, 2],
        {'r1': {'sha': 'abc', 'except': [1, 3]}},
        {},
        {'choice': 'leave', 'except': []},
        [],
    ]  # none is left to hide
    assert go({'r1': {'sha': 'old', 'except': [1]}}) == [
        [],
        {'r1': {'sha': 'abc', 'except': [3]}},
        {},
        {'choice': 'hide', 'except': [0, 3]},
        ['l238', 'l338'],
    ]  # the list has changed since: nothing is taken over


def test_what_was_taken_out_is_kept_with_the_draft_in_its_shape_only():
    assert (
        M.draft({'r1': {'sha': 'abc', 'except': [2, '3', True], 'more': 1}, 'sure': {'sha': 5, 'except': []}, 'x': 7})
        == {'r1': {'sha': 'abc', 'except': [2]}}
        and M.draft(None) == M.draft([1]) == {}
    )
