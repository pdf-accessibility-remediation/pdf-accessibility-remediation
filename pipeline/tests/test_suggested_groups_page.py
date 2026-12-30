"""#227: "Suggested Groups" on the review page: what is selected beforehand, when the approval button works, and what it is called.
The page's own functions run through node or macOS's jsc."""

import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_review_views import PAGE, cut, run_js


def block():
    s = PAGE[PAGE.index('const SG = {') : PAGE.index('function sgGroup(g, i) {')]
    return s.replace("document.getElementById('suggested')", 'null')


STUBS = """
const P = typeof print === 'function' ? print : console.log, esc = String, fmtN = String, OCR_ONLY = false, finished = false, PAGE_LABELS = {}, BANDS = { top: 'Top' }, addById = {}, byId = {};
const pageLink = n => 'PDF ' + n, tc = String, tagWord = t => t === 'P' ? 'P (paragraph)' : t, itemName = String, navOf = (a, b) => a + '/' + b, stateName = id => state.decisions[id].status, stateNow = id => (state.decisions[id] || {}).status, clearBtn = (a, w) => '<button ' + a + '>Clear choice</button>', langOpts = () => '<option>', langNameOf = c => 'Name of ' + c;
const pagePic = (n, h) => '<img page ' + n + '>', plural = (n, one, many) => n + ' ' + (n === 1 ? one : many), added = t => state.additions.find(a => 'add:retype:' + a.target === t.id), sgSeenAll = g => sgAsked(g).forEach(r => sgSeen.add(sgKey(g, r)));
let state = { decisions: {}, additions: [], left_as_is: {} };
"""


def run(tmp_path, body):
    return run_js(STUBS + block() + body, tmp_path)


WORDS = """
SG.groups = [{ id: 'words', kind: 'ocr_words', ten: true, notes: [], rows: Array.from({ length: 23 }, (_, i) => ({ id: 'w' + i, ocr: 'a' + i, reads: 'b' + i, page: i + 1, count: 1, note: i < 2 ? 'Adds a Dot the Scan May Not Show' : null, places: [{ page: i + 1, shot: 'w' + i + '.png' }] })) }];
const g = SG.groups[0], text = h => h.replace(/<select.*?<\\/select>/g, '').replace(/<[^>]*>/g, '|').replace(/\\|+/g, '|'), off = h => / disabled[^>]*>Approve/.test(h);
"""


def test_a_list_of_ten_starts_without_the_noted_rows_and_waits_until_all_were_seen(tmp_path):
    r = run(
        tmp_path,
        WORDS
        + """const out = [sgShown(g).filter(r => sgTicked(g, r)).length, off(sgActs(g)), text(sgActs(g))]; sgSeenAll(g); out.push(off(sgActs(g)), text(sgActs(g)));
      sgOn.add('w0'); sgOn.add('w1'); out.push(text(sgActs(g))); for (let i = 1; i < 10; i++) state.decisions['w' + i] = { status: 'approved' }; out.push(text(sgActs(g)), sgState(g)); P(JSON.stringify(out));""",
    )
    assert r[0] == 8 and r[1] is True and '10 rows have not been shown in full yet.|Show the next rows|' in r[2]
    assert r[3] is False and r[4] == '|Approve these 8 readings|Select rows to reject|Show the next ten|'
    assert 'Approve these 10 readings' in r[5] and '|Approve this reading|' in r[6] and r[7] == '9 of 23 decided.'


def test_the_last_list_is_named_by_its_number(tmp_path):
    r = run(
        tmp_path,
        WORDS
        + 'sgAt.words = 1; const a = text(sgActs(g)); sgAt.words = 2; P(JSON.stringify([a, text(sgActs(g)), sgShown(g).length, sgTitle(g)]));',
    )
    assert (
        'Show the previous ten' in r[0]
        and 'Show the next 3' in r[0]
        and 'Show the next' not in r[1].replace('Show the next rows', '')
        and r[2] == 3
        and r[3] == 'Misread OCR Words (23)'
    )


HEADS = """
const row = (o, now) => ({ id: 'retype:' + o, obj: o, page: +o[0], text: 'Line ' + o, was: 'H2', now, note: null, shot: 'h' + o + '.png' });
SG.outline = [['1 0', 'H1', 'H1'], ['2 0', 'H2', 'H2'], ['3 0', 'H2', 'H3'], ['4 0', 'H2', 'H3'], ['5 0', 'H2', 'H3'], ['6 0', 'H3', 'H3']].map(([obj, was, now]) => ({ obj, was, now, page: +obj[0], text: 'Line ' + obj }));
SG.groups = [{ id: 'look', kind: 'headings', ten: false, level: 'H3', look: 'bold', notes: NOTES, rows: ['3 0', '4 0', '5 0'].map(o => row(o, 'H3')), more: [{ obj: '6 0', page: 6, text: 'Line 6 0', was: 'H3', shot: 'h6.png' }] }];
const g = SG.groups[0], text = h => h.replace(/<select.*?<\\/select>/g, '').replace(/<[^>]*>/g, '|').replace(/\\|+/g, '|');
"""


def test_a_group_with_a_note_needs_its_confirmation(tmp_path):
    r = run(
        tmp_path,
        HEADS.replace('NOTES', "[{ key: 'shared', title: 'Different Printed Look', say: '' }]")
        + """sgSeenAll(g); const out = [sgAsked(g).filter(r => sgTicked(g, r)).length, text(sgActs(g))];
      g.rows[1].note = 'Looks Like a Sentence'; out.push(text(sgActs(g))); g.rows[1].note = null; sgAsked(g).forEach(r => sgOn.add(r.id)); out.push(/ disabled/.test(sgActs(g))); sgOk.look = true; out.push(/ disabled/.test(sgActs(g)), text(sgActs(g))); P(JSON.stringify(out));""",
    )
    assert (
        r[0] == 0
        and 'I compared the notes above with the pages. Select all 3 heading changes' in r[1]
        and 'Select the 2 heading changes without a note of their own' in r[2]
    )
    assert r[3] is True and r[4] is False and 'Approve these 3 heading changes' in r[5]


def test_the_level_shows_in_the_lines_around_and_more_lines_come_only_on_demand(tmp_path):
    r = run(
        tmp_path,
        HEADS.replace('NOTES', '[]')
        + """const out = [sgMoreHtml(g, sgLevels(g)), sgLevels(g)['4 0'].parent.text, sgTitle(g)]; sgLevel.look = 'H4'; const lv = sgLevels(g);
      out.push([lv['3 0'].n, lv['3 0'].skip, lv['4 0'].skip, lv['6 0'].n], text(sgMoreHtml(g, lv)), text(sgActs(g))); sgMore.look = true; out.push(sgLevels(g)['6 0'].n, text(sgActs(g))); P(JSON.stringify(out));""",
    )
    assert r[:3] == ['', 'Line 2 0', 'Heading Changes: H2 to H3 (3)'] and r[3] == [4, True, False, 3]
    assert (
        'Also change 1 more line printed like these to level 4' in r[4]
        and 'Approve these 3 heading changes' in r[5]
        and r[6] == 4
        and 'Approve these 4 heading changes' in r[7]
    )


def test_the_note_follows_the_level_chosen(tmp_path):
    r = run(
        tmp_path,
        HEADS.replace('NOTES', '[]')
        + """g.levels = { H3: [], H4: [{ key: 'sharedH4', title: 'Different Printed Look', say: '' }] }; const n = () => sgAsked(g).filter(r => sgTicked(g, r)).length, out = [n()]; sgLevel.look = 'H4';
      out.push(n(), text(sgActs(g))); g.more[0].note = 'Looks Like a Sentence'; g.more[0].was = 'H2'; sgMore.look = true; out.push(/tick-more" checked/.test(sgMoreHtml(g, sgLevels(g)))); sgOn.add('+6 0'); out.push(/tick-more" checked/.test(sgMoreHtml(g, sgLevels(g)))); P(JSON.stringify(out));""",
    )
    assert r[0] == 3 and r[1] == 0 and 'I compared the notes above' in r[2] and r[3:] == [False, True]


def test_a_heading_group_lists_the_cards_printed_alike_that_stay_out(tmp_path):
    r = run(
        tmp_path,
        HEADS.replace('NOTES', '[]')
        + """const none = sgAlone(g), one = { id: 'retype:9 0', obj: '9 0', page: 9, text: 'Line 9', was: 'H1', now: 'H3', why: 'it changes to or from level 1' };
      g.left = [one]; state.decisions['retype:9 0'] = { status: 'rejected' }; const a = sgAlone(g); g.left = [one, { ...one, id: 'retype:8 0', page: 8, was: 'P' }]; P(JSON.stringify([none, a, text(a), text(sgAlone(g)), sgList(g).includes('Not in This Group')]));""",
    )
    assert (
        r[0] == '' and 'href="#card-' not in r[1] and r[4] is False
    )  # drawn beside the list, which goes when the group is decided
    assert r[2] == (
        '|Not in This Group (1)|The AI also changes 1 more line printed like these. It needs a closer look, so it is decided on its own, and the level chosen above does not apply to it.'
        '|Line 9| |PDF 9 · |H1 → H3|Reason: it changes to or from level 1.|rejected|Clear choice|'
    )
    assert (
        'They need a closer look, so each one is decided on its own, and the level chosen above does not apply to them.'
        in r[3]
        and 'P (paragraph) → H3' in r[3]
    )
    assert (
        r[3].count('|Approve|Reject|') == 1 and 'checkbox' not in r[1] and r[1].count('<img page 9>') == 1
    )  # decided where it stands, beside its page, and never ticked
    assert "sgList(g) : '') + sgAlone(g)" in PAGE


def test_an_open_group_follows_the_cards_below(tmp_path):
    assert 'statesSay(); sgFollow();' in cut('function updateCounts() {')
    r = run(
        tmp_path,
        HEADS.replace('NOTES', '[]')
        + """globalThis.document = { getElementById: () => true }; let drew = []; function sgDraw(g) { drew.push(g.id); sgDrawn[g.id] = sgChosen(g); } function sgTop() { drew.push('top'); }
      const step = () => { drew = []; sgFollow(); return drew.join(); }, out = []; sgDraw(g); out.push(step()); sgOpen = true; out.push(step()); state.decisions['retype:3 0'] = { status: 'approved' }; out.push(step(), step());
      state.decisions['retype:2 0'] = { status: 'changed', value: 'H4' }; sgBusy = true; out.push(step()); sgBusy = false; out.push(step()); state.decisions['alt:1'] = { status: 'approved' }; out.push(step()); P(JSON.stringify(out));""",
    )
    assert r == [
        '',
        '',
        'look,top',
        '',
        '',
        'look,top',
        '',
    ]  # closed; nothing new; a row; drawn once; not during a press; a heading around the rows; another card


def test_undo_is_offered_for_the_rows_the_press_still_decides(tmp_path):
    r = run(
        tmp_path,
        WORDS
        + """const rows = ['w2', 'w3', 'w4'].map(id => ({ id })); SG.presses = [{ id: 'p1', group: 'words', rows }]; for (const x of rows) state.decisions[x.id] = { status: 'approved', bulk: 'suggested', press: 'p1' };
      const a = text(sgActs(g)); state.decisions.w3 = { status: 'rejected' }; const b = text(sgActs(g)); delete state.decisions.w2; delete state.decisions.w4; P(JSON.stringify([a, b, text(sgActs(g))]));""",
    )
    assert (
        'Undo the approval of these 3 readings' in r[0]
        and 'Undo the approval of these 2 readings' in r[1]
        and 'Undo' not in r[2]
    )


def test_words_outside_a_spelling_group_stay_named_after_its_last_decision(tmp_path):
    r = run_js(
        STUBS
        + block()
        + cut('function sgGroup(')
        + """
      const g = { id: 's', kind: 'spellings', ten: false, notes: [], rows: [{ id: 'w1', form: 'aloha', places: 1, pages: [1], sentence: 'say aloha' }], left: [{ form: 'mele', why: 'read two ways' }] }; SG.groups = [g];
      const pointer = () => (sgGroup(g, 0).match(/Not in This Group \\(1\\)/g) || []).length, out = [pointer()]; state.decisions.w1 = { status: 'approved' }; out.push(sgFree(g).length, pointer()); P(JSON.stringify(out));""",
        tmp_path,
    )
    assert r == [1, 0, 1]


SEND = """state.reviewer = ' Kim '; const twBase = 'r.1', TW_WIN = 'A', sent = [];
let press = null, version = null;                        // what the run answers: null is a lost answer
globalThis.fetch = async (path, o) => {
  sent.push(path); if (o) sent.push(JSON.parse(o.body).reviewer);
  const v = path.startsWith('/version') ? version : press; if (!v) throw new Error('lost'); return { ok: true, json: async () => v };
};
const row = id => ({ id, on: true }), body = { action: 'approve', rows: [row('w2'), row('w3'), { id: 'w4', on: false }] };
const done = (id, ids, more) => ({ id, group: 'words', rows: ids.map(i => ({ id: i })), ...more }), run = (presses, decisions) => ({ base: 'r.2', saved: { suggested_presses: presses, decisions: decisions || {}, additions: [] } });
const go = async undo => { try { const b = await sgSend(g, undo, undo ? { press: undo } : body); return [b.pressed, b.count, b.undone, b.stay, b.waiting, b.code].map(x => x === undefined ? null : x); } catch (e) { return 'unknown'; } };
"""


def sent(tmp_path, steps: str):
    js = (
        STUBS
        + block()
        + cut('async function sgSend(')
        + WORDS
        + SEND
        + '(async () => { const out = []; '
        + steps
        + ' P(JSON.stringify(out)); })();'
    )
    return run_js(js, tmp_path)


def test_after_a_lost_answer_the_run_says_whether_the_press_was_saved(tmp_path):
    out = sent(
        tmp_path,
        """
      press = { saved: {}, base: 'r.2', pressed: 'p1', count: 2 }; out.push(await go(), sent.splice(0));
      press = null; version = { base: 'r.1' }; out.push(await go(), sent.splice(0));
      version = run([done('p1', ['w3', 'w2'])]); out.push(await go());
      version = run([done('p2', ['w2', 'w3', 'w4']), done('p3', ['w2', 'w3'], { action: 'reject' }), { ...done('p4', ['w2', 'w3']), group: 'other' }]); out.push(await go());
      SG.presses = [done('p1', ['w2', 'w3'])]; version = run([done('p1', ['w2', 'w3'])]); out.push(await go());
      version = null; out.push(await go());""",
    )
    nothing = [None] * 5 + ['lost']
    assert out[0] == ['p1', 2, None, None, None, None] and out[1] == ['/suggested', 'Kim']
    assert out[2] == nothing and out[3] == [
        '/suggested',
        'Kim',
        '/version?from=r.1',
    ]  # the run still has what the window started from
    assert out[4] == ['p1', 2, None, None, None, None]  # it was saved
    assert out[5] == nothing  # other presses, of another window
    assert out[6] == nothing  # a press this window knew before
    assert out[7] == 'unknown'


def test_after_a_lost_answer_the_run_says_what_was_undone(tmp_path):
    out = sent(
        tmp_path,
        """
      SG.presses = [done('p1', ['w2', 'w3', 'w4'])]; const all = { w2: { status: 'approved' }, w3: { status: 'approved' }, w4: { status: 'rejected' } };
      version = run([done('p1', ['w2', 'w3', 'w4'])], all); out.push(await go('p1'));
      version = run([done('p1', ['w3'])], { w3: all.w3, w4: all.w4 }); out.push(await go('p1'));
      version = run([], {}); out.push(await go('p1'));""",
    )
    assert out == [[None] * 5 + ['lost'], [None, None, 1, 2, 1, None], [None, None, 3, 0, 0, None]]


def test_the_words_after_an_undo_say_which_rows_keep_their_choice(tmp_path):
    out = run_js(
        STUBS
        + block()
        + cut('function sgUndone(')
        + WORDS
        + """P(JSON.stringify([{ undone: 2, stay: 0 }, { undone: 2, stay: 1, waiting: 0 }, { undone: 2, stay: 3, waiting: 1 }, { undone: 0, stay: 2, waiting: 2 }]
      .map(b => sgUndone(g, {}, b))));""",
        tmp_path,
    )
    assert out[0] == 'The approval of 2 readings was undone.' and out[1].endswith(
        ' 1 row was changed by hand afterwards and keeps its choice.'
    )
    assert (
        ' 2 rows were changed by hand afterwards and keep their choices. 1 row keeps its choice, because two windows hold different choices for it. Decide that first'
        in out[2]
    )
    assert out[3].startswith('Nothing was undone. 2 rows keep their choices, because two windows')


def test_a_choice_by_hand_leaves_the_group_and_the_cards_stay():
    assert (
        "if (act !== 'note') { sgOwn(d);" in cut('function onEdit(e) {')
        and 'wipeChoice(d)' in cut('function clearChoice(art) {')
        and 'sgOwn(d)' in cut('function wipeChoice(d) {')
        and 'delete d.press' in cut('function langSet(')
    )
    assert 'delete v.press' in cut('function twDecide(') and 'every decision keeps its own card below.' in PAGE
    assert (
        PAGE.index('id="suggested"') < PAGE.index('id="addPanel"')
        and 'clearBtn(\'data-sg="clear"\'' in PAGE
        and "(by.action === 'reject' ? 'rejection' : 'approval')" in PAGE
    )


REJECT = """const ticks = () => sgAsked(g).filter(r => sgTicked(g, r)).length, note = [{ key: 'shared', title: 'Different Printed Look', say: '' }];
"""


def test_rejecting_starts_with_nothing_selected_and_leaves_nothing_behind(tmp_path):
    r = run(
        tmp_path,
        HEADS.replace('NOTES', "[{ key: 'shared', title: 'Different Printed Look', say: '' }]")
        + REJECT
        + """sgSeenAll(g); sgAsked(g).forEach(r => sgOn.add(r.id)); sgOk[sgMine(g)] = true; const out = [ticks(), text(sgActs(g))];
      sgRej.look = new Set(); out.push(ticks(), text(sgActs(g)), sgOk[sgMine(g)] === undefined, / disabled/.test(sgActs(g)));
      sgRej.look = new Set(['retype:3 0', 'retype:4 0']); sgHand.add('-retype:3 0'); sgOk[sgMine(g)] = true; out.push(ticks(), text(sgActs(g)), / disabled/.test(sgActs(g)), sgLevels(g)['3 0'].n);
      delete sgRej.look; out.push(ticks(), sgOk[sgMine(g)], sgHand.has('retype:3 0')); P(JSON.stringify(out));""",
    )
    assert r[0] == 3 and 'Approve these 3 heading changes|Select rows to reject|' in r[1]
    assert (
        r[2] == 0
        and 'Select all 3|Reject the selected heading changes|Back to approving|' in r[3]
        and 'New level' not in r[3]
        and r[4] is True
        and r[5] is True
    )
    assert (
        r[6] == 2 and 'Reject these 2 heading changes' in r[7] and r[8] is False and r[9] == 2
    )  # back at its old level
    assert r[10:] == [3, True, False]


def test_a_rejected_picture_says_that_it_needs_a_description(tmp_path):
    r = run(
        tmp_path,
        """SG.groups = [{ id: 'pic', kind: 'picture', ten: false, notes: [], rows: ['1', '2'].map(o => ({ id: 'd' + o, obj: o, page: +o, shot: o + '.png' })) }]; const g = SG.groups[0], text = h => h.replace(/<[^>]*>/g, '|');
      sgSeenAll(g); sgRej.pic = new Set(['d1', 'd2']); const a = text(sgActs(g)); SG.presses = [{ id: 'p', group: 'pic', action: 'reject', rows: [{ id: 'd1' }] }]; state.decisions.d1 = { status: 'rejected', press: 'p' }; P(JSON.stringify([a, text(sgActs(g))]));""",
    )
    assert (
        'Reject these 2 decorations' in r[0]
        and 'Each rejected picture then needs a description: 2 cards under "Figures and Alt Text".' in r[0]
        and 'Undo the rejection of this decoration' in r[1]
    )


def test_spellings_are_not_rejected_together(tmp_path):
    r = run(
        tmp_path,
        """SG.groups = [{ id: 's', kind: 'spellings', ten: true, notes: [], rows: [{ id: 'l1', form: 'tah-roh', places: 1, pages: [1], sentence: 'tah-roh' }] }]; P(JSON.stringify([sgActs(SG.groups[0])]));""",
    )
    assert 'to-reject' not in r[0] and 'without a language' in r[0]


def test_the_title_names_what_is_still_to_be_decided(tmp_path):
    r = run(
        tmp_path,
        """const g = (id, kind, n) => ({ id, kind, ten: false, notes: [], rows: Array.from({ length: n }, (_, i) => ({ id: id + i })) }), out = [];
      SG.groups = [g('a', 'headings', 107), g('b', 'ocr_words', 52), g('c', 'picture', 20)]; out.push(sgWhole()); state.decisions = Object.fromEntries(SG.groups[1].rows.map(r => [r.id, { status: 'approved' }])); out.push(sgWhole(), sgIntro());
      SG.groups.push(g('d', 'headings', 1), g('e', 'spellings', 1)); out.push(sgWhole(), sgIntro()); SG.groups = [SG.groups[1]]; out.push(sgWhole(), sgIntro()); P(JSON.stringify(out));""",
    )
    assert (
        r[0] == 'Suggested Groups: 107 Heading Changes, 52 Misread OCR Words, 20 Places of One Picture'
        and r[1] == 'Suggested Groups: 107 Heading Changes, 20 Places of One Picture'
    )
    assert (
        r[2]
        == 'Each group puts similar decisions side by side so they can be checked together. Opening a group decides nothing, and every decision keeps its own card below.'
    )
    assert r[3] == 'Suggested Groups: 4 Groups, 129 Similar Decisions' and r[4].startswith(
        'The groups hold heading changes, pictures and phonetic spellings. Each group'
    )
    assert r[5:] == ['Suggested Groups: All Decided', 'Every decision in these groups has been made.']


def test_it_is_a_disclosure_that_opens_by_itself_only_before_the_person_starts():
    assert '<details id="sgFold" hidden><summary><h2 id="sgTitle">' in PAGE and 'Review suggested groups' not in PAGE
    part = cut('function sgOpensItself() {')
    for w in (
        '!finished',
        'SG.groups.length <= SG_FEW',
        'sgPictures() <= SG_PICTURES',
        '!sgClosed()',
        '!sgMoved',
        '!typing',
        'sgStart === JSON.stringify',
    ):
        assert w in part, w


# ------------------------------------------------------------------ the hiding rules that hid every line they name: one fold
DOM = """
let html = 0; class El { constructor(tag) { this.tag = tag; this.at = {}; this.kids = []; this.hidden = false; } setAttribute(k, v) { this.at[k] = String(v); if (k === 'hidden') this.hidden = true; }
  append(...xs) { xs.forEach(x => { if (x === undefined || x === null) throw new Error('nothing appended'); this.kids.push(x); }); } replaceChildren(...xs) { this.kids = []; this.append(...xs); } set innerHTML(v) { html++; }
  get text() { return this.kids.map(k => k instanceof El ? k.text : k).join(''); } all(f) { return this.kids.flatMap(k => k instanceof El ? [...(f(k) ? [k] : []), ...k.all(f)] : []); }
  querySelector(css) { const f = css === '.sg-list' ? x => x.at.class === 'sg-list' : x => x.at['data-sg'] === 'fold'; return this.all(f)[0] || null; } }
const list = new El('div'), box = new El('div'); list.setAttribute('class', 'sg-list'); box.append(list);
globalThis.document = { createElement: t => new El(t), getElementById: id => id === 'sg-0' ? box : id === 'sgLive' ? sgLive : box.all(x => x.at.id === id)[0] || null };
const sgLive = { textContent: '' }, printedNo = (n, l) => l, by = w => box.all(x => x.at['data-sg'] === w);
const BAD = '<img src=x onerror=alert(1)>';
SG.groups = [{ id: 'clean_rules', kind: 'clean_rules', ten: false, notes: [], rows: Array.from({ length: 12 }, (_, i) => ({ id: 'r' + i, page: i + 1, band: 'top', note: null, lines: [1, 2, 3].map(n => ({ page: n + i, text: i ? 'Head ' + n : BAD })) })) }]; const g = SG.groups[0];
g.rows.forEach(r => { byId[r.id] = 'Rule ' + r.id; }); PAGE_LABELS[2] = 'ii';
"""


def fold(tmp_path, body):
    page = block().replace("const sgLive = document.getElementById('sgLive'),", 'const ')
    return run_js(STUBS + page + DOM + body, tmp_path)


def test_one_closed_fold_says_how_many_rules_and_holds_every_line_and_page(tmp_path):
    r = fold(
        tmp_path,
        """sgFill(g); const b = by('fold')[0], pane = document.getElementById(b.at['aria-controls']), out = [by('fold').length, b.tag, b.text, b.at['aria-expanded'], pane.hidden];
      out.push(pane.all(x => x.at['data-opens']).length, pane.all(x => x.tag === 'li' && x.at['data-sg-row']).length, pane.all(x => x.at['data-opens'] === '2')[0].text, by('approve').length, by('reject').length, pane.text.includes(BAD), pane.all(x => x.tag === 'img').length, html);
      sgOpenFold(g, true); out.push(b.at['aria-expanded'], pane.hidden, sgLive.textContent); sgOpenFold(g, false); out.push(b.at['aria-expanded'], pane.hidden, sgLive.textContent, sgTitle(g), sgFoldWords({ ...g, rows: g.rows.slice(0, 1) })); P(JSON.stringify(out));""",
    )
    assert r[:5] == [1, 'button', '12 hiding rules hid every line they name', 'false', True]
    assert r[5:8] == [36, 12, 'PDF 2 (printed ii)'] and r[8:10] == [12, 12]
    assert r[10:13] == [True, 0, 0]  # words of the PDF are text, and nothing is written as HTML
    assert r[13:16] == ['true', False, 'List opened: 12 hiding rules, 36 lines.']
    assert r[16:19] == ['false', True, 'List closed.']
    assert r[19:] == ['Hiding Rules with Every Line Hidden (12)', '1 hiding rule hid every line it names']


def test_a_decided_rule_has_its_own_clear_choice_last_and_the_fold_stays(tmp_path):
    r = fold(
        tmp_path,
        """g.rows.forEach(r => { state.decisions[r.id] = { status: 'approved', bulk: 'suggested' }; }); state.decisions.r1 = { status: 'rejected' }; sgUnfold[g.id] = true; sgFill(g);
      const acts = box.all(x => x.at.class === 'st-acts').map(x => x.kids.map(k => k.text)); P(JSON.stringify([by('fold')[0].at['aria-expanded'], acts[0], acts[1], by('clear')[0].at.class, by('clear')[0].at['aria-label'], by('approve').length, by('tick').length]));""",
    )
    assert r[0] == 'true' and r[1] == ['approved in this group', 'Show its card', 'Clear choice']
    assert r[2] == ['rejected', 'Show its card', 'Clear choice'] and r[3:] == [
        'clear',
        'Clear choice: Hiding Rule: “<img src=x onerror=alert(1)>”',
        0,
        0,
    ]
    assert '.clear { margin-left: auto' in PAGE


def test_the_group_button_waits_for_the_lines_and_every_way_in_opens_the_fold(tmp_path):
    r = fold(
        tmp_path,
        """const text = h => h.replace(/<[^>]*>/g, '|').replace(/\\|+/g, '|'), out = [text(sgActs(g)), / disabled/.test(sgActs(g))]; sgSeenAll(g); out.push(text(sgActs(g)), / disabled/.test(sgActs(g))); P(JSON.stringify(out));""",
    )
    assert '12 rows have not been shown in full yet.|Show the next rows|' in r[0] and r[1] is True
    assert r[2] == '|Approve these 12 hiding rules|Select rows to reject|' and r[3] is False
    assert 'if (sgFolds(g)) sgUnfold[g.id] = true;' in cut('function sgGoTo(id) {')
    assert 'sgOpenFold(g, true)' in cut('function sgNextRows(g, box) {')
    assert 'sgFill(g)' in cut('function sgDraw(g) {') and 'SG.groups.forEach(sgFill)' in cut(
        'function renderSuggested() {'
    )
