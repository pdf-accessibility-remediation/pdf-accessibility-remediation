"""test_upload_stops.py: "Upload a PDF" (webapp/home.js) when an upload stops early or a second one is tried meanwhile, by running
the page's own code: what is said about each file, what the next page is told, and the button and the file field afterward. No app.

    python -m pytest tests/test_upload_stops.py -q
"""

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from test_dates import js_file_cmd  # noqa: E402

PAGE = """
const els = {}, on = {}, winOn = {}, store = {STORED};
const el = id => ({id, textContent: '', innerHTML: '', hidden: true, disabled: false, value: 'x', focused: 0, tail: '',
  classList: {toggle() {}, add() {}, remove() {}}, contains: () => false, click() {}, focus() { this.focused++; },
  insertAdjacentHTML(_, h) { this.tail += h; }, addEventListener(k, f) { on[id + ':' + k] = f; }});
const $ = id => els[id] = els[id] || el(id);
const addEventListener = (k, f) => { (winOn[k] = winOn[k] || []).push(f); };
const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;'), START = 'Start it again.', gone = [];
const sessionStorage = NO_STORAGE ? {setItem() { throw new Error('full'); }, removeItem() {}} :
  {setItem: (k, v) => { store[k] = v; }, removeItem: k => { delete store[k]; }};
const location = {assign: u => gone.push(u)};
const sent = []; let answers = [], up = true;
const answer = (status, body) => ({status, ok: status < 300, json: async () => { if (body === undefined) throw new Error('no JSON'); return body; }});
const added = (key, more) => answer(201, {book: {key, ...more}});
const fetch = async (url, o) => {
  if (url === '/api/ping') { if (!up) throw new Error('down'); return answer(200, {}); }
  sent.push(decodeURIComponent(o.headers['X-Pdfrem-Filename']));
  const a = await answers.shift(); if (a === 'lost') throw new Error('lost'); return a;
};
const file = n => ({name: n, type: ''}), box = () => $('hm-msg').innerHTML.replace(/<[^>]*>/g, '').replace('×', '');
const notes = () => store['hm-upload-notes'] === undefined ? null : JSON.parse(store['hm-upload-notes']);
const tick = (ms = 0) => new Promise(r => setTimeout(r, ms));
const dropped = names => { const e = {stopped: false, preventDefault() { this.stopped = true; }, dataTransfer: {types: ['Files'], files: names.map(file)}};
  on['hm-drop:drop'](e); return e.stopped; };
const say = x => console.log(JSON.stringify(x));
"""


def run(tmp_path, code, storage=True, stored=None):
    js = open(os.path.join(HERE, 'webapp', 'home.js'), encoding='utf-8').read()
    cut = js[js.index('function msg(') : js.index('const readBlock')]
    cut += js[js.index("const drop = $('hm-drop')") : js.index("if (qp.get('open'))")]
    page = PAGE.replace('{STORED}', json.dumps(stored or {})).replace('NO_STORAGE', json.dumps(not storage))
    cmd = js_file_cmd(page + cut + '\n(async () => {\n' + code + '\n})();', tmp_path)
    if cmd is None or 'node' not in cmd[0]:
        pytest.skip('needs node (timers)')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


UNSURE = 'The app did not confirm whether "{}" was added. Reload the home page and look for it there before you add it again.'
LEFT = {0: [], 1: ['1 remaining file was not uploaded.'], 2: ['2 remaining files were not uploaded.']}
AMBIGUOUS = [
    "'lost'",
    'answer(500)',
    "answer(500, {error: 'It failed.'})",
    'answer(502)',
    'answer(507)',
    'answer(200, {book: {key: "k"}})',
    'answer(201)',
    'answer(201, null)',
    'answer(201, {})',
    'answer(201, {book: null})',
    'answer(201, {book: {}})',
    'answer(201, {book: {key: 7}})',
    "answer(201, {book: {key: ''}})",
    "answer(201, {book: {key: 'a,b'}})",
]


@pytest.mark.parametrize('at', [0, 1, 2])
@pytest.mark.parametrize('what', AMBIGUOUS)
def test_an_answer_that_does_not_say_stops_the_upload(tmp_path, what, at):
    """The first, the middle and the last file. What came before it is added; what comes after it was never tried, and counted."""
    ok = [f"added('k{i}')" for i in range(at)]
    out = run(
        tmp_path,
        f"""answers = [{', '.join([*ok, what])}];
await upload(['a.pdf', 'b.pdf', 'c.pdf'].map(file));
say({{sent, gone, notes: notes(), box: box(), off: $('hm-choose').disabled, value: $('hm-file').value}});""",
    )
    names = ['a.pdf', 'b.pdf', 'c.pdf']
    lines = [UNSURE.format(names[at]), *LEFT[2 - at]]
    assert out['sent'] == names[: at + 1] and out['off'] is False and out['value'] == ''
    if at:
        assert out['gone'] == ['/?added=' + ','.join(f'k{i}' for i in range(at))] and out['notes'] == lines
    else:
        assert out['gone'] == [] and out['notes'] is None and out['box'] == ' '.join(lines)


@pytest.mark.parametrize('status', [400, 403, 409, 411, 413, 415, 507])
def test_a_refusal_goes_on_with_the_next_file(tmp_path, status):
    out = run(
        tmp_path,
        f"""answers = [answer({status}, {{error: 'Why not.'}}), added('k', {{locked: true}}), answer(404)];
await upload(['a.pdf', 'b.pdf', 'notes.txt', 'c.pdf'].map(file)); say([sent, gone, notes()]);""",
    )
    assert out == [
        ['a.pdf', 'b.pdf', 'c.pdf'],
        ['/?added=k'],
        [
            'Not added: "a.pdf": Why not. "notes.txt" isn\'t a PDF. "c.pdf": it was not added.',
            '"b.pdf" was added, but it is locked with a password: add an unlocked copy.',
        ],
    ]


def test_an_app_that_stopped_keeps_the_page_and_its_message(tmp_path):
    """There is nothing to open the next page with, so what happened is said here."""
    out = run(
        tmp_path,
        """up = false; answers = [added('k'), 'lost'];
await upload(['a.pdf', 'b.pdf', 'c.pdf', 'd.pdf'].map(file)); say([gone, box(), $('hm-msg').tail, $('hm-choose').disabled]);""",
    )
    assert out[0] == [] and out[3] is False and 'href="/?added=k">Show the added PDFs</a>' in out[2]
    assert out[1] == (
        '1 PDF was added. ' + UNSURE.format('b.pdf') + ' 2 remaining files were not uploaded. '
        'The app is not running. Start it again.'
    )


def test_without_storage_everything_is_said_here(tmp_path):
    out = run(
        tmp_path,
        """answers = [added('k'), answer(409, {error: 'In the list.'}), answer(500)];
await upload(['a.pdf', 'b.pdf', 'c.pdf', 'd.pdf'].map(file)); say([gone, box(), $('hm-msg').tail]);""",
        storage=False,
    )
    assert out[0] == [] and 'Show the added PDFs' in out[2]
    assert out[1] == (
        '1 PDF was added. Not added: "b.pdf": In the list. '
        + UNSURE.format('c.pdf')
        + ' 1 remaining file was not uploaded.'
    )


def test_an_earlier_uploads_message_is_not_said_again(tmp_path):
    out = run(
        tmp_path,
        "answers = [added('k')]; await upload([file('a.pdf')]); say([gone, notes()]);",
        stored={'hm-upload-notes': '["old"]'},
    )
    assert out == [['/?added=k'], None]


# ------------------------------------------------------------------ one upload at a time
TURNED = 'An upload was already in progress, so {} not added. Add {} again once the upload ends.'


@pytest.mark.parametrize(
    'second',
    [
        "dropped(['x.pdf', 'y.pdf'])",
        "($('hm-file').files = [file('x.pdf'), file('y.pdf')], on['hm-file:change'](), true)",
    ],
)
def test_files_that_come_meanwhile_are_turned_away_in_words(tmp_path, second):
    """Dropped, or from a file window that was open already. Nothing is sent for them, and the words stay while the next file goes."""
    out = run(
        tmp_path,
        f"""let go; answers = [new Promise(r => {{ go = r; }}), new Promise(() => {{}})];
const first = upload(['a.pdf', 'b.pdf'].map(file)); await tick();
const stopped = {second}; const during = box(); await tick(80); const live = $('hm-live').textContent;
go(added('k')); await tick(); say([stopped, during, live, box(), sent, $('hm-choose').disabled, $('hm-file').value]); process.exit(0);""",
    )
    words = TURNED.format('2 other files were', 'them')
    assert out == [
        True,
        'Adding 1 of 2: "a.pdf"… ' + words,
        words,
        'Adding 2 of 2: "b.pdf"… ' + words,
        ['a.pdf', 'b.pdf'],
        True,
        '',
    ]


def test_they_are_counted_and_said_on_the_next_page_too(tmp_path):
    out = run(
        tmp_path,
        """let go; answers = [new Promise(r => { go = r; })];
const first = upload([file('a.pdf')]); await tick(); dropped(['x.pdf']); go(added('k')); await first;
const before = notes(); dropped(['y.pdf']); say([gone, before, notes(), sent]);""",
    )
    assert out == [
        ['/?added=k'],
        [TURNED.format('1 other file was', 'it')],
        [TURNED.format('2 other files were', 'them')],  # dropped while the next page was on its way
        ['a.pdf'],
    ]


@pytest.mark.parametrize('how', ["answer(409, {error: 'No.'})", "'lost'", 'answer(500)'])
def test_the_next_upload_works_after_every_end(tmp_path, how):
    out = run(
        tmp_path,
        f"""answers = [{how}, added('k')]; await upload([file('a.pdf')]);
const said = box(); await upload([file('a.pdf')]); say([said.length > 0, sent, gone, $('hm-msg').focused > 0]);""",
    )
    assert out == [True, ['a.pdf', 'a.pdf'], ['/?added=k'], True]


def test_two_drops_in_one_moment_send_one(tmp_path):
    out = run(
        tmp_path,
        """answers = [added('k'), added('l')]; dropped(['a.pdf']); dropped(['b.pdf']); await tick(20); say([sent, gone, notes()]);""",
    )
    assert out == [['a.pdf'], ['/?added=k'], [TURNED.format('1 other file was', 'it')]]


def test_back_to_the_page_as_it_was_left_takes_a_new_upload(tmp_path):
    out = run(
        tmp_path,
        """answers = [added('k'), added('l')]; await upload([file('a.pdf')]);
winOn.pageshow.forEach(f => f({persisted: true})); await upload([file('b.pdf')]); say([sent, gone]);""",
    )
    assert out == [['a.pdf', 'b.pdf'], ['/?added=k', '/?added=l']]


def test_a_drop_never_opens_the_file_in_this_tab(tmp_path):
    """Anywhere on the page, also during an upload; a drop with no file in it is left alone and sends nothing."""
    out = run(
        tmp_path,
        """answers = [new Promise(() => {})]; upload([file('a.pdf')]); await tick();
const got = []; for (const k of ['dragover', 'drop']) for (const types of [['Files'], ['text/plain']]) {
  let stopped = false; winOn[k].forEach(f => f({preventDefault() { stopped = true; }, dataTransfer: {types}})); got.push(stopped); }
const before = box(); dropped([]); say([got, before === box(), dropped(['b.pdf']), sent]); process.exit(0);""",
    )
    assert out == [[True, False, True, False], True, True, ['a.pdf']]
