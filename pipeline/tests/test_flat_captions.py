"""#227 (row 39): the caption of a table or a list that is taken apart gets a tag of its own, and one that stays keeps its caption. Made-up books only."""

import json

import pytest

from lib import captions, morepasses, workorder_check
from review import core
from test_table_kids import CAP, E, case, elems, row, table

STAYS = 'the caption of a table or list that stays one'


def grid():
    return table(E('Caption', 'DRILLS', **CAP), row('a', 120), row('b', 140))


def order(level=None):
    """A work order that takes the table apart, and gives its caption a level when one is named."""

    def build(at):
        wo = {'flatten': [{'obj': at['grid']}]}
        if level:
            wo['retype'] = [{'obj': at['DRILLS'], 'type': level}]
        return wo

    return build


def test_a_caption_nobody_decided_becomes_a_paragraph(tmp_path):
    got, log, _ = case(tmp_path, [grid()], order())
    assert got == 'Div(P DRILLS, Div(P a), Div(P b))'
    assert [(x['page'], x['text']) for x in log['flattened_captions']] == [(1, 'DRILLS')]


def test_a_caption_that_heads_what_follows_gets_its_level(tmp_path):
    got, log, _ = case(tmp_path, [E('H1', 'Book', at=(1, 40, 72)), grid()], order('H2'))
    assert got == 'H1 Book, Div(H2 DRILLS, Div(P a), Div(P b))'
    assert 'flattened_captions' not in log
    assert not log['rejected']
    assert log['applied']['retype → H2'] == 1


def test_a_table_that_stays_keeps_its_caption(tmp_path):
    got, log, _ = case(tmp_path, [grid()], {})
    assert got == 'Table(Caption DRILLS, TR a row, TR b row)'
    assert 'flattened_captions' not in log


FIGURE_CAPTION = E('Caption', 'A boat', at=(2, 160, 72))


@pytest.mark.parametrize(
    'decision',
    [
        {'captions': {'style': 'Caption'}},
        {'toc': {'item_styles': ['Caption'], 'pages': [1, 1]}},
        {'lists': [{'first_style': 'Caption', 'item_prefix': 'Caption'}]},
    ],
    ids=['captions', 'toc', 'lists'],
)
def test_no_decision_about_its_style_takes_a_caption_out_of_a_table_that_stays(tmp_path, decision):
    """One figure stands on the table's page: the caption was tied to it, or became an entry of a contents list."""
    figure = E('Figure', 'pic', at=(1, 300, 72), Alt='A boat')
    got, log, _ = case(tmp_path, [grid(), figure], decision)
    assert got == 'Table(Caption DRILLS, TR a row, TR b row), Figure pic'
    assert not log.get('deferred')


def test_a_figure_caption_of_the_same_style_is_still_tied(tmp_path):
    tree = [grid(), E('Figure', 'pic', at=(2, 100, 72), Alt='A boat'), FIGURE_CAPTION]
    got, log, _ = case(tmp_path, tree, {'captions': {'style': 'Caption'}})
    assert got == 'Table(Caption DRILLS, TR a row, TR b row), Div(Figure pic, Caption A boat)'
    assert not log.get('deferred')


# ------------------------------------------------------------------ the digest and the check
def test_one_caption_is_given_and_two_are_not():
    assert captions.of_group([('5 0', 'Caption', ' DRILLS '), ('6 0', 'TR', 'x')]) == {
        'caption': {'obj': '5 0', 'text': 'DRILLS'}
    }
    assert captions.of_group([('5 0', 'Caption', 'DRILLS'), ('6 0', 'Caption', 'NOTES')]) == {}
    assert captions.of_group([('5 0', 'Caption', ' ')]) == {}


def group(obj, page, caption=None, **keys):
    entry = {'obj': obj, 'page': page, **keys}
    if caption:
        entry['caption'] = {'obj': caption, 'text': 'DRILLS'}
    return entry


def digest():
    return {
        'source': {'pages': 9},
        'elements': [],
        'figures': [],
        'headings': [],
        'styles': [{'style': 'P'}],
        'tables': [group('20 0', 1, '21 0'), group('30 0', 2, '31 0')],
        'lists': [group('40 0', 3, '41 0', inside='50 0'), group('50 0', 3)],
    }


def heading(obj):
    return {'obj': obj, 'type': 'H3'}


def test_a_caption_is_retyped_only_with_its_own_table():
    """The list 40 stands inside the list 50, so it is taken apart with it."""
    wo = {'flatten': [{'obj': '20 0'}, {'obj': '50 0'}], 'retype': [heading('21 0'), heading('31 0'), heading('41 0')]}
    dropped = workorder_check.check(wo, digest(), set(), set())
    assert [r['obj'] for r in wo['retype']] == ['21 0', '41 0']
    assert [(d['item']['obj'], d['why']) for d in dropped] == [('31 0', STAYS)]


def test_an_additional_request_decides_the_captions_of_its_own_tables_and_nothing_else():
    answer = {'flatten': [{'obj': '20 0'}], 'retype': [heading('21 0'), heading('31 0'), {'obj': '20 0', 'type': 'P'}]}
    kept, dropped, _ = morepasses.scope(answer, 'tables', digest()['tables'][:1], '2')
    assert [r['obj'] for r in kept['retype']] == ['21 0']
    assert [d['item']['obj'] for d in dropped] == ['31 0', '20 0']


@pytest.mark.parametrize(
    'flatten, kept', [([{'obj': '30 0'}], ['31 0']), ([], []), (None, []), (['30 0', {'obj': [1]}], [])]
)
def test_an_additional_request_decides_no_caption_of_a_table_that_stays(flatten, kept):
    answer = {'retype': [heading('21 0'), heading('31 0')], 'flatten': flatten}
    got, dropped, _ = morepasses.scope(answer, 'tables', digest()['tables'], '2')
    assert [r['obj'] for r in got.get('retype', [])] == kept
    assert len([d for d in dropped if d['where'] == 'retype']) == 2 - len(kept)


def test_an_additional_request_takes_a_list_apart_with_the_list_around_it():
    answer = {'retype': [heading('41 0')], 'flatten': [{'obj': '50 0'}]}
    got, _, _ = morepasses.scope(answer, 'lists', digest()['lists'], '2')
    assert got['retype'] == [heading('41 0')]


def test_the_request_that_takes_a_table_apart_decides_its_caption():
    """The first answer saw the caption as a line of its own, and not the table it belongs to."""
    wo = {'retype': [{'obj': '21 0', 'type': 'P'}, heading('60 0')]}
    morepasses.merge(
        wo, [{'kind': 'tables', 'outcome': 'done', 'kept': {'flatten': [{'obj': '20 0'}], 'retype': [heading('21 0')]}}]
    )
    assert wo['retype'] == [heading('60 0'), heading('21 0')]


# ------------------------------------------------------------------ captions that the digest lists among its elements too
def listed_digest():
    """As in a book whose tables all carry a caption: each stands with its table and once more in `elements`. The list 40 is taken apart by the one-item rule."""
    given = digest()
    given['lists'][0].pop('inside')
    given['lists'][0]['flattened_by_rule'] = True
    given['elements'] = [
        {'obj': obj, 'style': 'Caption', 'page': page, 'text': 'DRILLS', 'next': 'Q. Is it far?'}
        for obj, page in (('21 0', 1), ('31 0', 2), ('41 0', 3))
    ]
    return given


V20, V19 = (
    {'decided_by': f'a model via OpenRouter · prompt workorder_{name}.md (0123456789abcdef)'} for name in ('v20', 'v19')
)


@pytest.mark.parametrize('level', ['P', 'H3'])
@pytest.mark.parametrize('source', [{}, V20], ids=['a fresh answer', 'a finished order'])
def test_the_caption_of_a_table_that_stays_is_never_retyped(source, level):
    wo = {
        **source,
        'flatten': [{'obj': '20 0'}],
        'retype': [{'obj': obj, 'type': level} for obj in ('21 0', '31 0', '41 0')],
    }
    dropped = workorder_check.check(wo, listed_digest(), set(), set())
    assert [r['obj'] for r in wo['retype']] == ['21 0', '41 0']
    assert [(d['where'], d['item']['obj'], d['why']) for d in dropped] == [('retype', '31 0', STAYS)]


STYLE_STAYS = 'the style of a caption whose table or list stays one'


def styled_digest(listed=True):
    """The style Caption, and one of the publisher's own that maps to it. listed: whether `elements` names the captions with their styles."""
    given = listed_digest()
    given['styles'] = [
        {'style': 'Caption', 'maps_to': 'Caption'},
        {'style': 'TTitle', 'maps_to': 'Caption'},
        {'style': 'P', 'maps_to': 'P'},
    ]
    given['elements'] = given['elements'] if listed else []
    return given


def mapping(flatten=(), **source):
    return {
        **source,
        'flatten': [{'obj': obj} for obj in flatten],
        'rolemap': {'Caption': 'P', 'P': 'Span'},
        'notes': {'styles': ['Caption', 'P']},
    }


@pytest.mark.parametrize('flatten', [(), ('20 0',)], ids=['nothing taken apart', 'one of two tables taken apart'])
@pytest.mark.parametrize('source', [{}, V20], ids=['a fresh answer', 'a finished order'])
@pytest.mark.parametrize('listed', [True, False])
def test_the_style_of_a_caption_that_stays_is_never_mapped(listed, source, flatten):
    wo = mapping(flatten, **source)
    dropped = workorder_check.check(wo, styled_digest(listed), set(), set())
    assert (wo['rolemap'], wo['notes']['styles']) == ({'P': 'Span'}, ['P'])
    assert [(d['where'], d['item'], d['why']) for d in dropped] == [
        ('rolemap', {'Caption': 'P'}, STYLE_STAYS),
        ('notes', ['Caption'], STYLE_STAYS),
    ]


def test_the_style_is_mapped_when_every_caption_loses_its_table():
    wo = mapping(('20 0', '30 0'))  # the list 40 goes by the one-item rule
    assert workorder_check.check(wo, styled_digest(), set(), set()) == []
    assert (wo['rolemap'], wo['notes']['styles']) == ({'Caption': 'P', 'P': 'Span'}, ['Caption', 'P'])


@pytest.mark.parametrize('listed, kept', [(True, {'TTitle': 'H3'}), (False, {})])
def test_another_style_is_held_only_when_it_may_be_the_captions(listed, kept):
    """The digest says which style a caption has only when it lists the caption among its elements."""
    wo = {'rolemap': {'TTitle': 'H3', 'Caption': 'Caption'}}
    workorder_check.check(wo, styled_digest(listed), set(), set())
    assert wo['rolemap'] == {'Caption': 'Caption', **kept}


@pytest.mark.parametrize('source, given', [(V19, None), (V20, False)])
def test_an_answer_to_an_older_prompt_may_map_the_style(source, given):
    wo = mapping(**source)
    assert workorder_check.check(wo, styled_digest(), set(), set(), every_caption=given) == []
    assert wo['rolemap']['Caption'] == 'P'


# ------------------------------------------------------------------ a list that apply.py can't take apart
def item(name, y):
    return E('LI', f'{name} item', E('Lbl', f'{name} no', at=(1, y, 72)), E('LBody', name, at=(1, y, 100)))


def caption_type(pdf, _rolemap):
    """The type that the tag "DRILLS" has in the end."""
    return next(str(e.S)[1:] for e in elems(pdf.Root.StructTreeRoot) if str(e.get('/T', '')) == 'DRILLS')


@pytest.mark.parametrize(
    'flatten, by_style, kind',
    [
        (('middle',), False, 'Caption'),
        (('middle',), True, 'Caption'),
        (('middle', 'inner'), False, 'P'),  # its own list is taken apart by name
        (('outer',), False, 'P'),
    ],
)
def test_a_caption_in_a_list_inside_one_that_cannot_be_taken_apart(tmp_path, flatten, by_style, kind):
    """Three lists in each other, the innermost with a caption. Without the middle one the outer one would have no item left, so it stays."""
    inner = E('L', 'inner', E('Caption', 'DRILLS', at=(1, 100, 72)), item('one', 120), item('two', 140))
    middle = E('L', 'middle', E('LI', 'middle item', E('LBody', 'middle body', E('P', 'own', at=(1, 80, 72)), inner)))
    outer = E('L', 'outer', E('LI', 'outer item', E('LBody', 'outer body', middle)))

    def order_(at):
        decision = {'rolemap': {'Caption': 'P'}} if by_style else {'retype': [{'obj': at['DRILLS'], 'type': 'P'}]}
        return {'flatten': [{'obj': at[name]} for name in flatten], **decision}

    _got, log, found = case(tmp_path, [outer], order_, look=caption_type)
    assert found == kind
    kept = [r for r in log['rejected'] if r['why'] == "its table or list can't be taken apart, so it stays the caption"]
    assert len(kept) == (kind == 'Caption')


def test_a_caption_stays_when_the_table_is_not_taken_apart_after_all():
    """`flatten` names something that is no table, or a list that the same order keeps."""
    given = listed_digest()
    given['lists'][1]['caption'] = {'obj': '51 0', 'text': 'NOTES'}
    wo = {
        'flatten': [{'obj': '99 0'}],
        'keep_lists': [{'obj': '40 0'}],
        'retype': [heading('31 0'), heading('41 0'), heading('51 0')],
    }
    workorder_check.check(wo, given, set(), set())
    assert wo['retype'] == []


@pytest.mark.parametrize(
    'source, given', [(V19, None), ({'decided_by': 'not recorded in the saved work order'}, None), (V20, False)]
)
def test_an_answer_to_an_older_prompt_keeps_its_result(source, given):
    """It was never told that these captions belong to tables."""
    wo = {**source, 'retype': [heading('21 0'), heading('31 0')]}
    assert workorder_check.check(wo, listed_digest(), set(), set(), every_caption=given) == []
    assert len(wo['retype']) == 2


@pytest.mark.parametrize('source, stays', [(V20, True), (V19, False)])
def test_the_review_page_drops_the_caption_when_a_person_keeps_the_table(tmp_path, source, stays):
    """A person rejects the card that takes the table apart, so the new level of its caption has nothing to stand on."""
    (tmp_path / '_audit').mkdir()
    (tmp_path / '_audit' / 'digest.json').write_text(json.dumps(listed_digest()))
    order = {**source, 'flatten': [{'obj': '20 0'}], 'retype': [heading('21 0')]}
    cards = core.build_items(order, listed_digest())
    assert core.check(str(tmp_path), core.apply_decisions(order, cards, {})) == []
    reviewed = core.apply_decisions(order, cards, {'flatten:20 0': {'status': 'rejected'}})
    assert 'flatten' not in reviewed
    dropped = core.check(str(tmp_path), reviewed)
    assert [d['why'] for d in dropped] == ([STAYS] if stays else [])
    assert [core.card_of(cards, d) for d in dropped] == (['retype:21 0'] if stays else [])
