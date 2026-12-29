"""test_hiddenlines.py: lines of the text that the auto-tagger marked as decoration (#227): lib/hiddenlines.py and intake.hidden_lines.
Made-up tagged PDFs in the shape the auto-tagger writes (one flat list of tags, each word piece its own marked content, a running head or a
line taken for one in /Artifact pieces). No Java, no OCR, no book content.

    python -m pytest tests/test_hiddenlines.py -q
"""

import json, os, shutil, subprocess, sys

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
import pikepdf
import pdfplumber
import pytest
import intake
from lib import auditrows, hiddenlines, pagework, places, plainwhy

N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
W, H = 432, 648
CREDIT = '(Photo by the harbor office)'


def T(text, top, x=72, tag='P', new=True, size=9, tm=None):
    """One printed line. tag None: decoration; new False: it goes on in the tag of the line before."""
    return dict(text=text, top=top, x=x, tag=tag, new=new, size=size, tm=tm)


def book(path, pages, form=True, shared=False, entry=True, color=None):
    """A tagged PDF. pages: [[T, …]]. form: each page draws its text in a form of its own (shared: the first page draws it twice; entry False:
    the forms have no entry in the tag-tree index). color: the color operator of the hidden lines."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Courier, Encoding=N.WinAnsiEncoding))
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root))
    kids, nums = [], []
    for n, lines in enumerate(pages):
        page = pdf.add_blank_page(page_size=(W, H))
        page.obj.Resources = D(Font=D(F1=font))
        body, row, m = [], [], 0
        x = (
            pdf.make_stream(b'', Type=N.XObject, Subtype=N.Form, BBox=[0, 0, W, H], Resources=D(Font=D(F1=font)))
            if form
            else None
        )
        if entry:
            (page.obj if x is None else x).StructParents = n
        for l in lines:
            at = l['x']
            words = l['text'].split(' ')
            for i, w in enumerate(words):
                show = (
                    f'BT /F1 {l["size"]} Tf '
                    + (l['tm'] or '1 0 0 1')
                    + f' {at:.2f} {H - l["top"] - l["size"]} Tm ({w.replace("(", chr(92) + "(").replace(")", chr(92) + ")")}{" " if i < len(words) - 1 else ""}) Tj ET'
                )
                at += 0.6 * l['size'] * (len(w) + 1)
                if l['tag'] is None:
                    body.append(f'/Artifact BMC {color or ""} {show} EMC')
                    continue
                if i == 0 and l['new']:
                    kids.append(
                        pdf.make_indirect(D(Type=N.StructElem, S=N('/' + l['tag']), P=doc, Pg=page.obj, K=A([])))
                    )
                body.append(f'/{l["tag"]} <</MCID {m}>> BDC {show} EMC')
                row.append(kids[-1])
                kids[-1].K.append(m if x is None else D(Type=N.MCR, Pg=page.obj, Stm=x, MCID=m))
                m += 1
        data = '\n'.join(body).encode()
        if x is None:
            page.obj.Contents = pdf.make_stream(data)
        else:
            x.write(data)
            page.obj.Resources = D(XObject=D(Fm0=x))
            page.obj.Contents = pdf.make_stream(b'q /Fm0 Do Q' * (2 if shared and n == 0 else 1))
        if entry:
            nums += [n, pdf.make_indirect(A(row))]
    doc.K = A(kids)
    root.K = A([doc])
    root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.save(path)
    return path


def heard(path):
    """The tags in reading order, each as (type, its text)."""
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as pl:
        text = {}
        for n, g in enumerate(pl.pages, 1):
            for c in g.chars:
                if c.get('mcid') is not None:
                    text[n, c.get('mcs'), c['mcid']] = text.get((n, c.get('mcs'), c['mcid']), '') + c['text']
        doc = pdf.Root.StructTreeRoot.K[0]
        walked = hiddenlines._walk(pdf, doc)
        return [(str(e.S)[1:], ''.join(text[w[:3]] for w in walked if w[4] == s).strip()) for s, e in enumerate(doc.K)]


def step(tmp_path, pages, own=None, **kw):
    """intake's step on a made-up book: (its record, the file after it, the file before it)."""
    was = book(str(tmp_path / 'was.pdf'), pages, **kw)
    path = str(tmp_path / 'tagged.pdf')
    shutil.copyfile(was, path)
    return intake.hidden_lines(path, own, str(tmp_path)), path, was


BODY = [T('The boats came back late', 120), T('and the market was closed.', 131, new=False)]
CAPTION = [T('A ship at the old pier in winter', 480), T('with two boats beside it.', 491, new=False)]


@pytest.mark.parametrize('form', [True, False])
def test_a_credit_goes_on_in_the_tag_of_its_caption(tmp_path, form):
    rec, path, was = step(
        tmp_path, [BODY + CAPTION + [T(CREDIT, 502, tag=None), T('Later that year', 540)]] * 2, form=form
    )
    assert (
        [(x['page'], x['text'], x['tag'], x['joined']) for x in rec['restored']]
        == [(1, CREDIT, '/P', True), (2, CREDIT, '/P', True)]
        and not rec['left']
        and 'error' not in rec
    )
    one = [
        ('P', 'The boats came back late' + 'and the market was closed.'),
        ('P', 'A ship at the old pier in winterwith two boats beside it.' + CREDIT),
        ('P', 'Later that year'),
    ]
    assert heard(path) == one * 2 and (CREDIT not in str(heard(was)))
    cmp = intake.compare(was, path)
    assert not cmp['pixels'] and not cmp['text'] and not cmp['page_count']
    with pikepdf.open(path) as pdf:  # each number leads back to the tag that holds it, on both pages
        for n in (0, 1):
            row = pdf.Root.StructTreeRoot.ParentTree.Nums[2 * n + 1]
            tag = pdf.Root.StructTreeRoot.K[0].K[3 * n + 1]
            assert sum(e.objgen == tag.objgen for e in row) == len(tag.K) == 8 + 5 + 5
    what, why, pages, check = hiddenlines.flags(rec)[0]
    assert (what, pages, check) == (hiddenlines.BACK, [1, 2], False) and CREDIT in why


def test_a_line_that_follows_no_paragraph_becomes_one_after_the_text_above(tmp_path):
    rec, path, _ = step(tmp_path, [BODY + [T('Drawn by the pilot', 300, x=200, tag=None), T('Chapter end', 400)]])
    assert [x['joined'] for x in rec['restored']] == [False]
    assert heard(path)[1:] == [('P', 'Drawn by the pilot'), ('P', 'Chapter end')]


def test_a_line_above_all_text_is_read_first(tmp_path):
    rec, path, _ = step(tmp_path, [[T('Drawn by the pilot', 90, tag=None), *BODY]])
    assert len(rec['restored']) == 1 and heard(path)[0] == ('P', 'Drawn by the pilot') and len(heard(path)) == 2


@pytest.mark.parametrize('top', [502, 540])
def test_two_lines_of_one_credit_stay_together(tmp_path, top):
    rec, path, _ = step(
        tmp_path, [CAPTION + [T('(Photo by the harbor', top, tag=None), T('office of the island)', top + 11, tag=None)]]
    )
    assert [(x['lines'], x['joined']) for x in rec['restored']] == [(2, top == 502)] and heard(path)[-1][1].endswith(
        '(Photo by the harboroffice of the island)'
    )
    assert len(heard(path)) == (1 if top == 502 else 2)


def test_two_lines_apart_are_two_paragraphs_in_their_order(tmp_path):
    rec, path, _ = step(
        tmp_path, [BODY + [T('Drawn by the pilot', 300, tag=None), T('Printed on the island', 360, tag=None)]]
    )
    assert [t for _, t in heard(path)[1:]] == ['Drawn by the pilot', 'Printed on the island'] and not rec['left']


def test_a_hidden_line_beside_a_column_of_text_is_found(tmp_path):
    rec, path, _ = step(
        tmp_path,
        [
            [
                T('The boats came', 120),
                T('back late', 131, new=False),
                T('A ship at sea', 120, x=250),
                T('Drawn by the pilot', 131, x=250, tag=None),
            ]
        ],
    )
    assert (
        heard(path) == [('P', 'The boats cameback late'), ('P', 'A ship at seaDrawn by the pilot')]
        and rec['restored'][0]['joined']
    )


def test_a_page_of_labels_is_listed_and_left_hidden(tmp_path):
    names = [
        T(w, 150 + 40 * k, x=100 + 30 * k, tag=None) for k, w in enumerate(('North Harbor', 'Long Beach', 'Stone Hill'))
    ]
    rec, path, was = step(tmp_path, [BODY + names, BODY, BODY + names])
    assert rec['crowded'] == {'1': 3, '3': 3} and not rec['restored'] and not rec['left'] and heard(path) == heard(was)
    ((what, why, pages, check),) = hiddenlines.flags(rec)
    assert (what, pages, check) == (hiddenlines.TO_CHECK, [1, 3], True) and 'PDF 1, 3: 6 lines' in why


def test_running_heads_stay_hidden_and_are_not_listed(tmp_path):
    """In the margins, and just below them where they stand on five pages; within 4 pt, as scans are never quite straight."""
    pages = [[T('Island Seasons', 78 + n % 3, tag=None), *BODY, T(str(n + 10), 610, tag=None)] for n in range(6)]
    pages[2].append(T('Notes of a Pilot', 40, tag=None))
    rec, path, was = step(tmp_path, pages)
    assert (
        {k: rec[k] for k in ('restored', 'left', 'crowded')} == {'restored': [], 'left': [], 'crowded': {}}
        and hiddenlines.flags(rec) == []
        and heard(path) == heard(was)
    )


def test_a_line_near_the_edge_that_looks_like_no_running_head_is_listed(tmp_path):
    """The last line of a table or a caption, directly under the text; a line that stands apart is a foot."""
    pages = [[T('Island Seasons', 40 + n % 3, tag=None), *BODY] for n in range(6)]
    for n in (2, 3):
        pages[n].append(T('Boats that came back late', 579))
    pages[2].append(T('Total of all boats', 590, tag=None))
    pages[4].append(T('Printed on the island', 590, tag=None))
    pages[3] += [
        T(w, 200 + 50 * k, x=90 + 60 * k, tag=None) for k, w in enumerate(('North Harbor', 'Long Beach', 'Stone Hill'))
    ] + [T('Total of all nets', 590, tag=None)]
    rec, path, was = step(tmp_path, pages)
    assert (
        rec['left'] == [{'page': 3, 'text': 'Total of all boats', 'why': 'edge'}]
        and rec['crowded'] == {'4': 3}
        and not rec['restored']
        and heard(path) == heard(was)
    )
    assert (
        rec['to_check'] == {'lines': [{'page': 3, 'text': 'Total of all boats'}], 'many': {'4': 4}}
        and hiddenlines.WHY['edge'] in hiddenlines.flags(rec)[0][1]
    )


def test_a_title_repeated_below_the_running_head_is_listed(tmp_path):
    """The title of a figure or a table on six pages in a row, a clear space below the running head; a running head of two lines stays one."""
    rec, *_ = step(
        tmp_path,
        [[T('Island Seasons', 40, tag=None), T('Boats by harbor, continued', 85, tag=None), *BODY] for _ in range(6)],
    )
    assert (
        rec['to_check']['lines'] == [{'page': n, 'text': 'Boats by harbor, continued'} for n in range(1, 7)]
        and not rec['restored']
    )
    rec, *_ = step(
        tmp_path,
        [
            [
                T('Island Seasons', 30, tag=None),
                *([T('Boats that came late', 62, tag=None)] if n == 2 else []),
                *([T('The Harbor', 60, size=22, tag=None)] if n == 4 else []),
                *BODY,
            ]
            for n in range(6)
        ],
    )
    assert rec['to_check']['lines'] == [
        {'page': 3, 'text': 'Boats that came late'},
        {'page': 5, 'text': 'The Harbor'},
    ]  # inside the margin
    rec, *_ = step(
        tmp_path, [[T('Island Seasons', 66, tag=None), T('Boats and Harbors', 77, tag=None), *BODY] for _ in range(6)]
    )
    assert rec['to_check'] == {'lines': [], 'many': {}} and not rec['restored']


def paged(n, *more, top=40):
    """Page n + 1 of a book: its running head in 9 pt, its text, its page number (PDF 1 is printed 11)."""
    return [T('Island Seasons', top, tag=None), *more, *BODY, T(str(n + 11), 610, tag=None)]


def test_a_numbered_label_larger_than_the_running_heads_comes_back(tmp_path):
    """The auto-tagger hides "APPENDIX 1", "APPENDIX 2" … at one height as running heads with a page number. Also in the margin, and with the label's number
    equal to its page's (Chapter 1 on page 1)."""
    pages = [paged(n) for n in range(8)] + [
        [T(f'APPENDIX {k}', 68, size=16, tag=None), *BODY, T(str(18 + k), 610, tag=None)] for k in range(1, 8)
    ]
    pages += [[T('CHAPTER 26', 60, size=20, tag=None), *BODY, T('26', 610, tag=None)]]
    rec, path, was = step(tmp_path, pages)
    assert (
        [(x['page'], x['text']) for x in rec['restored']]
        == [(8 + k, f'APPENDIX {k}') for k in range(1, 8)] + [(16, 'CHAPTER 26')]
        and not rec['left']
        and not rec['crowded']
        and 'error' not in rec
    )
    assert [t for _, t in heard(path)][8:10] == ['APPENDIX 1', heard(was)[8][1]]  # read before the text of its page
    cmp = intake.compare(was, path)
    assert not cmp['pixels'] and not cmp['text'] and not cmp['page_count']


@pytest.mark.parametrize('top', [62, 85])
def test_a_numbered_label_below_the_running_head_is_listed(tmp_path, top):
    """Inside the margin and below it."""
    rec, path, was = step(
        tmp_path, [paged(n, *([T(f'TEST {n}', top, tag=None)] if n in (2, 4) else []), top=30) for n in range(7)]
    )
    assert (
        rec['left'] == [{'page': n + 1, 'text': f'TEST {n}', 'why': 'edge'} for n in (2, 4)]
        and not rec['restored']
        and heard(path) == heard(was)
    )
    assert rec['to_check'] == {'lines': [{'page': 3, 'text': 'TEST 2'}, {'page': 5, 'text': 'TEST 4'}], 'many': {}}


@pytest.mark.parametrize(
    'line',
    [
        lambda n: T(f'Island Seasons {n + 11}', 40, tag=None),
        lambda n: T(
            f'{n + 11} Chapter {n // 4 + 1}', 40, size=16, tag=None
        ),  # a page number at one end, small or large
        lambda n: T(str(n + 11), 40, size=24, tag=None),
        lambda n: T(
            f'CHAPTER {n // 4 + 1}', 40, size=16, tag=None
        ),  # a large page number; the same label on four pages
        lambda n: T(f'Island Seasons {n + 11}', 66, tag=None),
    ],
)  # below another running head
def test_real_running_heads_with_a_number_stay_hidden(tmp_path, line):
    rec, path, was = step(
        tmp_path,
        [
            [
                line(n),
                T('Notes of a Pilot', 30 if line(n)['top'] == 66 else 594, tag=None),
                *BODY,
                T(str(n + 11), 610, tag=None),
            ]
            for n in range(8)
        ],
    )
    assert (
        {k: rec[k] for k in ('restored', 'left', 'crowded')} == {'restored': [], 'left': [], 'crowded': {}}
        and rec['to_check'] == {'lines': [], 'many': {}}
        and heard(path) == heard(was)
    )


def test_labels_that_rise_with_the_pages_are_listed_when_no_page_number_tells(tmp_path):
    """Four appendices of one page each, in a book whose page numbers aren't hidden: neither given back nor passed over in silence. With such numbers on
    a quarter of the pages they are page numbers."""
    head = lambda: [T('Island Seasons', 40, tag=None), *BODY]
    label = lambda k: [T(f'APPENDIX {k}', 68, size=16, tag=None), *BODY]
    rec, path, was = step(tmp_path, [head() for _ in range(16)] + [label(k) for k in range(1, 5)])
    assert (
        rec['left'] == [{'page': 16 + k, 'text': f'APPENDIX {k}', 'why': 'edge'} for k in range(1, 5)]
        and not rec['restored']
        and len(rec['to_check']['lines']) == 4
        and heard(path) == heard(was)
    )
    rec, *_ = step(tmp_path, [head() for _ in range(6)] + [label(k) for k in range(7, 13)])
    assert not rec['left'] and not rec['restored']
    rec, *_ = step(
        tmp_path, [head() for _ in range(16)] + [x for k in (1, 2, 3) for x in (label(k), head())]
    )  # two pages each: they rise by themselves
    assert [x['text'] for x in rec['restored']] == ['APPENDIX 1', 'APPENDIX 2', 'APPENDIX 3'] and not rec['left']


def test_a_large_label_beside_its_page_number_is_a_running_head(tmp_path):
    rec, *_ = step(
        tmp_path,
        [paged(n) for n in range(6)] + [[T('CHAPTER 3', 40, size=16, tag=None), T('17', 44, x=350, tag=None), *BODY]],
    )
    assert not rec['restored'] and not rec['left']


@pytest.mark.parametrize('n', [5, 8])
def test_maps_whose_labels_share_heights_are_listed_not_taken_for_running_heads(tmp_path, n):
    a, b = (
        ('North', 'Long', 'Stone', 'East', 'Broken', 'West', 'Shallow', 'High'),
        ('Harbor', 'Beach', 'Point', 'Garden', 'Reef', 'Cape', 'River', 'Tower'),
    )
    maps = [
        [T(f'{a[k]} {b[(k + p) % 8]}', 150 + 45 * k, x=90 + 20 * k, tag=None) for k in range(8)] for p in range(n)
    ]  # no label twice
    rec, path, was = step(tmp_path, [BODY + m + [T('N', 560, x=300, tag=None)] for m in maps])
    assert (
        rec['crowded'] == {str(p + 1): 9 for p in range(n)}
        and not rec['restored']
        and not rec['left']
        and heard(path) == heard(was)
    )


def test_credits_of_one_height_are_no_running_heads(tmp_path):
    credits = [
        CREDIT,
        '(From the island museum)',
        '(Courtesy of the old mill)',
        '(Drawn by a ship pilot)',
        '(Taken from the west cape)',
    ]
    rec, path, _ = step(tmp_path, [CAPTION + [T(c, 502, tag=None)] for c in credits])
    assert (
        [(x['text'], x['joined']) for x in rec['restored']] == [(c, True) for c in credits]
        and not rec['left']
        and not rec['crowded']
    )


def test_a_line_at_the_height_of_running_heads_is_listed(tmp_path):
    """A head whose words OCR misread has no words of the others: a person looks at it."""
    pages = [[T('Island Seasons', 78, tag=None), *BODY] for _ in range(5)] + [
        [T('lsl nd S as ns oi', 79, tag=None), *BODY]
    ]
    rec, path, was = step(tmp_path, pages)
    assert (
        [(x['page'], x['why']) for x in rec['left']] == [(6, 'height')]
        and not rec['restored']
        and heard(path) == heard(was)
    )
    assert hiddenlines.WHY['height'] in hiddenlines.flags(rec)[0][1]


@pytest.mark.parametrize(
    'line, why',
    [
        (T('Island Seasons 45', 80, tag=None), 'number'),
        (T('xiv Island Seasons', 80, tag=None), 'number'),
        (T('ab', 300, tag=None), 'short'),
        (T('Sideways', 300, tag=None, tm='0 1 -1 0'), 'turned'),
    ],
)
def test_a_line_that_may_be_no_text_is_listed(tmp_path, line, why):
    rec, path, was = step(tmp_path, [BODY + [line]])
    assert [x['why'] for x in rec['left']] == [why] and not rec['restored'] and heard(path) == heard(was)
    assert hiddenlines.flags(rec)[0][0] == hiddenlines.TO_CHECK and hiddenlines.WHY[why] in hiddenlines.flags(rec)[0][1]


def test_a_single_letter_is_kept_in_the_record_only(tmp_path):
    rec, *_ = step(tmp_path, [BODY + [T('o', 300, tag=None)]])
    assert [x['why'] for x in rec['left']] == ['short'] and hiddenlines.flags(rec) == []
    assert (
        hiddenlines.flags({'left': [{'page': 1, 'text': '海', 'why': 'short'}]})[0][0] == hiddenlines.TO_CHECK
    )  # one Han character can be a word


def test_a_year_at_the_end_is_no_page_number(tmp_path):
    rec, *_ = step(tmp_path, [CAPTION + [T('(Photo by the harbor office, 1931', 502, tag=None)]])
    assert len(rec['restored']) == 1


def test_the_same_words_on_three_pages_are_listed(tmp_path):
    rec, *_ = step(tmp_path, [BODY + [T('Island Seasons', 200 + 60 * n, tag=None)] for n in range(3)])
    assert [x['why'] for x in rec['left']] == ['words'] * 3 and not rec['restored']


HEAD = [T('Island Seasons', 200, tag=None), *BODY]


def test_the_title_of_a_part_repeated_in_smaller_running_heads_comes_back(tmp_path):
    """Alone on its page, so it is read between the pages around it."""
    rec, path, was = step(tmp_path, [BODY, [T('Island Seasons', 250, tag=None, size=24)], *[HEAD] * 4])
    assert [(x['page'], x['text'], x['tag'], x['joined']) for x in rec['restored']] == [
        (2, 'Island Seasons', '/P', False)
    ] and 'error' not in rec
    assert [(x['page'], x['why']) for x in rec['left']] == [(p, 'words') for p in (3, 4, 5, 6)]
    assert [t for _, t in heard(path)][:2] == [heard(was)[0][1], 'Island Seasons'] and len(heard(path)) == 6
    cmp = intake.compare(was, path)
    assert not cmp['pixels'] and not cmp['text'] and not cmp['page_count']


@pytest.mark.parametrize('size, like', [(9, 'words'), (13, 'words'), (13.5, ''), (0, 'words')])
def test_only_much_smaller_words_are_left_out_of_the_count(size, like):
    line = lambda page, z, letters='islandseasons': {'page': page, 'letters': letters, 'numbers': [], 'size': z}
    others = [line(p, 9) for p in (2, 3)] + [line(4, 9, 'islandseasonx')]  # one more with a letter misread
    x = line(1, size)
    assert hiddenlines._like_head(x, hiddenlines._said([x, *others]), 9) == like
    x = line(1, 24)
    assert (
        hiddenlines._like_head(x, hiddenlines._said([x] + [line(p, 0) for p in (2, 3)]), 9) == 'words'
    )  # a size that isn't known


@pytest.mark.parametrize(
    'pages',
    [
        [
            [T('The boats came back late', 120)],
            None,
            [T('and the market was closed.', 120, new=False)],
        ],  # a paragraph goes on across the page
        [None, BODY],
        [BODY, None],
    ],
)  # nothing before it, nothing after it
def test_a_line_alone_on_a_page_without_a_clear_place_is_listed(tmp_path, pages):
    rec, path, was = step(tmp_path, [p or [T('Drawn by the pilot', 250, tag=None)] for p in pages])
    assert [x['why'] for x in rec['left']] == ['place'] and not rec['restored'] and heard(path) == heard(was)


def test_pages_read_in_another_order_give_no_place_between_them():
    at = lambda *pages: [(p, None, 0, None, k, 0) for k, p in enumerate(pages)]
    assert hiddenlines._between(3, at(1, 2, 4, 5)) == {'slot': 2, 'after': (2, None, 0)}
    assert hiddenlines._between(3, at(1, 4, 2, 5)) is None and hiddenlines._between(3, at(2, 1, 4)) is None


def test_lines_of_two_pages_at_one_place_are_read_in_page_order(tmp_path):
    """The first page's line stands lower than the second's."""
    rec, path, _ = step(
        tmp_path, [BODY, [T('Drawn by the pilot', 400, tag=None)], [T('Printed on the island', 200, tag=None)], BODY]
    )
    assert [t for _, t in heard(path)[1:3]] == ['Drawn by the pilot', 'Printed on the island'] and len(
        rec['restored']
    ) == 2


@pytest.mark.parametrize(
    'beside, listed',
    [
        (T('47', 82, x=350, tag=None), False),
        (T('xiv', 82, x=350, tag=None), False),
        (T('47', 300, x=350, tag=None), True),
        (T('1931', 82, x=350, tag=None), True),
        (T('47 boats', 82, x=350, tag=None), True),
    ],
)
def test_a_misread_head_beside_its_page_number_is_not_listed(tmp_path, beside, listed):
    pages = [[T('Island Seasons', 78, tag=None), *BODY] for _ in range(5)] + [
        [T('lsl nd S as ns oi', 79, tag=None), beside, *BODY]
    ]
    rec, path, was = step(tmp_path, pages)
    assert ((6, 'height') in [(x['page'], x['why']) for x in rec['left']]) == listed and heard(path) == heard(was)


def test_text_that_cannot_be_seen_stays_hidden(tmp_path):
    rec, *_ = step(tmp_path, [CAPTION + [T(CREDIT, 502, tag=None)]], color='1 1 1 rg')
    assert [x['why'] for x in rec['left']] == ['unseen']


@pytest.mark.parametrize('kw, why', [({'entry': False}, 'no entry'), ({'shared': True}, 'shared')])
def test_a_form_that_cannot_take_the_tag_is_listed(tmp_path, kw, why):
    rec, path, was = step(tmp_path, [CAPTION + [T(CREDIT, 502, tag=None)]], **kw)
    assert rec['left'] and {x['why'] for x in rec['left']} == {why} and heard(path) == heard(was)


def test_a_form_drawn_on_two_pages_is_listed(tmp_path):
    was = book(str(tmp_path / 'was.pdf'), [CAPTION + [T(CREDIT, 502, tag=None)], BODY])
    path = str(tmp_path / 'tagged.pdf')
    with pikepdf.open(was) as pdf:
        pdf.pages[1].obj.Resources = pdf.pages[0].obj.Resources
        pdf.save(path)
    rec = intake.hidden_lines(path, None, str(tmp_path))
    assert {x['why'] for x in rec['left']} == {'shared'} and not rec['restored']


def test_a_piece_with_a_drawing_or_other_text_is_left(tmp_path):
    was = book(str(tmp_path / 'was.pdf'), [CAPTION + [T(CREDIT, 502, tag=None)]])
    path = str(tmp_path / 'tagged.pdf')
    with pikepdf.open(was) as pdf:
        x = pdf.pages[0].obj.Resources.XObject.Fm0
        x.write(x.read_bytes().replace(b'/Artifact BMC', b'/Artifact BMC 10 10 5 5 re f', 1))
        pdf.save(path)
    rec = intake.hidden_lines(path, None, str(tmp_path))
    assert [x['why'] for x in rec['left']] == ['mixed'] and not rec['restored']


def test_a_tag_that_goes_on_below_the_line_or_on_the_next_page_is_not_cut(tmp_path):
    rec, *_ = step(
        tmp_path,
        [
            [
                T('The boats came back late', 120),
                T('Drawn by the pilot', 300, tag=None),
                T('and the market was closed.', 400, new=False),
            ]
        ],
    )
    assert [x['why'] for x in rec['left']] == ['place']


def test_a_piece_of_the_caption_that_goes_on_below_the_credit_is_not_cut(tmp_path):
    """The caption's last piece of marked content draws a word above the credit and one below it: the credit has no place inside a piece."""
    was = book(str(tmp_path / 'was.pdf'), [CAPTION + [T(CREDIT, 502, tag=None)]])
    path = str(tmp_path / 'tagged.pdf')
    with pikepdf.open(was) as pdf:
        x = pdf.pages[0].obj.Resources.XObject.Fm0
        data = x.read_bytes()
        more = f'BT /F1 9 Tf 1 0 0 1 72 {H - 513 - 9} Tm (Later) Tj ET EMC\n/Artifact'.encode()
        assert data.count(b'EMC\n/Artifact') == 5 and b'(it.) Tj ET EMC\n/Artifact' in data
        x.write(data.replace(b'EMC\n/Artifact', more, 1))
        pdf.save(path)
    before = heard(path)
    rec = intake.hidden_lines(path, None, str(tmp_path))
    assert [x['why'] for x in rec['left']] == ['place'] and not rec['restored'] and heard(path) == before


def test_decoration_of_the_original_stays_so(tmp_path):
    own = book(str(tmp_path / 'own.pdf'), [CAPTION + [T(CREDIT, 502, tag=None)]])
    rec, path, was = step(tmp_path, [CAPTION + [T(CREDIT, 502, tag=None)]], own=own)
    assert (
        rec['decoration_in_the_original'] == [1]
        and not rec['restored']
        and not rec['left']
        and heard(path) == heard(was)
    )


@pytest.mark.parametrize('broken', ['look', 'tags', 'crash'])
def test_a_failed_check_keeps_the_earlier_file_and_lists_the_line(tmp_path, monkeypatch, broken):
    if broken == 'look':
        monkeypatch.setattr(intake, 'compare', lambda a, b: {'page_count': None, 'pixels': [1], 'text': []})
    if broken == 'tags':
        monkeypatch.setattr(hiddenlines, 'right', lambda *a: 'the reading order of other text changed')
    if broken == 'crash':
        monkeypatch.setattr(hiddenlines, '_write', lambda *a: 1 / 0)
    rec, path, was = step(tmp_path, [CAPTION + [T(CREDIT, 502, tag=None)]])
    assert (
        not rec['restored']
        and [x['why'] for x in rec['left']] == ['check']
        and rec['error']
        and open(path, 'rb').read() == open(was, 'rb').read()
    )
    assert [f[0] for f in hiddenlines.flags(rec)] == [hiddenlines.TO_CHECK]


def test_the_check_sees_a_wrong_result(tmp_path):
    """right() on files changed by hand after the lines were put back."""
    was = book(str(tmp_path / 'was.pdf'), [BODY + CAPTION + [T(CREDIT, 502, tag=None), T('Later that year', 540)]])
    new = str(tmp_path / 'new.pdf')
    bad = str(tmp_path / 'bad.pdf')
    done = hiddenlines.restore(was, new, hiddenlines.find(was)['lines'])
    assert hiddenlines.right(was, new, done) is None

    def change(f):
        with pikepdf.open(new) as pdf:
            f(pdf.Root.StructTreeRoot.K[0].K, pdf.Root.StructTreeRoot.ParentTree.Nums[1])
            pdf.save(bad)
        return hiddenlines.right(was, bad, done)

    def swap(k, row):
        k[0], k[2] = k[2], k[0]

    def move(k, row):
        ks = list(k[1].K)
        k[1].K = A(ks[-1:] + ks[:-1])

    def end(k, row):
        ks = list(k[1].K)[-5:]
        k[1].K = A(list(k[1].K)[:-5])
        k[2].K = A(list(k[2].K) + ks)

    def index(k, row):
        row[len(row) - 1] = k[0]

    assert (
        change(swap) == 'the reading order of other text changed' and change(move) == 'a line is not read in one piece'
    )
    assert (
        change(end) == 'a line is read at another place'
        and change(index) == 'the tag-tree index does not lead to a line'
    )


def test_a_step_that_cannot_run_says_so(tmp_path):
    p = str(tmp_path / 'none.pdf')
    open(p, 'w').write('no PDF')
    rec = intake.hidden_lines(p, None, str(tmp_path))
    assert rec['error'] and [(f[0], f[3]) for f in hiddenlines.flags(rec)] == [('Hidden lines not checked', True)]


def test_heads_at_one_height_are_found_by_page_not_by_line():
    at = lambda page, h: {'page': page, 'at': h, 'foot': 700 - h}
    assert hiddenlines._at_heads([at(1, 80 + k) for k in range(5)], 'at') == set()
    assert hiddenlines._at_heads([at(n, 78 + n % 3) for n in range(5)] + [at(9, 200)], 'at') == set(range(5))


# ------------------------------------------------------------------ the row on the "Deferred" list (lib/auditrows.py HIDDEN)
def test_several_processes_find_the_same_lines_in_the_same_order(tmp_path, monkeypatch):
    path = book(
        str(tmp_path / 'long.pdf'),
        [
            BODY + [T('The Harbor Years', 60, tag=None), T(f'Drawn by pilot {n}', 300, tag=None)] * (n % 7 != 3)
            for n in range(1, 61)
        ],
    )
    monkeypatch.setenv('PAGE_PLACES', str(tmp_path / 'places'))
    monkeypatch.setattr(places, 'count', lambda cores=None: 3)
    started, popen = [], subprocess.Popen
    monkeypatch.setattr(pagework.subprocess, 'Popen', lambda *a, **k: started.append(a) or popen(*a, **k))
    monkeypatch.setenv('PAGE_HELPERS', '1')
    alone = hiddenlines.hidden(path), hiddenlines.hidden(path, [44, 3, 2])
    assert not started
    monkeypatch.setenv('PAGE_HELPERS', '3')
    assert (hiddenlines.hidden(path), hiddenlines.hidden(path, [44, 3, 2])) == alone and started
    assert (
        alone[0][1] == 60
        and [x['page'] for x in alone[0][0]] == [n for n in range(1, 61) if n % 7 != 3 for _ in '12']
        and [x['page'] for x in alone[1][0]] == [44, 44, 2, 2]
    )


def test_the_record_keeps_what_a_person_should_look_at(tmp_path):
    """Lines left hidden, by their words; a page of labels only by its number of lines; specks and single letters not at all."""
    names = [
        T(w, 150 + 40 * k, x=100 + 30 * k, tag=None) for k, w in enumerate(('North Harbor', 'Long Beach', 'Stone Hill'))
    ]
    turned = T('Sideways', 300, tag=None, tm='0 1 -1 0')
    rec, *_ = step(
        tmp_path, [BODY + names + [T('x', 400, tag=None)], BODY + [turned], BODY + [T('ab', 300, tag=None)], BODY]
    )
    assert rec['crowded'] == {'1': 4} and rec['to_check'] == {
        'lines': [{'page': 2, 'text': 'Sideways'}],
        'many': {'1': 3},
    }


def test_a_page_of_specks_is_quoted_by_the_lines_that_may_be_text():
    held = lambda *ts: {7: [{'page': 7, 'text': t} for t in ts]}
    assert hiddenlines.to_check([], held('.', '|', ',,', 'ii')) == {'lines': [], 'many': {}}
    assert hiddenlines.to_check([], held('.', '|', 'Stone Hill', 'ii')) == {
        'lines': [{'page': 7, 'text': 'Stone Hill'}],
        'many': {},
    }
    assert hiddenlines.to_check(
        [{'page': 9, 'text': 'Boats', 'why': 'unseen'}, {'page': 9, 'text': 'Nets', 'why': 'words'}], held('Stone Hill')
    ) == {'lines': [{'page': 7, 'text': 'Stone Hill'}, {'page': 9, 'text': 'Nets'}], 'many': {}}


def test_a_row_of_numbers_may_be_text_and_a_running_head_is_not():
    line = lambda t, why=None: {'page': 3, 'text': t, 'why': why}
    of = lambda *xs: [x['text'] for x in hiddenlines.to_check(xs, {})['lines']]
    assert of(line('1900 1910'), line('1960'), line('12.5 7.1', 'short'), line('7'), line('. ,')) == [
        '1900 1910',
        '12.5 7.1',
    ]
    assert of(
        line('192 Island Seasons', 'number'),
        line('848', 'number'),
        line('Island Seasons', 'height'),
        line('Island Seasons', 'words'),
    ) == ['Island Seasons']
    assert of(line('(continued)', 'words'), line("Cont'd."), line('Table 1 (continued)')) == ['Table 1 (continued)']


def test_an_older_record_is_completed_from_the_file(tmp_path):
    names = [
        T(w, 150 + 40 * k, x=100 + 30 * k, tag=None) for k, w in enumerate(('North Harbor', 'Long Beach', 'Stone Hill'))
    ]
    rec, path, _ = step(
        tmp_path,
        [[T('Island Seasons', 30, tag=None), *BODY, *names], BODY + [T('Sideways', 300, tag=None, tm='0 1 -1 0')]],
    )
    new = rec.pop('to_check')
    assert (
        hiddenlines.recorded(rec, path) == new == {'lines': [{'page': 2, 'text': 'Sideways'}], 'many': {'1': 3}}
    )  # not the running head
    assert hiddenlines.recorded({'left': [], 'crowded': {}}, str(tmp_path / 'no-file.pdf')) == {'lines': [], 'many': {}}


def reused(tmp_path, monkeypatch, pages, more=None, own=None):
    """intake.py run on a run folder with a finished intake of an older version: (exit code, its record after it, the PDF's bytes before and after)."""
    src, out = tmp_path / 'src.pdf', tmp_path / '_intake'
    out.mkdir(exist_ok=True)
    if not src.exists():
        pdf = pikepdf.new()
        [pdf.add_blank_page(page_size=(W, H)) for _ in range(own or len(pages))]
        pdf.save(src)
    p = out / 'intake.pdf'
    if not p.exists():
        book(str(p), pages)
        (out / 'intake.json').write_text(
            json.dumps(
                {
                    'status': 'done',
                    'summary': 'auto-tagged',
                    'original': {'file': 'src.pdf', 'sha256': intake.sha256(str(src))},
                    'settings': {},
                    'flags': [],
                    'steps': [],
                    'checks': {},
                    'result': {'pdf': 'intake.pdf', 'sha256': intake.sha256(str(p))},
                    **(more or {}),
                }
            ),
            encoding='utf-8',
        )
    was = p.read_bytes()
    monkeypatch.setenv('INTAKE_REUSE', '1')
    monkeypatch.setattr(sys, 'argv', ['intake.py', str(src), str(out)])
    code = intake.main()
    return code, json.loads((out / 'intake.json').read_text(encoding='utf-8')), was, p.read_bytes()


def test_an_earlier_intake_used_again_gets_its_hidden_lines_listed(tmp_path, monkeypatch):
    """It was made before intake looked for them: nothing said so. The saved AI reply fits its PDF, which stays byte for byte as it is."""
    pages = [
        paged(0),
        paged(1, T('Drawn by the pilot', 300, tag=None)),
        paged(2, T('Sideways', 300, tag=None, tm='0 1 -1 0')),
    ] + [paged(n) for n in range(3, 7)]
    code, rec, was, now = reused(tmp_path, monkeypatch, pages)
    h = rec['hidden_lines']
    assert (
        code == 0
        and was == now
        and h['restored'] == []
        and h['left']
        == [
            {'page': 2, 'text': 'Drawn by the pilot', 'why': 'reused'},
            {'page': 3, 'text': 'Sideways', 'why': 'turned'},
        ]
    )
    assert h['to_check']['lines'] == [{'page': 2, 'text': 'Drawn by the pilot'}, {'page': 3, 'text': 'Sideways'}] and [
        f['what'] for f in rec['flags']
    ] == [hiddenlines.TO_CHECK]
    assert (
        hiddenlines.WHY['reused'] in rec['flags'][0]['why']
        and rec['glance']['needs_person'] == 1
        and rec['cited_labels'] == {'2': '2', '3': '3'}
    )
    md = (tmp_path / '_intake' / 'intake.md').read_text(encoding='utf-8')
    assert 'Drawn by the pilot' in md and 'whose PDF stays as it is' in md
    monkeypatch.setattr(hiddenlines, 'find', lambda *a: 1 / 0)  # once: the next run uses the record
    assert reused(tmp_path, monkeypatch, pages)[1] == rec


def test_an_earlier_intake_that_looked_for_them_is_left_as_it_is(tmp_path, monkeypatch):
    monkeypatch.setattr(hiddenlines, 'find', lambda *a: 1 / 0)
    had = {'restored': [], 'left': [], 'crowded': {}, 'to_check': {'lines': [], 'many': {}}}
    code, rec, *_ = reused(tmp_path, monkeypatch, [BODY], more={'hidden_lines': had})
    assert code == 0 and rec['hidden_lines'] == had and rec['flags'] == []


def test_a_search_that_fails_on_an_earlier_intake_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(hiddenlines, 'find', lambda *a: 1 / 0)
    code, rec, was, now = reused(tmp_path, monkeypatch, [BODY])
    assert (
        code == 0
        and was == now
        and rec['hidden_lines']['error'].startswith('ZeroDivisionError')
        and [f['what'] for f in rec['flags']] == ['Hidden lines not checked']
    )


@pytest.mark.parametrize('own, asked', [(None, True), (1, False)])
def test_the_original_is_asked_only_when_its_pages_are_the_same(tmp_path, monkeypatch, own, asked):
    """Split spreads: page 5 of the original is another page."""
    seen = []
    real = hiddenlines.find
    monkeypatch.setattr(hiddenlines, 'find', lambda p, s=None: seen.append(s) or real(p, s))
    reused(tmp_path, monkeypatch, [BODY, BODY], own=own)
    assert [bool(s) for s in seen] == [asked]


def test_intakes_own_note_leaves_out_what_the_row_names(tmp_path):
    rec = {
        'left': [{'page': 2, 'text': 'Sideways', 'why': 'turned'}, {'page': 5, 'text': 'ab', 'why': 'short'}],
        'crowded': {'1': 3, '8': 4},
        'to_check': {'lines': [{'page': 2, 'text': 'Sideways'}], 'many': {'1': 3}},
    }
    other = {'what': 'Something else', 'why': 'kept', 'pages': [1], 'check': False}
    mine = [{'what': w, 'why': y, 'pages': p, 'check': c} for w, y, p, c in hiddenlines.flags(rec)]
    got = hiddenlines.notes([other, *mine], rec)
    assert got[0] == other and all('Sideways' not in x['why'] for x in got)
    assert sorted(p for x in got[1:] for p in x['pages']) == [5, 8]
    assert hiddenlines.notes([other, *mine], {**rec, 'to_check': {'lines': [], 'many': {}}}) == [other, *mine]


def test_the_words_of_the_row():
    say = lambda lines=(), many=None: plainwhy.hidden_lines(
        {'lines': [{'page': p, 'text': t} for p, t in lines], 'many': many or {}}
    )
    assert say() == ''
    assert say([(12, 'Part One')]) == (
        'It doesn\'t look like a running head or a page number, so it may be part of the text: "Part One" on PDF 12. '
        'Compare it with its page. If it belongs to the text, it requires a tag.'
    )
    two = say([(12, 'Part One'), (14, 'part  one'), (20, 'Drawn by the pilot')])  # equal lines joined
    assert '"Part One" on PDF 12 and 14; "Drawn by the pilot" on PDF 20.' in two and two.endswith(
        'Compare each with its page. A line that belongs to the text requires a tag.'
    )
    six = say([(p, f'Line {"abcdef"[p]}') for p in range(6)])
    assert '"Line d"' in six and '"Line e"' not in six and '2 more are listed in "Details".' in six
    many = say(many={'208': 24})
    assert (
        many.endswith(
            'PDF 208: 24 lines that may belong to a map, a diagram or a table. A map or a diagram requires a figure tag with alt text that covers these '
            'words. The lines of a table require tags.'
        )
        and 'Compare' not in many
    )
    assert '3 on PDF 1, 4 on PDF 2, 5 on PDF 3 and 6 on PDF 4. 1 more page is listed in "Details".' in say(
        many={str(p): p + 2 for p in range(1, 6)}
    )
    row = {'src': f'check:{auditrows.HIDDEN}', 'kind': 'check', 'text': 'x'}
    for note in (two, many):
        assert plainwhy.advised({**row, 'note': note}) == note  # what to do stands in it once
    assert plainwhy.to_do(row)


def test_the_row_names_every_line_and_page():
    f = lambda tc: [
        x
        for x in auditrows.findings({}, {}, {}, lambda ps: ', '.join(f'PDF {p}' for p in ps), None, tc)
        if x['name'] == auditrows.HIDDEN
    ]
    assert f(None) == f({'lines': [], 'many': {}}) == []
    (r,) = f(
        {
            'lines': [{'page': p, 'text': t} for p, t in ((12, 'Part One'), (14, 'Part One'), (20, 'Boats'))],
            'many': {'8': 9, '3': 21},
        }
    )
    assert r['detail'] == '5 pages' and [ps for _, ps in r['lines']] == [[12, 14], [20], [3], [8]]
    assert r['lines'][0][0] == '"Part One": PDF 12, PDF 14' and r['lines'][2][0].startswith(
        'PDF 3: 21 lines that may belong to a map'
    )
