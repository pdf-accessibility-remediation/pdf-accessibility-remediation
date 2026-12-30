"""What was hidden without a person's choice is looked at in the finished PDF itself (lib/autoclear.py, check_numbers and reconcile): the page numbers
that a rule hides, and the blank pictures. Made-up pages, no book content.

    python -m pytest tests/test_autoclear_finished.py -q
"""

from types import SimpleNamespace

import pikepdf
import pytest

from lib import autoclear, keeplines
from test_autoclear import RULE, item, obj_of, picture
from test_band_rules import apply
from test_page_numbers_added import numbered
from test_rule_lists import made

PAGES = RULE['pages']
HEADS = [f'The Old Town {20 + p}' for p in range(1, 13)]
HEAD_RULE = {
    'label': 'running head',
    'regex': r'The Old Town \d+',
    'band': 'top',
    'pages': [1, 12],
    'type': 'Pagination',
    'subtype': 'Header',
}


def seen(path, log):
    with pikepdf.open(path) as pdf:
        return autoclear.check_numbers(pdf, str(path), log)


def states(found):
    return {x['page']: x['state'] for x in found['problems']}


def card(log):
    """The rule's record, as a review that proved it leaves it."""
    lines = [{k: x[k] for k in ('page', 'text', 'edge')} for x in log['hidden_lines']]
    return {'id': 'artifacts.text_rules:0', 'rule': autoclear.NUMBERS, 'lines': lines}


def said(row, log, found):
    return [why for _card, why in autoclear.reconcile([row], log, {'hidden_numbers': found} if found else {})]


def edited(path, to, page, change):
    """The finished PDF after someone changed what a page draws."""
    with pikepdf.open(path) as pdf:
        pg = pdf.pages[page - 1]
        data = pg.obj.Contents.read_bytes()
        new = change(data)
        assert new != data
        pg.obj.Contents = pdf.make_stream(new)
        pdf.save(to)
    return to


# ------------------------------------------------------------------ the page numbers of a rule
@pytest.fixture
def ruled(tmp_path, monkeypatch):
    src = numbered(tmp_path)
    log, out = apply(tmp_path, src, [RULE], monkeypatch)
    return SimpleNamespace(src=src, log=log, out=out, tmp=tmp_path)


def test_every_number_the_rule_hides_is_found_hidden(ruled):
    lines = [[x['page'], x['edge'], x['text']] for x in ruled.log['hidden_lines']]
    assert seen(ruled.out, ruled.log) == {
        'checked': 0,
        'problems': [],
        'covered': [],
        'lines': {'checked': 5, 'problems': [], 'covered': lines, 'kept': []},
    }
    assert said(card(ruled.log), ruled.log, seen(ruled.out, ruled.log)) == []


def test_a_pdf_that_still_reads_them_is_found_out_whatever_the_log_says(ruled):
    found = seen(ruled.src, ruled.log)
    assert states(found['lines']) == dict.fromkeys(PAGES, 'read') and found['lines']['checked'] == 5
    assert said(card(ruled.log), ruled.log, found) == ['5 of its lines are still read']


def test_a_number_that_was_edited_away_or_read_again_by_hand(ruled):
    gone = edited(ruled.out, ruled.tmp / 'gone.pdf', 12, lambda data: data.replace(b'(52)', b'()'))
    found = seen(gone, ruled.log)
    assert states(found['lines']) == {12: 'lost'}
    assert said(card(ruled.log), ruled.log, found) == ['1 of its lines is not found in the finished PDF']

    def bare(data):
        start = data.rindex(b'/Artifact')
        return data[:start] + b'/P <</MCID 0>> ' + data[data.index(b'BDC', start) :]

    found = seen(edited(ruled.out, ruled.tmp / 'read.pdf', 13, bare), ruled.log)
    assert states(found['lines']) == {13: 'read'}
    assert said(card(ruled.log), ruled.log, found) == ['1 of its lines is still read']


def test_an_edited_pdf_that_hides_them_already_has_no_problem(ruled, monkeypatch):
    """The finished PDF comes back as the input of the next run: the rule finds its lines hidden."""
    log, out = apply(ruled.tmp, ruled.out, [RULE], monkeypatch, 'again', role='handedit')
    assert not ((seen(out, log) or {}).get('lines') or {}).get('problems')


@pytest.mark.parametrize('more', [{'added': True}, {'read': True}, {'part': '4'}, {'card': None}, {'text': 'Town 45'}])
def test_a_line_that_is_not_a_number_the_rule_hides_whole_is_not_looked_at(ruled, more):
    first, *rest = ruled.log['hidden_lines']
    log = {**ruled.log, 'hidden_lines': [{**first, **more}, *rest]}
    found = seen(ruled.src, log)['lines']
    assert found['checked'] == 4 and first['page'] not in states(found)


@pytest.mark.parametrize('choice, checked', [('keep', 4), ('hide', 5)])
def test_a_number_that_a_person_keeps_readable_is_not_looked_at(ruled, choice, checked):
    """It is no problem of the finished PDF. A record that still names it would be wrong: the review writes none (see the next test)."""
    first = ruled.log['hidden_lines'][0]
    log = {**ruled.log, 'lines_kept': [{**first, 'choice': choice, 'by': 'Kim', 'on': '2026-12-20'}]}
    found = seen(ruled.out, log)
    assert found['lines']['checked'] == checked == len(found['lines']['covered']) and not found['lines']['problems']
    assert len(found['lines']['kept']) == 5 - checked
    # an automatic record that names the line says more than the finished PDF bears out
    assert said(card(ruled.log), log, found) == (
        ['1 of its lines is left for screen readers by a person'] if choice == 'keep' else []
    )
    # and is right about the other lines
    rest = {**card(ruled.log), 'lines': card(ruled.log)['lines'][1:]}
    assert said(rest, {**log, 'hidden_lines': log['hidden_lines'][1:]}, found) == []


@pytest.mark.parametrize('choice', ['keep', 'hide'])
def test_a_choice_about_one_line_makes_the_rule_a_persons_decision(ruled, choice):
    """Finish then records no automatic decision for it, so a line that a person leaves for screen readers never keeps a PDF from being ready."""
    lines = [{'id': f'{x["page"]}', **{k: x[k] for k in ('page', 'text', 'edge')}} for x in ruled.log['hidden_lines']]
    offers = keeplines.addable(lines)
    ai = {'artifacts': {'text_rules': [RULE]}}
    rows = autoclear.evidence([item('text_rules', RULE)], {}, ai, ruled.log, str(ruled.src), offers)
    assert autoclear.records(rows, autoclear.current(rows), ai)[0]['rule'] == autoclear.NUMBERS
    addition = {'kind': keeplines.KIND, 'target': offers[0]['target'], 'value': {'choice': choice}}
    assert autoclear.records(rows, autoclear.current(rows, {}, [addition]), ai) == []


def test_a_rule_whose_lines_are_all_kept_is_not_passed_over(ruled):
    log = {**ruled.log, 'lines_kept': [{**x, 'choice': 'keep'} for x in ruled.log['hidden_lines']]}
    found = seen(ruled.out, log)
    assert found['lines']['checked'] == 0
    assert said(card(ruled.log), log, found) == ['5 of its lines are left for screen readers by a person']


def test_a_line_that_was_not_looked_at_proves_nothing(ruled):
    found = seen(ruled.out, ruled.log)
    short = {**found['lines'], 'checked': 4, 'covered': found['lines']['covered'][1:]}
    ((why),) = said(card(ruled.log), ruled.log, {**found, 'lines': short})
    assert why == '1 of its lines is missing from the check of the finished PDF'


def test_ordinary_running_heads_are_never_flagged(tmp_path, monkeypatch):
    """Words are found by no page number, so a hidden running head would look lost."""
    log, out = apply(tmp_path, made(tmp_path, HEADS, 750), [HEAD_RULE], monkeypatch)
    assert len(log['hidden_lines']) == 12 and seen(out, log) is None


def test_running_heads_beside_a_rule_for_numbers_are_left_out(ruled):
    head = {'page': 1, 'text': 'The Old Town', 'edge': 'top', 'at': 40, 'as': 'text', 'card': 2}
    log = {**ruled.log, 'hidden_lines': [head, *ruled.log['hidden_lines']]}
    found = seen(ruled.out, log)['lines']
    assert (found['checked'], found['problems']) == (5, []) and [1, 'top', 'TheOldTown'] not in found['covered']


def test_what_could_not_be_looked_at_is_unknown_and_an_older_result_claims_nothing(ruled):
    row = card(ruled.log)
    failed = {'checked': 0, 'problems': [], 'error': 'x'}
    assert said(row, ruled.log, failed) == [autoclear.NOT_LOOKED_FOR]
    assert said(row, ruled.log, None) == [] == said(row, ruled.log, {'checked': 3, 'problems': []})


def test_the_problem_of_another_rule_is_not_this_ones(ruled):
    row = card(ruled.log)
    other = {'page': 5, 'text': '45', 'edge': 'top', 'state': 'read'}
    assert said(row, ruled.log, {'checked': 0, 'problems': [], 'lines': {'checked': 6, 'problems': [other]}}) == []


# ------------------------------------------------------------------ the blank pictures
@pytest.fixture
def blank(tmp_path, monkeypatch):
    src = tmp_path / 'a.pdf'
    picture(src)
    obj = obj_of(src)
    log, out = apply(tmp_path, src, [], monkeypatch, elements=[{'obj': obj, 'label': 'Blank page background'}])
    row = {'id': f'artifacts.elements:{obj}', 'rule': autoclear.BLANK}
    return SimpleNamespace(src=src, obj=obj, log=log, out=out, row=row, tmp=tmp_path)


def pictures(state=None, obj=None, blank=None, not_blank=()):
    problems = [{'page': 1, 'obj': obj, 'state': state}] if state else []
    looked = {
        'checked': 1,
        'problems': problems,
        'blank': [[1, blank]] if blank else [],
        'not_blank': [{'page': 1, 'obj': obj, 'why': why} for why in not_blank],
    }
    return {'checked': 0, 'problems': [], 'covered': [], 'pictures': looked}


def redrawn(blank, change):
    """The finished PDF after change(pdf, page, the picture)."""
    with pikepdf.open(blank.out) as pdf:
        page = pdf.pages[0]
        change(pdf, page, page.obj.Resources.XObject.I0)
        pdf.save(blank.tmp / 'changed.pdf')
    return blank.tmp / 'changed.pdf'


def one_dark_pixel(_pdf, _page, image):
    data = bytearray(image.read_bytes())
    data[311] = 0
    image.write(bytes(data))


def grey(_pdf, _page, image):
    image.write(b'\xf0' * len(image.read_bytes()))


def a_second_picture(_pdf, page, _image):
    page.contents_add(b'/Artifact BMC q 20 0 0 30 0 0 cm /I0 Do Q EMC')


def a_drawn_line(_pdf, page, _image):
    page.contents_add(b'/Artifact BMC 0 0 m 50 50 l S EMC')


def a_mask(pdf, _page, image):
    image.SMask = pdf.make_stream(
        b'\x00' * 600,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=20,
        Height=30,
        ColorSpace=pikepdf.Name.DeviceGray,
        BitsPerComponent=8,
    )


def a_link(pdf, page, _image):
    link = pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[0, 0, 9, 9])
    page.obj.Annots = pikepdf.Array([pdf.make_indirect(link)])


def broken_data(_pdf, _page, image):
    image.write(b'not what the filter expects', filter=pikepdf.Name.FlateDecode)


def test_a_blank_picture_is_found_hidden(blank):
    assert blank.log['hidden_pictures'] == [{'obj': blank.obj, 'page': 1, 'box': [0, 0, 200, 300]}]
    found = seen(blank.out, blank.log)
    assert found == pictures(blank=blank.obj) and said(blank.row, blank.log, found) == []


@pytest.mark.parametrize(
    'change',
    [one_dark_pixel, grey, a_second_picture, a_drawn_line, a_mask, a_link, broken_data],
    ids=lambda f: f.__name__,
)
def test_a_blank_picture_that_is_blank_no_more_is_found_out(blank, change):
    """It is still in its place and still hidden: what a screen reader skips now is something else than what was proven."""
    found = seen(redrawn(blank, change), blank.log)
    looked = found['pictures']
    assert looked['blank'] == [] and len(looked['problems']) + len(looked['not_blank']) == 1
    ((why),) = said(blank.row, blank.log, found)
    assert why.startswith('unknown')


def test_what_the_check_could_not_do_is_no_pass(blank, monkeypatch):
    wanted = [autoclear.NOT_LOOKED_AT]
    failed = {'checked': 0, 'problems': [], 'error': 'ValueError: x'}  # verify.py, when the check stopped
    assert said(blank.row, blank.log, failed) == said(blank.row, blank.log, None) == wanted
    assert said(blank.row, blank.log, pictures()) == wanted  # looked at, and it doesn't say what it saw
    assert said(blank.row, {**blank.log, 'hidden_pictures': []}, pictures(blank=blank.obj)) == wanted
    found = {**pictures(blank=blank.obj), 'error': 'x'}
    assert said(blank.row, blank.log, found) == wanted

    def stop(*_):
        raise OSError('no such page')

    monkeypatch.setattr(autoclear, '_white', stop)
    found = seen(blank.out, blank.log)
    assert found == pictures(obj=blank.obj, not_blank=['it could not be read (OSError)'])
    ((why),) = said(blank.row, blank.log, found)
    assert why.startswith('unknown') and 'could not be read' in why


def test_a_result_from_before_these_pictures_were_listed_claims_nothing(blank):
    log = {k: v for k, v in blank.log.items() if k != 'hidden_pictures'}
    failed = {'checked': 0, 'problems': [], 'error': 'x'}
    assert [said(blank.row, log, found) for found in (None, failed, {'checked': 0, 'problems': []})] == [[], [], []]


def test_a_picture_that_a_person_hides_need_not_be_blank(blank):
    """Only the record of a blank picture asks for that."""
    found = seen(redrawn(blank, one_dark_pixel), blank.log)
    assert found['pictures']['problems'] == [] and [x['why'] for x in found['pictures']['not_blank']] == [
        'it holds a mark'
    ]


def test_a_blank_picture_that_is_still_announced_is_found_out(blank):
    found = seen(blank.src, blank.log)  # the PDF before the step, beside the same log
    assert found == pictures('read', blank.obj)
    assert said(blank.row, blank.log, found) == [autoclear.ANNOUNCED]


@pytest.mark.parametrize(
    'draws, state',
    [(b'q 200 0 0 300 0 0 cm /I0 Do Q', 'unmarked'), (b'q 20 0 0 30 0 0 cm /I0 Do Q', 'lost'), (b'', 'lost')],
)
def test_a_blank_picture_that_was_changed_by_hand_is_unknown(blank, draws, state):
    found = seen(edited(blank.out, blank.tmp / 'edited.pdf', 1, lambda _data: draws), blank.log)
    assert found == pictures(state, blank.obj)
    ((why),) = said(blank.row, blank.log, found)
    assert why.startswith('unknown')


def test_the_state_of_one_picture_says_nothing_of_another(blank):
    assert said(blank.row, blank.log, pictures('read', '999 0', blank=blank.obj)) == []
    assert said(blank.row, blank.log, pictures(blank='999 0')) == [autoclear.NOT_LOOKED_AT]


def test_a_picture_on_a_page_with_text_is_not_listed(tmp_path, monkeypatch):
    src = tmp_path / 'a.pdf'
    picture(src, text=True)
    log, out = apply(tmp_path, src, [], monkeypatch, elements=[{'obj': obj_of(src), 'label': 'Background'}])
    assert log['artifact_elements'] == [obj_of(src)] and log['hidden_pictures'] == [] and seen(out, log) is None


def test_two_pictures_are_told_apart_by_their_place():
    def image(x0, top, x1, bottom, **mark):
        return {'x0': x0, 'top': top, 'x1': x1, 'bottom': bottom, **mark}

    scan, small = image(0, 0, 200, 300, tag='Figure', mcid=0), image(20, 20, 60, 60, tag='Artifact')
    page = SimpleNamespace(images=[scan, small])
    state = autoclear._picture_state
    assert state(page, [20, 20, 60, 60]) == 'hidden' and state(page, [0, 0, 200, 300]) == 'read'
    assert state(page, [21, 20, 61, 60]) == 'hidden' and state(page, [90, 90, 130, 130]) == 'lost'
    twice = SimpleNamespace(images=[small, {**small, 'tag': None}])
    assert state(twice, [20, 20, 60, 60]) == 'unmarked'
