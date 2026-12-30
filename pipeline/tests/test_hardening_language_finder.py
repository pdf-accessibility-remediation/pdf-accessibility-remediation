"""The language finder: a title doesn't grow into a lowered or much larger neighbor on its line, and an index's page numbers make no word of another
language (lib/langjoin.py). Made-up lines."""

import pytest

from lib import langjoin
from test_langjoin import find, forms

GROW = {'join', 'inrun', 'cross', 'grow'}


def char(text='a', x=100.0, base=700.0, size=10.0):
    """A character as pdfplumber gives it: as high as its type size, a fifth of it under the baseline (measured from the page's top)."""
    return {
        'text': text,
        'x0': x,
        'x1': x + size / 2,
        'top': base - 0.8 * size,
        'bottom': base + 0.2 * size,
        'size': size,
    }


def pair(size=10.0, base=0.0, gap=3.0, first=10.0, text='ab'):
    x = char(text[0], size=first)
    return x, char(text[1], x=x['x1'] + gap, base=700 + base, size=size)


# ------------------------------------------------------------------ two characters
@pytest.mark.parametrize(
    'kw',
    [
        dict(size=6, base=2),  # a subscript
        dict(size=6, base=4),
        dict(size=7, base=3, gap=0),
        dict(size=10, base=6),  # as large, but lowered
        dict(size=24),  # a display letter on the same baseline
        dict(size=24, base=4),  # the same, set a little lower
        dict(size=24, base=8),  # and with its top level with the text's
        dict(size=10, first=24, base=-8),  # a large initial over two lines, then the text
        dict(size=10, first=24),  # and seen from the larger side
    ],
)
def test_a_lowered_or_much_larger_neighbor_is_off_the_line(kw):
    assert langjoin.off_the_line(*pair(**kw))
    x, y = pair(**kw)
    assert not langjoin.run_break_ok([x, char(' ')], [y])  # a space between them changes nothing


@pytest.mark.parametrize(
    'kw',
    [
        dict(),
        dict(size=8),  # small capitals
        dict(size=12),
        dict(size=8, first=12),
        dict(base=2),  # an uneven scan
        dict(base=-2),
        dict(size=6, base=-4, text='a1'),  # a raised note number
        dict(size=6, base=-3, gap=0, text='a1'),
        dict(size=5, base=-5, first=12, text='a*'),
        dict(size=10, base=4, first=6, text='1b'),  # the text after one
        dict(size=7, base=-3, text='ab'),  # a raised letter
        dict(base=12, gap=-60),  # the next line
        dict(base=9, gap=-60),  # set close
        dict(base=12, gap=2),  # the next line, further right
        dict(size=18, base=18, gap=-60),  # the next line, larger
        dict(size=8, base=11, gap=-60, first=20),  # and smaller
        dict(base=-400, gap=30),  # the next column
        dict(size=24, gap=80),  # far away on the same line
    ],
)
def test_other_neighbors_are_not(kw):
    assert not langjoin.off_the_line(*pair(**kw))


def test_a_box_without_a_height_is_left_as_it_was():
    x, y = pair()
    assert not langjoin.off_the_line(x, {**y, 'bottom': y['top']})


# ------------------------------------------------------------------ titles
def title(*pieces, long=False):
    """An italic title in pieces between roman words. long: a page of long runs, where runs are read one by one."""
    before, after = (
        ('These are made up words from a book: ', ' and more words come here.') if long else ('The ', 'here.')
    )
    return [{'text': before}, *({'font': 'F6', **p} for p in pieces), {'text': after}]


@pytest.mark.parametrize('long', [False, True], ids=['one word a run', 'long runs'])
@pytest.mark.parametrize(
    'last',
    [{'size': 6, 'rise': -4}, {'size': 7, 'rise': -4}, {'size': 26}, {'rise': -7}],
    ids=['subscript', 'subscript 7 pt', 'oversized', 'lowered'],
)
def test_a_title_stops_at_a_lowered_or_much_larger_run(tmp_path, long, last):
    got = forms(find(tmp_path, [title({'text': 'Dai Nihon '}, {'text': 'kokiroku ', **last}, long=long)], rules=GROW))
    assert 'kokiroku' in got and not [f for f in got if 'Nihon' in f and 'kokiroku' in f]


@pytest.mark.parametrize('long', [False, True], ids=['one word a run', 'long runs'])
@pytest.mark.parametrize(
    'last', [{}, {'size': 9}, {'size': 13}, {'rise': 1}], ids=['same', 'smaller', 'larger', 'uneven']
)
def test_a_title_on_one_line_stays_whole(tmp_path, long, last):
    got = forms(find(tmp_path, [title({'text': 'Dai Nihon '}, {'text': 'kokiroku ', **last}, long=long)], rules=GROW))
    assert 'Dai Nihon kokiroku' in got


@pytest.mark.parametrize('long', [False, True], ids=['one word a run', 'long runs'])
def test_a_title_over_two_lines_stays_whole(tmp_path, long):
    first = title({'text': 'Dai Nihon '}, long=long)[:-1]
    got = forms(find(tmp_path, [first, title({'text': 'kokiroku '}, long=long)[1:]], rules=GROW))
    assert 'Dai Nihon kokiroku' in got


# ------------------------------------------------------------------ an index's page numbers
@pytest.mark.parametrize(
    'form', ['harvest,111', 'patterns,116', 'adobe,12', 'well-known,7', 'harvest,111-13', 'harvest,11,12']
)
def test_an_english_word_with_page_numbers_is_index_text(form):
    assert langjoin.index_locator(form)


@pytest.mark.parametrize(
    'form', ['velunka,111', 'hōe,12', 'kōkua,3', 'harvest', 'harvest,', 'harvest,x1', '3,111', 'harvest,11111']
)
def test_other_forms_are_not(form):
    assert not langjoin.index_locator(form, extra=('marked',))


def test_a_word_in_italics_is_kept():
    assert not langjoin.index_locator('harvest,111', italic=True)


def test_only_the_english_index_entries_leave_the_list(tmp_path):
    """Each word and its number are in two paragraphs, so no tag can hold both: such a word is listed."""
    lines = [
        [{'text': 'We read ', 'parent': 'A'}, {'text': f'{a}', 'parent': 'A'}, {'text': b, 'parent': 'B'}]
        for a, b in (('harvest,1', '11'), ('velunka,1', '16'), ('kōkua'.replace('ō', 'o') + 'lamo,1', '32'))
    ]
    listed = [u['form'] for u in find(tmp_path, lines, rules=GROW)['unplaced']]
    assert 'velunka,116' in listed and not [f for f in listed if 'harvest' in f], listed
