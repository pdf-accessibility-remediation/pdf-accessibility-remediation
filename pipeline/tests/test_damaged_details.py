"""test_damaged_details.py: a run whose own details can't be used (webapp/runmeta.py): it stays in the list under a name a person knows, its page opens
and says so, and nothing can be started, sent or shipped from it, by the page or by a request sent straight to the app. No book, no model.

    python -m pytest tests/test_damaged_details.py -q
"""

import io
import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs, damage, requestbudget  # noqa: E402
from test_batches import body as card, ready_batch, refill  # noqa: E402
from test_spend import run_folder  # noqa: E402
from test_webapp import app, free_port, get, settings, setup, unver, wait  # noqa: E402,F401  (fixtures)
from test_webapp_checks import js  # noqa: E402
from test_webapp_home import pdf_bytes  # noqa: E402
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import home as HM  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import lang as LG  # noqa: E402
from webapp import names as NM  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runmeta as RM  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import savedfiles as SF  # noqa: E402
from webapp import server as W  # noqa: E402
from webapp import spend as SP  # noqa: E402
from webapp import trash as TR  # noqa: E402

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
    with pytest.raises(SP.Refused, match='The saved details of this run are damaged: '):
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
    said = RM.message(R).text
    assert 'The saved details of this run are damaged: ' in said and damage.CAUSE in said
    assert all(RM.refusal(R, x) == said for x in ('review', 'apply', 'ship', 'replay', 'ocr'))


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
    assert RN.first_original(s, R) == (None, RM.message(R).text)
    put(R, 'review.json', '{}')
    with pytest.raises(ValueError, match='The saved details of this run are damaged: '):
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


# ------------------------------------------------------------------ the kept details of the uploaded PDFs (books-cache.json and the lists beside it)
COUNTS = ['1,234', [10], [], {'n': 3}, True, False, None, -5, 0, 2.5, 'x', '']
ENTRIES = [None, 3, True, 'draft', ['draft'], [], {}] + [{'pages': n, 'draft': False} for n in COUNTS]
TOPS = ['null', '3', 'true', '"text"', '[]', '[{"draft": 1}]', '{', '[' * 100_000]


def uploads(s, setup, *names):
    """These uploaded PDFs, each a small real one, and the path of the file that keeps their details."""
    for n, name in enumerate(names, 1):
        with open(os.path.join(s['uploads'], f'{name}.pdf'), 'wb') as f:
            f.write(pdf_bytes(n, f'The {name.title()} Book'))
    assert {b['name'] for b in BK.listing(s)} >= {f'The {name.title()} Book' for name in names}
    return os.path.join(s['jobs'], 'books-cache.json')


def whole(**changed):
    return {
        'pages': 7,
        'title': 'Kept Title',
        'locked': False,
        'protected': False,
        'draft': False,
        'unreadable': False,
        **changed,
    }


@pytest.mark.parametrize('entry', ENTRIES + [whole(pages=n) for n in COUNTS], ids=repr)
def test_a_damaged_entry_leaves_the_upload_list_and_the_home_page_whole(setup, entry):
    s = settings(setup)
    kept = uploads(s, setup, 'damaged', 'healthy')
    cache = json.load(open(kept, encoding='utf-8'))
    sha = {b['name']: b['key'] for b in BK.listing(s)}
    healthy = {**cache[sha['The Healthy Book']], 'pages': 1234, 'title': 'The Healthy Book'}
    put(
        s['jobs'],
        'books-cache.json',
        json.dumps({**cache, sha['The Damaged Book']: entry, sha['The Healthy Book']: healthy}),
    )
    page = HM.page(s)
    rows = {b['key']: b for b in BK.listing(s)}
    damaged = rows[sha['The Damaged Book']]
    assert rows[sha['The Healthy Book']]['pages'] == 1234 and '<td>1234</td>' in page
    held = repr(entry['pages']) if isinstance(entry, dict) and 'title' in entry else ''
    assert damaged['pages'] == {"'1,234'": 1234, 'None': None, '0': None}.get(
        held, 1
    )  # anything else: counted in the PDF again
    assert type(damaged['pages']) in (int, type(None)) and BK.cached_pages(s, damaged['key']) == damaged['pages']
    assert damaged['name'] in page


@pytest.mark.parametrize('text', TOPS, ids=lambda t: t[:12])
@pytest.mark.parametrize('file', ['books-cache.json', 'sha256-cache.json', 'home-index.json'])
def test_a_kept_list_of_another_kind_is_made_again(setup, file, text):
    s = settings(setup)
    uploads(s, setup, 'one')
    folder(setup, RM.INTAKE, json.dumps(GOOD))
    before = HM.index(s)['runs']
    put(s['jobs'], file, text)
    assert 'The One Book' in HM.page(s) and HM.index(s)['runs'] == before
    (one,) = [b for b in BK.listing(s) if b['name'] == 'The One Book']
    assert one['pages'] == 1 and one['key'] == BK.sha_file(one['path'])
    assert isinstance(json.load(open(os.path.join(s['jobs'], file), encoding='utf-8')), dict)


@pytest.mark.parametrize('mark', ['locked', 'protected', 'draft', 'unreadable'])
@pytest.mark.parametrize('value', [None, 0, '', 'no', [], 'missing'], ids=repr)
def test_a_damaged_mark_never_lets_a_protected_pdf_start(setup, mark, value):
    """The marks say whether a PDF may start a run: one that isn't yes or no is read from the PDF again."""
    s = settings(setup)
    with open(os.path.join(s['uploads'], 'shut.pdf'), 'wb') as f:
        f.write(pdf_bytes(1, 'Shut Book', password=''))
    uploads(s, setup, 'one')
    (book,) = [b for b in BK.listing(s) if b['file'] == 'shut.pdf']
    (other,) = [b for b in BK.listing(s) if b['name'] == 'The One Book']
    entry = whole(**{mark: value})
    if value == 'missing':
        del entry[mark]
    put(s['jobs'], 'books-cache.json', json.dumps({book['key']: entry}))
    assert BK.cant_start(BK.by_key(s, book['key']))
    with pytest.raises(ValueError, match='is protected'):
        BT.start(s, [], [other['key'], book['key']], 'b1')


SHA_ENTRIES = [None, 3, 'x', {}, [], [1, 2], [1, 2, 3, 4]]


@pytest.mark.parametrize('entry', SHA_ENTRIES + ['no sha', 'cut sha', 'a list for a sha'], ids=repr)
def test_a_damaged_fingerprint_is_worked_out_again(setup, entry):
    s = settings(setup)
    uploads(s, setup, 'one')
    (book,) = [b for b in BK.listing(s) if b['name'] == 'The One Book']
    at = os.stat(book['path'])
    own = {'no sha': None, 'cut sha': book['key'][:40], 'a list for a sha': [book['key']]}
    if isinstance(entry, str) and entry in own:
        entry = [at.st_size, at.st_mtime_ns, own[entry]]
    put(s['jobs'], 'sha256-cache.json', json.dumps({book['path']: entry}))
    assert BK.hashes(s, [book['path']]) == {book['path']: book['key']} and BK.by_key(s, book['key'])


@pytest.mark.parametrize('name', ['books-cache.json', 'sha256-cache.json'])
def test_an_upload_and_a_move_write_over_a_damaged_list(setup, name):
    s = settings(setup)
    for n, text in enumerate(('[1]', 'null', '"x"', '{'), 1):
        put(s['jobs'], name, text)
        data = pdf_bytes(n, f'Upload Number {"One Two Three Four".split()[n - 1]}')
        book = BK.receive(s, io.BytesIO(data), len(data), f'up{n}.pdf')
        put(s['jobs'], name, text)
        R = setup / 'runs' / f'moved{n}' / 'l1'
        assert os.path.isfile(BK.move_into(s, book, str(R)))


@pytest.mark.parametrize(
    'entry', [None, 3, [], {}, {'key': 'x'}, {'key': []}, 'row'] + [{'row': x} for x in (None, 3, [], {})], ids=repr
)
def test_a_damaged_row_of_the_home_list_is_worked_out_again(setup, entry):
    from webapp import ahead

    s = settings(setup)
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    folder(setup, RM.INTAKE, json.dumps(GOOD), 't2')
    want = HM.index(s)['runs']
    kept = os.path.join(s['jobs'], 'home-index.json')
    saved = json.load(open(kept, encoding='utf-8'))
    if entry == 'row':
        rows = [
            {**saved['The_Atlas/t1']['row'], k: x}
            for k in saved['The_Atlas/t1']['row']
            if k != 'reused'
            for x in ([10], -1, True)
        ]
        entries = [
            {'key': HM.key(R), 'row': r}
            for r in rows
            if r['finished'] is not True and r['session_open'] is not True and r['cost'] != -1
        ]
    else:
        entries = [{'key': HM.key(R), **entry} if isinstance(entry, dict) and 'row' in entry else entry]
    for x in entries:
        put(s['jobs'], 'home-index.json', json.dumps({**saved, 'The_Atlas/t1': x}))
        assert ahead.missing(s) in ([], ['The_Atlas/t1'])
        assert HM.index(s)['runs'] == want and HM.page(s)
        assert json.load(open(kept, encoding='utf-8')) == saved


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


def test_a_cost_is_worked_out_from_what_is_whole(tmp_path):
    none = str(tmp_path / 'none')
    rd = {'record.json': 'x', 'run.json': ['x'], 'attempts.json': {'a': 1}}
    a = costs.actual(none, rd=lambda p: rd.get(os.path.basename(p)))
    assert a['usd'] == 0 and a['finished'] is False
    for pages in ('1,234', [3], {}):
        rec = {'document': {'pages': pages}, 'run': {'usage': {'cost_usd': 1.0}}}
        assert costs.actual(none, rec)['usd'] == 1.0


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
    lost = (
        file == RM.RUN
    )  # what the PDF has cost can't be read either: moving it wouldn't help, so the page says something else
    heading = damage.COSTS_HEADING if lost else damage.RUN_HEADING
    assert st['spend']['ok'] is False and before['books'][0]['book'] in st['spend']['why']
    assert st['spend']['card']['heading'] == heading and bool(st['costs_refused']) is lost
    assert st['books'][0]['status'] == RM.UNAVAILABLE and st['books'][0]['tone'] == 'person'
    assert RM.UNAVAILABLE in BT.page(s, 'bb') and NR.folder_shas(str(setup / 'runs' / 'batches' / 'bb'))[0] is not None
    for fingerprint in (before['fingerprint'], st['fingerprint']):
        with pytest.raises(ValueError, match='(is|are) damaged: .* AI requests can be sent'):
            BT.spend(s, 'bb', {'fingerprint': fingerprint})
    with pytest.raises(ValueError, match='(is|are) damaged: '):
        BT.answer_language(s, 'bb', name, 'eng')
    assert not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'batch']
    if lost:
        with pytest.raises(ValueError, match="batch limit can't be checked"):
            BT.again(s, 'bb')
        return
    with_new = {j['run'].split('/')[-1] for j in BT.again(s, 'bb')}
    assert name not in with_new and len(with_new) == 1


@pytest.mark.parametrize('entry', ENTRIES + [whole(pages=n) for n in COUNTS] + [whole(pages=9999)], ids=repr)
def test_a_batch_shows_every_pdf_whatever_the_list_kept_of_one(setup, monkeypatch, entry):
    """The page count only says that a PDF takes long: the rows, what may be sent and its fingerprint stay the same."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, test_batch_from='v8-p7a')
    ready_batch(setup, s)
    before = BT.state(s, 'bb')
    damaged, healthy = [b['key'] for b in before['books']]
    long = {'pages': RN.LONG_BOOK + 1, 'title': None}
    put(s['jobs'], 'books-cache.json', json.dumps({damaged: entry, healthy: long}))
    st = BT.state(s, 'bb')
    count = entry.get('pages') if isinstance(entry, dict) else None
    assert [b['long'] for b in st['books']] == [count in ('1,234', 9999), True]
    page = BT.page(s, 'bb')
    assert all(b['file'] in page for b in st['books'])
    assert {k: st[k] for k in ('phase', 'fingerprint', 'spend', 'damaged')} == {
        k: before[k] for k in ('phase', 'fingerprint', 'spend', 'damaged')
    }
    for text in TOPS:
        put(s['jobs'], 'books-cache.json', text)
        assert [b['long'] for b in BT.state(s, 'bb')['books']] == [False, False]
        assert BT.page(s, 'bb')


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
    shown = re.search(r'id="bt-refused">.*?<h4 .*?>(.*?)</h4><p>(.*?)</p><h4>Next Steps</h4><p>(.*?)</p>', h).groups()
    assert shown[0] == damage.RUN_HEADING and 'No AI requests can be sent for this batch.' in shown[1]
    assert 'move' in shown[2] and h.count('damaged: ') == 1 and '>Not Ready to Start</h3>' in h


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


# ------------------------------------------------------------------ the app's own job files
ODD = [None, 3, -5, True, '1,234', 'x', '', [1], {}, {'n': 3}]


def queue(s, monkeypatch):
    """The names of the runs whose jobs tick() starts from now on. Nothing runs."""
    started = []

    def start(J, job):
        job.update(status='running', started=jobs.now(), pid=4321, pgid=4321)
        jobs.save(J, job)
        started.append(job['run'])

    monkeypatch.setattr(jobs, '_start', start)
    monkeypatch.setattr(jobs, 'group_alive', lambda J, j: True)
    return started


def kept_job(s, n, own_run, **changed):
    """A whole job file but for what is changed, as the app would have written it. Its id is this test process's own: a job is looked for among all
    the computer's processes, so tests that run at the same time must not share one."""
    jid = f'20261230-10000{n}-{os.getpid() % 1000000:06d}-estimate'
    data = {
        'id': jid,
        'kind': 'estimate',
        'run': own_run,
        'argv': ['true'],
        'env': {},
        'env_set': {},
        'counted': True,
        'then': None,
        'paid': False,
        'status': 'queued',
        'created': '2026-12-30T10:00:00',
        **changed,
    }
    put(s['jobs'], os.path.join('jobs', f'{jid}.json'), json.dumps(data))
    return jid


def all_pages(s, run):
    """What reads the job files for a page, a check or an action."""
    HM.page(s)
    for j in jobs.all_jobs(s['jobs']):
        RN.job_view(s, j)
    jobs.busy(s['jobs'], run, os.path.join(s['runs'], *run.split('/')))
    jobs.position(s['jobs'], 'none')
    RN.auto_apply(s)
    jobs.recover(s['jobs'])


@pytest.mark.parametrize('text', TOPS + ['{}', '{"id": 3}'], ids=lambda t: t[:12])
def test_a_job_file_of_another_kind_never_stops_the_queue(setup, monkeypatch, text):
    s = settings(setup)
    started = queue(s, monkeypatch)
    put(s['jobs'], os.path.join('jobs', '20261230-090000-000000-estimate.json'), text)
    kept_job(s, 1, 'whole/t1')
    all_pages(s, 'whole/t1')
    jobs.tick(s['jobs'], s)
    assert started == ['whole/t1'] and [j['run'] for j in jobs.all_jobs(s['jobs'])] == ['whole/t1']


FIELDS = (
    'pages started ended created exit url note what child then then_job then_why fingerprint shown book_sha book_file book_name run_name '
    'ocr_name auto_apply first check ask counted slots dir pgid pid child_pid argv env env_set paid log after'
).split()


@pytest.mark.parametrize('field', FIELDS)
@pytest.mark.parametrize('status', ['queued', 'running', 'done', 'failed', 'interrupted', 'needs-spend'])
def test_no_value_of_a_job_stops_the_pages_or_the_queue(setup, monkeypatch, field, status):
    s = settings(setup)
    for kind in ('estimate', 'review', 'batch', 'apply'):
        for value in ODD:
            started = queue(s, monkeypatch)
            run = 'batches/b1' if kind == 'batch' else 'odd/t1'
            jid = kept_job(s, 1, run, **{'kind': kind, 'status': status, field: value})
            kept_job(s, 2, 'whole/t1')
            all_pages(s, run)
            assert jobs.load(s['jobs'], jid)['run'] == run  # never dropped: its run stays its run
            jobs.tick(s['jobs'], s)
            all_pages(s, run)
            job = jobs.load(s['jobs'], jid)
            alone = job['status'] == 'running' and (kind == 'batch' or job.get('pages') == 1234)
            assert ('whole/t1' in started) != alone, (kind, value)


@pytest.mark.parametrize('pages', ODD + [[2000], '2000 pages', 10**30, 2.5], ids=repr)
def test_a_jobs_page_count_is_a_number_or_none(setup, monkeypatch, pages):
    """A count that can't be read says nothing: the run is still busy, and one written "1,234" still runs alone."""
    s = settings(setup)
    started = queue(s, monkeypatch)
    kept_job(s, 1, 'odd/t1', pages=pages)
    kept_job(s, 2, 'whole/t1')
    long = pages in ('1,234', 10**30)
    assert jobs.long_book({'kind': 'run', 'pages': pages}) is long
    jobs.tick(s['jobs'], s)
    assert started == (['odd/t1'] if long else ['odd/t1', 'whole/t1'])
    assert 'already running' in jobs.busy(s['jobs'], 'odd/t1', str(setup / 'runs' / 'odd' / 't1'))


@pytest.mark.parametrize(
    'changed',
    [{'argv': x} for x in (None, 'true', [], ['bash', 3], {}, 3)]
    + [{'env': x} for x in (None, 'x', ['AUTO'], {'A': 1}, 3)]
    + [{'env_set': x} for x in ('x', ['AUTO'], {'OCR_LANG': ['eng']}, 3)]
    + [{'paid': x} for x in ('no', 0, 1, [])]
    + [{'kind': 'spend', 'env': {'AUTO': '1'}, 'paid': x} for x in (None, False)]
    + [{'kind': 'spend', 'env': {'AUTO': '1'}, 'paid': True, 'fingerprint': x} for x in (None, '', ['f'], True)],
    ids=repr,
)
def test_a_job_whose_command_cannot_be_read_never_starts(setup, monkeypatch, changed):
    s = settings(setup)
    started = queue(s, monkeypatch)
    jid = kept_job(s, 1, 'odd/t1', **changed)
    kept_job(s, 2, 'whole/t1')
    R = str(setup / 'runs' / 'odd' / 't1')
    assert jobs.busy(s['jobs'], 'odd/t1', R)
    jobs.tick(s['jobs'], s)
    job = jobs.load(s['jobs'], jid)
    assert started == ['whole/t1'] and (job['status'], job['exit']) == ('failed', 127)
    assert "can't be read" in jobs.read_log(s['jobs'], jid)[0]
    assert jobs.busy(s['jobs'], 'odd/t1', R) is None  # it can be started again


@pytest.mark.parametrize(
    'changed', [{'argv': 'true'}, {'env_set': 'x'}, {'env_set': {'OCR_LANG': 3}}, {'env': [1]}], ids=repr
)
def test_nothing_is_made_from_an_earlier_job_that_cannot_be_read(setup, changed):
    """Its language and its choices would be lost without a word, so nothing is copied from it."""
    s = settings(setup)
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    kept_job(s, 1, 'The_Atlas/t1', status='done', exit=0, **changed)
    before = jobs.all_jobs(s['jobs'])
    with pytest.raises(ValueError, match="details of an earlier job of this PDF can't be used"):
        NR.again_estimate(s, 'The_Atlas/t1', R)
    monkey = pytest.MonkeyPatch()
    try:
        monkey.setattr(SP, 'check_estimate', lambda *a: {'bounds': {}, 'model': 'x'})
        with pytest.raises(SP.Refused):
            SP.authorize(s, 'workorder', 'The_Atlas/t1', R, 'x')
    finally:
        monkey.undo()
    assert jobs.all_jobs(s['jobs']) == before


@pytest.mark.parametrize(
    'changed,held',
    [({'kind': 3}, True), ({'status': ['running']}, True), ({'status': None}, True), ({'id': 'other'}, True)]
    + [({'kind': 3, 'status': x}, False) for x in SF.ENDED]
    + [({'run': x}, False) for x in (None, 3, [], '')],
    ids=repr,
)
def test_a_job_that_cannot_be_told_apart_keeps_its_run_from_starting(setup, changed, held):
    s = settings(setup)
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    kept_job(s, 1, 'The_Atlas/t1', **{'status': 'running', **changed})
    assert jobs.all_jobs(s['jobs']) == []
    said = jobs.busy(s['jobs'], 'The_Atlas/t1', R)
    assert "one of this PDF's jobs are damaged: " in said if held else said is None
    assert jobs.busy(s['jobs'], 'Other/t1', R) is None
    HM.page(s)
    if held:
        with pytest.raises(ValueError, match="one of this PDF's jobs are damaged: "):
            jobs.create(s['jobs'], 'estimate', 'The_Atlas/t1', ['true'], {}, R=R)


FOLLOW = {'kind': 'summary', 'argv': ['true'], 'env': {}}


@pytest.mark.parametrize(
    'then',
    ['x', 3, [], [FOLLOW], {}, {'kind': 'summary'}, {**FOLLOW, 'argv': 'true'}, {**FOLLOW, 'env': None}]
    + [{**FOLLOW, 'env_set': 'AUTO'}, {**FOLLOW, 'extra': [1]}, {**FOLLOW, 'then': 'x'}, {**FOLLOW, 'paid': 'x'}]
    + [{**FOLLOW, 'then': {**FOLLOW, 'env': 3}}],
    ids=repr,
)
def test_what_follows_a_job_starts_only_when_it_is_whole(setup, monkeypatch, then):
    s = settings(setup)
    started = queue(s, monkeypatch)
    jid = kept_job(s, 1, 'odd/t1', status='done', exit=0, then=then)
    jobs.tick(s['jobs'], s)
    assert jobs.load(s['jobs'], jid)['then_job'] == 'refused' and started == []
    kept_job(s, 2, 'odd/t2', status='done', exit=0, then=FOLLOW, then_job=['x'])  # dealt with once already
    kept_job(s, 3, 'odd/t3', status='done', exit=0, then=FOLLOW)
    jobs.tick(s['jobs'], s)
    assert started == ['odd/t3']


@pytest.mark.parametrize('pgid', ['4321', [4321], True, -1, 1, 2.5, 10**30, {}], ids=repr)
def test_a_process_number_that_cannot_be_read_is_never_signalled(setup, monkeypatch, pgid):
    s = settings(setup)
    sent = []
    monkeypatch.setattr(os, 'killpg', lambda *a: sent.append(a))
    jid = kept_job(s, 1, 'odd/t1', status='running', pgid=pgid, child_pid=pgid)
    assert jobs.interrupt(s['jobs'], jid, s['runs'])[0] is False and sent == []


def test_a_job_with_a_damaged_process_number_is_looked_for_by_its_command(setup):
    """Still running: it keeps its run. Not running: it ends, and doesn't hold the queue for good."""
    import subprocess

    s = settings(setup)
    J = s['jobs']
    jid = kept_job(s, 1, 'odd/t1', status='running', pgid='4321')
    wrapper = [sys.executable, '-c', 'import time; time.sleep(60)', 'webapp/jobrun.py', J, jid]
    p = subprocess.Popen(wrapper)
    try:
        jobs.tick(J, s)
        assert jobs.load(J, jid)['status'] == 'running'
    finally:
        p.kill()
        p.wait()
    jobs.tick(J, s)
    assert jobs.load(J, jid)['status'] == 'interrupted'


def test_another_runs_command_never_brings_an_ended_job_back(setup):
    """Every run is started by run_api.sh, so with a damaged process number only the job's own id tells its process from another's."""
    import subprocess

    s = settings(setup)
    argv = ['bash', 'run_api.sh', '/x/a.pdf', 'odd', 't1']
    ended = kept_job(s, 1, 'odd/t1', status='interrupted', pgid='4321', argv=argv, dir='/x/runs/odd/t1')
    running = kept_job(s, 2, 'odd/t2', status='running', pgid=[4321], argv=argv, dir='/x/runs/odd/t2')
    other = subprocess.Popen(
        [sys.executable, '-c', 'import time; time.sleep(60)', 'run_api.sh', '/x/b.pdf', 'other', 't1']
    )
    try:
        jobs.tick(s['jobs'], s)
    finally:
        other.kill()
        other.wait()
    assert [jobs.load(s['jobs'], j)['status'] for j in (ended, running)] == ['interrupted', 'interrupted']


@pytest.mark.parametrize('text', TOPS + ['{"status": "applied", "finished": [1]}'], ids=lambda t: t[:22])
def test_a_damaged_session_never_stops_the_check_of_a_review(setup, text):
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    put(R, os.path.join('reviews', 'sessions', '001.json'), text)
    past = jobs.review_past_finish(R, '2026-12-30T10:00:00')
    assert past is ('applied' in text)  # finished at a time that can't be read: never signalled
    assert jobs.review_past_finish(R, ['x']) in (True, False)


@pytest.mark.parametrize('pages', ODD, ids=repr)
def test_a_run_folders_page_count_is_a_number_or_none(setup, pages):
    R = folder(setup, RM.INTAKE, json.dumps({**GOOD, 'original': {**GOOD['original'], 'pages': pages}}))
    want = {'3': 3, "'1,234'": 1234}.get(repr(pages))
    assert jobs._run_pages(R) == want
    put(R, os.path.join('_audit', 'digest.json'), json.dumps({'page_map': pages}))
    assert jobs._run_pages(R) == (want or (1 if pages == [1] else None))


# ------------------------------------------------------------------ the names people gave (book-names.json, run-names.json)
NAMES = [None, 3, True, 'x', [], [1], {}, {'name': None}, {'name': 3}, {'name': ['x']}, {'name': {}}, {'name': ''}]


@pytest.mark.parametrize('text', TOPS, ids=lambda t: t[:12])
def test_a_names_file_of_another_kind_leaves_the_automatic_names(setup, text):
    s = settings(setup)
    folder(setup, RM.INTAKE, json.dumps(GOOD))
    for file in ('book-names.json', 'run-names.json', 'books-cache.json'):
        put(s['jobs'], file, text)
    nm = NM.snapshot(s)
    assert nm.book_name(SHA, 'The Atlas.pdf') == 'The Atlas' and nm.shown_run('The_Atlas/t1') == 't1'
    assert nm.run_name('The_Atlas/t1') is None and nm.batch_name('b1') is None and 'The Atlas' in HM.page(s)
    assert NM.set_book_name(s, SHA, 'Mine') == NM.book_name(s, SHA, 'x.pdf') == 'Mine'
    assert NM.set_run_name(s, 'The_Atlas/t1', 'My Run') == NM.run_name(s, 'The_Atlas/t1') == 'My Run'


@pytest.mark.parametrize('entry', NAMES, ids=repr)
def test_a_damaged_name_is_left_out_and_can_be_given_again(setup, entry):
    s = settings(setup)
    folder(setup, RM.INTAKE, json.dumps(GOOD))
    good = {'name': 'Kept', 'at': 'x'}
    put(s['jobs'], 'book-names.json', json.dumps({SHA: entry, 'b' * 64: good}))
    put(s['jobs'], 'books-cache.json', json.dumps({SHA: {'title': entry}}))
    runs = {'The_Atlas/t1': entry, 'x/y': good}
    put(s['jobs'], 'run-names.json', json.dumps({'runs': runs, 'batches': {'b1': entry, 'b2': good}}))
    nm = NM.snapshot(s)
    assert nm.book_name(SHA, 'The Atlas.pdf') == 'The Atlas' and nm.book_name('b' * 64, 'x.pdf') == 'Kept'
    assert nm.shown_run('The_Atlas/t1') == 't1' and nm.shown_run('batches/b1') == 'b1' and nm.batch_name('b2') == 'Kept'
    assert 'The Atlas' in HM.page(s)
    assert TR._drop_name(s, 'runs', 'The_Atlas/t1') is None
    TR._restore_name(s, 'runs', 'The_Atlas/t1', 'Back')
    assert NM.run_name(s, 'The_Atlas/t1') == 'Back' and NM.run_name(s, 'x/y') == 'Kept'
    NM.set_book_name(s, SHA, 'Mine')
    assert NM.book_name(s, SHA, '') == 'Mine' and NM.book_name(s, 'b' * 64, '') == 'Kept'


@pytest.mark.parametrize('table', [None, 3, True, 'x', [], [1]], ids=repr)
def test_a_damaged_table_of_names_is_made_again(setup, table):
    s = settings(setup)
    for kind, read in (('runs', NM.run_name), ('batches', NM.batch_name)):
        put(s['jobs'], 'run-names.json', json.dumps({kind: table}))
        assert read(s, 'a') is None and TR._drop_name(s, kind, 'a') is None
        TR._restore_name(s, kind, 'a', 'Back')
        assert read(s, 'a') == 'Back'
        put(s['jobs'], 'run-names.json', json.dumps({kind: table}))
        NM.set_run_name(s, 'a', 'Mine', kind=kind)
        assert read(s, 'a') == 'Mine'


@pytest.mark.parametrize('history', [None, 3, True, 'x', {}, [3]], ids=repr)
def test_a_damaged_history_of_names_takes_a_new_name(setup, history):
    s = settings(setup)
    put(s['jobs'], 'book-names.json', json.dumps({SHA: {'name': 'Old', 'at': 'x', 'history': history}}))
    NM.set_book_name(s, SHA, 'New')
    entry = json.load(open(os.path.join(s['jobs'], 'book-names.json'), encoding='utf-8'))[SHA]
    assert entry['name'] == 'New' and entry['history'][-1] == {'name': 'Old', 'at': 'x'}


@pytest.mark.parametrize('sha', [None, 3, [], {}, ''], ids=repr)
def test_a_fingerprint_that_is_not_text_has_no_name(setup, sha):
    assert NM.snapshot(settings(setup)).book_name(sha, 'The Atlas.pdf') == 'The Atlas'


# ------------------------------------------------------------------ a batch's own record, the log of the Trash, the credit, the first look
RECORDS = TOPS + [
    json.dumps({'label': 'bb', 'books': x}) for x in ('x', 3, [3], [{}], [{'name': 3}], [{'name': '../x'}])
]
RECORDS += [json.dumps({'books': [], k: x}) for k in ('langs', 'reocr', 'keep', 'reocr_pages') for x in ('x', [1])]
RECORDS += [json.dumps({'books': [], 'langs': {'a': 3}}), json.dumps({'books': [], 'keep': {'a': 'x'}})]
RECORDS += [json.dumps({'books': [], k: 3}) for k in ('ocr_lang', 'ocr_name', 'saved', 'created')]


def test_a_batch_whose_record_is_damaged_is_shown_and_never_sent(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, test_batch_from='v8-p7a')
    ready_batch(setup, s)
    before = BT.state(s, 'bb')
    assert before['spend']['ok']
    path, name, made = BT.meta_path(s, 'bb'), before['books'][0]['name'], len(jobs.all_jobs(s['jobs']))
    for text in RECORDS:
        put(s['jobs'], os.path.join('batches', 'bb.json'), text)
        st = BT.state(s, 'bb')
        assert {b['name'] for b in st['books']} == {b['name'] for b in before['books']}, text
        assert st['spend'] is None or st['spend']['ok'] is False and 'batch are damaged: ' in st['spend']['why'], text
        assert BT.page(s, 'bb') and any(b['label'] == 'bb' for b in HM.batches(s, HM.index(s)['runs']))
        assert BT.saved(s, 'bb') is False and BT.form_part(s, [], saved='bb')
        for act in (
            lambda st=st: BT.spend(s, 'bb', {'fingerprint': st['fingerprint']}),
            lambda: BT.again(s, 'bb'),
            lambda: BT.start_saved(s, {}, 'bb', 'B'),
            lambda: BT.save_name(s, 'bb', 'B'),
            lambda: BT.remove_saved(s, 'bb', name),
            lambda: BT.answer_language(s, 'bb', name, 'eng'),
            lambda: BT.estimate_jobs(s, 'bb', [name]),
        ):
            with pytest.raises(ValueError, match='The saved details of this batch are damaged: '):
                act()
        lines = BT.book_lines(s, 'bb', [name])
        BT.forget_books(s, 'bb', [name], [])
        BT.restore_books(s, 'bb', lines)
        assert open(path, encoding='utf-8').read() == text  # never written over
    assert len(jobs.all_jobs(s['jobs'])) == made


TRASH_ROWS = [
    {'name': 'x', 'cost_usd': x}
    for x in (None, True, False, '1', '', [1], {}, -1, 1e308, 10**400, float('nan'), float('inf'))
]
TRASH_ROWS += [
    {'name': 'x', 'cost_usd': 1, 'not_known_usd': x} for x in ('x', '', None, False, [], {}, -1, float('nan'))
]
TRASH_ROWS += [{'cost_usd': 1}, {'name': 3, 'cost_usd': 1}, {'name': ['x'], 'cost_usd': 1}, {'name': 'x'}, {}, 3, None]
TRASH_DAMAGE = ['', '{', 'null', '{}', '{"a": 1}', '3', 'true', 'false', '0', '"x"', '[' * 200_000]
TRASH_DAMAGE += [json.dumps([row]) for row in TRASH_ROWS]


def test_damaged_costs_in_the_trash_are_never_counted_as_nothing(tmp_path):
    """lib/costs.py, which the pages and batch_api.sh both ask: the money that can be read still counts, and the batch never fits its limit."""
    B = str(tmp_path / 'bb')
    os.makedirs(B)
    good = {'name': 'gone', 'cost_usd': 0.25, 'not_known_usd': 0.5}
    put(B, 'trashed.json', json.dumps([good]))
    whole, total = costs.batch_spent(B), costs.batch([], limit=1000, folder=B)
    assert not costs.trash_costs_damaged(B) and 'unreadable' not in {**whole, **total} and total['fits']['batch']
    assert costs.shown_words(B, {}) == '$0.25'
    mixed = [json.dumps([good, row]) for row in TRASH_ROWS]
    for text in TRASH_DAMAGE + mixed:
        put(B, 'trashed.json', text)
        known = [good] if text in mixed else []
        assert costs.still_trashed(B) == known, text[:80]
        spent, total = costs.batch_spent(B), costs.batch([], limit=1000, folder=B)
        assert spent['unreadable'] is True and spent['usd'] == (0.25 if known else 0), text[:80]
        assert requestbudget.batch_not_known(B) == (0.5 if known else 0), text[:80]
        assert total['fits']['batch'] is False and total['fit_n'] == 0 and total['unreadable'] is True, text[:80]
        assert (
            costs.batch_over_words(total) == damage.batch_costs(B).text and ' damaged: ' in damage.batch_costs(B).text
        )
        assert costs.shown_words(B, {}).endswith(costs.NOT_ALL_READ)
    os.remove(os.path.join(B, 'trashed.json'))
    assert not costs.trash_costs_damaged(B) and not costs.trash_costs_damaged(B + '-none')
    os.makedirs(os.path.join(B, 'trashed.json'))  # not a file at all
    assert costs.trash_costs_damaged(B) and costs.still_trashed(B) == []
    os.rmdir(os.path.join(B, 'trashed.json'))
    put(B, 'trashed.json', json.dumps([good]))
    put(B, 'trashed.json.unreadable-20261230-101010-1', '{')  # a whole one written after a damaged one
    assert costs.trash_costs_damaged(B) and costs.batch_spent(B)['usd'] == 0.25
    assert costs.batch([], limit=1000, folder=B)['fits']['batch'] is False


def test_a_paid_batch_is_refused_for_its_damaged_costs_and_not_for_its_limit(setup, monkeypatch):
    """With no test batch set: every other check of a paid batch would pass, or would name another reason."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup)
    ready_batch(setup, s)
    B = BT.folder(s, 'bb')
    put(B, 'trashed.json', '3')
    why = damage.batch_costs(B)
    assert BT.state(s, 'bb')['spend'] == {'ok': False, 'why': why.text, 'code': 'damaged', 'card': why.card()}
    monkeypatch.setattr(SP, 'current_model_and_prompt', lambda: ('anthropic/x', 'p'))
    total = costs.batch([], limit=1000, folder=B)
    with pytest.raises(SP.Refused, match="batch limit can't be checked"):
        SP.authorize_batch(s, 'bb', 'books.txt', total, 'f', '0' * 64, '1' * 64)


def test_a_put_back_pdf_leaves_the_damaged_entries_of_others(setup):
    s = settings(setup)
    B = BT.folder(s, 'bb')
    odd = [3, {'name': ['x'], 'cost_usd': 1}, {'name': 'other', 'cost_usd': '1'}]
    put(B, 'trashed.json', json.dumps([{'name': 'back', 'cost_usd': 0.1}, *odd]))
    BT.restore_books(s, 'bb', {'back': {}})
    assert json.load(open(os.path.join(B, 'trashed.json'), encoding='utf-8')) == odd and costs.trash_costs_damaged(B)


def test_a_batch_whose_costs_in_the_trash_are_damaged_is_never_sent(setup, monkeypatch):
    """They count toward the batch limit, so a list that reads as empty must not leave more room for it."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, test_batch_from='v8-p7a')
    ready_batch(setup, s)
    before = BT.state(s, 'bb')
    B, name = BT.folder(s, 'bb'), before['books'][0]['name']
    for text in TRASH_DAMAGE:
        put(B, 'trashed.json', text)
        assert costs.trash_costs_damaged(B), text
        shown = BT.state(s, 'bb')
        assert shown['spend']['ok'] is False and shown['spend']['why'] == damage.batch_costs(B).text, text
        assert shown['totals']['cost_words'].endswith(costs.NOT_ALL_READ), text
        assert "batch limit can't be checked" in BT.page(s, 'bb'), text
        with pytest.raises(ValueError, match="batch limit can't be checked"):
            BT.spend(s, 'bb', {'fingerprint': before['fingerprint']})
        with pytest.raises(SP.Refused, match="batch limit can't be checked"):
            SP.retry_check(s, f'batches/bb/{name}', os.path.join(B, name), 0.01, 0.01)
    put(B, 'trashed.json', '{')
    assert BT.state(s, 'bb')['spend']['ok'] is False and "batch limit can't be checked" in BT.page(s, 'bb')
    BT.forget_books(
        s, 'bb', [], [{'name': 'gone', 'cost_usd': 0.1}]
    )  # the next move writes a whole list: still not sent
    kept = [n for n in os.listdir(B) if n.startswith('trashed.json.unreadable-')]
    assert [open(os.path.join(B, n), encoding='utf-8').read() for n in kept] == ['{']
    assert [x['name'] for x in json.load(open(os.path.join(B, 'trashed.json'), encoding='utf-8'))] == ['gone']
    assert BT.state(s, 'bb')['spend']['ok'] is False
    os.remove(os.path.join(B, kept[0]))
    assert BT.state(s, 'bb')['spend']['ok']
    assert not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'batch']


@pytest.mark.parametrize('text', TOPS, ids=lambda t: t[:12])
def test_a_damaged_log_of_the_trash_is_kept_beside_the_new_one(setup, text):
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    put(s['jobs'], 'trash-log.json', text)
    assert TR.count(s) == 0 and TR.listing(s) == [] and TR.pdfs_in_trash(s) == set() and TR.moved_pdf(s, SHA) is None
    assert HM.page(s) and TR.can_undo(s, 'log-0') is False
    TR.log(s, {'what': 'run', 'run': 'a/b', 'move': 'm-1'})
    kept = [n for n in os.listdir(s['jobs']) if n.startswith('trash-log.json.unreadable-')]
    whole = text.startswith('[') and len(text) < 100
    assert len(kept) == (not whole) and TR.can_undo(s, 'm-1')
    assert whole or open(os.path.join(s['jobs'], kept[0]), encoding='utf-8').read() == text


def test_a_damaged_entry_of_the_trash_keeps_its_place(setup):
    """An older entry's id is its place in the log: one left out would make Recover bring back another item."""
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    odd = [3, None, 'x', [], {'what': ['run']}, {'what': 'pdf', 'sha256': [1]}]
    put(s['jobs'], 'trash-log.json', json.dumps([*odd, {'what': 'pdf', 'sha256': SHA, 'file': 'x.pdf'}]))
    assert TR.pdfs_in_trash(s) == {SHA} and [x['id'] for x in TR.listing(s)] == ['log-6'] and HM.page(s)
    TR.log(s, {'what': 'put-back', 'move': 'log-6'})
    assert TR.pdfs_in_trash(s) == set() and TR.can_undo(s, 'log-6') is False
    with pytest.raises(TR.Refused):
        TR.put_back(s, 'log-5')


@pytest.mark.parametrize(
    'usd', [True, '5', [5], {}, float('inf'), float('-inf'), float('nan'), 10**400], ids=lambda x: str(x)[:9]
)
def test_a_damaged_credit_never_counts_as_credit(setup, usd):
    import time

    s = settings(setup)
    put(s['jobs'], 'credit.json', json.dumps({'usd': usd, 't': time.time()}))
    assert SP.credit_saved(s) == {} and SP.credit_read(s) is None and SP.credit_words(s) == SP.CREDIT_WHY[None]
    put(s['jobs'], 'credit.json', json.dumps({'usd': 5, 'why': None, 'at': 'x', 't': time.time()}))
    assert SP.credit_read(s) == 5.0


@pytest.mark.parametrize(
    'text', TOPS + ['{"usd": 5, "t": "x"}', '{"usd": 5, "t": [1]}', '{"usd": 5}'], ids=lambda t: t[:20]
)
def test_a_damaged_credit_file_reads_as_none(setup, text):
    s = settings(setup)
    put(s['jobs'], 'credit.json', text)
    assert SP.credit_saved(s) == {} and SP.credit_read(s) is None


LOOK = {'needs_ocr': True, 'pages_to_ocr': 3, 'ask': True}


@pytest.mark.parametrize(
    'text',
    TOPS
    + [json.dumps({**LOOK, 'evidence': x}) for x in ('x', [1], {'text_layer': 'x'}, {'text_layer': {'kana': 'x'}})]
    + [
        json.dumps({**LOOK, 'evidence': {k: x}})
        for k in ('scan_pages', 'stray_readings')
        for x in ('x', [3], [{'page': 'x'}])
    ]
    + [json.dumps({**LOOK, 'evidence': {'vietnamese_letters': 'x'}}), json.dumps({**LOOK, 'suggestion': ['x']})],
    ids=lambda t: t[-40:],
)
def test_a_damaged_first_look_asks_nothing(setup, monkeypatch, text):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    s = settings(setup)
    R = folder(setup, RM.RUN, '{}')
    os.remove(os.path.join(R, RM.INTAKE))
    asked = [{'kind': 'estimate', 'status': 'failed', 'exit': 4, 'argv': []}]
    put(R, os.path.join('_intake', 'languages.json'), json.dumps(LOOK))
    assert LG.asks(R) == 'first' and LG.question(s, R, asked)['kind'] == 'first'
    put(R, os.path.join('_intake', 'languages.json'), text)
    assert LG.asks(R) is None and LG.question(s, R, asked) is None and LG._pick_preview_nums(R, 'first') == []
    assert HM.row_of(s, 'The_Atlas/t1', R)


@pytest.mark.parametrize(
    'text', TOPS + ['{"held_back": "x"}', '{"held_back": 2, "held_back_limit": "x"}'], ids=lambda t: t[:20]
)
def test_a_damaged_estimate_says_nothing_about_the_words_held_back(setup, text):
    R = folder(setup, RM.INTAKE, json.dumps(GOOD))
    put(R, 'language_estimate.json', text)
    put(R, 'language_run.json', text)
    assert RN.held_back_view(R) == {} and RN.all_again(R, 'language', {'to_send': 3}) is None
    assert RN.all_again(R, 'language', {'to_send': 'x'}) is None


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
        why = RM.message(R).text
        status, page = js_page(port, f'/run/The_Atlas/{label}/')
        assert status == 200 and '>The Atlas<' in page, label
        status, st = js(port, 'GET', f'/api/run/The_Atlas/{label}')
        assert status == 200 and st['phase'] == 'damaged', label
        for act in W.ACTIONS:
            status, d = js(
                port, 'POST', f'/api/run/The_Atlas/{label}/{act}', {'by': 'Kim', 'confirm': 'x', 'reason': 'x'}
            )
            if act in RM.FREE:
                assert status in (200, 409) and d.get('error') != why, (label, act)
            else:
                assert (status, d) == (409, {'error': why}), (label, act)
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
    alone, of_batch = tmp_path / 'one', tmp_path / 'batches' / 'b 1' / 'one'
    for R in (alone, of_batch):
        put(R, RM.INTAKE, '{')
    st = RM.state({'test': False, 'batch': None}, str(alone))
    batch = RM.state({'test': False, 'batch': 'b 1'}, str(of_batch))
    code = (
        'const NEXT = {}, esc = x => String(x);\n'
        + cut('function failureCard(f', 'function dictEstimateBlock')
        + cut('function pendingBlock(s)', "  if (s.phase === 'outside')")
        + '}\n'
        + f'console.log(pendingBlock({json.dumps(st)}) + "\\n" + pendingBlock({json.dumps(batch)}));'
    )
    out = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, check=True).stdout
    assert out.count(RM.UNAVAILABLE) == 2 and '<button' not in out and out.count('/batch/b%201/') == 1
    assert '<details' not in out and 'Details</summary>' not in out  # it holds no detail, so there is no fold to open
    assert out.count('run are damaged: the file is incomplete. ') == out.count('<h4>Next Steps</h4>') == 2
    assert 'start a new run of this PDF from the home page' in out.splitlines()[0]
    assert 'move this PDF to the Trash on the batch page' in out.splitlines()[1]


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
    start = src.index('function failureCard(f')
    code = (
        'const NEXT = {}, esc = x => String(x);\n'
        + src[start : src.index('function dictEstimateBlock', start)]
        + f'console.log(failureCard({json.dumps({"headline": "It stopped", "todo": "Try again.", "details": details})}));'
    )
    out = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, check=True).stdout
    assert '<h4>Next Steps</h4><p>Try again.</p>' in out and out.count('<div') == out.count('</div>') == 1
    assert out.count('<details id="pp-fail-d"><summary>Details</summary>') == out.count('</details>') == bool(items)
    assert re.findall('<li>(.*?)</li>', out) == items
