"""test_ocr_missing.py: OCR Text Approval waits for every AI reading a person chose until the PDF holds it (#227), and a verdict counts only
for what the page showed. Invented scanned books (tests/scanbook.py) through the real steps; no model, no OCR, no book content. The verdicts
are test actions on invented text, never an approval of a book.

    python -m pytest tests/test_ocr_missing.py -q

What is tested: a choice that waits for the next apply, one that can't be attached (a page on which OCR found no words), one attached as any
other page's reading, and one a correction replaces; taking a choice back; a carried run, a failed apply and a result stored by older code; the
To-Do step in the report and in the app; the marks that bind a verdict to the recorded choices and to the list of replaced words; two windows on
one review; the review page's own functions.
"""

import http.client, json, os, subprocess, sys, time
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from ports import serving  # noqa: E402
from scanbook import PIPE, Book, G, O, S, core, quiet, sha  # noqa: E402
from test_ocr_choices import (
    D1,
    D2,
    GOOD,
    LEFT,
    NAMED,
    NOISE,
    OTHER,
    READ,
    attached,
    cli,
    code,
    copy,
    correct,
    made,
    notice,  # noqa: E402,F401
    review,
    said,
    waiting,
    words,
)
from test_dates import js_runner, js_file_cmd  # noqa: E402
from lib import todo, topics  # noqa: E402
from review import server  # noqa: E402


def step(b):
    """The To-Do step of OCR Text Approval as the finished record gives it: (key, session, sentence), or None when the requirement is met."""
    r = b.rec
    s = next((x for x in todo.steps(G.with_release(r['glance'], r), r) if x['name'] == 'OCR Text Approval'), None)
    return s and (s['key'], s['session'], todo.standalone(s))


def held(b, *parts):
    """OCR Text Approval is open and says why, the same in the record, review.md, the review page and the report; returns the text."""
    s = b.status()
    html = (
        open(os.path.join(b.R, 'review.html'), encoding='utf-8')
        .read()
        .replace('&quot;', '"')
        .replace('&#x27;', "'")
        .replace('&#39;', "'")
    )
    assert s['ship'] is False and b.rec['glance']['ready'] is not True and '**CHECK**' in s['row'], s
    for p in parts:
        assert (
            p in s['text'] and p in s['row'] and p.lower() in ' '.join(O.section(b.R)['missing']).lower() and p in html
        ), p
    return s['text']


# ------------------------------------------------------------------ a choice that waits for the next apply
def test_the_step_names_what_waits_and_nothing_it_does_not_know(monkeypatch):
    """Review 10a L9: something else that waits for the next apply (a page's text put back, say) was called an AI reading."""
    g = {'ship': [{'what': 'OCR text approved', 'ok': False, 'text': 'Approved (by Kim)'}]}
    ds = {'stuck': {}, 'waiting': [], 'unconfirmed': [], 'leaving': [], 'asked': []}
    monkeypatch.setattr(todo, 'ocr_missing', lambda *a: ('ocr:finish', {'pages': 'PDF 2'}))
    value = lambda: todo.steps(g, {})[0]['value']
    monkeypatch.setattr(G, 'corrections_waiting', lambda *a: ([], []))
    monkeypatch.setattr(G, 'draft_state', lambda *a: ds)
    assert value() == 'Approved, Change Not in the PDF Yet'
    ds['waiting'] = [2]
    assert value() == 'Approved, AI Reading Not in the PDF Yet'
    monkeypatch.setattr(G, 'corrections_waiting', lambda *a: ([2], []))
    assert value() == 'Approved, Correction Not in the PDF Yet'


def test_a_chosen_reading_holds_the_approval_open_until_the_pdf_has_it(waiting):
    b = waiting
    v = b.verdict(drafts=[1])
    assert v['verdict'] == 'approved' and 'Kaldrin' in b.spoken(1)
    text = held(b, 'an approved AI reading is not in this PDF yet: PDF 1 (finish a review of this book to attach it)')
    assert 'PDF 3' not in text and text.startswith('Approved (Kim')
    assert next(x for x in todo.steps(G.with_release(b.rec['glance'], b.rec), b.rec) if x['key'] == 'ocr:finish')[
        'value'
    ].startswith('Approved, ')  # blind QA #20
    key, _, words_ = step(b)
    assert key == 'ocr:finish' and 'for PDF 1,' in words_ and '"Finish review"' in words_ and 'PDF 3' not in words_
    b.again()
    assert b.spoken(1) == said(D1) and 'Kaldrin' in b.spoken(3)
    s = b.status()
    assert (
        s['ship'] is True
        and '| OK | approved by Kim' in s['row']
        and step(b) is None
        and O.section(b.R)['missing'] == []
    )
    assert b.rec['apply']['cjk_checked'] == [f'1:{code(D1)}']


def test_every_page_that_waits_is_named(waiting):
    b = waiting
    b.verdict(drafts=[1, 3])
    held(b, 'approved AI readings are not in this PDF yet: PDF 1, PDF 3 (finish a review of this book to attach them)')


def test_a_choice_that_waits_can_be_taken_back(waiting):
    b = waiting
    b.verdict(drafts=[1, 3])
    b.verdict(drafts=[b.pick(1, 'leave'), b.pick(3)])
    held(b, 'not in this PDF yet: PDF 3 ')
    b.verdict(drafts=[b.pick(3, 'leave')])
    assert b.status()['ship'] is True and step(b) is None and O.cjk_checked(b.R, b.intake) == []
    b.again()
    assert 'Kaldrin' in b.spoken(1) and b.status()['ship'] is True


def test_a_choice_outlives_the_approval_it_came_with(waiting):
    """A correction on another page ends the approval of the whole text; the chosen reading still waits, and both are said."""
    b = waiting
    b.verdict(drafts=[1])
    correct(b, 2, '公園', '公式')
    s = b.status()
    assert s['approved'] is None and s['ship'] is False
    assert (
        'Not Reviewed' in s['text']
        and 'corrections of the OCR text not in this PDF yet: PDF 2' in s['text']
        and 'an approved AI reading is not in this PDF yet: PDF 1' in s['text']
    )
    assert step(b)[0] == 'ocr:review'  # a verdict is needed, whatever the next apply attaches
    b.verdict()
    assert step(b)[0] == 'ocr:finish' and 'PDF 1, PDF 2' in step(b)[2]  # approved again: the two that wait are one step
    b.again()
    assert b.spoken(1) == said(D1) and '公式으로' in b.spoken(2) and b.status()['ship'] is True


def test_a_correction_takes_the_place_of_a_choice_that_waits(waiting):
    b = waiting
    b.verdict(drafts=[1])
    correct(b, 1, 'Kaldrin', 'Kaldrim')
    assert 'AI reading' not in b.status()['text'].split('not in this PDF yet')[1]
    b.again()
    b.verdict()
    assert 'Kaldrim' in b.spoken(1) and b.status()['ship'] is True


@pytest.mark.parametrize('v', ['not approved', 'sent to a language reader'])
def test_any_other_verdict_ends_the_choices(waiting, v):
    b = waiting
    b.verdict(drafts=[1])
    b.verdict(v)
    s = b.status()
    assert s['ship'] is False and 'AI reading' not in s['text'] and O.cjk_checked(b.R, b.intake) == []


def test_a_failed_apply_leaves_the_approval_open_and_the_step_names_the_session(waiting, monkeypatch):
    b = waiting
    b.verdict(drafts=[1])
    run = S._run
    was = sha(b.pdf_out)
    monkeypatch.setattr(
        S,
        '_run',
        lambda args, *a, **k: (_ for _ in ()).throw(S.Refused('stopped'))
        if args[0] == 'verify.py'
        else run(args, *a, **k),
    )
    with pytest.raises(S.Refused):
        b.again()
    S.mark_pending(b.R, S.session(b.R, '002'))  # as review_workorder.py does when the apply stops
    held(b, 'not in this PDF yet: PDF 1')
    assert sha(b.pdf_out) == was and step(b)[:2] == ('ocr:apply', 2) and '"Apply Session 2"' in step(b)[2]
    monkeypatch.setattr(S, '_run', run)
    monkeypatch.setenv('VERAPDF', 'off')
    S.reapply(b.R, S.session(b.R, '002'), say=quiet)
    assert b.spoken(1) == said(D1) and b.status()['ship'] is True and step(b) is None


def test_a_new_run_with_carried_approvals_waits_for_its_second_apply(attached, tmp_path):
    """A run's first apply attaches no whole-page reading: the approvals that came with the saved intake hold it open until the next one."""
    b = Book(tmp_path / 'new', [NOISE, GOOD, NOISE], {1: D1, 2: READ, 3: OTHER})
    it = b.intake
    it['review'] = review(attached)
    core.save(b.ij, it)
    b.first()
    assert 'Kaldrin' in b.spoken(1)
    held(b, 'not in this PDF yet: PDF 1, PDF 3')
    assert [bool(d['approved']) for d in b.cards] == [True, True]
    b.again()
    assert b.spoken(1) == said(D1) and b.spoken(3) == said(OTHER) and b.status()['ship'] is True


def test_a_result_stored_by_older_code_does_not_stay_approved(waiting):
    """The stored line said Approved; it is worked out again wherever the report is read, and again once the book is refreshed."""
    b = waiting
    b.verdict(drafts=[1])
    r = b.rec
    s = next(x for x in r['glance']['ship'] if x['what'] == G.SHIP_OCR)
    s.update(
        ok=True,
        text='Approved (Kim on December 19, 2026); an approved AI reading is not in this PDF yet: PDF 1 (finish a review of this book to attach it)',
    )
    now = next(x for x in G.with_release(r['glance'], r)['ship'] if x['what'] == G.SHIP_OCR)
    assert now['ok'] is False and now['text'].count('not in this PDF yet: PDF 1') == 1
    rv = r['intake']['review']
    rv[G.READ_OK] = {}
    now = next(x for x in G.with_release(r['glance'], r)['ship'] if x['what'] == G.SHIP_OCR)
    assert (
        now['ok'] is False
        and 'not in this PDF: PDF 1 (choose "Use this reading" or "Leave it out" with a new verdict)' in now['text']
    )  # an older version dropped the choice, and the approval still names it
    v = rv['ocr_text_approved']
    v.pop('cjk_drafts')
    v['covers'].pop('drafts')
    assert (
        next(x for x in G.with_release(r['glance'], r)['ship'] if x['what'] == G.SHIP_OCR)['ok'] is True
    )  # nothing chosen


# ------------------------------------------------------------------ a page on which OCR found no words
@pytest.fixture(scope='module')
def bare_(tmp_path_factory):
    b = Book(tmp_path_factory.mktemp('bare') / 'x', [NOISE, GOOD, []], {1: D1, 2: READ, 3: OTHER})
    return b.first()


@pytest.fixture
def bare(bare_, tmp_path):
    return copy(bare_, tmp_path / 'b')


def older_choice(b, page, text):
    """A choice recorded before such a reading was refused."""
    it, rec = b.intake, b.rec
    for x in (it, rec['intake']):
        x['review'].setdefault(G.READ_OK, {})[str(page)] = [
            {'sha256': code(text), 'reviewer': 'Kim', 'date': '2026-12-18', 'reads': ['Korean']}
        ]
    core.save(b.ij, it)
    core.save(os.path.join(b.R, 'record.json'), rec)


def test_a_reading_with_no_words_to_carry_it_is_refused_with_its_reason(bare):
    b = bare
    c = {d['page']: d['stuck'] for d in b.cards}
    assert c == {1: None, 3: G.NO_OCR_WORDS}
    was = review(b)
    with pytest.raises(ValueError, match="can't be attached, because OCR found no words") as e:
        b.verdict(drafts=[1, 3])
    assert (
        e.value.page
        == 'The AI reading of PDF 3 can\'t be attached, because OCR found no words on the page to attach it to. Choose "Leave it out".'
        and review(b) == was
    )
    b.verdict()
    assert b.status()['ship'] is True  # a reading no one chose never blocks
    b.verdict(drafts=[b.pick(3, 'leave')])
    assert b.status()['ship'] is True


def test_an_older_choice_for_such_a_page_is_not_offered_another_try(bare):
    b = bare
    older_choice(b, 3, OTHER)
    b.verdict(drafts=[1])
    t = held(
        b,
        'that could not be attached: PDF 3 (OCR found no words on the page to attach it to: choose "Leave it out" with a new verdict)',
        'not in this PDF yet: PDF 1 ',
    )
    assert 'wording' not in t
    key, _, text = step(b)
    assert (
        key == 'ocr:leave'
        and "PDF 3 can't be attached, because OCR found no words" in text
        and 'Finish review' not in text
    )
    for _ in range(2):  # another apply changes nothing, and says so
        b.again()
        assert b.spoken(1) == said(D1) and b.spoken(3) == ''
        t = held(b, 'could not be attached: PDF 3')
        assert 'not in this PDF yet' not in t
        d = [
            x
            for x in b.rec['apply']['deferred']
            if x['what'].startswith('Approved AI readings that could not be attached')
        ]
        assert (
            [x['pages'] for x in d] == [[3]]
            and 'found no words' in d[0]['why']
            and topics.for_exec(d[0]['what'], strict=True) == 'OCR and Text'
        )
        assert not any(
            x['what'].startswith('Changed AI readings') for x in b.rec['apply']['deferred']
        )  # not blamed on other wording
    e = G.reading_entry(b.rec, 3)
    assert (
        e['not_attached']
        and e['reading_sha256'] == code(OTHER)
        and not e.get('other_wording')
        and [x['pages'] for x in b.rec['apply']['deferred'] if x['what'].startswith('CJK OCR: needs a person')] == [[3]]
    )
    b.verdict(drafts=[1, b.pick(3, 'leave')])
    assert b.status()['ship'] is True and step(b) is None
    b.again()
    assert b.status()['ship'] is True


def test_the_command_line_says_the_same(bare, waiting):
    ok = ('--verdict', 'approved', '--reviewer', 'Kim', '--reason', 'compared', '--reads', 'Korean')
    r = cli(bare, '--list-readings')
    assert (
        f"3:{code(OTHER)[:12]}  not in this PDF; no choice yet; it can't be attached, because OCR found no words on the page to attach it to"
        in r.stdout
    )
    r = cli(bare, *ok, '--cjk-drafts', f'3:{code(OTHER)[:12]}')
    assert r.returncode and 'found no words' in r.stderr and '--leave-out 3:' in r.stderr
    r = cli(waiting, *ok, '--cjk-drafts', f'1:{code(D1)[:12]}')
    assert r.returncode == 0 and 'not complete yet: an approved AI reading is not in this PDF yet: PDF 1' in r.stdout
    waiting.again()
    r = cli(waiting, *ok, '--cjk-drafts', f'1:{code(D1)[:12]}')
    assert r.returncode == 0 and 'not complete' not in r.stdout


# ------------------------------------------------------------------ the states, from records alone
def rec_of(entry, text=D1, **apply):
    return {
        'written': '2026-12-19T10:00:00',
        'workorder': {'page_readings': [{'page': 1, 'text': text, 'kind': 'cjk'}]},
        'apply': {'page_readings': [{'page': 1, 'kind': 'cjk', **entry}] if entry else [], **apply},
    }


def chose(text=D1, **rv):
    return {
        'review': {
            'ocr_text_approved': {'verdict': 'approved', 'reviewer': 'Kim', 'date': '2026-12-19'},
            G.READ_OK: {'1': [{'sha256': code(text)}]},
            **rv,
        }
    }


@pytest.mark.parametrize(
    'intake, rec, waits, stuck',
    [
        (chose(), rec_of({'draft': True, 'lines': 3}), [1], {}),  # chosen since the last apply
        (
            chose(),
            rec_of({'draft': True, 'lines': 0}),
            [],
            {1: G.NO_OCR_WORDS},
        ),  # an older record, with no mark of its own
        (
            chose(),
            rec_of({'draft': True, 'lines': 3}, cjk_checked=[f'1:{code(D1)}']),
            [],
            {1: G.NOT_PLACED},
        ),  # tried, and left out
        (
            chose(D2),
            rec_of({'draft': True, 'lines': 3}, cjk_checked=[f'1:{code(D1)}']),
            [1],
            {},
        ),  # another wording than the one tried
        (chose(), rec_of({'checked_draft': True, 'lines': 3, 'reading_sha256': code(D1)}), [], {}),  # in the PDF
        (
            chose(D2),
            rec_of({'checked_draft': True, 'lines': 3, 'reading_sha256': code(D1)}),
            [1],
            {},
        ),  # the older wording is in the PDF, the new one isn't
        (
            chose(),
            rec_of({'lines': 3, 'matched': 3}),
            [],
            {},
        ),  # its lines match now: attached as any other page's reading
        (chose(D2), rec_of({'lines': 3, 'matched': 3}), [1], {}),  # another wording is
        (chose(), rec_of(None), [1], {}),  # the page was not reached
        (
            chose(ocr_corrections=[{'page': 1, 'text': 'x'}]),
            rec_of({'draft': True, 'lines': 3}),
            [],
            {},
        ),  # a correction takes its place
        (
            {'review': {'ocr_text_approved': {'verdict': 'approved'}}},
            rec_of({'draft': True, 'lines': 3}),
            [],
            {},
        ),  # no one chose it
        ({}, {}, [], {}),
    ],
)
def test_what_waits_and_what_is_stuck(intake, rec, waits, stuck):
    d = G.draft_state(intake, rec)
    assert (d['waiting'], d['stuck'], d['asked']) == (waits, stuck, [])
    assert bool(G.readings_missing(intake, rec)) == bool(waits or stuck)


PAGED = {
    'verdict': 'approved',
    'reviewer': 'Kim',
    'date': '2026-12-19',
    'recorded': '2026-12-19T09:00:00',
    'reads': ['Korean'],
    'cjk_drafts': [1],
}


@pytest.mark.parametrize(
    'rv, asked',
    [
        ({'ocr_text_approved': PAGED}, [1]),  # approved by its page, before the wording was kept: never promised
        ({'ocr_text_approved': PAGED, G.READ_OK: {}}, [1]),  # looked for, and not proved
        (
            {'ocr_text_approved': {**PAGED, 'cjk_drafts': [], 'covers': {'drafts': {'1': [code(D1)]}}}, G.READ_OK: {}},
            [1],
        ),  # carried over by a later verdict
        ({'ocr_text_approved': PAGED, G.READ_OK: {}, G.READ_LEFT: {'1': [{'sha256': code(D1)}]}}, []),  # left out since
        ({'ocr_text_approved': PAGED, G.READ_OK: {}, G.READ_HISTORY: [{'page': 1, 'why': 'left out'}]}, []),
        (
            {
                'ocr_text_approved': PAGED,
                G.READ_OK: {},
                G.READ_HISTORY: [{'page': 1, 'why': 'left out'}, {'page': 1, 'why': 'wording changed'}],
            },
            [1],
        ),  # the last one counts
        (
            {'ocr_text_approved': PAGED, G.READ_OK: {}, 'ocr_corrections': [{'page': 1, 'text': 'x'}]},
            [],
        ),  # a correction takes its place
        ({'ocr_text_approved': {**PAGED, 'verdict': 'not approved'}, G.READ_OK: {}}, []),
        (
            {
                'ocr_text_approved': None,
                'history': [PAGED],
                'ocr_text_reset': {'approved': {'recorded': PAGED['recorded']}},
                G.READ_OK: {},
            },
            [1],
        ),  # the approval ended for another page
        ({'ocr_text_approved': None, 'history': [PAGED], G.READ_OK: {}}, []),
    ],
)  # nothing says that it was the last word
def test_which_readings_are_asked_about_again(rv, asked):
    it, rec = {'review': rv}, rec_of({'draft': True, 'lines': 3})
    d = G.draft_state(it, rec)
    assert (d['asked'], d['waiting'], d['unconfirmed']) == (asked, [], [])
    assert bool(G.readings_missing(it, rec)) == bool(asked)


def test_more_than_four_pages_are_all_named():
    it = chose()
    it['review'][G.READ_OK] = {str(p): [{'sha256': code(D1)}] for p in range(2, 9)}
    t = G.readings_missing(it, {}, {3: 'iii'})[0]
    assert all(f'PDF {p}' in t for p in range(2, 9)) and 'PDF 3 (printed iii)' in t and ' to PDF' not in t


# ------------------------------------------------------------------ a verdict counts only for what the page showed (F3, F4)
@pytest.mark.parametrize(
    'what',
    [
        lambda b: b.verdict(who='Lee', drafts=[b.pick(1, 'leave'), b.pick(3)]),
        lambda b: b.verdict('not approved', who='Lee'),
        lambda b: b.verdict(who='Lee', drafts=[1, 3]),
        lambda b: correct(b, 2, '公園', '公式'),
    ],
)
def test_a_window_loaded_before_another_ones_recording_is_refused(attached, what):
    b = attached
    old = O.section(b.R)['state']
    picks = [b.pick(1), b.pick(3)]
    what(b)
    was = review(b), b.rec
    with pytest.raises(ValueError, match='changed since') as e:
        b.verdict(drafts=picks, seen=old)
    assert 'Nothing was recorded. Reload the page' in e.value.page and (review(b), b.rec) == was
    b.verdict(drafts=picks, seen=O.section(b.R)['state'])
    assert review(b)['ocr_text_approved']['reviewer'] == 'Kim'


def test_the_mark_belongs_to_the_list_that_was_shown(tmp_path):
    """38 F4: a page loaded while one reading was changed shows no list for it. The change is taken back: that page can't vouch for the list now."""
    b = Book(tmp_path, [NAMED, NAMED], {1: LEFT, 2: LEFT + ' '})
    card = b.card(LEFT + ' ')
    b.choose({card: {'status': 'changed', 'value': LEFT.replace('갔다', '갔지')}})
    old = O.section(b.R)
    assert [r['page'] for r in old['cjk_removed']] == [1] and old['cjk_removed_other'] == [2]
    b.choose({card: {'status': 'approved'}})
    with pytest.raises(ValueError, match='list of replaced words'):
        b.verdict(seen=old['state'])
    now = O.live(b.R)
    assert (
        now['recorded'] == old['recorded']
        and now['state'] != old['state']
        and [r['page'] for r in now['cjk_removed']] == [1, 2]
    )
    b.verdict(seen=now['state'])
    assert set(review(b)['ocr_text_approved']['covers']['replaced']['pages']) == {'1', '2'}
    b.first()
    assert notice(b) is None and len(words(O.section(b.R))) == 2


def test_a_list_not_shown_is_never_said_to_have_been(tmp_path):
    b = Book(tmp_path, [NAMED, NAMED], {1: LEFT, 2: LEFT + ' '})
    b.choose({b.card(LEFT + ' '): {'status': 'changed', 'value': LEFT.replace('갔다', '갔지')}})
    b.verdict()
    assert set(review(b)['ocr_text_approved']['covers']['replaced']['pages']) == {'1'}
    b.first()
    assert notice(b)['pages'] == [2]
    O.record(b.R, {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'compared', 'reads': ['Korean']}, via='page')
    assert review(b)['ocr_text_approved']['covers']['replaced'] == {'from': 'none', 'pages': {}}  # no mark, no list


def serve(b, **k):
    t = serving(
        lambda port: server.serve(b.R, '2026-12-19', port, open_browser=False, run_dir=b.R, lock_held=True, **k)
    )
    port = t.port

    def post(path, body):
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=60)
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

    for _ in range(200):
        try:
            http.client.HTTPConnection('127.0.0.1', port, timeout=1).connect()
            return t, post
        except OSError:
            time.sleep(0.05)
    raise AssertionError('the server did not start')


def test_two_windows_on_one_review(tmp_path):
    """The window that saves gets the list and the mark that belong to it, and its next verdict counts; the other one's is refused."""
    b = Book(tmp_path, [NAMED, NAMED], {1: LEFT, 2: LEFT + ' '})
    card = b.card(LEFT + ' ')
    loaded = O.section(b.R)
    t, post = serve(b)
    keep = lambda at, d: post(
        '/keep', {'reviewer': 'Kim', 'decisions': d, 'additions': [], 'saved_at': f'2026-12-19T10:00:{at:02d}.000Z'}
    )
    v = {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'compared', 'reads': ['Korean']}
    s, k = keep(10, {card: {'status': 'changed', 'value': LEFT.replace('갔다', '갔지')}})
    live = k['ocr_live']
    assert (
        s == 200
        and live['recorded'] == loaded['recorded']
        and live['cjk_removed_other'] == [2]
        and live['state'] != loaded['state']
    )
    s, r = post('/ocr-verdict', {**v, 'seen': loaded['state']})
    assert (
        s == 400 and 'Reload the page' in r['error'] and review(b)['ocr_text_approved'] is None
    )  # the window that didn't save
    s, r = keep(5, {})
    assert s == 200 and r['older'] is True and 'ocr_live' not in r  # an older draft changed nothing: no mark for it
    s, r = post('/ocr-verdict', {**v, 'seen': live['state']})
    assert s == 200 and r['recorded']['covers']['replaced']['pages'].keys() == {'1'}
    s, k = keep(20, {card: {'status': 'changed', 'value': LEFT.replace('갔다', '갔지')}})
    assert k['ocr_live']['recorded'] != loaded['recorded']  # what the other window is told after its own save
    s, r2 = post('/ocr-verdict', {**v, 'seen': r['ocr']['state'], 'reason': 'compared once more'})
    assert s == 200 and r2['recorded']['reason'] == 'compared once more'  # the same window goes on without reloading
    assert post(
        '/finish', {'reviewer': 'Kim', 'decisions': {}, 'additions': [], 'gap_reasons': {}, 'accept_gaps': True}
    )[0] in (200, 400, 409)


# ------------------------------------------------------------------ the review page's own functions, and the app's sentence
PAGE = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()


def js(code_, calls, folder):
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(
        js_file_cmd(
            code_
            + '\n(typeof print === "function" ? print : console.log)(JSON.stringify(['
            + ', '.join(calls)
            + ']));',
            folder,
        ),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


line = lambda s: next(x for x in PAGE.splitlines() if x.startswith(s))
PART = PAGE[PAGE.index('const DRAFTS = () =>') : PAGE.index('// #227: a picture opens larger by itself')]
STUB = (
    'let saved = 0; const OCR_ONLY = false, tc = s => s, png = () => "p", box = () => "", fmtDay = v => v, saveSoon = () => { saved++; }, unplacedBlock = () => "", acrossBlock = () => "", removedBlock = () => "LIST " + JSON.stringify(OCR.cjk_removed || []), scanned = () => "";\n'
    'const els = {ocrLive: {innerHTML: "", querySelectorAll: () => []}, ocrStale: {hidden: true, textContent: ""}}, document = {getElementById: i => els[i]};\n'
    + line('const esc = ')
    + '\n'
)


def test_the_page_offers_no_use_where_it_cant_work_and_says_why(tmp_path):
    d = {
        'page': 3,
        'sha256': 'a' * 64,
        'reading': 'x',
        'attached': False,
        'newer': False,
        'corrected': False,
        'approved': None,
        'left': None,
        'stuck': G.NO_OCR_WORDS,
    }
    kim = {'reviewer': 'A <Tester>', 'date': 'DAY'}
    free, old, plain, waits = js(
        'let OCR = {};\n' + STUB + PART,
        [
            f'draftCard({json.dumps(x)})'
            for x in (d, {**d, 'approved': kim}, {**d, 'stuck': None}, {**d, 'stuck': None, 'approved': kim})
        ],
        tmp_path,
    )
    assert (
        'value="use"' not in free + old
        and 'value="leave"' in free
        and 'OCR found no words on the page' in free
        and 'No choice is required' in free
    )
    assert (
        'Approved by A &lt;Tester&gt;' in old
        and 'Choose <b>Leave it out</b>' in old
        and '<b>Ready to Ship?</b> stays open' in old
        and 'it is attached' not in old
    )
    assert 'value="use"' in plain and 'it is attached at <b>Finish review</b>' in waits


def test_the_page_takes_a_new_list_only_with_its_own_mark(tmp_path):
    part = PART
    start = 'let OCR = {recorded: "r1", state: "s1", cjk_drafts: [], cjk_removed: ["old"]};\n'
    new = '{recorded: "r1", state: "s2", cjk_drafts: [], cjk_removed: ["new"]}'
    other = new.replace('r1', 'r2')
    out = js(
        start + STUB + part,
        [
            f'(ocrLive({new}, OCR), [OCR.state, els.ocrLive.innerHTML, els.ocrStale.hidden, saved])',
            f'(ocrLive({other.replace("s2", "s3")}, OCR), [OCR.state, OCR.cjk_removed[0], els.ocrStale.hidden, els.ocrStale.textContent, saved])',
            f'(els.ocrStale.hidden = true, ocrLive({other}, {{}}), [OCR.state, els.ocrStale.hidden, saved])',
            '(ocrLive(undefined, OCR), OCR.state)',
        ],
        tmp_path,
    )
    assert out[0] == ['s2', 'LIST ["new"]', True, 0]  # taken whole: the list, then its mark
    assert (
        out[1][:3] == ['s2', 'new', False] and 'Reload the page' in out[1][3] and out[1][4] == 0
    )  # another window recorded something: kept as shown, said, and its old mark stays
    assert (
        out[2] == ['s2', True, 1] and out[3] == 's2'
    )  # this window's own verdict came meanwhile: asked again, no false notice
    assert (
        'await settled();' in PAGE
        and PAGE.index('await settled();') < PAGE.index('seen: OCR.state')
        and 'ocrLive(b.ocr_live, was)' in PAGE
    )


@pytest.mark.parametrize(
    'key, fill, session, shown, want',
    [
        (
            'ocr:finish',
            {'pages': 'PDF 1, PDF 3'},
            None,
            {'pp-review': 'Review again from Session 1', 'pp-ocr': 'Review OCR text'},
            'To attach what was approved for PDF 1, PDF 3, select "Review again from Session 1" under "Run Actions", then "Finish review" on the review page.',
        ),
        ('ocr:finish', {'pages': 'PDF 1'}, None, {}, None),
        (
            'ocr:apply',
            {'pages': 'PDF 1'},
            2,
            {'pp-apply': 'Apply Session 2'},
            'To attach what was approved for PDF 1, select "Apply Session 2" under "Run Actions".',
        ),
        (
            'ocr:leave',
            {'pages': 'PDF 3', 'why': G.NO_OCR_WORDS, 'it': 'it'},
            None,
            {'pp-ocr': 'Review OCR text'},
            'The approved AI reading of PDF 3 can\'t be attached, because OCR found no words on the page to attach it to. Select "Review OCR text" under "Run Actions". In its "OCR Text" section, choose "Leave it out" for it, then record "Approved".',
        ),
    ],
)
def test_the_app_names_the_button_it_shows(tmp_path, key, fill, session, shown, want):
    """The app's sentence is made from the report's own: a change of one without the other shows here."""
    panel = open(os.path.join(PIPE, 'webapp', 'panel.js'), encoding='utf-8').read()
    part = panel[
        panel.index('const STEP_LABELS = {') : panel.index('// the panel is drawn while the page is still read')
    ]
    own = todo.standalone({'key': key, 'session': session, 'fill': fill})
    assert own and '{' not in own
    got = js(
        'const SHOWN = '
        + json.dumps(shown)
        + ', $ = id => SHOWN[id] ? {closest: () => null, textContent: SHOWN[id]} : null;\n'
        + part,
        [f'appSentence({json.dumps(key)}, {json.dumps(own)}, [])'],
        tmp_path,
    )[0]
    assert (got or None) == want


def test_the_work_orders_step_has_its_button(tmp_path):
    """Blind QA #21: the step said the same thing three times and pointed to a button in another card."""
    panel = open(os.path.join(PIPE, 'webapp', 'panel.js'), encoding='utf-8').read()
    part = (
        panel[panel.index('const STEP_LABELS = {') : panel.index('// the panel is drawn while the page is still read')]
        + panel[
            panel.index('const STEP_BUTTON = {') : panel.index(
                '// ---------------------------------------------------------------- what the person does'
            )
        ]
    )
    fake = """let SHOWN = {}; const pressed = []; const $ = id => SHOWN[id] ? {closest: () => null, textContent: SHOWN[id], click: () => pressed.push(id)} : null;
const node = () => ({kids: [], append(...x) { this.kids.push(...x); }, addEventListener(k, f) { this.press = f; }, remove() { this.gone = true; }});
const document = {createElement: node}; let made = null; const finding = {hidden: false};
const li = {querySelector: () => made && !made.gone ? made.kids[0] : null, querySelectorAll: () => [finding]};
const step = key => ({dataset: {step: key}, textContent: 'long sentence', closest: () => li, after(x) { made = x; x.kids = []; }});
function run(key, shownNow) { SHOWN = shownNow; made = null; finding.hidden = false; const p = step(key); stepButton(p, []);
  if (made) { made.kids[0].closest = () => made; made.kids[0].press(); } const out = [p.textContent, made && made.kids[0].textContent, finding.hidden, pressed.splice(0)];
  if (made) { SHOWN = {}; stepButton(p, []); out.push(made.gone, finding.hidden); } return out; }
"""
    call = lambda k, s: f'run({json.dumps(k)}, {json.dumps(s)})'
    got = js(
        fake + part,
        [
            call('wo:review', {'pp-review': 'Review again from Session 1'}),
            call('wo:apply', {'pp-apply': 'Apply Session 2'}),
            call('wo:review', {}),
            call('eval:do', {'pp-review': 'Review again from Session 1'}),
        ],
        tmp_path,
    )
    assert got == [
        [
            'Then select "Finish review" on the review page.',
            'Review again from Session 1',
            True,
            ['pp-review'],
            True,
            False,
        ],
        ['', 'Apply Session 2', True, ['pp-apply'], True, False],
        ['long sentence', None, False, []],
        ['long sentence', None, False, []],
    ]


@pytest.mark.parametrize(
    'results, want',
    [
        (None, 'Complete evaluation'),
        ({'parts': []}, 'Complete evaluation'),
        ({'parts': [{'done': True}, {'done': False}]}, 'Complete evaluation'),
        ({'parts': [{'done': True}, {'done': True}]}, 'View or update evaluation'),
    ],
)
def test_the_evaluation_button_says_when_nothing_is_left(tmp_path, results, want):
    panel = open(os.path.join(PIPE, 'webapp', 'panel.js'), encoding='utf-8').read()
    part = panel[panel.index('function evalLabel(') : panel.index('function stripBlock(')]
    assert js(part, [f'evalLabel({json.dumps({"results": results})})'], tmp_path) == [want]
