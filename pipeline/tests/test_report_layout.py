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
    with open(os.path.join(*p), encoding='utf-8') as f: return f.read()

def page(tmp_path, record, name='b'):
    R = make_run(tmp_path, name, record)
    H.review_html(R)
    return R, read(R, 'review.html')

def h2s(h): return [re.sub(r'<[^>]+>', '', m) for m in re.findall(r'<h2[^>]*>(.*?)</h2>', h.split('<script')[0])]

def test_the_page_order_is_status_to_do_deferred_record(tmp_path):
    _, h = page(tmp_path, rec())
    assert h2s(h) == ['Ready to Ship?', 'To-Do (3)', 'Deferred (0)', 'Record']

def test_to_do_starts_with_the_safety_step_and_holds_its_finding(tmp_path):
    """A4's Not Met is the first step, with its finding tied under it; that finding is not repeated under "Deferred"."""
    _, h = page(tmp_path, rec())
    sec = h[h.find('id="iss-h"'):h.find('id="other-h"')]
    heads = [re.sub(r'<[^>]+>', '', x) for x in re.findall(r'<h3[^>]*>(.*?)</h3>', sec)]
    assert heads == ['Safety Checks: Not Met', 'Work Order Approval: Not Approved', 'Accessibility Evaluation: Not Completed']
    assert 'What Needs a Person: 1 finding. 1 under "To-Do".' in sec            # Patrick's item 4 (07)
    tied = sec[sec.find('class="group-issue tied"'):]
    assert 'All content tagged or marked as decoration' in tied.split('</ul>')[0]
    assert '<p class="do" data-step="safety:untagged">' in sec and '<p class="do" data-step="eval:do">' in sec
    rest = h[h.find('id="other-h"'):h.find('id="rec-h"')]
    assert 'Nothing is deferred.' in rest and 'All content tagged' not in rest.split('What Needs a Person, by source')[0]

def test_the_intro_says_all_are_deferred_and_deferred_has_no_extra_sentence(tmp_path):
    """Patrick's items 3 and 4 (07; review 06 R4): every finding under "Deferred" reads as one sentence; "Deferred" drops
    "These are not tied …"; the filter's count is a live region, visually hidden."""
    from test_untagged_state import SAFE
    from lib import sections as SEC
    from review import core
    R = make_run(tmp_path, 'b', rec(chars=0, objects=0))
    with open(os.path.join(R, 'record.json'), encoding='utf-8') as f: r = json.load(f)
    L = (['# Remediation Review: b.pdf', '', '## Overview', '', 'x', '', '## Automated Checks', '', '| Check | Result | Detail |', '|---|---|---|']
         + [f'| {n} | OK | x |' for n in SAFE] + ['| No empty tags | **CHECK** | 1 empty tag |', ''])
    r['sections'] = SEC.to_sections(L); core.save(os.path.join(R, 'record.json'), r)
    with open(os.path.join(R, 'review.md'), 'w', encoding='utf-8') as f: f.write('\n'.join(L))
    H.review_html(R); h = read(R, 'review.html')
    sec = h[h.find('id="iss-h"'):h.find('id="other-h"')]
    assert 'What Needs a Person: 1 finding. It is listed under "Deferred".' in sec and 'under "To-Do"' not in sec
    assert 'These are not tied to one requirement' not in h
    src = read(HERE, '..', 'report_html.py')
    assert '<span id="shown" class="vh" aria-live="polite"></span>' in src
    assert "var msg = n + (n === 1 ? ' finding' : ' findings') + ' shown' + (parts.length ? ': ' + parts.join(', ') : '');" in src

def test_the_failed_step_has_its_line_and_the_five_checks_under_it(tmp_path):
    """review 06 R1: "Failed check: …" on the grey line, then the step, then "The 5 Safety Checks" folded open under it."""
    _, h = page(tmp_path, rec(added=3))
    sec = h[h.find('id="iss-h"'):h.find('id="other-h"')]
    first = sec[sec.find('<li><h3>'):sec.find('</li><li><h3>')]
    assert '<span class="n">Safety Checks:</span> Failed</h3><p class="why">Failed check: all content tagged or decoration</p>' in first
    assert first.find('<p class="do" data-step="safety:damage">') < first.find('<summary>The 5 Safety Checks') < first.find('class="group-issue tied"')

def test_the_record_rows_in_order(tmp_path):
    _, h = page(tmp_path, rec())
    rows = re.findall(r'id="(pages-row|summary-row|review-row|secs-row|run-details)"', h)
    assert rows == ['pages-row', 'summary-row', 'review-row', 'secs-row', 'run-details']
    assert 'class="record band slate"' in h and '<div class="index">' in h

def test_a_record_made_before_sections_still_builds(tmp_path):
    R = make_run(tmp_path, 'old', rec(role=None))
    with open(os.path.join(R, 'record.json'), encoding='utf-8') as f: r = json.load(f)
    r.pop('sections', None); r.pop('sections_version', None)
    with open(os.path.join(R, 'record.json'), 'w', encoding='utf-8') as f: json.dump(r, f)
    H.review_html(R)
    h = read(R, 'review.html')
    assert h2s(h)[0] == 'Ready to Ship?' and 'Record' in h2s(h)

def test_a_page_link_opens_the_folded_pages_row():
    """B2: the strip sits in "Record"'s closed "Pages" row; goPage opens every fold around it before pinning the page."""
    src = read(HERE, '..', 'report_html.py')
    i = src.find('function goPage(c)')
    assert "for (var d = s.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;" in src[i:i + 500]

def test_unplaced_word_forms_come_right_after_the_opening_paragraph():
    it = lambda k, t: {'kind': k, 'text': t}
    items = [it('blank', ''), it('p', 'Opening.'), it('blank', ''), it('p', '**Excluded (5):** x'), it('li', '- a'), it('blank', ''),
             it('row', '| Japanese | 1 | 2 |'), it('p', '**Not placed by the executor (2):** stay.'), it('blank', ''),
             it('li', '- the page would look different: 2'), it('p', '  - "w" · PDF 260'), it('blank', ''), it('p', 'Decided by …')]
    out = [x['text'] for x in H.unplaced_first(items)]
    assert out[:7] == ['', 'Opening.', '', '**Not placed by the executor (2):** stay.', '', '- the page would look different: 2', '  - "w" · PDF 260']
    assert out[7:] == ['', '**Excluded (5):** x', '- a', '', '| Japanese | 1 | 2 |', 'Decided by …']
    assert H.unplaced_first(items[:7]) == items[:7]                  # no unplaced group: as written

def test_an_old_runs_unplaced_reasons_read_in_the_review_pages_words():
    """Patrick (09): an old run's "Not placed by the executor" reasons (apply.py's words) are drawn in langresult.WHY_WORDS'
    words, as new runs write them. Only a top-level "- <reason>: N" line in that group whose reason is a WHY_WORDS key;
    a place's line, a reason with no entry, a new run's line and a matching line outside the group stay as written."""
    texts = ['Opening.', '- the page would look different: 9', '**Not placed by the executor (6):** stay.', '',
             '- the page would look different: 3', '  - "w" · PDF 260', '- rotated or vertical text: whole pieces of text only: 1',
             '- a boundary falls inside a spoken-text span: 2', '- A tag here would change how the page looks: 1',
             "- 2 places are left untagged: the heading on PDF 141. The word is inside a heading that …", '',
             'Decided by …', '- the page would look different: 4']
    assert H.unplaced_words(texts) == {4: '- A tag here would change how the page looks: 3', 6: '- In rotated or vertical text: 1'}
    assert H.unplaced_words(texts[:2]) == {}                          # no group: nothing

def test_an_old_runs_page_shows_the_new_words_and_its_files_stay(tmp_path):
    """The same through review_html on a run whose record holds the old words: the page has the new words, and
    record.json and review.md are not changed."""
    import hashlib
    from lib import sections as S
    R = tmp_path / 'run'; R.mkdir()
    old = '- the page would look different: 3'
    sec = {'title': '13. Language Tags', 'level': 3, 'anchor': '13-language-tags', 'key': 'language-tags', 'items': [
        {'kind': 'p', 'text': 'Opening.', 'id': '13-language-tags-1'}, {'kind': 'blank', 'text': ''},
        {'kind': 'p', 'text': '**Not placed by the executor (3):** stay.', 'id': '13-language-tags-2'},
        {'kind': 'li', 'text': old, 'id': '13-language-tags-3', 'entry': False}]}
    rec = {'document': {'file': 'x.pdf', 'pages': 1}, 'sections': [{'title': 'Automated Checks', 'level': 2, 'anchor': 'automated-checks',
           'key': 'automated-checks', 'items': []}, sec], 'sections_version': S.VERSION}
    (R / 'record.json').write_text(json.dumps(rec)); (R / 'review.md').write_text(f'# x\n\n## Automated Checks\n\n### 13. Language Tags\n\n{old}\n')
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in R.iterdir()}
    out = tmp_path / 'page.html'
    H.review_html(str(R), out=str(out))
    page = out.read_text()
    assert 'A tag here would change how the page looks: 3' in page and 'the page would look different' not in page
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in R.iterdir()} == before

# ---------------------------------------------------------------- the app (B3)
@pytest.mark.parametrize('line', [
    ['copy', '323 pages', 'Run on November 2, 2026, at 8:20 AM', 'AI Model: Claude Sonnet 5.5', 'AI Cost: $0.10 (max estimated $0.54)'],
    ['r1', '1 page', 'AI Cost: none (a saved reply was used)'],
    ['hand', 'Run on December 1, 2026, at 9:00 AM', 'AI Cost: none (no AI request: a PDF edited by hand)'],
])
def test_the_header_facts_keep_every_word_of_the_details_line(monkeypatch, line):
    from webapp import runs
    monkeypatch.setattr(runs, 'details', lambda *a, **k: line)
    f = runs.facts(None, 'r', '/nowhere')
    assert f[0] == ('Run Name', line[0], '')
    words = lambda t: set(re.findall(r'[\w$.,()]+', t.replace('Run on', '').lower().replace(' pages', ' page')))
    assert words(' '.join(line)) <= words(' '.join(' '.join(x) for x in f).replace('Pages', 'page'))
    if '$0.10' in line[-1]: assert f[-1] == ('AI Cost', '$0.10', '(max estimated $0.54)')

def test_the_header_draws_the_house_then_the_name_then_the_facts(monkeypatch):
    from webapp import runs
    monkeypatch.setattr(runs, 'book_of', lambda *a, **k: ('A <Book>', 'a&b.pdf'))
    monkeypatch.setattr(runs, 'details', lambda *a, **k: ['r1', '5 pages'])
    monkeypatch.setattr(runs, 'long_book', lambda *a, **k: None)
    class N:                                                         # the names snapshot: only shown_run is read here
        def shown_run(self, r): return r
    h = W.app_header(object(), 'book/r1', '/nowhere', nm=N())
    assert h.index('hd-home') < h.index('<h1>A &lt;Book&gt;</h1>') < h.index('<dl class="hd-facts">')
    assert '<div class="hd-f hm-file"><dt>Source PDF</dt><dd>a&amp;b.pdf</dd></div>' in h
    assert '<dt>Run Name</dt><dd>r1</dd>' in h and '<dt>Pages</dt><dd>5</dd>' in h

def test_ai_cost_shows_the_cost_and_the_estimate_moves_to_run_record(monkeypatch):
    """Patrick's item 5 (07): the header's "AI Cost" is the cost only; "Record" → "Run Record" opens with the cost and its
    estimate, so the words stay on the page (runs.facts still keeps every word: the test above)."""
    from webapp import runs
    monkeypatch.setattr(runs, 'book_of', lambda *a, **k: ('B', 'b.pdf'))
    monkeypatch.setattr(runs, 'details', lambda *a, **k: ['r1', '5 pages', 'AI Cost: $0.27 (expected $0.31, max estimated $0.67)'])
    monkeypatch.setattr(runs, 'long_book', lambda *a, **k: None)
    class N:
        def shown_run(self, r): return r
    h = W.app_header(object(), 'book/r1', '/nowhere', nm=N())
    assert '<dt>AI Cost</dt><dd>$0.27</dd></div>' in h and 'expected' not in h
    page = ('<header class="top"><h1>x</h1></header><main><details class="rec" id="run-details"><summary>Run Record</summary>'
            '<div class="in"><ul><li>281 pages</li></ul></div></details></main>')
    out = W.with_cost_in_record(page, object(), 'book/r1', '/nowhere', nm=N())
    assert '<div class="in"><p class="pp-cost">AI Cost: $0.27 (expected $0.31, max estimated $0.67)</p><ul>' in out
    monkeypatch.setattr(runs, 'details', lambda *a, **k: ['r1', 'AI Cost: none (a saved reply was used)'])
    assert W.with_cost_in_record(page, object(), 'book/r1', '/nowhere', nm=N()) == page      # no estimate: nothing added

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
    assert sel.index('#main :focus-visible,header.top a:focus-visible') < sel.index(fix)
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
    assert R['#main .toprow #pdfrem-checks .pp-dl .pp-note'].strip() == 'margin-bottom:6px'   # the gap under the line
    assert not any('allmet summary' in s for s in R)

def test_the_finish_reviews_accepted_check_is_green():
    """Patrick (10): "The check accepts every choice." has a green edge (var(--ok), as approved cards); "left out" and
    gaps stay yellow, "needs fixing" and "could not run" red."""
    page = read(HERE, '..', 'review', 'page.html')
    assert "return h || '<div class=\"fin-check ok\">The check accepts every choice.</div>';" in page
    assert '.fin-check.ok { border-left-color: var(--ok); }' in page and '.fin-check.err { border-left-color: var(--reject); }' in page
    assert page.count('<div class="fin-check">') == 2 and page.count('<div class="fin-check err"') == 2

def test_the_app_stopped_banner_goes_above_the_top_row():
    """Patrick (07): the "app is not running" banner goes before the top row, across both boxes, never as a column inside
    "Run Actions"'s flex box; the panel inside the row stacks its children."""
    js = read(WEB, 'panel.js')
    assert ("const row = box.parentElement && box.parentElement.classList.contains('toprow') ? box.parentElement : null;\n"
            "  if (row) row.before(p); else box.prepend(p);") in js
    css = read(HERE, '..', 'review', 'report-page.css')
    assert '#main .toprow>#pdfrem-panel {max-width:none;margin:0;padding:0;display:flex;flex-direction:column}' in css
    assert "banner('pp-offline', null); live('The app is running again.');" in js     # the removal and its announcement stay
def test_home_page_is_a_house_with_its_spoken_name():
    b = HM.home_btn()
    assert b.startswith('<a class="pp-btn hd-home" href="/" title="Home Page">') and '<span class="vh">Home Page</span></a>' in b
    assert 'aria-hidden="true" focusable="false"' in b and HM.home_btn() in HM.appbar()
    js, rp = read(WEB, 'panel.js'), read(HERE, '..', 'review', 'page.html')
    assert 'id="pp-vhome" href="/" title="Home Page">\' + HOUSE + \'<span class="vh">Home Page</span>' in js
    assert "house(o + '/', 'home')" in rp and "house(o + '/'))" in rp
    for p in (os.path.join(WEB, 'manualpage.py'), os.path.join(WEB, 'server.py')):
        assert '>Home Page</a>' not in read(p)                     # every "Home Page" drawn by home_btn()

def test_the_top_row_holds_run_actions_and_the_evaluation_box():
    pg = ('<!doctype html><html><head></head><body><header class="top">h</header><main id="main"><section class="ship" '
          'aria-labelledby="ship-h">s</section><p>rest</p></main></body></html>')
    out = W.with_panel(pg, 'a/b', first={'run': {}, 'setup': []})
    i = out.find('<div class="toprow">')
    assert i > out.find('<main id="main">') and i < out.find('aria-labelledby="ship-h"')
    row = out[i:out.find('</div>\n', out.find('id="pdfrem-checks"'))]
    assert row.find('<div id="pdfrem-panel" data-strip="card"') < row.find('<div id="pdfrem-checks" data-run="a/b">')
    assert out.count('id="pdfrem-panel"') == 1 and out.count('id="pdfrem-checks"') == 1

def test_the_evaluation_page_links_to_deferred_and_the_report_has_it(tmp_path):
    """B2: the evaluation page's "needs a person" item links to "Deferred" in the report, by the id the report writes."""
    _, h = page(tmp_path, rec())
    assert '<h2 id="other-h">Deferred (' in h
    src = read(WEB, 'manualpage.py')
    assert '#other-h">"Deferred" in the report</a>' in src

def test_the_evaluation_warning_can_be_dismissed_for_the_visit():
    js = read(WEB, 'panel.js')
    assert 'aria-label="Dismiss this message" title="Dismiss this message"' in js
    assert "warnGone = p.querySelector('.warn-text').textContent; p.hidden = true;" in js and "($('pp-mc-open') || $('pp-mc-h')).focus();" in js

def test_the_app_names_only_the_buttons_it_shows():
    """B5 (review 02 M6): pp-apply's step reads only "Apply Session N" ("Try Again" keeps the file's sentence); the record
    button is named under "Available Downloads"; with no button shown the standalone sentence stays."""
    js = read(WEB, 'panel.js')
    assert 'apply: /^Apply Session \\d+$/' in js
    assert "/^Tag the listed (.+?), or mark (it|them) as decoration/" in js and "', or mark ' + m[2] + ' as decoration," in js   # review 06 R3
    assert 'select "Download the Record (ZIP)" under "Available Downloads"' in js
    assert "? 'select \"Bring Back an Edited PDF\" under \"Run Actions\".' : 'bring the edited PDF back to this run.');" in js
    assert "appSentence(p.dataset.step, p.dataset.orig, all) || p.dataset.orig" in js
    assert "document.addEventListener('DOMContentLoaded', () => { appSteps(); if (st && !WAITING) renderStrip(st); });" in js
    for k in TD.STANDALONE:                                          # every key the page writes has a case or a same-words note
        assert f"'{k}'" in js

# ---------------------------------------------------------------- Deferred topic buttons, search and folds (#223 proposal 12 + review 13 P3/P6/P7/P8)
def test_deferred_topic_buttons_search_and_folds_markup(tmp_path):
    from lib import topics as TP, sections as S
    R = tmp_path / 'run'; R.mkdir()
    rec_ = {'document': {'file': 'b.pdf', 'pages': 10},
            'workorder': {'deferrals': [{'what': 'Check the heading levels', 'topic': 'Headings and Contents', 'pages': [2]},
                                        {'what': 'Legacy deferral without topic', 'pages': [3]}]},
            'apply': {'deferred': [{'what': f'text rule "rh {i}" matched no text on PDF {i + 1}', 'page': i + 1} for i in range(3)]},
            'sections': [{'title': 'Automated Checks', 'level': 2, 'anchor': 'automated-checks', 'key': 'automated-checks', 'items': []},
                         {'title': '1. Deferred by the executor', 'level': 3, 'anchor': '1-deferred-by-the-executor', 'key': 'deferred-by-the-executor', 'items': []},
                         {'title': '2. Deferred by the AI', 'level': 3, 'anchor': '2-deferred-by-the-ai', 'key': 'deferred-by-the-ai', 'items': []}],
            'sections_version': S.VERSION}
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    (R / 'review.md').write_text('# b\n\n## Automated Checks\n', encoding='utf-8')
    out = tmp_path / 'page.html'
    H.review_html(str(R), out=str(out))
    h = out.read_text(encoding='utf-8')
    assert '<h2 id="other-h">Deferred (5)</h2>' in h                 # P6: 3 folded text rules + 2 AI = 5 findings
    assert '<label for="defq">Search Deferred</label> <input type="search" id="defq">' in h
    assert '<div class="topics" role="group" aria-label="Filter by Topic" hidden id="topicbox">' in h
    assert 'aria-pressed="true" data-topic="" data-label="All">All (5)</button>' in h
    for t_ in TP.TOPICS:                                             # all 10 always shown, with (0) when empty
        assert f'data-topic="{TP.SLUGS[t_]}"' in h and f'>{t_} (' in h
    assert '>Page Furniture (3)</button>' in h and '>Headings and Contents (1)</button>' in h and '>Links (0)</button>' in h
    assert '>Other (1)</button>' in h                                # shown because 1 legacy deferral landed there
    assert '3 text rules matched no text<details class="folded"><summary>Show the 3</summary><ul>' in h
    assert 'data-count="3"' in h and 'disabled' not in h.split('<select id="kind">')[1].split('</select>')[0]
    assert 'class="found' not in h.split('id="other-h"')[1].split('id="rec-h"')[0]   # P7: one live region (#shown) only
    # Without any "Other" findings, the Other button is not drawn
    rec_['workorder']['deferrals'].pop()
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    H.review_html(str(R), out=str(out))
    h2 = out.read_text(encoding='utf-8')
    assert 'data-topic="other"' not in h2 and 'All (4)</button>' in h2

def test_by_source_counts_match_listed_findings_on_grouped_exec_and_vera_dedupe(tmp_path):
    """Review 15 M1: executor group across 4 pages (counts 4 in review.md, 1 on the page) + 7.3-1 dedupe (2 checks in
    review.md, 1 on the page) -> intro, by-source line, Deferred (N), All (N) and topic buttons all agree."""
    from lib import sections as S
    R = tmp_path / 'run'; R.mkdir()
    rec_ = {
        'document': {'file': 'b.pdf', 'pages': 50},
        'workorder': {'deferrals': [{'what': 'Check the heading levels', 'topic': 'Headings and Contents', 'pages': [2]}]},
        'apply': {'deferred': [
            {'what': 'caption', 'page': p} for p in (10, 20, 30, 40)
        ]},
        'verapdf': {'before': {'ok': True, 'totals': {'wcag_failed_rules': 1, 'wcag_failed_checks': 3},
                               'rules': [{'id': '7.3-1', 'failed': 3, 'scope': 'wcag', 'description': 'Figures without alt text'}]},
                    'after': {'ok': True, 'totals': {'wcag_failed_rules': 1, 'wcag_failed_checks': 3},
                              'rules': [{'id': '7.3-1', 'failed': 3, 'scope': 'wcag', 'description': 'Figures without alt text'}]}},
        'sections': [
            {'title': 'Automated Checks', 'level': 2, 'anchor': 'automated-checks', 'key': 'automated-checks', 'items': [
                {'id': 'chk-0', 'kind': 'row', 'text': '| veraPDF WCAG 2.2 (machine): no WCAG failures | CHECK | 1 rule (3 checks) |'},
                {'id': 'chk-1', 'kind': 'row', 'text': '| Figures: none with empty or placeholder alt | CHECK | 3 figures have no alt text |'},
                {'id': 'chk-2', 'kind': 'row', 'text': '| Work order reviewed by a person before it was applied | CHECK | not reviewed |'},
            ]},
            {'title': '1. Deferred by the executor', 'level': 3, 'anchor': '1-deferred-by-the-executor', 'key': 'deferred-by-the-executor', 'items': []},
            {'title': '2. Deferred by the AI', 'level': 3, 'anchor': '2-deferred-by-the-ai', 'key': 'deferred-by-the-ai', 'items': []},
        ],
        'sections_version': S.VERSION,
    }
    (R / 'record.json').write_text(json.dumps(rec_), encoding='utf-8')
    (R / 'review.md').write_text('# b\n\n## Automated Checks\n', encoding='utf-8')
    out = tmp_path / 'page.html'
    H.review_html(str(R), out=str(out))
    h = out.read_text(encoding='utf-8')
    g = H.glance_of(str(R), rec_)
    # review.md's glance.needs_person keeps per-page executor count (4) and raw check_rows (3 -> total 8)
    assert g['needs_person'] == {'total': 8, 'ai_deferrals': 1, 'executor_deferrals': 4, 'check_rows': 3}
    # Page lists: 1 AI + 1 executor + 1 veraPDF 7.3-1 (deduped from Figures row) + 1 tied Work Order check = 4 total (1 To-Do, 3 Deferred)
    assert 'What Needs a Person: 4 findings. 1 under "To-Do", 3 under "Deferred".' in h
    assert '<h2 id="other-h">Deferred (3)</h2>' in h
    assert '>All (3)</button>' in h
    assert ('What Needs a Person, by source: 1 deferred by the AI · 1 deferred by the executor · '
            '2 automated checks (including safety failures and shipment conditions)') in h
    # Topic buttons sum to Deferred (3)
    btn_counts = [int(n) for n in re.findall(r'data-topic="[a-z]+"[^>]*>[^<]+\((\d+)\)</button>', h)]
    assert sum(btn_counts) == 3

def test_deferred_filter_js_buttons_dropdown_search_and_auto_open(tmp_path):
    """Run report_html.py's own Deferred filter JS in node/jsc: empty topic, ANDing, counts, debounced search, auto-open fold."""
    import subprocess
    from test_dates import js_runner, js_file_cmd
    if js_runner() is None: pytest.skip('no JavaScript engine (node or jsc) runs here')
    src = read(HERE, '..', 'report_html.py')
    a = src.index("  var t = document.getElementById('issues')"); b = src.index("  // the page strip:", a)
    snippet = src[a:b]
    harness = r"""
var timers = [], nextId = 1;
function setTimeout(fn, ms) { var id = nextId++; timers.push({id: id, fn: fn, ms: ms}); return id; }
function clearTimeout(id) { timers = timers.filter(function (x) { return x.id !== id; }); }
function flushTimers() { var t = timers.slice(); timers = []; t.forEach(function (x) { x.fn(); }); }
function fitTables() {}
function makeEl(tag, attrs, text) {
  var listeners = {};
  var el = {
    tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs || {}), hidden: false, open: false, value: '', textContent: text || '',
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
          if ((sel === 'tr[data-kind]' && c.tagName === 'TR' && c.getAttribute('data-kind')) ||
              (sel === 'button[data-topic]' && c.tagName === 'BUTTON' && c.getAttribute('data-topic') !== null) ||
              (sel === 'details.folded' && c.tagName === 'DETAILS') ||
              (sel === 'details.folded > summary' && c.tagName === 'SUMMARY') ||
              (sel === 'details.folded ul' && c.tagName === 'UL') ||
              (sel === 'ul' && c.tagName === 'UL') ||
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
function mkRow(kind, topic, count, summary, originals, pages) {
  var tr = makeEl('tr', {'data-kind': kind, 'data-topic': topic, 'data-count': String(count)});
  var td0 = makeEl('td', {}, summary);
  if (originals) {
    var det = makeEl('details', {'class': 'folded'});
    var sm = makeEl('summary', {}, 'Show the ' + originals.length); sm.parentNode = det;
    var ul = makeEl('ul', {}, ''); ul.parentNode = det;
    originals.forEach(function (o) { var li = makeEl('li', {}, o); li.parentNode = ul; ul.children.push(li); });
    det.children.push(sm, ul); det.parentNode = td0; td0.children.push(det);
  }
  var td1 = makeEl('td', {}, kind), td2 = makeEl('td', {}, pages), td3 = makeEl('td', {}, 'Details');
  tr.cells = [td0, td1, td2, td3]; tr.children = [td0, td1, td2, td3];
  return tr;
}
var issues = makeEl('table', {id: 'issues'});
var r1 = mkRow('executor', 'furniture', 3, '3 text rules matched no text', ['text rule "rh: Conclusion" matched no text on PDF 2', 'text rule "rh: B" matched no text on PDF 3', 'text rule "rh: C" matched no text on PDF 4'], 'PDF 2–4');
var r2 = mkRow('ai', 'headings', 1, 'Check Conclusion heading levels', null, 'PDF 5');
issues.children = [r1, r2];
var filterbox = makeEl('div', {id: 'filterbox'}); filterbox.hidden = true;
var topicbox = makeEl('div', {id: 'topicbox'}); topicbox.hidden = true;
var bAll = makeEl('button', {'data-topic': '', 'data-label': 'All', 'aria-pressed': 'true'}, 'All (4)');
var bFurn = makeEl('button', {'data-topic': 'furniture', 'data-label': 'Page Furniture', 'aria-pressed': 'false'}, 'Page Furniture (3)');
var bLinks = makeEl('button', {'data-topic': 'links', 'data-label': 'Links', 'aria-pressed': 'false'}, 'Links (0)');
topicbox.children = [bAll, bFurn, bLinks];
var sel = makeEl('select', {id: 'kind'});
var oAll = makeEl('option', {'data-label': 'All sources'}, 'All sources (4)'); oAll.value = '';
var oEx = makeEl('option', {'data-label': 'Deferred by the executor'}, 'Deferred by the executor (3)'); oEx.value = 'executor';
var oAi = makeEl('option', {'data-label': 'Deferred by the AI'}, 'Deferred by the AI (1)'); oAi.value = 'ai';
sel.options = [oAll, oEx, oAi]; sel.value = ''; sel.selectedIndex = 0;
var q = makeEl('input', {id: 'defq'}); q.value = '';
var shown = makeEl('span', {id: 'shown'});
var empty = makeEl('p', {id: 'defempty'}); empty.hidden = true;
var wrap = makeEl('div', {id: 'isswrap'});
var byId = {issues: issues, filterbox: filterbox, topicbox: topicbox, kind: sel, defq: q, shown: shown, defempty: empty, isswrap: wrap};
var document = {getElementById: function (id) { return byId[id] || null; }};
""" + snippet + r"""
var res = {};
// 1. Press empty topic "Links (0)"
bLinks.fire('click');
res.emptyTopic = {pressed: bLinks.getAttribute('aria-pressed'), allPressed: bAll.getAttribute('aria-pressed'),
  emptyHidden: empty.hidden, emptyText: empty.textContent, wrapHidden: wrap.hidden,
  optAll: oAll.textContent, optEx: oEx.textContent, optAi: oAi.textContent, shown: shown.textContent};
// 2. Press "Page Furniture (3)" -> counts findings (3), AI option enabled with (0)
bFurn.fire('click');
res.furn = {shown: shown.textContent, optEx: oEx.textContent, optAi: oAi.textContent, r1Hidden: r1.hidden, r2Hidden: r2.hidden};
// 3. AND with source "Deferred by the AI" -> 0 findings
sel.value = 'ai'; sel.selectedIndex = 2; sel.fire('change');
res.furnAi = {emptyText: empty.textContent, wrapHidden: wrap.hidden, shown: shown.textContent};
// 4. Reset to All + All sources, search "conclusion" (dakine case: 1 of 3 folded originals + 1 other finding -> 2 findings shown)
sel.value = ''; sel.selectedIndex = 0; bAll.fire('click');
q.value = 'conclusion'; q.fire('input');
res.searchBeforeTimer = {r1Hidden: r1.hidden, r2Hidden: r2.hidden, foldOpen: r1.querySelector('details.folded').open, shownBefore: shown.textContent, pendingTimers: timers.length};
flushTimers();
res.searchAfterTimer = {shownAfter: shown.textContent};
// 4b. Search matching only one original in the folded row -> 1 finding shown
q.value = 'rh: B'; q.fire('input'); flushTimers();
res.searchOneOrig = {r1Hidden: r1.hidden, r2Hidden: r2.hidden, shown: shown.textContent};
// 5. Clear search -> auto-opened fold closes, full count restored
q.value = ''; q.fire('input'); flushTimers();
res.cleared = {foldOpen: r1.querySelector('details.folded').open, r2Hidden: r2.hidden, shown: shown.textContent};
(typeof print === 'function' ? print : console.log)(JSON.stringify(res));
"""
    out = subprocess.run(js_file_cmd(harness, tmp_path), capture_output=True, text=True, timeout=60, check=True).stdout
    r = json.loads(out)
    assert r['emptyTopic'] == {'pressed': 'true', 'allPressed': 'false', 'emptyHidden': False, 'emptyText': 'No findings for this topic.',
                               'wrapHidden': True, 'optAll': 'All sources (0)', 'optEx': 'Deferred by the executor (0)',
                               'optAi': 'Deferred by the AI (0)', 'shown': '0 findings shown: Links'}
    assert r['furn'] == {'shown': '3 findings shown: Page Furniture', 'optEx': 'Deferred by the executor (3)',
                         'optAi': 'Deferred by the AI (0)', 'r1Hidden': False, 'r2Hidden': True}
    assert r['furnAi'] == {'emptyText': 'No findings for this topic and source.', 'wrapHidden': True,
                           'shown': '0 findings shown: Page Furniture, Deferred by the AI'}
    assert r['searchBeforeTimer']['r1Hidden'] is False and r['searchBeforeTimer']['r2Hidden'] is False
    assert r['searchBeforeTimer']['foldOpen'] is True and r['searchBeforeTimer']['pendingTimers'] == 1
    assert r['searchBeforeTimer']['shownBefore'] == '4 findings shown'   # debounced: not overwritten yet
    assert r['searchAfterTimer']['shownAfter'] == '2 findings shown: search "conclusion"'
    assert r['searchOneOrig'] == {'r1Hidden': False, 'r2Hidden': True, 'shown': '1 finding shown: search "rh: B"'}
    assert r['cleared'] == {'foldOpen': False, 'r2Hidden': False, 'shown': '4 findings shown'}
