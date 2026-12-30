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
A page with such characters has the named text as `drawn` too, so that two files can be told to hold the same, proven or not. Ask same(page of one,
page of the other), not whether their `all` is equal.
"""

import functools, re, unicodedata
from collections.abc import Callable
from typing import Any

import pikepdf
from . import lineendfont, tagfix

SHOW = {'Tj', 'TJ', "'", '"'}
DEPTH = 5  # forms inside forms
SOFT = re.compile('[\\s\u00ad\u200b]+')
JOIN = re.compile('[\\s\u00ad\u200b\\-\u2010\u2011]+')


DRAWN = {hyphen: chr(0xFDD0 + k) for k, hyphen in lineendfont.HYPHENS.items()}  # no characters of any text


def same(a: dict[str, str], b: dict[str, str]) -> bool:
    """Two pages (Reader.page) hold the same text for a reader. A file that wasn't proven can still be the same as another, character for character."""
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

    def _shown(self, font: Any) -> Callable[[bytes], tuple[str, str]]:
        """bytes shown in this font -> (their text, the same with each hidden soft hyphen named as what it is)."""
        read = self._font(font)
        if not lineendfont.in_family(font.get('/BaseFont')):
            return lambda data: (read(data),) * 2

        def line_end(data: bytes) -> tuple[str, str]:
            text = drawn = ''
            for k in range(0, len(data), 2):
                code = data[k : k + 2]
                says, hyphen = read(code), lineendfont.hyphen_of(int.from_bytes(code, 'big'))
                hidden = (
                    says == lineendfont.SOFT and hyphen is not None
                )  # anything else is a font that was tampered with
                text += hyphen if hidden and self.proven else says
                drawn += DRAWN[hyphen] if hidden else f'<{code.hex()}>{says}'
            return text, drawn

        return line_end

    def page(self, n):
        if n not in self.got:
            self.got[n] = self._read(self.pdf.pages[n - 1])
        return self.got[n]

    def _read(self, page):
        out: list[Any] = []  # [text, in tagged content, the text as it is drawn]
        open_: list[Any] = []  # the ActualText span we are in

        def put(text, tagged, drawn=None):
            (open_[-1]['under'] if open_ else out).append([text, tagged, text if drawn is None else drawn])

        def walk(owner, res, depth, marks):
            fonts, forms = (res.get('/Font') or {}), (res.get('/XObject') or {})
            cur, saved, here = None, [], []
            tagged = lambda: 'mc' in marks + here and 'art' not in marks + here
            for ins in pikepdf.parse_content_stream(owner):
                op, a = str(ins.operator), ins.operands
                if op in SHOW and cur is not None and a:
                    parts = [a[-1]] if op != 'TJ' else [x for x in a[0] if isinstance(x, pikepdf.String)]
                    read = [cur(bytes(s)) for s in parts if isinstance(s, pikepdf.String)]
                    put(''.join(t for t, _d in read), tagged(), ''.join(d for _t, d in read))
                elif op == 'Tf' and a:
                    f = fonts.get(a[0])
                    cur = self._shown(f) if f is not None else None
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
                    saved.append(cur)
                elif op == 'Q' and saved:
                    cur = saved.pop()
                elif op == 'Do' and a and depth < DEPTH:
                    x = forms.get(a[0])
                    if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form':
                        walk(x, x.get('/Resources') or res, depth + 1, marks + here)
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
        walk(page, res if res is not None else pikepdf.Dictionary(), 0, [])
        whole, drawn = ''.join(t for t, _g, _d in out), ''.join(d for _t, _g, d in out)
        compared = 2 if drawn != whole and not self.proven else 0  # out's text to compare
        show = '\n'.join(l for l in (' '.join(x.split()) for x in whole.split('\n')) if l)
        return {
            'all': norm(''.join(x[compared] for x in out)),
            'tagged': norm(''.join(x[compared] for x in out if x[1])),
            'show': show,
            **({'drawn': norm(drawn)} if drawn != whole else {}),
        }
