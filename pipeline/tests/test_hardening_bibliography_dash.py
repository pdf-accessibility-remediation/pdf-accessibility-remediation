"""Two underscores for the author named above ("__ . 1990.") open an entry of a bibliography; a blank to fill in does not."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import backmatter as BM
from test_backmatter import CITE_ROWS, blk, plan


@pytest.mark.parametrize(
    'text',
    [
        '__ . Harbor Roads. Honolulu: Coast Press, 1990.',
        '__. 1990. Harbor Roads. Honolulu: Coast Press.',
        '_ _. 1990. Harbor Roads.',
        '_ _ . 1990. Harbor Roads.',
        '__, and Ann Reed. 1990. Harbor Roads.',
        '__: Harbor Roads. Honolulu, 1990.',
        '  __ . Harbor Roads, 1990.',
        '___. Harbor Roads. Honolulu: Coast Press, 1990.',
        '_ _ _. 1995. Later Notes.',
        '______ 1995. Later Notes.',
        '———. 1995. Later Notes.',
        '- -. 1995. Later Notes.',
    ],
)
def test_the_dash_for_the_same_author(text):
    assert BM.DASH.match(text) and BM.opens_entry(text) and BM.bib_signal(text)


@pytest.mark.parametrize(
    'text',
    [
        '_ . Harbor Roads',  # one
        '_. Harbor Roads',
        '__ Name of the applicant',  # a blank, then words
        '__ yes __ no',
        '__',
        '_ _',
        '__ / __ / 20__',
        '__init__ is called first',
        '_emphasis_ in a plain text',
        '__(signature)',
        'Name: __ . Date: __ .',  # not at the start
        'The road __ . was closed',
        '',
    ],
)
def test_a_blank_and_ordinary_text_are_no_dash(text):
    assert not BM.DASH.match(text) and not BM.DASH.search(text)


@pytest.mark.parametrize('dash', ['__ .', '_ _.', '___.'])
def test_a_bibliography_keeps_the_works_of_an_author_named_above(dash):
    rows = (
        [(blk('head', 'H1', page=288, level=1), 'Bibliography')]
        + CITE_ROWS(288, 'a')
        + [
            (blk('entry', page=289), f'{dash} Work {k}, a study of coastal roads and harbors. Ithaca.')
            for k in range(4)
        ]
        + CITE_ROWS(290, 'b')
    )
    (section,) = plan(rows, npages=330)['sections']
    assert section['pages'] == [288, 290] and section['entries'] == 16


def test_the_share_of_lines_that_must_line_up_is_as_it_was():
    assert BM.ALIGN_MIN == 0.90
