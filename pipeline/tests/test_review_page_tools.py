"""#227: the review page's shorter ways through a review. The page's own script runs whole in the stand-in browser of test_hidden_lines_list.py.

a page number that several rules hide   offered only when none of them hides it any more, and asked again when that changes
lines that intake left hidden           one choice each, kept as the server takes it and as two windows join it
the cover and its one picture           one card, two records, written in a fixed order
an edit of alt texts alone              the short review, only with the proof
"Fold decided sections"                 never while something is open
"Clear the choices of N rows"           "Undo" keeps a newer choice
"""

import json
import re

import pytest

from lib import morenumbers
from review import core
from test_hidden_lines_list import PAGE, drawn, ran
from test_page_numbers_card import AI, row

SPECS = {
    '1': {key: AI['artifacts']['text_rules'][0].get(key) for key in ('regex', 'band', 'pages')},
    '2': {key: AI['artifacts']['text_rules'][1].get(key) for key in ('regex', 'band', 'pages')},
}
PRINT = '(typeof print === "undefined" ? console.log : print)'


def source() -> str:
    with open(PAGE, encoding='utf-8') as f:
        return f.read()


def part(start: str, end: str) -> str:
    text = source()
    at = text.index(start)
    return text[at : text.index(end, at)]


# ------------------------------------------------------------------ a page number that several rules hide
def numbers(tmp_path, monkeypatch, steps: str, *rows):
    offers = morenumbers.addable({'by_rule': list(rows), 'rule_specs': SPECS}, AI)
    assert len(offers) == 1
    say = f"""(() => {{
      const t = PNG[0], out = [], one = byId['artifacts.text_rules:0'], two = byId['artifacts.text_rules:1'];
      const set = (it, status, value) => {{ state.decisions[it.id] = value ? {{ status, value }} : {{ status }}; pnRule(it); }};
      const now = () => out.push([pnShown().length, pnFree(t).map(n => n.page), (added(t) || {{ value: {{}} }}).value.choice || null]);
      state.reviewer = 'Kim'; renderPageNumbers = () => {{}};      // the stand-in browser has no lists to draw again
      {steps}
      return out;
    }})()"""
    return drawn(
        tmp_path,
        monkeypatch,
        say=say,
        items=core.build_items(AI, {'source': {'pages': 40}}),
        addable={morenumbers.KIND: offers},
    )


def test_a_number_is_offered_only_when_every_rule_that_hides_it_was_rejected(tmp_path, monkeypatch):
    out = numbers(
        tmp_path,
        monkeypatch,
        """
      now(); set(two, 'rejected'); now(); out.push(pnStillSays(two.id), pnStillSays(one.id));
      set(one, 'rejected'); now(); out.push(pnStillSays(two.id));""",
        row(12, rules=[1, 2]),
        row(13, rules=[2]),
    )
    assert out[0][0] == 0
    assert out[1] == [1, [13], None]  # page 12 is still hidden by the first rule
    assert out[2].startswith('The number on PDF 12 stays hidden, because another rule hides it too: ')
    assert (
        'This rule still hides the number on PDF 12, although you rejected another rule' in out[3]
        and 'cleared' not in out[3]
    )
    assert out[4] == [1, [12, 13], None] and out[5] == ''


def test_a_choice_goes_when_another_rule_hides_the_number_again(tmp_path, monkeypatch):
    out = numbers(
        tmp_path,
        monkeypatch,
        """
      set(two, 'rejected'); now(); set(one, 'rejected'); moreSet(t, 'leave', [], pnSeen(t)); now();
      set(one, 'approved'); now(); out.push(pnStillSays(one.id));
      set(one, 'rejected'); now(); out.push(pnStillSays(one.id));""",
        row(12, rules=[1, 2]),
    )
    assert out[0] == [0, [], None] and out[1] == [1, [12], 'leave'] and out[2] == [0, [], None]
    assert out[3].endswith(
        'Your choice about it under "Page Numbers Still Read Aloud" had no effect any more, so it was cleared.'
    )
    assert out[4] == [1, [12], None] and out[5] == ''  # asked again, never the old choice back


@pytest.mark.parametrize('pages, asked', [([1, 40], True), ([30, 40], False)])
def test_a_rule_edited_to_cover_the_page_asks_again(tmp_path, monkeypatch, pages, asked):
    out = numbers(
        tmp_path,
        monkeypatch,
        f"""
      set(two, 'rejected'); set(one, 'rejected'); moreSet(t, 'leave', [], pnSeen(t));
      set(one, 'changed', {{ ...one.ai, regex: 'another', pages: {json.dumps(pages)} }}); now(); out.push(pnFoot(t));""",
        row(12, rules=[1, 2]),
    )
    assert out[0] == [1, [12], None if asked else 'leave']  # a rule that was edited no longer counts as hiding it
    assert ('so your earlier choice no longer counts' in out[1]) is asked


AGAIN_LIST = 'This group has other numbers since a rule was decided, so your earlier choice no longer counts.'


@pytest.mark.parametrize('choice', ['hide', 'leave'])
def test_a_group_choice_never_grows_to_a_number_that_comes_in_later(tmp_path, monkeypatch, choice):
    """Both rules hide PDF 12, the second alone hides PDF 13. The choice is made while only PDF 13 is shown; then the first rule is rejected too."""
    out = numbers(
        tmp_path,
        monkeypatch,
        f"""
      set(two, 'rejected'); moreSet(t, '{choice}', [], pnSeen(t)); now(); out.push(added(t).value.seen);
      set(one, 'rejected'); now(); out.push(pnFoot(t));
      moreSet(t, '{choice}', [], pnSeen(t)); pnAgain.delete(t.id); now(); out.push(added(t).value.seen);
      set(one, 'approved'); now(); out.push(pnFoot(t));""",
        row(12, rules=[1, 2]),
        row(13, rules=[2]),
    )
    assert out[0] == [1, [13], choice] and out[1] == [1]
    assert out[2] == [1, [12, 13], None] and AGAIN_LIST in out[3]
    assert out[4] == [1, [12, 13], choice] and out[5] == [0, 1]
    assert out[6] == [1, [13], None] and AGAIN_LIST in out[7]


def test_a_saved_choice_for_other_numbers_is_dropped_when_the_page_opens(tmp_path, monkeypatch):
    out = numbers(
        tmp_path,
        monkeypatch,
        """
      const kept = seen => { set(two, 'rejected'); set(one, 'rejected'); moreSet(t, 'hide', [], seen); pnFresh(); now(); drop(t.id); };
      kept([1]); kept(null); kept([0, 1]);""",
        row(12, rules=[1, 2]),
        row(13, rules=[2]),
    )
    assert [x[2] for x in out] == [None, None, 'hide']


def test_a_run_without_the_rules_of_each_number_works_as_before(tmp_path, monkeypatch):
    out = numbers(tmp_path, monkeypatch, "now(); set(two, 'rejected'); now();", row(12))
    assert [x[0] for x in out] == [0, 1] and out[1][1] == [12]


# ------------------------------------------------------------------ lines that intake left hidden
def test_a_restored_line_is_kept_as_the_server_takes_it_and_joins_two_windows(tmp_path, monkeypatch):
    offers = [
        {'id': 'hl:3:aaaaaaaa', 'page': 3, 'text': 'A line', 'why': 'edge', 'say': 'Near the edge.'},
        {'id': 'hl:4:bbbbbbbb', 'page': 4, 'text': 'Another', 'why': 'words', 'say': 'On other pages too.'},
    ]
    out = drawn(
        tmp_path,
        monkeypatch,
        hidden_offers=offers,
        say="""(() => {
      const [a, b] = RLINES, out = [rlHtml(), [rlDone(), rlAll()]]; rlRole[a.id] = 'H3'; rlSet(a, 'restore'); rlSet(b, 'keep_hidden');
      out.push(state.restore_hidden_lines, [rlDone(), rlAll()], rlLine(a));
      const other = twState({}); for (const [k, v] of twParts(state)) if (k.startsWith('line:')) twPut(other, k, v);
      out.push(other.restore_hidden_lines); twPut(other, 'line:' + a.id, null); out.push(other.restore_hidden_lines);
      rlSet(a, null); out.push(rlDone(), rlLine(a)); return out; })()""",
    )
    html, before, rows, after, line, joined, less, left, cleared = out
    assert (
        'Lines Hidden by the Automatic Tagging (2)' in html
        and html.count('>Restore this line<') == 2
        and 'Clear choice' not in html
    )
    assert before == [0, 2] and after == [2, 2]
    assert rows == [
        {'id': 'hl:3:aaaaaaaa', 'page': 3, 'text': 'A line', 'action': 'restore', 'role': 'H3'},
        {'id': 'hl:4:bbbbbbbb', 'page': 4, 'text': 'Another', 'action': 'keep_hidden', 'role': 'P'},
    ]
    assert 'Restored as a heading at level 3 when the review is finished.' in line and 'Clear choice' in line
    assert joined == rows and less == rows[1:]
    assert left == 1 and 'Not decided yet' in cleared


# ------------------------------------------------------------------ the cover and its one picture
def picture(obj: str = '9 0', page: int = 1, alt: str = 'A box') -> list[dict]:
    audit = {'source': {'pages': 3}, 'figures': [{'obj': obj, 'page': page, 'image': None}]}
    return core.build_items({'alt': [{'obj': obj, 'alt': alt}]}, audit)


@pytest.mark.parametrize(
    'items, decided, offered',
    [
        (picture(), {}, True),
        (picture(), {'status': 'approved'}, False),
        (picture(), {'status': 'approved', 'cover': True}, True),
        (picture() + picture('10 0'), {}, False),
        (picture(alt=' '), {}, False),
        (picture(page=2), {}, False),
    ],
)
def test_the_cover_card_has_the_alt_text_only_of_its_one_undecided_picture(
    tmp_path, monkeypatch, items, decided, offered
):
    say = f'(state.decisions["alt:9 0"] = {json.dumps(decided)}, !!cvItem({{ page: 1 }}) && !cvItem({{ page: 2 }}))'
    assert drawn(tmp_path, monkeypatch, say=say, items=items, addable={}) is offered


COVER = """
      const altTyped = {}, ntSaid = {}, did = [], it = { id: 'alt:9 0', ai: 'A box' }, twBase = 'r.1', document = { querySelector: () => null, getElementById: () => null };
      const twCopy = v => JSON.parse(JSON.stringify(v)), twDiffs = st => (st.two_windows || {}).open || [], persist = () => {}, needName = () => { last = 'name'; }, twDraw = () => {}, ntDraw = () => {}, ntSays = t => { last = t; };
      const settled = async () => {}, pressed = () => {}, dec = id => state.decisions[id] || (state.decisions[id] = {}), sgOwn = d => { delete d.cover; }, wipeChoice = d => { sgOwn(d); delete d.status; };
      const cvText = it => { const d = state.decisions[it.id] || {}; return d.status === 'changed' ? d.value : it.ai; }, twInto = b => { state.decisions = twCopy(b.saved.decisions); state.two_windows = b.saved.two_windows; };
      // what the run has: the page's decision and the draft's. page, words: 'saved', 'failed', or 'lost' (saved, but the answer never came). after: another window's change once the words are saved
      const run = { page: null, mark: '', words: null, open: null }; let state, OCR, last = '', page = 'saved', words = 'saved', up = true, after = null, n = 0;
      const ntAll = () => OCR.no_text.pages, shown = () => ({ pages: [{ page: 1, mark: run.mark, decision: run.page && twCopy(run.page) }] }), draft = () => ({ decisions: run.words ? { [it.id]: twCopy(run.words) } : {}, two_windows: run.open });
      const put = d => { if (JSON.stringify(d) !== JSON.stringify(run.page)) { run.page = d; run.mark = d ? 'm' + ++n : ''; } };
      const fetch = async path => { if (!up) throw new Error('closed'); return { ok: true, json: async () => path === '/no-text' ? { no_text: shown() } : { base: 'r.2', saved: draft() } }; };
      const ntPost = async (_pages, x) => {
        did.push('page ' + (ntAll()[0].mark === run.mark ? 'with the mark' : 'with an old mark')); if (page !== 'failed') put(x.remove ? null : { choice: x.choice, reviewer: state.reviewer });
        if (page !== 'saved') { last = 'page not saved'; return; } OCR.no_text = shown(); return true;
      };
      const altSave = async change => {
        did.push('words'); change(); if (words === 'failed') return false; const d = state.decisions[it.id]; run.words = d && d.status ? twCopy(d) : null;
        if (words === 'lost') return false; if (after) after(); return true;
      };
      const start = d => { state = { reviewer: 'Kim', decisions: {} }; Object.assign(run, { page: null, mark: '', words: null, open: null }, d); twInto({ saved: draft() }); OCR = { no_text: shown() }; page = words = 'saved'; up = true; after = null; did.length = 0; delete altTyped[it.id]; };
      const now = () => out.push([did.splice(0).join(', '), run.page && run.page.choice, run.words && (run.words.value || run.words.status), (state.decisions[it.id] || {}).status || null, altTyped[it.id] || null, last]), out = [];
      const keep = async text => { if (text != null) altTyped[it.id] = text; await cvKeep(it, ntAll()[0]); now(); }, clear = async () => { await cvClear(it); now(); };
"""


def cover(tmp_path, steps: str) -> list:
    code = part('const cvPage = ', "let cvDrawn = ''")
    return json.loads(
        ran(tmp_path, COVER + code + '(async () => { ' + steps + PRINT + '(JSON.stringify(out)); })();')[-1]
    )


BOTH = 'PDF 1 is kept as a picture, and its description is approved.'


def test_the_page_is_decided_first_and_a_failed_step_keeps_the_words(tmp_path):
    out = cover(
        tmp_path,
        """
      start(); page = 'failed'; await keep('A red box');
      start(); words = 'failed'; await keep('A red box'); words = 'saved'; await keep();
      start(); await keep('A box'); start(); await keep(' '); start(); up = false; await keep('A red box'); start(); state.reviewer = ' '; await keep('A red box');""",
    )
    failed, half, again, plain, empty, closed, nobody = out
    assert failed[:5] == [
        'page with the mark',
        None,
        None,
        None,
        'A red box',
    ]  # no alt text is chosen for a page that was not decided
    assert (
        half[:5] == ['page with the mark, words', 'picture_only', None, None, 'A red box']
        and 'its description could not be saved yet' in half[5]
    )
    assert again == ['page with the mark, words', 'picture_only', 'A red box', 'changed', None, BOTH]
    assert plain[2:] == ['approved', 'approved', None, BOTH]
    assert empty[0] == '' and empty[5] == 'Enter a description first.'
    assert closed == ['', None, None, None, 'A red box', 'Nothing changed, because the app did not answer. Try again.']
    assert nobody[0] == '' and nobody[5] == 'name'


def test_a_lost_answer_on_either_side_is_finished_by_the_next_press(tmp_path):
    out = cover(
        tmp_path,
        """
      start(); page = 'lost'; await keep('A red box'); page = 'saved'; await keep(); out.push(n);
      start(); words = 'lost'; await keep('A red box'); words = 'saved'; await keep();""",
    )
    assert out[0][:4] == ['page with the mark', 'picture_only', None, None]
    assert (
        out[1] == ['page with the mark, words', 'picture_only', 'A red box', 'changed', None, BOTH] and out[2] == 1
    )  # recorded once
    assert out[3][3] is None and 'could not be saved yet' in out[3][5]
    assert out[4][1:] == ['picture_only', 'A red box', 'changed', None, BOTH]


def test_another_windows_choice_for_the_page_stops_the_press(tmp_path):
    """The first press kept the page as a picture and could not save the words. Another window then asked for the page's text."""
    out = cover(
        tmp_path,
        """
      start(); words = 'failed'; await keep('A red box'); words = 'saved'; put({ choice: 'text', reviewer: 'Lee' }); await keep();
      start(); after = () => put({ choice: 'text', reviewer: 'Lee' }); await keep('A red box');
      start(); run.words = { status: 'changed', value: 'Theirs' }; await keep('A red box');
      start(); run.open = { open: [{ key: 'decision:alt:9 0' }] }; await keep('A red box');""",
    )
    assert (
        out[1][:3] == ['', 'text', None]
        and out[1][4] == 'A red box'
        and out[1][5].startswith('The choice for PDF 1 changed in another window')
    )
    assert (
        out[2][1:3] == ['text', 'A red box']
        and out[2][5]
        == 'The description of PDF 1 is approved, but the choice for the page changed in another window. Check it.'
    )
    assert out[3][:3] == ['', None, 'Theirs'] and out[3][5].startswith(
        'The description of PDF 1 changed in another window'
    )
    assert out[4][0] == '' and out[4][5].startswith('The description of PDF 1 changed in another window')


def test_clear_says_so_only_when_both_are_cleared(tmp_path):
    out = cover(
        tmp_path,
        """
      const both = { page: { choice: 'picture_only', reviewer: 'Kim' }, mark: 'm0', words: { status: 'changed', value: 'A red box', cover: true } };
      start(both); await clear(); out.push(state.decisions[it.id]);
      start(both); words = 'failed'; await clear(); words = 'saved'; await clear();
      start(both); page = 'lost'; await clear(); page = 'saved'; await clear();
      start(both); put({ choice: 'text', reviewer: 'Lee' }); await clear();""",
    )
    cleared = 'The choices for PDF 1 and its description were cleared.'
    assert out[0] == ['page with the mark, words', None, None, None, 'A red box', cleared]
    assert out[1] == {}  # nothing is left of it, the mark of this card neither
    assert out[2][1:4] == [None, 'A red box', 'changed'] and 'its description is still approved' in out[2][5]
    assert out[3] == ['words', None, None, None, 'A red box', cleared]
    assert out[4][5] == 'page not saved' and out[5] == ['words', None, None, None, 'A red box', cleared]
    assert out[6][:3] == ['', 'text', 'A red box'] and out[6][5].startswith(
        'The choice for PDF 1 changed in another window'
    )


# ------------------------------------------------------------------ an edit of alt texts alone
def test_the_short_review_opens_only_with_the_proof(tmp_path, monkeypatch):
    say = '[altOnly, els["alt-only"] ? els["alt-only"].innerHTML : "", AO ? aoText(AO.rows[0]) : null]'
    edit = {
        'targets': [],
        'changed': [],
        'alt_edits': [],
        'alt_only': {
            'checked': ['every page: its content, size and tab order', 'all tags'],
            'rows': [{'obj': '9 0', 'page': 1, 'before': 'A box', 'after': 'A <red> box'}],
        },
    }
    (tmp_path / 'a').mkdir()
    short, html, chosen = drawn(tmp_path / 'a', monkeypatch, say=say, items=picture(), addable={}, hand_edit=edit)
    assert short is True and chosen is None  # nothing is approved beforehand
    assert (
        'Alt Text Changed by the Edit (1)' in html
        and 'Compared and Found the Same (2)</summary><ul><li>Every page: its content, size and tab order</li><li>All tags</li></ul>'
        in html
    )
    assert (
        '>Show the full review</button>' in html
        and '>Approve this alt text</button>' in html
        and 'A &lt;red&gt; box' in html
    )
    (tmp_path / 'b').mkdir()
    short, html, _ = drawn(
        tmp_path / 'b', monkeypatch, say=say, items=picture(), addable={}, hand_edit={**edit, 'alt_only': None}
    )
    assert short is False and html == ''


# ------------------------------------------------------------------ folded sections, and several choices cleared at once
def test_a_section_folds_only_when_nothing_in_it_is_open(tmp_path, monkeypatch):
    items = picture()
    out = drawn(
        tmp_path,
        monkeypatch,
        items=items,
        addable={},
        say="""(() => {
      const it = items[0], id = sections().find(s => (s.items || []).includes(it)).id, card = {}, field = { value: 'a', defaultValue: 'a', closest: () => null };
      let bad = null; const sec = { id, contains: x => x === card, querySelector: () => bad, querySelectorAll: () => [field] }, can = () => foldCan(sec), out = [can()];
      els['card-' + it.id] = card; state.decisions[it.id] = { status: 'approved' }; out.push(can());
      marks[it.id] = { html: ['x'] }; out.push(can()); delete marks[it.id];
      field.value = 'b'; out.push(can()); field.value = 'a'; bad = {}; out.push(can()); bad = null;
      document.activeElement = card; out.push(can()); document.activeElement = null; out.push(can(), folded.size); return out; })()""",
    )
    assert out == [False, True, False, False, False, False, True, 0]


def test_undo_brings_whole_choices_back_and_keeps_a_newer_one(tmp_path, monkeypatch):
    out = drawn(
        tmp_path,
        monkeypatch,
        items=picture() + picture('10 0'),
        addable={},
        say="""(() => {
      const [a, b] = items.map(it => it.id), was = { status: 'changed', value: 'Mine', by: 'Kim', note: 'old' }; state.decisions = { [a]: { ...was }, [b]: { ...was } };
      const rows = [a, b].map(id => [id, twCopy(state.decisions[id])]); [a, b].forEach(id => wipeChoice(state.decisions[id])); const out = [twCopy(state.decisions[a])];
      state.decisions[a].note = 'new'; state.decisions[b] = { status: 'rejected' }; clrBack = { rows: rows.map(r => [...r, []]), said: '' }; clrUndo();
      out.push(state.decisions[a], state.decisions[b], clrBack.said); return out; })()""",
    )
    assert out[0] == {'value': 'Mine', 'note': 'old'}
    assert out[1] == {'status': 'changed', 'value': 'Mine', 'by': 'Kim', 'note': 'new'} and out[2] == {
        'status': 'rejected'
    }
    assert out[3] == 'The choice of 1 row is back. 1 row was decided again since and keeps its new choice.'


def test_a_difference_without_a_card_keeps_its_section_open(tmp_path, monkeypatch):
    """Two windows can differ about a restored line, a page number that was taken out, or the dictionary rule: none of these has a card."""
    out = drawn(
        tmp_path,
        monkeypatch,
        items=picture(),
        addable={},
        say="""(() => {
      const sec = id => ({ id, contains: () => false }), all = ['hidden-lines', 'page-numbers', 'languages', 'grp-1'];
      return ['line:hl:3:aaaaaaaa', 'pnout:r1', 'rule', 'override:kami', 'held', 'session_name', 'decision:alt:9 0'].map(k => all.filter(id => foldDiffers(sec(id), k))); })()""",
    )
    assert out == [['hidden-lines'], ['page-numbers'], ['languages'], ['languages'], ['languages'], [], []]
    text = part('function foldCan(sec)', '\n}\n')
    assert 'twDiffs(state).some(o => foldDiffers(sec, o.key))' in text


def test_a_tick_to_clear_is_for_the_choice_that_was_shown(tmp_path, monkeypatch):
    out = drawn(
        tmp_path,
        monkeypatch,
        items=picture() + picture('10 0') + picture('11 0'),
        addable={},
        say="""(() => {
      const ids = items.map(it => it.id), out = [], shown = ids.map(id => ({ dataset: { clr: id }, getClientRects: () => [1] })), was = document.querySelectorAll;
      state.decisions = Object.fromEntries(ids.map(id => [id, { status: 'approved' }])); ids.forEach(id => clrPicked.set(id, clrIs(id)));
      document.querySelectorAll = q => q === 'input[data-clr]:checked' ? shown : was.call(document, q); out.push(clrIds().length);
      state.decisions[ids[0]].note = 'a note is no other choice'; state.decisions[ids[1]] = { status: 'rejected' };      // decided again, here or in another window
      state.decisions[ids[2]] = { status: 'approved', bulk: 'suggested', press: 'p1' }; out.push(clrIds());              // the same choice, but it is a group's now
      document.querySelectorAll = was; clrDraw(); out.push([...clrPicked.keys()]); return out; })()""",
    )
    assert out == [3, ['alt:9 0'], ['alt:9 0']]


def test_undo_brings_back_only_what_still_holds(tmp_path, monkeypatch):
    """Two rules were cleared, with the choices about their numbers. One was decided again since: its numbers' choice stays away. And a row whose group was undone
    stays cleared."""
    offers = morenumbers.addable({'by_rule': [row(12, rule=1), row(13, rule=2)]}, AI)
    items = core.build_items(AI, {'source': {'pages': 40}}) + picture()
    out = drawn(
        tmp_path,
        monkeypatch,
        items=items,
        addable={morenumbers.KIND: offers},
        say="""(() => {
      const [one, two] = ['artifacts.text_rules:0', 'artifacts.text_rules:1'], alt = 'alt:9 0', out = [], now = () => out.push(state.additions.map(a => a.target).sort());
      const all = [one, two, alt], was = document.querySelectorAll, shown = all.map(id => ({ dataset: { clr: id }, getClientRects: () => [1] })), said = { focus() {} };
      const go = () => { all.forEach(id => clrPicked.set(id, clrIs(id))); document.querySelectorAll = q => q === 'input[data-clr]:checked' ? shown : was.call(document, q); els.clrSaid = said; clrGo(); document.querySelectorAll = was; };
      const start = () => {
        state.additions = []; SG.presses = [{ id: 'p1', rows: [{ id: alt }] }]; state.decisions = { [one]: { status: 'rejected' }, [two]: { status: 'rejected' }, [alt]: { status: 'approved', bulk: 'suggested', press: 'p1' } };
        PNG.forEach(t => moreSet(t, 'leave', [], pnSeen(t)));
      };
      start(); now(); go(); now(); clrUndo(); now(); out.push(state.decisions[alt].press, clrBack.said);
      start(); go(); state.decisions[two] = { status: 'approved' }; SG.presses = []; clrUndo(); now(); out.push((state.decisions[alt] || {}).status || null, clrBack.said); return out; })()""",
    )
    assert out[0] == ['r1', 'r2'] and out[1] == [] and out[2] == ['r1', 'r2']
    assert out[3] == 'p1' and out[4] == 'The choices of 3 rows are back.'
    assert out[5] == ['r1'] and out[6] is None
    assert out[7] == (
        'The choice of 1 row is back. 1 row was decided again since and keeps its new choice. '
        '1 row stays cleared, because the decision of its group was undone since.'
    )


def test_nothing_folds_or_clears_by_itself():
    text = source()
    assert len(re.findall(r'folded\.add\(', text)) == 1 and text.index("getElementById('foldBtn')") < text.index(
        'folded.add('
    )
    assert '<button type="button" id="foldBtn">Fold decided sections</button>' in text
