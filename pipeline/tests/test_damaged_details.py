"""test_damaged_details.py: a run whose own details can't be used (webapp/runmeta.py): it stays in the list under a name a person knows, its page opens
and says so, and nothing can be started, sent or shipped from it, by the page or by a request sent straight to the app. No book, no model.

    python -m pytest tests/test_damaged_details.py -q
"""

import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs  # noqa: E402
from test_batches import body as card, ready_batch, refill  # noqa: E402
from test_spend import run_folder  # noqa: E402
from test_webapp import app, free_port, get, settings, setup, unver, wait  # noqa: E402,F401  (fixtures)
from test_webapp_checks import js  # noqa: E402
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import home as HM  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runmeta as RM  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import server as W  # noqa: E402
from webapp import spend as SP  # noqa: E402

SHA = 'a' * 64
GOOD = {'status': 'done', 'original': {'file': 'The Atlas.pdf', 'sha256': SHA, 'pages': 12}}
RECORD = {'document': {'file': 'The Atlas.pdf', 'sha256': SHA, 'pages': 12}, 'run': {}}
RAW = ['', '{', '[]', '"text"', '3', 'true', 'null', '\x00']
WRONG = ['The Atlas.pdf', ['x'], 3, True]
INTAKE = [json.dumps({**GOOD, 'original': x}) for x in WRONG] + [
    json.dumps({**GOOD, 'original': {**GOOD['original'], 'sha256': x}}) for x in ([], {}, 3, True)
]
INTAKE += [
    json.dumps({**GOOD, k: 'text'}) for k in ('flags', 'settings', 'triage', 'reread', 'review', 'ocr_layer_test')
]
INTAKE += [json.dumps({**GOOD, 'status': ['stopped']}), json.dumps({**GOOD, 'triage': {'pages': []}})]
RUN = [json.dumps({'source': x}) for x in WRONG] + [json.dumps({'estimate': 'x'}), json.dumps({'usage': [1]})]
REC = [json.dumps({**RECORD, 'document': x}) for x in WRONG] + [json.dumps({**RECORD, 'run': 'x'})]
BAD = [(RM.INTAKE, x) for x in RAW + INTAKE] + [(RM.RUN, x) for x in RAW + RUN] + [(RM.RECORD, x) for x in RAW + REC]


def put(R, file, text):
    path = os.path.join(str(R), file)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def folder(t, file, text, label='t1', **extra):
    """A run folder that is whole but for one file."""
    R = t / 'runs' / 'The_Atlas' / label
    os.makedirs(R, exist_ok=True)
    if file != RM.RECORD:
        put(R, RM.INTAKE, json.dumps(GOOD))
        put(R, RM.RUN, json.dumps({'source': GOOD['original']}))
    for name, data in extra.items():
        put(R, name.replace('__', '.'), json.dumps(data))
    put(R, file, text)
    return str(R)


# ------------------------------------------------------------------ what counts as damaged
@pytest.mark.parametrize('file,text', BAD)
def test_every_wrong_shape_is_damaged_and_still_listed(setup, file, text):
    s = settings(setup)
    R = folder(setup, file, text)
    assert RM.damaged(R) == file
    row = next(r for r in HM.index(s)['runs'] if r['run'] == 'The_Atlas/t1')
    assert row['status'] == row['words'] == RM.UNAVAILABLE and row['book'] == 'The Atlas'
    assert row['cost'] is None and row['pages'] is None and not row['finished'] and HM.group_of(row) == 'in-progress'
    assert row == next(r for r in HM.index(s)['runs'] if r['run'] == 'The_Atlas/t1')  # from the kept list too
    assert RN.waiting(R) is False and RN.pending(s, R) is True
    st = RN.pending_state(s, 'The_Atlas/t1', R)
    assert st['phase'] == 'damaged' and not any(st[k] for k in ('estimate', 'spend', 'retry', 'language', 'sent'))
    assert st['failure']['next'] == [] and st['title'] == 'The Atlas' and [x[0] for x in st['facts']][-1] == 'Run Name'
    page = W.waiting_page('The_Atlas/t1', R, s, first={'run': st})
    assert '>The Atlas<' in page
    HM.page(s)
    for call in (
        lambda: RM.refuse(R),
        lambda: NR.again_estimate(s, 'The_Atlas/t1', R),
        lambda: jobs.create(s['jobs'], 'review', 'The_Atlas/t1', ['true'], {}, R=R),
    ):
        with pytest.raises(ValueError):
            call()
    with pytest.raises(SP.Refused, match="details can't be read"):
        SP.authorize(s, 'workorder', 'The_Atlas/t1', R, 'x')


@pytest.mark.parametrize(
    'intake',
    [
        None,  # INTAKE=off
        {},
        {'status': None, 'original': None, 'flags': None},
        GOOD,
        {'status': 'skipped', 'original': {'file': 'x.pdf', 'sha256': SHA, 'pages': None}},
        {**GOOD, 'original': {**GOOD['original'], 'pages': '1,234'}, 'anything': 'new'},
    ],
)
def test_a_missing_or_older_file_is_not_damaged(setup, intake):
    R = folder(setup, RM.RUN, '{}')
    if intake is None:
        os.remove(os.path.join(R, RM.INTAKE))
    else:
        put(R, RM.INTAKE, json.dumps(intake))
    assert RM.damaged(R) is None and RM.refusal(R, 'apply') is None


@pytest.mark.parametrize('text', RAW + INTAKE)
def test_a_finished_run_is_described_by_its_record(setup, text):
    """A damaged intake.json beside a good record leaves its row; what reads intake.json for its work is refused."""
    s = settings(setup)
    R = folder(setup, RM.INTAKE, text, record__json=RECORD)
    row = next(r for r in HM.index(s)['runs'] if r['run'] == 'The_Atlas/t1')
    assert row['finished'] and row['status'] != RM.UNAVAILABLE and row['pages'] == 12
    assert RN.state(s, 'The_Atlas/t1', R)['ocr'] is None
    RN.ocr_recorded(R)
    W.no_dashboard('The_Atlas/t1', R, s=s)
    assert RM.refusal(R, 'withdraw') is None and RM.refusal(R, 'stop') is None
    assert all(RM.refusal(R, x) == RM.REFUSED for x in ('review', 'apply', 'ship', 'replay', 'ocr'))


# ------------------------------------------------------------------ the original PDF, for an action
@pytest.mark.parametrize('text', RAW + INTAKE + ['{}', json.dumps({'original': {'file': 'x.pdf'}})])
def test_the_audit_names_the_original_only_when_there_was_no_intake(setup, text):
    """The audit was made from the intake's own PDF when there was one, so its name for the PDF must never stand in for a damaged one."""
    s = settings(setup)
    pdf = setup / 'samples' / 'x.pdf'
    pdf.write_bytes(b'%PDF-1.4 x')
    src = {'source': {'sha256': BK.sha_file(str(pdf)), 'file': 'x.pdf'}}
    R = folder(setup, RM.RUN, '{}', workorder__ai__json={})
    put(R, os.path.join('_audit', 'digest.json'), json.dumps(src))
    os.remove(os.path.join(R, RM.INTAKE))
    assert RN.first_original(s, R) == (str(pdf), None)
    put(R, RM.INTAKE, text)
    assert RN.first_original(s, R) == (None, RM.REFUSED)
    put(R, 'review.json', '{}')
    with pytest.raises(ValueError, match="details can't be read"):
        RN.start_first_apply(s, 'The_Atlas/t1', R)


# ------------------------------------------------------------------ the values pages show
@pytest.mark.parametrize(
    'value,want',
    [(3, 3), ('1,234', 1234), (' 7 ', 7), (0, None), (-2, None), (True, None), (False, None), (2.5, None)]
    + [(x, None) for x in ('', 'abc', '-3', '1.5', '9' * 40, '²', None, [], {}, [4])],
)
def test_page_counts(value, want):
    assert RM.pages(value) == want


@pytest.mark.parametrize(
    'value,want',
    [('a b.pdf', 'a b.pdf'), ('/Users/kim/x.pdf', 'x.pdf'), ('C:\\kim\\x.pdf', 'x.pdf'), ('a\u202eb.pdf', 'ab.pdf')]
    + [(x, '') for x in ('..', '.', '/', '', None, 3, True, [], {}, ['a.pdf'])],
)
def test_file_names(value, want):
    assert RM.name(value) == want


@pytest.mark.parametrize('entry', ['x', ['x'], 3, True, None, {'pages': True}, {'pages': 'x'}, {'pages': [1]}])
def test_the_kept_list_of_pdfs_may_hold_anything(setup, entry):
    s = settings(setup)
    R = folder(setup, RM.INTAKE, json.dumps({'original': {'file': 'The Atlas.pdf', 'sha256': SHA}}))
    put(s['jobs'], 'books-cache.json', json.dumps({SHA: entry}))
    row = HM.row_of(s, 'The_Atlas/t1', R)
    assert row['pages'] is None and row['book'] == 'The Atlas' and row['status'] != RM.UNAVAILABLE
    assert RN.long_book(s, 'The_Atlas/t1', R, js=[{'book_sha': SHA}]) is None
    put(s['jobs'], 'books-cache.json', '[1]')
    assert HM.row_of(s, 'The_Atlas/t1', R)['pages'] is None


def test_a_name_is_escaped_and_never_a_path(setup):
    s = settings(setup)
    put(folder(setup, RM.INTAKE, '[]'), RM.RUN, json.dumps({'source': {'file': '/private/kim/<b>x</b>.pdf'}}))
    page = HM.page(s)
    assert '<b>x' not in page and 'private' not in page and page.count(RM.UNAVAILABLE) == 1


def test_a_folder_that_breaks_the_list_is_still_shown(setup, monkeypatch):
    s = settings(setup)
    folder(setup, RM.INTAKE, json.dumps(GOOD))
    real = HM.row_of
    monkeypatch.setattr(HM, 'row_of', lambda *a, **k: 1 / 0)
    assert [r['words'] for r in HM.index(s)['runs']] == [RM.UNAVAILABLE]
    monkeypatch.setattr(HM, 'row_of', real)
    assert HM.index(s)['runs'][0]['words'] != RM.UNAVAILABLE  # looked at again: never kept


def test_an_earlier_job_never_gives_it_an_action(setup):
    s = settings(setup)
    R = folder(setup, RM.INTAKE, '[]')
    for status in ('needs-spend', 'failed', 'interrupted', 'done'):
        put(
            s['jobs'],
            'j1.json',
            json.dumps({'id': 'j1', 'kind': 'estimate', 'run': 'The_Atlas/t1', 'status': status, 'dir': R, 'argv': []}),
        )
        assert HM.index(s)['runs'][0]['words'] == RM.UNAVAILABLE, status


def test_a_cost_is_worked_out_from_what_is_whole():
    rd = {'record.json': 'x', 'run.json': ['x'], 'attempts.json': {'a': 1}}
    a = costs.actual('/none', rd=lambda p: rd.get(os.path.basename(p)))
    assert a['usd'] == 0 and a['finished'] is False
    for pages in ('1,234', [3], {}):
        rec = {'document': {'pages': pages}, 'run': {'usage': {'cost_usd': 1.0}}}
        assert costs.actual('/none', rec)['usd'] == 1.0


# ------------------------------------------------------------------ a batch
@pytest.mark.parametrize(
    'file,text', [(RM.INTAKE, '"x"'), (RM.INTAKE, '{'), (RM.RUN, '[]'), (RM.RECORD, '{"document": 3}')]
)
def test_a_batch_with_such_a_pdf_is_never_sent(setup, monkeypatch, file, text):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, test_batch_from='v8-p7a')
    ready_batch(setup, s)
    before = BT.state(s, 'bb')
    assert before['phase'] == 'ready' and before['spend']['ok'] and before['damaged'] == []
    name = before['books'][0]['name']
    put(setup / 'runs' / 'batches' / 'bb' / name, file, text)
    st = BT.state(s, 'bb')
    assert (
        st['damaged'] == [before['books'][0]['book']] and st['flagged'] == [name] and st['totals']['books_to_send'] == 1
    )
    assert st['spend']['ok'] is False and before['books'][0]['book'] in st['spend']['why']
    assert st['books'][0]['status'] == RM.UNAVAILABLE and st['books'][0]['tone'] == 'person'
    assert RM.UNAVAILABLE in BT.page(s, 'bb') and NR.folder_shas(str(setup / 'runs' / 'batches' / 'bb'))[0] is not None
    for fingerprint in (before['fingerprint'], st['fingerprint']):
        with pytest.raises(ValueError, match="can't be read, so this batch can't be sent"):
            BT.spend(s, 'bb', {'fingerprint': fingerprint})
    with pytest.raises(ValueError, match="details can't be read"):
        BT.answer_language(s, 'bb', name, 'eng')
    assert not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'batch']
    with_new = {j['run'].split('/')[-1] for j in BT.again(s, 'bb')}
    assert name not in with_new and len(with_new) == 1


STOPPED = json.dumps({**GOOD, 'status': 'stopped', 'flags': []})


def three(setup, monkeypatch, first, second=None):
    """The state and "This Batch" card of a batch of three PDFs, the first (and the second) with this intake.json."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, test_batch_from='v8-p7a')
    names = []
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)][:3], 'bb'):
        jobs.update(s['jobs'], j['id'], status='done', exit=0)
        names.append(j['run'].split('/')[-1])
        run_folder(setup, name='batches', label=f'bb/{names[-1]}', worst=0.6)
    for name, text in zip(names, (first, second), strict=False):
        if text:
            put(setup / 'runs' / 'batches' / 'bb' / name, RM.INTAKE, text)
    st = BT.state(s, 'bb')
    return st, card(setup, st)


@pytest.mark.parametrize(
    'first,second,said',
    [
        (STOPPED, None, '1 PDF stopped and needs a person: it is not sent. Its page says why.'),
        (STOPPED, STOPPED, "2 PDFs stopped and need a person: they are not sent. Each PDF's page says why."),
    ],
)
def test_a_stopped_pdf_is_not_sent_with_the_others(setup, monkeypatch, first, second, said):
    st, h = three(setup, monkeypatch, first, second)
    assert st['phase'] == 'ready' and st['spend']['ok'] and st['damaged'] == []
    assert f'<p>{said}</p>' in h and 'id="bt-spend"' in h


@pytest.mark.parametrize(
    'first,second,said',
    [
        ('"x"', None, '1 PDF stopped and needs a person. Its page says why.'),
        ('"x"', STOPPED, "2 PDFs stopped and need a person. Each PDF's page says why."),
        ('"x"', '[]', "2 PDFs stopped and need a person. Each PDF's page says why."),
    ],
)
def test_a_batch_that_cannot_be_sent_never_implies_that_the_rest_is(setup, monkeypatch, first, second, said):
    st, h = three(setup, monkeypatch, first, second)
    assert st['phase'] == 'ready' and st['spend']['ok'] is False and st['totals']['books_to_send'] >= 1
    assert f'<p>{said}</p>' in h and 'not sent' not in h and 'bt-spend' not in h
    assert "so this batch can't be sent" in re.search(r'id="bt-why">(.*?)</p>', h).group(1)


@pytest.mark.parametrize('damaged', [[], ['A']])
@pytest.mark.parametrize(
    'phase,spend,others',
    [
        ('ready', {'ok': True}, True),
        ('ready', {'ok': False, 'code': 'limit', 'why': 'w', 'advice': 'a'}, False),
        ('ready', {'ok': False, 'code': 'credit', 'why': 'w'}, False),
        ('ready', {'ok': False, 'code': 'no_credit', 'why': 'w'}, False),
        ('ready', None, False),
        ('missing', None, False),
        ('needs-spend', None, False),
        ('stopped', None, False),
        ('language', None, False),
        ('estimating', None, False),
        ('running', None, True),
        ('review', None, True),
    ],
)
def test_not_sent_is_said_only_beside_pdfs_that_are(tmp_path, phase, spend, others, damaged):
    st = {'phase': phase, 'books': [], 'flagged': ['a'], 'damaged': damaged, 'to_review': [], 'totals': {}}
    h = card(tmp_path, {**st, 'spend': spend})
    assert ('needs a person: it is not sent. Its page says why.' in h) == (others and not damaged)
    assert ('needs a person. Its page says why.' in h) == (not others or bool(damaged))


@pytest.mark.parametrize('code', [None, 0, 3])
def test_an_interrupted_batch_has_no_blank_exit_code(tmp_path, code):
    job = {'id': 'j1', 'status': 'interrupted', 'exit': code}
    h = card(tmp_path, {'phase': 'stopped', 'books': [], 'flagged': [], 'to_review': [], 'totals': {}, 'job': job})
    assert re.findall('<li>(.*?)</li>', h) == ([] if code is None else [f'Exit code: {code}']) + [
        'Full log: runs/.app/jobs/j1.log'
    ]


# ------------------------------------------------------------------ the app itself
def test_the_page_opens_and_every_request_is_refused(app, setup):
    port = app['port'] if isinstance(app, dict) else app
    cases = {
        'a': (RM.INTAKE, '"x"', {}),
        'b': (RM.INTAKE, '{', {'workorder__ai__json': {}, 'review__json': {}}),
        'c': (RM.RECORD, '{"document": "x"}', {}),
        'd': (RM.RUN, '[]', {}),
    }
    for label, (file, text, extra) in cases.items():
        R = folder(setup, file, text, label, **extra)
        before = {n: os.stat(os.path.join(R, n)).st_mtime_ns for n in os.listdir(R)}
        status, page = js_page(port, f'/run/The_Atlas/{label}/')
        assert status == 200 and '>The Atlas<' in page, label
        status, st = js(port, 'GET', f'/api/run/The_Atlas/{label}')
        assert status == 200 and st['phase'] == 'damaged', label
        for act in W.ACTIONS:
            status, d = js(
                port, 'POST', f'/api/run/The_Atlas/{label}/{act}', {'by': 'Kim', 'confirm': 'x', 'reason': 'x'}
            )
            if act in RM.FREE:
                assert status in (200, 409) and d.get('error') != RM.REFUSED, (label, act)
            else:
                assert (status, d) == (409, {'error': RM.REFUSED}), (label, act)
        assert before == {n: os.stat(os.path.join(R, n)).st_mtime_ns for n in os.listdir(R)}
    status, page = js_page(port, '/')
    assert status == 200 and len(re.findall(f'>{RM.UNAVAILABLE}<', page)) == len(cases)


def js_page(port, path):
    from test_webapp_checks import req

    status, body, _ = req(port, 'GET', path)
    return status, body.decode('utf-8')


def test_the_panel_offers_nothing(tmp_path):
    """panel.js's own drawing of the state: the words, a way to the batch, and no button."""
    import subprocess

    from test_dates import js_file_cmd

    src = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    cut = lambda a, b: src[src.index(a) : src.index(b, src.index(a))]
    st = RM.state({'test': False, 'batch': None}, None)
    batch = RM.state({'test': False, 'batch': 'b 1'}, 'b 1')
    code = (
        'const NEXT = {}, esc = x => String(x);\n'
        + cut('function failureCard(f)', 'function dictEstimateBlock')
        + cut('function pendingBlock(s)', "  if (s.phase === 'outside')")
        + '}\n'
        + f'console.log(pendingBlock({json.dumps(st)}) + "\\n" + pendingBlock({json.dumps(batch)}));'
    )
    out = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, check=True).stdout
    assert out.count(RM.UNAVAILABLE) == 2 and '<button' not in out and out.count('/batch/b%201/') == 1
    assert '<details' not in out and 'Details</summary>' not in out  # it holds no detail, so there is no fold to open


@pytest.mark.parametrize(
    'details,items',
    [
        (None, []),
        ({}, []),
        ({'step': '', 'exit': None, 'line': '', 'record': None, 'command': '', 'note': '', 'log': ''}, []),
        ({'exit': 0}, ['Exit code: 0']),
        ({'step': 'apply'}, ['Step: apply']),
        ({'line': 'x < y'}, ['Message: <code>x < y</code>']),
        ({'record': 'run.json'}, ['Recorded in: run.json']),
        ({'command': 'python3 app.py'}, ['From the terminal: <code>python3 app.py</code>']),
        ({'note': 'A note.'}, ['A note.']),
        ({'step': 'apply', 'exit': 3, 'log': 'j1.log'}, ['Step: apply', 'Exit code: 3', 'Full log: j1.log']),
    ],
)
def test_a_failure_has_a_fold_only_for_details_it_holds(tmp_path, details, items):
    import subprocess

    from test_dates import js_file_cmd

    src = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    start = src.index('function failureCard(f)')
    code = (
        'const NEXT = {}, esc = x => String(x);\n'
        + src[start : src.index('function dictEstimateBlock', start)]
        + f'console.log(failureCard({json.dumps({"headline": "It stopped", "todo": "Try again.", "details": details})}));'
    )
    out = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, check=True).stdout
    assert '<h4>What You Can Do</h4><p>Try again.</p>' in out and out.count('<div') == out.count('</div>') == 1
    assert out.count('<details id="pp-fail-d"><summary>Details</summary>') == out.count('</details>') == bool(items)
    assert re.findall('<li>(.*?)</li>', out) == items
