"""One link, one tag (lib/apply_links.py op_links): whatever tags hold a link's area in the PDF that comes in, one Link holds it afterwards, once, and the
index of the tags names that Link. What the other tags hold besides stays, and a tag with nothing left goes. Made-up books only.

    python -m pytest tests/test_link_holders.py -q
"""

import json

import pikepdf
import pytest
from test_band_rules import book
from test_hyphens import apply_verify

N = pikepdf.Name
WORDS = ['The harbor map', 'Boats and ships', 'Tides of the bay']
AREA = 'area'


def kids(tag):
    return [] if '/K' not in tag else list(tag.K) if isinstance(tag.K, pikepdf.Array) else [tag.K]


def shape(tag):
    """A tag as [its type, an MCID, 'area 0' for the first link of the PDF, [a tag inside it]]."""
    out = [str(tag.S)[1:]]
    for kid in kids(tag):
        if isinstance(kid, int) or '/MCID' in kid:
            out.append(int(kid) if isinstance(kid, int) else int(kid.MCID))
        elif '/Obj' in kid:
            out.append(f'{AREA} {int(kid.Obj.Nr)}')
        else:
            out.append(shape(kid))
    return out


class Tree:
    """The tag tree of a made-up book, for the change that a test makes to it."""

    def __init__(self, pdf):
        self.pdf, self.root = pdf, pdf.Root.StructTreeRoot
        self.doc = self.root.K[0]
        self.areas = []

    def area(self, line, page=1):
        """A link over one printed line, or over an empty part of the page (None)."""
        at = [70, 397, 400, 410] if line is None else [70, 697 - 30 * line, 400, 710 - 30 * line]
        nums, number = self.root.ParentTree.Nums, len(self.areas)
        place = self.pdf.pages[page - 1].obj
        note = pikepdf.Dictionary(
            Type=N.Annot,
            Subtype=N.Link,
            Rect=pikepdf.Array(at),
            Border=pikepdf.Array([0, 0, 0]),
            Dest=pikepdf.Array([self.pdf.pages[0].obj, N.Fit]),
            StructParent=50 + number,
            Nr=number,
        )
        note = self.pdf.make_indirect(note)
        nums.extend([50 + number, None])
        self.root.ParentTreeNextKey = 51 + number
        place.Annots = pikepdf.Array([*(place.get('/Annots') or []), note])
        self.areas.append(note)
        return note

    def objr(self, note):
        return pikepdf.Dictionary(Type=N.OBJR, Obj=note, Pg=self.pdf.pages[0].obj)

    def tag(self, kind, above, inside, **more):
        """A new tag at the end of `above`. What it takes from there (an MCID) leaves it, and the index names the new tag."""
        new = self.pdf.make_indirect(
            pikepdf.Dictionary(Type=N.StructElem, S=N('/' + kind), P=above, Pg=self.pdf.pages[0].obj, **more)
        )
        new.K = pikepdf.Array(inside)
        above.K = pikepdf.Array([*kids(above), new])
        self.names(new)
        return new

    def names(self, tag):
        nums = self.root.ParentTree.Nums
        for kid in kids(tag):
            if isinstance(kid, int):
                nums[1][kid] = tag
            elif '/Obj' in kid:
                nums[2 * len(self.pdf.pages) + 2 * int(kid.Obj.Nr) + 1] = tag

    def line(self, n):
        return self.doc.K[n]

    def drop(self, n):
        """Takes the n-th tag out of the Document, for its words to go somewhere else."""
        self.doc.K = pikepdf.Array([kid for at, kid in enumerate(self.doc.K) if at != n])


def tied(tmp_path, change, pages=None, tags=None):
    """(the tags in the Document, the log, verify.py's report, the result's path) of a book of three lines, each in a P, with the change made."""
    pages = pages or [[(n, text, 72, 700 - 30 * n, None) for n, text in enumerate(WORDS)]]
    src = book(str(tmp_path / 'b.pdf'), pages, tags or [('P', 1, [n]) for n in range(len(WORDS))])
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        change(Tree(pdf))
        pdf.save(src)
    out, log, ver = apply_verify(tmp_path, src)
    assert ver['index']['dangling'] == 0 and not log['rejected']
    tree = ver['tree']
    counts = ('annotations_unresolved', 'parenttree_missing', 'parenttree_mismatched', 'stale_OBJRs')
    assert [tree[key] for key in counts] == [0] * 4 and tree['content_mcids_not_in_tree'] == 0
    assert tree['nested_Link_in_Link'] == 0
    with pikepdf.open(out) as pdf:
        root = pdf.Root.StructTreeRoot
        assert one_link_each(pdf) and all('/S' in kid for kid in kids(root))
        return (
            [shape(kid) for top in kids(root) for kid in (kids(top) if top.S == N.Document else [top])],
            log,
            ver,
            out,
        )


def one_link_each(pdf):
    """Every link of the PDF is held once in the whole tree, by a Link that the index names for it, and no tag stands in two places."""
    root = pdf.Root.StructTreeRoot
    nums = root.ParentTree.Nums
    index = {int(nums[at]): nums[at + 1] for at in range(0, len(nums), 2)}
    held, seen, waiting = {}, [], [root]
    while waiting:
        tag = waiting.pop()
        for kid in kids(tag):
            if isinstance(kid, int) or '/MCID' in kid:
                continue
            if '/Obj' in kid:
                held.setdefault(kid.Obj.objgen, []).append(tag)
                continue
            assert kid.P.objgen == tag.objgen
            seen.append(kid.objgen)
            waiting.append(kid)
    areas = [note for page in pdf.pages for note in page.obj.get('/Annots') or []]
    for note in areas:
        (link,) = held.pop(note.objgen)
        assert link.S == N.Link and index[int(note.StructParent)].objgen == link.objgen
    return not held and len(seen) == len(set(seen))


PLAIN = [['P', 0], ['P', 1], ['P', 2]]
WRAPPED = [['P', ['Link', 0, 'area 0']], ['P', 1], ['P', 2]]


# ------------------------------------------------------------------ a tag that is no Link
@pytest.mark.parametrize('kind', ['P', 'Figure', 'Span', 'Part', 'Annot', 'Index', 'Reference'])
@pytest.mark.parametrize('beside', [True, False], ids=['beside the Document', 'in the Document'])
def test_a_tag_that_holds_only_the_area_goes(tmp_path, kind, beside):
    """fishers PDF 21: a P beside all other tags held the link, and still did after the link had a Link of its own."""

    def change(tree):
        tree.tag(kind, tree.root if beside else tree.doc, [tree.objr(tree.area(0))])

    got, _log, _ver, _out = tied(tmp_path, change)
    assert got == WRAPPED


@pytest.mark.parametrize('beside', [True, False], ids=['beside the Document', 'in the Document'])
def test_a_link_on_a_page_without_tagged_text(tmp_path, beside):
    """fishers PDF 21 itself: the page has no words, so the link is tied to the last ones before it."""

    def change(tree):
        note = tree.area(None, page=2)
        tree.tag('P', tree.root if beside else tree.doc, [tree.objr(note)])

    words = [(n, text, 72, 700 - 30 * n, None) for n, text in enumerate(WORDS)]
    got, log, _ver, _out = tied(tmp_path, change, pages=[words, []])
    assert got == [['P', 0], ['P', 1], ['P', 2, ['Link', 'area 0']]]
    assert [row['what'] for row in log['deferred'] if 'link' in row['what']] == ['link on a page with no tagged text']


def test_an_area_that_the_root_of_the_tree_holds_itself(tmp_path):
    def change(tree):
        tree.root.K = pikepdf.Array([*tree.root.K, tree.objr(tree.area(0))])

    assert tied(tmp_path, change)[0] == WRAPPED


@pytest.mark.parametrize('beside', [True, False], ids=['beside the Document', 'in the Document'])
@pytest.mark.parametrize('first', [True, False], ids=['before its words', 'after its words'])
def test_a_tag_that_holds_words_too_keeps_them(tmp_path, first, beside):
    """The area is over the first line, and the tag of the third line holds it."""

    def change(tree):
        objr = tree.objr(tree.area(0))
        inside = [objr, 2] if first else [2, objr]
        tree.drop(2)
        tree.tag('P', tree.root if beside else tree.doc, inside)

    assert tied(tmp_path, change)[0] == WRAPPED


@pytest.mark.parametrize('at', [0, 1, 2], ids=['before', 'between', 'after'])
def test_the_tag_of_the_linked_words_holds_the_area(tmp_path, at):
    """The words go into the Link, also when the area stood between two pieces of them."""
    pages = [[(0, 'The harbor', 72, 700, None), (1, 'map', 130, 700, None), (2, WORDS[1], 72, 670, None)]]

    def change(tree):
        inside = [0, 1]
        inside.insert(at, tree.objr(tree.area(0)))
        tree.line(0).K = pikepdf.Array(inside)
        tree.names(tree.line(0))

    got, _log, _ver, _out = tied(tmp_path, change, pages=pages, tags=[('P', 1, [0, 1]), ('P', 1, [2])])
    assert got == [['P', ['Link', 0, 1, 'area 0']], ['P', 2]]


def test_a_tag_with_another_tag_inside_stays(tmp_path):
    def change(tree):
        tree.drop(2)
        outer = tree.tag('Sect', tree.doc, [tree.objr(tree.area(0))])
        tree.tag('P', outer, [2])

    assert tied(tmp_path, change)[0] == [*WRAPPED[:2], ['Sect', ['P', 2]]]


def test_a_table_cell_that_held_only_the_area_stays(tmp_path):
    """Without its cell the row would have a hole."""

    def change(tree):
        tree.drop(2)
        row = tree.tag('TR', tree.tag('Table', tree.doc, []), [])
        tree.tag('TD', row, [2])
        tree.tag('TD', row, [tree.objr(tree.area(0))])

    assert tied(tmp_path, change)[0] == [*WRAPPED[:2], ['Table', ['TR', ['TD', 2], ['TD']]]]


# ------------------------------------------------------------------ a Link that is there already
@pytest.mark.parametrize('beside', [True, False], ids=['beside the Document', 'in the Document'])
def test_a_link_with_its_words_stays_as_it_is(tmp_path, beside):
    def change(tree):
        objr = tree.objr(tree.area(2))
        tree.drop(2)
        above = tree.root if beside else tree.tag('P', tree.doc, [])
        tree.tag('Link', above, [2, objr])

    link = ['Link', 2, 'area 0']
    assert tied(tmp_path, change)[0] == [*PLAIN[:2], link if beside else ['P', link]]


def test_the_link_of_the_words_takes_the_area_from_every_other_tag(tmp_path):
    def change(tree):
        note = tree.area(2)
        tree.drop(2)
        tree.tag('Link', tree.tag('P', tree.doc, []), [2])
        tree.tag('P', tree.root, [tree.objr(note)])
        tree.tag('Link', tree.tag('P', tree.doc, []), [tree.objr(note)])
        tree.tag('Link', tree.root, [tree.objr(note)])

    assert tied(tmp_path, change)[0] == [*PLAIN[:2], ['P', ['Link', 2, 'area 0']]]


def test_a_link_away_from_the_area_keeps_it_and_the_other_tag_does_not(tmp_path):
    """The area is over no words: the Link that has some is its Link, whichever of the tags comes last."""

    def change(tree):
        note = tree.area(None)
        tree.drop(2)
        tree.tag('Link', tree.tag('P', tree.doc, []), [2, tree.objr(note)])
        tree.tag('Link', tree.tag('P', tree.doc, []), [tree.objr(note)])
        tree.tag('P', tree.doc, [tree.objr(note)])

    assert tied(tmp_path, change)[0] == [*PLAIN[:2], ['P', ['Link', 2, 'area 0']]]


@pytest.mark.parametrize('kind', ['Link', 'Index', 'P'])
def test_a_tag_beside_the_document_with_several_areas(tmp_path, kind):
    """Each area gets a Link of its own at its own words; the second one took the first one's place in that tag."""

    def change(tree):
        tree.tag(kind, tree.root, [tree.objr(tree.area(n)) for n in range(3)])

    assert tied(tmp_path, change)[0] == [['P', ['Link', n, f'area {n}']] for n in range(3)]


def test_a_type_that_the_role_map_makes_a_link(tmp_path):
    def change(tree):
        tree.root.RoleMap = pikepdf.Dictionary(Hyperlink=N.Link)
        tree.tag('Hyperlink', tree.root, [tree.objr(tree.area(0))])

    assert tied(tmp_path, change)[0] == WRAPPED


# ------------------------------------------------------------------ the same area more than once
@pytest.mark.parametrize('kind', ['P', 'Link'])
@pytest.mark.parametrize('beside', [True, False], ids=['beside the Document', 'in the Document'])
def test_one_tag_holds_the_area_twice(tmp_path, kind, beside):
    def change(tree):
        note = tree.area(2)
        tree.drop(2)
        tree.tag(kind, tree.root if beside else tree.doc, [tree.objr(note), 2, tree.objr(note)])

    link = ['Link', 2, 'area 0']
    got, _log, _ver, _out = tied(tmp_path, change)
    assert [sorted(map(str, tag)) for tag in got[2:]] == [sorted(map(str, link if kind == 'Link' else ['P', link]))]


def test_many_tags_hold_the_area(tmp_path):
    def change(tree):
        note = tree.area(0)
        for above in (tree.root, tree.doc, tree.root, tree.doc):
            tree.tag('P', above, [tree.objr(note), tree.objr(note)])
        tree.line(1).K = pikepdf.Array([tree.objr(note), 1, tree.objr(note)])

    assert tied(tmp_path, change)[0] == WRAPPED


def test_a_page_that_lists_the_area_twice(tmp_path):
    """The second time it has its Link already."""

    def change(tree):
        note = tree.area(None)
        tree.tag('P', tree.doc, [tree.objr(note)])
        tree.pdf.pages[0].obj.Annots = pikepdf.Array([note, note])

    src = book(
        str(tmp_path / 'b.pdf'),
        [[(n, text, 72, 700 - 30 * n, None) for n, text in enumerate(WORDS)]],
        [('P', 1, [n]) for n in range(3)],
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        change(Tree(pdf))
        pdf.save(src)
    out, _log, ver = apply_verify(tmp_path, src)
    assert ver['tree']['annotations_unresolved'] == 0
    with pikepdf.open(out) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        assert json.dumps([shape(kid) for kid in kids(doc)]).count(AREA) == 1


def test_an_index_entry_that_is_missing_is_made(tmp_path):
    """The area names a place in the index that isn't there."""

    def change(tree):
        note = tree.area(0)
        tree.tag('P', tree.doc, [tree.objr(note)])
        nums = tree.root.ParentTree.Nums
        tree.root.ParentTree.Nums = pikepdf.Array(list(nums)[:-2])

    assert tied(tmp_path, change)[0] == WRAPPED


def test_areas_of_no_page_leave_the_root_of_the_tree(tmp_path):
    def change(tree):
        note = tree.area(0)
        tree.tag('P', tree.doc, [tree.objr(note)])
        gone = tree.pdf.make_indirect(pikepdf.Dictionary(Type=N.Annot, Subtype=N.Link, Nr=9))
        tree.root.K = pikepdf.Array([*tree.root.K, tree.objr(gone)])

    got, log, _ver, _out = tied(tmp_path, change)
    assert got == WRAPPED and log['applied']['links: references to off-page annotations removed'] == 1


@pytest.mark.parametrize('listed', [True, False])
def test_the_roots_only_child_is_written_as_a_list(tmp_path, listed):
    """A new Link writes the root's children as a list, as every result had them: a PDF whose links need nothing else stays the same file."""

    def change(tree):
        tree.root.K = pikepdf.Array([tree.doc]) if listed else tree.doc
        tree.area(0)

    path = tied(tmp_path, change)[-1]
    with pikepdf.open(path) as pdf:
        assert isinstance(pdf.Root.StructTreeRoot.K, pikepdf.Array) and len(pdf.Root.StructTreeRoot.K) == 1
