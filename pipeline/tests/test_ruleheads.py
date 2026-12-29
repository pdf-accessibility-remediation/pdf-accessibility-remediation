"""#227 (259): headings that a rule added or changed after the AI's decisions (lib/ruleheads.py). They are listed under "Deferred", "Review again"
shows them, and a person's choice is written into the next result and carried on from there. Made-up books: those of test_contents_headings.py
(two chapter titles tagged as paragraphs) and test_missed_h1.py (a chapter heading left as a second title)."""

import collections, copy, json, os, shutil

import pdfplumber
import pikepdf
import pytest

import test_contents_headings as tc
import test_missed_h1 as tm
from lib import glance, plainwhy, headlist, ruleheads
from review import core, sessions as S
from test_contents_lines import doc, walk
from test_hyphens import run

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = 'Test Reviewer'
ROAD, WELL = 'The Stone Road', 'The Deep Well'


def offered(log, was=None):
    return {t['offer']['text']: t for t in ruleheads.addable(ruleheads.offers(log, was))}


def chosen(log, want, reviewer=NAME, was=None):
    """The work order's part for {title: type}, made as the review page's choices are."""
    wo, adds = {}, {ruleheads.KIND: list(offered(log, was).values())}
    at = offered(log, was)
    assert (
        core.add_entries(
            wo,
            [{'kind': ruleheads.KIND, 'target': at[t]['target'], 'value': v} for t, v in want.items()],
            adds,
            reviewer,
        )
        == []
    )
    return wo['rule_headings']


def levels(pdf, *texts):
    """{title: its tag} of the open result: a title is the only text of its tag in these books."""
    words, out = collections.defaultdict(str), {}
    with pdfplumber.open(pdf.filename) as pl:
        for p in pl.pages:
            for c in p.chars:
                words[p.page_number, c.get('mcid')] += c['text']
    nr = {pg.objgen: i for i, pg in enumerate(pdf.pages, 1)}
    for e in walk(doc(pdf)):
        k = e.get('/K')
        page = nr.get(e.Pg.objgen) if '/Pg' in e else None
        for m in (
            [k] if isinstance(k, int) else [x for x in k if isinstance(x, int)] if isinstance(k, pikepdf.Array) else []
        ):
            if words[page, int(m)].strip() in texts:
                out[words[page, int(m)].strip()] = str(e.S)[1:]
    return out


# ------------------------------------------------------------------ the executor
def test_a_choice_of_each_kind_is_written_and_leaves_the_open_list(tmp_path):
    one, two = tmp_path / 'one', tmp_path / 'two'
    one.mkdir()
    two.mkdir()
    n1, log, pdf = tc.case(one)
    assert levels(pdf, ROAD, WELL) == {ROAD: 'H2', WELL: 'H2'}
    pdf.close()
    n2, log2, pdf = tc.case(
        two, wo=lambda at: {'rule_headings': chosen(log, {ROAD: 'P', WELL: 'H3'})}, ai=lambda at: {}
    )
    with pdf:
        assert levels(pdf, ROAD, WELL) == {ROAD: 'P', WELL: 'H3'} and (n2['H2'], n2['H3']) == (n1['H2'] - 2, 1)
        with pdf.open_outline() as o:
            assert ROAD not in str([c.title for c in o.root[0].children])  # the bookmarks follow the choice
    assert log2['contents_heads']['made'] == [] and log2['rule_headings']['left'] == []
    assert [(x['text'], x['was'], x['to'], x['by']) for x in log2['rule_headings']['done']] == [
        (ROAD, 'H2', 'P', NAME),
        (WELL, 'H2', 'H3', NAME),
    ]
    assert log2['applied']["heading: a rule's heading decided by a person"] == 2


def test_the_other_headings_stay_as_the_rule_made_them(tmp_path):
    one, two = tmp_path / 'one', tmp_path / 'two'
    one.mkdir()
    two.mkdir()
    _, log, pdf = tc.case(one)
    pdf.close()
    _, log2, pdf = tc.case(two, wo=lambda at: {'rule_headings': chosen(log, {ROAD: 'H2'})}, ai=lambda at: {})
    with pdf:
        assert levels(pdf, ROAD, WELL) == {ROAD: 'H2', WELL: 'H2'}
    assert tc.made(log2) == {WELL: 'H2'} and [ruleheads.became(x) for x in log2['rule_headings']['done']] == [
        'stays H2'
    ]


def test_a_level_set_by_the_other_step(tmp_path):
    """A second title that the rule gave the level of its kind: confirmed, changed, and made ordinary text."""
    text = tm.HEADS[-1][0]
    kinds = {t: 'H2' for t, _ in tm.HEADS[:-1]}
    log = None  # the first round's, which the later rounds choose from
    for i, (v, counts) in enumerate(((None, [1, 3, 0]), ('H2', [1, 3, 0]), ('H3', [1, 2, 1]), ('P', [1, 2, 0]))):
        d = tmp_path / str(i)
        d.mkdir()
        wo = None
        if v:
            wo = {'rule_headings': chosen(log, {text: v})}
        got, said, _ = tm.case(d, retype=kinds, ai=kinds, wo=wo)
        now = json.load(open(d / 'out.pdf.log.json'))
        assert got == counts and said == ({} if v else {text: 'H2'}), v
        if v:
            assert [(x['text'], x['to']) for x in now['rule_headings']['done']] == [(text, v)]
        else:
            log = now
            assert offered(log)[text]['offer']['step'] == 'missed_h1'


def test_a_choice_whose_heading_the_rule_no_longer_touches_changes_nothing(tmp_path):
    one, two = tmp_path / 'one', tmp_path / 'two'
    one.mkdir()
    two.mkdir()
    _, log, pdf = tc.case(one)
    pdf.close()
    spec = chosen(log, {ROAD: 'H4'})
    _, log2, pdf = tc.case(
        two, heads=('H2', 'H2', 'H2', 'H2', 'P'), wo=lambda at: {'rule_headings': spec}, ai=lambda at: {}
    )
    with pdf:
        assert levels(pdf, ROAD) == {ROAD: 'H2'}
    (left,) = log2['rule_headings']['left']
    assert left['why'] == ruleheads.GONE and log2['rule_headings']['done'] == []
    assert any(ruleheads.GONE in str(x) for x in log2['rejected'])


def test_a_book_without_such_a_heading_has_no_row_and_no_part(tmp_path):
    _, log, pdf = tc.case(tmp_path, heads=('H2',) * 5)
    pdf.close()
    assert ruleheads.rows(log) == [] and ruleheads.addable(ruleheads.offers(log)) == [] and 'rule_headings' not in log


# ------------------------------------------------------------------ what names a heading
HEADS = {
    'contents_heads': {
        'made': [
            {'page': 3, 'text': 'A', 'to': 'H2'},
            {'page': 3, 'text': 'A', 'to': 'H2'},
            {'page': 9, 'text': 'B', 'to': 'H3'},
        ],
        'level': [{'page': 5, 'text': 'C'}],
        'already': 0,
        'offset': 2,
    }
}


def test_a_result_from_before_this_build_is_read_too():
    """Its log names no tag: page, text and place find the heading, two alike included."""
    rs = ruleheads.rows(HEADS)
    assert [(r['page'], r['text'], r['at'], r['now']) for r in rs] == [
        (3, 'A', 0, 'H2'),
        (3, 'A', 1, 'H2'),
        (5, 'C', 0, 'P'),
        (9, 'B', 0, 'H3'),
    ]
    assert len({r['id'] for r in rs}) == 4
    spec = [
        {**{k: r[k] for k in ruleheads.SPEC if k in r}, 'type': 'H4', 'by': NAME, 'on': '2026-12-24'} for r in rs[1:3]
    ]
    now = [{'step': 'contents_heads', 'obj': f'{i} 0', 'page': r['page'], 'text': r['text']} for i, r in enumerate(rs)]
    assert ruleheads.match(now, spec) == {0: 1, 1: 2}
    after = {
        **HEADS,
        'contents_heads': {
            **HEADS['contents_heads'],
            'made': [HEADS['contents_heads']['made'][i] for i in (0, 2)],
            'level': [],
        },
        'rule_headings': {'done': [{**s, 'was': w, 'to': 'H4'} for s, w in zip(spec, ('H2', None))]},
    }
    assert [r['id'] for r in ruleheads.rows(after)] == [r['id'] for r in rs]  # the same headings keep their names
    assert [bool(o.get('earlier')) for o in ruleheads.offers(after, {'rule_headings': spec})] == [
        False,
        True,
        True,
        False,
    ]


def test_two_numbers_that_differ_are_never_the_same_heading():
    row = {'step': 'missed_h1', 'obj': '5 0', 'page': 2, 'text': 'A'}
    assert ruleheads.match([row], [{**row, 'obj': '6 0', 'at': 0}]) == {} and ruleheads.match(
        [row], [{**row, 'at': 0}]
    ) == {0: 0}


# ------------------------------------------------------------------ the check of a reviewed order
@pytest.mark.parametrize(
    'change,why',
    [
        ({}, None),
        ({'type': 'H7'}, 'not a heading level'),
        ({'by': ''}, ruleheads.NOBODY),
        ({'page': 4}, ruleheads.UNKNOWN),
        ({'id': 'x'}, ruleheads.UNKNOWN),
    ],
)
def test_only_a_named_choice_about_an_offered_heading_holds(change, why):
    adds = ruleheads.addable(ruleheads.offers(HEADS))
    (e,) = chosen(HEADS, {'B': 'H2'})
    wo, said = {'rule_headings': [{**e, **change}]}, []
    ruleheads.check_orders(wo, adds, lambda k, it, w: said.append(w))
    assert said == ([why] if why else []) and ('rule_headings' in wo) == (not why)


def test_a_heading_also_decided_on_a_card_keeps_that_decision():
    log = {'missed_h1': [{'obj': '7 0', 'page': 2, 'text': 'A', 'to': 'H2', 'like': 'B'}]}
    wo = {'retype': [{'obj': '7 0', 'type': 'H3'}], 'rule_headings': chosen(log, {'A': 'P'})}
    no = []
    ruleheads.settle(wo, no)
    assert 'rule_headings' not in wo and [x['why'] for x in no] == [ruleheads.ELSEWHERE]


def test_the_ai_can_decide_none():
    from lib import workorder_check

    assert 'rule_headings' in workorder_check.PERSON


# ------------------------------------------------------------------ "Deferred" and review.md
def test_one_row_for_each_step(tmp_path):
    ap = {**HEADS, 'missed_h1': [{'obj': '7 0', 'page': 2, 'text': 'T', 'to': 'H2', 'like': 'B'}]}
    got = [x for x in issues(ap) if x['src'].startswith('rule:')]
    assert [(x['text'], x['pages'], x['topic']) for x in got] == [
        ('Heading levels set by a rule, to check (1)', [2], 'Headings and Contents'),
        (
            'Headings from the contents page to check (4: 3 added, 1 left as ordinary text)',
            [3, 5, 9],
            'Headings and Contents',
        ),
    ]
    assert all('"Review again"' in x['note'] and '"Headings Set by a Rule"' in x['note'] for x in got)
    assert not [
        x
        for x in issues({'contents_heads': {'made': [], 'level': [], 'already': 4, 'offset': 0}, 'missed_h1': []})
        if x['src'].startswith('rule:')
    ]


def issues(ap):
    rec = {
        'schema': 'record/0.1',
        'document': {'file': 'b.pdf', 'pages': 20},
        'workorder': {},
        'apply': {'applied': {}, 'rejected': [], 'failed': [], 'deferred': [], **ap},
        'verify': {},
        'verapdf': {},
    }
    return glance.glance(rec, '')['issues']


@pytest.mark.parametrize(
    'n,left,words',
    [
        (1, 0, ['this title', 'A rule did.']),
        (0, 1, ['Its level could not be told, so it is still ordinary text.']),
        (0, 2, ['The levels could not be told, so they are']),
        (3, 1, ['A rule did for 3. The other level could not be told, so it is']),
    ],
)
def test_the_words_of_the_row(n, left, words):
    t, note = plainwhy.rule_heads('contents_heads', n, left)
    assert all(w in note for w in words), note
    assert 'by rule' not in t and ' we ' not in note


def test_review_md_names_who_decided(tmp_path):
    d = {
        'id': 'a',
        'step': 'contents_heads',
        'page': 1,
        'text': ROAD,
        'at': 0,
        'by': NAME,
        'on': '2026-12-24',
        'was': 'H2',
    }
    md, rec = tc.report(
        tmp_path,
        [],
        {
            'contents_heads': {'made': [], 'already': 3, 'level': [], 'offset': 10},
            'rule_headings': {
                'done': [{**d, 'to': 'P'}, {**d, 'text': WELL, 'page': 2, 'to': 'H2'}],
                'left': [{**d, 'text': 'Boats', 'page': 2, 'why': ruleheads.GONE}],
            },
        },
    )
    part = md[md.index('Headings Added from the Contents Page (0 to check)') :].split('\n### ')[0]
    assert (
        f'- PDF 1: "{ROAD}" not a heading ({NAME}, 2026-12-24)' in part
        and f'- PDF 2: "{WELL}" stays H2 ({NAME}, 2026-12-24)' in part
    )
    assert (
        f'- PDF 2: "Boats": {ruleheads.GONE}' in part
        and 'for a person to check' not in part
        and len(rec['apply']['rule_headings']['done']) == 2
    )


# ------------------------------------------------------------------ "Review again", from result to result
def test_a_choice_is_carried_into_every_later_result(tmp_path, monkeypatch):
    """The first result is one from before this build (its log names no tag). Session 1 decides one heading of two. The result has it, session 2 opens
    with it, and the result of session 2, where nothing was changed, has it too, with the same name and day."""
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    one = tmp_path / 'one'
    one.mkdir()
    _, log, pdf = tc.case(one)
    pdf.close()
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    inp = str(R / '_intake' / 'intake.pdf')
    shutil.copy(one / 'b.pdf', inp)
    run('audit.py', inp, R / '_audit', '--role=intake')
    dg = core.load(str(R / '_audit' / 'digest.json'))
    ai = {'schema': 'workorder/0.1', 'source': {'sha256': S.sha_file(inp)}, **tc.TOC}
    os.makedirs(R / 'reviews')
    shutil.move(str(R / '_audit'), str(R / 'reviews' / '_audit'))
    dp = str(R / 'reviews' / '_audit' / 'digest.json')
    assert dg
    p = S.P(str(R))
    S.save(p['basis'], S.new_basis(str(R), inp, S.sha_file(inp), dp, ai, 'test'))
    (R / 'b_remediated.pdf').write_bytes(b'old')
    for k in ('made', 'level'):
        log['contents_heads'][k] = [{q: v for q, v in x.items() if q != 'obj'} for x in log['contents_heads'][k]]
    del log[headlist.KEY]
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
    days = []
    for n in (1, 2):
        s = S.open_session(str(R), rec, None, say=lambda *a: None)
        data = core.load(p['items'])
        draft = core.load(p['draft'])
        at = {t['offer']['text']: t for t in data['addable'][ruleheads.KIND]}
        assert set(at) == {ROAD, WELL} and data['add_kinds'][ruleheads.KIND]
        if n == 1:
            assert not draft['additions'] and 'earlier' not in at[ROAD]
            adds = [{'kind': ruleheads.KIND, 'target': at[ROAD]['target'], 'value': 'H3'}]
        else:
            adds = draft['additions']
            assert (
                [a['value'] for a in adds] == ['H3']
                and at[ROAD]['earlier']['by'] == NAME
                and at[ROAD]['target'] == adds[0]['target']
                and 'earlier' not in at[WELL]
            )
        lv = os.path.join(p['dir'], headlist.FILE)
        assert (
            os.path.isfile(lv) == bool(data.get('heading_levels')) == (n == 2)
        )  # the list comes with this build's results
        who = NAME if n == 1 else 'Another Person'
        wo = core.apply_decisions(ai, data['items'], {})
        assert core.add_entries(wo, adds, data['addable'], who) == []
        days.append((wo['rule_headings'][0]['by'], wo['rule_headings'][0]['on']))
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
        order = os.path.join(p['sessions'], f'{s["id"]}.workorder.json')
        d = tmp_path / f'after{n}'
        d.mkdir()
        shutil.copy(order, d / 'workorder.json')
        S.save(str(d / 'workorder.ai.json'), ai)
        run('apply.py', inp, d / 'workorder.json', d / 'out.pdf', '--role=intake')
        log = json.load(open(d / 'out.pdf.log.json'))
        with pikepdf.open(d / 'out.pdf') as pdf:
            assert levels(pdf, ROAD, WELL) == {ROAD: 'H3', WELL: 'H2'}
        rec = {**rec, 'apply': copy.deepcopy(log), 'workorder': core.load(order)}
        S.save(str(R / 'record.json'), rec)
    assert days[0] == days[1] and days[0][0] == NAME


def test_the_page_offers_only_the_choices_that_matter():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('const RULEH = ') : page.index('// #227: lines that a hiding rule names')]
    for w in (
        'Headings Set by a Rule',
        '>Not a heading<',
        '>Use this level<',
        'clearBtn(',
        'id="rhLive"',
        "getElementById('rhLive').textContent",
        'aria-describedby="said-',
    ):
        assert w in part, w
    assert (
        'role="status"' not in part and '"><h4>“' in part
    )  # one place that is read out, and each heading under its page
    assert 'needName()' in part and "'rule_heading'" in page[page.index('const OWN_PLACE') :][:200]


def test_the_status_of_a_choice_names_no_person():
    """Who chose stays in the record and in review.md; the page says what was chosen, for a rule's heading and for a hidden line."""
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    for f, said in (
        ('rhStatus', ("'Choice from a previous session: '", "'not a heading.'", "'a heading at level '")),
        ('hlStatus', ('hlReads(t)', 'hlSkips(t)', 'This was chosen in the review this edited PDF came from.')),
    ):
        code = page[page.index(f'function {f}(') :].split('\n}\n')[0]
        assert (
            all(w in code for w in said) and 'hosen by' not in code and '.by)' not in code.replace('=== e.by)', '')
        ), f


def test_who_chose_is_read_from_the_result_when_the_order_is_lost():
    d = {
        'id': 'p9-x',
        'step': 'contents_heads',
        'page': 9,
        'text': 'Z',
        'at': 0,
        'was': 'H2',
        'to': 'P',
        'by': 'Pat',
        'on': '2026-12-20',
    }
    ap = {'contents_heads': {'made': [], 'level': []}, 'rule_headings': {'done': [d]}}
    wo = {}
    (t,) = ruleheads.addable(ruleheads.offers(ap, ruleheads.order_of(ap)))
    assert t['earlier'] == {'type': 'P', 'by': 'Pat', 'on': '2026-12-20'}
    ruleheads.add(wo, t, 'P', 'Lee')
    assert wo['rule_headings'][0]['by'] == 'Pat' and ruleheads.order_of({}) == {'rule_headings': []}
    code = open(os.path.join(PIPE, 'review', 'sessions.py'), encoding='utf-8').read()
    assert "was = order or ( ruleheads.order_of(rec.get('apply'))" in ' '.join(code.split())
