"""The name of a link whose sentence only points to its address: the rest of the entry that the address belongs to, and only where the text proves that
it is one entry with one address (lib/linkentry.py, lib/apply_links.py). Everything else stays with a person. Made-up entries and books only.

    python -m pytest tests/test_linkentry.py -q
"""

import pytest

from lib import linkentry
from test_hyphens import apply_verify, spans
from test_link_names import OBJ, contents
from test_split_words import link_alt
from test_url_link_fixes import SITE, on, texts, tried

ENTRY = 'links: URL-only description replaced by the rest of its entry'
DAY = ' (retrieved February 22, 2019).'
ITO = 'Ito, Ann. 2004. “A History of Tides.” The Harbor Project.'


@pytest.mark.parametrize(
    'before, after, says',
    [
        (f'{ITO} Online: ', DAY, ITO),
        (f'{ITO} Accessed May 5, 2021. ', '.', ITO),
        (f'{ITO} Text available at ', ', accessed March 14, 2012.', ITO),
        (f'{ITO} Available from: ', '', ITO),
        ('Ito, Ann. 2007. “Tides.” Harbor Journal, vol. 5, no. 11. Online: ', DAY, 'Ito, Ann. 2007. “Tides.” Harbor Journal, vol. 5, no. 11.'),
        ('Harbor Office. May 3, 2011. “Tide Tables.” Online: ', DAY, 'Harbor Office. May 3, 2011. “Tide Tables.”'),
        ('Ito, Ann. 2004. “Tides.” Accessed May 5, 2021. Online: ', '.', 'Ito, Ann. 2004. “Tides.”'),
        ('———. 2005. “More Tides.” The Harbor Project. Online: ', DAY, '“More Tides.” The Harbor Project.'),
        (
            '35. Ann Ito, The Tides: A Story (London: Reed & Co., 1869). Text available at ',
            ', accessed March 14, 2012.',
            'Ann Ito, The Tides: A Story (London: Reed & Co., 1869)',
        ),
    ],
    ids=[
        'Online:', 'the day it was read', 'a pointer and a day', 'nothing after it', 'no. 11. Online:', 'a whole date', 'a day after a title',
        'the author above', 'a numbered note',
    ],
)  # fmt: skip
def test_the_entry_names_its_address(before, after, says):
    said = linkentry.of(before, after)
    assert said is not None and said.rstrip('.') == says.rstrip('.')


@pytest.mark.parametrize(
    'before, after',
    [
        (f'{ITO} See ', '.'),
        (f'{ITO} For details, see ', '.'),
        ('Ito, Ann. 2004. “Tides.” See ', '.'),
        ('Ito, Ann. 2004. “Tides.” For more information, visit ', '.'),
        (f'{ITO} https://one.org/b Online: ', DAY),
        (f'{ITO} Online: ', ' and https://one.org/b.'),
        (f'{ITO} doi 10.1353/tides. Online: ', DAY),
        (f'{ITO} Reed, Ben. 2006. “Harbors.” Online: ', DAY),
        ('Ito, Ann. Tides. Harbor Press, 2004. Reed, Ben. “Harbors.” 2006. Online: ', DAY),
        ('34. Ben Reed, Harbors (Kew: Ito, 1997). 35. Ann Ito, The Tides (London: Reed, 1869). Text available at ', '.'),
        ('35. Ann Ito, The Tides (London: Reed, 1869), 14. Text available at ', '.'),
        ('Ann Ito, The Tides (London: Reed, 1869). Text available at ', '.'),
        ('of Tides.” 2004. The Harbor Project. Online: ', DAY),
        ('and the harbor. 2004. The Harbor Project. Online: ', DAY),
        ('The tables were printed for the harbor. Online: ', DAY),
        ('2004. Online: ', DAY),
        ('Online: ', DAY),
        ('', ''),
        (f'Ito, Ann. 2004. “{"A History of Tides " * 17}.” Online: ', DAY),
    ],
    ids=[
        'See', 'For details, see', 'See after a title', 'visit after a title', 'an address before it', 'an address after it', 'a DOI', 'two entries', 'two years',
        'the note above too', 'a page of the book', 'a note without a number', 'the second part of a title',
        'the second part of a sentence', 'no date', 'a date alone', 'a pointer alone', 'nothing', 'too long',
    ],
)  # fmt: skip
def test_what_proves_no_entry_stays_with_a_person(before, after):
    assert linkentry.of(before, after) is None


@pytest.mark.parametrize(
    'before',
    [
        'Ito, Ann. 2004. "Tides." Harbor Press. Reed, Ben. "More Waves." Shore Press, 2009. Online: ',
        'Ito, Ann. 2004. “Tides.” Harbor Press. Reed, Ben. “More Waves.” Shore Press. Online: ',
        'Ito, Ann. 2004. “Tides.” Harbor Press, 2004. Reed, Ben. “More Waves.” Shore Press, 2004. Online: ',
        'Ito, Ann. 2004. Tides. Reed, Ben, and Ann Ito. More Waves. Shore Press. Online: ',
        'Ito, Ann. 2004. Tides. Harbor Press. Harbor Office. More Waves. Online: ',
        'Ito, Ann. 2004. Tides. Harbor Journal, May 2009. Online: ',
        'Ito, Ann. 2004. Tides, 2009. Harbor Journal. Online: ',
        '"Untitled." Harbor Press. Ito, Ann. 2004. "Tides." The Harbor Project. Online: ',
        'Reed, Ben. Waves (London: Ito, 1999). Ito, Ann. 2004. “Tides.” Harbor Press. Online: ',
        'Ito, Ann. Tides. Harbor Press. Reed, Ben. Waves. Shore Press. 2004. Online: ',
        'Ito, Ann. 2004. “Tides.” Harbor Press. ———. More Waves. Online: ',
        '———. 2005. “Tides,” Harbor Journal 6(2): 143–157. Lost Waves,” Shore Times, February 22, 2005. Online: ',
        'Ito, Ann. 2004. “Tides. Harbor Press. Online: ',
        'Ito, Ann. 2004. Tides. Reed, B. J. Waves. Online: ',
        'Ito, Ann. 2004. ‘Tides.’ Harbor Office. Reed, Ben. ‘Waves.’ Shore Office. Online: ',
        'Ito, Ann. 2004. Tides. Harbor Office; Reed, Ben. Waves. Online: ',
        '35. Ben Reed, Waves; Ann Ito, The Tides (London: Reed, 1869). Text available at ',
        '35. Ben Reed, Waves, Shore, 1869, Ann Ito, The Tides (London: Reed, 1869). Text available at ',
        '35. Ben Reed, Waves. Ann Ito, The Tides (London: Reed, 1869). Text available at ',
    ],
    ids=[
        'a year at the end', 'no second year', 'the same year', 'two authors', 'after the publisher', 'another year', 'another year after the title',
        'a work before the author', 'a place and year before', 'the date at the end', 'the same author again', 'the end of another title',
        'a title that never closes', 'initials', 'single quotation marks', 'a semicolon', 'a note with two works', 'a year in the note', 'two sentences in the note',
    ],
)  # fmt: skip
def test_two_works_in_one_tag_stay_with_a_person(before):
    assert linkentry.of(before, DAY) is None


@pytest.mark.parametrize(
    'entry',
    [
        'Ito, Ann. 2019. “Tides.” Harbor Times, February 25, 2019.',
        'Ito, Ann, and Ben Reed. 2012. The Harbor after the Storm, 1953–1961. Washington, DC: Harbor Office.',
        'Ito, B. J., ed. 2009. Waves of 1968: A History. Shore Report No. 15. Honolulu, HI: Shore Press.',
        'Ito, Ann. 2007. “Where Is It? Tides. The Harbor” [Of Tides. 1999], Harbor Journal 3.',
        'Ito Ken. 2020. “Shio” [Since When Is the Tide High?” Harbor Times, March 7, 2020.',  # the book's own ” for ]
        'Ito, Ann. 2014. “Tides.” In “Harbors,” edited by Ben Reed. Special issue, Harbor Journal 120: 94–107.',
        'Ito, Ann. 2003. “Tides.” Brief No. 10 2002–03. Research Services: The Harbor Office. Canberra, Australia.',
        'Ito, Ann. (1711) 2001. The Tides. Vol. 1. Edited by Ben Reed. London: Harbor Press.',
        'Ito, Ann, ed. The Tide Tables. July 1995.',
        'Ito, Ann. 2004. ‘Tides.’ Washington, D. C.: Harbor Press.',
        'Ito, Ann. “Tides.” Harbor Inquiry: In the Moment. April 17, 2020.',
        '12. Harbors Act of 1967, H.R. Rep. No. 625, 90th Cong. (1967)',
        '12. Ann Ito, The Tides. The Land of the Harbor: A Story (London: Reed & Co., 1869)',
    ],
)
def test_one_work_names_its_address(entry):
    said = linkentry.of(f'{entry.rstrip(".")}. Available at ', DAY)
    assert said is not None and said.rstrip('.') == entry.removeprefix('12. ').rstrip('.')


@pytest.mark.parametrize(
    'before, alone',
    [
        ('Read more at', True),
        ('(Read more at', True),
        ('See the full report at', True),
        ('See more details at:', True),
        ('Learn more here:', True),
        ('Click here to read more:', True),
        ('To learn more, visit', True),
        ('The full worksheet is available at', True),
        ('Read more about tides at', False),
        ('See the Harbor Project at', False),
        ('LC record available at', False),
        ('Read “The Tides” at', False),
    ],
)
def test_the_words_that_only_point(before, alone):
    assert linkentry.only_points(before) is alone


@pytest.mark.parametrize(
    'before, ends',
    [
        ('The Harbor Office. Online: ', True),
        ('Lost Tides,” Harbor Times, February 22, 2017. Online: ', True),
        ('Online: ', False),
        ('The Harbor Office, ', False),
        ('Permission is required from ', False),
        ('The Harbor Office. See ', False),
    ],
)
def test_the_end_of_an_entry_before_an_address(before, ends):
    assert linkentry.ends_with_a_pointer(before) is ends


# ------------------------------------------------------------------ in a book
@pytest.mark.parametrize('after', ['.', DAY])
@pytest.mark.parametrize('before', ['Read more at ', 'See more details at ', 'Available at ', f'{ITO} Read more at '])
def test_words_that_only_point_never_name_a_link(tmp_path, before, after):
    said, log, _ = tried(tmp_path, texts(before.replace('“', '"').replace('”', '"'), SITE, after), [on(1)])
    (row,) = log['link_descriptions']
    assert said == [SITE] and row['description'] is None and 'a person must write' in row['why']


def test_two_works_in_one_paragraph_go_to_a_person(tmp_path):
    before = 'Ito, Ann. 2004. "Tides." Harbor Press. Reed, Ben. "More Waves." Shore Press, 2009. Online: '
    said, log, _ = tried(tmp_path, texts(before, SITE, DAY), [on(1)])
    assert said == [SITE] and log['link_descriptions'][0]['description'] is None and ENTRY not in log['applied']


@pytest.mark.parametrize(
    'other, one_place',
    [
        ('https://two.org/A', False),
        ('https://two.org/a?x=1', False),
        ('https://two.org/a#b', False),
        ('https://two.org/b', False),
        ('http://TWO.org/a/', True),
    ],
)
def test_the_letters_of_the_way_count_and_those_of_the_site_do_not(tmp_path, other, one_place):
    pieces = texts('Ito, Ann. 2004. "Tides." The ', 'Harbor Project', '. Online: ', SITE, DAY)
    said, log, _ = tried(tmp_path, pieces, [on(1, other), on(3)])
    assert said[0] == 'Harbor Project' and (said[1] != SITE) is one_place is (ENTRY in log['applied'])


def over_the_day(tmp_path, *before, address=SITE, after=' (accessed May 16, 2018).', over=2):
    """tried() for a link whose area covers its address and the words beside it, and whose tag holds the address alone."""
    pieces = texts(*before, address, after)
    at = len(before)
    covers = list(range(at + 2 - over, at + 2))
    return tried(tmp_path, pieces, [on(at) | {'over': covers, 'words': [at]}])


@pytest.mark.parametrize('day', [' (accessed May 16, 2018).', ' (retrieved 16 May 2018).', ', accessed May 16, 2018.'])
def test_an_address_and_the_day_it_was_read_say_the_entry(tmp_path, day):
    said, log, _ = over_the_day(tmp_path, 'Ito, Ann. 2004. "Tides." The Harbor Project. Online: ', after=day)
    assert said == ['Ito, Ann. 2004. "Tides." The Harbor Project.'] and log['applied'][ENTRY] == 1


def test_an_address_and_its_day_without_an_entry_are_listed(tmp_path):
    said, log, _ = over_the_day(tmp_path, 'Online: ')
    (row,) = log['link_descriptions']
    assert said == [f'{SITE} (accessed May 16, 2018).'] and row['description'] is None and row['url'] == SITE


@pytest.mark.parametrize('first, named', [('Ito, Ann. 2004. Tides. ', True), ('Tides: A History. ', False)])
def test_the_end_of_an_entry_with_its_address_is_named_or_listed(tmp_path, first, named):
    last = 'Port Blue: The Harbor Office. Online: '
    said, log, _ = over_the_day(tmp_path, first, last, over=3)
    (row,) = log['link_descriptions']
    assert (row['description'] is not None) is named
    assert said == [f'{first}Port Blue: The Harbor Office.' if named else f'{last}{SITE} (accessed May 16, 2018).']


def test_a_link_says_the_rest_of_its_entry(tmp_path):
    said, log, _ = tried(
        tmp_path, texts('Ito, Ann. 2004. "Tides." The Harbor Project. ', 'Online: ', SITE, DAY), [on(2)]
    )
    (row,) = log['link_descriptions']
    assert said == [row['description']] and said[0].startswith('Ito, Ann. 2004. "Tides." The Harbor Project')
    assert row['how'] == 'entry' and row['url'] == SITE and 'why' not in row and log['applied'][ENTRY] == 1


def test_an_entry_of_two_tags_goes_to_a_person(tmp_path):
    parents = {'A': {'S': 'P'}, 'B': {'S': 'P'}}
    pieces = [
        *texts('Ito, Ann. 2004. "Tides." The Harbor Project.', parent='A'),
        'NL',
        *texts('Online: ', SITE, DAY, parent='B'),
    ]
    said, log, _ = tried(tmp_path, pieces, [on(2, into=(1,))], parents)
    assert said == [SITE] and 'only gives a date' in log['link_descriptions'][0]['why'] and ENTRY not in log['applied']


def test_another_link_in_the_entry_leaves_it_to_a_person(tmp_path):
    pieces = texts('Ito, Ann. 2004. "Tides." The ', 'Harbor Project', '. Online: ', SITE, DAY)
    said, log, _ = tried(tmp_path, pieces, [on(1, 'https://one.org/b'), on(3)])
    assert said == ['Harbor Project', SITE] and ENTRY not in log['applied']


def test_a_word_that_the_hyphen_step_joins_is_whole_in_the_entry(tmp_path):
    pieces = texts('Ito, Ann. 2004. "The Janu-', 'NL', 'ary Tides." The Harbor Project. Online: ', SITE, DAY)
    said, log, out = tried(tmp_path, pieces, [on(2)])
    assert 'January' in [span[0] for span in spans(out)]
    assert said == [log['link_descriptions'][0]['description']] and '"The January Tides."' in said[0]
    assert log['link_descriptions'][0]['how'] == 'entry' and log['applied'][ENTRY] == 1


@pytest.mark.parametrize(
    'before, says',
    [
        ('Ito, Ann. 2004. "Tides." The Harbor Project. Online: ', 'Ito, Ann. 2004. "Tides." The Harbor Project.'),
        ('Water Almanac, ', SITE),  # the words around it may be another line's: only an entry proves its address
    ],
)
def test_a_link_without_words_of_its_own_keeps_the_name_of_its_entry(tmp_path, before, says):
    """Its tag says "link object" and holds no text. A later step gives such a link its address as its name."""
    said, log, out = tried(tmp_path, texts(before, SITE, DAY), [on(1, words=False, alt=OBJ, into=(0,), at=None)])
    assert [name.rstrip('.') for name in said] == [says.rstrip('.')] and link_alt(out) == said
    assert [row['name'] for row in log['links_named']] == said


@pytest.mark.parametrize('words', [False, [5]])  # [5]: the link's tag holds a space, which is no word of its own
def test_an_address_on_three_lines_says_its_entry_once(tmp_path, words):
    pieces = texts(
        'Ito, Ann. 2004. "Tides." The Harbor Project. Online: ',
        'https://',
        'NL',
        'two.org/a-long-',
        'NL',
        'way/',
        DAY,
        ' ',
    )
    link = on(5, 'https://two.org/a-long-way/', over=[[1], [2], [3]], words=words, alt=OBJ, at=None)
    said, log, out = tried(tmp_path, pieces, [link])
    name = 'Ito, Ann. 2004. "Tides." The Harbor Project.'
    assert said == [name] * 3 and link_alt(out) == [name]
    assert [(row['description'], row['how']) for row in log['link_descriptions']] == [(name, 'entry')]


def test_a_second_run_changes_nothing(tmp_path):
    said, _log, out = tried(
        tmp_path, texts('Ito, Ann. 2004. "Tides." The Harbor Project. Online: ', SITE, DAY), [on(1)]
    )
    (tmp_path / 'again').mkdir()
    again, _log, _ = apply_verify(tmp_path / 'again', out)
    assert contents(again) == said
