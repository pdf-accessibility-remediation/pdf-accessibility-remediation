"""test_webapp_panel.py: the run page's buttons (webapp/runs.py, the POST routes), the review child's --return-to, the
panel added at serve time, and the log lines the panel reads (pinned against the tools that print them).

    python -m pytest tests/test_webapp_panel.py -q

No book, no model. The review page itself is tested on a synthetic run (as test_review_sessions.py does); a real
Review again → Finish → apply is in the real-run tests of the builder report.
"""

import ast, os, re, sys, json, time, shutil, signal, threading, subprocess, urllib.request, urllib.parse
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from webapp import config, jobs, logs, runs, server as W, home as HM  # noqa: E402
from review import sessions as S, server as RS  # noqa: E402
import pipesrc  # noqa: E402
from ports import free_port, printed, printed_port, serving  # noqa: E402
from test_webapp import setup, settings, fake, wait, get, sha, app, unver  # noqa: E402,F401  (fixtures)
from test_review_sessions import run_folder, ALL, digest, ai_order  # noqa: E402,F401
import app as APP  # noqa: E402


def src(rel):
    return open(os.path.join(HERE, rel), encoding='utf-8').read()


def flat(rel):
    """A file's text with one space for every line break and indent: where a line ends doesn't matter to the test. It also joins
    the spaces inside a message, so use printed_texts() for what a script prints."""
    return ' '.join(src(rel).split())


def plain(rel):
    """A script's code written again by ast.unparse: every statement on one line, no comments, whatever the layout."""
    return ast.unparse(ast.parse(src(rel)))


def printed_texts(rel):
    """The text each print() of a script begins with, exactly as printed, with {name} for a value in it."""
    out = []
    for node in ast.walk(ast.parse(src(rel))):
        if not (isinstance(node, ast.Call) and ast.unparse(node.func) == 'print' and node.args):
            continue
        first = node.args[0]
        while isinstance(first, ast.BinOp):
            first = first.left
        parts = first.values if isinstance(first, ast.JoinedStr) else [first]
        text = ''
        for part in parts:
            if isinstance(part, ast.Constant):
                text += str(part.value)
            else:
                text += '{' + ast.unparse(part.value if isinstance(part, ast.FormattedValue) else part) + '}'
        out.append(text)
    return out


# ------------------------------------------------------------------ the log lines, one assertion each
def test_the_review_page_line_is_what_the_server_prints():
    lines = [t for t in printed_texts('review/server.py') if re.match(r'\s*review\s+page', t)]
    assert len(lines) == 1 and lines[0].startswith('review page: {url}\n')  # logs.URL reads to the end of the line
    assert "url = f'http://localhost:{srv.server_address[1]}/'" in src('review/server.py')
    assert logs.review_url('x\nreview page: http://localhost:8766/\n  open it') == 'http://localhost:8766/'


def test_review_recorded_line():
    lines = [t for t in printed_texts('review_workorder.py') if re.match(r'\s*review\s+recorded', t)]
    assert lines and all(re.match(r'review recorded: \S', t) for t in lines) and logs.RECORDED == 'review recorded: '


def test_step_lines_of_sessions_run():
    assert "say(f'▶ {what}')" in src('review/sessions.py') and "say(f'  ✓ {what}: {d:.1f}s')" in src(
        'review/sessions.py'
    )


def test_step_lines_of_run_api_stage():
    assert 'echo "▶ $label"' in src('run_api.sh') and 'echo "  ✓ $label: $(fmt "$d")"' in src('run_api.sh')


def test_done_stays_open_and_refused_lines():
    w = src('review_workorder.py')
    assert 'print(f\'done: {S.label(s["id"])} is the current result in {R}\')' in w
    assert "stays open: run the same command again to carry on'" in w and "sys.exit(f'refused: {e}')" in w


def test_steps_are_parsed_as_printed():
    text = (
        '▶ 0/5 intake: not re-run; applying to the intake result saved before the review stop\n▶ 1/5 audit (no model)\n'
        '  ✓ 1/5 audit (no model): 1m 04.2s\n▶ apply (no model)\n  ✓ apply (no model): 12.3s\n▶ verify (no model)\n'
    )
    assert logs.steps(text) == [
        {
            'label': '0/5 intake: not re-run; applying to the intake result saved before the review stop',
            'state': 'done',
            'time': None,
        },
        {'label': '1/5 audit (no model)', 'state': 'done', 'time': '1m 04.2s'},
        {'label': 'apply (no model)', 'state': 'done', 'time': '12.3s'},
        {'label': 'verify (no model)', 'state': 'running', 'time': None},
    ]
    assert (
        logs.outcome('▶ apply\nrefused: apply (no model) failed (exit 1): the current result is unchanged')
        == 'refused: apply (no model) failed (exit 1): the current result is unchanged'
    )
    assert logs.outcome('done: session 4 is the current result in /r') == 'done: session 4 is the current result'
    assert logs.outcome('session 3 stays open: run the same command again to carry on') == 'session 3 stays open'


# ------------------------------------------------------------------ --return-to
@pytest.mark.parametrize('url', ['http://127.0.0.1:8760/run/a/b/?after=finish', 'http://localhost:8761/run/x/'])
def test_return_to_accepts_this_computer(url):
    assert RS.check_return_to(url) == url


@pytest.mark.parametrize(
    'url',
    [
        'https://127.0.0.1:8760/',
        'http://example.com:8760/',
        'http://127.0.0.1/',
        'http://user@127.0.0.1:8760/',
        'javascript:alert(1)',
        'http://127.0.0.1.evil.com:8760/',
        'http://[::1]:8760/',
        '//127.0.0.1:8760/',
    ],
)
def test_return_to_refuses_anything_else(url):
    with pytest.raises(ValueError):
        RS.check_return_to(url)
    r = subprocess.run(
        [sys.executable, 'review_workorder.py', '/nonexistent', '--serve', '--return-to', url],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0 and '--return-to: only http://127.0.0.1' in r.stderr


def test_the_review_page_gets_return_to(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    from review import core

    p = S.P(R)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': core.build_items(ai, dg),
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True},
        },
    )
    S.save(os.path.join(p['dir'], 'workorder.ai.json'), ai)
    back = 'http://127.0.0.1:8760/run/book/r1/?after=finish'
    t = serving(lambda port: RS.serve(p['dir'], '2026-10-29', port, open_browser=False, return_to=back))
    port = t.port
    assert wait(lambda: get(port, '/')[0] == 200, 10)
    page = get(port, '/')[1].decode()
    assert (
        '"return_to": "http://127.0.0.1:8760/run/book/r1/?after=finish"' in page
        and 'id="back"' in page
        and 'location.assign(RETURN_TO)' in page
    )
    r = urllib.request.Request(
        f'http://127.0.0.1:{port}/finish',
        data=json.dumps(
            {
                'reviewer': 'Kim',
                'decisions': ALL,
                'additions': [],
                'gaps_ack': {'figures_without_alt': 'later', 'h1': 'later'},
            }
        ).encode(),
        headers={'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(r) as x:
        assert json.load(x)['finished']
    t.join(5)


# ------------------------------------------------------------------ ready to ship, never None or "unknown"
def test_ready_comes_from_the_glance_then_review_md_then_says_not_recorded(tmp_path):
    R = str(tmp_path)
    g = {
        'glance': {'ready': True, 'ship': [{'what': 'Safety checks', 'ok': True, 'text': 'OK'}]}
    }  # a stored `ready` is never trusted
    assert runs.ready(R, g) == {
        'answer': 'No',
        'lines': [
            'Safety checks: Not Checked (only 0 of the 5 checks were recorded for this run)',
            'Language tags: Not Applicable',
            'Accessibility evaluation: Not Completed',
        ],
        'status': 'Not Ready',
        'current': 'Not Ready',
        'source': 'record.json',
    }
    (tmp_path / 'review.md').write_text(
        '## Overview\n\n**Status:** Ready\n\n**Ready to ship?** Yes\n- Safety checks: OK\n- PAC: not run\n\nmore\n'
    )
    assert runs.ready(R, {}) == {
        'answer': 'Yes',
        'lines': ['Safety checks: OK', 'PAC: not run'],
        'status': 'Ready',
        'source': 'review.md',
    }  # an older run
    for st, ans in (
        ('Ready · 2 issues noted', 'Yes'),
        ('Pending Evaluation', 'No'),
        ('Shipped', 'No'),
        ('Shipped · Newer version (Session 7): Ready', 'No'),
    ):
        (tmp_path / 'review.md').write_text(
            f'## Overview\n\n**Status:** {st}\n\n**Ready to ship?**\n- ✓ Safety Checks: Passed\n- Accessibility Evaluation: Completed\n\n'
        )
        assert runs.ready(R, {}) == {
            'answer': ans,
            'lines': ['Safety Checks: Passed', 'Accessibility Evaluation: Completed'],
            'status': st,
            'source': 'review.md',
        }  # H9
    (tmp_path / 'review.md').write_text('# an old review.md\n')
    assert runs.ready(R, {})['text'] == 'not recorded for this run' and runs.ready(R, {})['answer'] is None


# ------------------------------------------------------------------ the original, by sha256
def test_the_original_is_found_by_sha256_and_never_written(setup):
    s = settings(setup)
    a = setup / 'samples' / 'g' / 'other.pdf'
    a.parent.mkdir()
    a.write_bytes(b'%PDF other')
    b = setup / 'samples' / 'g' / 'book.pdf'
    b.write_bytes(b'%PDF the book')
    before = (b.stat().st_mtime_ns, sha(b))
    assert runs.find_original(s, sha(b), 'book.pdf') == str(b)
    assert json.load(open(setup / 'runs' / '.app' / 'sha256-cache.json'))[str(b)][2] == sha(b)
    assert runs.find_original(s, '0' * 64) is None
    assert (b.stat().st_mtime_ns, sha(b)) == before
    R = setup / 'runs' / 'book' / 'r1'
    R.mkdir(parents=True)
    rec = {'document': {'file': 'book.pdf', 'sha256': sha(b)}, 'workorder': {'source': {'sha256': sha(b)}}}
    assert runs.pdf_needed(s, str(R), rec) == (str(b), None)  # unpinned, tagged: --pdf
    rec['workorder']['source']['sha256'] = 'f' * 64
    p, why = runs.pdf_needed(s, str(R), rec)
    assert (
        p is None and 'book.pdf' in why and "wasn't found" in why and 'ffff' not in why and 'sha256' not in why
    )  # plain words on the page
    assert runs.pdf_needed(s, str(R), {'intake': {'result': {'pdf': 'intake.pdf'}}}) == (None, None)


# ------------------------------------------------------------------ past Finish, from disk
START = '2026-10-29T10:00:00'
OLD, NEW = (
    time.mktime((2026, 10, 29, 9, 0, 0, 0, 0, -1)),
    time.mktime((2026, 10, 29, 10, 0, 5, 0, 0, -1)),
)  # before / after START


def marker(tmp_path, name, where, when):
    """A run folder with one Finish marker, its mtime set to `when`."""
    F = tmp_path / f'{name}-{int(when)}'
    (F / 'reviews').mkdir(parents=True)
    if where != 'first':
        (F / 'record.json').write_text('{}')
    p = (F / 'review.json') if where == 'first' else (F / 'reviews' / name)
    p.mkdir() if name == 'work' else p.write_text('{}')
    os.utime(p, (when, when))
    return str(F)


@pytest.mark.parametrize(
    'name,where',
    [('review.json', 'reviews'), ('work', 'reviews'), ('promoting.json', 'reviews'), ('review.json', 'first')],
)
def test_a_finish_marker_counts_only_from_the_job_start(tmp_path, name, where):
    assert jobs.review_past_finish(marker(tmp_path, name, where, NEW), START)  # this review's Finish
    assert not jobs.review_past_finish(
        marker(tmp_path, name, where, OLD), START
    )  # stale: a failed apply's work/, an old review.json


def test_a_session_finished_since_the_job_start(tmp_path):
    R = tmp_path / 'r'
    (R / 'reviews' / 'sessions').mkdir(parents=True)
    (R / 'record.json').write_text('{}')
    assert not jobs.review_past_finish(str(R), START)
    (R / 'reviews' / 'sessions' / '003.json').write_text(json.dumps({'id': '003', 'status': 'open'}))
    assert not jobs.review_past_finish(str(R), START)
    (R / 'reviews' / 'sessions' / '003.json').write_text(
        json.dumps({'id': '003', 'status': 'finished', 'finished': '2026-10-29T10:05:00'})
    )
    assert jobs.review_past_finish(str(R), START) and not jobs.review_past_finish(str(R), '2026-10-29T11:00:00')
    (R / 'reviews' / 'sessions' / '003.json').write_text(
        json.dumps({'id': '003', 'status': 'finished', 'finished': '2026-10-29T09:05:00'})
    )
    assert not jobs.review_past_finish(str(R), START)  # finished before this job started


def test_interrupt_itself_refuses_a_review_past_finish(setup):
    s = settings(setup)
    R = setup / 'runs' / 'a' / 'r'
    (R / 'reviews').mkdir(parents=True)
    j = fake(setup, s, 'a/r', 30, R=str(R))
    jobs.update(s['jobs'], j['id'], kind='review', counted=False)
    jobs.tick(s['jobs'], s)
    assert wait(lambda: (jobs.load(s['jobs'], j['id']) or {}).get('child_pid'))
    (R / 'reviews' / 'work').mkdir()  # the re-apply has started
    assert jobs.interrupt(s['jobs'], j['id'], s['runs']) == (
        False,
        'this review is past Finish and is being applied: it cannot be stopped now',
    )
    assert jobs.counts(jobs.load(s['jobs'], j['id']), s['runs'])  # and it takes a place in max_jobs now
    os.utime(R / 'reviews' / 'work', (OLD, OLD))  # the same folder, stale: a failed apply's
    assert not jobs.counts(jobs.load(s['jobs'], j['id']), s['runs'])
    assert jobs.interrupt(s['jobs'], j['id'], s['runs']) == (True, None)
    assert wait(lambda: jobs.load(s['jobs'], j['id'])['status'] == 'failed')


def test_liveness_marks_name_the_job(setup):
    s = settings(setup)
    Ra, Rb = setup / 'runs' / 'a' / 'r', setup / 'runs' / 'b' / 'r'
    Ra.mkdir(parents=True)
    Rb.mkdir(parents=True)
    out = str(setup / 'times.txt')
    a = jobs.create(
        s['jobs'],
        'apply',
        'a/r',
        [sys.executable, str(setup / 'bin' / 'fakejob.py'), out, '30', str(Ra)],
        config.child_env(s),
        R=str(Ra),
    )
    jobs.tick(s['jobs'], s)
    assert wait(lambda: (jobs.load(s['jobs'], a['id']) or {}).get('child_pid'))
    b = jobs.create(
        s['jobs'],
        'apply',
        'b/r',
        [sys.executable, str(setup / 'bin' / 'fakejob.py'), out, '30', str(Rb)],
        config.child_env(s),
        R=str(Rb),
    )
    pg = jobs.load(s['jobs'], a['id'])['pgid']
    jobs.update(
        s['jobs'], b['id'], status='running', pid=pg, pgid=pg, started=jobs.now()
    )  # a dead job whose group id is now another job's
    assert jobs.group_alive(s['jobs'], jobs.load(s['jobs'], a['id'])) and not jobs.group_alive(
        s['jobs'], jobs.load(s['jobs'], b['id'])
    )
    os.killpg(pg, signal.SIGKILL)


def test_an_interrupted_job_says_what_is_left_from_disk(tmp_path):
    R = tmp_path / 'r'
    (R / 'reviews' / 'sessions').mkdir(parents=True)
    j = {'kind': 'apply', 'started': START}

    def ses(**kw):
        (R / 'reviews' / 'sessions' / '002.json').write_text(json.dumps({'id': '002', **kw}))

    assert runs.after_interrupt(str(R), j)['state'] == 'none'
    ses(status='finished', finished='2026-10-29T09:59:00')
    assert runs.after_interrupt(str(R), j) == {
        'state': 'apply',
        'text': 'Session 2 is finished and not applied: "Try again" applies it.',
    }
    ses(status='applied', applied='2026-10-29T10:03:00')  # the orphan finished alone
    assert runs.after_interrupt(str(R), j) == {
        'state': 'done',
        'text': 'done (the app lost track of the job): session 2 is the current result',
    }
    ses(status='applied', applied='2026-10-29T09:00:00')  # applied before this job: not its doing
    assert runs.after_interrupt(str(R), j)['state'] == 'none'
    (R / 'reviews' / 'promoting.json').write_text('{}')
    t = runs.after_interrupt(str(R), j)
    assert (
        t['state'] == 'apply'
        and '"Try again" finishes it; it may apply the session again' in t['text']
        and 'completes the promotion' not in t['text']
    )
    (R / 'reviews' / 'promoting.json').unlink()
    ses(status='open')
    assert runs.after_interrupt(str(R), {'kind': 'review', 'started': START})['state'] == 'continue'


def test_read_log_never_cuts_a_character(setup):
    s = settings(setup)
    j = fake(setup, s, 'a/r')
    jobs.update(s['jobs'], j['id'], status='done')
    open(jobs.log_path(s['jobs'], j['id']), 'wb').write('ab ✓ cd\n'.encode())  # ✓ is 3 bytes, at offsets 3–5
    t, n = jobs.read_log(s['jobs'], j['id'], 0, limit=5)
    assert (t, n) == ('ab ', 3) and jobs.read_log(s['jobs'], j['id'], n)[0] == '✓ cd\n'


def test_config_may_not_be_a_settings_file(setup):
    from webapp import config as C

    for f in ('settings.json', 'settings.local.json'):
        p = os.path.join(C.HERE, f)
        if not os.path.exists(p):
            continue
        with pytest.raises(C.Bad, match='one of the settings files'):
            C.load(p, environ={})
    with pytest.raises(C.Bad, match='one of the settings files'):
        C.load(os.path.join(C.HERE, '..', 'webapp', 'settings.json'), environ={})


def test_shutdown_signals_only_its_own_reviews_before_finish(setup, monkeypatch):
    s = settings(setup)
    for n in ('mine', 'other', 'applying'):
        (setup / 'runs' / n / 'r' / 'reviews').mkdir(parents=True)
    ids = {}
    for n, pid in (('mine', os.getpid()), ('other', 1), ('applying', os.getpid())):
        j = fake(setup, s, f'{n}/r', 30)
        jobs.update(s['jobs'], j['id'], kind='review', counted=False, app_pid=pid)
        ids[n] = j['id']
    jobs.tick(s['jobs'], s)
    assert wait(lambda: all((jobs.load(s['jobs'], i) or {}).get('child_pid') for i in ids.values()))
    (setup / 'runs' / 'applying' / 'r' / 'reviews' / 'review.json').write_text(
        '{}'
    )  # its Finish, after the job started
    APP.close_reviews(s)
    assert wait(lambda: jobs.load(s['jobs'], ids['mine'])['status'] == 'failed')
    time.sleep(0.5)
    assert (
        jobs.load(s['jobs'], ids['other'])['status'] == 'running'
        and jobs.load(s['jobs'], ids['applying'])['status'] == 'running'
    )
    for n in ('other', 'applying'):
        os.killpg(jobs.load(s['jobs'], ids[n])['pgid'], signal.SIGKILL)


# ------------------------------------------------------------------ the routes
def post(port, path, body=None, origin=None):
    h = {'Content-Type': 'application/json', **({'Origin': origin} if origin else {})}
    st, b, _ = get(port, path, method='POST', headers=h, body=json.dumps(body or {}))
    return st, json.loads(b or b'{}')


def test_the_run_page_has_the_panel_and_the_file_is_unchanged(app):
    disk = (app['R'] / 'review.html').read_text()
    before = sha(app['R'] / 'review.html')
    st, b, _ = get(app['port'], '/run/book/r1/')
    page = unver(b)
    assert (
        st == 200
        and '<div id="pdfrem-panel" data-run="book/r1" data-current="ai">' in page
        and '<script src="/app/panel.js"></script>' in page
    )
    assert (
        '<link rel="stylesheet" href="/app/panel.css">' in page
        and '<title>r1</title>' in page
        and 'review.md</a>' in page
    )
    assert sha(app['R'] / 'review.html') == before and 'pdfrem-panel' not in disk
    for f in ('panel.js', 'panel.css', 'palette.css'):
        assert get(app['port'], '/app/' + f)[0] == 200
    assert get(app['port'], '/app/settings.json')[0] == 404 and get(app['port'], '/app/../app.py')[0] == 404
    st, b, _ = get(app['port'], '/run/old/r0/')
    assert b'pdfrem-panel' in b and b'has no dashboard' in b and b'/app/palette.css' in b


def test_run_state(app):
    st, b, _ = get(app['port'], '/api/run/book/r1')
    d = json.loads(b)
    assert (
        st == 200
        and d['current'] == {'id': 'ai', 'label': 'the result applied without review'}
        and d['sessions'] == []
        and d['pinned'] is False
    )
    assert d['ready']['text'] == 'not recorded for this run' and d['commands']['reopen'].endswith('--reopen')
    assert 'None' not in json.dumps(d['ready'])


def test_review_needs_the_original_and_then_queues_a_pin_and_the_review(app):
    port, t, R = app['port'], app['t'], app['R']
    shutil.rmtree(
        R / 'reviews' / 'versions'
    )  # #227: a run with no session history (a kept version would be one, and lost)
    rec = json.loads((R / 'record.json').read_text())
    rec['document'].update(file='book.pdf', sha256='a' * 64)
    rec['workorder'] = {'source': {'sha256': 'a' * 64}}
    (R / 'record.json').write_text(json.dumps(rec))
    st, b = post(port, '/api/run/book/r1/review')
    assert st == 409 and 'book.pdf' in b['error'] and 'aaaa' not in b['error'] and 'samples' not in b['error']
    orig = t / 'samples' / 'book.pdf'
    orig.write_bytes(b'%PDF the book')
    rec['workorder']['source']['sha256'] = rec['document']['sha256'] = sha(orig)
    (R / 'record.json').write_text(json.dumps(rec))
    st, b = post(port, '/api/run/book/r1/review', {'from': 'ai'})
    assert st == 202 and b['job']['kind'] == 'pin'
    j = jobs.load(str(t / 'runs' / '.app'), b['job']['id'])
    assert j['argv'][1:] == ['review_workorder.py', str(R), '--pin', '--pdf', str(orig)]
    nxt = j['then']['argv']
    assert (
        nxt[1:]
        == [
            'review_workorder.py',
            str(R),
            '--reopen',
            '--from',
            'ai',
            '--pdf',
            str(orig),
            '--no-browser',
            '--return-to',
            f'http://127.0.0.1:{port}/run/book/r1/?after=finish',
        ]
        and j['then']['counted'] is False
    )
    assert set(j['env']) <= set(config.BASE_ENV) | {
        'VERAPDF',
        'PYTHONUNBUFFERED',
        'RUNS_DIR',
        'PAGE_READS',
        'LANG_TAGS',
        'LC_ALL',
        'LC_CTYPE',
        'APP_LANGUAGE_MAX_USD',
        'APP_PAGE_READS_MAX_USD',
        'APP_BOOK_MAX_USD',  # review 31 L1: the limits, never spent under
        'BOOKS_AT_ONCE',  # #220: set by the dispatcher at the job's start
        'APP_THEME_FILE',
    }  # where the review page's server reads the light or dark look
    st, b = post(port, '/api/run/book/r1/review')
    assert st == 409 and 'already' in b['error']
    assert wait(lambda: jobs.load(str(t / 'runs' / '.app'), j['id'])['status'] in ('failed', 'done'), 60)
    assert (
        jobs.load(str(t / 'runs' / '.app'), j['id'])['status'] == 'failed'
    )  # the synthetic record cannot be pinned: refused, nothing kept
    assert 'refused: ' in json.loads(get(port, '/api/job/' + j['id'])[1])['outcome']
    assert not jobs.load(str(t / 'runs' / '.app'), j['id']).get('then_job')  # a failed pin starts no review


def test_apply_and_stop_refuse_with_a_reason(app):
    port = app['port']
    st, b = post(port, '/api/run/book/r1/apply')
    assert st == 409 and b['error'] == 'no finished session is waiting to be applied'
    st, b = post(port, '/api/run/book/r1/stop')
    assert st == 409 and b['error'] == 'no review page is open for this run'
    assert post(port, '/api/run/book/r1/review', origin='http://evil.example')[0] == 403
    assert post(port, '/api/run/book/r1/nope')[0] == 404 and post(port, '/api/run/book/%2e%2e/review')[0] == 404


def waiting_run(t, name='rv'):
    """A run folder as a REVIEW=1 stop leaves it: the AI's order, the review's items, intake's record, review_stop.json."""
    W = t / 'runs' / 'book' / name
    (W / '_intake').mkdir(parents=True)
    src = t / 'samples' / 'book.pdf'
    src.write_bytes(b'%PDF-1.4 the original')
    (W / '_intake' / 'intake.json').write_text(json.dumps({'original': {'file': 'book.pdf', 'sha256': sha(src)}}))
    (W / 'workorder.ai.json').write_text('{}')
    (W / 'review_items.json').write_text('{}')
    (W / 'review_stop.json').write_text(
        json.dumps({'src': str(src), 'name': 'book', 'env': {'OCR_LANG': 'eng', 'MODEL': 'x'}})
    )
    return W, src


def test_a_run_stopped_for_its_first_review_has_its_page(app):
    """Patrick, 2026-11-01: run_api.sh's REVIEW=1 stop leads with the app. The run page of a run with no record yet offers
    "Open the review page," then "Apply"; nothing else of a finished run is served for it."""
    port, t = app['port'], app['t']
    W, src = waiting_run(t)
    st, b, _ = get(port, '/run/book/rv/')
    page = b.decode()
    assert (
        st == 200 and '<div id="pdfrem-panel" data-run="book/rv" data-waiting="1">' in page and '<h1>book</h1>' in page
    )
    assert (
        '<dt>Source PDF</dt><dd>book.pdf</dd>' in page
    )  # the display name, then the file (#45, Q6; a labeled fact from #223)
    assert 'Nothing has been applied to this book yet' not in page  # P11
    st, b, _ = get(port, '/api/run/book/rv')
    d = json.loads(b)
    assert (
        st == 200
        and d['waiting']
        == {'reviewed': False, 'reviewer': None, 'date': None, 'prepared': True, 'auto': None, 'dropped': []}
        and d['title'] == 'book.pdf'
    )
    for path in (
        '/run/book/rv/checks',
        '/run/book/rv/download?what=pdf',
        '/api/run/book/rv/checks',
        '/run/book/rv/review.md',
    ):
        assert get(port, path)[0] == 404
    st, b = post(port, '/api/run/book/rv/apply')
    assert st == 409 and b['error'] == 'Finish the review first: "Open the review page", then "Finish review".'
    for act in ('ship', 'discard', 'ocr', 'remove-older-pdfs'):
        assert post(port, f'/api/run/book/rv/{act}')[0] == 404
    assert post(port, '/api/run/book/rv/stop') == (409, {'error': 'no review page is open for this run'})


def test_the_first_review_and_the_first_apply_are_the_terminal_commands(setup):
    s = settings(setup)
    W, src = waiting_run(setup)
    j = runs.start_first_review(s, 'book/rv', str(W), 8123)
    assert (
        j['kind'] == 'review'
        and j['first']
        and j['auto_apply']
        and j['counted'] is False
        and j['argv'][1:]
        == [
            'review_workorder.py',
            str(W),
            '--serve',
            '--no-browser',
            '--return-to',
            'http://127.0.0.1:8123/run/book/rv/?after=finish',
        ]
    )
    v = runs.job_view(s, jobs.update(s['jobs'], j['id'], status='done', ended='2026-11-01T16:20:00'))
    assert v['title'] == 'Review the AI\'s decisions → closed without "Finish review" (4:20 PM)'
    (W / 'review.json').write_text(json.dumps({'reviewer': 'Kim', 'date': '2026-11-01'}))
    assert runs.job_view(s, jobs.load(s['jobs'], j['id']))['result'] == 'review finished (Kim, 4:20 PM), applied next'
    (W / 'review.json').rename(W / 'kept.json')  # blind QA #9: the report took it into Session 1
    jobs.update(s['jobs'], j['id'], then_job='20261101-162001-2-apply')
    go = lambda: runs.job_view(s, jobs.load(s['jobs'], j['id']))['result']
    assert go() == 'review finished (reviewer not recorded, 4:20 PM); its apply started'
    (W / 'reviews' / 'sessions').mkdir(parents=True)
    (W / 'reviews' / 'sessions' / '001.json').write_text(
        json.dumps({'id': '001', 'status': 'applied', 'reviewer': 'Kim'})
    )
    assert go() == 'review finished (Kim, 4:20 PM); its apply started'
    (W / 'reviews' / 'sessions' / '001.json').unlink()
    (W / 'kept.json').rename(W / 'review.json')
    jobs.update(s['jobs'], j['id'], then_job=None)
    with pytest.raises(ValueError, match='The review is finished'):
        runs.start_first_review(s, 'book/rv', str(W), 8123)
    a = runs.start_first_apply(s, 'book/rv', str(W))
    assert a['kind'] == 'apply' and a['argv'] == ['bash', 'run_api.sh', str(src), 'book', 'rv']
    assert (
        a['env']['RUN_DIR'] == str(W)
        and a['env']['OCR_LANG'] == 'eng'
        and 'MODEL' not in a['env']
        and 'REVIEW' not in a['env']
    )
    jobs.update(s['jobs'], a['id'], status='done', ended='2026-11-01T16:25:00')
    (W / 'review_stop.json').write_text(
        json.dumps({'src': str(setup / 'gone.pdf'), 'name': 'book'})
    )  # moved since: found by sha256
    assert runs.start_first_apply(s, 'book/rv', str(W))['argv'][2] == str(src)
    assert runs.waiting(str(W)) and runs.waiting_state(s, 'book/rv', str(W))['waiting']['reviewed'] is True
    (W / 'record.json').write_text('{}')
    assert not runs.waiting(str(W))  # applied: a finished run from now on


def test_the_review_stop_leads_with_the_app():
    sh = src('run_api.sh')
    assert (
        'echo "Open the run page to review and apply: python3 $(pwd)/app.py \\"$R\\""' in sh
        and 'echo "Or in the terminal:"' in sh
    )
    assert "'review_stop.json'" in src('report.py')  # removed with the other working files
    assert 'from the app, "Finish review" applies it by itself (the run page: python3 ' in src('review_workorder.py')


def test_stop_only_before_finish(app):
    port, t, R = app['port'], app['t'], app['R']
    s = config.load(str(t / 'app.json'), environ={})
    j = fake(t, s, 'book/r1', 30)
    jobs.update(s['jobs'], j['id'], kind='review', counted=False)
    assert wait(lambda: (jobs.load(s['jobs'], j['id']) or {}).get('child_pid'), 20)  # the app's dispatcher started it
    (R / 'reviews' / 'review.json').write_text('{}')  # Finish accepted
    st, b = post(port, '/api/run/book/r1/stop')
    assert st == 409 and 'past Finish' in b['error'] and jobs.load(s['jobs'], j['id'])['status'] == 'running'
    (R / 'reviews' / 'review.json').unlink()
    st, b = post(port, '/api/run/book/r1/stop')
    assert st == 200 and wait(lambda: jobs.load(s['jobs'], j['id'])['status'] == 'failed')


# ------------------------------------------------------------------ review 05
def ses(R, sid, status, **kw):
    os.makedirs(os.path.join(R, 'reviews', 'sessions'), exist_ok=True)
    json.dump({'id': sid, 'status': status, **kw}, open(os.path.join(R, 'reviews', 'sessions', f'{sid}.json'), 'w'))


def test_apply_is_offered_only_for_the_newest_session(app):
    port, R = app['port'], str(app['R'])
    ses(R, '001', 'applied')
    ses(R, '002', 'finished', finished='2026-10-29T10:00:00')
    assert json.loads(get(port, '/api/run/book/r1')[1])['unapplied']['id'] == '002'  # the newest: offered
    ses(R, '003', 'applied', applied='2026-10-29T11:00:00')  # 002's apply failed, 003 replaced it
    d = json.loads(get(port, '/api/run/book/r1')[1])
    assert d['unapplied'] is None and d['latest']['id'] == '003'
    st, b = post(port, '/api/run/book/r1/apply')
    assert (
        st == 409 and b['error'] == 'session 2 was replaced by session 3: Apply is offered only for the newest session'
    )
    ses(R, '004', 'open')  # an open session changes nothing
    assert runs.unapplied(R) is None
    assert runs.after_interrupt(R, {'kind': 'apply', 'started': '2026-10-29T12:00:00'})['state'] != 'apply'


INLINE = 'document.title = "x";'
PAGE = (
    f'<!doctype html><html><head><title>r1</title></head><body><a class="skip" href="#main">Skip to the content</a>\n'
    f'<header class="top"><h1>Review: book.pdf</h1></header><main id="main"><a href="javascript:alert(1)">x</a>'
    f'<script type="application/json" id="mentions">{{"1": []}}</script></main>\n<script>{INLINE}</script>\n</body></html>\n'
)


def test_csp_hashes_the_one_inline_script():
    import base64, hashlib

    h = base64.b64encode(hashlib.sha256(INLINE.encode()).digest()).decode()
    assert W.csp(PAGE) == f"frame-ancestors 'none'; script-src 'self' 'sha256-{h}'"
    assert (
        W.csp(PAGE.replace('</main>', f'<script>{INLINE}</script></main>'))
        == "frame-ancestors 'none'; script-src 'self'"
    )  # two: none allowed
    assert W.csp('<p>no script</p><script src="/app/panel.js"></script>') == "frame-ancestors 'none'; script-src 'self'"


def test_every_response_refuses_framing_and_run_pages_get_the_script_policy(app):
    import base64, hashlib

    (app['R'] / 'review.html').write_text(PAGE)
    (app['R'] / 'reviews' / 'versions' / '001' / 'review.html').write_text(PAGE)
    h = base64.b64encode(hashlib.sha256(INLINE.encode()).digest()).decode()
    call = lambda n: base64.b64encode(
        hashlib.sha256(f'Pdfrem.{n}()'.encode()).digest()
    ).decode()  # 15: the app's own calls
    for path, method in (
        ('/run/book/r1/', 'GET'),
        ('/run/book/r1/reviews/versions/001/review.html', 'GET'),
        ('/run/book/r1/review.md', 'GET'),
        ('/app/panel.js', 'GET'),
        ('/batch/b1/', 'GET'),
        ('/api/ping', 'GET'),
        ('/api/run/book/r1', 'GET'),
        ('/run/nope/', 'GET'),
        ('/run/book/r1', 'GET'),
        ('/api/run/book/r1/apply', 'POST'),
    ):
        st, b, hd = get(
            app['port'],
            path,
            method=method,
            headers={'Content-Type': 'application/json'} if method == 'POST' else None,
            body='{}' if method == 'POST' else None,
        )
        assert hd.get('X-Frame-Options') == 'DENY' and "frame-ancestors 'none'" in hd.get(
            'Content-Security-Policy', ''
        ), (path, hd)
        if path in ('/run/book/r1/', '/run/book/r1/reviews/versions/001/review.html'):
            assert (
                hd['Content-Security-Policy']
                == f"frame-ancestors 'none'; script-src 'self' 'sha256-{call('panel' if path == '/run/book/r1/' else 'version')}' 'sha256-{h}'"
            ), path
    st, b, hd = get(app['port'], '/run/book/r1/')
    page = b.decode()
    assert (
        page.index('</header>') < page.index('id="pdfrem-panel"') < page.index('<main id="main">')
    )  # the panel's h2 follows the h1
    assert page.count('Skip to Run Actions') == 1 and page.index('href="#pp-h">Skip to Run Actions') < page.index(
        'href="#main">Skip to the content'
    )  # #203
    assert 'id="pp-h" tabindex="-1"' in src('webapp/panel.js')  # its target, focusable
    assert (
        'data-current="ai"' in page and f'<script>{INLINE}</script>' in page
    )  # the inline script unchanged, so its hash holds
    st, b, hd = get(app['port'], '/run/old/r0/')
    assert hd[
        'Content-Security-Policy'
    ] == f"frame-ancestors 'none'; script-src 'self' 'sha256-{call('panel')}'" and b.decode().index(
        '</header>'
    ) < b.decode().index('pdfrem-panel')


def test_the_review_page_refuses_framing(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    from review import core

    p = S.P(R)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': core.build_items(ai, dg),
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True},
        },
    )
    S.save(os.path.join(p['dir'], 'workorder.ai.json'), ai)
    port = serving(lambda port: RS.serve(p['dir'], '2026-10-29', port, open_browser=False)).port
    assert wait(lambda: get(port, '/')[0] == 200, 10)
    for path in ('/', '/nope'):
        hd = get(port, path)[2]
        assert hd.get('X-Frame-Options') == 'DENY' and hd.get('Content-Security-Policy') == "frame-ancestors 'none'"
    r = urllib.request.Request(
        f'http://127.0.0.1:{port}/finish',
        data=json.dumps(
            {
                'reviewer': 'Kim',
                'decisions': ALL,
                'additions': [],
                'gaps_ack': {'figures_without_alt': 'later', 'h1': 'later'},
            }
        ).encode(),
        headers={'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(r) as x:
        assert json.load(x)['finished']


def test_the_return_to_url_is_percent_encoded(setup):
    s = settings(setup)
    R = setup / 'runs' / 'odd name#1' / 'r?x'
    (R / 'reviews' / '_audit').mkdir(parents=True)
    (R / '_intake').mkdir()
    (R / 'record.json').write_text('{}')
    (R / 'reviews' / 'basis.json').write_text('{"input": {}}')
    (R / 'reviews' / '_audit' / 'digest.json').write_text('{}')
    (R / '_intake' / 'intake.pdf').write_bytes(b'%PDF')
    j = runs.start_review(s, 'odd name#1/r?x', str(R), 8760)
    assert j['argv'][-1] == 'http://127.0.0.1:8760/run/odd%20name%231/r%3Fx/?after=finish'
    RS.check_return_to(j['argv'][-1])


def test_a_missing_intake_result_is_named(setup):
    s = settings(setup)
    R = setup / 'runs' / 'u' / 'r'
    (R / 'reviews' / '_audit').mkdir(parents=True)
    (R / 'reviews' / '_audit' / 'digest.json').write_text('{}')
    gone = str(R / '_intake' / 'intake.pdf')
    (R / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': gone, 'sha256': 'b' * 64}}))
    p, why = runs.pdf_needed(s, str(R), {'document': {'file': 'book.pdf'}})
    assert p is None and gone in why and 'intake result' in why and 'original PDF' not in why


def test_api_jobs_has_a_limit(app):
    s = config.load(str(app['t'] / 'app.json'), environ={})
    ids = [
        jobs.create(s['jobs'], 'apply', f'x{i}/r', [sys.executable, '-c', 'pass'], {}, counted=True)['id']
        for i in range(3)
    ]
    for i in ids:
        jobs.update(s['jobs'], i, status='done')
    got = json.loads(get(app['port'], '/api/jobs?limit=2')[1])
    assert [j['id'] for j in got] == ids[::-1][:2]


# ------------------------------------------------------------------ reviews 06 and 07
def test_the_newest_finished_session_with_a_later_one_open(app):
    """Pinned as it is (review 06): the newest finished session is still the one Apply would take while a later session
    is open; the panel hides the button while a session is open, and the route accepts it."""
    port, R = app['port'], str(app['R'])
    ses(R, '001', 'applied')
    ses(R, '002', 'finished', finished='2026-10-29T10:00:00')
    ses(R, '003', 'open')
    os.makedirs(os.path.join(R, 'reviews', '_audit'))
    os.makedirs(os.path.join(R, '_intake'))  # pinned, with its input: no --pdf needed
    open(os.path.join(R, 'reviews', '_audit', 'digest.json'), 'w').write('{}')
    open(os.path.join(R, 'reviews', 'basis.json'), 'w').write('{"input": {}}')
    open(os.path.join(R, '_intake', 'intake.pdf'), 'wb').write(b'%PDF')
    d = json.loads(get(port, '/api/run/book/r1')[1])
    assert d['unapplied']['id'] == '002' and d['open']['id'] == '003'
    assert 'if (s.unapplied && !s.open && !held) h += \'<button type="button" id="pp-apply"' in src(
        'webapp/panel.js'
    )  # #227: not on damaged or lost history
    st, b = post(port, '/api/run/book/r1/apply')
    assert st == 202 and b['job']['kind'] == 'apply' and b['job']['what'] == 'Apply session 2'


def test_a_run_whose_name_needs_encoding_is_served(app):
    R = app['t'] / 'runs' / 'odd name#1' / 'r?x'
    R.mkdir(parents=True)
    (R / 'record.json').write_text('{}')
    (R / 'review.md').write_text('# x')
    st, b, _ = get(app['port'], '/run/odd%20name%231/r%3Fx/')
    assert st == 200 and 'data-run="odd name#1/r?x"' in b.decode()
    assert json.loads(get(app['port'], '/api/run/odd%20name%231/r%3Fx')[1])['run'] == 'odd name#1/r?x'


@pytest.mark.parametrize('q', ['²', '٣', '99999999999999999999', '-1', '0', 'x'])
def test_odd_numbers_in_the_query_never_break_a_route(app, q):
    assert get(app['port'], '/api/jobs?limit=' + urllib.parse.quote(q))[0] == 200
    j = jobs.create(str(app['t'] / 'runs' / '.app'), 'apply', 'q/r', [sys.executable, '-c', 'pass'], {}, counted=True)
    jobs.update(str(app['t'] / 'runs' / '.app'), j['id'], status='done')
    assert get(app['port'], f'/api/job/{j["id"]}?from=' + urllib.parse.quote(q))[0] == 200


def test_core_save_never_leaves_a_cut_short_file(tmp_path):
    from review import core

    p = str(tmp_path / 'review.json')
    core.save(p, {'a': 1})
    core.save(p, {'a': 2})
    assert json.load(open(p)) == {'a': 2} and os.listdir(tmp_path) == ['review.json']


CTRL_C_AT_FINISH = r"""
import sys, os, time, json, threading, signal
sys.path.insert(0, sys.argv[1]); R = sys.argv[2]
from review import core, server
real = core.finish
def slow(*a, **k):
    print('finish started', flush=True); time.sleep(1.5); return real(*a, **k)
core.finish = slow
v = server.serve(R, '2026-10-29', 0, open_browser=False)
print('RESULT', 'recorded' if v else 'none', flush=True)
"""


def test_ctrl_c_during_finish_waits_for_the_record(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    from review import core

    p = S.P(R)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': core.build_items(ai, dg),
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True},
        },
    )
    S.save(os.path.join(p['dir'], 'workorder.ai.json'), ai)
    script = tmp_path / 'c.py'
    script.write_text(CTRL_C_AT_FINISH)
    pr = subprocess.Popen(
        [sys.executable, str(script), HERE, p['dir']], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    try:
        port = printed_port(pr)
        assert wait(lambda: get(port, '/')[0] == 200, 20)
        body = json.dumps(
            {
                'reviewer': 'Kim',
                'decisions': ALL,
                'additions': [],
                'gaps_ack': {'figures_without_alt': 'later', 'h1': 'later'},
            }
        )
        th = threading.Thread(
            target=lambda: get(port, '/finish', method='POST', headers={'Content-Type': 'application/json'}, body=body),
            daemon=True,
        )
        th.start()
        printed(pr, lambda line: 'finish started' in line, 'a started Finish')
        pr.send_signal(signal.SIGINT)  # Ctrl+C while core.finish is running
        out = pr.communicate(timeout=30)[0]
        assert 'review is recorded' in out and 'RESULT recorded' in out, out
    finally:
        if pr.poll() is None:
            pr.kill()
    assert json.load(open(os.path.join(p['dir'], 'review.json')))['reviewer'] == 'Kim'  # whole, not cut short


def test_ctrl_c_before_finish_still_stops(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    from review import core

    p = S.P(R)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': core.build_items(ai, dg),
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True},
        },
    )
    S.save(os.path.join(p['dir'], 'workorder.ai.json'), ai)
    script = tmp_path / 'c.py'
    script.write_text(CTRL_C_AT_FINISH)
    pr = subprocess.Popen(
        [sys.executable, str(script), HERE, p['dir']], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    try:
        port = printed_port(pr)
        assert wait(lambda: get(port, '/')[0] == 200, 20)
        st, b, _ = get(
            port,
            '/finish',
            method='POST',
            headers={'Content-Type': 'application/json'},
            body=json.dumps({'reviewer': 'Kim', 'decisions': {}, 'additions': []}),
        )
        b = json.loads(b)
        assert (
            st == 200 and b['finished'] is False and b['needs'] == 'unreviewed'
        )  # not finished, before core.finish: Ctrl+C must not wait
        pr.send_signal(signal.SIGINT)
        out = pr.communicate(timeout=10)[0]
        assert 'stopped: the review is not finished' in out and 'RESULT none' in out, out
    finally:
        if pr.poll() is None:
            pr.kill()


# ------------------------------------------------------------------ Patrick's pass on the run page
def test_every_stage_label_has_plain_words():
    """Review 08 R1: every step label run_api.sh and batch_api.sh print (stage "…", echo "▶ …", print('▶ …')) and
    suggest_ocr_lang.py's search line reads in plain words on the run page, never as the raw label."""
    shown = set(logs.PLAIN.values())

    def ok(label):
        w = logs.plain(label)
        return (
            w in shown
            or w.startswith(('sending to the AI', 'sending figures to the AI'))
            or w == 'using the saved language tags (no AI request)'
        )

    labels = []
    for f in ('run_api.sh', 'batch_api.sh'):
        t = src(f)
        labels += [l for l in re.findall(r'\bstage "([^"]+)"', t) if l != 'label']  # not the usage comment
        labels += [l for l in re.findall(r'echo "▶ ([^"]+)"', t) if '$(' not in l and l != '$label']
        labels += re.findall(r"print\(f?'▶ ([^']+)'", t)
    labels.append(
        'asking the AI again for the unfinished page readings (the work order is not decided again)'
    )  # run_api.sh's $( ) echo
    labels += re.findall(r"print\('▶ ([^']+)'", src('suggest_ocr_lang.py'))
    subs = {'$USE_MODEL': 'anthropic/claude-sonnet-5.5', '${RETRY:+retry: }': ''}
    for k, v in subs.items():
        labels = [l.replace(k, v) for l in labels]
    assert len(labels) > 20 and any('veraPDF on the original' in l for l in labels), labels
    bad = [l for l in labels if not ok(l)]
    assert not bad, bad


def test_steps_in_plain_words():
    assert (
        logs.plain('apply (no model)') == 'applying the decisions'
        and logs.plain('verify (no model)') == 'checking the result'
    )
    assert logs.plain('report') == 'writing the report' and logs.plain('1/5 audit (no model)') == 'auditing the PDF'
    steps = logs.steps('▶ apply (no model)\n  ✓ apply (no model): 12.0s\n▶ verify (no model)\n')
    assert logs.now_step('review', steps) == {'words': 'checking the result', 'n': 2, 'total': 3}
    assert logs.now_step('pin', []) == {'words': 're-auditing the run to pin it (free)', 'n': 1, 'total': 1}
    assert logs.now_step('apply', logs.steps('▶ apply (no model)\n  ✓ apply (no model): 1.0s\n')) is None
    assert (
        logs.plain('0/5 intake: not re-run; applying to the intake result saved before the review stop')
        == 'reading and tagging the PDF'
    )
    assert (
        logs.plain('1/5 audit: reusing the audit already in /x/_audit') == 'auditing the PDF'
    )  # a waiting run's first apply
    # round 24: no step numbers or "via OpenRouter" on the page
    # no colon inside a step (Patrick, 2026-12-26): the job lines put the step after one ("Remediation: Sending language tags to the AI")
    assert not [w for w in logs.PLAIN.values() if ':' in w]
    assert logs.plain('3b/5 page readings via OpenRouter') == 'sending pages to the AI for reading'
    assert logs.plain('3c/5 language tags via OpenRouter') == 'sending language tags to the AI'
    assert (
        logs.plain('3c/5 language tags: saved decisions (no cost)') == 'using the saved language tags (no AI request)'
    )
    assert (
        logs.plain("3c/5 language tags: this run's own decisions (no cost)")
        == 'using the saved language tags (no AI request)'
    )
    assert (
        logs.plain('figure request 2 of 4') == 'sending figures to the AI (request 1 of 3)'
    )  # pass 2 is the first figure request
    after_review = (
        '▶ the work order was reviewed by a person: applying the reviewed version\n▶ 0/5 intake: not re-run; applying to the '
        'intake result saved before the review stop\n▶ 1/5 audit: reusing the audit already in /r/_audit\n▶ 4/5 apply (no model)\n'
        '  ✓ 4/5 apply (no model): 3.0s\n▶ 4/5 verify (no model)\n  ✓ 4/5 verify (no model): 2.0s\n▶ 5/5 report\n'
    )
    words = [logs.plain(s['label']) for s in logs.steps(after_review)]  # no step name twice on one card
    assert len(words) == len(set(words)) and words[0] == 'starting from the reviewed decisions', words
    fig = logs.steps('▶ figure request 2 of 3: 40 figures\n▶ figure request 3 of 3: 12 figures\n▶ 5/5 report\n')
    assert [logs.plain(s['label']) for s in fig][:2] == [
        'sending figures to the AI (request 1 of 2)',
        'sending figures to the AI (request 2 of 2)',
    ]
    # #135 (parallel requests): figpasses.run prints one ▶ line as sending starts and one as each request finishes; the count
    # is of figure requests (pass 2 is the first), finished ones, never a request still being sent (review 02 M4)
    from lib import figpasses

    lines = []
    figpasses.run(
        [
            {'pass': '2', 'items': [], 'body': {}, 'worst': 0.1, 'max_tokens': 10},
            {'pass': '3', 'items': [], 'body': {}, 'worst': 0.1, 'max_tokens': 10},
        ],
        lambda b: {
            'resp': {'choices': [{'message': {'content': '{}'}, 'finish_reason': 'stop'}], 'usage': {'cost': 0.01}}
        },
        figpasses.Budget(None, 0, {'2': 0.1, '3': 0.1}),
        say=lines.append,
        cap=1,
    )
    assert lines == [
        '▶ figure requests: 0 of 2 done',
        '▶ figure requests: 1 of 2 done',
        '▶ figure requests: 2 of 2 done',
    ]
    fig = logs.steps(''.join(l + '\n' for l in lines) + '▶ 5/5 report\n')
    assert [logs.plain(s['label']) for s in fig][:3] == [
        'sending figures to the AI (0 of 2 done)',
        'sending figures to the AI (1 of 2 done)',
        'sending figures to the AI (2 of 2 done)',
    ]
    # review 13 L1: while figure requests are out the counter stays at the decide step's own number, 4 of 6, as it is
    # before them and when the language step (3b/5) starts; the words carry the figures' count
    head = '▶ 0/5 intake\n▶ 1/5 audit (no model)\n▶ 2/5 veraPDF on the original\n▶ 3/5 anthropic/claude-sonnet-5.5 via OpenRouter\n'
    for tail_, words in (
        (
            '▶ figure requests: 0 of 4 done\n▶ figure requests: 1 of 4 done\n▶ figure requests: 2 of 4 done\n',
            'sending figures to the AI (2 of 4 done)',
        ),
        (
            '▶ figure request 2 of 4: 40 figures\n▶ figure request 3 of 4: 40 figures\n',
            'sending figures to the AI (request 2 of 3)',
        ),
    ):
        assert logs.now_step('run', logs.steps(head + tail_)) == {'words': words, 'n': 4, 'total': 6}
    assert (
        logs.now_step(
            'run', logs.steps(head + '▶ figure requests: 4 of 4 done\n▶ 3b/5 page readings via OpenRouter\n')
        )['n']
        == 4
    )
    for s in logs.steps(
        '▶ 0/5 intake\n▶ 1/5 audit (no model)\n▶ 2/5 veraPDF on the original\n▶ 3/5 decide\n▶ figure request 2 of 3\n▶ figure requests: 1 of 3 done\n'
    ):
        w = logs.plain(s['label'] if isinstance(s, dict) else s)
        assert not re.search(r'\d/\d|OpenRouter', w), w
    assert (
        "!st.waiting.reviewed ? (working ? 'In progress' : st.job_held && !st.live_review ? 'Not ready to review' : "
        "st.held ? 'AI suggestions missing' : 'Ready to review') :" in src('webapp/panel.js')
    )  # #151; "Ready to Review" only once the job has ended
    assert "(j.first ? 'Stop reviewing (your choices are saved)' : 'Stop reviewing (the session stays open)')" in src(
        'webapp/panel.js'
    )  # no session before Finish


def test_job_titles_say_what_happened(tmp_path):
    R = str(tmp_path)
    ses(R, '003', 'applied', reviewer='sss')
    v = {'outcome': 'done: session 3 is the current result'}
    j = {'kind': 'review', 'what': 'Review again from session 2', 'status': 'done', 'ended': '2026-10-29T18:19:44'}
    # a title stored before the rule ("session 2") is shown with "Session 2": formatted when shown (handoff 15)
    assert runs.title(R, j, v) == 'Review again from Session 2 → Session 3 applied (sss, 6:19 PM)'
    assert runs.title(R, dict(j, status='running'), {}) == 'Review again from Session 2'
    assert runs.title(R, dict(j, status='failed'), {}) == 'Review again from Session 2 → failed (6:19 PM)'
    assert (
        runs.title(R, j, {'outcome': 'session 4 stays open'})
        == 'Review again from Session 2 → Session 4 left open (6:19 PM)'
    )
    assert (
        runs.title(R, {'kind': 'ocr', 'what': 'Review OCR text', 'status': 'done', 'ended': '2026-10-29T10:24:00'}, {})
        == 'Review OCR text → closed (10:24 AM); no verdict recorded'
    )
    assert runs.title(R, dict(j, kind='pin', what='Pin the run'), {}) == 'Pin the run → pinned (6:19 PM)'
    lost = {
        'interrupted': {
            'state': 'done',
            'text': 'done (the app lost track of the job): session 3 is the current result',
        }
    }
    assert (
        runs.title(R, dict(j, kind='apply', what='Apply session 3', status='interrupted'), lost)
        == 'Apply Session 3 → Session 3 applied (sss, 6:19 PM)'
    )
    assert (
        runs.reason(
            {
                'status': 'failed',
                'outcome': 'refused: apply (no model) failed (exit 1): the current result is unchanged',
                'exit': 1,
            }
        )
        == 'Apply (no model) failed: the current result is unchanged'
    )  # U4: its code under "Details"
    assert runs.reason({'status': 'failed', 'outcome': None, 'exit': 2}) == 'The command ended with an error.'


def test_the_page_shows_no_log_or_command_and_every_job(app):
    s = config.load(str(app['t'] / 'app.json'), environ={})
    for i in range(12):
        j = jobs.create(
            s['jobs'], 'apply', 'book/r1', [sys.executable, '-c', 'pass'], {}, counted=True, what=f'Apply {i}'
        )
        jobs.update(
            s['jobs'],
            j['id'],
            status='failed' if i == 11 else 'done',
            ended='2026-10-29T10:00:00',
            exit=1 if i == 11 else 0,
        )
    d = json.loads(get(app['port'], '/api/run/book/r1')[1])
    assert len(d['jobs']) == 12  # none drop off
    v = d['jobs'][-1]
    assert (
        'tail' not in v and 'command' not in v and v['log'] == os.path.join(s['jobs'], 'jobs', v['id'] + '.log')
    )  # outside the repo: absolute
    assert runs.shown_path(os.path.join(config.ROOT, 'runs', '.app', 'jobs', 'x.log')) == os.path.join(
        'runs', '.app', 'jobs', 'x.log'
    )
    assert v['reason'] == 'The command ended with an error.' and v['title'] == 'Apply 11 → failed (10:00 AM)'
    js = src('webapp/panel.js')
    assert (
        'Log and command' not in js
        and 'The same from a terminal' not in js
        and 'Previous Jobs (' in js
        and "<li>The job\\'s full output: ' + esc(d.log)" in js
    )
    assert 'Earlier jobs' not in js and v['action'] == 'Apply 11' and v['result'] == 'failed (10:00 AM)'
    assert 'aria-hidden="true"></span>' in js and 'pp-spin' in js
    assert 'prefers-reduced-motion: reduce) { .pp .pp-spin { animation: none; } }' in src('webapp/panel.css')


def test_every_report_has_a_way_back(app):
    port, R = app['port'], app['R']
    (R / 'reviews' / 'versions' / '001' / 'review.html').write_text(PAGE)
    st, b, hd = get(port, '/run/book/r1/reviews/versions/001/review.html')
    page = b.decode()
    assert (
        st == 200
        and '<div id="pdfrem-version" data-run="book/r1" data-session="001" data-appbar="bar">' in page
        and '/app/panel.js' in page
    )
    assert page.index('</header>') < page.index('pdfrem-version') and 'pdfrem-panel' not in page
    js = src('webapp/panel.js')
    assert "You\\'re viewing" in js and 'Back to the current result' in js and 'Review again from this session' in js
    st, b, hd = get(port, '/run/book/r1/review.md')
    assert st == 200 and hd['Content-Type'].startswith('text/html') and HM.run_btn('/run/book/r1/') in b.decode()
    assert '<pre class="pp-md"># Review</pre>' in b.decode() and 'href="review.md?raw=1"' in b.decode()
    st, b, hd = get(port, '/run/book/r1/review.md?raw=1')
    assert hd['Content-Type'].startswith('text/plain') and b == b'# Review'
    st, b, hd = get(port, '/run/book/r1/reviews/versions/001/review.md')
    assert 'A Previous Result (Session 1)' in b.decode() and '<a href="review.html">This previous result' in b.decode()
    assert get(port, '/run/book/r1/review.html')[2].get('Location') == '/run/book/r1/'


def test_review_again_names_where_it_starts(setup):
    s = settings(setup)
    R = setup / 'runs' / 'b' / 'r'
    (R / 'reviews' / '_audit').mkdir(parents=True)
    (R / '_intake').mkdir()
    (R / 'record.json').write_text('{}')
    (R / 'reviews' / 'basis.json').write_text('{"input": {}}')
    (R / 'reviews' / '_audit' / 'digest.json').write_text('{}')
    (R / '_intake' / 'intake.pdf').write_bytes(b'%PDF')
    ses(str(R), '001', 'applied')
    ses(str(R), '002', 'applied')
    assert runs.start_review(s, 'b/r', str(R), 8760)['what'] == 'Review again from session 2'


# ------------------------------------------------------------------ Patrick's second pass
def test_a_second_start_refuses_an_app_running_other_code(setup):
    """A running app with the same settings but other code (started before the code changed) is refused, not opened."""
    import http.server

    s = settings(setup)
    port = json.loads((setup / 'app.json').read_text())['port']

    class P(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            b = json.dumps({'app': 'pdfrem', 'root': config.ROOT, 'settings': s['sha'], 'code': 'older'}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = http.server.HTTPServer(('127.0.0.1', port), P)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        env = {k: v for k, v in os.environ.items() if k != 'VERAPDF'}
        r = subprocess.run(
            [sys.executable, 'app.py', '--config', str(setup / 'app.json'), '--no-browser'],
            cwd=HERE,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert (
            r.returncode != 0 and 'the running app is older than the code on disk: stop it and start again' in r.stderr
        )
    finally:
        srv.shutdown()


def test_the_panel_files_are_read_once_at_start(setup, monkeypatch):
    s = settings(setup)
    js = setup / 'panel.js'
    js.write_text('/* v1 */')
    monkeypatch.setitem(W.STATIC, 'panel.js', str(js))
    srv = W.make(dict(s, port=free_port()), [], code='c0ffee')
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        assert get(port, '/app/panel.js')[1] == b'/* v1 */'
        js.write_text('/* v2, written while the app runs */')
        assert get(port, '/app/panel.js')[1] == b'/* v1 */'  # the pages keep matching the running code
        assert json.loads(get(port, '/api/ping')[1])['code'] == 'c0ffee'
    finally:
        srv.shutdown()
        srv.server_close()


def test_code_fingerprint_covers_the_app_code():
    a = config.code_fingerprint()
    assert len(a) == 16 and a == config.code_fingerprint()
    assert set(config.CODE) == {'app.py', 'webapp', 'review', 'lib/titles.py', 'lib/glance.py'}


def test_panel_and_review_page_details():
    js, css, page = src('webapp/panel.js'), src('webapp/panel.css'), src('review/page.html')
    assert (
        js.count("return j.url ? 'Session open' : 'Opening the ") == 2
        and 'Waiting for you' not in js + src('webapp/home.js')
        and 'Ready to ship?</b>' not in js
    )  # the report's card says it
    assert (
        '[tabindex="-1"]:not(.hit):focus, [tabindex="-1"]:not(.hit):focus-visible { outline: none; }' in css
    )  # any app page, not .hit
    assert '.pp summary { cursor: pointer; font-size: 15px; color: var(--ink); }' in css
    assert (
        'placeholder="Your Name"' in page
        and '<h1 id="title" tabindex="-1">Work Order Review</h1>' in page
        and 'Back to the run page' in page
    )
    assert (
        "(j.steps || []).filter(s => s.state === 'done' || j.status !== 'running')" in js
    )  # the step running now is in the status line only
    assert ": done' + (s.time ? ', ' + esc(s.time) : '') : ': did not finish'" in js
    assert (
        'html { scroll-padding-top' not in page
        and 'main [id] { scroll-margin-top: calc(var(--top, 0px) + 8px); }' in page
    )


def test_the_report_review_section(tmp_path):
    import report_html as H

    ss = [
        {
            'id': '001',
            'from': 'ai',
            'status': 'applied',
            'reviewer': 'Kim',
            'date': '2026-10-28',
            'carried': 0,
            'since_start': 4,
            'changes': 2,
            'counts': {'approved': 5, 'changed': 2, 'rejected': 1, 'accepted_unreviewed': 3},
        },
        {
            'id': '002',
            'from': '001',
            'status': 'applied',
            'reviewer': 'sss',
            'date': '2026-10-29',
            'carried': 3,
            'since_start': 1,
            'changes': 2,
            'counts': {'approved': 9, 'rejected': 0, 'accepted_unreviewed': 2},
        },
    ]
    rec = {
        'review': {
            'session': '002',
            'sessions': ss,
            'run': '../runs/b/r',
            'decisions': [{'id': 'x', 'kind': 'retype', 'label': 'A', 'page': 2, 'status': 'approved'}],
        }
    }
    out = ''.join(H.review_card(str(tmp_path), rec))
    assert (
        '<p><strong>Session 2</strong> · sss · 2026-10-29 · 9 approved · 0 rejected · 2 accepted without review</p>'
        in out
    )
    assert (
        out.count('<td><span class="nowrap">2 <strong>(current)</strong></span></td>') == 1
        and '<td class="nowrap">3 from Session 1</td>' in out
    )
    assert (
        '<td class="nowrap">none</td>' in out and '<td class="nowrap">Session 1</td>' in out
    )  # From and Carried never wrap
    assert (
        '<details class="fold"><summary>Previous Sessions (1)</summary>' in out
        and '<td class="nowrap">October 28, 2026</td>' in out
    )
    assert out.index('Previous Sessions (1)') < out.index(
        '<td><span class="nowrap">1</span></td>'
    )  # session 1 only inside the fold
    assert (
        '<th scope="col">Notes</th>' in out
        and out.count('<td class="notes">none</td>') == 2
        and 'Session notes' not in out
    )  # no names, no notes
    assert 'From a terminal' not in out and 'review_workorder.py' not in out and 'Earlier sessions' not in out
    assert '<h2 id="rev-h">Review of the AI\'s Decisions</h2>' in out and '<summary>Approved: 1</summary>' in out
    assert '<th scope="col">Changed in the Session</th>' in out and '<th scope="col">Status, Set In</th>' in out
    assert 'accepted unreviewed' not in out and 'carried:' not in out
    assert H.counts_text({'approved': 1, 'accepted_unreviewed': 2}) == '1 approved, 2 accepted without review'
    assert (
        'details.fold summary { cursor: pointer; color: var(--ink); font-size: 15px; }' in H.CSS
        and '.strip:focus-visible' in H.CSS
    )
    assert '[tabindex="-1"]:focus { outline: none; }' in H.CSS
    assert S.summary_text({'id': '001', 'review': {'counts': {'accepted_unreviewed': 4}, 'changes': []}}).startswith(
        'Session 1 (summary only): 4 accepted without review'
    )


# ------------------------------------------------------------------ Patrick's third pass: capitalization
@pytest.mark.parametrize(
    's,want',
    [
        ("Review of the AI's decisions", "Review of the AI's Decisions"),
        ('Ready to ship? No', 'Ready to Ship? No'),
        ('Current result: session 5', 'Current Result: Session 5'),
        ('veraPDF (WCAG rules)', 'veraPDF (WCAG rules)'),
        ('Pages (optional)', 'Pages (optional)'),
        ('Sent to (optional)', 'Sent to (optional)'),
        ('Continue review (Session 2, open)', 'Continue Review (Session 2, open)'),
        ('Previous jobs (2)', 'Previous Jobs (2)'),
        ('Review again from session 4', 'Review Again from Session 4'),
        ("Start over from the AI's decisions", "Start Over from the AI's Decisions"),
        ('review.md of a run', 'review.md of a Run'),
        ('H1 and title', 'H1 and Title'),
        ('a word to', 'A Word To'),
        ('Pages with something listed (4)', 'Pages with Something Listed (4)'),
    ],
)
def test_title_case(s, want):
    from lib.titles import title_case

    assert title_case(s) == want


def test_the_same_title_case_rule_in_the_pages():
    """panel.js and page.html carry the same small-word list and skip rules as lib/titles.py."""
    from lib.titles import SMALL

    for f in ('webapp/panel.js', 'review/page.html'):
        t = src(f)
        assert (
            "const SMALL = new Set(['a', 'an', 'the', 'and', 'or', 'of', 'to', 'in', 'on', 'for', 'by', 'from', 'with', 'as']);"
            in t
        )  # 'as': #38
        assert '/[./_@\\d]/.test(core)' in t and 'edge = /[:?—]$/.test(x);' in t
        # words in parentheses are left as written (review 10 L2: pinned so the pages can't drift from lib/titles.py)
        assert 'const inside = depth > 0 || /^["\'*[`]*\\(/.test(x);' in t and 'if (inside) return x;' in t
        assert 'depth = Math.max(0, depth + (x.match(/\\(/g) || []).length - (x.match(/\\)/g) || []).length);' in t
    assert SMALL == {'a', 'an', 'the', 'and', 'or', 'of', 'to', 'in', 'on', 'for', 'by', 'from', 'with', 'as'}


def test_a_job_card_and_its_one_line_forms():
    js = src('webapp/panel.js')
    assert (
        'const head = tc(j.heading || j.action || j.title)' in js
    )  # card heading: "Processing: …" or the action, Title Case
    assert (
        "return /^(done|pinned|discarded|Ready)\\b/.test(r) ? cap(r) : 'Done: ' + r;" in js
    )  # status line: "Done: Session 5 applied (…)", "Ready for review (…)"
    assert (
        "'<li>' + esc(cap(j.title))" in js and '<b>Last Job:' not in js
    )  # the last finished job is in "Previous Jobs" too


# ------------------------------------------------------------------ Patrick's fourth pass
def test_discard_open_marks_the_session_abandoned_and_keeps_it(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    with pytest.raises(S.Refused, match='no session is open'):
        S.discard_open(R)
    S.save_session(R, {'id': '002', 'status': 'open', 'started': '2026-10-29T10:00:00'})
    S.save(S.P(R)['draft'], {'reviewer': 'Kim', 'decisions': {'x': {'status': 'approved'}}})
    before = sha(os.path.join(R, 'record.json'))
    assert S.discard_open(R, say=lambda *a: None) == ['002']
    s = S.session(R, '002')
    assert (
        s['status'] == 'abandoned' and s['abandoned'] and s['draft']['decisions'] == {'x': {'status': 'approved'}}
    )  # kept, not deleted
    assert (
        not os.path.exists(S.P(R)['draft']) and sha(os.path.join(R, 'record.json')) == before
    )  # the result is unchanged


def test_discard_open_from_the_command_line(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    S.save_session(R, {'id': '002', 'status': 'open', 'started': '2026-10-29T10:00:00'})
    r = subprocess.run(
        [sys.executable, 'review_workorder.py', R, '--discard-open'],
        cwd=HERE,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (
        r.returncode == 0
        and 'discarded: session 2' in r.stdout
        and 'is unchanged' in r.stdout
        and S.session(R, '002')['status'] == 'abandoned'
    )
    r = subprocess.run(
        [sys.executable, 'review_workorder.py', R, '--discard-open'],
        cwd=HERE,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode != 0 and 'refused: no session is open' in r.stderr


def test_the_discard_route(app):
    port, t, R = app['port'], app['t'], app['R']
    s = config.load(str(t / 'app.json'), environ={})
    st, b = post(port, '/api/run/book/r1/discard')
    assert st == 409 and b['error'] == 'no session is open'
    ses(str(R), '002', 'open', started='2026-10-29T10:00:00')
    j = fake(t, s, 'book/r1', 30)
    jobs.update(s['jobs'], j['id'], kind='review', counted=False)  # its review page is open
    assert wait(lambda: (jobs.load(s['jobs'], j['id']) or {}).get('child_pid'), 20)
    st, b = post(port, '/api/run/book/r1/discard')
    assert (
        st == 409 and b['error'] == 'The review page is open: select "Stop reviewing" first, then "Discard Session 2."'
    )
    (R / 'reviews' / 'review.json').write_text('{}')  # past Finish
    st, b = post(port, '/api/run/book/r1/discard')
    assert (
        st == 409
        and b['error'] == 'This review is past "Finish review" and is being applied: it can\'t be discarded now.'
    )
    os.killpg(jobs.load(s['jobs'], j['id'])['pgid'], signal.SIGKILL)
    (R / 'reviews' / 'review.json').unlink()
    assert wait(lambda: jobs.load(s['jobs'], j['id'])['status'] != 'running', 20)
    st, b = post(port, '/api/run/book/r1/discard')
    assert st == 202 and b['job']['kind'] == 'discard' and b['job']['what'] == 'Discard session 2'
    assert jobs.load(s['jobs'], b['job']['id'])['argv'][1:] == ['review_workorder.py', str(R), '--discard-open']


def test_fourth_pass_details():
    import report_html as H

    js, css = src('webapp/panel.js'), src('webapp/panel.css')
    assert (
        'Its choices are kept in "Session History" as abandoned; the current result (' in js
        and "esc('Discard ' + cap(s.open.label))" in js
    )
    assert (
        "'The review page is closed. ' + open + ' stays open. Select \"Continue review\" to pick up where you left off.'"
        in js
    )
    assert "if (!miss.length) return '';" in js and 'previous result' in js and 'earlier result' not in js
    assert (
        'body:has(#pdfrem-version) .replaced { display: none; }' in css and '#pp-vreview { margin-left: 12px; }' in css
    )
    assert 'body:has(#pdfrem-panel) .edits, body:has(#pdfrem-panel) .linked { display: none; }' in css  # #146
    rec = {
        'review': {
            'session': '001',
            'sessions': [
                {
                    'id': '001',
                    'from': 'ai',
                    'status': 'applied',
                    'reviewer': 'K',
                    'date': '2026-10-29',
                    'counts': {'approved': 1},
                }
            ],
            'decisions': [{'id': 'x', 'kind': 'retype', 'label': 'A', 'page': 2, 'status': 'approved'}],
        }
    }
    out = ''.join(H.review_card('/tmp', rec))
    assert (
        '<hr class="thin"><h3 class="rev-sub">Decisions in This Session</h3>' in out and '<p>1 approved</p>' not in out
    )


# ------------------------------------------------------------------ Patrick's fifth pass
def test_messages_can_be_dismissed_and_are_neutral():
    js, css = src('webapp/panel.js'), src('webapp/panel.css')
    assert (
        '<button type="button" class="pp-x" data-act="dismiss" aria-label="Dismiss message">' in js
        and '<span aria-hidden="true">×</span></button>' in js
    )
    assert "if (act === 'dismiss') { msg(''); $('pp-h').focus(); return; }" in js  # focus to the Run Actions heading
    assert js.index("if (act === 'dismiss')") < js.index(
        "msg('');                                                       // any other panel button"
    )
    assert '<div id="pp-msg" class="pp-msg" tabindex="-1" hidden></div>' in js and '<p id="pp-msg"' not in js
    assert (
        '#pdfrem-panel > .pp {' not in css and 'border-left: 6px solid var(--accent)' not in css
    )  # Run Actions: the thin border only
    assert (
        '.pp .pp-msg.pp-okmsg { border: 1px solid var(--edge); background: var(--panel); }' in css
    )  # a message: neutral
    assert '.pp .pp-msg { border-left: 4px solid var(--reject);' in css  # an error keeps its red
    assert '.pp .pp-warn { border-left: 4px solid var(--change);' in css  # Setup keeps its orange
    assert '.pp .pp-msg:not([hidden]) { display: flex;' in css  # hidden still hides it


# ------------------------------------------------------------------ the VoiceOver pass in Safari
def test_no_dismiss_or_close_button_has_an_unlabeled_glyph():
    import re

    for f in ('webapp/panel.js', 'review/page.html', 'webapp/server.py', 'report_html.py'):
        t = src(f)
        for m in re.finditer(r'<button[^>]*>(.*?)</button>', t):
            if '×' in m.group(1):  # the glyph, if any, only inside aria-hidden
                assert 'aria-label="' in m.group(0) and re.fullmatch(
                    r'<span aria-hidden="true">×</span>', m.group(1)
                ), (f, m.group(0))
    assert (
        'aria-label="Dismiss message">\' +\n                       \'<span aria-hidden="true">×</span></button>\''
        in src('webapp/panel.js')
    )
    assert 'aria-label="Close Sections"><span aria-hidden="true">×</span></button>' in src('review/page.html')


def test_in_page_link_targets_take_focus():
    import report_html as H

    assert (
        '<main id="main" tabindex="-1">' in src('report_html.py')
        and src('report_html.py').count('<main id="main" tabindex="-1">') == 2
    )
    assert "clearHit(); el.setAttribute('tabindex', '-1'); el.classList.add('hit');" in src(
        'report_html.py'
    ) and "? 'start' : 'center'}); el.focus({preventScroll: true});" in src('report_html.py')
    js, page, srv = src('webapp/panel.js'), src('review/page.html'), src('webapp/server.py')
    assert (
        "if (!t.hasAttribute('tabindex')) t.setAttribute('tabindex', '-1');\n  t.scrollIntoView(); t.focus({ preventScroll: true });"
        in js
    )
    assert 'if (e.defaultPrevented || e.button) return;' in js  # review.html's own handler goes first
    # by id, not querySelector: card ids hold ':' and spaces ("#card-retype:1154 0" is not a valid selector)
    assert (
        "const id = a.getAttribute('href').slice(1); turnTo(id);" in page
        and 'const t = document.getElementById(id);' in page
        and 'goTo(t);' in page
    )
    assert "goTo(document.getElementById('card-' + t.id));" in page
    assert '[tabindex="-1"]:focus, [tabindex="-1"]:focus-visible { outline: none; }' in page
    assert (
        srv.count('<main id="main" tabindex="-1">') == 5
        and '{PANEL_HEAD}' in srv
        and 'PANEL_HEAD = \'<link rel="stylesheet" href="/app/panel.css">\\n<script src="/app/panel.js"></script>\\n\''
        in srv
    )  # 15: in the head


def test_finish_not_yet_is_200_with_needs(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    from review import core

    p = S.P(R)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': core.build_items(ai, dg),
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True},
        },
    )
    S.save(os.path.join(p['dir'], 'workorder.ai.json'), ai)
    th = serving(lambda port: RS.serve(p['dir'], '2026-10-30', port, open_browser=False))
    port = th.port
    assert wait(lambda: get(port, '/')[0] == 200, 10)

    def fin(body):
        st, b, _ = get(
            port, '/finish', method='POST', headers={'Content-Type': 'application/json'}, body=json.dumps(body)
        )
        return st, json.loads(b)

    st, b = fin({'reviewer': 'Kim', 'decisions': {}, 'additions': []})
    assert st == 200 and b['finished'] is False and b['needs'] == 'unreviewed' and b['unreviewed']
    st, b = fin({'reviewer': 'Kim', 'decisions': ALL, 'additions': []})
    assert st == 200 and b['finished'] is False and b['needs'] == 'gaps' and b['gaps']
    st, b = fin(
        {'reviewer': 'Kim', 'decisions': ALL, 'additions': [], 'gaps_ack': {g['id']: 'later' for g in b['gaps']}}
    )
    assert st == 200 and b['finished'] is True
    th.join(5)
    page = src('review/page.html')
    assert "if (s === 200 && b.needs === 'unreviewed')" in page and "if (s === 200 && b.needs === 'gaps')" in page
    assert (
        's === 409' not in page.split('finBtn.addEventListener')[1]
    )  # Finish handles no 409 (only auto-save does, silently)
    assert '<h2 id="gapTitle" tabindex="-1">' in page and "document.getElementById('gapTitle').focus();" in page
    assert 'aria-describedby="gapCtx"' in page and 'id="gapErr" role="alert"' in page


# ------------------------------------------------------------------ review 08
def test_the_landing_highlight_keeps_its_outline_and_the_page_map_is_unchanged():
    import re, report_html as H

    css = src('webapp/panel.css')
    assert (
        '.hit, .hit:focus { outline: 2px solid var(--accent); outline-offset: 1px; }' in H.CSS
    )  # 2 px, kept while focused
    # nothing in either stylesheet removes .hit's outline: every no-outline rule for script-focused targets excludes .hit
    for sheet in (H.CSS, css):
        for rule in re.findall(r'[^{}]*\[tabindex="-1"\][^{}]*\{[^}]*outline:\s*none[^}]*\}', sheet):
            sel = rule.split('{')[0]
            assert ':not(.hit)' in sel or sheet is H.CSS, rule  # panel.css: must exclude .hit
    # in the report the no-outline rule comes before .hit, so .hit:focus wins there too (equal specificity, later rule)
    assert H.CSS.index('[tabindex="-1"]:focus { outline: none; }') < H.CSS.index('.hit, .hit:focus {')
    # the page map is exactly as it was: its own rules, and land() never marks a cell
    for rule in (
        '.cell.active { outline: 2px dotted var(--ink); outline-offset: 1px; }',
        '.cell.pinned { outline: 2px solid var(--accent); outline-offset: 2px; }',
        '.strip:focus { outline: none; } .strip:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }',
    ):
        assert rule in H.CSS
    assert "if (el.classList.contains('cell')) { clearHit(); goPage(el); } else land(el);" in src('report_html.py')


@pytest.mark.parametrize('flag', [['--apply'], ['--pin'], ['--sessions'], ['--replay-to', '/tmp/x']])
def test_discard_open_is_refused_with_another_action(tmp_path, flag):
    R, rec, ai, dg = run_folder(tmp_path)
    S.save_session(R, {'id': '002', 'status': 'open', 'started': '2026-10-30T10:00:00'})
    r = subprocess.run(
        [sys.executable, 'review_workorder.py', R, '--discard-open'] + flag,
        cwd=HERE,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (
        r.returncode != 0
        and f'--discard-open goes on its own (or with --reopen --from), not with {flag[0]}' in r.stderr
    )
    assert S.session(R, '002')['status'] == 'open'  # nothing was done


def test_review_08_small_items():
    import report_html as H

    assert "try { id = decodeURIComponent(a.getAttribute('href').slice(1)); } catch (err) { return; }" in src(
        'webapp/panel.js'
    )
    rec = {
        'review': {
            'session': '001',
            'sessions': [{'id': '001', 'from': 'ai', 'status': 'applied', 'reviewer': 'K', 'date': '2026-10-30'}],
        }
    }
    out = ''.join(H.review_card('/tmp', rec))
    assert '<p><strong>Session 1</strong> · K · 2026-10-30 · counts not recorded</p>' in out and '0 approved' not in out


# ------------------------------------------------------------------ CodeQL on PR #46
def test_csp_finds_a_script_closed_with_a_space_and_never_hangs():
    import base64, hashlib, time

    body = '\nif (a < b && c > d) { x = "</p>"; }\n'
    h = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
    assert (
        W.csp(f'<p>x</p><script>{body}</script >tail') == f"frame-ancestors 'none'; script-src 'self' 'sha256-{h}'"
    )  # "</script >"
    assert W.csp(f'<SCRIPT>{body}</SCRIPT>') == f"frame-ancestors 'none'; script-src 'self' 'sha256-{h}'"
    assert (
        W.csp('<script type="application/json">{}</script><script src="/app/panel.js"></script>')
        == "frame-ancestors 'none'; script-src 'self'"
    )
    t = time.thread_time()
    W.csp('<script ' * 50000)
    W.csp('<body ' * 50000)
    W.with_panel('<body ' * 50000, 'r')
    assert (
        time.thread_time() - t < 2
    )  # linear: no polynomial regex left (its own work, whatever else the computer does)


def test_after_body_finds_the_tag_without_a_regex():
    assert W.after_body('<html><BODY class="x">t', '[B]') == '<html><BODY class="x">[B]t'
    assert W.after_body('<html>no body', '[B]') == '[B]<html>no body'
    made = [ast.unparse(n) for n in ast.walk(ast.parse(src('webapp/server.py'))) if isinstance(n, ast.Call)]
    patterns = [call for call in made if call.startswith('re.')]
    assert patterns and not [call for call in patterns if '<body' in call]
    for name, text in pipesrc.under('webapp').items():
        assert 'SCRIPT' not in text or 'SCRIPT = re.compile' not in ast.unparse(pipesrc.parsed(text)), name


def test_paths_are_checked_where_they_are_used(setup):
    s = settings(setup)
    os.makedirs(os.path.join(s['jobs'], 'jobs'), exist_ok=True)
    open(os.path.join(s['jobs'], 'secret.json'), 'w').write('{"x": 1}')
    assert jobs.load(s['jobs'], '../secret') is None and jobs.read_log(s['jobs'], '../secret') == ('', 0)
    srv = flat('webapp/server.py')
    for line in (
        'rp = os.path.realpath(p) # only files inside the runs folder',
        'if not rp.startswith(RUNS + os.sep) or not os.path.isfile(rp)',
        'return B if B.startswith(BB + os.sep)',
        'if p.startswith(base + os.sep) and os.path.isfile(p): out[n] = p',
        'if rec.startswith(base + os.sep):',
    ):
        assert line in srv, line
    assert "p = config.entry(folder(J), f'{jid}.json')" in src('webapp/jobs.py')


def test_no_request_string_is_joined_onto_a_path():
    """CodeQL (PR #46): each request segment only picks an entry from the real folder's listing (config.entry); the
    folders the handlers open, list or test are built from names on disk only."""
    srv, code = src('webapp/server.py'), plain('webapp/server.py')
    for gone in ('os.path.join(runs, *segs', 'rest[2]))', 'os.path.join(BB, segs[0])', 'if os.path.isdir(d) else None'):
        assert gone not in code, gone
    for fn in ('def find_run', 'def version_dir', 'def batch_dir'):
        assert 'config.entry(' in srv[srv.index(fn) : srv.index('\ndef ', srv.index(fn) + 1)], fn
    assert 'd, sid = version_dir(R, rest[2]), rest[2]' in srv and "B = batch_dir(s['runs'], segs[0])" in srv


def test_entry_picks_only_a_listed_name(tmp_path):
    (tmp_path / 'runs' / 'a').mkdir(parents=True)
    (tmp_path / 'secret').write_text('x')
    R = str(tmp_path / 'runs')
    assert config.entry(R, 'a') == os.path.join(R, 'a')
    for bad in ('..', '.', '../secret', 'a/', 'A', '', 'nope'):
        assert config.entry(R, bad) is None, bad
    assert config.entry(str(tmp_path / 'missing'), 'a') is None


def test_a_version_folder_outside_versions_is_refused(app):
    R = app['R']
    os.makedirs(R / 'reviews' / 'versions' / '001', exist_ok=True)
    assert get(app['port'], '/run/book/r1/reviews/versions/001/review.md')[0] == 200
    for bad in (
        '/run/book/r1/reviews/versions/%2e%2e/review.md',
        '/run/book/r1/reviews/versions/..%2f..%2fr1/review.md',
        '/run/book/r1/reviews/versions/nope/review.md',
    ):
        assert get(app['port'], bad)[0] == 404, bad
    os.symlink(app['t'] / 'outside', R / 'reviews' / 'versions' / 'out')  # a version folder that is a symlink out
    assert get(app['port'], '/run/book/r1/reviews/versions/out/review.html')[0] == 404


def test_ocr_page_and_notes_box_wording():
    """Patrick's pass on sojourners (handoff 07–08): Finish OCR review on the OCR-only page goes straight back to the run page
    (after=ocr, the report already updated); Close without a verdict on both; a session's recorded notes open in a pop-up box
    (not a fold) that closes with × or Escape and gives focus back; no side-list entry for This Session."""
    js, page = src('webapp/panel.js'), src('review/page.html')
    assert (
        "'Finish OCR review' : 'Record verdict'" in page
        and "location.assign(RETURN_TO.split('?')[0] + '?after=ocr')" in page
    )
    assert (
        "q.get('after') === 'ocr' ? 'ocr'" in js
        and 'Close without a verdict' in js
        and 'Close without a verdict' in page
    )
    assert (
        'close the ocr review' not in (js + page).lower()
        and 'Name and Notes' not in page
        and 'placeholder="Where you stopped' not in page
    )
    assert (
        'Session Notes (optional)' in page
        and 'resize: vertical' in page
        and 'Sent to (optional)' in page
        and 'Current Verdict:' in page
    )
    assert 'Ready to ship? ' not in page and "' OCR text approved: '" in page
    assert 'data-act="notes"' in js and '<details id="pp-notes-' not in js
    for code in (js, src('review/scorecard.js')):  # the same box in the panel and in review.html
        assert "e.key === 'Escape'" in code and '.focus()' in code and 'pointerdown' in code
        assert (
            '✥' not in code and 'nmove' not in code and 'ArrowLeft: [-1, 0]' not in code
        )  # no move handle or arrow-key moving (handoff 09)


def test_the_pages_name_no_files_or_commands():
    """Handoff 09: the app's pages are for library staff (CLAUDE.md): no folder paths or file names on the run page, the
    review page or review.html's pending-apply note; the one command a person needs (starting the app) comes with what it
    does and where to type it. Session History newest first, "Session 1" capitalized; the OCR row says only the verdict."""
    import report_html as H

    js, page = src('webapp/panel.js'), src('review/page.html')
    for s in (
        'reviews/versions/ai/',
        'reviews/sessions/',
        'Start it from pipeline/',
        'start it with python3 app.py',
        'Jobs for This Run',
        'The review page has the same OCR Text section',
    ):
        assert s not in js, s
    assert (
        "open a terminal in the project\\'s pipeline folder and type python3 app.py; this page then works again." in js
    )
    assert (
        "OCR Text: ' + esc(tc(s.ocr.changed ? 'not reviewed' : s.ocr.left ? s.ocr.name || 'not completed' : s.ocr.verdict || 'not reviewed'))"
        in js
        and 'Number(b.id) - Number(a.id)' in js
    )
    for s in ('workorder.json', 'review.json and review.md', 'editorial decision', 'This Session</h2>', '(Optional)'):
        assert s not in page, s
    assert (
        "' The text is shown as OCR read it. Where the finished PDF holds other text, that text is shown first: it is what an approval covers. '"
        in page
    )  # #210: corrected
    assert 'Approval of every page that requires it is one of the conditions for <b>Ready to Ship?</b>' in page
    assert (
        "'A correction takes the place of the OCR\\'s words in the PDF\\'s text, and the page image stays as it is. '"
        in page
    )  # #215: written into the OCR text
    ss = [
        {
            'id': f'00{i}',
            'from': 'ai' if i == 1 else f'00{i - 1}',
            'status': 'applied',
            'reviewer': 'K',
            'date': '2026-10-31',
            'counts': {},
        }
        for i in (1, 2, 3)
    ]
    out = ''.join(
        H.review_card(
            '.',
            {
                'review': {
                    'session': '003',
                    'sessions': ss,
                    'pending': {'status': 'finished', 'session': '004', 'reviewer': 'K'},
                }
            },
        )
    )
    assert 'review_workorder.py' not in out and 'select "Apply Session 4."' in out
    assert out.index('<span class="nowrap">2</span>') < out.index(
        '<span class="nowrap">1</span>'
    )  # Previous Sessions: newest first
    assert '<td class="nowrap">Session 2</td>' in out


def test_ocr_refusals_have_a_page_wording():
    """The review server shows each OCR refusal in plain words; review_ocr.py keeps its own wording (with --reads)."""
    from review import ocr as O
    import pytest as P

    it = {
        'original': {'pages': 3},
        'ocr': {'pages_with_ocr_text': [1]},
        'cjk_probe': {'cjk_pages': [1]},
        'settings': {'OCR_LANG': 'jpn'},
    }
    cases = [
        (
            {'verdict': 'approved', 'reviewer': 'K', 'reason': 'r'},
            '--reads',
            'to approve them, tick "I can read Japanese."',
        ),
        (
            {'verdict': 'approved', 'reviewer': 'K', 'reason': 'a | b', 'reads': ['Japanese']},
            "review.md's table",
            'The reason can\'t contain the character "|"',
        ),
        (
            {'verdict': 'approved', 'reviewer': 'K', 'reason': '[x](y)', 'reads': ['Japanese']},
            'review.html',
            'Put a space between them.',
        ),
        (
            {'verdict': 'approved', 'reviewer': 'K', 'reason': 'r', 'reads': ['Japanese'], 'pages': 'p3'},
            'for example',
            'ex. 381-386',
        ),
        (
            {'verdict': 'not approved', 'reviewer': '', 'reason': 'r'},
            'is needed',
            'Enter your name as the reviewer first.',
        ),
    ]
    for fields, terminal, page in cases:
        with P.raises(ValueError) as e:
            O.check(fields, it, 3)
        assert terminal in str(e.value) and page in e.value.page
        for word in ('review.md', 'review.html', '--reads', 'review_ocr.py', '.json'):
            assert word not in e.value.page


def test_review_10_plain_messages_from_python():
    """Review 10 L1: text built in Python that the pages show is in plain words: the lock (who or what, since when, no
    process id), a refused pin (no command: that is in the job's log), an error in the app (no log path), the 403."""
    from webapp import jobs as Jb, runs as Rn, server as W
    from review import sessions as S

    assert (
        Jb.lock_words('reopen', '2026-10-31T14:02:11')
        == "Someone is already reviewing this run (since 2:02 PM). Try again when they're done."
    )
    assert (
        Jb.lock_words('apply', '2026-10-31T14:02:11')
        == "This run is being applied (since 2:02 PM). Try again when it's done."
    )
    refused = {'status': 'failed', 'outcome': 'refused: the kept digest cannot be read …: ' + S.FALLBACK}
    assert Rn.reason(refused) == S.FALLBACK_PAGE and 'python3' not in S.FALLBACK_PAGE and '--replay-to' in S.FALLBACK
    assert 'server.log' not in W.ERROR_500 and 'runs/' not in W.ERROR_500
    srv = src('review/server.py')
    assert pipesrc.holding('the terminal printed') == []
    assert 'timeout = 30' in srv  # review 10 L3: a stalled request gives up
    assert 'Another review of this run is running' not in src('webapp/panel.js') and 'esc(s.lock.words)' in src(
        'webapp/panel.js'
    )


def test_review_10_boxes_and_report_wording():
    """Patrick's pass on review 10: one notes box per session (several open, the front one by z-index, Escape closes the box
    with focus); the notepad (the same note as the Session Notes box, minimize and restore); Hide/Show header with
    aria-expanded, kept in the browser; the report's work-order line "no (N decisions not reviewed)"."""
    import report_html as H

    js, page, rh = src('webapp/panel.js'), src('review/page.html'), src('report_html.py')
    assert "const id = 'pp-notes-box-' + key;" in js and 'd.style.zIndex = ++notesTop' in js
    assert 'boxes[key] || (boxes[key] = make(key))' in src('review/scorecard.js') and 'data-session=' in rh
    assert (
        'id="notepad"' in page
        and 'id="npadMin"' in page
        and 'id="npadRestore"' in page
        and '(box === sNotes ? padNotes : sNotes).value = box.value' in page
    )
    assert (
        'id="hideHdr"' in page
        and 'id="showHdr"' in page
        and "localStorage.setItem('review:header'" in page
        and "setAttribute('aria-expanded', String(shown))" in page
    )
    assert (
        'overscroll-behavior: contain; font-size: 14px' in page
        and 'Current result (' not in page
        and 'Show "Not Reviewed"' in page
    )
    assert (
        'OCR Text Approved:' not in page
        and 'Record: Previous Verdicts (' in page
        and 'I can read ' in page
        and pipesrc.holding('final sign-off') == []
    )
    from lib import glance as G  # one wording from 2026-10-31: glance writes it

    rv = {'reviewer': 'Kim', 'date': '2026-10-30', 'method': 'page', 'counts': {'accepted_unreviewed': 205}}
    g = G.glance({'review': {'workorder': rv}}, None, {}, [], sections=[])
    assert g['ship'][0]['text'] == 'Not Approved (205 decisions not reviewed; reviewed by Kim on October 30, 2026)'
    assert (
        G.glance({}, None, {}, [], sections=[])['ship'][0]['text'] == 'Not Approved (applied without a review)'
    )  # review 12 L2
    assert 'ship_words' not in rh


def test_auto_save_and_the_finish_check():
    """Handoff 13 (#48, the smaller part): no Save button; every change is saved about half a second after it is made
    (POST /keep), and at once when the focus leaves its card (#79), one save at a time, an edit made meanwhile carried by
    the next save; the status line is not announced, a failed save is (role="alert"); the Finish dialog runs the check
    first and links each choice it would drop to its card."""
    from review import core

    page, srv = src('review/page.html'), src('review/server.py')
    assert 'id="save"' not in page and 'id="saveState"' in page and 'All changes saved' in page and 'Saving…' in page
    assert (
        'id="saveAlert" role="alert"' in page and 'id="saveState" class="save-state"' in page
    )  # the state itself: no live region
    assert 'saveTimer = setTimeout(saveNow, 500)' in page and 'if (saving || finished) return;' in page
    assert (
        'if (dirty && saveTimer) saveNow();' in page.split("onCards('focusout'")[1][:200]
    )  # #79: leaving a card saves now
    assert (
        'Date.now() - lastInput < 1000' in page and 'setTimeout(settle, 1100)' in page
    )  # #79: the typing wait, the two in step
    assert (
        'if (dirty && !finished) { clearTimeout(saveTimer); saveTimer = setTimeout(saveNow, 300); }' in page
    )  # an edit made while saving: next, one timer
    assert 'else if (s === 409) ok = true;' in page and 'keepalive: true' in page
    assert "await post('/save')" in page.split('async function askFinish')[1][:600] and 'data-card=' in page
    assert (
        'probs, gaps = checked()' in srv and "'needs': 'invalid'" in srv
    )  # #48: each card's problems (test_review_problems.py)
    items = [
        {'id': 'document:lang', 'loc': ['document', 'lang'], 'ai': 'en'},
        {'id': 'document:title', 'loc': ['document', 'title'], 'ai': 'T'},
        {'id': 'rolemap:Heading 1', 'loc': ['rolemap', 'Heading 1'], 'ai': 'H1'},
        {'id': 'rolemap:Body', 'loc': ['rolemap', 'Body'], 'ai': 'P'},
    ]
    assert (
        core.card_of(items, {'where': 'document.lang', 'item': 'english', 'why': 'not a BCP 47 language tag'})
        == 'document:lang'
    )
    assert (
        core.card_of(items, {'where': 'rolemap', 'item': {'Body': 'Q'}, 'why': 'target not allowed'}) == 'rolemap:Body'
    )
    assert core.card_of(items, {'where': 'toc', 'item': {}, 'why': 'no such style'}) is None


def test_handoff_13_small_changes():
    """The OCR section's helper lines name buttons, choices and sections in semi-bold, without quotes, and the choices
    themselves are normal weight; the status line's "OCR Text" is plain text; the heading shows the book's own file name;
    review 12's L1 (quotes in the Discard refusal), L3 (no expando on the notes box)."""
    page, rh, rn = src('review/page.html'), src('review/scorecard.js'), src('webapp/runs.py')
    assert (
        '<b>Approved</b> counts for the pages you name, or for every page when <b>Pages</b> is empty.' in page
        and 'This part of <b>Ready to Ship?</b> passes once every page' in page
        and 'needed for <b>Approved</b> and <b>Not Approved</b>' in page
    )
    assert '<b>Approved</b> needs this box' in page and 'white-space: nowrap; font-weight: 600; }' not in page
    assert 'id="hdrOcrLink"' not in page and "if original: data['book'] = original" in flat('review/server.py')
    assert 'select "Stop reviewing" first, then "' in rn and 'd.opener' not in rh and 'openers = new WeakMap()' in rh


def test_last_polish():
    """Patrick's last pass: the save status right of Finish review in a fixed width; session names on one line up to 40
    characters, longer ones wrapping at spaces in a 26em column (never cut with "…"); a check mark for a met "Ready to
    Ship?" condition, hidden from screen readers; "Type" for the decision tables' column."""
    import report_html as H

    page, js, css = src('review/page.html'), src('webapp/panel.js'), src('webapp/panel.css')
    assert (
        page.index('id="finish"') < page.index('id="saveState"')
        and 'display: inline-block; width: 9.5em;' in page
        and '.save-state[hidden]' in page
    )
    assert (
        "([...r.name].length > 40 ? ' pp-long' : '')" in js
        and '.pp .pp-name.pp-long { white-space: normal; width: 26em;' in css
    )
    assert (
        'ellipsis' not in H.CSS + css
        and '.sname.long { white-space: normal; width: 26em; max-width: 26em; overflow-wrap: break-word; }' in H.CSS
    )
    ss = [
        {'id': '001', 'from': 'ai', 'status': 'applied', 'reviewer': 'K', 'date': 'D', 'counts': {}, 'name': 'x' * 40},
        {
            'id': '002',
            'from': '001',
            'status': 'applied',
            'reviewer': 'K',
            'date': 'D',
            'counts': {},
            'name': 'a name ' * 6,
        },
    ]
    out = ''.join(
        H.review_card(
            '.',
            {
                'review': {
                    'session': '002',
                    'sessions': ss,
                    'decisions': [{'id': 'x', 'kind': 'retype', 'label': 'A', 'page': 2, 'status': 'approved'}],
                }
            },
        )
    )
    assert '<span class="sname">' + 'x' * 40 + '</span>' in out and '<span class="sname long">a name a name' in out
    assert '<th scope="col">Type</th>' in out and '<th scope="col">Kind</th>' not in out
    assert '<li class="met"><span class="mark" aria-hidden="true">✓</span>' in src('report_html.py')


REVIEW_DOCS = [
    '../docs/' + f
    for f in sorted(os.listdir(os.path.join(HERE, '../docs')))
    if f.startswith('review-') and f != 'review-and-ship.md'
]


def doc_anchors(md):
    """The #anchors the docs site gives a page's headings (lowercase, punctuation dropped, spaces to -; a repeat gets -1)."""
    out, seen, fence = [], {}, False
    for ln in src(md).split('\n'):
        if ln.startswith('```'):
            fence = not fence
        m = None if fence else re.match(r'#{1,6} (.*)$', ln)
        if m:
            a = re.sub(r'[^\w\- ]', '', m.group(1).strip().lower()).replace(' ', '-')
            out.append('%s-%d' % (a, seen[a]) if a in seen else a)
            seen[a] = seen.get(a, 0) + 1
    return out


def test_links_to_the_docs_site_land_on_a_section():
    """Every link from the pages to the docs site names a page in docs/ and a heading on it (#115 split the long pages,
    and a static site can't redirect an anchor). The review page's "How to fix it by hand" is pinned to its new page."""
    site = re.compile(r'https://pdf-accessibility-remediation\.github\.io/([\w-]+)\.html(?:#([\w-]+))?')
    found = []
    for d in ('.', 'lib', 'review', 'webapp'):
        for f in sorted(os.listdir(os.path.join(HERE, d))):
            if f.endswith(('.py', '.html', '.js', '.sh')):
                found += [(d + '/' + f,) + m.groups() for m in site.finditer(src(d + '/' + f))]
    assert ('review/page.html', 'review-reading-order', 'fixing-the-reading-order-by-hand') in found
    for where, page, anchor in found:
        assert os.path.exists(os.path.join(HERE, '../docs', page + '.md')), (where, page)
        assert anchor is None or anchor in doc_anchors('../docs/' + page + '.md'), (where, page, anchor)


def test_review_14_and_the_last_pass():
    """Review 14: gaps in the Finish dialog with their Add links, and a count beside the save status (L1); no Save
    button named anywhere (L2); leaving with unsaved changes asks first, and the last edits go as the page closes when a
    save is waiting or in flight (L3). Patrick's pass: the check mark in the text's colour; "OCR Text" naming the page."""
    import report_html as H

    page, js = src('review/page.html'), src('webapp/panel.js')
    assert (
        'gp.map(g => gapHtml(g) + addLink(g))' in page
        and 'id="checkLine" class="check-line" role="status"' in page
        and 'gotCheck(b, at)' in page
    )
    assert (
        'if (ad) { e.preventDefault(); toAdd = [ad.dataset.addKind, ad.dataset.addTarget]; dlg.close(); return; }'
        in page
    )
    assert pipesrc.holding('after each Save') == pipesrc.holding('(Save, Keep') == [] and not any(
        'Save message' in src(f) or 'Save does not know' in src(f) for f in REVIEW_DOCS
    )
    assert "const unsaved = () => (dirty || saving) && !finished && DATA.mode !== 'ocr';" in page
    assert (
        "addEventListener('beforeunload', e => { if (unsaved())" in page and 'if (body.length > 60000) return;' in page
    )
    assert '64 KiB' in src('../docs/review-page.md')
    assert (
        '.ship li .mark { position: absolute; left: -20px; top: 0; width: 20px; height: 1.5em; display: flex; align-items: center; justify-content: center; color: var(--ink); }'
        in H.CSS
    )
    assert 'padding: 9px 14px 11px' in H.CSS
    assert 'OCR review page' not in js and 'Open the OCR text review page' in js and 'OCR review page' not in page


def test_the_ready_to_ship_card_and_select():
    """The pre-PR pass: the card's marks in one centred column (a bullet, or a check when satisfied), its four
    requirements' names (one table, the card and review.md), and "Select", not "press", in the app's messages."""
    import report_html as H
    from lib import glance as G  # the four requirements' names (2026-10-31)

    assert G.SHIP_NAMES == {
        'Work order approved on the review page': 'Work Order Approval',
        'OCR text approved': 'OCR Text Approval',
        'Safety checks': 'Safety Checks',
        'Language tags': 'Language Tags',
        'Accessibility evaluation': 'Accessibility Evaluation',
    }
    rh = src('report_html.py')
    # #223 B2: the card lists the requirements met, each with its check mark; one still missing is a "To-Do" step
    assert (
        '<ul role="list" class="metline">' in rh
        and '<li class="met"><span class="mark" aria-hidden="true">✓</span>' in rh
    )
    assert '<ul class="steps" role="list">' in rh
    for f in ('webapp/panel.js', 'review/page.html'):
        assert 'press "' not in src(f) and 'and press ' not in src(f), f
    assert pipesrc.holding('press "') == pipesrc.holding('and press ') == []
    assert 'stays open. Select "Continue review" to pick up where you left off.' in src('webapp/panel.js')


def test_the_review_page_names_no_report_file():
    """For library staff the page says "the report", never the file name (review 10); the reading-order cards included."""
    page = src('review/page.html')
    assert 'review.md' not in page and 'the report lists the moves the pipeline actually makes' in page
    assert 'press Save' not in page and 'and Save to' not in page  # no Save button: previews follow the auto-save
    assert 'refreshMoves(b.move_previews)' in page


def test_the_panel_is_replaced_only_when_its_html_changed():
    """Patrick, 2026-11-01: while a review is open, the run page polled every second and rebuilt the whole panel whenever the
    API's data differed (the review page saving a session's notes changes it), swapping the buttons under the mouse and
    losing any selection. render() now replaces #pp-body only when the HTML it builds differs, as renderStrip() does, so a
    second render with identical HTML leaves the same elements (open <details> and focus kept as before)."""
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    body = js.split('function render() {')[1].split('\n}\n')[0]
    # #223 B5: the result's check also says the report's "To-Do" steps again (the buttons they name may have changed)
    assert 'if (body.dataset.h === h) { appSteps(); return; }\n  body.innerHTML = h; body.dataset.h = h;' in body
    assert (
        body.rindex('if (body.dataset.h === h) { appSteps(); return; }')
        < body.index('opened.forEach')
        < body.rindex('refocus(keepFocus);')
    )
    assert body.count('innerHTML') == 3  # one write each (a pending run's, a waiting run's, the result's),
    assert (
        body.count('if (body.dataset.h === h) return;') == 2 and body.count('if (body.dataset.h === h) {') == 1
    )  # each after its check
    strip = js.split('function renderStrip(s) {')[1].split('\n}\n')[0]
    assert 'if (sb.dataset.h !== h) {' in strip  # the strip's own check, unchanged


def test_fields_are_checked_as_they_are_saved():
    """#48: a card's problem sits under its value, tied to the field (aria-invalid, aria-describedby, never in a space-
    holding card id) and not announced itself; it waits while the card is typed in; the line beside Finish review is the
    one announced (only when its words change); Finish review is disabled while a choice needs fixing; table headers and
    the language are choices; the page boxes take digits only."""
    page = src('review/page.html')
    assert (
        "f.setAttribute('aria-invalid', 'true');" in page
        and "const errId = id => ERR_IDS[id] || (ERR_IDS[id] = 'err-' + (++errN));" in page
    )
    assert "box.className = 'field-err'" in page and 'role="alert"' not in page.split('function markCard')[1][:1500]
    assert (
        'if (w[id] && typing(el)) continue;' in page
        and 'if (t !== lineText) { lineText = t; el.textContent = t; }' in page
    )
    assert 'if (!b || at !== state.saved_at) return;' in page  # a response to an older draft is not used
    assert "(bad ? ' disabled aria-describedby=\"finBad\"' : '')" in page and "b.needs === 'invalid'" in page
    assert '<select data-act="langpick" aria-label="Language">' in page and '[0, 1, 2, 3].map(n =>' in page
    assert (
        page.split('function editor(')[1].split('\n}\n')[0].count('inputmode="numeric"') == 3
        and "f.value.replace(/\\D+/g, '')" in page
    )
    assert page.index('id="finish"') < page.index('id="saveState"') < page.index('id="checkLine"')


def test_finish_review_applies_at_once(setup, monkeypatch):
    """D3 (Patrick, 2026-11-06): a first review that ends with review.json gets its apply from the dispatcher, once, with
    the original looked up then; a review closed without Finish, or one made before this change, gets none; an apply that
    can't start says why. A batch book's apply names its batch and writes the batch summary again after."""
    s = settings(setup)
    W, src_ = waiting_run(setup)
    j = runs.start_first_review(s, 'book/rv', str(W), 8123)
    jobs.update(s['jobs'], j['id'], status='done', started='2026-01-01T00:00:00', ended='2026-01-01T00:05:00')
    runs.auto_apply(s)
    assert jobs.load(s['jobs'], j['id'])['then_job'] == 'not-finished' and not [
        x for x in jobs.all_jobs(s['jobs']) if x['kind'] == 'apply'
    ]
    j = runs.start_first_review(s, 'book/rv', str(W), 8123)
    jobs.update(s['jobs'], j['id'], status='done', started='2026-01-01T00:00:00')
    (W / 'review.json').write_text(json.dumps({'reviewer': 'Kim', 'date': '2026-11-06'}))
    runs.auto_apply(s)
    runs.auto_apply(s)  # twice: one apply
    ap = [x for x in jobs.all_jobs(s['jobs']) if x['kind'] == 'apply']
    assert len(ap) == 1 and jobs.load(s['jobs'], j['id'])['then_job'] == ap[0]['id'] and ap[0]['argv'][2] == str(src_)
    assert runs.waiting_state(s, 'book/rv', str(W))['waiting']['auto'] == {'state': 'starting'}
    old = jobs.create(
        s['jobs'], 'review', 'book/old', ['true'], {}, counted=False, R=str(W), first=True
    )  # before this change
    jobs.update(s['jobs'], old['id'], status='done')
    runs.auto_apply(s)
    assert not jobs.load(s['jobs'], old['id']).get('then_job')
    jobs.update(s['jobs'], ap[0]['id'], status='failed', exit=1)
    w = runs.waiting_state(s, 'book/rv', str(W))['waiting']['auto']  # review 10 M1: never "applying" after it failed
    assert w['state'] == 'failed' and w['why']
    tr = runs.start_first_apply(s, 'book/rv', str(W))  # review 12 L3: "Try again" is followed
    assert runs.waiting_state(s, 'book/rv', str(W))['waiting']['auto'] == {'state': 'starting'}
    jobs.update(s['jobs'], tr['id'], status='running')
    assert runs.waiting_state(s, 'book/rv', str(W))['waiting']['auto'] == {'state': 'starting'}
    jobs.update(s['jobs'], tr['id'], status='failed', exit=2)
    w2 = runs.waiting_state(s, 'book/rv', str(W))['waiting']['auto']  # its own reason, not the first one's
    assert (
        w2['state'] == 'failed' and w2['job'] == tr['id'] != w['job']
    )  # its own job (its reason, its code under Details)
    js = src('webapp/panel.js')
    assert (
        "w.auto.state === 'refused' || w.auto.state === 'failed'" in js and "Stopped: The Apply Didn\\'t Finish" in js
    )
    os.remove(src_)
    (W / 'review_stop.json').write_text(json.dumps({'src': str(setup / 'gone.pdf'), 'name': 'book'}))
    j2 = jobs.create(
        s['jobs'], 'review', 'book/rv', ['true'], {}, counted=False, R=str(W), first=True, auto_apply=True
    )  # a second review's Finish
    jobs.update(s['jobs'], j2['id'], status='done', started='2026-01-01T00:00:00')
    runs.auto_apply(s)
    x = jobs.load(s['jobs'], j2['id'])
    assert x['then_job'] == 'refused' and "wasn't found" in x['then_why']
    w = runs.waiting_state(s, 'book/rv', str(W))['waiting']['auto']
    assert w['state'] == 'refused' and "wasn't found" in w['why']


@pytest.mark.parametrize(
    'then_job, said',
    [
        ('20261101-162001-2-apply', 'review finished (Kim, 4:20 PM); its apply started'),
        ('refused', "review finished (Kim, 4:20 PM); its apply couldn't start"),  # "Try again" applied it afterwards
        ('not-finished', 'closed without "Finish review" (4:20 PM)'),
        (None, 'closed without "Finish review" (4:20 PM)'),
    ],
)
def test_an_applied_first_review_is_not_called_closed_without_finishing(setup, then_job, said):
    """The report takes review.json into Session 1. A review that never finished stays so, also when a later one was applied."""
    s = settings(setup)
    W, _src = waiting_run(setup)
    j = runs.start_first_review(s, 'book/rv', str(W), 8123)
    jobs.update(s['jobs'], j['id'], status='done', ended='2026-11-01T16:20:00', then_job=then_job)
    kept = W / 'reviews' / 'sessions'
    kept.mkdir(parents=True)
    (kept / '001.json').write_text(json.dumps({'id': '001', 'status': 'applied', 'reviewer': 'Kim'}))
    (W / 'record.json').write_text('{}')
    assert not (W / 'review.json').exists()
    assert runs.job_view(s, jobs.load(s['jobs'], j['id']))['result'] == said


def test_a_batch_books_first_apply_names_its_batch(setup):
    s = settings(setup)
    W, src_ = waiting_run(setup)
    B = setup / 'runs' / 'batches' / 'b1' / 'bk'
    B.parent.mkdir(parents=True)
    shutil.copytree(W, B)
    (B / 'review.json').write_text('{}')
    a = runs.start_first_apply(s, 'batches/b1/bk', str(B))
    assert a['argv'][3:] == ['bk', 'b1'] and a['env']['RUN_DIR'] == str(B)
    assert (
        a['then']['argv'] == ['bash', 'batch_api.sh', 'b1']
        and a['then']['env_set'] == {'SUMMARY_ONLY': '1'}
        and not a['then'].get('paid')
    )


def test_a_claim_left_starting_is_recovered_and_any_error_is_refused(setup, monkeypatch):
    """Review 10 L1: an exception other than ValueError from the apply's start is "refused" with plain words; a claim
    left at 'starting' (the app stopped in between) is unclaimed at the next start, so the next pass applies it."""
    s = settings(setup)
    W, src_ = waiting_run(setup)
    j = runs.start_first_review(s, 'book/rv', str(W), 8123)
    jobs.update(s['jobs'], j['id'], status='done', started='2026-01-01T00:00:00')
    (W / 'review.json').write_text('{}')

    def boom(*a):
        raise OSError('disk')

    monkeypatch.setattr(runs, 'start_first_apply', boom)
    runs.auto_apply(s)
    x = jobs.load(s['jobs'], j['id'])
    assert x['then_job'] == 'refused' and x['then_why'].startswith(
        "The reviewed decisions couldn't be applied. Try again. "
    )
    jobs.update(s['jobs'], j['id'], then_job='starting', then_why=None)
    jobs.recover(s['jobs'])
    assert jobs.load(s['jobs'], j['id'])['then_job'] is None
    monkeypatch.undo()
    runs.auto_apply(s)
    assert [a for a in jobs.all_jobs(s['jobs']) if a['kind'] == 'apply']


def test_the_app_is_built_on_the_review_servers_longer_queue(setup):
    from review.server import Server

    srv = W.make(dict(settings(setup), port=free_port()), [], code='c0ffee')
    try:
        assert isinstance(srv, Server) and srv.request_queue_size == 128
    finally:
        srv.server_close()


def test_session_historys_result_button_reads_open_and_says_what_it_opens():
    """Patrick, 2026-11-11: the "Result" column's button reads "Open"; its name for a screen reader keeps what it opens,
    "Open the previous result (Session N)", starting with the visible word (WCAG 2.5.3)."""
    js = src('webapp/panel.js')
    assert ("'\" aria-label=\"' + esc('Open the previous result (' + cap(r.label) + ')') + '\">Open</a>'") in js
    assert '>Open the previous result</a>' not in js


def test_a_previous_results_bar_is_as_far_from_ready_to_ship_as_that_is_from_the_cards():
    """Patrick, 2026-11-11: on a previous result, the space from its bar to "Ready to Ship?" equals the space from "Ready to
    Ship?" to the cards below it: <main> after the bar has no top padding, and the bar keeps the distance every card has
    (--gap, 2026-12-22), at every width."""
    css = src('webapp/panel.css')
    assert '#pdfrem-version ~ main { padding-top: 0; }' in css and not re.search(
        r'#pdfrem-version > nav\.pp \{[^}]*margin', css
    )


def test_job_card_headings_read_processing():
    h = lambda kind, what=None, **k: runs.heading({'kind': kind, 'what': what, **k})
    assert h('spend', 'Start remediation: the AI request') == 'Processing: AI Request'
    assert (
        h('spend', 'Start remediation: the AI request (test: a saved reply)')
        == 'Processing: AI Request (test: a saved reply)'
    )
    assert h('estimate', 'Get the estimate') == 'Processing: Cost Estimate'
    assert h('estimate', 'Get a new estimate') == 'Processing: New Cost Estimate'
    assert h('estimate', 'Get the estimate (Hawaiian)') == 'Processing: Cost Estimate (Hawaiian)'
    assert h('batch-estimate', 'Get the estimate') == 'Processing: Cost Estimate'
    assert h('apply', 'Apply session 1', first=True) == 'Processing: Applying the Reviewed Decisions'
    assert h('apply', 'Apply session 3') == 'Processing: Applying the Reviewed Decisions (Session 3)'
    assert h('rerun', 'Try again (the saved reply is reused)') == 'Processing: Trying Again (the saved reply is reused)'
    assert (
        h('replay', 'Run the book from the saved reply') == 'Processing: PDF from the Saved Reply'
    )  # no "The" (Patrick, round 26)
    assert (
        h('batch', 'Run the batch') == 'Processing: Batch'
        and h('summary', 'Write the batch summary again') == 'Processing: Batch Summary'
    )
    assert h('batch', 'Run the batch (test: saved replies)') == 'Processing: Batch (test: saved replies)'
    assert (
        h('pin', 'Get the run ready (a free check), then review again')
        == 'Processing: Getting the Run Ready to Review Again'
    )  # #203: no "pin"
    assert (
        h('review', "Review the AI's decisions") == "Review the AI's decisions"
    )  # a person's own action keeps its words
    assert h('ocr', 'Review OCR text') == 'Review OCR text' and h('discard', 'Discard session 2') == 'Discard Session 2'
    assert h('spend', 'AI Remediation (test: a saved reply)') == 'Processing: AI Request (test: a saved reply)'
    for what in (
        'AI Remediation',
        'Start remediation: the AI request',
        None,
    ):  # "Previous Jobs": older jobs too (Patrick, 2026-12-26)
        assert runs.action({'kind': 'spend', 'what': what}) == 'AI Remediation'


def test_a_card_under_its_own_section_heading_has_no_second_one(tmp_path):
    """Patrick, 2026-12-26: "Applying the Reviewed Decisions" stood twice, one above the other. The section heading names the
    card then, and the status line keeps the id that focus goes to."""
    from test_loading_states import js as run, part

    p = src('webapp/panel.js')
    code = (
        'let WAITING = false; const fmtClock = x => x, tc = x => x, details = () => "";\n'
        + part(p, 'const esc = s', 'const sn = id')
        + part(p, 'const cap = t', '\n')
        + '\n'
        + part(p, 'const lost = j', 'function details(j)').replace('const ordinal', 'var ordinal')
    )
    job = {
        'id': 'b',
        'kind': 'apply',
        'status': 'running',
        'title': 't',
        'heading': 'Processing: Applying the Reviewed Decisions',
        'step': {'words': 'applying the decisions', 'n': 1, 'total': 3},
        'steps': [],
    }
    same, other, alone = run(
        tmp_path,
        code,
        f'["Applying the Reviewed Decisions", "In Progress", undefined].map(a => jobCard({json.dumps(job)}, a))',
    )
    assert (
        '<h4' not in same
        and 'aria-labelledby="pp-cur"' in same
        and '<p id="jh-b" tabindex="-1"><span class="pp-spin"' in same
    )
    assert 'Running: Applying the decisions</span>' in same
    for x in (other, alone):
        assert (
            '<h4 id="jh-b" tabindex="-1">Processing: Applying the Reviewed Decisions</h4>' in x
            and x.count('id="jh-b"') == 1
            and 'aria-labelledby="jh-b"' in x
        )
    assert (
        p.count("tabindex=\"-1\">' + esc(above) + '</h3>'") == 2
        and 'jobsBlock(st, true, above)' in p
        and 'jobsBlock(st, false, above)' in p
    )


def test_the_headers_facts_follow_the_run(app, tmp_path):
    """#227: "AI Cost" stood at the figure the page was loaded with until a reload. The answer the panel polls carries the
    header's facts, as the page draws them, and panel.js replaces only those that changed."""
    from test_loading_states import js as run, part
    import html as _html
    from test_page_costs import paused

    runs_ = app['t'] / 'runs' / 'book'
    (runs_ / 'r1' / 'review.html').write_text(
        '<!doctype html><title>Review</title><body><header class="top"><h1>Review</h1><div class="meta">run book/r1</div></header><main>m</main></body>'
    )
    W1 = paused(runs_ / 'w1')
    (W1 / 'workorder.ai.json').write_text('{}')
    reads = (W1 / 'page_reads_run.json').read_bytes()
    (W1 / 'page_reads_run.json').unlink()

    def both(r):
        """(the facts the page draws, the facts the panel polls)"""
        page = get(app['port'], f'/run/{r}/')[1].decode()
        st = json.loads(get(app['port'], f'/api/run/{r}')[1])
        dl = page[page.index('<dl class="hd-facts">') :]
        dl = dl[: dl.index('</dl>')]
        return [
            [_html.unescape(x) for x in t]
            for t in re.findall(r'<dt>(.*?)</dt><dd>([^<]*)(?:<span class="hd-n">(.*?)</span>)?</dd>', dl)
        ], st['facts']

    for r in ('book/r1', 'old/r0', 'book/w1'):  # finished, with and without review.html, and stopped for review
        drawn, polled = both(r)
        assert drawn == polled and all(n == '' for k, _, n in polled if k == 'AI Cost'), (r, drawn, polled)
    assert both('book/w1')[1][-1] == ['AI Cost', '$0.30', '']
    (W1 / 'page_reads_run.json').write_bytes(reads)  # the run went on: its pages were read
    assert both('book/w1')[1][-1] == ['AI Cost', '$0.50', '']
    p = src('webapp/panel.js')
    code = (
        part(p, 'const esc = s', 'const sn = id')
        + """
      const node = h => ({outerHTML: h, replaceWith(x) { live.children[live.children.indexOf(this)] = x; swapped.push(h); }}), swapped = [];
      const kids = h => h.split(/(?=<div class="hd-f)/).filter(Boolean).map(node);
      const live = {children: [], replaceChildren(...x) { this.children = x; swapped.push('all'); }};
      const document = {querySelector: q => q === 'header.pp-run-hd dl.hd-facts' ? live : null,
                        createElement: () => ({children: [], set innerHTML(h) { this.children = kids(h); }})};
    """
        + part(p, 'function headFacts(s) {', '\n}\n')
        + '\n}\n'
    )
    f = lambda cost: json.dumps(
        {'facts': [['Source PDF', 'a & b.pdf', ''], ['Pages', '12', 'of 14'], ['AI Cost', cost, '']]}
    )
    got = run(
        tmp_path,
        code,
        f'(headFacts({f("$0.63")}), swapped.push("-"), headFacts({f("$0.63")}), swapped.push("-"), headFacts({f("$3.36")}), headFacts({{}}), [swapped, live.children.map(x => x.outerHTML)])',
    )
    assert got[0] == [
        'all',
        '-',
        '-',
        '<div class="hd-f"><dt>AI Cost</dt><dd>$0.63</dd></div>',
    ]  # nothing touched while nothing changes
    assert got[1] == [
        '<div class="hd-f hm-file"><dt>Source PDF</dt><dd>a &amp; b.pdf</dd></div>',
        '<div class="hd-f"><dt>Pages</dt><dd>12<span class="hd-n">of 14</span></dd></div>',
        '<div class="hd-f"><dt>AI Cost</dt><dd>$3.36</dd></div>',
    ]
    poll = p[p.index('async function poll(') :]
    assert 'headFacts(b);' in poll[: poll.index('\n}\n')]


def test_the_run_page_leaves_the_edit_links_to_the_panel(app):
    """#146: on the run page the panel lists the edited copies and the run a copy came from, so panel.css hides
    review.html's own notes (.edits, .linked) there; they stay in the served page and in the file, for a reader offline."""
    from test_editlinks import finished, child, page as draw

    port, R = app['port'], app['R']
    P = finished(R.parent / 'p1')
    C = child(P, 'he', 'finished')
    draw(P)  # the parent's page, with its copy listed
    for run, D, cls in (('book/p1', P, 'class="edits"'), ('book/he', C, 'class="linked"')):
        before = (D / 'review.html').read_bytes()
        assert cls.encode() in before
        st, b, hd = get(port, '/run/' + run + '/')
        page = b.decode()
        assert st == 200 and cls in page and '<div id="pdfrem-panel" ' in page and '/app/panel.css' in unver(page)
        assert page.index('id="pdfrem-panel"') < page.index(cls)
        assert (D / 'review.html').read_bytes() == before  # the file on disk is not changed
    css = src('webapp/panel.css')
    rule = css[css.index('body:has(#pdfrem-panel) .edits') :].split('}')[0]
    assert '#pdfrem-version' not in rule and 'display: none' in rule  # never the previous result's page


# ------------------------------------------------------------------ #203: the app reviewed as a whole
def test_the_run_page_groups_its_buttons_and_hides_what_the_server_refuses():
    """Run Actions is grouped by task (Review, Edited Copies, Space Used); a cleared book (done or partway) shows no review
    buttons, since every one is refused (S.CLEARED); Review again and Start over are hidden when the original PDF in the
    Trash is needed or the run can no longer be reviewed (the replay offer); messages show under the panel's heading."""
    js = src('webapp/panel.js')
    assert "const acts = s.cleared ? '' : actions(s)" in js
    assert (
        '\'<h3 id="pp-g-review">Review</h3>\'' in js
        and '\'<h3 id="pp-g-copies">Edited Copies</h3>\'' in js
        and '\'<h3 id="pp-g-space">Space Used</h3>\'' in js
    )
    assert (
        'const noReview = !!(s.replay || (s.pdf_moved && s.pdf_moved.needed) || s.sessions_lost || s.damaged);' in js
    )  # #227: records lost or unreadable
    assert (
        'else if (!noReview) h += \'<button type="button" id="pp-review"' in js
        and 'if ((s.latest || s.open) && !noReview)' in js
    )
    assert js.index('<div id="pp-msg"') < js.index('<div id="pp-body">')
    assert "esc('Apply ' + cap(sn(s.unapplied.id)))" in js and 're-audit' not in js


def test_each_state_has_one_main_button():
    """One pp-primary per state: a failure card's first way on; Review without the missing suggestions when the AI can't be
    asked again; a hand edit's AI buttons are plain beside Open the review page; in the evaluation box, Complete evaluation
    always (11, Patrick: Mark as shipped is a plain button under the downloads)."""
    js = src('webapp/panel.js')
    assert "(i === 0 && n !== 'dismiss' ? ' class=\"pp-primary\"' : '')" in js
    assert "(r ? '' : ' class=\"pp-primary\"') + ' id=\"pp-without\"" in js
    assert 'class="pp-primary" id="pp-ai-spend"' not in js and 'class="pp-primary" id="pp-ask-spend"' not in js
    assert "(m.ship && m.ship.ok ? '' : ' pp-primary')" not in js and 'class="pp-btn pp-primary" id="pp-mc-open"' in js
    assert (
        'class="pp-primary" id="pp-ship"' not in js
        and '<button type="button" id="pp-ship" data-ship="1">Mark as shipped</button>' in js
    )
    assert (
        'if (s.open && !held) h += \'<button type="button" class="pp-primary" id="pp-review"' in js
    )  # only Continue review stands out
    assert 'function askNote(c, l)' in js and 'id="pp-ask-note">\' + esc(askNote(c, l))' in js


def test_the_batch_page_hides_move_to_trash_while_it_runs():
    js = src('webapp/batch.js')
    assert "const BUSY = new Set(['estimating', 'running']);" in js and '(BUSY.has(s.phase) ?' in js
    assert 'Get new estimates for the unfinished PDFs' in js and 'run the unfinished pdfs again' not in js.lower()
    assert "missing: 'Stopped: An Estimate Is Missing'" in js


def test_the_run_page_dialogs_fields_are_as_wide_as_the_dialog():
    """#203: What You Changed (Bring back) had no width; every text field of the run page's dialog fills it, label above."""
    css, js = src('webapp/panel.css'), src('webapp/panel.js')
    assert '#pp-dlg input[type=text], #pp-dlg textarea { font: inherit; width: 100%; box-sizing: border-box; }' in css
    for f in (
        'pp-bring-by',
        'pp-bring-note',
        'pp-prune-by',
        'pp-clear-by',
        'pp-clear-ok',
        'pp-ship-by',
        'pp-ship-note',
    ):
        assert re.search(r'</label><br><(input|textarea)[^>]* id="' + f + '"', js), f


def test_the_reports_details_links_say_their_section_in_words():
    """#203: review.html's "§3 Details" link reads "Details in Section 3" (review.md keeps its own § links)."""
    rh = src('report_html.py')
    assert (
        """f'>Details{" in Section " + hn.group(1) if hn else ""}<span class="vh">""" in rh
        and '"§" + hn.group(1)' not in rh
    )


# ------------------------------------------------------------------ #227: OCR words replaced after the approval was given
def late_run(tmp_path, **verdict):
    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True, exist_ok=True)
    v = {
        'verdict': 'approved',
        'reviewer': 'Kim',
        'date': '2026-12-19',
        'reason': 'read',
        'recorded': '2026-12-19T10:00:00',
        **verdict,
    }
    (R / '_intake/intake.json').write_text(
        json.dumps({'status': 'done', 'ocr': {'pages_with_ocr_text': [3, 5]}, 'review': {'ocr_text_approved': v}})
    )
    return R


def test_the_panel_knows_the_words_replaced_after_an_approval(tmp_path):
    """Only how many and where: the sentence is in the approval's own line of the report, so it is never said twice."""
    from lib import glance

    late = {'n': 12, 'pages': [3, 5]}
    R = late_run(tmp_path, replaced_since=late)
    st = runs.ocr_state(str(R))
    said = glance.ocr_replaced_notice(json.loads((R / '_intake/intake.json').read_text()))
    assert (
        st
        == {
            'needed': True,
            'verdict': 'approved',
            'recorded': '2026-12-19T10:00:00',
            'replaced': late,
            'missing': False,
            'changed': False,
        }
        and '12 OCR words were replaced since' in said['text']
        and 'replaced since' not in json.dumps(st)
    )
    for v in (
        {},
        {'replaced_since': None},
        {'replaced_since': {'n': 0, 'pages': []}},
        {'replaced_since': late, 'verdict': 'not approved'},
    ):
        assert runs.ocr_state(str(late_run(tmp_path, **v)))['replaced'] is None, v


def test_the_link_to_the_replaced_words_opens_the_list():
    """A plain link from the run page would lead nowhere while no review page is open, so the button opens one, and both end at the list itself."""
    from test_dates import js_runner

    run = js_runner()
    if run is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    js = src('webapp/panel.js')
    assert (
        'location.assign(lr.url + wantPart)' in js
        and "wantPart = b.dataset.part || ''" in js
        and 'id="ocr-replaced"' in src('review/page.html')
    )
    part = js[
        js.index('const REPLACED = ') : js.index('let quiet = true')
        if js.index('let quiet = true') > js.index('const REPLACED = ')
        else js.index('\n', js.index('const replacedLink = '))
    ]
    acts = js[js.index('function actions(s) {') : js.index('// #203: Bring back sits')]
    card = js[js.index('function jobCard(j, above) {') : js.index('function details(j) {')]
    code = (
        "var say = typeof console !== 'undefined' && console.log ? console.log.bind(console) : print; const esc = x => String(x).replace(/\"/g, '&quot;'), tc = x => x, cap = x => x, sn = x => x, person = j => true, spins = j => false, jobWords = j => '', details = j => ''; let st = {};\n"
        + part
        + '\n'
        + js[js.index('const running = ') : js.index('\n', js.index('const running = '))]
        + '\n'
        + acts
        + card
        + """
      const out = [], late = {n: 12, pages: [3, 5]}, of = r => ({jobs: [], ocr: {needed: true, verdict: 'approved', replaced: r}});
      for (const r of [late, null, undefined]) { st = of(r); out.push(actions(st)); for (const kind of ['ocr', 'review']) out.push(jobCard({id: 'j', kind: kind, status: 'running', url: 'http://localhost:8766/', steps: []})); }
      for (const [missing, changed] of [[true, false], [false, true], [false, false]]) { st = of(null); st.ocr.missing = missing; st.ocr.changed = changed; out.push(actions(st)); }
      say(JSON.stringify(out));"""
    )
    r = subprocess.run(run + [code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    words = 'See the replaced OCR words'
    part_ = '. A chosen AI reading is not in this PDF: see "To-Do".'
    assert part_ in out[-3] and not any(
        part_ in x for x in out[:-3] + out[-2:]
    )  # beside the verdict, which alone would read as done
    part_ = '. This PDF holds text that the approval does not cover: see "To-Do".'
    assert part_ in out[-2] and not any(part_ in x for x in out[:-2] + out[-1:])
    assert 'OCR Text: not reviewed.' in out[-2] and all(
        'OCR Text: approved' in out[i] for i in (0, 3, 6, -3, -1)
    )  # a past approval isn't shown as one in force
    assert (
        out[0].count(words) == 1
        and 'id="pp-ocr-replaced" data-act="ocr" data-part="#ocr-replaced"' in out[0]
        and '12' not in out[0]
    )
    assert all(
        x.count('href="http://localhost:8766/#ocr-replaced"') == 1 == x.count(words)
        and 'href="http://localhost:8766/">' in x
        for x in out[1:3]
    )
    assert not any('eplaced' in x for x in out[3:]) and all('Review OCR text' in out[i] for i in (0, 3, 6))
