"""Which pages of an existing OCR layer are looked at for text in Chinese, Japanese or Korean that the layer lacks (lib/layersample.py)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intake
from lib import layersample as L

STRONG = {'cn': 120, 'cd': 60, 'med60': 90, 'ln2': 20, 'n60': 120, 'd60': 60, 'han': 120, 'kana': 0, 'hangul': 0}
NOTHING = {'cn': 0, 'cd': 0, 'med60': 0, 'ln2': 0, 'n60': 0, 'd60': 0, 'han': 0, 'kana': 0, 'hangul': 0}


def look(pick, layer, length, cjk=(), keep=(), reocr=False):
    """layer_cjk_hits() on a PDF whose pages `cjk` show such text: (the pages found, how each was found, the pages read, in order)."""
    seen = []

    def probe(pages):
        for i in pages:
            seen.append(i)
            yield i, STRONG if i in cjk else NOTHING

    hit, by, _ = intake.layer_cjk_hits(
        pick, None if reocr else lambda: [], set(keep), None, probe, layer=layer, length=length
    )
    return hit, by, seen


@pytest.mark.parametrize(
    ('layer', 'length', 'want'),
    [
        (range(1, 518), 517, [465, 476, 486]),
        (range(1, 274), 273, [246, 251, 257]),
        (range(14, 518), 517, [465, 476, 486]),  # the first pages have no layer: the parts are of the whole PDF
        (range(1, 401), 517, [400]),  # nothing but blank pages after 400
        ([*range(1, 460), *range(500, 518)], 517, [459, 500]),  # plates between them
        (range(1, 11), 10, [9]),
        (range(1, 31), 30, [27, 28]),
        ([4], 300, [4]),
        ([1], 1, [1]),
        ([], 300, []),
        (range(1, 301), 0, []),
    ],
)
def test_the_pages_near_the_end(layer, length, want):
    assert L.tail(list(layer), length) == want


def test_a_page_as_near_on_both_sides_is_the_later_one():
    assert L.tail([89, 91, 200], 100) == [91]


def test_the_first_three_pages_stay_and_none_is_read_twice():
    pick, layer = list(range(10, 310, 30)), list(range(1, 311))
    assert L.sample(pick, 3, [], 310, ()) == L.spread(pick, 3) == [10, 100, 190]
    assert L.sample(pick, 3, layer, 310, ()) == [10, 100, 190, 279, 285, 291]
    assert L.sample([1, 5, 9], 3, list(range(1, 11)), 10, ()) == [1, 5, 9]
    assert len(L.sample(layer, 3, layer, 310, ())) <= 6


def test_a_list_at_the_end_of_a_long_pdf_is_found():
    pick, layer = list(range(20, 420, 25)), list(range(5, 518))
    hit, by, seen = look(pick, layer, 517, cjk=range(465, 490))
    assert set(range(465, 490)) <= set(hit) and {465, 476, 486} <= {i for i in by if by[i] == 'sample page'}
    assert seen[:6] == [20, 145, 270, 465, 476, 486]
    assert look(pick, layer, 0, cjk=range(465, 490))[0] == {}  # the three pages alone never reached it


def test_nothing_at_the_end_reads_three_pages_more_and_stops_nothing():
    hit, _, seen = look(list(range(20, 420, 25)), list(range(5, 518)), 517)
    assert hit == {} and len(seen) == 6


def test_a_page_that_a_person_kept_is_not_replaced_by_the_one_beside_it():
    """Else every run after "Keep" would find another page of the same list and stop again."""
    layer = list(range(5, 518))
    kept = range(463, 492)
    hit, _, seen = look([20, 145, 270], layer, 517, cjk=range(460, 495), keep=kept)
    assert hit == {} and seen == [20, 145, 270]


def test_reading_again_stops_at_the_first_page_found():
    layer = list(range(5, 518))
    assert look([20, 145, 270], layer, 517, cjk=[145, 465], reocr=True)[2] == [20, 145]
    hit, _, seen = look([20, 145, 270], layer, 517, cjk=[465, 476], reocr=True)
    assert list(hit) == [465] and seen == [20, 145, 270, 465]


def test_text_on_a_few_pages_in_the_middle_can_still_be_missed():
    """What the sample does not promise."""
    assert look([20, 145, 270], list(range(5, 518)), 517, cjk=[80, 81])[0] == {}
