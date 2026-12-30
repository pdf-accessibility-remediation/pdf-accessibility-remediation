"""The review page's sections: the same order on the left and on the right, what holds no choice last, and "N of M"
beside every section with a choice (#227). The page's own functions run through node or macOS's jsc."""

import os, re, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_review_views import PAGE, cut, run_js

GROUPS = {
    1: 'H1 and title',
    3: 'Heading-level changes',
    5: 'Reading order',
    6: 'Page-Specific Notes',
    7: 'Book-Wide Notes',
    8: 'Misread OCR words',
}
FULL = """
  DATA = { groups: %s, symbols: [{}], languages: { total: 3 }, hand_edit: {}, not_offered: {}, made_text: [{ id: 'x1' }, { id: 'x2' }, { id: 'x3' }] };
  ADDABLE = { scan_table: [{ id: 't1' }], text_page: [{ id: 'p1' }, { id: 'p2' }], move_text: [{ id: 'm1' }], label_join: [{ id: 'j1' }, { id: 'j2' }] };
  OCR = { current: null, no_text: { pages: [{ page: 1 }, { page: 2, decision: { choice: 'none' } }] } }; HAW = {}; hand = true;
  FT = [1]; RULEH = [{ id: 'r1' }]; HG = [{ id: 'g1' }]; HIDDENL = [1, 2]; pns = [1]; SG = { groups: [{}] };
""" % {k: v for k, v in GROUPS.items()}
BARE = """
  DATA = { groups: %s, not_offered: { tables: [1], text_pages: [1, 2, 3] } };
  ADDABLE = {}; OCR = null; HAW = null; hand = false; FT = []; RULEH = []; HG = []; HIDDENL = []; pns = []; SG = { groups: [] };
""" % {k: v for k, v in GROUPS.items()}
STUBS = """
const P = typeof print === 'function' ? print : console.log, esc = String, tc = String, fmtN = String, view = 'priority', isFilter = () => false, OCR_ONLY = false, RO_GROUP = 5;
let DATA, ADDABLE, OCR, HAW, hand, FT, RULEH, HG, HIDDENL, pns, hgState = 'none', html = '', moved = [];
const state = { decisions: { h1: { status: 'approved' }, q1: { status: 'seen' } } }, handDone = () => false, added = () => null, verdictName = () => 'Not Reviewed', fixOf = () => null, ocrCardPages = () => [];
const items = [['h1', 1, 'heading'], ['h2', 1, 'heading'], ['l1', 3, 'heading'], ['o1', 8, 'OCR words'], ['q1', 6, 'deferral'], ['q2', 6, 'deferral'], ['n1', 7, 'deferral'], ['f1', null, 'heading'], ['a1', 1, 'heading']].map(([id, priority, kind]) => ({ id, priority, kind, page: 4 }));
const countOf = ts => navOf(0, ts.length), ftCount = () => navOf(0, 9), ftAt = { f1: {} }, roShown = () => hand, rlAll = () => HIDDENL.length, rlDone = () => HIDDENL.length - 1, pnLeft = () => 1, pnShown = () => pns, cardAdds = () => hand ? [1] : [], symPlaces = () => [1], symAll = () => [1, 2];
const langSectionShown = () => hand, langNavCount = () => navOf(1, 3), handSections = () => hand ? [{ id: 'hand', title: 'Edited by Hand', hand: true }, { id: 'earlier', title: 'Record: Earlier Review', earlier: true, count: 4 }] : [];
const autoNow = () => new Set(hand ? ['a1'] : []), navNow = '', navMark = () => {}, sgNav = () => navOf(1, 6); let SG;
const document = { getElementById: id => id === 'navList' ? { set innerHTML(v) { html = v; } } : { id, before(x) { moved.push(x.id); } } };
"""


def nav(book, folder):
    code = (
        STUBS
        + book
        + 'const SCANT = ADDABLE.scan_table || [], TEXTP = ADDABLE.text_page || [];\n'
        + cut('const LATE = ', ';\n')
        + cut('const LABELJ = ', ';\n')
        + cut('const MADET = ', '; ')
        + cut('const ntAll = ', ';\n')
        + cut('const navOf = ', ';\n')
        + cut('const navCount = ', ';\n')
        + cut('const navDone = ', ';\n')
        + cut('function nav() {')
        + 'nav(); P(JSON.stringify([html, moved]));'
    )
    return run_js(code, folder)


def right():
    """The ids of the right side in the order of the page; the two boxes of cards, and the OCR section, are written out as their code fills them."""
    col = PAGE[
        PAGE.index('<section id="this-session"') : PAGE.index('</main>', PAGE.index('<section id="this-session"'))
    ]
    boxes = {
        'ocr-text': ['ocr-text', 'no-text'],
        'cards': ['hand', 'added', 'grp-1', 'grp-3', 'grp-5', 'grp-8'],
        'cardsEnd': ['grp-6', 'grp-7', 'earlier'],
    }
    return [x for i in re.findall(r'<(?:section|div) id="([\w-]+)"', col) for x in boxes.get(i, [i])]


def links(html):
    return [x for x in re.findall(r'href="#([\w-]+)"', html) if not x.startswith(('kind-', 'card-'))]


def test_the_left_list_and_the_page_have_the_same_order(tmp_path):
    html, moved = nav(FULL, tmp_path)
    left = links(html)
    assert left == [x for x in right() if x in left] and moved == [] and len(left) == 26, left
    assert left[:4] == ['ocr-text', 'no-text', 'scan-tables', 'text-pages'], (
        'scanned pages stand right after the OCR text'
    )
    assert left[left.index('suggested') + 1] == 'hand', 'the groups stand above every card'
    assert '<span>Chapter Labels and Their Titles</span><span>2</span>' in html, 'nothing to decide, so no "0 of 2"'
    assert '<span>Headings Made Ordinary Text</span><span>3</span>' in html, 'nor here'
    assert left[-4:] == ['grp-6', 'grp-7', 'earlier', 'auto-applied']
    heads = re.findall(r'<h2>(.*?)</h2>', html)
    assert heads[-4:] == ['All Decisions', 'Notes from the AI', 'Records', 'Page Index']


def test_what_offers_no_choice_isnt_in_the_list_or_on_the_page(tmp_path):
    """#227 (332): tables and pages that can't be built here, what the audit marked and a reading order without a finding stand in the report only."""
    html, _ = nav(BARE, tmp_path)
    assert links(html) == ['grp-1', 'grp-3', 'grp-8', 'grp-6', 'grp-7'] and 'Scanned Pages' not in html
    assert not any(
        x in PAGE
        for x in (
            'Marked for a Person',
            'id="to-check"',
            'DATA.to_check',
            'DATA.ocr_check',
            "Can't Be Built Here",
            'Words Not Tagged',
        )
    )


def test_every_section_with_a_choice_shows_how_many_are_decided(tmp_path):
    html, _ = nav(FULL, tmp_path)
    entries = dict(re.findall(r'href="#([\w-]+)"[^>]*><span>[^<]*</span>(.*?)</a>', html))
    seen = {h: re.sub('<[^>]+>', '', re.sub(r'<span class="vh">.*?</span>', '', n)) for h, n in entries.items()}
    heard = {
        h: re.sub('<[^>]+>', '', re.sub(r'<span aria-hidden="true">.*?</span>', '', n)) for h, n in entries.items()
    }
    for h in (
        'no-text',
        'late-text',
        'scan-tables',
        'text-pages',
        'suggested',
        'grp-1',
        'grp-3',
        'grp-8',
        'symbols',
        'flat-groups',
        'rule-heads',
        'head-groups',
        'hidden-lines',
        'page-numbers',
        'languages',
        'grp-6',
        'grp-7',
        'kind-heading',
    ):
        assert re.fullmatch(r'\d+/\d+', seen[h]) and heard[h] == seen[h].replace('/', ' of '), (h, seen[h], heard[h])
    assert (seen['grp-1'], seen['grp-6'], seen['kind-heading'], seen['kind-deferral'], seen['no-text']) == (
        '1/2',
        '1/2',
        '1/3',
        '1/3',
        '1/2',
    )
    assert " of ' +" not in cut('function nav() {'), 'one function makes every count of the list'
    assert "querySelectorAll('#navList [data-done]')" in cut('function progress() {'), 'the counts follow each choice'


def test_a_section_with_every_item_decided_has_a_check_mark(tmp_path):
    """#227 (340): green, for the eye only. A screen reader hears the count, which says the same."""
    code = (
        "const P = typeof print === 'function' ? print : console.log, fmtN = String;\n"
        + cut('const navOf = ', ';\n')
        + 'P(JSON.stringify([navOf(3, 3), navOf(2, 3), navOf(0, 3), navOf(0, 0)]));'
    )
    full, some, none, nothing = run_js(code, tmp_path)
    heard = [
        re.sub('<[^>]+>', '', re.sub(r'<span aria-hidden="true">.*</span>(?=<span class="vh">)', '', x))
        for x in (full, some, none)
    ]
    assert [('nav-ok' in x, '✓' in x) for x in (full, some, none)] == [
        (True, True),
        (False, False),
        (False, False),
    ] and nothing == ''
    assert heard == ['3 of 3', '2 of 3', '0 of 3'] and 'nav a > span:has(.nav-ok) { color: var(--ok); }' in PAGE


def test_the_row_of_the_section_in_sight_is_marked(tmp_path):
    """#227 (340): while the page scrolls, and at once when a row is pressed. A filled row: no bar beside it."""
    code = (
        """const P = typeof print === 'function' ? print : console.log, innerHeight = 800, tops = { 'ocr-text': 10, 'grp-1': 500, 'grp-6': 900, away: null };
      let scrollY = 0, tall = 3000, at = 0;
      const rows = ['#ocr-text', '#grp-1', '#away', '#grp-6', '#card-x'].map(h => ({ h, on: null, getAttribute: () => h, setAttribute(k, v) { this.on = k + '=' + v; }, removeAttribute() { this.on = null; } }));
      const document = { querySelectorAll: () => rows, documentElement: { get scrollHeight() { return tall; }, style: { getPropertyValue: () => '60px' } }, getElementById: id => id in tops ? { getClientRects: () => tops[id] == null ? [] : [1], getBoundingClientRect: () => ({ top: tops[id] - scrollY }) } : {} };
      """
        + cut("let navNow = ''", ';')
        + ';\n'
        + cut('function navMark(id) {')
        + '\n'
        + cut('function navPlace() {')
        + """
      const marked = () => rows.filter(r => r.on).map(r => r.h + ' ' + r.on).join(), went = y => { scrollY = y; navPlace(); return marked(); }, out = [went(0), went(450), went(850)];
      navMark('card-x'); navHeld = scrollY; out.push(went(860), went(0)); tall = 1300; out.push(went(500)); P(JSON.stringify(out));"""
    )
    first, second, third, last = ('#%s aria-current=location' % x for x in ('ocr-text', 'grp-1', 'grp-6', 'card-x'))
    assert run_js(code, tmp_path) == [first, second, third, last, first, third], (
        'the last section is marked at the end of the page, though its heading cannot reach the top'
    )
    css = re.search(r'nav a\[aria-current\] \{([^}]*)\}', PAGE).group(1)
    assert (
        'background: var(--tint)' in css and 'color: var(--ink)' in css and 'border' not in css and 'shadow' not in css
    )
    assert 'navMark(id); navHeld = scrollY;' in PAGE and "window.addEventListener('scroll'" in PAGE
    moves = [
        w
        for f in ('function navMark(id) {', 'function navPlace() {')
        for w in ('scrollTop', 'scrollIntoView', 'scrollBy', 'scrollTo(')
        if w in cut(f)
    ]
    assert not moves, 'the mark follows the page, and the list keeps its own scroll position'


def test_the_rows_text_is_darker_in_the_light_colours():
    """#227 (343): outside the copy of palette.css. Light by default; both ways to the dark colours set the lighter share."""
    share = lambda sel: re.search(
        re.escape(sel) + r' \{[^}]*--soft: color-mix\(in srgb, var\(--ink\) (\d+)%',
        PAGE[PAGE.index("/* this page's own names") :],
    ).group(1)
    assert [share(x) for x in ('\n:root', ':root:not([data-theme="light"])', ':root[data-theme="dark"]')] == [
        '90',
        '74',
        '74',
    ] and PAGE.count('--soft:') == 3


def test_the_side_list_is_flat():
    assert re.search(r'\nnav a \{ display: flex; align-items: baseline;', PAGE), (
        'the count stands beside the first line of a name that wraps'
    )
    css = re.search(r'\nnav h2 \{([^}]*)\}', PAGE).group(1)
    assert (
        'font-weight: 700' in css
        and 'letter-spacing: 0' in css
        and 'border-top: 0' in css
        and 'uppercase' not in css
        and 'nav h2:first-child { margin-top: 0; }' in PAGE
    )


def test_a_page_to_check_before_approving_is_a_link_where_the_line_names_it(tmp_path):
    """#227 (332): the pages stood twice, once in the line and once as links after it."""
    code = (
        """const P = typeof print === 'function' ? print : console.log, esc = String, plural = (n, a, b) => n + ' ' + b, upper = String, OCR = { pages: [{ page: 30 }, { page: 9 }] };
      """
        + cut('function checkList(rows, title) {')
        + """
      P(JSON.stringify(checkList([{ title: 'Sideways', intro: 'i', lines: [['Sideways: PDF 29, 30, 31–33 (printed 9, 30)', [29, 30, 31, 32, 33]], ['Not named here', [9]]] }], 'Check')));"""
    )
    lines = re.findall('<li>(.*?)</li>', run_js(code, tmp_path))
    said = [re.sub('<[^>]+>', '', x) for x in lines]
    assert said == ['Sideways: PDF 29, 30, 31–33 (printed 9, 30)', 'Not named here. Show: PDF 9'] and [
        x.count('<a ') for x in lines
    ] == [1, 1]
    assert 'href="#ocr-page-30" class="ocr-jump" aria-label="PDF 30">30</a>' in lines[0]


def test_the_cards_at_the_end_are_the_notes_and_the_earlier_review(tmp_path):
    code = (
        'const P = typeof print === "function" ? print : console.log;'
        + cut('const noChange = ', ';\n')
        + """
      const s = (items, more) => noChange({ items: items.map(priority => ({ priority })), ...more });
      P(JSON.stringify([s([6]), s([7, 7]), s([], { earlier: true }), s([1]), s([6, 1]), s([]), s([6], { adds: true }), s([6], { hand: true })]));"""
    )
    assert run_js(code, tmp_path) == [True, True, True, False, False, False, False, False]


def test_pages_that_look_like_text_stand_twelve_at_a_time_and_a_jump_turns_the_list(tmp_path):
    code = (
        """const P = typeof print === 'function' ? print : console.log, OCR_ONLY = false, TEXTP = Array.from({ length: 30 }, (_, i) => ({ id: 'add:text_page:' + i })); let drawn = 0;
      const renderTextPages = () => { drawn++; };"""
        + cut('const TP_ROWS = ', ';\n')
        + 'let tpPage = 1;\n'
        + cut('const tpShown = ', ';\n')
        + cut('const tpPager = ', ';\n')
        + cut('function tpTurnTo(card) {')
        + cut('function pageButtons(p, pages, attr) {')
        + """
      const first = tpShown().length, pager = tpPager(); tpTurnTo('card-add:text_page:29'); const last = [tpPage, tpShown().length, drawn]; tpTurnTo('card-add:text_page:25'); tpTurnTo('card-heading:1');
      P(JSON.stringify([first, (pager.match(/data-tp="page"/g) || []).length, last, tpPage, drawn]));"""
    )
    assert run_js(code, tmp_path) == [12, 3, [3, 6, 1], 3, 1]
    assert (
        'const turnTo = id => { tpTurnTo(id); ftTurnTo(id); ljTurnTo(id); mtTurnTo(id); };' in PAGE
        and 'turnTo(id);' in cut('function goCard(id) {')
    )
    a = PAGE.index("const id = a.getAttribute('href').slice(1); turnTo(id);")
    assert a < PAGE.index('goTo(t);', a), 'a link of the left list turns the list too'


def test_the_section_titles_are_one_size_and_larger_than_the_cards_headings():
    css = PAGE[: PAGE.index('</style>')]
    rule = re.search(r'^section > h2, #ftBody > h2, #hgBody > h2 \{ font-size: (\d+)px', css, re.M)
    assert rule and int(rule.group(1)) >= 20
    assert not re.search(r'#[\w-]+ > h2 \{[^}]*font-size', css.replace(rule.group(0), '')), (
        'no section has a title of its own size'
    )
    assert all(int(n) <= 16 for n in re.findall(r'h3[^{}]*\{[^}]*font-size: (\d+)px', css))
