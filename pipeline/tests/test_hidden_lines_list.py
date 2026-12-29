"""#227 (296): every line that a hiding rule hides stands on the rule's card, and a person can keep any single one readable, also one that nothing names
as odd. The list needs no choice. Made-up pages, no book content.

    python -m pytest tests/test_hidden_lines_list.py -q
"""

import copy, hashlib, inspect, json, os, re, subprocess
import pikepdf, pytest
from lib import keeplines as K, morenumbers as M, ruleowners
from review import core
from test_band_rules import BODY, apply, artifacts, book
from test_band_whole_lines import report
from test_dates import js_file_cmd
from test_page_numbers_still_read import row
from test_oddlines import EVERY, NUM, TOWN as SOME, numbers, odd, tags
from test_review_draft import FINISH, call, start
from test_rule_lists import made
from test_synthetic import figure_pdf, run

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'review', 'page.html')
HEADS = [f'The Old Town {20 + p}' for p in range(1, 13)]
TOWN = dict(SOME, pages=[1, 12])
AI = {'artifacts': {'text_rules': [TOWN]}}


def hidden(log):
    return [(x['page'], x['text'], x['card']) for x in log['hidden_lines']]


def offered(log, was=None, ai=None):
    return K.addable(K.offers([log.get('hidden_odd')], was, log['hidden_lines']), ai=ai)


def on(adds, page):
    return next(t for t in adds if t['page'] == page)


def press(t, choice='keep', **who):
    return {'kind': K.KIND, 'target': t['target'], 'value': {'choice': choice, **who}}


def chosen(adds, *presses, reviewer='Kim'):
    wo = copy.deepcopy(AI)
    assert core.add_entries(wo, list(presses), {K.KIND: adds}, reviewer) == []
    said = []
    K.check_orders(wo, adds, lambda k, it, why: said.append(why))
    assert said == []
    return wo


# ------------------------------------------------------------------ what the trial run lists
def test_a_title_with_exactly_the_heads_words_place_and_size_can_be_kept(tmp_path, monkeypatch):
    """Nothing names it, so until now only rejecting the whole rule reached it."""
    src = made(tmp_path, HEADS, 750, kinds={6: 'H2'})
    log, out = apply(tmp_path, src, [TOWN], monkeypatch, role='intake')
    assert odd(log) == [] and artifacts(out, 6) == 1 and hidden(log) == [(p, HEADS[p - 1], 1) for p in range(1, 13)]
    t = on(offered(log), 6)
    assert t['offer']['as'] == 'heading' and 'why' not in t['offer']
    log, out = apply(
        tmp_path, src, [TOWN], monkeypatch, 'kept', role='intake', keep_lines=chosen(offered(log), press(t))[K.KEY]
    )
    assert [p for p in range(1, 13) if artifacts(out, p)] == [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12] and tags(out, 6)[
        0
    ] == 'H2'
    assert hidden(log)[5] == (
        6,
        HEADS[5],
        1,
    )  # it stays on the list with its rule, so an edited PDF still shows it there


def test_two_alike_lines_on_one_page_are_two_rows(tmp_path, monkeypatch):
    tops = list(HEADS)
    tops[5] = [(HEADS[5], 72, 0, None), (HEADS[5], 72, -20, None)]
    src = made(tmp_path, tops, 750)
    log, _ = apply(tmp_path, src, [TOWN], monkeypatch)
    two = [t for t in offered(log) if t['page'] == 6]
    assert len(two) == 2 and len({t['target'] for t in two}) == 2
    log, out = apply(tmp_path, src, [TOWN], monkeypatch, 'kept', keep_lines=chosen(two, press(two[1]))[K.KEY])
    assert artifacts(out, 6) == 1 and log['lines_kept'][0]['at'] == two[1]['offer']['at']


def test_a_number_and_a_line_of_another_rule_stand_on_their_own_cards(tmp_path, monkeypatch):
    src = book(
        str(tmp_path / 's.pdf'),
        [[(0, HEADS[p - 1], 290, 750, None), (1, str(20 + p), 290, 30, None), BODY] for p in range(1, 13)],
        [('P', p, [i]) for p in range(1, 13) for i in (0, 1, 9)],
    )
    log, _ = apply(tmp_path, src, [TOWN, dict(NUM, regex=r'\d+', band='bottom', pages=[1, 12])], monkeypatch)
    assert [sum(x[2] == n for x in hidden(log)) for n in (1, 2)] == [12, 12] and {
        x['as'] for x in log['hidden_lines'] if x['card'] == 2
    } == {'text'}


def test_a_line_that_is_not_fully_tagged_is_listed_and_cannot_be_kept(tmp_path, monkeypatch):
    six = [(0, HEADS[5], 200, 750, None), (None, 'Other words', 400, 750, None)]
    src = book(
        str(tmp_path / 's.pdf'),
        [(six if p == 6 else [(0, t, 200, 750, None)]) + [BODY] for p, t in enumerate(HEADS, 1)],
        [('P', p, [i]) for p in range(1, 13) for i in (0, 9)],
    )
    log, out = apply(tmp_path, src, [dict(TOWN, band='any')], monkeypatch)
    t = on(offered(log), 6)
    assert (
        artifacts(out, 6) == 1
        and t['offer']['untagged']
        and (t['offer']['part'], t['offer']['text']) == (HEADS[5], HEADS[5] + ' Other words')
    )
    wo = copy.deepcopy(AI)
    assert (
        K.UNTAGGED in str(core.add_entries(wo, [press(t)], {K.KIND: offered(log)}, 'Kim'))
        and K.KEY not in wo
        and K.UNTAGGED in core.FIX
    )
    wo[K.KEY] = [{**{k: t['offer'][k] for k in K.SPEC}, 'choice': 'keep', 'by': 'Kim', 'on': '2026-12-20'}]
    said = []
    K.check_orders(wo, offered(log), lambda k, it, why: said.append(why))
    assert said == [K.UNKNOWN] and K.KEY not in wo


def test_a_rule_that_hides_nothing_and_a_line_no_rule_hides_have_no_row(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN, dict(TOWN, regex='Nothing Here')], monkeypatch)
    assert {x[2] for x in hidden(log)} == {1} and len(hidden(log)) == 12


def test_a_head_the_pipeline_hid_stands_with_the_rule_of_the_same_head(tmp_path, monkeypatch):
    """missing_heads(): a page the rule doesn't name. The rule's card still shows the line, and says so."""
    n = 30
    tops = [f'The Old Town {20 + p}' for p in range(1, n + 1)]
    src = made(tmp_path, tops, 750)
    rule = dict(TOWN, pages=[1, 14, 16, n])
    log, out = apply(tmp_path, src, [dict(NUM, regex=r'\d+', band='bottom', pages=[1, n]), rule], monkeypatch)
    if not artifacts(out, 15):
        pytest.skip('the pipeline added none here')
    (x,) = [x for x in log['hidden_lines'] if x['page'] == 15]
    assert x['card'] == 2 and x['added']


@pytest.mark.parametrize('role', [None, 'handedit'])
def test_a_kept_head_on_a_page_the_rule_does_not_name_stays_on_its_card(tmp_path, monkeypatch, role):
    """296r: the same page, after a person kept the line readable. It is listed as the pipeline's, and nothing else changes."""
    n = 30
    src = made(tmp_path, [f'The Old Town {20 + p}' for p in range(1, n + 1)], 750)
    rules = [dict(NUM, regex=r'\d+', band='bottom', pages=[1, n]), dict(TOWN, pages=[1, 14, 16, n])]
    log, out = apply(tmp_path, src, rules, monkeypatch)
    assert artifacts(out, 15) == 1
    keep = chosen(offered(log), press(on(offered(log), 15)))[K.KEY]
    if role:
        _, src = apply(
            tmp_path, src, rules, monkeypatch, 'first', keep_lines=keep
        )  # the edited copy of the result: every other head is hidden in it already
    log, out = apply(tmp_path, src, rules, monkeypatch, 'kept', role=role, keep_lines=keep)
    (x,) = [x for x in log['hidden_lines'] if x['page'] == 15]
    assert (x['card'], x['added'], artifacts(out, 15), artifacts(out, 14)) == (2, True, 0, 1) and log['lines_kept'][0][
        'found'
    ]


@pytest.mark.parametrize('pages', [(1, 14), (1, 30)], ids=['a page neither rule names', 'both rules name the page'])
def test_a_kept_head_that_two_rules_fit_gets_no_card_in_an_edited_copy(tmp_path, monkeypatch, pages):
    """Nothing says whose line it is. The person's choice still stands, by itself, and the line is still read. In the PDF the rules were written for,
    the line stays on the card where it stood while it was hidden."""
    n = 30
    src = made(tmp_path, [f'The Old Town {20 + p}' for p in range(1, n + 1)], 750)
    rules = [dict(TOWN, pages=list(pages)), dict(TOWN, label='the same again', pages=list(pages))]
    log, out = apply(tmp_path, src, rules, monkeypatch)
    keep = chosen(offered(log), press(on(offered(log), 15)))[K.KEY]
    first, copy_ = apply(tmp_path, src, rules, monkeypatch, 'first', keep_lines=keep)
    assert [x['card'] for y in (log, first) for x in y['hidden_lines'] if x['page'] == 15] == [2, 2]
    log, out = apply(tmp_path, copy_, rules, monkeypatch, 'kept', role='handedit', keep_lines=keep)
    assert (
        [x for x in log['hidden_lines'] if x['page'] == 15] == []
        and artifacts(out, 15) == 0
        and log['lines_kept'][0]['found']
    )
    t = on(offered(log, {'keep_lines': keep}), 15)
    assert (t['earlier']['choice'], t['earlier']['by'], 'card' in t['offer']) == ('keep', 'Kim', False)


@pytest.mark.parametrize(
    'named, alike, taking, edited, card',
    [
        ([2], [], [], True, 2),
        ([1, 2], [], [], False, 2),
        ([1, 2], [], [], True, None),
        ([], [3], [1, 3], True, 3),
        ([], [1, 3], [3], True, None),
        ([], [], [2], True, 2),
        ([], [], [1, 2], True, None),
        ([], [], [1, 2], False, None),
        ([], [], [], True, None),
    ],
)
def test_the_card_of_a_kept_line(named, alike, taking, edited, card):
    assert ruleowners.card_of_kept(named, alike, taking, edited) == card


# ------------------------------------------------------------------ the choice
def test_a_named_line_is_one_offer_for_both_places(tmp_path, monkeypatch):
    src = made(tmp_path, numbers(p6='1946'))
    rule = dict(NUM, regex=r'\d+', band='bottom', pages=EVERY)
    log, _ = apply(tmp_path, src, [rule], monkeypatch)
    adds = offered(log)
    (t,) = [t for t in adds if t['page'] == 6]
    assert (t['offer']['why'], t['offer']['card'], t['offer']['rule']) == ('number', 1, 1) and len(adds) == 10
    assert [t['page'] for t in adds if t['offer'].get('why')] == [6]


def test_a_second_person_and_an_edited_pdf_start_with_the_choice(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN], monkeypatch)
    wo = chosen(offered(log), press(on(offered(log), 6), by='Kim', on='2026-12-20'))
    later = offered(log, wo)
    t = on(later, 6)
    assert (
        t['earlier'] == {'choice': 'keep', 'by': 'Kim', 'on': '2026-12-20'} and sum('earlier' in x for x in later) == 1
    )
    assert chosen(later, press(t), reviewer='Another Person')[K.KEY] == wo[K.KEY]
    assert K.KEY not in chosen(later)  # taken back: the rule hides the line again
    edited = offered(log, wo, ai=wo)
    assert on(edited, 6)['stands'] and on(edited, 6)['offer']['card'] == 1 and not on(edited, 7).get('stands')


def test_a_choice_that_no_longer_fits_is_listed_as_not_applied(tmp_path, monkeypatch):
    """The rule was rejected, or its pages were changed, after the choice: the line is read, and the choice does no harm. With other pages the pipeline would hide
    the line as the same running head, so it stays on the rule's card (296r). A line that is gone is named."""
    src = made(tmp_path, HEADS, 750)
    log, _ = apply(tmp_path, src, [TOWN], monkeypatch)
    keep = chosen(offered(log), press(on(offered(log), 6)))[K.KEY]
    for i, (rules, hides) in enumerate((([], 0), ([dict(TOWN, pages=[8, 11])], 1))):
        _, out = apply(tmp_path, src, rules, monkeypatch, f'n{i}')
        assert artifacts(out, 6) == hides
        log, out = apply(tmp_path, src, rules, monkeypatch, f'o{i}', keep_lines=keep)
        assert (
            artifacts(out, 6) == 0
            and not log['failed']
            and [x['added'] for x in log.get('hidden_lines') or [] if x['page'] == 6] == [True] * hides
        )
    log, _ = apply(tmp_path, src, [TOWN], monkeypatch, 'gone', keep_lines=[{**keep[0], 'text': 'Other Words'}])
    assert [d['what'] for d in log['deferred']] == ['PDF 6: line chosen to be read by screen readers not found']


def test_only_a_line_of_this_list_can_be_chosen(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN], monkeypatch)
    adds = offered(log)
    wo = chosen(adds, press(on(adds, 6)))
    for change in ({'page': 1}, {'text': 'Body text of the page.'}, {'id': 'x'}):
        one = copy.deepcopy(wo)
        one[K.KEY][0].update(change)
        said = []
        K.check_orders(one, adds, lambda k, it, why: said.append(why))
        assert said == [K.UNKNOWN] and K.KEY not in one


def test_the_trial_run_gives_the_list_to_the_page_and_nothing_to_the_record(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN], monkeypatch)
    assert (
        core.trial_result(log, 1, None)['hidden_lines'] == log['hidden_lines']
        and core.trial_result({}, 1, None)['hidden_lines'] is None
    )
    assert not [d for d in log['deferred'] if 'hidden' in d['what'].lower()]


# ------------------------------------------------------------------ the page
def script():
    return max(
        re.findall(r'<script[^>]*>(.*?)</script[^>]*>', open(PAGE, encoding='utf-8').read(), re.S | re.I), key=len
    )


def ran(tmp_path, code):
    cmd = js_file_cmd(code, tmp_path)
    if not cmd:
        pytest.skip('no JavaScript engine')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout.strip().splitlines()


def test_rare_words_come_first_and_bare_numbers_last(tmp_path):
    s = script()
    a = s.index('const HL_ALL = {}')
    part = s[a : s.index('const hlRows = ')]
    lines = ['The Old Town 21', '7', 'The Old Town 23', 'A Title', 'XI', 'the old town', 'Civil 3', '第一章 5']
    data = [{'page': p, 'offer': {'card': 1, 'text': t, 'edge': 'top'}} for p, t in enumerate(lines, 1)] + [
        {'page': 9, 'offer': {'text': 'not on a list', 'why': 'words'}}
    ]
    out = ran(
        tmp_path,
        f'const ADDABLE = {{keep_line: {json.dumps(data)}}}; {part}; (typeof print === "undefined" ? console.log : print)(HL_ALL[1].map(t => t.page).join(" ") + " " + Object.keys(HL_ALL).length);',
    )
    assert out[-1] == '4 7 8 1 3 6 2 5 1'


def test_the_card_has_the_list_and_its_lines_never_wait_for_a_choice():
    s = script()
    assert "'All Lines This Rule Matches ('" in s and 'All Lines This Rule Hides' not in s
    assert (
        '(ADDABLE.keep_line || []).filter(t => t.offer.why || !t.offer.card)' in s
    )  # what "Hidden Lines to Check" and the count of undecided lines read
    part = s[s.index('const HL_ALL = {}') : s.index('function renderHlAll')]
    assert 'longList(' in part and 'You rejected this rule, so it hides no lines.' in part and 'Chosen by' not in part
    for w in (
        'HL_READ',
        'there is no button for it',
        "Lines whose words don\\'t repeat come ' + (first ? 'next' : 'first')",
    ):
        assert w in part, w
    assert 'undoBtn(' not in part and 'clearBtn(' not in part  # one button, which changes what is so now


RULE = {'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'pages': [1, 9]}]}}
LINES = [
    {'page': p, 'text': t, 'card': 1, 'as': 'text', 'edge': 'top', 'at': 40}
    for p, t in enumerate(('The Old Town', 'A Title', 'The Old Town', 'The Old Town', 'Chapter Name'), 1)
]


def folded(tmp_path, monkeypatch, *presses, listed=True):
    """The row "Hides", the fold's words and its rows, each as (its line, its buttons, its words)."""
    named = {**LINES[4], 'why': 'words', 'rule': 1}
    adds = K.addable(K.offers([[named]], None, [*LINES[:4], named] if listed else None))
    items = core.build_items(RULE, AUDIT, PARTS, FOUND)
    saved = {'reviewer': 'Kim', 'additions': [press(next(t for t in adds if t['page'] == p), c) for p, c in presses]}
    say = '(() => { const it = DATA.items[0]; return [hidesWords(it), hlAll(it), hlRows(it).map(hlRow), card(it), state.additions.length]; })()'
    hides, fold, rows, card, n = drawn(
        tmp_path,
        monkeypatch,
        say=say,
        items=items,
        addable={K.KIND: adds},
        hidden_lines=LINES if listed else None,
        saved=saved,
    )
    return (
        hides,
        fold,
        [
            (re.search('<h5>[^“]*“(.*?)”</h5>', r).group(1), re.findall(r'data-hlact="(\w+)"[^>]*>([^<]*)<', r), r)
            for r in rows
        ],
        card,
    )


def test_every_line_in_the_fold_has_the_one_button_that_changes_it(tmp_path, monkeypatch):
    READ, SKIP = ('keep', 'Let screen readers read this line'), ('hide', 'Let screen readers skip this line')
    hides, fold, rows, card = folded(tmp_path, monkeypatch)
    assert [(t, b) for t, b, _ in rows] == [
        (t, [READ]) for t in ('Chapter Name', 'A Title', 'The Old Town', 'The Old Town', 'The Old Town')
    ]
    assert (
        hides == '5 lines, listed below. The line to check comes first.'
        and 'The line to check comes first, with its reason.' in fold
        and "don't repeat come next" in fold
    )
    assert (
        "The words don't look like a running head" in rows[0][2]
        and not any("don't look like" in r for _, _, r in rows[1:])
        and 'Lines to Check' not in card
    )  # no row of its own on the card
    (tmp_path / 'b').mkdir()
    hides, fold, rows, _ = folded(tmp_path / 'b', monkeypatch, (2, 'keep'), (5, 'hide'))
    assert [b for _, b, _ in rows] == [[READ], [SKIP], [READ], [READ], [READ]]
    assert (
        hides.startswith('4 of the 5 lines that the rule matches. All 5 are listed below. The line to check')
        and 'All Lines This Rule Matches (5)' in fold
    )
    assert 'Screen readers skip 4 of them. They read the other one, because that was your choice.' in fold


def test_the_list_says_why_screen_readers_read_some_of_its_lines(tmp_path, monkeypatch):
    """Patrick (331): "102 of 110" beside "9 lines to check" looked like a mistake. The heading has one number, and the words explain the others."""
    lines = [
        *({**LINES[4], 'page': p, 'text': f'CHAPTER {p}', 'why': 'words', 'rule': 1, 'kept': True} for p in (6, 7)),
        {**LINES[4], 'page': 8, 'text': 'PARTI', 'why': 'words', 'rule': 1},
    ]
    adds = K.addable(K.offers([lines], None, [*LINES[:4], *lines]))
    items = core.build_items(RULE, AUDIT, PARTS, FOUND)

    def said(d, *presses):
        d.mkdir()
        saved = {
            'reviewer': 'Kim',
            'additions': [press(next(t for t in adds if t['page'] == p), c) for p, c in presses],
        }
        return drawn(
            d,
            monkeypatch,
            say='hlTitle(DATA.items[0]) + ": " + hlIntro(DATA.items[0])',
            items=items,
            addable={K.KIND: adds},
            hidden_lines=LINES,
            saved=saved,
        )

    html = said(tmp_path / 'a')
    assert html.startswith(
        'All Lines This Rule Matches (7): Screen readers skip 5 of them. They read the other 2, because these look like labels of chapters or parts. '
    )
    assert (
        'The 3 lines to check come first, each with its reason: 2 that screen readers read, and 1 that they skip.'
        in html
    )
    assert (
        'skip 4 of them. They read the other 3: 2 look like labels of chapters or parts, and 1 was your choice.'
        in said(tmp_path / 'b', (8, 'keep'))
        and '—' not in html
    )
    assert 'Screen readers skip all of them.' in said(tmp_path / 'c', (6, 'hide'), (7, 'hide'))


def test_an_older_run_still_shows_the_lines_to_check_on_the_card(tmp_path, monkeypatch):
    hides, fold, rows, _ = folded(tmp_path, monkeypatch, listed=False)
    assert (
        [t for t, _, _ in rows] == ['Chapter Name']
        and '<summary>Lines to Check (1)</summary>' in fold
        and 'could not be listed for this review' in fold
        and 'listed below' not in hides
    )


def test_a_press_on_the_card_that_puts_a_line_back_is_no_choice(tmp_path):
    """The same press in "Hidden Lines to Check", or on a line named there, records that a person looked at it."""
    s = script()
    a = s.index("const b = e.target.closest('button[data-hlact]')")
    part = s[a : s.index('pnSync();', a)]

    def left(what, *was, section=False, why=False):
        t = {'id': 'l', 'target': 'x', 'before': 'hide', 'offer': {'why': 'words'} if why else {}}
        return ran(
            tmp_path,
            f"""const finished = false, t = {json.dumps(t)}, addById = {{ l: t }}, state = {{ reviewer: 'Kim', additions: {json.dumps([{'choice': c} for c in was])} }}, drop = () => {{ state.additions = []; }},
          hlKept = () => ((state.additions[0] || {{}}).choice || t.before) === 'keep', localDay = () => 'd', needName = () => 0, b0 = {{ dataset: {{ hlact: '{what}' }}, closest: q => q === '#hidden-lines' ? {json.dumps(section)} : q === 'li' ? {{ dataset: {{ aid: 'l' }} }} : {{}} }};
          (e => {{ {part} }})({{ target: {{ closest: () => b0 }} }}); (typeof print === "undefined" ? console.log : print)(JSON.stringify(state.additions.map(a => a.value.choice)));""",
        )[-1]

    assert (
        left('keep') == '["keep"]'
        and left('hide', 'keep') == '[]'
        and left('hide', 'keep', why=True) == '["hide"]'
        and left('hide', section=True) == '["hide"]'
        and left('undo', 'keep', section=True) == '[]'
    )


# ------------------------------------------------------------------ the whole page
# A stand-in for the browser: every element answers every question with another such element, empty text or an empty list, and keeps what the
# script writes into it. So the page's own script runs from its first line to its last, and what it wrote into #cards can be read.
BROWSER = """
const any = own => new Proxy(function () {}, {
  get: (_, k) => k in own ? own[k] : k === Symbol.toPrimitive ? () => '' : k === Symbol.iterator ? () => [][Symbol.iterator]() : k === 'then' ? undefined
    : k === 'length' ? 0 : ['innerHTML', 'textContent', 'value', 'id', 'className'].includes(k) ? '' : ['hidden', 'checked', 'disabled', 'open'].includes(k) ? false
    : k === 'querySelectorAll' ? () => [] : k === 'children' || k === 'childNodes' ? []
    : k === 'closest' ? () => null : ['firstChild', 'parentElement'].includes(k) ? null : (own[k] = any({})),
  set: (_, k, v) => { own[k] = v; return true; }, has: () => true, apply: () => any({}), construct: () => any({}) });
const els = {}, kept = { 'review:view': 'all' };
const put = (k, v) => Object.defineProperty(globalThis, k, { value: v, writable: true, configurable: true });
put('window', any({})); put('location', { hash: '', href: '', search: '' }); put('navigator', any({}));
put('document', any({ getElementById: id => els[id] = els[id] || any({ id, dataset: {} }), createElement: () => any({ dataset: {} }), activeElement: null, body: any({ dataset: {} }) }));
put('localStorage', { getItem: k => kept[k] || null, setItem: () => {}, removeItem: () => {} }); put('sessionStorage', localStorage);
for (const k of ['fetch', 'setTimeout', 'setInterval', 'requestAnimationFrame']) put(k, () => new Promise(() => {}));
for (const k of ['clearTimeout', 'clearInterval', 'addEventListener', 'scrollTo', 'alert']) put(k, () => {});
for (const k of ['IntersectionObserver', 'ResizeObserver', 'MutationObserver']) put(k, function () { return any({}); });
put('CSS', { escape: s => s }); put('getComputedStyle', () => any({})); put('matchMedia', () => any({ matches: false }));
"""

# one entry of every kind an order can hold, and an audit and a reading order that they fit: made up
FULL = {
    'document': {'title': 'A Made-Up Book', 'lang': 'en'},
    'retype': [{'obj': '5 0', 'type': 'H2', 'why': 'x', 'confidence': 0.6}],
    'rolemap': {'Head_A': 'H1'},
    'actual_text': [{'obj': '5 0', 'text': 'A Title'}],
    'merges': [{'style': 'Head_A', 'direction': 'next', 'with': ['H1']}],
    'alt': [{'obj': '9 0', 'alt': 'A box', 'confidence': 0.5}],
    'page_figures': [{'page': 2, 'alt': 'A map'}],
    'tables': [{'obj': '7 0', 'header_rows': 1, 'header_cols': 0}],
    'flatten': [{'obj': '7 0'}],
    'keep_lists': [{'obj': '8 0'}],
    'artifacts': {
        'elements': [{'obj': '9 0', 'label': 'a line'}],
        'text_rules': [TOWN],
        'untagged': [{'where': 'in_figure', 'pages': [1, 3]}],
    },
    'ocr_words': [{'id': 'w1', 'text': 'tbe', 'reads': 'the', 'count': 3}],
    'join': [{'obj': '6 0', 'into': '5 0'}],
    'ocr_places': [
        {'id': 'w2', 'of': 'w1', 'text': 'tbe', 'reads': 'tbe', 'page': 1, 'nth': 1, 'at': [10, 20], 'unread': 'x'}
    ],
    'page_readings': [{'page': 1, 'text': 'Words'}],
    'deferrals': [{'what': 'A table', 'why': 'unclear', 'pages': [2]}],
    'move_section': {'pages': [2, 2], 'before_page': 1, 'why': 'x'},
    'move_to_document_start': ['9 0'],
    'adopt_orphans': [{'label': 'notes', 'pages': [1, 1]}],
    'notes_for_reviewer': 'See PDF p. 2.',
    'captions': {'style': 'Caption'},
    'another_decision': True,
}
AUDIT = {
    'source': {'pages': 3},
    'document': {'title': '', 'lang': ''},
    'headings': [{'obj': '5 0', 'style': 'Head_A', 'level': 'P', 'text': 'A Title', 'page': 1}],
    'styles': [{'style': 'Head_A', 'maps_to': 'P', 'count': 4, 'pages': [1, 3], 'samples': ['A Title']}],
    'figures': [{'obj': '9 0', 'page': 1, 'image': 'figures/9_0.png'}],
    'tables': [{'obj': '7 0', 'page': 2, 'rows': 2, 'cols': 2, 'header_cells': 0, 'first_rows': ['a b', 'c d']}],
    'lists': [{'obj': '8 0', 'page': 2, 'first_items': ['one']}],
    'unowned_content': [{'page': 1, 'orphan_runs': 1, 'runs': [{'kind': 'orphan', 'text': '1. A note'}]}],
}
PARTS = [
    dict(
        id=i,
        parent=None,
        style='Sect',
        first=a,
        last=b,
        depth=1,
        text=i,
        skip=False,
        group=True,
        top=True,
        under=None,
        firsts=[a],
    )
    for i, a, b in (('front', 1, 1), ('body', 2, 3))
]
FOUND = {
    'entries': PARTS,
    'flagged': [{'i': 1, 'first': 2, 'last': 3, 'prev': 3, 'next': 1}],
    'late': [{'i': 0, 'first': 1, 'last': 1, 'after': 3}],
    'page_jumps': [{'page': 2, 'jumps_up': 3}],
    'read_across': [{'page': 3}],
    'dryrun': {'figure_moves': [{'page': 1, 'obj': '9 0'}]},
}


def drawn(tmp_path, monkeypatch, say=None, **own):
    """The ids of the cards the page draws, in the view that shows them all: the page as the server sends it, with these entries, its script run whole.
    say: a piece of script instead, run at the end, whose value is returned."""
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    R = tmp_path / 'run'
    R.mkdir()
    src = figure_pdf(tmp_path / 'book.pdf')
    run('audit.py', src, R / '_audit')
    core.save(
        str(R / 'workorder.ai.json'),
        {
            'schema': 'workorder/0.1',
            'source': {'sha256': hashlib.sha256(open(src, 'rb').read()).hexdigest()},
            'alt': [{'obj': '16 0', 'alt': 'A box'}],
        },
    )
    core.prepare(str(R), str(src))
    port, t = start(R)
    try:
        page = call(port, '/')[1].decode('utf-8')
    finally:
        call(port, '/finish', FINISH)
        t.join(5)
    code = max(re.findall(r'<script[^>]*>(.*?)</script[^>]*>', page, re.S | re.I), key=len)
    said = re.search(r'const DATA = (\{.*?\});\n', code, re.S).group(1)
    code = code.replace(said, json.dumps({**json.loads(said), **own}), 1)
    end = code.rindex('}')
    shown = f'\n(typeof print === "undefined" ? console.log : print)(JSON.stringify({say or "els.cards.innerHTML + els.cardsEnd.innerHTML"}));\n'  # at the end of bootReview(), where its names are known
    out = ran(tmp_path, BROWSER + code[:end] + shown + code[end:] + '\nbootReview();')
    html = json.loads(out[-1])
    return html if say else (re.findall(r'<article class="card(?: added)?" id="card-([^"]+)"', html), html)


def card_kinds():
    """The key each add(id, key, …) of the modules of build_items() and _order_findings() gives its card. A key kept in a variable isn't among them."""
    import ast
    from review import items, order

    source = inspect.getsource(items) + inspect.getsource(order)
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call) and ast.unparse(n.func) == 'add']
    return {n.args[1].value for n in calls if isinstance(n.args[1], ast.Constant)}


def test_the_page_draws_a_card_for_every_kind_of_entry(tmp_path, monkeypatch):
    """One card that cannot be drawn leaves the page with none at all. A "Reading Order" entry isn't in the work order, so it has no place there."""
    items = core.build_items(FULL, AUDIT, PARTS, FOUND)
    ids = [it['id'] for it in items]
    assert card_kinds() - {it['key'] for it in items} == {
        'language_parts'
    }  # a new kind of entry has to be added above; word forms are rows, not cards
    assert {it['key'] for it in items} - card_kinds() == {
        'another_decision',
        'captions',
        'flatten',
        'keep_lists',
    }  # the keys kept in a variable; any other means that an add() stands where card_kinds() doesn't look
    assert {it['ai']['finding'] for it in items if it['loc'] is None} == {'away', 'jump', 'across', 'figures', 'late'}
    adds = core.addable({}, AUDIT, dict(FOUND, dryrun=None))
    own = [{'kind': k, 'target': ts[0]['target'], 'value': ts[0]['default']} for k, ts in adds.items()]
    lines = [
        {'page': p, 'text': t, 'card': 1, 'as': 'text', 'edge': 'top', 'at': 40} for p, t in enumerate(HEADS[:3], 1)
    ]
    adds = {
        **adds,
        K.KIND: K.addable(K.offers([], None, lines)),
        M.KIND: M.addable(
            {'offered': [row(1, group='sure', rule=0)], 'added': [dict(row(p), rule=1) for p in (2, 3)]}, FULL, {}
        ),
    }
    got, html = drawn(tmp_path, monkeypatch, items=items, addable=adds, saved={'additions': own})
    assert sorted(got) == sorted(ids + [f'add:{a["kind"]}:{a["target"]}' for a in own]) and len(own) == 5
    assert (
        html.count('data-hlall') == 1 and len(adds[M.KIND]) > 1 and html.count(' data-more') == 1
    )  # the rule's lines and page numbers stand on its card alone


def test_a_rule_rejected_or_cleared_redraws_its_list_and_the_counter(tmp_path):
    """ "Clear choice" after "Reject" brings the list back, and the count beside "Hidden Lines to Check" follows both."""
    s = open(PAGE, encoding='utf-8').read()
    cut = lambda a, b: s[s.index(a) : s.index(b, s.index(a))]
    code = (
        'const did = [], say = k => () => { did.push(k); }; const renderOrder = say("order"), renderHiddenLines = say("list"), nav = say("count"), persist = say("saved"), progress = say("progress"), moveFields = say("fields"), moreDecided = () => {}, keptLine = () => {}, figShow = () => {}, ALT_KEYS = new Set();\n'
        'const byId = { "artifacts.text_rules:0": { id: "artifacts.text_rules:0", key: "artifacts" }, "alt:5 0": { id: "alt:5 0", key: "alt" }, move_section: { id: "move_section", key: "move_section" } }, state = { decisions: {} };\n'
        'const art = id => ({ dataset: { id }, removeAttribute() {}, querySelectorAll: () => [], querySelector: q => q === "[data-act=clear]" ? {} : null });\n'
        + cut('function clearChoice(art)', '// the reading-order panel follows')
        + cut('function orderChanged(it)', '\n')
        + '\nfor (const id in byId) { did.length = 0; clearChoice(art(id)); (typeof print === "undefined" ? console.log : print)(did.join(" ")); }'
    )
    assert ran(tmp_path, code) == [
        'saved progress order list count',
        'saved progress',
        'fields saved progress order count',
    ]  # a move's card names the place its choice gives
    edit = cut('function onEdit', "onCards('change', onEdit)")
    assert (
        "if (act !== 'note') orderChanged(it);" in edit
        and "if (it.key === 'move_section') moveFields(it, art);" in edit
    )  # "Reject" and "Approve" go the same way


@pytest.mark.parametrize('band', ['any', 'top'])
def test_a_drawing_kept_readable_on_one_page_is_no_failure_on_the_others(tmp_path, monkeypatch, band):
    """One drawing puts the running head on four pages, and a person keeps it on the first. It stays readable on all of them: that is what the
    choice does, and no "could not be hidden"."""
    N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
    src = book(str(tmp_path / 's.pdf'), [[BODY] for _ in range(4)], [('P', p, [9]) for p in range(1, 5)])
    with pikepdf.open(src, allow_overwriting_input=True) as d:
        f = d.make_stream(b'/Span <</MCID 0>> BDC BT /F1 10 Tf 200 750 Td (The Old Town) Tj ET EMC')
        f.Type, f.Subtype, f.BBox, f.Resources, f.StructParents = (
            N.XObject,
            N.Form,
            A([0, 0, 612, 792]),
            d.pages[0].obj.Resources,
            50,
        )
        st = d.Root.StructTreeRoot
        doc = st.K[0]
        el = d.make_indirect(
            D(
                Type=N.StructElem,
                S=N.P,
                P=doc,
                Pg=d.pages[0].obj,
                K=A([D(Type=N.MCR, Pg=d.pages[0].obj, Stm=f, MCID=0)]),
            )
        )
        doc.K.append(el)
        st.ParentTree.Nums.append(50)
        st.ParentTree.Nums.append(d.make_indirect(A([el])))
        for pg in d.pages:
            pg.obj.Resources = D(Font=pg.obj.Resources.Font, XObject=D(Fm0=f))
            pg.contents_add(b'/Fm0 Do')
        d.save(src)
    rule = dict(TOWN, regex='The Old Town', band=band, pages=[1, 4])
    log, _ = apply(tmp_path, src, [rule], monkeypatch)
    keep = [
        {
            'id': 'x',
            'page': 1,
            'text': 'The Old Town',
            'edge': 'top',
            'at': 32.0,
            'choice': 'keep',
            'by': 'Kim',
            'on': '2026-12-26',
        }
    ]
    if a := offered(log):
        keep = chosen(a, press(on(a, 1)))[K.KEY]
    log, out = apply(tmp_path, src, [rule], monkeypatch, 'kept', keep_lines=keep)
    assert (
        [x['found'] for x in log['lines_kept']] == [True]
        and not any(artifacts(out, p) for p in range(1, 5))
        and not log.get('text_rules_refused')
        and not log['deferred']
    ), (log['deferred'], log.get('text_rules_refused'), log.get('band_rules'))
    heads = [
        {'page': p, 'zone': 'top', 'text': 'The Old Town'} for p in range(1, 5)
    ]  # as verify.py names a running head that is still read
    md, rec = report(tmp_path, [rule], log, checks={'structure_rules': {'heads': heads, 'close': []}})
    say = 'on PDF 2–4, because the same drawing puts them on another page, where they are read too (not counted).'
    assert (
        say in md
        and 'could not be hidden' not in md
        and 'Left visible (' not in md
        and 'till read' not in md
        and not rec['apply']['deferred']
    ), md
