"""test_handedit.py: a PDF edited by hand and brought back (#62): lib/handedit.py, handedit.py and decide.py --no-model.

    python -m pytest tests/test_handedit.py -q

Tiny hand-made PDFs with two figures, each one image; the "edited" file swaps one image for another and is saved with its
objects in a different order, as an Acrobat save would. No book content; nothing is sent anywhere; veraPDF is off.
"""

import os, sys, json, shutil, hashlib, subprocess
import pikepdf
import pytest
from lib import handedit, workorder_check

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def figures_pdf(
    path,
    colors=(b'\x00\x00\xff', b'\xff\x00\x00'),
    alts=('A blue square', 'A red square'),
    shuffle=False,
    text='(Two figures.) Tj',
    untag_first=False,
    fig_order=None,
    vector=False,
):
    """One page, a paragraph and two figures; figure i draws a 2x2 image of colors[i]. shuffle: the objects are made in
    another order, so their numbers differ from the first file's. text: how the paragraph is drawn. untag_first: the first
    image is drawn with no marked content and its Figure is gone, as Acrobat's Edit PDF leaves a page it rewrote.
    fig_order: the Figure tags' order in the tag tree (indexes of the figures kept); the drawing does not change (#183).
    vector: the figures are filled rectangles, not images, and each Figure tag has a layout /BBox (#183)."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    if shuffle:
        for _ in range(5):
            pdf.make_indirect(pikepdf.Dictionary(Filler=True))
    ims = {
        f'/Im{i + 1}': pikepdf.Stream(
            pdf,
            c * 4,
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Image,
            Width=2,
            Height=2,
            ColorSpace=pikepdf.Name.DeviceRGB,
            BitsPerComponent=8,
        )
        for i, c in enumerate(colors)
    }

    def draw(i, y):
        return f'0 0 1 rg 72 {y} 100 100 re f' if vector else f'q 100 0 0 100 72 {y} cm /Im{i} Do Q'

    content = (
        f'/P <</MCID 0>> BDC BT /F1 11 Tf 72 520 Td {text} ET EMC\n'
        + (draw(1, 300) + '\n' if untag_first else f'/Figure <</MCID 1>> BDC {draw(1, 300)} EMC\n')
        + f'/Figure <</MCID 2>> BDC {draw(2, 100)} EMC\n'
    )
    page = pikepdf.Dictionary(
        Type=pikepdf.Name.Page,
        MediaBox=[0, 0, 432, 576],
        StructParents=0,
        Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(ims)),
        Contents=pikepdf.Stream(pdf, content.encode('latin-1')),
    )
    pdf.pages.append(pikepdf.Page(page))
    pg = pdf.pages[0].obj
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    p = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg, K=0))

    def layout(i):
        if not vector:
            return {}
        y = (300, 100)[i]
        return {'A': pikepdf.Dictionary(O=pikepdf.Name('/Layout'), BBox=[72, y, 172, y + 100])}

    figs = [
        pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name.Figure,
                P=doc,
                Pg=pg,
                K=i + 1,
                Alt=pikepdf.String(a),
                **layout(i),
            )
        )
        for i, a in enumerate(alts)
        if not (untag_first and i == 0)
    ]
    doc.K = pikepdf.Array([p] + ([figs[i] for i in fig_order] if fig_order else figs))
    root.K = doc
    root.ParentTree = pdf.make_indirect(
        pikepdf.Dictionary(Nums=[0, pikepdf.Array([p] + ([None] if untag_first else []) + figs)])
    )
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    return str(path)


def edited_pair(tmp_path):
    base = figures_pdf(tmp_path / 'base.pdf')
    edited = figures_pdf(
        tmp_path / 'edited.pdf', colors=(b'\x00\x00\xff', b'\x00\xff\x00'), shuffle=True
    )  # the red one replaced
    return base, edited


# ---- lib/handedit.py
def test_a_replaced_image_marks_its_figure_and_only_that_one(tmp_path):
    base, edited = edited_pair(tmp_path)
    ch = handedit.changed(base, edited)
    assert ch['pages'] == [1, 1]
    assert [(f['page'], f['alt']) for f in ch['figures']] == [(1, 'A red square')]
    assert len(ch['new_images']) == 1 and len(ch['removed_images']) == 1 and ch['outside_figures'] == []


def test_the_same_file_saved_again_has_no_changes(tmp_path):
    base = figures_pdf(tmp_path / 'base.pdf')
    again = figures_pdf(tmp_path / 'again.pdf', shuffle=True)  # renumbered objects, same images
    ch = handedit.changed(base, again)
    assert ch['figures'] == [] and ch['new_images'] == [] and ch['removed_images'] == []


def test_stale_alt_is_removed_in_a_copy_and_the_edited_file_is_untouched(tmp_path):
    base, edited = edited_pair(tmp_path)
    before = sha(edited)
    ch = handedit.changed(base, edited)
    out = str(tmp_path / 'input.pdf')
    assert handedit.strip_stale_alt(edited, out, [f['obj'] for f in ch['figures']]) == []
    assert sha(edited) == before
    alts = sorted((f['alt'] or '') for f in handedit.figures(out))
    assert alts == ['', 'A blue square']  # the unchanged figure keeps its alt


def test_a_figure_whose_tag_was_dropped_is_listed_as_lost(tmp_path):
    base = figures_pdf(tmp_path / 'base.pdf')
    edited = figures_pdf(
        tmp_path / 'edited.pdf', untag_first=True, shuffle=True
    )  # same images; the blue one's tag gone
    ch = handedit.changed(base, edited)
    assert (
        ch['figures_lost'] == [{'page': 1, 'alt': 'A blue square'}] and ch['figures'] == [] and ch['new_images'] == []
    )


def test_a_replaced_image_is_not_also_counted_as_lost(tmp_path):
    assert handedit.changed(*edited_pair(tmp_path))['figures_lost'] == []


def test_dropped_spaces_read_the_same_and_a_changed_word_does_not(tmp_path):
    base = figures_pdf(tmp_path / 'base.pdf')
    spaces = figures_pdf(
        tmp_path / 'spaces.pdf', text='[(Two) -400 (figures.)] TJ'
    )  # no space character, a gap instead
    word = figures_pdf(tmp_path / 'word.pdf', text='(Two figurez.) Tj')
    assert handedit.changed(base, spaces)['text_pages'] == [
        {'page': 1, 'chars_before': 12, 'chars_after': 11, 'heard_same': True}
    ]
    assert [x['heard_same'] for x in handedit.changed(base, word)['text_pages']] == [False]
    assert handedit.changed(base, figures_pdf(tmp_path / 'again.pdf', shuffle=True))['text_pages'] == []


def test_a_figure_that_cannot_be_found_is_listed_not_guessed(tmp_path):
    base, edited = edited_pair(tmp_path)
    assert handedit.strip_stale_alt(edited, str(tmp_path / 'input.pdf'), ['9999 0']) == ['9999 0']


# ---- alt text rewritten on a figure whose image is the same (blind QA #2)
RED = b'\xff\x00\x00'


def alts(tmp_path, before, after, **kw):
    a = {k[2:]: v for k, v in kw.items() if k.startswith('a_')}
    b = {k[2:]: v for k, v in kw.items() if k.startswith('b_')}
    ch = handedit.changed(
        figures_pdf(tmp_path / 'b.pdf', alts=before, **a),
        figures_pdf(tmp_path / 'e.pdf', alts=after, shuffle=True, **b),
    )
    return [(x['page'], x['before'], x['after'], x['paired_by']) for x in ch['alt_changed']], ch['alt_unpaired'], ch


def test_an_alt_text_changed_on_the_same_image_is_listed(tmp_path):
    got, open_, ch = alts(tmp_path, ('A blue square', 'A red square'), ('A blue square', 'A red car'))
    assert got == [(1, 'A red square', 'A red car', 'image')] and open_ == [] and ch['figures'] == []


def test_an_alt_text_removed_and_one_only_saved_again(tmp_path):
    got, _, _ = alts(tmp_path, ('A blue square', 'A red square'), ('', 'A red square '))
    assert got == [(1, 'A blue square', None, 'image')]  # spaces at the end are no change


def test_a_figure_with_a_new_image_is_not_listed_twice(tmp_path):
    got, open_, ch = alts(
        tmp_path,
        ('A blue square', 'A red square'),
        ('A blue square', 'A green square'),
        b_colors=(b'\x00\x00\xff', b'\x00\xff\x00'),
    )
    assert got == [] and open_ == [] and len(ch['figures']) == 1


def test_two_figures_with_the_same_image_are_paired_in_order(tmp_path):
    same = {'a_colors': (RED, RED), 'b_colors': (RED, RED)}
    got, open_, _ = alts(tmp_path, ('One', 'Two'), ('One', 'Three'), **same)
    assert got == [(1, 'Two', 'Three', 'order')] and open_ == []
    got, open_, _ = alts(tmp_path, ('One', 'Two'), ('Two', 'One'), **same)  # moved, or swapped: nothing says which
    assert got == [] and open_ == [{'page': 1, 'before': ['One', 'Two'], 'after': ['Two', 'One']}]


def test_figures_without_images_pair_in_order_or_are_listed_as_unpaired(tmp_path):
    got, open_, _ = alts(tmp_path, ('One', 'Two'), ('One', 'Three'), a_vector=True, b_vector=True)
    assert got == [(1, 'Two', 'Three', 'order')] and open_ == []
    got, open_, _ = alts(tmp_path, ('One', 'Two'), ('One', 'Two'), a_vector=True, b_vector=True, b_fig_order=[1])
    assert got == [] and open_ == [{'page': 1, 'before': ['One', 'Two'], 'after': ['Two']}]


def test_a_count_that_changed_never_hides_an_alt_text(tmp_path):
    """Review 10a M1: figures that hold the same image, and another number of them after the edit."""
    from lib.handedit import _alt_changes

    fig = lambda obj, alt, shas=(), actual=None: {
        'obj': obj,
        'page': 1,
        'pages': [1],
        'alt': alt,
        'actual': actual,
        'shas': list(shas),
    }
    go = lambda B, E, new=(): _alt_changes(B, E, {'to': {1: 1}}, set(new))
    A, B = fig('1 0', 'A', ['s']), fig('2 0', 'B', ['s'])
    assert go([A, B], [A, B, fig('3 0', 'B', ['s'])]) == (
        [],
        [{'page': 1, 'before': ['A', 'B'], 'after': ['A', 'B', 'B']}],
    )
    assert go([A, fig('3 0', 'A', ['s']), B], [A, B]) == (
        [],
        [{'page': 1, 'before': ['A', 'A', 'B'], 'after': ['A', 'B']}],
    )
    assert go([A, B], [A, fig('9 0', 'C', ['s'])]) == (
        [{'obj': '9 0', 'page': 1, 'before': 'B', 'after': 'C', 'paired_by': 'order'}],
        [],
    )
    assert go([fig('1 0', 'A', ['s', 't'])], [fig('9 0', 'B', ['s'])])[0] == [
        {'obj': '9 0', 'page': 1, 'before': 'A', 'after': 'B', 'paired_by': 'image'}
    ]  # one of its images is gone
    assert go([fig('1 0', 'A')], []) == ([], [{'page': 1, 'before': ['A'], 'after': []}])  # a drawing's figure is gone
    assert go([A], []) == ([], []) and go([A], [A, fig('9 0', 'N', ['n'])], new=['9 0']) == (
        [],
        [],
    )  # figures_lost and figures say so
    assert go([A, B], [A, B]) == ([], []) and go([A], [A, fig('9 0', None, ['u'])]) == ([], [])


@pytest.mark.parametrize('vector', [False, True])
def test_a_figure_tag_added_on_what_the_page_already_had_is_listed(tmp_path, vector):
    b = figures_pdf(tmp_path / 'b.pdf', untag_first=True, vector=vector)
    e = figures_pdf(tmp_path / 'e.pdf', alts=('Words a person typed', 'A red square'), shuffle=True, vector=vector)
    ch = handedit.changed(b, e)
    rows = [(x['page'], x['before'], x['after'], x['paired_by']) for x in ch['alt_changed']]
    if not vector:
        assert rows == [(1, None, 'Words a person typed', 'new')] and ch['alt_unpaired'] == []
    else:
        assert rows == [] and ch['alt_unpaired'] == [
            {'page': 1, 'before': ['A red square'], 'after': ['Words a person typed', 'A red square']}
        ]


def test_a_spoken_text_put_on_a_figure_is_listed(tmp_path):
    b = figures_pdf(tmp_path / 'b.pdf')
    e = str(tmp_path / 'e.pdf')
    with pikepdf.open(b) as pdf:
        pdf.Root.StructTreeRoot.K.K[1].ActualText = pikepdf.String('Something else')
        pdf.save(e)
    (x,) = handedit.changed(b, e)['alt_changed']
    assert (x['before'], x['after'], x['spoken_before'], x['spoken_after']) == (
        'A blue square',
        'A blue square',
        None,
        'Something else',
    )


# ---- a PDF that is no copy of the book (blind QA #3)
def pages_pdf(path, texts, image=None):
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    for i, t in enumerate(texts):
        res = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
        if image:
            res.XObject = pikepdf.Dictionary(
                Im1=pikepdf.Stream(
                    pdf,
                    bytes([i, 7, image]) * 4,
                    Type=pikepdf.Name.XObject,
                    Subtype=pikepdf.Name.Image,
                    Width=2,
                    Height=2,
                    ColorSpace=pikepdf.Name.DeviceRGB,
                    BitsPerComponent=8,
                )
            )
        body = (f'q 400 0 0 500 0 0 cm /Im1 Do Q ' if image else '') + (
            f'BT /F1 11 Tf 72 520 Td ({t}) Tj ET' if t else ''
        )
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Page,
                    MediaBox=[0, 0, 432, 576],
                    Resources=res,
                    Contents=pikepdf.Stream(pdf, body.encode('latin-1')),
                )
            )
        )
    pdf.save(path)
    return str(path)


BOOK = [
    'The harbor opened in 1902 with two piers.',
    'Ships came from every island.',
    'The council met in the old hall.',
    'A storm closed the harbor for a year.',
]


def test_a_copy_matches_whatever_pages_were_removed_and_another_book_does_not(tmp_path):
    base = pages_pdf(tmp_path / 'b.pdf', BOOK)
    m = handedit.matched(base, pages_pdf(tmp_path / 'c.pdf', BOOK[2:]))
    assert m == {'matched': 2, 'of': 2, 'pages': [4, 2], 'different': False}
    m = handedit.matched(base, pages_pdf(tmp_path / 'd.pdf', [BOOK[0].replace('1902', '1903'), *BOOK[1:]]))
    assert m['matched'] == 4 and not m['different']
    other = pages_pdf(tmp_path / 'o.pdf', ['Recipes for rice.', 'Boil water; add salt.'])
    m = handedit.matched(base, other)
    assert m['different'] and handedit.match_words(m) == "0 of its 2 pages match the book's pages."
    m = handedit.matched(other, base)
    assert m['different'] and handedit.match_words(m) == "0 of the book's 2 pages match this PDF's pages."


def test_a_scan_that_got_its_text_recognized_is_still_a_copy(tmp_path):
    scan, read = pages_pdf(tmp_path / 's.pdf', [''] * 4, image=1), pages_pdf(tmp_path / 'r.pdf', BOOK, image=1)
    assert handedit.matched(scan, read)['matched'] == 4 and not handedit.matched(scan, read)['different']
    assert handedit.matched(scan, pages_pdf(tmp_path / 'x.pdf', BOOK, image=2))['different']


def scans_pdf(path, seeds, quality=90, cover=False):
    """One picture per page and no text: page k is drawn from seeds[k] (None: a white page); cover: a white box over a part of it, as a person covers a stain."""
    import io, random
    from PIL import Image, ImageDraw

    pdf = pikepdf.new()
    for k in seeds:
        im = Image.new('L', (432, 576), 250)
        d = ImageDraw.Draw(im)
        if k is not None:
            r = random.Random(k)
            y = 60
            while y < 500:  # lines of words of any length: the page's margins are the same in every book
                x = 50
                while x < 360:
                    w = r.randint(8, 50)
                    d.rectangle([x, y, x + w, y + 7], fill=30)
                    x += w + 8
                y += r.choice((14, 14, 14, 30))
        if cover:
            d.rectangle([80, 200, 240, 260], fill=255)
        b = io.BytesIO()
        im.save(b, 'JPEG', quality=quality)
        x = pikepdf.Stream(
            pdf,
            b.getvalue(),
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Image,
            Width=432,
            Height=576,
            ColorSpace=pikepdf.Name.DeviceGray,
            BitsPerComponent=8,
            Filter=pikepdf.Name.DCTDecode,
        )
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Page,
                    MediaBox=[0, 0, 432, 576],
                    Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im1=x)),
                    Contents=pikepdf.Stream(pdf, b'q 432 0 0 576 0 0 cm /Im1 Do Q'),
                )
            )
        )
    pdf.save(path)
    return str(path)


def test_two_books_of_pictures_only_are_told_apart(tmp_path):
    """Review 10a M2: with no text to compare, as many pages with as many pictures each passed as a copy."""
    book = scans_pdf(tmp_path / 'b.pdf', range(6))
    m = handedit.matched(book, scans_pdf(tmp_path / 'o.pdf', range(20, 26)))
    assert m == {'matched': 0, 'of': 6, 'pages': [6, 6], 'different': True}
    assert handedit.matched(book, scans_pdf(tmp_path / 'c.pdf', range(6)))['matched'] == 6
    m = handedit.matched(
        book, scans_pdf(tmp_path / 'e.pdf', range(6), quality=40, cover=True)
    )  # every picture saved again by the editor: they look the same
    assert m['matched'] == 6 and not m['different']
    assert handedit.matched(book, scans_pdf(tmp_path / 'f.pdf', range(5)))['matched'] == 5  # a page removed


def test_blank_pages_are_no_proof_either_way(tmp_path, monkeypatch):
    a = scans_pdf(tmp_path / 'a.pdf', [None, None, None, 1, 2])
    b = scans_pdf(tmp_path / 'b.pdf', [None, None, None, 8, 9], quality=80)
    assert handedit.matched(a, b)['different'] and handedit.matched(a, b)['matched'] == 0
    assert handedit.matched(a, scans_pdf(tmp_path / 'c.pdf', [None, None, None, 1, 2], quality=80)) == {
        'matched': 5,
        'of': 5,
        'pages': [5, 5],
        'different': False,
    }
    monkeypatch.setattr(handedit, 'DRAWN', 2)  # a long book: some pages stand for the rest
    long = scans_pdf(tmp_path / 'l.pdf', range(8))
    assert handedit.matched(long, scans_pdf(tmp_path / 'm.pdf', range(8), quality=50))['matched'] == 8
    assert handedit.matched(long, scans_pdf(tmp_path / 'n.pdf', range(30, 38)))['matched'] == 0


def test_pages_of_drawings_without_a_picture_are_compared_by_their_looks(tmp_path):
    def art(path, boxes):
        pdf = pikepdf.new()
        for bs in boxes:
            pdf.pages.append(
                pikepdf.Page(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.Page,
                        MediaBox=[0, 0, 432, 576],
                        Contents=pikepdf.Stream(pdf, ' '.join(f'{x} {y} 90 60 re f' for x, y in bs).encode()),
                    )
                )
            )
        pdf.save(path)
        return str(path)

    a = art(tmp_path / 'a.pdf', [[(40, 40), (200, 300)], [(300, 500)]])
    assert (
        handedit.matched(a, art(tmp_path / 'b.pdf', [[(300, 60), (60, 480)], [(40, 200)]]))['different']
        and not handedit.matched(a, a)['different']
    )


# ---- handedit.py, run_api.sh DECIDE=none, report.py: the whole loop at no cost (veraPDF off, no AI call)
def env(**kw):
    e = dict(
        os.environ, VERAPDF='off', PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''), **kw
    )
    for k in (
        'INTAKE_REUSE',
        'INTAKE',
        'REVIEW',
        'DECIDE',
        'REPLY',
        'ESTIMATE',
        'RUN_DIR',
        'OUT',  # none from the shell running the tests
        'RUNS_DIR',
        'COST_HISTORY',
        'LANG_REPLY',
        'AUTO',
        'FROM',
        'MODEL',
    ):
        e.pop(k, None) if k not in kw else None
    return e


def sh(args, cwd=PIPE, **kw):
    return subprocess.run(args, cwd=cwd, env=env(**kw), capture_output=True, text=True, timeout=300)


def parent_run(tmp_path):
    """A finished run of the two-figure book (no AI call: an empty work order applied), as the run a person edits."""
    src = figures_pdf(tmp_path / 'book.pdf')
    r = sh(['bash', 'run_api.sh', src, 'book', 'parent'], RUNS_DIR=str(tmp_path / 'runs'), DECIDE='none')
    assert r.returncode == 0, r.stdout + r.stderr
    assert (
        'AI Cost: none (no AI request: a PDF edited by hand)' in r.stdout and 'credit left' not in r.stdout
    )  # nothing looked up at OpenRouter either
    return src, str(tmp_path / 'runs' / 'book' / 'parent')


def swap_image(src, out, word=False):
    """The red image replaced by a green one; word: also "figures." changed to "figurez." in the page's text."""
    pdf = pikepdf.open(src)
    pdf.pages[0].Resources.XObject['/Im2'].write(b'\x00\xff\x00' * 4)
    if word:
        c = pdf.pages[0].obj.Contents
        assert b'figures.' in c.read_bytes()
        c.write(c.read_bytes().replace(b'figures.', b'figurez.'))
    pdf.save(out)
    return str(out)


def test_no_model_writes_an_empty_order_the_check_accepts(tmp_path):
    src, P = parent_run(tmp_path)
    rec = json.load(open(os.path.join(P, 'record.json'), encoding='utf-8'))
    assert rec['run']['no_model'] and rec['cost_total_usd'] == 0 and rec['validation_dropped'] == []
    assert rec['ai_call']['no_model'] and rec['ai_call']['cost_usd'] == 0
    wo = {k: v for k, v in rec['workorder'].items() if k not in ('source', 'decided_by')}
    assert (
        workorder_check.check(
            dict(wo), {'source': {'pages': 1}, 'elements': [], 'figures': [], 'styles': []}, set(), set()
        )
        == []
    )
    md = open(os.path.join(P, 'review.md'), encoding='utf-8').read()
    assert 'no AI call' in md and 'model not recorded' not in md and 'None' not in md


def test_a_hand_edited_pdf_comes_back_for_review_and_is_recorded(tmp_path):
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    keep = {p: sha(p) for p in (src, out)}
    r = sh([sys.executable, 'handedit.py', 'export', P, '--to', str(tmp_path / 'copy.pdf'), '--by', 'Pat'])
    assert r.returncode == 0, r.stderr
    edited = swap_image(tmp_path / 'copy.pdf', tmp_path / 'edited.pdf', word=True)
    ed_sha = sha(edited)
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'Pat',
            '--note',
            'a better scan of the red square',
            '--label',
            'he1',
        ]
    )
    assert r.returncode == 0, r.stdout + r.stderr
    C = os.path.join(os.path.dirname(P), 'he1')
    assert 'stopped for review' in r.stdout and not os.path.exists(os.path.join(C, 'record.json'))
    assert r.stdout.count('rebuilt: it lists the edited copies') == 2  # after the log, and after the stop for review
    page = open(os.path.join(P, 'review.html'), encoding='utf-8').read()  # #98: the parent's dashboard names the copy
    assert '<strong>he1</strong>: edited by Pat on' in page and 'Waiting for its review (no dashboard yet).' in page
    items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))
    assert items['hand_edit']['alt_removed'] == 1 and items['hand_edit']['figure_pages'] == [1]
    assert (
        items['hand_edit']['text_differs'] == [1]
        and items['hand_edit']['text_same'] == 0
        and items['hand_edit']['lost'] == []
    )
    (t,) = items['hand_edit']['targets']  # the Edited by Hand card's "Add alt text"
    assert (
        t['kind'] == 'alt'
        and t['page'] == 1
        and t['suggest'] is None
        and t['why'] == 'new_image'
        and t['old_alt'] == 'A red square'
    )
    assert items['hand_edit']['earlier'] == {
        'reviewed_by': None,
        'reviewed_on': None,
        'items': [],
    }  # the parent's order was empty
    assert (
        next(it for it in items['addable']['alt'] if it['target'] == t['target'])['default'] == ''
    )  # a new image: no suggestion
    from review import core

    digest = json.load(open(os.path.join(C, '_audit', 'digest.json'), encoding='utf-8'))
    gap = next(
        g
        for g in core.gaps(json.load(open(os.path.join(C, 'workorder.json'))), digest)
        if g['id'] == 'figures_without_alt'
    )
    assert len(gap['objs']) == 1  # the new image needs alt; the old alt is not reused
    # the person writes the new alt (the hand-edit path of review_workorder.py), then the same command applies it
    p = os.path.join(C, 'workorder.json')
    wo = json.load(open(p))
    wo['alt'] = [{'obj': gap['objs'][0], 'alt': 'A green square'}]
    json.dump(wo, open(p, 'w'))
    assert sh([sys.executable, 'review_workorder.py', C, '--reviewer', 'Pat', '--note', 'test file']).returncode == 0
    he = json.load(open(os.path.join(C, '_handedit', 'hand_edit.json')))
    r = sh(
        ['bash', 'run_api.sh', os.path.join(C, '_handedit', he['edited']['file']), 'book', 'he1'],
        RUN_DIR=C,
        OUT=os.path.basename(out),
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count('rebuilt: it lists the edited copies') == 1  # report.py's, once: the copy finished
    rec = json.load(open(os.path.join(C, 'record.json'), encoding='utf-8'))
    h = rec['hand_edit']
    assert (
        h['by'] == 'Pat'
        and h['base_sha256'] == keep[out]
        and h['edited']['sha256'] == ed_sha
        and h['parent']['run'] == P
    )
    assert rec['document']['sha256'] == ed_sha and rec['document']['pipeline_input']['file'] == '_handedit/input.pdf'
    assert {p: sha(p) for p in keep} == keep and sha(edited) == ed_sha  # nothing it came from was written to
    assert json.load(open(os.path.join(P, 'hand_edits.json')))['children'][0]['run'] == C
    assert (
        json.load(open(os.path.join(P, 'hand_edits.json')))['children'][0]['base'] == 'output'
    )  # #194: the app's Edited Copies says it
    page = open(os.path.join(P, 'review.html'), encoding='utf-8').read()  # finished now: linked, relative
    assert '<a href="../he1/review.html">he1</a>' in page and 'Finished.' in page and str(tmp_path) not in page
    assert (
        'Made from a hand edit of <a href="../parent/review.html">book/parent</a>.'
        in open(os.path.join(C, 'review.html'), encoding='utf-8').read()
    )
    md = open(os.path.join(C, 'review.md'), encoding='utf-8').read()
    assert 'Edited by Hand' in md and '"A red square" | "A green square"' in md and 'None' not in md
    assert 'CHECK: the text reads differently after the edit on PDF 1' in md and 'lost' not in md
    assert (
        '**Decisions (no AI call):**' in md
        and 'started from an empty work order (no AI call)' in md
        and '**AI decisions:**' not in md
    )
    assert h['tags_compared'] is True and all(
        h[k] == [] for k in ('order_pages', 'tables', 'headings', 'tags_removed', 'roles', 'lists')
    )  # #101, #182
    assert (
        items['hand_edit']['tags_compared'] is True
        and items['hand_edit']['order_pages'] == []
        and 'Tags were not compared' not in md
    )


def test_tag_changes_reach_hand_edit_json_review_md_and_the_page(tmp_path):
    """#101: the paragraph re-tagged as a heading in the edit (Acrobat's Tags panel): listed in hand_edit.json, on the
    console, on the review page's summary and in review.md."""
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    pdf = pikepdf.open(out)
    stack = [pdf.Root.StructTreeRoot]
    while stack:
        n = stack.pop()
        if str(n.get('/S')) == '/P':
            n.S = pikepdf.Name.H2
            break
        k = n.get('/K')
        stack += [x for x in (k if isinstance(k, pikepdf.Array) else [k]) if isinstance(x, pikepdf.Dictionary)]
    else:
        raise AssertionError('no P tag in the result')
    pdf.save(tmp_path / 'edited.pdf')
    edited = str(tmp_path / 'edited.pdf')
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'Pat',
            '--note',
            'made the first line a heading',
            '--label',
            'he2',
        ]
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert '1 heading change(s) (PDF 1)' in r.stdout
    C = os.path.join(os.path.dirname(P), 'he2')
    h = he_json(P, 'he2')
    assert h['tags_compared'] is True and h['headings'] == [
        {'page': 1, 'change': 'added', 'text': 'Two figures.', 'level': 'H2'}
    ]
    assert (
        h['order_pages'] == []
        and h['tables'] == []
        and h['tags_removed'] == []
        and h['roles'] == []
        and h['figures_changed'] == []
        and h['text_pages'] == []
    )
    items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))['hand_edit']
    assert (
        items['headings'] == 1
        and items['heading_pages'] == [1]
        and items['heading_levels'] == []
        and items['tags_removed'] == 0
        and items['roles'] == 0
    )
    assert sh([sys.executable, 'review_workorder.py', C, '--reviewer', 'Pat', '--note', 'test file']).returncode == 0
    r = sh(
        ['bash', 'run_api.sh', os.path.join(C, '_handedit', h['edited']['file']), 'book', 'he2'],
        RUN_DIR=C,
        OUT=os.path.basename(out),
    )
    assert r.returncode == 0, r.stdout + r.stderr
    md = open(os.path.join(C, 'review.md'), encoding='utf-8').read()
    assert '1 heading change in the edit, on PDF 1' in md and '| PDF 1 | "Two figures." | made a heading (H2) |' in md
    assert 'None' not in md and 'lost' not in md and 'reading order changed' not in md
    rec = json.load(open(os.path.join(C, 'record.json'), encoding='utf-8'))
    assert rec['hand_edit']['headings'] == h['headings']
    assert '"hand_edit:headings"' in json.dumps(rec['sections'])  # the line keeps its key (review.html, glance)


def test_a_paragraph_made_a_caption_reaches_hand_edit_json_review_md_and_the_page(tmp_path):
    """#182: a tag given another role in Acrobat's Tags panel (P to Caption): listed like the other tag changes, no card."""
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    pdf = pikepdf.open(out)
    stack = [pdf.Root.StructTreeRoot]
    while stack:
        n = stack.pop()
        if str(n.get('/S')) == '/P':
            n.S = pikepdf.Name.Caption
            break
        k = n.get('/K')
        stack += [x for x in (k if isinstance(k, pikepdf.Array) else [k]) if isinstance(x, pikepdf.Dictionary)]
    else:
        raise AssertionError('no P tag in the result')
    pdf.save(tmp_path / 'edited.pdf')
    edited = str(tmp_path / 'edited.pdf')
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'Pat',
            '--note',
            'made the first line a caption',
            '--label',
            'he3',
        ]
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert '1 tag(s) given another role (PDF 1)' in r.stdout
    C = os.path.join(os.path.dirname(P), 'he3')
    h = he_json(P, 'he3')
    assert (
        h['roles'] == [{'page': 1, 'text': 'Two figures.', 'before': 'P', 'after': 'Caption'}]
        and h['lists'] == []
        and h['headings'] == []
    )
    items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))['hand_edit']
    assert (
        items['roles'] == 1 and items['role_pages'] == [1] and items['role_changes'][0]['after'] == 'caption (Caption)'
    )
    assert sh([sys.executable, 'review_workorder.py', C, '--reviewer', 'Pat', '--note', 'test file']).returncode == 0
    r = sh(
        ['bash', 'run_api.sh', os.path.join(C, '_handedit', h['edited']['file']), 'book', 'he3'],
        RUN_DIR=C,
        OUT=os.path.basename(out),
    )
    assert r.returncode == 0, r.stdout + r.stderr
    md = open(os.path.join(C, 'review.md'), encoding='utf-8').read()
    assert (
        '1 tag given another role in the edit' in md
        and '| PDF 1 | "Two figures." | paragraph (P) | caption (Caption) |' in md
        and 'None' not in md
    )
    rec = json.load(open(os.path.join(C, 'record.json'), encoding='utf-8'))
    assert rec['hand_edit']['roles'] == h['roles'] and '"hand_edit:roles"' in json.dumps(rec['sections'])


def test_an_old_hand_edit_json_without_tag_keys_says_nothing_about_tags():
    from review import core

    he = core.hand_edit(None, {'by': 'Pat', 'figures_changed': [{'page': 2, 'alt': 'old'}]})  # imported before #101
    assert (
        he['tags_compared'] is None
        and he['order_pages'] == []
        and he['tables'] == 0
        and he['tags_removed'] == 0
        and he['roles'] == 0
        and he['lists'] == 0
    )
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert (
        "he.tags_compared ? 'No figure, image, text or tag change was found.' : 'No figure, image or text change was found.'"
        in page
    )
    report = open(os.path.join(PIPE, 'report.py'), encoding='utf-8').read()
    assert "if 'tags_compared' not in he: return []" in ' '.join(report.split())


def test_import_refuses_an_unchanged_file_a_missing_note_and_an_in_place_edit(tmp_path):
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    same = str(tmp_path / 'same.pdf')
    open(same, 'wb').write(open(out, 'rb').read())
    r = sh([sys.executable, 'handedit.py', 'import', P, same, '--by', 'Pat', '--note', 'n', '--no-run'])
    assert r.returncode == 1 and 'nothing was edited' in r.stderr
    r = sh([sys.executable, 'handedit.py', 'import', P, same, '--by', 'Pat', '--no-run'])
    assert r.returncode == 1 and '--note' in r.stderr
    os.replace(swap_image(out, tmp_path / 'inplace.pdf'), out)  # the run's own PDF edited in place
    r = sh([sys.executable, 'handedit.py', 'export', P, '--to', str(tmp_path / 'x.pdf')])
    assert r.returncode == 1 and 'changed in place' in r.stderr and not os.path.exists(tmp_path / 'x.pdf')
    assert not os.path.exists(os.path.join(os.path.dirname(P), 'he1'))


def no_model_order(tmp_path, pages):
    """decide.py --no-model in a hand-edit run whose parent's order names contents pages; pages: (before, after)."""
    P = tmp_path / 'parent'
    P.mkdir()
    (P / 'record.json').write_text(
        json.dumps(
            {
                'workorder': {
                    'sections': {'toc_pages': [2, 3]},
                    'links': {'toc_text_fixes': [['\\.{3,}', ' ']]},
                    'alt': [{'obj': '9 0', 'alt': 'old'}],
                }
            }
        )
    )
    A, R = tmp_path / 'audit', tmp_path / 'run'
    A.mkdir()
    (R / '_handedit').mkdir(parents=True)
    (A / 'digest.json').write_text(
        json.dumps(
            {'source': {'file': 'e.pdf', 'sha256': 'x', 'pages': pages[1]}, 'elements': [], 'figures': [], 'styles': []}
        )
    )
    (R / '_handedit' / 'hand_edit.json').write_text(json.dumps({'parent': {'run': str(P)}, 'pages': list(pages)}))
    r = subprocess.run(
        [sys.executable, 'decide.py', str(A), str(R), '--no-model'], cwd=PIPE, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stderr
    return json.load(open(R / 'workorder.json')), json.load(open(R / 'run.json'))


def test_no_model_carries_the_parents_page_decisions_only_when_the_pages_are_the_same(tmp_path):
    wo, run = no_model_order(tmp_path, (5, 5))
    assert (
        wo['sections'] == {'toc_pages': [2, 3]} and wo['links']['toc_text_fixes'] and 'alt' not in wo
    )  # never object-based ones
    assert run['carried_from_parent'] == ['sections', 'links'] and run['usage']['cost_usd'] == 0
    (tmp_path / 'b').mkdir()
    wo, run = no_model_order(tmp_path / 'b', (5, 6))
    assert 'sections' not in wo and 'carried_from_parent' not in run


# ---- the review page's Edited by Hand cards: one-click alt text for what the edit touched (review/core.py hand_edit_targets)
def add_item(kind, target, page, before=None, decoration=None):
    return {
        'id': f'add:{kind}:{target}',
        'kind': kind,
        'target': target,
        'page': page,
        'before': before,
        'context': {'decoration': decoration} if decoration else {},
    }


def titled(path, title, xmp=None):
    """figures_pdf with a title in the Info entry and the XMP (xmp: another one there)."""
    figures_pdf(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        with pdf.open_metadata(set_pikepdf_as_editor=False) as m:
            if title:
                m['dc:title'] = xmp or title
        if title:
            pdf.docinfo['/Title'] = title
        pdf.save(path)
    return sha(path)


def title_case(tmp_path, now='The Harbor', status='approved'):
    """An earlier run whose title Kim approved in session 001 (applied again by 002), and a copy of its result edited by hand:
    {'P', 'A', 'R', 'rec', 'he', 'dg'}, written to disk by run_title."""
    P = tmp_path / 'parent'
    P.mkdir()
    A, R = tmp_path / 'audit', tmp_path / 'run'
    A.mkdir()
    (R / '_handedit').mkdir(parents=True)
    base, ed = titled(P / 'out.pdf', 'The Harbor'), titled(R / '_handedit' / 'e.pdf', now)
    row = {'id': 'document.title', 'status': status, 'set_in': '001'}
    rec = {
        'document': {'output': 'out.pdf', 'output_sha256': base},
        'workorder': {'document': {'title': 'The Harbor', 'lang': 'en'}},
        'review': {
            'session': '002',
            'decisions': [row] if status else [],
            'sessions': [
                {'id': '001', 'status': 'applied', 'reviewer': 'Kim', 'date': '2026-12-20'},
                {'id': '002', 'status': 'applied', 'reviewer': 'Lee', 'date': '2026-12-22'},
            ],
        },
    }
    he = {
        'parent': {'run': str(P), 'output': 'out.pdf', 'output_sha256': base},
        'base': 'output',
        'base_sha256': base,
        'edited': {'file': 'e.pdf', 'sha256': ed},
        'input': None,
        'pages': [10, 9],
        'pages_matched': [9, 9],
    }
    dg = {
        'source': {'file': 'e.pdf', 'sha256': ed, 'pages': 9},
        'document': {'title': now, 'xmp_title': now},
        'elements': [],
        'figures': [],
        'styles': [],
    }
    return {'P': P, 'A': A, 'R': R, 'rec': rec, 'he': he, 'dg': dg}


def run_title(c):
    """decide.py --no-model on it: (work order, run.json)."""
    for p, d in (
        (c['P'] / 'record.json', c['rec']),
        (c['A'] / 'digest.json', c['dg']),
        (c['R'] / '_handedit' / 'hand_edit.json', c['he']),
    ):
        p.write_text(json.dumps(d))
    r = subprocess.run(
        [sys.executable, 'decide.py', str(c['A']), str(c['R']), '--no-model'], cwd=PIPE, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stderr
    return json.load(open(c['R'] / 'workorder.json')), json.load(open(c['R'] / 'run.json'))


@pytest.mark.parametrize('now, status', [('The Harbor', 'approved'), ('The Harbor ', 'changed')])
def test_an_approved_title_still_in_the_edited_pdf_comes_back_as_a_card(tmp_path, now, status):
    c = title_case(tmp_path, now, status)
    wo, run = run_title(c)
    assert wo['document'] == {'title': 'The Harbor'} and 'carried_from_parent' not in run
    assert run['carry']['items'] == {'document.title': {'how': 'text', 'page_before': None, 'page': None}}
    assert run['carry']['title'] == {
        'title': 'The Harbor',
        'reviewer': 'Kim',
        'date': '2026-12-20',
        'session': '001',  # who approved it, not who applied it last
        'source': {'run': 'parent', 'output_sha256': c['he']['base_sha256']},
    }
    from review import core

    dg = c['dg']
    its = core.build_items(wo, dg)
    he = {}
    core.carry_marks(its, he, run['carry'])
    assert [(i['id'], i['ai'], i['priority']) for i in its] == [('document.title', 'The Harbor', 1)] and he[
        'carried_cards'
    ] == 1
    assert not [g for g in core._gaps_59(wo, dg, {}, {}, {}, ai=wo) if g['id'] in ('title_kept', 'no_title')]


def _drop_file(c):
    os.remove(c['P'] / 'out.pdf')


def _base_title(title, xmp):
    def go(c):
        c['rec']['document']['output_sha256'] = c['he']['base_sha256'] = c['he']['parent']['output_sha256'] = titled(
            c['P'] / 'out.pdf', title, xmp
        )

    return go


ROW = lambda c: c['rec']['review']['decisions'][0]


@pytest.mark.parametrize(
    'change',
    [
        # the title: changed or removed in the edit, or two titles that disagree
        lambda c: c['dg']['document'].update(title='Harbors', xmp_title='Harbors'),
        lambda c: c['dg']['document'].update(title='', xmp_title=None),
        lambda c: c['dg']['document'].update(xmp_title='Another Book'),
        lambda c: c['dg']['document'].update(title='Another Book'),
        _base_title('The Harbor', 'Another Book'),
        _base_title(None, None),
        lambda c: c['rec']['workorder']['document'].pop('title'),
        lambda c: c['rec'].update(validation_dropped=[{'where': 'document.title', 'item': 'The Harbor', 'why': 'x'}]),
        # the choice: not a person's, not the last one, not applied
        lambda c: ROW(c).update(status='accepted_unreviewed'),
        lambda c: ROW(c).update(status='rejected'),
        lambda c: c['rec']['review'].update(decisions=[]),
        lambda c: ROW(c).update(inferred=True),
        lambda c: c['rec']['review']['decisions'].append({'id': 'add:document:title', 'status': 'rejected'}),
        lambda c: ROW(c).update(set_in='009'),
        lambda c: c['rec']['review']['sessions'][0].update(reviewer=''),
        lambda c: c['rec']['review']['sessions'][0].update(status='abandoned'),
        lambda c: c['rec']['review'].update(pending=True),
        lambda c: c['rec']['review']['sessions'][1].update(status='finished'),
        lambda c: c['rec']['review'].pop('session'),
        # the files: another book, another result, another edited file
        lambda c: c['he'].update(confirmed_different=True),
        lambda c: c['he'].update(pages_matched=None),
        lambda c: c['he'].pop('base'),
        lambda c: c['he'].update(base_sha256='0' * 64),
        lambda c: c['he']['parent'].update(output_sha256='0' * 64),
        lambda c: c['rec']['document'].update(output_sha256='0' * 64),
        _drop_file,
        lambda c: titled(c['P'] / 'out.pdf', 'The Harbor', 'Another Book'),
        lambda c: c['dg']['source'].update(sha256='x'),
        lambda c: titled(c['R'] / '_handedit' / 'e.pdf', 'Harbors'),
    ],
)
def test_a_title_whose_approval_cannot_be_shown_is_asked_for_again(tmp_path, change):
    from lib import carryover

    c = title_case(tmp_path)
    part = lambda: carryover.title_part(c['he'], c['rec'], c['dg'], str(c['R']))
    assert part()[0] == {'document': {'title': 'The Harbor'}}
    change(c)
    assert part() == ({}, None)


def test_a_title_is_carried_through_the_intakes_own_copy_of_the_edited_pdf(tmp_path):
    from lib import carryover

    c = title_case(tmp_path)
    I = c['R'] / '_intake'
    I.mkdir()
    c['dg']['source']['sha256'] = titled(I / 'intake.pdf', 'The Harbor', 'The Harbor ')
    part = lambda: carryover.title_part(c['he'], c['rec'], c['dg'], str(c['R']))
    assert part() == ({}, None)  # nothing says what it was made of
    (I / 'intake.json').write_text(json.dumps({'original': {'sha256': c['he']['edited']['sha256']}}))
    assert part()[1]['title']['reviewer'] == 'Kim'


def test_banner_targets_suggest_the_old_alt_only_for_a_figure_that_lost_its_tag():
    from review import core

    adds = {
        'alt': [add_item('alt', '820 0', 5), add_item('alt', '9 0', 5, before='kept alt'), add_item('alt', '7 0', 3)],
        'page_figures': [add_item('page_figures', 1, 1)],
    }
    he = {'figure_pages': [5], 'changed': [{'page': 5, 'alt': 'Old logo'}], 'lost': [{'page': 1, 'alt': 'Book cover'}]}
    assert core.hand_edit_targets(he, adds) == [
        {
            'kind': 'page_figures',
            'target': 1,
            'page': 1,
            'why': 'lost_tag',
            'old_alt': 'Book cover',
            'suggest': 'Book cover',
        },  # now a whole-page figure
        {'kind': 'alt', 'target': '820 0', 'page': 5, 'why': 'new_image', 'old_alt': 'Old logo', 'suggest': None},
    ]  # shown, never suggested


def test_banner_targets_leave_out_decided_and_decoration_figures():
    from review import core

    adds = {
        'alt': [add_item('alt', '4 0', 2, decoration='artifacts.elements:4 0')],
        'page_figures': [],
    }  # 820 0 decided: not in adds
    assert core.hand_edit_targets({'figure_pages': [2, 5], 'lost': [{'page': 2, 'alt': 'old'}]}, adds) == []
    adds = {'alt': [add_item('alt', '5 0', 2)], 'page_figures': []}  # a lost figure tagged anew on a tagged page
    assert core.hand_edit_targets({'figure_pages': [], 'lost': [{'page': 2, 'alt': 'old'}]}, adds) == [
        {'kind': 'alt', 'target': '5 0', 'page': 2, 'why': 'lost_tag', 'old_alt': 'old', 'suggest': 'old'}
    ]


# ---- the review page's Earlier Review section (review/core.py earlier_review), and earlier notes on check cards
def reviewed_parent(tmp_path, review=True):
    """The synthetic parent run, its record given one applied alt decision and (review) a reviewer's statuses and notes."""
    src, P = parent_run(tmp_path)
    digest = json.load(open(os.path.join(P, 'reviews', '_audit', 'digest.json'), encoding='utf-8'))
    obj = digest['figures'][1]['obj']
    rp = os.path.join(P, 'record.json')
    rec = json.load(open(rp, encoding='utf-8'))
    rec['workorder']['alt'] = [{'obj': obj, 'alt': 'A red square, darker'}]
    if review:
        rec['review'] = {
            'workorder': {'reviewer': 'Pat', 'date': '2026-11-09'},
            'decisions': [
                {
                    'id': f'alt:{obj}',
                    'kind': 'Alt text',
                    'label': f'Figure {obj}',
                    'page': 1,
                    'status': 'changed',
                    'note': 'darker red',
                },
                {
                    'id': 'reading_order:jump:1',
                    'kind': 'Reading order check',
                    'label': 'Text on PDF 1 jumps back up the page',
                    'page': 1,
                    'status': 'seen',
                    'note': 'fine as it is',
                },
            ],
        }
    else:
        rec.pop('review', None)
    json.dump(rec, open(rp, 'w', encoding='utf-8'))
    return P, obj


def test_earlier_review_lists_the_parents_decisions_with_status_and_note(tmp_path):
    from review import core

    P, obj = reviewed_parent(tmp_path)
    er = core.earlier_review({'parent': {'run': P}})
    assert er['reviewed_by'] == 'Pat' and er['reviewed_on'] == '2026-11-09'
    by = {x['id']: x for x in er['items']}
    assert by[f'alt:{obj}']['value'] == 'A red square, darker' and by[f'alt:{obj}']['page'] == 1
    assert by[f'alt:{obj}']['status'] == 'changed by the reviewer' and by[f'alt:{obj}']['note'] == 'darker red'
    assert by['reading_order:jump:1']['status'] == 'seen' and by['reading_order:jump:1']['note'] == 'fine as it is'


def test_earlier_review_of_an_unreviewed_parent_and_of_one_whose_digest_is_gone(tmp_path):
    from review import core

    P, obj = reviewed_parent(tmp_path, review=False)
    er = core.earlier_review({'parent': {'run': P}})
    assert er['reviewed_by'] is None and [x['status'] for x in er['items']] == ['applied as the AI wrote it']
    os.remove(os.path.join(P, 'reviews', '_audit', 'digest.json'))
    assert core.earlier_review({'parent': {'run': P}}) is None


def test_a_check_card_that_comes_back_shows_its_earlier_note_only_when_the_pages_are_the_same(tmp_path, monkeypatch):
    from review import core

    P, obj = reviewed_parent(tmp_path)
    R = tmp_path / 'child'
    (R / '_handedit').mkdir(parents=True)
    (R / '_audit').mkdir()
    shutil.copy(os.path.join(P, 'reviews', '_audit', 'digest.json'), R / '_audit' / 'digest.json')
    (R / 'workorder.ai.json').write_text(json.dumps({'schema': 'workorder/0.2'}))

    def run_prepare(pages):
        (R / '_handedit' / 'hand_edit.json').write_text(
            json.dumps({'parent': {'run': P}, 'pages': pages, 'figures_changed': [], 'figures_lost': []})
        )
        card = {
            'id': 'reading_order:jump:1',
            'key': 'reading_order',
            'kind': 'Reading order check',
            'priority': 5,
            'images': [],
            'context': {},
            'page': 1,
        }
        monkeypatch.setattr(core, 'dry_run', lambda R, pdf: {})
        monkeypatch.setattr(core, 'reading_order_for', lambda *a: {'entries': []})
        monkeypatch.setattr(core, 'build_items', lambda *a, **k: [dict(card, context={})] if len(a) > 2 else [])
        monkeypatch.setattr(core, 'render_pages', lambda *a: None)
        monkeypatch.setattr(core, 'addable', lambda *a: {k: [] for k in core.ADD_KINDS})
        return core.prepare(str(R), 'x.pdf')['items'][0]['context']

    assert run_prepare([1, 1]) == {'earlier_note': 'fine as it is', 'earlier_status': 'seen'}
    assert run_prepare([1, 2]) == {}


# ---- carried decisions: no card, still applied (review/core.py prepare, apply_decisions)
def test_carried_decisions_get_no_card_and_are_still_applied(tmp_path, monkeypatch):
    from review import core

    R = tmp_path / 'child'
    (R / '_audit').mkdir(parents=True)
    ai = {'schema': 'workorder/0.2', 'sections': {'toc_pages': [6, 7, 8, 9, 10, 11]}}
    (R / 'workorder.ai.json').write_text(json.dumps(ai))
    (R / '_audit' / 'digest.json').write_text(json.dumps({'source': {'pages': 12}}))
    cards = [
        {
            'id': 'key:sections',
            'key': 'sections',
            'kind': 'Other decisions',
            'priority': None,
            'images': [],
            'context': {},
            'page': None,
        },
        {
            'id': 'reading_order:jump:3',
            'key': 'reading_order',
            'kind': 'Reading order check',
            'priority': 5,
            'images': [],
            'context': {},
            'page': 3,
            'loc': None,
        },
    ]
    monkeypatch.setattr(core, 'dry_run', lambda R, pdf: {})
    monkeypatch.setattr(core, 'reading_order_for', lambda *a: {'entries': []})
    monkeypatch.setattr(core, 'build_items', lambda *a, **k: [dict(c, context={}) for c in cards] if len(a) > 2 else [])
    monkeypatch.setattr(core, 'render_pages', lambda *a: None)
    monkeypatch.setattr(core, 'addable', lambda *a: {k: [] for k in core.ADD_KINDS})
    assert [it['id'] for it in core.prepare(str(R), 'x.pdf')['items']] == [
        'key:sections',
        'reading_order:jump:3',
    ]  # not edited by hand: a card
    (R / '_handedit').mkdir()
    (R / '_handedit' / 'hand_edit.json').write_text(json.dumps({'pages': [12, 12]}))
    (R / 'run.json').write_text(json.dumps({'no_model': 'x', 'carried_from_parent': ['sections']}))
    d = core.prepare(str(R), 'x.pdf')
    assert [it['id'] for it in d['items']] == ['reading_order:jump:3']
    assert d['hand_edit']['carried'] == [{'key': 'sections', 'what': 'contents pages (PDF 6–11)'}]
    wo = core.apply_decisions(ai, d['items'], {})
    assert wo['sections'] == {'toc_pages': [6, 7, 8, 9, 10, 11]}  # no card, still in the order Finish applies


def test_decisions_matched_onto_an_edited_original_are_cards_in_check_first_and_the_rest_is_listed():
    from review import core

    items = [
        {'id': 'alt:5 0', 'key': 'alt', 'priority': 4, 'context': {}},
        {'id': 'rolemap:Head', 'key': 'rolemap', 'priority': 2, 'context': {}},
        {'id': 'alt:6 0', 'key': 'alt', 'priority': 4, 'context': {}},
    ]
    he = {}
    core.carry_marks(
        items,
        he,
        {
            'items': {'alt:5 0': {'how': 'image', 'page_before': 2, 'page': 3}},
            'keys': ['rolemap'],
            'not_carried': [
                {'key': 'alt', 'obj': '9 0', 'page': 4, 'label': 'A map', 'why': 'its image is not in the edited PDF'}
            ],
        },
    )
    assert [it['priority'] for it in items] == [1, 1, 4] and he['carried_cards'] == 2
    assert items[0]['context']['carried_from_parent'] == {'how': 'the same picture', 'page_before': 2, 'page': 3}
    assert he['not_carried'] == [{'label': 'A map', 'page': 4, 'why': 'its image is not in the edited PDF'}]
    he = {}
    core.carry_marks([], he, {'items': {}, 'keys': [], 'not_carried': [], 'why': 'the edited PDF could not be found'})
    assert he['carry_why'] and he['not_carried'] == []
    core.carry_marks(items, {}, None)  # an older run: nothing changes


def test_a_card_moved_with_its_page_says_so_and_the_summary_names_the_pages_the_edit_changed():
    """#195: the running-head rule's card is marked (its id is `artifacts.text_rules:<i>`), and the pages line comes from the page summary."""
    from review import core

    items = [
        {'id': 'artifacts.text_rules:0', 'key': 'artifacts', 'priority': 4, 'context': {}},
        {'id': 'key:sections', 'key': 'sections', 'priority': 2, 'context': {}},
    ]
    he = {}
    core.carry_marks(
        items,
        he,
        {
            'items': {
                'artifacts.text_rules:0': {'how': 'page', 'page_before': 3, 'page': 4},
                'key:sections': {'how': 'page_place', 'page_before': None, 'page': None},
            },
            'keys': ['artifacts', 'sections'],
            'unsure_keys': ['sections'],
            'not_carried': [],
            'pages': {'before': 7, 'after': 8, 'added': [1], 'removed': [], 'place': []},
        },
    )
    assert [it['priority'] for it in items] == [1, 1] and he['carried_cards'] == 2
    assert items[0]['context']['carried_from_parent'] == {
        'how': 'its page, found again in the edited PDF',
        'page_before': 3,
        'page': 4,
    }
    assert (
        items[1]['context']['carried_from_parent']['how']
        == 'a page in the same place, whose text or pictures were edited'
    )
    assert he['carry_pages'] == '1 page added (PDF 1 of the edited PDF)'
    he = {}
    core.carry_marks(
        [],
        he,
        {
            'items': {},
            'keys': [],
            'not_carried': [],
            'pages': {'before': 5, 'after': 5, 'added': [], 'removed': [], 'place': []},
        },
    )
    assert he['carry_pages'] is None  # no page moved: nothing to say


def test_carried_cards_have_their_pages_rendered_up_front(tmp_path, monkeypatch):
    from review import core

    R = tmp_path / 'child'
    (R / '_audit').mkdir(parents=True)
    (R / '_handedit').mkdir()
    (R / 'workorder.ai.json').write_text(json.dumps({'schema': 'workorder/0.2'}))
    (R / '_audit' / 'digest.json').write_text(json.dumps({'source': {'pages': 12}}))
    (R / '_handedit' / 'hand_edit.json').write_text(json.dumps({'pages': [12, 12], 'base': 'original'}))
    (R / 'run.json').write_text(
        json.dumps(
            {
                'no_model': 'x',
                'carry': {
                    'items': {'alt:5 0': {'how': 'image', 'page_before': 7, 'page': 7}},
                    'keys': [],
                    'not_carried': [],
                },
            }
        )
    )
    card = lambda i, pg: {
        'id': i,
        'key': 'alt',
        'kind': 'Figures',
        'priority': 4,
        'images': [],
        'context': {},
        'page': pg,
        'loc': None,
    }
    seen = []
    monkeypatch.setattr(core, 'dry_run', lambda R, pdf: {})
    monkeypatch.setattr(core, 'reading_order_for', lambda *a: {'entries': []})
    monkeypatch.setattr(
        core, 'build_items', lambda *a, **k: [card('alt:5 0', 7), card('alt:6 0', 11)] if len(a) > 2 else []
    )
    monkeypatch.setattr(core, 'render_pages', lambda pdf, pages, *a: seen.append(list(pages)))
    monkeypatch.setattr(core, 'addable', lambda *a: {k: [] for k in core.ADD_KINDS})
    d = core.prepare(str(R), 'x.pdf')
    assert (
        len(seen) == 1 and 7 in seen[0] and 11 not in seen[0] and d['hand_edit']['carried_cards'] == 1
    )  # the carried card's page, not the other card's
    its = {it['id']: it for it in d['items']}  # marked once, though prepare marks twice
    assert (
        its['alt:5 0']['priority'] == 1
        and its['alt:5 0']['context']['carried_from_parent']['page'] == 7
        and its['alt:6 0']['priority'] == 4
    )


# ---- import paths: the original as base, an untagged file, PDF 2.0, pages added, a new image in no figure, a batch parent,
#      running the same import again, and the hand_edit read back when reviewing again
def no_run(P, edited, *more, label='x'):
    return sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            str(edited),
            '--by',
            'Pat',
            '--note',
            'n',
            '--label',
            label,
            '--no-run',
            *more,
        ]
    )


def he_json(P, label='x'):
    return json.load(open(os.path.join(os.path.dirname(P), label, '_handedit', 'hand_edit.json')))


def test_the_original_can_be_the_base_and_must_be_the_runs_own(tmp_path):
    src, P = parent_run(tmp_path)
    edited = swap_image(src, tmp_path / 'orig-edited.pdf')
    r = no_run(P, edited, '--base', 'original', '--base-pdf', src)
    assert r.returncode == 0, r.stderr
    h = he_json(P)
    assert h['base'] == 'original' and h['base_sha256'] == sha(src) and [f['page'] for f in h['figures_changed']] == [1]
    other = figures_pdf(tmp_path / 'other.pdf', alts=('x', 'y'))
    r = no_run(P, edited, '--base', 'original', '--base-pdf', other, label='y')
    assert (
        r.returncode == 1
        and "is not this run's original" in r.stderr
        and not os.path.exists(os.path.join(os.path.dirname(P), 'y'))
    )


def test_an_untagged_edited_file_gets_no_working_copy(tmp_path):
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    pdf = pikepdf.open(out)
    del pdf.Root['/StructTreeRoot']
    pdf.save(tmp_path / 'untagged.pdf')
    assert no_run(P, tmp_path / 'untagged.pdf').returncode == 0
    h = he_json(P)
    assert (
        h['input'] is None and h['figures_changed'] == [] and len(h['figures_lost']) == 2
    )  # intake tags it in the run


def test_a_pdf_that_cannot_be_opened_or_compared_is_refused_in_words(tmp_path, monkeypatch, capsys):
    """The app's question let a damaged PDF through ("Bring it back anyway"), and the import then stopped with a traceback."""
    import handedit as HE

    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    made = os.path.join(os.path.dirname(P), 'x')
    (tmp_path / 'bad.pdf').write_bytes(b'%PDF-1.7 not a pdf')
    pikepdf.open(out).save(tmp_path / 'locked.pdf', encryption=pikepdf.Encryption(owner='o', user='u'))
    for name, words in (
        ('bad.pdf', "the edited PDF can't be opened: it may be damaged"),
        ('locked.pdf', 'the edited PDF is locked with a password'),
    ):
        r = no_run(P, tmp_path / name, '--confirm-different')
        assert (
            r.returncode == 3
            and 'refused: ' + words in r.stderr
            and 'Traceback' not in r.stderr
            and not os.path.exists(made)
        )

    # it opens, but one of its pages can't be compared: a person decides, and the record says so
    def no(*a):
        raise ValueError('x')

    monkeypatch.setattr(handedit, 'matched', no)
    monkeypatch.chdir(PIPE)
    go = lambda *more: HE.bring_back(
        [P, swap_image(out, tmp_path / 'e.pdf'), '--by', 'Pat', '--note', 'n', '--label', 'x', '--no-run', *more]
    )
    with pytest.raises(SystemExit):
        go()
    assert 'could not be compared with this book' in capsys.readouterr().err and not os.path.exists(made)
    try:
        go('--confirm-different')
    except SystemExit as e:
        assert not e.code
    h = he_json(P)
    assert h['pages_matched'] is None and h['confirmed_different'] is True and len(h['figures_changed']) == 1


def test_a_pdf_2_edit_stops_for_a_person_before_any_folder_is_made(tmp_path):
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    pdf = pikepdf.open(swap_image(out, tmp_path / 'e.pdf'))
    pdf.save(tmp_path / 'v2.pdf', min_version='2.0')
    pdf.save(tmp_path / 'shut.pdf', encryption=pikepdf.Encryption(owner='o', user=''))  # opens, but is protected
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            str(tmp_path / 'shut.pdf'),
            '--by',
            'Pat',
            '--note',
            'n',
            '--no-run',
        ]
    )
    assert r.returncode == 3 and "the edited file can't be brought back: the PDF is protected" in r.stderr
    r = no_run(P, tmp_path / 'v2.pdf')
    assert r.returncode == 3 and 'refused: the edited PDF is not supported yet: PDF 2.0' in r.stderr
    assert not os.path.exists(os.path.join(os.path.dirname(P), 'x'))


def test_pages_added_are_recorded(tmp_path):
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    pdf = pikepdf.open(out)
    pdf.add_blank_page(page_size=(432, 576))
    pdf.save(tmp_path / 'more.pdf')
    assert no_run(P, tmp_path / 'more.pdf').returncode == 0 and he_json(P)['pages'] == [1, 2]


def test_a_new_image_that_no_figure_holds_is_listed(tmp_path):
    base = figures_pdf(tmp_path / 'base.pdf')
    edited = figures_pdf(
        tmp_path / 'edited.pdf', colors=(b'\x00\xff\x00', b'\xff\x00\x00'), untag_first=True
    )  # new, untagged
    ch = handedit.changed(base, edited)
    assert len(ch['outside_figures']) == 1 and ch['outside_figures'][0]['page'] == 1 and ch['figures'] == []
    assert ch['figures_lost'] == [{'page': 1, 'alt': 'A blue square'}]


def test_a_batch_books_edited_copy_lands_in_runs_name_label(tmp_path):
    src, P = parent_run(tmp_path)
    B = tmp_path / 'runs' / 'batches' / 'b1' / 'book'
    shutil.copytree(P, B)
    (B.parent / 'summary.html').write_text('old')  # a batch dashboard, rebuilt with the copy (#98)
    out = os.path.join(B, json.load(open(B / 'record.json'))['document']['output'])
    assert no_run(str(B), swap_image(out, tmp_path / 'e.pdf'), label='fromb').returncode == 0
    assert (tmp_path / 'runs' / 'book' / 'fromb' / '_handedit' / 'hand_edit.json').exists()
    assert not (tmp_path / 'runs' / 'batches' / 'b1' / 'fromb').exists()
    summ = (B.parent / 'summary.html').read_text(encoding='utf-8')
    assert 'Edited copy: fromb (not started)' in summ
    assert '<strong>fromb</strong>' in (B / 'review.html').read_text(encoding='utf-8')


def test_the_same_import_again_carries_on_and_another_file_is_refused(tmp_path):
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    e1 = swap_image(out, tmp_path / 'e1.pdf')
    assert no_run(P, e1).returncode == 0
    r = no_run(P, e1)
    assert r.returncode == 0 and 'already in place' in r.stdout
    e2 = swap_image(out, tmp_path / 'e2.pdf', word=True)
    r = no_run(P, e2)
    assert r.returncode == 1 and 'already exists for another file or mode' in r.stderr


def test_reviewing_again_reads_the_hand_edit_from_the_record(tmp_path):
    from review import core

    R = tmp_path / 'run'
    (R / 'reviews').mkdir(parents=True)
    (R / 'record.json').write_text(
        json.dumps({'hand_edit': {'by': 'Pat', 'figures_changed': [{'page': 2, 'alt': 'old'}]}})
    )
    assert core.hand_edit_raw(str(R / 'reviews'))['by'] == 'Pat' and core.hand_edit(str(R / 'reviews'))[
        'figure_pages'
    ] == [2]
    assert core.hand_edit_raw(str(R)) is None  # only reviews/ falls back to the record


# ---- wording in a run with no AI call
def test_a_run_with_no_ai_call_never_credits_the_ai(tmp_path):
    from lib import glance as G
    from review import sessions as S

    g = {'ai_decisions': {'count': 1, 'reviewed': None, 'no_model': True}}
    assert S.from_label('ai', True) == 'the beginning (no AI call)' and S.from_label('ai') == "the AI's decisions"
    assert "'Decisions (no AI call)' if ad.get('no_model')" in open(os.path.join(PIPE, 'report_html.py')).read()
    assert '"Decisions (no AI call)" if ad.get("no_model")' in open(os.path.join(PIPE, 'lib', 'glance.py')).read()
    R = tmp_path / 'r'
    R.mkdir()
    (R / 'run.json').write_text(json.dumps({'no_model': 'x'}))
    assert S.no_model(str(R)) and not S.no_model(str(tmp_path))


# ---- no AI call means none at all: main's page readings (#49, read_pages.py) are never offered with DECIDE=none
def test_a_run_with_no_ai_call_reads_no_pages():
    sh_ = open(os.path.join(PIPE, 'run_api.sh'), encoding='utf-8').read()
    gate = next(
        l for l in sh_.splitlines() if l.startswith(('if [[ ${PAGE_READS} != off', 'elif [[ ${PAGE_READS} != off'))
    )  # an elif since #95
    assert '${DECIDE:-} != none' in gate
    assert (
        "'DECIDE': 'none', 'REVIEW': '1', 'PAGE_READS': 'off'"
        in open(os.path.join(PIPE, 'handedit.py'), encoding='utf-8').read()
    )


# ---- #144: a relative RUN_DIR (taken from where the command runs) applies to the working copy, as an absolute one does
def test_a_relative_run_dir_applies_to_the_working_copy(tmp_path):
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    edited = swap_image(out, tmp_path / 'edited.pdf')
    r = sh([sys.executable, 'handedit.py', 'import', P, edited, '--by', 'Pat', '--note', 'n', '--label', 'he1'])
    assert r.returncode == 0 and 'stopped for review' in r.stdout, r.stdout + r.stderr
    C = os.path.join(os.path.dirname(P), 'he1')
    assert sh([sys.executable, 'review_workorder.py', C, '--reviewer', 'Pat', '--note', 'n']).returncode == 0
    he = json.load(open(os.path.join(C, '_handedit', 'hand_edit.json')))
    rel = os.path.relpath(C, tmp_path) + '/'  # relative to the caller, with a trailing /
    r = sh(
        [
            'bash',
            os.path.join(PIPE, 'run_api.sh'),
            os.path.relpath(os.path.join(C, '_handedit', he['edited']['file']), tmp_path),
            'book',
            'he1',
        ],
        cwd=str(tmp_path),
        RUN_DIR=rel,
        OUT=os.path.basename(out),
        DECIDE='none',
    )  # never an AI request, even if R were not found
    assert r.returncode == 0 and 'sha256 mismatch' not in r.stdout + r.stderr, r.stdout + r.stderr
    assert f'done: {C}\n' in r.stdout  # R is absolute
    rec = json.load(open(os.path.join(C, 'record.json'), encoding='utf-8'))
    assert rec['document']['pipeline_input']['file'] == '_handedit/input.pdf'


def with_blank_page(src, dst, at=0, text='Added by hand'):
    """A copy of src with one new page (a line of text, no tags, no pictures) put in at index `at`."""
    import pikepdf

    with pikepdf.open(src) as pdf:
        font = pdf.pages[0].obj.Resources.Font
        pdf.pages.insert(
            at,
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Page,
                    MediaBox=[0, 0, 432, 576],
                    Resources=pikepdf.Dictionary(Font=font),
                    Contents=pikepdf.Stream(pdf, f'BT /F1 11 Tf 72 500 Td ({text}) Tj ET'.encode('latin-1')),
                )
            ),
        )
        pdf.save(dst)
    return str(dst)


def test_a_page_added_in_front_does_not_make_every_later_figure_a_changed_one(tmp_path):
    """#195: the pictures and text of each edited page are compared with the earlier page it is, not the one with its number."""
    base = figures_pdf(tmp_path / 'a.pdf')
    edited = with_blank_page(figures_pdf(tmp_path / 'b.pdf', shuffle=True), tmp_path / 'c.pdf')
    ch = handedit.changed(base, edited)
    assert ch['pages'] == [1, 2] and ch['page_map'] == {
        'before': 1,
        'after': 2,
        'added': [1],
        'removed': [],
        'place': [],
    }
    assert ch['figures'] == [] and ch['figures_lost'] == [] and ch['text_pages'] == []
    assert [i['page'] for i in ch['new_images']] == [] and ch['removed_images'] == []


def test_a_changed_image_on_a_page_that_moved_is_still_found(tmp_path):
    base = figures_pdf(tmp_path / 'a.pdf')
    edited = with_blank_page(
        figures_pdf(tmp_path / 'b.pdf', colors=(b'\x00\xff\x00', b'\xff\x00\x00'), shuffle=True), tmp_path / 'c.pdf'
    )
    ch = handedit.changed(base, edited)
    assert [f['page'] for f in ch['figures']] == [2] and [i['page'] for i in ch['new_images']] == [
        2
    ]  # the edited page it is on now


def test_a_page_removed_is_not_a_lost_figure(tmp_path):
    base = with_blank_page(
        figures_pdf(tmp_path / 'a.pdf'), tmp_path / 'a2.pdf', at=1, text='A second page'
    )  # the figures stay on page 1
    ch = handedit.changed(base, figures_pdf(tmp_path / 'b.pdf', shuffle=True))
    assert ch['page_map']['removed'] == [2] and ch['figures_lost'] == [] and ch['figures'] == []


@pytest.mark.parametrize(
    'n, said',
    [
        (
            1,
            '**none written: write it** (1 of 2 figures on this page left without alt text by Kim on December 25, 2026)',
        ),
        (2, '**none written**: left without alt text by Kim on December 25, 2026'),
    ],
)
def test_a_figure_is_said_to_be_left_only_when_every_figure_of_its_page_is(tmp_path, n, said):  # 337r1
    src, P = parent_run(tmp_path)
    out = os.path.join(P, json.load(open(os.path.join(P, 'record.json')))['document']['output'])
    pdf = pikepdf.open(out)
    for name in ('/Im1', '/Im2'):
        pdf.pages[0].Resources.XObject[name].write((b'\x00\xff\x00' if name == '/Im2' else b'\xff\xff\x00') * 4)
    pdf.save(tmp_path / 'edited.pdf')
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            str(tmp_path / 'edited.pdf'),
            '--by',
            'Pat',
            '--note',
            'two new pictures',
            '--label',
            'he1',
        ]
    )
    assert r.returncode == 0, r.stdout + r.stderr
    C = os.path.join(os.path.dirname(P), 'he1')
    ts = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))['hand_edit']['targets']
    assert len(ts) == 2
    assert sh([sys.executable, 'review_workorder.py', C, '--reviewer', 'Pat', '--note', 'test file']).returncode == 0
    row = lambda t: {
        'kind': 'alt',
        'target': t['target'],
        'page': 1,
        'sha': 's',
        'id': f'add:alt:{t["target"]}',
        'by': 'Kim',
        'on': '2026-12-25',
    }
    rv = os.path.join(C, 'review.json')
    v = json.load(open(rv, encoding='utf-8'))
    v['left_as_is'] = [row(t) for t in ts[:n]]
    json.dump(v, open(rv, 'w', encoding='utf-8'))
    r = sh(
        ['bash', 'run_api.sh', os.path.join(C, '_handedit', he_json(P, 'he1')['edited']['file']), 'book', 'he1'],
        RUN_DIR=C,
        OUT=os.path.basename(out),
    )
    assert r.returncode == 0, r.stdout + r.stderr
    md = open(os.path.join(C, 'review.md'), encoding='utf-8').read()
    rows = [l for l in md.splitlines() if l.startswith('| PDF 1 | "A ')]
    assert len(rows) == 2, rows
    assert all(l.endswith(f'| {said} |') for l in rows), rows
