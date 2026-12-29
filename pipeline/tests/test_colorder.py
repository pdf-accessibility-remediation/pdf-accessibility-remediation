"""test_colorder.py: the reading order of scanned pages printed in columns (#227, checklist 6.2 and 6.4): lib/colorder.py and
intake.column_order. Made-up tagged PDFs in the shape OCR and the auto-tagger write (each page one form with the page image and
invisible text, the tags one flat list), and a stand-in for the auto-tagger: no Java, no OCR, no book content.

    python -m pytest tests/test_colorder.py -q
"""

import hashlib, json, os, shutil, subprocess, sys, zlib

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
import pikepdf
import pytest
import intake
from lib import colorder

W, H = 612, 792
WORDS = (
    'harbor road island season water market teacher letter garden boat winter stone river paper evening village'.split()
)


def words(name, n):
    """n characters of made-up text that starts with the block's name."""
    out, k = name, sum(map(ord, name))
    while len(out) < n:
        k = k * 7 + 3
        out += ' ' + WORDS[k % len(WORDS)]
    return out[:n]


def B(name, x0, top, x1, bottom, S='P', text=None):
    """One block: a tag of type S. text None: filled with made-up lines; '' : a picture, no text."""
    return dict(name=name, S=S, box=(x0, top, x1, bottom), text=text)


def book(path, pages, orders=None, scan=True, artifact=False, runs_on=()):
    """A tagged PDF. pages: [[B, …]]; orders: {page: [names in tag order]} (default as listed). scan: each page's form also
    draws the page image; artifact: the page draws its form inside /Artifact (as the auto-tagger writes some books). runs_on:
    names of blocks whose tag holds the block of the same name on the next page too."""
    N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
    pdf = pikepdf.new()
    font = pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Courier, Encoding=N.WinAnsiEncoding))
    img = pdf.make_stream(
        zlib.compress(bytes([250]) * 100),
        Type=N.XObject,
        Subtype=N.Image,
        Width=10,
        Height=10,
        ColorSpace=N.DeviceGray,
        BitsPerComponent=8,
        Filter=N.FlateDecode,
    )
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root))
    kids, nums, open_ = [], [], {}
    for n, blocks in enumerate(pages, 1):
        page = pdf.add_blank_page(page_size=(W, H))
        body, els, rows = [], {}, []
        if scan:
            body.append(f'q {W} 0 0 {H} 0 0 cm /Im0 Do Q')
        form = pdf.make_stream(
            b'',
            Type=N.XObject,
            Subtype=N.Form,
            BBox=[0, 0, W, H],
            StructParents=n - 1,
            Resources=D(Font=D(F1=font), XObject=D(Im0=img)),
        )
        for m, b in enumerate(blocks):
            x0, top, x1, bottom = b['box']
            if b['text'] == '':
                draw = f'q {x1 - x0} 0 0 {bottom - top} {x0} {H - bottom} cm /Im0 Do Q'
            else:
                wide = int((x1 - x0) // 4.8)
                lines = (
                    b['text'].split('\n')
                    if b['text']
                    else [words(f'{b["name"]}{k}', wide) for k in range(max(1, int((bottom - top) // 10)))]
                )
                draw = (
                    'BT 3 Tr /F1 8 Tf '
                    + ' '.join(f'1 0 0 1 {x0} {H - top - 8 - 10 * k} Tm ({t}) Tj' for k, t in enumerate(lines))
                    + ' ET'
                )
            body.append(f'/{b["S"]} <</MCID {m}>> BDC {draw} EMC')
            mcr = D(Type=N.MCR, Pg=page.obj, Stm=form, MCID=m)
            if b['name'] in open_:
                e = open_.pop(b['name'])
                e.K.append(mcr)
            else:
                e = els[b['name']] = pdf.make_indirect(
                    D(Type=N.StructElem, S=N('/' + b['S']), P=doc, Pg=page.obj, K=A([mcr]))
                )
                if b['name'] in runs_on:
                    open_[b['name']] = e
            rows.append(e)
        form.write('\n'.join(body).encode())
        page.obj.Resources = D(XObject=D(Fm0=form))
        page.obj.Contents = pdf.make_stream(b'/Artifact BMC /Fm0 Do EMC' if artifact else b'q /Fm0 Do Q')
        kids += [els[x] for x in (orders or {}).get(n) or [b['name'] for b in blocks] if x in els]
        nums += [n - 1, A(rows)]
    doc.K = A(kids)
    root.K = A([doc])
    root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.save(path)
    return path


# a page in two columns, read across them (the order the tagger gives a scanned page), and the same page read down them
COLS = [
    B('LA', 50, 100, 290, 250),
    B('RA', 310, 100, 550, 310),
    B('LB', 50, 262, 290, 420),
    B('RB', 310, 322, 550, 480),
    B('LC', 50, 432, 290, 700),
    B('RC', 310, 492, 550, 700),
]
DOWN = ['LA', 'LB', 'LC', 'RA', 'RB', 'RC']
ONE = [B('OA', 60, 100, 550, 250), B('OB', 60, 262, 550, 420), B('OC', 60, 432, 550, 700)]


def types(path):
    with pikepdf.open(path) as pdf:
        return [str(k.S) for k in pdf.Root.StructTreeRoot.K[0].K]


def names(path, n=1):
    """The page's tags in tree order, each by the first letters of its text, a picture by its type."""
    return [t.text[:2] if t.n else t.type for t in colorder.look(path, [n])[n].tags]


def both(tmp_path, page, down, first=None, **kw):
    """transfer() on a one-page book: (what it returns, the written file)."""
    a = book(str(tmp_path / 'a.pdf'), [page], {1: first} if first else None, **kw)
    b = book(str(tmp_path / 'b.pdf'), [page], {1: down}, scan=False, **kw)
    out = str(tmp_path / 'out.pdf')
    return colorder.transfer(a, out, colorder.look(a, [1]), colorder.look(b, [1]), [1]), out


def test_a_page_read_across_takes_the_order_of_the_second_reading_and_nothing_else_changes(tmp_path):
    r, out = both(tmp_path, COLS, DOWN)
    assert r == {'moved': [1], 'left': {}, 'ok': True} and names(out) == DOWN
    a = str(tmp_path / 'a.pdf')
    cmp = intake.compare(a, out)
    assert not cmp['pixels'] and not cmp['text'] and not cmp['page_count'] and sorted(types(a)) == sorted(types(out))
    with pikepdf.open(a) as x, pikepdf.open(out) as y:  # the same content, and the index leads to the same tags
        assert x.pages[0].Resources.XObject.Fm0.read_bytes() == y.pages[0].Resources.XObject.Fm0.read_bytes()
        row = y.Root.StructTreeRoot.ParentTree.Nums[1]
        assert [int(e.K[0].MCID) for e in row] == list(range(len(COLS)))


def test_candidates_are_the_column_pages_only(tmp_path):
    """Read across: a candidate. Read down its columns, or in one column: not one. Sideways: listed, when the book has columns."""
    a = book(str(tmp_path / 'a.pdf'), [COLS, COLS, ONE], {2: DOWN})
    looks = colorder.look(a, [1, 2, 3])
    assert colorder.candidates(looks) == ([1], {})
    looks[3].turned = True
    assert colorder.candidates(looks) == ([1], {3: 'turned'})
    assert colorder.candidates({3: looks[3]}) == ([], {})  # a book with no page in columns lists nothing


def test_the_first_reading_keeps_its_tag_types(tmp_path):
    a = book(str(tmp_path / 'a.pdf'), [[dict(b, S='H2') if b['name'] == 'LB' else b for b in COLS]])
    b = book(
        str(tmp_path / 'b.pdf'),
        [[dict(b, S='H4') if b['name'] in ('LB', 'RB') else b for b in COLS]],
        {1: DOWN},
        scan=False,
    )
    out = str(tmp_path / 'out.pdf')
    assert colorder.transfer(a, out, colorder.look(a, [1]), colorder.look(b, [1]), [1])['moved'] == [1]
    assert names(out) == DOWN and types(out) == ['/P', '/H2', '/P', '/P', '/P', '/P']


def test_a_figure_goes_where_the_second_reading_has_it_never_by_its_number(tmp_path):
    """A figure between two paragraphs of the left column, its caption after it. By its number among the page's tags it would
    stay fourth, before the right column's text, and its caption would land away from it."""
    page = [
        B('LA', 50, 100, 290, 250),
        B('RA', 310, 100, 550, 380),
        B('FG', 60, 262, 280, 430, 'Figure', ''),
        B('RB', 310, 392, 550, 700),
        B('CP', 50, 440, 290, 470, 'Caption'),
        B('LC', 50, 482, 290, 700),
    ]
    r, out = both(tmp_path, page, ['LA', 'FG', 'CP', 'LC', 'RA', 'RB'])
    assert r['moved'] == [1] and names(out) == ['LA', 'Figure', 'CP', 'LC', 'RA', 'RB']


def test_the_page_image_stays_first_and_an_empty_tag_stays_behind_its_neighbour(tmp_path):
    a = book(str(tmp_path / 'a.pdf'), [[B('PG', 0, 0, W, H, 'Figure', '')] + COLS])
    b = book(str(tmp_path / 'b.pdf'), [COLS], {1: DOWN}, scan=False)
    with pikepdf.open(a, allow_overwriting_input=True) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        form = pdf.pages[0].Resources.XObject.Fm0
        ks = list(doc.K)
        form.write(form.read_bytes() + b'\n/P <</MCID 7>> BDC EMC')
        e = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name.Note,
                P=doc,
                Pg=pdf.pages[0].obj,
                K=pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=pdf.pages[0].obj, Stm=form, MCID=7)]),
            )
        )
        pdf.Root.StructTreeRoot.ParentTree.Nums[1].append(e)
        doc.K = pikepdf.Array(ks[:4] + [e] + ks[4:])
        pdf.save(a)  # behind LB
    out = str(tmp_path / 'out.pdf')
    r = colorder.transfer(a, out, colorder.look(a, [1]), colorder.look(b, [1]), [1])
    assert r == {'moved': [1], 'left': {}, 'ok': True} and names(out) == [
        'Figure',
        'LA',
        'LB',
        'Note',
        'LC',
        'RA',
        'RB',
        'RC',
    ]


def test_a_page_is_left_alone_when_its_tags_do_not_match_one_to_one(tmp_path):
    a = book(str(tmp_path / 'a.pdf'), [COLS])
    first = colorder.look(a, [1])
    out = str(tmp_path / 'out.pdf')

    def left(page, down=None):
        b = book(str(tmp_path / 'b.pdf'), [page], {1: down or [x['name'] for x in page]}, scan=False)
        r = colorder.transfer(a, out, first, colorder.look(b, [1]), [1])
        assert not r['moved'] and not os.path.exists(out)
        return r['left']

    assert left(COLS[:-1]) == {1: 'tags differ'}  # one tag fewer
    assert left([dict(b, box=(50, 300, 290, 458)) if b['name'] == 'LB' else b for b in COLS], DOWN) == {
        1: 'tags differ'
    }  # one elsewhere
    twice = COLS + [B('XX', 60, 720, 200, 730, text='See note'), B('XY', 60, 720.5, 200, 730, text='See note')]
    a2 = book(str(tmp_path / 'a2.pdf'), [twice])
    b2 = book(str(tmp_path / 'b2.pdf'), [twice], {1: DOWN + ['XX', 'XY']}, scan=False)
    assert colorder.transfer(a2, out, colorder.look(a2, [1]), colorder.look(b2, [1]), [1])['left'] == {1: 'alike'}


def test_an_order_that_is_no_better_is_not_taken(tmp_path):
    r, out = both(tmp_path, COLS, ['RA', 'LA', 'RB', 'LB', 'RC', 'LC'])
    assert r['moved'] == [] and r['left'] == {1: 'not better'} and not os.path.exists(out)


def test_an_order_still_partly_read_across_is_taken_and_the_page_listed(tmp_path):
    page = [
        B('LA', 50, 100, 290, 240),
        B('RA', 310, 100, 550, 340),
        B('LB', 50, 295, 290, 420),
        B('RB', 310, 352, 550, 480),
        *COLS[4:],
    ]
    r, out = both(tmp_path, page, ['LA', 'RA', 'LB', 'LC', 'RB', 'RC'])
    assert r['moved'] == [1] and r['left'] == {1: 'still'} and names(out) == ['LA', 'RA', 'LB', 'LC', 'RB', 'RC']


# the same two columns with a blank line at one height in both, where the second reading cuts the page: left, right, left, right
CUT = [
    B('LA', 50, 100, 290, 250),
    B('RA', 310, 100, 550, 210),
    B('LB', 50, 262, 290, 400),
    B('RB', 310, 222, 550, 400),
    B('LC', 50, 424, 290, 560),
    B('RC', 310, 424, 550, 510),
    B('LD', 50, 572, 290, 700),
    B('RD', 310, 522, 550, 700),
]
PARTS = ['LA', 'LB', 'RA', 'RB', 'LC', 'LD', 'RC', 'RD']


def test_columns_cut_at_a_blank_line_they_share_are_put_together(tmp_path):
    _, out = both(tmp_path, CUT, PARTS)
    assert names(out) == ['LA', 'LB', 'LC', 'LD', 'RA', 'RB', 'RC', 'RD']


def test_a_running_head_over_the_right_column_stays_first(tmp_path):
    head = B('HH', 330, 60, 550, 70, text='HH harbor road and island season water market')
    _, out = both(tmp_path, [head] + CUT, ['HH'] + PARTS)
    assert names(out) == ['HH', 'LA', 'LB', 'LC', 'LD', 'RA', 'RB', 'RC', 'RD']


JOINED = ['LA', 'LB', 'LC', 'LD', 'RA', 'RB', 'RC', 'RD']
HEADS = [B('HH', 50, 60, 250, 70, text='HH harbor road and island'), B('GG', 500, 60, 550, 70, text='GG 25')]
EDGES = {
    'page number at the left': ([], [B('FO', 50, 720, 70, 730, text='FO 24')]),
    'page number in the middle': ([], [B('FO', 290, 720, 310, 730, text='FO 24')]),
    'page number at the right': ([], [B('FO', 520, 720, 550, 730, text='FO 24')]),
    'note at the left': ([], [B('FO', 50, 715, 200, 725, text='FO 1. See the first map.')]),
    'table title at the left, its table below': (
        [],
        [
            B('TT', 50, 725, 280, 735, text='TT Table 6.4 Harbors and roads of the island'),
            B('TB', 50, 745, 550, 760, text='TB ' + 'PROS CONS ' * 9),
        ],
    ),
    'running head and page number': (HEADS, []),
    'page number alone at the top right': (HEADS[1:], []),
    'both edges': (HEADS, [B('FO', 50, 720, 70, 730, text='FO 24')]),
}


@pytest.mark.parametrize('edge', list(EDGES))
def test_a_line_at_the_edge_of_the_page_keeps_its_place(tmp_path, edge):
    """A single line above or below the text of both columns goes with neither: it isn't read between them."""
    over, under = EDGES[edge]
    names_ = lambda bs: [b['name'] for b in bs]
    _, out = both(tmp_path, over + CUT + under, names_(over) + PARTS + names_(under))
    assert names(out) == names_(over) + JOINED + names_(under)


@pytest.mark.parametrize('edge', ['a heading over each column', 'a last line close under its column'])
def test_a_line_of_a_column_goes_with_its_column(tmp_path, edge):
    if edge == 'a heading over each column':
        lines = [B('LH', 50, 78, 150, 88, text='LH Harbors'), B('RH', 310, 78, 410, 88, text='RH Roads')]
        _, out = both(tmp_path, lines + CUT, ['LH', 'RH'] + PARTS)
        want = ['LH'] + JOINED[:4] + ['RH'] + JOINED[4:]
    else:
        _, out = both(tmp_path, CUT + [B('LE', 50, 693, 150, 703, text='LE the end.')], PARTS + ['LE'])
        want = JOINED[:4] + ['LE'] + JOINED[4:]
    assert names(out) == want


@pytest.mark.parametrize('how', ['a heading over the gap', 'pictures', 'a new part'])
def test_the_parts_of_a_page_stay_as_the_second_reading_has_them(tmp_path, how):
    """A centered heading over the gap, pictures with a caption under each, and a new part of the page below an empty strip: the parts are
    read one after the other."""
    if how == 'a heading over the gap':
        page = CUT[:4] + [B('HH', 260, 408, 340, 418, 'H2', text='HH season')] + CUT[4:]
        down = PARTS[:4] + ['HH'] + PARTS[4:]
    elif how == 'pictures':
        pic = lambda name, x, y: [
            B(name + 'pic', x, y, x + 240, y + 170, 'Figure', text=''),
            B(name, x, y + 180, x + 240, y + 240),
        ]
        la, ra, lc, rc = pic('LA', 50, 100), pic('RA', 310, 100), pic('LC', 50, 380), pic('RC', 310, 380)
        page = ra + la + rc + lc
        down = [b['name'] for b in la + ra + lc + rc]
    else:
        page = CUT[:4] + [dict(b, box=(b['box'][0], b['box'][1] + 40, b['box'][2], b['box'][3] + 40)) for b in CUT[4:]]
        down = PARTS
    r, out = both(tmp_path, page, down)
    assert r['moved'] == [1] and names(out) == names(str(tmp_path / 'b.pdf'))


def test_a_printed_table_without_table_tags_is_not_read_column_by_column(tmp_path):
    """Two columns of prose over a table of three columns, tagged as paragraphs, one per cell: read row by row now. The second
    reading takes each of the table's columns whole."""
    prose = [
        B('LA', 50, 60, 290, 170),
        B('RA', 310, 60, 550, 220),
        B('LB', 50, 182, 290, 300),
        B('RB', 310, 232, 550, 300),
    ]
    cells = [
        B(f'{c}{k}', x, 340 + 24 * k, x + 90, 350 + 24 * k, text=f'{c}{k} {WORDS[k]} {k * 37}')
        for k in range(12)
        for c, x in (('C', 60), ('D', 250), ('E', 430))
    ]
    down = ['LA', 'LB'] + [f'C{k}' for k in range(12)] + ['RA', 'RB'] + [f'{c}{k}' for c in 'DE' for k in range(12)]
    r, _ = both(tmp_path, prose + cells, down)
    assert r['moved'] == [] and r['left'] == {1: 'table'}


def test_a_glossary_whose_lines_stand_side_by_side_is_no_table(tmp_path):
    """One-line entries in two columns, each beside one of the other column: in alphabetical order down the columns, so they are read
    down them. A table with a column of names in alphabetical order beside figures is as sorted either way: it stays."""
    A = 'abcdefghijklmnopqrstuvwxyz'
    row = lambda x, k, t: B(t[:2], x, 100 + 22 * k, x + 226, 110 + 22 * k, text=words(t, 47).replace(' ', '-'))
    left = [row(50, k, f'{A[k // 2]}{A[k % 26]}') for k in range(24)]
    right = [row(320, k, f'{A[13 + k // 2]}{A[k % 26]}') for k in range(24)]
    page = [b for pair in zip(left, right) for b in pair]
    down = [b['name'] for b in left + right]
    (tmp_path / 'g').mkdir()
    r, out = both(tmp_path / 'g', page, down)
    assert r['moved'] == [1] and names(out) == down
    figures = [row(320, k, f'{k:02}') for k in range(24)]
    page = [b for pair in zip(left, figures) for b in pair]
    down = [b['name'] for b in left + figures]
    (tmp_path / 't').mkdir()
    r, _ = both(tmp_path / 't', page, down)
    look = lambda f: colorder.look(str(tmp_path / 't' / f), [1])[1]
    assert r['moved'] == [] and colorder.decide(look('a.pdf'), look('b.pdf')) == (None, 'table')


FIG = 'Figure 3 The old harbor'
GO_ON = ['AL', 'BL', 'Fi', 'CL', 'AR', 'BR', 'CR']


def picture(name='Fi', text=FIG, right=(212, 440)):
    """A page in two columns: a picture (no tag) under BL leaves a wide gap in the left column, which goes on with the picture's
    caption. right: where the right column's second block stands."""
    return [
        B('AL', 50, 100, 290, 200),
        B('AR', 310, 100, 550, 200),
        B('BL', 50, 212, 290, 300),
        B('BR', 310, right[0], 550, right[1]),
        B(name, 50, 440, 290, 452, text=text),
        B('CL', 50, 470, 290, 600),
        B('CR', 310, 452, 550, 600),
    ]


def test_a_column_goes_on_under_a_picture_when_text_of_the_other_stands_beside_it(tmp_path):
    r, out = both(tmp_path, picture(), ['AL', 'BL', 'AR', 'BR', 'Fi', 'CL', 'CR'])
    assert r['moved'] == [1] and names(out) == GO_ON


@pytest.mark.parametrize(
    'how',
    [
        'no text beside',
        'a heading over the page',
        'no caption',
        'a word that only starts like one',
        'no text under the caption',
    ],
)
def test_two_stories_one_above_the_other_stay_apart(tmp_path, how):
    """The lower story opens with a picture, so its caption stands under a wide gap: nothing beside the gap says the column goes on.
    The same without a caption under the gap, or without text under the caption."""
    page = {
        'no text beside': picture(right=(212, 300)),
        'a heading over the page': picture(right=(212, 300)),
        'no caption': picture('Ha', 'Harbor road and the old boats'),
        'a word that only starts like one': picture('Ma', 'Mapleton and the old boats'),
        'no text under the caption': picture(text='\n'.join([FIG] + [words('boats', 48)] * 4)),
    }[how]
    if how == 'a heading over the page':
        page.insert(4, B('HH', 50, 400, 550, 412))
    if how == 'no text under the caption':
        page = [b for b in page if b['name'] != 'CL']
    left = [b['name'] for b in page if b['name'] not in ('AR', 'BR', 'CR')]
    down = ['AL', 'BL', 'AR', 'BR'] + left[2:] + ['CR']  # as the copy gives it: the upper story, then the lower one
    _, out = both(tmp_path, page, down)
    assert names(out) == down


def test_text_over_the_right_column_beside_a_picture_belongs_to_that_column(tmp_path):
    """The left column opens with a picture, so the copy starts with the text beside it: the right column's own. A one-line running
    head over the right column still comes first, and so does everything when the left column opens with text."""
    rest = [
        B('Fi', 50, 240, 290, 252, text=FIG),
        B('LA', 50, 270, 290, 400),
        B('RA', 310, 270, 550, 400),
        B('LB', 50, 412, 290, 600),
        B('RB', 310, 412, 550, 600),
    ]

    def read(folder, page, down):
        (tmp_path / folder).mkdir()
        return names(both(tmp_path / folder, page, down)[1])

    assert read('a', [B('IN', 310, 100, 550, 260)] + rest, ['IN', 'Fi', 'LA', 'RA', 'LB', 'RB']) == [
        'Fi',
        'LA',
        'LB',
        'IN',
        'RA',
        'RB',
    ]
    assert read('b', [B('IN', 310, 100, 550, 110)] + rest, ['IN', 'Fi', 'LA', 'RA', 'LB', 'RB']) == [
        'IN',
        'Fi',
        'LA',
        'LB',
        'RA',
        'RB',
    ]
    two = [B('IN', 310, 100, 550, 110), B('IM', 310, 120, 550, 130)]
    assert read('two', two + rest, ['IN', 'IM', 'Fi', 'LA', 'RA', 'LB', 'RB']) == [
        'IN',
        'IM',
        'Fi',
        'LA',
        'LB',
        'RA',
        'RB',
    ]
    text = [B('Ha', 50, 240, 290, 252, text='Harbor road and the old boats')] + rest[1:]
    assert read('c', [B('IN', 310, 100, 550, 230)] + text, ['IN', 'Ha', 'LA', 'RA', 'LB', 'RB']) == [
        'IN',
        'Ha',
        'LA',
        'LB',
        'RA',
        'RB',
    ]


def test_a_caption_is_a_word_and_a_number():
    for t in ('Figure3Theoldharbor', 'Fig.12', 'FIGURE4', 'Figurel.Theold', 'MapIVHarbors', 'PlateIHarbor', 'Photo:3'):
        assert colorder.PICTURE.match(t), t
    for t in (
        'Mapletonisatown',
        'Mapsofthe',
        'Chartingthe',
        'CHARTING',
        'Tablelandsof',
        'Plateaus',
        'Illustrationsof',
        'Harbor3',
    ):
        assert not colorder.PICTURE.match(t), t


def test_a_running_head_taken_in_by_a_column_does_not_make_it_as_wide_as_the_page(tmp_path):
    """The tag of the left column's first block also holds the running head, which stands over both columns."""
    a = book(str(tmp_path / 'a.pdf'), [[B('RH', 50, 60, 550, 70)] + COLS])
    b = book(str(tmp_path / 'b.pdf'), [[B('RH', 50, 60, 550, 70)] + COLS], {1: ['RH'] + DOWN}, scan=False)
    for path in (a, b):
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            doc = pdf.Root.StructTreeRoot.K[0]
            ks = list(doc.K)
            head, first = ks[0], ks[1]
            first.K = pikepdf.Array([*head.K, *first.K])
            doc.K = pikepdf.Array(ks[1:])
            pdf.Root.StructTreeRoot.ParentTree.Nums[1][0] = first
            pdf.save(path)
    look = colorder.look(a, [1])
    out = str(tmp_path / 'out.pdf')
    assert look[1].tags[0].box[1] > 90 and look[1].tags[0].box[2] < 300
    r = colorder.transfer(a, out, look, colorder.look(b, [1]), [1])
    assert r['moved'] == [1] and names(out) == ['RH'] + DOWN[1:]


def test_a_first_line_close_to_the_text_below_it_is_no_running_head():
    c = lambda top, bottom: {'text': 'a', 'top': top, 'bottom': bottom, 'x0': 50, 'x1': 60}
    assert colorder._head([c(60, 70), c(80, 90), c(92, 102)]) == 70 and colorder._head([c(60, 70), c(74, 84)]) is None
    assert colorder._head([c(60, 70)]) is None and colorder._head([]) is None
    assert colorder._below([c(60, 70)], 70) == [c(60, 70)]  # a tag that is only the running head keeps its place


def test_a_glossary_with_second_lines_set_in_is_no_table(tmp_path):
    """Each entry's second line is a tag of its own, set in from the first, and starts with any word."""
    A = 'abcdefghijklmnopqrstuvwxyz'
    row = lambda x, y, t: B(t[:2], x, y, x + 220, y + 10, text=words(t, 45).replace(' ', '-'))

    def column(x, first):
        return [
            row(x + 12 * (k % 2), 100 + 22 * k, f'{A[(first + k // 4) if k % 2 == 0 else (k * 11 + first) % 26]}{A[k]}')
            for k in range(24)
        ]

    left, right = column(50, 0), column(320, 13)
    page = [b for pair in zip(left, right) for b in pair]
    down = [b['name'] for b in left + right]
    r, out = both(tmp_path, page, down)
    assert r == {'moved': [1], 'left': {}, 'ok': True} and names(out) == down


def test_a_letter_drawn_twice_can_be_told_apart_and_two_like_words_cannot(tmp_path):
    """The same tag in exactly the same place twice: which is which changes nothing. A little apart, the page is left alone."""
    twice = (
        lambda dx: COLS[:2]
        + [B('LB', 50, 262, 290, 272, text='A'), B('LX', 50 + dx, 262, 290 + dx, 272, text='A')]
        + [dict(COLS[2], name='LC', box=(50, 284, 290, 420))]
        + COLS[3:4]
        + [dict(COLS[4], name='LD')]
        + COLS[5:]
    )
    down = ['LA', 'LB', 'LX', 'LC', 'LD', 'RA', 'RB', 'RC']
    (tmp_path / 's').mkdir()
    r, out = both(tmp_path / 's', twice(0), down)
    assert r['moved'] == [1] and names(out) == ['LA', 'A', 'A', 'LC', 'LD', 'RA', 'RB', 'RC']
    (tmp_path / 'd').mkdir()
    r, _ = both(tmp_path / 'd', twice(1), down)
    assert r['moved'] == [] and list(r['left'].values()) == ['alike']


def test_a_tag_that_runs_over_from_another_page_never_moves(tmp_path):
    two = [
        COLS[:-1] + [B('RC', 310, 492, 550, 700)],
        [B('RC', 50, 100, 290, 200)]
        + [dict(b, box=(b['box'][0], b['box'][1] + 110, b['box'][2], min(b['box'][3] + 110, 740))) for b in COLS[:-1]],
    ]
    down = {1: DOWN, 2: ['LA', 'LB', 'LC', 'RA', 'RB']}
    a = book(str(tmp_path / 'a.pdf'), two, runs_on=('RC',))
    b = book(str(tmp_path / 'b.pdf'), two, down, scan=False, runs_on=('RC',))
    out = str(tmp_path / 'out.pdf')
    r = colorder.transfer(a, out, colorder.look(a, [1, 2]), colorder.look(b, [1, 2]), [1, 2])
    assert (
        r['moved'] == [1, 2] and r['ok'] and names(out, 1) == DOWN and names(out, 2)[0] == 'RC'
    )  # it was last on its page, and stays there
    # standing between the left column's paragraphs it can't leave its place, so the page can't be put right
    page = [
        COLS[0],
        B('RC', 310, 100, 550, 310),
        *COLS[2:5:2],
    ]
    over = [page, [B('RC', 60, 100, 550, 200)]]
    a = book(str(tmp_path / 'c.pdf'), over, {1: ['RC', 'LA', 'LB', 'LC']}, runs_on=('RC',))
    b = book(str(tmp_path / 'd.pdf'), over, {1: ['LA', 'LB', 'LC', 'RC']}, scan=False, runs_on=('RC',))
    r = colorder.transfer(a, str(tmp_path / 'o2.pdf'), colorder.look(a, [1]), colorder.look(b, [1]), [1])
    assert r['moved'] == [] and r['left'] == {1: 'runs over'}


def test_a_form_the_tagger_wrapped_in_an_artifact_is_read_after_unwrap(tmp_path):
    b = book(str(tmp_path / 'b.pdf'), [COLS], {1: DOWN}, scan=False, artifact=True)
    colorder.unwrap(b)
    assert names(b) == DOWN
    with pikepdf.open(b) as pdf:
        assert b'/Artifact' not in pdf.pages[0].Contents.read_bytes()


# ------------------------------------------------------------------ intake: the copy without page images, and the whole step
def test_the_copy_leaves_out_page_images_only(tmp_path):
    page = COLS[:4] + [B('FG', 60, 440, 280, 690, 'Figure', '')]
    a = book(str(tmp_path / 'a.pdf'), [page, page, page])
    copy = str(tmp_path / 'copy.pdf')
    before = open(a, 'rb').read()
    assert intake.without_page_scans(a, copy, [1, 2]) == [1, 2] and open(a, 'rb').read() == before
    with pikepdf.open(copy) as pdf:
        assert [p.Resources.XObject.Fm0.read_bytes().count(b'/Im0 Do') for p in pdf.pages] == [
            1,
            1,
            2,
        ]  # the picture stays; page 3 wasn't asked for
        assert b'/Figure' in pdf.pages[0].Resources.XObject.Fm0.read_bytes()
    assert not intake.compare(a, copy)['text']


def test_a_page_image_drawn_on_the_page_itself_is_left_out_too(tmp_path):
    a = book(str(tmp_path / 'a.pdf'), [COLS], scan=False)
    with pikepdf.open(a, allow_overwriting_input=True) as pdf:
        pg = pdf.pages[0]
        pg.obj.Resources.XObject.Im0 = pg.obj.Resources.XObject.Fm0.Resources.XObject.Im0
        pg.obj.Contents = pdf.make_stream(f'q {W} 0 0 {H} 0 0 cm /Im0 Do Q q /Fm0 Do Q'.encode())
        pdf.save(a)
    copy = str(tmp_path / 'copy.pdf')
    assert intake.without_page_scans(a, copy, [1]) == [1]
    with pikepdf.open(copy) as pdf:
        assert b'Im0' not in pdf.pages[0].Contents.read_bytes() and b'/Fm0 Do' in pdf.pages[0].Contents.read_bytes()


def step(tmp_path, pages, down, autotag=None, scan=True):
    """column_order on a made-up book, the auto-tagger replaced by one that reads the columns down (`down`)."""
    a = book(str(tmp_path / 'a.pdf'), pages, scan=scan)
    calls = []

    def tagger(src, out_dir):
        calls.append(src)
        return book(os.path.join(out_dir, 'columns_tagged.pdf'), pages, down, scan=False), {
            'seconds': 1.0,
            'slot': 0,
            'waited_for_slot_seconds': 0,
            'error': None,
        }

    path = str(tmp_path / 't.pdf')
    shutil.copy(a, path)
    return intake.column_order(path, a, list(range(1, len(pages) + 1)), str(tmp_path), autotag or tagger), path, calls


def test_the_step_orders_the_column_pages_and_records_it(tmp_path):
    co, path, calls = step(tmp_path, [ONE, COLS, COLS], {2: DOWN, 3: DOWN})
    assert (
        co['candidates'] == [2, 3]
        and co['moved'] == [2, 3]
        and co['left'] == {}
        and 'error' not in co
        and len(calls) == 1
    )
    assert (
        co['check']
        == {'pixels_differ': [], 'text_differs': [], 'page_count': co['check']['page_count'], 'same_tags': True}
        and not co['check']['page_count']
    )
    assert (
        co['autotag'] == {'seconds': 1.0, 'slot': 0, 'waited_for_slot_seconds': 0, 'error': None}
        and co['page_images_left_out'] == 3
        and co['seconds'] >= 0
    )
    assert names(path, 2) == names(path, 3) == DOWN and names(path, 1) == ['OA', 'OB', 'OC']
    ((what, why, pages, check),) = intake.column_flags(co)
    assert what == 'Column pages put in order' and pages == [2, 3] and not check


def test_a_book_without_column_pages_is_never_tagged_twice(tmp_path):
    co, path, calls = step(tmp_path, [ONE, ONE], {})
    assert calls == [] and co['candidates'] == [] and 'autotag' not in co and intake.column_flags(co) == []


@pytest.mark.parametrize('how', ['error', 'raises', 'no file'])
def test_a_second_tagging_that_fails_keeps_the_order_and_lists_the_pages(tmp_path, how):
    def tagger(src, out_dir):
        if how == 'raises':
            raise OSError('no Java')
        return os.path.join(out_dir, 'missing.pdf'), {
            'seconds': 2.0,
            'error': 'out of memory' if how == 'error' else None,
        }

    co, path, _ = step(tmp_path, [COLS], {}, autotag=tagger)
    assert (
        co['moved'] == []
        and co['left'] == {'1': 'failed'}
        and co['error']
        and open(path, 'rb').read() == open(str(tmp_path / 'a.pdf'), 'rb').read()
    )
    ((what, why, pages, check),) = intake.column_flags(co)
    assert (
        what == 'Column pages to check'
        and check
        and pages == [1]
        and 'PDF 1: the second reading could not be made' in why
    )


def test_a_page_whose_image_cannot_be_taken_out_is_listed(tmp_path):
    co, path, calls = step(tmp_path, [COLS], {1: DOWN}, scan=False)
    assert calls == [] and co['moved'] == [] and co['left'] == {'1': 'no scan'}


def test_an_order_that_fails_its_check_is_not_used(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, 'compare', lambda a, b: {'pixels': [], 'text': [1], 'page_count': None})
    co, path, _ = step(tmp_path, [COLS], {1: DOWN})
    assert co['moved'] == [] and co['left'] == {'1': 'check'} and names(path) == [b['name'] for b in COLS]
    assert 'did not pass its own check' in intake.column_flags(co)[0][1]


def test_a_look_that_fails_is_said_once(tmp_path, monkeypatch):
    def broken(*a):
        raise ValueError('bad file')

    monkeypatch.setattr(colorder, 'look', broken)
    co, path, _ = step(tmp_path, [COLS], {1: DOWN})
    assert (
        co['error'].startswith('ValueError')
        and co['moved'] == []
        and [f[0] for f in intake.column_flags(co)] == ['Column pages not checked']
    )


def test_pages_found_in_order_later_are_no_longer_listed_to_be_checked():
    co = {'moved': [3, 9], 'left': {'5': 'not better', '6': 'alike', '7': 'table', '8': 'turned', '9': 'still'}}
    assert [f[2] for f in colorder.flags(co)] == [[3, 9], [5, 6, 7, 8, 9]]
    done, later, check = colorder.flags(
        co, [3, 5, 7, 8, 9]
    )  # a table without table tags and turned text stay with a person
    assert done == colorder.flags(co)[0]
    assert later[0] == 'Column pages put right later' and later[2:] == ([5, 9], False)
    assert (
        check[0] == 'Column pages to check'
        and check[2:] == ([6, 7, 8], True)
        and 'PDF 5' not in check[1]
        and 'in full' not in check[1]
    )
    assert [f[0] for f in colorder.flags({'moved': [], 'left': {'5': 'failed'}, 'error': 'x'}, [5])] == [
        'Column pages put right later'
    ]


def test_the_reports_intake_notes_drop_the_pages_found_in_order():
    co = {'moved': [3], 'left': {'5': 'not better', '6': 'alike'}}
    was = [{'what': 'Text layer', 'why': 'x', 'check': False}] + [
        {'what': w, 'why': y, 'pages': p, 'check': c} for w, y, p, c in colorder.flags(co)
    ]
    names = lambda fine: [(f['what'], f.get('pages')) for f in colorder.notes({'flags': was, 'column_order': co}, fine)]
    assert names([5]) == [
        ('Text layer', None),
        ('Column pages put in order', [3]),
        ('Column pages put right later', [5]),
        ('Column pages to check', [6]),
    ]
    assert names([5, 6])[-1] == ('Column pages put right later', [5, 6])
    for fine in (None, [], [3]):
        assert colorder.notes({'flags': was, 'column_order': co}, fine) == was  # None: a run made before that check
    assert colorder.notes({'flags': was}, [5]) == was and colorder.notes({}, [5]) == []


def test_the_digest_says_which_pages_were_put_in_order():
    co = {'moved': [3, 4, 5, 9], 'left': {'7': 'alike', '9': 'still'}}
    d = colorder.for_digest(co, [3, 4, 7, 9])  # 9 was put in order and is still partly read across: to check
    assert (
        d['columns_put_in_order'] == {'in_order': [[3, 4]], 'to_check': [[5, 5], [7, 7], [9, 9]]}
        and 'not confirmed' in d['columns_put_in_order_format']
    )
    assert colorder.for_digest({'moved': [3], 'left': {}}, [3])['columns_put_in_order'] == {'in_order': [[3, 3]]}
    assert (
        colorder.for_digest(None, [3])
        == colorder.for_digest({}, [3])
        == colorder.for_digest({'moved': [], 'left': {'7': 'alike'}}, [7])
        == {}
    )


def test_the_digest_shows_a_page_in_columns_as_it_is_read(tmp_path):
    """The first line and the front matter of a page in columns are one column's, and the record beside the file is used only when it is this file's."""
    (tmp_path / '_intake').mkdir()
    src = book(str(tmp_path / '_intake' / 'intake.pdf'), [COLS, COLS, ONE], {1: DOWN})

    def digest(sha):
        (tmp_path / '_intake' / 'intake.json').write_text(
            json.dumps({'status': 'done', 'result': {'sha256': sha}, 'column_order': {'moved': [1, 2], 'left': {}}})
        )
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(tmp_path / 'audit')],
            cwd=PIPE,
            env=dict(os.environ, VERAPDF='off'),
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr[-3000:]
        return json.loads((tmp_path / 'audit' / 'digest.json').read_text())

    d = digest(hashlib.sha256(open(src, 'rb').read()).hexdigest())
    first = {n: words('LA0', 50) for n in (1, 2)}
    assert d['page_map'][:2] == [f'{n}|{n}|{first[n].strip()}' for n in (1, 2)]
    texts = [x['text'].split(' / ') for x in d['front_matter']]
    assert [t[:2] for t in texts[0][:16]] == ['LA'] * 15 + ['LB'] and texts[2][0].startswith('OA0')
    assert d['columns_put_in_order'] == {'in_order': [[1, 1]], 'to_check': [[2, 2]]}
    assert 'columns_put_in_order' not in digest('0' * 64)


def test_a_contents_page_in_columns_is_found_from_its_whole_lines(tmp_path):
    """Six of its ten printed lines end with a page number. Cut into columns, only six of sixteen would."""
    entries = lambda a, n: '\n'.join(words(f'{a} title {k}', 45) for k in range(n))
    page = [
        B('CA', 50, 100, 290, 150, text=entries('First', 5)),
        B('CB', 50, 150, 290, 200, text=entries('Second', 5)),
        B('CC', 310, 100, 550, 160, text='\n'.join(f'by a teacher of the village {k}' for k in range(12, 72, 10))),
    ]
    src = book(
        str(tmp_path / 'a.pdf'), [[B('CT', 50, 100, 290, 110, text='Contents'), B('CD', 50, 130, 290, 150)], page, ONE]
    )
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(tmp_path / 'audit')],
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-3000:]
    front = json.loads((tmp_path / 'audit' / 'digest.json').read_text())['front_matter']
    assert [x['page'] for x in front if x.get('why') == 'contents page'] == [1, 2]


def test_a_page_with_a_long_note_is_not_said_to_be_in_order(tmp_path):
    """The order check leaves notes out, so it can't judge a page that is a third notes: in the digest and in the check on the result."""
    cols = [*COLS[:4], B('LC', 50, 432, 290, 560), B('RC', 310, 492, 550, 560)]
    note = B('N', 50, 575, 550, 780, S='Note')
    (tmp_path / '_intake').mkdir()
    src, R, A = (
        book(str(tmp_path / '_intake' / 'intake.pdf'), [cols + [note], cols], {1: DOWN + ['N'], 2: DOWN}),
        tmp_path / 'run',
        tmp_path / 'audit',
    )
    R.mkdir()
    (tmp_path / '_intake' / 'intake.json').write_text(
        json.dumps(
            {
                'status': 'done',
                'result': {'sha256': hashlib.sha256(open(src, 'rb').read()).hexdigest()},
                'column_order': {'moved': [1, 2], 'left': {}},
            }
        )
    )
    (R / 'workorder.json').write_text('{"source": {"file": "intake.pdf"}}')
    for args in (
        ('audit.py', src, A),
        ('apply.py', src, R / 'workorder.json', R / 'intake.pdf'),
        ('verify.py', src, R / 'intake.pdf'),
    ):
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, args[0]), *map(str, args[1:])],
            cwd=PIPE,
            env=dict(os.environ, VERAPDF='off'),
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr[-3000:]
    assert json.loads((A / 'digest.json').read_text())['columns_put_in_order'] == {
        'in_order': [[2, 2]],
        'to_check': [[1, 1]],
    }
    ro = json.loads((R / 'intake.pdf.verify.json').read_text())['wcag']['reading_order']
    assert (ro['in_order'], ro['in_doubt']) == ([2], [1])


def test_intake_md_names_the_pages_and_the_time(tmp_path):
    rec = {
        'status': 'done',
        'pages': 9,
        'kinds': {},
        'flags': [],
        'steps': [],
        'checks': {},
        'input': 'x.pdf',
        'plan': {},
        'column_order': {'moved': [3, 4, 5], 'left': {'7': 'table'}, 'seconds': 98.4, 'autotag': {'seconds': 29.7}},
    }
    row = intake.column_row(rec['column_order'], {})
    assert row == (
        'Scanned pages in columns',
        'put in column order: PDF 3–5; to check: PDF 7 (98 seconds, 30 of them for the second auto-tagging)',
    )
    assert (
        intake.column_row({'moved': [], 'left': {}, 'seconds': 2.2}, {})[1]
        == 'none had to be put in column order (2 seconds)'
    )


def test_the_report_names_the_pages_read_across_their_columns(tmp_path):
    """The check on the result: the original's list (fulltext.json), the result's (verify), review.md and the overview."""
    src, R, A = book(str(tmp_path / 'book.pdf'), [COLS, COLS, ONE], {2: DOWN}), tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    (R / 'workorder.json').write_text('{"source": {"file": "book.pdf"}}')
    for args in (
        ('audit.py', src, A),
        ('apply.py', src, R / 'workorder.json', R / 'book.pdf'),
        ('verify.py', src, R / 'book.pdf'),
        ('report.py', R, A, '--keep'),
    ):
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, args[0]), *map(str, args[1:])],
            cwd=PIPE,
            env=dict(os.environ, VERAPDF='off'),
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr[-3000:]
    found = [{'page': 1, 'blocks': 2}]
    assert json.loads((A / 'fulltext.json').read_text())['read_across'] == found
    ro = json.loads((R / 'book.pdf.verify.json').read_text())['wcag']['reading_order']
    assert ro['read_across'] == found and ro['flagged'] == [] and (ro['in_order'], ro['in_doubt']) == ([2], [1])
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert '| Reading order: no page in columns is read across them (1.3.2) | **CHECK** | 1 of 3 pages flagged |' in md
    assert '- 1.3.2 the text is read across the columns on 1 page: ' in md and 'first column first: PDF 1' in md
    (i,) = [
        i
        for i in json.loads((R / 'record.json').read_text())['glance']['issues']
        if i['text'].startswith('Text read across')
    ]
    assert (i['text'], i['pages'], i['topic']) == ('Text read across the columns (1 page)', [1], 'Reading Order')
    assert json.loads((R / 'book.pdf.verify.json').read_text())['structure_rules']['column_order'] == {
        'in_order': [2],
        'in_doubt': [1],
    }
    co = {
        'moved': [],
        'left': {'1': 'alike', '2': 'not better'},
    }  # intake left both pages: only page 1 is still to check
    (R / '_intake').mkdir()
    (R / '_intake' / 'intake.json').write_text(
        json.dumps(
            {
                'status': 'done',
                'pages': 3,
                'original': {'pages': 3},
                'tools': {},
                'column_order': co,
                'flags': [{'what': w, 'why': y, 'pages': p, 'check': c} for w, y, p, c in colorder.flags(co)],
            }
        )
    )
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'report.py'), str(R), str(A), '--keep'],
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-3000:]
    note = {
        l.split('**')[1]: l
        for l in (R / 'review.md').read_text(encoding='utf-8').splitlines()
        if l.startswith('- **Column pages')
    }
    assert note['Column pages to check'].endswith('(PDF 1)') and note['Column pages put right later'].endswith(
        '(PDF 2)'
    )
