"""#227 (182r F5): the visible area of a page whose crop box (CropBox) cuts more from one side than from the other, at every /Rotate:
lib/plpages.py visible(), and the steps that use it: verify.py's count of text outside the page, audit.py's figure crops and
bands, apply.py's off-page step, leftover-text step and top and bottom rules. The top and bottom margins used to be swapped, and a
turned page was read as if it stood upright. Synthetic pages, described as a person sees them: from the top left, y down.

    python -m pytest tests/test_visible_area.py -q
"""
import io, json, os, shutil, subprocess, sys
import pikepdf, pdfplumber, pytest
import pypdfium2 as pdfium
PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import plumb_fix, plpages  # noqa: E402,F401  plumb_fix first: it patches pdfplumber
from test_band_rules import apply  # noqa: E402

TURNS = (0, 90, 180, 270)
W, H = 612, 792                              # the sheet before it is turned
CUT = (40, 120, 20, 60)                      # what the crop box cuts from the left, top, right and bottom, as seen
N = pikepdf.Name


def seen(rot): return (W, H) if rot in (0, 180) else (H, W)
def user(rot, x, y, corner=(0, 0)):
    """A point as seen on the turned sheet, in the PDF's own coordinates."""
    a, b = {0: (x, H - y), 90: (y, x), 180: (W - x, y), 270: (W - y, H - x)}[rot]
    return a + corner[0], b + corner[1]
def write(rot, text, x, y, size=10, corner=(0, 0)):
    m = {0: '1 0 0 1', 90: '0 1 -1 0', 180: '-1 0 0 -1', 270: '0 -1 1 0'}[rot]
    return f'BT /F1 {size} Tf {m} {" ".join(map(str, user(rot, x, y, corner)))} Tm ({text}) Tj ET'
def box(rot, x0, y0, x1, y1, corner=(0, 0)):
    (a, b), (c, d) = user(rot, x0, y0, corner), user(rot, x1, y1, corner)
    return [min(a, c), min(b, d), max(a, c), max(b, d)]
def crop(rot, cut=CUT, corner=(0, 0)):
    w, h = seen(rot); return box(rot, cut[0], cut[1], w - cut[2], h - cut[3], corner)


def lines(rot):
    """(text, x, y, in view): one line just outside and one just inside the top and bottom edges, and one past the left edge."""
    h = seen(rot)[1]
    return [('Cut above', 100, 110, False), ('Head in view', 100, 140, True), ('Body text of the page', 100, 300, True), ('Off', 8, 320, False),
            ('Foot in view', 100, h - 70, True), ('Cut below', 100, h - 40, False)]
IN, OUT = {'Head in view', 'Body text of the page', 'Foot in view'}, {'Cut above', 'Off', 'Cut below'}


def book(path, rot, pages=1, tagged=True, figure=False, bare=()):
    """Each line in its own P (bare: the pages with no tags). figure: a dark picture, 100 x 60, just under the visible top edge."""
    pdf = pikepdf.new(); font = pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    im = pdf.make_stream(b'\x00', Type=N.XObject, Subtype=N.Image, Width=1, Height=1, BitsPerComponent=8, ColorSpace=N.DeviceGray)
    root = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructTreeRoot)); doc = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N.Document, P=root, K=pikepdf.Array()))
    nums = pikepdf.Array()
    for n in range(pages):
        pg = pdf.add_blank_page(page_size=(W, H)).obj; pg.Rotate = rot; pg.CropBox = crop(rot); ops, held = [], []
        pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im1=im)); pg.StructParents = n
        def hold(draw, kind):
            if n + 1 in bare: ops.append(draw); return
            ops.append(f'/{kind} <</MCID {len(held)}>> BDC {draw} EMC')
            held.append(pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N('/' + kind), P=doc, Pg=pg, K=len(held)))); doc.K.append(held[-1])
        for text, x, y, _ in lines(rot): hold(write(rot, text, x, y), 'P')
        if figure:
            b = box(rot, 200, CUT[1] + 5, 300, CUT[1] + 65); hold(f'q {b[2] - b[0]} 0 0 {b[3] - b[1]} {b[0]} {b[1]} cm /Im1 Do Q', 'Figure')
        pg.Contents = pdf.make_stream('\n'.join(ops).encode()); nums.extend([n, pdf.make_indirect(pikepdf.Array(held))])
    root.K = doc; root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=nums)); root.ParentTreeNextKey = pages
    pdf.Root.StructTreeRoot = root; pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True); pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Visible area'; pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(str(path)); return str(path)


def by_state(path, n=1):
    """{'read': texts a tag holds, 'hidden': texts marked as artifacts, 'loose': the rest} of a page, line by line."""
    got = {'read': set(), 'hidden': set(), 'loose': set()}
    with pdfplumber.open(str(path)) as p: chars = p.pages[n - 1].chars
    at = 0
    for text, *_ in lines(0):
        cs = chars[at:at + len(text)]; at += len(text)
        assert ''.join(c['text'] for c in cs) == text
        k, = {'hidden' if c.get('tag') == 'Artifact' else 'read' if c.get('mcid') is not None else 'loose' for c in cs if c['text'].strip()}
        got[k].add(text)
    return got


# ---------------------------------------------------------------- the area itself
@pytest.mark.parametrize('corner', [(0, 0), (20, 50), (-10, -30)])
@pytest.mark.parametrize('rot', TURNS)
def test_the_area_is_what_is_drawn(rot, corner):
    """PDFium draws the visible area alone: a mark sits in its picture where visible() puts it, also when the sheet's corner isn't 0, 0."""
    pdf = pikepdf.new(); pg = pdf.add_blank_page(page_size=(W, H)).obj
    pg.MediaBox = [corner[0], corner[1], corner[0] + W, corner[1] + H]; pg.Rotate = rot; pg.CropBox = crop(rot, corner=corner)
    pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica)))
    pg.Contents = pdf.make_stream(write(rot, 'H', 150, 260, 40, corner).encode()); b = io.BytesIO(); pdf.save(b)
    im = pdfium.PdfDocument(b.getvalue())[0].render(scale=2, grayscale=True).to_pil()
    ink = [v / 2 for v in im.point(lambda v: 255 if v < 128 else 0).getbbox()]
    with pdfplumber.open(b) as p: page = plpages.Page(p.pages[0])
    x0, t, x1, bt = page.vis; c, = page.chars; w, h = seen(rot)
    assert (x1 - x0, bt - t) == (w - CUT[0] - CUT[2], h - CUT[1] - CUT[3]) == (im.width / 2, im.height / 2)
    assert c['x0'] - x0 - 1 <= ink[0] < ink[2] <= c['x1'] - x0 + 1 and c['top'] - t - 1 <= ink[1] < ink[3] <= c['bottom'] - t + 1


@pytest.mark.parametrize('rot', TURNS)
def test_a_crop_box_larger_than_the_sheet_ends_at_the_sheet(rot):
    pdf = pikepdf.new(); pg = pdf.add_blank_page(page_size=(W, H)).obj; pg.Rotate = rot; pg.CropBox = [-50, -20, W + 30, H + 70]
    b = io.BytesIO(); pdf.save(b)
    with pdfplumber.open(b) as p: assert plpages.visible(p.pages[0]) == (0, 0, *seen(rot))


# ---------------------------------------------------------------- the steps that use it
@pytest.mark.parametrize('rot', TURNS)
def test_verify_counts_the_text_outside_the_page(tmp_path, rot):
    a = book(tmp_path / 'a.pdf', rot); b = str(tmp_path / 'b.pdf'); shutil.copyfile(a, b)
    r = subprocess.run([sys.executable, os.path.join(PIPE, 'verify.py'), a, b], env=dict(os.environ, VERAPDF='off'), capture_output=True, text=True, cwd=PIPE)
    assert r.returncode == 0, r.stderr[-2000:]
    with open(b + '.verify.json', encoding='utf-8') as f: got = json.load(f)
    assert (got['offpage_chars_read_aloud'], got['offpage_pages']) == (sum(len(t.replace(' ', '')) for t in OUT), [1])


@pytest.mark.parametrize('rot', TURNS)
def test_apply_hides_the_text_outside_the_page_and_no_other(tmp_path, monkeypatch, rot):
    log, out = apply(tmp_path, book(tmp_path / 'a.pdf', rot), [], monkeypatch)
    assert by_state(out) == {'read': IN, 'hidden': OUT, 'loose': set()} and not log['offpage']['left'] and not log['offpage']['rejected']


@pytest.mark.parametrize('rot', TURNS)
def test_the_leftover_step_tags_what_is_in_view(tmp_path, rot):
    """Page 2 has no tags in the original: what a person sees gets tags, what lies outside the page doesn't."""
    a = book(tmp_path / 'a.pdf', rot, pages=3, bare=(2,)); wo = tmp_path / 'wo.json'; wo.write_text('{"schema": "workorder/0.2"}'); out = str(tmp_path / 'out.pdf')
    r = subprocess.run([sys.executable, os.path.join(PIPE, 'apply.py'), '--role=original', a, str(wo), out], env=dict(os.environ, VERAPDF='off'), capture_output=True, text=True, cwd=PIPE)
    assert r.returncode == 0, r.stderr[-2000:]
    got = by_state(out, 2)
    assert got['hidden'] >= OUT and got['read'] >= {'Body text of the page'} and not got['loose'], got


@pytest.mark.parametrize('rot', (0, 180))
def test_the_top_and_bottom_rules_measure_from_the_visible_edges(tmp_path, monkeypatch, rot):
    rules = [{'label': b, 'regex': t, 'band': b, 'pages': [1, 1], 'type': 'Pagination', 'subtype': s}
             for t, b, s in (('Head in view', 'top', 'Header'), ('Foot in view', 'bottom', 'Footer'), ('Body text of the page', 'top', 'Header'))]
    log, out = apply(tmp_path, book(tmp_path / 'a.pdf', rot), rules, monkeypatch)
    assert by_state(out) == {'read': {'Body text of the page'}, 'hidden': OUT | {'Head in view', 'Foot in view'}, 'loose': set()}


@pytest.mark.parametrize('rot', TURNS)
def test_audit_crops_the_picture_and_names_the_bands(tmp_path, rot):
    from PIL import Image
    a = book(tmp_path / 'a.pdf', rot, pages=5, figure=True); o = tmp_path / '_audit'
    r = subprocess.run([sys.executable, os.path.join(PIPE, 'audit.py'), a, str(o)], env=dict(os.environ, VERAPDF='off'), capture_output=True, text=True, cwd=PIPE)
    assert r.returncode == 0, r.stderr[-2000:]
    with open(o / 'digest.json', encoding='utf-8') as f: d = json.load(f)
    f = d['figures'][0]; im = Image.open(o / f['image']).convert('L')
    assert abs(im.width - 208) <= 2 and abs(im.height - 128) <= 2                # 100 x 60 pt at two pixels a point, with 4 pixels around it
    assert im.crop((8, 8, im.width - 8, im.height - 8)).getextrema()[1] < 40      # the picture itself, not what stands below or above it
    at = {(r['example'], r['position']) for r in d['repeated_lines']}
    assert {('Head in view', 'top'), ('Foot in view', 'bottom')} <= at and not {t for t, _ in at} & {'Body text of the page', 'Off'}
