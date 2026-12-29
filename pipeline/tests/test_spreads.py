"""Tests for #130: detect_spreads() rejects single landscape pages and rotated portrait tables while keeping real spreads."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pikepdf
import intake


def _font():
    return pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )


def _add_page(pdf, content, size, rotate=0):
    d = pikepdf.Dictionary(
        Type=pikepdf.Name.Page,
        MediaBox=[0, 0, size[0], size[1]],
        Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=_font())),
        Contents=pikepdf.Stream(pdf, content.encode('latin-1')),
    )
    if rotate:
        d.Rotate = rotate
    pdf.pages.append(pikepdf.Page(d))


def _two_col(left_text='Left column text filling half', right_text='Right column text filling half', n=18):
    return ''.join(
        f'BT /F1 10 Tf 40 {550 - k * 24} Td ({left_text} {k + 1}) Tj ET\n'
        f'BT /F1 10 Tf 430 {550 - k * 24} Td ({right_text} {k + 1}) Tj ET\n'
        for k in range(n)
    )


def _spanning_line(
    y=575, text='A wide continuous title or running line that spans cleanly across the middle of the landscape page'
):
    return f'BT /F1 11 Tf 40 {y} Td ({text}) Tj ET\n'


def test_rotated_single_portrait_table_not_marked_as_spread(tmp_path):
    """#130: a portrait book (612x792) with a rotated 90-deg landscape table page (same portrait dims swapped) is not a spread."""
    p = str(tmp_path / 'rot_table.pdf')
    pdf = pikepdf.new()
    for _ in range(4):
        _add_page(pdf, 'BT /F1 11 Tf 72 700 Td (Normal portrait book page text.) Tj ET\n', (612, 792))
    # Rotated single table page: MediaBox is portrait 612x792 with /Rotate 90 -> displayed 792x612
    _add_page(pdf, _two_col(), (612, 792), rotate=90)
    # Also an explicit unrotated landscape page with portrait dims swapped (792x612) in a portrait book
    _add_page(pdf, _two_col(), (792, 612), rotate=0)
    pdf.save(p)
    assert intake.detect_spreads(p) is None


def test_single_landscape_page_with_spanning_line_not_marked_as_spread(tmp_path):
    """#130: a landscape page with two columns under a spanning heading is a single page, not a spread."""
    p = str(tmp_path / 'span_land.pdf')
    pdf = pikepdf.new()
    _add_page(pdf, _spanning_line() + _two_col(), (792, 612))
    pdf.save(p)
    assert intake.detect_spreads(p) is None


def test_single_landscape_book_with_plus_one_numbering_not_marked_as_spread(tmp_path):
    """#130: consecutive landscape pages numbered 10, 11, 12 (single-page +1 numbering) are not spreads."""
    p = str(tmp_path / 'plus1_land.pdf')
    pdf = pikepdf.new()
    for num in (10, 11, 12, 13):
        foot = f'BT /F1 9 Tf 720 20 Td ({num}) Tj ET\n'
        _add_page(pdf, foot + _two_col(), (792, 612))
    pdf.save(p)
    assert intake.detect_spreads(p) is None


def test_real_two_up_spreads_still_detected(tmp_path):
    """#130: real two-up spreads with paired printed page numbers (12-13, 14-15) still pass."""
    p = str(tmp_path / 'real_spread.pdf')
    pdf = pikepdf.new()
    for k in range(3):
        feet = f'BT /F1 9 Tf 180 20 Td ({12 + 2 * k}) Tj ET\nBT /F1 9 Tf 560 20 Td ({13 + 2 * k}) Tj ET\n'
        _add_page(pdf, feet + _two_col(), (792, 612))
    pdf.save(p)
    sp = intake.detect_spreads(p)
    assert sp is not None and sp['pages'] == [1, 2, 3]
    assert sp['printed'] == {1: '12–13', 2: '14–15', 3: '16–17'}


def test_real_spread_book_with_portrait_covers_of_swapped_size_kept(tmp_path):
    """#130 (review 04 H1): 1-2 portrait cover pages (612x792) in a spread book (792x612) must not drop the spreads."""
    p = str(tmp_path / 'spread_with_covers.pdf')
    pdf = pikepdf.new()
    for _ in range(2):
        _add_page(pdf, 'BT /F1 14 Tf 72 700 Td (Cover and Front Matter) Tj ET\n', (612, 792))
    for k in range(6):
        feet = f'BT /F1 9 Tf 180 20 Td ({10 + 2 * k}) Tj ET\nBT /F1 9 Tf 560 20 Td ({11 + 2 * k}) Tj ET\n'
        _add_page(pdf, feet + _two_col(), (792, 612))
    pdf.save(p)
    sp = intake.detect_spreads(p)
    assert sp is not None and sp['pages'] == [3, 4, 5, 6, 7, 8]
    assert sp['printed'] == {3: '10–11', 4: '12–13', 5: '14–15', 6: '16–17', 7: '18–19', 8: '20–21'}
