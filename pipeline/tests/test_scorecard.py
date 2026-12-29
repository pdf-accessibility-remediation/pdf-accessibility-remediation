"""test_scorecard.py: the evaluation page's fill-out grid (webapp/manualpage.py), and the scorecard on the app's pages: its
script and styles are one copy, served as files and inlined in review.html, and a run page shows the results in one place.
What the scripts do in a browser is checked there, outside the suite. Synthetic runs; no model, nothing sent.

    python -m pytest tests/test_scorecard.py -q
"""

import html, json, os, re
import report_html as H
from lib import evidence as V, release as REL
from review import core, manual as M
from webapp import manualpage as MP, pages as PG, server as W
from test_evaluation import make_run, PAC, SR, _read
from test_webapp_checks import edited_pair
from test_loading_states import js, part

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHOSEN = r'<input[^>]*\schecked'
SAY = dict(say=lambda *a: None, batch=False)


def src(*p):
    return _read(os.path.join(PIPE, *p))


def record(R, sec, data, by='Kim', **items):
    M.record(R, sec, dict(data, by=by, items=dict(data['items'], **items)), **SAY)


def rows(page):
    return dict(re.findall(r'<tr role="row" data-item="(\w+)">(.*?)</tr>', page, re.S))


def data(page):
    return json.loads(re.search(r'id="mc-data">(.*?)</script>', page, re.S).group(1))


def reversion(R):
    """The book gets a new PDF: what was recorded is now on a previous version."""
    p = os.path.join(R, 'release', 'checks.json')
    d = json.loads(_read(p))
    for s in REL.SECTIONS:
        for c in d.get(s) or []:
            c['pdf']['sha256'] = 'b' * 64
    core.save(p, d)


# ------------------------------------------------------------------ the grid
def test_each_check_is_one_row_under_its_area_with_its_evidence(tmp_path):
    R = make_run(tmp_path, True)
    page = MP.page(R, 'r')
    rs = rows(page)
    assert sorted(rs) == sorted(k for _, _, ks in REL.AREAS for k in ks) and len(rs) == 17
    for k, r in rs.items():
        d = re.search(r'<fieldset id="([\w-]+)-result" aria-describedby="([^"]+)">', r)
        said = re.search(rf'id="{d.group(1)}-hint"><span class="ev-(\w+)">([^<]+):</span> \S', r)
        assert f'{d.group(1)}-hint' in d.group(2).split() and MP.EV_CLASS[said.group(2)] == said.group(1), (
            k
        )  # said with the choices
        assert set(re.findall(r'type="radio" name="([^"]+)"', r)) == {d.group(1) + '-r'} and not re.search(CHOSEN, r), (
            k
        )  # one group; nothing is filled in
    for sec in page.split('<section id=')[1:]:
        names = re.findall(r'<h4 id="\w+-a-\w+">(.*?) <span', sec)
        assert names == [n for _, n, ks in REL.AREAS if n in names]  # the areas in their order
    assert 'accesskey' not in page and not re.search(
        r"\.key\s*===?\s*'[a-zA-Z]'", src('webapp', 'manual.js')
    )  # no letter shortcuts


def test_one_part_shows_first_and_it_is_chosen_on_the_server(tmp_path):
    R = make_run(tmp_path, True)
    off = lambda page: re.findall(r'<section id="([\w-]+)" class="mc-part mc-sec mc-off"', page)
    assert off(MP.page(R, 'r')) == ['screen-reader']
    record(R, 'pac', PAC)
    page = MP.page(R, 'r')
    assert off(page) == ['pac'] and re.search(
        r'data-part="screen_reader" aria-current="true"', page
    )  # the first one not completed
    assert off(MP.page(R, 'r', recorded='pac')) == ['screen-reader']  # the one just recorded
    nav = page[page.index('<nav class="mc-switch"') :]
    nav = nav[: nav.index('</nav>')]
    assert re.findall(r'<a [^>]*>(.*?)</a>', nav) == ['PAC 2026', 'Screen-Reader Test'] and 'mc-ps' not in page + src(
        'webapp', 'manual.js'
    )  # the names alone
    css = src('webapp', 'evaluation.css')
    assert (
        re.search(r'@media screen \{\s*html\.js \.mc-off \{', css) and css.count('mc-off') == 1
    )  # hidden only when the script runs, and never in print


def test_the_two_parts_share_one_card_whose_title_row_switches_them(tmp_path):
    """Patrick, 2026-12-26: "PAC 2026 | Screen-Reader Test" is the title row of the card it switches, before and after anything
    is recorded. Each part keeps its heading: for screen readers with the script, for the eye without it and on paper."""
    R = make_run(tmp_path, True)
    css = src('webapp', 'evaluation.css')
    pages = [MP.page(R, 'r')]
    record(R, 'pac', PAC)
    pages.append(MP.page(R, 'r'))
    for page in pages:
        assert (
            page.count('class="mc-switch"') == 1
            and '</section><div class="mc-card mc-parts"><nav class="mc-switch" aria-label="Parts of the Evaluation"><a '
            in page
        )
        nav = page[page.index('<nav class="mc-switch"') :]
        nav = nav[: nav.index('</nav>')]
        assert (
            '</a><span class="mc-vdiv" aria-hidden="true"></span><a ' in nav
            and nav.count('mc-vdiv') == 1
            and nav.count('aria-current="true"') == 1
        )
        for i, p, n in (('pac', 'pac', 'PAC 2026'), ('screen-reader', 'sr', 'Screen-Reader Test')):
            assert re.search(
                rf'<section id="{i}" class="mc-part mc-sec(?: mc-off)?" aria-labelledby="(\w+)-h"><h2 id="\1-h" tabindex="-1">{n}</h2>',
                page,
            ), n
        body = page[page.index('<div class="mc-card mc-parts">') : page.index('</main>')]
        assert body.count('<section') == body.count('</section>') == 2 and body.count('<div') + 1 == body.count(
            '</div>'
        )  # both parts inside it (and .mc closed after)
    rule = css.index('html.js .mc .mc-part > h2 { position: absolute')
    assert css.rindex('@media', 0, rule) == css.index(
        '@media screen {\n  html.js .mc-off'
    )  # hidden by the script on screen only


def test_every_note_is_optional_and_the_form_has_no_extra_buttons(tmp_path):
    """Patrick (2026-12-22): notes are always optional; "Show What to Check" and "Next Unfinished Check" are gone; the
    house and the way back to the run are one above the other; the list of problems closes with its x."""
    R = make_run(tmp_path, True)
    page = MP.page(R, 'r')
    js = src('webapp', 'manual.js')
    assert all(
        'Notes<span class="vh"> for ' in r and '<span class="mc-opt">(optional)</span></label><textarea' in r
        for r in rows(page).values()
    )
    for gone in ('Show What to Check', 'Next Unfinished', 'data-next', 'requires a note'):
        assert gone not in page + js, gone
    bar = page[page.index('<header class="top') : page.index('<h1>')]
    assert bar.index('title="Home page"') < bar.index('title="Back to the run page"')
    assert (
        'Fix These Before Recording' in js
        and '<button type="button" class="pp-x" data-dismiss aria-label="Dismiss"' in js
    )
    record(R, 'pac', PAC, contrast={'result': 'fail'})  # recorded without a note, and the report says so
    assert '<p class="sc-no">No note was added.</p>' in _read(os.path.join(R, 'review.html'))


def test_a_completed_part_folds_its_form_and_a_draft_opens_it(tmp_path):
    R = make_run(tmp_path, True)
    assert 'mc-again' not in MP.page(R, 'r')
    record(R, 'pac', PAC)
    page = MP.page(R, 'r')
    assert (
        '<details class="mc-again" id="pac-again"><summary>Record Again: PAC 2026</summary>' in page
        and 'id="sr-again"' not in page
    )
    assert (
        page.count('View full results') == 1 and 'id="mc-h">Recorded Results</h2>' in page
    )  # the results: in the scorecard only
    M.save_draft(
        R,
        'pac',
        {'items': {'contrast': {'result': 'pass'}}},
        '2099-01-01T10:00:00Z',
        json.loads(_read(os.path.join(R, 'record.json')))['document']['output_sha256'],
        wait=1,
    )
    assert 'id="pac-again" open>' in MP.page(R, 'r')


def test_notes_from_before_are_offered_without_a_result_or_a_name(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC, by='Someone Else', contrast={'result': 'fail', 'note': 'grey </script> on grey'})
    reversion(R)
    page = MP.page(R, 'r')
    rs = rows(page)
    assert (
        'grey &lt;/script&gt; on grey' in rs['contrast']
        and 'data-use="contrast"' in rs['contrast']
        and 'data-use' not in rs['colour']
    )
    prev = re.search(r'<div class="mc-prev">.*?</div>', rs['contrast'], re.S).group(0)
    assert 'Someone Else' not in prev and not re.search(CHOSEN, rs['contrast']) and '>Use this note<' in prev
    assert data(page)['note_max'] == REL.NOTE_MAX == 1000 and 'note_max' in src('webapp', 'manual.js')


def test_a_hand_edits_parent_notes_are_beside_their_check(tmp_path):
    P, C = edited_pair(tmp_path)
    record(P, 'pac', PAC, contrast={'result': 'fail', 'note': 'grey on grey'})
    r = rows(MP.page(C, 'book/handedit-1'))['contrast']
    assert 'grey on grey' in r and 'data-use="contrast"' in r and 'In the run this edit came from, on ' in r


def test_not_applicable_in_one_step_only_where_nothing_was_found(tmp_path):
    R = make_run(tmp_path, True)
    p = os.path.join(R, 'record.json')
    rec = json.loads(_read(p))
    rec['workorder'] = {'deferrals': [], 'notes_for_reviewer': ''}
    rec.setdefault('verify', {}).setdefault('tree', {})['types'] = {'Table': 2}
    core.save(p, rec)
    ev = V.evidence(rec)
    d = data(MP.page(R, 'r'))['sections']
    bulk = {i['key'] for s in d.values() for i in s['items'] if i['bulk']}
    assert bulk and 'tables' not in bulk and all(ev[k]['label'] == V.NONE_FOUND for k in bulk)
    assert (
        ev['formulas']['none'] is True and 'formulas' not in bulk
    )  # most equations carry no tag: always one check at a time (#227)
    page = html.unescape(MP.page(R, 'r'))
    assert 'Remaining as' not in page and 'Remaining as' not in src('webapp', 'manual.js')


# the page's own functions, on a stand-in of a check's row: its radio buttons only
ROWS = r"""
const radios = {}, said = {}; const res = ['pass', 'fail', 'na'];
const cfg = { items: [['tables', 'Tables Read with Their Headers', true], ['formulas', 'Formulas', true], ['links', 'Links', false]].map(([key, label, bulk]) => ({ key, label, bulk })) };
const label = {}, rowOf = {}; for (const i of cfg.items) { label[i.key] = i.label; const rs = res.map(value => ({ value, checked: false })); rowOf[i.key] = { rs, querySelectorAll: () => rs }; }
const row = k => rowOf[k], chosen = tr => (tr.rs.find(r => r.checked) || { value: '' }).value, set = (k, v) => { row(k).rs.forEach(r => { r.checked = r.value === v; }); bulk(); };
const p = {}, b = { addEventListener(t, f) { this.click = f; } }, box = { hidden: true, querySelector: s => s === 'p' ? p : b }, $ = () => box, sec = { p: 'sr', changed() {} };
const many = (n, one, more) => n + ' ' + (n === 1 ? one : more || one + 's'), live = () => {}, noteBox = () => {}, progress = () => bulk();
const out = [], see = () => out.push([b.textContent, chosen(row('tables')), chosen(row('formulas')), chosen(row('links')), box.hidden, p.textContent]);
"""


def test_the_not_applicable_line_and_button_always_stay(tmp_path):
    """Patrick (2026-12-23): after a click and after any answer changed since, both are there; Undo puts back what was."""
    code = (
        ROWS
        + part(src('webapp', 'manual.js'), '  const bulkBox = ', "  form.addEventListener('click', e => {")
        + """
bulk(); see(); b.click(); see(); b.click(); see();
set('tables', 'fail'); see(); b.click(); see(); set('formulas', 'pass'); see(); b.click(); see(); b.click(); see();
set('tables', 'na'); set('formulas', 'na'); see();"""
    )
    r = js(tmp_path, code, 'out')
    assert {(x[4], x[5]) for x in r} == {
        (False, 'This book has nothing to check for "Tables Read with Their Headers", "Formulas."')
    }
    two, one, undo = 'Mark 2 checks as Not Applicable', 'Mark 1 check as Not Applicable', 'Undo'
    assert [x[:4] for x in r] == [
        [two, '', '', ''],
        [undo, 'na', 'na', ''],
        [two, '', '', ''],
        [one, 'fail', '', ''],
        [undo, 'fail', 'na', ''],  # the unanswered one first
        [two, 'fail', 'pass', ''],
        [undo, 'na', 'na', ''],
        [two, 'fail', 'pass', ''],  # all answered otherwise: those; and their answers come back
        [undo, 'na', 'na', ''],
    ]


def test_returning_to_the_window_never_moves_the_page(tmp_path):
    """The browser focuses the field again when the window is returned to: only a key press since then brings a field clear
    of the bar."""
    t = src('webapp', 'manual.js')
    code = (
        r"""
const on = {}, window = { me: 1 }; let moved = 0; function addEventListener(t, f) { (on[t] = on[t] || []).push(f); }
const fire = (t, e) => (on[t] || []).forEach(f => f(e || {})), requestAnimationFrame = f => f(), scrollBy = () => { moved++; };
const box = bottom => ({ getBoundingClientRect: () => ({ top: bottom, bottom }), contains: () => false });
const dock = box(500), field = { ...box(600), matches: () => true, closest: () => null }, form = { addEventListener(t, f) { this.focus = () => f({ target: field }); } };
"""
        + part(t, 'let byKey = false;', 'const secs = []')
        + part(t, "  form.addEventListener('focusin'", '  // ----')
        + """
const out = [], go = f => { moved = 0; f(); form.focus(); out.push(moved); };
go(() => {}); go(() => fire('keydown')); go(() => fire('blur', { target: window })); go(() => fire('keydown')); go(() => fire('blur', { target: field })); go(() => fire('pointerdown'));"""
    )
    assert js(tmp_path, code, 'out') == [0, 1, 0, 1, 1, 0]


# ------------------------------------------------------------------ one copy of the script and the styles
def test_the_app_serves_the_scorecards_files_and_the_page_loads_them(tmp_path):
    R = make_run(tmp_path, True)
    page = MP.page(R, 'r')
    head = page.split('</head>')[0]
    for f in re.findall(r'/app/([\w.-]+)', head):
        assert os.path.isfile(W.STATIC[f]), f
    order = [
        head.index(f'/app/{f}')
        for f in ('palette.css', 'panel.css', 'scorecard.css', 'evaluation.css', 'scorecard.js', 'manual.js')
    ]
    assert order == sorted(order)
    record(R, 'pac', PAC)
    h = _read(os.path.join(R, 'review.html'))
    assert src('review', 'scorecard.js') in h and src('review', 'scorecard.css') in h and 'PdfremCard(document);' in h
    assert h.count('<script>') == 1 and W.csp(h).count("'sha256-") == 1  # and the app's policy allows it


def test_the_dialogs_fields_stay_in_the_shared_stylesheet():
    """New Run and the new batch use .mc-field and .mc-help; the evaluation page's own rules are only its own."""
    assert (
        '.mc-field' in src('webapp', 'panel.css')
        and '.mc-help' in src('webapp', 'panel.css')
        and 'mc-field' in src('webapp', 'batches.py')
    )
    assert not [
        f
        for f in os.listdir(os.path.join(PIPE, 'webapp'))
        if f.endswith('.py') and f not in ('manualpage.py', 'server.py') and 'evaluation' + '.css' in src('webapp', f)
    ]


def test_a_changed_script_draws_the_kept_pages_again(tmp_path, monkeypatch):
    for d in ('lib', 'review'):
        os.makedirs(tmp_path / d)
    (tmp_path / 'report_html.py').write_text('x')
    (tmp_path / 'review' / 'scorecard.js').write_text('one')
    monkeypatch.setattr(PG, '_HERE', str(tmp_path))

    def ver():
        monkeypatch.setattr(PG, '_VERSION', None)
        return PG.code_version()

    a = ver()
    assert ver() == a
    (tmp_path / 'review' / 'scorecard.js').write_text('two')
    assert ver() != a


# ------------------------------------------------------------------ the run page
def test_a_run_page_shows_the_results_in_one_place(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC)
    record(R, 'screen_reader', SR)
    page = W.with_panel(_read(os.path.join(R, 'review.html')), 'r', None)
    assert page.count('id="mc-h"') == 1 and page.count('class="sc"') == 1 and 'data-scorecard="1"' in page
    pj = src('webapp', 'panel.js')
    assert 'view the full evaluation' not in pj.lower()
    r = {
        'parts': [{'key': 'pac', 'name': 'PAC 2026', 'words': 'Completed by Kim on November 1, 2026', 'full': ''}],
        'ships': ['Shipment 1 by Lee'],
    }
    code = (
        'const esc = s => String(s);\n'
        + part(pj, 'function resultsBlock(r, card) {', '\nlet mcMsg')
        + f'\nconst r = {json.dumps(r)};'
    )
    with_card, without = js(tmp_path, code, '[resultsBlock(r, true), resultsBlock(r, false)]')
    assert (
        with_card == '' and 'Completed by Kim' in without and 'View full results' in without
    )  # a report from before the scorecard: the box still has them


def test_new_results_keep_the_cards_fold_as_it_was(tmp_path):
    """The heading's words change with the result, so the card's own fold is known by its id, any other by its words."""
    pj = src('webapp', 'panel.js')
    code = (
        part(pj, 'const nameOf = x', '\n')
        + "\nconst s = (id, t) => ({ matches: () => true, parentElement: { id }, textContent: t }), b = { matches: () => false, parentElement: { id: 'x' }, textContent: 'Links' };"
    )
    assert js(
        tmp_path,
        code,
        "[s('mc-fold', 'Evaluation: Pending'), s('mc-fold', 'Evaluation: Completed'), s('', 'Other Notes'), b].map(nameOf)",
    ) == ['mc-fold', 'mc-fold', 'Other Notes', 'Links']


def test_full_results_are_modal_and_notes_are_not():
    """Patrick (2026-12-23): the page behind "View full results" does not scroll; beside a session's notes it does."""
    s = src('review', 'scorecard.js') + src('report_html.py')
    p = src('webapp', 'panel.js')
    for t in (s, p):
        assert re.search(r'\.showModal\(\)', t) and re.search(r'\bd\.show\(\)', t)


def test_the_saved_report_keeps_its_scroll_bars_room():
    """review.html on its own has none of the app's styles: without this, it moves sideways as the pop-up hides the scroll bar."""
    assert 'html { scrollbar-gutter: stable; }' in H.CSS


def test_the_two_controls_of_the_card_look_like_what_they_are():
    """ "View full results" is an outlined button; "Show all details" is plain text with a triangle that says open or closed."""
    c = src('review', 'scorecard.css')
    rule = lambda sel: re.search(re.escape(sel) + r' \{([^}]*)\}', c).group(1)
    assert 'border:1px solid var(--edge)' in rule('button.mcopen') and 'text-decoration:none' in rule('button.mcopen')
    assert 'color:var(--ink)' in rule('button.sc-all:not([hidden])') and 'rotate(45deg)' in rule(
        ':is(button.sc-name,button.sc-all)[aria-expanded="true"]::before'
    )
    assert "all.setAttribute('aria-expanded', on);" in src('review', 'scorecard.js')
    # the Evaluation page has no rule of its own for these two: without these, the browser's own outline shows there
    assert {'border:0', 'background:none', 'padding:0'} <= set(rule('button.sc-all:not([hidden])').split(';'))
    assert '.nopen, .ftb, .sc-name)' in src('webapp', 'evaluation.css') and 'cursor:pointer' in rule(
        ':is(button.mcopen,button.sc-all)'
    )


def test_the_run_page_brings_in_new_results_without_a_reload():
    pj = src('webapp', 'panel.js')
    f = pj[pj.index('async function syncCards(s)') :]
    f = f[: f.index('\n}\n')]
    assert "const CARDS = ['ship-h', 'iss-h', 'mc-h'];" in pj and 'syncCards(b);' in pj
    assert '!== SHOWN) return;' in f and 'location.reload' not in f  # never a newer version's report
    for h in ('ship-h', 'iss-h', 'mc-h'):
        assert f'aria-labelledby="{h}"' in src('report_html.py'), h
