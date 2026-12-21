"""lib/structrows.py (#227, 124b): the pipeline's own checks of problems the AI reports only sometimes, on invented page data (no
book content): each check fires where it should and not where it shouldn't, running heads a band rule names go to that rule and
never to a second row, the rows are worded for staff, and the same data always gives the same result."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import structrows as SR, topics  # noqa: E402

OWN = {}                                   # (page, mcid) -> element id; element id -> chain of types


def line(text, top, bottom, mcid, art=False):
    return {'text': text, 'top': top, 'bottom': bottom, 'top_pt': top * 792, 'bottom_pt': bottom * 792, 'vh': 792.0, 'runs': [(None, mcid, art)]}


def page(n, lines, figure=False):
    return {'page': n, 'first': lines[:4], 'last': lines[-1:], 'labels': [(L, lines[j + 1] if j + 1 < len(lines) else None)
            for j, L in enumerate(lines) if SR.LABEL.match(SR.clean(L['text']))], 'runs': sorted({r for L in lines for r in L['runs']}, key=str),
            'figure': figure}


def book(pages, chains):
    """find() over invented pages: chains maps (page, mcid) to the owner's chain of types (None: no owner)."""
    owner = lambda p, s, m: (p, m) if chains.get((p, m)) else None
    chain = lambda o: chains[o]
    types = lambda p: {'Figure'} if pages[p - 1].get('figure') else set()
    return SR.find(pages, owner, chain, types, ink=lambda p: 0.02 if p in INKED else 0.0)


INKED = set()


def body(n, extra=(), chains=None, head='A Short History of Things', pno=True):
    """A body page with a running head on top, a page number at the foot, and text."""
    ls = [line(head, 0.05, 0.07, 1)] + list(extra) + [line('Body text of the page goes on here.', 0.3, 0.32, 9)]
    if pno: ls.append(line(str(n), 0.93, 0.95, 10))
    if chains is not None:
        chains[(n, 1)] = ['P', 'Document']; chains[(n, 9)] = ['P', 'Document']; chains[(n, 10)] = ['P', 'Document']
    return page(n, ls)


def test_running_heads_still_read_are_found_and_page_numbers_left_to_70c():
    ch = {}; ps = [body(n, chains=ch) for n in range(1, 41)]
    f = book(ps, ch)
    assert len(f['heads']) == 40 and {x['zone'] for x in f['heads']} == {'top'}       # the page number alone is 70c's item, not this
    assert [x['page'] for x in f['numbers']] == list(range(1, 41)) and {x['zone'] for x in f['numbers']} == {'bottom'}   # in sequence: 70c's report


def test_numbers_out_of_sequence_are_not_page_numbers():
    ch = {}; ps = [body(n, chains=ch, pno=False) for n in range(1, 31)]
    for n, t in ((3, '1975'), (9, '5'), (20, '2015')):                               # a year, a chapter number, another year
        ps[n - 1]['last'] = [line(t, 0.93, 0.95, 10)]; ch[(n, 10)] = ['P', 'Document']
    assert book(ps, ch)['numbers'] == []
    assert SR.find(ps, lambda p, s, m: (p, m) if ch.get((p, m)) else None, lambda o: ch[o], lambda p: set()) == SR.find(
        ps, lambda p, s, m: (p, m) if ch.get((p, m)) else None, lambda o: ch[o], lambda p: set())          # the same result every time


def test_a_head_owned_by_a_heading_or_a_link_or_hidden_is_not_listed():
    for typ, art in (('H2', False), ('Link', False), ('P', True)):
        ch = {}; ps = [body(n, chains=ch) for n in range(1, 21)]
        for n in range(1, 21):
            ch[(n, 1)] = [typ, 'Document']
            if art: ps[n - 1]['first'][0]['runs'] = [(None, None, True)]
        assert book(ps, ch)['heads'] == [], typ


def test_unreachable_text_only_with_ink_and_no_figure_and_not_already_listed():
    INKED.clear(); INKED.update({5, 7})
    ch = {}; ps = [body(n, chains=ch) for n in range(1, 21)]
    for n in (5, 6, 7): ps[n - 1] = page(n, [line('Lesson text nobody can reach', 0.3, 0.32, 3)])    # no owner
    ps[7 - 1]['figure'] = True                                                                         # a figure holds page 7
    f = book(ps, ch); assert f['unreachable'] == [5]                                                  # page 6 blank (no ink)
    f2 = SR.find(ps, lambda p, s, m: (p, m) if ch.get((p, m)) else None, lambda o: ch[o], lambda p: {'Figure'} if p == 7 else set(),
                 skip={5}, ink=lambda p: 0.02 if p in INKED else 0.0)
    assert f2['unreachable'] == []                                                                     # verify already lists page 5
    INKED.clear()


def test_contents_notes_index_bibliography_and_labels():
    ch = {}; ps = []
    for n in range(1, 61): ps.append(body(n, chains=ch, head='Contents' if n == 3 else f'Running head words {n % 2}'))
    ps[2] = page(3, [line('Contents', 0.1, 0.12, 1), line('Chapter One 1', 0.2, 0.22, 2)]); ch[(3, 1)] = ['P']; ch[(3, 2)] = ['LBody', 'LI', 'L']
    ps[30] = page(31, [line('Notes', 0.1, 0.12, 1), line('1. A note.', 0.2, 0.22, 2)]); ch[(31, 1)] = ['P']; ch[(31, 2)] = ['LBody', 'LI', 'L']
    ps[31] = page(32, [line('262 Notes', 0.05, 0.07, 1), line('2. Another note.', 0.2, 0.22, 2)]); ch[(32, 1)] = ['P']; ch[(32, 2)] = ['LBody', 'LI', 'L']
    ps[32] = page(33, [line('Chapter Five', 0.1, 0.12, 1), line('A New Beginning', 0.15, 0.17, 2)]); ch[(33, 1)] = ['P']; ch[(33, 2)] = ['H2']
    ps[49] = page(50, [line('Index', 0.1, 0.12, 1), line('Apples, 3', 0.2, 0.22, 2)]); ch[(50, 1)] = ['P']; ch[(50, 2)] = ['P']
    ps[50] = page(51, [line('Index', 0.05, 0.07, 1), line('Pears, 9', 0.2, 0.22, 2)]); ch[(51, 1)] = ['P']; ch[(51, 2)] = ['P']
    ps[51] = page(52, [line('About the Author', 0.1, 0.12, 1), line('Born somewhere.', 0.2, 0.22, 2)]); ch[(52, 1)] = ['H2']; ch[(52, 2)] = ['P']
    f = book(ps, ch)
    assert f['contents'] == [3] and f['notes'] == [31, 32]                                           # "262 Notes" continues the section
    assert [x['page'] for x in f['backmatter']] == [50, 51] and {x['kind'] for x in f['backmatter']} == {'index'}
    assert [x['page'] for x in f['labels']] == [33]
    ch[(3, 2)] = ['TOCI', 'TOC']; ch[(31, 2)] = ['P', 'Note']; ch[(32, 2)] = ['P', 'Note']; ch[(50, 2)] = ['LBody', 'Index']; ch[(51, 2)] = ['LBody', 'Index']
    ch[(33, 1)] = ['H2']
    f = book(ps, ch); assert f['contents'] == [] and f['notes'] == [] and f['backmatter'] == [] and f['labels'] == []


def cite(p): return f'PDF {p}'
def cite_range(a, b): return cite(a) if a == b else f'PDF {a}–{b}'


def test_rows_one_line_one_row_and_wording():
    found = {'unreachable': [55, 151, 602], 'heads': [{'page': p, 'zone': 'top', 'text': 'Self Occidentalism Swing'} for p in range(16, 30)]
             + [{'page': 40, 'zone': 'top', 'text': 'Named Head'}, {'page': 41, 'zone': 'top', 'text': 'Named Head'}],
             'contents': [8], 'notes': [294, 295, 296], 'backmatter': [{'page': 340, 'kind': 'index'}, {'page': 341, 'kind': 'index'}],
             'labels': [{'page': 54, 'text': 'Chapter 2'}]}
    rules = [{'band': 'top', 'pages': [40, 60], 'regex': 'Named Head', 'label': 'running head Named Head'}]
    band_rules = [{'rule': 1, 'band': 'top', 'left': [{'page': 41, 'text': 'Named Head'}]}]
    rows, by_rule = SR.rows(found, rules, band_rules, cite, cite_range)
    assert [r['what'].split(':')[0] for r in rows] == ["Pages with text a screen reader can't reach", 'Running heads still read aloud near the top or bottom of the page', 'Structure to check']
    assert rows[0]['what'] == "Pages with text a screen reader can't reach: PDF 55, PDF 151, PDF 602"
    assert rows[1]['what'] == 'Running heads still read aloud near the top or bottom of the page: "Self Occidentalism Swing" on PDF 16 and 13 more pages'
    assert 40 not in rows[1]['pages'] and by_rule == {1: [{'page': 40, 'zone': 'top', 'text': 'Named Head'}]}    # 41 is already the rule's own
    assert rows[2]['what'] == ('Structure to check: contents page not tagged as contents (PDF 8); notes tagged as lists, not as notes (PDF 294–296); '
                               'index pages not tagged as an index (PDF 340–341); chapter labels read apart from their titles (1: PDF 54)')
    assert [topics.for_exec(r['what'], strict=True) for r in rows] == ['Tags and Structure', 'Page Furniture', 'Tags and Structure']
    assert topics.for_exec('running head "Named Head" (rule 1) still read near the top of the page, outside the area the rule can hide, on PDF 40', strict=True) == 'Page Furniture'
    assert SR.rows({k: [] for k in found}, rules, band_rules, cite, cite_range) == ([], {})


def test_a_head_an_any_band_rule_already_counts_is_not_counted_again():
    """135c: a rule with no top or bottom band that hid nothing has its own counted "was not hidden" item; the running heads it names
    are counted there, not in a second row that says no rule names them. Without that item they stay in the row."""
    heads = [{'page': p, 'zone': 'top', 'text': 'ComparisonofTwoSystems'} for p in range(11, 14)]
    found = {'unreachable': [], 'heads': heads, 'contents': [], 'notes': [], 'backmatter': [], 'labels': []}
    rules = [{'pages': [11, 26], 'regex': 'Comparison of Two Systems', 'label': 'running head'}]       # band left out: any
    assert SR.rows(found, rules, [], cite, cite_range, frozenset({1})) == ([], {})
    rows, by_rule = SR.rows(found, rules, [], cite, cite_range)
    assert [r['pages'] for r in rows] == [[11, 12, 13]] and by_rule == {}


def test_many_pages_are_named_first_then_counted():
    assert SR.first_pages(range(1, 20), cite).endswith('PDF 12 and 7 more pages')
