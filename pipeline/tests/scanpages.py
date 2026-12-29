"""Synthetic scanned pages for the table and text-page tests (#227): every printed word is a marked run of its own, set into paragraphs, as the
auto-tagger leaves a scan. Invented words only. One small function per case; each writes a PDF and returns its path.

    plain(path) · levels(path) · wrapped(path) · spanning(path) · missing_column(path) · cut_off(path) · repeated(path) · in_form(path) ·
    corrected(path) · in_list(path) · beside_prose(path) · long(path) · two_pages(path) ·
    facing(path, step) · odd(path, case)
"""

import hashlib, json, os
import pikepdf

W, H = 400, 600
N = pikepdf.Name
ROWS = [
    ('Hana', '120', '14', '3.2'),
    ('Kula', '98', '11', '2.9'),
    ('Lahaina', '240', '31', '4.0'),
    ('Paia', '77', '8', '1.6'),
    ('Wailuku', '310', '42', '4.4'),
    ('Total', '845', '106', '3.2'),
]
HEAD = ('Town', 'Houses', 'Wells', 'Share')
XS = (40, 160, 230, 300)


def words(y, *cells):
    """One printed line at y (from the top): cells (x, text); about 4.4 points a letter at 8 points."""
    out = []
    for x, t in cells:
        for w in t.split():
            out.append((x, y, w))
            x += 4.6 * len(w) + 3
    return out


def pdf(path, pages, form=False, spans=(), tags=None):
    """pages: [(lines, rules)]; lines: lists of words(); rules: (y, x0, x1). Each line is one paragraph, unless tags(page number) gives
    [('P' or 'L', [line numbers])]. form: each page is drawn inside one form. spans: words that stand in a Span with a corrected spelling."""
    p = pikepdf.new()
    font = p.make_indirect(
        pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    )
    root = p.make_indirect(pikepdf.Dictionary(Type=N.StructTreeRoot))
    doc = p.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N.Document, P=root))
    top, nums = [], []
    for n, (lines, rules) in enumerate(pages):
        ops, run, at = (
            [f'/Artifact BMC 0.8 w ' + ' '.join(f'{a} {H - y} m {b} {H - y} l S' for y, a, b in rules) + ' EMC']
            if rules
            else [],
            0,
            [],
        )
        for line in lines:
            ids = []
            for x, y, t in line:
                ops.append(f'/P <</MCID {run}>> BDC BT /F1 8 Tf 1 0 0 1 {x} {H - y - 7} Tm ({t} ) Tj ET EMC')
                ids.append((run, t))
                run += 1
            at.append(ids)
        pg = pikepdf.Page(
            pikepdf.Dictionary(
                Type=N.Page, MediaBox=[0, 0, W, H], Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
            )
        )
        p.pages.append(pg)
        pg = p.pages[-1].obj
        fx = None
        if form:
            fx = p.make_stream('\n'.join(ops).encode())
            fx.Type, fx.Subtype, fx.BBox, fx.StructParents = N.XObject, N.Form, pikepdf.Array([0, 0, W, H]), n
            fx.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
            pg.Resources.XObject = pikepdf.Dictionary(Fx=fx)
            pg.Contents = p.make_stream(b'/Fx Do')
        else:
            pg.StructParents = n
            pg.Contents = p.make_stream('\n'.join(ops).encode())
        own = [None] * run
        el = lambda s, par, **k: p.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N('/' + s), P=par, Pg=pg, **k))
        kid = lambda m: m if not form else pikepdf.Dictionary(Type=N.MCR, Pg=pg, Stm=fx, MCID=m)

        def fill(e, ids):
            ks = []
            for m, t in ids:
                if t in spans:
                    s = el('Span', e, ActualText=pikepdf.String(t + 'x'))
                    s.K = pikepdf.Array([kid(m)])
                    own[m] = s
                    ks.append(s)
                else:
                    own[m] = e
                    ks.append(kid(m))
            e.K = pikepdf.Array(ks)

        for kind, ls in tags(n) if tags else [('P', [i]) for i in range(len(lines))]:
            if kind == 'P':
                e = el('P', doc)
                fill(e, [x for i in ls for x in at[i]])
                top.append(e)
                continue
            e = el('L', doc)
            lis = []
            for i in ls:
                li = el('LI', e)
                b = el('LBody', li)
                li.K = pikepdf.Array([b])
                fill(b, at[i])
                lis.append(li)
            e.K = pikepdf.Array(lis)
            top.append(e)
        nums += [n, p.make_indirect(pikepdf.Array(own))]
    doc.K = pikepdf.Array(top)
    root.K = pikepdf.Array([doc])
    root.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array(nums))
    root.ParentTreeNextKey = len(pages)
    p.Root.StructTreeRoot = root
    p.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    p.Root.Lang = pikepdf.String('en-US')
    p.docinfo['/Title'] = 'Invented page'
    p.docinfo['/Producer'] = 'OCRmyPDF (invented)'
    p.save(path, deterministic_id=True)
    return path


PROSE = 'the people of the valley moved their houses to the hill after the flood'
prose = lambda y, n: [words(y + 11 * i, (40, PROSE)) for i in range(n)]
grid = lambda y, rows=ROWS, xs=XS: [
    words(y + 12 * i, *((x, t) for x, t in zip(xs, r) if t)) for i, r in enumerate(rows)
]
frame = lambda y, n, x1=325: [
    (y - 4, 36, x1),
    (y + 13, 36, x1),
    (y + 15 + 12 * n, 36, x1),
]  # above the header, below it, below the last row


def plain(path, rows=ROWS, **k):
    return pdf(
        path,
        [
            (
                prose(30, 5)
                + [words(110, (40, 'Table 3. Houses and wells'))]
                + [words(134, *zip(XS, HEAD))]
                + grid(152, rows)
                + prose(190 + 12 * len(rows), 4),
                frame(134, len(rows)),
            )
        ],
        **k,
    )


def in_form(path):
    return plain(path, form=True)


def corrected(path):
    return plain(path, spans=('Kula', '310'))


def long(path):
    return pdf(
        path,
        [
            (
                [words(30, *zip(XS, HEAD))]
                + grid(48, [(f'Well{i}', str(100 + i), str(20 + i % 9), f'{i % 7}.5') for i in range(34)]),
                frame(30, 34),
            )
        ],
    )


def levels(path, reach=True):
    """ "1990s" and "2000s" over two columns each; the printed line under each shows how far it reaches."""
    xs = (40, 150, 200, 260, 310)
    rows = [(a, b, c, b, d) for a, b, c, d in ROWS]
    lines = [
        words(120, (165, '1990s'), (275, '2000s')),
        words(134, *zip(xs, ('Town', 'Men', 'Women', 'Men', 'Women'))),
    ] + grid(152, rows, xs)
    return pdf(
        path,
        [
            (
                prose(30, 5) + lines + prose(270, 3),
                [(116, 36, 345), (130.5, 148, 226), (130.5, 258, 336), (147, 36, 345), (228, 36, 345)]
                if reach
                else [(116, 36, 345), (147, 36, 345), (228, 36, 345)],
            )
        ],
    )


def wrapped(path):
    rows = [*ROWS[:2], ('Makawao and', '', '', ''), ('upper valley', '55', '6', '1.1'), *ROWS[2:]]
    return pdf(path, [([words(134, *zip(XS, HEAD))] + grid(152, rows) + prose(290, 3), frame(134, len(rows)))])


def spanning(path):
    return pdf(
        path,
        [
            (
                [words(134, *zip(XS, HEAD))]
                + grid(152, ROWS[:3])
                + [words(188, (40, 'Puna'), (165, 'no count was made'))]
                + grid(200, ROWS[3:]),
                frame(134, 7),
            )
        ],
    )


def missing_column(path):
    return pdf(
        path, [([words(134, *zip(XS, HEAD), (345, 'Notes'))] + grid(152), frame(134, 6, 375))]
    )  # a fifth column with a name and no values


def cut_off(path):
    return pdf(
        path,
        [
            (
                [words(134, *zip(XS, HEAD))]
                + grid(152)
                + [words(231, (40, 'Puna'), (160, '12'), (230, 'few'), (300, '0.4 or so')), words(246, (40, PROSE))],
                [(130, 36, 325), (147, 36, 325)],
            )
        ],
    )


def repeated(path):
    return pdf(path, [([words(134, *zip(XS, HEAD))] + grid(152, [*ROWS[:3], HEAD, *ROWS[3:]]), frame(134, 7))])


def in_list(path):
    """The auto-tagger took the whole page for one list: text before and after the table in the same L."""
    return plain(path, tags=lambda n: [('L', list(range(17)))])


def beside_prose(path):
    """The table's paragraphs with one paragraph of prose read between them."""
    return plain(path, tags=lambda n: [('P', [i]) for i in [*range(8), 13, *range(8, 13), *range(14, 17)]])


def two_pages(path):
    half = [words(40, *zip(XS, HEAD))] + grid(58)
    return pdf(
        path,
        [
            ([words(20, (40, 'Table 3. Houses and wells'))] + half + prose(200, 3), frame(40, 6)),
            ([words(20, (40, 'Table 3. Houses and wells, continued'))] + half + prose(200, 3), frame(40, 6)),
        ],
    )


def facing(path, step=12):
    """The left page names the rows and has two lines more (section names); the right page, 3 points higher, only goes on with the columns. step: the right
    page's line height; another than the left's 12 makes it a table of its own."""
    rows = [('Men', '', '', ''), *ROWS, ('Women', '', '', ''), *ROWS]
    right = [r[1:] for r in rows if r[1]]
    ys = [12 * i for i, r in enumerate(rows) if r[1]] if step == 12 else [step * i for i in range(12)]
    left = [words(110, (40, 'Table 3. Houses and wells'))] + [words(134, *zip(XS, HEAD))] + grid(152, rows)
    return pdf(
        path,
        [
            (left, frame(134, 14)),
            (
                [words(131, *zip(XS[1:], ('1990', '2000', '2010')))]
                + [words(149 + y, *zip(XS[1:], r)) for y, r in zip(ys, right)],
                [(127, 150, 325), (144, 150, 325), (152 + ys[-1] + 12, 150, 325)],
            ),
        ],
    )


def odd(path, case):
    """One page for each thing a first reading got wrong on real scans: what stands close to a table, or how its names and headings are broken."""
    rows, head, over, xs, top, rules, extra = list(ROWS), [HEAD], [], XS, 134, None, []
    if case == 'title on the line':
        over = [words(110, (40, 'Table 3. Houses and wells')), words(122, (160, 'in summer'))]
        rules = [(130, 36, 325), (147, 36, 325), (227, 36, 325)]
    if case == 'name over two lines':
        rows[2:2] = [('Puna and', '', '', ''), ('Makena', '55', '6', '1.1')]
    if case == 'name set in':
        rows[2:2] = [('Puna', '55', '6', '1.1'), ('', '', '', '')]
        extra = [words(top + 18 + 36, (52, 'Old Quarter'))]
    if case == 'value between two':
        rows[2:2] = [('Puna', '', '', '1.1')]
        extra = [words(top + 18 + 24, (199, '58'))]
    if case == 'two values in one':
        rows[2:2] = [('Puna', '', '6-', '1.1')]
    if case == 'rows after a gap':
        rules = [(130, 36, 325), (147, 36, 325), (352, 36, 325)]
        extra = [
            words(240 + 12 * i, (40, t)) for i, t in enumerate(('Above', 'Below', 'Beside', 'Under', 'Over'))
        ] + grid(310, [('Puna', '55', '6', '1.1'), ('Makena', '31', '4', '0.8')])
    if case == 'names again':
        rows = [('Hana', '120'), ('Kula', '98'), ('Villages', 'N'), ('Lahaina', '240'), ('Paia', '77')]
        head = [('Towns', 'N')]
        rules = [(y, 36, 190) for y in (130, 147, 175, 187.5, 212)]
    if case == 'lines between words':
        rules = frame(top, 6) + [(top + 22 + 12 * i, 70, 155) for i in range(5)]
    if case == 'heading left above':
        over = [words(112, (170, 'Counted by the school'))]
        rules = [(108, 36, 325), (125, 150, 325), (147, 36, 325), (227, 36, 325)]
    if case == 'title beside':
        over = [words(122, (4, 'THE'))]
        head = [HEAD]
        extra = [words(top, (8, 'TOWNS'))]
    if case == 'title without a line':
        over = [[(220, 122, 'Exhibit'), (247, 122, '4')]]
        rules = [(147, 36, 325), (227, 36, 325)]
    if case == 'heading on two lines':
        xs = (40, 150, 200, 260, 310)
        rows = [(a, b, c, b, d) for a, b, c, d in ROWS]
        head = [('Town', 'Men', 'Women', 'Men', 'Women')]
        over = [words(108, (150, 'old')), words(120, (165, '1990s'), (275, '2000s'))]
        rules = [(104, 36, 345), (130.5, 148, 226), (130.5, 258, 336), (147, 36, 345), (228, 36, 345)]
    lines = (
        over
        + [words(top + 12 * i, *zip(xs, h)) for i, h in enumerate(head)]
        + [l for l in grid(152, rows, xs) if l]
        + extra
    )
    return pdf(
        path,
        [
            (
                prose(20, 4)
                + [words(84, (40, 'Table 3. Houses and wells'))]
                + sorted(lines, key=lambda l: l[0][1])
                + prose(380, 3),
                rules or frame(top, len(rows)),
            )
        ],
    )


def intake(path, checked=True, **sideways):
    """The record intake writes beside its result. checked: its look at the print's direction ran. sideways: what it found (pages={'1': {…}}, unclear=[1], …)."""
    sha = hashlib.sha256(open(path, 'rb').read()).hexdigest()
    ol = {'sideways_checked': True} if checked else {}
    if sideways:
        ol['sideways'] = {'pages': {}, 'unclear': [], 'upright': [], 'not_looked_at': [], **sideways}
    rec = {
        'source': {'sha256': 'a' * 64},
        'result': {'pdf': os.path.basename(path), 'sha256': sha},
        'ocr_layer_test': ol,
    }
    open(os.path.join(os.path.dirname(path), 'intake.json'), 'w').write(json.dumps(rec))
    return rec
