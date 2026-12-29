"""test_handedit_ocr.py: what an edited copy ("Bring back an edited PDF", handedit.py import) takes over about the OCR text from the run it came from
(#224). Invented scanned books (tests/scanbook.py) through the real steps; no model, no OCR, no book content. The verdicts are test actions on
invented text, never an approval of a book.

    python -m pytest tests/test_handedit_ocr.py -q

What is tested: the requirement is there with nothing approved, with some pages approved and with all; an approval stays for the pages the edit left
alone and ends for one whose text it changed, also after the next apply; "Not Approved" and "Sent to a Language Reader" stay; pages removed or added;
a layer the test doubted; a copy of a copy; a book without OCR text; a correction saved after the earlier run's last apply, and an AI reading; a copy
made before this rule, with its earlier run and without it; a page whose picture was replaced or only saved again, or whose tags got other spoken text;
a scan the edit adds; an original tagged by hand; an earlier run that can't be read; tags of a page that was removed."""

import io, json, os, random, shutil, subprocess, sys
import pikepdf, pytest
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import scanbook  # noqa: E402
from scanbook import Book, G, O, core, layer  # noqa: E402
from test_handedit import parent_run, sh, swap_image  # noqa: E402
from test_ocr_choices import D1, GOOD, NOISE, OTHER, READ, copy, correct  # noqa: E402
from test_ocr_partial_approval import WORDS, ship, verdict  # noqa: E402
from lib import ocrpages as OP  # noqa: E402
from review import editedocr, ocrcover as C  # noqa: E402
from webapp import runs  # noqa: E402


@pytest.fixture(scope='module')
def finished(tmp_path_factory):
    b = Book(
        tmp_path_factory.mktemp('english'),
        [[*WORDS, [w, 'came', 'later']] for w in ('One', 'Second', 'Third', 'Fourth', 'Fifth')],
        {},
        lang='eng',
    )
    return b.first()  # pages that differ, as a book's do: the page map goes by their text


@pytest.fixture
def book(finished, tmp_path):
    return copy(finished, tmp_path / 'b')


def edit(src, dst, change=(), remove=(), blank=False, title='Edited by hand'):
    """The finished PDF as a person saves it again: on the pages in `change` the first word is written twice, the ones in `remove` are gone, blank: an empty page in front."""
    with pikepdf.open(src) as pdf:
        for n in change:
            fx = pdf.pages[n - 1].Resources.XObject.OCR
            ops = list(pikepdf.parse_content_stream(fx))
            tj = [k for k, x in enumerate(ops) if str(x.operator) == 'Tj']
            ops[tj[1]] = pikepdf.ContentStreamInstruction(ops[tj[0]].operands, ops[tj[1]].operator)
            fx.write(pikepdf.unparse_content_stream(ops))
        if remove:  # with their tags, as an editing program does
            gone = {pdf.pages[n - 1].objgen for n in remove}
            doc = pdf.Root.StructTreeRoot.K[0]
            doc.K = pikepdf.Array([e for e in doc.K if e.get('/Pg') is None or e.Pg.objgen not in gone])
            for n in sorted(remove, reverse=True):
                del pdf.pages[n - 1]
        if blank:
            pdf.pages.insert(
                0,
                pikepdf.Page(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.Page, MediaBox=[0, 0, 1600, 792], Contents=pikepdf.Stream(pdf, b' ')
                    )
                ),
            )
        pdf.docinfo['/Title'] = title
        pdf.save(dst)
    return str(dst)


def of(R):
    """The copy's run folder as a Book, for its verdicts and its re-apply."""
    n = object.__new__(Book)
    n.R = R
    n.pdf = C.source_of(R)
    return n


def bring(b, edited, label='x', to='pipeline', **k):
    """The import and the run after it. to pipeline: straight through, without a review stop (no AI request either way)."""
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            b.R,
            edited,
            '--by',
            'Pat',
            '--note',
            'n',
            '--label',
            label,
            *(['--no-run'] if to == 'pipeline' else []),
        ],
        **k,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    R = os.path.join(os.path.dirname(b.R), label)
    if to == 'pipeline':
        r = sh(['bash', 'run_api.sh', of(R).pdf, 'book', label], RUN_DIR=R, OUT=Book.out, DECIDE='none', **k)
        assert r.returncode == 0, r.stdout + r.stderr
    return of(R)


def pages(b):
    return [(x['verdict'], x['reviewer'], x.get('pages')) for x in OP.parts(verdict(b))]


def older(c):
    """The copy as a run from before this rule left it: its intake says nothing about OCR text."""
    for path, at in ((c.ij, lambda x: x), (os.path.join(c.R, 'record.json'), lambda x: x['intake'])):
        d = core.load(path)
        it = at(d)
        for k in editedocr.BLOCKS:
            it.pop(k, None)
        it['review'] = {'ocr_text_approved': None}
        core.save(path, d)
    return c


# ------------------------------------------------------------------ what is approved
def test_nothing_approved_there_is_asked_for_here(book, tmp_path):
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf', change=[2]))
    ok, text = ship(c)
    assert (
        ok is False
        and text.startswith('Not Reviewed')
        and OP.required(c.intake) == {1, 2, 3, 4, 5}
        and '**CHECK**' in c.status()['row']
        and c.rec['glance']['ready'] is not True
    )
    assert (
        runs.ocr_state(c.R, c.rec)['needed']
        and O.section(c.R)['requires'] == [1, 2, 3, 4, 5]
        and 'not reviewed' in open(os.path.join(c.R, '_intake', 'intake.md'), encoding='utf-8').read()
    )
    c.verdict()
    assert ship(c)[0] is True


def test_approvals_stay_for_their_pages_with_name_and_day(book, tmp_path):
    book.verdict(pages='1-2')
    book.verdict('sent to a language reader', who='Lee', pages='3', to='Ann')
    book.verdict('not approved', who='Lee', pages='4')
    was = verdict(book)
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf'))
    assert pages(c) == pages(book) and [(x['date'], x['recorded']) for x in OP.parts(verdict(c))] == [
        (x['date'], x['recorded']) for x in OP.parts(was)
    ]
    assert ship(c) == ship(book) and O.section(c.R)['requires'] == [1, 2, 3, 4, 5]
    c.verdict(who='Ann', pages='3-5')
    assert ship(c)[0] is True


def test_all_approved_and_one_page_changed(book, tmp_path):
    book.verdict()
    same = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf'), 'same')
    assert ship(same)[0] is True and 'pages' not in verdict(same) and '| OK |' in same.status()['row']
    c = bring(book, edit(book.pdf_out, tmp_path / 'f.pdf', change=[2]), 'changed')
    ok, text = ship(c)
    assert (
        ok is False
        and 'PDF 2 now holds text or pictures that the edit changed' in text
        and O.section(c.R)['stands'] == [1, 3, 4, 5]
        and OP.waiting(c.intake) == [2]
    )
    c.again()
    assert ship(c)[0] is False and OP.waiting(c.intake) == [
        2
    ]  # an apply that leaves the page as the edit made it gives nothing back
    c.verdict(who='Lee', pages='2')
    assert ship(c)[0] is True
    c.again()
    assert ship(c)[0] is True and OP.waiting(c.intake) == []


def test_a_refusal_of_a_changed_page_does_not_stay(book, tmp_path):
    book.verdict(pages='1-3')
    book.verdict('not approved', who='Lee', pages='4-5')
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf', change=[2, 5]))
    assert ship(c)[0] is False
    assert OP.waiting(c.intake) == [2, 4, 5] and [(p, x['reviewer']) for p, x in OP.answered(verdict(c)).items()] == [
        (4, 'Lee')
    ]
    c.again()
    assert OP.waiting(c.intake) == [2, 4, 5]


# ------------------------------------------------------------------ which pages
def test_a_page_removed_and_one_added(book, tmp_path):
    book.verdict(pages='1-4')
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf', remove=[2], blank=True))
    assert c.intake['taken_over']['pages'] == [1, 2, 3, 4, 5]
    assert (
        O.section(c.R)['stands'] == [2, 3, 4] and OP.waiting(c.intake) == [1, 5] and ship(c)[0] is False
    )  # 1, 3, 4 are now 2-4; 1 is new, 5 was open
    c.verdict(who='Lee', pages='1, 5')
    assert ship(c)[0] is True


def test_a_layer_the_test_doubted(book, tmp_path):
    for path, at in ((book.ij, lambda x: x), (os.path.join(book.R, 'record.json'), lambda x: x['intake'])):
        d = core.load(path)
        it = at(d)
        it.pop('ocr')
        it.update(
            ocr_layer_test={
                'verdict': 'doubtful',
                'median_cer': 0.08,
                'scored': 1,
                'pages': [{'page': 3, 'cer': 0.08}],
                'layer_pages': [2, 3, 4, 5],
            }
        )
        core.save(path, d)
    book.verdict(pages='2-3')
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf', remove=[1]))
    ok, text = ship(c)
    assert OP.required(c.intake) == {1, 2, 3, 4} and ok is False
    assert 'PDF 1-2 approved by Kim' in text and OP.waiting(c.intake) == [3, 4] and '**CHECK**' in c.status()['row']


def test_a_copy_of_a_copy(book, tmp_path):
    book.verdict()
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf', change=[2]))
    d = bring(c, edit(c.pdf_out, tmp_path / 'f.pdf', change=[4], title='Twice'), 'y')
    assert ship(d)[0] is False and OP.waiting(d.intake) == [2, 4] and O.section(d.R)['stands'] == [1, 3, 5]


def test_a_book_without_ocr_text_is_not_asked(tmp_path):
    src, P = parent_run(tmp_path)
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            swap_image(
                os.path.join(P, core.load(os.path.join(P, 'record.json'))['document']['output']),
                tmp_path / 'e.pdf',
                word=True,
            ),
            '--by',
            'Pat',
            '--note',
            'n',
            '--label',
            'x',
            '--no-run',
        ]
    )
    assert r.returncode == 0, r.stderr
    R = os.path.join(os.path.dirname(P), 'x')
    r = sh(['bash', 'run_api.sh', of(R).pdf, 'book', 'x'], RUN_DIR=R, DECIDE='none')
    assert r.returncode == 0, r.stdout + r.stderr
    s = next(x for x in core.load(os.path.join(R, 'record.json'))['glance']['ship'] if x['what'] == G.SHIP_OCR)
    assert s['text'].startswith('Not Applicable') and O.section(R) is None and not runs.ocr_state(R)['needed']


# ------------------------------------------------------------------ readings and corrections
def test_a_correction_saved_after_the_last_apply_keeps_its_page_open(book, tmp_path):
    book.verdict()
    correct(book, 3, 'viida', 'vida')
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf'))
    assert OP.waiting(c.intake) == [3] and ship(c)[0] is False  # the edited PDF doesn't hold it
    book.again()
    book.verdict(who='Lee', pages='3')
    d = bring(book, edit(book.pdf_out, tmp_path / 'f.pdf'), 'y')
    assert ship(book)[0] is True and ship(d)[0] is True and 'vida' in d.spoken(3)


def test_ai_readings_count_as_they_did(tmp_path):
    b = Book(tmp_path, [NOISE, GOOD, NOISE], {1: D1, 2: READ, 3: OTHER})
    b.first()
    b.verdict(drafts=[1], pages='1')
    b.verdict(pages='2')
    assert OP.waiting(bring(b, edit(b.pdf_out, tmp_path / 'e.pdf')).intake) == [
        1,
        3,
    ]  # 1: approved, and not in the PDF that was edited; 3: never approved
    b.again()
    c = bring(b, edit(b.pdf_out, tmp_path / 'f.pdf'), 'y')
    assert (
        O.section(c.R)['stands'] == O.section(b.R)['stands']
        and OP.waiting(c.intake) == OP.waiting(b.intake)
        and ship(c)[0] is False
    )
    c.verdict(pages='1-3')
    assert ship(c)[0] is True


# ------------------------------------------------------------------ the review stop, and copies from before
def test_the_first_review_shows_it_and_its_verdict_reaches_the_result(book, tmp_path):
    book.verdict(pages='1-3')
    c = bring(book, edit(book.pdf_out, tmp_path / 'e.pdf'), to='review', INTAKE='off')
    x = O.section(c.R)
    assert x['requires'] == [1, 2, 3, 4, 5] and x['stands'] == [1, 2, 3]
    c.verdict(who='Lee', pages='4-5')
    c.first()
    assert ship(c)[0] is True and pages(c) == [('approved', 'Lee', '4-5'), ('approved', 'Kim', '1-3')]


def test_an_older_copy_is_worked_out_from_its_earlier_run(book, tmp_path):
    book.verdict(pages='1-3')
    c = older(bring(book, edit(book.pdf_out, tmp_path / 'e.pdf', change=[2])))
    before = open(c.ij).read()
    now = C.current(c.R, c.rec, c.intake)['intake']
    assert (
        OP.required(now) == {1, 2, 3, 4, 5}
        and OP.waiting(now) == [2, 4, 5]
        and runs.ocr_state(c.R, c.rec)['needed']
        and O.section(c.R)['stands'] == [1, 3]
        and open(c.ij).read() == before
    )
    c.verdict(who='Lee', pages='2, 4')
    ok, text = ship(c)
    assert ok is False and OP.waiting(c.intake) == [5] == OP.waiting(c.rec['intake'])
    c.again()
    assert OP.waiting(c.intake) == [5] and ship(c)[0] is False


def test_the_app_shows_an_older_copys_approval_in_its_reports(book, tmp_path):
    from webapp import pages as PG

    book.verdict()
    c = older(bring(book, edit(book.pdf_out, tmp_path / 'e.pdf')))
    J = str(tmp_path / 'app')
    md = '## Overview\n\n- ✓ OCR Text Approval: Not Applicable\n\nAutomated checks are evidence, not legal sign-off.\n'
    assert (
        'OCR Text Approval: Approved' in PG.overview(c.R, md)
        and 'Not Applicable' not in PG.overview(c.R, md)
        and PG.overview(book.R, md) == md
    )  # an ordinary run's is shown as stored
    was = PG.page(c.R, J)
    assert was and 'not approved by Lee' not in was
    book.verdict('not approved', who='Lee', pages='3')
    now = PG.page(c.R, J)
    assert 'PDF 3, by Lee' in now or 'not approved by Lee' in now  # drawn again: the earlier run's verdicts changed


def test_an_older_copy_applied_again_stores_it(book, tmp_path):
    book.verdict()
    c = older(bring(book, edit(book.pdf_out, tmp_path / 'e.pdf', change=[2])))
    c.again()
    assert ship(c)[0] is False and OP.waiting(c.intake) == [2] == OP.waiting(c.rec['intake'])


def test_an_older_copy_whose_earlier_run_is_gone_cant_be_checked(book, tmp_path):
    book.verdict()
    c = older(bring(book, edit(book.pdf_out, tmp_path / 'e.pdf')))
    shutil.rmtree(book.R)
    now = C.current(c.R, c.rec, c.intake)['intake']
    assert OP.waiting(now) == [1, 2, 3, 4, 5] and 'no longer there' in G.ocr_layer_finding(now)
    c.again()
    ok, text = ship(c)
    assert ok is False and "can't be checked" in json.dumps(c.rec['sections'], ensure_ascii=False)
    c.verdict()
    assert ship(c)[0] is True


# ------------------------------------------------------------------ pictures, spoken text on tags, scans the edit adds
def scanned(path, lines):
    """scanbook's book with a picture of its own under the text of each page."""
    layer(path, lines)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for n, p in enumerate(pdf.pages):
            p.Resources.XObject.Scan = picture(pdf, n)
            p.Contents = pikepdf.Stream(pdf, b'/Artifact BMC q 1600 0 0 792 0 0 cm /Scan Do Q EMC\nq /OCR Do Q\n')
        pdf.save(path, deterministic_id=True)
    return path


def picture(pdf, seed):
    im = Image.new('L', (1600, 792), 255)
    d = ImageDraw.Draw(im)
    r = random.Random(seed)
    for _ in range(60):
        x, y = r.randrange(1500), r.randrange(760)
        d.rectangle((x, y, x + 60, y + 14), fill=0)
    return pdf.make_indirect(
        pikepdf.Stream(
            pdf,
            im.tobytes(),
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Image,
            Width=1600,
            Height=792,
            ColorSpace=pikepdf.Name.DeviceGray,
            BitsPerComponent=8,
        )
    )


def scans(monkeypatch, root, ocr=(1, 2, 3)):
    """A finished book of three scanned pages; ocr: the pages intake added OCR text to."""
    monkeypatch.setattr(scanbook, 'layer', scanned)
    b = Book(root, [[*WORDS, [w, 'came', 'later']] for w in ('One', 'Second', 'Third')], {}, lang='eng')
    it = b.intake
    if ocr:
        it['ocr']['pages_with_ocr_text'] = list(ocr)
    else:
        it.pop('ocr')
    core.save(b.ij, it)
    return b.first()


def with_page(b, dst, tmp_path, instead=None):
    """The finished PDF with another scan at its end, or in the place of a page."""
    with (
        pikepdf.open(b.pdf_out) as pdf,
        pikepdf.open(
            scanned(str(tmp_path / 'other.pdf'), [[['Quite', 'different', 'words'], ['nothing', 'like', 'before']]])
        ) as o,
    ):
        del o.Root.StructTreeRoot
        at = len(pdf.pages)
        if instead:
            gone = pdf.pages[instead - 1].objgen
            doc = pdf.Root.StructTreeRoot.K[0]
            doc.K = pikepdf.Array([e for e in doc.K if e.Pg.objgen != gone])
            at = instead - 1
            del pdf.pages[at]
        pdf.pages.insert(at, o.pages[0])
        pdf.save(dst)
    return str(dst)


def test_a_page_whose_picture_was_replaced_is_open_and_a_saved_again_one_is_not(monkeypatch, tmp_path):
    b = scans(monkeypatch, tmp_path / 'o')
    b.verdict()
    with pikepdf.open(b.pdf_out) as pdf:
        for p in pdf.pages:  # as an editing program compresses them
            x = p.Resources.XObject.Scan
            f = io.BytesIO()
            pikepdf.PdfImage(x).as_pil_image().resize((800, 396)).save(f, 'JPEG', quality=50)
            x.write(f.getvalue(), filter=pikepdf.Name.DCTDecode)
            x.Width, x.Height = 800, 396
        pdf.save(tmp_path / 'small.pdf')
        pdf.pages[1].Resources.XObject.Scan = picture(pdf, 9)
        pdf.save(tmp_path / 'other.pdf')
    c = bring(b, str(tmp_path / 'small.pdf'), 'small')
    assert ship(c)[0] is True and OP.waiting(c.intake) == []
    c = bring(b, str(tmp_path / 'other.pdf'), 'other')
    ok, text = ship(c)
    assert (
        ok is False and 'PDF 2 now holds text or pictures that the edit changed' in text and OP.waiting(c.intake) == [2]
    )
    c.again()
    assert ship(c)[0] is False and OP.waiting(c.intake) == [2]


def test_a_page_whose_tags_got_other_spoken_text_is_open(book, tmp_path):
    book.verdict()
    with pikepdf.open(book.pdf_out) as pdf:
        pdf.Root.StructTreeRoot.K[0].K[2].ActualText = pikepdf.String('typed by hand')
        pdf.save(tmp_path / 'e.pdf')
    c = bring(book, str(tmp_path / 'e.pdf'))
    assert ship(c)[0] is False and OP.waiting(c.intake) == [3]


def test_a_scan_in_the_place_of_the_only_ocr_page_is_asked_for(monkeypatch, tmp_path):
    b = scans(monkeypatch, tmp_path / 'o', ocr=[2])
    b.verdict()
    c = bring(b, with_page(b, tmp_path / 'e.pdf', tmp_path, instead=2))
    assert ship(c)[0] is False and OP.waiting(c.intake) == [2] and runs.ocr_state(c.R, c.rec)['needed']
    c.verdict()
    assert ship(c)[0] is True


def test_a_scan_added_to_a_book_without_ocr_text_is_asked_for_and_a_plain_page_is_not(monkeypatch, tmp_path):
    b = scans(monkeypatch, tmp_path / 'o', ocr=())
    c = bring(b, with_page(b, tmp_path / 'e.pdf', tmp_path))
    assert ship(c)[0] is False and OP.required(c.intake) == {4}
    c = bring(b, edit(b.pdf_out, tmp_path / 'f.pdf', blank=True), 'plain')
    assert ship(c)[1].startswith('Not Applicable') and OP.required(c.intake) == set()


def test_an_original_tagged_by_hand_keeps_the_requirement(book, tmp_path):
    p = os.path.join(book.R, 'record.json')
    d = core.load(p)
    d['document']['sha256'] = scanbook.sha(book.pdf)
    core.save(p, d)
    book.verdict()
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            book.R,
            edit(book.pdf, tmp_path / 'e.pdf', change=[2]),
            '--by',
            'Pat',
            '--note',
            'n',
            '--label',
            'x',
            '--no-run',
            '--base',
            'original',
            '--base-pdf',
            book.pdf,
        ]
    )
    assert r.returncode == 0, r.stdout + r.stderr
    c = of(os.path.join(os.path.dirname(book.R), 'x'))
    r = sh(['bash', 'run_api.sh', c.pdf, 'book', 'x'], RUN_DIR=c.R, OUT=Book.out, DECIDE='none')
    assert r.returncode == 0, r.stdout + r.stderr
    assert ship(c)[0] is False and OP.waiting(c.intake) == [2]


# ------------------------------------------------------------------ what can't be read
def test_an_earlier_run_with_a_damaged_record_cant_be_checked(book, tmp_path):
    book.verdict()
    c = older(bring(book, edit(book.pdf_out, tmp_path / 'e.pdf')))
    open(os.path.join(book.R, 'record.json'), 'w').write('{"docum')
    now = C.current(c.R, c.rec, c.intake)['intake']
    assert OP.waiting(now) == [1, 2, 3, 4, 5] and now['taken_over']['gone']


def test_the_scanned_pages_of_a_book_that_is_mostly_text_are_asked_for_without_its_earlier_run(monkeypatch, tmp_path):
    b = scans(monkeypatch, tmp_path / 'o', ocr=[2])
    c = older(bring(b, edit(b.pdf_out, tmp_path / 'e.pdf')))
    shutil.rmtree(b.R)
    monkeypatch.setattr('lib.langfilter.is_ocr_book', lambda **k: False)
    monkeypatch.setattr(
        'intake.page_inventory', lambda p: {'kind': 'ocr-layer' if p.index == 1 else 'text'}
    )  # what the digest and intake say of such a book
    now = C.current(c.R, c.rec, c.intake)['intake']
    assert OP.waiting(now) == [2] and now['taken_over']['gone']


def test_tags_of_a_removed_page_stop_the_run_with_the_reason(book, tmp_path):
    with pikepdf.open(book.pdf_out) as pdf:
        del pdf.pages[1]
        pdf.save(tmp_path / 'e.pdf')
    r = subprocess.run(
        [sys.executable, 'audit.py', str(tmp_path / 'e.pdf'), str(tmp_path / 'a')],
        cwd=scanbook.PIPE,
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
    )
    assert (
        r.returncode == 3
        and 'audit: stopped: the tags point to a page that is no longer in the PDF' in r.stderr
        and 'Traceback' not in r.stderr
    )
