"""test_idle_ids_and_claims.py: #227, review 172r items 9 and 10, on tiny made-up PDFs.

    python -m pytest tests/test_idle_ids_and_claims.py -q

An empty list part goes when nothing names its ID, and stays when anything does; a reused graphic loses its /StructParents
only when every condition is proven. veraPDF off.
"""
import json, os, subprocess, sys
import pikepdf
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_band_rules import apply, book  # noqa: E402
from test_band_whole_lines import report  # noqa: E402
from test_strays import Book, text_ops  # noqa: E402
from lib import tagfix  # noqa: E402

D, A, N, S = pikepdf.Dictionary, pikepdf.Array, pikepdf.Name, pikepdf.String
LIST = lambda: D(O=N.List, ContinuedFrom=S('x1'))
NAMERS = {   # each names the ID x1, or the tag, from another part of the file
    'nothing': lambda p, q, e: None,
    'headers, a list': lambda p, q, e: q.__setattr__('A', D(O=N.Table, Headers=A([S('x1')]))),
    'headers, one ID': lambda p, q, e: q.__setattr__('A', D(O=N.Table, Headers=S('x1'))),
    'one of several attributes': lambda p, q, e: q.__setattr__('A', A([D(O=N.Layout), 0, LIST()])),
    'a list continued': lambda p, q, e: q.__setattr__('A', LIST()),
    'the class map': lambda p, q, e: p.Root.StructTreeRoot.__setattr__('ClassMap', D(c=LIST())),
    'a reference': lambda p, q, e: q.__setattr__('Ref', A([e])),
    'a structure destination': lambda p, q, e: p.Root.__setattr__('OpenAction', D(S=N.GoTo, D=A([p.pages[0].obj, N.Fit]), SD=A([S('x1'), N.Fit]))),
    'a destination by name': lambda p, q, e: p.Root.__setattr__('Dests', D(here=D(D=A([p.pages[0].obj, N.Fit]), SD=S('x1')))),
    'a bookmark': lambda p, q, e: p.Root.__setattr__('Outlines', p.make_indirect(D(Dest=A([S('x1'), N.XYZ, 0, 0, 0])))),
}


def one_empty(tmp_path, monkeypatch, name=None, index=True, tag='LI', own=True):
    src = book(str(tmp_path / 'src.pdf'), [[(0, 'Some text here.', 72, 500, None)]], [('P', 1, [0])])
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        st = p.Root.StructTreeRoot; doc = st.K[0] if isinstance(st.K, A) else st.K; q = doc.K[0]
        e = p.make_indirect(D(Type=N.StructElem, S=N('/' + tag), P=doc, K=A([])))
        if own: e.ID = S('x1')
        if tag == 'LI': up = p.make_indirect(D(Type=N.StructElem, S=N.L, P=doc, K=A([e]))); e.P = up; doc.K.append(up)
        else: doc.K.append(e)
        if index: st.IDTree = D(Names=A([S('x1'), e]))
        NAMERS[name or 'nothing'](p, q, e); p.save(src)
    log, out = apply(tmp_path, src, [], monkeypatch)
    with pikepdf.open(out) as p:
        it = p.Root.StructTreeRoot.get('/IDTree')
        return log, None if it is None else [str(x) for x in list(it.get('/Names', []))[::2]]


@pytest.mark.parametrize('index', [False, True], ids=['no index', 'index'])
@pytest.mark.parametrize('name', list(NAMERS))
def test_an_id_keeps_an_empty_list_item_only_when_something_names_it(tmp_path, monkeypatch, name, index):
    log, left = one_empty(tmp_path, monkeypatch, name, index)
    et = log['empty_tags']; assert not log['failed']
    if name == 'nothing':
        assert [x['type'] for x in et['removed']] == ['LI', 'L'] and not et['kept']
        assert left == ([] if index else None) and [x['id'] for x in log['index_cleanup']['idtree']] == (['x1'] if index else [])   # its entry goes too, and is recorded
    else:
        assert not et['removed'] and len(et['kept']) == 1 and left == (['x1'] if index else None)
        if name != 'a reference': assert 'carries /ID "x1"' in et['kept'][0]['why'] and ('IDTree "x1"' in et['kept'][0]['why']) == index


def test_an_id_only_the_index_gives_counts_as_the_tags_own(tmp_path, monkeypatch):
    log, left = one_empty(tmp_path, monkeypatch, 'headers, one ID', own=False)
    assert log['empty_tags']['kept'][0]['why'] == ['IDTree "x1"'] and left == ['x1']
    log, left = one_empty(tmp_path, monkeypatch, own=False)
    assert not log['empty_tags']['kept'] and left == []


def test_any_other_tag_with_an_id_is_kept_as_before(tmp_path, monkeypatch):
    log, left = one_empty(tmp_path, monkeypatch, tag='Reference')
    assert log['empty_tags']['kept'][0]['why'] == ['carries /ID "x1"', 'IDTree "x1"'] and left == ['x1'] and not log['empty_tags']['removed']


MOTIF = '/Artifact BMC 0.9 g 0 0 100 100 re f EMC'
def reused(form=MOTIF, times=2):
    """Pages with one tagged word each; the first form is drawn on `times` of them."""
    b = Book([{'content': text_ops([0]), 'form': form}] + [{'content': text_ops([0])} for _ in range(2)])
    for i in range(3): b.index(i, 0, b.el('P', i + 1, [0]))
    for i in range(1, times):
        pg = b.pdf.pages[i].obj; pg.Resources.XObject = D(Fm0=b.forms[0]); pg.Contents = b.pdf.make_stream(pg.Contents.read_bytes() + b'\nq /Fm0 Do Q')
    return b, b.forms[0]


def inner(b, f, content, **res):
    """A form that only the form f draws."""
    x = b.pdf.make_stream(content.encode()); x.Type, x.Subtype, x.BBox = N.XObject, N.Form, [0, 0, 9, 9]
    if res: x.Resources = D(**res)
    f.Resources.XObject = D(In0=x); f.write(f.read_bytes() + b' /In0 Do')
    return x


def found(b, tmp_path):
    with pikepdf.open(b.save(str(tmp_path / 'src.pdf'))) as p: return [w for _, w in tagfix.idle_form_keys(p, list(p.pages))]


def test_a_reused_graphic_is_found_by_every_way_it_is_drawn(tmp_path):
    b, f = reused(); assert found(b, tmp_path) == [[1, 2]]
    b, f = reused(); b.arrays[100] = [None, None]; assert found(b, tmp_path) == [[1, 2]]                  # an index entry with nothing in it
    b, f = reused(times=1); b.pdf.pages[0].obj.Contents = b.pdf.make_stream(b'/Fm0 Do /Fm0 Do'); assert found(b, tmp_path) == [[1, 1]]
    b, f = reused(times=3)                                                                                  # resources the pages inherit
    b.pdf.Root.Pages.Resources = b.pdf.pages[0].obj.Resources
    for pg in b.pdf.pages: del pg.obj.Resources
    assert found(b, tmp_path) == [[1, 2, 3]]
    b, f = reused(); x = inner(b, f, MOTIF, Font=D()); x.StructParents = 101                                 # a form inside the reused one
    assert found(b, tmp_path) == [[1, 2], [1, 2]]


def named_run(b, f): f.Resources.Properties = D(MC0=D(MCID=0)); f.write(b'/P /MC0 BDC EMC')
def shares(b, f): b.pdf.pages[2].obj.StructParents = 100
def note_shares(b, f): b.pdf.pages[2].obj.Annots = A([D(Type=N.Annot, Subtype=N.Link, Rect=[0, 0, 9, 9], StructParent=100)])
def whole_form(b, f): b.el('Figure', 1, [D(Type=N.OBJR, Obj=f, Pg=b.pdf.pages[0].obj)])
LIMITS = {
    'drawn once': (lambda b, f: b.pdf.pages[1].obj.__setattr__('Contents', b.pdf.make_stream(b'')), MOTIF),
    'only its name stands in a text string': (lambda b, f: b.pdf.pages[1].obj.__setattr__('Contents', b.pdf.make_stream(b'BT (a /Fm0 Do ) Tj ET')), MOTIF),
    'tagged text': (lambda b, f: None, text_ops([0])),
    'tagged through a named property list': (named_run, MOTIF),
    'a property list that is missing': (lambda b, f: f.write(b'/P /MC9 BDC EMC'), MOTIF),
    'tagged text in a form inside it': (lambda b, f: inner(b, f, text_ops([0]), Font=D()), MOTIF),
    'a form inside it with no resources of its own': (lambda b, f: inner(b, f, '/X Do'), MOTIF),
    'an index entry that names a tag': (lambda b, f: b.index(100, 0, b.doc), MOTIF),
    'a page shares its key': (shares, MOTIF),
    'an annotation shares its key': (note_shares, MOTIF),
    'a tag points into it': (lambda b, f: b.el('P', 1, [b.stm(1, 7)]), MOTIF),
    'a tag points at it': (whole_form, MOTIF),
}
@pytest.mark.parametrize('name', list(LIMITS))
def test_whatever_is_not_proven_keeps_the_claim(tmp_path, name):
    change, form = LIMITS[name]
    b, f = reused(form); change(b, f); assert found(b, tmp_path) == []


def test_review_md_lists_each_graphic_with_its_pages(tmp_path):
    md, _ = report(tmp_path, [], {'form_keys_removed': [{'pages': [1, 2], 'draws': 3}]})
    assert 'Reused Graphics That Claimed a Place in the Tag Tree (1)' in md and '- PDF 1, PDF 2: one graphic, drawn 3 times' in md
    assert 'holds nothing tagged' in md and 'StructParents' not in md


def test_the_executor_removes_the_claim_records_it_and_verify_agrees(tmp_path, monkeypatch):
    b, f = reused(); src = b.save(str(tmp_path / 'src.pdf'))
    log, out = apply(tmp_path, src, [], monkeypatch)
    assert log['form_keys_removed'] == [{'pages': [1, 2], 'draws': 2}] and log['rule_fixes']['7.20-2']['changed'] == 1 and not log['failed']
    assert log['applied']['tag tree index: unused claims of reused graphics removed'] == 1
    with pikepdf.open(src) as a, pikepdf.open(out) as c:
        x, y = (p.pages[0].obj.Resources.XObject.Fm0 for p in (a, c))
        assert '/StructParents' in x and '/StructParents' not in y and x.read_bytes() == y.read_bytes()
    p = subprocess.run([sys.executable, 'verify.py', src, str(out)], capture_output=True, text=True, env=dict(os.environ, VERAPDF='off'), cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert p.returncode == 0, p.stderr[-2000:]
    v = json.load(open(str(out) + '.verify.json')); t = v['tree']
    assert v['text_pages_changed'] == [] and v['index']['dangling'] == 0 and not (t['parenttree_missing'] or t['parenttree_mismatched'] or t['runs_named_twice'])
    b, f = reused(text_ops([0])); log, _ = apply(tmp_path, b.save(str(tmp_path / 'kept.pdf')), [], monkeypatch, 'kept_out')
    assert log['form_keys_removed'] == [] and '7.20-2' not in log['rule_fixes']
