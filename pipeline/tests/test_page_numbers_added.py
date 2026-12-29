"""#227 (271b part 1, 271r): the page numbers that the AI's page-number rule missed and that the book itself confirms are hidden with the rule. Every
book is made up: 30 pages with a page number each, most of them hidden before, some for the rule, some that nothing hid.

    python -m pytest tests/test_page_numbers_added.py -q
"""

import json, os, shutil, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import carryover, morenumbers as M, workorder_check
from test_band_rules import book, apply, artifacts, BODY  # noqa: E402
from test_carryover import BOOK, book_sides  # noqa: E402
from test_keeplines import AI  # noqa: E402

NUM = {'label': 'page number', 'regex': r'\d{1,3}', 'band': 'bottom', 'pages': [5, 6], 'type': 'Pagination'}
OPEN = (12, 13, 20)
DAY = '2026-12-20'


def numbered(
    tmp_path, kinds=None, n=30, y=30, plus=40, body='Body text of the page.', labels=False, name='s', other=None
):
    """n pages, each with the number p + plus at the foot (y): hidden before, or on a page of kinds: a tag's type ('P', 'H2'), 'with' (the last piece
    of the text's tag), 'first' (its first piece), 'list' (the last piece of a list's item), 'item' (alone in one), 'no' (no number). other: {page: a run more}."""
    kinds = dict.fromkeys((5, 6, *OPEN), 'P') if kinds is None else kinds
    pages, tree = [], []
    for p in range(1, n + 1):
        k = kinds.get(p, 'art')
        t = body if isinstance(body, str) else body(p)
        num = ('art' if k == 'art' else 0, str(p + plus), 290, y, None)
        runs = (
            [(9, t, 72, 600, None)]
            + ([] if k == 'no' else [num])
            + [(7, x, 72, 760, None) for x in [(other or {}).get(p)] if x]
        )
        pages.append(runs)
        item = lambda ks: ('L', p, [('el', ('LI', p, [('el', ('LBody', p, ks))]))])
        tree += ([('P', p, [7])] if len(runs) == 3 or k == 'no' and len(runs) == 2 else []) + (
            [('P', p, [9, 0])]
            if k == 'with'
            else [('P', p, [0, 9])]
            if k == 'first'
            else [item([9, 0])]
            if k == 'list'
            else [('P', p, [9]), item([0])]
            if k == 'item'
            else [('P', p, [9])] + ([] if k in ('art', 'no') else [(k, p, [0])])
        )
    path = book(str(tmp_path / f'{name}.pdf'), pages, tree)
    if labels:
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            pdf.Root.PageLabels = pikepdf.Dictionary(
                Nums=pikepdf.Array([0, pikepdf.Dictionary(S=pikepdf.Name.D, St=plus + 1)])
            )
            pdf.save(path, deterministic_id=True)
    return path


def pages_of(rows):
    return [x['page'] for x in rows or []]


def said(log):
    return {k: pages_of(v) for k, v in (log.get('page_numbers') or {}).items() if k != 'rules'}


def entry(numbers, choice='hide', **more):
    return {'id': 'n1', 'rule': 1, 'choice': choice, 'numbers': numbers, 'by': 'Kim', 'on': DAY, **more}


def shown(tmp_path, monkeypatch, src, rules=(NUM,)):
    return apply(tmp_path, src, list(rules), monkeypatch, name='trial')[0]['page_numbers']['added']


def spoken(out, page):
    """The MCIDs that a tag of this page holds."""
    with pikepdf.open(out) as pdf:
        a = pdf.Root.StructTreeRoot.ParentTree.Nums[2 * page - 1]
        return [i for i, x in enumerate(a) if isinstance(x, pikepdf.Dictionary)]


def test_the_numbers_the_rule_missed_are_hidden_with_it(tmp_path, monkeypatch):
    log, out = apply(tmp_path, numbered(tmp_path), [NUM], monkeypatch)
    rows = log['page_numbers']['added']
    assert (
        said(log) == {'added': [*OPEN], 'by_rule': [5, 6]}
        and all(artifacts(out, p) == 1 and spoken(out, p) == [9] for p in range(1, 31))
        and not log['failed']
    )
    assert [(x['text'], x['edge'], x['way'], x['rule'], x.get('fits')) for x in rows] == [
        (str(p + 40), 'bottom', 'hidden', 1, True) for p in OPEN
    ]
    assert log['page_numbers']['rules'] == dict.fromkeys(
        ('1', 'r1'), {'already': 25, 'labels': False}
    )  # r1: the same numbers, should the rule be rejected
    (b,) = log['band_rules']
    assert b['hidden'] == {'5': 1, '6': 1} and not log.get('hidden_odd')  # the rule's own count stays its own
    with pikepdf.open(out) as pdf:
        assert [str(k.S) for k in pdf.Root.StructTreeRoot.K[0].K] == ['/P'] * 30  # no empty tag is left


def test_the_switch_turns_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv('APPLY_MORE_NUMBERS', 'off')
    log, out = apply(tmp_path, numbered(tmp_path), [NUM], monkeypatch)
    assert 'page_numbers' not in log and [p for p in range(1, 31) if not artifacts(out, p)] == [*OPEN]


@pytest.mark.parametrize('kind', ['with', 'first', 'list'])
def test_only_the_numbers_own_piece_leaves_a_tag_with_text(tmp_path, monkeypatch, kind):
    log, out = apply(
        tmp_path,
        numbered(tmp_path, {5: 'P', 6: 'P', 12: kind}, y=30 if kind != 'first' else 760),
        [dict(NUM, band='bottom' if kind != 'first' else 'top')],
        monkeypatch,
    )
    assert said(log)['added'] == [12] and spoken(out, 12) == [9] and artifacts(out, 12) == 1


def test_a_number_alone_in_a_list_leaves_no_empty_list(tmp_path, monkeypatch):
    log, out = apply(tmp_path, numbered(tmp_path, {5: 'P', 6: 'P', 12: 'item'}), [NUM], monkeypatch)
    assert said(log)['added'] == [12]
    with pikepdf.open(out) as pdf:
        assert {str(k.S) for k in pdf.Root.StructTreeRoot.K[0].K} == {'/P'}


def test_a_number_at_the_other_edge_than_the_rules(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, numbered(tmp_path, dict.fromkeys(OPEN, 'P'), y=760), [NUM], monkeypatch)
    assert [(x['page'], x['edge'], x.get('fits')) for x in log['page_numbers']['added']] == [
        (p, 'top', None) for p in OPEN
    ]


def test_a_number_in_a_heading_stays_unless_the_order_takes_the_heading_away(tmp_path, monkeypatch):
    src = numbered(tmp_path, {5: 'P', 6: 'P', 12: 'H2', 13: 'P'})
    log, out = apply(tmp_path, src, [NUM], monkeypatch)
    assert (
        said(log)['added'] == [13]
        and [(x['page'], x['why']) for x in log['page_numbers']['left']] == [(12, 'it is in a heading')]
        and 0 in spoken(out, 12)
    )
    with pikepdf.open(src) as pdf:
        (h,) = [k for k in pdf.Root.StructTreeRoot.K[0].K if str(k.S) == '/H2']
        obj = f'{h.objgen[0]} {h.objgen[1]}'
    log, _ = apply(
        tmp_path, src, [NUM], monkeypatch, name='p', retype=[{'obj': obj, 'type': 'P', 'why': 'a page number'}]
    )
    assert said(log)['added'] == [12, 13]


def test_the_number_of_the_first_chapter_stays(tmp_path, monkeypatch):
    """Chapter 1 opens page 1, and a page that opens a chapter often has no page number: its "1" counts like the hidden page numbers after it, but the numbers at its
    height are those of the other chapters."""
    opens = {1: 1, 9: 2, 20: 3, 27: 4}
    pages, tree = [], []
    for p in range(1, 31):
        n = (
            (0, str(opens[p]), 290, 700, {'_size': 20})
            if p in opens
            else (0 if p in (5, 6, 12) else 'art', str(p), 290, 30, None)
        )
        pages.append([(9, 'Body text of the page.', 72, 600, None), n])
        tree += [('P', p, [0])] * (n[0] == 0) + [('P', p, [9])]
    log, out = apply(tmp_path, book(str(tmp_path / 'c.pdf'), pages, tree), [NUM], monkeypatch)
    assert said(log)['added'] == [12] and all(spoken(out, p) == [0, 9] for p in opens)


def test_the_ais_own_hiding_confirms_nothing(tmp_path, monkeypatch):
    """A catalogue that numbers one entry a page, a hymn book, or any book where nothing was hidden before: the rule hides what it names and no more. The others are
    only offered, as numbers that nothing confirms."""
    src = numbered(tmp_path, dict.fromkeys(range(1, 31), 'P'))
    log, out = apply(tmp_path, src, [dict(NUM, pages=[3, 30])], monkeypatch)
    assert (
        said(log)['offered'] == [1, 2]
        and 'added' not in log['page_numbers']
        and [p for p in range(1, 31) if not artifacts(out, p)] == [1, 2]
    )
    log, _ = apply(
        tmp_path,
        src,
        [dict(NUM, pages=[5, 5]), dict(NUM, pages=[9, 9]), dict(NUM, pages=[14, 14])],
        monkeypatch,
        name='three',
    )
    assert 'added' not in log['page_numbers'] and {x['group'] for x in log['page_numbers']['offered']} == {'unsure'}


def test_numbers_after_a_word_confirm_nothing(tmp_path, monkeypatch):
    """A law: hidden heads "Art. 12", and articles 1, 2, 3 alone at the top of other pages."""
    pages = [
        [BODY, ('art', f'Art. {p}', 72, 760, None)] if p not in OPEN else [BODY, (0, str(p), 72, 760, None)]
        for p in range(1, 31)
    ]
    src = book(
        str(tmp_path / 'law.pdf'),
        pages,
        [x for p in range(1, 31) for x in ([('P', p, [0])] if p in OPEN else []) + [('P', p, [9])]],
    )
    assert 'page_numbers' not in apply(tmp_path, src, [NUM], monkeypatch)[0]


def test_no_rule_for_page_numbers_hides_no_number(tmp_path, monkeypatch):
    """They are only offered (test_page_numbers_still_read.py). A rule for something else that hides some of them is named with these, for the day it is rejected."""
    for rule, own in (
        (dict(NUM, label='chapter number'), [5, 6]),
        (dict(NUM, label='running head', regex=r'Chapter One \d+'), []),
    ):
        log, _ = apply(tmp_path, numbered(tmp_path), [rule], monkeypatch)
        rows = log['page_numbers']
        assert said(log) == {**({'by_rule': own} if own else {}), 'offered': [p for p in (5, 6, *OPEN) if p not in own]}
        assert all(x['group'] == 'sure' for x in rows['offered']) and all(
            (x['group'], x['rule']) == ('sure', 1) for x in rows.get('by_rule', [])
        )


def test_page_labels_confirm_and_are_named(tmp_path, monkeypatch):
    kinds = {p: 'art' if p <= 5 else 'P' for p in range(1, 31)}
    log, _ = apply(tmp_path, numbered(tmp_path, kinds, labels=True), [dict(NUM, pages=[6, 7])], monkeypatch)
    assert said(log) == {'added': [*range(8, 31)], 'by_rule': [6, 7]} and log['page_numbers']['rules'] == dict.fromkeys(
        ('1', 'r1'), {'already': 5, 'labels': True}
    )


def test_what_stands_at_the_other_edge_is_said(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, numbered(tmp_path, other={12: 'Songs of the Sea'}), [NUM], monkeypatch)
    assert {x['page']: x.get('across') for x in log['page_numbers']['added']} == {
        12: 'Songs of the Sea',
        13: None,
        20: None,
    }


def test_a_drawing_that_several_pages_share_is_refused(tmp_path, monkeypatch):
    src = numbered(tmp_path, {5: 'P', 6: 'P', 12: 'no', 13: 'no', 20: 'P'})
    with pikepdf.open(
        src, allow_overwriting_input=True
    ) as pdf:  # the number of PDF 12, in a form that PDF 12 and PDF 13 draw
        st = pdf.Root.StructTreeRoot
        doc = st.K[0]
        form = pdf.make_stream(b'/Span <</MCID 0>> BDC BT /F1 10 Tf 290 30 Td (52) Tj ET EMC')
        form.Type, form.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
        form.BBox = [0, 0, 612, 792]
        form.StructParents = 30
        form.Resources = pikepdf.Dictionary(Font=pdf.pages[0].obj.Resources.Font)
        el = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pdf.pages[11].obj)
        )
        el.K = pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=pdf.pages[11].obj, Stm=form, MCID=0)])
        doc.K.append(el)
        st.ParentTree.Nums.append(30)
        st.ParentTree.Nums.append(pdf.make_indirect(pikepdf.Array([el])))
        st.ParentTreeNextKey = 31
        for p in (12, 13):
            pg = pdf.pages[p - 1]
            pg.obj.Resources.XObject = pikepdf.Dictionary(Fx=form)
            pg.obj.Contents = pdf.make_stream(pg.obj.Contents.read_bytes() + b'\n/Fx Do\n')
        pdf.save(src, deterministic_id=True)
    log, _ = apply(tmp_path, src, [NUM], monkeypatch)
    left = {x['page']: x['why'] for x in log['page_numbers'].get('left', [])}
    assert said(log)['added'] == [20] and 12 in left, log['page_numbers']


# ------------------------------------------------------------------ after a review: what a person saw and approved
def test_after_a_review_only_what_a_person_approved_is_hidden(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    rows = [M.spec(x) for x in shown(tmp_path, monkeypatch, src)]
    log, out = apply(tmp_path, src, [NUM], monkeypatch, reviewed_by='Lee')
    assert said(log) == {'offered': [*OPEN], 'by_rule': [5, 6]} and not artifacts(
        out, 12
    )  # nobody was asked, or the tick was cleared
    log, out = apply(tmp_path, src, [NUM], monkeypatch, reviewed_by='Lee', page_numbers=[entry(rows)])
    assert said(log) == {'added': [*OPEN], 'by_rule': [5, 6]} and {
        (x['by'], x['on']) for x in log['page_numbers']['added']
    } == {('Kim', DAY)}
    log, _ = apply(
        tmp_path, src, [NUM], monkeypatch, reviewed_by='Lee', page_numbers=[entry(rows[:1]), entry(rows[1:], 'leave')]
    )
    assert (
        said(log) == {'added': [12], 'offered': [13, 20], 'by_rule': [5, 6]}
        and log['page_numbers']['offered'][0]['by'] == 'Kim'
    )


def test_a_draft_hides_only_what_a_person_approved_so_far(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    rows = [M.spec(x) for x in shown(tmp_path, monkeypatch, src)]
    monkeypatch.setenv('APPLY_DRAFT', '1')  # built during a review: the order isn't signed yet
    log, out = apply(tmp_path, src, [NUM], monkeypatch)
    assert said(log) == {'offered': [*OPEN], 'by_rule': [5, 6]} and not artifacts(out, 12)
    log, _ = apply(tmp_path, src, [NUM], monkeypatch, page_numbers=[entry(rows)])
    assert said(log) == {'added': [*OPEN], 'by_rule': [5, 6]}


def test_an_approved_number_that_is_not_there_is_listed(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    rows = [M.spec(x) for x in shown(tmp_path, monkeypatch, src)]
    rows[0]['text'] = '555'
    rows[1]['at'] += 20
    log, _ = apply(tmp_path, src, [NUM], monkeypatch, reviewed_by='Lee', page_numbers=[entry(rows)])
    assert said(log) == {'added': [20], 'offered': [12, 13], 'by_rule': [5, 6], 'left': [12, 13]} and {
        x['why'] for x in log['page_numbers']['left']
    } == {M.CHANGED}


@pytest.mark.parametrize(
    'more, why',
    [({'by': ' '}, M.NOBODY), ({'choice': 'maybe'}, 'neither'), ({'numbers': [{'page': 12}]}, 'without the page')],
)
def test_an_entry_that_cannot_be_used_is_refused_and_logged(tmp_path, monkeypatch, more, why):
    src = numbered(tmp_path)
    rows = [M.spec(x) for x in shown(tmp_path, monkeypatch, src)]
    log, _ = apply(
        tmp_path, src, [NUM], monkeypatch, reviewed_by='Lee', page_numbers=[entry(**{'numbers': rows, **more})]
    )
    assert said(log)['offered'] == [*OPEN] and any(x['op'] == M.KEY and why in x['why'] for x in log['rejected'])


def test_a_rejected_rule_hides_nothing_more(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    rows = [M.spec(x) for x in shown(tmp_path, monkeypatch, src)]
    log, out = apply(tmp_path, src, [], monkeypatch, reviewed_by='Lee', page_numbers=[entry(rows)])
    assert list(said(log)) == ['offered'] and not artifacts(out, 12)


def test_a_number_a_person_keeps_readable_is_neither_hidden_nor_offered(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    x = shown(tmp_path, monkeypatch, src)[0]
    keep = [{'id': 'k', **M.spec(x), 'choice': 'keep', 'by': 'Kim', 'on': DAY}]
    for more in ({}, {'reviewed_by': 'Lee'}):
        log, out = apply(tmp_path, src, [NUM], monkeypatch, keep_lines=keep, **more)
        rows = said(log)
        assert not artifacts(out, 12) and 12 not in sum(rows.values(), [])


# ------------------------------------------------------------------ the work order, an edited PDF and the report
def test_the_ai_cannot_write_an_entry():
    it = entry([{'page': 2, 'text': '42', 'edge': 'bottom', 'at': 30.0}])
    wo = {'schema': 'workorder/0.2', M.KEY: [it], 'artifacts': {'text_rules': [], M.KEY: [it]}}
    dg = {'source': {'pages': 9}, 'figures': [], 'elements': [], 'headings': [], 'styles': {}}
    said_ = workorder_check.check(wo, dg, set(), set())
    assert M.KEY not in wo and M.KEY not in wo['artifacts'] and len([x for x in said_ if M.KEY in str(x)]) == 2


def test_an_edited_original_brings_the_choices_with_their_pages(tmp_path):
    b, e = book_sides(tmp_path, ['A new cover'] + BOOK)
    n = lambda p: {'page': p, 'text': str(p + 40), 'edge': 'bottom', 'at': 30.0}
    wo, c = carryover.carry({**AI, M.KEY: [entry([n(3), n(5)]), entry([n(4)], 'leave'), 'x']}, b, e)
    assert [(it['choice'], [x['page'] for x in it['numbers']], it['by'], it['on']) for it in wo[M.KEY]] == [
        ('hide', [4, 6], 'Kim', DAY),
        ('leave', [5], 'Kim', DAY),
    ] and M.KEY in c['keys']
    assert [x['key'] for x in c['not_carried']] == [M.KEY]
    b, e = book_sides(tmp_path, BOOK[:4] + BOOK[5:])
    wo, c = carryover.carry({**AI, M.KEY: [entry([n(3), n(5)])]}, b, e)
    assert [x['page'] for x in wo[M.KEY][0]['numbers']] == [3]
    (x,) = c['not_carried']
    assert x['page'] == 5 and x['label'] == '1 additional page number that a person chose to hide, on PDF 5'
    dropped = []
    wo = {M.KEY: [entry([n(3)]), entry([n(99)]), entry([n(3)], by='')]}
    M.check_carried(wo, 9, lambda *a: dropped.append(a))
    assert len(wo[M.KEY]) == 1 and len(dropped) == 2


def test_on_an_edited_pdf_the_earlier_choices_hold(tmp_path, monkeypatch):
    """A choice comes only with an edited original (lib/carryover.py). What an edited result already hides confirms nothing."""
    src = numbered(tmp_path)
    rows = [M.spec(x) for x in shown(tmp_path, monkeypatch, src)]
    go = lambda path, **more: apply(tmp_path, path, [NUM], monkeypatch, role='handedit', **more)[0]
    assert 'page_numbers' not in go(src)
    assert said(go(src, page_numbers=[entry(rows[:1]), entry(rows[1:], 'leave')])) == {
        'added': [12],
        'offered': [13, 20],
        'by_rule': [5, 6],
    }
    d = tmp_path / '_handedit'
    d.mkdir()
    shutil.copy(src, d / 'input.pdf')
    for base, more in (('output', {}), ('original', {'added': [*OPEN], 'by_rule': [5, 6]})):
        (d / 'hand_edit.json').write_text(json.dumps({'base': base}))
        assert said(go(d / 'input.pdf')) == more


def test_the_report_names_each_number_once(tmp_path):
    n = lambda *ps, **more: [
        {'page': p, 'text': str(p + 40), 'edge': 'bottom', 'at': 30.0, 'rule': 1, **more} for p in ps
    ]
    say = lambda **kw: M.report(kw, lambda p: f'PDF {p}', lambda ps: 'PDF ' + ', '.join(map(str, ps)))
    kim = {'by': 'Kim', 'on': DAY}
    first = say(added=n(12, 13, **kim))[0]
    assert first.startswith(f'2 additional page numbers hidden, approved by Kim on {DAY}: PDF 12, 13. ')
    assert say(added=n(12))[0].startswith('1 additional page number hidden, not yet approved by a person: PDF 12. ')
    assert say(offered=n(20)) == ['1 page number still read aloud: offered, not hidden, on PDF 20.']
    assert say(offered=n(20, 21, **kim)) == [
        '2 page numbers still read aloud: Kim chose to let screen readers read them, on PDF 20, 21.'
    ]
    assert (
        say(left=n(5, 6, why=M.CHANGED, **kim)) == [f'2 page numbers not hidden: {M.CHANGED} (PDF 5 "45"; PDF 6 "46").']
        and say() == []
        and M.report({}, None, None) == []
    )
