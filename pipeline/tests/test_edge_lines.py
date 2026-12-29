"""#227 (169d Gaps 1 and 2, 171r conditions 1-11): what the digest tells about the page numbers and running heads still in the tags
(lib/edgelines.py). A hiding rule takes every line its pattern fits on its pages, so each range the digest gives must hold page
numbers or running heads only: chapter numbers, note numbers and a section's own title stay out of it and stay readable. The
made-up books go through audit.py, and the rules the digest suggests through apply.py. No book content.

    python -m pytest tests/test_edge_lines.py -q
"""

import json, os, re, subprocess, sys
import pdfplumber, pikepdf, pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import bandlines, edgelines, pagenums, repeatwords  # noqa: E402
from test_band_rules import apply, book  # noqa: E402


def body(i):
    return [
        (f'Body text number {w} of the page {chr(97 + i % 26)} here.', 72, y)
        for w, y in (('one', 600), ('two', 500), ('three', 400), ('four', 300))
    ]


def made(tmp_path, pages, types=None, scan=False, name='book'):
    """pages: [[(text, x, y from the bottom)]], each line in its own tag: P, or types[(page, place on the page)]."""
    src = book(
        str(tmp_path / f'{name}.src.pdf'),
        [[(j, t, x, y, None) for j, (t, x, y) in enumerate(rs)] for rs in pages],
        [
            (kind, i + 1, [j]) if isinstance(kind := (types or {}).get((i + 1, j), 'P'), str) else kind(i + 1, j)
            for i, rs in enumerate(pages)
            for j in range(len(rs))
        ],
    )
    if scan:
        with pikepdf.open(src, allow_overwriting_input=True) as p:
            p.docinfo['/Producer'] = 'Made-up OCR'
            p.save(src, deterministic_id=True)
    return src


def digest(tmp_path, src, name='audit'):
    A = tmp_path / name
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(A)],
        capture_output=True,
        text=True,
        env={**os.environ, 'VERAPDF': 'off'},
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-900:]
    return json.load(open(A / 'digest.json', encoding='utf-8'))


def rules_for(d):
    """The rules the digest's note asks for: one per range, for the page numbers and for the running heads."""
    out = [
        {
            'label': 'page numbers',
            'type': 'Pagination',
            'subtype': 'Footer',
            'band': s['position'],
            'pages': r,
            'regex': s['pattern'],
        }
        for s in (d.get('page_number_lines') or {}).get('sequences', [])
        for r in s['pages']
    ]
    if 'repeated_lines_format' in d:
        out += [
            {
                'label': h['line'],
                'type': 'Pagination',
                'subtype': 'Header',
                'band': h['position'],
                'pages': r,
                'regex': r'(\S{1,6} )?('
                + '|'.join(re.escape(t) for t in (h['line'], *h.get('spellings', [])))
                + r')( \S{1,6})?',
            }
            for h in d['repeated_lines']
            for r in h['pages']
        ]
    return out


def left(tmp_path, src, rules, monkeypatch):
    """{page: the lines at its edges that are still read}, after the rules."""
    log, out = apply(tmp_path, src, rules, monkeypatch)
    assert not log['failed']
    got = {}
    with pdfplumber.open(out) as p:
        for n, pg in enumerate(p.pages, 1):
            rows = {}
            for c in pg.chars:
                if c.get('tag') != 'Artifact':
                    rows.setdefault(round(c['top']), []).append(c)
            ts = [
                ''.join(c['text'] for c in sorted(r, key=lambda c: c['x0'])).strip() for _t, r in sorted(rows.items())
            ]
            got[n] = [t for t in ts if not t.startswith('Body')]
    return got


# ---- page numbers (Gap 1)
def test_a_chapter_number_among_the_page_numbers_splits_the_range_and_stays_readable(tmp_path, monkeypatch):
    for band, y in (('bottom', 40), ('top', 745)):
        src = made(tmp_path, [body(i) + [('3' if i == 4 else str(11 + i), 300, y)] for i in range(10)], name=band)
        d = digest(tmp_path, src, 'a_' + band)
        (s,) = d['page_number_lines']['sequences']
        assert (s['position'], s['numerals'], s['count'], s['pages']) == (band, 'arabic', 9, [[1, 4], [6, 10]])
        assert d['page_number_lines']['unclear'] == [[5, '3', band]] and 'page_number_lines_format' in d
        assert left(tmp_path, src, rules_for(d), monkeypatch) == {n: ['3'] if n == 5 else [] for n in range(1, 11)}


def test_note_numbers_at_the_foot_are_no_sequence(tmp_path):
    pages = [body(i) + [(str(i + 1), 72, 40)] for i in range(5)]
    d = digest(tmp_path, made(tmp_path, pages, name='plain'), 'a1')
    assert d['page_number_lines'] == {'unclear': [[i + 1, str(i + 1), 'bottom'] for i in range(5)]}
    d = digest(tmp_path, made(tmp_path, pages, {(i + 1, 4): 'Note' for i in range(5)}, name='notes'), 'a2')
    assert (
        'page_number_lines' not in d and 'page_number_lines_format' not in d
    )  # a number in a Note tag is a note's: not even unclear


def test_a_note_number_in_a_note_tag_still_splits_a_range(tmp_path, monkeypatch):
    src = made(tmp_path, [body(i) + [('7' if i == 3 else str(11 + i), 300, 40)] for i in range(8)], {(4, 4): 'Note'})
    d = digest(tmp_path, src)
    (s,) = d['page_number_lines']['sequences']
    assert s['pages'] == [[1, 3], [5, 8]] and 'unclear' not in d['page_number_lines']
    assert left(tmp_path, src, rules_for(d), monkeypatch)[4] == ['7']


def test_chapter_numbers_are_named_and_a_lone_number_is_only_unclear(tmp_path):
    chapters = {3: '1', 8: '2', 13: '3', 18: '4'}
    src = made(
        tmp_path,
        [
            [(chapters.get(i + 1, 'Some other words'), 300, 745)] + body(i) + ([('xii', 300, 40)] if i == 0 else [])
            for i in range(20)
        ],
    )
    d = digest(tmp_path, src)['page_number_lines']
    assert (
        d['chapter_numbers'] == [[p, t, 'top'] for p, t in chapters.items()]
        and d['unclear'] == [[1, 'xii', 'bottom']]
        and 'sequences' not in d
    )


def test_roman_page_numbers_take_both_cases(tmp_path, monkeypatch):
    src = made(tmp_path, [body(i) + [(t, 300, 40)] for i, t in enumerate(('v', 'vi', 'VII', 'viii', 'IX'))])
    d = digest(tmp_path, src)
    (s,) = d['page_number_lines']['sequences']
    assert (s['numerals'], s['count'], s['pages']) == ('roman', 5, [[1, 5]])
    assert not any(left(tmp_path, src, rules_for(d), monkeypatch).values())


def test_a_book_with_nothing_to_tell_keeps_its_digest_fields(tmp_path):
    d = digest(tmp_path, made(tmp_path, [[('The Old Town 12', 72, 745)] + body(i) for i in range(6)]))
    assert not [k for k in d if k.startswith('page_number_lines') or k == 'repeated_lines_format']
    assert d['repeated_lines'][0].keys() == {
        'pattern',
        'position',
        'count',
        'pages',
        'example',
        'tagged',
        'orphan',
    }  # not a scan: as before


def word_by_word(i, *top):
    """A page whose text is drawn word by word, each word in a tag of its own, as some designed books do; its first line stands near the top."""
    second = ('along', 'beside', 'behind', 'beyond')[i % 4]
    first = [('Boats', 72, 735), (second, 110, 735), ('harbor', 160, 735), (f'number{chr(97 + i)}', 210, 735)]
    return [*top, *first, *body(i)]


def listed(d):
    return [(row['example'], row['position'], row['count']) for row in d['repeated_lines']]


def test_a_word_of_the_text_near_the_edge_is_no_repeated_line(tmp_path):
    """#227 (295): a book drawn word by word had over a hundred of them in the list the AI gets. They are kept in a file of their own: a saved answer
    is compared with fulltext.json, which doesn't change because of them."""
    src = made(tmp_path, [word_by_word(i) for i in range(12)])
    assert listed(digest(tmp_path, src)) == []
    record = tmp_path / 'audit' / repeatwords.FILE
    words = {(row['text'], row['count']) for row in json.loads(record.read_text(encoding='utf-8'))}
    assert words >= {('Boats', 12), ('harbor', 12)}
    assert 'repeated_words' not in (tmp_path / 'audit' / 'fulltext.json').read_text(encoding='utf-8')
    digest(tmp_path, made(tmp_path, [body(i) for i in range(6)], name='plain'))
    assert not record.exists(), 'the file of an earlier audit goes away'


def test_a_scan_has_no_record_of_words_left_out(tmp_path):
    """Its repeated lines are found in another way (lib/edgelines.py), so nothing was left out here."""
    digest(tmp_path, made(tmp_path, [word_by_word(i) for i in range(12)], scan=True))
    assert not (tmp_path / 'audit' / repeatwords.FILE).exists()


def one_word(_i):
    return [('Glossary', 72, 765)]


def one_word_and_the_page_number(i):
    return [(f'Glossary {i + 40}' if i % 2 else f'{i + 40} Glossary', 72, 765)]


def in_pieces(i):
    return [('Notes', 72, 765), ('for', 110, 765), ('Sailors', 140, 765), (str(i + 40), 300, 765)]


def words_of(texts):
    letters = (re.sub(r'[^A-Za-z]', '', text) for text in texts)
    return {word for word in letters if word}


@pytest.mark.parametrize('head', [one_word, one_word_and_the_page_number, in_pieces])
def test_a_running_head_of_one_word_or_drawn_in_words_stays_listed(tmp_path, head):
    d = digest(tmp_path, made(tmp_path, [word_by_word(i, *head(i)) for i in range(12)]))
    assert words_of(row['example'] for row in d['repeated_lines']) == words_of(text for text, _x, _y in head(1))


def lesson_page(i, y):
    """ "LESSON TWENTY-ONE" in three pieces at this height, over text drawn word by word."""
    tens, ones = ('TWENTY', 'THIRTY')[i // 6], ('-ONE', '-TWO', '-THREE')[i // 2 % 3]
    more = [(f'More of the text of page {chr(97 + i)}.', 72, at) for at in range(705, 605, -15)]
    return word_by_word(i, ('LESSON', 72, y), (tens, 130, y), (ones, 190, y)) + more


@pytest.mark.parametrize(
    'y, listed_words', [(775, {'LESSON', 'TWENTY', 'THIRTY', '-ONE', '-TWO', '-THREE'}), (750, set())]
)
def test_the_pieces_of_a_head_that_changes_every_two_pages_stay_listed(tmp_path, y, listed_words):
    """No whole line comes back on three pages, but each stands apart from the text. One line step above the text, nothing tells it from the text."""
    d = digest(tmp_path, made(tmp_path, [lesson_page(i, y) for i in range(12)]))
    assert {row['example'] for row in d['repeated_lines']} == listed_words


def test_repeated_lines_of_more_words_stay_wherever_they_stand(tmp_path):
    pages = [[('The Harbor', 72, 765), ('Of the boats', 72, 735)] + body(i) for i in range(6)]
    assert listed(digest(tmp_path, made(tmp_path, pages))) == [('The Harbor', 'top', 6), ('Of the boats', 'top', 6)]


# lines made by hand: what a book of one size and one font can't show
def ln(page, text, where='top', at=40, size=10, row=0, rows=6, indent=200, inside=(), orphan=False):
    return {
        **bandlines.line([{'text': c, 'size': size} for c in text], text, page, at),
        'where': where,
        'row': row,
        'rows': rows,
        'number': pagenums.number(text),
        'in': set(inside),
        'orphan': orphan,
        'indent': indent,
    }


def test_a_number_in_a_list_joins_a_sequence_but_makes_none():
    own = [ln(p, str(p + 10)) for p in (1, 2, 3, 5)]
    (s,) = edgelines.page_numbers([*own, ln(4, '14', inside={'L', 'LI'})])['sequences']
    assert (s['count'], s['pages']) == (5, [[1, 5]])
    assert 'sequences' not in edgelines.page_numbers([ln(p, str(p + 10), inside={'L', 'LI'}) for p in range(1, 6)])
    (s,) = edgelines.page_numbers([*own, ln(4, '14', inside={'Table', 'TD'})])['sequences']
    assert s['pages'] == [[1, 3], [5, 5]]


def test_a_number_at_another_height_is_not_the_page_number():
    d = edgelines.page_numbers([ln(p, str(p + 10), at=90 if p == 3 else 40) for p in range(1, 7)])
    assert d['sequences'][0]['pages'] == [[1, 2], [4, 6]] and d['unclear'] == [[3, '13', 'top']]
    d = edgelines.page_numbers([ln(p, str(p + 10), at=90 if p == 3 else 40) for p in range(1, 4)])
    assert 'sequences' not in d and [r[0] for r in d['unclear']] == [1, 2, 3]  # two at one height are too few


def test_a_number_no_tag_owns_neither_makes_nor_splits_a_sequence():
    xs = [ln(p, str(p + 10), orphan=p == 4) for p in range(1, 8)]
    d = edgelines.page_numbers(xs)
    assert (d['sequences'][0]['count'], d['sequences'][0]['pages']) == (6, [[1, 7]]) and 'unclear' not in d
    assert edgelines.page_numbers([dict(x, orphan=True) for x in xs]) == {}


def test_numbers_that_only_start_with_the_text_on_one_side_are_page_numbers():
    outer = [
        ln(p, str(p + 10), 'bottom', indent=0 if p % 2 == 0 else 300) for p in range(1, 9)
    ]  # left pages: at the left edge
    assert edgelines.page_numbers(outer)['sequences'][0]['count'] == 8
    assert 'sequences' not in edgelines.page_numbers([dict(x, indent=0) for x in outer])
    assert edgelines.page_numbers([x for x in outer if x['page'] % 2 == 0])['sequences'][0]['pages'] == [
        [2, 8]
    ]  # left pages only: nothing to compare with


def test_two_sequences_never_share_a_page():
    a, b = [ln(p, str(p + 10)) for p in range(1, 9) if p != 4], [ln(p, str(p + 90)) for p in range(9, 15)]
    d = edgelines.page_numbers([*a, *b, ln(4, '200')])
    got = [r for s in d['sequences'] for r in s['pages']]
    assert got == [[1, 3], [5, 8], [9, 14]] and d['unclear'] == [[4, '200', 'top']]


# ---- running heads on a scan (Gap 2)
def test_whole_heads_on_a_scan_and_a_title_with_no_evidence_stays_out(tmp_path, monkeypatch):
    src = made(
        tmp_path, [[('Bibliography', 250, 745)] + body(i) + [(str(11 + i), 300, 40)] for i in range(8)], scan=True
    )
    d = digest(tmp_path, src)
    (h,) = d['repeated_lines']
    assert (
        (h['line'], h['pages'], h['unclear']) == ('Bibliography', [[2, 8]], [1])
        and 'title_on' not in h
        and 'repeated_lines_format' in d
    )
    assert left(tmp_path, src, rules_for(d), monkeypatch) == {1: ['Bibliography'], **{n: [] for n in range(2, 9)}}


def test_a_title_in_the_middle_of_its_heads_splits_the_range_and_stays_readable(tmp_path, monkeypatch):
    texts = [f'The Old Town of the Hills {i + 11}' for i in range(9)]
    texts[4] = 'THE OLD TOWN OF THE HILLS'
    src = made(tmp_path, [[(t, 200, 745)] + body(i) for i, t in enumerate(texts)], scan=True)
    d = digest(tmp_path, src)
    (h,) = d['repeated_lines']
    assert (h['title_on'], h['pages'], h['count']) == ([5], [[1, 4], [6, 9]], 8)
    assert left(tmp_path, src, rules_for(d), monkeypatch) == {n: [texts[4]] if n == 5 else [] for n in range(1, 10)}


def test_a_head_is_found_past_a_page_number_on_its_own_line_at_the_top_and_the_foot(tmp_path):
    for y1, y2, band in ((760, 740, 'top'), (25, 45, 'bottom')):
        d = digest(
            tmp_path,
            made(
                tmp_path,
                [body(i) + [(str(11 + i), 300, y1), ('The Old Town', 250, y2)] for i in range(6)],
                scan=True,
                name=band,
            ),
            'a_' + band,
        )
        assert [(h['line'], h['position'], h['count']) for h in d['repeated_lines']] == [
            ('The Old Town', band, 5)
        ]  # 1: may be the title


def test_the_audits_own_running_head_marks_are_followed(tmp_path):
    src = made(
        tmp_path,
        [[(f'The Old Town of the Hills {i + 11}', 200, 745)] + body(i) for i in range(9)],
        {(1, 0): 'H2', (5, 0): 'H2'},
        scan=True,
    )
    d = digest(tmp_path, src)
    (h,) = d['repeated_lines']
    assert {x['page']: x.get('running_head') for x in d['headings']} == {1: 'unclear', 5: 'likely'}
    assert (h['pages'], h['unclear']) == ([[2, 9]], [1])


def test_a_likely_running_head_is_not_marked_as_a_tables_title_too(tmp_path):
    pages = [[(f'{i + 11} USEFUL PLANTS OF THE BAY', 72, 760), ('BOATS AND NETS', 72, 725)] + body(i) for i in range(8)]
    pages.append([('BOATS OF EVERY OLD HARBOR', 72, 650), ('(in tons)', 72, 636)] + body(9))
    types = {(page, 0): 'H2' for page in range(1, 10)}
    d = digest(tmp_path, made(tmp_path, pages, types, scan=True))
    marks = [(h['page'], h.get('running_head'), h.get('table_title')) for h in d['headings']]
    assert (5, 'likely', None) in marks and (9, None, 'maybe') in marks
    assert not [mark for mark in marks if mark[1] == 'likely' and mark[2]]


def test_a_heading_with_the_heads_words_is_left_out_unless_marked_a_running_head():
    xs = [ln(p, f'The Old Town {p + 10}') for p in range(1, 8)]
    said = lambda mark: edgelines.heads(xs, [(4, 'The Old Town', mark)])[0]
    assert said(None)['unclear'] == [4] and said(None)['pages'] == [[1, 3], [5, 7]]
    assert 'unclear' not in said('likely') and 'unclear' not in said(
        'unclear'
    )  # not the first use of its words, and it carries its page number
    notes = [
        ln(p, f'Notes to Pages {3 * p}-{3 * p + 2} {p + 60}') for p in range(1, 8)
    ]  # no two alike: runheads marks none of them
    said = lambda mark, p=4: edgelines.heads(notes, [(p, notes[p - 1]['text'], mark)])[0]
    assert (
        (said(None)['count'], said(None)['pages']) == (7, [[1, 7]])
        and 'unclear' not in said('unclear')
        and said('unclear', 1)['unclear'] == [1]
    )
    (h,) = edgelines.heads([*notes, ln(8, 'Notes to Pages', size=14)], [(8, 'Notes to Pages', None)])
    assert h['title_on'] == [8]


def test_an_unclear_heading_is_released_only_when_it_can_not_be_the_title():
    """runheads can't tell a heading marked 'unclear' from the section's title: it is a head only with its page number, an earlier use of
    its words nearby at the same edge, and text below it (#227, 199d Gap 2)."""
    town = lambda p, **k: ln(p, f'The Old Town {p + 10}', **k)

    def out(page, x=None, others=range(1, 8), mark='unclear', hidden=()):
        x = x or town(page)
        (h,) = edgelines.heads([*(town(p) for p in others if p != page), x], [(page, x['text'], mark)], hidden)
        return page in [*h.get('unclear', ()), *h.get('title_on', ())]

    assert not out(4)
    assert out(4, mark=None) and out(1)  # no mark; the first page of the run
    assert out(30, others=[*range(1, 8), *range(31, 36)])  # the last use is 23 pages before it
    assert out(4, town(4, size=14)) and out(4, ln(4, 'THE OLD TOWN 14'))  # the title's look
    assert out(4, ln(4, 'The Old Town')) and out(4, ln(4, 'The Old Town 77'))  # no page number, or another figure
    assert out(4, town(4, rows=4)) and not out(4, town(4, rows=5))  # a part's title page holds little else
    foot = lambda p, **k: ln(p, f'The Old Town {p + 10}', 'bottom', row=5, **k)
    (h,) = edgelines.heads([foot(p) for p in range(1, 8)], [(4, 'The Old Town', 'unclear')])
    assert 'unclear' not in h


def test_a_table_carried_over_and_a_numbered_title_stay_with_a_person():
    xs = [ln(p, f'The Old Town (continued) {p + 10}') for p in range(1, 8)]
    (h,) = edgelines.heads(xs, [(4, 'The Old Town (continued)', 'unclear')])
    assert h['unclear'] == [4]
    xs = [ln(p, f'Lesson {2 if p < 8 else 3} The Harbor {p + 10}') for p in range(1, 15)]
    two, three = sorted(edgelines.heads(xs, [(8, 'Lesson 3 The Harbor', 'unclear')]), key=lambda h: h['pages'])
    assert 'unclear' not in two and three['unclear'] == [8]  # "Lesson 2" is no earlier use of "Lesson 3"


def test_heads_hidden_at_intake_only_count_as_earlier_uses():
    """The tagger hid part of the running heads itself: two left over are heads too, and are listed; the hidden ones never are."""
    town = lambda p, t='The Old Town', **k: ln(p, f'{t} {p + 10}', **k)
    left = [town(4), town(6)]
    assert edgelines.heads([*left, *(ln(p, f'{p + 10}') for p in range(8, 12))]) == []
    own = [ln(p, f'{p + 10}') for p in range(8, 12)]  # the book's page numbers, so that "14" is one
    (h,) = edgelines.heads([*left, *own], hidden=[town(5)])
    assert (h['pages'], h['count']) == ([[4, 6]], 2)
    for other in (
        ln(5, 'The Old Town'),
        ln(5, 'The Old Town 77'),
        ln(5, 'The Old Town 15', 'bottom'),
        town(5, 'Another Head'),
    ):
        assert edgelines.heads([*left, *own], hidden=[other]) == []  # no fitting page number, another edge, other words
    said = [(4, 'The Old Town', 'unclear')]
    (h,) = edgelines.heads([*left, town(7), *own], said, [town(3)])
    assert 'unclear' not in h
    for other in (
        ln(3, 'The Old Town'),
        ln(3, 'The Old Town 13', 'bottom'),
        town(5),
    ):  # an ornament, another edge, a later page
        h = edgelines.heads([*left, town(7), *own], said, [other])
        assert h[0]['unclear'] == [4]


def test_a_page_number_with_a_space_in_it_is_no_part_of_the_head():
    xs = [
        ln(p, 'The Old Town ' + (' '.join(str(p + 8)) if p < 12 else str(p + 8))) for p in range(2, 18)
    ]  # "The Old Town 1 0"
    assert [h['line'] for h in edgelines.heads(xs)] == ['The Old Town']
    xs = [
        ln(p, f'Notes to Pages {" ".join(str(p + 8))} - 9{p} {p + 60}') for p in range(2, 12)
    ]  # the head's own numbers
    assert [h['line'] for h in edgelines.heads(xs)] == ['Notes to Pages']
    war = edgelines.heads([ln(p, f'World War 2 {p + 10}') for p in range(1, 9)])
    assert [h['line'] for h in war] == ['World War 2']


def test_ocr_spellings_are_one_head_before_its_pages_are_counted():
    texts = {
        1: 'The Old Town of the Hills 11',
        2: 'The Old Town of the Hills 12',
        21: 'The Old Tovn of the Hills 31',
        40: 'The Old Town of thc Hills 50',
        60: 'The Old Town of the Hills 70',
    }
    (h,) = edgelines.heads(
        [ln(p, f'The Old Town of the Hills {p + 10}') for p in (3, 4)] + [ln(p, t) for p, t in texts.items()]
    )
    assert (
        h['count'] == 7
        and 'The Old Tovn of the Hills' in h['spellings']
        and h['pages'] == [[1, 4], [21, 21], [40, 40], [60, 60]]
    )
    short = edgelines.heads([ln(p, ('Notes' if p % 2 else 'Votes') + f' {p + 10}') for p in range(1, 9)])
    assert {x['line'] for x in short} == {'Notes', 'Votes'}  # five letters: another word as likely as a slip


def test_title_signs_need_two_and_larger_type_counts():
    xs = [ln(p, f'The Old Town {p + 10}') for p in range(1, 7)]
    h = lambda x: edgelines.heads([*xs, x])[0]
    assert h(ln(7, 'The Old Town', size=14))['title_on'] == [7]
    assert h(ln(7, 'The Old Town'))['unclear'] == [7]  # its number may only be lost to OCR
    assert h(ln(7, 'The Old Town 17', size=14))['unclear'] == [7]


def test_the_same_words_on_another_line_of_a_page_leave_it_out():
    """A rule takes both lines, and the lower one may be the title under its running head."""
    xs = [ln(p, f'The Old Town {p + 10}') for p in range(1, 8)]
    (h,) = edgelines.heads([*xs, ln(4, 'The Old Town', at=66, row=1)])
    assert h['unclear'] == [4]


def test_heads_with_no_page_number_need_more_pages():
    assert edgelines.heads([ln(p, 'Photograph by the author') for p in range(1, 5)]) == []
    assert edgelines.heads([ln(p, 'Photograph by the author') for p in range(1, 7)])[0]['unclear'] == [1]
    assert (
        edgelines.heads([ln(p, 'Photograph by the author') for p in (1, 40, 80, 120, 160, 200)]) == []
    )  # far from each other


def test_the_first_page_of_each_run_of_bare_heads_is_unclear():
    (h,) = edgelines.heads([ln(p, 'The Old Town') for p in (*range(1, 8), *range(40, 48))])
    assert h['unclear'] == [1, 40] and h['pages'] == [[2, 7], [41, 47]]


def test_a_bare_line_far_from_the_heads_is_not_one_of_them():
    xs = [ln(p, f'The Old Town {p + 10}') for p in range(1, 8)]
    (h,) = edgelines.heads([*xs, ln(60, 'The Old Town')])
    assert h['pages'] == [[1, 7]] and 'unclear' not in h and 'title_on' not in h
    (h,) = edgelines.heads([*xs, ln(60, 'The Old Town 70')])
    assert h['pages'] == [[1, 7], [60, 60]]  # with its page number it is


def test_figures_that_belong_to_the_head_stay_in_it():
    years = edgelines.heads(
        [ln(p, f'The Old Town, 1873 {p + 10}') for p in range(1, 8)]
        + [ln(8, 'The Old Town, 1873-18'), ln(9, 'The Old Town, 187S 19'), ln(10, 'The Old Town, 1873 2O')]
    )
    assert [(h['line'], h['count']) for h in years] == [('The Old Town, 1873', 10)]
    assert (
        edgelines.heads([ln(p, 'The Old Town, Volume V') for p in range(1, 9)])[0]['line'] == 'The Old Town, Volume V'
    )  # no page is numbered in step with it
    two = edgelines.heads([ln(p, f'The Old Town, {1873 if p < 6 else 1874} {p + 10}') for p in range(1, 11)])
    assert sorted(h['line'] for h in two) == ['The Old Town, 1873', 'The Old Town, 1874']


def test_a_scan_with_a_head_per_essay_lists_them_all(tmp_path):
    """30 essays of three pages. #227: no kind of book has a limit on these lines (it was 60 for a scan, 25 for other books)."""
    name = lambda e: ' '.join(c * 5 for c in (chr(97 + e % 26), chr(97 + (e * 7 + 3) % 26), chr(97 + e // 26)))
    pages = [[(f'{name(i // 3)} {i + 11}', 72, 745)] + body(i) for i in range(90)]
    assert len(digest(tmp_path, made(tmp_path, pages, scan=True), 'scan')['repeated_lines']) == 30
    d = digest(tmp_path, made(tmp_path, pages, name='other'), 'other')
    assert 'repeated_lines_format' not in d and len(d['repeated_lines']) > 25
    assert (
        len(edgelines.heads([ln(3 * e + i, f'{name(e)} {3 * e + i + 10}') for e in range(70) for i in (1, 2, 3)])) == 70
    )


def test_heads_no_tag_owns_are_told_and_counted():
    (h,) = edgelines.heads([ln(p, f'The Old Town {p + 10}', orphan=p > 5) for p in range(1, 8)])
    assert (h['count'], h['orphan']) == (7, 2)


# ---- probable running heads (212b M1d, Option B): a list of their own, since a person must look at each page
SURE = [ln(p, f'The Old Town {p + 10}') for p in range(1, 7)]


def probable(*lines, headings=(), hidden=(), sure=SURE):
    return edgelines.book_heads([*sure, *lines], headings, hidden)


def test_a_head_on_one_or_two_pages_is_probable_and_not_a_repeated_line():
    rows, more = probable(ln(20, 'Harbor Lights 30'), ln(24, 'Harbor Lights 34', orphan=True), ln(40, '50 Night Ferry'))
    assert [r['line'] for r in rows] == ['The Old Town']
    assert more == [
        {
            'line': 'Harbor Lights',
            'position': 'top',
            'count': 2,
            'pages': [[20, 24]],
            'example': 'Harbor Lights 30',
            'orphan': 1,
        },
        {'line': 'Night Ferry', 'position': 'top', 'count': 1, 'pages': [[40, 40]], 'example': '50 Night Ferry'},
    ]
    assert probable()[1] == [] and edgelines.heads(SURE) == rows


def test_a_line_that_lacks_one_sign_of_a_head_is_not_probable():
    for x in (
        ln(20, 'Harbor Lights'),
        ln(20, 'Harbor Lights 7'),  # no page number, and one that doesn't fit the page
        ln(20, 'Harbor Lights 30', size=12),
        ln(20, 'Harbor Lights 30', at=45),  # larger, and lower than the heads
        ln(20, 'Harbor Lights 30', rows=4),
        ln(20, 'Harbor Lights (continued) 30'),
    ):  # hardly any text below it, and a table carried over
        assert probable(x)[1] == [], x['text']
    assert probable(ln(20, 'Harbor Lights 30'), sure=[])[1] == []  # no sure head to compare it with
    assert probable(ln(20, 'Harbor Lights 30', where='bottom', at=700, row=5))[1] == []  # nor one at that edge


def test_a_range_of_a_probable_head_stops_at_the_same_words_elsewhere():
    heads = [(p, 'Harbor Lights', None) for p in (20, 24)]  # each may be the title, for all the tags say
    rows, more = probable(
        ln(20, 'Harbor Lights 30'), ln(22, 'Harbor Lights', size=16, at=60), ln(24, 'Harbor Lights 34'), headings=heads
    )
    assert [r['line'] for r in rows] == ['The Old Town']
    assert [(r['count'], r['pages']) for r in more] == [(2, [[20, 20], [24, 24]])]


def test_a_title_among_its_heads_is_not_probable():
    rows, more = probable(ln(7, 'The Old Town', size=16), ln(8, 'The Old Town 18'), ln(9, 'The Old Town 19'))
    assert rows[0]['title_on'] == [7] and more == []


def test_the_digest_gives_probable_heads_their_own_list_and_a_rule_hides_only_them(tmp_path, monkeypatch):
    head = lambda i: {3: 'Harbor Lights', 7: 'Night Ferry'}.get(i, 'The Old Town')
    src = made(
        tmp_path,
        [[('The Harbor Book' if i == 5 else f'{head(i)} {i + 11}', 72, 745)] + body(i) for i in range(12)],
        scan=True,
    )
    d = digest(tmp_path, src)
    more = d['probable_running_heads']
    assert [(r['line'], r['pages']) for r in more] == [('Harbor Lights', [[4, 4]]), ('Night Ferry', [[8, 8]])]
    assert d['probable_running_heads_format'] == edgelines.PROBABLE_FORMAT and [
        r['line'] for r in d['repeated_lines']
    ] == ['The Old Town']
    rules = rules_for(d)
    got = left(tmp_path, src, rules, monkeypatch)
    assert {n: t for n, t in got.items() if t} == {
        4: ['Harbor Lights 14'],
        6: ['The Harbor Book'],
        8: ['Night Ferry 18'],
    }  # nothing is hidden by the list itself
    got = left(tmp_path, src, rules + rules_for({**d, 'repeated_lines': more}), monkeypatch)
    assert {n: t for n, t in got.items() if t} == {6: ['The Harbor Book']}
    d = digest(
        tmp_path,
        made(tmp_path, [[(f'The Old Town {i + 11}', 72, 745)] + body(i) for i in range(6)], scan=True, name='sure'),
        'sure',
    )
    assert 'repeated_lines_format' in d and not [k for k in d if k.startswith('probable')]  # nothing probable: no field
