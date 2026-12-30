"""Where a joined word begins and ends in the finished PDF (lib/noroomwords.py, lib/apply_spoken.py op_split_words), a piece of a printed web address
under a link that leads somewhere else, and what a link says of a line that is set tight. Made-up pages only (tests/hyphenpdf.py), veraPDF off.

    python -m pytest tests/test_split_word_edges.py -q
"""

import pikepdf
import pytest

from test_hyphens import apply_verify, spans
from test_link_names import add_links, contents, web
from test_noroomwords import page, space, words
from test_split_words import check


def covered(path):
    """[(the spoken text, the text drawn in it)] of each joined word of the page, read from its content."""
    found, inside = {}, None
    with pikepdf.open(path) as pdf:
        spoken = {
            int(kid): str(tag.ActualText)
            for tag in pdf.objects
            if isinstance(tag, pikepdf.Dictionary) and tag.get('/S') == '/Span' and '/ActualText' in tag
            for kid in (tag.K if isinstance(tag.K, pikepdf.Array) else [tag.K])
            if isinstance(kid, int)
        }
        for x in pikepdf.parse_content_stream(pdf.pages[0]):
            op = str(x.operator)
            if op == 'BDC':
                inside = int(x.operands[1].get('/MCID', -1))
            elif op == 'EMC':
                inside = None
            elif op in ('Tj', 'TJ') and inside in spoken:
                parts = x.operands[0] if op == 'TJ' else [x.operands[0]]
                text = ''.join(str(part) for part in parts if isinstance(part, pikepdf.String))
                found[inside] = found.get(inside, '') + text
    return [(spoken[mcid], text) for mcid, text in sorted(found.items())]


@pytest.mark.parametrize(
    'moved, after',
    [
        ('-931', 'Points here.'),
        ('-300', 'Points here.'),
        ('-130', 'case here.'),
        ('-5000', '12'),
        ('9000', 'Points here.'),
    ],
    ids=['another column', 'a wide space', 'a narrow one', 'a page number', 'drawn further back'],
)
def test_the_word_of_the_next_column_is_not_in_the_joined_one(tmp_path, moved, after):
    """No space character stands between them, so only the room on the page shows where the word ends."""
    piece = {'raw': [f'[(The Objective specifi ) 278 (c) {moved} ({after})] TJ']}
    out, log, ver = apply_verify(tmp_path, page(tmp_path, piece))
    assert covered(out) == [('specific', 'specifi c')]
    assert log['split_words']['written'][0]['text'] == 'specifi c'
    check(log, ver, 1, words=1)


def test_a_word_after_one_that_is_placed_apart_begins_where_it_stands(tmp_path):
    piece = {'raw': ['[(The Objective) -12623 (Specifi ) 278 (c) -931 (Points here.)] TJ']}
    out, log, ver = apply_verify(tmp_path, page(tmp_path, piece))
    assert covered(out) == [('Specific', 'Specifi c')]
    check(log, ver, 1, words=1)


# ------------------------------------------------------------------ web addresses
PRINTED = 'https://example.org/licence'


@pytest.mark.parametrize(
    'to, joined',
    [
        (PRINTED, 1),
        ('https://example.org/Licence?from=book', 1),
        ('https://example.org/licen%20ce', 1),  # the same space, which the publisher's program took into the link
        ('https://example.org/different', 0),
        ('https://example.org/licence-old', 0),
        ('https://anotherexample.org/licence', 0),
    ],
    ids=[
        'the same',
        'more than is printed',
        'one with a space there',
        'another one',
        'another word after a hyphen',
        'another site',
    ],
)
@pytest.mark.parametrize('its_words', [True, False], ids=['in the tag of the link', 'under its area'])
def test_an_address_is_joined_when_its_link_leads_there(tmp_path, to, joined, its_words):
    """The link is the proof that the space isn't part of the address. Without it the word stays as printed, with the reason."""
    src = page(tmp_path, words('https://example.org/licen', space(0), 'ce'), {'text': ' for the poets here.'})
    add_links(src, [{'over': [0], 'to': web(to), 'alt': None, 'words': its_words}])
    out, log, ver = apply_verify(tmp_path, src)
    assert [text.strip() for text, *_ in spans(out)] == [PRINTED] * joined
    assert (log['split_words'].get('left') or {}) == ({} if joined else {'url': 1})
    check(log, ver, joined, words=1)


def test_an_address_that_a_line_end_cuts_at_a_hyphen_is_joined(tmp_path):
    """The next line prints the rest of the link's address, so the first line is a piece of it."""
    address = words('https://example.org/licen', space(0), 'ce')
    src = page(tmp_path, {'text': 'The poets wrote at '}, address, 'NL', {'text': '-old for the poets.'})
    add_links(src, [{'over': [1, 2], 'to': web('https://example.org/licence-old'), 'alt': None, 'words': True}])
    out, log, ver = apply_verify(tmp_path, src)
    assert [text.strip() for text, *_ in spans(out)] == [PRINTED]
    check(log, ver, 1, words=1)


# ------------------------------------------------------------------ what a link says
def named(tmp_path, *pieces, over):
    """What a link in running text says, when the runs `over` are its words."""
    src = page(tmp_path, *pieces)
    add_links(src, [{'over': over, 'to': web('https://example.org/hall'), 'alt': None, 'words': True}])
    return contents(apply_verify(tmp_path, src)[0])


def test_a_link_on_a_line_set_tight_keeps_its_words_apart(tmp_path):
    assert named(tmp_path, words('See', space(0.03), 'also', space(0.03), 'farming'), over=[0]) == ['See also farming']


def test_the_whole_line_tells_what_a_space_in_a_link_is(tmp_path):
    """The link has only a part of the line. The other spaces of the line are wide ones, so the narrow one is inside a word."""
    pieces = {'text': 'We went to the '}, words('Resist', space(0), 'ance Hall'), {'text': ' of the poets.'}
    assert named(tmp_path, *pieces, over=[1]) == ['Resistance Hall']


def test_a_line_set_tight_beside_a_link_of_two_words(tmp_path):
    pieces = words('Fish,', space(0.03)), words('See', space(0.03), 'also'), words(space(0.03), 'farming')
    assert named(tmp_path, *pieces, over=[1]) == ['See also']
