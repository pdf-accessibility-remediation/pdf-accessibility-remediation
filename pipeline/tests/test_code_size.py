"""test_code_size.py: no file and no function of the pipeline grows too long to read.

    python -m pytest tests/test_code_size.py -q

Every .py file under pipeline/, apart from tests/:
- a file has at most 2,500 lines;
- a function has at most 300 lines, from its `def` to its last line, and at most 150 statements, those of the functions inside it
  included.

LONG_FILES and LONG_FUNCTIONS name the older ones that are longer. The lists can only get shorter: a name that is within the limits
now, or that is gone, fails until it is taken off. Don't add one: split the file or the function instead.
"""

import ast
import functools
import os

import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE_LINES, FUNCTION_LINES, FUNCTION_STATEMENTS = 2500, 300, 150

LONG_FILES = {
    'decide.py',
    'intake.py',
    'lib/glance.py',
    'report.py',
    'report_html.py',
    'verify.py',
    'webapp/runs.py',
}

# file: the functions in it, a function inside another one as outer.inner
LONG_FUNCTIONS = {
    'lib/auditrows.py': {'findings'},
    'lib/backmatter.py': {'plan'},
    'lib/carryover.py': {'carry'},
    'lib/glance.py': {'glance'},
    'lib/langcands.py': {'page_places'},
    'lib/mcsplit.py': {'split_run'},
    'lib/notelines.py': {'read_notes'},
    'lib/structrows.py': {'find'},
    'lib/tablereview.py': {'build', 'read'},
    'lib/workorder_check.py': {'check'},
    'name_languages.py': {'main'},
    'report_html.py': {'review_html'},
    'review/server.py': {'_serve', '_serve.H.get', '_serve.H.post'},
    'tools/dict_measure.py': {'run'},
    'tools/handedit_case.py': {'main'},
    'tools/intake_cases.py': {'build', 'main'},
    'webapp/home.py': {'page'},
    'webapp/server.py': {'make', 'make.H.get', 'make.H.post'},
}

# These were split up already, so no function in them may be listed above.
SPLIT = {'apply.py', 'intake.py', 'review/core.py'} | {
    f'review/{name}.py'
    for name in (
        'addable',
        'basics',
        'choices',
        'decisions',
        'dictrule',
        'edited',
        'gaps',
        'items',
        'langplaces',
        'langrows',
        'order',
        'problems',
    )
}


def was_split(path: str) -> bool:
    return path in SPLIT or path.startswith(('lib/apply_', 'lib/intake_'))


@functools.cache
def sources() -> dict[str, str]:
    """{path under pipeline/: its text}, without the tests and without folders that aren't the project's code (.venv)."""
    found = {}
    for at, folders, names in os.walk(PIPE):
        if at == PIPE:
            folders[:] = [d for d in folders if d not in ('tests', 'runs')]
        folders[:] = sorted(d for d in folders if d != '__pycache__' and not d.startswith('.'))
        for name in sorted(names):
            if name.endswith('.py'):
                path = os.path.join(at, name)
                with open(path, encoding='utf-8') as f:
                    found[os.path.relpath(path, PIPE).replace(os.sep, '/')] = f.read()
    return found


def functions(source: str) -> dict[str, tuple[int, int]]:
    """{name: (lines, statements)} of every function, methods and functions inside functions too. Two of one name: the longer of each."""
    sizes = {}

    def visit(node: ast.AST, inside: str) -> None:
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visit(child, inside)
                continue
            name = inside + child.name
            if not isinstance(child, ast.ClassDef):
                lines = child.end_lineno - child.lineno + 1
                statements = sum(isinstance(n, ast.stmt) for n in ast.walk(child)) - 1  # the def itself is one
                before = sizes.get(name, (0, 0))
                sizes[name] = (max(lines, before[0]), max(statements, before[1]))
            visit(child, name + '.')

    visit(ast.parse(source), '')
    return sizes


def too_long(size: tuple[int, int]) -> bool:
    return size[0] > FUNCTION_LINES or size[1] > FUNCTION_STATEMENTS


def test_a_file_stays_within_its_limit():
    lines = {path: len(text.splitlines()) for path, text in sources().items()}
    assert len(lines) > 150, 'the files of the pipeline were not found'
    long = {path: n for path, n in lines.items() if n > FILE_LINES}
    assert not long.keys() - LONG_FILES, f'over {FILE_LINES} lines, so split it: {long}'
    assert not LONG_FILES - long.keys(), f'short enough now, or gone: take it off: {LONG_FILES - long.keys()}'


@pytest.mark.parametrize('path', sorted(sources()))
def test_a_function_stays_within_its_limits(path):
    listed = LONG_FUNCTIONS.get(path, set())
    long = {name: size for name, size in functions(sources()[path]).items() if too_long(size)}
    assert not long.keys() - listed, (
        f'{path}: over {FUNCTION_LINES} lines or {FUNCTION_STATEMENTS} statements, so split it: '
        f'{ {name: long[name] for name in long.keys() - listed} } (lines, statements)'
    )
    assert not listed - long.keys(), f'{path}: short enough now, or gone: take it off the list: {listed - long.keys()}'


def test_the_lists_name_real_files_and_none_that_was_split():
    assert not LONG_FUNCTIONS.keys() - sources().keys(), 'a listed file is gone'
    assert not SPLIT - sources().keys(), 'a file that was split is gone'
    assert not [path for path in LONG_FUNCTIONS if was_split(path)]
    assert all(LONG_FUNCTIONS.values()), 'a file without a listed function'


def test_what_is_counted():
    source = 'class A:\n    def b(self):\n        def c():\n            return 1\n\n        x = c()\n        return x\n'
    assert functions(source) == {'A.b': (6, 4), 'A.b.c': (2, 1)}
    assert functions('if 1:\n    async def f():\n        pass\n') == {'f': (2, 1)}
    assert not too_long((300, 150)) and too_long((301, 1)) and too_long((1, 151))
