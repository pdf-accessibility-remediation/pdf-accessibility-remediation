"""A link that prints only its web address says the book's sentence around it (lib/apply_links.py describe_url_links): the words in it are whole
where a line change or a soft hyphen cut them, no piece of the address is left in it, it never goes on in the next note or chapter, and the number in
the log is the number of rows in review.md. Made-up characters and books only.

    python -m pytest tests/test_url_link_fixes.py -q
"""

import pikepdf
import pytest

import hyphenpdf
from lib import apply_links, linknames, linksentence
from test_hyphens import apply_verify, spans
from test_link_names import OBJ, add_links, contents, web
from test_link_spacing import line, lines

SOFT, NUL = '\u00ad', '\x00'
DRAWN = {SOFT: '\x01', NUL: '\x02'}  # the codes that tried() gives to these characters in a made-up book's font
MEANING = b"""/CIDInit /ProcSet findresource begin 12 dict begin begincmap
1 begincodespacerange <00> <FF> endcodespacerange
2 beginbfchar <01> <00AD> <02> <0000> endbfchar
endcmap end end"""
SAID = 'links: URL-only description replaced by the sentence around it'
MORE = 'links: the same description for the rest of an address on another line'
SITE = 'https://two.org/a'


def drawn(piece):
    """A piece for hyphenpdf.build() with the codes of DRAWN."""
    if piece == 'NL':
        return piece
    text = piece['text']
    for char, code in DRAWN.items():
        text = text.replace(char, code)
    return {**piece, 'text': text}


def texts(*parts, **more):
    return [part if part == 'NL' else {'text': part, **more} for part in parts]


def on(place, to=SITE, **more):
    """A link on the piece at this place, with its words in the link's tag."""
    return {'over': [place], 'at': place, 'alt': None, 'words': True, 'to': web(to)} | more


def tried(tmp_path, pieces, links, parents=None, env=None):
    """(what each link says, the log, the result's path)"""
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), [drawn(piece) for piece in pieces], parents=parents)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.pages[0].obj.Resources.Font.F1.ToUnicode = pdf.make_stream(MEANING)
        pdf.save(src)
    out, log, _ = apply_verify(tmp_path, add_links(src, links), env=env)
    return contents(out), log, out


def around(tmp_path, *before, after='.', to=SITE, env=None):
    """tried() for one address with text before and after it."""
    first = texts(*before)
    return tried(tmp_path, [*first, *texts(to, after)], [on(len(first) - first.count('NL'), to)], env=env)


def every_name(path):
    """All text that a link, or its tag, can say."""
    with pikepdf.open(path) as pdf:
        return [
            str(thing[key])
            for thing in pdf.objects
            if isinstance(thing, pikepdf.Dictionary)
            and (str(thing.get('/Subtype')) == '/Link' or str(thing.get('/S')) == '/Link')
            for key in ('/Contents', '/Alt', '/ActualText')
            if key in thing
        ]


def counted(log):
    """The number in the log, which has to be the number of rows that review.md lists with a description."""
    rows = [row for row in log['link_descriptions'] if row['description'] and not row.get('how')]
    assert log['applied'].get(SAID, 0) == len(rows)
    return len(rows)


# ------------------------------------------------------------------ (a) words that a line change cuts
def test_a_word_that_the_hyphen_step_joins_is_whole_in_the_name(tmp_path):
    said, log, out = around(tmp_path, 'Water Almanac, 3 Janu-', 'NL', 'ary 2020, ')
    assert said == ['Water Almanac, 3 January 2020'] and spans(out)[0][0] == 'January'
    assert log['link_descriptions'][0]['description'] == said[0] and counted(log) == 1


def test_a_pair_that_was_not_written_keeps_its_hyphen(tmp_path):
    """The page's hyphens fail their check, so a reader still says "Janu-ary", and the name says it as the page does."""
    env = {'APPLY_TEST_HYPHEN_FAIL_PAGE': '1'}
    said, log, out = around(tmp_path, 'Water Almanac, 3 Janu-', 'NL', 'ary 2020, ', env=env)
    assert said == ['Water Almanac, 3 Janu-ary 2020'] and not spans(out) and counted(log) == 1


@pytest.mark.parametrize(
    'first, second, says',
    [
        ('A guide to self-', 'care, ', 'A guide to self-care'),
        ('The first twenty-', 'one islands, ', 'The first twenty-one islands'),
        ('Notes on the Asia-', 'Pacific, ', 'Notes on the Asia-Pacific'),
        ('Tides of 1998-', '1999 at Port Blue, ', 'Tides of 1998-1999 at Port Blue'),
    ],
)
def test_a_hyphen_that_the_book_keeps_stays(tmp_path, first, second, says):
    assert around(tmp_path, first, 'NL', second)[0] == [says]


def test_only_the_joined_word_changes(tmp_path):
    """One sentence with a joined word and a compound, and an address that holds both words: it stays as it was."""
    uri = 'https://two.org/self-care-janu-ary'
    said, _log, out = around(tmp_path, 'A self-care almanac, Janu-', 'NL', 'ary 2020, ', to=uri)
    assert said == ['A self-care almanac, January 2020']
    with pikepdf.open(out) as pdf:
        assert [str(a.A.URI) for a in pdf.pages[0].obj.Annots] == [uri]


@pytest.mark.parametrize(
    'before, why',
    [
        (('For infor-', 'NL', 'mation see '), 'only points to it'),
        (('Retrieved Novem-', 'NL', 'ber 5, 2021, from '), 'only gives a date'),
        (('The full work-', 'NL', 'sheet is available at '), 'only points to it'),
    ],
)
def test_a_sentence_that_says_nothing_once_its_word_is_whole_is_listed(tmp_path, before, why):
    said, log, _ = around(tmp_path, *before)
    assert said == [SITE] and why in log['link_descriptions'][0]['why'] and counted(log) == 0


# ------------------------------------------------------------------ (a) soft hyphens
def with_soft(text, room):
    """A line whose soft hyphens take no room themselves: each | is one, and the letters beside them stand `room` of the type size apart."""
    chars = line(text.replace('|', ' '), room={text.rindex('|'): room})
    return [{**char, 'text': SOFT} if text[at] == '|' else char for at, char in enumerate(chars)]


@pytest.mark.parametrize(
    'chars, says',
    [
        (with_soft('Acknowl|edgments', 0.0), 'Acknowledgments'),
        (with_soft('New|Roots', 0.18), 'New Roots'),
        (with_soft('New||Roots', 0.18), 'New Roots'),
        (with_soft('self|care', 0.33), 'self-care'),
        (lines(f'https://two.org/tide{SOFT}', 'table'), f'https://two.org/tide{SOFT}table'),  # can be the address's own
        (line(f'A part{NUL} of it'), 'A part of it'),
    ],
)
def test_a_soft_hyphen_is_read_as_the_page_shows_it(chars, says):
    assert ' '.join(linknames.readable(chars).split()) == says


@pytest.mark.parametrize(
    'text, says',
    [
        (f'Consecu{SOFT}tive', 'Consecutive'),
        (f'Consecu{SOFT} tive tides', 'Consecutive tides'),
        (f'self{SOFT}care', 'self-care'),
        (f'The end{SOFT}', 'The end'),
        (f'{SOFT}tide', 'tide'),
        ('self-care', 'self-care'),
    ],
)
def test_a_soft_hyphen_at_a_line_end(text, says):
    assert linknames.without_soft_hyphens(text, lambda first, second: (first, second) == ('self', 'care')) == says


@pytest.mark.parametrize('alt', [None, OBJ])
@pytest.mark.parametrize(
    'first, second, says',
    [('Consecu', 'tive Tides', 'Consecutive Tides'), ('A guide to self', 'care', 'A guide to self-care')],
)
def test_the_words_of_an_ordinary_link_have_no_soft_hyphen(tmp_path, alt, first, second, says):
    link = {'over': [0, 1], 'at': 0, 'alt': alt, 'words': alt is None, 'to': web(SITE)}
    after = [{'text': 'Plain words about self-care and more of it, one line below', 'parent': 'Q'}]
    pieces = [*texts(first + SOFT, 'NL', second), 'NL', *after]
    assert tried(tmp_path, pieces, [link], {'Q': {'S': 'P'}})[0] == [says]


def test_a_soft_hyphen_in_the_sentence_around_an_address(tmp_path):
    said, log, _ = around(tmp_path, f'Consecu{SOFT}', 'NL', 'tive tides of Port Blue, ')
    assert said == ['Consecutive tides of Port Blue'] and counted(log) == 1


# ------------------------------------------------------------------ (b) an address on two lines
TWO = 'https://two.org/zone/tide-tables.html'


def on_two_lines(tmp_path, first, second, before='Water Almanac, ', after='.', to=TWO):
    """tried() for an address with a link area on each of its lines."""
    return tried(tmp_path, texts(before, first, 'NL', second, after), [on(1, to), on(2, to)])


@pytest.mark.parametrize(
    'first, second, to',
    [
        ('https://two.org/zone/', 'tide-tables.html', TWO),
        ('https://two.org/zone/tide-', 'tables.html', TWO),
        (f'https://two.org/zone/tide{SOFT}', 'tables.html', TWO),
        (
            f'https://two.org/zone/ti{SOFT}',
            'de-tables.html',
            TWO,
        ),  # a hyphen of the line, which the address doesn't have
        ('https://', 'two.org/zone/tide-tables.html', TWO),
        ('https://two.org/zone/tide-', 'tables.html', 'https://two.org/zone/tide-'),  # the link leads to less
        (f'https://two.org/zone/tab{SOFT}', 'les/', 'https://two.org/zone/tab'),
    ],
)
def test_both_lines_of_an_address_say_the_same_sentence(tmp_path, first, second, to):
    said, log, _ = on_two_lines(tmp_path, first, second, to=to)
    assert said == ['Water Almanac'] * 2 and len(log['link_descriptions']) == counted(log) == log['applied'][MORE] == 1


def test_a_word_that_leads_to_the_same_address_is_no_piece_of_it(tmp_path):
    said, log, _ = on_two_lines(tmp_path, SITE, 'Harbor', after=' Tables, 2020.', to=SITE)
    assert (
        said == ['Water Almanac, Harbor Tables, 2020.', 'Harbor'] and counted(log) == 1 and MORE not in log['applied']
    )


def test_an_e_mail_address_stays_the_name_of_its_link(tmp_path):
    said, log, _ = tried(tmp_path, texts('Write to ', 'ann@two.org', ' at the harbor.'), [on(1, 'mailto:ann@two.org')])
    assert said == ['ann@two.org'] and not log['link_descriptions']


def test_an_address_that_stays_a_name_is_listed_once(tmp_path):
    said, log, _ = on_two_lines(tmp_path, 'https://two.org/zone/tide-', 'tables.html', before='See ')
    assert said == ['https://two.org/zone/tide-', 'tables.html'] and len(log['link_descriptions']) == 1
    assert (
        'only points to it' in log['link_descriptions'][0]['why'] and counted(log) == 0 and MORE not in log['applied']
    )


def test_the_same_address_twice_is_two_names(tmp_path):
    """Two entries print one address: each link says the entry that it stands in."""
    pieces = texts('Water Almanac, ', SITE, '. Harbor Tables, ', SITE, '.')
    said, log, _ = tried(tmp_path, pieces, [on(1), on(3)])
    assert said == ['Water Almanac', 'Harbor Tables'] and counted(log) == 2


# ------------------------------------------------------------------ (c) where a sentence ends
def in_notes(tmp_path, kind, after):
    """tried() for a note that ends in an address, right in its section, with a tag of this kind and one more note after it."""
    parents = {
        'S': {'S': 'Sect'},
        'N': {'S': 'Note', 'in': 'S'},
        'H': {'S': kind, 'in': 'S'},
        'M': {'S': 'Note', 'in': 'S'},
    }
    note, more, last = (
        texts(*parts, parent=key)
        for parts, key in ((('Water Almanac, ', SITE), 'N'), ((after,), 'H'), (('Plain words.',), 'M'))
    )
    return tried(tmp_path, [*note, 'NL', *more, 'NL', *last], [on(1, into=(0, 0))], parents)[0]


@pytest.mark.parametrize('kind', ['H1', 'Note', 'Caption', 'P'])
def test_a_note_never_goes_on_in_what_comes_after_it(tmp_path, kind):
    assert in_notes(tmp_path, kind, 'Chapter Two') == ['Water Almanac']


def test_a_note_that_was_cut_goes_on_in_the_next_one(tmp_path):
    assert in_notes(tmp_path, 'Note', 'and the harbor tables.') == ['Water Almanac, and the harbor tables.']


def test_an_area_around_two_lines_never_takes_the_title_with_the_address(tmp_path):
    """The area is one box around both lines, so it also covers the end of the title on the first: the tag has the address alone."""
    address = 'https://two.org/zone/remarks'
    title = {'texts': ['Ann Ito, Remarks at the', 'NL', 'Harbor, Water Almanac, ']}
    after = {'texts': [' (accessed May 5,', 'NL', '2021).']}
    pieces = [title, *texts('https://two.org/zone/', 'NL', 'remarks'), after]
    src = add_links(hyphenpdf.build(str(tmp_path / 'b.pdf'), pieces), [on(1, address) | {'over': [1, 2]}])
    out, log, _ = apply_verify(tmp_path, src)
    assert (
        contents(out) == ['Ann Ito, Remarks at the Harbor, Water Almanac, (accessed May 5, 2021).']
        and counted(log) == 1
    )


def test_no_name_has_a_character_without_a_meaning(tmp_path):
    """The file's text has a zero character beside the address, the one that stands for the address while its sentence is looked for."""
    said, _log, out = around(tmp_path, f'Water{NUL} Almanac, {NUL}', after=f'{NUL} 2020.')
    assert said == ['Water Almanac, 2020.']
    assert not any(sign in name for name in every_name(out) for sign in (NUL, SOFT, '\ufffe', '\uffff'))


def test_an_ordinary_name_has_no_zero_character(tmp_path):
    pieces = texts(f'Water{NUL} Almanac', ' and more')
    for alt in (None, OBJ):
        link = on(0, alt=alt, words=alt is None)
        assert tried(tmp_path, pieces, [link])[0] == ['Water Almanac']


@pytest.mark.parametrize(
    'text, says',
    [
        ('Ito, Ann. “Where Is It? A Talk with Ben Reed.” @.', '“Where Is It? A Talk with Ben Reed.” @.'),
        ('Reed, Ben. 2019. “Tides! The Harbor at Night.” @.', '“Tides! The Harbor at Night.” @.'),
        ('Where is the tide? Water Almanac, @.', 'Water Almanac, @.'),
        ('He asked “Where is the tide?” The Water Almanac, @.', 'He asked “Where is the tide?” The Water Almanac, @.'),
        ('“Where is the tide? Water Almanac, @.', 'Water Almanac, @.'),  # the mark never closes
        ('“Where is the tide? It rose, “Night,” @.', 'It rose, “Night,” @.'),  # another one opens before it does
    ],
)
def test_a_question_mark_inside_a_title_ends_no_sentence(text, says):
    assert linksentence.sentence(text.replace('@', linksentence.OWN)).replace(linksentence.OWN, '@') == says


def test_signs_in_a_damaged_text_are_taken_out():
    near = linksentence.around(f'Water{NUL} Almanac\uffff, ', '\ufffe 2020.', [SITE])
    assert linksentence.sentence(near) == f'Water Almanac, {linksentence.OWN} 2020.'


# ------------------------------------------------------------------ (d) the number in the log
def test_the_number_goes_down_with_a_name_that_is_taken_back(tmp_path):
    """The second tag says "link object" and its area covers a part of the address: name_links() gives it the whole address, so the sentence is no
    longer said or listed."""
    pieces = texts('Water Almanac, ', SITE, '. Harbor Tables, ', 'https://one.org/zone', '.')
    links = [on(1), {'over': [3], 'at': 3, 'share': 0.8, 'to': web('https://one.org/zone')}]
    said, log, _ = tried(tmp_path, pieces, links)
    assert said == ['Water Almanac', 'https://one.org/zone'] and counted(log) == len(log['link_descriptions']) == 1


# ------------------------------------------------------------------ (e) sentences that say nothing
@pytest.mark.parametrize(
    'text, alone',
    [
        ('Updated May 5, 2021.', True),
        ('Last modified on 12 June 2019.', True),
        ('Revised September 2018.', True),
        ('Archived online: (accessed May 5, 2021).', True),
        ('“Updated,” May 2021.', False),
        ('Water Almanac, revised May 2021.', False),
        ('Revised Standard Tables, 2021.', False),
        ('Updated tide tables, May 2021.', False),
        ('The Modified River, 2020.', False),
    ],
)
def test_the_day_of_a_change_is_only_a_date(text, alone):
    assert apply_links.only_a_date(text) is alone


@pytest.mark.parametrize(
    'before, after, says',
    [
        ('The full worksheet is available at ', '.', None),
        ('This list can be found at ', '.', None),
        ('The full worksheet is available at ', ' (accessed May 5, 2021).', None),
        ('Text available at ', ', accessed March 14, 2012.', None),
        ('Full text available online at ', '.', None),
        ('Staatsblad available online at ', '.', 'Staatsblad available online at.'),
        ('LC record available at ', '.', 'LC record available at.'),
        ('The Water Almanac is available at ', '.', 'The Water Almanac is available at.'),
        ('The full worksheet on tides is available at ', '.', 'The full worksheet on tides is available at.'),
        (
            'More information about the harbor can be found at ',
            '.',
            'More information about the harbor can be found at.',
        ),
        ('The full worksheet is available at ', ' and in print.', 'The full worksheet is available at and in print.'),
    ],
)
def test_a_sentence_that_only_says_something_is_there_is_listed(tmp_path, before, after, says):
    said, log, _ = around(tmp_path, before, after=after)
    row = log['link_descriptions'][0]
    assert said == [says or SITE] and row['description'] == says and counted(log) == (says is not None)
    assert ('a person must write' in row.get('why', '')) is (says is None)
