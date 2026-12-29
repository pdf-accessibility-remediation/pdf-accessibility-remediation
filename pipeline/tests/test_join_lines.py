"""#227: a title of several lines, one paragraph for each, is one heading; and an H1 that can't go into the book's title is no second one
(lib/joinheads.py, apply.py's op_join). Made-up books only."""

import dataclasses

import pikepdf
import pytest

from lib import headcover, joinheads
from test_band_rules import apply, book
from test_band_whole_lines import report
from test_joinheads import piece, planned
from test_table_kids import E, case, elems

BIG = ('Caslon', 21.0)
WORDS = ('Harbors, Boats,', 'and Weather among', 'Island Towns, Old', 'Markets, and Sailors')


def printed(name, at, words, kind='P', look=BIG, top=None):
    """One line of a title: lines of 21 points, 24 points apart."""
    top = 100 + 24 * at if top is None else top
    return dataclasses.replace(piece(name, at, kind, text=words), look=look, box=(72, top, 300, top + 21))


def title(count=4):
    return [printed(f'line{i}', i, words, 'P' if i else 'H2') for i, words in enumerate(WORDS[:count])]


def into_title(*names):
    return [(name, 'line0') for name in names]


# ------------------------------------------------------------------ a title of several lines
def test_four_lines_of_one_title_are_one_heading():
    assert planned(into_title('line1', 'line2', 'line3'), *title()) == (
        {'line0': ((), ('line1', 'line2', 'line3'))},
        [],
    )


def test_the_order_of_the_pairs_makes_no_difference():
    assert planned(into_title('line3', 'line1', 'line2'), *title()) == (
        {'line0': ((), ('line1', 'line2', 'line3'))},
        [],
    )


def test_a_line_whose_neighbor_is_not_named_is_not_reached():
    assert planned(into_title('line1', 'line3'), *title()) == ({'line0': ((), ('line1',))}, [joinheads.BETWEEN])


BODY = 'On a hot summer day the boats came in'


@pytest.mark.parametrize(
    'after, why',
    [
        (printed('body', 2, BODY, look=None), joinheads.BETWEEN),  # as large as the book's text
        (printed('body', 2, BODY, look=('Caslon', 12.0)), joinheads.BETWEEN),
        (printed('body', 2, BODY, look=('Garamond', 21.0)), joinheads.BETWEEN),
        (printed('body', 2, BODY, top=230), joinheads.BETWEEN),  # printed alike, but further down
        (printed('body', 2, BODY, top=160), joinheads.BETWEEN),  # and closer than the lines of the title
        (printed('body', 2, 'The boats came in. It rained all day'), joinheads.PROSE),
        (printed('body', 2, 'It rained all day.'), joinheads.PROSE),
        (printed('body', 2, 'by Ann Example'), joinheads.AUTHOR),
        (printed('body', 2, '112'), joinheads.NUMBER),
        (dataclasses.replace(printed('body', 2, BODY), parent='section'), joinheads.APART),
        (dataclasses.replace(printed('body', 2, BODY), box=None), joinheads.BETWEEN),
    ],
    ids=[
        'the text',
        'smaller',
        'another font',
        'further down',
        'too close',
        'two sentences',
        'a sentence',
        'a byline',
        'a number',
        'another part of the tree',
        'no place',
    ],
)
def test_what_follows_a_title_of_two_lines_stays_out(after, why):
    assert planned(into_title('line1', 'body'), *title(2), after) == ({'line0': ((), ('line1',))}, [why])


def test_another_tag_between_them_still_stops_a_line():
    pieces = [*title(2), printed('other', 2, 'Untold'), printed('line3', 3, WORDS[3])]
    assert planned(into_title('line1', 'line3'), *pieces) == ({'line0': ((), ('line1',))}, [joinheads.BETWEEN])


def test_a_title_never_grows_past_the_longest_one():
    lines = [
        printed(f'line{i}', i, 'some words of a very long title that goes on', 'P' if i else 'H2') for i in range(6)
    ]
    joins, refused = planned(into_title(*(f'line{i}' for i in range(1, 6))), *lines)
    assert joins == {'line0': ((), ('line1', 'line2', 'line3'))}  # 10 words each
    assert refused == [joinheads.BETWEEN] * 2


def across(*places):
    """The four lines of a title, each from one x to another."""
    return [
        dataclasses.replace(line, box=(left, line.box[1], right, line.box[3]))
        for line, (left, right) in zip(title(), places)
    ]


@pytest.mark.parametrize(
    'places',
    [
        [(150, 460), (190, 420), (100, 510), (270, 340)],
        [(72, 300), (100, 320), (100, 290), (100, 180)],
        [(72, 300), (72, 330), (72, 310), (72, 110)],
        [(72, 300), (110, 330), (150, 360), (190, 400)],
    ],
    ids=['centered', 'indented', 'a short last line', 'each line further in'],
)
def test_a_title_set_as_one_block_is_one_heading(places):
    assert planned(into_title('line1', 'line2', 'line3'), *across(*places)) == (
        {'line0': ((), ('line1', 'line2', 'line3'))},
        [],
    )


@pytest.mark.parametrize('last', [(410, 540), (290, 420)], ids=['another column', 'hardly under the title'])
def test_a_line_beside_the_title_stays_out(last):
    """The first line reaches over both columns, but the one right before the last line doesn't."""
    pieces = across((72, 540), (72, 300), (72, 310), last)
    assert planned(into_title('line1', 'line2', 'line3'), *pieces) == (
        {'line0': ((), ('line1', 'line2'))},
        [joinheads.BETWEEN],
    )


def chars(size, font='AAAAAA+Caslon', text='Harbors'):
    return [{'text': c, 'size': size, 'fontname': font} for c in text]


def test_the_look_of_a_line():
    assert joinheads.look(chars(21.0), 12.0) == ('Caslon', 21.0)
    assert joinheads.look(chars(12.5), 12.0) is None
    assert joinheads.look(chars(21.0, text='  '), 12.0) is None
    assert joinheads.look([], 12.0) is None


# ------------------------------------------------------------------ the same in a PDF
def chapter(tmp_path, last, size=21, y=628, x=72, lefts=(72, 72, 72)):
    """A page with a title of three lines, a line `last` after them, and the text. Returns the path and the numbers of the first four tags."""
    lines = [(i, words, left, 700 - 24 * i, {'_size': 21}) for i, (words, left) in enumerate(zip(WORDS, lefts))]
    text = [
        (j + 10, f'Body text number {j} of the page, long enough to read.', 72, 560 - 20 * j, None) for j in range(8)
    ]
    path = book(
        str(tmp_path / 'chapter.pdf'),
        [[*lines, (3, last, x, y, {'_size': size}), *text]],
        [('H1', 1, [0]), *(('P', 1, [i]) for i in (1, 2, 3)), *(('P', 1, [j + 10]) for j in range(8))],
    )
    with pikepdf.open(path) as pdf:
        return path, [f'{k.objgen[0]} {k.objgen[1]}' for k in list(pdf.Root.StructTreeRoot.K[0].K)[:4]]


def joined(tmp_path, monkeypatch, last, **place):
    path, (first, *others) = chapter(tmp_path, last, **place)
    log, _out = apply(tmp_path, path, [], monkeypatch, join=[{'obj': o, 'into': first} for o in others])
    assert not log['failed']
    return log['joined'][-1]['reads'], [r['why'] for r in log['rejected']]


@pytest.mark.parametrize(
    'place',
    [{}, {'lefts': (235, 215, 227), 'x': 210}, {'lefts': (72, 100, 100), 'x': 100}],
    ids=['on one margin', 'centered', 'indented'],
)
def test_a_wrapped_title_of_four_paragraphs_is_read_as_one_heading(tmp_path, monkeypatch, place):
    reads, refused = joined(tmp_path, monkeypatch, WORDS[3], **place)
    assert reads.split() == ' '.join(WORDS).split()
    assert refused == []


@pytest.mark.parametrize(
    'last, place, why',
    [
        (BODY, {'size': 10}, joinheads.BETWEEN),
        (BODY, {'y': 600}, joinheads.BETWEEN),
        ('by Ann Example', {}, joinheads.AUTHOR),
        ('Other Column', {'x': 410}, joinheads.BETWEEN),
    ],
    ids=['the text', 'further down', 'a byline', 'another column'],
)
def test_the_line_after_a_wrapped_title_stays_a_paragraph(tmp_path, monkeypatch, last, place, why):
    reads, refused = joined(tmp_path, monkeypatch, last, **place)
    assert reads.split() == ' '.join(WORDS[:3]).split()
    assert refused == [why]


# ------------------------------------------------------------------ a second H1
def seconds(why, levels=(('title', 1), ('sub', 1), ('next', 2)), decided=(), gone=(), **changes):
    pieces = {'title': piece('title', 0, 'H1'), 'sub': dataclasses.replace(piece('sub', 1, 'H1'), **changes)}
    return joinheads.second_titles(
        [({'obj': 'sub', 'into': 'title'}, why)], pieces, list(levels), {}, set(gone), set(decided)
    )


@pytest.mark.parametrize(
    'why',
    [
        joinheads.APART,
        joinheads.BETWEEN,
        joinheads.AUTHOR,
        joinheads.PROSE,
        joinheads.LANGUAGE,
        'it holds more than its line',
    ],
)
def test_an_h1_that_can_not_go_into_the_title_is_text(why):
    assert seconds(why) == [('sub', 'title')]


@pytest.mark.parametrize('why', sorted(joinheads.NO_VERDICT))
def test_an_order_with_a_fault_of_its_own_changes_no_level(why):
    assert seconds(why) == []


@pytest.mark.parametrize(
    'case_',
    [
        {'levels': (('title', 2), ('sub', 1), ('next', 2))},  # it is the book's only H1
        {'levels': (('title', 0), ('sub', 1), ('next', 2))},  # the title becomes text or a contents entry
        {'levels': (('title', 1), ('sub', 0), ('next', 2))},
        {'levels': (('part', 2), ('sub', 1), ('title', 1), ('next', 1)), 'gone': ('title',)},
        {'decided': ('sub',)},
        {'kind': 'H2'},
    ],
    ids=['the only H1', 'a title that goes', 'no H1 in the end', 'a joined title', 'decided by name', 'an H2'],
)
def test_an_h1_that_stays(case_):
    assert seconds(joinheads.APART, **case_) == []


def test_two_lines_that_name_each_other_never_both_go():
    pieces = {'a': piece('a', 0, 'H1'), 'b': piece('b', 1, 'H1')}
    refused = [({'obj': 'a', 'into': 'b'}, joinheads.APART), ({'obj': 'b', 'into': 'a'}, joinheads.APART)]
    assert joinheads.second_titles(refused, pieces, [('a', 1), ('b', 1)], {}, set(), set()) == [('a', 'b')]


def cover(sub='H1'):
    """A title page: the subtitle stands in a part of the tree of its own."""
    return [
        E('H1', 'Title', at=(1, 80, 72)),
        E('Sect', 'front', E(sub, 'Sub', at=(1, 100, 72))),
        E('H2', 'Next', at=(2, 80, 72)),
    ]


def order(at, **more):
    return {'join': [{'obj': at['Sub'], 'into': at['Title']}], **more}


def test_the_subtitle_of_the_book_is_no_second_title(tmp_path):
    got, log, tags = case(tmp_path, cover(), lambda at: order(at, headings_kept=[at['Title']]), look=kinds)
    assert tags == {'Title': 'H1', 'Sub': 'P', 'Next': 'H2'}
    (row,) = log['made_text']
    assert (row['page'], row['text'], row['was'], row['how'], row['into']) == (1, 'Sub', 'H1', 'title', 'Title')
    assert [r['why'] for r in log['rejected']] == [joinheads.APART]


def all_types(pdf, _rolemap):
    """{the tag's name: its type} of every tag that prints a line."""
    return {
        str(el.T): str(el.S)[1:] for el in elems(pdf.Root.StructTreeRoot) if str(el.S) not in ('/Document', '/Sect')
    }


@pytest.mark.parametrize('rolemap', [None, {'P': 'P'}], ids=['no entry for P', 'an entry for P in the file'])
def test_a_new_level_for_every_paragraph_leaves_the_subtitle_text(tmp_path, rolemap):
    """review.md calls the subtitle ordinary text, so it is a P in the finished PDF. The book's own paragraph gets the new level."""
    tree = [*cover(), E('P', 'Own', at=(2, 100, 72))]
    _got, log, tags = case(
        tmp_path,
        tree,
        lambda at: order(at, headings_kept=[at['Title']], rolemap={'P': 'H3'}),
        rolemap=rolemap,
        look=all_types,
    )
    assert tags == {'Title': 'H1', 'Sub': 'P', 'Next': 'H2', 'Own': 'H3'}
    assert [(m['text'], m['was']) for m in log['made_text']] == [('Sub', 'H1')]
    assert bookmarks(tmp_path) == ['Title', 'Next', 'Own']


def bookmarks(tmp_path):
    """The titles of the result's bookmarks, from the top down."""

    def titles(items):
        return [title for item in items for title in (item.title, *titles(item.children))]

    with pikepdf.open(tmp_path / 'out.pdf') as pdf, pdf.open_outline() as outline:
        return titles(outline.root)


def test_a_caption_that_stays_in_its_table_gets_no_bookmark(tmp_path):
    """The file maps every Caption to a heading. A table's caption stays a caption all the same."""
    grid = E('Table', 'grid', E('Caption', 'Label', at=(2, 100, 72)), E('TR', 'line', E('TD', 'cell', at=(2, 120, 72))))
    _got, _log, tags = case(tmp_path, [*cover('H2'), grid], {}, rolemap={'Caption': 'H3'}, look=all_types)
    assert tags['Label'] == 'Caption'
    assert bookmarks(tmp_path) == ['Title', 'Sub', 'Next']


@pytest.mark.parametrize(
    'merges_into, end',
    [
        ('H2', {'Next': 'H2', 'Sub': 'H1'}),
        ('H3', {'Title': 'BookTitle', 'Next': 'H2', 'Sub': 'P'}),
    ],
    ids=['the title is merged away', 'the merge is refused'],
)
def test_a_subtitle_is_text_only_when_the_title_is_still_an_h1_after_the_merges(tmp_path, merges_into, end):
    tree = [
        E('BookTitle', 'Title', at=(1, 80, 72)),
        E('H2', 'Next', at=(1, 100, 72)),
        E('Sect', 'front', E('H1', 'Sub', at=(1, 120, 72))),
    ]
    merge = {'style': 'BookTitle', 'direction': 'next', 'with': [merges_into]}
    _got, log, tags = case(
        tmp_path, tree, lambda at: order(at, merges=[merge]), rolemap={'BookTitle': 'H1'}, look=kinds
    )
    assert tags == end
    assert [h['level'] for h in log['headings']].count(1) == 1


@pytest.mark.parametrize(
    'more, sub, end',
    [
        (lambda at: {'headings_kept': [at['Sub']]}, 'H1', {'Title': 'H1', 'Sub': 'H1', 'Next': 'H2'}),
        (lambda at: {'retype': [{'obj': at['Title'], 'type': 'P'}]}, 'H1', {'Title': 'P', 'Sub': 'H1', 'Next': 'H2'}),
        (lambda at: {}, 'H2', {'Title': 'H1', 'Sub': 'H2', 'Next': 'H2'}),
    ],
    ids=['kept by name', 'the title becomes text', 'an H2'],
)
def test_a_subtitle_that_keeps_its_level(tmp_path, more, sub, end):
    _got, log, tags = case(tmp_path, cover(sub), lambda at: order(at, **more(at)), look=kinds)
    assert tags == end
    assert 'made_text' not in log


def kinds(pdf, _rolemap):
    """{the tag's name: its type} of the lines."""
    out = {}

    def walk(el):
        for kid in el.K if isinstance(el.K, pikepdf.Array) else [el.K]:
            if isinstance(kid, pikepdf.Dictionary) and '/S' in kid:
                if str(kid.get('/T')) in ('Title', 'Sub', 'Next'):
                    out[str(kid.T)] = str(kid.S)[1:]
                walk(kid)

    walk(pdf.Root.StructTreeRoot)
    return out


def test_the_report_lists_the_subtitle_and_the_refused_pair(tmp_path):
    heads = [
        {'obj': f'{n} 0', 'style': 'H1', 'level': 'H1', 'page': 1, 'text': text}
        for n, text in ((7, 'Title'), (8, 'Sub'))
    ]
    log = {
        'made_text': [{'obj': '8 0', 'page': 1, 'text': 'Sub', 'was': 'H1', 'how': 'title', 'into': 'Title'}],
        'rejected': [{'op': 'join 8 0 into 7 0', 'why': joinheads.APART, 'page': 1}],
    }
    text, _record = report(
        tmp_path,
        [],
        log,
        digest={'headings': heads},
        run={'headings_left': []},
        order={'join': [{'obj': '8 0', 'into': '7 0'}], 'headings_kept': ['7 0']},
    )
    assert '| PDF 1 | Sub | H1 | a part of the title "Title" that could not be joined to it' in text
    assert joinheads.APART in text
    assert headcover.LEFT not in text
