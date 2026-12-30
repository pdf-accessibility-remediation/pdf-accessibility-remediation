"""The settings "Apply" starts a waiting run with (lib/applysource.py), above all for a run that stopped before review_stop.json existed. Made-up files.

python -m pytest tests/test_applysource.py -q
"""

import hashlib
import json
import os
import re
import subprocess
import sys

import pytest

from lib import applysource, replay
from test_webapp import settings, setup  # noqa: F401  (a fixture)
from webapp import runs

ORIGINAL = b'%PDF-1.4 the original'


@pytest.fixture
def waiting(setup):  # noqa: F811
    """(settings, run folder, original PDF) of a run without _intake/ and review_stop.json: audited as it was, then reviewed."""
    source = setup / 'samples' / 'book.pdf'
    source.write_bytes(ORIGINAL)
    run = setup / 'runs' / 'book' / 'early'
    (run / '_audit').mkdir(parents=True)
    digest = {'source': {'file': 'book.pdf', 'sha256': hashlib.sha256(ORIGINAL).hexdigest()}}
    (run / '_audit' / 'digest.json').write_text(json.dumps(digest))
    (run / 'workorder.ai.json').write_text('{}')
    (run / 'review.json').write_text(json.dumps({'reviewer': 'Kim'}))
    return settings(setup), run, source


def given(run, source, own=None):
    return applysource.settings(str(run), str(source), own and str(own))


def test_an_early_run_is_applied_to_the_file_that_was_audited(waiting):
    s, run, source = waiting
    assert given(run, source) == {'INTAKE': 'off'}
    job = runs.start_first_apply(s, 'book/early', str(run))
    assert job['argv'] == ['bash', 'run_api.sh', str(source), 'book', 'early']
    assert job['env_set'] == {'RUN_DIR': str(run), 'INTAKE': 'off'}


def test_the_runs_own_copy_has_to_be_the_same_file_too(waiting):
    _s, run, source = waiting
    own = run / 'source' / 'book.pdf'
    own.parent.mkdir()
    own.write_bytes(ORIGINAL)
    assert given(run, source, own) == {'INTAKE': 'off'}
    own.write_bytes(b'%PDF-1.4 another')
    with pytest.raises(ValueError) as refused:
        given(run, source, own)
    assert str(refused.value) == applysource.OTHER_PDF


def test_another_or_a_missing_original_is_refused(waiting):
    _s, run, source = waiting
    source.write_bytes(b'%PDF-1.4 another')
    for path in (source, run / 'gone.pdf'):
        with pytest.raises(ValueError) as refused:
            given(run, path)
        assert str(refused.value) == applysource.OTHER_PDF


@pytest.mark.parametrize('digest', [None, '', '[]', '{}', '{"source": []}', '{"source": {"sha256": 5}}', '{"source"'])
def test_a_run_whose_audit_names_no_file_is_refused(waiting, digest):
    _s, run, source = waiting
    path = run / '_audit' / 'digest.json'
    path.unlink() if digest is None else path.write_text(digest)
    with pytest.raises(ValueError) as refused:
        given(run, source)
    assert str(refused.value) == applysource.NOT_KNOWN


def test_a_run_with_a_prepared_pdf_keeps_its_way(waiting):
    _s, run, source = waiting
    (run / '_intake').mkdir()
    assert given(run, source) == {}


def test_the_settings_of_the_stop_are_used_when_they_are_there(waiting):
    _s, run, source = waiting
    stop = run / 'review_stop.json'
    kept = {'OCR_LANG': 'eng', 'INTAKE_REUSE': '1', 'INTAKE': 'off', 'OUT': 'x.pdf'}
    stop.write_text(json.dumps({'src': str(source), 'env': {**kept, 'MODEL': 'x', 'AUTO': '1'}}))
    assert given(run, source) == kept
    for no_settings in (  # it stopped with none: INTAKE is not guessed
        {},
        {'src': str(source)},
        {'env': {}},
        {'env': {'OCR_LANG': ''}},
    ):
        stop.write_text(json.dumps(no_settings))
        assert given(run, source) == {}


@pytest.mark.parametrize('stop', [{'name': 'book'}, {'env': {}}, {'env': {'OCR_LANG': 'eng', 'MODEL': 'x'}}])
def test_a_record_that_is_whole_starts_the_run(waiting, stop):
    s, run, source = waiting
    (run / 'review_stop.json').write_text(json.dumps({'src': str(source), **stop}))
    kept = {'OCR_LANG': 'eng'} if stop.get('env') else {}
    assert runs.start_first_apply(s, 'book/early', str(run))['env_set'] == {'RUN_DIR': str(run), **kept}


DAMAGED_ENV = [
    [],
    ['INTAKE'],
    False,
    True,
    0,
    None,
    '',
    'x',
    {'K': 123},
    {1: 'v'},
    {'': 'v'},
    {'INTAKE': None},
    {'INTAKE': False},
    {'OCR_LANG': ['eng']},
    {'OUT': {'x': 'y'}},
    {'OUT': 'a\0b.pdf'},
    {'OUT': '\ud800.pdf'},
    {'INTAKE': 'off', 'MODEL': 5},
    {'OUT': 'a.pdf\nMAX_USD=999'},
    {'OUT': 'a.pdf\n'},
    {'OUT': 'a.pdf\rMAX_USD=999'},
    {'OCR_LANG': 'eng\r\nMODEL=x'},
    {'NOTE': 'one\ntwo'},
    {'OUT\n': 'a.pdf'},
    {'OUT\nMAX_USD': '999'},
]


@pytest.mark.parametrize('env', DAMAGED_ENV, ids=repr)
def test_settings_that_are_there_but_damaged_are_refused(env):
    with pytest.raises(ValueError) as refused:
        applysource.checked({'src': 'a.pdf', 'env': env})
    assert str(refused.value) == applysource.DAMAGED


def test_a_file_name_with_any_character_is_no_damage(waiting):
    _s, run, source = waiting
    name = 'Kūlana\u00a0‘ōlelo\u202f漢字 \udcff.pdf'  # the last one: a byte that is no UTF-8, as Python reads it
    (run / 'review_stop.json').write_text(json.dumps({'src': name, 'env': {'OUT': name}}))
    assert given(run, source) == {'OUT': name}


@pytest.mark.parametrize(
    'damaged',
    ['', '{"env"', '[]', '[1]', '"x"', 'null', '5', '{"src": 5}', '{"src": null}', '{"name": ["book"]}']
    + [json.dumps({'env': env}) for env in DAMAGED_ENV],
)
def test_a_damaged_record_of_the_stop_is_refused_and_starts_nothing(waiting, damaged):
    s, run, source = waiting
    (run / 'review_stop.json').write_text(damaged)
    with pytest.raises(ValueError) as refused:
        given(run, source)
    assert str(refused.value) == applysource.DAMAGED
    with pytest.raises(ValueError):
        runs.start_first_apply(s, 'book/early', str(run))
    assert not runs.jobs.all_jobs(s['jobs'])


# ------------------------------------------------------------------ the same settings in run_api.sh, one to a line
PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TWO_LINES = 'a.pdf\nMAX_USD=999'


def run_api(folder, **env):
    """run_api.sh on a run in this folder, with no model, no veraPDF and no way out of the computer."""
    nowhere = 'http://127.0.0.1:9'
    given_env = {k: v for k, v in os.environ.items() if k not in (*applysource.KEPT, 'MAX_USD', 'MODEL', 'REPLY')}
    given_env |= {'VERAPDF': 'off', 'RUN_DIR': str(folder / 'run'), 'OPENROUTER_API_KEY': 'test-not-a-key'}
    given_env |= dict.fromkeys(('HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy', 'http_proxy'), nowhere)
    given_env['PATH'] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', '')
    source = folder / 'book.pdf'
    source.write_bytes(ORIGINAL)
    command = ['bash', 'run_api.sh', str(source), 'book', 'r1']
    return subprocess.run(command, cwd=PIPE, env=given_env | env, capture_output=True, text=True, timeout=120)


def test_a_retry_with_a_setting_of_two_lines_is_refused(tmp_path):
    run = tmp_path / 'run'
    run.mkdir()
    (run / 'workorder.ai.json').write_text('{}')
    unfinished = {'model': 'x', 'requests': [{'n': 1, 'ids': ['a'], 'error': {'code': '500'}}]}
    (run / 'language_run.json').write_text(json.dumps(unfinished))
    stop = run / 'review_stop.json'
    stop.write_text(json.dumps({'src': 'book.pdf', 'env': {'OUT': TWO_LINES}}))
    before = {p.name: p.read_bytes() for p in run.iterdir()}
    r = run_api(tmp_path, AI_RETRY='1', AUTO='1')
    assert (r.returncode, r.stdout.strip()) == (1, applysource.RETRY_DAMAGED), r.stderr
    assert {p.name: p.read_bytes() for p in run.iterdir()} == before


@pytest.mark.parametrize('name', ['OUT', 'OCR_LANG', 'INTAKE', 'MODEL', 'DICT_LANG'])
@pytest.mark.parametrize('end', ['\n', '\r'])
def test_a_run_never_starts_with_a_setting_it_could_not_go_on_with(tmp_path, name, end):
    """The review stop would keep it, and then neither "Apply" nor "Ask the AI again" would take it."""
    r = run_api(tmp_path, **{name: f'x{end}MAX_USD=999'})
    assert (r.returncode, r.stdout) == (1, f'{name} must be one line of text\n')
    assert not (tmp_path / 'run').exists()


def receive(folder, env=None, reader='python3', **own):
    """The part of run_api.sh that takes over a run's settings, by itself: (exit code, what it says, the settings after it).
    reader: another command in the place of python3, for lines that lib/applysource.py would never give."""
    with open(os.path.join(PIPE, 'run_api.sh'), encoding='utf-8') as f:
        part = re.search(r'^  kept_settings=.*?^  done <<< "\$kept_settings"$', f.read(), re.S | re.M).group(0)
    if env is not None:
        (folder / 'review_stop.json').write_text(json.dumps({'env': env}))
    names = ('OUT', 'USER_OUT', 'OCR_LANG', 'MODEL', 'MAX_USD', 'BOOK_MAX_USD', 'DICT_LANG')
    script = f"""set -euo pipefail
R=$1; USER_OUT=${{OUT:-}}; OUT=${{OUT:-book_remediated.pdf}}
{part.replace('$(python3 ', f'$({reader} ')}
for v in {' '.join(names)}; do printf '%s\\0' "after $v=${{!v:-}}"; done"""
    clean = {k: v for k, v in os.environ.items() if k not in names}
    clean['PATH'] = os.path.dirname(sys.executable) + os.pathsep + clean.get('PATH', '')
    r = subprocess.run(
        ['bash', '-c', script, 'bash', str(folder)], cwd=PIPE, env=clean | own, capture_output=True, timeout=60
    )
    said, *_ = r.stdout.split(b'after ', 1)
    after = dict(x.split('=', 1) for x in re.findall(r'after ([^\0]*)\0', os.fsdecode(r.stdout)))
    return r.returncode, os.fsdecode(said), {k: v for k, v in after.items() if v}


@pytest.mark.parametrize('second', ['MAX_USD=999', 'BOOK_MAX_USD=999', 'MODEL=other/model', 'more'])
@pytest.mark.parametrize('end', ['\n', '\r', '\r\n'])
def test_a_second_line_never_becomes_a_setting(tmp_path, second, end):
    """Also not one that is on the list of the kept ones."""
    code, said, after = receive(tmp_path, {'OUT': f'a.pdf{end}{second}'})
    assert (code, said.strip(), after) == (1, applysource.RETRY_DAMAGED, {})


@pytest.mark.parametrize('line', ['MAX_USD=999', 'BOOK_MAX_USD=999', 'PATH=/nowhere', 'more'])
def test_a_line_that_names_no_kept_setting_is_refused(tmp_path, line):
    reader = tmp_path / 'reader'
    reader.write_text(f'#!/bin/sh\nprintf "OUT=a.pdf\\n{line}\\n"\n')
    reader.chmod(0o755)
    code, said, after = receive(tmp_path, reader=f'"{reader}"')
    assert code == 1 and 'refusing to ask the AI again' in said and not after


def test_whole_settings_arrive_as_they_are(tmp_path):
    name = 'Kūlana a=b "c" $HOME `d` = \udcff='
    kept = {'OUT': name, 'OCR_LANG': 'jpn+eng', 'MODEL': 'a/b=c', 'BOOK_MAX_USD': '60', 'OTHER': 'x'}
    code, said, after = receive(tmp_path, kept)
    assert code == 0 and f"OUT={name} (from this run's review stop)" in said
    assert after == {'OUT': name + '.pdf', 'USER_OUT': name, 'OCR_LANG': 'jpn+eng', 'MODEL': 'a/b=c'}
    code, _said, after = receive(tmp_path, kept, OUT='mine.pdf', MODEL='my/model')  # the caller's own go first
    assert code == 0 and (after['OUT'], after['MODEL'], after['OCR_LANG']) == ('mine.pdf', 'my/model', 'jpn+eng')


@pytest.mark.parametrize('env', [None, {}, {'OUT': ''}])
def test_a_run_that_kept_no_settings_goes_on(tmp_path, env):
    assert receive(tmp_path, env) == (0, '', {'OUT': 'book_remediated.pdf'})


# ------------------------------------------------------------------ the settings of a saved reply in run_api.sh, one to a line
REPLAY_NAMES = ('PAGES_REPLY', 'LANG_REPLY', 'PAGE_READS', 'LANG_TAGS', *replay.OPTIONS)
REFUSED = 'refusing the saved reply: its settings hold a line that is none of them'


def replay_part():
    """The part of run_api.sh that takes over a saved reply's settings."""
    with open(os.path.join(PIPE, 'run_api.sh'), encoding='utf-8') as f:
        return re.search(r'^  replay_settings=.*?^  done <<< "\$replay_settings"$', f.read(), re.S | re.M).group(0)


def receive_replay(folder, given, own=None, code=0):
    """That part by itself, with a reader that gives these bytes: (exit code, what it says, the settings after it)."""
    (folder / 'lines').write_bytes(given)
    reader = folder / 'reader'
    reader.write_text(f'#!/bin/sh\ncat "{folder}/lines"\nexit {code}\n')
    reader.chmod(0o755)
    names = (*REPLAY_NAMES, 'MAX_USD', 'BOOK_MAX_USD', 'MODEL')
    part = replay_part().replace('$(python3 -m lib.replay ', f'$("{reader}" ')
    script = f"""set -euo pipefail
REPLY=x; SRC=x; R=x
{part}
for v in {' '.join(names)}; do [[ -z ${{!v+set}} ]] || printf '%s\\0' "after $v=${{!v}}"; done"""
    clean = {k: v for k, v in os.environ.items() if k not in names} | (own or {})
    r = subprocess.run(['bash', '-c', script], cwd=PIPE, env=clean, capture_output=True, timeout=60)
    after = dict(x.split('=', 1) for x in re.findall(r'after ([^\0]*)\0', os.fsdecode(r.stdout)))
    return r.returncode, os.fsdecode(r.stdout).split('after ')[0].strip(), after


@pytest.mark.parametrize(
    'line',
    [
        b'MAX_USD=999',
        b'BOOK_MAX_USD=999',
        b'MODEL=other/model',
        b'PATH=/nowhere',
        b'=x',
        b'more',
        b'LANG_TAGS',
        b'LANG_TAGS =on',
        b'DICT_LANG=haw\r',
        b'DICT_LANG=haw\rMAX_USD=999',
    ],
)
def test_a_line_that_is_no_setting_of_a_saved_reply_is_refused(tmp_path, line):
    assert receive_replay(tmp_path, b'LANG_TAGS=on\n' + line + b'\nLANG_GROW=on\n') == (1, REFUSED, {})


def test_a_saved_replys_settings_replace_the_callers_and_arrive_as_they_are(tmp_path):
    name = '/a b/Kūlana "c" $HOME `d` = x='
    given = f'LANG_REPLY={name}\nDICT_LANG=\nPAGE_READS=off\n'.encode()
    own = {'DICT_LANG': 'haw', 'PAGE_READS': 'all', 'MAX_USD': '3'}
    assert receive_replay(tmp_path, given, own) == (0, '', {'LANG_REPLY': name, 'PAGE_READS': 'off', 'MAX_USD': '3'})
    assert receive_replay(tmp_path, b'', own) == (0, '', own)  # a reply saved without any
    assert receive_replay(tmp_path, b'LANG_TAGS=on\n', own, code=1) == (1, '', {})  # lib/replay.py refused the reply


def test_run_api_takes_every_setting_that_a_saved_reply_gives(tmp_path):
    """The names are written in run_api.sh too: one that lib/replay.py adds would stop every saved reply."""
    (names,) = re.findall(r'^      (PAGES_REPLY\|[A-Z_|]+)\)$', replay_part(), re.M)
    assert sorted(names.split('|')) == sorted(REPLAY_NAMES)
    given = {name: f'{name.lower()} 1' for name in REPLAY_NAMES}
    lines = ''.join(f'{k}={v}\n' for k, v in given.items()).encode()
    assert receive_replay(tmp_path, lines) == (0, '', given)


@pytest.mark.parametrize('end', ['\n', '\r', '\r\n'])
def test_a_saved_reply_with_a_setting_of_two_lines_starts_nothing(tmp_path, end):
    """Also when the second line has a name that is listed: lib/replay.py refuses the value before it gives the line."""
    reply, source = tmp_path / 'saved.txt', tmp_path / 'book.pdf'
    source.write_bytes(ORIGINAL)
    digest = hashlib.sha256(ORIGINAL).hexdigest()
    audit = tmp_path / 'audit'
    audit.mkdir()
    (audit / 'digest.json').write_text(json.dumps({'source': {'file': 'book.pdf', 'sha256': digest}}))
    record = {
        'raw_reply': '{}',
        'document': {'file': 'book.pdf', 'sha256': digest},
        'run': {'model': 'x', 'source': {'sha256': digest}},
        'workorder': {},
        'validation_dropped': [],
    }
    record['saved_steps'] = replay.seal(record, str(audit))
    record['saved_steps']['options'] = {'DICT_LANG': f'haw{end}LANG_TAGS=off'}
    replay.export(record, reply)
    r = run_api(tmp_path, REPLY=str(reply), AUTO='1')
    assert r.returncode == 1 and 'refusing settings: saved replies: invalid setting' in r.stderr, r.stdout + r.stderr
    assert not (tmp_path / 'run' / '_audit').exists() and not (tmp_path / 'run' / 'workorder.ai.json').exists()
