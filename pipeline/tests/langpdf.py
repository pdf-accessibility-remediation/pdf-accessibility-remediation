"""langpdf.py: tiny tagged PDFs for the language-tagging tests (#118): no book content. Imported by test_langcands.py,
test_mcsplit.py and test_language_parts.py.

    build(path, runs, doc_lang='en')  -> path

Each run is a dict:
    text      the text to draw (one string), or body: a list of content-stream lines drawn between the marks
    font      F1 Helvetica (WinAnsi) · F2 two-byte Type0 Identity-H with a bfchar ToUnicode map · F3 a simple font whose
              /Differences names macron glyphs and that has no ToUnicode map · F4 a simple font with a bfrange map ·
              F5 a Type3 font · F6 Helvetica-Oblique (italic) · F7 Helvetica-Oblique with F3's macron codes (italic, ō ā ū ī)
    outside   True: the marks sit outside the text object (BDC BT … ET EMC), as in many InDesign books
    lang      a /Lang written inside the run's marks (the BDC), as most born-digital books carry 'en-US'
    tag       the structure type (P by default); span_lang: the run is already a Span with this /Lang
Every run gets its own P (or Span) under one Document, MCID = its index, one ParentTree array.
"""

import pikepdf

F3_CODES = {'ō': 0x80, 'ā': 0x81, 'ū': 0x82, 'ī': 0x83}  # F3's /Differences: 128 /omacron 129 /amacron …
F3_NAMES = ['/omacron', '/amacron', '/umacron', '/imacron']
T0_START = 0x100


def _cmap(entries, ranges=()):
    body = ''.join(f'<{c:04X}> <{t.encode("utf-16-be").hex().upper()}>\n' for c, t in entries)
    rng = ''.join(f'<{a:02X}> <{b:02X}> <{d.encode("utf-16-be").hex().upper()}>\n' for a, b, d in ranges)
    width = 2 if not ranges else 1
    cs = '<0000> <FFFF>' if width == 2 else '<00> <FF>'
    return (
        '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo <</Registry (Adobe) /Ordering (UCS) /Supplement 0>> def\n'
        f'/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n{cs}\nendcodespacerange\n'
        + (f'{len(entries)} beginbfchar\n{body}endbfchar\n' if entries else '')
        + (f'{len(ranges)} beginbfrange\n{rng}endbfrange\n' if ranges else '')
        + 'endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
    ).encode()


T0_CHARS = (
    [chr(c) for c in range(32, 127)] + list('ōāūīʻēŚṣṇ') + ['ﬁ'] + list('地獄と極楽中文한국어') + ['\u2019']
)  # appended: earlier codes unchanged (’, round 28)


def t0_hex(text):
    """F2's codes for text, as a hex string; 'ﬁ' stands for one ligature glyph that reads as 'fi'."""
    return '<' + ''.join(f'{T0_START + T0_CHARS.index(ch):04X}' for ch in text) + '>'


def f3_hex(text):
    return '<' + ''.join(f'{F3_CODES[ch]:02X}' if ch in F3_CODES else f'{ord(ch):02X}' for ch in text) + '>'


def lit(text):
    return '(' + text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') + ')'


def fonts(pdf):
    helv = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    obl = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name('/Helvetica-Oblique'),
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    t0 = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type0,
        BaseFont=pikepdf.Name('/Helvetica'),
        Encoding=pikepdf.Name('/Identity-H'),
        DescendantFonts=pikepdf.Array(
            [
                pdf.make_indirect(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.Font,
                        Subtype=pikepdf.Name.CIDFontType2,
                        BaseFont=pikepdf.Name('/Helvetica'),
                        DW=600,
                        CIDSystemInfo=pikepdf.Dictionary(
                            Registry=pikepdf.String('Adobe'), Ordering=pikepdf.String('Identity'), Supplement=0
                        ),
                        FontDescriptor=pdf.make_indirect(
                            pikepdf.Dictionary(
                                Type=pikepdf.Name.FontDescriptor,
                                FontName=pikepdf.Name('/Helvetica'),
                                Flags=32,
                                FontBBox=[0, -200, 1000, 900],
                                ItalicAngle=0,
                                Ascent=800,
                                Descent=-200,
                                CapHeight=700,
                                StemV=80,
                            )
                        ),
                        CIDToGIDMap=pikepdf.Name.Identity,
                    )
                )
            ]
        ),
        ToUnicode=pdf.make_stream(_cmap([(T0_START + i, 'fi' if c == 'ﬁ' else c) for i, c in enumerate(T0_CHARS)])),
    )
    f3 = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Dictionary(
            Type=pikepdf.Name.Encoding,
            BaseEncoding=pikepdf.Name.WinAnsiEncoding,
            Differences=pikepdf.Array([128] + [pikepdf.Name(n) for n in F3_NAMES]),
        ),
    )
    f4 = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
        ToUnicode=pdf.make_stream(_cmap([], [(0x20, 0x7E, ' ')])),
    )
    glyph = pdf.make_stream(b'500 0 0 0 400 600 d1 0 0 400 600 re f')
    f5 = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type3,
        FontBBox=[0, 0, 400, 600],
        FontMatrix=[0.001, 0, 0, 0.001, 0, 0],
        FirstChar=97,
        LastChar=122,
        Widths=[500] * 26,
        Encoding=pikepdf.Dictionary(
            Type=pikepdf.Name.Encoding,
            Differences=pikepdf.Array([97] + [pikepdf.Name(f'/g{c}') for c in 'abcdefghijklmnopqrstuvwxyz']),
        ),
        CharProcs=pikepdf.Dictionary({f'/g{c}': glyph for c in 'abcdefghijklmnopqrstuvwxyz'}),
        Resources=pikepdf.Dictionary(),
    )
    f7 = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name('/Helvetica-Oblique'),
        Encoding=pikepdf.Dictionary(
            Type=pikepdf.Name.Encoding,
            BaseEncoding=pikepdf.Name.WinAnsiEncoding,
            Differences=pikepdf.Array([128] + [pikepdf.Name(n) for n in F3_NAMES]),
        ),
    )
    return pikepdf.Dictionary(F1=helv, F2=t0, F3=f3, F4=f4, F5=f5, F6=obl, F7=f7)


def show(font, text):
    if font == 'F2':
        return f'{t0_hex(text)} Tj'
    if font in ('F3', 'F7'):
        return f'{f3_hex(text)} Tj'
    return f'{lit(text)} Tj'


def build(path, runs, doc_lang='en', step=40):
    pdf = pikepdf.new()
    lines, y = [], 740
    for n, r in enumerate(runs):
        font = r.get('font', 'F1')
        props = f'<</MCID {n}' + (f' /Lang ({r["lang"]})' if r.get('lang') else '') + '>>'
        tag = 'Span' if r.get('span_lang') else r.get('tag', 'P')
        body = r.get('body') or [show(font, r['text'])]
        if r.get('outside'):
            lines += [f'/{tag} {props} BDC', 'BT', f'/{font} 11 Tf 13 TL 72 {y} Td', *body, 'ET', 'EMC']
        else:
            lines += ['BT', f'/{font} 11 Tf 13 TL 72 {y} Td', f'/{tag} {props} BDC', *body, 'EMC', 'ET']
        y -= step  # step: the line spacing (smaller fits more runs on the one page)
    page = pdf.add_blank_page(page_size=(612, 792))
    page.obj.Resources = pikepdf.Dictionary(Font=fonts(pdf))
    page.obj.Contents = pdf.make_stream('\n'.join(lines).encode('latin-1'))
    page.obj.StructParents = 0
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )
    els = []
    for n, r in enumerate(runs):
        d = pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem,
            S=pikepdf.Name('/' + ('Span' if r.get('span_lang') else r.get('tag', 'P'))),
            P=doc,
            Pg=page.obj,
            K=pikepdf.Array([n]),
        )
        if r.get('span_lang'):
            d.Lang = pikepdf.String(r['span_lang'])
        if r.get('actual_text'):
            d.ActualText = pikepdf.String(r['actual_text'])
        els.append(pdf.make_indirect(d))
    doc.K = pikepdf.Array(els)
    st.K = pikepdf.Array([doc])
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array([0, pdf.make_indirect(pikepdf.Array(els))]))
    st.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String(doc_lang)
    pdf.docinfo['/Title'] = 'Synthetic language test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path


def build_lines(path, lines, doc_lang='en', at_parent=None):
    """Several runs on one line (#150, #161): lines is a list of lines, each a list of pieces drawn left to right in one text
    object, so a piece starts where the last ended unless it says otherwise. A piece is a dict:
        text      the text (F1 Helvetica unless font says otherwise); body: content-stream lines instead (a TJ with kerning)
        parent    the structure element it belongs to (any key; P elements, in order of first use; default 'P0')
        gap       space before it, in thousandths of an em (a TJ move; 0 by default: the pieces touch)
        size      the type size (11 by default); rise: a text rise (a raised note mark)
        at        an ActualText in the run's own marks (BDC); lang: a /Lang in them ('en-US', as born-digital books carry)
        untagged  True: drawn with no marks (no MCID); xy: (x, y) in PDF points, where it is drawn
    Every tagged piece is its own run (MCID in drawing order). at_parent: {parent key: ActualText on that element}.
    Returns the path."""
    pdf = pikepdf.new()
    lines_out, y, n, kids, order = [], 740, 0, {}, []
    for line in lines:
        lines_out += ['BT', f'72 {y} Td']
        cur = None
        for pc in line:
            size, font = pc.get('size', 11), pc.get('font', 'F1')
            if (font, size) != cur:
                lines_out.append(f'/{font} {size} Tf')
                cur = (font, size)
            if pc.get('gap'):
                lines_out.append(f'[-{pc["gap"]}] TJ')
            if pc.get('xy'):
                lines_out.append(
                    f'1 0 0 1 {pc["xy"][0]} {pc["xy"][1]} Tm'
                )  # drawn at this point (later in content order)
            lines_out.append(f'{pc.get("rise", 0)} Ts')
            if pc.get('untagged'):
                lines_out.append(show(font, pc['text']))
                continue
            props = (
                f'<</MCID {n}'
                + (f' /ActualText {lit(pc["at"])}' if pc.get('at') else '')
                + (f' /Lang ({pc["lang"]})' if pc.get('lang') else '')
                + '>>'
            )
            lines_out += [f'/Span {props} BDC', *(pc.get('body') or [show(font, pc['text'])]), 'EMC']
            key = pc.get('parent', 'P0')
            if key not in kids:
                kids[key] = []
                order.append(key)
            kids[key].append(n)
            n += 1
        lines_out.append('ET')
        y -= 30
    page = pdf.add_blank_page(page_size=(612, 792))
    page.obj.Resources = pikepdf.Dictionary(Font=fonts(pdf))
    page.obj.Contents = pdf.make_stream('\n'.join(lines_out).encode('latin-1'))
    page.obj.StructParents = 0
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )
    els, by_mcid = [], {}
    for key in order:
        d = pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page.obj, K=pikepdf.Array(kids[key])
        )
        if at_parent and key in at_parent:
            d.ActualText = pikepdf.String(at_parent[key])
        el = pdf.make_indirect(d)
        els.append(el)
        for m in kids[key]:
            by_mcid[m] = el
    doc.K = pikepdf.Array(els)
    st.K = pikepdf.Array([doc])
    st.ParentTree = pikepdf.Dictionary(
        Nums=pikepdf.Array([0, pdf.make_indirect(pikepdf.Array([by_mcid[m] for m in range(n)]))])
    )
    st.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String(doc_lang)
    pdf.docinfo['/Title'] = 'Synthetic language test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path


def build_across_pages(path, page1, page2, kids_a, kids_b, doc_lang='en'):
    """Two pages and one P element that runs across both (review 06, M1): page1 and page2 are lists of run texts (each its own
    MCID, numbered from 0 on each page, marks carrying /Lang en-US as born-digital books do). Element A has /Pg page 1 and the
    kids kids_a: ('1', m) an integer kid (MCID m on page 1) or ('2', m) an MCR to MCID m on page 2. Element B has /Pg page 2 and
    integer kids kids_b (MCIDs on page 2). Every page-1 run not in kids_a goes under a P of its own. Returns the path."""
    pdf = pikepdf.new()
    pgs = []
    for runs in (page1, page2):
        out = ['BT', '/F1 11 Tf', '72 740 Td']
        for n, t in enumerate(runs):
            out += [f'/Span <</MCID {n} /Lang (en-US)>> BDC', show('F1', t), 'EMC']
        out.append('ET')
        page = pdf.add_blank_page(page_size=(612, 792))
        page.obj.Resources = pikepdf.Dictionary(Font=fonts(pdf))
        page.obj.Contents = pdf.make_stream('\n'.join(out).encode('latin-1'))
        pgs.append(page.obj)
    pgs[0].StructParents = 0
    pgs[1].StructParents = 1
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )

    def P(pg, ks):
        return pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg, K=pikepdf.Array(ks))
        )

    def mcr(m):
        return pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=pgs[1], MCID=m)

    a = P(pgs[0], [m if p == '1' else mcr(m) for p, m in kids_a])
    b = P(pgs[1], list(kids_b))
    by1 = {m: a for p, m in kids_a if p == '1'}
    by2 = {m: a for p, m in kids_a if p == '2'}
    by2.update({m: b for m in kids_b})
    els = [a, b]
    for m in range(len(page1)):
        if m not in by1:
            e = P(pgs[0], [m])
            els.insert(0, e)
            by1[m] = e
    doc.K = pikepdf.Array(els)
    st.K = pikepdf.Array([doc])
    st.ParentTree = pikepdf.Dictionary(
        Nums=pikepdf.Array(
            [
                0,
                pdf.make_indirect(pikepdf.Array([by1[m] for m in range(len(page1))])),
                1,
                pdf.make_indirect(pikepdf.Array([by2[m] for m in range(len(page2))])),
            ]
        )
    )
    st.ParentTreeNextKey = 2
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String(doc_lang)
    pdf.docinfo['/Title'] = 'Synthetic language test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path


def build_in_form(
    path,
    lines,
    doc_lang='en',
    page_lines=(),
    draws=1,
    second_page=False,
    do_inside=None,
    form_resources=True,
    page_refs=(),
    only_page_refs=(),
    page_mcid=None,
    at_marks=(),
    two_forms_share=None,
    no_structparents=False,
    form_rules=0,
    no_ref=(),
    named=False,
):
    """Text drawn inside one form XObject (#165), the way an auto-tagged OCR layer is: the page's content only draws the
    form; the form holds the runs, each its own marked content (MCID from 0, `/Lang (en-US)` in the marks unless a piece
    says otherwise); the tag tree names them with /MCR … /Stm and no /Pg (the element's /Pg gives the page); the form has
    its own /StructParents (key 1) and ParentTree array. lines: as build_lines' (each piece's text, font, parent, gap, lang).
      page_lines      runs drawn in the page's own content after the form, one P each, page MCIDs numbered after the form's
      draws           how many times the page draws the form; second_page: a second page draws it too
      do_inside       'artifact' or 'mcid': the form's Do sits inside /Artifact BMC … EMC, or inside marked content with an MCID
      form_resources  False: the form has no /Resources (the page's apply)
      page_refs       form MCIDs also named by a page-level integer kid of another P (the tree names them twice)
      only_page_refs  form MCIDs named only by a page-level integer kid (Sample N's PDF 87)
      page_mcid       a page MCID drawn in the page's own content with this number (shared with a form run)
      at_marks        form MCIDs whose marks carry /ActualText
      two_forms_share an MCID a second, single-use form on the page also draws
      no_structparents  the form has no /StructParents
      form_rules      how many untagged rules (a stroked line each) the form draws after its text (fix_paths' case)
      no_ref          form MCIDs no tree reference names at all (neither /Stm nor a page kid)
      named           each of the form's runs names its property list (/Span /MC<n> BDC, the dictionary in the form's own
                      /Resources /Properties) instead of writing it inline (review 06 §2)
    Returns the path."""
    pdf = pikepdf.new()
    F = fonts(pdf)
    out, y, n, kids, order, langs = ['BT', '72 740 Td'], 740, 0, {}, [], {}
    named_props = {}
    for line in lines:
        cur = None
        for pc in line:
            size, font = pc.get('size', 11), pc.get('font', 'F1')
            if (font, size) != cur:
                out.append(f'/{font} {size} Tf')
                cur = (font, size)
            if pc.get('gap'):
                out.append(f'[-{pc["gap"]}] TJ')
            lang = pc.get('lang', 'en-US')
            props = (
                f'<</MCID {n}'
                + (f' /Lang ({lang})' if lang else '')
                + (' /ActualText (x)' if n in at_marks else '')
                + '>>'
            )
            if named:
                named_props[f'/MC{n}'] = props
                props = f'/MC{n}'
            out += [f'/Span {props} BDC', show(font, pc['text']), 'EMC']
            key = pc.get('parent', 'P0')
            if key not in kids:
                kids[key] = []
                order.append(key)
            kids[key].append(n)
            n += 1
        out.append('0 -30 Td')
        y -= 30
    out.append('ET')
    out += [f'{20 + 10 * k} 20 m 200 {20 + 10 * k} l S' for k in range(form_rules)]
    form = pdf.make_stream('\n'.join(out).encode('latin-1'))
    form.Type = pikepdf.Name.XObject
    form.Subtype = pikepdf.Name.Form
    form.BBox = [0, 0, 612, 792]
    if form_resources:
        form.Resources = pikepdf.Dictionary(Font=F)
    if named:  # each dictionary parsed from the same text the inline form would carry
        form.Resources.Properties = pikepdf.Dictionary(
            {
                k: next(
                    x.operands[1]
                    for x in pikepdf.parse_content_stream(pdf.make_stream(f'/Span {v} BDC EMC'.encode('latin-1')))
                )
                for k, v in named_props.items()
            }
        )
    if not no_structparents:
        form.StructParents = 1
    nform = n
    extra = None
    if two_forms_share is not None:
        extra = pdf.make_stream(
            f'BT /F1 11 Tf 72 100 Td /Span <</MCID {two_forms_share}>> BDC (Zzz) Tj EMC ET'.encode()
        )
        extra.Type = pikepdf.Name.XObject
        extra.Subtype = pikepdf.Name.Form
        extra.BBox = [0, 0, 612, 792]
        extra.Resources = pikepdf.Dictionary(Font=F)
    do = ['q /Fm0 Do Q'] * draws
    if do_inside == 'artifact':
        do = ['/Artifact BMC'] + do + ['EMC']
    if do_inside == 'mcid':
        do = ['/P <</MCID 90>> BDC'] + do + ['EMC']
    pout, pm = list(do), []
    if extra is not None:
        pout.append('q /Fm1 Do Q')
    k = nform if page_mcid is None else page_mcid
    for t in page_lines or (['Shared'] if page_mcid is not None else []):
        pout += ['BT /F1 11 Tf 72 80 Td', f'/Span <</MCID {k} /Lang (en-US)>> BDC', show('F1', t), 'EMC', 'ET']
        pm.append(k)
        k += 1
    pages_ = []
    for i in range(2 if second_page else 1):
        page = pdf.add_blank_page(page_size=(612, 792))
        xo = pikepdf.Dictionary({'/Fm0': form})
        if extra is not None:
            xo['/Fm1'] = extra
        page.obj.Resources = pikepdf.Dictionary(Font=F, XObject=xo)
        page.obj.Contents = pdf.make_stream('\n'.join(pout if i == 0 else do).encode('latin-1'))
        pages_.append(page.obj)
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )

    def P(ks):
        return pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pages_[0], K=pikepdf.Array(ks))
        )

    els, form_arr = [], [None] * nform
    for key in order:
        ms = [m for m in kids[key] if m not in only_page_refs and m not in no_ref]
        el = P(
            [pikepdf.Dictionary(Type=pikepdf.Name.MCR, Stm=form, MCID=m) for m in ms]
            + [m for m in kids[key] if m in only_page_refs]
        )
        els.append(el)
        for m in kids[key]:
            if m not in no_ref:
                form_arr[m] = el
    page_arr = []
    if page_refs:
        el = P(list(page_refs))
        els.append(el)
    for m in pm:
        el = P([m])
        els.append(el)
        while len(page_arr) <= m:
            page_arr.append(None)
        page_arr[m] = el
    for m in list(page_refs) + list(only_page_refs):
        while len(page_arr) <= m:
            page_arr.append(None)
        page_arr[m] = next(e for e in els if any(isinstance(x, int) and int(x) == m for x in e.K))
    if extra is not None:
        el = P([pikepdf.Dictionary(Type=pikepdf.Name.MCR, Stm=extra, MCID=two_forms_share)])
        els.append(el)
        extra.StructParents = 2
    doc.K = pikepdf.Array(els)
    st.K = pikepdf.Array([doc])
    nums = [1, pdf.make_indirect(pikepdf.Array(form_arr))]
    if page_arr or pm:
        pages_[0].StructParents = 0
        nums = [0, pdf.make_indirect(pikepdf.Array(page_arr))] + nums
    if extra is not None:
        ea = [None] * (two_forms_share + 1)
        ea[two_forms_share] = els[-1]
        nums += [2, pdf.make_indirect(pikepdf.Array(ea))]
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array(nums))
    st.ParentTreeNextKey = 3
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String(doc_lang)
    pdf.docinfo['/Title'] = 'Synthetic language test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path
