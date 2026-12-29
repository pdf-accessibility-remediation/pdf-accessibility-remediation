"""test_ocr_correction_reset.py: a person's correction of the OCR text saved, changed or removed after the OCR text was
approved sets OCR Text Approval back to Not Reviewed (#215): apply.py writes the corrected words into the OCR text, so the
approval was of other text. Synthetic run folders; no model, nothing sent.

    python -m pytest tests/test_ocr_correction_reset.py -q

What is tested: before any approval a correction leaves the verdict as it is; after an approval, saving, changing and
removing a correction each move the approval to the history and record why (who, when, which page, what was done),
mirrored to record.json; the review page's section, Ready to Ship and review.md's row say so in plain words; a new verdict
clears it. #224: a correction removed before any apply saw it gives the approval back, only when that approval covered the text
without it; the Finish dialog's pages of changed words; the reason a correction was left out.
"""

import os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from lib import glance as G  # noqa: E402
from review import core, ocr as O  # noqa: E402
from test_ocr_verdict import intake, run_folder  # noqa: E402
from test_ocr_corrections import BASE, FIXED, ij  # noqa: E402


def approve(R, who='Lee', date='2026-12-01'):
    return O.record(
        R, {'verdict': 'approved', 'reviewer': who, 'reason': 'checked against the scan'}, via='page', date=date
    )[0]


def fix(R, text=FIXED, who='Kim', **k):
    return O.record_correction(R, {'page': 1, 'text': text, 'reviewer': who, **k}, BASE, via='page', date='2026-12-03')


def ship(R):
    rec = {'intake': core.load(ij(R)), 'apply': {}, 'verify': {}, 'sections': []}
    return next(s for s in G.glance(rec, None, {}, [], sections=[])['ship'] if s['what'] == 'OCR text approved')


def test_a_correction_before_any_approval_leaves_the_verdict_as_it_is(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    O.record(R, {'verdict': 'not approved', 'reviewer': 'Lee', 'reason': 'garbled'}, via='page', date='2026-12-01')
    fix(R)
    rv = core.load(ij(R))['review']
    assert rv['ocr_text_approved']['verdict'] == 'not approved' and 'ocr_text_reset' not in rv and not rv.get('history')
    assert O.section(R)['reset'] is None


def test_saving_a_correction_after_an_approval_sets_it_back_to_not_reviewed(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    v = approve(R)
    assert ship(R)['ok'] is True
    fix(R)
    rv = core.load(ij(R))['review']
    assert rv['ocr_text_approved'] is None and rv['history'] == [v]  # the approval is kept, in the history
    r = rv['ocr_text_reset']
    assert (r['page'], r['reviewer'], r['action'], r['approved']['reviewer'], r['approved']['date']) == (
        1,
        'Kim',
        'saved',
        'Lee',
        '2026-12-01',
    )
    words = (
        'approved by Lee on December 1, 2026, then a correction of PDF 1 was saved by Kim on '
        f'{G.D.day(r["date"])}: the corrected text needs a new approval'
    )
    sec = O.section(R)
    assert sec['current'] is None and sec['reset'] == words and sec['history'] == [v]
    s = ship(R)
    assert s['ok'] is False and s['text'].startswith(f'Not Reviewed ({words})')  # Ready to Ship says No, and why


def test_changing_or_removing_a_correction_after_an_approval_does_the_same(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    fix(R)
    approve(R)
    fix(R, FIXED.replace('lazy', 'sleepy'), who='Pat')
    r = core.load(ij(R))['review']['ocr_text_reset']
    assert (r['action'], r['reviewer']) == ('edited', 'Pat') and 'was changed by Pat' in O.section(R)['reset']
    approve(R, who='Lee', date='2026-12-04')
    O.record_correction(
        R,
        {'page': 1, 'remove': True, 'mark': O.section(R)['corrections'][0]['mark'], 'reviewer': 'Ana'},
        None,
        via='page',
    )
    rv = core.load(ij(R))['review']
    assert (rv['ocr_text_reset']['action'], rv['ocr_text_reset']['reviewer']) == ('removed', 'Ana') and rv[
        'ocr_text_approved'
    ] is None
    assert [h['date'] for h in rv['history']] == ['2026-12-01', '2026-12-04'] and 'was removed by Ana' in O.section(R)[
        'reset'
    ]


def test_a_second_correction_while_not_reviewed_keeps_the_first_reason(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    approve(R)
    fix(R)
    first = core.load(ij(R))['review']['ocr_text_reset']
    fix(R, FIXED.replace('lazy', 'sleepy'), who='Pat')  # nothing approved to reset
    rv = core.load(ij(R))['review']
    assert rv['ocr_text_reset'] == first and len(rv['history']) == 1


def test_a_new_verdict_clears_the_reset(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    approve(R)
    fix(R)
    approve(R, who='Lee', date='2026-12-04')
    rv = core.load(ij(R))['review']
    s = ship(R)  # Approved again; Ready to Ship still waits for the correction to be in the PDF (#210)
    assert 'ocr_text_reset' not in rv and rv['ocr_text_approved']['date'] == '2026-12-04'
    assert s['text'].startswith('Approved (Lee on December 4, 2026); corrections of the OCR text not in this PDF yet')
    assert O.section(R)['reset'] is None


def test_a_finished_runs_record_and_review_md_say_so(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    core.save(os.path.join(R, 'record.json'), {'document': {'file': 'book.pdf', 'pages': 3}, 'intake': {}})
    with open(os.path.join(R, 'review.md'), 'w', encoding='utf-8') as f:
        f.write(f'# Review\n\n| Check | Result | Detail |\n|---|---|---|\n| {G.OCR_ROW} | OK | approved |\n')
    approve(R)
    assert (
        f'| {G.OCR_ROW} | OK | approved by Lee on December 1, 2026'
        in open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    )
    fix(R)
    rec = core.load(os.path.join(R, 'record.json'))
    rv = rec['intake']['review']
    assert (
        rv['ocr_text_approved'] is None
        and rv['ocr_text_reset']['action'] == 'saved'
        and [h['reviewer'] for h in rv['history']] == ['Lee']
    )
    md = open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    assert (
        f'| {G.OCR_ROW} | **CHECK** | not reviewed: approved by Lee on December 1, 2026, then a correction of PDF 1 was saved by Kim'
        in md
    )
    assert (rec.get('glance') or {}).get('ready') is not True


# ------------------------------------------------------------------ #224: the correction is removed again (ocrcover.give_back)
def correct(R, page=1, text=FIXED):
    return O.record_correction(R, {'page': page, 'text': text, 'reviewer': 'Kim'}, BASE, via='page')


def remove(R, page=1, who='Ana'):
    """Removes the page's correction; returns the review record."""
    O.record_correction(
        R,
        {
            'page': page,
            'remove': True,
            'mark': next(c['mark'] for c in O.section(R)['corrections'] if c['page'] == page),
            'reviewer': who,
        },
        None,
        via='page',
    )
    return core.load(ij(R))['review']


def ended(rv):
    return rv['ocr_text_approved'] is None and 'ocr_text_reset' in rv


def test_a_correction_removed_before_any_apply_gives_the_approval_back(tmp_path):
    R = run_folder(tmp_path)
    v = approve(R)
    correct(R)
    assert ended(core.load(ij(R))['review'])
    rv = remove(R)
    (h,) = rv['history']
    assert rv['ocr_text_approved'] == v and 'ocr_text_reset' not in rv and ship(R)['ok'] is True
    assert {k: x for k, x in h.items() if k != 'returned'} == v and (
        h['returned']['page'],
        h['returned']['reviewer'],
    ) == (1, 'Ana')  # the history says it ended and came back
    assert O.section(R)['current']['verdict'] == 'approved' and O.section(R)['reset'] is None


def test_edited_twice_and_then_removed_gives_it_back_too(tmp_path):
    R = run_folder(tmp_path)
    v = approve(R)
    correct(R)
    correct(R, text=FIXED.replace('lazy', 'sleepy'))
    assert remove(R)['ocr_text_approved'] == v


def test_with_two_corrections_the_approval_waits_for_the_last_one(tmp_path):
    R = run_folder(tmp_path, intake(added=(1, 2, 3)))
    v = approve(R)
    correct(R, 1)
    correct(R, 3)
    rv = remove(R, 1)
    assert (
        ended(rv)
        and (rv['ocr_text_reset'].get('pages') or [rv['ocr_text_reset']['page']]) == [3]
        and 'PDF 3' in O.section(R)['reset']
        and 'PDF 1' not in O.section(R)['reset']
    )
    assert remove(R, 3)['ocr_text_approved'] == v


def test_an_approval_that_covered_the_correction_ends_when_it_is_removed(tmp_path):
    R = run_folder(tmp_path)
    correct(R)
    approve(R)
    assert ended(remove(R))
    correct(R)  # saved and removed once more: still not what was approved
    assert ended(remove(R))


def test_an_approval_with_no_record_of_its_text_stays_ended(tmp_path):
    R = run_folder(tmp_path)
    approve(R)
    it = core.load(ij(R))
    it['review']['ocr_text_approved'].pop('covers')
    core.save(ij(R), it)
    correct(R)
    assert ended(remove(R))


def book(tmp_path, *a, **k):
    from scanbook import Book

    return Book(
        tmp_path,
        [[['The', 'qnick', 'viida'], ['ran', 'home', 'today']], [['A', 'quiet', 'harbor'], ['was', 'empty', 'then']]],
        {},
        **k,
    )


def typed(b, page, old, new):
    time.sleep(1.1)  # times are kept in seconds: a correction of the same second counts as one the result may hold
    t = O.Text(b.pdf)
    base = t.flow(page)
    t.close()
    return O.record_correction(b.R, {'page': page, 'text': base.replace(old, new), 'reviewer': 'Kim'}, base, via='page')


def test_a_correction_in_a_result_is_given_back_once_the_pdf_has_the_approved_text_again(tmp_path):
    """The result carries the correction, so the approved text is not in the PDF: removing the correction alone gives nothing back. The next apply
    writes the approved text again, and the approval was of that text."""
    b = book(tmp_path)
    v = b.verdict()
    b.first()
    typed(b, 1, 'qnick', 'quick')
    b.again()
    assert 'quick' in b.spoken(1)
    assert ended(remove(b.R))
    b.again()
    rv = b.intake['review']
    now = rv['ocr_text_approved']
    assert (
        'qnick' in b.spoken(1)
        and 'ocr_text_reset' not in rv
        and (now['reviewer'], now['recorded']) == (v['reviewer'], v['recorded'])
        and b.status()['ship'] is True
    )
    assert rv['history'][-1]['returned']['why'] == 'same text' and 'same text' not in b.status()['text']


def test_an_approval_given_back_on_a_finished_run_holds_at_the_next_apply(tmp_path):
    b = book(tmp_path)
    b.verdict()
    b.first()
    typed(b, 2, 'harbor', 'harbour')
    assert b.status()['ship'] is False
    remove(b.R, 2)
    s = b.status()
    assert s['ship'] is True and s['approved'] == s['record'] == 'approved' and '| OK | approved by Kim' in s['row']
    b.again()
    assert b.status()['ship'] is True and 'ocr_text_reset' not in b.intake['review']


def test_an_approval_ended_for_another_reason_stays_ended(tmp_path):
    """A word's reading changed on PDF 1 and ended the approval; a correction of PDF 2 saved and removed since leaves PDF 1 listed."""
    b = book(tmp_path, wo={'page_readings': [], 'ocr_words': [{'id': 1, 'text': 'viida', 'reads': 'vāda'}]})
    b.verdict()
    b.first()
    card = lambda: next(
        i['id'] for i in core.load(os.path.join(b.desk, 'review_items.json'))['items'] if i['key'] == 'ocr_words'
    )
    b.again(before=lambda b: b.choose({card(): {'status': 'changed', 'value': 'vīda'}}))
    was = b.intake['review']['ocr_text_reset']
    assert was['pages'] == [1]
    typed(b, 2, 'harbor', 'harbour')
    rv = remove(b.R, 2)
    assert ended(rv) and rv['ocr_text_reset']['pages'] == [1] and rv['ocr_text_reset']['action'] == 'text changed'


def test_the_page_of_an_approved_ai_reading_stays_ended(tmp_path):
    """The correction ended the approval of the AI's reading of that page for good, so the approval as a whole can't come back."""
    from test_ocr_approval_text import Book, DRAFT, GOOD, NOISE, READ

    b = Book(tmp_path, [NOISE, GOOD], {1: DRAFT, 2: READ})
    b.first()
    b.verdict(drafts=[1])
    typed(b, 1, 'Kaldrin', 'Kaldrine')
    assert ended(remove(b.R))


# 161r: each condition of give_back that no test above needed
def test_an_approval_that_could_not_be_compared_stays_ended(tmp_path):
    """Its `covers` was written without a comparison, so what it was given for isn't known."""
    from review import ocrcover as C

    R = run_folder(tmp_path)
    approve(R)
    it = core.load(ij(R))
    it['review']['ocr_text_approved'][C.NOTE] = '2026-12-02'
    core.save(ij(R), it)
    correct(R)
    assert ended(remove(R))


def test_the_approval_stays_ended_when_other_corrections_are_not_the_ones_it_named(tmp_path):
    """The list names PDF 1 alone although PDF 3 has a correction too: the corrections left are compared with the approved ones all the same."""
    R = run_folder(tmp_path, intake(added=(1, 2, 3)))
    approve(R)
    correct(R, 1)
    correct(R, 3)
    it = core.load(ij(R))
    r = it['review']['ocr_text_reset']
    for k in ('on', 'pages', 'more'):
        r.pop(k)
    core.save(ij(R), it)
    assert r['page'] == 1 and ended(remove(R, 1))


def test_a_page_whose_correction_the_approval_named_stays_on_the_list(tmp_path):
    R = run_folder(tmp_path, intake(added=(1, 2, 3)))
    correct(R, 1)
    approve(R)
    correct(R, 1, FIXED.replace('lazy', 'sleepy'))
    correct(R, 3)
    rv = remove(R, 1)
    assert ended(rv) and rv['ocr_text_reset']['pages'] == [1, 3]


def test_the_history_of_an_ended_ai_reading_is_enough(tmp_path):
    """The reading's own approval ended with the correction. The approval of the text may not name it (an older record)."""
    from review import ocrcover as C
    from test_ocr_approval_text import Book, DRAFT, GOOD, NOISE, READ

    b = Book(tmp_path, [NOISE, GOOD], {1: DRAFT, 2: READ})
    b.first()
    b.verdict(drafts=[1])
    it = core.load(ij(b.R))
    v = it['review']['ocr_text_approved']
    v.pop('cjk_drafts')
    v[C.COVERS].pop('drafts')
    core.save(ij(b.R), it)
    typed(b, 1, 'Kaldrin', 'Kaldrine')
    rv = remove(b.R)
    assert rv[C.READ_HISTORY] and ended(rv)


# ------------------------------------------------------------------ #224: what the Finish dialog and the section say
def test_the_finish_check_names_the_pages_whose_words_changed(tmp_path):
    from review import ocrcover as C

    it = lambda words: {'review': {'ocr_text_approved': {'verdict': 'approved', 'covers': {'words': words}}}}
    dg = {
        'ocr_words': [
            {'id': 1, 'text': 'qnick', 'count': 2, 'pages': [9, 4]},
            {'id': 2, 'text': 'viid', 'count': 40, 'pages': [1, 2, 3]},
        ]
    }
    wo = {'ocr_words': [{'id': 1, 'reads': 'quick'}, {'id': 2, 'reads': 'vād'}]}
    same = {'qnick': C.text_sha('quick'), 'viid': C.text_sha('vād')}
    assert C.changed_words(it(same), wo, dg) == {'pages': [], 'more': False}
    assert C.changed_words(it({**same, 'qnick': C.text_sha('quack')}), wo, dg) == {'pages': [4, 9], 'more': False}
    assert C.changed_words(it({'qnick': same['qnick']}), wo, dg) == {
        'pages': [1, 2, 3],
        'more': True,
    }  # one added; the digest names three of its pages
    assert (
        C.changed_words({'review': {'ocr_text_approved': None}}, wo, dg)
        == C.changed_words(None, wo, dg)
        == {'pages': [], 'more': False}
    )


def test_the_code_that_shares_a_word_over_its_pieces_is_part_of_the_check():
    from review import ocrcover as C

    assert 'lib/opwords.py' in C.CODE_FILES


def test_every_part_of_apply_is_part_of_the_check():
    """The steps that place OCR text stand in lib/apply_*.py; the settings they read decide which of them run."""
    from review import ocrcover as C

    parts = [
        f'lib/{f}' for f in os.listdir(os.path.join(C.HERE, 'lib')) if f.startswith('apply_') and f.endswith('.py')
    ]
    assert {'lib/apply_run.py', 'lib/apply_tree.py'} <= set(parts)
    assert set(C.CODE_FILES) >= {'apply.py', 'lib/settings.py', *parts}
    assert len(C.CODE_FILES) == len(set(C.CODE_FILES))


def test_a_correction_left_out_says_its_real_reason():
    rec = lambda why: {'apply': {'ocr_corrections': {'pages': [{'page': 1, 'attached': False, 'reason': why}]}}}
    why = lambda r: O.left_why(rec(r), 1)[0]
    do = lambda r: O.left_why(rec(r), 1)[1]
    assert why('no_text') == 'this page has no OCR text a correction can be attached to'
    assert (
        'is not the text the correction was made from' in why('other_text')
        and 'hidden from screen readers' in why('not_ocr_text')
        and 'does not allow single words to be changed' in why('not_followed')
    )
    assert (
        O.left_why(rec('something new'), 1) == O.left_why({}, 1) == O.left_why(None, 1)
        and why('something new') == "the correction did not fit this page's OCR text"
    )
    # what to do (#224): saving it again is advised only where that can help
    assert all(
        'Correcting it again does not help' in do(r)
        and 'Remove correction' in do(r)
        and 'Edit the correction' not in do(r)
        for r in ('no_text', 'not_followed')
    )
    assert (
        'put that text back as it was' in do('not_ocr_text')
        and 'Compare it with the page image' in do('other_text') == O.LEFT_DO_ANY
    )
