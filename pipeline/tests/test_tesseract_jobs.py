"""test_tesseract_jobs.py: #220 and #227, Tesseract reading up to TESSERACT_JOBS pages at once in intake (as many as there are
places, lib/places.py), each Tesseract process on one thread (OMP_THREAD_LIMIT=1). No Tesseract needed: intake.run is replaced
by a fake that answers Tesseract's TSV per page image, so the tests run where Tesseract isn't installed (CI's validate job).
Timing is held by a barrier and events, never by a clock.
- TESSERACT_JOBS is read as a whole number of at least 1; neither batch_api.sh nor the app sets it: the PDFs share the places;
- one at a time: no thread and intake's own environment, as before; several: never more than n at once, all n really at
  once, OMP_THREAD_LIMIT=1 on each, results in page order;
- an error comes in page order too, whether a page can't be read, rendered or worked out, and nothing after it is counted;
- a caller that stops early sees no later page, every image is removed, and no page past the window is rendered;
- a slow page doesn't hold back the ones after it, and fewer are read ahead when another PDF needs places;
- the script detection and the tests of an existing text layer give the same at 1 and at 6;
- the layer check (layer_cjk_hits) gives the same answer read one at a time and three at a time;
- a whole --plan-only intake writes the same intake.json at 1 and at 3, in the probe's "all" and "until the first CJK
  page" modes (only its own clock differs).
"""

import os, sys, json, pathlib, threading, subprocess, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intake

TSV_HEAD = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
CJK = '春はあけぼのやうやう白くなりゆく山ぎは少しあかりて紫だちたる雲'  # 30 CJK letters: the classical lines test_cjk_probe.py already uses


def tsv(page, strong):
    """A page's TSV: clean CJK on a strong page (24 px boxes, conf 93, two lines), else a short Latin line."""
    if not strong:
        return TSV_HEAD + f'5\t1\t1\t1\t1\t1\t100\t100\t40\t24\t91.0\tpage{page}\n'
    rows = [f'5\t1\t1\t1\t{1 + i // 15}\t{i + 1}\t{100 + 30 * i}\t100\t24\t24\t93.0\t{c}\n' for i, c in enumerate(CJK)]
    return TSV_HEAD + ''.join(rows)


def page_of(img):
    return int(''.join(ch for ch in os.path.basename(img) if ch.isdigit()))


class FakeTesseract:
    """intake.run's stand-in for `tesseract IMG stdout -l LANGS --psm 3 tsv`: the TSV of the page named in IMG; counts the
    calls at once, keeps each call's environment, and (barrier) holds the first n calls until all n are in."""

    def __init__(self, strong=(), barrier=None):
        self.strong, self.barrier = set(strong), barrier
        self.lock, self.now, self.peak, self.calls = threading.Lock(), 0, 0, []

    def __call__(self, cmd, **kw):
        if cmd[0] != 'tesseract':
            return subprocess.run(cmd, capture_output=True, text=True, **kw)
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)
            n_call = len(self.calls)
            self.calls.append(
                {'page': page_of(cmd[1]), 'env': kw.get('env'), 'thread': threading.current_thread().name}
            )
        try:
            if self.barrier is not None and n_call < self.barrier.parties:
                self.barrier.wait(10)
            p = page_of(cmd[1])
            return subprocess.CompletedProcess(cmd, 0, tsv(p, p in self.strong), '')
        finally:
            with self.lock:
                self.now -= 1


def imgs(tmp_path, rendered):
    def img_of(p):
        rendered.append(p)
        path = tmp_path / f'cjk{p}.png'
        path.write_bytes(b'PNG')
        return str(path)

    return img_of


# ------------------------------------------------------------------ the setting
@pytest.mark.parametrize(
    'v,n', [(None, 6), ('', 6), ('1', 1), ('3', 3), (' 2 ', 2), ('0', 1), ('-1', 1), ('three', 6), ('8', 8)]
)
def test_tesseract_jobs_is_read_as_a_whole_number_of_at_least_one(monkeypatch, v, n):
    monkeypatch.setattr(intake, 'TESSERACT_JOBS', 6)  # this Mac's number of places; a smaller computer has fewer
    assert intake.tesseract_jobs({} if v is None else {'TESSERACT_JOBS': v}) == n


def test_the_number_without_a_setting_is_the_number_of_places():
    from lib import places

    assert intake.TESSERACT_JOBS == places.count()


# ------------------------------------------------------------------ nobody sets it to 1 any more
def test_neither_a_batch_nor_the_app_sets_the_number():
    """The PDFs that run at the same time share the places (lib/places.py), so none is held to one page at a time."""
    from webapp import jobs, config

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, 'batch_api.sh'), encoding='utf-8') as f:
        assert 'TESSERACT_JOBS=' not in f.read()
    assert jobs.start_env({'PATH': '/bin'}, {'max_jobs': 3}) == {'PATH': '/bin', 'BOOKS_AT_ONCE': '3'}
    assert 'TESSERACT_JOBS' not in config.BASE_ENV + config.JOB_ENV  # never the app's own environment


# ------------------------------------------------------------------ probe_each
def test_one_at_a_time_is_as_before_no_thread_and_intakes_own_environment(tmp_path, monkeypatch):
    fake = FakeTesseract(strong={2})
    monkeypatch.setattr(intake, 'run', fake)
    rendered = []
    out = list(intake.probe_each([1, 2, 3], imgs(tmp_path, rendered), 'jpn', 1))
    assert [p for p, _ in out] == [1, 2, 3] and rendered == [1, 2, 3] and fake.peak == 1
    assert all(c['env'] is None and c['thread'] == threading.current_thread().name for c in fake.calls)
    assert [intake.cjk_page_strong(r) for _, r in out] == [False, True, False]
    assert not list(tmp_path.glob('*.png'))


def test_three_at_a_time_never_more_all_three_at_once_one_thread_each_in_page_order(tmp_path, monkeypatch):
    monkeypatch.setattr(
        intake.places, 'count', lambda cores=None: 3
    )  # a computer with two cores has one place, and the barrier waits for three
    fake = FakeTesseract(strong={4, 7}, barrier=threading.Barrier(3))
    monkeypatch.setattr(intake, 'run', fake)
    rendered = []
    out = list(intake.probe_each(list(range(1, 10)), imgs(tmp_path, rendered), 'jpn', 3))
    assert [p for p, _ in out] == list(range(1, 10)) and rendered == list(range(1, 10))
    assert fake.peak == 3  # the barrier let no call through until three were in
    assert all(c['env']['OMP_THREAD_LIMIT'] == '1' for c in fake.calls)
    assert all(c['thread'] != threading.current_thread().name for c in fake.calls)
    one = FakeTesseract(strong={4, 7})
    monkeypatch.setattr(intake, 'run', one)
    assert out == list(
        intake.probe_each(list(range(1, 10)), imgs(tmp_path, []), 'jpn', 1)
    )  # the same results, page for page
    assert not list(tmp_path.glob('*.png'))


@pytest.mark.parametrize('shared,window', [(False, 9), (True, 3)])
def test_a_caller_that_stops_early_sees_no_later_page_and_every_image_is_removed(tmp_path, monkeypatch, shared, window):
    monkeypatch.setattr(intake.places, 'shared', lambda: shared)
    fake = FakeTesseract(strong={2})
    monkeypatch.setattr(intake, 'run', fake)
    rendered = []
    seen = []
    import contextlib

    with contextlib.closing(intake.probe_each(list(range(1, 31)), imgs(tmp_path, rendered), 'jpn', 3)) as each:
        for p, r in each:
            seen.append(p)
            if intake.cjk_page_strong(r):
                break
    assert seen == [1, 2]
    assert max(rendered) <= 2 + window  # the window: no page past it was rendered
    assert not list(tmp_path.glob('*.png'))  # the pages sent ahead finished and were removed


@pytest.mark.parametrize('shared,ahead', [(False, 9), (True, 3)])
def test_the_next_pages_go_on_while_the_first_one_is_slow(tmp_path, monkeypatch, shared, ahead):
    """Page 1 is held until as many pages as may be read ahead have ended (#227): three times those read at once, or no more than those
    when another PDF needs places. The answers come in page order all the same."""
    monkeypatch.setattr(intake.places, 'count', lambda cores=None: 3)
    monkeypatch.setattr(intake.places, 'shared', lambda: shared)
    lock, rendered, ended, go_on, early = threading.Lock(), [], [], threading.Event(), []

    def read(p, img, env=None):
        if p == 1:
            early.append(go_on.wait(30))
        with lock:
            ended.append(p)
            if len(ended) == ahead - 1:
                go_on.set()
        return p * 10

    each = intake.read_each(range(1, 31), imgs(tmp_path, rendered), read, 3)
    first = next(each)
    assert (
        first == (1, 10)
        and early == [True]
        and sorted(ended[: ahead - 1]) == list(range(2, ahead + 1))
        and max(rendered) <= ahead + 1
    )
    assert (
        [first, *each] == [(p, p * 10) for p in range(1, 31)]
        and rendered == list(range(1, 31))
        and not list(tmp_path.glob('*.png'))
    )


@pytest.mark.parametrize('n', [1, 3])
@pytest.mark.parametrize('where', ['read', 'render', 'pages'])
def test_the_first_error_comes_in_page_order_whatever_fails(tmp_path, n, where):
    """Page 3 fails while pages 1 and 2 are still being read: they are handed over first, then the error, as one page at a time;
    page 4 fails too and is never seen. No image is left."""
    rendered, seen = [], []
    img = imgs(tmp_path, rendered)

    def img_of(p):
        if where == 'render' and p >= 3:
            raise ValueError(f'page {p}')
        return img(p)

    def read(p, path, env=None):
        if where == 'read' and p >= 3:
            raise ValueError(f'page {p}')
        return p * 10

    def pages():
        for p in range(1, 6):
            if where == 'pages' and p >= 3:
                raise ValueError(f'page {p}')
            yield p

    with pytest.raises(ValueError, match='page 3'):
        for p, r in intake.read_each(pages(), img_of, read, n):
            seen.append((p, r))
    assert seen == [(1, 10), (2, 20)] and not list(tmp_path.glob('*.png'))


def test_pages_that_only_wait_for_a_place_are_not_read_after_the_caller_stops(tmp_path, monkeypatch):
    """One place, a window of three: the first page's reading ends, the caller stops, and the two that were waiting never start.
    Page 1 has the place before page 2 can ask for one, and gives it back once page 3 is there too. A page that then begins is
    held until the caller has stopped: until the pool is told to end, which comes after the pages were told to stop."""
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setenv('PAGE_PLACES', str(tmp_path / 'places'))
    monkeypatch.setattr(intake.places, 'count', lambda cores=None: 1)
    read_, in_time = [], []
    first_has_it, window_full, stopped = threading.Event(), threading.Event(), threading.Event()
    image, end = imgs(tmp_path, []), ThreadPoolExecutor.shutdown

    def img_of(p):
        if p == 2:
            in_time.append(first_has_it.wait(30))
        if p == 3:
            window_full.set()
        return image(p)

    def read(p, path, env=None):
        if p == 1:
            first_has_it.set()
        in_time.append((window_full if p == 1 else stopped).wait(30))
        read_.append(p)
        return p

    def shutdown(pool, *a, **k):
        stopped.set()
        return end(pool, *a, **k)

    monkeypatch.setattr(ThreadPoolExecutor, 'shutdown', shutdown)
    each = intake.read_each([1, 2, 3, 4], img_of, read, 3)
    assert next(each)[1] == 1 and not stopped.is_set()
    each.close()
    assert len(read_) <= 2 and all(in_time)  # at most the one that had already begun; no wait ran out
    assert not list(tmp_path.glob('*.png'))


# ------------------------------------------------------------------ script detection and the text layers' own test
def test_script_detection_is_the_same_at_one_and_at_six(tmp_path, monkeypatch):
    """The stop after enough readable pages holds: pages read ahead are neither counted nor listed."""
    monkeypatch.setattr(intake, 'render', lambda doc, idx, dpi, out: pathlib.Path(out).write_bytes(b'PNG'))
    noise = {
        5: {'script': 'Japanese', 'orient_conf': 0.5, 'script_conf': 0.1},
        9: {'script': 'Cyrillic', 'orient_conf': 2.0, 'script_conf': 0.2},
    }
    monkeypatch.setattr(
        intake,
        'osd_detail',
        lambda img, env=None: noise.get(page_of(img), {'script': 'Latin', 'orient_conf': 10.0, 'script_conf': 2.0}),
    )

    def one_way(n):
        monkeypatch.setenv('TESSERACT_JOBS', str(n))
        detail = []
        return intake.scripts_seen(None, [], list(range(1, 60)), str(tmp_path), detail=detail), detail

    assert one_way(1) == one_way(6)
    assert not list(tmp_path.glob('*.png'))


def text_pdf(path, pages, hidden):
    """Pages with text enough to score: a plain text layer, or a scan with the text hidden over it (an OCR layer)."""
    import pikepdf, zlib

    pdf = pikepdf.Pdf.new()
    font = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name('/Font'), Subtype=pikepdf.Name('/Type1'), BaseFont=pikepdf.Name('/Helvetica')
        )
    )
    im = pdf.make_stream(zlib.compress(b'\xff' * (100 * 100 * 3)))
    im['/Type'], im['/Subtype'] = pikepdf.Name('/XObject'), pikepdf.Name('/Image')
    im['/Width'] = im['/Height'] = 100
    im['/ColorSpace'], im['/BitsPerComponent'], im['/Filter'] = (
        pikepdf.Name('/DeviceRGB'),
        8,
        pikepdf.Name('/FlateDecode'),
    )
    for n in range(1, pages + 1):
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg['/Resources'] = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=im))
        lines = [f'Line {k} of the text on page {n} with some words to count' for k in range(20 if n % 4 else 1)]
        ops = ''.join(f'1 0 0 1 72 {720 - 14 * k} Tm ({t}) Tj\n' for k, t in enumerate(lines))
        pg['/Contents'] = pdf.make_stream(
            (
                (b'q 612 0 0 792 0 0 cm /Im0 Do Q\n' if hidden else b'')
                + f'BT /F1 11 Tf {3 if hidden else 0} Tr\n{ops}ET\n'.encode()
            )
        )
    pdf.save(str(path))


@pytest.mark.parametrize('hidden,part', [(False, 'text_test'), (True, 'ocr_layer_test')])
def test_the_test_of_a_text_layer_is_the_same_at_one_and_at_six(tmp_path, monkeypatch, hidden, part):
    """A born-digital layer (compared with tesseract_text) and a scan's OCR layer (tesseract_words), with pages that can't be scored
    among them: the same record, row by row."""
    text_pdf(tmp_path / 'book.pdf', 30, hidden)
    monkeypatch.setattr(
        intake, 'tool_versions', lambda: {'tesseract': '5.5.3', 'tesseract_langs': ['eng', 'script/Latin']}
    )
    monkeypatch.setattr(intake, 'render', lambda doc, idx, dpi, out: pathlib.Path(out).write_bytes(b'PNG'))
    monkeypatch.setattr(
        intake, 'osd_detail', lambda img, env=None: {'script': 'Latin', 'orient_conf': 10.0, 'script_conf': 2.0}
    )

    def words(img):
        p = page_of(img)
        return '\n'.join(
            f'Line {k} of the text on page {p} with {"some" if p % 3 else "other"} words to count' for k in range(20)
        )

    ran = []
    monkeypatch.setattr(intake, 'tesseract_text', lambda img, lang, env=None: (ran.append(env), words(img))[1])
    monkeypatch.setattr(
        intake,
        'tesseract_words',
        lambda img, lang, env=None: (ran.append(env), ([(w, 95.0) for w in words(img).split()], words(img)))[1],
    )

    def one_way(n):
        ran.clear()
        monkeypatch.setenv('TESSERACT_JOBS', str(n))
        out = tmp_path / f'at{n}'
        monkeypatch.setattr(sys, 'argv', ['intake.py', str(tmp_path / 'book.pdf'), str(out), '--plan-only'])
        rc = intake.main()
        return rc, clockless(json.loads((out / 'intake.json').read_text(encoding='utf-8'))), list(ran)

    rc1, rec1, ran1 = one_way(1)
    rc6, rec6, ran6 = one_way(6)
    assert (rc1, rec1) == (rc6, rec6) and len(ran1) == len(ran6) >= 5
    assert set(ran1) == {None} and all(e['OMP_THREAD_LIMIT'] == '1' for e in ran6)
    rows = rec1[part]['pages']
    assert [r['page'] for r in rows] == sorted(r['page'] for r in rows) and {'cer' in r for r in rows} >= {True}


# ------------------------------------------------------------------ the layer check
@pytest.mark.parametrize(
    'pick,pics,keep,strong',
    [
        ([3, 9, 15, 21, 27, 33], None, set(), {15}),  # REOCR: the sample stops at its first hit
        ([3, 9, 15, 21, 27, 33], None, {9}, {21}),
        ([3, 9, 15], [40, 41, 42, 43, 44, 45], set(), {9, 43}),  # a sample hit and a picture-like hit
        ([3, 9, 15], [9, 41, 42], {41}, {9, 42}),  # a sample hit is never probed again as a picture
        ([3, 9, 15], [40, 41], set(), set()),
    ],
)
def test_the_layer_check_answers_the_same_one_at_a_time_and_three_at_a_time(
    tmp_path, monkeypatch, pick, pics, keep, strong
):
    def one_way(n):
        fake = FakeTesseract(strong=strong)
        monkeypatch.setattr(intake, 'run', fake)
        rendered = []
        img_of = imgs(tmp_path, rendered)

        def probe(i):  # the old single-page probe, as intake.py had it
            img = img_of(i)
            try:
                return intake.cjk_probe(img, 'jpn', detail=True)
            finally:
                os.remove(img)

        many = None if n == 0 else (lambda pages: intake.probe_each(pages, img_of, 'jpn', n))
        hit, by_, rec = intake.layer_cjk_hits(
            pick, (lambda: list(pics)) if pics is not None else None, keep, probe, many
        )
        for k in ('seconds', 'picture_like_seconds'):
            rec.pop(k, None)
        return (hit, by_, rec), [c['page'] for c in fake.calls]

    old, old_pages = one_way(0)
    assert one_way(1) == (old, old_pages)
    new, new_pages = one_way(3)
    assert new == old and set(old_pages) <= set(new_pages)  # three at a time may read past a stop; never counts it
    assert not list(tmp_path.glob('*.png'))


# ------------------------------------------------------------------ a whole --plan-only intake
def scan_pdf(path, pages):
    import pikepdf, zlib

    pdf = pikepdf.Pdf.new()
    for _ in range(pages):
        im = pdf.make_stream(zlib.compress(b'\xff' * (100 * 100 * 3)))
        im['/Type'], im['/Subtype'] = pikepdf.Name('/XObject'), pikepdf.Name('/Image')
        im['/Width'] = im['/Height'] = 100
        im['/ColorSpace'], im['/BitsPerComponent'], im['/Filter'] = (
            pikepdf.Name('/DeviceRGB'),
            8,
            pikepdf.Name('/FlateDecode'),
        )
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg['/Resources'] = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=im))
        pg['/Contents'] = pdf.make_stream(b'q 612 0 0 792 0 0 cm /Im0 Do Q\n')
    pdf.save(str(path))


def plan(tmp_path, monkeypatch, pages, strong, jobs_, name):
    pdf_p = tmp_path / f'scan{pages}.pdf'
    if not pdf_p.exists():
        scan_pdf(pdf_p, pages)
    langs = set(intake.CJK_PROBE_LANGS.split('+') + intake.VERT_PROBE_LANGS.split('+') + ['eng'])
    monkeypatch.setattr(intake, 'tool_versions', lambda: {'tesseract': '5.5.3', 'tesseract_langs': sorted(langs)})
    monkeypatch.setattr(intake, 'render', lambda doc, idx, dpi, out: pathlib.Path(out).write_bytes(b'PNG'))
    monkeypatch.setattr(intake, 'osd_detail', lambda img, env=None: {'script': None, 'conf': 0.0})
    fake = FakeTesseract(strong=strong)
    monkeypatch.setattr(intake, 'run', fake)
    monkeypatch.setenv('TESSERACT_JOBS', str(jobs_))
    out = tmp_path / name
    monkeypatch.setattr(sys, 'argv', ['intake.py', str(pdf_p), str(out), '--plan-only'])
    rc = intake.main()
    rec = json.loads((out / 'intake.json').read_text(encoding='utf-8'))
    return rc, rec, fake


def clockless(x):
    """intake.json without what the clock writes (its times, seconds and `written`)."""
    if isinstance(x, dict):
        return {
            k: clockless(v)
            for k, v in x.items()
            if not ('second' in k or k in ('started', 'finished', 'made', 'date', 'time', 'at', 'written'))
        }
    if isinstance(x, list):
        return [clockless(v) for v in x]
    return x


@pytest.mark.parametrize(
    'pages,strong,mode',
    [
        (6, {3, 4}, 'all'),  # up to 12 pages: every page probed
        (6, set(), 'all'),
        (30, {11}, 'until the first CJK page'),  # more: a sample spread through the book, stopping at a hit
        (30, set(), 'until the first CJK page'),
    ],
)
def test_a_plan_only_intake_writes_the_same_record_at_one_and_at_three(tmp_path, monkeypatch, pages, strong, mode):
    rc1, rec1, f1 = plan(tmp_path, monkeypatch, pages, strong, 1, 'one')
    rc3, rec3, f3 = plan(tmp_path, monkeypatch, pages, strong, 3, 'three')
    assert rec1['cjk_probe']['mode'] == mode
    assert rc1 == rc3 and clockless(rec1) == clockless(rec3)
    assert all(c['env'] is None for c in f1.calls) and f1.peak == 1
    probe3 = [c for c in f3.calls if c['env'] is not None]
    assert probe3 and all(c['env']['OMP_THREAD_LIMIT'] == '1' for c in probe3)
    if strong and mode == 'until the first CJK page':
        assert rc1 == 3 and rec1['cjk_probe']['cjk_pages'] and rec1['cjk_probe']['pages_checked'] < pages
