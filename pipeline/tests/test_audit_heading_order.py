"""audit.py reads a tag that holds text of its own and tags inside it in the order of its /K (#227; checklist 7.4): a Span in the middle of a title is read
in the middle, not after the title's own words. Made-up PDFs only, nothing is sent.

    python -m pytest tests/test_audit_heading_order.py -q
"""

import json
import os
import re
import subprocess
import sys

import pikepdf
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import pikeloops  # noqa: E402,F401

N = pikepdf.Name
D = pikepdf.Dictionary


def run(mcid):
    """A piece of a title: marked text of the tag itself."""
    return lambda book, parent, page: mcid


def reference(mcid, page=None, form=None):
    """The same, named by a marked-content reference: on another page, or inside a form drawn on a page."""

    def make(book, parent, _page):
        out = D(Type=N.MCR, MCID=mcid)
        if page:
            out.Pg = book.pdf.pages[page - 1].obj
        if form:
            out.Stm = book.forms[form]
        return out

    return make


def span(*pieces, page=None):
    """A piece of a title: a tag inside it."""
    return lambda book, parent, on: book.tag('Span', parent, pieces, page or on)


class Book:
    """pages: the texts of each page, one run each (the MCID is the place in the list). forms: {name: (page that draws it, its texts)}."""

    def __init__(self, pages, forms=None):
        self.pdf, self.forms = pikepdf.new(), {}
        self.font = D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
        for number, texts in enumerate(pages):
            self.pdf.pages.append(
                pikepdf.Page(
                    D(
                        Type=N.Page,
                        MediaBox=[0, 0, 432, 576],
                        StructParents=number,
                        Resources=D(Font=D(F1=self.font), XObject=D()),
                        Contents=pikepdf.Stream(self.pdf, self.content(texts, 500)),
                    )
                )
            )
        for name, (page, texts) in (forms or {}).items():
            form = pikepdf.Stream(self.pdf, self.content(texts, 300))
            form.Type, form.Subtype, form.BBox = N.XObject, N.Form, [0, 0, 432, 576]
            form.Resources = D(Font=D(F1=self.font))
            self.forms[name] = self.pdf.make_indirect(form)
            drawn = self.pdf.pages[page - 1]
            drawn.obj.Resources.XObject[N('/' + name)] = self.forms[name]
            drawn.contents_add(f'\nq /{name} Do Q\n'.encode())
        self.root = self.pdf.make_indirect(D(Type=N.StructTreeRoot))
        self.document = self.pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=self.root, K=pikepdf.Array()))
        self.root.K = self.document

    def content(self, texts, top):
        """One word after another on one line, so the order on the page is the order of the list."""
        return ''.join(
            f'/P <</MCID {mcid}>> BDC BT /F1 11 Tf {40 + 90 * mcid} {top} Td ({text} ) Tj ET EMC\n'
            for mcid, text in enumerate(texts)
        ).encode()

    def tag(self, kind, parent, pieces, page):
        node = self.pdf.make_indirect(D(Type=N.StructElem, S=N('/' + kind), P=parent, Pg=self.pdf.pages[page - 1].obj))
        node.K = pikepdf.Array([piece(self, node, page) for piece in pieces])
        return node

    def add(self, kind, *pieces, page=1):
        self.document.K.append(self.tag(kind, self.document, pieces, page))
        return self.document.K[-1]

    def save(self, path):
        self.pdf.Root.StructTreeRoot = self.root
        self.pdf.Root.MarkInfo, self.pdf.Root.Lang = D(Marked=True), pikepdf.String('en')
        self.pdf.save(path)
        return str(path)


def start(book, tmp_path):
    """audit.py on the book, with no veraPDF."""
    return subprocess.run(
        [sys.executable, 'audit.py', book.save(tmp_path / 'book.pdf'), str(tmp_path / 'audit')],
        cwd=HERE,
        env=dict(os.environ, VERAPDF=str(tmp_path / 'none')),
        capture_output=True,
        text=True,
        timeout=60,
    )


def audit(book, tmp_path):
    """(digest.json, fulltext.json) of the book."""
    r = start(book, tmp_path)
    assert r.returncode == 0, r.stderr
    return tuple(
        json.loads((tmp_path / 'audit' / name).read_text(encoding='utf-8')) for name in ('digest.json', 'fulltext.json')
    )


def titles(book, tmp_path):
    digest, full = audit(book, tmp_path)
    assert all(full['elements'][h['obj']] == h['text'] for h in digest['headings'])
    return [h['text'] for h in digest['headings']]


@pytest.mark.parametrize(
    'words, pieces',
    [
        (['Hulihia,', 'the', 'Turning'], [span(run(0)), run(1), run(2)]),
        (['Paddling', 'Hulihia', 'Home'], [run(0), span(run(1)), run(2)]),
        (['The', 'Turning', 'Hulihia'], [run(0), run(1), span(run(2))]),
        (['Kai,', 'the', 'Sea', 'Moana'], [span(run(0)), run(1), run(2), span(run(3))]),
        (['One', 'Two', 'Three', 'Four'], [run(0), span(run(1), span(run(2)), run(3))]),
        (['One', 'Two', 'Three'], [reference(0), span(reference(1)), reference(2)]),
    ],
    ids=['first', 'middle', 'last', 'both ends', 'inside each other', 'references'],
)
def test_a_title_reads_as_it_is_printed(tmp_path, words, pieces):
    book = Book([words])
    book.add('H1', *pieces)
    assert titles(book, tmp_path) == [' '.join(words)]


def test_the_order_is_the_tag_trees_and_not_the_pages(tmp_path):
    """The audit shows what a screen reader reads: a title that really is tagged out of order still looks so."""
    book = Book([['Hulihia,', 'the', 'Turning']])
    book.add('H1', run(1), run(2), span(run(0)))
    assert titles(book, tmp_path) == ['the Turning Hulihia,']


def test_text_on_two_pages_and_in_a_form_keeps_its_place(tmp_path):
    """The same number on two pages and in a form names three runs."""
    book = Book([['Start', 'Boats'], ['Nets', 'End']], {'Fm0': (1, ['Harbor', 'Tides'])})
    book.add('H1', run(0), span(reference(0, page=2)), reference(0, page=1, form='Fm0'), span(run(1), page=2))
    book.add('H2', reference(1, page=1, form='Fm0'), span(run(1)))
    assert titles(book, tmp_path) == ['Start Nets Harbor End', 'Tides Boats']


def test_an_annotation_among_the_pieces_moves_nothing(tmp_path):
    book = Book([['See', 'the', 'Harbor']])
    mark = lambda b, parent, page: D(Type=N.OBJR, Pg=b.pdf.pages[0].obj, Obj=b.pdf.make_indirect(D(Type=N.Annot)))
    book.add('H1', mark, run(0), mark, span(run(1), mark), run(2))
    assert titles(book, tmp_path) == ['See the Harbor']


def test_what_is_judged_by_the_characters_reads_them_in_the_same_order(tmp_path):
    """A short bold line, its neighbors and a container's own runs come from the same walk."""
    book = Book([['Opening', 'Hulihia,', 'the', 'Turning', 'Closing']])
    book.add('H1', run(0))
    group = book.add('Sect')
    group.K.append(book.tag('H2', group, [span(run(1)), run(2), run(3)], 1))
    book.add('P', run(4))
    digest, full = audit(book, tmp_path)
    (section,) = [x for x in full['reading_order'] if x['style'] == 'Sect']
    assert section['text'] == 'Hulihia, the Turning'
    assert [x.strip() for x in section['runs']] == ['Hulihia,', 'the', 'Turning']
    assert digest['headings'][0]['next'] == 'Sect: Hulihia, the Turning'


@pytest.mark.parametrize('to', ['itself', 'the Document tag', 'the root'])
def test_a_tag_tree_that_leads_back_to_itself_stops_with_the_reason(tmp_path, to):
    """A damaged file: a tag names one that it stands in. The audit ran without end; it stops now, before anything is sent to the AI."""
    book = Book([['Hulihia,', 'the', 'Turning', 'Closing']])
    back = lambda b, parent, page: {'itself': parent, 'the Document tag': b.document, 'the root': b.root}[to]
    book.add('H1', span(run(0)), run(1), span(run(2), back))
    book.add('P', run(3))
    r = start(book, tmp_path)
    assert (r.returncode, r.stderr.splitlines()[-1]) == (
        3,
        'audit: stopped: the tags lead back to a tag that they stand in, so they have no end; a person must repair the tag tree',
    )
    assert not (tmp_path / 'audit' / 'digest.json').exists()


def test_a_tag_that_stands_in_two_places_is_read_in_both(tmp_path):
    """That isn't a loop, so nothing of it is left out."""
    book = Book([['Harbor', 'One', 'Two']])
    book.add('H1', run(1), span(run(0)))
    shared = book.document.K[0].K[1]
    book.add('H2', lambda b, parent, page: shared, run(2))
    assert titles(book, tmp_path) == ['One Harbor', 'Harbor Two']


def walk():
    """The functions that read a tag's text, from audit.py itself, over made-up tags."""
    with open(os.path.join(HERE, 'audit.py'), encoding='utf-8') as f:
        source = f.read()
    part = re.search(r'^def pieces\(e\):.*?(?=^_TEXT = )', source, re.S | re.M).group(0)
    space = {'mc_chars': {(1, None, n): [{'text': f'{n} '}] for n in range(100)}}
    exec(part, space)
    return space


def made(*order, kids=()):
    return {'order': list(order), 'kids': list(kids)}


def test_the_text_of_a_tag_ends_at_the_depth_limit():
    """As before the order was kept: a tag and forty levels below it are read, and no more."""
    space, loop = walk(), made((1, None, 7), None)
    loop['kids'].append(loop)
    assert space['raw_text'](loop) == '7 ' * 41 == ''.join(c['text'] for c in space['chars_of'](loop))
    deep = made((1, None, 0))
    for n in range(1, 60):
        deep = made((1, None, n), None, kids=[deep])
    assert space['raw_text'](deep).split() == [str(n) for n in range(59, 18, -1)]


def test_no_tag_is_lost_when_its_place_is_not_known():
    space = walk()
    a, b = made((1, None, 1)), made((1, None, 2))
    assert space['raw_text'](made((1, None, 0), kids=[a, b])) == '0 1 2 '
    assert space['raw_text'](made(None, (1, None, 0), None, None, kids=[a, b])) == '1 0 2 '
