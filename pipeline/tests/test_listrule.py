"""test_listrule.py: real list markers, and the one-item list OpenDataLoader makes from a paragraph's first word.

python -m pytest tests/test_listrule.py -q
"""

import pytest
from lib import listrule


@pytest.mark.parametrize(
    'label', ['•', '–', '*', '1.', '12)', '(3)', 'a.', 'B)', '(c)', 'iv.', 'XII)', '(ii)', ' 2 . ']
)
def test_markers(label):
    assert listrule.is_marker(label)


@pytest.mark.parametrize('label', ['as', 'them', '1876', '1234.', 'abc.', '', None, '1', 'Chapter'])
def test_not_markers(label):
    assert not listrule.is_marker(label)


def test_false_one_item_list():
    assert listrule.is_false_one_item_list(1, ['Lbl', 'LBody'], 'as')
    assert listrule.is_false_one_item_list(1, ['LBody', 'Lbl'], '1876')  # order of the parts does not matter


def test_kept_lists():
    assert not listrule.is_false_one_item_list(2, ['Lbl', 'LBody'], 'as')  # more than one item
    assert not listrule.is_false_one_item_list(1, ['Lbl', 'LBody'], '1.')  # a real marker
    assert not listrule.is_false_one_item_list(1, ['Lbl', 'LBody'], '  ')  # no label text
    assert not listrule.is_false_one_item_list(1, ['LBody'], 'as')  # no label
    assert not listrule.is_false_one_item_list(1, ['Lbl', 'LBody', 'L'], 'as')  # more than a label and a body


# ---- what a list's items are (#227)
@pytest.mark.parametrize(
    'texts, what',
    [
        (['1901 111 1902 2,222', '1903 33 1904 444'], listrule.ROWS),
        (['1.1 2.2 3.3', '4.4 (5.5) 6.6%'], listrule.ROWS),
        (['1981 “A House.” Journal 1:10–20.', '1982 “A Roof.” Journal 4.'], listrule.YEARS),
        (['1992a A Hill', '1992b A Well', '1994 A Road'], listrule.YEARS),
        (['1917–', '1918'], listrule.YEARS),
        (['Figure 1.1 (left). A house', 'Figure 1.2 (below). A roof'], listrule.CAPTIONS),
        (['1994 A Road', '1990 A Hill'], None),
        (['Tables and chairs', 'Maps of the coast'], None),
        (['Hill', 'Well'], None),
        (['1. 12 houses were built', '2. 14 houses were built'], None),
        (['1981 “A House.”'], None),
        ([], None),
    ],
)
def test_what_the_items_are(texts, what):
    assert listrule.items_are(texts) == what
