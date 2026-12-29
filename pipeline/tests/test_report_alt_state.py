"""What review.md says about each figure's alt text (#227, 224b M-3 and M-4, 225r C10): written, not applied, missing or kept.
Made-up runs, no book content.

    python -m pytest tests/test_report_alt_state.py -q
"""

import pytest

from lib import structrows as SR
from test_band_whole_lines import report

FIGS = {
    'figures': [
        {'obj': '5 0', 'page': 1, 'alt': 'A boat'},
        {'obj': '6 0', 'page': 2, 'alt': None},
        {'obj': '7 0', 'page': 3, 'alt': 'A net'},
        {'obj': '8 0', 'page': 4, 'alt': ' '},
        {'obj': '9 0', 'page': 5, 'alt': None},
    ]
}
ALTS = {'alt': [{'obj': '5 0', 'alt': 'A red boat'}, {'obj': '6 0', 'alt': 'A blue net'}]}
WROTE, NOT, NONE, KEPT = (
    'Alt Text Written or Changed by the AI',
    'Alt Text Not Applied',
    'Figures without Alt Text',
    'Figures That Kept Their Existing Alt Text',
)


def parts(tmp_path, log=None, order=None, digest=FIGS, deferrals=None):
    """{heading: (its count, its table rows)} of the sections about alt text."""
    md, _ = report(tmp_path, [], log or {}, order={**ALTS, **(order or {})}, digest=digest, deferrals=deferrals)
    out = {}
    for part in md.split('\n### ')[1:]:
        head, body = part.split('\n', 1)
        name, _, count = head.split('. ', 1)[1].rpartition(' (')
        if name.lower() in [x.lower() for x in (WROTE, NOT, NONE, KEPT)]:
            out[next(x for x in (WROTE, NOT, NONE, KEPT) if x.lower() == name.lower())] = (
                int(count.rstrip(')')),
                [l for l in body.split('\n#')[0].splitlines() if l.startswith('| PDF')],
                body,
            )
    return out


def test_a_refused_alt_text_is_not_listed_as_written(tmp_path):
    p = parts(tmp_path, {'rejected': [{'op': 'alt 6 0', 'why': 'it repeats the page'}]})
    assert p[WROTE][:2] == (1, ['| PDF 1 | A boat | A red boat |']) and p[NOT][:2] == (
        1,
        ['| PDF 2 | — | A blue net |'],
    )


def test_with_nothing_refused_there_is_no_such_section(tmp_path):
    p = parts(tmp_path)
    assert p[WROTE][0] == 2 and NOT not in p


def test_a_text_a_person_changed_or_wrote_is_not_counted_as_the_ais(tmp_path):
    p = parts(tmp_path)
    assert 'A person wrote' not in p[WROTE][2]
    (tmp_path / 'b').mkdir()
    p = parts(tmp_path / 'b', order={'alt': [{**ALTS['alt'][0], 'changed_by': 'person'}, ALTS['alt'][1]]})
    assert 'A person wrote or changed 1 of these texts: PDF 1.' in p[WROTE][2]
    (tmp_path / 'c').mkdir()
    p = parts(tmp_path / 'c', order={'alt': [ALTS['alt'][0], {**ALTS['alt'][1], 'why': 'added by Kim in review'}]})
    assert 'A person wrote or changed 1 of these texts: PDF 2.' in p[WROTE][2]


def test_a_step_stopped_by_an_error_wrote_only_the_texts_before_it(tmp_path):
    p = parts(tmp_path, {'failed': [{'op': 'alt', 'error': 'x'}], 'applied': {'figure: alt text': 1}})
    assert p[WROTE][:2] == (1, ['| PDF 1 | A boat | A red boat |']) and p[NOT][1] == ['| PDF 2 | — | A blue net |']
    (tmp_path / 'b').mkdir()
    p = parts(tmp_path / 'b', {'failed': [{'op': 'alt', 'error': 'x'}]})
    assert WROTE not in p and p[NOT][0] == 2


def test_a_figure_without_alt_text_is_not_listed_as_keeping_it(tmp_path):
    p = parts(tmp_path)
    assert p[KEPT][:2] == (1, ['| PDF 3 | A net |'])
    assert (
        p[NONE][:2] == (2, ['| PDF 4 | No decision was made |', '| PDF 5 | No decision was made |'])
        and 'inside a line of text' not in p[NONE][2]
    )


@pytest.mark.parametrize(
    'd',
    [
        {'pages': [4], 'topic': 'Figures and Alt Text'},
        {'page_range': [3, 4], 'topic': 'Figures and Alt Text'},
        {'pages': [4], 'what': 'The map could not be described'},
    ],
)
def test_a_figure_the_ai_deferred_is_said_to_be_deferred(tmp_path, d):
    rows = parts(tmp_path, deferrals=[{'what': 'Two pages', 'why': 'unclear', **d}])[NONE][1]
    assert rows == [
        '| PDF 4 | Deferred to a person by the AI (see "Deferred by the AI") |',
        '| PDF 5 | No decision was made |',
    ]


def test_a_deferral_about_something_else_on_the_page_is_not_about_its_figure():
    assert SR.figures_deferred(
        [
            {'what': 'The picture page is garbled', 'pages': [4], 'topic': 'OCR and Text'},
            {'what': 'A list', 'pages': [4]},
            'x',
        ]
    ) == (set(), False)


@pytest.mark.parametrize(
    'what,pages,said',
    [
        ('Tiny images inside running text', [5], 'Deferred'),
        ('Tiny images inside running text', [4], 'No decision'),
        ('A map', [5], 'No decision'),
    ],
)
def test_the_tiny_images_are_deferred_together(tmp_path, what, pages, said):
    figs = {
        'figures': [
            *({**f, 'glyph_in_text': True} if f['obj'] == '9 0' else f for f in FIGS['figures']),
            {'obj': '10 0', 'page': 9, 'glyph_in_text': True},
        ]
    }
    rows = parts(
        tmp_path, digest=figs, deferrals=[{'what': what, 'why': 'x', 'pages': pages, 'topic': 'Figures and Alt Text'}]
    )[NONE][1]
    assert next(r for r in rows if r.startswith('| PDF 9 ')).startswith(f'| PDF 9 | {said}')


@pytest.mark.parametrize('op', ['artifact 9 0', 'artifact stain (9, 0)'])
def test_a_refused_decoration_is_still_a_figure_without_alt_text(tmp_path, op):
    order = {'artifacts': {'elements': [{'obj': '8 0', 'label': 'stain'}, {'obj': '9 0', 'label': 'stain'}]}}
    p = parts(tmp_path, {'rejected': [{'op': op, 'why': 'x'}]}, order)
    assert p[NONE][1] == ['| PDF 5 | Marked as decoration by the AI, not applied (see "Decisions Not Applied") |']
    (tmp_path / 'b').mkdir()
    assert NONE not in parts(tmp_path / 'b', order=order)


def test_a_tag_that_is_no_figure_any_more_or_has_spoken_text_is_left_out(tmp_path):
    order = {'retype': [{'obj': '8 0', 'type': 'H2'}], 'actual_text': [{'obj': '9 0', 'text': 'a'}]}
    assert NONE not in parts(tmp_path, order=order)
    (tmp_path / 'b').mkdir()  # refused: still a figure, and still without spoken text
    p = parts(
        tmp_path / 'b', {'rejected': [{'op': 'retype 8 0', 'why': 'x'}, {'op': 'actual_text 9 0', 'why': 'x'}]}, order
    )
    assert p[NONE][0] == 2
    (tmp_path / 'c').mkdir()
    assert parts(tmp_path / 'c', order={'retype': [{'obj': '8 0', 'type': 'Figure'}]})[NONE][0] == 2


def test_a_tiny_image_in_a_line_of_text_is_said_to_be_one(tmp_path):
    figs = {'figures': [{**f, 'glyph_in_text': True} if f['obj'] == '9 0' else f for f in FIGS['figures']]}
    p = parts(tmp_path, digest=figs)
    assert (
        p[NONE][1]
        == ['| PDF 4 | No decision was made |', '| PDF 5 | No decision was made. A tiny image inside a line of text |']
        and 'spoken text (ActualText) instead' in p[NONE][2]
    )
