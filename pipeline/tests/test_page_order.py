"""The review page's sections: the same order on the left and on the right, what holds no choice last, and "N of M"
beside every section with a choice (#227). The page's own functions run through node or macOS's jsc."""
import os, re, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_review_views import PAGE, cut, run_js

GROUPS = {1: 'H1 and title', 3: 'Heading-level changes', 5: 'Reading order', 6: 'Pages the AI asked about', 7: 'Notes about the whole book', 8: 'Misread OCR words'}
FULL = """
  DATA = { groups: %s, symbols: [{}], languages: { total: 3 }, hand_edit: {}, to_check: [{ slug: 'small', title: 'small text', lines: [1, 2] }], not_offered: {}, ocr_check: [] };
  ADDABLE = { scan_table: [{ id: 't1' }], text_page: [{ id: 'p1' }, { id: 'p2' }] }; OCR = { current: null }; HAW = {}; hand = true;
  FT = [1]; RULEH = [{ id: 'r1' }]; HG = [{ id: 'g1' }]; HIDDENL = [1, 2]; pns = [1];
""" % {k: v for k, v in GROUPS.items()}
BARE = """
  DATA = { groups: %s, to_check: [], ocr_check: [1, 2], not_offered: { tables: [1], text_pages: [1, 2, 3] } };
  ADDABLE = {}; OCR = null; HAW = null; hand = false; FT = []; RULEH = []; HG = []; HIDDENL = []; pns = [];
""" % {k: v for k, v in GROUPS.items()}
STUBS = """
const P = typeof print === 'function' ? print : console.log, esc = String, tc = String, fmtN = String, view = 'priority', isFilter = () => false, OCR_ONLY = false, RO_GROUP = 5;
let DATA, ADDABLE, OCR, HAW, hand, FT, RULEH, HG, HIDDENL, pns, hgState = 'none', html = '', moved = [];
const state = { decisions: { h1: { status: 'approved' }, q1: { status: 'seen' } } }, handDone = () => false, added = () => null, verdictName = () => 'Not Reviewed', fixOf = () => null, ocrCardPages = () => [];
const items = [['h1', 1, 'heading'], ['h2', 1, 'heading'], ['l1', 3, 'heading'], ['o1', 8, 'OCR words'], ['q1', 6, 'deferral'], ['q2', 6, 'deferral'], ['n1', 7, 'deferral'], ['f1', null, 'heading']].map(([id, priority, kind]) => ({ id, priority, kind, page: 4 }));
const countOf = ts => '0 of ' + ts.length, ftCount = () => '0 of 9', ftAt = { f1: {} },hlLeft = () => 1, pnLeft = () => 1, pnShown = () => pns, cardAdds = () => hand ? [1] : [], symPlaces = () => [1], symAll = () => [1, 2];
const langSectionShown = () => hand, langNavCount = () => '1 of 3', handSections = () => hand ? [{ id: 'hand', title: 'Edited by Hand', hand: true }, { id: 'earlier', title: 'Earlier Review', earlier: true, count: 4 }] : [];
const document = { getElementById: id => id === 'navList' ? { set innerHTML(v) { html = v; } } : { id, before(x) { moved.push(x.id); } } };
"""

def nav(book, folder):
    a = PAGE.index('const FINDINGS = '); made = PAGE[a:PAGE.index('\n\n', a)]
    code = STUBS + book + 'const SCANT = ADDABLE.scan_table || [], TEXTP = ADDABLE.text_page || [];\n' + made + '\n' + cut('const navCount = ', ';\n') + cut('const navDone = ', ';\n') + cut('function nav() {') + 'nav(); P(JSON.stringify([html, moved]));'
    return run_js(code, folder)

def right():
    """The ids of the right side in the order of the page; the two boxes of cards are written out as render() fills them."""
    col = PAGE[PAGE.index('<section id="this-session"'):PAGE.index('</main>', PAGE.index('<section id="this-session"'))]
    boxes = {'cards': ['hand', 'added', 'grp-1', 'grp-3', 'grp-5', 'grp-8'], 'cardsEnd': ['grp-6', 'grp-7', 'earlier']}
    return [x for i in re.findall(r'<(?:section|div) id="([\w-]+)"', col) for x in boxes.get(i, [i])]

def links(html): return [x for x in re.findall(r'href="#([\w-]+)"', html) if not x.startswith(('kind-', 'card-'))]

def test_the_left_list_and_the_page_have_the_same_order(tmp_path):
    html, moved = nav(FULL, tmp_path)
    left = ['to-check' if x.startswith('check-') else x for x in links(html)]
    assert left == [x for x in right() if x in left] and moved == [] and len(left) == 21, left
    assert left[:3] == ['ocr-text', 'scan-tables', 'text-pages'], 'scanned pages stand right after the OCR text'
    assert left[-4:] == ['grp-6', 'grp-7', 'earlier', 'to-check']
    heads = re.findall(r'<h2>(.*?)</h2>', html)
    assert heads[-5:] == ['All Decisions', 'Notes from the AI', 'Earlier Review', 'Marked for a Person', 'Page Index']

def test_a_section_that_holds_findings_only_stands_with_the_last_ones(tmp_path):
    html, moved = nav(BARE, tmp_path)
    assert moved == ['ocr-text', 'scan-tables', 'text-pages'], 'each is moved right before "Marked for a Person"'
    assert links(html)[-5:] == ['grp-6', 'grp-7', 'ocr-text', 'scan-tables', 'text-pages']
    assert html.count('<h2>Scanned Pages</h2>') == 1 and '<span>To Check</span><span>2</span>' in html

def test_every_section_with_a_choice_shows_how_many_are_decided(tmp_path):
    html, _ = nav(FULL, tmp_path)
    counts = {h: re.sub('<[^>]+>', '', n) for h, n in re.findall(r'href="#([\w-]+)"[^>]*><span>[^<]*</span>(<span[^>]*>[^<]*</span>)', html)}
    for h in ('scan-tables', 'text-pages', 'grp-1', 'grp-3', 'grp-8', 'symbols', 'flat-groups', 'rule-heads', 'head-groups', 'hidden-lines', 'page-numbers', 'languages', 'grp-6', 'grp-7', 'kind-heading'):
        assert re.fullmatch(r'\d+ of \d+', counts[h]), (h, counts[h])
    assert (counts['grp-1'], counts['grp-6'], counts['kind-heading'], counts['kind-deferral']) == ('1 of 2', '1 of 2', '1 of 3', '1 of 3')
    assert "querySelectorAll('#navList [data-done]')" in cut('function progress() {'), 'the counts follow each choice'

def test_the_cards_at_the_end_are_the_notes_and_the_earlier_review(tmp_path):
    code = 'const P = typeof print === "function" ? print : console.log;' + cut('const noChange = ', ';\n') + """
      const s = (items, more) => noChange({ items: items.map(priority => ({ priority })), ...more });
      P(JSON.stringify([s([6]), s([7, 7]), s([], { earlier: true }), s([1]), s([6, 1]), s([]), s([6], { adds: true }), s([6], { hand: true })]));"""
    assert run_js(code, tmp_path) == [True, True, True, False, False, False, False, False]

def test_pages_that_look_like_text_stand_twelve_at_a_time_and_a_jump_turns_the_list(tmp_path):
    code = """const P = typeof print === 'function' ? print : console.log, OCR_ONLY = false, TEXTP = Array.from({ length: 30 }, (_, i) => ({ id: 'add:text_page:' + i })); let drawn = 0;
      const renderTextPages = () => { drawn++; };""" + cut('const TP_ROWS = ', ';\n') + 'let tpPage = 1;\n' + cut('const tpShown = ', ';\n') + cut('const tpPager = ', ';\n') + cut('function tpTurnTo(card) {') + cut('function pageButtons(p, pages, attr) {') + """
      const first = tpShown().length, pager = tpPager(); tpTurnTo('card-add:text_page:29'); const last = [tpPage, tpShown().length, drawn]; tpTurnTo('card-add:text_page:25'); tpTurnTo('card-heading:1');
      P(JSON.stringify([first, (pager.match(/data-tp="page"/g) || []).length, last, tpPage, drawn]));"""
    assert run_js(code, tmp_path) == [12, 3, [3, 6, 1], 3, 1]
    assert 'const turnTo = id => { tpTurnTo(id); ftTurnTo(id); };' in PAGE and 'turnTo(id);' in cut('function goCard(id) {')
    a = PAGE.index("const id = a.getAttribute('href').slice(1); turnTo(id);"); assert a < PAGE.index('goTo(t);', a), 'a link of the left list turns the list too'

def test_the_section_titles_are_one_size_and_larger_than_the_cards_headings():
    css = PAGE[:PAGE.index('</style>')]
    rule = re.search(r'^section > h2, #ftBody > h2, #hgBody > h2 \{ font-size: (\d+)px', css, re.M)
    assert rule and int(rule.group(1)) >= 20
    assert not re.search(r'#[\w-]+ > h2 \{[^}]*font-size', css.replace(rule.group(0), '')), 'no section has a title of its own size'
    assert all(int(n) <= 16 for n in re.findall(r'h3[^{}]*\{[^}]*font-size: (\d+)px', css))
