"""lib/contents.py and apply.py's fix_contents() (#227, 193b): contents pages built from their printed lines, on made-up pages and
tiny made-up PDFs (no book content): what reads as contents and what doesn't, tags that hold a language or spoken text, pages
between two contents pages, and what verify.py and review.md say afterwards.

    python -m pytest tests/test_contents_lines.py -q
"""

import json, os, sys
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import contents as C, gaptext  # noqa: E402
from test_backmatter import book  # noqa: E402
from test_hyphens import run  # noqa: E402

W = 'maple river stone harbor garden winter copper lantern meadow signal'.split()
TITLES = [
    'Maple river',
    'Stone harbor',
    'Garden winter',
    'Copper lantern',
    'Meadow signal',
    'River garden',
    'Harbor maple',
    'Winter stone',
]


def entries(a, b):
    return [f'{t} {3 + 4 * i}' for i, t in list(enumerate(TITLES))[a:b]]


# ------------------------------------------------------------------ the reader
def segments(lines, step=14, pg=8):
    """One part of a page; lines: (x, text[, page number set at the right[, extra space above]])."""
    units, y = [], 80

    def put(x, t, y):
        units.append(
            [
                dict(text=ch, x0=x + 5.2 * i, x1=x + 5.2 * i + 5, top=y, bottom=y + 10, size=10, upright=True, pg=pg)
                for i, ch in enumerate(t)
            ]
        )

    for l in lines:
        y += step + (l[3] if len(l) > 3 else 0)
        put(l[0], l[1], y)
        if len(l) > 2 and l[2]:
            put(430 - 5.2 * len(l[2]), l[2], y)
    return [units]


def read(lines, n=300, page=None, heads=(), **k):
    return C.read_page(segments(lines), n, gaptext.gap_text, heads=heads, page=page, **k)


def items(r):
    return [(i['kind'], i['text']) for s in r['segments'] for i in s]


def test_a_contents_page_reads_one_item_for_each_entry():
    r = read([(60, 'Contents')] + [(60, f'{t} and its people', str(3 + 9 * i)) for i, t in enumerate(TITLES)])
    assert items(r) == [('keep', 'Contents')] + [
        ('entry', f'{t} and its people {3 + 9 * i}') for i, t in enumerate(TITLES)
    ]
    assert r['numbers'] == list((1, 3 + 9 * i) for i in range(8)) and (r['entries'], r['items'], r['unread']) == (
        8,
        8,
        0,
    )


def test_a_part_title_stays_a_heading_of_its_own():
    ls = [(60, f'{t} and its people', str(3 + 9 * i)) for i, t in enumerate(TITLES)]
    r = read(ls[:4] + [(200, 'THE OUTER ISLANDS', None, 14)] + [(*ls[4], 14)] + ls[5:])
    assert [t for k, t in items(r) if k == 'heading'] == ['THE OUTER ISLANDS'] and r['entries'] == 8 and r['items'] == 9


@pytest.mark.parametrize(
    'name,lines,n',
    [
        ('index, one page each', [(60, f'{W[i % 10]} {W[i * 3 % 10]}, {i * 37 % 290 + 1}') for i in range(30)], 300),
        ('index, rising', [(60, f'{W[i]}, {20 * i + 5}') for i in range(8)], 300),
        (
            'index, several pages each',
            [(60, f'{W[i % 10]}, {i * 3 % 200 + 1}, {i * 7 % 200 + 30}, {i * 11 % 200 + 50}') for i in range(30)],
            300,
        ),
        (
            'bibliography ending in pages',
            [(60, f'Smith, {W[i % 10]}. The {W[i * 3 % 10]} journal {i}: {i * 9 + 3}-{i * 9 + 30}') for i in range(12)],
            300,
        ),
        (
            'notes',
            [
                (60, f'{i + 1}. See {W[i % 10]}, The {W[i * 7 % 10]} of {W[i * 3 % 10]}, p. {i * 53 % 250 + 2}.')
                for i in range(16)
            ],
            300,
        ),
        (
            'notes, rising pages',
            [(60, f'{i + 1}. {W[i % 10]}, The {W[i * 7 % 10]} of {W[i * 3 % 10]}, {i * 6 + 12}.') for i in range(16)],
            300,
        ),
        ('plates without pages', [(60, f'{i + 1}. The {W[i]} {W[9 - i]}') for i in range(10)], 300),
        ('dated entries', [(60, f'{i + 1} The {W[i % 10]} was seen near the {W[i * 3 % 10]}') for i in range(12)], 300),
        ('prose', [(60, 'the river ran past the stone harbor and the garden in winter light')] * 25, 300),
        (
            'prose, 4 of 20 lines end in a number',
            [
                (
                    60,
                    'the river ran past the stone harbor and the garden in winter '
                    + (str(12 + i) if i % 5 == 0 else 'and'),
                )
                for i in range(20)
            ],
            300,
        ),
    ],
)
def test_pages_that_only_look_like_contents_are_refused(name, lines, n):
    assert 'why' in read(lines, n), name


def test_a_page_whose_own_heading_names_another_section_is_refused():
    """191r C3: the page's first line, or a heading tag over the lines; never an entry that is called "Notes" or "Index"."""
    ls = [(60, t, str(3 + 9 * i)) for i, t in enumerate(TITLES)]
    for h, kind in (
        ('Index', 'index'),
        ('Bibliography', 'bib'),
        ('Notes', 'notes'),
        ('NOTES TO CHAPTER 2', 'notes'),
        ('Bibliography and Sources', 'bib'),
        ('BIBLIOGRAPHY & SOURCES', 'bib'),
        ('Sources Consulted', 'bib'),
        ('Notes on the Text', 'notes'),
    ):  # the last four: 194r F3
        assert read([(60, h)] + ls, page=9) == {'why': 'own_heading', 'kind': kind}, h
        assert read(ls, page=9, heads=[(h, 0)]) == {'why': 'own_heading', 'kind': kind}, h
    r = read(ls + [(60, 'Notes', '245'), (60, 'Index', '270')], page=9)
    assert (
        r['entries'] == 10
        and read([(60, 'Notes', '245')] + [(60, 'Index', '270'), (60, 'About the author', '280')], page=9)['entries']
        == 3
    )
    for h, n in (
        ('Notes on the Text', 'xi'),
        ('Notes on the Text', '245'),
        ('Sources Consulted', '245'),
    ):  # an entry's page number, not the page's own
        assert read(
            [(60, h, n)] + (ls if n == 'xi' else []) + [(60, 'About the author', '280'), (60, 'A last word', '290')],
            page=9,
        )['numbers'][0][1] in (11, 245), h


def named(*more):
    """Four titles, each with its author's name set in under it, then the lines of the test; a wider space opens each entry."""
    names = ['Ann Marsh', 'Ben Rivers', 'Cora Stone', 'Dan Field']
    return [
        x
        for i, n in enumerate(names)
        for x in ((60, f'{TITLES[i]} and its people', str(3 + 9 * i), 10), (80, n, None, -2))
    ] + list(more)


def test_a_name_that_opens_with_two_initials_goes_with_its_title():
    """Where other names on the page start, "R. S. Winter" is an author, not the label of a new entry."""
    r = read(named((60, 'Meadow signal', '50', 10), (80, 'R. S. Winter', None, -2), (60, 'River garden', '61', 10)))
    assert [k for k, _ in items(r)] == ['entry'] * 6 and items(r)[4][1] == 'Meadow signal 50 R. S. Winter'
    r = read(
        named((60, 'Meadow signal', '50', 10), (120, 'R. S. Winter', None, -2), (60, 'River garden', '61', 10))
    )  # no other name starts there
    assert items(r)[4][1] == 'Meadow signal 50'


@pytest.mark.parametrize('group', ['B. History', 'A. History'])
def test_a_lettered_group_title_where_names_start_stays_a_line_of_its_own(group):
    """One initial is a group's label: it never joins the entry above it."""
    r = read(named((60, 'Meadow signal', '50', 10), (80, group, None, -2), (60, 'River garden', '61', 10)))
    assert ('heading', group) in items(r) and r['entries'] == 6 and r['items'] == 7


def test_a_group_title_above_entries_in_lower_case_stays_a_line_of_its_own():
    first = [(60, t, str(3 + 4 * i)) for i, t in enumerate(TITLES[:4])]
    low = [(80, 'the harbor in winter', '40'), (80, 'the garden in summer', '52')]
    r = read(first + [(60, 'Letters from the islands')] + low)
    assert items(r)[4:] == [
        ('heading', 'Letters from the islands'),
        ('entry', 'the harbor in winter 40'),
        ('entry', 'the garden in summer 52'),
    ]
    for t in (
        'Letters from the islands of',
        'Letters from the islands,',
        'Letters from the islands and',
    ):  # an open end goes on in the next line
        assert items(read(first + [(60, t)] + low))[4:] == [
            ('entry', f'{t} the harbor in winter 40'),
            ('entry', 'the garden in summer 52'),
        ], t
    r = read(first + [(60, 'Letters from the islands'), low[0], (60, 'Winter stone', '52')])  # one title over two lines
    assert items(r)[4:] == [('entry', 'Letters from the islands the harbor in winter 40'), ('entry', 'Winter stone 52')]
    r = read(
        first
        + [(60, 'Letters from the islands'), (60, 'the harbor in winter', '40'), (60, 'the garden in summer', '52')]
    )  # not set in: no group
    assert items(r)[4] == ('entry', 'Letters from the islands the harbor in winter 40')


def test_a_part_title_in_capitals_is_one_although_its_number_was_misread():
    """ "PART n" for "PART II": the title after the number is in capitals, so the line under it is an entry, not more of the title."""
    ls = [(60, f'{t} and its people', str(3 + 9 * i)) for i, t in enumerate(TITLES)]
    long = 'THE OUTER ISLANDS AND THE WIDE HARBOR OF THE NORTH SEA'
    for head in (f'PART n {long}', f'PART II {long}', f'BOOK iv: {long}'):
        r = read(ls[:4] + [(60, head)] + ls[4:])
        assert ('heading', head) in items(r) and r['entries'] == 8 and r['items'] == 9, head
    m = lambda t: C._measure(C.rows(segments([(60, t)])[0])[0], segments([(60, t)])[0], gaptext.gap_text, 300)['caps']
    assert m('PART n THE OUTER ISLANDS') and m('CHAPTER ii THE SEA') and m('THE OUTER ISLANDS')
    for t in (
        'ISLAND n THE OUTER SEA',
        'PART n The Outer Islands',
        'PARTS n THE OUTER SEA',
        'PART of THE OUTER SEA',
        'PART n SEA',
        'Part n THE OUTER SEA',
    ):
        assert not m(t), t


def test_a_heading_above_each_entry_joins_it_only_when_the_page_does_so_throughout():
    """191r C5: a country above each author. Fewer than five, or headings that stand above several entries, stay headings."""

    def countries(k):
        return [
            x
            for i in range(k)
            for x in (
                (60, TITLES[i].upper(), None, 12),
                (60, f'Ann {W[i].title()}, The {W[9 - i]} road', str(4 + 9 * i)),
            )
        ]

    r = read(countries(8))
    assert [k for k, _ in items(r)] == ['entry'] * 8 and items(r)[0][1] == 'MAPLE RIVER Ann Maple, The signal road 4'
    assert all(i['joined'] and i['lines'] == 2 for s in r['segments'] for i in s)
    four = read(countries(4))
    assert [k for k, _ in items(four)] == ['heading', 'entry'] * 4
    parts = read(
        [
            x
            for i in range(4)
            for x in (
                (60, TITLES[i].upper(), None, 12),
                *((60, f'The {W[2 * i + j]} and the old road', str(5 + 20 * i + 9 * j)) for j in range(2)),
            )
        ]
    )
    assert [k for k, _ in items(parts)] == ['heading', 'entry', 'entry'] * 4
    some = read(
        countries(5)
        + [
            x
            for i in (5, 6)
            for x in (
                (60, TITLES[i].upper(), None, 12),
                *((60, f'The {W[i + j]} and the old road', str(5 + 20 * i + 9 * j)) for j in range(2)),
            )
        ]
    )
    assert [k for k, _ in items(some)] == ['heading', 'entry'] * 5 + [
        'heading',
        'entry',
        'entry',
    ] * 2  # five of seven, under JOIN_SHARE


def placed(lines, after=False, under=(), n=300):
    """A page of lines in their own sizes: (x, text, page number or None, white space above it, size[, points the number is raised])."""
    units, y = [], 80

    def put(x, t, y, z):
        units.append(
            [
                dict(
                    text=ch,
                    x0=x + 0.52 * z * i,
                    x1=x + 0.52 * z * i + 0.5 * z,
                    top=y,
                    bottom=y + z,
                    size=z,
                    upright=True,
                    pg=8,
                )
                for i, ch in enumerate(t)
            ]
        )

    for x, t, no, white, z, *up in lines:
        y += white
        put(x, t, y, z)
        if no:
            put(430 - 0.52 * z * len(no), no, y - sum(up), z)
        y += z
    return C.read_page([units], n, gaptext.gap_text, after, under=under)


NAMES = ['ANN HILL', 'TOM REED', 'SUE FORD', 'BEN LAKE', 'KIM WOOD', 'LEE DALE', 'ROY GLEN', 'IDA MOSS']


def titled(i, white=9, **k):
    return (60, f'{i + 1}. {TITLES[i]}', str(3 + 9 * i), white, 10)


def small(t, white, x=72):
    return (x, t, None, white, 7)


def test_a_name_in_small_type_goes_with_the_title_above_it():
    """227 (212b H1): authors in small capitals, 4 points under their title and 9 above the next, each went to the next title."""
    r = placed([x for i in range(6) for x in (titled(i), small(NAMES[i], 4))] + [(60, 'References', '90', 9, 10)])
    assert items(r) == [('entry', f'{i + 1}. {TITLES[i]} {3 + 9 * i} {NAMES[i]}') for i in range(6)] + [
        ('entry', 'References 90')
    ]
    assert r['under'] == [(7, 12)] * 6


def test_a_loose_line_is_never_joined_to_a_numbered_title_it_does_not_stand_by():
    """Names halfway between two titles: nothing tells whose they are, so they stay loose and review.md lists them."""
    r = placed([x for i in range(6) for x in (titled(i, 7), small(NAMES[i], 7))] + [(60, 'References', '90', 7, 10)])
    assert [t for k, t in items(r) if k == 'heading'] == NAMES[:6] and r['entries'] == 7
    r = placed([x for i in range(6) for x in (small(NAMES[i], 14), titled(i, 4))])  # clearly above their own titles
    assert items(r) == [('entry', f'{NAMES[i]} {i + 1}. {TITLES[i]} {3 + 9 * i}') for i in range(6)]


@pytest.mark.parametrize('above,below', [(10, 8), (8, 6), (12, 12), (12, 8), (14, 8), (4, 8), (8, 10)])
def test_a_small_group_title_between_two_entries_stays_apart(above, below):
    """215r C1: one small line between two entries is no name when the other entries have none, however near it stands."""
    r = placed(
        [titled(i, 9) for i in range(4)]
        + [small('THE SOUTH', above), titled(4, below)]
        + [titled(i, 9) for i in (5, 6)]
    )
    assert ('heading', 'THE SOUTH') in items(r) and r['entries'] == 7 and r['items'] == 8


@pytest.mark.parametrize('space', [(10, 10), (9, 9), (8, 8), (9.8, 10)])
def test_a_group_title_halfway_between_two_entries_is_no_name(space):
    """220r: every other entry has a name; the one without is followed by a group's title of the names' size and place, as near to it as to the next."""
    up, down = space
    r = placed(
        [x for i in range(4) for x in (titled(i), small(NAMES[i], 4))]
        + [titled(4), small('THE SOUTH', up), titled(5, down), small(NAMES[5], 4)]
    )
    assert ('heading', 'THE SOUTH') in items(r) and r['entries'] == 6
    assert ('entry', f'5. {TITLES[4]} 39') in items(r)


def near(r):
    return [(i['text'], i['near']) for s in r['segments'] for i in s if i.get('near')]


@pytest.mark.parametrize('up,down,said', [(4, 9, False), (8, 10, False), (9, 10, True)])
def test_a_small_line_joined_by_a_narrow_margin_is_marked(up, down, said):
    """227 D67: 0.97 of the space below still joins; a group's title just under that would join too, so review.md lists the line."""
    r = placed(
        [x for i in range(4) for x in (titled(i), small(NAMES[i], 4))]
        + [titled(4), small('THE SOUTH', up), titled(5, down), small(NAMES[5], 4)]
    )
    assert ('entry', f'5. {TITLES[4]} 39 THE SOUTH') in items(r)
    assert near(r) == ([(f'5. {TITLES[4]} 39 THE SOUTH', ['THE SOUTH'])] if said else [])


@pytest.mark.parametrize('up,down,said', [(3, 9, False), (7, 9, True)])
def test_a_line_of_the_same_size_joined_by_a_narrow_margin_is_marked(up, down, said):
    """227 D67, 270r: the second limit, 0.95 from line to line."""
    r = placed([titled(i) for i in range(4)] + [(72, 'The south', None, up, 10), titled(4, down), titled(5)])
    assert ('entry', f'4. {TITLES[3]} 30 The south') in items(r)
    assert near(r) == ([(f'4. {TITLES[3]} 30 The south', ['The south'])] if said else [])


# the last chapter's name and a page number set 5 points above its title: the shape of a page that goes on from the one before
LAST = [
    (66, '12. Maple river, stone harbor, and the long search for a', None, 24, 9.5),
    (82, 'garden in winter', '259', 2.7, 9.5),
    small('IDA MOSS', 8.8, 82),
    (65, 'References', '281', 9.2, 9.5, 5),
    (65, 'Contributors', '311', 9, 9.5),
    (65, 'Index', '315', 9, 9.5),
]


def test_a_raised_page_number_belongs_to_the_title_beside_it():
    r = placed(LAST, True, [(7, 12)] * 5)
    assert [t for k, t in items(r)] == [
        '12. Maple river, stone harbor, and the long search for a garden in winter 259 IDA MOSS',
        'References 281',
        'Contributors 311',
        'Index 315',
    ]
    r = placed(LAST, True)  # nothing told of names on the page before: loose
    assert items(r)[1] == ('heading', 'IDA MOSS') and items(r)[2] == ('entry', 'References 281')


def numbered(parts, mark=''):
    """Titles with a number of their own that fill their line, and under each the lines of parts: (label, words)."""
    full = ' and the long account of the coast by the'
    return [
        x
        for i in range(4)
        for x in (
            (60, f'{i + 1} {TITLES[i]}{full}{mark}', None, 8, 10),
            *((75, f'{a} {t}', str(3 + 20 * i + 5 * j), 2, 10) for j, (a, t) in enumerate(parts)),
        )
    ]


@pytest.mark.parametrize(
    'labels', [('I.', 'II.', 'III.'), ('A.', 'C.'), ('A.', 'B.'), ('A.', 'B.', 'C.'), ('B.', 'D.', 'E.'), ('V.', 'VI.')]
)
def test_lettered_and_roman_parts_stay_apart_from_their_title(labels):
    r = placed(numbered([(a, f'{W[j].title()} and sea') for j, a in enumerate(labels)], ' sea'))  # 215r C2
    assert [k for k, _ in items(r)] == (['heading'] + ['entry'] * len(labels)) * 4


def test_an_initial_at_the_start_of_a_line_is_part_of_the_title_before_it():
    """212b M2: "… by Ann" + "B. Hill 12" is one entry."""
    r = placed(numbered([('B.', 'Hill')], ' Ann'))
    assert [(k, t[-14:]) for k, t in items(r)] == [
        ('entry', f'by the Ann B. Hill {3 + 20 * i}'[-14:]) for i in range(4)
    ]


def test_a_part_title_does_not_go_on_into_an_entry_in_capitals():
    """212b L2: the part title nearly fills its line, and the line under it is an entry of its own."""
    part = 'Part Two: Rivers, Harbors, and the Garden'
    ls = [
        x
        for i in range(6)
        for x in (
            (62, f'{i + 1}. {TITLES[i]} and people by the', str(9 + 9 * i), 5, 10),
            (75, NAMES[i].title(), None, 2, 10),
        )
    ]
    r = placed(ls[:6] + [(57, part, None, 14, 10), (75, 'NOTE BY THE EDITOR', '35', 4, 7)] + ls[6:])
    assert items(r)[3:5] == [('heading', part), ('entry', 'NOTE BY THE EDITOR 35')] and r['entries'] == 7


def test_page_numbers_first_that_often_rise_by_one():
    """212b L1: one-page poems. A numbered list, with a gap or two, has no page numbers."""

    def first(ns):
        return placed([(60, f'{n} {TITLES[i % 8]}', None, 4, 10) for i, n in enumerate(ns)])

    r = first([10, 11, 12, 13, 14, 15, 18, 19, 20, 21, 24, 25, 26, 27, 30])
    assert (r['layout'], r['entries'], r['items']) == ('number_first', 15, 15)
    for ns in (range(1, 16), [*range(1, 9), *range(10, 17)], [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 13, 14, 15, 16, 17]):
        assert first(ns)['why'] == 'few_entries', ns


def test_a_misread_roman_number_is_an_unread_number_not_a_heading():
    """191r C5: the last word made only of characters a roman numeral is misread as."""
    ls = [(60, t, str(3 + 9 * i)) for i, t in enumerate(TITLES)]
    for word in ('XXÎii', 'xiH', 'vU'):
        r = read([(60, 'Foreword', word)] + ls)
        first = r['segments'][0][0]
        assert (first['kind'], first['unread'], first['number'], r['unread']) == ('entry', True, None, 1), word
        first = read([(60, f'Foreword {word}')] + [(60, f'{t} {n}') for _, t, n in ls])['segments'][0][
            0
        ]  # the numbers stand in no line at the right
        assert (first['kind'], first['unread'], first['number']) == ('entry', True, None), word
    assert read([(60, 'The ill', None, 0)] + ls)['segments'][0][0]['kind'] == 'heading'  # a word, not a number


@pytest.mark.parametrize(
    'pieces,read_as',
    [
        (
            [(60, 'Maple river and its people'), (420, '47')],
            ['Maple river and its people', 'by the stone harbor', '47'],
        ),  # the number after the whole title
        (
            [(60, 'Maple river and its people'), (414, '4'), (421, '7')],
            ['Maple river and its people', 'by the stone harbor', '4', '7'],
        ),
        (
            [(60, 'Maple river and its people: 4'), (212, '7')],
            ['Maple river and its people: 4', '7', 'by the stone harbor'],
        ),  # half of it shares the title's piece
        (
            [(60, 'Maple river and its people: 4'), (216, '7')],
            ['Maple river and its people: 4', '7', 'by the stone harbor'],
        ),
        (
            [(60, 'Maple river in the year'), (184.8, '1912'), (420, '47')],
            ['Maple river in the year', '1912', 'by the stone harbor', '47'],
        ),
        (
            [(60, 'Maple river and its people'), (414, 'x'), (421, 'v')],
            ['Maple river and its people', 'by the stone harbor', 'x', 'v'],
        ),
        (
            [(60, 'Maple river and its people, part'), (232, '4'), (240, '7')],
            ['Maple river and its people, part', '4', '7', 'by the stone harbor'],
        ),  # "part 4" on page 7, or 47: left
        (
            [(60, 'Maple river and its people 47')],
            ['Maple river and its people 47', 'by the stone harbor'],
        ),  # the number is part of the title's piece
        (
            [(60, 'Maple river and its people' + ' ' * 42 + '4'), (418.8, '7')],
            ['Maple river and its people' + ' ' * 42 + '4', '7', 'by the stone harbor'],
        ),
    ],
)
def test_a_page_number_moves_after_the_title_whole_or_not_at_all(pieces, read_as):
    units = []

    def put(x, t, y):
        units.append(
            [
                dict(text=ch, x0=x + 5.2 * i, x1=x + 5.2 * i + 5, top=y, bottom=y + 10, size=10, upright=True, pg=8)
                for i, ch in enumerate(t)
            ]
        )

    for x, t in pieces:
        put(x, t, 80)
    put(72, 'by the stone harbor', 91)
    for i, t in enumerate(TITLES[1:]):
        put(60, t, 115 + 20 * i)
        put(420, str(50 + 4 * i), 115 + 20 * i)
    r = C.read_page([units], 300, gaptext.gap_text)
    got = r['segments'][0][0]
    assert [''.join(c['text'] for c in units[u]) for u in got['order']] == read_as and r['entries'] == 8


def drawn(*pieces, by_letter=False):
    """Seven clear entries under a first one drawn as pieces (x, text, distance below the first line's height); one unit each, or one a letter."""

    def put(x, t, y):
        return [
            dict(text=ch, x0=x + 5.2 * i, x1=x + 5.2 * i + 5, top=y, bottom=y + 10, size=10, upright=True, pg=8)
            for i, ch in enumerate(t)
        ]

    first = [
        c for x, t, dy in pieces for c in ([[ch] for ch in put(x, t, 80 + dy)] if by_letter else [put(x, t, 80 + dy)])
    ]
    units = [*first, *(put(60, f'{t} {50 + 4 * i}', 115 + 20 * i) for i, t in enumerate(TITLES[1:]))]
    r = C.read_page([units], 300, gaptext.gap_text)
    return r, (
        [''.join(c['text'] for u in i['order'] for c in units[u]) for i in r['segments'][0]][:-7]
        if 'segments' in r
        else None
    )


@pytest.mark.parametrize('turn', [1, -1], ids=['label first', 'title first'])
def test_two_lines_whose_heights_overlap_stay_two(turn):
    """224b M-1: a label and, 4 points lower, its title over the label's end: their words were sorted together from left to right."""
    r, got = drawn(*[(60, 'APPENDIX III:', 0), (100, "Garden winter's end and sea 46", 4)][::turn], by_letter=True)
    assert (
        got == ["APPENDIXIII:Gardenwinter'sendandsea46"] and r['entries'] == 8
    )  # a space on its own belongs to no line
    r, got = drawn(
        (60, 'Garde', 4),
        (60, 'APPENDIX', 0),
        (86, "n winter'", 4),
        (107, 'III:', 0),
        (133, 's end and sea 46', 4),
        by_letter=True,
    )
    assert got == ["APPENDIXIII:Gardenwinter'sendandsea46"]  # the pieces of both take turns in the content


def test_a_letter_drawn_twice_or_an_accent_of_its_own_makes_no_second_line():
    """225r C9: bold drawn 0.7 points lower, and macrons 4 points above their letters."""
    r, got = drawn((60, 'Garden winter 46', 0), (60.3, 'Garden winter 46', 0.7), by_letter=True)
    assert len(got) == 1 and r['items'] == 8
    r, got = drawn((60, 'Gar', 0), (65.2, '¯', -4), (75.6, 'den winter 46', 0), by_letter=True)
    assert (
        [''.join(got[0].split()).replace('¯', '')] == ['Gardenwinter46']
        and got[0].index('¯') in (1, 2)
        and r['items'] == 8
    )


def test_lines_that_cannot_be_told_apart_leave_the_page_as_it_was():
    """224b M-1's guard: the end of the lower line is drawn beside the start of the upper one, so each would hold words of both."""
    r, _ = drawn((60, 'Garden', 0), (100, 'maple harbor 46', 4), (100, 'winter stone', 0), (60, 'copper', 4))
    assert r['why'] == 'lines_mixed'


@pytest.mark.parametrize('word', ['CHAPTER', 'C H A P T E R', 'Lesson', 'Appendix', 'Unit'])
def test_a_chapter_label_without_a_page_number_goes_on_in_the_next_line(word):
    """224b M-2: "CHAPTER 3 The Winter Harbor" over "Stone Rivers 37", not set in, where each chapter has one page number."""

    def page(above, under, over=(2,), n=5):
        return items(
            placed(
                [
                    x
                    for i in range(n)
                    for x in (
                        [
                            (60, f'{word} {i + 1} {TITLES[i].title()}', None, above, 10),
                            (60, f'{TITLES[i + 3].title()} Road', str(3 + 9 * i), under, 10),
                        ]
                        if i in over
                        else [
                            (60, f'{word} {i + 1} {TITLES[i].title()} Beside the Outer Islands', str(3 + 9 * i), 8, 10)
                        ]
                    )
                ]
            )
        )

    assert [k for k, _ in page(8, 5)] == ['entry'] * 5 and page(8, 5)[2][1].endswith(
        'Garden Winter River Garden Road 21'
    )
    assert [k for k, _ in page(8, 8)].count('heading') == 1  # as near to the entry above: a line of its own
    assert [k for k, _ in page(8, 5, (0, 1, 2), 3)].count('entry') == 3  # every chapter over two lines


def test_a_page_between_carries_the_numbers_on():
    n = lambda *v: [(1, x) for x in v]
    assert C.carries_on(n(20, 31), n(3, 12), n(40, 50)) and C.carries_on(n(12, 40), n(3, 12), n(40, 50))
    assert not C.carries_on(n(9, 31), n(3, 12), n(40)) and not C.carries_on(n(20, 60), n(3, 12), n(40))
    assert not C.carries_on(n(20), [], n(40)) and not C.carries_on([], n(3), n(40))
    assert C.carries_on(n(1, 5), [(0, 7), (0, 12)], n(9))  # xii, then 1


# ------------------------------------------------------------------ apply.py and verify.py
def doc(pdf):
    return pdf.Root.StructTreeRoot.K[0]


def els(e):
    return [
        k
        for k in (e.K if isinstance(e.get('/K'), pikepdf.Array) else [e.K] if '/K' in e else [])
        if isinstance(k, pikepdf.Dictionary) and '/S' in k
    ]


def shape(e):
    return (str(e.S)[1:], [shape(k) for k in els(e)]) if els(e) else str(e.S)[1:]


def walk(e):
    yield e
    for k in els(e):
        yield from walk(k)


def setk(i, key, val):
    def f(pdf):
        doc(pdf).K[i][key] = pikepdf.String(val)

    return f


def case(tmp_path, blocks, wo, groups=None, mod=None, n=8, env=None, form=False):
    """apply.py + verify.py on a made-up book: (the open result, log['contents'], structure_rules). The page and its text never change."""
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'wo.json'
    used = {b['page'] for b in blocks}
    book(
        src,
        n,
        blocks + [{'S': 'P', 'text': f'Body text of page {i}', 'page': i} for i in range(1, n + 1) if i not in used],
        groups,
        form=form,
    )
    if mod:
        with pikepdf.open(src, allow_overwriting_input=True) as pdf:
            mod(pdf)
            pdf.save(src)
    w.write_text(json.dumps(wo))
    run('apply.py', src, w, out, env=env)
    run('verify.py', src, out)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert (
        ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and not ver['index'].get('dangling')
        and not log['failed']
    )
    assert (
        not ver['structure_rules'].get('items') or log['contents'].get('off') or not log['contents']['built']
    )  # no crowded item on a built page
    assert not any(b['problems'] for b in ver['structure_rules'].get('built') or [])
    return pikepdf.open(out), log['contents'], ver['structure_rules']


TOC2 = {'sections': {'toc_pages': [2]}}
TWO = [
    {'S': 'P', 'lines': entries(0, 4), 'page': 2, 'in': 'a'},
    {'S': 'P', 'lines': entries(4, 8), 'page': 2, 'in': 'b'},
]
DIVS = {'a': {'S': 'Div'}, 'b': {'S': 'Div'}}
ITEM = ('TOCI', ['Reference'])
ONE = {'S': 'P', 'lines': entries(0, 8), 'page': 2}


def refused(c):
    return [(x['page'], x['why']) for x in c['refused']]


def tocs(pdf):
    return [e for e in walk(doc(pdf)) if str(e.S) == '/TOC']


def test_a_paragraph_of_entries_becomes_one_item_for_each(tmp_path):
    pdf, c, sr = case(tmp_path, [ONE], TOC2)
    assert c == {
        'built': [{'page': 2, 'entries': 8, 'no_number': [], 'unread': [], 'layout': 'number_last'}],
        'refused': [],
    }
    assert shape(els(doc(pdf))[0]) == ('TOC', [ITEM] * 8)
    assert (
        sr['built'] == [{'page': 2, 'items': 8, 'entries': 8, 'no_page': 0, 'problems': 0, 'examples': []}]
        and not sr['contents']
    )
    pt = dict(zip(*[iter(pdf.Root.StructTreeRoot.ParentTree.Nums)] * 2))[1]  # each run belongs to its entry
    refs = [els(k)[0] for k in els(tocs(pdf)[0])]
    assert [pt[i].objgen for i in range(8)] == [r.objgen for r in refs] and all(
        str(k.P.S) == '/TOC' for k in els(tocs(pdf)[0])
    )


@pytest.mark.parametrize('last,jumps', [(['3', '1'], 0), (['and Cole Reed', 'Harbor'], 1)])
def test_a_page_number_read_after_the_author_is_no_jump_back(tmp_path, last, jumps):
    """219b: title, author, then the number printed beside the title. Words read back up the entry in the same way are still a jump."""
    p = str(tmp_path / 'b.pdf')
    item = lambda i: {
        'S': 'Reference',
        'page': 1,
        'in': f'i{i}',
        'lines': [TITLES[i], (0, 'Ann Marsh', -13), (60, last[0], 26), (66, last[1], 39)],
    }
    book(
        p, 1, [item(i) for i in range(4)], {'t': {'S': 'TOC'}, **{f'i{i}': {'S': 'TOCI', 'in': 't'} for i in range(4)}}
    )
    run('verify.py', p, p)
    ro = json.load(open(p + '.verify.json'))['wcag']['reading_order']
    assert [x['page'] for x in ro['flagged']] == [1] * jumps


def test_the_step_can_be_switched_off(tmp_path):
    pdf, c, sr = case(tmp_path, [ONE], TOC2, env={'APPLY_CONTENTS': 'off'})
    assert c == {'built': [], 'refused': [], 'off': True} and not tocs(pdf) and 'built' not in sr


@pytest.mark.parametrize('langs', [(None, 'ja'), ('ja', None), ('fr', 'ja')])
def test_entries_keep_the_language_of_the_tags_around_them(tmp_path, langs):
    """191r C1: the entries stay under their own Div, so none takes or loses a language."""

    def mod(pdf):
        for i, l in enumerate(langs):
            if l:
                doc(pdf).K[i]['/Lang'] = pikepdf.String(l)

    pdf, c, _ = case(tmp_path, TWO, TOC2, DIVS, mod)
    divs = [k for k in els(doc(pdf)) if str(k.S) == '/Div']
    assert [shape(k) for k in divs] == [('Div', [('TOC', [ITEM] * 4)])] * 2 and not c['refused']
    assert [str(k.get('/Lang', '')) or None for k in divs] == list(langs)


def test_a_language_set_on_the_block_itself_is_kept_on_its_entries(tmp_path):
    pdf, c, _ = case(tmp_path, [{**TWO[0], 'in': None}, {**TWO[1], 'in': None}], TOC2, mod=setk(1, '/Lang', 'ja'))
    assert [str(k.get('/Lang', '')) for t in tocs(pdf) for k in els(t)] == [''] * 4 + ['ja'] * 4 and c['built'][0][
        'entries'
    ] == 8


def test_languages_that_take_turns_refuse_the_page(tmp_path):
    """194r F2: English, Japanese, English again: the third part would move ahead of the second."""
    three = [
        {'S': 'P', 'lines': entries(a, b), 'page': 2, 'in': k} for k, a, b in (('a', 0, 3), ('b', 3, 6), ('c', 6, 8))
    ]
    pdf, c, _ = case(tmp_path, three, TOC2, {k: {'S': 'Div'} for k in 'abc'}, setk(1, '/Lang', 'ja'))
    assert refused(c) == [(2, 'mixed_languages')] and not tocs(pdf) and str(doc(pdf).K[1].Lang) == 'ja'


@pytest.mark.parametrize('lang', [None, 'ja'])
def test_an_entry_in_two_languages_refuses_the_page(tmp_path, lang):
    """194r F2: a title and its page number in tags of their own, one of them with another language."""
    blocks = [{'S': 'L', 'page': 2, 'key': 'l'}]
    for i, x in enumerate(entries(0, 8)):
        t, n = x.rsplit(' ', 1)
        blocks += [
            {'S': 'LI', 'page': 2, 'in': 'l', 'key': f'i{i}'},
            {'S': 'LBody', 'page': 2, 'in': f'i{i}', 'lines': [(0, t, 0)]},
            {'S': 'Lbl', 'page': 2, 'in': f'i{i}', 'lines': [(300, n, 13)]},
        ]

    def mod(pdf):
        if lang:
            doc(pdf).K[0].K[2].K[0]['/Lang'] = pikepdf.String(lang)

    pdf, c, _ = case(tmp_path, blocks, TOC2, mod=mod)
    assert refused(c) == ([(2, 'mixed_languages')] if lang else []) and len(tocs(pdf)) == (0 if lang else 1)


@pytest.mark.parametrize(
    'blocks,groups,at', [(TWO, DIVS, None), ([ONE], None, 0)], ids=['on the Document', 'on the block itself']
)
def test_spoken_text_on_the_document_or_the_block_refuses_the_page(tmp_path, blocks, groups, at):
    """194r F2."""

    def mod(pdf):
        (doc(pdf) if at is None else doc(pdf).K[at])['/Alt'] = pikepdf.String('Spoken words')

    pdf, c, _ = case(tmp_path, blocks, TOC2, groups, mod)
    assert refused(c) == [(2, 'spoken_text')] and not tocs(pdf)


@pytest.mark.parametrize('i,key', [(1, '/ActualText'), (0, '/Alt'), (0, '/E')])
def test_spoken_text_on_a_tag_around_the_entries_refuses_the_page(tmp_path, i, key):
    """191r C2: listed for a person, and nothing is changed."""
    pdf, c, sr = case(tmp_path, TWO, TOC2, DIVS, setk(i, key, 'Spoken words for one part'))
    assert refused(c) == [(2, 'spoken_text')] and not c['built'] and not tocs(pdf) and sr['contents'] == [2]
    assert (
        str(doc(pdf).K[i][key]) == 'Spoken words for one part'
        and [shape(k) for k in els(doc(pdf))][:2] == [('Div', ['P'])] * 2
    )


def test_a_div_left_empty_goes_with_its_id(tmp_path):
    """191r C8: no empty Div stays, also when it has an ID, and the ID leaves the IDTree."""

    def mod(pdf):
        doc(pdf).K[1]['/ID'] = pikepdf.String('d2')
        pdf.Root.StructTreeRoot.IDTree = pikepdf.Dictionary(Names=pikepdf.Array([pikepdf.String('d2'), doc(pdf).K[1]]))

    pdf, c, _ = case(tmp_path, TWO, TOC2, DIVS, mod)
    assert c['built'][0]['entries'] == 8 and [shape(k) for k in els(doc(pdf)) if str(k.S) != '/P'] == [
        ('Div', [('TOC', [ITEM] * 8)])
    ]
    assert not [k for k in walk(doc(pdf)) if '/K' not in k]
    assert 'd2' not in [
        str(x)
        for x in (pdf.Root.StructTreeRoot.get('/IDTree') or {}).get('/Names', [])
        if isinstance(x, (str, pikepdf.String))
    ]


def test_a_link_inside_an_entry_moves_with_it(tmp_path):
    blocks = [
        {'S': 'P', 'page': 2, 'key': 'p', 'lines': entries(0, 3)},
        {'S': 'Link', 'page': 2, 'in': 'p', 'text': entries(3, 4)[0]},
        {'S': 'P', 'page': 2, 'lines': entries(4, 8)},
    ]
    pdf, c, _ = case(tmp_path, blocks, TOC2)
    (t,) = tocs(pdf)
    assert [shape(k) for k in els(t)] == [ITEM] * 3 + [('TOCI', [('Reference', ['Link'])])] + [ITEM] * 4
    link = next(e for e in walk(t) if str(e.S) == '/Link')
    assert str(link.P.S) == '/Reference' and c['built'][0]['entries'] == 8


def test_a_table_or_a_figure_among_the_entries_refuses_the_page(tmp_path):
    blocks = [
        {'S': 'L', 'page': 2, 'key': 'l'},
        {'S': 'Figure', 'page': 2, 'in': 'l', 'text': entries(0, 1)[0]},
        {'S': 'P', 'page': 2, 'lines': entries(1, 8)},
    ]
    pdf, c, sr = case(tmp_path, blocks, TOC2)
    assert refused(c) == [(2, 'holds_other_tags')] and not tocs(pdf) and sr['contents'] == [2]


def test_a_tag_a_bookmark_points_at_keeps_the_page_as_it_was(tmp_path):
    def mod(pdf):
        item = pdf.make_indirect(pikepdf.Dictionary(Title=pikepdf.String('Contents'), SE=doc(pdf).K[1]))
        pdf.Root.Outlines = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.Outlines, First=item, Last=item, Count=1)
        )
        item.Parent = pdf.Root.Outlines

    pdf, c, _ = case(tmp_path, [{'S': 'P', 'text': 'Title page', 'page': 1}, ONE], TOC2, mod=mod)
    assert refused(c) == [(2, 'named_elsewhere')] and not tocs(pdf)


def test_a_tag_a_link_target_names_by_its_id_keeps_the_page_as_it_was(tmp_path):
    """194r F2: a structure destination holds the tag's ID, not the tag."""

    def mod(pdf):
        doc(pdf).K[1].ID = pikepdf.String('list-1')
        fit = pikepdf.Name.Fit
        pdf.Root.StructTreeRoot.IDTree = pikepdf.Dictionary(
            Names=pikepdf.Array([pikepdf.String('list-1'), doc(pdf).K[1]])
        )
        go = pikepdf.Dictionary(
            S=pikepdf.Name.GoTo,
            D=pikepdf.Array([pdf.pages[1].obj, fit]),
            SD=pikepdf.Array([pikepdf.String('list-1'), fit]),
        )
        item = pdf.make_indirect(pikepdf.Dictionary(Title=pikepdf.String('Contents'), A=go))
        pdf.Root.Outlines = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.Outlines, First=item, Last=item, Count=1)
        )
        item.Parent = pdf.Root.Outlines

    pdf, c, _ = case(tmp_path, [{'S': 'P', 'text': 'Title page', 'page': 1}, ONE], TOC2, mod=mod)
    assert refused(c) == [(2, 'named_elsewhere')] and not tocs(pdf) and str(doc(pdf).K[1].ID) == 'list-1'


@pytest.mark.parametrize('index', [True, False])
def test_text_drawn_inside_a_form_is_moved_only_when_its_index_can_follow(tmp_path, index):
    """194r F2: a form without an index entry of its own can't name the new tags."""

    def mod(pdf):
        if not index:
            del pdf.pages[1].obj.Resources.XObject.Fm0.StructParents

    pdf, c, _ = case(tmp_path, [ONE], TOC2, mod=mod, form=True)
    assert refused(c) == ([] if index else [(2, 'form_content')]) and len(tocs(pdf)) == index


PROSE = [
    'The river ran past the harbor and the garden',
    'until the winter light was gone from it.',
    'Nobody came back to the house that year.',
]


@pytest.mark.parametrize(
    'second,built,why', [(entries(4, 8), [2, 3], []), (PROSE, [], [(2, 'named_elsewhere'), (3, 'few_entries')])]
)
def test_a_list_that_says_it_goes_on_from_another_goes_with_it(tmp_path, second, built, why):
    """/ContinuedFrom names the list on the page before: that name holds the list only while the tag that says it stays."""
    li = lambda t, p, k: [{'S': 'LI', 'page': p, 'in': k, 'text': x} for x in t]

    def mod(pdf):
        a, b = doc(pdf).K[1], doc(pdf).K[2]
        a.ID = pikepdf.String('list-1')
        b.A = pikepdf.Dictionary(O=pikepdf.Name.List, ContinuedList=True, ContinuedFrom=pikepdf.String('list-1'))

    pdf, c, _ = case(
        tmp_path,
        [
            {'S': 'P', 'text': 'Title page', 'page': 1},
            {'S': 'L', 'page': 2, 'key': 'a'},
            *li(entries(0, 4), 2, 'a'),
            {'S': 'L', 'page': 3, 'key': 'b'},
            *li(second, 3, 'b'),
        ],
        {'sections': {'toc_pages': [2, 3]}},
        mod=mod,
    )
    assert [x['page'] for x in c['built']] == built and refused(c) == why


def test_a_list_over_two_pages_keeps_the_items_of_the_page_not_built(tmp_path):
    li = lambda t, p: [{'S': 'LI', 'page': p, 'in': 'l', 'text': x} for x in t]
    prose = ['The river ran past the harbor and the garden', 'until the winter light was gone from it']
    pdf, c, _ = case(tmp_path, [{'S': 'L', 'page': 2, 'key': 'l'}, *li(entries(0, 8), 2), *li(prose, 3)], TOC2)
    assert c['built'][0]['entries'] == 8 and [shape(k) for k in els(doc(pdf))][:2] == [
        ('TOC', [ITEM] * 8),
        ('L', ['LI', 'LI']),
    ]


def test_an_item_that_goes_on_to_a_page_not_built_refuses_the_page(tmp_path):
    """194r F2: its text on the next page has no other tag to stay in."""
    li = [{'S': 'LI', 'page': 2, 'in': 'l', 'key': f'i{i}', 'text': x} for i, x in enumerate(entries(0, 8))]
    blocks = [{'S': 'L', 'page': 2, 'key': 'l'}, *li, {'S': 'P', 'page': 3, 'in': 'i7', 'lines': PROSE}]
    pdf, c, _ = case(tmp_path, blocks, TOC2)
    assert (
        refused(c) == [(2, 'shared_tag')]
        and not tocs(pdf)
        and shape(els(doc(pdf))[0]) == ('L', ['LI'] * 7 + [('LI', ['P'])])
    )


def test_a_contents_list_over_two_pages_is_one_toc(tmp_path):
    pdf, c, _ = case(
        tmp_path,
        [{'S': 'P', 'lines': entries(0, 4), 'page': 2}, {'S': 'P', 'lines': entries(4, 8), 'page': 3}],
        {'sections': {'toc_pages': [2, 3]}},
    )
    assert [(x['page'], x['entries'], x.get('after')) for x in c['built']] == [(2, 4, None), (3, 4, True)]
    (t,) = tocs(pdf)
    assert len(els(t)) == 8


IDX = [f'{x}, {n}' for x, n in zip(['anchor', 'basket', 'candle', 'dagger'], [9, 31, 44, 60])]


@pytest.mark.parametrize(
    'lines,built,why',
    [
        (entries(3, 5), [1, 2, 3], None),
        (IDX, [1, 3], 'reads_as_index'),
        (PROSE, [1, 3], 'few_entries'),
        ([f'{t} {n}' for t, n in zip(TITLES, (2, 90, 95))], [1, 3], 'not_carrying_on'),
    ],
)
def test_a_page_between_two_contents_pages(tmp_path, lines, built, why):
    """191r C4: built with them only when it reads as contents and its numbers carry on; otherwise listed as not built."""
    pdf, c, sr = case(
        tmp_path,
        [
            {'S': 'P', 'lines': entries(0, 3), 'page': 1},
            {'S': 'P', 'lines': lines, 'page': 2},
            {'S': 'P', 'lines': entries(5, 8), 'page': 3},
        ],
        {'sections': {'toc_pages': [1, 3]}},
        n=100,
    )
    assert [x['page'] for x in c['built']] == built and refused(c) == ([(2, why)] if why else [])
    assert (c['refused'] or c['built'][1:2])[0]['between'] is True and (
        '/TOC' in {str(k.S) for k in els(doc(pdf)) if k.get('/Pg') == pdf.pages[1].obj}
    ) is False
    assert sum(len(els(t)) for t in tocs(pdf)) == (8 if not why else 6)


def test_a_page_between_goes_with_a_neighbour_that_was_refused(tmp_path):
    """194r F2: the page after reads as contents and carries the numbers on, but a bookmark holds its tag."""

    def mod(pdf):
        item = pdf.make_indirect(pikepdf.Dictionary(Title=pikepdf.String('More'), SE=doc(pdf).K[2]))
        pdf.Root.Outlines = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.Outlines, First=item, Last=item, Count=1)
        )
        item.Parent = pdf.Root.Outlines

    pdf, c, _ = case(
        tmp_path,
        [{'S': 'P', 'lines': entries(a, b), 'page': p} for p, a, b in ((1, 0, 3), (2, 3, 5), (3, 5, 8))],
        {'sections': {'toc_pages': [1, 3]}},
        mod=mod,
        n=100,
    )
    assert [x['page'] for x in c['built']] == [1] and refused(c) == [(2, 'not_carrying_on'), (3, 'named_elsewhere')]


def test_a_page_listed_as_contents_and_as_notes_is_not_built(tmp_path):
    """194r F2."""
    pdf, c, _ = case(
        tmp_path,
        [{'S': 'P', 'lines': entries(0, 4), 'page': 2}, {'S': 'P', 'lines': entries(4, 8), 'page': 3}],
        {'sections': {'toc_pages': [2, 3], 'notes_pages': [3, 3]}},
    )
    assert [x['page'] for x in c['built']] == [2] and refused(c) == [(3, 'notes_pages')]


def test_a_top_heading_hidden_from_the_tags_still_names_the_page(tmp_path):
    """194r F2: "INDEX" at the top, marked as an artifact."""

    def mod(pdf):
        pg = pdf.pages[1].obj
        pg.Contents = pdf.make_stream(
            b'/Artifact BMC BT /F1 10 Tf 72 765 Td (INDEX) Tj ET EMC\n' + pg.Contents.read_bytes()
        )

    pdf, c, _ = case(tmp_path, [ONE], TOC2, mod=mod)
    assert refused(c) == [(2, 'own_heading')] and c['refused'][0]['kind'] == 'index' and not tocs(pdf)


def test_a_page_listed_as_contents_and_as_the_start_of_the_index_is_not_built(tmp_path):
    """191r C3: index_from wins; the page is not counted as a contents page that lacks its tags."""
    pdf, c, sr = case(
        tmp_path,
        [{'S': 'P', 'lines': entries(0, 4), 'page': 2}, {'S': 'P', 'lines': entries(4, 8), 'page': 58}],
        {'sections': {'toc_pages': [2, 58], 'index_from': 58}},
        n=60,
    )
    assert (
        [x['page'] for x in c['built']] == [2]
        and refused(c) == [(58, 'index_start')]
        and 58 not in (sr['contents'] or [])
    )


def test_the_page_heading_is_read_also_when_it_is_no_part_of_the_entries(tmp_path):
    pdf, c, _ = case(tmp_path, [{'S': 'H1', 'text': 'Bibliography', 'page': 2}, ONE], TOC2)
    assert refused(c) == [(2, 'own_heading')] and c['refused'][0]['kind'] == 'bib' and not tocs(pdf)


def test_the_publishers_own_contents_list_is_left_alone(tmp_path):
    blocks = [{'S': 'TOCI', 'page': 2, 'in': 't', 'text': x} for x in entries(0, 8)]
    pdf, c, sr = case(tmp_path, blocks, TOC2, {'t': {'S': 'TOC'}})
    assert (
        not c['built'] and not c['refused'] and shape(els(doc(pdf))[0]) == ('TOC', ['TOCI'] * 8) and not sr['contents']
    )


def test_items_the_toc_operation_made_are_rebuilt_only_when_crowded(tmp_path):
    """The operation turns whole tags into items: kept where each holds one entry, taken apart where one holds several."""
    wo = {'sections': {'toc_pages': [2]}, 'toc': {'item_styles': ['P'], 'pages': [2, 2]}}
    (tmp_path / 'a').mkdir()
    (tmp_path / 'b').mkdir()
    pdf, c, _ = case(tmp_path / 'a', [{'S': 'P', 'text': x, 'page': 2} for x in entries(0, 8)], wo)
    assert not c['built'] and not c['refused'] and [len(els(t)) for t in tocs(pdf)] == [8]
    pdf, c, sr = case(tmp_path / 'b', TWO, wo, DIVS)
    assert c['built'][0]['entries'] == 8 and sum(len(els(t)) for t in tocs(pdf)) == 8 and not sr['items']


def test_too_many_contents_pages_are_all_left(tmp_path):
    pdf, c, sr = case(
        tmp_path,
        [{'S': 'P', 'lines': entries(0, 8), 'page': p} for p in range(2, 14)],
        {'sections': {'toc_pages': list(range(2, 14))}},
        n=30,
    )
    assert {w for _, w in refused(c)} == {'too_many_pages'} and len(c['refused']) == 12 and not tocs(pdf)


# ------------------------------------------------------------------ what review.md says
def test_every_reason_has_words():
    """Each reason lib/contents.py and fix_contents() can give is said in review.md in plain words."""
    import re
    import pipesrc

    src = pipesrc.MODULES['lib/contents.py'].split('def read_page')[1]
    app = pipesrc.MODULES['lib/apply_back.py']
    app = app[app.index('\nCT_CHAIN = ') : app.index('\ndef fix_backmatter(')]
    codes = (
        set(re.findall(r"'why': '(\w+)'", src + app))
        | set(re.findall(r"why(?:, x)? = '(\w+)'", app))
        | set(re.findall(r"why\.append\('(\w+)'\)", app))
        | set(re.findall(r"return (?:\[p\]|sorted\(mine\)), '(\w+)'", app))
        | set(re.findall(r"leave\(p, '(\w+)'\)", app))
        | set(re.findall(r"'(reads_as_\w+)'", src))
        | {'own_heading', 'index_start', 'notes_pages'}
    )
    assert not codes - set(C.SAID) and not [w for w in C.SAID.values() if '_' in w or w.endswith('.')]
    # every other reason is found above: _reads_as() gives these four, and it stands before read_page()
    assert set(C.SAID) - codes == {f'reads_as_{what}' for what in ('prose', 'notes', 'index', 'bibliography')}


def test_review_md_names_the_items_to_look_at_and_the_pages_left(tmp_path):
    """191r C6: the items without a page number and the unread numbers, page by page; listed, not counted."""
    from test_band_whole_lines import report

    log = {
        'contents': {
            'built': [
                {
                    'page': 1,
                    'entries': 9,
                    'no_number': ['PART ONE', 'by Ann Marsh'],
                    'unread': ['Foreword xiH'],
                    'layout': 'number_last',
                }
            ],
            'refused': [{'page': 2, 'why': 'side_by_side', 'lines': 20}],
        }
    }
    md, rec = report(tmp_path, [], log)
    assert 'Contents Pages Read from Their Printed Lines (1 built, 1 left as they were)' in md
    assert (
        '- PDF 1: 9 entries built\n  - Without a page number (2): "PART ONE", "by Ann Marsh"\n  - With a page number that could not be read (1): "Foreword xiH"\n'
        in md
    )
    assert (
        '- PDF 2: left as it was, because its entries stand in columns or side by side' in md
        and 'narrow margin' not in md
    )
    assert rec['apply']['contents'] == log['contents'] and rec['glance']['needs_person']['executor_deferrals'] == 0
    (tmp_path / 'm').mkdir()
    log['contents']['built'][0]['near'] = [{'line': 'The south', 'with': '4. Harbor 30 The south'}]
    md, rec = report(tmp_path / 'm', [], log)  # D67
    assert (
        '  - Joined with the entry above by a narrow margin (1): "The south" in "4. Harbor 30 The south"\n' in md
        and 'can be a group title of its own' in md
    )
    assert rec['glance']['needs_person']['executor_deferrals'] == 0
    (tmp_path / 'n').mkdir()
    md, rec = report(tmp_path / 'n', [], {'contents': {'built': [], 'refused': []}})
    assert 'Printed Lines' not in md and 'contents' not in rec['apply']
