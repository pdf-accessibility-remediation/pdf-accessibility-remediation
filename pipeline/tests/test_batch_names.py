"""test_batch_names.py: a PDF of a batch is the one whose name and path a person chose, whatever is in them. The lists of a batch separate their fields
with a tab and their rows with a line break, so a name with one of those is refused before anything is written; every other name works
(lib/booklist.py, batch_api.sh, webapp/batchlist.py, webapp/batches.py).

The scripts run for real on made-up PDFs, against the fake OpenRouter of tests/fakeor. No network, no key, no cost.

    python -m pytest tests/test_batch_names.py -q
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import booklist, damage  # noqa: E402
from test_ai_retry import book, fake_env  # noqa: E402
from test_batch_list import files, listed, ready, record, write_list  # noqa: E402,F401  (ready: a fixture)
from test_batches import ready_batch, refill  # noqa: E402
from test_before_sending import approved, batch_env, calls_of, sha  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_spend import run_folder  # noqa: E402
from test_unreadable_costs import all_of, script  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from webapp import batches as BT  # noqa: E402
from webapp import batchlist as BL  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import stillapproved  # noqa: E402
from webapp import trash as TR  # noqa: E402

LISTED = [  # the names a book list can hold
    'Two  words.pdf',
    'He said "so".pdf',
    "O'Brien's.pdf",
    'ʻŌlelo Hawaiʻi e\u0301.pdf',
    '漢字 かな vol 2.pdf',
    '100% %20 %s.pdf',
    '-n leading.pdf',
    '$HOME `x` \\n.pdf',
]
MARKS = [
    'one | two.pdf',
    'number #5.pdf',
]  # "|" and "#" are marks of the list itself: from a folder, or by themselves, they work
UNSEEN = {
    'tab': '\t',
    'line break': '\n',
    'return': '\r',
    'control': '\x01',
    'next line': '\x85',
    'line separator': '\u2028',
}


@pytest.fixture(scope='module')
def pdfs(tmp_path_factory):
    """PDFs that are all different, one for each name."""
    out = []
    for i in range(len(LISTED) + len(MARKS)):
        top = tmp_path_factory.mktemp('pdf')
        out.append(Path(book(top, n=6 + i)))
    return out


def sent_for(B):
    """{the short name: the SHA-256 of the PDF its request was made from}."""
    return {path.parent.name: json.loads(path.read_text())['source']['sha256'] for path in Path(B).glob('*/run.json')}


def run_batch(tmp_path, *args):
    return subprocess.run(
        ['bash', 'batch_api.sh', 'bx', *map(str, args)],
        cwd=HERE,
        env=batch_env(tmp_path, JOBS='4'),
        capture_output=True,
        text=True,
        timeout=600,
    )


# ------------------------------------------------------------------ names that work
def test_a_list_sends_each_pdf_under_its_own_name(pdfs, tmp_path):
    short = ['a', '"b"', "c'c", 'ʻŌ', '漢字', '100%', '-n', 'g|$x']
    want, lines = {}, ''
    folder = tmp_path / 'some %d folder\'s "x"'
    folder.mkdir()
    for name, file, pdf in zip(short, LISTED, pdfs, strict=False):
        shutil.copyfile(pdf, folder / file)
        lines += f'{name} {folder / file}\n'
        want[name] = sha(pdf)
    books = tmp_path / 'books.txt'
    books.write_text(lines)
    done = run_batch(tmp_path, *approved(books))
    said = done.stdout + done.stderr
    B = tmp_path / 'runs' / 'batches' / 'bx'
    assert done.returncode == 0 and calls_of(tmp_path) == ['workorder'] * len(want), said[-3000:]
    assert sent_for(B) == want
    rows = [
        line for line in (B / 'summary.md').read_text().splitlines() if 'waiting for review' in line and line[0] == '|'
    ]
    assert len(rows) == len(want) and {len(re.split(r'(?<!\\)\|', row)) for row in rows} == {12}  # ten cells in each


def test_a_folder_sends_each_pdf_under_its_own_name(pdfs, tmp_path):
    folder = tmp_path / 'the PDFs'
    folder.mkdir()
    names = [*LISTED[:4], *MARKS]
    want = set()
    for name, pdf in zip(names, pdfs, strict=False):
        shutil.copyfile(pdf, folder / name)
        want.add(sha(pdf))
    done = run_batch(tmp_path, folder)
    found = sent_for(tmp_path / 'runs' / 'batches' / 'bx')
    assert done.returncode == 0 and len(found) == len(names) and set(found.values()) == want, done.stdout[-3000:]


def test_the_app_sends_each_pdf_under_its_own_name(pdfs, setup, monkeypatch):  # noqa: F811
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    s = settings(setup)
    for name, pdf in zip(LISTED, pdfs, strict=False):
        shutil.copyfile(pdf, setup / 'uploads' / name)
    keys = [b['key'] for b in BK.listing(s)]
    assert len(keys) == len(LISTED)
    ready_of(setup, s, keys)
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    assert stillapproved.changed(s['jobs'], job) is None
    env = {**batch_env(setup, JOBS='4'), **job['env_set'], 'JOBS': '4'}
    done = subprocess.run(job['argv'], cwd=HERE, env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert sorted(sent_for(setup / 'runs' / 'batches' / 'bb').values()) == sorted(
        sha(pdf) for pdf in pdfs[: len(LISTED)]
    )


def ready_of(setup, s, keys):  # noqa: F811
    """A batch of these PDFs with their estimates, as the app's estimate jobs leave it."""
    for job in BT.start(s, [], keys, 'bb'):
        jobs.update(s['jobs'], job['id'], status='done', exit=0)
        run_folder(setup, name='batches', label=f'bb/{job["run"].split("/")[-1]}', worst=0.6)


@pytest.mark.parametrize('name', [*LISTED, *MARKS])
def test_one_pdf_by_itself_has_any_name(pdfs, tmp_path, name):
    folder = tmp_path / "it's"
    folder.mkdir()
    shutil.copyfile(pdfs[0], folder / name)
    env = {**fake_env(tmp_path), 'ESTIMATE': '1', 'RUN_DIR': str(folder / 'run')}
    args = ['bash', 'run_api.sh', str(folder / name), 'book', 'r1', f'--pdf-sha256={sha(pdfs[0])}']
    for said in (
        '1/5 audit (no model)',
        'reusing the audit already in',
    ):  # the second start finds the audit of the first
        done = subprocess.run(args, cwd=HERE, env=env, capture_output=True, text=True)
        assert done.returncode == 0 and said in done.stdout, (done.stdout + done.stderr)[-3000:]


# ------------------------------------------------------------------ names that are refused
@pytest.mark.parametrize('how', ['list', 'folder', 'by itself', 'short name'])
@pytest.mark.parametrize('what', UNSEEN)
def test_a_name_that_no_list_can_carry_starts_nothing(tmp_path, what, how):
    if what == 'line break' and how in ('list', 'short name'):
        return  # it ends the row: the rest is another one
    mark = UNSEEN[what]
    first, second = tmp_path / 'PDFs' / 'book.pdf', tmp_path / 'PDFs' / f'book.pdf{mark}vol.pdf'
    first.parent.mkdir()
    first.write_bytes(b'%PDF-1.4 not chosen')
    second.write_bytes(b'%PDF-1.4 chosen')
    books = tmp_path / 'books.txt'
    books.write_text(f'one {second}\n' if how == 'list' else f'o{mark}ne {first}\n', newline='')
    source = {'folder': second.parent, 'by itself': second}.get(how, books)
    if how == 'short name' and what == 'tab':
        assert booklist.read(str(books)) != [('one', str(first), '-')]  # "o" and a path "ne …": there is no such file
    done = script('batch_api.sh', 'bx', str(source), RUNS_DIR=str(tmp_path / 'runs'), **fake_only(tmp_path))
    said = done.stdout + done.stderr
    assert done.returncode != 0 and calls_of(tmp_path) == [] and 'Traceback' not in said, said
    assert not (tmp_path / 'runs' / 'batches' / 'bx').exists()
    if not (how == 'short name' and what == 'tab'):
        assert f'[U+{ord(mark):04X}]' in said and 'Nothing was started. To continue, rename it' in said, said


def fake_only(tmp_path):
    env = fake_env(tmp_path)
    return {key: env[key] for key in ('OPENROUTER_API_KEY', 'FAKE_OR', 'PYTHONPATH', 'COST_HISTORY')}


def test_a_tab_is_white_space_only_beside_the_marks_of_the_list(tmp_path):
    path = f'{tmp_path}/a b.pdf'
    for line in (
        f'one\t{path}',
        f'one \t "{path}"',
        f'  one {path}\t|\tx.pdf',
        f'one {path} | x.pdf\t# said',
        f'one {path}\t# x\ty',
        f'one {path}\t',
        f'\tone {path} \t ',
        f'one {path} | x.pdf\t',
    ):
        ((name, found, result),) = booklist.parse(f'{line}\r\n'.encode(), str(tmp_path / 'books.txt'))
        assert (name, found) == ('one', path) and result in ('-', 'x.pdf'), line
    for line in (
        f'one {tmp_path}/a\tb.pdf',
        f'one {tmp_path}/a\tb.pdf\t',
        f'one {path} | x\ty.pdf',
        f'one {path}\x0b',
        f'one {path}\r\r',
    ):
        with pytest.raises(booklist.Unusable, match=r'\[U\+00'):
            booklist.parse(f'{line}\n'.encode(), str(tmp_path / 'books.txt'))


def test_a_pdf_whose_path_has_a_line_break_is_not_run(tmp_path):
    folder = tmp_path / 'a\nb'
    folder.mkdir()
    (folder / 'x.pdf').write_bytes(b'%PDF-1.4')
    done = script('run_api.sh', str(folder / 'x.pdf'), 'book', 'r1', RUN_DIR=str(tmp_path / 'run'))
    assert done.returncode != 0 and 'has a line break in it' in done.stdout and not (tmp_path / 'run').exists()


@pytest.mark.parametrize('what', UNSEEN)
def test_the_app_makes_no_batch_with_such_a_name(setup, monkeypatch, what):  # noqa: F811
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup)
    keys = [b['key'] for b in BK.listing(s)][:2]
    real = BK.by_key
    bad = str(setup / 'uploads' / f'x{UNSEEN[what]}y.pdf')

    def by_key(s, key):
        found = real(s, key)
        if key == keys[1]:
            shutil.copyfile(found['path'], bad)
            found = {**found, 'path': bad}
        return found

    monkeypatch.setattr(BK, 'by_key', by_key)
    before = files(s)
    with pytest.raises(ValueError, match="has a file name a batch can't use"):
        BT.start(s, [], keys, 'bb')
    assert files(s) == before and not BT.exists(s, 'bb')


@pytest.mark.parametrize('what', UNSEEN)
def test_the_app_starts_no_list_with_such_a_name(ready, what):  # noqa: F811
    """The list was changed after the batch was made, and the PDF renamed like it."""
    s, _ = ready
    path = listed(s).splitlines()[1].split(' ', 1)[1]
    write_list(s, listed(s).replace(path, f'{path}{UNSEEN[what]}vol.pdf'))
    before = files(s)
    with pytest.raises(ValueError, match='list of PDFs is damaged'):
        BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    assert files(s) == before and BT.page(s, 'bb')


@pytest.mark.parametrize('part', ['list', 'ocr'])
@pytest.mark.parametrize(
    'line', ['{name}{sep}/x/a\tb.pdf\n', '{name}{sep}/x/a\nother /x/b.pdf\n', 'other{sep}/x/a.pdf\n', 5], ids=str
)
def test_a_line_from_the_trash_that_does_not_fit_brings_nothing_back(ready, part, line):  # noqa: F811
    s, names = ready
    if part == 'ocr' and line == '{name}{sep}/x/a\tb.pdf\n':
        line = '{name}{sep}jpn\x01\n'  # a tab is what separates its fields
    if isinstance(line, str):
        line = line.format(name=names[0], sep=' ' if part == 'list' else '\t')
    kept = {**BT.book_lines(s, 'bb', [names[0]])[names[0]], part: line}
    write_list(s, '\n'.join(row for row in listed(s).splitlines() if not row.startswith(f'{names[0]} ')) + '\n')
    before = files(s)
    with pytest.raises(damage.Refused):
        BT.restore_books(s, 'bb', {names[0]: kept})
    assert files(s) == before


def test_a_pdf_comes_back_from_the_trash_with_its_lines(ready):  # noqa: F811
    s, names = ready
    put(BT.folder(s, 'bb'), 'ocr_langs.tsv', f'# x\n{names[0]}\tjpn+eng\t1\t2-3\t-\n')
    whole = listed(s), (Path(BT.folder(s, 'bb')) / 'ocr_langs.tsv').read_text(), record(s)
    BL.refuse_lines(s, 'bb', BT.book_lines(s, 'bb', names))
    moved = BT.book_lines(s, 'bb', [names[0]])
    write_list(s, '\n'.join(row for row in listed(s).splitlines() if not row.startswith(f'{names[0]} ')) + '\n')
    BT.restore_books(s, 'bb', moved)
    assert (listed(s), (Path(BT.folder(s, 'bb')) / 'ocr_langs.tsv').read_text(), record(s)) == whole


def test_put_back_with_a_damaged_line_leaves_all_as_it_was(setup, monkeypatch):  # noqa: F811
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    ready_batch(setup, s)
    names = [b['name'] for b in BT.state(s, 'bb')['books']]
    TR.move_batch(s, 'bb', [names[0]])
    log = Path(TR._log_path(s))
    entries = json.loads(log.read_text())
    row = next(entry for entry in entries if entry.get('books'))
    row['books']['list'] = row['books']['list'].rstrip('\n') + '\tvol.pdf\n'
    log.write_text(json.dumps(entries))
    before = files(s), sorted(all_of(setup / 'Trash'))
    with pytest.raises((ValueError, TR.Refused)):
        TR.put_back(s, row['move'])
    assert (files(s), sorted(all_of(setup / 'Trash'))) == before


# ------------------------------------------------------------------ no field takes another one's place
def starts(tmp_path, row, given):
    """What the batch script's own loop starts for a row of its list, with stand-ins for the scripts it calls. given: the SHA-256 of the PDFs that
    the batch was approved with."""
    text = Path(HERE, 'batch_api.sh').read_text(encoding='utf-8')
    loop = re.search(r'^each\(\) \{.*?^\}$', text, re.M | re.S).group(0)
    B = tmp_path / 'bx'
    B.mkdir(exist_ok=True)
    (tmp_path / 'todo.tsv').write_text(row)
    (tmp_path / 'run_api.sh').write_text('printf "[%s]" "$@" >> started.txt\n')
    (tmp_path / 'started.txt').write_text('')
    env = {
        **os.environ,
        'B': str(B),
        'LABEL': 'bx',
        'STEP': 'estimate',
        'LISTS': str(tmp_path),
        'JOBS': '1',
        'KEEP': '1',
        'PDFS_SHA': given,
    }
    done = subprocess.run(
        ['bash', '-c', f'{loop}\neach estimate'], cwd=tmp_path, env=env, capture_output=True, text=True
    )
    return (tmp_path / 'started.txt').read_text(), done.stdout + done.stderr


def test_a_row_without_its_sha_or_with_an_empty_field_is_not_started(tmp_path):
    whole = 'a' * 64
    assert starts(tmp_path, f'one\t/x/a b.pdf\t-\t{whole}\n', 'f')[0] == f'[/x/a b.pdf][one][bx][--pdf-sha256={whole}]'
    assert starts(tmp_path, 'one\t/x/a b.pdf\t-\t-\n', '')[0] == '[/x/a b.pdf][one][bx]'
    for row in (
        'one\t/x/a.pdf\t-\t-\n',  # the batch was given a SHA-256 for each
        'one\t/x/a.pdf\t-\t\n',
        f'one\t/x/a.pdf\t\t{whole}\n',
        f'\t/x/a.pdf\t-\t{whole}\n',
        f'one\t\t-\t{whole}\n',
        f'one\t/x/a.pdf\t-\t{whole[1:]}\n',
        f'one\t/x/a.pdf\tvol.pdf\t-\ttwo\t/x/b.pdf\t-\t{whole}\n',
        'one\t/x/a.pdf\t-\n',
    ):
        started, said = starts(tmp_path, row, 'f')
        assert started == '' and 'is damaged' in said, (row, said)


def test_a_row_of_the_languages_with_an_empty_field_starts_nothing(tmp_path):
    B = tmp_path / 'runs' / 'batches' / 'bx'
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'%PDF-1.4')
    path = B / 'ocr_langs.tsv'
    for good in ('one\tjpn+eng', 'one\t-\t1\t-\t2-3, 7', '# a note\tx\t\ty', 'one\tscript/Latin\t-\t1\t-', ''):
        put(str(B), 'ocr_langs.tsv', good + '\n')
        booklist.ocr_languages(str(path))
    for bad in (
        'one\t\t1\t2-3',
        'one\tjpn\t\t\t4',
        '\tjpn',
        'one',
        'one\tjpn\tyes',
        'one\tjpn\t1\t2\t3\t4',
        'one\tjpn\r',
    ):
        put(str(B), 'ocr_langs.tsv', bad + '\n')
        before = all_of(B)
        done = script('batch_api.sh', 'bx', str(pdf), RUNS_DIR=str(tmp_path / 'runs'))
        assert done.returncode != 0 and 'stopped: ocr_langs.tsv, line 1' in done.stdout + done.stderr, bad
        assert all_of(B) == before


def test_what_the_app_writes_about_languages_can_be_read(tmp_path):
    path = tmp_path / 'ocr_langs.tsv'
    names = [{'name': name} for name in ('a', 'b', 'c')]
    path.write_text(
        BT.OCR_LANGS_HEAD
        + BT.ocr_langs_rows(
            {
                'books': names,
                'langs': {'a': 'jpn+eng', 'b': 'eng'},
                'reocr': {'b': True},
                'keep_cjk': {'a': [1, 2]},
                'some': {'b': [3]},
            }
        )
    )
    booklist.ocr_languages(str(path))


def test_the_summary_of_what_is_there_keeps_its_columns(tmp_path):
    B = tmp_path / 'runs' / 'batches' / 'bx'
    for name in ('a|b', '100% "x"', 'c\td'):
        put(str(B / name), 'run.json', '{"usage": {"cost_usd": 0.5}}')
    done = script('batch_api.sh', 'bx', RUNS_DIR=str(tmp_path / 'runs'), SUMMARY_ONLY='1')
    text = (B / 'summary.md').read_text()
    assert done.returncode == 0 and "isn't in the summary" in done.stderr, done.stderr
    rows = [line for line in text.splitlines() if line.startswith(('| a', '| 100'))]
    assert len(rows) == 2 and {len(re.split(r'(?<!\\)\|', row)) for row in rows} == {12} and 'c\td' not in text, text
