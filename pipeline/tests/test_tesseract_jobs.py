"""test_tesseract_jobs.py: #220, intake's CJK probe reading up to TESSERACT_JOBS pages at once (default 3), each Tesseract
process on one thread (OMP_THREAD_LIMIT=1). No Tesseract needed: intake.run is replaced by a fake that answers Tesseract's
TSV per page image, so the tests run where Tesseract isn't installed (CI's validate job). Timing is held by a barrier and
events, never by a clock.
- TESSERACT_JOBS is read as a whole number of at least 1 (default 3); batch_api.sh with JOBS above 1 and the app set 1;
- one at a time: no thread and intake's own environment, as before; several: never more than n at once, all n really at
  once, OMP_THREAD_LIMIT=1 on each, results in page order;
- a caller that stops early sees no later page, every image is removed, and no page past the window is rendered;
- the layer check (layer_cjk_hits) gives the same answer read one at a time and three at a time;
- a whole --plan-only intake writes the same intake.json at 1 and at 3, in the probe's "all" and "until the first CJK
  page" modes (only its own clock differs).
"""
import os, sys, json, pathlib, threading, subprocess, pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intake

TSV_HEAD = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
CJK = '春はあけぼのやうやう白くなりゆく山ぎは少しあかりて紫だちたる雲'   # 30 CJK letters: the classical lines test_cjk_probe.py already uses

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
            self.now += 1; self.peak = max(self.peak, self.now); n_call = len(self.calls)
            self.calls.append({'page': page_of(cmd[1]), 'env': kw.get('env'), 'thread': threading.current_thread().name})
        try:
            if self.barrier is not None and n_call < self.barrier.parties: self.barrier.wait(10)
            p = page_of(cmd[1])
            return subprocess.CompletedProcess(cmd, 0, tsv(p, p in self.strong), '')
        finally:
            with self.lock: self.now -= 1

def imgs(tmp_path, rendered):
    def img_of(p):
        rendered.append(p); path = tmp_path / f'cjk{p}.png'; path.write_bytes(b'PNG'); return str(path)
    return img_of


# ------------------------------------------------------------------ the setting
@pytest.mark.parametrize('v,n', [(None, 3), ('', 3), ('1', 1), ('3', 3), (' 2 ', 2), ('0', 1), ('-1', 1), ('three', 3)])
def test_tesseract_jobs_is_read_as_a_whole_number_of_at_least_one(v, n):
    assert intake.tesseract_jobs({} if v is None else {'TESSERACT_JOBS': v}) == n


# ------------------------------------------------------------------ who sets it to 1
@pytest.mark.parametrize('jobs_,tess', [('1', '5'), ('3', '1'), ('10', '1')])
def test_batch_api_reads_one_page_at_a_time_unless_it_runs_one_book_at_a_time(jobs_, tess):
    """batch_api.sh's TESSERACT_JOBS line, with a caller asking for 5: it stands only when JOBS is 1."""
    from test_language_parallel import batch_lines
    script = f'JOBS={jobs_}\n' + '\n'.join(batch_lines('TESSERACT_JOBS')) + '\necho "$TESSERACT_JOBS"'
    r = subprocess.run(['bash', '-c', script], env=dict(os.environ, TESSERACT_JOBS='5'), capture_output=True, text=True)
    assert r.stdout.split() == [tess]

def test_start_env_reads_three_only_for_a_job_alone():
    from webapp import jobs, config
    assert jobs.start_env({'TESSERACT_JOBS': '7'}, {'max_jobs': 1})['TESSERACT_JOBS'] == '1'
    assert jobs.start_env({'TESSERACT_JOBS': '7'}, {'max_jobs': 1}, alone=True)['TESSERACT_JOBS'] == '3'
    assert 'TESSERACT_JOBS' not in config.BASE_ENV + config.JOB_ENV    # never the app's own environment

def _queue(J, jobs, tmp_path, *names, env=None):
    import test_jobs_long_book as LB
    small = LB.pdf(tmp_path / 'a.pdf', 3)
    for n in names: jobs.create(J, 'run', f'{n}/x', ['bash', 'run_api.sh', small, n, 'x'], dict(env or {}))

def _tess(jobs, J, run):
    return next(j for j in jobs.all_jobs(J) if j['run'] == run)['env']['TESSERACT_JOBS']

def test_the_dispatcher_gives_three_to_a_job_that_starts_alone_and_one_to_the_rest(tmp_path, monkeypatch):
    """The app's dispatcher (tick), its start replaced (nothing runs): a job started with no other job running reads 3
    pages at once; the jobs started beside it on the same pass, and a job started while one runs, read 1."""
    from webapp import jobs
    import test_jobs_long_book as LB
    J, started = LB.setup(tmp_path, monkeypatch)
    s = {'max_jobs': 3, 'runs': str(tmp_path / 'runs')}
    _queue(J, jobs, tmp_path, 'a', 'b', env={'TESSERACT_JOBS': '5'})
    jobs.tick(J, s)
    assert started == ['a/x', 'b/x'] and _tess(jobs, J, 'a/x') == '3' and _tess(jobs, J, 'b/x') == '1'
    _queue(J, jobs, tmp_path, 'c')                              # a and b still running
    jobs.tick(J, s)
    assert started[-1] == 'c/x' and _tess(jobs, J, 'c/x') == '1'
    for j in jobs.all_jobs(J):                                  # all three end; the next one starts alone again
        j.update(status='done', ended=jobs.now(), exit=0); jobs.save(J, j)
    _queue(J, jobs, tmp_path, 'd')
    jobs.tick(J, s)
    assert started[-1] == 'd/x' and _tess(jobs, J, 'd/x') == '3'

def test_a_batchs_estimates_always_read_one_page_at_a_time_and_a_single_run_alone_still_three(tmp_path, monkeypatch):
    """Review 11 M1: ten queued batch estimates with nothing running all start with TESSERACT_JOBS=1 (no batch runs more
    Tesseract processes than one per PDF); once they end, a single run that starts alone still gets 3."""
    from webapp import jobs
    import test_jobs_long_book as LB
    J, started = LB.setup(tmp_path, monkeypatch)
    small = LB.pdf(tmp_path / 'a.pdf', 3)
    for i in range(10):
        jobs.create(J, 'batch-estimate', f'batches/b/p{i}', ['bash', 'run_api.sh', small, f'p{i}', 'b'], {})
    s = {'max_jobs': 3, 'batch_estimate_jobs': 10, 'runs': str(tmp_path / 'runs')}
    jobs.tick(J, s)
    est = [j for j in jobs.all_jobs(J) if j['kind'] == 'batch-estimate']
    assert len(started) == 10 and all(j['env']['TESSERACT_JOBS'] == '1' for j in est)
    for j in est: j.update(status='done', ended=jobs.now(), exit=0); jobs.save(J, j)
    _queue(J, jobs, tmp_path, 'a')
    jobs.tick(J, s)
    assert started[-1] == 'a/x' and _tess(jobs, J, 'a/x') == '3'

def test_a_running_job_that_takes_no_place_still_keeps_the_next_one_at_one(tmp_path, monkeypatch):
    """"No other job running" means any job: a review page (not counted against "Single Runs") is enough."""
    from webapp import jobs
    import test_jobs_long_book as LB
    J, started = LB.setup(tmp_path, monkeypatch)
    small = LB.pdf(tmp_path / 'a.pdf', 3)
    r = jobs.create(J, 'review', 'r/x', ['python3', 'review_workorder.py'], {}, counted=False)
    r.update(status='running', started=jobs.now(), pid=1, pgid=1); jobs.save(J, r)
    jobs.create(J, 'run', 'a/x', ['bash', 'run_api.sh', small, 'a', 'x'], {})
    jobs.tick(J, {'max_jobs': 3, 'runs': str(tmp_path / 'runs')})
    assert started == ['a/x'] and _tess(jobs, J, 'a/x') == '1'


# ------------------------------------------------------------------ probe_each
def test_one_at_a_time_is_as_before_no_thread_and_intakes_own_environment(tmp_path, monkeypatch):
    fake = FakeTesseract(strong={2}); monkeypatch.setattr(intake, 'run', fake); rendered = []
    out = list(intake.probe_each([1, 2, 3], imgs(tmp_path, rendered), 'jpn', 1))
    assert [p for p, _ in out] == [1, 2, 3] and rendered == [1, 2, 3] and fake.peak == 1
    assert all(c['env'] is None and c['thread'] == threading.current_thread().name for c in fake.calls)
    assert [intake.cjk_page_strong(r) for _, r in out] == [False, True, False]
    assert not list(tmp_path.glob('*.png'))

def test_three_at_a_time_never_more_all_three_at_once_one_thread_each_in_page_order(tmp_path, monkeypatch):
    fake = FakeTesseract(strong={4, 7}, barrier=threading.Barrier(3)); monkeypatch.setattr(intake, 'run', fake); rendered = []
    out = list(intake.probe_each(list(range(1, 10)), imgs(tmp_path, rendered), 'jpn', 3))
    assert [p for p, _ in out] == list(range(1, 10)) and rendered == list(range(1, 10))
    assert fake.peak == 3                                     # the barrier let no call through until three were in
    assert all(c['env']['OMP_THREAD_LIMIT'] == '1' for c in fake.calls)
    assert all(c['thread'] != threading.current_thread().name for c in fake.calls)
    one = FakeTesseract(strong={4, 7}); monkeypatch.setattr(intake, 'run', one)
    assert out == list(intake.probe_each(list(range(1, 10)), imgs(tmp_path, []), 'jpn', 1))   # the same results, page for page
    assert not list(tmp_path.glob('*.png'))

def test_a_caller_that_stops_early_sees_no_later_page_and_every_image_is_removed(tmp_path, monkeypatch):
    fake = FakeTesseract(strong={2}); monkeypatch.setattr(intake, 'run', fake); rendered = []
    seen = []
    import contextlib
    with contextlib.closing(intake.probe_each(list(range(1, 13)), imgs(tmp_path, rendered), 'jpn', 3)) as each:
        for p, r in each:
            seen.append(p)
            if intake.cjk_page_strong(r): break
    assert seen == [1, 2]
    assert max(rendered) <= 2 + 3                             # the window: no page past it was rendered
    assert not list(tmp_path.glob('*.png'))                    # the pages sent ahead finished and were removed


# ------------------------------------------------------------------ the layer check
@pytest.mark.parametrize('pick,pics,keep,strong', [
    ([3, 9, 15, 21, 27, 33], None, set(), {15}),               # REOCR: the sample stops at its first hit
    ([3, 9, 15, 21, 27, 33], None, {9}, {21}),
    ([3, 9, 15], [40, 41, 42, 43, 44, 45], set(), {9, 43}),     # a sample hit and a picture-like hit
    ([3, 9, 15], [9, 41, 42], {41}, {9, 42}),                  # a sample hit is never probed again as a picture
    ([3, 9, 15], [40, 41], set(), set())])
def test_the_layer_check_answers_the_same_one_at_a_time_and_three_at_a_time(tmp_path, monkeypatch, pick, pics, keep, strong):
    def one_way(n):
        fake = FakeTesseract(strong=strong); monkeypatch.setattr(intake, 'run', fake); rendered = []
        img_of = imgs(tmp_path, rendered)
        def probe(i):                                          # the old single-page probe, as intake.py had it
            img = img_of(i)
            try: return intake.cjk_probe(img, 'jpn', detail=True)
            finally: os.remove(img)
        many = None if n == 0 else (lambda pages: intake.probe_each(pages, img_of, 'jpn', n))
        hit, by_, rec = intake.layer_cjk_hits(pick, (lambda: list(pics)) if pics is not None else None, keep, probe, many)
        for k in ('seconds', 'picture_like_seconds'): rec.pop(k, None)
        return (hit, by_, rec), [c['page'] for c in fake.calls]
    old, old_pages = one_way(0)
    assert one_way(1) == (old, old_pages)
    new, new_pages = one_way(3)
    assert new == old and set(old_pages) <= set(new_pages)     # three at a time may read past a stop; never counts it
    assert not list(tmp_path.glob('*.png'))


# ------------------------------------------------------------------ a whole --plan-only intake
def scan_pdf(path, pages):
    import pikepdf, zlib
    pdf = pikepdf.Pdf.new()
    for _ in range(pages):
        im = pdf.make_stream(zlib.compress(b'\xff' * (100 * 100 * 3)))
        im['/Type'], im['/Subtype'] = pikepdf.Name('/XObject'), pikepdf.Name('/Image')
        im['/Width'] = im['/Height'] = 100
        im['/ColorSpace'], im['/BitsPerComponent'], im['/Filter'] = pikepdf.Name('/DeviceRGB'), 8, pikepdf.Name('/FlateDecode')
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg['/Resources'] = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=im))
        pg['/Contents'] = pdf.make_stream(b'q 612 0 0 792 0 0 cm /Im0 Do Q\n')
    pdf.save(str(path))

def plan(tmp_path, monkeypatch, pages, strong, jobs_, name):
    pdf_p = tmp_path / f'scan{pages}.pdf'
    if not pdf_p.exists(): scan_pdf(pdf_p, pages)
    langs = set(intake.CJK_PROBE_LANGS.split('+') + intake.VERT_PROBE_LANGS.split('+') + ['eng'])
    monkeypatch.setattr(intake, 'tool_versions', lambda: {'tesseract': '5.5.3', 'tesseract_langs': sorted(langs)})
    monkeypatch.setattr(intake, 'render', lambda doc, idx, dpi, out: pathlib.Path(out).write_bytes(b'PNG'))
    monkeypatch.setattr(intake, 'osd_detail', lambda img: {'script': None, 'conf': 0.0})
    fake = FakeTesseract(strong=strong); monkeypatch.setattr(intake, 'run', fake)
    monkeypatch.setenv('TESSERACT_JOBS', str(jobs_))
    out = tmp_path / name
    monkeypatch.setattr(sys, 'argv', ['intake.py', str(pdf_p), str(out), '--plan-only'])
    rc = intake.main()
    rec = json.loads((out / 'intake.json').read_text(encoding='utf-8'))
    return rc, rec, fake

def clockless(x):
    """intake.json without what the clock writes (its times, seconds and `written`)."""
    if isinstance(x, dict):
        return {k: clockless(v) for k, v in x.items() if not ('second' in k or k in ('started', 'finished', 'made', 'date', 'time', 'at', 'written'))}
    if isinstance(x, list): return [clockless(v) for v in x]
    return x

@pytest.mark.parametrize('pages,strong,mode', [
    (6, {3, 4}, 'all'),                                        # up to 12 pages: every page probed
    (6, set(), 'all'),
    (30, {11}, 'until the first CJK page'),                    # more: a sample spread through the book, stopping at a hit
    (30, set(), 'until the first CJK page')])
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
