"""review.md's line on words split inside a line (lib/hyphenlines.py split_line, #177): the hyphenated compounds among the
joined words, the words left grouped by reason, the publisher's other marked spaces (the checklist's count of each
pattern), and the line for a run with the step turned off."""

from lib.hyphenlines import split_line
from lib.verifyhyphens import split_section, with_tags_around


def no_gaps(line):
    assert not any(w in line for w in ('None', 'unknown', '?')), line


def test_compounds_reasons_and_marks():
    line = split_line(
        {},
        {
            'words': 1700,
            'joined': 1650,
            'compounds': 600,
            'left_by_reason': {
                'pair': 10,
                'heading': 2,
                'link': 5,
                'language_part_of_word': 3,
                'not_next': 20,
                'glyphs': 4,
                'refused: not written': 10,
            },
            'marks': {
                'inside_word': 1400,
                'after_hyphen': 620,
                'beside_space': 2100,
                'after_punctuation': 370,
                'after_line_end_hyphen': 44,
                'unread': 30,
            },
        },
    )[1]
    assert '1,650 of 1,700 words' in line
    assert '(600 are hyphenated compounds such as "thirty- one", read with the hyphen)' in line
    assert (
        "50 are left as printed (12 are covered by a line-end pair or a heading's spoken text; 5 sit inside a link or a tag "
        'with its own spoken or alt text; 3 have a language tag over part of the word; 20 have their pieces under different '
        'tags or apart in the content; 10 were refused by a check)'
    ) in line
    assert ' 2,514 other marked spaces the publisher drew sit between words' in line and 'need no change' in line
    assert '30 more sit in content whose characters could not be lined up with the page, so they were not read.' in line
    no_gaps(line)


def test_counts_of_one_take_the_singular():
    line = split_line(
        {},
        {
            'words': 3,
            'joined': 2,
            'compounds': 1,
            'left_by_reason': {'form_twice': 1},
            'marks': {'inside_word': 1, 'after_hyphen': 1, 'beside_space': 1, 'unread': 1},
        },
    )[1]
    assert (
        '(1 is a hyphenated compound such as "thirty- one", read with the hyphen); 1 is left as printed (1 is in a form'
        in line
    )
    assert (
        ' 1 other marked space the publisher drew sits between words (a second space, after a dash or a line-end hyphen) and needs no change.'
        in line
    )
    assert '1 more sits in content' in line and 'so it was not read.' in line
    no_gaps(line)


def test_all_joined_and_no_other_marks():
    line = split_line({}, {'words': 5, 'joined': 5, 'marks': {'inside_word': 7}})[1]
    assert line == (
        'Words split inside a line: 5 of 5 words the publisher drew with a marked space inside them are '
        'given their whole spelling as spoken text, so a screen reader reads them whole.'
    )


def test_spaces_without_a_mark_are_not_called_marked():
    line = split_line({}, {'words': 5, 'joined': 4, 'words_unmarked': 5, 'left_by_reason': {'url': 1}})[1]
    assert line == (
        'Words split inside a line: 4 of 5 words drawn with a space inside them that takes no room on the page are given their whole '
        'spelling as spoken text, so a screen reader reads them whole; 1 is left as printed (1 sits inside a link or a tag with its own '
        'spoken or alt text).'
    )
    line = split_line({}, {'words': 5, 'joined': 5, 'words_unmarked': 2, 'marks': {'inside_word': 3}})[1]
    assert (
        '5 of 5 words drawn with a space inside them (3 with a space that the publisher marked, 2 with one that takes no room on the '
        'page) are given'
    ) in line


def test_a_word_with_a_space_of_each_kind_counts_among_the_marked_ones():
    """Fewer marked words than the publisher marked would be a false count."""
    line = split_line({}, {'words': 8, 'joined': 8, 'words_unmarked': 3, 'words_both': 1})[1]
    assert (
        '(6 with a space that the publisher marked, 1 of them also with one that takes no room on the page, 2 with only such a space)'
    ) in line
    line = split_line({}, {'words': 1, 'joined': 1, 'words_unmarked': 1, 'words_both': 1})[1]
    assert '(1 with a space that the publisher marked, 1 of them also with one that takes no room on the page) ' in line


def test_a_word_whose_first_letter_stands_apart_has_its_own_reason():
    line = split_line({}, {'words': 3, 'joined': 1, 'words_unmarked': 3, 'left_by_reason': {'cut_off': 2}})[1]
    assert '2 are left as printed (2 have a first letter that stands apart from the rest)' in line


def written(text, spoken, **more):
    return {'page': 1, 'text': text, 'spoken': spoken, **more}


def test_the_counts_add_up():
    """Two words whose narrow spaces may be real ones aren't among the 4 found; "well-kn own" is no compound that the publisher marked."""
    records = [
        written('thirty- one', 'thirty-one'),
        written('well-kn own', 'well-known', unmarked=True),
        written('sixty- tw o', 'sixty-two', unmarked=True),
    ]
    log = {
        'found': 4,
        'found_unmarked': 2,
        'left': {'link': 1, 'line_spacing': 1, 'letter_spacing': 1},
        'written': records,
    }
    checked = split_section(log, lambda _records: [])
    assert (checked['words'], checked['joined'], checked['left'], checked['compounds']) == (4, 3, 1, 2)
    assert checked['left'] == sum(checked['left_by_reason'].values())
    assert checked['may_be_real_spaces'] == {'line_spacing': 1, 'letter_spacing': 1} and checked['words_unmarked'] == 2
    assert 'refused by a check' not in split_line({}, checked)[1]
    wrong = [{'page': 1, 'word': 'thirty- one', 'spoken': 'thirty-one', 'why': 'x'}]
    assert split_section(log, lambda _records: wrong)['compounds'] == 1


def test_words_under_another_spoken_text_are_not_joined():
    checked = split_section({'found': 2, 'written': [written('a b', 'ab'), written('c d', 'cd')]}, lambda _records: [])
    same = with_tags_around(checked, [])
    assert same['under_spoken_text'] == 0 and same['all_match'] and same['joined'] == 2
    lost = with_tags_around(checked, [{'page': 1, 'text': 'a b', 'kind': 'split'}])
    assert lost['under_spoken_text'] == 1 and not lost['all_match'] and (lost['joined'], lost['left']) == (1, 1)
    assert (
        'found 1 inside text with its own spoken or alt text, which is read instead of it.**' in split_line({}, lost)[1]
    )


def test_step_off_and_no_words():
    assert (
        split_line({'off': True}, {'off': True, 'words': 0})[1]
        == 'Words split inside a line: not joined (the step was turned off for this run).'
    )
    assert split_line({}, {}) == []
