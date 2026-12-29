"""test_pagemap.py: which page of an earlier PDF each page of an edited one is (#195): lib/pagemap.py.

    python -m pytest tests/test_pagemap.py -q

Pages are made up from short texts (and picture hashes) with `pagemap.fingerprints`; nothing is read from a PDF and nothing is sent anywhere.
"""

from lib import pagemap


def fps(*pages):
    """Fingerprints of pages given as a text, or (text, [image sha256, …])."""
    imgs, chars = {}, {}
    for n, p in enumerate(pages, 1):
        t, shas = (p, []) if isinstance(p, str) else p
        imgs[n] = [{'sha256': s} for s in shas]
        chars[n] = [{'text': c} for c in t]
    return pagemap.fingerprints(imgs, chars)


BOOK = [
    'Title page of the book',
    'Contents: one two three',
    'Chapter one opens here',
    'Chapter two opens here',
    'Index of names',
]


def align(base, edited):
    return pagemap.align(fps(*base), fps(*edited))


def test_the_same_pages_are_the_identity_and_every_page_is_the_same():
    pm = align(BOOK, BOOK)
    assert pm['identity'] and pm['to'] == {n: n for n in range(1, 6)} and set(pm['how'].values()) == {'same'}
    assert pagemap.words(pagemap.summary(pm)) == ''
    assert pagemap.shift(pm, 3) == (3, 'same', None) and pagemap.shift_range(pm, [2, 4]) == ([2, 4], 'same', None)


def test_a_page_inserted_at_the_start_in_the_middle_and_at_the_end():
    for where, shift in (
        (0, {1: 2, 2: 3, 3: 4, 4: 5, 5: 6}),
        (2, {1: 1, 2: 2, 3: 4, 4: 5, 5: 6}),
        (5, {n: n for n in range(1, 6)}),
    ):
        pm = align(BOOK, BOOK[:where] + ['A new page nobody had'] + BOOK[where:])
        assert pm['added'] == [where + 1] and pm['removed'] == [] and pm['to'] == shift and not pm['identity']
        assert set(pm['how'].values()) == {'same'}
    assert pagemap.words(pagemap.summary(pm)) == '1 page added (PDF 6 of the edited PDF)'


def test_a_page_removed_is_listed_and_the_pages_after_it_shift_back():
    pm = align(BOOK, BOOK[:1] + BOOK[2:])
    assert pm['removed'] == [2] and pm['added'] == [] and pm['to'] == {1: 1, 3: 2, 4: 3, 5: 4}
    assert pagemap.shift(pm, 2) == (None, None, 'the edit removed its page')
    assert pagemap.shift(pm, 4) == (3, 'same', None)


def test_a_page_whose_text_was_edited_is_paired_by_its_place():
    pm = align(BOOK, BOOK[:2] + ['Chapter one opens right here, reworded'] + BOOK[3:])
    assert (
        pm['to'][3] == 3 and pm['identity'] and set(pm['how'].values()) == {'same'}
    )  # same count, every page its own number: taken as it was
    pm = align(BOOK, ['A cover'] + BOOK[:2] + ['Chapter one opens right here, reworded'] + BOOK[3:])
    assert pm['to'][3] == 4 and pm['how'][3] == 'place' and pm['added'] == [1] and not pm['identity']
    assert pagemap.words(pagemap.summary(pm)).endswith(
        '1 page paired only by their place, since their text or pictures changed (PDF 4)'
    )


def test_a_page_that_reads_nothing_like_the_earlier_one_is_added_and_removed():
    pm = align(BOOK, BOOK[:2] + ['Zzzz qqqq wwww xxxx yyyy'] + BOOK[3:])
    assert pm['removed'] == [3] and pm['added'] == [3] and 3 not in pm['to']


def test_two_identical_pages_are_not_told_apart_when_one_went():
    pm = align(['Front', '', 'Middle', '', 'Back'], ['Front', '', 'Middle', 'Back'])
    assert pm['removed'] == [4] or pm['removed'] == [2]
    assert all(h == 'place' for b, h in pm['how'].items() if b in (2, 4) and b in pm['to'])
    # blank pages kept as they were are still the same pages
    pm = align(['Front', '', 'Middle', '', 'Back'], ['Cover', 'Front', '', 'Middle', '', 'Back'])
    assert pm['to'][2] == 3 and pm['how'][2] == pm['how'][4] == 'same'


def test_pages_with_no_text_pair_by_their_pictures():
    base = [('', ['a']), ('', ['b']), 'Text']
    pm = pagemap.align(fps(*base), fps(*[('', ['a']), ('', ['c']), 'Text']))
    assert pm['to'] == {1: 1, 2: 2, 3: 3} and pm['identity']
    pm = pagemap.align(fps(*base), fps(*(['Cover'] + [('', ['a']), ('', ['c']), 'Text'])))
    assert pm['to'][2] == 3 and pm['how'][2] == 'place' and pm['to'][1] == 2 and pm['how'][1] == 'same'


def test_a_range_is_the_same_only_when_nothing_moved_inside_it():
    pm = align(BOOK, ['A cover'] + BOOK)
    assert pagemap.shift_range(pm, [2, 4]) == ([3, 5], 'same', None)
    pm = align(BOOK, BOOK[:3] + ['A page added inside'] + BOOK[3:])
    assert pagemap.shift_range(pm, [2, 4]) == ([2, 5], 'place', None)
    assert pagemap.shift_range(pm, [1, 2]) == ([1, 2], 'same', None)
    pm = align(BOOK, BOOK[:3] + BOOK[4:])  # the last page of the range was removed
    assert pagemap.shift_range(pm, [2, 4])[0] is None and 'end of its range' in pagemap.shift_range(pm, [2, 4])[2]
    pm = align(BOOK, BOOK[:2] + BOOK[3:])  # one inside it was removed
    assert pagemap.shift_range(pm, [1, 4]) == ([1, 3], 'place', None)


def test_a_range_that_is_not_one_is_refused_in_words():
    pm = align(BOOK, ['A cover'] + BOOK)
    assert (
        pagemap.shift_range(pm, [1])[2] == 'its pages are not a range'
        and pagemap.shift(pm, 'x')[2] == 'its page is not a number'
    )
    assert pagemap.shift(pm, 99)[2] == 'its page is not in the earlier PDF'


def test_the_summary_names_the_pages_and_not_the_whole_map():
    sm = pagemap.summary(align(BOOK, BOOK[:1] + ['New'] + BOOK[1:]))
    assert sm == {'before': 5, 'after': 6, 'added': [2], 'removed': [], 'place': []}


def test_one_page_and_nothing_in_common():
    assert align(['only'], ['only'])['identity']
    pm = align(['aaaa bbbb'], ['xxxx yyyy zzzz'])
    assert pm['added'] == [1] and pm['removed'] == [1] and pm['to'] == {}


def test_a_cover_added_beside_an_edited_page_still_pairs_that_page_by_its_place():
    pm = align(BOOK, ['A cover'] + BOOK[:2] + [('Chapter one opens here', ['pic'])] + BOOK[3:])
    assert pm['added'] == [1] and pm['to'][3] == 4 and pm['how'][3] == 'place' and pm['how'][2] == 'same'
    base = [('Chapter text goes on', []), 'Other']
    pm = pagemap.align(fps(*base), fps(*['A cover', ('Chapter text goes on', ['pic']), 'Other']))
    assert pm['to'] == {1: 2, 2: 3} and pm['how'][1] == 'place' and pm['how'][2] == 'same' and pm['added'] == [1]


def test_a_large_unequal_block_is_not_guessed():
    base = [f'Page {n} reads about this and that and more' for n in range(30)]
    edited = [f'Changed {n} wrote something quite different from it' for n in range(25)]
    pm = pagemap.align(fps(*base), fps(*edited))
    assert pm['to'] == {} and len(pm['removed']) == 30 and len(pm['added']) == 25


def test_a_cover_that_is_one_picture_pairs_by_place_when_its_picture_was_replaced_beside_an_added_page():
    pm = pagemap.align(
        fps(('', ['old']), 'Contents of the book', 'Chapter one'),
        fps('An added page', ('', ['new']), 'Contents of the book', 'Chapter one'),
    )
    assert pm['to'] == {1: 2, 2: 3, 3: 4} and pm['how'][1] == 'place' and pm['added'] == [1] and pm['removed'] == []
    pm = pagemap.align(
        fps(('', ['a']), ('', ['b'])), fps(('', ['c']), ('', ['d']), ('', ['e']))
    )  # two with one picture each side of the block: not guessed
    assert pm['to'] == {}


def test_pages_reordered_by_the_edit_are_not_followed():
    """A moved page is read as removed and added (no pairing of leftovers, #195): its decisions are listed, never carried."""
    pm = align(BOOK, [BOOK[0], BOOK[3], BOOK[2], BOOK[1], BOOK[4]])  # pages 2 and 4 swapped
    assert not pm['identity'] and pm['to'][1] == 1 and pm['to'][5] == 5
    moved = [b for b in (2, 3, 4) if b not in pm['to']]
    assert len(moved) >= 1 and set(moved) <= set(pm['removed'])
    for b in moved:
        assert pagemap.shift(pm, b)[0] is None and pagemap.shift(pm, b)[2] == 'the edit removed its page'
    pm = align(BOOK, BOOK[1:] + BOOK[:1])  # the first page moved to the end
    assert pm['removed'] and pm['added'] and all(pagemap.shift(pm, b)[0] is None for b in pm['removed'])
