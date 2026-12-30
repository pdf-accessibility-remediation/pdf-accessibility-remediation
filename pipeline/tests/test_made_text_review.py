"""The headings that apply.py made ordinary text, on their way through a review: listed on the page, made headings again by a person, written into the final
decisions as a `retype`, kept by a reload and by the next session, and taken back there. Made-up books only.

    python -m pytest tests/test_made_text_review.py -q
"""

import copy
import json
import os
import re
import urllib.request

import pytest
from ports import serving
from test_band_rules import apply
from test_hidden_lines_list import BROWSER, drawn
from test_restore_lines import body
from test_review_sessions import run_folder, up
from test_review_views import PAGE
from test_unhidden_heads import RULE, scanned, type_of

from lib import workorder_check
from review import core, madetext, server, sessions
from review.decisions import add_entries

HEAD = {'obj': '31 0', 'page': 4, 'text': 'Harbor Days', 'was': 'H2', 'how': 'running_head', 'rule': 2}
SUB = {'obj': '30 0', 'page': 2, 'text': 'A Town by the Sea', 'was': 'H1', 'how': 'title', 'into': 'The Harbor'}
IDS = ['add:retype:30 0', 'add:retype:31 0']


def digest(**more):
    return {
        'source': {'pages': 5},
        'page_map': ['1|i', '2|ii', '3|1', '4|2', '5|3'],
        'elements': [],
        'figures': [],
        'headings': [
            {'obj': row['obj'], 'page': row['page'], 'text': row['text'], 'style': row['was'], 'level': row['was']}
            for row in (SUB, HEAD)
        ],
        **more,
    }


def shown(*lines, ai=None, dg=None, **more):
    """The page's data for a trial run with these lines in its log."""
    ai, dg = ai or {}, dg or digest()
    trial = core.trial_result({'made_text': list(lines), 'applied': {}}, 1.0, {})
    data = {'addable': core.addable(ai, dg), 'reading_order': {'dryrun': trial}}
    madetext.show(data, dg, ai, **more)
    return data


def levels(order):
    return {row['obj']: row['type'] for row in order.get('retype') or []}


# ------------------------------------------------------------------ what a review offers
def test_a_book_without_such_a_line_has_nothing_extra():
    assert madetext.KEY not in core.trial_result({'applied': {}}, 1.0, {})
    data = shown()
    assert madetext.KEY not in data and data['addable'] == core.addable({}, digest())


def test_every_line_is_listed_once_in_page_order_with_its_reason():
    data = shown(HEAD, SUB, record={'apply': {'made_text': [HEAD]}})
    first, second = data[madetext.KEY]
    assert [first['id'], second['id']] == IDS
    assert (first['page'], first['page_label'], first['text'], first['was']) == (2, 'ii', 'A Town by the Sea', 'H1')
    assert '“The Harbor”' in first['why'] and 'second title' in first['why']
    assert 'running heads' in second['why'] and not re.search(r'\d', second['why']), 'a rule has no number for staff'
    assert (first['cause'], second['cause']) == ('join:30 0', 'artifacts.text_rules:1')
    assert not {'shut', 'before'} & (first.keys() | second.keys())


def test_a_line_of_the_current_result_only_names_no_rule_of_the_page():
    """Its rule's number is that of the reviewed order, not of the AI's own, which the page's cards show."""
    (row,) = shown(record={'apply': {'made_text': [HEAD]}})[madetext.KEY]
    assert row['id'] == IDS[1] and 'cause' not in row


def test_a_log_that_is_damaged_gives_no_row():
    assert madetext.rows({'made_text': [{**HEAD, 'was': 'P'}, {'text': 'x', 'was': 'H2'}, 'x']}) == []
    assert madetext.rows(None, None) == madetext.rows({'made_text': 'x'}, {'apply': None}) == []


def test_a_line_that_the_digest_does_not_list_gets_a_target_only_when_the_check_would_take_it():
    hidden = digest(headings=[], not_shown_objects={'headings': ['31 0']})
    data = shown(HEAD, SUB, dg=hidden)
    (target,) = data['addable']['retype']
    assert (target['id'], target['default'], target['label'], target['page_label']) == (
        IDS[1],
        'H2',
        'Harbor Days',
        '2',
    )
    assert [row.get('shut') for row in data[madetext.KEY]] == [madetext.FIXED, None]
    again = copy.deepcopy(data)
    madetext.show(again, hidden, {})
    assert again == data, 'a page that is opened again has no target twice'
    assert 'retype' not in shown(SUB, dg=digest(headings=[]))['addable']


def test_a_line_that_the_ai_gave_a_level_is_decided_on_its_own_card():
    data = shown(HEAD, ai={'retype': [{'obj': '31 0', 'type': 'H3'}]})
    assert data[madetext.KEY][0]['shut'] == madetext.ON_CARD
    assert IDS[1] not in [target['id'] for target in data['addable']['retype']]


def test_a_choice_keeps_its_target_when_no_log_names_the_line_any_more():
    """The current result has the line as a heading again, and the AI's own order never made it text."""
    dg = digest(headings=[], not_shown_objects={'headings': ['31 0']})
    record = {'apply': {'headings': [{'obj': '31 0', 'page': 4, 'text': 'Harbor Days', 'level': 3}]}}
    mine = {'kind': 'retype', 'target': '31 0', 'value': 'H3'}
    assert 'retype' not in shown(dg=dg, record=record)['addable']
    data = shown(dg=dg, record=record, additions=[mine])
    assert add_entries(order := {}, [mine], data['addable'], 'Kim') == [] and levels(order) == {'31 0': 'H3'}


# ------------------------------------------------------------------ what a person chooses
def test_a_level_becomes_a_retype_that_the_check_takes():
    order = {}
    chosen = [{'kind': 'retype', 'target': '31 0', 'value': 'H2'}, {'kind': 'retype', 'target': '30 0', 'value': 'H3'}]
    assert add_entries(order, chosen, shown(HEAD, SUB)['addable'], 'Kim') == []
    assert order == {
        'retype': [
            {'obj': '31 0', 'type': 'H2', 'why': 'added by Kim in review'},
            {'obj': '30 0', 'type': 'H3', 'why': 'added by Kim in review'},
        ]
    }
    assert workorder_check.check(order, digest(styles=[]), set(), set()) == [] and len(order['retype']) == 2


def test_apply_leaves_a_line_alone_that_a_person_made_a_heading_again(tmp_path, monkeypatch):
    path, obj = scanned(tmp_path)
    log, out = apply(tmp_path, path, [RULE], monkeypatch)
    assert type_of(out) == '/P'
    row = log['made_text'][0]
    dg = digest(headings=[{'obj': obj, 'page': 4, 'text': 'Harbor Days', 'style': 'H2', 'level': 'H2'}])
    order = {}
    chosen = [{'kind': 'retype', 'target': obj, 'value': 'H3'}]
    assert add_entries(order, chosen, shown(row, dg=dg)['addable'], 'Kim') == []
    log, out = apply(tmp_path, path, [RULE], monkeypatch, name='again', **order)
    assert 'made_text' not in log and type_of(out) == '/H3' and not log['failed']


# ------------------------------------------------------------------ through the server and into the next session
def book(tmp_path):
    """A finished run whose audit lists both lines: (its folder, record, the AI's order, the digest)."""
    folder, record, ai, dg = run_folder(tmp_path)
    dg['headings'] = [*(dg.get('headings') or []), *digest()['headings']]
    at = sessions.P(folder)
    sessions.save(os.path.join(at['audit'], 'digest.json'), dg)
    record['run']['digest_sha256'] = sessions.sha_file(os.path.join(at['audit'], 'digest.json'))[:16]
    sessions.save(os.path.join(folder, 'record.json'), record)
    pdf = os.path.join(folder, '_intake', 'intake.pdf')
    basis = sessions.new_basis(
        folder, pdf, sessions.sha_file(pdf), os.path.join(at['audit'], 'digest.json'), ai, 'test'
    )
    sessions.save(at['basis'], basis)
    sessions.check_basis(folder, record)
    return folder, record, ai, dg


@pytest.fixture
def served(tmp_path):
    folder, _record, ai, dg = book(tmp_path)
    at = sessions.P(folder)
    data = {
        'book': 'book.pdf',
        'run': 'run',
        'pages': 5,
        'pdf': '',
        'groups': core.GROUPS,
        'levels': core.LEVELS,
        'add_kinds': core.ADD_KINDS,
        'items': core.build_items(ai, dg),
        **shown(HEAD, SUB, ai=ai, dg=dg),
        'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'},
    }
    sessions.save(at['items'], data)
    thread = serving(lambda port: server.serve(at['dir'], '2026-12-29', port, open_browser=False, run_dir=folder))
    up(thread.port)

    def call(path, sent=None):
        request = urllib.request.Request(
            f'http://127.0.0.1:{thread.port}{path}',
            data=None if sent is None else json.dumps(sent).encode(),
            headers={'Content-Type': 'application/json'},
        )
        with urllib.request.urlopen(request, timeout=20) as answer:
            raw = answer.read()
        return raw.decode() if path == '/' else json.loads(raw)

    yield call, at, thread
    if thread.is_alive():
        call('/finish', body(59, accept_unreviewed=True))
        thread.join(5)


def saved_of(page):
    return json.loads(re.search(r'const DATA = (\{.*?\});\n', page, re.S).group(1))


def test_a_choice_is_saved_kept_by_a_reload_taken_back_and_written_at_the_end(served):
    call, at, thread = served
    data = saved_of(call('/'))
    assert [row['id'] for row in data[madetext.KEY]] == IDS
    base = re.search(r'"base": "([0-9a-f.]+)"', call('/')).group(1)
    mine = [{'kind': 'retype', 'target': '31 0', 'value': 'H2'}]
    kept = call('/keep', body(1, base, additions=mine))
    assert kept['kept'] and saved_of(call('/'))['saved']['additions'] == mine
    kept = call('/keep', body(2, kept.get('base') or base, additions=[]))
    assert kept['kept'] and saved_of(call('/'))['saved']['additions'] == []
    assert call('/finish', body(9, additions=mine, accept_unreviewed=True))['finished']
    thread.join(5)
    order = sessions.load(os.path.join(at['dir'], 'workorder.json'))
    assert levels(order)['31 0'] == 'H2' and '30 0' not in levels(order)
    assert madetext.KEY not in order, 'the work order has no key of its own for this'
    review = sessions.load(os.path.join(at['dir'], 'review.json'))
    assert review['counts']['added'] == 1


def test_the_next_session_starts_with_the_choice_and_can_take_it_back(tmp_path, monkeypatch):
    folder, record, ai, dg = book(tmp_path)
    at = sessions.P(folder)
    first = {'id': '001', 'from': 'ai', 'status': 'open', 'started': 'x', 'start': {}}
    sessions.save_session(folder, first)
    trial = core.trial_result({'made_text': [HEAD], 'applied': {}}, 1.0, {})
    chosen = [{'kind': 'retype', 'target': '31 0', 'value': 'H2'}]
    order = copy.deepcopy(ai)
    add_entries(order, chosen, shown(HEAD, ai=ai, dg=dg)['addable'], 'Kim')
    sessions.save(at['items'], {'items': core.build_items(ai, dg)})
    sessions.save(at['draft'], {'decisions': {}, 'additions': chosen})
    sessions.save(os.path.join(at['dir'], 'review.json'), {'reviewer': 'Kim', 'method': 'page', 'additions': chosen})
    sessions.save(os.path.join(at['dir'], 'workorder.json'), order)
    sessions.finish_session(folder, first, record)
    data = {
        'items': core.build_items(ai, dg),
        'addable': core.addable(ai, dg),
        'reading_order': {'dryrun': trial},  # of the AI's own order, which has no such choice
    }
    monkeypatch.setattr(core, 'prepare', lambda folder, pdf: data)
    monkeypatch.setattr(sessions, 'render_figures', lambda *args: None)
    # the current result has the first line as a heading again, and made the other one text
    record = {**record, 'workorder': order, 'apply': {'made_text': [SUB]}}
    sessions.open_session(folder, record, '001', say=lambda *args: None)
    opened, draft = sessions.load(at['items']), sessions.load(at['draft'])
    assert [(row['id'], row.get('before')) for row in opened[madetext.KEY]] == [(IDS[0], None), (IDS[1], 'H2')]
    assert draft['additions'] == chosen
    again, cleared = copy.deepcopy(ai), copy.deepcopy(ai)
    assert add_entries(again, draft['additions'], opened['addable'], 'Lee') == [] and levels(again)['31 0'] == 'H2'
    assert add_entries(cleared, [], opened['addable'], 'Lee') == [] and '31 0' not in levels(cleared)


# ------------------------------------------------------------------ the section on the page
SECTION = 'els["made-text"].innerHTML'
PRESS = """
const madeHears = {}; els['made-text'] = any({ id: 'made-text', dataset: {}, addEventListener: (kind, f) => { madeHears[kind] = f; } });
const madeRow = (r, own) => ({ target: { closest: q => q === own.is ? { dataset: { mt: own.mt }, value: own.value, closest: () => ({ dataset: { aid: r.id } }) } : null } });
const pressOn = (r, what) => madeHears.click(madeRow(r, { is: 'button[data-mt]', mt: what }));
const levelOf = (r, value) => madeHears.change(madeRow(r, { is: '[data-mt=level]', mt: 'level', value }));
"""


@pytest.fixture
def show(tmp_path, monkeypatch):
    """The page with this data. say: a script run at its end; pressOn(row, 'make' | 'undo') and levelOf(row, level) do what a person does there."""

    def run(data, say, **own):
        monkeypatch.setattr('test_hidden_lines_list.BROWSER', BROWSER + PRESS)
        rows = {madetext.KEY: data[madetext.KEY]} if madetext.KEY in data else {}
        return drawn(tmp_path, monkeypatch, **{'items': [], 'addable': data['addable'], 'say': say, **rows, **own})

    return run


def test_the_list_stands_open_with_nothing_to_decide(show):
    section, nav, finish = show(
        shown(HEAD, SUB), f'[{SECTION}, (nav(), els.navList.innerHTML), approvalsLine().filter(Boolean)]'
    )
    assert 'Headings Made Ordinary Text (2)</h2>' in section and 'no choice is needed' in section
    assert ' open><summary>All Lines (2)</summary>' in section and section.count('<li ') == 2
    head = section[section.index('id="card-add:retype:31 0"') :]
    assert 'PDF 4 (printed 2) · “Harbor Days”</h3>' in head and 'review_pages/page_004.png' in head
    assert 'A rule that hides running heads names this line' in head
    assert 'It was a heading at level 2. It is ordinary text now.' in head
    assert '<option value="H2" selected>Level 2 (H2)</option>' in head and head.count('<option ') == 6
    assert '>Make it a heading again</button>' in head and 'Clear choice' not in section
    assert '<span>Headings Made Ordinary Text</span><span>2</span>' in nav, 'nothing to decide, so no "0 of 2"'
    assert finish == []
    said = re.sub(r'<[^>]*>', ' ', section)
    assert not re.search(r'\b\d+ 0\b|\brule \d|retype|made_text|The pipeline.s log', said)


def test_a_book_without_such_a_line_shows_no_section_and_no_link(show):
    hidden, nav = show(shown(), '[els["made-text"].hidden, (nav(), els.navList.innerHTML)]')
    assert hidden is True and 'Headings Made Ordinary Text' not in nav


def test_make_it_a_heading_again_and_clear_choice(show):
    data = shown(HEAD, SUB)
    sent, section, words, cards, changed, cleared, back = show(
        data,
        '(() => { const r = MADET[1], out = [], copy = () => JSON.parse(JSON.stringify(state.additions)); levelOf(r, "H3"); if (state.additions.length) return []; '
        f'pressOn(r, "make"); out.push(copy(), {SECTION}, approvalsLine().filter(Boolean), cardAdds().length); '
        f'levelOf(r, "H4"); out.push(copy()); pressOn(r, "undo"); out.push(copy(), {SECTION}); return out; }})()',
    )
    assert sent == [{'kind': 'retype', 'target': '31 0', 'value': 'H3'}], 'the level that was chosen before the button'
    row = section[section.index('id="card-add:retype:31 0"') :]
    assert 'class="yes"' in row and 'Choice: a heading at level 3.' in row and '>Clear choice</button>' in row
    assert 'Make it a heading again</button>' not in row
    assert words == ['1 line that was made ordinary text will be a heading again.']
    assert cards == 0, 'the row is its only card: none stands under "Added by You"'
    assert changed == [{'kind': 'retype', 'target': '31 0', 'value': 'H4'}], 'a level chosen later changes the choice'
    assert cleared == [] and 'Clear choice' not in back and 'It was a heading at level 2.' in back
    # what the page sends is what the server takes
    assert add_entries(order := {}, sent, data['addable'], 'Kim') == [] and levels(order) == {'31 0': 'H3'}


@pytest.mark.parametrize(
    'line, level',
    [
        (HEAD, 'H2'),  # the one it had
        (SUB, 'H2'),  # a part of the book's title: the title itself is the one heading at level 1
        ({**SUB, 'was': 'H3'}, 'H3'),
        ({**HEAD, 'was': 'H1'}, 'H1'),
    ],
    ids=['a running head', 'a part of the title', 'such a part at level 3', 'a running head at level 1'],
)
def test_without_another_level_a_line_gets_the_one_offered(show, line, level):
    data = shown(line)
    assert [row['level'] for row in data[madetext.KEY]] == [level]
    menu, sent = show(
        data,
        '[document.getElementById("made-text").innerHTML.match(/<option value="(H\\d)" selected/)[1], '
        '(pressOn(MADET[0], "make"), state.additions)]',
    )
    assert menu == level and sent == [{'kind': 'retype', 'target': line['obj'], 'value': level}]


def test_level_1_can_still_be_chosen_for_a_part_of_the_title(show):
    sent = show(shown(SUB), '(levelOf(MADET[0], "H1"), pressOn(MADET[0], "make"), state.additions)')
    assert sent == [{'kind': 'retype', 'target': '30 0', 'value': 'H1'}]


def test_a_saved_choice_is_there_when_the_page_opens_and_the_add_form_does_not_offer_the_line(show):
    mine = {'additions': [{'kind': 'retype', 'target': '31 0', 'value': 'H2'}]}
    section, offered = show(shown(HEAD, SUB), f'[{SECTION}, addTargets("retype").map(t => t.id)]', saved=mine)
    assert 'Choice: a heading at level 2.' in section and '>Clear choice</button>' in section
    assert offered == []


def test_a_note_from_an_earlier_session_is_shown_and_kept(show):
    mine = {'additions': [{'kind': 'retype', 'target': '31 0', 'value': 'H2', 'note': 'See <the> contents'}]}
    section, changed = show(
        shown(HEAD), f'[{SECTION}, (levelOf(MADET[0], "H3"), JSON.parse(JSON.stringify(state.additions)))]', saved=mine
    )
    assert '<p>Note: See &lt;the&gt; contents</p>' in section
    assert changed == [{**mine['additions'][0], 'value': 'H3'}]


def test_the_row_says_what_a_cleared_or_a_rejected_decision_does(show):
    data = shown(HEAD, SUB, order={'retype': [{'obj': '30 0', 'type': 'H1'}]})
    first, second, other = show(
        data,
        '(() => { state.decisions["artifacts.text_rules:1"] = { status: "rejected" }; const out = MADET.map(mtStatus); '
        'state.additions = [{ kind: "retype", target: "31 0", value: "P" }]; return out.concat(mtStatus(MADET[1])); })()',
    )
    assert first == 'From "Finish review" on, it is ordinary text.'
    assert second == 'The decision that led to this is rejected, so the line stays a heading at level 2.'
    assert other == 'Choice: not a heading.'


def test_a_line_that_cannot_be_changed_here_says_so(show):
    data = shown(HEAD, SUB, ai={'retype': [{'obj': '30 0', 'type': 'H2'}]}, dg=digest(headings=[]))
    card, fixed = show(data, 'MADET.map(mtCard)')
    assert 'Change that decision on its own card' in card and "can't be changed on this page" in fixed
    assert '<button' not in card + fixed and '<select' not in card + fixed


def test_a_jump_opens_the_right_page_of_the_list(show):
    many = [{**HEAD, 'obj': f'{40 + n} 0', 'page': 4, 'text': f'Line {n}'} for n in range(1, 13)]
    dg = digest(headings=[{'obj': r['obj'], 'page': 4, 'text': r['text'], 'style': 'H2'} for r in many])
    before, after = show(shown(*many, dg=dg), f'[{SECTION}, (turnTo("card-" + MADET[11].id), {SECTION})]')
    assert '“Line 1”' in before and '“Line 12”' not in before and '“Line 12”' in after


def test_the_section_is_a_section_of_the_page():
    assert '<section id="made-text" aria-labelledby="mtTitle" hidden></section>' in PAGE
    rule = re.search(r'#made-text \.imgs img, #joined-labels \.imgs img \{ max-height: (\d+)px; \}', PAGE)
    assert rule and f'picBeside(pagePic(r.page, {rule[1]}), words)' in PAGE
