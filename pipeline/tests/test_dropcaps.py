"""#227 (187c item 6, 188r C6 to C8): a paragraph's large first letter that stands in a tag of its own joins its paragraph. Made-up
pages, no book content; nothing is sent anywhere; veraPDF is off.

    python -m pytest tests/test_dropcaps.py -q
"""
import contextlib, io, json, os, runpy, sys
import pikepdf, pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import dropcaps, structrows, topics  # noqa: E402
from test_band_rules import PIPE, apply as run_apply, book  # noqa: E402
from test_band_whole_lines import report  # noqa: E402

N = pikepdf.Name
REST = 'is the story of a boat and the people in it'


def runs(letter, first, second=REST, x=96, y=515, size=36):
    """0: the large letter. 1 and 2: the paragraph beside it. 3: the paragraph below."""
    return [(0, letter, 72, 500, {'_size': size}), (1, first, x, y, None), (2, second, x, 503, None), (3, 'A second paragraph stands below the first one.', 72, 440, None)]


NEXT = [('P', 1, [0]), ('P', 1, [1, 2]), ('P', 1, [3])]


def apply(tmp_path, page, tree, monkeypatch, name='out', pages=(), src=None):
    monkeypatch.setenv('APPLY_TREE_CHECK', '1')
    log, out = run_apply(tmp_path, src or book(str(tmp_path / 'src.pdf'), [page, *pages], tree), [], monkeypatch, name)
    assert log['failed'] == [] and log['rejected'] == []
    return log, out


def tags(out):
    """[(type, its content in order)] of the tags under Document. Fails when a /P or an index entry names another tag."""
    def kids(e): k = e.get('/K'); return [] if k is None else list(k) if isinstance(k, pikepdf.Array) else [k]
    with pikepdf.open(out) as pdf:
        st = pdf.Root.StructTreeRoot; nums = {int(st.ParentTree.Nums[i]): st.ParentTree.Nums[i + 1] for i in range(0, len(st.ParentTree.Nums), 2)}
        at = {p.obj.objgen: int(p.obj.StructParents) for p in pdf.pages}
        def walk(e, parent, pg):
            assert e.P.objgen == parent.objgen; pg = e.get('/Pg', pg); got = []
            for k in kids(e):
                if isinstance(k, pikepdf.Dictionary) and '/S' in k: got.append(walk(k, e, pg)); continue
                m = k if isinstance(k, int) else int(k.MCID); page = pg if isinstance(k, int) else k.get('/Pg', pg)
                slot = int(k.Stm.StructParents) if not isinstance(k, int) and '/Stm' in k else at[page.objgen]
                assert nums[slot][m].objgen == e.objgen; got.append(int(m) if slot < 50 else f'form {int(m)}')
            return str(e.S)[1:], got
        root = kids(st)[0]
        return [walk(k, root, None) for k in kids(root)]


def moved(log): return [(x['page'], x['letter'], x['word']) for x in log['drop_caps']['moved']]
def nothing(log): return log['drop_caps'] == {'moved': [], 'left': []}


# ---------------------------------------------------------------- the letters that move
JOINED = [('P', [0, 1, 2]), ('P', [3])]


@pytest.mark.parametrize('letter, first, x, word', [
    ('T', 'his boat', 96, 'his'), ('T', 'HIS BOAT', 96, 'HIS'), ('T', 'his boat', 90, 'his'), ('A', 'nd so it went', 98, 'nd'), ('I', 'n the morning', 84, 'n'),
], ids=['small letters', 'small capitals', 'a slight overlap', 'an A that begins a longer word', 'an I'])
def test_the_letter_joins_its_paragraph(tmp_path, monkeypatch, letter, first, x, word):
    log, out = apply(tmp_path, runs(letter, first, x=x), NEXT, monkeypatch)
    assert moved(log) == [(1, letter, word)] and log['drop_caps']['left'] == [] and tags(out) == JOINED


def test_a_letter_read_earlier(tmp_path, monkeypatch):
    log, out = apply(tmp_path, runs('T', 'his boat'), [('P', 1, [0]), ('P', 1, [3]), ('P', 1, [1, 2])], monkeypatch)
    assert moved(log) == [(1, 'T', 'his')] and tags(out) == [('P', [3]), ('P', [0, 1, 2])]


def test_a_letter_under_another_group(tmp_path, monkeypatch):
    log, out = apply(tmp_path, runs('T', 'his boat'), [('Sect', 1, [('el', ('P', 1, [0])), ('el', ('P', 1, [3]))]), ('Sect', 1, [('el', ('P', 1, [1, 2]))])], monkeypatch)
    assert moved(log) == [(1, 'T', 'his')] and tags(out) == [('Sect', [('P', [3])]), ('Sect', [('P', [0, 1, 2])])]


def test_a_word_only_the_book_knows(tmp_path, monkeypatch):
    """No English word: it moves when the book uses it more than once."""
    rare = runs('T', 'uvalen boat')
    log, _ = apply(tmp_path, rare, NEXT, monkeypatch)
    assert nothing(log)
    log, _ = apply(tmp_path, rare[:3] + [(3, 'The Tuvalen road and the Tuvalen boat.', 72, 440, None)], NEXT, monkeypatch, 'again')
    assert moved(log) == [(1, 'T', 'uvalen')]


def test_a_paragraph_that_names_its_page_only_in_its_content(tmp_path, monkeypatch):
    """The letter and the paragraph stand on page 2; the paragraph's tag is on page 1's side of the tree."""
    log, out = apply(tmp_path, [(0, 'The page before holds plain text.', 72, 700, None)], [('P', 1, [0]), ('P', 2, [0]), ('P', 1, [('mcr', 2, 1), ('mcr', 2, 2)]), ('P', 2, [3])],
                     monkeypatch, pages=[runs('T', 'his boat')])
    assert moved(log) == [(2, 'T', 'his')] and tags(out) == [('P', [0]), ('P', [0, 1, 2]), ('P', [3])]


def test_running_it_again_changes_nothing(tmp_path, monkeypatch):
    _, out = apply(tmp_path, runs('T', 'his boat'), NEXT, monkeypatch)
    log, again = apply(tmp_path, None, None, monkeypatch, 'again', src=out)
    assert nothing(log) and tags(again) == tags(out) == JOINED


def test_the_page_and_its_text_stay_the_same(tmp_path, monkeypatch):
    _, out = apply(tmp_path, runs('T', 'his boat'), NEXT, monkeypatch)
    monkeypatch.setattr(sys, 'argv', ['verify.py', str(tmp_path / 'src.pdf'), str(out)])
    with contextlib.redirect_stdout(io.StringIO()): runpy.run_path(os.path.join(PIPE, 'verify.py'), run_name='__main__')
    with open(str(out) + '.verify.json', encoding='utf-8') as f: ver = json.load(f)
    assert ver['pixel_pages_differing'] == [] == ver['text_pages_changed']
    assert [ver['tree'][k] for k in ('parenttree_missing', 'parenttree_mismatched', 'content_mcids_not_in_tree')] == [0, 0, 0]


def in_a_form(tmp_path, index=True):
    """The letter is drawn in a form with an index entry of its own (51), or with none."""
    src = book(str(tmp_path / 'form.pdf'), [runs('T', 'his boat')], NEXT); out = str(tmp_path / 'form2.pdf')
    with pikepdf.open(src) as pdf:
        page = pdf.pages[0].obj; st = pdf.Root.StructTreeRoot; doc = st.K if isinstance(st.K, pikepdf.Dictionary) else st.K[0]; cap = doc.K[0]
        fm = pdf.make_stream(b'/Span <</MCID 0>> BDC BT /F1 36 Tf 72 500 Td (T) Tj ET EMC', Type=N.XObject, Subtype=N.Form, BBox=[0, 0, 612, 792], Resources=page.Resources)
        if index: fm.StructParents = 51; st.ParentTree.Nums.extend([51, pikepdf.Array([cap])])
        page.Resources = pikepdf.Dictionary(Font=page.Resources.Font, XObject=pikepdf.Dictionary(Fm0=fm))
        page.Contents = pdf.make_stream(page.Contents.read_bytes().split(b'\n', 1)[1] + b'q /Fm0 Do Q\n')
        cap.K = pikepdf.Array([pikepdf.Dictionary(Type=N.MCR, Pg=page, Stm=fm, MCID=0)]); pdf.save(out)
    return out


def test_a_letter_drawn_inside_a_form(tmp_path, monkeypatch):
    log, out = apply(tmp_path, None, None, monkeypatch, src=in_a_form(tmp_path))
    assert moved(log) == [(1, 'T', 'his')] and tags(out) == [('P', ['form 0', 1, 2]), ('P', [3])]


def test_a_form_whose_index_cannot_follow(tmp_path, monkeypatch):
    log, _ = apply(tmp_path, None, None, monkeypatch, src=in_a_form(tmp_path, index=False))
    assert moved(log) == [] and [x['page'] for x in log['drop_caps']['left']] == [1] and log['drop_caps']['left'][0]['why']


# ---------------------------------------------------------------- look-alikes: nothing moves and nothing is listed
@pytest.mark.parametrize('letter, first, second', [
    ('X', 'THE BOAT', REST), ('V', 'The boat', REST), ('C', 'An boat', REST), ('B', 'All boats', REST), ('T', 'He went', REST),
    ('H', 'A boat', REST), ('T', 'HE BOAT', 'AND THE SEA'), ('T', '2 boats', REST), ('t', 'his boat', REST), ('TH', 'is boat', REST),
], ids=['a chapter number', 'a volume number', 'a list letter', 'a capital that opens a word', 'two capitals', 'a word of one letter', 'a heading in capitals', 'a figure',
        'a small letter', 'two letters'])
def test_look_alikes(tmp_path, monkeypatch, letter, first, second):
    log, out = apply(tmp_path, runs(letter, first, second), NEXT, monkeypatch)
    assert nothing(log) and tags(out) == [('P', [0]), ('P', [1, 2]), ('P', [3])]


@pytest.mark.parametrize('change', [dict(x=130), dict(y=460), dict(size=20)], ids=['far to the right', 'below the letter', 'not large enough'])
def test_a_letter_that_does_not_stand_beside_the_text(tmp_path, monkeypatch, change):
    log, _ = apply(tmp_path, runs('T', 'his boat', **change), NEXT, monkeypatch)
    assert nothing(log)


@pytest.mark.parametrize('tree', [
    [('P', 1, [0]), ('P', 1, [1, 2]), ('P', 1, [3]), ('P', 1, [4])],
    [('H1', 1, [0]), ('P', 1, [1, 2]), ('P', 1, [3])],
    [('P', 1, [0]), ('H1', 1, [1, 2]), ('P', 1, [3])],
    [('Table', 1, [('el', ('TR', 1, [('el', ('TD', 1, [('el', ('P', 1, [0]))])), ('el', ('TD', 1, [('el', ('P', 1, [1, 2]))]))]))]), ('P', 1, [3])],
], ids=['two paragraphs beside it', 'a heading of its own', 'a heading beside it', 'in a table'])
def test_tags_that_are_no_pair(tmp_path, monkeypatch, tree):
    page = runs('T', 'his boat') + ([(4, 'he other column', 99, 510, None)] if len(tree) == 4 else [])
    log, _ = apply(tmp_path, page, tree, monkeypatch)
    assert nothing(log)


def test_two_letters_beside_one_paragraph():
    def ch(t, x, size): return {'text': t, 'x0': x, 'x1': x + 20, 'top': 100, 'size': size}
    word = [ch('h', 95, 10), ch('i', 100, 10), ch('s', 105, 10)]; text = lambda cs: ''.join(c['text'] for c in cs)  # noqa: E731
    one = ('a', 'P', [ch('T', 72, 36)]), ('b', 'P', word)
    assert dropcaps.pairs(one, 10, text, lambda w: w == 'This') == [('a', 'b', 'T', 'his')]
    assert dropcaps.pairs((*one, ('c', 'P', [ch('T', 73, 36)])), 10, text, lambda w: w == 'This') == []


# ---------------------------------------------------------------- C8: a tag with words or a language of its own keeps the letter where it is
@pytest.mark.parametrize('cap, par, why', [
    ({'ActualText': 'T'}, {}, 'a tag there has its own spoken text'), ({'Alt': 'A large T'}, {}, 'a tag there has its own spoken text'),
    ({}, {'ActualText': 'his boat'}, 'a tag there has its own spoken text'), ({}, {'E': 'his boat'}, 'a tag there has its own spoken text'),
    ({'Lang': 'en'}, {}, 'a tag there has its own language'), ({}, {'Lang': 'haw'}, 'a tag there has its own language'),
    ({'ID': 'n1'}, {}, "the letter's tag has an ID that other tags can point to"),
])
def test_it_stays_and_is_listed(tmp_path, monkeypatch, cap, par, why):
    log, out = apply(tmp_path, runs('T', 'his boat'), [('P', 1, [0], cap), ('P', 1, [1, 2], par), ('P', 1, [3])], monkeypatch)
    left = log['drop_caps']['left']
    assert moved(log) == [] and [(x['page'], x['letter'], x['word'], x['why']) for x in left] == [(1, 'T', 'his', why)]
    assert tags(out) == [('P', [0]), ('P', [1, 2]), ('P', [3])]


def test_groups_in_different_languages(tmp_path, monkeypatch):
    tree = [('Sect', 1, [('el', ('P', 1, [0]))], {'Lang': 'haw'}), ('Sect', 1, [('el', ('P', 1, [1, 2])), ('el', ('P', 1, [3]))])]
    log, _ = apply(tmp_path, runs('T', 'his boat'), tree, monkeypatch)
    assert moved(log) == [] and [x['why'] for x in log['drop_caps']['left']] == ['a tag there has its own language']


# ---------------------------------------------------------------- the report
def cap(page, **more): return {'obj': '9 0', 'page': page, 'letter': 'T', 'word': 'his', **more}
def row(drop_caps): return structrows.rows({'heads': []}, [], [], lambda p: f'PDF {p}', None, drop_caps=drop_caps)[0]


def test_one_row_names_every_page():
    got, = row({'moved': [cap(8), cap(20)], 'left': [cap(12, why='a tag there has its own language')]})
    assert got['what'] == 'Paragraphs that open with a large first letter: 3 on PDF 8, PDF 12, PDF 20' and got['pages'] == [8, 12, 20]
    assert 'so listen to these paragraphs. It was left there on PDF 12 (a tag there has its own language): join it' in got['why']
    assert topics.for_exec(got['what']) == 'Tags and Structure' and got['what'].startswith(structrows.PREFIXES)
    got, = row({'moved': [], 'left': [cap(12, why='a tag there has its own language')]})
    assert got['why'] == 'the letter stood in a tag of its own. It was left there on PDF 12 (a tag there has its own language): join it to its paragraph in the PDF'
    assert row({'moved': [], 'left': []}) == [] == row(None)


def test_the_report_lists_them(tmp_path):
    log = {'drop_caps': {'moved': [cap(1)], 'left': [cap(2, why='a tag there has its own language')]}}
    md, rec = report(tmp_path, [], log, {'structure_rules': {'heads': []}})
    assert rec['apply']['drop_caps'] == log['drop_caps'] and [d['pages'] for d in rec['apply']['deferred'] if d.get('structure_rule') == 'drop_caps'] == [[1, 2]]
    assert 'Large First Letters Joined to Their Paragraphs by Rule (1)' in md and '- PDF 1: "T" before "his"' in md
    assert '- Not changed: PDF 2 "T" before "his": a tag there has its own language' in md and 'Paragraphs that open with a large first letter: 2 on PDF 1, PDF 2' in md
