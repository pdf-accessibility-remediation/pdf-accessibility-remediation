"""test_ocr_partial_approval.py: an approval of the OCR text that names pages is for those pages only (#227). Invented scanned books
(tests/scanbook.py) through the real steps; no model, no OCR, no book content. The verdicts are test actions on invented text, never an
approval of a book.

    python -m pytest tests/test_ocr_partial_approval.py -q

What is tested: which pages require approval (added text, a flagged layer, a layer flagged for some pages, a corrected page, a one-page book, no
list of pages); approvals that add up, by two people, with "Not Approved" and "Sent to a Language Reader" between them, and one for every page
after them; pages that need no approval; "Approve every page. I compared PDF 1-2."; a correction that ends the approval of its own page
only; an AI reading and "I can read …" asked for on the named pages only; an approval recorded before this rule; and what every place then says.
"""

import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from scanbook import Book, G, O, core  # noqa: E402
from test_ocr_choices import D1, GOOD, NOISE, OTHER, READ, cli, copy, correct  # noqa: E402
from lib import ocrpages as OP, todo  # noqa: E402
from review import ocrcover as C  # noqa: E402
import report_html as H  # noqa: E402
from webapp import runs  # noqa: E402

WORDS = [['The', 'harbor', 'viida'], ['was', 'quiet', 'today']]


@pytest.fixture(scope='module')
def finished(tmp_path_factory):
    b = Book(tmp_path_factory.mktemp('english'), [WORDS] * 5, {}, lang='eng')
    return b.first()


@pytest.fixture
def book(finished, tmp_path):
    return copy(finished, tmp_path / 'b')


@pytest.fixture(scope='module')
def korean(tmp_path_factory):
    b = Book(tmp_path_factory.mktemp('korean'), [NOISE, GOOD, NOISE], {1: D1, 2: READ, 3: OTHER})
    return b.first()


def ship(b):
    """(met, text) of "OCR Text Approval", the same in the record and in the report as it is drawn now."""
    s = b.status()
    now = next(x for x in H.glance_of(b.R)['ship'] if x['what'] == G.SHIP_OCR)
    assert (now['ok'], now['text']) == (s['ship'], s['text'])
    return s['ship'], s['text']


def step(b):
    return next(
        (
            todo.standalone(x)
            for x in todo.steps(H.glance_of(b.R), C.current(b.R, b.rec))
            if x['name'] == 'OCR Text Approval'
        ),
        None,
    )


def verdict(b):
    return b.intake['review']['ocr_text_approved']


# ------------------------------------------------------------------ which pages
def test_the_pages_that_require_approval():
    layer = lambda **k: {
        'original': {'pages': 9},
        'triage': {'pages': {'ocr-layer': [2, 3, 4, 5]}},
        'ocr_layer_test': {'pages': [{'page': 3}, {'page': 5}], **k},
    }
    R = lambda it: sorted(OP.required(it))
    assert R({'ocr': {'pages_with_ocr_text': [4, 7]}}) == [4, 7] and R({}) == R(None) == []
    for v in ('doubtful', 'unusable', 'not enough pages scored'):
        assert R(layer(verdict=v)) == [2, 3, 4, 5], (
            v
        )  # the doubt is about the layer: not only the pages the test looked at
    assert R(layer(verdict='good', diacritics={'missing': 3})) == [2, 3, 4, 5] and R(layer(verdict='good')) == []
    assert (
        R(layer(verdict='good', cjk_kept={'pages': [3]}))
        == [3]
        == R(layer(verdict='good', cjk_on_images={'pages': [3]}))
    )
    assert R({**layer(verdict='doubtful'), 'triage': {}}) == [3, 5] and R(
        {'original': {'pages': 3}, 'ocr_layer_test': {'verdict': 'doubtful'}}
    ) == [1, 2, 3]  # no list: every page, never none
    fix = {'review': {'ocr_corrections': [{'page': 6, 'text': 'x'}]}}
    assert R({**layer(verdict='good', cjk_kept={'pages': [3]}), **fix}) == [3, 6]


def test_pages_as_a_person_types_them():
    assert (
        OP.listed('1-3, 9') == {1, 2, 3, 9}
        and OP.listed('') is OP.listed(None) is None
        and OP.span([9, 1, 2, 3, 2]) == '1-3, 9'
    )
    assert OP.still([4]) == 'PDF 4 still requires approval' and OP.still([4, 5]) == 'PDF 4-5 still require approval'


# ------------------------------------------------------------------ how approvals add up
def test_an_approval_of_some_pages_leaves_the_rest_open_everywhere(book):
    b = book
    v = b.verdict(pages='1-2')
    assert v['pages'] == '1-2' and 'earlier' not in v
    ok, text = ship(b)
    assert (
        ok is False
        and text.startswith('Not Completed (')
        and 'PDF 1-2 approved by Kim' in text
        and 'PDF 3-5 still require approval' in text
    )
    assert (
        b.rec['glance']['ready'] is not True
        and '**CHECK**' in b.status()['row']
        and 'PDF 3-5 still require approval' in b.status()['row']
    )
    assert 'record a verdict' in step(b) and 'PDF 3-5 still require approval' in json.dumps(
        H.glance_of(b.R), ensure_ascii=False
    )
    x = O.section(b.R)
    assert (
        x['open_name'] == 'Not Completed'
        and x['requires'] == [1, 2, 3, 4, 5]
        and x['stands'] == [1, 2]
        and x['missing'] == ['PDF 3-5 still require approval.']
    )
    assert runs.ocr_state(b.R, b.rec)['left'] == 'PDF 3-5 still require approval'
    assert 'PDF 3-5 still require approval' in open(os.path.join(b.R, '_intake', 'intake.md'), encoding='utf-8').read()


def test_approvals_of_different_pages_add_up_and_another_person_may_give_them(book):
    b = book
    b.verdict(pages='1-2')
    v = b.verdict(who='Lee', pages='3-5')
    assert [(x['reviewer'], x['pages']) for x in OP.parts(v)] == [('Lee', '3-5'), ('Kim', '1-2')]
    ok, text = ship(b)
    assert (
        ok is True
        and text.startswith('Approved (')
        and 'Lee' in text
        and 'for PDF 3-5' in text
        and 'Kim' in text
        and 'for PDF 1-2' in text
    )
    assert (
        step(b) is None
        and O.section(b.R)['open_name'] is None
        and '| OK |' in b.status()['row']
        and 'left' not in runs.ocr_state(b.R, b.rec)
    )
    b.again()
    assert ship(b)[0] is True and [x['pages'] for x in OP.parts(verdict(b))] == [
        '3-5',
        '1-2',
    ]  # and stay after the next Finish


def test_a_page_named_twice_belongs_to_the_last_verdict(book):
    b = book
    b.verdict(pages='1-4')
    v = b.verdict(who='Lee', pages='4-5')
    assert [(x['reviewer'], x['pages']) for x in OP.parts(v)] == [('Lee', '4-5'), ('Kim', '1-3')] and ship(b)[0] is True


def test_not_approved_and_sent_take_their_own_pages_only(book):
    b = book
    b.verdict()
    assert ship(b)[0] is True
    v = b.verdict('not approved', who='Lee', pages='3')
    ok, text = ship(b)
    assert (
        ok is False
        and text.startswith('Not Approved (PDF 3, by Lee on ')
        and '). PDF 1-2, 4-5 approved by Kim on ' in text
    )
    assert (
        v['earlier'][0]['pages'] == '1-2, 4-5'
        and OP.approved(v) == {1, 2, 4, 5}
        and '(PDF 3, by Lee on ' in b.status()['row']
        and O.section(b.R)['open_name'] == 'Not Approved'
    )
    b.verdict('sent to a language reader', pages='4', to='Ann')
    ok, text = ship(b)
    assert (
        ok is False and text.startswith('Not Approved (PDF 3, by Lee on ') and 'PDF 4' in text and 'Ann' in text
    )  # a refusal is said first
    b.verdict(pages='3')
    ok, text = ship(b)
    assert ok is False and text.startswith(
        'Waiting for a Language Reader (PDF 4, sent to Ann by Kim on '
    )  # only the sent page is left
    b.verdict(who='Ann', pages='4')
    assert ship(b)[0] is True


def test_the_review_page_counts_the_pages_of_the_verdict_itself(book):
    b = book
    b.verdict(pages='1-2')
    b.verdict('not approved', who='Lee', pages='4')
    x = O.section(b.R)
    assert (
        x['missing'][0] == 'PDF 3, 5 still require approval.' and x['open_name'] == 'Not Completed'
    )  # the refused page has its own line in the verdict: said apart
    assert [(n['pages'], n['verdict'] and (n['verdict']['verdict'], n['verdict']['reviewer'])) for n in x['lines']] == [
        ('1-2', ('approved', 'Kim')),
        ('3, 5', None),
        ('4', ('not approved', 'Lee')),
    ]


def test_an_empty_field_covers_every_page_after_all_of_them(book):
    b = book
    b.verdict(pages='1-2')
    b.verdict('not approved', pages='3')
    v = b.verdict(who='Lee')
    assert 'pages' not in v and 'earlier' not in v and ship(b) == (True, 'Approved (Lee on ' + G.D.day(v['date']) + ')')
    b.verdict('not approved')
    assert verdict(b).get('earlier') is None and ship(b)[1].startswith(
        'Not Approved ('
    )  # and a refusal of every page takes back all


def test_pages_that_require_no_approval_change_nothing(korean, tmp_path):
    b = copy(korean, tmp_path / 'k')
    it = b.intake
    it['ocr']['pages_with_ocr_text'] = [1, 3]
    core.save(b.ij, it)
    r = b.rec
    r['intake'] = it
    core.save(os.path.join(b.R, 'record.json'), r)
    b.verdict(pages='2')
    ok, text = ship(b)
    assert ok is False and 'PDF 1, 3 still require approval' in text
    b.verdict(pages='1-3')
    assert ship(b)[0] is True


def test_a_book_of_one_page(tmp_path):
    b = Book(tmp_path, [WORDS], {}, lang='eng')
    b.first()
    b.verdict(pages='1')
    assert ship(b)[0] is True and O.section(b.R)['missing'] == []
    with pytest.raises(ValueError, match='PDF pages 1 to 1'):
        b.verdict(pages='2')


# ------------------------------------------------------------------ every page, checked on some
def test_every_page_checked_on_some(book):
    b = book
    v = b.verdict(pages='1-2', every_page=True)
    assert v['checked_on'] == '1-2' and 'pages' not in v
    ok, text = ship(b)
    assert (
        ok is True
        and 'for every page, checked on PDF 1-2' in text
        and 'every page, checked on pages 1-2' in b.status()['row']
    )
    with pytest.raises(ValueError, match='goes with the verdict approved'):
        b.verdict('not approved', pages='1', every_page=True)
    b.verdict('not approved', pages='5')
    ok, text = ship(b)
    assert ok is False and verdict(b)['earlier'][0]['pages'] == '1-4'


def test_the_command_line(book):
    b = book
    ok = ('--verdict', 'approved', '--reviewer', 'Kim', '--reason', 'compared')
    r = cli(b, *ok, '--pages', '1-2')
    assert r.returncode == 0 and 'not complete yet: PDF 3-5 still require approval' in r.stdout, r.stderr
    r = cli(b, *ok, '--pages', '1-2', '--every-page')
    assert (
        r.returncode == 0
        and 'every page, checked on pages 1-2' in r.stdout
        and 'not complete' not in r.stdout
        and ship(b)[0] is True
    )


# ------------------------------------------------------------------ how one ends
def test_a_correction_ends_the_approval_of_its_page_only(book):
    b = book
    b.verdict(pages='1-3')
    b.verdict(who='Lee', pages='4-5')
    correct(b, 2, 'viida', 'vida')
    ok, text = ship(b)
    assert ok is False and text.startswith('Not Reviewed (approved by Kim') and 'PDF 2' in text
    assert O.section(b.R)['stands'] == [1, 3, 4, 5]
    b.verdict(who='Ann', pages='2')
    v = verdict(b)
    assert [(x['reviewer'], x['pages']) for x in OP.parts(v)] == [
        ('Ann', '2'),
        ('Lee', '4-5'),
        ('Kim', '1, 3'),
    ] and OP.left(b.intake) == []
    b.again()
    assert ship(b)[0] is True and 'vida' in b.spoken(
        2
    )  # the corrected text is what was approved: the approvals stand in the new PDF


def test_a_correction_on_a_page_without_an_approval_ends_nothing(book):
    b = book
    b.verdict(pages='1-3')
    correct(b, 5, 'viida', 'vida')
    ok, text = ship(b)
    assert (
        verdict(b)['pages'] == '1-3'
        and ok is False
        and text.startswith('Not Completed')
        and 'PDF 4-5 still require approval' in text
    )
    b.verdict(pages='4-5')
    b.again()
    assert ship(b)[0] is True


def test_a_correction_beside_a_not_approved_verdict_takes_the_earlier_approval_of_its_page(book):
    b = book
    b.verdict()
    b.verdict('not approved', pages='3')
    correct(b, 1, 'viida', 'vida')
    v = verdict(b)
    assert (
        v['verdict'] == 'not approved'
        and v['earlier'][0]['pages'] == '2, 4-5'
        and v['ended'][0]['pages'] == [1]
        and 'PDF 1 still requires approval' in ship(b)[1]
    )


@pytest.mark.parametrize('second', ['approved', 'not approved'])
def test_the_card_lists_the_words_changed_since_that_pages_own_approval(book, second):
    """Kim approved PDF 1-3 and Lee named PDF 4-5: a change on PDF 2 is listed on its card, with Kim's name, whatever Lee's verdict was, and until PDF 2 has one again."""
    from test_ocr_words_since import since

    b = book
    b.verdict(pages='1-3')
    b.verdict(second, who='Lee', pages='4-5')
    assert since(b, 2) is None
    correct(b, 2, 'viida', 'vida')
    s = since(b, 2)
    assert (
        O.section(b.R)['since'] == [2]
        and (s['reviewer'], s['words'], s['more']) == ('Kim', [['viida', 'vida']], 0)
        and since(b, 1) is None
    )
    b.verdict(who='Ann', pages='2')
    assert O.section(b.R)['since'] == [] and since(b, 2) is None


def test_the_approval_comes_back_when_its_correction_is_removed_unused(book):
    b = book
    b.verdict(pages='1-3')
    c = correct(b, 2, 'viida', 'vida')
    assert verdict(b) is None
    t = O.Text(b.pdf)
    base = t.flow(2)
    t.close()
    O.record_correction(
        b.R,
        {'page': 2, 'remove': True, 'reviewer': 'Lee', 'mark': O.section(b.R)['corrections'][0]['mark']},
        base,
        via='page',
    )
    v = verdict(b)
    assert (
        v['pages'] == '1-3'
        and b.intake['review']['history'][-1]['returned']['page'] == 2
        and 'PDF 4-5' in ship(b)[1]
        and 'PDF 2' not in ship(b)[1]
    ), c


# ------------------------------------------------------------------ what an approval of some pages asks for
def test_only_the_named_pages_readings_are_asked_about(korean, tmp_path):
    b = copy(korean, tmp_path / 'k')
    b.verdict(drafts=[1], pages='1')  # page 3's reading is not chosen
    b.again()
    assert b.spoken(1) == ' '.join(D1.split()) and 'PDF 2-3 still require approval' in ship(b)[1]
    with pytest.raises(ValueError, match='goes with a verdict on that page'):
        b.verdict(drafts=[1, 3], pages='1')
    b.verdict(pages='2')
    b.verdict(drafts=[3], pages='3')
    v = verdict(b)
    assert v['cjk_drafts'] == [1, 3]
    b.again()
    assert ship(b)[0] is True and b.spoken(3) == ' '.join(OTHER.split()) and b.spoken(1) == ' '.join(D1.split())


def test_i_can_read_is_asked_for_the_named_pages(tmp_path):
    it = {
        'ocr': {},
        'original': {'pages': 9},
        'triage': {'pages': {'ocr-layer': [1, 2, 3, 4]}},
        'ocr_layer_test': {
            'verdict': 'doubtful',
            'pages': [{'page': 1, 'script': 'latin'}, {'page': 3, 'script': 'hangul'}],
        },
    }
    f = {'verdict': 'approved', 'reviewer': 'K', 'reason': 'r'}
    assert O.check({**f, 'pages': '1'}, it, 9)['pages'] == '1'
    for pages in ('3', '1, 3', '', '2'):  # page 2 was not tested, so it doesn't tell its language
        with pytest.raises(ValueError, match='read Korean'):
            O.check({**f, 'pages': pages}, it, 9)
    with pytest.raises(ValueError, match='read Korean'):
        O.check({**f, 'pages': '1', 'every_page': True}, it, 9)  # for every page, all of it is asked


# ------------------------------------------------------------------ verdicts recorded before this rule
def test_an_older_approval_of_some_pages_is_shown_with_the_pages_left(book):
    b = book
    b.verdict(pages='3')
    it, r = b.intake, b.rec
    v = {k: x for k, x in verdict(b).items() if k not in ('covers', 'covers_note', 'earlier')}
    for x in (it, r['intake']):
        x['review'] = {
            'ocr_text_approved': dict(v),
            'history': [{**v, 'pages': '1-2', 'reviewer': 'Lee'}],
        }  # its history is not added up
    for s in r['glance']['ship']:
        if s['what'] == G.SHIP_OCR:
            s.update(ok=True, text='Approved (Kim)')
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), r)
    was = {f: open(os.path.join(b.R, f), 'rb').read() for f in ('record.json', 'review.md')}
    now = next(x for x in H.glance_of(b.R)['ship'] if x['what'] == G.SHIP_OCR)
    assert now['ok'] is False and 'PDF 1-2, 4-5 still require approval' in now['text'], now
    assert all(open(os.path.join(b.R, f), 'rb').read() == x for f, x in was.items())  # shown, never written
    b.verdict()
    assert ship(b)[0] is True
