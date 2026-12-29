"""Pictures that are white in every pixel, found by the audit so that no image of them is sent (lib/blankpics.py).

python -m pytest tests/test_blankpics.py -q
"""

import json
import os
import sys

import pikepdf
import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from lib import blankpics, plpages  # noqa: E402
from lib import workorder_check as wc  # noqa: E402
from review import core  # noqa: E402
from test_autoclear import obj_of, picture  # noqa: E402


def marked(tmp_path, crop=(255, 255, 255), **options):
    path = str(tmp_path / 'a.pdf')
    picture(path, **options)
    Image.new('RGB', (40, 60), crop).save(tmp_path / 'fig.png')
    figure = {'obj': obj_of(path), 'page': 1, 'image': 'fig.png'}
    with pikepdf.open(path) as pdf:
        count = blankpics.mark([figure], str(tmp_path), path, pdf, plpages.Pages(path).pages)
    assert count == int(bool(figure.get('blank')))
    return figure


def test_a_white_picture_alone_on_its_page_is_marked_and_not_shown(tmp_path):
    figure = marked(tmp_path)
    assert figure['blank'] is True and not blankpics.shown(figure)


@pytest.mark.parametrize('options', [{'mark': True}, {'gray': True}, {'text': True}, {'alt': 'A map'}, {'link': True}])
def test_a_dark_pixel_a_word_a_description_or_a_link_keeps_its_image(tmp_path, options):
    figure = marked(tmp_path, **options)
    assert 'blank' not in figure and blankpics.shown(figure)


def test_a_crop_with_faint_ink_is_never_marked(tmp_path):
    assert 'blank' not in marked(tmp_path, crop=(254, 255, 255))


FIGURES = [
    {'obj': '7 0', 'page': 1, 'w': 40, 'h': 60, 'image': 'a.png', 'blank': True, 'single_run': True},
    {'obj': '8 0', 'page': 2, 'w': 40, 'h': 60, 'image': 'b.png', 'single_run': True},
]


def test_the_card_says_that_the_pipeline_found_the_picture():
    order = {}
    assert blankpics.settle(order, FIGURES, {'7 0'}, True) == ([], [])
    (entry,) = order['artifacts']['elements']
    digest = {'source': {'pages': 2}, 'elements': [], 'styles': [], 'tables': [], 'lists': [], 'figures': FIGURES}
    assert wc.check(order, digest, set(), set(), blanks_unseen={'7 0'}) == [] and order['artifacts']['elements'] == [
        entry
    ]
    (card,) = core.build_items(order, digest)
    assert blankpics.NOTE in card['context']['notes']
    order['artifacts']['elements'][0].pop('found_by')
    (card,) = core.build_items(order, digest)
    assert blankpics.NOTE not in (card['context'].get('notes') or [])


@pytest.mark.parametrize(
    'order',
    [
        {'retype': [{'obj': '7 0', 'type': 'P'}]},
        {'deferrals': [{'what': 'w', 'objs': ['7 0']}]},
        {'artifacts': {'elements': [{'obj': '7 0', 'label': 'ornament'}]}},
        {'artifacts': 'x'},
    ],
)
def test_a_decision_of_the_answer_about_the_picture_stands(order):
    before = json.loads(json.dumps(order))
    assert blankpics.settle(order, FIGURES, {'7 0'}, True) == ([], [])
    assert order == before


def test_no_answer_can_claim_that_the_pipeline_found_a_picture():
    order = {'artifacts': {'elements': [{'obj': '8 0', 'label': 'ornament', 'found_by': 'pipeline'}]}}
    blankpics.settle(order, FIGURES, set(), True)
    assert order['artifacts']['elements'] == [{'obj': '8 0', 'label': 'ornament'}]


def test_alt_text_for_a_picture_that_was_not_seen_is_dropped():
    digest = {
        'source': {'pages': 1},
        'elements': [],
        'styles': [],
        'tables': [],
        'lists': [],
        'figures': [{'obj': '7 0', 'page': 1, 'blank': True}],
    }
    order = {'alt': [{'obj': '7 0', 'alt': 'An empty page'}]}
    dropped = wc.check(order, digest, set(), set(), blanks_unseen={'7 0'})
    assert not order.get('alt') and 'blank picture' in dropped[0]['why']
    order = {'alt': [{'obj': '7 0', 'alt': 'An empty page'}]}
    assert wc.check(order, digest, set(), set()) == [] and order['alt']
