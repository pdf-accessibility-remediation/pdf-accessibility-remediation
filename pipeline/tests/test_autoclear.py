"""#227 (wave C2): the few decisions that the file itself proves are applied without a person's choice (lib/autoclear.py), listed with their evidence, and
taken back by any person at any time. They are never counted as approved, nor as accepted without review. Made-up pages, no book content.

    python -m pytest tests/test_autoclear.py -q
"""

import copy, json, os, re, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import autoclear as A, morenumbers
from review import core, sessions
from test_band_rules import apply  # noqa: E402
from test_hidden_lines_list import PAGE, drawn, ran  # noqa: E402
from test_page_numbers_added import NUM, numbered  # noqa: E402
import test_review_sessions as S  # noqa: E402
from test_review_draft import FINISH, call, start  # noqa: E402
from test_review_two_windows import node, windows  # noqa: E402
from test_synthetic import figure_pdf, run  # noqa: E402

BAR = 'document.display_doc_title'
RULE = dict(NUM, pages=[5, 6, 12, 13, 20])


def item(kind, ai, n=0):
    return next(
        it
        for it in core.build_items(
            {'artifacts': {kind: [None] * n + [ai]}} if n else {'artifacts': {kind: [ai]}}, {'source': {'pages': 30}}
        )
        if it['key'] == 'artifacts'
    )


# ------------------------------------------------------------------ the title bar
@pytest.mark.parametrize(
    'ai, last, clear',
    [
        (True, None, True),
        (False, None, False),
        ('true', None, False),
        (1, None, False),
        (None, None, False),
        (True, {'apply': {'a': 1}, 'verify': {'doc': {'DisplayDocTitle': False}}}, False),
        (True, {'apply': {'a': 1}, 'verify': {'doc': {'DisplayDocTitle': True}}}, True),
    ],
)
def test_the_title_bar_is_cleared_only_by_a_literal_true_that_the_result_bears_out(ai, last, clear):
    why = {}
    got = A.evidence(
        [{'id': BAR, 'key': 'document', 'loc': ['document', 'display_doc_title'], 'ai': ai, 'before': None}],
        {},
        {},
        {},
        last=last,
        why=why,
    )
    assert (BAR in got) == clear and (BAR in why) != clear and (not clear or got[BAR]['fixed'] is True)


# ------------------------------------------------------------------ a blank picture
def picture(path, mark=False, text=False, alt=None, link=False, gray=False):
    """One page with one tagged picture, white in every pixel unless something is asked for."""
    pdf = pikepdf.new()
    pg = pdf.add_blank_page(page_size=(200, 300))
    data = bytearray(b'\xff' * 20 * 30)
    if mark:
        data[311] = 0
    if gray:
        data = bytearray(b'\xf0' * 600)
    im = pdf.make_stream(bytes(data))
    im.update(
        pikepdf.Dictionary(
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Image,
            Width=20,
            Height=30,
            ColorSpace=pikepdf.Name.DeviceGray,
            BitsPerComponent=8,
        )
    )
    f = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)
    pg.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(I0=im), Font=pikepdf.Dictionary(F1=f))
    pg.obj.StructParents = 0
    pg.obj.Contents = pdf.make_stream(
        b'/Figure <</MCID 0>> BDC q 200 0 0 300 0 0 cm /I0 Do Q EMC\n'
        + (b'BT /F1 9 Tf 20 20 Td (A note) Tj ET\n' if text else b'')
    )
    if link:
        pg.obj.Annots = pikepdf.Array(
            [
                pdf.make_indirect(
                    pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[0, 0, 9, 9])
                )
            ]
        )
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.Document, P=st))
    fig = pdf.make_indirect(
        pikepdf.Dictionary(S=pikepdf.Name.Figure, P=doc, Pg=pg.obj, K=0, **({'Alt': alt} if alt else {}))
    )
    doc.K = pikepdf.Array([fig])
    st.K = doc
    st.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Array([fig])])))
    pdf.Root.StructTreeRoot = st
    pdf.save(path)
    return '%d %d' % fig.objgen


def cleared(path, obj, ai=None, label='Blank page background'):
    it = item('elements', {'obj': obj, 'label': label})
    it['page'] = 1
    return it['id'] in A.evidence([it], {}, ai or {'artifacts': {'elements': [{'obj': obj}]}}, {}, str(path))


def obj_of(path):
    with pikepdf.open(path) as pdf:
        return '%d %d' % pdf.Root.StructTreeRoot.K.K[0].objgen


def test_a_picture_that_is_white_everywhere_and_alone_on_its_page_is_cleared(tmp_path):
    p = tmp_path / 'a.pdf'
    picture(p)
    assert cleared(p, obj_of(p))


def test_the_result_lists_the_pictures_it_hid(tmp_path, monkeypatch):
    p = tmp_path / 'a.pdf'
    picture(p)
    o = obj_of(p)
    b = [{'id': f'artifacts.elements:{o}', 'rule': A.BLANK}]
    log, _ = apply(tmp_path, p, [], monkeypatch, elements=[{'obj': o, 'label': 'Blank page background'}])
    assert log['artifact_elements'] == [o] and [x['obj'] for x in log['hidden_pictures']] == [o]
    before = {k: v for k, v in log.items() if k != 'hidden_pictures'}  # a result from before the pictures were listed
    assert A.reconcile(b, before, {}) == [] and 'unknown' in A.reconcile(b, log, {})[0][1]
    with pikepdf.open(p) as pdf:
        other = '%d %d' % pdf.Root.StructTreeRoot.K.objgen
    log, _ = apply(tmp_path, p, [], monkeypatch, 'other', elements=[{'obj': other, 'label': 'x'}])
    assert log['artifact_elements'] == [] and log['rejected'] and 'unknown' in A.reconcile(b, log, {})[0][1]
    log, _ = apply(tmp_path, p, [], monkeypatch, 'none')
    assert 'artifact_elements' not in log and 'unknown' in A.reconcile(b, log, {})[0][1]


@pytest.mark.parametrize('more', [{'mark': True}, {'gray': True}, {'text': True}, {'alt': 'A map'}, {'link': True}])
def test_one_dark_pixel_a_word_a_description_or_a_link_keeps_the_card(tmp_path, more):
    p = tmp_path / 'a.pdf'
    picture(p, **more)
    assert not cleared(p, obj_of(p))


def test_a_blank_picture_that_another_decision_names_or_an_ornament_stays_a_card(tmp_path):
    p = tmp_path / 'a.pdf'
    picture(p)
    o = obj_of(p)
    one = {'artifacts': {'elements': [{'obj': o}]}}
    assert (
        not cleared(p, o, {**one, 'alt': [{'obj': o, 'alt': 'A map'}]})
        and not cleared(p, o, {**one, 'page_figures': [{'page': 1, 'alt': 'x'}]})
        and not cleared(p, o, label='Ornament')
    )


# ------------------------------------------------------------------ page numbers
def numbers(tmp_path, monkeypatch, rule=RULE, src=None, **ai):
    src = src or numbered(tmp_path)
    log, _ = apply(tmp_path, src, [rule], monkeypatch)
    it = item('text_rules', rule)
    why = {}
    return A.evidence([it], {}, {'artifacts': {'text_rules': [rule]}, **ai}, log, str(src), why=why), why, it['id']


def test_a_rule_that_hides_page_numbers_and_nothing_else_is_cleared_with_every_line(tmp_path, monkeypatch):
    got, why, k = numbers(tmp_path, monkeypatch)
    assert why == {} and [(x['page'], x['text']) for x in got[k]['lines']] == [(p, str(p + 40)) for p in RULE['pages']]
    assert got[k]['now'] and all(s.endswith('.') for s in got[k]['evidence'])


@pytest.mark.parametrize('kind', ['H2', 'item', 'list'])
def test_a_number_in_a_heading_a_list_or_a_paragraph_keeps_the_card(tmp_path, monkeypatch, kind):
    got, why, k = numbers(
        tmp_path, monkeypatch, src=numbered(tmp_path, {**dict.fromkeys(RULE['pages'], 'P'), 12: kind})
    )
    assert not got and why[k]


def test_a_rule_whose_line_is_a_word_or_whose_numbers_do_not_count_with_the_pages_keeps_its_card(tmp_path, monkeypatch):
    src = numbered(tmp_path, dict.fromkeys(RULE['pages'], 'P'), other={})
    got, why, k = numbers(tmp_path, monkeypatch, src=src, rule={**RULE, 'orphans': True})
    assert not got
    log, _ = apply(tmp_path, src, [RULE], monkeypatch, name='again')
    it = item('text_rules', RULE)
    ai = {'artifacts': {'text_rules': [RULE]}}

    def said(f):
        x = copy.deepcopy(log)
        f(x['hidden_lines'])
        return A.evidence([it], {}, ai, x, str(src))

    assert said(lambda ls: None)
    for wrong in (
        lambda ls: ls[0].update(text='99'),
        lambda ls: ls[0].update(text='See'),
        lambda ls: ls.append({**ls[0], 'text': '7'}),
        lambda ls: ls.pop(),
        lambda ls: ls[0].update(kept=True),
    ):
        assert not said(wrong)


def test_two_rules_that_take_the_same_number_both_keep_their_cards(tmp_path, monkeypatch):
    """Row 34: rejecting one of them would leave the number hidden by the other, so neither is cleared without a person."""
    src = numbered(tmp_path)
    rules = [dict(RULE), dict(RULE, label='numbers again', pages=[6, 6])]
    log, _ = apply(tmp_path, src, rules, monkeypatch)
    items = [
        it
        for it in core.build_items({'artifacts': {'text_rules': rules}}, {'source': {'pages': 30}})
        if it['key'] == 'artifacts'
    ]
    why = {}
    assert not A.evidence(items, {}, {'artifacts': {'text_rules': rules}}, log, str(src), why=why)
    assert set(why) == {it['id'] for it in items} and 'another rule takes the same line' in str(why)


def test_another_choice_about_the_same_text_keeps_the_card(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    with pikepdf.open(src) as pdf:
        tag = '%d %d' % pdf.Root.StructTreeRoot.ParentTree.Nums[2 * 5 - 1][0].objgen
    got, why, k = numbers(tmp_path, monkeypatch, src=src, retype=[{'obj': tag, 'type': 'H2'}])
    assert not got and why[k]


# ------------------------------------------------------------------ the page numbers no rule of the AI hides
SIXTEEN = tuple(range(4, 20))  # enough pages that count alike


def optional(tmp_path, monkeypatch, src=None, change=None, labels=None, ai=None, digest=None):
    """optional_numbers() on the numbers that a trial run without any rule offers. change(trial): what the trial run found instead."""
    src = src or numbered(tmp_path, dict.fromkeys(SIXTEEN, 'P'))
    trial, _ = apply(tmp_path, src, [], monkeypatch, name='trial')
    if change:
        change(trial)
    got = A.optional_numbers(str(src), trial, digest or {}, labels, ai)
    return [x['page'] for x in got['proven']], {x['page']: x['why'] for x in got['left']}


def test_a_number_that_the_book_confirms_is_proven_without_a_rule(tmp_path, monkeypatch):
    proven, left = optional(tmp_path, monkeypatch)
    assert proven == [*SIXTEEN] and left == {}
    assert A.optional_numbers('no such file', {}, {}) == {'proven': [], 'left': []} == A.optional_numbers('x', None, {})


@pytest.mark.parametrize('kind', ['H2', 'item', 'list'])
def test_an_optional_number_in_other_text_is_not_proven(tmp_path, monkeypatch, kind):
    src = numbered(tmp_path, {**dict.fromkeys(SIXTEEN, 'P'), 12: kind})
    offered = [{'page': p, 'text': str(p + 40), 'edge': 'bottom', 'at': 750} for p in SIXTEEN]
    proven, left = optional(tmp_path, monkeypatch, src, lambda trial: trial['page_numbers'].update(offered=offered))
    assert proven == [p for p in SIXTEEN if p != 12] and list(left) == [12]


def test_ten_pages_or_the_pages_own_label_have_to_confirm_it(tmp_path, monkeypatch):
    def few(trial):
        trial['hidden_lines'] = []
        assert len(trial['page_numbers']['offered']) < A.MANY

    src = numbered(tmp_path)
    assert optional(tmp_path, monkeypatch, src, few)[0] == []
    assert optional(tmp_path, monkeypatch, src, few, labels={p: str(p + 40) for p in range(1, 31)})[0] == [
        5,
        6,
        12,
        13,
        20,
    ]
    proven, left = optional(tmp_path, monkeypatch, src, few, labels={12: '52', 13: '7'})
    assert (
        proven == [12] and left[13] == 'the PDF names the page differently' and left[5] == 'nothing confirms the number'
    )


def moved(tmp_path, page, to, labels=False, kinds=None):
    """The made-up book with the number of one page printed at another place: `to` is the start of its drawing, such as '/F1 28 Tf 72 720'."""

    def body(p):
        return 'Solve the exercise numbered above.' if p == page else 'Body text of the page.'

    src = numbered(tmp_path, kinds or dict.fromkeys(SIXTEEN, 'P'), labels=labels, body=body)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        at = pdf.pages[page - 1]
        before = at.Contents.read_bytes()
        assert before.count(b'/F1 10 Tf 290 30') == 1
        at.Contents = pdf.make_stream(before.replace(b'/F1 10 Tf 290 30', to))
        pdf.save(src, deterministic_id=True)
    return src


def with_labels(src):
    with pikepdf.open(src) as pdf:
        return {n: str(page.label) for n, page in enumerate(pdf.pages, 1)}


@pytest.mark.parametrize('labels', [False, True])
def test_the_number_of_an_exercise_does_not_confirm_its_own_place(tmp_path, monkeypatch, labels):
    """The heading "50" of an exercise at the top of PDF 10, where every other page has its number at the foot. Neither the numbers at the other edge
    nor the page's own label make it a page number."""
    src = moved(tmp_path, 10, b'/F1 28 Tf 72 720', labels)
    trial, _ = apply(tmp_path, src, [], monkeypatch, name='offered')
    assert [(x['page'], x['edge']) for x in trial['page_numbers']['offered'] if x['edge'] == 'top'] == [
        (10, 'top')
    ]  # a person is asked about it
    proven, left = optional(tmp_path, monkeypatch, src, labels=with_labels(src) if labels else None)
    assert proven == [p for p in SIXTEEN if p != 10] and left == {10: 'no other page numbers stand in the same place'}


@pytest.mark.parametrize('to', [b'/F1 10 Tf 290 770', b'/F1 10 Tf 290 40', b'/F1 13 Tf 290 30', b'/F1 10 Tf 72 30'])
def test_a_number_at_the_other_edge_or_height_or_in_another_size_or_column_is_not_proven(tmp_path, monkeypatch, to):
    proven, left = optional(tmp_path, monkeypatch, moved(tmp_path, 10, to))
    assert 10 not in proven and set(proven) | {10} == {*SIXTEEN} and list(left) == [10]


def test_numbers_in_two_columns_confirm_each_other(tmp_path, monkeypatch):
    """Even pages have their number at the left, odd pages at the right."""
    src = numbered(tmp_path, dict.fromkeys(SIXTEEN, 'P'))
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        for page in pdf.pages[1::2]:
            page.Contents = pdf.make_stream(page.Contents.read_bytes().replace(b'/F1 10 Tf 290 30', b'/F1 10 Tf 72 30'))
        pdf.save(src, deterministic_id=True)
    assert optional(tmp_path, monkeypatch, src)[0] == [*SIXTEEN]


def test_a_label_that_says_another_number_refuses_it_and_what_leans_on_it(tmp_path, monkeypatch):
    """However many pages count alike: the label is the PDF's own word. Such a number confirms no other one either."""
    src = numbered(tmp_path, dict.fromkeys(SIXTEEN, 'P'))
    differs = 'the PDF names the page differently'
    proven, left = optional(tmp_path, monkeypatch, src, labels={10: '7'})
    assert proven == [p for p in SIXTEEN if p != 10] and left == {10: differs}
    assert optional(tmp_path, monkeypatch, src, labels={10: 'Cover'})[1] == {10: differs}
    proven, left = optional(tmp_path, monkeypatch, src, labels=dict.fromkeys(SIXTEEN[:7], '1'))
    assert (
        proven == []
        and {left[p] for p in SIXTEEN[:7]} == {differs}
        and {left[p] for p in SIXTEEN[7:]} == {'nothing confirms the number'}
    )


def test_one_number_alone_is_not_the_measure_of_itself(tmp_path, monkeypatch):
    src = numbered(tmp_path, {12: 'P'})
    offered = [{'page': 12, 'text': '52', 'edge': 'bottom', 'at': 750}]
    proven, left = optional(
        tmp_path, monkeypatch, src, lambda trial: trial['page_numbers'].update(offered=offered), labels={12: '52'}
    )
    assert proven == [] and left == {12: 'no other page numbers stand in the same place'}


def test_a_page_with_two_offered_numbers_proves_neither(tmp_path, monkeypatch):
    def twice(trial):
        offered = trial['page_numbers']['offered']
        offered.append(dict(offered[6], edge='top'))

    proven, left = optional(tmp_path, monkeypatch, change=twice)
    assert proven == [p for p in SIXTEEN if p != 10] and left == {10: 'a second number on the page'}


def test_only_the_pdf_the_order_was_made_for_proves_anything(tmp_path):
    src = str(numbered(tmp_path))
    mine = {'source': {'sha256': A._file(src)}}
    other = {'source': {'sha256': '0' * 64}}
    assert A.source_fits(src, mine, mine) and A.source_fits(src, None, mine)
    for path, digest, ai in (
        (src, mine, other),
        (src, other, mine),
        (src, mine, {}),
        (src, mine, None),
        (None, mine, mine),
        (src + 'x', mine, mine),
    ):
        assert not A.source_fits(path, digest, ai)


def test_a_number_beside_a_picture_or_named_by_the_order_is_not_proven(tmp_path, monkeypatch):
    src = numbered(tmp_path, dict.fromkeys(SIXTEEN, 'P'))
    with pikepdf.open(src) as pdf:
        tag = '%d %d' % pdf.Root.StructTreeRoot.ParentTree.Nums[2 * 5 - 1][0].objgen
    proven, left = optional(tmp_path, monkeypatch, src, ai={'retype': [{'obj': tag, 'type': 'H2'}]})
    assert proven == [p for p in SIXTEEN if p != 5] and list(left) == [5]
    proven, left = optional(
        tmp_path, monkeypatch, src, digest={'figures': [{'obj': '99 0', 'page': 7, 'bbox_pt': [250, 700, 360, 770]}]}
    )
    assert proven == [p for p in SIXTEEN if p != 7] and list(left) == [7]


def test_a_file_that_cannot_be_read_proves_nothing(tmp_path, monkeypatch):
    trial, _ = apply(tmp_path, numbered(tmp_path), [], monkeypatch, name='trial')
    (tmp_path / 'bad.pdf').write_bytes(b'%PDF-1.7 damaged')
    got = A.optional_numbers(str(tmp_path / 'bad.pdf'), trial, {})
    assert (
        got['proven'] == []
        and len(got['left']) == 5
        and all(x['why'].startswith('could not be read') for x in got['left'])
    )


# ------------------------------------------------------------------ with what a person chose
ROW = {
    'rule': A.TITLE,
    'version': A.VERSION,
    'label': 'x',
    'page': None,
    'was': 'a',
    'now': 'b',
    'evidence': ['c.'],
    'adds': ['add:alt:9 0'],
}


@pytest.mark.parametrize(
    'more',
    [
        {'decisions': {'k': {'status': 'approved'}}},
        {'decisions': {'k': {'note': 'look'}}},
        {'out': {'k': True}},
        {'additions': [{'kind': 'alt', 'target': '9 0'}]},
        {'problems': {'fields': [{'card': 'k'}]}},
        {'problems': {'conflicts': [{'cards': ['a', 'k']}]}},
        {'differs': {'open': [{'key': 'decision:k'}]}},
        {'differs': {'open': [{'key': 'auto:k'}]}},
    ],
)
def test_anything_a_person_or_the_check_says_about_the_card_makes_it_one_to_decide(more):
    assert (
        A.current({'k': ROW}) == ['k']
        and A.current({'k': ROW}, **more) == []
        and A.current({'k': {**ROW, 'version': 0}}) == []
    )


def test_a_choice_marks_the_card_as_taken_over_for_good():
    assert (
        A.draft({}, {'k': ROW}, {'k': {'status': 'approved'}}) == {'k': True}
        and A.draft({'k': True, 'gone': True, 'j': 'yes'}, {'k': ROW, 'j': ROW}) == {'k': True}
        and A.draft('x', {'k': ROW}) == {}
    )
    assert (
        A.draft({'k': True, 'gone': True}, {}, known={'k', 'other'})
        == {'k': True}
        == A.draft({'k': True}, None, known=['k'])
    )  # nothing proves it now: it stays taken over


def test_the_result_is_held_against_the_record():
    line = {'page': 5, 'text': '45', 'edge': 'bottom'}
    n = {'id': 'artifacts.text_rules:1', 'rule': A.NUMBERS, 'lines': [line]}
    t = {'id': BAR, 'rule': A.TITLE}
    doc = lambda v: {'doc': {'DisplayDocTitle': v}}
    assert A.reconcile([t, n], {'hidden_lines': [{**line, 'card': 2}]}, doc(True)) == []
    assert [
        k
        for k, _ in A.reconcile(
            [t, n], {'hidden_lines': [{**line, 'card': 2}, {**line, 'page': 9, 'card': 2}]}, doc(False)
        )
    ] == [BAR, n['id']]
    assert 'unknown' in A.reconcile([n], {})[0][1]


def test_a_rule_is_followed_by_what_it_says_and_a_refused_picture_is_found_in_both_spellings():
    line = {'page': 5, 'text': '45', 'edge': 'bottom'}
    r1, r2 = (
        {'label': 'Head', 'regex': '^A$', 'band': 'top', 'pages': None},
        {'label': 'Folio', 'regex': '^\\d+$', 'band': 'bottom', 'pages': None},
    )
    rows = {'artifacts.text_rules:1': {'rule': A.NUMBERS, 'version': 1, 'label': 'Folio', 'lines': [line]}}
    (n,) = A.records(rows, list(rows), {'artifacts': {'text_rules': [r1, r2]}})
    assert n['hides'] == ['Folio', '^\\d+$', 'bottom', None]
    order = lambda *rs: {'artifacts': {'text_rules': list(rs)}}
    hid = lambda card, **k: {'hidden_lines': [{**line, 'card': card, **k}]}
    assert (
        A.reconcile([n], hid(2), {}, order(r1, r2)) == [] and A.reconcile([n], hid(1), {}, order(r2)) == []
    )  # a person rejected the rule before it
    assert (
        'not in the work order' in A.reconcile([n], hid(1), {}, order(r1))[0][1]
        and 'still read' in A.reconcile([n], hid(2), {}, order(r2))[0][1]
    )
    more = {'hidden_lines': [{**line, 'card': 2}, {**line, 'page': 9, 'card': 2, 'added': True}]}
    assert A.reconcile([n], more, {}, order(r1, r2)) == []  # hidden beside the rule, not by it
    two = {**n, 'lines': [line, {**line, 'page': 6}, {**line, 'page': 7}]}
    said = lambda x: A.reconcile([x], hid(2), {}, order(r1, r2))[0][1]
    assert (
        said(two) == '2 of its lines are still read'
        and said({**two, 'lines': two['lines'][:2]}) == '1 of its lines is still read'
    )
    b = {'id': 'artifacts.untagged:18 0', 'rule': A.BLANK}
    log = lambda **k: {'applied': {'artifact': 3}, 'rejected': [], 'failed': [], 'artifact_elements': ['18 0'], **k}
    assert (
        A.reconcile([b], log(), {}) == []
        and A.reconcile([b], log(rejected=[{'op': 'artifact 118 0', 'why': 'x'}]), {}) == []
    )
    for no in (
        log(rejected=[{'op': 'artifact 18 0', 'why': 'x'}]),
        log(rejected=[{'op': 'artifact Blank (18, 0)', 'why': 'x'}]),
        log(failed=[{'op': 'artifacts', 'error': 'x'}]),
    ):
        assert [k for k, _ in A.reconcile([b], no, {})] == [b['id']]
    for no in (log(artifact_elements=['118 0']), log(artifact_elements=[]), {'applied': {'artifact': 3}}, None):
        assert 'unknown' in A.reconcile([b], no, {})[0][1]  # no refusal is no proof


# ------------------------------------------------------------------ the server, the record and the next review
@pytest.fixture
def R(tmp_path, monkeypatch):
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src = figure_pdf(tmp_path / 'book.pdf')
    R = tmp_path / 'run'
    R.mkdir()
    run('audit.py', src, R / '_audit')
    core.save(
        str(R / 'workorder.ai.json'),
        {
            'schema': 'workorder/0.1',
            'source': {'sha256': A._file(src)},
            'alt': [{'obj': '16 0', 'alt': 'A blue box'}],
            'document': {'display_doc_title': True},
        },
    )
    core.prepare(str(R), str(src))
    return R


def kept(R):
    return core.load(str(R / 'review_decisions.json')) or {}


def boot(port):
    return json.loads(re.search(r'const DATA = (\{.*?\});\n', call(port, '/')[1].decode(), re.S).group(1))


DONE = {**FINISH, 'decisions': {'alt:16 0': {'status': 'approved'}, 'reading_order:figures': {'status': 'approved'}}}


def test_finish_records_it_apart_from_what_was_approved_and_what_was_accepted_without_review(R):
    port, t = start(R)
    data = boot(port)
    assert list(data['auto']) == [BAR]
    s, b, _ = call(
        port,
        '/finish',
        {
            **DONE,
            'accept_unreviewed': False,
            'gaps_ack': dict.fromkeys(('h1', 'figures_without_alt', 'no_title', 'weak_alt'), 'x'),
        },
    )
    b = json.loads(b)
    t.join(5)
    assert s == 200 and b.get('finished'), b
    v = core.load(str(R / 'review.json'))
    assert (
        v['counts'].get(A.COUNT) == 1
        and not v['counts'].get('accepted_unreviewed')
        and v['counts'].get('approved') == 2
    )
    assert (
        [x['id'] for x in A.of(v)] == [BAR]
        and BAR not in (kept(R).get('decisions') or {})
        and A.count(v) == 1
        and A.words(1).startswith('1 decision applied automatically')
    )


def test_a_card_taken_over_must_be_decided_and_stays_taken_over(R):
    port, t = start(R)
    try:
        assert call(port, '/keep', {**DONE, A.OUT: {BAR: True}, 'saved_at': '2027-01-01T00:00:00Z'})[0] == 200 and kept(
            R
        )[A.OUT] == {BAR: True}
        assert boot(port)['saved'][A.OUT] == {BAR: True} if 'saved' in boot(port) else True
        got = json.loads(call(port, '/save', {**DONE, A.OUT: {BAR: True}, 'saved_at': '2027-01-01T00:00:01Z'})[1])
        assert got['unreviewed'] == 1
        got = json.loads(
            call(
                port,
                '/save',
                {
                    **DONE,
                    'decisions': {**DONE['decisions'], BAR: {'status': 'approved'}},
                    A.OUT: {},
                    'saved_at': '2027-01-01T00:00:02Z',
                },
            )[1]
        )
        assert got['unreviewed'] == 0 and kept(R)[A.OUT] == {BAR: True}
        got = json.loads(call(port, '/save', {**DONE, A.OUT: kept(R)[A.OUT], 'saved_at': '2027-01-01T00:00:03Z'})[1])
        assert got['unreviewed'] == 1  # the choice cleared: a card to decide
        left = json.loads(call(port, '/finish', {**DONE, A.OUT: {BAR: True}, 'accept_unreviewed': False})[1])
        assert left['needs'] == 'unreviewed' and left['unreviewed'] == [BAR]
    finally:
        call(
            port,
            '/finish',
            {
                **DONE,
                'accept_unreviewed': True,
                'gaps_ack': dict.fromkeys(('h1', 'figures_without_alt', 'no_title', 'weak_alt'), 'x'),
            },
        )
        t.join(5)


def test_a_save_while_nothing_can_be_proven_keeps_what_a_person_took_over(R, monkeypatch):
    """The server starts once without the proof (the PDF could not be read then). "Decide this yourself" is still there when the proof is back."""
    numbers = morenumbers.PROVEN_ID
    body = {**DONE, A.OUT: {BAR: True, numbers: True, 'no such card': True}}
    closing = {
        **DONE,
        'accept_unreviewed': True,
        'gaps_ack': dict.fromkeys(('h1', 'figures_without_alt', 'no_title', 'weak_alt'), 'x'),
    }
    with monkeypatch.context() as patch:
        patch.setattr(core, 'auto_rows', lambda *a, **k: {})
        port, t = start(R)
    try:
        assert boot(port)['auto'] == {}
        assert call(port, '/keep', {**body, 'saved_at': '2027-01-01T00:00:00Z'})[0] == 200 and kept(R)[A.OUT] == {
            BAR: True,
            numbers: True,
        }
        assert call(port, '/keep', {**DONE, 'saved_at': '2027-01-01T00:00:01Z'})[0] == 200 and kept(R)[A.OUT] == {
            BAR: True,
            numbers: True,
        }  # a page that doesn't send them
        assert call(port, '/keep', {**DONE, A.OUT: {}, 'saved_at': '2027-01-01T00:00:02Z'})[
            0
        ] == 200 and A.OUT not in kept(R)  # taken back on the page
        assert call(port, '/keep', {**body, 'saved_at': '2027-01-01T00:00:03Z'})[0] == 200
        assert (
            json.loads(call(port, '/finish', {**DONE, A.OUT: {BAR: True}, 'accept_unreviewed': False})[1])['needs']
            == 'unreviewed'
        )
    finally:
        call(port, '/finish', {**closing, A.OUT: {BAR: True, numbers: True}})
        t.join(5)
    assert A.of(core.load(str(R / 'review.json'))) == [] and kept(R)[A.OUT] == {BAR: True, numbers: True}


def test_a_finished_record_with_automatic_choices_is_never_read_as_approvals():
    ai, dg = S.ai_order(), S.digest()
    final, rv = S.review(ai, dg, S.ALL)
    assert (
        sessions.from_summary(ai, final, rv, dg) is not None
        and sessions.from_summary(ai, final, {**rv, 'counts': {**rv['counts'], A.COUNT: 1}}, dg) is None
    )
    it = {'id': 'k', 'kind': 'x', 'key': 'document', 'ai': True, 'edit': None}
    assert (
        core._status(it, {}, ['k']) == A.COUNT
        and core._status(it, {}) == 'accepted_unreviewed'
        and core._status(it, {'status': 'rejected'}, ['k']) == 'rejected'
    )


# ------------------------------------------------------------------ the page
ITEMS = lambda: core.build_items(
    {'document': {'display_doc_title': True}, 'alt': [{'obj': '9 0', 'alt': 'A box'}]},
    {'source': {'pages': 3}, 'figures': [{'obj': '9 0', 'page': 1}]},
)
AUTO = {
    BAR: {
        **ROW,
        'label': 'Title Shown in the Window',
        'was': 'The window shows the file name',
        'now': 'The window shows the title',
        'fixed': True,
    }
}


def test_the_page_lists_it_under_records_and_gives_it_back(tmp_path, monkeypatch):
    say = (
        '[els["auto-applied"].innerHTML, els.navList.innerHTML, els.progress.textContent, els.autoLine.textContent, els.cards.innerHTML, viewCounts(viewCtx(), items.map(i => i.id), []).left, stateName("'
        + BAR
        + '"),'
        ' ((state.auto_out = { "'
        + BAR
        + '": true }), persist(), setView("all"), render(), els["auto-applied"].hidden), els.cards.innerHTML, els.progress.textContent, els.autoLine.hidden, twTexts(state).has("auto:'
        + BAR
        + '")]'
    )
    box, nav, prog, line, cards, left, name, gone, again, prog2, off, piece = drawn(
        tmp_path, monkeypatch, say=say, items=ITEMS(), auto=AUTO, check=None
    )
    assert (
        'Applied Automatically (1)' in box
        and '<dt>Status</dt><dd>Applied Automatically</dd><dt>Review</dt><dd>No individual review</dd>' in box
        and 'Applied automatically' not in box
        and '>Decide this yourself</button>' in box
        and 'id="card-' + BAR + '"' in box
        and 'The window shows the file name' in box
    )
    assert (
        re.search(r'<h2>Records</h2><a href="#auto-applied">', nav)
        and prog.startswith('0 of 1 cards reviewed')
        and line == '1 applied automatically'
        and BAR not in cards
        and left == 1
        and name == 'Applied Automatically'
    )
    assert (
        gone is True
        and 'id="card-' + BAR + '"' in again
        and prog2.startswith('0 of 2 cards reviewed')
        and off is True
        and piece is True
    )
    card = again[again.index('id="card-' + BAR) :]
    card = card[: card.index('</article>')]
    assert (
        'value="approved"' in card
        and 'value="rejected"' not in card
        and "can't be turned off here" in card.replace('&#39;', "'")
    )  # no choice that changes nothing


def test_a_choice_cleared_later_leaves_a_card_and_not_an_automatic_one(tmp_path, monkeypatch):
    say = f'(dec("{BAR}").status = "approved", persist(), delete state.decisions["{BAR}"], persist(), render(), [autoNow().size, state.auto_out])'
    assert drawn(tmp_path, monkeypatch, say=say, items=ITEMS(), auto=AUTO, check=None) == [0, {BAR: True}]


def test_check_first_says_how_many_cards_stand_only_under_all_decisions(tmp_path, monkeypatch):
    first, none = drawn(
        tmp_path,
        monkeypatch,
        say='[onlyAll(), (dec("alt:9 0").status = "approved", onlyAll())]',
        items=ITEMS(),
        auto=AUTO,
        check=None,
    )
    assert (
        '<b>1 additional card needs a choice.</b>' in first
        and re.search(r'data-view="all">[A-Z][a-z ]+ \(1\)</a>', first)
        and none == ''
    )


@node
def test_a_card_taken_over_in_one_window_is_taken_over_in_the_other(tmp_path):
    windows(
        tmp_path,
        r"""
  fresh(); let a = opened(), b = opened(); a.state().auto_out = { k: true }; a.persist(); await a.keep(); b.decide('one', { status: 'approved' }); await b.keep();
  is('both', [disk.saved.auto_out, b.state().auto_out, b.open()], [{ k: true }, { k: true }, []]);
""",
    )


# ------------------------------------------------------------------ a long alt text: a note, never a gap
def test_a_long_alt_text_is_no_gap_and_the_card_says_so_while_it_is_long(tmp_path, monkeypatch):
    long_ = 'A harbor with boats. ' * 16
    its = core.build_items(
        {'alt': [{'obj': '9 0', 'alt': long_}]}, {'source': {'pages': 3}, 'figures': [{'obj': '9 0', 'page': 1}]}
    )
    assert core.alt_problem(long_, None) is None and core.ALT_LONG == 300 and core.alt_problem('image', None)
    card, ok, edge, over, wide = drawn(
        tmp_path,
        monkeypatch,
        say='[card(byId["alt:9 0"]), altNote("x".repeat(300)), altCount("x"), altNote("x".repeat(301)), altCount("😀".repeat(2))]',
        items=its,
        check=None,
    )
    assert (
        '<b>To Check:</b> This alt text is longer than 300 characters.' in card
        and 'class="ctx alt-count">336 characters<' in card
    )
    assert (ok, edge, wide) == ('', '1 character', '2 characters') and over.startswith('<b>To Check:</b>')
