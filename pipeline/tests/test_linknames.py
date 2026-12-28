"""test_linknames.py: a contents link says its own entry and page (#227): lib/linknames.py and name_contents_links() in apply.py. Made-up books
(tests/hyphenpdf.py) with link areas added by tests/test_link_names.py.

    python -m pytest tests/test_linknames.py -q
"""
import os
import sys
from types import SimpleNamespace

import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import linknames
import hyphenpdf
from test_hyphens import apply_verify
from test_link_names import add_links, page, web

CC = 'https://creativecommons.org/licenses/by-nc-nd/4.0/'


@pytest.mark.parametrize('words, printed, says', [
    ('The Mission 31', '31', 'The Mission, page 31'),
    ('The Mission . . . . . 31', '31', 'The Mission, page 31'),
    ('The  Mission\n of the North 31', '31', 'The Mission of the North, page 31'),
    ('Foreword vii', 'vii', 'Foreword, page vii'),
    ('Chapter 2 The Mission 31', '31', 'Chapter 2 The Mission, page 31'),
    ('The Mission 31', '30', None),            # it leads to another page
    ('The Mission 131', '31', None),           # the end of a longer number
    ('The Mission', '31', None),
    ('31', '31', None),                        # no words
    ('The Mission 12, 31', '31', None),        # more than one page
    ('The Mission 12–31', '31', None),
    ('Civil', 'vil', None),                    # a word
    ('The Mission 31', None, None),
    ('', '', None),
])
def test_an_entry_that_proves_its_page(words, printed, says):
    assert linknames.said(words, printed) == says


@pytest.mark.parametrize('now, new, says', [
    ('Chapter Two The Mission, page 31', 'The Mission, page 31', 'Chapter Two The Mission, page 31'),
    ('The North 12 The Mission, page 31', 'The Mission, page 31', 'The Mission, page 31'),
    ('Foreword vii The Mission, page 31', 'The Mission, page 31', 'The Mission, page 31'),
    ('Chapter Two TheMission, page 31', 'The Mission, page 31', 'Chapter Two The Mission, page 31'),
    ('Something else', 'The Mission, page 31', 'The Mission, page 31'),
    ('Admission, page 31', 'mission, page 31', 'mission, page 31'),
])
def test_words_of_its_own_before_the_entry_stay(now, new, says):
    assert linknames.with_own_words(now, new) == says


# ------------------------------------------------------------------ in a finished PDF
PIECES = [{'text': 'The North Shore 1'}, 'NL', {'text': 'The Mission and', 'parent': 'Q'}, 'NL', {'text': 'Its Books 2', 'parent': 'Q'}, 'NL',
          {'text': 'The Letters 3', 'parent': 'R'}]
ENTRIES = {'P0': {'S': 'TOCI'}, 'Q': {'S': 'TOCI'}, 'R': {'S': 'TOCI'}}


def contents(tmp_path, links, pieces=PIECES, parents=ENTRIES, change=None, wo=None):
    """(the links' descriptions, the log). The pages print their own number (page labels 1, 2, 3)."""
    src = add_links(hyphenpdf.build(str(tmp_path / 'b.pdf'), pieces, parents=parents), links)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Dictionary(S=pikepdf.Name.D)]))
        if change:
            change(pdf)
        pdf.save(src)
    out, log, _ = apply_verify(tmp_path, src, wo or {'sections': {'toc_pages': [1]}})
    with pikepdf.open(out) as pdf:
        return [str(a.get('/Contents', '')) for a in pdf.pages[0].Annots], log


def test_an_area_that_reaches_over_other_lines_says_its_own_entry(tmp_path):
    links = [{'over': [2], 'into': (1,), 'tall': 14, 'to': page(2)}, {'over': [3], 'into': (2,), 'up': 30, 'to': page(3)}]
    says, log = contents(tmp_path, links)
    assert says == ['The Mission and Its Books, page 2', 'The Letters, page 3']
    assert [x['now'] for x in log['links_by_entry']] == [s for s in says if s in [x['now'] for x in log['links_by_entry']]]


def test_a_link_to_another_page_than_its_entry_prints_keeps_its_words(tmp_path):
    _, log = contents(tmp_path, [{'over': [1, 2], 'into': (1,), 'to': page(3)}])
    assert 'links_by_entry' not in log


def test_an_entry_with_links_to_two_pages_is_left_alone(tmp_path):
    says, log = contents(tmp_path, [{'over': [1], 'into': (1,), 'to': page(2)}, {'over': [2], 'into': (1,), 'to': page(3)}])
    assert 'links_by_entry' not in log and len(says) == 2


def test_two_links_of_one_entry_to_its_page_both_say_it(tmp_path):
    says, _ = contents(tmp_path, [{'over': [1], 'into': (1,), 'to': page(2)}, {'over': [2], 'into': (1,), 'to': page(2)}])
    assert says == ['The Mission and Its Books, page 2'] * 2


def test_a_licence_link_and_a_web_link_are_left_alone(tmp_path):
    says, log = contents(tmp_path, [{'over': [1, 2], 'into': (1,), 'to': web(CC)}])
    assert 'links_by_entry' not in log and 'page 2' not in says[0]


def test_a_link_outside_any_entry_is_left_alone(tmp_path):
    _, log = contents(tmp_path, [{'over': [1, 2], 'into': (1,), 'to': page(2)}], parents={'P0': {'S': 'P'}, 'Q': {'S': 'P'}, 'R': {'S': 'P'}}, wo={'document': {'lang': 'en'}})
    assert 'links_by_entry' not in log


def test_an_entry_inside_an_entry_has_its_own_links():
    """Tags as (type, kids); a link's area as an object that only has Obj."""
    area = {name: SimpleNamespace(Obj=name) for name in ('own', 'deeper', 'inner')}
    inner = ('TOC', [('TOCI', [('Link', [area['inner']])])])
    entry = ('TOCI', [('Reference', [('Link', [area['own'], 7])]), ('P', [('Link', [area['deeper']])]), inner])
    found = linknames.links_of(entry, lambda t: t[1], lambda k: isinstance(k, tuple), lambda k: hasattr(k, 'Obj'), lambda t: t[0])
    assert sorted(name for _tag, name in found) == ['deeper', 'own'] and all(tag[0] == 'Link' for tag, _name in found)
