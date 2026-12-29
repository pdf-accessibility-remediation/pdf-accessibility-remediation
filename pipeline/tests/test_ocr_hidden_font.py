"""test_ocr_hidden_font.py: a corrected word written into any program's OCR text, in the hidden font of lib/hidfont.py (#224).

Made-up pages of a made-up program: a standard font (or a Chinese one that names no font program), plain operators, render mode 3, in every
way such a layer places its text. Each goes through apply.py with a person's correction and through verify.py, and is then read by two
real readers' engines (Chrome's, PDFium; and pdfplumber). No model, nothing sent.

    python -m pytest tests/test_ocr_hidden_font.py -q

What is tested: the corrected word is one word in both readers, whatever the operators, the scaling, the spacing and the direction are; no
other word moves or joins its neighbour; a font name the page already uses is never written over, also when a finished PDF is the new
source; words drawn in pieces; words the OCR missed; soft hyphens; text that can't be followed, which gets spoken text with the reason
logged; Chinese across and down the page, also drawn in pieces, and a Latin word in it; the letters' widths; letters set wide apart; language tags inside a corrected run; two columns the OCR read as one line; the same bytes twice.
"""

import hashlib, json, os, shutil, sys
import pikepdf, pytest
from pikepdf import Array as A, Dictionary as D, Name as N

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from lib import hidfont  # noqa: E402
from test_language_forms import wo_of, spans  # noqa: E402
from test_ocr_corrections import corrected, run, run_texts  # noqa: E402
from test_ocr_word_pieces import read_by, unharmed  # noqa: E402

FOX = '(The qnick brown fox) Tj'


# ------------------------------------------------------------------ the page
def zh_font(pdf, chars, vertical, empty=False):
    """A Type0 font as another program writes one: no font program, ToUnicode in ranges, every character a full em. empty: with a font program
    whose one glyph has no outline, as Adobe's hidden font: Chrome's engine reads nothing of it down the page."""
    tu = (
        '/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapType 2 def 1 begincodespacerange <0000> <FFFF> endcodespacerange\n'
        f'{len(chars)} beginbfrange\n'
        + ''.join(f'<{k:04X}> <{k:04X}> <{ord(c):04X}>\n' for k, c in enumerate(chars, 1))
        + 'endbfrange endcmap end end'
    )
    cid = pdf.make_indirect(
        D(
            Type=N.Font,
            Subtype=N.CIDFontType0,
            BaseFont=N('/STSong-Light'),
            CIDSystemInfo=D(Registry=pikepdf.String('Adobe'), Ordering=pikepdf.String('GB1'), Supplement=2),
            DW=1000,
        )
    )
    if empty:
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        import io

        fb = FontBuilder(1000, isTTF=True)
        fb.setupGlyphOrder(['.notdef'])
        fb.setupCharacterMap({})
        fb.setupGlyf({'.notdef': TTGlyphPen(None).glyph()})
        fb.setupHorizontalMetrics({'.notdef': (1000, 0)})
        fb.setupHorizontalHeader(ascent=1000, descent=-250)
        fb.setupNameTable({'familyName': 'Empty', 'styleName': 'Regular'})
        fb.setupOS2()
        fb.setupPost()
        b = io.BytesIO()
        fb.save(b)
        cid.Subtype = N.CIDFontType2
        cid.CIDToGIDMap = N.Identity
        cid.FontDescriptor = pdf.make_indirect(
            D(
                Type=N.FontDescriptor,
                FontName=cid.BaseFont,
                Flags=4,
                FontBBox=A([0, -250, 1000, 1000]),
                ItalicAngle=0,
                Ascent=1000,
                Descent=-250,
                CapHeight=1000,
                StemV=80,
                FontFile2=pdf.make_stream(b.getvalue()),
            )
        )
    return pdf.make_indirect(
        D(
            Type=N.Font,
            Subtype=N.Type0,
            BaseFont=N('/STSong-Light'),
            Encoding=N('/Identity-V' if vertical else '/Identity-H'),
            DescendantFonts=A([cid]),
            ToUnicode=pdf.make_stream(tu.encode()),
        )
    )


def page(path, body, fname='/F1', form=None, rotate=0, zh=None, vertical=False, empty=False):
    """One page: a grey picture, then the OCR text body, "{n}" in it the start of marked run n and "~" its end. form: the text in a form
    XObject, 'own' with its own font list, 'none' with the page's. zh: the characters of a Chinese font /ZH (vertical, empty: zh_font)."""
    pdf = pikepdf.new()
    mids = 0
    while f'{{{mids}}}' in body:
        body = body.replace(f'{{{mids}}}', f'/P <</MCID {mids}>> BDC ')
        mids += 1
    fonts = D(
        {fname: pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding))}
    )
    if '\xad' in body:  # a soft hyphen, as the font's own ToUnicode names it
        fonts[fname].ToUnicode = pdf.make_stream(
            b'begincmap 1 begincodespacerange <00> <FF> endcodespacerange 2 beginbfrange <20> <7E> <0020> <AD> <AD> <00AD> endbfrange endcmap'
        )
    if zh:
        fonts[N('/ZH')] = zh_font(pdf, zh, vertical, empty)
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root))
    scan = pdf.make_stream(b'\xd0' * 100)
    scan.Type = N.XObject
    scan.Subtype = N.Image
    scan.Width = scan.Height = 10
    scan.BitsPerComponent = 8
    scan.ColorSpace = N.DeviceGray
    text = body.replace('~', ' EMC ').encode('cp1252')
    pic = b'/Artifact BMC q 612 0 0 792 0 0 cm /Im0 Do Q EMC '
    res = D(Font=fonts, XObject=D(Im0=scan))
    fx = None
    if form:
        fx = pdf.make_stream(text)
        fx.Type = N.XObject
        fx.Subtype = N.Form
        fx.BBox = A([0, 0, 612, 792])
        fx.StructParents = 1
        res.XObject.Fm = fx
        text = b'q /Fm Do Q'
        if form == 'own':
            fx.Resources = D(Font=fonts)
            del res['/Font']
    pdf.pages.append(
        pikepdf.Page(
            D(
                Type=N.Page,
                MediaBox=A([0, 0, 612, 792]),
                Resources=res,
                StructParents=0,
                Contents=pdf.make_stream(pic + text),
                **({'Rotate': rotate} if rotate else {}),
            )
        )
    )
    pg = pdf.pages[0].obj
    p = pdf.make_indirect(D(Type=N.StructElem, S=N.P, P=doc, Pg=pg))
    p.K = A([D(Type=N.MCR, MCID=k, Pg=pg, **({'Stm': fx} if form else {})) for k in range(mids)])
    doc.K = A([p])
    root.K = A([doc])
    root.ParentTree = pdf.make_indirect(D(Nums=A([0, A([] if form else [p] * mids), 1, A([p] * mids if form else [])])))
    root.ParentTreeNextKey = 2
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Synthetic'
    pdf.save(path, deterministic_id=True)
    return str(path)


def line(show, pre='', tm='1 0 0 1 72 700 Tm', fs=12, font='/F1'):
    return f'BT {font} {fs} Tf 3 Tr {pre} {tm} {{0}}{show}~ET'


def fixed(tmp_path, subs, body=None, wo=None, name='out', **k):
    """(the source, the finished PDF, the page's row in the log, the log): the page's text with each (old, new) of subs put right."""
    from review import ocr as O

    src = str(tmp_path / 'src.pdf')
    if body is not None:
        page(src, body, **k)
    t = O.Text(src)
    text = t.flow(1)
    t.close()
    for a, b in subs:
        assert a in text, (a, text)
        text = text.replace(a, b, 1)
    src, out, log, v = corrected(tmp_path, text=text, wo=wo, name=name)
    unharmed(v)
    assert not v['fonts']['unreadable'] and 'HiddenCorrection' not in str(v['fonts']) and not log.get('rejected')
    return src, out, log['ocr_corrections']['pages'][0], log


QUICK = [('qnick', 'quick')]


def boxes(path):
    """[(word, left, bottom, right, top)] as Chrome's engine places them."""
    import pypdfium2

    d = pypdfium2.PdfDocument(path)
    tp = d[0].get_textpage()
    out, cur = [], None
    for k in range(tp.count_chars()):
        c = tp.get_text_range(k, 1)
        if not c or c.isspace():
            cur = None
            continue
        x = tp.get_charbox(k)
        if cur is None:
            cur = [c, *x]
            out.append(cur)
        else:
            cur[0] += c
            cur[1:] = [min(cur[1], x[0]), min(cur[2], x[1]), max(cur[3], x[2]), max(cur[4], x[3])]
    tp.close()
    d.close()
    return out


def content(path):
    with pikepdf.open(path) as p:
        return [(str(i.operator), [o for o in i.operands]) for i in pikepdf.parse_content_stream(p.pages[0])]


# ------------------------------------------------------------------ one word, in every kind of layer
@pytest.mark.parametrize(
    'body, k',
    [
        (line(FOX), {}),
        (line('[(The) -300 (qnick) -300 (brown) -300 (fox)] TJ'), {}),  # the spaces are kerns
        (line('[(The q) 40 (ni) -30 (ck bro) 20 (wn fox)] TJ'), {}),  # kerns inside the words
        (line('(The ) Tj (qnick ) Tj (brown ) Tj (fox) Tj'), {}),
        (line('(The) Tj 24 0 Td (qnick) Tj 34 0 Td (brown) Tj 36 0 Td (fox) Tj', '0.6 Tc'), {}),
        (line(FOX, '300 Tz'), {}),
        (line(FOX, '20 Tz'), {}),
        (line(FOX, '-1 Tc 6 Tw'), {}),
        (line(FOX, '1 Tc 4 Tw'), {}),
        (line("(The qnick brown fox) '", '14 TL'), {}),
        (line('(The qnick brown fox) Tj', tm='12 0 0 9 72 300 Tm', fs=1), {}),  # the size in the matrix
        (line(FOX, tm='0.99 0.12 -0.12 0.99 72 600 Tm'), {}),  # slanted
        (line(FOX), {'rotate': 90}),
        (line(FOX), {'form': 'own'}),
        (line(FOX), {'form': 'none'}),
    ],
    ids=[
        'Tj',
        'kerned spaces',
        'kerned letters',
        'words',
        'placed words',
        'wide',
        'narrow',
        'tight',
        'loose',
        'quote',
        'matrix',
        'slanted',
        'turned page',
        'form',
        'form without fonts',
    ],
)
def test_the_corrected_word_is_one_word_in_the_readers(tmp_path, body, k):
    """The other words keep their place (F3: a word scaled into its last letter's spacing ran into the next)."""
    src, out, r, _ = fixed(tmp_path, QUICK, body, **k)
    assert (r['rewritten'], r['spans']) == (1, 0) and 'spans_why' not in r
    n = 1 if k.get('rotate') else 2
    was, now = read_by(src)[:n], read_by(out)[:n]  # pdfplumber reads a turned page letter by letter
    assert was[0].count('qnick') == 1 and now == tuple([w.replace('qnick', 'quick') for w in x] for x in was)
    for x, y in zip(boxes(src), boxes(out)):
        if y[0] != 'quick':
            assert x[0] == y[0] and max(abs(a - b) for a, b in zip(x[1:], y[1:])) < 0.6, (x, y)
        else:
            assert abs(x[1] - y[1]) < 1.5 and x[3] - 8 < y[3] < x[3] + 1.5  # its highlight, over the printed word


def test_the_hidden_letters_are_as_wide_as_print_has_them(tmp_path):
    """All were half an em: a search for a part of the word marked another part, and a one-letter word ran into the next."""
    import pypdfium2

    src, out, r, _ = fixed(tmp_path, [('mi11iw', 'milliw')], line('(The mi11iw fox) Tj'))
    d = pypdfium2.PdfDocument(out)
    tp = d[0].get_textpage()
    t = tp.get_text_range()
    k = t.index('milliw')
    w = [(lambda b: b[2] - b[0])(tp.get_charbox(k + n)) for n in range(6)]
    tp.close()
    d.close()
    assert w[0] > 2 * w[1] and w[5] > 2 * w[1] and max(w[1:5]) < 1.2 * min(w[1:5])
    assert [hidfont.width(c) for c in 'imʻ圖'] == [300, 800, hidfont.width('ʻ'), 1000] and hidfont.width(
        'ā'
    ) == hidfont.width('a')


def test_a_word_of_letters_set_wide_apart_is_one_word(tmp_path):
    src, out, r, _ = fixed(
        tmp_path, [('q n i', 'q u i'), ('f o x', 'f a x')], line(FOX, '6 Tc 10 Tw')
    )  # only the changed letters are typed: the rest of the word goes with them
    assert r['rewritten'] == 1 and read_by(out)[0] == ['The', 'quick', 'brown', 'fax']


def test_a_two_line_operator_keeps_its_line_step_and_spacing(tmp_path):
    """The operator " sets the word and letter spacing and goes to the next line first; the line after it keeps both."""
    src, out, r, _ = fixed(
        tmp_path, QUICK, line('(First line here) Tj 3 1 (The qnick brown fox) " (Next line here) \'', '14 TL')
    )
    assert r['rewritten'] == 1 and read_by(out)[0] == 'First line here The quick brown fox Next line here'.split()
    a, b = boxes(src), boxes(out)
    assert (
        all(max(abs(p - q) for p, q in zip(x[1:], y[1:])) < 0.6 for x, y in zip(a, b) if y[0] != 'quick')
        and [y[0] for y in b][4] == 'quick'
    )


@pytest.mark.parametrize('n', [1, 8, 60])
def test_a_correction_of_any_length_is_written(tmp_path, n):
    """No limit on the length (item 2): what a person types is what a reader gets."""
    new = 'fox' + ' and more words' * n
    _, out, r, _ = fixed(tmp_path, [('fox', new)], line('(The quick brown fox jumped) Tj'))
    assert (r['rewritten'], r['spans']) == (1, 0) and all(
        x == ('The quick brown ' + new + ' jumped').split() for x in read_by(out)
    )


def test_one_letter_words(tmp_path):
    """PDFium drops a piece of a single empty glyph that stays in the layer's own font, so it goes in the hidden font as it is."""
    _, out, r, _ = fixed(tmp_path, [('0f', 'of')], line('(a 0f I went O 7) Tj'))
    assert r['spans'] == 0 and all(x == 'a of I went O 7'.split() for x in read_by(out))


# ------------------------------------------------------------------ F1: the names of the fonts
@pytest.mark.parametrize('form', [None, 'own', 'none'])
def test_a_font_name_the_page_uses_is_not_written_over(tmp_path, form):
    _, out, r, _ = fixed(tmp_path, QUICK, line(FOX, font='/HC0'), fname='/HC0', form=form)
    assert r['rewritten'] == 1 and all(x == 'The quick brown fox'.split() for x in read_by(out))
    with pikepdf.open(out) as p:
        res = p.pages[0].Resources
        f = (res.XObject.Fm.Resources if form == 'own' else res).Font
        assert (
            f['/HC0'].BaseFont == '/Helvetica' and sum(str(x.BaseFont) == '/HiddenCorrection' for x in f.values()) == 1
        )


def test_a_finished_pdf_as_a_new_source_keeps_its_corrected_words(tmp_path):
    _, first, _, _ = fixed(tmp_path, QUICK, line('(The qnick brown fox jumpd) Tj'))
    (tmp_path / 'b').mkdir()
    shutil.copy(first, tmp_path / 'b' / 'src.pdf')
    _, out, r, _ = fixed(tmp_path / 'b', [('jumpd', 'jumped')])
    assert r['rewritten'] == 1 and all(x == 'The quick brown fox jumped'.split() for x in read_by(out))
    (tmp_path / 'c').mkdir()
    shutil.copy(first, tmp_path / 'c' / 'src.pdf')  # the corrected word itself corrected again
    _, out, r, _ = fixed(tmp_path / 'c', [('quick', 'quiet')])
    assert (r['rewritten'], r['spans']) == (1, 0) and all(
        x == 'The quiet brown fox jumpd'.split() for x in read_by(out)
    )


# ------------------------------------------------------------------ F2: a word in pieces
PIECES = 'BT /F1 12 Tf 3 Tr 1 0 0 1 72 700 Tm {0}(Old ) Tj~{1}(HAWAI) Tj~40.7 0 Td {2}(1) Tj~7 0 Td {3}(I ) Tj~8 0 Td {4}(town) Tj~ET'


def test_a_word_in_pieces_with_a_wide_first_piece_is_one_word(tmp_path):
    """HAWAIʻI, read as HAWAI | 1 | I. The new letters aren't squeezed in the first piece, so no gap opens before the next one."""
    _, out, r, _ = fixed(tmp_path, [('HAWAI1I', 'HAWAIʻI')], PIECES.replace('40.7 0 Td', '62 0 Td'))
    assert r['spans'] == 0 and all(x == 'Old HAWAIʻI town'.split() for x in read_by(out)), read_by(out)


def test_a_word_in_pieces_whose_length_changes_much_is_one_word(tmp_path):
    for k, new in enumerate(('HI', 'HAWAIIAN-ISLANDERS')):
        d = tmp_path / str(k)
        d.mkdir()
        _, out, r, _ = fixed(d, [('HAWAI1I', new)], PIECES.replace('40.7 0 Td', '62 0 Td'))
        assert r['spans'] == 0 and all(x == ['Old', new, 'town'] for x in read_by(out)), read_by(out)


def test_a_shorter_word_keeps_letters_of_a_common_width(tmp_path):
    """Letters stretched wide make the narrow gap after them look like none to macOS Preview, where the page has no space characters."""
    import pdfplumber

    _, out, r, _ = fixed(
        tmp_path, [('marnalanaia', 'malana')], line('1 0 0 1 72 700 Tm (marnalanaia) Tj 1 0 0 1 142 700 Tm (town) Tj')
    )
    with pdfplumber.open(out) as p:
        w = [c['x1'] - c['x0'] for c in p.pages[0].chars if 'Hidden' in c['fontname']]
    assert (
        r['spans'] == 0
        and all(x == ['malana', 'town'] for x in read_by(out))
        and len(w) == 6
        and all(x <= 12 * hidfont.width(c) / 1000 * 1.25 + 0.01 for c, x in zip('malana', w))
    )


# ------------------------------------------------------------------ F4: a word the OCR missed
@pytest.mark.parametrize(
    'show',
    [
        '(The) Tj ( ) Tj 70 0 Td (brown) Tj ( ) Tj 45 0 Td (fox) Tj',  # the space an operator of its own
        '(The ) Tj 70 0 Td (brown ) Tj 45 0 Td (fox) Tj',
        '(The) Tj ( ) Tj 1 0 0 1 142 700 Tm (brown) Tj ( ) Tj (fox) Tj',  # what comes next follows the pen
    ],
    ids=['own space', 'space inside', 'by the pen'],
)
def test_a_missed_word_in_its_gap_leaves_room_before_the_next(tmp_path, show):
    src, out, r, _ = fixed(tmp_path, [('The', 'The quick')], line(show))
    assert r['spans'] == 0 and all(x == 'The quick brown fox'.split() for x in read_by(out))
    a, b = {x[0]: x[1:] for x in boxes(src)}, {x[0]: x[1:] for x in boxes(out)}
    assert (
        all(max(abs(p - q) for p, q in zip(a[w], b[w])) < 0.6 for w in a)
        and a['The'][2] < b['quick'][0]
        and b['quick'][2] < a['brown'][0]
    )


def test_a_missed_word_with_no_gap_is_written_with_the_word_before(tmp_path):
    _, out, r, _ = fixed(tmp_path, [('The', 'The quick')], line('(The brown fox) Tj'))
    assert r['spans'] == 0 and all(x == 'The quick brown fox'.split() for x in read_by(out))


# ------------------------------------------------------------------ F5: what is left alone, and what can't be followed
def test_a_stretch_whose_spaces_alone_differ_stays(tmp_path):
    """Two spaces between the words: the page's text has one, and nobody asked for a change there."""
    src, out, r, log = fixed(
        tmp_path, [('jumpd', 'jumped')], line('(The  quick   brown fox) Tj 0 -20 Td (it jumpd over) Tj')
    )
    assert r['rewritten'] == 1 and log['ocr_text_rewritten'] == {'1': [['it jumpd over', 'it jumped over']]}
    assert [bytes(o[0]) for op, o in content(out) if op == 'Tj'][0] == b'The  quick   brown fox'


@pytest.mark.parametrize(
    'body',
    [line('[(The ) (qnick) 6000 ( brown fox)] TJ'), line(FOX, '-100 Tz', '1 0 0 1 400 700 Tm')],
    ids=['backward kern', 'mirrored'],
)
def test_text_that_cannot_be_followed_gets_spoken_text_and_says_why(tmp_path, body):
    src, out, r, _ = fixed(tmp_path, [('nick', 'uick')], body)
    assert (r['rewritten'], r['spans'], r['spans_why']) == (0, 1, {'font': 1}) and run_texts(out) == run_texts(src)
    assert any('uick' in str(o[1].get('/ActualText', '')) for op, o in content(out) if op == 'BDC')


# ------------------------------------------------------------------ F8: the space
def test_the_hidden_fonts_space_is_as_wide_as_its_font_says(tmp_path):
    _, out, _, _ = fixed(tmp_path, [('fox', 'fox and hen')], line('(The quick brown fox) Tj'))
    with pikepdf.open(out) as p:
        f = next(x for x in p.pages[0].Resources.Font.values() if str(x.BaseFont) == '/HiddenCorrection')
        d = f.DescendantFonts[0]
        n, w, v = hidfont.widths(f)
        from fontTools.ttLib import TTFont
        import io

        t = TTFont(io.BytesIO(d.FontDescriptor.FontFile2.read_bytes()))
        codes = f.ToUnicode.read_bytes()
        assert (n, v, int(d.DW)) == (2, False, hidfont.CELL) and b'<0020>' in codes and w(1) == hidfont.width(' ')
        gid = d.CIDToGIDMap.read_bytes()
        order = t.getGlyphOrder()
        assert len(gid) >= 2 * 8 and all(
            t['hmtx'][order[int.from_bytes(gid[2 * c : 2 * c + 2], 'big')]][0] == w(c) for c in range(1, len(gid) // 2)
        )


# ------------------------------------------------------------------ soft hyphens (faults 1 and 2)
SHY = 'BT /F1 12 Tf 3 Tr 14 TL 1 0 0 1 72 700 Tm {0}(The qnick brown fo\xadx jum\xad) Tj~T* {1}(ped over the lazy dog) Tj~ET'


def test_a_page_with_soft_hyphens_takes_a_correction(tmp_path):
    """A soft hyphen is no letter a person sees: it neither refuses the page nor counts as a word of its own."""
    _, out, r, _ = fixed(tmp_path, QUICK, SHY)
    assert r['attached'] and (r['rewritten'], r['spans']) == (1, 0) and not r.get('missed_off_print')
    assert 'quick' in read_by(out)[0]
    soft = lambda f: sum(x.count('\xad') for x in run_texts(f).values())
    assert soft(out) == soft(str(tmp_path / 'src.pdf')) == 2  # they stay in the text


def test_a_word_split_at_a_soft_hyphen_is_no_missed_word(tmp_path):
    """The word before the soft hyphen corrected: nothing is reported as a word the OCR missed."""
    from review import ocr as O

    src = page(tmp_path / 'src.pdf', SHY)
    t = O.Text(src)
    flow = t.flow(1)
    t.close()
    word = next(w for w in flow.split() if w.startswith('jum'))
    _, out, r, _ = fixed(tmp_path, [(word, word.replace('jum', 'bum'))])
    assert (
        r['spans'] == 0 and not r.get('missed_words') and not r.get('missed_off_print') and not r.get('missed_in_gaps')
    ), r


# ------------------------------------------------------------------ Chinese, across and down the page
ZH = '圖書舘館開放時間每日'
hexes = lambda s: '<' + ''.join(f'{ZH.index(c) + 1:04X}' for c in s) + '>'


@pytest.mark.parametrize(
    'vertical, empty', [(False, False), (True, False), (True, True)], ids=['across', 'down', 'down, no outlines']
)
def test_chinese_in_another_programs_layer(tmp_path, vertical, empty):
    """One character is put right, and the line stays in its order. Across, the characters around it stay in the layer's own font."""
    src, out, r, log = fixed(
        tmp_path,
        [('舘', '館')],
        line(hexes('圖書舘開放時間') + ' Tj', font='/ZH'),
        zh=ZH,
        vertical=vertical,
        empty=empty,
    )
    assert (r['rewritten'], r['spans']) == (1, 0) and run_texts(out) == {0: '圖書館開放時間'}
    import pypdfium2

    d = pypdfium2.PdfDocument(out)
    got = ''.join(d[0].get_textpage().get_text_range().split())
    d.close()
    assert (
        got == '圖書館開放時間'
    )  # down the page the rest of its line is in the hidden font too: from a font with no outlines Chrome's engine read the corrected character alone
    with pikepdf.open(out) as p:
        assert {str(x.Encoding) for k, x in p.pages[0].Resources.Font.items() if k.startswith('/HC')} == {
            '/Identity-V' if vertical else '/Identity-H'
        }


@pytest.mark.parametrize('subs', [[], [('舘', '館')]], ids=['no correction', 'one line corrected'])
def test_a_line_down_the_page_is_read_from_a_layer_with_no_outlines(tmp_path, subs):
    """Chrome's engine reads no letter down the page whose glyph has no box, so apply's own blank font gives each a box and no ink (fix_ocr_fonts)."""
    body = (
        line(hexes('圖書舘開放') + ' Tj', font='/ZH')
        + ' '
        + line(hexes('每日時間') + ' Tj', font='/ZH', tm='1 0 0 1 200 700 Tm').replace('{0}', '{1}')
    )
    page(str(tmp_path / 'src.pdf'), body, zh=ZH, vertical=True, empty=True)
    with pikepdf.open(tmp_path / 'src.pdf', allow_overwriting_input=True) as p:
        f = p.pages[0].Resources.Font['/ZH']
        f.BaseFont = f.DescendantFonts[0].BaseFont = N('/HiddenVertOCR')
        p.save()
    if subs:
        src, out, r, log = fixed(tmp_path, subs)
    else:
        src, out, log, v = corrected(tmp_path, text='-', attach=False)
        unharmed(v)
    want = '圖書' + ('館' if subs else '舘') + '開放每日時間'
    assert log['ocr_fonts']['replaced'] and not log.get('rejected')
    import numpy as np, pypdfium2

    d = pypdfium2.PdfDocument(out)
    got = ''.join(d[0].get_textpage().get_text_range().split())
    d.close()
    assert sorted(got) == sorted(want), got
    assert ''.join(run_texts(out).values()) == want
    pics = [np.asarray(pypdfium2.PdfDocument(f)[0].render(scale=2).to_pil()) for f in (src, out)]
    assert (pics[0] == pics[1]).all()


def places(path):
    """[(character, x, y)]: where Chrome's engine draws each character, without the spaces it reads between them."""
    import ctypes, pypdfium2, pypdfium2.raw as R

    d = pypdfium2.PdfDocument(path)
    tp = d[0].get_textpage()
    out = []
    for k in range(tp.count_chars()):
        x, y = ctypes.c_double(), ctypes.c_double()
        R.FPDFText_GetCharOrigin(tp.raw, k, x, y)
        out.append((tp.get_text_range(k, 1), x.value, y.value))
    tp.close()
    d.close()
    return out


LINE = '時每圖書開放日間'


@pytest.mark.parametrize('vertical', [False, True], ids=['across', 'down'])
@pytest.mark.parametrize(
    'cuts, old, new',
    [
        ([1] * 8, '圖', ''),
        ([1] * 8, '圖', '圖館'),
        ([2, 2, 4], '圖書', ''),
        ([2, 6], '圖書', ''),
        ([3, 3, 2], '開', '開館'),
    ],
    ids=[
        'letter by letter, one out',
        'letter by letter, one in',
        'an operator out',
        'the first of an operator out',
        'three operators, one in',
    ],
)
def test_a_line_drawn_in_pieces_keeps_its_letters_in_place(tmp_path, cuts, old, new, vertical):
    """A Chinese line is one word to a reader. With a letter more or less it went into its first piece as a whole, all letters in the room of one."""
    at = [sum(cuts[:k]) for k in range(len(cuts))]
    body = ' '.join(hexes(LINE[a : a + n]) + ' Tj' for a, n in zip(at, cuts))
    src, out, r, log = fixed(tmp_path, [(old, new)], line(body, font='/ZH'), zh=ZH, vertical=vertical)
    want = LINE.replace(old, new)
    assert (
        r['spans'] == 0 and run_texts(out)[0].replace(' ', '') == want and all(''.join(x) == want for x in read_by(out))
    )
    got = places(out)
    start = 72 if not vertical else 700 - 12 * 0.88
    pos = [(p[1] - start) / 12 if not vertical else (start - p[2]) / 12 for p in got if p[0] in LINE]
    assert not vertical or len({round(p[1]) for p in got}) <= 2  # the line stays in its column
    for c, k in zip([c for c in want if c in LINE], pos):
        assert abs(k - LINE.index(c)) <= max(0, len(old) - len(new)) + 0.6, (c, k, got)


def test_a_latin_word_down_the_page_lies_on_its_side(tmp_path):
    """As print sets it. One letter under the other, a reader gave it letter by letter."""
    zh = ZH + 'Zuvi'
    h = lambda s: '<' + ''.join(f'{zh.index(c) + 1:04X}' for c in s) + '>'
    src, out, r, log = fixed(
        tmp_path,
        [('Zuvi', 'Zuvu')],
        line(f'[{h("圖書")} {h("Zuvi")} {h("開放時間")}] TJ', font='/ZH'),
        zh=zh,
        vertical=True,
    )
    assert (r['rewritten'], r['spans']) == (1, 0) and ''.join(run_texts(out)[0].split()) == '圖書Zuvu開放時間'
    assert read_by(out)[0] == ['圖書Zuvu開放時間']
    tm = [[float(v) for v in o] for op, o in content(out) if op == 'Tm']
    assert [x[:4] for x in tm] == [[1, 0, 0, 1], [0, -1, 1, 0], [1, 0, 0, 1]] and tm[-1] == tm[
        0
    ]  # a quarter turn, then the line's own matrix is put back
    got = places(out)
    y = [p[2] for p in got if p[0] in ZH]
    assert len({round(p[1]) for p in got if p[0] in ZH}) == 1 and y == sorted(
        y, reverse=True
    )  # what comes after it stands in the column


def test_a_latin_word_in_two_pieces_down_the_page_is_one_word(tmp_path):
    """The first piece has room for one letter, in a smaller size. It stood upright beside the rest on its side, and pdfplumber read two words."""
    import pdfplumber

    zh = ZH + 'aZuvi'
    h = lambda s: '<' + ''.join(f'{zh.index(c) + 1:04X}' for c in s) + '>'
    src, out, r, log = fixed(
        tmp_path,
        [('a圖書館', 'Zuvu')],
        f'BT /ZH 12 Tf 3 Tr 0.6 0 0 1 300 700 Tm {{0}}{h("a")} Tj ~2 0 0 1 300 688 Tm {{1}}{h("圖書館")} Tj ~ET',
        zh=zh,
        vertical=True,
        wo=wo_of([('圖書館', 'zh', [[1, 1, 0, 2]])]),
    )
    assert (r['rewritten'], r['spans']) == (2, 0) and read_by(out)[0] == ['Zuvu']
    with pdfplumber.open(out) as p:
        assert [w['text'] for w in p.pages[0].extract_words()] == ['Zuvu']  # fixed() has asked verify the same
    tm = [[float(v) for v in o] for op, o in content(out) if op == 'Tm']
    assert sum(x[:4] == [0, -1, 2, 0] for x in tm) == 2
    v = json.load(open(out + '.verify.json'))['language']
    assert v['spans_written'] == 1 and v['mismatches'] == 0  # the space written after the word is in the log's text too
    one = fixed(tmp_path, [('a', 'Z')], line(f'{h("圖a書")} Tj', font='/ZH'), name='one', zh=zh, vertical=True)[1]
    assert all(
        [float(v) for v in o][:4] == [1, 0, 0, 1] for op, o in content(one) if op == 'Tm'
    )  # a letter by itself stands upright


def test_two_columns_read_as_one_line_in_another_programs_layer(tmp_path):
    """#227's column cutting, where the readings go into the hidden font: the second column's words take their own lines."""
    f = (
        lambda k,
        y,
        a,
        b: f'BT 3 Tr {{{k}}}1 0 0 1 72 {y} Tm /F1 12 Tf ({a}) Tj 1 0 0 1 320 {y} Tm /ZH 12 Tf {hexes(b)} Tj ~ET '
    )
    page(
        tmp_path / 'src.pdf',
        f(0, 700, 'The library opens', '圖書舘開放') + f(1, 680, 'Books are lent', '時間每日'),
        zh=ZH,
    )
    (tmp_path / 'wo.json').write_text(
        json.dumps(
            {
                'page_readings': [
                    {'page': 1, 'kind': 'cjk', 'text': 'The library opens\nBooks are lent\n圖書館開放\n時間每日'}
                ]
            }
        )
    )
    src, out = str(tmp_path / 'src.pdf'), str(tmp_path / 'out.pdf')
    run('apply.py', src, tmp_path / 'wo.json', out)
    run('verify.py', src, out)
    log, v = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    r = log['page_readings'][0]
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and r['unplaced'] == 0
        and sorted(r['parts']) == [[0, 2, 1], [1, 3, 1]]
    ), r
    t = run_texts(out)
    assert '圖書館開放' in t[0].replace(' ', '') and '時間每日' in t[1].replace(' ', '') and 'The library opens' in t[0]
    assert v['actual_text_spans']['result'] == 0


# ------------------------------------------------------------------ language tags inside a corrected run
@pytest.mark.parametrize(
    'subs, words',
    [([('qnick', 'quick')], {'kane', 'wahine'}), ([('kane', 'kāne')], {'kāne', 'wahine'})],
    ids=['another word', 'the tagged word'],
)
def test_a_language_tag_inside_a_corrected_run_is_placed(tmp_path, subs, words):
    """The run's text now stands in several operators: a tag finds its word by the source's places (apply.py _RUN_MAP)."""
    src, out, r, log = fixed(
        tmp_path,
        subs,
        line('(The qnick wahine and kane sat) Tj'),
        wo=wo_of([('kane', 'haw', [[1, 0, 21, 24]]), ('wahine', 'haw', [[1, 0, 10, 15]])]),
    )
    assert r['rewritten'] == 1 and not (log.get('language_parts') or {}).get('refused_places')
    t = run_texts(out)
    assert {''.join(t[m] for m in ms).strip() for lang, ms, *_ in spans(out) if lang == 'haw'} == words
    assert read_by(out)[1] == ' '.join(['The qnick wahine and kane sat'.replace(*subs[0])]).split()


# ------------------------------------------------------------------ the same input, the same bytes
def test_the_same_input_gives_the_same_bytes(tmp_path):
    _, a, _, _ = fixed(tmp_path, [('qnick', 'quick'), ('fox', 'ʻfox')], line(FOX))
    _, b, _, _ = fixed(tmp_path, [('qnick', 'quick'), ('fox', 'ʻfox')], name='again')
    assert hashlib.sha256(open(a, 'rb').read()).digest() == hashlib.sha256(open(b, 'rb').read()).digest()


# ------------------------------------------------------------------ lib/hidfont.py
def gl(text, w=0.5, tc=0.0, kerns=()):
    return [[c.encode(), c, w + tc - dict(kerns).get(k, 0), dict(kerns).get(k, 0), w] for k, c in enumerate(text)]


def test_only_the_changed_words_are_taken_out_of_the_layers_font():
    s = lambda old, new, **k: [(old[a:b], t) for a, b, t in hidfont.segments(gl(old), new, **k)]
    assert s('The qnick fox', 'The quick fox') == [('The ', None), ('qnick', 'quick'), (' fox', None)]
    assert s('The fox', 'The red fox') in ([('The', 'The red'), (' fox', None)], [('The ', 'The red '), ('fox', None)])
    assert s('a qnick fox', 'a quick fox')[1] == ('qnick', 'quick') and s('0f all', 'of all') == [
        ('0f', 'of'),
        (' all', None),
    ]
    assert s('the the the', 'the thé the', edits=[(4, 7, 'thé')]) == [
        ('the ', None),
        ('the', 'thé'),
        (' the', None),
    ]  # the place, not the text, says which


def test_the_last_letters_spacing_stays_out_of_the_words_width():
    adv, tail = hidfont.room(gl('fox', tc=0.1))
    assert abs(adv - 1.8) < 1e-9 and abs(tail - 0.1) < 1e-9
    adv, tail = hidfont.room(gl('fox', kerns=[(2, -0.3)]))
    assert abs(adv - 1.8) < 1e-9 and abs(tail - 0.3) < 1e-9
    assert hidfont.room([]) == (0, 0)
