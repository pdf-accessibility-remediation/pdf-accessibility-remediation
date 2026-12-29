"""review.md's line-end hyphen line (report.py hyphen_line): a count of 1 takes the singular (#176 round 08, review 07 L2).
report.py runs as a script, so the function and its table are read out of its source and run alone."""

import os, ast

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _hyphen_line():
    src = open(os.path.join(PIPE, 'report.py'), encoding='utf-8').read()
    tree = ast.parse(src)
    ns = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(getattr(t, 'id', None) == 'HY_GROUPS' for t in node.targets)
            or isinstance(node, ast.FunctionDef)
            and node.name == 'hyphen_line'
        ):
            exec(compile(ast.Module([node], []), 'report.py', 'exec'), ns)
    return ns['hyphen_line']


def test_counts_of_one_take_the_singular():
    line = _hyphen_line()(
        {},
        {
            'line_end_words': 9,
            'joined': 2,
            'left_by_reason': {
                'keep': 1,
                'unsure': 1,
                'far': 1,
                'cut_short': 1,
                'ocr_invisible': 1,
                'language_whole_run': 1,
                'odd': 1,
            },
        },
    )[1]
    assert (
        "7 are left as printed (1 keeps its hyphen; 1 can't be told by the word list or the book; 1 sits at a page or column "
        'break, or has something between the halves; 1 has a half cut short by a space inside the word; 1 is in OCR text; 1 has '
        'a language tag over part of the word; 1 was refused by a check)'
    ) in line


def test_larger_counts_keep_the_plural():
    line = _hyphen_line()({}, {'line_end_words': 9, 'joined': 8, 'left_by_reason': {'keep': 0, 'odd': 2, 'x': 1}})[1]
    assert '1 is left as printed (3 were refused by a check)' in line
    line = _hyphen_line()({}, {'line_end_words': 20, 'joined': 4, 'left_by_reason': {'keep': 10, 'unsure': 6}})[1]
    assert "16 are left as printed (10 keep their hyphen; 6 can't be told by the word list or the book)" in line


def test_words_over_a_page_picture_are_named():
    for n, words in ((1, '1 is printed over a page picture'), (3, '3 are printed over a page picture')):
        line = _hyphen_line()({}, {'line_end_words': 5, 'joined': 5 - n, 'left_by_reason': {'over_picture': n}})[1]
        assert words in line
