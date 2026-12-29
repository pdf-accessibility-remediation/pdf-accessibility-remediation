"""lib/altonly.py: the proof that an edited PDF differs from its parent in the alt text of figures and in nothing else.
Each edit below is one that lib/handedit.changed() does not list by itself, or that a person could make beside an alt text."""

import json
import os
import shutil

import pikepdf
import pytest

import handedit as cli
from lib import altonly, handedit, pikeloops  # noqa: F401
from review import altapplied, core

N, D, S, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.String, pikepdf.Array
XMP = (
    '<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/">'
    '<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{title}</rdf:li></rdf:Alt></dc:title><xmp:ModifyDate>{date}</xmp:ModifyDate>'
    '<xmpMM:InstanceID>uuid:{date}</xmpMM:InstanceID></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
)


def book(path):
    """Two pages with one of each thing that an edit could change."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding))
    for n in range(2):
        pdf.add_blank_page(page_size=(612, 792))
        page = pdf.pages[-1]
        page.Resources = D(Font=D(F1=font))
        page.StructParents, page.Tabs = n, N.S
        marks = ''.join(
            f'/P <</MCID {m}>> BDC BT /F1 10 Tf 72 {700 - 20 * m} Td (run {m}) Tj ET EMC\n' for m in range(6)
        )
        page.Contents = pdf.make_stream((marks + '/Artifact BMC BT /F1 8 Tf 300 20 Td (9) Tj ET EMC').encode())
    p1, p2 = pdf.pages[0].obj, pdf.pages[1].obj
    root = pdf.make_indirect(D(Type=N.StructTreeRoot, ParentTreeNextKey=3, RoleMap=D(Photo=N.Figure, Head=N.H1)))

    def tag(kind, parent, *kids, page=p1, **keys):
        e = pdf.make_indirect(D(Type=N.StructElem, S=N('/' + kind), P=parent, Pg=page, K=A(kids), **keys))
        if isinstance(parent.get('/K'), pikepdf.Array):
            parent.K.append(e)
        else:
            parent.K = A([e])
        return e

    doc = tag('Document', root)
    tags = [
        tag('Head', doc, 0, T=S('First')),
        tag('P', doc, 1),
        tag('Figure', doc, 2, Alt=S('A boat')),
        tag('Photo', doc, 3, Alt=S('A tree')),
    ]
    row = tag('TR', tag('Table', doc))
    tags += [tag('TH', row, 4, A=D(O=N.Table, Scope=N.Column)), tag('TD', row, 5)]
    more = [
        tag('P', doc, 0, page=p2, Lang=S('haw')),
        tag('Formula', doc, 1, page=p2, Alt=S('x plus y')),
        tag('Span', doc, 2, page=p2, E=S('Doctor')),
        tag('P', doc, 3, page=p2),
        tag('P', doc, 4, page=p2),
        tag('P', doc, 5, page=p2),
    ]
    link = pdf.make_indirect(
        D(
            Type=N.Annot,
            Subtype=N.Link,
            Rect=[72, 600, 200, 612],
            Contents=S('Page 2'),
            StructParent=2,
            Dest=A([p2, N.Fit]),
        )
    )
    note = pdf.make_indirect(D(Type=N.Annot, Subtype=N.Text, Rect=[300, 600, 320, 620], Contents=S('A note')))
    pdf.pages[0].Annots = A([link, note])
    held = tag('Link', doc, D(Type=N.OBJR, Obj=link))
    root.ParentTree = pdf.make_indirect(D(Nums=A([0, A(tags), 1, A(more), 2, held])))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo, pdf.Root.Lang, pdf.Root.ViewerPreferences = D(Marked=True), S('en'), D(DisplayDocTitle=True)
    pdf.Root.PageLabels = D(Nums=A([0, D(S=N.r), 1, D(S=N.D)]))
    with pdf.open_outline() as outline:
        outline.root += [pikepdf.OutlineItem('First', 0), pikepdf.OutlineItem('Second', 1)]
    pdf.Root.Names = D(Dests=D(Names=A([S('one'), A([p1, N.Fit])])))
    pdf.docinfo['/Title'], pdf.docinfo['/ModDate'] = 'The Harbor', 'D:20260101000000Z'
    pdf.Root.Metadata = pdf.make_stream(
        XMP.format(title='The Harbor', date='2026-01-01').encode(), Type=N.Metadata, Subtype=N.XML
    )
    pdf.save(path)


def find(pdf, **want):
    return next(
        o
        for o in pdf.objects
        if isinstance(o, pikepdf.Dictionary) and all(str(o.get('/' + k)) == v for k, v in want.items())
    )


def new_alt(pdf):
    find(pdf, Alt='A boat').Alt = S('A small boat in the harbor')


def proved(tmp_path, *edits, **how):
    parent, child = tmp_path / 'parent.pdf', tmp_path / 'child.pdf'
    book(parent)
    with pikepdf.open(parent) as pdf:
        for edit in edits:
            edit(pdf)
        pdf.save(child, **how)
    return altonly.prove_alt_only(str(parent), str(child))


# ---- what may differ
def role_mapped_alt(pdf):
    find(pdf, Alt='A tree').Alt = S('A tall tree')


def no_alt(pdf):
    del find(pdf, S='/Figure').Alt


def emptied_alt(pdf):
    find(pdf, S='/Figure').Alt = S('')


def dates(pdf):
    pdf.docinfo['/ModDate'], pdf.docinfo['/CreationDate'] = 'D:20261227000000Z', 'D:20261227000000Z'
    pdf.Root.Metadata.write(XMP.format(title='The Harbor', date='2026-12-27').encode())


def one_kid_alone(pdf):
    p = find(pdf, T='First')
    p.K = p.K[0]


def split_index(pdf):
    root = pdf.Root.StructTreeRoot
    nums = list(root.ParentTree.Nums)
    root.ParentTree = D(
        Kids=A(
            [
                pdf.make_indirect(D(Limits=[0, 0], Nums=A(nums[:2]))),
                pdf.make_indirect(D(Limits=[1, 2], Nums=A(nums[2:]))),
            ]
        )
    )


def other_numbers(pdf):
    for _ in range(7):
        pdf.make_indirect(D(Filler=True))
    for page in pdf.pages:
        page.Resources = pdf.make_indirect(page.Resources)


def packed(pdf):
    for page in pdf.pages:
        page.Contents = A([pdf.make_stream(page.Contents.read_bytes().replace(b'\n', b'  \n'))])


SAME = [role_mapped_alt, no_alt, emptied_alt, dates, one_kid_alone, split_index, other_numbers, packed]


@pytest.mark.parametrize('edit', SAME, ids=lambda f: f.__name__)
def test_alt_text_and_the_way_the_file_is_stored_may_differ(tmp_path, edit):
    got = proved(tmp_path, new_alt, edit)
    assert got['same'] is True and got['reasons'] == [] and got['checked']


@pytest.mark.parametrize(
    'how',
    [
        dict(object_stream_mode=pikepdf.ObjectStreamMode.generate),
        dict(linearize=True),
        dict(compress_streams=False),
        dict(qdf=True),
    ],
    ids=str,
)
def test_a_file_saved_another_way_is_still_the_same(tmp_path, how):
    assert proved(tmp_path, new_alt, **how)['same'] is True


# ---- the 12 blind spots
def link_target(pdf):
    find(pdf, Subtype='/Link').Dest = A([pdf.pages[0].obj, N.Fit])


def bookmark(pdf):
    find(pdf, Title='Second').Title = S('Second, changed')


def title(pdf):
    pdf.docinfo['/Title'] = 'Another Title'


def header_scope(pdf):
    find(pdf, S='/TH').A.Scope = N.Row


def expansion(pdf):
    find(pdf, S='/Span').E = S('Drive')


def tag_title(pdf):
    find(pdf, T='First').T = S('Second')


def decorative_mark(pdf):
    page = pdf.pages[0]
    page.Contents = pdf.make_stream(page.Contents.read_bytes().replace(b'/P <</MCID 1>> BDC', b'/Artifact BMC'))


def tab_order(pdf):
    pdf.pages[0].Tabs = N.R


def page_labels(pdf):
    pdf.Root.PageLabels.Nums[1].S = N.R


def role_map(pdf):
    pdf.Root.StructTreeRoot.RoleMap.Head = N.H2


def annotation(pdf):
    find(pdf, Subtype='/Text').Contents = S('Another note')


def alt_of_no_figure(pdf):
    find(pdf, S='/Formula').Alt = S('x minus y')


BLIND_SPOTS = [
    link_target,
    bookmark,
    title,
    header_scope,
    expansion,
    tag_title,
    decorative_mark,
    tab_order,
    page_labels,
    role_map,
    annotation,
    alt_of_no_figure,
]


# ---- and more of the same kind
def spoken_text_of_the_figure(pdf):
    find(pdf, S='/Figure').ActualText = S('boat')


def language_of_a_tag(pdf):
    find(pdf, Lang='haw', S='/P').Lang = S('en')


def language_of_the_book(pdf):
    pdf.Root.Lang = S('haw')


def title_in_the_metadata(pdf):
    pdf.Root.Metadata.write(XMP.format(title='Another', date='2026-01-01').encode())


def no_metadata(pdf):
    del pdf.Root.Metadata


def reading_order(pdf):
    doc = pdf.Root.StructTreeRoot.K[0]
    kids = list(doc.K)
    doc.K = A([kids[1], kids[0], *kids[2:]])


def two_tags_swap_their_text(pdf):
    a, b = [o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/P' and '/Lang' not in o][
        -2:
    ]
    a.K, b.K = b.K, a.K


def index_names_a_like_tag(pdf):
    nums = pdf.Root.StructTreeRoot.ParentTree.Nums
    nums[3][3], nums[3][4] = nums[3][4], nums[3][3]


def figure_becomes_a_paragraph(pdf):
    find(pdf, S='/Figure').S = N.P


def a_type_mapped_to_figure(pdf):
    pdf.Root.StructTreeRoot.RoleMap.Formula = N.Figure


def printed_words(pdf):
    page = pdf.pages[1]
    page.Contents = pdf.make_stream(page.Contents.read_bytes().replace(b'(run 3)', b'(ran 3)'))


def named_place(pdf):
    pdf.Root.Names.Dests.Names[1][0] = pdf.pages[1].obj


def opens_elsewhere(pdf):
    pdf.Root.OpenAction = A([pdf.pages[1].obj, N.Fit])


def a_script(pdf):
    pdf.Root.Names.JavaScript = D(Names=A([S('x'), D(S=N.JavaScript, JS=S('1'))]))


def viewer_setting(pdf):
    pdf.Root.ViewerPreferences.DisplayDocTitle = False


def page_size(pdf):
    pdf.pages[1].MediaBox = [0, 0, 600, 792]


def turned_page(pdf):
    pdf.pages[1].Rotate = 90


def one_page_fewer(pdf):
    del pdf.pages[1]


def pages_in_another_order(pdf):
    pdf.pages.reverse()


def other_font(pdf):
    find(pdf, BaseFont='/Helvetica').BaseFont = N.Courier


def link_words(pdf):
    find(pdf, Subtype='/Link').Contents = S('Page 3')


def no_tags(pdf):
    del pdf.Root.StructTreeRoot


def spaces_around_the_title_in_the_metadata(pdf):
    pdf.Root.Metadata.write(XMP.format(title=' The Harbor', date='2026-01-01').encode())


def labels_in_two_nodes(first, second):
    """The page labels split into two nodes that say these first and last keys."""

    def edit(pdf):
        nums = list(pdf.Root.PageLabels.Nums)
        pdf.Root.PageLabels = D(Kids=A([D(Limits=A(first), Nums=A(nums[:2])), D(Limits=A(second), Nums=A(nums[2:]))]))

    edit.__name__ = f'labels_{first}_{second}'
    return edit


def labels_without_limits(pdf):
    pdf.Root.PageLabels = D(Kids=A([D(Nums=pdf.Root.PageLabels.Nums)]))


def labels_out_of_order(pdf):
    nums = list(pdf.Root.PageLabels.Nums)
    pdf.Root.PageLabels = D(Nums=A(nums[2:] + nums[:2]))


OTHERS = [
    spoken_text_of_the_figure,
    language_of_a_tag,
    language_of_the_book,
    title_in_the_metadata,
    no_metadata,
    reading_order,
    two_tags_swap_their_text,
    index_names_a_like_tag,
    figure_becomes_a_paragraph,
    a_type_mapped_to_figure,
    printed_words,
    named_place,
    opens_elsewhere,
    a_script,
    viewer_setting,
    page_size,
    turned_page,
    one_page_fewer,
    pages_in_another_order,
    other_font,
    link_words,
    no_tags,
    spaces_around_the_title_in_the_metadata,
    labels_in_two_nodes([0, 1], [1, 1]),
    labels_in_two_nodes([0, 0], [0, 0]),
    labels_without_limits,
    labels_out_of_order,
]


def test_page_labels_split_correctly_are_the_same(tmp_path):
    assert proved(tmp_path, new_alt, labels_in_two_nodes([0, 0], [1, 1]))['same'] is True


def test_the_name_of_a_place_is_compared_byte_by_byte(tmp_path):
    """A link finds its place by the bytes of the name: the same letters in another encoding lead nowhere."""

    def named(pdf):
        find(pdf, Subtype='/Link').Dest = S(b'one')

    def in_utf16(pdf):
        find(pdf, Subtype='/Link').Dest = S(b'\xfe\xff' + 'one'.encode('utf-16-be'))

    parent, child = tmp_path / 'named.pdf', tmp_path / 'utf16.pdf'
    book(parent)
    for source, target, edits in ((parent, parent, [named]), (parent, child, [in_utf16, new_alt])):
        with pikepdf.open(source, allow_overwriting_input=True) as pdf:
            for edit in edits:
                edit(pdf)
            pdf.save(target)
    with pikepdf.open(parent) as a, pikepdf.open(child) as b:
        ours, theirs = (find(pdf, Subtype='/Link').Dest for pdf in (a, b))
        assert str(ours) == str(theirs) and bytes(ours) != bytes(theirs)
    got = altonly.prove_alt_only(str(parent), str(child))
    assert got['same'] is False and '/Dest' in got['reasons'][0]


def test_a_text_that_a_person_reads_may_be_stored_in_another_encoding(tmp_path):
    def words_in_utf16(pdf):
        find(pdf, Subtype='/Text').Contents = S(b'\xfe\xff' + 'A note'.encode('utf-16-be'))

    assert proved(tmp_path, new_alt, words_in_utf16)['same'] is True


@pytest.mark.parametrize('edit', BLIND_SPOTS + OTHERS, ids=lambda f: f.__name__)
def test_any_other_change_is_found_even_beside_a_new_alt_text(tmp_path, edit):
    got = proved(tmp_path, new_alt, edit)
    assert got['same'] is False and got['reasons'], edit.__name__


def test_there_are_twelve_blind_spots():
    assert len(BLIND_SPOTS) == 12


# ---- files that can't be compared
def test_nothing_is_proven_about_a_file_that_cannot_be_read(tmp_path):
    good, bad = tmp_path / 'good.pdf', tmp_path / 'bad.pdf'
    book(good)
    bad.write_bytes(b'%PDF-1.7\nnot a PDF')
    cut = tmp_path / 'cut.pdf'
    cut.write_bytes(good.read_bytes()[:700])
    for child in (bad, cut, tmp_path / 'missing.pdf'):
        got = altonly.prove_alt_only(str(good), str(child))
        assert got['same'] is False and got['reasons'] and set(got) == {'same', 'reasons', 'checked'}


def test_a_damaged_index_is_not_proven(tmp_path):
    def circle(pdf):
        tree = pdf.Root.StructTreeRoot.ParentTree
        tree.Kids = A([tree])

    assert proved(tmp_path, circle)['same'] is False


def test_a_protected_copy_is_not_proven(tmp_path):
    got = proved(tmp_path, new_alt, encryption=pikepdf.Encryption(owner='o', user=''))
    assert got['same'] is False and 'protected' in got['reasons'][0]


# ---- hand_edit.json
def imported(tmp_path, edit, reviewed=True, base='output'):
    """handedit.py import of an edited copy into a run folder that holds only what the import reads."""
    run = tmp_path / 'runs' / 'book' / 'first'
    run.mkdir(parents=True)
    book(run / 'out.pdf')
    original = tmp_path / 'original.pdf'
    shutil.copyfile(run / 'out.pdf', original)
    rec = {
        'document': {
            'output': 'out.pdf',
            'output_sha256': cli.sha_file(run / 'out.pdf'),
            'sha256': cli.sha_file(original),
        }
    }
    if reviewed:
        rec['review'] = {'workorder': {'reviewer': 'Kim', **(reviewed if isinstance(reviewed, dict) else {})}}
    (run / 'record.json').write_text(json.dumps(rec))
    edited = tmp_path / 'edited.pdf'
    with pikepdf.open(run / 'out.pdf') as pdf:
        edit(pdf)
        pdf.save(edited)
    more = ['--base', 'original', '--base-pdf', str(original)] if base == 'original' else []
    cli.bring_back([str(run), str(edited), '--by', 'Kim', '--note', 'alt text', '--label', 'he1', '--no-run', *more])
    return json.load(open(os.path.join(run.parent, 'he1', '_handedit', 'hand_edit.json'), encoding='utf-8'))


def test_hand_edit_json_holds_the_proof_of_a_reviewed_parent(tmp_path):
    he = imported(tmp_path, new_alt)
    assert he['alt_only_proof'] == {
        'same': True,
        'reasons': [],
        'checked': altonly.CHECKED,
        'parent_sha256': he['base_sha256'],
        'edited_sha256': he['edited']['sha256'],
    }
    assert [x['after'] for x in he['alt_changed']] == ['A small boat in the harbor']


def figure(obj, alt, shas=('s',), **k):
    return {'obj': obj, 'page': 1, 'pages': [1], 'alt': alt, 'actual': None, 'shas': list(shas), **k}


def edit_of(before, after, **k):
    """hand_edit.json as an import writes it for these figures of one page."""
    done, open_ = handedit._alt_changes(before, after, {'to': {1: 1}}, set())
    return {
        'base_sha256': 'a',
        'edited': {'sha256': 'b'},
        'alt_changed': done,
        'alt_unpaired': open_,
        'alt_only_proof': {'same': True, 'reasons': [], 'checked': ['x'], 'parent_sha256': 'a', 'edited_sha256': 'b'},
        **k,
    }


def test_the_short_review_takes_only_a_figure_that_is_known_for_sure():
    boat, tree = figure('1 0', 'A boat'), figure('2 0', 'A tree', ('t',))
    good = edit_of([boat, tree], [figure('7 0', 'A small boat'), figure('8 0', 'A tree', ('t',))])
    assert handedit.known_alt_rows(good) == [{'obj': '7 0', 'page': 1, 'before': 'A boat', 'after': 'A small boat'}]
    for bad in (
        edit_of(
            [boat, figure('2 0', 'A tree')], [figure('7 0', 'A small boat'), figure('8 0', 'A tree')]
        ),  # two figures with one picture
        edit_of([figure('1 0', 'A map', ())], [figure('7 0', 'A chart', ())]),  # a drawing, known by its order only
        edit_of([boat], [figure('7 0', '')]),
        edit_of([boat], [figure('7 0', None)]),  # no text left
        edit_of([boat], [figure('7 0', 'A small boat', masked=True)]),  # read by other words
        {**good, 'base_sha256': 'c'},
        {**good, 'edited': {'sha256': 'c'}},
        {**good, 'edited': None},
    ):  # other files
        assert handedit.known_alt_rows(bad) is None, bad


@pytest.mark.parametrize('where', ['the figure', 'a tag above it'])
def test_a_figure_that_is_read_by_other_words_is_marked(tmp_path, where):
    path = tmp_path / 'book.pdf'
    book(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        tag = find(pdf, S='/Figure')
        (tag if where == 'the figure' else tag.P).ActualText = S('Other words')
        pdf.save(path)
    boat, tree = handedit.figures(str(path))
    assert boat['alt'] == 'A boat' and boat['masked'] is True and ('masked' in tree) == (where != 'the figure')


@pytest.mark.parametrize(
    'open_',
    [{'counts': {'accepted_unreviewed': 1}}, {'gaps': [{'id': 'x'}]}, {'language': {'not_reviewed': 2}}],
    ids=str,
)
def test_no_proof_when_the_earlier_review_left_something_open(tmp_path, open_):
    assert 'alt_only_proof' not in imported(tmp_path, new_alt, reviewed=open_)


# ---- the result of applying the work order (review/altapplied.py)
def waiting(tmp_path, monkeypatch, applied=(), alts=('A boat', 'A small boat')):
    """A run that is about to stop for the review of an edited copy: (its folder, the edited PDF, hand_edit.json's path). applied: what the pipeline's own
    steps change."""
    run, parent = tmp_path / 'child', tmp_path / 'parent'
    (run / '_handedit').mkdir(parents=True)
    parent.mkdir()
    book(parent / 'out.pdf')
    edited = run / '_handedit' / 'edited.pdf'
    with pikepdf.open(parent / 'out.pdf') as pdf:
        new_alt(pdf)
        pdf.save(edited)
    he = edit_of(
        [figure('1 0', alts[0])],
        [figure('7 0', alts[1])],
        base_sha256=cli.sha_file(parent / 'out.pdf'),
        edited={'sha256': cli.sha_file(edited)},
        parent={'run': str(parent), 'output': 'out.pdf'},
    )
    he['alt_only_proof'].update(parent_sha256=he['base_sha256'], edited_sha256=he['edited']['sha256'])
    path = run / '_handedit' / 'hand_edit.json'
    path.write_text(json.dumps(he))
    (run / 'workorder.ai.json').write_text('{}')

    def run_apply(pdf_path, wo, out, role=None):
        with pikepdf.open(pdf_path) as pdf:
            for change in applied:
                change(pdf)
            pdf.save(out)
        return 0, {}

    monkeypatch.setattr(core, 'run_apply', run_apply)
    return run, edited, path


def test_the_short_review_opens_when_the_steps_change_nothing_else(tmp_path, monkeypatch):
    run, edited, path = waiting(tmp_path, monkeypatch)
    assert core.hand_edit(str(run))['alt_only'] is None  # not compared yet
    assert altapplied.after_apply(str(run), str(edited))['same'] is True
    assert [r['after'] for r in core.hand_edit(str(run))['alt_only']['rows']] == ['A small boat']
    (run / 'workorder.ai.json').write_text('{"alt": []}')  # another order than the one that was applied
    assert core.hand_edit(str(run))['alt_only'] is None


def test_the_full_review_opens_when_the_steps_change_more(tmp_path, monkeypatch):
    run, edited, path = waiting(tmp_path, monkeypatch, applied=[reading_order])
    got = altapplied.after_apply(str(run), str(edited))
    assert got['same'] is False and got['reasons'] and json.loads(path.read_text())[core.ALT_APPLIED] == got
    assert core.hand_edit(str(run))['alt_only'] is None


def test_an_edit_that_needs_the_full_review_is_not_applied_for_it(tmp_path, monkeypatch):
    run, edited, _ = waiting(tmp_path, monkeypatch, alts=('A boat', ''))
    monkeypatch.setattr(core, 'run_apply', None)
    assert altapplied.after_apply(str(run), str(edited)) is None


def test_the_short_review_is_not_for_an_earlier_pdf_that_changed(tmp_path, monkeypatch):
    run, edited, _ = waiting(tmp_path, monkeypatch)
    book_again = tmp_path / 'parent' / 'out.pdf'
    book_again.write_bytes(book_again.read_bytes() + b'\n')
    assert (
        altapplied.after_apply(str(run), str(edited))['same'] is False and core.hand_edit(str(run))['alt_only'] is None
    )


def test_the_finished_pdf_is_compared_too(tmp_path, monkeypatch):
    run, edited, path = waiting(tmp_path, monkeypatch)
    altapplied.after_apply(str(run), str(edited))
    he, other = json.loads(path.read_text()), tmp_path / 'other.pdf'
    with pikepdf.open(edited) as pdf:
        reading_order(pdf)
        pdf.save(other)
    alone, more = (
        {'changes': [{'where': 'alt', 'change': 'added'}]},
        {'changes': [{'where': 'alt'}, {'where': 'retype'}]},
    )
    assert altapplied.finished(he, str(edited), alone) == {'same': True, 'reasons': []}
    assert altapplied.finished(he, str(other), alone)['same'] is False
    assert altapplied.finished(he, str(other), more) is None  # the person changed more than alt texts, so more differs
    assert altapplied.finished({**he, core.ALT_APPLIED: {'same': False}}, str(edited), alone) is None


def test_hand_edit_json_says_what_else_changed(tmp_path):
    he = imported(tmp_path, link_target)
    assert he['alt_only_proof']['same'] is False and '/Dest' in he['alt_only_proof']['reasons'][0]


@pytest.mark.parametrize(
    'how', [dict(reviewed=False), dict(base='original')], ids=['parent not reviewed', 'made from the original']
)
def test_no_proof_without_a_reviewed_result_to_compare_with(tmp_path, how):
    assert 'alt_only_proof' not in imported(tmp_path, new_alt, **how)


def test_the_proof_is_read_from_the_library(tmp_path):
    parent = tmp_path / 'parent.pdf'
    book(parent)
    assert (
        handedit.alt_only(str(parent), str(parent), 'output', {'review': {'workorder': {'reviewer': 'Kim'}}})[
            'alt_only_proof'
        ]['same']
        is True
    )
    assert handedit.alt_only(str(parent), str(parent), 'output', {}) == {}
