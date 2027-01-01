"""test_idle_ids_and_claims.py: #227, review 172r items 9 and 10 and assignment 253, on tiny made-up PDFs.

    python -m pytest tests/test_idle_ids_and_claims.py -q

An empty tag goes when nothing names its ID and nothing uses its index entries, and stays when anything does; a reused graphic
loses its /StructParents only when every condition is proven. veraPDF off.
"""

import json, os, subprocess, sys, zlib
import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_band_rules import apply, book  # noqa: E402
from test_band_whole_lines import report  # noqa: E402
from test_strays import Book, text_ops  # noqa: E402
from lib import tagfix  # noqa: E402

D, A, N, S = pikepdf.Dictionary, pikepdf.Array, pikepdf.Name, pikepdf.String
LIST = lambda: D(O=N.List, ContinuedFrom=S('x1'))
NAMERS = {  # each names the ID x1, or the tag, from another part of the file
    'nothing': lambda p, q, e: None,
    'headers, a list': lambda p, q, e: q.__setattr__('A', D(O=N.Table, Headers=A([S('x1')]))),
    'headers, one ID': lambda p, q, e: q.__setattr__('A', D(O=N.Table, Headers=S('x1'))),
    'one of several attributes': lambda p, q, e: q.__setattr__('A', A([D(O=N.Layout), 0, LIST()])),
    'a list continued': lambda p, q, e: q.__setattr__('A', LIST()),
    'the class map': lambda p, q, e: p.Root.StructTreeRoot.__setattr__('ClassMap', D(c=LIST())),
    'a reference': lambda p, q, e: q.__setattr__('Ref', A([e])),
    'a structure destination': lambda p, q, e: p.Root.__setattr__(
        'OpenAction', D(S=N.GoTo, D=A([p.pages[0].obj, N.Fit]), SD=A([S('x1'), N.Fit]))
    ),
    'a destination by name': lambda p, q, e: p.Root.__setattr__(
        'Dests', D(here=D(D=A([p.pages[0].obj, N.Fit]), SD=S('x1')))
    ),
    'a bookmark': lambda p, q, e: p.Root.__setattr__('Outlines', p.make_indirect(D(Dest=A([S('x1'), N.XYZ, 0, 0, 0])))),
}


def one_empty(tmp_path, monkeypatch, name=None, index=True, tag='LI', own=True):
    src = book(str(tmp_path / 'src.pdf'), [[(0, 'Some text here.', 72, 500, None)]], [('P', 1, [0])])
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        st = p.Root.StructTreeRoot
        doc = st.K[0] if isinstance(st.K, A) else st.K
        q = doc.K[0]
        e = p.make_indirect(D(Type=N.StructElem, S=N('/' + tag), P=doc, K=A([])))
        if own:
            e.ID = S('x1')
        if tag == 'LI':
            up = p.make_indirect(D(Type=N.StructElem, S=N.L, P=doc, K=A([e])))
            e.P = up
            doc.K.append(up)
        else:
            doc.K.append(e)
        if index:
            st.IDTree = D(Names=A([S('x1'), e]))
        NAMERS[name or 'nothing'](p, q, e)
        p.save(src)
    log, out = apply(tmp_path, src, [], monkeypatch)
    with pikepdf.open(out) as p:
        it = p.Root.StructTreeRoot.get('/IDTree')
        return log, None if it is None else [str(x) for x in list(it.get('/Names', []))[::2]]


@pytest.mark.parametrize('index', [False, True], ids=['no index', 'index'])
@pytest.mark.parametrize('name', list(NAMERS))
def test_an_id_keeps_an_empty_list_item_only_when_something_names_it(tmp_path, monkeypatch, name, index):
    log, left = one_empty(tmp_path, monkeypatch, name, index)
    et = log['empty_tags']
    assert not log['failed']
    if name == 'nothing':
        assert [x['type'] for x in et['removed']] == ['LI', 'L'] and not et['kept']
        assert left == ([] if index else None) and [x['id'] for x in log['index_cleanup']['idtree']] == (
            ['x1'] if index else []
        )  # its entry goes too, and is recorded
    else:
        assert not et['removed'] and len(et['kept']) == 1 and left == (['x1'] if index else None)
        if name != 'a reference':
            assert 'carries /ID "x1"' in et['kept'][0]['why'] and ('IDTree "x1"' in et['kept'][0]['why']) == index


def test_an_id_only_the_index_gives_counts_as_the_tags_own(tmp_path, monkeypatch):
    log, left = one_empty(tmp_path, monkeypatch, 'headers, one ID', own=False)
    assert log['empty_tags']['kept'][0]['why'] == ['IDTree "x1"'] and left == ['x1']
    log, left = one_empty(tmp_path, monkeypatch, own=False)
    assert not log['empty_tags']['kept'] and left == []


@pytest.mark.parametrize('tag', ['P', 'Note', 'Reference', 'Caption'])
def test_an_unused_id_keeps_no_empty_tag(tmp_path, monkeypatch, tag):
    log, left = one_empty(tmp_path, monkeypatch, tag=tag)
    et = log['empty_tags']
    assert not log['failed'] and not et['kept'] and [x['type'] for x in et['removed']] == [tag]
    assert left == [] and [x['id'] for x in log['index_cleanup']['idtree']] == ['x1'] and et['index_entries'] == []


@pytest.mark.parametrize('name', [n for n in NAMERS if n != 'nothing'])
@pytest.mark.parametrize('tag', ['P', 'Note'])
def test_an_id_that_something_names_keeps_any_empty_tag(tmp_path, monkeypatch, tag, name):
    log, left = one_empty(tmp_path, monkeypatch, name, tag=tag)
    assert not log['empty_tags']['removed'] and len(log['empty_tags']['kept']) == 1 and left == ['x1']


def reached(p):
    """The object numbers of every tag in the tree."""
    out, todo = set(), [p.Root.StructTreeRoot]
    while todo:
        k = todo.pop().get('/K')
        ks = list(k) if isinstance(k, A) else [k]
        for x in ks:
            if isinstance(x, D) and '/S' in x:
                out.add(x.objgen)
                todo.append(x)
    return out


def test_spoken_text_keeps_an_empty_tag_and_a_cells_id_its_empty_table(tmp_path, monkeypatch):
    for n, (tag, more, why) in enumerate(
        [
            ('P', {'ActualText': S('Two')}, 'carries /ActualText "Two"'),
            # a zero character that a program wrote at the end is left out of the words that people read
            ('P', {'Alt': S('Two words\x00')}, 'carries /Alt "Two words"'),
            ('Table', {}, 'TD inside it: carries /ID "x1"'),
        ]
    ):
        src = book(str(tmp_path / f'{n}.pdf'), [[(0, 'Some text here.', 72, 500, None)]], [('P', 1, [0])])
        with pikepdf.open(src, allow_overwriting_input=True) as p:
            st = p.Root.StructTreeRoot
            doc = st.K[0] if isinstance(st.K, A) else st.K
            e = p.make_indirect(D(Type=N.StructElem, S=N('/' + tag), P=doc, K=A([]), **more))
            doc.K.append(e)
            if tag == 'Table':
                tr = p.make_indirect(D(Type=N.StructElem, S=N.TR, P=e, K=A([])))
                e.K.append(tr)
                tr.K.append(p.make_indirect(D(Type=N.StructElem, S=N.TD, P=tr, K=A([]), ID=S('x1'))))
            p.save(src)
        log, _ = apply(tmp_path, src, [], monkeypatch, f'out{n}')
        assert [x['why'] for x in log['empty_tags']['kept']] == [[why]] and not log['empty_tags']['removed']


# An empty tag whose spoken text is white space only. '_' is that tag, another string a run with that text, a list a tag with its kids
SPACED = {
    'at the start of a paragraph': (['P', '_', 'one'], 0),
    'at its end': (['P', 'one', '_'], 0),
    'a space before it': (['P', 'one ', '_', 'two'], 0),
    'a space after it': (['P', 'one', '_', ' two'], 0),
    'a space in the tag before it': (['P', ['Span', 'one '], '_', 'two'], 0),
    'between two paragraphs': (['Sect', ['P', 'one'], '_', ['P', 'two']], 0),
    'in a paragraph of its own': (['Sect', ['P', 'one'], ['P', '_'], ['P', 'two']], 0),
    'between two words': (['P', 'one', '_', 'two'], 1),
    'between a word and a tag': (['P', 'one', '_', ['Span', 'two']], 1),
    'inside a tag between two words': (['P', 'one', ['Span', '_'], 'two'], 1),
    'at the end of a tag, a word after that': (['P', ['Span', 'one', '_'], 'two'], 1),
    'two in a row between two words': (['P', 'one', '_', '_', 'two'], 1),
    'an empty paragraph beside it': (['P', 'one', '_', ['P', '_'], 'two'], 1),
    'letters read from right to left': (['P', 'one ', '_', 'א'], 0),
    'the same without a space': (['P', 'א', '_', 'two'], 1),
}


@pytest.mark.parametrize('said', ['\n', ' ', '  '])
@pytest.mark.parametrize('name', list(SPACED))
def test_white_space_keeps_an_empty_tag_only_between_two_words(tmp_path, monkeypatch, name, said):
    shape, stay = SPACED[name]
    texts = []

    def build(b, x, top=False):
        if x == '_':
            e = b.el('Span', 1, [], ActualText=S(said))
        elif isinstance(x, str):
            texts.append(x)
            return len(texts) - 1
        else:
            ks = [build(b, k) for k in x[1:]]
            e = b.el(x[0], 1, ks)
            for k in ks:
                if isinstance(k, int):
                    b.index(0, k, e)
                else:
                    k.P = e
                    del b.doc.K[next(i for i, d in enumerate(b.doc.K) if d.objgen == k.objgen)]
        return e

    probe = Book([{}])
    build(probe, shape)
    words, texts = texts[:], []
    b = Book(
        [
            {
                'content': '\n'.join(
                    f'BT /F{2 if t > "֐" else 1} 11 Tf 72 {700 - 20 * i} Td /P <</MCID {i}>> BDC ({"a" if t > "֐" else t}) Tj EMC ET'
                    for i, t in enumerate(words)
                )
            }
        ]
    )
    f2 = D(b.font)
    f2.ToUnicode = b.pdf.make_stream(
        b'begincmap 1 begincodespacerange <00> <FF> endcodespacerange 1 beginbfchar <61> <05D0> endbfchar endcmap'
    )
    b.pdf.pages[0].obj.Resources.Font.F2 = b.pdf.make_indirect(f2)
    build(b, shape)
    log, out = apply(tmp_path, b.save(str(tmp_path / 'src.pdf')), [], monkeypatch)
    et = log['empty_tags']
    assert not log['failed'] and [x['why'] for x in et['kept']] == [[f'carries /ActualText "{said}"']] * stay
    with pikepdf.open(out) as p:
        assert sum(isinstance(o, D) and '/ActualText' in o and o.objgen in reached(p) for o in p.objects) == stay


def test_a_space_that_is_not_heard_keeps_no_two_words_apart(tmp_path, monkeypatch):
    """The space stands in a tag whose spoken text is empty: only the white-space tag keeps the words apart. An empty tag that says nothing at all goes."""
    for n, (said, stay) in enumerate([(' ', 1), ('', 0)]):
        b = Book(
            [
                {
                    'content': '\n'.join(
                        f'BT /F1 11 Tf 72 {700 - 20 * i} Td /P <</MCID {i}>> BDC ({t}) Tj EMC ET'
                        for i, t in enumerate(['one', ' ', 'two'])
                    )
                }
            ]
        )
        p = b.el('P', 1, [0])
        quiet, e = b.el('Span', 1, [1], ActualText=S('')), b.el('Span', 1, [], ActualText=S(said))
        for x in (quiet, e):
            x.P = p
            p.K.append(x)
            del b.doc.K[-1]
        p.K.append(2)
        for i, x in enumerate((p, quiet, p)):
            b.index(0, i, x)
        log, _ = apply(tmp_path, b.save(str(tmp_path / f'{n}.pdf')), [], monkeypatch, f'out{n}')
        assert (
            not log['failed']
            and len(log['empty_tags']['kept']) == stay
            and len(log['empty_tags']['removed']) == 1 - stay
        )


def test_only_white_space_counts_as_saying_nothing(tmp_path, monkeypatch):
    for n, more in enumerate([{'ActualText': S('.')}, {'ActualText': S(' '), 'Alt': S('x')}, {'ActualText': S('­')}]):
        b = Book([{'content': text_ops([0])}])
        b.index(0, 0, b.el('P', 1, [0]))
        b.el('P', 1, [], **more)
        log, _ = apply(tmp_path, b.save(str(tmp_path / f'{n}.pdf')), [], monkeypatch, f'out{n}')
        assert len(log['empty_tags']['kept']) == 1 and not log['empty_tags']['removed']


# The index entries of an empty tag: (what gives the key and what is drawn, the entry (key, MCID or None), what keeps the tag)
def note_on(b, **more):
    return b.pdf.make_indirect(
        D(Type=N.Annot, Subtype=N.Stamp, Rect=[0, 0, 9, 9], **more)
    )  # not a link: a link gets a tag of its own


def draws(b, ops, page=0):
    c = b.pdf.pages[page].obj
    c.Contents = b.pdf.make_stream(c.Contents.read_bytes() + b'\n' + ops)


def cut_off(b):
    raw = zlib.compress(
        b''.join(b'/P <</MCID %d>> BDC BT /F1 9 Tf 72 %d Td (w) Tj ET EMC\n' % (m, 600 - m) for m in (0, 7)) * 40
    )
    c = b.pdf.make_stream(b'')
    c.write(raw[: len(raw) // 2], filter=N.FlateDecode)
    b.pdf.pages[0].obj.Contents = c


def plain_form(b, ops):
    """A form without index entries of its own, drawn from the page."""
    f = b.pdf.make_stream(ops)
    f.Type, f.Subtype, f.BBox = N.XObject, N.Form, [0, 0, 9, 9]
    b.pdf.pages[0].obj.Resources.XObject = D(Fx=f)
    draws(b, b'/Fx Do')


def only_the_tag_has(b, o):
    """The empty tag holds the one reference to o, which is on no page. The link step takes away one to an annotation, and nothing reaches o then."""
    b.doc.K[-1].K = A([D(Type=N.OBJR, Obj=b.pdf.make_indirect(o), Pg=b.pdf.pages[0].obj)])


ENTRIES = {
    'an annotation nobody has': (lambda b: None, (50, None), None),
    'an annotation on no page that only the tag had': (
        lambda b: only_the_tag_has(b, note_on(b, StructParent=50)),
        (50, None),
        None,
    ),
    'content no page draws': (lambda b: None, (0, 7), None),
    'a key no page or form gives': (lambda b: None, (50, 7), None),
    'an annotation': (
        lambda b: b.pdf.pages[0].obj.__setattr__('Annots', A([note_on(b, StructParent=50)])),
        (50, None),
        'ParentTree key 50 (a Stamp annotation on PDF 1)',
    ),
    'an annotation on no page': (
        lambda b: b.pdf.Root.__setattr__('Kept', note_on(b, StructParent=50)),
        (50, None),
        'ParentTree key 50 (an object in the file uses this key)',
    ),
    'a picture': (
        lambda b: b.pdf.Root.__setattr__('Kept', b.pdf.make_stream(b'', StructParent=50)),
        (50, None),
        'ParentTree key 50 (an object in the file uses this key)',
    ),
    'content a page draws': (
        lambda b: draws(b, b'/P <</MCID 7>> BDC EMC'),
        (0, 7),
        'ParentTree key 0, MCID 7 on PDF 1',
    ),
    'a named property list': (
        lambda b: (
            b.pdf.pages[0].obj.Resources.__setattr__('Properties', D(MC0=D(MCID=7))),
            draws(b, b'/P /MC0 BDC EMC'),
        ),
        (0, 7),
        'ParentTree key 0, MCID 7 on PDF 1',
    ),
    'a form the page draws': (
        lambda b: plain_form(b, b'/P <</MCID 7>> BDC EMC'),
        (0, 7),
        'ParentTree key 0, MCID 7 on PDF 1',
    ),
    'the second of two pages with one key': (
        lambda b: (b.pdf.pages[1].obj.__setattr__('StructParents', 0), draws(b, b'/P <</MCID 7>> BDC EMC', 1)),
        (0, 7),
        'ParentTree key 0, MCID 7 on PDF 1',
    ),
    'a property list that is missing': (
        lambda b: draws(b, b'/P /MC9 BDC EMC'),
        (0, 7),
        'ParentTree key 0, MCID 7 on PDF 1 (what is drawn there could not be read)',
    ),
    'content that is cut off': (
        cut_off,
        (0, 7),
        'ParentTree key 0, MCID 7 on PDF 1 (what is drawn there could not be read)',
    ),
    'an annotation where a page is expected': (
        lambda b: b.pdf.Root.__setattr__('Kept', note_on(b, StructParent=50)),
        (50, 7),
        'ParentTree key 50, MCID 7 (what is drawn there could not be read)',
    ),
}


def indexed(b, path, e, *entries):
    b.save(path)
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        nums = p.Root.StructTreeRoot.ParentTree.Nums
        el = p.Root.StructTreeRoot.K[0].K[e]
        for key, m in entries:
            v = next((nums[j + 1] for j in range(0, len(nums), 2) if int(nums[j]) == key), None)
            if m is None:
                nums.extend([key, el])
                continue
            if v is None:
                v = p.make_indirect(A([]))
                nums.extend([key, v])
            while len(v) <= m:
                v.append(None)
            v[m] = el
        p.save(path)
    return path


def entry(out, key, m):
    with pikepdf.open(out) as p:
        nums = p.Root.StructTreeRoot.ParentTree.Nums
        v = next((nums[j + 1] for j in range(0, len(nums), 2) if int(nums[j]) == key), None)
        return v if m is None or v is None else v[m] if m < len(v) else None


@pytest.mark.parametrize('name', list(ENTRIES))
def test_an_index_entry_keeps_an_empty_tag_only_when_something_uses_it(tmp_path, monkeypatch, name):
    change, (key, m), why = ENTRIES[name]
    b = Book([{'content': text_ops([0])}, {'content': text_ops([0])}])
    for i in (0, 1):
        b.index(i, 0, b.el('P', i + 1, [0]))
    b.el('P', 1, [])
    change(b)
    log, out = apply(tmp_path, indexed(b, str(tmp_path / 'src.pdf'), 2, (key, m)), [], monkeypatch)
    et = log['empty_tags']
    assert not log['failed']
    if why:
        assert (
            [x['why'] for x in et['kept']] == [[why]]
            and not et['removed']
            and et['index_entries'] == []
            and entry(out, key, m) is not None
        )
    else:
        assert not et['kept'] and len(et['removed']) == 1 and entry(out, key, m) is None
        assert (
            et['index_entries'] == [{'key': key, 'mcid': m, 'page': 1, 'tag': 'P'}]
            and not log['index_cleanup']['parenttree']
        )


def test_a_tag_that_refers_to_a_drawing_is_not_an_empty_one(tmp_path, monkeypatch):
    """The link step leaves such a reference, on a page or not (test_link_holders.py), so the tag and its index entry stay as published."""
    b = Book([{'content': text_ops([0])}, {'content': text_ops([0])}])
    for i in (0, 1):
        b.index(i, 0, b.el('P', i + 1, [0]))
    b.el('P', 1, [])
    only_the_tag_has(b, b.pdf.make_stream(b'/P <</MCID 7>> BDC EMC', Subtype=N.Form, StructParents=50))
    log, out = apply(tmp_path, indexed(b, str(tmp_path / 'src.pdf'), 2, (50, 7)), [], monkeypatch)
    et = log['empty_tags']
    assert not log['failed'] and not et['kept'] and not et['removed'] and not et['index_entries']
    assert entry(out, 50, 7) is not None
    with pikepdf.open(out) as p:
        tag = [el for el in p.Root.StructTreeRoot.K[0].K if el.S == N.P][-1]
        assert tag.K[0].Type == N.OBJR and tag.K[0].Obj.StructParents == 50


def test_only_the_entry_in_use_is_named_as_the_reason(tmp_path, monkeypatch):
    b = Book([{'content': text_ops([0]) + '\n/P <</MCID 7>> BDC EMC'}])
    b.index(0, 0, b.el('P', 1, [0]))
    b.el('P', 1, [])
    log, _ = apply(tmp_path, indexed(b, str(tmp_path / 'src.pdf'), 1, (50, None), (0, 7), (60, 3)), [], monkeypatch)
    assert (
        [x['why'] for x in log['empty_tags']['kept']] == [['ParentTree key 0, MCID 7 on PDF 1']]
        and not log['empty_tags']['removed']
        and not log['failed']
    )


def test_both_entries_of_a_shared_list_are_counted(tmp_path, monkeypatch):
    """Two index keys that give one and the same list: each names the removed tag, so each is cleared and counted."""
    b = Book([{'content': text_ops([0])}])
    b.index(0, 0, b.el('P', 1, [0]))
    b.el('P', 1, [])
    src = indexed(b, str(tmp_path / 'src.pdf'), 1, (60, 3))
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        nums = p.Root.StructTreeRoot.ParentTree.Nums
        nums.extend([70, nums[-1]])
        p.save(src)
    log, out = apply(tmp_path, src, [], monkeypatch)
    assert not log['failed'] and [(x['key'], x['mcid']) for x in log['empty_tags']['index_entries']] == [
        (60, 3),
        (70, 3),
    ]
    assert entry(out, 60, 3) is None and entry(out, 70, 3) is None


def test_review_md_says_what_keeps_an_empty_tag_and_counts_the_entries(tmp_path):
    et = {
        'removed': [{'tag': 'P', 'type': 'P', 'page': 1, 'from_flatten': False}],
        'tables_removed': [],
        'kept': [],
        'headings': [],
        'notable': [],
        'index_entries': [
            {'key': 50, 'mcid': None, 'page': 1, 'tag': 'P'},
            {'key': 1, 'mcid': 7, 'page': 1, 'tag': 'P'},
        ],
    }
    md, _ = report(tmp_path, [], {'empty_tags': et})
    assert (
        'An ID keeps it only when something names that ID' in md
        and '- 2 unused index entries that named removed tags were cleared (PDF 1)' in md
    )


MOTIF = '/Artifact BMC 0.9 g 0 0 100 100 re f EMC'


def reused(form=MOTIF, times=2):
    """Pages with one tagged word each; the first form is drawn on `times` of them."""
    b = Book([{'content': text_ops([0]), 'form': form}] + [{'content': text_ops([0])} for _ in range(2)])
    for i in range(3):
        b.index(i, 0, b.el('P', i + 1, [0]))
    for i in range(1, times):
        pg = b.pdf.pages[i].obj
        pg.Resources.XObject = D(Fm0=b.forms[0])
        pg.Contents = b.pdf.make_stream(pg.Contents.read_bytes() + b'\nq /Fm0 Do Q')
    return b, b.forms[0]


def inner(b, f, content, **res):
    """A form that only the form f draws."""
    x = b.pdf.make_stream(content.encode())
    x.Type, x.Subtype, x.BBox = N.XObject, N.Form, [0, 0, 9, 9]
    if res:
        x.Resources = D(**res)
    f.Resources.XObject = D(In0=x)
    f.write(f.read_bytes() + b' /In0 Do')
    return x


def found(b, tmp_path):
    with pikepdf.open(b.save(str(tmp_path / 'src.pdf'))) as p:
        return [w for _, w in tagfix.idle_form_keys(p, list(p.pages))]


def test_a_reused_graphic_is_found_by_every_way_it_is_drawn(tmp_path):
    b, f = reused()
    assert found(b, tmp_path) == [[1, 2]]
    b, f = reused()
    b.arrays[100] = [None, None]
    assert found(b, tmp_path) == [[1, 2]]  # an index entry with nothing in it
    b, f = reused(times=1)
    b.pdf.pages[0].obj.Contents = b.pdf.make_stream(b'/Fm0 Do /Fm0 Do')
    assert found(b, tmp_path) == [[1, 1]]
    b, f = reused(times=3)  # resources the pages inherit
    b.pdf.Root.Pages.Resources = b.pdf.pages[0].obj.Resources
    for pg in b.pdf.pages:
        del pg.obj.Resources
    assert found(b, tmp_path) == [[1, 2, 3]]
    b, f = reused()
    x = inner(b, f, MOTIF, Font=D())
    x.StructParents = 101  # a form inside the reused one
    assert found(b, tmp_path) == [[1, 2], [1, 2]]


def named_run(b, f):
    f.Resources.Properties = D(MC0=D(MCID=0))
    f.write(b'/P /MC0 BDC EMC')


def shares(b, f):
    b.pdf.pages[2].obj.StructParents = 100


def note_shares(b, f):
    b.pdf.pages[2].obj.Annots = A([D(Type=N.Annot, Subtype=N.Link, Rect=[0, 0, 9, 9], StructParent=100)])


def whole_form(b, f):
    b.el('Figure', 1, [D(Type=N.OBJR, Obj=f, Pg=b.pdf.pages[0].obj)])


LIMITS = {
    'drawn once': (lambda b, f: b.pdf.pages[1].obj.__setattr__('Contents', b.pdf.make_stream(b'')), MOTIF),
    'only its name stands in a text string': (
        lambda b, f: b.pdf.pages[1].obj.__setattr__('Contents', b.pdf.make_stream(b'BT (a /Fm0 Do ) Tj ET')),
        MOTIF,
    ),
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
    b, f = reused(form)
    change(b, f)
    assert found(b, tmp_path) == []


def test_review_md_lists_each_graphic_with_its_pages(tmp_path):
    md, _ = report(tmp_path, [], {'form_keys_removed': [{'pages': [1, 2], 'draws': 3}]})
    assert (
        'Reused Graphics That Claimed a Place in the Tag Tree (1)' in md
        and '- PDF 1, PDF 2: one graphic, drawn 3 times' in md
    )
    assert 'holds nothing tagged' in md and 'StructParents' not in md


def test_the_executor_removes_the_claim_records_it_and_verify_agrees(tmp_path, monkeypatch):
    b, f = reused()
    src = b.save(str(tmp_path / 'src.pdf'))
    log, out = apply(tmp_path, src, [], monkeypatch)
    assert (
        log['form_keys_removed'] == [{'pages': [1, 2], 'draws': 2}]
        and log['rule_fixes']['7.20-2']['changed'] == 1
        and not log['failed']
    )
    assert log['applied']['tag tree index: unused claims of reused graphics removed'] == 1
    with pikepdf.open(src) as a, pikepdf.open(out) as c:
        x, y = (p.pages[0].obj.Resources.XObject.Fm0 for p in (a, c))
        assert '/StructParents' in x and '/StructParents' not in y and x.read_bytes() == y.read_bytes()
    p = subprocess.run(
        [sys.executable, 'verify.py', src, str(out)],
        capture_output=True,
        text=True,
        env=dict(os.environ, VERAPDF='off'),
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    assert p.returncode == 0, p.stderr[-2000:]
    v = json.load(open(str(out) + '.verify.json'))
    t = v['tree']
    assert (
        v['text_pages_changed'] == []
        and v['index']['dangling'] == 0
        and not (t['parenttree_missing'] or t['parenttree_mismatched'] or t['runs_named_twice'])
    )
    b, f = reused(text_ops([0]))
    log, _ = apply(tmp_path, b.save(str(tmp_path / 'kept.pdf')), [], monkeypatch, 'kept_out')
    assert log['form_keys_removed'] == [] and '7.20-2' not in log['rule_fixes']
