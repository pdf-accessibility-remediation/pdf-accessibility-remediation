"""test_free_replay.py: tools/free_replay.sh, the way to run from saved answers that can't cost anything (227-deferrals-audit).

    python -m pytest tests/test_free_replay.py -q

The script is copied into a made-up pipeline/ whose run_api.sh and batch_api.sh only say what they were given. Nothing is sent, no key is read.
"""

import ast, os, shutil, subprocess, sys
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
SAYS = 'echo "$(basename "$0") $*"\nenv\nexit 7\n'
PROXIES = ('HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy', 'http_proxy')


@pytest.fixture
def pipe(tmp_path):
    P = tmp_path / 'my pipeline'
    (P / 'tools').mkdir(parents=True)
    shutil.copy(os.path.join(HERE, 'tools', 'free_replay.sh'), P / 'tools')
    for f in ('run_api.sh', 'batch_api.sh', 'decide.py', 'other.sh'):
        (P / f).write_text(SAYS)
    (tmp_path / '.env').write_text('OPENROUTER_API_KEY=a-key-in-a-file\n')
    return P


def go(P, *args, **env):
    """(exit code, the first line, what the script saw, its message), started from another folder with a key in the environment."""
    e = {
        'PATH': os.environ['PATH'],
        'HOME': str(P),
        'OPENROUTER_API_KEY': 'a-real-key',
        'NO_PROXY': '*',
        'all_proxy': 'http://elsewhere:1',
        **env,
    }
    r = subprocess.run(
        ['bash', str(P / 'tools' / 'free_replay.sh'), *args],
        cwd=P.parent,
        env=e,
        capture_output=True,
        text=True,
        timeout=60,
    )
    out = r.stdout.splitlines()
    return r.returncode, out[0] if out else '', dict(l.split('=', 1) for l in out[1:] if '=' in l), r.stderr


@pytest.mark.parametrize(
    'args, why',
    [
        ((), 'name run_api.sh or batch_api.sh'),
        (('REPLY=a.txt',), 'name run_api.sh or batch_api.sh'),
        (('run_api.sh', 'b.pdf'), 'needs REPLY='),
        (('batch_api.sh', 'new', 'dir'), 'needs FROM='),  # a paid run
        (('FROM=r1', 'run_api.sh', 'b.pdf'), 'needs REPLY='),
        (('REPLY=a.txt', 'batch_api.sh', 'new', 'dir'), 'needs FROM='),  # a setting the script doesn't read
        (('REPLY=', 'run_api.sh', 'b.pdf'), 'needs REPLY='),
        (('DECIDE=all', 'run_api.sh', 'b.pdf'), 'needs REPLY='),
        (('REPLY=a.txt', 'decide.py'), 'name run_api.sh'),
        (('REPLY=a.txt', 'other.sh'), 'name run_api.sh'),
        (('REPLY=a.txt', '../run_api.sh'), 'name run_api.sh'),
        (('REPLY=a.txt', 'OPENROUTER_API_KEY=x', 'run_api.sh'), "OPENROUTER_API_KEY can't be given"),
        (('REPLY=a.txt', 'HTTPS_PROXY=', 'run_api.sh'), "HTTPS_PROXY can't be given"),
        (('REPLY=a.txt', 'AUTO=', 'run_api.sh'), "AUTO can't be given"),
        (('BASH_ENV=x.sh', 'REPLY=a.txt', 'run_api.sh'), "BASH_ENV can't be given"),
        (('PATH=/x', 'REPLY=a.txt', 'run_api.sh'), "PATH can't be given"),
    ],
)
def test_what_it_refuses_to_start(pipe, args, why):
    code, first, seen, err = go(pipe, *args)
    assert (code, first, seen) == (64, '', {}) and why in err and 'Nothing was run.' in err


@pytest.mark.parametrize(
    'args, says, given',
    [
        (
            ('REPLY=my reply.txt', 'RUN_DIR=/tmp/x y', 'run_api.sh', 'my book.pdf', 'book', 'r2'),
            'run_api.sh my book.pdf book r2',
            {'REPLY': 'my reply.txt', 'RUN_DIR': '/tmp/x y'},
        ),
        (('DECIDE=none', 'run_api.sh', 'b.pdf'), 'run_api.sh b.pdf', {'DECIDE': 'none'}),
        (('DECIDE=none', 'batch_api.sh', 'n', 'd'), 'batch_api.sh n d', {'DECIDE': 'none'}),
        (
            ('FROM=v17-tagged', 'JOBS=6', 'batch_api.sh', 'after', 'dir'),
            'batch_api.sh after dir',
            {'FROM': 'v17-tagged', 'JOBS': '6'},
        ),
    ],
)
def test_a_run_from_saved_answers_has_no_key_and_no_way_out(pipe, args, says, given):
    code, first, seen, err = go(pipe, *args)
    assert (code, first, err) == (7, says, '') and given.items() <= seen.items()  # the exit code is the run's own
    assert (seen['OPENROUTER_API_KEY'], seen['AUTO']) == ('none', '1') and {seen[k] for k in PROXIES} == {
        'http://127.0.0.1:9'
    }
    assert not {'NO_PROXY', 'no_proxy', 'ALL_PROXY', 'all_proxy'} & set(seen)


def test_the_saved_answer_may_stand_in_the_environment(pipe):
    assert (
        go(pipe, 'run_api.sh', 'b.pdf', REPLY='a.txt')[0] == 7 and go(pipe, 'batch_api.sh', 'n', 'd', FROM='r1')[0] == 7
    )


def test_python_asks_nobody_with_these_settings(pipe):
    """What decide.py and the other steps use to send a request: it goes to a port of this computer where nothing answers."""
    seen = go(pipe, 'DECIDE=none', 'run_api.sh')[2]
    code = 'import urllib.request\ntry: urllib.request.urlopen("https://example.invalid/", timeout=5); print("sent")\nexcept OSError as e: print(type(e.reason).__name__)'
    r = subprocess.run(
        [sys.executable, '-c', code],
        env={k: seen[k] for k in (*PROXIES, 'PATH')},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.stdout.strip() == 'ConnectionRefusedError', r.stdout + r.stderr


@pytest.mark.parametrize(
    'step', ['decide.py', 'name_languages.py', 'read_pages.py', 'handedit_check.py', 'suggest_ocr_lang.py']
)
def test_a_step_that_can_send_keeps_the_key_it_is_given(tmp_path, monkeypatch, step):
    """Each reads the .env file by its own load_env(), only for what the environment doesn't have: "none" stays."""
    with open(os.path.join(HERE, step), encoding='utf-8') as f:
        own = next(x for x in ast.parse(f.read()).body if isinstance(x, ast.FunctionDef) and x.name == 'load_env')
    (tmp_path / '.env').write_text(
        'OPENROUTER_API_KEY=a-key-in-a-file\nHTTPS_PROXY=http://elsewhere:1\nMADE_UP_SETTING=read\n'
    )
    names = {'os': os, 'HERE': str(tmp_path)}
    monkeypatch.setenv('OPENROUTER_API_KEY', 'none')
    monkeypatch.setenv('HTTPS_PROXY', 'http://127.0.0.1:9')
    monkeypatch.setenv('MADE_UP_SETTING', '')
    exec(compile(ast.Module([own], []), step, 'exec'), names)
    names['load_env']()
    assert [os.environ[k] for k in ('OPENROUTER_API_KEY', 'HTTPS_PROXY', 'MADE_UP_SETTING')] == [
        'none',
        'http://127.0.0.1:9',
        'read',
    ]
