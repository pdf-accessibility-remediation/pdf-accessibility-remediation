"""lib/pagenums.py's proof() (271b, 271r): which numbers at a page's edge the book itself confirms as page numbers. Every book here is made up:
page numbers, and numbers that only look like them (hymns, entries, plates, years, articles), some hidden before and some still read."""

import os, sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from lib import pagenums as N

HEIGHT, ROWS = 700, 34
SIXTY = range(1, 61)
THIRD = {p for p in SIXTY if p % 3 == 0}
LIST, TABLE, INDEX, HEAD = {'L', 'LI', 'LBody'}, {'Table', 'TR', 'TD'}, {'Index', 'P'}, {'H2'}


def rom(v):
    s = ''
    for a, b in ((100, 'c'), (90, 'xc'), (50, 'l'), (40, 'xl'), (10, 'x'), (9, 'ix'), (5, 'v'), (4, 'iv'), (1, 'i')):
        while v >= a:
            s += b
            v -= a
    return s


def top(t, at=60, **k):
    return dict(zone='top', at=at, text=str(t), **k)


def foot(t, at=40, **k):
    return dict(zone='bottom', at=at, text=str(t), **k)


def gone(line):
    return {**line, 'hidden': True}


def third(p, line):
    return line if p % 3 == 0 else gone(line)  # every third one is still read, the others were hidden before


def book(pages, n=60):
    """pages {p: [lines]} as edge_lines() gives them: each page with ROWS printed lines, those named here the first or the last ones."""
    out = []
    for p in range(1, n + 1):
        lines, heads, feet = [], 0, ROWS - 1
        for q in sorted(pages.get(p, []), key=lambda q: q['at']):
            if q['zone'] == 'top':
                i = heads
                heads += 1
            else:
                i = feet
                feet -= 1
            t = q['at'] if q['zone'] == 'top' else HEIGHT - q['at'] - 9
            ws = q['text'].split()
            x0 = q.get('x', 230)
            lines.append(
                {
                    'i': i,
                    'text': ''.join(ws),
                    'words': ws,
                    'top': t,
                    'bottom': t + 9,
                    'x0': x0,
                    'x1': x0 + 5 * len(q['text']),
                    'size': q.get('size', 9.0),
                    'state': 'hidden' if q.get('hidden') else 'read',
                    'tags': set() if q.get('hidden') else {'Document'} | q.get('tags', {'P'}),
                    'runs': [],
                }
            )
        out.append(
            {
                'page': p,
                'height': HEIGHT,
                'rows': ROWS,
                'table': any(TABLE & ln['tags'] for ln in lines),
                'lines': lines,
            }
        )
    return out


def every(f, pages=SIXTY):
    return {p: [ln for ln in f(p) if ln] for p in pages}


def plate(p):
    return p in range(21, 25) or p in range(41, 45)  # eight plates that aren't counted


def counted(p):
    return p - (4 if p > 24 else 0) - (4 if p > 44 else 0)


def plate_no(p):
    return p - 20 if p < 30 else p - 36


def block(p, size):
    return 25 <= p < 25 + size  # one block of plates, numbered 1, 2, 3 …


FRONT = {p: p - 4 if p > 4 else rom(p) for p in SIXTY}  # page labels: i to iv, then 1 on

# name, pages, the pages whose number is confirmed (all others stay as they are), and what else book() or proof() takes
BOOKS = [
    # nothing in the book is hidden and it has no page labels of its own: nothing confirms a number, right or wrong
    ('page numbers at the foot', every(lambda p: [foot(p)]), ()),
    ('hymns at the top, page numbers at the foot', every(lambda p: [top(p), foot(p + 12)]), ()),
    ('the same, every third page number missing', every(lambda p: [top(p), p % 3 and foot(p + 12)]), ()),
    ('one hymn a page, no page numbers', every(lambda p: [top(p)]), ()),
    ('one year a page', every(lambda p: [top(1850 + p)]), ()),
    ('years at the top, page numbers at the foot', every(lambda p: [top(1850 + p), foot(p)]), ()),
    ('verse numbers, 14 a page', every(lambda p: [top(14 * p + 1)]), ()),
    ('line 35 at every foot', every(lambda p: [foot(35, 60)]), ()),
    ('a chapter number every 12 pages', every(lambda p: [p % 12 == 0 and top(p // 12)]), ()),
    ('four chapters of one page', every(lambda p: [top(p - 20)], range(21, 25)), ()),
    ('a table over 5 pages', every(lambda p: [top(p + 3, 65, tags=TABLE)], range(30, 35)), ()),
    (
        'a table over 5 pages, 40 rows a page',
        every(lambda p: [top(40 * (p - 30) + 1, 65, tags=TABLE)], range(30, 35)),
        (),
    ),
    ('a table over 10 pages without a table tag', every(lambda p: [top(p + 3, 65)], range(30, 40)), ()),
    (
        'hymns, and labels that are only the PDF pages',
        every(lambda p: [top(p)]),
        (),
        dict(labels={p: p for p in SIXTY}),
    ),
    ('entries from 101 on', every(lambda p: [top(100 + p)]), (), dict(n=120)),
    ('twelve plates', every(lambda p: [top(p - 30)], range(41, 53)), ()),
    ('roman pages, then arabic ones', every(lambda p: [foot(rom(p) if p <= 14 else p - 14)]), ()),
    ('part numbers i to iv', every(lambda p: [top(rom(p // 15 + 1))], (10, 25, 40, 55)), ()),
    ('two volumes', every(lambda p: [foot(p if p <= 30 else p - 30), p in (1, 31) and top(1 + p // 30, 90)]), ()),
    ('a diary, one day a page', every(lambda p: [top(p - 9)], range(10, 41)), ()),
    ('note numbers at the foot', every(lambda p: [foot(p - 4, 60)], range(5, 60)), ()),
    ('hymns whose numbers are the page labels', every(lambda p: [top(p - 4)], range(5, 61)), (), dict(labels=FRONT)),
    # the page numbers were hidden before: what else is numbered stays
    ('hymns, page numbers hidden', every(lambda p: [top(p), gone(foot(p + 12))]), ()),
    ('the same, every third page number missing', every(lambda p: [top(p), p % 3 and gone(foot(p + 12))]), ()),
    ('hymns below hidden running heads', every(lambda p: [gone(top(f'{p + 12} Songs', 40)), top(p)]), ()),
    ('hymn number = page number', every(lambda p: [top(p), gone(foot(p))]), ()),
    (
        'hymn number = page number, every third page number missing',
        every(lambda p: [top(p), p % 3 and gone(foot(p))]),
        (),
    ),
    (
        'hymn number = page number, 40 pages without a page number',
        every(lambda p: [top(p), p <= 20 and gone(foot(p))]),
        (),
    ),
    (
        'hymn number = page number, 30 such pages in the middle',
        every(lambda p: [top(p), not 21 <= p <= 50 and gone(foot(p))]),
        (),
    ),
    (
        'hymn number = page number - 4, 40 such pages',
        every(lambda p: [top(p - 4), p <= 20 and gone(foot(p))], range(5, 61)),
        (),
    ),
    ('plates on pages without a page number', every(lambda p: [top(p - 30) if 41 <= p <= 52 else gone(foot(p))]), ()),
    ('a table without a table tag', every(lambda p: [gone(foot(p)), 30 <= p < 40 and top(p + 3, 65)]), ()),
    ('days of a month', every(lambda p: [gone(foot(p)), 10 <= p <= 40 and top(p - 9)]), ()),
    ('note numbers', every(lambda p: [gone(top(p, 40)), foot(p - 4, 60)], range(5, 60)), ()),
    ('"Psalm 12" hidden at the foot, 12 at the top', every(lambda p: [gone(foot(f'Psalm {p}')), top(p)]), ()),
    ('the same on two pages of three', every(lambda p: [p % 3 and gone(foot(f'Psalm {p}')), top(p)]), ()),
    (
        'a law: "Art. 12" hidden on even pages, 13 alone on odd ones',
        every(lambda p: [top(p, 40) if p % 2 else gone(top(f'Art. {p}', 40))]),
        (),
    ),
    ('a law: "§ 12" hidden on even pages', every(lambda p: [top(p, 40) if p % 2 else gone(top(f'§ {p}', 40))]), ()),
    ('an article under a hidden head with its number', every(lambda p: [gone(top(f'Civil Code {p}', 30)), top(p)]), ()),
    (
        'chapters of one page, "Chapter 5" hidden',
        every(lambda p: [gone(top(f'Chapter {p}', 40)), foot(p, 60)], range(1, 25)),
        (),
    ),
    ('lessons, "Lesson 5 17" hidden', every(lambda p: [gone(top(f'Lesson {p // 2} {p}', 40)), foot(p // 2, 60)]), ()),
    (
        'page references that end an index page',
        every(lambda p: [gone(foot(p)), p > 40 and foot(3 * p, 52, tags=INDEX)]),
        (),
    ),
    (
        'chapter numbers over their titles, "1" on page 1',
        every(lambda p: [top(p // 12 + 1) if p % 12 == 1 else gone(foot(p))]),
        (),
    ),
    (
        'a Hawaiian book of one chapter a page, "Mokuna 5" hidden',
        every(lambda p: [top(p, 40) if p % 2 else gone(top(f'Mokuna {p}', 40))]),
        (),
    ),
    ('a list item a page', every(lambda p: [p % 3 and gone(foot(p)), top(p - 4, tags=LIST)], range(5, 60)), ()),
    (
        'a list item in the place of the missing page number',
        every(lambda p: [gone(foot(p)) if p % 3 else foot(p - 4, tags=LIST)], range(5, 60)),
        (),
    ),
    (
        'poems in roman figures before the text',
        every(lambda p: [top(rom(p - 1)) if 1 < p <= 12 else p > 12 and gone(foot(p - 12))]),
        (),
    ),
    (
        'plates in roman figures before the text',
        every(lambda p: [foot(rom(p - 8).upper()) if 8 < p <= 20 else p > 20 and gone(foot(p - 20))]),
        (),
    ),
    (
        'plates in roman figures on PDF pages 2 to 12',
        every(lambda p: [foot(rom(p - 1).upper()) if 1 < p <= 12 else p > 12 and gone(foot(p - 12))]),
        (),
    ),  # case 39b
    ('plates in roman figures after the text', every(lambda p: [gone(foot(p)) if p <= 40 else foot(rom(p - 40))]), ()),
    ('a facsimile with page numbers of its own', every(lambda p: [top(p + 100), gone(foot(p))]), (), dict(n=200)),
    (
        'a facsimile chapter where only its own page numbers stand',
        every(lambda p: [foot(p + 100) if 21 <= p <= 40 else gone(foot(p))]),
        (),
        dict(n=200),
    ),
    ('years 1 to 60, every fourth page number missing', every(lambda p: [top(p), p % 4 and gone(foot(p))]), ()),
    ('"12." is no lone number', every(lambda p: [top(f'{p}.') if p % 3 == 0 else gone(top(p))]), ()),
    ('"(12" is no lone number', every(lambda p: [top(f'{p})') if p % 3 == 0 else gone(top(p))]), ()),
    # page numbers that were left while others were hidden: these and no others
    ('every third page number left', every(lambda p: [third(p, foot(p))]), THIRD),
    ('the same in roman and arabic figures', every(lambda p: [third(p, foot(rom(p) if p <= 14 else p - 14))]), THIRD),
    ('the same between dashes', every(lambda p: [third(p, foot(f'- {p} -'))]), THIRD),
    ('the same in brackets', every(lambda p: [third(p, foot(f'[{p}]'))]), THIRD),
    (
        'the same in two volumes with a volume number',
        every(lambda p: [third(p, foot(p if p <= 30 else p - 30)), p in (1, 31) and top(1 + p // 30, 90)]),
        THIRD,
    ),
    ('the same with hymns at the top', every(lambda p: [top(p), third(p, foot(p + 12))]), THIRD),
    ('hymn number = page number, every third page number left', every(lambda p: [top(p), third(p, foot(p))]), ()),
    ('the last line of an index page', every(lambda p: [third(p, foot(p, tags=INDEX if p > 45 else {'P'}))]), THIRD),
    (
        'plates with numbers at the top',
        every(lambda p: [top(plate_no(p)) if plate(p) else third(p, foot(counted(p)))]),
        {p for p in THIRD if not plate(p)},
    ),
    (
        'plates with numbers at the foot',
        every(lambda p: [foot(plate_no(p)) if plate(p) else third(p, foot(counted(p)))]),
        {p for p in THIRD if not plate(p)},
    ),
    (
        'a block of 12 plates',
        every(lambda p: [foot(p - 24) if block(p, 12) else third(p, foot(p if p < 25 else p - 12))]),
        {p for p in THIRD if not block(p, 12)},
    ),
    (
        'a block of 40 plates',
        every(lambda p: [foot(p - 24) if block(p, 40) else third(p, foot(p if p < 25 else p - 40))], range(1, 101)),
        {p for p in range(3, 101, 3) if not block(p, 40)},
        dict(n=100),
    ),
    (
        'chapter openers with the number at the foot',
        every(lambda p: [foot(p) if p % 12 == 1 else gone(top(p, 45))]),
        {1, 13, 25, 37, 49},
    ),
    (
        'the same, hidden with the title',
        every(lambda p: [foot(p) if p % 12 == 1 else gone(top(f'Songs of the Sea {p}', 45))]),
        {1, 13, 25, 37, 49},
    ),
    (
        'page labels of its own, one page number in 14 hidden',
        every(lambda p: [gone(foot(p - 4)) if p % 14 == 5 else foot(p - 4)], range(5, 61)),
        {p for p in range(5, 61) if p % 14 != 5},
        dict(labels=FRONT),
    ),
    # known: nothing on the page tells these from page numbers, so a person sees each one with its picture (271b, case 35)
    ('entry numbers, two of three hidden by mistake', every(lambda p: [third(p, foot(p))]), THIRD),
]


@pytest.mark.parametrize('name, pages, want, more', [(b + ({},))[:4] for b in BOOKS], ids=[b[0] for b in BOOKS])
def test_exactly_these_numbers_are_confirmed(name, pages, want, more):
    n = more.get('n', 60)
    got, left = N.proof(book(pages, n), more.get('labels'), n)
    assert {x['page'] for x in got} == set(want)
    assert set(left.values()) <= set(N.WHY)
    assert not {(x['page'], x['zone']) for x in got} & set(left)


def test_the_number_of_the_first_chapter_is_not_offered_either():
    """It counts like the page numbers, but the numbers at its height are those of the other chapters. With fewer numbers there, a person decides."""
    ask = []
    opens = lambda last: every(lambda p: [top(p // 12 + 1) if p % 12 == 1 and p <= last else gone(foot(p))])
    got, _ = N.proof(book(opens(60)), None, 60, ask=ask)
    assert not got and not ask
    got, _ = N.proof(book(opens(13)), None, 60, ask=ask)
    assert not got and [(x['page'], x['way']) for x in ask] == [(1, 'hidden')]


def side(p):
    """Left-hand pages have their number at the left margin, the others' numbers end at the right one."""
    return 57 if p % 2 else 357 - 5 * (len(str(p)) - 1)


def longer(p, want):
    """A scan of 60 pages whose numbers stand 48 pt up, some still read; page p has more lines of text, so its number stands somewhere else."""
    pages = {}
    for q in SIXTY:
        usual = foot(q, 48 + q % 3 / 2, x=side(q))
        pages[q] = [{**usual, **want} if q == p else usual if q % 5 == 0 else gone(usual)]
    return pages


@pytest.mark.parametrize(
    'p, want, ok',
    [
        (25, {'at': 21}, True),
        (24, {'at': 21}, True),
        (7, {'at': 25}, True),
        (8, {'at': 33}, True),  # one, two or three lines more, on either side
        (25, {'at': 21, 'size': 9.5}, True),
        (25, {'at': 21, 'size': 12}, False),  # another type size
        (25, {'at': 21, 'x': 200}, False),
        (24, {'at': 21, 'x': 62}, False),  # at neither margin where the page numbers stand
        (25, {'at': 12}, False),  # farther than three lines
        (25, {'at': 60}, False),
        (25, {'at': 75}, False),  # deeper in the page, as a chapter's number
        (25, {'at': 21, 'text': '26'}, False),
        (25, {'at': 21, 'text': 'xxv'}, False),
    ],
    ids=str,
)  # it counts differently
def test_a_page_with_more_lines_has_its_number_nearer_the_edge(p, want, ok):
    ask = []
    got, left = N.proof(book(longer(p, want)), None, 60, ask=ask)
    found = {x['page']: x['way'] for x in got}
    assert set(found) - {p} == {q for q in SIXTY if q % 5 == 0} - {p}
    assert (p in found) is ok and ((p, 'bottom') in left) is not ok
    assert not ok or not ask and found[p] == 'hidden'


def test_a_number_nearer_the_edge_needs_hidden_numbers_that_count_the_same():
    """Without them, its height alone says nothing: labels and neighbours are not enough."""
    pages = every(lambda q: [foot(q - 4, 48, x=57)], range(5, 61))
    pages[30] = [foot(26, 21, x=57)]
    pages.update({q: [gone(foot(q - 4, 48, x=57))] for q in (5, 45, 60)})
    got, left = N.proof(book(pages), FRONT, 60)
    assert 30 not in {x['page'] for x in got} and left[30, 'bottom'] == 'few' and len(got) == 52


@pytest.mark.parametrize(
    'head',
    [
        '第 {}',
        '海の歴史　第 {}',
        '海の歴史第 {}',
        '「第 {}',
        '{} 章',
        '{} 回',
        '卷 {}',
        '図 {}',
        '제 {}',
        '{} 장',
        '{} 課',
    ],
)
def test_a_cjk_word_for_a_chapter_beside_a_number_confirms_nothing(head):
    pages = every(lambda p: [gone(foot(head.format(p))), top(p)])
    assert N.proof(book(pages), None)[0] == []


NAMED = ['第 {}', '「第 {}', '{} 章', '{} 回', '卷 {}', '제 {}', '{} 장', 'Art. {}', 'Psalm {}', '§ {}']


@pytest.mark.parametrize('head', NAMED)
def test_the_numbers_of_chapters_do_not_make_page_labels_right(head):
    """Page labels are believed when hidden page numbers show them. Three chapters whose numbers happen to be the labels of their pages show nothing."""
    pages = every(lambda p: [foot(p - 4)] if p > 4 else [])
    chapters = {p: [*pages[p], gone(top(head.format(p - 4)))] for p in (5, 30, 55)}
    assert [head.format(p - 4) for p in chapters] == [head.format(n) for n in (1, 26, 51)]
    assert N.proof(book({**pages, **chapters}), FRONT)[0] == [] == N.proof(book(pages), FRONT)[0]


@pytest.mark.parametrize('number', ['{} 頁', '{} 页', '{} ページ', '{} 쪽', '海の歴史 {}', '{}'])
def test_page_numbers_do(number):
    """The same three pages with a page number: the labels are believed, and so are the other pages' numbers."""
    pages = every(lambda p: [foot(p - 4)] if p > 4 else [])
    shown = {p: [gone(foot(number.format(p - 4)))] for p in (5, 30, 55)}
    assert {x['page'] for x in N.proof(book({**pages, **shown}), FRONT)[0]} == set(range(5, 61)) - set(shown)


@pytest.mark.parametrize('head', ['第 {}', '{} 頁', '{} 章'])
def test_full_width_figures_are_no_page_numbers_yet(head):
    """They are not read as numbers at all, so they confirm nothing, as a chapter's or as a page's."""
    wide = str.maketrans('0123456789', '０１２３４５６７８９')
    pages = every(lambda p: [foot(p - 4)] if p > 4 else [])
    shown = {p: [gone(foot(head.format(p - 4).translate(wide)))] for p in (5, 30, 55)}
    assert N.alone('１２') is None and N.proof(book({**pages, **shown}), FRONT)[0] == []


def test_a_chapter_number_beside_the_page_number_of_the_page_changes_nothing():
    """The number of a chapter still takes no page number's place: a second number that counts the same is left for a person."""
    pages = every(lambda p: [third(p, foot(p)), *([gone(top(f'第 {p}'))] if p == 30 else [])])
    got, left = N.proof(book(pages), None)
    assert {x['page'] for x in got} == THIRD - {30} and left[30, 'bottom'] == 'has'


@pytest.mark.parametrize(
    'head',
    ['海の歴史 {}', '{} 海の歴史', '第一章 {}', '{} 章太炎', '제주도 {}', '{} 頁', '{} ページ', '{} 쪽', '{} 页'],
)
def test_a_cjk_running_head_with_its_page_number_still_confirms(head):
    pages = every(lambda p: [third(p, foot(p)) if p % 3 == 0 else gone(foot(head.format(p)))])
    assert {x['page'] for x in N.proof(book(pages), None)[0]} == THIRD


def test_a_cjk_chapter_number_is_no_printed_page_number():
    assert N._at_ends(0, 30, ['top'], ['第', '12']) == [] and N._at_ends(0, 30, ['top'], ['海の歴史', '12']) == [
        ['top', '12']
    ]


def test_a_catalogue_whose_entries_look_like_page_numbers():
    """271r, R1: one entry a page and no page numbers. The numbers that a rule of the AI hides confirm nothing, because the proof is read from the
    PDF as it comes in; had it been read after the rule, 57 entries would have gone with the three that the AI named."""
    entries = every(lambda p: [top(p)])
    assert N.proof(book(entries), None)[0] == []
    after = every(lambda p: [gone(top(p)) if 10 <= p <= 12 else top(p)])
    assert len(N.proof(book(after), None)[0]) == 57


def test_a_number_says_how_it_was_confirmed_and_where_it_stands():
    got, _ = N.proof(book(every(lambda p: [third(p, foot(p))])), None)
    x = got[0]
    assert (x['page'], x['zone'], x['text'], x['way'], x['count']) == (3, 'bottom', '3', 'hidden', ('arabic', 0))
    assert (x['top'], x['bottom'], x['heading']) == (651, 660, False)


def test_a_number_in_a_heading_says_so():
    """The tagger makes headings of many page numbers and the AI undoes most of them: the caller decides on the tag it has in the end."""
    got, _ = N.proof(book(every(lambda p: [third(p, foot(p, tags=HEAD if p == 30 else {'P'}))])), None)
    assert [x['page'] for x in got if x['heading']] == [30]


def test_labels_count_only_when_hidden_page_numbers_show_them():
    pages = every(lambda p: [foot(p - 4)], range(5, 61))
    assert N.proof(book(pages), FRONT)[0] == []
    three = {**pages, **{p: [gone(foot(p - 4))] for p in (5, 30, 55)}}
    got, _ = N.proof(book(three), FRONT)
    assert len(got) == 53 and {x['way'] for x in got} == {'label'}


def test_a_run_that_reaches_no_hidden_page_number_is_left():
    """The third way: a run of page numbers goes on where no number is hidden any more, as far as its own steps reach."""
    pages = every(lambda p: [gone(foot(p)) if p <= 8 else foot(p)])
    assert {x['page'] for x in N.proof(book(pages), None)[0]} == set(range(9, 61))
    broken = {p: ls for p, ls in pages.items() if not 30 <= p < 44}
    got, left = N.proof(book(broken), None)
    assert {x['page'] for x in got} == set(range(9, 30)) and left[50, 'bottom'] == 'run'


@pytest.mark.parametrize(
    'text, value',
    [
        ('12', ('arabic', 12)),
        ('[12]', ('arabic', 12)),
        ('- 12 -', ('arabic', 12)),
        ('xii', ('roman', 12)),
        ('XII', ('roman', 12)),
        ('12.', None),
        ('(12', None),
        ('Xii', None),
        ('12a', None),
        ('', None),
        (None, None),
    ],
)
def test_a_lone_number(text, value):
    assert N.alone(text) == value


@pytest.mark.parametrize(
    'rule, meant',
    [
        ({'label': 'page number', 'band': 'top', 'regex': r'\d{1,3}'}, True),
        ({'label': 'Folio', 'band': 'bottom', 'regex': '[ivxl]+'}, True),
        ({'label': 'chapter number', 'band': 'top', 'regex': r'\d+'}, False),
        ({'label': 'chapter number, not a page number', 'band': 'top', 'regex': r'\d+'}, False),
        ({'label': 'running head', 'band': 'top', 'regex': r'\d+'}, False),
        ({'label': 'page number', 'band': 'top', 'regex': '.*'}, False),
        ({'label': 'page number', 'regex': r'\d+'}, False),
        ({'label': 'page number', 'band': 'top', 'regex': '('}, False),
        ({'label': 'page number', 'band': 'top', 'regex': r'\d{1,3} '}, True),
    ],
)  # read as apply.py reads it: spaces are optional
def test_a_rule_meant_for_page_numbers(rule, meant):
    assert N.page_number_rule(rule) is meant


class Page:
    """The least of a lib/plpages.py page: characters and the visible area."""

    vis = (0, 100, 480, 800)

    def __init__(self, *lines):
        self.chars = [
            {
                'text': c,
                'x0': x + 6 * i,
                'x1': x + 6 * i + 5,
                'top': y,
                'bottom': y + 9,
                'size': 9.0,
                'mcs': None,
                'mcid': m,
                'tag': tag,
            }
            for y, x, text, m, tag in lines
            for i, c in enumerate(text)
        ]


def test_lines_are_read_from_a_page():
    """Hidden and visible lines together, measured from the visible area; the middle of the page and what lies outside it are left out."""
    page = Page(
        (50, 200, '99', 7, 'P'),
        (140, 200, 'Title of Book', None, 'Artifact'),
        (400, 40, 'the text of the page', 1, 'P'),
        (751, 230, '12', 2, 'P'),
    )
    chain = {(5, None, 1): ('P', 'Document'), (5, None, 2): ('LBody', 'LI', 'L', 'Document')}
    got = N.edge_lines(page, 5, lambda *r: chain.get(r))
    assert (got['page'], got['height'], got['rows'], got['table']) == (5, 700, 3, False)
    head, number = got['lines']
    assert (head['i'], head['state'], head['words'], head['top']) == (0, 'hidden', ['Title', 'of', 'Book'], 40)
    assert (number['i'], number['state'], number['text'], number['runs'], number['bottom']) == (
        2,
        'read',
        '12',
        [(None, 2)],
        660,
    )
    assert 'LI' in number['tags']


def test_a_line_that_is_partly_hidden_or_untagged_is_no_candidate():
    half = Page((751, 230, '1', None, 'Artifact'), (751, 236, '2', 2, 'P'))
    assert N.edge_lines(half, 5, lambda *r: ('P',))['lines'][0]['state'] == 'part'
    assert N.edge_lines(Page((751, 230, '12', 2, 'P')), 5, lambda *r: None)['lines'][0]['state'] == 'part'
