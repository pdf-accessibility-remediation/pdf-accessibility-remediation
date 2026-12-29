"""test_contrast.py: text contrast (WCAG 1.4.3, #226): lib/contrast_measure.py on made-up pages with known answers, the
states and words of lib/contrast.py, and the check through verify.py, the report and the app.

    python -m pytest tests/test_contrast.py -q

Synthetic PDFs only (contrastpdf.py), no model, nothing sent. The runs of run_api.sh make no AI request (DECIDE=none) with
veraPDF off and the network blocked.
"""

import os, re, sys, html, json, shutil, hashlib, subprocess
import pytest
import contrastpdf as P
from contrastpdf import text, box, pic, shade, contrast as ratio_of
from lib import contrast as C, contrast_measure as M, glance as G, sections as SEC
from test_figure_requests_run import env
import report_html as H

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
CYAN, NAVY = (0.4, 0.8, 0.95), (0, 0, 0.4)
BODY = ['The quick brown fox jumps over', 'the lazy dog and keeps running', 'until the evening comes around']


def sha(p):
    with open(p, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def pages(tmp_path, specs, name='a.pdf', **kw):
    """Each page of the PDF as measure_page returns it."""
    doc = M.pdfium.PdfDocument(P.build(tmp_path / name, specs, kw.pop('tagged', False)))
    return [M.measure_page(doc[i], **kw) for i in range(len(doc))]


def found(page):
    """{a run's letters without spaces: (result, ratio, limit)} of one measured page, drawn text and scanned words."""
    return {r['text']: (r['result'], r['ratio'], r['need']) for r in page['runs'] + page['scanned']}


def book(tmp_path, specs, **kw):
    return M.measure_book(P.build(tmp_path / 'b.pdf', specs), **kw)


def body(n=10, color=0):
    return '\n'.join(text(BODY[i % 3], y=640 - 20 * i, color=color) for i in range(n))


def scan_body(n=10, color=0):
    return [dict(t=BODY[i % 3], y=640 - 20 * i, color=color) for i in range(n)]


def ranges(ps):
    return 'PDF ' + ', '.join(f'{a}–{b}' if b > a else str(a) for a, b in C.runs_in(ps))


def row(con):
    return C.row(con, ranges)


# ------------------------------------------------------------------ drawn text: the limits
@pytest.mark.parametrize(
    'kw, result, need',
    [
        (dict(color=0), 'pass', 4.5),
        (dict(color=0.45), 'pass', 4.5),
        (dict(color=0.48), 'fail', 4.5),
        (dict(color=0.62), 'fail', 4.5),
        (dict(color=0.55, size=17.9), 'fail', 4.5),
        (dict(color=0.55, size=18), 'pass', 3),
        (dict(color=0.65, size=24), 'fail', 3),
        (dict(color=0.55, size=13.9, font='F2'), 'fail', 4.5),
        (dict(color=0.55, size=14, font='F2'), 'pass', 3),
        (dict(color=0.55, size=14), 'fail', 4.5),
        (dict(color=0.48, size=7), 'fail', 4.5),
        (dict(color=0.45, size=7), 'pass', 4.5),
    ],
)
def test_the_limits_by_size_and_weight(tmp_path, kw, result, need):
    got = found(pages(tmp_path, [text('words', **kw)])[0])['words']
    assert (got[0], got[2]) == (result, need) and got[1] == pytest.approx(ratio_of(kw['color'], 1), abs=0.05)


@pytest.mark.parametrize(
    'content, result, x',
    [
        (
            box((0.1, 0.35, 0.75)) + text('words', color=(0, 0, 0.5)),
            'fail',
            ratio_of((0, 0, 0.5), (0.1, 0.35, 0.75)),
        ),  # a tint
        (box(0) + text('words', color=1), 'pass', 21),
        (box(0.8) + text('words', color=1), 'fail', ratio_of(1, 0.8)),
        (shade('Pale') + text('words'), 'pass', None),
        (shade('Pale') + text('words', color=1), 'fail', None),  # a gradient
        (pic('Flat') + text('words'), 'pass', ratio_of(0, 200 / 255)),
        (pic('Flat') + text('words', color=0.5), 'fail', ratio_of(0.5, 200 / 255)),
        (pic('Check') + text('words', color=0.2), 'cant_tell', None),  # a picture that varies
        (text('words', gs='A40'), 'fail', ratio_of(0.6, 1)),
        (text('words', gs='A90'), 'pass', ratio_of(0.1, 1)),  # opacity
        (text('words') + box(1, gs='A90'), 'fail', ratio_of(0.9, 1)),  # a white veil over it
        (
            text('words', color=0.62) + 'q 0 G .6 w 60 698.5 m 480 698.5 l S Q',
            'fail',
            ratio_of(0.62, 1),
        ),  # its underline is no background
    ],
)
def test_the_background_and_the_ink_are_what_the_page_shows(tmp_path, content, result, x):
    got = found(pages(tmp_path, [content])[0])['words']
    assert got[0] == result and (x is None or got[1] == pytest.approx(x, abs=max(0.05, x / 100)))


def test_a_gradient_from_black_to_white_is_judged_per_letter(tmp_path):
    n = pages(tmp_path, [shade('Full') + text('black text across the whole of it here', size=20)])[0]['letters']
    assert n['fail'] and n['pass']


def test_text_in_nested_and_scaled_forms(tmp_path):
    a, b = pages(tmp_path, ['q 1 0 0 1 0 700 cm /Inner Do Q', 'q 1 0 0 1 0 700 cm /Nest Do Q'])
    for page, size in ((a, 12), (b, 6)):
        (r,) = page['runs']
        assert r['text'] == 'palewordsinaform' and r['result'] == 'fail' and r['size'] == size
        assert r['ratio'] == pytest.approx(ratio_of(0.62, 1), abs=0.05)


@pytest.mark.parametrize('turn', [0, 90, 180, 270])
def test_turned_and_cropped_pages(tmp_path, turn):
    lines = (
        text('dark')
        + text('pale', y=640, color=0.62)
        + box(NAVY, y=570)
        + text('sunk', y=580)
        + box(NAVY, y=510)
        + text('light', y=520, color=1)
        + text('outside', x=2, y=5, color=0.62)
    )
    (page,) = pages(tmp_path, [{'content': lines, 'rotate': turn, 'crop': [40, 30, 590, 780]}])
    assert {k: v[0] for k, v in found(page).items()} == {
        'dark': 'pass',
        'pale': 'fail',
        'sunk': 'fail',
        'light': 'pass',
    }  # and nothing of the text off the page


def test_text_that_cannot_be_seen_never_passes_or_fails(tmp_path):
    hidden = [
        text('unseen', mode=3),
        text('unseen', gs='A0'),
        text('unseen') + box(1),
        text('unseen') + pic('Flat'),
        'q 0 0 5 5 re W n ' + text('unseen') + ' Q',
    ]
    for page in pages(tmp_path, hidden):
        assert page['runs'] == [] and not set(page['letters']) - {'not_drawn'}
    (same,) = pages(tmp_path, [text('unseen', color=1)])
    assert same['runs'] == [] and same['letters'] == {'same_colour': 6}


def test_an_underscore_lying_on_an_underline_is_not_listed(tmp_path):
    con = book(tmp_path, [text('fill in ______ here') + 'q 0 G 1 w 60 698.6 m 480 698.6 l S Q' + '\n' + body()])
    assert con['state'] == 'passes' and con['below_limit'] == con['cant_tell'] == []


SPECS = (
    [text('dark'), text('pale', y=640, color=0.62), text('Fg,.;', y=600, size=9)],
    [box(NAVY) + text('sunk'), pic('Check', y=600) + text('over', y=610, color=0.2)],
    ['q 1 0 0 1 0 700 cm /Nest Do Q', text('faint', y=500, gs='A40')],
    [shade('Full') + text('black text across the whole of it')],
)


def test_tags_change_nothing(tmp_path):
    specs = [{'content': c} for c in SPECS]
    assert pages(tmp_path, specs) == pages(tmp_path, specs, 't.pdf', tagged=True)


def test_the_shortcut_changes_nothing(tmp_path):
    specs = [{'content': c} for c in SPECS]
    assert pages(tmp_path, specs) == pages(tmp_path, specs, shortcut=False)


# ------------------------------------------------------------------ scanned pages
@pytest.mark.parametrize('turn', [0, 90])
def test_a_colored_heading_in_a_scan(tmp_path, turn):
    (page,) = pages(tmp_path, [{'scan': [dict(t='CHAPTER', size=20, color=CYAN)] + scan_body(), 'rotate': turn}])
    assert page['runs'] == [] and [r['text'] for r in page['scanned']] == ['CHAPTER']
    (r,) = page['scanned']
    assert r['result'] == 'fail' and r['need'] == 3 and r['ratio'] == pytest.approx(ratio_of(CYAN, 1), abs=0.2)


@pytest.mark.parametrize(
    'spec',
    [
        {'scan': scan_body(color=0.6)},  # gray print
        {'scan': scan_body(), 'under': box((0.5, 0.75, 0.95), 60, 430, 420, 240)},  # a colored panel
        {
            'scan': [dict(t='HEADING', color=(0.2, 0.3, 0.6))],
            'under': box((0.55, 0.7, 0.9)),
        },  # colored text on it: out of scope, never listed
        {'scan': scan_body(), 'under': box((0.95, 0.88, 0.68), 0, 0, 612, 792)},  # yellowed paper
        {'scan': scan_body(), 'under': box((0.9, 0.3, 0.2), 100, 100, 200, 200)},  # a colored picture
    ],
)
def test_what_a_scan_never_lists(tmp_path, spec):
    (page,) = pages(tmp_path, [spec])
    assert page['runs'] == page['scanned'] == []


@pytest.mark.parametrize('t, listed', [('KOA', True), ('OX', False), ('1984', False)])
def test_the_shortest_scanned_word(tmp_path, t, listed):
    (page,) = pages(tmp_path, [{'scan': [dict(t=t, size=20, color=CYAN)] + scan_body()}])
    assert [r['text'] for r in page['scanned']] == ([t] if listed else [])


@pytest.mark.parametrize('t, listed', [('AB', True), ('A', False)])
def test_a_chinese_heading_in_a_scan(tmp_path, t, listed):
    (page,) = pages(tmp_path, [{'scan': [dict(t=t, size=24, color=CYAN, font='F3')] + scan_body()}])
    assert [(r['text'], r['result']) for r in page['scanned']] == ([('山川', 'fail')] if listed else [])


@pytest.mark.parametrize(
    'size, x, result',
    [
        (12, 4.2, 'fail'),
        (12, 4.4, 'cant_tell'),
        (12, 4.6, 'pass'),
        (15, 2.7, 'fail'),
        (15, 2.9, 'cant_tell'),
        (15, 4.4, 'cant_tell'),
        (15, 4.6, 'pass'),
        (18, 2.7, 'fail'),
        (18, 2.9, 'cant_tell'),
        (18, 3.1, 'pass'),
        (30, 1.2, 'cant_tell'),
    ],
)
def test_scan_limits_leave_room_for_noise(size, x, result):
    """OCR gives no weight: 14 to 18 pt is below only under the bold limit, and .2 under a limit is unclear."""
    assert C.scan_verdict(x, size)[0] == result


def test_a_scanned_word_between_14_and_18_points(tmp_path):
    color = (0.8, 0.35, 0.35)
    assert 3.4 < ratio_of(color, 1) < 4.2
    (page,) = pages(tmp_path, [{'scan': [dict(t='SECTION', size=16, color=color)] + scan_body()}])
    assert found(page)['SECTION'][0] == 'cant_tell'


def test_a_very_large_page_is_not_rendered_past_the_limit(tmp_path, monkeypatch):
    """The scale goes down with the page, and the colored words are still found with it."""
    drawn = []
    shot = M.shot
    monkeypatch.setattr(M, 'shot', lambda page, scale: drawn.append(scale) or shot(page, scale))
    monkeypatch.setattr(M, 'READ_PX', 612 * 792 / 4)  # as if a normal page were far too large
    doc = M.pdfium.PdfDocument(
        P.build(tmp_path / 'a.pdf', [{'scan': [dict(t='CHAPTER', size=60, color=CYAN)] + scan_body(6)}])
    )
    ch = M.colours(doc[0])
    assert drawn[-1] == 0.5 == M.scan_scale(M.FIND, 612, 792) and ch.size <= M.READ_PX * 1.02
    assert [r['text'] for r in M.measure_page(doc[0])['scanned']] == ['CHAPTER']
    monkeypatch.undo()
    assert (
        M.scan_scale(M.FIND, 612, 792) == M.FIND
        and M.scan_scale(M.FIND, 14400, 14400) * 14400 <= M.READ_PX**0.5 * 1.001
    )


# ------------------------------------------------------------------ the book's state
SCAN = {'scan': scan_body()}


def test_a_clean_book_passes_and_names_what_was_not_measured(tmp_path):
    con = book(tmp_path, [pic('Flat', 0, 0, 612, 792)] + [body()] * 11)
    assert con['state'] == 'passes' and con['pages']['measured'] == 11 and con['pages']['with_content'] == 12
    assert row(con) == ('OK', 'none found on the 11 pages measured · 1 page not measured: PDF 1 is only a picture')
    e = C.evidence({'verify': {'contrast': con}})
    assert e['label'] == 'Passed' and '1 page was not measured: 1 is only a picture.' in e['text']


@pytest.mark.parametrize(
    'specs, content',
    [
        ([pic('Flat', 0, 0, 612, 792)], 1),
        ([''], 0),
        ([body()] + [SCAN] * 10, 11),
        (
            [{**SCAN, 'content': text('Downloaded from the library', y=20, size=8)}] * 3,
            3,
        ),  # one drawn line on every scanned page
        ([body()] * 11 + [SCAN] * 9, 20),  # 55% drawn, 45% scanned
    ],
)
def test_a_book_mostly_not_measured_never_passes(tmp_path, specs, content):
    con = book(tmp_path, specs)
    r, detail = row(con)
    assert con['state'] == 'not_measurable' and con['pages']['with_content'] == content and r == 'Not Checked'
    assert detail == (
        'most of this book is scanned or pictures; black and gray scanned text is not measured'
        if content
        else 'there is no text to measure'
    )
    assert C.evidence({'verify': {'contrast': con}})['label'] == 'Not Checked' and not G.needs_look(r, C.ROW)


def test_a_page_mostly_picture_needs_fifty_letters(tmp_path):
    few, many = (
        pic('Flat', 0, 0, 612, 600) + text('Caption of the plate'),
        pic('Flat', 0, 0, 612, 600) + text(BODY[0] + ' ' + BODY[1], y=700),
    )
    con = book(tmp_path, [few, many])
    assert con['pages']['not_measurable']['mostly_picture'] == [1] and con['pages']['measured'] == 1


FOOTER = text(
    'Downloaded from the library of the university on the first day of the month, 2026', y=20, size=8
)  # over 50 letters


def test_ocr_text_under_the_page_picture_is_not_measured(tmp_path):
    """Some scans keep their OCR text as normal text under the picture: covered letters count like invisible ones."""
    con = book(tmp_path, [body(20) + '\n' + pic('Flat', 0, 0, 612, 792) + FOOTER] * 5)
    assert con['letters']['not_visible']['covered'] > con['letters']['passes'] > 5 * 50 and con['pages'][
        'not_measurable'
    ]['scanned'] == [1, 2, 3, 4, 5]
    assert (
        con['state'] == 'not_measurable'
        and row(con)[0] == 'Not Checked'
        and C.evidence({'verify': {'contrast': con}})['label'] == 'Not Checked'
    )


@pytest.mark.parametrize(
    'n, said',
    [
        (5, '5 pages are mostly pictures; only their printed text was measured'),
        (1, '1 page is mostly a picture; only its printed text was measured'),
    ],
)
def test_measured_pages_that_are_mostly_pictures_are_named(tmp_path, n, said):
    con = book(tmp_path, [pic('Flat', 0, 0, 612, 792) + FOOTER] * n + [body()])
    assert con['state'] == 'passes' and con['pages']['printed_only'] == list(range(1, n + 1))
    assert row(con) == (
        'OK',
        f'none found on the {n + 1} pages measured · '
        + said.replace('5 pages', 'PDF 1–5').replace('1 page ', 'PDF 1 '),
    )
    assert said + '.' in C.evidence({'verify': {'contrast': con}})['text']
    con['not_listed']['strays'].update(below_limit=1, pages=[1])  # something to list: the section names them too
    assert any(said.split('; ')[1] in l for l in C.section(con, ranges, lambda t, **k: t))
    del con['pages']['printed_only']
    assert row(con)[1].startswith(f'none found on the {n + 1} pages measured · 1 stray')  # an older record


def test_the_section_gives_every_page_that_is_mostly_a_picture(tmp_path):
    con = book(tmp_path, [pic('Flat', 0, 0, 612, 792) + FOOTER, body()] * 5 + [text('A pale line', color=0.62)])
    assert any('PDF 1, 3, 5, 7, 9 are mostly pictures' in l for l in C.section(con, ranges, lambda t, **k: t)), (
        C.section(con, ranges, lambda t, **k: t)
    )
    assert 'PDF 1, 3, 5' in C.printed_only(con, ranges) and '9' not in C.printed_only(
        con, ranges
    )  # the row keeps the first three


def test_covered_letters_are_named_in_the_section(tmp_path):
    con = book(tmp_path, [text('unseen') + box(1) + '\n' + body()] * 2)
    assert con['state'] == 'passes' and C.has_section(con)
    L = C.section(con, ranges, lambda t, **k: t)
    assert (
        '- 12 letters are covered, cut off or fully transparent and cannot be seen.' in L
        and '- Text inside pictures and in form fields is not measured.' in L
    )
    con['letters']['not_visible']['covered'] = 0
    assert not C.has_section(con)


def breaks_on(*bad):
    def page_of(page, shortcut):
        breaks_on.n += 1
        if breaks_on.n in bad:
            raise ValueError('broken page')
        return M.measure_page(page, shortcut)

    breaks_on.n = 0
    return page_of


def test_a_page_that_cannot_be_read(tmp_path):
    con = book(tmp_path, [body()] * 12, page_of=breaks_on(3))
    assert (
        con['state'] == 'cant_tell'
        and con['pages']['not_measurable']['error'] == [3]
        and con['errors'] == {'3': 'ValueError: broken page'}
    )
    assert row(con) == ('CHECK', 'none below the limit · 1 page could not be read by the check')
    assert C.item_text(con) == 'Text contrast: 1 page could not be checked' and C.unclear_pages(con) == [3]
    e = C.evidence({'verify': {'contrast': con}})
    assert e['label'] == 'Requires a Person' and e['text'].endswith('1 page could not be read by the check.')


UNCLEAR = pic('Check', y=690) + text('unclear words', color=0.2) + '\n' + body()


def test_page_errors_and_unclear_text_together(tmp_path):
    con = book(tmp_path, [UNCLEAR] + [body()] * 11, page_of=breaks_on(3, 4))
    assert row(con) == (
        'CHECK',
        'none below the limit · contrast is unclear on 1 page · 2 pages could not be read by the check · ' + C.LOW,
    )  # 10 of 12
    assert (
        C.item_text(con) == 'Text whose contrast could not be determined (1 text style); 2 pages could not be checked'
    )
    t = C.evidence({'verify': {'contrast': con}})['text']
    assert (
        'could not decide on 1 page.' in t
        and '2 pages could not be read by the check.' in t
        and t.endswith('Most of this book was not measured.')
    )


@pytest.mark.parametrize(
    'first, state', [(UNCLEAR, 'cant_tell'), (text('pale words', color=0.62) + '\n' + body(), 'below_limit')]
)
def test_low_coverage_is_said_in_every_state(tmp_path, first, state):
    con = book(tmp_path, [first] + [SCAN] * 5)
    assert con['state'] == state
    assert (
        row(con)[0] == 'CHECK'
        and row(con)[1].endswith(C.LOW)
        and C.evidence({'verify': {'contrast': con}})['text'].endswith('Most of this book was not measured.')
    )
    assert any(
        'Most of this book was not measured: 1 of 6 pages' in l for l in C.section(con, ranges, lambda t, **k: t)
    )


# ------------------------------------------------------------------ letters counted without an entry
def test_the_end_of_a_real_word_in_small_capitals_and_a_drop_capital_are_listed(tmp_path):
    one = text('O', size=18, color=0.55) + text(
        'NE', x=87, size=12, color=0.55
    )  # the same gray: large passes, small does not
    drop = text('T', y=560, size=40, color=0.75) + text('he story begins here', x=100, y=560)
    con = book(tmp_path, [one + '\n' + body(5), drop + '\n' + body(5)])
    assert {(e['pages'][0], e['letters']) for e in con['below_limit']} == {(1, 2), (2, 1)} and con['not_listed'][
        'strays'
    ]['pages'] == []


STRAY = text('the last wor') + text('d', x=133.7, color=0.7) + '\n' + body(5)  # the "d" touches the "r"


def test_a_stray_letter_is_counted_not_listed(tmp_path):
    con = book(tmp_path, [STRAY] + [body()] * 9)
    assert con['state'] == 'passes' and con['not_listed']['strays'] == {'below_limit': 1, 'cant_tell': 0, 'pages': [1]}
    assert row(con) == (
        'OK',
        'none found on the 10 pages measured · 1 stray letter below the limit, not counted as text',
    )
    assert C.has_section(con) and any(
        '1 stray letter beside text that passes is below the limit and is not listed above: PDF 1.' in l
        for l in C.section(con, ranges, lambda t, **k: t)
    )


@pytest.mark.parametrize('n, listed', [(2, False), (3, True)])
def test_stray_letters_on_more_than_two_pages_are_listed(tmp_path, n, listed):
    con = book(tmp_path, [STRAY] * n + [body()] * 7)
    assert con['state'] == ('below_limit' if listed else 'passes')
    assert [e['pages'] for e in con['below_limit']] == ([[1, 2, 3]] if listed else []) and con['not_listed']['strays'][
        'pages'
    ] == ([] if listed else [1, 2])


PALE, LINK = (0.55, 0.8, 1), (0.2, 0.55, 1)


@pytest.mark.parametrize(
    't, kw',
    [
        (None, dict(color=PALE)),
        (None, dict(color=LINK)),
        ('of', dict(color=PALE)),
        ('AB', dict(color=PALE, font='F3')),
        ('128', dict(color=PALE)),
    ],
)
@pytest.mark.parametrize('n', [1, 5])
def test_pale_note_numbers_and_short_words_are_listed(tmp_path, t, kw, n):
    """Raised note numbers 1 to 12 (None) touching the word before them, and short words with a space on each side."""
    page = ''
    for i in range(12):
        y = 700 - 24 * i
        page += text('the last word', y=y)
        page += (
            text(str(i + 1), x=145, y=y + 4, size=8, **kw)
            if t is None
            else text(t, x=148, y=y, **kw) + text('and the rest', x=176, y=y)
        )
    con = book(tmp_path, [page] * n)
    assert con['state'] == 'below_limit' and row(con)[0] == 'CHECK' and con['not_listed']['strays']['pages'] == []
    assert (
        sum(e['letters'] for e in con['below_limit'])
        == n * (15 if t is None else 12 * len(t))
        == con['letters']['below_limit']
    )


@pytest.mark.parametrize(
    'line, stray',
    [
        (
            text(r'the last \(') + text('a', x=118.2, color=0.7) + text(r'\)', x=125),
            False,
        ),  # its own bracket: a word below the limit
        (
            text(r'the last \(') + box(0.35, 118, 695, 3.2, 14) + text('a', x=118.2, color=0.3) + text(r'\)', x=125),
            True,
        ),  # unclear: part of its brackets
        (text('the last 1') + text('a', x=120.8, color=0.7), False),
        (text('ABC', font='F3') + text('a', x=96.5, color=0.7), False),
    ],
)
def test_what_a_stray_letter_must_touch(tmp_path, line, stray):
    a, b = pages(tmp_path, [line])[0]['runs'][:2]
    assert b['text'] == 'a' and b['ids'] == [a['ids'][-1] + 1]  # they touch
    con = book(tmp_path, [line + '\n' + body(5)])
    assert con['not_listed']['strays']['pages'] == ([1] if stray else []) and len(con['below_limit']) == (
        0 if stray else 1
    )


def test_a_pale_short_word_before_a_dark_comma_is_listed(tmp_path):
    con = book(
        tmp_path, [text('the last') + text('of', x=118, color=0.7) + text(', and the rest', x=128) + '\n' + body(5)]
    )
    assert (
        con['state'] == 'below_limit'
        and con['below_limit'][0]['letters'] == 2
        and con['not_listed']['strays']['pages'] == []
    )


def test_separators_are_counted_not_listed(tmp_path):
    con = book(tmp_path, [text('Home') + text('|', x=120, color=0.7) + text('Index', x=140) + '\n' + body()] * 3)
    assert con['state'] == 'passes' and con['not_listed']['separators'] == {
        'below_limit': 3,
        'cant_tell': 0,
        'pages': [1, 2, 3],
    }
    assert con['below_limit'] == [] and '3 separator marks below the limit, not counted as text' in row(con)[1]


def test_like_text_is_one_entry_with_its_pages_and_an_example(tmp_path):
    con = book(
        tmp_path,
        [text('A pale line', y=400, color=0.62) + '\n' + body(5)] * 3
        + [text('Large and pale', y=400, size=24, color=0.7) + '\n' + body(5)],
    )
    a, b = con['below_limit']
    assert (a['pages'], a['required'], b['pages'], b['required']) == ([4], 3, [1, 2, 3], 4.5)
    assert b['example'] == {'page': 1, 'text': 'A pale line'} and b['letters'] == 27
    L = C.section(con, ranges, lambda t, **k: t)
    assert '- Other text, gray on white: 2.67 to 1, requires 4.5 to 1. For example "A pale line". PDF 1–3.' in L, L
    assert any('requires 3 to 1 (large text). For example "Large and pale". PDF 4.' in l for l in L)


# ------------------------------------------------------------------ words
def test_a_ratio_is_never_rounded_up():
    assert (
        C.show_ratio(2.996) == '2.99'
        and C.show_ratio(4.4999) == '4.49'
        and C.show_ratio(3) == '3.00'
        and C.show_ratio(21) == '21.00'
    )


def test_long_page_lists_are_cut_outside_the_section():
    ps = list(range(1, 60, 2))
    assert C.short_ranges(ps, ranges) == 'PDF 1, 3, 5, 7, 9, 11, 13, 15, 17, 19 and 20 more pages'
    assert C.short_ranges(ps[:10], ranges) == 'PDF 1, 3, 5, 7, 9, 11, 13, 15, 17, 19'


def con_of(measured=10, content=10, below=(), unclear=(), error=(), **letters):
    """A made-up result: the pages of its one entry of each kind."""

    def e(ps, x):
        return (
            [
                {
                    'source': 'drawn',
                    'kind': 'other',
                    'ratio': x,
                    'ratio_highest': x,
                    'required': 4.5,
                    'ink': [160] * 3,
                    'background': [255] * 3,
                    'letters': 9,
                    'pages': list(ps),
                    'example': {'page': ps[0], 'text': 'Pale words'},
                }
            ]
            if ps
            else []
        )

    c = {
        'schema': C.SCHEMA,
        'state': None,
        'tool': {},
        'seconds': 1.0,
        'letters': {
            'passes': 900,
            'below_limit': 0,
            'cant_tell': 0,
            'not_visible': {'covered': 0, 'same_color': 0, 'same_color_pages': []},
        },
        'pages': {
            'total': content,
            'with_content': content,
            'measured': measured,
            'not_measurable': {
                'picture_only': [],
                'mostly_picture': [],
                'hidden_text': [],
                'error': list(error),
                'scanned': list(range(measured + 1 + len(error), content + 1)),
            },
        },
        'below_limit': e(below, 2.6),
        'cant_tell': e(unclear, 3.1),
        'not_listed': {},
    }
    c['state'] = C.state(c)
    return c


NOT_RUN = {'schema': C.SCHEMA, 'not_run': 'the contrast check took longer than 900 s'}
OFF = {'schema': C.SCHEMA, 'not_run': 'turned off for this run (CONTRAST=off)', 'off': True}


@pytest.mark.parametrize(
    'con, state, label, words',
    [
        (con_of(), 'passes', 'Passed', 'found no low-contrast text on the 10 pages it measured'),
        (con_of(below=[2, 3]), 'below_limit', 'Requires a Person', 'found text below the contrast limit on 2 pages'),
        (
            con_of(unclear=[4]),
            'cant_tell',
            'Requires a Person',
            'found no text below the limit, but could not decide on 1 page',
        ),
        (con_of(measured=9, error=[10]), 'cant_tell', 'Requires a Person', '1 page could not be read by the check'),
        (
            con_of(measured=1),
            'not_measurable',
            'Not Checked',
            'Most of this book is scanned or pictures, so its contrast was not measured',
        ),
        (NOT_RUN, 'not_run', 'Not Checked', 'The contrast check did not finish for this version'),
        (OFF, 'not_run', 'Not Checked', 'The contrast check was turned off for this version'),
        (None, 'no_result', 'Not Checked', 'This version was made before the contrast check was added'),
    ],
)
def test_evidence_for_the_evaluation_page(con, state, label, words):
    e = C.evidence({'verify': {'contrast': con} if con else {}, 'sections': []})
    assert (
        (e['state'], e['label'], e['section']) == (state, label, '')
        and e['label'] in C.LABELS
        and words in e['text']
        and 'Not Applicable' not in str(e)
    )


def test_a_record_without_a_result_is_read_safely():
    for rec in (None, {}, {'verify': None}, {'verify': {'contrast': {}}}, {'verify': {'contrast': 'x'}}):
        assert C.of(rec) is None and C.evidence(rec)['state'] == 'no_result'


# ------------------------------------------------------------------ the process
def test_the_process_gives_the_same_result(tmp_path):
    p = P.build(tmp_path / 'a.pdf', [text('pale words', color=0.62) + '\n' + body()])
    before = sha(p)
    a, b = C.finish(C.start(p)), M.measure_book(p)
    a.pop('seconds')
    b.pop('seconds')
    assert a == json.loads(json.dumps(b)) and a['state'] == 'below_limit' and a['tool']['numpy'] and sha(p) == before


def test_a_check_that_does_not_finish_says_why(tmp_path, monkeypatch):
    p = P.build(tmp_path / 'a.pdf', [body()])
    bad = tmp_path / 'bad.pdf'
    bad.write_bytes(b'no pdf')
    assert 'the contrast check stopped (exit 1): ' in C.finish(C.start(str(bad)))['not_run']  # a crash
    job = C.start(p)
    job['t0'] -= 10_000  # the time limit
    real = job['proc'].wait

    def wait(timeout=None):
        if timeout is not None:
            raise subprocess.TimeoutExpired('x', timeout)
        return real()

    monkeypatch.setattr(job['proc'], 'wait', wait)
    monkeypatch.delenv('CONTRAST_TIMEOUT', raising=False)
    assert (
        C.finish(job, 1500)['not_run'] == 'the contrast check took longer than 3000 s'
        and job['proc'].poll() is not None
    )
    monkeypatch.setenv('CONTRAST', 'off')
    job = C.start(p)
    con = C.finish(job)
    assert 'proc' not in job and con == OFF
    assert row(con) == ('CHECK', 'not checked: turned off for this run (CONTRAST=off)') and G.needs_look(
        '**CHECK**', C.ROW
    )


@pytest.mark.parametrize(
    'set_, pages, most',
    [
        ('', 0, 900),
        ('0', 450, 900),
        ('', 451, 902),
        ('', 1467, 2934),
        ('60', 1467, 60),
        ('15m', 0, 900),
        ('15m', 1467, 2934),
        ('-5', 0, 900),
        ('1.5', 0, 900),
    ],
)  # not a whole number above 0: the default
def test_the_time_limit_grows_with_the_book_unless_one_is_set(monkeypatch, set_, pages, most):
    monkeypatch.setenv('CONTRAST_TIMEOUT', set_)
    assert C.time_limit(pages) == most


def test_a_wrong_time_limit_does_not_stop_the_app():
    r = subprocess.run(
        [sys.executable, '-c', 'from lib import contrast'],
        cwd=HERE,
        env=env(CONTRAST_TIMEOUT='15m'),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize('set_, most', [('', 900), ('60', 60), ('15m', 900), ('-5', 900), ('1.5', 900), ('0', 900)])
def test_a_wrong_verapdf_time_limit_is_read_as_the_default(monkeypatch, set_, most):
    import vera

    monkeypatch.setenv('VERAPDF_TIMEOUT', set_)
    assert vera.time_limit() == most


def test_a_full_disk_gives_not_checked(tmp_path, monkeypatch):
    def full(*a, **k):
        raise OSError(28, 'No space left on device')

    p = P.build(tmp_path / 'a.pdf', [body()])
    monkeypatch.setattr(C.tempfile, 'TemporaryFile', full)
    con = C.finish(C.start(p))
    assert 'No space left on device' in con['not_run'] and row(con)[0] == 'CHECK'


def test_the_process_stops_when_verify_stops_halfway(tmp_path):
    p = P.build(tmp_path / 'a.pdf', [body()] * 40)
    code = f'from lib import contrast; j = contrast.start({p!r}); print(j["proc"].pid, flush=True); raise SystemExit(3)'
    r = subprocess.run([sys.executable, '-c', code], cwd=HERE, capture_output=True, text=True, timeout=60)
    assert r.returncode == 3
    with pytest.raises(ProcessLookupError):
        os.kill(int(r.stdout), 0)


# ------------------------------------------------------------------ the count of what needs a person
@pytest.mark.parametrize(
    'result, needs',
    [('OK', False), ('Not Checked', False), ('CHECK', True), ('**CHECK**', True), ('Skipped', True), ('', True)],
)
def test_a_row_needs_a_look_unless_it_is_known_not_to(result, needs):
    assert G.needs_look(result, C.ROW) is needs
    assert not G.needs_look(result, next(iter(G.POINTER_ROWS)))
    secs = SEC.to_sections(
        ['## Automated Checks', '', '| Check | Result | Detail |', '|---|---|---|', f'| {C.ROW} | {result} | x |', '']
    )
    assert bool(H.need_items([dict(s, items=s['items']) for s in secs])) is needs


# ------------------------------------------------------------------ the whole pipeline, then each state through the report
def run_api(src, R, **kw):
    return subprocess.run(
        ['bash', 'run_api.sh', str(src), 'book', 'x'],
        cwd=HERE,
        env=env(RUN_DIR=R, INTAKE='off', DECIDE='none', LANG_TAGS='off', **kw),
        capture_output=True,
        text=True,
        timeout=600,
    )


def read(*p):
    with open(os.path.join(*map(str, p)), encoding='utf-8') as f:
        return f.read()


@pytest.fixture(scope='module')
def finished(tmp_path_factory):
    """A 24-page tagged book with pale text on PDF 2 and 3, through run_api.sh; its working files are kept."""
    d = tmp_path_factory.mktemp('contrast')
    pale = [text('A pale line', y=700, color=0.62)] + [body(4)]
    src = P.build(d / 'pale.pdf', [[body(4)], pale, pale] + [[body(4)]] * 21, tagged=True)
    before = sha(src)
    R = d / 'run'
    r = run_api(src, R, KEEP=1)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sha(src) == before and 'text contrast: CHECK: 1 text style below the limit on 2 pages' in r.stdout + r.stderr
    return R


def reported(finished, tmp_path, con):
    """The finished run reported again with this contrast result (None: a run made before the check)."""
    R = tmp_path / 'batch' / 'run'
    shutil.copytree(finished, R)
    rec = json.loads(read(R, 'record.json'))
    out = rec['document']['output']
    v = json.loads(read(R, out + '.verify.json'))
    v.pop('contrast')
    if con:
        v['contrast'] = con
    (R / (out + '.verify.json')).write_text(json.dumps(v))
    r = subprocess.run(
        [
            sys.executable,
            'report.py',
            str(R),
            str(R / '_audit'),
            '--keep',
            f'--pdf={out}',
            f'--from-record={R / "record.json"}',
        ],
        cwd=HERE,
        env=env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr
    H.summary_html(str(R.parent))
    rec = json.loads(read(R, 'record.json'))
    return R, rec, H.glance_of(str(R)), read(R, 'review.md'), read(R, 'review.html'), read(R.parent, 'summary.html')


def test_the_run_records_the_result_and_the_report_lists_it(finished):
    rec = json.loads(read(finished, 'record.json'))
    con = C.of(rec)
    assert con['state'] == 'below_limit' and con['below_limit'][0]['pages'] == [2, 3] and con['tool']['numpy']
    md = read(finished, 'review.md')
    assert f'| {C.ROW} | **CHECK** | 1 text style below the limit on 2 pages |' in md
    assert (
        re.search(r'### \d+\. Text Contrast\n', md)
        and '**Below the Limit**' in md
        and 'For example "A pale line"' in md
    )
    e = C.evidence(rec)
    assert (
        e['label'] == 'Requires a Person'
        and e['pages'] == [2, 3]
        and f'id="{e["section"]}"' in read(finished, 'review.html')
    )


@pytest.mark.parametrize(
    'con, result, item',
    [
        (con_of(24, 24), 'OK', None),
        (con_of(24, 24, below=list(range(1, 24, 2))), '**CHECK**', 'Text below the contrast limit (1 text style)'),
        (con_of(24, 24, below=[2], unclear=[5]), '**CHECK**', 'Text below the contrast limit (1 text style)'),
        (con_of(24, 24, unclear=[5]), '**CHECK**', 'Text whose contrast could not be determined (1 text style)'),
        (con_of(23, 24, error=[24]), '**CHECK**', 'Text contrast: 1 page could not be checked'),
        (
            con_of(3, 24, unclear=[5]),
            '**CHECK**',
            'Text whose contrast could not be determined (1 text style)',
        ),  # mostly scanned, one unclear word
        (con_of(1, 24), 'Not Checked', None),
        (NOT_RUN, '**CHECK**', 'Text contrast was not checked'),
        (None, 'Not Checked', None),
    ],
)
def test_each_state_through_the_report(finished, tmp_path, con, result, item):
    R, rec, g, md, page, summary = reported(finished, tmp_path, con)
    _, _, base, *_ = reported(finished, tmp_path / 'base', con_of(24, 24))
    assert f'| {C.ROW} | {result} | ' in md and 'unknown' not in re.search(rf'\| {re.escape(C.ROW)} .*', md)[0]
    mine = [x for x in g['issues'] if 'contrast' in x['text'].lower()]
    assert [x['text'] for x in mine] == ([item] if item else [])  # one item at most
    more = 1 if item else 0

    def total(g):
        return g['needs_person']['total']

    def needs(rec):
        return sum(map(len, H.need_items(rec['sections']).values()))

    assert (
        total(g) == total(base) + more == needs(rec) - len(g['joined']) and f'**Needs a person:** {total(g)} ' in md
    )  # the counts agree
    assert f'<td class="num" data-v="{total(g)}">' in summary
    assert (g['ready'], g['safety_ok'], [s['what'] for s in g['ship']]) == (
        base['ready'],
        base['safety_ok'],
        [s['what'] for s in base['ship']],
    )
    assert not any('contrast' in (s['what'] + s['text']).lower() for s in g['ship'])  # shipping does not look at it
    if item:
        assert mine[0]['rank'] == 2 and mine[0]['kind'] == 'check' and html.escape(item) in page
    marked = {int(p) for p, notes in g['page_notes'].items() if any('contrast' in n.lower() for n in notes)}
    assert marked == set(
        C.unclear_pages(con) if con and not con.get('not_run') else []
    )  # not the pages below the limit
    has = C.has_section(con)
    e = C.evidence(rec)
    assert bool(re.search(r'### \d+\. Text Contrast\n', md)) == has == bool(e['section']) and (
        not has or f'id="{e["section"]}"' in page
    )


def test_long_page_lists_stay_in_the_section(finished, tmp_path):
    ps = list(range(1, 25, 2))
    R, rec, g, md, *_ = reported(finished, tmp_path, con_of(24, 24, below=ps))
    (x,) = [x for x in g['issues'] if x['text'].startswith('Text below')]
    assert x['pages_text'].endswith(' and 2 more pages') and ', 23.' in next(
        l for l in md.splitlines() if l.startswith('- Other text, ')
    ).replace('PDF ', '')


def test_the_section_is_found_by_its_key_not_its_number(finished):
    rec = json.loads(read(finished, 'record.json'))
    (s,) = [s for s in rec['sections'] if s.get('key') == C.SECTION_KEY]
    s['anchor'] = '99-text-contrast'
    assert C.evidence(rec)['section'] == '99-text-contrast'


def test_a_run_made_before_the_check_keeps_its_totals(finished, tmp_path):
    """The stored report of an older run has no contrast row: nothing is added when it is read again."""
    rec = json.loads(read(finished, 'record.json'))
    rec['verify'].pop('contrast')
    for s in rec['sections']:
        s['items'] = [it for it in s['items'] if C.ROW not in it['text']]
    rec['sections'] = [s for s in rec['sections'] if s.get('key') != C.SECTION_KEY]
    assert (
        C.of(rec) is None
        and sum(map(len, H.need_items(rec['sections']).values()))
        == sum(map(len, H.need_items(json.loads(read(finished, 'record.json'))['sections']).values())) - 1
    )


def test_the_evaluation_page_shows_what_the_check_found(finished, tmp_path):
    from webapp import manualpage as MP

    st = MP.state(str(finished), 'book/x')
    assert st['contrast'] == C.evidence(json.loads(read(finished, 'record.json')))
    (it,) = [x for x in st['sections']['pac']['items'] if x['key'] == 'contrast']
    assert (
        it['hint'] == f'Requires a Person: {st["contrast"]["text"]}' and not st['sections']['pac']['draft']
    )  # shown, nothing selected


def test_a_version_applied_after_a_review_has_its_own_result(tmp_path):
    src = P.build(tmp_path / 'b.pdf', [[text('A pale line', color=0.62), body(4)]] * 2, tagged=True)
    R = tmp_path / 'run'
    r = run_api(src, R, REVIEW=1)
    assert 'stopped for review' in r.stdout, r.stdout + r.stderr
    assert not (R / 'record.json').exists()
    shutil.copy(R / 'workorder.json', R / 'workorder.ai.json')
    (R / 'review.json').write_text(
        json.dumps({'reviewer': 'Pat', 'date': '2026-12-21T10:00:00', 'method': 'review page', 'changes': []})
    )
    r = run_api(src, R)
    assert r.returncode == 0, r.stdout + r.stderr
    assert C.of(json.loads(read(R, 'record.json')))['below_limit'][0]['pages'] == [1, 2]


def test_verify_finishes_with_the_check_off(finished, tmp_path):
    rec = json.loads(read(finished, 'record.json'))
    out = tmp_path / 'o.pdf'
    shutil.copy(finished / rec['document']['output'], out)
    src = finished.parent / 'pale.pdf'
    r = subprocess.run(
        [sys.executable, 'verify.py', str(src), str(out)],
        cwd=HERE,
        env=env(CONTRAST='off'),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr
    v = json.loads(read(str(out) + '.verify.json'))
    assert v['contrast'] == OFF and v['pixel_pages_differing'] == []


# ------------------------------------------------------------------ numpy
def test_a_missing_numpy_stops_the_scripts_and_the_app(tmp_path, monkeypatch):
    (tmp_path / 'numpy.py').write_text('raise ImportError("No module named numpy")')
    src = P.build(tmp_path / 'a.pdf', [''])
    no = dict(PYTHONPATH=tmp_path)
    (tmp_path / 'list.txt').write_text(f'{src} book\n')
    for script, args in (('run_api.sh', [src, 'book', 'x']), ('batch_api.sh', [str(tmp_path / 'list.txt'), 'x'])):
        r = subprocess.run(
            ['bash', script, *args],
            cwd=HERE,
            env=env(RUNS_DIR=tmp_path / 'runs', AUTO=1, **no),
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert r.returncode == 1 and 'missing Python libraries' in r.stdout, r.stdout + r.stderr
    from webapp import checks

    monkeypatch.setattr(checks.config, 'child_env', lambda s: env(**no))
    (item,) = [x for x in checks.required_missing(checks.check(None)) if x['id'] == 'python']
    assert 'numpy' in item['detail']
    assert re.search(r'^numpy==\d', read(HERE, 'requirements.txt'), re.M)


def test_the_app_and_the_report_never_load_numpy():
    r = subprocess.run(
        [
            sys.executable,
            '-c',
            'import sys, report_html; from webapp import manualpage; from lib import contrast; sys.exit("numpy" in sys.modules)',
        ],
        cwd=HERE,
        env=env(),
    )
    assert r.returncode == 0
