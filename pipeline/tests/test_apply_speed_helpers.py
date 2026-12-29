"""test_apply_speed_helpers.py: #220's faster tag-tree reads in apply.py give the same answers as the reads they replace.

    python -m pytest tests/test_apply_speed_helpers.py -q

_kids() indexes a /K array instead of iterating it; _type() reads /Type with an `in` test first on a book whose elements
have none (ELEMS_UNTYPED); without() drops one element from a list of kids by its object number. Each is compared here
with the old expression on a small synthetic tag tree (no book content), on both kinds of book: elements with /Type and
elements without it. The back-matter rebuild's placement scan, now with the object number tested first, is compared
the same way; test_backmatter.py's test_misaligned_paragraphs_get_no_bibentry_in_the_pdf runs a real rebuild through it.
"""

import os, sys, json, runpy, contextlib, io
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import apply_tree  # noqa: E402


def tree_pdf(path, typed):
    """One page; a Document holding two paragraphs (MCID 0 through an MCR, MCID 1 as a number), a Link with an OBJR, and a
    Span. typed: every element carries /Type /StructElem; otherwise none does (a publisher's tree)."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    c = b'/P <</MCID 0>> BDC BT /F1 12 Tf 72 700 Td (First paragraph.) Tj ET EMC\n/P <</MCID 1>> BDC BT /F1 12 Tf 72 680 Td (Second one.) Tj ET EMC\n'
    annot = pikepdf.Dictionary(
        Type=pikepdf.Name.Annot,
        Subtype=pikepdf.Name.Link,
        Rect=[72, 600, 200, 620],
        StructParent=1,
        A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String('https://example.org/')),
    )
    pdf.pages.append(
        pikepdf.Page(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=[0, 0, 612, 792],
                StructParents=0,
                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                Contents=pdf.make_stream(c),
            )
        )
    )
    pg = pdf.pages[0].obj
    annot = pdf.make_indirect(annot)
    pg.Annots = pikepdf.Array([annot])
    T = {'Type': pikepdf.Name.StructElem} if typed else {}
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.Document, P=root, **T))
    p1 = pdf.make_indirect(
        pikepdf.Dictionary(
            S=pikepdf.Name.P,
            P=doc,
            Pg=pg,
            K=pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=pg, MCID=0)]),
            **T,
        )
    )
    p2 = pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.P, P=doc, Pg=pg, K=1, **T))
    link = pdf.make_indirect(
        pikepdf.Dictionary(
            S=pikepdf.Name.Link,
            P=doc,
            Pg=pg,
            K=pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=annot, Pg=pg)]),
            **T,
        )
    )
    span = pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.Span, P=doc, **T))
    doc.K = pikepdf.Array([p1, p2, link, span])
    root.K = doc
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=[0, pikepdf.Array([p1, p2]), 1, link]))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path, deterministic_id=True)
    return path


@pytest.fixture(params=[True, False], ids=['typed', 'untyped'])
def applied(request, tmp_path, monkeypatch):
    """apply.py run in this process on tree_pdf with an empty work order; its globals afterwards. What the run keeps is on
    g['run'], and the functions are bound to it."""
    src = tree_pdf(str(tmp_path / 'b.pdf'), request.param)
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'schema': 'workorder/0.2'}))
    monkeypatch.setenv('APPLY_TREE_CHECK', '1')
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setenv('APPLY_TREE_STALE_LOG', str(tmp_path / 'own-stale.log'))
    monkeypatch.setattr(sys, 'argv', ['apply.py', src, str(wo), str(tmp_path / 'out.pdf')])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        g = runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    g['_kids'], g['_kog'] = apply_tree._kids, apply_tree._kog  # apply.py itself has no use for these two
    return g, request.param


def everything(g):
    """Every object the helpers can meet in the tree: the root, its elements, and every kid of each (MCRs, OBJRs, numbers)."""
    out, stack, seen = [], [g['st']], set()
    while stack:
        n = stack.pop()
        out.append(n)
        k = n.get('/K')
        for x in list(k) if isinstance(k, pikepdf.Array) else [] if k is None else [k]:
            out.append(x)
            if isinstance(x, pikepdf.Dictionary) and x.is_indirect and x.objgen not in seen:
                seen.add(x.objgen)
                stack.append(x)
    return out


def test_the_book_kind_is_read_from_its_first_elements(applied):
    g, typed = applied
    assert g['run'].ELEMS_UNTYPED is (not typed)


def test_kids_by_index_equal_kids_by_iteration(applied):
    g, _ = applied
    for n in everything(g):
        if not isinstance(n, pikepdf.Dictionary):
            continue
        k = n.get('/K')
        old = [] if k is None else (list(k) if isinstance(k, pikepdf.Array) else [k])
        new = g['_kids'](n)
        assert [g['_kog'](x) for x in new] == [g['_kog'](x) for x in old] and [type(x) for x in new] == [
            type(x) for x in old
        ]


@pytest.mark.parametrize('untyped', [True, False])
def test_type_and_the_tests_built_on_it_match_a_plain_get(applied, monkeypatch, untyped):
    """Both settings of ELEMS_UNTYPED on both kinds of book, so a wrong guess of the kind costs time, never an answer."""
    g, _ = applied
    monkeypatch.setattr(g['run'], 'ELEMS_UNTYPED', untyped)
    seen = 0
    odd = [
        g['pdf'].make_indirect(pikepdf.Object.parse(b))
        for b in (b'<< /S /Span /Type null >>', b'<< /S /Span /Type /MCR >>', b'<< /S /Span /Type 3 >>')
    ] + [pikepdf.Object.parse(b'<< /MCID 2 >>')]
    for x in everything(g) + odd:  # odd: a null /Type (read as missing), an element typed /MCR, a number, no /Type
        if not isinstance(x, pikepdf.Dictionary):
            continue
        seen += 1
        assert str(g['_type'](x)) == str(x.get('/Type'))
        t = str(x.get('/Type'))
        assert g['is_elem'](x) == (t not in ('/MCR', '/OBJR'))
        assert g['is_mcr'](x) == (t == '/MCR') and g['is_objr'](x) == (t == '/OBJR')
    assert seen >= 11  # root, Document, P, P, Link, Span, an MCR, an OBJR and the odd four


def test_without_equals_the_same_filter(applied):
    g, _ = applied
    pool = everything(g)
    ks = pool + [0, 5, pikepdf.Name('/X')]
    for el in pool:
        if not isinstance(el, pikepdf.Dictionary):
            continue  # an MCR or OBJR is a direct dictionary: the full same() test
        old = [k for k in ks if not g['same'](k, el)]
        assert [g['_kog'](x) for x in g['without'](ks, el)] == [g['_kog'](x) for x in old]


def test_the_rebuild_placement_scan_finds_the_same_first_kid(applied):
    """_bm_rebuild's `next(i for i, k in enumerate(lk) if …)`: object number first, is_elem second, against the old order, for
    every element as the one sought, in a list of numbers, names, direct MCRs and OBJRs and elements, each element twice."""
    g, _ = applied
    pool = everything(g)
    elems = [x for x in pool if isinstance(x, pikepdf.Dictionary) and x.is_indirect]
    lk = [0, pikepdf.Name('/X')] + pool + [7] + pool
    for e in elems:
        old = next((i for i, k in enumerate(lk) if g['is_elem'](k) and k.objgen == e.objgen), None)
        eg = e.objgen
        new = next((i for i, k in enumerate(lk) if getattr(k, 'objgen', None) == eg and g['is_elem'](k)), None)
        assert old == new
    assert any(g['is_elem'](e) for e in elems)


def test_kept_instructions_are_read_again_once_the_page_changes(applied, monkeypatch):
    """#227: _parsed() gives a page's instructions again without parsing, and never after its content was written."""
    g, _ = applied
    page = g['pages'][0]
    plain = lambda: pikepdf.unparse_content_stream(pikepdf.parse_content_stream(page))
    was = g['_parsed'](page)
    assert pikepdf.unparse_content_stream(was) == plain()
    was.clear()  # the list is the caller's own
    assert pikepdf.unparse_content_stream(g['_parsed'](page)) == plain()
    monkeypatch.setattr(g['run'], 'TREE_CHECK', False)
    calls = []
    parse = pikepdf.parse_content_stream
    monkeypatch.setattr(pikepdf, 'parse_content_stream', lambda *a: calls.append(1) or parse(*a))
    g['_parsed'](page)
    assert not calls
    page.obj.Contents = g['pdf'].make_stream(b'BT /F1 9 Tf 72 500 Td (Another line) Tj ET')
    assert [str(i.operator) for i in g['_parsed'](page)] == ['BT', 'Tf', 'Td', 'Tj', 'ET'] and len(calls) == 1
    page.obj.Contents.write(b'BT ET')  # the same stream, written over
    assert [str(i.operator) for i in g['_parsed'](page)] == ['BT', 'ET'] and len(calls) == 2


def test_the_index_without_the_removed_tags_equals_a_new_walk(applied):
    """#227: fix_empty_tags takes the removed tags out of the kept index and list; the check mode compares both with a new walk."""
    g, _ = applied
    was = g['all_elems']()
    g['reindex']()
    out = [e for e, _ in was if g['S'](e) == 'P'][-1:]
    par = g['parent_of'][out[0].objgen]
    g['set_kids'](par, g['without'](g['kids'](par), out[0]))
    g['_index_without'](was, out)
    assert g['run']._kept == {'index': g['run'].TREE_V, 'elems': g['run'].TREE_V}
    left = [e.objgen for e, _ in g['all_elems']()]
    g['reindex']()  # both raise when they differ from a new walk
    assert left == [e.objgen for e, _ in was if e.objgen != out[0].objgen] and out[0].objgen not in g['parent_of']
