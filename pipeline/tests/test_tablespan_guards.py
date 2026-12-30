"""#227: what keeps a table over several pages from being joined, shown or built when anything is in doubt (lib/tablespan.py, lib/apply_scantables.py,
review/approvals.py). Synthetic pages, invented words.

    python -m pytest tests/test_tablespan_guards.py -q
"""

import copy
import json
import math
import os
import subprocess
import sys

import pikepdf
import pytest
import scanpages as sp
from test_approvals import PIPE, a_run, choice, data_of, execute, finish, tags
from test_tablereview import offer_of, texts
from test_tablespan import FIRST, MORE, NUMBERED, pages, part, two, why_not

from lib import tablereview, tablespan
from review import approvals

N = pikepdf.Name
NOT_THE_SAME = ['the column names are not the same on every page']


# ---- the column names
def with_heads(path, first, second):
    return pages(
        path, part(FIRST, (NUMBERED,), head=first, number='41'), part(MORE, ('Table 3 (continued)',), head=second)
    )


@pytest.mark.parametrize(
    'first, second',
    [
        ('Rate <5%', 'Rate >5%'),
        ('Rate =5%', 'Rate 5%'),
        ('Dose mg', 'Dose Mg'),
        ('Over 1.5', 'Over 15'),
        ('Change +2', 'Change -2'),
        ('Rain in', 'Rain cm'),
        ('Rate %', 'Rate'),
        ('Rain fall', 'Rainfall'),
        ('U.S. count', 'US. count'),
    ],
)
def test_column_names_that_differ_in_any_sign_are_not_joined(tmp_path, first, second):
    head = lambda name: ('Town', 'Houses', name, 'Share')
    (o,) = offer_of(with_heads(tmp_path / 'a.pdf', head(first), head(first)))['offers']  # the same on both: joined
    assert o['pages'] == [1, 2] and texts(o)[0][2] == first
    assert why_not(with_heads(tmp_path / 'b.pdf', head(first), head(second))) == NOT_THE_SAME


def test_only_spaces_and_line_breaks_do_not_count_in_a_column_name():
    cell = lambda text: [[{'col': 0, 'colspan': 1, 'rowspan': 1, 'text': text}]]
    assert tablespan._names(cell('Rate  <5%\n(1990)')) == tablespan._names(cell(' Rate <5% (1990)'))
    for other in ('Rate <5 % (1990)', 'rate <5% (1990)', 'Rate <5% 1990', 'Rate ≤5% (1990)'):
        assert tablespan._names(cell('Rate <5% (1990)')) != tablespan._names(cell(other)), other


# ---- the title
TITLE = 'Table 3.2. Houses and wells, 1990'


@pytest.mark.parametrize(
    'text, same',
    [
        ('(continued)', True),
        ('Continued', True),
        ('Table 3.2', True),
        ('TABLE 3.2 (Continued)', True),
        ('Table 3.2. (cont.)', True),
        ("Table 3.2, cont'd", True),
        ('Table 3.2 continued', True),
        ('Table 3.2. Houses and  wells, 1990', True),
        ('Table 3.2. Houses and wells, 1990 (continued)', True),
        ('Table 3.2 (continued). Houses and wells, 1990', True),
        ('Table 3.2. (continued) Houses and wells, 1990', True),
        ('Table 3.2. Houses', False),
        ('Table 3.2. Houses (continued)', False),
        ('Houses and wells, 1990', False),
        ('Table 3.2. Houses and wells, 1991', False),
        ('Table 3.2. Houses and Wells, 1990', False),
        ('Table 3.2. Houses and wells, 1990 continued', False),
        ('Table 3.3 (continued)', False),
        ('Table 32 (continued)', False),
        ('Table 3.2a (continued)', False),
        ('Appendix Table 3.2 (continued)', False),
        ('Table 3.2 (continued) >5%', False),
        ('continued from the coast', False),
        ('', False),
    ],
)
def test_a_title_said_again_is_the_number_the_whole_title_or_the_word_continued(text, same):
    assert tablespan._same_title(text, TITLE) is same


@pytest.mark.parametrize(
    'first, over, why',
    [
        ((NUMBERED,), ('Table 3. Houses (continued)',), 'other words stand over the part on the later page'),
        ((), ('(continued)',), 'no title with a number was read on its first page'),
    ],
)
def test_a_partial_or_missing_title_is_not_joined(tmp_path, first, over, why):
    assert why_not(pages(tmp_path / 'a.pdf', part(FIRST, first), part(MORE, over))) == [why]


def test_a_line_that_says_another_table_goes_on_is_no_mark_of_this_one(tmp_path):
    for number, joined in (('3', 1), ('4', 0)):
        under = (f'Table {number} continued on next page',)
        path = pages(
            tmp_path / 'a.pdf', part(FIRST, (NUMBERED,), under), part(MORE, ('Table 3 (continued)',), number='42')
        )
        assert sum('parts' in o for o in offer_of(path)['offers']) == joined, number


def test_a_line_that_only_begins_with_a_number_is_no_running_head(tmp_path):
    """ "41 THE VALLEY" is one when the pages beside it count on; "12 houses were lost" on the top line of a page is text."""
    later = ('Table 3 (continued)',)
    for running, joined in (('41 THE VALLEY', 1), ('12 houses were lost', 0)):
        path = pages(
            tmp_path / 'a.pdf', part(FIRST, (NUMBERED,), running='THE COAST 40'), part(MORE, later, running=running)
        )
        assert sum('parts' in o for o in offer_of(path)['offers']) == joined, running


# ---- what stands between the parts in the tags
@pytest.fixture(scope='module')
def joined(tmp_path_factory):
    """A table over two pages with a note and a page number between its parts. -> (the PDF, its offer)"""
    path = two(tmp_path_factory.mktemp('joined') / 'a.pdf')
    (o,) = offer_of(path)['offers']
    return path, o


@pytest.fixture(scope='module')
def named(tmp_path_factory):
    """One with two header rows, whose values name their headers. -> (the PDF, its offer)"""
    path = str(tmp_path_factory.mktemp('named') / 'a.pdf')
    pages(path, part(FIRST, (NUMBERED,), levels=True), part(MORE, ('Table 3 (continued)',), levels=True))
    (o,) = offer_of(path)['offers']
    return path, o


def paragraph_of(pdf, run):
    page, form, mcid = run
    return pdf.Root.StructTreeRoot.ParentTree.Nums[2 * page - 1][mcid]


def new_tag(pdf, kind, page=1, **keys):
    doc = pdf.Root.StructTreeRoot.K[0]
    return pdf.make_indirect(
        pikepdf.Dictionary(Type=N.StructElem, S=N('/' + kind), P=doc, Pg=pdf.pages[page - 1].obj, **keys)
    )


def link_area(pdf):
    area = pdf.make_indirect(pikepdf.Dictionary(Type=N.Annot, Subtype=N.Link, Rect=[0, 0, 9, 9]))
    return pikepdf.Dictionary(Type=N.OBJR, Obj=area, Pg=pdf.pages[1].obj)


def put_between(pdf, offer, tag):
    """The tag is read right before the title on the second page."""
    doc = pdf.Root.StructTreeRoot.K[0]
    title = paragraph_of(pdf, tablespan.again(offer)[-1])
    at = next(i for i, k in enumerate(doc.K) if k.objgen == title.objgen)
    doc.K = pikepdf.Array([*list(doc.K)[:at], tag, *list(doc.K)[at:]])


def heading_from_the_page_number(pdf, offer):
    """The page number's own paragraph becomes a heading that says something else."""
    e = paragraph_of(pdf, max(tablespan.between(offer)))
    e.S, e.ActualText = N.H2, pikepdf.String('The second survey')


def text_of_its_own(pdf, offer):
    """A paragraph with a run that the offer doesn't know."""
    page = pdf.pages[0].obj
    slots = pdf.Root.StructTreeRoot.ParentTree.Nums[1]
    number = len(slots)
    more = f'/P <</MCID {number}>> BDC BT /F1 8 Tf 1 0 0 1 40 90 Tm (Then the rain came.) Tj ET EMC\n'.encode()
    page.Contents = pdf.make_stream(page.Contents.read_bytes() + b'\n' + more)
    e = new_tag(pdf, 'P', K=pikepdf.Array([number]))
    slots.append(e)
    put_between(pdf, offer, e)


def of_the_note(**keys):
    def change(pdf, offer):
        e = paragraph_of(pdf, min(tablespan.between(offer)))
        for key, value in keys.items():
            e['/' + key] = value

    return change


def header_in_a_link(pdf, offer):
    """The first column name on the second page stands in a Link, after the link's area."""
    run = (2, *offer['parts'][1]['header'][0][0]['runs'][0])
    e = paragraph_of(pdf, run)
    link = new_tag(pdf, 'Link', 2, K=pikepdf.Array([link_area(pdf), run[2]]))
    link.P = e
    e.K = pikepdf.Array([link if k == run[2] else k for k in e.K])
    pdf.Root.StructTreeRoot.ParentTree.Nums[3][run[2]] = link


def header_with(kind='Span', **keys):
    def change(pdf, offer):
        run = (2, *offer['parts'][1]['header'][0][1]['runs'][0])
        e = paragraph_of(pdf, run)
        tag = new_tag(pdf, kind, 2, K=pikepdf.Array([run[2]]), **keys)
        tag.P = e
        e.K = pikepdf.Array([tag if k == run[2] else k for k in e.K])
        pdf.Root.StructTreeRoot.ParentTree.Nums[3][run[2]] = tag

    return change


def header_beside_an_object(pdf, offer):
    paragraph_of(pdf, (2, *offer['parts'][1]['header'][0][1]['runs'][0])).K.append(link_area(pdf))


CASES = {
    'the page number is a heading with its own words': (heading_from_the_page_number, 'A heading, a link'),
    'an empty heading with its own words': (
        lambda pdf, o: put_between(pdf, o, new_tag(pdf, 'H2', ActualText=pikepdf.String('Part Two'))),
        'A heading, a link',
    ),
    'an empty heading': (lambda pdf, o: put_between(pdf, o, new_tag(pdf, 'H2')), 'A heading, a link'),
    'a paragraph': (text_of_its_own, 'Other text is read between'),
    'a link': (
        lambda pdf, o: put_between(pdf, o, new_tag(pdf, 'Link', K=pikepdf.Array([link_area(pdf)]))),
        'A link or another object',
    ),
    'an object in a paragraph': (
        lambda pdf, o: put_between(pdf, o, new_tag(pdf, 'P', K=pikepdf.Array([link_area(pdf)]))),
        'A link or another object',
    ),
    'an object beside the tags': (lambda pdf, o: put_between(pdf, o, link_area(pdf)), 'Other content stands between'),
    'the note is a heading': (of_the_note(S=N.H3), 'A heading, a link'),
    'the note is a heading by another name': (
        lambda pdf, o: (
            of_the_note(S=N('/Kicker'))(pdf, o),
            pdf.Root.StructTreeRoot.__setitem__('/RoleMap', pikepdf.Dictionary(Kicker=N.H3)),
        ),
        'A heading, a link',
    ),
    'the note has its own spoken words': (of_the_note(ActualText=pikepdf.String('Note')), 'A heading, a link'),
    'the note has a name': (of_the_note(ID=pikepdf.String('n1')), 'A heading, a link'),
    'a column name printed again in a link': (header_in_a_link, 'A link or another object'),
    'a column name printed again in a link without its area': (header_with('Link'), 'holds a link or another tag'),
    'a column name printed again beside an object': (header_beside_an_object, "read between this table's words"),
    'a column name printed again with a name': (header_with(ID=pikepdf.String('c1')), 'would be lost'),
    'a column name printed again with spoken words': (
        header_with(ActualText=pikepdf.String('Homes')),
        'its own spoken text',
    ),
}


def snapshot(pdf):
    """Every object of the file as it stands."""
    return [
        (o.objgen, o.unparse(), o.read_raw_bytes() if isinstance(o, pikepdf.Stream) else b'')
        for o in pdf.objects
        if o is not None and o.objgen != (0, 0)
    ]


@pytest.mark.parametrize('name', CASES)
def test_nothing_else_may_be_read_between_the_pages(joined, name):
    change, why = CASES[name]
    path, o = joined
    with pikepdf.open(path) as pdf:
        tablespan.build(pdf, o, 1, 1, only_check=True)
        change(pdf, o)
        before = snapshot(pdf)
        with pytest.raises(tablereview.Refused, match=why):
            tablespan.build(pdf, o, 1, 1)
        assert snapshot(pdf) == before


def test_an_object_beside_a_column_name_is_found_wherever_it_is_read(joined):
    """The title of the second page is read after the table, with a link area in its paragraph."""
    path, o = joined
    with pikepdf.open(path) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        title = paragraph_of(pdf, (2, *o['parts'][1]['again'][0]))
        doc.K = pikepdf.Array([k for k in doc.K if k.objgen != title.objgen] + [title])
        tablespan.build(pdf, o, 1, 1, only_check=True)
        title.K.append(link_area(pdf))
        with pytest.raises(tablereview.Refused, match='holds a link'):
            tablespan.build(pdf, o, 1, 1)


def test_a_note_and_a_page_number_are_read_after_the_whole_table(joined, tmp_path):
    path, o = joined
    assert [len(p['between']) for p in o['parts']] == [
        6 + 1,
        0,
    ]  # the note's words and "41"; "42" stands under the last part
    with pikepdf.open(path) as pdf:
        tablespan.build(pdf, o, 1, 1)
        kinds = [str(k.S) for k in pdf.Root.StructTreeRoot.K[0].K]
    assert kinds == ['/P', '/Table', '/P', '/P', '/P']  # the title; the note, "41" and "42"


# ---- a failure after the first change
WRITES = ('second part', 'index', 'title', 'headers', 'names')  # the names: the tree of the header cells' IDs


@pytest.mark.parametrize('error', [tablereview.Refused, ValueError])
@pytest.mark.parametrize('place', WRITES)
def test_no_failure_after_the_first_change_is_a_refusal(named, monkeypatch, place, error):
    path, o = named
    broken = break_at(place, error)
    with pikepdf.open(path) as pdf:
        before = snapshot(pdf)
        for owner, name, value in broken:
            monkeypatch.setattr(owner, name, value)
        with pytest.raises((RuntimeError, ValueError)) as caught:
            tablespan.build(pdf, o, 2, 1)
        assert not isinstance(caught.value, tablereview.Refused) and snapshot(pdf) != before


def break_at(place, error):
    """[(module or class, name, what stands there now)]: the error comes at one step of the writing, and in no check before it."""
    written = []
    build, slot = tablereview.build, tablespan._Tree.slot

    def fail(*a, **k):
        raise error('stopped by the test')

    def counted(pdf, page, *a, only_check=False, **k):
        if not only_check:
            written.append(page)
            if place == 'second part' and len(written) == 2:
                fail()
        return build(pdf, page, *a, only_check=only_check, **k)

    def late(self, run):
        return fail() if len(written) == 2 else slot(self, run)

    out = [(tablereview, 'build', counted)]
    if place == 'index':
        out.append((tablespan._Tree, 'slot', late))
    if place in ('title', 'headers'):
        out.append((tablespan, {'title': '_take_out', 'headers': '_dress'}[place], fail))
    if place == 'names':
        ids = tablereview._ids
        out.append((tablereview, '_ids', lambda *a: fail() if len(written) == 2 else ids(*a)))
    if place == 'decoration':
        from lib import apply_hiding

        out.append((apply_hiding, '_write_streams', fail))
    if place == 'half the decoration':
        from lib import apply_hiding

        whole = apply_hiding._write_streams

        def half(run, plan):
            whole(run, plan)
            plan.done.pop()

        out.append((apply_hiding, '_write_streams', half))
    return out


@pytest.fixture(scope='module')
def approved(tmp_path_factory):
    """A run whose table over two pages a person approved. -> (the review folder, the PDF)"""
    with pytest.MonkeyPatch.context() as m:
        m.setenv('REVIEW_DRYRUN', 'off')
        m.setenv('VERAPDF', 'off')
        R, path = a_run(tmp_path_factory.mktemp('approved'), two)
        (t,) = data_of(R)[0]['addable']['scan_table']
        finish(R, [choice(t, header_rows=1, header_cols=1)])
    return R, path


BROKEN = """
import runpy, sys
sys.path[:0] = [{pipe!r}, {tests!r}]
import test_tablespan_guards as g
from lib import tablereview
if {place!r}:
    for owner, name, value in g.break_at({place!r}, getattr(tablereview, {error!r}, ValueError)):
        setattr(owner, name, value)
sys.argv = ['apply.py', {src!r}, {order!r}, {out!r}]
runpy.run_path({pipe!r} + '/apply.py', run_name='__main__')
"""


@pytest.mark.parametrize(
    'place, error',
    [
        ('', ''),  # nothing is broken: this way of starting apply.py builds the table
        ('second part', 'Refused'),
        ('title', 'Refused'),
        ('headers', 'ValueError'),
        ('decoration', 'Refused'),
        ('half the decoration', ''),
    ],
)
def test_a_failure_while_writing_saves_no_pdf(approved, tmp_path, place, error):
    R, path = approved
    out = str(tmp_path / 'out.pdf')
    tests = os.path.join(PIPE, 'tests')
    code = BROKEN.format(
        pipe=PIPE, tests=tests, place=place, error=error, src=path, order=str(R / 'workorder.json'), out=out
    )
    (tmp_path / 'broken.py').write_text(code)
    r = subprocess.run([sys.executable, str(tmp_path / 'broken.py')], capture_output=True, text=True, cwd=PIPE)
    if not place:
        assert r.returncode == 0 and tags(out, 'Table') == 1, r.stderr[-900:]
        return
    assert r.returncode != 0 and 'could not be built' in r.stderr and 'Nothing was written' in r.stderr, r.stderr[-900:]
    assert not os.path.exists(out)


# ---- every part of a saved offer
BOX = 'crop_box'
DAMAGE = {
    'no box': lambda p: p.pop(BOX),
    'box of None': lambda p: p.update({BOX: None}),
    'three numbers': lambda p: p.update({BOX: [0, 0, 9]}),
    'no width': lambda p: p.update({BOX: [9, 0, 9, 9]}),
    'upside down': lambda p: p.update({BOX: [0, 9, 9, 0]}),
    'not a number': lambda p: p.update({BOX: [0, 0, math.nan, 9]}),
    'without an end': lambda p: p.update({BOX: [0, 0, math.inf, 9]}),
    'words': lambda p: p.update({BOX: ['0', '0', '9', '9']}),
    'no picture': lambda p: p.pop('crop'),
    'a picture elsewhere': lambda p: p.update(crop='figures/../../a.png'),
    'an absolute path': lambda p: p.update(crop='/figures/a.png'),
    'no hash': lambda p: p.update(crop_sha256=None),
    'half a hash': lambda p: p.update(crop_sha256='ab' * 16),
    'another page': lambda p: p.update(page=3),
    'the page in words': lambda p: p.update(page='2'),
    'a row less': lambda p: p.update(rows=[6, 10]),
    'a row twice': lambda p: p.update(rows=[5, 11]),
    'no rows': lambda p: p.pop('rows'),
    'other column names': lambda p: p['header'][0][1].update(text='houses'),
    'no word on what stands between': lambda p: p.pop('between'),
}


@pytest.mark.parametrize('name', DAMAGE)
def test_an_offer_with_a_damaged_part_is_never_shown_or_built(approved, joined, tmp_path, name):
    R, _ = approved
    path, o = joined
    file = R / '_audit' / tablereview.FILE
    saved = file.read_text()
    data = json.loads(saved)
    DAMAGE[name](data['offers'][0]['parts'][1])
    try:
        file.write_text(json.dumps(data))
        got = approvals.load(str(R))
    finally:
        file.write_text(saved)
    assert (got['tables'], got['stale']) == ({}, 1)
    assert len(approvals.load(str(R))['tables']) == 1
    mine = copy.deepcopy(o)
    DAMAGE[name](mine['parts'][1])
    with pikepdf.open(path) as pdf, pytest.raises(tablereview.Refused):
        tablespan.build(pdf, mine, 1, 1)


def test_two_parts_need_two_pictures_and_the_first_is_the_offers_own(joined):
    _, o = joined
    assert tablespan.whole(o)
    same, other, lone = (copy.deepcopy(o) for _ in range(3))
    same['parts'][1]['crop'] = same['parts'][0]['crop']
    other[BOX] = [0, 0, 9, 9]
    del lone['parts']
    assert not any(map(tablespan.whole, (same, other, lone)))
    assert not tablespan.whole({**o, 'parts': [None, None]}) and not tablespan.whole({**o, 'parts': 3})


def test_apply_refuses_an_approval_with_a_damaged_part_and_changes_nothing(approved, tmp_path):
    """The hash fits the damaged offer, as it would in an order made from one."""
    R, path = approved
    wo = json.loads((R / 'workorder.json').read_text())
    (it,) = wo['tables_from_scans']
    del it['offer']['parts'][1][BOX]
    it['sha'] = tablereview.sha(it['offer'])
    order = tmp_path / 'run'
    order.mkdir()
    r, out, log = execute(order, path, tmp_path, wo)
    assert r.returncode == 0, r.stderr[-900:]
    assert log['tables_from_scans'] == {'built': [], 'refused': [{'page': 1, 'why': "its pages don't fit together"}]}
    assert tags(out, 'Table') == 0


def test_an_offer_is_not_made_when_a_part_has_no_usable_picture(tmp_path, monkeypatch):
    real = tablereview._picture

    def flat(page, pg, bbox, path):
        box = real(page, pg, bbox, path)
        return [0, 0, 0, 0] if '_p002' in path else box

    monkeypatch.setattr(tablereview, '_picture', flat)
    assert why_not(two(tmp_path / 'a.pdf')) == ['a part of it could not be read']
    assert not list(tmp_path.glob('figures/*_p00[12].png'))
