"""#227 (283): "Lines That Look Like Headings" (lib/headgroups.py). Lines that look alike are offered to a person as one group, never to the AI, and
only a person's choice makes them headings. Made-up books throughout.

    python -m pytest tests/test_headgroups.py -q
"""

import copy, json, os, re, shutil, subprocess, time

import pikepdf
import pytest

from lib import auditrows, headgroups as G, headlist, workorder_check
from ports import serving
from review import core, sessions as S
from test_band_whole_lines import report
from test_hyphens import run
from test_review_draft import call
from test_ruleheads import levels

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME, OTHER = 'Test Reviewer', 'Another Person'
BOATS = [
    'RED CANOE',
    'WHITE RAFT',
    'LONG SKIFF',
    'SMALL FERRY',
    'OLD BARGE',
    'QUIET SLOOP',
    'GREEN KAYAK',
    'TALL CUTTER',
    'BROAD DINGHY',
    'SWIFT KETCH',
    'PLAIN PUNT',
    'BLUE YAWL',
    'GRAY TENDER',
    'LAST LAUNCH',
]


# ------------------------------------------------------------------ the lines, as the audit writes them
def line(text, page, top=200, size=12, **more):
    return {
        'obj': f'{1000 * page + int(top)} 0',
        'style': 'P',
        'page': page,
        'text': text,
        'size': size,
        'bold': 0,
        'italic': 0,
        'lines': 1,
        'box': [40, top, 40 + 7 * len(text), top + size],
        'vis': [0, 0, 432, 648],
        'above': 20,
        'below': 8,
        'left': None,
        'right': None,
        'prev': ('P', 'the text before'),
        'next': ('P', 'the text after'),
        'possible': True,
        'level': None,
        **more,
    }


def data(*lines, pages=60, contents=()):
    return {
        'source': 'x',
        'pages': pages,
        'body': 10,
        'contents': list(contents),
        'lines': sorted(lines, key=lambda x: (x['page'], x['box'][1])),
    }


def boats(**more):
    return [line(t, 3 + 2 * i, **more) for i, t in enumerate(BOATS)]


def offered(*lines, **more):
    return [[x['text'] for x in g['lines']] for g in G.offers(data(*lines, **more))]


def ticks(lines):
    return {x['text']: (odd, on) for x, odd, on in G.marked(lines)}


def test_lines_that_look_alike_are_offered_together():
    assert offered(*boats()) == [BOATS]
    assert offered(*boats()[:9]) == [], 'nine lines are too few'
    assert offered(*[line(t, 3 + i // 2, 200 + 100 * (i % 2)) for i, t in enumerate(BOATS)]) == [], (
        'seven pages are too few'
    )
    italics = [line(t.title(), 3 + i, italic=0.8) for i, t in enumerate(BOATS)]
    numbered = [line(f'{i + 1}. {t.title()}', 3 + i, 300) for i, t in enumerate(BOATS)]
    assert offered(*italics, *numbered) == [[x['text'] for x in italics], [x['text'] for x in numbered]]
    assert offered(*boats(possible=False)) == [BOATS], "capitals that the AI's list leaves out are found too"
    assert offered(*[line(t.title(), 3 + i, italic=0.8, possible=False) for i, t in enumerate(BOATS)]) == [], (
        'other lines of ordinary size are not'
    )


NOT = {
    'labels of a map': boats(left=6, right=9),
    'words in a picture': boats(picture=True),
    'heads of a table': boats(table=True),
    'running heads': [line('THE BOATS', 3 + i, 30) for i in range(20)],
    'running heads with the page number': [line(f'{i + 3} {t}', 3 + i, 30) for i, t in enumerate(BOATS)],
    'a bibliography': [
        line(f'{t.title()}, vol. 12, 19{20 + i}, 114-136', 40 + i, italic=0.9) for i, t in enumerate(BOATS)
    ],
    'measures': [line(f'{i + 1}. {t.title()} 12 by 34', 3 + i) for i, t in enumerate(BOATS)],
    'steps of a work': [
        line(f'{i % 7 + 1}. {t.title()}', 10 + i // 7, 150 + 40 * (i % 7)) for i, t in enumerate(BOATS)
    ],
    'lines that end in a page number': [line(f'{t}  ....  {i + 5}', 3 + i) for i, t in enumerate(BOATS)],
    'lines in the paragraph of their text': boats(joined=True),
}


@pytest.mark.parametrize('what', NOT)
def test_what_is_not_offered(what):
    assert offered(*NOT[what]) == []


def test_lines_of_the_contents_pages_are_not_offered():
    assert (
        offered(*[line(t, 3 + i // 2, 200 + 100 * (i % 2)) for i, t in enumerate(BOATS * 2)], contents=range(3, 17))
        == []
    )


def test_sizes_that_text_recognition_reads_a_little_differently_are_one_group():
    lines = [{**x, 'size': 10 + 0.5 * (i % 5)} for i, x in enumerate(boats())]
    assert offered(*lines) == [BOATS]
    assert all(on for _, on in ticks(lines).values())  # sizes vary in this book, so no size is odd
    larger = [line(t.title().upper() + ' HARBOR', 4 + 2 * i, size=18) for i, t in enumerate(BOATS)]
    assert sorted(map(len, offered(*boats(), *larger))) == [14, 14]


def test_odd_lines_come_first_and_have_no_tick():
    lines = boats()
    lines[3].update(size=14)
    lines[5].update(text='qUIET SLOOP')
    lines[8].update(above=None, below=60, box=[40, 40, 120, 52])
    got = G.marked(lines)
    assert [(x['text'], on) for x, _, on in got[:4]] == [
        ('SMALL FERRY', False),
        ('qUIET SLOOP', False),
        ('BROAD DINGHY', False),
        ('RED CANOE', True),
    ]
    assert [o for _, o, _ in got[:4]] == [
        'larger than most of the others',
        'starts with a small letter',
        'at the top of the page, where running heads stand',
        None,
    ]


def test_a_group_with_more_than_a_few_odd_lines_has_no_tick_at_all():
    lines = boats()
    for x in lines[:4]:
        x['text'] = x['text'].lower()[0] + x['text'][1:]
    got = ticks(lines)
    assert not any(on for _, on in got.values()) and sum(bool(o) for o, _ in got.values()) == 4


def test_lines_decided_to_be_text_and_part_labels_have_no_tick_and_the_others_keep_theirs():
    lines = [{**x, 'page': x['page'] + 40 * k, 'obj': f'{x["obj"]}{k}'} for k in range(4) for x in boats()]
    labels = ['PART ONE', 'PART TWO', 'PART THREE', 'CHAPTER 4']
    for x, t in zip(lines, labels):
        x['text'] = t
    text = {x['obj'] for x in lines[4:8]}
    got = G.marked(lines, text)
    assert (
        [(o, on) for _, o, on in got[:8]] == [(G.LABEL, False)] * 4 + [(G.TEXT, False)] * 4
        and all(on and not o for _, o, on in got[8:])
        and len(got) == 56
    )
    text = {x['obj'] for x in lines[4:12]}
    assert not any(on for _, _, on in G.marked(lines, text)), (
        'eight of 56 decided to be text: the whole group is doubtful'
    )
    parts = [{**x, 'text': f'PART {i + 1}'} for i, x in enumerate(boats())]
    assert all(on and not o for _, o, on in G.marked(parts)), 'a group of part labels is one kind'
    for x in parts[4:]:
        x['text'] = 'RED CANOE'
    assert [o for _, o, on in G.marked(parts) if not on] == [G.LABEL] * 4 + [None] * 10, 'four of 14: a mixed group'


def boats_named(name):
    """boats() with name(i, the boat) as their words."""
    return [{**x, 'text': name(i, x['text'])} for i, x in enumerate(boats())]


@pytest.mark.parametrize('word', ['CHAPTER', 'LESSON', 'UNIT', 'PART'])
def test_numbered_labels_from_ten_on_are_offered_like_the_first_nine(word):
    """#227 (283): "CHAPTER 10" has two figures after its first letters, as a measure or a page number has. A label's own number is none of these."""
    assert offered(*boats_named(lambda i, _boat: f'{word} {i + 1}')) == [[f'{word} {i + 1}' for i in range(14)]]


def test_only_the_number_of_a_label_counts_for_nothing():
    assert offered(*boats_named(lambda _i, boat: f'{boat} 12 BY 30')) == []
    assert offered(*boats_named(lambda i, _boat: f'PART {i + 1} 1920 AND 1930')) == []


def opening(page, name, number='4', gap=80, title='The Boats of the Bay', **more):
    """A chapter's first page: its number, its title, and the author's name far above the text."""
    return [
        line(number, page, 80, size=11, above=None, below=5),
        line(title, page, 96, size=14, above=5, below=9, level='H2'),
        line(name, page, 119, size=9, above=9, below=gap, **more),
    ]


def test_the_authors_under_the_chapter_titles_have_no_tick_and_say_why():
    names = ['ANA REYES', "KIM LEE AND PAT O'HARA", 'JO VAN DER BERG']
    lines = [{**x, 'size': 9} for x in boats()]
    for i, name in enumerate(names):
        lines += opening(40 + 9 * i, name)
    (group,) = [t for t in G.addable(data(*lines)) if len(t['offer']['lines']) > 9]
    rows = group['offer']['lines']
    assert {r['text']: r.get('odd') for r in rows if not r['on']} == dict.fromkeys(names, G.AUTHOR)
    assert sum(r['on'] for r in rows) == 14


@pytest.mark.parametrize(
    'change',
    [
        {'gap': 8},
        {'title': 'EXHIBIT 23'},
        {'name': 'THE OLD PIER'},
        {'name': 'WHO WAS THERE?'},
        {'name': 'NOTES'},
        {'name': 'PIER 14 EAST'},
    ],
)
def test_a_heading_under_a_title_is_no_author(change):
    assert len(G.authors(data(*opening(40, 'ANA REYES')))) == 1
    assert G.authors(data(*opening(40, **{'name': 'ANA REYES', **change}))) == set()


def test_a_name_far_down_the_page_is_no_author():
    low = []
    for x in opening(40, 'ANA REYES'):
        x0, top, x1, bottom = x['box']
        low.append({**x, 'box': [x0, top + 260, x1, bottom + 260]})
    assert G.authors(data(*low)) == set()


@pytest.mark.parametrize(
    'change',
    [
        {'text': 'BIRD J FMAMJJASOND'},
        {'next': ('P', '0 50 100 1 50')},
        {'prev': ('P', '0.2-')},
        {'left': 6},
        {'right': 12},
    ],
)
def test_the_words_of_a_chart_or_table_have_no_tick_and_say_why(change):
    lines = boats()
    lines[4].update(change)
    assert [(odd, on) for _line, odd, on in G.marked(lines)] == [(G.CHART, False)] + [(None, True)] * 13


def test_a_section_number_or_a_page_number_beside_a_heading_makes_no_chart():
    lines = boats()
    beside = [{'next': ('P', '14')}, {'prev': ('P', '1.2')}, {'prev': ('P', 'IV')}, {'next': ('P', '')}]
    for x, change in zip(lines[2:], beside):
        x.update(change)
    assert all(on for _line, _odd, on in G.marked(lines))


def test_a_group_with_the_words_of_many_charts_has_no_tick():
    lines = boats()
    for x in lines[:4]:
        x['next'] = ('P', '5 10 15')
    assert not any(on for _line, _odd, on in G.marked(lines)), 'four of 14: a mixed group'


def test_of_two_lines_under_each_other_only_the_first_is_offered():
    first = [line(t, 3 + i, 200, next=('P', f'{t} IN LATIN')) for i, t in enumerate(BOATS)]
    second = [line(f'{t} IN LATIN', 3 + i, 214, above=2) for i, t in enumerate(BOATS)]
    assert offered(*first, *second) == [BOATS]
    assert offered(*first, *[{**x, 'box': [40, 300, 200, 312]} for x in second]) == [
        [t for a in zip(first, second) for t in (a[0]['text'], a[1]['text'])]
    ], 'with text between them, both are'


def test_lines_that_are_headings_already_are_shown_and_not_counted():
    lines = boats()
    lines[0]['level'] = lines[1]['level'] = 'H3'
    (t,) = G.addable(data(*lines))
    assert [r.get('level') for r in t['offer']['lines']] == ['H3', 'H3'] + [None] * 12
    for x in lines[2:5]:
        x['level'] = 'H3'
    assert G.addable(data(*lines)) == [], 'nine are left to decide'


def test_the_level_follows_the_headings_above():
    chapter = lambda lv, p: line('The Harbor', p, 100, size=20, style=lv, level=lv)
    assert G.addable(data(chapter('H2', 3), *boats()))[0]['offer']['level'] == 'H3'
    assert G.addable(data(chapter('H1', 3), *boats()))[0]['offer']['level'] == 'H2'
    assert G.addable(data(*boats()))[0]['offer']['level'] == 'H2', "never the book's title"
    lines = boats()
    for x in lines[:4]:
        x['level'] = 'H4'
    assert G.addable(data(chapter('H2', 3), *lines))[0]['offer']['level'] == 'H4', (
        "the lines that are headings show the book's own choice"
    )
    d = data(chapter('H2', 3), *boats())
    (t,) = G.addable(d, {'retype': [{'obj': d['lines'][0]['obj'], 'type': 'H1'}]})
    assert t['offer']['level'] == 'H2', "the AI's decisions count"
    lines = boats()
    lines[6].update(style='H1', level='H1')
    got = lambda wo: [
        (x['text'], x.get('odd'), x['on'])
        for x in G.addable(data(*lines), wo)[0]['offer']['lines']
        if x['obj'] == lines[6]['obj']
    ]
    assert got({}) == [(lines[6]['text'], None, True)]
    assert got({'retype': [{'obj': lines[6]['obj'], 'type': 'P'}]}) == [(lines[6]['text'], G.TEXT, False)], (
        'a heading of the file that the AI made text'
    )


def test_a_chapters_title_does_not_go_under_the_last_heading_of_the_chapter_before():
    """309: the level under the heading above is not the right one when that heading ends the chapter before."""
    head = lambda lv, p, top=300: line('Along the Shore', p, top, size=11, style=lv, level=lv)
    lines = boats()
    for i in (0, 5, 10):
        lines[i]['level'] = 'H2'  # three titles of 16, which is under a fifth
    lines += [line(t, 31 + 2 * i) for i, t in enumerate(('WIDE LUGGER', 'LEAN PILOT'))]
    under = [head('H3', p) for p in range(3, 34, 2)] + [
        head('H4', p, 400) for p in range(9, 23, 2)
    ]  # each chapter ends with a level 3 or 4
    t = G.addable(data(line('The Boats of the Bay', 1, level='H1', size=22), *lines, *under))[0]
    assert (len(t['offer']['lines']), t['offer']['level']) == (16, 'H2')
    beside = boats()
    near = [head('H2', 2)] + [
        head('H3', x['page'] + 1) for x in beside[2:]
    ]  # the other headings of this kind are level 3 already
    assert G.addable(data(*beside, *near))[0]['offer']['level'] == 'H3'


def test_one_line_near_the_books_title_does_not_move_the_whole_group_up():
    lines = [{**x, 'page': x['page'] + 30 * k, 'obj': f'{x["obj"]}{k}'} for k in range(2) for x in boats()]
    h = lambda lv, p: line('The Harbor', p, 100, size=20, style=lv, level=lv)
    assert G.addable(data(h('H1', 1), h('H2', 4), *lines))[0]['offer']['level'] == 'H3', (
        'one of 28 stands under the title'
    )


def test_chapter_labels_go_under_the_books_title():
    lines = boats()
    [
        x.update(text='CHAPTER ' + n)
        for x, n in zip(
            lines, 'ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN FOURTEEN'.split()
        )
    ]
    ends = [line('Along the Shore', x['page'], 400, size=11, style='H3', level='H3') for x in lines]
    assert G.addable(data(line('The Harbor', 2, level='H2'), *lines, *ends))[0]['offer']['level'] == 'H2'


def test_a_group_with_more_than_one_way_of_numbering_has_no_tick():
    lines = [
        {**x, 'text': f'{n} {x["text"].title()}'}
        for x, n in zip(
            boats(), ['I.', 'II.', 'III.', 'IV.', 'V.', 'VI.', 'A.', 'B.', 'E.', '(1)', '(2)', '(3)', '(4)', '7']
        )
    ]
    got = G.marked(lines)
    assert [o for _, o, _ in got] == [G.NUMBERING] * 8 + [None] * 6 and not any(on for _, _, on in got)
    lines = [{**x, 'text': f'{i + 1} {x["text"].title()}'} for i, x in enumerate(boats())]
    lines[4]['text'] = 'A. Old Barge'
    got = G.marked(lines)
    assert [(o, on) for _, o, on in got] == [(G.NUMBERING, False)] + [(None, True)] * 13, (
        'one line: the others keep their ticks'
    )


def test_headings_in_the_same_paragraph_as_their_text_are_shown_and_cannot_be_ticked():
    x = line('THE HARBOR BELL', 40, joined=True)
    (t,) = G.addable(data(*boats(), x))
    last = t['offer']['lines'][-1]
    assert (last['text'], last['on'], last['why']) == ('THE HARBOR BELL', False, G.JOINED) and len(
        t['offer']['lines']
    ) == 15
    assert G.add({}, t, {'level': 'H3', 'on': [x['obj']]}, NAME) == G.UNKNOWN


# ------------------------------------------------------------------ "Find lines that look like this one"
def titles(n=5):
    return [line(t.title(), 5 + 9 * i, size=22, top=100) for i, t in enumerate(BOATS[:n])]


def test_a_person_starts_from_one_line_and_gets_its_group():
    d = data(*titles(), *boats())
    adds = {G.KIND: G.addable(d)}
    assert len(adds[G.KIND]) == 1
    t = G.find(adds, d, titles()[2]['obj'])
    assert (
        [r['text'] for r in t['offer']['lines']] == [t_.title() for t_ in BOATS[:5]]
        and t['offer']['start'] == titles()[2]['obj']
        and len(adds[G.KIND]) == 2
    )
    assert G.find(adds, d, titles()[4]['obj']) is t and G.find(adds, d, boats()[0]['obj']) is adds[G.KIND][0], (
        'a line that a group shows leads to that group'
    )
    again = {G.KIND: G.addable(d)}
    G.widen(again, d, [{'kind': G.KIND, 'target': t['target'], 'value': {}}])
    assert [x['id'] for x in again[G.KIND]] == [x['id'] for x in adds[G.KIND]]


def test_a_line_that_cannot_start_a_group_says_why():
    d = data(
        line('IN A TABLE', 5, table=True),
        line('IN A MAP', 6, picture=True),
        line('A HEADING AND ITS TEXT', 7, joined=True),
        line('Ordinary words', 8, size=10),
        *titles(),
    )
    ob = {x['text']: x['obj'] for x in d['lines']}
    adds = {}
    assert [G.find(adds, d, ob[t]) for t in ('IN A TABLE', 'IN A MAP', 'A HEADING AND ITS TEXT')] == [
        G.IN_TABLE_NOW,
        G.IN_PICTURE,
        G.JOINED,
    ]
    assert (
        'ordinary text' in G.find(adds, d, ob['Ordinary words'])
        and 'Reload' in G.find(adds, d, '99 0')
        and adds[G.KIND] == []
    )
    assert [x.get('why') for p in (5, 6, 7) for x in G.on_page(adds, d, p) if x['text'].isupper()] == [
        G.IN_TABLE_NOW,
        G.IN_PICTURE,
        G.JOINED,
    ]
    (x,) = [x for x in G.on_page(adds, d, 5) if 'why' not in x]
    assert x['text'] == 'Red Canoe' and 'card' not in x


def lessons(n=12):
    """Labels printed like the text, some with a title, as the audit lists a line that nothing but its label tells."""
    names = [f'Lesson {i + 1}' + (f' The {BOATS[i].title()}' if i % 2 else '') for i in range(n)]
    return [line(name, 4 + 3 * i, 300, size=10, possible=False, by_label=True) for i, name in enumerate(names)]


def texts(card):
    return [r['text'] for r in card['offer']['lines']]


def refused(order, d):
    """What the order check drops."""
    dropped = []
    G.check_orders(order, d, lambda *why: dropped.append(why))
    return dropped


def test_a_label_in_the_look_of_the_text_finds_the_others_like_it():
    """#227 (322): "Lesson 10" printed like the text. A person can start from it; nothing offers it, and no other group changes."""
    others = [
        line('Supplementary Lesson 3', 50, size=10, by_label=True),
        line('Part 2', 51, size=10, by_label=True),
        line('Lesson 30', 52, size=12.5, by_label=True),
    ]
    plain = [*boats(), line('Ordinary words', 56, size=10)]
    d = data(*lessons(), *others, *plain)
    assert G.addable(d) == G.addable(data(*plain))
    adds = {G.KIND: G.addable(d)}
    obj = {x['text']: x['obj'] for x in d['lines']}
    card = G.find(adds, d, obj['Lesson 10 The Swift Ketch'])
    assert texts(card) == [x['text'] for x in lessons()]
    assert all(r['on'] for r in card['offer']['lines']) and card['offer']['level'] in G.LEVELS
    assert texts(G.find(adds, d, others[0]['obj'])) == ['Supplementary Lesson 3']
    assert G.find(adds, d, obj['Ordinary words']) == G.NO_LOOK
    order = chosen(card)
    assert len(G.retypes(order)) == 12 and refused(order, d) == [] and G.KEY in order
    again = {G.KIND: G.addable(d)}
    G.widen(again, d, [{'kind': G.KIND, 'target': card['target'], 'value': {}}])
    assert card['id'] in [x['id'] for x in again[G.KIND]]


@pytest.mark.parametrize(
    'look',
    [
        {'bold': 1},
        {'size': 14},
        {'bold': 1, 'size': 14},
        {'italic': 0.8},
        {'bold': 1, 'joined': True, 'cut': G.BETWEEN, 'after': 'The boats.'},
    ],
)
@pytest.mark.parametrize('groups_before', [False, True])
def test_a_label_in_bold_or_larger_letters_that_a_person_chose_is_in_its_group_once(look, groups_before):
    """The audit lists such a line for its label alone. The search by look left it out of its own group, or found nothing at all."""
    start = line('Lesson 30', 52, by_label=True, possible=False, **{'size': 10, **look})
    d = data(start, *lessons(), *boats(bold=1), line('Notes', 57, bold=1, size=14))
    adds = {G.KIND: G.addable(d)} if groups_before else {}
    before = len(adds.get(G.KIND) or [])
    card = G.find(adds, d, start['obj'])
    assert texts(card) == ['Lesson 30'] and card['offer']['start'] == start['obj']
    assert len(adds[G.KIND]) == before + 1 and G.find(adds, d, start['obj']) is card


def test_labels_in_bold_find_each_other_and_not_the_plain_ones():
    bold = [line(f'Lesson {i}', 40 + i, size=12, bold=1, by_label=True, possible=False) for i in range(3)]
    card = G.find({}, data(*lessons(), *bold), bold[1]['obj'])
    assert texts(card) == ['Lesson 0', 'Lesson 1', 'Lesson 2']


def test_a_listed_line_that_is_no_label_after_all_says_why():
    """The file of an older audit can hold one."""
    prose = line('Chapter 3, which follows', 10, size=14, bold=1, by_label=True)
    adds = {}
    assert G.find(adds, data(prose, *boats()), prose['obj']) == G.NO_LABEL and adds[G.KIND] == []


def in_its_paragraph(number, page, cut):
    return line(f'Lesson {number}', page, size=10, by_label=True, joined=True, after='The boats were kept.', cut=cut)


def test_a_label_that_shares_its_paragraph_with_the_text_is_found_and_not_selected():
    """It is separated from its text only when a person selects it, like every such heading; no other group shows it."""
    can, cannot = in_its_paragraph(20, 40, G.BETWEEN), in_its_paragraph(21, 43, G.INSIDE)
    d = data(*lessons(9), can, cannot, *boats())
    (group,) = G.addable(d)
    assert len(group['offer']['lines']) == 14
    card = G.find({G.KIND: [group]}, d, lessons()[0]['obj'])
    rows = card['offer']['lines']
    assert [(r['text'], r['on'], r.get('note')) for r in rows[9:]] == [('Lesson 20', False, G.SEPARATED)]
    assert all(r['on'] for r in rows[:9])
    order = {}
    assert G.add(order, card, {'level': 'H2', 'on': [r['obj'] for r in rows]}, NAME) is None
    assert len(G.retypes(order)) == 10 and refused(order, d) == []
    assert G.find({}, d, cannot['obj']) == G.NOT_SAFE
    assert texts(G.find({}, d, can['obj']))[-1] == 'Lesson 20'


def test_a_label_takes_the_level_its_series_has():
    first, *others = lessons()
    first.update(level='H4', style='H4', size=14, by_label=False)
    card = G.find({}, data(line('The Harbor', 2, level='H1'), first, *others), others[8]['obj'])
    assert card['offer']['level'] == 'H4' and texts(card) == [x['text'] for x in others]


LABELS = {
    'Lesson 10': ('lesson', False),
    'LESSON 10: At the Market': ('lesson', False),
    'Supplementary Lesson 4': ('lesson', True),
    'Chapter IV': ('chapter', False),
    'Chapter 3, The Harbor': ('chapter', False),
    'Part 2 – The Bay': ('part', False),
}
PROSE = [
    'Lesson 10 shows how the boats were kept.',
    'Part 2 of the book',
    'Lesson 10,',
    'Lessons',
    'Boats 10',
    'Chapter 3, which follows',
    'Chapter 3; it follows',
    'Section 2: see the harbor',
    'Chapter 3 … and the bay',
    'Part 2, (where the boats',
    'Chapter 3, The boats came in later.',
]


@pytest.mark.parametrize('words', LABELS)
def test_what_a_label_is(words):
    assert G.label(words) == LABELS[words]


@pytest.mark.parametrize('words', PROSE)
def test_a_sentence_that_opens_like_a_label_is_none(words):
    assert G.label(words) is None


# ------------------------------------------------------------------ the choice in the work order
def offer(*lines, was=None):
    return G.addable(data(*(lines or boats())), was=was)[0]


def chosen(t, level='H3', without=(), by=NAME, press='', names=None):
    """by: who finishes the review. press: the name stored with the button. names: {a line's words: who changed its tick after it}."""
    at = {r['text']: r['obj'] for r in t['offer']['lines']}
    wo = {}
    assert (
        G.add(
            wo,
            t,
            {'level': level, 'on': [o for x, o in at.items() if x not in without]},
            by,
            None,
            press,
            {at[x]: w for x, w in (names or {}).items()},
        )
        is None
    )
    return wo


def test_a_choice_names_the_person_for_every_line():
    wo = chosen(offer(), without=('RED CANOE',))
    (g,) = wo[G.KEY]
    assert (len(g['lines']), [r['text'] for r in g['left']], {r['by'] for r in g['lines'] + g['left']}) == (
        13,
        ['RED CANOE'],
        {NAME},
    )
    assert set(G.retypes(wo).values()) == {('H3', g['id'])} and len(G.retypes(wo)) == 13


def test_another_person_changes_one_line_and_signs_only_that_one():
    was = chosen(offer(), without=('RED CANOE',))
    for r in was[G.KEY][0]['lines'] + was[G.KEY][0]['left']:
        r['on'] = '2026-12-01'
    t = offer(was=was)
    assert t['earlier']['level'] == 'H3' and len(t['earlier']['lines']) == 13
    (g,) = chosen(t, without=('RED CANOE', 'LONG SKIFF'), by=OTHER, press=NAME, names={'LONG SKIFF': OTHER})[G.KEY]
    assert {(r['by'], r['on']) for r in g['lines']} == {(NAME, '2026-12-01')} and [
        (r['text'], r['by']) for r in g['left']
    ] == [('RED CANOE', NAME), ('LONG SKIFF', OTHER)]
    (g,) = chosen(t, by='A Third Person', press=NAME, names={'RED CANOE': OTHER})[G.KEY]
    assert sorted((r['text'], r['by']) for r in g['lines'] if r['by'] != NAME) == [('RED CANOE', OTHER)]
    assert G.people(g, lambda d: d).startswith(f'{NAME} on 2026-12-01 (13 lines), {OTHER} on ')
    (g,) = chosen(t, 'H4', by='A Third Person', press=OTHER)[G.KEY]
    assert {r['by'] for r in g['lines']} == {OTHER}, 'another level is a new choice for every line'
    (g,) = chosen(t, without=('RED CANOE',), by=OTHER)[G.KEY]
    assert {(r['by'], r['on']) for r in g['lines'] + g['left']} == {(NAME, '2026-12-01')}, (
        'a choice kept from before this build carries no name of a press'
    )


def test_the_name_is_that_of_the_press_and_not_of_the_person_who_finishes():
    t = offer()
    wo = {}
    a = {
        'kind': G.KIND,
        'target': t['target'],
        'value': {'level': 'H3', 'on': [r['obj'] for r in t['offer']['lines'][1:]]},
        'by': NAME,
        'names': {t['offer']['lines'][0]['obj']: 'A Third Person'},
    }
    assert core.add_entries(wo, [a], {G.KIND: [t]}, OTHER) == []
    (g,) = wo[G.KEY]
    assert {r['by'] for r in g['lines']} == {NAME} and [r['by'] for r in g['left']] == ['A Third Person']


@pytest.mark.parametrize(
    'v,why',
    [
        ({'level': 'H9', 'on': ['3200 0']}, 'not a heading level'),
        ({'level': 'H3', 'on': []}, 'no line is ticked'),
        ({'level': 'H3', 'on': ['7 0']}, G.UNKNOWN),
        (None, 'not a heading level'),
    ],
)
def test_a_choice_that_does_not_fit_is_refused(v, why):
    wo = {}
    assert G.add(wo, offer(), v, NAME) == why and wo == {}


def test_the_cards_decision_for_one_line_wins_when_a_person_made_it():
    wo = chosen(offer())
    o = '3200 0'
    no = []
    ai = {**copy.deepcopy(wo), 'retype': [{'obj': o, 'type': 'H2', 'confidence': 'high'}, {'obj': '1 0', 'type': 'H2'}]}
    G.settle(ai, no)
    assert [r['obj'] for r in ai['retype']] == ['1 0'] and not no
    mine = {**copy.deepcopy(wo), 'retype': [{'obj': o, 'type': 'H2', 'why': 'added by ' + NAME}]}
    G.settle(mine, no)
    assert G.KEY not in mine and [(x['why'], x['lines']) for x in no] == [(G.ELSEWHERE, [o])]
    twice = {G.KEY: wo[G.KEY] + [{**wo[G.KEY][0], 'id': 'like-x'}]}
    no.clear()
    G.settle(twice, no)
    assert len(twice[G.KEY]) == 1 and no[0]['why'] == G.TWICE


@pytest.mark.parametrize(
    'change,why',
    [
        (lambda g: None, None),
        (lambda g: g['lines'][0].pop('by'), G.NOBODY),
        (lambda g: g['lines'][0].update(text='OTHER WORDS'), G.UNKNOWN),
        (lambda g: g['lines'][0].update(obj='7 0'), G.UNKNOWN),
        (lambda g: g['lines'][0].update(y=300), G.UNKNOWN),
        (lambda g: g['lines'][0].update(of=2), G.UNKNOWN),
        (lambda g: g['lines'][0].update(y=201.5), None),
        (lambda g: g['left'].append(g['lines'].pop()), None),
        (lambda g: g.update(level='P'), 'not a heading level'),
        (lambda g: g.update(lines=[]), 'no line is ticked'),
        (lambda g: g['lines'].append(g['lines'][0]), G.TWICE),
    ],
)
def test_the_order_check_keeps_only_a_named_choice_for_lines_of_this_book(change, why):
    lines = [{**x, 'y': 200, 'of': 1} for x in boats()]
    wo, said = chosen(offer(*lines), without=('LAST LAUNCH',)), []
    change(wo[G.KEY][0])
    G.check_orders(wo, data(*lines), lambda k, it, w: said.append((k, w)))
    assert said == ([(G.KEY, why)] if why else []) and (G.KEY in wo) == (not why)


def test_the_ai_cannot_write_such_a_choice():
    wo = {'schema': 'workorder/0.2', **chosen(offer())}
    dropped = workorder_check.check(
        wo,
        {
            'source': {'pages': 60},
            'elements': [],
            'figures': [],
            'headings': [],
            'heading_candidates': [],
            'styles': [],
            'tables': [],
            'lists': [],
        },
        set(),
        set(),
    )
    assert G.KEY not in wo and any(G.KEY in json.dumps(d) for d in dropped), dropped


def test_the_older_reasons_for_an_open_heading_are_settled_by_a_choice():
    assert auditrows.still_heading({'obj': '3200 0', 'text': 'RED CANOE'}, chosen(offer()), {}) is True


# ------------------------------------------------------------------ a made-up book, from the audit to the result
def book(path, names=BOATS, table=False, inside=('Table', 'TR', 'TD'), size=12):
    """Fourteen pages: a title, two chapters, and on every page a boat's name in capitals over its text. table: the first two names stand in one, or
    in the tags of inside."""
    N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
    pdf = pikepdf.new()
    nums = []
    font = pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding))
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    top_ = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root, K=A([])))
    root.K = A([top_])
    for n, name in enumerate(names, 1):
        rows = [('H1', 'The Boats of the Bay', 22, 40)] * (n == 1) + [
            ('H2', 'Boats of the Shore' if n == 1 else 'Boats of the Deep', 16, 80)
        ] * (n in (1, 8))
        rows += [
            (
                'P',
                f'The people of the bay kept every boat for many years and mended it, page {n} row {i}',
                10,
                110 + 12 * i,
            )
            for i in range(5)
        ] + [('P', name, size, 200)]
        rows += [
            ('P', f'This boat was built of light wood and it carried four people, page {n} row {i}', 10, 220 + 12 * i)
            for i in range(5)
        ]
        page = pdf.add_blank_page(page_size=(432, 648))
        page.obj.Resources = D(Font=D(F1=font))
        page.obj.StructParents = n - 1
        row, out = A([]), ''
        for i, (s, t, z, top) in enumerate(rows):
            e = pdf.make_indirect(D(Type=N.StructElem, S=N('/' + s), P=top_, Pg=page.obj, K=A([i])))
            row.append(e)
            at = top_
            if table and t == name and n < 3:
                for k in inside:
                    x = pdf.make_indirect(D(Type=N.StructElem, S=N('/' + k), P=at, K=A([])))
                    at.K.append(x)
                    at = x
                e.P = at
            at.K.append(e)
            out += f'/{s} <</MCID {i}>> BDC BT /F1 {z} Tf 40 {648 - top - z} Td ({t}) Tj ET EMC\n'
        page.obj.Contents = pikepdf.Stream(pdf, out.encode('latin-1'))
        nums += [n - 1, pdf.make_indirect(row)]
    root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    with pdf.open_metadata() as m:
        m['dc:title'] = 'The Boats of the Bay'
    pdf.save(path)
    return str(path)


@pytest.fixture(scope='module')
def audited(tmp_path_factory):
    """(the book, the folder of its audit, the lines)."""
    d = tmp_path_factory.mktemp('boats')
    src = book(d / 'b.pdf')
    run('audit.py', src, d / '_audit')
    return src, d / '_audit', core.load(str(d / '_audit' / G.FILE))


def test_the_audit_writes_the_lines_to_a_file_of_their_own(audited, tmp_path):
    src, ad, got = audited
    (t,) = G.addable(got)
    rows = t['offer']['lines']
    assert (
        [r['text'] for r in rows] == BOATS
        and t['offer']['level'] == 'H3'
        and all(r['on'] for r in rows)
        and [r['page'] for r in rows] == list(range(1, 15))
    )
    assert got['source'] == S.sha_file(src) and [x['level'] for x in got['lines'] if x['level']] == ['H1', 'H2', 'H2']
    digest = (ad / 'digest.json').read_text()
    assert not any(w in digest for w in (G.KEY, G.KIND, 'heading_lines')), 'the AI is not told of them'
    before = {f.name: f.read_bytes() for f in ad.iterdir() if f.is_file()}
    run('audit.py', src, tmp_path / 'only', env={'AUDIT_ONLY': 'lines'})
    assert json.loads((tmp_path / 'only' / G.FILE).read_text()) == got
    assert {f.name: f.read_bytes() for f in ad.iterdir() if f.is_file()} == before and not (
        tmp_path / 'only' / 'digest.json'
    ).exists()


def test_the_audit_lists_a_label_that_is_printed_like_the_text(tmp_path):
    names = [f'Lesson {n}' for n in range(1, 13)]
    src = book(tmp_path / 'b.pdf', names=[*names, 'The boats were kept', 'Lesson 9 shows how.'], size=10)
    run('audit.py', src, tmp_path / 'a', env={'AUDIT_ONLY': 'lines'})
    got = core.load(str(tmp_path / 'a' / G.FILE))
    listed = [x for x in got['lines'] if x.get('by_label')]
    assert [x['text'] for x in listed] == names and {x['size'] for x in listed} == {got['body']}
    assert G.addable(got) == []
    assert texts(G.find({}, got, listed[9]['obj'])) == names


def test_a_table_that_holds_a_line_keeps_it_out(tmp_path):
    src = book(tmp_path / 'b.pdf', table=True)
    run('audit.py', src, tmp_path / 'a', env={'AUDIT_ONLY': 'lines'})
    got = core.load(str(tmp_path / 'a' / G.FILE))
    assert [x['text'] for x in got['lines'] if x.get('table')] == BOATS[:2] and [
        r['text'] for r in G.addable(got)[0]['offer']['lines']
    ] == BOATS[2:]


def test_a_picture_that_holds_a_line_keeps_it_out(tmp_path):
    """309: a picture's tag that names no place on the page. A screen reader reads its alt text and no heading in it."""
    src = book(tmp_path / 'b.pdf', table=True, inside=('Figure',))
    run('audit.py', src, tmp_path / 'a', env={'AUDIT_ONLY': 'lines'})
    got = core.load(str(tmp_path / 'a' / G.FILE))
    assert [x['text'] for x in got['lines'] if x.get('picture')] == BOATS[:2] and [
        r['text'] for r in G.addable(got)[0]['offer']['lines']
    ] == BOATS[2:]


def made(tmp_path, src, wo):
    """(the open result, its log, what verify.py found) of this order."""
    (tmp_path / 'workorder.json').write_text(json.dumps({'schema': 'workorder/0.2', **wo}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, tmp_path / 'workorder.json', out)
    run('verify.py', src, out)
    log, ver = (json.load(open(out + x)) for x in ('.log.json', '.verify.json'))
    assert (
        not log['failed']
        and ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and not ver['index'].get('dangling')
    )
    return pikepdf.open(out), log, ver


def test_a_choice_for_part_of_a_group_changes_only_the_ticked_lines(audited, tmp_path):
    src, _, got = audited
    wo = chosen(G.addable(got)[0], without=('RED CANOE',))
    pdf, log, ver = made(tmp_path, src, wo)
    with pdf:
        assert levels(pdf, *BOATS) == {t: 'P' if t == 'RED CANOE' else 'H3' for t in BOATS}
        with pdf.open_outline() as o:
            words = [c.title for a in o.root for b in a.children for c in b.children]
            assert words == BOATS[1:], 'the bookmarks follow'
    assert ver['headings']['counts'] == {'H1': 1, 'H2': 2, 'H3': 13} and ver['headings']['skipped_levels'] == []
    (g,) = log[G.KEY]['done']
    assert (g['level'], len(g['lines']), g['kept_as_text'], log[G.KEY]['left']) == ('H3', 13, 1, []) and {
        r['by'] for r in g['lines']
    } == {NAME}
    assert log['applied']['heading: a line that a person made a heading'] == 13


def test_without_a_choice_nothing_is_done(audited, tmp_path):
    pdf, log, ver = made(tmp_path, audited[0], {})
    with pdf:
        assert (
            G.KEY not in log
            and set(levels(pdf, *BOATS).values()) == {'P'}
            and ver['headings']['counts'] == {'H1': 1, 'H2': 2}
        )


def test_a_line_that_is_no_longer_there_is_listed(audited, tmp_path):
    src, _, got = audited
    wo = chosen(G.addable(got)[0])
    o = wo[G.KEY][0]['lines'][4]['obj']
    pdf, log, _ = made(tmp_path, src, {**wo, 'artifacts': {'elements': [{'obj': o, 'kind': 'Pagination'}]}})
    with pdf:
        assert len(log[G.KEY]['done'][0]['lines']) == 13 and [(x['obj'], x['why']) for x in log[G.KEY]['left']] == [
            (o, G.GONE)
        ]


@pytest.mark.parametrize('change', [{'y': 320}, {'of': 2}, {'text': 'RED BOAT'}])
def test_a_line_that_is_another_one_now_is_listed_and_not_changed(audited, tmp_path, change):
    """The number of a tag can stand for another line once the file was made anew. The order check refuses such a choice, and so does the executor."""
    src, _, got = audited
    wo = chosen(G.addable(got)[0])
    r = wo[G.KEY][0]['lines'][0]
    assert {'y', 'of'} <= r.keys() and r['of'] == 1
    r.update(change)
    said = []
    G.check_orders(copy.deepcopy(wo), got, lambda k, it, w: said.append(w))
    assert said == [G.UNKNOWN]
    pdf, log, _ = made(tmp_path, src, wo)
    with pdf:
        assert levels(pdf, *BOATS) == {t: 'P' if t == 'RED CANOE' else 'H3' for t in BOATS} and [
            (x['obj'], x['why']) for x in log[G.KEY]['left']
        ] == [(r['obj'], G.OTHER)]


def test_the_level_checks_run_on_the_result_and_lead_to_the_group(audited):
    """In a first review too, which has no list of the last result's headings."""
    _, ad, got = audited
    digest = core.load(str(ad / 'digest.json'))
    t = G.addable(got)[0]
    heads = lambda lv: core.heads_of(str(ad.parent), chosen(t, lv), digest)
    skips = lambda lv: [g for g in core.gaps(chosen(t, lv), digest, heads=heads(lv)) if 'skip' in json.dumps(g).lower()]
    assert core.heads_of(str(ad.parent), {}, digest) is None and [h['level'] for h in heads('H3')].count(3) == 14
    assert (
        skips('H3') == []
        and headlist.notes(heads('H3')).get(t['id'], []) == []
        and (bad := skips('H4'))
        and t['id'] in json.dumps(bad)
    )
    here = headlist.notes(heads('H4'))[t['id']]
    assert here and all(x['say'] for x in here)


def test_one_group_never_repeats_a_warning_for_every_line():
    row = lambda n, lv, card=None: {'page': n, 'text': f'Boat {n}', 'level': lv, 'obj': f'{n} 0', 'card': card}
    heads = [
        x for i in range(30) for x in (row(2 * i + 1, 1 if not i else 2), row(2 * i + 2, 4, 'add:heading_group:like-1'))
    ]
    said = [x['say'] for x in headlist.notes(heads)['add:heading_group:like-1']]
    assert (
        len(said) == headlist.NAMED + 1
        and said[-1] == f'A heading level is also skipped at {30 - headlist.NAMED} additional places.'
    ), said


# ------------------------------------------------------------------ review sessions, one after another
def finished(tmp_path, audited, lines=True):
    """A finished run of the made-up book: (its folder, its record, the AI's order, the PDF its decisions were made on). lines=False: from before this build."""
    src, ad, _ = audited
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    inp = str(R / '_intake' / 'intake.pdf')
    shutil.copy(src, inp)
    os.makedirs(R / 'reviews')
    shutil.copytree(ad, R / 'reviews' / '_audit')
    dp = str(R / 'reviews' / '_audit' / 'digest.json')
    ai = {'schema': 'workorder/0.2', 'source': {'sha256': S.sha_file(inp)}}
    if not lines:
        os.remove(R / 'reviews' / '_audit' / G.FILE)
    p = S.P(str(R))
    S.save(p['basis'], S.new_basis(str(R), inp, S.sha_file(inp), dp, ai, 'test'))
    (R / 'b_remediated.pdf').write_bytes(b'old')
    rec = {
        'schema': 'record/0.1',
        'written': '2026-12-20T10:00:00',
        'document': {'file': 'b.pdf', 'output': 'b_remediated.pdf'},
        'intake': {'result': {'pdf': 'intake.pdf'}},
        'workorder': ai,
        'run': {
            'digest_sha256': S.sha_file(dp)[:16],
            'model': 'm',
            'prompt_file': 'workorder_v17.md',
            'prompt_sha256': 'abc',
            'usage': {'cost_usd': 0},
        },
        'cost_total_usd': 0,
        'apply': {'applied': {}},
    }
    S.save(str(R / 'record.json'), rec)
    return R, rec, ai, inp


def test_a_choice_is_carried_into_later_reviews_and_can_be_taken_back(audited, tmp_path, monkeypatch):
    """Session 1 makes 13 of 14 lines headings. Session 2 opens with that choice, and another person takes one line back. Session 3 takes back the group."""
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    R, rec, ai, inp = finished(tmp_path, audited)
    p = S.P(str(R))
    adds = []
    for n, who, left in ((1, NAME, ['RED CANOE']), (2, OTHER, ['RED CANOE', 'OLD BARGE']), (3, OTHER, None)):
        s = S.open_session(str(R), rec, None, say=lambda *a: None)
        items, draft = core.load(p['items']), core.load(p['draft'])
        (t,) = items['addable'][G.KIND]
        on = {r['text']: r['obj'] for r in t['offer']['lines']}
        assert (
            list(on) == BOATS
            and not any(r.get('level') for r in t['offer']['lines'])
            and t['offer']['level'] == 'H3'
            and items['add_kinds'][G.KIND]
        )
        assert [len(a['value']['on']) for a in draft['additions']] == ([13] if n == 2 else [12] if n == 3 else []) and (
            'earlier' in t
        ) == (n > 1)
        assert draft['additions'] == adds, 'the choice opens as it was left, with the names of its presses'
        adds = (
            [
                {
                    'kind': G.KIND,
                    'target': t['target'],
                    'value': {'level': 'H3', 'on': [o for x, o in on.items() if x not in left]},
                    'by': NAME,
                    **({'names': {on['OLD BARGE']: OTHER}} if n == 2 else {}),
                }
            ]
            if left
            else []
        )
        wo = core.apply_decisions(ai, items['items'], {})
        assert core.add_entries(wo, adds, items['addable'], who) == []
        assert core.check(p['dir'], copy.deepcopy(wo)) == []
        S.save(p['draft'], {**draft, 'reviewer': who, 'additions': adds})
        core.finish(
            p['dir'],
            ai,
            wo,
            who,
            '2026-12-24',
            'page',
            decisions={},
            items=items['items'],
            additions=adds,
            gap_default='a test',
        )
        s = S.finish_session(str(R), S.session(str(R), s['id']), rec)
        order = core.load(os.path.join(p['sessions'], f'{s["id"]}.workorder.json'))
        d = tmp_path / f'after{n}'
        d.mkdir()
        pdf, log, _ = made(d, inp, order)
        with pdf:
            assert levels(pdf, *BOATS) == {x: 'P' if not left or x in left else 'H3' for x in BOATS}
        if left:
            (g,) = order[G.KEY]
            assert {r['by'] for r in g['lines']} == {NAME} and [r['by'] for r in g['left']] == [NAME, OTHER][:n]
        else:
            assert G.KEY not in order and G.KEY not in log
        rec = {**rec, 'apply': log, 'workorder': order}
        S.save(str(R / 'record.json'), rec)


def test_the_page_gets_the_groups_and_finds_others(audited, tmp_path, monkeypatch):
    """A run finished before the audit kept its lines: they are read in the background, once, and stay. Nothing in the order changes by looking."""
    from review import server

    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src, ad, _ = audited
    R = tmp_path / 'run'
    R.mkdir()
    shutil.copytree(ad, R / '_audit')
    os.remove(R / '_audit' / G.FILE)
    shutil.copy(src, R / 'b.pdf')
    ai = {'schema': 'workorder/0.2', 'source': {'sha256': S.sha_file(src)}}
    (R / 'workorder.ai.json').write_text(json.dumps(ai))
    (R / 'workorder.json').write_text(json.dumps(ai))
    core.prepare(str(R), str(R / 'b.pdf'))
    th = serving(lambda port: server.serve(str(R), '2026-12-24', port, open_browser=False))
    port = th.port
    got = {}
    for _ in range(600):
        try:
            got = json.loads(call(port, '/heading-groups')[1])
            if got['state'] in ('ready', 'failed'):
                break
        except OSError:
            pass
        time.sleep(0.1)
    assert got['state'] == 'ready' and (R / '_audit' / G.FILE).is_file()
    (t,) = got['groups']
    assert [r['text'] for r in t['offer']['lines']] == BOATS
    page = json.loads(call(port, '/heading-lines?page=8')[1])
    assert [(x['text'], x.get('level'), x.get('card')) for x in page['lines']] == [
        ('Boats of the Deep', 'H2', None),
        ('TALL CUTTER', None, t['id']),
    ]
    find = lambda obj: json.loads(call(port, '/heading-find', {'obj': obj})[1])
    new = find(page['lines'][0]['obj'])['card']
    assert [r['text'] for r in new['offer']['lines']] == ['Boats of the Shore', 'Boats of the Deep'] and find(
        page['lines'][1]['obj']
    )['card']['id'] == t['id']
    again = lambda gone: json.loads(call(port, '/heading-find', {'obj': page['lines'][0]['obj'], 'gone': gone})[1])[
        'card'
    ]  # #227 (347): "Remove this group" frees its lines
    here = lambda: [g['id'] for g in json.loads(call(port, '/heading-groups')[1])['groups']]
    assert here() == [t['id'], new['id']]
    assert again([t['id'], new['id']])['id'] == new['id'] and here() == [t['id'], new['id']], (
        'a group that is offered to everyone stays'
    )
    assert again('x')['id'] == again([5])['id'] == new['id'] and len(here()) == 2, (
        'nothing goes for a list that is none'
    )
    assert (
        'Reload' in find('99999 0')['none']
        and call(port, '/heading-find', {'obj': 5})[0] == 400
        and json.loads(call(port, '/heading-lines?page=x')[1])['lines'] == []
    )
    v = {'level': 'H3', 'on': [r['obj'] for r in t['offer']['lines']]}
    code, said, _ = call(
        port,
        '/finish',
        {
            'reviewer': NAME,
            'decisions': {},
            'additions': [{'kind': G.KIND, 'target': t['target'], 'value': v}],
            'accept_unreviewed': True,
            'gaps_ack': {'title_kept': 'a test'},
        },
    )
    assert code == 200 and 'error' not in json.loads(said), said
    th.join(20)
    order = core.load(str(R / 'workorder.json'))
    assert len(order[G.KEY][0]['lines']) == 14 and G.KEY not in core.load(str(R / 'workorder.ai.json'))


# ------------------------------------------------------------------ what is said
def test_review_md_names_the_person_and_not_the_ai(tmp_path):
    (g,) = chosen(offer(), without=('RED CANOE',))[G.KEY]
    for i, r in enumerate(g['lines']):
        r.update(on='2026-12-24', page=1 + i % 2)
    log = {
        G.KEY: {
            'done': [{'id': g['id'], 'level': 'H3', 'lines': g['lines'], 'kept_as_text': 1}],
            'left': [{**g['left'][0], 'page': 2, 'why': G.IN_TABLE}],
        }
    }
    md, rec = report(tmp_path, [], log, order={G.KEY: [g]})
    part = md[md.index('Lines Made Headings by a Person (13)') :].split('\n### ')[0]
    assert (
        f'- 13 lines at level 3, from "WHITE RAFT" on PDF 1 to "LAST LAUNCH" on PDF 1. Decided by {NAME} on December 24, 2026. 1 line of the group was left as before.'
        in part
    ), part
    assert (
        f'- PDF 2: "RED CANOE": {G.IN_TABLE}' in part
        and ' we ' not in part
        and len(rec['apply'][G.KEY]['done'][0]['lines']) == 13
    )


def test_the_words_on_the_page():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('hgDraft') : page.index('// #227 (319, 331): tables and lists')]
    assert '<h3 id="hgFindTitle" tabindex="-1">Find Similar Headings</h3>' in part and 'Start from One Line' not in page
    for w in (
        'Lines That Look Like Headings',
        'Find lines that look like this one',
        'Select all lines',
        'Clear selection',
        'Select at least one line in the list.',
        'Unusual lines appear first and are unselected by default. No changes are made until you confirm your selection.',
    ):
        assert w in page, w
    assert (
        'candidate' not in part.lower() and 'joined' not in part.lower().replace('.joined', '') and 'needName()' in part
    )
    assert '<details' not in part and part.index('hgList(t) +') < part.index('hgActs(t) +'), (
        'every line of a group stands open above its button'
    )
    status = page[page.index('function hgStatus') :][:1400]
    assert 'Choice from a previous session: ' in status and '.by' not in status and 'fmtDay' not in status, (
        'no name on the page'
    )
    assert 'id="hgLive" class="sr-only" aria-live="polite"' in page and 'role="status"' not in part
    assert part.count('data-hg="') >= 8 and all(
        f'data-hg="{b}"\' + said' in part for b in ('make', 'undo', 'all', 'none')
    )
    assert "'heading_group'" in page[page.index('const OWN_PLACE') :][:200]


def started():
    """A group that is offered to everyone and one that a person started from a line, with the page's lists"""
    d = data(*boats(), *[line(t, 40 + i, size=16) for i, t in enumerate(('Boats of the Deep', 'Boats of the Shore'))])
    adds = {G.KIND: G.addable(d)}
    G.find(adds, d, '40200 0')
    return d, adds


def test_a_removed_group_gives_its_lines_back():
    d, adds = started()
    big, own = adds[G.KIND]
    assert own['target'] == 'like-40200-0'

    def left(ids, additions=(), **more):
        a = {G.KIND: [big, {**own, **more}]}
        G.forget(a, ids, additions)
        return [t['id'] for t in a[G.KIND]]

    assert left([big['id'], own['id']]) == [big['id']], 'only the one a person started'
    assert (
        left([own['id']], [{'kind': G.KIND, 'target': own['target']}])
        == left([own['id']], earlier={'level': 'H2'})
        == left([])
        == left(None)
        == left([{}])
        == [big['id'], own['id']]
    )
    G.forget(adds, [own['id']], [])
    assert G.find(adds, d, '41200 0')['target'] == 'like-41200-0', 'another line of it starts a group of its own'


def test_a_group_that_a_person_started_can_be_removed(tmp_path, monkeypatch):
    """#227 (347): a group started from a wrong line stood on the page until the review was over."""
    from test_hidden_lines_list import drawn

    big, own = started()[1][G.KIND]
    adds = {'heading_group': [big, own]}

    def said(name, js):
        d = tmp_path / name
        d.mkdir()
        return drawn(d, monkeypatch, say=js, items=[], addable=adds)

    buttons = said('a', 'HG.map(hgActs)')
    one = r'<button type="button" data-hg="remove" aria-describedby="hgs-1" aria-label="Remove this group: [^"]*2 Lines[^"]*">Remove this group</button>'
    assert (
        'data-hg="remove"' not in buttons[0]
        and len(re.findall(one, buttons[1])) == 1
        and buttons[1].endswith('</button>')
    )
    after = '[HG.map(t => t.target), Object.keys(addById).length, state.additions.length, Object.keys(state.left_as_is).length, hgGone(t.id), els.hgLive.textContent, !hgDraft[t.id], hgFrom.lines[0].card || null]'
    start = '(() => { const t = HG[1]; hgFrom.lines = [{ obj: "40200 0", page: 40, card: t.id, text: "x", box: [0, 0, 1, 1], vis: [0, 0, 1, 1] }]; hgDraft[t.id] = hgNow(t); '
    kept, known, adds_left, as_is, gone, live, draft, card = said('b', start + f'hgRemove(t); return {after}; }})()')
    assert (
        (kept, known, adds_left, as_is, gone, draft, card) == ([big['target']], 1, 0, 0, True, True, None)
        and live.startswith('The group “')
        and live.endswith('” was removed.')
    )
    for name, choose in (
        (
            'c',
            f'state.additions.push({{ kind: "heading_group", target: t.target, value: {{ level: "H2", on: ["40200 0"] }} }}); ',
        ),
        ('d', 'leave(t); '),
    ):
        got = said(name, start + choose + f'hgRemove(t); return {after}; }})()')
        assert got[:5] == [[big['target']], 1, 0, 0, True] and got[5].endswith(
            '” was removed, and its choice was taken back.'
        )
    assert said(
        'e',
        '(() => { const t = HG[1]; hgKeep(t, { gone: true }); const was = hgGone(t.id); leave(t); return [was, hgGone(t.id)]; })()',
    ) == [True, False], 'a group with a choice is shown'


def test_the_list_counts_the_lines_that_the_heading_of_the_group_counts(tmp_path):
    """327: the heading said 13 lines and the list 14. A line that can't be made a heading stands after the others, outside the count."""
    from test_dates import js_file_cmd

    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = (
        page[page.index('const hgKind = ') : page.index('function hgStatus(t)')]
        + page[page.index('function hgList(t)') : page.index('function hgActs(t)')]
    )
    js = (
        'const HG_ROWS = 10, hgPage = {}, fmtN = String, plural = (n, a, b) => n + " " + (n === 1 ? a : b), hgPager = () => "", hgRow = (t, r, i) => "<li>" + r.obj + ":" + i + "</li>";\n'
        + part
        + 'const g = (n, no, kind) => ({ id: "a", offer: { kind, lines: [...Array(no).fill(0).map((_, i) => ({ obj: "w" + i, page: 1, why: "x" })), ...Array(n).fill(0).map((_, i) => ({ obj: "f" + i, page: i + 2 }))] } });\n'
        'const out = [hgTitle(g(13, 1, "capitals")), hgTitle(g(1, 0, "capitals")), hgTitle(g(3, 0, "numbered")), hgTitle(g(3, 0, "italics")), hgTitle(g(3, 0, "")), hgList(g(13, 1))]; hgPage.a = 2; out.push(hgList(g(13, 1)), hgList(g(10, 2)));\n'
        '(typeof print === "function" ? print : console.log)(JSON.stringify(out));\n'
    )
    cmd = js_file_cmd(js, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    out = json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=True).stdout)
    assert out[:5] == [
        '13 Uppercase Lines, PDF 2 to 14',
        '1 Uppercase Line, PDF 2',
        '3 Numbered Lines, PDF 2 to 4',
        '3 Italic Lines, PDF 2 to 4',
        '3 Lines That Look Alike, PDF 2 to 4',
    ]
    assert '>Lines 1 to 10 of 13<' in out[5] and 'additional' not in out[5] and '<li>w0' not in out[5]
    assert (
        '>Lines 11 to 13 of 13<' in out[6]
        and '>1 additional line can\'t be made a heading here:</h4><ul class="rh-list"><li>w0:13</li></ul>' in out[6]
    )
    assert 'Lines ' not in out[7] and ">2 additional lines can't be made headings here:<" in out[7], (
        'a page with none of the others'
    )


def test_ticks_and_a_level_set_before_the_button_is_pressed_survive_leaving_the_page(tmp_path):
    """309: a person clears ticks for a while and leaves. The page opens with them as they were, and lines the group no longer has are left out."""
    from test_dates import js_file_cmd

    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('function hgNow(t)') : page.index('const hgCount = t')]
    js = (
        'const saved = {}, localStorage = { getItem: k => k in saved ? saved[k] : null, setItem: (k, v) => { saved[k] = String(v); } }, added = () => null, KEY = "review:x", offer = { level: "H3", lines: ['
        '{ obj: "1 0", on: true }, { obj: "2 0", on: true }, { obj: "3 0", on: false }, { obj: "4 0", why: "in the same paragraph as its text" }] };\n'
        'const open = t => { const hgDraft = {}; '
        + part
        + '; return { now: () => hgNow(t), keep: v => hgKeep(t, v), show: () => { const v = hgNow(t); return v.level + " " + [...v.on].join(); } }; };\n'
        'const t = { id: "a", offer }, first = open(t), out = [first.show()], v = first.now(); v.on.delete("1 0"); v.on.add("4 0"); v.on.add("9 0"); v.level = "H2"; first.keep(v); out.push(open(t).show(), open({ id: "b", offer }).show());\n'
        'const u = { id: "b", offer }, one = open(t), two = open(u), w = two.now(); w.on.delete("2 0"); two.keep(w); const x = one.now(); x.level = "H4"; one.keep(x); out.push(open(t).show(), open(u).show());\n'
        'saved["review:x:hg"] = "broken"; out.push(open(t).show()); (typeof print === "function" ? print : console.log)(out.join("|"));\n'
    )
    cmd = js_file_cmd(js, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    assert (
        subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
        == 'H3 1 0,2 0|H2 2 0|H3 1 0,2 0|H4 2 0|H3 1 0|H3 1 0,2 0'
    ), 'the fourth and the fifth: two windows (302), each with a group of its own'
    assert page.count('hgKeep(t, v)') == 3 and 'localStorage.removeItem(HG_KEY)' in page, (
        'kept at every change before the button and at an undo, and gone after "Finish review"'
    )
