"""test_stale_evaluation.py: an evaluation page left open while its part changes somewhere else (review/manual.py revision(),
webapp/manual.js): a save or a record is taken only from what is stored now, a newer draft is never cleared or written over, and
nothing entered is lost without a word. The rules on a synthetic run; the page in a small stand-in for a browser
(tests/evaluation_tabs.js) against the running app. No book, no model.

    python -m pytest tests/test_stale_evaluation.py -q
"""

import html, itertools, json, os, subprocess, sys, threading
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from webapp import manualpage as MP, runmeta as RM  # noqa: E402
from review import core, manual as M, sessions as S  # noqa: E402
from lib import release as REL  # noqa: E402
from test_dates import js_file_cmd, js_runner  # noqa: E402
from test_webapp import setup  # noqa: E402,F401  (a fixture)
from test_webapp_checks import PAC, RUN, js, make_run, mapp, req, seen  # noqa: E402,F401  (fixtures)

SR = {
    'by': 'Lee',
    'fields': {'screen_reader': 'NVDA 2026.1'},
    'items': {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']},
}
OTHER = {**PAC, 'items': {**PAC['items'], 'contrast': {'result': 'fail', 'note': 'grey on grey'}}}
FULL = {'pac': PAC, 'screen_reader': SR}
T = '2026-11-01T10:00:0{}.000Z'.format
quiet = lambda *a: None


@pytest.fixture
def R(tmp_path):
    return make_run(str(tmp_path / 'r'), record_sha=True)


def shown(R, sec='pac'):
    """(base_revision, sha) of a page opened now."""
    st = MP.state(R, 'r')
    return st['sections'][sec]['base_revision'], st['sha']


def draft(R, base, sha, data, at, sec='pac'):
    body = {'data': data, 'saved_at': at, 'for_sha256': sha, 'base_revision': base}
    return M.page_draft(R, sec, body)['base_revision']


def record(R, base, sha, data=PAC, at=None, sec='pac'):
    body = {'data': data, 'draft_saved_at': at, 'shown_sha256': sha, 'base_revision': base}
    return M.page_record(R, sec, body, quiet)


def files(R):
    out = []
    for f in (REL.paths(R)['checks'], M.drafts_path(R), os.path.join(R, 'record.json')):
        out.append(open(f, encoding='utf-8').read() if os.path.exists(f) else None)
    return out


def refused(R, call, why=None):
    """Stale, and not one byte of the run's records written."""
    was = files(R)
    with pytest.raises(M.Stale) as e:
        call()
    assert files(R) == was
    assert str(e.value) == (why or M.STALE)


# ------------------------------------------------------------------ the mark
def test_the_mark_is_the_parts_own(R):
    base, sha = shown(R)
    other, _ = shown(R, 'screen_reader')
    assert base == shown(R)[0] and base != other  # the same for the same state; each part its own
    data = json.loads(MP.page(R, 'r').split('id="mc-data">')[1].split('</script>')[0])
    assert (
        data['sections']['pac']['base_revision'] == base and data['sections']['screen_reader']['base_revision'] == other
    )
    b1 = draft(R, base, sha, PAC, T(1))
    assert b1 == shown(R)[0] != base and shown(R, 'screen_reader')[0] == other
    record(R, b1, sha, at=T(1))
    b2 = shown(R)[0]
    assert b2 not in (base, b1) and shown(R, 'screen_reader')[0] == other
    record(R, other, sha, SR, sec='screen_reader')  # PAC recorded meanwhile never makes the other part's page old
    assert shown(R)[0] == b2
    assert [len(REL.load(R)['checks'][s]) for s in REL.SECTIONS] == [1, 1]


def test_a_mark_that_is_missing_or_not_one_is_refused(R):
    base, sha = shown(R)
    for bad in (
        None,
        '',
        0,
        1,
        True,
        [],
        [base],
        {},
        base.split('.')[0],
        base + 'x',
        base.upper(),
        '.' + base.split('.')[1],
    ):
        refused(R, lambda bad=bad: draft(R, bad, sha, PAC, T(1)))
        refused(R, lambda bad=bad: record(R, bad, sha, at=T(1)))


def test_a_mark_follows_every_part_of_the_state(R):
    rel, sha = REL.load(R), 'a' * 64
    one = {'data': {'x': 1}, 'saved_at': T(1), 'for_sha256': sha}
    entries = [{}, one, {**one, 'data': {'x': 2}}, {**one, 'saved_at': T(2)}, {**one, 'for_sha256': 'b' * 64}]
    entries += [{'cleared': T(1)}, {'cleared': T(2)}]
    first = {'id': 1, 'recorded': 'x', 'items': {}}
    lists = [[], [first], [{**first, 'recorded': 'y'}], [first, {**first, 'id': 2}]]
    marks = []
    for xs, e, h in itertools.product(lists, entries, (sha, 'b' * 64, None)):
        marks.append(M.revision('pac', {**rel, 'checks': {**rel['checks'], 'pac': xs}}, e, h))
    assert len(set(marks)) == len(marks)


# ------------------------------------------------------------------ what happened since × what the page sends
SINCE = ('nothing', 'draft', 'recorded', 'command', 'pdf')


def change(R, what, sec='pac'):
    base, sha = shown(R, sec)
    if what == 'draft':
        draft(R, base, sha, OTHER if sec == 'pac' else {'notes': 'newer'}, T(5), sec)
    elif what == 'recorded':
        record(R, base, sha, FULL[sec], T(6), sec)
    elif what == 'command':
        M.record(R, sec, FULL[sec], shown_sha=sha, say=quiet, batch=False)
    elif what == 'pdf':
        with open(os.path.join(R, 'sample_remediated.pdf'), 'ab') as f:
            f.write(b'\n% another version\n')


@pytest.mark.parametrize('sec', REL.SECTIONS)
@pytest.mark.parametrize('kept', (False, True), ids=('blank', 'with a draft'))
@pytest.mark.parametrize('what', SINCE)
def test_nothing_from_an_older_page_is_taken(R, what, kept, sec):
    """Whatever its times say: an older page's clock may run ahead."""
    base, sha = shown(R, sec)
    if kept:
        base = draft(R, base, sha, {'notes': 'mine'}, T(1), sec)
    change(R, what, sec)
    why = M.CHANGED if what == 'pdf' else M.STALE
    for at in (T(2), T(5), T(9)):
        if what == 'nothing':
            break
        refused(R, lambda at=at: draft(R, base, sha, FULL[sec], at, sec), why)
        refused(R, lambda at=at: record(R, base, sha, FULL[sec], at, sec), why)
    if what != 'nothing':
        refused(R, lambda: record(R, base, sha, FULL[sec], None, sec), why)
        return
    base = draft(R, base, sha, FULL[sec], T(2), sec)
    assert record(R, base, sha, FULL[sec], T(2), sec)['id'] == 1


def test_the_other_part_changing_is_no_reason_to_refuse(R):
    base, sha = shown(R)
    for what in ('draft', 'recorded', 'command'):
        change(R, what, 'screen_reader')
    base = draft(R, base, sha, PAC, T(1))
    assert record(R, base, sha, at=T(1))['id'] == 1


# ------------------------------------------------------------------ the time and the answers of the draft
@pytest.mark.parametrize('stored', ('live', 'cleared', 'another version'))
@pytest.mark.parametrize('at', ('older', 'same', 'newer', 'none'))
@pytest.mark.parametrize('same', (True, False), ids=('same answers', 'other answers'))
def test_a_record_from_what_is_stored_now(R, stored, at, same):
    base, sha = shown(R)
    if stored == 'cleared':
        record(R, draft(R, base, sha, PAC, T(5)), sha, at=T(5))
    else:
        M.save_draft(R, 'pac', PAC, T(5), sha if stored == 'live' else 'f' * 64, wait=1)
    base, n = shown(R)[0], len(REL.load(R)['checks']['pac'])
    call = lambda: record(
        R, base, sha, PAC if same else OTHER, {'older': T(4), 'same': T(5), 'newer': T(6), 'none': None}[at]
    )
    good = (
        at == 'newer' or (at == 'same' and stored == 'live' and same) or (at == 'none' and (stored != 'live' or same))
    )
    if not good:
        return refused(R, call)
    assert call()['id'] == n + 1
    assert M.stored(M.load_drafts(R), 'pac') == {'cleared': T(6) if at == 'newer' else T(5)}


@pytest.mark.parametrize('at', ('older', 'same'))
@pytest.mark.parametrize('stored', ('live', 'cleared'))
def test_a_draft_not_newer_loses_even_from_the_newest_page(R, stored, at):
    base, sha = shown(R)
    base = draft(R, base, sha, PAC, T(5))
    if stored == 'cleared':
        record(R, base, sha, at=T(5))
    base = shown(R)[0]
    refused(R, lambda: draft(R, base, sha, OTHER, T(5) if at == 'same' else T(4)))
    if stored == 'cleared':
        refused(R, lambda: draft(R, base, sha, PAC, T(5)))  # the very answers recorded
    draft(R, base, sha, OTHER, T(6))


def test_times_are_compared_as_times(R):
    """As text "10:00:00Z" comes after "10:00:00.500Z"."""
    base, sha = shown(R)
    base = draft(R, base, sha, PAC, '2026-11-01T10:00:00Z')
    base = draft(R, base, sha, OTHER, '2026-11-01T10:00:00.500Z')
    refused(R, lambda: draft(R, base, sha, PAC, '2026-11-01T10:00:00Z'))
    for bad in (None, '', 5, '9999', 'zzzz', '2026-13-01T10:00:00Z', '2026-11-01T10:00:00', '2026-11-01T10:00:00Z\n'):
        with pytest.raises(ValueError):
            draft(R, base, sha, PAC, bad)
        if bad is not None:
            with pytest.raises(ValueError):
                record(R, base, sha, at=bad)


# ------------------------------------------------------------------ an answer lost on the way
def test_the_same_save_again_is_saved_once(R):
    base, sha = shown(R)
    b1 = draft(R, base, sha, OTHER, T(1))
    was = files(R)
    assert draft(R, base, sha, OTHER, T(1)) == b1 and files(R) == was
    # the check made from it counts it as its own; its other answers, or another time, don't
    refused(R, lambda: record(R, base, sha, PAC, T(1)))
    refused(R, lambda: record(R, base, sha, OTHER, T(2)))
    assert record(R, base, sha, OTHER, T(1))['id'] == 1
    refused(R, lambda: draft(R, base, sha, OTHER, T(1)))  # nor after a record
    refused(R, lambda: record(R, base, sha, OTHER, T(1)))  # and a record is never made twice
    assert len(REL.load(R)['checks']['pac']) == 1


def test_a_record_between_two_equal_drafts_is_a_change(R):
    """The draft is the very same again, but a check was recorded in between: the page never showed that one."""
    base, sha = shown(R)
    b1 = draft(R, base, sha, PAC, T(1))
    M.record(R, 'pac', OTHER, say=quiet, batch=False)  # the command leaves the draft
    assert M.load_drafts(R)['pac']['saved_at'] == T(1)
    refused(R, lambda: draft(R, base, sha, PAC, T(1)))
    refused(R, lambda: record(R, b1, sha, PAC, T(1)))


# ------------------------------------------------------------------ recording without a page
def test_the_command_never_clears_a_draft_it_did_not_see(R):
    base, sha = shown(R)
    draft(R, base, sha, OTHER, T(5))
    kept = M.load_drafts(R)['pac']
    assert M.record(R, 'pac', PAC, shown_sha=sha, say=quiet, batch=False)['id'] == 1
    assert M.record(R, 'pac', PAC, say=quiet, batch=False)['id'] == 2
    assert M.record(R, 'pac', PAC, say=quiet, batch=False, draft_saved_at=T(9))['id'] == 3  # not that draft's time
    assert M.load_drafts(R)['pac'] == kept
    assert M.record(R, 'pac', PAC, say=quiet, batch=False, draft_saved_at=T(5))['id'] == 4
    assert M.load_drafts(R)['pac'] == {'cleared': T(5)}
    assert M.record(R, 'pac', PAC, say=quiet, batch=False)['id'] == 5 and M.load_drafts(R)['pac'] == {'cleared': T(5)}


def test_record_again_from_a_new_page(R):
    for n in (1, 2, 3):
        base, sha = shown(R)
        base = draft(R, base, sha, OTHER, T(n))
        assert record(R, base, sha, OTHER, T(n))['id'] == n


def test_a_draft_that_could_not_be_cleared_is_shown_again(R, monkeypatch):
    base, sha = shown(R)
    base = draft(R, base, sha, PAC, T(1))
    monkeypatch.setattr(M, '_clear_draft', lambda *a: 1 / 0)
    record(R, base, sha, at=T(1))
    refused(R, lambda: record(R, base, sha, at=T(1)))
    assert MP.state(R, 'r')['sections']['pac']['draft'] and record(R, *shown(R), at=T(1))['id'] == 2


def test_a_check_taken_back_leaves_the_page_current(R, monkeypatch):
    base, sha = shown(R)
    base = draft(R, base, sha, PAC, T(1))
    with monkeypatch.context() as m:
        m.setattr(M, 'write_run', lambda *a, **k: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            record(R, base, sha, at=T(1))
    assert shown(R)[0] == base and record(R, base, sha, at=T(1))['id'] == 1


# ------------------------------------------------------------------ many at once
def test_one_of_many_pages_wins(R):
    base, sha = shown(R)
    got = []

    def go(i):
        try:
            if i % 2:
                draft(R, base, sha, {'notes': '', 'fields': {'pages_checked': str(i)}}, f'2026-11-01T10:00:00.{i:03}Z')
            else:
                record(R, base, sha, at=f'2026-11-01T10:00:00.{i:03}Z')
            got.append('ok')
        except M.Stale:
            got.append('stale')

    ts = [threading.Thread(target=go, args=(i,)) for i in range(10)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert sorted(got) == ['ok'] + ['stale'] * 9
    stored = M.stored(M.load_drafts(R), 'pac')
    assert len(REL.load(R)['checks']['pac']) + ('data' in stored) == 1


# ------------------------------------------------------------------ files that can't be read
@pytest.mark.parametrize(
    'junk', ([], 5, 'x', {'data': []}, {'data': 'x', 'saved_at': 3}, {'cleared': 7}, {'saved_at': T(9)}, None)
)
def test_an_unreadable_draft_is_no_draft(R, junk):
    os.makedirs(REL.paths(R)['dir'], exist_ok=True)
    core.save(M.drafts_path(R), {'pac': junk, 'screen_reader': {'data': {'notes': 'n'}}})
    assert MP.page(R, 'r')
    base, sha = shown(R)
    assert record(R, draft(R, base, sha, PAC, T(1)), sha, at=T(1))['id'] == 1
    base, sha = shown(R, 'screen_reader')
    assert record(R, base, sha, SR, T(1), 'screen_reader')['id'] == 1  # a draft with no time is older than any


def test_damaged_details_open_the_page_and_record_nothing(mapp):
    port, R = mapp['port'], mapp['R']
    page, sha = seen(port)
    sent = {**page, 'data': PAC, 'shown_sha256': sha, 'for_sha256': sha, 'saved_at': T(1)}
    post = lambda act, d: js(port, 'POST', f'/api/run/{RUN}/checks/{act}', d)
    os.makedirs(os.path.join(R, '_intake'))
    with open(os.path.join(R, RM.INTAKE), 'w', encoding='utf-8') as f:
        f.write('[1, 2')
    status, body, _ = req(port, 'GET', f'/run/{RUN}/checks')
    text = body.decode('utf-8')
    assert status == 200 and text.count('disabled aria-describedby="mc-refusal"') == 2
    assert post('record', sent) == (409, {'error': RM.message(R).text})
    assert RM.message(R, acted=False).text in html.unescape(text)
    status, reply = post('draft', sent)  # the page says that answers are still saved
    assert status == 200
    with open(os.path.join(R, 'record.json'), 'w', encoding='utf-8') as f:
        f.write('{"document": []}')
    assert req(port, 'GET', f'/run/{RUN}/checks')[0] == 404  # the run page says what happened
    assert RM.UNAVAILABLE in req(port, 'GET', f'/run/{RUN}/')[1].decode('utf-8')
    was = files(R)
    for act in ('draft', 'record'):
        d = {**sent, 'base_revision': reply['base_revision'], 'saved_at': T(2)}
        assert post(act, d) == (409, {'error': RM.message(R).text})
    assert files(R) == was and was[0] is None


# ------------------------------------------------------------------ the page itself, in tabs of one browser
def tabs(mapp, tmp_path, scenario):
    if js_runner() is None or 'node' not in os.path.basename(js_runner()[0]):
        pytest.skip('node is not installed here')
    src = lambda *p: open(os.path.join(HERE, *p), encoding='utf-8').read()
    given = {
        'ORIGIN': f'http://127.0.0.1:{mapp["port"]}',
        'RUN': RUN,
        'MANUAL': src('webapp', 'manual.js'),
        'STALE': M.STALE,
    }
    code = ''.join(f'const {k} = {json.dumps(v)};\n' for k, v in given.items()) + src('tests', 'evaluation_tabs.js')
    code += f'\n(async () => {{\n{scenario}\n}})().then(() => {{ console.log("done"); process.exit(0); }}, e => {{ console.error(e.stack); process.exit(1); }});'
    r = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stdout.strip() == 'done', r.stderr


def test_the_page_saves_records_and_keeps_no_copy(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(); a.fill('pac'); eq(copies('pac').length, 1, 'kept until saved');
ok(!JSON.stringify(box.data).includes('Kim'), 'a name in the browser');
await a.tick(); eq([a.says('pac'), copies('pac').length], ['All changes saved', 0], 'saved');
a.record('pac'); await a.idle();
eq(a.went, 'checks?recorded=pac#mc-msg', 'on to the results'); ok(!a.leaving(), 'no question on leaving');
eq((await checks()).sections.pac.current.by, 'Kim', 'recorded');
const b = await Tab.open(); eq(b.offer('pac').length, 0, 'nothing to offer'); b.fill('pac', 'Lee'); b.record('pac'); await b.idle();
eq((await checks()).sections.pac.current.id, 2, 'Record Again');""",
    )


def test_two_tabs_never_write_over_each_other(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(), b = await Tab.open(), c = await Tab.open();
a.note('pac', 'contrast', 'from the first tab'); b.note('pac', 'contrast', 'from the second tab');
eq(copies('pac').length, 2, 'each tab its own copy');
await b.tick(); eq(copies('pac').map(x => x.data.items.contrast.note), ['from the first tab'], 'b cleared only its own');
await a.tick(); eq(a.says('pac'), 'Not saved: ' + STALE, 'told'); eq(a.waiting(), 0, 'no other try');
a.note('pac', 'contrast', 'more from the first tab'); eq([a.waiting(), a.posts('draft').length], [0, 1], 'nor after an edit');
ok(a.leaving(), 'asked before leaving');
const stored = async () => (await checks()).sections.pac.draft.data.items.contrast.note; eq(await stored(), 'from the second tab', 'the newer one stays');
a.fill('pac'); a.record('pac'); await a.idle();
eq([a.posts('record').length, a.went], [0, null], 'nothing sent'); ok(a.box('pac').includes(STALE) && a.box('pac').includes('After you reload'), a.box('pac'));
eq(a.document.activeElement.id, 'pac-errs', 'focus on the message'); ok(!a.row('pac', 'contrast').querySelector('textarea').disabled, 'usable again');
c.fill('pac'); c.record('pac'); await c.idle();                     // never saved, never told: Record finds out
eq([c.posts('record').length, c.last, c.went, c.waiting()], [1, 409, null, 0], 'refused'); ok(c.box('pac').includes(STALE), c.box('pac'));
eq((await checks()).sections.pac.current, null, 'nothing recorded'); eq(await stored(), 'from the second tab', 'still there');
const d = await Tab.open(); eq(d.read('pac', 'contrast')[1], 'from the second tab', 'the newest answers first'); eq(d.offer('pac').length, 2, 'the others offered');
d.click(d.offer('pac')[0]); eq(d.read('pac', 'contrast')[0], 'pass', 'brought back'); await d.tick();
eq([d.says('pac'), copies('pac').length], ['All changes saved', 1], 'saved: that copy goes, the other tab\\'s stays');
const e = await Tab.open(); e.click(e.offer('pac')[1]); eq(copies('pac').length, 0, 'discarded');""",
    )


def test_a_lost_answer_is_neither_a_conflict_nor_a_second_save(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(); let lose = 1;
a.net = async (p, b, send) => { const r = await send(); if (lose-- > 0) throw new Error('lost'); return r; };
a.note('pac', 'contrast', 'one'); await a.tick(); ok(a.says('pac').startsWith('Not saved: the app is not running'), a.says('pac'));
a.note('pac', 'contrast', 'two'); await a.tick();                    // the same save again, then the newer one
const p = a.posts('draft'); eq(p.map(x => x.data.items.contrast.note), ['one', 'one', 'two'], 'order'); eq(p[0], p[1], 'the very same');
eq([a.says('pac'), copies('pac').length], ['All changes saved', 0], 'saved');
lose = 1; a.note('pac', 'contrast', 'three'); const t = a.tick(); await t; a.fill('pac'); a.record('pac'); await a.idle();   // Record while a save is in doubt
eq([a.last, a.went], [200, 'checks?recorded=pac#mc-msg'], 'recorded after it');
const b = await Tab.open(); b.fill('pac'); b.net = async (p, x, send) => { await send(); throw new Error('lost'); }; await b.tick();   // the page closes before the answer
const c = await Tab.open(); eq([c.offer('pac').length, c.says('pac')], [0, ''], 'it was saved'); eq(c.read('pac', 'contrast')[0], 'pass', 'and is there');
c.net = async (p, x, send) => { const r = await send(); if (p === 'record') throw new Error('lost'); return r; };
c.fill('pac'); c.record('pac'); await c.idle(); ok(c.box('pac').includes('The app is not running'), c.box('pac'));
c.net = (p, x, send) => send(); c.record('pac'); await c.idle(); ok(c.box('pac').includes(STALE), 'not twice');
eq((await checks()).sections.pac.current.id, 2, 'recorded once'); const d = await Tab.open(); eq(d.offer('pac').length, 0, 'nothing left to offer');
d.fill('sr'); d.type(d.$('sr-notes'), '  two\\n lines '); d.note('sr', 'languages', ' a  note '); d.net = async (p, x, send) => { await send(); throw new Error('lost'); }; d.record('sr'); await d.idle();
eq([copies('screen_reader').length, (await checks()).sections.screen_reader.current.id], [1, 1], 'recorded, not known here');
const e = await Tab.open(); eq([e.offer('sr').length, copies('screen_reader').length], [0, 0], 'nor in the other part');""",
    )


def test_edits_after_a_save_on_its_way_come_back_after_a_reload(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(), g = gate(); a.net = async (p, b, send) => { await send(); await g.p; throw new Error('closed'); };
a.note('pac', 'contrast', 'one'); await a.tick(); a.note('pac', 'contrast', 'one and two');   // closed here: the first is saved, the second is not
const b = await Tab.open(); eq([b.offer('pac').length, b.read('pac', 'contrast')[1]], [0, 'one and two'], 'back in the form');
eq((await checks()).sections.pac.draft.data.items.contrast.note, 'one and two', 'and saved'); eq(copies('pac').length, 0, 'no copy left'); g.open();""",
    )


def test_a_copy_another_tab_changed_meanwhile_stays(mapp, tmp_path):
    """A second tab brings back what the first has not saved yet; the first then goes on writing."""
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(); a.note('pac', 'contrast', 'one'); const g = gate();
const b = new Tab(); b.net = async (p, x, send) => { const r = await send(); await g.p; return r; };
b.load(await (await fetch(ORIGIN + '/run/' + RUN + '/checks')).text()); await b.idle(); eq(b.read('pac', 'contrast')[1], 'one', 'brought back');
a.note('pac', 'contrast', 'one and more'); g.open(); await b.idle(); eq(b.last, 200, 'saved there');
eq(copies('pac').map(x => x.data.items.contrast.note), ['one and more'], 'only the newer copy of the first tab');""",
    )


def test_an_app_error_leaves_the_save_in_doubt(mapp, tmp_path):
    """It may have been stored before the app failed: the very same save goes again before the newer answers."""
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(); let bad = true; a.net = async (p, b, send) => { const r = await send(); return bad ? answer(500, { error: 'Something went wrong.' }) : r; };
a.note('pac', 'contrast', 'one'); await a.tick(); a.note('pac', 'contrast', 'two'); bad = false; await a.tick();
eq(a.posts('draft').map(x => x.data.items.contrast.note), ['one', 'one', 'two'], 'order'); eq(a.says('pac'), 'All changes saved', 'no conflict with itself');""",
    )


def test_record_freezes_its_part_and_waits_for_the_save_before_it(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(); let g = gate(); a.net = async (p, b, send) => { const r = await send(); await g.p; return r; };
a.fill('pac'); const t = a.tick(); await t; a.note('pac', 'contrast', 'last'); a.record('pac'); a.record('pac'); await a.idle();
eq(a.sent.map(x => x[0]), ['draft'], 'Record waits');
const els = a.form('pac').all('input, textarea, button'); ok(els.length > 20 && els.every(x => x.disabled), 'all frozen');
ok(a.form('sr').all('input, textarea, button').every(x => !x.disabled), 'the other part is not');
a.fire(a.row('pac', 'contrast').querySelector('textarea[data-note]'), 'input'); eq(a.waiting(), 0, 'no save starts');
g.open(); await a.idle(); eq(a.sent.map(x => x[0]), ['draft', 'record'], 'once'); const [d] = a.posts('draft'), [r] = a.posts('record');
ok(r.base_revision !== d.base_revision && r.data.items.contrast.note === 'last', 'from the new mark'); eq(a.went, 'checks?recorded=pac#mc-msg', 'recorded');
// refused for now: everything as it was, focus on the words, and the auto-save goes on
const b = await Tab.open(); let busy = true; b.net = async (p, x, send) => busy && p === 'record' ? answer(409, { error: 'Busy.' }) : send();
b.fill('pac'); const off = b.row('pac', 'contrast').querySelector('.mc-nt'); off.disabled = true; b.record('pac'); await b.idle();
eq([off.disabled, b.form('pac').querySelector('button[type=submit]').disabled, b.document.activeElement.id], [true, false, 'pac-errs'], 'as before');
ok(b.box('pac').includes('Busy.'), b.box('pac')); eq(b.says('pac'), 'All changes saved', 'the cancelled save went on'); busy = false; off.disabled = false;
b.record('pac'); await b.idle(); eq((await checks()).sections.pac.current.id, 2, 'then recorded');""",
    )


def test_a_busy_run_leaves_a_save_in_doubt(mapp, tmp_path):
    """Stored, its answer lost, then refused because the run is busy: that says nothing about the first time."""
    tabs(
        mapp,
        tmp_path,
        """
const notes = t => t.posts('draft').map(x => x.data.items.contrast.note);
const plan = (t, steps) => { t.net = async (p, b, send) => { const s = p === 'draft' && steps.shift(); if (s === 'busy') return answer(409, { error: 'Busy.' }); const r = await send(); if (s === 'lost') throw new Error('lost'); return r; }; };
const a = await Tab.open(); plan(a, ['lost', 'busy']); a.note('pac', 'contrast', 'one'); await a.tick(); a.note('pac', 'contrast', 'two'); await a.tick();
eq([notes(a), a.says('pac'), a.waiting()], [['one', 'one'], 'Not saved: Busy.', 1], 'still in doubt');
await a.tick(); eq([notes(a), a.says('pac')], [['one', 'one', 'one', 'two'], 'All changes saved'], 'no conflict with itself');
plan(a, ['lost', 'busy']); a.note('pac', 'contrast', 'three'); await a.tick(); a.fill('pac'); a.record('pac'); await a.idle();
eq([a.posts('record').length, a.went], [0, null], 'Record waits for it'); ok(a.box('pac').includes('Busy.') && !a.box('pac').includes('not running'), a.box('pac'));
eq(a.says('pac'), 'All changes saved', 'the auto-save went on'); a.record('pac'); await a.idle(); eq([a.last, a.went], [200, 'checks?recorded=pac#mc-msg'], 'then recorded');
const b = await Tab.open(); plan(b, ['busy']); b.note('pac', 'contrast', 'four'); await b.tick(); b.note('pac', 'contrast', 'five'); await b.tick();
eq(notes(b), ['four', 'five'], 'no doubt: the newest answers go');""",
    )


def test_a_copy_goes_only_when_its_own_answers_are_stored(mapp, tmp_path):
    """Two tabs whose clock runs behind give their edits the same times: the time alone never says whose answers were recorded."""
    M.save_draft(mapp['R'], 'pac', {}, '2099-01-01T10:00:00.000Z', MP.state(mapp['R'], 'r')['sha'], wait=1)
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(), b = await Tab.open(); a.fill('pac'); b.fill('pac'); a.note('pac', 'contrast', 'from a'); b.note('pac', 'contrast', 'from b');
eq(copies('pac').map(x => x.saved_at), ['2099-01-01T10:00:00.010Z', '2099-01-01T10:00:00.010Z'], 'the same time');
b.record('pac'); await b.idle(); eq(b.last, 200, 'recorded');
const c = await Tab.open(); eq([c.offer('pac').length, copies('pac').length], [2, 1], 'the other answers are offered');
c.click(c.offer('pac')[0]); eq(c.read('pac', 'contrast'), ['pass', 'from a'], 'and come back');""",
    )


def test_a_check_recorded_elsewhere_is_never_passed_over(mapp, tmp_path):
    """The answer to a save is lost, more is typed, and a check is recorded from the command line, which leaves the draft."""
    code = (
        'import sys; sys.path[:0] = [".", "tests"]\n'
        'from review import manual as M; from test_webapp_checks import PAC\n'
        f'M.record({mapp["R"]!r}, "pac", PAC, say=lambda *a: None, batch=False)'
    )
    tabs(
        mapp,
        tmp_path,
        f"""
const a = await Tab.open(); a.net = async (p, b, send) => {{ await send(); throw new Error('lost'); }};
a.note('pac', 'contrast', 'one'); await a.tick(); a.note('pac', 'contrast', 'one and two');
require('child_process').execFileSync({json.dumps(sys.executable)}, ['-c', {json.dumps(code)}], {{ cwd: {json.dumps(HERE)} }});
const b = await Tab.open(); eq([b.read('pac', 'contrast')[1], b.offer('pac').length], ['one', 2], 'offered, not put back unasked');""",
    )


def test_the_other_parts_answers_are_saved_before_the_page_goes(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(); a.fill('pac'); a.note('sr', 'languages', 'not saved yet'); a.record('pac'); await a.idle();
eq(a.went, 'checks?recorded=pac#mc-msg', 'goes'); eq((await checks()).sections.screen_reader.draft.data.items.languages.note, 'not saved yet', 'saved first');
const b = await Tab.open(); b.net = async (p, x, send) => { if (x.section === 'screen_reader') throw new Error('down'); return send(); };
b.fill('pac'); b.note('sr', 'languages', 'still not'); b.record('pac'); await b.idle();
eq([b.went, b.last], [null, 200], 'stays'); ok(/^Recorded.*is recorded.*are not saved yet/.test(b.box('pac').replace('×', '')), b.box('pac')); ok(b.leaving(), 'asks');
ok(b.form('pac').querySelector('button[type=submit]').disabled, 'never recorded twice'); b.net = (p, x, send) => send(); await b.tick();
eq((await checks()).sections.screen_reader.draft.data.items.languages.note, 'still not', 'saved by itself'); ok(!b.leaving(), 'free to go');
// both at once: one of them moves the page on, after both are recorded
const c = await Tab.open(); c.fill('pac'); c.fill('sr'); c.record('pac'); c.record('sr'); await c.idle();
const s = (await checks()).sections; ok(c.went, 'gone'); eq([s.pac.current.id, s.screen_reader.current.id], [3, 1], 'both');""",
    )


def test_the_clock_and_a_full_browser(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        """
const T0 = Date.parse('2026-11-01T10:00:00.000Z'), a = await Tab.open(T0);
a.note('pac', 'contrast', 'a'); const x = copies('pac')[0].saved_at; a.note('pac', 'contrast', 'ab'); a.now = T0 - 5000; a.note('pac', 'contrast', 'abc');
eq([x, copies('pac')[0].saved_at], ['2026-11-01T10:00:00.000Z', '2026-11-01T10:00:00.002Z'], 'always later'); await a.tick();
const b = await Tab.open(T0 - 60000); b.note('pac', 'contrast', 'from a slow clock'); await b.tick(); eq([b.says('pac'), b.last], ['All changes saved', 200], 'after the stored draft');
b.fill('pac'); b.record('pac'); await b.idle(); eq(b.last, 200, 'recorded');
const c = await Tab.open(T0 - 60000); c.note('pac', 'contrast', 'after a record'); await c.tick(); eq(c.last, 200, 'after the recorded check');
box.full = true; const d = await Tab.open(), e = await Tab.open(); d.note('pac', 'contrast', 'd'); await d.tick(); eq(d.last, 200, 'saves without the browser');
e.fill('pac'); e.record('pac'); await e.idle(); ok(e.box('pac').includes("copy your notes before you reload"), e.box('pac'));""",
    )


def test_what_the_browser_kept_before(mapp, tmp_path):
    """Copies are never deleted for another run, part or version, and one with a name in it loses the name."""
    tabs(
        mapp,
        tmp_path,
        """
const k = 'checks:' + RUN + ':pac', sha = (await checks()).sha, data = { by: 'Lee', fields: {}, items: { contrast: { result: 'fail', note: 'old copy' } }, notes: '' };
const put = (key, c) => { box.data[key] = JSON.stringify(c); };
put(k, { data, saved_at: '2026-10-01T10:00:00.000Z', for: sha });
const others = { ['checks:' + RUN + '/x:pac']: { data, saved_at: 'z', for: sha }, ['checks:' + RUN + ':pac:no']: 5, [k + ':a']: { run: RUN + ':pac', section: 'a', for: sha, saved_at: 'z', data } };
Object.entries(others).forEach(([a, c]) => put(a, c));
const a = await Tab.open(); eq([a.read('pac', 'contrast'), a.says('pac'), a.offer('pac').length], [['fail', 'old copy'], '', 0], 'back in the form');
ok(!a.$('pac-by').value, 'no name'); eq(k in box.data, false, 'saved now'); eq(Object.keys(box.data).sort(), Object.keys(others).sort(), 'the rest untouched');
put(k + ':v', { run: RUN, section: 'pac', for: 'f'.repeat(64), base: 'x', saved_at: '2026-10-02T10:00:00.000Z', data });
const b = await Tab.open(); eq(b.read('pac', 'contrast')[0], 'fail', 'the draft'); ok(b.$('pac-kept').textContent.includes('earlier version'), 'said');
b.click(b.offer('pac')[0]); eq([b.read('pac', 'contrast'), b.$('pac-by').value], [['', 'old copy'], ''], 'notes only'); await b.tick(); eq(k + ':v' in box.data, false, 'saved');""",
    )


# ------------------------------------------------------------------ whose answers they are: the server's own reading of a text, and what was sent
def test_a_text_is_compared_as_the_server_keeps_it(tmp_path):
    """manual.js kept() and answers() beside review/core.py clean_text() and manualpage.py answers(): every character up to U+3000, and a few more."""
    if js_runner() is None or 'node' not in os.path.basename(js_runner()[0]):
        pytest.skip('node is not installed here')
    marks = [*map(chr, range(0x3001)), '\ufeff', '\ufffd', '\r\n', '\n\r', '\\n', '\\t', ' \u202e ']
    texts = [t for c in marks for t in (f'{c}1{c}{c}2 {c}', f'PDF{c}1')] + [
        '',
        ' ',
        'PDF 1 2',
        'PDF 12',
        'a\nb',
        'a b',
        'ab',
    ]
    data = [
        {'by': 'Kim', 'fields': {}, 'items': {}, 'notes': ''},
        {'by': 'Lee', 'fields': {'pages_checked': ' 1,\t2 '}, 'items': {}, 'notes': '\u00a0\n'},
        {
            'fields': {'screen_reader': 'NVDA\n2026.1'},
            'items': {'languages': {'result': 'fail', 'note': ' a \n b\ufeff'}, 'tables': {'result': '', 'note': '\t'}},
            'notes': '\r\n a \r\n  b ',
        },
        {'items': {'reading_order': {'result': 'pass'}, 'languages': {'note': 'x'}}},
    ]
    src = open(os.path.join(HERE, 'webapp', 'manual.js'), encoding='utf-8').read()
    code = src[src.index('const SPACES = ') : src.index('const many = ')]
    given = f'const texts = {json.dumps(texts)}, data = {json.dumps(data)};\n'
    said = 'console.log(JSON.stringify([texts.map(t => kept(t)), texts.map(t => kept(t, true)), data.map(d => JSON.parse(answers(d)))]));'
    r = subprocess.run(js_file_cmd(code + given + said, tmp_path), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    line, lines, listed = json.loads(r.stdout)
    assert line == [core.clean_text(t, one_line=True) for t in texts]
    assert lines == [core.clean_text(t) for t in texts]
    assert listed == [json.loads(json.dumps(MP.answers('screen_reader', d))) for d in data]


COPY = """
const sha = (await checks()).sha, key = 'checks:' + RUN + ':screen_reader';
const put = (n, data) => { box.data[key + ':' + n] = JSON.stringify({ run: RUN, section: 'screen_reader', for: sha, base: 'older.mark', saved_at: AT, sent: null, data }); };
const there = n => key + ':' + n in box.data;
"""


@pytest.mark.parametrize('recorded', (False, True), ids=('a draft', 'a recorded check'))
def test_a_copy_that_differs_by_a_space_or_a_line_is_not_what_was_saved(mapp, tmp_path, recorded):
    """The time is the same: only the answers tell."""
    R = mapp['R']
    sec = 'screen_reader'  # the part with "Other Notes"
    note = lambda text: {**SR['items'], 'languages': {'result': 'pass', 'note': text}}
    stored = {**SR, 'items': note('see PDF 1 2'), 'notes': 'PDF 1 2\nPDF 3'}
    base, sha = shown(R, sec)
    base = draft(R, base, sha, stored, T(5), sec)
    if recorded:
        record(R, base, sha, stored, T(5), sec)
    other = {
        'joined': {**stored, 'notes': 'PDF 12\nPDF 3'},
        'one line': {**stored, 'notes': 'PDF 1 2 PDF 3'},
        'item': {**stored, 'items': note('see PDF 12')},
        'field': {**stored, 'fields': {'screen_reader': 'NVDA 2026. 1'}},
        'result': {**stored, 'items': {**stored['items'], 'languages': {'result': 'fail', 'note': 'see PDF 1 2'}}},
    }
    same = {
        'the same': stored,
        'the same, trimmed': {
            'by': 'Kim',
            'fields': {'screen_reader': ' NVDA \t2026.1'},
            'items': note(' see  PDF 1\n2 '),
            'notes': ' PDF 1 2\r\nPDF 3\n',
        },
    }
    was = files(R)
    tabs(
        mapp,
        tmp_path,
        f"""
const AT = {json.dumps(T(5))}, other = {json.dumps(other)}, same = {json.dumps(same)};
{COPY}
for (const [n, d] of Object.entries(same)) put(n, d);
const a = await Tab.open(); eq([a.offer('sr').length, Object.keys(same).filter(there)], [0, []], 'saved already: nothing to bring back');
for (const [n, d] of Object.entries(other)) {{
  put(n, d); const b = await Tab.open();
  eq([there(n), b.offer('sr').length, b.posts('draft').length], [true, 2, 0], n + ': kept, offered and not saved unasked');
  b.click(b.offer('sr')[0]); eq(b.form('sr').all('[data-field]').find(f => f.dataset.field === 'notes').value, d.notes, n + ': comes back whole');
  Object.keys(box.data).forEach(k => delete box.data[k]);
}}""",
    )
    assert files(R) == was


RACE = """
const T0 = Date.parse('2026-11-01T10:00:00.000Z'), stored = async () => (await checks()).sections.pac.draft.data.items.contrast.note;
const a = await Tab.open(T0), b = await Tab.open(T0);
b.net = async (p, x, send) => { await send(); throw new Error('closed before the answer'); };
"""


def test_the_same_time_never_puts_one_tabs_answers_over_anothers(mapp, tmp_path):
    """Both tabs edit at one time. The first saves; the second is refused, edits again and is closed before it learns that."""
    tabs(
        mapp,
        tmp_path,
        RACE
        + """
a.note('pac', 'contrast', 'from the first tab'); b.note('pac', 'contrast', 'from the second tab'); b.note('sr', 'languages', 'the other part');
await a.tick(); eq(a.says('pac'), 'All changes saved', 'the first is saved'); await b.tick(); eq(b.posts('draft').length, 2, 'both parts sent');
b.now = T0 + 1; b.note('pac', 'contrast', 'more from the second tab'); b.note('sr', 'languages', 'the other part and more');
const [x] = copies('pac'); eq([x.sent, x.saved_at], ['2026-11-01T10:00:00.000Z', '2026-11-01T10:00:00.001Z'], 'sent, then edited again');
ok(!JSON.stringify(box.data).includes('"by"'), 'no name in the browser');
const c = await Tab.open(T0 + 10); eq(c.read('pac', 'contrast')[1], 'from the first tab', 'what is saved is shown');
eq([c.posts('draft').filter(d => d.section === 'pac').length, c.offer('pac').length, c.waiting()], [0, 2, 0], 'nothing sent: offered');
ok(c.$('pac-kept').textContent.includes('changed in another tab or window'), c.$('pac-kept').textContent);
eq([await stored(), copies('pac').length], ['from the first tab', 1], 'neither is lost');
eq([c.offer('sr').length, c.read('sr', 'languages')[1]], [0, 'the other part and more'], 'the other part had no such change: back in its form');
eq((await checks()).sections.screen_reader.draft.data.items.languages.note, 'the other part and more', 'and saved');
c.click(c.offer('pac')[0]); await c.tick(); eq([await stored(), copies('pac').length], ['more from the second tab', 0], 'saved once a person chose it');""",
    )


def test_discarding_an_offered_copy_leaves_what_is_saved(mapp, tmp_path):
    tabs(
        mapp,
        tmp_path,
        RACE
        + """
a.note('pac', 'contrast', 'first'); b.note('pac', 'contrast', 'second'); await a.tick(); await b.tick(); b.now = T0 + 1; b.note('pac', 'contrast', 'second and more');
const c = await Tab.open(T0 + 10); c.click(c.offer('pac')[1]); await c.idle();
eq([await stored(), copies('pac').length, c.posts('draft').length, c.read('pac', 'contrast')[1]], ['first', 0, 0, 'first'], 'discarded');""",
    )


@pytest.mark.parametrize(
    'first, second, back',
    [('the same', ' the  same ', True), ('PDF 1 2', 'PDF 12', False)],
    ids=('the same answers', 'a space apart'),
)
def test_a_later_edit_comes_back_only_on_the_very_answers_it_followed(mapp, tmp_path, first, second, back):
    tabs(
        mapp,
        tmp_path,
        RACE
        + f"""
const back = {json.dumps(back)}; a.note('pac', 'contrast', {json.dumps(first)}); b.note('pac', 'contrast', {json.dumps(second)}); await a.tick(); await b.tick();
b.now = T0 + 1; b.note('pac', 'contrast', 'and more'); const c = await Tab.open(T0 + 10);
eq([c.offer('pac').length, c.posts('draft').length, await stored()], back ? [0, 1, 'and more'] : [2, 0, {json.dumps(first)}], 'by the answers');""",
    )


def test_a_copy_that_does_not_hold_what_was_sent_is_offered(mapp, tmp_path):
    """A copy kept before copies held it, or a damaged one: its time alone proves nothing."""
    tabs(
        mapp,
        tmp_path,
        RACE
        + """
b.note('pac', 'contrast', 'sent'); await b.tick(); b.now = T0 + 1; b.note('pac', 'contrast', 'sent and more');
const k = Object.keys(box.data).find(x => x.includes(':pac:')), whole = JSON.parse(box.data[k]); eq(await stored(), 'sent', 'stored');
for (const bad of [undefined, null, 'x', 5, {}, { items: { contrast: { note: 'other' } } }]) {
  box.data[k] = JSON.stringify({ ...whole, sent_data: bad }); const c = await Tab.open(T0 + 10);
  eq([c.offer('pac').length, c.posts('draft').length, k in box.data], [2, 0, true], JSON.stringify(bad));
}
box.data[k] = JSON.stringify(whole); const d = await Tab.open(T0 + 10); eq([d.offer('pac').length, await stored(), k in box.data], [0, 'sent and more', false], 'whole: back and saved');""",
    )


def test_answers_entered_from_what_is_still_shown_come_back(mapp, tmp_path):
    """Never sent, and nothing changed since."""
    tabs(
        mapp,
        tmp_path,
        """
const a = await Tab.open(); a.note('pac', 'contrast', 'never sent');
const b = await Tab.open(); eq([b.offer('pac').length, b.read('pac', 'contrast')[1], copies('pac').length], [0, 'never sent', 0], 'back in the form and saved');""",
    )


def test_text_the_browser_puts_back_is_not_what_is_saved(mapp, tmp_path):
    """Some browsers fill a reloaded page with what was typed before: that text is neither shown as saved nor sent with the next edit."""
    tabs(
        mapp,
        tmp_path,
        RACE
        + """
a.note('pac', 'contrast', 'first'); b.note('pac', 'contrast', 'second'); b.choose('pac', 'contrast', 'fail'); await a.tick(); await b.tick();
const html = await (await fetch(ORIGIN + '/run/' + RUN + '/checks')).text(), c = new Tab(T0 + 10);
c.restore = () => { if (!c.row('pac', 'contrast')) return; c.row('pac', 'contrast').querySelector('textarea[data-note]').value = 'second'; c.row('pac', 'contrast').all('input[type=radio]').find(x => x.attrs.value === 'fail').checked = true; c.restore = null; };
c.load(html); await c.idle(); eq(c.restore, null, 'filled before the script');
eq([c.read('pac', 'contrast'), c.offer('pac').length, copies('pac').length], [['', 'first'], 2, 1], 'what is saved is shown, the other answers offered');
c.note('pac', 'images_of_text', 'one more'); await c.tick(); eq([c.last, await stored()], [200, 'first'], 'the next edit takes nothing else along');""",
    )
