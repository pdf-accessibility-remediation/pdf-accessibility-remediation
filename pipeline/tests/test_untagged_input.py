"""#223 (Report page: make the page cleaner and easier to read), Part A: verify.py tells what the run itself left untagged
from what its input already left (review 02 H2, M3, M4, L5). Made-up two-page PDFs, no book content: an input, and a
"result" written by hand with the same drawing and different marks, so each case is exactly one change."""

import os, sys, json, subprocess
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)

HELV = dict(
    Type=pikepdf.Name.Font,
    Subtype=pikepdf.Name.Type1,
    BaseFont=pikepdf.Name.Helvetica,
    Encoding=pikepdf.Name.WinAnsiEncoding,
)
TAGGED = '/P <</MCID 0>> BDC BT /F1 11 Tf 72 700 Td (Tagged) Tj ET EMC'
LOOSE = 'BT /F1 11 Tf 72 600 Td (Loose) Tj ET'
IM0 = 'q 20 0 0 20 100 100 cm /Im0 Do Q'
IM1 = 'q 20 0 0 20 200 100 cm /Im1 Do Q'


def book(path, content, tree=('P', 'Figure'), fonts=None):
    """One page drawing content (with /Im0 and /Im1, two grey squares); the tree holds a P for MCID 0 and a Figure for
    MCID 1, as named in tree. fonts: more fonts by resource name, {'F2': 'Courier'}."""
    pdf = pikepdf.new()
    pg = pdf.add_blank_page(page_size=(612, 792))
    font = {'F1': pdf.make_indirect(pikepdf.Dictionary(**HELV))}
    for k, v in (fonts or {}).items():
        font[k] = pdf.make_indirect(pikepdf.Dictionary(**dict(HELV, BaseFont=pikepdf.Name('/' + v))))
    ims = {}
    for n, v in (('Im0', b'\x80'), ('Im1', b'\x40')):
        im = pdf.make_stream(v)
        im.Type, im.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        im.Width, im.Height, im.BitsPerComponent, im.ColorSpace = 1, 1, 8, pikepdf.Name.DeviceGray
        ims[n] = im
    pg.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(**font), XObject=pikepdf.Dictionary(**ims))
    pg.obj.Contents = pdf.make_stream(content.encode('latin-1'))
    pg.obj.StructParents = 0
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=pikepdf.Array())
    )
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=pikepdf.Array([doc])))
    doc.P = st
    arr = []
    for m, s in enumerate(tree):
        if s is None:
            arr.append(None)
            continue
        e = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name('/' + s), P=doc, Pg=pg.obj, K=pikepdf.Array([m])
            )
        )
        doc.K.append(e)
        arr.append(e)
    st.ParentTree = pdf.make_indirect(
        pikepdf.Dictionary(Nums=pikepdf.Array([0, pdf.make_indirect(pikepdf.Array(arr))]))
    )
    st.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.save(path)
    return path


def verify(a, b, *extra):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), str(a), str(b), *extra],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    with open(str(b) + '.verify.json', encoding='utf-8') as f:
        return json.load(f)


INPUT = '\n'.join([TAGGED, LOOSE, IM0, '/Figure <</MCID 1>> BDC ' + IM1 + ' EMC'])


def test_the_same_drawing_adds_nothing_and_the_input_walk_leaves_the_results_counts_alone(tmp_path):
    """M3: the input's walk has its own counts. The result's untagged objects and font use are counted once, as before."""
    a = book(str(tmp_path / 'in.pdf'), INPUT)
    b = book(str(tmp_path / 'out.pdf'), INPUT)
    v = verify(a, b, '--role=original')
    assert v['input']['role'] == 'original' and len(v['input']['sha256']) == 64
    assert v['untagged_objects']['by_kind'] == {'text': 1, 'image': 1}
    assert v['untagged_chars'] == 5 and v['untagged_input']['chars'] == 5
    assert v['untagged_input']['objects_on_pages_read'] == {'text': 1, 'image': 1}
    assert v['untagged_added'] == {'chars': 0, 'objects': 0, 'orphan_runs': 0, 'pages': []}
    assert v['fonts']['not_embedded'] == ['Helvetica'] and v['fonts']['not_embedded_pages'] == [
        1
    ]  # the pages for the report (#227)
    # the input draws one more untagged line in a font the result doesn't use: none of it reaches the result's counts
    a2 = book(str(tmp_path / 'in2.pdf'), INPUT + '\nBT /F2 11 Tf 72 500 Td (Extra) Tj ET', fonts={'F2': 'Courier'})
    v2 = verify(a2, b, '--role=original')
    assert v2['untagged_objects']['by_kind'] == {'text': 1, 'image': 1} and v2['fonts']['not_embedded'] == ['Helvetica']
    assert v2['untagged_input']['objects_on_pages_read'] == {'text': 2, 'image': 1}


def test_a_swap_of_two_images_is_caught_although_the_counts_are_equal(tmp_path):
    """M4: one image made decoration and the other left untagged: one untagged image before and after, and still one added."""
    a = book(str(tmp_path / 'in.pdf'), INPUT)
    b = book(
        str(tmp_path / 'out.pdf'), '\n'.join([TAGGED, LOOSE, '/Artifact BMC ' + IM0 + ' EMC', IM1]), tree=('P', None)
    )
    v = verify(a, b, '--role=original')
    assert v['untagged_objects']['by_kind'] == {'text': 1, 'image': 1}
    assert v['untagged_added']['objects'] == 1 and v['untagged_added']['pages'] == [
        {'page': 1, 'objects': {'image': 1}}
    ]


def test_text_the_run_untagged_is_counted_by_its_characters(tmp_path):
    a = book(str(tmp_path / 'in.pdf'), INPUT)
    b = book(
        str(tmp_path / 'out.pdf'),
        '\n'.join(['BT /F1 11 Tf 72 700 Td (Tagged) Tj ET', LOOSE, IM0, '/Figure <</MCID 1>> BDC ' + IM1 + ' EMC']),
    )
    v = verify(a, b, '--role=original')
    add = v['untagged_added']
    assert add['chars'] == 6 and add['pages'][0]['text'] == 'Tagged'
    assert add['objects'] == 1  # the text operation too: Loose's matches, Tagged's doesn't


def test_marked_text_no_tag_owns_any_more_counts_as_added(tmp_path):
    """L5: the run's P left the tree, its marks stayed: no screen reader reads it, and the input's was owned."""
    a = book(str(tmp_path / 'in.pdf'), INPUT)
    b = book(str(tmp_path / 'out.pdf'), INPUT, tree=(None, 'Figure'))
    v = verify(a, b, '--role=original')
    assert v['tree']['content_mcids_not_in_tree'] == 1
    assert v['untagged_added']['orphan_runs'] == 1 and v['untagged_added']['pages'] == [{'page': 1, 'orphan_runs': 1}]
    v2 = verify(b, book(str(tmp_path / 'out2.pdf'), INPUT, tree=(None, 'Figure')), '--role=original')
    assert v2['untagged_added']['orphan_runs'] == 0  # the input's own orphan: not the run's


def test_a_missing_role_is_recorded_as_none_and_an_unknown_one_stops(tmp_path):
    """H2: no role is never read as the original (the report reads null as "Failed"); a typo stops verify."""
    a = book(str(tmp_path / 'in.pdf'), INPUT)
    b = book(str(tmp_path / 'out.pdf'), INPUT)
    assert verify(a, b)['input']['role'] is None
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), a, b, '--role=orignal'],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode != 0 and 'unknown input role' in r.stderr


@pytest.mark.parametrize('rel,role', [(('_intake', 'intake.pdf'), 'intake'), (('_handedit', 'input.pdf'), 'handedit')])
def test_the_role_of_a_runs_input_is_worked_out_from_sha256(tmp_path, rel, role):
    from lib import inputrole

    R = tmp_path / 'run'
    (R / rel[0]).mkdir(parents=True)
    orig = book(str(tmp_path / 'orig.pdf'), INPUT)
    made = book(str(R / rel[0] / rel[1]), LOOSE)
    (R / 'record.json').write_text(json.dumps({'document': {'sha256': inputrole.sha256_file(orig)}}))
    assert inputrole.of_run(str(R), made) == role
    assert inputrole.of_run(str(R), orig) == 'original'
    other = book(str(tmp_path / 'other.pdf'), IM0)
    assert inputrole.of_run(str(R), other) is None  # none of the run's files: no role
    assert [inputrole.of_run(str(R / 'reviews'), x) for x in (made, orig, other)] == [
        role,
        'original',
        None,
    ]  # "Review again" works in the run's reviews folder


def handedit_run(tmp_path, with_input, with_record):
    """A hand-edit child run as handedit.py's import writes it: the edited file in _handedit/, hand_edit.json naming its
    sha256, input.pdf (the copy with stale alt removed) only when with_input; a record (or a review stop) naming the
    edited file as the document, as report.py writes it for a hand edit."""
    from lib import inputrole

    R = tmp_path / 'child'
    H = R / '_handedit'
    H.mkdir(parents=True)
    edited = book(str(H / 'edited.pdf'), LOOSE)
    inp = book(str(H / 'input.pdf'), IM0) if with_input else None
    he = {
        'schema': 'hand_edit/1',
        'edited': {'file': 'edited.pdf', 'sha256': inputrole.sha256_file(edited)},
        'input': {'file': '_handedit/input.pdf', 'sha256': inputrole.sha256_file(inp)} if inp else None,
    }
    (H / 'hand_edit.json').write_text(json.dumps(he))
    if with_record:
        (R / 'record.json').write_text(json.dumps({'document': {'sha256': inputrole.sha256_file(edited)}}))
    else:
        (R / 'review_stop.json').write_text(json.dumps({'src': edited}))
    return R, edited, inp


@pytest.mark.parametrize('with_input', [False, True])
@pytest.mark.parametrize('with_record', [False, True])
def test_a_hand_edit_is_never_read_as_the_original(tmp_path, with_input, with_record):
    """Review 04 N1: most hand edits have no input.pdf, and their record (or review stop) names the edited file as the
    document. The edited file, and input.pdf when there is one, are the hand edit's, never the original."""
    from lib import inputrole

    R, edited, inp = handedit_run(tmp_path, with_input, with_record)
    assert inputrole.of_run(str(R), edited) == 'handedit'
    if inp:
        assert inputrole.of_run(str(R), inp) == 'handedit'
    assert inputrole.of_run(str(R), book(str(tmp_path / 'other.pdf'), IM1)) is None


def run_api_role(R, src):
    """ROLE and PSRC as run_api.sh chooses them for a source PDF: its own lines, from "# a PDF edited by hand" to the end
    of that block, run in bash with the variables they read."""
    with open(os.path.join(PIPE, 'run_api.sh'), encoding='utf-8') as f:
        lines = f.read().splitlines()
    i = next(n for n, l in enumerate(lines) if l.startswith('# a PDF edited by hand'))
    j = next(n for n in range(i, len(lines)) if lines[n] == 'fi')
    script = (
        f'SRC={src!r}; R={str(R)!r}; PSRC=$SRC; ROLE=original\n' + '\n'.join(lines[i : j + 1]) + '\necho "$ROLE|$PSRC"'
    )
    return subprocess.run(['bash', '-c', script], capture_output=True, text=True, check=True).stdout.strip().split('|')


@pytest.mark.parametrize('with_input', [False, True])
def test_run_api_gives_a_hand_edit_its_role_with_or_without_input_pdf(tmp_path, with_input):
    """Review 04 N1: the role is handedit whenever the source is the copy in _handedit/; input.pdf, when there is one, is
    the file the pipeline works on. A source anywhere else keeps its role."""
    R, edited, inp = handedit_run(tmp_path, with_input, True)
    assert run_api_role(R, edited) == ['handedit', inp or edited]
    elsewhere = book(str(tmp_path / 'orig.pdf'), LOOSE)
    assert run_api_role(R, elsewhere) == ['original', elsewhere]
