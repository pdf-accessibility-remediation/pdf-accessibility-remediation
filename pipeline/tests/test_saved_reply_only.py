"""test_saved_reply_only.py: a PDF whose costs can't be read is finished from the AI's reply that is already saved, and nothing else (lib/savedreply.py,
SAVED_REPLY_ONLY=1). Whatever the folder holds, no AI request is made; the damaged files are kept, and the cost goes on saying that it can't be read.

The script runs for real on a made-up book, against the fake OpenRouter of tests/fakeor (no network, no key, no cost). AUTO=1, page readings and the
language step are asked for in every one of these calls, so a step that could send would.

    python -m pytest tests/test_saved_reply_only.py -q
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costread, costs, damage, origin, savedreply  # noqa: E402
from test_ai_retry import book, fake_env, run  # noqa: E402
from test_band_whole_lines import report  # noqa: E402
from test_unreadable_costs import AMOUNTS, all_of, never_nothing, script  # noqa: E402

STOP_FILES = ('workorder.ai.json', 'review_items.json', 'review_stop.json')
SOURCES = [source.file for source in costread.SOURCES]


@pytest.fixture(scope='module')
def paid_run(tmp_path_factory):
    """(the book, its run folder): every AI step answered and paid for, then a later step failed, so there is no review stop."""
    top = tmp_path_factory.mktemp('paid')
    src = book(top, n=16)
    done, R, calls = run(top, src, AUTO='1', PAGE_READS='off', REVIEW='1')
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    assert [call['kind'] for call in calls] == ['workorder', 'language']
    for name in STOP_FILES:
        (R / name).unlink()
    return src, R


@pytest.fixture
def stopped(paid_run, tmp_path):
    """(the book, a copy of its run folder in a batch): each test's own."""
    src, R = paid_run
    mine = tmp_path / 'batches' / 'bx' / 'one'
    shutil.copytree(R, mine)
    return src, mine


def go(tmp_path, src, R, **env):
    """(the finished script, its AI requests, every other request it made)."""
    base = fake_env(tmp_path, gets=str(tmp_path / 'gets.txt'))
    for name in ('FROM', 'REPLY', 'LANG_REPLY', 'LANG_TAGS', 'ESTIMATE', 'OUT', 'PAGE_READS'):
        base.pop(name, None)
    done = subprocess.run(
        ['bash', 'run_api.sh', src, 'book', 'r1'],
        cwd=HERE,
        env={**base, 'RUN_DIR': str(R), 'AUTO': '1', 'PAGE_READS': '1', 'LANG_TAGS': 'on', **env},
        capture_output=True,
        text=True,
        timeout=900,
    )
    calls, gets = tmp_path / 'calls.jsonl', tmp_path / 'gets.txt'
    return done, calls.read_text() if calls.exists() else '', gets.read_text() if gets.exists() else ''


def free(tmp_path, src, R, **env):
    return go(tmp_path, src, R, SAVED_REPLY_ONLY='1', **{'REVIEW': '1', **env})


def damaged(R, name, text):
    path = R / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def with_amount(R, name, value):
    """The file as the run left it, with one of its amounts wrong."""
    path = R / name
    data = json.loads(path.read_text()) if path.exists() else {}
    if name == 'run.json':
        data['usage'] = {**data['usage'], 'cost_usd': value}
    elif name == 'attempts.json':
        data = [{'cost_usd': 0.25}, {'cost_usd': value}]
    else:
        data['cost_usd'] = value
    if name.endswith('ai_check.json'):
        data['schema'] = 'handedit-check/1'
    return json.dumps(data)


def copies(R, name):
    return [R / x for x in os.listdir(R) if x.startswith(os.path.basename(name) + costs.UNREADABLE)]


def still_refused(tmp_path, src, R):
    """Nothing that sends, or writes an estimate, may start for the PDF or its batch."""
    never_nothing(str(R), 'after the free rerun')
    before = all_of(R)
    for env in ({}, {'ESTIMATE': '1'}, {'AI_RETRY': '1'}, {'DECIDE': 'none'}):
        done, calls, _ = go(tmp_path, src, R, **env)
        assert done.returncode != 0 and calls == '' and all_of(R) == before, env
    books = tmp_path / 'books.txt'
    books.write_text(f'one {src}\nnew {src}\n')  # the second PDF has nothing yet, so the batch would send it
    batch = script('batch_api.sh', 'bx', str(books), RUNS_DIR=str(tmp_path))
    why = damage.batch_costs(str(R.parent), terminal=True).text
    assert batch.returncode != 0 and why in batch.stdout + batch.stderr
    assert all_of(R) == before and not (R.parent / 'new').exists()


# ------------------------------------------------------------------ the script
@pytest.mark.parametrize('name', [name for name in SOURCES if name != 'run.json'])
def test_a_damaged_file_of_costs_is_kept_and_the_run_reaches_its_review(stopped, tmp_path, name):
    src, R = stopped
    damaged(R, name, '{"cost_usd": 0.2')
    done, calls, gets = free(tmp_path, src, R)
    said = done.stdout + done.stderr
    assert done.returncode == 0 and 'Traceback' not in said, said[-3000:]
    assert calls == '' and 'no AI request is sent, and nothing is charged' in said
    assert all(line.split()[1:] == ['none', 'http://127.0.0.1:9'] for line in gets.splitlines()), gets
    assert (R / 'workorder.ai.json').exists() and not (R / 'run.prev.json').exists()
    (copy,) = copies(R, name)
    assert copy.read_text() == '{"cost_usd": 0.2' and copy.name in said
    still_refused(tmp_path, src, R)


@pytest.mark.parametrize('name', SOURCES)
@pytest.mark.parametrize('value', ['1', False, -1], ids=str)
def test_a_wrong_amount_is_kept_too_and_what_else_the_file_says_is_used(stopped, tmp_path, name, value):
    src, R = stopped
    whole = json.loads((R / 'language_run.json').read_text())
    text = with_amount(R, name, value)
    damaged(R, name, text)
    done, calls, _ = free(tmp_path, src, R)
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    (copy,) = copies(R, name)
    assert copy.read_text() == text
    never_nothing(str(R), name)
    wo, rec = (json.loads((R / x).read_text()) for x in ('workorder.ai.json', 'language_run.json'))
    assert wo['language_parts']['parts'] == whole['language_parts']['parts'] and rec['decisions'] == whole['decisions']
    assert (
        json.loads((R / 'run.json').read_text())['own_reply'] is True
    )  # paid for here, whatever the damaged amount was


def test_every_file_at_once(stopped, tmp_path):
    src, R = stopped
    for name in SOURCES:
        damaged(R, name, with_amount(R, name, 'x') if name == 'run.json' else '[' * 100)
    done, calls, _ = free(tmp_path, src, R)
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    assert all(len(copies(R, name)) == 1 for name in SOURCES)
    still_refused(tmp_path, src, R)


def test_a_whole_pdf_of_a_damaged_batch_can_be_finished_too(stopped, tmp_path):
    src, R = stopped
    damaged(R.parent / 'two', 'run.json', '{')
    before = all_of(R.parent / 'two')
    done, calls, _ = free(tmp_path, src, R)
    assert done.returncode == 0 and calls == '' and (R / 'workorder.ai.json').exists()
    assert not costs.unreadable(str(R)) and costs.batch_unreadable(str(R.parent))
    assert all_of(R.parent / 'two') == before


def changed(R, name, **more):
    data = json.loads((R / name).read_text())
    (R / name).write_text(json.dumps({**data, **more}))


def reply(R, text='{"document": {"lang": "en"}}', finish='stop', **more):
    choice = {'message': {'content': text}, 'finish_reason': finish}
    (R / 'response.json').write_text(json.dumps({'model': 'anthropic/x', 'choices': [choice], **more}))


NOT_ENOUGH = {
    'no reply': lambda R: (R / 'response.json').unlink(),
    'an empty file': lambda R: (R / 'response.json').write_text(''),
    'a file that was cut': lambda R: (R / 'response.json').write_text('{"choices": [{"mess'),
    'not a reply': lambda R: (R / 'response.json').write_text('[1]'),
    'no choices': lambda R: (R / 'response.json').write_text('{"choices": []}'),
    'an empty answer': lambda R: reply(R, '  '),
    'an answer that was cut off': lambda R: reply(R, finish='length'),
    'an answer without its end': lambda R: reply(R, finish=None),
    'an error': lambda R: reply(R, error={'code': 500}),
    'no work order': lambda R: reply(R, 'I am sorry.'),
    'half a work order': lambda R: reply(R, '{"document": {"lang": '),
    'figure requests in flight': lambda R: changed(R, 'run.json', figure_passes={'state': 'calling'}),
    'figure requests never sent': lambda R: changed(R, 'run.json', estimate={'passes': [{'pass': '1'}, {'pass': '2'}]}),
    'an unknown state': lambda R: changed(R, 'run.json', figure_passes={'state': 'x'}),
    'merged, without its work order': lambda R: (
        changed(R, 'run.json', figure_passes={'state': 'merged'}),
        (R / 'workorder.json').write_text('{'),
    ),
    "another run's reply": lambda R: changed(R, 'run.json', response_from='elsewhere/response.json'),
    'a failed request': lambda R: changed(R, 'run.json', error={'code': 429}),
    'an estimate only': lambda R: changed(R, 'run.json', usage=None),
    'run details of another kind': lambda R: changed(R, 'run.json', usage=[1]),
    'run details that were cut': lambda R: (R / 'run.json').write_text('{'),
    'a review that waits': lambda R: (R / 'workorder.ai.json').write_text('{}'),
    'a finished run': lambda R: (R / 'record.json').write_text('{}'),
}


@pytest.mark.parametrize('what', NOT_ENOUGH)
def test_a_reply_that_is_not_enough_sends_nothing_and_changes_nothing(stopped, tmp_path, what):
    src, R = stopped
    damaged(R, 'attempts.json', '{')
    NOT_ENOUGH[what](R)
    before = all_of(R)
    assert not savedreply.ready(str(R))
    done, calls, gets = free(tmp_path, src, R)
    said = done.stdout + done.stderr
    assert done.returncode != 0 and calls == gets == '' and all_of(R) == before, said
    assert 'Traceback' not in said, said


def test_the_same_folder_sends_a_request_without_the_setting(stopped, tmp_path):
    """The control for the tests above: with half a reply and whole costs, an ordinary rerun does send."""
    src, R = stopped
    reply(R, '{"document": {"lang": ', finish='length')
    changed(R, 'run.json', finish_reason='length')
    (R / 'workorder.json').unlink()
    before = all_of(R)
    done, calls, _ = free(tmp_path, src, R)
    assert done.returncode != 0 and calls == '' and all_of(R) == before
    done, calls, _ = go(tmp_path, src, R)
    assert '"workorder"' in calls, done.stdout + done.stderr


@pytest.mark.parametrize('text', ['{"error": "I could not do it"}', '{"document": 3}'])
@pytest.mark.parametrize('order', [True, False], ids=['with a work order', 'without one'])
def test_a_reply_that_the_work_order_step_refuses_ends_the_run(stopped, tmp_path, text, order):
    """It is only found out by decide.py, after the check: the run ends there, with its details as they were, and no request follows."""
    src, R = stopped
    damaged(R, 'attempts.json', '{')
    reply(R, text)
    if not order:
        (R / 'workorder.json').unlink()
    details, asked = (R / 'run.json').read_bytes(), (R / 'workorder.json').exists()
    done, calls, _ = free(tmp_path, src, R)
    if done.returncode == 0:  # an answer that the step can use after all
        assert calls == '' and (R / 'workorder.ai.json').exists()
        return
    assert calls == '' and (R / 'run.json').read_bytes() == details and (R / 'workorder.json').exists() == asked
    assert 'Nothing was sent' in done.stdout and not (R / 'attempts.json').exists()
    never_nothing(str(R), 'after a refusal')


@pytest.mark.parametrize('order', [True, False], ids=['calling, with a work order', 'calling, without one'])
def test_pages_never_read_are_left_for_a_person(stopped, tmp_path, order):
    """The audit lists a page to read whole and no reading is saved: with AUTO=1 an ordinary rerun would send it."""
    src, R = stopped
    damaged(R, 'attempts.json', '{')
    if not order:
        (R / 'workorder.json').unlink()
    listed = R / '_audit' / 'page_reads.json'
    listed.write_text(json.dumps({'pages': [{'page': 1, 'image': 'x.png'}]}))
    (R / 'language_run.json').unlink()
    done, calls, _ = free(tmp_path, src, R)
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]


@pytest.mark.parametrize(
    'more',
    [
        {'REPLY': 'x.json'},
        {'AI_RETRY': '1'},
        {'ESTIMATE': '1'},
        {'DECIDE': 'none'},
        {'PAGES_REPLY': 'x'},
        {'LANG_REPLY': 'x'},
    ],
    ids=lambda more: next(iter(more)),
)
def test_it_goes_with_no_other_way_of_starting(stopped, tmp_path, more):
    src, R = stopped
    damaged(R, 'attempts.json', '{')
    before = all_of(R)
    done, calls, gets = free(tmp_path, src, R, **more)
    assert done.returncode != 0 and calls == gets == '' and all_of(R) == before
    assert next(iter(more)) in done.stdout


def test_a_new_folder_and_a_batch_are_refused(paid_run, tmp_path):
    src, _ = paid_run
    done, calls, gets = free(tmp_path, src, tmp_path / 'none')
    assert done.returncode != 0 and calls == gets == '' and not (tmp_path / 'none').exists()
    batch = script('batch_api.sh', 'bx', src, RUNS_DIR=str(tmp_path / 'runs'), SAVED_REPLY_ONLY='1')
    assert batch.returncode != 0 and 'run that book alone' in batch.stdout and not (tmp_path / 'runs').exists()


# ------------------------------------------------------------------ keeping the damaged files
def test_nothing_changes_when_a_file_cant_be_kept(stopped, tmp_path):
    if os.geteuid() == 0:
        pytest.skip('root may write everywhere')
    src, R = stopped
    damaged(R, 'attempts.json', '{')
    before = all_of(R)
    R.chmod(0o555)
    try:
        done, calls, gets = free(tmp_path, src, R)
    finally:
        R.chmod(0o755)
    assert done.returncode != 0 and calls == gets == '' and all_of(R) == before
    assert "can't be kept under another name" in done.stderr and 'Traceback' not in done.stderr


@pytest.mark.parametrize(
    'step,fails_at', [('copy2', 1), ('copy2', 4), ('replace', 1), ('replace', 2), ('remove', 1), ('remove', 3)]
)
def test_a_failure_on_the_way_puts_everything_back(tmp_path, monkeypatch, step, fails_at):
    """The disk fills up, or a file can't be moved, at the first, second or third file: also with half a copy written."""
    R = tmp_path / 'one'
    for name in SOURCES:
        text = '{"cost_usd": "1", "usage": {"cost_usd": "1"}}' if name in ('run.json', 'language_run.json') else '{'
        damaged(R, name, text)
    (R / 'page_reads_run.json').write_text('{"cost_usd": -1}')
    before = all_of(R)
    owner = shutil if step == 'copy2' else os
    real, n = getattr(owner, step), [0]

    def failing(*args, **kw):
        n[0] += 1
        if n[0] == fails_at:
            if step == 'copy2':
                with open(args[1], 'w', encoding='utf-8') as file:
                    file.write('{"half')
            raise OSError(28, 'No space left on device')
        return real(*args, **kw)

    monkeypatch.setattr(owner, step, failing)
    with pytest.raises(OSError):
        costread.keep_all(str(R))
    monkeypatch.undo()
    assert n[0] >= fails_at and all_of(R) == before


def test_a_file_is_kept_once_however_often_it_is_tried(tmp_path):
    R = str(tmp_path / 'one')
    damaged(tmp_path / 'one', 'run.json', '{"usage": {"cost_usd": "1"}}')
    damaged(tmp_path / 'one', '_intake/ai_lang_suggestion.json', '{')
    assert len(costread.keep_all(R)) == 2 and costread.keep_all(R) == []
    assert not os.path.exists(os.path.join(R, '_intake', 'ai_lang_suggestion.json'))
    os.remove(os.path.join(R, 'run.json'))
    never_nothing(R, 'only the kept files are left')
    costread.for_step(R, saved=True)
    with pytest.raises(SystemExit, match='The saved cost record of this PDF is damaged: '):
        costread.for_step(R)
    damaged(tmp_path / 'one', 'attempts.json', '{')  # damaged since, and not kept
    with pytest.raises(SystemExit, match='The saved cost record of this PDF is damaged: '):
        costread.for_step(R, saved=True)


def test_a_kept_file_is_never_outweighed_by_whole_ones_or_a_record(tmp_path):
    R = str(tmp_path / 'bb' / 'one')
    for name in SOURCES:
        damaged(tmp_path / 'bb' / 'one', os.path.basename(name) + costs.UNREADABLE + '20261230-101010-1', '{')
        damaged(tmp_path / 'bb' / 'one', 'run.json', '{"usage": {"cost_usd": 0.5}}')
        never_nothing(R, name)
        record = {
            'run': {'usage': {'cost_usd': 0.5}},
            'earlier_attempts': [],
            'page_reads': {'cost_usd': 0},
            'language_run': {'cost_usd': 0},
            'ocr_lang_ai': {'cost_usd': 0},
            'hand_edit': {'ai_check': {'schema': 'handedit-check/1', 'cost_usd': 0}},
        }
        damaged(tmp_path / 'bb' / 'one', 'record.json', json.dumps(record))
        never_nothing(R, f'{name}, with a record')
        shutil.rmtree(R)
    damaged(tmp_path / 'bb' / 'one', 'other.json' + costs.UNREADABLE + '1', '{')
    assert not costs.unreadable(R)  # no file of costs


# ------------------------------------------------------------------ what the reports say
def reviewed(R):
    """A person's review of the run that waits in R, as the review page leaves it."""
    done = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim', '--override', 'Kim'],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize('name', ['run.json', 'attempts.json', 'language_run.json'])
def test_the_finished_pdf_never_says_that_it_cost_nothing(stopped, tmp_path, name):
    from webapp import downloads

    src, R = stopped
    damaged(R, name, with_amount(R, name, False))
    done, calls, _ = free(tmp_path, src, R)
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    reviewed(R)
    done, calls, _ = go(tmp_path, src, R)
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    assert costs.NOT_ALL_READ in done.stdout
    rec = json.loads((R / 'record.json').read_text())
    assert rec['ai_call']['cost_not_all_read'] is True and len(copies(R, name)) == 1
    never_nothing(str(R), 'the finished PDF')
    (page_md, page_html), about = (
        ((R / x).read_text() for x in ('review.md', 'review.html')),
        downloads.about_lines(rec),
    )
    for said in (page_md, page_html.replace('&#x27;', "'").replace('&#39;', "'"), '\n'.join(about)):
        line = next(x for x in said.splitlines() if 'AI cost' in x)
        assert 'damaged record' in line and not re.search(r'AI cost:? \$0(\.0+)?(?![\d.])', line), line
        assert 'total $' not in line, line
    assert any(x.endswith('Cost per page: not known') for x in about)  # the reason stands beside the cost already
    for copy in copies(R, name):
        copy.unlink()
    never_nothing(str(R), 'its record alone')


def test_a_report_without_damage_has_no_new_field(tmp_path):
    md, rec = report(tmp_path, [], {}, run={'usage': {'cost_usd': 0.5}})
    assert 'cost_not_all_read' not in rec['ai_call'] and costs.NOT_ALL_READ not in md


@pytest.mark.parametrize('value', AMOUNTS)
def test_a_run_whose_answers_were_all_merged_is_reported_with_its_wrong_amount(tmp_path, value):
    """Its run.json is not written again: every answer is in the work order already."""
    report(tmp_path, [], {}, run={'usage': {'cost_usd': 0.5}})
    R = tmp_path / 'run'
    (R / 'record.json').unlink()
    usage = {'cost_usd': value, 'prompt_tokens': 9, 'completion_tokens': 9}
    damaged(R, 'run.json', json.dumps({'model': 'test', 'usage': usage, 'figure_passes': {'state': 'merged'}}))
    damaged(R, 'attempts.json', json.dumps([{'cost_usd': value}]))
    damaged(R, 'workorder.json', '{"document": {"lang": "en"}}')
    assert savedreply.ready(str(R))
    for args in (['-m', 'lib.costread', 'keep', R], ['report.py', R, tmp_path / 'audit']):
        done = subprocess.run([sys.executable, *args], cwd=HERE, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    md, rec = (R / 'review.md').read_text(), json.loads((R / 'record.json').read_text())
    assert rec['ai_call']['cost_not_all_read'] is True
    assert f'AI cost {costs.COST_NOT_KNOWN}' in md and 'AI request did not finish' not in md


def test_the_words_for_a_cost_that_is_only_a_part():
    part = {'cost_usd': 0.5, 'cost_per_page_usd': None, 'model': 'x', 'cost_not_all_read': True}
    assert origin.words(part)[0] == f'$0.500, {costs.NOT_ALL_READ}'
    for none in (None, 0):
        assert origin.words({**part, 'cost_usd': none})[0] == costs.COST_NOT_KNOWN
    assert origin.words({**part, 'cost_not_all_read': False})[0] == '$0.500'
