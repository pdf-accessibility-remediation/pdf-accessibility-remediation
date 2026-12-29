"""#227 (287): what a person chooses for a line that a hiding rule names (lib/keeplines.py): stored with the name and the day of the press, checked
before it is applied, and carried onto an edited PDF with its page. Made-up lines, no book content.

    python -m pytest tests/test_keeplines.py -q
"""

import copy, datetime, json, os, shutil, subprocess
import pytest
from lib import carryover, keeplines as K, workorder_check
from review import core, sessions as S
from test_carryover import BOOK, book_sides
from test_band_rules import artifacts
from test_contents_headings import report
from test_hyphens import run
from test_rule_lists import made

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = [
    {'label': 'page number', 'regex': r'\d+', 'band': 'bottom', 'pages': [1, 7]},
    {'label': 'running head', 'regex': '[A-Z ]+', 'band': 'top', 'pages': [1, 7]},
]
AI = {'artifacts': {'text_rules': RULES}}
ODD = [
    {'page': 5, 'text': '1946', 'edge': 'bottom', 'at': 31.2, 'why': 'number', 'rule': 1, 'as': 'text'},
    {'page': 3, 'text': 'PART II', 'edge': 'top', 'at': 40.0, 'why': 'words', 'rule': 2, 'as': 'heading', 'kept': True},
]
DAY = '2026-12-20'


def lines(odds=ODD, was=None, ai=None):
    return K.addable(K.offers([odds], was), ai=ai)


def pick(adds, text):
    return next(t for t in adds if t['offer']['text'] == text)


def chosen(adds, text, choice, reviewer='Kim', **press):
    """The work order after one choice of the page, by the same way as every addition of a person."""
    wo = copy.deepcopy(AI)
    assert (
        core.add_entries(
            wo,
            [{'kind': K.KIND, 'target': pick(adds, text)['target'], 'value': {'choice': choice, **press}}],
            {K.KIND: adds},
            reviewer,
        )
        == []
    )
    return wo


def checked(wo, adds):
    said = []
    K.check_orders(wo, adds, lambda k, it, why: said.append(why))
    return said


# ------------------------------------------------------------------ the choice, its name and its day
def test_a_choice_holds_the_whole_line_its_place_the_name_and_the_day():
    adds = lines()
    wo = chosen(adds, '1946', 'keep', by='Kim', on=DAY)
    (it,) = wo[K.KEY]
    assert it == {
        'id': pick(adds, '1946')['target'],
        'page': 5,
        'text': '1946',
        'edge': 'bottom',
        'at': 31.2,
        'choice': 'keep',
        'by': 'Kim',
        'on': DAY,
    }
    assert checked(wo, adds) == [] and wo[K.KEY] == [it]
    assert [t['before'] for t in adds] == ['keep', 'hide']  # a label is readable now, the number is hidden


def test_who_finishes_the_review_never_changes_who_chose():
    """266r finding 2, in another part: the name is that of the press. A later session starts with the choice, and another person finishes it."""
    first = chosen(lines(), '1946', 'keep', by='Kim', on=DAY)
    later = lines(was=first)
    t = pick(later, '1946')
    assert t['earlier'] == {'choice': 'keep', 'by': 'Kim', 'on': DAY} and 'stands' not in t
    for press in ({}, {'by': 'Kim', 'on': DAY}):
        assert chosen(later, '1946', 'keep', 'Another Person', **press)[K.KEY][0]['by'] == 'Kim'
    now = chosen(later, '1946', 'hide', 'Another Person')[K.KEY]
    assert [(x['choice'], x['by'], x['on']) for x in now] == [
        ('hide', 'Another Person', datetime.date.today().isoformat())
    ]


def test_a_day_that_is_none_is_the_day_the_review_was_finished():
    for on in ('', 'yesterday', '2999-01-01', None):
        assert chosen(lines(), '1946', 'keep', by='Kim', on=on)[K.KEY][0]['on'] == datetime.date.today().isoformat()


@pytest.mark.parametrize(
    'change,why',
    [
        ({}, None),
        ({'by': ''}, K.NOBODY),
        ({'choice': 'maybe'}, 'an entry whose choice is neither "keep" nor "hide"'),
        ({'text': '1947'}, K.UNKNOWN),
        ({'at': 300}, K.UNKNOWN),
        ({'page': 6}, K.UNKNOWN),
        ({'id': 'x'}, K.UNKNOWN),
    ],
)
def test_only_a_named_choice_about_an_offered_line_holds(change, why):
    adds = lines()
    wo = chosen(adds, '1946', 'keep', by='Kim', on=DAY)
    wo[K.KEY][0].update(change)
    assert checked(wo, adds) == ([why] if why else []) and (K.KEY in wo) == (not why)


def test_a_bad_entry_leaves_the_others():
    adds = lines()
    wo = chosen(adds, '1946', 'keep', by='Kim', on=DAY)
    wo[K.KEY] += [None, dict(wo[K.KEY][0])]
    assert checked(wo, adds) == [K.UNKNOWN, 'the same one twice'] and len(wo[K.KEY]) == 1


# ------------------------------------------------------------------ the AI
def test_the_ai_can_keep_none():
    """An entry of the AI's own reply is dropped and logged, wherever it stands."""
    it = {'page': 5, 'text': '1946', 'choice': 'keep', 'by': 'Kim', 'id': 'x'}
    dg = {
        'source': {'pages': 7},
        'elements': [],
        'figures': [],
        'tables': [],
        'styles': [],
        'lists': [],
        'headings': [],
        'document': {},
        'page_map': [],
    }
    wo = {'schema': 'workorder/0.2', 'keep_lines': [it], 'artifacts': {'text_rules': [], 'keep_lines': [it]}}
    said = workorder_check.check(wo, dg, set(), set())
    assert 'keep_lines' not in wo and 'keep_lines' not in wo['artifacts']
    assert len([x for x in said if 'keep_lines' in str(x)]) == 2


# ------------------------------------------------------------------ the lines a review offers
def test_a_finished_result_names_its_rules_by_the_ais_numbers():
    """The reviewer rejected the AI's rule 1: the finished order's rule 1 is the AI's rule 2, whose card the page shows."""
    done = {'artifacts': {'text_rules': RULES[1:]}}
    rows = [{**ODD[1], 'rule': 1}, {**ODD[0], 'rule': 5}, {**ODD[0], 'page': 6, 'added': True, 'rule': None}]
    assert [x.get('rule') for x in K.renumber(rows, done, AI)] == [2, None, None]


def test_a_choice_whose_line_is_no_longer_named_can_still_be_taken_back():
    was = chosen(lines(), '1946', 'keep', by='Kim', on=DAY)
    (t,) = K.addable(K.offers([[]], was))
    assert (t['page'], t['earlier']['choice']) == (5, 'keep')


def test_a_line_found_a_little_higher_is_the_same_line():
    was = chosen(lines(), '1946', 'keep', by='Kim', on=DAY)
    moved = [{**ODD[0], 'at': 31.9}, {**ODD[0], 'at': 90.0}]
    near, far = sorted(lines(moved, was), key=lambda t: t['offer']['at'])
    assert near['earlier']['by'] == 'Kim' and 'earlier' not in far and near['target'] == was[K.KEY][0]['id']


# ------------------------------------------------------------------ an edited PDF
def kept(page, text='1946', **more):
    x = {'page': page, 'text': text, 'edge': 'bottom', 'at': 31.2}
    return {'id': K.name_of(x), **x, 'choice': 'keep', 'by': 'Kim', 'on': DAY, **more}


def test_an_edited_pdf_brings_the_choice_back_with_its_page(tmp_path):
    b, e = book_sides(tmp_path, ['A new cover'] + BOOK)
    wo, c = carryover.carry({**AI, K.KEY: [kept(5), kept(3, choice='hide')]}, b, e)
    assert (
        [(x['page'], x['choice'], x['by'], x['on']) for x in wo[K.KEY]]
        == [(6, 'keep', 'Kim', DAY), (4, 'hide', 'Kim', DAY)]
        and K.KEY in c['keys']
        and not c['not_carried']
    )
    assert all(x['id'] == K.name_of(x) for x in wo[K.KEY])
    said = []
    K.check_carried(wo, 8, lambda *a: said.append(a))
    assert not said and len(wo[K.KEY]) == 2
    (t,) = [t for t in K.addable(K.offers([[]], wo), ai=wo) if t['page'] == 6]
    assert t['stands'] and t['earlier']['by'] == 'Kim'


def test_a_choice_whose_page_is_gone_is_listed(tmp_path):
    b, e = book_sides(tmp_path, BOOK[:4] + BOOK[5:])
    wo, c = carryover.carry({**AI, K.KEY: [kept(5), kept(3), 'x']}, b, e)
    assert [x['page'] for x in wo[K.KEY]] == [3]
    gone = [x for x in c['not_carried'] if x['key'] == K.KEY]
    assert len(gone) == 2 and gone[0]['page'] == 5 and '1946' in str(gone[0])


def test_a_carried_entry_that_names_no_page_of_the_pdf_or_no_person_is_dropped():
    wo = {K.KEY: [kept(5), kept(50), kept(6, by='')]}
    said = []
    K.check_carried(wo, 7, lambda k, it, why: said.append(why))
    assert [x['page'] for x in wo[K.KEY]] == [5] and said == ['its page is not in this PDF', K.NOBODY]


# ------------------------------------------------------------------ the report
def test_review_md_names_the_lines_and_who_chose(tmp_path):
    empty = {
        'part': [],
        'left': [],
        'nothing': [],
        'already': [],
        'visible_in_band': [],
        'outside': [],
        'pages': [1, 7],
    }
    log = {
        'hidden_odd': [ODD[0] | {'page': 6}, ODD[1]],
        'lines_kept': [
            {**kept(5), 'found': True, 'as': 'text'},
            {**kept(4), 'choice': 'hide', 'found': True},
            {**kept(7), 'choice': 'hide', 'found': True, 'read': True},
            {**kept(2), 'found': False},
        ],
        'band_rules': [
            {'rule': 1, 'band': 'bottom', 'hidden': {}, 'kept': [{'page': 5, 'text': '1946', 'by': 'person'}], **empty},
            {
                'rule': 2,
                'band': 'top',
                'hidden': {'4': 1},
                'kept': [{'page': 3, 'text': 'PART II', 'by': 'label'}],
                **empty,
            },
        ],
    }
    md, rec = report(tmp_path, RULES, log)
    part = md[md.lower().index('hidden from screen readers (artifacts)') :].split('\n### ')[0]
    assert (
        '  - Hid nothing: screen readers read its only line, on PDF 5, because a person chose that (listed below).'
        in part
        and 'Matched nothing' not in part
    )
    assert (
        '  - Screen readers read 1 line on PDF 3, because it is the label of a chapter or part (listed below).' in part
    )
    assert (
        '(counted under "Deferred by the Pipeline")' in part
        and '  - PDF 6 "1946"' in part
        and '  - PDF 3 "PART II"' in part
    )
    assert (
        f'  - PDF 5 "1946", read as text (Kim, {DAY})' in part
        and f'  - PDF 4 "1946" (Kim, {DAY})' in part
        and 'PDF 2 "1946"' not in part
    )
    assert f'  - PDF 7 "1946", but screen readers read it: no hiding rule names it any more (Kim, {DAY})' in part
    assert rec['apply']['lines_kept'] == log['lines_kept'] and rec['apply']['hidden_odd'] == log['hidden_odd']


# ------------------------------------------------------------------ the page
def test_the_page_offers_the_buttons_and_names_who_chose():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    for w in (
        'Let screen readers read this line',
        "'Let screen readers skip ' + hlThis(o)",
        """aria-label="Clear choice: ' + what + '">Clear choice</button>'""",
        'Hidden Lines to Check',
    ):
        assert w in page, w
    assert not [w for w in ('Undo my choice', '>Undo this choice<', '>Clear this choice<') if w in page], (
        'the same words take one choice back, everywhere'
    )
    part = page[page.index('const HIDDENL = ') : page.index('// end of the hidden lines')]
    assert 'needName()' in part and 'localDay()' in part
    assert "'keep_line'" in page[page.index('const OWN_PLACE') :][:260]


def test_the_page_counts_a_line_whose_choice_was_taken_back_as_open():
    """Reviewer F: a choice of an earlier session that was undone counted as made, and a line whose rule is rejected was called hidden."""
    if not shutil.which('node'):
        pytest.skip('needs Node.js')
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('const HIDDENL = ') : page.index('function hlLine(')]
    t = lambda n, **o: {'id': f'l{n}', 'offer': {'text': 'x', 'rule': n}, 'before': 'hide', **o}
    e = {'earlier': {'choice': 'keep', 'by': 'Kim', 'on': DAY}}
    js = (
        'const ADDABLE = {keep_line: %s}, byId = {"artifacts.text_rules:3": {id: "r4"}}, state = {decisions: {r4: {status: "rejected"}}}, esc = x => x, pnHides = () => false, added = t => t.id === "l1" ? {value: e1} : null, e1 = %s;'
        % (json.dumps([t(1, **e), t(2, **e), t(3, **e, stands=True), t(4), t(5)]), json.dumps(e['earlier']))
    )
    out = subprocess.run(
        ['node', '-e', js + part + 'console.log(JSON.stringify([hlLeft(), HIDDENL.map(hlStatus)]))'],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    left, said = json.loads(out)
    assert (
        left == 2
        and [x.split('.')[0] for x in said]
        == ['Screen readers ' + ('read' if r else 'skip') + ' this line' for r in (1, 0, 1, 1, 0)]
        and not any('Not decided yet' in x for x in said)
    )


def test_a_choice_is_carried_into_every_later_result(tmp_path, monkeypatch):
    """Session 1 keeps the odd number and hides a chapter's label again. The result does both, session 2 opens with both, and the result of
    session 2, where another person changed nothing, does both too, with the first person's name."""
    monkeypatch.setenv('VERAPDF', 'off')
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    inp = str(R / '_intake' / 'intake.pdf')
    tops = [f'The Old Town {20 + p}' for p in range(1, 13)]
    tops[5], tops[8] = 'Chapter 10', '1946'
    shutil.copy(made(tmp_path, tops, 750), inp)
    rule = {
        'label': 'running head',
        'regex': r'(?i:the old town|chapter)( \d+)?|\d+',
        'band': 'top',
        'type': 'Pagination',
        'subtype': 'Header',
        'pages': [1, 12],
    }
    ai = {'schema': 'workorder/0.1', 'source': {'sha256': S.sha_file(inp)}, 'artifacts': {'text_rules': [rule]}}

    def result(order, name):
        d = tmp_path / name
        d.mkdir()
        S.save(str(d / 'workorder.json'), order)
        S.save(str(d / 'workorder.ai.json'), ai)
        run('apply.py', inp, d / 'workorder.json', d / 'out.pdf', '--role=intake')
        return json.load(open(d / 'out.pdf.log.json')), [p for p in (6, 9, 10) if artifacts(d / 'out.pdf', p)]

    log, hid = result(ai, 'first')
    assert hid == [9, 10]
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
    for n, who in enumerate(('Kim', 'Another Person'), 1):
        s = S.open_session(str(R), rec, None, say=lambda *a: None)
        data = core.load(p['items'])
        draft = core.load(p['draft'])
        at = {t['offer']['text']: t for t in data['addable'][K.KIND]}
        every, at = at, {t: x for t, x in at.items() if x['offer'].get('why')}
        assert (
            set(at) == {'Chapter 10', '1946'} and len(every) == 12
        )  # and every other hidden line, for the rule's list (296)
        if n == 1:
            assert not draft['additions']
            adds = [
                {'kind': K.KIND, 'target': at[t]['target'], 'value': {'choice': c, 'by': who, 'on': DAY}}
                for t, c in (('1946', 'keep'), ('Chapter 10', 'hide'))
            ]
        else:
            adds = draft['additions']
            assert {a['target'] for a in adds} == {t['target'] for t in at.values()} and all(
                t['earlier']['by'] == 'Kim' for t in at.values()
            )
        wo = core.apply_decisions(ai, data['items'], {})
        assert core.add_entries(wo, adds, data['addable'], who) == []
        assert sorted((x['text'], x['choice'], x['by'], x['on']) for x in wo[K.KEY]) == [
            ('1946', 'keep', 'Kim', DAY),
            ('Chapter 10', 'hide', 'Kim', DAY),
        ]
        S.save(p['draft'], {**draft, 'reviewer': who, 'additions': adds})
        core.finish(
            p['dir'],
            ai,
            wo,
            who,
            '2026-12-24',
            'page',
            decisions={},
            items=data['items'],
            additions=adds,
            gap_default='a test',
        )
        s = S.finish_session(str(R), S.session(str(R), s['id']), rec)
        order = core.load(os.path.join(p['sessions'], f'{s["id"]}.workorder.json'))
        log, hid = result(order, f'after{n}')
        assert hid == [6, 10] and not log.get('hidden_odd')
        rec = {**rec, 'apply': log, 'workorder': order}
        S.save(str(R / 'record.json'), rec)
