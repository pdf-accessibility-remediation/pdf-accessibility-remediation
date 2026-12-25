"""#227 (271b part 2, 271r): page numbers that no rule of the AI hides are offered in groups, and only a person hides them. Every book is made up.

    python -m pytest tests/test_page_numbers_still_read.py -q
"""
import copy, json, os, sys
import pypdfium2 as pdfium, pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import morenumbers as M
from review import core
from test_band_rules import apply, artifacts  # noqa: E402
from test_page_numbers_added import DAY, NUM, OPEN, numbered, said  # noqa: E402
from test_page_numbers_card import AI, PIPE, added, checked, press, row  # noqa: E402

BARE = {'schema': 'workorder/0.1'}
FIVE = [5, 6, *OPEN]


def log_of(src, tmp_path, monkeypatch, rules=(), **more): return apply(tmp_path, src, list(rules), monkeypatch, **more)
def look(pdf): return [p.render(scale=0.5).to_numpy().tobytes() for p in pdfium.PdfDocument(str(pdf))]
def offers(log, ai=BARE): return {M.KIND: M.addable(log['page_numbers'], ai, {})}
def entries(log, *presses, ai=BARE):
    adds = offers(log, ai); wo, bad = added(adds, *[p(adds) for p in presses], wo=copy.deepcopy(ai)); assert bad == [] and checked(wo, adds) == []; return wo[M.KEY]


# ------------------------------------------------------------------ the executor
def test_without_a_rule_the_confirmed_numbers_are_offered_and_nothing_changes(tmp_path, monkeypatch):
    src = numbered(tmp_path); log, out = log_of(src, tmp_path, monkeypatch); rows = log['page_numbers']['offered']
    assert said(log) == {'offered': FIVE} and {x['group'] for x in rows} == {'sure'} and log['page_numbers']['rules'] == {'sure': {'already': 25, 'labels': False}}
    assert not any(artifacts(out, p) for p in FIVE) and look(out) == look(src)


def test_a_person_hides_a_group_except_one(tmp_path, monkeypatch):
    src = numbered(tmp_path); log, _ = log_of(src, tmp_path, monkeypatch); es = entries(log, lambda a: press(a[M.KIND][0], **{'except': [1]}))
    assert [(e['id'], e['rule'], e['choice'], [n['page'] for n in e['numbers']], [n['page'] for n in e['left']]) for e in es] == [('nsure', 0, 'hide', [5, *OPEN], [6])]
    log, out = log_of(src, tmp_path, monkeypatch, name='after', reviewed_by='Lee', page_numbers=es)
    assert said(log) == {'added': [5, *OPEN], 'offered': [6]} and [p for p in FIVE if not artifacts(out, p)] == [6] and {x['by'] for x in log['page_numbers']['offered']} == {'Kim'} and not log['failed']


def test_numbers_that_nothing_confirms_are_a_group_of_their_own(tmp_path, monkeypatch):
    src = numbered(tmp_path, {p: 'P' for p in range(9, 14)} | {p: 'no' for p in range(1, 31) if not 9 <= p < 14}, plus=-8); log, _ = log_of(src, tmp_path, monkeypatch)
    assert said(log) == {'offered': [9, 10, 11, 12, 13]} and {x['group'] for x in log['page_numbers']['offered']} == {'unsure'}
    t, = offers(log)[M.KIND]; assert (t['target'], t['offer']['group']) == ('unsure', 'unsure')
    log, out = log_of(src, tmp_path, monkeypatch, name='after', reviewed_by='Lee', page_numbers=entries(log, lambda a: press(a[M.KIND][0]))); assert said(log) == {'added': [9, 10, 11, 12, 13]} and artifacts(out, 9)


def test_the_numbers_of_a_rejected_rule_are_offered_and_hidden_without_it(tmp_path, monkeypatch):
    src = numbered(tmp_path); ai = {**BARE, 'artifacts': {'text_rules': [dict(NUM)]}}; log, _ = log_of(src, tmp_path, monkeypatch, [NUM]); adds = offers(log, ai)
    one, back = adds[M.KIND]; assert (one['target'], back['target'], back['offer']['rejected'], [n['page'] for n in back['offer']['numbers']]) == ('1', 'r1', 1, FIVE)
    wo, bad = added(adds, press(back), wo={**BARE, 'artifacts': {'text_rules': []}}); assert bad == [] and checked(wo, adds) == []
    log, out = log_of(src, tmp_path, monkeypatch, name='after', reviewed_by='Lee', page_numbers=wo[M.KEY]); assert said(log) == {'added': FIVE} and all(artifacts(out, p) for p in FIVE)
    wo, bad = added(adds, press(back), wo=copy.deepcopy(ai)); assert bad == [] and checked(wo, adds) == [] and M.KEY not in wo      # the rule wasn't rejected after all: the group is gone


def test_a_number_that_cannot_be_hidden_is_not_offered(tmp_path, monkeypatch):
    log, _ = log_of(numbered(tmp_path, {5: 'P', 6: 'H2', 12: 'P', 13: 'P', 20: 'P'}), tmp_path, monkeypatch); assert said(log) == {'offered': [5, *OPEN]}


# ------------------------------------------------------------------ what the page may send
def group(name='sure', rows=None): return {M.KIND: M.addable({'offered': [row(p, group=name) | {'rule': 0} for p in (rows or (12, 13, 20))]}, AI, {})}


@pytest.mark.parametrize('out, want', [([0, 1, 2], M.UNKNOWN), ('x', None), ([7], None), ([], None)])
def test_a_request_by_hand(out, want):
    adds = group(); t, = adds[M.KIND]; wo, bad = added(adds, press(t, **{'except': out})); assert (bad[0]['why'] if bad else None) == want or want in str(bad)
    if want is None: assert 'left' not in wo[M.KEY][0] and checked(wo, adds) == []


def test_a_number_that_was_not_offered_is_dropped():
    adds = group(); t, = adds[M.KIND]; wo, _ = added(adds, press(t)); wo[M.KEY][0]['left'] = [M.spec(row(25))]; assert checked(wo, adds) == [M.UNKNOWN] and M.KEY not in wo


def test_an_edited_pdf_brings_the_numbers_left_out_along():
    e = {'id': 'nsure', 'rule': 0, 'choice': 'hide', 'numbers': [M.spec(row(12)), M.spec(row(20))], 'left': [M.spec(row(13))], 'by': 'Kim', 'on': DAY}
    (kept,), lost = M.carry([e], lambda p: (None, None, 'taken out') if p == 12 else (p - 1, 'text', None))
    assert [n['page'] for n in kept['numbers'] + kept['left']] == [19, 12] and lost == [('taken out', [12], 'hide')]
    t, = M.addable({'offered': [row(p, group='sure') | {'rule': 0} for p in (12, 13, 20)]}, {**BARE, M.KEY: [e]})
    assert t['earlier'] == {'choice': 'hide', 'except': [1], 'same': True}


# ------------------------------------------------------------------ the report and the page
def test_the_report_says_who_hid_them_and_where_they_are_offered():
    say = lambda **kw: M.report(kw, lambda p: f'PDF {p}', lambda ps: 'PDF ' + ', '.join(map(str, ps))); n = lambda *ps, **more: [row(p, **more) for p in ps]
    assert say(added=n(12, 13, group='sure', by='Kim', on=DAY))[0].startswith(f'2 page numbers hidden, approved by Kim on {DAY}: PDF 12, 13. No rule of the AI named them. ')
    assert 'Nothing else in the book confirms' in say(added=n(12, group='unsure', by='Kim', on=DAY))[0]
    assert say(offered=n(20, group='sure')) == ['1 page number still read aloud: offered under "Page Numbers Still Read Aloud" in "Review Again", not hidden, on PDF 20.']


def test_the_page_asks_twice_when_nothing_confirms_the_numbers():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read(); part = page[page.index('const PNG = '):page.index('// end of the page numbers still read aloud')]
    for w in ('Page Numbers Still Read Aloud', 'Nothing in this book confirms that ', "'They are page numbers: hide them'", "'Hide these '", "what === 'hide' && t.offer.group === 'unsure') pnAsk = t.id", 'Not decided: ', 'Hiding does not change how the page looks.'): assert w in part, w
    assert 'Chosen by' not in part and 'further' not in part and '<section id="page-numbers"' in page
