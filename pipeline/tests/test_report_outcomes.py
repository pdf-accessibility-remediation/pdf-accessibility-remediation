"""review.md's words for steps without a result (lib/reportoutcomes.py): CJK pages of a run that uses a saved reply, a language step held at the end of a run
without a review, the kinds of word forms left out before the AI request; and the pages to look at first when a rule hid nothing. Made-up runs only.

    python -m pytest tests/test_report_outcomes.py -q
"""

import json
import os
import re
import subprocess
import sys

import pytest

import test_ai_retry as retry
from lib import reportoutcomes, resumepass, rulemisses
from test_band_whole_lines import report

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTED = [{'page': 1, 'kind': 'cjk'}, {'page': 2, 'kind': 'cjk'}]
SAVED = {'response_from': 'saved.reply.txt'}


def ended(*ends):
    return {'pages': [{'page': n, 'kind': 'cjk', 'finish': end} for n, end in enumerate(ends, 1)]}


@pytest.mark.parametrize(
    'run, why, page_reads, words',
    [
        (SAVED, 'not_run', None, reportoutcomes.REUSED),
        (SAVED, None, None, reportoutcomes.REUSED),
        (SAVED, 'saved', {'pages': [{'page': 9, 'finish': 'stop'}]}, reportoutcomes.REUSED),  # readings of other pages
        (SAVED, 'saved', ended('not_used', 'not_used'), reportoutcomes.NO_LONGER_FITS),
        (SAVED, 'saved', ended('not_used', 'error'), reportoutcomes.NOT_READ),
        (SAVED, 'saved', ended('error'), reportoutcomes.NOT_READ),
        *[
            (SAVED, why, None, reportoutcomes.NOT_READ)
            for why in ('cap', 'book', 'credit', 'declined', 'error', 'lookup', 'started')
        ],
        *[({}, why, None, reportoutcomes.NOT_READ) for why in ('not_run', None, 'cap', 'declined', 'error')],
    ],
)
def test_the_saved_reply_is_the_reason_only_when_there_is_no_other(run, why, page_reads, words):
    outcomes = {'pages': {'why': why}} if why else {}
    assert reportoutcomes.not_read(LISTED, run, outcomes, page_reads) == words


def test_the_report_gives_the_same_reason_for_hawaiian_pages():
    listed = [{'page': 1, 'kind': 'haw'}]
    assert reportoutcomes.not_read(listed, SAVED, {}, None) == reportoutcomes.REUSED
    assert reportoutcomes.not_read(listed, {}, {}, None) == reportoutcomes.NOT_READ


STOPPED = {'attempt': 1, 'cost_usd': None, 'worst_usd': 0.4, 'stopped': True, 'note': resumepass.IN_FLIGHT}
OLDER = {'attempt': 1, 'cost_usd': None, 'worst_usd': 0.4, 'stopped': True}  # written before rows had a note
KNOWN = {'attempt': 1, 'cost_usd': 0.25, 'stopped': True, 'note': 'in flight when the run stopped'}
LOST = {
    'attempt': 1,
    'cost_usd': None,
    'worst_usd': 0.61,
    'stopped': True,
    'note': 'no reply in time; any charge is not known',
}
FROM_A_STOP = ' · plus ${} for {} AI request(s) from a run that was stopped before it finished'
NO_REPLY = (
    ' · up to $0.610 more for 1 AI request(s) that brought no usable reply (none in time, or one that broke off): '
    'any charge is not known'
)


@pytest.mark.parametrize(
    'rows, words',
    [
        ([], ''),
        ([KNOWN], FROM_A_STOP.format('0.250', 1)),
        ([STOPPED], FROM_A_STOP.format('0.000', 0) + ' (1 more was in flight: any charge is not known)'),
        ([OLDER, KNOWN], FROM_A_STOP.format('0.250', 1) + ' (1 more was in flight: any charge is not known)'),
        ([STOPPED, OLDER], FROM_A_STOP.format('0.000', 0) + ' (2 more were in flight: any charge is not known)'),
        ([LOST], NO_REPLY),  # the run did not stop: the request was sent again
        ([KNOWN, LOST], FROM_A_STOP.format('0.250', 1) + NO_REPLY),
    ],
    ids=['none', 'a known cost', 'in flight', 'an older row', 'two in flight', 'no reply', 'both'],
)
def test_a_request_without_a_reply_is_not_called_a_stopped_run(rows, words):
    assert reportoutcomes.earlier_requests(rows) == words


@pytest.mark.parametrize(
    'run, reason', [(SAVED, r'\(reused saved reply\)'), ({}, r'\(turned off, declined, refused over')]
)
def test_review_md_says_why_the_cjk_pages_were_not_read(tmp_path, run, reason):
    report(tmp_path, [], {}, run=run)
    folders = str(tmp_path / 'run'), str(tmp_path / 'audit')
    (tmp_path / 'audit' / 'page_reads.json').write_text(json.dumps({'pages': LISTED}), encoding='utf-8')
    subprocess.run(
        [sys.executable, os.path.join(HERE, 'report.py'), *folders, '--keep'], check=True, capture_output=True
    )
    text = (tmp_path / 'run' / 'review.md').read_text(encoding='utf-8')
    rows = [line for line in text.split('\n') if 'not read by the AI' in line]
    assert rows and all(re.search('they were not read by the AI ' + reason, row) for row in rows), rows


def test_a_held_language_step_is_named_when_nobody_stops_for_the_review(tmp_path):
    """AUTO=1 without REVIEW=1: more word forms are found after the estimate, so nothing is sent, and the run goes on to its report."""
    r, folder, calls = retry.run(
        tmp_path,
        retry.english_book(tmp_path),
        fake={'doc_lang': 'ja'},
        AUTO='1',
        PAGE_READS='off',
        LANGUAGE_MAX_USD='0.0001',
        APP_LANGUAGE_MAX_USD='0.0001',
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert [c['kind'] for c in calls] == ['workorder']
    assert (
        json.loads((folder / 'record.json').read_text(encoding='utf-8'))['language_status']['state'] == 'forms_changed'
    )
    text = (folder / 'review.md').read_text(encoding='utf-8')
    assert 'the language step was held: more word forms were found after the estimate' in text
    assert 'the language step was not run' not in text


def test_the_kinds_left_out_have_the_names_of_the_review_page():
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as file:
        shown = re.search(r'const EXCL_LABELS = \{(.*?)\};', file.read())[1]
    assert dict(re.findall(r"(\w+): '([^']*)'", shown)) == reportoutcomes.EXCLUDED


# ------------------------------------------------------------------ the pages to look at first
RULES = [
    {'label': 'book title', 'pages': [1, 2], 'regex': r'\d* ?The Old Harbor ?\d*', 'band': 'any'},
    {'label': 'notes', 'pages': [1, 2], 'regex': 'Notes', 'band': 'any'},
]


def miss(label, number, printed='PDF 1–2'):
    return {
        'what': f'running head "{label}" was not hidden on {printed}',
        'why': rulemisses.ONE,
        'pages': [1, 2],
        'rule': number,
    }


def test_review_md_and_the_record_name_the_likely_page_first(tmp_path):
    text, record = report(
        tmp_path,
        RULES,
        {'deferred': [miss('book title', 1), miss('notes', 2)]},
        checks={'structure_rules': {'heads': [{'page': 2, 'zone': 'top', 'text': 'The Old Harbor 14'}]}},
    )
    first, second = [d for d in record['apply']['deferred'] if 'was not hidden' in d['what']]
    assert first['what'] == (
        'running head "book title" was not hidden on PDF 2, where the line is likely still read (check this page first); '
        'the rule covers PDF 1–2, and the other page is uncertain'
    )
    assert (first['why'], first['pages'], first['rule']) == (rulemisses.ONE, [1, 2], 1)
    assert second == miss('notes', 2)  # nothing known: every page, as before
    assert f'- {first["what"]}: {rulemisses.ONE}' in text and f'- {second["what"]}: ' in text
    (row,) = [x for x in record['glance']['issues'] if 'book title' in x['text']]
    assert row['text'].startswith('Running head "book title" not found on PDF 2, where the line is likely still read')
    assert row['pages'] == [1, 2] and row['topic'] == 'Page Furniture'


def test_only_a_line_that_this_rule_names_on_its_pages_counts():
    lines = [
        {'page': 1, 'zone': 'top', 'text': 'Another line'},
        {'page': 3, 'zone': 'top', 'text': 'The Old Harbor'},  # not on the rule's pages
        {'page': 2, 'zone': 'top', 'text': 'Notes'},
    ]
    log = {'deferred': [miss('book title', 1), miss('notes', 2), miss('gone', 9)]}
    reportoutcomes.pages_to_look_first(
        log, {'structure_rules': {'heads': lines}}, {'artifacts': {'text_rules': RULES}}, lambda ps: f'PDF {list(ps)}'
    )
    assert [rulemisses.LIKELY in d for d in log['deferred']] == [False, True, False]
    for ver in ({}, {'structure_rules': None}, {'structure_rules': {}}):
        log = {'deferred': [miss('book title', 1)]}
        reportoutcomes.pages_to_look_first(log, ver, {}, str)
        assert log == {'deferred': [miss('book title', 1)]}
    reportoutcomes.pages_to_look_first({}, {}, {}, str)
