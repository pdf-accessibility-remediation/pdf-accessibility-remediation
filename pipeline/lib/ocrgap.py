"""lib/ocrgap.py: where a word the OCR missed can be written in an OCR text layer (#215, part 1).

A person's correction may hold words the OCR missed (lib/ocrfix.parts: words added after an OCR word). Where the OCR left
a gap on the line for them, between the word before and the word after, apply.py writes them as their own hidden text in
that gap, in the layer's OCR font or the hidden font (lib/hidfont.py), at a width that fills the gap, inside the word before's
marked content (so inside its tag). Search highlights them where they are printed. Where there is no such gap, they stay
with the word before, written into its width.

    layout(ins, fonts, width)   each text-showing operator's place on its line, in its text object's space
    gap(lay, i, j, natural)     the gap between operator i and the next word j, or None with why

What counts as a gap (fixed before measuring, docs/review-ocr.md "Words the OCR missed"):
- the word before and the word after are in one text object (BT … ET: OCRmyPDF writes a line as one), on one baseline,
  with no rotation or skew in the text matrix, and the word after places itself (a Td, TD, T* or Tm before it);
- the gap's width is between GAP_MIN and GAP_MAX times the missed words' width at the line's own scaling (the layer's
  font widths at the line's median Tz): the text drawn there is squeezed to no less than half its width, or stretched to
  no more than three times it.
"""

import statistics

GAP_MIN, GAP_MAX = 0.5, 3.0
SHOW = {'Tj', 'TJ', "'", '"'}
MOVE = {'Td', 'TD', 'T*', 'Tm', "'", '"'}


def _f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def layout(ins, fonts, width):
    """ins: a content stream's instructions (pikepdf). fonts: {resource name: font}. width(font, bytes) -> (glyph widths
    in 1/1000 em, number of codes, codes that take word spacing if any), or None when the font's widths can't be read. -> {instruction index: {'bt': the index
    of its BT, 'x0', 'x1' (x1 None when its width is unknown), 'y', 'tlm': the line matrix [a, b, c, d, e, f], 'fs', 'tz',
    'tc', 'font', 'moved': a positioning operator came since the text object's previous text-showing operator}}, in the
    text object's space (the CTM left out: one text object has one)."""
    out = {}
    gs = []
    st = {'fs': 0.0, 'tz': 100.0, 'tc': 0.0, 'tw': 0.0, 'tl': 0.0, 'font': None}
    bt = None
    tm = tlm = None
    moved = False
    for i, x in enumerate(ins):
        op, a = str(x.operator), x.operands
        if op == 'q':
            gs.append(dict(st))
        elif op == 'Q':
            if gs:
                st = gs.pop()
        elif op == 'BT':
            bt = i
            tm = tlm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
            moved = True
        elif op == 'ET':
            bt = None
        elif op == 'Tf' and len(a) > 1:
            st['font'] = fonts.get(str(a[0]))
            st['fs'] = _f(a[1])
        elif op == 'Tz' and a:
            st['tz'] = _f(a[0], 100.0)
        elif op == 'Tc' and a:
            st['tc'] = _f(a[0])
        elif op == 'Tw' and a:
            st['tw'] = _f(a[0])
        elif op == 'TL' and a:
            st['tl'] = _f(a[0])
        if bt is None:
            continue
        if op in ('Td', 'TD') and len(a) > 1:
            tx, ty = _f(a[0]), _f(a[1])
            if op == 'TD':
                st['tl'] = -ty
            tlm = [
                tlm[0],
                tlm[1],
                tlm[2],
                tlm[3],
                tlm[4] + tx * tlm[0] + ty * tlm[2],
                tlm[5] + tx * tlm[1] + ty * tlm[3],
            ]
            tm = list(tlm)
            moved = True
        elif op == 'Tm' and len(a) == 6:
            tlm = [_f(v) for v in a]
            tm = list(tlm)
            moved = True
        elif op in ('T*', "'", '"'):
            ty = -st['tl']
            tlm = [tlm[0], tlm[1], tlm[2], tlm[3], tlm[4] + ty * tlm[2], tlm[5] + ty * tlm[3]]
            tm = list(tlm)
            moved = True
        if op in SHOW:
            strs = [a[-1]] if op != 'TJ' else list(a[0])
            units, n, sp, ok = 0.0, 0, 0, st['font'] is not None
            adj = 0.0
            for s in strs:
                if isinstance(s, (int, float)) or type(s).__name__ == 'Decimal':
                    adj += _f(s)
                    continue
                w = width(st['font'], bytes(s)) if ok else None
                if w is None:
                    ok = False
                    continue
                units += w[0]
                n += w[1]
                sp += w[2] if len(w) > 2 else 0
            th = st['tz'] / 100.0
            adv = (
                ((units / 1000.0) * st['fs'] + st['tc'] * n + st['tw'] * sp - adj / 1000.0 * st['fs']) * th
                if ok
                else None
            )
            x0, y = tm[4], tm[5]
            x1 = x0 + adv * tm[0] if adv is not None else None
            out[i] = {
                'bt': bt,
                'x0': x0,
                'x1': x1,
                'y': y,
                'tlm': list(tlm),
                'fs': st['fs'],
                'tz': st['tz'],
                'tc': st['tc'],
                'font': st['font'],
                'moved': moved,
                'skew': abs(tm[1]) > 1e-6 or abs(tm[2]) > 1e-6 or tm[0] <= 0,
            }
            if adv is not None:
                tm = [tm[0], tm[1], tm[2], tm[3], tm[4] + adv * tm[0], tm[5] + adv * tm[1]]
            moved = False
    return out


def line_tz(lay, bt):
    """The median horizontal scaling of the text-showing operators of one text object (the line's own scaling)."""
    tz = [v['tz'] for v in lay.values() if v['bt'] == bt]
    return statistics.median(tz) if tz else 100.0


def gap(lay, i, j, natural):
    """The gap after operator i, before the next word's operator j, for text whose width in the layer's font at size 1
    and Tz 100 is natural (in 1/1000 em). -> ({'x0', 'x1', 'width', 'tx': the Td from i's line matrix to the gap's start,
    'ratio': the gap's width over the text's width at the line's scaling}, None) or (None, why)."""
    a, b = lay.get(i), lay.get(j)
    if a is None or b is None:
        return None, 'no word after it on the line'
    if a['bt'] != b['bt']:
        return None, 'no word after it on the line'
    if a['skew'] or b['skew']:
        return None, 'rotated or skewed text'
    if a['x1'] is None:
        return None, 'its font widths are not known'
    if abs(a['y'] - b['y']) > 0.25 * max(a['fs'], b['fs'], 1e-6) * abs(a['tlm'][3] or 1):
        return None, 'no word after it on the line'
    if not b['moved']:
        return None, 'the word after it does not place itself'
    width = b['x0'] - a['x1']
    if width <= 0:
        return None, 'no gap'
    need = natural / 1000.0 * a['fs'] * line_tz(lay, a['bt']) / 100.0 * a['tlm'][0]
    if need <= 0:
        return None, 'no gap'
    ratio = width / need
    if ratio < GAP_MIN:
        return None, 'the gap is too narrow'
    if ratio > GAP_MAX:
        return None, 'the gap is too wide'
    return {
        'x0': a['x1'],
        'x1': b['x0'],
        'width': width,
        'tx': (a['x1'] - a['tlm'][4]) / a['tlm'][0],
        'ratio': ratio,
    }, None
