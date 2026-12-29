"""#223 Part B: the report page's order and parts (B2), and the app's header, top row, house button and "To-Do" sentences
(B3, B5). The steps' sentences themselves are tested in test_todo.py; A4's states in test_untagged_state.py."""

import os, re, json
import pytest
from test_untagged_state import make_run, rec
import report_html as H
from lib import todo as TD
from webapp import home as HM
import webapp.server as W

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, '..', 'webapp')


def read(*p):
    with open(os.path.join(*p), encoding='utf-8') as f:
        return f.read()


def page(tmp_path, record, name='b'):
    R = make_run(tmp_path, name, record)
    H.review_html(R)
    return R, read(R, 'review.html')


def h2s(h):
    return [re.sub(r'<[^>]+>', '', m) for m in re.findall(r'<h2[^>]*>(.*?)</h2>', h.split('<script')[0])]


def test_the_page_order_is_status_to_do_deferred_record(tmp_path):
    _, h = page(tmp_path, rec())
    assert h2s(h) == ['Ready to Ship?', 'To-Do (3)', 'Deferred (0)', 'Record']


def test_to_do_starts_with_the_safety_step_and_holds_its_finding(tmp_path):
    """A4's Not Met is the first step, with its finding tied under it; that finding is not repeated under "Deferred"."""
    _, h = page(tmp_path, rec())
    sec = h[h.find('id="iss-h"') : h.find('id="other-h"')]
    heads = [re.sub(r'<[^>]+>', '', x) for x in re.findall(r'<h3[^>]*>(.*?)</h3>', sec)]
    assert heads == [
        'Safety Checks: Not Met',
        'Work Order Approval: Not Approved',
        'Accessibility Evaluation: Not Completed',
    ]
    assert '3 steps to complete before shipping. What Needs a Person: 1 finding (1 linked below).' in sec
    tied = sec[sec.find('class="group-issue tied"') :]
    assert 'Untagged content:' in tied.split('</ul>')[0]
    assert '<p class="do" data-step="safety:untagged">' in sec and '<p class="do" data-step="eval:do">' in sec
    rest = h[h.find('id="other-h"') : h.find('id="rec-h"')]
    assert 'Nothing is deferred.' in rest and 'Untagged content' not in rest.split('Deferred, by source')[0]


def test_the_intro_says_all_are_deferred_and_deferred_has_no_extra_sentence(tmp_path):
    """Patrick's items 3 and 4 (07; review 06 R4; survey 4): intro names steps and findings without contradiction;
    "Deferred" drops "These are not tied …"; the filter's count is a live region, visually hidden."""
    from test_untagged_state import SAFE
    from lib import sections as SEC
    from review import core

    R = make_run(tmp_path, 'b', rec(chars=0, objects=0))
    with open(os.path.join(R, 'record.json'), encoding='utf-8') as f:
        r = json.load(f)
    L = (
        [
            '# Remediation Review: b.pdf',
            '',
            '## Overview',
            '',
            'x',
            '',
            '## Automated Checks',
            '',
            '| Check | Result | Detail |',
            '|---|---|---|',
        ]
        + [f'| {n} | OK | x |' for n in SAFE]
        + ['| No empty tags | **CHECK** | 1 empty tag |', '']
    )
    r['sections'] = SEC.to_sections(L)
    core.save(os.path.join(R, 'record.json'), r)
    with open(os.path.join(R, 'review.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    H.review_html(R)
    h = read(R, 'review.html')
    sec = h[h.find('id="iss-h"') : h.find('id="other-h"')]
    assert (
        '2 steps to complete before shipping. What Needs a Person: 1 finding (1 under "Deferred").' in sec
        and 'under "To-Do"' not in sec
    )
    assert 'These are not tied to one requirement' not in h
    src = read(HERE, '..', 'report_html.py')
    assert '<span id="shown" class="vh" aria-live="polite"></span>' in src
    assert (
        "var msg = n + (n === 1 ? ' finding' : ' findings') + ' shown' + (parts.length ? ': ' + parts.join(', ') : '');"
        in src
    )


def test_the_failed_step_has_its_line_and_the_five_checks_under_it(tmp_path):
    """review 06 R1: "Failed check: …" on the grey line, then the step, then "The 5 Safety Checks" folded open under it."""
    _, h = page(tmp_path, rec(added=3))
    sec = h[h.find('id="iss-h"') : h.find('id="other-h"')]
    first = sec[sec.find('<li><h3>') : sec.find('</li><li><h3>')]
    assert (
        '<span class="n">Safety Checks:</span> Failed</h3><p class="why">Failed check: all content tagged or decoration</p>'
        in first
    )
    assert (
        first.find('<p class="do" data-step="safety:damage">')
        < first.find('<summary>The 5 Safety Checks')
        < first.find('class="group-issue tied"')
    )


def test_the_record_rows_in_order(tmp_path):
    _, h = page(tmp_path, rec())
    rows = re.findall(r'id="(pages-row|summary-row|review-row|secs-row|run-details)"', h)
    assert rows == ['pages-row', 'summary-row', 'review-row', 'secs-row', 'run-details']
    assert 'class="record band slate"' in h and '<div class="index">' in h


def test_a_record_made_before_sections_still_builds(tmp_path):
    R = make_run(tmp_path, 'old', rec(role=None))
    with open(os.path.join(R, 'record.json'), encoding='utf-8') as f:
        r = json.load(f)
    r.pop('sections', None)
    r.pop('sections_version', None)
    with open(os.path.join(R, 'record.json'), 'w', encoding='utf-8') as f:
        json.dump(r, f)
    H.review_html(R)
    h = read(R, 'review.html')
    assert h2s(h)[0] == 'Ready to Ship?' and 'Record' in h2s(h)


def test_a_page_link_opens_the_folded_pages_row():
    """B2: the strip sits in "Record"'s closed "Pages" row; goPage opens every fold around it before pinning the page."""
    src = read(HERE, '..', 'report_html.py')
    i = src.find('function goPage(c)')
    assert (
        "for (var d = s.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;"
        in src[i : i + 500]
    )


def test_unplaced_word_forms_come_right_after_the_opening_paragraph():
    it = lambda k, t: {'kind': k, 'text': t}
    items = [
        it('blank', ''),
        it('p', 'Opening.'),
        it('blank', ''),
        it('p', '**Excluded (5):** x'),
        it('li', '- a'),
        it('blank', ''),
        it('row', '| Japanese | 1 | 2 |'),
        it('p', '**Not placed by the executor (2):** stay.'),
        it('blank', ''),
        it('li', '- the page would look different: 2'),
        it('p', '  - "w" · PDF 260'),
        it('blank', ''),
        it('p', 'Decided by …'),
    ]
    out = [x['text'] for x in H.unplaced_first(items)]
    assert out[:7] == [
        '',
        'Opening.',
        '',
        '**Not placed by the executor (2):** stay.',
        '',
        '- the page would look different: 2',
        '  - "w" · PDF 260',
    ]
    assert out[7:] == ['', '**Excluded (5):** x', '- a', '', '| Japanese | 1 | 2 |', 'Decided by …']
    assert H.unplaced_first(items[:7]) == items[:7]  # no unplaced group: as written


def test_an_old_runs_unplaced_reasons_read_in_the_review_pages_words():
    """Patrick (09): an old run's "Not placed by the executor" reasons (apply.py's words) are drawn in langresult.WHY_WORDS'
    words, as new runs write them. Only a top-level "- <reason>: N" line in that group whose reason is a WHY_WORDS key;
    a place's line, a reason with no entry, a new run's line and a matching line outside the group stay as written."""
    texts = [
        'Opening.',
        '- the page would look different: 9',
        '**Not placed by the executor (6):** stay.',
        '',
        '- the page would look different: 3',
        '  - "w" · PDF 260',
        '- rotated or vertical text: whole pieces of text only: 1',
        '- a boundary falls inside a spoken-text span: 2',
        '- A tag here would change how the page looks: 1',
        '- 2 places are left untagged: the heading on PDF 141. The word is inside a heading that …',
        '',
        'Decided by …',
        '- the page would look different: 4',
    ]
    assert H.unplaced_words(texts) == {
        4: '- A tag here would change how the page looks: 3',
        6: '- In rotated or vertical text: 1',
    }
    assert H.unplaced_words(texts[:2]) == {}  # no group: nothing


def test_an_old_runs_page_shows_the_new_words_and_its_files_stay(tmp_path):
    """The same through review_html on a run whose record holds the old words: the page has the new words, and
    record.json and review.md are not changed."""
    import hashlib
    from lib import sections as S

    R = tmp_path / 'run'
    R.mkdir()
    old = '- the page would look different: 3'
    sec = {
        'title': '13. Language Tags',
        'level': 3,
        'anchor': '13-language-tags',
        'key': 'language-tags',
        'items': [
            {'kind': 'p', 'text': 'Opening.', 'id': '13-language-tags-1'},
            {'kind': 'blank', 'text': ''},
            {'kind': 'p', 'text': '**Not placed by the executor (3):** stay.', 'id': '13-language-tags-2'},
            {'kind': 'li', 'text': old, 'id': '13-language-tags-3', 'entry': False},
        ],
    }
    rec = {
        'document': {'file': 'x.pdf', 'pages': 1},
        'sections': [
            {
                'title': 'Automated Checks',
                'level': 2,
                'anchor': 'automated-checks',
                'key': 'automated-checks',
                'items': [],
            },
            sec,
        ],
        'sections_version': S.VERSION,
    }
    (R / 'record.json').write_text(json.dumps(rec))
    (R / 'review.md').write_text(f'# x\n\n## Automated Checks\n\n### 13. Language Tags\n\n{old}\n')
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in R.iterdir()}
    out = tmp_path / 'page.html'
    H.review_html(str(R), out=str(out))
    page = out.read_text()
    assert 'A tag here would change how the page looks: 3' in page and 'the page would look different' not in page
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in R.iterdir()} == before


# ---------------------------------------------------------------- the app (B3)
@pytest.mark.parametrize(
    'line',
    [
        [
            'copy',
            '323 pages',
            'Run on November 2, 2026, at 8:20 AM',
            'AI Model: Claude Sonnet 5.5',
            'AI Cost: $0.10 (max estimated $0.54)',
        ],
        ['r1', '1 page', 'AI Cost: none (a saved reply was used)'],
        ['hand', 'Run on December 1, 2026, at 9:00 AM', 'AI Cost: none (no AI request: a PDF edited by hand)'],
    ],
)
def test_the_header_facts_keep_every_word_of_the_details_line(monkeypatch, line):
    from webapp import runs

    monkeypatch.setattr(runs, 'details', lambda *a, **k: line)
    f = runs.facts(None, 'r', '/nowhere')
    assert f[0] == ('Run Name', line[0], '')
    words = lambda t: set(re.findall(r'[\w$.,()]+', t.replace('Run on', '').lower().replace(' pages', ' page')))
    assert words(' '.join(line)) <= words(' '.join(' '.join(x) for x in f).replace('Pages', 'page'))
    if '$0.10' in line[-1]:
        assert f[-1] == ('AI Cost', '$0.10', '(max estimated $0.54)')


def test_the_header_draws_the_house_then_the_name_then_the_facts(monkeypatch):
    from webapp import runs

    monkeypatch.setattr(runs, 'book_of', lambda *a, **k: ('A <Book>', 'a&b.pdf'))
    monkeypatch.setattr(runs, 'details', lambda *a, **k: ['r1', '5 pages'])
    monkeypatch.setattr(runs, 'long_book', lambda *a, **k: None)

    class N:  # the names snapshot: only shown_run is read here
        def shown_run(self, r):
            return r

    h = W.app_header(object(), 'book/r1', '/nowhere', nm=N())
    assert h.index('hd-home') < h.index('<h1>A &lt;Book&gt;</h1>') < h.index('<dl class="hd-facts">')
    assert '<div class="hd-f hm-file"><dt>Source PDF</dt><dd>a&amp;b.pdf</dd></div>' in h
    assert '<dt>Run Name</dt><dd>r1</dd>' in h and '<dt>Pages</dt><dd>5</dd>' in h


def test_ai_cost_shows_the_cost_and_the_estimate_moves_to_run_record(monkeypatch):
    """Patrick's item 5 (07): the header's "AI Cost" is the cost only; "Record" → "Run Record" opens with the cost and its
    estimate, so the words stay on the page (runs.facts still keeps every word: the test above)."""
    from webapp import runs

    monkeypatch.setattr(runs, 'book_of', lambda *a, **k: ('B', 'b.pdf'))
    monkeypatch.setattr(
        runs, 'details', lambda *a, **k: ['r1', '5 pages', 'AI Cost: $0.27 (expected $0.31, max estimated $0.67)']
    )
    monkeypatch.setattr(runs, 'long_book', lambda *a, **k: None)

    class N:
        def shown_run(self, r):
            return r

    h = W.app_header(object(), 'book/r1', '/nowhere', nm=N())
    assert '<dt>AI Cost</dt><dd>$0.27</dd></div>' in h and 'expected' not in h
    page = (
        '<header class="top"><h1>x</h1></header><main><details class="rec" id="run-details"><summary>Run Record</summary>'
        '<div class="in"><ul><li>281 pages</li></ul></div></details></main>'
    )
    out = W.with_cost_in_record(page, object(), 'book/r1', '/nowhere', nm=N())
    assert '<div class="in"><p class="pp-cost">AI Cost: $0.27 (expected $0.31, max estimated $0.67)</p><ul>' in out
    monkeypatch.setattr(runs, 'details', lambda *a, **k: ['r1', 'AI Cost: none (a saved reply was used)'])
    assert W.with_cost_in_record(page, object(), 'book/r1', '/nowhere', nm=N()) == page  # no estimate: nothing added


def _rules(css):
    """Each rule of a CSS file as (selector, body), with @media blocks flattened, comments dropped."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    css = re.sub(r'@media[^{]*\{((?:[^{}]*\{[^{}]*\})*)\s*\}', r'\1', css)
    return [(s.strip(), b) for s, b in re.findall(r'([^{}]+)\{([^{}]*)\}', css)]


def test_a_heading_focused_by_script_shows_no_outline_on_the_report_page():
    """Patrick (10): "#main :focus-visible" (an id) outranks panel.css's [tabindex="-1"]:not(.hit) rule, so a heading
    the panel focuses (Run Actions sits inside #main) showed the blue box. The report page's own rule, also with #main,
    comes after it and takes the outline away; .hit keeps its own, and nothing else is touched."""
    R = _rules(read(HERE, '..', 'review', 'report-page.css'))
    sel = [s for s, _ in R]
    fix = '#main [tabindex="-1"]:not(.hit):focus,#main [tabindex="-1"]:not(.hit):focus-visible'
    assert fix in sel and dict(R)[fix].strip() == 'outline:none'
    assert sel.index(':focus-visible,#main :focus-visible,header.top a:focus-visible') < sel.index(fix)
    assert not any('tabindex' in s for s in sel if s != fix)


def test_dialog_headings_keep_the_panels_spacing():
    """Patrick (10): the app's dialogs sit inside #main, so "#main h2" gave their headings 28 px above; both of its rules
    (and the narrow-screen one) leave out any dialog's heading, and no other #main rule names h2 without that."""
    R = _rules(read(HERE, '..', 'review', 'report-page.css'))
    h2 = [s for s, _ in R if re.search(r'#main h2\b', s)]
    assert h2 == ['#main h2:not(#pdfrem-checks h2):not(dialog h2)'] * 2
    assert '.pp-dlg h2 { font-size: 18px; margin: 0 0 8px; }' in read(WEB, 'panel.css')


def test_requirements_share_one_line_height_and_the_downloads_keep_their_gap():
    """11 (Patrick): a requirement's grey detail is drawn at its line's own size, without the 1 px margin that put "Work
    Order Approval" about 3 px lower; with no grey line under the downloads, the buttons keep the gap they have under it."""
    R = dict(_rules(read(HERE, '..', 'review', 'report-page.css')))
    assert R['#main .metline .why'].strip() == 'display:inline;margin:0;font-size:inherit'
    assert R['#main .toprow #pdfrem-checks .pp-dl p[hidden]+.pp-row'].strip() == 'margin-top:6px'
    assert R['#main .toprow #pdfrem-checks .pp-dl .pp-note'].strip() == 'margin:4px 0 6px'  # the gap under the line
    assert not any('allmet summary' in s for s in R)


def test_show_and_search_stand_at_the_middle_of_their_boxes():
    """#227 (347): measured in Chrome, the weight of the two words was about 1.2 px below the middle of the list and the search box."""
    R = [(s, r) for s, r in _rules(read(HERE, '..', 'review', 'report-page.css')) if '.filter label' in s]
    assert [r.strip() for _, r in R] == ['font-size:15px;line-height:1;transform:translateY(-1px)']


def test_the_finish_reviews_accepted_check_is_green():
    """Patrick (10): "The check accepts every choice." has a green edge (var(--ok), as approved cards); "left out" and
    gaps stay yellow, "needs fixing" and "could not run" red."""
    page = read(HERE, '..', 'review', 'page.html')
    assert 'return h || \'<div class="fin-check ok">The check accepts every choice.</div>\';' in page
    assert (
        '.fin-check.ok { border-left-color: var(--ok); }' in page
        and '.fin-check.err { border-left-color: var(--reject); }' in page
    )
    assert page.count('<div class="fin-check">') == 2 and page.count('<div class="fin-check err"') == 2


def test_the_app_stopped_banner_goes_above_the_top_row():
    """Patrick (07): the "app is not running" banner goes before the top row, across both boxes, never as a column inside
    "Run Actions"'s flex box; the panel inside the row stacks its children."""
    js = read(WEB, 'panel.js')
    assert (
        "const row = box.parentElement && box.parentElement.classList.contains('toprow') ? box.parentElement : null;\n"
        '  if (row) row.before(p); else box.prepend(p);'
    ) in js
    css = read(HERE, '..', 'review', 'report-page.css')
    assert '#main .toprow>#pdfrem-panel {max-width:none;margin:0;padding:0;display:flex;flex-direction:column}' in css
    assert (
        "banner('pp-offline', null); live('The app is running again.');" in js
    )  # the removal and its announcement stay


def test_home_page_is_a_house_with_its_spoken_name():
    b = HM.home_btn()
    assert (
        b.startswith('<a class="pp-btn hd-home" href="/" title="Home page">')
        and '<span class="vh">Home page</span></a>' in b
    )
    assert 'aria-hidden="true" focusable="false"' in b and HM.home_btn() in HM.appbar()
    js, rp = read(WEB, 'panel.js'), read(HERE, '..', 'review', 'page.html')
    assert 'id="pp-vhome" href="/" title="Home page">\' + HOUSE + \'<span class="vh">Home page</span>' in js
    assert "house(o + '/', 'home')" in rp and "house(o + '/'), runPage(back)" in rp
    for p in (os.path.join(WEB, 'manualpage.py'), os.path.join(WEB, 'server.py')):
        assert '>Home page</a>' not in read(p)  # every "Home page" drawn by home_btn()


def test_back_to_the_run_page_is_a_page_button_with_its_spoken_name():
    """The evaluation page and review.md's page draw it beside the house; "Download Not Available" keeps the words (Patrick)."""
    b = HM.run_btn('/run/a&b/r1/')
    assert b.startswith('<a class="pp-btn hd-home hd-run" href="/run/a&amp;b/r1/" title="Back to the run page">')
    assert '<span class="vh">Back to the run page</span></a>' in b and 'aria-hidden="true" focusable="false"' in b
    assert '>Back to the run page</a>' not in read(WEB, 'manualpage.py')
    assert '>Back to the run page</a>' not in W.md_page('t', 'a/r1', None, '/run/a/r1/')
    assert '<a class="pp-btn" href="/run/a/r1/">Back to the run page</a>' in W.refused_page('Not yet.', '/run/a/r1/')


# ---------------------------------------------------------------- the Report Page's colours and look
def test_the_status_word_is_green_amber_red_or_gray(tmp_path, monkeypatch):
    """The card's class says which colour the status word has; server.card_border finds the green one by its exact tag."""
    from lib import glance as G

    R, _ = page(tmp_path, rec())
    real = H.glance_of
    for name, warning, cls in (
        ('Ready', None, 'ship yes'),
        ('Shipped', None, 'ship yes'),
        ('Shipped', 'changed', 'ship'),
        ('Pending Evaluation', None, 'ship pending'),
        ('Not Ready', None, 'ship'),
        ('Previous version', None, 'ship previous'),
    ):
        monkeypatch.setattr(
            H, 'glance_of', lambda *a, **k: dict(real(*a, **k), status={'name': name, 'text': name, 'warning': warning})
        )
        H.review_html(R)
        h = read(R, 'review.html')
        assert f'<section class="{cls}" aria-labelledby="ship-h">' in h, name
    css = read(HERE, '..', 'review', 'report-page.css')
    assert (
        '.ship .st strong {color:var(--reject)}' in css
        and '.ship.previous .st strong {color:var(--muted)}' in css
        and '.ship.pending .st strong,.flagged,.band.amber .considered {color:var(--change)}' in css
    )  # an evaluation's Fail too
    assert '.ship.yes .st strong' in css and '<section class="ship yes" aria-labelledby="ship-h">' in read(
        WEB, 'server.py'
    )


def test_the_report_and_the_batch_summary_have_the_same_colours():
    pal = read(HERE, '..', 'review', 'palette.css')
    assert not os.path.exists(os.path.join(HERE, '..', 'review', 'report-palette.css'))
    assert (
        H.CSS.index(pal) < H.CSS.index(read(HERE, '..', 'review', 'report-page.css'))
        and pal in H.SUMMARY_CSS
        and '.toprow' not in H.SUMMARY_CSS
    )
    light, dark = (
        re.search(r':root\s*\{(.*?)\}', pal, re.S).group(1),
        re.search(r'prefers-color-scheme:\s*dark\)\s*\{\s*:root[^{]*\{(.*?)\}', pal, re.S).group(1),
    )
    named = lambda css: {n for n in re.findall(r'(--[\w-]+)\s*:\s*(?:#|rgb)', css)}
    assert named(light) == named(dark) and len(named(light)) > 10  # each colour has its light and its dark value


def test_the_run_page_look_leaves_hidden_empty_and_picture_buttons_alone():
    """run-page.css: a button rule that also sets `display` must leave out a hidden button (the paid "Ask the AI"), a page
    picture and a ×; an error line with no text yet has no red box; only the run's own pages load the file."""
    css = read(WEB, 'run-page.css')
    outlined = [s for s, b in _rules(css) if 'display: inline-flex' in b]
    assert len(outlined) == 1
    for s in outlined:
        assert (
            'button:not([hidden], .pp-link, .pp-x, .warn-x, .pp-nx, .pp-thumb)' in s and 'a.pp-btn:not([hidden])' in s
        )
    assert all(':not(:empty)' in s for s, _ in _rules(css) if '.pp-warn-t' in s)
    pg = '<!doctype html><html><head></head><body><header class="top">h</header><main id="main">x</main></body></html>'
    link = '<link rel="stylesheet" href="/app/run-page.css">'
    for out in (W.with_panel(pg, 'a/b', first={'run': {}, 'setup': []}), W.with_version(pg, 'a/b', '001')):
        assert out.count(link) == 1 and out.index('/app/panel.css') < out.index(link) < out.index(
            '</head>'
        )  # after panel.css
    assert link not in W.md_page('t', 'a/r1', None, '/run/a/r1/') and 'run-page.css' not in W.PANEL_HEAD


def test_the_top_row_holds_run_actions_and_the_evaluation_box():
    pg = (
        '<!doctype html><html><head></head><body><header class="top">h</header><main id="main"><section class="ship" '
        'aria-labelledby="ship-h">s</section><p>rest</p></main></body></html>'
    )
    out = W.with_panel(pg, 'a/b', first={'run': {}, 'setup': []})
    i = out.find('<div class="toprow">')
    assert i > out.find('<main id="main">') and i < out.find('aria-labelledby="ship-h"')
    row = out[i : out.find('</div>\n', out.find('id="pdfrem-checks"'))]
    assert row.find('<div id="pdfrem-panel" data-strip="card"') < row.find('<div id="pdfrem-checks" data-run="a/b">')
    assert out.count('id="pdfrem-panel"') == 1 and out.count('id="pdfrem-checks"') == 1


def test_the_evaluation_page_links_to_deferred_and_the_report_has_it(tmp_path):
    """B2: the evaluation page's "needs a person" item links to "Deferred" in the report, by the id the report writes."""
    _, h = page(tmp_path, rec())
    assert '<h2 id="other-h">Deferred <span class="cnt">(' in h
    from lib import evidence as V

    src = read(WEB, 'manualpage.py')
    assert (
        V.DEFERRED == 'other-h'
        and """#{E(it["section"])}">"{"Deferred" if it["section"] == V.DEFERRED else "Text Contrast"}" in the report</a>"""
        in src
    )


def test_the_evaluation_warning_can_be_dismissed_for_the_visit():
    js = read(WEB, 'panel.js')
    assert 'aria-label="Dismiss this message" title="Dismiss this message"' in js
    assert (
        "warnGone = p.querySelector('.warn-text').textContent; p.hidden = true;" in js
        and "($('pp-mc-open') || $('pp-mc-h')).focus();" in js
    )


def test_the_app_names_only_the_buttons_it_shows():
    """B5 (review 02 M6): pp-apply's step reads only "Apply Session N" ("Try again" keeps the file's sentence); the record
    button is named under "Available Downloads"; with no button shown the standalone sentence stays."""
    js = read(WEB, 'panel.js')
    assert 'apply: /^Apply Session \\d+$/' in js
    assert (
        '/^Tag the listed (.+?), or mark (it|them) as decoration/' in js
        and "', or mark ' + m[2] + ' as decoration," in js
    )  # review 06 R3
    assert 'select "Download the record (ZIP)" under "Available Downloads"' in js
    assert (
        '? \'select "Bring back an edited PDF" under "Run Actions".\' : \'bring the edited PDF back to this run.\');'
        in js
    )
    assert 'appSentence(p.dataset.step, p.dataset.orig, all) || p.dataset.orig' in js
    assert (
        "document.addEventListener('DOMContentLoaded', () => { appSteps(); if (st && !WAITING) renderStrip(st); });"
        in js
    )
    for k in TD.STANDALONE:  # every key the page writes has a case or a same-words note
        assert f"'{k}'" in js


# ---------------------------------------------------------------- Deferred topic buttons, search and folds (#223 proposal 12 + review 13 P3/P6/P7/P8)
def test_deferred_topic_buttons_search_and_folds_markup(tmp_path):
    from lib import topics as TP, sections as S

    R = tmp_path / 'run'
    R.mkdir()
    rec_ = {
        'document': {'file': 'b.pdf', 'pages': 10},
        'workorder': {
            'deferrals': [
                {'what': 'Check the heading levels', 'topic': 'Headings and Contents', 'pages': [2]},
                {'what': 'Legacy deferral without topic', 'pages': [3]},
            ]
        },
        'apply': {
            'deferred': [
                {'what': f'text rule "rh {i}" matched no text on PDF {i + 1}', 'page': i + 1} for i in range(3)
            ]
        },
        'sections': [
            {
                'title': 'Automated Checks',
                'level': 2,
                'anchor': 'automated-checks',
                'key': 'automated-checks',
                'items': [],
            },
            {
                'title': '1. Deferred by the executor',
                'level': 3,
                'anchor': '1-deferred-by-the-executor',
                'key': 'deferred-by-the-executor',
                'items': [],
            },
            {
                'title': '2. Deferred by the AI',
                'level': 3,
                'anchor': '2-deferred-by-the-ai',
                'key': 'deferred-by-the-ai',
                'items': [],
            },
        ],
        'sections_version': S.VERSION,
    }
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    (R / 'review.md').write_text('# b\n\n## Automated Checks\n', encoding='utf-8')
    out = tmp_path / 'page.html'
    H.review_html(str(R), out=str(out))
    h = out.read_text(encoding='utf-8')
    assert (
        '<h2 id="other-h">Deferred <span class="cnt">(5)</span></h2>' in h
    )  # P6: 3 grouped text rules + 2 AI = 5 findings
    assert '<label for="defq">Search<span class="vh"> Deferred</span></label> <input type="search" id="defq">' in h
    assert '<div class="topics" role="group" aria-label="Filter by Category" hidden id="topicbox">' in h
    assert 'aria-pressed="true" data-topic="" data-label="All">All (5)</button>' in h
    for t_ in TP.TOPICS:  # all 10 always shown, with (0) when empty
        assert f'data-topic="{TP.SLUGS[t_]}"' in h and f'>{TP.display(t_)} (' in h
    assert (
        '>Running Heads and Page Numbers (3)</button>' in h
        and '>Headings and Contents (1)</button>' in h
        and '>Links (0)</button>' in h
    )
    assert '>Other (1)</button>' in h  # shown because 1 legacy deferral landed there
    assert re.search(
        r'3 running heads or feet not found:<br><span class="note">[^<]+</span><ul class="grouped">', h
    )  # what to do, once above the list (#227)
    assert 'details class="folded"' not in h  # round 20 item 5: no fold-out
    assert 'data-count="3"' in h and 'disabled' not in h.split('<select id="kind">')[1].split('</select>')[0]
    assert 'class="found' not in h.split('id="other-h"')[1].split('id="rec-h"')[0]  # P7: one live region (#shown) only
    # each row's category, as its button names it, is the pill; its source is on its own line right below (Patrick, 2026-12-23)
    t = h[h.index('<table id="issues">') :]
    t = t[: t.index('</table>')]
    assert '<th scope="col">Category</th>' in t and '>Source</th>' not in t
    assert re.findall(r'<td><span class="tag">([^<]+)</span><span class="src (\w+)">([^<]+)</span></td>', t) == [
        ('Headings and Contents', 'ai', 'Deferred by the AI'),
        ('Running Heads and Page Numbers', 'executor', 'Deferred by the pipeline'),
        ('Other', 'ai', 'Deferred by the AI'),
    ]
    pill = re.search(r'#main #issues \.tag \{([^}]*)\}', H._css('report-page.css')).group(
        1
    )  # a long category wraps, its lines joined
    assert all(
        x in pill.split(';')
        for x in (
            'display:inline',
            'white-space:normal',
            'box-decoration-break:clone',
            '-webkit-box-decoration-break:clone',
            'padding:2.5px 6px',
        )
    )
    assert '#main #issues .tag::before {content:"";' in H._css(
        'report-page.css'
    )  # no notch on the left where two lines meet
    rule = re.search(r'#main #issues \.src \{([^}]*)\}', H._css('report-page.css')).group(1)
    assert all(
        x in rule
        for x in ('display:block', 'margin-top:4px', 'font-size:13px', 'font-style:italic', 'color:var(--muted)')
    )
    # Without any "Other" findings, the Other button is not drawn
    rec_['workorder']['deferrals'].pop()
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    H.review_html(str(R), out=str(out))
    h2 = out.read_text(encoding='utf-8')
    assert 'data-topic="other"' not in h2 and 'All (4)</button>' in h2


def test_deferred_rows_stay_together_by_topic_in_the_buttons_order(tmp_path):
    """Patrick, 2026-12-23: one topic's rows are never split by source; within a topic, the automated checks come before the
    executor's findings, and those before the AI's."""
    from lib import sections as S

    R = tmp_path / 'run'
    R.mkdir()
    rec_ = {
        'document': {'file': 'b.pdf', 'pages': 10},
        'workorder': {
            'deferrals': [
                {'what': 'No topic given', 'pages': [3]},
                {'what': 'The chart needs a longer description', 'topic': 'Figures and Alt Text', 'pages': [4]},
                {'what': 'Check the heading levels', 'topic': 'Headings and Contents', 'pages': [2]},
            ]
        },
        'apply': {'deferred': [{'what': 'caption', 'page': 5}]},
        'sections': [
            {
                'title': 'Automated Checks',
                'level': 2,
                'anchor': 'automated-checks',
                'key': 'automated-checks',
                'items': [
                    {
                        'id': 'chk-0',
                        'kind': 'row',
                        'text': '| Work order reviewed by a person before it was applied | CHECK | not reviewed |',
                    },
                    {
                        'id': 'chk-1',
                        'kind': 'row',
                        'text': '| Figures: none with empty or placeholder alt | CHECK | 3 figures have no alt text |',
                    },
                ],
            },
            {
                'title': '1. Deferred by the executor',
                'level': 3,
                'anchor': '1-deferred-by-the-executor',
                'key': 'deferred-by-the-executor',
                'items': [],
            },
            {
                'title': '2. Deferred by the AI',
                'level': 3,
                'anchor': '2-deferred-by-the-ai',
                'key': 'deferred-by-the-ai',
                'items': [],
            },
        ],
        'sections_version': S.VERSION,
    }
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    (R / 'review.md').write_text('# b\n\n## Automated Checks\n', encoding='utf-8')
    out = tmp_path / 'page.html'
    H.review_html(str(R), out=str(out))
    h = out.read_text(encoding='utf-8')
    rows = re.findall(r'<tr data-kind="(\w+)" data-topic="([\w-]+)"', h)
    buttons = [b for b in re.findall(r'data-topic="([\w-]*)" data-label=', h) if b]
    topics = [t for _, t in rows]
    assert topics == sorted(topics, key=buttons.index) and len(set(topics)) < len(topics)
    kinds = [k for k, t in rows if t == 'figures']
    assert {'check', 'ai'} <= set(kinds) and kinds == sorted(
        kinds, key=['safety', 'ship', 'check', 'executor', 'ai'].index
    ), rows


def test_by_source_counts_match_listed_findings_on_grouped_exec_and_vera_dedupe(tmp_path):
    """Review 15 M1 + round 20 item 3 (survey 4): glance.needs_person, summary.html, review.html intro, by-source line,
    Deferred (N), All (N) and topic buttons all report the exact same total."""
    from lib import sections as S

    R = tmp_path / 'run'
    R.mkdir()
    rec_ = {
        'document': {'file': 'b.pdf', 'pages': 50},
        'workorder': {
            'deferrals': [{'what': 'Check the heading levels', 'topic': 'Headings and Contents', 'pages': [2]}]
        },
        'apply': {'deferred': [{'what': 'caption', 'page': p} for p in (10, 20, 30, 40)]},
        'verapdf': {
            'before': {
                'ok': True,
                'totals': {'wcag_failed_rules': 1, 'wcag_failed_checks': 3},
                'rules': [{'id': '7.3-1', 'failed': 3, 'scope': 'wcag', 'description': 'Figures without alt text'}],
            },
            'after': {
                'ok': True,
                'totals': {'wcag_failed_rules': 1, 'wcag_failed_checks': 3},
                'rules': [{'id': '7.3-1', 'failed': 3, 'scope': 'wcag', 'description': 'Figures without alt text'}],
            },
        },
        'sections': [
            {
                'title': 'Automated Checks',
                'level': 2,
                'anchor': 'automated-checks',
                'key': 'automated-checks',
                'items': [
                    {
                        'id': 'chk-0',
                        'kind': 'row',
                        'text': '| veraPDF WCAG 2.2 (machine): no WCAG failures | CHECK | 1 rule (3 checks) |',
                    },
                    {
                        'id': 'chk-1',
                        'kind': 'row',
                        'text': '| Figures: none with empty or placeholder alt | CHECK | 3 figures have no alt text |',
                    },
                    {
                        'id': 'chk-2',
                        'kind': 'row',
                        'text': '| Work order reviewed by a person before it was applied | CHECK | not reviewed |',
                    },
                ],
            },
            {
                'title': '1. Deferred by the executor',
                'level': 3,
                'anchor': '1-deferred-by-the-executor',
                'key': 'deferred-by-the-executor',
                'items': [],
            },
            {
                'title': '2. Deferred by the AI',
                'level': 3,
                'anchor': '2-deferred-by-the-ai',
                'key': 'deferred-by-the-ai',
                'items': [],
            },
        ],
        'sections_version': S.VERSION,
    }
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    (R / 'review.md').write_text('# b\n\n## Automated Checks\n', encoding='utf-8')
    out = tmp_path / 'page.html'
    H.review_html(str(R), out=str(out))
    h = out.read_text(encoding='utf-8')
    g = H.glance_of(str(R), rec_)
    # Reconciled total: 1 AI + 1 executor (caption x4 grouped) + 2 checks (7.3-1 deduped from Figures + Work order) = 4
    assert g['needs_person'] == {'total': 4, 'ai_deferrals': 1, 'executor_deferrals': 1, 'check_rows': 2}
    # Page lists: 1 under To-Do (linked below), 3 under Deferred -> 4 total
    assert 'What Needs a Person: 4 findings (1 linked below, 3 under "Deferred").' in h
    assert '<h2 id="other-h">Deferred <span class="cnt">(3)</span></h2>' in h
    assert '>All (3)</button>' in h
    assert (
        'Deferred, by source: 1 deferred by the AI · 1 deferred by the pipeline · '
        '1 automated check (also 1 under "To-Do"; 4 in all)'
    ) in h
    # Topic buttons sum to Deferred (3)
    btn_counts = [int(n) for n in re.findall(r'data-topic="[a-z]+"[^>]*>[^<]+\((\d+)\)</button>', h)]
    assert sum(btn_counts) == 3


def test_deferred_filter_js_buttons_dropdown_search_and_inline_groups(tmp_path):
    """Run report_html.py's own Deferred filter JS in node/jsc: empty topic, ANDing, counts, debounced search, inline groups (>5 overflow)."""
    import subprocess
    from test_dates import js_runner, js_file_cmd

    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    src = read(HERE, '..', 'report_html.py')
    a = src.index("  var t = document.getElementById('issues')")
    b = src.index('  // the page strip:', a)
    snippet = src[a:b]
    harness = (
        r"""
var timers = [], nextId = 1;
function setTimeout(fn, ms) { var id = nextId++; timers.push({id: id, fn: fn, ms: ms}); return id; }
function clearTimeout(id) { timers = timers.filter(function (x) { return x.id !== id; }); }
function flushTimers() { var t = timers.slice(); timers = []; t.forEach(function (x) { x.fn(); }); }
function fitTables() {}
function makeEl(tag, attrs, text) {
  var listeners = {};
  var el = {
    tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs || {}), hidden: false, value: '', textContent: text || '',
    children: [], cells: [], options: [], selectedIndex: 0, parentNode: null,
    getAttribute: function (k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    setAttribute: function (k, v) { this.attrs[k] = String(v); },
    removeAttribute: function (k) { delete this.attrs[k]; },
    addEventListener: function (ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    fire: function (ev) { (listeners[ev] || []).forEach(function (fn) { fn(); }); },
    querySelector: function (sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll: function (sel) {
      var out = [];
      function walk(n) {
        (n.children || []).forEach(function (c) {
          var cls = c.getAttribute('class') || '';
          if ((sel === 'tr[data-kind]' && c.tagName === 'TR' && c.getAttribute('data-kind')) ||
              (sel === 'button[data-topic]' && c.tagName === 'BUTTON' && c.getAttribute('data-topic') !== null) ||
              (sel === 'ul.grouped' && c.tagName === 'UL' && cls === 'grouped') ||
              (sel === 'ul.grouped > li' && c.tagName === 'LI' && c.parentNode && c.parentNode.getAttribute('class') === 'grouped') ||
              (sel === '.more-link' && cls === 'more-link') ||
              (sel === 'li' && c.tagName === 'LI')) out.push(c);
          walk(c);
        });
      }
      walk(this); return out;
    },
    cloneNode: function () {
      var cp = makeEl(this.tagName, this.attrs, this._txt);
      cp.children = this.children.map(function (c) { var cc = c.cloneNode(true); cc.parentNode = cp; return cc; });
      return cp;
    },
    remove: function () {
      if (this.parentNode) {
        var i = this.parentNode.children.indexOf(this);
        if (i >= 0) this.parentNode.children.splice(i, 1);
      }
    }
  };
  Object.defineProperty(el, 'textContent', {
    get: function () {
      if (!this.children.length) return this._txt || '';
      return (this._txt || '') + this.children.map(function (c) { return c.textContent; }).join('');
    },
    set: function (v) { this._txt = String(v); }
  });
  el._txt = text || '';
  return el;
}
function mkRow(kind, topic, count, summary, items, pages) {
  var tr = makeEl('tr', {'data-kind': kind, 'data-topic': topic, 'data-count': String(count)});
  var td0 = makeEl('td', {}, summary);
  if (items) {
    var ul = makeEl('ul', {'class': 'grouped'}, ''); ul.parentNode = td0;
    items.forEach(function (o, idx) {
      var li = makeEl('li', idx >= 5 ? {'data-overflow': '1'} : {}, o);
      if (idx >= 5) li.hidden = true;
      li.parentNode = ul; ul.children.push(li);
    });
    td0.children.push(ul);
    if (items.length > 5) {
      var ml = makeEl('p', {'class': 'more-link'}, 'and ' + (items.length - 5) + ' more');
      ml.parentNode = td0; td0.children.push(ml);
    }
  }
  var td1 = makeEl('td', {}, kind), td2 = makeEl('td', {}, pages), td3 = makeEl('td', {}, 'Details');
  tr.cells = [td0, td1, td2, td3]; tr.children = [td0, td1, td2, td3];
  return tr;
}
var issues = makeEl('table', {id: 'issues'});
var items7 = ['"rh: Conclusion" on PDF 2', '"rh: B" on PDF 3', '"rh: C" on PDF 4', '"rh: D" on PDF 5', '"rh: E" on PDF 6', '"rh: F" on PDF 7', '"rh: DeepItem" on PDF 8'];
var r1 = mkRow('executor', 'furniture', 7, '7 running heads were not hidden:', items7, 'PDF 2–8');
var r2 = mkRow('ai', 'headings', 1, 'Check Conclusion heading levels', null, 'PDF 5');
issues.children = [r1, r2];
var filterbox = makeEl('div', {id: 'filterbox'}); filterbox.hidden = true;
var topicbox = makeEl('div', {id: 'topicbox'}); topicbox.hidden = true;
var bAll = makeEl('button', {'data-topic': '', 'data-label': 'All', 'aria-pressed': 'true'}, 'All (8)');
var bFurn = makeEl('button', {'data-topic': 'furniture', 'data-label': 'Running Heads and Page Numbers', 'aria-pressed': 'false'}, 'Running Heads and Page Numbers (7)');
var bLinks = makeEl('button', {'data-topic': 'links', 'data-label': 'Links', 'aria-pressed': 'false'}, 'Links (0)');
topicbox.children = [bAll, bFurn, bLinks];
var sel = makeEl('select', {id: 'kind'});
var oAll = makeEl('option', {'data-label': 'All sources'}, 'All sources (8)'); oAll.value = '';
var oEx = makeEl('option', {'data-label': 'Deferred by the executor'}, 'Deferred by the executor (7)'); oEx.value = 'executor';
var oAi = makeEl('option', {'data-label': 'Deferred by the AI'}, 'Deferred by the AI (1)'); oAi.value = 'ai';
sel.options = [oAll, oEx, oAi]; sel.value = ''; sel.selectedIndex = 0;
var q = makeEl('input', {id: 'defq'}); q.value = '';
var shown = makeEl('span', {id: 'shown'});
var empty = makeEl('p', {id: 'defempty'}); empty.hidden = true;
var wrap = makeEl('div', {id: 'isswrap'});
var byId = {issues: issues, filterbox: filterbox, topicbox: topicbox, kind: sel, defq: q, shown: shown, defempty: empty, isswrap: wrap};
var document = {getElementById: function (id) { return byId[id] || null; }};
"""
        + snippet
        + r"""
var res = {};
// 1. Press empty topic "Links (0)"
bLinks.fire('click');
res.emptyTopic = {pressed: bLinks.getAttribute('aria-pressed'), allPressed: bAll.getAttribute('aria-pressed'),
  emptyHidden: empty.hidden, emptyText: empty.textContent, wrapHidden: wrap.hidden,
  optAll: oAll.textContent, optEx: oEx.textContent, optAi: oAi.textContent, shown: shown.textContent};
// 2. Press "Running Heads and Page Numbers (7)" -> counts findings (7), AI option enabled with (0)
bFurn.fire('click');
res.furn = {shown: shown.textContent, optEx: oEx.textContent, optAi: oAi.textContent, r1Hidden: r1.hidden, r2Hidden: r2.hidden};
// 3. AND with source "Deferred by the AI" -> 0 findings
sel.value = 'ai'; sel.selectedIndex = 2; sel.fire('change');
res.furnAi = {emptyText: empty.textContent, wrapHidden: wrap.hidden, shown: shown.textContent};
// 4. Reset to All + All sources, search "conclusion" (dakine case: 1 of 7 items + 1 other finding -> 2 findings shown)
sel.value = ''; sel.selectedIndex = 0; bAll.fire('click');
q.value = 'conclusion'; q.fire('input');
var lis = r1.querySelectorAll('ul.grouped > li');
res.searchBeforeTimer = {r1Hidden: r1.hidden, r2Hidden: r2.hidden, li0Hidden: lis[0].hidden, li1Hidden: lis[1].hidden,
  moreHidden: r1.querySelector('.more-link').hidden, shownBefore: shown.textContent, pendingTimers: timers.length};
flushTimers();
res.searchAfterTimer = {shownAfter: shown.textContent};
// 4b. Search matching item #7 (past the first 5 overflow cutoff!) -> shown directly, count=1
q.value = 'DeepItem'; q.fire('input'); flushTimers();
res.searchOverflow = {r1Hidden: r1.hidden, r2Hidden: r2.hidden, li6Hidden: lis[6].hidden, li0Hidden: lis[0].hidden,
  moreHidden: r1.querySelector('.more-link').hidden, shown: shown.textContent};
// 5. Clear search -> first 5 visible, overflow hidden again, .more-link restored, full count restored
q.value = ''; q.fire('input'); flushTimers();
res.cleared = {li0Hidden: lis[0].hidden, li5Hidden: lis[5].hidden, li6Hidden: lis[6].hidden,
  moreHidden: r1.querySelector('.more-link').hidden, r2Hidden: r2.hidden, shown: shown.textContent};
(typeof print === 'function' ? print : console.log)(JSON.stringify(res));
"""
    )
    out = subprocess.run(js_file_cmd(harness, tmp_path), capture_output=True, text=True, timeout=60, check=True).stdout
    r = json.loads(out)
    assert r['emptyTopic'] == {
        'pressed': 'true',
        'allPressed': 'false',
        'emptyHidden': False,
        'emptyText': 'No findings for this category.',
        'wrapHidden': True,
        'optAll': 'All sources (0)',
        'optEx': 'Deferred by the executor (0)',
        'optAi': 'Deferred by the AI (0)',
        'shown': '0 findings shown: Links',
    }
    assert r['furn'] == {
        'shown': '7 findings shown: Running Heads and Page Numbers',
        'optEx': 'Deferred by the executor (7)',
        'optAi': 'Deferred by the AI (0)',
        'r1Hidden': False,
        'r2Hidden': True,
    }
    assert r['furnAi'] == {
        'emptyText': 'No findings for this category and source.',
        'wrapHidden': True,
        'shown': '0 findings shown: Running Heads and Page Numbers, Deferred by the AI',
    }
    assert r['searchBeforeTimer'] == {
        'r1Hidden': False,
        'r2Hidden': False,
        'li0Hidden': False,
        'li1Hidden': True,
        'moreHidden': True,
        'shownBefore': '8 findings shown',
        'pendingTimers': 1,
    }
    assert r['searchAfterTimer']['shownAfter'] == '2 findings shown: search "conclusion"'
    assert r['searchOverflow'] == {
        'r1Hidden': False,
        'r2Hidden': True,
        'li6Hidden': False,
        'li0Hidden': True,
        'moreHidden': True,
        'shown': '1 finding shown: search "DeepItem"',
    }
    assert r['cleared'] == {
        'li0Hidden': False,
        'li5Hidden': True,
        'li6Hidden': True,
        'moreHidden': False,
        'r2Hidden': False,
        'shown': '8 findings shown',
    }


# ---------------------------------------------------------------- Round 20: survey 1, 2, 3, 4, 7, 10
def test_tie_never_pulls_ai_or_executor_ocr_findings_into_to_do(tmp_path):
    """Survey 10: tie() accepts only safety/ship/check findings, never ai or executor deferrals starting with 'OCR text'."""
    from lib import sections as S

    R = tmp_path / 'run'
    R.mkdir()
    rec_ = {
        'document': {'file': 'b.pdf', 'pages': 10},
        'workorder': {
            'deferrals': [
                {
                    'what': 'OCR text layer quality: romanizations with tone marks are dropped',
                    'topic': 'OCR and Text',
                    'pages': [1, 2],
                },
            ]
        },
        'apply': {
            'deferred': [
                {'what': 'OCR text note from executor', 'pages': [3]},
            ]
        },
        'sections': [
            {
                'title': 'Automated Checks',
                'level': 2,
                'anchor': 'automated-checks',
                'key': 'automated-checks',
                'items': [],
            },
            {
                'title': '1. Deferred by the executor',
                'level': 3,
                'anchor': '1-deferred-by-the-executor',
                'key': 'deferred-by-the-executor',
                'items': [],
            },
            {
                'title': '2. Deferred by the AI',
                'level': 3,
                'anchor': '2-deferred-by-the-ai',
                'key': 'deferred-by-the-ai',
                'items': [],
            },
        ],
        'sections_version': S.VERSION,
    }
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    (R / 'review.md').write_text('# b\n\n## Automated Checks\n', encoding='utf-8')
    H.review_html(str(R))
    h = read(R, 'review.html')
    todo_sec = h[h.find('id="iss-h"') : h.find('id="other-h"')]
    def_sec = h[h.find('id="other-h"') : h.find('id="rec-h"')]
    assert 'OCR text layer quality' not in todo_sec
    assert 'OCR text layer quality' in def_sec
    assert '<h2 id="other-h">Deferred <span class="cnt">(2)</span></h2>' in h


def test_failing_checks_use_failure_wording_pages_grouping_and_dedupe(tmp_path):
    """Survey 1, 2, 3, 6, 7: failure wording, known pages, grouped repeats, singular '1 figure', plain words, doc-root dedupe."""
    from lib import glance as G, sections as S

    # Every check name in survey 1 has a failure wording distinct from passing assertions
    for nm in (
        'No link whose only text is a URL',
        'Headings: none empty, very long or repeated in a row (2.4.6)',
        'Headings: no skipped levels',
        'One Document root',
        'Fonts: embedded and mapped to Unicode',
        'Every caption grouped with its figure',
        'No paragraph holding only figures',
        'CJK text not in the layer (checklist 3.7)',
        'OCR text added where pages had none (checklist 3.1)',
        'CJK page readings: a person who reads the language checked each page read by the AI',
        'Page readings: a person who reads Hawaiian checked each page read by the AI',
        'Text outside the visible page area marked as decoration',
        'Alt text: none like a file name or repeated on many figures (1.1.1)',
        'Private-use characters (checklist 3.6)',
        'Characters with no Unicode value (checklist 3.6)',
        'Link text: none like "click here" (2.4.4)',
        'Tables: every table has header cells (1.3.1)',
    ):
        assert nm in G.FAIL_LABEL
    assert '7.20-2' in G.SHORT
    rec_ = {
        'document': {'file': 'b.pdf', 'pages': 80},
        'apply': {
            'deferred': [{'what': 'elements still outside the Document', 'why': 'root has extra tags'}],
            'page_readings': [{'page': 1, 'kind': 'cjk'}, {'page': 2, 'kind': 'cjk'}],
            'offpage': {'left': [{'page': 14}]},
        },
        'verify': {
            'tree': {'root_children': {'Document': 1, 'Index': 42, 'Link': 5}},
            'headings': {'counts': {'H2': 2, 'H4': 1}, 'skipped_levels': [[2, 4]], 'skipped_level_pages': [12]},
            'structure': {
                'captions_not_grouped': [{'page': 75}, {'page': 75}],
                'paragraphs_holding_only_figures': [{'page': 38, 'figures': 1, 'tag': 'CAP'}],
                'links_url_only': [{'page': 4}],
            },
            'private_use_chars': {'count': 3, 'pages': [9, 10]},
            'wcag': {
                'headings': {'empty': [], 'long': [], 'repeated': [{'page': 65, 'text': 'CONVERSATION'}]},
                'alt_text': {'flagged': 1, 'examples': [{'page': 22, 'alt': 'img.jpg', 'why': 'file name'}]},
                'links_generic': [{'page': 31}],
                'tables_without_header': [{'page': 44}],
            },
        },
        'sections': [
            {
                'title': 'Automated Checks',
                'level': 2,
                'anchor': 'automated-checks',
                'key': 'automated-checks',
                'items': [
                    {
                        'id': 'c1',
                        'kind': 'row',
                        'text': '| Figures: none below 150 ppi | CHECK | 2 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 71; 96 ppi on PDF 71 |',
                    },
                    {'id': 'c2', 'kind': 'row', 'text': '| No link whose only text is a URL | CHECK | 1: PDF 4 |'},
                    {
                        'id': 'c3',
                        'kind': 'row',
                        'text': '| Headings: none empty, very long or repeated in a row (2.4.6) | CHECK | 1 repeated |',
                    },
                    {'id': 'c4', 'kind': 'row', 'text': '| Headings: no skipped levels | CHECK | H2 2 · H4 1 |'},
                    {'id': 'c5', 'kind': 'row', 'text': '| One Document root | CHECK | Document 1, Index 42, Link 5 |'},
                    {
                        'id': 'c6',
                        'kind': 'row',
                        'text': '| Fonts: embedded and mapped to Unicode | CHECK | 0 not embedded · 1 without ToUnicode |',
                    },
                    {
                        'id': 'c7',
                        'kind': 'row',
                        'text': '| Every caption grouped with its figure | CHECK | PDF 75 (printed 62) (caption inside root), PDF 75 (printed 62) (caption inside root) |',
                    },
                    {
                        'id': 'c8',
                        'kind': 'row',
                        'text': '| No paragraph holding only figures | CHECK | PDF 38 (printed 15) (1 figures in CAP) |',
                    },
                    {
                        'id': 'c9',
                        'kind': 'row',
                        'text': '| CJK page readings: a person who reads the language checked each page read by the AI | CHECK | 2 of 2 read |',
                    },
                    {
                        'id': 'c10',
                        'kind': 'row',
                        'text': '| Text outside the visible page area marked as decoration | CHECK | 1 left as they are |',
                    },
                    {
                        'id': 'c11',
                        'kind': 'row',
                        'text': '| Private-use characters (checklist 3.6) | CHECK | 3 read-aloud characters on 2 pages |',
                    },
                    {
                        'id': 'c12',
                        'kind': 'row',
                        'text': '| Alt text: none like a file name or repeated on many figures (1.1.1) | CHECK | 1 flagged |',
                    },
                ],
            }
        ],
        'sections_version': S.VERSION,
    }
    g = G.glance(rec_, '# b\n\n## Automated Checks\n', sections=rec_['sections'])

    def find_iss(sub):
        hits = [x for x in g['issues'] if sub in x['text']]
        assert hits, f'{sub!r} not found in {[x["text"] for x in g["issues"]]}'
        return hits[0]

    assert (
        '2 figures at 96 ppi on PDF 71' in find_iss('below 150 pixels per inch (ppi)')['text']
    )  # the abbreviation is explained where it first stands
    assert find_iss('web address')['text'] == '1 link whose only text is a web address (PDF 4)'
    assert find_iss('1 heading repeated in a row')['pages'] == [65]
    assert find_iss('H2 to H4 on PDF 12')['pages'] == [12]
    assert "Elements outside the document's main container: 47 elements" in find_iss('main container')['text']
    assert not any(x['kind'] == 'executor' and 'outside the Document' in x['text'] for x in g['issues'])  # deduped
    fnt = find_iss('without a character-to-text map')
    assert 'ToUnicode' not in fnt['text']
    cap = find_iss('PDF 75 (printed 62): 2 captions')
    assert 'caption inside' not in cap['text']
    assert '1 figure in CAP' in find_iss('Paragraphs holding only figures')['text']
    cjk = find_iss('Chinese, Japanese or Korean pages: a person who reads the language has not checked them yet')
    assert cjk['pages'] == [1, 2]
    assert find_iss('Text outside the visible page area')['pages'] == [14]
    assert find_iss('Private-use characters')['pages'] == [9, 10]
    assert find_iss('Alt text looks like a file name')['pages'] == [22]


def test_totals_match_between_glance_summary_and_review_html_including_real_runs(tmp_path):
    """Survey 4: review.md (glance.needs_person), summary.html and review.html all report the exact same total."""
    from lib import glance as G

    # Real runs if present on disk (sands, hawaii3, dakine)
    root = os.path.dirname(os.path.dirname(HERE))
    for rel in (
        'runs/batches/r223v15-g3/sands',
        'runs/223-report-page/seed15/hawaii3',
        'runs/223-report-page/dakine_v15_paid',
    ):
        rp = os.path.join(root, rel)
        if not os.path.isfile(os.path.join(rp, 'record.json')):
            continue
        with open(os.path.join(rp, 'record.json'), encoding='utf-8') as f:
            rec_ = json.load(f)
        md = read(rp, 'review.md')
        g = G.glance(rec_, md, sections=rec_.get('sections'))
        out_p = tmp_path / (os.path.basename(rel) + '.html')
        tmp_run = tmp_path / os.path.basename(rel)
        tmp_run.mkdir()
        (tmp_run / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
        (tmp_run / 'review.md').write_text(md, encoding='utf-8')
        H.review_html(str(tmp_run), out=str(out_p))
        h = out_p.read_text(encoding='utf-8')
        n = g['needs_person']['total']
        assert f'What Needs a Person: {n} finding' in h, (rel, n)
        assert len(g['issues']) + len(g.get('unplaced') or []) == n, (rel, n)


def test_round22_wording_fixes_l1_l2_l5_and_7202():
    """Round 22 L1, L2, L5, and 7.20-2 wording fixes."""
    from lib import glance as G, topics as TP

    # L1: space before '·' preserved when grouping low-res entries
    raw = (
        '2 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 71; 96 ppi on PDF 71 · a person checks the scans'
    )
    got = G._group_low_res_det(raw)
    assert (
        got
        == '2 figures below 150 ppi, likely to look blurry: 2 figures at 96 ppi on PDF 71 · a person checks the scans'
    )
    # L2: leading 'running head' stripped in _plain_exec and short_item; empty label drops quotes
    assert (
        G._plain_exec('text rule "running head, acknowledgments" matched no text on PDF 8–17')
        == 'Running head "acknowledgments" not found on PDF 8–17'
    )
    assert (
        G._plain_exec('running head "running head: preface" was not hidden on PDF 2–4')
        == 'Running head "preface" not found on PDF 2–4'
    )
    assert (
        G._plain_exec('text rule "running head" matched no text on PDF 8–17') == 'Running heads not found on PDF 8–17'
    )
    assert G._plain_exec('text rule "running head" hid nothing on PDF 8–17') == 'Running heads left visible on PDF 8–17'
    for t in (
        'Running heads not found',
        'Running heads left visible',
        'running heads were not hidden',
        'running heads could not be hidden',
    ):  # the page's words (#227) and the log's
        assert TP.for_exec(f'{t} on PDF 8–17', strict=True) == 'Page Furniture'
    assert (
        TP.short_item('text_rule_none', 'running head "running head, acknowledgments" was not hidden on PDF 8–17')
        == '"acknowledgments" on PDF 8–17'
    )
    assert TP.short_item('text_rule_none', 'running heads were not hidden on PDF 8–17') == 'running heads on PDF 8–17'
    # L5 & 7.20-2
    assert (
        G.FAIL_LABEL['Headings: exactly one H1 (the title)']
        == "The document doesn't have exactly one top-level heading"
    )
    assert (
        G.SHORT['7.20-2'] == 'Graphics or text reused in several places that claim one place in the tag tree'
    )  # 172r item 10: what the rule tests
    assert 'Form XObjects' not in G.SHORT['7.20-2']


def test_deferral_page_range_in_glance_report_and_html(tmp_path):
    """#223 round 22 L6: deferral page_range renders as 'PDF 289–333' (with printed labels) while old pages-only deferrals stay unchanged."""
    from lib import glance as G

    labels = {289: '279', 333: '323', 16: '6', 18: '8'}
    assert G.page_range_text(289, 333, labels) == 'PDF 289–333 (printed 279–323)'
    assert G.page_range_text(289, 333, {}) == 'PDF 289–333'
    assert G.page_range_text(16, 16, labels) == 'PDF 16 (printed 6)'
    rec = {
        'document': {'title': 'Book', 'output': 'b.pdf', 'pages': 350},
        'workorder': {
            'deferrals': [
                {'what': 'Index text garbled', 'why': 'OCR errors', 'topic': 'OCR and Text', 'page_range': [289, 333]},
                {'what': 'Legacy pair', 'why': 'old order', 'topic': 'Links', 'pages': [16, 18]},
            ]
        },
        'apply': {'applied': {}, 'deferred': []},
        'verify': {'pixel_pages_differing': [], 'text_pages_changed': []},
    }
    md = '## Automated Checks\n| Check | Result | Detail |\n|---|---|---|\n\n### 1. Deferred by the AI\n- **Index text garbled**: OCR errors [PDF 289–333 (printed 279–323)]\n- **Legacy pair**: old order [PDF 16 (printed 6), PDF 18 (printed 8)]\n'
    g = G.glance(rec, md, labels=labels)
    by_t = {x['text']: x for x in g['issues']}
    assert by_t['Index text garbled']['pages_text'] == 'PDF 289–333 (printed 279–323)'
    assert by_t['Index text garbled']['page_range'] == [289, 333]
    assert 289 in by_t['Index text garbled']['pages'] and 333 in by_t['Index text garbled']['pages']
    assert by_t['Legacy pair']['pages_text'] == 'PDF 16 (printed 6), PDF 18 (printed 8)'
    assert 'page_range' not in by_t['Legacy pair']
    # Also verify report_html turns PDF 289–333 into clickable links with non-breaking space
    linked = H.page_links('PDF 289–333 (printed 279–323)')
    assert 'href="#pg-289">PDF&nbsp;289</a>' in linked and 'href="#pg-333"' in linked and '(printed 279–323)' in linked


def test_survey23_items_1_to_5(tmp_path):
    """#223 survey 23 items 1–5: full mismatch_pages, omit 0 rejected/0 failed, running-head cleanup, PDF&nbsp;, han_need."""
    import subprocess, sys
    from lib import glance as G, topics as TP

    # Item 1 (glance): full mismatch_pages beats 20-example cap, and old records fall back to mismatch_examples
    md_lang = '## Automated Checks\n| Check | Result | Detail |\n|---|---|---|\n| Language tags hold their words | **CHECK** | 100 tags checked · 25 not matching their words or language |\n\n### 1. Language Tags\n- ok\n'
    rec_new = {
        'document': {'title': 'T', 'output': 'b.pdf', 'pages': 400},
        'workorder': {},
        'apply': {'applied': {}, 'deferred': []},
        'verify': {
            'pixel_pages_differing': [],
            'text_pages_changed': [],
            'language': {
                'all_match': False,
                'mismatches': 25,
                'mismatch_pages': [10, 20, 350, 355],
                'mismatch_examples': [{'page': 10}],
            },
        },
    }
    g_new = G.glance(rec_new, md_lang)
    assert [x['pages'] for x in g_new['issues'] if 'Language tags' in x['text']] == [[10, 20, 350, 355]]
    rec_old = {
        'document': {'title': 'T', 'output': 'b.pdf', 'pages': 400},
        'workorder': {},
        'apply': {'applied': {}, 'deferred': []},
        'verify': {
            'pixel_pages_differing': [],
            'text_pages_changed': [],
            'language': {'all_match': False, 'mismatches': 2, 'mismatch_examples': [{'page': 12}, {'page': 44}]},
        },
    }
    g_old = G.glance(rec_old, md_lang)
    assert [x['pages'] for x in g_old['issues'] if 'Language tags' in x['text']] == [[12, 44]]

    # Item 2 (glance + report.py): omit "0 rejected · 0 failed" when only language tags were unplaced (new & old records)
    md_only_old = '## Automated Checks\n| Check | Result | Detail |\n|---|---|---|\n| Executor applied every decision | **CHECK** | 0 rejected · 0 failed (listed under "Decisions not applied") · 7 language tags not placed (listed under "Language Tags") |\n\n### 1. Language Tags\n- unplaced\n'
    md_only_new = '## Automated Checks\n| Check | Result | Detail |\n|---|---|---|\n| Executor applied every decision | **CHECK** | 7 language tags not placed (listed under "Language Tags") |\n\n### 1. Language Tags\n- unplaced\n'
    md_both = '## Automated Checks\n| Check | Result | Detail |\n|---|---|---|\n| Executor applied every decision | **CHECK** | 2 rejected · 0 failed (listed under "Decisions not applied") · 1 language tag not placed (listed under "Language Tags") |\n\n### 1. Decisions not applied (2)\n- x\n'
    base_rec = {
        'document': {'title': 'T', 'output': 'b.pdf', 'pages': 5},
        'workorder': {},
        'apply': {'applied': {}, 'deferred': []},
        'verify': {'pixel_pages_differing': [], 'text_pages_changed': []},
    }
    md_only_shown = md_only_old.replace(
        '"Decisions not applied"', '"Decisions Not Applied"'
    )  # 108r L1: the name as review.md shows it
    for md_ in (md_only_old, md_only_new, md_only_shown):
        iss = G.glance(base_rec, md_)['issues']
        assert iss[0]['text'] == 'Language tags not placed: 7 language tags not placed (listed under "Language Tags")'
        assert '0 rejected' not in iss[0]['text']
        assert iss[0]['where']['title'] == 'Language Tags'
    iss_both = G.glance(base_rec, md_both)['issues']
    assert iss_both[0]['text'].startswith(
        'Work-order decisions not applied: 2 rejected · 1 language tag not placed'
    )  # no zero counts (#227)
    # Verify report.py itself emits the omitted wording when rejected==0, failed==0, lang_refused>0
    ad = tmp_path / 'a'
    ad.mkdir()
    rd = tmp_path / 'r'
    rd.mkdir()
    (ad / 'digest.json').write_text(
        json.dumps(
            {
                'source': {'file': 'b.pdf', 'sha256': '0' * 64, 'pages': 2},
                'document': {'title': 'T', 'lang': 'en'},
                'figures': [],
                'headings': [],
                'styles': [],
                'page_map': ['1|1|hi'],
                'tables': [],
                'lists': [],
            }
        ),
        encoding='utf-8',
    )
    (rd / 'workorder.json').write_text(
        json.dumps({'schema': 'workorder/0.2', 'document': {'title': 'T', 'lang': 'en'}}), encoding='utf-8'
    )
    (rd / 'run.json').write_text(json.dumps({'model': 'test', 'prompt': 'workorder_v17.md'}), encoding='utf-8')
    (rd / 'validation.json').write_text(json.dumps({'dropped': []}), encoding='utf-8')
    (rd / 'b.pdf.log.json').write_text(
        json.dumps(
            {
                'applied': [],
                'rejected': [],
                'failed': [],
                'deferred': [],
                'ok': {},
                'language_parts': {'refused': {'the page would look different': 3}},
            }
        ),
        encoding='utf-8',
    )
    (rd / 'b.pdf.verify.json').write_text(
        json.dumps(
            {
                'pixel_pages_differing': [],
                'text_pages_changed': [],
                'untagged_chars': 0,
                'untagged_objects': {'total': 0},
                'tree': {
                    'root_children': {'Document': 1},
                    'parenttree_missing': 0,
                    'parenttree_mismatched': 0,
                    'content_mcids_not_in_tree': 0,
                    'annotations_unresolved': 0,
                    'annotations_without_Contents': 0,
                    'stale_OBJRs': 0,
                    'nested_Link_in_Link': 0,
                },
                'headings': {'counts': {'H1': 1}, 'skipped_levels': []},
                'figures': {'count': 0, 'generic_or_empty': 0},
                'notes': {'count': 0, 'without_ID': 0, 'duplicate_ID': 0, 'not_in_IDTree': 0},
                'bookmarks': {'pages': 2, 'items': 0},
                'fonts': {'only_notdef': [], 'unreadable': [], 'not_embedded': [], 'no_ToUnicode': []},
                'document': {'title': 'T', 'lang': 'en'},
                'tabs_missing': {'count': 0, 'pages_with_annotations': 0},
                'no_unicode_chars': {'count': 0, 'pages': []},
                'private_use_chars': {'count': 0, 'pages': [], 'ranges': []},
                'structure': {
                    'empty_tables': [],
                    'empty_tags': 0,
                    'paragraphs_holding_only_figures': [],
                    'captions_not_grouped': [],
                    'links_url_only': [],
                },
            }
        ),
        encoding='utf-8',
    )
    (rd / 'b.pdf').write_bytes(b'%PDF-1.7\n')
    subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(HERE), 'report.py'), str(rd), str(ad), '--keep'],
        check=True,
        capture_output=True,
        text=True,
    )
    rmd = (rd / 'review.md').read_text(encoding='utf-8')
    assert (
        '| The pipeline applied every decision | **CHECK** | 3 language tags not placed (listed under "Language Tags") |'
        in rmd
    )
    # #227: pages the run knows are kept in the record: every low-resolution figure's (the row names the first 20), and where forms not found were read
    dg = json.loads((ad / 'digest.json').read_text(encoding='utf-8'))
    dg['low_resolution'] = [{'obj': n, 'page': 1 + n % 2, 'ppi': 96} for n in range(25)]
    dg['ocr_words'] = [{'text': 'moana', 'pages': [2, 1]}, {'text': 'kai', 'pages': [1]}]
    (ad / 'digest.json').write_text(json.dumps(dg), encoding='utf-8')
    lg = json.loads((rd / 'b.pdf.log.json').read_text(encoding='utf-8'))
    lg['deferred'] = [
        {
            'what': '1 OCR word forms with a reading were not found in the page text',
            'why': "drawn in a way the pipeline can't follow",
        }
    ]
    lg['ocr_words'] = {'by_form': [{'text': 'moana', 'reads': 'Moana'}, {'text': 'kai', 'reads': 'Kai', 'found': 1}]}
    (rd / 'b.pdf.log.json').write_text(json.dumps(lg), encoding='utf-8')
    subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(HERE), 'report.py'), str(rd), str(ad), '--keep'],
        check=True,
        capture_output=True,
        text=True,
    )
    rec_ = json.loads((rd / 'record.json').read_text(encoding='utf-8'))
    assert rec_['low_resolution'] == {'figures': 25, 'pages': [1, 2]} and rec_['apply']['deferred'][0]['pages'] == [
        1,
        2,
    ]
    # #227 (row 47): places read one by one are counted apart from the form's own, and each names which one on its page it is
    place = {'of': 1, 'text': 'moana', 'page': 2, 'at': [1, 2]}
    lg['deferred'] = []
    lg['ocr_words'] = {
        'by_form': [{'text': 'moana', 'reads': 'Moana', 'single_places': 2, 'unread_places': 1}],
        'by_place': [
            {**place, 'id': 3, 'nth': 1, 'reads': 'Moana', 'outcome': 'placed'},
            {**place, 'id': 4, 'nth': 2, 'reads': 'moanā', 'outcome': 'placed'},
            {**place, 'id': 5, 'nth': 3, 'reads': 'moana', 'outcome': 'no_reading', 'unread': 'w'},
        ],
    }
    (rd / 'b.pdf.log.json').write_text(json.dumps(lg), encoding='utf-8')
    ver_ = json.loads((rd / 'b.pdf.verify.json').read_text(encoding='utf-8'))
    ver_.update(
        text_pages_changed=[2],
        ocr_places={
            'logged': 3,
            'wrong': [{'id': 4, 'page': 2, 'text': 'moana', 'reads': 'moanā', 'found': 'moana', 'why': 'w'}],
            'not_told': [{'page': 1, 'id': 5}],
        },
    )
    (rd / 'b.pdf.verify.json').write_text(json.dumps(ver_), encoding='utf-8')
    subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(HERE), 'report.py'), str(rd), str(ad), '--keep'],
        check=True,
        capture_output=True,
        text=True,
    )
    rmd = (rd / 'review.md').read_text(encoding='utf-8')
    assert (
        '(1 forms, 0 places and 2 places read one by one)' in rmd
        and '2 read one by one, 1 left as the OCR read it |' in rmd
    )
    assert '"moana", number 2 of this word on the page, was read from its own crop, as "moanā".' in rmd
    assert (
        '"moana", number 3 of this word on the page, has no reading of its own.' in rmd
        and 'number 1 of this word' not in rmd
    )
    assert '1 OCR word not corrected where the scan was read: PDF 2' in rmd
    name = 'OCR words: each corrected where the scan was read'
    assert (
        f'| {name} | **CHECK** | 1 word read one by one could not be found again in the finished PDF, so a person compares it with the scan: PDF 1 |'
        in rmd
    )
    assert G.FAIL_LABEL[name] and TP.CHECK_ROWS[name] == 'OCR and Text' and name not in dict(G.SAFETY)

    # Item 3: running-head outer parens & mid/end "running head" without doubling, plus folding
    assert TP.clean_rh_label('running head (book title)') == 'book title'
    assert TP.clean_rh_label('(Yale/Pinyin part)') == 'Yale/Pinyin part'
    assert TP.clean_rh_label('((nested))') == '(nested)'
    assert TP.clean_rh_label('(a) and (b)') == '(a) and (b)'
    assert (
        TP.rh_deferred_what('page numbers in running head band', 'was not hidden', 'PDF 7–234')
        == '"page numbers in running head band" was not hidden on PDF 7–234'
    )
    assert (
        TP.rh_deferred_what('Acknowledgments running head', 'was not hidden', 'PDF 9')
        == '"Acknowledgments running head" was not hidden on PDF 9'
    )
    assert (
        TP.rh_deferred_what('running head (book title)', 'was not hidden', 'PDF 2–4')
        == 'running head "book title" was not hidden on PDF 2–4'
    )
    assert (
        G._plain_exec('running head "page numbers in running head band" was not hidden on PDF 7–234')
        == '"page numbers in running head band" not found on PDF 7–234'
    )
    assert (
        G._plain_exec('text rule "Glossary running head (with page number)" matched no text on PDF 383–386')
        == '"Glossary running head (with page number)" not found on PDF 383–386'
    )
    assert (
        TP.for_exec('"page numbers in running head band" was not hidden on PDF 7–234', strict=True) == 'Page Furniture'
    )
    assert TP.for_exec('"front matter running head" could not be hidden on PDF 9', strict=True) == 'Page Furniture'
    folded = TP.fold_issues(
        [
            {
                'kind': 'executor',
                'topic': 'Page Furniture',
                'pages': [2],
                'text': 'running head "(book title)" was not hidden on PDF 2',
            },
            {
                'kind': 'executor',
                'topic': 'Page Furniture',
                'pages': [9],
                'text': '"Acknowledgments running head" was not hidden on PDF 9',
            },
            {
                'kind': 'executor',
                'topic': 'Page Furniture',
                'pages': [12],
                'text': 'running heads were not hidden on PDF 12',
            },
        ]
    )
    assert len(folded) == 1 and folded[0]['folded'] is True and folded[0]['count'] == 3
    assert folded[0]['originals'] == [
        '"book title" on PDF 2',
        '"Acknowledgments running head" on PDF 9',
        'running heads on PDF 12',
    ]

    # Item 4: non-breaking space in PDF page links (single page and range) while "(printed ...)" still wraps
    assert H.page_links('PDF 55') == '<a class="pg" href="#pg-55">PDF&nbsp;55</a>'
    assert H.page_links('PDF 55 (printed 45)') == '<a class="pg" href="#pg-55">PDF&nbsp;55 (printed 45)</a>'
    assert (
        H.page_links('PDF 289–333 (printed 279–323)')
        == '<a class="pg" href="#pg-289">PDF&nbsp;289</a>–<a class="pg" href="#pg-333" aria-label="PDF 333">333</a> (printed 279–323)'
    )


@pytest.mark.parametrize(
    'why, shown',
    [
        ('the PAC 2026 result is not recorded', 'The PAC 2026 result is not recorded'),
        ('approved by kim on December 24, 2026', 'Approved by kim on December 24, 2026'),
        ('kim lee on December 24, 2026', 'kim lee on December 24, 2026'),  # a person's name, as it was typed
        ('veraPDF was not run', 'veraPDF was not run'),
        ('Every page was checked', 'Every page was checked'),
        ('5 pages', '5 pages'),
        ('ʻōlelo', 'ʻōlelo'),
        ('', ''),
    ],
)
def test_a_reason_on_its_own_line_opens_with_a_capital(why, shown):
    assert H.why_line(why) == shown
