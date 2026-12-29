"""lib/structrows.py (#227, 124b): the pipeline's own checks of problems the AI reports only sometimes, on invented page data (no
book content): each check fires where it should and not where it shouldn't, running heads a band rule names go to that rule and
never to a second row, the rows are worded for staff, and the same data always gives the same result."""

import json, os, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import samewords, structrows as SR, topics, bands  # noqa: E402
from test_ocr_corrections import run  # noqa: E402
from test_ocr_word_pieces import layer  # noqa: E402

OWN = {}  # (page, mcid) -> element id; element id -> chain of types


def line(text, top, bottom, mcid, art=False):
    return {
        'text': text,
        'top': top,
        'bottom': bottom,
        'top_pt': top * 792,
        'bottom_pt': bottom * 792,
        'vh': 792.0,
        'runs': [(None, mcid, art)],
    }


def page(n, lines, figure=False):
    edges = (min(L['top_pt'] for L in lines), max(L['top_pt'] for L in lines)) if lines else (None, None)
    for L in lines:  # as page_entry() sets it (lib/bands.py's one area, 137b)
        L['reach'] = {b: bands.reach(b, L['top_pt'], 0, 792.0, edges) for b in ('top', 'bottom')}
    return {
        'page': n,
        'first': lines[:4],
        'last': lines[-1:],
        'labels': [
            (L, lines[j + 1] if j + 1 < len(lines) else None)
            for j, L in enumerate(lines)
            if SR.LABEL.match(SR.clean(L['text']))
        ],
        'runs': sorted({r for L in lines for r in L['runs']}, key=str),
        'figure': figure,
    }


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
    if pno:
        ls.append(line(str(n), 0.93, 0.95, 10))
    if chains is not None:
        chains[(n, 1)] = ['P', 'Document']
        chains[(n, 9)] = ['P', 'Document']
        chains[(n, 10)] = ['P', 'Document']
    return page(n, ls)


def test_running_heads_still_read_are_found_and_page_numbers_left_to_70c():
    ch = {}
    ps = [body(n, chains=ch) for n in range(1, 41)]
    f = book(ps, ch)
    assert len(f['heads']) == 40 and {x['zone'] for x in f['heads']} == {
        'top'
    }  # the page number alone is 70c's item, not this
    assert [x['page'] for x in f['numbers']] == list(range(1, 41)) and {x['zone'] for x in f['numbers']} == {
        'bottom'
    }  # in sequence: 70c's report


def test_numbers_out_of_sequence_are_not_page_numbers():
    ch = {}
    ps = [body(n, chains=ch, pno=False) for n in range(1, 31)]
    for n, t in ((3, '1975'), (9, '5'), (20, '2015')):  # a year, a chapter number, another year
        ps[n - 1]['last'] = [line(t, 0.93, 0.95, 10)]
        ch[(n, 10)] = ['P', 'Document']
    assert book(ps, ch)['numbers'] == []
    assert SR.find(ps, lambda p, s, m: (p, m) if ch.get((p, m)) else None, lambda o: ch[o], lambda p: set()) == SR.find(
        ps, lambda p, s, m: (p, m) if ch.get((p, m)) else None, lambda o: ch[o], lambda p: set()
    )  # the same result every time


def test_a_head_owned_by_a_heading_or_a_link_or_hidden_is_not_listed():
    for typ, art in (('H2', False), ('Link', False), ('P', True)):
        ch = {}
        ps = [body(n, chains=ch) for n in range(1, 21)]
        for n in range(1, 21):
            ch[(n, 1)] = [typ, 'Document']
            if art:
                ps[n - 1]['first'][0]['runs'] = [(None, None, True)]
        assert book(ps, ch)['heads'] == [], typ


def test_a_line_with_its_page_number_is_a_possible_running_head():
    """#227, 199d Gap 2: a head on too few pages to repeat, or tagged as a heading, is listed; the page numbers that set the sequence are
    mostly hidden ones, since the finished PDF hides most heads."""

    def lines(heads, typ='P', **k):
        ch = {}
        ps = [body(n, chains=ch, head=f'Hidden Head {n + 4}', pno=False) for n in range(1, 21)]
        for n in range(1, 21):
            ps[n - 1]['first'][0]['runs'] = [(None, None, True)]
        for n, t in heads.items():
            ps[n - 1] = body(n, chains=ch, head=t, pno=False, **k)
            ch[(n, 1)] = [typ, 'Document']
        return book(ps, ch)

    assert [(x['page'], x['text']) for x in lines({7: 'A Quiet Harbor 11', 9: '13 Boats'})['maybe']] == [
        (7, 'A Quiet Harbor 11'),
        (9, '13 Boats'),
    ]
    assert [x['page'] for x in lines({7: 'A Quiet Harbor 11'}, 'H2')['maybe']] == [7]
    for t in ('A Quiet Harbor', 'A Quiet Harbor 12', 'Chapter 11', '11 Oh', 'In the year 1911'):
        assert lines({7: t})['maybe'] == [], t
    assert lines({7: 'A Quiet Harbor 11'}, 'TOCI')['maybe'] == []
    f = lines({7: 'A Quiet Harbor', 8: 'A Quiet Harbor'})
    assert f['read_edges']['top'] == [[7, 8]]
    ch = {}
    ps = [
        body(n, chains=ch, head=f'{n} Opening Words' if n == 1 else f'Hidden Head {n}', pno=False) for n in range(1, 6)
    ]
    assert [x['page'] for x in book(ps, ch)['maybe']] == [
        2,
        3,
        4,
        5,
    ]  # "1 Opening Words" on page 1: the chapter's number


def test_possible_running_heads_are_one_row_without_the_titles_and_the_lines_named_elsewhere():
    L = lambda p, t, zone='top': {'page': p, 'zone': zone, 'text': t}
    found = {
        'maybe': [
            L(5, 'A Quiet Harbor 9'),
            L(6, '10 The Boats'),
            L(7, 'The Old Town 11'),
            L(8, 'The Rule 12'),
            L(9, 'The Rule 13'),
        ],
        'heads': [L(9, 'The Rule 13')],
        'read_edges': {'top': [[5, 9], [30, 31]]},
    }
    scan = [
        {'line': 'The Old Town', 'position': 'top', 'title_on': [7], 'unclear': [30, 40]},
        {'line': 'Foot', 'position': 'bottom', 'unclear': [31]},
    ]
    band = [{'rule': 1, 'band': 'top', 'left': [{'page': 8, 'text': 'The Rule 12'}]}]
    got = SR.possible_heads(found, scan, band)
    assert [x['page'] for x in got] == [5, 6, 30]  # 40: hidden by now; 31: its foot is hidden
    (row,) = SR.rows({k: v for k, v in found.items() if k != 'heads'}, [], band, cite, cite_range, possible=got)[0]
    assert row[
        'what'
    ] == 'Possible running heads still read aloud: "A Quiet Harbor 9" on PDF 5 and 2 more pages' and row['pages'] == [
        5,
        6,
        30,
    ]
    assert row['what'].startswith(SR.PREFIXES) and topics.for_exec(row['what'], strict=True) == 'Page Furniture'
    assert (
        SR.possible_heads({}, scan, band) == [] and SR.possible_heads(found, None, band)[-1]['page'] == 7
    )  # a record made before; no scan
    rule = [{'band': 'any', 'pages': [1, 50], 'regex': r'The Boats', 'label': 'r'}]
    one = [L(6, 'The Boats')]
    assert (
        SR.rows({}, rule, [], cite, cite_range, frozenset({1}), possible=one)[0] == []
    )  # that rule's own item counts it
    assert 'this line stands' in SR.rows({}, rule, [], cite, cite_range, possible=one)[0][0]['why']


HARBOR = {'obj': '1 0', 'page': 2, 'level': 'H2', 'text': 'Harbor Lights'}


def grouped_foot():
    """What audit.py lists for a chapter's foot whose page numbers only the book's own font knows: one line for PDF 4 to 9, as samewords makes it."""
    feet = [
        {
            'page': p,
            'text': f'Harbor Lights {chr(0xF730 + p)}',
            'where': 'bottom',
            'row': 29,
            'rows': 30,
            'orphan': False,
        }
        for p in range(4, 10)
    ]
    return samewords.one_page_heads(feet, [HARBOR], set())


def test_a_running_line_grouped_by_its_heading_gives_its_first_and_last_page():
    (foot,) = grouped_foot()
    assert foot['pages'] == [4, 9] and 'line' not in foot
    found = {'read_edges': {'bottom': [[1, 5], [9, 9]]}}
    listed = [{'page': p, 'zone': 'bottom', 'text': 'Harbor Lights'} for p in (4, 9)]
    assert SR.possible_heads(found, [foot], []) == listed
    whole = {'line': 'Harbor Lights', 'position': 'bottom', 'pages': [[4, 9]]}
    once = {**foot, 'one_page': True, 'pages': [5, 5]}  # report.py lists those by themselves
    assert SR.possible_heads(found, [whole, foot, once], []) == listed


def test_the_report_of_a_scan_with_a_grouped_running_line(tmp_path):
    """review.md is written, and an item about many headings or lines names the first 20 only."""
    run_dir, audit = tmp_path / 'run', tmp_path / 'audit'
    run_dir.mkdir()
    audit.mkdir()
    source, order = layer(str(tmp_path / 'src.pdf'), [['Harbor', 'Lights'], ['the', 'sea']]), run_dir / 'workorder.json'
    order.write_text(json.dumps({'schema': 'workorder/0.2', 'source': {'file': 'src.pdf'}}))
    run('apply.py', source, order, run_dir / 'book.pdf')
    run('verify.py', source, run_dir / 'book.pdf')
    heads = [
        {'obj': f'{500 + i} 0', 'style': 'H2', 'level': 'H2', 'page': 1, 'text': f'Heading {i}'} for i in range(91)
    ]
    once = [
        {
            'pattern': f'Line {i}',
            'position': 'top',
            'count': 1,
            'pages': [1, 1],
            'example': f'Line {i}',
            'one_page': True,
            'same_as': HARBOR,
        }
        for i in range(30)
    ]
    (audit / 'digest.json').write_text(
        json.dumps(
            {
                'source': {'file': 'src.pdf', 'pages': 1},
                'elements': [],
                'figures': [],
                'styles': [],
                'headings': heads,
                'repeated_lines': [*grouped_foot(), *once],
                'repeated_lines_format': 'whole lines',
            }
        )
    )
    (run_dir / 'run.json').write_text(json.dumps({'headings_left': [h['obj'] for h in heads]}))
    verified = run_dir / 'book.pdf.verify.json'
    found = json.loads(verified.read_text())
    found['structure_rules'] = {**(found.get('structure_rules') or {}), 'read_edges': {'bottom': [[4, 4], [9, 9]]}}
    verified.write_text(json.dumps(found))
    run('report.py', run_dir, audit, '--keep')
    text = (run_dir / 'review.md').read_text(encoding='utf-8')
    assert 'Possible running heads still read aloud: "Harbor Lights" on PDF 4' in text
    assert '91 headings' in text
    assert '"Heading 19"' in text and '"Heading 20"' not in text and 'and 71 more' in text
    assert '"Line 19"' in text and '"Line 20"' not in text and 'and 10 more' in text


def test_a_running_head_the_hiding_rule_stopped_short_of_is_listed():
    """219b: the digest gives pages 10 to 14, the rule hid 10 to 12. Page 14 is still read; 13, between, may be a page without the line."""
    found, scan = (
        {'read_edges': {'top': [[13, 15]]}},
        [{'line': 'Harbor Lights', 'position': 'top', 'pages': [[10, 14]]}],
    )
    assert SR.possible_heads(found, scan, []) == [{'page': 14, 'zone': 'top', 'text': 'Harbor Lights'}]
    assert (
        SR.possible_heads(found, [{**scan[0], 'title_on': [14]}], [])
        == SR.possible_heads(found, [{**scan[0], 'line': 'Chapter'}], [])
        == []
    )


def test_unreachable_text_only_with_ink_and_no_figure_and_not_already_listed():
    INKED.clear()
    INKED.update({5, 7})
    ch = {}
    ps = [body(n, chains=ch) for n in range(1, 21)]
    for n in (5, 6, 7):
        ps[n - 1] = page(n, [line('Lesson text nobody can reach', 0.3, 0.32, 3)])  # no owner
    ps[7 - 1]['figure'] = True  # a figure holds page 7
    f = book(ps, ch)
    assert f['unreachable'] == [5]  # page 6 blank (no ink)
    f2 = SR.find(
        ps,
        lambda p, s, m: (p, m) if ch.get((p, m)) else None,
        lambda o: ch[o],
        lambda p: {'Figure'} if p == 7 else set(),
        skip={5},
        ink=lambda p: 0.02 if p in INKED else 0.0,
    )
    assert f2['unreachable'] == []  # verify already lists page 5
    INKED.clear()


def test_contents_notes_index_bibliography_and_labels():
    ch = {}
    ps = []
    for n in range(1, 61):
        ps.append(body(n, chains=ch, head='Contents' if n == 3 else f'Running head words {n % 2}'))
    ps[2] = page(3, [line('Contents', 0.1, 0.12, 1), line('Chapter One 1', 0.2, 0.22, 2)])
    ch[(3, 1)] = ['P']
    ch[(3, 2)] = ['LBody', 'LI', 'L']
    ps[30] = page(31, [line('Notes', 0.1, 0.12, 1), line('1. A note.', 0.2, 0.22, 2)])
    ch[(31, 1)] = ['P']
    ch[(31, 2)] = ['LBody', 'LI', 'L']
    ps[31] = page(32, [line('262 Notes', 0.05, 0.07, 1), line('2. Another note.', 0.2, 0.22, 2)])
    ch[(32, 1)] = ['P']
    ch[(32, 2)] = ['LBody', 'LI', 'L']
    ps[32] = page(33, [line('Chapter Five', 0.1, 0.12, 1), line('A New Beginning', 0.15, 0.17, 2)])
    ch[(33, 1)] = ['P']
    ch[(33, 2)] = ['H2']
    ps[49] = page(50, [line('Index', 0.1, 0.12, 1), line('Apples, 3', 0.2, 0.22, 2)])
    ch[(50, 1)] = ['P']
    ch[(50, 2)] = ['P']
    ps[50] = page(51, [line('Index', 0.05, 0.07, 1), line('Pears, 9', 0.2, 0.22, 2)])
    ch[(51, 1)] = ['P']
    ch[(51, 2)] = ['P']
    ps[51] = page(52, [line('About the Author', 0.1, 0.12, 1), line('Born somewhere.', 0.2, 0.22, 2)])
    ch[(52, 1)] = ['H2']
    ch[(52, 2)] = ['P']
    f = book(ps, ch)
    assert f['contents'] == [3] and f['notes'] == [31, 32]  # "262 Notes" continues the section
    assert [x['page'] for x in f['backmatter']] == [50, 51] and {x['kind'] for x in f['backmatter']} == {'index'}
    assert [x['page'] for x in f['labels']] == [33]
    ch[(3, 2)] = ['TOCI', 'TOC']
    ch[(31, 2)] = ['P', 'Note']
    ch[(32, 2)] = ['P', 'Note']
    ch[(50, 2)] = ['LBody', 'Index']
    ch[(51, 2)] = ['LBody', 'Index']
    ch[(33, 1)] = ['H2']
    f = book(ps, ch)
    assert f['contents'] == [] and f['notes'] == [] and f['backmatter'] == [] and f['labels'] == []


def cite(p):
    return f'PDF {p}'


def cite_range(a, b):
    return cite(a) if a == b else f'PDF {a}–{b}'


def test_rows_one_line_one_row_and_wording():
    found = {
        'unreachable': [55, 151, 602],
        'heads': [{'page': p, 'zone': 'top', 'text': 'Self Occidentalism Swing'} for p in range(16, 30)]
        + [{'page': 40, 'zone': 'top', 'text': 'Named Head'}, {'page': 41, 'zone': 'top', 'text': 'Named Head'}],
        'contents': [8],
        'notes': [294, 295, 296],
        'backmatter': [{'page': 340, 'kind': 'index'}, {'page': 341, 'kind': 'index'}],
        'labels': [{'page': 54, 'text': 'Chapter 2'}],
    }
    rules = [{'band': 'top', 'pages': [40, 60], 'regex': 'Named Head', 'label': 'running head Named Head'}]
    band_rules = [{'rule': 1, 'band': 'top', 'left': [{'page': 41, 'text': 'Named Head'}]}]
    rows, by_rule = SR.rows(found, rules, band_rules, cite, cite_range)
    assert [r['what'].split(':')[0] for r in rows] == [
        "Pages with text a screen reader can't reach",
        'Running heads still read aloud near the top or bottom of the page',
        'Structure to check',
    ]
    assert rows[0]['what'] == "Pages with text a screen reader can't reach: PDF 55, PDF 151, PDF 602"
    assert (
        rows[1]['what']
        == 'Running heads still read aloud near the top or bottom of the page: "Self Occidentalism Swing" on PDF 16 and 13 more pages'
    )
    assert 40 not in rows[1]['pages'] and by_rule == {
        1: [{'page': 40, 'zone': 'top', 'text': 'Named Head'}]
    }  # 41 is already the rule's own
    assert rows[2]['what'] == (
        'Structure to check: contents page not tagged as contents (PDF 8); notes tagged as lists, not as notes (PDF 294–296); '
        'index pages not tagged as an index (PDF 340–341); chapter labels read apart from their titles (1: PDF 54)'
    )
    assert [topics.for_exec(r['what'], strict=True) for r in rows] == [
        'Tags and Structure',
        'Page Furniture',
        'Tags and Structure',
    ]
    assert (
        topics.for_exec(
            'running head "Named Head" (rule 1) still read near the top of the page on PDF 40, although the rule names it',
            strict=True,
        )
        == 'Page Furniture'
    )
    assert SR.rows({k: [] for k in found}, rules, band_rules, cite, cite_range) == ([], {})


def test_a_head_an_any_band_rule_already_counts_is_not_counted_again():
    """135c: a rule with no top or bottom band that hid nothing has its own counted "was not hidden" item; the running heads it names
    are counted there, not in a second row that says no rule names them. 140r L1: without that item (it hid some heads, not these)
    they are counted once, in a row that says the rule names them, never "no hiding rule names these lines"."""
    heads = [{'page': p, 'zone': 'top', 'text': 'ComparisonofTwoSystems'} for p in range(11, 14)]
    found = {'unreachable': [], 'heads': heads, 'contents': [], 'notes': [], 'backmatter': [], 'labels': []}
    rules = [{'pages': [11, 26], 'regex': 'Comparison of Two Systems', 'label': 'running head'}]  # band left out: any
    assert SR.rows(found, rules, [], cite, cite_range, frozenset({1})) == ([], {})
    rows, by_rule = SR.rows(found, rules, [], cite, cite_range)
    assert [r['pages'] for r in rows] == [[11, 12, 13]] and by_rule == {}
    assert (
        rows[0]['what']
        == 'Running heads still read aloud although a hiding rule names them: rule 1 ("running head") on PDF 11, PDF 12, PDF 13'
    )
    assert 'no hiding rule names' not in rows[0]['why'] and rows[0]['why'].startswith(
        'rule 1 names these lines, but they were not hidden'
    )
    assert topics.for_exec(rows[0]['what'], strict=True) == 'Page Furniture'
    rows2, _ = SR.rows(
        dict(found, heads=heads + [{'page': 20, 'zone': 'top', 'text': 'Another Running Head'}]),
        rules,
        [],
        cite,
        cite_range,
    )
    assert [r['what'].split(':')[0] for r in rows2] == [
        'Running heads still read aloud near the top or bottom of the page',
        'Running heads still read aloud although a hiding rule names them',
    ]
    assert rows2[0]['pages'] == [20] and rows2[1]['pages'] == [11, 12, 13]  # each head counted once, in the true row


def test_many_pages_are_named_first_then_counted():
    assert SR.first_pages(range(1, 20), cite).endswith('PDF 12 and 7 more pages')


# 137b Fix 2: page_entry() reads a line with spaces from the gaps between its glyphs, since most PDFs draw no space glyphs
def glyphs(text, x, top, mcid, size=10.0):
    """Characters of one printed line, no space glyphs: a word's letters touch, words stand 3 pt apart."""
    out = []
    for w in text.split():
        for ch in w:
            out.append(
                {
                    'text': ch,
                    'x0': x,
                    'x1': x + 5,
                    'top': top,
                    'bottom': top + size,
                    'size': size,
                    'upright': True,
                    'mcid': mcid,
                    'mcs': None,
                    'tag': 'Span',
                }
            )
            x += 5
        x += 3
    return out


def entry(n, lines):
    """page_entry() over [(text, top, mcid)], as verify.py calls it (visible page 0–792 pt, its edges from every glyph)."""
    ls = [[top, top + 10, glyphs(t, 72, top, m)] for t, top, m in lines]
    cs = [c for L in ls for c in L[2]]
    return SR.page_entry(ls, n, 0, 792.0, bands.edge_tops(cs, 0, 792.0))


def test_a_numbered_running_head_with_no_space_glyphs_is_found_and_its_number_dropped():
    ch, ps = {}, []
    for n in range(1, 9):
        head = (
            f'{n + 45} BOMBS FALL' if n % 2 == 0 else f'BOMBS FALL {n + 45}'
        )  # left and right pages, the number beside it
        ps.append(entry(n, [(head, 76.0, 1), ('Body text of the page goes on here.', 200.0, 9)]))
        ch[(n, 1)] = ['P', 'Document']
        ch[(n, 9)] = ['P', 'Document']
    assert (
        ps[1]['first'][0]['text'] == '47 BOMBS FALL' and ps[1]['first'][0]['reach']['top'] == 'zone'
    )  # 76 pt: the first line
    f = book(ps, ch)
    assert [x['page'] for x in f['heads']] == list(range(1, 9))
    assert (
        SR.head_key('47 BOMBS FALL')
        == SR.head_key('BOMBS FALL 48')
        == SR.head_key('B O M B S F A L L 49')
        == 'bombsfall'
    )
    assert SR.head_key('47BOMBSFALL') != SR.head_key('48BOMBSFALL')  # what the old join gave: a different key per page


def test_a_chapter_label_with_no_space_glyphs_is_found_above_its_heading():
    ch = {(1, 2): ['P', 'Document'], (1, 3): ['H1', 'Document'], (1, 9): ['P', 'Document']}
    p = entry(1, [('Chapter 3', 200.0, 2), ('The Coming of the Storm', 230.0, 3), ('Body text.', 300.0, 9)])
    assert [L['text'] for L, _ in p['labels']] == ['Chapter 3']
    assert book([p], ch)['labels'] == [{'page': 1, 'text': 'Chapter 3'}]
    assert not SR.LABEL.match(SR.clean('Chapter3'))  # the old join never matched


@pytest.mark.parametrize(
    'label, title, listed',
    [
        (['P'], ['H2'], True),
        (['P'], ['Span', 'H2'], True),  # the title's first line has spoken text
        (['P'], ['Link', 'Span', 'H2'], True),
        (['P'], ['Reference', 'Link', 'H2'], True),
        (['Span', 'P'], ['Span', 'H2'], True),
        (['P'], ['Span', 'P'], False),
        (['P'], ['Span', 'LBody', 'H2'], False),  # only Span, Reference and Link are looked through
        (['Span', 'H2'], ['Span', 'H2'], False),  # the label is a part of a heading
        (['P'], ['Span'], False),
    ],
)
def test_a_label_and_its_title_are_judged_by_the_tags_around_their_spans(label, title, listed):
    ch = {(1, 2): [*label, 'Document'], (1, 3): [*title, 'Document'], (1, 9): ['P', 'Document']}
    p = entry(1, [('CHAPTER 4', 200.0, 2), ('The Coming of the Storm', 230.0, 3), ('Body text.', 300.0, 9)])
    assert book([p], ch)['labels'] == ([{'page': 1, 'text': 'CHAPTER 4'}] if listed else [])


def test_a_running_head_naming_another_section_does_not_break_a_bibliography():
    """E217's shape: a bibliography that is Appendix I, its left pages headed "384 APPENDIX I" at 76 pt. With spaces read the head
    matches "appendix…", but a top line repeated on 4+ pages is page furniture: it neither opens nor switches a section."""
    ch, ps = {}, []
    for n in range(1, 41):
        if n < 30:
            lines = [('Body text of the page goes on here.', 200.0, 9)]
        elif n == 30:
            lines = [('Bibliography', 200.0, 9), ('Smith, John. A Book. 1950.', 260.0, 8)]
        else:
            lines = [
                (f'{n + 350} APPENDIX I' if n % 2 else f'BIBLIOGRAPHY {n + 350}', 76.0, 1),
                ('Smith, John. A Book. 1950.', 200.0, 8),
            ]
        ps.append(entry(n, lines))
        ch[(n, 1)] = ['P', 'Document']
        ch[(n, 8)] = ['P', 'Document']
        ch[(n, 9)] = ['P', 'Document']
    f = book(ps, ch)
    assert [x['page'] for x in f['backmatter']] == list(range(30, 41))  # every page of it, the odd ones too


@pytest.mark.parametrize(
    'chain, ends',
    [
        (['H2', 'Document'], True),
        (['Link', 'H2', 'Document'], True),
        (['Span', 'Link', 'H2', 'Document'], True),
        (['Link', 'Span', 'H2', 'Document'], True),
        (['Reference', 'Link', 'H2', 'Document'], True),
        (['Span', 'Link', 'P', 'Document'], False),
        (['Link', 'P', 'Document'], False),
        (['Span', 'H2', 'Document'], False),
        (['Span', 'Link'], False),
    ],
)
def test_a_heading_that_is_a_link_ends_a_notes_section_too(chain, ends):
    """The words of a heading may stand in a link inside it, and there in a Span (a foreign or a joined word). A list after it is no list of
    notes; a link in a paragraph ends nothing, and neither does a Span in a heading without a link, as before."""
    ch = {}
    ps = [body(n, chains=ch, head=f'Running head words {n % 2}') for n in range(1, 41)]
    for n, first in ((31, 'Notes'), (32, 'Chapter Five')):
        ps[n - 1] = page(n, [line(first, 0.1, 0.12, 1), line('1. An item.', 0.2, 0.22, 2)])
        ch[(n, 1)] = chain if n == 32 else ['P', 'Document']
        ch[(n, 2)] = ['LBody', 'LI', 'L']
    assert book(ps, ch)['notes'] == ([31] if ends else [31, 32])


def test_a_part_title_in_a_span_inside_a_heading_ends_a_bibliography():
    """sands' shape: "WORKS CITED" opens a bibliography, then a part-title page whose first line, "PART IV", is a Span inside an
    H1: the section ends there, so the chapters after it are not listed as bibliography pages. A notes section still ends only at
    a first line that is itself a heading (124b: its chapter subheads stay inside)."""
    ch, ps = {}, []
    for n in range(1, 31):
        if n == 20:
            lines = [('WORKS CITED', 100.0, 9), ('Bennett, Jane. Vibrant Matter. 2010.', 130.0, 8)]
        elif n == 21:
            lines = [('Chen, Bo. A Study. 2003.', 100.0, 8)]
        elif n == 22:
            lines = [('PART IV', 200.0, 6), ('Environments of Practice', 230.0, 6)]
        else:
            lines = [('Body text of the page goes on here.', 200.0, 9)]
        ps.append(entry(n, lines))
        for m, t in ((6, ['Span', 'H1', 'Document']), (8, ['P', 'Document']), (9, ['P', 'Document'])):
            ch[(n, m)] = t  # a Span in an H1
    assert [x['page'] for x in book(ps, ch)['backmatter']] == [20, 21]


REFS = [
    'Alder, Jane. A Study of Rivers. 1950.',
    '———. Rivers Again. 1962.',
    'Birch, Tom, and Ann Reed. Boats.',
    'Cedar, Lee. Letters. 1971.',
    'printed at the harbor press.',
    'Dale, Kim. Two Maps. 1980.',
]
PROSE = [
    'The harbor was built in a single year.',
    'Every boat that came was counted, and',
    'the count was kept at the gate.',
    'No one read it until much later.',
    'By then the gate was gone.',
    'What was left was the wall.',
]


def bib_book(own, *heads, n=24, opens=16, name='Bibliography'):
    """A list of references from page `opens` on, its heading of level own (None: a P), through references to the last page but where
    heads say so: (page, line, level, text, what follows it on that page and after)."""
    ch, ps, text = {}, [], REFS
    for p in range(1, n + 1):
        ls = [] if p != opens else [(name, own)]
        for k in range(6):
            for page_, at, h, t, then in heads:
                if (page_, at) == (p, k):
                    ls.append((t, h))
                    text = then
            ls.append(((PROSE if p < opens else text)[k], None))
        ps.append(entry(p, [(t, 80.0 + 14 * k, k + 1) for k, (t, _h) in enumerate(ls)]))
        for k, (_t, h) in enumerate(ls):
            ch[(p, k + 1)] = [f'H{h}' if h else 'P', 'Document']
    return [x['page'] for x in book(ps, ch)['backmatter'] if x['kind'] == 'bibliography']


def test_a_bibliography_runs_through_its_own_subheadings():
    """215r condition 4: "Primary Sources", at the list's own level or under it, mid-page or at a page's top, never closes the list."""
    assert bib_book(1) == list(range(16, 25))
    for own, h in ((2, 2), (1, 2), (3, 3), (1, 1), (2, 3), (None, 2), (None, 1)):
        for at in (0, 3):
            assert bib_book(own, (18, at, h, 'Primary Sources', REFS)) == list(range(16, 25)), (own, h, at)
    assert bib_book(
        2, (17, 2, 2, 'Books', REFS), (19, 0, 2, 'Letters and Papers', REFS), (21, 4, 2, 'Maps', REFS)
    ) == list(range(16, 25))


def test_a_bibliography_ends_at_the_next_chapter():
    """212b: a chapter's own list closes at the next chapter, wherever its heading stands: 38 pages of a real book were listed."""
    for own, h in ((2, 2), (2, 1), (1, 1), (3, 3), (3, 2), (None, 2), (None, 1)):
        assert bib_book(own, (18, 0, h, 'The Harbor Wall', PROSE)) == [16, 17], (own, h)
    assert bib_book(2, (18, 0, 1, 'The Harbor Wall', REFS)) == [16, 17]  # a level above its own: whatever follows
    assert bib_book(1, (18, 0, 2, 'The Harbor Wall', PROSE)) == [16, 17]  # opens a page, as before
    assert bib_book(1, (18, 3, 2, 'A Note on the Maps', PROSE), (18, 5, 3, 'Maps', REFS)) == list(
        range(16, 25)
    )  # under its own level, mid-page
    assert bib_book(2, (18, 5, 2, 'The Harbor Wall', PROSE)) == [16, 17, 18]  # its last entries stand above the heading
    assert bib_book(2, (18, 1, 2, 'The Harbor Wall', PROSE)) == [16, 17]  # one line above it isn't enough to say
    cited = ['The gate stood open (Alder 1950),', 'as others say (Birch 1962; Dale 1980).', *PROSE[2:]]
    assert bib_book(2, (18, 0, 2, 'The Harbor Wall', cited)) == [16, 17]  # running text that names its sources


UNDATED = [
    'Records of the Harbor Office.',
    'Letters of the Harbor Master, box 4.',
    'Minutes of the Gate Board, box 7.',
    'Papers of the Wall Society.',
    'Log of the Lantern.',
    'Maps, drawer 3.',
]
LEVELS = [(own, h, at) for own, h in ((2, 2), (1, 1), (3, 3), (None, 2)) for at in (0, 3)]


@pytest.mark.parametrize('own,h,at', LEVELS)
@pytest.mark.parametrize('name', ['Archives', 'Records Consulted'])
def test_undated_sources_before_a_later_part_with_references_stay_in_a_bibliography(own, h, at, name):
    """220r: "Archives" over sources without a year, then "Books": the list goes on, also when the part's name is not a usual one."""
    assert bib_book(own, (18, at, h, name, UNDATED), (20, 0, h, 'Books', REFS)) == list(range(16, 25))
    assert bib_book(
        own, (18, at, h, name, UNDATED), (18, at + 2, h, 'Maps', UNDATED), (21, 2, h, 'Books', REFS)
    ) == list(range(16, 25))


@pytest.mark.parametrize('own,h,at', LEVELS)
def test_undated_sources_at_the_end_stay_in_a_bibliography(own, h, at):
    """220r: with no later part to tell by, the names bibliographies use for their parts do."""
    for t in (
        'Archives',
        'Manuscripts',
        'Archives and Manuscript Collections',
        'Primary Sources',
        'Books, Articles, and Theses',
    ):
        assert bib_book(own, (18, at, h, t, UNDATED)) == list(range(16, 25)), t


@pytest.mark.parametrize(
    'name',
    [
        'Archives Consulted',
        'Newspapers Consulted',
        'Archives and Libraries',
        'Collections',
        'A. Archives',
        'B. Manuscripts and Books Consulted',
    ],
)
def test_more_names_for_undated_sources_at_the_end_of_a_bibliography(name):
    """220r recheck, b: "Consulted" after a usual name, a letter in front of it, and libraries and collections."""
    for own, h, at in LEVELS:
        assert bib_book(own, (18, at, h, name, UNDATED)) == list(range(16, 25)), (own, h, at)


@pytest.mark.parametrize(
    'name', ['Further Reading', 'Suggested Reading', 'Suggestions for Further Reading', 'Literature']
)
def test_the_next_chapters_reading_list_is_no_later_part_of_a_bibliography(name):
    """220r recheck, a: a short chapter with its own list stays out of the bibliography before it. In the bibliography itself such a part stays in."""
    for own, h in ((2, 2), (1, 1), (3, 3), (None, 2)):
        assert bib_book(own, (18, 0, h, 'The Harbor Wall', PROSE), (20, 0, h, name, REFS)) == [16, 17], (own, h)
        assert bib_book(own, (18, 0, h, name, REFS)) == list(range(16, 25)), (own, h)


@pytest.mark.parametrize('own,h,at', LEVELS)
def test_newspapers_with_only_years_stay_in_a_bibliography(own, h, at):
    papers = [
        'Harbor News, 1901-1912.',
        'Gate Courier, 1920.',
        'The Wall, 1931-40.',
        'Island Post.',
        'Lantern Weekly, 1899.',
        'Boat Times.',
    ]
    for t in ('Newspapers', 'Papers Read'):
        assert bib_book(own, (18, at, h, t, papers)) == list(range(16, 25)), t


@pytest.mark.parametrize('own,h', [(2, 2), (1, 1), (3, 3), (None, 2)])
def test_a_chapter_that_opens_with_dates_ends_a_bibliography(own, h):
    """220r: years in running text are no references; nor is the chapter's own list, which its name tells, a later part of this one."""
    dated = ['In 1950 the harbor was built.', 'Every boat was counted by 1962, and', *PROSE[2:]]
    loose = ['The harbor, opened 1950, was stone.', *PROSE[1:]]
    for text in (dated, loose):
        assert bib_book(own, (18, 0, h, 'The Harbor Wall', text)) == [16, 17]
        assert bib_book(own, (18, 0, h, 'The Harbor Wall', text), (20, 0, h, 'The Gate', text)) == [16, 17]
    assert bib_book(own, (18, 0, h, 'The Harbor Wall', dated), (20, 0, h, 'References', REFS)) == [
        16,
        17,
        20,
        21,
        22,
        23,
        24,
    ]


def test_the_parts_after_a_bibliography_are_not_in_it():
    for t in ('Contributors', 'About the Contributors', 'Notes on Contributors', 'Illustration Credits'):
        assert bib_book(2, (20, 0, None, t, REFS)) == [16, 17, 18, 19], t


def test_a_line_that_reads_as_a_reference():
    for t in (
        *REFS[:4],
        REFS[5],
        'de la Cruz, Ana. Boats.',
        '12. Alder, J. Boats.',
        'Harbor Office. 1964. Annual count.',
        '- - - . Boats.',
    ):
        assert SR.refers(t), t
    for t in (
        *PROSE,
        'Alder, Jane, 26, 261–262',
        'boats, 14, 20',
        'as the gate was (Alder 1950).',
        'Alder, who kept the gate, said so.',
        'In 1950 the harbor was built.',
    ):
        assert not SR.refers(t), t
    assert (
        SR.refers('Alder, Jane. Boats. 1950.') == 1 and SR.refers('Harbor Office. 1964. Annual count.') == 0.5
    )  # 220r: running text has years too


def test_multi_word_section_names_with_no_space_glyphs_are_found():
    ch, ps = {}, []
    for n in range(1, 21):
        lines = [('Table of Contents', 100.0, 1)] if n == 2 else [('Body text of the page goes on here.', 200.0, 9)]
        ps.append(entry(n, lines))
        ch[(n, 1)] = ['P', 'Document']
        ch[(n, 9)] = ['P', 'Document']
    assert book(ps, ch)['contents'] == [2]
    assert SR.SECT['bib'].match(SR.strip_num(entry(1, [('Selected Bibliography', 100.0, 1)])['first'][0]['text']))
    assert SR.SECT['notes'].match(SR.strip_num(entry(1, [('Notes to Chapter 4', 100.0, 1)])['first'][0]['text']))
    assert not SR.CONTENTS.match('TableofContents')  # the old join never matched


def feet_book(places, step=13.0, words='Yours always, Ann Marsh'):
    """find() over a 30-page book whose text lines stand 13 pt apart; places: {page: left edge of the repeated last line}, which
    stands step below the text."""
    ch, ps = {}, []
    for n in range(1, 31):
        ls = [
            [
                500 + 13.0 * i,
                510 + 13.0 * i,
                glyphs(f'Line {n} {"abcdefgh"[i]} of the text goes on', 72, 500 + 13.0 * i, 9),
            ]
            for i in range(8)
        ]
        if n in places:
            y = 591 + step
            ls.append([y, y + 10, glyphs(words, places[n], y, 1)])
        for m in (1, 9):
            ch[(n, m)] = ['P', 'Document']
        cs = [c for L in ls for c in L[2]]
        ps.append(SR.page_entry(ls, n, 0, 640.0, bands.edge_tops(cs, 0, 640.0)))
    return book(ps, ch)


def test_a_closing_name_at_the_foot_of_six_pages_is_no_running_foot():
    """172r item 6 (E265's shape): the same name closes a letter at the foot of 6 pages, at the text's own line step and in three
    places at most twice. It is listed, not counted; a hiding rule that names it makes it a running foot again."""
    f = feet_book({3: 200, 8: 230, 12: 260, 17: 200, 21: 230, 26: 260})
    assert f['heads'] == [] and [x['page'] for x in f['close']] == [3, 8, 12, 17, 21, 26]
    empty = dict(f, contents=[], notes=[], backmatter=[], labels=[], unreachable=[])
    assert SR.rows(empty, [], [], cite, cite_range) == ([], {}) and len(SR.close(f, [])) == 6
    rules = [{'band': 'bottom', 'pages': [1, 30], 'regex': 'Yours always, Ann Marsh', 'label': 'foot'}]
    assert SR.close(f, rules) == [] and [x['page'] for x in SR.rows(empty, rules, [], cite, cite_range)[1][1]] == [
        3,
        8,
        12,
        17,
        21,
        26,
    ]


def test_a_real_running_foot_is_counted_set_apart_or_in_one_place():
    scattered = {3: 200, 8: 230, 12: 260, 17: 200, 21: 230, 26: 260}
    f = feet_book(scattered, step=16.0)  # over 1.1 times the 13 pt step
    assert [x['page'] for x in f['heads']] == [3, 8, 12, 17, 21, 26] and f['close'] == []
    assert feet_book(scattered, step=14.0)['heads'] == []  # under it: 1.08 times
    f = feet_book({3: 200, 8: 201, 12: 260, 17: 202, 21: 199, 26: 230})  # close to the text, 4 of them in one place
    assert [x['page'] for x in f['heads']] == [3, 8, 12, 17, 21, 26] and f['close'] == []
    f = feet_book({3: 200, 8: 230, 12: 260, 17: 200, 21: 200})  # the lost case: close to the text, 3 in one place
    assert f['heads'] == [] and len(f['close']) == 5


AI = {
    'what': 'The contents pages are tagged as ordinary lists.',
    'why': 'Rebuild them.',
    'topic': 'Headings and Contents',
}


def structure(found, deferrals):
    rows, _ = SR.rows(
        dict({'heads': [], 'notes': []}, **found),
        [],
        [],
        cite,
        cite_range,
        frozenset(),
        SR.contents_said(found, deferrals),
    )
    return [r['what'] for r in rows]


def test_a_contents_page_the_ai_also_left_is_counted_once():
    """172r item 7: page by page, and only with a deferral still in the work order that was applied."""
    alone = ['Structure to check: contents page not tagged as contents (PDF 6, PDF 7)']
    f = {'contents': [6, 7]}
    assert SR.contents_said(f, [dict(AI, pages=[6, 7])]) == {0: [6, 7]} and structure(f, [dict(AI, pages=[6, 7])]) == []
    assert (
        structure(f, [dict(AI, page_range=[5, 8])]) == []
        and structure(f, [{}, dict(AI, what='Contents page', pages=[6]), dict(AI, pages=[7])]) == []
    )
    assert structure(f, [dict(AI, pages=[6])]) == [
        'Structure to check: contents page not tagged as contents (PDF 7)'
    ]  # one missed: it stays
    assert structure(f, []) == structure(f, None) == alone  # none, or taken out in review
    assert (
        structure(f, [dict(AI, what='Heading levels', why='The contents page has none.', pages=[6, 7])]) == alone
    )  # only in the reason
    assert (
        structure(f, [dict(AI, topic='Tags and Structure', pages=[6, 7])]) == alone
        and structure(f, [dict(AI)]) == alone
    )
    assert structure(dict(f, notes=[90]), [dict(AI, pages=[6, 7])]) == [
        'Structure to check: notes tagged as lists, not as notes (PDF 90)'
    ]


def test_the_ai_row_says_the_check_found_the_same(tmp_path):
    from test_band_whole_lines import report

    found = {'contents': [1], 'close': [{'page': 2, 'zone': 'bottom', 'text': 'Ann Marsh'}]}
    (tmp_path / 'a').mkdir()
    md, rec = report(tmp_path / 'a', [], {}, {'structure_rules': found}, [dict(AI, pages=[1, 2])])
    assert (
        "Rebuild them. The pipeline's check found the same: no contents tags on PDF 1. [PDF 1, PDF 2]" in md
        and 'Structure to check' not in md
    )
    assert (
        'Repeated Last Lines That Are Probably Text (1)' in md
        and '- PDF 2: "Ann Marsh"' in md
        and not rec['apply'].get('deferred')
    )
    (tmp_path / 'b').mkdir()
    md, rec = report(tmp_path / 'b', [], {}, {'structure_rules': found})  # taken out in review: the page is back
    assert 'found the same' not in md and [d['pages'] for d in rec['apply']['deferred']] == [[1]]


# ------------------------------------------------------------------ #227 (193b): deferrals the built contents pages answer
def built(*ps, **k):
    return {'built': [{'page': p, 'items': 12, 'no_page': 0, 'problems': 0, **k} for p in ps], 'items': []}


def test_a_contents_deferral_is_answered_only_when_nothing_is_left_of_it():
    """191r C7: every page built, every page number read, no crowded item, no problem found, and nothing else in its text."""
    d = dict(AI, pages=[6, 7])
    assert SR.answered(built(6, 7), [d]) == {0} and SR.answered(built(5, 6, 7), [{}, dict(AI, page_range=[6, 7])]) == {
        1
    }
    assert (
        SR.answered(built(6), [d]) == set() and SR.answered(built(6, 7), [dict(d, page_range=[6, 8])]) == set()
    )  # a page not built
    assert (
        SR.answered(built(6, 7), [dict(d, page_range=[8, 6])]) == set()
        and SR.answered(built(6, 7), [dict(AI)]) == set()
    )  # pages that can't be told
    assert SR.answered(built(6, 7, no_page=1), [d]) == set() and SR.answered(built(6, 7, problems=1), [d]) == set()
    assert (
        SR.answered(built(6, 7, items=0), [d]) == set()
        and SR.answered(dict(built(6, 7), items=[{'page': 7}]), [d]) == set()
    )
    assert SR.answered({}, [d]) == SR.answered(None, [d]) == SR.answered(built(6), None) == set()
    assert (
        SR.answered(built(6, 7), [dict(d, topic='Tags and Structure')]) == set()
        and SR.answered(built(6, 7), [dict(d, what='Heading levels')]) == set()
    )
    for why in (
        'Some page numbers are misread.',
        'The page labels differ from the printed numbers.',
        'The entries have no links.',
        'The column order is unclear.',
        'The printed page numbers do not match the PDF.',
        'The list of maps needs a check.',
        'The entries are in another language.',
        'The scan is faint.',
    ):
        assert SR.answered(built(6, 7), [dict(d, why=why)]) == set(), why
        assert SR.built_said(built(6, 7), [dict(d, why=why)]) == {0: [6, 7]}, why  # still said on its row


@pytest.mark.parametrize(
    'why',
    [
        'Page numbers are unclear.',
        'Page numbers may be off by one.',
        'The page numbers are cut off.',
        'Some entries are duplicated.',
        'Two entries are absent.',
        'Entries are out of sequence.',
        'The page is only an image.',
        'The page is rotated.',
        'A footnote on it is not tagged.',
        'Diacritics are lost.',
        'Titles contain typos.',
        'The hierarchy of parts and chapters is lost.',
        'Sub-entries are nested under chapters.',
        'The title is not marked as H1.',
        'The page also holds a dedication.',
        'The entries should point to their pages.',
    ],
)
def test_a_deferral_that_says_anything_more_keeps_counting(why):
    """194r F1: complaints the built pages don't answer, in words the list did not know at first."""
    d = dict(AI, pages=[6, 7])
    assert (
        SR.answered(built(6, 7), [dict(d, why=why)])
        == set()
        == SR.answered(built(6, 7), [dict(d, what='The contents pages are ordinary lists. ' + why)])
    )


@pytest.mark.parametrize(
    'why',
    [
        'Each entry should be its own item.',
        'Several entries share one tag; split them.',
        'The entries are run together in one paragraph.',
        'Tag it as a table of contents.',
    ],
)
def test_a_deferral_about_the_tags_alone_is_answered(why):
    assert SR.answered(built(6, 7), [dict(AI, pages=[6, 7], why=why)]) == {0}


def test_the_answered_deferral_keeps_its_words_and_says_why_it_is_not_counted():
    n = lambda f, d: SR.page_notes(f, [d]).get(0)
    head = 'The pipeline has since tagged PDF 6–7 as a table of contents, with 24 entries built from the printed lines.'
    d = dict(AI, pages=[6, 7])
    assert n(built(6, 7), d) == head + ' This answers the item, so it is listed here and not counted.'
    assert n(built(6, 7, no_page=2), d) == head
    assert n(built(6, 7, problems=1), d) == head + ' Its check could not confirm every entry on PDF 6–7.'
    # part titles are items too, but not entries: the same number as review.md's "Contents Pages Read from Their Printed Lines"
    assert n(built(6, 7, entries=9), d).startswith(head.replace('24 entries', '18 entries'))


def test_an_answered_deferral_is_listed_and_not_counted(tmp_path):
    from test_band_whole_lines import report

    ds = [dict(AI, pages=[1]), dict(AI, what='Table headers', topic='Tables', pages=[2])]
    for name, f, n in (('a', built(1), 1), ('b', built(1, no_page=1), 2)):
        (tmp_path / name).mkdir()
        md, rec = report(tmp_path / name, [], {}, {'structure_rules': f}, ds)
        g, html = rec['glance'], (tmp_path / name / 'run' / 'review.html').read_text(encoding='utf-8')
        assert (
            g['needs_person']['ai_deferrals'] == n
            and '- **The contents pages are tagged as ordinary lists.**: Rebuild them. The pipeline has since tagged PDF 1'
            in md
        )
        assert (
            len(g.get('answered') or []),
            'not counted' in md,
            'since answered by the pipeline, not counted (1)' in html,
        ) == ((1, True, True) if n == 1 else (0, False, False))
        assert (
            sum(x['kind'] == 'ai' for x in g['issues']) == n
            and f'({n} deferred by the AI' in md
            and ('1 more deferred by the AI and since answered by the pipeline, not counted' in md) == (n == 1)
        )


# ------------------------------------------------------------------ #227 (212b L4): deferrals about what the pipeline has since done or lists itself
def caps(moved=(), left=()):
    return {
        'drop_caps': {
            k: [{'page': p, 'letter': 'T', 'word': 'he', 'why': 'a tag there has its own language'} for p in ps]
            for k, ps in (('moved', moved), ('left', left))
        }
    }


CAPS = {
    'topic': 'OCR and Text',
    'what': 'Large decorative first letters at chapter openings are separated from the rest of their first word.',
    'why': 'The letter and the rest are read as two pieces; a person should repair the first word.',
    'pages': [4, 9],
}


def test_a_deferral_about_large_first_letters_is_answered_only_when_every_one_was_joined():
    ok = lambda log, d=CAPS: SR.answered({}, [{}, d], log) == {1}
    assert (
        ok(caps((4, 9)))
        and ok(caps((4, 9, 12), (12,)))
        and ok(caps((4, 9)), dict(CAPS, what='Drop caps are split from their words'))
    )
    assert (
        not ok(caps((4,)))
        and not ok(caps((4, 9), (9,)))
        and not ok(caps((4, 9)), dict(CAPS, page_range=[4, 5]))
        and not ok({})
        and not ok(None)
    )
    for why in (
        'Some letters are missing.',
        'The chapter titles are read last.',
        'The word is garbled.',
        'The heading needs a level.',
        'The letters are images.',
    ):
        assert not ok(caps((4, 9)), dict(CAPS, why=why)), why
    n = lambda log: SR.page_notes({}, [CAPS], None, log).get(0)
    assert n(caps((4, 9))) == (
        'The pipeline has since joined the large first letter to its paragraph on PDF 4 and PDF 9. '
        'This answers the item, so it is listed here and not counted.'
    )
    assert (
        n(caps((4,))) == 'The pipeline has since joined the large first letter to its paragraph on PDF 4.'
        and n(caps((), (4,))) is None
        and n(None) is None
    )


HEAD = {
    'topic': 'Page Furniture',
    'what': 'Running heads on these pages could not be told apart from real headings and were left visible.',
    'why': "The same words may be the section's own title; a person should hide or keep them.",
    'pages': [21, 30],
}


def heads_log(off=(21,), possible=(30,), text='Harbor Lights', numbers=()):
    return {
        'deferred': [
            {'what': 'x', 'pages': list(off), 'off_range': True},
            {'what': 'x', 'pages': list(possible), 'structure_rule': 'possible_heads'},
            {'what': 'x', 'pages': list(numbers), 'page_numbers': True},
            {'what': 'other', 'pages': [44], 'structure_rule': 'structure'},
        ],
        'band_rules': [{'rule': 1, 'outside': [{'page': p, 'text': text} for p in off]}],
    }


def test_a_deferral_about_running_heads_is_answered_only_when_each_page_is_listed():
    ok = lambda log, d=HEAD, f=None: SR.answered(f, [d], log) == {0}
    assert ok(heads_log()) and ok(heads_log((21, 30), ())) and ok(heads_log(), dict(HEAD, pages=[30]))
    assert (
        not ok(heads_log(possible=()))
        and not ok(heads_log(), dict(HEAD, pages=[21, 30, 44]))
        and not ok(heads_log(), dict(HEAD, pages=[]))
    )  # 44: another row's
    assert not ok(heads_log(), dict(HEAD, topic='Headings and Contents')) and not ok({}) and not ok(None)
    for why in (
        'Some are misread.',
        'A section heading is hidden on one of them.',
        'The running feet stay too.',
        'The reading order is wrong.',
        'One covers a figure.',
    ):
        assert not ok(heads_log(), dict(HEAD, why=why)), why
    # page numbers named too: the line on every page carries one, or the page is in the row for page numbers
    both = dict(HEAD, what='Running heads and page numbers on these pages were left visible.')
    maybe = {'maybe': [{'page': 30, 'zone': 'top', 'text': '14 Harbor Lights'}]}
    assert (
        not ok(heads_log(), both)
        and not ok(heads_log(text='Harbor Lights 5'), both)
        and ok(heads_log(text='Harbor Lights 5'), both, maybe)
    )
    assert ok(heads_log(numbers=(21, 30)), both) and not ok(heads_log(numbers=(21,)), both)
    said = "The pipeline's own check lists {} too and asks for the same decision, so this item is listed here and not counted."
    assert SR.page_notes(None, [HEAD, dict(HEAD, pages=[21])], None, heads_log()) == {
        0: said.format('these pages'),
        1: said.format('this page'),
    }


def test_a_deferral_about_a_bibliography_or_an_index_says_what_was_built_and_counts():
    log = {
        'backmatter': {
            'rebuilt': [
                {'kind': 'bib', 'entries': 12, 'pages': [40, 41]},
                {'kind': 'bib', 'entries': 8, 'pages': [60, 60]},
                {'kind': 'index', 'entries': 1, 'pages': [70, 72]},
            ]
        }
    }
    d = {
        'topic': 'Tables and Lists',
        'what': 'References are tagged as many small lists',
        'why': 'Check them.',
        'page_range': [39, 60],
    }
    n = lambda d: SR.page_notes({}, [d], None, log).get(0)
    assert (
        n(d)
        == 'The pipeline has since tagged 20 bibliography entries on PDF 40–41 and PDF 60, built from the printed lines.'
        and SR.answered({}, [d], log) == set()
    )
    assert n(dict(d, what='Bibliography and index entries run together', page_range=[41, 70])).endswith(
        'The pipeline has since tagged 1 index entry on PDF 70–72, built from the printed lines.'
    )
    assert (
        n(dict(d, page_range=[42, 59])) is None
        and n(dict(d, topic='OCR and Text')) is None
        and n(dict(d, what='Notes are split')) is None
    )


def test_the_sentence_about_a_bibliography_counts_the_entries_that_got_a_tag():
    """02c-F1: 307 printed entries and 305 tags read "tagged 307". A section that was built and then refused has no tags, so nothing is said of it."""
    d = {
        'topic': 'Tables and Lists',
        'what': 'References are tagged as many small lists',
        'why': 'Check them.',
        'page_range': [39, 60],
    }
    n = lambda bm: SR.page_notes({}, [d], None, {'backmatter': bm}).get(0)
    built = {'kind': 'bib', 'entries': 307, 'pages': [40, 60], 'not_tagged': 2}
    sec = {'kind': 'bib', 'entries': 305, 'pages': [40, 60]}
    said = 'The pipeline has since tagged 305 bibliography entries on PDF 40–60, built from the printed lines.'
    assert (
        n({'rebuilt': [built], 'sections': [sec]}) == said and n({'rebuilt': [built]}) == said
    )  # an older record without its sections
    assert (
        n({'rebuilt': [built], 'sections': []}) is None
        and n({'rebuilt': [built], 'sections': [{**sec, 'kind': 'index'}]}) is None
    )
    two = [
        {**sec, 'heading': 'Primary', 'entries': 5},
        {**sec, 'heading': 'Secondary', 'entries': 40},
    ]  # both start on PDF 40
    assert 'tagged 40 bibliography entries' in n(
        {'rebuilt': [{**built, 'heading': 'Secondary'}], 'sections': two[::-1]}
    )
    d['what'] = 'The index runs together'
    idx = {'kind': 'index', 'entries': 90, 'pages': [60, 62]}
    assert '90 index entries on PDF 60–62' in n({'rebuilt': [built, idx], 'sections': [sec, {**idx, 'entries': 95}]})


def test_bibliography_entries_without_a_tag_are_named_once():
    from lib import plainwhy

    a, b = {'page': 55, 'starts': 'Abe, K. 1998. Tales of'}, {'page': 63, 'starts': 'Baker, L. 2004. Old', 'pieces': 2}

    def what(loose, **f):
        rows = SR.rows(f, [], [], cite, cite_range, untagged=loose)[0]
        return (rows[0]['what'], rows[0]['pages']) if rows else None

    assert what([a]) == (
        'Structure to check: bibliography entries without a tag (1 on PDF 55, starting "Abe, K. 1998. Tales of")',
        [55],
    )
    assert what([b])[0].endswith('(1 on PDF 63, starting "Baker, L. 2004. Old", in 2 pieces)')
    assert what([a, b]) == (
        'Structure to check: bibliography entries without a tag (2 on PDF 55, PDF 63, the first starting "Abe, K. 1998. Tales of")',
        [55, 63],
    )
    assert what([]) is None and what([{'page': None, 'starts': 'x'}]) is None
    bare = [{'page': 55, 'kind': 'bibliography'}]  # the page has no entry tag at all: named for that, once
    assert what([a], backmatter=bare) == ('Structure to check: bibliography pages with no entry tags (PDF 55)', [55])
    assert what([a, b], backmatter=bare) == (
        'Structure to check: bibliography pages with no entry tags (PDF 55); bibliography entries without a tag (1 on PDF 63, starting "Baker, L. 2004. Old", in 2 pieces)',
        [55, 63],
    )
    assert what([a], backmatter=[{'page': 55, 'kind': 'index'}])[0].count('PDF 55') == 2
    assert 'as a bibliography entry, with all its lines in one tag' in plainwhy.structure_to_do(
        what([a])[0]
    ) and 'with all its lines' not in plainwhy.structure_to_do(what([a], backmatter=bare)[0])


def test_the_report_lists_an_entry_without_a_tag(tmp_path):
    from test_band_whole_lines import report

    md, rec = report(
        tmp_path,
        [],
        {'backmatter': {'untagged_entries': [{'page': 2, 'starts': 'Abe, K. 1998. Tales of'}]}},
        {'structure_rules': {'maybe': []}},
    )
    assert 'bibliography entries without a tag (1 on PDF 2, starting "Abe, K. 1998. Tales of")' in md
    assert [r['pages'] for r in rec['apply']['deferred'] if r.get('structure_rule') == 'structure'] == [[2]]


def test_the_report_and_the_overview_agree_on_what_was_answered(tmp_path):
    """A record made before the report compared the two keeps its count and its sentences."""
    from test_band_whole_lines import report
    from lib import glance

    d = dict(HEAD, pages=[1])
    f = {'maybe': [{'page': 1, 'zone': 'top', 'text': 'Harbor Lights'}]}
    row = {
        'what': 'Possible running heads still read aloud: "Harbor Lights" on PDF 1',
        'why': 'Mark it as decoration only if it is a running head',
        'pages': [1],
        'structure_rule': 'possible_heads',
    }
    md, rec = report(
        tmp_path,
        [],
        {'deferred': [row]},
        {'structure_rules': f},
        [d, dict(AI, what='Table headers', topic='Tables', pages=[2])],
    )
    g = rec['glance']
    assert (
        g['needs_person']['ai_deferrals'] == 1
        and [x['pages'] for x in g['answered']] == [[1]]
        and 'own check lists this page too' in md
    )
    old = json.loads(json.dumps(rec))
    del old['apply']['rows_answer']
    assert glance.glance(old, None, {}, [], sections=old['sections'])['needs_person']['ai_deferrals'] == 2


# ------------------------------------------------------------------ #227 (184e): a note marked with a star
STARRED = '* See the letters of the harbor master, 1901.'


def star_page(n, chains, text=STARRED, at=0.86, gap=0.04, owner='P', lines=14):
    """A body page through page_entry() itself: lines 13 pt apart, then the starred line and one line under it."""
    ls = [('Body text of the page goes on here.', 0.10 + 0.0165 * i) for i in range(lines)] + [
        (text, at),
        ('and the papers kept beside them.', at + 0.0165),
    ]
    if gap < 0.03:
        ls[lines - 1] = (ls[lines - 1][0], at - gap)
    rows = [
        [round(t * 792, 2), round(t * 792, 2) + 10, glyphs(s, 72, round(t * 792, 2), k + 1)]
        for k, (s, t) in enumerate(ls)
    ]
    for k, (s, _) in enumerate(ls):
        chains[(n, k + 1)] = [owner if s == text else 'P', 'Document']
    return SR.page_entry(rows, n, 0, 792.0)


def starred(ps, ch, **k):
    f = book(ps, ch)
    rows, _ = SR.rows(f, [], [], cite, cite_range, **k)
    return f['starred'], [r for r in rows if r['structure_rule'] == 'starred']


def test_a_deferral_about_the_reading_order_is_answered_only_when_no_page_is_in_doubt():
    """#227: the AI saw the book before the changes. The sentence is said only when it is true of every page the deferral names."""
    found = {'column_order': {'in_order': [3, 4, 5, 9], 'in_doubt': [12]}}
    ai = lambda what='The columns of many pages look run together.', topic='Reading Order', **k: [
        dict({'topic': topic, 'what': what}, **k)
    ]
    said = lambda *a, **k: SR.page_notes(found, ai(*a, **k)).get(0)
    all_ = (
        "In the finished PDF, the pipeline's check found {} printed in columns and read down one column, then the next"
    )
    assert said(page_range=[2, 11]) == all_.format('4 of these pages') + ', and found no columns on the others.'
    assert said(pages=[3, 4]) == all_.format('these pages') + '.' and said(pages=[9]) == all_.format('this page') + '.'
    for k in (
        dict(page_range=[2, 12]),
        dict(pages=[2]),
        dict(),
        dict(pages=[3], topic='Tables'),
        dict(pages=[3], what='A sidebar is read after the chapter.'),
    ):
        assert said(**k) is None, k
    assert SR.page_notes({}, ai(pages=[3])) == {}  # a record made before this check


def test_starred_notes_on_five_pages_are_one_row_and_on_four_none():
    ch = {}
    ps = [
        star_page(n, ch) if n % 4 == 0 else star_page(n, ch, text='Plain text at the foot of the page')
        for n in range(1, 21)
    ]
    pages_, rows = starred(ps, ch)
    assert (
        pages_ == [4, 8, 12, 16, 20]
        and [r['pages'] for r in rows] == [pages_]
        and rows[0]['what'].startswith('Notes marked * on 5 pages are not tagged as notes: PDF 4')
    )
    assert (
        'footnote' not in (rows[0]['what'] + rows[0]['why']).lower()
        and topics.for_exec(rows[0]['what']) == 'Tags and Structure'
    )
    assert (
        starred(ps[:19], ch)[1] == [] and starred(ps, ch, apart_from={20})[1] == []
    )  # four pages; a bibliography's page


def foot_page(
    n,
    ch,
    word='The count was kept at the gate.*',
    note=STARRED,
    size=8,
    after=(),
    at=690,
    owner='P',
    word_owner='P',
    columns=False,
    lines=14,
):
    """A body page with a word that carries a star, and a starred line at its foot, no wider apart than the lines above."""
    rows = [
        [80 + 13 * k, 90 + 13 * k, glyphs('Body text of the page goes on here.', 72, 80 + 13 * k, k + 1)]
        for k in range(lines)
    ]
    y = at - 13 * (len(after) + 1)
    w = glyphs(word, 72, y, 50)
    if columns:
        w += glyphs('1,204', 330, y, 50)
    rows.append([y, y + 10, w])
    for k, (t, s) in enumerate(((note, size), *after)):
        y += 13
        rows.append([y, y + s, glyphs(t, 72, y, 60 + k, size=s)])
    for m in range(1, 80):
        ch[(n, m)] = [owner if m == 60 else word_owner if m == 50 else 'P', 'Document']
    return SR.page_entry(rows, n, 0, 792.0)


def foot(**k):
    ch = {}
    ps = [
        star_page(n, ch, text='Plain text at the foot of the page') if n != 5 else foot_page(n, ch, **k)
        for n in range(1, 11)
    ]
    return starred(ps, ch)[1]


def test_a_sure_starred_footnote_is_listed_on_any_number_of_pages():
    """212b: a word on the page carries the star, and the note stands at the foot, in no larger type under it."""
    (r,) = foot()
    assert r['pages'] == [5] and r['what'] == 'Notes marked * on 1 page are not tagged as notes: PDF 5'
    assert (
        foot(after=[('and the papers kept beside them.', 8)])
        and foot(word='The gate* was kept.')
        and foot(word='“The gate.”* It was kept.')
    )
    ch = {}
    ps = [
        foot_page(n, ch) if n < 3 else star_page(n, ch, text='Plain text at the foot of the page') for n in range(1, 11)
    ]
    assert starred(ps, ch)[1][0]['what'] == 'Notes marked * on 2 pages are not tagged as notes: PDF 1, PDF 2'
    assert starred(ps, ch, apart_from={1, 2})[1] == []


def test_what_is_not_a_sure_starred_footnote():
    """215r condition 5: a table's note at the foot of the page, also when the star stands both in the table and in its note."""
    for k in (
        dict(word='The count was kept at the gate.'),  # no word carries the star
        dict(word_owner='Table'),
        dict(columns=True),
        dict(owner='Table'),  # a table's star, by its tag or by its columns
        dict(word='Total boats*', columns=True),
        dict(word='Total boats*', word_owner='Table'),
        dict(after=[('The harbor was built in a single year.', 10)]),  # larger type under it: the text goes on
        dict(note='* H 4'),
        dict(note='* See 4'),
        dict(owner='Note'),
        dict(at=560),
        dict(lines=4),
        dict(word='2 * 3 were kept'),
    ):
        assert foot(**k) == [], k


def test_a_starred_note_set_so_tight_that_its_lines_read_as_one():
    ch = {}
    ps = []
    for n in range(1, 9):
        rows = [
            [80 + 13 * k, 90 + 13 * k, glyphs('Body text of the page goes on here.', 72, 80 + 13 * k, k + 1)]
            for k in range(24)
        ]
        rows.append(
            [
                420,
                435,
                glyphs(STARRED, 72, 420, 25, size=6) + glyphs('and the papers kept beside them.', 70, 426, 26, size=6),
            ]
        )
        rows.append([460, 470, glyphs(str(n), 72, 460, 27)])
        for k in range(1, 28):
            ch[(n, k)] = ['P', 'Document']
        ps.append(SR.page_entry(rows, n, 0, 792.0))
    assert starred(ps, ch)[0] == list(range(1, 9))


def test_what_is_not_a_starred_note():
    """189r C6: a mark with no words after it, and one a Note tag already holds; and never a numbered line."""
    for k in (
        dict(text='*H'),
        dict(text='* * *'),
        dict(text='* H 4'),
        dict(owner='Note'),
        dict(text='4 See the letters of the harbor master, 1901.'),
        dict(at=0.30, lines=11),
        dict(gap=0.0165),
        dict(lines=4),
    ):
        ch = {}
        ps = [star_page(n, ch, **k) for n in range(1, 9)]
        assert starred(ps, ch) == ([], []), k
    for t in (
        '** See the letters of the harbor master.',
        '*“See the letters of the harbor.”',
        '* * Letters of the harbor master.',
    ):
        ch = {}
        assert len(starred([star_page(n, ch, text=t) for n in range(1, 9)], ch)[0]) == 8, t
