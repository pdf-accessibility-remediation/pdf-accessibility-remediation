"""test_webapp_settings.py: the Settings page (#87, webapp/prefs.py, config.py's EDITABLE): each setting saved, logged and
used at once without a restart; out-of-range values refused with their reason; Reset to defaults; a job made earlier keeps
its limits; the batch estimates' own pool; the per-batch limit raised on the page; the OpenRouter key never shown. No
book, no model, no paid call.

    python -m pytest tests/test_webapp_settings.py -q
"""

import os, sys, json
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs  # noqa: E402
from webapp import config, prefs as PF, jobs, runs, books as BK, batches as BT  # noqa: E402
from test_webapp import setup, settings, app, get  # noqa: E402,F401
from test_batches import two, ready_batch  # noqa: E402,F401

GOOD = {
    'limits.per_call_usd': 3.5,
    'limits.language_usd': 30,
    'limits.page_reads_usd': 12.25,
    'limits.per_book_usd': 75,
    'limits.per_batch_usd': 400,
    'max_jobs': 4,
    'batch_estimate_jobs': 6,
    'batch_jobs': 8,
    'max_books_per_batch': 120,
    'upload_max_mb': 2048,
    'reviewer_default': 'Kekoa Pali',
}


def log(s):
    return json.load(open(PF.log_path(s), encoding='utf-8'))


def test_the_table_covers_every_limit_and_has_words():
    assert [k for k in config.EDITABLE if k.startswith('limits.')] == [f'limits.{k}' for k in costs.DEFAULT_LIMITS]
    assert set(GOOD) == set(config.EDITABLE) == set(PF.WORDS)


@pytest.mark.parametrize('key', list(GOOD))
def test_each_setting_is_saved_logged_and_used_at_once(setup, key):
    s = settings(setup)
    old = config.get(s, key)
    sha = s['sha']
    v, why = PF.change(s, key, GOOD[key])
    assert why is None and config.get(s, key) == v  # the same `s` the app reads: no restart
    assert v == (float(GOOD[key]) if key.startswith('limits.') else GOOD[key])
    e = log(s)
    assert (
        len(e) == 1
        and e[0]['setting'] == key
        and e[0]['old'] == old
        and e[0]['new'] == v
        and e[0]['date'][:4].isdigit()
    )
    s2 = config.load(str(setup / 'app.json'), environ={})  # the next start reads it back
    assert config.get(s2, key) == v and s2['sha'] == sha and s['sha'] == sha  # still "the same app"
    assert PF.change(s, key, GOOD[key]) == (v, None) and len(log(s)) == 1  # the same value again: nothing logged


def test_limits_reach_the_next_job_but_not_one_made_before(setup):
    s = settings(setup)
    before = config.child_env(s, {'ESTIMATE': '1'})
    PF.change(s, 'limits.per_book_usd', 80)
    after = config.child_env(s, {'ESTIMATE': '1'})
    assert (
        before['BOOK_MAX_USD'] == '50.00' and after['BOOK_MAX_USD'] == '80.00' and after['APP_BOOK_MAX_USD'] == '80.00'
    )
    assert costs.limits_of(s)['per_book_usd'] == 80.0


@pytest.mark.parametrize(
    'key, value, words',
    [
        ('limits.per_call_usd', 0, 'above $0 and at most $20'),
        ('limits.per_call_usd', 21, 'at most $20'),
        ('limits.per_batch_usd', -5, 'at most $2,500'),
        ('limits.per_book_usd', '50', 'Enter an amount'),
        ('limits.per_book_usd', True, 'Enter an amount'),
        ('limits.per_book_usd', None, 'Enter an amount'),
        ('limits.per_book_usd', float('nan'), 'Enter an amount'),
        ('limits.per_call_usd', 0.001, 'above $0'),
        ('max_jobs', 0, 'from 1 to 8'),
        ('max_jobs', 9, 'from 1 to 8'),
        ('max_jobs', 2.5, 'whole number'),
        ('max_jobs', '3', 'whole number'),
        ('batch_estimate_jobs', 17, 'from 1 to 16'),
        ('batch_jobs', False, 'whole number'),
        ('max_books_per_batch', 1, 'from 2 to 200'),
        ('upload_max_mb', 5000, 'from 1 to 4,096'),
        ('reviewer_default', 'x' * 81, 'at most 80 characters'),
        ('reviewer_default', 5, 'Enter a name'),
        ('port', 9000, 'not a setting'),
        ('tools', {}, 'not a setting'),
    ],
)
def test_out_of_range_is_refused_with_the_reason(setup, key, value, words):
    s = settings(setup)
    was = {k: config.get(s, k) for k in config.EDITABLE if k in GOOD}
    v, why = PF.change(s, key, value)
    assert v is None and words in why
    assert not os.path.exists(config.chosen_path(s)) and not os.path.exists(PF.log_path(s))
    assert {k: config.get(s, k) for k in was} == was


def test_whole_floats_and_names_are_tidied(setup):
    s = settings(setup)
    assert PF.change(s, 'max_jobs', 5.0) == (5, None) and isinstance(s['max_jobs'], int)
    assert PF.change(s, 'reviewer_default', '  Leilani \n Kahale ') == ('Leilani Kahale', None)
    assert PF.change(s, 'limits.per_call_usd', 2.499) == (2.5, None)


def test_reset_puts_back_the_files_values(setup):
    s = settings(setup)  # app.json sets max_jobs 2
    for k in ('max_jobs', 'limits.per_batch_usd', 'reviewer_default'):
        PF.change(s, k, GOOD[k])
    done = PF.reset(s)
    assert sorted(e['setting'] for e in done) == ['limits.per_batch_usd', 'max_jobs', 'reviewer_default']
    assert s['max_jobs'] == 2 and costs.limits_of(s)['per_batch_usd'] == 250.0 and s['reviewer_default'] == ''
    assert not os.path.exists(config.chosen_path(s))
    e = log(s)
    assert len(e) == 6 and all(x.get('reset') for x in e[3:]) and e[3]['old'] != e[3]['new']
    assert config.load(str(setup / 'app.json'), environ={})['max_jobs'] == 2
    assert PF.reset(s) == [] and len(log(s)) == 6  # nothing to reset: nothing logged


def test_a_value_set_back_to_the_files_follows_the_files_again(setup):
    s = settings(setup)
    PF.change(s, 'max_jobs', 5)
    PF.change(s, 'max_jobs', 2)
    assert json.load(open(config.chosen_path(s))) == {} and len(log(s)) == 2


def test_a_bad_saved_file_does_not_stop_the_app(setup):
    s = settings(setup)
    os.makedirs(s['jobs'], exist_ok=True)
    open(config.chosen_path(s), 'w').write('{not json')
    s = config.load(str(setup / 'app.json'), environ={})
    assert s['max_jobs'] == 2 and 'could not be read' in s['chosen_problem'] and 'could not be read' in PF.page(s)
    open(config.chosen_path(s), 'w').write(json.dumps({'max_jobs': 99}))
    s = config.load(str(setup / 'app.json'), environ={})
    assert s['max_jobs'] == 2 and 'outside its range' in s['chosen_problem']
    assert (
        PF.change(s, 'max_jobs', 3) == (3, None)
        and s['chosen_problem'] is None
        and json.load(open(config.chosen_path(s))) == {'max_jobs': 3}
    )


def test_batch_estimate_jobs_falls_back_to_batch_jobs(setup):
    assert settings(setup, batch_jobs=4)['batch_estimate_jobs'] == 4
    s = settings(setup, batch_jobs=4, batch_estimate_jobs=7)
    assert s['batch_estimate_jobs'] == 7 and s['batch_jobs'] == 4


def test_raising_the_estimate_pool_starts_more_at_once(tmp_path, monkeypatch):
    J = str(tmp_path / 'jobs')
    os.makedirs(os.path.join(J, 'jobs'))
    started = []

    def fake_start(J_, job):
        job.update(status='running', started=jobs.now(), pid=1, pgid=1)
        jobs.save(J_, job)
        started.append(job['run'])

    monkeypatch.setattr(jobs, '_start', fake_start)
    monkeypatch.setattr(jobs, 'group_alive', lambda J_, j: True)
    monkeypatch.setattr(jobs, 'ROOTS', [])
    s = {'max_jobs': 3, 'batch_jobs': 10, 'batch_estimate_jobs': 3, 'runs': str(tmp_path / 'runs')}
    for i in range(10):
        jobs.create(J, 'batch-estimate', f'batches/b/p{i}', ['true'], {})
    jobs.tick(J, s)
    assert len(started) == 3
    s['batch_estimate_jobs'] = 10  # as change() sets it in the running app
    jobs.tick(J, s)
    assert len(started) == 10


def test_the_per_batch_limit_raised_on_the_page_lets_the_batch_start(two):
    s = settings(two, limits={'per_batch_usd': 1.0})
    ready_batch(two, s)
    st = BT.state(s, 'bb')
    assert st['spend']['ok'] is False and 'limit of $1.00 per batch' in st['spend']['why']
    PF.change(s, 'limits.per_batch_usd', 5)
    st = BT.state(s, 'bb')
    assert st['spend']['ok'] is True
    j = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})  # the job is made, not run: no call
    assert j['env_set']['BATCH_MAX_USD'] == '1.21' and j['env_set']['JOBS'] == '10'
    PF.change(s, 'batch_jobs', 2)
    PF.change(s, 'limits.per_batch_usd', 2)
    j2 = jobs.load(s['jobs'], j['id'])
    assert (
        j2['env_set']['JOBS'] == '10' and j2['env']['JOBS'] == '10'
    )  # a batch already made keeps what it started with


def test_the_reviewer_default_goes_to_the_review_page(setup):
    s = settings(setup)
    assert runs.reviewer_arg(s) == []
    PF.change(s, 'reviewer_default', '-Kai')
    assert runs.reviewer_arg(s) == ['--reviewer-default=-Kai']  # one argument, so a leading - is still the name


def test_the_page_never_shows_the_key(setup, monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-SENTINEL-87')
    s = settings(setup)
    for k, v in GOOD.items():
        PF.change(s, k, v)
    from webapp import spend as SP, credit as CR

    monkeypatch.setattr(CR, 'check', lambda timeout=30: (12.5, None))
    SP.check_credit(s)
    page = PF.page(s)
    assert 'Credit: $12.50' in page and 'Kekoa Pali' in page
    for f in (config.chosen_path(s), PF.log_path(s), os.path.join(config.HERE, 'settings.js')):
        assert 'SENTINEL' not in open(f, encoding='utf-8').read()
    assert 'SENTINEL' not in page and 'OPENROUTER_API_KEY' not in page


def test_the_page_markup(setup):
    s = settings(setup)
    page = PF.page(s)
    for k in config.EDITABLE:
        fid = 'st-' + k.replace('.', '-')
        assert (
            f'<label for="{fid}">' in page
            and f'id="{fid}-err"' in page
            and f'{fid}-err"' in page.split(f'id="{fid}"')[1].split('>')[0]
        )
    assert (
        PF.CEILING_LINE.replace("'", '&#x27;') in page
        and 'Reset to defaults' in page
        and 'Check credit again' in page
        and 'Default Settings</h2>' in page
    )
    assert 'None' not in page and 'unknown' not in page and 'settings.json' not in page
    assert 'No setting has been changed on this page yet.' in page
    PF.change(s, 'max_jobs', 6)
    assert '<td>Single Runs</td><td>2</td><td>6</td>' in PF.page(s)


def test_upload_limit_words():
    assert [BK.limit_words({'upload_max_mb': v}) for v in (1024, 2048, 500, 1)] == ['1 GB', '2 GB', '500 MB', '1 MB']


def test_a_log_edited_by_hand_shows_no_raw_values(setup):
    s = settings(setup)
    os.makedirs(s['jobs'], exist_ok=True)
    json.dump(
        [
            {'setting': 'nonsense', 'old': 1, 'new': 2, 'date': '2026-12-01T10:00:00'},
            {'setting': 'max_jobs', 'new': 4, 'date': '2026-12-01T10:01:00'},
            {'setting': 'limits.per_book_usd', 'old': 'fifty', 'new': None, 'date': '2026-12-01T10:02:00'},
            'not an entry',
        ],
        open(PF.log_path(s), 'w'),
    )
    page = PF.page(s)
    assert 'nonsense' not in page and 'None' not in page and 'fifty' not in page
    assert '<td>Per PDF</td><td>not recorded</td><td>not recorded</td>' in page and page.count('<tr><td>') == 1


@pytest.mark.parametrize(
    'kind, key',
    [
        ('per_call', 'per_call_usd'),
        ('per_book', 'per_book_usd'),
        ('per_batch', 'per_batch_usd'),
        ('language', 'language_usd'),
        ('page_reads', 'page_reads_usd'),
    ],
)
def test_a_refusal_names_the_limit_as_the_settings_page_does(kind, key):
    """A person told "It can be raised on the Settings page" finds the box by the name the refusal gave its limit."""
    name = costs.OVER_LIMIT[kind][1]  # "per PDF", "for language suggestions", …
    bare = (
        name[len('for the ') :]
        if name.startswith('for the ')
        else name[len('for ') :]
        if name.startswith('for ')
        else name
    )
    assert PF.WORDS[f'limits.{key}'][0].lower() == bare.lower()
    assert costs.over_limit_words(kind, 99, 1).endswith('It can be raised on the Settings page.')


def test_machine_words():
    assert PF.machine_line({'cores': 8, 'memory_gb': 16}) == 'This computer has 8 cores and 16 GB of memory.'
    assert 'memory couldn' in PF.machine_line({'cores': 8, 'memory_gb': None})
    assert PF.machine_line({'cores': None, 'memory_gb': None}) == "This computer's cores and memory couldn't be read."
    assert PF.too_many({'cores': 6}) == 'More than 6 at once may slow this computer down while scans are read.'


def test_through_the_server(app):
    js = {'Content-Type': 'application/json'}
    st, b, h = get(app['port'], '/settings')
    from webapp import server as SV

    assert st == 200 and b'<h1>Settings</h1>' in b and b'/app/settings.js' in b
    assert SV._sha('Pdfrem.settings()') in h['Content-Security-Policy']  # the page's one call is allowed, by its hash
    assert b'sk-secret' not in b
    st, b, _ = get(app['port'], '/')
    assert b'href="/settings"' in b
    st, b, _ = get(
        app['port'], '/api/settings', method='POST', headers=js, body=json.dumps({'key': 'max_jobs', 'value': 99})
    )
    assert st == 400 and json.loads(b) == {'key': 'max_jobs', 'error': 'Enter a whole number from 1 to 8.'}
    st, b, _ = get(
        app['port'], '/api/settings', method='POST', headers=js, body=json.dumps({'key': 'max_jobs', 'value': 5})
    )
    d = json.loads(b)
    assert st == 200 and d['values']['max_jobs']['value'] == 5 and 'Single Runs' in d['log']
    st, b, _ = get(
        app['port'],
        '/api/settings',
        method='POST',
        headers={**js, 'Origin': 'http://evil.example'},
        body=json.dumps({'key': 'max_jobs', 'value': 1}),
    )
    assert st == 403
    st, b, _ = get(app['port'], '/api/settings/reset', method='POST', headers=js, body='{}')
    assert st == 200 and json.loads(b)['changed'] == 1 and json.loads(b)['values']['max_jobs']['value'] == 2
    st, b, _ = get(app['port'], '/api/ping')
    assert (
        json.loads(b)['settings'] == config.load(str(app['t'] / 'app.json'), environ={})['sha']
    )  # a second start still finds it


@pytest.mark.parametrize(
    'value, cores, invalid, shown',
    [
        ('12', 8, False, True),  # above the cores, within 1–16: the hint
        ('8', 8, False, False),  # not above the cores
        ('99', 16, False, False),  # outside the range: the refusal alone (a 16-core computer, a top of 16)
        ('17', 8, False, False),  # outside the range on a smaller computer too
        ('12', 8, True, False),  # while the box shows a refusal
        ('12.5', 8, False, False),
        ('', 8, False, False),
    ],
)
def test_the_cores_hint_never_shows_beside_a_refusal(tmp_path, value, cores, invalid, shown):
    """The hint is advice for a value the page would save: above the cores and within the field's range (settings.js hint())."""
    from test_dates import js_runner, js_file_cmd
    import subprocess

    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    src = open(os.path.join(config.HERE, 'settings.js'), encoding='utf-8').read()
    a = src.index('function hint(')
    b = src.index('\n}\n', a) + 3
    code = (
        src[a:b] + f'const h = {{hidden: true}}, input = {{value: {json.dumps(value)}, min: "1", max: "16", '
        f'getAttribute: k => {json.dumps("true" if invalid else None)}}};\n'
        'hint({querySelector: s => s === ".st-hint" ? h : input}, ' + str(cores) + ');\n'
        '(typeof print === "function" ? print : console.log)(JSON.stringify(!h.hidden));'
    )
    out = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) is shown
