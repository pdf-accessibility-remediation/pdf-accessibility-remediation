"""#227 (296): every line that a hiding rule hides stands on the rule's card, and a person can keep any single one readable, also one that nothing names
as odd. The list needs no choice. Made-up pages, no book content.

    python -m pytest tests/test_hidden_lines_list.py -q
"""
import copy, json, os, re, subprocess
import pikepdf, pytest
from lib import keeplines as K
from review import core
from test_band_rules import BODY, apply, artifacts, book
from test_carryover import BOOK, book_sides
from test_dates import js_file_cmd
from test_oddlines import EVERY, NUM, TOWN as SOME, numbers, odd, tags
from test_rule_lists import made

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'review', 'page.html')
HEADS = [f'The Old Town {20 + p}' for p in range(1, 13)]
TOWN = dict(SOME, pages=[1, 12])
AI = {'artifacts': {'text_rules': [TOWN]}}


def hidden(log): return [(x['page'], x['text'], x['card']) for x in log['hidden_lines']]
def offered(log, was=None, ai=None): return K.addable(K.offers([log.get('hidden_odd')], was, log['hidden_lines']), ai=ai)
def on(adds, page): return next(t for t in adds if t['page'] == page)
def press(t, choice='keep', **who): return {'kind': K.KIND, 'target': t['target'], 'value': {'choice': choice, **who}}
def chosen(adds, *presses, reviewer='Kim'):
    wo = copy.deepcopy(AI); assert core.add_entries(wo, list(presses), {K.KIND: adds}, reviewer) == []
    said = []; K.check_orders(wo, adds, lambda k, it, why: said.append(why)); assert said == []; return wo


# ------------------------------------------------------------------ what the trial run lists
def test_a_title_with_exactly_the_heads_words_place_and_size_can_be_kept(tmp_path, monkeypatch):
    """Nothing names it, so until now only rejecting the whole rule reached it."""
    src = made(tmp_path, HEADS, 750, kinds={6: 'H2'}); log, out = apply(tmp_path, src, [TOWN], monkeypatch, role='intake')
    assert odd(log) == [] and artifacts(out, 6) == 1 and hidden(log) == [(p, HEADS[p - 1], 1) for p in range(1, 13)]
    t = on(offered(log), 6); assert t['offer']['as'] == 'heading' and 'why' not in t['offer']
    log, out = apply(tmp_path, src, [TOWN], monkeypatch, 'kept', role='intake', keep_lines=chosen(offered(log), press(t))[K.KEY])
    assert [p for p in range(1, 13) if artifacts(out, p)] == [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12] and tags(out, 6)[0] == 'H2'
    assert hidden(log)[5] == (6, HEADS[5], 1)      # it stays on the list with its rule, so an edited PDF still shows it there


def test_two_alike_lines_on_one_page_are_two_rows(tmp_path, monkeypatch):
    tops = list(HEADS); tops[5] = [(HEADS[5], 72, 0, None), (HEADS[5], 72, -20, None)]; src = made(tmp_path, tops, 750)
    log, _ = apply(tmp_path, src, [TOWN], monkeypatch); two = [t for t in offered(log) if t['page'] == 6]; assert len(two) == 2 and len({t['target'] for t in two}) == 2
    log, out = apply(tmp_path, src, [TOWN], monkeypatch, 'kept', keep_lines=chosen(two, press(two[1]))[K.KEY]); assert artifacts(out, 6) == 1 and log['lines_kept'][0]['at'] == two[1]['offer']['at']


def test_a_number_and_a_line_of_another_rule_stand_on_their_own_cards(tmp_path, monkeypatch):
    src = book(str(tmp_path / 's.pdf'), [[(0, HEADS[p - 1], 290, 750, None), (1, str(20 + p), 290, 30, None), BODY] for p in range(1, 13)], [('P', p, [i]) for p in range(1, 13) for i in (0, 1, 9)])
    log, _ = apply(tmp_path, src, [TOWN, dict(NUM, regex=r'\d+', band='bottom', pages=[1, 12])], monkeypatch)
    assert [sum(x[2] == n for x in hidden(log)) for n in (1, 2)] == [12, 12] and {x['as'] for x in log['hidden_lines'] if x['card'] == 2} == {'text'}


def test_a_line_that_is_not_fully_tagged_is_listed_and_cannot_be_kept(tmp_path, monkeypatch):
    six = [(0, HEADS[5], 200, 750, None), (None, 'Other words', 400, 750, None)]
    src = book(str(tmp_path / 's.pdf'), [(six if p == 6 else [(0, t, 200, 750, None)]) + [BODY] for p, t in enumerate(HEADS, 1)], [('P', p, [i]) for p in range(1, 13) for i in (0, 9)])
    log, out = apply(tmp_path, src, [dict(TOWN, band='any')], monkeypatch); t = on(offered(log), 6)
    assert artifacts(out, 6) == 1 and t['offer']['untagged'] and (t['offer']['part'], t['offer']['text']) == (HEADS[5], HEADS[5] + ' Other words')
    wo = copy.deepcopy(AI); assert K.UNTAGGED in str(core.add_entries(wo, [press(t)], {K.KIND: offered(log)}, 'Kim')) and K.KEY not in wo and K.UNTAGGED in core.FIX
    wo[K.KEY] = [{**{k: t['offer'][k] for k in K.SPEC}, 'choice': 'keep', 'by': 'Kim', 'on': '2026-12-20'}]; said = []
    K.check_orders(wo, offered(log), lambda k, it, why: said.append(why)); assert said == [K.UNKNOWN] and K.KEY not in wo


def test_a_rule_that_hides_nothing_and_a_line_no_rule_hides_have_no_row(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN, dict(TOWN, regex='Nothing Here')], monkeypatch); assert {x[2] for x in hidden(log)} == {1} and len(hidden(log)) == 12


def test_a_head_the_pipeline_hid_stands_with_the_rule_of_the_same_head(tmp_path, monkeypatch):
    """missing_heads(): a page the rule doesn't name. The rule's card still shows the line, and says so."""
    n = 30; tops = [f'The Old Town {20 + p}' for p in range(1, n + 1)]; src = made(tmp_path, tops, 750); rule = dict(TOWN, pages=[1, 14, 16, n])
    log, out = apply(tmp_path, src, [dict(NUM, regex=r'\d+', band='bottom', pages=[1, n]), rule], monkeypatch)
    if not artifacts(out, 15): pytest.skip('the pipeline added none here')
    x, = [x for x in log['hidden_lines'] if x['page'] == 15]; assert x['card'] == 2 and x['added']


# ------------------------------------------------------------------ the choice
def test_a_named_line_is_one_offer_for_both_places(tmp_path, monkeypatch):
    src = made(tmp_path, numbers(p6='1946')); rule = dict(NUM, regex=r'\d+', band='bottom', pages=EVERY); log, _ = apply(tmp_path, src, [rule], monkeypatch)
    adds = offered(log); t, = [t for t in adds if t['page'] == 6]; assert (t['offer']['why'], t['offer']['card'], t['offer']['rule']) == ('number', 1, 1) and len(adds) == 10
    assert [t['page'] for t in adds if t['offer'].get('why')] == [6]


def test_a_second_person_and_an_edited_pdf_start_with_the_choice(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN], monkeypatch); wo = chosen(offered(log), press(on(offered(log), 6), by='Kim', on='2026-12-20'))
    later = offered(log, wo); t = on(later, 6); assert t['earlier'] == {'choice': 'keep', 'by': 'Kim', 'on': '2026-12-20'} and sum('earlier' in x for x in later) == 1
    assert chosen(later, press(t), reviewer='Another Person')[K.KEY] == wo[K.KEY]
    assert K.KEY not in chosen(later)      # taken back: the rule hides the line again
    edited = offered(log, wo, ai=wo); assert on(edited, 6)['stands'] and on(edited, 6)['offer']['card'] == 1 and not on(edited, 7).get('stands')


def test_a_choice_that_no_longer_fits_is_listed_as_not_applied(tmp_path, monkeypatch):
    """The rule was rejected, or its pages were changed, after the choice: nothing hides the line, and the choice does no harm. A line that is gone is named."""
    src = made(tmp_path, HEADS, 750); log, _ = apply(tmp_path, src, [TOWN], monkeypatch); keep = chosen(offered(log), press(on(offered(log), 6)))[K.KEY]
    for i, rules in enumerate(([], [dict(TOWN, pages=[8, 11])])):
        log, out = apply(tmp_path, src, rules, monkeypatch, f'o{i}', keep_lines=keep); assert artifacts(out, 6) == 0 and not log['failed'] and not any(x['page'] == 6 for x in log.get('hidden_lines') or [])
    log, _ = apply(tmp_path, src, [TOWN], monkeypatch, 'gone', keep_lines=[{**keep[0], 'text': 'Other Words'}]); assert [d['what'] for d in log['deferred']] == ['PDF 6: line to keep readable not found']


def test_only_a_line_of_this_list_can_be_chosen(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN], monkeypatch); adds = offered(log); wo = chosen(adds, press(on(adds, 6)))
    for change in ({'page': 1}, {'text': 'Body text of the page.'}, {'id': 'x'}):
        one = copy.deepcopy(wo); one[K.KEY][0].update(change); said = []; K.check_orders(one, adds, lambda k, it, why: said.append(why)); assert said == [K.UNKNOWN] and K.KEY not in one


def test_the_trial_run_gives_the_list_to_the_page_and_nothing_to_the_record(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, made(tmp_path, HEADS, 750), [TOWN], monkeypatch); assert core.trial_result(log, 1, None)['hidden_lines'] == log['hidden_lines'] and core.trial_result({}, 1, None)['hidden_lines'] is None
    assert not [d for d in log['deferred'] if 'hidden' in d['what'].lower()]


# ------------------------------------------------------------------ the page
def script(): return max(re.findall(r'<script[^>]*>(.*?)</script>', open(PAGE, encoding='utf-8').read(), re.S), key=len)


def ran(tmp_path, code):
    cmd = js_file_cmd(code, tmp_path)
    if not cmd: pytest.skip('no JavaScript engine')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60); assert r.returncode == 0, r.stderr[-800:]
    return r.stdout.strip().splitlines()


def test_rare_words_come_first_and_bare_numbers_last(tmp_path):
    s = script(); a = s.index('const HL_ALL = {}'); part = s[a:s.index('const hlRows = ')]
    lines = ['The Old Town 21', '7', 'The Old Town 23', 'A Title', 'XI', 'the old town', 'Civil 3', '第一章 5']
    data = [{'page': p, 'offer': {'card': 1, 'text': t, 'edge': 'top'}} for p, t in enumerate(lines, 1)] + [{'page': 9, 'offer': {'text': 'not on a list', 'why': 'words'}}]
    out = ran(tmp_path, f'const ADDABLE = {{keep_line: {json.dumps(data)}}}; {part}; (typeof print === "undefined" ? console.log : print)(HL_ALL[1].map(t => t.page).join(" ") + " " + Object.keys(HL_ALL).length);')
    assert out[-1] == '4 7 8 1 3 6 2 5 1'


def test_the_card_has_the_list_and_its_lines_never_wait_for_a_choice():
    s = script(); assert "'All Lines This Rule Hides (' + fmtN(ts.length) + (n ? ', ' + fmtN(n) + ' kept readable'" in s
    assert '(ADDABLE.keep_line || []).filter(t => t.offer.why || !t.offer.card)' in s      # what "Hidden Lines to Check" and the count of undecided lines read
    part = s[s.index('const HL_ALL = {}'):s.index('function renderHlAll')]
    assert 'longList(' in part and 'You rejected this rule, so it hides no lines.' in part and 'Chosen by' not in part
    for w in ('Keep this line readable', 'Undo my choice', 'it can only be made readable by hand', 'Lines whose words appear only once or twice come first.'): assert w in part, w
