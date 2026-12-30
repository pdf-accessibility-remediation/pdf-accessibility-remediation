"""lineendfont.py: the hidden soft-hyphen font, for a scanned word's hyphen that is there only because its line ends (checklist 3.1 to 3.3).

    LineEndFonts(pdf)            the fonts of a PDF that is being written (lib/apply_scanhyphens.py)
    in_family(name)              whether a font's name is one of theirs
    hyphen_of(code)              the hyphen that a code stands for on the page
    codes_drawn(page)            the codes of these fonts that a page draws, in drawing order
    font_problem(font, …)        what is wrong with such a font in a finished PDF (lib/verifyhyphens.py), or None
    proven(path)                 whether verify.py found every one of these characters right in this very file
    mark_printed(path, page, …)  gives each of these characters of a proven file its printed hyphen

The hidden hyphen of "anthol-" | "ogy" is drawn in this font instead of its own. The character itself says U+00AD (soft hyphen): a hyphen that is
there only because the line ends. What a program makes of that is its own affair. It draws nothing, and nothing around it moves:
- Its width is the replaced hyphen's own, one code for each width.
- Its font has the ascent and descent of the replaced hyphen's font. A reader places a character's box by its font's descent, and on a slightly
  turned scan another descent moves the box sideways too. So a PDF has one small font for each pair of heights: HiddenLineEnd,
  HiddenLineEnd2, …

A code is two bytes. The high byte says which hyphen the page prints, so the PDF itself keeps that, also in a kept version or a copy that comes back:

    0x01nn  -       U+002D hyphen-minus (the only one that is replaced today)
    0x02nn  ‐       U+2010 hyphen
    0x03nn  ‑       U+2011 non-breaking hyphen

The low byte, 01 to FF, counts the widths of that hyphen in that font. No code is 0020, to which some readers add the word spacing.
"""

import collections
import io
import json
import os
import re
from collections.abc import Iterator
from typing import Any, NamedTuple

import pikepdf
from pikepdf import Array, Dictionary, Name, String

from lib import contentops, hidfont, tagfix
from lib.inputrole import sha256_file

FAMILY = 'HiddenLineEnd'
SOFT = '\u00ad'
HYPHENS = {0x01: '-', 0x02: '\u2010', 0x03: '\u2011'}  # a code's high byte: the hyphen on the page
WIDTHS_EACH = 0xFF  # low bytes for one hyphen in one font
HIGHEST = 32767  # a font program holds its heights in 16 bits
CLOSE = 0.001  # 1/1000 em: a width in the file may differ by rounding
FORMS_DEEP = 8  # forms inside forms
BLOCK = 100  # entries in one block of a ToUnicode map
SUBSET = re.compile(r'^[A-Z]{6}\+')
CODESPACE = re.compile(rb'begincodespacerange\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*endcodespacerange')
MAPPED = re.compile(rb'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>')
CHECKED = 'scan_hyphens'  # verify.py's section on these characters
NO_FONT = 'its hidden font is not built as it should be'


def in_family(name: object) -> bool:
    """name: a font's name, with or without its slash and the letters of a subset."""
    return SUBSET.sub('', str(name or '').lstrip('/')).startswith(FAMILY)


def hyphen_of(code: int) -> str | None:
    return HYPHENS.get(code >> 8) if code & 0xFF else None


# ------------------------------------------------------------------ writing
def heights_of(font: pikepdf.Object) -> tuple[float, float]:
    """A font's ascent and descent as pdfminer takes them: the 14 standard fonts have Adobe's, whatever their descriptor says, a missing one is 0,
    and a descent always lies below the line. Raises ValueError when they can't be kept."""
    from pdfminer.fontmetrics import FONT_METRICS

    composite = '/DescendantFonts' in font
    holder = font.DescendantFonts[0] if composite else font
    standard = None if composite else FONT_METRICS.get(str(font.get('/BaseFont')).lstrip('/'))
    said = standard[0] if standard else {k.lstrip('/'): v for k, v in (holder.get('/FontDescriptor') or {}).items()}
    ascent, descent = float(said.get('Ascent', 0)), -abs(float(said.get('Descent', 0)))
    if max(abs(ascent), abs(descent)) > HIGHEST:
        raise ValueError('heights that a font program cannot hold')
    return ascent, descent


class HiddenHyphen(NamedTuple):
    """The hidden character that takes a hyphen's place."""

    font: pikepdf.Object
    basefont: str
    code: int


class _Font:
    """One font of the family. used: a code's hyphen and width -> the owners (pages) that draw it."""

    def __init__(self, pdf: pikepdf.Pdf, basefont: str, heights: tuple[float, float]) -> None:
        self.basefont, self.heights = basefont, heights
        self.font = hidfont.blank_font(pdf, False)
        self.codes: dict[tuple[str, float], int] = {}
        self.used: dict[tuple[str, float], set[int]] = collections.defaultdict(set)
        self._dress()

    def _dress(self) -> None:
        """hidfont's blank font, with this one's name and heights."""
        from fontTools.ttLib import TTFont

        descendant = self.font.DescendantFonts[0]
        descriptor = descendant.FontDescriptor
        self.font.BaseFont = descendant.BaseFont = descriptor.FontName = Name('/' + self.basefont)
        descriptor.Ascent, descriptor.Descent = (int(h) if h == int(h) else h for h in self.heights)
        program = TTFont(io.BytesIO(descriptor.FontFile2.read_bytes()), recalcTimestamp=False)
        program['hhea'].ascent, program['hhea'].descent = map(round, self.heights)
        for record in program['name'].names:
            text = record.toUnicode().replace('HiddenCorrection', self.basefont)
            program['name'].setName(text, record.nameID, record.platformID, record.platEncID, record.langID)
        data = io.BytesIO()
        program.save(data)
        descriptor.FontFile2.write(data.getvalue())
        descriptor.FontFile2.Length1 = len(data.getvalue())

    def code(self, hyphen: str, width: float) -> int | None:
        """The code for this hyphen and width, a new one when there is none; None when the font is full."""
        key = (hyphen, width)
        if key not in self.codes:
            taken = sum(h == hyphen for h, _width in self.codes)
            if taken >= WIDTHS_EACH:
                return None
            self.codes[key] = (next(k for k, h in HYPHENS.items() if h == hyphen) << 8) + taken + 1
        return self.codes[key]

    def finish(self) -> None:
        """Each code in use gets a glyph (never .notdef), its exact width and its meaning. It can be done again after a change."""
        codes = {code: width for (hyphen, width), code in self.codes.items() if self.used[hyphen, width]}
        glyphs, widths = bytearray(2 * (max(codes, default=0) + 1)), Array()
        for code, width in sorted(codes.items()):
            glyph = min(max(round(width / hidfont.STEP), 1), 1000 // hidfont.STEP)
            glyphs[2 * code : 2 * code + 2] = glyph.to_bytes(2, 'big')
            widths.append(code)
            widths.append(Array([int(width) if width == int(width) else width]))
        descendant = self.font.DescendantFonts[0]
        descendant.CIDToGIDMap.write(bytes(glyphs))
        descendant.W = widths
        self.font.ToUnicode.write(_to_unicode(sorted(codes)))


def _to_unicode(codes: list[int]) -> bytes:
    blocks = []
    for start in range(0, len(codes), BLOCK):
        part = codes[start : start + BLOCK]
        rows = ''.join(f'<{code:04X}> <{ord(SOFT):04X}>\n' for code in part)
        blocks.append(f'{len(part)} beginbfchar\n{rows}endbfchar\n')
    return (
        '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo\n<</Registry (Adobe)\n/Ordering (UCS)\n'
        '/Supplement 0\n>> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\n'
        'endcodespacerange\n' + ''.join(blocks) + 'endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
    ).encode('latin-1')


class LineEndFonts:
    """The fonts of the family in one open PDF. finish() before the PDF is saved or read."""

    def __init__(self, pdf: pikepdf.Pdf) -> None:
        self.pdf = pdf
        self.fonts: list[_Font] = []
        self.names: set[str] | None = None  # the family's fonts that the PDF came with

    def hidden_hyphen(self, source: pikepdf.Object, hyphen: str, width: float, owner: int) -> HiddenHyphen:
        """The character that replaces a hyphen drawn this wide in the font source. owner: the page that draws it."""
        heights = heights_of(source)
        for font in self.fonts:
            if font.heights == heights and font.code(hyphen, width) is not None:
                break
        else:
            font = _Font(self.pdf, self._new_name(), heights)
            self.fonts.append(font)
        font.used[hyphen, width].add(owner)
        return HiddenHyphen(font.font, font.basefont, font.code(hyphen, width))

    def release(self, owner: int) -> None:
        """The page draws none of them any more."""
        for font in self.fonts:
            for owners in font.used.values():
                owners.discard(owner)

    def finish(self) -> None:
        for font in self.fonts:
            font.finish()

    def _new_name(self) -> str:
        """A name of its own for each font: a reader could mix up two fonts of the same name. A PDF that comes back has some already."""
        if self.names is None:
            found = (x.get('/BaseFont') for x in self.pdf.objects if isinstance(x, Dictionary))
            self.names = {str(name).lstrip('/') for name in found if in_family(name)}
        taken = self.names | {font.basefont for font in self.fonts}
        number = 1
        while (name := FAMILY + (str(number) if number > 1 else '')) in taken:
            number += 1
        return name


def add_to(fonts: pikepdf.Object, font: pikepdf.Object) -> Name:
    """The font's name in a /Font dictionary, where it is added when it isn't there yet."""
    number = 0
    while (name := f'/HL{number}') in fonts:
        if fonts[name].objgen == font.objgen:
            return Name(name)
        number += 1
    fonts[name] = font
    return Name(name)


# ------------------------------------------------------------------ reading a finished PDF
def fonts_near(resources: pikepdf.Object | None, seen: set[Any], depth: int = 0) -> bool:
    """These resources, or those of a form in them, name a font of the family. seen: forms and dictionaries that are known not to."""
    if resources is None or (resources.objgen != (0, 0) and resources.objgen in seen):
        return False
    seen.add(resources.objgen)
    if any(in_family(font.get('/BaseFont')) for font in (resources.get('/Font') or {}).values()):
        return True
    for form in tagfix.xforms(resources).values():
        if form.objgen in seen or depth >= FORMS_DEEP:
            continue
        if fonts_near(form.get('/Resources'), seen, depth + 1):
            return True
        seen.add(form.objgen)
    return False


def used_in(path: str) -> bool:
    """A page of the PDF, or a form it can draw, names a font of the family."""
    with pikepdf.open(path) as pdf:
        seen: set[Any] = set()
        return any(fonts_near(tagfix.inherited(page, '/Resources'), seen) for page in pdf.pages)


def codes_drawn(page: pikepdf.Page) -> list[int]:
    """The page's codes in fonts of the family, forms included, in drawing order: pdfplumber gives one character for each."""
    return list(_codes(page, tagfix.inherited(page, '/Resources'), None, 0))


def _codes(stream: Any, resources: Any, font: Any, depth: int) -> Iterator[int]:
    fonts, forms = (resources or {}).get('/Font') or {}, tagfix.xforms(resources or {})
    saved = []
    for operands, operator in pikepdf.parse_content_stream(stream, contentops.FILTER):
        op = str(operator)
        if op == 'q':
            saved.append(font)
        elif op == 'Q':
            font = saved.pop() if saved else font
        elif op == 'Tf':
            font = fonts.get(operands[0])
        elif op in contentops.SHOW and font is not None and in_family(font.get('/BaseFont')):
            yield from codes_shown(operands, op)
        elif op == 'Do' and str(operands[0]) in forms and depth < FORMS_DEEP:
            form = forms[str(operands[0])]
            yield from _codes(form, form.get('/Resources') or resources, font, depth + 1)


def codes_shown(operands: Any, operator: str) -> list[int]:
    """The two-byte codes of one text operator."""
    strings = [x for x in operands[0] if isinstance(x, String)] if operator == 'TJ' else [operands[-1]]
    data = b''.join(map(bytes, strings))
    return [int.from_bytes(data[k : k + 2], 'big') for k in range(0, len(data), 2)]


def font_problem(font: pikepdf.Object, code: int, width: float) -> str | None:
    """What is wrong with a font of the family, for the character with this code, which should be this wide; None when nothing is."""
    try:
        facts = _facts(font)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, pikepdf.PdfError):
        return NO_FONT
    if facts is None:
        return NO_FONT
    glyphs, count, meanings, widths = facts
    glyph = int.from_bytes(glyphs[2 * code : 2 * code + 2], 'big') if 2 * code + 2 <= len(glyphs) else 0
    if not 0 < glyph < count:
        return 'its hidden character has no glyph of its own'
    if meanings.get(code) != SOFT:
        return 'its hidden character does not say soft hyphen'
    if code not in widths or abs(widths[code] - width) > CLOSE:
        return 'its hidden character is not as wide as the hyphen it replaced'
    return None


def _facts(font: pikepdf.Object) -> tuple[bytes, int, dict[int, str], dict[int, float]] | None:
    """(the glyph of each code, two bytes each, how many glyphs the program has, each code's meaning, its width), or None: another kind of font."""
    from fontTools.ttLib import TTFont, TTLibError

    descendant = font.DescendantFonts[0]
    descriptor, info = descendant.FontDescriptor, descendant.CIDSystemInfo
    kinds = [str(x) for x in (font.Subtype, font.Encoding, descendant.Subtype, info.Registry, info.Ordering)]
    if kinds != ['/Type0', '/Identity-H', '/CIDFontType2', 'Adobe', 'Identity']:
        return None
    if len({str(x) for x in (font.BaseFont, descendant.BaseFont, descriptor.FontName)}) != 1:
        return None
    try:
        count = TTFont(io.BytesIO(descriptor.FontFile2.read_bytes()), lazy=True)['maxp'].numGlyphs
    except TTLibError:
        return None
    said = font.ToUnicode.read_bytes()
    if CODESPACE.findall(said) != [(b'0000', b'FFFF')] or b'beginbfrange' in said:
        return None
    meanings: dict[int, str] = {}
    for block in re.findall(rb'beginbfchar(.*?)endbfchar', said, re.S):
        for code, text in MAPPED.findall(block):
            meanings[int(code, 16)] = bytes.fromhex(text.decode()).decode('utf-16-be')
    listed, widths = list(descendant.W), {}
    for first, wide in zip(listed[::2], listed[1::2], strict=True):
        widths.update({int(first) + k: float(w) for k, w in enumerate(wide)})
    return descendant.CIDToGIDMap.read_bytes(), count, meanings, widths


# ------------------------------------------------------------------ which file is proven
def _stamp(path: str) -> tuple[str, int, int] | None:
    try:
        now = os.stat(path)
    except OSError:
        return None
    return path, now.st_mtime_ns, now.st_size


def state_of(path: str) -> tuple[Any, ...]:
    """What proven() depends on: the PDF and the two files that can speak for it, as they are now."""
    beside = os.path.join(os.path.dirname(os.path.abspath(path)), 'record.json')
    return tuple(map(_stamp, (path, path + '.verify.json', beside)))


_PROVEN: dict[tuple[Any, ...], bool] = {}


def proven(path: str) -> bool:
    """verify.py looked at this very file, by its sha256, and found every character of the family right. Its answer stands beside the PDF:
    in <PDF>.verify.json, and once the report is written in record.json, also of a kept version. Without one the answer is no."""
    state = state_of(path)
    if state not in _PROVEN:
        _PROVEN[state] = _proven(state)
    return _PROVEN[state]


def _proven(state: tuple[Any, ...]) -> bool:
    pdf, *others = state
    if pdf is None:
        return False
    sections = []
    for other, inside in zip(others, (False, True)):
        try:
            with open(other[0], encoding='utf-8') as f:
                said = json.load(f)
            said = (said.get('verify') or {}) if inside else said
            sections.append(said.get(CHECKED) or {})
        except (TypeError, AttributeError, OSError, ValueError):
            continue  # none, or one that can't be read
    good = {s.get('pdf_sha256') for s in sections if s.get('mismatches') == 0 and s.get('pdf_sha256')}
    return bool(good) and sha256_file(pdf[0]) in good


PRINTED = 'printed'


def mark_printed(path: str, number: int, chars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The characters of a page as pdfplumber reads them, each hidden soft hyphen with the hyphen that the page prints (PRINTED): only in a file that
    verify.py proved (proven), and only when the page's codes and characters fit."""
    hidden = [c for c in chars if in_family(c.get('fontname'))]
    if not hidden or not proven(path):
        return chars
    with pikepdf.open(path) as pdf:
        hyphens = [hyphen_of(code) for code in codes_drawn(pdf.pages[number - 1])]
    if len(hyphens) != len(hidden) or None in hyphens:
        return chars
    printed = {id(c): hyphen for c, hyphen in zip(hidden, hyphens)}
    return [{**c, PRINTED: printed[id(c)]} if id(c) in printed else c for c in chars]
