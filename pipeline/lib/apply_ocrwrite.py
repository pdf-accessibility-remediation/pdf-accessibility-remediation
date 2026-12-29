"""apply_ocrwrite.py: the one writer of corrected text into the hidden text of a scanned page.

    _write_fixes(run, …)             in the layer's own font where it has the letters, else in a hidden font of the pipeline's own
                                     (lib/hidfont.py), else as spoken text
    _ocr_layout(run, …)              where each operator of the layer stands on its page

The image of the page is never touched. What was written where is kept on the run (apply_ocr.setup): verify.py, and the steps that read a
run's text later, follow it from there.
"""

import bisect, collections, itertools, re, unicodedata
from typing import Any

import pikepdf

from lib import hidfont, mcsplit, ocrgap, scripts
from lib.apply_fonts import _inherited
from lib.apply_ocrlayer import _hidden, _ocr_font_map
from lib.apply_run import ApplyRun
from lib.apply_tree import skey


def _encode(m, text):
    """text as 2-byte codes of the font m, adding a code (and its ToUnicode entry) for each character it lacks."""
    out = bytearray()
    for ch in text:
        if ch not in m['rev']:
            code = max(m['cmap']) + 1
            if code > 0xFFFF:
                return None
            m['cmap'][code] = ch
            m['rev'][ch] = code
            m['added'][code] = ch
            # the width of the letter without its mark (ō as o), else the default
            base = unicodedata.normalize('NFD', ch)[0]
            m['widths'][code] = (
                float(hidfont.width(ch))
                if m.get('hidden')
                else m['widths'].get(m['rev'][base], m['dw'])
                if base in m['rev'] and base != ch
                else m['dw']
            )
        out += m['rev'][ch].to_bytes(2, 'big')
    return bytes(out)


def _width(m, codes):
    return sum(m['widths'].get(c, m['dw']) for c in codes)


def _glyph_at(table: bytearray, code: int) -> int:
    """The glyph a font's CIDToGIDMap gives a code, 0 past its end."""
    return int.from_bytes(table[2 * code : 2 * code + 2], 'big') if 2 * code + 2 <= len(table) else 0


def _finish_font_maps(run: ApplyRun):
    """Writes each changed OCR font's ToUnicode (bfchar blocks of 100) and gives its new codes a real glyph: the glyph of
    the letter without its mark (ō → o), else the font's first non-empty glyph. The text is invisible: only the code's
    meaning matters, and PDF/UA forbids .notdef."""
    for m in run._FONT_MAPS.values():
        if not m or not m['added']:
            continue
        f = m['font']
        d = f.DescendantFonts[0]
        g = bytearray(d.CIDToGIDMap.read_bytes())
        first = next((_glyph_at(g, c) for c in sorted(m['cmap']) if c not in m['added'] and _glyph_at(g, c)), 1)
        for code, ch in sorted(m['added'].items()):
            base = unicodedata.normalize('NFD', ch)[0]
            want = (
                hidfont.glyph(ch)
                if m.get('hidden')
                else _glyph_at(g, m['rev'][base])
                if base in m['rev'] and m['rev'][base] not in m['added']
                else 0
            )
            if len(g) < 2 * code + 2:
                g += b'\x00' * (2 * code + 2 - len(g))
            g[2 * code : 2 * code + 2] = (want or first).to_bytes(2, 'big')
        d.CIDToGIDMap.write(bytes(g))
        if '/W' in d or any(m['widths'][c] != m['dw'] for c in m['added']):
            W = d.get('/W') or pikepdf.Array()
            for code in sorted(m['added']):
                W.append(code)
                W.append(pikepdf.Array([m['widths'][code]]))
            d.W = W
        items = sorted(m['cmap'].items())
        blocks = []
        for k in range(0, len(items), 100):
            part = items[k : k + 100]
            blocks.append(
                f'{len(part)} beginbfchar\n'
                + ''.join(f'<{c:04X}> <{t.encode("utf-16-be").hex().upper()}>\n' for c, t in part)
                + 'endbfchar\n'
            )
        f.ToUnicode.write(
            (
                '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo\n<</Registry (Adobe)\n/Ordering (UCS)\n'
                '/Supplement 0\n>> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\n'
                'endcodespacerange\n'
                + ''.join(blocks)
                + 'endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
            ).encode('latin-1')
        )
        m['added'] = {}


def _map_stretch(was, codes, new):
    """The codes of a changed stretch: word by word when both hold as many words, else the whole stretch. was: their entries before;
    codes: their text; new: the text now."""
    old = ''.join(codes)
    at = [k for k, c in enumerate(codes) for _ in c]
    a, b = [x.span() for x in re.finditer(r'\S+', old)], [x.span() for x in re.finditer(r'\S+', new)]
    lo, hi = was[0][0], was[-1][1]
    if len(a) != len(b) or not a:
        return [(lo, hi, ch) for ch in new]
    out = []
    for j, ch in enumerate(new):
        k = next((k for k, (x, y) in enumerate(b) if x <= j < y), None)
        if k is not None:
            g = was[at[a[k][0]] : at[a[k][1] - 1] + 1]
        else:
            n = sum(1 for x, y in b if y <= j)
            g = was[at[a[n - 1][1] - 1] + 1 if n else 0 : at[a[n][0]] if n < len(a) else len(was)] or [
                was[-1] if n else was[0]
            ]
        out.append((g[0][0], g[-1][1], ch))
    return out


STRETCH = 1.25  # a short word is stretched no further over the old word's room, the rest stays empty: Preview takes the gap after wide letters for no space


def _hidden_map(run: ApplyRun, vertical):
    if vertical not in run._HID:
        f = hidfont.blank_font(run.pdf, vertical)
        w = 1000.0 if vertical else float(hidfont.CELL)
        run._HID[vertical] = run._FONT_MAPS[f.objgen] = {
            'font': f,
            'cmap': {1: ' '},
            'rev': {' ': 1},
            'added': {1: ' '},
            'widths': {1: w if vertical else float(hidfont.width(' '))},
            'dw': w,
            'hidden': not vertical,
        }
    return run._HID[vertical]


def _hidden_name(fonts, m):
    """The name m's font has in these resources: never one the page already uses for another font (a remediated PDF used as a source has /HC0)."""
    nm = 'HCV' if str(m['font'].Encoding) == '/Identity-V' else 'HC'
    k = next(k for k in itertools.count() if f'/{nm}{k}' not in fonts or fonts[f'/{nm}{k}'].objgen == m['font'].objgen)
    fonts[f'/{nm}{k}'] = m['font']
    return f'/{nm}{k}'


_ins = lambda ops, op: pikepdf.ContentStreamInstruction(ops, pikepdf.Operator(op))


def _hidden_text(run: ApplyRun, text, adv, tail, vertical, st, whole=False, spaced=1.0):
    """The instructions that draw text in the hidden font over a stretch adv wide (before Tz; tail of it is the spacing after its last letter),
    the layer's font and spacing put back, the pen at the stretch's end. whole: the text goes on at once after it, so it fills the stretch.
    spaced: how far apart the old letters stood, as a share of their own widths."""
    tz, x = st[2], st[4]
    m = _hidden_map(run, vertical)
    nm = _hidden_name(x['res']['/Font'], m)
    c = _encode(m, text)
    n = len(c) // 2
    rest = 0
    # down the page Tz does nothing: smaller letters where more must fit
    fs = min(x['fs'], round(-adv / n, 4)) if vertical else x['fs']
    out = [_ins([pikepdf.Name(nm), fs], 'Tf')]
    if vertical:
        out.append(_ins([round((adv + n * fs) / n, 5)], 'Tc'))
    else:
        w = hidfont.units(text) / 1000 * x['fs']
        inner = adv - tail
        z = inner / w if whole else min(inner / w, STRETCH * (spaced if spaced > 1.5 else 1))
        rest = adv - z * w
        out += [_ins([0], 'Tc'), _ins([round(z * tz, 4)], 'Tz')]
    if x['tw']:
        out.append(_ins([0], 'Tw'))
    out += [_ins([pikepdf.String(c)], 'Tj'), _ins([pikepdf.Name(x['name']), x['fs']], 'Tf'), _ins([x['tc']], 'Tc')]
    if not vertical:
        out.append(_ins([tz], 'Tz'))
    if x['tw']:
        out.append(_ins([x['tw']], 'Tw'))
    if abs(rest) > 0.001 * x['fs']:
        out.append(_ins([pikepdf.Array([round(-rest / x['fs'] * 1000, 4)])], 'TJ'))
    return out, n


def _hidden_sideways(run: ApplyRun, text, adv, st, tlm, at, whole, size):
    """The instructions that draw Latin words turned a quarter to the right, down a column, over a stretch adv long that begins at down the
    line from its matrix tlm; the layer's font, the line's matrix and the pen are put back. whole: as _hidden_text (Chrome's engine reads a space in the room left).
    size: the matrix's first two numbers, or those of the piece the word goes on in."""
    tz, x = st[2], st[4]
    fs = x['fs']
    m = _hidden_map(run, False)
    nm = _hidden_name(x['res']['/Font'], m)
    c = _encode(m, text)
    a, b_, c_, d, e, f = tlm
    dx = -0.35 * fs  # the column's middle runs through the words'
    turn = [-c_, -d, *size, e + dx * size[0] + at * c_, f + dx * size[1] + at * d]
    w = hidfont.units(text) / 1000 * fs
    out = [
        _ins([pikepdf.Name(nm), fs], 'Tf'),
        _ins([0], 'Tc'),
        _ins([round((-adv / w if whole else min(-adv / w, STRETCH)) * 100, 4)], 'Tz'),
    ] + ([_ins([0], 'Tw')] if x['tw'] else [])
    out += [
        _ins([round(v, 5) for v in turn], 'Tm'),
        _ins([pikepdf.String(c)], 'Tj'),
        _ins([pikepdf.Name(x['name']), fs], 'Tf'),
        _ins([x['tc']], 'Tc'),
        _ins([tz], 'Tz'),
    ]
    if x['tw']:
        out.append(_ins([x['tw']], 'Tw'))
    return out + [
        _ins([round(v, 5) for v in tlm], 'Tm'),
        _ins([pikepdf.Array([pikepdf.String(b''), round(-(at + adv) / fs * 1000, 4)])], 'TJ'),
    ], len(c) // 2


def _hidden_kept(run: ApplyRun, g, st):
    """The instructions that draw the letters g of a line printed down the page as they are, each at its own place, in the hidden font: PDFium
    (Chrome) reads no text down the page in most layers' own fonts, and a corrected word alone, without its line, says little."""
    x = st[4]
    fs = x['fs']
    m = _hidden_map(run, True)
    nm = _hidden_name(x['res']['/Font'], m)
    arr = []
    for y in g:
        arr += [pikepdf.String(_encode(m, y[1])), round(-(y[2] + fs) / fs * 1000, 4)]
    return (
        [_ins([pikepdf.Name(nm), fs], 'Tf'), _ins([0], 'Tc')]
        + ([_ins([0], 'Tw')] if x['tw'] else [])
        + [_ins([pikepdf.Array(arr)], 'TJ'), _ins([pikepdf.Name(x['name']), fs], 'Tf'), _ins([x['tc']], 'Tc')]
        + ([_ins([x['tw']], 'Tw')] if x['tw'] else [])
    )


def _hidden_ops(run: ApplyRun, gl, vertical, st, segs, goes_on=False, tlm=None, side={}):
    """The instructions that draw segs (hidfont.segments): [(instruction, its source text or None, codes added, the stretch's number)]. Kept
    stretches stay in the layer's font, changed ones go into the hidden font. goes_on: the operator's last word goes on in the next operator.
    side: {a stretch that lies on its side, from the line's matrix tlm: its size, as _hidden_sideways takes it}."""
    out = []
    fs = st[4]['fs']
    for j, (a, b, t) in enumerate(segs):
        g = gl[a:b]
        was = ''.join(y[1] for y in g)
        adv, tail = hidfont.room(g)
        if t is None and vertical and all(len(y[1]) == 1 for y in g):
            out += [(x, was if str(x.operator) == 'TJ' else None, 0, j) for x in _hidden_kept(run, g, st)]
        elif t is None:
            arr, buf = [], b''
            for y in g:
                buf += y[0]
                if y[3]:
                    arr += ([pikepdf.String(buf)] if buf else []) + [round(y[3], 4)]
                    buf = b''
            if buf:
                arr.append(pikepdf.String(buf))
            out.append(
                (
                    _ins([pikepdf.Array(arr)], 'TJ') if any(y[3] for y in g) else _ins([pikepdf.String(buf)], 'Tj'),
                    was,
                    0,
                    j,
                )
            )
        elif not t:
            # taken out: only its room
            out.append(
                (
                    _ins([pikepdf.Array([pikepdf.String(b'')] * vertical + [round(-adv / fs * 1000, 4)])], 'TJ'),
                    was,
                    -sum(1 for y in g if y[0]),
                    j,
                )
            )
        else:
            after = next(
                (x for x in (u if u is not None else ''.join(y[1] for y in gl[c:d]) for c, d, u in segs[j + 1 :]) if x),
                None,
            )
            on = goes_on if after is None else not after[0].isspace() and tail <= fs / 6
            if vertical:
                tail = 0
            if j in side:
                ops, n = _hidden_sideways(run, t, adv, st, tlm, sum(y[2] for y in gl[:a]), on, side[j])
            else:
                ops, n = _hidden_text(
                    run,
                    t,
                    adv,
                    min(tail, 0) if on else tail,
                    vertical,
                    st,
                    whole=on or bool(scripts.CJK.match(t.rstrip()[-1:] or ' ')),
                    spaced=(adv - tail) / (sum(abs(y[4]) for y in g) or adv),
                )
            for x in ops:
                out.append(
                    (
                        x,
                        was if str(x.operator) == 'Tj' else None,
                        n - sum(1 for y in g if y[0]) if str(x.operator) == 'Tj' else 0,
                        j,
                    )
                )
    return out


def _forget_content(run: ApplyRun, pno, c, ckey):
    """A container's text was written: the counts and reads kept for the language step are read again from it (#215)."""
    run._REWRITTEN_PAGES.clear()
    if ckey == 'page':
        for d in (run._CONTENT, run._PCOUNT):
            d.pop(pno, None)
        run._SPOKEN.pop((pno, None), None)
    else:
        for d in (run._FINS, run._FBYTES, run._FCOUNT, run._FPROPS):
            d.pop(c.objgen, None)
        run._SPOKEN.pop((pno, c.objgen), None)


_flat = lambda p: p if isinstance(p, str) else ''.join(map(_flat, p))


def _log_rewrites(run: ApplyRun):
    """log['ocr_text_rewritten']: {page: [[old, new], …]}, what verify.py allows to differ in the page text. A word the OCR
    missed, written in the gap after an OCR word (#215), is in that word's pair (its marked content reads both), and listed
    again in log['ocr_text_added']: {page: [[OCR word, added words], …]}."""
    num = {p.obj.objgen: n for n, p in enumerate(run.pages, 1)}
    run.log['ocr_text_rewritten'] = {
        str(num[k]): v for k, v in sorted(run._REWRITES.items(), key=lambda kv: num[kv[0]]) if v
    }
    run.log['ocr_text_rewritten_at'] = {
        str(num[k]): run._REWRITE_AT[k] for k, v in sorted(run._REWRITES.items(), key=lambda kv: num[kv[0]]) if v
    }
    if run._ADDED:
        run.log['ocr_text_added'] = {
            str(num[k]): v for k, v in sorted(run._ADDED.items(), key=lambda kv: num[kv[0]]) if v
        }


def _ocr_layout(run: ApplyRun, page, conts, ckey, lays):
    """Where each text operator of a container stands (lib/ocrgap.layout); lays caches it."""
    if ckey not in lays:
        c = conts[ckey][0]
        res = (
            (_inherited(page, '/Resources') or {})
            if ckey == 'page'
            else (c.get('/Resources') or _inherited(page, '/Resources') or {})
        )

        def width(font, b):
            fm = _ocr_font_map(run, font)
            if fm is None:  # #224: another program's layer, by its font's own widths
                wd = hidfont.widths(font) if font is not None else None
                if wd is None or wd[2] or len(b) % wd[0]:
                    return None
                cs = [int.from_bytes(b[k : k + wd[0]], 'big') for k in range(0, len(b), wd[0])]
                return sum(map(wd[1], cs)), len(cs), cs.count(32) if wd[0] == 1 else 0
            if len(b) % 2:
                return None
            cs = [int.from_bytes(b[k : k + 2], 'big') for k in range(0, len(b), 2)]
            return _width(fm, cs), len(cs)

        lays[ckey] = ocrgap.layout(conts[ckey][1], {str(k): v for k, v in (res.get('/Font') or {}).items()}, width)
    return lays[ckey]


def _run_map(run: ApplyRun, pno, m, ins_list, res, at):
    """Read the run m for _RUN_MAP as its codes stand now; at gets {instruction index: [m, its first code's number in the run, codes]}."""
    try:
        a, z = mcsplit.find_run(ins_list, m, res)
        s = mcsplit._scan_state(ins_list, 0, a, [0, None, []], res.get('/Font'))
        us = mcsplit._run_segs_units(ins_list, res.get('/Font'), a, z, s, s[0] > 0)[1]
    except (mcsplit.Refuse, TypeError):
        run._RUN_MAP[(pno, m)] = None
        return
    mp = run._RUN_MAP.setdefault((pno, m), [(k, k, None) for k in range(len(us))])
    if mp is not None and len(mp) != len(us):
        run._RUN_MAP[(pno, m)] = None
    for k, u in enumerate(us):
        at.setdefault(u['i'], [m, k, 0])[2] += 1


def _mcid_of(state: dict[Any, Any], ckey: Any, i: int) -> int | None:
    """The marked run that operator i of a container stands in (state: what _page_text_ops noted of each operator)."""
    return (tuple(state.get((ckey, i)) or ()) + (None,) * 4)[3]


def _where_written(
    conts: dict[Any, Any],
    state: dict[Any, Any],
    olds: dict[Any, str],
    texts_at: list[int],
    ckey: Any,
    i: int,
    mc: int | None,
    was: str,
    left: str = '',
    right: str = '',
) -> list[Any]:
    """verify.py's note of where a text was written: its run, and True when letters touch it there (left, right: its neighbours in
    its own operator). olds: the operators' texts; texts_at: which operators of this container have one, in order."""
    k = bisect.bisect_left(texts_at, i)
    before = texts_at[k - 1 : k]
    after = [j for j in texts_at[k : k + 2] if j != i][:1]
    left = left or ''.join(olds[(ckey, j)][-1] for j in before if _mcid_of(state, ckey, j) == mc)
    right = right or ''.join(olds[(ckey, j)][0] for j in after if _mcid_of(state, ckey, j) == mc)
    inside = bool(
        left and was[:1].isalpha() and left[-1].isalpha() or right and was[-1:].isalpha() and right[0].isalpha()
    )
    return [None if ckey == 'page' else skey(conts[ckey][0]), mc, *([True] if inside else [])]


class _Fixes:
    """What one call of _write_fixes works on. A container is the page's own content ('page') or a form's; an operator is named by
    (its container's key, its place among the instructions)."""

    page: Any
    conts: dict[Any, tuple]  # key -> (the page or the form, its instructions)
    wrap: dict[Any, dict]  # key -> {instruction: its new text}
    state: dict[tuple, tuple]  # operator -> _page_text_ops()'s state of it
    spans: bool  # spoken text only
    olds: dict[tuple, str] | None  # operator -> its text
    adds: dict[tuple, dict]  # operator -> the words written after it
    fit: dict[tuple, dict] | None  # operator -> _fit()'s place for the hidden font
    pno: int | None
    n_rw: int  # operators rewritten
    n_sp: int  # operators wrapped

    def __init__(self, page, conts, wrap, state, spans, olds, adds, fit):
        self.page = page
        self.conts = conts
        self.wrap = wrap
        self.state = state
        self.spans = spans
        self.olds = olds
        self.adds = adds
        self.fit = fit


class _Container:
    """One container while it is written again."""

    ckey: Any
    w: dict[int, str]  # its part of _Fixes.wrap
    c: Any  # the page or the form
    ins_list: list  # its instructions as they are
    out: list  # and as they will be
    src: dict[int, str]  # for run._SOURCE: place in `out` -> the source's text
    prev: dict[int, str]  # the same from the last writing, by place in ins_list
    keeps: dict[int, tuple]  # for run._PAIR: place in `out` -> (its pair in _REWRITES, …)
    noted: dict[int, tuple]  # the same from the last writing, by place in ins_list
    hit: set[int]  # the runs (MCIDs) changed here
    at_: dict[int, tuple]  # operator -> where its codes stand in its run (_run_map)
    edits_: dict[int, list]  # run -> the stretches of its _RUN_MAP that change
    seq_: list[int]  # the operators with text, in order

    def __init__(self, ckey):
        self.ckey = ckey


def _put_added(run: ApplyRun, fixes: _Fixes, box: _Container, out, ckey, i, st_, mc, rewritten):
    ad = fixes.adds.get((ckey, i))
    n_out = len(out) - 1
    if not ad:
        return
    m = _ocr_font_map(run, st_[0])
    tz = st_[2]
    before = (fixes.olds or {}).get((ckey, i), '')
    text = ad['text']
    if m is None:
        # a space on both sides, whatever the layer has there: the next word may stand in the same run
        text = ('' if fixes.wrap.get(ckey, {}).get(i, before)[-1:].isspace() else ' ') + text.strip() + ' '
        W = ad['width'] / ad['a'] / (tz / 100.0)
        ops, n = _hidden_text(run, text, W, 0, False, st_, whole=True)
        k = next(k for k, x in enumerate(ops) if str(x.operator) == 'Tj')
        box.src[len(out) + k] = ''
        out += ops + [_ins([pikepdf.Array([round(W / st_[4]['fs'] * 1000, 4)])], 'TJ')]
    else:
        codes_ = _encode(m, text)
        if not codes_:
            return
        cs = [int.from_bytes(codes_[k : k + 2], 'big') for k in range(0, len(codes_), 2)]
        n = len(cs)
        adv = (_width(m, cs) / 1000.0 * ad['fs'] + ad['tc'] * n) * ad['a']
        if adv <= 0:
            return
        out += [
            _ins([round(ad['tx'], 4), 0], 'Td'),
            _ins([round(100.0 * ad['width'] / adv, 4)], 'Tz'),
            _ins([pikepdf.String(codes_)], 'Tj'),
            _ins([tz], 'Tz'),
            _ins([round(-ad['tx'], 4), 0], 'Td'),
        ]
        box.src[len(out) - 3] = ''  # words the source doesn't have
    mp = run._RUN_MAP.get((fixes.pno, mc))
    if mp and i in box.at_:
        if m:
            run._RUN_MAP[(fixes.pno, mc)] = None
        else:
            k = box.at_[i][1] + box.at_[i][2]
            h = mp[k - 1][1]
            box.edits_[mc].append((k, k, [(h, h + 1, '\0' + ch) for ch in text]))
    if rewritten and i in box.noted:
        pair, all_, in_, j = box.noted[i]
        in_[j] = [in_[j], text]
        pair[1] = _flat(all_)
    elif rewritten:
        run._REWRITES[fixes.page.obj.objgen][-1][1] += text
    elif i in box.noted:
        pair, all_, in_, j = box.noted[i]
        in_[j] = [in_[j], text]
        pair[1] = _flat(all_)
        box.keeps[n_out] = (pair, all_, in_[j], 0)
    else:
        pair = [before, before + text]
        run._REWRITES[fixes.page.obj.objgen].append(pair)
        all_ = [before, text]
        box.keeps[n_out] = (pair, all_, all_, 0)
        # #215 review 03 L4: keep len(at) == len(pairs)
        run._REWRITE_AT[fixes.page.obj.objgen].append([None if ckey == 'page' else skey(fixes.conts[ckey][0]), mc])
    run._ADDED[fixes.page.obj.objgen].append([before.strip(), text.strip()])
    if mc is not None and fixes.pno:
        if i in fixes.wrap.get(ckey, {}):
            run._RUN_SUBS[(fixes.pno, mc)][-1] = (
                run._RUN_SUBS[(fixes.pno, mc)][-1][0],
                run._RUN_SUBS[(fixes.pno, mc)][-1][1] + text,
            )
        else:
            run._RUN_SUBS[(fixes.pno, mc)].append((before, before + text))
        run._RUN_DELTA[(fixes.pno, mc)] += n
        run._RUN_REWRITTEN.add((fixes.pno, mc))


def _write_container(run: ApplyRun, fixes: _Fixes, ckey):
    """One container written again: the page, or a form it draws."""
    box = _Container(ckey)
    box.w = fixes.wrap.get(box.ckey, {})
    box.c, box.ins_list = fixes.conts[box.ckey]
    box.out = []
    box.src, box.prev = {}, run._SOURCE.get((fixes.page.obj.objgen, box.ckey), {})
    box.keeps, box.noted = {}, dict(run._PAIR.get((fixes.page.obj.objgen, box.ckey), {}))
    # the runs changed here
    box.hit = (
        {_mcid_of(fixes.state, box.ckey, i) for i in [*box.w, *(k for ck, k in fixes.adds if ck == box.ckey)]} - {None}
        if fixes.pno
        else set()
    )
    box.at_, box.edits_ = {}, collections.defaultdict(list)
    box.seq_ = sorted(i for ck, i in fixes.olds or {} if ck == box.ckey and fixes.olds[(ck, i)])
    res_ = (
        (_inherited(fixes.page, '/Resources') or {})
        if box.ckey == 'page'
        else (box.c.get('/Resources') or _inherited(fixes.page, '/Resources') or {})
    )
    for m_ in box.hit:
        _run_map(run, fixes.pno, m_, box.ins_list, res_, box.at_)
        if run._RUN_SUBS.get((fixes.pno, m_)):
            # changed before: run_text_now starts from the run's beginning again
            run._RUN_SUBS[(fixes.pno, m_)].append(None)
    for i, ins in enumerate(box.ins_list):
        _write_operator(run, fixes, box, i, ins)
    for m_, es in box.edits_.items():
        if run._RUN_MAP.get((fixes.pno, m_)):
            for a, b, xs in sorted(es, key=lambda e: e[:2], reverse=True):
                run._RUN_MAP[(fixes.pno, m_)][a:b] = xs
    run._SOURCE[(fixes.page.obj.objgen, box.ckey)] = box.src
    run._PAIR[(fixes.page.obj.objgen, box.ckey)] = box.keeps
    data = pikepdf.unparse_content_stream(box.out)
    if box.ckey == 'page':
        box.c.obj.Contents = run.pdf.make_stream(data)
    else:
        box.c.write(data)
    _forget_content(run, fixes.pno, box.c, box.ckey)


def _write_operator(run: ApplyRun, fixes: _Fixes, box: _Container, i, ins):
    """One instruction, as it was or changed."""
    if i not in box.w:
        _keep_operator(run, fixes, box, i, ins)
        return
    st_ = tuple(fixes.state.get((box.ckey, i)) or (None, 0, 100.0))
    f, tr, tz = st_[:3]
    mc = st_[3] if len(st_) > 3 else None
    m = _ocr_font_map(run, f) if tr == 3 and str(ins.operator) == 'Tj' and not fixes.spans else None
    # #224: several words in one operator (OCRmyPDF writes one in each): only the changed ones are written, so a later step can follow the others
    if (
        m
        and (box.ckey, i) in (fixes.fit or {})
        and len((fixes.olds or {}).get((box.ckey, i), '').split()) > 1
        and _hidden(run, ins, st_) is not None
    ):
        m = None
    old = bytes(ins.operands[0]) if m else b''
    new = _encode(m, box.w[i]) if m and len(old) % 2 == 0 and old else None
    hid = _hidden(run, ins, st_) if m is None and not fixes.spans else None
    if mc is not None and fixes.pno:
        run._RUN_SUBS[(fixes.pno, mc)].append(((fixes.olds or {}).get((box.ckey, i), ''), box.w[i]))
    if new:
        _rewrite_in_place(run, fixes, box, i, m, old, new, st_, mc, tz)
    elif hid:
        _rewrite_hidden(run, fixes, box, i, ins, hid, st_, mc)
    else:
        _wrap_spoken(run, fixes, box, i, ins, st_, mc, tr)


def _keep_operator(run: ApplyRun, fixes: _Fixes, box: _Container, i, ins):
    """An instruction that stays: what is known of its text moves with it, and a word the OCR missed may follow it."""
    box.out.append(ins)
    if i in box.prev:
        box.src[len(box.out) - 1] = box.prev[i]
    if i in box.noted:
        box.keeps[len(box.out) - 1] = box.noted[i]
    in_run = _mcid_of(fixes.state, box.ckey, i)
    if in_run in box.hit and (box.ckey, i) not in fixes.adds and (fixes.olds or {}).get((box.ckey, i), '').strip():
        # unchanged: run_text_now steps past it
        run._RUN_SUBS[(fixes.pno, in_run)].append((fixes.olds[(box.ckey, i)],) * 2)
    if (box.ckey, i) in fixes.adds:
        st_ = tuple(fixes.state.get((box.ckey, i)) or (None, 0, 100.0))
        _put_added(run, fixes, box, box.out, box.ckey, i, st_, st_[3] if len(st_) > 3 else None, False)


def _rewrite_in_place(run: ApplyRun, fixes: _Fixes, box: _Container, i, m, old, new, st_, mc, tz):
    """The printed spelling as the operator's own text, in the OCR layer's font (map m) and at the same width."""
    was = ''.join(m['cmap'].get(int.from_bytes(old[k : k + 2], 'big'), '') for k in range(0, len(old), 2))
    run._REWRITTEN[fixes.page.obj.objgen].append(was)
    own = [box.w[i]]  # the operator's own words: a later step changes these, and words written after it stay
    if i in box.noted:
        pair, all_, in_, j = box.noted[i]
        in_[j] = own
        pair[1] = _flat(all_)
    else:
        pair = [was, box.w[i]]
        all_ = [own]
        box.noted[i] = (pair, all_, all_, 0)
        run._REWRITES[fixes.page.obj.objgen].append(pair)
        # verify finds the pair at its own run
        run._REWRITE_AT[fixes.page.obj.objgen].append(
            _where_written(fixes.conts, fixes.state, fixes.olds, box.seq_, box.ckey, i, mc, was)
        )
    if mc is not None and fixes.pno:
        run._RUN_MAP[(fixes.pno, mc)] = None
        run._RUN_DELTA[(fixes.pno, mc)] += len(new) // 2 - len(old) // 2
        run._RUN_REWRITTEN.add((fixes.pno, mc))
        if not (fixes.olds or {}).get((box.ckey, i)):
            run._RUN_SUBS[(fixes.pno, mc)][-1] = (was, box.w[i])
    codes = lambda b: [int.from_bytes(b[k : k + 2], 'big') for k in range(0, len(b), 2)]
    scale = tz * _width(m, codes(old)) / (_width(m, codes(new)) or 1)
    box.out += [
        pikepdf.ContentStreamInstruction([round(scale, 4)], pikepdf.Operator('Tz')),
        pikepdf.ContentStreamInstruction([pikepdf.String(new)], pikepdf.Operator('Tj')),
        pikepdf.ContentStreamInstruction([tz], pikepdf.Operator('Tz')),
    ]
    box.src[len(box.out) - 2] = box.prev.get(i, was)
    box.keeps[len(box.out) - 2] = (pair, all_, own, 0)
    fixes.n_rw += 1
    run._RW_KEYS.add((box.ckey, i))
    _put_added(run, fixes, box, box.out, box.ckey, i, st_, mc, True)


def _rewrite_hidden(run: ApplyRun, fixes: _Fixes, box: _Container, i, ins, hid, st_, mc):
    """The words that change go into the pipeline's hidden font (_hidden_ops, #224); the rest of the operator stays as it was."""
    gl, vert = hid
    op = str(ins.operator)
    was = ''.join(g[1] for g in gl)
    fx = (fixes.fit or {}).get((box.ckey, i)) or {}
    nx = fx.get('next')
    if op == '"':
        box.out += [_ins([ins.operands[0]], 'Tw'), _ins([ins.operands[1]], 'Tc')]
    if op in ("'", '"'):
        box.out.append(_ins([], 'T*'))
    segs = hidfont.segments(gl, box.w[i], fx.get('subs'), fx.get('edges', ()))
    goes_on = (
        bool(nx) and not (fixes.wrap.get(nx[0], {}).get(nx[1], (fixes.olds or {}).get(nx, '')) or ' ')[0].isspace()
    )
    lay = _ocr_layout(run, fixes.page, fixes.conts, box.ckey, {}) if vert else {}
    tlm = lay[i]['tlm'] if i in lay and lay[i]['moved'] else None  # the pen's place is known only there
    side = {k: tlm[:2] for k, (_a, _b, t) in enumerate(segs) if tlm and t and hidfont.sideways(t)}
    # one letter whose word goes on in the piece b lies as it does, in its size
    for k, b, before in ((0, fx.get('prev'), True), (len(segs) - 1, nx, False)):
        t = segs[k][2]
        o = fixes.wrap.get(b[0], {}).get(b[1], '') if b else ''
        if tlm and t and len(t) == 1 and hidfont.joined(*((o, t) if before else (t, o))):
            g = lay.get(b[1]) if b[0] == box.ckey else None
            side[k] = [v * g['fs'] / st_[4]['fs'] for v in g['tlm'][:2]] if g and g['moved'] else tlm[:2]
    if len(segs) - 1 in side and not goes_on:
        # Preview joins a word on its side to the next line's without it
        segs[-1] = (*segs[-1][:2], segs[-1][2].rstrip() + ' ')
    texts = [''.join(g[1] for g in gl[a:b]) if t is None else t for a, b, t in segs]
    now = ''.join(texts)
    run._REWRITTEN[fixes.page.obj.objgen].append(was)
    # a soft hyphen keeps its own code, which pdfplumber reads as a space: only the stretches that change are listed
    split_ = '\xad' in was and i not in box.noted
    if i in box.noted:
        pair, all_, in_, j = box.noted[i]
        in_[j] = texts
        pair[1] = _flat(all_)
    for a, b, t in (
        () if i in box.noted else [(0, len(gl), now)] if not split_ else [x for x in segs if x[2] is not None]
    ):
        x = ''.join(g[1] for g in gl[a:b])
        pair = [x, t]
        run._REWRITES[fixes.page.obj.objgen].append(pair)
        if not split_:
            all_ = [texts]
            box.noted[i] = (pair, all_, all_, 0)
        left, right = ''.join(g[1] for g in gl[:a])[-1:], ''.join(g[1] for g in gl[b:])[:1]
        run._REWRITE_AT[fixes.page.obj.objgen].append(
            _where_written(fixes.conts, fixes.state, fixes.olds, box.seq_, box.ckey, i, mc, x, left, right)
        )
    if mc is not None and fixes.pno:
        run._RUN_SUBS[(fixes.pno, mc)][-1] = (run._RUN_SUBS[(fixes.pno, mc)][-1][0] or was, now)
    mp = run._RUN_MAP.get((fixes.pno, mc))
    if mp and i in box.at_:
        for a, b, t in segs:
            # the stretch among the run's own codes
            n_a, n_b = (box.at_[i][1] + sum(1 for g in gl[:k] if g[0]) for k in (a, b))
            if t is not None and n_b > n_a:
                stretch = _map_stretch(mp[n_a:n_b], [g[1] or ' ' for g in gl[a:b] if g[0]], t)
                box.edits_[mc].append((n_a, n_b, stretch))
    for x, s_, d_, j in _hidden_ops(run, gl, vert, st_, segs, goes_on, tlm, side):
        box.out.append(x)
        if segs[j][2] is None and not split_:
            box.keeps[len(box.out) - 1] = (pair, all_, texts, j)
        if s_ is not None:
            box.src[len(box.out) - 1] = box.prev.get(i, s_) if len(segs) == 1 else s_
        if mc is not None and fixes.pno:
            run._RUN_DELTA[(fixes.pno, mc)] += d_
    if mc is not None and fixes.pno:
        run._RUN_REWRITTEN.add((fixes.pno, mc))
    fixes.n_rw += 1
    run._RW_KEYS.add((box.ckey, i))
    _put_added(run, fixes, box, box.out, box.ckey, i, st_, mc, True)


def _wrap_spoken(run: ApplyRun, fixes: _Fixes, box: _Container, i, ins, st_, mc, tr):
    """The printed spelling as spoken text around the operator."""
    box.out += [
        pikepdf.ContentStreamInstruction(
            [pikepdf.Name('/Span'), pikepdf.Dictionary(ActualText=pikepdf.String(box.w[i]))],
            pikepdf.Operator('BDC'),
        ),
        ins,
        pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')),
    ]
    if i in box.prev:
        box.src[len(box.out) - 2] = box.prev[i]
    if i in box.noted:
        pair, all_, in_, j = box.noted[i]
        in_[j] = own = [in_[j]]
        box.keeps[len(box.out) - 2] = (pair, all_, own, 0)
    fixes.n_sp += 1
    run._SPAN_WHY['draft' if fixes.spans else 'visible' if tr != 3 else 'font'] += 1
    _put_added(run, fixes, box, box.out, box.ckey, i, st_, mc, False)


def _write_fixes(run: ApplyRun, page, conts, wrap, state, spans=False, olds=None, adds=None, fit=None):
    """wrap: {container key: {instruction index: printed spelling}}. An operator of an invisible OCR layer (render mode 3)
    in a font _ocr_font_map can rewrite gets the printed spelling as its own text, at the same width (Tz around it):
    every reader then has it (Acrobat's Read Out Loud and selection skip a word whose ActualText span sits inside its
    marked content in this layer, issue #49). In another program's OCR layer the words that change go into the hidden font
    (_hidden_ops, #224), the rest of the operator stays as it was. Any other operator is wrapped in /Span <</ActualText (…)>> BDC … EMC,
    and _SPAN_WHY counts why: 'draft', 'visible' text, a 'font' whose letters can't be followed.
    spans: every operator is wrapped, none rewritten (#119 4b: a person's approved draft is spoken text only).
    olds: {(container key, instruction index): the operator's text}, for the
    run's text as read later (bookmarks). fit: _fit's places, for the hidden font. Each changed operator's run is noted (_RUN_SUBS; a rewrite also in _RUN_DELTA and
    _RUN_REWRITTEN; one in the hidden font in _RUN_MAP), and what the language step read from the container is read again.
    adds: {(container key, instruction index): {text, tx, width, a, fs, tc}} (#215): words the OCR missed, written after
    that operator (inside its marked content) as a Tj of their own in its OCR font, moved by tx to the gap's start and
    scaled (Tz) to fill its width (lib/ocrgap), the line matrix and Tz then put back; in the hidden font, from where the pen stands and
    back. The operator's run notes them as part of its text (_RUN_SUBS, _RUN_DELTA, _REWRITES' pair for it) and _ADDED lists them.
    -> (operators rewritten, operators wrapped)."""
    fixes = _Fixes(page, conts, wrap, state, spans, olds, adds, fit)
    fixes.n_rw = fixes.n_sp = 0
    fixes.pno = run.pidx.get(fixes.page.obj.objgen)
    fixes.adds = fixes.adds or {}
    run._RW_KEYS.clear()
    run._SPAN_WHY.clear()

    for ckey in list(fixes.wrap) + [k for k in dict.fromkeys(ck for ck, _ in fixes.adds) if k not in fixes.wrap]:
        _write_container(run, fixes, ckey)
    _finish_font_maps(run)
    _log_rewrites(run)
    return fixes.n_rw, fixes.n_sp
