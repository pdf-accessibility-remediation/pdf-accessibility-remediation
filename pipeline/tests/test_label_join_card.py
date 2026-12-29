"""The review page's list of chapter labels that were joined to their titles: a closed fold in which nothing has to be decided. "Keep separate" and
"Clear choice" change what is sent, a later session opens with the choice, and a choice that came with an edited PDF can be taken back.

    python -m pytest tests/test_label_join_card.py -q
"""

import json
import re

import pytest
from test_hidden_lines_list import BROWSER, drawn
from test_label_join_review import FIRST, SECOND, cards, pressed
from test_review_views import PAGE

from lib import labeljoin
from review.decisions import add_entries

KEPT = {'page': 3, 'text': 'CHAPTER 1', 'into': 'The Harbor', 'by': 'Kim', 'on': '2026-12-27'}
SECTION = 'els["joined-labels"].innerHTML'
PRESS = """
const pressOn = (t, what) => labelClicks.forEach(f => f({ target: { closest: q => q === 'button[data-lj]' ? { dataset: { lj: what }, closest: () => ({ dataset: { aid: t.id } }) } : null } }));
"""


@pytest.fixture
def show(tmp_path, monkeypatch):
    """The page with these cards. say: a script run at its end, in which pressOn(card, 'separate' | 'join' | 'undo') presses a card's button."""

    def run(offered, say, **own):
        # the fake browser keeps no listeners: the section's own is caught where it is added
        monkeypatch.setattr(
            'test_hidden_lines_list.BROWSER',
            BROWSER
            + "const labelClicks = []; els['joined-labels'] = any({ id: 'joined-labels', dataset: {}, addEventListener: (_, f) => labelClicks.push(f) });\n"
            + PRESS,
        )
        return drawn(tmp_path, monkeypatch, items=[], addable={labeljoin.KIND: offered}, say=say, **own)

    return run


def test_the_list_is_a_closed_fold_with_nothing_to_decide(show):
    closed, card, nav, finish = show(
        cards(FIRST, SECOND),
        f'[{SECTION}, ljCard(LABELJ[0]), (nav(), els.navList.innerHTML), approvalsLine().filter(Boolean)]',
    )
    assert 'Chapter Labels and Their Titles (2)</h2>' in closed and 'No choice is needed.' in closed
    assert '<details class="long-list" data-long="label-joins"><summary>' in closed and '<li' not in closed
    assert 'PDF 3 · “CHAPTER 1”</h3>' in card and 'review_pages/page_003.png' in card
    assert 'Joined automatically: screen readers read “CHAPTER 1” and “The Harbor” as one heading.' in card
    assert '>Keep separate</button>' in card and 'aria-label="Keep separate: “CHAPTER 1”, PDF 3"' in card
    assert 'Clear choice' not in card and 'class="yes"' not in card
    assert '<span>Chapter Labels and Their Titles</span><span>2</span>' in nav
    assert finish == [], 'a pair without a choice is no open question'
    assert not re.search(r'lj:\d|label_join|keep_apart', re.sub(r'(id|data-aid)="[^"]*"', '', card + closed))


def test_keep_separate_is_sent_and_clear_choice_sends_nothing(show):
    offered = cards(FIRST, SECOND)
    no_name, sent, card, words, intro, cleared, back = show(
        offered,
        '(() => { const [t] = LABELJ; state.reviewer = ""; pressOn(t, "separate"); const out = [state.additions.length]; state.reviewer = "Kim"; '
        'pressOn(t, "separate"); out.push(JSON.parse(JSON.stringify(state.additions)), ljCard(t), approvalsLine().filter(Boolean).concat(TW_OWN.label_join(state.additions[0].value), cardAdds().length), '
        f'{SECTION}); pressOn(t, "undo"); out.push(state.additions.length, ljCard(t)); return out; }})()',
    )
    assert no_name == 0, 'the record says who chose, so a name comes first'
    (press,) = sent
    assert (press['kind'], press['target']) == (labeljoin.KIND, offered[0]['target'])
    assert press['value']['choice'] == 'separate' and press['value']['by'] == 'Kim'
    assert re.fullmatch(r'\d{4}-\d\d-\d\d', press['value']['on'])
    assert 'Choice: “CHAPTER 1” is kept separate and read as its own paragraph above the heading “The Harbor”.' in card
    assert '>Clear choice</button>' in card and 'Keep separate</button>' not in card and 'class="yes"' in card
    assert words == [
        '1 chapter label will be kept separate from its title.',
        'Kept separate from its title',
        0,
    ], 'and it is no card under "Added by You"'
    assert 'Kept separate now: 1 of 2.' in intro
    assert cleared == 0 and '>Keep separate</button>' in back and 'Joined automatically:' in back
    # what the page sends is what the server takes
    order = {}
    assert add_entries(order, sent, {labeljoin.KIND: offered}, 'Kim') == []
    assert [(it['page'], it['text'], it['into'], it['by']) for it in order[labeljoin.KEY]] == [
        (3, 'CHAPTER 1', 'The Harbor', 'Kim')
    ]


def test_a_later_session_opens_with_the_choice_and_clear_choice_joins_again(show):
    offered = cards(FIRST, SECOND, order={labeljoin.KEY: [KEPT]})
    assert offered[0]['context']['status'] == 'separate' and 'stands' not in offered[0]
    mine = json.dumps(pressed(offered[0], 'separate', by='Kim', on='2026-12-27'))
    first, cleared = show(
        offered,
        f'(() => {{ const [t] = LABELJ; state.reviewer = "Lee"; state.additions = [{mine}]; const a = ljCard(t); pressOn(t, "undo"); return [a, ljCard(t)]; }})()',
    )
    assert 'Choice: “CHAPTER 1” is kept separate' in first and '>Clear choice</button>' in first
    assert 'From "Finish review" on, “CHAPTER 1” and “The Harbor” are read as one heading.' in cleared
    assert '>Keep separate</button>' in cleared
    order = {}
    assert add_entries(order, [], {labeljoin.KIND: offered}, 'Lee') == [] and labeljoin.KEY not in order


def test_a_choice_that_came_with_an_edited_pdf_can_be_joined_again(show):
    order = {labeljoin.KEY: [KEPT]}
    offered = labeljoin.addable(labeljoin.offers({}, order), ai=order)
    assert offered[0]['stands'] is True
    first, sent, card, words, back = show(
        offered,
        '(() => { const [t] = LABELJ; state.reviewer = "Lee"; const out = [ljCard(t)]; pressOn(t, "join"); out.push(JSON.parse(JSON.stringify(state.additions)), ljCard(t), '
        'approvalsLine().filter(Boolean)); pressOn(t, "undo"); out.push(ljCard(t)); return out; })()',
    )
    assert 'Kept separate: “CHAPTER 1” is read as its own paragraph above the heading “The Harbor”.' in first
    assert 'This was chosen in the review this edited PDF came from.' in first and '>Join again</button>' in first
    assert 'Choice: “CHAPTER 1” and “The Harbor” are read as one heading.' in card and '>Clear choice</button>' in card
    assert words == ['1 chapter label will be joined to its title again.']
    assert back == first
    assert add_entries(order, sent, {labeljoin.KIND: offered}, 'Lee') == [] and labeljoin.KEY not in order


def test_a_jump_opens_the_fold_on_the_right_page_of_the_list(show):
    many = cards(*({**FIRST, 'page': 10 + n, 'text': f'CHAPTER {n}'} for n in range(1, 13)))
    opened, other = show(
        many, f'[(turnTo("card-" + LABELJ[11].id), {SECTION}), (turnTo("card-none"), LONG["label-joins"].page)]'
    )
    assert ' open><summary>' in opened and 'PDF 22 · “CHAPTER 12”' in opened and 'PDF 11 ·' not in opened
    assert other == 2


def test_a_title_that_is_not_known_is_still_a_sentence(show):
    (bare,) = cards(order={labeljoin.KEY: [{'page': 3, 'text': 'CHAPTER 1'}]})
    assert bare['context']['note'] == 'Kept separate: “CHAPTER 1” is read as its own paragraph above its title.'
    mine = json.dumps(pressed(bare, 'separate', by='Kim', on='2026-12-27'))
    card = show([bare], f'(state.additions = [{mine}], ljCard(LABELJ[0]))')
    assert 'read as its own paragraph above its title.' in card


def test_the_page_beside_a_pair_keeps_its_proportions():
    """The picture is 440 px high at most, as its width is worked out for: the 220 px of a card's pictures would press it flat."""
    rule = re.search(r'#joined-labels \.imgs img \{ max-height: (\d+)px; \}', PAGE)
    assert rule and f'picBeside(pagePic(t.page, {rule[1]}), ' in PAGE[PAGE.index('function ljCard(t)') :]


def test_clear_choice_stands_at_the_right_end_of_its_row():
    assert re.search(r', \.clear \{[^}]*margin-left: auto', PAGE)
    assert 'clearBtn(\'data-lj="undo"\', name)' in PAGE
