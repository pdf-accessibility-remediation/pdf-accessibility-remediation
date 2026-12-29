"""#227 (320): headings printed in the body text's own size. The audit gives the AI the lines of the groups "Lines That Look Like Headings" offers a
person, and labels such as "Lesson 12" that rise through the book (lib/plainheads.py). They are marked and take no other line's place. The made-up books
go through audit.py. No book content.

    python -m pytest tests/test_plainheads.py -q
"""

import copy, os, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import digestfit, hanreading, headgroups, plainheads, tabletitles, topheads, workorder_check  # noqa: E402
from test_topheads import PLANTS, audit, body, left, made  # noqa: E402

SPOT, NEXT = 660, 648  # a heading's place above the text, and the line under it


def plain(d):
    return [(c['page'], c['text'], c['plain']) for c in d['heading_candidates'] if 'plain' in c]


def lessons(tmp_path, head, n=6, types=None, name='book', **env):
    return audit(tmp_path, made(tmp_path, [head(i) + body(i) for i in range(n)], types, name), 'audit-' + name, **env)


# ---- what the AI is shown
def test_lines_of_a_group_are_listed_and_marked(tmp_path):
    f = lessons(tmp_path, lambda i: [(f'USES OF {PLANTS[i].upper()}', 72, SPOT, 10)], 12)
    d = f['digest.json']
    assert plain(d) == [(i + 1, f'USES OF {p.upper()}', 'capitals') for i, p in enumerate(PLANTS)] and d[
        'heading_candidates_format'
    ].endswith(plainheads.FORMAT)
    assert {c['size'] for c in d['heading_candidates']} == {d['body_font_size']} and all(
        f['fulltext.json']['elements'][c['obj']] == c['text'] for c in d['heading_candidates']
    )
    (group,) = headgroups.offers(f[headgroups.FILE])
    assert [x['obj'] for x in group['lines']] == [
        c['obj'] for c in d['heading_candidates']
    ]  # the person's group stays as it is
    assert 'left_out' not in d and 'not_shown_lines' not in d


TITLE = 'PLANTED AREA OF EVERY VALLEY'


def titled(tmp_path, title, below, size=11, **more):
    """The digest of a book whose pages have title(i) over below(i)."""
    return lessons(tmp_path, lambda i: [(title(i), 72, SPOT, size), (below(i), 72, NEXT - 8, 10)], **more)[
        'digest.json'
    ]


def test_the_title_of_a_printed_table_is_marked_and_never_left_out(tmp_path):
    """#227 (322): four or more words in capitals over another line in capitals, or over "(in tons)". Real headings can look so too: a mark, no more."""
    under = ['(In tons)', 'YEAR BOATS NETS', 'The boats were kept here.', 'PART TWO', TITLE, '(for all years)']
    d = titled(tmp_path, lambda _i: TITLE, lambda i: under[i])
    marks = [(c['page'], c.get('table_title')) for c in d['heading_candidates'] if c['size'] == 11]
    assert marks == [(1, 'maybe'), (2, 'maybe'), (3, None), (4, None), (5, None), (6, None)]
    assert 'table_title "maybe"' in d['heading_candidates_format']
    assert 'table_title' not in d.get('headings_format', '')


def test_short_or_mixed_lines_get_no_table_mark(tmp_path):
    titles = ('PLANTED AREA', 'Planted Area of Every Valley', 'PLANTED AREA 1920')
    d = titled(tmp_path, lambda i: titles[i % 3], lambda _i: '(in tons)')
    assert not any('table_title' in c for c in d['heading_candidates'])
    assert 'table_title' not in d['heading_candidates_format']


@pytest.mark.parametrize('size, mark', [(11, 'maybe'), (12, None), (20, None)])
def test_a_title_larger_than_the_text_is_no_tables_title(tmp_path, size, mark):
    """A book's title over two lines, or a chapter's heading, is in capitals over capitals too."""
    d = titled(tmp_path, lambda _i: TITLE, lambda _i: 'AND OF THE HILLS', size, types={(2, 0): 'H1'})
    assert [h.get('table_title') for h in d['headings']] == [mark]
    assert {c.get('table_title') for c in d['heading_candidates'] if c['size'] == size} == {mark}


def test_a_line_without_a_size_gets_no_table_mark():
    assert tabletitles.mark(TITLE, '(in tons)', None, 10) == {}
    assert tabletitles.mark(TITLE, '(in tons)', 11.5, 10) == {'table_title': 'maybe'}


def test_a_heading_of_the_file_is_marked_too(tmp_path):
    d = titled(tmp_path, lambda _i: TITLE, lambda _i: '(In tons)', types={(2, 0): 'H2'})
    assert [h.get('table_title') for h in d['headings']] == ['maybe']
    assert 'table_title "maybe"' in d['headings_format']


def test_a_label_is_listed_alone_or_with_its_title_on_the_next_line(tmp_path):
    d = lessons(
        tmp_path, lambda i: [[(f'Lesson {i + 1}', 72, SPOT, 10)] + ([('At the Market', 72, NEXT, 10)] if i % 2 else [])]
    )['digest.json']
    assert plain(d) == [(i + 1, f'Lesson {i + 1}' + (' At the Market' if i % 2 else ''), 'label') for i in range(6)]


def test_supplementary_labels_are_a_series_of_their_own(tmp_path):
    names = [f'Lesson {i}' for i in (1, 2, 3)] + [f'Supplementary Lesson {i}' for i in (1, 2, 3)]
    assert plain(lessons(tmp_path, lambda i: [(names[i], 72, SPOT, 10)])['digest.json']) == [
        (i + 1, n, 'label') for i, n in enumerate(names)
    ]
    assert found(line(10, 'Lesson 1'), line(20, 'Lesson 2'), line(30, 'Supplementary Lesson 3')) == [
        10,
        20,
    ] and plainheads.apart('Supplements') == (False, 'Supplements')


def test_a_contents_entry_before_a_list_of_the_others_stays_out():
    rest = [line(p, f'Lesson {n}') for p, n in ((30, 1), (40, 2), (50, 3))]
    assert found(line(10, 'Lesson 1', next=('L', 'Lesson 2 At the Market Lesson 3 At the Sea')), *rest) == [30, 40, 50]
    for then in (
        ('L', 'Supplementary Lesson 2 At the Market'),
        ('L', 'buy sell'),
        ('P', 'Lesson 2 showed how people buy.'),
        None,
    ):
        assert found(line(10, 'Lesson 1', next=then), *rest) == [10, 30, 40, 50], then
    assert found(*rest[:2], line(50, 'Lesson 3', next=('L', 'Lesson 1 greetings Lesson 2 numbers'))) == [
        30,
        40,
        50,
    ]  # a review of the lessons before


def test_a_larger_label_is_part_of_the_series_and_keeps_its_place(tmp_path):
    d = lessons(tmp_path, lambda i: [(f'Chapter {i + 1}', 72, SPOT, 10 if i == 1 else 14)], 3)['digest.json']
    assert [(c['text'], c.get('plain')) for c in d['heading_candidates']] == [
        ('Chapter 1', None),
        ('Chapter 2', 'label'),
        ('Chapter 3', None),
    ]


@pytest.mark.parametrize(
    'why, head',
    [
        ('ordinary text', lambda i: [('The seeds were kept.', 72, SPOT, 10)]),
        ('one label', lambda i: [('Lesson 1', 72, SPOT, 10)] if i == 2 else []),
        ('the numbers fall', lambda i: [(f'Lesson {9 - i}', 72, SPOT, 10)]),
        ('a running head', lambda i: [(f'Lesson {i // 2 + 1}', 72, SPOT, 10)]),
        ('where running heads stand', lambda i: [(f'Lesson {i + 1}', 72, 750, 10)]),
        (
            'a list of the lessons',
            lambda i: [(f'Lesson {j + 1}', 72, SPOT - 14 * j, 10) for j in range(3)] if i == 0 else [],
        ),
        (
            'the start of a sentence',
            lambda i: [
                [(f'Lesson {i + 1}', 72, SPOT, 10), ('The people who kept the seeds of', 72, NEXT, 10)],
                ('this plant lived near the sea.', 72, 636, 10),
            ],
        ),
        ('a sentence about a lesson', lambda i: [(f'Lesson {i + 1} is about the seeds.', 72, SPOT, 10)]),
    ],
)
def test_these_lines_stay_out(tmp_path, why, head):
    d = lessons(tmp_path, head)['digest.json']
    assert plain(d) == [] and plainheads.FORMAT not in d['heading_candidates_format'], why


# ---- the series, one line at a time
def line(page, text, y=120, **more):
    return {
        'obj': f'{page}{y} 0',
        'page': page,
        'text': text,
        'printed': text.split('/'),
        'y': y,
        'next': ('P', 'The seeds were kept.'),
        **more,
    }


def found(*xs):
    return [x['page'] for x in xs if x['obj'] in plainheads.labels(list(xs))]


def test_a_series_needs_three_or_the_numbers_one_and_two():
    assert (
        found(line(10, 'Appendix I'), line(20, 'Appendix II')) == [10, 20]
        and found(line(10, 'Appendix II'), line(20, 'Appendix III')) == []
    )
    assert found(line(10, 'CHAPTER ONE'), line(20, 'Chapter Two'), line(30, 'Chapter 4')) == [10, 20, 30]
    assert found(line(10, 'Lesson 1'), line(20, 'Chapter 2'), line(30, 'Unit 3')) == []


def test_a_series_may_start_again_in_the_notes():
    assert found(
        *(line(p, f'Chapter {n}', 100 + p) for p, n in ((10, 1), (30, 2), (60, 3), (90, 1), (91, 2), (93, 3)))
    ) == [10, 30, 60, 90, 91, 93]


@pytest.mark.parametrize('where', ['contents', 'inside', 'edge'])
def test_labels_in_the_wrong_place_neither_count_nor_are_listed(where):
    assert found(line(10, 'Lesson 1'), line(20, 'Lesson 2', **{where: True}), line(30, 'Lesson 3')) == [] and found(
        line(10, 'Lesson 1'), line(20, 'Lesson 2', **{where: True}), line(30, 'Lesson 3'), line(40, 'Lesson 4')
    ) == [10, 30, 40]


def test_the_last_word_of_a_title_in_a_tag_of_its_own_is_no_sentence():
    split = line(20, 'Lesson 2/"What is the', next=('P', 'time?"'))
    assert found(line(10, 'Lesson 1'), split, line(30, 'Lesson 3')) == [10, 20, 30]
    assert found(
        line(10, 'Lesson 1'), {**split, 'next': ('P', 'time of the feast?')}, line(30, 'Lesson 3'), line(40, 'Lesson 4')
    ) == [10, 30, 40]


# ---- what stays the same
def test_marks_come_after_those_of_the_edges(tmp_path):
    d = lessons(
        tmp_path, lambda i: [('14' if i == 5 else str(i + 21), 300, 750, 12), (f'Lesson {i + 1}', 72, SPOT, 10)], 8
    )['digest.json']
    assert (
        d['heading_candidates_format'].endswith(topheads.FORMAT + plainheads.FORMAT)
        and len(plain(d)) == 8
        and {w for _p, _t, w in left(d)} == {'page_number'}
    )
    n = d['left_out']['heading_candidates']
    assert (n['total'], n['shown'], n['at_page_edge']) == (16, 9, 7)  # the added lines are counted as shown


def test_a_line_inside_a_glossary_does_not_end_it():
    d = {
        'source': {'pages': 30},
        'headings': [{'text': 'Glossary', 'page': 20, 'level': 'H1'}],
        'heading_candidates': [],
    }
    before = hanreading.backmatter(d)
    assert (
        before[1][0]['pages'] == [20, 30]
        and hanreading.backmatter(
            {**d, 'heading_candidates': [{'text': 'FOOD PLANTS', 'page': 22, 'plain': 'capitals'}]}
        )
        == before
    )


def test_these_lines_stay_when_the_list_is_cut():
    xs = [
        {
            'obj': f'{i} 0',
            'page': i,
            'text': f'Line {i}',
            'size': 14,
            'bold': 1,
            **({'plain': 'label', 'size': 10, 'bold': 0} if i % 5 == 0 else {}),
        }
        for i in range(1, 501)
    ]
    d = {'body_font_size': 10, 'heading_candidates': xs}
    before = copy.deepcopy(d)
    new, over = digestfit.split(d, 250)
    shown = new['heading_candidates']
    assert (
        d == before
        and len(shown) == 250
        and sum('plain' in x for x in shown) == 100
        and shown == sorted(shown, key=lambda x: x['page'])
        and not any('plain' in x for x in over['heading_candidates'])
    )
    assert (
        len(
            digestfit.split({**d, 'heading_candidates': [x for x in xs if 'plain' in x] * 4}, 999)[0][
                'heading_candidates'
            ]
        )
        >= digestfit.FLOORS['heading_candidates']
    )


def test_the_ai_can_make_one_a_heading_and_an_older_answer_still_fits(tmp_path):
    d = lessons(tmp_path, lambda i: [(f'Lesson {i + 1}', 72, SPOT, 10), ('Seeds', 72, NEXT, 14)])['digest.json']
    old = {**d, 'heading_candidates': [c for c in d['heading_candidates'] if 'plain' not in c]}
    at = {c['text']: c['obj'] for c in reversed(d['heading_candidates'])}

    def answer(text):
        return {'retype': [{'obj': at[text], 'type': 'H2', 'page': 1, 'why': 'a heading'}]}

    def dropped(wo, digest):
        return len(workorder_check.check(wo, digest, set(), set())), len(wo['retype'])

    assert [c['text'] for c in d['heading_candidates'][:2]] == ['Lesson 1', 'Seeds'] and dropped(
        answer('Lesson 1'), d
    ) == (0, 1)
    assert (
        dropped(answer('Seeds'), old) == dropped(answer('Seeds'), d) == (0, 1)
        and dropped(answer('Lesson 1'), old)[1] == 0
    )
