"""test_ocr_correction_reset.py: a person's correction of the OCR text saved, changed or removed after the OCR text was
approved sets OCR Text Approval back to Not Reviewed (#215): apply.py writes the corrected words into the OCR text, so the
approval was of other text. Synthetic run folders; no model, nothing sent.

    python -m pytest tests/test_ocr_correction_reset.py -q

What is tested: before any approval a correction leaves the verdict as it is; after an approval, saving, changing and
removing a correction each move the approval to the history and record why (who, when, which page, what was done),
mirrored to record.json; the review page's section, Ready to Ship and review.md's row say so in plain words; a new verdict
clears it.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE); sys.path.insert(0, HERE)
from lib import glance as G  # noqa: E402
from review import core, ocr as O  # noqa: E402
from test_ocr_verdict import run_folder  # noqa: E402
from test_ocr_corrections import BASE, FIXED, ij  # noqa: E402

def approve(R, who='Lee', date='2026-12-01'):
    return O.record(R, {'verdict': 'approved', 'reviewer': who, 'reason': 'checked against the scan'}, via='page', date=date)[0]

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
    assert rv['ocr_text_approved'] is None and rv['history'] == [v]                       # the approval is kept, in the history
    r = rv['ocr_text_reset']
    assert (r['page'], r['reviewer'], r['action'], r['approved']['reviewer'], r['approved']['date']) == (1, 'Kim', 'saved', 'Lee', '2026-12-01')
    words = ('approved by Lee on December 1, 2026, then a correction of PDF 1 was saved by Kim on '
             f'{G.D.day(r["date"])}: the corrected text needs a new approval')
    sec = O.section(R)
    assert sec['current'] is None and sec['reset'] == words and sec['history'] == [v]
    s = ship(R)
    assert s['ok'] is False and s['text'].startswith(f'Not Reviewed ({words})')        # Ready to Ship says No, and why

def test_changing_or_removing_a_correction_after_an_approval_does_the_same(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    fix(R); approve(R)
    fix(R, FIXED.replace('lazy', 'sleepy'), who='Pat')
    r = core.load(ij(R))['review']['ocr_text_reset']
    assert (r['action'], r['reviewer']) == ('edited', 'Pat') and 'was changed by Pat' in O.section(R)['reset']
    approve(R, who='Lee', date='2026-12-04')
    O.record_correction(R, {'page': 1, 'remove': True, 'mark': O.section(R)['corrections'][0]['mark'], 'reviewer': 'Ana'}, None, via='page')
    rv = core.load(ij(R))['review']
    assert (rv['ocr_text_reset']['action'], rv['ocr_text_reset']['reviewer']) == ('removed', 'Ana') and rv['ocr_text_approved'] is None
    assert [h['date'] for h in rv['history']] == ['2026-12-01', '2026-12-04'] and 'was removed by Ana' in O.section(R)['reset']

def test_a_second_correction_while_not_reviewed_keeps_the_first_reason(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    approve(R); fix(R)
    first = core.load(ij(R))['review']['ocr_text_reset']
    fix(R, FIXED.replace('lazy', 'sleepy'), who='Pat')                                     # nothing approved to reset
    rv = core.load(ij(R))['review']
    assert rv['ocr_text_reset'] == first and len(rv['history']) == 1

def test_a_new_verdict_clears_the_reset(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    approve(R); fix(R)
    approve(R, who='Lee', date='2026-12-04')
    rv = core.load(ij(R))['review']
    s = ship(R)                                       # Approved again; Ready to Ship still waits for the correction to be in the PDF (#210)
    assert 'ocr_text_reset' not in rv and rv['ocr_text_approved']['date'] == '2026-12-04'
    assert s['text'].startswith('Approved (Lee on December 4, 2026); corrections of the OCR text not in this PDF yet')
    assert O.section(R)['reset'] is None

def test_a_finished_runs_record_and_review_md_say_so(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    core.save(os.path.join(R, 'record.json'), {'document': {'file': 'book.pdf', 'pages': 3}, 'intake': {}})
    with open(os.path.join(R, 'review.md'), 'w', encoding='utf-8') as f:
        f.write(f'# Review\n\n| Check | Result | Detail |\n|---|---|---|\n| {G.OCR_ROW} | OK | approved |\n')
    approve(R)
    assert f'| {G.OCR_ROW} | OK | approved by Lee on December 1, 2026' in open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    fix(R)
    rec = core.load(os.path.join(R, 'record.json'))
    rv = rec['intake']['review']
    assert rv['ocr_text_approved'] is None and rv['ocr_text_reset']['action'] == 'saved' and [h['reviewer'] for h in rv['history']] == ['Lee']
    md = open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    assert f'| {G.OCR_ROW} | **CHECK** | not reviewed: approved by Lee on December 1, 2026, then a correction of PDF 1 was saved by Kim' in md
    assert (rec.get('glance') or {}).get('ready') is not True
