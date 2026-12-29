"""What the review page needs before it opens, and when the server's heavy jobs start: the boxes in a process of their own (review/boxes.py), the
results kept in _audit (review/ahead.py), and the order of the server's background work."""

import json
import os
import shutil
import threading
import time
import urllib.request

import langpdf
import pytest
from ports import serving
from test_lang_trial import _make_sample
from test_review_acrobat import R, places, stop  # noqa: F401

from lib import c2groups, langboxes, langtrial
from review import ahead, boxes, core, server


# ------------------------------------------------------------------ the boxes in a process of their own
def test_the_boxes_are_the_same_from_a_process_of_their_own(tmp_path):
    src = langpdf.build(str(tmp_path / 'in.pdf'), [{'text': 'Hello there'}, {'text': 'Kokinshu'}, {'text': 'Other'}])
    kept: dict = {}
    here = langboxes.from_places(src, places(), rects=kept)
    folder = tmp_path / 'draft'
    folder.mkdir()
    res, rects = boxes.apart('input', src, src, places(), {}, str(folder), lambda p: None)
    assert res == here and rects == kept and res['pages'] and list(folder.iterdir()) == []
    assert boxes.apart('input', src, src, places(), kept, str(folder), lambda p: None) == (
        here,
        kept,
    )  # with the rectangles kept from before
    assert boxes.apart('draft', src, src, places(), {}, str(folder), lambda p: None)[0] == langboxes.from_tags(
        src, src, places()
    )


def test_a_place_that_is_skipped_or_not_found_comes_back_as_it_was():
    rects = {
        boxes.FRAMES: {3: (612.0, 792.0, 0, True), 4: None},
        (3, ((1, 0, 7),)): [[1.5, 2, 3, 4]],
        (3, ((2, 0, 1), (5, 0, 2))): None,
        (4, ((1, 0, 0),)): 'skipped',
    }
    assert boxes.unpack_rects(json.loads(json.dumps(boxes.pack_rects(rects)))) == rects


def test_a_process_that_fails_leaves_no_file_and_says_so(tmp_path):
    with pytest.raises(ValueError):
        boxes.apart('input', str(tmp_path / 'gone.pdf'), None, places(), {}, str(tmp_path), lambda p: None)
    assert list(tmp_path.iterdir()) == []


# ------------------------------------------------------------------ the language places a tag can't reach, kept
def rows():
    keys = ('cjk|地獄と極楽', 'unk|kami', 'unk|spoken')
    return [
        {'id': f'lang:{i}', 'kind': core.LANG_KIND, 'loc': ['language_parts', 'forms', i], 'context': {'form_key': key}}
        for i, key in enumerate(keys)
    ]


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    run, pdf, ai = _make_sample(tmp_path)
    os.makedirs(os.path.join(run, '_audit'), exist_ok=True)
    calls = []
    real = core.lang_untaggable

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(core, 'lang_untaggable', counted)
    return run, pdf, ai, calls


def test_the_kept_answer_is_the_same_and_the_callers_own(sample):
    run, pdf, ai, calls = sample
    first = ahead.untaggable(run, run, {'pdf': pdf}, ai, {}, rows())
    again = ahead.untaggable(run, run, {'pdf': pdf}, ai, {}, rows())
    assert (
        len(calls) == 1
        and again == first
        and all(isinstance(k, tuple) for k in again['runs'])
        and again['runs']
        and again['rows']
    )
    again['rows'].clear()  # core.mark_correction_untaggable adds to it
    assert ahead.untaggable(run, run, {'pdf': pdf}, ai, {}, rows()) == first


def test_everything_that_it_reads_asks_for_a_new_answer(sample, tmp_path, monkeypatch):
    run, pdf, ai, calls = sample
    base = {'data': {'pdf': pdf}, 'ai': ai, 'digest': {}, 'items': rows()}

    def key(run_dir=run, **k):
        x = {**base, **k}
        return ahead.untaggable_key(run, run_dir, x['data'], x['ai'], x['digest'], x['items'])

    seen = [key()]
    assert key() == seen[0]

    def differs(**k):
        now = key(**k)
        assert now not in seen, k
        seen.append(now)

    other = tmp_path / 'other.pdf'
    shutil.copy(pdf, other)
    with open(other, 'ab') as f:
        f.write(b'\n%')
    differs(data={'pdf': str(other)})  # the review's PDF
    differs(ai={**ai, 'document': {'title': 'Another'}})  # the AI's order
    differs(items=rows()[:2])  # the rows
    differs(items=[{**r, 'loc': ['language_parts', 'forms', 9]} for r in rows()])
    words = {**ai, 'ocr_words': [{'id': 0, 'reading': 'x'}]}
    differs(ai=words)
    differs(ai=words, digest={'ocr_words': [{'id': 0, 'page': 1}]})  # the pages rewritten from OCR
    trial = os.path.join(run, langtrial.TRIAL_FILE)
    with open(trial, 'w') as f:
        f.write('{}')
    differs()
    os.remove(trial)
    done = tmp_path / 'done'
    done.mkdir()
    rec = {
        'document': {'output': 'out.pdf'},
        'workorder': {'language_parts': {'forms': []}},
        'apply': {'language_parts': {}},
    }

    def result(record=rec, pdf_bytes=b'one'):
        (done / 'out.pdf').write_bytes(pdf_bytes)
        core.save(str(done / 'record.json'), record)
        differs(run_dir=str(done))

    result()
    result(pdf_bytes=b'two')  # the finished PDF
    result({**rec, 'workorder': {'language_parts': {'forms': [1]}}}, b'one')  # its decisions
    result({**rec, 'apply': {'language_parts': {'record': 1}}}, b'one')  # its results
    monkeypatch.setattr(ahead, '_code', lambda: 'other code')
    differs()


def test_a_change_in_any_file_of_the_review_or_the_library_is_a_change_of_the_code(tmp_path, monkeypatch):
    for folder in ('lib', 'review'):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / 'one.py').write_text('A = 1\n')
    monkeypatch.setattr(core, 'HERE', str(tmp_path))
    seen = [ahead._code()]
    assert ahead._code() == seen[0]

    def write(name, text):
        (tmp_path / name).write_text(text)
        now = ahead._code()
        assert now not in seen, name
        seen.append(now)

    write('review/a_new_file.py', 'B = 1\n')
    write('review/a_new_file.py', 'B = 2\n')
    write('review/one.py', 'A = 2\n')
    write('lib/one.py', 'A = 3\n')
    (tmp_path / 'review' / 'page.html').write_text('not code')
    assert ahead._code() == seen[-1]


def test_an_answer_with_a_part_that_could_not_be_read_is_not_kept(sample, monkeypatch):
    run, pdf, ai, calls = sample

    def broken(*a, **k):
        raise RuntimeError('cannot be read now')

    with monkeypatch.context() as m:
        m.setattr(langboxes, 'untaggable_runs', broken)
        ahead.untaggable(run, run, {'pdf': pdf}, ai, {}, rows())
    assert not os.path.exists(os.path.join(run, '_audit', ahead.FILE))
    ahead.untaggable(run, run, {'pdf': pdf}, ai, {}, rows())
    assert len(calls) == 2 and os.path.exists(os.path.join(run, '_audit', ahead.FILE))
    with open(os.path.join(run, '_audit', ahead.FILE), 'w') as f:
        f.write('{"key": ')  # a damaged file is read again
    ahead.untaggable(run, run, {'pdf': pdf}, ai, {}, rows())
    assert len(calls) == 3


def test_a_helper_that_fails_never_stops_a_review(tmp_path, capsys):
    ahead.ready(str(tmp_path))
    assert 'the review page will work out its suggested groups itself' in capsys.readouterr().out


def test_a_review_that_a_person_waits_for_never_waits_for_the_groups(sample, monkeypatch):
    run, pdf, ai, calls = sample
    started = []
    monkeypatch.setattr(c2groups, 'apart', lambda *a, **k: started.append(a))
    monkeypatch.setattr(core, 'auto_rows', lambda *a, **k: [])
    monkeypatch.setattr(core, 'suggested_job', lambda *a, **k: {})
    core.save(os.path.join(run, 'review_items.json'), {'pdf': pdf, 'items': rows()})
    core.save(os.path.join(run, 'workorder.ai.json'), ai)
    ahead.ready(run, run, groups=False)
    assert started == [] and len(calls) == 1  # the language places are ready, the groups are left to the server
    ahead.ready(run, run)
    assert len(started) == 1 and len(calls) == 1


# ------------------------------------------------------------------ the order of the server's work
def get(port, path):
    with urllib.request.urlopen(f'http://127.0.0.1:{port}{path}', timeout=30) as r:
        return r.read()


def until(test, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def jobs(monkeypatch):
    """The names of the jobs in the order they started, with stand-ins that end at once."""
    names = []

    def apart(job, folder, hold=None):
        names.append('suggested')
        return {'groups': [], 'outline': []}

    def worked(*a):
        names.append('boxes')
        return {'pages': {}, 'not_shown': {}, 'skipped_pages': [], 'dashed': True, 'flags': {}}, {boxes.FRAMES: {}}

    monkeypatch.setattr(c2groups, 'apart', apart)
    monkeypatch.setattr(boxes, 'apart', worked)
    monkeypatch.setattr(server, 'sweep_drafts', lambda: names.append('sweep'))
    return names


def test_the_heavy_jobs_wait_for_the_first_page(R, jobs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, 'QUIET', 0.2)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    try:
        time.sleep(0.8)
        assert jobs == []
        get(t.port, '/')
        assert until(lambda: {'suggested', 'boxes', 'sweep'} <= set(jobs)) and jobs.count('suggested') == 1
    finally:
        stop(t.port, t)


def test_a_page_that_never_opens_does_not_hold_them_back(R, jobs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, 'FIRST_PAGE_WAIT', 0.3)
    monkeypatch.setattr(server, 'QUIET', 0.1)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    try:
        assert until(lambda: 'boxes' in jobs)
    finally:
        stop(t.port, t)


def test_they_start_with_the_server_when_asked_to(R, jobs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, 'FIRST_PAGE_WAIT', 60)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False, start_at_once=True))
    try:
        assert until(lambda: 'boxes' in jobs)
    finally:
        stop(t.port, t)


def test_a_request_that_needs_a_job_starts_it_once(R, jobs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, 'FIRST_PAGE_WAIT', 60)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    try:
        asked = [threading.Thread(target=get, args=(t.port, '/suggested-groups')) for _ in range(8)]
        for a in asked:
            a.start()
        for a in asked:
            a.join()
        assert until(lambda: json.loads(get(t.port, '/suggested-groups'))['state'] == 'ready') and jobs == ['suggested']
    finally:
        stop(t.port, t)


def test_the_server_that_ends_first_starts_none_of_them(R, jobs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, 'FIRST_PAGE_WAIT', 0.8)
    t = serving(lambda port: server.serve(str(R), '2026-12-27', port, open_browser=False))
    stop(t.port, t)
    assert not t.is_alive()
    time.sleep(1.2)
    assert jobs == []


def test_quiet_is_no_request_for_a_while():
    fg = server.Foreground()
    never = threading.Event().is_set
    start = time.monotonic()
    fg.wait_quiet(0.2, 5, never)
    assert 0.15 <= time.monotonic() - start < 2
    with fg:
        start = time.monotonic()
        fg.wait_quiet(0.1, 0.4, never)  # one is under way: only the limit ends it
        assert 0.35 <= time.monotonic() - start < 2
    fg.wait_quiet(30, 60, lambda: True)  # the server stops


def test_a_review_opened_again_starts_with_its_groups(R, monkeypatch):  # noqa: F811
    """What prepare() and open_session() keep is what the server asks for: it finds both and reads no PDF for them."""
    run = str(R)
    ahead.ready(run, run)
    kept = core.load(os.path.join(run, '_audit', c2groups.FILE))
    assert kept and os.path.exists(os.path.join(run, '_audit', ahead.FILE))
    asked = []
    real = core.lang_untaggable
    monkeypatch.setattr(core, 'lang_untaggable', lambda *a, **k: (asked.append('places'), real(*a, **k))[1])
    t = serving(lambda port: server.serve(run, '2026-12-27', port, open_browser=False, start_at_once=True))
    try:
        assert until(lambda: json.loads(get(t.port, '/suggested-groups'))['state'] == 'ready') and asked == []
        assert core.load(os.path.join(run, '_audit', c2groups.FILE))['key'] == kept['key']
    finally:
        stop(t.port, t)
