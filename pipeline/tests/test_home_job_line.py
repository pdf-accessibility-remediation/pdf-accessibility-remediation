"""Round 18 of #176 (Patrick): "Running or Open" on the home page reads an estimate job that runs as "Getting the estimate:
Auditing the PDF", not "Get the estimate: Running: Auditing the PDF", for every estimate job. The step's number is not
shown: the total changes as a job goes on."""
import os, sys, json, subprocess
import pytest
sys.path.insert(0, os.path.dirname(__file__))
import test_dates  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def lines(tmp_path, jobs):
    s = open(os.path.join(PIPE, 'webapp', 'home.js'), encoding='utf-8').read()
    a = s.index('function words(j) {'); b = s.index('function href(j) {')
    code = s[a:b] + '\nconst jobs = ' + json.dumps(jobs) + ';\n(typeof print === "function" ? print : console.log)(JSON.stringify(jobs.map(jobLine)));'
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None: pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)

STEP = {'words': 'auditing the PDF', 'n': 2, 'total': 6}

def test_estimate_jobs_read_getting(tmp_path):
    got = lines(tmp_path, [
        {'kind': 'estimate', 'status': 'running', 'action': 'Get the estimate', 'step': STEP},
        {'kind': 'estimate', 'status': 'running', 'action': 'Get the estimate (Hawaiian)', 'step': STEP},
        {'kind': 'batch-estimate', 'status': 'running', 'action': 'Get the estimate', 'step': STEP},
        {'kind': 'ai-retry-estimate', 'status': 'running', 'action': 'Get a new estimate', 'step': STEP},
        {'kind': 'ai-estimate', 'status': 'running', 'action': 'Get an estimate for the AI draft'},
        {'kind': 'estimate', 'status': 'queued', 'action': 'Get the estimate', 'position': 2},
        {'kind': 'spend', 'status': 'running', 'action': 'Start remediation: the AI request', 'step': STEP},
    ])
    assert got == ['Getting the estimate: Auditing the PDF',
                   'Getting the estimate (Hawaiian): Auditing the PDF',
                   'Getting the estimate: Auditing the PDF',
                   'Getting a new estimate: Auditing the PDF',
                   'Getting an estimate for the AI draft',
                   'Get the estimate: Waiting to Start (2 in line)',             # waiting: the action as asked for
                   'Start remediation: the AI request: Running: Auditing the PDF']   # other jobs as before
