"""test_ocr_choices.py: an AI reading of a whole scanned page reaches the PDF only in the exact wording a person approved (#227), and an
approval of the OCR text says which OCR words it was given without seeing. Invented scanned books (tests/scanbook.py) through the real
steps; no model, no OCR, no book content. The verdicts are test actions on invented text, never an approval of a book.

    python -m pytest tests/test_ocr_choices.py -q

What is tested: wording changed before, after, twice and back; Use this reading and Leave it out, missing, forged, stale and contradicting
choices; two pages that don't depend on each other; a correction on another page; approvals from before the wording was recorded; the trial
run's list of replaced words and the notice; failed applies and saves; review_ocr.py; the review page's server.
"""

import http.client, json, os, shutil, subprocess, sys, time
import pikepdf, pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from ports import serving  # noqa: E402
from scanbook import PIPE, Book, G, O, S, core, quiet, sha  # noqa: E402
from lib import cjkocr, ocrtext  # noqa: E402
from review import ocrcover as C, server  # noqa: E402

GOOD = [['대한민국의', '首都', '서울에는'], ['날', '公園으로', '갔다'], ['漢字는', '오랫동안', '公式', '文書에']]
READ = '대한민국의 首都 서울에는\n날 公園으로 갔다\n漢字는 오랫동안 公式 文書에'
NOISE = [['iB', 'Wi'], ['Kaldrin', 'of'], ['zz', 'tq']]
D1 = '山門 石橋\n大火 木材\n祠堂 族譜'
D2 = D1.replace('大火', '大水')
D3 = D1.replace('石橋', '石火')
OTHER = '北山 南川\n東海 西林\n古寺 新橋'
said = lambda t: ' '.join(t.split())
code = cjkocr.reading_sha
review = lambda b: b.intake['review']
change = lambda has, text: lambda b: b.choose({b.card(has): {'status': 'changed', 'value': text}})


def correct(b, page, old, new):
    t = O.Text(b.pdf)
    base = t.flow(page)
    t.close()
    assert old in base
    return O.record_correction(b.R, {'page': page, 'text': base.replace(old, new), 'reviewer': 'Lee'}, base, via='page')


def open_(b):
    """Approval of the text is open: in the record, the review's copy and Ready to Ship?."""
    s = b.status()
    assert s['approved'] is None and s['record'] is None and s['ship'] is False and b.rec['glance']['ready'] is not True
    return s['text']


@pytest.fixture(scope='module')
def made(tmp_path_factory):
    """Books taken to a state once and copied for each test: a first result with drafts waiting, and one with its draft attached."""
    T = tmp_path_factory.mktemp('made')
    out = {}
    b = Book(T / 'waiting', [NOISE, GOOD, NOISE], {1: D1, 2: READ, 3: OTHER})
    b.first()
    out['waiting'] = b
    a = copy(b, T / 'attached')
    a.verdict(drafts=[1, 3])
    a.again()
    out['attached'] = a
    return out


def copy(b, root):
    shutil.copytree(os.path.dirname(b.R), root, symlinks=True)
    n = object.__new__(Book)
    n.__dict__.update(b.__dict__)
    n.R = os.path.join(str(root), 'run')
    n.pdf = os.path.join(n.R, '_intake', 'intake.pdf')
    return n


@pytest.fixture
def waiting(made, tmp_path):
    return copy(made['waiting'], tmp_path / 'w')


@pytest.fixture
def attached(made, tmp_path):
    return copy(made['attached'], tmp_path / 'a')


# ------------------------------------------------------------------ the exact wording, and nothing else
def test_the_approved_wording_is_in_the_pdf_and_nothing_else_changes(made):
    w, a = made['waiting'], made['attached']
    assert (
        a.spoken(1) == said(D1)
        and a.spoken(3) == said(OTHER)
        and a.status()['ship'] is True
        and 'Kaldrin' in w.spoken(1)
    )
    with pikepdf.open(w.pdf_out) as x, pikepdf.open(a.pdf_out) as y:
        kinds = lambda p: [(str(e.S), len(e.K)) for e in p.Root.StructTreeRoot.K[0].K]
        glyphs = lambda p, n: b''.join(
            bytes(i.operands[0])
            for i in pikepdf.parse_content_stream(p.pages[n].Resources.XObject.OCR)
            if str(i.operator) == 'Tj'
        )
        assert kinds(x) == kinds(y) and all(
            glyphs(x, n) == glyphs(y, n) for n in range(3)
        )  # the tags and the OCR's own text under the spoken text
        assert x.pages[1].Resources.XObject.OCR.read_bytes() == y.pages[1].Resources.XObject.OCR.read_bytes()
    r = ocrtext.Reader(a.pdf_out)
    assert r.page(1)['tagged'] == ocrtext.norm(D1) and 'Kaldrin' not in r.page(1)['all']
    r.close()
    ok = review(a)[G.READ_OK]
    assert {p: [x['sha256'] for x in xs] for p, xs in ok.items()} == {'1': [code(D1)], '3': [code(OTHER)]}
    assert (
        ok['1'][0]['reviewer'] == 'Kim'
        and ok['1'][0]['reads'] == ['Korean']
        and ok['1'][0]['via'] == 'page'
        and a.rec['intake']['review'] == review(a)
    )
    assert a.rec['glance']['ready'] is not True  # the evaluation and the work order are still asked for


def test_wording_changed_after_it_was_attached_waits(attached):
    b = attached
    b.again(before=change('大火', D2))
    assert 'Kaldrin' in b.spoken(1) and b.spoken(3) == said(OTHER)  # the other page is as it was
    assert (
        'PDF 1 ' in open_(b)
        and review(b)[O.RESET]['pages'] == [1]
        and O.cjk_checked(b.R, b.intake) == [f'3:{code(OTHER)}']
    )
    assert [d['pages'] for d in b.rec['apply']['deferred'] if d['what'].startswith('Changed AI readings waiting')] == [
        [1]
    ]  # the report says why it waits
    assert review(b)[G.READ_HISTORY][-1]['why'] == 'wording changed' and [
        d['approved'] for d in b.cards if d['page'] == 1
    ] == [None]


def test_wording_changed_before_the_first_attachment_waits(waiting):
    b = waiting
    b.again(before=lambda b: (b.verdict(drafts=[1]), change('大火', D2)(b)))
    assert 'Kaldrin' in b.spoken(1) and '大' not in b.spoken(1)
    assert review(b)[O.RESET]['pages'] == [1]
    open_(b)


def test_wording_changed_twice_and_back_is_never_attached_again(attached):
    b = attached
    for text in (D2, D3, D1):
        b.again(before=change('大火', text))
        assert 'Kaldrin' in b.spoken(1) and b.spoken(3) == said(OTHER)
        open_(b)
    assert (
        [d['reading'] for d in b.cards if d['page'] == 1] == [D1]
        and review(b)[O.RESET]['pages'] == [1]
        and not review(b)[G.READ_OK].get('1')
    )
    b.verdict(drafts=[1, 3])
    b.again()
    assert b.spoken(1) == said(D1) and b.status()['ship'] is True  # a person approves it once more


def test_a_wording_changed_and_changed_back_in_one_review_is_still_the_approved_one(attached):
    b = attached
    b.again(before=lambda b: (change('大火', D2)(b), b.choose({b.card('大火'): {'status': 'approved'}})))
    assert b.spoken(1) == said(D1) and b.status()['ship'] is True


def test_every_page_changed_since_is_on_the_list(attached):
    b = attached
    b.again(before=change('首都', READ.replace('首都', '首長')))
    assert review(b)[O.RESET]['pages'] == [2]
    b.again(before=change('大火', D2))
    assert review(b)[O.RESET]['pages'] == [1, 2]
    b.again(before=change('東海', OTHER.replace('東海', '東山')))
    assert review(b)[O.RESET]['pages'] == [1, 2, 3]
    text = open_(b)
    e = O.section(b.R)['approval_ended']
    assert (
        'no longer covers PDF 1, PDF 2, PDF 3' in text
        and e['pages'] == [1, 2, 3]
        and 'PDF 1, PDF 2, PDF 3' in b.status()['row']
        and len(review(b)['history']) == 1
    )
    b.again()
    assert review(b)[O.RESET]['pages'] == [1, 2, 3] and len(review(b)[O.RESET]['more']) == 2


def test_a_correction_on_another_page_leaves_the_approved_readings(attached):
    b = attached
    correct(b, 2, '公園', '公式')
    open_(b)
    assert O.cjk_checked(b.R, b.intake) == [f'1:{code(D1)}', f'3:{code(OTHER)}'] and review(b)[O.RESET]['page'] == 2
    b.again()
    assert b.spoken(1) == said(D1) and b.spoken(3) == said(OTHER) and '公式으로' in b.spoken(2)
    open_(b)
    correct(b, 1, 'Kaldrin', 'Kaldrim')
    assert review(b)[O.RESET]['pages'] == [1, 2] and O.cjk_checked(b.R, b.intake) == [f'3:{code(OTHER)}']
    b.again()
    assert 'Kaldrim' in b.spoken(1) and b.spoken(3) == said(OTHER)
    b.verdict(drafts=[3])
    assert b.status()['ship'] is True


# ------------------------------------------------------------------ Use this reading, Leave it out
def test_an_attached_reading_needs_a_choice_and_the_pages_are_named(attached):
    b = attached
    was = review(b)
    with pytest.raises(ValueError, match='PDF 1 and 3') as e:
        b.verdict()
    assert e.value.page == 'Choose "Use this reading" or "Leave it out" for the AI reading of PDF 1 and 3.'
    with pytest.raises(ValueError, match='^PDF 3:'):
        b.verdict(drafts=[1])
    assert review(b) == was  # nothing half recorded


def test_a_reading_that_is_not_attached_never_blocks_an_approval(waiting):
    b = waiting
    b.verdict()
    assert b.status()['ship'] is True and O.cjk_checked(b.R, b.intake) == []
    b.again()
    assert b.status()['ship'] is True and 'Kaldrin' in b.spoken(1)
    b.verdict(drafts=[b.pick(1, 'leave')])
    assert (
        b.status()['ship'] is True and b.cards[0]['left']['reviewer'] == 'Kim'
    )  # chosen all the same: recorded, and no bar


def test_leave_it_out_takes_the_reading_out_before_the_text_is_approved(attached):
    b = attached
    v = b.verdict(drafts=[b.pick(1, 'leave'), b.pick(3)])
    assert v['left_out'] == [1] and v['used'] == [3] and 'verdict' not in v
    assert 'still in this PDF: PDF 1' in open_(b) and b.spoken(1) == said(D1)  # not gone yet, and said so
    with pytest.raises(ValueError, match='^PDF 1:'):
        b.verdict(drafts=[3])  # still asked while it is in the PDF
    b.again()
    assert 'Kaldrin' in b.spoken(1) and b.spoken(3) == said(OTHER)
    assert 'PDF 1' in open_(b) and 'still in this PDF' not in b.status()['text']
    b.verdict(drafts=[3])
    assert b.status()['ship'] is True
    b.again()
    assert b.status()['ship'] is True and 'Kaldrin' in b.spoken(1)
    assert (
        b.intake['review'][G.READ_HISTORY][0]['why'] == 'left out'
        and b.intake['review'][G.READ_HISTORY][0]['ended_by'] == 'Kim'
    )


def test_a_changed_mind_before_the_removal_keeps_the_reading(attached):
    b = attached
    b.verdict(drafts=[b.pick(1, 'leave'), b.pick(3, 'leave')])
    assert O.cjk_checked(b.R, b.intake) == []
    b.verdict(drafts=[1, 3])
    assert b.status()['ship'] is True and G.READ_LEFT not in review(b)
    b.again()
    assert b.spoken(1) == said(D1) and b.status()['ship'] is True


def test_new_wording_is_approved_while_the_old_one_is_still_attached(attached):
    b = attached

    def before(b):
        change('大火', D2)(b)
        assert [(d['page'], d['attached'], d['newer']) for d in b.cards] == [
            (1, True, False),
            (1, False, True),
            (3, True, False),
        ]
        with pytest.raises(ValueError, match='^PDF 1:'):
            b.verdict(drafts=[b.pick(1, newer=True), b.pick(3)])  # the one in the PDF has its own choice
        b.verdict(drafts=[b.pick(1), b.pick(1, newer=True), b.pick(3)])

    b.again(before=before)
    assert (
        b.spoken(1) == said(D2)
        and b.status()['ship'] is True
        and [x['sha256'] for x in review(b)[G.READ_OK]['1']] == [code(D2)]
    )


@pytest.mark.parametrize(
    'bad, why',
    [
        ({'cjk_drafts': [1, 3]}, 'a page number does not approve'),
        ({'cjk_readings': 'use'}, 'cannot be read'),
        ({'cjk_readings': [1, 3]}, 'cannot be read'),
        ({'cjk_readings': [{'page': True, 'sha256': code(D1), 'choice': 'use'}]}, 'cannot be read'),
        ({'cjk_readings': [{'page': 1, 'sha256': code(D1), 'choice': 'approve'}]}, 'cannot be read'),
        ({'cjk_readings': [{'page': 2, 'sha256': code(READ), 'choice': 'use'}]}, 'not a CJK draft page'),
        ({'cjk_readings': [{'page': 1, 'sha256': code(D2), 'choice': 'use'}]}, 'not the wording'),
        ({'cjk_readings': [{'page': 1, 'sha256': code(OTHER), 'choice': 'use'}]}, 'not the wording'),
        ({'cjk_readings': [{'page': 1, 'sha256': '', 'choice': 'use'}]}, 'not the wording'),
        ({'cjk_readings': [{'page': 1, 'sha256': code(D1)[:8], 'choice': 'use'}]}, 'not the wording'),
        ({'cjk_readings': [{'page': 1, 'sha256': code(D1), 'choice': c} for c in ('use', 'leave')]}, 'both choices'),
    ],
)
def test_forged_and_contradicting_choices_are_refused(attached, bad, why):
    b = attached
    was = review(b), b.rec
    with pytest.raises(ValueError, match=why) as e:
        b.verdict(**bad)
    assert e.value.page and (review(b), b.rec) == was


def test_using_a_reading_needs_the_language_and_the_verdict_approved(attached):
    b = attached
    v = {'drafts': [1, 3]}
    with pytest.raises(ValueError, match='reads'):
        b.verdict(reads=[], **v)
    with pytest.raises(ValueError, match='goes with the verdict approved'):
        b.verdict('not approved', **v)


def test_a_page_that_shows_an_older_state_is_refused(attached):
    b = attached
    seen = O.section(b.R)['state']
    b.verdict(drafts=[1, 3], seen=seen)
    picks = [b.pick(1), b.pick(3)]
    b.again(before=change('首都', READ.replace('首都', '首長')))
    for old in (seen, None, ''):
        with pytest.raises(ValueError, match='changed since') as e:
            b.verdict(drafts=picks, seen=old)
    assert 'Reload the page' in e.value.page and review(b)['ocr_text_approved'] is None
    b.verdict(drafts=picks, seen=O.section(b.R)['state'])
    assert b.status()['ship'] is True


def test_an_attached_reading_no_one_approved_keeps_the_gate_closed(attached):
    """However it came about (a record put together by hand, a file taken from an older copy): the PDF's own state decides."""
    b = attached
    it, rec = b.intake, b.rec
    for x in (it, rec['intake']):
        x['review'][G.READ_OK] = {}
    s = next(
        x
        for x in G.glance(rec, open(os.path.join(b.R, 'review.md'), encoding='utf-8').read())['ship']
        if x['what'] == 'OCR text approved'
    )
    assert s['ok'] is False and 'no one has confirmed: PDF 1, PDF 3' in s['text']


# ------------------------------------------------------------------ approvals from before the wording was recorded
def legacy(b, **v):
    """The review's state as the code before the fingerprints left it: page numbers only."""
    it, rec = b.intake, b.rec
    for x in (it, rec['intake']):
        for k in (G.READ_OK, G.READ_HISTORY):
            x['review'].pop(k, None)
        a = x['review']['ocr_text_approved']
        a.pop('covers', None)
        a.update(cjk_drafts=[1, 3], **v)
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), rec)
    return b


def test_an_older_approval_takes_its_wording_from_the_result_it_was_given_for(attached):
    b = legacy(attached, recorded='2099-01-01T00:00:00')
    assert O.cjk_checked(b.R, b.intake) == [f'1:{code(D1)}', f'3:{code(OTHER)}']
    b.again()
    assert b.spoken(1) == said(D1) and b.status()['ship'] is True and review(b)[G.READ_OK]['1'][0]['recovered'] is True
    b.again(before=change('大火', D2))
    assert 'Kaldrin' in b.spoken(1)
    open_(b)


def test_an_older_approval_without_its_pdf_waits(attached):
    b = legacy(attached, recorded='2099-01-01T00:00:00')
    rec = b.rec
    rec['document']['output_sha256'] = 'f' * 64
    core.save(os.path.join(b.R, 'record.json'), rec)
    assert O.cjk_checked(b.R, b.intake) == []
    b.again()
    assert 'Kaldrin' in b.spoken(1)
    open_(b)


def test_an_older_approval_is_not_taken_for_wording_that_changed_since(attached):
    b = attached
    at = b.rec['written']
    b.again(before=change('大火', D2))
    b.again(before=change('大火', D1))
    it, rec = b.intake, b.rec
    for x in (it, rec['intake']):  # as before: the approval never ended, and the wording came back
        a = x['review']['history'][-1]
        x['review'] = {
            'ocr_text_approved': {**{k: v for k, v in a.items() if k != 'covers'}, 'cjk_drafts': [1, 3], 'recorded': at}
        }
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), rec)
    assert O.cjk_checked(b.R, b.intake) == [f'3:{code(OTHER)}']


@pytest.mark.parametrize(
    'v', [{'reads': []}, {'verdict': 'not approved'}, {'recorded': ''}, {'recorded': '2000-01-01T00:00:00'}]
)
def test_an_older_verdict_that_proves_nothing_attaches_nothing(attached, v):
    b = legacy(attached, **{'recorded': '2099-01-01T00:00:00', **v})
    assert O.cjk_checked(b.R, b.intake) == []


# ------------------------------------------------------------------ the replaced words, before and after (33 F2)
NAMED = [['대한민국의', '首都', 'Kaldrin', '漢字'], ['날', '公園으로', '갔다']]
LEFT = '대한민국의 首都 漢字 漢字\n날 公園으로 갔다'
NOISY = [['대한민국의', '首都', 'zz', '漢字'], ['날', '公園으로', '갔다']]
words = lambda s: [w['word'] for r in s['cjk_removed'] for w in r['words']]
notice = lambda b: G.ocr_replaced_notice(b.intake)


@pytest.mark.parametrize('page, gone', [(NAMED, 'Kaldrin'), (NOISY, 'zz')])
def test_the_trials_list_is_shown_at_the_stop_and_the_approval_needs_no_notice(tmp_path, page, gone):
    b = Book(tmp_path, [page, GOOD], {1: LEFT})
    s = O.section(b.R)
    assert (s['cjk_removed_from'], words(s), s['cjk_removed_other']) == ('preview', [gone], [])
    assert 'page_readings' not in core.load(os.path.join(b.R, 'review_items.json'))['reading_order']['dryrun']
    b.verdict()
    assert review(b)['ocr_text_approved']['covers']['replaced'] == {
        'from': 'preview',
        'pages': {'1': C.list_sha(s['cjk_removed'][0])},
    }
    b.first()
    s = O.section(b.R)
    assert (
        (s['cjk_removed_from'], words(s)) == ('result', [gone])
        and notice(b) is None
        and s['replaced_notice'] is None
        and b.status()['ship'] is True
    )


def test_nothing_replaced_gives_no_list_and_no_notice(tmp_path):
    b = Book(tmp_path, [GOOD], {1: READ})
    s = O.section(b.R)
    assert (s['cjk_removed_from'], s['cjk_removed'], s['cjk_removed_other']) == ('preview', [], [])
    os.remove(os.path.join(b.R, '_audit', 'dryrun.json'))
    b.verdict()
    b.first()
    assert notice(b) is None and 'replaced since' not in b.status()['text'] + b.status()['row']


def gone(b):
    os.remove(os.path.join(b.R, '_audit', 'dryrun.json'))


def stale(b, **k):
    f = os.path.join(b.R, '_audit', 'dryrun.json')
    d = core.load(f)
    d['key']['code_sha256'] = 'other'
    core.save(f, d)


def older(b):
    f = os.path.join(b.R, '_audit', 'dryrun.json')
    d = core.load(f)
    d.pop('page_readings')
    core.save(f, d)


def broken(b):
    open(os.path.join(b.R, '_audit', 'dryrun.json'), 'w').write('{"key":')


@pytest.mark.parametrize('how', [gone, stale, older, broken])
def test_without_a_usable_trial_the_count_is_shown_until_a_new_verdict(tmp_path, how):
    b = Book(tmp_path, [NAMED, GOOD], {1: LEFT})
    how(b)
    s = O.section(b.R)
    assert (s['cjk_removed_from'], s['cjk_removed'], s['cjk_removed_other']) == (None, [], [1])
    b.verdict()
    b.first()
    n = notice(b)
    st = b.status()
    one = "This approval was given before the AI's readings were attached. 1 OCR word was replaced since."
    assert (
        (n['n'], n['pages'], n['said']) == (1, [1], one)
        and st['ship'] is True
        and one in st['text']
        and '| OK | approved by Kim' in st['row']
        and one in st['row']
    )
    assert (
        one
        in open(os.path.join(b.R, 'review.html'), encoding='utf-8').read().replace('&#x27;', "'").replace('&#39;', "'")
        and O.section(b.R)['replaced_notice'] == n
        and words(O.section(b.R)) == ['Kaldrin']
    )
    b.again()
    assert notice(b) == n  # still there after another apply
    b.verdict()
    assert notice(b) is None and 'replaced since' not in b.status()['text'] + b.status()['row']
    b.again()
    assert notice(b) is None


def test_a_list_that_turns_out_different_is_said(tmp_path):
    b = Book(tmp_path, [NAMED, NOISY], {1: LEFT, 2: LEFT})
    b.verdict()
    it = b.intake
    it['review']['ocr_text_approved']['covers']['replaced']['pages']['2'] = 'another'
    core.save(b.ij, it)
    b.first()
    assert (notice(b)['n'], notice(b)['pages'], review(b)['ocr_text_approved']['replaced_since']['why']) == (
        1,
        [2],
        'another list',
    ) and b.status()['ship'] is True


COLUMNS = [
    ['The', 'library', 'opens', '|', '圖書館', '開放'],
    ['Books', 'are', 'lent', '|', '櫃檯'],
    ['Please', 'be', 'quiet'],
]
DOWN = 'The library opens\nBooks are lent\nPlease be quiet\n圖書館開放\n請歸還書籍至服務櫃檯'
CHAPTER = [['The', 'library', 'opens', '|', '圖書館', '開放'], ['Books', 'are', 'lent', '|', '第三章', '圖書館之將來']]
LIKE = 'The library opens\nBooks are lent\n圖書館開放\n第四章 圖書館之歷史'
page_row = lambda rec: next(
    x for x in rec['glance']['issues'] if x['text'].startswith('Chinese, Japanese or Korean pages:')
)


def test_lines_across_columns_are_in_the_preview_the_result_and_what_a_verdict_covers(tmp_path):
    """#227: no word is replaced on the page, and it is listed all the same, before "Finish review" and after."""
    b = Book(tmp_path, [COLUMNS, GOOD], {1: DOWN, 2: READ})
    s = O.section(b.R)
    (row,) = s['cjk_removed']
    assert s['cjk_removed_from'] == 'preview' and (row['page'], row['total'], row['words']) == (1, 0, [])
    assert [(p['ocr'], p['by'], p['n'], p['first']) for p in row['parts']] == [
        ('圖書館 開放', '圖書館 開放', 3, False)
    ] and [w['word'] for w in row['stayed']] == ['櫃檯']
    b.verdict()
    assert review(b)['ocr_text_approved']['covers']['replaced'] == {'from': 'preview', 'pages': {'1': C.list_sha(row)}}
    b.first()
    s = O.section(b.R)
    assert (
        s['cjk_removed_from'] == 'result'
        and s['cjk_removed'] == [row]
        and notice(b) is None
        and b.status()['ship'] is True
    )
    md = open(os.path.join(b.R, 'review.md'), encoding='utf-8').read()
    assert (
        '**OCR lines that run across columns: 2 entries to compare with the page.**' in md
        and 'Every one is listed for PDF 1 in the' in md
        and 'OCR words no longer read' not in md
    )


def test_the_review_page_the_report_and_review_md_say_the_same_numbers(tmp_path):
    """#227: the row on the pages the AI read gets a grey note, and nothing more is counted for it. An older result, or one without such lines, has none."""
    b = Book(tmp_path, [COLUMNS, CHAPTER, GOOD], {1: DOWN, 2: LIKE, 3: READ})
    b.first()
    n = O.section(b.R)['cjk_across']
    rec = b.rec
    note = page_row(rec)['note']
    assert n == {'all': 4, 'parts': 3, 'stayed': 1, 'first': 1, 'pages': [1, 2], 'first_pages': [2]}
    draft = 'The text the AI read is a draft. Compare each page with the scan, then record a verdict in the review page\'s "OCR Text" section.'
    assert note == (
        'OCR lines that run across columns: 4 entries to compare with the page (PDF 1, PDF 2). Start with 1 where the OCR and the AI differ most (PDF 2). '
        'They are listed in the review page\'s "OCR Text" section, under "Lines That Run Across Columns". ' + draft
    )
    md, page = (open(os.path.join(b.R, f), encoding='utf-8').read() for f in ('review.md', 'review.html'))
    assert (
        '**OCR lines that run across columns: 4 entries to compare with the page.**' in md
        and "line of the AI's reading: 3." in md
        and 'could not be placed: 1.' in md
        and 'In 1 of the parts' in md
        and 'listed for PDF 1, PDF 2 in the' in md
    )
    assert (
        '| PDF 2 | 第三章 圖書館之將來 (第四章 圖書館之歷史) |' in md
        and 'They are listed in' not in md
        and page.count('<br><span class="note">OCR lines that run across columns: 4 entries to compare') == 1
    )

    def without(*keys):
        old = json.loads(json.dumps(rec))
        [x.pop(k, None) for x in old['apply']['page_readings'] for k in keys]
        g = G.glance(old, None, sections=old['sections'])
        return (
            next(x for x in g['issues'] if x['text'].startswith('Chinese, Japanese or Korean pages:')).get('note'),
            len(g['issues']),
            g['needs_person'],
        )

    (same, *count), (older, *a), (none, *c) = (
        without(),
        without('parts_text'),
        without('parts', 'parts_text', 'kept_elsewhere', 'kept_elsewhere_list'),
    )
    assert (
        same == note
        and older.startswith('OCR lines that run across columns: 1 entry to compare with the page (PDF 1). They are')
        and none == draft
        and count == a == c
    )


def test_the_mark_of_a_list_changes_with_its_lines_across_columns_only():
    row = {
        'page': 1,
        'reading': '',
        'total': 1,
        'words': [{'word': 'zz', 'by': '山', 'why': 'replaced', 'line': 'zz', 'name': False}],
    }
    p = {'ocr': '圖書館', 'by': '圖書館', 'line': 'a 圖書館', 'n': 1, 'first': False}
    w = {'word': '市', 'line': '名 市'}
    marks = [
        C.list_sha({**row, **x})
        for x in (
            {},
            {'parts': [p]},
            {'parts': [{**p, 'by': '圖書管'}]},
            {'stayed': [w]},
            {'stayed': [w, w]},
            {'parts': [p], 'stayed': [w]},
        )
    ]
    assert len(set(marks)) == 6
    assert (
        marks[0] == C._sha(json.dumps([['zz', '山', 'replaced'], 1], ensure_ascii=False))[:16]
    )  # as it was before: a mark saved with an earlier approval still fits


def test_a_verdict_from_a_terminal_saw_no_list(tmp_path):
    b = Book(tmp_path, [NAMED, GOOD], {1: LEFT})
    r = cli(b, '--verdict', 'approved', '--reviewer', 'Kim', '--reason', 'compared', '--reads', 'Korean')
    assert r.returncode == 0, r.stderr
    b.first()
    assert notice(b)['n'] == 1


def test_a_reading_changed_or_a_page_corrected_at_the_stop_is_not_in_the_preview(tmp_path):
    b = Book(tmp_path, [NAMED, NAMED], {1: LEFT, 2: LEFT + ' '})
    assert len(words(O.section(b.R))) == 2
    b.choose({b.card(LEFT + ' '): {'status': 'changed', 'value': LEFT.replace('갔다', '갔지')}})
    s = O.section(b.R)
    assert [r['page'] for r in s['cjk_removed']] == [1] and s['cjk_removed_other'] == [2]
    correct(b, 1, 'Kaldrin', 'Kaldrim')
    s = O.section(b.R)
    assert s['cjk_removed'] == [] and s['cjk_removed_other'] == [1, 2]
    b.verdict()
    b.first()
    assert (
        notice(b)['pages'] == [2] and b.status()['ship'] is True
    )  # changed first, then approved, but its list wasn't shown


# ------------------------------------------------------------------ failed applies, failed saves
def test_a_failed_apply_consumes_no_choice(attached, monkeypatch):
    b = attached
    b.verdict(drafts=[b.pick(1, 'leave'), b.pick(3)])
    was, pdf = review(b), sha(b.pdf_out)
    run = S._run
    monkeypatch.setattr(
        S,
        '_run',
        lambda args, *a, **k: (_ for _ in ()).throw(S.Refused('stopped'))
        if args[0] == 'report.py'
        else run(args, *a, **k),
    )
    with pytest.raises(S.Refused):
        b.again()
    assert review(b) == was and sha(b.pdf_out) == pdf and b.status()['ship'] is False
    monkeypatch.setattr(S, '_run', run)
    s = S.session(b.R, '003')
    monkeypatch.setenv('VERAPDF', 'off')
    S.reapply(b.R, s, say=quiet)
    assert 'Kaldrin' in b.spoken(1) and b.spoken(3) == said(OTHER)


def test_a_save_that_fails_leaves_the_old_state(attached, monkeypatch):
    b = attached
    was = review(b), b.rec
    monkeypatch.setattr(O, 'put_json', lambda *a: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):
        b.verdict(drafts=[b.pick(1, 'leave'), b.pick(3)])
    assert (review(b), b.rec) == was


def test_a_verdict_given_while_the_result_is_made_is_settled_against_it(attached, monkeypatch):
    """Not approved, recorded between the apply and the promotion: it stands, and no approved reading comes back."""
    b = attached
    go = S.promote

    def promote(R, *a, **k):
        b.verdict('not approved', who='Lee')
        return go(R, *a, **k)

    monkeypatch.setattr(S, 'promote', promote)
    b.again()
    assert (
        review(b)['ocr_text_approved']['verdict'] == 'not approved'
        and O.cjk_checked(b.R, b.intake) == []
        and b.status()['ship'] is False
    )


def test_a_draft_pdf_holds_what_finish_would(attached, tmp_path):
    b = attached
    wo = b.rec['workorder']
    out = str(tmp_path / 'draft.pdf')
    core.draft_pdf(S.P(b.R)['dir'], b.pdf, wo, wo, out, checked=O.cjk_checked(b.R, b.intake))
    assert b.spoken(1, out) == said(D1)


# ------------------------------------------------------------------ review_ocr.py
def cli(b, *a):
    return subprocess.run(
        [sys.executable, os.path.join(PIPE, 'review_ocr.py'), b.R, *a], cwd=PIPE, capture_output=True, text=True
    )


def test_the_command_line_asks_for_the_code_of_the_wording(waiting):
    b = waiting
    ok = ('--verdict', 'approved', '--reviewer', 'Kim', '--reason', 'compared', '--reads', 'Korean')
    r = cli(b, '--list-readings')
    assert (
        f'1:{code(D1)[:12]}  not in this PDF; no choice yet' in r.stdout
        and '    大火 木材' in r.stdout
        and f'3:{code(OTHER)[:12]}' in r.stdout
    )
    for bad in ('1', '1:', '1:abc', 'x'):
        r = cli(b, *ok, '--cjk-drafts', bad)
        assert r.returncode and 'PAGE:CODE' in r.stderr, bad
    r = cli(b, *ok, '--cjk-drafts', f'1:{code(D2)[:12]}')
    assert r.returncode and 'not the wording' in r.stderr and review(b)['ocr_text_approved'] is None
    r = cli(b, *ok, '--cjk-drafts', f'1:{code(D1)[:12]}, 3:{code(OTHER)}')
    assert r.returncode == 0, r.stderr
    b.again()
    assert b.spoken(1) == said(D1)
    r = cli(b, *ok)
    assert r.returncode and '--leave-out' in r.stderr and 'PDF 1 and 3' in r.stderr
    r = cli(b, *ok, '--cjk-drafts', f'1:{code(D1)[:12]}', '--leave-out', '3')
    assert r.returncode == 0 and 'PDF 3 is left out' in r.stdout and 'not approved yet' in r.stdout
    assert review(b)['ocr_text_approved'] is None
    b.again()
    assert b.spoken(1) == said(D1) and 'Kaldrin' in b.spoken(3)


# ------------------------------------------------------------------ the review page's server: what any client can send
def test_the_server_refuses_what_the_page_would_not_send(attached):
    b = attached
    R = b.R
    done = []
    intake = core.load(b.ij)
    rec = b.rec
    data = {
        'mode': 'ocr',
        'book': 'book.pdf',
        'run': 'run',
        'pages': 3,
        'pdf': b.pdf,
        'items': [],
        'groups': {},
        'levels': [],
        'add_kinds': {},
        'addable': {},
        'session': {'key': 'run:ocr', 'id': None},
    }
    tmp = os.path.join(os.path.dirname(R), 'serve')
    os.makedirs(tmp)
    t = serving(
        lambda port: done.append(
            server.serve(
                tmp,
                '2026-12-19',
                port,
                open_browser=False,
                run_dir=R,
                lock_held=True,
                data=data,
                wo=rec.get('workorder'),
            )
        )
    )
    port = t.port

    def post(path, body):
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
        c.request(
            'POST',
            path,
            json.dumps(body),
            {'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}', 'Origin': f'http://127.0.0.1:{port}'},
        )
        r = c.getresponse()
        out = r.status, json.loads(r.read())
        c.close()
        return out

    for _ in range(100):
        try:
            http.client.HTTPConnection('127.0.0.1', port, timeout=1).connect()
            break
        except OSError:
            time.sleep(0.1)
    base = {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'compared', 'reads': ['Korean'], 'close': True}
    seen = O.section(R)['state']
    use = [b.pick(1), b.pick(3)]
    for body, why in (
        ({**base, 'cjk_readings': use}, 'changed since this page was loaded'),
        ({**base, 'seen': 'old', 'cjk_readings': use}, 'changed since this page was loaded'),
        ({**base, 'seen': seen}, 'PDF 1 and 3'),
        ({**base, 'seen': seen, 'cjk_drafts': [1, 3]}, 'out of date'),
        (
            {**base, 'seen': seen, 'cjk_readings': [{**use[0], 'sha256': code(D2)}, use[1]]},
            'not the one this page shows',
        ),
    ):
        s, r = post('/ocr-verdict', body)
        assert s == 400 and why in r['error'], r
    assert review(b) == intake['review']
    s, r = post('/ocr-verdict', {**base, 'seen': seen, 'cjk_readings': [b.pick(1, 'leave'), b.pick(3)]})
    assert s == 200 and r['recorded']['left_out'] == [1] and r['closed'] is False and r['ocr']['current'] is None
    s, r = post('/ocr-verdict', {**base, 'seen': r['ocr']['state'], 'cjk_readings': use})
    assert s == 200 and r['closed'] is True and r['recorded']['verdict'] == 'approved'
    t.join(20)
    assert not t.is_alive()
