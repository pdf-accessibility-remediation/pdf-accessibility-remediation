"""test_code_size.py: no file and no function of the pipeline grows too long to read.

    python -m pytest tests/test_code_size.py -q

Every .py file under pipeline/, apart from tests/:
- a file has at most 2,500 lines;
- a function has at most 300 lines, from its `def` to its last line, and at most 150 statements, those of the functions inside it
  included.

LONG_FILES and LONG_FUNCTIONS name the older ones that are longer, each with its size: it can't grow past that. A name that is within
the limits now, or that is gone, fails until it is taken off. Don't add a name or raise a size: split the file or the function instead,
or move new code to a file of its own.

LOOP_FILES are the older files that ruff.toml lets off rule B023. No other file may be let off, and a file that ruff.toml no longer
names, or that is gone, fails until it is taken off here too.
"""

import ast
import functools
import graphlib
import os
import tomllib
from collections.abc import Collection
from typing import Any

import pytest

import pipesrc

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(PIPE)
FILE_LINES, FUNCTION_LINES, FUNCTION_STATEMENTS = 2500, 300, 150

# file: the most lines it may have
LONG_FILES = {
    'decide.py': 2714,
    'intake.py': 4699,
    'lib/glance.py': 3478,
    'report.py': 7351,
    'report_html.py': 2800,
    'verify.py': 2875,
    'webapp/runs.py': 2528,
}

# file: the functions in it, a function inside another one as outer.inner, each with the most (lines, statements) it may have
LONG_FUNCTIONS = {
    'lib/auditrows.py': {'findings': (450, 140)},
    'lib/backmatter.py': {'plan': (511, 290)},
    'lib/carryover.py': {'carry': (350, 204)},
    'lib/glance.py': {'glance': (1130, 467)},
    'lib/langcands.py': {'page_places': (830, 489)},
    'lib/mcsplit.py': {'split_run': (217, 183)},
    'lib/notelines.py': {'read_notes': (450, 242)},
    'lib/structrows.py': {'find': (263, 153)},
    'lib/tablereview.py': {'build': (287, 227), 'read': (464, 259)},
    'lib/workorder_check.py': {'check': (541, 303)},
    'name_languages.py': {'main': (811, 305)},
    'report_html.py': {'review_html': (1100, 324)},
    'review/server.py': {'_serve': (2176, 1164), '_serve.H.get': (375, 157), '_serve.H.post': (749, 317)},
    'tools/dict_measure.py': {'run': (213, 161)},
    'tools/handedit_case.py': {'main': (350, 160)},
    'tools/intake_cases.py': {'build': (329, 199), 'main': (327, 115)},
    'webapp/home.py': {'page': (314, 101)},
    'webapp/server.py': {'make': (1220, 725), 'make.H.get': (277, 182), 'make.H.post': (514, 270)},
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

# The files that ruff.toml lets off B023 (a function made in a loop that reads the loop's variable later)
LOOP_FILES = {
    'pipeline/audit.py',
    'pipeline/lib/autoclear.py',
    'pipeline/lib/backmatter.py',
    'pipeline/lib/contentsheads.py',
    'pipeline/lib/costhistory.py',
    'pipeline/lib/formcopies.py',
    'pipeline/lib/hecheck.py',
    'pipeline/lib/intakerows.py',
    'pipeline/lib/langboxes.py',
    'pipeline/lib/langcands.py',
    'pipeline/lib/morepasses.py',
    'pipeline/lib/oddlines.py',
    'pipeline/lib/opwords.py',
    'pipeline/lib/rankgroups.py',
    'pipeline/lib/tablereview.py',
    'pipeline/report.py',
    'pipeline/tests/scanpages.py',
    'pipeline/tests/test_add_word_form.py',
    'pipeline/tests/test_aisend.py',
    'pipeline/tests/test_apply_newest.py',
    'pipeline/tests/test_decide_allowance.py',
    'pipeline/tests/test_flatgroups.py',
    'pipeline/tests/test_head_split.py',
    'pipeline/tests/test_hidden_lines_list.py',
    'pipeline/tests/test_more_requests.py',
    'pipeline/tests/test_move_text.py',
    'pipeline/tests/test_ocr_approval_evidence.py',
    'pipeline/tests/test_page_numbers_added.py',
    'pipeline/tests/test_report_layout.py',
    'pipeline/tests/test_review_dryrun.py',
    'pipeline/tests/test_review_lock.py',
    'pipeline/tests/test_suggested_groups_build.py',
    'pipeline/tests/test_visible_area.py',
    'pipeline/tools/intake_cases.py',
    'pipeline/tools/ocr_correction_test.py',
    'pipeline/tools/probe_cap.py',
    'pipeline/tools/share_measure.py',
    'pipeline/vera.py',
    'pipeline/verify.py',
    'pipeline/webapp/batches.py',
    'pipeline/webapp/downloads.py',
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


def over(size: tuple[int, ...], limit: tuple[int, ...]) -> bool:
    return any(n > most for n, most in zip(size, limit, strict=True))


def size_problems(
    sizes: dict[str, tuple[int, ...]], limit: tuple[int, ...], listed: dict[str, tuple[int, ...]]
) -> list[str]:
    """What is wrong with these sizes: over the limit and not listed, listed and grown, or listed for no reason any more."""
    out = []
    for name, size in sizes.items():
        if name in listed:
            if over(size, listed[name]):
                out.append(f'{name} has grown from {listed[name]} to {size}: move the new code to a place of its own')
        elif over(size, limit):
            out.append(f'{name} is {size}, over {limit}: split it')
    out += [
        f'{name} is within {limit} now, or gone: take it off the list'
        for name in listed
        if name not in sizes or not over(sizes[name], limit)
    ]
    return out


def file_problems(texts: dict[str, str]) -> list[str]:
    sizes = {path: (len(text.splitlines()),) for path, text in texts.items()}
    return size_problems(sizes, (FILE_LINES,), {path: (lines,) for path, lines in LONG_FILES.items()})


def function_problems(path: str, sizes: dict[str, tuple[int, int]]) -> list[str]:
    return size_problems(sizes, (FUNCTION_LINES, FUNCTION_STATEMENTS), LONG_FUNCTIONS.get(path, {}))


def loop_problems(lint: dict[str, Any], files: Collection[str]) -> list[str]:
    """What is wrong with the [lint] part of ruff.toml, when these are the files there are."""
    new = lint.keys() - {'select', 'per-file-ignores'}
    out = [f'ruff.toml: lint.{key} is new: this test does not read it' for key in new]
    if 'B023' not in lint.get('select', []):
        out.append('ruff.toml: B023 is not checked any more')
    # "B", "B0" and "ALL" let a file off B023 too
    let_off = {
        path
        for path, codes in lint.get('per-file-ignores', {}).items()
        if any(code == 'ALL' or 'B023'.startswith(code) for code in codes)
    }
    out += [f'{path} is let off B023: pass the value to the function instead' for path in let_off - LOOP_FILES]
    out += [f'{path} is not let off B023 any more: take it off LOOP_FILES' for path in LOOP_FILES - let_off]
    out += [f'{path} is gone: take it off ruff.toml and LOOP_FILES' for path in LOOP_FILES - set(files)]
    return sorted(out)


def lint_settings() -> dict[str, Any]:
    with open(os.path.join(ROOT, 'ruff.toml'), 'rb') as f:
        return tomllib.load(f)['lint']


def test_a_file_stays_within_its_limit():
    assert len(sources()) > 150, 'the files of the pipeline were not found'
    assert file_problems(sources()) == []


@pytest.mark.parametrize('path', sorted(sources()))
def test_a_function_stays_within_its_limits(path):
    assert function_problems(path, functions(sources()[path])) == []


def test_no_other_file_is_let_off_the_loop_rule():
    there = [path for path in LOOP_FILES if os.path.isfile(os.path.join(ROOT, path))]
    assert loop_problems(lint_settings(), there) == []


def _imports_of(text: str, names: set[str]) -> set[str]:
    """The modules of lib/ that a module loads while it is loaded itself: those named at its top level."""
    out = set()
    for node in ast.parse(text).body:
        if isinstance(node, ast.ImportFrom) and node.module == 'lib':
            out |= {x.name for x in node.names} & names
        elif isinstance(node, ast.ImportFrom) and (node.module or '').startswith('lib.'):
            out.add(node.module.split('.')[1])
    return out


def test_no_module_of_lib_loads_itself_through_others():
    """In a circle of imports, whether a module can be loaded depends on which one is loaded first."""
    texts = {name[4:-3]: text for name, text in pipesrc.under('lib').items() if name.count('/') == 1}
    order = graphlib.TopologicalSorter({name: _imports_of(text, set(texts)) for name, text in texts.items()})
    order.prepare()  # raises CycleError, which names the circle


def test_the_lists_name_real_files_and_none_that_was_split():
    assert not LONG_FUNCTIONS.keys() - sources().keys(), 'a listed file is gone'
    assert not SPLIT - sources().keys(), 'a file that was split is gone'
    assert not [path for path in LONG_FUNCTIONS if was_split(path)]
    assert all(LONG_FUNCTIONS.values()), 'a file without a listed function'


def test_what_is_counted():
    source = 'class A:\n    def b(self):\n        def c():\n            return 1\n\n        x = c()\n        return x\n'
    assert functions(source) == {'A.b': (6, 4), 'A.b.c': (2, 1)}
    assert functions('if 1:\n    async def f():\n        pass\n') == {'f': (2, 1)}


def test_a_size_that_is_not_allowed_is_seen():
    limit, listed = (300, 150), {'old': (400, 160)}
    assert size_problems({'old': (400, 160), 'new': (300, 150)}, limit, listed) == []
    assert size_problems({'old': (301, 1)}, limit, listed) == []  # shorter, and still over one limit
    for new in ((301, 1), (1, 151)):
        assert len(size_problems({'old': (400, 160), 'new': new}, limit, listed)) == 1
    for old in ((401, 160), (400, 161), (300, 150)):
        assert len(size_problems({'old': old}, limit, listed)) == 1
    assert len(size_problems({}, limit, listed)) == 1


@pytest.mark.parametrize('path', sorted(LONG_FILES))
def test_a_listed_file_can_not_grow(path):
    texts = dict(sources())
    texts[path] = texts[path].rstrip('\n') + '\n' * (LONG_FILES[path] - len(texts[path].splitlines()) + 2)
    assert [p.split(' to ')[0] for p in file_problems(texts)] == [f'{path} has grown from ({LONG_FILES[path]},)']


@pytest.mark.parametrize(('path', 'name'), [(path, name) for path, names in LONG_FUNCTIONS.items() for name in names])
def test_a_listed_function_can_not_grow(path, name):
    lines, statements = LONG_FUNCTIONS[path][name]
    for size in ((lines + 1, statements), (lines, statements + 1)):
        found = function_problems(path, {**functions(sources()[path]), name: size})
        assert [p.split(':')[0] for p in found] == [f'{name} has grown from {(lines, statements)} to {size}']


def test_a_file_newly_let_off_the_loop_rule_is_seen():
    lint = lint_settings()
    files, ignores = sorted(LOOP_FILES), lint['per-file-ignores']
    more = {'pipeline/apply.py': ['B023'], 'pipeline/lib/*.py': ['B'], 'pipeline/new.py': ['F401', 'ALL']}
    for path, codes in more.items():
        found = loop_problems({**lint, 'per-file-ignores': {**ignores, path: codes}}, files)
        assert found == [f'{path} is let off B023: pass the value to the function instead']
    fewer = {path: codes for path, codes in ignores.items() if path != files[0]}
    assert len(loop_problems({**lint, 'per-file-ignores': fewer}, files)) == 1
    assert loop_problems(lint, files[1:]) == [f'{files[0]} is gone: take it off ruff.toml and LOOP_FILES']
    assert len(loop_problems({**lint, 'select': ['F']}, files)) == 1
    assert len(loop_problems({**lint, 'ignore': ['B023']}, files)) == 1
