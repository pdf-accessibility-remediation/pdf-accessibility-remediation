"""#227: what a kept page scan holds (lib/scanpics.py): separate photographs, or a page of text. Drawn pages only, no book content."""

import random
from PIL import Image, ImageDraw
from lib import scanpics

W, H = 400, 600  # points; the pictures are drawn at 2 pixels a point


def page():
    return Image.new('RGB', (2 * W, 2 * H), 'white')


def photo(im, box, low=40, high=200, seed=1):
    """A patch of many grays, as a printed photograph has."""
    r = random.Random(seed)
    x0, y0, x1, y1 = [2 * v for v in box]
    small = Image.new('L', (24, 24))
    small.putdata([r.randint(low, high) for _ in range(576)])
    im.paste(small.resize((x1 - x0, y1 - y0), Image.BICUBIC).convert('RGB'), (x0, y0))


def text(im, y, n, x=40, words=12):
    """n printed lines: the ink, and the words as the audit reads them."""
    d = ImageDraw.Draw(im)
    out = []
    for i in range(n):
        for k in range(words):
            a, t = x + k * 26, y + i * 12
            d.rectangle([2 * a, 2 * t, 2 * a + 44, 2 * t + 12], fill='black')
            out.append([a, t, a + 22, t + 7, 'houses', set()])
    return out


def test_separate_photographs_are_counted_in_reading_order():
    im = page()
    photo(im, (40, 40, 190, 200))
    photo(im, (210, 40, 360, 200), seed=2)
    photo(im, (40, 300, 360, 520), seed=3)
    w = text(im, 210, 3) + text(im, 540, 2)
    got = scanpics.photos(im, w, W, H)
    assert (
        len(got['boxes']) == 3
        and got['others'] == 0
        and scanpics.where(got['boxes'], W, H) == ['top left', 'top right', 'bottom']
    )
    for b, want in zip(got['boxes'], ((40, 40, 190, 200), (210, 40, 360, 200), (40, 300, 360, 520))):
        assert all(abs(x - y) < 5 for x, y in zip(b, want))


def test_one_photograph_is_never_split():
    im = page()
    photo(im, (40, 60, 360, 480))
    w = text(im, 500, 2) + [[100, 200, 160, 212, 'SHOP', set()]]  # a sign read inside the picture
    assert len(scanpics.photos(im, w, W, H)['boxes']) == 1


def test_a_pale_sky_belongs_to_its_photograph():
    im = page()
    photo(im, (40, 100, 360, 300))
    photo(im, (40, 40, 360, 100), 236, 242)
    (b,) = scanpics.photos(im, [], W, H)['boxes']
    assert b[1] < 45


def test_drawings_and_panels_of_one_color_are_no_photographs():
    im = page()
    d = ImageDraw.Draw(im)
    d.rectangle([80, 80, 360, 400], outline='black', width=3)
    d.line([80, 80, 360, 400], fill='black', width=3)
    d.rectangle([420, 80, 720, 400], fill=(40, 70, 150))
    got = scanpics.photos(im, [], W, H)
    assert got['boxes'] == [] and got['others'] >= 1
    im = page()
    d = ImageDraw.Draw(im)
    photo(im, (40, 320, 190, 500))
    d.rectangle([80, 80, 720, 400], outline='black', width=2)  # a drawing in fine lines
    for i in range(8):
        d.line([80, 80 + 40 * i, 720, 400 - 40 * i], fill='black', width=2)
    got = scanpics.photos(im, [], W, H)
    assert len(got['boxes']) == 1 and got['others'] == 1  # a short list is never taken for the whole page


def test_a_page_of_text_and_a_page_with_a_picture():
    im = page()
    w = text(im, 40, 40)
    assert scanpics.leftover(im, w, W, H) < scanpics.TEXT_PAGE
    d = ImageDraw.Draw(im)
    [
        d.line([100, 1050 + 9 * i, 700, 1050 + 9 * i], fill='black', width=3) for i in range(12)
    ]  # a drawing under the text
    assert scanpics.leftover(im, w, W, H) > scanpics.TEXT_PAGE


def test_a_page_with_color_is_never_called_text():
    im = page()
    w = text(im, 40, 40)
    ImageDraw.Draw(im).rectangle([600, 1100, 720, 1180], fill='red')
    assert scanpics.leftover(im, w, W, H) == 1.0


def test_an_empty_page():
    im = page()
    assert scanpics.photos(im, [], W, H) == {'boxes': [], 'others': 0} and scanpics.leftover(im, [], W, H) == 0


def audit_of(tmp_path, im, words):
    """audit.py's digest of a one-page scan that intake kept as a Figure: the picture, the words' places as OCR text, nested bookmarks."""
    import hashlib, json, os, subprocess, sys
    import pikepdf
    from test_keptscans import PIPE, scan_pdf

    d = tmp_path / '_intake'
    d.mkdir()
    src = str(d / 'intake.pdf')
    scan_pdf(src, 'The old houses of the valley, seen from the hill above the river')
    g = im.convert('L')
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        pg = p.pages[0].obj
        pg.MediaBox = pikepdf.Array([0, 0, W, H])
        x = pg.Resources.XObject.Im0
        x.write(g.tobytes())
        x.Width, x.Height = g.size
        run = ' '.join(f'1 0 0 1 {a} {H - b} Tm ({t}) Tj' for a, _, _, b, t, _ in words)
        pg.Contents = p.make_stream(
            f'/Figure <</MCID 0>> BDC q {W} 0 0 {H} 0 0 cm /Im0 Do Q EMC\n/P <</MCID 1>> BDC BT 3 Tr /F1 7 Tf {run} ET EMC\n'.encode()
        )
        with p.open_outline() as o:
            part = pikepdf.OutlineItem('Part One', 0)
            part.children.append(pikepdf.OutlineItem('Chapter 1', 0))
            o.root.append(part)
        p.save(src, deterministic_id=True)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    (d / 'intake.json').write_text(
        json.dumps({'result': {'pdf': 'intake.pdf', 'sha256': sha}, 'page_scans': {'kept_as_figure': {'1': 0.05}}})
    )
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(tmp_path / 'audit')],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-800:]
    out = json.load(open(tmp_path / 'audit' / 'digest.json'))
    (f,) = out['figures']
    return out, f


def test_the_audit_tells_how_many_photographs_one_scan_holds(tmp_path):
    im = page()
    photo(im, (40, 40, 190, 200))
    photo(im, (210, 40, 360, 200), seed=2)
    photo(im, (40, 300, 360, 520), seed=3)
    w = text(im, 210, 3)
    digest, f = audit_of(tmp_path, im, w)
    assert (
        f['photographs'] == {'count': 3, 'at': ['top left', 'top right', 'bottom']}
        and 'looks_like_text' not in f
        and 'photographs_format' in digest
    )
    assert digest['bookmarks'] == [[1, 'Part One', 1], [2, 'Chapter 1', 1]]


def test_the_audit_marks_a_kept_scan_that_is_a_page_of_text(tmp_path):
    im = page()
    digest, f = audit_of(tmp_path, im, text(im, 40, 40))
    assert (
        f['looks_like_text'] is True
        and 'photographs' not in f
        and 'looks_like_text_format' in digest
        and 'photographs_format' not in digest
    )
