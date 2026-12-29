"""apply_fonts.py: the PDF's fonts put right, and the check that an edit leaves a page looking the same.

apply_fonts.setup(run)
fix_ocr_fonts(run)               an invisible OCR layer whose font defines no glyphs gets one that does
fix_font_maps(run)               a font's digits and dashes read as what they show (checklist 3.6), only on proof
_swap_and_replay(run, …)         several font edits at once; the ones that change a page are found and taken back
_render_pages(run, items)        pages drawn before and after an edit; _same_image() compares two of them
write_new(run, page, new)        a page's new content, and its forms'
"""

import collections, hashlib, os, re

import pikepdf

from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them
from lib import fontname, tagfix
from lib.apply_run import PG, ApplyRun, ok
from lib.apply_tree import TEXT_OPS, _parsed


def setup(run: ApplyRun) -> None:
    run.DIGIT_CACHE = {}


# ================================================================== always: an invisible OCR text layer whose font defines no glyphs
OCR_FONT_NAMES = {'HiddenHorzOCR', 'HiddenVertOCR', 'GlyphLessFont'}


def _font_name(f):
    return fontname.short(f)


def _glyph_count(f):
    """Glyphs in the embedded font program of a font; None if it has none; 'unreadable' if it can't be read."""
    import io

    d = f.DescendantFonts[0].get('/FontDescriptor') if str(f.get('/Subtype')) == '/Type0' else f.get('/FontDescriptor')
    if d is None:
        return None
    try:
        if '/FontFile3' in d:
            data = d.FontFile3.read_bytes()
            if str(d.FontFile3.get('/Subtype')) == '/OpenType':
                from fontTools.ttLib import TTFont

                return len(TTFont(io.BytesIO(data)).getGlyphOrder())
            from fontTools.cffLib import CFFFontSet, Index  # bare CFF: count the CharStrings index itself, which

            f = io.BytesIO(data)
            cff = CFFFontSet()
            cff.decompile(f, None)  # also works with a predefined charset
            f.seek(cff.topDictIndex[0].rawDict['CharStrings'])
            return len(Index(f, isCFF2=False))
        if '/FontFile2' in d:
            from fontTools.ttLib import TTFont

            return len(TTFont(io.BytesIO(d.FontFile2.read_bytes())).getGlyphOrder())
        if '/FontFile' in d:
            return None
    except Exception:
        return 'unreadable'
    return None


def _blank_truetype(advances, box=False):
    """A tiny TrueType font: .notdef plus one empty (but defined) glyph per advance width, 1000 units per em. box: each glyph goes out and back
    along one line: a box but no ink. PDFium (Chrome) reads no letter down the page whose glyph has no box."""
    import io
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    order = ['.notdef'] + [f'blank{k}' for k in range(len(advances))]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({})
    # #220: a fixed date (0x7C259DC0, fontTools' own "January 1, 1970" mark), not the clock: the same input gives
    # the same bytes
    fb.updateHead(created=0x7C259DC0, modified=0x7C259DC0)
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 1))
    pen.lineTo((1, 1))
    pen.closePath()
    glyphs = {'.notdef': pen.glyph()}
    glyphs.update({g: TTGlyphPen(None).glyph() for g in order[1:]})
    if box:
        for g, a in zip(order[1:], advances):
            pen = TTGlyphPen(None)
            pen.moveTo((0, 0))
            pen.lineTo((a, 750))
            pen.closePath()
            glyphs[g] = pen.glyph()
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({'.notdef': (max(advances), 0), **{g: (a, 0) for g, a in zip(order[1:], advances)}})
    fb.setupHorizontalHeader(ascent=1000, descent=-250)
    fb.setupNameTable({'familyName': 'GlyphLessOverlay', 'styleName': 'Regular'})
    fb.setupOS2()
    fb.setupPost()
    b = io.BytesIO()
    fb.save(b)
    return b.getvalue()


def _cid_widths(cf):
    """{cid: width} from a CIDFont's /W array, and its default width."""
    dw = int(round(float(cf.get('/DW', 1000))))
    out = {}
    W = list(cf.get('/W') or [])
    i = 0
    while i < len(W):
        if isinstance(W[i + 1], pikepdf.Array):
            for k, w in enumerate(W[i + 1]):
                out[int(W[i]) + k] = int(round(float(w)))
            i += 2
        else:
            for c in range(int(W[i]), int(W[i + 1]) + 1):
                out[c] = int(round(float(W[i + 2])))
            i += 3
    return out, dw


def fix_ocr_fonts(run: ApplyRun):
    """The hidden OCR layer of a scanned page is text drawn in render mode 3 (invisible). Some OCR tools embed a font
    program for it that holds only .notdef, so every character is undefined (PDF/UA 7.21.8, whatever the render mode).
    A font qualifies when its name is HiddenHorzOCR, HiddenVertOCR or GlyphLessFont, every use of it is in render mode 3,
    and its embedded program really holds only .notdef. Its program is swapped for a blank TrueType one in which every
    character code maps to a defined, empty glyph of the same width. Nothing else changes: same character codes, same
    ToUnicode map (so the same text is read aloud), same widths, still render mode 3. The swap is kept only if a replay
    shows no page looks different and no page's text changed; otherwise it is undone and reported."""
    import io

    use, fobj = collections.defaultdict(lambda: {'modes': collections.Counter(), 'pages': set(), 'refs': 0}), {}

    def walk(stream, pno, res, tr, depth=0):
        if depth > 12:
            return
        fonts = (res or {}).get('/Font') or {}
        xo = (res or {}).get('/XObject') or {}
        cur = None
        gs = []
        for ins in _parsed(run, stream):
            op, ops = str(ins.operator), ins.operands
            if op == 'q':
                gs.append((tr, cur))
            elif op == 'Q':
                if gs:
                    tr, cur = gs.pop()
            elif op == 'Tf':
                cur = fonts.get(ops[0])
            elif op == 'Tr':
                tr = int(ops[0])
            elif op in TEXT_OPS and cur is not None and _font_name(cur) in OCR_FONT_NAMES:
                u = use[cur.objgen]
                fobj[cur.objgen] = cur
                u['modes'][tr] += 1
                u['pages'].add(pno)
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                u['refs'] += sum(len(bytes(s)) for s in strs) // (2 if str(cur.get('/Subtype')) == '/Type0' else 1)
            elif op == 'Do':
                x = xo.get(ops[0])
                if x is not None and str(x.get('/Subtype')) == '/Form':
                    walk(x, pno, x.get('/Resources') or res, tr, depth + 1)

    for pno, page in enumerate(run.pages, 1):
        walk(page, pno, page.obj.get('/Resources'), 0)
    if not fobj:
        return
    res_log = run.log['ocr_fonts'] = {'replaced': [], 'left': []}
    todo = []
    for og, f in fobj.items():
        u, name = use[og], _font_name(f)
        if set(u['modes']) != {3}:
            res_log['left'].append(
                {'font': name, 'why': f'also drawn visibly (render modes {sorted(u["modes"])}); not changed'}
            )
            continue
        if str(f.get('/Subtype')) != '/Type0':
            res_log['left'].append({'font': name, 'why': 'not a Type0 (CID) font; not changed'})
            continue
        g = _glyph_count(f)
        if g == 'unreadable':
            res_log['left'].append({'font': name, 'why': 'its embedded font program could not be read; not changed'})
            continue
        if g != 1:
            continue  # no program (exempt in mode 3), or it already defines glyphs: nothing to fix
        todo.append(f)
    if not todo:
        _group_left(res_log)
        return
    before = io.BytesIO()
    run.pdf.save(before)
    undo = []
    try:
        _swap_and_replay(run, todo, use, undo, before, res_log)
    except Exception:
        for f, d, bf in undo:
            f.DescendantFonts = d
            f.BaseFont = bf
        raise


def _swap_and_replay(run: ApplyRun, todo, use, undo, before, res_log):
    import io

    f_name, shared, down = {}, {}, set()  # down: the pages with such a font whose text runs down the page
    for f in todo:
        cf = f.DescendantFonts[0]
        widths, dw = _cid_widths(cf)
        advances = sorted({dw, *widths.values()})
        gid = {a: k + 1 for k, a in enumerate(advances)}
        cmap = bytearray(gid[dw].to_bytes(2, 'big') * 65536)
        for c, w in widths.items():
            if 0 <= c < 65536:
                cmap[2 * c : 2 * c + 2] = gid[w].to_bytes(2, 'big')
        v = str(f.get('/Encoding')) == '/Identity-V'
        k = (v, *advances)
        if v:
            down |= use[f.objgen]['pages']
        if k not in shared:  # fonts with the same widths share one program and one map
            ttf = run.pdf.make_stream(_blank_truetype(advances, box=v))
            ttf.Length1 = len(ttf.read_bytes())
            shared[k] = ttf
        ttf = shared[k]
        mk = hashlib.sha256(bytes(cmap)).hexdigest()
        if mk not in shared:
            shared[mk] = run.pdf.make_stream(bytes(cmap))
        desc = pikepdf.Dictionary(
            Type=pikepdf.Name('/FontDescriptor'),
            FontName=pikepdf.Name('/GlyphLessOverlay'),
            Flags=4,
            FontBBox=pikepdf.Array([0, -250, max(advances), 1000]),
            ItalicAngle=0,
            Ascent=1000,
            Descent=-250,
            CapHeight=1000,
            StemV=80,
            FontFile2=ttf,
        )
        nd = pikepdf.Dictionary(
            Type=pikepdf.Name('/Font'),
            Subtype=pikepdf.Name('/CIDFontType2'),
            BaseFont=pikepdf.Name('/GlyphLessOverlay'),
            CIDSystemInfo=cf.CIDSystemInfo,
            FontDescriptor=run.pdf.make_indirect(desc),
            CIDToGIDMap=shared[mk],
            DW=dw,
        )
        for k in ('/W', '/W2', '/DW2'):
            if k in cf:
                nd[k] = cf[k]
        undo.append((f, f.DescendantFonts, f.BaseFont))
        f_name[f.objgen] = _font_name(f)
        f.DescendantFonts = pikepdf.Array([run.pdf.make_indirect(nd)])
        f.BaseFont = pikepdf.Name('/GlyphLessOverlay')
    after = io.BytesIO()
    run.pdf.save(after)
    check = sorted(set().union(*(use[f.objgen]['pages'] for f in todo)))
    import pypdfium2 as pdfium

    A, B, differ, changed = pdfium.PdfDocument(before.getvalue()), pdfium.PdfDocument(after.getvalue()), [], []
    for pno in check:
        a, b = A[pno - 1], B[pno - 1]
        if a.render(scale=1).to_pil().tobytes() != b.render(scale=1).to_pil().tobytes():
            differ.append(pno)
        ta, tb = a.get_textpage(), b.get_textpage()
        if ta.get_text_range() == tb.get_text_range():
            continue
        # U+FFFE: PDFium's own mark for a hyphen at a line's end
        na, nb = (collections.Counter(''.join(t.get_text_range().replace('\ufffe', '-').split())) for t in (ta, tb))
        if pno not in down or na - nb:
            changed.append(pno)  # text down the page is read now where it wasn't before: nothing of it may be lost
    A.close()
    B.close()
    if differ or changed:
        for f, d, bf in undo:
            f.DescendantFonts = d
            f.BaseFont = bf
        run.log['deferred'].append(
            {
                'what': 'invisible OCR-layer font with no defined glyphs: blank-glyph replacement undone',
                'why': f'the replay showed {len(differ)} pages looking different ({", ".join(map(run.bind(PG), differ))}) and {len(changed)} pages with changed text ({", ".join(map(run.bind(PG), changed))}); a person must fix the font',
            }
        )
        res_log['left'] += [
            {'font': f_name[f.objgen], 'why': 'replay showed a change; replacement undone'} for f, _, _ in undo
        ]
        _group_left(res_log)
        return
    names = collections.Counter(f_name[f.objgen] for f, _, _ in undo)
    for nm, c in names.items():
        fs = [f for f, _, _ in undo if f_name[f.objgen] == nm]
        res_log['replaced'].append(
            {
                'font': nm,
                'font_objects': c,
                'pages': len(set().union(*(use[f.objgen]['pages'] for f in fs))),
                'glyph_references': sum(use[f.objgen]['refs'] for f in fs),
                'pages_replayed': len(check),
            }
        )
    ok(run, 'fonts: invisible OCR-layer font given defined blank glyphs', len(undo))
    _group_left(res_log)


def _group_left(res_log):
    c = collections.Counter((x['font'], x['why']) for x in res_log['left'] if 'font_objects' not in x)
    res_log['left'] = [x for x in res_log['left'] if 'font_objects' in x] + [
        {'font': f, 'why': w, 'font_objects': n} for (f, w), n in c.items()
    ]


# ================================================================== always: font maps (3.6)
# Minion Pro lining digits (identified by rendering)
DIGIT_PUA = {
    **{0xF730 + n: n for n in range(10)},  # Adobe old-style digits zerooldstyle…nineoldstyle
    0xF639: 0,
    0xF6DC: 1,
    **{0xF63A + k: k + 2 for k in range(8)},
}
NAME_DIGIT = {
    w: n for n, w in enumerate(('zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'))
}
DIGIT_CONF, DIGIT_CTX_CONF, DASH_MIN_EM, DASH_MAX_EM = 90, 60, 2.5, 0.15


def _cmap_entries(data):
    """code -> Unicode hex string, from a ToUnicode CMap (bfchar and bfrange, both range forms)."""
    s = data.decode('latin-1')
    m = {}
    for blk in re.findall(r'beginbfchar(.*?)endbfchar', s, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>', blk):
            m[int(a, 16)] = b.upper()
    for blk in re.findall(r'beginbfrange(.*?)endbfrange', s, re.S):
        for a, b, rest in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]+>)', blk):
            lo, hi = int(a, 16), int(b, 16)
            if rest.startswith('['):
                for k, v in zip(range(lo, hi + 1), re.findall(r'<([0-9A-Fa-f]+)>', rest)):
                    m[k] = v.upper()
            else:
                v0 = rest.strip('<>')
                start = int(v0, 16)
                for k in range(lo, hi + 1):
                    m[k] = f'{start + k - lo:0{len(v0)}X}'
    space = re.search(r'begincodespacerange(.*?)endcodespacerange', s, re.S)
    return m, (space.group(1).strip() if space else '<00> <FF>')


def _cmap_stream(run: ApplyRun, entries, space):
    items = sorted(entries.items())
    out = [
        '/CIDInit /ProcSet findresource begin',
        '12 dict begin',
        'begincmap',
        '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
        '/CMapName /Adobe-Identity-UCS def',
        '/CMapType 2 def',
        f'{len(space.splitlines())} begincodespacerange',
        space,
        'endcodespacerange',
    ]
    for i in range(0, len(items), 100):
        chunk = items[i : i + 100]
        out.append(f'{len(chunk)} beginbfchar')
        out += [f'<{k:02X}> <{v}>' for k, v in chunk]
        out.append('endbfchar')
    out += ['endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end']
    return run.pdf.make_stream('\n'.join(out).encode('latin-1'))


def _render_glyph(font, codes, size=200):
    """The glyphs (one code or a list) set alone on a scratch page at 1 px per point, cropped to their ink with a margin."""
    import pypdfium2 as pdfium, io

    codes = codes if isinstance(codes, list) else [codes]
    tmp = pikepdf.new()
    f = tmp.copy_foreign(font)
    tmp.add_blank_page(page_size=(size * (len(codes) + 2) + 200, size * 2))
    tmp.pages[0].obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F=f))
    tmp.pages[0].obj.Contents = tmp.make_stream(
        f'BT /F {size} Tf 60 {size // 2} Td <{"".join(f"{c:02X}" for c in codes)}> Tj ET'.encode()
    )
    buf = io.BytesIO()
    tmp.save(buf)
    buf.seek(0)
    img = pdfium.PdfDocument(buf)[0].render(scale=1, grayscale=True).to_pil()
    box = img.point(lambda v: 255 if v < 128 else 0).getbbox()
    return img.crop((box[0] - 30, box[1] - 30, box[2] + 30, box[3] + 30)) if box else img


def _read_digits(img):
    """Tesseract's reading of a one-line image, digits only: (text, mean word confidence)."""
    import subprocess, tempfile, csv, io
    from lib.places import place  # #227: one of the computer's places, as for every page that Tesseract reads

    with tempfile.TemporaryDirectory() as d, place():
        pth = os.path.join(d, 'g.png')
        img.save(pth)
        r = subprocess.run(
            ['tesseract', pth, 'stdout', '--psm', '7', '-c', 'tessedit_char_whitelist=0123456789', 'tsv'],
            capture_output=True,
            text=True,
        )
    rows = [
        w
        for w in csv.DictReader(io.StringIO(r.stdout), delimiter='\t', quoting=csv.QUOTE_NONE)
        if (w.get('text') or '').strip()
    ]
    return ''.join(w['text'].strip() for w in rows), (sum(float(w['conf']) for w in rows) / len(rows) if rows else 0.0)


def _check_digits(run: ApplyRun, font, cand):
    """cand: {code: (expected digit, glyph name)}. A glyph alone is often misread (an old-style 0 looks like o, a 1 like I),
    so each one is read between two other digit glyphs of the same font ("2?2", "3?3"): both lines must read exactly as
    expected, at least one of them with DIGIT_CTX_CONF confidence (Tesseract sometimes reports 0 for an exact reading). The context glyphs are taken from those whose name agrees with their expected digit, so a wrongly mapped
    glyph never serves as context: a wrong mapping can only make a glyph "not confirmed", never a false pass.
    Returns {code: (confirmed, what was read, best confidence, contradicted: read cleanly as another digit)}."""
    fd = font.get('/FontDescriptor')
    prog = next((fd[k] for k in ('/FontFile', '/FontFile2', '/FontFile3') if fd is not None and k in fd), None)
    key = prog.objgen if prog is not None and prog.is_indirect else None

    def stated(nm):
        return next((n for w, n in NAME_DIGIT.items() if nm.startswith(w)), None)

    good = [c for c, (want, nm) in cand.items() if stated(nm) in (None, want)]
    order = sorted(good, key=lambda c: (cand[c][0] not in (2, 3, 4, 5, 6, 7), c))  # digits that read well alone first
    out = {}
    for code, (want, nm) in cand.items():
        ctx = []
        for c in order:  # up to four context glyphs other than this one, distinct digits
            if c != code and cand[c][0] not in [cand[a][0] for a in ctx]:
                ctx.append(c)
            if len(ctx) == 4:
                break
        ck = (key, code, tuple(ctx)) if key else None
        if ck and ck in run.DIGIT_CACHE:
            out[code] = run.DIGIT_CACHE[ck]
            continue
        if len(ctx) < 2:  # too few digits in the font for context: read it alone
            t, cf = _read_digits(_render_glyph(font, code))
            r = (t == str(want) and cf >= DIGIT_CONF, t, round(cf), t != str(want) and len(t) == 1 and cf >= DIGIT_CONF)
        else:
            exact, contra, reads, confs = 0, False, [], []
            for a in ctx:  # two exact readings confirm; Tesseract sometimes drops or swaps one
                t, cf = _read_digits(_render_glyph(font, [a, code, a]))
                d = str(cand[a][0])
                reads.append(t)
                confs.append(cf)
                if t == f'{d}{want}{d}':
                    exact += 1
                elif len(t) == 3 and t[0] == t[2] == d and t[1] != str(want) and cf >= DIGIT_CTX_CONF:
                    contra = True  # clean: another digit
                if exact == 2 or contra:
                    break
            r = (
                exact >= 2 and not contra and max(confs) >= DIGIT_CTX_CONF,
                ' / '.join(reads),
                round(max(confs)),
                contra,
            )
        out[code] = r
        if ck:
            run.DIGIT_CACHE[ck] = r
    return out


def _dash_shape(img, size=200):
    """Width and height of the glyph's ink in em: a three-em dash is one bar about 3 em wide and very thin."""
    box = img.point(lambda v: 255 if v < 128 else 0).getbbox()
    return ((box[2] - box[0]) / size, (box[3] - box[1]) / size) if box else (0.0, 0.0)


def fix_font_maps(run: ApplyRun):
    """Characters whose font maps them to the wrong Unicode value (3.6): private-use digits (Adobe old-style U+F730–F739,
    Minion lining U+F639–F641/F6DC) become 0–9, and a glyph named threeemdash with no map entry becomes three em dashes.
    Every glyph is confirmed by rendering it alone: a digit must be read as that digit by Tesseract (and agree with the
    digit its glyph name states, if it states one); the dash must be one bar at least 2.5 em wide and under 0.15 em tall.
    Only the font's ToUnicode map changes (a new copy per font), never the page content, so pages look exactly the same.
    Without Tesseract the step is skipped with a note."""
    import shutil

    res = run.log['font_maps'] = {'fonts': [], 'for_verify': [], 'review': []}
    fonts, seen = [], set()
    for page in run.pages:
        for res_ in [page.obj.get('/Resources') or {}] + [
            x.get('/Resources') or {}
            for x in ((page.obj.get('/Resources') or {}).get('/XObject') or {}).values()
            if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form'
        ]:
            for f in (res_.get('/Font') or {}).values():
                if isinstance(f, pikepdf.Dictionary) and f.objgen not in seen:
                    seen.add(f.objgen)
                    fonts.append(f)
    todo = []
    for f in fonts:
        if str(f.get('/Subtype')) not in ('/Type1', '/TrueType', '/MMType1') or '/ToUnicode' not in f:
            continue
        try:
            entries, space = _cmap_entries(f.ToUnicode.read_bytes())
        except Exception:
            continue
        names = {}
        enc = f.get('/Encoding')
        if isinstance(enc, pikepdf.Dictionary) and '/Differences' in enc:
            code = 0
            for x in enc.Differences:
                if isinstance(x, int) or (hasattr(x, '_type_code') and x._type_code == pikepdf.ObjectType.integer):
                    code = int(x)
                else:
                    names[code] = str(x).lstrip('/')
                    code += 1
        cand = {}
        for code, v in entries.items():
            if len(v) == 4 and int(v, 16) in DIGIT_PUA:
                cand[code] = ('digit', DIGIT_PUA[int(v, 16)], v)
        for code, nm in names.items():
            if nm == 'threeemdash' and (code not in entries or not entries[code] or int(entries[code][:4], 16) < 32):
                cand[code] = ('dash', None, entries.get(code))
        if cand:
            todo.append((f, entries, space, names, cand))
    if not todo:
        return
    if not shutil.which('tesseract'):
        res['skipped'] = (
            'Tesseract is not installed: font maps not checked (private-use digits and three-em dashes left as they are)'
        )
        run.log['deferred'].append({'what': 'font maps not checked (3.6)', 'why': res['skipped']})
        return
    # one decision per font (BaseFont), map value and glyph name, across all its objects (the same glyph in every copy):
    # corrected when at least one copy confirms it and contradictions are at most a quarter of the confirmations
    verdict = collections.defaultdict(lambda: {'ok': 0, 'contra': 0})  # copies that confirm / contradict
    checked = {}
    for f, entries, space, names, cand in todo:
        bf = fontname.base(f)
        checked[f.objgen] = _check_digits(
            run, f, {c: (want, names.get(c, '')) for c, (kind, want, _) in cand.items() if kind == 'digit'}
        )
        for c, (confirmed, _, _, contra) in checked[f.objgen].items():
            v = verdict[(bf, cand[c][2], names.get(c, ''))]
            v['ok'] += bool(confirmed)
            v['contra'] += bool(contra)
    for f, entries, space, names, cand in todo:
        bf = fontname.base(f)
        fixed, failed = {}, []

        def agreed(v):
            return v['ok'] > 0 and v['contra'] * 4 <= v['ok']  # Tesseract can misread one copy confidently

        digits = {
            c: (agreed(verdict[(bf, cand[c][2], names.get(c, ''))]), r[1], r[2], r[3])
            for c, r in checked[f.objgen].items()
        }
        for code, (kind, want, old) in sorted(cand.items()):
            nm = names.get(code, '')
            if kind == 'digit':
                confirmed, read, conf, _ = digits[code]
                stated = next((n for w, n in NAME_DIGIT.items() if nm.startswith(w)), None)
                if confirmed and stated in (None, want):
                    fixed[code] = f'{0x30 + want:04X}'
                else:
                    item = {
                        'font': bf,
                        'code': code,
                        'glyph': nm,
                        'expected': str(want),
                        'read': read,
                        'confidence': conf,
                        'mapped_to': f'U+{old}',
                    }
                    failed.append(item)
                    if stated is not None:
                        res['review'].append(
                            {
                                **item,
                                'why': 'the glyph name states a different digit than the map'
                                if stated != want
                                else 'the glyph name states this digit but rendering did not confirm it',
                            }
                        )
            else:
                w, h = _dash_shape(_render_glyph(f, code))
                if w >= DASH_MIN_EM and h <= DASH_MAX_EM:
                    fixed[code] = '201420142014'
                else:
                    failed.append(
                        {
                            'font': bf,
                            'code': code,
                            'glyph': nm,
                            'expected': 'three-em dash',
                            'read': f'{w:.2f} × {h:.2f} em',
                            'mapped_to': old and f'U+{old}' or 'nothing',
                        }
                    )
        for code in [
            c
            for c in fixed
            if any(o != c and entries.get(o) == entries.get(c) and fixed.get(o) != fixed[c] for o in entries)
        ]:
            failed.append(
                {
                    'font': bf,
                    'code': code,
                    'glyph': names.get(code, ''),
                    'expected': bytes.fromhex(fixed[code]).decode('utf-16-be'),
                    'read': 'confirmed',
                    'mapped_to': f'U+{entries.get(code)}',
                }
            )
            res['review'].append(
                {
                    **failed[-1],
                    'why': 'another code in this font has the same map value and is not corrected the same way',
                }
            )
            del fixed[code]  # verify could not tell the two apart: leave both as they are
        if fixed:
            new = dict(entries)
            new.update(fixed)
            f.ToUnicode = _cmap_stream(run, new, space)
            for code, v in fixed.items():
                oldv = entries.get(code)
                new_text = bytes.fromhex(v).decode('utf-16-be')
                res['for_verify'].append(
                    {
                        'font': bf,
                        'old': chr(int(oldv, 16))
                        if oldv and len(oldv) == 4 and int(oldv, 16) >= 32
                        else f'(cid:{code})',
                        'new': new_text,
                    }
                )
            ok(run, f'font map: {len(fixed)} characters corrected in {bf}', 1)
        res['fonts'].append(
            {
                'font': bf,
                'obj': f'{f.objgen[0]} {f.objgen[1]}',
                'checked': len(cand),
                'passed': len(fixed),
                'failed': failed,
                'fixed': {str(c): bytes.fromhex(v).decode('utf-16-be') for c, v in fixed.items()},
            }
        )


# ================================================================== after fix_paths: the language step's content edits (#118)
_inherited = tagfix.inherited


def _render_pages(run: ApplyRun, items, texts=None):
    """[RGB image at verify.py's scale] for (page, contents[, {form objgen: content bytes}]) items, in order, drawn from a
    scratch PDF holding only those pages (their size, rotation, resources and the given contents). A form given new content
    is replaced in the scratch page's resources only (#165): the real file is untouched. texts: a list to fill with each
    page's text as pdfium reads it, invisible text included (review 09, R7)."""
    import io, pypdfium2 as pdfium

    if not items:
        return []  # no page's content changes (a Span over whole runs, nothing in the marks to
    scratch = pikepdf.new()  # edit): pdfium can't open a PDF with no pages (proposal 20 (b)'s test 6)
    for it in items:
        page, contents = it[0], it[1]
        forms = it[2] if len(it) > 2 and it[2] else {}
        res = _inherited(page, '/Resources') or pikepdf.Dictionary()
        if forms:
            res = pikepdf.Dictionary({k: v for k, v in res.items()})
            xo = pikepdf.Dictionary({k: v for k, v in (res.get('/XObject') or {}).items()})
            for name, x in list(xo.items()):
                if isinstance(x, pikepdf.Stream) and x.objgen in forms:
                    y = run.pdf.make_stream(forms[x.objgen])
                    for k, v in x.items():
                        if k not in ('/Length', '/Filter', '/DecodeParms'):
                            y[k] = v
                    xo[name] = y
            res['/XObject'] = xo
        held = {'/Type': pikepdf.Name.Page, '/Contents': contents, '/Resources': res}
        for k in ('/MediaBox', '/CropBox', '/Rotate', '/UserUnit'):
            v = _inherited(page, k)
            if v is not None:
                held[k] = v
        # copy_foreign takes indirect objects only: the page's parts go across inside one holder (never saved: nothing
        # in this file refers to it)
        scratch.pages.append(pikepdf.Page(scratch.copy_foreign(run.pdf.make_indirect(pikepdf.Dictionary(held)))))
    buf = io.BytesIO()
    scratch.save(buf)
    doc = pdfium.PdfDocument(buf.getvalue())
    try:
        if texts is not None:
            for i in range(len(items)):
                tp = doc[i].get_textpage()
                try:
                    texts.append(tp.get_text_range())
                finally:
                    tp.close()
        return [doc[i].render(scale=1.2).to_pil().convert('RGB') for i in range(len(items))]
    finally:
        doc.close()


def _same_image(a, b):
    from PIL import ImageChops

    return ImageChops.difference(a, b).getbbox() is None


def write_new(run: ApplyRun, pno, new):
    """An edit's content written: the page's content stream, and each form's own content (#165). None: nothing."""
    if new is None:
        return
    if new['page'] is not None:
        run.pages[pno - 1].obj.Contents = new['page']
    for og, data in new['forms'].items():
        run._FORM_OBJ[og].write(data)
