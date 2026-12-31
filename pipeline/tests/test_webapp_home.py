"""test_webapp_home.py: the home page (#45, home interface): the book list, display names, "Add a Book" (uploads), the
earlier-runs index and the app bar on every page. No book, no model: synthetic PDFs only.

    python -m pytest tests/test_webapp_home.py -q
"""

import os, io, re, sys, json, shutil, threading, http.client, hashlib
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from webapp import books as BK, home as HM, runs as RN, server as W  # noqa: E402
from test_webapp import setup, settings, get, app, wait, free_port, unver  # noqa: E402,F401  (fixtures)


def pdf_bytes(pages=1, title=None, password=None):
    import pikepdf

    p = pikepdf.new()
    for _ in range(pages):
        p.add_blank_page()
    if title:
        p.docinfo['/Title'] = title
    b = io.BytesIO()
    if password is not None:
        p.save(b, encryption=pikepdf.Encryption(owner='o', user=password))  # qpdf can't fix an encrypted file's /ID
    else:
        p.save(b, deterministic_id=True)  # 23-N1: a fixed /ID, so the same PDF written twice is byte-identical
    return b.getvalue()


def S(t, **over):
    return settings(t, **over)


# ------------------------------------------------------------------ names
@pytest.mark.parametrize(
    'title,file,want',
    [
        ('Ilokano Reference Grammar', 'ilokano.pdf', 'Ilokano Reference Grammar'),
        ('', 'colonial-legacies.pdf', 'colonial legacies'),
        ('untitled', 'a_b.pdf', 'a b'),
        ('Microsoft Word - draft3.doc', 'book.pdf', 'book'),
        ('chapter1.indd', 'book_one.pdf', 'book one'),
        ('x', 'zz.pdf', 'zz'),
        ('book.pdf', 'real-name.PDF', 'real name'),
    ],
)
def test_display_name(title, file, want):
    assert BK.display_name(title, file) == want


@pytest.mark.parametrize(
    'raw,want',
    [
        ('a b.pdf', 'a b.pdf'),
        ('../../etc/passwd.pdf', 'passwd.pdf'),
        ('.hidden.pdf', 'hidden.pdf'),
        ('x#y|z.pdf', 'x_y_z.pdf'),
        ('noext', 'noext.pdf'),
        ('a\u202eb.pdf', 'ab.pdf'),
        ('c:\\dir\\f.pdf', 'f.pdf'),
        ('...', None),
        ('', None),
        ('e\u0301.pdf', '\u00e9.pdf'),
    ],
)
def test_upload_names_are_cleaned(raw, want):
    assert BK.clean_upload_name(raw) == want


def test_long_names_are_cut_to_200_bytes():
    n = BK.clean_upload_name('é' * 300 + '.pdf')
    assert n.endswith('.pdf') and len(n.encode()) <= 200


def test_reading_an_untrusted_pdf_never_raises(tmp_path):
    (tmp_path / 'bad.pdf').write_bytes(b'%PDF-1.4 garbage')
    assert BK.read_meta(str(tmp_path / 'bad.pdf'))['unreadable'] is True
    (tmp_path / 'locked.pdf').write_bytes(pdf_bytes(password='u'))
    m = BK.read_meta(str(tmp_path / 'locked.pdf'))
    assert m['locked'] is True and m['pages'] is None
    (tmp_path / 'ok.pdf').write_bytes(pdf_bytes(3, 'A Title Here'))
    assert BK.read_meta(str(tmp_path / 'ok.pdf')) == {
        'pages': 3,
        'title': 'A Title Here',
        'locked': False,
        'protected': False,
        'draft': False,
        'unreadable': False,
        'tagged': False,
    }
    (tmp_path / 'shut.pdf').write_bytes(pdf_bytes(2, password=''))
    m = BK.read_meta(str(tmp_path / 'shut.pdf'))
    assert m['protected'] is True and m['locked'] is False and m['pages'] == 2


# ------------------------------------------------------------------ the list
def test_listing_skips_dot_folders_and_lists_a_content_once(setup):
    """Only "Add a PDF"'s folder is listed (P3, Patrick 2026-11-06); samples/ is still searched for originals by sha256."""
    s = S(setup)
    sm = setup / 'samples'
    (sm / 'g').mkdir()
    (sm / 'g' / 'a.pdf').write_bytes(pdf_bytes(2, 'Book A'))
    (sm / 'only.pdf').write_bytes(pdf_bytes(1, 'Sample Only'))
    U = setup / 'uploads'
    (U / '.incoming').mkdir(parents=True)
    (U / '.incoming' / 'x.part').write_bytes(pdf_bytes())
    (U / '.hidden').mkdir()
    (U / '.hidden' / 'h.pdf').write_bytes(pdf_bytes(1, 'Hidden'))
    (U / 'g').mkdir()
    (U / 'g' / 'a.pdf').write_bytes((sm / 'g' / 'a.pdf').read_bytes())
    (U / 'copy.pdf').write_bytes((sm / 'g' / 'a.pdf').read_bytes())
    L = BK.listing(s)
    assert [(b['name'], b['group'], b['pages'], b['file']) for b in L] == [('Book A', 'added', 2, 'copy.pdf')]
    assert json.load(open(os.path.join(s['jobs'], 'sha256-cache.json')))[str(U / 'copy.pdf')][2] == L[0]['key']
    assert BK.by_key(s, L[0]['key'])['path'] == str(U / 'copy.pdf') and BK.by_key(s, '../x') is None
    only = BK.hashes(s, [str(sm / 'only.pdf')])[str(sm / 'only.pdf')]
    assert BK.by_key(s, only) is None and RN.find_original(s, only) == str(sm / 'only.pdf')  # never listed, still found


# ------------------------------------------------------------------ Add a Book (receive)
def test_receive_names_never_overwrite_and_same_content_is_refused(setup):
    s = S(setup)
    a, b = pdf_bytes(1, 'One Book'), pdf_bytes(2, 'Two Book')
    x = BK.receive(s, io.BytesIO(a), len(a), 'my book.pdf')
    assert x['file'] == 'my book.pdf' and x['key'] == hashlib.sha256(a).hexdigest()
    side = json.load(open(setup / 'uploads' / 'my book.json'))
    assert side['sha256'] == x['key'] and side['bytes'] == len(a) and side['original_name'] == 'my book.pdf'
    y = BK.receive(s, io.BytesIO(b), len(b), 'my book.pdf')
    assert y['file'] == 'my book-2.pdf' and (setup / 'uploads' / 'my book.pdf').read_bytes() == a
    with pytest.raises(BK.Refused) as e:
        BK.receive(s, io.BytesIO(a), len(a), 'other.pdf')
    assert e.value.status == 409 and 'already in the list as "One Book"' in e.value.words
    assert not [n for n in os.listdir(setup / 'uploads' / '.incoming')]  # no .part left behind


def test_two_uploads_of_one_content_at_once_land_once(setup):
    s = S(setup)
    a = pdf_bytes(1, 'Raced')
    out = []

    def go(i):
        try:
            out.append(BK.receive(s, io.BytesIO(a), len(a), f'r{i}.pdf')['file'])
        except BK.Refused as e:
            out.append(e.status)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert (
        sorted(map(str, out)).count('409') == 3
        and len([n for n in os.listdir(setup / 'uploads') if n.endswith('.pdf')]) == 1
    )


def test_receive_refuses_a_non_pdf_a_short_body_a_big_file_and_no_space(setup, monkeypatch):
    s = S(setup, upload_max_mb=1)
    with pytest.raises(BK.Refused) as e:
        BK.receive(s, io.BytesIO(b'hello there'), 11, 'x.pdf')
    assert e.value.status == 415
    with pytest.raises(BK.Refused) as e:
        BK.receive(s, io.BytesIO(b'%PDF-1.4'), 100, 'x.pdf')
    assert e.value.status == 400
    with pytest.raises(BK.Refused) as e:
        BK.receive(s, io.BytesIO(b''), 2 * 1024 * 1024, 'x.pdf')
    assert e.value.status == 413
    monkeypatch.setattr(BK.shutil, 'disk_usage', lambda p: shutil._ntuple_diskusage(10, 10, 5))
    with pytest.raises(BK.Refused) as e:
        BK.receive(s, io.BytesIO(b'%PDF-1.4'), 8, 'x.pdf')
    assert e.value.status == 507 and 'enough space' in e.value.words
    assert not [n for n in os.listdir(setup / 'uploads') if n.endswith('.pdf')]


def test_temporary_names_never_end_in_pdf():
    src = open(os.path.join(HERE, 'webapp', 'books.py'), encoding='utf-8').read()
    assert "secrets.token_hex(8) + '.part'" in src


# ------------------------------------------------------------------ the upload route: four checks, each required
def raw(port, headers, body=b'', send_len=True):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        c.putrequest('POST', '/api/upload', skip_host=True, skip_accept_encoding=True)
        c.putheader('Host', f'127.0.0.1:{port}')
        for k, v in headers.items():
            c.putheader(k, v)
        if send_len and 'Content-Length' not in headers:
            c.putheader('Content-Length', str(len(body)))
        c.endheaders(body)
        r = c.getresponse()
        return r.status, json.loads(r.read() or b'{}')
    finally:
        c.close()


def test_upload_route_checks(app):
    port = app['port']
    good = {'Content-Type': 'application/pdf', 'X-Pdfrem-Upload': '1', 'X-Pdfrem-Filename': 'up%20one.pdf'}
    body = pdf_bytes(1, 'Uploaded Book')
    assert (
        raw(port, {**good, 'Content-Type': 'text/plain'}, b'%PDF-1.4 a form post')[0] == 415
    )  # a cross-site form's type
    assert raw(port, {k: v for k, v in good.items() if k != 'X-Pdfrem-Upload'}, body)[0] == 403  # no custom header
    assert raw(port, {**good, 'Origin': 'http://evil.example'}, body)[0] == 403  # local_request
    assert raw(port, {**good, 'Content-Length': '1e9'}, body, send_len=False)[0] == 411
    assert raw(port, {**good, 'Content-Length': str(2 * 1024**4)}, b'', send_len=False)[0] == 413
    assert raw(port, {**good, 'Transfer-Encoding': 'chunked'}, b'0\r\n\r\n', send_len=False)[0] == 411
    st, d = raw(port, good, body)
    assert st == 201 and d['book']['name'] == 'Uploaded Book' and d['book']['file'] == 'up one.pdf'
    assert (app['t'] / 'uploads' / 'up one.pdf').read_bytes() == body
    st, d = raw(port, good, body)
    assert st == 409 and 'already in the list' in d['error']


# ------------------------------------------------------------------ the home page and the app bar
def test_home_page_lists_books_and_runs(app):
    t = app['t']
    (t / 'uploads').mkdir(exist_ok=True)
    (t / 'uploads' / 's.pdf').write_bytes(pdf_bytes(4, 'Sample Title'))
    st, b, h = get(app['port'], '/')
    page = unver(b)
    assert (
        st == 200
        and 'Sample Title' in page
        and 'Source PDF: s.pdf' in page
        and 'data-dialog="/api/form?what=run&amp;book=' in page
    )
    assert 'aria-label="App"' not in page and '>Home page<' not in page  # P1: no way home on the home page itself
    assert (
        '<script src="/app/home.js"></script>' in page.split('</head>')[0]
        and "script-src 'self'" in h['Content-Security-Policy']
    )  # 15: in the head
    assert (
        page.index('id="hm-books-h"')
        < page.index('id="hm-first"')
        < page.index('<script>Pdfrem.homeActive()</script>')
        < page.index('id="hm-runs-h"')
    )  # drawn right there; #203: after Upload a PDF
    assert 'My Workspace' in page and '/run/book/r1/' in page and 'None' not in page
    assert get(app['port'], '/app/home.js')[0] == 200
    st, b, _ = get(app['port'], '/?q=nothing-matches-this')
    assert st == 200 and '0 runs matching' in b.decode()


@pytest.mark.parametrize(
    'path', ['/run/book/r1/', '/run/book/r1/review.md', '/run/old/r0/', '/run/book/r1/download?what=nope']
)
def test_every_app_page_has_the_way_home(app, path):
    st, b, _ = get(app['port'], path)
    page = b.decode()
    assert page.count('<nav class="pp-appbar" aria-label="App">' + HM.home_btn()) == 1, path  # #223: the house


def test_home_page_beside_review_mds_title_and_in_a_previous_results_bar(app):
    """review.md in a page (current or previous result) has "Home page" and right below it "Back to the run page" beside
    its title, as the evaluation page, with its links under the title. On a previous result's dashboard "Home page" is in
    the page's own bar, after the bar's other buttons (Patrick, 2026-11-11), and nothing takes the app bar's place (review
    18 R1): the skip link is followed by the page's own header. A report whose text holds the bar's marker still gets the
    app bar: the marker counts only inside a tag."""
    port, R = app['port'], app['R']
    head = (
        W.SKIP
        + '<header class="md-hd"><nav class="pp-appbar" aria-label="App">'
        + HM.home_btn()
        + HM.run_btn('/run/book/r1/')
        + '</nav><h1>'
    )
    page = get(port, '/run/book/r1/review.md')[1].decode()
    assert (
        head in page
        and page.index('</h1>') < page.index('>The plain file</a>') < page.index('</header>')
        and 'Dashboard</a>' not in page
    )
    (R / 'reviews' / 'versions' / '001').mkdir(parents=True, exist_ok=True)
    (R / 'reviews' / 'versions' / '001' / 'review.md').write_text('# Review')
    page = get(port, '/run/book/r1/reviews/versions/001/review.md')[1].decode()
    assert head in page and page.index('</h1>') < page.index("This previous result's dashboard</a>") < page.index(
        '>The plain file</a>'
    ) < page.index('</header>')
    (R / 'reviews' / 'versions' / '001' / 'review.html').write_text(
        '<html><body>' + W.SKIP + '<header><h1>r1</h1></header><main>x</main></body></html>'
    )
    page = get(port, '/run/book/r1/reviews/versions/001/review.html')[1].decode()
    assert (
        'aria-label="App"' not in page and '>Home page<' not in page and 'pp-appbar-gap' not in page
    )  # panel.js draws it in the bar
    assert W.SKIP + '<header>' in page
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert (
        'Back to the current result</a> <span id="pp-vact"></span> \' +\n    \'<a class="pp-btn hd-home" id="pp-vhome" href="/" title="Home page">\' + HOUSE + \'<span class="vh">Home page</span></a></p>\''
    ) in js  # a space before each
    css = open(os.path.join(HERE, 'webapp', 'panel.css'), encoding='utf-8').read()
    assert 'pp-appbar-gap' not in css and '@media (min-width: 601px) { #pp-vback { margin-left: 3px; } }' in css
    assert (
        '@media (min-width: 601px) { #pp-vreview, #pp-vhome, .pp-vbusy { margin-left: 9px; } }' in css
    )  # the busy sentence too (review 20 L1)
    assert '<span class="pp-vbusy">· A job for this run is running or waiting: see the current result.</span>' in js
    text = W.with_appbar(
        '<body>' + W.SKIP + '<main><p>a note: data-appbar="bar"</p></main></body>'
    )  # escaped book text
    assert 'aria-label="App"' in text


def test_appbar_follows_the_skip_link():
    p = W.with_appbar('<body>' + W.SKIP + '<main>x</main></body>')
    assert p.index(W.SKIP) < p.index('aria-label="App"') < p.index('<main>')
    assert W.with_appbar(p) == p


def test_index_rows_and_cache(setup):
    s = S(setup)
    R = setup / 'runs' / 'bk' / 'l1'
    R.mkdir(parents=True)
    (R / 'record.json').write_text(
        json.dumps(
            {
                'document': {'file': 'bk.pdf', 'sha256': 'a' * 64},
                'run': {'started': '2026-11-01T10:00:00', 'usage': {'cost_usd': 0.25}},
                'cost_total_usd': 0.25,
            }
        )
    )
    W2 = setup / 'runs' / 'bk' / 'l2'
    W2.mkdir()
    (W2 / 'workorder.ai.json').write_text('{}')
    E = setup / 'runs' / 'bk' / 'l3'
    E.mkdir()
    (E / 'run.json').write_text(
        json.dumps({'started': '2026-11-02T10:00:00', 'estimate': {'worst_case_total_usd': 0.5}})
    )
    I = setup / 'runs' / 'bk' / 'l4'
    (I / '_intake').mkdir(parents=True)
    (I / '_intake' / 'intake.json').write_text(json.dumps({'status': 'stopped', 'original': {'file': 'bk.pdf'}}))
    (setup / 'runs' / 'deep' / 'x' / 'y').mkdir(parents=True)
    (setup / 'runs' / 'deep' / 'x' / 'y' / 'record.json').write_text('{}')
    rows = {r['run']: r for r in HM.index(s)['runs']}
    assert set(rows) == {'bk/l1', 'bk/l2', 'bk/l3', 'bk/l4'}
    assert (
        rows['bk/l1']['words'] == 'Not Ready'
        and rows['bk/l1']['cost'] == 0.25
        and rows['bk/l2']['words'] == 'Ready to Review'
    )
    assert rows['bk/l3']['words'] == 'Estimate Ready' and rows['bk/l4']['words'] == 'Stopped: Needs a Person'
    assert os.path.isfile(os.path.join(s['jobs'], 'home-index.json'))
    (W2 / 'review.json').write_text('{}')
    (W2 / 'record.json').write_text(json.dumps({'document': {'file': 'bk.pdf'}}))
    assert {r['run']: r for r in HM.index(s)['runs']}['bk/l2']['words'] == 'Not Ready'  # the cache follows the records


def test_a_batch_whose_books_all_stopped_is_stopped(setup):
    """A batch is "Estimate Ready" only when a book has an estimate; every book stopped at intake: "Stopped"."""
    s = S(setup)
    for n in ('a', 'b'):
        I = setup / 'runs' / 'batches' / 'bx' / n / '_intake'
        I.mkdir(parents=True)
        (I / 'intake.json').write_text(json.dumps({'status': 'stopped', 'original': {'file': f'{n}.pdf'}}))
    assert {b['label']: b for b in HM.index(s)['batches']}['bx']['state'] == 'Stopped'


def test_a_batch_says_how_many_of_its_pdfs_stopped(setup):
    """Blind QA #10: one PDF of three failed and the row said only "2 of 3 Ready to Review"."""
    s = S(setup)
    B = setup / 'runs' / 'batches' / 'by'
    for n in ('a', 'b'):
        (B / n).mkdir(parents=True)
        (B / n / 'workorder.ai.json').write_text('{}')
    (B / 'c' / '_intake').mkdir(parents=True)
    (B / 'c' / '_intake' / 'intake.json').write_text(json.dumps({'status': 'skipped', 'original': {'file': 'c.pdf'}}))
    assert {b['label']: b for b in HM.index(s)['batches']}['by']['state'] == '2 of 3 Ready to Review · 1 stopped'
    # and the PDF's own page says why, from the log the batch kept of it, once the batch is over
    from webapp import runs

    run, R = 'batches/by/c', str(B / 'c')
    page = lambda: runs.pending_state(s, run, R)
    (B / 'c.log').write_text('▶ 1/5 audit (no model)\nrefusing verify: saved replies: wrong original PDF\n')
    assert page()['failure'] is None  # it may still be running in a terminal
    (B / 'summary.md').write_text('x')
    os.utime(B / 'c.log', (1, 1))
    f = page()['failure']
    assert (
        f['heading'] == "Stopped at the AI request: the saved reply doesn't fit this PDF" and page()['phase'] == 'batch'
    )
    (B / 'c.log').write_text('▶ 1/5 audit (no model)\nboom\n')
    os.utime(B / 'c.log', (1, 1))
    f = page()['failure']
    assert f['next'] == [] and 'Try again' not in f['todo'] and 'new run of this PDF from the home page' in f['todo']
    (B / 'c' / 'record.json').write_text('{}')
    from webapp import failures

    assert failures.of_batch(s, R) is None


def test_a_pdf_with_a_run_says_so_before_a_new_one(setup):
    """Blind QA #11: a second run of the same PDF could be paid for without a word about the first."""
    from webapp import newrun as NR, books as BK

    s = S(setup)
    p = setup / 'uploads' / 'again.pdf'
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(pdf_bytes())
    key = next(x['key'] for x in BK.listing(s) if x['file'] == 'again.pdf')
    assert 'already has' not in NR.form_part(s, key)
    for n in ('t1', 't2'):
        R = setup / 'runs' / 'again' / n
        (R / '_intake').mkdir(parents=True)
        (R / 'workorder.ai.json').write_text('{}')
        (R / '_intake' / 'intake.json').write_text(
            json.dumps({'status': 'done', 'original': {'file': 'again.pdf', 'sha256': key}})
        )
        if n == 't1':
            f = NR.form_part(s, key)
            assert (
                'This PDF already has a run: t1 (Ready to Review). <a href="/run/again/t1/">Open it<span class="vh">: t1</span></a>'
                in f
            )
    f = NR.form_part(s, key)
    assert 'This PDF already has 2 runs:' in f and f.count('>Open it<') == 2
    f = NR.form_part(s, '', run='again/t1') if NR.book_of_run(s, 'again/t1') else ''
    assert 'again/t1/' not in f  # not the run the form was opened from


def test_a_run_waiting_for_a_new_estimate_says_so_on_home(setup):
    """07 L3 (05 M2): a needs-spend run's home row tells the person what to do."""
    from webapp import jobs

    s = settings(setup)
    (setup / 'runs' / 'bk' / 'r1').mkdir(parents=True)
    j = jobs.create(s['jobs'], 'estimate', 'bk/r1', ['true'], {}, R=str(setup / 'runs' / 'bk' / 'r1'))
    jobs.update(s['jobs'], j['id'], status='needs-spend')
    rows = [{'run': 'bk/r1', 'finished': False, 'status': 'Estimate Ready', 'words': 'Estimate Ready'}]
    HM.over(s, rows)
    assert rows[0]['words'] == 'Waiting: open it and select "Get a new estimate"'


@pytest.mark.parametrize(
    'row,g',
    [
        ({'status': 'Estimate Ready'}, 'not-started'),
        ({'status': 'Running', 'active': True}, 'processing'),
        ({'status': 'Queued', 'active': True}, 'processing'),
        ({'status': 'Ready to Review'}, 'waiting-review'),
        ({'status': 'AI Suggestions Missing'}, 'waiting-review'),
        ({'status': 'Not Ready', 'session_open': True}, 'waiting-review'),
        ({'status': 'Ready', 'session_open': True}, 'waiting-review'),
        ({'status': 'Cleared', 'session_open': True}, 'done'),
        ({'status': 'Running', 'active': True, 'session_open': True}, 'processing'),
        ({'status': 'Waiting for a Language'}, 'in-progress'),
        ({'status': 'Reviewed'}, 'in-progress'),
        ({'status': 'Stopped'}, 'in-progress'),
        ({'status': 'Stopped Before It Finished'}, 'in-progress'),
        ({'status': 'Not Ready'}, 'in-progress'),
        ({'status': 'Pending Evaluation'}, 'in-progress'),
        ({'status': 'Ready'}, 'done'),
        ({'status': 'Shipped'}, 'done'),
        ({'status': 'Failed'}, 'failed'),
    ],
)
def test_status_groups(row, g):
    """D6 (Patrick, 2026-11-06): Done is Ready or Shipped only; an interrupted run is In Progress, not Failed. #203: a waiting
    review, a run held for missing AI suggestions or an open Review again session is Ready to Review; a language
    question and a reviewed, unapplied run stay In Progress."""
    assert HM.group_of(row) == g


def test_a_queued_run_says_its_place_in_line_in_its_own_pill(setup):
    """Patrick, 2026-12-22: "Queued (#2)" inside the pill, plain "Queued" with no place; still counted under "Processing"."""
    from webapp import jobs

    assert HM.pill('processing', 'Queued (#2)') == '<span class="hm-pill hm-g-queued">Queued (#2)</span>'
    assert (
        HM.pill('processing', 'Queued') == '<span class="hm-pill hm-g-queued">Queued</span>'
        and jobs.queued_words() == 'Queued'
    )
    assert HM.pill('processing', 'Processing') == '<span class="hm-pill hm-g-processing">Processing</span>'
    s = S(setup)
    for n in ('q1', 'q2'):
        R = setup / 'runs' / 'bk' / n
        R.mkdir(parents=True)
        (R / 'run.json').write_text('{}')
        jobs.create(s['jobs'], 'estimate', f'bk/{n}', ['true'], {}, R=str(R))
    rows = [r for r in HM.index(s)['runs'] if r['run'] in ('bk/q1', 'bk/q2')]
    assert sorted(r['words'] for r in rows) == ['Queued (#1)', 'Queued (#2)'] and {HM.group_of(r) for r in rows} == {
        'processing'
    }
    page = HM.page(s)
    assert '>Processing (2)' in page and page.count('class="hm-pill hm-g-queued">Queued (#') == 2
    tabs = page[page.index('aria-label="Filter by Status"') :]
    assert 'Queued' not in tabs[: tabs.index('</div>')]


def test_active_review_and_ocr_jobs_wait_for_review_until_past_finish(setup):
    """UI Fix 2 + review 02 M2, #203: active review / ocr server jobs are 'Ready to Review' on the home page (single runs
    and batches; In Progress before #203), switching to 'Processing' once a running review is past Finish; non-person jobs
    remain 'Processing'."""
    from webapp import jobs

    s = S(setup)
    for name, kind, st in (
        ('revq', 'review', 'queued'),
        ('revr', 'review', 'running'),
        ('ocrq', 'ocr', 'queued'),
        ('ocrr', 'ocr', 'running'),
    ):
        R = setup / 'runs' / 'bk' / name
        R.mkdir(parents=True)
        (R / 'workorder.ai.json').write_text('{}')
        j = jobs.create(s['jobs'], kind, f'bk/{name}', ['true'], {}, counted=False, R=str(R))
        if st == 'running':
            jobs.update(s['jobs'], j['id'], status='running', started='2026-12-01T10:00:00')
    # Finished run with a Review again job past Finish -> Processing (M2)
    Rp = setup / 'runs' / 'bk' / 'past'
    (Rp / 'reviews' / 'sessions').mkdir(parents=True)
    (Rp / 'record.json').write_text(json.dumps({'document': {'file': 'bk.pdf'}}))
    (Rp / 'reviews' / 'sessions' / '002.json').write_text(
        json.dumps({'id': '002', 'status': 'finished', 'finished': '2026-12-01T10:05:00'})
    )
    jp = jobs.create(s['jobs'], 'review', 'bk/past', ['true'], {}, counted=False, R=str(Rp))
    jobs.update(s['jobs'], jp['id'], status='running', started='2026-12-01T10:00:00')
    # Batch with one PDF whose review page is open -> batch is 'waiting-review' (#203)
    Rb = setup / 'runs' / 'batches' / 'b1' / 'x'
    Rb.mkdir(parents=True)
    (Rb / 'workorder.ai.json').write_text('{}')
    jb = jobs.create(s['jobs'], 'review', 'batches/b1/x', ['true'], {}, counted=False, R=str(Rb))
    jobs.update(s['jobs'], jb['id'], status='running', started='2026-12-01T10:00:00')
    # Non-person apply job -> Processing
    Ra = setup / 'runs' / 'bk' / 'app'
    Ra.mkdir(parents=True)
    (Ra / 'workorder.ai.json').write_text('{}')
    jobs.create(s['jobs'], 'apply', 'bk/app', ['true'], {}, R=str(Ra))
    idx = HM.index(s)
    by = {r['run']: r for r in idx['runs']}
    for name in ('revq', 'revr', 'ocrq', 'ocrr'):
        assert HM.group_of(by[f'bk/{name}']) == 'waiting-review' and not by[f'bk/{name}'].get('active')
    assert HM.group_of(by['bk/past']) == 'processing' and by['bk/past']['status'] == 'Running'
    assert HM.group_of(by['bk/app']) == 'processing'
    b1 = {b['label']: b for b in idx['batches']}['b1']
    assert b1['group'] == 'waiting-review' and b1['state'] == '1 of 1 Ready to Review'
    html_page = HM.page(s)
    assert '<span class="hm-pill hm-g-waiting-review">Ready to Review</span>' in html_page
    assert (
        html_page.index('>Processing (') < html_page.index('>Ready to Review (') < html_page.index('>In Progress (')
    )  # the filters, in order


def test_an_open_review_again_session_waits_for_review(setup):
    """#203: a finished run with a Review again session left open (no job running) is Ready to Review; once the
    session is finished it is its release status again, read anew (the sessions folder is in the cache key)."""
    s = S(setup)
    R = setup / 'runs' / 'bk' / 'again'
    (R / 'reviews' / 'sessions').mkdir(parents=True)
    (R / 'record.json').write_text(json.dumps({'document': {'file': 'bk.pdf'}}))
    sp = R / 'reviews' / 'sessions' / '002.json'
    sp.write_text(json.dumps({'id': '002', 'status': 'open'}))
    row = {r['run']: r for r in HM.index(s)['runs']}['bk/again']
    assert row['session_open'] and HM.group_of(row) == 'waiting-review'
    tmp = R / 'reviews' / 'sessions' / '002.json.tmp'
    tmp.write_text(json.dumps({'id': '002', 'status': 'finished'}))
    os.replace(tmp, sp)  # as core.save writes it
    os.utime(R / 'reviews' / 'sessions', ns=(1, 1))  # the folder's time changed for sure
    row = {r['run']: r for r in HM.index(s)['runs']}['bk/again']
    assert not row['session_open'] and HM.group_of(row) != 'waiting-review'


def test_workspace_switch_filter_and_pills(app):
    t = app['t']
    S(t)
    page = get(app['port'], '/')[1].decode()
    assert 'My Workspace' in page and 'aria-pressed="true">Single Runs' in page and 'Date Created' in page
    assert 'class="hm-pill hm-g-' in page and 'Source PDF Filename' not in page
    assert 'Sample Books' not in page and 'Earlier Runs' not in page
    page = get(app['port'], '/?view=batches')[1].decode()
    assert 'aria-pressed="true">Batches' in page and 'Batch Name' in page
    page = get(app['port'], '/?group=done')[1].decode()
    assert '<p class="pp-note">0 runs · Done</p>' in page  # T1: a middle dot


def test_run_page_header_is_the_apps(app):
    """P7: review.html's own header (a file name, the prompt, the model, the run label) is replaced as served; the file
    on disk is unchanged."""
    t = app['t']
    R = t / 'runs' / 'book' / 'r1'
    (R / 'review.html').write_text(
        '<!doctype html><title>Review: book.pdf</title><body><header class="top"><h1>Review: book.pdf</h1>'
        '<div class="meta">run book/r1 · 12 pages · model anthropic/x · prompt workorder_v10.md</div></header><main>m</main></body>'
    )
    before = (R / 'review.html').read_bytes()
    page = get(app['port'], '/run/book/r1/')[1].decode()
    assert 'Review: book.pdf' not in page and 'workorder_v10' not in page and 'anthropic/x' not in page
    assert (
        'class="top pp-head pp-hd pp-run-hd hdr-bl"' in page
        and '<dt>Pages</dt><dd>12</dd>' in page
        and '<dt>Run Name</dt><dd>r1</dd>' in page
    )
    assert (R / 'review.html').read_bytes() == before
    # #223 B3 (the design's final header): the house inside the header, left of the name; the details as labeled facts;
    # one app bar
    hd = page[page.index('<header class="top pp-head pp-hd pp-run-hd hdr-bl">') : page.index('</header>')]
    assert (
        '<div class="hd-row"><nav class="pp-appbar" aria-label="App">' + HM.home_btn() + '</nav><h1>' in hd
        and page.count('aria-label="App"') == 1
    )
    assert (
        '<dl class="hd-facts"><div class="hd-f"><dt>Run Name</dt><dd>r1</dd></div><div class="hd-f"><dt>Pages</dt><dd>12</dd></div>'
        '<div class="hd-f"><dt>AI Cost</dt><dd>not recorded</dd></div></dl>'
    ) in hd


def test_a_job_recorded_before_the_wording_changed_reads_the_new_way():
    assert (
        RN.shown('Start remediation: the AI call') == RN.shown('Start remediation: the AI request') == 'AI Remediation'
    )


def test_every_pages_top_is_on_the_canvas(app):
    """Patrick, 2026-12-22: no bar across the page and nothing that stays while scrolling; the house, and right below it the
    page's other button, left of the name, on every page but Home (its own top) and the Review Page (its own bar)."""
    css = open(os.path.join(HERE, 'webapp', 'panel.css'), encoding='utf-8').read()
    top = re.search(r'^header\.top\.pp-run-hd\.hdr-bl \{([^}]*)\}', css, re.M).group(1)
    for want in (
        'position: static;',
        'max-width: 1200px;',
        'padding: var(--gap) 16px 0;',
        'border: 0;',
        'background: none;',
    ):
        assert want in top, want
    assert re.search(
        r'^header\.top\.pp-run-hd\.hdr-bl \.pp-appbar \{[^}]*grid-area: 1 / 1[^}]*flex-flow: column;', css, re.M
    )
    assert '.hd-home.pp-btn { position: relative;' not in css  # no offset of its own
    for path in ('/settings', '/run/old/r0/', '/run/book/r1/checks', '/batch/b1/', '/run/batches/b1/x/'):
        page = get(app['port'], path)[1].decode()
        assert (
            page.count(
                '<header class="top pp-head pp-hd pp-run-hd hdr-bl"><div class="hd-in"><div class="hd-row"><nav class="pp-appbar" aria-label="App">'
                + HM.home_btn()
            )
            == 1
        ), path
        assert page.count('<h1>') == 1 and page.count('aria-label="App"') == 1, path


def test_the_home_page_is_the_upload_card_then_my_workspace(app):
    """Patrick, 2026-12-22: the app's name and what it does in the middle, "Settings" alone at the right (2026-12-24), and
    the cards at full width, one under the other; no "Continue Your Work" card, and New Run stays a pop-up."""
    page = get(app['port'], '/')[1].decode()
    top = page[page.index('<header') : page.index('</header>')]
    assert '<h1>PDF Accessibility Remediation</h1>' in top and 'Preparing PDFs for WCAG 2.1 AA and ADA Title II' in top
    assert (
        top.count('hd-home') == 1 and 'href="/settings"' in top and '<button' not in top and HM.home_btn() not in page
    )
    assert page.index('>Upload a PDF</h2>') < page.index('>My Workspace</h2>') and 'Continue Your Work' not in page


def test_run_details_in_plain_words(setup):
    """Q6: Run Name, pages, when it ran, the AI by its plain name and the AI cost with the max estimated cost; a saved
    reply says so; nothing recorded is left out, never "None"."""
    s = S(setup)
    R = setup / 'runs' / 'mm' / 'r1'
    R.mkdir(parents=True)
    (R / 'record.json').write_text(
        json.dumps(
            {
                'document': {'file': 'mm.pdf', 'pages': 321},
                'run': {
                    'started': '2026-11-06T21:29:05',
                    'model': 'anthropic/claude-sonnet-5.5',
                    'usage': {'cost_usd': 0.27},
                    'estimate': {'worst_case_total_usd': 0.61},
                },
                'cost_total_usd': 0.27,
            }
        )
    )
    assert RN.details(s, 'mm/r1', str(R)) == [
        'r1',
        '321 pages',
        'Run on November 6, 2026, at 9:29 PM',
        'AI Model: Claude Sonnet 5.5',
        'AI Cost: $0.27 (max estimated $0.61)',
    ]
    rec = json.loads((R / 'record.json').read_text())
    rec['run']['estimate']['expected'] = {'usd': 0.31}
    (R / 'record.json').write_text(json.dumps(rec))
    assert RN.details(s, 'mm/r1', str(R))[-1] == 'AI Cost: $0.27 (expected $0.31, max estimated $0.61)'
    rec = json.loads((R / 'record.json').read_text())
    rec['run']['response_from'] = '../x/reply.txt'
    (R / 'record.json').write_text(json.dumps(rec))
    assert RN.details(s, 'mm/r1', str(R))[-1] == 'AI Cost: none (a saved reply was used)'
    E = setup / 'runs' / 'mm' / 'e1'
    E.mkdir()
    (E / 'run.json').write_text(json.dumps({'started': '2026-11-07T09:00:00', 'estimate': {}}))
    assert RN.details(s, 'mm/e1', str(E)) == [
        'e1',
        'Run on November 7, 2026, at 9:00 AM',
    ]  # an estimate only: no AI yet
    assert RN.model_words('google/gemini-3.1-pro-preview') == 'Gemini 3.1 Pro Preview' and RN.model_words(None) is None


def test_run_details_of_a_run_with_no_ai_request(setup):
    """A PDF edited by hand, brought back for review (decide.py --no-model): its header says there was no AI request, never
    "$0.00" or a model; waiting for its review (run.json only) and finished (record.json) alike."""
    s = S(setup)
    R = setup / 'runs' / 'mm' / 'he1'
    R.mkdir(parents=True)
    run = {
        'started': '2026-11-09T10:00:00',
        'no_model': 'no AI call: a PDF edited by hand, brought back for review',
        'model': None,
        'usage': {'cost_usd': 0},
    }
    (R / 'run.json').write_text(json.dumps(run))
    assert RN.details(s, 'mm/he1', str(R))[-1] == 'AI Cost: none (no AI request: a PDF edited by hand)'
    (R / 'record.json').write_text(
        json.dumps({'document': {'file': 'mm.pdf', 'pages': 321}, 'run': run, 'cost_total_usd': 0})
    )
    d = RN.details(s, 'mm/he1', str(R))
    assert d[-1] == 'AI Cost: none (no AI request: a PDF edited by hand)' and not any(
        x.startswith('AI Model') for x in d
    )


def test_a_batch_pdfs_header_and_the_batch_page_header(app):
    """Q8, Q9, S4, and Patrick (09, replacing S3): a batch PDF's run page has the house on its title row, as a single run
    does, and says "Assigned to the batch" with "Show/Hide the PDF list (N)" on the batch line under the facts (no "Open
    the batch page", no house there); the batch page's top has "Home page", then the list's button, beside
    "Batch: <name>" (Patrick, 2026-12-22)."""
    page = get(app['port'], '/run/batches/b1/x/')[1].decode()
    hd = page[
        page.index('<header class="top pp-head pp-hd pp-run-hd hdr-bl">') : page.index('</header>')
    ]  # #223: the run page's header
    line = hd[hd.index('<div class="pp-hd-batch">') :]
    line = line[: line.index('</div>')]
    assert line.index('Assigned to the batch "b1"') < line.index('id="bn-toggle"') and HM.home_btn() not in line
    assert 'Open the batch page' not in page and 'Part of the batch' not in page and page.count('aria-label="App"') == 1
    top = hd[hd.index('<div class="hd-row">') : hd.index('</h1></div>')]
    assert top.index(HM.home_btn()) < top.index('<h1>') and 'PDF list' not in top and 'Hide the PDF list' in line
    assert hd.index('<dl class="hd-facts">') < hd.index('<div class="pp-hd-batch">')  # the batch line under the facts
    assert (
        page.index('Skip to the content') < page.index('id="pp-bnav"') < page.index('<header')
    )  # the side list: never in the header
    bp = get(app['port'], '/batch/b1/')[1].decode()
    hd = bp[bp.index('<header') : bp.index('</header>')]
    assert (
        '<h1>Batch: ' in hd
        and hd.index(HM.home_btn()) < hd.index('id="bn-toggle"') < hd.index('<h1>')
        and bp.count('aria-label="App"') == 1
    )
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert 'AI Cost: ' not in js and 'Part of the batch' not in js  # Q7: the cost is in the header now


# ------------------------------------------------------------------ Patrick's test, 2026-11-07: Q1, Q3, Q4
def jpost(port, path, body):
    st, b, _ = get(port, path, method='POST', headers={'Content-Type': 'application/json'}, body=json.dumps(body))
    return st, json.loads(b or b'{}')


def test_the_pdf_section_and_its_menus(app):
    """Q1, Q3, Q4: the drop zone (several PDFs, "Choose PDFs" the keyboard path), "Upload a PDF", the narrow Select column,
    "New batch", and a "⋯" menu button per row (Edit name, Move to Trash) in place of the row's own buttons."""
    t = app['t']
    (t / 'uploads').mkdir(exist_ok=True)
    for n in ('a', 'b'):
        (t / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n.upper()}'))
    page = get(app['port'], '/')[1].decode()
    assert (
        '<h2 id="hm-books-h">Upload a PDF</h2>' in page
        and 'id="hm-drop"' in page
        and '>Choose PDFs</button> <span>or drag PDFs here</span>' in page
    )
    assert (
        "A copy goes into the app's folder; the file you choose is not changed." in page
        and 'accept="application/pdf,.pdf" multiple hidden' in page
    )
    assert (
        'New batch</button>' in page
        and 'Select two or more PDFs first.' in page
        and '<th scope="col" class="hm-sel">Select</th>' in page
    )
    assert 'Edit the Name' not in page and 'New batch with' not in page and '>Move to Trash</button></td>' not in page
    assert (
        page.count('aria-haspopup="menu" aria-expanded="false"') >= 3 and 'aria-label="More actions for Book A"' in page
    )
    assert (
        'role="menuitem" tabindex="-1" data-edit="pdf"' in page
        and 'role="menuitem" tabindex="-1" data-trash="pdf"' in page
    )
    assert 'data-edit="run" data-run="book/r1"' in page and 'data-trash="run" data-run="book/r1"' in page
    bp = get(app['port'], '/?view=batches')[1].decode()
    assert 'data-edit="batch" data-label="b1"' in bp and 'data-trash="batch" data-label="b1"' in bp
    assert 'hm-danger' not in page + bp  # "Move to Trash" in the text's colour, as "Edit name"
    keys = {b['name']: b['key'] for b in BK.listing(S(t))}
    page = get(app['port'], '/?added=' + keys['Book B'])[
        1
    ].decode()  # just added: first, highlighted, its name box opens
    assert (
        page.index('Book B') < page.index('Book A') and page.count('data-new="1"') == 1 and 'Added "Book B"</p>' in page
    )
    assert get(app['port'], '/book?key=' + keys['Book A'])[2].get('Location') == '/'  # the name page went away


def test_edit_name_for_runs_and_batches_changes_only_the_shown_name(app):
    """Q4: My Workspace's Edit name sets the plain name, never the folder; a batch's PDF is named by its batch."""
    from webapp import names as NM

    t = app['t']
    s = S(t)
    assert jpost(app['port'], '/api/rename/run', {'run': 'book/r1', 'name': '  Spring  check '}) == (
        200,
        {'name': 'Spring check'},
    )
    assert NM.run_name(s, 'book/r1') == 'Spring check' and (t / 'runs' / 'book' / 'r1').is_dir()
    assert 'Spring check' in get(app['port'], '/')[1].decode()
    assert jpost(app['port'], '/api/rename/batch', {'label': 'b1', 'name': 'First batch'}) == (
        200,
        {'name': 'First batch'},
    )
    assert NM.batch_name(s, 'b1') == 'First batch' and (t / 'runs' / 'batches' / 'b1').is_dir()
    assert jpost(app['port'], '/api/rename/run', {'run': 'batches/b1/x', 'name': 'x'})[0] == 409  # named by its batch
    assert jpost(app['port'], '/api/rename/run', {'run': '../etc', 'name': 'x'})[0] == 409
    assert jpost(app['port'], '/api/rename/batch', {'label': 'nope', 'name': 'x'})[0] == 409
    assert jpost(app['port'], '/api/rename/run', {'run': 'book/r1', 'name': '   '}) == (
        409,
        {'error': 'Type a name first.'},
    )


def test_an_upload_says_when_the_pdf_is_locked(app):
    good = {'Content-Type': 'application/pdf', 'X-Pdfrem-Upload': '1', 'X-Pdfrem-Filename': 'locked.pdf'}
    st, d = raw(app['port'], good, pdf_bytes(1, 'Locked', password='pw'))
    assert st == 201 and d['book']['locked'] is True and d['book']['unreadable'] is False


def test_a_protected_pdf_is_listed_with_its_reason_and_starts_nothing(app, setup):
    """It opens, but is encrypted: no "New run", no tick box, and neither New Run nor New Batch takes it."""
    from webapp import batches as BT, newrun as NR

    s = settings(app['t'])
    good = {'Content-Type': 'application/pdf', 'X-Pdfrem-Upload': '1', 'X-Pdfrem-Filename': 'shut.pdf'}
    st, d = raw(app['port'], good, pdf_bytes(1, 'Shut Book', password=''))
    assert st == 201 and d['book']['protected'] is True and d['book']['locked'] is False
    st, o = raw(app['port'], dict(good, **{'X-Pdfrem-Filename': 'open.pdf'}), pdf_bytes(1, 'Open Book'))
    page = get(app['port'], '/')[1].decode()
    row = next(r for r in page.split('<tr') if 'Shut Book' in r and '<td' in r)
    assert 'Protected: its settings restrict how it may be used. Add an unprotected copy.' in row
    assert '>New run<' not in row and 'type="checkbox"' not in row
    with pytest.raises(ValueError, match='This PDF is protected. It opens, but'):
        NR.start_estimate(s, [], d['book']['key'], 'try')
    with pytest.raises(ValueError, match='"Shut Book" is protected'):
        BT.start(s, [], [o['book']['key'], d['book']['key']], 'try')


def test_a_protected_pdf_added_before_the_check_is_read_again(app):
    """#227: the books cache of an older app doesn't say that a PDF is protected."""
    from webapp import books as BK

    s = settings(app['t'])
    st, d = raw(
        app['port'],
        {'Content-Type': 'application/pdf', 'X-Pdfrem-Upload': '1', 'X-Pdfrem-Filename': 'shut.pdf'},
        pdf_bytes(1, 'Shut Book', password=''),
    )
    cp = os.path.join(s['jobs'], 'books-cache.json')
    c = json.load(open(cp))
    c[d['book']['key']].pop('protected')
    c[d['book']['key']].pop('draft')
    json.dump(c, open(cp, 'w'))
    assert BK.by_key(s, d['book']['key'])['protected'] is True


def test_a_draft_from_a_review_is_listed_with_its_reason_and_starts_nothing(app, setup):
    """#227: a downloaded draft PDF, added as a new one, already holds the AI's unchecked text."""
    import io, pikepdf
    from webapp import batches as BT, newrun as NR

    b = io.BytesIO()
    with pikepdf.open(io.BytesIO(pdf_bytes(1, 'Draft Book'))) as p:
        p.docinfo['/RemediationDraft'] = pikepdf.String('Not final')
        p.save(b)
    s = settings(app['t'])
    good = {'Content-Type': 'application/pdf', 'X-Pdfrem-Upload': '1', 'X-Pdfrem-Filename': 'draft.pdf'}
    st, d = raw(app['port'], good, b.getvalue())
    assert st == 201 and d['book']['draft'] is True and d['book']['protected'] is False
    st, o = raw(app['port'], dict(good, **{'X-Pdfrem-Filename': 'open.pdf'}), pdf_bytes(1, 'Open Book'))
    assert o['book']['draft'] is False
    page = get(app['port'], '/')[1].decode()
    row = next(r for r in page.split('<tr') if 'Draft Book' in r and '<td' in r)
    assert (
        'A draft from a review. Add the original PDF.' in row
        and '>New run<' not in row
        and 'type="checkbox"' not in row
    )
    with pytest.raises(ValueError, match='This is a draft from a review. Add the original PDF.'):
        NR.start_estimate(s, [], d['book']['key'], 'try')
    with pytest.raises(ValueError, match='"Draft Book" is a draft from a review'):
        BT.start(s, [], [o['book']['key'], d['book']['key']], 'try')


def test_home_js_menu_and_drop_zone():
    js = (
        open(os.path.join(HERE, 'webapp', 'home.js'), encoding='utf-8').read()
        + open(os.path.join(HERE, 'webapp', 'shared.js'), encoding='utf-8').read()
    )
    for x in (
        "e.key === 'Escape') { e.preventDefault(); closeMenu(true); }",
        "else if (e.key === 'Tab') closeMenu(false);",
        "['dragover', 'drop'].forEach(k => addEventListener(k,",
        "if (e.key === 'Enter' && e.target === input) { e.preventDefault(); save(); }",
        "fresh.forEach(tr => edit(tr.querySelector('[data-edit]'), false));",
    ):
        assert x in js, x
    tj = open(os.path.join(HERE, 'webapp', 'trash.js'), encoding='utf-8').read()
    assert "if (m) b = m.querySelector('.hm-more');" in tj  # the dialog gives focus back to "⋯"


@pytest.mark.parametrize(
    'query,text,notes,rows,want',
    [
        (
            'added',
            'Added "Book B"',
            [],
            1,
            ['', True, None, [False], ['Added "Book B"']],
        ),  # a clean upload: only announced, the focus stays
        ('added', 'Added 2 PDFs', [], 2, ['', True, None, [False, False], ['Added 2 PDFs']]),
        (
            'added',
            'Added "Book B"',
            ['Not added: "x.txt" isn\'t a PDF.'],
            1,
            ['Added "Book B." Not added: "x.txt" isn\'t a PDF.', False, None, [False], []],
        ),
        (
            'added',
            'Added 2 PDFs',
            ['Not added: "x.txt" isn\'t a PDF.'],
            2,
            ['Added 2 PDFs. Not added: "x.txt" isn\'t a PDF.', False, None, [False, False], []],
        ),  # blind QA #18
        ('renamed', 'The PDF is now named "Book C".', [], 0, ['The PDF is now named "Book C".', True, None, [], []]),
        ('trashed', 'Moved to the Trash: Book C.', [], 0, ['Moved to the Trash: Book C.', True, 'm1', [], []]),
        ('restored', 'Recovered: Book C.', [], 0, ['Recovered: Book C.', True, None, [], []]),
    ],
)
def test_a_clean_upload_is_only_announced(tmp_path, query, text, notes, rows, want):
    """home.js's startAdded(): the message shown (its look, its Undo), which new name boxes take the focus
    (none), and what only the live region says once the page has loaded."""
    import subprocess, test_dates

    js = open(os.path.join(HERE, 'webapp', 'home.js'), encoding='utf-8').read()
    code = (
        f"""const Q = {{{query}: 'k'}}, qp = {{get: k => Q[k] || null, delete: k => {{ delete Q[k]; }}, toString: () => ''}};
const history = {{replaceState: () => {{}}}}, sessionStorage = {{getItem: () => {json.dumps(json.dumps(notes))}, removeItem: () => {{}}}};
const line = {{textContent: {json.dumps(text)}, dataset: {json.dumps({'undo': 'm1'} if query == 'trashed' else {})}}}, $ = () => line;
const document = {{querySelectorAll: () => Array({rows}).fill({{querySelector: () => 1}})}};
let shown = ['', true, null]; const boxes = [], msg = (t, ok, focus, undo) => {{ if (focus !== true) throw new Error('focus'); shown = [t, ok, undo]; }}, edit = (b, f) => boxes.push(f);
const spoken = [], live = t => spoken.push(t), setTimeout = f => f(); let loaded = () => {{}}; const addEventListener = (k, f) => {{ if (k === 'load') loaded = f; }};
"""
        + js[js.index('function startAdded() {') : js.index('function startRest() {')]
        + '\nstartAdded(); if (spoken.length) throw new Error("too early"); loaded();\n(typeof print === "function" ? print : console.log)(JSON.stringify([...shown, boxes, spoken]));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == want


def test_the_words_after_an_upload(tmp_path):
    """Blind QA #17 and #18, by running home.js: a refusal also ends the "Adding …" a screen reader still found on the page, and the files left out
    are named after "Not added: "."""
    import subprocess
    from test_dates import js_file_cmd

    js = open(os.path.join(HERE, 'webapp', 'home.js'), encoding='utf-8').read()
    part = lambda a, b: js[js.index(a) : js.index(b, js.index(a))]
    code = (
        """const els = {}, $ = id => els[id] = els[id] || {textContent: '', innerHTML: '', classList: {toggle() {}, add() {}}, focus() {}};
const esc = t => String(t), START = '', pick = {}, store = {}; const sessionStorage = {setItem: (k, v) => { store[k] = v; }}, location = {assign: u => { store.to = u; }};
let answers = []; const fetch = async () => answers.shift();
"""
        + part('function msg(', 'const readBlock')
        + part('function isPdf(', 'if (drop) {')
        + """
const wait = () => new Promise(r => setTimeout(r, 80)), said = [];
(async () => {
  answers = [{status: 409, json: async () => ({error: 'This PDF is already in the list as "Harbor".'})}];
  await upload([{name: 'h.pdf', type: ''}]); await wait(); said.push([els['hm-msg'].innerHTML.replace(/<[^>]*>/g, ''), els['hm-live'].textContent]);
  const ok = k => ({status: 201, json: async () => ({book: {key: k}})}); answers = [ok('a'), ok('b')];
  await upload([{name: 'a.pdf', type: ''}, {name: 'notes.txt', type: ''}, {name: 'b.pdf', type: ''}]); said.push([JSON.parse(store['hm-upload-notes']), store.to]);
  (typeof print === 'function' ? print : console.log)(JSON.stringify(said));
})();"""
    )
    cmd = js_file_cmd(code, tmp_path)
    if cmd is None or 'node' not in cmd[0]:
        pytest.skip('needs node (timers)')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    (refused, live), (lines, to) = json.loads(r.stdout)
    assert refused.startswith('Not added: "h.pdf": This PDF is already in the list as "Harbor".') and live == ''
    assert lines == ['Not added: "notes.txt" isn\'t a PDF.'] and to == '/?added=a,b'


@pytest.mark.parametrize(
    'label,beside,want',
    [
        ('handedit-20261226-1727', [], 'Edited copy, December 26'),
        ('handedit-20251226-1727', [], 'Edited copy, December 26, 2025'),
        (
            'handedit-20261226-1727',
            ['handedit-20261226-1727', 'handedit-20261225-1727', 'rv1'],
            'Edited copy, December 26',
        ),
        ('handedit-20261226-1727', ['handedit-20261226-0905'], 'Edited copy, December 26, 5:27 PM'),
        ('handedit-20261226-1727-2', ['handedit-20261226-1727'], 'Edited copy, December 26, 5:27 PM (2)'),
        ('handedit-20261399-1727', [], 'handedit-20261399-1727'),
        ('rv1-edit', ['handedit-20261226-1727'], 'rv1-edit'),
    ],
)
def test_an_edited_copys_own_label_is_shown_in_words(label, beside, want):
    """Blind QA #23. A name a person gave, and any other label, stays as it is."""
    import datetime
    from webapp import names as NM

    assert NM.edited_name(label, beside, datetime.date(2026, 12, 26)) == want


def test_the_shown_name_of_an_edited_copy(setup):
    from webapp import names as NM

    s = S(setup)
    (setup / 'runs' / 'bk' / 'handedit-20201226-1727').mkdir(parents=True)
    assert NM.shown_run(s, 'bk/handedit-20201226-1727') == 'Edited copy, December 26, 2020'
    NM.set_run_name(s, 'bk/handedit-20201226-1727', 'Cover fixed')
    assert NM.shown_run(s, 'bk/handedit-20201226-1727') == 'Cover fixed'


def test_a_hand_edit_jobs_steps_hold_no_command():
    """Blind QA #22: the job card showed handedit.py's own command, with folder paths."""
    from webapp import logs

    for line, want in (
        (
            'RUN_DIR=/x/y z OUT=b.pdf DECIDE=none bash /x/pipeline/run_api.sh "/x/y z/e.pdf" bk handedit-1',
            'preparing the edited PDF',
        ),
        ('/x/runs/bk/handedit-1: the edited PDF is already in place; carrying on', 'preparing the edited PDF'),
        (
            'comparing the edited PDF with the file it was made from (images, text and tags, page by page)',
            'comparing the edited PDF with the file it was made from',
        ),
        ('AI check of the hand edit (nothing is sent before you say yes)', 'asking the AI to check the edit'),
    ):
        assert logs.plain(line) == want
        if want != 'preparing the edited PDF':
            assert line in open(os.path.join(HERE, 'handedit.py'), encoding='utf-8').read()


def test_workspace_columns_pages_and_no_cost(app):
    """Q5: single runs show the pill alone (no small status beside it), Pages right of Status, Date Created after it, no AI
    Cost; batches keep the status words, show their total pages, and have no PDFs or AI Cost column."""
    t = app['t']
    S(t)
    rec = json.loads((app['R'] / 'record.json').read_text())
    rec['document']['pages'] = 321
    rec['run'] = {'started': '2026-11-06T21:29:00'}
    (app['R'] / 'record.json').write_text(json.dumps(rec))
    page = get(app['port'], '/')[1].decode()
    head = page[page.index('aria-label="Single Runs Table"') :]
    head = head[: head.index('</tr>')]
    assert [h for h in ('Run', 'Status', 'Pages', 'Date Created', 'Action') if f'>{h}</th>' in head] == [
        'Run',
        'Status',
        'Pages',
        'Date Created',
        'Action',
    ]
    assert head.index('>Status<') < head.index('>Pages<') < head.index('>Date Created<') and 'AI Cost' not in head
    assert '<td>321</td>' in page and 'class="hm-st"' not in page[page.index('Single Runs Table') :]
    bp = get(app['port'], '/?view=batches')[1].decode()
    bh = bp[bp.index('aria-label="Batches Table"') :]
    bh = bh[: bh.index('</tr>')]
    assert '>Pages<' in bh and 'AI Cost' not in bh and '>PDFs<' not in bh and 'PDFs finished' not in bp
    assert 'class="hm-st"' in bp  # the batch's status words stay


@pytest.mark.parametrize(
    'n,missing,want',
    [
        (321, 0, '321'),
        (1195, 0, '1,195'),
        (None, 0, 'not counted'),
        (0, 2, 'not counted'),
        (900, 1, '900 (1 PDF not counted)'),
        (900, 2, '900 (2 PDFs not counted)'),
    ],
)
def test_pages_words(n, missing, want):
    assert HM.pages_words(n, missing) == want


def test_a_batch_totals_its_pages(setup):
    s = S(setup)
    for n, p in (('a', 100), ('b', 23), ('c', None)):
        R = setup / 'runs' / 'batches' / 'bp' / n
        R.mkdir(parents=True)
        (R / 'record.json').write_text(json.dumps({'document': {'file': f'{n}.pdf', **({'pages': p} if p else {})}}))
    b = {x['label']: x for x in HM.index(s)['batches']}['bp']
    assert (b['pages'], b['pages_missing']) == (123, 1)


# ------------------------------------------------------------------ Patrick's test, 2026-11-07 (second): R1-R8
def test_home_page_sits_beside_each_pages_name(app):
    """R4: "Home page" (and the PDF list's button) on the same line as the page's name: the run page, a batch PDF's run
    page, the batch page, New Batch and New Run; one app bar each."""
    t = app['t']
    (t / 'uploads').mkdir(exist_ok=True)
    for n in ('a', 'b'):
        (t / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n.upper()}'))
    keys = [b['key'] for b in BK.listing(S(t))]
    pages = {'run': '/run/old/r0/', 'batch': '/batch/b1/'}
    for what, path in pages.items():
        page = get(app['port'], path)[1].decode()
        row = page[page.index('<div class="hd-row">') :]
        row = row[: row.index('</h1></div>') + 11]  # #223 B3: the house, then the name
        assert row.index(HM.home_btn()) < row.index('<h1>') and page.count('aria-label="App"') == 1, what
        if what == 'batch':
            assert row.index(HM.home_btn()) < row.index('id="bn-toggle"') < row.index('<h1>'), (
                what
            )  # the list's button under the house
    for path in (
        '/new?book=' + keys[0],
        '/new-batch?book=' + keys[0] + '&book=' + keys[1],
    ):  # T4: pop-ups on the home page now
        assert get(app['port'], path)[2].get('Location') == '/'


def test_the_review_page_has_the_apps_colours_word_for_word():
    """page.html is one self-contained file, so it keeps its own copy of palette.css's rules (the light colours and the dark
    ones, by the computer's setting and by "Dark mode", the scrollbars and the page held behind a pop-up): the same text, before any colour of its own; and no other palette is set
    after them, except the page's few own names."""
    read = lambda *p: open(os.path.join(HERE, 'review', *p), encoding='utf-8').read()
    pal, page = read('palette.css'), read('page.html')
    blocks = pal[pal.index(':root {') :].strip()
    assert (
        blocks.count(':root {') == 1
        and '@media (prefers-color-scheme: dark) {\n  :root:not([data-theme="light"]) {' in blocks
        and '@media screen {\n  :root[data-theme="dark"] {' in blocks
        and page.count(blocks) == 1
    )
    style = page[page.index('<style>') : page.index('</style>')]
    assert style.index(blocks) < style.index('--warn:') and ':root' not in style[: style.index(blocks)]
    names = set(re.findall(r'(--[\w-]+):', blocks))
    own = ''.join(re.findall(r':root[^\s{]*\s*\{(.*?)\}', style[style.index(blocks) + len(blocks) :], re.S))
    assert '--warn' in own and not names & set(
        re.findall(r'(--[\w-]+):', own)
    )  # none of the shared colours changed again
    assert (
        '* { scrollbar-width: thin; scrollbar-color: var(--edge) transparent; }' in blocks
        and 'html:has(dialog:modal) { overflow: hidden; }' in blocks
    )


def test_every_page_has_the_thin_scrollbars_and_none_sets_its_own(app):
    for path in ('/', '/settings', '/run/book/r1/'):
        assert 'palette.css' in get(app['port'], path)[1].decode().split('</head>')[0], path
    for d in ('webapp', 'review'):
        for f in os.listdir(os.path.join(HERE, d)):
            if f.endswith('.css') and f != 'palette.css':
                with open(os.path.join(HERE, d, f), encoding='utf-8') as fh:
                    assert not re.search(r'scrollbar-(?:width|color)|::-webkit-scrollbar', fh.read()), f


def test_an_empty_upload_card_has_only_its_button(app):
    page = get(app['port'], '/')[1].decode()
    assert (
        'class="hm-t hm-pdfs"' not in page
        and '>Choose PDFs</button>' in page
        and 'None yet' not in page
        and 'adds one' not in page
    )


def test_the_upload_boxs_space_and_the_action_column_fits_its_buttons():
    """Patrick, 2026-12-23: 12px above the dashed box and 14px below it (its margin + the card's padding), 10px and 12px
    when narrow; a message's words, "Undo" and × are level; and the Action column is no wider than its buttons, but for a
    Trash table that says why an item can't be recovered."""
    css = open(os.path.join(HERE, 'webapp', 'panel.css'), encoding='utf-8').read()
    top, bottom = map(int, re.search(r'\.hm-drop \{[^}]*margin: (\d+)px 0 (\d+)px;', css).groups())
    assert top == 12 and bottom + int(re.search(r'^\.pp \{[^}]*padding: (\d+)px 16px', css, re.M).group(1)) == 14
    assert (
        '  .hm-drop { margin-top: 10px; }' in css and '.hm-drop + .pp-msg { margin-top: 8px; }' in css
    )  # narrow: the card's padding is 10px
    assert (
        '.pp .pp-msg:not([hidden]) { display: flex; align-items: center; gap: 8px; } .pp .pp-msg-t { flex: 1; }' in css
    )
    assert '@media (min-width: 601px) { .hm-t:not(:has(.hm-why)) .hm-acts { width: 1%; } }' in css


def test_ticked_pdfs_show_move_to_trash(app):
    """Patrick, 2026-12-23: a trash can at the right end of New Batch's row, there only while a PDF is ticked."""
    page = get(app['port'], '/')[1].decode()
    assert 'hm-bulk' not in page  # no PDF: no list, no row
    (app['t'] / 'uploads' / 'a.pdf').write_bytes(pdf_bytes(1, 'Book A'))
    page = get(app['port'], '/')[1].decode()
    b = page[page.index('<button type="button" id="hm-bulk"') :]
    b = b[: b.index('</button>')]
    assert page.index('id="hm-batch-n"') < page.index('id="hm-bulk"') and page.index('id="hm-batch"') < page.index(
        'id="hm-bulk"'
    ) < page.index('</form>', page.index('id="hm-batch"'))
    assert (
        'data-trash="pdfs" aria-label="Move selected PDFs to Trash" title="Move selected PDFs to Trash" hidden>'
        + HM.TRASH
        in b
        and 'aria-hidden="true"' in HM.TRASH
    )
    css = open(os.path.join(HERE, 'webapp', 'panel.css'), encoding='utf-8').read()
    assert '.pp-btn.hd-home[hidden] { display: none !important; }' in css and '#hm-bulk { margin: 0 0 0 auto; }' in css
    # its right edge under the "⋯" buttons': the table box's border + the Action cell's padding
    right = int(re.search(r'@media \(min-width: 601px\) \{ #hm-bulk \{ margin-right: (\d+)px; \} \}', css).group(1))
    assert right == int(re.search(r'^\.hm-page \.pp-tw \{[^}]*border: (\d+)px', css, re.M).group(1)) + int(
        re.search(r'^\.pp th, \.pp td \{[^}]*padding: \d+px (\d+)px;', css, re.M).group(1)
    )


def test_undo_in_a_message_is_underlined_words():
    """Patrick, 2026-12-23: no border, the text's own colour, underlined; as wide as its word when the other buttons fill the row."""
    css = open(os.path.join(HERE, 'webapp', 'panel.css'), encoding='utf-8').read()
    undo = re.search(r'^\.pp \.pp-msg button\.pp-undo \{([^}]*)\}', css, re.M).group(1)
    for want in (
        'border: 0;',
        'color: var(--ink);',
        'text-decoration: underline;',
        'text-underline-offset: 2px;',
        'width: auto;',
        'min-height: 28px;',
    ):
        assert want in undo, want
    assert (
        'background' not in undo and 'outline' not in undo
    )  # the mouse's highlight and the keyboard's ring stay the other buttons'


@pytest.mark.parametrize(
    'ticked,want',
    [
        (0, ['Select two or more PDFs first.', True, 'Move selected PDFs to Trash']),
        (1, ['Select two or more PDFs first. 1 selected.', False, 'Move selected PDF to Trash']),
        (2, ['2 PDFs selected.', False, 'Move selected PDFs to Trash']),
    ],
)
def test_the_ticked_pdfs_are_counted(tmp_path, ticked, want):
    import subprocess, test_dates

    js = open(os.path.join(HERE, 'webapp', 'home.js'), encoding='utf-8').read()
    assert "const HINT = 'Select two or more PDFs for a batch.';" in js and "addEventListener('pageshow', count);" in js
    code = (
        f"""const els = {{}}, $ = id => els[id] = els[id] || {{setAttribute(k, v) {{ this[k] = v; }}}}, form = {{querySelectorAll: () => Array({ticked}).fill(1)}};
"""
        + js[js.index('function picked() {') : js.index("form.addEventListener('change'")]
        + """
count(); const b = $('hm-bulk'); if (b.title !== b['aria-label']) throw new Error('names');
(typeof print === "function" ? print : console.log)(JSON.stringify([$('hm-batch-n').textContent, b.hidden, b.title]));"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == want


def test_the_icon_buttons_have_spoken_names(app):
    """The gear, the PDF list's three lines and the review page's arrows: a drawing hidden from screen readers, with the words
    as hidden text and on hover."""
    page = get(app['port'], '/')[1].decode()
    gear = page[page.index('href="/settings"') :]
    gear = gear[: gear.index('</a>')]
    assert (
        'title="Settings"' in gear
        and HM.GEAR in gear
        and '<span class="vh">Settings</span>' in gear
        and 'aria-hidden="true"' in HM.GEAR
    )
    page = get(app['port'], '/batch/b1/')[1].decode()
    t = page[page.index('id="bn-toggle"') :]
    t = t[: t.index('</button>')]
    assert (
        HM.LIST in t
        and 'aria-hidden="true"' in HM.LIST
        and re.search(r'title="(\w+ the PDF list \(\d+\))" aria-label="\1">.*<span class="vh">\1</span>', t, re.S)
    )
    rp = open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8').read()
    for i, words in (('hideHdr', 'Hide header'), ('showHdr', 'Show header')):
        b = rp[rp.index(f'id="{i}"') :]
        b = b[: b.index('</button>')]
        assert f'title="{words}"' in b and 'aria-hidden="true"' in b and f'<span class="vh">{words}</span>' in b, i


def test_room_for_a_scrollbar_is_kept_on_every_page():
    """A pop-up hides the page's scrollbar: its room is kept, so nothing moves. The batch page too, since "This Batch" is a
    card like the others and no longer fills the window (Patrick, 2026-12-22)."""
    read = lambda f: open(os.path.join(HERE, 'webapp', f), encoding='utf-8').read()
    css = read('panel.css')
    assert (
        css.count('scrollbar-gutter') == 1
        and 'html { scrollbar-gutter: stable; }' in css
        and '#main > #bt-panel {' not in css
    )
    assert 'bt-long' not in read('batch.js')


def test_a_saved_summary_and_report_are_shown_in_todays_colours():
    """The app's palette.css comes after the page's own copy and after panel.css, so files saved before show today's colours."""
    for h in (W.SUMMARY_HEAD, W.RUN_HEAD):
        assert W.COLOURS in h
    assert W.SUMMARY_HEAD.index('/app/panel.css') < W.SUMMARY_HEAD.index('/app/palette.css')
    page = W.in_head('<html><head><style>:root { --bg: red; }</style></head><body></body></html>', W.SUMMARY_HEAD)
    assert page.index('--bg: red') < page.index('/app/palette.css') < page.index('</head>')


def test_r1_r3_r7_wording_and_styles():
    css = open(os.path.join(HERE, 'webapp', 'panel.css'), encoding='utf-8').read()
    assert 'text-decoration: underline; }' not in css.replace(
        '.pp button.pp-link { border: 0; background: none; padding: 0 2px; min-height: 24px; color: var(--accent); text-decoration: underline; font-weight: 400; }',
        '',
    )
    assert (
        '.pp .hm-mlist button:hover, .pp .hm-mlist button:focus-visible {' in css
        and '.pp .hm-mlist button:focus {' not in css
    )  # R3
    rp = open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8').read()
    assert 'a.btnlink:hover { text-decoration: underline; }' not in rp  # R1 on the review page too
    tj = open(os.path.join(HERE, 'webapp', 'trash.js'), encoding='utf-8').read()
    from webapp import trash as TR

    assert (
        '<p>These runs were made from:</p>' in tj
        and TR.CONFIRM_USED == 'These runs keep their remediated PDF, report and downloads.'
        and TR.GO_ON_NEEDS is None
    )


def test_workspace_swaps_in_place():
    """R15: the switch, the filter, the search and "Show more" swap My Workspace's contents (no reload), keep the address
    (history.replaceState), keep focus on the control used and announce the new count; a failed fetch loads the page."""
    js = open(os.path.join(HERE, 'webapp', 'home.js'), encoding='utf-8').read()
    for x in (
        "ws.innerHTML = nw.innerHTML; history.replaceState(null, '', url);",
        "live(note ? note.textContent : '');",
        'catch (err) { if (mine === swaps) location.assign(url); }',
        'const view = sw ? e.submitter.value : cur',
        "'.hm-filter a, a#hm-more'",
        'e.ctrlKey || e.metaKey || e.shiftKey || e.button',
    ):
        assert x in js, x


def test_home_page_starts_the_title_line_on_a_single_run(setup):
    """#223 B3 (replaces U3's place at the end of the "Source PDF:" line): a single run's header has the house left of
    the name, and "Source PDF" as the first labeled fact; a batch PDF too (Patrick, 09), with its batch line under the
    facts and no house there."""
    s = S(setup)
    R = setup / 'runs' / 'bk' / 'r1'
    R.mkdir(parents=True)
    (R / 'record.json').write_text(json.dumps({'document': {'file': 'bk.pdf', 'sha256': 'a' * 64}}))
    h = W.app_header(s, 'bk/r1', str(R))
    top = h[h.index('<div class="hd-row">') : h.index('</h1></div>')]
    assert top.index(HM.home_btn()) < top.index('<h1>') and h.count('aria-label="App"') == 1
    assert '<dl class="hd-facts"><div class="hd-f hm-file"><dt>Source PDF</dt><dd>bk.pdf</dd></div>' in h
    B = setup / 'runs' / 'batches' / 'b1' / 'x'
    B.mkdir(parents=True)
    (B / 'record.json').write_text(json.dumps({'document': {'file': 'x.pdf'}}))
    hb = W.app_header(s, 'batches/b1/x', str(B))
    top = hb[hb.index('<div class="hd-row">') : hb.index('</h1></div>')]
    assert top.index(HM.home_btn()) < top.index('<h1>') and hb.count('aria-label="App"') == 1
    assert (
        hb.index('<dl class="hd-facts">') < hb.index('<div class="pp-hd-batch">')
        and HM.home_btn() not in hb[hb.index('<div class="pp-hd-batch">') :]
    )


def test_active_work_says_what_it_lists(setup):
    """#203: the section was "Runs in Progress", which read like the In Progress group; it lists running jobs and review
    pages left open, and says so in a line under its heading, outside the list home.js redraws."""
    page = HM.page(S(setup))
    assert (
        '<h2 id="hm-act-h">Active Work</h2><p class="pp-note">View ongoing processes and open reviews. Select &quot;Open&quot; to return to an item.'
        '</p><div id="hm-active">'
    ) in page
    assert 'Runs in Progress' not in page and 'Running or Open' not in page
