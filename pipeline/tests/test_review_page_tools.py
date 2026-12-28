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
    return text[at:text.index(end, at)]


# ------------------------------------------------------------------ a page number that several rules hide
def numbers(tmp_path, monkeypatch, steps: str, *rows):
    offers = morenumbers.addable({'by_rule': list(rows), 'rule_specs': SPECS}, AI)
    assert len(offers) == 1
    say = f'''(() => {{
      const t = PNG[0], out = [], one = byId['artifacts.text_rules:0'], two = byId['artifacts.text_rules:1'];
      const set = (it, status, value) => {{ state.decisions[it.id] = value ? {{ status, value }} : {{ status }}; pnRule(it); }};
      const now = () => out.push([pnShown().length, pnFree(t).map(n => n.page), (added(t) || {{ value: {{}} }}).value.choice || null]);
      state.reviewer = 'Kim'; renderPageNumbers = () => {{}};      // the stand-in browser has no lists to draw again
      {steps}
      return out;
    }})()'''
    return drawn(tmp_path, monkeypatch, say=say, items=core.build_items(AI, {'source': {'pages': 40}}), addable={morenumbers.KIND: offers})


def test_a_number_is_offered_only_when_every_rule_that_hides_it_was_rejected(tmp_path, monkeypatch):
    out = numbers(tmp_path, monkeypatch, '''
      now(); set(two, 'rejected'); now(); out.push(pnStillSays(two.id), pnStillSays(one.id));
      set(one, 'rejected'); now(); out.push(pnStillSays(two.id));''', row(12, rules=[1, 2]), row(13, rules=[2]))
    assert out[0][0] == 0
    assert out[1] == [1, [13], None]                                 # page 12 is still hidden by the first rule
    assert out[2].startswith('The number on PDF 12 stays hidden, because another rule hides it too: ')
    assert 'This rule still hides the number on PDF 12, although you rejected another rule' in out[3] and 'cleared' not in out[3]
    assert out[4] == [1, [12, 13], None] and out[5] == ''


def test_a_choice_goes_when_another_rule_hides_the_number_again(tmp_path, monkeypatch):
    out = numbers(tmp_path, monkeypatch, '''
      set(two, 'rejected'); now(); set(one, 'rejected'); moreSet(t, 'leave', []); now();
      set(one, 'approved'); now(); out.push(pnStillSays(one.id));
      set(one, 'rejected'); now(); out.push(pnStillSays(one.id));''', row(12, rules=[1, 2]))
    assert out[0] == [0, [], None] and out[1] == [1, [12], 'leave'] and out[2] == [0, [], None]
    assert out[3].endswith('Your choice about it under "Page Numbers Still Read Aloud" had no effect any more, so it was cleared.')
    assert out[4] == [1, [12], None] and out[5] == ''                # asked again, never the old choice back


@pytest.mark.parametrize('pages, asked', [([1, 40], True), ([30, 40], False)])
def test_a_rule_edited_to_cover_the_page_asks_again(tmp_path, monkeypatch, pages, asked):
    out = numbers(tmp_path, monkeypatch, f'''
      set(two, 'rejected'); set(one, 'rejected'); moreSet(t, 'leave', []);
      set(one, 'changed', {{ ...one.ai, regex: 'another', pages: {json.dumps(pages)} }}); now(); out.push(pnFoot(t));''', row(12, rules=[1, 2]))
    assert out[0] == [1, [12], None if asked else 'leave']           # a rule that was edited no longer counts as hiding it
    assert ('so your earlier choice no longer counts' in out[1]) is asked


def test_a_run_without_the_rules_of_each_number_works_as_before(tmp_path, monkeypatch):
    out = numbers(tmp_path, monkeypatch, "now(); set(two, 'rejected'); now();", row(12))
    assert [x[0] for x in out] == [0, 1] and out[1][1] == [12]


# ------------------------------------------------------------------ lines that intake left hidden
def test_a_restored_line_is_kept_as_the_server_takes_it_and_joins_two_windows(tmp_path, monkeypatch):
    offers = [{'id': 'hl:3:aaaaaaaa', 'page': 3, 'text': 'A line', 'why': 'edge', 'say': 'Near the edge.'},
              {'id': 'hl:4:bbbbbbbb', 'page': 4, 'text': 'Another', 'why': 'words', 'say': 'On other pages too.'}]
    out = drawn(tmp_path, monkeypatch, hidden_offers=offers, say='''(() => {
      const [a, b] = RLINES, out = [rlHtml(), [rlDone(), rlAll()]]; rlRole[a.id] = 'H3'; rlSet(a, 'restore'); rlSet(b, 'keep_hidden');
      out.push(state.restore_hidden_lines, [rlDone(), rlAll()], rlLine(a));
      const other = twState({}); for (const [k, v] of twParts(state)) if (k.startsWith('line:')) twPut(other, k, v);
      out.push(other.restore_hidden_lines); twPut(other, 'line:' + a.id, null); out.push(other.restore_hidden_lines);
      rlSet(a, null); out.push(rlDone(), rlLine(a)); return out; })()''')
    html, before, rows, after, line, joined, less, left, cleared = out
    assert 'Lines Hidden by the Automatic Tagging (2)' in html and html.count('>Restore this line<') == 2 and 'Clear choice' not in html
    assert before == [0, 2] and after == [2, 2]
    assert rows == [{'id': 'hl:3:aaaaaaaa', 'page': 3, 'text': 'A line', 'action': 'restore', 'role': 'H3'},
                    {'id': 'hl:4:bbbbbbbb', 'page': 4, 'text': 'Another', 'action': 'keep_hidden', 'role': 'P'}]
    assert 'Restored as a heading at level 3 when the review is finished.' in line and 'Clear choice' in line
    assert joined == rows and less == rows[1:]
    assert left == 1 and 'Not decided yet' in cleared


# ------------------------------------------------------------------ the cover and its one picture
def picture(obj: str = '9 0', page: int = 1, alt: str = 'A box') -> list[dict]:
    audit = {'source': {'pages': 3}, 'figures': [{'obj': obj, 'page': page, 'image': None}]}
    return core.build_items({'alt': [{'obj': obj, 'alt': alt}]}, audit)


@pytest.mark.parametrize('items, decided, offered', [
    (picture(), {}, True),
    (picture(), {'status': 'approved'}, False),
    (picture(), {'status': 'approved', 'cover': True}, True),
    (picture() + picture('10 0'), {}, False),
    (picture(alt=' '), {}, False),
    (picture(page=2), {}, False),
])
def test_the_cover_card_has_the_alt_text_only_of_its_one_undecided_picture(tmp_path, monkeypatch, items, decided, offered):
    say = f'(state.decisions["alt:9 0"] = {json.dumps(decided)}, !!cvItem({{ page: 1 }}) && !cvItem({{ page: 2 }}))'
    assert drawn(tmp_path, monkeypatch, say=say, items=items, addable={}) is offered


def test_the_page_is_decided_first_and_a_failed_step_keeps_the_words(tmp_path):
    keep = part('async function cvKeep(', 'async function cvClear(')
    out = ran(tmp_path, '''
      const did = [], ntSaid = {}, altTyped = {}, state = { decisions: {} }, document = { querySelector: () => null, getElementById: () => null };
      let first = true, second = true, last = '';
      const cvText = it => it.ai, ntDraw = () => {}, ntSays = t => { last = t; }, twDraw = () => {}, sgOwn = () => {}, pressed = () => {}, dec = id => state.decisions[id] || (state.decisions[id] = {});
      const ntPost = async () => { did.push('page'); return first; }, altSave = async put => { did.push('alt'); put(); return second; };
      ''' + keep + '''
      (async () => {
        const it = { id: 'alt:9 0', ai: 'A box' }, out = [], go = async (typed, a, b, p) => {
          did.length = 0; state.decisions = {}; altTyped[it.id] = typed; first = a; second = b; await cvKeep(it, p || { page: 1 });
          out.push([did.join(' '), (state.decisions[it.id] || {}).status || null, altTyped[it.id] || null, last]); };
        await go('A red box', false, true); await go('A red box', true, false); await go('A red box', true, true); await go('A box', true, true, { page: 1, decision: { choice: 'picture_only' } }); await go(' ', true, true);
        ''' + PRINT + '''(JSON.stringify(out)); })();''')
    failed, half, done, again, empty = json.loads(out[-1])
    assert failed[:3] == ['page', None, 'A red box']                 # no alt text is chosen for a page that was not decided
    assert half[0] == 'page alt' and half[2] == 'A red box' and 'could not be saved yet' in half[3]
    assert done[:3] == ['page alt', 'changed', None]
    assert again[:3] == ['alt', 'approved', None]                    # only the step that is missing
    assert empty[0] == '' and empty[3] == 'Enter a description first.'


# ------------------------------------------------------------------ an edit of alt texts alone
def test_the_short_review_opens_only_with_the_proof(tmp_path, monkeypatch):
    say = '[altOnly, els["alt-only"] ? els["alt-only"].innerHTML : "", AO ? aoText(AO.rows[0]) : null]'
    edit = {'targets': [], 'changed': [], 'alt_edits': [], 'alt_only': {'checked': ['every page: its content, size and tab order', 'all tags'], 'rows': [{'obj': '9 0', 'page': 1, 'before': 'A box', 'after': 'A <red> box'}]}}
    (tmp_path / 'a').mkdir()
    short, html, chosen = drawn(tmp_path / 'a', monkeypatch, say=say, items=picture(), addable={}, hand_edit=edit)
    assert short is True and chosen is None                          # nothing is approved beforehand
    assert 'Alt Text Changed by the Edit (1)' in html and 'Compared and Found the Same (2)</summary><ul><li>Every page: its content, size and tab order</li><li>All tags</li></ul>' in html
    assert '>Show the full review</button>' in html and '>Approve this alt text</button>' in html and 'A &lt;red&gt; box' in html
    (tmp_path / 'b').mkdir()
    short, html, _ = drawn(tmp_path / 'b', monkeypatch, say=say, items=picture(), addable={}, hand_edit={**edit, 'alt_only': None})
    assert short is False and html == ''


# ------------------------------------------------------------------ folded sections, and several choices cleared at once
def test_a_section_folds_only_when_nothing_in_it_is_open(tmp_path, monkeypatch):
    items = picture()
    out = drawn(tmp_path, monkeypatch, items=items, addable={}, say='''(() => {
      const it = items[0], id = sections().find(s => (s.items || []).includes(it)).id, card = {}, field = { value: 'a', defaultValue: 'a', closest: () => null };
      let bad = null; const sec = { id, contains: x => x === card, querySelector: () => bad, querySelectorAll: () => [field] }, can = () => foldCan(sec), out = [can()];
      els['card-' + it.id] = card; state.decisions[it.id] = { status: 'approved' }; out.push(can());
      marks[it.id] = { html: ['x'] }; out.push(can()); delete marks[it.id];
      field.value = 'b'; out.push(can()); field.value = 'a'; bad = {}; out.push(can()); bad = null;
      document.activeElement = card; out.push(can()); document.activeElement = null; out.push(can(), folded.size); return out; })()''')
    assert out == [False, True, False, False, False, False, True, 0]


def test_undo_brings_whole_choices_back_and_keeps_a_newer_one(tmp_path, monkeypatch):
    out = drawn(tmp_path, monkeypatch, items=picture() + picture('10 0'), addable={}, say='''(() => {
      const [a, b] = items.map(it => it.id), was = { status: 'changed', value: 'Mine', by: 'Kim', note: 'old' }; state.decisions = { [a]: { ...was }, [b]: { ...was } };
      const rows = [a, b].map(id => [id, twCopy(state.decisions[id])]); [a, b].forEach(id => wipeChoice(state.decisions[id])); const out = [twCopy(state.decisions[a])];
      state.decisions[a].note = 'new'; state.decisions[b] = { status: 'rejected' }; clrBack = { rows, adds: [], said: '' }; clrUndo();
      out.push(state.decisions[a], state.decisions[b], clrBack.said); return out; })()''')
    assert out[0] == {'value': 'Mine', 'note': 'old'}
    assert out[1] == {'status': 'changed', 'value': 'Mine', 'by': 'Kim', 'note': 'new'} and out[2] == {'status': 'rejected'}
    assert out[3] == 'The choice of 1 row is back. 1 row was decided again since and keeps its new choice.'


def test_nothing_folds_or_clears_by_itself():
    text = source()
    assert len(re.findall(r'folded\.add\(', text)) == 1 and text.index("getElementById('foldBtn')") < text.index('folded.add(')
    assert '<button type="button" id="foldBtn">Fold decided sections</button>' in text
