"""test_ocr_lost_evidence.py: an older approval of the OCR text whose approved result is gone, read from the reviews that came after it, and a review
session's record that can't be read (#227, review 56b F1 and F2). Invented scanned books (tests/scanbook.py) through the real steps; no model, no OCR,
no book content. The verdicts are test actions on invented text, never an approval of a book.

    python -m pytest tests/test_ocr_lost_evidence.py -q

What is tested: the approved result's kept folder and session removed by hand, its row kept (55a2), in every place that shows the requirement, at
"Mark as Shipped" under the lock and while it waits for the lock, and at the next Finish, which ends the approval and keeps it in the history; an
approval that an earlier version settled without a comparison (`covers` with its note); a later session that only approves the AI's reading or adds
a note (stays), one that leaves a reading out (open), a review started again from before the approved result, a reading changed and changed back, an
approval given in the same second as a result, before the first result, between a Finish and its apply; session records of older formats and one
that names another PDF; corrections after the approval; a session record cut off: the approved one, the current one, an earlier one, a newer one,
in every place, the cache of a running process both ways, the home list, Review Again, Apply, Discard, the next number and writing over it.
"""
import json, os, shutil, sys, threading, time
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from scanbook import Book, G, O, core, quiet, sha  # noqa: E402
from test_ocr_choices import GOOD, copy, correct, made, review  # noqa: E402,F401
from test_ocr_older_approvals import UNSURE, WORDS, folders, older, older_run, results, rewrite, shown  # noqa: E402,F401
from lib import release as REL, runlock  # noqa: E402
from review import manual as M, ocrcover as C, sessions as S  # noqa: E402
from webapp import home, manualpage as MP, runs as RN  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (a fixture)

CHANGED, MAYBE = 'text that changed after this approval: PDF 1', 'may hold text that changed after this approval'
day = lambda n: f'2026-12-{10 + n:02d}T10:00:00'

def gone(b, n, order=False):
    """55a2's state: result n's kept folder and its session's record removed by hand; the record's list of sessions keeps its row, and the session's
    reviewed order stays unless `order`."""
    d = folders(b)[n - 1]; sid = os.path.basename(d); shutil.rmtree(d); f = os.path.join(b.R, 'reviews', 'sessions', f'{sid}.json'); os.remove(f)
    if order: os.remove(f.replace('.json', '.workorder.json'))
    return sid

def cut(p):
    with open(p, encoding='utf-8') as h: raw = h.read()
    with open(p, 'w', encoding='utf-8') as h: h.write(raw[:len(raw) // 2])
def ses(b, sid): return os.path.join(b.R, 'reviews', 'sessions', f'{sid}.json')

def evaluated(b):
    """The evaluation recorded for the current PDF (a test action), so that OCR Text Approval decides whether it can ship."""
    s = b.rec['document']['output_sha256']; c = lambda k: [{'id': 1, 'recorded': '2026-12-19T10:00:00', 'by': 'Kim', 'pdf': {'sha256': s, 'which': 'current'},
                                                                'items': {x['key']: {'result': 'pass'} for x in REL.CHECKLIST[k]}}]
    os.makedirs(os.path.join(b.R, 'release'), exist_ok=True); core.save(os.path.join(b.R, 'release', 'checks.json'), {'schema': REL.SCHEMA, 'pac': c('pac'), 'screen_reader': c('screen_reader')})
    return b

def ship(b, **k):
    try: return M.ship(b.R, 'Kim', say=quiet, batch=False, **k)['n']
    except S.Refused as e: return str(e)

def item(b):
    return next(i['id'] for i in core.load(os.path.join(b.desk, 'review_items.json'))['items'] if i['key'] == 'ocr_words')

@pytest.fixture(scope='module')
def later_runs(tmp_path_factory):
    """Runs of one invented book (the AI reads "viida" as "vida"), approved after the first result, then reviewed again: only approving the AI's reading
    with a note, leaving it out, changing it and back, and changing it, approving that, then starting again from the first session."""
    T = tmp_path_factory.mktemp('later'); out = {}
    w = Book(T / 'w', [WORDS, GOOD], {}, lang='eng', wo={'page_readings': [], 'ocr_words': [{'id': 1, 'text': 'viida', 'reads': 'vida'}]}); w.first(); v = w.verdict()
    def to(x, **d): x.choose({item(x): d})
    a = copy(w, T / 'approve'); a.again(before=lambda x: to(x, status='approved', note='checked against the scan')); assert 'vida' in a.spoken(1); out['approve'] = (a, v, 1)
    r = copy(w, T / 'reject'); r.again(before=lambda x: to(x, status='rejected')); assert 'viida' in r.spoken(1); out['reject'] = (r, v, 1)
    k = copy(w, T / 'back'); k.again(before=lambda x: to(x, status='changed', value='vīda')); k.again(before=lambda x: to(x, status='changed', value='vida'))
    assert 'vida' in k.spoken(1) and len(folders(k)) == 2; out['back'] = (k, v, 1)
    s = copy(w, T / 'restart'); s.again(before=lambda x: to(x, status='changed', value='vīda')); s.again(src='001'); assert 'vida' in s.spoken(1) and S.session(s.R, '003')['from'] == '001'
    out['restart'] = (s, v, 2)                                                  # approved after result 2 ('vīda'); result 3 starts again from session 1
    t = copy(w, T / 'twice'); t.again(before=lambda x: to(x, status='changed', value='vīda')); t.again(); assert 'vīda' in t.spoken(1) and len(folders(t)) == 2; out['twice'] = (t, v, 1)
    p = Book(T / 'p', [WORDS, GOOD], {2: '대한민국의 首都 서울에는\n날 公園으로 갔다\n漢字는 오랫동안 公式 文書에'}, lang='kor+eng'); p.first(); vp = p.verdict()
    p.again(before=lambda x: x.choose({x.card('首都'): {'status': 'changed', 'value': '대한민국의 首部 서울에는\n날 公園으로 갔다\n漢字는 오랫동안 公式 文書에'}})); out['reading'] = (p, vp, 1)
    m = copy(w, T / 'same3'); m.again(); m.again(); assert 'vida' in m.spoken(1) and len(folders(m)) == 2; out['same3'] = (m, v, 1)   # three results, one reading
    return out

@pytest.fixture
def later_run(later_runs, tmp_path):
    def get(name): b, v, given = later_runs[name]; return older(copy(b, tmp_path / name), v, given), given
    return get

# ------------------------------------------------------------------ 55a2: the approved result's folder and session gone, its row kept (56b F1)
@pytest.mark.parametrize('name, given', [('word', 1), ('middle', 2), ('word-same', 1)])
@pytest.mark.parametrize('order', [False, True])
def test_text_changed_after_a_lost_approved_result_is_open_and_never_ships(older_run, capsys, name, given, order):
    """The session after the approved result started from its readings: another reading in the current result is a change (word: 'vida' then 'vīda';
    middle: 'vīda' approved, now 'vida'). The same reading keeps the approval, with its note."""
    b = older_run(name, given=given); gone(b, given, order); ok, text = shown(b, capsys); pdf = sha(b.pdf_out)
    if name == 'word-same': assert ok and UNSURE in text and ship(evaluated(b)) == 1; return
    assert not ok and text.startswith('Not Reviewed (approved by Kim') and CHANGED in text and MAYBE not in text
    assert MP.ship_gate(b.R, b.rec)['ok'] is False and 'OCR Text Approval' in ship(evaluated(b)) and not os.path.exists(os.path.join(b.R, 'release', 'shipped.json'))
    rewrite(b); assert shown(b, capsys) == (ok, text) and 'ocr_text_since' not in json.dumps([b.intake, b.rec])
    was = review(b)['ocr_text_approved']; b.again(); rv = review(b); s = b.status()                          # the next Finish ends it, and keeps it
    assert rv['ocr_text_approved'] is None and rv['history'][-1] == was and rv['ocr_text_reset']['why'] == 'changed' and rv['ocr_text_reset']['pages'] == [1]
    assert s['ship'] is False and 'differs from the approved text' in s['text'] and sha(b.pdf_out) == pdf
    b.verdict(who='Lee'); assert ship(evaluated(b)) == 1                                                        # a new verdict counts

@pytest.mark.parametrize('name', ['word', 'word-same'])
def test_an_approval_settled_without_a_comparison_is_looked_at_again(older_run, capsys, name):
    """What 14e37d6's next Finish left: `covers` of the PDF it was settled on, with the note that nothing was compared. That `covers` proves nothing."""
    b = older_run(name); d, f = folders(b)[0], ses(b, '001'); os.rename(d, b.R + '-kept'); os.rename(f, b.R + '-kept.json'); it, r = b.intake, b.rec
    for x in (it, r['intake']):
        x['review']['ocr_text_approved'].update(covers={'input': sha(b.pdf), 'result': sha(b.pdf_out), 'code': C.code_sha(), 'readings': {}, 'corrections': {},
                                                        'words': {'viida': C.text_sha('vīda' if name == 'word' else 'vida')}}, covers_note='2026-12-19T09:00:00')
    core.save(b.ij, it); core.save(os.path.join(b.R, 'record.json'), r); ok, text = shown(b, capsys); seen = [ok]
    os.rename(b.R + '-kept', d); os.rename(b.R + '-kept.json', f); seen.append(shown(b, capsys)[0])      # put back, then gone again: the same process
    os.rename(d, b.R + '-kept'); os.rename(f, b.R + '-kept.json'); seen.append(shown(b, capsys)[0])
    if name == 'word-same': assert seen == [True, True, True] and UNSURE in text and ship(evaluated(b)) == 1; return
    assert seen == [False, False, False] and CHANGED in text and 'OCR Text Approval' in ship(evaluated(b))
    was = review(b)['ocr_text_approved']; b.again(); rv = review(b)
    assert rv['ocr_text_approved'] is None and rv['history'][-1] == was and was['covers_note'] and b.status()['ship'] is False

@pytest.mark.parametrize('restored', [True, False])
def test_the_reason_an_approval_with_the_note_ends(older_run, capsys, restored):
    """60b G2: with the approved result's files put back, the next Finish compares them, and the approval ends as text that differs, not as text that
    could not be compared. Still lost, the sessions show the change: the same reason."""
    b = older_run('word'); d, f = folders(b)[0], ses(b, '001'); os.rename(d, b.R + '-kept'); os.rename(f, b.R + '-kept.json'); it, r = b.intake, b.rec
    for x in (it, r['intake']): x['review']['ocr_text_approved'].update(covers={'input': sha(b.pdf), 'result': sha(b.pdf_out), 'code': C.code_sha(), 'readings': {}, 'corrections': {},
                                                                                'words': {'viida': C.text_sha('vīda')}}, covers_note='2026-12-19T09:00:00')
    core.save(b.ij, it); core.save(os.path.join(b.R, 'record.json'), r)
    if restored: os.rename(b.R + '-kept', d); os.rename(b.R + '-kept.json', f)
    b.again(); rv = review(b); assert rv['ocr_text_reset']['why'] == 'changed' and rv['ocr_text_reset']['pages'] == [1] and 'differs from the approved text' in b.status()['text']

def test_the_race_for_the_lock_ships_nothing_unapproved(older_run, capsys):
    """Mark as Shipped waits for the lock while a lost-state book with changed text is put in place: refused, nothing written."""
    b = evaluated(older_run('word-same')); x = evaluated(older_run('word')); gone(x, 1); assert MP.ship_gate(b.R, b.rec)['ok'] is True; got = []
    with runlock.record_lock(b.R, 5):
        t = threading.Thread(target=lambda: got.append(ship(b, wait=30))); t.start(); time.sleep(1); assert t.is_alive()
        for n in ('record.json', b.out, os.path.join('_intake', 'intake.json'), os.path.join('release', 'checks.json'), os.path.join('reviews', 'sessions', '002.json')): shutil.copy2(os.path.join(x.R, n), os.path.join(b.R, n))
        shutil.rmtree(folders(b)[0]); os.remove(ses(b, '001'))
    t.join(); assert 'OCR Text Approval' in got[0] and not os.path.exists(os.path.join(b.R, 'release', 'shipped.json'))

# ------------------------------------------------------------------ what the later reviews show (56b section 7, 57e, 57f)
@pytest.mark.parametrize('name, ok', [('approve', True), ('reject', False)])
def test_a_later_session_that_only_approves_keeps_the_approval(later_run, capsys, name, ok):
    """Approving the AI's reading as it stands, with a note, attaches the same reading; leaving it out attaches none."""
    b, given = later_run(name); gone(b, given); got, text = shown(b, capsys); assert got is ok and (UNSURE in text if ok else CHANGED in text)

def test_a_changed_page_reading_whose_approved_result_is_gone_is_open(later_run, capsys):
    b, given = later_run('reading'); gone(b, given); ok, text = shown(b, capsys); assert not ok and 'text that changed after this approval: PDF 2' in text

def test_a_later_result_cleaned_up_by_clean_up_space_still_counts(later_run, capsys):
    """'vida' approved on result 1, 'vīda' in result 2, 'vida' again in 3. "Clean Up Space" takes result 2's PDF and keeps its record: what it was made
    to hold still shows the change in between."""
    from review import prune
    b, given = later_run('back'); d = folders(b)[1]; vs = core.load(os.path.join(d, 'record.json'))['document']['output_sha256']
    assert [x['id'] for x in prune.remove(b.R, [{'id': '002', 'sha256': vs}], 'Kim', say=quiet)] == ['002'] and not os.path.exists(os.path.join(d, b.out))
    gone(b, given); ok, text = shown(b, capsys); assert not ok and CHANGED in text

@pytest.mark.parametrize('name, removal, ok, says', [('twice', True, False, CHANGED), ('twice', False, False, MAYBE), ('back', True, True, UNSURE)])
def test_a_later_result_with_nothing_left_but_its_session(later_run, capsys, name, removal, ok, says):
    """Result 2's PDF, record and reviewed order removed, its session kept. Where `release/removed.json` names the PDF its session says it made, the session
    is bound to that result, and the readings it started from are the approved ones: a change is shown as one ('twice': 'vīda' since). Without it, only a
    possible change. A reading changed and changed back ('back') is no change by the sessions alone: the approval stays with its note."""
    b, given = later_run(name); d = folders(b)[1]; r2 = core.load(os.path.join(d, 'record.json')); shutil.rmtree(d); os.remove(ses(b, '002').replace('.json', '.workorder.json'))
    if removal: os.makedirs(os.path.join(b.R, 'release'), exist_ok=True); core.save(os.path.join(b.R, 'release', 'removed.json'), [{'version': '002', 'sha256': r2['document']['output_sha256'], 'bytes': 1, 'by': 'Kim', 'removed': day(3)}])
    gone(b, given); got, text = shown(b, capsys); assert got is ok and says in text

def test_a_review_started_again_from_before_the_approved_result_is_open(later_run, capsys):
    """Approved on result 2 ('vīda'); result 3 started again from session 1 ('vida') and changed nothing in its own session."""
    b, given = later_run('restart'); assert shown(b, capsys)[0] is False                                          # result 2 is there: compared
    gone(b, given); ok, text = shown(b, capsys); assert not ok and MAYBE in text and 'started again from before' in text and 'OCR Text Approval' in ship(evaluated(b))
    b.again(); rv = review(b); assert rv['ocr_text_approved'] is None and rv['ocr_text_reset']['why'] == 'unknown'

def test_a_reading_changed_and_changed_back_stays_open(later_run, capsys):
    """'vida', then 'vīda', then 'vida' again, approved on the first: result 2's PDF shows the change in between, so a new verdict is asked for. One
    verdict too many: the sessions alone would show the same reading, which is no change, but a kept PDF that differs is taken first."""
    b, given = later_run('back'); gone(b, given); ok, text = shown(b, capsys); assert not ok and CHANGED in text

def test_a_result_made_in_the_same_second_as_the_approval_may_come_after_it(older_run, capsys):
    b = older_run('word', recorded=day(2)); ok, text = shown(b, capsys); assert not ok and MAYBE in text                 # 'vīda' made then: maybe after it
    assert shown(older_run('word-same', recorded=day(2)), capsys)[0] is True                                       # the same text either way

@pytest.mark.parametrize('name, ok', [('word', False), ('word-same', True)])
def test_an_approval_given_before_the_first_result(older_run, capsys, name, ok):
    b = older_run(name, given=0); gone(b, 1); assert shown(b, capsys)[0] is ok

def test_a_finish_before_the_approval_applied_after_it_is_later(older_run, capsys):
    """Session 2 was finished before the approval and applied after it: what it attached came after the approval."""
    b = older_run('word'); s = core.load(ses(b, '002')); s['finished'] = s['started'] = day(1).replace('T10', 'T11'); core.save(ses(b, '002'), s)
    assert shown(b, capsys)[0] is False; gone(b, 1); ok, text = shown(b, capsys); assert not ok and CHANGED in text

@pytest.mark.parametrize('drop, says', [(('start',), CHANGED), (('start', 'since_start'), MAYBE)])
def test_older_session_records(older_run, capsys, drop, says):
    """Without `start`, what since_start says was changed is put back; without either, a reading chosen in that session is a possible change."""
    for name in ('word', 'word-same'):
        b = older_run(name); gone(b, 1); s = core.load(ses(b, '002'))
        for k in drop: s.pop(k, None)
        core.save(ses(b, '002'), s); ok, text = shown(b, capsys)
        assert (ok, UNSURE in text) == (True, True) if name == 'word-same' else (not ok and says in text)

def test_a_session_record_that_names_another_pdf_proves_nothing(older_run, capsys):
    b = older_run('word-same'); gone(b, 1); s = core.load(ses(b, '002')); s['version']['pdf_sha256'] = '0' * 64; core.save(ses(b, '002'), s)
    ok, text = shown(b, capsys); assert not ok and MAYBE in text

def test_a_correction_after_the_approval_ends_it_with_the_result_gone(older_run, capsys):
    """#215 ends the approval when a correction is saved or removed, whatever is left of the approved result."""
    b = older_run('word-same'); gone(b, 1); correct(b, 1, 'harbor', 'harbour'); rv = review(b); assert rv['ocr_text_approved'] is None and rv['ocr_text_reset']['action'] == 'saved'
    c = O.corrections(b.intake)[0]; O.record_correction(b.R, {'remove': True, 'page': 1, 'mark': O.correction_mark(c), 'reviewer': 'Lee'}, None, via='page')
    assert review(b)['ocr_text_approved'] is None and shown(b, capsys)[0] is False

# ------------------------------------------------------------------ a surviving link that can't be trusted, a result whose session is gone (60b G1, round 13)
RECORDS = "the records of the later reviews of this book are incomplete or don't agree"
LINKS = ['from-ai', 'from-earlier', 'from-self', 'from-forward', 'from-missing', 'id-only']

def link(b, sid, how):
    """60b section 2's changes to a later session's record, its result's row kept as it was."""
    p = ses(b, sid); s = core.load(p); row = next(w for w in b.rec['review']['sessions'] if w['id'] == sid)
    if how == 'from-ai': s['from'] = 'ai'
    if how == 'from-earlier': s['from'] = 'ai' if row['from'] == '001' else '001'
    if how == 'from-self': s['from'] = sid
    if how == 'from-forward': s['from'] = '009'
    if how == 'from-missing': s.pop('from')
    if how == 'id-only': s = {'id': sid}
    core.save(p, s)

@pytest.mark.parametrize('how', LINKS)
@pytest.mark.parametrize('name, given', [('word', 1), ('middle', 2), ('word-same', 1)])
def test_a_link_that_cant_be_trusted_proves_nothing(older_run, capsys, name, given, how):
    """The later result's session disagrees with its row about where it started, has no such link, or points at itself or ahead: every OCR page is open,
    as a possible change, never a known one. word-same opens too, one verdict too many: nothing that can be trusted shows its readings."""
    b = older_run(name, given=given); gone(b, given); cur = S.current_id(b.rec); link(b, cur, how); ok, text = shown(b, capsys)
    assert not ok and MAYBE in text and RECORDS in text and 'holds text that changed' not in text
    assert 'OCR Text Approval' in ship(evaluated(b)) and not os.path.exists(os.path.join(b.R, 'release', 'shipped.json'))
    if how in ('from-ai', 'id-only'):                                        # the next Finish ends it into the history, or refuses to start
        was = review(b)['ocr_text_approved']
        if how == 'id-only':
            with pytest.raises(S.Refused, match='missing or incomplete'): b.again()
            assert review(b)['ocr_text_approved'] == was; return
        b.again(); rv = review(b); assert rv['ocr_text_approved'] is None and rv['history'][-1] == was and rv['ocr_text_reset']['why'] == 'unknown'

def test_a_link_that_cant_be_trusted_in_a_running_process_and_the_race(older_run, results, tmp_path, capsys):
    b = older_run('word'); gone(b, 1); p = ses(b, '002'); raw = open(p, 'rb').read(); seen = []
    for step in ('true', 'from-ai', 'back', 'from-ai'):
        if step == 'from-ai': link(b, '002', 'from-ai')
        if step == 'back': open(p, 'wb').write(raw)
        seen.append(shown(b, capsys)[0])
    assert seen == [False, False, False, False]
    g = evaluated(older_run('word-same')); x = older(copy(results['word'][0], tmp_path / 'word2'), results['word'][1], 1); gone(x, 1); link(x, '002', 'from-ai'); got = []
    with runlock.record_lock(g.R, 5):
        t = threading.Thread(target=lambda: got.append(ship(g, wait=30))); t.start(); time.sleep(1); assert t.is_alive()
        for n in ('record.json', g.out, os.path.join('_intake', 'intake.json'), os.path.join('reviews', 'sessions', '002.json')): shutil.copy2(os.path.join(x.R, n), os.path.join(g.R, n))
        shutil.rmtree(folders(g)[0]); os.remove(ses(g, '001'))
    t.join(); assert 'OCR Text Approval' in got[0] and not os.path.exists(os.path.join(g.R, 'release', 'shipped.json'))

def test_links_that_can_be_trusted_stay_as_they_were(older_run, results, tmp_path, capsys):
    """A consistent restart (file and row say the same) is a restart; a row without a link leaves the file's, which shows the change."""
    b = older_run('word'); gone(b, 1); link(b, '002', 'from-ai'); r = b.rec; next(w for w in r['review']['sessions'] if w['id'] == '002')['from'] = 'ai'
    core.save(os.path.join(b.R, 'record.json'), r); ok, text = shown(b, capsys); assert not ok and 'started again from before' in text
    b = older(copy(results['word'][0], tmp_path / 'word2'), results['word'][1], 1); gone(b, 1); r = b.rec
    next(w for w in r['review']['sessions'] if w['id'] == '002').pop('from'); core.save(os.path.join(b.R, 'record.json'), r)
    ok, text = shown(b, capsys); assert not ok and CHANGED in text

@pytest.mark.parametrize('name, given, sid', [('word', 1, '002'), ('middle', 2, '003'), ('word-same', 1, '002')])
def test_a_result_whose_session_is_gone_keeps_the_approval_open(older_run, capsys, name, given, sid):
    """The approved result can't be compared, and the result after it lost its session's record (its row is kept): what it attached can't be shown to be
    what was approved. Open as a possible change; word-same too, since nothing proves its readings. Review Again from the current result is refused
    (no older session is taken for it), from an earlier session it works, and that Finish ends the approval into the history."""
    b = older_run(name, given=given); gone(b, given); os.remove(ses(b, sid)); ok, text = shown(b, capsys)
    assert not ok and MAYBE in text and RECORDS in text and 'OCR Text Approval' in ship(evaluated(b))
    with pytest.raises(S.Refused, match='missing or incomplete'): b.again()
    was = review(b)['ocr_text_approved']; b.again(src='001'); rv = review(b)
    assert rv['ocr_text_approved'] is None and rv['history'][-1] == was and S.current_id(b.rec) == f'{int(sid) + 1:03d}'      # never the lost number

def test_a_changed_page_reading_whose_session_is_gone(later_run, capsys):
    b, given = later_run('reading'); gone(b, given); os.remove(ses(b, '002')); ok, text = shown(b, capsys); assert not ok and MAYBE in text and 'PDF 2' in text

@pytest.mark.parametrize('both', [False, True])
def test_the_same_reading_with_and_without_direct_evidence(later_run, capsys, both):
    """Three results, one reading, approved on the first. The last result's session gone: the second still shows the readings the approval was given
    for, and they are the last result's, so the approval keeps its note. With the second's session gone too, nothing proves them: open."""
    b, given = later_run('same3'); gone(b, given); os.remove(ses(b, '003'))
    if both: os.remove(ses(b, '002'))
    ok, text = shown(b, capsys); assert (ok, text.startswith('Approved (Kim') and UNSURE in text, MAYBE in text) == ((False, False, True) if both else (True, True, False))

def test_a_true_absence_keeps_the_note(older_run, capsys):
    """Only the approved result is gone (its folder, session, order and row): every later link is there and shows no change. The note stays."""
    b = older_run('word-same'); gone(b, 1, order=True); r = b.rec; r['review']['sessions'] = [w for w in r['review']['sessions'] if w['id'] != '001']
    core.save(os.path.join(b.R, 'record.json'), r); ok, text = shown(b, capsys); assert ok and UNSURE in text and ship(evaluated(b)) == 1

# ------------------------------------------------------------------ a known field of another type (60b section 2, Low)
@pytest.mark.parametrize('field, value', [('version', 'x'), ('decisions', []), ('start', []), ('since_start', 'x'), ('from', 1), ('decisions', {'ocr_words:1': 'x'})])
def test_a_field_of_another_type_is_a_damaged_record(older_run, capsys, field, value):
    """Counted as damaged: the next Finish refuses before anything is written, the number stays taken, and nothing is written over."""
    b = older_run('word'); s = core.load(ses(b, '002')); s[field] = value; core.save(ses(b, '002'), s); raw = open(ses(b, '002'), 'rb').read()
    files = lambda: {os.path.relpath(os.path.join(d, n), b.R): sha(os.path.join(d, n)) for d, _, ns in os.walk(b.R) for n in ns}
    was = files(); assert S.read_all(b.R)[1] == ['002'] and shown(b, capsys)[0] is False
    with pytest.raises(S.Damaged): b.again()
    assert files() == was and open(ses(b, '002'), 'rb').read() == raw and S.next_id(b.R) == '003'

def test_an_older_record_without_optional_fields_is_readable(older_run):
    b = older_run('word'); s = core.load(ses(b, '001')); core.save(ses(b, '001'), {k: s[k] for k in ('id', 'from', 'status', 'decisions')}); assert S.read_all(b.R)[1] == []

def test_a_lost_sessions_number_is_never_given_again(older_run):
    """Its row, its reviewed order or its kept version still name it."""
    b = older_run('middle', given=2)
    for gone_ in ('002.json', '003.json'): os.remove(os.path.join(b.R, 'reviews', 'sessions', gone_))
    assert S.next_id(b.R) == '004'
    for n in os.listdir(os.path.join(b.R, 'reviews', 'sessions')): os.remove(os.path.join(b.R, 'reviews', 'sessions', n))
    assert S.next_id(b.R) == '004'                                          # the kept versions and the record's rows

# ------------------------------------------------------------------ a session record that can't be read (56b F2)
@pytest.mark.parametrize('which, ok', [('held, its folder gone', False), ('current, the held result gone', False), ('held, its folder kept', True), ('current, the held result kept', True)])
@pytest.mark.parametrize('name', ['word', 'word-same'])
def test_a_damaged_session_record_is_never_read_as_missing(older_run, capsys, which, ok, name):
    """Where the approved result can't be compared, a damaged record from it on keeps the requirement open, saying why. Where it can, the comparison
    decides (word: changed, open; word-same: approved, ships). Every place loads; nothing is rewritten."""
    b = older_run(name); cur = which.startswith('current'); p = ses(b, '002' if cur else '001')
    if 'gone' in which:
        shutil.rmtree(folders(b)[0])
        if cur: os.remove(ses(b, '001'))
    cut(p); raw = open(p, 'rb').read(); got, text = shown(b, capsys); ok = ok and name == 'word-same'
    assert got is ok and (("can't be read" in text and MAYBE in text) if 'gone' in which else True)
    assert (ship(evaluated(b)) == 1) is ok and open(p, 'rb').read() == raw
    if not ok and name == 'word': b.verdict(who='Lee'); assert ship(evaluated(b)) == 1 and open(p, 'rb').read() == raw     # a new verdict counts, the record stays as it is

def test_a_damaged_session_and_a_running_process_both_ways(older_run, capsys):
    """A cached answer never outlives the file it rests on: cut, put back, cut again."""
    b = older_run('word-same'); gone(b, 1); p = ses(b, '002'); raw = open(p, 'rb').read(); seen = []
    for step in ('as is', 'cut', 'back', 'cut'):
        if step == 'cut': cut(p)
        if step == 'back': open(p, 'wb').write(raw)
        seen.append(shown(b, capsys)[0])
    assert seen == [True, False, True, False]
    d = os.path.dirname(b.R); runs_ = os.path.join(os.path.dirname(d), 'home-runs'); os.makedirs(os.path.join(runs_, 'book')); shutil.copytree(b.R, os.path.join(runs_, 'book', 'run'))
    s = {'runs': runs_, 'jobs': os.path.join(os.path.dirname(d), 'home-jobs')}; os.makedirs(s['jobs']); q = os.path.join(runs_, 'book', 'run', 'reviews', 'sessions', '002.json')
    row = lambda: next(r for r in home.index(s)['runs'] if r['run'] == 'book/run')['status']
    a = row(); open(q, 'wb').write(raw); b_ = row(); cut(q); c = row(); assert (a, b_, c) == ('Not Ready', 'Pending Evaluation', 'Not Ready')

@pytest.mark.parametrize('status', ['finished', 'open'])
def test_a_damaged_newer_session_stops_shipping_and_every_change(older_run, capsys, status):
    """It may be the review that waits: nothing older is offered in its place, its number is never given again, and it is never written over."""
    b = older_run('word-same'); s = {**core.load(ses(b, '002')), 'id': '003', 'from': '002', 'status': status}; s.pop('version'); core.save(ses(b, '003'), s)
    cut(ses(b, '003')); raw = open(ses(b, '003'), 'rb').read(); rec = b.rec
    assert shown(b, capsys)[0] is True and evaluated(b) and S.newer(b.R, rec) == {'finished': None, 'open': None, 'damaged': {'id': '003'}} and RN.unapplied(b.R, rec) is None
    why = MP.ship_gate(b.R, rec)['why']; assert why.startswith("The record of Session 3 of this book can't be read") and ship(b) == why
    assert S.next_id(b.R) == '004' and 'Session 3' in RN.damaged_words(['003'])
    for f in (lambda: S.save_session(b.R, {'id': '003', 'status': 'open'}), lambda: S.open_session(b.R, rec, None, say=quiet), lambda: S.discard_open(b.R, say=quiet), lambda: b.again()):
        with pytest.raises(S.Damaged): f()
    assert open(ses(b, '003'), 'rb').read() == raw and sorted(os.listdir(os.path.dirname(ses(b, '003')))) == ['001.json', '001.workorder.json', '002.json', '002.workorder.json', '003.json']

def test_the_run_page_names_a_damaged_session(older_run, setup):
    """The run page loads, says which record can't be read, and lists the others."""
    b = older_run('word-same'); R = setup / 'runs' / 'book' / 'r1'; shutil.copytree(b.R, R); cut(str(R / 'reviews' / 'sessions' / '001.json'))
    st = RN.state(settings(setup), 'book/r1', str(R)); assert st['damaged']['ids'] == ['001'] and "Session 1 of this book can't be read" in st['damaged']['text']
    assert [r['id'] for r in st['sessions']] == ['002'] and st['unapplied'] is None and not (st['clear'] or {}).get('ok')

def test_an_earlier_damaged_session_leaves_a_proven_approval(older_run, capsys):
    """Session 1's record cut off, its result kept: the comparison with that result stands, and the book ships. Review Again is refused in plain words."""
    b = older_run('word-same'); cut(ses(b, '001')); assert shown(b, capsys) == (True, 'Approved (Kim on December 10, 2026)') and ship(evaluated(b)) == 1
    with pytest.raises(S.Damaged, match="Session 1 of this book can't be read"): S.open_session(b.R, b.rec, None, say=quiet)
