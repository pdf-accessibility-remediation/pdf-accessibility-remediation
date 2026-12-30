"""test_hawaiian_box.py: the review page's box for a person who reads Hawaiian (#227: review/hawaiian.py). It closes the rows of the pages the AI
read, for the text it was given for, and never decides Ready to ship. An invented scanned book, the pipeline's real steps; no model.

    python -m pytest tests/test_hawaiian_box.py -q
"""

import json, os, shutil
import pytest
from scanbook import Book, G, O, core, layer, quiet
import test_lineend_matrix as LM
from review import hawaiian as HW, server

WORDS = [
    'ka',
    'wahine',
    'hele',
    'aku',
    'i',
    'ke',
    'kula',
    'nui',
    'ma',
    'laila',
    'e',
    'nana',
    'aku',
    'ai',
    'i',
    'ka',
    'mauna',
]
PAGES = [[WORDS[k:] + WORDS[:k] for k in (0, 5, 9)] for _ in range(3)]
READ = ' '.join(' '.join(l) for l in PAGES[0]).replace('nana', 'nānā')


@pytest.fixture(scope='module')
def done(tmp_path_factory):
    """Three pages in Hawaiian; the AI read the first two."""
    return Book(
        tmp_path_factory.mktemp('haw'),
        PAGES,
        {},
        lang='haw+eng',
        wo={'page_readings': [{'page': p, 'text': READ} for p in (1, 2)]},
    ).first()


@pytest.fixture
def b(done):
    """The finished book as it was, for each test."""
    keep = {
        f: open(f, 'rb').read()
        for f in (done.ij, os.path.join(done.R, 'record.json'), os.path.join(done.R, 'review.md'))
    }
    yield done
    for f, x in keep.items():
        open(f, 'wb').write(x)


def tick(b, on=True, who='Kim', state=None, **k):
    return HW.record(
        b.R, {'tick': on, 'reviewer': who, 'state': state or HW.section(b.R)['state']}, 'page', say=quiet, **k
    )


def rows(b):
    return [
        x
        for x in b.rec['glance']['issues']
        if x['src'].startswith((f'check:{G.HAW_ROW}', 'exec:2 pages read by the AI'))
    ]


def review(b):
    return b.intake['review']


def test_the_section_shows_what_the_pdf_says_on_the_pages_to_check(b):
    s = HW.section(b.R)
    assert [(p['page'], p['read']) for p in s['pages']] == [(1, True), (2, True), (3, False)] and s[
        'tick'
    ] is None is s['ended']  # PDF 3: the AI could not read it
    assert 'nānā' in s['pages'][0]['text'] and ['nana', 'nānā'] in s['pages'][0]['changes']


def test_the_tick_is_kept_with_name_and_text_and_closes_the_row(b):
    before = b.rec['glance']
    assert len(rows(b)) == 1 and rows(b)[0]['pages'] == [1, 2, 3]
    v = tick(b)
    assert (v['reviewer'], v['via'], sorted(v['pages'])) == ('Kim', 'page', ['1', '2', '3']) and all(
        len(x) >= 16 for x in v['pages'].values()
    )
    after = b.rec['glance']
    assert not rows(b) and after['needs_person']['total'] == before['needs_person']['total'] - 1
    assert (
        after['ship'] == before['ship'] and after['status'] == before['status'] and after['safety'] == before['safety']
    )  # Ready to ship is not its business
    assert (
        review(b)['ocr_text_approved'] is None
        and b.rec['intake']['review'][G.HAW_OK] == review(b)[G.HAW_OK] == v
        and HW.section(b.R)['tick'] == {'reviewer': 'Kim', 'date': v['date']}
    )
    assert (
        f'**Needs a person:** {after["needs_person"]["total"]} ('
        in open(os.path.join(b.R, 'review.md'), encoding='utf-8').read()
    )


def test_taking_it_back_opens_the_row_again(b):
    tick(b)
    assert tick(b, False, 'Lee') is None and len(rows(b)) == 1 and G.HAW_OK not in review(b)
    (h,) = review(b)[G.HAW_HISTORY]
    assert (h['reviewer'], h['why'], h['ended_by']) == ('Kim', 'taken back', 'Lee') and HW.section(b.R)['ended'] is None


def test_a_name_and_the_text_shown_are_needed(b):
    with pytest.raises(ValueError, match="reviewer's name"):
        tick(b, who=' ')
    with pytest.raises(ValueError) as e:
        tick(b, state='another')
    assert (
        e.value.page
        == 'The text of these pages changed since this page was loaded. Reload the page, then tick the box again.'
        and G.HAW_OK not in review(b)
    )


def test_a_tick_for_some_of_the_pages_closes_nothing():
    v = {'review': {G.HAW_OK: {'pages': {'1': 'x'}}}}
    assert (
        G.hawaiian_checked(v, [1])
        and not G.hawaiian_checked(v, [1, 2])
        and not G.hawaiian_checked(v, [])
        and not G.hawaiian_checked({}, [1])
    )


def test_a_corrected_page_ends_it_and_another_page_does_not(b):
    t = O.Text(b.pdf)
    base = {p: t.flow(p) for p in (1, 3)}
    t.close()
    tick(b)
    it = b.intake
    del it['review'][G.HAW_OK]['pages']['3']
    core.save(b.ij, it)  # given when PDF 3 was not one of them
    O.record_correction(
        b.R, {'page': 3, 'text': base[3].replace('mauna', 'Mauna'), 'reviewer': 'Lee'}, base[3], 'page', say=quiet
    )
    assert G.HAW_OK in review(b)
    O.record_correction(
        b.R, {'page': 1, 'text': base[1].replace('mauna', 'Mauna'), 'reviewer': 'Lee'}, base[1], 'page', say=quiet
    )
    assert G.HAW_OK not in review(b) and HW.section(b.R)['ended']['why'] == 'correction' and len(rows(b)) == 1


def test_a_result_whose_pages_read_differently_ends_it(b, tmp_path):
    tick(b)
    rv = json.loads(json.dumps(review(b)))
    HW.settle(rv, b.pdf_out, 'now')
    assert G.HAW_OK in rv  # the same text: it stands
    HW.settle(rv, layer(str(tmp_path / 'x.pdf'), [[['ka', 'mauna']], PAGES[1], PAGES[2]]), 'now', session='002')
    assert G.HAW_OK not in rv and (rv[G.HAW_HISTORY][-1]['why'], rv[G.HAW_HISTORY][-1]['session']) == ('changed', '002')
    rv = json.loads(json.dumps(review(b)))
    HW.settle(rv, str(tmp_path / 'none.pdf'), 'now')
    assert rv[G.HAW_HISTORY][-1]['why'] == 'unreadable'


@pytest.fixture(scope='module')
def soft(tmp_path_factory):
    """Three pages with a word broken at a line end: as printed, and the result whose hyphens are hidden soft hyphens, which verify.py proved."""
    folder = tmp_path_factory.mktemp('soft')
    src = LM.scan(folder / 'src.pdf', LM.TWO, LM.TWO_P)
    with pytest.MonkeyPatch.context() as m:
        log, out = LM.apply(folder, src, m)
    printed, result = (LM.pages_of(x, folder / f'{n}.pdf', 3) for n, x in (('printed', src), ('result', out)))
    rows_ = [{**r, 'page': p} for p in (1, 2, 3) for r in log['scan_hyphens']['written']]
    LM.say(result, LM.look(printed, result, {**log['scan_hyphens'], 'marked': 6, 'written': rows_}, 3)[1])
    assert LM.lineendfont.proven(result)
    return printed, result


def ends(b, pdf):
    """Why the tick ends when this PDF is the new result, or None: it stands."""
    rv = json.loads(json.dumps(review(b)))
    HW.settle(rv, pdf, 'now')
    return None if G.HAW_OK in rv else rv[G.HAW_HISTORY][-1]['why']


def put_there(b, monkeypatch, pdf):
    """The finished PDF of the run is this one, with what verify.py says of it."""
    out = os.path.join(b.R, 'soft.pdf')
    shutil.copyfile(pdf, out)
    if os.path.exists(out + '.verify.json'):
        os.remove(out + '.verify.json')
    if os.path.exists(pdf + '.verify.json'):
        shutil.copyfile(pdf + '.verify.json', out + '.verify.json')
    monkeypatch.setattr(HW.ocrcover, '_result', lambda R, rec: out)


@pytest.mark.parametrize('given', ['the printed hyphen', 'the soft hyphen'])
def test_a_verified_soft_hyphen_keeps_the_tick_and_a_damaged_one_ends_it(b, soft, tmp_path, monkeypatch, given):
    printed, result = soft
    put_there(b, monkeypatch, printed if given == 'the printed hyphen' else result)
    assert 'adminis-' in HW.section(b.R)['pages'][0]['text']
    tick(b)
    assert ends(b, result) is None and ends(b, printed) is None
    assert ends(b, LM.saved(result, tmp_path / 'unverified.pdf')) == 'changed'
    for i, change in enumerate((LM.glyphs(b'\0\0' * 0x102), LM.meaning(b'<0058>'), lambda pdf: LM.visible(pdf, 0))):
        damaged = LM.saved(result, tmp_path / f'{i}.pdf', change)
        assert ends(b, damaged) == 'changed'
        section = json.load(open(result + '.verify.json', encoding='utf-8'))['scan_hyphens']
        LM.say(damaged, {**section, 'pdf_sha256': LM.lineendfont.sha256_file(damaged)})
        assert LM.lineendfont.proven(damaged) and ends(b, damaged) == 'changed', 'whatever the record says of it'


def test_a_tick_given_before_the_check_stands_after_it(b, soft, tmp_path, monkeypatch):
    """As lib/ocrtext.same has it: the same characters, proven since."""
    _printed, result = soft
    copy = LM.saved(result, tmp_path / 'unverified.pdf')
    put_there(b, monkeypatch, copy)
    tick(b)
    assert ends(b, copy) is None and ends(b, result) is None
    assert ends(b, LM.saved(copy, tmp_path / 'damaged.pdf', LM.meaning(b'<0058>'))) == 'changed'


def test_it_works_when_no_ocr_approval_is_needed(b):
    it = b.intake
    it['ocr'] = {}
    core.save(b.ij, it)
    r = b.rec
    r['intake']['ocr'] = {}
    core.save(os.path.join(b.R, 'record.json'), r)  # a publisher's own OCR text
    assert next(s for s in G.refresh(r) and r['glance']['ship'] if s['what'] == 'OCR text approved')['text'].startswith(
        'Not Applicable'
    )
    assert tick(b) and not rows(b)


def test_a_book_without_such_pages_has_no_section_and_refuses(tmp_path):
    R = tmp_path / 'run'
    R.mkdir()
    core.save(str(R / 'record.json'), {'document': {}})
    (R / '_intake').mkdir()
    core.save(str(R / '_intake' / 'intake.json'), {'review': {}})
    assert HW.section(str(R)) is None
    with pytest.raises(ValueError, match='no pages in Hawaiian'):
        HW.record(str(R), {'tick': True, 'reviewer': 'Kim', 'state': ''}, 'page', say=quiet)


def haw_row(b):
    return next(
        l
        for l in open(os.path.join(b.R, 'review.md'), encoding='utf-8').read().split('\n')
        if l.startswith(f'| {G.HAW_ROW}')
    )


def test_the_report_names_who_confirmed_the_pages(b):
    """#227 (Patrick, 2026-12-24): the check stays CHECK, with "confirmed by" the person and the day while the tick stands."""
    before = haw_row(b)
    assert '| **CHECK** |' in before and 'confirmed by' not in before
    tick(b)
    assert (
        '| **CHECK** |' in haw_row(b)
        and haw_row(b) == before[:-2] + f' · confirmed by Kim on {G.D.day(review(b)[G.HAW_OK]["date"])} |'
    )
    tick(b, who='Lee')
    assert haw_row(b).count('confirmed by') == 1 and 'confirmed by Lee' in haw_row(b)
    tick(b, False)
    assert haw_row(b) == before


def test_a_finished_pdf_that_cannot_be_read_leaves_the_page_working(b, tmp_path):
    """246r H5: the section says so and offers no box; the review page still opens, and a tick is refused in words."""
    import urllib.request
    from ports import serving
    from test_ocr_corrections import call, ocr_data, up

    state = HW.section(b.R)['state']
    keep = open(b.pdf_out, 'rb').read()
    open(b.pdf_out, 'wb').write(b'%PDF-1.7\nnot a PDF')
    img = tmp_path / 'img'
    img.mkdir()
    try:
        s = HW.section(b.R)
        assert s['unreadable'] == HW.UNREADABLE and s['pages'] == [] and s['tick'] is None
        t = serving(
            lambda port: server.serve(
                str(img),
                '2026-12-24',
                port,
                open_browser=False,
                run_dir=b.R,
                lock_held=False,
                data=dict(ocr_data(b.R), pages=3),
            )
        )
        port = t.port
        up(port)
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/') as r:
                page = r.read().decode()
                assert r.status == 200 and HW.UNREADABLE in page
            st, x = call(port, '/hawaiian', {'tick': True, 'reviewer': 'Kim', 'state': state})
            assert st == 400 and json.loads(x)['error'] == HW.UNREADABLE and G.HAW_OK not in review(b)
        finally:
            call(port, '/close', {})
            t.join(5)
    finally:
        open(b.pdf_out, 'wb').write(keep)


def test_a_fault_of_the_app_is_not_called_a_pdf_that_cannot_be_read(b, monkeypatch, capsys):
    """269r: the page still opens, the sentence doesn't blame the file, and the log says where it happened."""
    state = HW.section(b.R)['state']
    monkeypatch.setattr(HW.ocrtext.Reader, 'page', lambda self, n: None + 1)
    s = HW.section(b.R)
    assert s['unreadable'] == HW.APP_ERROR and 'Traceback' in capsys.readouterr().out
    with pytest.raises(ValueError) as e:
        tick(b, state=state)
    assert e.value.page == HW.APP_ERROR and G.HAW_OK not in review(b)


def test_the_report_line_follows_every_end_of_the_tick(b, tmp_path):
    """269r: a corrected page, and a report rebuilt from the records, leave no name behind; a rebuild keeps a tick that stands, once."""
    before = haw_row(b)
    tick(b)
    on = haw_row(b)
    assert on != before
    r = b.rec
    G.refresh(r)
    r2 = json.loads(json.dumps(r))
    G.refresh(r2)
    assert [x['text'] for s in r2['sections'] for x in s['items'] if x['text'].startswith(f'| {G.HAW_ROW} |')] == [on]
    t = O.Text(b.pdf)
    base = t.flow(1)
    t.close()
    O.record_correction(
        b.R, {'page': 1, 'text': base.replace('mauna', 'Mauna'), 'reviewer': 'Lee'}, base, 'page', say=quiet
    )
    assert haw_row(b) == before


@pytest.mark.parametrize('who', ['Kim · Lee', 'Kim (UH) · confirmed by Lee'])
def test_a_name_with_the_report_s_own_signs(b, who):
    before = haw_row(b)
    tick(b, who=who)
    assert haw_row(b).count(who) == 1
    tick(b)
    assert who not in haw_row(b)
    tick(b, False)
    assert haw_row(b) == before


def test_the_review_page_records_it_at_once(b, tmp_path):
    from ports import serving
    from test_ocr_corrections import call, ocr_data, up

    img = tmp_path / 'img'
    img.mkdir()
    t = serving(
        lambda port: server.serve(
            str(img),
            '2026-12-24',
            port,
            open_browser=False,
            run_dir=b.R,
            lock_held=False,
            data=dict(ocr_data(b.R), pages=3),
        )
    )
    port = t.port
    up(port)
    try:
        s = HW.section(b.R)
        st, x = call(port, '/hawaiian', {'tick': True, 'reviewer': '', 'state': s['state']})
        assert st == 400 and json.loads(x)['error'] == 'Enter your name as the reviewer first.'
        st, x = call(port, '/hawaiian', {'tick': True, 'reviewer': 'Kim', 'state': 'old'})
        assert st == 400 and 'Reload the page' in json.loads(x)['error']
        st, x = call(port, '/hawaiian', {'tick': True, 'reviewer': 'Kim', 'state': s['state']})
        assert st == 200 and json.loads(x)['hawaiian']['tick']['reviewer'] == 'Kim' and not rows(b)
        st, x = call(port, '/hawaiian', {'tick': 'yes', 'reviewer': 'Kim', 'state': s['state']})
        assert st == 200 and json.loads(x)['hawaiian']['tick'] is None  # only a tick is a tick
    finally:
        call(port, '/close', {})
        t.join(5)
    assert not t.is_alive()
