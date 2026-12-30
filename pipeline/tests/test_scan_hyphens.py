"""test_scan_hyphens.py: line-end hyphens of scanned text replaced by soft hyphens (lib/apply_scanhyphens.py), and the search for a
double-spaced next line (lib/hyphens.py). Made-up lines on made-up pages, no book content, no veraPDF.

    python -m pytest tests/test_scan_hyphens.py -q
"""

import io
import json
import os
import sys
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pdfplumber
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [PIPE, os.path.dirname(os.path.abspath(__file__))]
import scanbook  # noqa: E402
import test_band_rules  # noqa: E402
from review import ocr, ocrcover  # noqa: E402

from lib import apply_scanhyphens as M  # noqa: E402
from lib import hidfont, hyphens, lineendfont, ocrfix, ocrtext, tagfix, verifyhyphens, verifypages  # noqa: E402

N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
FIRST, SECOND = '(The government and its adminis-) Tj', '(tration of the islands went on.) Tj'
ONE_P = [('P', 1, [0, 1])]
SOFT = '/Span <</ActualText <FEFF00AD>>> BDC'


# ------------------------------------------------------------------ made-up scanned pages
def line(mcid: int | None, show: str, y: float, mode: int = 3, props: str = '', x: float = 72, size: float = 10) -> str:
    text = f'BT {mode} Tr /F1 {size} Tf {x} {y} Td {show} ET'
    return text if mcid is None else f'/P <</MCID {mcid} {props}>> BDC {text} EMC'


def picture(pdf: pikepdf.Pdf) -> pikepdf.Object:
    return pdf.make_stream(
        b'\x80',
        Type=N.XObject,
        Subtype=N.Image,
        Width=1,
        Height=1,
        ColorSpace=N.DeviceGray,
        BitsPerComponent=8,
    )


def scan(
    path: Any,
    content: str,
    tree: list[Any],
    forms: int = 0,
    box: str | None = '612 0 0 792 0 0',
    change: Callable[[pikepdf.Pdf], None] | None = None,
    font: Callable[[pikepdf.Pdf], pikepdf.Object] | None = None,
) -> str:
    """A page with a picture (at `box`) and `content` drawn over it, as OCR text is; forms: how many forms deep the text lies."""
    test_band_rules.book(str(path), [[]], tree)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        page = pdf.pages[0].obj
        fonts = D(F1=font(pdf)) if font else page.Resources.Font
        page.Resources = D(Font=fonts, XObject=D(I=picture(pdf)))
        shown = f'/Artifact BMC q {box} cm /I Do Q EMC\n' if box else ''
        if forms:
            _into_forms(pdf, page, content, forms, fonts)
            content = 'q /Fm0 Do Q'
        page.Contents = pdf.make_stream((shown + content).encode('latin-1'))
        if change:
            change(pdf)
        pdf.save(path, deterministic_id=True)
    return str(path)


def _into_forms(pdf: pikepdf.Pdf, page: Any, content: str, depth: int, fonts: Any) -> None:
    def form(data: str, objects: dict[str, Any]) -> pikepdf.Object:
        made = pdf.make_stream(data.encode('latin-1'), Type=N.XObject, Subtype=N.Form, BBox=[0, 0, 612, 792])
        made.Resources = D(Font=fonts, XObject=D(objects))
        return made

    text = outer = form(content, {})
    for i in range(depth - 1, 0, -1):
        outer = form(f'q /Fm{i} Do Q', {f'/Fm{i}': outer})
    page.Resources.XObject.Fm0 = outer
    text.StructParents = 7
    del page.StructParents
    root = pdf.Root.StructTreeRoot
    root.ParentTree = D(Nums=[7, root.ParentTree.Nums[1]])
    root.ParentTreeNextKey = 8
    for tag in pdf.objects:
        if isinstance(tag, D) and str(tag.get('/Type')) == '/StructElem' and isinstance(tag.get('/K'), A):
            tag.K = A([D(Type=N.MCR, Pg=page, Stm=text, MCID=k) if isinstance(k, int) else k for k in tag.K])


GOOD = line(0, FIRST, 600) + line(1, SECOND, 587)


def apply(tmp_path: Any, src: str, monkeypatch: Any, name: str = 'out', **order: Any) -> tuple[dict[str, Any], str]:
    monkeypatch.setenv('APPLY_TREE_CHECK', '1')
    log, out = test_band_rules.apply(tmp_path, src, [], monkeypatch, name, **order)
    assert not log['failed'], log['failed']
    return log, str(out)


def marked(tmp_path: Any, monkeypatch: Any, content: str, tree: list[Any] = ONE_P, **more: Any) -> tuple[Any, str]:
    log, out = apply(tmp_path, scan(tmp_path / 'src.pdf', content, tree, **more), monkeypatch)
    return log['scan_hyphens'], out


def marks(path: str) -> list[tuple[str, list[Any]]]:
    """Every operator of page 1 and the forms it draws that draws in the hidden soft-hyphen font: (the operator, its operand as strings and
    numbers)."""
    found = []

    def read(owner: Any, resources: Any) -> None:
        instructions = list(pikepdf.parse_content_stream(owner))
        for i, x in enumerate(instructions):
            if str(x.operator) != 'Tf' or not in_hidden_font(resources, x):
                continue
            shown, back = instructions[i + 1], instructions[i + 2]
            assert (
                str(back.operator) == 'Tf' and not in_hidden_font(resources, back) and x.operands[1] == back.operands[1]
            )
            shown_in = [y for y in instructions[:i] if str(y.operator) == 'Tf'][-1]
            assert list(back.operands) == list(shown_in.operands)
            operand = shown.operands[0] if isinstance(shown.operands[0], A) else [shown.operands[0]]
            found.append(
                (str(shown.operator), [bytes(s) if isinstance(s, pikepdf.String) else float(s) for s in operand])
            )
        for form in tagfix.xforms(resources).values():
            read(form, form.get('/Resources') or resources)

    with pikepdf.open(path) as pdf:
        read(pdf.pages[0], pdf.pages[0].obj.Resources)
    return found


def in_hidden_font(resources: Any, instruction: Any) -> bool:
    return lineendfont.in_family(resources.Font[str(instruction.operands[0])].BaseFont)


def chars(path: str) -> list[dict[str, Any]]:
    with pdfplumber.open(path) as pdf:
        return pdf.pages[0].chars


def prove(a: str, b: str, log: dict[str, Any], corrected: Any = ()) -> dict[str, Any]:
    """What verify.py says of the soft hyphens in b, which was made from a, written beside b as verify.py does."""
    found = verifyhyphens.read_scan(a, b, log['scan_hyphens'], 1, corrected)
    section = verifyhyphens.scan_section(a, b, log['scan_hyphens'], 1, lambda *_: D(), scan=found)
    with open(b + '.verify.json', 'w', encoding='utf-8') as f:
        json.dump({'scan_hyphens': section}, f)
    return section


def same_approval(a: str, b: str) -> bool:
    """The OCR approval given for a holds for b, and b's correction box has the same text."""
    with ocrtext.Reader(a) as ra, ocrtext.Reader(b) as rb:
        judged = ocrcover.judge({}, [1], rb, ra, ra, {'texts': {}, 'corrections': {}}, None, {}, 'new')
    same_box = ocrfix.sha(ocr.finished_flow(a, 1)) == ocrfix.sha(ocr.finished_flow(b, 1))
    assert same_box == (judged == ([], []))
    return same_box


def assert_same_page(a: str, b: str, log: dict[str, Any]) -> None:
    """b gives the same characters as a at the same places, with a soft hyphen for each hyphen in the log, and looks the same. The OCR approval
    of a holds for b once verify.py proved it, and not before."""
    before, after = chars(a), chars(b)
    changed = [
        (x['text'], y['text'], y['fontname']) for x, y in zip(before, after, strict=True) if x['text'] != y['text']
    ]
    assert changed == [('-', '\xad', r['font']) for r in log['scan_hyphens']['written']] and changed
    for x, y in zip(before, after):
        assert all(x[k] == y[k] for k in ('x0', 'x1', 'top', 'bottom', 'size')), (x, y)
    with verifypages.same_look(a, b) as same:
        assert same(0)
    assert not same_approval(a, b)
    section = prove(a, b, log)
    assert section['all_match'], section['problems']
    assert same_approval(a, b)


# ------------------------------------------------------------------ fonts of other programs' text layers
def type1(pdf: pikepdf.Pdf) -> pikepdf.Object:
    return D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)


def truetype(pdf: pikepdf.Pdf) -> pikepdf.Object:
    """An embedded TrueType font with WinAnsi codes and no /ToUnicode."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    names = ['.notdef', *(f'g{c}' for c in range(32, 127))]
    pen = TTGlyphPen(None)
    pen.moveTo((50, 0))
    pen.lineTo((50, 500))
    pen.lineTo((400, 500))
    pen.closePath()
    glyph = pen.glyph()
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(names)
    builder.setupCharacterMap({c: f'g{c}' for c in range(32, 127)})
    builder.setupGlyf({n: glyph for n in names})
    builder.setupHorizontalMetrics({n: (500, 50) for n in names})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({'familyName': 'TestScan', 'styleName': 'Regular'})
    builder.setupOS2()
    builder.setupPost()
    data = io.BytesIO()
    builder.font.save(data)
    descriptor = D(
        Type=N.FontDescriptor,
        FontName=N('/TestScan'),
        Flags=32,
        FontBBox=[0, -200, 1000, 800],
        ItalicAngle=0,
        Ascent=800,
        Descent=-200,
        CapHeight=700,
        StemV=80,
        FontFile2=pdf.make_stream(data.getvalue()),
    )
    return D(
        Type=N.Font,
        Subtype=N.TrueType,
        BaseFont=N('/TestScan'),
        Encoding=N.WinAnsiEncoding,
        FirstChar=32,
        LastChar=126,
        Widths=[500] * 95,
        FontDescriptor=pdf.make_indirect(descriptor),
    )


# ------------------------------------------------------------------ the operator that is split
def split(instruction: Any, code: int, width: int, new: bytes = b'\1\1') -> list[Any]:
    begin, end = (pikepdf.ContentStreamInstruction([N(name), 11], pikepdf.Operator('Tf')) for name in ('/HL0', '/F1'))
    out, place = M.split_show(instruction, code, width, new, begin, end)
    assert out[place - 1] is begin and out[place + 1] is end and new in map(_bytes, out[place].operands[0])
    return out


def _bytes(x: Any) -> bytes | None:
    return bytes(x) if isinstance(x, pikepdf.String) else None


def split_text(show: str, code: int, width: int = 1) -> str:
    """What split_show() makes of an operator, as content."""
    pdf = pikepdf.new()
    (instruction,) = pikepdf.parse_content_stream(pdf.make_stream(show.encode('latin-1')))
    out = split(instruction, code, width, b'SH')
    return b' '.join(pikepdf.unparse_content_stream([x]) for x in out).decode('latin-1')


@pytest.mark.parametrize(
    'show, code, want',
    [
        ('(-) Tj', 0, '{} [ (SH) ] TJ {}'),
        ('[5 (-) 7] TJ', 0, '{} [ 5 (SH) 7 ] TJ {}'),
        ('(ab-) Tj', 2, '(ab) Tj {} [ 0 (SH) ] TJ {}'),
        ('(ab- ) Tj', 2, '(ab) Tj {} [ 0 (SH) ] TJ {} [ 0 ( ) ] TJ'),
        ('(-cd) Tj', 0, '{} [ (SH) ] TJ {} [ 0 (cd) ] TJ'),
        ('[3 (a) -20 (b) 4 (-) 21] TJ', 2, '[ 3 (a) -20 (b) 4 ] TJ {} [ 0 (SH) ] TJ {} [ 21 ] TJ'),
        ('[(ab- ) 21] TJ', 2, '[ (ab) ] TJ {} [ 0 (SH) ] TJ {} [ 0 ( ) 21 ] TJ'),
        ('[8 (-) 9 (cd)] TJ', 0, '{} [ 8 (SH) ] TJ {} [ 9 (cd) ] TJ'),
        ('[8 () (-) 9 () 2] TJ', 0, '{} [ 8 () (SH) 9 () 2 ] TJ {}'),
    ],
)
def test_the_operator_is_split_around_the_hyphen(show: str, code: int, want: str) -> None:
    assert split_text(show, code).split() == want.format('/HL0 11 Tf', '/F1 11 Tf').split()


def test_a_two_byte_code_is_never_cut() -> None:
    pdf = pikepdf.new()
    (instruction,) = pikepdf.parse_content_stream(pdf.make_stream(b'<000100020003> Tj'))
    first, _font, _hidden, _back, rest = split(instruction, 1, 2)
    assert bytes(first.operands[0]) == b'\0\1' and bytes(rest.operands[0][1]) == b'\0\3'
    with pytest.raises(ValueError):
        split_text('(ab) Tj', 2)


STATES = ['', '0.7 Tc', '-0.4 Tc 3 Tw', '1.3 Tc 2 Tw 80 Tz', '0.2 Tc 140 Tz 2 Ts']
SHOWS = [
    ('(anthol-) Tj (ogy) Tj', 0, 6),
    ('(anthol- ) Tj (ogy) Tj', 0, 6),
    ('[(anth) -30 (ol-) 12] TJ (ogy) Tj', 0, 6),
    ('[(anthol) 40 (- ) 21 ( ) -5] TJ (ogy) Tj', 0, 6),
    ('(anthol) Tj (-) Tj (ogy) Tj', 1, 0),
    ('(anthol) Tj [55 (- ) 21 (x)] TJ (ogy) Tj', 1, 0),
]


@pytest.mark.parametrize('kind', ['type1', 'truetype', 'type0'])
def test_a_split_moves_no_character(tmp_path: Any, kind: str) -> None:
    """In every letter spacing, word spacing and width, for a font of each kind: each operator before, and split."""
    layer = scanbook.layer(str(tmp_path / 'layer.pdf'), [[['anthol-', 'ogyx']]])
    width = 2 if kind == 'type0' else 1
    with pikepdf.open(layer) as other, pikepdf.new() as pdf:
        font = {'type1': type1, 'truetype': truetype}.get(kind)
        if font is None:
            font = lambda p: p.copy_foreign(other.pages[0].Resources.XObject.OCR.Resources.Font.F1)  # noqa: E731
        font = font(pdf)
        plain, changed = [], []
        hidden = lineendfont.LineEndFonts(pdf)
        value = {'type0': 1}.get(kind, ord('-'))
        new = hidden.hidden_hyphen(font, '-', hidfont.widths(font)[1](value), 1)
        hidden.finish()
        for number, (state, (show, operator, code)) in enumerate((s, w) for s in STATES for w in SHOWS):
            data = show.encode('latin-1')
            instructions = list(pikepdf.parse_content_stream(pdf.make_stream(data)))
            if kind == 'type0':
                instructions = [_two_bytes(x) for x in instructions]
            start = f'BT 1 0 0 1 40 {770 - 20 * number} Tm /F1 11 Tf {state} '.encode()
            end = b' ET BT 0 Tc 0 Tw 100 Tz 0 Ts ET\n'
            parts = split(instructions[operator], code, width, new.code.to_bytes(2, 'big'))
            now = [*instructions[:operator], *parts, *instructions[operator + 1 :]]
            plain.append(start + pikepdf.unparse_content_stream(instructions) + end)
            changed.append(start + pikepdf.unparse_content_stream(now) + end)
        for name, content in (('a.pdf', plain), ('b.pdf', changed)):
            page = pdf.add_blank_page(page_size=(612, 792))
            page.obj.Resources = D(Font=D(F1=font, HL0=new.font))
            page.obj.Contents = pdf.make_stream(b''.join(content))
            pdf.save(tmp_path / name)
            del pdf.pages[0]
    before, after = chars(str(tmp_path / 'a.pdf')), chars(str(tmp_path / 'b.pdf'))
    assert len(before) == len(after) > 250
    for a, b in zip(before, after):
        assert (a['text'], b['text']) == ('-', '\xad') or a['text'] == b['text'] != '-'
        for edge in ('x0', 'x1', 'top', 'bottom', 'size'):
            assert a[edge] == pytest.approx(b[edge], abs=1e-6), (edge, a['text'], a['top'])


def _two_bytes(instruction: Any) -> Any:
    codes = {c: k + 1 for k, c in enumerate(sorted({*'anthol-', *'ogyx', ' '}))}

    def wide(x: Any) -> Any:
        if not isinstance(x, pikepdf.String):
            return x
        return pikepdf.String(b''.join(codes[chr(b)].to_bytes(2, 'big') for b in bytes(x)))

    shown = instruction.operands[0]
    shown = A([wide(x) for x in shown]) if isinstance(shown, A) else wide(shown)
    return pikepdf.ContentStreamInstruction([shown], instruction.operator)


# ------------------------------------------------------------------ through apply.py
SPACED = '0.4 Tc 2 Tw 90 Tz '


@pytest.mark.parametrize(
    'first, want',
    [
        (FIRST, [0.0, b'\1\1']),
        (SPACED + '(The government and its adminis- ) Tj', [0.0, b'\1\1']),
        (SPACED + '[(The government and) -30 ( its adminis- ) 21] TJ', [0.0, b'\1\1']),
        (SPACED + '(The government and its adminis) Tj (-) Tj', [b'\1\1']),
        (SPACED + '(The government and its adminis) Tj [(-) 21] TJ', [b'\1\1', 21.0]),
    ],
)
def test_the_hyphen_is_replaced_and_the_page_stays_the_same(
    tmp_path: Any, monkeypatch: Any, first: str, want: list[Any]
) -> None:
    src = scan(tmp_path / 'src.pdf', line(0, first, 600) + line(1, SECOND, 587), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    assert log['scan_hyphens'] == {
        'found': 1,
        'marked': 1,
        'left': {},
        'written': [
            {
                'page': 1,
                'stream': 'page',
                'mcid': 0,
                'op_index': 0,
                'char': len('The government and its adminis'),
                'at': log['scan_hyphens']['written'][0]['at'],
                'a': 'adminis',
                'b': 'tration',
                'hyphen': '-',
                'counted': 'ocr_invisible',  # op_hyphens saw the word and left it: OCR text
                'way': 'soft_hyphen_font',
                'font': 'HiddenLineEnd',
                'code': 0x0101,
                'width': 333.0,
                'was_font': 'Helvetica',
            }
        ],
    }
    assert marks(out) == [('TJ', want)]
    assert 'ocr_text_rewritten' not in log
    monkeypatch.setenv('APPLY_HYPHENS', 'off')
    off, without = apply(tmp_path, src, monkeypatch, 'off')
    assert 'scan_hyphens' not in off and marks(without) == []
    assert_same_page(without, out, log)


@pytest.mark.parametrize('forms', [1, 3])
def test_text_in_a_form_with_a_font_that_has_no_unicode_map(tmp_path: Any, monkeypatch: Any, forms: int) -> None:
    content = line(0, FIRST, 600) + line(1, SECOND, 587)
    src = scan(tmp_path / 'src.pdf', content, ONE_P, forms=forms, font=truetype)
    log, out = apply(tmp_path, src, monkeypatch)
    (row,) = log['scan_hyphens']['written']
    with pikepdf.open(src) as pdf:
        form = pdf.pages[0].obj.Resources.XObject.Fm0
        for i in range(1, forms):
            form = form.Resources.XObject[f'/Fm{i}']
        assert row['stream'] == '{} {}'.format(*form.objgen)
    assert marks(out) == [('TJ', [0.0, b'\1\1'])]
    assert_same_page(src, out, log)


def test_every_word_a_run_of_its_own_as_ocrmypdf_writes_them(tmp_path: Any, monkeypatch: Any) -> None:
    src = scanbook.layer(str(tmp_path / 'src.pdf'), [[['The', 'adminis-'], ['tration', 'went', 'on.']]])
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.Root.Lang = pikepdf.String('en')
        page = pdf.pages[0].obj
        page.Resources.XObject.I = picture(pdf)
        page.Contents = pdf.make_stream(b'q 1600 0 0 792 0 0 cm /I Do Q q /OCR Do Q')
        pdf.save(src)
    log, out = apply(tmp_path, src, monkeypatch)
    (row,) = log['scan_hyphens']['written']
    assert (row['mcid'], row['op_index'], row['a'], row['b']) == (1, 0, 'adminis', 'tration')
    assert marks(out) == [('TJ', [0.0, b'\1\1'])]
    assert_same_page(src, out, log)


def test_marks_of_one_run_are_numbered_with_those_that_were_there(tmp_path: Any, monkeypatch: Any) -> None:
    """Three broken words in one run, the first of them marked by the program that made the file."""
    shows = [
        f'(The adminis) Tj {SOFT} (-) Tj EMC',
        '(tration of the govern-) Tj',
        '(ment and of the commu-) Tj',
        '(nity went on.) Tj',
    ]
    found, out = marked(tmp_path, monkeypatch, line(0, ' 0 -13 Td '.join(shows), 600), [('P', 1, [0])])
    assert (found['found'], found['marked'], found['left']) == (3, 2, {'marked_before': 1})
    assert [(r['mcid'], r['op_index'], r['a'], r['b']) for r in found['written']] == [
        (0, 1, 'govern', 'ment'),
        (0, 2, 'commu', 'nity'),
    ]
    assert len(marks(out)) == 2


def test_lines_with_a_tag_each_go_on_in_the_next_tag(tmp_path: Any, monkeypatch: Any) -> None:
    assert marked(tmp_path, monkeypatch, GOOD, [('P', 1, [0]), ('P', 1, [1])])[0]['marked'] == 1


# ------------------------------------------------------------------ what is left as it is
def inside(kind: str, **entries: str) -> list[Any]:
    """Both halves in one more tag, with these entries."""
    return [('P', 1, [('el', (kind, 1, [0, 1], entries))])]


CASES = {
    'visible text of another program': (line(0, FIRST, 600) + line(1, SECOND, 587, mode=0), ONE_P, {}, 'visible'),
    'visible and hidden in one run': (
        line(0, FIRST.replace('its adminis', 'its) Tj 0 Tr ( ) Tj (x) Tj 3 Tr ( adminis'), 600) + line(1, SECOND, 587),
        ONE_P,
        {},
        'visible',
    ),
    'a second half past the edge of the picture': (
        line(0, '(ad-) Tj', 600) + line(1, '(ministration went on.) Tj', 587),
        ONE_P,
        {'box': '30 0 0 792 70 0'},
        'no_picture',
    ),
    'a heading after a paragraph': (GOOD, [('P', 1, [0]), ('H2', 1, [1])], {}, 'different_tags'),
    'read in another order': (GOOD, [('P', 1, [1, 0])], {}, 'not_next'),
    'something read between': (
        GOOD + line(2, '(Elsewhere on the page.) Tj', 300),
        [('P', 1, [0, 2, 1])],
        {},
        'not_next',
    ),
    'spoken text of a tag': (GOOD, inside('Span', ActualText='administration'), {}, 'spoken'),
    'a description of a tag': (GOOD, inside('Span', Alt='words'), {}, 'spoken'),
    'an expansion of a tag': (GOOD, inside('Span', E='words'), {}, 'spoken'),
    'spoken text in the marks': (
        line(0, FIRST, 600, props='/ActualText (its adminis)') + line(1, SECOND, 587),
        ONE_P,
        {},
        'spoken',
    ),
    'in a link': (GOOD, inside('Link'), {}, 'link'),
}


@pytest.mark.parametrize('case', CASES)
def test_left_with_its_reason(tmp_path: Any, monkeypatch: Any, case: str) -> None:
    content, tree, more, why = CASES[case]
    found, out = marked(tmp_path, monkeypatch, content, tree, **more)
    assert (found['marked'], found['left'], found['found']) == (0, {why: 1}, 1) and marks(out) == []


UNTOUCHED = {
    'visible': line(0, FIRST, 600, mode=0) + line(1, SECOND, 587, mode=0),
    'the clipping mode': f'q {line(0, FIRST, 600, mode=7)} Q q {line(1, SECOND, 587, mode=7)} Q',
    'clipping, with hidden text beside it': f'q {line(0, FIRST, 600, mode=7)} Q q {line(1, SECOND, 587, mode=7)} Q'
    + line(2, '(Hidden words.) Tj', 300),
    'turned': GOOD.replace('72 600 Td', '0 1 -1 0 300 72 Tm').replace('72 587 Td', '0 1 -1 0 313 72 Tm'),
    'upside down': GOOD.replace('72 600 Td', '-1 0 0 -1 500 300 Tm').replace('72 587 Td', '-1 0 0 -1 500 313 Tm'),
    'an artifact': GOOD.replace('/P <</MCID 0 >> BDC', '/Artifact BMC').replace('/P <</MCID 1 >> BDC', '/Artifact BMC')
    + line(0, '(Words.) Tj', 300)
    + line(1, '(More.) Tj', 287),
}


@pytest.mark.parametrize('case', UNTOUCHED)
def test_never_marked(tmp_path: Any, monkeypatch: Any, case: str) -> None:
    tree = [('P', 1, [0, 1, 2])] if 'MCID 2' in UNTOUCHED[case] else ONE_P
    found, out = marked(tmp_path, monkeypatch, UNTOUCHED[case], tree)
    assert found['marked'] == 0 and found['written'] == [] and marks(out) == []


def _draw_again(where: str) -> Callable[[pikepdf.Pdf], None]:
    def change(pdf: pikepdf.Pdf) -> None:
        page = pdf.pages[0].obj
        outer = page.Resources.XObject.Fm0
        if where == 'another page':
            pdf.add_blank_page(page_size=(612, 792))
            pdf.pages[1].obj.Resources = D(XObject=D(Fm0=outer))
            pdf.pages[1].obj.Contents = pdf.make_stream(b'q /Fm0 Do Q')
        elif where == 'an annotation':
            page.Annots = A(
                [pdf.make_indirect(D(Type=N.Annot, Subtype=N.Stamp, Rect=[0, 0, 9, 9], Contents='x', AP=D(N=outer)))]
            )
        else:
            page.Resources.Pattern = D(
                P0=pdf.make_stream(
                    b'/Fm0 Do',
                    Type=N.Pattern,
                    PatternType=1,
                    PaintType=1,
                    TilingType=1,
                    BBox=[0, 0, 9, 9],
                    XStep=9,
                    YStep=9,
                    Resources=D(XObject=D(Fm0=outer)),
                )
            )

    return change


@pytest.mark.parametrize('where', ['another page', 'an annotation', 'a pattern'])
@pytest.mark.parametrize('forms', [1, 2])
def test_a_form_drawn_in_two_places_is_left(tmp_path: Any, monkeypatch: Any, where: str, forms: int) -> None:
    """The second place draws the outer form; with two, the text lies in the form inside it, which only the outer one draws."""
    found, out = marked(tmp_path, monkeypatch, GOOD, forms=forms, change=_draw_again(where))
    assert (found['marked'], found['left']) == (0, {'shared_form': 1}) and marks(out) == []


# ------------------------------------------------------------------ the language
def _no_language(pdf: pikepdf.Pdf) -> None:
    del pdf.Root.Lang


def _only_a_tags(pdf: pikepdf.Pdf) -> None:
    del pdf.Root.Lang
    pdf.Root.StructTreeRoot.K[0].K[0].Lang = pikepdf.String('en-US')


def _not_a_language(pdf: pikepdf.Pdf) -> None:
    pdf.Root.Lang = pikepdf.String('the English language')


@pytest.mark.parametrize(
    'change, want', [(_no_language, {'no_lang': 1}), (_not_a_language, {'no_lang': 1}), (_only_a_tags, {})]
)
def test_the_mark_needs_a_language(tmp_path: Any, monkeypatch: Any, change: Any, want: dict[str, int]) -> None:
    """Without one it would be a new failure of veraPDF's rule 7.2-30. A tag's own is enough for it and for 7.2-34."""
    found, _out = marked(tmp_path, monkeypatch, GOOD, change=change)
    assert found['left'] == want and found['marked'] == 1 - sum(want.values())


# ------------------------------------------------------------------ the words
@pytest.mark.parametrize('cited, count', [(True, 0), (False, 1)])
def test_a_cited_affix_is_no_broken_word(tmp_path: Any, monkeypatch: Any, cited: bool, count: int) -> None:
    words = ['The verbs that take ma-', 'in the infinitive.', 'The main verbs.', 'Use ma-, then the verb.']
    words += ['The affix ma- and the affix maka- differ.'] if cited else []
    content = ''.join(line(i, f'({w}) Tj', 600 - 13 * i) for i, w in enumerate(words))
    found, _out = marked(tmp_path, monkeypatch, content, [('P', 1, list(range(len(words))))])
    assert (found['found'], found['marked']) == (count, count)


@pytest.mark.parametrize(
    'ocr, read, want', [('admimis', 'adminis', ['adminis']), ('adminis', 'admimis', [])], ids=['mended', 'changed']
)
def test_the_word_is_judged_as_the_corrections_left_it(
    tmp_path: Any, monkeypatch: Any, ocr: str, read: str, want: list[str]
) -> None:
    content = line(0, FIRST.replace('adminis', ocr), 600) + line(1, SECOND, 587)
    src = scan(tmp_path / 'src.pdf', content, ONE_P)
    text = f'The government and its {read}-\ntration of the islands went on.'
    log, out = apply(tmp_path, src, monkeypatch, page_readings=[{'page': 1, 'text': text}])
    assert read in ''.join(c['text'] for c in chars(out))
    assert [r['a'] for r in log['scan_hyphens']['written']] == want == [read] * len(marks(out))


# ------------------------------------------------------------------ all or nothing
def test_a_page_that_reads_differently_gets_its_content_back(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', GOOD, ONE_P)
    monkeypatch.setattr(M, '_reads_the_same', lambda *_: False)
    log, out = apply(tmp_path, src, monkeypatch)
    assert log['scan_hyphens'] == {'found': 1, 'marked': 0, 'left': {'moved': 1}, 'written': []}
    monkeypatch.setenv('APPLY_HYPHENS', 'off')
    _log, without = apply(tmp_path, src, monkeypatch, 'off')
    with pikepdf.open(out) as a, pikepdf.open(without) as b:
        assert a.pages[0].Contents.read_bytes() == b.pages[0].Contents.read_bytes()
        assert list(a.pages[0].Resources.Font.keys()) == list(b.pages[0].Resources.Font.keys())
        assert not [x for x in a.objects if isinstance(x, D) and lineendfont.in_family(x.get('/BaseFont'))]


@pytest.mark.parametrize(
    'before, after, same',
    [
        ('an adminis -\r\ntration', 'an adminis \ufffetration', True),  # Chrome's engine now sees that the word goes on
        ('an adminis\ufffetration', 'an adminis\ufffetration', True),
        ('an adminis-\r\ntration', 'an adminis\xad\r\ntration', True),
        ('an adminis-\r\ntration', 'anadminis\ufffetration', False),
        ('an adminis-\r\ntration', 'an administration', False),
        ('one line\r\nand another', 'one line and another', False),
    ],
)
def test_what_counts_as_the_same_text(before: str, after: str, same: bool) -> None:
    page = SimpleNamespace(chars=[])
    assert M._reads_the_same((page, before), (page, after)) is same


def test_only_the_hyphens_drawn_alone_are_kept_when_a_split_moves_something(tmp_path: Any, monkeypatch: Any) -> None:
    content = line(0, FIRST, 600) + line(1, SECOND, 587)
    content += line(2, '(It served the whole commu) Tj (-) Tj', 574) + line(3, '(nity of the islands.) Tj', 561)
    answers = iter([False, True])
    monkeypatch.setattr(M, '_reads_the_same', lambda *_: next(answers))
    found, out = marked(tmp_path, monkeypatch, content, [('P', 1, [0, 1, 2, 3])])
    assert (found['found'], found['marked'], found['left']) == (2, 1, {'moved': 1})
    assert found['written'][0]['a'] == 'commu' and marks(out) == [('TJ', [b'\1\1'])]


def test_an_error_leaves_every_page_as_it_was(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', GOOD, ONE_P, forms=1)

    def broken(_run: Any, _edits: Any) -> None:
        raise RuntimeError('no')

    monkeypatch.setattr(M, '_records', broken)
    log, out = test_band_rules.apply(tmp_path, src, [], monkeypatch)
    assert [f['op'] for f in log['failed']] == ['scan_hyphens'] and marks(str(out)) == []
    assert log['scan_hyphens']['marked'] == 0 and log['scan_hyphens']['written'] == []


# ------------------------------------------------------------------ double-spaced text
def row(text: str, top: float, em: float = 10, x: float = 72, block: str | None = 'P') -> list[dict[str, Any]]:
    """A line's characters as pdfplumber gives them; block: the paragraph, None for text that isn't running text."""
    return [
        {
            'text': c,
            'top': top,
            'bottom': top + em,
            'size': em,
            'x0': x + i * em / 2,
            'x1': x + (i + 1) * em / 2,
            'tag': 'P',
            'mcid': 1,
            'mcs': None,
            'upright': True,
            'block': block,
        }
        for i, c in enumerate(text)
    ]


def why(rows: list[list[dict[str, Any]]], images: Any = (), spaced: bool = True) -> str:
    cs = sum(rows, [])
    whole, inner = hyphens.spellings(['administration'])
    ask = hyphens.WideLines(cs, lambda c: c['block']).holds if spaced else None
    (pair,) = [p for p in hyphens.page_pairs(cs, hyphens.words(cs), images, whole, inner, spaced=ask) if p.get('hy')]
    return pair['why']


def body(step: float, em: float = 10, lines: int = 4, **more: Any) -> list[list[dict[str, Any]]]:
    """Lines above a pair whose first half stands at 300."""
    return [row('Another line of body text', 300 - step * i, em, **more) for i in range(lines, 0, -1)]


def pair(gap: float, em: float = 10, second: float = 10, x: float = 72, block: str | None = 'P') -> list[Any]:
    return [row('and its adminis-', 300, em), row('tration went on', 300 + gap + em - second, second, x, block)]


PICTURE = {'x0': 60, 'x1': 300, 'top': 313, 'bottom': 320}
DOUBLE = {
    'double-spaced': (body(23) + pair(23), (), 'ok'),
    'scanned a little unevenly': (body(23.6) + pair(23), (), 'ok'),
    'three lines and a half apart': (body(34) + pair(34), (), 'ok'),
    'wider than that': (body(36) + pair(36), (), 'far'),
    'an indented line of the same paragraph': (body(23) + pair(23, x=82), (), 'ok'),
    'the next paragraph': (body(23) + pair(27, x=92, block='P2'), (), 'far'),
    'a caption, a note or a cell below': (body(23) + pair(23, block=None), (), 'far'),
    'a footnote in smaller type': (body(23) + pair(23, second=7), (), 'far'),
    'a footer a little further down': (body(23) + pair(28), (), 'far'),
    'two lines far apart on an empty page': (pair(71), (), 'far'),
    'two lines and nothing to compare': (pair(23), (), 'far'),
    'too few lines to compare': (body(23, lines=2) + pair(23), (), 'far'),
    'small type under single-spaced text': (body(12) + pair(14, em=6, second=6), (), 'far'),
    'a blank line in single-spaced text': (body(12) + pair(24), (), 'far'),
    'double-spaced in the other column only': (body(23, x=320) + pair(23), (), 'far'),
    'a picture between the lines': (body(23) + pair(23), (PICTURE,), 'between'),
    'another line between': (body(23) + pair(23) + [row('note', 312, 6, 90, None)], (), 'between'),
}


@pytest.mark.parametrize('case', DOUBLE)
def test_a_double_spaced_next_line(case: str) -> None:
    rows, images, want = DOUBLE[case]
    assert why(rows, images) == want
    assert why(rows, images, spaced=False) == 'far'  # never for text that isn't scanned


def test_only_a_pair_that_is_too_far_apart_is_asked_about() -> None:
    cs = sum(body(12) + pair(12), [])
    whole, inner = hyphens.spellings(['administration'])
    ws = hyphens.words(cs)

    def asked(_hy: Any, _b0: Any) -> bool:
        raise AssertionError('asked')

    assert hyphens.page_pairs(cs, ws, (), whole, inner, spaced=asked) == hyphens.page_pairs(cs, ws, (), whole, inner)


def spaced_page(second: str = 'P') -> tuple[str, list[Any]]:
    """Six double-spaced lines, the word broken between the last two; second: the tag of the last line."""
    content = ''.join(line(i, f'(Line number {i} of the body text here.) Tj', 700 - 23 * i) for i in range(5))
    content += line(5, FIRST, 700 - 23 * 5) + line(6, SECOND, 700 - 23 * 6)
    first = list(range(6))
    return content, [('P', 1, [*first, 6])] if second == 'P' else [('P', 1, first), (second, 1, [6])]


def test_a_double_spaced_scan_is_marked(tmp_path: Any, monkeypatch: Any) -> None:
    content, tree = spaced_page()
    src = scan(tmp_path / 'src.pdf', content, tree)
    log, out = apply(tmp_path, src, monkeypatch)
    assert log['scan_hyphens']['marked'] == 1 and len(marks(out)) == 1
    assert (
        log['hyphens']['left'] == {'far': 1} and log['hyphens']['joined'] == 0
    )  # the other step's rules are what they were
    assert_same_page(src, out, log)


@pytest.mark.parametrize('second', ['Note', 'Caption', 'H2'])
def test_a_double_spaced_line_of_another_kind_is_not_the_next_line(
    tmp_path: Any, monkeypatch: Any, second: str
) -> None:
    content, tree = spaced_page(second)
    assert marked(tmp_path, monkeypatch, content, tree)[0]['found'] == 0


def test_the_log_is_plain_json(tmp_path: Any, monkeypatch: Any) -> None:
    found, _out = marked(tmp_path, monkeypatch, line(0, '(No hyphen here.) Tj', 600), [('P', 1, [0])])
    assert json.loads(json.dumps(found)) == {'found': 0, 'marked': 0, 'left': {}, 'written': []}
