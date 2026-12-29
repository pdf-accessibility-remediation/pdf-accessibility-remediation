"""test_settings.py: lib/settings.py reads each environment variable when it is asked, and keeps nothing.

    python -m pytest tests/test_settings.py -q

Each function with the variable not set, set to nothing, set, and changed again while the program runs; the same from a mapping
given to it, with the real environment holding something else; and the lists of what apply.py reads, against review/core.py's.
"""

import os
import subprocess
import sys

import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import settings  # noqa: E402
from review import core  # noqa: E402

NAME = 'A_TEST_VARIABLE'
MISSING = object()

# (function, what the variable holds, the answer)
CASES = [
    (settings.get, MISSING, None),
    (settings.get, '', ''),
    (settings.get, ' a ', ' a '),
    (settings.text, MISSING, ''),
    (settings.text, '', ''),
    (settings.text, ' a ', ' a '),
    (settings.is_one, MISSING, False),
    (settings.is_one, '', False),
    (settings.is_one, '1', True),
    (settings.is_one, ' 1', False),
    (settings.is_one, '0', False),
    (settings.is_one, 'on', False),
    (settings.not_off, MISSING, True),
    (settings.not_off, '', True),
    (settings.not_off, 'off', False),
    (settings.not_off, 'OFF', True),
    (settings.not_off, '0', True),
    (settings.not_zero, MISSING, True),
    (settings.not_zero, '', True),
    (settings.not_zero, '0', False),
    (settings.not_zero, 'off', True),
    (settings.not_zero, '00', True),
    (settings.numbers, MISSING, []),
    (settings.numbers, '', []),
    (settings.numbers, '3', [3]),
    (settings.numbers, '7, 3 ,,7', [7, 3, 7]),
    (settings.numbers, '1,x,-2,2.5,1 2,04', [1, 4]),
]


@pytest.mark.parametrize('function, held, answer', CASES)
def test_from_the_environment(monkeypatch, function, held, answer):
    if held is MISSING:
        monkeypatch.delenv(NAME, raising=False)
    else:
        monkeypatch.setenv(NAME, held)
    assert function(NAME) == answer and type(function(NAME)) is type(answer)


@pytest.mark.parametrize('function, held, answer', CASES)
def test_from_a_mapping(monkeypatch, function, held, answer):
    """The mapping alone is read, an empty one too, while the environment holds a value of its own."""
    given = {} if held is MISSING else {NAME: held}
    monkeypatch.setenv(
        NAME, {settings.is_one: '1', settings.not_off: 'off', settings.not_zero: '0'}.get(function, '99')
    )
    assert function(NAME, environ=given) == answer


@pytest.mark.parametrize(
    'function, first, second',
    [
        (settings.get, 'a', 'b'),
        (settings.text, 'a', 'b'),
        (settings.is_one, '1', '0'),
        (settings.not_off, 'on', 'off'),
        (settings.not_zero, '1', '0'),
        (settings.numbers, '1', '2'),
    ],
)
def test_a_change_is_seen_at_once(monkeypatch, function, first, second):
    monkeypatch.setenv(NAME, first)
    before = function(NAME)
    monkeypatch.setenv(NAME, second)
    assert function(NAME) != before
    monkeypatch.setenv(NAME, first)
    assert function(NAME) == before


@pytest.mark.parametrize('function', [settings.get, settings.text])
def test_a_default_stands_in_only_for_a_variable_that_is_not_set(monkeypatch, function):
    monkeypatch.delenv(NAME, raising=False)
    assert function(NAME, 'd') == 'd' == function(NAME, 'd', {})
    monkeypatch.setenv(NAME, '')
    assert function(NAME, 'd') == '' == function(NAME, 'd', {NAME: ''})


def test_the_key(monkeypatch, capsys):
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    assert settings.api_key() == ''
    monkeypatch.setenv('OPENROUTER_API_KEY', ' not-a-real-key\n')
    assert settings.api_key() == 'not-a-real-key'
    assert settings.api_key({}) == '' and settings.api_key({'OPENROUTER_API_KEY': ' other '}) == 'other'
    monkeypatch.setenv('OPENROUTER_API_KEY', '  ')
    assert settings.api_key() == ''
    assert capsys.readouterr() == ('', '')


def test_the_lists_are_the_trial_runs():
    assert settings.DRYRUN_ENV == settings.APPLY_OUTPUT + settings.APPLY_TEST_ONLY == core.DRYRUN_ENV
    assert settings.APPLY_TEST_ONLY == core.TREE_CHECK_ENV
    assert set(settings.APPLY_OUTPUT) == set(core.DRYRUN_ENV) - set(core.TREE_CHECK_ENV)
    assert (len(settings.APPLY_OUTPUT), len(settings.APPLY_TEST_ONLY), len(set(settings.DRYRUN_ENV))) == (16, 11, 27)


def test_importing_it_reads_nothing_and_needs_nothing_of_the_pipeline():
    code = (
        'import os, sys\n'
        'class Untouched(dict):\n'
        "    def _no(self, *a, **k): raise AssertionError('the environment was read')\n"
        '    __getitem__ = __contains__ = __iter__ = get = keys = items = values = copy = _no\n'
        'os.environ = Untouched()\n'
        'import lib.settings\n'
        "print(sorted(m for m in sys.modules if m.startswith(('lib', 'review'))))"
    )
    r = subprocess.run([sys.executable, '-c', code], cwd=PIPE, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    assert r.stdout.strip() == "['lib', 'lib.settings']"
