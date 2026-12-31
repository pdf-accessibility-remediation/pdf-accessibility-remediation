"""Every pipesrc.load(...) call in tests/ names all that the loaded code needs. load() runs a few functions of a script on their own, so a
function that has come to call another helper fails with a NameError, and only on the line of the test that reaches it. Here each call is read,
not run: its names have to be defined once, and every global name in them has to be loaded too, given by the test, or built in.

    python -m pytest tests/test_pipesrc_loads.py -q
"""

import ast
import builtins
import glob
import os
import symtable
from typing import Any, NamedTuple

import pipesrc
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))

# (test file, first name loaded) -> the global names that its test never reaches, each with the reason
NOT_REACHED: dict[tuple[str, str], dict[str, str]] = {
    ('test_audit_rows.py', 'ocr_approval_rows'): {
        'DT': "the date of a person's check, and no intake there has such a check"
    },
    ('test_licence_links.py', '_description'): {
        'desc_runs': 'for a link that the step before had named, and none was',
        '_unlist': 'for a link described by its sentence, and none is',
    },
}


class Load(NamedTuple):
    file: str
    line: int
    names: list[str]
    script: str
    given: set[str]
    apart: list[str]

    def __str__(self) -> str:
        return f'{self.file}:{self.line}'


def scopes(tree: ast.Module) -> dict[ast.AST, ast.AST]:
    """The function that each node stands in, or the module."""
    inside: dict[ast.AST, ast.AST] = {}
    waiting: list[tuple[ast.AST, ast.AST]] = [(tree, tree)]
    while waiting:
        node, scope = waiting.pop()
        inside[node] = scope
        own = node if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) else scope
        waiting += [(kid, own) for kid in ast.iter_child_nodes(node)]
    return inside


def called(tree: ast.Module) -> tuple[set[str], set[str]]:
    """What the file calls the module pipesrc, and what it calls its function load."""
    modules, functions = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.asname or alias.name for alias in node.names if alias.name == 'pipesrc'}
        elif isinstance(node, ast.ImportFrom) and node.module == 'pipesrc':
            functions |= {alias.asname or alias.name for alias in node.names if alias.name == 'load'}
    return modules, functions


def dict_keys(node: ast.AST, what: str) -> set[str]:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'dict' and not node.args:
        assert all(word.arg for word in node.keywords), f'{what}: the names given cannot be read'
        return {word.arg for word in node.keywords if word.arg}
    assert isinstance(node, ast.Dict), f'{what}: the names given cannot be read'
    keys = [key.value if isinstance(key, ast.Constant) else None for key in node.keys]
    assert all(isinstance(key, str) for key in keys), f'{what}: the names given cannot be read'
    return {str(key) for key in keys}


def given_names(node: ast.AST | None, line: int, near: list[ast.AST], what: str) -> set[str]:
    """The names in the namespace that a call is given: a dict as written there, or a variable filled in the same function before the call."""
    if node is None or isinstance(node, ast.Constant) and node.value is None:
        return set()
    if not isinstance(node, ast.Name):
        return dict_keys(node, what)
    made = [
        n
        for n in near
        if isinstance(n, ast.Assign)
        and n.lineno < line
        and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets)
    ]
    assert len(made) == 1, f'{what}: {node.id} is not made once in the same function'
    names = dict_keys(made[0].value, what)
    for n in near:
        if getattr(n, 'lineno', line) >= line:
            continue
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == node.id:
                    assert isinstance(t.slice, ast.Constant), f'{what}: the names given cannot be read'
                    names.add(str(t.slice.value))
        elif (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == 'update'
            and isinstance(n.func.value, ast.Name)
            and n.func.value.id == node.id
        ):
            names |= {str(word.arg) for word in n.keywords if word.arg}
            for more in n.args:
                names |= dict_keys(more, what)
    return names


def loads(file: str, source: str) -> list[Load]:
    """Every load() call of a test file. One that this cannot read fails, so that none goes unchecked."""
    tree = ast.parse(source)
    modules, functions = called(tree)
    inside = scopes(tree)
    out = []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        by_module = (
            isinstance(call.func, ast.Attribute)
            and call.func.attr == 'load'
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id in modules
        )
        if not by_module and not (isinstance(call.func, ast.Name) and call.func.id in functions):
            continue
        what = f'{file}:{call.lineno}'
        given: dict[str, ast.AST] = dict(zip(('names', 'script', 'given', 'apart'), call.args))
        given |= {str(word.arg): word.value for word in call.keywords}
        near = [node for node, scope in inside.items() if scope is inside[call]]
        try:
            names, script = ast.literal_eval(given['names']), ast.literal_eval(given['script'])
            apart = ast.literal_eval(given['apart']) if 'apart' in given else []
        except (KeyError, ValueError) as error:
            raise AssertionError(f'{what}: write the names, the script and `apart` out in the call') from error
        out.append(
            Load(
                file,
                call.lineno,
                list(names),
                script,
                given_names(given.get('given'), call.lineno, near, what),
                list(apart),
            )
        )
    return sorted(out, key=lambda load: load.line)


def free_names(table: symtable.SymbolTable) -> set[str]:
    """The names that this code reads from the module around it, those of its annotations and default values too."""
    top = table.get_type() in ('module', symtable.SymbolTableType.MODULE)
    found = {
        symbol.get_name()
        for symbol in table.get_symbols()
        if symbol.is_referenced() and (symbol.is_global() or top) and not (top and symbol.is_assigned())
    }
    for child in table.get_children():
        found |= free_names(child)
    return found


def missing(load: Load) -> set[str]:
    """The names that the loaded code reads and nothing gives it. Fails, as load() does, when a name is defined nowhere or twice."""
    homes = dict.fromkeys(pipesrc.home(name, load.script, load.apart) for name in load.names)
    nodes = [
        n for home in homes for n in pipesrc.parsed(pipesrc.MODULES[home]).body if pipesrc._names(n) & set(load.names)
    ]
    source = ast.unparse(ast.Module(body=nodes, type_ignores=[]))
    defined = set().union(*(pipesrc._names(node) for node in nodes))
    return free_names(symtable.symtable(source, str(load), 'exec')) - defined - load.given - set(dir(builtins))


def _all() -> list[Load]:
    out = []
    for path in sorted(glob.glob(os.path.join(HERE, '*.py'))):
        with open(path, encoding='utf-8') as file:
            source = file.read()
        if 'pipesrc' in source and os.path.basename(path) not in (
            'pipesrc.py',
            os.path.basename(__file__),
        ):  # not these made-up ones
            out += loads(os.path.basename(path), source)
    return out


CALLS = _all()


def test_the_calls_are_found():
    assert len(CALLS) >= 8 and len({call.file for call in CALLS}) >= 7


@pytest.mark.parametrize('call', CALLS, ids=str)
def test_what_a_test_loads_has_all_it_needs(call):
    allowed = set(NOT_REACHED.get((call.file, call.names[0]), {}))
    lost = missing(call)
    assert lost - allowed == set(), f'{call}: load these too, or give them to it'
    assert allowed <= lost, f'{call}: no longer needed in NOT_REACHED'


def test_the_list_of_names_not_reached_is_about_calls_that_exist():
    assert set(NOT_REACHED) <= {(call.file, call.names[0]) for call in CALLS}


# ------------------------------------------------------------------ the check itself, on made-up code
CODE = """
import re
MADE_LIMIT = 3
def made_helper(x): return x
def made_shown(x, most=MADE_LIMIT):
    inner = [y for y in x if made_helper(y)]
    def deep(z): return re.sub('a', 'b', z) + str(len(inner))
    return deep
def made_typed(x: Any) -> str: return x
"""


@pytest.fixture
def made_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(pipesrc.MODULES, 'lib/made_up.py', CODE)


def one(names: list[str], given: str = '', more: str = '') -> Load:
    (load,) = loads(
        't.py', f"import pipesrc\ndef test():\n    {given or 'pass'}\n    pipesrc.load({names!r}, 'report.py'{more})\n"
    )
    return load


@pytest.mark.parametrize(
    'names, given, more, lost',
    [
        (
            ['made_shown'],
            '',
            '',
            {'made_helper', 're', 'MADE_LIMIT'},
        ),  # a helper, one in an inner function, and a default value
        (['made_shown', 'made_helper', 'MADE_LIMIT'], '', '', {'re'}),
        (['made_shown', 'made_helper', 'MADE_LIMIT'], "ns = {'re': 1}", ', ns', set()),
        (['made_shown', 'made_helper'], "ns = dict(re=1); ns['MADE_LIMIT'] = 2", ', given=ns', set()),
        (['made_shown', 'made_helper'], "ns = {}; ns.update(re=1); ns.update({'MADE_LIMIT': 2})", ', ns', set()),
        (['made_shown', 'made_helper'], '', ", {'re': 1, 'MADE_LIMIT': 2}", set()),
        (['made_typed'], '', '', {'Any'}),  # an annotation is read when the function is defined
    ],
)
def test_a_name_that_is_not_loaded_is_found(made_up, names, given, more, lost):
    load = one(names, given, more)
    assert missing(load) == lost
    if not lost:
        values: dict[str, Any] = {'re': __import__('re'), 'MADE_LIMIT': 2}
        assert pipesrc.load(names, 'report.py', {k: values[k] for k in load.given})['made_shown'](['a'])('a') == 'b1'


def test_a_name_given_after_the_call_does_not_count(made_up):
    source = "import pipesrc\ndef test():\n    ns = {}\n    pipesrc.load(['made_shown'], 'report.py', ns)\n    ns['re'] = 1\n"
    assert 're' in missing(loads('t.py', source)[0])


def test_a_name_that_was_removed_or_stands_twice_is_found(made_up, monkeypatch):
    with pytest.raises(AssertionError, match='defined in no module'):
        missing(one(['gone']))
    monkeypatch.setitem(pipesrc.MODULES, 'lib/made_up_too.py', 'def made_helper(x): return -x\n')
    with pytest.raises(AssertionError, match='made_up.*made_up_too'):
        missing(one(['made_helper']))
    assert missing(one(['made_helper'], more=", apart=['lib/made_up_too.py']")) == set()
    with pytest.raises(AssertionError, match='defined in no module'):
        missing(one(['made_helper'], more=", apart=['lib/made_up_too.py', 'lib/made_up.py']"))


@pytest.mark.parametrize(
    'body',
    [
        "names = ['a']; pipesrc.load(names, 'report.py')",
        "pipesrc.load(['a'], script)",
        "pipesrc.load(['a'], 'report.py', make())",
        "ns = {**other}; pipesrc.load(['a'], 'report.py', ns)",
        "ns = {}; ns = {'b': 1}; pipesrc.load(['a'], 'report.py', ns)",
    ],
)
def test_a_call_that_cannot_be_read_is_no_silent_pass(body):
    with pytest.raises(AssertionError, match='t.py:'):
        loads('t.py', f'import pipesrc\n{body}\n')


@pytest.mark.parametrize(
    'source',
    [
        "import pipesrc as p\np.load(['a'], 'x.py')",
        "from pipesrc import load\nload(['a'], 'x.py')",
        "from pipesrc import load as l\nl(['a'], script='x.py')",
    ],
)
def test_a_call_under_another_name_is_found(source):
    assert [(load.names, load.script) for load in loads('t.py', source)] == [(['a'], 'x.py')]


def test_other_functions_called_load_are_left_alone():
    assert loads('t.py', "import json, pipesrc\njson.load(f)\nload(1)\ntext = \"pipesrc.load(['a'], 'x.py')\"\n") == []
