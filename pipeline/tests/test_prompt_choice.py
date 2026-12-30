"""#227 (130b, 129r N3/N5): the paired prompt test's harness. A run's work-order prompt can be chosen (decide.py --prompt, run_api.sh
WORKORDER_PROMPT, batch_api.sh prompts.tsv); decide.py records user_sha256, the hash of the whole first request without its system
prompt (the digest text, every figure image and OCR word sheet), which is the same for two prompts on the same input; the default
request is unchanged byte for byte; a wrong prompt file or an unknown run name stops before any estimate. Synthetic books and a
synthetic second prompt (the default's text with one line added), nothing sent (dry runs, offline)."""

import json, os, subprocess
from test_figure_requests_run import book, decide, small_audit, env, HERE  # noqa: F401  (book is a fixture)

CURRENT = os.path.join(os.path.dirname(HERE), 'prompts', 'workorder_v21.md')  # the default


def other_prompt(tmp_path):
    """A second work-order prompt for the harness: the default's text with one line added, named like a real version."""
    p = tmp_path / 'workorder_v90.md'
    with open(CURRENT, encoding='utf-8') as file:
        p.write_text(file.read() + '\nA line only this test prompt has.\n', encoding='utf-8')
    return str(p)


def dry(A, R, *args):
    R.mkdir(parents=True, exist_ok=True)
    sweep = R / 'sweep.json'
    r = decide(A, R, '--dry-run', *args, DECIDE_SWEEP=sweep)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.load(open(R / 'run.json')), json.load(open(sweep))


def test_the_same_input_gives_the_same_user_hash_whatever_the_prompt(book, tmp_path):
    A = small_audit(book, tmp_path, 12)
    r0, s0 = dry(A, tmp_path / 'default')
    r21, s21 = dry(A, tmp_path / 'v21', '--prompt', CURRENT)
    r90, s90 = dry(A, tmp_path / 'v90', '--prompt', other_prompt(tmp_path))
    assert (
        r0['prompt_file'] == 'workorder_v21.md'
        and r90['prompt_file'] == 'workorder_v90.md'
        and r0['prompt_sha256'] != r90['prompt_sha256']
    )
    assert r0['user_sha256'] == r21['user_sha256'] == r90['user_sha256'] and len(r0['user_sha256']) == 16
    assert s0 == s21 and s0 != s90  # 129r N5: the default request is v21's, byte for byte; another prompt differs


def test_a_different_input_changes_the_user_hash(book, tmp_path):
    A = small_audit(book, tmp_path, 12)
    B = small_audit(book, tmp_path / 'b', 11)
    assert dry(A, tmp_path / 'a')[0]['user_sha256'] != dry(B, tmp_path / 'bb')[0]['user_sha256']


def test_a_missing_prompt_is_named_as_asked(book, tmp_path):
    """133r L3: decide.py's "prompt not found" names the file it was given, not the default."""
    A = small_audit(book, tmp_path, 12)
    R = tmp_path / 'r'
    R.mkdir()
    gone = tmp_path / 'workorder_v99.md'
    r = decide(A, R, '--dry-run', '--prompt', str(gone), DECIDE_SWEEP=R / 'sweep.json')
    assert (
        r.returncode != 0
        and f'prompt not found: {gone}' in r.stdout + r.stderr
        and 'workorder_v21.md' not in r.stdout + r.stderr
    )


def test_run_api_refuses_a_prompt_that_is_not_a_work_order_prompt(tmp_path):
    pdf = tmp_path / 'x.pdf'
    pdf.write_bytes(b'%PDF-1.4 x')
    bad = tmp_path / 'notes.md'
    bad.write_text('x')
    for p in (str(bad), str(tmp_path / 'workorder_v99.md')):
        r = subprocess.run(
            ['bash', 'run_api.sh', str(pdf), 'x', 'l'],
            cwd=HERE,
            env=env(WORKORDER_PROMPT=p, RUNS_DIR=tmp_path / 'runs'),
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert r.returncode != 0 and 'WORKORDER_PROMPT is not a work-order prompt file' in r.stdout, r.stdout + r.stderr
        assert not (tmp_path / 'runs' / 'x' / 'l' / 'run.json').exists()


def test_batch_prompts_tsv_is_checked_before_any_estimate(tmp_path):
    runs = tmp_path / 'runs'
    B = runs / 'batches' / 'px'
    B.mkdir(parents=True)
    pdf = tmp_path / 'b.pdf'
    pdf.write_bytes(b'%PDF-1.4 x')
    lst = tmp_path / 'books.txt'
    lst.write_text(f'b-v17-1 {pdf}\nb-v18-1 {pdf}\n')
    for body, words in (
        ('b-v17-1\tworkorder_v17.md\nnobody\tworkorder_v17.md\n', "no book named 'nobody'"),
        ('b-v17-1\tworkorder_v17.md\nb-v18-1\tnotes.md\n', "not a work-order prompt file: 'notes.md'"),
        ('b-v17-1\tworkorder_v17.md\n', '1 run of this batch not listed: b-v18-1'),
    ):  # 133r L4
        (B / 'prompts.tsv').write_text(body)
        r = subprocess.run(
            ['bash', 'batch_api.sh', 'px', str(lst)],
            cwd=HERE,
            env=env(AUTO=1, RUNS_DIR=runs),
            capture_output=True,
            text=True,
            timeout=120,
        )
        out = r.stdout + r.stderr
        assert r.returncode != 0 and 'stopped: prompts.tsv' in out and words in out, out
        assert (
            not any(B.glob('*.estimate.log')) and not (B / 'b-v17-1' / 'run.json').exists()
        )  # nothing estimated, nothing sent
