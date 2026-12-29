"""#227 (181c): contents items that appear to hold several entries (lib/structrows.py crowded()): found from the page numbers their
printed lines end with, counted in "Structure to check", or with the AI's own deferral about the contents pages. Synthetic."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import structrows as SR, topics
from test_structrows import cite, cite_range, glyphs


def items(*texts, page=7, npages=300):
    """crowded() over items printed one under the other; each text is one item, its lines parted by "/ "."""
    cs, y = [], 100
    for n, t in enumerate(texts):
        for ln in t.split(' / '):
            cs += [((n, 0), page, c) for c in glyphs(ln, 72, y, n)]
            y += 14
    return SR.crowded(cs, npages)


# ---------------------------------------------------------------- the rule
def test_an_item_with_several_entries_is_found_and_one_with_one_entry_is_not():
    assert items('The Harbor 1 / The Road 25 / The Hill 47') == [{'page': 7, 'entries': 3}]
    assert items('The Harbor 1', 'The Road 25', 'A long title that runs over / two printed lines 47') == []


def test_two_entries_in_rising_order_are_enough():
    assert items('The Harbor 1 / The Road 25') == [{'page': 7, 'entries': 2}]
    assert items('The Harbor 9 / The Road 3 / The Hill 12') == [
        {'page': 7, 'entries': 2}
    ]  # another line may break the order
    assert items('The Harbor 25 / The Road 9') == []  # none rises
    assert items('Maps 25 / Tables 25') == [{'page': 7, 'entries': 2}]  # two entries on one page


def test_roman_page_numbers_come_before_arabic_ones():
    assert items('Preface ix / Introduction 1') == [{'page': 7, 'entries': 2}]
    assert items('The Harbor 1 / Preface ix') == []


def test_dot_leaders_and_characters_drawn_out_of_order():
    assert items('The Harbor . . . . 1 / The Road ...... 25') == [{'page': 7, 'entries': 2}]
    cs = [('i', 7, c) for c in reversed(glyphs('The Harbor 1', 72, 100, 0) + glyphs('The Road 25', 72, 114, 0))]
    assert SR.crowded(cs, 300) == [{'page': 7, 'entries': 2}]


def test_a_number_that_belongs_to_the_word_before_it():
    """#227 (273, D32): "Volume 2" is no page number. After everyday words the order of the page numbers around it decides."""
    page = lambda t: SR.entry_page(t, 300)
    assert [page(t) for t in ('The Journals, Volume 2', 'Letters, Vol. 3', 'Highway No. 1', 'Letters, vols. 3')] == [
        None
    ] * 4
    assert page('The Journals, Volume 2 45') == (1, 45) == page('Volume Two of the Letters 45') and page(
        'No Way Home 12'
    ) == (1, 12)
    assert items('The Journals, Volume 2 / and the Letters 45') == []
    assert items('The Harbor 30', 'The Journals, Part 2 / and the Letters 45') == []  # 2 comes after 30: no page
    assert items('The Harbor 30', 'Reading the Map 38 / The Hill 45') == [{'page': 7, 'entries': 2}]  # it fits: a page
    assert (
        items('The Harbor 30 / The Final Act 212', 'The Hill 45')
        == []
        != items('The Harbor 30 / The Final Act 40', 'The Hill 45')
    )
    assert items('The Hill 210 / The Final Act 212', 'Map of the Bay 5') == [
        {'page': 7, 'entries': 2}
    ]  # another list starts after it
    assert items('The Hill 210', 'The Good Book 3 / Map of the Bay 5') == [{'page': 7, 'entries': 2}]  # and before it


def test_letters_read_for_digits_beside_a_digit():
    page = lambda t: SR.entry_page(t, 300)
    assert [page(t) for t in ('Coming Home l2', 'The Voyage 1O4', 'Return I5', 'The Bay .....3O')] == [
        (1, 12),
        (1, 104),
        (1, 15),
        (1, 30),
    ]
    assert (
        page('Apollo') is None
        and page('Life on Oahu Part II') is None
        and page('Preface xi') == (0, 11)
        and page('Model T4 lO') is None
    )


def test_what_is_no_entry():
    assert items('Chapter 3 / The Harbor 25') == [] == items('Contents 7 / The Harbor 25')  # a label; the running head
    assert items('The Winter of 1941 / and the Spring After 45') == []  # a year no page number reaches
    assert items('12 / The Harbor 25') == [] == items('Part 2 / The Harbor 25')


def test_an_item_over_two_pages_is_listed_once_where_it_starts():
    cs = [('i', 7, c) for c in glyphs('The Harbor 1', 72, 600, 0)] + [
        ('i', 8, c) for c in glyphs('The Road 25', 72, 90, 0)
    ]
    assert SR.crowded(cs, 300) == [{'page': 7, 'entries': 2}] and SR.crowded([], 300) == []


def test_the_known_false_alarm_and_the_known_miss():
    """Stated in docs/work-order.md: a wrapped title whose first line ends in a small number is listed; page numbers recognized as
    letters are missed."""
    assert items('Apollo 13 / and the Letters 45') == [{'page': 7, 'entries': 2}]
    assert items('The Harbor I / The Road S4 / The Hill IO$') == []


# ---------------------------------------------------------------- one row, never counted twice
F = {'items': [{'page': 6, 'entries': 4}, {'page': 6, 'entries': 2}, {'page': 7, 'entries': 3}]}
AI = {'what': 'The contents entries run together.', 'why': 'Rebuild them.', 'topic': 'Headings and Contents'}


def row(found, deferrals=()):
    out, _ = SR.rows(
        dict({'heads': []}, **found),
        [],
        [],
        cite,
        cite_range,
        frozenset(),
        SR.contents_said(found, deferrals),
        SR.contents_said(found, deferrals, 'items'),
    )
    return [(r['what'], r['pages']) for r in out]


ALONE = [('Structure to check: contents entries that appear to hold several entries (3 on PDF 6, PDF 7)', [6, 7])]


def test_the_row_and_its_topic():
    assert row(F) == ALONE and topics.for_exec(ALONE[0][0]) == 'Headings and Contents'
    both = row(dict(F, contents=[5]))
    assert (
        both
        == [
            (
                'Structure to check: contents page not tagged as contents (PDF 5); contents entries that appear to '
                'hold several entries (3 on PDF 6, PDF 7)',
                [5, 6, 7],
            )
        ]
        and topics.for_exec(both[0][0]) == 'Headings and Contents'
    )  # one row for both
    assert (
        topics.for_exec(ALONE[0][0] + '; possible heading tagged as a paragraph (PDF 9)') == 'Tags and Structure'
    )  # not only the contents
    assert row({'heads': []}) == []  # a run verified before this check


def test_a_deferral_about_the_contents_pages_takes_its_pages():
    assert row(F, [dict(AI, pages=[6, 7])]) == [] == row(F, [dict(AI, page_range=[5, 8])])
    assert row(F, [dict(AI, pages=[7])]) == [
        ('Structure to check: contents entries that appear to hold several entries (2 on PDF 6)', [6])
    ]
    assert row(F, []) == ALONE  # taken out in review: counted again


def test_a_deferral_about_something_else_on_the_page_does_not():
    other = dict(
        AI,
        what='The scanned text has recognition errors.',
        why='A contents entry is misread.',
        topic='OCR and Text',
        pages=[6, 7],
    )
    assert row(F, [other]) == ALONE == row(F, [dict(other, topic='Headings and Contents')])
    assert SR.page_notes(F, [other]) == {}


def test_the_deferral_says_what_the_check_found():
    assert SR.page_notes(F, [dict(AI, pages=[6, 7])]) == {
        0: "The pipeline's check also found 3 contents entries that appear to hold several entries, on PDF 6–7."
    }
    assert SR.page_notes(F, [dict(AI, pages=[7])]) == {
        0: "The pipeline's check also found 1 contents entry that appears to hold several entries, on PDF 7."
    }
    both = dict(AI, what='Contents pages with no tagged text', pages=[6, 9])
    assert SR.page_notes(dict(F, page_state={'text': [[1, 8]], 'blank': [9]}), [both])[0].endswith(
        'has tagged text. '
        "The pipeline's check also found 2 contents entries that appear to hold several entries, on PDF 6."
    )


def test_the_report(tmp_path):
    from test_band_whole_lines import report

    f = {'items': [{'page': 1, 'entries': 4}]}
    (tmp_path / 'a').mkdir()
    md, rec = report(tmp_path / 'a', [], {}, {'structure_rules': f}, [dict(AI, pages=[1])])
    assert (
        "Rebuild them. The pipeline's check also found 1 contents entry that appears to hold several entries, on PDF 1. [PDF 1]"
        in md
    )
    assert 'Structure to check' not in md and not rec['apply'].get('deferred')
    (tmp_path / 'b').mkdir()
    md, rec = report(tmp_path / 'b', [], {}, {'structure_rules': f})
    assert [(d['what'], d['pages']) for d in rec['apply']['deferred']] == [
        ('Structure to check: contents entries that appear to hold several entries (1 on PDF 1)', [1])
    ]
