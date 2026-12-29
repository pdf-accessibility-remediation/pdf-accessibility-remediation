"""lib/hidfont.py: a corrected word written into another program's OCR text layer, in a hidden font of the pipeline's own (#224).

An OCR layer's own font can take new letters only in the shape OCRmyPDF writes (lib/apply_ocrlayer.py _ocr_font_map). Every
other layer's font holds the letters its program put there and no more, so a corrected word goes into a blank font instead: no ink, one
code per character, its meaning in the font's ToUnicode. Search, selection, copying and reading aloud then all have the
word, which spoken text (/ActualText) gives only some readers.

    widths(f)             how wide the font f draws each code, or None when that can't be read
    glyphs(ins, dec, wd, st)  one text operator, code by code, or None
    segments(gl, new)     which stretches of it change: whole words; the codes around them stay in the layer's own font
    room(gl)              a stretch's width, and how much of it is spacing after its last letter
    blank_font(pdf, vertical)  the font

lib/apply_ocrwrite.py writes (_hidden_ops); nothing here changes a page.
"""

import difflib, io, re, unicodedata
from pikepdf import Array, Dictionary, Name, String
from lib import pikeloops  # noqa: F401

CELL = 500  # a character's width across where no other is known (1/1000 em); down the page it is a full em
STEP = 50  # the blank glyphs' widths across go up by this much, to a full em: a narrow i, a wide m
TIGHT = 0.3  # tight setting takes the pen back by less than this much of a letter; a kern that takes it back further is a move
CJK = r'　-鿿豈-﫿＀-￯'  # a CJK character is a word of its own
CJK_ONE = re.compile(f'[{CJK}]')
TOKEN = re.compile(rf'\s+|\xad|[{CJK}]|[^\s\xad{CJK}]+')

LATIN = 'A-Za-zÀ-ɏḀ-ỿ0-9'
SIDEWAYS = re.compile(rf"[{LATIN}](?:[{LATIN}\u0300-\u036f'‘’ʻ.,:;&/() \xa0-]*[{LATIN}])?[.,:;)’]*")


def sideways(text):
    """Whether text lies on its side in a line printed down the page: Latin words and numbers. One letter alone stands upright."""
    t = text.strip()
    return bool(SIDEWAYS.fullmatch(t)) and len(t) > 1


def joined(a, b):
    """Whether the text a goes on in b inside a Latin word or a number: a letter alone in its piece then lies on its side with the rest."""
    return bool(re.fullmatch(f'[{LATIN}]{{2}}', a[-1:] + b[:1]))


def width(ch):
    """How wide ch is drawn across, as print does (Times), so a search for part of a word highlights that part."""
    from pdfminer.fontmetrics import FONT_METRICS

    if CJK_ONE.match(ch):
        return 1000
    w = FONT_METRICS['Times-Roman'][1].get(unicodedata.normalize('NFD', ch)[0], CELL)
    return min(max(round(w / STEP), 4), 1000 // STEP) * STEP


def units(text):
    return sum(map(width, text))


def glyph(ch):
    return width(ch) // STEP  # blank_font's glyph of that width


def widths(f):
    """(code size in bytes, code -> advance in 1/1000 em, whether the text runs down the page), or None when the font's widths can't be read."""
    try:
        return _widths(f)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        return None


def _widths(f):
    sub, enc = str(f.get('/Subtype')), str(f.get('/Encoding'))
    if sub == '/Type0':
        if enc not in ('/Identity-H', '/Identity-V'):
            return None
        d = f.DescendantFonts[0]
        v = enc == '/Identity-V'
        W = list(d.get('/W2' if v else '/W') or [])
        w = {}
        k = 0
        n = 3 if v else 1
        while k < len(W):
            if isinstance(W[k + 1], Array):
                xs = [float(x) for x in W[k + 1]]
                for j in range(0, len(xs), n):
                    w[int(W[k]) + j // n] = xs[j]
                k += 2
            else:
                for c in range(int(W[k]), int(W[k + 1]) + 1):
                    w[c] = float(W[k + 2])
                k += 2 + n
        dw = float((d.get('/DW2') or [880, -1000])[1]) if v else float(d.get('/DW', 1000))
        return 2, lambda c: w.get(c, dw), v
    if sub == '/Type3':
        return None
    if '/Widths' in f:
        first = int(f.get('/FirstChar', 0))
        ws = [float(x) for x in f.Widths]
        miss = float((f.get('/FontDescriptor') or {}).get('/MissingWidth', 0))
        return 1, lambda c: ws[c - first] if 0 <= c - first < len(ws) else miss, False
    from pdfminer.fontmetrics import FONT_METRICS  # the 14 standard fonts, not embedded: Adobe's published widths

    m = FONT_METRICS.get(str(f.get('/BaseFont')).lstrip('/'))
    if m is None:
        return None
    enc = f.get('/Encoding')
    codec = {'/WinAnsiEncoding': 'cp1252', '/MacRomanEncoding': 'mac_roman'}.get(
        str(enc if isinstance(enc, Name) else (enc or {}).get('/BaseEncoding')), 'latin-1'
    )
    return 1, lambda c: float(m[1].get(bytes([c]).decode(codec, 'replace'), 0)), False


def glyphs(ins, dec, wd, st):
    """The operator's codes, [[code, its text, how far it moves the pen, the kern after it, its own width]], and whether the text runs
    down the page; None when the codes can't be read. dec: code -> text. wd: widths(font). st: {'fs', 'tc', 'tw'} where it stands. Lengths are
    in text space, before Tz; the third holds the letter and word spacing and the kern."""
    if str(ins.operator) not in ('Tj', 'TJ', "'", '"') or wd is None:
        return None
    n, w, v = wd
    out = []
    a = ins.operands[-1]
    for x in list(a) if str(ins.operator) == 'TJ' else [a]:
        if isinstance(x, String):
            b = bytes(x)
            if len(b) % n:
                return None
            for k in range(0, len(b), n):
                c = b[k : k + n]
                code = int.from_bytes(c, 'big')
                own = w(code) / 1000 * st['fs']
                out.append([c, dec(c), own + st['tc'] + (st['tw'] if n == 1 and code == 32 else 0), 0.0, own])
        else:
            if not out:
                out.append([b'', '', 0.0, 0.0, 0.0])
            out[-1][3] += float(x)
    for g in out:
        g[2] -= g[3] / 1000 * st['fs']
    return out, v


def room(gl):
    """(how far the codes move the pen, how much of that is spacing after the last of them). The spacing is what parts the last letter from
    what comes next, so a corrected word is scaled into the rest only (#224: else it runs into the next word). Below zero where the letters
    are set tight: the last one then reaches past the pen, and so does the corrected word (else a reader sees a gap before the next piece)."""
    adv = sum(g[2] for g in gl)
    tail = gl[-1][2] - gl[-1][4] if gl else 0
    return adv, tail if abs(tail) < (abs(adv) if tail * adv > 0 else TIGHT * abs(gl[-1][4]) if gl else 0) else 0


def segments(gl, new, edits=None, edges=()):
    """[(first code, last code + 1, new text or None where it stays as it is)]: whole words change, the codes around them stay.
    edits: [(start, end, new text)] in the operator's text, when it is known which places changed; each is taken to the whole word it stands
    in (its spaces, and edges: where the page's words begin and end in the text). Without them the two texts are compared."""
    if edits is None:
        out = _changed(gl, new)
    else:
        old = ''.join(g[1] for g in gl)
        pos = [0]
        places, out, last = [], [], 0
        for g in gl:
            pos.append(pos[-1] + len(g[1]))
        ends = {
            *(edges if set(edges) <= {0, len(old)} else _word_edges(gl, old, pos, edges)),
            *(x for m in re.finditer(r'\S+', old) for x in m.span()),
        }
        for a, b, t in sorted(edits):
            lo, hi = max((e for e in ends if e <= a), default=a), min((e for e in ends if e >= b), default=b)
            if places and lo < places[-1][1]:
                places[-1][1] = max(hi, places[-1][1])
                places[-1][2].append((a, b, t))
            else:
                places.append([lo, hi, [(a, b, t)]])
        for lo, hi, xs in places:
            t = old[lo:hi]
            for a, b, r in sorted(xs, reverse=True):
                t = t[: a - lo] + r + t[b - lo :]
            g0 = max(k for k in range(len(gl) + 1) if pos[k] <= lo)
            g1 = min(k for k in range(len(gl) + 1) if pos[k] >= hi)
            if g0 < last:
                return [(0, len(gl), new)]  # one code holds letters of two words
            if g0 > last:
                out.append((last, g0, None))
            out += [(g0 + x, g0 + y, u) for x, y, u in _changed(gl[g0:g1], old[pos[g0] : lo] + t + old[hi : pos[g1]])]
            last = g1
        if last < len(gl):
            out.append((last, len(gl), None))
        k = 1
        while k < len(out):  # what stays, in one piece
            if out[k - 1][2] is None and out[k][2] is None:
                out[k - 1 : k + 1] = [(out[k - 1][0], out[k][1], None)]
            else:
                k += 1
    # one code left alone in the layer's own font: PDFium drops a piece of one empty glyph, so it goes into the hidden font as it is
    if any(t is not None for _x, _y, t in out):
        out = [
            (x, y, gl[x][1] if t is None and y - x == 1 and gl[x][1].strip(' \t\r\n\xa0\xad') else t) for x, y, t in out
        ]
    return [(0, len(gl), new)] if any(t and not fits(gl, gl[x:y]) for x, y, t in out) else out


def _word_edges(gl, old, pos, edges):
    """edges without those inside a word whose letters are set wide apart: a page shows each of them as a word of its own."""
    after = dict(zip(pos[1:], gl))
    es = sorted({0, len(old), *edges})
    drop = set()
    parted = lambda x: x in (0, len(old)) or old[x - 1].isspace() or old[x].isspace() or x in after and after[x][3] < 0
    runs, run = [], []
    for a, b in zip(es, es[1:]):  # the pieces between two edges; one letter each, three or more in a row
        if run and parted(a) or b - a != 1 or CJK_ONE.match(old[a:b]):
            runs.append(run)
            run = []
        if b - a == 1 and not old[a:b].isspace() and not CJK_ONE.match(old[a:b]):
            run.append(a)
    for r in [*runs, run]:
        if len(r) > 2:
            drop.update(r[1:])
    return set(edges) - drop


def _changed(gl, new):
    old = ''.join(g[1] for g in gl)
    a, b = TOKEN.findall(old), TOKEN.findall(new)
    ops = [
        [tag != 'equal', i1, i2, j1, j2]
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    ]
    k = 0
    while k < len(
        ops
    ):  # only added: it shares the width of the word before it (else after it), spaces between included
        o = ops[k]
        if o[0] and o[1] == o[2] and (k or k + 1 < len(ops)):
            word = False
            while k and not word:
                p = ops[k - 1]
                if p[0]:
                    word = True
                    o[1], o[3] = p[1], p[3]
                    del ops[k - 1]
                    k -= 1
                    break
                while p[1] < p[2] and not word:
                    word = not a[p[2] - 1].isspace()
                    p[2] -= 1
                    p[4] -= 1
                    o[1] -= 1
                    o[3] -= 1
                if p[1] == p[2]:
                    del ops[k - 1]
                    k -= 1
            while not word and k + 1 < len(ops):
                p = ops[k + 1]
                if p[0]:
                    word = True
                    o[2], o[4] = p[2], p[4]
                    del ops[k + 1]
                    break
                while p[1] < p[2] and not word:
                    word = not a[p[1]].isspace()
                    p[1] += 1
                    p[3] += 1
                    o[2] += 1
                    o[4] += 1
                if p[1] == p[2]:
                    del ops[k + 1]
        k += 1
    for k, o in enumerate(
        ops
    ):  # taken out between two letters (CJK): the letter before takes its room, no hole in the line
        if (
            o[0]
            and o[3] == o[4]
            and 0 < o[1]
            and o[2] < len(a)
            and not a[o[1] - 1].isspace()
            and not a[o[2]].isspace()
            and k
            and not ops[k - 1][0]
        ):
            ops[k - 1][2] -= 1
            ops[k - 1][4] -= 1
            o[1] -= 1
            o[3] -= 1
        elif o[0] and o[3] == o[4] and not k and len(ops) > 1 and CJK_ONE.match(a[o[2]]):
            p = ops[1]
            p[1] += 1
            p[3] += 1
            o[2] += 1
            o[4] += 1  # at the operator's start: the letter after
    at = [0]
    for t in a:
        at.append(at[-1] + len(t))
    pos = [0]
    for g in gl:
        pos.append(pos[-1] + len(g[1]))
    out, last = [], 0
    whole = [(0, len(gl), new)]
    for ch, i1, i2, j1, j2 in ops:
        if not ch or i1 == i2 and j1 == j2:
            continue
        x, y, t = at[i1], at[i2], ''.join(b[j1:j2])
        g0 = max(k for k in range(len(gl) + 1) if pos[k] <= x)
        g1 = min(k for k in range(len(gl) + 1) if pos[k] >= y)
        if g0 < last:
            return whole  # one code holds letters of two words
        t = old[pos[g0] : x] + t + old[y : pos[g1]]
        if g0 > last:
            out.append((last, g0, None))
        out.append((g0, g1, t))
        last = g1
    if last < len(gl):
        out.append((last, len(gl), None))
    return out


def fits(gl, part):
    """Whether part's codes move the pen the way the whole operator does, far enough to hold a word (kerns can take it back again)."""
    adv, _ = room(part)
    own = sum(abs(g[4]) for g in part)
    return adv * room(gl)[0] > 0 and abs(adv) > own * 0.02


def blank_font(pdf, vertical):
    """A Type0 font of one empty glyph that still has a box. Its codes and their ToUnicode are added as words are written
    (lib/apply_ocrwrite.py _encode, _finish_font_maps). Fixed dates: the same input gives the same bytes."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    w = 1000 if vertical else CELL
    names = ['blank'] if vertical else [f'blank{k * STEP}' for k in range(1, 1000 // STEP + 1)]
    wide = [w] if vertical else [k * STEP for k in range(1, len(names) + 1)]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(['.notdef', *names])
    fb.setupCharacterMap({})
    fb.updateHead(created=0x7C259DC0, modified=0x7C259DC0)
    p = TTGlyphPen(None)
    p.moveTo((0, 0))
    p.lineTo((0, 1))
    p.lineTo((1, 1))
    p.closePath()

    def box(x):  # out and back along one line: a box, but no ink
        q = TTGlyphPen(None)
        q.moveTo((0, 0))
        q.lineTo((x, 750))
        q.closePath()
        return q.glyph()

    fb.setupGlyf({'.notdef': p.glyph(), **{n: box(x) for n, x in zip(names, wide)}})
    fb.setupHorizontalMetrics({'.notdef': (w, 0), **{n: (x, 0) for n, x in zip(names, wide)}})
    fb.setupHorizontalHeader(ascent=1000, descent=-250)
    fb.setupNameTable({'familyName': 'HiddenCorrection', 'styleName': 'Regular'})
    fb.setupOS2()
    fb.setupPost()
    b = io.BytesIO()
    fb.save(b)
    s = pdf.make_stream(b.getvalue())
    s.Length1 = len(b.getvalue())
    nm = Name('/HiddenCorrection')
    d = Dictionary(
        Type=Name.FontDescriptor,
        FontName=nm,
        Flags=4,
        FontBBox=Array([0, -250, 1000, 1000]),
        ItalicAngle=0,
        Ascent=1000,
        Descent=-250,
        CapHeight=1000,
        StemV=80,
        FontFile2=s,
    )
    c = Dictionary(
        Type=Name.Font,
        Subtype=Name.CIDFontType2,
        BaseFont=nm,
        CIDSystemInfo=Dictionary(Registry=String('Adobe'), Ordering=String('Identity'), Supplement=0),
        FontDescriptor=pdf.make_indirect(d),
        CIDToGIDMap=pdf.make_stream(b'\0\0'),
        DW=w,
        **({'DW2': Array([880, -1000])} if vertical else {}),
    )
    return pdf.make_indirect(
        Dictionary(
            Type=Name.Font,
            Subtype=Name.Type0,
            BaseFont=nm,
            Encoding=Name('/Identity-V' if vertical else '/Identity-H'),
            DescendantFonts=Array([pdf.make_indirect(c)]),
            ToUnicode=pdf.make_stream(b''),
        )
    )
