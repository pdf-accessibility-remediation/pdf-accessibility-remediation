"""apply_ocrlayer.py: an OCR layer's hidden text as it stands: its fonts' codes, its words, and which operators draw each word.

    _page_words(run, page, …)        the page's words, each followed to the text operators that draw it
    _respelled(run, …)               a word's new letters shared out over the operators that draw it
    _ocr_font_map(run, font)         the codes of a font that can be rewritten in place, or None
    _hidden(run, instruction, state) the operator's codes when its words can be written in the hidden font, or None

lib/apply_ocr.py decides what is corrected and writes it.
"""

import collections, re

import pikepdf

from lib import hidfont, opwords, scripts
from lib.apply_run import ApplyRun
from lib.apply_tree import skey


def _tounicode(f):
    """{code bytes: text} from a font's ToUnicode CMap (bfchar and bfrange entries); None if it has none."""
    tu = f.get('/ToUnicode')
    if not isinstance(tu, pikepdf.Stream):
        return None
    data = tu.read_bytes().decode('latin-1')
    m = {}

    def hx(h):
        return bytes.fromhex(h if len(h) % 2 == 0 else '0' + h)

    def u16(b):
        return b.decode('utf-16-be', 'replace')

    for block in re.findall(r'beginbfchar(.*?)endbfchar', data, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>', block):
            m[hx(a)] = u16(hx(b))
    for block in re.findall(r'beginbfrange(.*?)endbfrange', data, re.S):
        for a, b, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])', block):
            lo, hi, n = int(a, 16), int(b, 16), len(hx(a))
            if hi < lo or hi - lo > 65535:
                continue
            if dst.startswith('['):
                for k, d in enumerate(re.findall(r'<([0-9A-Fa-f]*)>', dst)):
                    m[(lo + k).to_bytes(n, 'big')] = u16(hx(d))
            else:
                base = hx(dst[1:-1])
                v = int.from_bytes(base, 'big')
                for k in range(hi - lo + 1):
                    m[(lo + k).to_bytes(n, 'big')] = u16((v + k).to_bytes(len(base), 'big'))
    return m


def _decoder(f):
    """bytes shown with font f → text, the way text extraction reads it (ToUnicode first, then the encoding). None if it
    can't be read (a CID font with no ToUnicode map)."""
    cm = _tounicode(f)
    if str(f.get('/Subtype')) == '/Type0':
        if cm is None:
            return None
        return lambda b: ''.join(cm.get(b[i : i + 2], '�') for i in range(0, len(b) - 1, 2))
    enc = f.get('/Encoding')
    diffs = {}
    name = (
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
            if isinstance(x, int):
                code = int(x)
            else:
                diffs[code] = agl.toUnicode(str(x).lstrip('/'))
                code += 1
    codec = {'/WinAnsiEncoding': 'cp1252', '/MacRomanEncoding': 'mac_roman'}.get(str(name), 'latin-1')

    def dec(b):
        return ''.join(
            cm[bytes([c])]
            if cm is not None and bytes([c]) in cm
            else diffs[c]
            if c in diffs
            else bytes([c]).decode(codec, 'replace')
            for c in b
        )

    return dec


def _page_words(run: ApplyRun, pno, words, cand, conts, st, sp=()):
    """#224: where each of a page's words (lists of its source characters) is drawn. cand, conts, st, sp: _page_text_ops' candidates,
    containers, state and spanned operators. -> ([(word, [(letter, operator, offset), …] or None)], loose, done). Operators are
    numbered through cand, then sp. loose: those of a run whose characters aren't its operators' text (lib/opwords), so no letter
    has a place there. done: {operator: its source text} for those a step before rewrote or added; an offset there is in that text."""
    ops = cand + list(sp)
    gen = run.pages[pno - 1].obj.objgen
    done = {
        k: run._SOURCE[(gen, ck)][i]
        for k, (ck, i, t) in enumerate(ops)
        if run._SOURCE.get((gen, ck), {}).get(i, t) != t
    }
    runs_ = [(None if ck == 'page' else skey(conts[ck][0]), st[(ck, i)][3]) for ck, i, _t in ops]
    # spanned operators back among the others
    order = sorted(range(len(ops)), key=lambda k: (str(ops[k][0]), ops[k][1]))
    at, bad = opwords.places(run.PL.pages[pno - 1].chars, [(*runs_[k], done.get(k, ops[k][2])) for k in order])
    at = {c: [(order[j], x) for j, x in ps] for c, ps in at.items()}
    bad = set(bad)
    return (
        [(''.join(ch for c in w for ch in c['text'] if not ch.isspace()), opwords.pieces(w, at)) for w in words],
        {k for k, r in enumerate(runs_) if r in bad},
        done,
    )


def _put(t, xs):
    """t with each (start, end, new text) of xs put in, from the end, so earlier offsets hold."""
    for a, b, r in sorted(xs, reverse=True):
        t = t[:a] + r + t[b:]
    return t


def _respelled(run: ApplyRun, cand, conts, st, subs, words, loose=()):
    """subs: {operator: [(start, end, new text)]} -> _write_fixes' wrap. A reader takes neighbouring pieces for one word only when each has
    ActualText (ISO 32000-1, 14.9.4), so a word with one piece in a span has them all in spans, the unchanged ones with their own
    text. For the same reason two neighbours in spans that are different words get a space between them where the text has none."""
    new, hy = {}, '-‐­'

    def rewrites(k):  # _write_fixes gives it new text in place: no span
        ck, i, _t = cand[k]
        f, tr = st[(ck, i)][:2]
        return (
            tr == 3
            and str(conts[ck][1][i].operator) == 'Tj'
            and _ocr_font_map(run, f) is not None
            or _hidden(run, conts[ck][1][i], st[(ck, i)]) is not None
        )

    for k, xs in subs.items():
        t = _put(cand[k][2], xs)
        if t != cand[k][2] or not rewrites(k):
            new[k] = t
    if not new:
        return {}
    drawn = [list(dict.fromkeys(k for _ch, k, _x in p)) for _w, p in words if p]
    todo = [ks for ks in drawn if len(ks) > 1]
    grew = True
    while grew:  # an operator can end one word and begin the next: that word's pieces too
        grew = False
        for ks in todo:
            if not any(k in new and not rewrites(k) for k in ks):
                continue
            for k in ks:
                if k < len(cand) and k not in new and not rewrites(k):
                    new[k] = cand[k][2]
                    grew = True
    inside = {x for ks in todo for x in zip(ks, ks[1:])}
    for k in sorted(new):
        a, b = new[k], new.get(k + 1)
        if not a or not b or (k, k + 1) in inside or k in loose or k + 1 in loose or rewrites(k) or rewrites(k + 1):
            continue
        if (
            not a[-1].isspace()
            and not b[0].isspace()
            and a[-1] not in hy
            and not scripts.CJK.match(a[-1])
            and not scripts.CJK.match(b[0])
        ):
            new[k] = a + ' '
    wrap = collections.defaultdict(dict)
    for k, t in new.items():
        wrap[cand[k][0]][cand[k][1]] = t or ' '
    return wrap


def _fit(cand, subs, words):
    """#224: what _write_fixes needs to change only the words that differ: {(container key, instruction index): {'subs': its [(start, end, new
    text)], 'edges': the offsets where the page's words begin and end in it, 'next': the operator its last word goes on in, 'prev': the one its first comes from, or None}}.
    words: [(word, [(operator, start, end), …])]; a word given no place adds no edge."""
    out = {cand[k][:2]: {'subs': xs, 'edges': set(), 'next': None, 'prev': None} for k, xs in subs.items()}
    for _w, rs in words:
        rs = [r for r in rs if r[0] < len(cand)]
        for k, x in [(rs[0][0], rs[0][1]), (rs[-1][0], rs[-1][2])] if rs else ():
            if k in subs:
                out[cand[k][:2]]['edges'].add(x)
        for (k, *_), (n, *_) in zip(rs, rs[1:]):
            if k != n and k in subs:
                out[cand[k][:2]]['next'] = cand[n][:2]
            if k != n and n in subs:
                out[cand[n][:2]]['prev'] = cand[k][:2]
    return out


def _ocr_font_map(run: ApplyRun, f):
    """The text map of an OCR layer font whose text can be rewritten in place, or None. Only the shape OCRmyPDF writes:
    Type0, Identity-H, a ToUnicode CMap of single codes only (bfchar) and a CIDToGIDMap stream (new codes get a real glyph,
    never .notdef: PDF/UA 7.21.8). Widths come from /W and /DW, so a rewritten word keeps its width by its Tz."""
    if f is None or f.objgen == (0, 0):
        return None
    if f.objgen in run._FONT_MAPS:
        return run._FONT_MAPS[f.objgen]
    m = None
    try:
        d = (
            f.DescendantFonts[0]
            if str(f.get('/Subtype')) == '/Type0' and str(f.get('/Encoding')) == '/Identity-H'
            else None
        )
        tu = f.get('/ToUnicode')
        if d is not None and isinstance(tu, pikepdf.Stream) and isinstance(d.get('/CIDToGIDMap'), pikepdf.Stream):
            src = tu.read_bytes().decode('latin-1')
            if 'bfrange' not in src and 'beginbfchar' in src:
                cmap = {}
                for blk in re.findall(r'beginbfchar(.*?)endbfchar', src, re.S):
                    for a, b in re.findall(r'<([0-9A-Fa-f]{4})>\s*<([0-9A-Fa-f]+)>', blk):
                        cmap[int(a, 16)] = bytes.fromhex(b).decode('utf-16-be')
                widths, W = {}, list(d.get('/W') or [])
                k = 0
                while k < len(W):
                    a = int(W[k])
                    if isinstance(W[k + 1], pikepdf.Array):
                        for j, w in enumerate(W[k + 1]):
                            widths[a + j] = float(w)
                        k += 2
                    else:
                        for c in range(a, int(W[k + 1]) + 1):
                            widths[c] = float(W[k + 2])
                        k += 3
                if cmap:
                    m = {
                        'font': f,
                        'cmap': cmap,
                        'rev': {v: k for k, v in sorted(cmap.items(), reverse=True)},
                        'added': {},
                        'widths': widths,
                        'dw': float(d.get('/DW', 1000)),
                    }
    except Exception:
        m = None
    run._FONT_MAPS[f.objgen] = m
    return m


def _hidden(run: ApplyRun, ins, st):
    """(the operator's codes, does its text run down the page) when its words can be written in the hidden font, or None: visible text, a
    font whose letters or widths can't be followed, text that runs backwards."""
    if not st or len(st) < 5 or st[0] is None or st[1] != 3 or st[2] <= 0 or st[4]['fs'] <= 0:
        return None
    f = st[0]
    key = f.objgen if f.objgen != (0, 0) else id(f)
    if key not in run._HID_DEC:
        run._HID_DEC[key] = (_decoder(f), hidfont.widths(f), f)
    dec, wd, _f = run._HID_DEC[key]
    g = hidfont.glyphs(ins, dec, wd, st[4]) if dec else None
    if not g or not g[0]:
        return None
    way = -1 if g[1] else 1
    if any(x[2] * way < -0.5 * st[4]['fs'] for x in g[0]) or sum(x[2] for x in g[0]) * way <= 0.001 * st[4]['fs']:
        return None
    return g
