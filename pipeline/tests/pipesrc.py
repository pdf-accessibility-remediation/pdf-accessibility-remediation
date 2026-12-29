"""pipesrc.py: the pipeline's own source, for the tests that read it: a rule about the code holds in whichever module the code stands.

    MODULES                          {'apply.py': its text, 'lib/contents.py': …}: the scripts, lib/, review/ and webapp/
    under('apply.py', 'lib')         those of them that are this script or stand in this folder
    holding(words, 'apply.py', …)    the names of those that hold these words, whatever the line breaks (none named: every module)
    home('fix_contents', 'apply.py') the one module that defines a name at its top level: this script, or a module of lib/ or review/
    between(first, last, script)     its text from the definition of one name to the end of another's
    load(names, script, given)       these functions and tables, run on their own beside what is given (a script runs on import)
    steps(run)                       a finished run of apply.py by name: what it keeps, and lib/apply_tree.py's functions, bound to it

home(), between() and load() fail when a name is defined nowhere or twice. `apart` names the modules with a function of their own
under the same name.
"""

import ast, functools, inspect, os
from collections.abc import Iterable
from typing import Any

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read() -> dict[str, str]:
    """Every module by its path under pipeline/. The tools and the tests aren't part of the pipeline."""
    paths = [f for f in sorted(os.listdir(PIPE)) if f.endswith('.py')]
    for folder in ('lib', 'review', 'webapp'):
        for at, _, files in sorted(os.walk(os.path.join(PIPE, folder))):
            paths += [os.path.relpath(os.path.join(at, f), PIPE) for f in sorted(files) if f.endswith('.py')]
    out = {}
    for path in paths:
        with open(os.path.join(PIPE, path), encoding='utf-8') as f:
            out[path.replace(os.sep, '/')] = f.read()
    return out


MODULES = _read()


@functools.lru_cache(maxsize=None)
def parsed(source: str) -> ast.Module:
    return ast.parse(source)


def under(*where: str) -> dict[str, str]:
    return {name: text for name, text in MODULES.items() if name in where or name.split('/')[0] in where}


def holding(words: str, *where: str) -> list[str]:
    texts = under(*where) if where else MODULES
    return [name for name, text in texts.items() if words in ' '.join(text.split())]


def _names(node: ast.stmt) -> set[str]:
    """What a statement at the top level of a module defines."""
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return {node.name}
    return {t.id for t in node.targets if isinstance(t, ast.Name)} if isinstance(node, ast.Assign) else set()


def home(name: str, script: str, apart: Iterable[str] = ()) -> str:
    found = [
        module
        for module, text in under(script, 'lib', 'review').items()
        if name in text and module not in apart and any(name in _names(node) for node in parsed(text).body)
    ]
    assert len(found) == 1, f'{name} is defined in {found or "no module"}'
    return found[0]


def between(first: str, last: str, script: str) -> str:
    module = home(first, script)
    assert home(last, script) == module, f'{first} and {last} stand in two modules'
    text, body = MODULES[module], parsed(MODULES[module]).body
    start = next(node.lineno for node in body if first in _names(node))
    end = next(node.end_lineno for node in body if last in _names(node))
    assert start <= end, f'{last} stands before {first}'
    return '\n'.join(text.split('\n')[start - 1 : end])


def load(names: Iterable[str], script: str, given: dict[str, Any] | None = None, apart: Iterable[str] = ()) -> Any:
    """The namespace they were run in: `given`, with them in it."""
    names, apart = list(names), list(apart)
    space = {} if given is None else given
    for module in dict.fromkeys(home(name, script, apart) for name in names):
        nodes = [node for node in parsed(MODULES[module]).body if _names(node) & set(names)]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), module, 'exec'), space)
    return space


def steps(run: Any) -> dict[str, Any]:
    from lib import apply_tree

    out = {**vars(run), 'run': run}
    for name, f in vars(apply_tree).items():
        if inspect.isfunction(f) and f.__module__ == apply_tree.__name__:
            out[name] = run.bind(f) if next(iter(inspect.signature(f).parameters), '') == 'run' else f
    return out
