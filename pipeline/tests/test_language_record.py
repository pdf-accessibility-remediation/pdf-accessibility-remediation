"""A damaged record of the language step (language_run.json, lib/langrecord.py): the review opens and says what is missing, the word forms that weren't
sent still need a person's acceptance, and the report says it too."""

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

import pytest
from lib import langrecord
from ports import serving
from review import core, server
from test_ai_retry import HERE, held_back_run, run
from test_failures import case
from test_webapp import settings, setup  # noqa: F401

CUT = '{"model": "x", "contexts": {"a'
DAMAGED = {
    'cut off': lambda lr: CUT,
    'empty': lambda lr: '{}',
    'a list': lambda lr: '[]',
    'contexts': lambda lr: json.dumps({**lr, 'contexts': ['x']}),
    'texts': lambda lr: json.dumps({**lr, 'contexts': {'a': 3}}),
    'count': lambda lr: json.dumps({**lr, 'held_back_count': 'x'}),
    'lists': lambda lr: json.dumps(
        {**lr, 'dropped': 'x', 'older_answers': [1], 'no_reading': 'x', 'excluded': 3, 'estimate': 'x'}
    ),
    'rows': lambda lr: json.dumps(
        {**lr, 'dropped': [1], 'no_reading': {'count': 1, 'forms': [2]}, 'ocr_misreads': 'x'}
    ),
}


@pytest.fixture(scope='module')
def waiting(tmp_path_factory):
    """A run that waits for its review, with word forms that weren't sent."""
    top = tmp_path_factory.mktemp('waiting')
    src, _, R, _ = held_back_run(top)
    return top, src, R


def opened(R) -> dict:
    """The data of the review page, as the server sends it."""
    t = serving(lambda port: server.serve(str(R), '2026-12-30', port, open_browser=False))
    page = urllib.request.urlopen(f'http://127.0.0.1:{t.port}/', timeout=30).read().decode()
    data = json.loads(re.search(r'const DATA = (\{.*?\});\n', page, re.S)[1])
    for group in data['languages'].get('groups') or []:
        urllib.request.urlopen(f'http://127.0.0.1:{t.port}/languages.json?group={group["group"]}', timeout=30).close()
    return data['languages']


def test_a_whole_record_says_nothing(waiting):
    _, _, R = waiting
    languages = opened(R)
    assert not langrecord.lost(R) and languages['record_lost'] is None and languages['held_back']['forms']


@pytest.mark.parametrize('how', DAMAGED)
def test_the_review_opens_and_still_asks_about_the_forms_that_were_not_sent(waiting, tmp_path, how):
    _, _, whole = waiting
    R = shutil.copytree(whole, tmp_path / 'run')
    lr = json.loads((R / 'language_run.json').read_text())
    (R / 'language_run.json').write_text(DAMAGED[how](lr))
    languages = opened(R)
    assert languages['record_lost'].startswith(
        "A part of the saved record of the AI's language suggestions is damaged."
    )
    held = languages['held_back']
    assert (held['count'], held['sha']) == (lr['held_back_count'], lr['held_back_sha']) and held['sentence']
    assert core.language_refused(str(R)) == {} or how not in ('cut off', 'empty', 'a list', 'lists', 'rows')
    core.language_filter_info(str(R)), core.language_older(str(R)), core.no_reading_info(str(R))


def test_a_damaged_amount_alone_is_no_lost_record(waiting, tmp_path):
    R = shutil.copytree(waiting[2], tmp_path / 'run')
    lr = json.loads((R / 'language_run.json').read_text())
    (R / 'language_run.json').write_text(json.dumps({**lr, 'cost_usd': 'x'}))
    assert not langrecord.lost(R)
    from lib import costread

    assert costread.keep_all(str(R)) and not langrecord.lost(R)
    (R / 'language_run.json').unlink()  # as after the report: the copy of the damaged one stays
    assert not langrecord.lost(R)


def test_the_finished_pdf_needs_the_acceptance_and_the_report_says_what_is_missing(waiting):
    top, src, R = waiting
    count = json.loads((R / 'language_run.json').read_text())['held_back_count']
    (R / 'language_run.json').write_text(CUT)
    said = subprocess.run(
        [sys.executable, 'review_workorder.py', str(R), '--reviewer', 'Kim'], cwd=HERE, capture_output=True, text=True
    )
    assert said.returncode == 0, said.stdout + said.stderr
    r, R, calls = run(top, src, PAGE_READS='off')
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    rec = json.loads((R / 'record.json').read_text())
    assert rec['language_status']['held_back']['count'] == count and rec['language_status']['record_lost'] is True
    line = next(x for x in rec['glance']['ship'] if x['what'] == 'Language tags')
    assert line['ok'] is False and 'not sent' in line['text']
    assert langrecord.LOST in (R / 'review.md').read_text()
    assert 'Saved record damaged:' in (R / 'review.html').read_text()


def test_nothing_opens_when_it_cannot_be_told_whether_forms_were_left_out(setup, tmp_path):  # noqa: F811
    R = tmp_path / 'run'
    R.mkdir()
    (R / 'language_run.json').write_text(CUT)
    for estimate in (None, '{', '[]', '{"held_back": "x"}'):
        if estimate is not None:
            (R / langrecord.ESTIMATE).write_text(estimate)
        with pytest.raises(SystemExit) as e:
            langrecord.refuse(str(R))
        card = case(setup, settings(setup), kind='review', log=f'{e.value}\n')
        assert card['headline'] == "The review page can't be opened" and 'start a new run of this PDF' in card['todo']
    (R / langrecord.ESTIMATE).write_text('{"held_back": 0}')
    langrecord.refuse(str(R))
    assert langrecord.held_back(langrecord.record(str(R))) is None
    os.remove(R / 'language_run.json')
    langrecord.refuse(str(R))
