"""contrastpdf.py: tiny PDFs with known text contrast (#226): made-up lines, no book content.

    build(path, pages, tagged=False)  -> path

pages: each a string of content operators (made with text, box, pic and shade below), or a dict:
    content   the operators; as a list, each piece is its own paragraph when the PDF is tagged
    rotate, crop   the page's /Rotate and /CropBox
    scan      a list of text() keyword dicts: drawn into a picture of the whole page, with the same words as hidden OCR text
              over it; under: operators drawn into the picture below them (paper, panels, shapes)
Fonts: F1 Helvetica, F2 Helvetica-Bold, F3 Helvetica whose letters A to F read as Chinese characters. Pictures: Flat (one
gray), Check (a checkered one), White. Settings: A0, A40, A90 (opacity in percent). Forms: Inner (gray text), Nest (Inner
drawn at half size inside another form). contrast(a, b) is the ratio of two colors in 0..1.
"""

import io
import pikepdf, pypdfium2
from pikepdf import Name, Dictionary as D, Array as A

W, H = 612, 792
CJK = '山川日月水火'


def lum(c):
    def f(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return sum(w * f(v) for w, v in zip((0.2126, 0.7152, 0.0722), c))


def contrast(a, b):
    a, b = ((x,) * 3 if isinstance(x, (int, float)) else x for x in (a, b))
    lo, hi = sorted((lum(a), lum(b)))
    return (hi + 0.05) / (lo + 0.05)


def rgb(c):
    return f'{c} g' if isinstance(c, (int, float)) else '%s %s %s rg' % tuple(c)


def text(t, x=72, y=700, size=12, color=0, font='F1', mode=0, gs=None):
    return f'q {f"/{gs} gs " if gs else ""}BT {mode} Tr {rgb(color)} /{font} {size} Tf {x} {y} Td ({t}) Tj ET Q\n'


def box(color, x=60, y=690, w=420, h=32, gs=None):
    return f'q {f"/{gs} gs " if gs else ""}{rgb(color)} {x} {y} {w} {h} re f Q\n'


def pic(name, x=60, y=690, w=420, h=32):
    return f'q {w} 0 0 {h} {x} {y} cm /{name} Do Q\n'


def shade(name, x=60, y=690, w=440, h=32):
    return f'q {x} {y} {w} {h} re W n /{name} sh Q\n'


def picture(pdf, w, h, data):
    return pikepdf.Stream(
        pdf,
        data,
        Type=Name.XObject,
        Subtype=Name.Image,
        Width=w,
        Height=h,
        ColorSpace=Name.DeviceRGB,
        BitsPerComponent=8,
    )


def resources(pdf):
    def font(base, **kw):
        return pdf.make_indirect(
            D(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name('/' + base), Encoding=Name.WinAnsiEncoding, **kw)
        )

    cmap = (
        '/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def /CMapType 2 def 1 begincodespacerange <00> <FF> '
        f'endcodespacerange {len(CJK)} beginbfchar '
        + ' '.join(f'<{65 + i:02X}> <{ord(c):04X}>' for i, c in enumerate(CJK))
        + ' endbfchar endcmap CMapName currentdict /CMap defineresource pop end end'
    )
    fonts = D(
        F1=font('Helvetica'), F2=font('Helvetica-Bold'), F3=font('Helvetica', ToUnicode=pdf.make_stream(cmap.encode()))
    )

    def ramp(a, b):
        return D(
            ShadingType=2,
            ColorSpace=Name.DeviceRGB,
            Coords=A([60, 0, 500, 0]),
            Extend=A([True, True]),
            Function=D(FunctionType=2, Domain=A([0, 1]), C0=A([a] * 3), C1=A([b] * 3), N=1),
        )

    def form(src, res):
        return pikepdf.Stream(
            pdf, src.encode(), Type=Name.XObject, Subtype=Name.Form, BBox=A([0, -50, W, H]), Resources=res
        )

    inner = form(text('pale words in a form', y=0, color=0.62), D(Font=fonts))
    return D(
        Font=fonts,
        Shading=D(Full=ramp(0, 1), Pale=ramp(0.8, 1)),
        ExtGState=D(A0=D(ca=0), A40=D(ca=0.4), A90=D(ca=0.9)),
        XObject=D(
            Flat=picture(pdf, 4, 4, bytes([200]) * 48),
            White=picture(pdf, 4, 4, bytes([255]) * 48),
            Check=picture(
                pdf,
                300,
                30,
                b''.join(bytes([225 if (x // 6 + y // 6) % 2 else 60] * 3) for y in range(30) for x in range(300)),
            ),
            Inner=inner,
            Nest=form('q .5 0 0 .5 0 0 cm /Inner Do Q', D(XObject=D(Inner=inner))),
        ),
    )


def photo_of(content, scale=2):
    """A page with this content as (width, height, RGB bytes): the picture of a scanned page."""
    pdf = pikepdf.new()
    pg = pdf.add_blank_page(page_size=(W, H))
    pg.obj.Resources = resources(pdf)
    pg.obj.Contents = pdf.make_stream(content.encode())
    b = io.BytesIO()
    pdf.save(b)
    im = pypdfium2.PdfDocument(b.getvalue())[0].render(scale=scale).to_pil().convert('RGB')
    return *im.size, im.tobytes()


def build(path, pages, tagged=False):
    pdf = pikepdf.new()
    res = pdf.make_indirect(resources(pdf))
    kids, nums = [], []
    if tagged:
        root = pdf.make_indirect(D(Type=Name.StructTreeRoot))
        doc = pdf.make_indirect(D(Type=Name.StructElem, S=Name.Document, P=root))
    for i, spec in enumerate(pages):
        spec = spec if isinstance(spec, dict) else {'content': spec}
        pieces = spec.get('content') or []
        pieces = [pieces] if isinstance(pieces, str) else list(pieces)
        pg = pdf.add_blank_page(page_size=(W, H)).obj
        pg.Resources = res
        if 'scan' in spec:
            pg.Resources = resources(pdf)
            pg.Resources.XObject.Scan = picture(
                pdf, *photo_of('\n'.join([spec.get('under') or ''] + [text(**w) for w in spec['scan']]))
            )
            pieces = [pic('Scan', 0, 0, W, H)] + [text(**dict(w, mode=3, color=0)) for w in spec['scan']] + pieces
        if spec.get('rotate'):
            pg.Rotate = spec['rotate']
        if spec.get('crop'):
            pg.CropBox = A(spec['crop'])
        if tagged:
            marks = [
                pdf.make_indirect(D(Type=Name.StructElem, S=Name.P, P=doc, Pg=pg, K=k)) for k in range(len(pieces))
            ]
            pieces = [f'/P <</MCID {k}>> BDC {p} EMC' for k, p in enumerate(pieces)]
            pg.StructParents = i
            kids += marks
            nums += [i, A(marks)]
        pg.Contents = pdf.make_stream('\n'.join(pieces).encode())
    if tagged:
        doc.K = A(kids)
        root.K = doc
        root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
        root.ParentTreeNextKey = len(pages)
        pdf.Root.StructTreeRoot = root
        pdf.Root.MarkInfo = D(Marked=True)
        pdf.Root.Lang = pikepdf.String('en')
    pdf.save(str(path), deterministic_id=True)
    return str(path)
