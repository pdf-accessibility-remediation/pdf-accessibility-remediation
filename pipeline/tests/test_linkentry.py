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


# ------------------------------------------------------------------ in a book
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
