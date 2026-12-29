"""#227: lib/formcopies.py on made-up PDFs (no book content): a drawing kept once and tagged on several pages gives each page its
own copy, so its text has one tag; and the shapes that stay as they are."""

import os, sys
import pikepdf, pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [PIPE, os.path.join(PIPE, 'tests')]
import intake  # noqa: E402
from lib import formcopies, strays  # noqa: E402
from test_strays import HELV, text_ops  # noqa: E402

N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array


def book(tmp_path, content, tags, nested=False, inherit=False, pages=4):
    """`pages` pages that all draw one form with this content (inside a second form when nested); tags: {page: [MCIDs tagged there]}."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(D(**HELV))

    def form(data, **res):
        f = pdf.make_stream(data.encode())
        f.Type, f.Subtype, f.BBox = N.XObject, N.Form, [0, 0, 612, 792]
        f.Resources = D(Font=D(F1=font), **res)
        return f

    f = top = form(content)
    f.StructParents = 50
    if nested:
        top = form('q /In Do Q', XObject=D(In=f))
    res = pdf.make_indirect(D(Font=D(F1=font), XObject=D(Fm0=top)))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, K=A()))
    st = pdf.make_indirect(D(Type=N.StructTreeRoot, K=A([doc])))
    doc.P = st
    arrays = {50: [None] * 3}
    for n in range(1, pages + 1):
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg.obj.StructParents = n
        if inherit:
            if '/Resources' in pg.obj:
                del pg.obj['/Resources']
        else:
            pg.obj.Resources = res
        pg.obj.Contents = pdf.make_stream((text_ops([0], y=300, word=f'Page{n}n') + '\nq /Fm0 Do Q').encode())
        for m, stm in [(0, None)] + [(m, f) for m in tags.get(n, ())]:
            e = pdf.make_indirect(D(Type=N.StructElem, S=N.P, P=doc, Pg=pg.obj))
            e.K = A([D(Type=N.MCR, Stm=stm, MCID=m)]) if stm is not None else A([0])
            doc.K.append(e)
            if stm is None:
                arrays[n] = [e]
            else:
                arrays[50][m] = e  # as the tagger leaves it: the last page's tags
    if inherit:
        pdf.Root.Pages.Resources = res
    st.ParentTree = pdf.make_indirect(D(Nums=A([x for k in sorted(arrays) for x in (k, A(arrays[k]))])))
    st.ParentTreeNextKey = 51
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = D(Marked=True)
    src = str(tmp_path / 'in.pdf')
    pdf.save(src)
    return src


def run(src, tmp_path):
    out = str(tmp_path / 'out.pdf')
    with pikepdf.open(src) as p:
        r = formcopies.split(p)
        p.save(out)
    return r, out


def index_agrees(path):
    """Every reference into a form is in that form's own entry of the index, at its number."""
    with pikepdf.open(path) as p:
        tree = pikepdf.NumberTree(p.Root.StructTreeRoot.ParentTree)
        n = 0
        assert int(p.Root.StructTreeRoot.ParentTreeNextKey) > max(int(k) for k in tree)
        for e in p.Root.StructTreeRoot.K[0].K:
            k = e.K[0]
            if not isinstance(k, D):
                continue
            assert tree[int(k.Stm.StructParents)][int(k.MCID)].objgen == e.objgen
            n += 1
        return n


@pytest.mark.parametrize('nested, inherit', [(False, False), (True, False), (False, True)])
def test_each_tagged_page_gets_its_own_copy(tmp_path, nested, inherit):
    src = book(tmp_path, text_ops([0, 1, 2]), {1: [0, 1, 2], 2: [0, 1, 2], 4: [1]}, nested, inherit)
    with pikepdf.open(src) as p:
        assert strays.counts(p)['runs_named_twice'] == 3
    r, out = run(src, tmp_path)
    assert (
        r['pages'] == [2, 4]
        and r['forms'] == 1
        and r['copies'] == (4 if nested else 2)
        and r['bytes'] > 0
        and r['left'] == []
    )
    assert index_agrees(out) == 7
    with pikepdf.open(out) as p:
        c = strays.counts(p)
        assert c['runs_named_twice'] == 0 and c['kids_not_drawn'] == 0
        f = [(lambda x: x.Resources.XObject.In if nested else x)(strays._res(pg).XObject.Fm0).objgen for pg in p.pages]
        assert f[0] == f[2] and len(set(f)) == 3  # page 3 draws it untagged: it keeps the shared one
    same = intake.compare(src, out)
    assert same['pixels'] == [] and same['text'] == []


@pytest.mark.parametrize(
    'content, tags',
    [
        (text_ops([0, 1]), {2: [0, 1]}),  # tagged on one page only
        ('/Figure <</MCID 0>> BDC 0 0 99 99 re f EMC', {1: [0], 2: [0]}),  # a picture without text
        (text_ops([0, 1]), {}),
    ],
)
def test_any_other_drawing_stays_shared(tmp_path, content, tags):
    r, out = run(book(tmp_path, content, tags), tmp_path)
    assert r == {'pages': [], 'forms': 0, 'copies': 0, 'bytes': 0, 'left': []}


def test_a_drawing_not_found_on_its_page_is_listed_and_keeps_its_references(tmp_path):
    src = book(tmp_path, text_ops([0]), {1: [0], 2: [0]})
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        p.pages[1].obj.Resources = D(Font=p.pages[0].obj.Resources.Font)
        p.save(src)
    r, out = run(src, tmp_path)
    assert r['pages'] == [] and [n for n, _ in r['left']] == [2] and r['copies'] == 0


def test_intake_uses_the_copies_only_when_every_page_stays_the_same(tmp_path, monkeypatch):
    src = book(tmp_path, text_ops([0, 1]), {1: [0, 1], 3: [0, 1]})
    before = open(src, 'rb').read()
    said = []
    flag = lambda what, why, pages=None, check=True: said.append((what, pages, check))
    monkeypatch.setattr(intake, 'compare', lambda *a, **k: {'pixels': [3], 'text': [], 'page_count': []})
    r = intake.form_copies(src, str(tmp_path), flag)
    assert r['used'] is False and open(src, 'rb').read() == before and said == []
    monkeypatch.undo()
    r = intake.form_copies(src, str(tmp_path), flag)
    assert r['used'] and r['pages'] == [3] and said == [('Shared drawing copied', [3], False)]
    with pikepdf.open(src) as p:
        assert strays.counts(p)['runs_named_twice'] == 0
    assert intake.form_copies(src, str(tmp_path), flag)['pages'] == [] and len(said) == 1  # nothing left to copy
