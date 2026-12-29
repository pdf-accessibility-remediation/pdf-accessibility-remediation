"""review.md's line on words split inside a line (report.py split_line, #177): the hyphenated compounds among the joined
words, the words left grouped by reason, the publisher's other marked spaces (the checklist's count of each pattern), and
the line for a run with the step turned off. report.py runs as a script, so the function and its tables are read out of
its source and run alone (as test_report_hyphen_line.py does)."""

import os, ast

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _split_line():
    src = open(os.path.join(PIPE, 'report.py'), encoding='utf-8').read()
    tree = ast.parse(src)
    ns = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(getattr(t, 'id', None) in ('SW_GROUPS', 'SW_JOINED_MARKS') for t in node.targets)
            or isinstance(node, ast.FunctionDef)
            and node.name == 'split_line'
        ):
            exec(compile(ast.Module([node], []), 'report.py', 'exec'), ns)
    return ns['split_line']


def no_gaps(line):
    assert not any(w in line for w in ('None', 'unknown', '?')), line


def test_compounds_reasons_and_marks():
    line = _split_line()(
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
    line = _split_line()(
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
    line = _split_line()({}, {'words': 5, 'joined': 5, 'marks': {'inside_word': 7}})[1]
    assert line == (
        'Words split inside a line: 5 of 5 words the publisher drew with a marked space inside them are '
        'given their whole spelling as spoken text, so a screen reader reads them whole.'
    )


def test_step_off_and_no_words():
    assert (
        _split_line()({'off': True}, {'off': True, 'words': 0})[1]
        == 'Words split inside a line: not joined (the step was turned off for this run).'
    )
    assert _split_line()({}, {}) == []
