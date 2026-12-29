"""test_linknames.py: a contents link says its own entry and page (#227): lib/linknames.py and name_contents_links() in apply.py. Made-up books
(tests/hyphenpdf.py) with link areas added by tests/test_link_names.py.

    python -m pytest tests/test_linknames.py -q
"""

import json
import os
import sys
from types import SimpleNamespace

import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import linknames
import hyphenpdf
from test_hyphens import run
from test_link_names import add_links, page, web

CC = 'https://creativecommons.org/licenses/by-nc-nd/4.0/'


@pytest.mark.parametrize(
    'words, printed, says',
    [
        ('The Mission 31', '31', 'The Mission, page 31'),
        ('The Mission . . . . . 31', '31', 'The Mission, page 31'),
        ('The  Mission\n of the North 31', '31', 'The Mission of the North, page 31'),
        ('Foreword vii', 'vii', 'Foreword, page vii'),
        ('Chapter 2 The Mission 31', '31', 'Chapter 2 The Mission, page 31'),
        ('The Mission 31', '30', None),  # it leads to another page
        ('The Mission 131', '31', None),  # the end of a longer number
        ('The Mission', '31', None),
        ('31', '31', None),  # no words
        ('The Mission 12, 31', '31', None),  # more than one page
        ('The Mission 12–31', '31', None),
        ('Civil', 'vil', None),  # a word
        ('The Mission 31', None, None),
        ('', '', None),
    ],
)
def test_an_entry_that_proves_its_page(words, printed, says):
    assert linknames.said(words, printed) == says


@pytest.mark.parametrize(
    'now, new, says',
    [
        ('Chapter Two The Mission, page 31', 'The Mission, page 31', 'Chapter Two The Mission, page 31'),
        ('The North 12 The Mission, page 31', 'The Mission, page 31', 'The Mission, page 31'),
        ('Foreword vii The Mission, page 31', 'The Mission, page 31', 'The Mission, page 31'),
        ('Chapter Two TheMission, page 31', 'The Mission, page 31', 'Chapter Two The Mission, page 31'),
        ('Something else', 'The Mission, page 31', 'The Mission, page 31'),
        ('Admission, page 31', 'mission, page 31', 'mission, page 31'),
    ],
)
def test_words_of_its_own_before_the_entry_stay(now, new, says):
    assert linknames.with_own_words(now, new) == says


# ------------------------------------------------------------------ in a finished PDF
PIECES = [
    {'text': 'The North Shore 1'},
    'NL',
    {'text': 'The Mission and', 'parent': 'Q'},
    'NL',
    {'text': 'Its Books 2', 'parent': 'Q'},
    'NL',
    {'text': 'The Letters 3', 'parent': 'R'},
]
ENTRIES = {'P0': {'S': 'TOCI'}, 'Q': {'S': 'TOCI'}, 'R': {'S': 'TOCI'}}


def contents(tmp_path, links, pieces=PIECES, parents=ENTRIES, change=None, wo=None, role='original'):
    """(the links' descriptions, the log). The pages print their own number (page labels 1, 2, 3). role: 'handedit' for a result edited by hand."""
    src = add_links(hyphenpdf.build(str(tmp_path / 'b.pdf'), pieces, parents=parents), links)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Dictionary(S=pikepdf.Name.D)]))
        if change:
            change(pdf)
        pdf.save(src)
    order, out = tmp_path / 'wo.json', tmp_path / 'out.pdf'
    order.write_text(json.dumps(wo or {'sections': {'toc_pages': [1]}}))
    run('apply.py', src, order, out, f'--role={role}')
    log = json.loads((tmp_path / 'out.pdf.log.json').read_text())
    assert not log['failed'], log['failed']
    with pikepdf.open(out) as pdf:
        return [str(a.get('/Contents', '')) for a in pdf.pages[0].Annots], log


def test_an_area_that_reaches_over_other_lines_says_its_own_entry(tmp_path):
    links = [
        {'over': [2], 'into': (1,), 'tall': 14, 'to': page(2)},
        {'over': [3], 'into': (2,), 'up': 30, 'to': page(3)},
    ]
    says, log = contents(tmp_path, links)
    assert says == ['The Mission and Its Books, page 2', 'The Letters, page 3']
    assert [x['now'] for x in log['links_by_entry']] == [
        s for s in says if s in [x['now'] for x in log['links_by_entry']]
    ]


MARK = '/Span <</ActualText <FEFF00AD>>> BDC'


@pytest.mark.parametrize(
    'entry, joined, says',
    [
        # a space without room and without a mark, inside one run, then between two
        ([{'raw': ['[(How to Report Griefi) 278 ( ) (ng 2)] TJ']}], ['Griefing'], 'How to Report Griefing, page 2'),
        (
            [{'raw': ['(How to Report Griefi) Tj']}, {'raw': ['[( ) 278 (ng Today 2)] TJ']}],
            ['Griefing'],
            'How to Report Griefing Today, page 2',
        ),
        # the joined word comes before the rest of its run, and at the start of the entry
        (
            [{'raw': ['[(Watch a Presenta) 278 ( ) (tion in Second Life 2)] TJ']}],
            ['Presentation'],
            'Watch a Presentation in Second Life, page 2',
        ),
        (
            [{'raw': ['(Acknowl) Tj', MARK, '( ) Tj', 'EMC', '[278 (edgments and Notes 2)] TJ']}],
            ['Acknowledgments'],
            'Acknowledgments and Notes, page 2',
        ),
        # two words of one entry
        (
            [{'raw': ['[(Data Analy) 278 ( ) (sis Paper: Mea) 278 ( ) (sures 2)] TJ']}],
            ['Analysis', 'Measures'],
            'Data Analysis Paper: Measures, page 2',
        ),
        # a word at the end of a line, and a compound that keeps its hyphen there
        (
            [{'text': 'On Under-'}, 'NL', {'text': 'standing Letters 2'}],
            ['Understanding'],
            'On Understanding Letters, page 2',
        ),
        ([{'texts': ['On Under-', 'NL', 'standing Letters 2']}], ['Understanding'], 'On Understanding Letters, page 2'),
        ([{'text': 'On Self-'}, 'NL', {'text': 'Determination 2'}], [], 'On Self-Determination, page 2'),
        # spoken text that the PDF had: read as it is, with the space that the page shows beside it
        (
            [
                {'raw': ['[(2.) -278] TJ'], 'child': {'ActualText': '2.'}},
                {'text': 'Reports', 'child': {'ActualText': 'Reports'}},
                {'text': ' and Letters 2'},
            ],
            [],
            '2. Reports and Letters, page 2',
        ),
        (
            [
                {'text': '"'},
                {'text': 'Reports', 'child': {'ActualText': 'Reports'}},
                {'text': '" and Letters 2'},
            ],
            [],
            '"Reports" and Letters, page 2',
        ),
    ],
)
@pytest.mark.parametrize('words', [False, True])
def test_an_entry_with_a_word_in_two_pieces_says_each_word_once(tmp_path, entry, joined, says, words):
    """The Span of a joined word stands among the runs that its pieces came from. words: they stand inside the link's tag."""
    if words and ('NL' in str(entry) or 'child' in str(entry)):
        pytest.skip('no word is joined over a line end inside a link; add_links() moves no child tags into one')
    pieces = [piece if piece == 'NL' else {**piece, 'parent': 'Q'} for piece in entry]
    link = {'over': list(range(sum(piece != 'NL' for piece in entry))), 'to': page(2), 'alt': None, 'words': words}
    names, log = contents(tmp_path, [link], pieces, {'Q': {'S': 'TOCI'}})
    with pikepdf.open(tmp_path / 'out.pdf') as pdf:
        spoken = [
            str(o.ActualText)
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and '/ActualText' in o and '/S' in o
        ]
    assert [word.strip() for word in spoken if word.strip() in joined] == joined
    assert names == [says]


def test_a_link_to_another_page_than_its_entry_prints_keeps_its_words(tmp_path):
    _, log = contents(tmp_path, [{'over': [1, 2], 'into': (1,), 'to': page(3)}])
    assert 'links_by_entry' not in log


def test_an_entry_with_links_to_two_pages_is_left_alone(tmp_path):
    says, log = contents(
        tmp_path, [{'over': [1], 'into': (1,), 'to': page(2)}, {'over': [2], 'into': (1,), 'to': page(3)}]
    )
    assert 'links_by_entry' not in log and len(says) == 2


def test_two_links_of_one_entry_to_its_page_both_say_it(tmp_path):
    says, _ = contents(
        tmp_path, [{'over': [1], 'into': (1,), 'to': page(2)}, {'over': [2], 'into': (1,), 'to': page(2)}]
    )
    assert says == ['The Mission and Its Books, page 2'] * 2


@pytest.mark.parametrize(
    'words, above, more',
    [
        ('Other Entry 1 Its Books 2', None, True),
        ('Other Entry 1 Its Books 2', '1', True),
        ('Preface vii Its Books 2', None, True),
        ('1 The Mission 31', None, False),  # the number of the entry itself
        ('Chapter 2 The Mission 31', None, False),
        ('Quest 2 The Mission 31', '20', False),  # the entries before it are on later pages already
        ('Hawaii in 1893 and After 31', None, False),  # no page of the book
        ('The Mission: 2 Letters 31', '1', True),
        ('The Mission 31', None, False),
    ],
)
def test_an_entry_that_holds_another_one(words, above, more):
    assert linknames.several(words, {'vii', '1', '2', '3', '20', '31'}, above) is more


@pytest.mark.parametrize(
    'now, kept',
    [
        ('Its Books, page 2', True),
        ('Read about the books', True),
        ('Its Books, page 3', False),
        ('link object', False),
        ('', False),
    ],
)
def test_a_name_that_the_pdf_had_already(now, kept):
    assert linknames.stays(now, '2') is kept


@pytest.mark.parametrize('role', ['original', 'handedit'])
def test_two_entries_in_one_tag_never_name_a_link(tmp_path, role):
    """One tag holds "Other Entry 1" and "Its Books 2": the link says its own words, and never takes both entries."""
    pieces = [{'text': 'Other Entry 1', 'parent': 'Q'}, 'NL', {'text': 'Its Books 2', 'parent': 'Q'}]
    link = {'over': [1], 'into': (0,), 'to': page(2), 'says': 'Its Books, page 2', 'alt': 'Its Books, page 2'}
    says, log = contents(tmp_path, [link], pieces=pieces, parents={'P0': {'S': 'P'}, 'Q': {'S': 'TOCI'}}, role=role)
    assert (
        says == ['Its Books, page 2']
        and 'links_by_entry' not in log
        and log['links_entries_unclear'][0]['why'] == 'several'
    )


def test_a_name_that_a_person_wrote_in_an_edited_pdf_stays(tmp_path):
    link = {
        'over': [1, 2],
        'into': (1,),
        'to': page(2),
        'says': 'Read about the mission',
        'alt': 'Read about the mission',
    }
    says, log = contents(tmp_path, [link], role='handedit')
    assert says == ['Read about the mission'] and 'links_by_entry' not in log


def test_a_name_with_another_page_is_corrected_in_an_edited_pdf(tmp_path):
    link = {
        'over': [1, 2],
        'into': (1,),
        'to': page(2),
        'says': 'The North Shore, page 1',
        'alt': 'The North Shore, page 1',
    }
    says, _ = contents(tmp_path, [link], role='handedit')
    assert says == ['The Mission and Its Books, page 2']


def at(n, height):
    """A link to a place on a page."""
    return lambda pdf: {
        'A': pikepdf.Dictionary(
            S=pikepdf.Name.GoTo, D=pikepdf.Array([pdf.pages[n - 1].obj, pikepdf.Name.XYZ, 0, height, 0])
        )
    }


@pytest.mark.parametrize('second, named', [(700, True), (300, False)])
def test_links_to_two_places_of_one_page_are_not_one_link(tmp_path, second, named):
    _, log = contents(
        tmp_path, [{'over': [1], 'into': (1,), 'to': at(2, 700)}, {'over': [2], 'into': (1,), 'to': at(2, second)}]
    )
    assert ('links_by_entry' in log) is named


def test_another_kind_of_annotation_is_not_named(tmp_path):
    def as_a_note(pdf):
        pdf.pages[0].Annots[0].Subtype = pikepdf.Name.Text

    says, log = contents(
        tmp_path, [{'over': [2], 'into': (1,), 'to': page(2), 'says': 'x', 'alt': None}], change=as_a_note
    )
    assert says == ['x'] and 'links_by_entry' not in log


def test_an_area_under_another_tag_than_a_link_is_not_named():
    area = SimpleNamespace(Obj='area')
    entry = ('TOCI', [('Span', [area]), ('Annot', [area])])
    assert (
        linknames.links_of(
            entry, lambda t: t[1], lambda k: isinstance(k, tuple), lambda k: hasattr(k, 'Obj'), lambda t: t[0]
        )
        == []
    )


def test_a_licence_link_and_a_web_link_are_left_alone(tmp_path):
    says, log = contents(tmp_path, [{'over': [1, 2], 'into': (1,), 'to': web(CC)}])
    assert 'links_by_entry' not in log and 'page 2' not in says[0]


def test_a_link_outside_any_entry_is_left_alone(tmp_path):
    _, log = contents(
        tmp_path,
        [{'over': [1, 2], 'into': (1,), 'to': page(2)}],
        parents={'P0': {'S': 'P'}, 'Q': {'S': 'P'}, 'R': {'S': 'P'}},
        wo={'document': {'lang': 'en'}},
    )
    assert 'links_by_entry' not in log


def test_an_entry_inside_an_entry_has_its_own_links():
    """Tags as (type, kids); a link's area as an object that only has Obj."""
    area = {name: SimpleNamespace(Obj=name) for name in ('own', 'deeper', 'inner')}
    inner = ('TOC', [('TOCI', [('Link', [area['inner']])])])
    entry = ('TOCI', [('Reference', [('Link', [area['own'], 7])]), ('P', [('Link', [area['deeper']])]), inner])
    found = linknames.links_of(
        entry, lambda t: t[1], lambda k: isinstance(k, tuple), lambda k: hasattr(k, 'Obj'), lambda t: t[0]
    )
    assert sorted(name for _tag, name in found) == ['deeper', 'own'] and all(tag[0] == 'Link' for tag, _name in found)
