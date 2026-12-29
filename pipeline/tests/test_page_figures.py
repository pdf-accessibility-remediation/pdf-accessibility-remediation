"""#223 (Report page: make the page cleaner and easier to read), A2: a page with no tags is wrapped whole as one Figure only
when it is a drawing: every printed character inside an image or a painted path no larger than half the page (lib/pagefig.py,
review 02 M1). One test for the audit and apply.py (L4); a wrapped page's printed text is counted for review.md (D2).
Made-up PDFs, no book content."""

import os, sys, ast, json, subprocess
import pikepdf, pdfplumber

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import plumb_fix, pagefig  # noqa: E402,F401

HELV = dict(
    Type=pikepdf.Name.Font,
    Subtype=pikepdf.Name.Type1,
    BaseFont=pikepdf.Name.Helvetica,
    Encoding=pikepdf.Name.WinAnsiEncoding,
)
BODY = 'BT /F1 11 Tf 72 700 Td (A line of body text) Tj ET'
MAP = 'q 300 0 0 300 100 300 cm /Im0 Do Q BT /F1 8 Tf 150 450 Td (River) Tj ET'  # a label inside the picture
BACKGROUND = '0.9 g 0 0 612 792 re f 0 g ' + BODY  # a page-sized rect behind text
FRAME = '0.9 g 40 100 532 620 re f 0 g ' + BODY  # 68% of the page, around the text
LOGO = 'q 30 0 0 30 72 100 cm /Im0 Do Q ' + BODY  # text beside a small logo


def make(path, pages, tagged_first=True):
    """pages: content strings. Page 1 holds one tagged P when tagged_first (so the book has a tag tree); the others none."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(pikepdf.Dictionary(**HELV))
    im = pdf.make_stream(b'\x80')
    im.Type, im.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    im.Width, im.Height, im.BitsPerComponent, im.ColorSpace = 1, 1, 8, pikepdf.Name.DeviceGray
    for c in pages:
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=im))
        pg.obj.Contents = pdf.make_stream(c.encode('latin-1'))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=pikepdf.Array())
    )
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=pikepdf.Array([doc])))
    doc.P = st
    nums = []
    if tagged_first:
        p1 = pdf.pages[0]
        p1.obj.Contents = pdf.make_stream(b'/P <</MCID 0>> BDC ' + pages[0].encode('latin-1') + b' EMC')
        e = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=p1.obj, K=pikepdf.Array([0]))
        )
        doc.K.append(e)
        p1.obj.StructParents = 0
        nums = [0, pdf.make_indirect(pikepdf.Array([e]))]
    st.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array(nums)))
    st.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.save(path)
    return path


def outside(tmp_path, content):
    p = make(str(tmp_path / 'one.pdf'), [content], tagged_first=False)
    with pdfplumber.open(p) as pl:
        out, printed = pagefig.text_outside(pl.pages[0])
    return len(out), len(printed)


def test_a_map_with_its_labels_inside_the_picture_is_a_drawing(tmp_path):
    assert outside(tmp_path, MAP) == (0, 5)


def test_a_page_sized_background_or_a_frame_around_the_text_is_not_a_drawing(tmp_path):
    """M1: under the old test every character lay inside the rect, so the page passed as a figure."""
    assert outside(tmp_path, BACKGROUND)[0] > 0
    assert outside(tmp_path, FRAME)[0] > 0


def test_text_beside_a_small_logo_is_not_a_drawing(tmp_path):
    n, printed = outside(tmp_path, LOGO)
    assert n == printed > 0


def run(script, *args):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, script), *map(str, args)],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    return r


def test_apply_wraps_the_map_counts_its_printed_text_and_leaves_the_text_pages(tmp_path):
    src = make(str(tmp_path / 'src.pdf'), [BODY, MAP, BACKGROUND, LOGO])
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps({'page_figures': [{'page': 2, 'alt': 'A map.'}, {'page': 3, 'alt': 'x'}, {'page': 4, 'alt': 'y'}]})
    )
    out = tmp_path / 'out.pdf'
    run('apply.py', src, wo, out)
    with open(str(out) + '.log.json', encoding='utf-8') as f:
        log = json.load(f)
    pf = log['page_figures']
    assert [(w['page'], w['printed_chars']) for w in pf['wrapped']] == [(2, 5)]
    assert {x['page']: x['why'] for x in pf['left']} == {
        3: '15 of 15 printed characters lie outside the drawing: a page of text, not a figure',
        4: '15 of 15 printed characters lie outside the drawing: a page of text, not a figure',
    }
    assert {r['op'] for r in log['rejected'] if r['op'].startswith('page_figures')} == {
        'page_figures PDF 3',
        'page_figures PDF 4',
    }


def test_the_audit_offers_the_ai_only_the_drawing(tmp_path):
    src = make(str(tmp_path / 'src.pdf'), [BODY, MAP, BACKGROUND, LOGO])
    a = tmp_path / 'audit'
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(a)],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
        check=True,
    )
    digest = json.loads((a / 'digest.json').read_text(encoding='utf-8'))
    assert [p['page'] for p in digest['page_figures']] == [2]


def _page_figure_line():
    with open(os.path.join(PIPE, 'report.py'), encoding='utf-8') as f:
        src = f.read()
    ns = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.FunctionDef) and node.name == 'page_figure_line':
            exec(compile(ast.Module([node], []), 'report.py', 'exec'), ns)
    return ns['page_figure_line']


def test_review_md_says_how_much_printed_text_only_the_alt_text_carries():
    """D2: one line per wrapped page; none when the page prints nothing (a cover), as on old logs."""
    line = _page_figure_line()
    pg = lambda n: f'PDF {n}'
    w = {'page': 16, 'after': '"the end" on PDF 15', 'printed_chars': 1203}
    assert line(w, 'A map.', pg) == (
        '- PDF 16: read after "the end" on PDF 15. 1,203 printed characters on this page are read only '
        'through the alt text. Alt text from the AI: "A map."'
    )
    assert 'is read only through' in line(dict(w, printed_chars=1), None, pg)
    assert 'printed' not in line(dict(w, printed_chars=0), 'A cover.', pg) and 'printed' not in line(
        {'page': 1, 'after': 'start of the document'}, 'A cover.', pg
    )
