"""test_ocr_approval_evidence.py: what an approval of the OCR text rests on when part of it is missing, and how it is named (#227). Invented
scanned books (tests/scanbook.py) through the real steps; no model, no OCR, no book content. The verdicts are test actions on invented text,
never an approval of a book.

    python -m pytest tests/test_ocr_approval_evidence.py -q

What is tested: the home page's saved list after an update of the pipeline, at the app's start, after a restart, and when what an answer rests on
changes; an approved result whose record, PDF or session is gone or damaged, before and after the next Finish; approved words and page readings
that another run's AI answer doesn't have; and that no place says "Approved" while the PDF holds text the approval doesn't cover.
"""

import json, os, shutil, subprocess, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from scanbook import PIPE, Book, G, O, core, sha  # noqa: E402
from test_ocr_choices import D1, GOOD, NOISE, OTHER, READ, code, made, waiting  # noqa: E402,F401
from test_ocr_older_approvals import NEW, UNSURE, WORDS, folders, line, older_run, results, rewrite, shown  # noqa: E402,F401
from review import ocrcover as C  # noqa: E402
import report_html as H  # noqa: E402
from webapp import home, pages, runs  # noqa: E402


# ------------------------------------------------------------------ the approved result's record, PDF or session is gone or damaged (review 52 R2)
def lose(b, n, what):
    """What can be left of result n (from 1). record: its PDF and session; cut: the same, with a damaged record; folder: its session alone; all: no more than
    the gap in the numbers of the sessions; cutall: its folder, with a damaged record, and no session. (A damaged session stops every page by itself.)"""
    d = folders(b)[n - 1]
    sid = os.path.basename(d)
    f = os.path.join(b.R, 'reviews', 'sessions', f'{sid}.json')
    rj = os.path.join(d, 'record.json')
    if what == 'record':
        os.remove(rj)
    if what in ('cut', 'cutall'):
        with open(rj, encoding='utf-8') as h:
            raw = h.read()
        with open(rj, 'w', encoding='utf-8') as h:
            h.write(raw[: len(raw) // 2])
    if what in ('folder', 'all'):
        shutil.rmtree(d)
    if what in ('all', 'cutall'):
        os.remove(f)
        os.remove(f.replace('.json', '.workorder.json'))
    if what in ('all', 'cutall'):
        for e in folders(b) + [b.R]:
            p = os.path.join(e, 'record.json')
            try:
                r = core.load(p)
            except ValueError:
                continue
            r['review']['sessions'] = [x for x in r['review'].get('sessions') or [] if x['id'] != sid]
            core.save(p, r)


@pytest.mark.parametrize('name, given', [('word', 1), ('word-same', 1), ('middle', 2)])
@pytest.mark.parametrize('what', ['record', 'cut', 'folder', 'all', 'cutall'])
def test_a_lost_result_is_never_passed_over_for_another(older_run, capsys, name, given, what):
    """The text changed: open while the result's PDF or its session tells so, and also with both gone, by the session after it (56b F1: it started from
    the approved readings, and the current result holds another). The same text: approved; with nothing left that tells, with the note that it could not
    be compared. The next Finish gives the same answer."""
    b = older_run(name, given=given)
    lose(b, given, what)
    ok, text = shown(b, capsys)
    sure = what not in ('all', 'cutall') or name != 'word-same'
    if not sure:
        assert ok and text.startswith('Approved (Kim') and UNSURE in text
    elif name == 'word-same':
        assert (ok, text) == (True, 'Approved (Kim on December 10, 2026)')
    else:
        assert (
            not ok
            and text.startswith('Not Reviewed (approved by Kim')
            and 'text that changed after this approval: PDF 1' in text
        )
    rewrite(b)
    assert (
        shown(b, capsys) == (ok, text)
        and 'covers_note' not in json.dumps([b.intake, b.rec['intake']])
        and (UNSURE in b.status()['row']) is (not sure)
    )
    b.again()
    s = b.status()
    assert s['ship'] is ok and (s['approved'] is None) is (not ok) and (ok and UNSURE in s['text']) is (not sure)


def test_an_approved_reading_whose_result_is_lost_is_asked_for_again(older_run, capsys):
    """Its wording is in no record left, and is never taken from another result."""
    b = older_run('same')
    lose(b, 1, 'all')
    ok, text = shown(b, capsys)
    assert not ok and 'no one has confirmed: PDF 1, PDF 3' in text and O.cjk_checked(b.R, b.intake) == []


def test_a_choice_stays_when_only_the_earlier_pdf_was_cleaned_up(older_run, capsys):
    """The result's record and its session name the same file, so the record is its own and the wording is known."""
    b = older_run('same')
    os.remove(os.path.join(folders(b)[0], b.out))
    ok, text = shown(b, capsys)
    assert ok and O.cjk_checked(b.R, b.intake) == [f'1:{code(D1)}', f'3:{code(OTHER)}']


def test_an_earlier_result_filed_as_the_approved_one_is_not_taken_for_it(older_run, capsys):
    """The session says which file it made."""
    b = older_run('middle', given=2)
    a, d = folders(b)
    for n in ('record.json', b.out):
        shutil.copy2(os.path.join(a, n), os.path.join(d, n))
    assert shown(b, capsys)[0] is False


def test_when_it_cannot_be_worked_out_the_line_says_so(older_run, capsys, monkeypatch):
    """An error while working it out keeps the requirement open, saying so (56b F2: never read as nothing to tell)."""
    b = older_run('word-same')
    monkeypatch.setattr(C, 'moved', lambda *a, **k: (_ for _ in ()).throw(OSError('gone')))
    ok, text = shown(b, capsys)
    assert not ok and text.startswith('Not Reviewed (approved by Kim') and G.UNSURE_WHY['error'] in text
    rewrite(b)
    assert 'covers_note' not in json.dumps([b.intake, b.rec['intake']]) and G.UNSURE not in json.dumps(
        [b.intake, b.rec]
    )


# ------------------------------------------------------------------ approved words and readings carried into another run (review 52 R3)
def words_book(root, reads):
    return Book(
        root,
        [WORDS, GOOD],
        {},
        lang='eng',
        wo={'page_readings': [], 'ocr_words': [{'id': 1, 'text': 'viida', 'reads': reads}] if reads else []},
    )


def into(c, rv):
    it = c.intake
    it['review'] = json.loads(json.dumps(rv))
    core.save(c.ij, it)
    c.first()
    return c


@pytest.fixture(scope='module')
def words_approved(tmp_path_factory):
    b = words_book(tmp_path_factory.mktemp('w'), 'vida')
    b.first()
    b.verdict()
    return b.intake['review']


@pytest.mark.parametrize('reads', [None, 'vīda'])
def test_an_approved_word_missing_in_another_run_ends_the_approval(words_approved, tmp_path, reads):
    c = into(words_book(tmp_path, reads), words_approved)
    for _ in range(2):
        s = c.status()
        assert (
            (reads or 'viida') in c.spoken(1)
            and s['approved'] is None
            and s['ship'] is False
            and 'PDF 1 now holds text that differs from the approved text' in s['text']
            and 'PDF 2' not in s['text']
        )
        c.again()
    c.verdict()
    c.again()
    assert c.status()['ship'] is True and UNSURE not in c.status()['text']


def test_an_approval_that_names_no_words_stays_with_its_note(words_approved, tmp_path):
    """From before the approved text was recorded: nothing tells what it was given for, so that is said."""
    c = into(
        words_book(tmp_path, None),
        {'ocr_text_approved': {k: x for k, x in words_approved['ocr_text_approved'].items() if k not in NEW}},
    )
    for _ in range(2):
        s = c.status()
        assert s['ship'] is True and UNSURE in s['text'] and UNSURE in s['row']
        c.again()


def test_the_same_source_without_any_reading_keeps_the_approval(tmp_path):
    a = words_book(tmp_path / 'a', None)
    a.first()
    a.verdict()
    c = into(words_book(tmp_path / 'c', None), a.intake['review'])
    assert c.status()['ship'] is True and UNSURE not in c.status()['text']


LATE = READ.replace('公園', '公式')


@pytest.mark.parametrize('rd', [{1: D1}, {2: LATE}, {1: OTHER, 2: LATE}])
def test_an_approved_page_reading_missing_in_another_run_ends_the_approval(tmp_path, rd):
    """Page 2's reading was attached without a choice (its lines match the OCR's). Page 1's only waited, and no one chose it: another one, or none, changes nothing there."""
    a = Book(tmp_path / 'a', [NOISE, GOOD], {1: D1, 2: LATE})
    a.first()
    assert '公式' in a.spoken(2)
    a.verdict()
    rv = a.intake['review']
    assert rv['ocr_text_approved']['covers']['unattached'] == [1]
    s = into(Book(tmp_path / 'c', [NOISE, GOOD], rd), rv).status()
    assert s['approved'] is None and 'PDF 2' in s['text'] and 'PDF 1' not in s['text']


# ------------------------------------------------------------------ the home page's saved list after an update of the pipeline (review 52 R1)
def stat_of(x):
    return {r['run'].split('/')[0]: r['status'] for r in x['runs']}


WANT = {'word': 'Not Ready', 'word-same': 'Pending Evaluation'}


@pytest.fixture
def two(older_run, tmp_path):
    for n in WANT:
        older_run(n)
    s = {'runs': str(tmp_path), 'jobs': str(tmp_path / '.app')}
    os.makedirs(s['jobs'])
    return s, os.path.join(s['jobs'], 'home-index.json')


@pytest.mark.parametrize('how', ['index', 'warm'])
def test_the_home_list_is_worked_out_again_after_an_update(two, monkeypatch, how):
    """A list saved by another version shows both books as approved, and none of their files changed since. With one version every row is used again, also
    after a restart."""
    s, f = two
    with monkeypatch.context() as m:
        m.setattr(home, 'code', lambda: 'another version', raising=False)
        m.setattr(C, 'current', lambda R, rec, intake=None: rec)
        assert set(stat_of(home.index(s)).values()) == {'Pending Evaluation'}
    if how == 'warm':
        home.warm(s, wait=True)
        assert {k.split('/')[0]: x['row']['status'] for k, x in core.load(f).items()} == WANT
    assert stat_of(home.index(s)) == WANT
    was = sha(f)
    real = home.row_of
    drawn = []
    monkeypatch.setattr(home, 'row_of', lambda s_, run, *a, **k: (drawn.append(run), real(s_, run, *a, **k))[1])
    assert stat_of(home.index(s)) == WANT
    monkeypatch.setattr(home, '_CODE', None, raising=False)
    home.warm(s, wait=True)
    assert stat_of(home.index(s)) == WANT and drawn == [] and sha(f) == was
    V = os.path.join(s['runs'], 'word', 'run', 'reviews', 'versions')
    os.remove(os.path.join(V, os.listdir(V)[0], 'book_remediated.pdf'))
    home.index(s)
    assert drawn == ['word/run']  # what the answer rests on changed


def test_a_list_saved_by_the_released_version_is_read_again(two):
    """Its rows have the times of the files and nothing else in their keys."""
    s, f = two
    home.index(s)
    x = core.load(f)
    for run, row in x.items():
        mt = lambda *a: home._mt(os.path.join(s['runs'], run, *a))
        row['key'] = (
            [mt(m) for m in home.MARKS + home.HELD_MARKS]
            + [mt('release', m) for m in home.RELEASE]
            + [mt('reviews', 'sessions')]
        )
        row['row']['status'] = 'Ready'
    core.save(f, x)
    assert stat_of(home.index(s)) == WANT


def test_the_version_covers_the_home_pages_own_code():
    with open(home.__file__, encoding='utf-8') as h:
        assert 'pages.code_version()' in h.read()
    assert home.code() == home.code() != pages.code_version()


# ------------------------------------------------------------------ "Approved" only over text that the approval covers (review 52 R4)
def test_the_report_and_the_pages_name_an_open_approval_the_same_way(older_run, capsys):
    b = older_run('word')
    rewrite(b)
    ok, text = shown(b, capsys)
    g = H.glance_of(b.R)
    s = O.section(b.R)
    day = text.split(' on ')[1].split(', but')[0]
    assert (
        not ok
        and any(x['text'] == 'OCR text not reviewed' for x in g['issues'])
        and not any(x['text'].startswith('OCR text not approved') for x in g['issues'])
    )
    assert (
        s['not_covered'] == f'Not Reviewed. The approval by Kim on {day} does not cover all the text in this PDF.'
        and s['current']['verdict'] == 'approved'
    )


def test_an_attachment_that_waits_leaves_the_approval(waiting):
    b = waiting
    b.verdict(drafts=[1, 3])
    g = H.glance_of(b.R)
    ok, text = line(g)
    st = runs.ocr_state(b.R, b.rec)
    assert (
        not ok
        and text.startswith('Approved (Kim on ')
        and 'finish a review of this book to attach them' in text
        and O.section(b.R)['not_covered'] is None
        and (st['missing'], st['changed']) == (True, False)
    )
    assert '| **CHECK** | approved by Kim' in b.status()['row'] and any(
        x['text'] == 'OCR text approved, but a chosen AI reading is not in this PDF' for x in g['issues']
    )


def test_the_review_page_shows_an_open_approval_wherever_it_names_the_verdict():
    """The current verdict, the header, the list of sections and the "Finish review" dialog."""
    with open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8') as h:
        page = h.read()
    assert page.count('OCR.not_covered') >= 4
    from test_dates import js_runner

    run = js_runner()
    if run is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    cut = lambda a, e: page[page.index(a) : page.index(e, page.index(a))]
    js = (
        "var say = typeof console !== 'undefined' && console.log ? console.log.bind(console) : print; const esc = x => String(x), fmtDay = x => x, draftsMissing = () => [], verdictText = v => v ? 'Approved by Kim' : 'Not yet reviewed', VERDICT_LABEL = {approved: 'Approved'}; let OCR;\n"
        + cut('const verdictName', '\n')
        + '\n'
        + cut('function verdictLine(cur)', '\n}\n')
        + '\n}\n'
        + """
      const out = []; for (const n of [null, 'Not Reviewed. The approval by Kim does not cover all the text in this PDF.']) { OCR = {pages: [], missing: [], current: {verdict: 'approved'}, not_covered: n}; out.push([verdictName(OCR.current), verdictLine(OCR.current)]); }
      say(JSON.stringify(out));"""
    )
    r = subprocess.run(run + [js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    (a, la), (n, ln) = json.loads(r.stdout.strip().splitlines()[-1])
    assert (
        a == 'Approved'
        and 'Approved by Kim' in la
        and n == 'Not Reviewed'
        and 'does not cover all the text' in ln
        and 'Approved by' not in ln
    )
