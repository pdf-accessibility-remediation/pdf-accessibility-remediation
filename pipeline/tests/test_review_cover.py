"""The cover (PDF 1) when it is a scan without OCR text and holds one described picture: one button decides the page and the description, on the page's card
under "OCR Text" and on the picture's own card. Two records, so what is said and what "Clear choice" takes back depends on what the run really has.

    python -m pytest tests/test_review_cover.py -q
"""

import json
import re

import pytest

from review import core
from test_hidden_lines_list import drawn, ran
from test_review_page_cards import acts, ocr, page
from test_review_page_tools import PRINT, part, picture, source

BUTTON = 'Keep as a picture and approve the description'
BOTH = 'PDF 1 is kept as a picture, and its description is approved.'
CLEARED = 'The choices for PDF 1 and its description were cleared.'
UNSURE = 'The app did not answer, so the choices for PDF 1 and its description may or may not be saved. Reload the page to check the saved choices.'
SURFACES = pytest.mark.parametrize('at', ['page', 'figure'])


# ------------------------------------------------------------------ which cards offer it
def kept(mark: str = 'm1', choice: str = 'picture_only', **more) -> dict:
    return {'mark': mark, 'decision': {'choice': choice, 'reviewer': 'Kim', 'date': '2026-12-29', **more}}


ON_ITS_OWN = {'status': 'approved'}
PAIR = {'status': 'approved', 'cover': True, 'cover_mark': 'm1'}


@pytest.mark.parametrize(
    'decided, at, offered, both',
    [
        ({}, {}, True, False),
        ({}, kept(), True, False),  # the page was kept as a picture on its own: the description is left
        (PAIR, kept(), True, True),
        (
            PAIR,
            {},
            True,
            False,
        ),  # a clear that was saved for the page only: the same button and "Clear choice" finish it
        (PAIR, kept('m2'), False, False),  # kept again since, by a press of its own
        (PAIR, kept('m2', 'repair'), False, False),
        (PAIR, kept('m2', 'text', picture='more'), False, False),
        (
            {'status': 'approved', 'cover': True},
            kept(),
            False,
            False,
        ),  # from before the mark was kept: nothing proves the pair
        (ON_ITS_OWN, {}, False, False),
        (ON_ITS_OWN, kept(), False, False),
        ({'status': 'rejected'}, {}, False, False),
        ({}, kept('m2', 'repair'), False, False),
        ({}, kept('m2', 'text', picture='more'), False, False),
    ],
)
def test_both_cards_ask_the_same_question_about_the_pair(tmp_path, monkeypatch, decided, at, offered, both):
    p = page(1, sheet=False, text='Old words', flags=['It is the first page of the PDF'], **at)
    got = drawn(
        tmp_path,
        monkeypatch,
        items=picture(),
        addable={},
        ocr=ocr(p),
        say=f"""(() => {{ state.decisions['alt:9 0'] = {json.dumps(decided)};
        return [!!cvItem(cvPage()), cvBoth(items[0], cvPage()), ntCard(cvPage()), card(items[0])]; }})()""",
    )
    assert got[:2] == [offered, both]
    on_page, figure = got[2:]
    assert (BUTTON in on_page) is offered and ('>Keep as a picture<' in on_page) is not offered
    assert (BUTTON in figure) is (
        offered and not both
    )  # a pair that stands says so there, and "Clear choice" takes it back
    assert re.findall(r'value="(\w+)"[^>]*> (Approve|Change|Reject)<', figure) == [
        ('approved', 'Approve'),
        ('changed', 'Change'),
        ('rejected', 'Reject'),
    ]
    assert ('and the choice for PDF 1"' in figure) is both
    if offered and not both:
        for words in ('It is the first page of the PDF.', '>What OCR Read<', 'Old words', 'id="alt-field-fig-alt:9 0"'):
            assert words in figure, words
        assert 'id="alt-field-alt:9 0"' in on_page  # each field has an id of its own
    else:
        assert 'Old words' not in figure and 'data-alt-field' not in figure


def test_the_two_cards_and_a_pair_say_what_stands(tmp_path, monkeypatch):
    p = page(1, sheet=False, flags=['It is the first page of the PDF'], **kept())
    figure = lambda d: f"(state.decisions['alt:9 0'] = {json.dumps(d)}, cvFigHtml(items[0]))"  # noqa: E731
    pair, own = drawn(
        tmp_path, monkeypatch, items=picture(), addable={}, ocr=ocr(p), say=f'[{figure(PAIR)}, {figure(ON_ITS_OWN)}]'
    )
    assert (
        'PDF 1 is kept as a picture, and the description is approved with it. "Clear choice" takes both back.' in pair
    )
    assert 'PDF 1 is kept as a picture.<' in own and 'with it' not in own


@pytest.mark.parametrize('decided, more', [(PAIR, kept()), ({}, {})])
def test_neither_card_says_that_a_choice_stands_while_it_is_not_confirmed(tmp_path, monkeypatch, decided, more):
    p = page(1, sheet=False, flags=['It is the first page of the PDF'], **more)
    cards = f"""(() => {{ state.decisions['alt:9 0'] = {json.dumps(decided)}; cvLost = true; return [ntCard(cvPage()), cvFigHtml(items[0])]; }})()"""
    for html in drawn(tmp_path, monkeypatch, items=picture(), addable={}, ocr=ocr(p), say=cards):
        assert re.findall('<p class="st-status[^"]*">(.*?)</p>', html) == [
            'The choices for PDF 1 and its description are not confirmed.'
        ]


@pytest.mark.parametrize(
    'change',
    [
        'finished = true',
        "OCR.corrections = [{ page: 1, text: 'x' }]",
        "ocrEdits[1] = { text: 'x' }",
        "state.two_windows = { open: [{ key: 'decision:alt:9 0', now: null }] }",
        "items.push({ id: 'alt:10 0', key: 'alt', page: 1, ai: 'A map', context: {} })",
        "items.push({ id: 'artifacts.elements:0', key: 'artifacts', page: 1, ai: {}, context: {} })",
        "items[0].ai = ' '",
        'items[0].page = 2',
        "AUTO['alt:9 0'] = {}",
    ],
)
def test_the_button_is_offered_on_neither_card(tmp_path, monkeypatch, change):
    p = page(1, sheet=False, flags=['It is the first page of the PDF'])
    say = f'(() => {{ const p = cvPage(), was = !!cvItem(p); {change}; return [was, !!cvItem(p), ntCard(p), card(items[0])]; }})()'
    was, now, on_page, figure = drawn(tmp_path, monkeypatch, items=picture(), addable={}, ocr=ocr(p), say=say)
    assert was is True and now is False and BUTTON not in on_page + figure


def test_a_cover_with_decorations_stays_with_separate_choices(tmp_path, monkeypatch):
    """One described picture and nine proposals to hide parts of the page. Nobody has looked at the nine, so nothing is taken together."""
    parts = [{'obj': f'{n} 0', 'label': 'a line'} for n in range(45, 54)]
    audit = {
        'source': {'pages': 3},
        'figures': [{'obj': o, 'page': 1, 'image': None} for o in ['44 0'] + [x['obj'] for x in parts]],
    }
    items = core.build_items({'alt': [{'obj': '44 0', 'alt': 'A box'}], 'artifacts': {'elements': parts}}, audit)
    p = page(1, sheet=False, flags=['It is the first page of the PDF'])
    n, on_page, own, html = drawn(
        tmp_path,
        monkeypatch,
        items=items,
        addable={},
        ocr=ocr(p),
        say="""(() => { const before = ntCard(cvPage()); state.decisions['alt:44 0'] = { status: 'approved' };
        return [cvPictures().length, before, ntCard(cvPage()), items.map(card).join('')]; })()""",
    )
    assert n == 10 and BUTTON not in on_page + own + html and 'Scanned Page without OCR Text' not in html
    assert acts(on_page) == acts(own) == ['picture', 'repair']
    assert 'Alt Text of the Picture' not in own  # the description is not shown as the cover's either


@pytest.mark.parametrize(
    'decided, words, says',
    [
        ({'status': 'approved'}, 'A box', 'The description is approved.'),
        (
            {'status': 'changed', 'value': 'A <red> box'},
            'A &lt;red&gt; box',
            'The description is approved with changed words.',
        ),
        ({'status': 'rejected'}, None, None),
        ({}, None, None),
    ],
)
def test_a_description_decided_first_is_shown_to_read_only(tmp_path, monkeypatch, decided, words, says):
    p = page(1, sheet=False, flags=['It is the first page of the PDF'], **(kept('m2', 'repair') if not decided else {}))
    html, state = drawn(
        tmp_path,
        monkeypatch,
        items=picture(),
        addable={},
        ocr=ocr(p),
        say=f"""(() => {{ state.decisions['alt:9 0'] = {json.dumps(decided)}; return [ntCard(cvPage()), state.decisions['alt:9 0']]; }})()""",
    )
    assert state == decided  # drawing it changes nothing
    assert 'data-alt-field' not in html and BUTTON not in html
    assert ('Alt Text of the Picture</div>' in html) is bool(words)
    if words:
        assert f'<p>{words}</p>' in html and says in html
        assert (
            html.index(says) < html.index('>Keep as a picture<') and 'The description has a choice of its own.' in html
        )
        assert acts(html) == ['picture', 'repair']  # nothing to clear: the description's choice is not this card's


# ------------------------------------------------------------------ the page's own code, with a stand-in for the run
RUN = """
      let focused = null, fig = '', cards = 0, last = '', saves = 0; const out = [], did = [], held = new Set();
      const el = (id, own = {}) => ({ id, disabled: false, at: {}, setAttribute(k, v) { this.at[k] = v; if (k === 'data-cv-held') held.add(this); }, removeAttribute(k) { delete this.at[k]; held.delete(this); },
        hasAttribute(k) { return k in this.at; }, focus() { focused = id; }, matches: () => true, contains: () => false, querySelector: () => null, querySelectorAll: () => [], replaceWith() {}, append() {}, ...own });
      const finBtn = el('finish'), pageButton = el('page button'), figureButton = el('figure button'), bulkButton = el('bulk button'), clearButton = el('clear button');
      const figure = el('figure card', { querySelector: q => q === '.cv-said' ? el('figure message') : q === '.cv-fig' ? el('part') : q.includes('data-act=clear') ? clearButton : null, querySelectorAll: () => [figureButton] });
      const document = { activeElement: null, createElement: () => el('box', { firstElementChild: figure }), querySelector: q => el(q.includes('.ocr-fix-msg') ? 'page message' : 'page card'), querySelectorAll: () => [...held],
        getElementById: id => id === 'card-alt:9 0' ? figure : id === 'no-text' ? el(id, { querySelectorAll: () => [pageButton] }) : id === 'clearBar' ? el(id, { querySelectorAll: () => [bulkButton] }) : id === 'no-text-1' ? el(id) : null };
      const drawn = b => { b.disabled = false; b.removeAttribute('data-cv-held'); };      // a control that was drawn again is on again
      const OCR_ONLY = false, ADDABLE = {}, ALT_KEYS = new Set(['alt', 'page_figures']), marks = {}, ocrEdits = {}, ntSaid = {}, altTyped = {}, twBase = 'r.1';
      const items = [{ id: 'alt:9 0', key: 'alt', page: 1, ai: 'A box', context: {} }], it = items[0], byId = { [it.id]: it }; let finished = false, finishing = false;
      const esc = String, cardName = () => 'Alt text: Figure on PDF 1', altField = id => '[field: ' + (altTyped[id] ?? cvText(it)) + ']', ntWhy = () => '', ntReads = () => '', autoNow = () => new Set();
      const redraw = (box, html) => { drawn(figureButton); if (box.id === 'part') fig = html; }, card = () => { cards++; return ''; }, markCard = () => {}, repeatLines = () => {}, clrDraw = () => {}, progress = () => cvFollow(), showCuts = () => {}, msg = t => { last = t; };
      const clearChoice = art => { did.push('ordinary clear'); wipeChoice(state.decisions[art.dataset.id]); };
      const twCopy = v => JSON.parse(JSON.stringify(v)), twDiffs = st => (st.two_windows || {}).open || [], persist = () => {}, needName = () => { last = 'name'; focused = 'name'; }, ntDraw = () => {}, ntSays = t => { last = t; };
      const settled = async () => {}, pressed = () => {}, dec = id => state.decisions[id] || (state.decisions[id] = {}), twInto = b => { state.decisions = twCopy(b.saved.decisions); state.two_windows = b.saved.two_windows; };
      // what the run has: the page's decision and the draft's. page, words: 'saved', 'failed', or 'lost' (saved, but the answer never came). after: another window's change once the words are saved
      const run = { page: null, mark: '', words: null, open: null }; let state, OCR, page = 'saved', words = 'saved', up = true, after = null, between = null, n = 0;      // between: another window's change after this one has read the run, before its own save arrives
      const crypto = { getRandomValues: a => a.map(() => ++seed) }; let seed = 0;
      const ntAll = () => OCR.no_text.pages, shown = () => ({ pages: [{ page: 1, mark: run.mark, flags: [], decision: run.page && twCopy(run.page) }] }), draft = () => ({ decisions: run.words ? { [it.id]: twCopy(run.words) } : {}, two_windows: run.open });
      const put = (d, mark) => { if (JSON.stringify(d) !== JSON.stringify(run.page)) { run.page = d; n++; run.mark = d ? mark || 'm' + n : ''; } }, repair = { choice: 'repair', reviewer: 'Kim' }, theirs = { choice: 'text', reviewer: 'Lee' };
      const fetch = async path => { await null; if (!up) throw new Error('closed'); return { ok: true, json: async () => path === '/no-text' ? { no_text: shown() } : { base: 'r.2', saved: draft() } }; };
      const ntPost = async (_pages, x, _at, _say, tell) => {
        did.push('page ' + (ntAll()[0].mark === run.mark ? 'with the mark' : 'with an old mark')); if (between) between(); await null;
        if (ntAll()[0].mark !== run.mark) return void tell(page === 'lost' ? 'page not saved' : 'page refused', true);      // as review/ocr.py does
        if (page !== 'failed') put(x.remove ? null : { choice: x.choice, reviewer: state.reviewer }, x.new_mark);
        if (page !== 'saved') return void tell('page not saved', true); OCR.no_text = shown(); drawn(pageButton); cvFollow(); return true;
      };
      const start = d => { state = { reviewer: 'Kim', decisions: {} }; Object.assign(run, { page: null, mark: '', words: null, open: null }, d); twInto({ saved: draft() }); OCR = { no_text: shown() }; page = words = 'saved'; up = true; after = between = null; did.length = 0; delete altTyped[it.id]; focused = null; last = ''; };
      const now = () => out.push([did.splice(0).join(', '), run.page && run.page.choice, run.words && (run.words.value || run.words.status), (state.decisions[it.id] || {}).status || null, altTyped[it.id] || null, last]);
      const kept = () => cvRun(AT, it, () => cvKeep(it, ntAll()[0])), cleared = () => cvRun(AT, it, () => cvClear(it)), where = () => out.push(focused, AT === 'page' ? ntSaid[1] || '' : cvFigSaid, AT === 'page' ? cvFigSaid : ntSaid[1] || '');
      const keep = async text => { if (text != null) altTyped[it.id] = text; await kept(); now(); }, clear = async () => { await cleared(); now(); };
      const both = () => ({ page: { choice: 'picture_only', reviewer: 'Kim' }, mark: 'm0', words: { status: 'changed', value: 'A red box', cover: true, cover_mark: 'm0' } });
"""
SAVE = """
      altSave = async change => {
        did.push('words'); change(); await null; if (words === 'failed') return false; const d = state.decisions[it.id]; run.words = d && d.status ? twCopy(d) : null;
        if (words === 'lost') return false; if (after) after(); return true;
      };
"""


def cover(tmp_path, at: str, steps: str) -> list:
    """What the steps leave: [the writes, the page's choice and the words the run has, the status and the typed words here, what is said]."""
    code = (
        part('const cvPictures = ', 'const NT_CARDS = ')
        + part('function wipeChoice(d)', 'function clearChoice')
        + 'const '
        + part('sgOwn = d => ', '      // decided by hand')
    )
    main = '(async () => { ' + steps + PRINT + '(JSON.stringify(out)); })();'
    where = f'const AT = {json.dumps(at)}; let altSave;'
    return json.loads(ran(tmp_path, where + RUN + code + SAVE + main)[-1])


@SURFACES
def test_the_page_is_decided_first_and_a_failed_step_keeps_the_words(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      start(); page = 'failed'; await keep('A red box');
      start(); words = 'failed'; await keep('A red box'); words = 'saved'; await keep();
      start(); await keep('A box'); start(); await keep(' '); start(); up = false; await keep('A red box'); start(); state.reviewer = ' '; await keep('A red box');""",
    )
    failed, half, again, plain, empty, closed, nobody = out
    # no alt text is chosen for a page that was not decided
    assert failed == ['page with the mark', None, None, None, 'A red box', 'page not saved']
    assert half[:5] == ['page with the mark, words', 'picture_only', None, None, 'A red box']
    assert 'its description could not be saved yet' in half[5]
    assert again == ['page with the mark, words', 'picture_only', 'A red box', 'changed', None, BOTH]
    assert plain[2:] == ['approved', 'approved', None, BOTH]
    assert empty[0] == '' and empty[5] == 'Enter a description first.'
    assert closed == ['', None, None, None, 'A red box', 'Nothing changed, because the app did not answer. Try again.']
    assert nobody[0] == '' and nobody[5] == 'name'


@SURFACES
def test_a_lost_answer_on_either_side_is_finished_by_the_next_press(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      start(); page = 'lost'; await keep('A red box'); page = 'saved'; await keep(); out.push(n);
      start(); words = 'lost'; await keep('A red box'); words = 'saved'; await keep();""",
    )
    assert out[0][:4] == ['page with the mark', 'picture_only', None, None]
    assert out[1] == ['page with the mark, words', 'picture_only', 'A red box', 'changed', None, BOTH]
    assert out[2] == 1  # recorded once
    assert out[3][3] is None and 'could not be saved yet' in out[3][5]
    assert out[4][1:] == ['picture_only', 'A red box', 'changed', None, BOTH]


@SURFACES
def test_success_is_said_only_after_both_records_were_read_again(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      start(); after = () => { up = false; }; await keep('A red box'); where(); out.push(state.decisions[it.id].cover_mark === run.mark);
      start(both()); after = () => { up = false; }; await clear(); where();""",
    )
    message = f'{at} message'
    assert out[0] == ['page with the mark, words', 'picture_only', 'A red box', 'changed', None, UNSURE]
    assert out[1:5] == [message, UNSURE, '', True]
    assert out[5] == ['page with the mark, words', None, None, None, 'A red box', UNSURE]
    assert out[6:] == [message, UNSURE, '']


LOST = "start(); after = () => { up = false; }; await kept(); after = null; const said = () => out.push([cvUnsure(), cvFigSaid, ntSaid[1] || '']);"


@SURFACES
def test_a_press_that_is_not_confirmed_stays_so_until_the_run_answers(tmp_path, at):
    out = cover(tmp_path, at, LOST + 'said(); await kept(); said(); up = true; await kept(); said();')
    assert out[0][0] is True and UNSURE in out[0]
    assert out[1][0] is True and 'Nothing changed, because the app did not answer. Try again.' in out[1]
    assert out[2] == [False, '', '']


@SURFACES
def test_a_choice_for_the_description_ends_the_warning_and_another_figures_does_not(tmp_path, at):
    choose = "altTake({ id: '%s', key: 'alt', page: %d }, {}, 'status', { querySelector: () => null }); said();"
    out = cover(tmp_path, at, LOST + choose % ('alt:7 0', 3) + choose % ('alt:9 0', 1))
    assert out[0][0] is True and UNSURE in out[0]
    assert out[1] == [False, '', '']
    out = cover(tmp_path, at, LOST + 'state.decisions[it.id] = {}; cvCardClear({ dataset: { id: it.id } }); said();')
    assert out[0] == [False, '', '']


@SURFACES
def test_a_choice_for_the_page_ends_the_warning_only_once_it_is_recorded(tmp_path, at):
    post = part('async function ntPost(', 'ocrBox.addEventListener')
    out = cover(
        tmp_path,
        at,
        LOST
        + """
      const ntForm = {}, ntPicked = new Set(), LANG_READY = true, nav = () => {}, renderOcr = () => {}, ocrKeep = f => f(), [OCR_TEXT, OCR_FIN, OCR_FLOW, OCR_FROM, OCR_SEEN, OCR_FIXED] = [{}, {}, {}, {}, {}, {}];
      let refuse = true; const fetch = async () => { if (refuse) return { ok: false, json: async () => ({ error: 'Not now.' }) }; put(repair); return { ok: true, json: async () => ({ ocr: { no_text: shown() } }) }; };
      """
        + post
        + """
      await ntPost([1], { choice: 'repair' }, 1, 'Listed.'); said(); refuse = false; await ntPost([1], { choice: 'repair' }, 1, 'Listed.'); said(); out.push(fig, last);""",
    )
    assert out[0][0] is True and out[0][2] == 'Not now.'
    assert out[1] == [False, '', '']
    assert 'PDF 1 is listed to add by hand.' in out[2] and 'not confirmed' not in out[2] and out[3] == 'Listed.'


@SURFACES
def test_another_windows_choice_stops_the_press(tmp_path, at):
    """The first press kept the page as a picture and could not save the words. Another window then asked for the page's text."""
    out = cover(
        tmp_path,
        at,
        """
      start(); words = 'failed'; await keep('A red box'); words = 'saved'; put(theirs); await keep();
      start(); after = () => put(theirs); await keep('A red box');
      start(); run.words = { status: 'changed', value: 'Theirs' }; await keep('A red box');
      start(); run.open = { open: [{ key: 'decision:alt:9 0' }] }; await keep('A red box');
      start(); after = () => { run.words = { status: 'rejected' }; }; await keep('A red box');
      start(); after = () => { put(theirs); run.words = { status: 'rejected' }; }; await keep('A red box');""",
    )
    assert out[1][:3] == ['', 'text', None] and out[1][4] == 'A red box'
    assert out[1][5].startswith('The choice for PDF 1 changed in another window')
    assert out[2][1:3] == ['text', 'A red box']
    assert (
        out[2][5]
        == 'The description of PDF 1 is approved, but the choice for the page changed in another window. Check it.'
    )
    assert out[3][:3] == ['', None, 'Theirs']
    assert out[4][0] == ''
    assert all(x[5].startswith('The description of PDF 1 changed in another window') for x in out[3:5])
    assert out[5][5] == 'PDF 1 is kept as a picture, but its description changed in another window. Check it.'
    assert out[6][5] == 'The choice for PDF 1 and its description both changed in another window. Check them.'


PAGE_CHANGED = (
    'The choice for PDF 1 changed in another window, so nothing changed here. Check the saved choices, then try again.'
)
WORDS_CHANGED = 'The description of PDF 1 changed in another window, so nothing changed here. Check the saved choices, then try again.'
SAME = "const same = { choice: 'picture_only', reviewer: 'Kim' }; const pair = () => out.push(!!run.words && run.words.cover_mark === run.mark, run.mark);"


@SURFACES
@pytest.mark.parametrize('who', ['Kim', 'Lee'])
def test_the_very_same_choice_from_another_window_is_never_taken_as_this_ones(tmp_path, at, who):
    """The same person can have the review open twice. A choice this window never showed needs a press of its own, whoever made it."""
    out = cover(
        tmp_path,
        at,
        SAME
        + f"""
      start(); put({{ ...same, reviewer: '{who}' }}); await keep('A red box'); out.push(ntAll()[0].mark === run.mark, run.words);
      await keep(); pair();""",
    )
    assert out[0] == ['', 'picture_only', None, None, 'A red box', PAGE_CHANGED]
    assert out[1:3] == [True, None]  # the saved choice is shown now, and nothing was written
    assert out[3] == ['page with the mark, words', 'picture_only', 'A red box', 'changed', None, BOTH]
    assert out[4] is True and (out[5] == 'm1') is (who == 'Kim')  # Lee's choice is replaced by Kim's own


@SURFACES
def test_a_lost_answer_is_finished_only_when_the_run_has_this_windows_own_save(tmp_path, at):
    """lost: the save arrived and its answer did not. failed: it never arrived, and another window then made the same choice."""
    out = cover(
        tmp_path,
        at,
        SAME
        + """
      start(); page = 'lost'; await keep('A red box'); page = 'saved'; const own = run.mark; await keep(); pair(); out.push(own === run.mark);
      start(); page = 'failed'; await keep('A red box'); page = 'saved'; put(same); await keep(); await keep(); pair();
      start(); page = 'lost'; await keep('A red box'); page = 'saved'; put(repair); put(same); await keep();
      start(); page = 'lost'; await keep('A red box'); up = false; await keep(); up = true; page = 'saved'; await keep(); pair();""",
    )
    assert out[1][5] == BOTH and out[2] is True and out[4] is True
    assert out[6] == ['', 'picture_only', None, None, 'A red box', PAGE_CHANGED]
    assert out[7][5] == BOTH and out[8] is True
    assert out[11][0] == '' and out[11][5] == PAGE_CHANGED  # chosen again since, in another window
    assert out[13][5] == 'Nothing changed, because the app did not answer. Try again.'
    assert out[14][5] == BOTH and out[15] is True  # a look that failed forgets nothing


@SURFACES
@pytest.mark.parametrize('answer', ['saved', 'lost'])
def test_a_same_choice_that_arrives_first_is_not_taken_over(tmp_path, at, answer):
    """The other window's save lands between this window's look at the run and its own save, which the run then refuses."""
    out = cover(
        tmp_path,
        at,
        SAME
        + f"""
      start(); page = '{answer}'; between = () => put(same); await keep('A red box'); between = null; page = 'saved'; await keep(); await keep(); pair();""",
    )
    assert out[0][:4] == ['page with the mark', 'picture_only', None, None]
    assert out[1] == ['', 'picture_only', None, None, 'A red box', PAGE_CHANGED]
    assert out[2][5] == BOTH and out[3:] == [True, 'm1']


@SURFACES
def test_the_same_words_from_another_window_need_a_press_too(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      start({ page: { choice: 'picture_only', reviewer: 'Kim' }, mark: 'm0' }); run.words = both().words; await keep('A red box'); await keep();
      start(both()); run.words = null; await clear(); start(both()); put(null); await clear(); await clear();""",
    )
    assert out[0][0] == '' and out[0][5] == WORDS_CHANGED
    assert out[1][5] == BOTH
    assert out[2][:2] == ['', 'picture_only'] and out[2][5] == WORDS_CHANGED
    assert out[3][0] == '' and out[3][5] == PAGE_CHANGED and out[4][5] == CLEARED


@SURFACES
def test_clear_says_so_only_when_both_are_cleared(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      start(both()); await clear(); out.push(state.decisions[it.id] || {});
      start(both()); words = 'failed'; await clear(); words = 'saved'; await clear();
      start(both()); page = 'lost'; await clear(); page = 'saved'; await clear();
      start(both()); put(theirs); await clear();
      start(both()); after = () => put(theirs); await clear();
      start(both()); after = () => { run.words = { status: 'rejected' }; }; await clear();""",
    )
    assert out[0] == ['page with the mark, words', None, None, None, 'A red box', CLEARED]
    assert out[1] == {}  # nothing is left of it, the marks of the pair neither
    assert out[2][1:4] == [None, 'A red box', 'changed'] and 'its description is still approved' in out[2][5]
    assert out[3] == ['words', None, None, None, 'A red box', CLEARED]
    assert out[4][5] == 'page not saved' and out[5] == ['words', None, None, None, 'A red box', CLEARED]
    assert out[6][:3] == ['', 'text', 'A red box']
    assert out[6][5].startswith('The choice for PDF 1 changed in another window')
    assert out[7][1:3] == ['text', None]
    assert (
        out[7][5]
        == 'The choice for the description was cleared, but the choice for PDF 1 changed in another window. Check it.'
    )
    assert out[8][5] == 'The choice for PDF 1 was cleared, but its description changed in another window. Check it.'


@SURFACES
@pytest.mark.parametrize(
    'since, stays, said',
    [
        ("put({ choice: 'repair', reviewer: 'Kim' })", 'repair', 'PDF 1 is still listed to add by hand.'),
        ("put({ choice: 'text', reviewer: 'Kim' })", 'text', 'The OCR text of PDF 1 is still restored.'),
        (
            "put(null); put({ choice: 'picture_only', reviewer: 'Kim' })",
            'picture_only',
            'PDF 1 is still kept as a picture.',
        ),
    ],
)
def test_a_page_decided_again_in_this_window_is_no_longer_the_pairs(tmp_path, at, since, stays, said):
    """d.cover alone can't prove it: the page has another mark by now, and its choice stays."""
    out = cover(
        tmp_path,
        at,
        f"""
      start(); await keep('A red box'); const was = state.decisions[it.id].cover_mark === run.mark;
      {since}; OCR.no_text = shown(); out.push(was, cvBoth(it, cvPage())); await clear();""",
    )
    assert out[1:3] == [True, False]
    assert out[3] == ['words', stays, None, None, 'A red box', 'The choice for the description was cleared. ' + said]


@SURFACES
def test_a_clear_that_could_not_be_saved_says_what_stays(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      start(both()); put(repair); OCR.no_text = shown(); words = 'failed'; await clear();""",
    )
    assert out[0][:4] == ['words', 'repair', 'A red box', 'changed']
    assert out[0][5].startswith('Nothing was cleared: its description is still approved')


@SURFACES
def test_the_answer_is_shown_where_the_press_was_made(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      start(); page = 'failed'; await kept(); where(); page = 'saved'; await kept(); where(); await cleared(); where();""",
    )
    assert out[:3] == [f'{at} message', 'page not saved', '']
    assert out[3:6] == out[6:] == [f'{at} card', '', '']  # an earlier message goes with the next press


@SURFACES
def test_one_press_at_a_time_and_finish_waits(tmp_path, at):
    out = cover(
        tmp_path,
        at,
        """
      const off = () => [finBtn, pageButton, figureButton, bulkButton].map(x => x.disabled);
      start(); let steps = 0, open = 0; const one = kept(), art = { dataset: { id: it.id } }; await kept(); await cleared(); cvCardClear(art); out.push(did.splice(0), off());
      for (let going = true; going; steps++) { one.then(() => { going = false; }); if (cvBusy && off().includes(false)) open++; await null; }      // looked at after every step, also when a card was drawn again
      now(); out.push(off(), cvBusy, open, steps > 5);
      finishing = true; await cleared(); finishing = false; finished = true; await cleared(); finished = false; now();
      await cvRun(AT, it, async () => { throw new Error('x'); }).catch(() => {}); out.push(cvBusy, off());""",
    )
    assert out[0] == [] and out[1] == [True] * 4  # the presses during the first one wrote nothing
    assert out[2][:3] == ['page with the mark, words', 'picture_only', 'approved']
    assert out[3:7] == [[False] * 4, False, 0, True]
    assert out[7][:3] == ['', 'picture_only', 'approved']  # "Finish review" is under way, or done
    assert out[8:] == [False, [False] * 4]


def test_the_other_ways_to_change_the_description_ask_too():
    text = source()
    for start, guard in (
        ("finBtn.addEventListener('click'", 'if (finishing || cvBusy) return;'),
        (
            "ocrBox.addEventListener('click', e => {\n  const b = e.target.closest('button[data-nt]')",
            'if (finished || cvBusy) return;',
        ),
        ("clrBar.addEventListener('click'", 'if (!b || cvBusy) return;'),
        ("document.getElementById('two-windows').addEventListener('click'", 'if (!b || finished || cvBusy) return;'),
        ("const b = e.target.closest('button[data-ao]')", 'if (finished || cvBusy) return;'),
    ):
        at = text.index(start)
        assert guard in text[at : at + 1200], start


# ------------------------------------------------------------------ the figure's own buttons decide the description alone
def test_the_figures_own_choices_never_write_the_pages(tmp_path):
    code = part('async function ntPost(', 'ocrBox.addEventListener')
    assert "fetch('/no-text', { method: 'POST'" in code
    assert source().count("fetch('/no-text', { method: 'POST'") == 1  # one place writes the page's choice
    for start, end in (
        ('function onEdit(e)', "onCards('change', onEdit)"),
        ('function clearChoice(art)', '// the reading-order panel follows'),
        ('function keepText(art)', '\n}\n'),
        ('function clrGo()', "document.getElementById('clearPick')"),
        ('async function sgPress(', 'async function sgLoad'),
        ('function altTake(', '\n}\n'),
    ):
        assert not re.search(r'ntPost|cvKeep|cvClear|cvRun|no-text', part(start, end)), start
    out = cover(
        tmp_path,
        'figure',
        """
      const art = { dataset: { id: it.id } };
      start({ page: { choice: 'picture_only', reviewer: 'Kim' }, mark: 'm0', words: { status: 'changed', value: 'Mine' } }); cvCardClear(art); now(); out.push(run.mark);
      start({ words: { status: 'approved' } }); cvCardClear(art); now();""",
    )
    assert out[0][0] == out[2][0] == 'ordinary clear' and out[0][1] == 'picture_only' and out[1] == 'm0'
    assert out[0][4] == 'Mine' and out[2][4] is None  # the reviewer's words stay in the field


def test_clearing_many_and_its_undo_leave_the_page_alone(tmp_path, monkeypatch):
    p = page(1, sheet=False, flags=['It is the first page of the PDF'], **kept())
    out = drawn(
        tmp_path,
        monkeypatch,
        items=picture(),
        addable={},
        ocr=ocr(p),
        say=f"""(() => {{
      const id = 'alt:9 0', out = [], was = document.querySelectorAll, asked = [], shown = [{{ dataset: {{ clr: id }}, getClientRects: () => [1] }}]; fetch = path => {{ asked.push(path); return new Promise(() => {{}}); }};
      state.decisions[id] = {json.dumps(PAIR)}; clrPicked.set(id, clrIs(id)); els.clrSaid = {{ focus() {{}} }};
      document.querySelectorAll = q => q === 'input[data-clr]:checked' ? shown : was.call(document, q); clrGo(); document.querySelectorAll = was;
      const at = () => out.push(twCopy(state.decisions[id]), cvBoth(items[0], cvPage()), cvPage().decision.choice); at(); clrUndo(); at();
      cvPage().mark = 'm2'; out.push(cvBoth(items[0], cvPage()), asked.filter(x => x === '/no-text')); return out; }})()""",
    )
    assert out[:3] == [{}, False, 'picture_only']
    assert out[3:6] == [
        PAIR,
        True,
        'picture_only',
    ]  # back with its mark, so it is a pair while the page has that choice
    assert out[6:] == [False, []]


# ------------------------------------------------------------------ typed words
def test_the_ordinary_buttons_take_the_words_typed_beside_them(tmp_path):
    out = cover(
        tmp_path,
        'figure',
        """
      const box = { value: '' }, art = { querySelector: () => box }, take = (act, d, t) => { altTyped[it.id] = t; box.value = 'A box'; altTake(it, d, act, art); out.push([d.value ?? null, box.value, it.id in altTyped]); };
      start(); take('status', {}, 'A red box'); take('status', { value: 'Older' }, 'A red box'); take('value', { value: 'Newer' }, 'A red box'); take('status', {}, ' ');""",
    )
    assert out[0] == out[1] == ['A red box', 'A red box', False]
    assert out[2] == ['Newer', 'A box', False]  # typed in "New Value" itself since
    assert out[3] == [None, 'A box', False]


def test_words_typed_while_a_pair_stands_are_not_replaced_by_a_clear(tmp_path):
    out = cover(
        tmp_path,
        'page',
        """
      start(both()); altTyped[it.id] = 'A blue box'; await clear();
      start(); altTyped[it.id] = 'A red box'; after = () => { altTyped[it.id] = 'A blue box'; }; await kept(); now();""",
    )
    assert out[0][4] == 'A blue box'
    assert out[1][2:5] == ['A red box', 'changed', 'A blue box']


def test_words_that_no_choice_uses_stay_in_sight(tmp_path):
    out = cover(
        tmp_path,
        'figure',
        """
      const says = () => (cvFigDraw(), fig.includes('Typed for this description and not used') ? fig.match(/not used: (.*?)<\\/p>/)[1] : null);
      start(); altTyped[it.id] = 'A red box'; out.push(says(), fig.includes('[field: A red box]'));
      put(repair); OCR.no_text = shown(); out.push(says());                                              // the page is to be repaired: the field is not offered
      start({ words: { status: 'changed', value: 'Theirs' } }); altTyped[it.id] = 'A red box'; out.push(says());      // decided in another window meanwhile
      start({ words: { status: 'approved', value: 'A red box' } }); out.push(says());""",
    )
    assert out[:2] == [None, True]
    assert out[2] == out[4] == '“A red box”. To use it, select "Change".'
    assert out[3] == '“A red box”.'


def test_both_fields_show_the_same_words(tmp_path):
    code = part(
        "document.addEventListener('input', e => {\n  const id = e.target.dataset", "addEventListener('beforeunload'"
    )
    said = ran(
        tmp_path,
        """
      let go; const altTyped = {}, byId = { a: {} }, cvText = () => 'A box', altCount = v => String(v.length), altNote = v => 'note ' + v;
      const field = id => { const note = { at: {}, setAttribute(k, v) { this.at[k] = v; } }, count = {}; return { dataset: { altField: id }, value: 'A box', note, count, parentElement: { querySelector: q => q === '.alt-note' ? note : count } }; };
      const one = field('a'), two = field('a'), other = field('ao:a'), document = { addEventListener: (_k, f) => { go = f; }, querySelectorAll: () => [one, two, other] };
"""
        + code
        + 'const out = [], at = () => out.push([one.value, two.value, two.count.textContent, two.note.innerHTML, other.value, { ...altTyped }]);'
        + "one.value = 'A red box'; go({ target: one }); at(); out.push([one.note.at['aria-live'], two.note.at['aria-live']]);"
        + "two.value = 'A box'; go({ target: two }); at();"
        + PRINT
        + '(JSON.stringify(out));',
    )
    first, live, back = json.loads(said[-1])
    assert first == ['A red box', 'A red box', '9', 'note A red box', 'A box', {'a': 'A red box'}]
    assert live == ['polite', 'off']  # a long text is said once
    assert back[0] == 'A box' and back[5] == {}  # nothing is left to choose, so leaving the page asks nothing


def test_the_marks_of_a_pair_are_no_difference_between_two_windows(tmp_path, monkeypatch):
    out = drawn(
        tmp_path,
        monkeypatch,
        items=picture(),
        addable={},
        say="""(() => { const d = { status: 'approved' }, a = { ...d, cover: true, cover_mark: 'm1' }, b = { ...d, cover: true, cover_mark: 'm2' };
        const own = { ...a, carried: true }; sgOwn(own); return [twText(a) === twText(b), twText(a) === twText(d), own]; })()""",
    )
    assert out == [True, True, {'status': 'approved'}]
