"""B1.1 (#227): scanned pages whose OCR text intake did not keep: the text is saved, a person decides page by page, and what is asked for goes back on the
page before apply.py reads its input. Invented pages only; no OCR and no model."""

import json, os, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scanbook as SB
from scanbook import Book, core, O, G, S, sha
from lib import notextflags, ocrpages as OP, prepinput, release
from review import ocrcover
import pdfplumber

N, D = pikepdf.Name, pikepdf.Dictionary
FULL = [['alpha', 'beta', 'gamma', 'delta', 'epsilon', 'zeta', 'eta'], ['theta', 'iota', 'kappa']]
TITLE = [['Part', 'One'], ['The', 'Harbor']]
BODY = [
    ['one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight'],
    ['nine', 'ten', 'eleven', 'twelve', 'more', 'words', 'here'],
    ['end', 'now'],
    ['another', 'line', 'starts', 'a', 'paragraph'],
]


def drop(path, ocr, pages):
    """What intake leaves: these pages of an OCR'd book as pictures (one image, one Figure), their text only in the file it read them from (ocr)."""
    with pikepdf.open(path) as p:
        for n in pages:
            pg = p.pages[n - 1].obj
            pg.Resources.XObject = D({'/OCR-t': pg.Resources.XObject['/OCR']})
            pg.Contents = p.make_stream(b'q /OCR-t Do Q\n')
        p.save(ocr)
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        st = p.Root.StructTreeRoot
        doc = st.K[0]
        for n in pages:
            im = p.make_stream(bytes(range(256)) * 12)
            im.Type, im.Subtype, im.Width, im.Height, im.ColorSpace, im.BitsPerComponent = (
                N.XObject,
                N.Image,
                64,
                48,
                N.DeviceGray,
                8,
            )
            pg = p.pages[n - 1].obj
            pg.Resources = D(XObject=D(Im=im))
            pg.Contents = p.make_stream(b'q 1600 0 0 792 0 0 cm /Figure <</MCID 0>> BDC /Im Do EMC Q')
            e = doc.K[n - 1]
            e.S = N.Figure
            e.K = 0
            nums = st.ParentTree.Nums
            at = [i for i in range(0, len(nums), 2) if int(nums[i]) == 2 * (n - 1) + 1][0]
            nums[at] = 2 * (n - 1)
            nums[at + 1] = pikepdf.Array([e])
        rows = sorted(
            ((int(st.ParentTree.Nums[i]), st.ParentTree.Nums[i + 1]) for i in range(0, len(st.ParentTree.Nums), 2)),
            key=lambda x: x[0],
        )
        st.ParentTree.Nums = pikepdf.Array([v for r in rows for v in r])
        p.save(path, deterministic_id=True)


class Scans(Book):
    """A finished-by-intake book: 'dropped' pages have saved text only."""

    def __init__(b, root, pages, dropped, alt=None, save=True, cjk=0, wo=None, blank=()):
        made = SB.layer

        def layer(path, pgs):
            made(path, pgs)
            ocr = str(root / 'ocr.pdf')
            drop(path, ocr, dropped)
            out = os.path.dirname(path)
            per = [
                {
                    'page': n,
                    'words': sum(map(len, pgs[n - 1])),
                    'tokens': 0 if n in blank else sum(map(len, pgs[n - 1])),
                    'text': '' if n in blank else '\n'.join(' '.join(l) for l in pgs[n - 1]),
                }
                for n in dropped
            ]
            b.kept = prepinput.save(ocr, out, {x['page']: x for x in per}, {n: cjk for n in dropped}) if save else None
            b.per = [{k: v for k, v in x.items() if k != 'text'} for x in per]
            return path

        SB.layer = layer
        try:
            real = core.save

            def put(p, j):
                if str(p).endswith('intake.json') and 'ocr' in j:
                    j['ocr'] = {
                        'pages_with_ocr_text': [n for n in range(1, len(pages) + 1) if n not in dropped],
                        'mode': 'skip',
                        'image_pages_without_text': list(dropped),
                        'per_page': b.per,
                        **({'no_text_kept': b.kept} if save else {}),
                    }
                    j['result'] = {'pdf': 'intake.pdf', 'sha256': sha(b.pdf)}
                    j['cjk_probe'] = {'pages_checked': len(pages), 'pages_to_ocr': len(pages), 'cjk_characters': {}}
                    if not j['ocr']['pages_with_ocr_text']:
                        j['settings'], j['language'] = {}, {}
                return real(p, j)

            core.save = put
            super().__init__(root, pages, {}, lang='eng', wo=wo)
        finally:
            SB.layer, core.save = made, real

    def decide(b, pages, choice, **k):
        return O.record_no_text(b.R, {'pages': pages, 'choice': choice, 'reviewer': 'Kim', **k}, via='page')[0]

    log = property(lambda b: b.rec['apply'])
    ver = property(lambda b: b.rec['verify'])  # report.py puts both into record.json


def fig(b, n):
    d = core.load(os.path.join(b.R, '_audit', 'digest.json'))
    return next(f['obj'] for f in d['figures'] if f['page'] == n)


def tags(path):
    out = []
    with pdfplumber.open(path) as pl:
        text = {(p.page_number, c['mcs'], c['mcid']): '' for p in pl.pages for c in p.chars}
        [
            text.__setitem__(
                (p.page_number, c['mcs'], c['mcid']), text[(p.page_number, c['mcs'], c['mcid'])] + c['text']
            )
            for p in pl.pages
            for c in p.chars
        ]
    with pikepdf.open(path) as pdf:
        num = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}

        def walk(e):
            ks = e.get('/K')
            ks = list(ks) if isinstance(ks, pikepdf.Array) else [] if ks is None else [ks]
            t = ''
            for k in ks:
                if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                    walk(k)
                elif isinstance(k, pikepdf.Dictionary):
                    t += text.get(
                        (num[(k.get('/Pg') or e.Pg).objgen], k.Stm.objgen[0] if '/Stm' in k else None, int(k.MCID)), ''
                    )
                else:
                    t += text.get((num[e.Pg.objgen], None, int(k)), '')
            out.append(
                (
                    str(e.S)[1:],
                    num.get(e.Pg.objgen) if '/Pg' in e else None,
                    ' '.join(t.split()),
                    str(e.get('/Alt', '')),
                )
            )

        walk(pdf.Root.StructTreeRoot.K[0])
    return out


def test_the_text_goes_back_and_a_correction_attaches(tmp_path):
    """The proof the design asked for: restored, corrected, approved, applied once and still approved."""
    b = Scans(tmp_path, [FULL, TITLE, FULL], [2])
    was = sha(b.pdf)
    assert OP.undecided(b.intake) == [2] and OP.required(b.intake) == {1, 3}
    b.decide([2], 'text', picture='more', heading=None)
    assert OP.undecided(b.intake) == [] and OP.required(b.intake) == {1, 2, 3}
    t = O.Text(b.pdf)
    base = t.flow(2)
    t.close()
    assert base == 'Part One\nThe Harbor'
    O.record_correction(b.R, {'page': 2, 'text': 'Part One\nThe Harbour', 'reviewer': 'Kim'}, base, via='page')
    b.verdict(reads=['English'])
    b.first()
    log, ver = b.log, b.ver
    (r,) = log['ocr_corrections']['pages']
    assert r['page'] == 2 and r['attached'] is True and 'reason' not in r
    (x,) = log['restored_text']['pages']
    assert (
        (x['page'], x['words'], x['read_as'], x['picture']) == (2, 4, 'P', 'more')
        and log['restored_text']['refused'] == []
        and not log['failed']
    )
    assert (
        ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and ver['untagged_chars'] == 0
        and ver['restored_text'] == {'pages': [2], 'problems': []}
    )
    assert ver['tree']['parenttree_missing'] == ver['tree']['parenttree_mismatched'] == 0
    assert [x[:3] for x in tags(b.pdf_out) if x[1] == 2] == [
        ('Figure', 2, ''),
        ('P', 2, 'Part One'),
        ('P', 2, 'The Harbour'),
    ]
    assert sha(b.pdf) == was  # the input itself is never written
    s = b.status()
    assert s['approved'] == 'approved' and s['ship'] is True, s
    assert 'OCR text put back on' in open(os.path.join(b.R, 'review.md'), encoding='utf-8').read()
    b.again()
    assert b.status()['ship'] is True and [x['page'] for x in b.log['restored_text']['pages']] == [2]


def test_a_full_page_is_joined_into_paragraphs_and_listed(tmp_path):
    b = Scans(tmp_path, [FULL, BODY], [2])
    b.decide([2], 'text', picture='more', heading=None)
    b.first()
    assert [x[2] for x in tags(b.pdf_out) if x[1] == 2 and x[0] == 'P'] == [
        'one two three four five six seven eight nine ten eleven twelve more words here end now',
        'another line starts a paragraph',
    ]
    assert 'tagged as plain paragraphs' in open(os.path.join(b.R, 'review.md'), encoding='utf-8').read()


def test_only_this_text_hides_the_picture_and_reads_a_heading(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.decide([2], 'text', picture='only_text', heading=1)
    b.first()
    log = b.log
    assert [x[:3] for x in tags(b.pdf_out) if x[1] == 2] == [('H1', 2, 'Part One The Harbor')]
    assert (
        log['text_pages']['as_text'][0]['restored'] is True
        and log['text_pages']['refused'] == []
        and b.ver['pixel_pages_differing'] == []
    )


LONG = 'The Harbor and the Hills Beyond the Old Town'


def test_the_level_a_person_gave_stays(tmp_path):
    """A work order that moves every H1 of the book one level down is about the tagger's headings, not about this one."""
    b = Scans(tmp_path, [FULL, TITLE, FULL], [2], wo={'rolemap': {'H1': 'H3'}})
    b.decide([2], 'text', picture='only_text', heading=1)
    b.first()
    assert [x[0] for x in tags(b.pdf_out) if x[1] == 2 and x[2]] == ['H1'] and [
        h['level'] for h in b.log['headings'] if h['page'] == 2
    ] == [1]


@pytest.mark.parametrize('alt', [LONG, 'A blue map with a compass'])
def test_more_than_this_text_never_loses_the_description(tmp_path, alt):
    b = Scans(tmp_path, [FULL, [LONG.split()[:5], LONG.split()[5:]]], [2])
    ai = core.load(os.path.join(b.R, 'workorder.ai.json'))
    ai['alt'] = [{'obj': fig(b, 2), 'alt': alt}]
    core.save(os.path.join(b.R, 'workorder.ai.json'), ai)
    core.prepare(b.R, b.pdf)
    b.decide([2], 'text', picture='more', heading=None)
    b.first()
    assert next(x for x in tags(b.pdf_out) if x[0] == 'Figure')[3] == alt
    rows = b.log.get('alt_quotes_page_text') or []
    assert bool(rows) is (alt == LONG) and all(x['restored'] for x in rows)


def test_no_verdict_answers_a_page_without_text(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE, FULL], [2])
    for k in ({}, {'pages': '1, 3'}, {'every_page': True}):
        b.verdict(**k)
        assert OP.undecided(b.intake) == [2]
    b.first()
    s = b.status()
    assert (
        s['approved'] == 'approved'
        and s['ship'] is False
        and 'PDF 2 has no OCR text and still needs a decision' in s['text']
        and '**CHECK**' in s['row']
    )
    b.decide([2], 'picture_only', one_by_one=[2])
    s = b.status()
    assert s['ship'] is True and 'OK' in s['row'], s
    rec = b.rec['intake']['review']
    assert rec['no_text_pages']['2']['choice'] == 'picture_only'
    O.record_no_text(b.R, {'pages': [2], 'remove': True, 'reviewer': 'Lee'}, via='page')
    assert b.status()['ship'] is False and b.intake['review']['no_text_history'][0]['removed_by'] == 'Lee'


def test_an_approval_cannot_name_a_page_without_text(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE, FULL], [2])
    it = b.intake
    ask = lambda pages, verdict='approved', it=it, **k: O.check(
        {'verdict': verdict, 'reviewer': 'Kim', 'reason': 'read', 'pages': pages, **k}, it, 3
    )
    with pytest.raises(ValueError) as e:
        ask('1-3')
    assert (
        e.value.page
        == 'PDF 2 has no OCR text to approve. Enter these pages instead: 1, 3. PDF 2 still requires a decision of its own.'
    )
    with pytest.raises(ValueError) as e:
        ask('2')
    assert 'instead' not in e.value.page
    for ok in ('', '1, 3'):
        assert ask(ok)['verdict'] == 'approved'  # the whole book, or the pages with text
    assert ask('2', every_page=True)['checked_on'] == '2' and ask('2', 'not approved')['pages'] == '2'
    b.decide([2], 'text', picture='more', heading=None)
    assert ask('1-3', it=b.intake)['pages'] == '1-3'  # its text comes back: approved like any other


def test_an_approval_names_only_the_pages_that_still_wait(tmp_path):
    """A page that was marked as a picture is decided: nobody is sent back to it."""
    b = Scans(tmp_path, [FULL, TITLE, TITLE, FULL], [2, 3])
    b.decide([2], 'picture_only', one_by_one=[2])

    def said():
        with pytest.raises(ValueError) as e:
            O.check({'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'read', 'pages': '1-4'}, b.intake, 4)
        return e.value.page

    first = 'PDF 2-3 have no OCR text to approve. Enter these pages instead: 1, 4.'
    assert said() == first + ' PDF 3 still requires a decision of its own.'
    b.decide([3], 'repair')
    assert said() == first


def test_a_page_asked_for_after_the_approval_ends_it(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.verdict()
    b.decide([2], 'text', picture='more', heading=None)
    assert b.intake['review']['ocr_text_approved'] is None and b.intake['review']['ocr_text_reset']['pages'] == [2]
    b.first()
    assert b.status()['ship'] is False
    b.verdict()
    assert b.status()['ship'] is True
    b.again()
    assert b.status()['ship'] is True


def test_text_asked_for_after_a_result_waits_for_the_next(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.decide([2], 'picture_only', one_by_one=[2])
    b.verdict()
    b.first()
    assert b.status()['ship'] is True
    b.decide([2], 'text', picture='only_text', heading=2)
    b.verdict()
    s = b.status()
    assert s['ship'] is False and 'text asked for on PDF 2 is not in this PDF yet' in s['text']
    b.again()
    s = b.status()
    assert s['ship'] is True and s['approved'] == 'approved', s
    b.decide([2], 'picture_only', one_by_one=[2])
    assert 'is still in this PDF' in b.status()['text']


def test_a_book_whose_every_scan_was_left_without_text(tmp_path):
    b = Scans(tmp_path, [TITLE, TITLE], [1, 2])
    assert G.ocr_review_needed(b.intake) and OP.required(b.intake) == set()
    assert O.section(b.R)['no_text']['undecided'] == [1, 2]
    with pytest.raises(ValueError, match='need a decision each'):
        O.record(b.R, {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'all fine'}, via='page')
    b.decide([1], 'text', picture='more', heading=None)
    assert OP.required(b.intake) == {1}
    b.decide([2], 'picture_only', one_by_one=[2])
    b.first()
    assert b.status()['ship'] is False
    b.verdict(reads=[])
    assert b.status()['ship'] is True


def test_pictures_only_need_no_approval(tmp_path):
    b = Scans(tmp_path, [TITLE], [1])
    b.first()
    s = b.status()
    assert s['ship'] is False and s['text'].startswith('Not Completed')
    b.decide([1], 'picture_only', one_by_one=[1])
    s = b.status()
    assert s['ship'] is True and s['text'] == 'Not Applicable' and 'marked as picture only by Kim' in s['row']


def test_the_server_decides_what_a_sheet_may_select(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE, TITLE, FULL], [2, 3], blank=(3,))
    f = O.no_text_flags(b.R, b.intake)
    assert notextflags.READ in f[2] and notextflags.READ not in f[3]
    dg = core.load(os.path.join(b.R, '_audit', 'digest.json'))
    it = b.intake
    obj = {n: fig(b, n) for n in (2, 3)}
    wo = {'alt': [{'obj': o, 'alt': 'A drawing of a boat'} for o in obj.values()]}
    go = lambda wo=wo, it=it, dg=dg: notextflags.flags(it, dg, wo, b.pdf)
    assert go() == {2: [notextflags.READ], 3: []}
    assert (
        notextflags.QUOTES in go({'alt': [{'obj': obj[3], 'alt': 'A page titled "Part Two"'}]})[3]
        and notextflags.NO_ALT in go({})[3]
    )
    kept = json.loads(json.dumps(it))
    kept['ocr']['no_text_kept']['pages']['3']['cjk'] = 1
    assert go(it=kept)[3] == [notextflags.CJK]
    kept['ocr']['no_text_kept']['pages']['3']['cjk'] = None
    assert go(it=kept)[3] == [notextflags.CJK_UNKNOWN]
    last = json.loads(json.dumps(it))
    last['original']['pages'] = 3
    assert go(it=last)[3] == [notextflags.LAST]
    ask = lambda **k: O.check_no_text({'choice': 'picture_only', 'reviewer': 'Kim', **k}, it, go())
    assert ask(pages=[3], sheet=True)[0][3]['sheet'] is True and ask(pages=[2, 3], one_by_one=[2])[1] == [2, 3]
    for bad in (
        {'pages': [2, 3], 'sheet': True},
        {'pages': [2, 3], 'sheet': True, 'one_by_one': [2]},
        {'pages': [2]},
        {'pages': [1]},
        {'pages': []},
        {'pages': ['2']},
    ):
        with pytest.raises(ValueError):
            ask(**bad)


@pytest.mark.parametrize(
    'kind,want',
    [
        ('flat', [notextflags.NAMED]),
        ('levels', [notextflags.NAMED]),
        ('elsewhere', []),
        ('the page before', [notextflags.NAMED]),
        ('one without a page', [notextflags.NAMED]),
        ('no page at all', [notextflags.NOT_COMPARED]),
        ('damaged', [notextflags.NOT_COMPARED]),
        ('no PDF', [notextflags.NOT_COMPARED]),
    ],
)
def test_a_bookmark_of_the_pdf_itself_names_the_page(tmp_path, kind, want):
    """Read from the PDF: the digest lists no bookmarks when they all have one level."""
    b = Scans(tmp_path, [FULL, TITLE, TITLE, FULL], [2, 3], blank=(3,))
    dg = core.load(os.path.join(b.R, '_audit', 'digest.json'))
    path = b.pdf
    with pikepdf.open(b.pdf, allow_overwriting_input=True) as p:
        to = lambda t, n: pikepdf.OutlineItem(t, n - 1)
        with p.open_outline() as ol:
            if kind in ('flat', 'one without a page'):
                ol.root += [to('Start', 1), to('Part One', 3)]
            if kind == 'levels':
                top = to('Start', 1)
                top.children.append(to('Part One', 3))
                ol.root.append(top)
            if kind == 'elsewhere':
                ol.root += [to('Start', 1), to('End', 4)]
            if kind == 'the page before':
                ol.root += [
                    to('Start', 1),
                    to('Part One', 2),
                ]  # expedition's five part titles: the bookmark leads to the page before
            if kind in ('one without a page', 'no page at all'):
                ol.root.append(pikepdf.OutlineItem('Cover'))
        if kind == 'damaged':
            p.Root.Outlines = p.make_indirect(D(Type=N.Outlines, First=p.make_indirect(D(Broken=1)), Count=1))
        p.save(b.pdf)
    if kind == 'no PDF':
        path = str(tmp_path / 'gone.pdf')
    assert not dg.get('bookmarks')
    got = notextflags.flags(
        b.intake, dg, {'alt': [{'obj': fig(b, n), 'alt': 'A drawing of a boat'} for n in (2, 3)]}, path
    )
    assert got[3] == want, got


@pytest.mark.parametrize('stage', ['copy', 'places'])
def test_text_that_could_not_be_saved_never_stops_intake(tmp_path, monkeypatch, stage):
    """The record keeps the words and the reason, no file is left, and the page still waits for a decision that is not "The page has text"."""

    def stop(*a, **k):
        raise RuntimeError('odd page')

    monkeypatch.setattr(*((prepinput, '_ocr_forms') if stage == 'copy' else (prepinput.pdfplumber, 'open')), stop)
    real = prepinput.save

    def save(ocr, out, *a):
        for f in (prepinput.FILE, prepinput.BOXES):
            open(os.path.join(out, f), 'w').close()  # an earlier intake's
        return real(ocr, out, *a)

    monkeypatch.setattr(prepinput, 'save', save)
    b = Scans(tmp_path, [FULL, TITLE, TITLE], [2, 3], blank=(3,))
    monkeypatch.undo()
    k = b.kept
    assert (
        k['failed'] == prepinput.UNSAVED
        and k['error'] == 'RuntimeError: odd page'
        and 'file' not in k
        and k['pages']['2']['text'] == 'Part One\nThe Harbor'
        and not any('at' in r for r in k['pages'].values())
    )
    assert not any(
        os.path.exists(os.path.join(b.R, '_intake', f)) for f in (prepinput.FILE, prepinput.BOXES)
    ) and OP.undecided(b.intake) == [2, 3]
    x, y = O.no_text(b.R, b.intake)['pages']
    assert x['saved'] is False and x['problem'] == prepinput.UNSAVED and x['text'] and y['problem'] is None
    with pytest.raises(ValueError) as e:
        b.decide([2], 'text', picture='more', heading=None)
    assert prepinput.UNSAVED in e.value.page and '"To add by hand"' in e.value.page
    j = b.intake
    j['review'] = {'no_text_pages': {'2': {'choice': 'text', 'picture': 'more', 'reviewer': 'Kim'}}}
    core.save(b.ij, j)  # recorded some other way
    got = prepinput.prepare(b.pdf)
    assert got.rows == [] and got.refused == [{'page': 2, 'why': prepinput.UNSAVED}]
    b.decide([2], 'repair')


def test_a_long_text_is_not_one_heading(tmp_path):
    b = Scans(tmp_path, [FULL, BODY, TITLE], [2, 3])
    x, y = O.no_text(b.R, b.intake)['pages']
    assert (x['heading_ok'], y['heading_ok']) == (False, True)
    with pytest.raises(ValueError) as e:
        b.decide([2], 'text', picture='more', heading=1)
    assert (
        e.value.page
        == 'The text on PDF 2 is too long for a heading: a heading holds at most 15 words. Choose paragraphs.'
    )
    b.decide([2], 'text', picture='more', heading=None)
    b.decide([3], 'text', picture='more', heading=1)
    j = b.intake
    j['review']['no_text_pages']['2']['heading'] = 1
    core.save(b.ij, j)
    got = prepinput.prepare(b.pdf)
    assert [r['page'] for r in got.rows] == [3] and got.refused == [{'page': 2, 'why': prepinput.LONG_HEADING}]
    w = 'word '
    assert [prepinput.too_long(t) for t in (w * 15, w * 16, w * 15 + '. *', '港' * 31, '港' * 32)] == [
        False,
        True,
        False,
        False,
        True,
    ]


def test_what_a_decision_has_to_say(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE, TITLE], [2, 3], blank=(3,))
    for bad in (
        {},
        {'picture': 'more'},
        {'picture': 'more', 'heading': 7},
        {'picture': 'x', 'heading': None},
        {'picture': 'more', 'heading': None, 'pages': [2, 3]},
    ):
        with pytest.raises(ValueError):
            b.decide(**{'pages': [2], 'choice': 'text', **bad})
    with pytest.raises(ValueError, match='no saved text') as e:
        b.decide([3], 'text', picture='more', heading=None)
    assert e.value.page == 'No text was read on PDF 3, so there is none to put back. Choose "To add by hand".'
    assert 'no_text_pages' not in (b.intake.get('review') or {})
    b.decide([3], 'repair')
    assert OP.no_text_words(b.intake)[1].startswith('the text on PDF 3 is missing from this PDF: add it by hand')
    d = b.decide([2], 'text', picture='more', heading=None)
    with pytest.raises(ValueError, match='changed since'):
        b.decide([2], 'picture_only', one_by_one=[2], marks={'2': ''})
    b.decide([2], 'picture_only', one_by_one=[2], marks={'2': d[2]['rev']})


def test_saved_text_that_changed_is_not_put_back(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.decide([2], 'text', picture='more', heading=None)
    with open(os.path.join(b.R, '_intake', prepinput.FILE), 'ab') as f:
        f.write(b' ')
    b.first()
    assert (
        b.log['restored_text']['refused'] == [{'page': 2, 'why': 'the file with its text has changed'}]
        and b.log['restored_text']['pages'] == []
    )
    assert b.ver['restored_text']['problems'][0]['kind'] == 'missing' and b.ver['text_pages_changed'] == []
    b.verdict()
    assert b.status()['ship'] is False and 'could not be put back' in b.status()['text']


def test_an_older_run_keeps_ready_and_shows_a_notice(tmp_path, monkeypatch):
    """One whose evaluation was recorded before these pages were asked about. The language step, which these small books don't run, is taken as done."""
    import test_release as T
    from review import manual

    monkeypatch.setattr(G, 'language_line', lambda r: (True, 'Completed'))
    b = Scans(tmp_path, [FULL, TITLE], [2], save=False)
    b.verdict()
    b.first()
    cur = b.rec['document']['output_sha256']
    g = b.rec['glance']
    ok = {
        **g,
        'ship': [{**s, 'ok': True} for s in g['ship']],
        'safety': [{**x, 'ok': True, 'state': None} for x in g['safety']],
        'schema': 'glance/0.5',
    }
    now = lambda rel, g=ok: G.with_release(g, b.rec, rel, cur=cur)
    line = lambda rel, g=ok: next(s for s in now(rel, g)['ship'] if s['what'] == G.SHIP_OCR)
    both = lambda **k: T.rel(pac=[T.chk(cur, T.PAC_OK, **k)], sr=[T.chk(cur, T.SR_OK, **k)])
    new = {G.ASKS: True}
    notice = 'On PDF 2, no OCR text was kept: compare the page with its image'
    assert now(both())['ready'] is True and line(both())['ok'] is True and line(both())['text'].endswith(notice)
    assert (
        now(both(**new))['ready'] is False and line(both(**new))['ok'] is False
    )  # recorded since: these pages are asked about
    assert now(T.rel())['ready'] is False and line(T.rel())['ok'] is False  # never evaluated
    half = T.rel(pac=[T.chk(cur, T.PAC_OK)], sr=[T.chk(cur, T.SR_OK, **new)])
    assert now(half)['ready'] is False
    gone = {**both(**new), 'shipped': [T.ship(cur)]}
    assert now(gone)['status']['name'] == release.SHIPPED and line(gone)['text'].endswith(notice)
    bad = {**ok, 'ship': [{**s, 'ok': s['what'] != G.SHIP_BASE[0]} for s in ok['ship']]}
    assert line(both(), bad)['ok'] is False  # it wasn't Ready
    assert 'ASKS: True' in open(manual.__file__, encoding='utf-8').read()
    with pytest.raises(ValueError) as e:
        b.decide([2], 'text', picture='more', heading=None)
    assert 'start a new run' in e.value.page
    b.decide([2], 'picture_only', one_by_one=[2])


def test_an_edited_copy_keeps_the_decisions_for_its_own_page_numbers(tmp_path):
    """Page 1 of the finished PDF is taken out by hand: the picture page is PDF 1 of the copy. One whose text was asked for and is there is a page with OCR text."""
    import test_handedit_ocr as T

    b = Scans(tmp_path / 'o', [FULL, TITLE, FULL], [2])
    b.decide([2], 'picture_only', one_by_one=[2])
    b.verdict()
    b.first()
    assert b.status()['ship'] is True
    c = T.bring(b, T.edit(b.pdf_out, tmp_path / 'e.pdf', remove=[1]))
    assert (
        OP.dropped(c.intake) == [1] and OP.undecided(c.intake) == [] and OP.decisions(c.intake)[1]['reviewer'] == 'Kim'
    )
    b = Scans(tmp_path / 'p', [FULL, TITLE, FULL], [2])
    b.first()
    c = T.bring(b, T.edit(b.pdf_out, tmp_path / 'f.pdf', remove=[1]))
    assert OP.undecided(c.intake) == [1] and T.ship(c)[0] is False
    b.decide([2], 'text', picture='more', heading=None)
    b.again()
    c = T.bring(b, T.edit(b.pdf_out, tmp_path / 'g.pdf', remove=[1]), 'y')
    assert OP.dropped(c.intake) == [] and 1 in OP.required(c.intake)


def test_the_update_keeps_every_number_and_reads_with_an_object_stream(tmp_path):
    """The prepared file is src with its changes after the end: both ways a PDF can list its objects."""
    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.decide([2], 'text', picture='more', heading=None)
    for how in (pikepdf.ObjectStreamMode.disable, pikepdf.ObjectStreamMode.generate):
        with pikepdf.open(b.pdf, allow_overwriting_input=True) as p:
            p.save(b.pdf, object_stream_mode=how)
        j = b.intake
        j['result']['sha256'] = sha(b.pdf)
        core.save(b.ij, j)
        got = prepinput.prepare(b.pdf)
        assert got.rows and not got.refused, got.refused
        with open(got.path, 'rb') as x, open(b.pdf, 'rb') as y:
            assert x.read().startswith(y.read())
        with pikepdf.open(b.pdf) as x, pikepdf.open(got.path) as y:
            assert (
                [p.obj.objgen for p in x.pages] == [p.obj.objgen for p in y.pages] and not y.check()
                if hasattr(y, 'check')
                else True
            )
            assert x.pages[0].obj.Contents.read_bytes() == y.pages[0].obj.Contents.read_bytes()
        d = os.path.dirname(got.path)
        got.close()
        assert not os.path.exists(d)


def gaps(path, stream, size=0, again=False):
    """The PDF written again by hand, with numbers that no object has (as after a deletion). again: its first page's object has its number for the second time."""
    import re, zlib

    with pikepdf.open(path) as p:
        n = len(p.objects)
        to = {i: i + 3 * (i > 4) + 5 * (i > 9) for i in range(1, n + 1)}
        pg = p.pages[0].obj.objgen[0] if again else 0
        ref = lambda b: re.sub(rb'\b(\d+) 0 R\b', lambda m: b'%d %d R' % (to[int(m[1])], int(m[1]) == pg), b)
        out, at = b'%PDF-1.7\n', {}
        for i in range(1, n + 1):
            o = p.get_object((i, 0))
            at[to[i], int(i == pg)] = len(out)
            if isinstance(o, pikepdf.Stream):
                raw = o.read_raw_bytes()
                d = D({k: v for k, v in o.items() if k != '/Length'})
                d.Length = len(raw)
                body = ref(d.unparse(resolved=True)) + b'\nstream\n' + raw + b'\nendstream'
            else:
                body = ref(o.unparse(resolved=True))
            out += b'%d %d obj\n' % (to[i], i == pg) + body + b'\nendobj\n'
        top = max(to.values()) + 1
        root = b'/Root ' + ref(p.trailer.Root.unparse())
        start = len(out)
    rows = {k: (v, g) for (k, g), v in at.items()}
    if stream:
        rows[top] = (start, 0)
        t = zlib.compress(
            b''.join(
                b'\x01' + rows[k][0].to_bytes(5, 'big') + rows[k][1].to_bytes(2, 'big') if k in rows else bytes(8)
                for k in range(top + 1)
            )
        )
        out += (
            b'%d 0 obj\n<< /Type /XRef /W [1 5 2] /Filter /FlateDecode /Length %d %s /Size %d >>\nstream\n'
            % (top, len(t), root, top + 1 + size)
            + t
            + b'\nendstream\nendobj\n'
        )
    else:
        out += (
            b'xref\n0 %d\n' % top
            + b''.join(b'%010d %05d n \n' % rows[k] if k in rows else b'0000000000 65535 f \n' for k in range(top))
            + b'trailer\n<< %s /Size %d >>\n' % (root, top + size)
        )
    with open(path, 'wb') as f:
        f.write(out + b'startxref\n%d\n%%%%EOF\n' % start)


@pytest.mark.parametrize('stream,size', [(False, 0), (True, 0), (False, 7)])
def test_the_update_reads_a_pdf_whose_numbers_have_gaps(tmp_path, stream, size):
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    b = Scans(tmp_path, [FULL, TITLE], [2])
    b.decide([2], 'text', picture='more', heading=None)
    gaps(b.pdf, stream, size)
    with pikepdf.open(b.pdf) as p:
        had = {o.objgen for o in p.objects}
        most = int(p.trailer.Size)
        assert max(had)[0] > len(had) and bool(p.check_pdf_syntax()) is bool(
            size
        )  # a count that is too high is all that qpdf warns of
    j = b.intake
    j['result']['sha256'] = sha(b.pdf)
    core.save(b.ij, j)
    got = prepinput.prepare(b.pdf)
    assert [r['page'] for r in got.rows] == [2] and not got.refused, got.refused
    with pikepdf.open(got.path) as p:
        now = {o.objgen for o in p.objects}
        assert (
            had <= now
            and int(p.trailer.Size) >= most
            and int(p.trailer.Size) > max(now)[0]
            and (size or not p.check_pdf_syntax())
        )
    doc = pdfium.PdfDocument(got.path)
    assert 'Harbor' in doc[1].get_textpage().get_text_range() and 'alpha' in doc[0].get_textpage().get_text_range()
    doc.close()


def test_an_object_number_used_twice_is_refused_with_a_reason(tmp_path):
    b = Scans(tmp_path, [TITLE, FULL], [1])
    b.decide([1], 'text', picture='more', heading=None)
    gaps(b.pdf, False, again=True)
    j = b.intake
    j['result']['sha256'] = sha(b.pdf)
    core.save(b.ij, j)
    got = prepinput.prepare(b.pdf)
    assert got.rows == [] and got.refused == [{'page': 1, 'why': 'an object that has to change was replaced before'}]
