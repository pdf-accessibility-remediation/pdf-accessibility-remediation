"""test_qa_fixes.py: six faults a hands-on test of the app found: "Finish review" refusing for word forms it never named,
the pages of "OCR Text Review" drawn squashed, the home page's "Processing" after a job ended, a batch's side list still
"Ready" after a PDF shipped, a rejected `language` decision reported as if it changed the PDF, and "to complete before
shipping" on a PDF that has shipped. The pages' own JavaScript runs in node or jsc. No book, no model, no paid call.

    python -m pytest tests/test_qa_fixes.py -q
"""

import os, re, sys, json, shutil, subprocess
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
import langpdf  # noqa: E402
import test_dates  # noqa: E402
import report_html  # noqa: E402
from lib import release as REL  # noqa: E402
from review import core  # noqa: E402
from webapp import batches as BT  # noqa: E402
from test_loading_states import src, js, part  # noqa: E402
from test_ship import ready_run, ship_entry, chk, FIVE, PAC_OK, SR_OK  # noqa: E402
from test_untagged_state import make_run, rec  # noqa: E402
from test_webapp import setup, settings  # noqa: E402,F401
from test_batches import two, ready_batch  # noqa: E402,F401


def run(*argv):
    subprocess.run([sys.executable, *map(str, argv)], cwd=PIPE, check=True, capture_output=True, text=True, timeout=300)


# ------------------------------------------------------------------ M1: what is left under "Languages" is counted and named
LEFT = r"""
let said = null, went = null, listed = null;
const esc = s => String(s), fmtN = n => String(n), langBox = 'languages';
function msg(t) { said = t; }
function goTo(el) { went = el; }
function showLeft(t) { listed = t; }
"""


@pytest.mark.parametrize(
    'ids,said,went,listed',
    [
        (['language:x|a', 'language:x|b'], '2 word forms under "Languages" are not decided.', 'languages', None),
        (['language:x|a'], '1 word form under "Languages" is not decided.', 'languages', None),
        (
            ['dictionary_rule'],
            'The Dictionary Language Rule under "Languages" has not been confirmed.',
            'languages',
            None,
        ),
        (
            ['figures:f1', 'language:x|a'],
            None,
            None,
            '1 word form under "Languages" is not decided. 1 decision is not reviewed.',
        ),
        (['figures:f1', 'figures:f2'], None, None, '2 decisions are not reviewed.'),
    ],
)
def test_a_refused_finish_goes_to_what_is_left(tmp_path, ids, said, went, listed):
    page = src('review', 'page.html')
    code = (
        LEFT
        + part(page, 'function showLangLeft(', '// names of buttons, views and sections')
        + f'\nshowUnreviewed({{ unreviewed: {json.dumps(ids)}, error: "e" }});'
    )
    assert js(tmp_path, code, '[said, went, listed]') == [said, went, listed]


def test_the_finish_dialog_counts_the_word_forms_left():
    """The count the server compares (core.unreviewed) holds the word forms and the Dictionary Language Rule too; the dialog
    offers a way to them, and "Finish review" is refused in "Languages" when only they are left."""
    page = src('review', 'page.html')
    ask = part(page, 'async function askFinish()', 'async function finishNow(')
    assert 'answer = { unreviewed: n + lg + (drLeft ? 1 : 0) };' in ask and 'Math.max(langLeft(), ' in ask
    assert re.search(r"\(lg \|\| drLeft \? '<button type=\"button\" data-f=\"lang\">Show \"Languages\"</button>'", ask)
    assert "if (s === 200 && b.needs === 'unreviewed') return showUnreviewed(b);" in page


def test_the_finish_dialog_lists_only_what_applies():
    """#227 (347): a list with one line for each fact, then where the name and notes go. The two "Show …" buttons lead there without a message:
    only a refused "Finish review" is an error."""
    page = src('review', 'page.html')
    ask = part(page, 'async function askFinish()', 'async function finishNow(')
    assert (
        "<ul class=\"fin-list\">' + says.map(s => '<li>' + s + '</li>').join('') + '</ul>'" in ask
        and '].filter(Boolean);' in ask
    )
    assert (
        '<p class="fin-note">The session name and notes are saved to "Session History."</p></div>' in ask
        and 'go to "Session History."' not in page
    )
    says = part(ask, 'const says = [', '].filter(Boolean);')
    for w in (
        'marked "accepted without review", and "Ready to Ship?" stays No.',
        'Every decision has a choice.',
        '"Finish review" leaves dictionary-rule word forms untagged, and "Language Tags" in "Ready to Ship?" stays Not Reviewed.',
        '(the PDF\\\'s own tags stay as they are), and "Language Tags" in "Ready to Ship?" stays Not Reviewed.',
        'Every word form under "Languages" is decided.',
        '"Finish review" re-applies the reviewed order (no AI request).',
        'An OCR verdict is recorded on its own under "OCR Text", not with "Finish review."',
        '"OCR Text" will require a new approval.',
        'the page images stay as they are.',
    ):
        assert w in says, w
    closed = part(ask, 'dlg.onclose = () => {', 'openModal(dlg)')
    assert 'showLeft(' not in closed and 'showLangLeft(' not in closed and 'msg(' not in closed
    assert (
        "setView('left')" in closed
        and "answer === 'lang') goTo(langBox)" in closed
        and page.count('showLeft(') == 2 + page.count('function showLeft(') - 1
    )


def test_what_has_no_choice_stands_first_in_the_finish_dialog(tmp_path, monkeypatch):
    from test_hidden_lines_list import drawn

    group = lambda n: {
        'id': f'add:heading_group:g{n}',
        'kind': 'heading_group',
        'target': f'g{n}',
        'page': 1,
        'options': ['H2', 'H3'],
        'offer': {
            'kind': 'capitals',
            'level': 'H2',
            'lines': [
                {'obj': f'{n} 0', 'text': 'A LINE', 'page': 1, 'on': True, 'box': [0, 0, 9, 9], 'vis': [0, 0, 99, 99]}
            ],
        },
    }
    one, two = drawn(
        tmp_path,
        monkeypatch,
        say='[approvalsLine().filter(Boolean), (state.additions.push({ kind: "heading_group", target: "g1", value: { level: "H2", on: ["1 0"] } }), leave(HG[1]), approvalsLine().filter(Boolean))]',
        addable={'heading_group': [group(1), group(2), group(3)]},
    )
    assert one == ['<b>3 groups under "Lines That Look Like Headings" have no choice</b> and stay as they are.']
    assert two == [
        '<b>1 group under "Lines That Look Like Headings" has no choice</b> and stays as it is.',
        '1 line under "Lines That Look Like Headings" will be made headings.',
        'By choice: 1 group of lines left as it is.',
    ]


# ------------------------------------------------------------------ M2: a page beside its OCR text keeps its proportions
def test_the_ocr_text_pages_keep_their_proportions():
    """A card's pictures are held to 220px high; the page beside its OCR text is not, whatever width its own style gives."""
    page = src('review', 'page.html')
    a = page.index('.imgs img {')
    b = page.index('.ocr-pair .imgs img {')
    rule = page[b : page.index('}', b)]
    assert a < b and all(x in rule for x in ('width: auto', 'height: auto', 'max-height: none', 'object-fit: contain'))
    assert 'max-width: 100%' in part(page, '.ocr-pair img {', '}')


# ------------------------------------------------------------------ N1: the home page's rows follow the jobs
HOME = r"""
let said = [], drawn = 0, ok = true; const seen = {}, places = {}; let primed = false, refreshWs = async () => { drawn++; return ok; }, stale = false, first = null;
const CAN_CHANGE = ['queued', 'running', 'needs-spend', 'interrupted'], START = '';
const boxes = { 'hm-active': { dataset: {} }, 'hm-act-sec': {} }, $ = id => boxes[id];
const esc = s => String(s), enc = esc, jobLine = j => j.status, href = j => '';
function live(t) { said.push(t); }
function setTimeout() {}
let answer = []; async function fetch() { return { json: async () => answer }; }
const job = st => [{ id: 'j1', kind: 'apply', run: 'b/r', book_name: 'Book', action: 'Apply', status: st }];
"""


def _async(tmp_path, code, value):
    """`value` once the page's promises are settled."""
    cmd = test_dates.js_file_cmd(
        code + f'\nmain().then(() => (typeof print === "function" ? print : console.log)(JSON.stringify({value})));',
        tmp_path,
    )
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_a_job_that_ends_redraws_my_workspace(tmp_path):
    """Once when it ends, never while nothing changes; a redraw that had to wait (a menu open) is tried again."""
    poll = part(src('webapp', 'home.js'), 'async function poll() {', 'function startActive()')
    code = (
        HOME
        + poll
        + """
let counts = [];
async function main() {
  for (const [st, can] of [['running', true], ['running', true], ['done', true], ['done', true]]) { answer = job(st); ok = can; await poll(); counts.push(drawn); }
  answer = job('running'); ok = false; await poll(); counts.push(drawn);
  await poll(); counts.push(drawn);
  ok = true; await poll(); counts.push(drawn); await poll(); counts.push(drawn);
}"""
    )
    assert _async(tmp_path, code, '[counts, said]') == [[0, 0, 1, 1, 2, 3, 4, 4], ['Book: Apply finished.']]


def test_my_workspace_is_redrawn_in_place(tmp_path):
    """The rows come from the address as it is (its filter and search); never over an open menu, a name box, a pop-up or a
    search being typed, checked again when the answer comes; an answer older than the person's own change is dropped."""
    home = src('webapp', 'home.js')
    code = part(home, 'function wsInUse() {', "if (ws) {\n  ws.addEventListener('submit'")
    stub = (
        r"""
let refreshWs = null, asked = 0, urls = [], busy = false, during = () => {}; const location = { pathname: '/', search: '?show=ready' };
const document = { activeElement: null, querySelector: () => null }, q = { value: '', defaultValue: '' }, $ = () => q;
const ws = { innerHTML: 'old', contains: () => false, querySelector: s => busy && s.includes('hm-more') ? {} : null };
async function fetchWs(u) { urls.push(u); during(); return { innerHTML: 'new' }; }
"""
        + code
        + """
const out = [];
async function once(f) { ws.innerHTML = 'old'; busy = false; q.value = ''; during = () => {}; f(); out.push([await refreshWs(), ws.innerHTML]); }
async function main() {
  await once(() => {});
  await once(() => { busy = true; });
  await once(() => { q.value = 'typed'; });
  await once(() => { during = () => { busy = true; }; });
  await once(() => { during = () => { asked++; }; });
}"""
    )
    assert _async(tmp_path, stub, '[out, urls]') == [
        [[True, 'new'], [False, 'old'], [False, 'old'], [False, 'old'], [False, 'old']],
        ['/?show=ready'] * 3,
    ]


def test_a_refresh_never_draws_over_a_filter_chosen_meanwhile(tmp_path):
    """The two overlap both ways: a refresh asked for before the click, and one asked for while the filter's own answer is on
    its way (at the address before the click). Either one's answer, coming last, is dropped, and the next look tries again."""
    home = src('webapp', 'home.js')
    code = (
        """
let refreshWs = null, asked = 0, swaps = 0, waits = []; const location = { pathname: '/', search: '' }, history = { replaceState() {} };
const document = { activeElement: null, querySelector: () => null }, q = { value: '', defaultValue: '' }, $ = () => q, live = () => {}, closeMenu = () => {};
const ws = { innerHTML: 'old', contains: () => false, querySelector: () => null };
function fetchWs(u) { return new Promise(done => waits.push(x => done({ innerHTML: x }))); }
"""
        + part(home, 'function wsInUse() {', "if (ws) {\n  ws.addEventListener('submit'")
        + part(home, 'async function swap(', '\n}\n')
        + """
}
const out = [];
async function main() {
  let r = refreshWs(), s = swap('/?show=ready'); waits[1]('filtered'); await s; waits[0]('all'); out.push(await r, ws.innerHTML);
  waits = []; s = swap('/?show=ready'); r = refreshWs(); waits[0]('filtered'); await s; waits[1]('all'); out.push(await r, ws.innerHTML);
}"""
    )
    assert _async(tmp_path, code, 'out') == [False, 'filtered', False, 'filtered']


def test_of_two_quick_filter_clicks_the_second_one_shows(tmp_path):
    """Its rows and its address, whichever answer comes first, with a refresh between them too; and a first one that fails
    late does not take the person to its page."""
    code = (
        """
let asked = 0, swaps = 0, waits = [], at = '/', went = []; const location = { assign: u => went.push(u) }, history = { replaceState: (a, b, u) => { at = u; } };
const live = () => {}, closeMenu = () => {}, ws = { innerHTML: 'old', querySelector: () => null };
function fetchWs(u) { return new Promise((done, fail) => waits.push(x => x ? done({ innerHTML: x }) : fail(new Error('404')))); }
"""
        + part(src('webapp', 'home.js'), 'async function swap(', '\n}\n')
        + """
}
const out = [];
async function two(inOrder, one, between) {                       // one: the first click's rows, or null: its answer fails
  waits = []; ws.innerHTML = 'old'; at = '/';
  const a = swap('/?show=one'); if (between) asked++; const b = swap('/?show=two');
  for (const i of inOrder ? [0, 1] : [1, 0]) { waits[i](i ? 'two' : one); await (i ? b : a); }
  out.push([ws.innerHTML, at]);
}
async function main() { await two(true, 'one'); await two(false, 'one'); await two(false, 'one', true); await two(false, null); }"""
    )
    assert _async(tmp_path, code, '[out, went]') == [[['two', '/?show=two']] * 4, []]


# ------------------------------------------------------------------ N2: the batch's side list follows the PDF's status
def test_shipping_changes_the_pdfs_key_and_the_side_list_is_asked_at_once(tmp_path):
    p = src('webapp', 'panel.js')
    key = part(p, 'const nowKey = ', 'async function poll(force)')
    a = "{ manual: { status: { name: 'Ready' } }, jobs: [{ id: 1, status: 'done' }] }"
    b = "{ manual: { status: { name: 'Shipped' } }, jobs: [{ id: 1, status: 'done' }] }"
    same = "{ manual: { status: { name: 'Ready' } }, jobs: [{ id: 1, status: 'done', step: 'x' }], at: 2 }"
    assert js(tmp_path, key, f'[nowKey({a}) === nowKey({b}), nowKey({a}) === nowKey({same})]') == [False, True]
    assert 'if (before && nowKey(before) !== nowKey(b) && window.Pdfrem.batchNow) window.Pdfrem.batchNow();' in p
    b_ = src('webapp', 'batch.js')
    assert b_.index('window.Pdfrem.batchNow = poll;') < b_.index('if (!ON_PAGE) poll();')


def test_an_older_answer_never_undoes_a_newer_one(tmp_path):
    """Asked again at once, two answers can be under way: the first one's, coming last, says "Ready" and is not drawn."""
    poll = part(src('webapp', 'batch.js'), 'let timer = null, asks = 0', 'window.Pdfrem.batchPage')
    head = poll[: poll.index("const bb = $('bt-body');")]
    code = (
        """
let away = false, primed = false, st = null; const seen = {}, POLL = '', drawn = [], waits = [];
const $ = () => null, drop = () => {}, live = () => {};
function clearTimeout() {}
function column(s) { drawn.push(s.books[0].status); }
function api() { return new Promise(done => waits.push(x => done([200, { books: [{ name: 'b', book: 'B', status: x }] }]))); }
"""
        + head
        + """ } } catch (e) { throw e; } }
async function main() {
  const p1 = poll(), p2 = poll();
  waits[1]('Shipped'); await p2; waits[0]('Ready'); await p1;
}"""
    )
    assert _async(tmp_path, code, 'drawn') == ['Shipped']


def test_the_side_lists_answer_reads_shipped_as_soon_as_the_shipment_is_recorded(two, tmp_path):
    """The app's own answer is never behind: it is read from the PDF's folder each time it is asked."""
    s = settings(two, test_batch_from='v8-p7a')
    ready_batch(two, s)
    base = os.path.join(str(two), 'runs', 'batches', 'bb')
    name = sorted(d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d)))[0]
    R, _, sha = ready_run(tmp_path, 'made')
    dst = os.path.join(base, name)
    shutil.copytree(R, dst, dirs_exist_ok=True)
    status = lambda: next(b['status'] for b in BT.state(s, 'bb', with_dashboard=False)['books'] if b['name'] == name)
    was = status()
    core.save(os.path.join(dst, 'release', 'shipped.json'), [ship_entry(sha)])
    assert (was, status()) == ('Ready', 'Shipped')


# ------------------------------------------------------------------ N7: rejecting `language` leaves the PDF as it was
KANA = {'language': {'kana_runs': 'ja'}}


def _applied(tmp_path, name, wo):
    p = langpdf.build(
        str(tmp_path / 'src.pdf'), [{'font': 'F2', 'text': '地獄と極楽'}, {'text': 'Plain English text.'}]
    )
    w = tmp_path / f'{name}.json'
    w.write_text(json.dumps(wo))
    out = tmp_path / f'{name}.pdf'
    run('apply.py', p, w, out)
    return out.read_bytes()


def test_the_pdf_is_the_same_with_and_without_the_kana_instruction(tmp_path):
    """Only Japanese uses kana, so apply.py reads it as Japanese on every book: approving or rejecting the AI's `language`
    decision writes the same file, byte for byte. Another language in it does change the file."""
    kept, rejected = _applied(tmp_path, 'kept', KANA), _applied(tmp_path, 'rejected', {})
    assert kept == rejected and b'(ja)' in rejected
    assert _applied(tmp_path, 'other', {'language': {'kana_runs': 'ko'}}) != rejected


def _reviewed_report(tmp_path, change):
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    p = langpdf.build(str(tmp_path / 'src.pdf'), [{'font': 'F2', 'text': '地獄と極楽'}])
    (R / 'workorder.json').write_text('{"schema": "workorder/0.2"}')
    run('apply.py', p, R / 'workorder.json', R / 'book.pdf')
    run('verify.py', p, R / 'book.pdf')
    (R / 'review.json').write_text(
        json.dumps(
            {'reviewer': 'Kim', 'date': '2026-11-01', 'method': 'the review page', 'counts': {}, 'changes': [change]}
        )
    )
    run('report.py', R, A, '--keep')
    return (R / 'review.md').read_text(encoding='utf-8')


SAME = 'made no difference to the PDF'


@pytest.mark.parametrize(
    'change,same',
    [
        ({'where': 'language', 'change': 'removed', 'ai': {'kana_runs': 'ja'}}, True),
        ({'where': 'language', 'change': 'removed', 'ai': {'kana_runs': 'ja', 'runs': []}}, True),
        ({'where': 'language', 'change': 'edited', 'ai': {'kana_runs': 'ja'}, 'person': {'kana_runs': 'ko'}}, False),
        (
            {
                'where': 'language',
                'change': 'removed',
                'ai': {'kana_runs': 'ja', 'runs': [{'pages': '1', 'lang': 'zh'}]},
            },
            False,
        ),
        ({'where': 'figures', 'id': 'f1', 'change': 'removed', 'ai': {'alt': 'A map'}}, False),
    ],
)
def test_the_report_says_when_a_rejected_language_decision_changed_nothing(tmp_path, change, same):
    md = _reviewed_report(tmp_path, change)
    row = next(
        l for l in md.splitlines() if l.startswith(f'| {change["where"].capitalize()} |')
    )  # named as its card is
    assert (f'| {change["change"]} (the PDF is the same) |' in row) is same and (SAME in md) is same


def test_the_language_card_says_the_pdf_is_the_same_either_way(tmp_path):
    """The same decisions as the report's: an empty list of runs is no list."""
    page = src('review', 'page.html')
    case = part(page, "    case 'language': return", "    case 'deferrals': return")
    code = "const KEY_WORDS = { language: 'general' };\nfunction words(a) { switch ('language') {\n" + case + '} }'
    asks = [
        {'kana_runs': 'ja'},
        {'kana_runs': 'ja', 'runs': []},
        {'kana_runs': 'ko'},
        {'kana_runs': 'ja', 'runs': [{'pages': '1', 'lang': 'zh'}]},
        {'runs': []},
        None,
    ]
    said = js(tmp_path, code, json.dumps(asks) + '.map(words)')
    assert ['so the PDF is the same if you approve or reject this card.' in s for s in said] == [
        True,
        True,
        False,
        False,
        False,
        False,
    ]
    assert said[2:] == ['general'] * 4


# ------------------------------------------------------------------ N11: an approval withdrawn after the PDF shipped
def _report(tmp_path, shipped, other=False):
    """The report of a PDF that shipped (or whose earlier version did), its OCR text set to "Not Approved" since."""
    R = make_run(tmp_path, 'b', rec(chars=0, objects=0))
    g = report_html.glance_of(R)
    for s in g['ship']:
        s['ok'] = not (
            s['what'] == 'OCR text approved' or (other and s['what'] == 'Work order approved on the review page')
        )
        if s['what'] == 'OCR text approved':
            s['text'] = 'Not Approved (Kim on November 1, 2026)'
    g['safety'] = FIVE
    d = core.load(os.path.join(R, 'record.json'))
    sha = d['document']['output_sha256']
    core.save(os.path.join(R, 'record.json'), dict(d, glance=g))
    os.makedirs(os.path.join(R, 'release'))
    core.save(
        os.path.join(R, 'release', 'checks.json'),
        {'schema': REL.SCHEMA, 'pac': [chk(sha, PAC_OK)], 'screen_reader': [chk(sha, SR_OK)]},
    )
    core.save(os.path.join(R, 'release', 'shipped.json'), [ship_entry(sha if shipped else 'b' * 64)])
    report_html.review_html(R)
    with open(os.path.join(R, 'review.html'), encoding='utf-8') as f:
        return f.read()


WARN = 'the OCR text approval changed after this PDF was shipped. The shipped copy has not changed.'


def test_a_shipped_pdf_whose_ocr_approval_changed_says_so(tmp_path):
    h = _report(tmp_path, True)
    assert re.search(r'Status: <strong>Shipped', h) and WARN in h and 'before shipping' not in h
    assert re.search(r'<section class="ship pending"', h)


def test_another_requirement_no_longer_met_is_counted(tmp_path):
    h = _report(tmp_path, True, other=True)
    assert (
        'the OCR text approval changed and 1 requirement is no longer met after this PDF was shipped.' in h
        and 'before shipping' not in h
    )


def test_a_newer_version_still_has_steps_before_shipping(tmp_path):
    h = _report(tmp_path, False)
    assert 'to complete before shipping.' in h and 'after this PDF was shipped' not in h


def test_the_status_says_whether_the_current_file_is_the_shipped_one():
    rel = dict(REL.empty(), shipped=[ship_entry('a' * 64)])
    assert REL.status(rel, 'a' * 64, False)['shipped_current'] is True
    assert REL.status(rel, 'b' * 64, False)['shipped_current'] is False
