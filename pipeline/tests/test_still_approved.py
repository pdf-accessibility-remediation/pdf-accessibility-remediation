"""test_still_approved.py: a paid job starts only with the PDFs that were approved, however long it waited (webapp/stillapproved.py, jobs.tick), and
library staff read a plain reason and a next step when it doesn't (webapp/failures.py). An error's own name never reaches them (lib/plainerrors.py).
No book, no model.

    python -m pytest tests/test_still_approved.py -q
"""

import errno
import hashlib
import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
import test_hecheck_app as HE  # noqa: E402
import test_ocr_lang_suggest as OCR  # noqa: E402
from lib import booklist, costs, damage, hecheck, plainerrors, sendcheck  # noqa: E402
from test_batch_list import ready  # noqa: E402,F401  (a fixture)
from test_batches import body  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from webapp import batches as BT  # noqa: E402
from webapp import failures as F  # noqa: E402
from webapp import jobs, stillapproved  # noqa: E402
from webapp import lang as LG  # noqa: E402
from webapp import runs as RN  # noqa: E402

PLAIN = re.compile(r'\b[A-Za-z]*(?:Error|Exception)\b|\.json|\.sh\b|\.py\b|--|sha256|_USD|SAVED_REPLY', re.I)


@pytest.fixture
def started(monkeypatch):
    """The jobs that the dispatcher starts; none runs."""
    out = []
    monkeypatch.setattr(jobs, '_start', lambda J, job: out.append(job['id']))
    return out


def paid(s, kind, src, run='bk/l1', **more):
    R = os.path.join(s['runs'], *run.split('/'))
    os.makedirs(R, exist_ok=True)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    argv = ['bash', 'run_api.sh', str(src), 'bk', 'l1', f'--pdf-sha256={sha}']
    extra = {'book_sha': sha, 'fingerprint': 'f', **more}
    return jobs.create(s['jobs'], kind, run, argv, {}, R=R, paid=True, **extra)


# ------------------------------------------------------------------ the dispatcher
@pytest.mark.parametrize('kind', ['spend', 'ai-retry'])
@pytest.mark.parametrize('what', ['the same', 'replaced', 'gone'])
def test_a_waiting_paid_run_starts_only_with_its_own_pdf(setup, started, kind, what):  # noqa: F811
    s, src = settings(setup), setup / 'samples' / 'x.pdf'
    src.write_bytes(b'%PDF-1.4 one')
    job = paid(s, kind, src)
    if what == 'replaced':
        src.write_bytes(b'%PDF-1.4 another')
    elif what == 'gone':
        src.unlink()
    jobs.tick(s['jobs'], s)
    job = jobs.load(s['jobs'], job['id'])
    if what == 'the same':
        assert started == [job['id']]
        return
    assert started == [] and job['status'] == 'failed' and job['exit'] == 127
    card = F.explain(s, job['dir'], job)
    assert card['code'] == ('P1' if what == 'replaced' else 'P6')
    assert 'Nothing was sent' in card['meaning'] and 'start a new run' in card['todo']


@pytest.mark.parametrize('what', ['the same', 'replaced', 'gone', 'the list'])
def test_a_waiting_batch_starts_only_with_its_own_pdfs(ready, started, tmp_path, what):  # noqa: F811
    s, names = ready
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    books, list_path = {name: path for name, path, _ in booklist.read(job['argv'][-1])}, BT.list_path(s, 'bb')
    was = {names[1]: open(books[names[1]], 'rb').read(), 'list': open(list_path, 'rb').read()}
    if what == 'replaced':
        put(os.path.dirname(books[names[1]]), os.path.basename(books[names[1]]), '%PDF-1.4 another')
    elif what == 'gone':
        os.remove(books[names[1]])
    elif what == 'the list':
        open(list_path, 'ab').write(b'# more\n')
    jobs.tick(s['jobs'], s)
    if what == 'the same':
        assert started == [job['id']] and BT.state(s, 'bb')['not_started'] is None
        return
    assert started == [] and jobs.load(s['jobs'], job['id'])['status'] == 'failed'
    st = BT.state(s, 'bb')
    title = next(b['book'] for b in st['books'] if b['name'] == names[1])
    card = st['not_started']
    assert st['phase'] == 'stopped' and st['again'] is (
        what == 'the list'
    )  # new estimates only where they lead to a start
    if what == 'the list':
        assert card['heading'] == F.NOT_STARTED and card['todo'] == F.START_AGAIN
    else:
        assert card == damage.batch_file(title, what == 'gone').card()
    html = body(tmp_path, st)
    assert html.count('<h4>Next Steps</h4>') == 1 and 'Stopped Before Every PDF Finished' not in html
    assert not PLAIN.search(' '.join(card.values()))
    if what != 'the list':  # the file is put back: the page offers the start again
        open(books[names[1]], 'wb').write(was[names[1]])
        st = BT.state(s, 'bb')
        assert st['not_started']['todo'] == F.START_AGAIN and st['again']


def test_a_file_with_the_same_size_and_time_is_left_to_the_script(setup, started):  # noqa: F811
    """The dispatcher reads no file that looks the same; lib/sendcheck.py reads the bytes, right before anything is sent."""
    s, src = settings(setup), setup / 'samples' / 'x.pdf'
    src.write_bytes(b'%PDF-1.4 one')
    job, at = paid(s, 'spend', src), os.stat(src)
    stillapproved.BK.hashes(s, [str(src)])
    src.write_bytes(b'%PDF-1.4 two')
    os.utime(src, ns=(at.st_atime_ns, at.st_mtime_ns))
    assert stillapproved.changed(s['jobs'], job) is None
    assert 'changed after it was approved' in sendcheck.other_pdf(str(src), job['book_sha'])


# ------------------------------------------------------------------ the AI's check of a hand edit, and "Suggest language with AI"
def click(s, R, ask):
    """The paid job as the page's button makes it."""
    if ask:
        HE.asked_check(R)
        HE.ask_estimate_file(R)
        body = {'fingerprint': HE.ask_fp(s, R), 'asks': HE.ASKS}
        return RN.start_ai_check(s, 'bk/he1', str(R), 'ask', body)
    HE.estimate_file(R)
    fingerprint = costs.estimate(str(R), 'handedit_check', costs.limits_of(s))['fingerprint']
    return RN.start_ai_check(s, 'bk/he1', str(R), 'spend', {'fingerprint': fingerprint})


@pytest.mark.parametrize('ask', [False, True], ids=['check', 'requests'])
@pytest.mark.parametrize('what', ['the same', 'replaced', 'gone', 'requests'])
def test_a_waiting_hand_edit_check_starts_only_with_what_was_approved(setup, started, ask, what):  # noqa: F811
    s = settings(setup)
    R = HE.waiting_copy(setup)
    job = click(s, R, ask)
    spent, copy, asks = costs.book_spent(str(R)), R / '_handedit' / 'edited.pdf', R / hecheck.ASKS_FILE
    if what == 'replaced':
        copy.write_bytes(b'%PDF-1.4 another')
    elif what == 'gone':
        copy.unlink()
    elif what == 'requests':
        asks.write_text(json.dumps(HE.ASKS[:1]))
    jobs.tick(s['jobs'], s)
    job = jobs.load(s['jobs'], job['id'])
    if what == 'the same' or (what == 'requests' and not ask):  # a check without requests reads none
        assert started == [job['id']]
        return
    assert started == [] and job['status'] == 'failed' and costs.book_spent(str(R)) == spent
    said = F.OTHER_REQUEST if what == 'requests' else F.EDITED_PDF
    assert RN.job_view(s, job)['reason'] == said.text  # the page shows this line, and no card
    assert F.explain(s, str(R), job)['todo'] == said.steps
    assert 'Nothing was sent' in said.text and 'To continue, ' in said.text and not PLAIN.search(said.text)


@pytest.mark.parametrize('what', ['replaced', 'gone'])
def test_a_hand_edit_that_was_replaced_before_the_click_is_refused(setup, what):  # noqa: F811
    s, R = settings(setup), HE.waiting_copy(setup)
    copy = R / '_handedit' / 'edited.pdf'
    if what == 'replaced':
        copy.write_bytes(b'%PDF-1.4 another')
    else:
        copy.unlink()
    with pytest.raises(ValueError) as refused:
        click(s, R, False)
    assert str(refused.value) == F.EDITED_PDF.text and not jobs.all_jobs(s['jobs'])


def test_another_click_never_changes_the_requests_of_a_waiting_check(setup):  # noqa: F811
    s, R = settings(setup), HE.waiting_copy(setup)
    job = click(s, R, True)
    before = (R / hecheck.ASKS_FILE).read_bytes()
    with pytest.raises(ValueError, match='already waiting'):
        RN.start_ai_check(s, 'bk/he1', str(R), 'ask-estimate', {'asks': HE.ASKS[:1]})
    assert (R / hecheck.ASKS_FILE).read_bytes() == before
    assert stillapproved.changed(s['jobs'], job) is None


@pytest.mark.parametrize('what', ['the same', 'replaced', 'gone', 'costs'])
def test_a_waiting_language_suggestion_starts_only_with_its_own_pdf(setup, started, monkeypatch, what):  # noqa: F811
    s, R, pdf = OCR.waiting_first(setup, monkeypatch)
    OCR.estimate_file(R, pdf_sha=OCR.sha(pdf), choices=('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'kor+eng'))
    fingerprint = costs.estimate(str(R), 'ocr_lang')['fingerprint']
    job = LG.start_ai(s, 'bk/r1', str(R), 'spend', {'fingerprint': fingerprint})
    if what == 'replaced':
        put(os.path.dirname(pdf), os.path.basename(pdf), '%PDF-1.4 another')
    elif what == 'gone':
        os.remove(pdf)
    elif what == 'costs':
        put(str(R), 'run.json', '{')
    jobs.tick(s['jobs'], s)
    job = jobs.load(s['jobs'], job['id'])
    if what == 'the same':
        assert started == [job['id']]
        return
    assert started == [] and job['status'] == 'failed'
    why = RN.job_view(s, job)['reason']
    assert 'Nothing was sent' in why and not PLAIN.search(why)
    assert ('start a new run' in why) is (
        what != 'costs'
    ) and 'Get a new estimate' not in why  # the damage would block that too


# ------------------------------------------------------------------ what staff read
ONE = '/x/book.pdf'
COSTS = "The saved cost record of this PDF is damaged: it is empty. The app can't tell what caused this. put SAVED_REPLY_ONLY=1 before it."
AUDIT = '▶ 1/5 audit (no model)\n'
REFUSALS = {
    'P1': f'refused before any AI request: {ONE} changed after it was approved. Nothing was sent for it.\n',
    'P2': "refused: x.pdf is not the original this run's intake was made from. The AI's answers for one file are never used for another. Nothing\n",
    'P3': "refused: the saved reply was cut off, so this PDF can't be finished from a saved reply. Nothing was sent or changed.\n",
    'P4': "refused: a damaged file of costs can't be kept under another name (No space left on device). Nothing was changed.\n",
    'P5': f'refused: {COSTS}\n',
    'P7': 'could not start: the edited PDF changed after the cost was approved. Nothing was sent for it.\n',
    'P8': 'refused before any AI request: the requests changed after the cost was approved. Nothing was sent.\n',
}


@pytest.mark.parametrize('code', REFUSALS)
def test_each_refusal_has_a_plain_message_and_a_next_step(setup, code):  # noqa: F811
    s = settings(setup)
    R = os.path.join(s['runs'], 'bk', 'l1')
    os.makedirs(R)
    job = {
        'id': '20261231-000000-1-spend',
        'kind': 'spend',
        'run': 'bk/l1',
        'status': 'failed',
        'exit': 1,
        'argv': ['x'],
    }
    put(jobs.folder(s['jobs']), f'{job["id"]}.json', json.dumps(job))
    log = lambda text: put(jobs.folder(s['jobs']), f'{job["id"]}.log', text)
    log(AUDIT + REFUSALS[code])
    card = F.explain(s, R, job)
    assert card['code'] == code and card['meaning'] and card['todo'] and 'Nothing was sent' in card['meaning']
    assert not PLAIN.search(f'{card["heading"]} {card["meaning"]} {card["todo"]}')
    assert card['details']['line'] == REFUSALS[code].strip()  # the script's own words stay in the folded part
    # the line of the job's own card says the same, never the script's words, and the next step too where the page has no other card
    said = RN.reason({'status': 'failed', 'outcome': REFUSALS[code].strip()}, AUDIT + REFUSALS[code])
    assert said == (f'{card["meaning"]} {card["todo"]}' if code in ('P7', 'P8') else card['meaning'])
    assert RN.reason({'status': 'failed', 'outcome': 'refused: x (exit 1)'}, 'x') == 'X'
    # a step that goes on without the answer prints the same refusal, and what stopped the run came later
    if code in ('P1', 'P5'):
        log(REFUSALS[code] + 'page readings not done (above): the PDF goes on without them\n▶ 4/5 apply\nboom\n')
        assert F.explain(s, R, job)['code'] == 'H2'


@pytest.mark.parametrize('kind', ['ai-retry', 'ai-retry-estimate'])
def test_asking_the_ai_again_with_a_damaged_cost_record_names_its_own_buttons(setup, kind):  # noqa: F811
    c = {'text': REFUSALS['P5'], 'status': 'failed', 'job': {'kind': kind}}
    row = next(row for row in F.ROWS if row[2](c))
    assert row[0] == 'P5r' and row[6] == F.RETRY_TODO and row[7] == []


def test_a_batch_that_stopped_for_its_costs_says_so_once_they_can_be_read_again(ready):  # noqa: F811
    s, _ = ready
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    put(
        jobs.folder(s['jobs']),
        f'{job["id"]}.log',
        'stopped: The saved cost records of 2 PDFs are damaged: "a" (it is empty)\n',
    )
    jobs.update(s['jobs'], job['id'], status='failed', exit=1)
    card = BT.state(s, 'bb')['not_started']
    assert "batch limit couldn't be checked" in card['meaning'] and card['todo'] == F.START_AGAIN
    put(jobs.folder(s['jobs']), f'{job["id"]}.log', 'something else\n')
    assert BT.state(s, 'bb')['not_started'] is None


# ------------------------------------------------------------------ an error in words
@pytest.mark.parametrize(
    'number,cause',
    [
        (errno.ENOSPC, 'the disk is full'),
        (errno.EACCES, "doesn't have permission"),
        (errno.EBUSY, 'a file is in use'),
        (errno.ENOENT, 'is missing'),
        (errno.EIO, None),
    ],
)
def test_a_cause_is_said_only_when_it_is_known(number, cause, capsys):
    said = plainerrors.failed("The files couldn't be moved", OSError(number, os.strerror(number), '/x/y'))
    assert (cause in said) if cause else said.startswith("The files couldn't be moved. Try again. ")
    assert not PLAIN.search(said) and '/x/y' not in said and said.endswith(damage.PERSISTS)
    assert f'{type(OSError(number, "")).__name__}: [Errno {number}]' in capsys.readouterr().err


def test_another_error_leaves_its_whole_text_in_the_log(monkeypatch):
    lines = []
    monkeypatch.setattr(plainerrors, '_write', lines.append)
    try:
        {}['a key']
    except KeyError as e:
        said = plainerrors.failed("The draft couldn't be built", e)
    assert said == f"The draft couldn't be built. Try again. {damage.PERSISTS}"
    assert "KeyError: 'a key'" in lines[0] and 'test_still_approved.py' in lines[0]


NAMES = re.compile(r'type\((?:e|x|ex|exc|err|error)\)\.__name__|\be\.strerror|\bx\.strerror')
LOGS = re.compile(r'\b(?:applog|log|say|print|note)\(')


def test_no_page_of_the_app_puts_an_errors_name_in_a_message():
    """Only what goes to a log may name it."""
    found = []
    for name in sorted(os.listdir(os.path.join(HERE, 'webapp'))):
        if name.endswith('.py'):
            lines = open(os.path.join(HERE, 'webapp', name), encoding='utf-8').read().splitlines()
            found += [f'{name}: {line.strip()}' for line in lines if NAMES.search(line) and not LOGS.search(line)]
    # its words go to a job's log, where webapp/failures.py reads them
    assert found == ['stillapproved.py: return f"a PDF or the list of PDFs can\'t be read ({e.strerror})"']
