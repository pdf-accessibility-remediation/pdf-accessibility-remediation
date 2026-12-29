"""test_loading_states.py: what each page says while it waits, and when it stops saying it: the run's first result loaded by
the page that waits for it (and never while something on it is in use), one line for one job, a finished job in "Previous
Jobs", decisions the check did not accept, "The app is not running" once and gone when it runs again, buttons off while the
app answers, and the Run Actions box's distance from the header. The pages' own JavaScript runs in node or jsc. No book, no
model, no paid call.

    python -m pytest tests/test_loading_states.py -q
"""

import os, re, sys, json, subprocess
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
import test_dates  # noqa: E402
from webapp import runs, batches as BT, jobs  # noqa: E402
from test_webapp import setup, settings, app, get  # noqa: E402,F401
from test_batches import two, ready_batch  # noqa: E402,F401


def src(*p):
    return open(os.path.join(PIPE, *p), encoding='utf-8').read()


def js(tmp_path, code, value):
    """`value` (a JavaScript expression) after `code` ran, as Python data."""
    cmd = test_dates.js_file_cmd(
        code + f'\n(typeof print === "function" ? print : console.log)(JSON.stringify({value}));', tmp_path
    )
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def part(t, a, b):
    return t[t.index(a) : t.index(b, t.index(a))]


# ------------------------------------------------------------------ the run's first result
DONE = {
    'mode': 'finished',
    'review_html': True,
    'lock': None,
    'live_review': None,
    'jobs': [{'kind': 'apply', 'status': 'done'}],
}
FIELD = {'tagName': 'INPUT', 'type': 'text', 'value': '', 'defaultValue': ''}


def loads(tmp_path, *states, waiting=True, landed=False, dialog=False, focus=None, selected=False, fields=()):
    """What firstResult() answers for each state in turn, on a page with this open dialog, focus, selection and fields."""
    p = src('webapp', 'panel.js')
    code = (
        f'const WAITING = {json.dumps(waiting)}; let firstDone = {json.dumps(landed)};\n'
        + part(p, 'const lost = j', 'function setupBlock').split("// a job's status line")[0].split('const person')[0]
        + f'const window = {{getSelection: 1}}, getSelection = () => ({{isCollapsed: {json.dumps(not selected)}}});\n'
        + f'const document = {{querySelector: () => {json.dumps(dialog)}, activeElement: {{matches: q => q.split(", ").includes({json.dumps(focus)})}}}};\n'
        + f'const box = {{querySelectorAll: () => {json.dumps(list(fields))}}};\n'
        + part(p, 'function firstResult(s) {', "// When a Spend's run stops for review")
    )
    return js(tmp_path, code, json.dumps(list(states)) + '.map(firstResult)')


def test_the_waiting_page_loads_the_first_result_once(tmp_path):
    working = {**DONE, 'jobs': [{'kind': 'apply', 'status': 'running'}]}
    assert loads(tmp_path, {'mode': 'waiting', 'jobs': []}, working, DONE, DONE) == [False, False, True, False]
    assert loads(tmp_path, {**DONE, 'jobs': []}) == [True]  # applied from a terminal: no job of the app's


@pytest.mark.parametrize('page', [{'waiting': False}, {'landed': True}])
def test_a_report_on_screen_is_never_replaced_by_itself(tmp_path, page):
    assert loads(tmp_path, DONE, **page) == [False]


@pytest.mark.parametrize(
    'more',
    [
        {'review_html': False},
        {'lock': {'pid': 1}},
        {'live_review': {'kind': 'review'}},
        {'jobs': [{'kind': 'apply', 'status': 'failed'}]},
        {'jobs': [{'kind': 'apply', 'status': 'done'}, {'kind': 'summary', 'status': 'queued'}]},
    ],
)
def test_an_unfinished_or_failed_result_is_not_loaded(tmp_path, more):
    assert loads(tmp_path, {**DONE, **more}, DONE) == [False, True]  # not decided yet: the complete one still loads


@pytest.mark.parametrize(
    'use',
    [
        {'dialog': True},
        {'focus': 'textarea'},
        {'focus': 'input'},
        {'selected': True},
        {'fields': [{**FIELD, 'value': 'Kim'}]},
        {'fields': [{**FIELD, 'type': 'checkbox', 'checked': True, 'defaultChecked': False}]},
        {'fields': [{'tagName': 'SELECT', 'selectedIndex': 2, 'options': [{'defaultSelected': True}, {}, {}]}]},
    ],
)
def test_something_in_use_keeps_the_page_and_its_button(tmp_path, use):
    assert loads(tmp_path, DONE, DONE, **use) == [
        False,
        False,
    ]  # decided once: never later, in the middle of something else


def test_fields_nobody_changed_do_not_hold_the_result_back(tmp_path):
    same = [
        FIELD,
        {**FIELD, 'type': 'radio', 'checked': True, 'defaultChecked': True},
        {'tagName': 'SELECT', 'selectedIndex': 0, 'options': [{}, {}]},
    ]
    assert loads(tmp_path, DONE, fields=same, focus='button') == [True]


def test_the_result_is_asked_about_before_the_redraw_and_loads_in_place():
    p = src('webapp', 'panel.js')
    b = part(p, 'async function poll(force) {', 'function banner(')
    assert (
        b.index('const go = firstResult(b);')
        < b.index('render();')
        < b.index("if (go) { location.replace(location.pathname + '?landed=1'); return; }")
    )
    assert p.count('firstResult(b)') == 1


# ------------------------------------------------------------------ the run page's jobs
def test_a_finished_job_is_in_previous_jobs_and_a_running_one_has_one_line(tmp_path):
    p = src('webapp', 'panel.js')
    code = (
        'let WAITING = false; const fmtClock = x => x, tc = x => x, details = () => "";\n'
        + part(p, 'const esc = s', 'const sn = id')
        + part(p, 'const cap = t', '\n')
        + '\n'
        + part(p, 'const lost = j', 'function details(j)').replace('const ordinal', 'var ordinal')
        + part(p, 'function jobsBlock(s, noLast, above) {', 'function setupBlock')
    )
    step = {'words': 'auditing the PDF', 'n': 2, 'total': 6}
    done, run = (
        {
            'id': 'a',
            'kind': 'apply',
            'status': 'done',
            'title': 'apply session 1',
            'heading': 'Apply',
            'result': 'done',
        },
        {
            'id': 'b',
            'kind': 'spend',
            'status': 'running',
            'title': 't',
            'heading': 'Processing',
            'step': step,
            'steps': [
                {'words': 'intake', 'state': 'done', 'time': None},
                {'words': 'auditing the PDF', 'state': 'running'},
            ],
        },
    )
    h = js(
        tmp_path,
        code,
        f'[jobsBlock({json.dumps({"jobs": [done]})}), jobsBlock({json.dumps({"jobs": [done, run]})}), jobsBlock({{jobs: []}})]',
    )
    assert (
        h[0]
        == '<details id="pp-previous"><summary>Previous Jobs (1)</summary><ul><li>Apply session 1</li></ul></details>'
    )
    assert 'Running: Auditing the PDF</span>' in h[1] and h[1].count('uditing the PDF') == 1 and '2 of 6' not in h[1]
    assert '<li>Intake: done</li>' in h[1] and h[1].endswith(h[0]) and h[2] == ''


def test_a_message_that_something_went_well_goes_at_the_next_action_only():
    for f in ('panel.js', 'batch.js'):
        p = src('webapp', f)
        assert (
            "document.addEventListener('click', nextAction, true)" in p
            and "document.addEventListener('change', nextAction, true)" in p
        )
        assert "classList.contains('pp-okmsg')" in part(
            p, 'nextAction', "document.addEventListener('click', nextAction, true)"
        ), f  # never an error


# ------------------------------------------------------------------ after "Finish review"
def test_decisions_the_check_did_not_accept_are_said_on_the_run_page(tmp_path):
    rv = {'dropped_on_check': [{'where': 'Table 3', 'why': 'no such row'}, 'x', {'where': 'Page 9'}]}
    assert runs.dropped(rv) == [{'where': 'Table 3', 'why': 'no such row'}, {'where': 'Page 9', 'why': ''}]
    assert runs.dropped(None) == runs.dropped({}) == []
    code = part(src('webapp', 'panel.js'), 'const droppedWords', 'const droppedLine')
    one, two_ = js(
        tmp_path,
        code,
        f'[droppedWords({{}}, {json.dumps(runs.dropped(rv)[:1])}), droppedWords({{no_model: true}}, {json.dumps(runs.dropped(rv))})]',
    )
    assert one == (
        "1 decision was not accepted by the check, so it is not applied (the AI's value is not used either): Table 3 (no such row). "
        'To keep a value, change or approve it in the next review.'
    )
    assert two_.startswith(
        '2 decisions were not accepted by the check, so they are not applied: Table 3 (no such row); Page 9.'
    )


def test_an_apply_counts_as_running_only_while_it_runs():
    j = lambda kind, status: {'kind': kind, 'status': status}
    assert runs.apply_running([j('apply', 'running')], None, None)
    assert runs.apply_running([], {'past_finish': True}, None) and runs.apply_running([], None, (1, 'apply', 'x'))
    assert not runs.apply_running(
        [j('apply', 'queued'), j('apply', 'failed'), j('review', 'running')], {'past_finish': False}, (1, 'review', 'x')
    )
    p = src('webapp', 'panel.js')
    assert (
        'if (m.making && s.applying) h += \'<p class="pp-note" id="pp-mc-making">A new version is being made. Record results once it is ready.</p>\';'
        in p
    )


def test_the_review_page_finishes_once():
    p = src('review', 'page.html')
    assert 'Finishing the review…' in p and 'finishing' in p
    assert "const allSaved = () => saveState('All changes saved');" in p
    assert (
        "else if (DATA.mode !== 'ocr') { allSaved(); saveNow(); }" in p
    )  # said from the start: nothing moves at the first change


# ------------------------------------------------------------------ the batch page
def test_a_pdf_whose_turn_has_not_come_reads_queued(two):
    s = settings(two, test_batch_from='v8-p7a')
    ready_batch(two, s)
    j = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    jobs.update(s['jobs'], j['id'], status='running')
    st = BT.state(s, 'bb')
    first = st['books'][0]['name']
    assert st['phase'] == 'running' and [b['status'] for b in st['books']] == ['Queued', 'Queued']
    open(os.path.join(BT.folder(s, 'bb'), f'{first}.log'), 'w').close()  # batch_api.sh began it
    assert {b['name']: b['status'] for b in BT.state(s, 'bb')['books']}[first].startswith('Running')


def test_the_app_stopping_is_said_once_and_goes_when_it_answers(tmp_path):
    """batch.js's poll() with an app that stops and comes back; `said` is what a screen reader hears."""
    p = src('webapp', 'batch.js')
    code = (
        r"""const cls = new Set(), said = [], out = [];
const m = {hidden: true, dataset: {}, innerHTML: '', contains: () => false, focus: () => {}, querySelector: q => null,
           classList: {toggle: (c, on) => on ? cls.add(c) : cls.delete(c), contains: c => cls.has(c)}};
const $ = id => id === 'pp-msg' ? m : id === 'bt-body' ? {dataset: {h: 'x'}} : null, document = {activeElement: null}, esc = s => s, START = '', POLL = '';
const live = t => said.push(t), column = () => {}, setTimeout = () => 0, clearTimeout = () => {};
let st = null, primed = false, timer = 0, first = null, up = true; const seen = {};
const api = async () => { if (!up) throw new Error('down'); return [200, {phase: 'x', books: []}]; };
"""
        + part(p, 'function msg(text, ok, focus, undo) {', 'function column(s) {')
        + 'async function poll() {\n  try {\n    let c, s; [c, s] = await api(POLL);\n    if (c === 200) {\n'
        + part(p, "      away = false; const m = $('pp-msg');", '\n')
        + '\n    }\n  } '
        + part(p, "catch (e) {\n    const m = $('pp-msg')", '  const busy')
        + '}\n'
        + r"""
const shows = () => m.hidden ? '' : m.innerHTML.includes('not running') ? 'down' : 'other';
(async () => {
  up = false; await poll(); await poll(); out.push(shows()); up = true; await poll(); out.push(shows());
  msg('Refused.', false); up = false; await poll(); out.push(shows()); up = true; await poll(); out.push(shows());
  (typeof print === 'function' ? print : console.log)(JSON.stringify([out, said.length]));
})();"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [['down', '', 'other', 'other'], 2]  # a refusal is never replaced nor removed


# ------------------------------------------------------------------ buttons and pop-ups
def test_buttons_are_off_while_the_app_answers_and_come_back():
    b = part(src('webapp', 'batch.js'), "panel.addEventListener('click', async e => {", '\n});')
    assert b.count('b.disabled = true;') == 4 and '  finally { b.disabled = false; }' in b
    s = src('webapp', 'shared.js')
    assert (
        "addEventListener('pageshow', ev => { if (ev.persisted) on(); }, { once: true });" in s
    )  # Back to a kept page: usable again
    t = part(src('webapp', 'settings.js'), "$('st-confirm-yes').addEventListener", '\n  });')
    assert (
        t.index('yes.disabled = true;')
        < t.index("api('/api/settings/reset'")
        < t.index('yes.disabled = false; dlg.close();')
    )


def test_loading_is_shown_only_when_a_pop_up_takes_longer():
    s = part(src('webapp', 'shared.js'), 'async function openDialog(url, from, html) {', 'async function submit(e) {')
    assert s.count('Loading…</h2>') == 1 and re.search(
        r"setTimeout\(\(\) => \{ if \(asked !== mine\) return; dlg\.innerHTML = '<h2 id=\"dlg-h\">Loading…</h2>'.*\}, 200\);",
        s,
    )
    assert (
        'if (asked !== mine) return;' in s.split('catch (err) {')[1]
    )  # closed or asked again meanwhile: nothing opens


def test_the_trash_says_when_the_app_stopped():
    t = src('webapp', 'trash.js')
    assert "catch (e) { lost = true; return say('The app is not running, so nothing can be moved.'); }" in t
    assert 'if (c2 !== 200 && lost &&' in t
    assert (
        '<div id="tr-msg" class="pp-msg" role="alert" hidden></div>' in t and "setAttribute('role'" not in t
    )  # an alert before its first words


def test_a_draft_save_is_tried_again_only_when_it_can_work(tmp_path):
    """manual.js's save(): what the bar says and whether another try is set, for each answer to the save."""
    code = (
        r"""const out = [], line = {textContent: '', classList: {toggle: () => {}}}, $ = () => line, API = '', key = 'pac', D = {sha: 'x'}, START = '', live = () => {}, alarm = () => {};
let leaving = false, tries = 0, answer = null; const setTimeout = () => { tries++; return 0; }, clearTimeout = () => {};
const post = async () => { if (!answer) throw new Error('down'); return answer; };
const sec = {p: 'pac', edited: true, saved_at: 't', collect: () => ({})};
"""
        + part(src('webapp', 'manual.js'), '  const RETRY = 5000;', '  sec.changed = () => {')
        + r"""
(async () => {
  for (const a of [null, [409, {error: 'Busy.'}], [409, {error: 'Newer.', stale: true}], [400, {error: 'Too long.'}], [200, {}]]) {
    answer = a; tries = 0; await sec.save(); out.push([line.textContent.split('.')[0], tries]);
  }
  (typeof print === 'function' ? print : console.log)(JSON.stringify(out));
})();"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [
        ['Not saved: the app is not running', 1],
        ['Not saved: Busy', 1],
        ['Not saved: Newer', 0],
        ['Not saved: Too long', 0],
        ['All changes saved', 0],
    ]


def test_reset_says_its_result_beside_the_button(app):
    page = get(app['port'], '/settings')[1].decode()
    assert '<button type="button" id="st-reset">Reset to defaults</button> <span id="st-reset-msg"></span>' in page
    s = src('webapp', 'settings.js')
    assert 'resetSays(d.error || DOWN, true)' in s and 'clearTimeout(ok.timer);' in s and 'checked just now' not in s


# ------------------------------------------------------------------ Review 29's small layout and color items
def test_run_actions_distance_and_the_palettes_own_names():
    c = src('webapp', 'run-page.css')
    assert '--rp-' not in c and '--rp-' not in src('webapp', 'panel.css')
    # Patrick, 2026-12-22: one distance between the cards of every page, 20 px (12 px on a phone); no page sets its own
    p = src('webapp', 'panel.css')
    gap = ':root { --gap: 20px; } @media (max-width: 640px) { :root { --gap: 12px; } }'
    assert gap in p and re.search(r'(?m)^\.pp \{ margin: var\(--gap\) 0;', p)
    assert not re.search(r'section\.pp\.pp:first-of-type \{[^}]*margin', c)
    r = src('review', 'report-page.css')
    assert ':root {--gap:20px}\n@media(max-width:640px){:root {--gap:12px}}' in r  # the report's own sections too
    names = set(re.findall(r'(?<![\w-])(--[\w-]+)\s*:', src('review', 'palette.css') + src('webapp', 'panel.css') + c))
    assert set(re.findall(r'var\((--[\w-]+)', c)) <= names  # every color it uses is defined
