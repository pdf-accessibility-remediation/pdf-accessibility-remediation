"""test_ocr_approval_text.py: an approval of the OCR text holds for the text it was given for (#227, review/ocrcover.py). Every
case takes an invented scanned book (tests/scanbook.py) through the real steps: the review stop, a verdict, Finish review, apply,
report, "Review again". No model, no OCR, no book content; the verdicts are test actions on invented text.

    python -m pytest tests/test_ocr_approval_text.py -q

What is tested: the first attachment of what was decided before the approval, and an unchanged re-apply, keep it; a reading or a word
changed later, an approved draft changed before or after it is attached, and a changed rule end it, with the pages and the reason in every place
that shows the status; choices about tags don't; corrections work as before (#215); approvals with no record of their text are compared
with the PDF they were given for, or said not to be comparable; the PDF's bytes never depend on any of it.
"""

import os, re, sys, time
import pikepdf, pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from scanbook import Book, G, O, S, core, quiet, sha  # noqa: E402
from lib import cjkocr, ocrpages as OP, ocrtext  # noqa: E402
from webapp import runs as W  # noqa: E402
from review import ocrcover as C  # noqa: E402

GOOD = [['대한민국의', '首都', '서울에는'], ['날', '公園으로', '갔다'], ['漢字는', '오랫동안', '公式', '文書에']]
READ = '대한민국의 首都 서울에는\n날 公園으로 갔다\n漢字는 오랫동안 公式 文書에'
FIRST, LATER = (
    READ.replace('首都', '首部'),
    READ.replace('首都', '首長'),
)  # two readings that differ from the OCR in one character
NOISE = [['iB', 'Wi'], ['Kaldrin', 'of'], ['zz', 'tq']]
DRAFT = '山門 石橋\n大火 木材\n祠堂 族譜'
DRAFT2 = DRAFT.replace('大火', '大水')
review = lambda b: b.intake['review']
change = lambda has, text: lambda b: b.choose({b.card(has): {'status': 'changed', 'value': text}})


def ended(b, pages, why='changed'):
    """The approval ended, and every reader of the status says so."""
    rv = review(b)
    r = rv[O.RESET]
    assert (
        rv['ocr_text_approved'] is None
        and (r['action'], r['why'], r['pages']) == ('text changed', why, pages)
        and rv['history'][-1]['verdict'] == 'approved'
    )
    assert b.rec['intake']['review'] == rv  # the record and intake.json say the same
    s = b.status()
    words = G.ocr_reset_words(r)
    assert (
        s['ship'] is False
        and s['text'].startswith('Not Reviewed (approved by Kim on ')
        and words in s['text']
        and f'**CHECK** | not reviewed: {words}' in s['row']
    )
    assert b.rec['glance']['ready'] is not True and re.search(
        r'pproved by Kim on [^<]*, but [^<]* a new approval',
        open(os.path.join(b.R, 'review.html'), encoding='utf-8').read(),
    )
    sec = O.section(b.R)
    e = sec['approval_ended']
    assert (
        sec['current'] is None
        and sec['reset'] == words
        and e['pages'] == pages
        and e['reviewer'] == 'Kim'
        and e['why'].endswith('a new approval.')
    )
    assert (
        W.ocr_state(b.R)
        == {
            'needed': True,
            'verdict': None,
            'recorded': None,
            'replaced': None,
            'missing': False,
            'changed': False,
            'left': f'PDF {OP.span(pages)} still {"requires" if len(pages) == 1 else "require"} approval',
            'name': 'Not Reviewed',
        }
        and S.ocr_info(b.R, b.rec)['current'] is None
    )  # the app's run page and the review page's banner
    assert (
        f'**OCR text reviewed by a person:** not reviewed: {words}'
        in open(os.path.join(b.R, '_intake', 'intake.md'), encoding='utf-8').read()
    )
    return r


def kept(b):
    v = review(b)['ocr_text_approved']
    s = b.status()
    assert (
        v['verdict'] == 'approved'
        and O.RESET not in review(b)
        and b.rec['intake']['review']['ocr_text_approved'] == v
        and s['ship'] is True
    )
    assert (
        W.ocr_state(b.R)['verdict'] == 'approved'
        and v['covers']['result'] == sha(b.pdf_out)
        and O.section(b.R)['approval_ended'] is None
        and '| OK | approved by Kim' in s['row']
    )
    return v


# ------------------------------------------------------------------ what keeps an approval
def test_the_first_attachment_and_unchanged_reapplications_keep_the_approval(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    v = b.verdict()
    assert 'result' not in v['covers'] and v['covers']['readings'] == {'1': C.text_sha(FIRST)}
    b.first()
    kept(b)
    assert '首部' in b.spoken(1) and not review(b).get('history')
    one = open(b.pdf_out, 'rb').read()
    b.again()
    kept(b)
    b.again()
    kept(b)
    assert open(b.pdf_out, 'rb').read() == one


def test_a_decision_made_before_the_approval_is_attached_under_it(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.first()
    b.again(before=lambda b: (change('首部', LATER)(b), b.verdict()))
    kept(b)
    assert '首長' in b.spoken(1)  # changed first, then approved


def test_choices_about_tags_leave_the_approval(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    b.first()
    was = b.spoken(1)
    obj = core.load(os.path.join(S.P(b.R)['audit'], 'digest.json'))['elements'][0]['obj']
    b.again(
        before=lambda b: b.choose({}, None)
        or core.save(
            os.path.join(b.desk, 'review_decisions.json'),
            {'reviewer': 'Kim', 'decisions': {}, 'additions': [{'kind': 'retype', 'target': obj, 'value': 'H1'}]},
        )
    )
    kept(b)
    assert b.spoken(1) == was


def test_the_rejected_reading_gives_back_the_text_an_approval_at_the_stop_was_given_for(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    b.choose({b.card('首部'): {'status': 'rejected'}})
    b.first()
    assert '首都' in b.spoken(1)
    kept(b)


@pytest.mark.parametrize('verdict', ['not approved', 'sent to a language reader'])
def test_other_verdicts_stay_as_they_are(tmp_path, verdict):
    b = Book(tmp_path, [GOOD], {1: FIRST})
    v = b.verdict(verdict)
    b.first()
    b.again(before=change('首部', LATER))
    assert review(b)['ocr_text_approved'] == v and 'covers' not in v and O.RESET not in review(b)


# ------------------------------------------------------------------ what ends it
def test_a_reading_changed_later_ends_the_approval_and_a_new_one_starts_again(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    b.first()
    b.again(before=change('首部', LATER))
    r = ended(b, [1])
    assert (
        r['session'] == '002' and 'attached when Session 2 was applied' in b.status()['text'] and '首長' in b.spoken(1)
    )
    n = len(review(b)['history'])
    b.again()
    ended(b, [1])
    assert len(review(b)['history']) == n  # applied again: said once
    b.verdict()
    assert O.RESET not in review(b) and b.status()['ship'] is True
    b.again()
    kept(b)


def test_a_choice_changed_after_the_approval_in_the_same_review_ends_it(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {2: FIRST})
    b.verdict()
    b.choose({b.card('首部'): {'status': 'changed', 'value': LATER}})
    b.first()
    ended(b, [2])
    assert 'Session' in b.status()['text']


def test_an_approved_draft_is_attached_and_ends_only_when_its_reading_changes(tmp_path):
    b = Book(tmp_path, [NOISE, GOOD], {1: DRAFT, 2: READ})
    b.first()
    v = b.verdict(drafts=[1])
    assert v['covers']['drafts'] == {'1': [cjkocr.reading_sha(DRAFT)]}
    b.again()
    kept(b)
    assert b.spoken(1) == ' '.join(DRAFT.split())
    b.again()
    kept(b)
    b.again(before=change('大火', DRAFT2))
    ended(b, [1])
    assert '大' not in b.spoken(1) and 'Kaldrin' in b.spoken(1)  # no one approved the new wording: it waits
    assert O.cjk_checked(b.R, b.intake) == []


def test_another_verdict_takes_an_approved_draft_out_again(tmp_path):
    b = Book(tmp_path, [NOISE, GOOD], {1: DRAFT, 2: READ})
    b.first()
    b.verdict(drafts=[1])
    b.again()
    assert b.spoken(1) == ' '.join(DRAFT.split())
    b.verdict('not approved')
    assert O.cjk_checked(b.R, b.intake) == [] and review(b)[G.READ_HISTORY][-1]['why'] == 'verdict'
    b.again()
    assert 'Kaldrin' in b.spoken(1)


def test_a_draft_changed_between_the_approval_and_its_attachment_is_not_the_approved_one(tmp_path):
    b = Book(tmp_path, [NOISE, GOOD], {1: DRAFT, 2: READ})
    b.first()
    b.again(before=lambda b: (b.verdict(drafts=[1]), change('大火', DRAFT2)(b)))
    ended(b, [1])
    assert 'Kaldrin' in b.spoken(1)


def test_the_wording_typed_on_the_card_is_approved_as_itself(tmp_path):
    b = Book(tmp_path, [NOISE, GOOD], {1: DRAFT, 2: READ})
    b.first()
    old = b.pick(1)

    def before(b):
        change('大火', DRAFT2)(b)
        assert [(d['newer'], d['reading']) for d in b.cards] == [(True, DRAFT2)]
        with pytest.raises(ValueError, match='not the wording'):
            b.verdict(drafts=[old])
        b.verdict(drafts=[b.pick(1, newer=True)])

    b.again(before=before)
    kept(b)
    assert b.spoken(1) == ' '.join(DRAFT2.split())


def rewrite(src, dst, page, old, new):
    """The finished PDF as another rule would have written it: one character's code changed on one page."""
    with pikepdf.open(src) as pdf:
        fx = pdf.pages[page - 1].Resources.XObject.OCR
        tu = fx.Resources.Font.F1.ToUnicode.read_bytes().decode('latin-1')
        code = lambda c: re.search(r'<([0-9A-F]{4})> <' + c.encode('utf-16-be').hex().upper() + '>', tu).group(1)
        out = []
        for x in pikepdf.parse_content_stream(fx):
            if str(x.operator) == 'Tj':
                x = pikepdf.ContentStreamInstruction(
                    [pikepdf.String(bytes(x.operands[0]).replace(bytes.fromhex(code(old)), bytes.fromhex(code(new))))],
                    x.operator,
                )
            out.append(x)
        fx.write(pikepdf.unparse_content_stream(out))
        pdf.save(dst, deterministic_id=True)


def test_a_changed_rule_ends_the_approval_with_the_same_decisions(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    b.first()
    kept(b)
    new = str(tmp_path / 'new.pdf')
    rewrite(b.pdf_out, new, 2, '公', '式')
    it = b.intake
    assert C.settle(it, b.rec['workorder'], new, b.R) == 'ended' and it['review'][O.RESET]['pages'] == [
        2
    ]  # the code stamp is the same: what changed is the text


def test_the_first_output_is_not_trusted_when_the_code_changed_since_the_approval(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    it = b.intake
    it['review']['ocr_text_approved']['covers']['code'] = 'other'
    core.save(b.ij, it)
    b.first()
    ended(b, [1])


def test_text_no_decision_explains_ends_the_approval(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    it = b.intake
    new = str(tmp_path / 'new.pdf')
    rewrite(b.pdf, new, 2, '公', '式')
    assert C.settle(it, core.load(os.path.join(b.R, 'workorder.ai.json')), new, b.R) == 'ended' and it['review'][
        O.RESET
    ]['pages'] == [2]


def test_another_reading_of_an_ocr_word_ends_the_approval_on_the_pages_that_hold_it(tmp_path):
    latin = [['The', 'harbor', 'viida'], ['was', 'quiet', 'today']]
    wo = lambda r: {'page_readings': [], 'ocr_words': [{'id': 1, 'text': 'viida', 'reads': r}]}
    b = Book(tmp_path, [latin, GOOD], {}, wo=wo('vāda'))
    b.verdict()
    b.first()
    assert 'vāda' in b.spoken(1)
    kept(b)
    b.again(
        before=lambda b: b.choose(
            {
                next(
                    i['id']
                    for i in core.load(os.path.join(b.desk, 'review_items.json'))['items']
                    if i['key'] == 'ocr_words'
                ): {'status': 'changed', 'value': 'vīda'}
            }
        )
    )
    assert 'vīda' in b.spoken(1)
    ended(b, [1])


def test_a_pdf_that_cannot_be_read_ends_the_approval_and_says_so(tmp_path):
    b = Book(tmp_path, [GOOD], {1: FIRST})
    b.verdict()
    it = b.intake
    bad = tmp_path / 'x.pdf'
    bad.write_bytes(b'no pdf')
    assert C.settle(it, {}, str(bad), b.R) == 'ended' and 'could not be read' in G.ocr_reset_words(
        it['review'][O.RESET]
    )


# ------------------------------------------------------------------ corrections (#215) keep their own rule
def test_a_correction_saved_before_the_approval_is_attached_under_it(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {})
    b.first()
    text = O.Text(b.pdf)
    base = text.flow(2)
    text.close()
    O.record_correction(b.R, {'page': 2, 'text': base.replace('公園', '公式'), 'reviewer': 'Kim'}, base, via='page')
    b.verdict()
    b.again()
    kept(b)
    assert '公式으로' in b.spoken(2)
    O.record_correction(b.R, {'page': 2, 'text': base.replace('公園', '文書'), 'reviewer': 'Kim'}, base, via='page')
    assert (
        review(b)['ocr_text_approved'] is None
        and review(b)[O.RESET]['action'] == 'edited'
        and O.section(b.R)['approval_ended'] is None
    )
    b.again()
    assert review(b)[O.RESET]['action'] == 'edited' and '文書으로' in b.spoken(2)  # nothing approved: nothing to end


# ------------------------------------------------------------------ approvals from before the text was recorded
def strip(b, **v):
    """The verdict as the code before #227 left it."""
    it, rec = b.intake, b.rec
    for x in (it, (rec or {}).get('intake')):
        if x:
            x['review']['ocr_text_approved'].pop('covers', None)
            x['review']['ocr_text_approved'].update(v)
    core.save(b.ij, it)
    if rec:
        core.save(os.path.join(b.R, 'record.json'), rec)


@pytest.mark.parametrize('changed', [False, True])
def test_an_earlier_approval_is_compared_with_the_result_it_was_given_for(tmp_path, changed):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.first()
    b.verdict()
    strip(b, recorded='2099-01-01T00:00:00')
    b.again(before=change('首部', LATER) if changed else None)
    if changed:
        ended(b, [1])
    else:
        assert 'covers_note' not in kept(b)


def test_an_earlier_approval_is_compared_with_the_version_kept_since(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.first()
    at = b.rec['written']
    time.sleep(1.1)  # times are kept in seconds: two results of the same second can't be told apart
    b.verdict('not approved')
    b.again(before=change('首部', LATER))
    b.verdict()
    strip(b, recorded=at)
    b.again()
    ended(b, [1])  # given for session 1's text; the fault happened before this check existed


def test_an_earlier_approval_with_nothing_to_compare_is_kept_and_said_so(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    b.first()
    strip(b, recorded='2000-01-01T00:00:00')
    b.again()
    v = kept(b)
    assert (
        v['covers_note']
        and O.section(b.R)['approval_note']
        == 'This approval was given before the approved text was recorded, so the text in this PDF could not be compared with it.'
        and 'could not be compared' in b.status()['text']
    )
    b.again()
    assert kept(b)['covers_note']  # said until a new verdict
    b.verdict()
    assert 'covers_note' not in review(b)['ocr_text_approved'] and O.section(b.R)['approval_note'] is None


def test_an_earlier_approval_at_the_stop_is_not_taken_for_the_first_output(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    strip(b)
    b.first()
    ended(b, [1], 'unknown')


def test_an_earlier_draft_approval_holds_for_the_reading_its_record_shows(tmp_path):
    b = Book(tmp_path, [NOISE, GOOD], {1: DRAFT, 2: READ})
    b.first()
    b.verdict(drafts=[1])
    strip(b, recorded='2099-01-01T00:00:00')
    b.again()
    kept(b)


# ------------------------------------------------------------------ writing it down
def test_a_newer_verdict_stands_over_what_the_report_worked_out(tmp_path):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    it = b.intake
    it['review'].update(
        ocr_text_approved=None,
        history=[it['review']['ocr_text_approved']],
        ocr_text_reset={'action': 'text changed', 'pages': [1]},
    )
    it['review']['history'][0]['recorded'] = '2000-01-01T00:00:00'
    now = review(b)
    it[C.SEEN] = 'the state before the newer verdict'
    assert C.store(b.R, it, say=quiet) is False and review(b) == now and it['review'] == now


def test_an_interrupted_promotion_settles_the_approval_when_it_is_completed(tmp_path, monkeypatch):
    b = Book(tmp_path, [GOOD, GOOD], {1: FIRST})
    b.verdict()
    b.first()
    put = C.put
    monkeypatch.setattr(C, 'put', lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        b.again(before=change('首部', LATER))
    assert review(b)['ocr_text_approved'] and os.path.exists(S.P(b.R)['promoting'])
    monkeypatch.setattr(C, 'put', put)
    S.promote(b.R, None, None, quiet)
    ended(b, [1])


def test_the_pdf_is_the_same_with_and_without_an_approval(tmp_path):
    got = []
    for n in range(2):
        b = Book(tmp_path / str(n), [GOOD, GOOD], {1: FIRST})
        if n:
            b.verdict()
        b.first()
        b.again(before=change('首部', LATER))
        got.append(sha(b.pdf_out))
    assert got[0] == got[1]


def test_the_finished_text_is_given_where_it_differs_from_the_ocr_text(tmp_path):
    b = Book(tmp_path, [GOOD, NOISE], {1: FIRST, 2: DRAFT})
    b.first()
    b.verdict(drafts=[2])
    b.again()
    assert '首部' in O.finished_text(b.R, 1) and O.finished_text(b.R, 2) == DRAFT  # rewritten in place, and spoken text
    c = Book(tmp_path / 'c', [GOOD], {1: READ})
    assert O.finished_text(c.R, 1) is None
    c.first()
    assert O.finished_text(c.R, 1) is None  # not finished; the same text


# ------------------------------------------------------------------ lib/ocrtext
def span(path, text, inner='well-', tail='known'):
    N, D = pikepdf.Name, pikepdf.Dictionary
    pdf = pikepdf.new()
    f = pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding))
    pdf.pages.append(
        pikepdf.Page(
            D(Type=N.Page, MediaBox=[0, 0, 300, 300], Resources=D(Font=D(F1=f)), Contents=pdf.make_stream(b''))
        )
    )
    spoken = (
        pikepdf.unparse_content_stream(
            [pikepdf.ContentStreamInstruction([N.Span, D(ActualText=pikepdf.String(text))], pikepdf.Operator('BDC'))]
        )
        if text is not None
        else b'/Span <<>> BDC'
    )
    pdf.pages[0].obj.Contents = pdf.make_stream(
        b'BT /F1 12 Tf 20 200 Td /P <</MCID 0>> BDC '
        + spoken
        + f' ({inner}) Tj EMC ({tail}) Tj EMC ET /Artifact BMC BT /F1 9 Tf (12) Tj ET EMC'.encode()
    )
    pdf.save(path)
    r = ocrtext.Reader(path)
    out = r.page(1)
    r.close()
    return out


def test_spoken_text_replaces_what_is_under_it_unless_only_spaces_or_hyphens_differ(tmp_path):
    p = str(tmp_path / 'a.pdf')
    plain = span(p, None)
    assert plain['all'] == 'well-known12' and plain['tagged'] == 'well-known' and plain['show'] == 'well-known\n12'
    assert span(p, 'well\u00ad')['all'] == span(p, 'well ')['all'] == plain['all']
    assert (
        span(p, 'good-')['all'] == 'good-known12'
        and span(p, '')['all'] == 'known12'
        and span(p, 'wéll-')['all'] == span(p, 'we\u0301ll-')['all']
    )
    assert span(p, '19', '1.9', '')['all'] != span(p, None, '1.9', '')['all']  # a point is no hyphen
