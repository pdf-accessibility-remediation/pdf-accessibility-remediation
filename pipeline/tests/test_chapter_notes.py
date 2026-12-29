"""The notes at the ends of chapters (#227, 214e, 217r): lib/notelines.py chapter_end() and read_chapter(), apply.py's _nl_chapters(),
verify.py's check of them and what review.md and "Deferred by the Pipeline" say. Made-up lines and tiny made-up PDFs, no book content.

    python -m pytest tests/test_chapter_notes.py -q
"""

import json, re
import pikepdf
import pytest

from test_notelines import D, N, PROSE, SR, W, X, case, counted, items, nb, plain, said, tags, two, twos
from test_contents_lines import doc, shape
from test_hyphens import run

WO = {'sections': {}}


def h(t, p, s='H2'):
    return {'S': s, 'text': t, 'page': p}


def P(t, p):
    return {'S': 'P', 'text': t, 'page': p}


def ps(t, p):
    return {'S': 'P', 'lines': [(D, t)], 'page': p}


def body(p, n=4):
    return {'S': 'P', 'lines': [(D, PROSE)] * n, 'page': p}


def lst(a, b, page, cuts, name):
    return items(twos(a, b), cuts, page, name)


ONE = [h('Chapter One', 2, 'H1'), body(2), h('NOTES', 2, 'H3')]


def then(p):
    return [h('Chapter Two', p, 'H1'), body(p)]


A8, G8 = lst(1, 8, 2, [3, 9], 'a')
A4, G4 = lst(1, 4, 2, [3], 'a')
A2, G2 = lst(1, 2, 2, [1], 'a')


def sections(tmp_path, blocks, groups, wo=WO, **k):
    """([(pages, notes built, why nothing was)], the sections, the open result, verify's file); what was built is read again whole."""
    pdf, nl, ver = case(tmp_path, blocks, wo, groups=groups, **k)
    ss = (nl or {}).get('sections') or []
    for s, v in zip([s for s in ss if s['notes']], (ver.get('note_lines') or {}).get('chapters') or []):
        assert v['note_tags'] == s['notes'] and v['problems'] == []
    return [(s['pages'], s['notes'], (s.get('refused') or {}).get('why')) for s in ss], ss, pdf, ver


# ------------------------------------------------------------------ what is built
def test_each_chapter_has_its_own_section_and_the_chapters_between_are_not_named(tmp_path):
    B, gb = lst(1, 6, 5, [3], 'b')
    got, ss, pdf, ver = sections(
        tmp_path, ONE + A8 + then(3) + [P('Notes', 5)] + B + [h('Bibliography', 6), body(6)], {**G8, **gb}
    )
    assert got == [([2, 2], 8, None), ([5, 5], 6, None)] and not tags(pdf, 'L')
    assert [said(pdf, e) for e in tags(pdf)] == [plain(two(i)) for i in (*range(1, 9), *range(1, 7))] and len(
        {str(e.ID) for e in tags(pdf)}
    ) == 14
    x = ver['structure_rules']['notes_built']
    assert (x['notes'], x['on'], x['chapters'], x['headed']) == (14, [2, 5], 2, True)
    assert SR.notes_on(x) == [2, 5]


@pytest.mark.parametrize('n,A,G', [(1, *lst(1, 1, 2, [], 'a')), (2, A2, G2), (4, A4, G4)])
def test_a_few_notes_are_enough_under_the_heading(tmp_path, n, A, G):
    got, _, pdf, _ = sections(tmp_path, ONE + A + then(3), G)
    assert got == [([2, 2], n, None)] and [said(pdf, e) for e in tags(pdf)] == [plain(two(i)) for i in range(1, n + 1)]


def test_the_last_chapter_needs_no_heading_after_its_notes(tmp_path):
    assert sections(tmp_path, ONE + A8, G8, n=2)[0] == [([2, 2], 8, None)]


def test_an_opening_paragraph_with_no_number_stays_a_paragraph(tmp_path):
    got, _, pdf, _ = sections(
        tmp_path, ONE + [ps('This chapter was first read at the harbor meeting.', 2)] + A8 + then(3), G8
    )
    assert got == [([2, 2], 8, None)] and not any('harbor meeting' in t for e in tags(pdf) for t in said(pdf, e))


@pytest.mark.parametrize('head', [P('NOTES', 3), h('NOTES', 3, 'H2'), P('212 NOTES', 3)])
def test_notes_repeated_at_the_top_of_a_page_does_not_end_them(tmp_path, head):
    B, gb = lst(9, 14, 3, [3], 'b')
    assert sections(tmp_path, ONE + A8 + [head] + B + then(4), {**G8, **gb})[0] == [([2, 3], 14, None)]


def test_a_note_that_fills_a_page_is_one_note(tmp_path):
    B, gb = lst(10, 14, 4, [3], 'b')
    long_ = [ps('9. See the long passage about the river that goes on and', 2), body(3, 30)]
    long_[0]['lines'] = [(X, long_[0]['lines'][0][1])]
    got, _, pdf, _ = sections(tmp_path, ONE + A8 + long_ + B + then(5), {**G8, **gb})
    assert got == [([2, 4], 14, None)] and len(said(pdf, tags(pdf)[8])) == 31


@pytest.mark.parametrize('page', [2, 3])
def test_a_subheading_inside_the_notes_does_not_end_them_when_the_count_goes_on(tmp_path, page):
    """217r C3."""
    B, gb = lst(5, 8, page, [3], 'b')
    got, _, pdf, _ = sections(tmp_path, ONE + A4 + [h('Later Sources', page, 'H4')] + B + then(4), {**G4, **gb})
    assert got == [([2, page], 8, None)] and [said(pdf, e) for e in tags(pdf, 'H4')] == [['Later Sources']]


def test_numbered_references_after_the_notes_are_not_notes(tmp_path):
    refs = {
        'S': 'P',
        'lines': [
            (D, '1. Maple, River. The Stone Harbor. Lantern, 1920.'),
            (D, '2. Copper, Signal. The Garden. Winter, 1921.'),
        ],
        'page': 2,
    }
    assert sections(tmp_path, ONE + A8 + [P('REFERENCES', 2), refs], G8)[0] == [([2, 2], 8, None)]


@pytest.mark.parametrize(
    'after', [[P('3', 4), h('Chapter Three', 4), body(4)], [P('Chapter 3', 3), h('The Garden', 3, 'H1'), body(3)]]
)
def test_the_next_chapters_number_is_not_the_next_note(tmp_path, after):
    got, _, pdf, _ = sections(tmp_path, ONE + A2 + after, G2)
    assert got == [([2, 2], 2, None)] and len(tags(pdf)) == 2


def test_a_named_label_above_the_next_heading_makes_it_a_chapters(tmp_path):
    """An appendix whose title is a level 3 heading, "Appendix C" above it: a number alone there can be the page's."""
    (tmp_path / 'b').mkdir()
    assert sections(tmp_path, ONE + A8 + [P('APPENDIX C', 3), h('The Garden', 3, 'H3'), body(3)], G8)[0] == [
        ([2, 2], 8, None)
    ]
    assert sections(tmp_path / 'b', ONE + A8 + [P('212', 3), h('The Garden', 3, 'H3'), body(3)], G8)[0] == [
        ([2, 2], 0, 'not_chapter_end')
    ]


@pytest.mark.parametrize('label', ['Chapter 1', 'PART II', 'Appendix A'])
@pytest.mark.parametrize('again', ['{}', '{} 5', None])
def test_a_running_head_above_a_subheading_is_no_chapters_label(tmp_path, label, again):
    """222r fix 1. A label that stands on no other page read can't be told from a chapter's own (docs/work-order.md)."""
    more = [body(4), *([P(again.format(label), 5)] if again else []), body(5), *then(6)]
    got = sections(tmp_path, ONE + A4 + [P(label, 3), h('Drills', 3, 'H3'), body(3)] + more, G4, n=7)[0]
    assert got == [([2, 2], 0, 'not_chapter_end') if again else ([2, 2], 4, None)]


@pytest.mark.parametrize(
    'label,again', [('Chapter 1', 'CHAPTER 1'), ('CHAPTER ONE', 'Chapter One 5'), ('Appendix A', '212 APPENDIX A')]
)
def test_a_running_head_in_other_capitals_is_the_same_line(tmp_path, label, again):
    """222r recheck a."""
    more = [body(4), P(again, 5), body(5), *then(6)]
    got = sections(tmp_path, ONE + A4 + [P(label, 3), h('Drills', 3, 'H3'), body(3)] + more, G4, n=7)[0]
    assert got == [([2, 2], 0, 'not_chapter_end')]


@pytest.mark.parametrize(
    'end',
    [
        [P('CHAPTER TWO', 3), h('The Garden', 3, 'H3')],
        [P('Part Twenty-One', 3), h('The Garden', 3, 'H3')],
        [h('Appendix D', 3, 'H3')],
        [h('Chapter 2 The Garden', 3, 'H3')],
    ],
)
def test_a_spelled_out_label_and_a_smaller_heading_that_names_the_chapter_end_them(tmp_path, end):
    """222r fix 5; not when the line is a running head."""
    (tmp_path / 'b').mkdir()
    name = end[0]['text']
    assert sections(tmp_path, ONE + A8 + end + [body(3)], G8)[0] == [([2, 2], 8, None)]
    assert sections(tmp_path / 'b', ONE + A8 + end + [body(3), body(4), P(name, 5), body(5), *then(6)], G8, n=7)[0] == [
        ([2, 2], 0, 'not_chapter_end')
    ]


@pytest.mark.parametrize('t', ['Appendix a list of rivers', 'Chapter in Review', 'Part 2 Drills', 'Drills'])
def test_a_smaller_heading_that_names_no_chapter_does_not(t):
    rs = rows((8, [('NOTES', 'H3'), ('1. See the river.', '')]), (9, [(t, 'H3'), (PROSE, '')]))
    assert not N.ends_chapter(rs, 2, 2)


def joined(tmp_path):
    """[(the line, the heading it became the start of, whether that was automatic)] of the last run."""
    log = json.loads((tmp_path / 'out.pdf.log.json').read_text())
    return [(row['text'], row['into'], bool(row.get('auto'))) for row in log.get('joined') or []]


@pytest.mark.parametrize('label', ['PART II', 'Part Two', 'PART 2', 'Chapter 2', 'Appendix B'])
def test_a_label_joined_to_a_smaller_heading_still_ends_them(tmp_path, label):
    """The label is part of the heading by the time the notes are read, and counts as it did above it."""
    got, ss, pdf, _ = sections(tmp_path, ONE + A4 + [P(label, 3), h('The Garden', 3, 'H3'), body(3), *then(4)], G4)
    assert joined(tmp_path) == [(label, 'The Garden', True)]
    assert got == [([2, 2], 4, None)] and len(tags(pdf)) == 4 and ss[0]['end']['level'] == 'H3'


@pytest.mark.parametrize('label', ['Section 2', 'Unit 2', 'Book II', 'Volume 2'])
def test_a_joined_label_of_another_kind_ends_them_no_more_than_above_the_heading(tmp_path, label):
    (tmp_path / 'b').mkdir()
    after = [P(label, 3), h('The Garden', 3, 'H3'), body(3), *then(4)]
    apart = {**WO, 'keep_apart': [{'page': 3, 'text': label, 'into': 'The Garden'}]}
    assert sections(tmp_path, ONE + A4 + after, G4)[0] == [([2, 2], 0, 'not_chapter_end')]
    assert joined(tmp_path) == [(label, 'The Garden', True)]
    ((_pages, built, why),) = sections(tmp_path / 'b', ONE + A4 + after, G4, wo=apart)[0]
    assert (built, why) == (0, 'not_chapter_end') and joined(tmp_path / 'b') == []


def test_a_label_above_the_notes_heading_itself_stays_apart_and_the_notes_are_built(tmp_path):
    opening = [h('Chapter One', 2, 'H1'), body(2), P('APPENDIX A', 2), h('Notes', 2, 'H2')]
    assert sections(tmp_path, opening + A4 + then(3), G4)[0] == [([2, 2], 4, None)]
    assert joined(tmp_path) == []


def test_a_subheading_that_begins_with_a_part_of_its_own_does_not_end_them(tmp_path):
    after = [h('Part 1: Methods', 3, 'H3'), body(3), *then(4)]
    assert sections(tmp_path, ONE + A4 + after, G4)[0] == [([2, 2], 0, 'not_chapter_end')]
    assert joined(tmp_path) == []


def test_a_joined_label_that_another_page_repeats_is_no_chapters(tmp_path):
    """The other page has the line further down, where it is no running head to the step that joins labels."""
    after = [P('PART II', 3), h('Drills', 3, 'H3'), body(3), body(4), body(5), P('PART II', 5), body(5), *then(6)]
    assert sections(tmp_path, ONE + A4 + after, G4, n=7)[0] == [([2, 2], 0, 'not_chapter_end')]
    assert joined(tmp_path) == [('PART II', 'Drills', True)]


SPLIT = {'S': 'P', 'lines': ['PART', 'II']}  # a label on two lines


@pytest.mark.parametrize('under', [[], [h('More Drills', 5, 'H3')]], ids=['a paragraph', 'above a heading'])
@pytest.mark.parametrize('top', [True, False], ids=['at the top', 'further down'])
def test_a_label_on_two_lines_that_another_page_repeats_is_no_chapters(tmp_path, top, under):
    """At the top of its page the repeat is a running head to the step that joins labels. Further down only the notes step can see it."""
    again = [{**SPLIT, 'page': 5}, *under]
    after = [{**SPLIT, 'page': 3}, h('Drills', 3, 'H3'), body(3), body(4)]
    after += [*again, body(5)] if top else [body(5), body(5), *again, body(5)]
    ((_pages, built, why),) = sections(tmp_path, ONE + A4 + [*after, *then(6)], G4, n=7)[0]
    assert (built, why) == (0, 'starts_inside_text' if top else 'not_chapter_end')
    assert (('PART II', 'Drills', True) in joined(tmp_path)) is not top


def test_a_label_on_two_lines_that_stands_on_no_other_page_ends_them(tmp_path):
    after = [{**SPLIT, 'page': 3}, h('Drills', 3, 'H3'), body(3), body(4), body(5), *then(6)]
    got, _, pdf, _ = sections(tmp_path, ONE + A4 + after, G4, n=7)
    assert got == [([2, 2], 4, None)] and len(tags(pdf)) == 4
    assert joined(tmp_path) == [('PART II', 'Drills', True)]


@pytest.mark.parametrize(
    'label,again,ends',
    [
        ('PART II', ['PART', 'II'], False),
        ('PART II', ['Part', 'ii'], False),
        ('PART II', ['212 PART', 'II'], False),
        ('PART II', ['PART 212', 'II'], False),
        ('PART II', ['PART', 'II 212'], False),
        ('PART II', ['PART', '212', 'II'], False),
        ('PART II', ['PART', 'III'], True),
        ('PART II', ['PART', 'II', 'III'], False),
        ('PART II', ['PART', 'II of the book'], True),
        ('PART II', ['II', 'PART'], True),
        ('Chapter 2', ['CHAPTER', '2'], False),
        ('Chapter 2', ['CHAPTER', '2 45'], False),
        ('Chapter 2', ['CHAPTER', '45'], True),
        ('Chapter 2', ['CHAPTER 4', '2'], True),  # chapter 4, on a page 2 of its own
    ],
)
def test_a_label_is_the_same_on_one_line_or_on_more(label, again, ends):
    heading = [{'pg': 9, 'text': t, 'level': 'H3', 'whole': False, 'label': label} for t in (label, 'Drills')]
    notes = rows((8, [('NOTES', 'H3'), ('1. See the river.', '')]))
    rs = notes + heading + rows((9, [(PROSE, '')]), (11, [(PROSE, ''), *((t, '') for t in again), (PROSE, '')]))
    assert N.ends_chapter(rs, 2, 2) is ends
    above = notes + rows((9, [(label, ''), ('Drills', 'H3'), (PROSE, '')])) + rs[5:]  # the label not joined
    assert N.ends_chapter(above, 2, 3) is ends


def test_the_lines_of_two_pages_make_no_label():
    rs = rows(
        (8, [('NOTES', 'H3')]), (9, [('PART II', ''), ('Drills', 'H3')]), (10, [('PART', '')]), (11, [('II', '')])
    )
    assert N.ends_chapter(rs, 1, 2)


@pytest.mark.parametrize(
    'label,lines,page,again,ends',
    [
        ('PART II', ['PART II', 'Drills'], 9, '', True),
        ('PART II', ['PART', 'II', 'Drills'], 9, '', True),  # a label on two lines
        ('PART II', ['PART', 'II', 'Drills'], 9, 'Part II 11', False),  # a running head
        ('PART II', ['PART II', 'Drills'], 8, '', False),  # a chapter begins on a page of its own
        ('Part 1', ['Part 1', 'Methods'], 9, '', True),
        ('', ['Part 1', 'Methods'], 9, '', False),  # the same words, but no label was joined
        ('SECTION 4', ['SECTION 4', 'Drills'], 9, '', False),
    ],
)
def test_a_joined_label_is_judged_as_if_it_stood_above_its_title(label, lines, page, again, ends):
    heading = [{'pg': page, 'text': t, 'level': 'H3', 'whole': False, 'label': label} for t in lines]
    notes = rows((8, [('NOTES', 'H3'), ('1. See the river.', '')]))
    rs = notes + heading + rows((page, [(PROSE, '')]), (11, [(again or PROSE, '')]))
    z, e, _, _ = N.chapter_end(rs, 0)
    assert (z, e) == (2, 2) and N.ends_chapter(rs, z, e) is ends


def test_a_running_head_under_a_misread_page_number_does_not_cut_the_last_note(tmp_path):
    """222r fix 3: the page holds only the end of note 9, which opens with a small letter. The head is not part of the note."""
    A, ga = lst(1, 8, 45, [3, 9], 'a')
    note = [
        {
            'S': 'P',
            'lines': [(X, '9. See the long passage on the river and the'), (D, 'harbor, which goes on for')],
            'page': 45,
        },
        P('2', 46),
        P('THE GARDEN IN WINTER', 46),
        ps('many pages and ends in the garden.', 46),
    ]
    got, _, pdf, _ = sections(
        tmp_path, [h('NOTES', 45, 'H3')] + A + note + [h('Chapter Three', 47, 'H1'), body(47)], ga, n=48
    )
    assert got == [([45, 46], 9, None)]
    assert said(pdf, tags(pdf)[-1]) == [
        '9. See the long passage on the river and the',
        'harbor, which goes on for',
        'many pages and ends in the garden.',
    ]


def test_a_next_chapter_whose_title_has_no_tag_ends_them_by_its_number(tmp_path):
    A, ga = lst(1, 8, 45, [3, 9], 'a')
    got, ss, pdf, _ = sections(
        tmp_path,
        [h('NOTES', 45, 'H3')]
        + A
        + [P('2', 46), P('THE GARDEN IN WINTER', 46), ps(PROSE.capitalize(), 46), body(46), body(47)],
        ga,
        n=48,
    )
    assert got == [([45, 45], 8, None)] and ss[0]['end'] == {'page': 46, 'text': '2', 'level': ''}


def rows(*pages):
    return [{'pg': pg, 'text': t, 'level': lv, 'whole': True} for pg, ls in pages for t, lv in ls]


NEXT = [('2', ''), ('THE GARDEN IN WINTER', ''), (PROSE.capitalize(), '')]


@pytest.mark.parametrize(
    'page,ls,more,ends',
    [
        (88, NEXT, [], True),
        (30, NEXT, [], False),  # the page's own number
        (88, [('2', ''), ('The Garden in Winter', ''), (PROSE, '')], [], False),
        (88, [(PROSE, ''), (PROSE, '')] + NEXT, [], False),
        (
            88,
            NEXT,
            [(89, [('THE GARDEN IN WINTER', ''), (PROSE, '')])],
            False,
        ),  # a running head under a misread page number
        (
            88,
            NEXT[:2] + [('many pages and ends in the garden.', '')],
            [],
            False,
        ),  # and one over the end of the last note (222r fix 3)
        (88, NEXT[:2] + [('3. See the river, p. 4.', '')], [], False),
    ],
)  # and one with the count going on
def test_what_opens_a_chapter_with_no_heading_tag(page, ls, more, ends):
    rs = rows(
        (page - 1, [('NOTES', 'H3'), ('1. See the river.', ''), ('2. See the harbor.', '')]),
        (page, ls),
        *more,
        (page + 3, [('Chapter Three', 'H1')]),
    )
    z, e, _, n = N.chapter_end(rs, 0)
    assert n >= 2 and (rs[e]['text'] == '2') is ends and N.ends_chapter(rs, z, e)


# ------------------------------------------------------------------ what is left as it was
Q, GQ = items([(X, f'{i}. {w} and the garden') for i, w in enumerate(W[:6], 1)], [1, 2, 3, 4, 5], 2, 'q')
TBL = {'t': {'S': 'Table'}, 'r': {'S': 'TR', 'in': 't'}, 'd1': {'S': 'TD', 'in': 'r'}, 'd2': {'S': 'TD', 'in': 'r'}}
CELLS = [{'S': 'P', 'text': 'copper', 'page': 2, 'in': 'd1'}, {'S': 'P', 'text': 'lantern', 'page': 2, 'in': 'd2'}]
B4, GB4 = lst(5, 8, 3, [3], 'b')


@pytest.mark.parametrize(
    'blocks,groups,want',
    [
        ([h('Chapter One', 2), *Q, h('Chapter Two', 3)], GQ, []),  # a numbered list, no "Notes" heading
        (
            [h('Chapter One', 2, 'H1'), body(2), h('NOTES', 2, 'H3'), *A4, h('Drills', 3, 'H3'), body(3), *then(5)],
            G4,
            ['not_chapter_end'],
        ),  # 217r C1
        (
            [h('Chapter One', 2, 'H1'), body(2), P('NOTES', 2), *A4, h('Results', 3, 'H3'), body(3), *then(5)],
            G4,
            ['not_chapter_end'],
        ),
        (
            [h('Chapter One', 2, 'H1'), P('NOTES', 2), *A4, h('Chapter Two', 2), body(2)],
            G4,
            ['not_chapter_end'],
        ),  # a chapter begins on a page of its own
        ([h('Chapter One', 2, 'H1'), P('NOTES', 2), *Q, body(3), body(4)], GQ, ['text_after']),
        (
            [*ONE, *A8, ps('The Garden in Winter', 3), body(3), body(4), body(5), *then(6)],
            G8,
            ['text_after'],
        ),  # the next title has no tag
        ([*ONE, *A4, *CELLS, *B4, *then(5)], {**G4, **GB4, **TBL}, ['table_inside']),
        ([h('NOTES', 2), *lst(5, 12, 2, [3], 'a')[0], *then(3)], lst(5, 12, 2, [3], 'a')[1], ['no_numbered_notes']),
        ([h('NOTES', 2), body(2), *then(3)], {}, ['no_numbered_notes']),
    ],
)
def test_what_stays_as_it_was(tmp_path, blocks, groups, want):
    a = sections(tmp_path, blocks, groups)
    (tmp_path / 'off').mkdir()
    assert [w for _, _, w in a[0]] == want and not tags(a[2]) and 'notes_built' not in a[3]['structure_rules']
    assert shape(doc(a[2])) == shape(
        doc(sections(tmp_path / 'off', blocks, groups, env={'APPLY_CHAPTER_NOTES': 'off'})[2])
    )  # not one tag is different


def test_a_list_just_above_the_heading_stays_a_list(tmp_path):
    got, _, pdf, _ = sections(
        tmp_path, [h('Chapter One', 2, 'H1'), *Q, h('NOTES', 2, 'H3'), *A2, *then(3)], {**GQ, **G2}
    )
    assert got == [([2, 2], 2, None)] and len(tags(pdf, 'L')) == 1 and len(tags(pdf, 'LI')) == 6


def test_a_notes_line_in_the_contents_or_the_index_is_no_section(tmp_path):
    pdf, nl, _ = case(
        tmp_path,
        [h('NOTES', 6, 'H3')] + lst(1, 4, 6, [3], 'a')[0],
        {'sections': {'index_from': 6}},
        groups=lst(1, 4, 6, [3], 'a')[1],
    )
    assert nl is None and not tags(pdf)


@pytest.mark.parametrize(
    'k', [{'role': 'original'}, {'env': {'APPLY_CHAPTER_NOTES': 'off'}}, {'env': {'APPLY_NOTE_LINES': 'off'}}]
)
def test_a_publishers_pdf_and_the_switches_leave_it(tmp_path, k):
    pdf, nl, _ = case(tmp_path, ONE + A8 + then(3), WO, groups=G8, **k)
    assert not nl and not tags(pdf)


def test_only_the_range_is_built_when_the_ai_gave_one(tmp_path):
    """With the switch off: the notes at the end of a chapter then stay as they were (test_notes_reach.py has the rest)."""
    B, gb = lst(1, 6, 6, [3], 'b')
    pdf, nl, _ = case(
        tmp_path,
        ONE + A8 + then(3) + [h('Notes', 6, 'H1')] + B,
        {'sections': {'notes_pages': [6, 6]}},
        groups={**G8, **gb},
        env={'APPLY_NOTES_REACH': 'off'},
    )
    assert (nl['pages'], nl['notes']) == ([6, 6], 6) and 'sections' not in nl and len(tags(pdf)) == 6


def test_with_no_range_the_notes_at_the_back_are_a_section_too(tmp_path):
    B, gb = lst(1, 6, 6, [3], 'b')
    assert sections(tmp_path, ONE + A8 + then(3) + [h('Notes', 6, 'H1')] + B, {**G8, **gb})[0] == [
        ([2, 2], 8, None),
        ([6, 6], 6, None),
    ]


# ------------------------------------------------------------------ the last note, which no number closes
def last(n):
    return {
        'S': 'P',
        'lines': [(X, f'{n} These remarks are only a first reading of the harbor'), (D, 'and of the garden.')],
        'page': 2,
    }


def test_a_last_number_misread_is_read_as_the_next_note_or_named(tmp_path):
    """217r C2: "n." is 11 where note 11 comes; elsewhere a short mark is only named."""
    A, ga = lst(1, 10, 2, [3, 9], 'a')
    got, _, pdf, _ = sections(tmp_path, ONE + A + [last('n.')] + then(3), ga)
    assert got == [([2, 2], 11, None)] and said(pdf, tags(pdf)[-1])[0].startswith('n. These')  # the text stays as it is
    for i, mark in enumerate(('n.', 'II.', 'll.')):
        d = tmp_path / str(i)
        d.mkdir()
        got, ss, pdf, ver = sections(d, ONE + A8 + [last(mark)] + then(3), G8)
        assert (
            got == [([2, 2], 8, None)]
            and [(u['page'], u.get('maybe')) for u in ss[0]['unsure']] == [(2, True)]
            and said(pdf, tags(pdf)[-1]) == plain(two(8))
        )
        x = ver['structure_rules']['notes_built']
        assert (x['maybe'], x['left']) == ([2], [])


@pytest.mark.parametrize('mark', ['n. d.', 'n. p.', 'n. s.'])
def test_no_date_after_note_10_is_not_note_11(tmp_path, mark):
    """222r fix 4: it stays a paragraph, and is named."""
    A, ga = lst(1, 10, 2, [3, 9], 'a')
    got, ss, pdf, _ = sections(tmp_path, ONE + A + [last(mark)] + then(3), ga)
    assert (
        got == [([2, 2], 10, None)]
        and said(pdf, tags(pdf)[-1]) == plain(two(10))
        and [u.get('maybe') for u in ss[0]['unsure']] == [True]
    )


@pytest.mark.parametrize(
    'mark,odd', [('n.', True), ('II.', True), ('ll)', True), ('cf.', False), ('J.', False), ('See', False)]
)
def test_the_check_looks_for_a_misread_number_without_the_builds_reading(tmp_path, mark, odd):
    """The last note took in a paragraph that opens with a word; in the finished file that word is a short mark."""
    out = str(tmp_path / 'out.pdf')
    pdf, nl, _ = case(tmp_path, ONE + A8 + [last('So')] + then(3), WO, groups=G8)
    assert nl['sections'][0]['notes'] == 8
    pdf.close()
    with pikepdf.open(out, allow_overwriting_input=True) as p:
        c = p.pages[1].Contents.read_bytes()
        assert c.count(b'(So These') == 1
        p.pages[1].Contents = p.make_stream(
            c.replace(b'(So These', b'(' + mark.replace(')', r'\)').encode() + b' These')
        )
        p.save(out)
    run('verify.py', str(tmp_path / 'b.pdf'), out, '--role=intake')
    probs = [q['why'] for q in json.load(open(out + '.verify.json'))['note_lines']['chapters'][0]['problems']]
    assert any('misread' in q for q in probs) is odd


@pytest.mark.parametrize(
    'extra,listed',
    [
        ([ps('This chapter was first read at the harbor meeting in winter.', 2)], 'This chapter was first read'),
        ([ps('Copper Lantern, Stone Harbor School', 2)], 'Copper Lantern'),
        ([ps('The Garden in Winter', 2), ps(PROSE, 2)], 'The Garden in Winter'),
        ([ps('2, p. 27.', 2)], None),
        ([ps('and the end of the note, p. 4.', 2)], None),
        ([], None),
    ],
)
def test_text_the_last_note_took_in_from_a_tag_of_its_own_is_listed(tmp_path, extra, listed):
    """217r C4."""
    got, ss, _, ver = sections(tmp_path, ONE + A8 + extra + then(3), G8)
    assert got == [([2, 2], 8, None)]
    assert (ss[0].get('last_note') or {}).get('also', '').startswith(listed or '') and ('last_note' in ss[0]) is bool(
        listed
    )
    assert ver['structure_rules']['notes_built'].get('last_note') == ([2] if listed else None)


def test_a_count_that_goes_on_past_the_end_is_listed(tmp_path):
    """217r C3: notes 9 to 14 stand under the next chapter's title."""
    B, gb = lst(9, 14, 3, [3], 'b')
    got, ss, _, ver = sections(tmp_path, ONE + A8 + [h('Chapter Two', 3, 'H1')] + B + then(5), {**G8, **gb})
    assert got == [([2, 2], 8, None)] and ss[0]['goes_on'] == [3] == ver['structure_rules']['notes_built']['goes_on']


def test_a_point_in_parentheses_at_a_lines_start_is_no_note():
    """Note 1's second line opens "(2)" on the margin: the sentence's own second point. Where the numbers stand it could be a note."""

    def r(x):
        return read(
            [('NOTES', D), ('1. The river had (1) a harbor and', X), ('(2) a garden, p. 4.', x)]
            + [(t, q) for i in range(2, 6) for q, t in two(i)]
        )

    a, b = r(D), r(X)
    assert (a['why'], a['notes'], a['unread']) == (None, 5, 0) and b['notes'] < 5


@pytest.mark.parametrize('shared', [True, False])
def test_a_last_note_set_off_is_not_hidden_when_the_notes_are_numbered_in_parentheses(tmp_path, shared):
    """222r fix 2: "(8)" stands on the margin, away from the other numbers. The section is refused, and review.md says so."""

    def n(i, x):
        return [(x, f'({i}) See the river and the'), (D, 'garden, p. 4.')]

    A = [
        {'S': 'P', 'lines': ls, 'page': 2}
        for ls in ([n(i, X) for i in range(1, 7)] + ([n(7, X) + n(8, D)] if shared else [n(7, X), n(8, D)]))
    ]
    got, ss, _, _ = sections(tmp_path, ONE + A + then(3), {})
    assert got == [([2, 2], 0, 'text_after')] and ss[0]['read'] >= N.NOTES_MIN


def read(*pages):
    """read_notes() on made-up lines: each page's [(text, how far in it starts)]."""
    units = [
        [
            dict(
                text=ch,
                x0=60 + q + 5.2 * i,
                x1=65 + q + 5.2 * i,
                top=80 + 14 * k,
                bottom=90 + 14 * k,
                size=10,
                upright=True,
                pg=9 + p,
            )
            for i, ch in enumerate(t)
        ]
        for p, ls in enumerate(pages)
        for k, (t, q) in enumerate(ls)
    ]
    return N.read_notes(units, {0}, lambda cs: ''.join(c['text'] for c in cs), chapter=True)


def test_two_notes_and_one_turnover_at_the_foot_of_the_first_page_are_read():
    """The numbers are indented, and two of the three lines open with one: their place is not the margin."""

    def n(i):
        return [(t, q) for q, t in two(i)]

    r = read([('NOTES', D), *n(1), n(2)[0]], *([x for i in range(k, k + 8) for x in n(i)] for k in (3, 11, 19)))
    assert (r['why'], r['notes'], r['unread'], r['usual']) == (None, 26, 0, X)


@pytest.mark.parametrize('count,why', [(16, None), (9, 'numbers_not_read')])
def test_one_number_missing_from_the_text_leaves_one_place_to_a_person(count, why):
    ls = [(t, q) for i in range(1, count + 1) for q, t in two(i)]
    k = next(k for k, (t, _) in enumerate(ls) if t.startswith('6. '))
    ls[k] = (ls[k][0][3:], D)
    r = read([('NOTES', D), *ls])
    assert (r['why'], r['unread']) == (why, 2) and [g['n'] for g in r['groups'] if g['kind'] == 'unsure'] == [5]


# ------------------------------------------------------------------ what a person is told
def ch(**k):
    return nb(**{'pages': [20, 61], 'on': [20, 21, 60, 61], 'chapters': 2, 'tag_pages': [20, 21, 60, 61], **k})


def test_the_count_names_the_notes_pages_and_never_the_chapters_between():
    """217r C5."""
    assert counted(ch()) == []
    (r,) = counted(ch(maybe=[21], goes_on=[62], last_note=[60]))
    assert r['what'] == 'Endnotes built from their printed lines: 90 on PDF 20–21, PDF 60–61' and r['pages'] == [
        21,
        60,
        62,
    ]
    assert all(
        t in r['why']
        for t in (
            'may be another note whose number was misread',
            "goes on after the end of a chapter's notes on PDF 62",
            'had a tag of its own',
        )
    )


def test_the_ai_item_is_matched_by_the_pages_it_names():
    def d(pages, what='The notes sections are left as they are', why='They are tagged as lists'):
        return {'what': what, 'why': why, 'pages': pages, 'topic': 'Tables and Lists'}

    assert (
        SR.notes_said(ch(), [d([40])]) == []
        and SR.notes_said(ch(), [d([40, 60])]) == [0]
        and SR.answered(ch(), [d([60])]) == set()
    )
    s = SR.page_notes(ch(), [d([60])])[0]
    assert (
        s.endswith('Of the pages this item names, they stand on PDF 60.')
        and 'at the ends of 2 chapters' in s
        and 'PDF 20–61' not in s
    )
    assert (
        SR.notes_said(nb(), [d([20, 21, 22, 23, 24])]) == []
    )  # the range of the whole book's notes: only by what the item leaves


def test_review_md_lists_each_section_and_only_refusals_of_real_notes(tmp_path):
    from test_band_whole_lines import report

    def s(p, n=0, **k):
        return {'heading': 'NOTES', 'pages': p, 'end': None, 'notes': n, 'seconds': 0, **k}

    log = {
        'note_lines': {
            'chapters': True,
            'notes': 9,
            'sections': [
                s(
                    [1, 1],
                    9,
                    unsure=[{'page': 1, 'starts': 'II. See the river', 'maybe': True}],
                    goes_on=[2],
                    last_note={'page': 1, 'starts': '9.', 'also': 'Copper Lantern', 'also_page': 1},
                ),
                s([2, 2], refused={'why': 'text_after'}, read=6),
                s([2, 2], refused={'why': 'not_chapter_end'}),
            ],
        }
    }
    md, rec = report(tmp_path, [], log)
    part = md[md.index('Endnotes At the Ends of Chapters') :].split('\n### ')[0]
    assert (
        '- PDF 1: 9 notes built' in part
        and 'it may be another note, its number misread: "II. See the river"' in part
        and 'the count of notes goes on here' in part
    )
    assert (
        'had a tag of its own' in part
        and '"Copper Lantern"' in part
        and '- PDF 2: left as they were, because ' + N.SAID['text_after'] in part
    )
    assert (
        N.SAID['not_chapter_end'] not in md
        and rec['apply']['note_lines'] == log['note_lines']
        and not re.search(r'\b(?:None|we)\b', part)
    )
    (tmp_path / 'n').mkdir()
    log['note_lines'].update(notes=0, sections=log['note_lines']['sections'][2:])
    assert 'the Ends of Chapters' not in report(tmp_path / 'n', [], log)[0]


def test_the_refusal_of_a_real_count_is_told_and_a_short_list_is_not(tmp_path):
    after = [ps('The Garden in Winter', 3), body(3), body(4), body(5)]
    for i, (A, G, n) in enumerate(((A8, G8, 8), (A4, G4, None))):
        d = tmp_path / str(i)
        d.mkdir()
        got, ss, _, _ = sections(d, ONE + A + after + then(6), G)
        assert got[0][1:] == (0, 'text_after') and ss[0].get('read') == n
