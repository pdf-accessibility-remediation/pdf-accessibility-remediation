"""The settings "Apply" starts a waiting run with (lib/applysource.py), above all for a run that stopped before review_stop.json existed. Made-up files.

python -m pytest tests/test_applysource.py -q
"""

import hashlib
import json

import pytest

from lib import applysource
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
    for no_settings in ({}, {'env': None}, {'env': {'OCR_LANG': ''}}):  # it stopped with none: INTAKE is not guessed
        stop.write_text(json.dumps(no_settings))
        assert given(run, source) == {}


@pytest.mark.parametrize('damaged', ['', '{"env"', '[]', '{"env": "x"}'])
def test_a_damaged_record_of_the_stop_is_refused_and_starts_nothing(waiting, damaged):
    s, run, source = waiting
    (run / 'review_stop.json').write_text(damaged)
    with pytest.raises(ValueError) as refused:
        given(run, source)
    assert str(refused.value) == applysource.DAMAGED
    with pytest.raises(ValueError):
        runs.start_first_apply(s, 'book/early', str(run))
    assert not runs.jobs.all_jobs(s['jobs'])
