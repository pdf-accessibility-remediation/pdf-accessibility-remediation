"""A damaged PDF whose tags, or an index of them, lead back to themselves stops audit.py, apply.py and verify.py, each by itself. They ran without end.
Made-up PDFs only, no veraPDF.

    python -m pytest tests/test_cyclic_tags.py -q
"""

import json
import os
import shutil
import subprocess
import sys

import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import apply_tree  # noqa: E402
from test_audit_heading_order import Book, D, N, reference, run, span  # noqa: E402
from test_no_text_pages import FULL, TITLE, Scans, core, sha  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOOP = 'the tags lead back to a tag that they stand in, so they have no end; a person must repair the tag tree'
SECONDS = 60  # each of these calls takes a few


def finished(book, path):
    """Saved with the index from the page's text to its tags, as a real tagged PDF has it."""
    index = [None] * 4
    for tag in book.pdf.objects:
        if isinstance(tag, pikepdf.Dictionary) and '/S' in tag and '/K' in tag and isinstance(tag.K, pikepdf.Array):
            for kid in tag.K:
                if isinstance(kid, int):
                    index[kid] = index[kid] or tag
    book.root.ParentTree = book.pdf.make_indirect(D(Nums=[0, pikepdf.Array(index)]))
    return book.save(path)


def titled(path, *more):
    """One page of four words: a title of three, with `more` in its last Span, and a paragraph."""
    book = Book([['Hulihia,', 'the', 'Turning', 'Closing']])
    book.add('H1', span(run(0)), run(1), span(run(2), *more))
    book.add('P', run(3))
    return finished(book, path)


def nested(path, levels):
    """The title inside `levels` tags, one in the other."""
    book = Book([['Hulihia,', 'the', 'Turning', 'Closing']])
    piece = run(0)
    for _ in range(levels):
        piece = span(piece)
    book.add('H1', piece, run(1), run(2))
    book.add('P', run(3))
    return finished(book, path)


BACK = {
    'itself': lambda book, parent, page: parent,
    'the Document tag': lambda book, parent, page: book.document,
    'the root': lambda book, parent, page: book.root,
    'a tag stored inside it': lambda book, parent, page: D(Type=N.StructElem, S=N.Span, P=parent, K=parent),
}
to_each = pytest.mark.parametrize('to', BACK)


def call(script, *args):
    env = {**os.environ, 'VERAPDF': 'off'}
    return subprocess.run(
        [sys.executable, script, *map(str, args)], cwd=PIPE, env=env, capture_output=True, text=True, timeout=SECONDS
    )


def apply(src, folder):
    order = folder / 'order.json'
    order.write_text(json.dumps({'schema': 'workorder/3', 'source': {}}))
    return call('apply.py', src, order, folder / 'out.pdf')


def refused(result, step):
    assert (result.returncode, result.stderr.splitlines()[-1:]) == (3, [f'{step}: stopped: {LOOP}']), result.stderr


@to_each
def test_apply_stops_with_the_reason(tmp_path, to):
    refused(apply(titled(tmp_path / 'loop.pdf', BACK[to]), tmp_path), 'apply')
    assert sorted(p.name for p in tmp_path.iterdir()) == ['loop.pdf', 'order.json'], 'nothing is written'


@to_each
@pytest.mark.parametrize('where', ['the result', 'the input', 'both'])
def test_verify_stops_with_the_reason(tmp_path, to, where):
    loop, good = titled(tmp_path / 'loop.pdf', BACK[to]), titled(tmp_path / 'good.pdf')
    before, after = {'the result': (good, loop), 'the input': (loop, good), 'both': (loop, loop)}[where]
    if where == 'both':
        after = shutil.copyfile(loop, tmp_path / 'copy.pdf')
    refused(call('verify.py', before, after), 'verify')
    assert not list(tmp_path.glob('*.verify.json'))


PREPARE = """
import sys
from lib import prepinput
got = prepinput.prepare(sys.argv[1])
print(len(got.rows), len(got.refused))
"""
PLACES = """
import sys
import pikepdf
from lib import prepinput
with pikepdf.open(sys.argv[1]) as pdf:
    try:
        print('place', prepinput._places(pdf, {1})[1][1])
    except prepinput.Refused as e:
        print('refused:', e)
"""


@pytest.mark.parametrize(
    'to, says',
    [
        *(
            (to, 'refused: the tags lead back to a tag that they stand in, so they have no end')
            for to in BACK
            if to != 'the root'
        ),
        ('the root', 'place 2'),  # the root is no tag, so this walk doesn't go back into it
        (None, 'place 2'),
    ],
)
def test_the_place_of_a_scanned_pages_text_is_found_or_refused(tmp_path, to, says):
    """In a process of its own: without the check it never ends."""
    path = titled(tmp_path / 'book.pdf', *([BACK[to]] if to else []))
    r = call('-c', PLACES, path)
    assert (r.returncode, r.stdout.strip()) == (0, says), r.stderr


def test_apply_stops_when_a_person_asked_for_a_scanned_pages_text(tmp_path):
    """lib/prepinput.py reads the tags before apply.py does. No text is put back, and apply.py gives its reason."""
    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.decide([2], 'text', picture='more', heading=None)
    good = call('-c', PREPARE, b.pdf)
    assert good.stdout.split() == ['1', '0'], good.stderr
    with pikepdf.open(b.pdf, allow_overwriting_input=True) as pdf:
        document = pdf.Root.StructTreeRoot.K[0]
        document.K.append(pdf.make_indirect(D(Type=N.StructElem, S=N.Sect, P=document, K=pikepdf.Array([document]))))
        pdf.save(b.pdf)
    record = b.intake
    record['result']['sha256'] = sha(b.pdf)
    core.save(b.ij, record)
    looped = call('-c', PREPARE, b.pdf)
    assert looped.stdout.split() == ['0', '1'], looped.stderr
    refused(apply(b.pdf, tmp_path), 'apply')
    assert not (tmp_path / 'out.pdf').exists()


def test_two_ways_back_end_as_soon_as_one(tmp_path):
    """Each round of such a tree doubles what is left to read, so a limit on the depth alone would not end it."""
    both = titled(tmp_path / 'loop.pdf', BACK['itself'], BACK['the Document tag'], BACK['itself'])
    refused(apply(both, tmp_path), 'apply')
    refused(call('verify.py', both, titled(tmp_path / 'good.pdf')), 'verify')


def shared(path):
    """One Span stands in the title and in the paragraph: read twice, and no loop."""
    book = Book([['Hulihia,', 'the', 'Turning', 'Closing']])
    book.add('H1', span(run(0)), run(1), run(2))
    twice = book.document.K[0].K[0]
    book.add('P', lambda b, parent, page: twice, run(3))
    return finished(book, path)


WHOLE = {
    'as it should be': titled,
    'forty tags inside each other': lambda path: nested(path, 40),
    'three hundred tags inside each other': lambda path: nested(path, 300),
    'a tag that stands in two places': shared,
    'references': lambda path: titled(path, reference(1, page=1)),
}


@pytest.mark.parametrize('case', WHOLE)
def test_a_tree_without_a_loop_is_worked_on(tmp_path, case):
    src = WHOLE[case](tmp_path / 'book.pdf')
    r = apply(src, tmp_path)
    assert r.returncode == 0, r.stderr
    r = call('verify.py', src, tmp_path / 'out.pdf')
    assert r.returncode == 0, r.stderr
    checks = json.loads((tmp_path / 'out.pdf.verify.json').read_text(encoding='utf-8'))
    assert checks['pixel_pages_differing'] == checks['text_pages_changed'] == []
    assert checks['tree']['mcids_in_tree'] == 4


def test_a_tree_of_ten_thousand_levels_is_indexed(tmp_path):
    """The index follows no limit of depth, and the tags that a tag stands in are looked up at each of them."""

    class Run:
        st = None

    pdf, run_ = pikepdf.new(), Run()
    run_._KC, run_.ELEMS_UNTYPED, run_.pidx = {'on': False}, False, {}
    tag = pdf.make_indirect(D(Type=N.StructElem, S=N.Div))
    run_.st = pdf.make_indirect(D(Type=N.StructTreeRoot, K=tag))
    for _ in range(9999):
        tag.K = pdf.make_indirect(D(Type=N.StructElem, S=N.Div))
        tag = tag.K
    pages, parents, owner = {}, {}, {}
    apply_tree._index_into(run_, pages, parents, owner)
    assert len(parents) == 10000


def test_the_three_steps_say_the_same():
    for path in ('audit.py', 'verify.py', 'lib/apply_tree.py'):
        with open(os.path.join(PIPE, path), encoding='utf-8') as f:
            assert f"LOOP = '{LOOP}'" in f.read(), path


# ---- the indexes of the tags, each a tree of its own beside the tags: /ParentTree, and /IDTree for their IDs
INDEX = "the index of the PDF's tags leads back to itself, so it has no end"


def itself(pdf, leaf):
    top = pdf.make_indirect(D())
    top.Kids = pikepdf.Array([top])
    return top


def two_nodes(pdf, leaf):
    top = pdf.make_indirect(D())
    top.Kids = pikepdf.Array([pdf.make_indirect(D(Kids=pikepdf.Array([top])))])
    return top


def not_the_last(pdf, leaf):
    """The way down the last children ends at a leaf: only a reading of the whole index finds the loop."""
    first = itself(pdf, leaf)
    return pdf.make_indirect(D(Kids=pikepdf.Array([first, leaf])))


def through_the_list(pdf, leaf):
    """No node has an object number, only their list of children."""
    children = pdf.make_indirect(pikepdf.Array([]))
    children.append(D(Kids=children))
    return D(Kids=children)


def leaf_in_two_places(pdf, leaf):
    sides = [pdf.make_indirect(D(Kids=pikepdf.Array([leaf]))) for _ in range(2)]
    return pdf.make_indirect(D(Kids=pikepdf.Array(sides)))


def list_in_two_places(pdf, leaf):
    children = pdf.make_indirect(pikepdf.Array([leaf]))
    return pdf.make_indirect(D(Kids=pikepdf.Array([D(Kids=children), D(Kids=children)])))


def doubled_forty_times(pdf, leaf):
    """Read once for each way down, such an index would take 2 to the 40th steps."""
    for _ in range(40):
        leaf = pdf.make_indirect(D(Kids=pikepdf.Array([leaf, leaf])))
    return leaf


def two_thousand_levels(pdf, leaf):
    for _ in range(2000):
        leaf = pdf.make_indirect(D(Kids=pikepdf.Array([leaf])))
    return leaf


LOOPED = [itself, two_nodes, not_the_last, through_the_list]
SOUND = [leaf_in_two_places, list_in_two_places]
each_loop = pytest.mark.parametrize('shape', LOOPED)
each_index = pytest.mark.parametrize('key', ['/ParentTree', '/IDTree'])


def with_index(path, shape, key='/ParentTree'):
    """The PDF at path with an index, one leaf, put into this shape. The IDs: the title has the only one."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.StructTreeRoot
        if key == '/IDTree':
            title = root.K.K[0]
            title.ID = pikepdf.String('title')
            root.IDTree = D(Names=pikepdf.Array([title.ID, title]))
        root[key] = shape(pdf, pdf.make_indirect(root[key]))
        pdf.save(path)
    return path


def index_refused(result, step):
    last = f'{step}: stopped: {INDEX}; a person must repair the tag tree'
    assert (result.returncode, result.stderr.splitlines()[-1:]) == (3, [last]), result.stderr


@each_index
@each_loop
def test_audit_stops_at_a_loop_in_the_index_before_it_writes_anything(tmp_path, shape, key):
    index_refused(call('audit.py', with_index(titled(tmp_path / 'loop.pdf'), shape, key), tmp_path / 'audit'), 'audit')
    assert [p.name for p in tmp_path.iterdir()] == ['loop.pdf'], 'nothing is written'


@each_index
@pytest.mark.parametrize('shape', SOUND)
def test_audit_reads_a_book_whose_index_holds_a_part_twice(tmp_path, shape, key):
    r = call('audit.py', with_index(titled(tmp_path / 'book.pdf'), shape, key), tmp_path / 'audit')
    assert r.returncode == 0 and (tmp_path / 'audit' / 'digest.json').exists(), r.stderr


@each_index
@each_loop
def test_apply_stops_at_a_loop_in_the_index(tmp_path, shape, key):
    index_refused(apply(with_index(titled(tmp_path / 'loop.pdf'), shape, key), tmp_path), 'apply')
    assert sorted(p.name for p in tmp_path.iterdir()) == ['loop.pdf', 'order.json'], 'nothing is written'


# verify.py with the checks that run alongside it replaced: {early} says what happens when the first is started
VERIFY = """
import sys
sys.path.insert(0, '.')
import vera
sys.argv = ['verify.py', *sys.argv[1:]]
with open('verify.py', encoding='utf-8') as f:
    source = f.read()
{change}
exec(compile(source, 'verify.py', 'exec'), {{'__name__': '__main__', '__file__': 'verify.py'}})
"""
NOTHING_STARTED = VERIFY.format(change="vera.start = lambda *a: sys.exit('a check was started')")
WITHOUT_THE_FIRST_LOOK = VERIFY.format(
    change="assert source.count('    stop_at_loop(_path)') == 1\nsource = source.replace('    stop_at_loop(_path)', '    pass')"
)


@each_index
@each_loop
@pytest.mark.parametrize('where', ['the result', 'the input'])
def test_verify_stops_at_a_loop_in_the_index_before_any_check_starts(tmp_path, shape, where, key):
    loop, good = with_index(titled(tmp_path / 'loop.pdf'), shape, key), titled(tmp_path / 'good.pdf')
    index_refused(call('-c', NOTHING_STARTED, *((good, loop) if where == 'the result' else (loop, good))), 'verify')
    assert not list(tmp_path.glob('*.verify.json'))


@each_index
@each_loop
def test_verify_reads_the_index_itself_without_running_into_a_loop(tmp_path, shape, key):
    """Its own reading of the index gives the same reason, without the look at the whole file that comes first."""
    loop, good = with_index(titled(tmp_path / 'loop.pdf'), shape, key), titled(tmp_path / 'good.pdf')
    index_refused(call('-c', WITHOUT_THE_FIRST_LOOK, good, loop), 'verify')
    assert not list(tmp_path.glob('*.verify.json'))


# each reading of the index by itself, in a process of its own: without the check it never ends
READ = """
import ast
import sys
import pikepdf
from lib import apply_tree, prepinput
with open('verify.py', encoding='utf-8') as f:
    walks = [n for n in ast.parse(f.read()).body if getattr(n, 'name', '') in ('nt_all', '_ids', '_pairs', '_id_nulls')]
exec(compile(ast.Module(body=walks, type_ignores=[]), 'verify.py', 'exec'))
with pikepdf.open(sys.argv[1]) as pdf:
    root = pdf.Root.StructTreeRoot
    if '/IDTree' in root:
        title = root.K.K[0]
    try:
        print({
            'leaf': lambda: '/Nums' in prepinput._leaf(root.ParentTree)[-1],
            'next key': lambda: prepinput._next_key(root),
            'map': lambda: sorted(apply_tree._nt_map(root.ParentTree)),
            'verify': lambda: sorted(nt_all(root.ParentTree, {})),
            'the IDs': lambda: _ids(root.IDTree, []),
            'the tag of each ID': lambda: _pairs(root.IDTree, {}) == {b'title': title.objgen},
            'the IDs of nothing': lambda: _id_nulls(root.IDTree, []),
        }[sys.argv[2]]())
    except prepinput.Refused as e:
        print('refused:', e)
"""
FOUND = {'leaf': 'True', 'next key': '1', 'map': '[0]', 'verify': '[0]'}
each_reading = pytest.mark.parametrize('reading', FOUND)
IDS = {'the IDs': "[b'title']", 'the tag of each ID': 'True', 'the IDs of nothing': '[]'}
each_reading_of_ids = pytest.mark.parametrize('reading', IDS)


@each_reading
@each_loop
def test_each_reading_of_the_index_ends_at_a_loop(tmp_path, shape, reading):
    r = call('-c', READ, with_index(titled(tmp_path / 'loop.pdf'), shape), reading)
    if reading in ('leaf', 'next key'):
        assert (r.returncode, r.stdout.strip()) == (0, f'refused: {INDEX}'), r.stderr
    else:
        index_refused(r, {'map': 'apply', 'verify': 'verify'}[reading])


@each_reading
@pytest.mark.parametrize('shape', [*SOUND, doubled_forty_times, two_thousand_levels])
def test_each_reading_of_an_index_without_a_loop_finds_its_entry(tmp_path, shape, reading):
    r = call('-c', READ, with_index(titled(tmp_path / 'book.pdf'), shape), reading)
    assert (r.returncode, r.stdout.strip()) == (0, FOUND[reading]), r.stderr


@each_reading_of_ids
@each_loop
def test_each_reading_of_the_ids_in_verify_ends_at_a_loop(tmp_path, shape, reading):
    index_refused(call('-c', READ, with_index(titled(tmp_path / 'loop.pdf'), shape, '/IDTree'), reading), 'verify')


@each_reading_of_ids
@pytest.mark.parametrize('shape', [*SOUND, doubled_forty_times, two_thousand_levels])
def test_each_reading_of_the_ids_without_a_loop_finds_them_once(tmp_path, shape, reading):
    r = call('-c', READ, with_index(titled(tmp_path / 'book.pdf'), shape, '/IDTree'), reading)
    assert (r.returncode, r.stdout.strip()) == (0, IDS[reading]), r.stderr


@each_index
@pytest.mark.parametrize('shape', SOUND)
def test_a_book_whose_index_holds_a_part_twice_is_worked_on(tmp_path, shape, key):
    src = with_index(titled(tmp_path / 'book.pdf'), shape, key)
    r = apply(src, tmp_path)
    assert r.returncode == 0, r.stderr
    r = call('verify.py', src, tmp_path / 'out.pdf')
    assert r.returncode == 0, r.stderr
    checks = json.loads((tmp_path / 'out.pdf.verify.json').read_text(encoding='utf-8'))
    assert checks['pixel_pages_differing'] == checks['text_pages_changed'] == []
    assert (checks['tree']['mcids_in_tree'], checks['index']['dangling']) == (4, 0)


WHY = """
import sys
from lib import prepinput
got = prepinput.prepare(sys.argv[1])
print(len(got.rows), [x['why'] for x in got.refused], got.path == sys.argv[1])
"""


@pytest.mark.parametrize('shape', [*LOOPED, *SOUND])
def test_a_scanned_pages_text_is_put_back_only_into_an_index_with_an_end(tmp_path, shape):
    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.decide([2], 'text', picture='more', heading=None)
    with_index(b.pdf, shape)
    record = b.intake
    record['result']['sha256'] = sha(b.pdf)
    core.save(b.ij, record)
    before = sha(b.pdf)
    r = call('-c', WHY, b.pdf)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == (f'0 {[INDEX]} True' if shape in LOOPED else '1 [] False')
    assert sha(b.pdf) == before
    if shape in LOOPED:
        index_refused(apply(b.pdf, tmp_path), 'apply')
        assert not (tmp_path / 'out.pdf').exists()
