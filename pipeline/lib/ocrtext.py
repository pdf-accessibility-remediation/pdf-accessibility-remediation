"""lib/ocrtext.py: the text of a PDF page as a reader gets it, read from the page itself (#227).

    with Reader(path) as r:
        r.page(n)   {'all': every character, 'tagged': those in tagged content, 'show': the text with its line breaks}

An approval of the OCR text holds for the text a person approved (review/ocrcover.py), so two versions of a PDF are
compared page by page. The text is read from the drawing instructions, forms included, through each font's own map, and an
ActualText span gives its spoken text: pdfplumber reads the characters under such a span, so it misses a reading attached as
spoken text. Nothing is written, and nothing here depends on what apply.py says it did.

`all` and `tagged` are for comparing: no white space, one Unicode form (NFC), no soft hyphen. A span whose spoken text differs
from the characters under it only in spaces and hyphens (a word broken at a line end) counts as those characters. A change of
tag, order of reading, language, heading or decoration leaves `all` as it was. Text in a font with no map is compared by its
codes. A heading's own spoken text (on its tag, not on the page) isn't part of it.

A line-end hyphen in the hidden soft-hyphen font (lib/lineendfont.py) is the hyphen the page prints, in a file that verify.py proved. In another
file `show` has it as it stands, a soft hyphen, and `all` and `tagged` name it as what it is, so that it is neither the printed hyphen nor nothing.
A page with such characters has the named text as `drawn` too, so that two files can be told to hold the same, proven or not: the copy that an
editor saved again says what the proven PDF does. That goes only for a character that is still built and drawn as the pipeline writes it. A page
with any other one is `unsure`, and the same as no page. Ask same(page of one, page of the other), not whether their `all` is equal.
"""

import functools, re, unicodedata
from typing import Any

import pikepdf
from . import lineendfont, tagfix

SHOW = {'Tj', 'TJ', "'", '"'}
DEPTH = 5  # forms inside forms
HIDDEN = 3  # the text rendering mode that draws nothing
SOFT = re.compile('[\\s\u00ad\u200b]+')
JOIN = re.compile('[\\s\u00ad\u200b\\-\u2010\u2011]+')


DRAWN = {hyphen: chr(0xFDD0 + k) for k, hyphen in lineendfont.HYPHENS.items()}  # no characters of any text


def same(a: dict[str, str], b: dict[str, str]) -> bool:
    """Two pages (Reader.page) hold the same text for a reader. A file that wasn't proven can still be the same as another, character for character,
    when nothing is wrong with its hidden soft hyphens."""
    if a.get('unsure') or b.get('unsure'):
        return False
    return a['all'] == b['all'] or ('drawn' in a and a['drawn'] == b.get('drawn'))


def norm(s):
    return SOFT.sub('', unicodedata.normalize('NFC', s or ''))


def _units(h):
    return bytes.fromhex(h if len(h) % 2 == 0 else '0' + h)


def tounicode(font):
    """{code bytes: text} from a font's ToUnicode map, or None when it has none."""
    tu = font.get('/ToUnicode')
    if not isinstance(tu, pikepdf.Stream):
        return None
    data, out = tu.read_bytes().decode('latin-1'), {}
    text = lambda b: b.decode('utf-16-be', 'replace')
    for block in re.findall(r'beginbfchar(.*?)endbfchar', data, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>', block):
            out[_units(a)] = text(_units(b))
    for block in re.findall(r'beginbfrange(.*?)endbfrange', data, re.S):
        for a, b, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])', block):
            lo, hi, n = int(a, 16), int(b, 16), len(_units(a))
            if not 0 <= hi - lo <= 65535:
                continue
            if dst.startswith('['):
                for k, d in enumerate(re.findall(r'<([0-9A-Fa-f]*)>', dst)):
                    out[(lo + k).to_bytes(n, 'big')] = text(_units(d))
            else:
                base = _units(dst[1:-1])
                v = int.from_bytes(base, 'big')
                for k in range(hi - lo + 1):
                    out[(lo + k).to_bytes(n, 'big')] = text((v + k).to_bytes(len(base), 'big')) if base else ''
    return out


def decoder(font):
    """bytes shown in this font -> text: its ToUnicode map, else its encoding; a code with neither stands as <code>."""
    m = tounicode(font)
    if str(font.get('/Subtype')) == '/Type0':
        return lambda b: ''.join((m or {}).get(b[i : i + 2], f'<{b[i : i + 2].hex()}>') for i in range(0, len(b), 2))
    enc, names = font.get('/Encoding'), {}
    base = (
        enc
        if isinstance(enc, pikepdf.Name)
        else enc.get('/BaseEncoding')
        if isinstance(enc, pikepdf.Dictionary)
        else None
    )
    if isinstance(enc, pikepdf.Dictionary) and '/Differences' in enc:
        from fontTools import agl

        code = 0
        for x in enc.Differences:
            if isinstance(x, pikepdf.Name):
                names[code] = agl.toUnicode(str(x).lstrip('/')) or f'<{str(x)}>'
                code += 1
            else:
                code = int(x)
    codec = {'/WinAnsiEncoding': 'cp1252', '/MacRomanEncoding': 'mac_roman'}.get(str(base), 'latin-1')
    table = [(m or {}).get(bytes([c]), names.get(c) or bytes([c]).decode(codec, 'replace')) for c in range(256)]
    return lambda b: ''.join(table[c] for c in b)


class Reader:
    """One open PDF. Each page is read when asked for, once."""

    def __init__(self, path):
        self.path, self.pdf, self.fonts, self.got = path, pikepdf.open(path), {}, {}
        self.hidden: dict[Any, Any] = {}  # lib/lineendfont.facts_of: the hidden soft-hyphen fonts
        self.family: dict[Any, bool] = {}  # a font's object number -> it is one of those

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def close(self):
        self.pdf.close()

    def __len__(self):
        return len(self.pdf.pages)

    def _font(self, f):
        key = f.objgen if f.objgen != (0, 0) else None
        if key is None:
            return decoder(f)
        if key not in self.fonts:
            self.fonts[key] = decoder(f)
        return self.fonts[key]

    @functools.cached_property
    def proven(self) -> bool:
        return lineendfont.proven(self.path)

    def _ours(self, font: Any) -> bool:
        """It is the hidden soft-hyphen font."""
        if font.objgen == (0, 0):
            return lineendfont.family_font(font)
        if font.objgen not in self.family:
            self.family[font.objgen] = lineendfont.family_font(font)
        return self.family[font.objgen]

    def _line_end(self, font: Any, a: Any, op: str) -> tuple[str, str, bool]:
        """An operator that draws in the hidden soft-hyphen font -> (its text, the same with the hyphen named as what it is, whether it is one soft
        hyphen in a font that is built as it should be)."""
        codes = lineendfont.codes_shown(a, op)
        data = [code.to_bytes(2, 'big') for code in codes]
        read = self._font(font)
        says = ''.join(map(read, data))
        hyphen = lineendfont.hyphen_of(codes[0]) if len(codes) == 1 and op in ('Tj', 'TJ') else None
        if hyphen is None or says != lineendfont.SOFT or lineendfont.font_problem(font, codes[0], known=self.hidden):
            return says, ''.join(f'<{code.hex()}>{read(code)}' for code in data), False
        width = lineendfont.facts_of(font, self.hidden)[3][codes[0]]
        return hyphen if self.proven else says, f'{DRAWN[hyphen]}{width:.2f}', True

    def page(self, n):
        if n not in self.got:
            self.got[n] = self._read(self.pdf.pages[n - 1])
        return self.got[n]

    def _read(self, page):
        out: list[Any] = []  # [text, in tagged content, the text as it is drawn]
        open_: list[Any] = []  # the ActualText span we are in
        unsure = []  # hidden soft hyphens that aren't as the pipeline writes them: their texts

        def put(text, tagged, drawn=None):
            (open_[-1]['under'] if open_ else out).append([text, tagged, text if drawn is None else drawn])

        def walk(owner, res, depth, marks, mode):
            fonts, forms = (res.get('/Font') or {}), (res.get('/XObject') or {})
            cur, saved, here = None, [], []  # cur: the font, its reader, whether it is the hidden soft-hyphen font
            now = was = None  # what set the last font, and the one before it
            back = None  # right after a hidden soft hyphen: what set the font before it, which has to be set again
            tagged = lambda: 'mc' in marks + here and 'art' not in marks + here
            for ins in pikepdf.parse_content_stream(owner):
                op, a = str(ins.operator), ins.operands
                if back is not None and (op != 'Tf' or list(a) != back):
                    unsure.append(lineendfont.SOFT)
                back = None
                if op in SHOW and cur is not None and a and cur[2]:
                    text, drawn, right = self._line_end(cur[0], a, op)
                    put(text, tagged(), drawn)
                    if right and mode == HIDDEN and not open_ and was is not None and now[1:] == was[1:]:
                        back = was
                    else:
                        unsure.append(text)
                elif op in SHOW and cur is not None and a:
                    parts = [a[-1]] if op != 'TJ' else [x for x in a[0] if isinstance(x, pikepdf.String)]
                    put(''.join(cur[1](bytes(s)) for s in parts if isinstance(s, pikepdf.String)), tagged())
                elif op == 'Tf' and a:
                    f = fonts.get(a[0])
                    cur = (f, self._font(f), self._ours(f)) if f is not None else None
                    was, now = now, list(a)
                elif op == 'Tr' and a:
                    mode = a[0]
                elif op in ('BDC', 'BMC'):
                    p = tagfix.bdc_props(a, res) if op == 'BDC' else None
                    kind = 'art' if a and str(a[0]) == '/Artifact' else 'mc' if p is not None and '/MCID' in p else ''
                    spoken = (
                        p is not None and '/ActualText' in p and not open_
                    )  # the outer span is the one that is read
                    here.append(kind)
                    if spoken:
                        open_.append(
                            {'text': str(p.ActualText), 'under': [], 'at': (id(here), len(here)), 'tagged': tagged()}
                        )
                elif op == 'EMC' and here:
                    if open_ and open_[-1]['at'] == (id(here), len(here)):
                        close_()
                    here.pop()
                elif op in ('BT', 'T*'):
                    put('\n', None)
                elif op == 'q':
                    saved.append((cur, mode))
                elif op == 'Q' and saved:
                    cur, mode = saved.pop()
                elif op == 'Do' and a and depth < DEPTH:
                    x = forms.get(a[0])
                    if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form':
                        walk(x, x.get('/Resources') or res, depth + 1, marks + here, mode)
            if back is not None:
                unsure.append(lineendfont.SOFT)
            while open_ and open_[-1]['at'][0] == id(here):
                close_()  # a span the stream never closed

        def close_():
            s = open_.pop()
            under = ''.join(t for t, g, _drawn in s['under'] if g is not None)
            if JOIN.sub('', unicodedata.normalize('NFC', s['text'])) == JOIN.sub(
                '', unicodedata.normalize('NFC', under)
            ):
                out.extend(s['under'])
            else:
                out.append([s['text'], s['tagged'], s['text']])

        res, up = page.obj.get('/Resources'), page.obj.get('/Parent')
        while res is None and up is not None:
            res, up = up.get('/Resources'), up.get('/Parent')  # inherited
        walk(page, res if res is not None else pikepdf.Dictionary(), 0, [], 0)
        whole, drawn = ''.join(t for t, _g, _d in out), ''.join(d for _t, _g, d in out)
        compared = 2 if drawn != whole and (unsure or not self.proven) else 0  # out's text to compare
        show = '\n'.join(l for l in (' '.join(x.split()) for x in whole.split('\n')) if l)
        return {
            'all': norm(''.join(x[compared] for x in out)),
            'tagged': norm(''.join(x[compared] for x in out if x[1])),
            'show': show,
            **({'drawn': norm(drawn)} if drawn != whole else {}),
            **({'unsure': True} if unsure else {}),
        }
