"""#227 (rows 15a and 15b): a chapter's label and subtitle become part of its title (lib/joinheads.py, apply.py's op_join). Made-up books only."""

import copy
import dataclasses

import pikepdf
import pytest

import test_table_kids
from lib import carryover, joinheads, rankgroups, workorder_check
from review import core
from test_table_kids import E, case, elems, row, table

LEVEL = {'H1': 1, 'H2': 2, 'H3': 3, 'H4': 4, 'H5': 5}


def piece(tag, at, kind='H2', page=1, top=None, x=72, parent='doc', lang=None, held=None, text='First Steps'):
    if top is None:
        top = 100 + 20 * at
    pages = frozenset([page] if page else [])
    return joinheads.Piece(tag, parent, at, pages, kind, (x, top, x + 100, top + 12), lang, held, text)


def planned(pairs, *pieces, quiet=(), levels=None, was=None):
    """({the heading: (lines before, lines after)}, [why each other pair was refused])."""
    if levels is None:
        in_order = sorted(pieces, key=lambda p: p.at)
        levels = [(p.tag, LEVEL[p.kind]) for p in in_order if p.kind in LEVEL]
    rows = [{'obj': a, 'into': b} for a, b in pairs]
    joins, refused = joinheads.plan(rows, {p.tag: p for p in pieces}, lambda _parent, i: i in quiet, levels, was)
    return {j.into: (j.before, j.after) for j in joins}, [why for _row, why in refused]


# ------------------------------------------------------------------ the plan
def test_a_label_and_a_subtitle_go_into_the_title_between_them():
    pieces = piece('label', 0, 'P', text='CHAPTER 3'), piece('title', 1), piece('sub', 2, 'H3')
    assert planned([('label', 'title'), ('sub', 'title')], *pieces) == ({'title': (('label',), ('sub',))}, [])


def test_a_line_past_another_one_is_reached_through_it_only():
    pieces = piece('title', 0), piece('a', 1, 'H3'), piece('b', 2, 'P')
    assert planned([('b', 'title'), ('a', 'title')], *pieces) == ({'title': ((), ('a', 'b'))}, [])
    assert planned([('b', 'title')], *pieces) == ({}, [joinheads.BETWEEN])
    # an empty tag between them says nothing
    assert planned([('b', 'title')], *pieces, quiet={1}) == ({'title': ((), ('b',))}, [])


def test_no_paragraph_is_reached_through_another_one():
    """Three paragraphs named for one title: the first goes into it, and the text of the chapter does not follow it."""
    pieces = piece('title', 0), *(piece(name, at, 'P') for at, name in enumerate('abc', 1))
    assert planned([('a', 'title'), ('b', 'title'), ('c', 'title')], *pieces) == (
        {'title': ((), ('a',))},
        [joinheads.BETWEEN] * 2,
    )


@pytest.mark.parametrize('inside', ['line', 'title'])
def test_no_line_of_a_table_or_list_is_joined(inside):
    pieces = [dataclasses.replace(p, inside=p.tag == inside) for p in (piece('title', 0), piece('line', 1, 'H3'))]
    assert planned([('line', 'title')], *pieces) == ({}, [joinheads.INSIDE])


def test_a_line_that_the_same_order_makes_a_paragraph_still_holds_the_heading_below_it():
    """H2, H4, H5: the H4 becomes a paragraph (level 0 in the end) and would go into the H2, which leaves the H5 right under the H2."""
    pieces = piece('title', 0), piece('sub', 1, 'P')
    levels, was = [('book', 1), ('title', 2), ('sub', 0), ('child', 5)], {'title': 2, 'sub': 4, 'child': 5}
    assert planned([('sub', 'title')], *pieces, levels=levels, was=was) == ({}, [joinheads.SKIPS])
    levels[-1] = ('child', 3)  # the child is raised too
    assert planned([('sub', 'title')], *pieces, levels=levels, was=was) == ({'title': ((), ('sub',))}, [])


@pytest.mark.parametrize(
    'line, head, why',
    [
        ({'page': 2}, {}, joinheads.PAGES),
        ({'parent': 'box'}, {}, joinheads.APART),
        ({'kind': 'Figure'}, {}, joinheads.NO_LINE),
        ({}, {'kind': 'P'}, joinheads.NO_HEADING),
        ({'page': None}, {}, joinheads.NO_TEXT),
        ({'lang': 'ja'}, {}, joinheads.LANGUAGE),
        ({}, {'lang': 'haw'}, joinheads.LANGUAGE),
        ({'held': 'it holds a link'}, {}, 'it holds a link'),
        ({}, {'held': 'it has a name'}, 'it has a name'),
    ],
)
def test_what_keeps_two_lines_apart(line, head, why):
    a = piece('a', 0, **{'kind': 'H3', **line})
    b = piece('b', 1, **{'kind': 'H2', **head})
    assert planned([('a', 'b')], a, b) == ({}, [why])


def test_rows_that_name_no_pair():
    pieces = piece('a', 0), piece('b', 1), piece('c', 2)
    assert planned([('a', 'a'), ('a', None), ('a', 'gone'), ('x', 'b')], *pieces) == (
        {},
        [joinheads.ITSELF, joinheads.FORM, joinheads.GONE, joinheads.GONE],
    )
    assert planned([('b', 'a'), ('b', 'c')], *pieces) == ({'a': ((), ('b',))}, [joinheads.TWICE])
    assert planned([('a', 'b'), ('b', 'c')], *pieces) == ({'c': (('b',), ())}, [joinheads.CHAIN])


def test_rows_of_another_form():
    joins, refused = joinheads.plan(['x', 7, None, {'obj': [1], 'into': {}}], {}, lambda *_: False, [])
    assert not joins
    assert [why for _row, why in refused] == [joinheads.FORM] * 4


def test_no_heading_is_left_two_levels_below_the_one_before_it():
    """An H4 subtitle with an H5 under it: without the H4, the H5 stands right under the H2."""
    pieces = piece('title', 0, 'H2'), piece('sub', 1, 'H4')
    book = [('book', 1), ('title', 2), ('sub', 4)]
    assert planned([('sub', 'title')], *pieces, levels=[*book, ('child', 5)]) == ({}, [joinheads.SKIPS])
    assert planned([('sub', 'title')], *pieces, levels=[*book, ('next', 3)]) == ({'title': ((), ('sub',))}, [])


def test_a_gap_that_was_there_before_is_no_reason():
    """The H4 right under the title stands two levels down with the subtitle and without it."""
    pieces = piece('title', 0), piece('sub', 1)
    levels = [('title', 2), ('sub', 2), ('child', 4)]
    assert planned([('sub', 'title')], *pieces, levels=levels) == ({'title': ((), ('sub',))}, [])


def test_the_words_come_in_printed_order():
    pieces = (
        piece('title', 0, top=200),
        piece('over', 1, 'H3', top=100, text='PART TWO'),
        piece('right', 2, 'P', top=201, x=300),
    )
    assert planned([('over', 'title'), ('right', 'title')], *pieces) == ({'title': (('over',), ('right',))}, [])


# ------------------------------------------------------------------ which line belongs to a title
@pytest.mark.parametrize(
    'line, head, why',
    [
        ('H2', 'H3', joinheads.HIGHER),
        ('H1', 'H2', joinheads.HIGHER),  # the book's only H1
        ('H2', 'H2', None),
        ('H3', 'H2', None),
    ],
)
def test_a_heading_never_goes_into_a_lower_one(line, head, why):
    pieces = piece('line', 0, line), piece('head', 1, head)
    joins, refused = planned([('line', 'head')], *pieces)
    assert refused == ([why] if why else [])
    assert bool(joins) == (why is None)


@pytest.mark.parametrize(
    'line_given, head_given, why',
    [
        (False, True, None),
        (True, True, joinheads.HIGHER),
        (True, False, joinheads.HIGHER),
        (False, False, joinheads.HIGHER),
    ],
)
@pytest.mark.parametrize('kind', ['H1', 'H2'])
def test_a_line_without_a_level_of_its_own_takes_the_level_given_to_its_title(kind, line_given, head_given, why):
    line_ = dataclasses.replace(piece('line', 2, kind), given=line_given)
    head = dataclasses.replace(piece('head', 3, 'H3'), given=head_given)
    joins, refused = planned([('line', 'head')], piece('book', 0, 'H1'), piece('part', 1, 'H2'), line_, head)
    assert refused == ([why] if why else [])
    assert bool(joins) == (why is None)


@pytest.mark.parametrize(
    'others, joined',
    [
        ([], False),
        ([('book', 1)], True),
        ([('chapter', 2)], False),
    ],
)
def test_the_only_h1_is_never_folded_into_a_lower_heading(others, joined):
    line_, head = piece('line', 0, 'H1'), dataclasses.replace(piece('head', 1, 'H2'), given=True)
    joins, refused = planned([('line', 'head')], line_, head, levels=[*others, ('line', 1), ('head', 2)])
    assert refused == ([] if joined else [joinheads.HIGHER])
    assert bool(joins) == joined


def test_two_h1s_that_are_both_folded_do_not_count_for_each_other():
    """Whichever pair comes first, neither the title of the book nor a label is taken for an H1 that stays."""
    pieces = [
        piece('a', 0, 'H1'),
        dataclasses.replace(piece('x', 1, 'H2'), given=True),
        piece('b', 2, 'H1'),
        dataclasses.replace(piece('y', 3, 'H2'), given=True),
    ]
    assert planned([('a', 'x'), ('b', 'y')], *pieces) == ({}, [joinheads.HIGHER] * 2)


LONG = 'the boats came in before the rain and the men carried the nets up to the houses while it was still light'


@pytest.mark.parametrize(
    'text, above, below',
    [
        ('CHAPTER 3', True, True),
        ('Part Two', True, True),
        ('Appendix A', True, True),
        ('MOKUNA IV', True, True),
        ('1941', True, True),
        ('First Steps', False, True),
        ('First Steps by the Water', False, True),
        ('What Is a Harbor?', False, True),
        ('Table 3', False, True),
        ('The boats came in. The men carried the nets.', False, False),
        ('The boats came in.', False, False),
        ('1. Q. Is it far?', False, False),
        ('Answer the following:', False, False),
        (LONG, False, False),
        ('', False, False),
    ],
)
def test_a_paragraph_is_a_part_of_a_title_only_as_a_label_or_a_short_subtitle(text, above, below):
    head = piece('title', 1)
    for at, fits in ((0, above), (2, below)):
        joins, refused = planned([('line', 'title')], piece('line', at, 'P', text=text), head)
        assert (bool(joins), refused) == (fits, [] if fits else [joinheads.PROSE])


@pytest.mark.parametrize('kind', ['P', 'H3'])
@pytest.mark.parametrize('text', ['12', '512', 'xii'])
def test_a_number_alone_is_a_label_above_the_title_and_a_page_number_below_it(kind, text):
    head = piece('title', 1)
    assert planned([('line', 'title')], piece('line', 0, kind, text=text), head) == ({'title': (('line',), ())}, [])
    assert planned([('line', 'title')], piece('line', 2, kind, text=text), head) == ({}, [joinheads.NUMBER])


@pytest.mark.parametrize(
    'text, fits',
    [
        ('The boats came in. The men carried the nets.', False),
        ('The boats came in. The men carried the nets', False),
        ('Why did they leave? Nobody knew.', False),
        ('What Is a Harbor? An Introduction', True),
        ('Dr. Example and the Boats', True),
        ('A. B. Example and the Boats', True),
        ('CHAPTER THREE. Setting Up', True),
        ('3. Setting Up', True),
        ('MIX', True),
    ],
)
def test_several_sentences_are_no_title_whatever_their_tag_says(text, fits):
    joins, refused = planned([('line', 'title')], piece('title', 0), piece('line', 1, 'H3', text=text))
    assert (bool(joins), refused) == (fits, [] if fits else [joinheads.PROSE])


@pytest.mark.parametrize(
    'text, kind, author',
    [
        *[
            (text, kind, True)
            for kind in ('P', 'H3')
            for text in (
                'Photos by Ann Example',
                'Retold by Ann Example',
                'Story by Ann Example',
                'Translated by Ann Example',
                'Text and photographs by Ann Example',
                'Translated from the Japanese by Ann Example',
                'As told to Ann Example',
                '— Ann Example',
                '— Ann Example, Harbor School',
            )
        ],
        ('A true story told by Ann', 'P', True),
        ('A Harbor Tale by Ann Example', 'P', True),
        ('— Ann', 'P', True),
        ('A Story by the Sea', 'H3', False),
        ('Step by Step', 'P', False),
        ('— A Memoir', 'P', False),
        ('by Ann Example', 'P', True),
        ('By the Sea', 'P', True),  # a paragraph that begins so stays a paragraph
        ('With Ben Example', 'P', True),
        ('Edited by Ann Example', 'H3', True),
        ('Selected and translated by A. B. Example', 'H3', True),
        ('BY ANN EXAMPLE', 'H3', True),
        ('By Ann Example and Ben Sample', 'H3', True),
        ('By the Sea', 'H3', False),
        ('By Land and Sea', 'H3', False),
        ('With Notes on the Boats', 'H3', False),
    ],
)
def test_a_byline_is_no_part_of_a_title(text, kind, author):
    joins, refused = planned([('line', 'title')], piece('title', 0), piece('line', 1, kind, text=text))
    assert refused == ([joinheads.AUTHOR] if author else [])
    assert bool(joins) != author


def test_a_text_that_is_tagged_as_a_heading_stays_apart():
    pieces = piece('title', 0), piece('line', 1, 'H3', text=f'{LONG} {LONG}')
    assert planned([('line', 'title')], *pieces) == ({}, [joinheads.PROSE])


# ------------------------------------------------------------------ the finished file
def line(kind, name, y, page=1, **keys):
    return E(kind, name, at=(page, y, 72), **keys)


def join(*pairs, retype=()):
    """A work order from names: join each pair, and give each (name, type) of retype its type."""

    def build(at):
        wo = {'join': [{'obj': at[a], 'into': at[b]} for a, b in pairs]}
        if retype:
            wo['retype'] = [{'obj': at[name], 'type': kind} for name, kind in retype]
        return wo

    return build


def bookmarks(pdf, _rolemap):
    def walk(items):
        return [(item.title, walk(item.children)) for item in items]

    with pdf.open_outline() as outline:
        return walk(outline.root)


def test_a_chapter_is_announced_once(tmp_path):
    """As an automatic tagger leaves it: the label a paragraph, the title and the subtitle two headings."""
    tree = [
        line('H1', 'Book', 40),
        line('P', 'CHAPTER 3', 60, 2),
        line('H2', 'Setting Up', 80, 2),
        line('H3', 'First Steps', 100, 2),
        line('P', 'text', 140, 2),
        line('H3', 'A Section', 180, 2),
    ]
    wo = join(('CHAPTER 3', 'Setting Up'), ('First Steps', 'Setting Up'), retype=[('First Steps', 'H3')])
    got, log, marks = case(tmp_path, tree, wo, look=bookmarks)
    assert got == 'H1 Book, H2 Setting Up, P text, H3 A Section'
    assert marks == [('Book', [('CHAPTER 3 Setting Up First Steps', [('A Section', [])])])]
    assert [(j['text'], j['into'], j['page']) for j in log['joined']] == [
        ('CHAPTER 3', 'Setting Up', 2),
        ('First Steps', 'Setting Up', 2),
    ]
    assert log['joined'][-1]['reads'].split() == ['CHAPTER', '3', 'Setting', 'Up', 'First', 'Steps']
    assert not log['rejected']
    assert log['applied']['retype: not needed, its text is part of the heading it was joined to'] == 1


def test_a_subtitle_with_a_heading_below_it_stays_and_is_listed(tmp_path):
    tree = [line('H1', 'Book', 40), line('H2', 'Title', 80), line('H4', 'Subtitle', 100), line('H5', 'Child', 140)]
    got, log, _ = case(tmp_path, tree, join(('Subtitle', 'Title')))
    assert got == 'H1 Book, H2 Title, H4 Subtitle, H5 Child'
    assert [r['why'] for r in log['rejected']] == [joinheads.SKIPS]
    assert 'joined' not in log


def test_the_levels_are_those_of_the_same_order(tmp_path):
    """The child becomes an H3 in the same order, so nothing is skipped without the subtitle."""
    tree = [line('H1', 'Book', 40), line('P', 'Title', 80), line('H4', 'Subtitle', 100), line('H5', 'Child', 140)]
    got, log, _ = case(tmp_path, tree, join(('Subtitle', 'Title'), retype=[('Title', 'H2'), ('Child', 'H3')]))
    assert got == 'H1 Book, H2 Title, H3 Child'
    assert not log['rejected']


def test_a_subtitle_that_becomes_a_paragraph_and_is_joined_strands_no_heading(tmp_path):
    """Both decisions together would leave H1, H2, H5. Neither is carried out: the subtitle stays the H4 that the H5 stands under."""
    tree = [line('H1', 'Book', 40), line('H2', 'Title', 80), line('H4', 'Subtitle', 100), line('H5', 'Child', 140)]
    got, log, _ = case(tmp_path, tree, join(('Subtitle', 'Title'), retype=[('Subtitle', 'P')]))
    assert got == 'H1 Book, H2 Title, H4 Subtitle, H5 Child'
    assert [r['why'] for r in log['rejected']] == [joinheads.SKIPS] * 2
    assert 'joined' not in log


@pytest.mark.parametrize('style, target', [('H4', 'P'), ('H4', 'Span'), ('Subhead', 'P')])
def test_a_style_made_text_strands_no_heading_when_a_join_is_refused(tmp_path, style, target):
    """The same as above, with the whole style made text: H1, H2, H3, H4, H5 would end as H1, H2, H3, P, H5. Another line of that style, with no
    join and no heading below it, does become text."""
    tree = [
        line('H1', 'Book', 40),
        line('H2', 'Part', 60),
        line('H3', 'Title', 80),
        line(style, 'Subtitle', 100),
        line('H5', 'Child', 140),
        line('H3', 'Next', 180),
        line(style, 'Lone', 200),
    ]

    got, log, _ = case(
        tmp_path, tree, lambda at: {**join(('Subtitle', 'Title'))(at), 'rolemap': {style: target}}, {'Subhead': 'H4'}
    )
    text = target if style == 'H4' else style
    assert got == f'H1 Book, H2 Part, H3 Title, H4 Subtitle, H5 Child, H3 Next, {text} Lone'
    join_refused, style_refused = log['rejected']
    assert join_refused['op'].startswith('join ')
    assert style_refused['op'].startswith(f'rolemap {style} → {target}, ')
    assert style_refused['why'] == joinheads.SKIPS
    assert 'joined' not in log


def test_a_style_made_text_strands_no_heading_whatever_refused_the_join(tmp_path):
    """The join is refused because a line stands between the two, not because of the outline."""
    tree = [
        line('H1', 'Book', 40),
        line('H2', 'Part', 60),
        line('H3', 'Title', 80),
        line('P', 'Between', 90),
        line('H4', 'Subtitle', 100),
        line('H5', 'Child', 140),
    ]
    got, log, _ = case(tmp_path, tree, lambda at: {**join(('Subtitle', 'Title'))(at), 'rolemap': {'H4': 'P'}})
    assert got == 'H1 Book, H2 Part, H3 Title, P Between, H4 Subtitle, H5 Child'
    assert [r['why'] for r in log['rejected']] == [joinheads.BETWEEN, joinheads.SKIPS]


def test_a_line_in_a_table_cell_is_never_joined(tmp_path):
    cell = E('TD', 'cell', line('H2', 'Title', 80), line('H3', 'Sub', 100))
    _got, log, tags = case(
        tmp_path,
        [table(E('TR', 'cells', cell))],
        join(('Sub', 'Title')),
        look=lambda pdf, _: [str(e.S) for e in elems(pdf.Root.StructTreeRoot)],
    )
    assert {'/H2', '/H3'} <= set(tags)
    assert [r['why'] for r in log['rejected']] == [joinheads.INSIDE]
    assert 'joined' not in log


@pytest.mark.parametrize(
    'after',
    [
        [line('P', 'Between', 90), line('H3', 'Sub', 100)],
        [line('H3', 'Sub', 100, ActualText='Spoken')],
        [E('P', 'Sub', table(row('a', 120)), at=(1, 100, 72))],
        [line('H3', 'Sub', 100, 2)],
    ],
    ids=['a line between them', 'a spoken text of its own', 'a table in it', 'the next page'],
)
def test_what_is_never_joined(tmp_path, after):
    got, log, _ = case(tmp_path, [line('H2', 'Title', 80), *after], join(('Sub', 'Title')))
    assert 'H2 Title' in got
    assert 'Sub' in got
    assert len(log['rejected']) == 1
    assert 'joined' not in log


def test_bookmarks_that_the_file_has_stay_as_they_are(tmp_path, monkeypatch):
    make = test_table_kids.make

    def with_bookmarks(path, tree, rolemap=None, pages=3):
        make(path, tree, rolemap, pages)
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            with pdf.open_outline() as outline:
                outline.root.append(pikepdf.OutlineItem('Setting Up', 0))
            pdf.save(path)
        with pikepdf.open(path) as pdf:  # saving gives the objects new numbers
            return {str(e.T): f'{e.objgen[0]} 0' for e in elems(pdf.Root.StructTreeRoot)}

    monkeypatch.setattr(test_table_kids, 'make', with_bookmarks)
    got, _log, marks = case(
        tmp_path, [line('H2', 'Title', 80), line('H3', 'Sub', 100)], join(('Sub', 'Title')), look=bookmarks
    )
    assert got == 'H2 Title'
    assert marks == [('Setting Up', [])]


def test_a_bookmark_of_a_joined_line_points_at_its_title(tmp_path, monkeypatch):
    """The file's own bookmarks name their tags (/SE). The one of the folded line, a level down, goes with it; the other one stays."""
    make = test_table_kids.make

    def with_targets(path, tree, rolemap=None, pages=3):
        make(path, tree, rolemap, pages)
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            tags = {str(e.T): e for e in elems(pdf.Root.StructTreeRoot)}
            with pdf.open_outline() as outline:
                outline.root.append(pikepdf.OutlineItem('Title', 0))
                outline.root[0].children.append(pikepdf.OutlineItem('Sub', 0))
                outline.root.append(pikepdf.OutlineItem('Next', 0))
            first = pdf.Root.Outlines.First
            first['/SE'] = tags['Title']
            first.First['/SE'] = tags['Sub']
            first.Next['/SE'] = tags['Next']
            pdf.save(path)
        with pikepdf.open(path) as pdf:
            return {str(e.T): f'{e.objgen[0]} 0' for e in elems(pdf.Root.StructTreeRoot)}

    def targets(pdf, _rolemap):
        first = pdf.Root.Outlines.First
        in_tree = {e.objgen for e in elems(pdf.Root.StructTreeRoot)}
        items = first, first.First, first.Next
        assert all(item.SE.objgen in in_tree for item in items)
        return [str(item.SE.T) for item in items]

    monkeypatch.setattr(test_table_kids, 'make', with_targets)
    tree = [line('H2', 'Title', 80), line('H3', 'Sub', 100), line('H2', 'Next', 140)]
    got, _log, marks = case(tmp_path, tree, join(('Sub', 'Title')), look=targets)
    assert got == 'H2 Title, H2 Next'
    assert marks == ['Title', 'Title', 'Next']


@pytest.mark.parametrize(
    'tree, pair, why',
    [
        ([line('H2', 'CHAPTER 3', 80), line('H3', 'Title', 100)], ('CHAPTER 3', 'Title'), joinheads.HIGHER),
        ([line('H1', 'Book', 80), line('H2', 'Title', 100)], ('Book', 'Title'), joinheads.HIGHER),
        (
            [line('H2', 'Title', 80), line('P', 'The boats came in. It rained.', 100)],
            ('The boats came in. It rained.', 'Title'),
            joinheads.PROSE,
        ),
        ([line('H2', 'Title', 80), line('P', 'by Ann Example', 100)], ('by Ann Example', 'Title'), joinheads.AUTHOR),
    ],
    ids=['H2 into H3', 'H1 into H2', 'a paragraph of the text', 'a byline'],
)
def test_what_stays_a_line_of_its_own(tmp_path, tree, pair, why):
    got, log, _ = case(tmp_path, tree, join(pair))
    assert got == ', '.join(f'{e["S"]} {e["name"]}' for e in tree)
    assert [r['why'] for r in log['rejected']] == [why]


def test_the_level_of_a_title_that_the_same_order_raises_counts(tmp_path):
    tree = [line('H1', 'Book', 40), line('H2', 'CHAPTER 3', 80), line('H3', 'Title', 100)]
    got, log, _ = case(tmp_path, tree, join(('CHAPTER 3', 'Title'), retype=[('Title', 'H2')]))
    assert got == 'H1 Book, H2 Title'
    assert not log['rejected']


def lowered(label='H1', title='H2', sub='H2'):
    """A chapter inside a part, tagged by an auto-tagger: its label, title and subtitle are headings of any level."""
    return [
        line('H1', 'Book', 40),
        line('H2', 'Part', 60),
        line(label, 'CHAPTER 3', 80, 2),
        line(title, 'Title', 100, 2),
        line(sub, 'Subtitle', 120, 2),
        line('H4', 'Section', 160, 2),
    ]


CHAPTER = ('CHAPTER 3', 'Title'), ('Subtitle', 'Title')


@pytest.mark.parametrize('label, title, sub', [('H1', 'H2', 'H2'), ('H2', 'H1', 'H2'), ('H2', 'H2', 'H3')])
def test_a_chapter_lowered_by_its_tag_keeps_its_label_and_subtitle(tmp_path, label, title, sub):
    got, log, _ = case(tmp_path, lowered(label, title, sub), join(*CHAPTER, retype=[('Title', 'H3')]))
    assert got == 'H1 Book, H2 Part, H3 Title, H4 Section'
    assert log['joined'][-1]['reads'].split() == ['CHAPTER', '3', 'Title', 'Subtitle']
    assert not log['rejected']


@pytest.mark.parametrize('style, target, shown', [('ChapTitle', 'H3', 'ChapTitle'), ('H5', 'H3', 'H3')])
def test_a_chapter_lowered_by_its_style_keeps_its_label_and_subtitle(tmp_path, style, target, shown):
    """The style of the title becomes an H3: a style of the publisher's own, or a standard one."""
    roles = {'ChapTitle': 'H1'} if style == 'ChapTitle' else None
    got, log, _ = case(
        tmp_path, lowered(title=style), lambda at: {**join(*CHAPTER)(at), 'rolemap': {style: target}}, roles
    )
    assert got == f'H1 Book, H2 Part, {shown} Title, H4 Section'
    assert log['joined'][-1]['reads'].split() == ['CHAPTER', '3', 'Title', 'Subtitle']
    assert not log['rejected']


def test_a_title_that_is_right_as_it_is_gives_its_level_too(tmp_path):
    got, log, _ = case(tmp_path, lowered(title='H3'), lambda at: {**join(*CHAPTER)(at), 'headings_kept': [at['Title']]})
    assert got == 'H1 Book, H2 Part, H3 Title, H4 Section'
    assert not log['rejected']


@pytest.mark.parametrize(
    'own',
    [
        {'retype': [('CHAPTER 3', 'H2')]},
        {'rolemap': {'H1': 'H1'}},
        {'headings_kept': ['CHAPTER 3']},
    ],
    ids=['by its tag', 'by its style', 'as right as it is'],
)
def test_a_line_with_a_higher_level_of_its_own_stays(tmp_path, own):
    def order(at):
        wo = join(('CHAPTER 3', 'Title'), retype=[('Title', 'H3'), *own.get('retype', ())])(at)
        kept = [at[name] for name in own.get('headings_kept', ())]
        return {**wo, 'rolemap': own.get('rolemap', {}), 'headings_kept': kept}

    got, log, _ = case(tmp_path, lowered(), order)
    assert 'CHAPTER 3, H3 Title' in got
    assert [r['why'] for r in log['rejected'] if r['op'].startswith('join ')] == [joinheads.HIGHER]
    assert 'joined' not in log


@pytest.mark.parametrize('level', ['H2', 'H3'])
def test_the_only_h1_of_the_book_stays_when_the_heading_below_it_is_lowered(tmp_path, level):
    tree = [line('H1', 'Book', 40), line('H1', 'Title', 60), line('H4', 'Section', 100)]
    got, log, _ = case(tmp_path, tree, join(('Book', 'Title'), retype=[('Title', level)]))
    assert got == f'H1 Book, {level} Title, H4 Section'
    assert [r['why'] for r in log['rejected']] == [joinheads.HIGHER]
    assert 'joined' not in log


ENTRY = {'toc': {'item_styles': ['H1'], 'pages': [2, 2]}}


def titled(at, more, title=None):
    """Book joined into Title, whose level is right as it is, or which gets the level title; more: the rest of the work order."""
    level = {'headings_kept': [at['Title']]} if title is None else {'retype': [{'obj': at['Title'], 'type': title}]}
    return {'join': [{'obj': at['Book'], 'into': at['Title']}], **level, **more}


@pytest.mark.parametrize('was, title', [('H2', None), ('H1', 'H2')], ids=['title kept as H2', 'title retyped to H2'])
@pytest.mark.parametrize(
    'more, end',
    [
        (ENTRY, 'H2 Title, TOC'),
        ({'notes': {'styles': ['H1']}}, 'Note Entry'),
    ],
    ids=['contents entry', 'note'],
)
def test_an_h1_that_a_later_step_takes_does_not_count_as_one_that_stays(tmp_path, was, title, more, end):
    """The H1 on page 2 becomes a contents entry or a note, so the book's title would leave no H1 at all."""
    tree = [line('H1', 'Book', 40), line(was, 'Title', 60), line('H1', 'Entry', 80, 2)]
    if 'notes' in more:
        tree[0]['kind'] = 'BookTitle'
    got, log, _ = case(
        tmp_path, tree, lambda at: titled(at, more, title), {'BookTitle': 'H1'} if 'notes' in more else None
    )
    assert [r['why'] for r in log['rejected'] if r['op'].startswith('join ')] == [joinheads.HIGHER]
    assert 'joined' not in log
    assert end in got


def test_an_h1_outside_the_contents_pages_still_counts(tmp_path):
    tree = [line('H1', 'Book', 40), line('H2', 'Title', 60), line('H1', 'Entry', 80, 2), line('H1', 'Part', 80, 3)]
    got, log, _ = case(tmp_path, tree, lambda at: titled(at, ENTRY))
    assert got.startswith('H2 Title') and got.endswith('H1 Part')
    assert not log['rejected']


def test_the_last_h1_never_goes_into_a_title_that_becomes_a_contents_entry(tmp_path):
    tree = [line('H1', 'Book', 40), line('EntryHead', 'Title', 60), line('H2', 'Section', 100)]
    got, log, _ = case(
        tmp_path,
        tree,
        lambda at: titled(at, {'toc': {'item_styles': ['EntryHead'], 'pages': [1, 1]}}),
        {'EntryHead': 'H1'},
    )
    assert got.startswith('H1 Book')
    assert [r['why'] for r in log['rejected'] if r['op'].startswith('join ')] == [joinheads.HIGHER]


# ------------------------------------------------------------------ the check, the review page, an edited PDF
PAIR = {'obj': '2 0', 'into': '1 0'}


def digest():
    lines = ((1, 1, 'Title'), (2, 1, 'Subtitle'), (3, 2, 'Other'))
    return {
        'source': {'pages': 3},
        'elements': [],
        'figures': [{'obj': '9 0', 'page': 1, 'single_run': True}],
        'styles': [{'style': 'H2'}],
        'headings': [
            {'obj': f'{n} 0', 'style': 'H2', 'level': 'H2', 'page': page, 'text': text} for n, page, text in lines
        ],
    }


@pytest.mark.parametrize(
    'obj, into, why',
    [
        ('3 0', '1 0', joinheads.PAGES),
        ('9 0', '1 0', 'unknown obj'),  # a figure
        ('8 0', '1 0', 'unknown obj'),
        ('1 0', '1 0', joinheads.ITSELF),
        (2, '1 0', joinheads.FORM),
        (['2 0'], '1 0', joinheads.FORM),
    ],
)
def test_the_check_refuses_a_pair(obj, into, why):
    wo = {'join': [{'obj': obj, 'into': into}]}
    dropped = workorder_check.check(wo, digest(), set(), set())
    assert [d['why'] for d in dropped] == [why]
    assert not wo['join']


def test_the_check_keeps_one_pair_of_two_for_a_line():
    wo = {'join': [dict(PAIR), dict(PAIR), 'x']}
    dropped = workorder_check.check(wo, digest(), set(), set())
    assert [d['why'] for d in dropped] == [joinheads.TWICE, joinheads.FORM]
    assert wo['join'] == [PAIR]


def test_a_folded_line_is_no_heading_in_the_outline():
    assert [x['now'] for x in rankgroups.outline(None, digest(), {'join': [PAIR]})] == ['H2', None, 'H2']


def test_the_card_of_a_pair_can_be_rejected():
    cards = core.build_items({'join': [PAIR], 'headings_kept': ['3 0']}, digest())
    assert len(cards) == 1
    card = cards[0]
    assert (card['id'], card['key'], card['label'], card['page']) == ('join:2 0', 'join', 'Subtitle', 1)
    assert card['context']['into'] == 'Title'
    assert card['priority'] == 3


class Side:
    """A stand-in for carryover.Side: every tag is on PDF 1 and is called by its number."""

    def __init__(self, _read):
        pass

    def page(self, _obj):
        return 1

    def label(self, obj):
        return obj


def test_a_pair_goes_to_an_edited_pdf_only_whole(monkeypatch):
    found = {'2 0': ('12 0', 'text'), '1 0': ('11 0', 'text')}
    monkeypatch.setattr(carryover, 'target', lambda obj, *_: found.get(obj, (None, 'it is not there')))
    monkeypatch.setattr(carryover, 'Side', Side)
    monkeypatch.setattr(carryover.pagemap, 'summary', lambda _pages: {})
    order = {'join': [PAIR, {'obj': '2 0', 'into': '7 0'}]}
    wo, info = carryover.carry(copy.deepcopy(order), {'fps': []}, {'fps': []}, {'added': [], 'removed': []})
    assert wo['join'] == [{'obj': '12 0', 'into': '11 0'}]
    assert 'join:12 0' in info['items']
    assert [x['key'] for x in info['not_carried']] == ['join']
