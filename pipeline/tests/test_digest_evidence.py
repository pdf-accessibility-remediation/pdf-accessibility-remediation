"""#227: the evidence the digest adds for the AI and for a person: printed tables and running heads on scans (lib/scantables.py, lib/runheads.py), what
a long list leaves out (lib/digestcover.py), whole captions (lib/captions.py). Synthetic words only: no book text, no PDF."""

import pytest
from lib import captions, digestcover, runheads, scantables as st

W, H = 400.0, 600.0


def line(y, *cells, h=8):
    """Words of one printed line: each cell (x, text), about 4 points a letter."""
    out = []
    for x, text in cells:
        for word in text.split():
            out.append([x, y, x + 4 * len(word), y + h, word, set()])
            x += 4 * len(word) + 3
    return out


def prose(y, n, step=11):
    return [
        w
        for i in range(n)
        for w in line(y + i * step, (40, 'the people of the valley moved their houses to the hill after the flood'))
    ]


ROWS = [
    ('Hana', '120', '14', '3.2'),
    ('Kula', '98', '11', '2.9'),
    ('Lahaina', '240', '31', '4.0'),
    ('Paia', '77', '8', '1.6'),
    ('Wailuku', '310', '42', '4.4'),
    ('Total', '845', '106', '3.2'),
]


def table(y, rows=ROWS, caption=None, head=True):
    out = line(y - 30, (40, caption)) if caption else []
    if head:
        out += line(y - 13, (40, 'Town'), (160, 'Houses'), (230, 'Wells'), (300, 'Share'))
    return out + [w for i, r in enumerate(rows) for w in line(y + i * 12, *zip((40, 160, 230, 300), r))]


kinds = lambda words: [r['kind'] for r in st.find(words, W, H)]


# ---- tables on a scan
@pytest.mark.parametrize('caption', ['Table 3. Houses and Wells', None])
def test_a_table_is_found_with_and_without_a_title(caption):
    (r,) = st.find(prose(30, 6) + table(160, caption=caption), W, H)
    assert (
        r['kind'] == 'table'
        and len(r['cols']) == 4
        and r['caption'] == caption
        and 'columns of numbers' in ' '.join(r['why'])
    )


def test_a_page_that_is_nearly_all_grid_keeps_its_columns():
    """The narrow gaps between its columns are most of its gaps, so they aren't taken for wide word gaps. Short areas stay as the wide limit reads them."""
    syl = [
        (a, *(c + a for c in 'bdgklm'))
        for a in ('ana', 'ena', 'ina', 'ona', 'una', 'awa', 'ewa', 'iwa', 'owa', 'uwa', 'aha', 'eha')
    ]
    xs = [40 + 32 * k for k in range(7)]
    grid = lambda rows: [
        w
        for i, r in enumerate(rows)
        for w in line(60 + 14 * i, *((x + 2 * (i * k % 3), t) for k, (x, t) in enumerate(zip(xs, r))))
    ]
    (r,) = [r for r in st.find(grid(syl), W, H) if r['kind'] in ('table', 'unclear')]
    assert (r['rows'], len(r['cols'])) == (12, 7) and r['grid'][1][:3] == ['ena', 'bena', 'dena']
    assert [x for x in kinds(grid(syl[:8])) if x in ('table', 'unclear')] == []
    assert kinds(table(160)) == ['table']  # an ordinary table on a page of few words reads as before


def test_what_is_not_a_table():
    contents = line(40, (40, 'Contents')) + [
        w
        for i in range(8)
        for w in line(70 + i * 14, (40, f'Chapter about the {"abcdefgh"[i]} valley people'), (330, str(5 + 11 * i)))
    ]
    columns = [
        w
        for i in range(20)
        for w in line(60 + i * 11, (30, 'men went up the hill to'), (215, 'and then they came down'))
    ]
    for page in (prose(40, 30), contents, columns):
        assert 'table' not in kinds(page)


def test_contents_numbered_examples_and_keys_are_no_tables():
    two = [
        ('Preface', '5', 'The River', '31'),
        ('The Hill', '9', 'The Shore', '40'),
        ('The Well', '14', 'The Road', '52'),
        ('The House', '20', 'The Field', '61'),
        ('The Tree', '26', 'Notes', '70'),
    ]
    assert 'table' in kinds(table(90, two, head=False)) and 'table' not in kinds(
        line(40, (40, 'CONTENTS')) + table(90, two, head=False)
    )
    steps = [('(12)', '93', 'wash clothes')] + [('', str(94 + i), 'wash') for i in range(6)]
    grid = lambda rows: [
        w for i, r in enumerate(rows) for w in line(160 + i * 12, *((x, t) for x, t in zip((40, 160, 300), r) if t))
    ]
    assert 'table' not in kinds(prose(30, 6) + grid(steps))
    key = [
        x
        for i, n in enumerate(('Alpha', 'Beta', 'Gamma', 'Delta'))
        for x in ((f'{i + 1}.', 'leaves long', n), ('', '', f'p. {160 + i}'))
    ]
    assert 'table' not in kinds(prose(30, 6) + grid(key))
    pages = [('Item', 'Count', 'Place')] + [
        (n, str(12 + i), f'p. {160 + i}') for i, n in enumerate(('Boats', 'Nets', 'Mats', 'Bowls', 'Poles', 'Ropes'))
    ]
    assert 'table' in kinds(prose(30, 6) + grid(pages))  # a column of page numbers is still a table's
    cited = [('Place', 'Yield', 'Source')] + [
        x
        for i, n in enumerate(('Hana', 'Kula', 'Paia', 'Puna'))
        for x in ((n, str(12 + i), 'the well book,'), ('', '', f'p. {70 + i}'))
    ]
    assert 'key' not in kinds(prose(30, 6) + grid(cited))  # a source that goes on to a second line; no step numbers


def test_a_sentence_that_wraps_onto_a_table_number_is_no_title():
    def page(gap, before='the wells of the hill and of the shore are counted in'):
        rows = [w for i in range(5) for w in line(70 + 11 * i, (40, 'men of the valley'), (200, 'went up the hill'))]
        return (
            line(20, (40, 'the people of the valley moved to the hill'))
            + line(31, (40, before))
            + line(31 + gap, (40, 'Table 9.'))
            + [[*w[:1], w[1] + gap - 11, w[2], w[3] + gap - 11, *w[4:]] for w in rows]
            + prose(160, 10)
        )

    listed = lambda p: [r['caption'] for r in st.find(p, W, H) if r['kind'] in ('table', 'unclear')]
    note = (
        lambda t: line(60, (40, 'book'), (80, '2,'), (240, t))
        + [w for i in range(5) for w in line(82 + 11 * i, (215, 'Wells dug'), (330, str(310 + i)))]
        + prose(160, 10)
    )
    assert listed(note('table 7.')) == [] and listed(note('Table 7.')) == [
        'Table 7.'
    ]  # a note that cites a table of another book
    assert (
        listed(page(11)) == []
        and listed(page(30)) == ['Table 9.']
        and listed(page(11, 'the wells of the hill and of the shore are counted.')) == ['Table 9.']
    )


def test_a_title_over_too_few_rows_is_listed_as_unclear():
    (r,) = st.find(prose(30, 6) + table(160, ROWS[:2], caption='Table 4. Wells') + prose(300, 10), W, H)
    assert r['kind'] == 'unclear' and r['caption'] == 'Table 4. Wells' and 'too few or uneven rows to read' in r['why']
    assert (
        st.find(prose(30, 6) + line(140, (40, 'Table 4. Wells')) + prose(160, 20), W, H) == []
    )  # nothing under it stands in columns
    left = lambda y, *cells: line(y, *cells, (215, 'and then they came down the hill'))  # beside a column of prose
    two = [
        w
        for q in (
            [left(40 + 11 * i, (30, 'men went up the hill to')) for i in range(6)]
            + [left(110, (70, 'Table 1'))]
            + [left(130 + 11 * i, (30, 'Wells dug'), (150, str(310 + i))) for i in range(3)]
        )
        for w in q
    ]
    assert [(r['kind'], r['caption'], r['rows']) for r in st.find(two, W, H) if r['kind'] in ('table', 'unclear')] == [
        ('unclear', 'Table 1', 3)
    ]
    long = lambda y, *cells: line(
        y, *cells, (215, 'and then they came down the hill to look for the well again')
    )  # prose beside a row isn't the table's note
    two = [
        w
        for q in (
            [long(40 + 11 * i, (30, 'men went up the hill to')) for i in range(6)]
            + [long(110, (70, 'Table 1'))]
            + [long(130 + 11 * i, (30, 'Wells dug'), (150, str(310 + i))) for i in range(3)]
        )
        for w in q
    ]
    assert [(r['kind'], r['caption'], r['rows']) for r in st.find(two, W, H) if r['kind'] in ('table', 'unclear')] == [
        ('unclear', 'Table 1', 3)
    ]
    side = [w for i in range(30) for w in line(40 + 11 * i, (30, 'men went up the hill to'))] + [
        w
        for q in (
            [line(84, (215, 'Table 2: Wells'))]
            + [line(117 + 11 * i, (215, 'Wells dug'), (330, str(310 + i))) for i in range(3)]
        )
        for w in q
    ]
    assert 'Table 2: Wells' in [
        r['caption'] for r in st.find(side, W, H) if r['kind'] in ('table', 'unclear')
    ]  # a full title that opens the right-hand column
    listed = line(40, (40, 'Tables')) + [
        w for i in range(6) for w in line(70 + 14 * i, (40, f'Table {i + 1}. Wells of the hill'), (330, str(9 + 4 * i)))
    ]
    assert [x for x in kinds(listed) if x in ('table', 'unclear')] == []


def test_the_printed_contents_are_found_however_they_open():
    entries = ['The Hill 5', 'The Well 14', 'PART II', 'The River 31', 'The Shore 40', 'The Road 52', 'Notes 70']
    prose_ = ['men went up the hill to look for', 'the well that had been dug in 1890', 'and they came down again'] * 3
    pages = {6: entries, 7: entries, 8: prose_, 60: entries}
    of = lambda first: digestcover.contents(first, lambda p: pages.get(p, prose_))
    for opening in (
        'Contents',
        'CONTENTS',
        'Table of Contents',
        'viii Contents',
        'CONTENTS ix',
        '• CONTENTS',
        'Contents The Hill 5',
    ):
        assert of({5: 'Preface', 6: opening, 7: 'The Field 80', 8: 'Preface', 9: 'men went'}) == [6, 7], opening
    assert (
        of(
            {
                6: 'The contents of the box',
                7: 'Contents of the Box 4',
                8: 'What is the content and purpose',
                60: 'Contents The Hill 5',
            }
        )
        == []
    )
    assert of({60: 'Contents'}) == [60]  # the bare word counts anywhere, as before


def test_prose_about_a_table_is_no_title():
    title = lambda t: st.is_title([{'w': line(10, (40, t))}], 0)
    assert (
        title('Table 3. Houses')
        and title('Table 27.—NUMBER OF WELLS')
        and title('Table IV Wells')
        and not title('Table 3 shows the wells')
        and not title('Table 3, and the next')
        and not title('Table 2; the wells')
        and not title('(Table 1); dug in Hana')
        and not title('Table 1), and wells')
        and not title('Table 54 compares the wells')
    )


def test_continuations_are_only_likely():
    p1 = st.find(prose(30, 25) + table(380, caption='Table 3. Houses'), W, H)
    p2 = st.find(table(70), W, H)
    p4 = st.find(table(70), W, H)
    p3 = st.find(table(90, caption='Table 4. Wells'), W, H)
    out = st.book([(10, '2', p1, H), (11, '3', p2, H), (12, '4', p3, H), (20, '12', p4, H)])
    assert [x.get('continues') for x in out] == [
        None,
        {'page': 10, 'why': 'the same columns, no title of its own'},
        None,
        None,
    ]
    again = st.find(table(90, caption='Table 3 (continued)'), W, H)
    assert st.book([(10, '2', p1, H), (11, '3', again, H)])[1]['continues'] == {
        'page': 10,
        'why': 'the same table number',
    }


def test_a_continued_line_of_its_own_above_the_column_names_is_the_reason():
    """08a, section 4: the auto-tagger hid "(continued)" and the column names as a page header, so the list gave only the columns as the reason."""
    p1 = st.find(prose(30, 25) + table(380, caption='Table 3. Houses'), W, H)
    chars = lambda text, y, x=60, **kw: [
        {'text': c, 'x0': x + 5 * i, 'x1': x + 5 * i + 5, 'top': y, 'bottom': y + 10, **kw} for i, c in enumerate(text)
    ]
    body = [c for w in table(70, head=False) for c in chars(w[4], w[1], w[0])]

    def why(*above):
        p2 = st.says_continued(st.find(table(70, head=False), W, H), [c for x in above for c in x] + body)
        return st.book([(10, '2', p1, H), (11, '3', p2, H)])[1]['continues']['why']

    names = chars('Place Wells Depth', 57, tag='Artifact')
    plain = 'the same columns, no title of its own'
    for said in ('(continued)', '( continued)', 'Ccontinued)', "(cont'd)", '(Continued)'):
        assert why(chars(said, 44, tag='Artifact'), names) == 'the page says continued', said
    assert why(chars('(continued)', 57)) == 'the page says continued'
    assert (
        why() == plain
        and why(names) == plain
        and why(chars('The work was continued', 44), names) == plain
        and why(chars('Discontinued', 44), names) == plain
    )
    assert (
        why(chars('(continued)', 5), chars('One line', 18), chars('Another line', 31), names) == plain
    )  # it belongs to something else
    p2 = st.says_continued(
        st.find(table(70), W, H), chars('(continued)', 44) + body
    )  # the line alone adds no entry: only the words change
    assert 'continues' not in st.book([(20, '12', p2, H)])[0] and st.says_continued([], []) == []


# ---- running heads on a scan
def book_tops(tops):
    """tops: {page: (words of the top line, height, y)}"""
    pages = {p: (line(y, (40, t), h=h) + prose(90, 20), H) for p, (t, h, y) in tops.items()}
    return runheads.without_numbers(runheads.top_lines(pages))


def marks(tops, *pages):
    return runheads.mark([{'obj': f'{p} 0', 'page': p, 'text': tops[p][0]} for p in (pages or tops)], book_tops(tops))


def chapter(first, n, title, start=30):
    return {first + i: (f'{title} {first + i - start}' if i else title, 8, 30) for i in range(n)}


def test_running_heads_are_marked_and_the_first_one_is_unclear():
    m = marks(chapter(40, 8, 'The Valley People'))
    assert m['40 0'] == 'unclear' and {m[f'{p} 0'] for p in range(41, 48)} == {'likely'}


def test_an_opening_title_stays_a_heading():
    tops = chapter(40, 8, 'The Valley People')
    assert '40 0' not in marks({**tops, 40: ('The Valley People', 13, 30)}) and '40 0' not in marks(
        {**tops, 40: ('The Valley People', 8, 75)}
    )  # larger; lower


def test_numbers_that_belong_to_the_text_stay():
    tops = {
        40 + i: (f'Chapter {i + 1}', 8, 30) for i in range(10)
    }  # one chapter label a page: not page numbers, not repeats
    assert marks(tops) == {} and book_tops(tops)[43]['key'] == 'chapter 4'
    same = {40 + i: ('Part II', 8, 30) for i in range(6)}
    assert marks(same) == {}  # a label alone is never marked
    both = {40 + i: (f'Chapter 7 Wells {10 + i}', 8, 30) for i in range(6)}
    assert book_tops(both)[43]['text'] == 'Chapter 7 Wells' and marks(both)['43 0'] == 'likely'
    roman = {10 + i: (f'Preface {n}', 8, 30) for i, n in enumerate(('viii', 'ix', 'x', 'xi', 'xii'))}
    assert {t['key'] for t in book_tops(roman).values()} == {'preface'}


def test_repeats_far_apart_and_large_titles_are_headings():
    assert marks({p: ('Notes', 8, 30) for p in (40, 70, 100, 130)}) == {}
    assert marks({p: ('The Well', 14, 30) for p in (1, 3, 5, 7)}) == {}  # a half title and a title page
    assert set(marks({p: ('Notes', 8, 30) for p in range(40, 48)}).values()) == {
        'unclear'
    }  # words that name a section, no page number beside them


def test_heads_lists_whole_lines_and_ocr_slips_join():
    tops = {**chapter(40, 6, 'The Valley People'), 43: ('The Vallcy People 13', 8, 30)}
    assert runheads.heads(book_tops(tops)) == [{'text': 'The Valley People', 'count': 6, 'pages': [40, 45]}]
    assert not runheads.same(
        'the va1ley people', 'the valley people'
    )  # a digit read into a word: left unmarked, the safe side
    assert not runheads.same('chapter 7 wells', 'chapter 8 wells')


def test_letter_spaced_capitals_are_the_same_head():
    """OCR splits the letters on some pages and not on others, and the heading's text and the page's words may be split differently."""
    spaced = lambda t: ' '.join(t.replace(' ', ''))
    tops = {40 + i: (f'{spaced("THE OLD TOWN") if i % 2 else "THE OLD TOWN"} {10 + i}', 8, 30) for i in range(8)}
    assert {v for k, v in marks(tops).items() if k != '40 0'} == {'likely'} and len(marks(tops)) == 8
    m = lambda text, page=43: runheads.mark([{'obj': '1 0', 'page': page, 'text': text}], book_tops(tops)).get('1 0')
    assert [
        m(t)
        for t in ('THE OLD TOWN', spaced('THE OLD TOWN'), 'THE OLD TOWN 13', 'THE OLD TOWNS', 'Boats of the Old Town')
    ] == ['likely'] * 3 + [None] * 2
    assert '43 0' not in marks({**tops, 43: (spaced('THE OLD TOWN'), 13, 30)})  # printed larger: the title
    lessons = {40 + i: (f'{spaced("LESSON")} {i + 1} {spaced("BOATS")}', 8, 30) for i in range(8)}
    assert marks(lessons) == {}  # another number: another line
    assert not runheads.same('l e s s o n 7 boats', 'lesson 8 boats') and runheads.same(
        'l e s s o n 7 boats', 'lesson 7 boats'
    )
    label = {
        40 + i: (f'{spaced("CHAPTER")} 7', 8, 30) for i in range(6)
    }  # a label alone, however its letters are split
    assert runheads.mark([{'obj': '1 0', 'page': 43, 'text': 'CHAPTER 7'}], book_tops(label)) == {}
    notes = {p: (spaced('NOTES'), 8, 30) for p in range(40, 48)}
    assert runheads.mark([{'obj': '1 0', 'page': 44, 'text': 'NOTES'}], book_tops(notes)) == {'1 0': 'unclear'}


# ---- what a long list leaves out
def test_a_list_within_its_limit_is_untouched():
    items = [{'page': p} for p in range(1, 201)]
    assert digestcover.cover(items, 200) == items and digestcover.note(items, digestcover.cover(items, 200)) is None


@pytest.mark.parametrize('n', [201, 260, 446, 3000])
def test_a_long_list_is_spread_and_counted(n):
    items = [{'obj': i, 'page': 1 + i // 2} for i in range(n)]
    shown = digestcover.cover(items, 200)
    at = [x['obj'] for x in shown]
    assert (
        len(shown) == 200
        and at == sorted(set(at))
        and at[:40] == list(range(40))
        and at[-60:] == list(range(n - 60, n))
    )
    if n > 400:
        middle = at[40:-60]
        assert (
            max(b - a for a, b in zip(middle, middle[1:])) < n / 10
            and sum(b - a == 1 for a, b in zip(middle, middle[1:])) >= 60
        )  # neighbors stay together
    note = digestcover.note(items, shown)
    assert note['total'] == n and note['shown'] == 200 and len(note['pages_not_shown']) <= digestcover.RANGES_MAX
    left = {x['page'] for x in items if x['obj'] not in set(at)}
    assert all(any(a <= p <= b for a, b in note['pages_not_shown']) for p in left)


# ---- captions
def sib(text, tag='P', page=9):
    return {'tag': tag, 'style': tag, 'text': text, 'page': page}


LONG = (
    'Figure 3.9. Two workers use a rope to scrape the earth off a pole before it is set in the ground beside the house'
)


def test_a_caption_is_whole_and_other_text_is_short():
    for tag in ('P', 'L', 'Caption'):
        assert captions.after(9, [sib(LONG, tag)])['next'] == {'style': tag, 'text': LONG}
    body = captions.after(9, [sib(LONG[12:])])['next']
    assert len(body['text']) == 80 and body['text'].endswith('…')
    assert captions.after(9, []) == {'next': None}
    cut = captions.after(9, [sib('Figure 1. ' + 'word ' * 200)])['next']
    assert cut['cut'] and len(cut['text']) == captions.CAPTION_MAX


def test_two_captions_in_one_element_both_stay():
    a, b = 'Figure 2.1 (left). ' + 'A wall. ' * 100, 'Figure 2.2. A door.'
    e = captions.after(9, [sib(a + b, 'L')])['next']
    assert (
        e['captions'] == 2
        and e['cut']
        and e['text'].endswith('… ' + b)
        and len(e['text']) == captions.CAPTION_MAX + 1 + len(b)
    )
    one = captions.after(9, [sib('Figure 2.1. A wall. Figure 2.2 shows its door, and so does Figure 3.')])['next']
    assert 'captions' not in one and 'cut' not in one


def test_a_figure_request_explains_only_the_marks_its_figures_carry():
    from lib import figpasses

    fig = lambda o, **k: {'obj': o, 'page': 1, 'next': None, 'image': 'x.png', **k}
    d = {'source': {'pages': 1}, 'captions_format': 'c', 'photographs_format': 'p', 'looks_like_text_format': 't'}
    keys = lambda *f: {k for k in figpasses.context(d, None, list(f), {}, []) if k in d and k.endswith('_format')}
    assert keys(fig('1 0')) == set() and keys(fig('1 0', photographs={'count': 2})) == {'photographs_format'}
    assert keys(fig('1 0', later_caption={'text': 'x'}), fig('2 0', looks_like_text=True)) == {
        'captions_format',
        'looks_like_text_format',
    }


def test_a_caption_runs_on_only_in_the_middle_of_a_sentence():
    both = captions.after(9, [sib('Figure 2. The wall of the'), sib('old house.'), sib('next words of the text')])[
        'next'
    ]
    assert both == {'style': 'P', 'text': 'Figure 2. The wall of the old house.', 'parts': 2}
    assert 'parts' not in captions.after(9, [sib('Figure 2. The wall of the'), sib('old house.', page=10)])['next']
    assert 'parts' not in captions.after(9, [sib('Figure 2. The wall of the'), sib('Figure 3. A door.')])['next']


def test_a_caption_after_several_figures_is_not_given_to_one():
    out = captions.after(9, [sib('', 'Figure'), sib('', 'Figure'), sib(LONG)])
    assert out['next'] == {'style': 'Figure', 'text': ''} and out['later_caption'] == {
        'style': 'P',
        'text': LONG,
        'figures_between': 2,
    }
    assert 'later_caption' not in captions.after(
        9, [sib('', 'Figure'), sib(LONG, page=10)]
    ) and 'later_caption' not in captions.after(9, [sib('', 'Figure')] * 5 + [sib(LONG)])


# ---- the PDF's own bookmarks
def test_bookmarks_are_shown_only_when_they_nest():
    flat = [(1, f'Chapter {i}', i) for i in range(1, 20)]
    nested = [
        b
        for p in range(3)
        for b in [(1, f'Part {p}', 10 * p + 1)] + [(2, f'Chapter {p}{c}', 10 * p + c + 2) for c in range(3)]
    ]
    assert digestcover.bookmarks(flat) == ([], 19) and digestcover.bookmarks([]) == ([], 0)
    assert digestcover.bookmarks(nested) == (nested, 12)


def test_the_deepest_bookmarks_give_way_first():
    deep = [
        b
        for p in range(8)
        for b in [(1, f'Part {p}', p), (2, f'Chapter {p}', p)] + [(3, f'Section {p}.{s}', p) for s in range(30)]
    ]
    assert digestcover.bookmarks(deep) == (deep, 256)  # no number stops them: only a request without room does
    shown, total = digestcover.bookmarks(deep, 120)
    assert total == 256 and len(shown) == 16 and {b[0] for b in shown} == {1, 2}
    many = [b for p in range(60) for b in [(1, f'Letter {p}', p)] + [(2, f'Entry {p}.{s}', p) for s in range(9)]]
    shown, total = digestcover.bookmarks(many, 120)
    assert total == 600 and len(shown) == 120 and {b[0] for b in shown} == {1, 2}
