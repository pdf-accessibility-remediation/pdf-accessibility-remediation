"""The spaces in a link's name: a space that takes no room on the page is left out, a line change is read as a space except inside a web address
(lib/linknames.py readable), and a heading's own link says the heading's accepted spoken text where only the spaces differ (lib/apply_links.py
space_heading_links). Made-up characters and books only."""

import pickle
import re
import types

import pikepdf
import pytest

from lib import apply_links, linknames, linksentence, plpages
from test_hyphens import apply_verify
from test_link_names import OBJ, Q, add_links, book, contents, is_el, kids, page, web
import hyphenpdf

N = pikepdf.Name
SIZE = 10.0


def line(text, x=100.0, top=100.0, size=SIZE, room=None, wide=0.5, **more):
    """Characters side by side, each `wide` of the type size, a space 0.25 of it. room: {the place of a space: the gap that it leaves between the
    characters beside it, in parts of the type size}: the text after it is moved there, as a file does that moves back over its space."""
    out = []
    for at, letter in enumerate(text):
        width = (0.25 if letter.isspace() else wide) * size
        out.append(
            {'text': letter, 'x0': x, 'x1': x + width, 'top': top, 'bottom': top + size, 'size': size, 'upright': True}
            | more
        )
        x += width
        if room and at in room:
            x = max(char['x1'] for char in out if char['text'].strip()) + room[at] * size
    return out


# ------------------------------------------------------------------ a space without room
def silent(chars, said='\u00ad'):
    """The same characters, each space marked by the publisher as one that isn't read."""
    return [char | {'spoken': (1, said)} if char['text'].isspace() else char for char in chars]


@pytest.mark.parametrize(
    'chars, says',
    [
        (line('Acknowl edgments', room={7: 0.0}), 'Acknowledgments'),
        (line('the J apanese Empire', room={5: 0.03}), 'the Japanese Empire'),
        (line('Resist ance', room={6: -0.05}), 'Resistance'),
        (line('https:// history . state . gov', room={8: 0, 16: 0, 18: 0, 24: 0, 26: 0}), 'https://history.state.gov'),
        (line('A part'), 'A part'),
        (line('A part', room={1: 0.062}), 'A part'),  # a real space on a line set tight
        (silent(line('Chris tian', room={5: 0.05})), 'Christian'),  # the widest that a file left inside a word, marked
        (silent(line('War,’ ” he', room={5: 0.05}), '\u200a'), 'War,’” he'),
        (line('See also farming', room={3: 0.049, 8: 0.054}), 'See also farming'),  # two words on a line set tight
        (line('7–8, 36', room={4: 0.044}), '7–8, 36'),
        (line('Lang system', room={4: 0.0457}), 'Lang system'),
        (silent(line('Lang system', room={4: 0.0457}), 'x'), 'Lang system'),  # another spoken text marks nothing
        (line('J  apanese', room={2: 0.0}), 'Japanese'),
        (line(' Preface '), ' Preface '),
        (line('J apanese', room={1: 0.0}, upright=False), 'J apanese'),
        (line('one two')[:4] + line('two', x=60, top=100), 'one two'),
    ],
)
def test_a_space_without_room_is_left_out(chars, says):
    assert linknames.readable(chars) == says


@pytest.mark.parametrize(
    'text, room, says',
    [
        ('Kokinsh ū and Man’yō shū', {7: 0.0}, 'Kokinshū and Man’yō shū'),
        ('Ko ʻ olau', {2: 0.0, 4: 0.0}, 'Koʻolau'),
        ('Hawaiʻi Kai', None, 'Hawaiʻi Kai'),
        ('源氏 物語', None, '源氏 物語'),
        ('源氏 物語', {2: 0.0}, '源氏物語'),
        ('“Yes,” she said — twice?', None, '“Yes,” she said — twice?'),
        ('Asia– Latin', {5: 0.0}, 'Asia–Latin'),
    ],
)
def test_every_other_character_stays(text, room, says):
    assert linknames.readable(line(text, room=room)) == says


def test_a_mark_over_a_letter_ends_where_the_letter_ends():
    """The mark stands in the middle of a wide letter, so the gap is measured from the letter."""
    (wide,), (mark,) = line('w', wide=0.8), line('\u0300', x=104, wide=0)
    space, after = line(' ', x=108)[0], line('e', x=108.1)
    assert linknames.readable([wide, mark, space, *after]) == 'w\u0300e'
    assert linknames.readable([wide, mark, space, *line('e', x=110.5)]) == 'w\u0300 e'


# ------------------------------------------------------------------ a line change
def lines(*texts, **more):
    return [char for at, text in enumerate(texts) for char in line(text, top=100 + 12 * at, **more)]


@pytest.mark.parametrize(
    'chars, says',
    [
        (lines('Chapter Two', 'The Making'), 'Chapter Two The Making'),
        (lines('Chapter Two ', 'The Making'), 'Chapter Two The Making'),
        (lines('The Trans-', 'pacific'), 'The Trans-pacific'),
        (lines('源氏', '物語'), '源氏物語'),
        (lines('see https://example.org/a/', 'b.html'), 'see https://example.org/a/b.html'),
        (line('T', size=40) + line('he', x=121, top=100), 'The'),  # a large first letter
        (line('word') + line('12', x=120, top=98, size=6), 'word12'),  # a raised note number
        (lines('C', 'A', 'T'), 'CAT'),  # letters set one under another
        (line('end', page_number=1) + line('next', page_number=2), 'end next'),
    ],
)
def test_a_line_change_is_a_space(chars, says):
    assert linknames.readable(chars) == says


def test_a_web_address_on_two_lines_never_gets_a_space():
    chars = lines('https://example.org/working', '_paper_4.pdf')
    assert linknames.readable(chars, web=True) == 'https://example.org/working_paper_4.pdf'
    piece = lines('sites/default', '/files')  # an area that holds only the middle of an address
    assert linknames.readable(piece, web=True) == 'sites/default/files'


@pytest.mark.parametrize(
    'now, says',
    [
        ('Chapter Two The Mission, page 31', 'Chapter Two The Mission, page 31'),
        ('Chapter TwoThe Mission, page 31', 'The Mission, page 31'),
        ('Other Entry 30 The Mission, page 31', 'The Mission, page 31'),
        # words read from under the area never bring another line in
        ('Introduction The Mission 31', 'The Mission, page 31'),
    ],
)
def test_words_before_an_entry(now, says):
    assert linknames.with_own_words(now, 'The Mission, page 31') == says


@pytest.mark.parametrize(
    'now, spoken, new',
    [
        ('Un/ Knowing', 'Un/Knowing', 'Un/Knowing'),
        ('Chapter TwoThe Making', 'Chapter Two The Making', 'Chapter Two The Making'),
        ('Un/Knowing', 'Un/Knowing', None),
        ('CHAPTER TWO', 'Chapter Two', None),
        ('Un/ Knowing, 5', 'Un/Knowing', None),
        ('Koʻ olau', 'Ko‘olau', None),
        ('', '', None),
    ],
)
def test_only_the_spaces_may_differ(now, spoken, new):
    assert linknames.spaced_as(now, spoken) == new


# ------------------------------------------------------------------ in a book
BACK = '/Span <</ActualText <FEFF00AD>>> BDC'


@pytest.mark.parametrize(
    'piece, says',
    [
        ({'raw': ['(Acknowl) Tj', BACK, '( ) Tj', 'EMC', '[278 (edgments)] TJ']}, 'Acknowledgments'),
        ({'raw': ['[(in the J) 439 ( ) -93 (apanese Empire)] TJ']}, 'in the Japanese Empire'),
        # 0.055 of the type size is left: only the publisher's mark tells the word from two words
        ({'raw': ['(Weather Ser) Tj', BACK, '( ) Tj', 'EMC', '[223 (vice)] TJ']}, 'Weather Service'),
        ({'raw': ['(Weather Ser) Tj', '( ) Tj', '[223 (vice)] TJ']}, 'Weather Ser vice'),
        ({'text': 'A part of it'}, 'A part of it'),
        ({'texts': ['Chapter Two', 'NL', 'The Making']}, 'Chapter Two The Making'),
        ({'texts': ['The Trans-', 'NL', 'pacific World']}, 'The Trans-pacific World'),
    ],
)
@pytest.mark.parametrize('alt', [None, OBJ])
def test_a_link_in_a_book(tmp_path, piece, says, alt):
    link = {'over': [0], 'alt': alt, 'words': alt is None}
    _, alts, log, out = book(tmp_path, [piece, 'NL', {'text': 'Plain words after it', 'parent': 'Q'}], [link], Q)
    assert contents(out) == [says] and alts == [None]
    assert [x['name'] for x in log.get('links_named') or []] == ([] if alt is None else [says])


def test_the_kept_characters_know_which_spaces_are_marked(tmp_path):
    """Only a marked space, also after a helper process sent its page: a printed hyphen marked as a soft hyphen is no space."""
    piece = {'raw': ['(Ser) Tj', BACK, '( ) Tj', 'EMC', '[223 (vice )] TJ', BACK, '(-) Tj', 'EMC']}
    _, _, _, out = book(tmp_path, [piece], [{'over': [0], 'alt': None, 'words': True}])
    page_ = plpages.Pages(out).pages[0]
    for kept in (page_, pickle.loads(pickle.dumps(page_))):
        assert [(char['text'], char['unread']) for char in kept.chars if char['text'] in ' -'][:3] == [
            (' ', True),
            (' ', None),
            ('-', None),
        ]


def test_a_web_address_on_two_lines_in_a_book(tmp_path):
    address = 'https://example.org/working/paper.pdf'
    piece = {'texts': ['https://example.org/working/', 'NL', 'paper.pdf']}
    _, _, log, out = book(tmp_path, [piece], [{'over': [0], 'alt': None, 'words': True, 'to': web(address)}])
    assert contents(out) == [address] and log['link_descriptions'][0]['description'] is None


@pytest.mark.parametrize(
    'after', ['4. Another note stands here.', 'Saraf, Aditi. 2020. Another entry.', 'Almanac. 2014.']
)
def test_the_sentence_of_a_web_link_is_read_like_its_name(tmp_path, after):
    """The address has spaces without room, as the words before it do; the next note or entry begins right after it."""
    pieces = [
        {'raw': ['[(The J) 439 ( ) -93 (apanese Survey, 2nd ed., )] TJ']},
        {'raw': ['[(https://) 278 ( ) (two.) 278 ( ) (org/a)] TJ']},
        {'text': '.'},
        'NL',
        {'text': after},
    ]
    link = {'over': [1], 'at': 1, 'alt': None, 'words': True, 'to': web('https://two.org/a')}
    _, _, log, out = book(tmp_path, pieces, [link])
    assert (
        contents(out) == ['The Japanese Survey, 2nd ed.'] and log['link_descriptions'][0]['url'] == 'https://two.org/a'
    )


def test_a_note_that_only_points_to_its_address_goes_to_a_person(tmp_path):
    pieces = [{'text': 'See '}, {'text': 'https://two.org/a'}, {'text': '.'}, 'NL', {'text': '4. Another note.'}]
    link = {'over': [1], 'at': 1, 'alt': None, 'words': True, 'to': web('https://two.org/a')}
    _, _, log, out = book(tmp_path, pieces, [link])
    assert contents(out) == ['https://two.org/a'] and 'only points to it' in log['link_descriptions'][0]['why']


@pytest.mark.parametrize(
    'text, alone',
    [
        ('Accessed October 22, 2022.', True),
        ('Accessed Octo-ber 2, 2023.', True),
        ('See (accessed May 5, 2021).', True),
        ('See, last visited on the 12th of September 2018.', True),
        ('Online: (retrieved February 22, 2019).', True),
        ('April 17, 2020.', True),
        ('July 1995.', True),
        ('Video clip, accessed May 5, 2021.', False),
        ('Water Almanac, July 1995.', False),
        ('March of the Rivers, 2020.', False),
        ('LC record available at.', False),
        ('Please visit for more.', False),
        ('2020.', False),
        ('', False),
    ],
)
def test_a_sentence_that_says_no_more_than_a_date(text, alone):
    assert apply_links.only_a_date(text) is alone


@pytest.mark.parametrize(
    'before, after, says',
    [
        ('See ', ' (accessed May 5, 2021).', None),
        ('Online: ', ' (retrieved February 22, 2019).', None),
        ('Water Almanac, ', ' (accessed May 5, 2021).', 'Water Almanac, (accessed May 5, 2021).'),
    ],
)
def test_a_link_never_takes_a_date_alone_as_its_name(tmp_path, before, after, says):
    """The address stays the description, and the link is listed for a person with the reason."""
    pieces = [{'text': before}, {'text': 'https://two.org/a'}, {'text': after}]
    link = {'over': [1], 'at': 1, 'alt': None, 'words': True, 'to': web('https://two.org/a')}
    _, _, log, out = book(tmp_path, pieces, [link])
    row = log['link_descriptions'][0]
    assert contents(out) == [says or 'https://two.org/a'] and row['description'] == says
    assert ('only gives a date; a person must write' in row.get('why', '')) is (says is None)


def test_an_address_cut_after_its_beginning_counts_as_one_link():
    """verify.py's list of the links that say only an address: once for each address on a page, however its lines cut it."""

    def area(says, to='https://two.org/a'):
        return pikepdf.Dictionary(Contents=pikepdf.String(says), A=pikepdf.Dictionary(URI=pikepdf.String(to)))

    areas = [
        (1, area('https://')),  # the rest of it doesn't look like an address
        (1, area('two.org/a')),
        (2, area('https://', 'https://www.two.org/')),  # the rest does
        (2, area('www.two.org/', 'https://www.two.org/')),
        (3, area('https://two.org/zone/')),
        (3, area('paper.html')),
        (4, area('Two Rivers, https://two.org/a')),
        (5, pikepdf.Dictionary(Contents=pikepdf.String('https://two.org/a'))),  # it leads nowhere
        (5, pikepdf.Dictionary()),
    ]
    assert [(x['page'], x['contents']) for x in linknames.only_addresses(areas)] == [
        (1, 'https://'),
        (2, 'www.two.org/'),
        (3, 'https://two.org/zone/'),
        (5, 'https://two.org/a'),
    ]


def test_an_address_on_two_lines_is_said_once(tmp_path):
    """One area says the whole address and the other a piece of it. A tag without words takes its name from its areas: the piece adds nothing."""
    address = 'https://two.org/zone/paper.html'
    pieces = [{'text': f'{address} {address}'}, 'NL', {'text': 'zone/paper.html zone/paper.html', 'parent': 'Q'}]
    link = {'over': [[0], [1]], 'share': 0.5, 'to': web(address)}
    _, alts, _, out = book(tmp_path, pieces, [link], Q)
    assert alts == [address] and contents(out) == [address] * 2


def test_a_sentence_with_two_addresses_holds_no_piece_of_either(tmp_path):
    """Each address is cut by a line change with a space character; each link's area covers the first line of its own address."""
    pieces = [
        {'text': 'Water of Chile, '},
        {'text': 'https://one.org/zone/ '},
        'NL',
        {'text': 'chile.aspx'},
        {'text': '; Water of Peru, '},
        {'text': 'https://two.org/zone/ '},
        'NL',
        {'text': 'peru.aspx'},
        {'text': '.'},
    ]
    links = [
        {'over': [1], 'at': 1, 'alt': None, 'words': True, 'to': web('https://one.org/zone/chile.aspx')},
        {'over': [4], 'at': 4, 'alt': None, 'words': True, 'to': web('http://two.org/zone/peru.aspx')},
    ]
    _, _, _, out = book(tmp_path, pieces, links)
    assert contents(out) == ['Water of Chile, Water of Peru'] * 2


@pytest.mark.parametrize(
    'text, address, says',
    [
        ('https:// wp . me / p16', 'https://wp.me/p16-1gw', 'https://wp.me/p16'),
        ('- 1gw / a', 'https://wp.me/p16-1gw/a', '-1gw/a'),
        ('www . example.org', 'http://www.example.org', 'www.example.org'),
        ('https://wp.me/p16 -1gw (seen May 5).', 'https://wp.me/p16-1gw', 'https://wp.me/p16-1gw (seen May 5).'),
        ('- oral - history', 'https://example.org/race-and-oral-history', '-oral-history'),
        ('Annual Report', '', 'Annual Report'),
        ('Annual Report', 'https://example.org/AnnualReport', 'Annual Report'),
        ('J. Smith', 'https://example.org/j.smith', 'J. Smith'),
        ('https://other.org / a', 'https://example.org/a', 'https://other.org / a'),
    ],
)
def test_the_spaces_in_a_links_own_address(text, address, says):
    assert linknames.own_address(text, address) == says


@pytest.mark.parametrize(
    'address, text, found',
    [
        ('https://two.org/a', 'at http://two. org/a.', 'http://two. org/a'),
        ('https://two.org/a', 'two.org/a at https://two.org/a', 'https://two.org/a'),
        ('http://www.two.org', 'at www.two.org.', 'www.two.org'),
        ('www.two.org', 'at http://www.two.org.', 'http://www.two.org'),
        ('https://two.org/10.1215/-12-2-1', '7. https://two.org/10.1215/-12–2-1.', 'https://two.org/10.1215/-12–2-1'),
        ("https://two.org/men's", 'at https://two.org/men’s', 'https://two.org/men’s'),
        (
            'https://two.org/a?b=1',
            'at https://two.org/a?b\u200b=\u200b1\u200b,',
            'https://two.org/a?b\u200b=\u200b1\u200b',
        ),
    ],
)
def test_an_address_is_found_as_it_is_printed(address, text, found):
    assert re.search(linknames.address_in(address), text)[0] == found


# ------------------------------------------------------------------ the link of a heading with an accepted spoken text
PRINT, SPOKEN = 'Un/ Knowing the Area', 'Un/Knowing the Area'
HEAD = [{'text': PRINT, 'parent': 'H'}, 'NL', {'text': 'Plain words after it', 'parent': 'Q'}]
TAGS = {'H': {'S': 'H2'}, **Q}


def heading_book(tmp_path, link, change=None):
    """(the link's description, its alt text, the log) of a book whose heading gets the spoken text SPOKEN."""
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), HEAD, parents=TAGS)
    add_links(src, [{'over': [0], **link}])
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        heading = next(tag for tag in kids(pdf.Root.StructTreeRoot.K[0]) if is_el(tag) and tag.S == N.H2)
        order = {'actual_text': [{'obj': '{} {}'.format(*heading.objgen), 'text': SPOKEN}]}
        if change:
            change(pdf)
        pdf.save(src)
    out, log, _ = apply_verify(tmp_path, src, order)
    with pikepdf.open(out) as pdf:
        tag = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == N.Link)
        return contents(out)[0], str(tag.Alt) if '/Alt' in tag else None, log


@pytest.mark.parametrize(
    'link, outcome, alt',
    [
        ({'alt': OBJ}, 'whole', SPOKEN),  # the alt text is the name that this run gave the link
        ({'alt': None}, 'whole', None),
        ({'alt': None, 'words': True}, 'narrowed', None),
    ],
)
def test_the_link_of_a_heading_says_its_spoken_text(tmp_path, link, outcome, alt):
    says, alt_now, log = heading_book(tmp_path, link)
    assert [x['outcome'] for x in log['spoken_text']['items']] == [outcome]
    assert (says, alt_now) == (SPOKEN, alt)
    assert log['links_by_heading'] == [{'page': 1, 'was': PRINT, 'now': SPOKEN}]
    assert [x['name'] for x in log.get('links_named') or []] == ([SPOKEN] if alt else [])


@pytest.mark.parametrize(
    'link, says',
    [
        ({'alt': 'The chapter'}, PRINT),  # an alt text that the file had
        ({'alt': OBJ, 'share': 0.5}, None),  # a part of the heading
        ({'alt': None, 'words': True, 'to': web('https://example.org/')}, PRINT),
        ({'alt': None, 'over': [[0], [0]]}, PRINT),  # two areas
    ],
)
def test_another_link_in_a_heading_keeps_its_name(tmp_path, link, says):
    now, _alt, log = heading_book(tmp_path, link)
    assert 'links_by_heading' not in log and now != SPOKEN and (says is None or now == says)


# ------------------------------------------------------------------ every guard by itself, on a heading made by hand
def tag(pdf, kind, *inside, **more):
    return pdf.make_indirect(pikepdf.Dictionary(S=N('/' + kind), K=pikepdf.Array(inside), **more))


def made(monkeypatch, outcome):
    """A document with one heading, its link and the link's area, and the run as space_heading_links() finds it."""
    pdf = pikepdf.new()
    pdf.add_blank_page()
    text = pikepdf.String
    area = pdf.make_indirect(pikepdf.Dictionary(Subtype=N.Link, Contents=text(PRINT), Dest=text('there')))
    pdf.pages[0].obj.Annots = pikepdf.Array([area])
    objr = pikepdf.Dictionary(Type=N.OBJR, Obj=area)
    if outcome == 'whole':
        link = tag(pdf, 'Link', objr, Alt=text(PRINT))
        heading = tag(pdf, 'H2', 0, link, ActualText=text(SPOKEN))
    else:
        link = tag(pdf, 'Link', tag(pdf, 'Span', 0, ActualText=text('Un/Knowing')), 1, objr, Alt=text(PRINT))
        heading = tag(pdf, 'H2', link)
    top = tag(pdf, 'Document', heading)
    item = {'obj': 'it', 'outcome': outcome, 'spoken': SPOKEN, 'groups': [{'spoken': 'Un/Knowing'}]}
    run = types.SimpleNamespace(
        log={},
        pages=pdf.pages,
        eff_pg={},
        SPOKEN={'items': [item]},
        _SP_EL={'it': heading},
        LINK_SAID=[(1, area, PRINT, [])],
        LINK_PLACES={area.objgen: (2, 'Fit')},
        NAMED_LINKS={link.objgen: (link, {'page': 1, 'name': PRINT, 'from': 'target'})},
    )

    def under(_run, node):
        return [node.K[i] for i in range(len(node.K))]

    def every(_run, node=None, above=None):
        node = node or top
        mine = [(node, above)] if above is not None else []
        return mine + [x for kid in under(run, node) if is_el(kid) for x in every(run, kid, node)]

    def runs(_run, node, _page=None):
        found = []
        for kid in under(run, node):
            found += runs(run, kid) if is_el(kid) else [(1, None, int(kid))] if isinstance(kid, int) else []
        return found

    def reindex(_run):
        run.parent_of = {kid.objgen: above for kid, above in every(run)}

    for name, stand_in in {
        'kids': under,
        'is_elem': lambda _run, kid: is_el(kid),
        'is_objr': lambda _run, kid: isinstance(kid, pikepdf.Dictionary) and kid.get('/Type') == N.OBJR,
        'all_elems': every,
        'desc_runs': runs,
        'reindex': reindex,
        'live_types': lambda _run: str,
        'link_target': lambda _run, a: 2 if '/Dest' in a else None,
        'dest_place': lambda _run, a: (2, 'Fit') if a.Dest == 'there' else (3, 'Fit'),
        'ok': lambda *a: None,
    }.items():
        monkeypatch.setattr(apply_links, name, stand_in)
    run.bind = lambda function: function
    return types.SimpleNamespace(pdf=pdf, run=run, top=top, heading=heading, link=link, area=area, objr=objr, item=item)


@pytest.mark.parametrize('outcome', ['whole', 'narrowed'])
def test_the_made_heading_gives_its_spaces_to_its_link(monkeypatch, outcome):
    m = made(monkeypatch, outcome)
    apply_links.space_heading_links(m.run)
    assert str(m.area.Contents) == str(m.link.Alt) == m.run.NAMED_LINKS[m.link.objgen][1]['name'] == SPOKEN


def test_an_absent_alt_text_stays_absent(monkeypatch):
    m = made(monkeypatch, 'whole')
    del m.link['/Alt']
    m.run.NAMED_LINKS.clear()
    apply_links.space_heading_links(m.run)
    assert str(m.area.Contents) == SPOKEN and '/Alt' not in m.link


def put(holder, key, value):
    holder[key] = value


ANY = {
    'a name that this run did not write': lambda m: m.run.LINK_SAID.clear(),
    'another alt text': lambda m: put(m.link, '/Alt', 'The chapter'),
    'an alt text that this run did not write': lambda m: m.run.NAMED_LINKS.clear(),
    'a name from another source': lambda m: m.run.NAMED_LINKS[m.link.objgen][1].update({'from': 'address'}),
    'a part of the heading': lambda m: put(m.area, '/Contents', 'Un/ Knowing'),
    'other letters': lambda m: put(m.area, '/Contents', 'UN/ KNOWING THE AREA'),
    'a web address': lambda m: (m.area.__delitem__('/Dest'), put(m.area, '/A', pikepdf.Dictionary(S=N.URI))),
    'a target of two kinds': lambda m: put(m.area, '/A', pikepdf.Dictionary(S=N.GoTo)),
    'a script beside the target': lambda m: put(m.area, '/AA', pikepdf.Dictionary()),
    'another target than before': lambda m: put(m.area, '/Dest', 'elsewhere'),
    'two areas': lambda m: m.link.K.append(pikepdf.Dictionary(m.objr)),
    'two links': lambda m: m.heading.K.append(tag(m.pdf, 'Link')),
    'the area under another tag too': lambda m: m.top.K.append(tag(m.pdf, 'Span', pikepdf.Dictionary(m.objr))),
    'the area on two pages': lambda m: put(m.pdf.add_blank_page().obj, '/Annots', pikepdf.Array([m.area])),
    'a picture': lambda m: m.heading.K.append(tag(m.pdf, 'Figure')),
    'a contents list inside': lambda m: m.heading.K.append(tag(m.pdf, 'TOC')),
    'a contents entry around it': lambda m: put(m.top, '/K', pikepdf.Array([tag(m.pdf, 'TOCI', m.heading)])),
    'no heading any more': lambda m: put(m.heading, '/S', N.P),
    'a heading that is gone': lambda m: put(m.top, '/K', pikepdf.Array([])),
    'two readings': lambda m: m.run.SPOKEN['items'].append(dict(m.item)),
    'a refused reading': lambda m: m.item.update(outcome='removed'),
    'a spoken text on the link': lambda m: put(m.link, '/ActualText', SPOKEN),
}
WHOLE = {'another spoken text by now': lambda m: put(m.heading, '/ActualText', 'Un/Knowing  the Area')}
NARROWED = {
    'a piece that was taken back': lambda m: put(m.link.K[0], '/ActualText', ''),
    'a piece with another text': lambda m: put(m.link.K[0], '/ActualText', 'Un/ Knowing'),
    'a missing piece': lambda m: m.item['groups'].append({'spoken': 'the Area'}),
    'words beside the link': lambda m: m.heading.K.append(2),
    'a spoken text on the heading': lambda m: put(m.heading, '/ActualText', SPOKEN),
}


@pytest.mark.parametrize(
    'outcome, change',
    [
        pytest.param(outcome, change, id=f'{outcome}: {why}')
        for outcome, cases in (('whole', ANY | WHOLE), ('narrowed', ANY | NARROWED))
        for why, change in cases.items()
    ],
)
def test_every_other_link_keeps_its_name(monkeypatch, outcome, change):
    m = made(monkeypatch, outcome)
    change(m)
    was = str(m.area.Contents), str(m.link.get('/Alt', ''))
    apply_links.space_heading_links(m.run)
    assert (str(m.area.Contents), str(m.link.get('/Alt', ''))) == was and 'links_by_heading' not in m.run.log


# ------------------------------------------------------------------ where the sentence around an address begins and ends
def cut(text, whole=False):
    """The sentence of the text that holds <own>; <other> is the address of another link."""
    text = text.replace('<own>', linksentence.OWN).replace('<other>', 'https://one.org/a')
    said = linksentence.sentence(linksentence.without_others(text, ['https://one.org/a']), whole)
    return ' '.join(said.replace(linksentence.OWN, '<own>').split())


@pytest.mark.parametrize(
    'text, says',
    [
        # an address that is taken out is no end of a sentence
        (
            'First. Letters 25 (2010): 14–44. <other> (part 1); and <own> (part 2). Next one.',
            'Letters 25 (2010): 14–44. (part 1); and <own> (part 2).',
        ),
        ('First. Letters 25. <own> (part 1); and <other> (part 2). Next.', 'Letters 25. <own> (part 1); and (part 2).'),
        ('Maps of Chile, <other>. 9. Maps of Peru, <own>. 10. Next.', 'Maps of Peru, <own>.'),
        # an initial is none either, in front of the address and after it
        ('First. See also John T. Woolley, <own>. Next.', 'See also John T. Woolley, <own>.'),
        (
            'Films, see J. C. Lamster, <own>, and H. J. A. Sanders, Tides. Next.',
            'Films, see J. C. Lamster, <own>, and H. J. A. Sanders, Tides.',
        ),
        ('First. Nelson, H. N. “Harbors.” In Tides, <own>.', 'Nelson, H. N. “Harbors.” In Tides, <own>.'),
        # a capital letter of any alphabet, also with its macron as a character of its own or an ʻokina in front of it
        ('First. See Ā. Smith, <own>. Next.', 'See Ā. Smith, <own>.'),
        ('First. See Ō. Smith, <own>, and Ū. K. Ito, Tides. Next.', 'See Ō. Smith, <own>, and Ū. K. Ito, Tides.'),
        ('First. See A\u0304. Smith, <own>. Next.', 'See A\u0304. Smith, <own>.'),
        ('First. See J. ʻĪ. Smith, <own>. Next.', 'See J. ʻĪ. Smith, <own>.'),
        # but one small letter, or the last letter of a word, is no initial
        ('See map ā. Smith, Tides, <own>.', 'Smith, Tides, <own>.'),
        ('Seen by NĀ. Smith, Tides, <own>.', 'Smith, Tides, <own>.'),
        # but the number of the next note is
        ('Seen from Plate A. 12. Water of Peru, <own>.', 'Water of Peru, <own>.'),
        ('Seen from Plate Ā. 12. Water of Peru, <own>.', 'Water of Peru, <own>.'),
        ('Water of Peru, <own>, by Ito A. 13. Next.', 'Water of Peru, <own>, by Ito A.'),
        # words quoted from the middle of a sentence end it, a title does not
        ('He found “no such areas.” U.S. Office, Tides, <own>.', 'U.S. Office, Tides, <own>.'),
        ('Ito, “The Tides.” In Boats, <own>.', 'Ito, “The Tides.” In Boats, <own>.'),
        # also a title that begins with a small letter
        (
            'First. Ito, Ann. “e-Government in Asia.” Journal of Tides 3 (2001), <own>. Next.',
            '“e-Government in Asia.” Journal of Tides 3 (2001), <own>.',
        ),
        ('First. Ito, Ann, “van Gogh at Sea.” Tides, <own>.', 'Ito, Ann, “van Gogh at Sea.” Tides, <own>.'),
        ('Ito, Ann. 2001. “iPhone Tides.” Boats, <own>.', '“iPhone Tides.” Boats, <own>.'),
        ('It is the “Warm Pacific.” See Ann B. Ito, Tides, <own>.', 'See Ann B. Ito, Tides, <own>.'),
        ('Ito, “The Tides.” See <own>.', 'Ito, “The Tides.” See <own>.'),
    ],
)
def test_the_sentence_around_an_address(text, says):
    assert cut(text) == says


def test_a_caption_is_taken_whole():
    assert cut('A map. Tides, <other> (left). Boats, <own>.', whole=True) == 'A map. Tides, (left). Boats, <own>.'


def test_two_links_of_one_reference_have_the_same_name(tmp_path):
    """The first address stands right before a bracket: once it is taken out, a period stands there."""
    pieces = [
        {'text': 'Ito, J. K. "Letters from the Harbor." Tides 25 (2010): 14-44, and 27 (2011): 53-96. '},
        {'text': 'https://one.org/a'},
        {'text': ' (part 1); and '},
        {'text': 'https://two.org/b'},
        {'text': ' (part 2).'},
    ]
    links = [
        {'over': [1], 'at': 1, 'alt': None, 'words': True, 'to': web('https://one.org/a')},
        {'over': [3], 'at': 3, 'alt': None, 'words': True, 'to': web('https://two.org/b')},
    ]
    _, _, _log, out = book(tmp_path, pieces, links)
    whole = (
        'Ito, J. K. "Letters from the Harbor." Tides 25 (2010): 14-44, and 27 (2011): 53-96. (part 1); and (part 2).'
    )
    assert contents(out) == [whole, whole]
