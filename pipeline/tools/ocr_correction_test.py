"""ocr_correction_test.py: makes docs/ocr-correction-test.pdf, the test page for corrected OCR text (#224). No model, no cost, no book.

    python3 tools/ocr_correction_test.py [OUT.pdf]          (default: ../docs/ocr-correction-test.pdf)

Two pages of made-up text, each a picture of a printed page over a hidden OCR text layer: page 1's is shaped as another program's (a
standard font, whole lines in one operator, words placed one by one), page 2's as OCRmyPDF's (a form, a blank font, one operator a word).
Every numbered line prints one word and holds another: the word was put in by the pipeline's own steps, a person's correction (apply.py
ocr_corrections) or an AI reading (ocr_words), so whoever listens, searches or copies knows at once which text the program used. CASES is
the list; the table in docs/review-ocr.md ("Testing on Windows") is the same list, and tests/test_ocr_correction_pdf.py holds the two and
the PDF together. The same input gives the same bytes.
"""

import json, os, shutil, subprocess, sys, tempfile
import pikepdf
from pikepdf import Array as A, Dictionary as D, Name as N, String as S

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
from lib import pikeloops  # noqa: F401,E402

OUT = os.path.join(os.path.dirname(PIPE), 'docs', 'ocr-correction-test.pdf')

# (line, what is tested, the word as printed, the word a reader should give, how it gets there)
CASES = [
    (1, 'A corrected word', 'window', 'monkey', 'word'),
    (2, 'A corrected word that stays in two pieces', 'winter', 'guitar', 'pieces'),
    (3, 'A much shorter word', 'refrigerator', 'cat', 'word'),
    (4, 'A much longer word', 'tea', 'photosynthesis', 'word'),
    (5, 'A word the OCR missed, with a gap for it', 'lemon', 'elephant', 'gap'),
    (6, 'A word the OCR missed, with no gap', 'lamp', 'umbrella', 'no gap'),
    (7, 'A Hawaiian word', 'island', 'Hawaiʻi', 'word'),
    (8, 'A Japanese word', '山川', '日本', 'cjk'),
    (9, 'A word the AI read', 'butter', 'helicopter', 'ai'),
    (10, 'A word that gets spoken text', 'pencil', 'volcano', 'spoken'),
    (11, 'A corrected word', 'garden', 'rocket', 'word'),
    (12, 'A corrected word that stays in two pieces', 'carpet', 'dragon', 'pieces'),
    (13, 'A much shorter word', 'neighborhood', 'fox', 'word'),
    (14, 'A much longer word', 'ink', 'thunderstorm', 'word'),
    (15, 'A word the OCR missed, with a gap for it', 'spoon', 'kangaroo', 'gap'),
    (16, 'A word the OCR missed, with no gap', 'ladder', 'crocodile', 'no gap'),
    (17, 'A Hawaiian word', 'flower', 'ʻohana', 'word'),
    (18, 'A Japanese word', '川山', '東京', 'cjk'),
    (19, 'A word the AI read', 'pillow', 'astronaut', 'ai'),
]
SPLIT = 10  # lines 1 to 10 are on page 1
HEAD = ['Test Page: Corrected OCR Text', 'Test Page, Continued']
INTRO = [
    'This is a test page. All of its text is made up.',
    'On each numbered line, the word you hear is not the word you see.',
    'The list of words is in the manual, under "Testing on Windows".',
]
FS, DPI, LEFT = 15, 200, 72
AHEAD = {6: 'blue', 16: 'old'}  # the word before a missed word that left no gap: the OCR took both for one


def line(n, word):
    return ['%d.' % n, 'The', 'word', 'is', *([AHEAD[n]] if n in AHEAD else []), word, 'here.']


def lines(page):
    """[(role, y, printed words, case or None)]"""
    out = [('H1' if not page else 'H2', 720, HEAD[page].split(), None)] + [
        ('P', 690 - 22 * k, t.split(), None) for k, t in enumerate(INTRO if not page else [])
    ]
    cases = [c for c in CASES if (c[0] > SPLIT) == bool(page)]
    return out + [('P', (600 if not page else 680) - 44 * k, line(c[0], c[2]), c) for k, c in enumerate(cases)]


# ------------------------------------------------------------------ the picture
def strokes(d, ch, x, y, s):
    """山 and 川 in straight lines: Pillow's own font has no Japanese."""
    w = max(2, round(s / 14))
    at = lambda *ps: [(x + s * a, y + s * b) for a, b in ps]
    for ps in {
        '山': [((0.5, 0.08), (0.5, 0.9)), ((0.12, 0.38), (0.12, 0.9), (0.88, 0.9), (0.88, 0.38))],
        '川': [((0.15, 0.1), (0.15, 0.92)), ((0.5, 0.15), (0.5, 0.85)), ((0.85, 0.1), (0.85, 0.92))],
    }[ch]:
        d.line(at(*ps), fill=0, width=w, joint='curve')


def picture(page):
    """(the page as a one-bit picture, [[(word, left, right)] for each of its lines]), the places in points."""
    from PIL import Image, ImageDraw, ImageFont

    px = DPI / 72
    im = Image.new('L', (round(612 * px), round(792 * px)), 255)
    d = ImageDraw.Draw(im)
    f = ImageFont.load_default(FS * px)
    at = []
    for _role, y, words, _c in lines(page):
        x, row = LEFT, []
        for w in words:
            if w[0] in '山川':
                for k, ch in enumerate(w):
                    strokes(d, ch, (x + k * FS) * px, (792 - y - FS * 0.85) * px, FS * px)
                wide = FS * len(w)
            else:
                d.text((x * px, (792 - y) * px), w, font=f, fill=0, anchor='ls')
                wide = f.getlength(w) / px
            row.append((w, round(x, 2), round(x + wide, 2)))
            x += wide + 5
        at.append(row)
    return im.point(lambda v: 255 * (v > 140)).convert('1'), at


# ------------------------------------------------------------------ the OCR's text: what it read, and where
def read_words(row, case):
    """The line as the OCR read it: [(text, left, right)]. A missed word is not in it; with no gap, the word before it takes its room too."""
    if not case or case[4] not in ('gap', 'no gap'):
        return row
    k = next(k for k, w in enumerate(row) if w[0] == case[2])
    return (
        row[: k - 1]
        + [(row[k - 1][0], row[k - 1][1], row[k][2] if case[4] == 'no gap' else row[k - 1][2])]
        + row[k + 1 :]
    )


def other_program(pdf, rows):
    """Page 1: a standard font, a line in one operator with kerns between its words; the special lines word by word, each placed."""
    from pdfminer.fontmetrics import FONT_METRICS

    wide = lambda t: sum(FONT_METRICS['Helvetica'][1][c] for c in t) * FS / 1000
    num = lambda v: '%g' % round(v, 2)
    cid = pdf.make_indirect(
        D(
            Type=N.Font,
            Subtype=N.CIDFontType0,
            BaseFont=N('/HeiseiMin-W3'),
            CIDSystemInfo=D(Registry=S('Adobe'), Ordering=S('Japan1'), Supplement=2),
            DW=1000,
            FontDescriptor=pdf.make_indirect(
                D(
                    Type=N.FontDescriptor,
                    FontName=N('/HeiseiMin-W3'),
                    Flags=4,
                    FontBBox=A([0, -120, 1000, 880]),
                    ItalicAngle=0,
                    Ascent=880,
                    Descent=-120,
                    CapHeight=700,
                    StemV=80,
                )
            ),
        )
    )
    ja = pdf.make_indirect(
        D(
            Type=N.Font,
            Subtype=N.Type0,
            BaseFont=N('/HeiseiMin-W3'),
            Encoding=N('/Identity-H'),
            DescendantFonts=A([cid]),
            ToUnicode=pdf.make_stream(cmap({c: k for k, c in enumerate('山川', 1)})),
        )
    )
    fonts = D(
        F1=pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)), F2=ja
    )
    body, runs = [], []  # runs: [(line, language or None)], one for each marked content
    for n, (role, y, row, case) in enumerate(rows):
        words = read_words(row, case)
        how = case[4] if case else ''
        mark = (
            lambda lang=None: runs.append((n, lang)) or f'/{role if not lang else "Span"} <</MCID {len(runs) - 1}>> BDC'
        )
        out = [f'BT /F1 {FS} Tf 3 Tr']
        if how in ('', 'word', 'ai'):
            parts = []
            for k, (w, x, _r) in enumerate(words):
                parts.append(f'({w}{" " * (k + 1 < len(words))})')
                if k + 1 < len(words):
                    parts.append(num((wide(w + ' ') - (words[k + 1][1] - x)) * 1000 / FS))
            out += [f'1 0 0 1 {num(words[0][1])} {y} Tm', mark(), f'[{" ".join(parts)}] TJ EMC']
        else:
            is_ja = lambda w: w[0] in '山川'
            open_ = None
            for w, x, r in words:
                if is_ja(w) != open_:
                    out += ['EMC'] * (open_ is not None) + [mark('ja' if is_ja(w) else None)]
                    open_ = is_ja(w)
                out.append(f'1 0 0 1 {num(x)} {y} Tm')
                if is_ja(w):
                    out.append(f'/F2 {FS} Tf <{"".join("%04X" % ("山川".index(c) + 1) for c in w)}> Tj /F1 {FS} Tf')
                elif how == 'pieces' and w == case[2]:
                    out.append(f'({w[:3]}) Tj ({w[3:]} ) Tj')
                elif how == 'spoken' and w == case[2]:
                    out.append(
                        f'[({w}) {num(wide(w) * 1000 / FS)}] TJ'
                    )  # the pen goes back to where the word began: nothing there to write a word into
                elif how == 'no gap' and w == AHEAD[case[0]]:
                    out.append(f'{num(100 * (r - x + 5) / wide(w + " "))} Tz ({w} ) Tj 100 Tz')
                else:
                    out.append(f'({w} ) Tj')
            out.append('EMC')
        body.append(' '.join(out) + ' ET')
    return fonts, '\n'.join(body), runs


def cmap(codes):
    return (
        '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo\n<</Registry (Adobe)\n/Ordering (UCS)\n/Supplement 0\n>> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n'
        f'1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n{len(codes)} beginbfchar\n'
        + ''.join(f'<{k:04X}> <{ord(c):04X}>\n' for c, k in codes.items())
        + 'endbfchar\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
    ).encode()


def ocrmypdf(pdf, rows):
    """Page 2: OCRmyPDF's shape: a blank font with a code for each character, each word with its space its own operator and its own marked content."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    import io

    chars = sorted({c for r in rows for w in r[2] for c in w[0] + ' '})
    codes = {c: k for k, c in enumerate(chars, 1)}
    names = ['.notdef'] + [f'g{k}' for k in range(1, len(chars) + 1)]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({})
    fb.updateHead(created=0x7C259DC0, modified=0x7C259DC0)  # fixed dates: the same bytes every time
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((400, 500))
    pen.closePath()
    box = pen.glyph()
    fb.setupGlyf({n: box for n in names})
    fb.setupHorizontalMetrics({n: (500, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({'familyName': 'TestOCR', 'styleName': 'Regular'})
    fb.setupOS2()
    fb.setupPost()
    b = io.BytesIO()
    fb.save(b)
    desc = pdf.make_indirect(
        D(
            Type=N.FontDescriptor,
            FontName=N('/TestOCR'),
            Flags=4,
            FontBBox=A([0, -200, 1000, 800]),
            ItalicAngle=0,
            Ascent=800,
            Descent=-200,
            CapHeight=700,
            StemV=80,
            FontFile2=pdf.make_stream(b.getvalue()),
        )
    )
    cid = pdf.make_indirect(
        D(
            Type=N.Font,
            Subtype=N.CIDFontType2,
            BaseFont=N('/TestOCR'),
            CIDSystemInfo=D(Registry=S('Adobe'), Ordering=S('Identity'), Supplement=0),
            FontDescriptor=desc,
            DW=500,
            CIDToGIDMap=pdf.make_stream(b''.join(k.to_bytes(2, 'big') for k in range(len(chars) + 1))),
        )
    )
    fonts = D(
        F1=pdf.make_indirect(
            D(
                Type=N.Font,
                Subtype=N.Type0,
                BaseFont=N('/TestOCR'),
                Encoding=N('/Identity-H'),
                DescendantFonts=A([cid]),
                ToUnicode=pdf.make_stream(cmap(codes)),
            )
        )
    )
    show = lambda t: '<' + ''.join(f'{codes[c]:04X}' for c in t) + '> Tj'
    body, runs = [], []
    for n, (role, y, row, case) in enumerate(rows):
        words = read_words(row, case)
        at = words[0][1]
        out = [f'BT 3 Tr {at:g} {y} Td /F1 {FS} Tf']
        for k, (w, x, r) in enumerate(words):
            if x != at:
                out.append(f'{x - at:.2f} 0 Td')
                at = x
            nxt = words[k + 1][1] if k + 1 < len(words) and case and case[4] != 'gap' else r + 5
            ja = w[0] in '山川'
            two = case and case[4] == 'pieces' and w == case[2]
            out.append(
                f'{(nxt - x) / ((len(w) + 1) * FS / 2) * 100:.2f} Tz /{"Span" if ja else role} <</MCID {len(runs)}>> BDC '
                + (f'{show(w[:3])} {show(w[3:] + " ")}' if two else show(w + ' '))
                + ' EMC'
            )
            runs.append((n, 'ja' if ja else None))
        body.append(' '.join(out) + ' ET')
    return fonts, '\n'.join(body), runs


# ------------------------------------------------------------------ the PDF
def source(path):
    """The two pages as an OCR program would leave them, tagged: the words of the picture, no correction yet."""
    pdf = pikepdf.new()
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root, K=A([])))
    nums = []
    for page in (0, 1):
        im, at = picture(page)
        rows = [(role, y, row, c) for (role, y, _w, c), row in zip(lines(page), at)]
        fonts, text, runs = (ocrmypdf if page else other_program)(pdf, rows)
        scan = pdf.make_stream(im.tobytes())
        scan.Type = N.XObject
        scan.Subtype = N.Image
        scan.Width, scan.Height = im.size
        scan.BitsPerComponent = 1
        scan.ColorSpace = N.DeviceGray
        body = b'/Artifact BMC q 612 0 0 792 0 0 cm /Im0 Do Q EMC\n'
        res = D(XObject=D(Im0=scan))
        fx = None
        if page:
            fx = pdf.make_stream(text.encode('ascii'))
            fx.Type = N.XObject
            fx.Subtype = N.Form
            fx.BBox = A([0, 0, 612, 792])
            fx.Resources = D(Font=fonts)
            fx.StructParents = 2
            res.XObject.OCR = fx
            body += b'q /OCR Do Q\n'
        else:
            res.Font = fonts
            body += text.encode('ascii')
        pdf.pages.append(
            pikepdf.Page(
                D(
                    Type=N.Page,
                    MediaBox=A([0, 0, 612, 792]),
                    Resources=res,
                    StructParents=page,
                    Tabs=N.S,
                    Contents=pdf.make_stream(body),
                )
            )
        )
        pg = pdf.pages[page].obj
        tags, parents = {}, []
        for k, (n, lang) in enumerate(runs):
            if n not in tags:
                tags[n] = pdf.make_indirect(D(Type=N.StructElem, S=N('/' + rows[n][0]), P=doc, Pg=pg, K=A([])))
                doc.K.append(tags[n])
            ref = D(Type=N.MCR, MCID=k, Pg=pg, **({'Stm': fx} if page else {}))
            e = tags[n]
            if lang:
                e = pdf.make_indirect(D(Type=N.StructElem, S=N.Span, P=tags[n], Pg=pg, Lang=S(lang), K=A([])))
                tags[n].K.append(e)
            e.K.append(ref)
            parents.append(e)
        nums += [page, A([] if page else parents)] + ([2, A(parents)] if page else [])
    root.K = A([doc])
    root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
    root.ParentTreeNextKey = 3
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = S('en-US')
    pdf.Root.ViewerPreferences = D(DisplayDocTitle=True)
    pdf.docinfo['/Title'] = HEAD[0]
    with pdf.open_metadata(set_pikepdf_as_editor=False) as m:
        m['dc:title'] = HEAD[0]
    pdf.save(path, deterministic_id=True, compress_streams=True)


def corrections(src, reads):
    """What the review page saves for the two pages: the reviewer's words typed into the text with the AI's readings in it."""
    from review import ocr as O
    from lib import ocrfix

    t = O.Text(src)
    out = []
    for page in (1, 2):
        base = t.flow(page)
        start = text = base
        for a, b in reads.items():
            start = text = text.replace(a, b)
        for n, _what, printed, heard, how in CASES:
            if (n > SPLIT) != (page == 2) or how == 'ai':
                continue
            a, b = (
                (f'{n}. The word is ', f'{n}. The word is {heard} ')
                if how == 'gap'
                else (f'{n}. The word is {AHEAD[n]} ',) * 2
                if how == 'no gap'
                else (f'{n}. The word is {printed} ', f'{n}. The word is {heard} ')
            )
            if how == 'no gap':
                b += heard + ' '
            if text.count(a) != 1:
                raise SystemExit(f'page {page}, line {n}: "{a}" is not in the text:\n{text}')
            text = text.replace(a, b)
        out.append(
            {
                'page': page,
                'base': base,
                'start': start,
                'text': text,
                'reviewer': 'Test',
                'date': '2026-12-24',
                'text_sha256': ocrfix.sha(text),
            }
        )
    t.close()
    return out


def build(out, work):
    """Makes the PDF in work and copies it to out. -> (apply.py's log, verify.py's result)."""
    src, pdf = os.path.join(work, 'source.pdf'), os.path.join(work, 'result.pdf')
    source(src)
    ai = {c[2]: c[3] for c in CASES if c[4] == 'ai'}
    j, wo = os.path.join(work, 'intake.json'), os.path.join(work, 'workorder.json')
    json.dump({'review': {'ocr_corrections': corrections(src, ai)}}, open(j, 'w'))
    json.dump(
        {
            'schema': 'workorder/0.2',
            'ocr_words': [{'id': k, 'text': a, 'reads': b, 'count': 1} for k, (a, b) in enumerate(ai.items(), 1)],
        },
        open(wo, 'w'),
    )
    for args in (['apply.py', src, wo, pdf], ['verify.py', src, pdf]):
        r = subprocess.run(
            [sys.executable, *args],
            cwd=PIPE,
            env={**os.environ, 'APPLY_OCR_CORRECTIONS': j, 'VERAPDF': os.environ.get('OCR_TEST_VERAPDF', 'off')},
            capture_output=True,
            text=True,
        )
        if r.returncode:
            raise SystemExit(f'{args[0]} failed:\n{(r.stdout + r.stderr)[-2000:]}')
    if out:
        shutil.copyfile(pdf, out)
    return json.load(open(pdf + '.log.json')), json.load(open(pdf + '.verify.json'))


if __name__ == '__main__':
    out = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else OUT
    with tempfile.TemporaryDirectory() as work:
        log, v = build(out, work)
    for p in log['ocr_corrections']['pages']:
        print(
            f'page {p["page"]}: attached {p["attached"]}, written into the OCR text {p.get("rewritten")}, spoken text {p.get("spans")}, missed words in their gaps {p.get("missed_in_gaps")}'
        )
    print('AI readings:', {k: v_ for k, v_ in log['ocr_words'].items() if isinstance(v_, (int, bool))})
    print(out, os.path.getsize(out), 'bytes')
