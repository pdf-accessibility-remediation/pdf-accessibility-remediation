"""#227: beside an AI deferral that says pages have no tagged text, the report says what the pipeline found there: probably blank, a
picture, print no tag holds, hidden text, or tagged text (lib/structrows.py page_states(), page_notes()). The deferral still counts.
Synthetic."""

import os, sys, json, shutil, subprocess
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import glance as G, sections as S, structrows as R
from test_verify_inline import build

NO = {'what': 'Pages have no tagged text', 'why': 'They may be blank.', 'topic': 'Other'}


def ai(*pages, **kw):
    return dict(NO, pages=list(pages), **kw)


def note(states, d, labels=None):
    return R.page_notes({'page_state': states}, [d], labels).get(0)


def page(n, *runs, hidden=()):
    return {'page': n, 'runs': [('', m, a) for m, a in runs], 'hidden': list(hidden)}


def states(pages, held=None, light=None, owned=()):
    """held: {page: types}; light: {page: share of the page not white, the hidden characters left out}; owned: the runs a tag holds."""
    return R.page_states(
        pages,
        lambda p, s, m: 'tag' if (p, m) in owned else None,
        lambda p: (held or {}).get(p, set()),
        lambda p, boxes: (light or {}).get(p, 0),
    )


# ---------------------------------------------------------------- what stands on a page
def test_every_state_is_told_apart():
    got = states(
        [
            page(1, (0, False)),
            page(2, (0, False)),
            page(3),
            page(4),
            page(5),
            page(6, (None, True)),
            page(7),
            page(8, (0, False)),
        ],
        held={3: {'Figure', 'Document'}, 4: {'P'}},
        light={3: 0.3, 4: 0.2, 5: 0.2},
        owned={(1, 0), (8, 0)},
    )
    assert got == {
        'text': [[1, 1], [8, 8]],
        'loose': [2],
        'Figure': [3],
        'held': [4],
        'ink': [5],
        'hidden': [6],
        'blank': [7],
    }


def test_a_page_other_checks_list_as_untagged_still_has_its_state():
    """find() leaves such a page to the untagged-content check (skip); the note must not say it has tagged text."""
    got = states([page(4, (0, False), (None, False))])
    assert got == {'loose': [4]}
    assert note(got, ai(4)) == "The pipeline's check: PDF 4 has text that no tag holds."


def test_a_faint_picture_is_not_blank():
    """Light grey ink counts (verify.py: lighter than 200 of 255 is white here), with a Figure tag or without one."""
    assert states([page(1), page(2)], held={1: {'Figure'}}, light={1: 0, 2: 0.025}) == {'Figure': [1], 'ink': [2]}


def test_a_speck_is_not_print():
    assert states([page(1)], light={1: R.INK}) == {'blank': [1]}


def test_a_hidden_page_number_is_not_tagged_text_nor_ink():
    """The number's own ink is painted over (its boxes), so only other print makes the page more than hidden text."""
    seen = []
    got = R.page_states(
        [page(1, (None, True), hidden=[(10, 700, 20, 710)])],
        lambda *a: None,
        lambda p: set(),
        lambda p, boxes: seen.append(boxes) or 0,
    )
    assert got == {'hidden': [1]} and seen == [[(10, 700, 20, 710)]]
    assert note(got, ai(1)) == "The pipeline's check: the only text on PDF 1 is hidden from screen readers."


def test_verify_counts_light_grey_and_leaves_hidden_text_out(tmp_path):
    """verify.py's own drawing of the page: a light grey block is print, a hidden page number is not, also beside no other print."""
    number, grey = (
        b'/Artifact BMC BT /F1 14 Tf 100 100 Td (1234567) Tj ET EMC',
        b'/Artifact BMC 0.7 g 60 160 90 90 re f EMC',
    )
    content = [b'BT /F1 14 Tf 60 200 Td (Words) Tj ET', grey, number, number + b' ' + grey, b'']

    def bare(pdf, pages, res):  # build() starts each page with a tagged word: only page 1 keeps it
        for pg, c in list(zip(pages, content))[1:]:
            pg.Contents = pdf.make_stream(c)
        for n in list(pdf.Root.StructTreeRoot.K.K)[1:]:
            n.K = pikepdf.Array()

    a = build(str(tmp_path / 'a.pdf'), content, 'inline', extra=bare)
    b = str(tmp_path / 'b.pdf')
    shutil.copyfile(a, b)
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), a, b],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    with open(b + '.verify.json', encoding='utf-8') as f:
        got = json.load(f)['structure_rules']['page_state']
    assert got == {'text': [[1, 1]], 'ink': [2, 4], 'hidden': [3], 'blank': [5]}


# ---------------------------------------------------------------- what the report says
def test_all_blank():
    assert (
        note({'blank': [3, 9]}, ai(3, 9))
        == "The pipeline's check found almost no ink on these pages, so they are probably blank."
    )
    assert (
        note({'blank': [3]}, ai(3)) == "The pipeline's check found almost no ink on this page, so it is probably blank."
    )


def test_some_blank_some_a_picture():
    assert (
        note({'blank': [3, 4], 'Figure': [9]}, ai(3, 4, 9))
        == "The pipeline's check found almost no ink on PDF 3–4, so they are probably blank. PDF 9 holds a picture and no tagged text."
    )


def test_a_picture_only():
    assert note({'Figure': [5]}, ai(5)) == "The pipeline's check: PDF 5 holds a picture and no tagged text."


def test_a_printed_number_given_for_the_pdf_page():
    st, labels = {'text': [[1, 9], [11, 30]], 'blank': [10]}, {p: str(p - 6) for p in range(7, 31)}
    assert (
        note(st, ai(4), labels)
        == "The pipeline's check: PDF 4 has tagged text. The page printed 4 is PDF 10, which is probably blank."
    )
    assert (
        note(st, ai(5), labels) == "The pipeline's check: PDF 5 has tagged text."
    )  # printed 5 has text as well: no guess
    assert note(st, ai(4)) == "The pipeline's check: PDF 4 has tagged text."  # no printed numbers known


@pytest.mark.parametrize(
    'state, says',
    [
        ('hidden', 'has only text that is hidden from screen readers'),
        ('blank', 'is probably blank'),
        ('Figure', 'holds a picture and no tagged text'),
    ],
)
def test_a_page_named_by_its_number_and_by_its_place_is_explained_once(state, says):
    st, labels = {'text': [[1, 9]], state: [12]}, {12: '4'}
    assert (
        note(st, ai(4, 12), labels)
        == f"The pipeline's check: PDF 4 has tagged text. The page printed 4 is PDF 12, which {says}."
    )
    assert '13' in note(
        {'text': [[1, 9]], state: [12, 13]}, ai(4, 12, 13), labels
    )  # another page keeps its own sentence


def test_two_pages_with_the_same_printed_number_name_neither():
    st = {'text': [[1, 9]], 'blank': [10, 20]}
    assert note(st, ai(4), {10: '4', 20: '4'}) == "The pipeline's check: PDF 4 has tagged text."


def test_a_page_range():
    assert (
        note({'text': [[1, 3]], 'blank': [4, 5, 6]}, dict(NO, page_range=[4, 6]))
        == "The pipeline's check found almost no ink on these pages, so they are probably blank."
    )


def test_only_a_deferral_that_says_so_gets_a_note():
    st = {'blank': [3]}
    for what in (
        'Tables are untagged text',
        'Some text may be tagged in the wrong order',
        'Pages hold no text of interest',
        'The text is not tagged as a heading',
        'No text is tagged as a list',
        'The text was not tagged as body text',
        'Arabic text is not tagged with its language',
        'Arabic text is not tagged for language',
        'The text is not tagged correctly',
        'The text is not tagged in its own language',
        'Alternative text is not tagged',
        'Alt text was not tagged',
    ):
        assert note(st, dict(ai(3), what=what)) is None, what
    for what in (
        'These pages are without tagged text',
        'No text is tagged on these pages',
        'No text has been tagged here',
        'Text is not tagged on PDF 3',
        'The text was not tagged.',
        'No text is tagged in these pages',
    ):
        assert note(st, dict(ai(3), what=what)), what


def test_a_record_made_before_the_states_gets_no_note():
    assert R.page_notes({'unreachable': []}, [ai(3)]) == {} == R.page_notes(None, [ai(3)])


# ---------------------------------------------------------------- it still counts
def test_the_deferral_still_counts_and_carries_the_note():
    """A page that looks blank to the check can hold print too faint for it, so nothing leaves the count."""
    secs = [
        {
            'key': 'automated-checks',
            'level': 2,
            'n': None,
            'title': 'Automated Checks',
            'anchor': 'automated-checks',
            'items': [
                {'kind': 'row', 'text': f'| {n} | OK | fine |', 'id': f'automated-checks-{i}'}
                for i, (n, _) in enumerate(G.SAFETY)
            ],
        },
        {
            'key': 'deferred-by-the-ai',
            'level': 3,
            'n': 8,
            'title': '8. Deferred by the AI',
            'anchor': '8-deferred-by-the-ai',
            'items': [
                {
                    'kind': 'li',
                    'text': '- **Pages have no tagged text**: They may be blank.',
                    'id': 'ai-1',
                    'key': 'ai:0',
                    'pages': [3],
                }
            ],
        },
    ]
    rec = {
        'document': {'pages': 9},
        'sections_version': S.VERSION,
        'sections': secs,
        'workorder': {'deferrals': [ai(3)]},
        'verify': {'structure_rules': {'page_state': {'text': [[1, 2], [4, 9]], 'blank': [3]}}},
    }
    g = G.glance(rec, None, sections=secs)
    assert g['needs_person']['ai_deferrals'] == g['needs_person']['total'] == 1
    assert [i['note'] for i in g['issues']] == [
        "The pipeline's check found almost no ink on this page, so it is probably blank."
    ]
