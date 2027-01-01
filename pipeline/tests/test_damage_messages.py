"""test_damage_messages.py: what a person reads about a damaged file (lib/damage.py), on every page that shows it: which file, what is wrong as far as it
is known, the money, and a next step that works. A page never offers a step that would be refused, and a file that is only missing is never called
damaged. No book, no model.

    python -m pytest tests/test_damage_messages.py -q
"""

import json
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
import test_dates  # noqa: E402
from lib import costs, damage  # noqa: E402
from lib.staffwords import CHARGES, PAID_AGAIN, PERSISTS, REPORT  # noqa: E402
from lib.titles import title_case  # noqa: E402
from test_batches import body, refill  # noqa: E402
from test_damaged_details import folder, kept_job, put  # noqa: E402
from test_spend import run_folder  # noqa: E402
from test_unreadable_costs import two_pdfs  # noqa: E402,F401  (a fixture)
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from test_webapp_held import held_run  # noqa: E402
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import home as HM  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runmeta as RM  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import savedrun as SV  # noqa: E402
from webapp import spend as SP  # noqa: E402

GOOD = {'status': 'done', 'original': {'file': 'The Atlas.pdf', 'sha256': 'a' * 64, 'pages': 12}}


# ------------------------------------------------------------------ what is wrong
@pytest.mark.parametrize(
    'data,reason',
    [
        (b'', damage.EMPTY),
        (b' \n', damage.EMPTY),
        (b'{', damage.CUT),
        (b'{"a": 1,', damage.CUT),
        (b'{"a": "x', damage.CUT),
        (b'{"a": tr', damage.CUT),
        (b'[1, 2', damage.CUT),
        (b'{"a": 1}}', damage.UNREADABLE),
        (b'{a: 1}', damage.UNREADABLE),
        (b'\xff\xfe\x00', damage.UNREADABLE),
        (b'[' * 200_000, damage.UNREADABLE),
        (b'null', damage.MISSING),
        (b'{}', None),
        (b'3', None),
    ],
    ids=lambda x: repr(x)[:20],
)
def test_a_reason_is_given_only_as_far_as_it_is_known(tmp_path, data, reason):
    path = tmp_path / 'x.json'
    path.write_bytes(data)
    assert damage.file_reason(str(path)) == reason
    if len(data) < 1000 and reason == damage.CUT:
        assert damage.file_reason(str(path)) != damage.UNREADABLE


COSTS = [
    ('{', damage.CUT),
    ('', damage.EMPTY),
    ('[{"cost_usd": "1"}]', damage.AMOUNT),
    ('[{"cost_usd": -1}]', damage.AMOUNT),
    ('[3]', damage.INVALID),
    ('{"a": 1}', damage.INVALID),
]


@pytest.mark.parametrize('text,reason', COSTS)
def test_the_reason_for_a_cost_record(tmp_path, text, reason):
    R = str(tmp_path / 'bb' / 'one')
    put(R, 'attempts.json', text)
    assert damage.costs_reason(R) == reason and f'is damaged: {reason}. {damage.CAUSE}' in damage.pdf_costs(R).meaning
    put(R, 'run.json', '')
    assert damage.costs_reason(R) == (reason if reason == damage.EMPTY else damage.SEVERAL)


@pytest.mark.parametrize(
    'usd,said',
    [
        (1.14, 'At least $1.14 was spent'),
        (0.005, 'At least $0.01 was spent'),
        (0.0012, 'At least $0.0012 was spent'),
        (0.00001, "The amount spent on this PDF isn't known"),
        (0, "The amount spent on this PDF isn't known"),
    ],
)
def test_a_known_amount_is_said_and_never_as_nothing(tmp_path, usd, said):
    R = str(tmp_path / 'bb' / 'one')
    put(R, 'run.json', json.dumps({'model': 'x', 'usage': {'cost_usd': usd}}))
    put(R, 'attempts.json', '{')
    text = damage.pdf_costs(R).meaning
    assert said in text and '$0.00 ' not in text and CHARGES in text


# ------------------------------------------------------------------ every message
def every_message(tmp_path):
    """(what it is, the message, whether it is about damage, whether staff have a step)."""
    B = str(tmp_path / 'batches' / 'bb')
    R = os.path.join(B, 'two')
    put(R, 'run.json', json.dumps({'model': 'x', 'usage': {'cost_usd': 1.14}}))
    put(R, 'attempts.json', '{')
    put(B, 'trashed.json', '{')
    titles = {R: 'Two'}
    yield 'pdf', damage.pdf_costs(R), True, True
    yield 'pdf, terminal', damage.pdf_costs(R, terminal=True), True, True
    yield 'batch', damage.batch_costs(B, titles), True, True
    yield 'batch, free', damage.batch_costs(B, titles, ['Two', 'Three']), True, True
    yield 'batch, terminal', damage.batch_costs(B, titles, terminal=True), True, True
    for reason in (damage.EMPTY, damage.CUT, damage.UNREADABLE, damage.INVALID, damage.MISSING):
        for of_batch in (False, True):
            for acted in (False, True):
                yield f'run {reason}', damage.run_details(R, reason, of_batch, acted), True, True
        yield 'batch details', damage.batch_details(reason), True, True
        yield 'batch list', damage.batch_list(reason), True, True
        for whose in ('batch', 'pdf', 'its batch', ''):
            for acted in ('', 'started', 'moved', 'recovered'):
                step = not whose or acted not in ('moved', 'recovered')
                yield f'job {whose} {acted}', damage.job(reason, whose, True, acted), True, step
    yield 'list and details', damage.batch_list(), True, True
    yield 'runs', damage.batch_runs([('Two', damage.CUT)]), True, True
    yield 'runs, no others', damage.batch_runs([('Two', damage.CUT), ('Three', damage.EMPTY)], others=False), True, True
    yield 'no batch details', damage.batch_details(None), False, True
    yield 'no list', damage.batch_list(missing=True), False, True
    yield 'no file', damage.batch_file('Two', missing=True), False, True
    yield 'another file', damage.batch_file('Two', missing=False), False, True
    yield 'earlier job', damage.earlier_job(), False, True


def test_every_message_has_its_parts_in_order(tmp_path):
    for what, said, damaged, step in every_message(tmp_path):
        text = said.text
        assert title_case(said.heading) == said.heading, what
        assert ('damaged' in text) is damaged and (
            damage.CAUSE in text or "The app can't tell what" in text
        ) is damaged, what
        sentences = re.split(r'(?<=[.!?]) ', text)
        assert len(sentences) == len(set(sentences)), (what, text)  # nothing twice
        assert not re.search(r'\.jsonl?|\.txt|\bNone\b|looks after|administrator|needs|further|go on\b', text), what
        assert text[0].isupper() and text.endswith('.') and '  ' not in text and '..' not in text, what
        if 'terminal' in what:
            continue
        assert text.count("report the issue to the app's developers") + text.count(REPORT) == 1, what
        assert text.endswith(PERSISTS if step else REPORT), (what, text)
        if 'new run' in text.casefold() or 'new batch' in text:  # paying again is said next to the step
            assert PAID_AGAIN in text or damage.CHARGED_AGAIN in text, what
        if 'details' in text and 'are damaged: ' in text and 'match' not in text:
            assert ': it ' not in text, (what, text)  # "the saved details are damaged: the file is empty"


def test_a_free_step_comes_first_and_says_that_it_is_free(tmp_path):
    B = str(tmp_path / 'bb')
    put(os.path.join(B, 'two'), 'attempts.json', '{')
    steps = damage.batch_costs(B, {}, ['Two']).steps
    assert steps.startswith(f'To finish "Two" from the AI\'s saved reply, select "{damage.FINISH}". {damage.FREE} ')
    assert steps.index(damage.FREE) < steps.index('New run of this PDF')


def test_long_lists_of_pdfs_are_cut_with_their_number(tmp_path):
    B = str(tmp_path / 'bb')
    for n in range(8):
        put(os.path.join(B, f'pdf{n}'), 'attempts.json', '{')
    said = damage.batch_costs(B).meaning
    assert 'of 8 PDFs are damaged: ' in said and 'and 3 more.' in said and '"pdf5"' not in said


def test_a_pdf_in_the_trash_is_named_the_same_way_in_a_list(tmp_path):
    B = tmp_path / 'batches' / 'b'
    (B / 'one').mkdir(parents=True)
    (B / 'one' / 'run.json').write_text('{')
    row = {'name': 'two', 'cost_usd': 1.0, 'cost_unreadable': True, 'cost_damage': damage.EMPTY, 'pdf': 'Birds'}
    (B / costs.TRASH_COSTS).write_text(json.dumps([row]))
    assert '"Birds", which is in the Trash (it is empty).' in damage.batch_costs(str(B)).text


def test_a_missing_or_older_file_is_never_called_damaged(two_pdfs):  # noqa: F811
    s, B, names = two_pdfs
    run = f'batches/bb/{names[1]}'
    R = os.path.join(B, names[1])
    for name in ('attempts.json', 'language_run.json', 'page_reads_run.json'):
        assert not os.path.exists(os.path.join(R, name))
    put(R, 'run.json', '{"usage": {"cost_usd": null}}')  # an older version's
    assert not costs.unreadable(R) and RM.damaged(R) is None and SV.costs_card(s, run, R) is None
    assert 'damaged' not in body_of(BT.state(s, 'bb')) and SV.held_card(s, run) is None


# ------------------------------------------------------------------ the pages
def body_of(st):
    return json.dumps({k: st[k] for k in ('spend', 'costs_refused', 'job_held')})


def drawn(tmp_path, call, states):
    """panel.js's own drawing of each state: its HTML."""
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    cut = lambda a, b: js[js.index(a) : js.index(b, js.index(a))]
    code = (
        "const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');\n"
        "const cap = t => t, sn = t => t, fmtDay = t => t, running = () => false, droppedLine = () => '';\n"
        "const costLines = () => '', cautionLine = () => '', costIds = () => '', aiCheckBlock = () => '', "
        'heldBlock = () => \'<button data-act="ask">\';\n'
        + cut('function actions(s)', 'function bringBlock(s)')
        + cut('function waitingBlock(s)', 'function heldBlock(h)')
        + cut('const NEXT = {', '// "Language of the Scanned Pages" (D4)')
        + cut('const PHASE = ', '\n')
        + '\nfunction heading(st) {\n'
        + cut('const refused = (st.job_held', 'h = setupBlock() + \'<h3 id="pp-cur"').rstrip().removesuffix(',')
        + ';\nreturn above; }\n'
        + f'(typeof print === "function" ? print : console.log)(JSON.stringify({json.dumps(states)}.map({call})));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def heading(html):
    return re.search(r'<h3 id="bt-phase".*?>(.*?)</h3>', html)[1]


def credit(monkeypatch, usd):
    monkeypatch.setattr(SP, 'credit_read', lambda s: usd)
    monkeypatch.setattr(SP, 'check_credit', lambda s: {'usd': usd})


def test_the_heading_says_whether_the_batch_can_start(two_pdfs, tmp_path, monkeypatch):  # noqa: F811
    """Every reason that keeps "Start remediation" away changes the heading too, and the reason is on the page once."""
    s, B, names = two_pdfs
    room = {**s, 'limits': {'per_batch_usd': 100.0, 'per_book_usd': 50.0}}
    lists, meta = BT.list_path(s, 'bb'), BT.meta_path(s, 'bb')

    def look(settings_=room):
        st = BT.state(settings_, 'bb')
        return st, body(tmp_path, st)

    def refused(code, settings_=room):
        st, html = look(settings_)
        assert st['phase'] == 'ready' and st['spend']['code'] == code, st['spend']
        assert heading(html) == 'Not Ready to Start' and 'data-act="spend"' not in html, code
        why = (st['spend'].get('card') or {}).get('meaning') or st['spend']['why']
        assert html.count(why.replace('&', '&amp;')) == 1, (code, html)
        return html

    def offered():
        st, html = look()
        assert st['spend']['ok'] and heading(html) == 'Ready to Start' and 'data-act="spend"' in html

    offered()
    refused('limit', s)
    details = {name: json.load(open(os.path.join(B, name, 'run.json'), encoding='utf-8')) for name in names}
    for left, code in ((0.1, 'credit'), (None, 'no_credit')):  # the credit that the estimates were made with
        for name, run in details.items():
            estimate = {**run['estimate'], 'credit_available_usd': left}
            put(B, f'{name}/run.json', json.dumps({**run, 'estimate': estimate}))
        credit(monkeypatch, left)
        html = refused(code)
        if code == 'credit':  # a new estimate reads the credit again
            assert 'Credit must be added to the AI service account. Then select "Get new estimates".' in html
            assert re.findall('data-act="(.*?)"', html) == ['again']
    credit(monkeypatch, 50.0)
    offered()
    for name, run in details.items():
        put(B, f'{name}/run.json', json.dumps(run))
    for path, text in (
        (os.path.join(B, names[1], 'attempts.json'), '{'),
        (os.path.join(B, names[1], RM.INTAKE), '{'),
        (os.path.join(B, 'trashed.json'), '{'),
        (lists, open(lists, encoding='utf-8').read().rsplit('\n', 2)[0] + '\n'),
        (lists, None),
    ):
        was = open(path, encoding='utf-8').read() if os.path.exists(path) else None
        if text is None:
            os.remove(path)
        else:
            put(os.path.dirname(path), os.path.basename(path), text)
        html = refused('damaged')
        assert html.count('<h4>Next Steps</h4>') == 1 and 'What You Can Do' not in html
        os.remove(path) if was is None else put(os.path.dirname(path), os.path.basename(path), was)
        offered()
    whole = open(meta, encoding='utf-8').read()
    put(os.path.dirname(meta), os.path.basename(meta), '{')
    st, html = look()
    assert heading(html) != 'Ready to Start' and 'data-act="spend"' not in html
    put(os.path.dirname(meta), os.path.basename(meta), whole)
    jid = kept_job(s, 1, 'batches/bb', status='runing', kind='batch')
    refused('damaged')
    os.remove(jobs.path(s['jobs'], jid))
    offered()


def test_names_are_escaped_on_the_batch_page(two_pdfs, tmp_path):  # noqa: F811
    s, B, names = two_pdfs
    put(os.path.join(B, names[0]), 'attempts.json', '{')
    st = BT.state(s, 'bb')
    odd = damage.batch_costs(B, {os.path.join(B, names[0]): '<img src=x onerror=1>'})
    html = body(tmp_path, {**st, 'costs_refused': {**odd.card(), 'finish': 0}, 'spend': None, 'phase': 'missing'})
    assert '<img' not in html and '&lt;img src=x' in html
    (panel,) = drawn(tmp_path, 'pendingBlock', [{'phase': 'estimate', 'job_held': {**odd.card(), 'todo': '<b>x</b>'}}])
    assert '<img' not in panel and '<b>' not in panel and '&lt;b>x' in panel.replace('&gt;', '>')


# ------------------------------------------------------------------ a job that may still be running
@pytest.mark.parametrize('own', ['batches/bb', 'the first PDF'])
def test_a_batch_with_such_a_job_offers_no_step_that_is_refused(two_pdfs, tmp_path, own):  # noqa: F811
    s, B, names = two_pdfs
    s = {**s, 'limits': {'per_batch_usd': 100.0, 'per_book_usd': 50.0}}
    run = own if own == 'batches/bb' else f'batches/bb/{names[0]}'
    before = BT.state(s, 'bb')
    kept_job(s, 1, run, status='runing', kind='batch' if run == own else 'estimate')
    st = BT.state(s, 'bb')
    card = st['job_held']
    assert before['job_held'] is None and st['phase'] == 'ready' and st['spend']['ok'] is False
    assert card == st['spend']['card'] and card['heading'] == damage.JOB_HEADING
    assert "The saved details of one of this batch's jobs are damaged" in card['meaning'] and st['again'] is False
    assert ('It may still be sending AI requests.' in card['meaning']) is (run == own)  # an estimate sends none
    for phase in ('ready', 'missing', 'needs-spend', 'stopped', 'language', 'review'):
        html = body(tmp_path, {**st, 'phase': phase, 'spend': st['spend'] if phase == 'ready' else None})
        assert html.count(card['meaning'].replace('&', '&amp;')) == 1, phase
        assert set(re.findall('data-act="(.*?)"', html)) <= {'dismiss'}, phase
    for act in (
        lambda: BT.spend(s, 'bb', {'fingerprint': st['fingerprint']}),
        lambda: BT.again(s, 'bb'),
        lambda: SV.start_batch(s, 'bb'),
    ):
        with pytest.raises(ValueError, match="one of this batch's jobs are damaged: .* Nothing was started or changed"):
            act()


def test_the_next_step_for_a_held_batch_works(two_pdfs):  # noqa: F811
    """ "New run of this PDF" for each PDF, and the PDFs uploaded again in a new batch, while the hold lasts."""
    s, B, names = two_pdfs
    kept_job(s, 1, 'batches/bb', status='runing', kind='batch')
    assert '"New run of this PDF"' in BT.state(s, 'bb')['job_held']['todo']
    for name in names:
        run = f'batches/bb/{name}'
        assert HM.can_new_run(s, next(r for r in HM.index(s)['runs'] if r['run'] == run), set())
        job = NR.start_estimate(s, [], None, 'Once more', from_run=run)
        assert job['kind'] == 'estimate' and SV.held_card(s, job['run']) is None
        jobs.update(s['jobs'], job['id'], status='done', exit=0)
    refill(os_path(s))
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)][:2], 'cc')
    assert len(js) == 2 and BT.state(s, 'cc')['job_held'] is None
    assert BT.state(s, 'bb')['job_held']  # the hold itself stays


def os_path(s):
    import pathlib

    return pathlib.Path(s['uploads']).parent


def alone(t, s, **changed):
    """A single run with its estimate, and a job file of it that says no state."""
    run_folder(t, name='Alone', label='one', worst=0.6)
    source = t / 'samples' / 'alone.pdf'
    source.write_bytes(b'%PDF-1.4 alone')
    R = t / 'runs' / 'Alone' / 'one'
    put(R, RM.INTAKE, json.dumps({'original': {'file': 'alone.pdf', 'sha256': BK.sha_file(str(source)), 'pages': 1}}))
    kept_job(s, 1, 'Alone/one', argv=['bash', 'run_api.sh', str(source), 'Alone', 'one'], status='done', exit=0)
    if changed:
        kept_job(s, 2, 'Alone/one', **changed)
    return str(R)


PHASES = ('estimate', 'new', 'saved-reply', 'needs-spend', 'language', 'stopped')


def test_a_run_page_with_such_a_job_offers_only_what_works(setup, tmp_path, monkeypatch):  # noqa: F811
    credit(monkeypatch, 50.0)
    s = settings(setup)
    R = alone(setup, s)
    st = RN.pending_state(s, 'Alone/one', R)
    assert st['phase'] == 'estimate' and st['spend']['ok'] and st['job_held'] is None
    assert drawn(tmp_path, 'heading', [st]) == ['Cost Estimate']
    assert re.findall('data-act="(.*?)"', drawn(tmp_path, 'pendingBlock', [st])[0]) == ['spend']
    kept_job(s, 2, 'Alone/one', status='runing')
    st = RN.pending_state(s, 'Alone/one', R)
    card = st['job_held']
    assert card['heading'] == damage.JOB_HEADING and "one of this PDF's jobs are damaged" in card['meaning']
    assert 'It may still be sending AI requests.' not in card['meaning']  # an estimate sends none
    states = [
        {**st, 'phase': phase, 'failure': {'headline': 'Old', 'todo': 'Try again.', 'next': ['retry']}}
        for phase in PHASES
    ]
    for phase, html, above in zip(PHASES, drawn(tmp_path, 'pendingBlock', states), drawn(tmp_path, 'heading', states)):
        assert re.findall('data-act="(.*?)"', html) == (['dismiss'] if phase == 'needs-spend' else []), phase
        assert html.count('<h4>Next Steps</h4>') == 1 and 'Try again.' not in html and card['todo'] in html, phase
        assert above == ('Stopped' if phase == 'stopped' else 'Not Ready to Start'), phase
    # the step on the card
    assert 'start a new run of this PDF from the home page' in card['todo']
    job = NR.start_estimate(s, [], None, 'Once more', from_run='Alone/one')
    assert job['kind'] == 'estimate' and SV.held_card(s, job['run']) is None


def test_a_run_that_waits_or_is_finished_says_it_too(setup, tmp_path):  # noqa: F811
    s = settings(setup)
    R, _ = held_run(setup)
    kept_job(s, 1, 'book/rv', status=3)
    st = RN.waiting_state(s, 'book/rv', str(R))
    assert st['job_held']['heading'] == damage.JOB_HEADING
    reviewed = {**st, 'held': None, 'waiting': {**st['waiting'], 'reviewed': True, 'auto': None}}
    waiting = {**st, 'held': None}
    for html in drawn(tmp_path, 'waitingBlock', [st, waiting, reviewed]):
        assert 'data-act' not in html and html.count(st['job_held']['meaning']) == 1
    before, unheld = drawn(tmp_path, 'waitingBlock', [{**st, 'job_held': None}, {**waiting, 'job_held': None}])
    assert 'data-act="ask"' in before and 'data-act="review"' in unheld
    done = {'jobs': [], 'latest': {'id': 'Session 1'}, 'open': None, 'job_held': st['job_held']}
    held, free = drawn(tmp_path, 'actions', [done, {**done, 'job_held': None}])
    assert 'data-act' not in held and st['job_held']['meaning'] in held and 'data-act="review"' in free


def test_a_pdf_of_a_held_batch_says_whose_job_it_is(two_pdfs):  # noqa: F811
    s, B, names = two_pdfs
    kept_job(s, 1, 'batches/bb', status='runing', kind='batch')
    said = SV.held_card(s, f'batches/bb/{names[0]}')['meaning']
    assert "The saved details of a job of this PDF's batch are damaged" in said


@pytest.mark.parametrize(
    'kind,name,sends',
    [
        ('estimate', 'estimate', False),
        ('review', 'review', False),
        ('spend', 'spend', True),
        ('batch', 'batch', True),
        ('ai-retry', 'ai-retry', True),
        ('ocr-lang', 'ocr-lang', True),
        ('estimate', 'spend', True),  # the file and its name don't agree
        ('spend', 'estimate', True),
        (None, 'estimate', True),
        (3, 'estimate', True),
    ],
)
def test_ai_requests_are_named_only_when_the_job_may_send_them(setup, kind, name, sends):  # noqa: F811
    s = settings(setup)
    folder(setup, RM.INTAKE, json.dumps(GOOD))
    jid = f'20261230-100001-000000-{name}'
    data = {'id': jid, 'kind': kind, 'run': 'The_Atlas/t1', 'status': 'runing', 'argv': ['true'], 'env': {}}
    put(s['jobs'], os.path.join('jobs', f'{jid}.json'), json.dumps(data))
    said = SV.held_card(s, 'The_Atlas/t1')['meaning']
    assert ('It may still be sending AI requests.' in said) is sends


def test_the_pages_read_a_held_job_file_no_more_often(two_pdfs, monkeypatch):  # noqa: F811
    """The page asks again every few seconds. The list of the jobs reads each file, as before; the question whether one holds the batch reads
    none that hasn't changed, and neither does the reason."""
    s, B, names = two_pdfs
    jid = kept_job(s, 1, 'batches/bb', status='runing', kind='batch')
    BT.state(s, 'bb')
    path, seen, asked, lists = jobs.path(s['jobs'], jid), [], [], []
    load, reason, all_jobs = RM.load, damage.file_reason, jobs.all_jobs
    monkeypatch.setattr(RM, 'load', lambda p: seen.append(p) or load(p))
    monkeypatch.setattr(damage, 'file_reason', lambda p: asked.append(p) or reason(p))
    monkeypatch.setattr(jobs, 'all_jobs', lambda J: lists.append(J) or all_jobs(J))
    st = BT.state(s, 'bb')
    assert st['job_held'] and asked == [] and seen.count(path) == len(lists) > 0
    put(s['jobs'], os.path.join('jobs', f'{jid}.json'), '{"run": "batches/bb", "status": "ru')
    process = subprocess.Popen(
        [sys.executable, '-c', 'import time; time.sleep(60)', 'webapp/jobrun.py', s['jobs'], jid],
        start_new_session=True,
    )
    try:
        assert 'the file is incomplete' in BT.state(s, 'bb')['job_held']['meaning']  # changed: looked at again
    finally:
        process.kill()
        process.wait()
