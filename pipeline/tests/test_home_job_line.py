"""Round 18 of #176 (Patrick): "Active Work" on the home page reads an estimate job that runs as "Getting the estimate:
Auditing the PDF", not "Get the estimate: Running: Auditing the PDF", for every estimate job. The step's number is not
shown: the total changes as a job goes on. Since 2026-12-26 no running job's line has "Running:" between action and step."""

import os, sys, json, subprocess
import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_dates  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lines(tmp_path, jobs):
    s = open(os.path.join(PIPE, 'webapp', 'home.js'), encoding='utf-8').read()
    a = s.index('function words(j) {')
    b = s.index('function href(j) {')
    code = (
        s[a:b]
        + '\nconst jobs = '
        + json.dumps(jobs)
        + ';\n(typeof print === "function" ? print : console.log)(JSON.stringify(jobs.map(jobLine)));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


STEP = {'words': 'auditing the PDF', 'n': 2, 'total': 6}


def test_estimate_jobs_read_getting(tmp_path):
    got = lines(
        tmp_path,
        [
            {'kind': 'estimate', 'status': 'running', 'action': 'Get the estimate', 'step': STEP},
            {'kind': 'estimate', 'status': 'running', 'action': 'Get the estimate (Hawaiian)', 'step': STEP},
            {'kind': 'batch-estimate', 'status': 'running', 'action': 'Get the estimate', 'step': STEP},
            {'kind': 'ai-retry-estimate', 'status': 'running', 'action': 'Get a new estimate', 'step': STEP},
            {'kind': 'ai-estimate', 'status': 'running', 'action': 'Get an estimate for the AI draft'},
            {'kind': 'estimate', 'status': 'queued', 'action': 'Get the estimate', 'position': 2},
        ],
    )
    assert got == [
        'Getting the estimate: Auditing the PDF',
        'Getting the estimate (Hawaiian): Auditing the PDF',
        'Getting the estimate: Auditing the PDF',
        'Getting a new estimate: Auditing the PDF',
        'Getting an estimate for the AI draft',
        'Get the estimate: Queued (#2)',
    ]  # waiting: the action as asked for


def test_the_other_jobs_read_action_then_step(tmp_path):
    """Patrick, 2026-12-26: "Start remediation: the AI request: Running: Preparing the review page" had three colons."""
    step = lambda w: {'words': w, 'n': 1, 'total': 3}
    spend, review = (
        {'kind': 'spend', 'action': 'AI Remediation'},
        {'kind': 'review', 'action': 'Review again from Session 1'},
    )
    cases = [
        (
            dict(spend, status='running', step=step('preparing the review page')),
            'Remediation: Preparing the review page',
        ),
        (
            dict(spend, status='running', step=step('sending language tags to the AI')),
            'Remediation: Sending language tags to the AI',
        ),
        (dict(spend, status='running'), 'Remediation: Running'),
        (dict(spend, status='queued', position=2), 'Remediation: Queued (#2)'),
        (
            {'kind': 'apply', 'action': 'Apply Session 1', 'status': 'running', 'step': step('checking the result')},
            'Applying reviewed decisions: Checking the result',
        ),
        (
            {'kind': 'apply', 'action': 'Apply Session 1', 'status': 'running', 'step': step('applying the decisions')},
            'Applying reviewed decisions',
        ),
        ({'kind': 'apply', 'action': 'Apply Session 1', 'status': 'running'}, 'Applying reviewed decisions'),
        (
            dict(review, status='running', past_finish=True, url='u', step=step('writing the report')),
            'Applying reviewed decisions: Writing the report',
        ),
        (dict(review, status='running', url='u'), 'Review again from Session 1: Session open'),
        (dict(review, status='running'), 'Review again from Session 1: Opening the review page'),
        (
            {'kind': 'ocr', 'action': 'Review OCR text', 'status': 'running', 'url': 'u'},
            'Review OCR text: Session open',
        ),
    ]
    got = lines(tmp_path, [c for c, _ in cases])
    assert got == [w for _, w in cases] and all(x.count(':') <= 1 for x in got)
