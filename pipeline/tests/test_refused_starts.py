"""test_refused_starts.py: a start that is refused leaves the files of its batch, or of its run, as they were (batch_api.sh, run_api.sh).

The lists of a batch's PDFs, what was agreed before sending and the replies of an earlier batch are written only once every check has passed, so
the summary of a batch says the same before and after a start that was refused. The scripts run for real, with no network, no key and no cost.

    python -m pytest tests/test_refused_starts.py -q
"""

import hashlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import replay  # noqa: E402
from test_ai_retry import book, fake_env  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_unreadable_costs import all_of, script  # noqa: E402

LISTS = {'books.tsv': 'one\t/x/one.pdf\t-\ntwo\t/x/two.pdf\t-\n', 'todo.tsv': 'two\t/x/two.pdf\t-\n'}
AGREED = {
    '.shown.json': '{"ceiling_usd": 2, "expected_usd": 1, "spent_usd": 0, "retry_usd": 0}',
    '.limits.json': '{"one": 1, "two": 1}',
}


@pytest.fixture
def batch(tmp_path):
    """(the folder of a batch whose two PDFs were paid for and not finished, its list of PDFs)."""
    B = tmp_path / 'runs' / 'batches' / 'bx'
    lines = ''
    for name in ('one', 'two'):
        put(str(B / name), 'run.json', json.dumps({'usage': {'cost_usd': 0.57}, 'model': 'anthropic/x'}))
        pdf = tmp_path / f'{name}.pdf'
        pdf.write_bytes(f'%PDF-1.4 {name}'.encode())
        lines += f'{name} {pdf}\n'
    books = tmp_path / 'books.txt'
    books.write_text(lines)
    return B, books


def start(B, *args, **env):
    return script('batch_api.sh', B.name, *map(str, args), RUNS_DIR=str(B.parent.parent), **{'RETRY': '1', **env})


def total(B):
    done = start(B, SUMMARY_ONLY='1')
    assert done.returncode == 0, done.stdout + done.stderr
    return next(line for line in (B / 'summary.md').read_text().splitlines() if 'books done' in line).split(' · wall')[
        0
    ]


def earlier(B, name, **more):
    """The record of an earlier run of this PDF, whose reply a FROM= start can use."""
    record = {'raw_reply': '{}', 'run': {'model': 'm'}, 'document': {'file': 'a.pdf'}, **more}
    put(str(B.parent / 'old' / name), 'record.json', json.dumps(record))


def sha_of(books):
    return hashlib.sha256(books.read_bytes()).hexdigest()


def list_changed(B, books):
    approved = sha_of(books)
    books.write_text(books.read_text() + '# changed\n')
    return [f'--list-sha256={approved}', books], {}, 'changed after it was approved'


def listed(text):
    def case(B, books):
        books.write_text(text)
        return [books], {}, 'no PDFs found' if text.startswith('#') else 'no '

    return case


def twice(B, books):
    first = books.read_text().splitlines()[0]
    books.write_text(f'{first}\n{first}\n')
    return [books], {}, 'duplicate short names'


def prompts(B, books):
    put(str(B), 'prompts.tsv', 'nobody\tworkorder_v17.md\n')
    return [books], {}, 'stopped: prompts.tsv'


def no_reply(B, books):
    return [books], {'FROM': 'old'}, 'no saved reply under old for one, two'


def one_reply_is_missing(B, books):
    earlier(B, 'one')
    return [books], {'FROM': 'old'}, 'no saved reply under old for two'


def one_record_is_damaged(B, books):
    earlier(B, 'one')
    put(str(B.parent / 'old' / 'two'), 'record.json', '{"raw_reply"')
    return [books], {'FROM': 'old'}, 'Nothing was made'


def one_record_was_changed(B, books):
    earlier(B, 'one')
    earlier(B, 'two', saved_steps={'schema': replay.FORMAT, 'evidence': 'x'})
    return [books], {'FROM': 'old'}, 'decision record changed'


def another_intake(B, books):
    for name in ('one', 'two'):
        earlier(B, name)
        put(str(B.parent / 'old' / name / '_intake'), 'intake.json', '{}')
    put(str(B / 'two' / '_intake'), 'intake.pdf', 'of another intake')
    return [books], {'FROM': 'old'}, 'stale intake PDF'


def unreadable_costs(B, books):
    put(str(B / 'two'), 'run.json', '{"usage": {"cost_usd": -1}}')
    return [books], {}, 'The saved cost record of "two" is damaged'


REFUSED = {
    'the list changed after it was approved': list_changed,
    'an empty list': listed('# nothing\n'),
    'a PDF that is not there': listed('one /not/there.pdf\n'),
    'a line that has no path': listed('one\n'),
    'a name given twice': twice,
    'no such list': lambda B, books: ([books.with_name('none.txt')], {}, 'not a folder, PDF or book list'),
    'a prompt for no PDF': prompts,
    'no reply to use again': no_reply,
    'a reply for the first PDF alone': one_reply_is_missing,
    'a damaged record of the second PDF': one_record_is_damaged,
    'a changed record of the second PDF': one_record_was_changed,
    'another intake of the second PDF': another_intake,
    "costs that can't be read": unreadable_costs,
    'REPLAY_MODE': lambda B, books: ([books], {'REPLAY_MODE': 'x'}, 'REPLAY_MODE is exact or compare'),
    'JOBS': lambda B, books: ([books], {'JOBS': 'x'}, 'JOBS must be'),
    'BATCH_MAX_USD': lambda B, books: ([books], {'BATCH_MAX_USD': 'ten'}, 'BATCH_MAX_USD must be'),
}


@pytest.mark.parametrize('lists', [True, False], ids=['with its lists', 'without lists'])
@pytest.mark.parametrize('what', REFUSED)
def test_a_refused_batch_start_changes_nothing(batch, what, lists):
    B, books = batch
    for name, text in {**AGREED, **(LISTS if lists else {})}.items():
        put(str(B), name, text)
    args, env, why = REFUSED[what](B, books)
    said = total(B)
    before = all_of(B)
    done = start(B, *args, **env)
    out = done.stdout + done.stderr
    assert done.returncode != 0 and why in out and 'Traceback' not in out, out
    assert 'import sys' not in out and 'sys.exit' not in out, out  # the message, never the script's own code after it
    assert all_of(B) == before, sorted(set(all_of(B)) ^ set(before))
    assert total(B) == said
    if what != "costs that can't be read":
        assert said == '0 of 2 books done · Total Cost: $1.14 (expected $1.00, max estimated $2.00)'


@pytest.mark.parametrize('what', REFUSED)
def test_a_refused_start_of_a_new_batch_makes_no_folder(batch, what):
    B, books = batch
    if what in ('a prompt for no PDF', 'another intake of the second PDF', "costs that can't be read"):
        pytest.skip('it needs a file in the folder of the batch')
    args, env, why = REFUSED[what](B, books)
    new = B.with_name('new')
    done = start(new, *args, RETRY='', **env)
    assert done.returncode != 0 and why in done.stdout + done.stderr and not new.exists(), done.stdout + done.stderr


def test_a_batch_over_its_limit_keeps_its_lists_and_what_was_agreed(batch, tmp_path):
    """The estimates are made first, and are kept. Everything the batch's page and its summary read stays."""
    B, books = batch
    books.write_text(f'one {tmp_path / "one.pdf"}\nnew {book(tmp_path, n=16)}\n')
    put(str(B / 'one'), 'workorder.ai.json', '{}')
    for name, text in {**AGREED, **LISTS}.items():
        put(str(B), name, text)
    said, before = total(B), {name: (B / name).read_text() for name in (*AGREED, *LISTS, 'one/run.json')}
    env = {key: value for key, value in fake_env(tmp_path).items() if key not in ('RUN_DIR', 'RUNS_DIR')}
    done = start(B, books, **{**env, 'LANG_TAGS': 'off', 'BATCH_MAX_USD': '1.2'})
    out = done.stdout + done.stderr
    assert done.returncode != 0 and 'more than the limit of $1.20 per batch' in out, out
    assert {name: (B / name).read_text() for name in before} == before and total(B) == said
    assert (B / 'new' / 'run.json').exists() and not (tmp_path / 'calls.jsonl').exists()


def test_a_batch_whose_list_an_earlier_refusal_emptied_shows_its_pdfs_again(batch):
    B, _ = batch
    said = total(B)
    put(str(B), 'books.tsv', '')
    assert total(B) == said and said.startswith('0 of 2 books done · AI cost $1.140')


def test_a_new_summary_leaves_the_lists_of_a_batch_that_is_running(batch):
    B, _ = batch
    for name, text in LISTS.items():
        put(str(B), name, text)
    total(B)
    assert {name: (B / name).read_text() for name in LISTS} == LISTS


def test_a_batch_that_starts_has_its_lists_and_replies(batch):
    """What the checks kept back is there once they have passed: each PDF is started with its own reply, and an earlier one's parts are gone."""
    B, books = batch
    for name in ('one', 'two'):
        earlier(B, name)
    for name, text in AGREED.items():
        put(str(B), name, text)
    put(str(B), 'one.reply.txt.pages.json', '{"of": "an earlier start"}')
    done = start(B, books, FROM='old', KEEP='1')
    assert 'saved replies found for every book' in done.stdout and '3/3 summary' in done.stdout, (
        done.stdout + done.stderr
    )
    assert [line.split('\t')[0] for line in (B / 'books.tsv').read_text().splitlines()] == ['one', 'two']
    assert (B / 'todo.tsv').exists() and not (B / '.shown.json').exists() and not (B / '.limits.json').exists()
    for name in ('one', 'two'):
        reply = B / f'{name}.reply.txt'
        assert reply.read_text() == '{}' and replay.bundle(str(reply))['legacy'] is True
    assert not (B / 'one.reply.txt.pages.json').exists()


# ------------------------------------------------------------------ one PDF
def test_a_refused_start_of_a_new_run_makes_no_folder(tmp_path):
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'%PDF-1.4')
    reply = tmp_path / 'reply.txt'
    reply.write_text('{}')
    sealed = tmp_path / 'sealed.txt'
    replay.export({'raw_reply': '{}', 'run': {'model': 'm'}, 'document': {'sha256': '0' * 64}}, sealed)
    for env, why in (
        ({'AI_RETRY': '1'}, 'not waiting for a review'),
        ({'AI_RETRY': '1', 'REPLY': str(reply)}, 'refusing AI_RETRY with a saved reply'),
        ({'REPLAY_REQUIRED': '1'}, 'missing saved reply'),
        ({'REPLY': str(sealed)}, 'wrong original PDF'),
        ({'REPLY': str(tmp_path / 'none.txt')}, 'no such file: REPLY='),
        ({'REPLY': str(reply), 'LANG_REPLY': str(tmp_path / 'none.json')}, 'no such file: LANG_REPLY='),
        ({'REPLY': str(reply), 'PAGES_REPLY': str(tmp_path / 'none.json')}, 'no such file: PAGES_REPLY='),
        ({'SAVED_REPLY_ONLY': '1'}, 'there is no saved reply'),
    ):
        done = script('run_api.sh', str(pdf), 'a', 'one', RUNS_DIR=str(tmp_path / 'runs'), **env)
        out = done.stdout + done.stderr
        assert done.returncode != 0 and why in out and 'Traceback' not in out, out
        assert not (tmp_path / 'runs').exists(), env
