"""test_review_views.py: the review page's "Show" views by choice (#58). The page's own views block (between
"// ---- views" and "// ---- end of views" in review/page.html) runs through node or macOS's jsc, as test_dates.py does;
the header, the stored view and the wording are pinned in the page's source.

    python -m pytest tests/test_review_views.py -q
"""

import os, re, json, subprocess
from html.parser import HTMLParser
import pytest
from test_dates import js_runner, js_file_cmd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8').read()
FILTERS = ['left', 'changed', 'rejected', 'approved', 'added', 'fixing', 'earlier']


def views_js(cases, folder):
    """Each case {c, ids, adds} → {view: the ids it lists, in order}, plus the counts, from the page's own block."""
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    a = PAGE.index('// ---- views (#58)')
    b = PAGE.index('// ---- end of views', a)
    code = (
        PAGE[a:b] + '\nconst cases = ' + json.dumps(cases) + ';\n'
        'const out = cases.map(k => { const r = {counts: viewCounts(k.c, k.ids, k.adds)};\n'
        '  for (const v of VIEWS) r[v] = k.ids.filter(id => inView(v, id, k.c)).concat(k.adds.filter(id => addInView(v, id, k.c)));\n'
        '  return r; });\n'
        '(typeof print === "function" ? print : console.log)(JSON.stringify(out));'
    )
    out = subprocess.run(js_file_cmd(code, folder), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


IDS = ['a', 'b', 'c', 'd', 'e', 'f', 'g']
DEC = {
    'a': {'status': 'approved'},
    'b': {'status': 'changed', 'value': 'H3'},
    'c': {'status': 'rejected', 'note': 'wrong'},
    'd': {'status': 'seen'},
    'e': {},
    'f': {'note': 'a note, no choice'},
}  # g: never touched
ADDS = ['add:alt:20 0 R', 'add:retype:11 0 R']


def test_each_view_lists_exactly_the_cards_with_that_choice(tmp_path):
    """Changed, Rejected and Approved by status (Seen is approved: nothing applies it); Not Reviewed is no status (a note
    alone is not a choice); Added by You lists the additions only; Check First and All list everything."""
    r = views_js([{'c': {'decisions': DEC, 'marks': {}, 'start': {}}, 'ids': IDS, 'adds': ADDS}], tmp_path)[0]
    assert r['changed'] == ['b'] and r['rejected'] == ['c'] and r['approved'] == ['a', 'd']
    assert r['left'] == ['e', 'f', 'g'] and r['added'] == ADDS
    assert r['fixing'] == [] and r['earlier'] == []
    assert r['all'] == r['priority'] == IDS + ADDS
    assert r['counts'] == {v: len(r[v]) for v in FILTERS}


def test_needs_fixing_is_every_card_the_check_marks_additions_included(tmp_path):
    marks = {
        'b': {'html': ['x'], 'parts': [], 'whole': True},
        'g': {'html': ['y'], 'parts': [], 'whole': True},
        ADDS[1]: {'html': ['z'], 'parts': [], 'whole': True},
    }
    r = views_js([{'c': {'decisions': DEC, 'marks': marks, 'start': {}}, 'ids': IDS, 'adds': ADDS}], tmp_path)[0]
    assert r['fixing'] == ['b', 'g', ADDS[1]] and r['counts']['fixing'] == 3


def test_set_in_an_earlier_session_lists_the_choices_still_as_preloaded(tmp_path):
    """review/sessions.py finish_session's test: the same status, value and note. A value is compared as Python does
    (an object's keys in any order); a choice changed and set back is listed again; a cleared one is not."""
    start = {
        'a': {'status': 'approved'},
        'b': {'status': 'changed', 'value': {'header_rows': 1, 'header_cols': 0}},
        'c': {'status': 'rejected', 'note': 'wrong'},
        'd': {'status': 'approved'},
        'e': {'status': 'approved'},
        'f': {'status': 'changed', 'value': 'H2'},
    }
    now = {
        'a': {'status': 'approved'},  # as preloaded
        'b': {'status': 'changed', 'value': {'header_cols': 0, 'header_rows': 1}},  # the same value, keys reordered
        'c': {'status': 'rejected', 'note': 'wrong, see p. 4'},  # the note changed
        'd': {'status': 'rejected'},  # the choice changed
        'e': {},  # cleared
        'f': {'status': 'changed', 'value': 'H3'},
    }  # the value changed
    r = views_js([{'c': {'decisions': now, 'marks': {}, 'start': start}, 'ids': IDS, 'adds': ADDS}], tmp_path)[0]
    assert r['earlier'] == ['a', 'b'] and r['counts']['earlier'] == 2
    back = dict(now, f={'status': 'changed', 'value': 'H2'})  # set back by hand: listed again
    r = views_js([{'c': {'decisions': back, 'marks': {}, 'start': start}, 'ids': IDS, 'adds': []}], tmp_path)[0]
    assert r['earlier'] == ['a', 'b', 'f']


def test_a_kept_alt_text_is_the_same_choice_only_while_it_is_kept(tmp_path):
    """#227: the mark "Keep this text as my choice" leaves is part of the choice; a choice without it stays as it was."""
    start = {
        'a': {'status': 'changed', 'value': 'x', 'kept': True},
        'b': {'status': 'changed', 'value': 'x', 'kept': True},
        'c': {'status': 'changed', 'value': 'x'},
    }
    now = {**start, 'b': {'status': 'changed', 'value': 'x'}}
    r = views_js(
        [{'c': {'decisions': now, 'marks': {}, 'start': start}, 'ids': ['a', 'b', 'c'], 'adds': []}], tmp_path
    )[0]
    assert r['earlier'] == ['a', 'c'] and r['changed'] == ['a', 'b', 'c']


def run_js(code, folder):
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    out = subprocess.run(js_file_cmd(code, folder), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def cut(start, end='\n}\n'):
    a = PAGE.index(start)
    return PAGE[a : PAGE.index(end, a) + len(end)]


def figures_js(moves, code, folder, **context):
    """Runs code with the page's functions for the "Figures and Tables Moved" card and it, a card with these moves."""
    it = {'id': 'reading_order:figures', 'key': 'reading_order', 'context': {'moves': moves, **context}}
    a = PAGE.index('// #227: the card "Figures and Tables Moved"')
    own = PAGE[a : PAGE.index('\nfunction findingRows(', a)]
    parts = [
        re.search(r'^const esc = .*$', PAGE, re.M).group(0),
        cut('const png = ', ';\n'),
        cut('const plural = ', ';\n'),
        re.search(r'^function opens.*$', PAGE, re.M).group(0),
        re.search(r'^function printedNo.*$', PAGE, re.M).group(0),
        re.search(r'^function pdfPage.*$', PAGE, re.M).group(0),
        'const DATA = {}, SIZES = {}, finished = false, P = typeof print === "function" ? print : console.log;',
        own,
        'const it = ' + json.dumps(it) + ';',
    ]
    return run_js('\n'.join(parts) + '\nP(JSON.stringify((() => { ' + code + ' })()));', folder)


def moves(n):
    return [
        {
            'page': 10 + i,
            'label': None,
            'was_after_page': 99,
            'now_after_page': 10 + i,
            'obj': f'{200 + i} 0',
            'name': f'Figure {i + 1}',
            'after': 'One.',
            'before': 'Two.',
            'under': 'Part <1>',
        }
        for i in range(n)
    ]


def test_the_ticks_and_the_two_buttons_of_the_figures_card(tmp_path):
    """#227: all ticked beforehand; a tick taken out approves the card with that figure left; "Reject" leaves all; "Approve" after it ticks all again."""
    steps = """const d = {}, out = [figSay(it, d)], say = () => out.push(figSay(it, d));
      figTick(it, d, '202 0', false); say(); d.status = 'rejected'; figPress(it, d); say(); d.status = 'approved'; figPress(it, d); say();
      figTick(it, d, '200 0', false); figTick(it, d, '201 0', false); d.status = 'approved'; figPress(it, d); say();
      d.status = 'rejected'; figPress(it, d); figTick(it, d, '205 0', true); say(); return out.concat([d.stay]);"""
    assert figures_js(moves(8), steps, tmp_path) == [
        'Not reviewed: all 8 move unless you choose otherwise',
        'Approved: 7 move, 1 stays where it is',
        'Rejected: all 8 stay where they are',
        'Approved: all 8 move',
        'Approved: 6 move, 2 stay where they are',
        'Approved: 1 moves, 7 stay where they are',
        [f'{o} 0' for o in (200, 201, 202, 203, 204, 206, 207)],
    ]
    one = "const d = {}, a = figSay(it, d); d.status = 'approved'; figPress(it, d); const b = figSay(it, d); figTick(it, d, '200 0', false); return [a, b, figSay(it, d)];"
    assert figures_js(moves(1), one, tmp_path) == [
        'Not reviewed: it moves unless you choose otherwise',
        'Approved: it moves',
        'Approved: it stays where it is',
    ]


def test_no_figure_is_ticked_beforehand_where_the_ai_turned_the_step_off(tmp_path):
    steps = "const d = {}, a = figSay(it, d); d.status = 'approved'; figPress(it, d); const b = figSay(it, d); figTick(it, d, '201 0', true); return [a, b, figSay(it, d), d.stay];"
    assert figures_js(moves(3), steps, tmp_path, ai_off=True) == [
        'Not reviewed: all 3 stay where they are unless you choose otherwise',
        'Approved: all 3 stay where they are',
        'Approved: 1 moves, 2 stay where they are',
        ['200 0', '202 0'],
    ]


def test_a_choice_from_before_the_rows_keeps_its_meaning(tmp_path):
    code = "return ['approved', 'rejected'].map(status => figSay(it, { status }));"
    assert figures_js(moves(3), code, tmp_path) == ['Approved: all 3 move', 'Rejected: all 3 stay where they are']
    assert figures_js(moves(3), code, tmp_path, ai_off=True) == [
        'Approved: all 3 stay where they are',
        'Rejected: all 3 move',
    ]
    assert (
        figures_js([{'page': 3, 'was_after_page': 60, 'now_after_page': 3}], 'return figEach(it);', tmp_path) is False
    )


def test_seventy_eight_figures_are_all_shown_ten_at_a_time(tmp_path):
    seen, heads = figures_js(
        moves(78),
        'const s = [], h = []; for (figPage = 1; figPage <= 8; figPage++) { const t = figRows(it, {}); s.push(...t.match(/data-obj="[^"]+/g)); h.push(t.match(/Figures and Tables \\d+ to[^<]+/)[0]); } return [s, h];',
        tmp_path,
    )
    assert (
        seen == [f'data-obj="{200 + i} 0' for i in range(78)]
        and heads[1] == 'Figures and Tables 11 to 20 of 78'
        and heads[-1] == 'Figures and Tables 71 to 78 of 78'
    )


def test_a_row_says_where_the_figure_is_read_now_and_where_it_goes(tmp_path):
    ms = [
        dict(moves(1)[0], label='3', after='a <b>'),
        {**moves(1)[0], 'first': True, 'name': None},
        {**moves(1)[0], 'table': True, 'name': None, 'before': None, 'as_before': 'x'},
        {**moves(1)[0], 'alone': True},
        {**moves(1)[0], 'alone': True, 'note': True, 'name': None},
    ]
    rows = [
        re.sub(r'<[^>]+>', '|', r)
        for r in figures_js(
            ms,
            'return it.context.moves.map((m, i) => figRow(m, false, i)).concat(figRow(it.context.moves[0], true, 9), figKinds(it.context.moves));',
            tmp_path,
        )
    ]
    assert 'Figure 1 on PDF 10 (printed 3)' in rows[0] and '|Read now:| after PDF 99, 89 pages late|' in rows[0]
    assert (
        '|Moves to:| after “a &lt;b&gt;”, before “Two.”|' in rows[0]
        and '|Read under the heading:| “Part &lt;1&gt;”|' in rows[0]
    )
    assert 'Figure on PDF 10' in rows[1] and 'Moves to:| the start of the book, before “Two.”|' in rows[1]
    assert (
        'Table on PDF 10' in rows[2]
        and 'Moves to:| after “One.”|' in rows[2]
        and 'Check the words before and after it.' in rows[2]
    )
    assert 'Caption of Figure 1 on PDF 10' in rows[3] and 'Note on PDF 10' in rows[4]
    assert (
        'Stays where it is:| read after PDF 99|' in rows[5]
        and 'Moves to' not in rows[5]
        and rows[6] == '5 figures, tables, captions and notes'
    )


def test_a_kept_text_counts_with_a_name_and_the_card_shows_none(tmp_path):
    """#227: the name at the press or the present reviewer's; a carried-on choice counts without one, a note added or not. The card never says whose it is."""
    code = '\n'.join(
        [
            cut('function sameVal('),
            cut('const sameChoice', ';\n'),
            cut('function named('),
            cut('function isKept('),
            cut('const keptWords', ';\n'),
            'let state, SESSION; const P = typeof print === "function" ? print : console.log;',
            'const go = (d, start, reviewer) => { state = { reviewer: reviewer || "", decisions: { a: d } }; SESSION = start && { set_in: { a: "002" }, start: { a: start } }; '
            'return isKept({ id: "a", key: "alt", ai: "x", context: { quote: { keep: true } } }); };',
        ]
    )
    k = "{ status: 'changed', value: 'x', kept: true"
    *got, words = run_js(
        code
        + f"""
P(JSON.stringify([go({k}, by: 'Kim' }}), go({k} }}, null, 'Lee'), go({k} }}), go({k}, note: 'n' }}, {k} }}), go({k} }}, {{ status: 'approved' }}),
  go({{ status: 'changed', value: 'x', by: 'Kim' }}), keptWords]));""",
        tmp_path,
    )
    assert got == [True, True, False, True, False, False]
    assert words.startswith("<b>Kept as a Person's Choice:</b> the AI's text. It is part of the PDF")
    assert ' Approved in a previous session.' in cut('const wasBy', ';\n') and 'approved.by' not in cut(
        'const wasBy', ';\n'
    )


def test_a_copied_passage_is_listed_above_the_box_and_can_be_taken_out(tmp_path):
    """#227: "Remove from the text" takes the passage with the marks that quoted it, and leaves one space and no space before a comma."""
    ai = 'A map, titled “Roads of the old town” (𠀋), with a scale'
    s = [ai.index('Roads'), ai.index('”')]
    code = '\n'.join(
        [
            cut('const passages', ';\n'),
            cut('function cutPassage('),
            'const it = '
            + json.dumps({'ai': ai, 'context': {'quote': {'spans': [s, [ai.index('with'), len(ai)]]}}})
            + ';',
        ]
    )
    got = run_js(
        code
        + """
const ps = passages(it, it.ai);
(typeof print === "function" ? print : console.log)(JSON.stringify([ps, cutPassage(it.ai, ps[0]), cutPassage(it.ai, ps[1]), passages(it, "A map, with a scale"),
  cutPassage("The sign reads 'Harbor road', in red", "Harbor road"), cutPassage("one two three", "two"), cutPassage("one", "two")]));""",
        tmp_path,
    )
    assert got == [
        ['Roads of the old town', 'with a scale'],
        'A map, titled (𠀋), with a scale',
        'A map, titled “Roads of the old town” (𠀋),',
        ['with a scale'],
        'The sign reads, in red',
        'one three',
        'one',
    ]


def test_a_passage_taken_out_leaves_no_loose_marks(tmp_path):
    cases = [
        ('Harbor road.', ''),
        ('Harbor road, with dancers.', 'with dancers.'),
        ('A door (Harbor road) in white.', 'A door in white.'),
        ('A door (“Harbor road”), in white.', 'A door, in white.'),
        ('A shop. Harbor road. A dog waits.', 'A shop. A dog waits.'),
        ('A shop — Harbor road — with a dog.', 'A shop — with a dog.'),
        ('A sign, Harbor road, and a dog.', 'A sign, and a dog.'),
        ('A shop. Harbor road is over it.', 'A shop. is over it.'),
    ]
    got = run_js(
        cut('function cutPassage(')
        + '(typeof print === "function" ? print : console.log)(JSON.stringify('
        + json.dumps([c[0] for c in cases])
        + '.map(t => cutPassage(t, "Harbor road"))));',
        tmp_path,
    )
    assert got == [c[1] for c in cases]


def test_the_words_a_text_copies_are_marked_for_the_eye_and_for_a_screen_reader(tmp_path):
    """#227: places are counted in characters, as Python counts them (a sign outside the basic plane is one); markup in the text stays text."""
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    a = PAGE.index('function markedText(')
    code = PAGE[a : PAGE.index('\n}\n', a) + 3]
    esc = re.search(r'^const esc = .*$', PAGE, re.M).group(0)
    t = '𠀋 a <b> quoted here, end'
    s = [t.index('quoted'), t.index(',')]
    out = subprocess.run(
        js_file_cmd(
            esc
            + '\n'
            + code
            + '\n(typeof print === "function" ? print : console.log)(JSON.stringify(markedText('
            + json.dumps(t)
            + ', '
            + json.dumps([s])
            + ')));',
            tmp_path,
        ),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == (
        '𠀋 a &lt;b&gt; <mark class="copied"><span class="sr-only">(printed on the page: </span>quoted here'
        '<span class="sr-only"> end of printed words)</span></mark>, end'
    )
    assert re.search(r'mark\.copied \{[^}]*outline: 1px dashed', PAGE)  # not by colour alone


def test_the_show_group_has_every_view_with_its_count_in_the_label():
    """One labelled radio group; each filter view's count sits inside its label, so a screen reader reads it with the view;
    "Set in a Previous Session" is hidden until the page knows the review was opened again."""
    m = re.search(r'<span class="show" role="radiogroup" aria-label="Show">(.*?)\n    </span>', PAGE, re.S)
    assert m
    grp = m.group(1)
    assert re.findall(r'name="view" value="(\w+)"', grp) == ['priority', 'all'] + FILTERS
    for v in FILTERS:
        assert re.search(
            r'<label[^>]*><input type="radio" name="view" value="'
            + v
            + r'">[^<]+<span data-count="'
            + v
            + r'"></span></label>',
            grp,
        ), v
    assert (
        '<label id="viewEarlier" hidden>' in grp
        and "document.getElementById('viewEarlier').hidden = !REOPENED;" in PAGE
    )
    assert '<span id="viewLive" class="sr-only" role="status"></span>' in grp


def test_the_labels_are_title_case():
    from lib import titles

    grp = re.search(r'aria-label="Show">(.*?)\n    </span>', PAGE, re.S).group(1)
    labs = re.findall(r'value="\w+"(?: checked)?> ([^<]+?) ?(?:<span|</label>)', grp)
    assert len(labs) == 2 + len(FILTERS)
    for lab in labs:
        assert titles.title_case(lab) == lab, lab


def test_the_view_is_kept_in_this_browser_and_said_once():
    """Kept as Hide header is (try/catch: a browser that blocks storage still works); restored only when it is a view this
    page has; the count is said from the radio's change only, never from a redraw."""
    assert "try { localStorage.setItem('review:view', view); } catch (e) {}" in PAGE
    assert (
        "const v = localStorage.getItem('review:view');\n  if (VIEWS.includes(v) && (v !== 'earlier' || REOPENED)) setView(v);"
        in PAGE
    )
    assert PAGE.count("getElementById('viewLive')") == 1
    r = PAGE.index("document.querySelectorAll('input[name=view]').forEach(r => r.addEventListener('change'")
    assert PAGE.index("getElementById('viewLive')") > r
    assert 'updateCounts();' in PAGE[PAGE.index('function progress() {') : PAGE.index('let LANG_READY')]
    assert 'updateCounts();' in PAGE[PAGE.index('function settle() {') : PAGE.index('function undescribe(')]


def test_an_empty_view_says_why_without_naming_a_file():
    assert "'<p>Nothing to show here. ' + esc(EMPTY_WHY[view] || '') + '</p>'" in PAGE
    a = PAGE.index('const EMPTY_WHY = {')
    b = PAGE.index('// ---- end of views', a)
    why = PAGE[a:b]
    assert all('  ' + v + ':' in why or '{ ' + v + ':' in why or ', ' + v + ':' in why for v in FILTERS)
    assert not re.search(r'\.(md|json|html|pdf)\b|--\w|review_|workorder', why)


class _Scripts(HTMLParser):
    """The text of each inline <script> (one with no src), read by the standard library's HTML parser, which ends a script at
    any form of its closing tag (a regular expression written for "</script>" would miss "</script >")."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out, self.on = [], False

    def handle_starttag(self, tag, attrs):
        if tag == 'script' and not any(k == 'src' for k, _ in attrs):
            self.on = True
            self.out.append('')

    def handle_endtag(self, tag):
        if tag == 'script':
            self.on = False

    def handle_data(self, data):
        if self.on:
            self.out[-1] += data


def inline_scripts(html):
    p = _Scripts()
    p.feed(html)
    p.close()
    return p.out


def test_inline_scripts_are_found_whatever_the_closing_tag_looks_like():
    assert inline_scripts(
        '<script>a</script ><SCRIPT type="x">b</script foo="bar"><script src="u"></script><p>c</p>'
    ) == ['a', 'b']


def test_the_pages_scripts_parse(tmp_path):
    """A stray apostrophe in one of the page's single-quoted strings stops the whole page from loading (#82 caught one by hand).
    Each script is wrapped in a function that is never called: the engine parses it, and stops on a syntax error, but runs nothing."""
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    scripts = inline_scripts(PAGE)
    assert scripts
    for i, code in enumerate(scripts):
        folder = tmp_path / str(i)
        folder.mkdir()
        out = subprocess.run(
            js_file_cmd('function never_called() {\n' + code + '\n}', folder),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode == 0, out.stderr
