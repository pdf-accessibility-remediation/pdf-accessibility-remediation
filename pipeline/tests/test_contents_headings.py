"""#227 (224b H-2, 225r C4-C7): in a book tagged at intake, a paragraph that is a title the contents page names, on the page its entry
points to, becomes a heading when its level is certain. Made-up books and titles, no book content.

    python -m pytest tests/test_contents_headings.py -q
"""

import difflib, json, os, random, re, sys
import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import contents, contentsheads  # noqa: E402
from test_backmatter import book  # noqa: E402
from test_band_whole_lines import report  # noqa: E402
from test_contents_lines import doc, walk  # noqa: E402
from test_hyphens import run  # noqa: E402

FOUR = [
    ('The Harbor Towns', 1),
    ('The Long Winter', 11),
    ('Boats and Nets', 21),
    ('The Stone Road', 31),
]  # printed page 1 is PDF 11
THREE = [(11, 2, 'The Harbor Towns'), (21, 2, 'The Long Winter'), (31, 2, 'Boats and Nets')]


def plan(items, lines, tops=None, head_at=()):
    """({page: level given}, [pages left for their level], the plan). items: (text, number or None, x, contents page); lines: (page,
    level or None, text, what differs)."""

    def item(t, n, x=50, page=5):
        return {
            'page': page,
            'text': t + (f' {n}' if n else ''),
            'number': (1, n) if n else None,
            'unread': False,
            'x': x,
        }

    def line(p, level, t, **more):
        return {'page': p, 'level': level, 'text': t, 'free': level is None, 'at': 100, **more}

    ls = [line(*l[:3], **(l[3] if len(l) > 3 else {})) for l in lines]
    r = contentsheads.plan([item(*i) for i in items], ls, lambda p: (tops or {}).get(p, ''), head_at)
    return {ls[i]['page']: n for i, n in r['made']}, [ls[i]['page'] for i in r['level']], r


def road(text='The Stone Road', items=FOUR, lines=THREE, page=41, **k):
    return plan(items, [*lines, (page, None, text)], **k)[0]


def test_a_title_on_its_page_takes_the_level_of_the_entries_beside_it():
    made, left, r = plan(FOUR, [*THREE, (41, None, 'The Stone Road')])
    assert made == {41: 2} and not left and r['offset'] == 10 and r['already'] == 3
    assert road(lines=[(p, 3, t) for p, _, t in THREE[:1]] + [(p, 2, t) for p, _, t in THREE[1:]]) == {41: 2}
    assert plan(FOUR, [(p, None, t) for p, _, t in THREE] + [(41, None, 'The Stone Road')])[0] == dict.fromkeys(
        (11, 21, 31, 41), 2
    )


@pytest.mark.parametrize(
    'text,ok',
    [
        ('THE STONE ROAD', True),
        ('IV. The Stone Road', True),
        ('Chapter 4 The Stone Road', True),
        ('4 The Stone Road', True),
        ('The Stoue Road', True),
        ('He took The Stone Road', False),
        ('Along The Stone Road', False),
        ('The Stone Road, 1901', False),
        ('The Stone Road to the north', False),
        ('Mill The Stone Road', False),
    ],
)
def test_only_the_title_itself_with_a_number_or_label_before_it(text, ok):
    """225r C6: other words before the title made a body line a heading."""
    assert road(text) == ({41: 2} if ok else {})


def test_digits_must_agree():
    items = FOUR[:3] + [('Survey of the Coast 1902', 31)]
    assert road('Survey of the Coast 1901', items) == {} and road('Survey of the Coast 1902', items) == {41: 2}


def every_pair(text, keys):
    """The rule as it was written first, each line's text against each title: what hits() must find."""
    k = contentsheads.key(text)

    def alike(q):
        if k == q:
            return True
        if len(q) < 8 or abs(len(k) - len(q)) > max(2, len(q) // 10) or re.findall(r'\d+', k) != re.findall(r'\d+', q):
            return False
        return difflib.SequenceMatcher(None, k, q, autojunk=False).ratio() > 0.88

    def labelled(q):
        m = contentsheads.LABEL_KEY.fullmatch(k[: -len(q)]) if len(q) >= 8 and k.endswith(q) else None
        return m and not (m[1] and not contents.ROMAN.match(m[1]))

    return any(alike(q) or labelled(q) for q in keys)


def many_lines():
    """Titles of 3 to 60 letters and lines made from them: the same, misread, cut, lengthened, with every kind of label, or among other words."""
    r = random.Random(7)
    abc = 'aeiourstlnm'
    words = lambda n: ' '.join(''.join(r.choice(abc) for _ in range(r.randint(2, 9))) for _ in range(n))
    titles = [
        words(r.choice((1, 1, 2, 3, 5, 9))) + (f' {r.randint(1900, 1903)}' if r.random() < 0.2 else '')
        for _ in range(40)
    ] + ['Mill', 'The Mill', 'Nets 12']
    labels = [
        'IV. ',
        '4 ',
        '123. ',
        'B. ',
        'Chapter 4 ',
        'Appendix ',
        'Appendix XXXVIII. ',
        'Appendix LXXVIII ',
        'Section 12: ',
        'IIX. ',
        'VVV ',
        '1234 ',
        'Along ',
        'He took ',
    ]
    lines = []
    for t in titles:
        for n in range(1, 8):  # n letters misread, left out or added
            s = list(t)
            for _ in range(n):
                i = r.randrange(len(s))
                s[i : i + 1] = r.choice([[r.choice(abc)], [], [s[i], r.choice(abc)]]) or ['']
            lines.append(''.join(s))
        lines += [
            t,
            t.upper(),
            f'{t}.',
            t + ' to the north',
            t[:-2],
            *(b + t for b in labels),
            *(b + t[:-1] + 'x' for b in labels[:5]),
        ]
    lines += [words(r.randint(1, 12)) for _ in range(300)] + ['', '...']
    r.shuffle(lines)
    return titles, lines


def test_every_line_that_is_a_title_is_found_and_no_other(monkeypatch):
    """Only lines of a fitting length are compared, each prepared once: the same lines in the same order as every line against every title."""
    titles, lines = many_lines()
    items = [
        {'page': 1, 'text': f'{t} {n}', 'number': (1, n), 'unread': False, 'x': 50} for n, t in enumerate(titles, 1)
    ] + [
        {'page': 1, 'text': f'Chapter {n}. {t} {n}', 'number': (1, n), 'unread': False, 'x': 50}
        for n, t in enumerate(titles, 1)
    ]
    ls = [
        {'page': i % 60 + 1, 'level': None if i % 5 else i % 3, 'text': t, 'free': True, 'at': 100}
        for i, t in enumerate(lines)
    ]
    seen, ents, was, find = [], [], contentsheads.key, contentsheads.offset
    monkeypatch.setattr(contentsheads, 'key', lambda t: (seen.append(t), was(t))[1])
    monkeypatch.setattr(contentsheads, 'offset', lambda e, l: (ents.extend(e), find(e, l))[1])
    contentsheads.plan(items, ls, lambda p: '')
    monkeypatch.undo()
    got = [[h['i'] for h in e['hits']] for e in ents]
    assert got == [[i for i, l in enumerate(ls) if l['page'] != 1 and every_pair(l['text'], e['keys'])] for e in ents]
    assert sum(map(len, got)) > 500 and all(h == {**ls[h['i']], 'i': h['i']} for e in ents for h in e['hits'])
    assert len(seen) <= len(ls) + 2 * len(items)  # it was once for each line and entry


def test_the_page_must_be_the_entrys_and_sure():
    assert road(page=42) == {}
    assert road(lines=THREE[:1]) == {}  # two titles agree, not three
    two = [(p + 1, None, t) for p, _, t in THREE] + [(42, None, 'The Stone Road')]
    assert (
        plan(FOUR, THREE + [(41, None, 'The Stone Road')] + two)[2]['offset'] is None
    )  # two distances, as many titles each
    assert plan(FOUR, THREE + [(41, None, 'The Stone Road'), (41, None, 'The Stone Road')])[0] == {}


def test_a_running_head_is_no_title():
    """225r C6: a chapter of two pages has its head on one page only, where the height of the hidden heads tells it."""
    assert road(tops={41: 'The Stone Road', 43: 'The Stone Road 33'}) == {}
    assert road(tops={41: 'The Stone Road'}) == {41: 2} == road(tops={41: 'The Stone Road', 47: 'The Stone Road'})
    assert road(tops={41: 'The Stone Road'}, head_at=[101] * 8) == {}
    assert road(head_at=[60] * 8) == {41: 2} == road(head_at=[101] * 3)


def test_never_a_new_top_level_heading():
    """225r C5: chapter titles tagged H1 give no further H1."""
    made, left, _ = plan(FOUR, [(p, 1, t) for p, _, t in THREE] + [(41, None, 'The Stone Road')])
    assert made == {} and left == [41]


def test_never_a_skipped_level():
    """225r C5: before the added heading, or after it."""
    made, left, _ = plan(
        FOUR, [(p, 3, t) for p, _, t in THREE] + [(35, 1, 'Another Book'), (41, None, 'The Stone Road')]
    )
    assert made == {} and left == [41]
    items = FOUR + [('The Ferry', 33, 70)]
    made, left, _ = plan(
        items,
        [(p, 3, t) for p, _, t in THREE]
        + [(40, 2, 'A Part'), (41, 3, 'The Stone Road'), (42, 4, 'The Pier'), (43, None, 'The Ferry')],
    )
    assert made == {43: 4}
    after = [(35, 3, 'Nets'), (41, None, 'The Stone Road')]
    assert plan(FOUR, THREE + after + [(42, 3, 'The Pier')])[0] == {41: 2} and plan(
        FOUR, THREE + after + [(42, 4, 'The Pier')]
    )[1] == [41]
    assert plan(FOUR, THREE + after[1:] + [(42, 4, 'The Pier')])[0] == {41: 2}  # the book skips a level there already


def test_an_indented_entry_goes_under_its_own():
    items = FOUR + [('The First Mile', 33, 70)]
    assert plan(items, THREE + [(41, None, 'The Stone Road'), (43, None, 'The First Mile')])[0] == {41: 2, 43: 3}
    made, left, _ = plan(
        items, THREE + [(43, None, 'The First Mile')]
    )  # its title wasn't found: no level 3 without its level 2
    assert made == {} and left == [43]


def test_indents_are_compared_within_one_contents_page():
    """225r C5: the second contents page is printed 20 pt further to the right."""
    items = FOUR[:3] + [('The Stone Road', 31, 70, 6), ('The Deep Well', 41, 70, 6)]
    assert plan(items, THREE + [(41, None, 'The Stone Road'), (51, None, 'The Deep Well')])[0] == {41: 2, 51: 2}


NAMES = [
    'The Harbor Towns',
    'The Long Winter',
    'Boats and Nets',
    'The Stone Road',
    'The Deep Well',
    'Salt and Smoke',
    'A Bridge of Rope',
    'The Quiet Orchard',
    'Lanterns at Night',
    'The Last Ferry',
    'Bells of Morning',
    'A Narrow Gate',
    'The Potter and Clay',
    'Winter Barley',
    'The Blue Lantern',
    'Under the Bridge',
    'The Old Garden Wall',
    'Home by Water',
]
NOS = 'I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII'.split()


def lined(rows, tagged=(), w=7.2, column=100, gap=7.2):
    """The levels by place in the contents, and the places left for their level, of a contents page whose numerals are lined up on the right:
    they end at `column`, each letter w wide, and the titles start `gap` after it. rows: (numeral or None, title, where it starts
    when it isn't in line, contents page), each with the next page number; tagged: the places that are H2 already."""
    items, lines = [], []
    for i, (no, t, x, page) in enumerate((*r, *(None, 5)[len(r) - 2 :]) for r in rows):
        label = f'{no}.' if no else ''
        at = column - w * len(label) if x is None else x
        title = column + gap if x is None else x + w * len(label) + gap
        starts = [(at + k * w, c) for k, c in enumerate(label)] + [
            ((title if label else at) + k * w, c) for k, c in enumerate(t.replace(' ', ''))
        ]
        text = f'{label} {t}'.strip()
        items.append(
            {
                'page': page,
                'text': f'{text} {i + 1}',
                'number': (1, i + 1),
                'unread': False,
                'x': at,
                'starts': starts[:20],
            }
        )
        lines.append(
            {'page': i + 11, 'level': 2 if i in tagged else None, 'text': text, 'free': i not in tagged, 'at': 100}
        )
    r = contentsheads.plan(items, lines, lambda p: '')
    assert r['offset'] == 10
    return dict(r['made']), r['level']


@pytest.mark.parametrize(
    'n,tagged', [(18, (0, 1, 2)), (18, tuple(i for i in range(18) if i != 9)), (18, ()), (10, (0, 1, 2)), (10, ())]
)
@pytest.mark.parametrize('w', [5, 7.2])
def test_chapters_with_numerals_lined_up_on_the_right_get_one_level(n, tagged, w):
    """227r F1: "X." starts further in than "XVIII.", which made it a sub-entry of the chapter above it."""
    assert lined(list(zip(NOS[:n], NAMES)), tagged, w) == ({i: 2 for i in range(n) if i not in tagged}, [])


def test_numerals_lined_up_by_eye():
    """227r F1, its typewriter case: neither the numerals nor the titles start in line, but each number is the next one, and the shorter
    ones start further in."""
    rows = [(no, t, 60 - 7.2 * len(no)) for no, t in zip(NOS[:10], NAMES)]
    assert lined(rows, (0, 1, 2), w=4) == (dict.fromkeys(range(3, 10), 2), [])


def test_entries_under_chapters_lined_up_on_the_right_stay_below_them():
    rows = [
        ('I', NAMES[0]),
        (None, NAMES[1], 125),
        ('II', NAMES[2]),
        ('III', NAMES[3]),
        (None, NAMES[4], 125),
        ('IV', NAMES[5]),
        ('V', NAMES[6]),
        (None, NAMES[7], 125),
        ('VI', NAMES[8]),
        ('VII', NAMES[9]),
        ('VIII', NAMES[10]),
    ]
    assert lined(rows) == ({i: 3 if i in (1, 4, 7) else 2 for i in range(11)}, [])
    under = [
        (no, NAMES[i], 50) if no in ('I', 'II') else (no, NAMES[i], 80)
        for i, no in enumerate(['I', 'A', 'B', 'C', 'II', 'A', 'B', 'C'])
    ]  # each chapter's parts start again
    assert lined(under) == ({i: 2 if i in (0, 4) else 3 for i in range(8)}, [])


def test_short_numerals_beside_an_entry_at_the_edge():
    """The first page has "I." to "III." only, further in than "Foreword": the widest numeral of the contents says where their column starts."""
    rows = (
        [(None, 'Foreword', 57)] + list(zip(NOS[:3], NAMES)) + [(no, t, None, 6) for no, t in zip(NOS[3:8], NAMES[3:])]
    )
    assert lined(rows) == (dict.fromkeys(range(9), 2), [])


def test_a_level_that_the_place_does_not_tell_is_left_to_a_person():
    """227r F1: a wrong heading is worse than one that is missing."""
    chapters = list(zip(NOS[:8], NAMES))
    misread = [*chapters[:3], ('1V', NAMES[3], 78.4), *chapters[4:]]  # no numeral, but it starts among them
    assert lined(misread) == ({i: 2 for i in range(8) if i != 3}, [3])
    assert lined([*chapters[:4], ('VL', NAMES[4]), *chapters[5:]]) == (
        dict.fromkeys(range(8), 2),
        [],
    )  # in the numerals' place, and the titles are in line
    last = [*chapters, (None, 'Bibliography', 107.2)]  # in line with the titles: no part of chapter VIII
    assert lined(last) == (dict.fromkeys(range(8), 2), [8])
    assert (
        lined([*chapters[:2], (None, 'The Pier', 107.2), *chapters[2:], (None, 'Bibliography', 107.2)])[0][9] == 3
    )  # chapter II has one there too
    assert lined([*chapters[:2], ('1', 'The Pier', 107.2), *chapters[2:], (None, 'Bibliography', 107.2)])[1] == [
        9
    ]  # only a numbered one


def test_centered_titles_have_no_place_of_their_own():
    """227r F1, the related case: nearly every entry starts somewhere else."""
    rows = [(None, t, x) for t, x in zip(NAMES, (90, 110, 50, 120, 75))]
    assert lined(rows, (0, 1, 2)) == ({}, [3, 4]) and lined(rows, (0, 1, 2, 3))[1] == [4]
    deep = [(None, t, x) for t, x in zip(NAMES, (50, 70, 90, 50, 70, 90, 50))]  # three levels, each with its place
    assert lined(deep) == ({0: 2, 1: 3, 2: 4, 3: 2, 4: 3, 5: 4, 6: 2}, [])


def test_the_contents_pages_own_first_line_is_no_running_head():
    assert road(tops={41: 'The Stone Road', 40: 'The Stone Road 31'}) == {}
    items = [(t, n, 50, 40) for t, n in FOUR]  # the contents stand on the page before
    assert road(items=items, tops={41: 'The Stone Road', 40: 'The Stone Road 31'}) == {41: 2}


def test_numbered_parts_go_under_a_title_without_a_page_number():
    items = FOUR[:3] + [('THE ISLAND', None), ('I. The Stone Road', 31), ('II. The Deep Well', 41)]
    lines = THREE + [(41, None, 'THE ISLAND'), (41, None, 'The Stone Road'), (51, None, 'II. The Deep Well')]
    assert plan(items, lines)[2]['made'] == [(3, 2), (4, 3), (5, 3)]


def test_a_title_without_a_page_number_must_stand_right_above_the_next_one():
    """225r C6: "Population" is a table's title, not the group's."""
    items = FOUR[:3] + [('Population', None), ('The Stone Road', 31)]
    r = plan(items, THREE + [(41, None, 'Population'), (41, None, 'The Stone Road')])[2]
    assert r['made'] == [(3, 2), (4, 2)]
    for lines in ([(35, None, 'Population')], [(41, None, 'Population'), (41, None, 'Towns by the sea')]):
        r = plan(items, THREE + lines + [(41, None, 'The Stone Road')])[2]
        assert [i for i, _ in r['made']] == [3 + len(lines)]
    assert [i for i, _ in plan(items, THREE + [(41, None, 'The Stone Road'), (41, None, 'Population')])[2]['made']] == [
        3
    ]


@pytest.mark.parametrize('title', ['Figure 4 The Stone Road', 'Table 2. The Stone Road', 'Map of the Stone Road'])
def test_a_list_of_figures_or_tables_names_no_heading(title):
    assert road(title, FOUR[:3] + [(title, 31)]) == {}


CHAPTERS = [('The Harbor Towns', 1), ('The Long Winter', 11), ('Boats and Nets', 21)]
TABLES = [('Harvest by Island', 4), ('Boats Built', 14), ('Rain in Winter', 24)]


def lists(*pages):
    """The entries that in_lists() finds. pages: (page, its first line, [the heading tags or entries: a text alone is a heading tag, (text, None) an
    item without a number, (text, number) an entry])."""
    seen, out = {}, []
    for p, top, rows in pages:
        heads, got, seg = [(top, 0)], [], 0
        for r in rows:
            if isinstance(r, str):
                seg += bool(got) and got[-1][0] == seg
                heads.append((r, seg))
                continue
            it = {
                'text': r[0],
                'number': (1, r[1]) if r[1] else None,
                'kind': 'entry' if r[1] else 'heading',
                'unread': False,
            }
            seen[id(it)] = r[0]
            got.append((seg, it))
        out.append((p, heads, got))
    return [seen[i] for i in seen if i in contentsheads.in_lists(out)]


names = [t for t, _ in TABLES]


def test_the_entries_of_a_list_of_tables_are_no_headings():
    """231b: a list of tables whose entries have no "Table 4" before them gave each table's title a heading."""
    assert lists((5, 'Contents', CHAPTERS), (6, 'List of Tables', TABLES)) == names
    assert (
        lists((5, 'Contents', [*CHAPTERS, 'Tables', *TABLES])) == names
    )  # its title is a heading tag on the same page
    assert lists((5, 'Contents', [*CHAPTERS, ('Maps', None), *TABLES])) == [
        'Maps',
        *names,
    ]  # or a line of the contents page: the numbers start again
    assert (
        lists((5, 'Contents', [*CHAPTERS[:2], ('Maps', None), *CHAPTERS[2:]])) == []
    )  # the numbers go on: a part of the book called "Maps"
    assert lists((5, 'Contents', [('Maps', None), *CHAPTERS])) == []


def test_a_list_goes_on_over_its_pages_and_ends_at_the_contents():
    assert lists((5, 'List of Tables', TABLES[:1]), (6, 'x', TABLES[1:])) == names
    assert lists((5, 'List of Tables', TABLES), (6, 'Contents', CHAPTERS)) == names
    assert lists((5, 'List of Tables', TABLES), (6, 'Contents (continued)', CHAPTERS)) == names  # 233r C1
    assert lists((5, 'List of Tables', TABLES), (8, 'x', CHAPTERS)) == names
    assert (
        lists((5, 'Contents', [*CHAPTERS, 'Tables', *TABLES[:1]]), (6, 'Contents', TABLES[1:])) == names
    )  # the same running head over the list


LAST = [('Maps 245', 245), ('Sources', 251), ('Index', 260)]


def test_an_entry_at_the_top_of_a_page_is_read_as_a_lists_title():
    """234r F6: chapters below a first line such as "Maps 245" get no heading: one that is missing, never one that is wrong (named in the manual)."""
    last = [t for t, _ in LAST]
    assert lists((5, 'Contents', CHAPTERS), (6, 'Maps 245', LAST)) == last
    assert lists((5, 'Contents', CHAPTERS), (6, 'Maps 245', [('Maps . . . . 245', 245), *LAST[1:]])) == [
        'Maps . . . . 245',
        *last[1:],
    ]
    assert (
        lists((5, 'Contents', CHAPTERS), (6, 'Maps 245', ['Maps 245', *LAST])) == last
    )  # the entry is a heading tag as well
    assert lists((5, 'Contents', CHAPTERS), (6, 'Maps 245', LAST[:1])) == last[:1]
    assert (
        lists((5, 'Contents', CHAPTERS), (6, 'Maps 245', [*LAST, 'Contents', *CHAPTERS])) == last
    )  # "Contents" with new page numbers ends it
    assert lists((5, 'List of Tables', TABLES), (6, 'Maps 245', LAST)) == [*names, *last]  # a list that goes on


def test_a_title_with_the_pages_own_number_is_still_a_lists_title():
    assert lists((5, 'Contents', CHAPTERS), (6, 'Tables ix', TABLES)) == names
    assert lists((5, 'Contents', CHAPTERS), (6, 'Tables 3', [('Tables 3', 3), *TABLES])) == [
        'Tables 3',
        *names,
    ]  # 3 comes before the last chapter's page
    assert lists((5, 'Contents', CHAPTERS), (6, 'Tables 30', [('Tables 30', 30), *TABLES])) == [
        'Tables 30',
        *names,
    ]  # the numbers start again below it
    assert lists((5, 'Tables 2', [('Tables 2', 2), *TABLES])) == [
        'Tables 2',
        *names,
    ]  # no page before it says which one it is


@pytest.mark.parametrize(
    'later',
    [
        (),
        [('Index of Prices', 50)],
        [('Bibliography', 210), ('Index', 230)],
        [('Notes', 50), ('Rain in Winter', 60)],
        [('Appendix B', 210)],
    ],
)
def test_a_title_whose_number_fits_the_chapters_before_it_is_still_a_lists_title(later):
    """234r F6: "Tables 24" after a chapter on page 21, over tables on later pages, read like the entry "Maps 245", and the tables' titles became
    headings. "Bibliography", "Notes" or "Index" below them says nothing, and doesn't end the list: a table may have that title too."""
    rows = [('Tables 24', 24), ('Harvest by Island', 30), ('Boats Built', 44), *later]
    assert lists((5, 'Contents', CHAPTERS), (6, 'Tables 24', rows)) == [t for t, _ in rows]
    assert lists((5, 'Contents', CHAPTERS), (6, 'Tables 24', ['Tables 24', *rows])) == [t for t, _ in rows]


def test_contents_further_down_a_page_ends_the_list():
    """234r F3: chapters under a "Contents" that stood below a list, on the same page, got no heading."""
    assert lists((5, 'List of Tables', [*TABLES, 'Contents', *CHAPTERS])) == names
    assert (
        lists((5, 'List of Tables', [*TABLES, ('Contents', None), *CHAPTERS])) == names
    )  # a line of the page, not a heading tag
    assert (
        lists(
            (5, 'List of Tables', TABLES[:1]),
            (6, 'x', [*TABLES[1:], 'Contents', *CHAPTERS[:2]]),
            (7, 'x', CHAPTERS[2:]),
        )
        == names
    )
    assert lists((5, 'List of Tables', [*TABLES, 'Contents', *CHAPTERS, 'Maps', *LAST[1:]])) == [
        *names,
        'Sources',
        'Index',
    ]
    assert (
        lists((5, 'List of Tables', TABLES), (6, 'vi', ['Contents', *CHAPTERS])) == names
    )  # the page's own number is its first line


def test_a_running_head_among_the_entries_ends_no_list():
    assert lists((5, 'List of Tables', [*TABLES[:2], 'Contents', *TABLES[2:]])) == names  # the page numbers go on
    assert lists((5, 'List of Tables', [*TABLES[:2], ('Contents', None), *TABLES[2:]])) == [
        'Harvest by Island',
        'Boats Built',
        'Contents',
        'Rain in Winter',
    ]
    assert (
        lists((5, 'List of Tables', [*TABLES[:2], 'Contents']), (6, 'x', TABLES[2:])) == names
    )  # at the foot of the page
    assert lists((5, 'Contents', [*CHAPTERS, 'Tables', 'Contents', *TABLES])) == names  # beside the list's own title
    assert (
        lists((5, 'Contents', [*CHAPTERS, 'Tables', *TABLES[:2]]), (6, 'Contents', ['Contents', ('Rain in Winter', 2)]))
        == names
    )  # at the top of both pages, over a number read wrong


def test_a_running_head_under_the_pages_own_number_ends_no_list():
    """234r F5: "vi" and "Contents" over a list that goes on, its page numbers starting again, let the tables' titles through as headings."""
    begun = (5, 'v', ['Contents', *CHAPTERS, 'Tables', *TABLES[:2]])
    again = [('Rain in Winter', 2), ('Nets by Year', 9)]
    every = [*names, 'Nets by Year']
    assert lists(begun, (6, 'vi', ['Contents', *again])) == every
    assert lists(begun, (6, 'vi', [('Contents', None), *again])) == [
        'Harvest by Island',
        'Boats Built',
        'Contents',
        'Rain in Winter',
        'Nets by Year',
    ]  # a line of the page
    assert lists((5, 'v', [('Contents', None), *begun[2][1:]]), (6, 'vi', ['Contents', *again])) == every
    assert lists((5, 'Contents', begun[2][1:]), (6, 'vi', ['Contents', *again])) == every
    assert (
        lists((5, 'List of Tables', TABLES), (6, 'vi', ['Contents', *CHAPTERS])) == names
    )  # the page before has none: the chapters start here
    assert (
        lists(begun, (6, 'vi', ['Contents', *again, 'Contents', *CHAPTERS])) == every
    )  # one further down the page still ends the list


def test_chapters_below_a_list_without_a_title_stay_in_it():
    """234r F3: nothing on the page says where the list ends, so its later entries get no heading (named in the manual)."""
    assert lists((5, 'List of Tables', [*TABLES, *CHAPTERS])) == [*names, *(t for t, _ in CHAPTERS)]


@pytest.mark.parametrize(
    'title,ok',
    [
        *(
            (t, True)
            for t in (
                'List of Tables',
                'TABLES',
                'ix List of Figures',
                'Maps and Figures',
                'Tables, Figures, and Maps',
                'List of Illustrations (continued)',
                'Figures cont’d. xi',
                'Tables:',
            )
        ),
        *(
            (t, False)
            for t in (
                'Table Manners',
                'Maps of the Coast',
                'The Tables',
                'Charting the Coast',
                'Table of Contents',
                'Contents',
            )
        ),
    ],
)
def test_what_a_lists_title_is(title, ok):
    assert bool(contentsheads.LIST_TITLE.match(title)) == ok


@pytest.mark.parametrize(
    'title,ok',
    [
        ('Contents', True),
        ('vi CONTENTS', True),
        ('Table of Contents', True),
        ('Contents (continued)', True),
        ('Contents, cont. vii', False),
        ('Contents cont. vii', True),
        ('Contents of the Boat', False),
    ],
)
def test_what_a_contents_title_is(title, ok):
    assert bool(contentsheads.CONTENTS_TITLE.match(title)) == ok


@pytest.mark.parametrize(
    'text,ok',
    [
        *(
            (t, True)
            for t in (
                'Table 4. The Stone Road',
                'Fig. 4.2a The Stone Road',
                'Table C-3',
                'Table A-1. The Stone Road',
                'Table A1 The Stone Road',
                'Table A.2 The Stone Road',
                'Table I',
                'Table II The Stone Road',
                'Table XC',
                'TABLE XIV THE STONE ROAD',
                'Table iv. The Stone Road',
                'Map A. The Stone Road',
            )
        ),
        *(
            (t, False)
            for t in (
                'Map A Route',
                'Map I Drew',
                'Tables and Chairs',
                'Chart a Course',
                'CHARTS CIVIL AND NAVAL',
                'TABLES ILL SET',
                'MAP IC',
                'Table Manners',
                'The Table 4',
                'Tablets 4',
                'Map ii the coast',
            )
        ),
    ],
)
def test_what_a_numbered_caption_is(text, ok):
    """233r C1: a letter joined to a number and a capital Roman numeral too, but not a letter with a word after it."""
    assert bool(contentsheads.CAPTIONED.match(text)) == ok


def test_a_numbered_caption_never_becomes_a_heading():
    """The contents has "Tahle 4": a misread word that the list's own check can't know."""
    items = FOUR[:3] + [('Tahle 4 The Stone Road', 31)]
    assert road('Table 4 The Stone Road', items) == {} and road('Tahle 4 The Stone Road', items) == {41: 2}
    assert plan(items, THREE + [(41, 3, 'Table 4 The Stone Road')])[2]['already'] == 4  # one that is a heading stays


def test_a_line_that_may_not_change_or_has_its_heading_already():
    assert plan(FOUR, THREE + [(41, None, 'The Stone Road', {'free': False})])[0] == {}
    made, _, r = plan(FOUR, THREE + [(41, 2, '4. The Stone Road'), (41, None, 'The Stone Road')])
    assert made == {} and r['already'] == 4


# ------------------------------------------------------------------ apply.py on a made-up book
WORDS = [
    ('The Harbor Towns', 1),
    ('The Long Winter', 2),
    ('Boats and Nets', 3),
    ('The Stone Road', 4),
    ('The Deep Well', 5),
]
TOC = {'sections': {'toc_pages': [2]}}


def case(tmp_path, wo=None, ai=None, role='intake', heads=('H2', 'H2', 'H2', 'P', 'P'), wrap=None, mod=None, env=None):
    """(the headings of the result, the log, the open result). The book: its title, a contents page, and five chapters from PDF 3 on.
    wrap: (chapter, tags around its title, outermost first). wo and ai: called with {title: its object}."""
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'workorder.json'
    blocks = [
        {'S': 'H1', 'text': 'The Island Book', 'page': 1},
        {'S': 'P', 'lines': [f'{t} {n}' for t, n in WORDS], 'page': 2},
    ]
    groups = {}
    for i, ((t, n), S) in enumerate(zip(WORDS, heads)):
        b = {'S': S, 'text': t, 'page': n + 2}
        if wrap and wrap[0] == i:
            for j, g in enumerate(wrap[1]):
                groups[j] = {'S': g, **({'in': j - 1} if j else {})}
            b['in'] = len(wrap[1]) - 1
        blocks += [b, {'S': 'P', 'text': f'Body text of chapter {n} goes on for a line.', 'page': n + 2}]
    book(src, 7, blocks, groups)
    if mod:
        with pikepdf.open(src, allow_overwriting_input=True) as pdf:
            mod(pdf)
            pdf.save(src)
    with pikepdf.open(src) as pdf:
        ps = [e for e in walk(doc(pdf)) if e.S not in ('/Document', '/Div', '/L', '/LI', '/BlockQuote')]
        at = {
            t: f'{e.objgen[0]} {e.objgen[1]}'
            for t, e in zip([b['text'] if 'text' in b else 'contents' for b in blocks], ps)
        }
        at['around'] = next((f'{e.objgen[0]} {e.objgen[1]}' for e in walk(doc(pdf)) if e.S == '/L'), None)

    def order(f):
        return {**TOC, **(f(at) if f else {})}

    w.write_text(json.dumps({**order(wo), **({'reviewed_by': 'Kim'} if ai is not None else {})}))
    if ai:
        (tmp_path / 'workorder.ai.json').write_text(json.dumps(order(ai)))
    args = [f'--role={role}'] if role else []
    run('apply.py', src, w, out, *args, env=env)
    run('verify.py', src, out, *args)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert (
        not log['failed']
        and ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and not ver['index'].get('dangling')
    )
    return ver['headings']['counts'], log, pikepdf.open(out)


def made(log):
    return {x['text']: x['to'] for x in (log.get('contents_heads') or {}).get('made') or []}


def test_the_headings_are_written_and_the_bookmarks_follow(tmp_path):
    n, log, pdf = case(tmp_path)
    assert made(log) == {'The Stone Road': 'H2', 'The Deep Well': 'H2'} and n['H1'] == 1 and n['H2'] == 5
    with pdf, pdf.open_outline() as o:
        (top,) = o.root
        assert [str(c.title) for c in top.children] == [t for t, _ in WORDS]
    assert log['applied']['heading: a title that the contents page names'] == 2


def test_headings_with_a_joined_label_still_stand_for_their_entries(tmp_path):
    """The contents page says "Harbor", the heading "Chapter One Harbor": the paragraphs beside it get its level all the same."""
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'workorder.json'
    words = [('Harbor', 'One'), ('Lantern', 'Two'), ('Copper', 'Three'), ('Garden', ''), ('The Deep Well', '')]
    blocks = [
        {'S': 'H1', 'text': 'The Island Book', 'page': 1},
        {'S': 'P', 'lines': [f'{t} {n}' for n, (t, _) in enumerate(words, 1)], 'page': 2},
    ]
    for page, (t, no) in enumerate(words, 3):
        blocks += [
            *([{'S': 'P', 'text': f'Chapter {no}', 'page': page}] if no else []),
            {'S': 'H2' if no else 'P', 'text': t, 'page': page},
            {'S': 'P', 'text': 'Body text of a chapter goes on for a line.', 'page': page},
        ]
    book(src, 7, blocks)
    w.write_text(json.dumps(TOC))
    run('apply.py', src, w, out, '--role=intake')
    log = json.load(open(out + '.log.json'))
    assert [row['into'] for row in log['joined']] == ['Harbor', 'Lantern', 'Copper'] and not log['failed']
    assert made(log) == {'Garden': 'H2', 'The Deep Well': 'H2'}


@pytest.mark.parametrize('own_page', [True, False])
def test_a_list_of_tables_through_the_whole_step(tmp_path, own_page):
    """231b: the tables' titles stay paragraphs, with the list on a page of its own or below the chapters. The chapters still get their headings."""
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'workorder.json'
    at = 3 if own_page else 2
    tables = [('Harvest by Island', 1), ('Boats Built', 2), ('Rain in Winter', 3), ('Fish Sold', 5)]
    blocks = [
        {'S': 'H1', 'text': 'The Island Book', 'page': 1},
        {'S': 'P', 'lines': [f'{t} {n}' for t, n in WORDS], 'page': 2},
        {'S': 'H2', 'text': 'List of Tables', 'page': at},
        {'S': 'P', 'lines': [f'{t} {n}' for t, n in tables], 'page': at},
    ]
    for i, (t, n) in enumerate(WORDS):
        blocks += [
            {'S': 'H2' if i < 3 else 'P', 'text': t, 'page': n + 3},
            {'S': 'P', 'text': 'Body text goes on for a line.', 'page': n + 3},
            *({'S': 'P', 'text': x, 'page': n + 3} for x, m in tables if m == n),
            {'S': 'P', 'text': 'And one more line of it.', 'page': n + 3},
        ]
    book(src, 9, blocks)
    w.write_text(json.dumps({'sections': {'toc_pages': [2, 3] if own_page else [2]}}))
    run('apply.py', src, w, out, '--role=intake')
    log = json.load(open(out + '.log.json'))
    assert (
        not log['failed']
        and sum(b['entries'] for b in log['contents']['built']) == 9
        and made(log) == {'The Stone Road': 'H2', 'The Deep Well': 'H2'}
    )


def test_right_aligned_numerals_through_the_whole_step(tmp_path):
    """227r F1: where each title starts comes from the contents page as it is read. Helvetica's widths, 10 pt type. The contents leave out
    chapters IX and XI, so that only its title's place says that X belongs with VIII and XII."""
    wide = {'I': 2.78, 'V': 6.67, 'X': 6.67}
    size = lambda no: sum(wide[c] for c in no)
    chapters = [(no, t) for no, t in zip(NOS, NAMES) if no not in ('IX', 'XI')]
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'workorder.json'
    blocks = [
        {'S': 'H1', 'text': 'The Island Book', 'page': 1},
        {
            'S': 'P',
            'lines': [(40 + size('XVIII') - size(no), f'{no}. {t} {i + 1}') for i, (no, t) in enumerate(chapters)],
            'page': 2,
        },
    ]
    for i, (no, t) in enumerate(chapters):
        blocks += [
            {'S': 'H2' if i < 3 else 'P', 'text': f'{no}. {t}', 'page': i + 3},
            {'S': 'P', 'text': 'Body text goes on for a line.', 'page': i + 3},
        ]
    book(src, 20, blocks)
    w.write_text(json.dumps(TOC))
    run('apply.py', src, w, out, '--role=intake')
    log = json.load(open(out + '.log.json'))
    assert (
        not log['failed']
        and log['contents_heads']['level'] == []
        and [x['to'] for x in log['contents_heads']['made']] == ['H2'] * 13
    )


def test_a_files_own_bookmarks_stay(tmp_path):
    def mark(pdf):
        with pdf.open_outline() as o:
            o.root.append(pikepdf.OutlineItem('Start', 0))

    _, log, pdf = case(tmp_path, mod=mark)
    with pdf, pdf.open_outline() as o:
        assert [str(x.title) for x in o.root] == ['Start'] and len(made(log)) == 2


def test_a_publishers_tags_and_the_switch(tmp_path):
    for i, kw in enumerate((dict(role=None), dict(env={'APPLY_CONTENTS_HEADS': 'off'}))):
        d = tmp_path / str(i)
        d.mkdir()
        n, log, pdf = case(d, **kw)
        pdf.close()
        assert n['H2'] == 3 and 'contents_heads' not in log


def test_what_the_ai_or_a_person_decided_stands(tmp_path):
    """225r C4."""

    def road(S):
        return lambda at: {'retype': [{'obj': at['The Stone Road'], 'type': S}]}

    for i, (kw, want) in enumerate(
        (
            (dict(wo=road('P')), {'The Deep Well'}),  # the AI said paragraph
            (dict(wo=None, ai=road('H2')), {'The Deep Well'}),  # the AI said heading, a person turned it down
            (dict(wo=road('P'), ai=lambda at: {}), {'The Deep Well'}),  # a person's own change
            (dict(ai=()), set()),  # reviewed, and the AI's order isn't there
            (dict(heads=('H2', 'H2', 'H2', 'Lead', 'P'), wo=lambda at: {'rolemap': {'Lead': 'P'}}), {'The Deep Well'}),
        )
    ):  # by its style
        d = tmp_path / str(i)
        d.mkdir()
        _, log, pdf = case(d, **kw)
        pdf.close()
        assert set(made(log)) == want, i


@pytest.mark.parametrize(
    'around,wo,becomes',
    [
        (['Div'], None, True),
        (['BlockQuote'], None, False),
        (['L', 'LI'], None, False),
        (['L', 'LI'], lambda at: {'flatten': [{'obj': at['around'], 'why': 'one item'}]}, True),
    ],
)
def test_a_paragraph_inside_something_else_stays(tmp_path, around, wo, becomes):
    """A list the work order took apart was judged to be no list; that says nothing on what its line is."""
    _, log, pdf = case(tmp_path, wrap=(3, around), wo=wo)
    pdf.close()
    assert ('The Stone Road' in made(log)) == becomes


def test_a_title_with_spoken_text_of_its_own_stays(tmp_path):
    def speak(pdf):
        next(e for e in walk(doc(pdf)) if e.S == '/P' and e.Pg.objgen == pdf.pages[5].obj.objgen)['/ActualText'] = (
            pikepdf.String('The Stone Road')
        )

    _, log, pdf = case(tmp_path, mod=speak)
    pdf.close()
    assert set(made(log)) == {'The Deep Well'}


def test_the_report_asks_a_person_to_check(tmp_path):
    """225r C7: added by the executor, never said to be approved."""
    heads = {
        'made': [{'page': 1, 'text': 'The Stone Road', 'to': 'H2'}],
        'already': 3,
        'level': [{'page': 2, 'text': 'The Deep Well'}],
        'offset': 10,
    }
    md, rec = report(tmp_path, [], {'contents_heads': heads})
    part = md[md.index('Headings Added from the Contents Page (1)') :].split('\n### ')[0]
    assert (
        '- PDF 1: "The Stone Road" is now H2' in part
        and '- PDF 2: "The Deep Well"' in part
        and rec['apply']['contents_heads'] == heads
    )
    assert 'for a person to check' in part and 'approved' not in part.lower()
    none = tmp_path / 'none'
    none.mkdir()
    md, _ = report(none, [], {'contents_heads': {'made': [], 'already': 3, 'level': [], 'offset': 10}})
    assert 'from the Contents Page' not in md
