"""#227 (wave C2): "Suggested Groups" on the review page: what is selected beforehand, when the approval button works, and what it is called.
The page's own functions run through node or macOS's jsc."""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_review_views import PAGE, cut, run_js

def block():
    s = PAGE[PAGE.index('const SG = {'):PAGE.index('function sgGroup(g, i) {')]
    return s.replace("document.getElementById('suggested')", 'null')
STUBS = """
const P = typeof print === 'function' ? print : console.log, esc = String, fmtN = String, OCR_ONLY = false, finished = false, PAGE_LABELS = {}, BANDS = { top: 'Top' }, addById = {}, byId = {};
const pageLink = n => 'PDF ' + n, tc = String, tagWord = t => t === 'P' ? 'P (paragraph)' : t, itemName = String, navOf = (a, b) => a + '/' + b, stateName = id => state.decisions[id].status, stateNow = id => (state.decisions[id] || {}).status, clearBtn = (a, w) => '<button ' + a + '>Clear choice</button>', langOpts = () => '<option>', langNameOf = c => 'Name of ' + c;
const added = t => state.additions.find(a => 'add:retype:' + a.target === t.id), sgSeenAll = g => sgAsked(g).forEach(r => sgSeen.add(sgKey(g, r)));
let state = { decisions: {}, additions: [], left_as_is: {} };
"""
def run(tmp_path, body): return run_js(STUBS + block() + body, tmp_path)
WORDS = """
SG.groups = [{ id: 'words', kind: 'ocr_words', ten: true, notes: [], rows: Array.from({ length: 23 }, (_, i) => ({ id: 'w' + i, ocr: 'a' + i, reads: 'b' + i, page: i + 1, count: 1, note: i < 2 ? 'Adds a Dot the Scan May Not Show' : null, places: [{ page: i + 1, shot: 'w' + i + '.png' }] })) }];
const g = SG.groups[0], text = h => h.replace(/<select.*?<\\/select>/g, '').replace(/<[^>]*>/g, '|').replace(/\\|+/g, '|'), off = h => / disabled[^>]*>Approve/.test(h);
"""
def test_a_list_of_ten_starts_without_the_noted_rows_and_waits_until_all_were_seen(tmp_path):
    r = run(tmp_path, WORDS + """const out = [sgShown(g).filter(r => sgTicked(g, r)).length, off(sgActs(g)), text(sgActs(g))]; sgSeenAll(g); out.push(off(sgActs(g)), text(sgActs(g)));
      sgOn.add('w0'); sgOn.add('w1'); out.push(text(sgActs(g))); for (let i = 1; i < 10; i++) state.decisions['w' + i] = { status: 'approved' }; out.push(text(sgActs(g)), sgState(g)); P(JSON.stringify(out));""")
    assert r[0] == 8 and r[1] is True and '10 rows have not been on the screen in full yet.' in r[2]
    assert r[3] is False and r[4] == '|Approve these 8 readings|Show the next ten|'
    assert 'Approve these 10 readings' in r[5] and '|Approve this reading|' in r[6] and r[7] == '9 of 23 decided.'

def test_the_last_list_is_named_by_its_number(tmp_path):
    r = run(tmp_path, WORDS + "sgAt.words = 1; const a = text(sgActs(g)); sgAt.words = 2; P(JSON.stringify([a, text(sgActs(g)), sgShown(g).length, sgTitle(g)]));")
    assert 'Show the previous ten' in r[0] and 'Show the next 3' in r[0] and 'Show the next' not in r[1] and r[2] == 3 and r[3] == 'Misread OCR Words (23)'

HEADS = """
const row = (o, now) => ({ id: 'retype:' + o, obj: o, page: +o[0], text: 'Line ' + o, was: 'H2', now, note: null, shot: 'h' + o + '.png' });
SG.outline = [['1 0', 'H1', 'H1'], ['2 0', 'H2', 'H2'], ['3 0', 'H2', 'H3'], ['4 0', 'H2', 'H3'], ['5 0', 'H2', 'H3'], ['6 0', 'H3', 'H3']].map(([obj, was, now]) => ({ obj, was, now, page: +obj[0], text: 'Line ' + obj }));
SG.groups = [{ id: 'look', kind: 'headings', ten: false, level: 'H3', look: 'bold', notes: NOTES, rows: ['3 0', '4 0', '5 0'].map(o => row(o, 'H3')), more: [{ obj: '6 0', page: 6, text: 'Line 6 0', was: 'H3', shot: 'h6.png' }] }];
const g = SG.groups[0], text = h => h.replace(/<select.*?<\\/select>/g, '').replace(/<[^>]*>/g, '|').replace(/\\|+/g, '|');
"""
def test_a_group_with_a_note_needs_its_confirmation(tmp_path):
    r = run(tmp_path, HEADS.replace('NOTES', "[{ key: 'shared', title: 'Different Printed Look', say: '' }]") + """sgSeenAll(g); const out = [sgAsked(g).filter(r => sgTicked(g, r)).length, text(sgActs(g))];
      g.rows[1].note = 'Looks Like a Sentence'; out.push(text(sgActs(g))); g.rows[1].note = null; sgAsked(g).forEach(r => sgOn.add(r.id)); out.push(/ disabled/.test(sgActs(g))); sgOk.look = true; out.push(/ disabled/.test(sgActs(g)), text(sgActs(g))); P(JSON.stringify(out));""")
    assert r[0] == 0 and 'I compared the notes above with the pages. Select all 3 heading changes' in r[1] and 'Select the 2 heading changes without a note of their own' in r[2]
    assert r[3] is True and r[4] is False and 'Approve these 3 heading changes' in r[5]

def test_the_level_shows_in_the_lines_around_and_more_lines_come_only_on_demand(tmp_path):
    r = run(tmp_path, HEADS.replace('NOTES', '[]') + """const out = [sgMoreHtml(g, sgLevels(g)), sgLevels(g)['4 0'].parent.text, sgTitle(g)]; sgLevel.look = 'H4'; const lv = sgLevels(g);
      out.push([lv['3 0'].n, lv['3 0'].skip, lv['4 0'].skip, lv['6 0'].n], text(sgMoreHtml(g, lv)), text(sgActs(g))); sgMore.look = true; out.push(sgLevels(g)['6 0'].n, text(sgActs(g))); P(JSON.stringify(out));""")
    assert r[:3] == ['', 'Line 2 0', 'Heading Changes: H2 to H3 (3)'] and r[3] == [4, True, False, 3]
    assert 'Also change 1 more line printed like these to level 4' in r[4] and 'Approve these 3 heading changes' in r[5] and r[6] == 4 and 'Approve these 4 heading changes' in r[7]

def test_the_note_follows_the_level_chosen(tmp_path):
    r = run(tmp_path, HEADS.replace('NOTES', '[]') + """g.levels = { H3: [], H4: [{ key: 'sharedH4', title: 'Different Printed Look', say: '' }] }; const n = () => sgAsked(g).filter(r => sgTicked(g, r)).length, out = [n()]; sgLevel.look = 'H4';
      out.push(n(), text(sgActs(g))); g.more[0].note = 'Looks Like a Sentence'; g.more[0].was = 'H2'; sgMore.look = true; out.push(/tick-more" checked/.test(sgMoreHtml(g, sgLevels(g)))); sgOn.add('+6 0'); out.push(/tick-more" checked/.test(sgMoreHtml(g, sgLevels(g)))); P(JSON.stringify(out));""")
    assert r[0] == 3 and r[1] == 0 and 'I compared the notes above' in r[2] and r[3:] == [False, True]

def test_a_heading_group_lists_the_cards_printed_alike_that_stay_out(tmp_path):
    r = run(tmp_path, HEADS.replace('NOTES', '[]') + """const none = sgAlone(g), one = { id: 'retype:9 0', obj: '9 0', page: 9, text: 'Line 9', was: 'H1', now: 'H3', why: 'it changes to or from level 1' };
      g.left = [one]; state.decisions['retype:9 0'] = { status: 'Rejected' }; const a = sgAlone(g); g.left = [one, { ...one, page: 8, was: 'P' }]; P(JSON.stringify([none, a, text(a), text(sgAlone(g)), sgList(g).includes('Not in This Group')]));""")
    assert r[0] == '' and 'href="#card-' not in r[1] and r[4] is False      # drawn beside the list, which goes when the group is decided
    assert r[2] == '|Not in This Group (1)|The AI also changes 1 more line printed like these. It keeps a card of its own below, and the level chosen here does not reach it.|PDF 9: |Line 9| · H1 → H3 · Rejected|Why it stays out: it changes to or from level 1.|'
    assert 'The AI also changes 2 more lines printed like these. Each one keeps a card of its own below, and the level chosen here does not reach them.' in r[3] and 'P (paragraph) → H3' in r[3]
    assert "sgList(g) : '') + sgAlone(g)" in PAGE

def test_an_open_group_follows_the_cards_below(tmp_path):
    assert 'statesSay(); sgFollow();' in cut('function updateCounts() {')
    r = run(tmp_path, HEADS.replace('NOTES', '[]') + """globalThis.document = { getElementById: () => true }; let drew = []; function sgDraw(g) { drew.push(g.id); sgDrawn[g.id] = sgChosen(g); } function sgTop() { drew.push('top'); }
      const step = () => { drew = []; sgFollow(); return drew.join(); }, out = []; sgDraw(g); out.push(step()); sgOpen = true; out.push(step()); state.decisions['retype:3 0'] = { status: 'approved' }; out.push(step(), step());
      state.decisions['retype:2 0'] = { status: 'changed', value: 'H4' }; sgBusy = true; out.push(step()); sgBusy = false; out.push(step()); state.decisions['alt:1'] = { status: 'approved' }; out.push(step()); P(JSON.stringify(out));""")
    assert r == ['', '', 'look,top', '', '', 'look,top', '']      # closed; nothing new; a row; drawn once; not during a press; a heading around the rows; another card

def test_undo_is_offered_for_the_rows_the_press_still_decides(tmp_path):
    r = run(tmp_path, WORDS + """const rows = ['w2', 'w3', 'w4'].map(id => ({ id })); SG.presses = [{ id: 'p1', group: 'words', rows }]; for (const x of rows) state.decisions[x.id] = { status: 'approved', bulk: 'suggested', press: 'p1' };
      const a = text(sgActs(g)); state.decisions.w3 = { status: 'rejected' }; const b = text(sgActs(g)); delete state.decisions.w2; delete state.decisions.w4; P(JSON.stringify([a, b, text(sgActs(g))]));""")
    assert 'Undo the approval of these 3 readings' in r[0] and 'Undo the approval of these 2 readings' in r[1] and 'Undo' not in r[2]

def test_a_choice_by_hand_leaves_the_group_and_the_cards_stay():
    assert "if (act !== 'note') { sgOwn(d);" in cut('function onEdit(e) {') and 'sgOwn(d)' in cut('function clearChoice(art) {') and 'delete d.press' in cut('function langSet(')
    assert 'delete v.press' in cut('function twDecide(') and 'All cards stay below and can be decided one by one.' in PAGE
    assert PAGE.index('id="suggested"') < PAGE.index('id="addPanel"') and "clearBtn('data-sg=\"clear\"'" in PAGE and '>Undo the approval of ' in PAGE
