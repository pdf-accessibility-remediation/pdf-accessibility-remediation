"""test_setup_checks.py: the checks the app makes at its start (webapp/checks.py): made at the same time, and the same list
whichever answers first: its order, its keys, what each says when a tool is missing or gives another answer. The tools'
answers are written here; nothing is installed or run.

    python -m pytest tests/test_setup_checks.py -q
"""

import os, sys, threading, itertools
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from webapp import checks  # noqa: E402
from test_webapp import setup, settings  # noqa: E402,F401

IDS = ['python', 'verapdf', 'java', 'ocrmypdf', 'tesseract', 'tesseract_langs']
LANGS = 'List of available languages in "/x" (10):\neng\n' + ''.join(f'script/{x}\n' for x in checks.SCRIPTS)
GOOD = {
    'libs': (0, ''),
    'vera': (0, 'veraPDF 1.30.3\n'),
    'java': (0, 'openjdk version "21.0.9"\n'),
    'ocr': (0, '16.11.1\n'),
    'tess': (0, 'tesseract 5.5.1\n leptonica-1.86.0\n'),
    'langs': (0, LANGS),
}


def which(argv):
    return {'-version': 'java', '--list-langs': 'langs'}.get(argv[-1]) or (
        'vera' if 'vera.py' in argv else 'libs' if '-c' in argv else 'ocr' if argv[0] == 'ocrmypdf' else 'tess'
    )


def answers(monkeypatch, wait=None, **other):
    """Each check gets its answer from GOOD, or from `other`; the names of the checks made, in the order they were asked."""
    asked = []

    def run(argv, env, timeout=120):
        k = which(argv)
        asked.append(k)
        if wait:
            wait(k)
        a = {**GOOD, **other}[k]
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(checks, '_run', run)
    return asked


def test_every_check_is_listed_in_its_order(setup, monkeypatch):
    asked = answers(monkeypatch)
    got = checks.check(settings(setup))
    assert [x['id'] for x in got] == IDS and [x['required'] for x in got] == [True] * 3 + [False] * 3
    assert all(
        list(x) == ['id', 'name', 'required', 'ok', 'detail', 'fix'] and x['ok'] is True and x['fix'] is None
        for x in got
    )
    assert [x['detail'] for x in got] == [
        f'Python {sys.version.split()[0]}',
        'veraPDF 1.30.3',
        'openjdk version "21.0.9"',
        'OCRmyPDF 16.11.1',
        'tesseract 5.5.1',
        '10 installed',
    ]
    assert (
        sorted(asked) == sorted(GOOD) and not checks.required_missing(got) and checks.untagged_ready(got)
    )  # each asked once


def test_the_checks_are_made_at_the_same_time(setup, monkeypatch):
    """None of the five answers until all five are asked: one after the other, the first would wait for ever."""
    five = threading.Barrier(5)
    answers(monkeypatch, wait=lambda k: k == 'langs' or five.wait(20))
    assert [x['ok'] for x in checks.check(settings(setup))] == [True] * 6


@pytest.mark.parametrize('order', list(itertools.permutations(['libs', 'vera', 'java', 'ocr', 'tess']))[::17])
def test_the_list_is_the_same_whichever_answers_first(setup, monkeypatch, order):
    other = {
        'vera': (0, 'veraPDF is off\n'),
        'ocr': (None, 'No such file'),
        'libs': (1, "Traceback\nModuleNotFoundError: No module named 'pikepdf'\n"),
    }
    s = settings(setup)
    answers(monkeypatch, **other)
    want = checks.check(s)
    done = {k: threading.Event() for k in order}

    def wait(k):  # this one answers after the one before it in `order`
        if k == 'langs':
            return
        i = order.index(k)
        if i:
            assert done[order[i - 1]].wait(20)
        done[k].set()

    answers(monkeypatch, wait=wait, **other)
    assert checks.check(s) == want


def test_a_missing_tool_says_what_it_did(setup, monkeypatch):
    none = (None, "[Errno 2] No such file or directory: 'x'")
    asked = answers(
        monkeypatch,
        libs=(1, "Traceback\nModuleNotFoundError: No module named 'pikepdf'\n"),
        vera=(0, 'veraPDF is off\n'),
        java=none,
        ocr=none,
        tess=none,
    )
    got = checks.check(settings(setup))
    assert [x['id'] for x in got] == IDS and not any(x['ok'] for x in got) and all(x['fix'] for x in got)
    assert [x['detail'] for x in got] == [
        "ModuleNotFoundError: No module named 'pikepdf'",
        'veraPDF is off',
        'not found on the PATH the app gives its children',
        'not found',
        'not found',
        'none found',
    ]
    assert 'langs' not in asked  # Tesseract isn't there: not asked for its languages
    assert [x['id'] for x in checks.required_missing(got)] == IDS[:3] and not checks.untagged_ready(got)


def test_missing_language_packs_are_named(setup, monkeypatch):
    answers(monkeypatch, langs=(0, 'List of available languages (2):\nscript/Latin\nfra\n'))
    x = checks.check(settings(setup))[-1]
    assert not x['ok'] and x['detail'] == '2 installed; missing: eng, ' + ', '.join(checks.SCRIPTS[1:])
    answers(monkeypatch, langs=(1, 'error'))
    assert checks.check(settings(setup))[-1]['detail'] == 'none found'


def test_an_error_in_a_check_is_still_an_error(setup, monkeypatch):
    """Anything _run doesn't expect stops the start, as when the checks ran one after the other: never a check left out."""
    answers(monkeypatch, java=UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'x'))
    with pytest.raises(UnicodeDecodeError):
        checks.check(settings(setup))
