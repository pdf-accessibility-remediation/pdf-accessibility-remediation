"""test_readorder.py: the reading-order rules shared by audit.py, apply.py, verify.py and the review page.

    python -m pytest tests/test_readorder.py -q

The expected results follow docs/verapdf.md (the section-order check) and docs/review-reading-order.md (the reading-order list).
"""

from lib import readorder as ro


def E(id_, first, last=None, parent=None, depth=1, skip=False, style='Sect'):
    return {
        'id': id_,
        'parent': parent,
        'style': style,
        'first': first,
        'last': first if last is None else last,
        'depth': depth,
        'text': id_,
        'skip': skip,
    }


def flagged(es):
    return [es[x['i']]['id'] for x in ro.out_of_order(es)]


# out_of_order
def test_in_printed_order_flags_nothing():
    assert flagged([E('a', 1, 10), E('b', 11, 20), E('c', 21, 30)]) == []


def test_a_section_read_out_of_order_is_flagged():
    es = [E('a', 1, 10), E('c', 21, 30), E('b', 11, 20), E('d', 31, 40)]
    assert flagged(es) == ['b']
    x = ro.out_of_order(es)[0]
    assert (x['first'], x['last'], x['prev'], x['next']) == (11, 20, 30, 31)


def test_the_small_misplaced_entry_is_flagged_not_the_long_one():
    # an InDesign folio story on PDF 6 read before the main story that starts on PDF 2
    assert flagged([E('folio', 6), E('main', 2, 23), E('next', 24, 40)]) == ['folio']


def test_a_child_is_never_compared_with_its_parent():
    es = [
        E('part', 1, 40),
        E('ch1', 1, 20, parent='part', depth=2),
        E('ch2', 21, 40, parent='part', depth=2),
        E('back', 41, 50),
    ]
    assert flagged(es) == []


def test_nested_siblings_are_checked_inside_their_parent_only():
    es = [E('p1', 1, 20), E('a', 11, 20, parent='p1', depth=2), E('b', 1, 10, parent='p1', depth=2), E('p2', 21, 30)]
    assert flagged(es) == ['b']  # same weight: the one read first stays in place


def test_skipped_entries_are_never_flagged_and_never_the_reference():
    es = [E('a', 1, 10), E('fig', 30, skip=True, style='Div'), E('b', 11, 20)]
    assert flagged(es) == []


def test_entries_with_no_pages_are_left_out():
    assert flagged([E('a', 1, 10), {'id': 'x', 'parent': None, 'first': None, 'last': None}, E('b', 11, 20)]) == []


def test_cover_read_last_is_flagged_with_no_next():
    x = ro.out_of_order([E('body', 2, 300), E('cover', 1)])
    assert [(y['first'], y['prev'], y['next']) for y in x] == [(1, 300, None)]


# the pages a section skips (#227): notes read after an index they are printed in front of
def S(id_, *rs, **kw):
    return {**E(id_, rs[0][0], rs[-1][1], **kw), 'ranges': [list(r) for r in rs]}


def test_ranges_are_the_runs_of_pages():
    assert ro.ranges([7, 3, 2, 8, 2]) == [[2, 3], [7, 8]] and ro.ranges([]) == []
    assert ro.joined([[2, 3], [7, 8]], [[4, 6]]) == [[2, 8]] and ro.joined(None, [[4, 6]]) == [[4, 6]]


def test_a_section_read_after_the_one_that_skips_its_pages_is_flagged():
    es = [S('body', (1, 9)), S('back', (10, 15), (40, 60)), S('notes', (16, 39)), S('end', (61, 62))]
    assert flagged(es) == ['notes']
    x = ro.out_of_order(es)[0]
    assert x == {'i': 2, 'first': 16, 'last': 39, 'prev': 15, 'next': 40, 'after': 60}
    assert ro.where(x) == 'read after PDF 60, not between PDF 15 and PDF 40 where it is printed'
    assert [
        x for x in ro.out_of_order([es[0], es[2], es[1], es[3]]) if 'after' in x
    ] == []  # read before it: the first pages decide alone
    old = [{k: v for k, v in e.items() if k != 'ranges'} for e in es]  # an audit from before, or the digest's lines
    assert flagged(old) == []


def test_a_section_the_page_order_flags_is_listed_once_without_after():
    es = [S('a', (1, 2), (9, 20)), S('c', (21, 30)), S('b', (3, 8)), S('d', (31, 40))]
    assert ro.out_of_order(es) == [{'i': 2, 'first': 3, 'last': 8, 'prev': 30, 'next': 31}]


def test_a_short_section_or_one_with_little_read_after_it_is_not_flagged():
    three = [S('a', (1, 2), (6, 8)), S('b', (3, 5))]
    assert flagged(three) == ['b']
    assert flagged([S('a', (1, 2), (5, 7)), S('b', (3, 4))]) == []  # two pages: a running head, a boxed text
    assert (
        flagged([S('a', (1, 2), (6, 7)), S('b', (3, 5))]) == []
    )  # two pages after it: a section that ends on a late page
    assert flagged([S('a', (1, 2), (6, 8)), S('b', (3, 6))]) == []  # they share PDF 6: not inside the pages it skips


def test_the_pages_read_after_the_gap_are_counted_not_their_span():
    """A section of plates on PDF 10, 40 and 80, read before the chapters between them, puts none of them out of place."""
    plates = S('plates', (10, 10), (40, 40), (80, 80))
    assert flagged([plates, S('one', (11, 39)), S('two', (41, 79)), S('three', (81, 90))]) == []
    assert flagged([S('plates', (10, 10), (40, 40), (80, 81)), S('one', (11, 39)), S('two', (41, 79))]) == [
        'one'
    ]  # PDF 40, 80 and 81


def test_only_a_sibling_counts_and_never_one_that_is_skipped_or_empty():
    assert flagged([S('a', (1, 2), (9, 20)), S('p', (21, 40)), S('in', (3, 8), parent='x', depth=2)]) == []
    assert flagged([S('a', (1, 2), (9, 20), skip=True), S('b', (3, 8))]) == []
    assert flagged([S('a', (1, 2), (9, 20)), S('b', (3, 8), skip=True)]) == []


def test_where_a_section_is_read_in_words():
    pg = lambda p: f'page {p}'
    assert ro.where({'prev': 3, 'next': 9}) == 'read between PDF 3 and PDF 9'
    assert (
        ro.where({'prev': 3, 'next': None}, pg) == 'read after page 3'
        and ro.where({'prev': None, 'next': 9}, pg) == 'read before page 9'
    )


# skip
def test_skip_is_a_div_around_placed_content():
    assert ro.skip('Div', ['Figure', 'Caption']) and ro.skip('Div', ['P', 'Note'])
    assert not ro.skip('Div', ['P']) and not ro.skip('Sect', ['Figure'])


# line / parse_line: the digest's format, round trip
def test_line_round_trip():
    s = ro.line('Story', 2, 23, 2, 'THE PEARL FRONTIER: a title')
    assert (
        s == 'Story pp2-23 depth2: THE PEARL FRONTIER: a title'
    )  # the digest's format: changing it changes the model input
    e = ro.parse_line(s)
    assert (e['style'], e['first'], e['last'], e['depth'], e['text']) == (
        'Story',
        2,
        23,
        2,
        'THE PEARL FRONTIER: a title',
    )


def test_a_line_that_does_not_parse_is_kept_without_pages():
    e = ro.parse_line('something else')
    assert e['first'] is None and e['text'] == 'something else'
    assert flagged(ro.parse_lines(['something else', ro.line('Sect', 1, 2, 1, '')])) == []


def test_parse_lines_takes_the_parent_from_depth():
    es = ro.parse_lines(
        [
            ro.line('Part', 1, 40, 1, ''),
            ro.line('Sect', 1, 20, 2, ''),
            ro.line('Sect', 21, 40, 2, ''),
            ro.line('Sect', 41, 50, 1, ''),
        ]
    )
    assert [e['parent'] for e in es] == [None, 'line:0', 'line:0', None]


# section_move: the one match apply.py and the review page use
TREE = {'root': ['front', 'body', 'notes'], 'front': [], 'body': ['ch1', 'ch2'], 'ch1': [], 'ch2': [], 'notes': []}
SPAN = {'front': (1, 10), 'body': (11, 200), 'ch1': (11, 100), 'ch2': (101, 200), 'notes': (201, 230)}
FIRSTS = {'front': [1], 'body': [11, 101, 231], 'ch1': [11], 'ch2': [101], 'notes': [201]}


def move(a, b, before, tree=TREE, span=SPAN, firsts=FIRSTS):
    return ro.section_move(
        'root', lambda n: tree.get(n, []), lambda n: firsts.get(n, []), lambda n: span.get(n), a, b, before
    )


def test_section_move_one_candidate_and_a_host():
    cand, host = move(101, 200, 231)
    assert cand == [('ch2', 'body')] and host == 'body'


def test_section_move_no_candidate():
    cand, host = move(150, 160, 231)
    assert cand == []


def test_section_move_two_candidates_when_sections_nest_inside_the_range():
    cand, _ = move(11, 200, 231, tree={**TREE, 'root': ['front', 'body', 'notes']})
    assert len(cand) == 3  # body, ch1 and ch2 all lie inside 11-200: refused


def test_section_move_goes_inside_the_section_that_goes_on_at_the_page_before():
    """#227: back holds 201-210 and 231-260, notes 211-230 are read after it, then end. book, found first, has a child after PDF 231 too (end)."""
    tree = {'root': ['book'], 'book': ['back', 'notes', 'end']}
    span = {'book': (1, 280), 'back': (201, 260), 'notes': (211, 230), 'end': (261, 280)}
    firsts = {'book': [201, 211, 261], 'back': [201, 231], 'notes': [211], 'end': [261]}
    assert move(211, 230, 231, tree, span, firsts) == ([('notes', 'book')], 'back')
    assert (
        move(211, 230, 240, tree, span, firsts)[1] == 'book'
    )  # no child starts there: the first section that can take it, as before
    assert move(211, 230, 261, tree, span, firsts)[1] == 'book'


def test_section_move_no_host():
    cand, host = move(201, 230, 500)
    assert cand == [('notes', 'root')] and host is None


# read_late
def test_a_small_section_read_after_the_long_one_it_sits_in_is_listed():
    es = [E('ch', 2, 60), E('fig', 30), E('fig2', 58), E('next', 61, 80)]
    assert [(es[x['i']]['id'], x['after']) for x in ro.read_late(es)] == [('fig', 60)]  # 58 is only 2 pages early


def test_read_late_leaves_out_long_flagged_and_skipped_entries():
    es = [E('ch', 2, 60), E('long', 10, 20), E('div', 30, skip=True), E('next', 61, 80), E('back', 1)]
    assert ro.read_late(es) == []  # long: more than 2 pages; div: skipped; back: flagged by out_of_order


# the order inside a page (#227): page_jumps, read_across
def R(tag, x0, top, x1, bottom, n=200, table=False, size=10, upright=True):
    """One tagged text run, as audit and verify build it from its characters."""
    r = ro.Run()
    r.top, r.x0, r.size, r.box, r.n, r.tag, r.table = top, x0, size, [x0, top, x1, bottom], n, tag, table
    r.across, r.down = (n, 0) if upright else (0, n)
    return r


LEFT = [R('l1', 50, 100, 290, 250), R('l2', 50, 260, 290, 400), R('l3', 50, 410, 290, 700)]
RIGHT = [R('r1', 310, 100, 550, 310), R('r2', 310, 320, 550, 480), R('r3', 310, 490, 550, 700)]


def pages_of(found):
    return [x['page'] for x in found]


def test_a_page_read_down_one_column_then_the_next_is_not_flagged():
    seq = {7: LEFT + RIGHT}
    assert ro.page_jumps(seq) == [] and ro.read_across(seq) == []


def test_a_page_read_across_its_columns_is_flagged_and_is_no_jump_inside_a_column():
    seq = {7: [r for pair in zip(LEFT, RIGHT) for r in pair]}
    assert ro.read_across(seq) == [{'page': 7, 'blocks': 2}] and ro.page_jumps(seq) == []


def test_rows_of_blocks_at_the_same_heights_are_a_step_back_only():
    """Rows that line up (a grid of short texts, bands parted by headings) can be right as they are: counted, never flagged."""
    grid = [R(f'g{k}{x}', x, 100 + 150 * k, x + 240, 240 + 150 * k) for k in range(3) for x in (50, 310)]
    assert ro.across(ro.blocks(grid)[0]) == (0, 2) and ro.read_across({7: grid}) == []


def test_a_right_column_read_before_the_left_one_is_read_across():
    assert pages_of(ro.read_across({7: RIGHT + LEFT})) == [7]


def test_a_jump_back_up_inside_one_column_is_flagged():
    """The column's blocks out of order (its foot, its top, its middle, its top again): true jumps, in one column."""
    a = [R('a', 50, 600, 290, 690), R('b', 50, 100, 290, 190), R('c', 50, 500, 290, 590), R('d', 50, 200, 290, 290)]
    assert ro.page_jumps({7: a}) == [{'page': 7, 'jumps_up': 2, 'runs': 4}]
    assert pages_of(ro.page_jumps({7: a + RIGHT})) == [7]  # and beside a second column


def test_narrow_columns_a_few_points_apart_are_no_jumps():
    """Six index columns, each less than 72 points right of the one before: the step from a foot to the next top is no jump."""
    s = [R(f'{c}{k}', 40 + 65 * c, 100 + 60 * k, 100 + 65 * c, 150 + 60 * k) for c in range(6) for k in range(9)]
    assert ro.page_jumps({7: s}) == [] and ro.read_across({7: s}) == []


def test_one_tag_running_on_into_the_next_column_is_no_jump():
    """A paragraph from the foot of one narrow column to the top of the next, its lines one run each."""
    s = (
        [R('p', 50, 100 + 12 * k, 110, 110 + 12 * k, n=12) for k in range(40)]
        + [R('p', 118, 100 + 12 * k, 178, 110 + 12 * k, n=12) for k in range(40)]
        + [R('p', 186, 100 + 12 * k, 246, 110 + 12 * k, n=12) for k in range(40)]
    )
    assert ro.page_jumps({7: s}) == []


def test_single_column_pages_captions_and_full_width_text_are_not_read_across():
    one = [R('a', 60, 100, 550, 250), R('b', 60, 260, 550, 400), R('c', 60, 410, 550, 700)]
    assert ro.across(ro.blocks(one)[0]) is None and ro.read_across({7: one}) == []
    # a full-width paragraph between two bands of columns: each band is read down its columns
    bands = [
        R('l1', 50, 100, 290, 300),
        R('r1', 310, 100, 550, 300),
        R('w', 50, 320, 550, 380),
        R('l2', 50, 400, 290, 700),
        R('r2', 310, 400, 550, 700),
    ]
    assert ro.across(ro.blocks(bands)[0]) == (0, 0)
    # a caption beside its figure, read after the text on its right: it stands alone in its column
    assert (
        ro.read_across({7: [R('t', 310, 100, 550, 400), R('u', 310, 410, 550, 700), R('cap', 50, 600, 200, 640, n=60)]})
        == []
    )


def test_tables_and_sideways_pages_are_left_out():
    across = [r for pair in zip(LEFT, RIGHT) for r in pair]
    cells = [R(r.tag, *r.box, table=True) for r in across]
    side = [R(r.tag, *r.box, upright=False) for r in across]
    assert ro.read_across({7: cells, 8: side}) == []


# in_order (#227): pages in columns where no person has to check the order
def L(tag, x0, x1, tops, size=10):
    """One run built from its characters: a line of text from x0 to x1 at each of these heights."""
    r = ro.of_chars(
        [
            {'text': 'a', 'x0': x, 'x1': x + 5, 'top': t, 'bottom': t + size, 'size': size}
            for t in tops
            for x in range(x0, x1, 5)
        ]
    )
    r.tag = tag
    return r


def fine(*a):
    return ro.in_order(*a)[0]


def test_a_page_read_down_its_columns_is_in_order():
    assert fine({7: LEFT + RIGHT, 9: LEFT + RIGHT}) == [7, 9]
    assert fine(
        {
            7: [
                L('l', 50, 290, range(100, 700, 12)),
                L('l2', 50, 290, range(702, 730, 12)),
                L('r', 310, 550, range(100, 700, 12)),
            ]
        }
    ) == [7]


def test_a_page_read_across_or_that_cannot_be_judged_is_not_in_order():
    across = [r for pair in zip(LEFT, RIGHT) for r in pair]
    one = [R('a', 60, 100, 550, 250), R('b', 60, 260, 550, 400), R('c', 60, 410, 550, 700)]
    side = [R(r.tag, *r.box, upright=False) for r in LEFT + RIGHT]
    grid = [R(f'g{k}{x}', x, 100 + 150 * k, x + 240, 240 + 150 * k) for k in range(3) for x in (50, 310)]
    assert ro.in_order({1: across, 2: one, 3: side, 4: grid, 5: RIGHT + LEFT, 6: []}) == (
        [],
        [1, 3, 4, 5],
    )  # 2 and 6 have no columns


def test_one_jump_inside_a_column_is_enough_to_doubt_the_order():
    """page_jumps lists a page from two jumps on; in_order needs none."""
    s = [LEFT[0], LEFT[2], LEFT[1]] + RIGHT
    assert ro.page_jumps({7: s}) == [] and ro.read_across({7: s}) == [] and fine({7: s}) == []


def test_a_tag_that_reads_straight_across_both_columns_is_not_in_order():
    """The page's other tags stand in columns, in order. One tag holds lines of both columns, left and right in turn."""
    under = [
        L('l', 50, 290, range(300, 700, 12)),
        L('l2', 50, 290, range(702, 730, 12)),
        L('r', 310, 550, range(300, 700, 12)),
    ]
    lines = lambda tops, tag='m': [L(tag, x, x + 240, [t]) for t in tops for x in (50, 310)]
    assert fine({7: lines([100, 112, 124]) + under}) == []
    whole = L('m', 0, 0, [])
    whole.tag = 'm'  # the same lines, all in one run
    for t in (100, 112):
        for x in (*range(50, 290, 5), *range(310, 550, 5)):
            whole.add({'text': 'a', 'x0': x, 'x1': x + 5, 'top': t, 'bottom': t + 10, 'size': 10})
    assert fine({7: [whole] + under}) == []
    assert fine({7: lines([100]) + under}) == [7]  # one line: a running head with a gap in it
    assert fine({7: [L('m', 50, 550, range(100, 200, 12))] + under}) == [7]  # full-width text without a gap


def test_a_tag_read_across_columns_set_at_different_heights_is_not_in_order():
    """The right column stands lower by any part of a line, down to typewriter double spacing."""
    under = [L('l', 50, 290, range(300, 700, 12)), L('r', 310, 550, range(300, 700, 12))]
    across = lambda lead, off, rows: [
        L('m', x, x + 240, [100 + lead * k + (off if x > 50 else 0)]) for k in range(rows) for x in (50, 310)
    ]
    for lead in (12, 14, 20, 24):
        assert [off for off in range(lead) if fine({7: across(lead, off, 8) + under})] == [], lead
    assert fine({7: across(12, 6, 2)[:3] + under}) == [
        7
    ]  # one line of the right column between two of the left is no pattern
    assert fine(
        {7: [L('m', x, x + 30, [100 + 12 * k + (6 if x > 50 else 0)]) for k in range(8) for x in (50, 310)] + under}
    ) == [7]  # labels, no column text


def test_a_tag_that_goes_on_in_the_next_column_is_in_order():
    s = (
        [L('p', 50, 290, [t]) for t in range(100, 700, 12)]
        + [L('p', 310, 550, [t]) for t in range(100, 400, 12)]
        + [L('q', 310, 550, range(420, 700, 12))]
    )
    assert fine({7: s}) == [7]


def test_a_page_with_much_text_the_check_leaves_out_is_not_judged():
    s = LEFT + RIGHT  # 1,200 characters
    assert fine({7: s}, {7: 300}) == [7] and fine({7: s}, {7: 301}) == []
    assert fine({7: s + [R('t', 50, 710, 550, 760, n=300, table=True)]}) == [7]
    assert fine({7: s + [R('t', 50, 710, 550, 760, n=300, table=True)]}, {7: 1}) == []


# in_columns: a page's printed lines, in the order they are read
def chars(text, x0, top, w=5, tag=None):
    """Characters w wide on a line of 10-point type; '~' is a gap of 20 points."""
    out, x = [], x0
    for t in text:
        if t == '~':
            x += 20
            continue
        out.append({'text': t, 'x0': x, 'x1': x + w, 'top': top, 'bottom': top + 10, 'size': 10, 'mcid': tag})
        x += w
    return out


def read(rows, bs, *a):
    return [''.join(c['text'] for c in r).strip() for r in ro.in_columns(rows, bs, *a)]


def two(k):
    return chars(f'left {k}', 50, 100 + 12 * k) + chars(f'right {k}', 310, 100 + 12 * k)


TWO = ro.blocks([R('l', 50, 100, 290, 130), R('l2', 50, 136, 290, 400), R('r', 310, 100, 550, 400)])[0]


def test_the_lines_of_a_page_in_columns_are_read_down_one_column_then_the_next():
    assert read([two(0), two(1), two(2)], TWO) == ['left 0', 'left 1', 'left 2', 'right 0', 'right 1', 'right 2']
    assert read([two(0), two(1)], TWO[2:] + TWO[:2]) == [
        'right 0',
        'right 1',
        'left 0',
        'left 1',
    ]  # tagged the wrong way round, and it shows
    one = ro.blocks([R('a', 60, 100, 550, 250), R('b', 60, 260, 550, 400), R('c', 60, 410, 550, 700)])[0]
    assert ro.in_columns([two(0), two(1)], one) == [two(0), two(1)]


def test_a_line_above_the_columns_comes_first_and_keeps_its_page_number():
    head = lambda s, x=50: chars(s, x, 60)
    assert read([head('The harbor road'), two(0)], TWO) == ['The harbor road', 'left 0', 'right 0']
    assert read([head('12', 540), two(0)], TWO)[0] == '12'  # over the right column alone
    assert read([head('The harbor road, a book~~~~~~~~~12'), two(0)], TWO)[0] == 'The harbor road, a book12'
    assert read([head('a short entry of the index in the first column~next')], TWO) == [
        'a short entry of the index in the first column',
        'next',
    ]  # two short lines, one of each column


def test_a_page_number_beside_the_last_line_stays_with_it():
    last = chars('left 9', 50, 390) + chars('12', 320, 390)
    assert read([two(0), last, two(24)], TWO)[1:3] == ['left 9', 'left 24'] and read([two(0), last], TWO) == [
        'left 0',
        'right 0',
        'left 912',
    ]


def test_the_entries_of_a_contents_page_keep_their_numbers():
    """The page numbers of a contents page can be one tag, a column of its own: each stays on its entry's line."""
    rows = [chars(f'Harbor {k}', 50, 100 + 12 * k) + chars(str(k + 10), 320, 100 + 12 * k) for k in range(3)]
    assert read(rows, TWO, True) == ['Harbor 010', 'Harbor 111', 'Harbor 212']
    low = [
        chars('Harbor', 50, 100),
        chars('10', 320, 104),
        chars('Island', 50, 112),
        chars('11', 320, 116),
    ]  # each number a line of its own, a little lower
    assert read(low, TWO, True) == ['Harbor', '10', 'Island', '11']


def test_the_rows_of_a_table_are_not_cut():
    rows = [chars('cell', 50, 112, tag=3) + chars('other', 310, 112, tag=3), two(3)]
    assert (
        read(rows, TWO, False, lambda c: c['mcid'] == 3) == ['cellother', 'left 3', 'right 3']
        and read(rows, TWO)[1] == 'left 3'
    )


def test_the_run_a_contents_entrys_page_number_starts_in():
    n = ro.entry_number
    assert (
        n(['Harbor', 'Ann Marsh', '3', '1 ']) == 2
        and n(['Harbor', ' . . . ', 'Ann Marsh', ' xii', ' ']) == 3
        and n(['Harbor', ' . . . ', ' xii']) == 1
    )
    assert n(['31', 'Harbor', 'Ann Marsh']) is None and n(['31']) is None and n([' ', '31']) is None and n([]) is None


def test_block_groups_the_runs_of_a_paragraph_and_of_a_list():
    p = ro.block(None, 'P', 'p1')
    assert p == ('p1', 'P') and ro.block(p, 'Span', 's') == p and ro.block(p, 'BibEntry', 'b')[0] == 'b'
    l = ro.block(None, 'L', 'l1')
    li = ro.block(l, 'LI', 'li')
    assert li == l and ro.block(li, 'LBody', 'lb') == l and ro.block(l, 'Table', 't') == ('t', 'Table')
