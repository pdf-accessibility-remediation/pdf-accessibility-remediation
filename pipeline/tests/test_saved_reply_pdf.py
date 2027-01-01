"""test_saved_reply_pdf.py: a run folder's saved AI answers are used again only for the PDF they were made for (lib/savedreply.py).

run_api.sh runs for real on made-up books, against the fake OpenRouter of tests/fakeor (no network, no key, no cost). Every way of using the answers of
a folder again is tried with its own PDF, with the same file at another path, and with another PDF: the last one is refused before anything is written.
Answers that were all merged (figure_passes) are finished too, with the language tags the run had saved.

    python -m pytest tests/test_saved_reply_pdf.py -q
"""

import hashlib
import json
import os
import shlex
import shutil
import sys
from pathlib import Path

import pikepdf
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import aistatus, savedreply  # noqa: E402
from test_ai_retry import book, run  # noqa: E402
from test_saved_reply_only import changed, damaged, go, paid_run, reviewed, stopped  # noqa: E402,F401  (fixtures)
from test_unreadable_costs import all_of  # noqa: E402

DEVELOPERS = "If the problem persists, report the issue to the app's developers."
TESSERACT = """#!/bin/bash
# all that intake asks it about a book whose pages have text
case "$*" in
  --version) echo 'tesseract 5.5.3' ;;
  --list-langs) printf 'List of available languages (2):\\neng\\nosd\\n' ;;
  *) echo "no stand-in for: tesseract $*" >&2; exit 1 ;;
esac
"""
JAVA = """#!/bin/bash
# the auto-tagger: its output is the same book with its tags
if [[ $1 == -version ]]; then echo 'openjdk version "21.0.1"' >&2; exit; fi
while [[ $# -gt 0 && $1 != -jar ]]; do shift; done
[[ $4 == --output-dir ]] || {{ echo "no stand-in for: java $*" >&2; exit 1; }}
mkdir -p "$5" && cp {tagged} "$5/$(basename "$3" .pdf)_tagged.pdf"
"""


def sha(path):
    with open(path, 'rb') as file:
        return hashlib.sha256(file.read()).hexdigest()


def untagged(folder, words=16):
    """A made-up book without tags, so intake makes the file that the AI's answers are for."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'untagged.pdf'
    with pikepdf.open(book(folder, n=words)) as pdf:
        for key in ('/StructTreeRoot', '/MarkInfo'):
            if key in pdf.Root:
                del pdf.Root[key]
        pdf.save(path)
    return str(path)


def tools(src):
    """The PATH with stand-ins for Tesseract and for the auto-tagger's Java, so intake prepares the untagged book `src` on a computer without them."""
    folder = Path(src).parent / 'tools'
    folder.mkdir(exist_ok=True)
    tagged = shlex.quote(str(Path(src).with_name('book.pdf')))  # untagged() took the tags out of this one
    for name, text in {'tesseract': TESSERACT, 'java': JAVA.format(tagged=tagged)}.items():
        (folder / name).write_text(text)
        (folder / name).chmod(0o755)
    return {'PATH': os.pathsep.join([str(folder), os.path.dirname(sys.executable), os.environ.get('PATH', '')])}


@pytest.fixture(scope='module')
def tagged_run(tmp_path_factory):
    """(the untagged book, its run folder at the review stop): the AI's answers are for _intake/intake.pdf, not for the book's own file."""
    top = tmp_path_factory.mktemp('tagged')
    src = untagged(top)
    done, R, _ = run(top, src, AUTO='1', PAGE_READS='off', REVIEW='1', INTAKE=None, **tools(src))
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    assert json.loads((R / 'run.json').read_text())['source']['sha256'] == sha(R / '_intake' / 'intake.pdf') != sha(src)
    return src, R


@pytest.fixture(scope='module')
def held_run(tmp_path_factory):
    """(the book, its run folder at the review stop): a language request failed, so the AI can be asked again."""
    top = tmp_path_factory.mktemp('held')
    src = book(top)
    done, R, _ = run(top, src, fail=(1, 2), AUTO='1', PAGE_READS='off', REVIEW='1')
    assert done.returncode == 0 and aistatus.status(str(R))['held'], done.stdout[-3000:] + done.stderr[-2000:]
    return src, R


def after_a_failed_step(R):
    """As a run is left when a step after the AI's answers failed: there is no review stop."""
    for name in ('workorder.ai.json', 'review_items.json', 'review_stop.json'):
        (R / name).unlink(missing_ok=True)


def only_the_reply(R):
    after_a_failed_step(R)
    (R / 'workorder.json').unlink()


def merged(R):
    after_a_failed_step(R)
    changed(R, 'run.json', figure_passes={'state': 'merged'})


def calling(R):
    after_a_failed_step(R)
    changed(R, 'run.json', figure_passes={'state': 'calling'})


def waiting_then_reviewed(R):
    if not (R / 'workorder.ai.json').exists():
        shutil.copyfile(R / 'workorder.json', R / 'workorder.ai.json')
    (R / 'review.json').write_text(json.dumps({'reviewer': 'Kim'}))


FREE = {'SAVED_REPLY_ONLY': '1'}
WAYS = {
    'the work order and the reply': (after_a_failed_step, {}),
    'the reply alone': (only_the_reply, {}),
    'every answer merged': (merged, {}),
    'answers that arrived before a stop': (calling, {}),
    'REPLY= of the same folder': (after_a_failed_step, {'REPLY': 'response.json'}),
    'REPLY= without its run details': (
        lambda R: (only_the_reply(R), (R / 'run.json').unlink()),
        {'REPLY': 'response.json'},
    ),
    'an estimate': (after_a_failed_step, {'ESTIMATE': '1'}),
    'free, the reply': (after_a_failed_step, FREE),
    'free, a damaged file': (lambda R: (after_a_failed_step(R), damaged(R, 'attempts.json', '{')), FREE),
    'free, merged': (merged, FREE),
    'a finished review': (waiting_then_reviewed, {'REVIEW': ''}),
}


def with_env(R, env):
    return {'REVIEW': '1', **env, **({'REPLY': str(R / env['REPLY'])} if 'REPLY' in env else {})}


def refused_and_unchanged(tmp_path, src, R, **env):
    before = all_of(R)
    done, calls, gets = go(tmp_path, src, R, **env)
    said = done.stdout + done.stderr
    assert done.returncode != 0 and calls == gets == '' and all_of(R) == before, said[-3000:]
    assert 'Traceback' not in said and DEVELOPERS in said and 'Nothing was sent or changed' in said, said[-3000:]
    return said


@pytest.mark.parametrize('way', WAYS)
def test_another_pdf_never_gets_the_answers(stopped, tmp_path, way):  # noqa: F811
    _, R = stopped
    prepare, env = WAYS[way]
    prepare(R)
    said = refused_and_unchanged(tmp_path, book(tmp_path, n=35), R, **with_env(R, env))
    assert 'different file' in said


@pytest.mark.parametrize('way', WAYS)
def test_another_pdf_never_gets_the_answers_of_a_prepared_one(tagged_run, tmp_path, way):
    src, paid = tagged_run
    R = tmp_path / 'one'
    shutil.copytree(paid, R)
    prepare, env = WAYS[way]
    prepare(R)
    said = refused_and_unchanged(tmp_path, untagged(tmp_path / 'other', 35), R, INTAKE='', **with_env(R, env))
    assert "is not the original this run's intake was made from" in said


@pytest.mark.parametrize('damage', [False, True], ids=['whole', 'damaged costs'])
def test_the_ai_is_not_asked_again_about_another_pdf(held_run, tmp_path, damage):
    _, paid = held_run
    R = tmp_path / 'one'
    shutil.copytree(paid, R)
    if damage:
        changed(R, 'review_stop.json', env={'LANGUAGE_MODEL': 'x/y'})  # keep-models would write this file again
    refused_and_unchanged(tmp_path, book(tmp_path, n=35), R, AI_RETRY='1')


def finishes(done, R, calls):
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    assert 'unbound variable' not in done.stderr
    return json.loads((R / 'record.json').read_text())


@pytest.mark.parametrize(
    'way', [way for way in WAYS if way not in ('answers that arrived before a stop', 'an estimate')]
)
def test_the_same_pdf_at_another_path_still_finishes(stopped, tmp_path, way):  # noqa: F811
    src, R = stopped
    prepare, env = WAYS[way]
    prepare(R)
    if way == 'a finished review':
        for name in ('review.json', 'workorder.ai.json'):
            (R / name).unlink()
        assert go(tmp_path, src, R, REVIEW='1')[0].returncode == 0
        reviewed(R)
    moved = tmp_path / 'elsewhere' / 'renamed.pdf'
    moved.parent.mkdir()
    shutil.copyfile(src, moved)
    done, calls, _ = go(tmp_path, str(moved), R, **{**with_env(R, env), 'REVIEW': ''})
    assert finishes(done, R, calls)['document']['sha256'] == sha(src)


@pytest.mark.parametrize('free', [False, True], ids=['normal', 'free'])
@pytest.mark.parametrize('language', [True, False], ids=['with language tags', 'without them'])
def test_answers_that_were_all_merged_are_finished(stopped, tmp_path, free, language):  # noqa: F811
    src, R = stopped
    merged(R)
    parts = json.loads((R / 'language_run.json').read_text())['language_parts']['parts']
    if not language:
        (R / 'language_run.json').unlink()
    done, calls, _ = go(tmp_path, src, R, **(FREE if free else {}))
    rec = finishes(done, R, calls)
    assert 'every AI request of the previous attempt finished' in done.stdout
    if language:
        assert parts and rec['workorder']['language_parts']['parts'] == parts
        assert "this run's own decisions (no cost)" in done.stdout


# ------------------------------------------------------------------ the copy that intake prepared
@pytest.mark.parametrize(
    'way', ['the work order and the reply', 'the reply alone', 'every answer merged', 'free, the reply']
)
def test_the_prepared_copy_is_not_made_again_under_the_answers(tagged_run, tmp_path, way):
    """Another OCR setting made another copy, and the answers for the first one were used for it."""
    src, paid = tagged_run
    R = tmp_path / 'one'
    shutil.copytree(paid, R)
    prepare, env = WAYS[way]
    prepare(R)
    copy = sha(R / '_intake' / 'intake.pdf')
    done, calls, _ = go(tmp_path, src, R, INTAKE='', OCR_LANG='eng', **{**env, 'REVIEW': ''})
    rec = finishes(done, R, calls)
    assert 'intake: reusing the earlier intake' in done.stdout
    assert sha(R / '_intake' / 'intake.pdf') == copy == rec['workorder']['source']['sha256']
    assert rec['document']['sha256'] == sha(src)


def test_other_pages_to_read_again_stop_the_retry_and_it_says_what_works(tagged_run, tmp_path):
    src, paid = tagged_run
    R = tmp_path / 'one'
    shutil.copytree(paid, R)
    after_a_failed_step(R)
    names = ('run.json', 'response.json', 'workorder.json', '_intake/intake.pdf', '_intake/intake.json')
    before = {name: (R / name).read_bytes() for name in names}
    done, calls, _ = go(tmp_path, src, R, INTAKE='', REOCR_PAGES='1')
    assert done.returncode != 0 and calls == '', done.stdout[-3000:]
    assert 'To use other OCR settings, start a new run of this PDF' in done.stdout
    assert {name: (R / name).read_bytes() for name in names} == before


@pytest.mark.parametrize('way', [way for way in WAYS if way != 'answers that arrived before a stop'])
def test_the_answers_for_the_prepared_copy_are_not_used_for_the_original(tagged_run, tmp_path, way):
    src, paid = tagged_run
    R = tmp_path / 'one'
    shutil.copytree(paid, R)
    prepare, env = WAYS[way]
    prepare(R)
    if 'without its run details' in way:  # the audit is all that is left to say it
        assert json.loads((R / '_audit' / 'digest.json').read_text())['source']['sha256'] != sha(src)
    before = all_of(R)
    done, calls, gets = go(tmp_path, src, R, INTAKE='off', **with_env(R, env))
    said = done.stdout + done.stderr
    assert done.returncode != 0 and calls == gets == '' and 'different file' in said, said[-3000:]
    assert all_of(R) == before


def test_a_prepared_copy_that_was_lost_is_not_replaced_under_the_answers(tagged_run, tmp_path):
    """Intake makes a new one. When it isn't the same file, nothing is audited or applied."""
    src, paid = tagged_run
    R = tmp_path / 'one'
    shutil.copytree(paid, R)
    after_a_failed_step(R)
    changed(R, 'run.json', source={'file': 'intake.pdf', 'sha256': '9' * 64})
    changed(R, 'workorder.json', source={'file': 'intake.pdf', 'sha256': '9' * 64})
    (R / '_intake' / 'intake.pdf').unlink()
    before = {path: text for path, text in all_of(R).items() if '_intake' not in path}
    done, calls, _ = go(tmp_path, src, R, INTAKE='', **tools(src))
    assert (R / '_intake' / 'intake.pdf').exists()
    assert done.returncode != 0 and calls == '' and 'different file' in done.stdout, done.stdout[-3000:]
    assert {path: text for path, text in all_of(R).items() if '_intake' not in path} == before


def test_a_folder_that_names_no_pdf_is_said_and_never_finished_free(stopped, tmp_path):  # noqa: F811
    """Only a folder made by hand is like this: each run has recorded its PDF since the first version."""
    src, R = stopped
    for name in ('run.json', 'workorder.json'):
        changed(R, name, source=None)
    digest = json.loads((R / '_audit' / 'digest.json').read_text())
    shutil.rmtree(R / '_audit')
    said = refused_and_unchanged(tmp_path, src, R, **FREE)
    assert "doesn't say which PDF" in said and digest['source']['sha256'] == sha(src)
    done, calls, _ = go(tmp_path, src, R)
    finishes(done, R, calls)
    assert "note: this run doesn't say which PDF its AI answers were made for" in done.stderr


# ------------------------------------------------------------------ which PDF the answers were made for
def folder(tmp_path, source=None, original=None, files=None):
    R = tmp_path / 'R'
    R.mkdir()
    put = {
        'run.json': {'usage': {'cost_usd': 1}, **({'source': {'sha256': source}} if source else {})},
        'response.json': {},
    }
    if original:
        put['_intake/intake.json'] = {'original': {'sha256': original}}
    for name, data in {**put, 'workorder.json': {}, **(files or {})}.items():
        damaged(R, name, json.dumps(data))
    return R


def test_the_answers_name_their_pdf(tmp_path):
    one, two = tmp_path / 'one.pdf', tmp_path / 'two.pdf'
    one.write_bytes(b'one')
    two.write_bytes(b'two')
    copy = '9' * 64
    cases = {
        'its own file': (dict(source=sha(one)), True, False),
        'a prepared copy': (dict(source=copy, original=sha(one)), True, False),
        'the work order names another one': (
            dict(source=sha(one), files={'workorder.json': {'source': {'sha256': copy}}}),
            False,
            False,
        ),
        'only the audit names it': (dict(files={'_audit/digest.json': {'source': {'sha256': sha(one)}}}), True, False),
        'a file brought back from an edit': (
            dict(
                source=copy,
                files={
                    '_handedit/hand_edit.json': {'edited': {'sha256': sha(one)}, 'input': {'sha256': copy}},
                },
            ),
            True,
            False,
        ),
        'details of another kind': (
            dict(source=sha(one), files={'workorder.json': [1], '_intake/intake.json': []}),
            True,
            False,
        ),
    }
    for what, (made, first, second) in cases.items():
        R = folder(tmp_path, **made)
        assert (savedreply.other_pdf(str(R), str(one)) is None) is first, what
        assert (savedreply.other_pdf(str(R), str(two)) is None) is second, what
        shutil.rmtree(R)


def test_a_folder_without_answers_to_use_takes_any_pdf(tmp_path):
    """An estimate, or a reply that was cut off: the next start asks the AI anew, so a corrected PDF can take the place of the first one."""
    pdf = tmp_path / 'one.pdf'
    pdf.write_bytes(b'one')
    assert savedreply.other_pdf(str(tmp_path / 'none'), str(pdf)) is None
    R = folder(tmp_path, source='9' * 64)
    (R / 'workorder.json').unlink()
    for run_details in (
        {'estimate': {'max_tokens': 5}, 'source': {'sha256': '9' * 64}},
        {'usage': {'cost_usd': 1}, 'finish_reason': 'length', 'source': {'sha256': '9' * 64}},
    ):
        damaged(R, 'run.json', json.dumps(run_details))
        assert savedreply.other_pdf(str(R), str(pdf)) is None
