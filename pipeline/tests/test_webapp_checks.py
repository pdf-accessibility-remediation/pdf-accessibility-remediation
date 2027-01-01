"""test_webapp_checks.py: the Manual Checks page and its routes (issue #38, stage 2): webapp/manualpage.py, the routes in
webapp/server.py, the strip, review/manual.py's drafts. An app on a temporary runs folder with a synthetic finished run at
batches/d1/sample (a run path of several segments) and a one-page synthetic PDF. No book, no model.

    python -m pytest tests/test_webapp_checks.py -q
"""

import os, re, sys, json, html, time, signal, threading, subprocess, http.client
import pytest
import pikepdf

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from webapp import manualpage as MP, server as W, home as HM  # noqa: E402
from review import core, manual as M, sessions as S  # noqa: E402
from lib import release as REL, runlock, langtag  # noqa: E402
from test_webapp import setup, wait, free_port, unver  # noqa: E402,F401  (fixtures)

RUN = 'batches/d1/sample'
CARD = '<section class="ship" aria-labelledby="ship-h"><h2 id="ship-h">Ready to Ship? No</h2><ul role="list"><li>x</li></ul></section>'
PAC = {
    'by': 'Kim',
    'fields': {'pages_checked': '1'},
    'items': {
        k: {'result': 'pass'}
        for k in ('pac_wcag', 'title_language', 'spot_check', 'colour', 'contrast', 'images_of_text', 'needs_person')
    },
}


def make_run(R, title='The Clan Records', record_sha=False):
    os.makedirs(R, exist_ok=True)
    doc = pikepdf.new()
    doc.add_blank_page(page_size=(300, 300))
    doc.save(os.path.join(R, 'sample_remediated.pdf'), deterministic_id=True)
    rec = {
        'document': {'file': 'sample.pdf', 'output': 'sample_remediated.pdf', 'pages': 1},
        'verify': {'doc': {'title': title, 'lang': 'en-US'}, 'tree': {'types': {'Table': 2}}},
    }
    if record_sha:
        rec['document']['output_sha256'] = REL.sha_file(os.path.join(R, 'sample_remediated.pdf'))
    core.save(os.path.join(R, 'record.json'), rec)
    open(os.path.join(R, 'review.md'), 'w').write('# Remediation Review: sample.pdf\n')
    open(os.path.join(R, 'review.html'), 'w').write(
        f'<!doctype html><html><head><title>r</title></head><body><header><h1>Review</h1></header>{CARD}<p>rest</p></body></html>'
    )
    return R


@pytest.fixture
def mapp(setup):
    t = setup
    R = make_run(str(t / 'runs' / 'batches' / 'd1' / 'sample'))
    open(t / 'runs' / 'batches' / 'd1' / 'summary.html', 'w').write('<p>batch</p>')
    port = json.loads((t / 'app.json').read_text())['port']
    env = {k: v for k, v in os.environ.items() if k != 'VERAPDF'}
    p = subprocess.Popen(
        [sys.executable, 'app.py', '--config', str(t / 'app.json'), '--no-browser'],
        cwd=HERE,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    ok = wait(lambda: p.poll() is not None or req(port, 'GET', '/api/ping')[0] == 200, 60)
    if p.poll() is not None or not ok:
        pytest.fail(p.stdout.read())
    yield {'port': port, 'R': R, 't': t}
    p.send_signal(signal.SIGINT)
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()


def req(port, method, path, body=None, raw=None, length=None, ctype='application/json'):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=15)
    try:
        data = (
            raw
            if raw is not None
            else (json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None)
        )
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        c.putheader('Host', f'127.0.0.1:{port}')
        if data is not None or length is not None:
            c.putheader('Content-Type', ctype)
            c.putheader('Content-Length', str(len(data or b'')) if length is None else length)
        c.endheaders(data)
        r = c.getresponse()
        return r.status, r.read(), dict(r.getheaders())
    except OSError:
        return None, b'', {}
    finally:
        c.close()


def js(port, method, path, body=None):
    st, b, _ = req(port, method, path, body)
    return st, json.loads(b or b'{}')


def seen(port, sec='pac'):
    """What an evaluation page opened now would send back with a save or a record of this part."""
    s = js(port, 'GET', f'/api/run/{RUN}/checks')[1]
    return {'section': sec, 'base_revision': s['sections'][sec]['base_revision']}, s['sha']


def visible(page):
    """The page's text as a person sees it: no tags, no JSON data block."""
    page = re.sub(
        r'<script\b[^>]*>.*?</script[^>]*>', '', page, flags=re.S | re.I
    )  # any case, any end tag (CodeQL, 35)
    return re.sub(r'<[^>]+>', ' ', page)


# ------------------------------------------------------------------ serving
def test_the_page_is_served_with_the_csp_and_names_only_the_source_pdf(mapp):
    st, b, h = req(mapp['port'], 'GET', f'/run/{RUN}/checks')
    page = unver(b)
    import base64, hashlib  # no inline script but the app's own call (15)

    assert (
        st == 200
        and h['Content-Security-Policy']
        == "frame-ancestors 'none'; script-src 'self' 'sha256-"
        + base64.b64encode(hashlib.sha256(b'Pdfrem.checks()').digest()).decode()
        + "'"
    )
    assert (
        '<script src="/app/manual.js"></script>' in page.split('</head>')[0]
        and '<script type="application/json" id="mc-data">' in page
    )
    assert (
        page.index('id="mc-data"')
        < page.index('class="mc-form" data-section=')
        < page.index('</form></section><script>Pdfrem.checks()</script>')
        < page.index('</body>')
    )  # data first, each form then filled
    text = visible(page)
    assert (
        '<dt>PDF Title</dt><dd lang="en-US">The Clan Records</dd></div><div class="hd-f"><dt>Source PDF</dt><dd>sample.pdf</dd>'
        in page
    )
    text = text.replace(
        'sample.pdf', '', 1
    )  # the header's facts, as the run page's (Patrick, 2026-12-22); nowhere else
    assert 'The Clan Records' in text and 'Language: English' in text  # the remediated PDF's title (Q2, F8)
    for bad in ('.pdf', 'review.md', 'release/', 'sha256', 'batches/d1', 'sample_remediated'):
        assert bad not in text, bad
    assert (
        page.count('href="#pac"') == 1 and page.count('href="#screen-reader"') == 1
    )  # only the part switcher links to them
    assert 'WCAG 1.4.3' in text  # the WCAG numbers stay (Q1)
    assert (
        W.SKIP + '<header class="top pp-head pp-hd pp-run-hd hdr-bl">' in page
    )  # the run page's header, with no bar or gap above it
    nav = page[page.index('<nav class="pp-appbar" aria-label="App">') :]
    nav = nav[: nav.index('</nav>')]
    assert re.search(
        re.escape(HM.home_btn())
        + r'<a class="pp-btn hd-home hd-run" href="/run/[^"]+/" title="Back to the run page">.*?</a>$',
        nav,
    )  # the house above the run's icon (Patrick, 2026-12-22)
    assert page.count(HM.home_btn()) == 1 and page.count('aria-label="App"') == 1 and 'pp-appbar-gap' not in page
    assert req(mapp['port'], 'GET', '/app/manual.js')[0] == 200


def test_the_name_falls_back_to_the_original_without_pdf(tmp_path):
    R = make_run(str(tmp_path / 'r'), title='')
    assert MP.book(core.load(os.path.join(R, 'record.json')))['title'] == 'sample'


@pytest.mark.parametrize(
    'path,code',
    [(f'/run/{RUN}/release', 404), (f'/run/{RUN}/screen-reader', 404), ('/run/batches/d1/nope/checks', 404)],
)
def test_the_old_reserved_pages_are_gone(mapp, path, code):
    assert req(mapp['port'], 'GET', path)[0] == code


def test_the_strip_follows_the_card_and_never_on_a_previous_result():
    page = W.with_panel(f'<html><head></head><body><header><h1>R</h1></header>{CARD}<p>rest</p></body></html>', RUN)
    assert page.index(CARD) + len(CARD) == page.index('\n<div id="pdfrem-checks"')
    assert 'pdfrem-checks' not in W.with_panel(
        '<html><head></head><body><header></header><p>no card</p></body></html>', RUN
    )  # panel.js: in the panel
    assert 'pdfrem-checks' not in W.with_version(
        f'<html><head></head><body><header></header>{CARD}</body></html>', RUN, '001'
    )


# ------------------------------------------------------------------ state, F1, F10
def test_a_run_with_no_recorded_hash_is_never_called_changed(mapp):
    st, s = js(mapp['port'], 'GET', f'/api/run/{RUN}/checks')
    assert st == 200 and s['disk']['same'] is None and s['refusal'] is None and s['sections']['pac']['current'] is None
    st, s = js(mapp['port'], 'GET', f'/api/run/{RUN}')
    assert s['manual']['disk_same'] is None and s['manual']['refusal'] is None and 'sections' not in s['manual']
    assert s['manual']['disk_missing'] is False  # #203: Bring back stays offered
    page, sha = seen(mapp['port'])
    st, r = js(
        mapp['port'],
        'POST',
        f'/api/run/{RUN}/checks/record',
        {**page, 'data': PAC, 'shown_sha256': sha},
    )
    assert st == 200  # F1: the first Record takes the disk hash
    rec = core.load(os.path.join(mapp['R'], 'record.json'))
    assert (
        rec['document']['output_sha256_from'].startswith('first check')
        and rec['manual_checks']['pac']['state'] == 'completed'
    )
    st, s = js(mapp['port'], 'GET', f'/api/run/{RUN}')
    assert s['manual']['disk_same'] is True
    st, s = js(mapp['port'], 'GET', f'/api/run/{RUN}/checks')
    assert s['sections']['pac']['current']['state'] == 'completed'


def test_the_evaluation_page_with_a_trailing_slash_redirects_and_record_lands_on_the_page(mapp):
    """…/checks/ is sent to …/checks (34 F1), so manual.js's relative "checks?recorded=…" after Record stays on the page."""
    import urllib.parse

    port = mapp['port']
    st, _, h = req(port, 'GET', f'/run/{RUN}/checks/')
    assert st == 302 and h['Location'] == f'/run/{RUN}/checks'
    st, _, h = req(port, 'GET', f'/run/{RUN}/checks/?recorded=pac')
    assert st == 302 and h['Location'] == f'/run/{RUN}/checks?recorded=pac'  # the query kept
    st, s = js(port, 'GET', f'/api/run/{RUN}/checks')
    st, r = js(
        port, 'POST', f'/api/run/{RUN}/checks/record', {**seen(port)[0], 'data': PAC, 'shown_sha256': s.get('sha')}
    )
    assert st == 200
    src = open(os.path.join(os.path.dirname(MP.__file__), 'manual.js'), encoding='utf-8').read()
    assert "location.replace('checks?recorded=' + encodeURIComponent(key) + '#mc-msg')" in src
    to = urllib.parse.urljoin(f'/run/{RUN}/checks', 'checks?recorded=pac')  # where the browser lands after the redirect
    st, b, _ = req(port, 'GET', to)
    assert to == f'/run/{RUN}/checks?recorded=pac' and st == 200 and 'id="mc-msg"' in b.decode()


def test_a_changed_pdf_is_said_in_plain_words(tmp_path):
    R = make_run(str(tmp_path / 'r'), record_sha=True)
    with open(os.path.join(R, 'sample_remediated.pdf'), 'ab') as f:
        f.write(b'\n% edited by hand\n')
    s = MP.strip(R, core.load(os.path.join(R, 'record.json')))
    assert s['disk_same'] is False and s['refusal'] == MP.strip_words(MP.CHANGED_BY_HAND)
    assert s['disk_missing'] is False
    os.remove(os.path.join(R, 'sample_remediated.pdf'))
    assert (
        MP.strip(R, core.load(os.path.join(R, 'record.json')))['disk_missing'] is True
    )  # #203: the panel hides Bring back
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert "if (s.manual && (s.manual.disk_missing || s.manual.disk_same === false)) return '';" in js


def test_the_strip_says_the_live_status_when_the_card_is_older(tmp_path):
    R = make_run(str(tmp_path / 'r'), record_sha=True)
    rec = core.load(os.path.join(R, 'record.json'))
    rec['glance'] = {'schema': 'glance/0.4', 'ship': [], 'status': {'text': 'Ready', 'newer': None}}
    s = MP.strip(R, rec)
    assert s['card_status'] == 'Ready' and s['status'] == 'Not Ready'  # F10: the strip carries both


# ------------------------------------------------------------------ drafts, F2, F3
def test_a_pass_the_automated_check_could_not_confirm_is_the_persons_own(mapp, monkeypatch):
    """Blind QA #8, Option A: recorded without a note, marked with what the automated check said; what the browser claims is dropped."""
    port, R = mapp['port'], mapp['R']
    rp = os.path.join(R, 'record.json')
    rec = core.load(rp)
    rec['verify']['language'] = {'mismatches': 2}
    core.save(rp, rec)  # the language check asks for a person
    _, s = js(port, 'GET', f'/api/run/{RUN}/checks')
    ev = {i['key']: i['evidence'] for i in s['sections']['screen_reader']['items']}
    own = {k for k, v in ev.items() if v == 'Requires a Person'}
    assert 'languages' in own and len(own) < len(ev), ev
    data = {
        'by': 'Kim',
        'fields': {'screen_reader': 'NVDA 2026.1'},
        'items': {k: {'result': 'pass', 'evidence_at_save': 'Requires a Person'} for k in ev},
    }
    st, r = js(
        port,
        'POST',
        f'/api/run/{RUN}/checks/record',
        {**seen(port, 'screen_reader')[0], 'data': data, 'shown_sha256': s.get('sha')},
    )
    assert st == 200, r
    items = core.load(os.path.join(R, 'release', 'checks.json'))['screen_reader'][-1]['items']
    assert {k for k, v in items.items() if v.get('evidence_at_save')} == own and all(
        v['result'] == 'pass' for v in items.values()
    )
    page = req(port, 'GET', f'/run/{RUN}/checks')[1].decode()
    assert page.count('class="mc-hint mc-own"') >= len(own)
    table = MP._result_table(
        'screen_reader', core.load(os.path.join(R, 'release', 'checks.json'))['screen_reader'][-1]
    )  # "Previous Results" on the page
    assert table.count(REL.OWN_CHECK_SAVED.replace("'", '&#x27;')) == len(own)
    assert REL.OWN_CHECK == 'The automated check could not confirm this. Your "Pass" is recorded as your own check.'
    md = open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    assert md.count("Pass (the person's own check: the automated check could not confirm this)") == len(own)
    d = MP.with_evidence(R, 'screen_reader', {'items': {k: {'result': 'fail'} for k in own}})
    assert not any('evidence_at_save' in v for v in d['items'].values())
    monkeypatch.setattr(
        MP, 'evidence_of', lambda *a: 1 / 0
    )  # review 10a L5: what the check said can't be read: no Pass is saved as confirmed
    d = MP.with_evidence(R, 'screen_reader', {'items': {'a': {'result': 'pass'}, 'b': {'result': 'fail'}}})['items']
    assert d['a']['evidence_at_save'] == REL.UNCONFIRMED and 'evidence_at_save' not in d['b']
    old = REL.validate('screen_reader', {**data, 'items': {k: {'result': 'pass'} for k in ev}})
    assert not any('evidence_at_save' in v for v in old['items'].values())  # as before


def test_drafts_newer_wins_and_a_late_one_after_record_is_refused(mapp):
    port, path = mapp['port'], f'/api/run/{RUN}/checks/draft'
    st, s = js(port, 'GET', f'/api/run/{RUN}/checks')
    page, sha = seen(port)
    half = {'by': 'Kim', 'items': {'contrast': {'result': 'fail', 'note': 'p. 3'}}}
    assert (
        js(
            port,
            'POST',
            path,
            {**page, 'data': half, 'saved_at': '2026-11-01T10:00:02.000Z', 'for_sha256': sha},
        )[0]
        == 200
    )
    page, _ = seen(port)
    st, r = js(
        port,
        'POST',
        path,
        {**page, 'data': {'by': 'Old'}, 'saved_at': '2026-11-01T10:00:01.000Z', 'for_sha256': sha},
    )
    assert st == 409 and r['error'] == M.STALE  # two tabs: the newer one stays
    st, s = js(port, 'GET', f'/api/run/{RUN}/checks')
    assert s['sections']['pac']['draft']['data']['items']['contrast'] == {'result': 'fail', 'note': 'p. 3'}
    st, r = js(
        port,
        'POST',
        path,
        {
            **page,
            'data': {'fields': {'pages_checked': 'K' * 1000}},
            'saved_at': '2026-11-01T10:00:03.000Z',
            'for_sha256': sha,
        },
    )
    assert st == 400 and r['errors'][0]['field'] == 'fields.pages_checked'  # a draft is limited as a check is
    assert 'Kim' not in open(M.drafts_path(mapp['R']), encoding='utf-8').read()  # and never keeps a name
    st, r = js(
        port,
        'POST',
        f'/api/run/{RUN}/checks/record',
        {**page, 'data': PAC, 'shown_sha256': sha, 'draft_saved_at': '2026-11-01T10:00:04.000Z'},
    )
    assert st == 200
    st, r = js(port, 'POST', path, {**page, 'data': half, 'saved_at': '2026-11-01T10:00:03.500Z', 'for_sha256': sha})
    assert st == 409  # F2: handled late, posted before Record
    st, s = js(port, 'GET', f'/api/run/{RUN}/checks')
    assert s['sections']['pac']['draft'] is None and s['sections']['pac']['current']['by'] == 'Kim'


def test_a_draft_sent_again_after_a_lost_answer_is_saved(mapp):
    """Review 33: the save worked but its answer was lost, so the page sends the same draft again. Only that is "saved":
    other answers with the same time, and anything after a Record, are refused, and the page is told not to try again."""
    port, path = mapp['port'], f'/api/run/{RUN}/checks/draft'
    page, sha = seen(port)
    d = {
        **page,
        'data': {'by': 'Kim', 'items': {'contrast': {'result': 'fail', 'note': 'p. 3'}}},
        'saved_at': '2026-11-01T10:00:02.000Z',
        'for_sha256': sha,
    }
    st, first = js(port, 'POST', path, d)
    now = seen(port)[0]['base_revision']
    assert st == 200 and first == {'saved_at': d['saved_at'], 'base_revision': now} and now != page['base_revision']
    kept = open(M.drafts_path(mapp['R']), encoding='utf-8').read()
    assert js(port, 'POST', path, d) == (200, first)
    stale = (409, {'error': M.STALE, 'stale': True})
    assert js(port, 'POST', path, {**d, 'data': {'items': {'contrast': {'result': 'pass'}}}}) == stale
    assert js(port, 'POST', path, {**d, 'for_sha256': 'f' * 64}) == (409, {'error': M.CHANGED, 'stale': True})
    # from what the page shows now, too: the same time is never two different answers
    other = {**d, 'base_revision': now, 'data': {'items': {'contrast': {'result': 'pass'}}}}
    assert js(port, 'POST', path, other) == stale
    assert open(M.drafts_path(mapp['R']), encoding='utf-8').read() == kept
    assert (
        js(
            port,
            'POST',
            f'/api/run/{RUN}/checks/record',
            {**d, 'shown_sha256': sha, 'draft_saved_at': d['saved_at'], 'data': PAC},
        )
        == stale
    )  # nor recorded as the answers saved then
    assert not os.path.exists(os.path.join(mapp['R'], 'release', 'checks.json'))
    st, r = js(
        port,
        'POST',
        f'/api/run/{RUN}/checks/record',
        {
            **page,
            'base_revision': now,
            'data': PAC,
            'shown_sha256': sha,
            'draft_saved_at': '2026-11-01T10:00:02.001Z',
        },
    )
    assert st == 200, r
    assert js(port, 'POST', path, d) == stale


def test_a_busy_lock_is_not_a_stale_draft(tmp_path):
    R = make_run(str(tmp_path / 'r'))
    got = []

    def save():
        try:
            M.save_draft(R, 'pac', {}, '2026-11-01T10:00:00Z', None, wait=0)
        except S.Refused as e:
            got.append(type(e))

    with runlock.record_lock(R, 1):
        t = threading.Thread(target=save)
        t.start()
        t.join(30)
    assert got == [S.Refused]  # not M.Stale: the page tries this one again


def test_a_draft_from_an_earlier_version_is_offered_as_notes_only(tmp_path):
    R = make_run(str(tmp_path / 'r'), record_sha=True)
    M.save_draft(
        R,
        'pac',
        {'by': 'Kim', 'items': {'contrast': {'result': 'fail', 'note': 'p. 3'}}},
        '2026-11-01T10:00:00Z',
        'f' * 64,
        wait=1,
    )
    st = MP.state(R, 'r')
    assert (
        st['sections']['pac']['draft'] is None
        and st['sections']['pac']['draft_earlier']['data']['items']['contrast']['note'] == 'p. 3'
    )
    assert 'by' not in st['sections']['pac']['draft_earlier']['data']  # no name carried to the next person


def test_a_failed_draft_clear_keeps_the_check(tmp_path, monkeypatch):
    R = make_run(str(tmp_path / 'r'))

    def boom(*a):
        raise OSError('disk full')

    monkeypatch.setattr(M, '_clear_draft', boom)
    said = []
    c = M.record(R, 'pac', PAC, say=said.append, batch=False)  # F2: the check stands
    assert REL.load(R)['checks']['pac'][0]['id'] == c['id']
    assert any('draft was not cleared' in x for x in said)  # and says so ...
    src = open(
        os.path.join(HERE, 'webapp', 'server.py'), encoding='utf-8'
    ).read()  # ... which the app writes to server.log (G3)
    assert 'say=lambda *a: applog(' in src and "with open(os.path.join(J, 'server.log'), 'a'" in src


def test_a_save_refused_after_record_raises_no_alert():
    js_src = open(
        os.path.join(HERE, 'webapp', 'manual.js'), encoding='utf-8'
    ).read()  # G5: no alert while leaving or recording
    said = js_src[js_src.index('function notSaved(why, how) {') : js_src.index('sec.save = async () => {')]
    assert (
        said.index('if (leaving || sec.recording) return;')
        < said.index("status('Not saved: '")
        < said.index("alarm('Not saved: '")
    )
    assert (
        js_src.count("alarm('Not saved") == 1 and js_src.count('notSaved(') == 3
    )  # both kinds of failed save go through it
    assert 'sec.recording = true;' in js_src and 'sec.recording = false;' in js_src


def test_the_session_hash_refusal_shows_before_the_form_is_filled(tmp_path):
    R = make_run(str(tmp_path / 'r'))  # no recorded hash yet (F1)
    rec = S.load(os.path.join(R, 'record.json'))
    rec['review'] = {'session': '001'}
    core.save(os.path.join(R, 'record.json'), rec)
    os.makedirs(os.path.join(R, 'reviews', 'sessions'))
    core.save(
        os.path.join(R, 'reviews', 'sessions', '001.json'),
        {'id': '001', 'status': 'applied', 'version': {'id': '001', 'pdf_sha256': '0' * 64}},
    )
    st = MP.state(R, 'r')
    assert st['refusal'] == M.NOT_LAST_REVIEW  # G6: shown at once, as Record would refuse
    with pytest.raises(S.Refused, match='last review'):
        M.record(R, 'pac', PAC, say=lambda *a: None, batch=False)
    core.save(
        os.path.join(R, 'reviews', 'sessions', '001.json'),
        {
            'id': '001',
            'status': 'applied',
            'version': {'id': '001', 'pdf_sha256': REL.sha_file(os.path.join(R, 'sample_remediated.pdf'))},
        },
    )
    assert MP.state(R, 'r')['refusal'] is None  # the same file: no refusal


def test_a_note_holding_a_script_end_tag_stays_text(tmp_path):
    R = make_run(str(tmp_path / 'r'), record_sha=True)
    evil = '</script><a href="https://example.com">x</a> & <b>'
    M.record(
        R,
        'pac',
        dict(PAC, items=dict(PAC['items'], contrast={'result': 'fail', 'note': evil})),
        say=lambda *a: None,
        batch=False,
    )
    M.record(
        R,
        'pac',
        dict(PAC, items=dict(PAC['items'], contrast={'result': 'pass', 'note': 'fixed'})),
        say=lambda *a: None,
        batch=False,
    )
    page = MP.page(R, 'r')  # the first check is earlier: its notes are in the JSON block
    block = re.search(r'id="mc-data">(.*?)</script>', page, flags=re.S).group(1)
    assert (
        page.count('</script>') == 5
        and page.count('<script>Pdfrem.checks()</script>') == 2
        and '\\u003c/script\\u003e' in block
    )  # the block, the two scripts, a call per form and '&' not in block   # F3: <, > and & escaped
    assert '<a href="https://example.com">' not in page  # the earlier check's table escapes it too
    assert (
        json.loads(block)['sections']['pac']['starts'][0]['items']['contrast']['note'] == evil
    )  # and it round-trips as text


def test_the_page_in_the_words_decided_after_try_rv1(tmp_path):
    """13 §6: the names, the status line with what is unsatisfied, no PAC Version or PDF/UA item, no NVDA example, Pages
    optional, an h3 over the previous results (G2), and the message after a Record (green, no Review again: Patrick, 2026-11-01)."""
    R = make_run(str(tmp_path / 'r'), record_sha=True)
    page = MP.page(R, 'r')
    text = re.sub(r'\s+', ' ', visible(page))
    assert (
        '<h1>Accessibility Evaluation (PAC 2026 &amp; Screen-Reader Test)</h1>' in page
        and '<dt>PDF Title</dt><dd lang="en-US">The Clan Records</dd>' in page
        and '<title>Accessibility Evaluation: The Clan Records</title>' in page
    )
    assert '>Overall Status</h2><p class="mc-status"><strong class="st-bad">Not Ready</strong></p>' in page
    assert 'Unsatisfied Requirements: Work Order Approval, Safety Checks, Accessibility Evaluation' in text
    assert (
        '>PAC 2026</h2>' in page
        and '>Screen-Reader Test</h2>' in page
        and 'Manual Check' not in text
        and 'Sanity' not in text
    )
    assert (
        'PAC Version' not in text
        and 'PDF/UA' not in text
        and 'For example NVDA' not in text
        and 'Pages Checked (optional)' in text
    )
    assert 'Record the PAC 2026 results' in text and 'Record the screen-reader test results' in text
    M.record(
        R,
        'pac',
        dict(PAC, items=dict(PAC['items'], contrast={'result': 'fail', 'note': 'grey on grey'})),
        say=lambda *a: None,
        batch=False,
    )
    M.record(
        R,
        'pac',
        dict(PAC, items=dict(PAC['items'], contrast={'result': 'pass', 'note': 'darkened'})),
        say=lambda *a: None,
        batch=False,
    )
    page = html.unescape(MP.page(R, 'r', recorded='pac'))
    assert (
        'PAC 2026 results recorded for this version. "Accessibility Evaluation" is satisfied once the Screen-Reader Test is recorded '
        'for this version too.'
    ) in page and 'id="mc-review"' not in page
    assert (
        '<h3>Previous Results (1)</h3><details class="mc-earlier"><summary>Show the 1 Previous Result</summary><h4>'
        in page
    )
    assert 'Current Results: Kim, ' in page and '<h3>Record New Results</h3>' in page
    sr = {
        'by': 'Lee',
        'fields': {'screen_reader': 'NVDA'},
        'items': {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']},
    }
    sr['items']['tables'] = {'result': 'na', 'note': 'checked'}
    sr['items']['links'] = {'result': 'fail', 'note': 'bare URL'}
    M.record(R, 'screen_reader', sr, say=lambda *a: None, batch=False)
    page = html.unescape(MP.page(R, 'r', recorded='screen_reader'))
    assert (
        'Screen-Reader Test results recorded for this version. "Accessibility Evaluation" is now satisfied. 1 issue noted: it is kept '
        'in the report for future reference and additional review.'
    ) in page
    assert 'id="mc-review"' not in page and 'Review again' not in page  # it stays on the run page
    assert '<div id="mc-msg" class="pp-msg pp-okmsg mc-recorded" tabindex="-1">' in page
    css = open(os.path.join(HERE, 'webapp', 'evaluation.css'), encoding='utf-8').read()
    assert '.mc .pp-msg.mc-recorded { border: 0; border-left: 4px solid var(--ok); background: none; }' in css
    mj = open(os.path.join(HERE, 'webapp', 'manual.js'), encoding='utf-8').read()
    assert 'mc-review' not in mj and 'Review again' not in mj
    js_src = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert (
        'Accessibility Evaluation <span class="q">(PAC 2026 &amp; Screen-Reader Test)</span>' in js_src
        and "' + evalLabel(m) + '</a>" in js_src
    )
    assert "const hx = inPanel ? 'h3' : 'h2';" in js_src  # the panel fallback: an h3 (G2)
    # G1: the panel's nowrap last column does not reach Notes
    assert (
        '.mc td.mc-note { max-width: 120ch; overflow-wrap: anywhere; white-space: normal; }' in css
        and '.mc-tw { overflow-x: auto; }' not in css
    )
    s = MP.strip(R, S.load(os.path.join(R, 'record.json')))
    assert 'sections' not in s  # the strip has no line per part (Patrick, 2026-11-01)


# ------------------------------------------------------------------ Record and its refusals
def test_record_errors_come_back_per_field_and_nothing_is_written(mapp):
    page, sha = seen(mapp['port'])
    st, r = js(
        mapp['port'],
        'POST',
        f'/api/run/{RUN}/checks/record',
        {**page, 'shown_sha256': sha, 'data': {'by': '', 'items': {}}},
    )
    assert st == 400 and {'by', 'items.pac_wcag.result'} <= {e['field'] for e in r['errors']}
    assert not os.path.exists(os.path.join(mapp['R'], 'release', 'checks.json'))


def test_record_refusals_in_their_own_words(mapp):
    port, R = mapp['port'], mapp['R']
    st, r = js(port, 'POST', f'/api/run/{RUN}/checks/record', {**seen(port)[0], 'data': PAC, 'shown_sha256': '0' * 64})
    assert st == 409 and r == {'error': M.CHANGED, 'stale': True}
    os.makedirs(os.path.join(R, 'reviews', 'work'))
    st, r = js(port, 'POST', f'/api/run/{RUN}/checks/record', {'section': 'pac', 'data': PAC})
    assert st == 409 and r['error'] == M.MAKING
    os.rmdir(os.path.join(R, 'reviews', 'work'))
    held, go = threading.Event(), threading.Event()

    def hold():
        with runlock.record_lock(R):
            held.set()
            out['let go'] = go.wait(60)

    out = {}
    t = threading.Thread(target=hold)
    t.start()
    assert held.wait(30)
    t0 = time.monotonic()
    st, r = js(port, 'POST', f'/api/run/{RUN}/checks/record', {'section': 'pac', 'data': PAC})
    waited = time.monotonic() - t0
    go.set()
    t.join(30)
    assert (
        st == 409 and r['error'] == runlock.BUSY and waited > 4 and out == {'let go': True}
    )  # a request waits about 5 s, and answers while the run is still busy


# ------------------------------------------------------------------ requests: F5, F6
def test_the_length_is_checked_before_reading(mapp):
    port, path = mapp['port'], f'/api/run/{RUN}/checks/draft'
    assert req(port, 'POST', path, raw=b'{}', length='-1')[0] == 411
    assert req(port, 'POST', path, raw=b'{}', length='abc')[0] == 411
    assert req(port, 'POST', path, raw=b'{}', length='70000')[0] == 413
    assert req(port, 'POST', f'/api/run/{RUN}/discard', raw=b'{}')[0] in (202, 409)  # the existing routes still answer


def test_a_full_section_in_four_byte_characters_fits(mapp):
    port = mapp['port']
    c = '\U0001d11e'  # 4 bytes in UTF-8
    st, s = js(port, 'GET', f'/api/run/{RUN}/checks')
    data = {
        'by': c * 80,
        'fields': {'screen_reader': c * 80, 'pdf_reader': c * 80, 'pages_checked': '1'},
        'notes': c * 4000,
        'items': {x['key']: {'result': 'pass', 'note': c * 1000} for x in REL.CHECKLIST['screen_reader']},
    }
    raw = json.dumps(
        {
            **seen(port, 'screen_reader')[0],
            'data': data,
            'saved_at': '2026-11-01T10:00:00Z',
            'for_sha256': s['sha'],
        },
        ensure_ascii=False,
    ).encode()
    assert 50000 < len(raw) <= W.MAX_BODY
    st, b, _ = req(port, 'POST', f'/api/run/{RUN}/checks/draft', raw=raw)
    assert st == 200, b


# ------------------------------------------------------------------ F4, language names
def test_the_code_is_read_once_when_the_module_loads(monkeypatch):
    before = M.code()
    monkeypatch.setattr(M.subprocess, 'run', lambda *a, **k: (_ for _ in ()).throw(AssertionError('git read again')))
    assert M.code() == before == M.CODE


def test_language_names():
    assert (
        langtag.name('en-US') == 'English'
        and langtag.name('zh-Hant-TW') == 'Chinese (Traditional)'
        and langtag.name('haw') == 'Hawaiian'
    )
    assert langtag.name('xx') is None and langtag.name(None) is None and langtag.name('english') is None
    assert MP.lang_words({'lang': None, 'lang_name': None}) == 'not set'
    assert MP.lang_words({'lang': 'xx', 'lang_name': None}) == "a language the app can't name; it is in the report"


# ------------------------------------------------------------------ two batch-page rebuilds at once (the app's thread after each Record)
def test_two_summary_rebuilds_at_once_leave_a_whole_page(tmp_path):
    import report_html as H

    B = tmp_path / 'b'
    for n in ('one', 'two'):
        make_run(str(B / n))
    errs = []

    def run():
        try:
            H.summary_html(str(B))
        except Exception as e:
            errs.append(e)

    ts = [threading.Thread(target=run) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    page = (B / 'summary.html').read_text()
    assert not errs and page.rstrip().endswith('</html>') and page.count('<!doctype html>') == 1
    assert not [n for n in os.listdir(B) if n.endswith('.tmp')]


def test_the_hints_when_the_pipeline_found_nothing(tmp_path):
    """Patrick, 2026-11-01: an item with nothing found says what was not found and that it may be marked Not Applicable."""
    R = make_run(str(tmp_path / 'r'), record_sha=True)  # a synthetic book: no figures, tables, OCR, formulas
    p = os.path.join(R, 'record.json')
    rec = S.load(p)
    core.save(p, dict(rec, workorder={'deferrals': []}))  # with no list of what the AI deferred, nothing is "none"
    page = html.unescape(MP.page(R, 'r'))
    for kind, words in (
        ('ocr_pages', 'No page of this book has OCR text'),
        ('tables', 'No tables were found in this book'),
        ('links', 'No links were found in this book'),
        ('figures', 'No figures were found in this book'),
        ('lists', 'No lists were found in this book'),
    ):
        assert MP.none_found(kind) == f'{words}, so this check may be marked "Not Applicable."', kind
    assert (
        MP.none_found('formulas')
        == (
            'No formulas were detected in this book, but some may have been missed. If the book has none, this check '
            'may be marked "Not Applicable."'
        )
        and MP.none_found('formulas') in page
    )  # #227 (181c)
    assert 'so this check may be marked "Not Applicable."' in page and 'usually Not Applicable' not in page
    used = {x['found'] for s in REL.CHECKLIST.values() for x in s if x.get('found')}
    assert used <= set(MP.NONE_FOUND), used - set(MP.NONE_FOUND)  # every item with such a hint has its words


def test_a_pdf_that_was_never_scanned_says_so(tmp_path):
    """Blind QA #15: a PDF that came tagged counts no OCR pages, so the form said "was not recorded" beside a report that says Not Applicable."""
    R = make_run(str(tmp_path / 'r'), record_sha=True)
    p = os.path.join(R, 'record.json')
    rec = S.load(p)
    core.save(p, dict(rec, intake={'status': 'skipped', 'summary': 'none (already tagged)'}))
    hint = lambda: next(x for x in MP.state(R, 'r')['sections']['screen_reader']['items'] if x['key'] == 'ocr_pages')

    def digest(**tq):
        os.makedirs(os.path.join(R, '_audit'), exist_ok=True)
        core.save(
            os.path.join(R, '_audit', 'digest.json'),
            {'text_quality': {'producer_says_ocr': False, 'pages_with_full_page_image': 0, **tq}},
        )

    assert (
        hint()['evidence'] == 'Not Checked' and 'was not recorded' in hint()['hint']
    )  # no audit to read: nothing is claimed
    digest(pages_with_full_page_image=1)
    assert hint()['evidence'] == 'Not Checked'  # one page that is an image may be a scan
    digest(producer_says_ocr=True)
    assert hint()['evidence'] == 'Not Checked'
    digest()
    assert (
        hint()['hint'] == 'None Found: No page of this book has OCR text, so this check may be marked "Not Applicable."'
        and hint()['none'] is True
    )


# ------------------------------------------------------------------ #99: a run made from a hand-edited PDF
def edited_pair(tmp_path, base='output'):
    """A parent run (rv1) with its result's hash recorded, and a child made from a hand edit of it: record.json hand_edit,
    as handedit.py import writes it (base: the result, or 'original' for an edit of the original)."""
    P = make_run(str(tmp_path / 'book' / 'rv1'), record_sha=True)
    C = make_run(str(tmp_path / 'book' / 'handedit-1'), record_sha=True)
    psha = S.load(os.path.join(P, 'record.json'))['document']['output_sha256']
    rec = S.load(os.path.join(C, 'record.json'))
    rec['hand_edit'] = {
        'schema': 'hand_edit/1',
        'base': base,
        'base_sha256': psha if base == 'output' else 'a' * 64,
        'parent': {'run': P, 'output': 'sample_remediated.pdf', 'output_sha256': psha},
    }
    core.save(os.path.join(C, 'record.json'), rec)
    return P, C


SAY = dict(say=lambda *a: None, batch=False)


def test_an_edited_run_shows_its_parents_results_read_only(tmp_path):
    P, C = edited_pair(tmp_path)
    M.record(
        P,
        'pac',
        dict(PAC, by='Kim', items=dict(PAC['items'], contrast={'result': 'fail', 'note': 'grey on grey </script>'})),
        **SAY,
    )
    st = MP.state(C, 'book/handedit-1')
    assert st['parent']['label'] == 'book/rv1' and st['parent']['why'] is None  # the name the run page shows
    assert (
        st['parent_line']
        == 'The run this edit came from noted 1 issue: PAC 2026: Contrast (grey on grey </script>). Check these first.'
    )
    assert (
        st['sections']['pac']['current'] is None and st['sections']['pac']['earlier'] == []
    )  # nothing of this run's own
    page = MP.page(C, 'book/handedit-1')
    text = re.sub(r'\s+', ' ', html.unescape(visible(page)))
    assert '<h3>Previous Results (1)</h3>' in page and '<h4>From the Run This Edit Came From (book/rv1)</h4>' in page
    assert '<h5>Kim, ' in page and ': on the version that was edited</h5>' in page and 'data-start="pac:p0"' in page
    assert 'PAC 2026: Contrast (grey on grey </script>). Check these first.' in text
    assert "so they don't count for this one" in text
    assert '<script>Pdfrem.checks()</script>' in page and page.count('</script>') == 5  # the note stays text everywhere
    assert (
        'None' not in text.replace('None Found', '')
        and 'unknown' not in text.lower()
        and 'release' not in text
        and '.json' not in text
    )
    assert (
        'Previous Results' not in page.split('id="screen-reader"')[1].split('</section>')[0]
    )  # no results there, no group


def test_start_from_parent_notes_copies_no_results(tmp_path):
    P, C = edited_pair(tmp_path)
    sr = {
        'by': 'Lee',
        'fields': {'screen_reader': 'NVDA 2026.1', 'pages_checked': '1'},
        'items': {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']},
        'notes': 'read twice',
    }
    sr['items']['links'] = {'result': 'fail', 'note': 'bare URL'}
    M.record(P, 'screen_reader', sr, **SAY)
    page = MP.page(C, 'book/handedit-1')
    data = json.loads(re.search(r'id="mc-data">(.*?)</script>', page, flags=re.S).group(1))
    ps = data['sections']['screen_reader']['parent_starts']
    assert ps == [
        {
            'fields': {'screen_reader': 'NVDA 2026.1', 'pages_checked': '1'},
            'notes': 'read twice',
            'items': {k: {'note': 'bare URL' if k == 'links' else ''} for k in sr['items']},
        }
    ]
    assert 'Lee' not in json.dumps(data) and '"result"' not in json.dumps(data)  # never a result or "Checked By"
    assert data['sections']['pac']['parent_starts'] == []
    mj = open(os.path.join(HERE, 'webapp', 'manual.js'), encoding='utf-8').read()
    assert '(sec.cfg.parent_starts || [])[Number(which.slice(1))]' in mj and mj.count('sec.fill(d, false)') == 1


def test_parent_results_never_count_for_the_child(tmp_path):
    P, C = edited_pair(tmp_path)
    M.record(P, 'pac', PAC, **SAY)
    M.record(
        P,
        'screen_reader',
        {
            'by': 'Lee',
            'fields': {'screen_reader': 'NVDA'},
            'items': {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']},
        },
        **SAY,
    )
    rec = S.load(os.path.join(C, 'record.json'))
    cur = MP.app_sha(C, rec)
    rel = REL.load(C, rec)
    assert not REL.any_recorded(rel) and not REL.evaluation(rel, cur)['complete']
    assert REL.status(rel, cur, True)['name'] == REL.PENDING  # with every other requirement met
    st = MP.state(C, 'book/handedit-1')
    ev = next(x for x in st['ready']['lines'] if x['name'] == 'Accessibility Evaluation')
    assert ev['ok'] is False and ev['text'] == 'Not Completed' and st['ready']['answer'] == 'No'
    assert len(st['sections']['pac']['parent']) == 1 and st['parent_line'] is None  # no Fails, nothing to name
    assert not MP.ship_gate(C, rec)['ok'] and MP.strip(C, rec)['ship']['ok'] is False
    assert not os.path.exists(os.path.join(C, 'release'))  # nothing written here


def test_a_missing_unreadable_or_cleared_parent_is_said_in_words(tmp_path):
    P, C = edited_pair(tmp_path)
    assert MP.state(C, 'c')['parent']['why'] == MP.PARENT_NONE
    os.makedirs(os.path.join(P, 'release'), exist_ok=True)
    open(os.path.join(P, 'release', 'checks.json'), 'w').write('{"schema": "manual-checks/9"}')
    assert MP.state(C, 'c')['parent']['why'] == MP.PARENT_UNREADABLE
    open(os.path.join(P, 'release', 'checks.json'), 'w').write('[1, 2]')
    assert MP.state(C, 'c')['parent']['why'] == MP.PARENT_UNREADABLE
    os.remove(os.path.join(P, 'release', 'checks.json'))
    M.record(P, 'pac', PAC, **SAY)
    for bad in ({'state': 'planned'}, {'state': 'nonsense'}):  # not finished: no false "were cleared"
        core.save(os.path.join(P, 'release', 'cleared.json'), bad)
        assert MP.state(C, 'c')['parent']['note'] is None and len(MP.state(C, 'c')['sections']['pac']['parent']) == 1
    open(os.path.join(P, 'release', 'cleared.json'), 'w').write('{broken')
    assert MP.state(C, 'c')['parent']['note'] is None
    core.save(os.path.join(P, 'release', 'cleared.json'), {'state': 'done'})
    st = MP.state(C, 'c')
    assert st['parent']['note'] == MP.PARENT_CLEARED and len(st['sections']['pac']['parent']) == 1
    import shutil

    shutil.rmtree(P)
    st = MP.state(C, 'c')
    page = MP.page(C, 'c')
    text = html.unescape(visible(page))
    assert st['parent']['why'] == MP.PARENT_GONE and MP.PARENT_GONE in text
    assert (
        'Previous Results' not in page and '<details' not in page and 'data-start' not in page
    )  # no empty headings in the outline
    assert html.unescape(page).count(MP.PARENT_GONE) == 1  # a page-wide fact, said once
    assert 'None' not in text.replace('None Found', '') and '?' not in text.replace('Ready to Ship?', '')


def test_an_edit_of_the_original_names_the_parents_versions(tmp_path):
    P, C = edited_pair(tmp_path, base='original')
    M.record(P, 'pac', dict(PAC, items=dict(PAC['items'], contrast={'result': 'fail', 'note': 'low'})), **SAY)
    st = MP.state(C, 'c')
    assert st['sections']['pac']['parent'][0]['version'] == "that run's last version"
    assert (
        st['parent_line'] == 'The run this edit came from noted 1 issue: PAC 2026: Contrast (low). Check these first.'
    )  # its last version's Fails
    M.record(
        P,
        'screen_reader',
        {
            'by': 'Lee',
            'fields': {'screen_reader': 'NVDA'},
            'items': dict(
                {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']},
                links={'result': 'fail', 'note': 'bare URL'},
            ),
        },
        **SAY,
    )
    assert (
        'noted 2 issues: PAC 2026: Contrast (low); Screen-Reader Test: Links Say Where They Go (bare URL).'
        in MP.state(C, 'c')['parent_line']
    )


def test_a_run_with_no_hand_edit_has_no_parent_group(tmp_path):
    R = make_run(str(tmp_path / 'r'), record_sha=True)
    st = MP.state(R, 'r')
    page = MP.page(R, 'r')
    assert (
        st['parent'] is None
        and st['parent_line'] is None
        and 'From the Run' not in page
        and 'Previous Results' not in page
    )


BAD_PARENTS = [
    {'pac': [1]},
    {'screen_reader': 5},
    {'pac': [{'items': [1]}]},
    {'pac': [{'pdf': 'x'}]},
    {'pac': [{'items': {'contrast': 'fail'}}]},
    {'pac': [{'fields': 'x'}]},
    {'pac': [{'notes': 3}]},
    {'pac': 'x'},
]


@pytest.mark.parametrize('bad', BAD_PARENTS, ids=range(len(BAD_PARENTS)))
def test_a_damaged_parent_file_is_said_in_words_never_a_crash(tmp_path, bad):
    P, C = edited_pair(tmp_path)
    os.makedirs(os.path.join(P, 'release'), exist_ok=True)
    json.dump(
        dict({'schema': 'manual-checks/1', 'pac': [{'pdf': {'sha256': 'x'}}]}, **bad),
        open(os.path.join(P, 'release', 'checks.json'), 'w'),
    )
    st = MP.state(C, 'c')
    page = MP.page(C, 'c')  # neither raises (#99)
    assert st['parent']['why'] == MP.PARENT_UNREADABLE and st['parent_line'] is None and st['parent']['note'] is None
    assert (
        all(not v['parent'] for v in st['sections'].values())
        and ':p0"' not in page
        and html.unescape(page).count(MP.PARENT_UNREADABLE) == 1
    )


def test_the_parent_fails_line_drops_a_part_once_this_run_records_it(tmp_path):
    P, C = edited_pair(tmp_path)
    M.record(P, 'pac', dict(PAC, items=dict(PAC['items'], contrast={'result': 'fail', 'note': 'low'})), **SAY)
    M.record(
        P,
        'screen_reader',
        {
            'by': 'Lee',
            'fields': {'screen_reader': 'NVDA'},
            'items': dict(
                {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']},
                links={'result': 'fail', 'note': 'bare URL'},
            ),
        },
        **SAY,
    )
    both = MP.state(C, 'c')['parent_line']
    assert 'noted 2 issues' in both and 'PAC 2026: Contrast' in both and 'Screen-Reader Test: Links' in both
    M.record(C, 'pac', PAC, **SAY)  # this run's own PAC: its Fail was checked
    one = MP.state(C, 'c')['parent_line']
    assert (
        one
        == 'The run this edit came from noted 1 issue: Screen-Reader Test: Links Say Where They Go (bare URL). Check these first.'
    )
    M.record(
        C,
        'screen_reader',
        {
            'by': 'Lee',
            'fields': {'screen_reader': 'NVDA'},
            'items': {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']},
        },
        **SAY,
    )
    assert MP.state(C, 'c')['parent_line'] is None and 'Check these first' not in MP.page(C, 'c')


def test_a_parent_result_says_its_session(tmp_path):
    P, C = edited_pair(tmp_path)
    M.record(P, 'pac', PAC, **SAY)
    p = os.path.join(P, 'release', 'checks.json')
    d = json.load(open(p))
    d['pac'][0]['pdf']['session'] = '002'
    json.dump(d, open(p, 'w'))
    v = MP.state(C, 'c')['sections']['pac']['parent'][0]['version']
    assert v == 'the version that was edited (Session 2)'
