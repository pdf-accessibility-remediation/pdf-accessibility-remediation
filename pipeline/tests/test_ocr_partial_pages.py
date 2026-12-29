"""#227: which pages the OCR text requirement waits for, when an approval names some of them (review of 248)."""

import json, os, sys, time, pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from scanbook import Book, G, O, core
from lib import ocrpages as OP
from webapp import runs

W = [['The', 'harbor', 'viida'], ['was', 'quiet', 'today']]


def setit(b, **k):
    p = os.path.join(b.R, '_intake', 'intake.json')
    it = core.load(p)
    it.update(k)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(it, f, ensure_ascii=False)


def ship(b):
    return G.ocr_line(b.intake, core.load(os.path.join(b.R, 'record.json')) or {})


@pytest.fixture
def marked(tmp_path):
    b = Book(tmp_path, [W] * 4, {}, lang='eng')
    setit(b, ocr={'pages_with_ocr_text': [1, 2], 'mode': 'skip'}, hawaiian_beside_english=[4])
    b.first()
    return b


def test_a_page_intake_marked_is_waited_for(marked):
    marked.verdict(pages='1-2')
    assert (
        OP.left(marked.intake) == [4]
        and ship(marked) == (False, ship(marked)[1])
        and 'PDF 4 still requires approval' in ship(marked)[1]
    )
    marked.verdict(pages='4')
    assert ship(marked)[0]


@pytest.mark.parametrize('verdict,more', [('not approved', {}), ('sent to a language reader', {'to': 'Ann'})])
def test_a_refusal_stays_until_its_page_is_approved(marked, verdict, more):
    marked.verdict()
    marked.verdict(verdict, pages='3', **more)
    marked.verdict(pages='1')
    assert not ship(marked)[0] and 'PDF 3' in ship(marked)[1]  # 3 has no OCR text of its own to approve
    marked.verdict(pages='3')
    assert ship(marked)[0]


def test_nothing_marked_makes_a_book_without_ocr_text_wait():
    assert OP.required({'hawaiian_beside_english': [4]}) == set()


@pytest.mark.parametrize(
    'test,triage,want',
    [
        (
            {'pages': [{'page': 2}, {'page': 4}]},
            {'text': [1, 2, 3, 4, 5]},
            {1, 2, 3, 4, 5},
        ),  # an older intake: the test looked at pages triage calls text
        ({'pages': [{'page': 2}, {'page': 4}]}, {'text': [1, 5], 'ocr-layer': [2, 3, 4]}, {2, 3, 4}),
        ({'pages': [{'page': 2}, {'page': 4}], 'layer_pages': [2, 3, 4]}, {'text': [1, 2, 3, 4, 5]}, {2, 3, 4}),
    ],
)
def test_the_pages_of_a_flagged_layer(test, triage, want):
    assert OP.required({'triage': {'pages': triage}, 'ocr_layer_test': {'verdict': 'unusable', **test}}) == want


@pytest.mark.parametrize('pages', ['abc', '8-6', 'i-v'])
def test_unreadable_pages_approve_none(pages):
    assert OP.approved({'verdict': 'approved', 'pages': pages}) == set()


def test_an_empty_field_approves_every_page():
    assert OP.approved({'verdict': 'approved'}) is None and OP.listed(' ') is None


@pytest.mark.parametrize('typed', ['1–2', '１-２'])
def test_a_dash_or_a_full_width_digit_is_the_same_page(typed):
    assert O.check_pages(typed, 5) == '1-2'


def test_the_run_page_says_what_is_left(marked):
    rec = core.load(os.path.join(marked.R, 'record.json'))
    marked.verdict(pages='1')
    marked.verdict('not approved', pages='2')
    s = runs.ocr_state(marked.R, rec)
    assert (
        s['left'].startswith('PDF 4 still requires approval; PDF 2 not approved by Kim on ')
        and s['name'] == 'Not Completed'
        and runs.ocr_recorded(marked.R).startswith('not approved for page 2 (')
    )


# ------------------------------------------------------------------ every place says the same (review of 248, D4)
from test_ocr_choices import copy, correct  # noqa: E402
from lib import todo  # noqa: E402
from review import ocrcover as C  # noqa: E402
from webapp import home  # noqa: E402
import report_html as H  # noqa: E402


@pytest.fixture(scope='module')
def five(tmp_path_factory):
    b = Book(tmp_path_factory.mktemp('five'), [W] * 5, {}, lang='eng').first()
    time.sleep(1.1)
    return b  # times are kept in seconds: a correction of the result's own second is never given back at once


@pytest.fixture
def book(five, tmp_path):
    return copy(five, tmp_path / 'b')


def places(b):
    """What each place says about the OCR text: {place: words}; the lists under "Needs a person" as (words, pages)."""
    g, s, rec = H.glance_of(b.R), b.status(), b.rec
    now = next(x for x in g['ship'] if x['what'] == G.SHIP_OCR)
    sec = O.section(b.R)
    run = runs.ocr_state(b.R, rec)
    md = open(os.path.join(b.R, '_intake', 'intake.md'), encoding='utf-8').read().split('\n')
    at = md.index('**Needs a person**') if '**Needs a person**' in md else None
    listed = [l.split('. ', 1)[1] for l in md[at + 1 :] if l[:1].isdigit()] if at is not None else []
    count = next(l for l in md if l.startswith('**Needs a person:**'))
    assert int(count.split(':** ')[1].split()[0]) == len(listed), (count, listed)  # intake.md counts what it lists
    batch = next(r for r in H.summary_rows(os.path.dirname(b.R)) if r['name'] == os.path.basename(b.R))
    step = next((x for x in todo.steps(g, C.current(b.R, rec)) if x['name'] == 'OCR Text Approval'), None)
    assert (s['ship'], s['text']) == (now['ok'], now['text']) and home._status_of_record(b.R, rec)[0] == batch[
        'status'
    ]  # the record as stored and as drawn; the home page and the batch
    assert batch['needs'] == g['needs_person']['total'] == len(g['issues'])
    return {
        'ship': now['text'],
        'row': s['row'].split(' | ')[-1].rstrip(' |'),
        'step': step and step['value'],
        'why': step and step['why'],
        'todo': [(x['text'], x.get('pages')) for x in g['issues'] if x['text'].startswith('OCR text')],
        'page': sec['open_name'],
        'missing': sec['missing'],
        'lines': [(l['pages'], (l['verdict'] or {}).get('verdict')) for l in sec['lines']],
        'reset': sec['reset'],
        'run': run.get('name'),
        'left': run.get('left'),
        'job': (runs.ocr_recorded(b.R) or '').split(' (')[0],
        'intake': next(l for l in md if l.startswith('**OCR text reviewed by a person:**')).split(':** ')[1],
        'listed': [l for l in listed if l.startswith('OCR text')],
    }


def one_answer(p, name, finding, pages, listed):
    """Each place gives this state its one name, and the same pages."""
    assert p['ship'].startswith(name) and p['step'] == name and p['run'] == name and (p['page'] == name or p['reset'])
    low = name.lower()
    assert p['row'].startswith(low) and p['intake'].startswith(low) and p['row'] == p['intake']
    assert p['todo'] == [(finding, pages)] and p['listed'] == [f'{finding}: PDF {listed}']


def test_some_approved_some_refused_and_some_open(book):
    book.verdict(pages='1-3')
    assert runs.ocr_recorded(book.R).startswith('approved for pages 1-3 (Kim')
    one_answer(places(book), 'Not Completed', 'OCR text not yet approved on every page', [4, 5], '4–5')
    book.verdict('not approved', who='Lee', pages='5')
    p = places(book)
    one_answer(p, 'Not Completed', 'OCR text not yet approved on every page', [4, 5], '4–5')
    for k in ('ship', 'row', 'why'):
        assert all(
            t in p[k] for t in ('PDF 1-3 approved by Kim', 'PDF 5 not approved by Lee', 'PDF 4 still requires approval')
        ), k
    assert (
        p['lines'] == [('1-3', 'approved'), ('4', None), ('5', 'not approved')]
        and p['missing'] == ['PDF 4 still requires approval.']
        and p['job'] == 'not approved for page 5'
    )
    assert p['left'].startswith('PDF 4 still requires approval; PDF 5 not approved by Lee')


def test_some_approved_and_one_sent_to_a_reader(book):
    book.verdict(pages='1-4')
    book.verdict('sent to a language reader', pages='5', to='Ann')
    p = places(book)
    one_answer(p, 'Waiting for a Language Reader', 'OCR text waiting for a language reader', [5], '5')
    for k in ('ship', 'row'):
        assert (
            'PDF 5, sent to Ann by Kim' in p[k] and 'PDF 1-4 approved by Kim' in p[k] and 'still require' not in p[k]
        ), k
    assert (
        p['lines'] == [('1-4', 'approved'), ('5', 'sent to a language reader')]
        and p['missing'] == []
        and p['left'].startswith('PDF 5 sent to a language reader (Ann)')
    )


def test_all_approved_but_one_that_changed_since(book):
    book.verdict(pages='1-3')
    book.verdict(who='Lee', pages='4-5')
    p = places(book)
    assert (
        p['ship'].startswith('Approved (Kim')
        and p['step'] is None
        and p['todo'] == p['listed'] == []
        and p['left'] is None
        and p['row'].startswith('approved by Lee')
    )
    correct(book, 2, 'viida', 'vida')
    p = places(book)
    one_answer(p, 'Not Reviewed', 'OCR text not reviewed', [2], '2')
    for k in ('ship', 'row', 'why', 'reset'):
        assert 'then a correction of PDF 2 was saved by Lee' in p[k], k
    assert p['left'] == 'PDF 2 still requires approval'


def test_one_person_on_one_day_is_said_once(book):
    for n in '123':
        book.verdict(pages=n)
    book.verdict(pages='4')
    book.verdict(pages='5')
    assert ship(book)[0] and ship(book)[1].count('Kim') == 1


# ------------------------------------------------------------------ a run of the present version, opened by this one
def test_the_to_do_line_of_an_earlier_run_is_worked_out_now(book):
    """The run stored "Approved" for an approval of three pages, with no line about the OCR text under "To-Do"."""
    book.verdict(pages='1-3')
    p = os.path.join(book.R, 'record.json')
    rec = core.load(p)
    g = rec['glance']
    want = [(x['text'], x['pages']) for x in g['issues'] if x['text'].startswith('OCR text')]
    assert want
    g['issues'] = [x for x in g['issues'] if not x['text'].startswith('OCR text')]
    g['needs_person'] = {**g['needs_person'], 'total': len(g['issues'])}
    core.save(p, rec)
    now = H.glance_of(book.R)
    assert [(x['text'], x['pages']) for x in now['issues'] if x['text'].startswith('OCR text')] == want and core.load(
        p
    )['glance']['issues'] == g['issues']  # drawn now, the record as it was


# ------------------------------------------------------------------ an approval that ended without need comes back (D9)
def remove(b, page, who='Ana'):
    O.record_correction(
        b.R,
        {
            'page': page,
            'remove': True,
            'mark': next(c['mark'] for c in O.section(b.R)['corrections'] if c['page'] == page),
            'reviewer': who,
        },
        None,
        via='page',
    )
    return b.intake['review']['ocr_text_approved']


who = lambda v: [(x['verdict'], x['reviewer'], x['pages']) for x in OP.parts(v)]


@pytest.mark.parametrize('refused_first', [True, False])
def test_an_unused_correction_taken_away_beside_a_refusal(book, refused_first):
    """The refusal of PDF 5 is in force when the correction goes, whether it came before or after the correction ended the approval of PDF 2."""
    book.verdict(pages='1-4')
    refuse = lambda: book.verdict('not approved', who='Lee', pages='5')
    if refused_first:
        refuse()
    correct(book, 2, 'viida', 'vida')
    if not refused_first:
        refuse()
    assert 2 in OP.left(book.intake) and '2' not in [
        x['pages'] for x in book.intake['review']['ocr_text_approved'].get('earlier') or []
    ]
    v = remove(book, 2)
    assert (
        OP.left(book.intake) == [5]
        and ('approved', 'Kim', '1-4') in who(v)
        and 'PDF 1-4 approved by Kim' in ship(book)[1]
    )
    (end,) = v['ended']
    assert end['pages'] == [2] and end['returned']['reviewer'] == 'Ana' and C.COVERS not in end
    book.verdict(who='Ann', pages='5')
    book.again()
    assert ship(book)[0]  # and it stands after the next apply


def test_a_page_whose_text_is_again_the_approved_text_beside_a_refusal(book):
    """The result carried the correction, so its removal gives nothing back at once. The next apply writes the approved text again."""
    book.verdict(pages='1-4')
    book.verdict('not approved', who='Lee', pages='5')
    time.sleep(1.1)
    correct(book, 2, 'viida', 'vida')
    book.again()
    assert 'vida' in book.spoken(2)
    remove(book, 2)
    assert OP.left(book.intake) == [2, 5]
    book.again()
    v = book.intake['review']['ocr_text_approved']
    assert (
        'viida' in book.spoken(2)
        and OP.left(book.intake) == [5]
        and ('approved', 'Kim', '1-4') in who(v)
        and v['ended'][-1]['returned']['why'] == 'same text'
    )


def test_a_page_with_another_text_stays_open(book):
    book.verdict(pages='1-4')
    book.verdict('not approved', who='Lee', pages='5')
    correct(book, 2, 'viida', 'vida')
    correct(book, 3, 'quiet', 'quite')
    book.again()
    assert OP.left(book.intake) == [2, 3, 5]
    remove(book, 3)
    book.again()
    assert OP.left(book.intake) == [2, 5] and 'vida' in book.spoken(2)


def test_an_end_without_its_fingerprint_gives_nothing_back(book):
    book.verdict(pages='1-4')
    book.verdict('not approved', who='Lee', pages='5')
    correct(book, 2, 'viida', 'vida')
    it = book.intake
    assert it['review']['ocr_text_approved']['ended'][0].pop(C.COVERS)
    core.save(book.ij, it)
    remove(book, 2)
    assert OP.left(book.intake) == [2, 5]
    book.again()
    assert OP.left(book.intake) == [2, 5]


def test_the_page_can_show_every_page_that_requires_approval(marked):
    assert O.showable_pages(marked.intake) == [1, 2, 4] and set(OP.required(marked.intake)) <= set(
        O.section(marked.R)['showable']
    )
