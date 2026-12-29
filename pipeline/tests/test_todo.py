"""test_todo.py: #223 (Report page): the "To-Do" steps (lib/todo.py), one per unmet requirement of "Ready to Ship?",
each with its value, its reason without the outer parentheses and its step, built from a record (01 B5, review 02 M6 and
M8). No PDF, no model.

    python -m pytest tests/test_todo.py -q
"""

import pytest
from lib import glance as G, todo as T

OK = lambda what: {'what': what, 'ok': True, 'text': 'Approved'}


def g_with(**ship):
    """A glance whose ship lines are OK except the ones given as name=text."""
    names = {
        'wo': 'Work order approved on the review page',
        'ocr': 'OCR text approved',
        'safety': 'Safety checks',
        'lang': G.SHIP_LANG,
        'eval': G.SHIP_EVAL,
    }
    out = []
    for k, what in names.items():
        out.append({'what': what, 'ok': False, 'text': ship[k]} if k in ship else OK(what))
    return {'ship': out, 'safety': []}


def one(g, record=None, labels=None):
    st = T.steps(g, record or {}, labels)
    assert len(st) == 1
    return st[0], T.standalone(st[0])


def test_the_value_and_its_reason_without_the_outer_parentheses():
    assert T.split('Not Approved (65 decisions not reviewed; the AI left 2 (two) open)') == (
        'Not Approved',
        '65 decisions not reviewed; the AI left 2 (two) open',
    )
    assert T.split('Approved') == ('Approved', '')
    assert T.split('Not Reviewed (OCR text on PDF 3); corrections waiting') == (
        'Not Reviewed',
        'OCR text on PDF 3; corrections waiting',
    )
    assert T.split('Approved (Kim on December 19, 2026). 2 words were replaced since.') == (
        'Approved',
        'Kim on December 19, 2026. 2 words were replaced since.',
    )


@pytest.mark.parametrize(
    'ship, record, key, words',
    [
        (
            {'wo': 'Not Approved (Session 2 is finished but not applied)'},
            {'review': {'pending': {'status': 'finished', 'session': 2}}},
            'wo:apply',
            'select "Apply Session 2"',
        ),
        ({'wo': 'Not Approved (applied without a review)'}, {}, 'wo:review', 'then select "Finish review"'),
        ({'ocr': 'Not Reviewed (OCR text on PDF 3)'}, {}, 'ocr:review', 'Compare the OCR text with the scan'),
        (
            {'ocr': 'Waiting for a Language Reader (sent by Kim on 2 December 2026)'},
            {},
            'ocr:reader',
            'A person who reads the language',
        ),
        (
            {'lang': 'Not Reviewed (4 word forms to decide on the review page)'},
            {},
            'lang:review',
            '"Languages" section',
        ),
        ({'lang': 'Not Done (the language step was turned off)'}, {}, 'lang:notdone', 'language step turned on'),
        (
            {'lang': 'Not Done (the language step was turned off)'},
            {'hand_edit': {'to': 'review'}},
            'lang:notdone-edit',
            'This book requires a new full run from its original.',
        ),
        ({'eval': 'Not Completed'}, {}, 'eval:do', 'record PAC 2026 and the screen-reader test'),
    ],
)
def test_each_requirements_step(ship, record, key, words):
    st, text = one(g_with(**ship), record)
    assert st['key'] == key and words in text
    assert st['value'] == T.split(list(ship.values())[0])[0]


def test_a_case_with_no_key_gets_no_guessed_step():
    st, text = one(g_with(lang='Something New (a value from later code)'))
    assert st['key'] is None and text == '' and st['why'] == 'a value from later code'


def test_a_failed_safety_check_comes_first():
    st = T.steps(g_with(eval='Not Completed', safety='Failed (text unchanged)'), {})
    assert [s['name'] for s in st] == ['Safety Checks', 'Accessibility Evaluation']


# ------------------------------------------------------------------ Safety Checks (A4, review 02 M6)
def untagged_rec(by_kind, chars=0, role='original', added=None):
    return {
        'document': {'sha256': 'a' * 64},
        'verify': {
            'input': {'role': role, 'sha256': 'a' * 64},
            'untagged_chars': chars,
            'language': {'not_in_tree': 0},
            'untagged_objects': {'total': sum(by_kind.values()), 'by_kind': by_kind, 'top_pages': [[5, by_kind]]},
            'untagged_added': added or {'chars': 0, 'objects': 0, 'orphan_runs': 0, 'pages': []},
        },
    }


def safety_g(record, failed=()):
    """The glance's five damage checks as glance() and with_release() leave them for this record."""
    saf = [{'what': label, 'ok': label not in failed and label != G.UNTAGGED} for _, label in G.SAFETY]
    if G.untagged_state(record)[0] == 'ok':
        saf[2]['ok'] = True
    saf = [G.untagged_entry(x, record) for x in saf]
    ok, text = G.safety_line(saf)
    return {'ship': [{'what': 'Safety checks', 'ok': ok, 'text': text}], 'safety': saf}


@pytest.mark.parametrize(
    'by_kind, chars, what, it',
    [
        ({'text': 72}, 1560, 'text', 'it'),
        ({'image': 2}, 0, 'images', 'them'),  # review 06 R3: moralfoods' two images
        ({'image': 1}, 0, 'image', 'it'),
        ({'text': 72, 'image': 1}, 1560, 'text and image', 'them'),
        ({'path': 3}, 0, 'content', 'it'),
    ],
)
def test_not_met_names_what_is_left_and_the_button(by_kind, chars, what, it):
    r = untagged_rec(by_kind, chars)
    st, text = one(safety_g(r), r)
    assert st['key'] == 'safety:untagged' and st['value'] == 'Not Met'
    assert text == (
        f'Tag the listed {what}, or mark {it} as decoration, in Acrobat, then bring it back with '
        '"Bring back an edited PDF" on this book\'s run page.'
    )


def test_not_checked_an_old_run_and_a_run_with_fewer_checks():
    r = untagged_rec({'text': 3}, 40, role=None)
    del r['verify']['input']
    st, text = one(safety_g(r), r)
    assert (
        st['key'] == 'safety:notchecked'
    )  # review 06 R5: the reason on the grey line, the action in the step, once each
    assert st['why'] == 'this run was made before the check compared the result with its input'
    assert text == 'Run the book again to check it.'
    g = {'ship': [{'what': 'Safety checks', 'ok': False, 'text': G.safety_line([])[1]}], 'safety': []}
    s = one(g)[0]
    assert (
        s['why'] == 'only 0 of the 5 checks were recorded for this run'
        and T.standalone(s) == 'Run the book again to check it.'
    )


@pytest.mark.parametrize(
    'failed, why',
    [
        ({'text unchanged'}, 'Failed check: text unchanged'),
        ({'pages look the same', 'text unchanged'}, 'Failed checks: pages look the same, text unchanged'),
    ],
)
def test_the_failed_step_names_its_checks_and_folds_the_five(failed, why):
    """review 06 R1: "Failed check: …" as in the design's scan state, with the five checks folded under the step."""
    r = untagged_rec({}, 0)
    r['verify'].update(pixel_pages_differing=[3], text_pages_changed=[4])
    st, _ = one(safety_g(r, failed=failed), r)
    assert st['key'] == 'safety:damage' and st['why'] == why and st['fold'] is True


def test_failed_says_what_changed_and_where():
    r = untagged_rec({'text': 3}, 40, added={'chars': 40, 'objects': 3, 'orphan_runs': 0, 'pages': [7]})
    r['verify'].update(pixel_pages_differing=[3], text_pages_changed=[])
    st, text = one(safety_g(r, failed={'pages look the same'}), r, labels={'3': 'ii'})
    assert st['key'] == 'safety:damage' and st['value'] == 'Failed' and st['pages'] == [3, 7]
    assert text == (
        'Do not ship this result. The pipeline changed how the page looks on PDF 3 (printed ii); left content untagged '
        'that its input had tagged on PDF 7, which it must never do. The pages are marked under "Pages", and their '
        'details show what changed. Keep the record (ZIP): it holds the evidence for a fix.'
    )


def test_failed_with_no_page_names_the_font_or_the_entry():
    r = untagged_rec({}, 0)
    r['verify'].update(
        fonts={'unreadable': [{'font': 'ABCDEF+Minion', 'render_modes': ['0'], 'pages': 4}]},
        index={'dangling': 1, 'dangling_examples': [{'index': 'IDTree', 'id': 'x1', 'page': None}]},
    )
    st, text = one(safety_g(r, failed={'every font readable', 'tag-tree index points into the tree'}), r)
    assert text == (
        'Do not ship this result. The pipeline left 1 tag-tree index entry pointing outside the tree; left the font '
        'program of ABCDEF+Minion unreadable, which it must never do. Keep the record (ZIP): it holds the evidence '
        'for a fix.'
    )
    assert 'None' not in text and '"Pages"' not in text and st['pages'] == []


def test_failed_on_a_wrong_input_says_the_check_could_not_be_completed():
    r = untagged_rec({'text': 3}, 40, role='intake')
    r['intake'] = {'result': {'pdf': None}}
    st, text = one(safety_g(r), r)
    assert st['key'] == 'safety:damage'
    assert text == (
        'Do not ship this result. The check of untagged content could not be completed: the run was checked as made '
        "from intake's tagged PDF, but it was made from the original PDF. Keep the record (ZIP): it holds the evidence for a fix."
    )


def test_failed_on_intakes_own_result_names_its_pages():
    r = untagged_rec({'text': 3}, 40, role='intake')
    r['intake'] = {'result': {'pdf': 'intake.pdf'}}
    st, text = one(safety_g(r), r)
    assert (
        'The pipeline left text or objects untagged in the PDF it tagged itself on PDF 5, which it must never do.'
        in text
    )
