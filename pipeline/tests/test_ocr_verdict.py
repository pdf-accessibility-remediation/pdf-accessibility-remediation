"""test_ocr_verdict.py: the OCR text verdict (review/ocr.py, review_ocr.py, the review page's OCR routes), on synthetic run
folders and a one-page synthetic PDF. No model, nothing sent.

    python -m pytest tests/test_ocr_verdict.py -q

What is tested: #71's estimate of the accent marks an existing OCR layer lacks (glance and the section's plain
sentence; review.md's row is checked by the regression book romanization-ocr); the checks on a verdict (the three verdicts, one line, limits, "|" and "](" refused, pages within the
book, a reason except for "sent to a language reader", "I read" for non-Latin pages); review.md's row wording for each
verdict (the first two as review_ocr.py always wrote them); the writer (history kept, via and session, every file written
whole, no reviews/ folder left behind) and its lock (review_ocr.py refused while another process holds reviews/.lock);
the OCR-only page's routes (page text served only for the section's own pages; a verdict recorded; Close); and Ctrl+C
during a verdict write waiting until it is written.
"""

import os, sys, json, time, queue, signal, threading, subprocess, urllib.request, urllib.error
import pytest
import pikepdf
from ports import port_in, printed_port, serving
from review import core, ocr as O, sessions as S
from lib import glance as G
from test_dates import js_file_cmd, js_runner
from test_review_sessions import up  # noqa: E402  (waits for the server to answer)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def intake(added=(1,), cjk=(), ocr_lang='eng', pages=3):
    return {
        'original': {'file': 'book.pdf', 'pages': pages},
        'settings': {'OCR_LANG': ocr_lang},
        'ocr': {
            'pages_with_ocr_text': list(added),
            'per_page': [{'page': p, 'words': 12, 'tokens': 14} for p in added],
            'junk': {str(p): {'share': 0.07, 'junk': 1, 'tokens': 14, 'examples': ['#']} for p in added},
        },
        'cjk_probe': {'cjk_pages': list(cjk), 'cjk_characters': {str(p): 40 for p in cjk}},
        'review': {'ocr_text_approved': None},
    }


def run_folder(tmp_path, it=None, pdf=True):
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    core.save(str(R / '_intake' / 'intake.json'), it or intake())
    if pdf:
        doc = pikepdf.new()
        font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)
        for t in ('Page one: Kailua', 'Page two', 'Page three'):
            page = doc.add_blank_page(page_size=(300, 300))
            page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
            page.Contents = doc.make_stream(f'BT /F1 12 Tf 20 250 Td ({t}) Tj ET'.encode())
        doc.save(str(R / '_intake' / 'intake.pdf'), deterministic_id=True)
    return str(R)


# ------------------------------------------------------------------ the checks
def test_the_three_verdicts_and_the_text_rules():
    it = intake()
    v = O.check(
        {'verdict': 'Approved', 'reviewer': ' Kim ', 'reason': 'read\nagainst  the scan', 'pages': '1-2, 3'},
        it,
        3,
        '2026-10-31',
    )
    assert v == {
        'verdict': 'approved',
        'reviewer': 'Kim',
        'date': '2026-10-31',
        'reason': 'read against the scan',
        'pages': '1-2, 3',
    }
    s = O.check(
        {'verdict': 'sent to a language reader', 'reviewer': 'Kim', 'to': 'East Asia Library'}, it, 3, '2026-10-31'
    )
    assert s == {
        'verdict': 'sent to a language reader',
        'reviewer': 'Kim',
        'date': '2026-10-31',
        'to': 'East Asia Library',
    }  # no reason needed
    bad = [
        ({'verdict': 'maybe', 'reviewer': 'K', 'reason': 'r'}, 'one of'),
        ({'verdict': 'approved', 'reviewer': '', 'reason': 'r'}, 'name is needed'),
        ({'verdict': 'not approved', 'reviewer': 'K'}, 'reason is needed'),
        ({'verdict': 'approved', 'reviewer': 'K', 'reason': 'a | b'}, '"|"'),
        ({'verdict': 'approved', 'reviewer': 'K|L', 'reason': 'r'}, '"|"'),
        ({'verdict': 'approved', 'reviewer': 'K', 'reason': '[x](javascript:alert(1))'}, r'"\]\("'),
        ({'verdict': 'approved', 'reviewer': 'K', 'reason': 'r' * 1001}, 'at most 1000'),
        ({'verdict': 'approved', 'reviewer': 'K' * 81, 'reason': 'r'}, 'at most 80'),
        ({'verdict': 'approved', 'reviewer': 'K', 'reason': 'r', 'pages': '2-1'}, 'goes up'),
        ({'verdict': 'approved', 'reviewer': 'K', 'reason': 'r', 'pages': '4'}, 'pages 1 to 3'),
        ({'verdict': 'approved', 'reviewer': 'K', 'reason': 'r', 'pages': 'p. 3'}, 'for example'),
        ({'verdict': 'sent to a language reader', 'reviewer': 'K', 'to': 'a|b'}, '"|"'),
    ]
    for fields, msg in bad:
        with pytest.raises(ValueError, match=msg):
            O.check(fields, it, 3, '2026-10-31')
    with pytest.raises(ValueError, match='YYYY-MM-DD'):
        O.check({'verdict': 'approved', 'reviewer': 'K', 'reason': 'r'}, it, 3, '31/10/2026')


def test_non_latin_pages_need_i_read_to_approve():
    cjk = intake(added=(1, 2), cjk=(2,), ocr_lang='chi_tra+eng')
    lang = O.languages(cjk, [1, 2])
    assert lang == {'non_latin': True, 'names': ['Chinese (Traditional)'], 'label': 'Chinese (Traditional)'}
    with pytest.raises(ValueError, match='read Chinese'):
        O.check({'verdict': 'approved', 'reviewer': 'K', 'reason': 'r'}, cjk, 3)
    ok = O.check({'verdict': 'approved', 'reviewer': 'K', 'reason': 'r', 'reads': ['Chinese (Traditional)']}, cjk, 3)
    assert ok['reads'] == ['Chinese (Traditional)']
    for v in ('not approved', 'sent to a language reader'):  # always allowed
        assert O.check({'verdict': v, 'reviewer': 'K', 'reason': 'r'}, cjk, 3)['verdict'] == v
    han = intake(added=(1,), cjk=(1,), ocr_lang='eng')  # Han found, no CJK language named: never guessed
    assert O.languages(han, [1])['label'] == 'the language of these pages'
    kana = {'ocr_layer_test': {'verdict': 'unusable', 'pages': [{'page': 3, 'script': 'kana'}]}, 'ocr': {}}
    assert O.languages(kana, [3])['names'] == ['Japanese']  # kana is Japanese (team rule)
    assert not O.languages(intake(), [1])['non_latin']
    assert (
        O.text_lang(cjk) == (None, 'it was read as more than one language')
        and O.text_lang(intake(ocr_lang='jpn'))[0] == 'ja'
    )


def test_the_section_speaks_plainly(tmp_path):
    """The page is for library staff: language names, not OCR_LANG codes; no tool names or technical terms; "ex." for examples."""
    it = intake(added=(1, 2), cjk=(2,), ocr_lang='chi_tra+eng')
    it['ocr']['image_pages_without_text'] = [3]
    R = run_folder(tmp_path, it=it, pdf=False)
    s = O.section(R)
    assert s['what'] == [
        'During intake, OCR added text to 2 pages, read as Chinese (Traditional) and English.',
        'PDF 3 is a scanned page without OCR text: a person decides about it.',
    ]
    assert s['pages'][1]['findings'] == [
        '12 words read by OCR',
        '1 of 14 words and symbols look like junk (7%), ex. #',
        '40 Chinese, Japanese or Korean characters',
    ]
    text = json.dumps([s['what'], [p['findings'] for p in s['pages']], s['lang_why']])
    for word in (
        'OCR_LANG',
        'chi_tra',
        'tokens',
        'CJK',
        'layer',
        'for example',
        'PDFium',
        'pdfplumber',
        'Tesseract',
        '.json',
    ):
        assert word not in text, word
    assert O.and_list([1, 5, 9]) == '1, 5 and 9'
    layer = {'verdict': 'unusable', 'median_cer': 1.6, 'scored': 9, 'sample': 10, 'diacritics': {'pages': [3]}}
    assert O.layer_words(layer) == (
        'The book came with existing OCR text. During intake it was compared with a new OCR scan on 9 of 10 sample pages: '
        'it looks unusable (almost none of its characters match). It is missing accent marks on letters (ex. ā, ō) that a new OCR scan found.'
    )
    assert (
        O.plain_reason({'reason': 'Tesseract model haw is not installed'})
        == 'the OCR language needed to check it is not installed on this computer'
    )
    assert O.plain_reason({'reason': 'only 128 characters in the OCR layer'}) == 'only 128 characters in its OCR text'


def test_row_wording_for_each_verdict():
    base = {'reviewer': 'Kim', 'date': '2026-10-31', 'reason': 'checked', 'pages': '1-3'}
    assert G.ocr_verdict_row(dict(base, verdict='approved')) == (
        True,
        'approved by Kim on October 31, 2026 (pages 1-3): checked',
    )
    assert G.ocr_verdict_row(dict(base, verdict='not approved')) == (
        False,
        'not approved by Kim on October 31, 2026 (pages 1-3): checked',
    )
    sent = {'verdict': 'sent to a language reader', 'reviewer': 'Kim', 'date': '2026-10-31', 'to': 'East Asia Library'}
    assert G.ocr_verdict_row(sent) == (
        False,
        'sent to a language reader (East Asia Library) by Kim on October 31, 2026',
    )
    import review_ocr

    assert (
        review_ocr.row_text(dict(base, verdict='approved'))
        == '| OCR text reviewed by a person | OK | approved by Kim on October 31, 2026 (pages 1-3): checked |'
    )
    assert review_ocr.row_text(None) is None


# ------------------------------------------------------------------ the writer and its lock
def test_record_keeps_history_and_leaves_nothing_behind(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    v1, rec = O.record(
        R,
        {'verdict': 'not approved', 'reviewer': 'Kim', 'reason': 'garbled'},
        via='page',
        session='002',
        date='2026-10-30',
    )
    assert rec is None and v1['via'] == 'page' and v1['session'] == '002' and v1['recorded']
    v2, _ = O.record(
        R,
        {'verdict': 'approved', 'reviewer': 'Lee', 'reason': 'fixed upstream'},
        via='review_ocr.py',
        date='2026-10-31',
    )
    it = core.load(os.path.join(R, '_intake', 'intake.json'))
    assert it['review']['ocr_text_approved']['reviewer'] == 'Lee' and it['review']['history'][0]['reviewer'] == 'Kim'
    assert (
        'approved by Lee on October 31, 2026' in open(os.path.join(R, '_intake', 'intake.md'), encoding='utf-8').read()
    )
    left = [n for d in (R, os.path.join(R, '_intake')) for n in os.listdir(d) if n.endswith('.tmp')]
    assert not left and not os.path.exists(os.path.join(R, 'reviews'))  # no temp files, no reviews/ made for nothing


def test_a_book_without_ocr_text_is_refused(tmp_path):
    R = run_folder(tmp_path, it=intake(added=()), pdf=False)
    with pytest.raises(ValueError, match='no OCR text to review'):
        O.record(R, {'verdict': 'approved', 'reviewer': 'K', 'reason': 'r'}, via='page')


def test_review_ocr_is_refused_while_a_review_page_holds_the_lock(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    core.save(os.path.join(R, 'record.json'), {'intake': {}})  # a finished run
    os.makedirs(os.path.join(R, 'reviews'))
    other = subprocess.Popen(
        [sys.executable, '-c', 'import time; time.sleep(60)', 'review_workorder.py']
    )  # a live review process
    try:
        json.dump(
            {'pid': other.pid, 'since': '2026-10-31T10:00:00', 'what': 'reopen'},
            open(os.path.join(R, 'reviews', '.lock'), 'w'),
        )
        r = subprocess.run(
            [sys.executable, 'review_ocr.py', R, '--verdict', 'approved', '--reviewer', 'K', '--reason', 'r'],
            cwd=HERE,
            capture_output=True,
            text=True,
        )
        assert r.returncode == 1 and 'refused: another review of this run is running' in r.stderr
        assert (
            core.load(os.path.join(R, '_intake', 'intake.json'))['review']['ocr_text_approved'] is None
        )  # nothing written
        with pytest.raises(S.Refused):
            O.record(R, {'verdict': 'approved', 'reviewer': 'K', 'reason': 'r'}, via='page')
    finally:
        other.kill()
        other.wait()
    # the holder itself (held=True) records it
    O.record(R, {'verdict': 'not approved', 'reviewer': 'K', 'reason': 'r'}, via='page', held=True)
    assert (
        core.load(os.path.join(R, '_intake', 'intake.json'))['review']['ocr_text_approved']['verdict'] == 'not approved'
    )


# ------------------------------------------------------------------ the OCR-only page
def call(port, path, body=None):
    req = urllib.request.Request(
        f'http://127.0.0.1:{port}{path}',
        data=None if body is None else json.dumps(body).encode(),
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def seen(R):
    return {'seen': O.section(R)['state']}  # what the page sends back with a verdict (#227)


def ocr_data(R):
    return {
        'mode': 'ocr',
        'book': 'book.pdf',
        'run': 'run',
        'pages': 3,
        'pdf': os.path.join(R, '_intake', 'intake.pdf'),
        'items': [],
        'groups': {},
        'levels': [],
        'add_kinds': {},
        'addable': {},
        'session': {'key': 'k:ocr', 'id': None},
    }


def test_ocr_only_page_serves_listed_pages_and_records(tmp_path):
    from review import server

    R = run_folder(tmp_path)
    out = {}
    tmp = tmp_path / 'img'
    tmp.mkdir()
    t = serving(
        lambda port: out.update(
            v=server.serve(
                str(tmp), '2026-10-31', port, open_browser=False, run_dir=R, lock_held=True, data=ocr_data(R)
            )
        )
    )
    port = t.port
    up(port)
    st, b = call(port, '/')
    assert st == 200 and b'"mode": "ocr"' in b and b'"pages": [{"page": 1' in b
    st, b = call(port, '/ocr/text/1.json')
    assert st == 200 and json.loads(b)['text'] == 'Page one: Kailua'
    for p in (
        '/ocr/text/2.json',
        '/ocr/text/-1.json',
        '/ocr/text/..%2f1.json',
        '/ocr/text/%2e%2e/1.json',
        '/ocr/text/1',
    ):
        assert call(port, p)[0] == 404, p  # only the section's own pages
    assert call(port, '/save', {})[0] == 404  # no decisions in OCR-only mode
    for p in ('/draft', '/draft.pdf'):
        assert call(port, p)[0] == 404, p  # and no draft PDF
    assert call(port, '/draft', {})[0] == 404
    st, b = call(port, '/ocr-verdict', {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'a | b', **seen(R)})
    assert st == 400 and '"|"' in json.loads(b)['error']
    st, b = call(
        port,
        '/ocr-verdict',
        {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'checked against the scan', 'pages': '1'},
    )
    assert (
        st == 400 and 'Reload the page' in json.loads(b)['error']
    )  # from a page that doesn't say what it showed (#227)
    st, b = call(
        port,
        '/ocr-verdict',
        {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'checked against the scan', 'pages': '1', **seen(R)},
    )
    got = json.loads(b)
    assert (
        st == 200
        and got['recorded']['via'] == 'page'
        and 'session' not in got['recorded']
        and got['ocr']['current']['verdict'] == 'approved'
    )
    assert call(port, '/close', {})[0] == 200
    t.join(5)
    assert not t.is_alive()
    assert (
        core.load(os.path.join(R, '_intake', 'intake.json'))['review']['ocr_text_approved']['reason']
        == 'checked against the scan'
    )


SLOW_WRITE = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
from review import ocr as O, server
real = O.write
def slow(*a, **k):
    print('writing', flush=True); time.sleep(2); real(*a, **k); print('written', flush=True)
O.write = slow
R = sys.argv[2]
data = {'mode': 'ocr', 'book': 'b', 'run': 'r', 'pages': 3, 'pdf': R + '/_intake/intake.pdf', 'items': [], 'groups': {}, 'levels': [],
        'add_kinds': {}, 'addable': {}, 'session': {'key': 'k', 'id': None}}
server.serve(sys.argv[3], '2026-10-31', 0, open_browser=False, run_dir=R, lock_held=True, data=data)
print('ended', flush=True)
"""


class Output:
    """#147: the server's lines, read in a thread, so a test that waits for one gives up after a deadline: a server that
    ends, or stays up without printing it (a check that never runs), fails the test instead of hanging it."""

    def __init__(self, p):
        self.p, self.q, self.seen = p, queue.Queue(), []
        threading.Thread(
            target=lambda: [self.q.put(l) for l in iter(p.stdout.readline, '')] + [self.q.put('')], daemon=True
        ).start()

    def next(self, timeout):
        try:
            line = self.q.get(timeout=timeout)
        except queue.Empty:
            line = None
        if line:
            self.seen.append(line)
        return line

    def wait_for(self, word, timeout=30):
        end = time.monotonic() + timeout
        while True:
            line = self.next(max(0.01, end - time.monotonic()))
            assert line is not None, f'no "{word}" from the review page within {timeout} s: ' + ''.join(self.seen)
            assert line, f'the review page ended before it printed "{word}": ' + ''.join(self.seen)
            if word in line:
                return line

    def rest(self, timeout=20):
        """Everything the server prints until it ends (it must end within timeout)."""
        self.p.wait(timeout=timeout)
        out = []
        while line := self.next(5):
            out.append(line)
        return ''.join(out)


def test_ctrl_c_during_a_verdict_write_waits_for_it(tmp_path):
    R = run_folder(tmp_path)
    img = tmp_path / 'img'
    img.mkdir()
    p = subprocess.Popen([sys.executable, '-c', SLOW_WRITE, HERE, R, str(img)], stdout=subprocess.PIPE, text=True)
    try:
        out = Output(p)
        port = port_in(out.wait_for('review page:'))
        res = {}
        th = threading.Thread(
            target=lambda: res.update(
                r=call(
                    port, '/ocr-verdict', {'verdict': 'not approved', 'reviewer': 'Kim', 'reason': 'garbled', **seen(R)}
                )
            )
        )
        th.start()
        out.wait_for('writing')
        p.send_signal(signal.SIGINT)  # Ctrl+C in the middle of the write
        th.join(10)
        rest = out.rest(15)
        assert not th.is_alive(), 'the verdict request did not end within 10 s'
        assert res['r'][0] == 200
        assert rest.index('written') < rest.index('stopped: the OCR review page is closed.') < rest.index('ended')
        assert (
            core.load(os.path.join(R, '_intake', 'intake.json'))['review']['ocr_text_approved']['reason'] == 'garbled'
        )
    finally:
        if p.poll() is None:
            p.kill()


# #147: since #117 the server's warm_up() also calls O.section as it starts. Only a request's own call (made in a
# ThreadingHTTPServer handler thread, named after process_request_thread) is slowed and says "checking", so the test's
# Ctrl+C always comes after its request is inside the server. The POST checks twice (before and after the 2 s write):
# about 6 s in all.
SLOW_CHECK = SLOW_WRITE.replace(
    'real = O.write',
    'import threading\nreal_section = O.section\ndef slow_section(*a, **k):\n'
    '    if "(process_request_thread)" in threading.current_thread().name:\n'
    '        print("checking", flush=True); time.sleep(2)\n'
    '    return real_section(*a, **k)\nO.section = slow_section\nreal = O.write',
)


def test_ctrl_c_before_a_verdict_reaches_its_lock_waits_too(tmp_path):
    """Review 07 L2: a Ctrl+C that comes while the request is still being checked (before the write lock) waits for it too."""
    R = run_folder(tmp_path)
    img = tmp_path / 'img'
    img.mkdir()
    p = subprocess.Popen([sys.executable, '-c', SLOW_CHECK, HERE, R, str(img)], stdout=subprocess.PIPE, text=True)
    try:
        out = Output(p)
        port = port_in(out.wait_for('review page:'))
        res = {}
        th = threading.Thread(
            target=lambda: res.update(
                r=call(
                    port, '/ocr-verdict', {'verdict': 'not approved', 'reviewer': 'Kim', 'reason': 'garbled', **seen(R)}
                )
            )
        )
        th.start()
        out.wait_for('checking')
        p.send_signal(signal.SIGINT)  # Ctrl+C before the handler has taken the write lock
        th.join(15)
        rest = out.rest(20)
        assert not th.is_alive(), 'the verdict request did not end within 15 s'
        assert res['r'][0] == 200
        assert rest.index('written') < rest.index('stopped: the OCR review page is closed.') < rest.index('ended')
        assert (
            core.load(os.path.join(R, '_intake', 'intake.json'))['review']['ocr_text_approved']['reason'] == 'garbled'
        )
    finally:
        if p.poll() is None:
            p.kill()


# #147: the main thread is held for up to 30 s (Ctrl+C ends it) just after the server's thread starts, so it is still starting
# when the request is written and the test's Ctrl+C comes: the gap a busy CI runner once hit (server.py once started its threads
# before the try that handles Ctrl+C, and the page ended with a traceback, cutting off the request).
SLOW_START = SLOW_WRITE.replace(
    'real = O.write',
    """import threading
real_start = threading.Thread.start
def held_start(self):
    real_start(self)
    if getattr(self, '_target', None) and self._target.__name__ in ('serve_loop', 'serve_forever'): time.sleep(30)
threading.Thread.start = held_start
real = O.write""",
)


def test_ctrl_c_as_the_page_starts_closes_it_and_waits_for_a_verdict(tmp_path):
    R = run_folder(tmp_path)
    img = tmp_path / 'img'
    img.mkdir()
    p = subprocess.Popen(
        [sys.executable, '-c', SLOW_START, HERE, R, str(img)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    try:
        out = Output(p)
        port = port_in(out.wait_for('review page:'))
        res = {}
        th = threading.Thread(
            target=lambda: res.update(
                r=call(
                    port, '/ocr-verdict', {'verdict': 'not approved', 'reviewer': 'Kim', 'reason': 'garbled', **seen(R)}
                )
            )
        )
        th.start()
        out.wait_for('writing', timeout=25)  # the main thread is still starting
        p.send_signal(signal.SIGINT)
        th.join(10)
        rest = out.rest(15)
        err = p.stderr.read()
        assert not th.is_alive(), 'the verdict request did not end within 10 s'
        assert 'Traceback' not in err, err
        assert res['r'][0] == 200
        assert rest.index('written') < rest.index('stopped: the OCR review page is closed.') < rest.index('ended')
    finally:
        if p.poll() is None:
            p.kill()


def test_finish_ocr_review_records_closes_and_leaves_no_reviews_folder(tmp_path):
    """review_ocr.py --serve on a finished run never pinned: Finish OCR review (close: true) records the verdict, dated the
    day it is recorded, the page closes, and no empty reviews/ stays (review 07 L3). --date with --serve is refused
    (review 10 L4): a page verdict always takes the day it is recorded."""
    import datetime

    R = run_folder(tmp_path)
    core.save(os.path.join(R, 'record.json'), {'document': {'file': 'book.pdf', 'pages': 3}, 'intake': {}})
    r = subprocess.run(
        [sys.executable, 'review_ocr.py', R, '--serve', '--no-browser', '--date', '2020-01-01'],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 1 and 'leave out --date' in r.stderr and not os.path.exists(os.path.join(R, 'reviews'))
    p = subprocess.Popen(
        [sys.executable, 'review_ocr.py', R, '--serve', '--no-browser', '--port', '0'],
        cwd=HERE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        port = printed_port(p)
        assert os.path.exists(os.path.join(R, 'reviews', '.lock'))  # held while the page is open
        st, b = call(
            port,
            '/ocr-verdict',
            {'verdict': 'not approved', 'reviewer': 'Kim', 'reason': 'garbled', 'close': True, **seen(R)},
        )
        got = json.loads(b)
        assert st == 200 and got['closed'] is True and got['recorded']['date'] == datetime.date.today().isoformat()
        out = p.communicate(timeout=20)[0]
        assert p.returncode == 0 and 'closed: the OCR review page is closed' in out
        assert not os.path.exists(os.path.join(R, 'reviews'))
        assert (
            core.load(os.path.join(R, 'record.json'))['intake']['review']['ocr_text_approved']['verdict']
            == 'not approved'
        )
    finally:
        if p.poll() is None:
            p.kill()


# ------------------------------------------------------------------ #71: accent marks the existing OCR text lacks
def layer_intake(ocr_marks, layer_marks, flagged=True):
    """A made-up intake whose OCR-layer test read ocr_marks accented letters on 3 sample pages (2 lacking them) and found
    layer_marks in the layer; flagged=False: intake did not flag it (no diacritics record)."""
    rows = [
        {
            'page': 4,
            'verdict': 'usable',
            'cer': 0.02,
            'marked_vowels_ocr': ocr_marks // 2,
            'marked_vowels_layer': layer_marks,
        },
        {
            'page': 7,
            'verdict': 'usable',
            'cer': 0.03,
            'marked_vowels_ocr': ocr_marks - ocr_marks // 2,
            'marked_vowels_layer': 0,
        },
        {'page': 9, 'verdict': 'usable', 'cer': 0.02, 'marked_vowels_ocr': 0, 'marked_vowels_layer': 0},
        {'page': 2, 'verdict': 'not scored', 'reason': 'only 90 characters in the OCR layer'},
    ]
    ol = {'verdict': 'usable', 'median_cer': 0.02, 'scored': 3, 'sample': 4, 'pages': rows}
    if flagged:
        ol['diacritics'] = {'marked_vowels_ocr': ocr_marks, 'marked_vowels_layer': layer_marks, 'pages': [4, 7]}
    return {
        'original': {'file': 'book.pdf', 'pages': 10},
        'settings': {},
        'ocr_layer_test': ol,
        'review': {'ocr_text_approved': None},
    }


def test_the_estimate_of_missing_marks_with_none_in_the_layer():
    m = G.marks_missing(layer_intake(222, 0))
    assert m == {'per_100': 100, 'ocr': 222, 'layer': 0, 'sample': 3, 'of': 4, 'pages': [4, 7]}
    assert G.marks_sentence(m) == (
        'All 222 accented letters a fresh OCR reading found on 3 of the 4 sample pages are missing from the OCR text '
        '(PDF 4, PDF 7): the spoken text drops their tone marks and accents there, and most likely on the '
        'other pages. Correct the text before approving it (the AI can be asked to read these pages whole; '
        'see the OCR documentation).'
    )  # review 25 I
    assert O.marks_words(m).startswith(
        'On 3 of the 4 sample pages checked during intake, a new OCR scan found 222 letters with accent '
        "marks (ex. ā, ǐ), and the book's existing OCR text has none of them."
    )
    assert [G.marks_sample(dict(m, sample=n, of=of)) for n, of in ((3, 3), (1, 1), (3, None))] == [
        'the 3 sample pages',
        'the one sample page',
        'the 3 sample pages',
    ]


def test_the_estimate_of_missing_marks_with_some_in_the_layer():
    m = G.marks_missing(layer_intake(60, 9))
    assert m['per_100'] == 85 and (m['ocr'], m['layer']) == (60, 9)
    assert G.marks_sentence(m).startswith(
        'About 85 of every 100 accented letters a fresh OCR reading found on 3 of the 4 sample pages are '
        'missing from the OCR text (60 found, 9 in the text; PDF 4, PDF 7): '
    )
    assert (
        "about 85 of every 100 letters with accent marks (ex. ā, ǐ) that a new OCR scan found are missing from the book's existing OCR text (60 found, 9 in the text)"
        in O.marks_words(m)
    )


def test_no_estimate_unless_intake_flagged_the_marks():
    assert G.marks_missing(layer_intake(60, 30, flagged=False)) is None
    assert G.marks_missing({'ocr': {'pages_with_ocr_text': [1]}}) is None  # OCR intake added: no layer test
    assert (
        G.marks_missing({'ocr_layer_test': {'diacritics': {'marked_vowels_ocr': 0, 'marked_vowels_layer': 0}}}) is None
    )


def test_the_ocr_section_names_the_pages_that_lack_marks_plainly(tmp_path):
    """The page's sentence follows the section's plain-words rule, and its links are pages the section lists."""
    R = run_folder(tmp_path, it=layer_intake(222, 0), pdf=False)
    s = O.section(R)
    assert s['marks']['pages'] == [4, 7] and set(s['marks']['pages']) <= {p['page'] for p in s['pages']}
    assert s['marks']['text'].endswith(
        'Correct the text before approving it; until then, record Not Approved or Sent to a Language Reader. Pages with missing accent marks:'
    )
    for word in (
        'OCR_LANG',
        'PAGE_READS',
        'tokens',
        'layer',
        'for example',
        'Tesseract',
        '.json',
        'diacritic',
        'vowel',
    ):
        assert word not in s['marks']['text'], word
    assert (
        O.section(run_folder(tmp_path / 'b', it=layer_intake(60, 30, flagged=False), pdf=False)) is None
    )  # a usable layer: no section


def test_a_page_card_names_the_new_scan_and_the_existing_text(tmp_path):
    """#224: one name for each of the two texts in every line of a card; nothing about which tool read them (docs/review-ocr.md says it)."""
    it = layer_intake(222, 5)
    rows = it['ocr_layer_test']['pages']
    rows[0].update(verdict='doubtful', cer=0.12, confident_words_missing=0.04, layer_read_with='pdfium')
    rows[3]['marks'] = True
    f = {p['page']: p['findings'] for p in O.section(run_folder(tmp_path, it=it, pdf=False))['pages']}
    assert f[4] == [
        "the book's existing OCR text looks doubtful (12% of its characters differ from a new OCR scan)",
        "111 letters with accent marks (ex. ā, ō) in a new OCR scan, 5 in the book's existing OCR text",
        "4% of the words confidently recognized by a new OCR scan are missing from the book's existing OCR text",
    ]
    assert f[2] == [
        "the book's existing OCR text could not be checked on this page: a new OCR scan missed the accent marks that the book's existing "
        'OCR text has, so the two cannot be compared fairly'
    ]
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as fh:
        page = fh.read().lower()
    assert (
        'own ocr text' not in page and page.count('existing ocr text') >= 2
    )  # the card's heading and the line under "Show Another Page"


def test_the_pages_whose_marks_were_not_compared_are_named_with_the_reason(tmp_path):
    """#224: only pages without a count of marks, each with the reason intake saved; a compared page is never named, whatever it lacks."""
    it = layer_intake(222, 0)
    rows = it['ocr_layer_test']['pages']
    assert (
        O.section(run_folder(tmp_path, it=it, pdf=False))['marks']['not_compared']
        == 'Accent marks were not compared on PDF 2 (too little text).'
    )
    far = {'script': 'latin', 'verdict': 'unusable', 'cer': 0.4}
    rows += [
        dict(far, page=26),
        dict(far, page=44),
        {'page': 50, 'script': 'kana', 'verdict': 'usable', 'cer': 0.01},
        {'page': 51, 'verdict': 'not scored', 'reason': 'math on the page (31 math symbols or Greek letters)'},
        {'page': 52, 'verdict': 'not scored', 'reason': 'Tesseract model script/Latin is not installed'},
    ]
    assert O.marks_not_compared(it['ocr_layer_test']) == (
        'Accent marks were not compared on PDF 2 (too little text), PDF 26 and 44 (the existing OCR text differs too much from the new OCR scan), '
        'PDF 50 (text in Chinese, Japanese or Korean), PDF 51 (math on the page) and PDF 52 (the OCR language needed is not installed on this computer).'
    )
    assert O.marks_not_compared({'pages': [r for r in rows if 'marked_vowels_ocr' in r]}) is None  # every page compared
    assert (
        O.marks_not_compared({'pages': [{'page': 3, 'verdict': 'unusable'}]}) is None
        and O.marks_not_compared({}) is None
    )  # an older run: no reason saved


def test_the_page_draws_the_sentence_and_an_empty_verdict_as_named(tmp_path):
    """#224: the verdicts' names in semi-bold, the pages not compared after the links; with no verdict, "Not Reviewed" as after every label."""
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as fh:
        page = fh.read()
    a = page.index('function verdictText(v) {')
    text = page[a : page.index('\n}\n', a) + 3]
    a = page.index("(OCR.marks ? '<p class")
    para = page[a : page.index(' +\n    checkList(', a)]
    m = O.section(run_folder(tmp_path, it=layer_intake(222, 0), pdf=False))['marks']
    code = (
        'let OCR = {marks: '
        + json.dumps(m)
        + '}; const esc = s => String(s);\n'
        + text
        + 'const out = [verdictText(null), '
        + para
        + '];\nOCR.marks.not_compared = null; out.push('
        + para
        + ');\n(typeof print === "function" ? print : console.log)(JSON.stringify(out));'
    )
    r = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    none, p, plain = json.loads(r.stdout)
    links = 'Pages with missing accent marks: <a href="#ocr-page-4" class="ocr-jump">PDF 4</a>, <a href="#ocr-page-7" class="ocr-jump">PDF 7</a>.'
    assert (
        none == 'Not Reviewed'
        and 'until then, record <b>Not Approved</b> or <b>Sent to a Language Reader</b>. ' + links in p
    )
    assert p.endswith(links + ' Accent marks were not compared on PDF 2 (too little text).</p>') and plain.endswith(
        links + '</p>'
    )


def test_no_pages_label_when_no_affected_page_is_listed():
    """#71: "Pages with missing accent marks:" only comes before links; with no listed page to link to, the sentence ends at its last full stop."""
    m = G.marks_missing(layer_intake(222, 0))
    assert O.marks_words(m, [4, 7]).endswith('Sent to a Language Reader. Pages with missing accent marks:')
    assert O.marks_words(m, []).endswith('Sent to a Language Reader.')
