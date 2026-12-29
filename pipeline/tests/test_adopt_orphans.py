"""Text that no tag owns (op_adopt_orphans, #227 B1.4): where it is read. A place in the middle of a page is taken only when the page
confirms it; any other text is read last on its page, as before."""

import json, os, subprocess, sys
import pikepdf, pytest
from pikepdf import Array, Dictionary, Name

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import orphans

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LONG = 'A HEADING ACROSS BOTH COLUMNS OF THE PAGE, FULL WIDTH AND LONG ENOUGH TO REACH.'


def make(path, rows, order=None, note=False, size=11):
    """One page, rows drawn in turn: (text, x, y from the top, tag). Tag None: no tag owns it; 'Art': an artifact; 'Pic': a tagged picture (a
    filled box, no text); 'Nil': a tagged mark that draws nothing; 'Form': a tagged paragraph drawn in a form; 'FormPic': a tagged picture in one. order: the rows in tag order (else as drawn). note: each 'Note' row
    is a number in a note of its own, in its Lbl. A row number as a tag: more text of that row's tag."""
    p = pikepdf.new()
    p.add_blank_page(page_size=(612, 792))
    pg = p.pages[0]
    f = p.make_indirect(
        Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding)
    )
    pg.obj.Resources = Dictionary(Font=Dictionary(F1=f), XObject=Dictionary())
    st = p.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    doc = p.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, P=st))
    s, top, own = '', {}, []
    el = lambda tag, par, k: p.make_indirect(Dictionary(Type=Name.StructElem, S=Name('/' + tag), P=par, Pg=pg.obj, K=k))
    for i, (t, x, y, tag) in enumerate(rows):
        show = f'BT /F1 {size} Tf {x} {792 - y} Td ({t}) Tj ET'
        e = None
        if tag == 'Art':
            s += f'/Artifact <</Type /Pagination>> BDC {show} EMC\n'
            own.append(None)
            continue
        box = f'{x} {792 - y} 80 40 re f'
        if tag in ('Form', 'FormPic'):
            fm = p.make_stream(f'/P <</MCID 0>> BDC {show if tag == "Form" else box} EMC'.encode())
            fm.Type = Name.XObject
            fm.Subtype = Name.Form
            fm.BBox = Array([0, 0, 612, 792])
            fm.Resources = Dictionary(Font=Dictionary(F1=f))
            fm.StructParents = 1
            pg.obj.Resources.XObject[f'/Fm{i}'] = fm
            s += f'/Fm{i} Do\n'
            top[i] = el(
                'P' if tag == 'Form' else 'Figure', doc, Array([Dictionary(Type=Name.MCR, Pg=pg.obj, Stm=fm, MCID=0)])
            )
            form_el = top[i]
            own.append(None)
            continue
        s += f'/P <</MCID {i}>> BDC {box if tag == "Pic" else "" if tag == "Nil" else show} EMC\n'
        if tag == 'Note' and note:
            top[i] = n = el('Note', doc, None)
            e = el('Lbl', n, i)
            n.K = Array([e])
            n.ID = pikepdf.String(f'n{i}')
        elif isinstance(tag, int):
            e = top[tag]
            e.K = Array([*(e.K if isinstance(e.K, Array) else [e.K]), i])  # more of that row's tag
        elif tag:
            top[i] = e = el({'Pic': 'Figure', 'Nil': 'P'}.get(tag, tag), doc, i)
        if tag == 'Pic':
            e.Alt = pikepdf.String('A picture')
        own.append(e)
    doc.K = Array([top[i] for i in (order or sorted(top))])
    pg.obj.Contents = p.make_stream(s.encode())
    pg.obj.StructParents = 0
    nums = [0, p.make_indirect(Array(own))] + (
        [1, p.make_indirect(Array([form_el]))] if any(r[3] in ('Form', 'FormPic') for r in rows) else []
    )
    st.K = Array([doc])
    st.ParentTree = p.make_indirect(Dictionary(Nums=Array(nums)))
    st.ParentTreeNextKey = 2
    p.Root.StructTreeRoot = st
    p.Root.MarkInfo = Dictionary(Marked=True)
    p.Root.Lang = 'en-US'
    p.save(path)


def read(tmp_path, rows, times=1, **kw):
    """(the rows' texts in the order the result reads them, a Note's in brackets; apply.py's record of the page)."""
    src, out = str(tmp_path / 'a.pdf'), str(tmp_path / 'out.pdf')
    make(src, rows, **kw)
    (tmp_path / 'wo.json').write_text(json.dumps({'adopt_orphans': [{'pages': [1, 1], 'label': 'notes'}] * times}))
    r = subprocess.run(
        [sys.executable, 'apply.py', src, str(tmp_path / 'wo.json'), out, '--role=original'],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout[-300:] + r.stderr[-900:]
    log = json.load(open(out + '.log.json'))
    assert not log['failed']
    pdf = pikepdf.open(out)
    got = []

    def walk(e, into):
        k = e.get('/K')
        k = list(k) if isinstance(k, Array) else [] if k is None else [k]
        if str(e.S) == '/Note':
            into.append([])
            into = into[-1]
        for x in k:
            if not isinstance(x, Dictionary):
                into.append(rows[int(x)][0])
            elif '/S' in x:
                walk(x, into)
            elif '/Stm' in x:
                into.append(next(t for t, *_, g in rows if g in ('Form', 'FormPic')))
            else:
                into.append(rows[int(x.MCID)][0])

    root = pdf.Root.StructTreeRoot.K
    walk(root[0] if isinstance(root, Array) else root, got)
    return got, (log.get('adopted') or [None])[0]


# (rows, the rows' order in the tags or None, the rows in the order they must be read, texts whose place isn't clear)
LAST = {  # today's place, last on the page, is kept: the page doesn't confirm the one the drawing order suggests
    'two columns': (
        [
            ('Left one runs here.', 60, 100, 'P'),
            ('ORPHAN LOWER RIGHT.', 320, 140, None),
            ('Right upper comes first.', 320, 100, 'P'),
        ],
        None,
        [0, 2, 1],
    ),
    'two columns, one line, 12 points apart': (
        [
            ('Left column runs on to here.', 60, 100, 'P'),
            ('ORPHAN RIGHT.', 209, 100, None),
            ('Left goes on.', 60, 114, 'P'),
        ],
        None,
        [0, 2, 1],
    ),
    'both columns, line by line': (
        [
            ('Left one.', 60, 100, 'P'),
            ('THE ORPHAN IN THE LEFT COLUMN GOES HERE.', 60, 114, None),
            ('ORPHAN RIGHT.', 336, 114, None),
            ('Right one.', 336, 100, 'P'),
        ],
        None,
        [0, 3, 1, 2],
    ),
    'both columns, the right one tagged higher up': (
        [
            ('Right one.', 336, 80, 'P'),
            ('Left one.', 60, 100, 'P'),
            ('THE ORPHAN IN THE LEFT COLUMN GOES HERE.', 60, 114, None),
            ('ORPHAN RIGHT.', 336, 114, None),
        ],
        [1, 0],
        [1, 0, 2, 3],
    ),
    'a line missing inside a paragraph': (
        [
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN LINE TWO.', 60, 114, None),
            ('The third line.', 60, 128, 0),
        ],
        None,
        [0, 2, 1],
    ),
    'a sidebar drawn last': (
        [
            ('Body one runs along here.', 60, 100, 'P'),
            ('Body two runs along here.', 60, 140, 'P'),
            ('Body three.', 60, 180, 'P'),
            ('SIDE ORPHAN.', 400, 100, None),
        ],
        None,
        [0, 1, 2, 3],
    ),
    'a footnote drawn first': (
        [('NOTE ORPHAN AT THE FOOT.', 60, 700, None), ('Body one.', 60, 100, 'P'), ('Body two.', 60, 140, 'P')],
        None,
        [1, 2, 0],
    ),
    'tagged text between': (
        [
            ('Body two in the middle.', 60, 140, 'P'),
            ('Body one on top.', 60, 100, 'P'),
            ('ORPHAN AT THE END.', 60, 180, None),
        ],
        [1, 0],
        [1, 0, 2],
    ),
    'a number that opens the next text': (
        [('Item one text.', 60, 100, 'P'), ('2.', 60, 140, None), ('Item two text.', 74, 140, 'P')],
        None,
        [0, 2, 1],
    ),
    'a heading over two columns': (
        [
            (LONG, 60, 100, 'H1'),
            ('RIGHT ORPHAN.', 320, 130, None),
            ('Left column text.', 60, 130, 'P'),
            ('Left column goes on.', 60, 150, 'P'),
        ],
        None,
        [0, 2, 3, 1],
    ),
    'a heading, then a sidebar': (
        [
            (LONG, 60, 100, 'H1'),
            ('SIDEBAR ORPHAN.', 420, 140, None),
            ('Body text.', 60, 130, 'P'),
            ('Body goes on.', 60, 145, 'P'),
        ],
        None,
        [0, 2, 3, 1],
    ),
    'a running head above': (
        [('Running Head', 60, 40, 'Art'), ('ORPHAN UNDER THE HEAD.', 60, 100, None), ('Body one.', 60, 140, 'P')],
        None,
        [2, 1],
    ),
    'a tagged running head in the margin': (
        [
            ('Body one.', 60, 100, 'P'),
            ('The Running Head', 60, 40, 'P'),
            ('ORPHAN UNDER BODY ONE.', 60, 114, None),
            ('Body two.', 60, 128, 'P'),
        ],
        [1, 0, 3],
        [1, 0, 3, 2],
    ),
    'a caption after its picture': (
        [
            ('Body one runs along here.', 60, 100, 'P'),
            ('PICTURE', 60, 160, 'Pic'),
            ('ORPHAN CAPTION.', 60, 175, None),
            ('Body two.', 60, 220, 'P'),
        ],
        None,
        [0, 1, 3, 2],
    ),
    'a caption, its picture drawn first': (
        [
            ('PICTURE', 60, 160, 'Pic'),
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN CAPTION.', 60, 175, None),
            ('Body two.', 60, 220, 'P'),
        ],
        [1, 0, 3],
        [1, 0, 3, 2],
    ),
    'a caption, its picture drawn last': (
        [
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN CAPTION.', 60, 175, None),
            ('Body two.', 60, 220, 'P'),
            ('PICTURE', 60, 160, 'Pic'),
        ],
        [0, 3, 2],
        [0, 3, 2, 1],
    ),
    'a caption close under a picture that reaches into its line': (
        [
            ('PICTURE', 60, 142, 'Pic'),
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN CAPTION.', 60, 149, None),
            ('Body two.', 60, 220, 'P'),
        ],
        [1, 0, 3],
        [1, 0, 3, 2],
    ),
    'a picture beside the text': (
        [
            ('PICTURE', 330, 150, 'Pic'),
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN UNDER IT.', 60, 120, None),
            ('Body two.', 60, 220, 'P'),
        ],
        [1, 0, 3],
        [1, 0, 3, 2],
    ),
    'a picture above the text, read later': (
        [
            ('PICTURE', 60, 80, 'Pic'),
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN UNDER IT.', 60, 114, None),
            ('Body two.', 60, 220, 'P'),
        ],
        [1, 0, 3],
        [1, 0, 3, 2],
    ),
    'a tagged mark that draws nothing': (
        [
            ('EMPTY', 0, 0, 'Nil'),
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN UNDER IT.', 60, 114, None),
            ('Body two.', 60, 220, 'P'),
        ],
        [1, 0, 3],
        [1, 0, 3, 2],
    ),
    'a picture marked in a form': (
        [
            ('Body one runs along here.', 60, 100, 'P'),
            ('PICTURE', 60, 160, 'FormPic'),
            ('ORPHAN CAPTION.', 60, 175, None),
            ('Body two.', 60, 220, 'P'),
        ],
        None,
        [0, 1, 3, 2],
    ),
    'tagged text in a form': (
        [
            ('Body one runs along here.', 60, 100, 'P'),
            ('ORPHAN UNDER IT.', 60, 114, None),
            ('Body in a form.', 60, 128, 'Form'),
        ],
        None,
        [0, 2, 1],
    ),
}


@pytest.mark.parametrize('case', LAST)
def test_a_text_whose_place_is_not_clear_is_read_last_on_its_page(tmp_path, case):
    rows, order, want = LAST[case]
    got, rec = read(tmp_path, rows, order=order)
    assert got == [rows[i][0] for i in want] and rec['unclear'] == rec['paragraphs'], (got, rec)


def test_columns_in_large_type_are_still_columns(tmp_path):
    """12 points between the columns, 14 point type: under one type size, and still a column's distance."""
    rows = [
        ('Left column runs on to here.', 60, 100, 'P'),
        ('ORPHAN RIGHT.', 246.3, 100, None),
        ('Left goes on.', 60, 118, 'P'),
    ]
    assert read(tmp_path, rows, size=14)[0] == [rows[i][0] for i in (0, 2, 1)]


NOTES = [
    ('Body one runs along.', 60, 100, 'P'),
    ('1.', 60, 600, 'Note'),
    ('FIRST NOTE TEXT.', 74, 600, None),
    ('2.', 60, 640, 'Note'),
    ('SECOND NOTE TEXT.', 74, 640, None),
]


def test_each_footnotes_text_is_read_after_its_number(tmp_path):
    """fishers: "1." "2." and then both texts, inside note 2."""
    got, rec = read(tmp_path, NOTES, note=True)
    assert got == ['Body one runs along.', ['1.', 'FIRST NOTE TEXT.'], ['2.', 'SECOND NOTE TEXT.']]
    assert rec == {'page': 1, 'label': 'notes', 'runs': 2, 'paragraphs': 2, 'first': 'FIRST NOTE TEXT.'}


def test_a_footnote_of_two_paragraphs_keeps_both(tmp_path):
    rows = NOTES[:3] + [('SECOND PARAGRAPH OF NOTE ONE, WHICH RUNS ON TO THE MARGIN.', 74, 612, None)] + NOTES[3:]
    got, rec = read(tmp_path, rows, note=True)
    assert (
        got == ['Body one runs along.', ['1.', 'FIRST NOTE TEXT.', rows[3][0]], ['2.', 'SECOND NOTE TEXT.']]
        and rec['paragraphs'] == 3
        and 'unclear' not in rec
    )


@pytest.mark.parametrize('pic', [('PICTURE', 60, 200, 'Pic'), ('PICTURE', 330, 200, 'Pic'), ('EMPTY', 0, 0, 'Nil')])
def test_a_footnotes_text_stays_at_its_number_wherever_a_picture_is(tmp_path, pic):
    """A picture higher up that is read after the notes, or a tagged mark that draws nothing: the number still says whose text it is."""
    got, rec = read(tmp_path, [pic, *NOTES], order=[1, 2, 4, 0], note=True)
    assert (
        got == ['Body one runs along.', ['1.', 'FIRST NOTE TEXT.'], ['2.', 'SECOND NOTE TEXT.'], pic[0]]
        and 'unclear' not in rec
    )


def test_a_caption_above_its_picture_and_a_text_far_from_any(tmp_path):
    """The caption is printed under the paragraph and before the picture, and so it is read; a picture further down, or a tagged space, is in nobody's way."""
    rows = [
        ('PICTURE', 60, 200, 'Pic'),
        ('Body one runs along here.', 60, 100, 'P'),
        ('ORPHAN CAPTION.', 60, 120, None),
        (' ', 400, 110, 'P'),
        ('Body two.', 60, 240, 'P'),
    ]
    got, rec = read(tmp_path, rows, order=[1, 0, 3, 4])
    assert got == [rows[i][0] for i in (1, 2, 0, 3, 4)] and 'unclear' not in rec


def test_a_text_right_under_a_paragraph_is_read_after_it(tmp_path):
    rows = [
        ('Body one runs along.', 60, 100, 'P'),
        ('ORPHAN DIRECTLY UNDER.', 60, 120, None),
        ('Body two runs along.', 60, 160, 'P'),
    ]
    assert read(tmp_path, rows)[0] == [r[0] for r in rows]


def test_each_column_keeps_its_own_text(tmp_path):
    rows = [
        ('Left one.', 60, 100, 'P'),
        ('ORPHAN LEFT.', 60, 114, None),
        ('Right one.', 320, 100, 'P'),
        ('ORPHAN RIGHT.', 320, 114, None),
    ]
    got, rec = read(tmp_path, rows)
    assert got == [r[0] for r in rows] and 'unclear' not in rec


def test_after_a_jump_on_the_page_nothing_more_joins_the_place(tmp_path):
    """Four untagged texts after one tagged run: the first follows it; the other three stand in another column, so all three are read last (the
    third and fourth too: a trial put them back after the tagged run)."""
    rows = [
        ('Body one.', 60, 100, 'P'),
        ('ORPHAN UNDER IT.', 60, 114, None),
        ('FAR ONE.', 330, 300, None),
        ('FAR TWO.', 330, 314, None),
        ('FAR THREE.', 330, 328, None),
        ('Body two.', 60, 160, 'P'),
    ]
    got, rec = read(tmp_path, rows)
    assert got == [rows[i][0] for i in (0, 1, 5, 2, 3, 4)] and (rec['runs'], rec['paragraphs'], rec['unclear']) == (
        4,
        2,
        1,
    )  # the three lines are one paragraph


def test_a_note_and_a_text_of_another_column(tmp_path):
    rows = NOTES[:3] + [('OTHER COLUMN ORPHAN.', 330, 300, None)] + NOTES[3:]
    got, rec = read(tmp_path, rows, note=True)
    assert (
        got == ['Body one runs along.', ['1.', 'FIRST NOTE TEXT.'], ['2.', 'SECOND NOTE TEXT.', 'OTHER COLUMN ORPHAN.']]
        and rec['unclear'] == 1
    )


def test_a_page_with_no_tagged_text_is_read_as_drawn_and_a_second_rule_adds_nothing(tmp_path):
    rows = [
        ('ORPHAN ONE.', 60, 100, None),
        ('ORPHAN TWO IS THE LONGEST LINE.', 60, 114, None),
        ('ORPHAN THREE.', 60, 128, None),
    ]
    got, rec = read(tmp_path, rows, times=2)
    assert (
        got == [r[0] for r in rows] and rec['runs'] == 3 and 'unclear' not in rec
    )  # nothing to be unclear about: its only order is the one drawn


def test_the_segments_of_a_page():
    ch = lambda x, y, n=5: [
        {'text': 'x', 'x0': x + 6 * k, 'x1': x + 6 * k + 6, 'top': y, 'bottom': y + 10} for k in range(n)
    ]
    by = {1: ch(60, 100), 2: ch(60, 112), 3: ch(300, 50), 4: ch(300, 62), 6: ch(60, 200)}
    assert orphans.segments([1, 2, 3, 4, 5, 6], by, {1, 5}) == [
        (1, [2]),
        (None, [3, 4]),
        (5, [6]),
    ]  # 5: a tagged picture, no characters
    assert not orphans.fits(5, [6], [5, 6], by, {5}) and orphans.fits(1, [2], [1, 2], by, {1})


def test_the_report_says_where_the_place_was_not_clear(tmp_path):
    from test_band_whole_lines import report

    row = lambda p, **k: {'page': p, 'label': 'notes', 'runs': 4, 'paragraphs': 3, 'first': 'NOTE TEXT.', **k}
    md, _ = report(tmp_path, [], {'adopted': [row(3, unclear=1), row(1), row(2, unclear=3)]}, {})
    assert (
        'It is now read after the text it follows on the page. Where that place was not clear, it is read last on its page. Listen to these pages:'
        in md
    )
    ls = [l for l in md.splitlines() if 'starting "NOTE TEXT."' in l]
    assert [l.split('"')[-1] for l in ls] == ['', '; place not clear', '; place not clear for 1 of them'], ls
