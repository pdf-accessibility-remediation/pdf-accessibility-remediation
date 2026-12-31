"""test_ocr_older_approvals.py: an approval of the OCR text recorded by an earlier version of the pipeline is read for what it was given for
(#227), the same wherever it is shown; an approved AI reading that no longer counts is chosen again; and a correction is removed only by a page
that showed it. Invented scanned books (tests/scanbook.py) through the real steps; no model, no OCR, no book content. The verdicts are test
actions on invented text, never an approval of a book.

    python -m pytest tests/test_ocr_older_approvals.py -q

What is tested: an older approval whose text is still the PDF's, or isn't (an AI reading, an ordinary OCR word), in every place that shows it,
after the report is written again and after the next Finish; one that can't be proved, before and after Finish; pages with no reading left,
a correction, or no OCR words; a run that starts with another run's approvals; removing a correction from the window that saved it, from an older
one, after the same text was saved again, and after a save that failed.
"""

import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from scanbook import PIPE, Book, G, O, core, quiet, sha  # noqa: E402,F401
from test_ocr_choices import (
    D1,
    D2,
    GOOD,
    NOISE,
    OTHER,
    READ,
    attached,
    change,
    cli,
    code,
    copy,
    correct,
    made,
    review,
    said,
    waiting,
)  # noqa: E402,F401
from test_ocr_missing import serve  # noqa: E402
from lib import runlock, todo  # noqa: E402
from review import manual, ocrcover as C, sessions as S  # noqa: E402
import manual_checks, report_html as H  # noqa: E402
from webapp import home, manualpage, runs  # noqa: E402

WORDS = [['The', 'harbor', 'viida'], ['was', 'quiet', 'today']]
NEW = {'covers', 'covers_note', 'replaced_since'}
UNSURE = 'could not be compared'
day = lambda n: f'2026-12-{10 + n:02d}T10:00:00'


def folders(b):
    """Every result of the run, oldest first."""
    V = os.path.join(b.R, 'reviews', 'versions')
    return [os.path.join(V, n) for n in sorted(os.listdir(V))] if os.path.isdir(V) else []


def older(b, v, given, **more):
    """The run as the released version leaves it: the verdict v, given after result number `given` (from 1; 0: before any), with nothing recorded about
    the text it was given for, no record of the wordings, and the line stored as "Approved". Everything else of Ready to Ship? is satisfied, so that the
    status shows this line alone."""
    all_ = folders(b) + [b.R]
    for n, d in enumerate(all_, 1):  # the record, its session and the record's list of sessions give the same times
        r = core.load(os.path.join(d, 'record.json'))
        r['written'] = day(n)
        f = os.path.join(b.R, 'reviews', 'sessions', f'{S.current_id(r)}.json')
        s = core.load(f)
        if s:
            s['applied'] = day(n)
            core.save(f, s)
        for x in (r.get('review') or {}).get('sessions') or []:
            x['applied'] = day(int(x['id'])) if x.get('applied') else None
        core.save(os.path.join(d, 'record.json'), r)
    a = {
        **{k: x for k, x in v.items() if k not in NEW},
        'date': '2026-12-10',
        'recorded': day(given).replace('T10', 'T12'),
        **more,
    }
    it, r = b.intake, b.rec
    f = os.path.join(b.R, 'reviews', 'basis.json')
    s = core.load(f)
    s['made'] = day(0)
    core.save(f, s)
    for x in (it, r['intake']):
        x['review'] = {'ocr_text_approved': json.loads(json.dumps(a))}
    r['language_status'] = {'state': 'none', 'candidates': 0}
    r['review']['workorder'].update(counts={'accepted_unreviewed': 0}, gaps=[], dropped_on_check=[])
    for s in r['glance']['ship']:
        if s['what'] != G.SHIP_EVAL:
            s['ok'] = True
        if s['what'] == G.SHIP_OCR:
            s['text'] = 'Approved (Kim on December 10, 2026)'
    for s in r['glance']['safety']:
        s['ok'] = True
        s.pop('state', None)
    for x in r['sections']:
        for i in x['items']:
            if i.get('key') == f'check:{G.OCR_ROW}':
                i['text'] = f'| {G.OCR_ROW} | OK | approved by Kim on December 10, 2026: compared |'
                i.pop('parts', None)
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), r)
    return b


def step(b):
    """The To-Do step of OCR Text Approval as the report works it out: (key, session, sentence), or None when the requirement is met."""
    s = next((x for x in todo.steps(H.glance_of(b.R), C.current(b.R, b.rec)) if x['name'] == 'OCR Text Approval'), None)
    return s and (s['key'], s['session'], todo.standalone(s))


def line(g):
    s = next(x for x in g['ship'] if x['what'] == G.SHIP_OCR)
    return s['ok'], s['text']


def shown(b, capsys):
    """The requirement in every place that shows it, which have to agree: the report, To-Do, the home page, the run page, the evaluation page, the review
    page and the terminal. Nothing is written by looking. Returns (met, its words)."""
    files = [b.ij, os.path.join(b.R, 'record.json'), os.path.join(b.R, 'review.md')]
    was = [sha(f) for f in files]
    ok, text = line(H.glance_of(b.R))
    r = b.rec
    out = os.path.join(b.R, 'look.html')
    H.review_html(b.R, out=out)
    html = open(out, encoding='utf-8').read()
    os.remove(out)
    assert line(manualpage.app_glance(b.R, r, r['glance'])) == (ok, text)
    assert next(x for x in runs.ready(b.R, r)['lines'] if x.startswith(G.SHIP_OCR)) == f'{G.SHIP_OCR}: {text}'
    assert home._status_of_record(b.R, r)[0] == ('Pending Evaluation' if ok else 'Not Ready')
    manual_checks.show(b.R)
    assert f'- OCR Text Approval: {text}' in capsys.readouterr().out
    s = O.section(b.R)
    assert bool(s['missing']) is (not ok and s['current'] is not None) and s['ship']['ocr'] == text
    st = runs.ocr_state(b.R, r)
    assert (st['missing'] or st['changed']) is (not ok and s['current'] is not None)
    assert ('data-step="ocr:' in html) is (not ok)
    if s['current']:  # "Approved" or "Not Reviewed", the same one in every place
        no = text.startswith('Not Reviewed (')
        assert (
            (no or text.startswith('Approved ('))
            and bool(s['not_covered']) is st['changed'] is no
            and (s['approval_note'] is not None) is (UNSURE in text and not no)
        )
    assert [sha(f) for f in files] == was
    return ok, text


def rewrite(b):
    """What every later record does to the report (an evaluation result, for one)."""
    with runlock.record_lock(b.R, 5):
        manual.write_run(b.R, b.rec, quiet)


@pytest.fixture(scope='module')
def results(made, tmp_path_factory):
    """Runs with more than one result: the approved readings kept, one of them changed and attached again, and an ordinary OCR word changed."""
    T = tmp_path_factory.mktemp('older')
    out = {}
    a = copy(made['attached'], T / 'same')
    v = review(made['attached'])['ocr_text_approved']
    a.again()
    out['same'] = (a, v)
    b = copy(made['attached'], T / 'changed')
    b.again(before=change('大火', D2))
    b.verdict(drafts=[1, 3])
    b.again()
    assert b.spoken(1) == said(D2)
    out['changed'] = (b, v)
    wo = {'page_readings': [], 'ocr_words': [{'id': 1, 'text': 'viida', 'reads': 'vida'}]}
    w = Book(T / 'words', [WORDS, GOOD], {}, lang='eng', wo=wo)
    w.first()
    v = w.verdict()
    same = copy(w, T / 'words-same')
    w.again(
        before=lambda x: x.choose(
            {
                next(
                    i['id']
                    for i in core.load(os.path.join(x.desk, 'review_items.json'))['items']
                    if i['key'] == 'ocr_words'
                ): {'status': 'changed', 'value': 'vīda'}
            }
        )
    )
    assert 'vīda' in w.spoken(1)
    same.again()
    assert 'vida' in same.spoken(1)
    out['word'], out['word-same'] = (w, v), (same, v)
    m = copy(w, T / 'middle')
    v = m.verdict()
    m.again(
        before=lambda x: x.choose(
            {
                next(
                    i['id']
                    for i in core.load(os.path.join(x.desk, 'review_items.json'))['items']
                    if i['key'] == 'ocr_words'
                ): {'status': 'changed', 'value': 'vida'}
            }
        )
    )
    assert 'vida' in m.spoken(1) and len(folders(m)) == 2
    out['middle'] = (m, v)  # the second of three results was approved, and the last one reads as the first
    return out


@pytest.fixture
def older_run(results, tmp_path):
    def get(name, given=1, **more):
        b, v = results[name]
        return older(copy(b, tmp_path / name), v, given, **more)

    return get


# ------------------------------------------------------------------ an older approval, read for what it was given for (F1, additions A to C)
@pytest.mark.parametrize('name', ['same', 'word-same'])
def test_an_older_approval_of_this_text_stays_everywhere(older_run, capsys, name):
    b = older_run(name)
    assert shown(b, capsys) == (True, 'Approved (Kim on December 10, 2026)') and step(b) is None
    for _ in range(2):
        rewrite(b)
        ok, text = shown(b, capsys)
        assert (
            ok
            and 'confirmed' not in text
            and '| OK | approved by Kim' in b.status()['row']
            and G.SINCE not in json.dumps(b.rec)
        )
    was = b.spoken(1)
    b.again()
    assert (
        b.spoken(1) == was
        and b.status()['ship'] is True
        and review(b)['ocr_text_approved']['reviewer'] == 'Kim'
        and 'covers_note' not in review(b)['ocr_text_approved']
    )


@pytest.mark.parametrize(
    'name, words, says',
    [
        ('changed', said(D2), 'this PDF holds an AI reading that no one has confirmed: PDF 1'),
        ('word', 'vīda', 'text that changed after this approval: PDF 1'),
    ],
)
def test_an_older_approval_of_other_text_is_open_everywhere(older_run, capsys, name, words, says):
    b = older_run(name)
    assert words in b.spoken(1)
    ok, text = shown(b, capsys)
    assert (
        not ok
        and says in text
        and text.startswith('Not Reviewed (approved by Kim on ')
        and 'PDF 2' not in text
        and 'PDF 3' not in text
    )
    assert step(b)[0] == 'ocr:review'
    rewrite(b)
    assert (
        shown(b, capsys) == (ok, text)
        and '**CHECK**' in b.status()['row']
        and step(b)[0] == 'ocr:review'
        and review(b)['ocr_text_approved']['reviewer'] == 'Kim'
    )
    c = copy(b, b.R + '-next')
    c.again()
    s = c.status()
    assert (
        s['approved'] is None
        and s['ship'] is False
        and 'PDF 1' in s['text']
        and s['text'].split(', but ')[0] == text.split(', but ')[0]
    )  # the next Finish says the same
    if name == 'changed':
        assert O.cjk_checked(b.R, b.intake) == [f'3:{code(OTHER)}'] and c.spoken(3) == said(
            OTHER
        )  # the other page's approval stays
    b.verdict(drafts=[1, 3] if name == 'changed' else [])
    assert shown(b, capsys)[0] is True and step(b) is None
    b.again()
    assert b.status()['ship'] is True and words in b.spoken(1)


@pytest.mark.parametrize('name, mark, other', [('word', '**CHECK**', 'OK'), ('same', 'OK', '**CHECK**')])
def test_a_report_made_before_its_sections_were_kept_is_corrected_in_its_own_text(older_run, name, mark, other):
    """review.md is then the only copy of the row: written again, it agrees with Ready to Ship? whatever it said before."""
    b = older_run(name)
    r = b.rec
    r.pop('sections_version')
    r.pop('sections')
    core.save(os.path.join(b.R, 'record.json'), r)
    md = os.path.join(b.R, 'review.md')
    row = f'| {G.OCR_ROW} |'
    old = open(md, encoding='utf-8').read().split('\n')
    assert sum(l.startswith(row) for l in old) == 1
    with open(md, 'w', encoding='utf-8') as f:
        f.write(
            '\n'.join(
                f'{row} {other} | approved by Kim on December 10, 2026: compared |' if l.startswith(row) else l
                for l in old
            )
        )
    rewrite(b)
    (now,) = [l for l in open(md, encoding='utf-8').read().split('\n') if l.startswith(row)]
    assert (
        now.startswith(f'{row} {mark} | {"not reviewed: " if name == "word" else ""}approved by Kim')
        and ('text that changed after this approval: PDF 1' in now) is (name == 'word')
        and line(b.rec['glance'])[0] is (name == 'same')
    )


def test_an_approval_newer_than_the_pdf_is_met_without_reading_it(older_run, capsys, monkeypatch):
    """The common older run: nothing was applied after the approval, so no PDF is opened or hashed for it, on the home page least of all."""
    b = older_run('word', given=2)
    monkeypatch.setattr(C, 'file_sha', lambda p: (_ for _ in ()).throw(AssertionError(p)))
    monkeypatch.setattr(C.ocrtext, 'Reader', lambda p: (_ for _ in ()).throw(AssertionError(p)))
    assert home._status_of_record(b.R, b.rec)[0] == 'Pending Evaluation' and shown(b, capsys)[0] is True


@pytest.mark.parametrize('name, ok', [('word', False), ('word-same', True), ('changed', False)])
@pytest.mark.parametrize('lost', ['pdf', 'sha'])
def test_without_the_earlier_pdf_the_records_tell_what_changed(older_run, capsys, name, ok, lost):
    """Nothing proves the text, but both results say what was attached: other text is never passed over, and the same text closes nothing."""
    b = older_run(name)
    d = folders(b)[0]
    if lost == 'pdf':
        os.remove(os.path.join(d, b.out))
    else:
        r = core.load(os.path.join(d, 'record.json'))
        r['document'].pop('output_sha256')
        core.save(os.path.join(d, 'record.json'), r)
    assert shown(b, capsys)[0] is ok
    b.again()
    assert b.status()['ship'] is ok


def test_an_approval_from_the_review_stop_is_held_against_the_first_result(older_run, capsys):
    """Given before any result: the first one's text is what it can have been given for, so a word changed in a later one is other text."""
    assert shown(older_run('word', given=0), capsys)[0] is False


def test_an_approval_from_the_review_stop_of_the_same_text(older_run, capsys):
    assert shown(older_run('word-same', given=0), capsys)[0] is True


def test_a_previous_result_is_read_for_its_own_text(older_run):
    """The page of the result the approval was given for doesn't take the later one's text for its own."""
    b = older_run('word')
    d = folders(b)[0]
    r = core.load(os.path.join(d, 'record.json'))
    r['intake'] = b.rec['intake']
    core.save(os.path.join(d, 'record.json'), r)
    assert 'changed after' not in line(H.glance_of(d))[1]


# ------------------------------------------------------------------ an approval of a reading that can't be proved (F2)
def unproven(b, v):
    """Given for page numbers alone, and the PDF it was given for can't be shown to be that one."""
    older(b, v, 1)
    r = b.rec
    r['document'].pop('output_sha256')
    core.save(os.path.join(b.R, 'record.json'), r)
    f = os.path.join(b.R, 'reviews', 'sessions', f'{S.current_id(r)}.json')
    s = core.load(f)
    s['version'].pop('pdf_sha256', None)
    core.save(f, s)
    return b


@pytest.fixture
def lost(waiting):
    b = waiting
    return unproven(b, b.verdict(drafts=[1, 3]))


def asks(b, *pages):
    """The requirement is open, the pages are named, and the step is a choice, never another Finish."""
    ok, text = line(H.glance_of(b.R))
    assert (
        ok is False
        and 'finish a review' not in text
        and step(b)[0] == 'ocr:review'
        and all(f'PDF {p}' in text for p in pages)
    )
    return text


def test_an_unproven_choice_is_asked_for_again_before_finish(lost, capsys):
    b = lost
    assert O.cjk_checked(b.R, b.intake) == []
    t = asks(b, 1, 3)
    assert 'choose "Use this reading" or "Leave it out"' in t and shown(b, capsys)[0] is False
    was = review(b)
    with pytest.raises(ValueError, match='PDF 1 and 3') as e:
        b.verdict()
    assert 'Use this reading' in e.value.page and 'Leave it out' in e.value.page and review(b) == was
    with pytest.raises(ValueError, match='PDF 3'):
        b.verdict(drafts=[1])
    b.verdict(drafts=[1, b.pick(3, 'leave')])
    assert step(b)[0] == 'ocr:finish' and 'PDF 3' not in step(b)[2]
    b.again()
    assert b.status()['ship'] is True and b.spoken(1) == said(D1) and 'Kaldrin' in b.spoken(3)


def test_an_unproven_choice_is_asked_for_again_after_finish(lost):
    b = lost
    b.again()
    s = b.status()
    assert (
        s['approved'] is None
        and s['ship'] is False
        and 'PDF 1, PDF 3' in s['text']
        and 'could not be compared' not in s['text']
        and 'Kaldrin' in b.spoken(1)
    )
    assert asks(b, 1, 3) and O.section(b.R)['approval_ended']['pages'] == [1, 3]
    with pytest.raises(ValueError, match='PDF 1 and 3'):
        b.verdict()
    b.verdict(drafts=[1, 3])
    b.again()
    assert b.status()['ship'] is True and b.spoken(1) == said(D1) and b.spoken(3) == said(OTHER)


def test_the_choices_are_taken_back_one_by_one(lost):
    b = lost
    b.verdict(drafts=[b.pick(1, 'leave'), b.pick(3, 'leave')])
    assert b.status()['ship'] is True
    b.again()
    assert b.status()['ship'] is True and 'Kaldrin' in b.spoken(1)
    b.verdict()


def test_any_other_verdict_needs_no_choice(lost):
    lost.verdict('not approved')
    assert 'AI reading' not in lost.status()['text']
    lost.verdict()
    assert lost.status()['ship'] is True


def test_a_correction_settles_its_own_page_and_leaves_the_question_on_the_other(lost):
    b = lost
    correct(b, 1, 'Kaldrin', 'Kaldrim')
    with pytest.raises(ValueError, match='PDF 3') as e:
        b.verdict()
    assert 'PDF 1' not in e.value.page
    b.verdict(drafts=[3])
    b.again()
    assert b.status()['ship'] is True and 'Kaldrim' in b.spoken(1) and b.spoken(3) == said(OTHER)


def test_the_command_line_asks_for_the_same_choice(lost):
    b = lost
    ok = ('--verdict', 'approved', '--reviewer', 'Kim', '--reason', 'compared', '--reads', 'Korean')
    r = cli(b, '--list-readings')
    assert r.stdout.count('has to be chosen again') == 2
    r = cli(b, *ok)
    assert r.returncode and 'PDF 1 and 3' in r.stderr and '--leave-out' in r.stderr and 'Traceback' not in r.stderr
    r = cli(b, *ok, '--cjk-drafts', f'1:{code(D1)[:12]}', '--leave-out', '3')
    assert r.returncode == 0 and 'not complete yet: an approved AI reading is not in this PDF yet: PDF 1' in r.stdout
    b.again()
    assert b.status()['ship'] is True


def test_a_result_that_already_dropped_the_choice_is_open_again(waiting, capsys):
    """The version before this one wrote "nothing chosen" for what it couldn't prove, and kept the approval."""
    b = waiting
    b.verdict(drafts=[1, 3])
    it, r = b.intake, b.rec
    for x in (it, r['intake']):
        x['review'][G.READ_OK] = {}
        x['review']['ocr_text_approved']['covers'].pop('drafts')
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), r)
    asks(b, 1, 3)
    rewrite(b)
    asks(b, 1, 3)


# ------------------------------------------------------------------ pages that leave nothing to choose
def test_a_named_page_without_a_reading_is_closed_by_a_new_verdict(tmp_path):
    b = Book(tmp_path, [NOISE, GOOD], {2: READ})
    b.first()
    v = b.verdict()
    unproven(b, {**v, 'cjk_drafts': [1]})
    t = asks(b, 1)
    assert 'Use this reading' not in t and 'record a new verdict' in t
    b.again()
    assert b.status()['ship'] is False
    b.verdict()
    assert b.status()['ship'] is True
    b.again()
    assert b.status()['ship'] is True


def test_a_named_page_without_ocr_words_is_closed_by_leaving_the_reading_out(tmp_path):
    b = Book(tmp_path, [[], GOOD], {1: D1, 2: READ})
    b.first()
    v = b.verdict()
    unproven(b, {**v, 'cjk_drafts': [1]})
    t = asks(b, 1)
    assert 'Use this reading' not in t and '"Leave it out"' in t
    with pytest.raises(ValueError, match='Leave it out|--leave-out') as e:
        b.verdict()
    assert 'Use this reading' not in e.value.page
    b.again()
    asks(b, 1)
    b.verdict(drafts=[b.pick(1, 'leave')])
    assert b.status()['ship'] is True
    b.again()
    assert b.status()['ship'] is True


# ------------------------------------------------------------------ approvals that came with another run (F3)
@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize(
    'what, rd', [('another wording', {1: D2, 2: READ, 3: OTHER}), ('no reading', {2: READ, 3: OTHER})]
)
def test_the_first_apply_ends_an_approval_whose_wording_is_gone(attached, tmp_path, what, rd, legacy):
    c = Book(tmp_path / 'c', [NOISE, GOOD, NOISE], rd)
    it = c.intake
    rv = it['review'] = review(attached)
    if legacy:
        it['review'] = {'ocr_text_approved': {k: x for k, x in rv['ocr_text_approved'].items() if k not in NEW}}
    core.save(c.ij, it)
    c.first()
    s = c.status()
    why = G.ocr_reset_words(review(c)[O.RESET])
    assert (
        s['approved'] is None
        and s['ship'] is False
        and 'PDF 1' in why
        and why in s['text']
        and ('PDF 3' in why) is legacy
        and 'Kaldrin' in c.spoken(1)
    )
    c.again()
    assert (
        c.status()['approved'] is None
        and c.status()['ship'] is False
        and G.ocr_reset_words(review(c)[O.RESET]) == why
        and (c.spoken(3) == said(OTHER)) is not legacy
    )  # the other page's own approval attaches its reading
    if what == 'another wording' or legacy:
        with pytest.raises(ValueError):
            c.verdict()
    c.verdict(drafts=([1] if what == 'another wording' else []) + [3])
    c.again()
    assert (
        c.status()['ship'] is True
        and c.spoken(3) == said(OTHER)
        and (c.spoken(1) == said(D2)) is (what == 'another wording')
    )


# ------------------------------------------------------------------ removing a correction (F4)
def fix(b, text=None, page=2, who='Lee', **k):
    t = O.Text(b.pdf)
    base = t.flow(page)
    t.close()
    return O.record_correction(
        b.R,
        {'page': page, 'reviewer': who, **({'text': base.replace('公園', text)} if text else {'remove': True}), **k},
        base,
        via='page',
    )[0]


mark = lambda b, page=2: next(c['mark'] for c in O.section(b.R)['corrections'] if c['page'] == page)


def test_the_window_that_saved_a_correction_can_remove_it(waiting):
    b = waiting
    fix(b, '公式')
    c = fix(b, mark=mark(b))
    assert c['removed_by'] == 'Lee' and not review(b).get(O.CORRECTIONS)
    fix(b, '公式')
    fix(b, '公事')
    assert fix(b, mark=mark(b))['text'].count('公事') == 1


@pytest.mark.parametrize('second', ['公事', '公式'])
def test_an_older_window_cant_remove_a_correction_it_never_showed(waiting, second):
    """A better correction, or the same words saved once more, within the same second: a removal names the one it was shown."""
    b = waiting
    fix(b, '公式')
    old = mark(b)
    fix(b, second)
    was = review(b), b.rec
    for k in ({'mark': old}, {'mark': None}, {'mark': ''}, {'mark': 7}, {}):
        with pytest.raises(ValueError, match='changed since') as e:
            fix(b, who='Kim', **k)
        assert 'Nothing was removed. Reload the page' in e.value.page and (review(b), b.rec) == was
    assert old != mark(b) and fix(b, who='Kim', mark=mark(b))['removed_by'] == 'Kim'
    with pytest.raises(ValueError, match='no correction to remove'):
        fix(b, mark=old)


def test_a_correction_saved_by_an_earlier_version_can_be_removed(waiting):
    b = waiting
    fix(b, '公式')
    it, r = b.intake, b.rec
    for x in (it, r['intake']):
        x['review'][O.CORRECTIONS][0].pop('rev', None)
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), r)
    m = mark(b)
    assert m
    assert fix(b, mark=m)['removed']


def test_typed_text_still_wins_and_a_removal_leaves_other_approvals(waiting):
    b = waiting
    b.verdict(drafts=[1, 3])
    fix(b, '公式')
    old = mark(b)
    fix(b, '公事', who='Kim')
    assert '公事' in review(b)[O.CORRECTIONS][0]['text'] and len(review(b)[O.CORR_HISTORY]) == 1
    with pytest.raises(ValueError):
        fix(b, mark=old)
    fix(b, mark=mark(b))
    assert sorted(review(b)[G.READ_OK]) == ['1', '3']
    b.verdict()
    b.again()
    assert b.status()['ship'] is True and b.spoken(1) == said(D1)


def test_two_windows_remove_and_retry(tmp_path, monkeypatch):
    """Through the review page's own server: save and remove in one window, an older window refused, a save that fails and is tried again."""
    b = Book(tmp_path, [NOISE, GOOD], {2: READ})
    t, post = serve(b)
    t_ = O.Text(b.pdf)
    base = t_.flow(2)
    t_.close()
    go = lambda **k: post('/ocr-correction', {'page': 2, 'reviewer': 'Kim', 'flow_id': O.ocrfix.sha(base), **k})
    of = lambda r: r['ocr']['corrections'][0]['mark']
    s, r = go(text=base.replace('公園', '公式'))
    assert s == 200
    one = of(r)
    s, r = go(text=base.replace('公園', '公式'))
    assert s == 200 and of(r) != one
    two = of(r)
    s, r = go(remove=True, mark=one)
    assert s == 400 and 'Reload the page' in r['error'] and len(review(b)[O.CORRECTIONS]) == 1
    s, r = go(remove=True)
    assert s == 400
    put = O.put_json
    monkeypatch.setattr(O, 'put_json', lambda *a: (_ for _ in ()).throw(OSError('full')))
    s, r = go(remove=True, mark=two)
    assert s == 500 and "couldn't be removed" in r['error'] and len(review(b)[O.CORRECTIONS]) == 1
    s, r = go(text=base.replace('公園', '公事'))
    assert s == 500 and '公式' in review(b)[O.CORRECTIONS][0]['text']
    monkeypatch.setattr(O, 'put_json', put)
    s, r = go(remove=True, mark=two)
    assert s == 200 and r['removed'] is True and not review(b).get(O.CORRECTIONS) and r['ocr']['corrections'] == []


def test_the_page_sends_what_it_showed():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert (
        'ocrPost(n, { remove: true, mark: (fixOf(n) || {}).mark }' in page
        and 'draftsMissing' in page
        and 'd.again' in page
    )
