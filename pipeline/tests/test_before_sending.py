"""test_before_sending.py: what run_api.sh and batch_api.sh check again right before an AI request (lib/sendcheck.py): the PDF is still the one a
person approved, and every cost of its batch can be read. Both can change while a job waits its turn, or while a question waits for its answer.

The scripts run for real on made-up books, against the fake OpenRouter of tests/fakeor (no network, no key, no cost).

    python -m pytest tests/test_before_sending.py -q
"""

import hashlib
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
import handedit_check  # noqa: E402
import suggest_ocr_lang  # noqa: E402
import test_hecheck as HAND  # noqa: E402
import test_ocr_lang_suggest as SUGGEST  # noqa: E402
from lib import booklist, hecheck, sendcheck  # noqa: E402
from test_ai_retry import book, fake_env, page_held  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_hecheck import copy, waiting  # noqa: E402,F401  (fixtures)
from test_refused_starts import AGREED, LISTS, batch, start, total  # noqa: E402,F401  (batch: a fixture)
from test_saved_reply_only import go  # noqa: E402
from test_saved_reply_pdf import NEEDS_JAVA, after_a_failed_step, held_run, untagged  # noqa: E402,F401  (held_run: a fixture)
from test_unreadable_costs import all_of  # noqa: E402

DEVELOPERS = "If the problem persists, report the issue to the app's developers."


def sha(path):
    with open(path, 'rb') as file:
        return hashlib.sha256(file.read()).hexdigest()


def when(args, env, line, act, answers='', first=''):
    """Runs a script, and calls act() once it has printed `line`. first: the answers it gets before that; answers: those it gets after.
    (its exit code, what it said)"""
    script = subprocess.Popen(
        ['bash', *map(str, args)],
        cwd=HERE,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    script.stdin.write(first)
    script.stdin.flush()
    said = []
    for one in script.stdout:
        said.append(one)
        if line in one:
            act()
            break
    rest, _ = script.communicate(answers, timeout=600)
    text = ''.join(said) + rest
    assert line in text and 'Traceback' not in text, text[-3000:]
    return script.returncode, text


def calls_of(tmp_path):
    log = tmp_path / 'calls.jsonl'
    return [json.loads(line)['kind'] for line in log.read_text().splitlines()] if log.exists() else []


# ------------------------------------------------------------------ the PDFs of a batch are the approved ones
def test_the_fingerprint_is_over_each_name_and_its_bytes_in_order(tmp_path):
    lines = ''
    for name in ('b', 'a'):
        (tmp_path / f'{name}.pdf').write_bytes(name.encode())
        lines += f'{name}\t{hashlib.sha256(name.encode()).hexdigest()}\n'
    books = tmp_path / 'books.txt'
    books.write_text(f'# two\nb b.pdf\na {tmp_path / "a.pdf"} | x.pdf\n')
    assert booklist.content_fingerprint(str(books)) == hashlib.sha256(lines.encode()).hexdigest()
    (tmp_path / 'a.pdf').unlink()
    with pytest.raises(ValueError, match='no such PDF: .*a.pdf'):
        booklist.content_fingerprint(str(books))


def approved(books):
    return [f'--list-sha256={sha(books)}', f'--pdfs-sha256={booklist.content_fingerprint(str(books))}', books]


@pytest.mark.parametrize('known', [True, False], ids=['known', 'not known'])
def test_a_pdf_replaced_after_the_approval_refuses_the_whole_batch(batch, tmp_path, known):  # noqa: F811
    B, books = batch
    for name, text in {**AGREED, **LISTS}.items():
        put(str(B), name, text)
    if known:  # its estimate says which file was looked at
        put(str(B / 'one' / '_intake'), 'intake.json', json.dumps({'original': {'sha256': sha(tmp_path / 'one.pdf')}}))
        put(str(B / 'two'), 'run.json', json.dumps({'source': {'sha256': sha(tmp_path / 'two.pdf')}}))
    args = approved(books)
    (tmp_path / 'two.pdf').write_bytes(b'%PDF-1.4 another')
    said, before = total(B), all_of(B)
    done = start(B, *args)
    out = done.stdout + done.stderr
    assert done.returncode != 0 and 'changed after it was approved' in out and '1/3' not in out, out
    assert ('the PDF of "two"' in out) is known and '"one"' not in out
    assert 'Nothing was started or changed.' in out and DEVELOPERS in out
    assert all_of(B) == before and total(B) == said
    new = B.with_name('new')
    assert start(new, *args, RETRY='').returncode != 0 and not new.exists()


@pytest.mark.parametrize('args', [['--pdfs-sha256='], ['--pdfs-sha256=x'], ['a.pdf'], []], ids=str)
def test_the_fingerprint_goes_with_one_list(batch, tmp_path, args):  # noqa: F811
    B, books = batch
    whole = f'--pdfs-sha256={"0" * 64}'
    given = [*args, books] if args and args[0].startswith('--') else [whole, *(tmp_path / 'one.pdf' for _ in args)]
    before = all_of(B)
    done = start(B, *given)
    assert done.returncode != 0 and '--pdfs-sha256' in done.stdout + done.stderr and all_of(B) == before


def batch_env(tmp_path, **more):
    env = {key: value for key, value in fake_env(tmp_path).items() if key != 'RUN_DIR'}
    return {**env, 'AUTO': '1', 'LANG_TAGS': 'off', 'REVIEW': '1', 'JOBS': '1', 'KEEP': '1', **more}


@pytest.mark.parametrize('replaced', [False, True], ids=['the same', 'replaced'])
def test_a_pdf_that_starts_later_is_checked_again_before_it_is_sent(tmp_path, replaced):
    lines = ''
    for name in ('one', 'two'):
        (tmp_path / name).mkdir()
        lines += f'{name} {book(tmp_path / name, n=16)}\n'
    books = tmp_path / 'books.txt'
    books.write_text(lines)
    (tmp_path / 'other').mkdir()
    other = book(tmp_path / 'other', n=35)

    def act():
        if replaced:
            shutil.copyfile(other, tmp_path / 'two' / 'book.pdf')

    args = ['batch_api.sh', 'bx', *approved(books)]
    code, said = when(args, batch_env(tmp_path), '2/3', act)
    B = tmp_path / 'runs' / 'batches' / 'bx'
    assert code == 0 and (B / 'one' / 'workorder.ai.json').exists(), said[-3000:]
    assert (B / 'two' / 'workorder.ai.json').exists() is not replaced
    assert calls_of(tmp_path) == ['workorder'] * (1 if replaced else 2)
    if replaced:
        log = (B / 'two.log').read_text()
        assert 'book.pdf changed after it was approved' in log and DEVELOPERS in log, log


@pytest.mark.parametrize('damage', ['the PDF', 'the audit'])
def test_the_bytes_that_were_approved_are_the_ones_that_are_sent(tmp_path, damage):
    """The question waits for its answer, and the file changes meanwhile. Or it was another one while it was audited, and is back."""
    src = book(tmp_path, n=16)
    (tmp_path / 'other').mkdir()
    other = book(tmp_path / 'other', n=35)
    R = tmp_path / 'run'

    def act():
        if damage == 'the PDF':
            shutil.copyfile(other, src)
        else:
            path = R / '_audit' / 'digest.json'
            digest = json.loads(path.read_text())
            digest['source']['sha256'] = sha(other)
            path.write_text(json.dumps(digest))

    args = ['run_api.sh', f'--pdf-sha256={sha(src)}', src, 'book', 'r1']
    code, said = when(args, fake_env(tmp_path, log=str(tmp_path / 'calls.jsonl')), '✓ 2/5 cost estimate', act, 'y\n')
    assert code != 0 and calls_of(tmp_path) == [] and 'changed after it was approved' in said, said[-3000:]


@pytest.mark.parametrize('what', ['nothing', 'replaced', 'costs'])
def test_the_page_readings_are_sent_only_for_the_approved_pdf(tmp_path, what):
    """ "Ask the AI again" about a page that wasn't read: its question waits, and the PDF or its costs change meanwhile."""
    src, R = page_held(tmp_path)
    args = ['run_api.sh', src, 'book', 'r1', f'--pdf-sha256={sha(src)}']
    env = {**fake_env(tmp_path), 'AI_RETRY': '1', 'PAGE_READS': '1'}
    code, said = when(args, env, 'dry run: nothing sent', lambda: change(what, Path(src), R), 'y\n')
    if what == 'nothing':
        assert code == 0 and calls_of(tmp_path) == ['page'], said[-3000:]
        return
    assert code != 0 and calls_of(tmp_path) == [] and re.search(SAID[what], said), said[-3000:]


@NEEDS_JAVA
def test_an_approved_pdf_without_tags_is_sent(tmp_path):
    """Its request is made from the copy that intake prepared, which is another file than the approved one."""
    src = untagged(tmp_path)
    R = tmp_path / 'run'
    env = {key: value for key, value in fake_env(tmp_path).items() if key != 'INTAKE'}
    done = subprocess.run(
        ['bash', 'run_api.sh', src, 'book', 'r1', f'--pdf-sha256={sha(src)}'],
        cwd=HERE,
        env={**env, 'AUTO': '1', 'REVIEW': '1', 'LANG_TAGS': 'off'},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0 and calls_of(tmp_path) == ['workorder'], (done.stdout + done.stderr)[-3000:]
    assert json.loads((R / 'run.json').read_text())['source']['sha256'] == sha(R / '_intake' / 'intake.pdf') != sha(src)


def test_another_pdf_than_the_approved_one_writes_nothing(tmp_path):
    src = book(tmp_path, n=16)
    for given in ('0' * 64, '', 'x'):
        env = fake_env(tmp_path)
        done = subprocess.run(
            ['bash', 'run_api.sh', src, 'book', 'r1', f'--pdf-sha256={given}'],
            cwd=HERE,
            env={**env, 'AUTO': '1'},
            capture_output=True,
            text=True,
        )
        assert done.returncode != 0 and not (tmp_path / 'run').exists() and calls_of(tmp_path) == [], done.stdout


# ------------------------------------------------------------------ the two scripts that send by themselves
@pytest.fixture(params=['check', 'requests', 'language'])
def one_request(request, tmp_path, monkeypatch):
    """A script that sends one request, after its estimate: (its module, its arguments, its PDF, its run folder, the requests it sent)."""
    monkeypatch.setenv('OCR_LANG_SEARCH', 'off')
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-key')
    monkeypatch.delenv('AUTO', raising=False)
    sent = []
    if request.param == 'language':
        script, (R, pdf) = suggest_ocr_lang, SUGGEST.first_run(tmp_path)
        args = [str(R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng', '--max-usd', '1']
        estimate, plan = os.path.join('_intake', suggest_ocr_lang.OL.ESTIMATE), 'plan_sha256'
        reply = json.dumps({'lang': 'jpn+eng', 'reason': 'kana'})
    else:
        script, R = handedit_check, Path(request.getfixturevalue('copy'))
        pdf, args = hecheck.edited_copy(str(R)), [str(R), '--model', SUGGEST.MODEL]
        estimate, plan, reply = hecheck.ESTIMATE, 'fingerprint', HAND.fenced({})
        if request.param == 'requests':
            obj = HAND.checked(str(R))
            args += [
                '--asks',
                hecheck.save_asks(str(R), [{'kind': 'alt', 'target': obj}, {'kind': 'reread', 'target': 1}]),
            ]
            estimate = hecheck.ASK_ESTIMATE

    def get(url, key=None):
        if url.endswith('/models'):
            prices = {'prompt': '3e-6', 'completion': '15e-6'}
            return {'data': [{'id': SUGGEST.MODEL, 'architecture': {'input_modalities': ['image']}, 'pricing': prices}]}
        return {'data': {'limit_remaining': 100, 'total_credits': 100, 'total_usage': 0}}

    def send(body):
        sent.append(body)
        return HAND.ok(reply)

    monkeypatch.setattr(script, 'get', get)
    monkeypatch.setattr(script.aisend, 'openrouter', lambda key, timeout: send)
    assert script.main([*args, '--dry-run']) == 0
    args += [f'--pdf-sha256={sha(pdf)}', f'--plan={json.loads((R / estimate).read_text())[plan]}']
    if '--asks' in args:
        args.append(f'--asks-sha256={sha(R / hecheck.ASKS_FILE)}')
    return script, args, Path(pdf), R, sent


def change(what, pdf, R):
    if what == 'replaced':
        pdf.write_bytes(pdf.read_bytes() + b'\n% another')
    elif what == 'gone':
        pdf.unlink()
    elif what == 'requests':
        hecheck.save_asks(str(R), [{'kind': 'reread', 'target': 1}])
    elif what == 'costs':
        put(str(R), 'run.json', '{')


SAID = {
    'replaced': r'changed after (?:it was|the cost was) approved',
    'gone': r'no such PDF: |the edited PDF is no longer in its place',
    'requests': r'the requests changed after the cost was approved',
    'costs': r'The saved cost record of this PDF is damaged',
}


@pytest.mark.parametrize('at', ['the start', 'the question', 'the question, with nothing given'])
@pytest.mark.parametrize('what', ['nothing', *SAID])
def test_one_request_is_sent_only_for_what_was_approved(one_request, monkeypatch, what, at):
    """At the question is the last moment before the request. A start in a terminal gives no SHA-256: what was there at its start counts."""
    script, args, pdf, R, sent = one_request
    if what == 'requests' and '--asks' not in args:
        return
    if at.endswith('given'):
        args = [arg for arg in args if not arg.startswith(('--pdf-sha256', '--plan', '--asks-sha256'))]
    answer = lambda question: (at != 'the start' and change(what, pdf, R)) or 'y'
    monkeypatch.setattr('builtins.input', answer)
    if at == 'the start':
        change(what, pdf, R)
    saved = {
        path: path.read_bytes()
        for path in (R / hecheck.SAVED, R / '_intake' / suggest_ocr_lang.OL.SAVED)
        if path.exists()
    }
    if what == 'nothing' or (what == 'requests' and at.endswith('given')):  # the request was already made from the file
        script.main(args)
        assert len(sent) == 1
        return
    with pytest.raises(SystemExit) as refused:
        script.main(args)
    assert re.match('refused before any AI request: ', refused.value.code) and re.search(SAID[what], refused.value.code)
    if what != 'costs':  # its message is lib/damage.py's, which test_unreadable_costs.py reads
        assert 'To continue, ' in refused.value.code and DEVELOPERS in refused.value.code
    assert sent == [] and all(path.read_bytes() == was for path, was in saved.items())  # no charge is recorded
    assert saved or not ((R / hecheck.SAVED).exists() or (R / '_intake' / suggest_ocr_lang.OL.SAVED).exists())


def test_a_hand_edit_whose_request_would_be_another_is_refused(one_request):
    """What the request is made of besides the edited PDF and the requests, such as the picture of a figure, can change too."""
    script, args, _, _, sent = one_request
    args = [arg if not arg.startswith('--plan') else '--plan=another' for arg in args]
    with pytest.raises(SystemExit, match='changed (?:after the cost was approved|since the estimate was shown)'):
        script.main([*args, '--yes'])
    assert sent == []


# ------------------------------------------------------------------ the costs of the whole batch
@pytest.fixture
def held_in_batch(held_run, tmp_path):  # noqa: F811
    """(the book, its run at the review stop in a batch, the folder of another PDF of it)."""
    src, paid = held_run
    R = tmp_path / 'batches' / 'bx' / 'one'
    shutil.copytree(paid, R)
    return src, R, R.with_name('two')


BROKEN = {'run.json': '{', 'record.json': '{"run"', 'attempts.json': '[{"cost_usd": -1}]'}


@pytest.mark.parametrize('name', BROKEN)
def test_a_retry_is_refused_once_another_pdf_of_its_batch_is_damaged(held_in_batch, tmp_path, name):
    src, R, two = held_in_batch
    put(str(two), name, BROKEN[name])
    before = all_of(R.parent)
    done, calls, _ = go(tmp_path, src, R, AI_RETRY='1')
    said = done.stdout + done.stderr
    assert done.returncode != 0 and calls == '' and 'Traceback' not in said, said[-3000:]
    assert 'The saved cost record of "two" is damaged' in said and all_of(R.parent) == before
    after_a_failed_step(R)
    before = all_of(R.parent)
    for env in ({}, {'REPLY': str(R / 'response.json')}):
        done, calls, _ = go(tmp_path, src, R, **env)
        said = done.stdout + done.stderr
        assert done.returncode != 0 and calls == '' and all_of(R.parent) == before, said[-3000:]
        assert 'put SAVED_REPLY_ONLY=1 before the same command' in said
    done, calls, _ = go(tmp_path, src, R, REVIEW='1', SAVED_REPLY_ONLY='1')
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    assert (R / 'workorder.ai.json').exists()


def test_the_damaged_trash_list_of_the_batch_counts_too(held_in_batch, tmp_path):
    src, R, _ = held_in_batch
    put(str(R.parent), 'trashed.json', '{')
    done, calls, _ = go(tmp_path, src, R, AI_RETRY='1')
    assert done.returncode != 0 and calls == '' and 'damaged' in done.stdout + done.stderr


def test_damage_elsewhere_stops_no_run_of_its_own(held_in_batch, tmp_path):
    """The folder above a run that isn't in a batch holds the other runs of the same PDF."""
    src, R, _ = held_in_batch
    mine = tmp_path / 'runs' / 'book' / 'r1'
    shutil.copytree(R, mine)
    put(str(mine.with_name('r0')), 'run.json', '{')
    done, calls, _ = go(tmp_path, src, mine, AI_RETRY='1')
    assert done.returncode == 0 and '"language"' in calls, (done.stdout + done.stderr)[-3000:]


def test_damage_while_the_question_waits_sends_nothing(tmp_path):
    src = book(tmp_path, n=16)
    R = tmp_path / 'batches' / 'bx' / 'one'
    env = {**fake_env(tmp_path), 'RUN_DIR': str(R)}
    code, said = when(
        ['run_api.sh', src, 'book', 'r1'],
        env,
        '✓ 2/5 cost estimate',
        lambda: put(str(R.with_name('two')), 'run.json', '{'),
        'y\n',
    )
    assert code != 0 and calls_of(tmp_path) == [] and 'The saved cost record of "two" is damaged' in said, said[-3000:]


def test_damage_before_the_language_step_leaves_it_out(tmp_path):
    """The work order is paid for by then, so the PDF goes on without the suggestions, and its review says that they are missing."""
    src = book(tmp_path, n=16)
    R = tmp_path / 'batches' / 'bx' / 'one'
    env = {**fake_env(tmp_path), 'RUN_DIR': str(R), 'REVIEW': '1'}
    code, said = when(
        ['run_api.sh', src, 'book', 'r1'],
        env,
        'work order written',
        lambda: put(str(R.with_name('two')), 'run.json', '{'),
        'y\ny\n',
        first='y\n',
    )
    assert code == 0 and calls_of(tmp_path) == ['workorder'], said[-3000:]
    assert 'The saved cost record of "two" is damaged' in said and 'some AI suggestions are missing' in said


def test_a_file_that_is_being_written_is_read_again(tmp_path, monkeypatch):
    """The PDFs of a batch write their details at the same time as others ask."""
    R = tmp_path / 'batches' / 'bx' / 'one'
    two = R.with_name('two')
    put(str(two), 'run.json', '{"usage": {"cost_')
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            put(str(two), 'run.json', '{"usage": {"cost_usd": 1}}')

    monkeypatch.setattr(sendcheck.time, 'sleep', sleep)
    assert sendcheck.batch_costs(str(R)) is None and len(waits) == 2
    put(str(two), 'run.json', '{')
    assert 'damaged' in sendcheck.batch_costs(str(R)) and sum(waits) < 10


def test_a_run_of_its_own_has_no_batch(tmp_path):
    assert sendcheck.batch_costs(str(tmp_path / 'book' / 'r1')) is None
