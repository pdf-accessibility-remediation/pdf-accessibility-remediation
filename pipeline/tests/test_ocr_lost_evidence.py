"""test_ocr_lost_evidence.py: an older approval of the OCR text whose approved result is gone, read from the reviews that came after it, and a review
session's record that can't be read (#227, review 56b F1 and F2). Invented scanned books (tests/scanbook.py) through the real steps; no model, no OCR,
no book content. The verdicts are test actions on invented text, never an approval of a book.

    python -m pytest tests/test_ocr_lost_evidence.py -q

What is tested: the approved result's kept folder and session removed by hand, its row kept (55a2), in every place that shows the requirement, at
"Mark as shipped" under the lock and while it waits for the lock, and at the next Finish, which ends the approval and keeps it in the history; an
approval that an earlier version settled without a comparison (`covers` with its note); a later session that only approves the AI's reading or adds
a note (stays), one that leaves a reading out (open), a review started again from before the approved result, a reading changed and changed back, an
approval given in the same second as a result, before the first result, between a Finish and its apply; session records of older formats and one
that names another PDF; corrections after the approval; a session record cut off: the approved one, the current one, an earlier one, a newer one,
in every place, the cache of a running process both ways, the home list, Review again, Apply, Discard, the next number and writing over it.
"""

import json, os, shutil, sys, threading, time
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from scanbook import Book, G, O, core, quiet, sha  # noqa: E402
from test_ocr_choices import GOOD, copy, correct, made, review  # noqa: E402,F401
from test_ocr_older_approvals import UNSURE, WORDS, folders, older, older_run, results, rewrite, shown  # noqa: E402,F401
from lib import release as REL, runlock  # noqa: E402
from review import manual as M, ocrcover as C, sessions as S  # noqa: E402
from webapp import home, manualpage as MP, runs as RN  # noqa: E402
from test_webapp import app, get, settings, setup  # noqa: E402,F401  (fixtures)
import subprocess  # noqa: E402

CHANGED, MAYBE = 'text that changed after this approval: PDF 1', 'may hold text that changed after this approval'
day = lambda n: f'2026-12-{10 + n:02d}T10:00:00'


def gone(b, n, order=False):
    """55a2's state: result n's kept folder and its session's record removed by hand; the record's list of sessions keeps its row, and the session's
    reviewed order stays unless `order`."""
    d = folders(b)[n - 1]
    sid = os.path.basename(d)
    shutil.rmtree(d)
    f = os.path.join(b.R, 'reviews', 'sessions', f'{sid}.json')
    os.remove(f)
    if order:
        os.remove(f.replace('.json', '.workorder.json'))
    return sid


def cut(p):
    with open(p, encoding='utf-8') as h:
        raw = h.read()
    with open(p, 'w', encoding='utf-8') as h:
        h.write(raw[: len(raw) // 2])


def ses(b, sid):
    return os.path.join(b.R, 'reviews', 'sessions', f'{sid}.json')


def evaluated(b):
    """The evaluation recorded for the current PDF (a test action), so that OCR Text Approval decides whether it can ship."""
    s = b.rec['document']['output_sha256']
    c = lambda k: [
        {
            'id': 1,
            'recorded': '2026-12-19T10:00:00',
            'by': 'Kim',
            'pdf': {'sha256': s, 'which': 'current'},
            'items': {x['key']: {'result': 'pass'} for x in REL.CHECKLIST[k]},
        }
    ]
    os.makedirs(os.path.join(b.R, 'release'), exist_ok=True)
    core.save(
        os.path.join(b.R, 'release', 'checks.json'),
        {'schema': REL.SCHEMA, 'pac': c('pac'), 'screen_reader': c('screen_reader')},
    )
    return b


def ship(b, **k):
    try:
        return M.ship(b.R, 'Kim', say=quiet, batch=False, **k)['n']
    except S.Refused as e:
        return str(e)


def item(b):
    return next(
        i['id'] for i in core.load(os.path.join(b.desk, 'review_items.json'))['items'] if i['key'] == 'ocr_words'
    )


@pytest.fixture(scope='module')
def later_runs(tmp_path_factory):
    """Runs of one invented book (the AI reads "viida" as "vida"), approved after the first result, then reviewed again: only approving the AI's reading
    with a note, leaving it out, changing it and back, and changing it, approving that, then starting again from the first session."""
    T = tmp_path_factory.mktemp('later')
    out = {}
    w = Book(
        T / 'w',
        [WORDS, GOOD],
        {},
        lang='eng',
        wo={'page_readings': [], 'ocr_words': [{'id': 1, 'text': 'viida', 'reads': 'vida'}]},
    )
    w.first()
    v = w.verdict()

    def to(x, **d):
        x.choose({item(x): d})

    a = copy(w, T / 'approve')
    a.again(before=lambda x: to(x, status='approved', note='checked against the scan'))
    assert 'vida' in a.spoken(1)
    out['approve'] = (a, v, 1)
    r = copy(w, T / 'reject')
    r.again(before=lambda x: to(x, status='rejected'))
    assert 'viida' in r.spoken(1)
    out['reject'] = (r, v, 1)
    k = copy(w, T / 'back')
    k.again(before=lambda x: to(x, status='changed', value='vīda'))
    k.again(before=lambda x: to(x, status='changed', value='vida'))
    assert 'vida' in k.spoken(1) and len(folders(k)) == 2
    out['back'] = (k, v, 1)
    s = copy(w, T / 'restart')
    s.again(before=lambda x: to(x, status='changed', value='vīda'))
    s.again(src='001')
    assert 'vida' in s.spoken(1) and S.session(s.R, '003')['from'] == '001'
    out['restart'] = (s, v, 2)  # approved after result 2 ('vīda'); result 3 starts again from session 1
    t = copy(w, T / 'twice')
    t.again(before=lambda x: to(x, status='changed', value='vīda'))
    t.again()
    assert 'vīda' in t.spoken(1) and len(folders(t)) == 2
    out['twice'] = (t, v, 1)
    p = Book(
        T / 'p',
        [WORDS, GOOD],
        {2: '대한민국의 首都 서울에는\n날 公園으로 갔다\n漢字는 오랫동안 公式 文書에'},
        lang='kor+eng',
    )
    p.first()
    vp = p.verdict()
    p.again(
        before=lambda x: x.choose(
            {
                x.card('首都'): {
                    'status': 'changed',
                    'value': '대한민국의 首部 서울에는\n날 公園으로 갔다\n漢字는 오랫동안 公式 文書에',
                }
            }
        )
    )
    out['reading'] = (p, vp, 1)
    m = copy(w, T / 'same3')
    m.again()
    m.again()
    assert 'vida' in m.spoken(1) and len(folders(m)) == 2
    out['same3'] = (m, v, 1)  # three results, one reading
    return out


@pytest.fixture
def later_run(later_runs, tmp_path):
    def get(name):
        b, v, given = later_runs[name]
        return older(copy(b, tmp_path / name), v, given), given

    return get


# ------------------------------------------------------------------ 55a2: the approved result's folder and session gone, its row kept (56b F1)
@pytest.mark.parametrize('name, given', [('word', 1), ('middle', 2), ('word-same', 1)])
@pytest.mark.parametrize('order', [False, True])
def test_text_changed_after_a_lost_approved_result_is_open_and_never_ships(older_run, capsys, name, given, order):
    """The session after the approved result started from its readings: another reading in the current result is a change (word: 'vida' then 'vīda';
    middle: 'vīda' approved, now 'vida'). The same reading keeps the approval, with its note."""
    b = older_run(name, given=given)
    gone(b, given, order)
    ok, text = shown(b, capsys)
    pdf = sha(b.pdf_out)
    if name == 'word-same':
        assert ok and UNSURE in text and ship(evaluated(b)) == 1
        return
    assert not ok and text.startswith('Not Reviewed (approved by Kim') and CHANGED in text and MAYBE not in text
    assert (
        MP.ship_gate(b.R, b.rec)['ok'] is False
        and 'OCR Text Approval' in ship(evaluated(b))
        and not os.path.exists(os.path.join(b.R, 'release', 'shipped.json'))
    )
    rewrite(b)
    assert shown(b, capsys) == (ok, text) and 'ocr_text_since' not in json.dumps([b.intake, b.rec])
    was = review(b)['ocr_text_approved']
    b.again()
    rv = review(b)
    s = b.status()  # the next Finish ends it, and keeps it
    assert (
        rv['ocr_text_approved'] is None
        and rv['history'][-1] == was
        and rv['ocr_text_reset']['why'] == 'changed'
        and rv['ocr_text_reset']['pages'] == [1]
    )
    assert s['ship'] is False and 'differs from the approved text' in s['text'] and sha(b.pdf_out) == pdf
    b.verdict(who='Lee')
    assert ship(evaluated(b)) == 1  # a new verdict counts


@pytest.mark.parametrize('name', ['word', 'word-same'])
def test_an_approval_settled_without_a_comparison_is_looked_at_again(older_run, capsys, name):
    """What 14e37d6's next Finish left: `covers` of the PDF it was settled on, with the note that nothing was compared. That `covers` proves nothing."""
    b = older_run(name)
    d, f = folders(b)[0], ses(b, '001')
    os.rename(d, b.R + '-kept')
    os.rename(f, b.R + '-kept.json')
    it, r = b.intake, b.rec
    for x in (it, r['intake']):
        x['review']['ocr_text_approved'].update(
            covers={
                'input': sha(b.pdf),
                'result': sha(b.pdf_out),
                'code': C.code_sha(),
                'readings': {},
                'corrections': {},
                'words': {'viida': C.text_sha('vīda' if name == 'word' else 'vida')},
            },
            covers_note='2026-12-19T09:00:00',
        )
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), r)
    ok, text = shown(b, capsys)
    seen = [ok]
    os.rename(b.R + '-kept', d)
    os.rename(b.R + '-kept.json', f)
    seen.append(shown(b, capsys)[0])  # put back, then gone again: the same process
    os.rename(d, b.R + '-kept')
    os.rename(f, b.R + '-kept.json')
    seen.append(shown(b, capsys)[0])
    if name == 'word-same':
        assert seen == [True, True, True] and UNSURE in text and ship(evaluated(b)) == 1
        return
    assert seen == [False, False, False] and CHANGED in text and 'OCR Text Approval' in ship(evaluated(b))
    was = review(b)['ocr_text_approved']
    b.again()
    rv = review(b)
    assert (
        rv['ocr_text_approved'] is None
        and rv['history'][-1] == was
        and was['covers_note']
        and b.status()['ship'] is False
    )


@pytest.mark.parametrize('restored', [True, False])
def test_the_reason_an_approval_with_the_note_ends(older_run, capsys, restored):
    """60b G2: with the approved result's files put back, the next Finish compares them, and the approval ends as text that differs, not as text that
    could not be compared. Still lost, the sessions show the change: the same reason."""
    b = older_run('word')
    d, f = folders(b)[0], ses(b, '001')
    os.rename(d, b.R + '-kept')
    os.rename(f, b.R + '-kept.json')
    it, r = b.intake, b.rec
    for x in (it, r['intake']):
        x['review']['ocr_text_approved'].update(
            covers={
                'input': sha(b.pdf),
                'result': sha(b.pdf_out),
                'code': C.code_sha(),
                'readings': {},
                'corrections': {},
                'words': {'viida': C.text_sha('vīda')},
            },
            covers_note='2026-12-19T09:00:00',
        )
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), r)
    if restored:
        os.rename(b.R + '-kept', d)
        os.rename(b.R + '-kept.json', f)
    b.again()
    rv = review(b)
    assert (
        rv['ocr_text_reset']['why'] == 'changed'
        and rv['ocr_text_reset']['pages'] == [1]
        and 'differs from the approved text' in b.status()['text']
    )


def test_the_race_for_the_lock_ships_nothing_unapproved(older_run, capsys):
    """Mark as shipped waits for the lock while a lost-state book with changed text is put in place: refused, nothing written."""
    b = evaluated(older_run('word-same'))
    x = evaluated(older_run('word'))
    gone(x, 1)
    assert MP.ship_gate(b.R, b.rec)['ok'] is True
    got = []
    with runlock.record_lock(b.R, 5):
        t = threading.Thread(target=lambda: got.append(ship(b, wait=30)))
        t.start()
        time.sleep(1)
        assert t.is_alive()
        for n in (
            'record.json',
            b.out,
            os.path.join('_intake', 'intake.json'),
            os.path.join('release', 'checks.json'),
            os.path.join('reviews', 'sessions', '002.json'),
        ):
            shutil.copy2(os.path.join(x.R, n), os.path.join(b.R, n))
        shutil.rmtree(folders(b)[0])
        os.remove(ses(b, '001'))
    t.join()
    assert 'OCR Text Approval' in got[0] and not os.path.exists(os.path.join(b.R, 'release', 'shipped.json'))


# ------------------------------------------------------------------ what the later reviews show (56b section 7, 57e, 57f)
@pytest.mark.parametrize('name, ok', [('approve', True), ('reject', False)])
def test_a_later_session_that_only_approves_keeps_the_approval(later_run, capsys, name, ok):
    """Approving the AI's reading as it stands, with a note, attaches the same reading; leaving it out attaches none."""
    b, given = later_run(name)
    gone(b, given)
    got, text = shown(b, capsys)
    assert got is ok and (UNSURE in text if ok else CHANGED in text)


def test_a_changed_page_reading_whose_approved_result_is_gone_is_open(later_run, capsys):
    b, given = later_run('reading')
    gone(b, given)
    ok, text = shown(b, capsys)
    assert not ok and 'text that changed after this approval: PDF 2' in text


def test_a_later_result_cleaned_up_by_clean_up_space_still_counts(later_run, capsys):
    """'vida' approved on result 1, 'vīda' in result 2, 'vida' again in 3. "Clean up space" takes result 2's PDF and keeps its record: what it was made
    to hold still shows the change in between."""
    from review import prune

    b, given = later_run('back')
    d = folders(b)[1]
    vs = core.load(os.path.join(d, 'record.json'))['document']['output_sha256']
    assert [x['id'] for x in prune.remove(b.R, [{'id': '002', 'sha256': vs}], 'Kim', say=quiet)] == [
        '002'
    ] and not os.path.exists(os.path.join(d, b.out))
    gone(b, given)
    ok, text = shown(b, capsys)
    assert not ok and CHANGED in text


@pytest.mark.parametrize(
    'name, removal, ok, says',
    [('twice', True, False, CHANGED), ('twice', False, False, MAYBE), ('back', True, True, UNSURE)],
)
def test_a_later_result_with_nothing_left_but_its_session(later_run, capsys, name, removal, ok, says):
    """Result 2's PDF, record and reviewed order removed, its session kept. Where `release/removed.json` names the PDF its session says it made, the session
    is bound to that result, and the readings it started from are the approved ones: a change is shown as one ('twice': 'vīda' since). Without it, only a
    possible change. A reading changed and changed back ('back') is no change by the sessions alone: the approval stays with its note."""
    b, given = later_run(name)
    d = folders(b)[1]
    r2 = core.load(os.path.join(d, 'record.json'))
    shutil.rmtree(d)
    os.remove(ses(b, '002').replace('.json', '.workorder.json'))
    if removal:
        os.makedirs(os.path.join(b.R, 'release'), exist_ok=True)
        core.save(
            os.path.join(b.R, 'release', 'removed.json'),
            [{'version': '002', 'sha256': r2['document']['output_sha256'], 'bytes': 1, 'by': 'Kim', 'removed': day(3)}],
        )
    gone(b, given)
    got, text = shown(b, capsys)
    assert got is ok and says in text


def test_a_review_started_again_from_before_the_approved_result_is_open(later_run, capsys):
    """Approved on result 2 ('vīda'); result 3 started again from session 1 ('vida') and changed nothing in its own session."""
    b, given = later_run('restart')
    assert shown(b, capsys)[0] is False  # result 2 is there: compared
    gone(b, given)
    ok, text = shown(b, capsys)
    assert (
        not ok and MAYBE in text and 'started again from before' in text and 'OCR Text Approval' in ship(evaluated(b))
    )
    b.again()
    rv = review(b)
    assert rv['ocr_text_approved'] is None and rv['ocr_text_reset']['why'] == 'unknown'


def test_a_reading_changed_and_changed_back_stays_open(later_run, capsys):
    """'vida', then 'vīda', then 'vida' again, approved on the first: result 2's PDF shows the change in between, so a new verdict is asked for. One
    verdict too many: the sessions alone would show the same reading, which is no change, but a kept PDF that differs is taken first."""
    b, given = later_run('back')
    gone(b, given)
    ok, text = shown(b, capsys)
    assert not ok and CHANGED in text


def test_a_result_made_in_the_same_second_as_the_approval_may_come_after_it(older_run, capsys):
    b = older_run('word', recorded=day(2))
    ok, text = shown(b, capsys)
    assert not ok and MAYBE in text  # 'vīda' made then: maybe after it
    assert shown(older_run('word-same', recorded=day(2)), capsys)[0] is True  # the same text either way


@pytest.mark.parametrize('name, ok', [('word', False), ('word-same', True)])
def test_an_approval_given_before_the_first_result(older_run, capsys, name, ok):
    b = older_run(name, given=0)
    gone(b, 1)
    assert shown(b, capsys)[0] is ok


def test_a_finish_before_the_approval_applied_after_it_is_later(older_run, capsys):
    """Session 2 was finished before the approval and applied after it: what it attached came after the approval."""
    b = older_run('word')
    s = core.load(ses(b, '002'))
    s['finished'] = s['started'] = day(1).replace('T10', 'T11')
    core.save(ses(b, '002'), s)
    assert shown(b, capsys)[0] is False
    gone(b, 1)
    ok, text = shown(b, capsys)
    assert not ok and CHANGED in text


@pytest.mark.parametrize('drop, says', [(('start',), CHANGED), (('start', 'since_start'), MAYBE)])
def test_older_session_records(older_run, capsys, drop, says):
    """Without `start`, what since_start says was changed is put back; without either, a reading chosen in that session is a possible change."""
    for name in ('word', 'word-same'):
        b = older_run(name)
        gone(b, 1)
        s = core.load(ses(b, '002'))
        for k in drop:
            s.pop(k, None)
        core.save(ses(b, '002'), s)
        ok, text = shown(b, capsys)
        assert (ok, UNSURE in text) == (True, True) if name == 'word-same' else (not ok and says in text)


def test_a_session_record_that_names_another_pdf_proves_nothing(older_run, capsys):
    b = older_run('word-same')
    gone(b, 1)
    s = core.load(ses(b, '002'))
    s['version']['pdf_sha256'] = '0' * 64
    core.save(ses(b, '002'), s)
    ok, text = shown(b, capsys)
    assert not ok and MAYBE in text


def test_a_correction_after_the_approval_ends_it_with_the_result_gone(older_run, capsys):
    """#215 ends the approval when a correction is saved or removed, whatever is left of the approved result."""
    b = older_run('word-same')
    gone(b, 1)
    correct(b, 1, 'harbor', 'harbour')
    rv = review(b)
    assert rv['ocr_text_approved'] is None and rv['ocr_text_reset']['action'] == 'saved'
    c = O.corrections(b.intake)[0]
    O.record_correction(
        b.R, {'remove': True, 'page': 1, 'mark': O.correction_mark(c), 'reviewer': 'Lee'}, None, via='page'
    )
    assert review(b)['ocr_text_approved'] is None and shown(b, capsys)[0] is False


# ------------------------------------------------------------------ a surviving link that can't be trusted, a result whose session is gone (60b G1, round 13)
RECORDS = "the records of the later reviews of this book are incomplete or don't agree"
LINKS = ['from-ai', 'from-earlier', 'from-self', 'from-forward', 'from-missing', 'id-only']


def link(b, sid, how):
    """60b section 2's changes to a later session's record, its result's row kept as it was."""
    p = ses(b, sid)
    s = core.load(p)
    row = next(w for w in b.rec['review']['sessions'] if w['id'] == sid)
    if how == 'from-ai':
        s['from'] = 'ai'
    if how == 'from-earlier':
        s['from'] = 'ai' if row['from'] == '001' else '001'
    if how == 'from-self':
        s['from'] = sid
    if how == 'from-forward':
        s['from'] = '009'
    if how == 'from-missing':
        s.pop('from')
    if how == 'id-only':
        s = {'id': sid}
    core.save(p, s)


@pytest.mark.parametrize('how', LINKS)
@pytest.mark.parametrize('name, given', [('word', 1), ('middle', 2), ('word-same', 1)])
def test_a_link_that_cant_be_trusted_proves_nothing(older_run, capsys, name, given, how):
    """The later result's session disagrees with its row about where it started, has no such link, or points at itself or ahead: every OCR page is open,
    as a possible change, never a known one. word-same opens too, one verdict too many: nothing that can be trusted shows its readings. A record
    holding only its id has no status: it can't be read as a session's record at all (round 16), and says so."""
    b = older_run(name, given=given)
    gone(b, given)
    cur = S.current_id(b.rec)
    link(b, cur, how)
    ok, text = shown(b, capsys)
    assert (
        not ok
        and MAYBE in text
        and (G.UNSURE_WHY['damaged'] if how == 'id-only' else RECORDS) in text
        and 'holds text that changed' not in text
    )
    assert 'OCR Text Approval' in ship(evaluated(b)) and not os.path.exists(
        os.path.join(b.R, 'release', 'shipped.json')
    )
    if how in ('from-ai', 'id-only'):  # the next Finish ends it into the history, or refuses to start
        was = review(b)['ocr_text_approved']
        if how == 'id-only':
            with pytest.raises(S.Damaged):
                b.again()
            assert review(b)['ocr_text_approved'] == was
            return
        b.again()
        rv = review(b)
        assert rv['ocr_text_approved'] is None and rv['history'][-1] == was and rv['ocr_text_reset']['why'] == 'unknown'


@pytest.mark.parametrize('how', ['from-ai', 'file-gone'])
@pytest.mark.parametrize('name', ['word', 'word-same'])
def test_a_fresh_verdict_counts_where_the_records_cant_be_trusted(older_run, capsys, name, how):
    b = older_run(name)
    gone(b, 1)
    if how == 'from-ai':
        link(b, '002', 'from-ai')
    else:
        os.remove(ses(b, '002'))
    assert shown(b, capsys)[0] is False
    b.verdict(who='Lee')
    assert shown(b, capsys)[0] is True and ship(evaluated(b)) == 1


def test_a_link_that_cant_be_trusted_in_a_running_process_and_the_race(older_run, results, tmp_path, capsys):
    """On word-same, which can pass, so the cache is seen to follow the file both ways (64b section 4a item 2): the gate and the home list."""
    b = older_run('word-same')
    gone(b, 1)
    p = ses(b, '002')
    raw = open(p, 'rb').read()
    seen = []
    for step in ('true', 'from-ai', 'back', 'from-ai'):
        if step == 'from-ai':
            link(b, '002', 'from-ai')
        if step == 'back':
            open(p, 'wb').write(raw)
        seen.append(shown(b, capsys)[0])
    assert seen == [True, False, True, False]
    open(p, 'wb').write(raw)
    evaluated(b)
    gates = []  # the gate, with the evaluation recorded
    for step in ('true', 'from-ai', 'back', 'from-ai'):
        if step == 'from-ai':
            link(b, '002', 'from-ai')
        if step == 'back':
            open(p, 'wb').write(raw)
        gates.append(MP.ship_gate(b.R, b.rec)['ok'])
    assert gates == [True, False, True, False]
    open(p, 'wb').write(raw)
    shutil.rmtree(os.path.join(b.R, 'release'))
    d = os.path.dirname(b.R)
    H_ = os.path.join(os.path.dirname(d), 'home-runs')
    os.makedirs(os.path.join(H_, 'book'))
    shutil.copytree(b.R, os.path.join(H_, 'book', 'run'))
    s = {'runs': H_, 'jobs': os.path.join(os.path.dirname(d), 'home-jobs')}
    os.makedirs(s['jobs'])
    q = os.path.join(H_, 'book', 'run', 'reviews', 'sessions', '002.json')
    rows = []
    for step in ('true', 'from-ai', 'back', 'from-ai'):
        open(q, 'wb').write(raw)
        if step == 'from-ai':
            x = json.loads(raw)
            x['from'] = 'ai'
            core.save(q, x)
        rows.append(next(r for r in home.index(s)['runs'] if r['run'] == 'book/run')['status'])
    assert rows == ['Pending Evaluation', 'Not Ready', 'Pending Evaluation', 'Not Ready']
    g = evaluated(older(copy(results['word-same'][0], tmp_path / 'ws2'), results['word-same'][1], 1))
    x = older(copy(results['word'][0], tmp_path / 'word2'), results['word'][1], 1)
    gone(x, 1)
    link(x, '002', 'from-ai')
    got = []
    with runlock.record_lock(g.R, 5):
        t = threading.Thread(target=lambda: got.append(ship(g, wait=30)))
        t.start()
        time.sleep(1)
        assert t.is_alive()
        for n in (
            'record.json',
            g.out,
            os.path.join('_intake', 'intake.json'),
            os.path.join('reviews', 'sessions', '002.json'),
        ):
            shutil.copy2(os.path.join(x.R, n), os.path.join(g.R, n))
        shutil.rmtree(folders(g)[0])
        os.remove(ses(g, '001'))
    t.join()
    assert 'OCR Text Approval' in got[0] and not os.path.exists(os.path.join(g.R, 'release', 'shipped.json'))


def test_links_that_can_be_trusted_stay_as_they_were(older_run, results, tmp_path, capsys):
    """A consistent restart (file and row say the same) is a restart; a row without a link leaves the file's, which shows the change."""
    b = older_run('word')
    gone(b, 1)
    link(b, '002', 'from-ai')
    r = b.rec
    next(w for w in r['review']['sessions'] if w['id'] == '002')['from'] = 'ai'
    core.save(os.path.join(b.R, 'record.json'), r)
    ok, text = shown(b, capsys)
    assert not ok and 'started again from before' in text
    b = older(copy(results['word'][0], tmp_path / 'word2'), results['word'][1], 1)
    gone(b, 1)
    r = b.rec
    next(w for w in r['review']['sessions'] if w['id'] == '002').pop('from')
    core.save(os.path.join(b.R, 'record.json'), r)
    ok, text = shown(b, capsys)
    assert not ok and CHANGED in text


@pytest.mark.parametrize('name, given, sid', [('word', 1, '002'), ('middle', 2, '003'), ('word-same', 1, '002')])
def test_a_result_whose_session_is_gone_keeps_the_approval_open(older_run, capsys, name, given, sid):
    """The approved result can't be compared, and the result after it lost its session's record (its row is kept): what it attached can't be shown to be
    what was approved. Open as a possible change; word-same too, since nothing proves its readings.
    middle keeps its session 1: Review again from the current result is refused (no older session is taken for it), from session 1 it works, and that
    Finish ends the approval into the history under a new number. word and word-same then have no session record left: every Review again is refused,
    from session 1 and from the AI's order too, and nothing is written (round 16: no review is made up in place of the lost ones)."""
    b = older_run(name, given=given)
    gone(b, given)
    os.remove(ses(b, sid))
    ok, text = shown(b, capsys)
    assert not ok and MAYBE in text and RECORDS in text and 'OCR Text Approval' in ship(evaluated(b))
    if name != 'middle':
        files = lambda: {
            os.path.relpath(os.path.join(d, n), b.R): sha(os.path.join(d, n)) for d, _, ns in os.walk(b.R) for n in ns
        }
        was = files()
        for src in (None, '001', 'ai'):
            with pytest.raises(S.Refused, match='earlier review sessions are missing'):
                b.again(src=src)
        assert files() == was and S.read_all(b.R) == ([], [])
        return
    with pytest.raises(S.Refused, match='missing or incomplete'):
        b.again()
    was = review(b)['ocr_text_approved']
    b.again(src='001')
    rv = review(b)
    assert (
        rv['ocr_text_approved'] is None and rv['history'][-1] == was and S.current_id(b.rec) == f'{int(sid) + 1:03d}'
    )  # never the lost number


def test_a_changed_page_reading_whose_session_is_gone(later_run, capsys):
    b, given = later_run('reading')
    gone(b, given)
    os.remove(ses(b, '002'))
    ok, text = shown(b, capsys)
    assert not ok and MAYBE in text and 'PDF 2' in text


@pytest.mark.parametrize('both', [False, True])
def test_the_same_reading_with_and_without_direct_evidence(later_run, capsys, both):
    """Three results, one reading, approved on the first. The last result's session gone: the second still shows the readings the approval was given
    for, and they are the last result's, so the approval keeps its note. With the second's session gone too, nothing proves them: open."""
    b, given = later_run('same3')
    gone(b, given)
    os.remove(ses(b, '003'))
    if both:
        os.remove(ses(b, '002'))
    ok, text = shown(b, capsys)
    assert (ok, text.startswith('Approved (Kim') and UNSURE in text, MAYBE in text) == (
        (False, False, True) if both else (True, True, False)
    )


def test_a_true_absence_keeps_the_note(older_run, capsys):
    """Only the approved result is gone (its folder, session, order and row): every later link is there and shows no change. The note stays."""
    b = older_run('word-same')
    gone(b, 1, order=True)
    r = b.rec
    r['review']['sessions'] = [w for w in r['review']['sessions'] if w['id'] != '001']
    core.save(os.path.join(b.R, 'record.json'), r)
    ok, text = shown(b, capsys)
    assert ok and UNSURE in text and ship(evaluated(b)) == 1


# ------------------------------------------------------------------ history: a run reviewed before sessions were kept, or one whose records are lost (64b 4a, round 16)
def legacy(b):
    """A run as one reviewed before sessions were kept leaves it: no session record, reviewed order, kept version or session in its record."""
    for d in ('sessions', 'versions'):
        shutil.rmtree(os.path.join(b.R, 'reviews', d), ignore_errors=True)
    r = b.rec
    r['review'].pop('session', None)
    r['review'].pop('sessions', None)
    r['review'].pop('pending', None)
    core.save(os.path.join(b.R, 'record.json'), r)
    return b


def page(b, setup):
    R = setup / 'runs' / 'book' / 'r1'
    shutil.copytree(b.R, R)
    return RN.state(settings(setup), 'book/r1', str(R))


def test_a_run_reviewed_before_sessions_were_kept_is_adopted(older_run, setup):
    """Its recorded review becomes Session 1, the next one is 2, and the run page shows the legacy view."""
    b = legacy(older_run('word-same'))
    assert S.never_had_sessions(b.R, b.rec) and S.next_id(b.R) == '001'
    st = page(b, setup)
    assert st['legacy_review'] is True and st['sessions_lost'] is None
    s = S.open_session(b.R, b.rec, None, say=quiet)
    one = S.session(b.R, '001')
    assert s['id'] == '002' and one['summary_only'] and one['from'] == 'summary'


@pytest.mark.parametrize('keep', ['rows', 'orders', 'versions', 'pending'])
def test_any_trace_of_sessions_means_lost_records_not_a_legacy_run(older_run, setup, keep):
    """Every session record gone, one kind of evidence of them left: never the legacy view, every Review again refused with nothing written."""
    b = older_run('word-same')
    p = os.path.join(b.R, 'reviews')
    r = b.rec
    for n in os.listdir(os.path.join(p, 'sessions')):
        if keep != 'orders' or not n.endswith('.workorder.json'):
            os.remove(os.path.join(p, 'sessions', n))
    if keep != 'versions':
        shutil.rmtree(os.path.join(p, 'versions'))
    if keep != 'rows':
        r['review'].pop('sessions', None)
        r['review'].pop('session', None)
    if keep == 'pending':
        r['review']['pending'] = {'session': '003', 'status': 'finished'}
    core.save(os.path.join(b.R, 'record.json'), r)
    assert not S.never_had_sessions(b.R, b.rec)
    st = page(b, setup)
    assert st['legacy_review'] is False and 'earlier review sessions are missing' in st['sessions_lost']
    files = lambda: {
        os.path.relpath(os.path.join(d, n), b.R): sha(os.path.join(d, n)) for d, _, ns in os.walk(b.R) for n in ns
    }
    was = files()
    for src in (None, '001', 'ai'):
        with pytest.raises(S.Refused, match='earlier review sessions are missing'):
            S.open_session(b.R, b.rec, src, None, src is not None, say=quiet)
    assert files() == was


# ------------------------------------------------------------------ the same refusal at every door: the app's Review again, its route, the terminal (75b 4a, round 17)
def snap(*ds):
    return {
        os.path.relpath(os.path.join(d, n), str(t)): sha(os.path.join(d, n))
        for t in ds
        for d, _, ns in os.walk(t)
        for n in ns
    }


def broken(b, how, basis):
    """lost: every session record gone, traces left (rows, reviewed orders, kept versions); damaged: one cut off. basis: reviews/basis.json kept or
    not (then the app would check the run again first, a pin)."""
    if how == 'lost':
        gone(b, 1)
        os.remove(ses(b, '002'))
    else:
        cut(ses(b, '002'))
    if not basis:
        os.remove(os.path.join(b.R, 'reviews', 'basis.json'))
    return b


@pytest.mark.parametrize('basis', [True, False])
@pytest.mark.parametrize(
    'how, says', [('lost', 'earlier review sessions are missing'), ('damaged', "Session 2 of this book can't be read")]
)
@pytest.mark.parametrize('src', [None, '001', 'ai'])
def test_review_again_is_refused_before_any_job_or_pin(older_run, setup, how, says, basis, src):
    """runs.start_review() refuses with the review's own words before it queues a pin or a review job: no job file, no basis, nothing written."""
    b = broken(older_run('word-same'), how, basis)
    s = settings(setup)
    R = setup / 'runs' / 'book' / 'r1'
    shutil.copytree(b.R, R)
    was = snap(R, s['jobs']) if os.path.isdir(s['jobs']) else snap(R)
    with pytest.raises(ValueError, match=says):
        RN.start_review(s, 'book/r1', str(R), 8760, src)
    assert (snap(R, s['jobs']) if os.path.isdir(s['jobs']) else snap(R)) == was and os.path.exists(
        R / 'reviews' / 'basis.json'
    ) is basis


@pytest.mark.parametrize('how', ['lost', 'damaged'])
def test_the_review_route_refuses_and_changes_nothing(older_run, app, how):
    """POST /api/run/<run>/review on the running app: 409 with the words, no job, no file changed; the run page offers no Review again."""
    port, t = app['port'], app['t']
    b = broken(older_run('word-same'), how, False)
    R = t / 'runs' / 'lostbook' / 'r1'
    shutil.copytree(b.R, R)
    J = t / 'runs' / '.app'
    was = snap(R, J)
    st, body, _ = get(
        port,
        '/api/run/lostbook/r1/review',
        method='POST',
        headers={'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{port}'},
        body='{}',
    )
    assert (
        st == 409
        and ('missing' if how == 'lost' else "can't be read") in json.loads(body)['error']
        and snap(R, J) == was
    )
    d = json.loads(get(port, '/api/run/lostbook/r1')[1])
    assert (d.get('sessions_lost') if how == 'lost' else d.get('damaged')) and 'Nothing was changed' not in str(
        d.get('sessions_lost')
    )


@pytest.mark.parametrize('src', [None, '001', 'ai'])
def test_the_terminal_refuses_before_its_pin(older_run, src):
    """review_workorder.py --reopen on lost records with no basis yet: refused in the review's words, the pin never runs, nothing is written; --sessions
    says the records are missing (never "reviewed before sessions were kept")."""
    b = broken(older_run('word-same'), 'lost', False)
    was = snap(b.R)
    run = lambda *a: subprocess.run(
        [sys.executable, 'review_workorder.py', b.R, *a],
        cwd=os.path.dirname(HERE),
        capture_output=True,
        text=True,
        env={**os.environ, 'VERAPDF': 'off'},
    )
    r = run('--reopen', '--no-browser', *(['--from', src] if src else []))
    assert (
        r.returncode != 0
        and 'earlier review sessions are missing' in r.stderr
        and 'pinning' not in r.stdout
        and snap(b.R) == was
    )
    out = run('--sessions').stdout
    assert 'records of the earlier sessions are missing' in out and 'before sessions were kept' not in out


# ------------------------------------------------------------------ an open session on damaged history, and a save interrupted on lost history (81a L1, L2)
def test_an_open_session_on_damaged_history_is_neither_continued_nor_discarded(older_run, setup):
    """The run page offers no "Continue review", "Discard" or "Apply" while a record can't be read, and says why; the job card after an interrupted review
    offers no "Continue"; both requests are refused with nothing written."""
    b = older_run('word-same')
    S.open_session(b.R, b.rec, None, say=quiet)
    cut(ses(b, '001'))
    st = page(b, setup)
    R = setup / 'runs' / 'book' / 'r1'
    assert (
        st['open']
        and '"Continue review", "Review again", "Discard" and "Apply" aren\'t offered' in st['damaged']['text']
    )
    js = open(os.path.join(os.path.dirname(HERE), 'webapp', 'panel.js'), encoding='utf-8').read()
    assert (
        'const held = !!(s.damaged || s.sessions_lost);' in js
        and 'if (s.open && !held) h += \'<button type="button" class="pp-primary" id="pp-review"' in js
    )
    assert (
        'if (s.open && !held) h += \'<button type="button" id="pp-discard"' in js
        and 'if (s.unapplied && !s.open && !held)' in js
    )
    assert RN.after_interrupt(str(R), {'kind': 'review', 'started': '2026-01-01T00:00:00'})['state'] == 'none'
    was = snap(R)
    with pytest.raises(ValueError, match="can't be read"):
        RN.start_review(settings(setup), 'book/r1', str(R), 8760)
    r = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--discard-open'],
        cwd=os.path.dirname(HERE),
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0 and "can't be read" in r.stderr and snap(R) == was


def pending(R, stage, to='003', old='002'):
    """An interrupted promotion of a new result (session `to`) at `stage`, as promote() leaves each stage."""
    out = 'book_remediated.pdf'
    W_ = os.path.join(R, 'reviews', 'work')
    V = os.path.join(R, 'reviews', 'versions', old)
    os.makedirs(W_)
    shutil.copy2(os.path.join(R, out), os.path.join(W_, out))
    r2 = core.load(os.path.join(R, 'record.json'))
    r2['written'] = day(9)
    r2['review']['session'] = to
    core.save(os.path.join(W_, 'record.json'), r2)
    if stage in ('move new', 'remirror', 'banner'):
        os.makedirs(V)
        shutil.copy2(os.path.join(R, 'record.json'), os.path.join(V, 'record.json'))
        for n in (out, 'review.md', 'review.html'):
            shutil.move(os.path.join(R, n), os.path.join(V, n))
    if stage in ('remirror', 'banner'):
        for n in (out, 'record.json'):
            shutil.move(os.path.join(W_, n), os.path.join(R, n))
    core.save(os.path.join(R, 'reviews', 'promoting.json'), {'to': to, 'from': old, 'out': out, 'stage': stage})


def cli(R, *a):
    return subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), *a] + (['--no-browser'] if '--reopen' in a else []),
        cwd=os.path.dirname(HERE),
        capture_output=True,
        text=True,
        env={**os.environ, 'VERAPDF': 'off'},
    )


@pytest.mark.parametrize('stage', ['save old', 'move new', 'remirror', 'banner'])
def test_a_save_interrupted_on_lost_history_waits_and_writes_nothing(older_run, setup, stage):
    """Every record lost, a promotion pending: the terminal's --reopen and --apply and the app's Review again and Apply refuse before it is completed or
    anything is pinned, keeping the marker, the work and versions folders and the record as they are. The run page says the save waits; the job card
    offers no "Try again"; nothing can be shipped."""
    b = older_run('word')
    kept = os.path.join(os.path.dirname(b.R), 'kept')
    os.makedirs(kept)
    for n in os.listdir(os.path.join(b.R, 'reviews', 'sessions')):
        if not n.endswith('.workorder.json'):
            os.rename(os.path.join(b.R, 'reviews', 'sessions', n), os.path.join(kept, n))
    s = settings(setup)
    R = setup / 'runs' / 'book' / 'r1'
    shutil.copytree(b.R, R)
    pending(str(R), stage)
    was = snap(R)
    for what in ('--reopen', '--apply'):
        r = cli(R, what)
        assert (
            r.returncode != 0
            and 'earlier review sessions are missing' in r.stderr
            and 'waits until' in r.stderr
            and 'completing' not in r.stdout
        )
    for f in (lambda: RN.start_review(s, 'book/r1', str(R), 8760), lambda: RN.start_apply(s, 'book/r1', str(R))):
        with pytest.raises(ValueError, match='earlier review sessions are missing'):
            f()
    st = RN.state(s, 'book/r1', str(R))
    assert st['save_waiting'] == S.SAVE_WAITING and st['sessions_lost']
    assert RN.after_interrupt(str(R), {'kind': 'apply', 'started': '2026-01-01T00:00:00'}) == {
        'state': 'none',
        'text': S.SAVE_WAITING,
    }
    assert MP.ship_gate(str(R), core.load(os.path.join(R, 'record.json')))['ok'] is False and snap(R) == was


@pytest.mark.parametrize('stage', ['save old', 'remirror'])
def test_the_save_finishes_once_the_records_are_back(older_run, stage):
    """The records put back: the next --apply completes the promotion once (the old result kept in versions/002, the new one current), and a second
    finds nothing to complete."""
    b = older_run('word')
    kept = os.path.join(os.path.dirname(b.R), 'kept')
    os.makedirs(kept)
    for n in os.listdir(os.path.join(b.R, 'reviews', 'sessions')):
        if not n.endswith('.workorder.json'):
            os.rename(os.path.join(b.R, 'reviews', 'sessions', n), os.path.join(kept, n))
    pending(b.R, stage)
    assert cli(b.R, '--apply').returncode != 0 and os.path.exists(os.path.join(b.R, 'reviews', 'promoting.json'))
    for n in os.listdir(kept):
        os.rename(os.path.join(kept, n), os.path.join(b.R, 'reviews', 'sessions', n))
    r = cli(b.R, '--apply')
    assert 'completing an interrupted promotion' in r.stdout and not os.path.exists(
        os.path.join(b.R, 'reviews', 'promoting.json')
    )
    assert S.current_id(b.rec) == '003' and os.path.isfile(
        os.path.join(b.R, 'reviews', 'versions', '002', 'record.json')
    )
    assert (
        r.returncode == 0 and f'saved: session 3 is the current result in {b.R}' in r.stdout
    )  # 85a N2: a success, said as one
    was = snap(b.R)
    r = cli(b.R, '--apply')
    assert 'completing' not in r.stdout and 'saved:' not in r.stdout and snap(b.R) == was  # once only


def test_an_ordinary_interrupted_save_still_finishes(older_run):
    b = older_run('word-same')
    pending(b.R, 'save old')
    r = cli(b.R, '--apply')
    assert (
        'completing an interrupted promotion' in r.stdout
        and S.current_id(b.rec) == '003'
        and not os.path.exists(os.path.join(b.R, 'reviews', 'promoting.json'))
    )
    assert r.returncode == 0


def test_the_job_card_says_the_interrupted_save_finished(older_run):
    """85a N2: an app job that only finished an interrupted save ends as done, and its card says the save finished, not "failed" and not that a
    session was applied."""
    from webapp import logs as LG

    b = older_run('word-same')
    pending(b.R, 'save old')
    r = cli(b.R, '--apply')
    assert r.returncode == 0
    out = LG.outcome(r.stdout)
    assert out == 'saved: session 3 is the current result'
    line = RN.result(b.R, {'kind': 'apply', 'status': 'done', 'ended': '2026-12-21T10:04:00'}, {'outcome': out})
    assert (
        line.startswith('interrupted save finished: Session 3 is the current result')
        and 'applied' not in line
        and 'failed' not in line
    )


def test_a_record_cut_between_the_check_and_the_lock_is_refused_under_the_lock(older_run, monkeypatch, capsys):
    """85a N1: the history is asked again inside the lock. A session record cut just after the first check answered: the save is not completed, the
    marker stays, nothing else is written, and the command refuses with the damaged-record words."""
    import review_workorder as RW

    b = older_run('word-same')
    pending(b.R, 'save old')
    real = S.history_blocked
    calls = []
    after = {}

    def first_clean(R, rec):
        calls.append(1)
        if len(calls) == 1:
            cut(ses(b, '001'))
            after['snap'] = snap(b.R)
            return None  # the race, forced: clean, then cut
        return real(R, rec)

    monkeypatch.setattr(S, 'history_blocked', first_clean)
    monkeypatch.setattr(sys, 'argv', ['review_workorder.py', b.R, '--apply'])
    with pytest.raises(SystemExit) as e:
        RW.main()
    assert len(calls) >= 2 and "can't be read" in str(e.value.code) and 'waits until' in str(e.value.code)
    assert (
        os.path.exists(os.path.join(b.R, 'reviews', 'promoting.json'))
        and snap(b.R) == after['snap']
        and 'completing' not in capsys.readouterr().out
    )


@pytest.mark.parametrize('how', ['gone', 'cut'])
def test_a_run_record_lost_between_the_check_and_the_lock_is_refused_under_the_lock(
    older_run, monkeypatch, capsys, how
):
    """133r L1: the run's own record.json removed, or cut to invalid JSON, just after the first check: under the lock the step refuses in plain
    words, the waiting save keeps its marker, nothing is written, and the old record is never used in its place."""
    import review_workorder as RW

    b = older_run('word-same')
    pending(b.R, 'save old')
    real = S.history_blocked
    calls = []
    after = {}
    rp = os.path.join(b.R, 'record.json')

    def first_clean(R, rec):
        calls.append(1)
        if len(calls) == 1:
            if how == 'gone':
                os.remove(rp)
            else:
                open(rp, 'w', encoding='utf-8').write('{"glance": ')
            after['snap'] = snap(b.R)
            return None
        return real(R, rec)

    monkeypatch.setattr(S, 'history_blocked', first_clean)
    monkeypatch.setattr(sys, 'argv', ['review_workorder.py', b.R, '--apply'])
    with pytest.raises(SystemExit) as e:
        RW.main()
    assert "run record can't be read now" in str(e.value.code) and 'waits until' in str(e.value.code), e.value.code
    assert (
        len(calls) == 1
        and os.path.exists(os.path.join(b.R, 'reviews', 'promoting.json'))
        and snap(b.R) == after['snap']
    )
    assert 'completing' not in capsys.readouterr().out


def test_healthy_legacy_and_partial_runs_still_start(results, setup):
    """The same door stays open: a healthy run, a run reviewed before sessions were kept (with a pin first when it has no basis), and a partly lost run
    from a session that is there."""
    s = settings(setup)
    out = {}

    def nobasis(b):
        legacy(b)
        os.remove(os.path.join(b.R, 'reviews', 'basis.json'))
        return b

    def partial(b):
        os.remove(ses(b, '002'))
        os.remove(ses(b, '003'))
        return b

    for name, book_, fix in (
        ('healthy', 'word-same', lambda b: b),
        ('legacy', 'word-same', legacy),
        ('legacy-nobasis', 'word-same', nobasis),
        ('partial', 'middle', partial),
    ):
        b = fix(older(copy(results[book_][0], setup / name), results[book_][1], 1))
        R = setup / 'runs' / name / 'r1'
        shutil.copytree(b.R, R)
        out[name] = RN.start_review(s, f'{name}/r1', str(R), 8760, '001' if name == 'partial' else None)['kind']
    assert out == {'healthy': 'review', 'legacy': 'review', 'legacy-nobasis': 'pin', 'partial': 'review'}


def test_a_source_that_doesnt_exist_writes_nothing(older_run):
    b = older_run('middle', given=2)
    os.remove(ses(b, '002'))
    was = sha(os.path.join(b.R, 'reviews', 'basis.json'))
    with pytest.raises(S.Refused, match='no finished session 002'):
        S.open_session(b.R, b.rec, '002', None, True, say=quiet)
    assert sha(os.path.join(b.R, 'reviews', 'basis.json')) == was and not os.path.exists(
        os.path.join(b.R, 'reviews', 'review_items.json')
    )


# ------------------------------------------------------------------ a newer session's record without a status, and the numbers at the edge (73a)
@pytest.mark.parametrize(
    'how, damaged',
    [
        ('id-only', True),
        ('status-missing', True),
        ('status-null', True),
        ('status-unknown', True),
        ('abandoned', False),
        ('finished', False),
    ],
)
def test_a_newer_record_without_a_status_is_damaged(older_run, capsys, how, damaged):
    """A finished newer review whose record lost its status, or holds only its id, may be the one that waits: shipping, a verdict and every change are
    refused, as for any damaged newer record. An abandoned one is a discarded review: no block. A whole finished one waits to be applied."""
    b = older_run('word-same')
    s = core.load(ses(b, '002'))
    s3 = {**s, 'id': '003', 'from': '002', 'status': 'finished'}
    s3.pop('version')
    s3.pop('applied', None)
    if how == 'id-only':
        s3 = {'id': '003'}
    if how == 'status-missing':
        s3.pop('status')
    if how == 'status-null':
        s3['status'] = None
    if how == 'status-unknown':
        s3['status'] = 'paused'
    if how == 'abandoned':
        s3['status'] = 'abandoned'
    core.save(ses(b, '003'), s3)
    shutil.copy2(ses(b, '002').replace('.json', '.workorder.json'), ses(b, '003').replace('.json', '.workorder.json'))
    assert shown(b, capsys)[0] is True
    evaluated(b)
    rec = b.rec
    why = MP.ship_gate(b.R, rec)['why'] or ''
    assert (S.read_all(b.R)[1] == ['003']) is damaged and ("Session 3 of this book can't be read" in why) is damaged
    if damaged:
        assert ship(b) == why and RN.unapplied(b.R, rec) is None
        for f in (
            lambda: b.verdict(who='Lee'),
            lambda: S.open_session(b.R, rec, None, say=quiet),
            lambda: S.discard_open(b.R, say=quiet),
        ):
            with pytest.raises(S.Damaged):
                f()
    elif how == 'finished':
        assert 'Session 3 is finished and not yet applied' in why and RN.unapplied(b.R, rec)['id'] == '003'
    else:
        assert why == '' and ship(b) == 1


@pytest.mark.parametrize('names', [['999'], ['999', '1000']])
def test_the_last_session_number_is_999(older_run, names):
    """next_id() refuses past 999 before anything is written: a 1000th record is a number the readers don't take, and the next would reuse it."""
    b = older_run('word-same')
    s = core.load(ses(b, '002'))
    for n in names:
        core.save(
            os.path.join(b.R, 'reviews', 'sessions', f'{n}.json'), {**s, 'id': n, 'from': '002', 'status': 'abandoned'}
        )
    was = sorted(os.listdir(os.path.join(b.R, 'reviews', 'sessions')))
    with pytest.raises(S.Refused, match='999 review sessions'):
        S.open_session(b.R, b.rec, None, say=quiet)
    assert sorted(os.listdir(os.path.join(b.R, 'reviews', 'sessions'))) == was and not os.path.exists(
        os.path.join(b.R, 'reviews', 'review_items.json')
    )


def test_a_name_in_other_digits_is_no_session(older_run):
    """Only three ASCII digits name a session; a file named in other digits is left alone and takes no number."""
    b = older_run('word-same')
    s = core.load(ses(b, '002'))
    odd = os.path.join(b.R, 'reviews', 'sessions', '٠٠٣.json')
    core.save(odd, {**s, 'id': '٠٠٣'})
    assert (
        [x['id'] for x in S.read_all(b.R)[0]] == ['001', '002']
        and S.next_id(b.R) == '003'
        and S.open_session(b.R, b.rec, None, say=quiet)['id'] == '003'
        and os.path.exists(odd)
    )


# ------------------------------------------------------------------ a known field of another type (60b section 2, Low)
@pytest.mark.parametrize(
    'field, value',
    [
        ('version', 'x'),
        ('decisions', []),
        ('start', []),
        ('since_start', 'x'),
        ('from', 1),
        ('decisions', {'ocr_words:1': 'x'}),
    ],
)
def test_a_field_of_another_type_is_a_damaged_record(older_run, capsys, field, value):
    """Counted as damaged: the next Finish refuses before anything is written, the number stays taken, and nothing is written over."""
    b = older_run('word')
    s = core.load(ses(b, '002'))
    s[field] = value
    core.save(ses(b, '002'), s)
    raw = open(ses(b, '002'), 'rb').read()
    files = lambda: {
        os.path.relpath(os.path.join(d, n), b.R): sha(os.path.join(d, n)) for d, _, ns in os.walk(b.R) for n in ns
    }
    was = files()
    assert S.read_all(b.R)[1] == ['002'] and shown(b, capsys)[0] is False
    with pytest.raises(S.Damaged):
        b.again()
    assert files() == was and open(ses(b, '002'), 'rb').read() == raw and S.next_id(b.R) == '003'


def test_an_older_record_without_optional_fields_is_readable(older_run):
    b = older_run('word')
    s = core.load(ses(b, '001'))
    core.save(ses(b, '001'), {k: s[k] for k in ('id', 'from', 'status', 'decisions')})
    assert S.read_all(b.R)[1] == []


# the shapes a real session record has had, by the census of 75b section 4 (fields and types only) and by the code that writes them
SHAPES_SEEN = {
    'open (opened, not finished)': {
        'id': '002',
        'from': '001',
        'status': 'open',
        'started': 't',
        'start': {'ocr_words:1': {'status': 'changed', 'value': 'x'}},
        'start_additions': [],
        'carried': 1,
        'not_carried': [],
        'gaps_ack': {},
        'basis': {},
        'input_sha256': 'h',
        'items_sha256': 'h',
    },
    'first review (no start)': {
        'id': '002',
        'from': 'ai',
        'status': 'applied',
        'started': None,
        'finished': 't',
        'applied': 't',
        'decisions': {},
        'additions': [],
        'carried': 0,
        'since_start': [],
        'ocr_verdict': None,
        'version': {'id': '002', 'pdf_sha256': None},
        'basis': {},
        'review': {},
    },
    'summary only (before sessions)': {
        'id': '002',
        'from': 'summary',
        'summary_only': True,
        'status': 'applied',
        'started': None,
        'finished': None,
        'applied': 't',
        'reviewer': None,
        'method': None,
        'review': {},
        'version': {'id': '002', 'pdf_sha256': None},
        'decisions': {},
        'additions': [],
    },
    'abandoned with its draft': {
        'id': '002',
        'from': '001',
        'status': 'abandoned',
        'abandoned': 't',
        'draft': None,
        'start': {},
        'start_additions': [],
    },
    'named, with notes': {
        'id': '002',
        'from': '001',
        'status': 'applied',
        'name': 'n',
        'notes': 'n',
        'decisions': {},
        'since_start': [{'id': 'additions', 'was': 0, 'now': 1}],
    },
}


@pytest.mark.parametrize('shape', sorted(SHAPES_SEEN))
def test_every_shape_a_session_record_has_had_is_readable(older_run, shape):
    b = older_run('word')
    core.save(ses(b, '002'), SHAPES_SEEN[shape])
    assert S.read_all(b.R)[1] == [] and S.session(b.R, '002')['status'] == SHAPES_SEEN[shape]['status']


def test_a_lost_sessions_number_is_never_given_again(older_run):
    """Its row, its reviewed order or its kept version still name it."""
    b = older_run('middle', given=2)
    for gone_ in ('002.json', '003.json'):
        os.remove(os.path.join(b.R, 'reviews', 'sessions', gone_))
    assert S.next_id(b.R) == '004'
    for n in os.listdir(os.path.join(b.R, 'reviews', 'sessions')):
        os.remove(os.path.join(b.R, 'reviews', 'sessions', n))
    assert S.next_id(b.R) == '004'  # the kept versions and the record's rows


# ------------------------------------------------------------------ a session record that can't be read (56b F2)
@pytest.mark.parametrize(
    'which, ok',
    [
        ('held, its folder gone', False),
        ('current, the held result gone', False),
        ('held, its folder kept', True),
        ('current, the held result kept', True),
    ],
)
@pytest.mark.parametrize('name', ['word', 'word-same'])
def test_a_damaged_session_record_is_never_read_as_missing(older_run, capsys, which, ok, name):
    """Where the approved result can't be compared, a damaged record from it on keeps the requirement open, saying why. Where it can, the comparison
    decides (word: changed, open; word-same: approved, ships). Every place loads; nothing is rewritten."""
    b = older_run(name)
    cur = which.startswith('current')
    p = ses(b, '002' if cur else '001')
    if 'gone' in which:
        shutil.rmtree(folders(b)[0])
        if cur:
            os.remove(ses(b, '001'))
    cut(p)
    raw = open(p, 'rb').read()
    got, text = shown(b, capsys)
    ok = ok and name == 'word-same'
    assert got is ok and (("can't be read" in text and MAYBE in text) if 'gone' in which else True)
    assert (ship(evaluated(b)) == 1) is ok and open(p, 'rb').read() == raw
    if not ok and name == 'word':
        b.verdict(who='Lee')
        assert (
            ship(evaluated(b)) == 1 and open(p, 'rb').read() == raw
        )  # a new verdict counts, the record stays as it is


def test_a_damaged_session_and_a_running_process_both_ways(older_run, capsys):
    """A cached answer never outlives the file it rests on: cut, put back, cut again."""
    b = older_run('word-same')
    gone(b, 1)
    p = ses(b, '002')
    raw = open(p, 'rb').read()
    seen = []
    for step in ('as is', 'cut', 'back', 'cut'):
        if step == 'cut':
            cut(p)
        if step == 'back':
            open(p, 'wb').write(raw)
        seen.append(shown(b, capsys)[0])
    assert seen == [True, False, True, False]
    d = os.path.dirname(b.R)
    runs_ = os.path.join(os.path.dirname(d), 'home-runs')
    os.makedirs(os.path.join(runs_, 'book'))
    shutil.copytree(b.R, os.path.join(runs_, 'book', 'run'))
    s = {'runs': runs_, 'jobs': os.path.join(os.path.dirname(d), 'home-jobs')}
    os.makedirs(s['jobs'])
    q = os.path.join(runs_, 'book', 'run', 'reviews', 'sessions', '002.json')
    row = lambda: next(r for r in home.index(s)['runs'] if r['run'] == 'book/run')['status']
    a = row()
    open(q, 'wb').write(raw)
    b_ = row()
    cut(q)
    c = row()
    assert (a, b_, c) == ('Not Ready', 'Pending Evaluation', 'Not Ready')


@pytest.mark.parametrize('status', ['finished', 'open'])
def test_a_damaged_newer_session_stops_shipping_and_every_change(older_run, capsys, status):
    """It may be the review that waits: nothing older is offered in its place, its number is never given again, and it is never written over."""
    b = older_run('word-same')
    s = {**core.load(ses(b, '002')), 'id': '003', 'from': '002', 'status': status}
    s.pop('version')
    core.save(ses(b, '003'), s)
    cut(ses(b, '003'))
    raw = open(ses(b, '003'), 'rb').read()
    rec = b.rec
    assert (
        shown(b, capsys)[0] is True
        and evaluated(b)
        and S.newer(b.R, rec) == {'finished': None, 'open': None, 'damaged': {'id': '003'}}
        and RN.unapplied(b.R, rec) is None
    )
    why = MP.ship_gate(b.R, rec)['why']
    assert why.startswith("The record of Session 3 of this book can't be read") and ship(b) == why
    assert S.next_id(b.R) == '004' and 'Session 3' in RN.damaged_words(['003'])
    for f in (
        lambda: S.save_session(b.R, {'id': '003', 'status': 'open'}),
        lambda: S.open_session(b.R, rec, None, say=quiet),
        lambda: S.discard_open(b.R, say=quiet),
        lambda: b.again(),
    ):
        with pytest.raises(S.Damaged):
            f()
    assert open(ses(b, '003'), 'rb').read() == raw and sorted(os.listdir(os.path.dirname(ses(b, '003')))) == [
        '001.json',
        '001.workorder.json',
        '002.json',
        '002.workorder.json',
        '003.json',
    ]


def test_the_run_page_names_a_damaged_session(older_run, setup):
    """The run page loads, says which record can't be read, and lists the others."""
    b = older_run('word-same')
    R = setup / 'runs' / 'book' / 'r1'
    shutil.copytree(b.R, R)
    cut(str(R / 'reviews' / 'sessions' / '001.json'))
    st = RN.state(settings(setup), 'book/r1', str(R))
    assert st['damaged']['ids'] == ['001'] and "Session 1 of this book can't be read" in st['damaged']['text']
    assert (
        [r['id'] for r in st['sessions']] == ['002'] and st['unapplied'] is None and not (st['clear'] or {}).get('ok')
    )


def test_an_earlier_damaged_session_leaves_a_proven_approval(older_run, capsys):
    """Session 1's record cut off, its result kept: the comparison with that result stands, and the book ships. Review again is refused in plain words."""
    b = older_run('word-same')
    cut(ses(b, '001'))
    assert shown(b, capsys) == (True, 'Approved (Kim on December 10, 2026)') and ship(evaluated(b)) == 1
    with pytest.raises(S.Damaged, match="Session 1 of this book can't be read"):
        S.open_session(b.R, b.rec, None, say=quiet)
