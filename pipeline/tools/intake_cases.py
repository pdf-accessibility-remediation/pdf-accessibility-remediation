"""Synthetic test PDFs for intake's page and tag-tree classification and its CJK language rule, and a check of what
intake.py does with each (no book content; nothing is sent anywhere; no model).

    python3 tools/intake_cases.py <out_dir> [--full] [--strict]

Builds each case in <out_dir>/<case>.pdf, runs `intake.py --plan-only` on it (with the case's OCR_LANG), and compares
intake.json with what the case expects: PASS or FAIL per case, exit 1 on any FAIL. --full also runs the whole intake
(OCR + auto-tag, local) on the empty-text scan (the empty text object is removed so OCR text is added) and on the two
placeholder-tree cases (the old tree is set aside and a real one made), on the two-up page (read half by half) and on
the scanned pages printed in columns (read column by column).
The empty-text scan needs OCRmyPDF 17; without it that case is SKIPped. Three OCR-layer cases need Tesseract's
script/Latin model (tesseract-ocr-script-latn on Debian/Ubuntu); without it they are SKIPped. A failing OCR-layer case
prints intake's OCR-layer test (verdict, each sample page's score or why it was not scored).
Japanese and Korean pages are drawn with a system font (Arial Unicode on macOS, Noto Sans CJK on Linux: the
fonts-noto-cjk package; INTAKE_CASES_FONT=/path/to/font overrides); text is the test's own. Without such a font the
CJK cases, the breves case and the full empty-text scan are SKIPped (the default font draws no CJK and no breves, and
its text is too small to OCR) and the last line says so.
The CJK cases also need Tesseract's osd, jpn, jpn_vert, kor, chi_sim and chi_tra packs (with their _vert packs).
--strict (used in CI, which installs every tool the cases need) counts each SKIP as a failure, so a missing tool fails
the run instead of passing it.
"""

import json, os, shutil, subprocess, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
import pikepdf
from lib import pdfium_fix, pikeloops  # noqa: F401
from PIL import Image, ImageDraw, ImageFont

FONT = next(
    (
        p
        for p in (
            os.environ.get('INTAKE_CASES_FONT') or '',
            '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
            '/Library/Fonts/Arial Unicode.ttf',
            '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
            '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
        )
        if p and os.path.exists(p)
    ),
    None,
)
FONT_CASES = {
    'japanese-scan',
    'japanese-vertical-scan',
    'korean-scan',
    'japanese-scan-14',
    'english-scan-cjk-on-13',  # need FONT: the
    'ocr-layer-missing-marks',
    'ocr-layer-marks-on-one-page',
    'cjk-under-latin-layer',
    'sideways-table',
    'sideways-little-text',
    'cjk-short-under-latin-layer',
    'cjk-page-among-english-layer',
    'plate-scan',
    'english-scan-halftone-noise',
    'latin-layer-grid',
    'column-pages',
}  # default font draws no CJK and no breves, and its text is too small to OCR
LATIN_CASES = {
    'ocr-layer-missing-marks',
    'ocr-layer-matching',
    'ocr-layer-marks-on-one-page',
}  # scored with Tesseract's script/Latin model


def tesseract_langs():
    """The models `tesseract --list-langs` shows, as intake.py reads them (empty if Tesseract is missing)."""
    try:
        return {
            x.strip()
            for x in subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True).stdout.split('\n')[
                1:
            ]
            if x.strip()
        }
    except OSError:
        return set()


def ocr_layer_details(j):
    """intake's OCR-layer test in one line: its verdict and each sample page's score or why it was not scored."""
    ol = j.get('ocr_layer_test')
    if not ol:
        return 'no OCR-layer test in intake.json (no page counted as an OCR layer)'
    pages = '; '.join(
        f'p{r["page"]}: '
        + (f'cer {r["cer"]} ({r.get("model")})' if 'cer' in r else r.get('reason') or r.get('verdict', ''))
        for r in ol.get('pages') or []
    )
    return (
        f'verdict {ol.get("verdict")}, median cer {ol.get("median_cer")}'
        + (f', diacritics {ol["diacritics"]}' if ol.get('diacritics') else '')
        + f'; {pages}'
    )


EN = 'This page is a scanned test page with a few lines of plain English text on it.'
JA = 'これは試験用の日本語の文章です。縦書きと横書きの両方を確認します。'
KO = '이것은 시험용 한국어 문장입니다. 가로쓰기와 세로쓰기를 확인합니다.'
RO = "Sŏngwŏn met Hŏ Chŏk and Pak Yŏng-man in Ch'ŏngju; Wŏllyang wrote to Kŭmsŏng."  # McCune-Reischauer breves
RO_PLAIN = "Songwon met Ho Chok and Pak Yong-man in Ch'ongju; Wollyang wrote to Kumsong."
ZH = [
    '春天來了，山上的花都開了。',
    '村裡的孩子們跑到河邊玩水。',
    '老人坐在樹下講古老的故事。',
    '市場上有新鮮的魚和青菜。',  # the test's own
    '今年的雨水比去年多一些。',
    '學校後面有一片安靜的竹林。',
    '他每天早上騎車去城裡工作。',
    '晚上大家一起吃飯聊天。',  #   text (#121): a
    '這條路通往東邊的小港口。',
    '冬天的風很冷，要多穿衣服。',
    '書店裡擺滿了各種新書。',
    '她寫信告訴朋友家裡的近況。',  #   page of Chinese
    '遠處傳來寺廟的鐘聲。',
    '田裡的稻子快要成熟了。',
    '火車站前面總是很熱鬧。',
    '我們明年想去南方旅行。',
]  #   with no line twice
ZH_SHORT = '春天的山上開滿了紅色花朵'  # a short Chinese page: one line of 12 different characters (review 04 M3)
W_IN, H_IN, DPI = 6, 8, 300


def text_image(text, lines=12, vertical=False, size=44):
    """A white page image with the text drawn in black, horizontally or in vertical columns right to left. A list of
    texts is drawn line by line in turn (horizontal only)."""
    w, h = W_IN * DPI, H_IN * DPI
    img = Image.new('L', (w, h), 255)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, size) if FONT else ImageFont.load_default()
    if not vertical:
        for k in range(lines):
            d.text(
                (150, 150 + k * int(size * 1.8)),
                text[k % len(text)] if isinstance(text, list) else text,
                fill=0,
                font=f,
            )
    else:
        per_col = (h - 300) // int(size * 1.15)
        chars = list(text * 4)
        x = w - 200
        while chars and x > 150:
            for j in range(per_col):
                if not chars:
                    break
                d.text((x, 150 + j * int(size * 1.15)), chars.pop(0), fill=0, font=f)
            x -= int(size * 1.9)
    return img


def column_page(k):
    """A page printed in two columns, three paragraphs in each (made-up words, others for each k): (its text layer, its scan)."""
    words = 'harbor road island season water market teacher letter garden boat winter stone river paper evening village'.split()
    img = Image.new('L', (W_IN * DPI, H_IN * DPI), 255)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 38) if FONT else ImageFont.load_default()
    layer = '3 Tr\n'
    for side, x, breaks in (('Left', 40, (9, 22)), ('Right', 226, (14, 27))):
        y = 60
        for n in range(36):
            if n in breaks:
                y += 14
            t = f'{side} ' if n == 0 or n in breaks else ''
            while len(t) < 28:
                k = (k * 7 + 3) % 9973
                t += words[k % 16] + ' '
            layer += f'BT /F1 9 Tf {x} {H_IN * 72 - y - 9} Td ({t.strip()}) Tj ET\n'
            d.text((x * DPI / 72, y * DPI / 72), t.strip(), fill=0, font=f)
            y += 12
    return layer, img


def paragraphs_read(path, pages):
    """The column each paragraph of these pages starts in ('Left' or 'Right', its first word), page by page, in the order of the tag tree."""
    from lib import colorder

    return [
        [side for t in page.tags for side in ('Left', 'Right') if t.text.startswith(side)]
        for _, page in sorted(colorder.look(path, pages).items())
    ]


def image_xobject(pdf, img):
    return pikepdf.Stream(
        pdf,
        zlib.compress(img.tobytes()),
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=img.width,
        Height=img.height,
        ColorSpace=pikepdf.Name.DeviceGray,
        BitsPerComponent=8,
        Filter=pikepdf.Name.FlateDecode,
    )


def new_page(pdf, content, images=(), font=False, size=None, font_name='Helvetica'):
    res = pikepdf.Dictionary()
    if images:
        res.XObject = pikepdf.Dictionary({f'/Im{i}': image_xobject(pdf, im) for i, im in enumerate(images)})
    if font:
        res.Font = pikepdf.Dictionary(
            F1=pikepdf.Dictionary(
                Type=pikepdf.Name.Font,
                Subtype=pikepdf.Name.Type1,
                BaseFont=pikepdf.Name('/' + font_name),
                Encoding=pikepdf.Name.WinAnsiEncoding,
            )
        )
    page = pikepdf.Dictionary(
        Type=pikepdf.Name.Page,
        MediaBox=[0, 0, *(size or (W_IN * 72, H_IN * 72))],
        Resources=res,
        Contents=pikepdf.Stream(pdf, content.encode('latin-1')),
    )
    pdf.pages.append(pikepdf.Page(page))
    return pdf.pages[-1]


FULL_IMAGE = f'q {W_IN * 72} 0 0 {H_IN * 72} 0 0 cm /Im0 Do Q\n'
TEXT_LINES = ''.join(f'BT /F1 11 Tf 72 {H_IN * 72 - 80 - k * 16} Td ({EN}) Tj ET\n' for k in range(20))


def tree(pdf, page, kind, markinfo, alts=()):
    """A tag tree on a one-page PDF: 'doc-part' (Document > Part holding MCID 0), 'figures' (Figures holding MCIDs
    0, 1 … with these /Alt) or 'full' (Document > P holding MCID 0)."""
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    kids, leaves = [], []
    if kind == 'figures':
        for i, alt in enumerate(alts):
            e = pdf.make_indirect(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.StructElem,
                    S=pikepdf.Name.Figure,
                    P=doc,
                    Pg=page.obj,
                    K=i,
                    Alt=pikepdf.String(alt),
                )
            )
            kids.append(e)
            leaves.append(e)
    else:
        e = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name('/Part' if kind == 'doc-part' else '/P'),
                P=doc,
                Pg=page.obj,
                K=0,
            )
        )
        kids.append(e)
        leaves.append(e)
    doc.K = pikepdf.Array(kids)
    root.K = doc
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Array(leaves)])))
    page.obj.StructParents = 0
    pdf.Root.StructTreeRoot = root
    if markinfo is not None:
        pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=markinfo)


def build(out):
    os.makedirs(out, exist_ok=True)
    made = {}

    def save(name, pdf):
        p = os.path.join(out, f'{name}.pdf')
        pdf.save(p)
        made[name] = p

    en_img = text_image(EN)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + 'BT /F1 12 Tf 72 72 Td ( ) Tj ET\n', [en_img], font=True)
    save('empty-text-over-scan', pdf)
    pdf = pikepdf.new()
    new_page(pdf, 'BT /F1 12 Tf 72 72 Td ( ) Tj ET\n', font=True)
    save('empty-text-no-image', pdf)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + '3 Tr\n' + TEXT_LINES, [en_img], font=True)
    save('ocr-layer', pdf)
    pdf = pikepdf.new()
    new_page(pdf, TEXT_LINES, font=True)
    save('text-page', pdf)
    body = '/P <</MCID 0>> BDC\n' + TEXT_LINES + 'EMC\n'
    pdf = pikepdf.new()
    pg = new_page(pdf, body.replace('/P <<', '/Part <<'), font=True)
    tree(pdf, pg, 'doc-part', None)
    save('tree-document-part', pdf)
    pdf = pikepdf.new()
    pg = new_page(pdf, body, font=True)
    tree(pdf, pg, 'full', False)
    save('tree-full-marked-false', pdf)
    pdf = pikepdf.new()
    pg = new_page(pdf, body, font=True)
    tree(pdf, pg, 'full', True)
    save('tree-full', pdf)
    pic = Image.new('L', (600, 400), 200)
    ImageDraw.Draw(pic).ellipse((100, 80, 500, 320), fill=60)
    figs = (
        '/Figure <</MCID 0>> BDC q 216 0 0 144 72 360 cm /Im0 Do Q EMC\n'
        '/Figure <</MCID 1>> BDC q 72 0 0 48 300 300 cm /Im1 Do Q EMC\n'
        '/Figure <</MCID 2>> BDC q 72 0 0 48 300 200 cm /Im2 Do Q EMC\n' + ''.join(TEXT_LINES.splitlines(True)[:3])
    )
    pdf = pikepdf.new()
    pg = new_page(pdf, figs, [pic, pic, pic], font=True)
    tree(
        pdf,
        pg,
        'figures',
        True,
        ('A grey oval on a light background.', ' Decorative Element ', 'Photo of a grey oval.'),
    )
    save('tree-figures-only', pdf)

    def layer_lines(text, n=12, size=44):  # invisible text over text_image's lines, same text, same places
        return '3 Tr\n' + ''.join(
            f'BT /F1 10.5 Tf 36 {H_IN * 72 - 36 - 10.5 - k * size * 1.8 * 72 / DPI:.1f} Td ({text.replace(chr(39), chr(92) + chr(39))}) Tj ET\n'
            for k in range(n)
        )

    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + layer_lines(RO_PLAIN), [text_image(RO)], font=True)
    save('ocr-layer-missing-marks', pdf)
    pdf = pikepdf.new()
    new_page(
        pdf, FULL_IMAGE + layer_lines(RO_PLAIN, size=40), [text_image(RO_PLAIN, size=40)], font=True
    )  # size 40: the whole
    save(
        'ocr-layer-matching', pdf
    )  #   line fits the page in Noto Sans CJK too (at 44 its cut end alone counts as 5% wrong, the limit)
    pdf = (
        pikepdf.new()
    )  # #227: marks on two lines of the second page only (18): too few for the whole PDF to be flagged (5 per page)
    for lines in ([RO_PLAIN], [RO] * 2 + [RO_PLAIN] * 10, [RO_PLAIN], [RO_PLAIN]):
        new_page(pdf, FULL_IMAGE + layer_lines(RO_PLAIN, size=40), [text_image(lines, size=40)], font=True)
    save('ocr-layer-marks-on-one-page', pdf)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + layer_lines(RO_PLAIN, n=2), [text_image(RO_PLAIN)], font=True)  # 2 lines of 12:
    save('ocr-layer-too-short', pdf)  #   under 300 characters, so no page can be scored

    def lines_at(x, text, n=24):  # born-digital lines on a landscape page (11 x 8.5 in)
        return ''.join(f'BT /F1 11 Tf {x} {560 - k * 20} Td ({text} {k + 1}) Tj ET\n' for k in range(n))

    def blocks(x, side):  # three blocks per half, the gaps between them wider than the gutter,
        out = ''  #   so the tagger's xycut cuts across the page first and interleaves
        for b, top in enumerate((580, 340, 100)):
            out += ''.join(
                f'BT /F1 10 Tf {x} {top - k * 14} Td ({side} page, block {b + 1}, line {k + 1}: some words to fill the half) Tj ET\n'
                for k in range(4)
            )
        return out

    pdf = pikepdf.new()
    new_page(pdf, blocks(36, 'Left') + blocks(340, 'Right'), font=True, size=(792, 612))
    save('spread-two-up', pdf)
    pdf = pikepdf.new()
    new_page(pdf, blocks(36, 'Left') + blocks(340, 'Right'), font=True, size=(792, 612), font_name='HiddenVertOCR')
    save('spread-two-up-vertical', pdf)  # a 'Vert' font, as Acrobat's vertical OCR has: read right half first
    pdf = pikepdf.new()  # years in every running head, page numbers at the foot: only the
    for k in range(2):  #   numbers rise by 2 from spread to spread
        heads = 'BT /F1 9 Tf 60 590 Td (1994) Tj ET\nBT /F1 9 Tf 700 590 Td (1995) Tj ET\n'
        feet = f'BT /F1 9 Tf 180 20 Td ({12 + 2 * k}) Tj ET\nBT /F1 9 Tf 560 20 Td ({13 + 2 * k}) Tj ET\n'
        new_page(pdf, heads + feet + blocks(36, 'Left') + blocks(340, 'Right'), font=True, size=(792, 612))
    save('spreads-years-in-heads', pdf)
    pdf = pikepdf.new()
    new_page(
        pdf,
        lines_at(50, 'One wide column of text runs across the whole width of this landscape page, line'),
        font=True,
        size=(792, 612),
    )
    save('landscape-one-column', pdf)
    # #130: single landscape page with two columns under a spanning heading, and a rotated portrait table page
    span_hd = 'BT /F1 12 Tf 40 585 Td (A wide single-page landscape title spanning both columns of the page) Tj ET\n'
    pdf = pikepdf.new()
    new_page(pdf, span_hd + blocks(36, 'Left') + blocks(340, 'Right'), font=True, size=(792, 612))
    save('landscape-single-spanning', pdf)
    pdf = pikepdf.new()
    for _ in range(4):
        new_page(pdf, TEXT_LINES, font=True, size=(612, 792))
    pg_rot = new_page(pdf, blocks(36, 'Left') + blocks(340, 'Right'), font=True, size=(612, 792))
    pg_rot.obj.Rotate = 90
    save('rotated-portrait-table', pdf)
    ja_img, en_img2 = text_image(JA), text_image(EN)
    pdf = pikepdf.new()
    for _ in range(14):
        new_page(pdf, FULL_IMAGE, [ja_img])
    save('japanese-scan-14', pdf)
    pdf = pikepdf.new()
    for k in range(14):
        new_page(pdf, FULL_IMAGE, [ja_img if k == 12 else en_img2])
    save('english-scan-cjk-on-13', pdf)
    for name, txt, vert in (
        ('japanese-scan', JA, False),
        ('japanese-vertical-scan', JA, True),
        ('korean-scan', KO, False),
    ):
        pdf = pikepdf.new()
        new_page(pdf, FULL_IMAGE, [text_image(txt, vertical=vert)])
        save(name, pdf)
    # #127: a cover whose small-capitals font maps a capital to its lowercase letter, the true capital marked with
    # ActualText (as the sponsors' generated covers do); the tagger drops the span, intake puts it back
    pdf = pikepdf.new()
    tu = pdf.make_stream(
        b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /T def 1 begincodespacerange '
        b'<00> <FF> endcodespacerange 2 beginbfchar <4E> <006E> <20> <0020> endbfchar 1 beginbfrange <41> <4D> <0061> '
        b'endbfrange endcmap CMapName currentdict /CMap defineresource pop end end'
    )
    f1 = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name.Helvetica,
            Encoding=pikepdf.Name.WinAnsiEncoding,
            ToUnicode=tu,
        )
    )
    cover = (
        'BT /F1 28 Tf 72 500 Td (JAPAN ) Tj /Span <</ActualText (N)>> BDC (N) Tj EMC (EW) Tj ET\n'
        'BT /F1 14 Tf 72 440 Td (A BIG BOOK) Tj ET\n'
    )
    pdf.pages.append(
        pikepdf.Page(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=[0, 0, W_IN * 72, H_IN * 72],
                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=f1)),
                Contents=pikepdf.Stream(pdf, cover.encode()),
            )
        )
    )
    new_page(pdf, TEXT_LINES, font=True)
    save('cover-actualtext', pdf)
    # #127: an OCR layer that draws one letter four times on itself, in numbered list lines the tagger splits
    dup = '3 Tr\n' + ''.join(
        f'BT /F1 11 Tf 72 {500 - k * 20} Td ({k + 1}. ) Tj [(F) 611 (F) 611 (F) 611 (F)] TJ ( {EN}) Tj ET\n'
        for k in range(10)
    )  # F 611 wide
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + dup, [en_img], font=True)
    save('duplicate-letters', pdf)

    # #128: the sponsors' layout, each page one form holding the scan and its invisible OCR text: a page of text, and a
    # plate (a photo with a short caption)
    def wrapped(pdf, img, text_ops):
        font = pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name.Helvetica,
            Encoding=pikepdf.Name.WinAnsiEncoding,
        )
        form = pikepdf.Stream(
            pdf,
            (FULL_IMAGE + text_ops).encode('latin-1'),
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Form,
            BBox=[0, 0, W_IN * 72, H_IN * 72],
            Resources=pikepdf.Dictionary(
                XObject=pikepdf.Dictionary(Im0=image_xobject(pdf, img)), Font=pikepdf.Dictionary(F1=font)
            ),
        )
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Page,
                    MediaBox=[0, 0, W_IN * 72, H_IN * 72],
                    Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form)),
                    Contents=pikepdf.Stream(pdf, b'q /Fm0 Do Q'),
                )
            )
        )

    pdf = pikepdf.new()
    wrapped(pdf, en_img, layer_lines(EN))
    save('wrapped-scan', pdf)
    photo = Image.new('L', (W_IN * DPI, H_IN * DPI), 255)
    d = ImageDraw.Draw(photo)
    for k in range(0, 1400, 7):
        d.line((0, 300 + k, W_IN * DPI, 200 + k + (k % 90)), fill=40 + (k % 120), width=4)
    d.text((150, 2200), 'Plate 1. A grey field.', fill=0, font=ImageFont.truetype(FONT, 44) if FONT else None)
    pdf = pikepdf.new()
    wrapped(pdf, photo, '3 Tr\nBT /F1 10.5 Tf 36 52 Td (Plate 1. A grey field.) Tj ET\n')
    save('wrapped-plate', pdf)
    # #121: Chinese print under an English-only OCR layer (Latin noise), and the same wrapped for the redo chain
    noise = '3 Tr\n' + ''.join(
        f'BT /F1 10.5 Tf 36 {H_IN * 72 - 40 - k * 20} Td (Ii ft, & i S # * i IE iff 2 i t f n S j X 1) Tj ET\n'
        for k in range(16)
    )
    # (Latin noise with no parentheses or backslashes)
    zh_img = text_image(ZH, lines=16, size=64)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + noise, [zh_img], font=True)
    save('cjk-under-latin-layer', pdf)
    # #227: a table printed sideways on one page of a scanned book, whose OCR layer read it as if upright (letters and digits in no order)
    words = [
        'Population Births Deaths Marriages',
        'Island County Annual Report',
        'Number Percent Resident Source',
        'Table Year Total District',
    ]
    each = lambda rows: '3 Tr\n' + ''.join(
        f'BT /F1 10.5 Tf 36 {H_IN * 72 - 46.5 - k * 19:.1f} Td ({t}) Tj ET\n' for k, t in enumerate(rows)
    )
    pdf = pikepdf.new()
    for _ in range(3):
        new_page(pdf, FULL_IMAGE + each(words * 3), [text_image(words)], font=True)
    side = Image.new('L', (H_IN * DPI, W_IN * DPI), 255)
    d_ = ImageDraw.Draw(side)
    f_ = ImageFont.truetype(FONT, 40) if FONT else ImageFont.load_default()
    for k in range(12):
        d_.text((150, 150 + 80 * k), f'{words[k % 4]}   {1910 + k}   {431 + 37 * k}   {12 + k}.5', fill=0, font=f_)
    new_page(
        pdf,
        FULL_IMAGE + each(['a b c 1 d e f 2 g h i jk 3 l m n o'] * 12),
        [side.transpose(Image.ROTATE_90)],
        font=True,
    )
    save('sideways-table', pdf)
    # #227: the same page with next to no text, beside an upright page with next to no text (nothing to report) and a blank one
    pdf = pikepdf.new()
    for _ in range(3):
        new_page(pdf, FULL_IMAGE + each(words * 3), [text_image(words)], font=True)
    for im_ in (side.transpose(Image.ROTATE_90), text_image(words), Image.new('L', (W_IN * DPI, H_IN * DPI), 255)):
        new_page(pdf, FULL_IMAGE + each(['12']), [im_], font=True)
    save('sideways-little-text', pdf)
    # #227: a song printed beside its English in a scanned book (made-up lines)
    song = [
        'Ua ala ka manu nui The large bird is awake',
        'Ke kani nei ka pahu And the drum is sounding',
        'E komo i ka hale nei Come into this house',
        'Ua malu ke kula The field is quiet now',
        'He wai no ka mahina Water for the moon',
        'E hele aku kaua i uka Let us walk upland',
    ]
    pdf = pikepdf.new()
    for t in (words, song, words):
        new_page(pdf, FULL_IMAGE + each(t * (12 // len(t))), [text_image(t)], font=True)
    save('song-beside-english', pdf)
    pdf = pikepdf.new()  # #227: a scanned book with two pages in columns and one page without
    for layer, scan in (column_page(1), ('3 Tr\n' + TEXT_LINES, en_img), column_page(5)):
        new_page(pdf, FULL_IMAGE + layer, [scan], font=True)
    save('column-pages', pdf)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + noise[: noise.index('ET') + 3], [text_image([ZH_SHORT], lines=1, size=64)], font=True)
    save('cjk-short-under-latin-layer', pdf)  # review 04 M3: a short page counts by its share of different characters
    pdf = pikepdf.new()  # review 04 H2: one Chinese page among English ones whose layer matches:
    for k in range(12):  #   the layer test's 3 CJK sample pages miss it, the probe of pages whose
        if k == 7:
            new_page(pdf, FULL_IMAGE + noise, [zh_img], font=True)  # scan looks like a picture finds it (page 8:
        new_page(pdf, FULL_IMAGE + layer_lines(EN), [en_img], font=True)  # outside the layer test's sample)
    save('cjk-page-among-english-layer', pdf)
    # decision 4 (review 04): a plate intake OCRs itself, a photo with a caption long enough to keep its OCR text
    cap = [
        'Plate 2. A grey field at the edge of the village,',
        'photographed in the early morning before the',
        'workers arrived for the day.',
    ]
    plate = Image.new('L', (W_IN * DPI, H_IN * DPI), 255)
    dp = ImageDraw.Draw(plate)
    for k in range(0, 1400, 7):
        dp.line((0, 300 + k, W_IN * DPI, 200 + k + (k % 90)), fill=40 + (k % 120), width=4)
    for k, t in enumerate(cap):
        dp.text((150, 2120 + k * 70), t, fill=0, font=ImageFont.truetype(FONT, 44) if FONT else None)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE, [plate])
    save('plate-scan', pdf)
    # #120, #154: English scan with halftone grid border (no CJK) -> must plan; grid/chart under a Latin layer -> must not stop
    half = text_image(EN, lines=14, size=44)
    dh = ImageDraw.Draw(half)
    for y in range(100, H_IN * DPI - 100, 14):
        for x in range(20, 120, 14):
            dh.rectangle((x, y, x + 5, y + 5), fill=40)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE, [half])
    save('english-scan-halftone-noise', pdf)
    grid = Image.new('L', (W_IN * DPI, H_IN * DPI), 255)
    dg = ImageDraw.Draw(grid)
    for x in range(150, 1650, 70):
        dg.line((x, 200, x, 2000), fill=60, width=3)
    for y in range(200, 2001, 70):
        dg.line((150, y, 1650, y), fill=60, width=3)
    dg.text((150, 2100), 'Figure 1. Word grid chart.', fill=0, font=ImageFont.truetype(FONT, 44) if FONT else None)
    pdf = pikepdf.new()
    new_page(pdf, FULL_IMAGE + '3 Tr\nBT /F1 10.5 Tf 36 80 Td (Figure 1. Word grid chart.) Tj ET\n', [grid], font=True)
    save('latin-layer-grid', pdf)
    pdf = pikepdf.new()  # #129: 300 pages of text, too much for an 8 MB Java heap
    for _ in range(300):
        new_page(pdf, TEXT_LINES, font=True)
    save('long-text', pdf)
    return made


def reorder_saved_case(out):
    """reorder_spreads on a tagged spread whose halves are already right-first but whose columns run left to right (as a
    tagger reads them): the order must change within the half, be saved, and be what is recorded. No tagger involved."""
    import intake as I

    cols = [
        (420, 'Right half, left column'),
        (600, 'Right half, right column'),
        (60, 'Left half, left column'),
        (230, 'Left half, right column'),
    ]
    content = ''.join(
        f'/P <</MCID {k}>> BDC\n'
        + ''.join(f'BT /F1 10 Tf {x} {560 - n * 14} Td ({t} {n + 1}) Tj ET\n' for n in range(20))
        + 'EMC\n'
        for k, (x, t) in enumerate(cols)
    )
    pdf = pikepdf.new()
    pg = new_page(pdf, content, font=True, size=(792, 612))
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    els = [
        pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg.obj, K=k))
        for k in range(4)
    ]
    doc.K = pikepdf.Array(els)
    root.K = pikepdf.Array([doc])
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Array(els)])))
    pg.obj.StructParents = 0
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    path = os.path.join(out, 'reorder-saved.pdf')
    pdf.save(path)
    res, left = I.reorder_spreads(path, {'pages': [1], 'gutter': {1: 0.5}, 'rotation': {}}, True)
    with pikepdf.open(path) as p:
        d = p.Root.StructTreeRoot.K[0]
        saved = [int(e.K) for e in d.K]
    want = [1, 0, 3, 2]  # right half first, its columns right to left, then the left half
    ok = res.get(1, {}).get('reordered') is True and saved == want
    return ok, f'recorded reordered={res.get(1, {}).get("reordered")}, saved order {saved} (want {want})'


def triage(j):
    return (j.get('triage') or {}).get('pages') or {}


CASES = [  # (case, pdf, OCR_LANG, what is expected, test on intake.json)
    (
        'empty text over a scan → image-only, OCR planned',
        'empty-text-over-scan',
        None,
        'image-only p1, empty_text_pages [1], OCR planned',
        lambda j: triage(j).get('image-only') == [1]
        and j['triage'].get('empty_text_pages') == [1]
        and (j.get('plan') or {}).get('ocr_pages') == [1],
    ),
    (
        'empty text, no image → blank',
        'empty-text-no-image',
        None,
        'stopped: nothing to tag',
        lambda j: j['status'] == 'stopped' and 'nothing to tag' in j['summary'],
    ),
    (
        'invisible OCR text over a scan → ocr-layer (unchanged)',
        'ocr-layer',
        None,
        'ocr-layer p1',
        lambda j: triage(j).get('ocr-layer') == [1],
    ),
    (
        'visible text → text (unchanged)',
        'text-page',
        None,
        'text p1',
        lambda j: triage(j).get('text') == [1] and not j['triage'].get('empty_text_pages'),
    ),
    (
        'Document + Part tree, no MarkInfo → placeholder',
        'tree-document-part',
        None,
        'planned, tag_tree placeholder',
        lambda j: j['status'] == 'planned'
        and j['tag_tree']['status'] == 'placeholder'
        and j['tag_tree']['markinfo'] is None,
    ),
    (
        'Figure-only tree with alt → placeholder, alt recorded (whole-text match only)',
        'tree-figures-only',
        None,
        'placeholder; kinds publisher (real alt), placeholder (" Decorative Element "), publisher ("Photo of a grey oval."), with image boxes',
        lambda j: j['tag_tree']['status'] == 'placeholder'
        and [f['kind'] for f in j['tag_tree']['figures']] == ['publisher', 'placeholder', 'publisher']
        and all(f.get('image_box') for f in j['tag_tree']['figures']),
    ),
    (
        'full tree, Marked false → tagged (skipped)',
        'tree-full-marked-false',
        None,
        'skipped',
        lambda j: j['status'] == 'skipped' and j['tag_tree']['markinfo'] is False,
    ),
    ('full tree, Marked true → tagged (skipped)', 'tree-full', None, 'skipped', lambda j: j['status'] == 'skipped'),
    (
        'OCR layer without the breves the scan shows → diacritics CHECK',
        'ocr-layer-missing-marks',
        None,
        'OCR layer test: diacritics flagged',
        lambda j: bool((j.get('ocr_layer_test') or {}).get('diacritics'))
        and any(f['what'] == 'OCR layer: diacritics' for f in j['flags']),
    ),
    (
        'OCR layer matching its scan → usable, no CHECK',
        'ocr-layer-matching',
        None,
        'OCR layer test: usable, no OCR-layer flag',
        lambda j: (j.get('ocr_layer_test') or {}).get('verdict') == 'usable'
        and not any(f['what'].startswith('OCR layer') for f in j['flags']),
    ),
    (
        'one sample page whose OCR layer lacks marks → that page named, no diacritics CHECK (#227)',
        'ocr-layer-marks-on-one-page',
        None,
        'usable, page 2 named as a note',
        lambda j: (j.get('ocr_layer_test') or {}).get('marks_on_pages') == {'pages': [2], 'compared': 4}
        and not j['ocr_layer_test'].get('diacritics')
        and [f['check'] for f in j['flags'] if f['what'].startswith('OCR layer')] == [False],
    ),
    (
        'two printed pages side by side → spread CHECK',
        'spread-two-up',
        None,
        'spreads [1], left half first, CHECK',
        lambda j: (j.get('spreads') or {}).get('pages') == [1]
        and j['spreads'].get('order') == 'left half first'
        and any(f['what'] == 'Two printed pages per PDF page' for f in j['flags']),
    ),
    (
        'two printed pages, vertical font → spread, right half first',
        'spread-two-up-vertical',
        None,
        'spreads [1], right half first',
        lambda j: (j.get('spreads') or {}).get('pages') == [1]
        and j['spreads'].get('order', '').startswith('right half first'),
    ),
    (
        'spreads with years in the running heads → page numbers, not years',
        'spreads-years-in-heads',
        None,
        'printed 12–13, 14–15',
        lambda j: ((j.get('spreads') or {}).get('printed') or {}) == {1: '12–13', 2: '14–15'}
        or ((j.get('spreads') or {}).get('printed') or {}) == {'1': '12–13', '2': '14–15'},
    ),
    (
        'one wide column on a landscape page → not a spread',
        'landscape-one-column',
        None,
        'no spreads',
        lambda j: not j.get('spreads'),
    ),
    (
        'two columns under a spanning title on a landscape page → not a spread (#130)',
        'landscape-single-spanning',
        None,
        'no spreads',
        lambda j: not j.get('spreads'),
    ),
    (
        'rotated portrait table page in a portrait book → not a spread (#130)',
        'rotated-portrait-table',
        None,
        'no spreads',
        lambda j: not j.get('spreads'),
    ),
    (
        'OCR layer too short to score → "OCR layer not checked" CHECK, OCR text approval needed',
        'ocr-layer-too-short',
        None,
        'verdict not enough pages scored; CHECK; intake glance asks for the OCR review',
        lambda j: (j.get('ocr_layer_test') or {}).get('verdict') == 'not enough pages scored'
        and any(f['what'] == 'OCR layer not checked' and f['check'] for f in j['flags'])
        and (j.get('glance') or {}).get('ocr_layer_flagged') is True,
    ),
    (
        'Japanese scan, OCR_LANG unset → stops',
        'japanese-scan',
        None,
        'stopped: CJK text, set OCR_LANG',
        lambda j: j['status'] == 'stopped' and 'set OCR_LANG' in j['summary'],
    ),
    (
        'Japanese scan, OCR_LANG=jpn+eng → planned',
        'japanese-scan',
        'jpn+eng',
        'planned, CJK OCR needs a person',
        lambda j: j['status'] == 'planned' and any(f['what'] == 'CJK OCR: needs a person' for f in j['flags']),
    ),
    (
        'vertical Japanese scan, OCR_LANG unset → stops, suggests _vert',
        'japanese-vertical-scan',
        None,
        'stopped, vertical text likely',
        lambda j: j['status'] == 'stopped' and 'vertical' in j['summary'],
    ),
    (
        '14-page Japanese scan, OCR_LANG unset → stops after the first CJK page',
        'japanese-scan-14',
        None,
        'stopped; 1 page checked',
        lambda j: j['status'] == 'stopped' and (j.get('cjk_probe') or {}).get('pages_checked') == 1,
    ),
    (
        '14-page English scan with CJK only on page 13 → still found',
        'english-scan-cjk-on-13',
        None,
        'stopped; CJK page [13]',
        lambda j: j['status'] == 'stopped' and (j.get('cjk_probe') or {}).get('cjk_pages') == [13],
    ),
    (
        'Korean scan, OCR_LANG unset → stops, no _vert hint',
        'korean-scan',
        None,
        'stopped, no vertical hint',
        lambda j: j['status'] == 'stopped' and 'set OCR_LANG' in j['summary'] and 'vertical' not in j['summary'],
    ),
    (
        'Chinese print under a Latin-only OCR layer → stops for a re-OCR, "OCR layer: CJK missing" CHECK (#121, review 04 H2)',
        'cjk-under-latin-layer',
        None,
        'stopped: CJK text the existing OCR text lacks; CHECK; reocr_suggested cjk',
        lambda j: j['status'] == 'stopped'
        and j['summary'].startswith('CJK text the existing OCR text lacks')
        and any(f['what'] == 'OCR layer: CJK missing' and f['check'] for f in j['flags'])
        and 'cjk' in ((j.get('reocr_suggested') or {}).get('why') or []),
    ),
    (
        'a table printed sideways in a scanned book, read as if upright → listed for a person, its text left as it was (#227)',
        'sideways-table',
        None,
        'planned; CHECK on page 4 only, turned 90',
        lambda j: j['status'] == 'planned'
        and [(f['pages'], f['check']) for f in j['flags'] if f['what'] == 'OCR layer: pages printed sideways']
        == [([4], True)]
        and j['ocr_layer_test']['sideways']['pages']['4']['direction'] == 90,
    ),
    (
        'a page printed sideways whose OCR layer holds almost nothing → listed for a person; an upright one and a blank one are not (#227)',
        'sideways-little-text',
        None,
        'planned; CHECK on page 4 only, turned 90',
        lambda j: j['status'] == 'planned'
        and [
            (f['what'], f['pages'], f['check'])
            for f in j['flags']
            if 'sideways' in f['what'] or 'in pieces' in f['what']
        ]
        == [('OCR layer: sideways pages with little text', [4], True)]
        and j['ocr_layer_test']['sideways']['pages']['4']['direction'] == 90,
    ),
    (
        'a short Chinese page (12 characters) under a Latin-only OCR layer → stops for a re-OCR (review 04 M3)',
        'cjk-short-under-latin-layer',
        None,
        'stopped: CJK text the existing OCR text lacks',
        lambda j: j['status'] == 'stopped' and j['summary'].startswith('CJK text the existing OCR text lacks'),
    ),
    (
        'one Chinese page among 12 English OCR-layer pages → found by the picture-like page probe, stops (review 04 H2)',
        'cjk-page-among-english-layer',
        None,
        'stopped; found on page 8 by the picture-like probe',
        lambda j: j['status'] == 'stopped'
        and ((j.get('ocr_layer_test') or {}).get('cjk_on_images') or {}).get('pages') == [8]
        and 'picture_like_checked' in ((j.get('ocr_layer_test') or {}).get('cjk_probe') or {}),
    ),
    (
        'English scan with halftone dot border → planned, no false CJK stop (#120)',
        'english-scan-halftone-noise',
        None,
        'planned; no CJK stop',
        lambda j: j['status'] == 'planned' and not ((j.get('cjk_probe') or {}).get('cjk_pages')),
    ),
    (
        'grid chart under a Latin OCR layer → planned, no false CJK stop (#154)',
        'latin-layer-grid',
        None,
        'planned; no CJK stop',
        lambda j: j['status'] == 'planned' and not ((j.get('ocr_layer_test') or {}).get('cjk_on_images')),
    ),
]


def run_intake(pdf, out, lang, plan=True, extra=None):
    env = dict(os.environ)
    env.pop('OCR_LANG', None)
    env.pop('REOCR', None)
    env.pop('KEEP_CJK_PAGES', None)
    env.pop('REOCR_PAGES', None)
    if lang:
        env['OCR_LANG'] = lang
    env.update(extra or {})
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'intake.py'), pdf, out] + (['--plan-only'] if plan else []),
        env=env,
        capture_output=True,
        text=True,
    )
    return json.load(open(os.path.join(out, 'intake.json')))


def page_texts(path):
    import pypdfium2 as pdfium

    d = pdfium.PdfDocument(path)
    try:
        return [d[i].get_textpage().get_text_range() for i in range(len(d))]
    finally:
        d.close()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if len(args) != 1:
        sys.exit(__doc__.split('\n\n')[1])
    strict = '--strict' in sys.argv  # CI: a SKIP means a broken install, so it fails
    out = os.path.abspath(args[0])
    made = build(os.path.join(out, 'pdfs'))
    bad = good = skipped = 0
    latin = bool({'script/Latin', 'Latin'} & tesseract_langs())  # Debian/Ubuntu packages list it as "Latin"
    for k, (what, case, lang, expect, test) in enumerate(CASES, 1):
        if case in FONT_CASES and not FONT:
            skipped += 1
            print(f'SKIP  {what}  (no font for its text: install fonts-noto-cjk or set INTAKE_CASES_FONT)', flush=True)
            continue
        if case in LATIN_CASES and not latin:
            skipped += 1
            print(
                f"SKIP  {what}  (Tesseract's script/Latin model is not installed: tesseract-ocr-script-latn)",
                flush=True,
            )
            continue
        j = run_intake(made[case], os.path.join(out, 'plan', f'{k:02d}-{case}' + (f'-{lang}' if lang else '')), lang)
        ok = test(j)
        bad += not ok
        good += ok
        print(
            f'{"PASS" if ok else "FAIL"}  {what}  (expected: {expect}; got: {j["status"]}: {j.get("summary")})',
            flush=True,
        )
        if not ok and case.startswith('ocr-layer'):
            print(f'      OCR-layer test: {ocr_layer_details(j)}', flush=True)
    if FONT:  # review 06 H1: Keep at the CJK stop, intake twice with the choice stored between
        d = os.path.join(out, 'plan', 'keep-cjk-page-among-english-layer')
        j1 = run_intake(made['cjk-page-among-english-layer'], d, None)
        json.dump(
            {'pages': [8], 'by': 'Test Person', 'at': '2026-11-15T10:00:00', 'counts': {}},
            open(os.path.join(d, 'cjk_keep.json'), 'w'),
        )
        j2 = run_intake(made['cjk-page-among-english-layer'], d, None, extra={'KEEP_CJK_PAGES': '8'})
        k2 = (j2.get('ocr_layer_test') or {}).get('cjk_kept') or {}
        ok = (
            j1['status'] == 'stopped'
            and os.path.isfile(os.path.join(d, 'cjk_page_8.png'))
            and j2['status'] == 'planned'
            and not (j2.get('ocr_layer_test') or {}).get('cjk_on_images')
            and k2.get('pages') == [8]
            and k2.get('by') == 'Test Person'
            and (k2.get('counts') or {}).get('8', {}).get('cjk_distinct') is not None
            and j2['settings'].get('KEEP_CJK_PAGES') == [8]
            and any(f['what'] == 'OCR layer: CJK kept' and f.get('pages') == [8] for f in j2['flags'])
        )
        bad += not ok
        good += ok
        print(
            f'{"PASS" if ok else "FAIL"}  Chinese page among English OCR-layer pages, kept by a person (KEEP_CJK_PAGES=8) → the second intake '
            f'skips it and records it as kept  (got: {j1["status"]} → {j2["status"]}: kept {k2})',
            flush=True,
        )
    else:
        skipped += 1
        print(
            'SKIP  Keep at the CJK stop  (no font for its text: install fonts-noto-cjk or set INTAKE_CASES_FONT)',
            flush=True,
        )
    ok, got = reorder_saved_case(out)
    bad += not ok
    good += ok
    print(
        f'{"PASS" if ok else "FAIL"}  right-first spread already in half order, columns left to right → reorder saved  (got: {got})',
        flush=True,
    )
    if '--full' in sys.argv:
        if (
            not shutil.which('ocrmypdf') or not FONT
        ):  # real OCR of the drawn page: a missing tool or font, not a failing case
            skipped += 1
            print(
                'SKIP  full intake on empty-text-over-scan  ('
                + (
                    'OCRmyPDF 17 is not installed'
                    if FONT
                    else 'no font: install fonts-noto-cjk or set INTAKE_CASES_FONT'
                )
                + ')',
                flush=True,
            )
        else:
            j = run_intake(
                made['empty-text-over-scan'], os.path.join(out, 'full', 'empty-text-over-scan'), None, plan=False
            )
            ok = (
                j['status'] == 'done'
                and (j.get('ocr') or {}).get('pages_with_ocr_text') == [1]
                and (j['checks'].get('empty_text_removed') or {}).get('pages') == [1]
            )
            bad += not ok
            good += ok
            print(
                f'{"PASS" if ok else "FAIL"}  full intake on empty-text-over-scan: empty text object removed, OCR text added, '
                f'auto-tagged (got: {j["status"]}: {j.get("summary")})',
                flush=True,
            )
        for case, first, before in (
            ('spread-two-up', 'Left', 3),
            ('spread-two-up-vertical', 'Right', 1),
        ):  # left-first: the tagger
            j = run_intake(
                made[case], os.path.join(out, 'full', case), None, plan=False
            )  #   interleaves the halves; right-first: it reads
            #   left then right, the reorder must turn it round
            r = ((j['checks'].get('spreads_reordered') or {}).get('pages') or {}).get('1') or {}
            with pikepdf.open(os.path.join(out, 'full', case, 'intake.pdf')) as p:
                import pdfplumber, intake as I

                st = p.Root.StructTreeRoot
                doc_el = st.K[0] if isinstance(st.K, pikepdf.Array) else st.K
                with pdfplumber.open(os.path.join(out, 'full', case, 'intake.pdf')) as pl:
                    by = {}
                    for c in pl.pages[0].chars:
                        if c.get('mcid') is not None:
                            by.setdefault(c['mcid'], []).append(c['text'])

                def text_of(e):
                    k = e.get('/K')
                    ks = list(k) if isinstance(k, pikepdf.Array) else [k]
                    return ''.join(
                        ''.join(by.get(int(x), []))
                        if isinstance(x, int)
                        else text_of(x)
                        if isinstance(x, pikepdf.Dictionary)
                        else ''
                        for x in ks
                    )

                first_text = next((t for t in (text_of(e) for e in doc_el.K) if t.strip()), '')
            ok = (
                j['status'] == 'done'
                and r.get('switches_before', 0) >= before
                and r.get('switches_after', 9) <= 1
                and r.get('reordered')
                and first_text.startswith(first)
                and not j['checks']['spreads_reordered'].get('pixels_differ')
            )
            bad += not ok
            good += ok
            print(
                f'{"PASS" if ok else "FAIL"}  full intake on {case}: '
                + (
                    'the tagger interleaves the halves, the reorder reads the left half first'
                    if first == 'Left'
                    else 'the reorder puts the right half first'
                )
                + f' (got: {j["status"]}: switches {r.get("switches_before")} → {r.get("switches_after")}, first element "{first_text[:30]}")',
                flush=True,
            )
        for case in ('tree-document-part', 'tree-figures-only'):
            j = run_intake(made[case], os.path.join(out, 'full', case), None, plan=False)
            ok = j['status'] == 'done' and not any(
                (j['checks'].get('placeholder_tree_removed') or {}).get(k) for k in ('pixels_differ', 'text_differs')
            )
            if ok:
                with pikepdf.open(os.path.join(out, 'full', case, 'intake.pdf')) as p:
                    import intake as I

                    st, info = I.tag_status(p)
                    ok = st == 'tagged'
            bad += not ok
            good += ok
            print(
                f'{"PASS" if ok else "FAIL"}  full intake on {case}: old tree set aside, auto-tagged with text structure '
                f'(got: {j["status"]}: {j.get("summary")})',
                flush=True,
            )
    if '--full' in sys.argv:  # #127, #128, #121, #129: the real tagger and OCRmyPDF
        full_new = [
            (
                'cover with ActualText small capitals: the span the tagger drops is put back, the text check passes (#127)',
                'cover-actualtext',
                None,
                {},
                lambda j: j['status'] == 'done'
                and (j['checks'].get('actualtext_restored') or {}).get('spans', 0) >= 1
                and not (j['checks'].get('after_autotag') or {}).get('text_differs'),
            ),
            (
                'OCR layer drawing a letter four times on itself: no stop (#127; read differently, drawn the same, if PDFium differs)',
                'duplicate-letters',
                None,
                {},
                lambda j: j['status'] == 'done' and not (j['checks'].get('after_autotag') or {}).get('text_differs'),
            ),
            (
                'wrapped page of text with an OCR layer: its scan becomes decoration (#128)',
                'wrapped-scan',
                None,
                {},
                lambda j: j['status'] == 'done' and (j.get('page_scans') or {}).get('marked_decoration') == [1],
            ),
            (
                'wrapped plate with a one-line caption: its scan stays a figure (#128)',
                'wrapped-plate',
                None,
                {},
                lambda j: j['status'] == 'done'
                and list(((j.get('page_scans') or {}).get('kept_as_figure') or {}).keys()) == ['1'],
            ),
            (
                'a song printed beside its English in a scanned book: its page is listed for a person, the others are not (#227)',
                'song-beside-english',
                None,
                {},
                lambda j: j['status'] == 'done'
                and j.get('hawaiian_beside_english') == [2]
                and [f['pages'] for f in j['flags'] if f['what'] == 'Hawaiian beside English'] == [[2]],
            ),
            (
                'pages of a scanned book printed in columns: read down the left column, then the right (#227)',
                'column-pages',
                None,
                {},
                lambda j: j['status'] == 'done'
                and (j.get('column_order') or {}).get('moved') == [1, 3]
                and not j['column_order'].get('left')
                and paragraphs_read(os.path.join(out, 'full', 'column-pages', 'intake.pdf'), [1, 3])
                == [['Left'] * 3 + ['Right'] * 3] * 2,
            ),
            (
                'Chinese print under a Latin layer, REOCR=1 OCR_LANG=chi_tra+eng: layer replaced, page pixel-identical, old layer kept (#121)',
                'cjk-under-latin-layer',
                'chi_tra+eng',
                {'REOCR': '1'},
                lambda j: j['status'] == 'done'
                and (j.get('ocr') or {}).get('reocr_pages') == [1]
                and not (j['checks'].get('after_ocr') or {}).get('pixels_differ')
                and (j.get('reocr') or {}).get('old_text_file') == 'old_ocr_layer.json.gz',
            ),
            (
                'a plate intake OCRs itself, with a three-line caption: its scan stays a figure (review 04, decision 4)',
                'plate-scan',
                None,
                {},
                lambda j: j['status'] == 'done'
                and (j.get('ocr') or {}).get('pages_with_ocr_text') == [1]
                and list(((j.get('ocr') or {}).get('scan_images_kept_as_figure') or {}).keys()) == ['1']
                and not (j.get('ocr') or {}).get('scan_images_marked_decoration'),
            ),
            (
                'redo chain on a wrapped scan, REOCR=1: redo, auto-tag, then the scan becomes decoration (#121 with #128)',
                'wrapped-scan',
                None,
                {'REOCR': '1'},
                lambda j: j['status'] == 'done'
                and (j.get('ocr') or {}).get('mode') == 'redo'
                and (j.get('page_scans') or {}).get('marked_decoration') == [1],
            ),
            (
                'the tagger with a forced tiny heap (300 pages, 8 MB): a plain out-of-memory stop (#129)',
                'long-text',
                None,
                {'JAVA_TOOL_OPTIONS': '-Xmx8m'},
                lambda j: j['status'] == 'failed' and 'ran out of memory' in (j.get('summary') or ''),
            ),
        ]
        for what, case, lang, extra, test in full_new:
            if not shutil.which('ocrmypdf') or (case in FONT_CASES and not FONT):
                skipped += 1
                print(f'SKIP  full intake: {what}  (OCRmyPDF or a font for its text is missing)', flush=True)
                continue
            j = run_intake(
                made[case],
                os.path.join(out, 'full', case + ('-' + '-'.join(f'{k}' for k in extra) if extra else '')),
                lang,
                plan=False,
                extra=extra,
            )
            ok = test(j)
            bad += not ok
            good += ok
            print(
                f'{"PASS" if ok else "FAIL"}  full intake: {what}  (got: {j["status"]}: {j.get("summary")})', flush=True
            )
        # #227: the stop, then the person's answer in the same folder: only the chosen pages, or the whole book without a kept page
        case = 'cjk-page-among-english-layer'
        for what, n, extra, read in (
            ('a chosen selection: pages 7 to 9 only', 'pages', {'REOCR_PAGES': '7-9'}, [7, 8, 9]),
            ('the whole book except page 8, which a person kept', 'kept', {'REOCR': '1', 'KEEP_CJK_PAGES': '8'}, None),
        ):
            if not shutil.which('ocrmypdf') or not FONT:
                skipped += 1
                print(
                    f'SKIP  full intake after the CJK stop: {what}  (OCRmyPDF or a font for its text is missing)',
                    flush=True,
                )
                continue
            o = os.path.join(out, 'full', f'{case}-{n}')
            run_intake(made[case], o, None)
            j = run_intake(made[case], o, 'chi_tra+eng', plan=False, extra=extra)
            got = (j.get('ocr') or {}).get('reocr_pages') or []
            rr = j.get('reread') or {}
            ok = (
                j['status'] == 'done'
                and bool(got)
                and (got == read if read else 8 not in got and rr.get('kept') == [8] and rr.get('scope') == 'book')
                and not (j['checks'].get('after_ocr') or {}).get('pixels_differ')
            )
            if ok:
                a, b = page_texts(made[case]), page_texts(os.path.join(o, 'intake.pdf'))
                ok = len(a) == len(b) and all(a[i] == b[i] for i in range(len(a)) if i + 1 not in got)
                if read:
                    ok = (
                        ok
                        and rr.get('left') == len(a) - 3
                        and not rr.get('not_repaired')
                        and sum('\u4e00' <= c <= '\u9fff' for c in b[7]) > 10
                    )
            bad += not ok
            good += ok
            print(
                f'{"PASS" if ok else "FAIL"}  full intake after the CJK stop: {what}; every other page keeps its text  (got: {j["status"]}: {j.get("summary")}; read again: {got})',
                flush=True,
            )
    print(
        f'{good} passed, {bad} failed, {skipped} skipped'
        + (' (see the SKIP lines for what is missing)' if skipped else '')
        + (' (--strict: skips count as failures)' if strict and skipped else '')
    )
    sys.exit(1 if bad or (strict and skipped) else 0)


if __name__ == '__main__':
    main()
