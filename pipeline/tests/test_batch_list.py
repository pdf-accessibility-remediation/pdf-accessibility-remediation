"""test_batch_list.py: the PDFs a batch's page shows, the ones a person approves and the ones batch_api.sh is given are the same (webapp/batchlist.py,
lib/booklist.py). A refusal starts, queues and writes nothing. No book, no model.

    python -m pytest tests/test_batch_list.py -q
"""

import copy
import hashlib
import json
import os
import subprocess
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import booklist, damage  # noqa: E402
from test_batches import ready_batch, refill  # noqa: E402
from test_damaged_details import kept_job, put  # noqa: E402
from test_spend import run_folder  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from webapp import batches as BT  # noqa: E402
from webapp import batchlist as BL  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import home as HM  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import runmeta as RM  # noqa: E402
from webapp import trash as TR  # noqa: E402


@pytest.fixture
def ready(setup, monkeypatch):
    """(settings, the names of its two PDFs): a batch that can be started, in test mode (saved replies)."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, test_batch_from='v8-p7a', trash_dir=str(setup / 'Trash'))
    ready_batch(setup, s)
    st = BT.state(s, 'bb')
    assert st['spend']['ok']
    return s, [b['name'] for b in st['books']]


def record(s, label='bb'):
    return json.load(open(BT.meta_path(s, label), encoding='utf-8'))


def write_record(s, data, label='bb'):
    put(s['jobs'], os.path.join('batches', f'{label}.json'), json.dumps(data))


def listed(s, label='bb'):
    return open(BT.list_path(s, label), encoding='utf-8').read()


def write_list(s, text, label='bb'):
    put(s['jobs'], os.path.join('batches', f'{label}.books.txt'), text)


def files(s):
    """Everything the app and the batch hold, but for locks, logs and the kept lists of the PDFs."""
    out = {}
    for base in (s['jobs'], os.path.join(s['runs'], 'batches')):
        for at, _, names in os.walk(base):
            for name in names:
                if not name.endswith(('.lock', '.log')) and '-cache.json' not in name and name != 'home-index.json':
                    path = os.path.join(at, name)
                    out[path] = open(path, 'rb').read()
    return out


def refused(s, names, saved=False):
    """Every action of the batch is refused, and nothing is queued or written."""
    before = files(s)
    acts = {
        'spend': lambda: BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']}),
        'again': lambda: BT.again(s, 'bb'),
        'language': lambda: BT.answer_language(s, 'bb', names[0], 'eng'),
        'start': lambda: BT.start_saved(s, [], 'bb', 'B'),
        'remove': lambda: BT.remove_saved(s, 'bb', names[0]),
    }
    if not saved:
        acts = {k: acts[k] for k in ('spend', 'again', 'language')}
    for name, act in acts.items():
        with pytest.raises(ValueError, match="damaged|is missing|not the one this batch was made with|isn't ready"):
            act()
        assert files(s) == before, name


# ------------------------------------------------------------------ one row of the record
def rows_without(books):
    """The batch's record with one of its rows damaged: (what was done, the rows)."""
    for n in range(len(books)):
        for key in ('name', 'key', 'file', 'book'):
            for value in ('missing', None, '', 3, True, ['x'], {}):
                rows = copy.deepcopy(books)
                if value == 'missing':
                    del rows[n][key]
                else:
                    rows[n][key] = value
                yield f'{n} {key} {value!r}', rows
    yield 'the first row alone', books[:1]
    yield 'the second row alone', books[1:]
    yield 'none', []
    yield 'the same row twice', [books[0], books[0]]
    yield 'one more', [*books, {**books[0], 'name': 'other'}]
    yield 'another name', [{**books[0], 'name': 'other'}, books[1]]
    yield 'only a name', [{'name': books[0]['name']}, books[1]]


def test_a_damaged_row_of_the_record_starts_nothing(ready):
    s, names = ready
    whole = record(s)
    for what, rows in rows_without(whole['books']):
        write_record(s, {**whole, 'books': rows})
        st = BT.state(s, 'bb')
        assert st['spend'] is None or st['spend']['ok'] is False, what
        assert BT.page(s, 'bb') and HM.page(s) and BT.nav(s, 'bb', st=st), what
        refused(s, names)
    write_record(s, whole)
    assert (
        BT.state(s, 'bb')['spend']['ok']
        and BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})['paid']
    )


# ------------------------------------------------------------------ the list batch_api.sh is given
def test_a_list_that_is_not_the_records_starts_nothing(ready, setup):
    s, names = ready
    whole = listed(s)
    head, first, second = whole.splitlines()
    path = first.split(' ', 1)[1]
    other = str(setup / 'uploads' / 'other.pdf')
    open(other, 'wb').write(open(path, 'rb').read() + b'another PDF')
    for text in (
        '',
        head,
        f'{head}\n{first}\n',
        f'{whole}more {other}\n',
        f'{head}\n{first}\n{first}\n',
        f'{whole}{first}\n',
        f'{head}\n{first}\n{second.split(" ", 1)[0]} {path}\n',  # both names, one PDF
        f'{head}\n{first.split(" ", 1)[0]} {other}\n{second}\n',  # the name of one PDF, the path of another
        f'{head}\n{first.split(" ", 1)[0]} {path}.gone.pdf\n{second}\n',
        f'{head}\n{first.split(" ", 1)[0]}\n{second}\n',
        f'{head}\n{first} | out.pdf\n{second}\n',
        f'{head}\n{first.split(" ", 1)[0]} relative.pdf\n{second}\n',
        '\x00',
    ):
        write_list(s, text)
        assert BT.page(s, 'bb')
        refused(s, names)
    os.remove(BT.list_path(s, 'bb'))
    assert BT.page(s, 'bb')
    refused(s, names)
    put(s['jobs'], os.path.join('batches', 'bb.books.txt'), whole)
    open(BT.list_path(s, 'bb'), 'ab').write(b'# caf\xe9\n')  # not UTF-8
    refused(s, names)
    write_list(s, whole)
    assert BT.state(s, 'bb')['spend']['ok']


def test_the_page_says_why_and_what_to_do(ready):
    s, names = ready
    write_list(s, listed(s).rsplit('\n', 2)[0] + '\n')
    st = BT.state(s, 'bb')
    why = damage.batch_list()
    assert st['phase'] == 'ready'
    assert st['spend'] == {'ok': False, 'why': why.text, 'code': 'damaged', 'card': why.card()}
    assert why.meaning in BT.page(s, 'bb')
    for message in (why, damage.batch_list(damage.EMPTY), damage.batch_details(damage.CUT), damage.batch_details(None)):
        words = message.text
        assert 'upload its PDFs again and start a new batch' in words and '.json' not in words and '.txt' not in words
    os.remove(BT.list_path(s, 'bb'))
    assert BT.state(s, 'bb')['spend']['why'] == damage.batch_list(missing=True).text  # gone: never called damaged


def test_a_pdf_that_changed_after_its_estimate_is_not_sent(ready):
    s, names = ready
    path = listed(s).splitlines()[1].split(' ', 1)[1]
    open(path, 'ab').write(b'changed')
    refused(s, names)


# ------------------------------------------------------------------ what was approved is what is sent
def test_the_approval_is_for_the_list_that_was_shown(ready):
    s, names = ready
    shown = BT.state(s, 'bb')['fingerprint']
    write_list(s, listed(s) + '# a line that changes nothing\n')
    with pytest.raises(ValueError, match='estimate changed'):
        BT.spend(s, 'bb', {'fingerprint': shown})
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    sha = hashlib.sha256(open(BT.list_path(s, 'bb'), 'rb').read()).hexdigest()
    assert job['argv'][:4] == ['bash', 'batch_api.sh', 'bb', f'--list-sha256={sha}'] and job['argv'][5:] == [
        BT.list_path(s, 'bb')
    ]


def test_the_approval_is_for_the_very_pdfs(ready):
    """The fingerprint of the PDFs is the one that batch_api.sh works out again: a line for each PDF of the list, in its order."""
    s, names = ready
    paths = [line.split(' ', 1)[1] for line in listed(s).splitlines() if not line.startswith('#')]
    shas = [hashlib.sha256(open(path, 'rb').read()).hexdigest() for path in paths]
    approved = hashlib.sha256(''.join(f'{name}\t{sha}\n' for name, sha in zip(names, shas)).encode()).hexdigest()
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    assert job['argv'][4] == f'--pdfs-sha256={approved}'
    assert booklist.content_fingerprint(BT.list_path(s, 'bb')) == approved
    with open(paths[1], 'ab') as file:
        file.write(b'another PDF')  # while the job waits: the list is the same
    assert booklist.content_fingerprint(BT.list_path(s, 'bb')) != approved


def test_a_finished_pdf_whose_file_is_gone_is_named_before_the_approval(ready):
    """It isn't sent, but batch_api.sh starts only when every PDF of its list is there."""
    s, names = ready
    found = BL.checked(s, 'bb', names)
    os.remove(found.paths[names[0]])
    with pytest.raises(damage.Refused, match='is missing'):
        BL.approved_contents(s, 'bb', found, names[1:])


@pytest.mark.parametrize('same_time', [False, True], ids=['a new file', 'with its size and time'])
def test_a_pdf_replaced_between_the_check_and_the_fingerprint_is_not_approved(ready, monkeypatch, same_time):
    """The bytes that are compared with the batch's record are the ones that the fingerprint covers: they are read once."""
    s, names = ready
    real = BL.checked

    def then_replaced(s, label, send=()):
        found = real(s, label, send)
        if send:  # the check of the PDFs to be sent has just passed
            path = found.paths[names[1]]
            before = os.stat(path)
            data = open(path, 'rb').read()
            open(path, 'wb').write(data[:-1] + b'#' if same_time else b'%PDF-1.4 another')
            if same_time:
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return found

    monkeypatch.setattr(BL, 'checked', then_replaced)
    shown, made = BT.state(s, 'bb')['fingerprint'], len(jobs.all_jobs(s['jobs']))
    with pytest.raises(damage.Refused, match='is not the one this batch was made with'):
        BT.spend(s, 'bb', {'fingerprint': shown})
    assert len(jobs.all_jobs(s['jobs'])) == made


def test_each_pdf_is_read_once_for_the_approval(ready, monkeypatch):
    s, names = ready
    found, read, real = BL.checked(s, 'bb', names), [], booklist.content
    monkeypatch.setattr(booklist, 'content', lambda path: read.append(path) or real(path))
    approved = BL.approved_contents(s, 'bb', found, names)
    assert read == [found.paths[name] for name in names]
    assert approved == booklist.content_fingerprint(BT.list_path(s, 'bb'))


def script(tmp_path, *args):
    return subprocess.run(
        ['bash', 'batch_api.sh', *args],
        cwd=HERE,
        env={**os.environ, 'AUTO': '1', 'RUNS_DIR': str(tmp_path / 'runs'), 'VERAPDF': 'off', 'FROM': 'none'},
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_the_script_starts_only_with_the_list_that_was_approved(tmp_path):
    """Between the click and the start, the job waits in the queue."""
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'%PDF-1.4')
    books = tmp_path / 'books.txt'
    books.write_text(f'one {pdf}\n')
    sha = hashlib.sha256(books.read_bytes()).hexdigest()
    same = script(tmp_path, 'b1', f'--list-sha256={sha}', str(books))
    assert 'no saved reply under none for one' in same.stdout + same.stderr  # past the list: it has nothing to replay
    plain = script(tmp_path, 'b2', str(books))
    assert 'no saved reply under none for one' in plain.stdout + plain.stderr  # started from a terminal
    books.write_text(f'one {pdf}\ntwo {pdf}\n')
    changed = script(tmp_path, 'b3', f'--list-sha256={sha}', str(books))
    said = changed.stdout + changed.stderr
    assert changed.returncode != 0 and 'the list of PDFs changed after it was approved' in said and '1/3' not in said
    for args in ((f'--list-sha256={sha}',), (f'--list-sha256={sha}', str(tmp_path)), ('--list-sha256=', str(books))):
        out = script(tmp_path, 'b4', *args)
        assert out.returncode != 0 and '1/3' not in out.stdout + out.stderr, args


def test_the_script_reads_a_list_as_before(tmp_path):
    lines = 'one /x/a b.pdf\n# a note\n\ntwo\t"/x/c.pdf" | "named.pdf"  # why\nthree sub/d.pdf\n'
    (tmp_path / 'books.txt').write_text(lines)
    assert booklist.read(str(tmp_path / 'books.txt')) == [
        ('one', '/x/a b.pdf', '-'),
        ('two', '/x/c.pdf', 'named.pdf'),
        ('three', str(tmp_path / 'sub' / 'd.pdf'), '-'),
    ]
    for bad in ('one\n', 'one /x/a.pdf | b/c.pdf\n'):
        (tmp_path / 'books.txt').write_text(bad)
        with pytest.raises(ValueError):
            booklist.read(str(tmp_path / 'books.txt'))


# ------------------------------------------------------------------ all of the estimates, or none
def test_new_estimates_are_queued_all_or_none(ready):
    s, names = ready
    made = len(jobs.all_jobs(s['jobs']))
    kept_job(s, 1, f'batches/bb/{names[1]}', status='running', pgid=os.getpid(), argv=['python'])
    with pytest.raises(ValueError, match='already running'):
        BT.again(s, 'bb')
    assert len(jobs.all_jobs(s['jobs'])) == made + 1
    kept_job(s, 1, f'batches/bb/{names[1]}', status='done')
    assert [j['run'].split('/')[-1] for j in BT.again(s, 'bb')] == names


def test_a_failure_while_the_estimates_are_queued_leaves_none(ready, monkeypatch):
    s, names = ready
    before = {j['id'] for j in jobs.all_jobs(s['jobs'])}
    real, calls = jobs.save, []

    def full_disk(J, job):
        calls.append(job['id'])
        if len(calls) == 2:
            raise OSError('no space')
        real(J, job)

    monkeypatch.setattr(jobs, 'save', full_disk)
    with pytest.raises(OSError):
        BT.again(s, 'bb')
    assert {j['id'] for j in jobs.all_jobs(s['jobs'])} == before


def test_a_pdf_waiting_for_its_review_gets_no_new_estimate(ready):
    """run_api.sh refuses one, and an open review page must not keep the others from their estimates."""
    s, names = ready
    put(os.path.join(BT.folder(s, 'bb'), names[0]), 'workorder.ai.json', '{}')
    kept_job(s, 1, f'batches/bb/{names[0]}', kind='review', status='running', pgid=os.getpid(), argv=['python'])
    assert [j['run'].split('/')[-1] for j in BT.again(s, 'bb')] == names[1:]


def test_a_saved_batch_is_checked_before_its_first_estimate(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup)
    BT.start(s, [], [b['key'] for b in BK.listing(s)][:2], 'bb', estimate=False)
    whole, names = record(s), [b['name'] for b in record(s)['books']]
    for what, rows in rows_without(whole['books']):
        write_record(s, {**whole, 'books': rows})
        assert BT.form_part(s, [], saved='bb'), what
        refused(s, names, saved=True)
    write_record(s, whole)
    text = listed(s)
    write_list(s, text.rsplit('\n', 2)[0] + '\n')
    refused(s, names, saved=True)
    write_list(s, text)
    assert len(BT.start_saved(s, [], 'bb', 'B')) == 2 and not BT.saved(s, 'bb')


# ------------------------------------------------------------------ batches that keep working
def test_whole_batches_still_start(ready, setup):
    """Partly finished, partly in the Trash, put back, stopped, and made from the terminal."""
    s, names = ready
    B = BT.folder(s, 'bb')
    mid = TR.move_batch(s, 'bb', [names[1]])['id']
    st = BT.state(s, 'bb')
    assert st['spend']['ok'] and [b['name'] for b in st['books']] == names[:1]
    TR.put_back(s, mid)
    st = BT.state(s, 'bb')
    assert st['spend']['ok'] and [b['name'] for b in st['books']] == names
    put(os.path.join(B, names[0]), 'record.json', json.dumps({'document': {'file': 'x.pdf', 'pages': 3}, 'run': {}}))
    st = BT.state(s, 'bb')
    assert st['spend']['ok'] and st['totals']['books_to_send'] == 1
    job = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    jobs.update(s['jobs'], job['id'], status='failed', exit=1)
    assert [j['run'].split('/')[-1] for j in BT.again(s, 'bb')] == names[1:]


def test_a_batch_from_the_terminal_is_shown_and_moved(setup, monkeypatch):
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    for name in ('a', 'b'):
        run_folder(setup, name='batches', label=f'tt/{name}', worst=0.6)
    st = BT.state(s, 'tt')
    assert [b['name'] for b in st['books']] == ['a', 'b'] and BT.page(s, 'tt') and not st['from_app']
    if st['phase'] == 'ready':
        assert st['spend']['ok'] is False
    with pytest.raises(ValueError):
        BT.spend(s, 'tt', {'fingerprint': st['fingerprint']})
    assert not jobs.all_jobs(s['jobs'])
    TR.put_back(s, TR.move_batch(s, 'tt', ['a'])['id'])
    TR.put_back(s, TR.move_batch(s, 'tt')['id'])
    assert [b['name'] for b in BT.state(s, 'tt')['books']] == ['a', 'b']


def test_the_list_and_the_record_change_together(ready):
    """A move and a start wait for each other, so neither sees the other half done."""
    s, names = ready
    done, bad = threading.Event(), []

    def look():
        while not done.is_set():
            with BT.meta_lock(s, 'bb'):
                try:
                    BL.checked(s, 'bb')
                except ValueError as e:
                    bad.append(str(e))

    watcher = threading.Thread(target=look)
    watcher.start()
    try:
        for _ in range(6):
            TR.put_back(s, TR.move_batch(s, 'bb', [names[0]])['id'])
    finally:
        done.set()
        watcher.join()
    assert bad == []
    with BT.meta_lock(s, 'bb'), BT.meta_lock(s, 'bb'):  # an action may call another one of the same batch
        pass
