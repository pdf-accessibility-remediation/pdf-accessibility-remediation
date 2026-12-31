"""Nothing of one book reaches the next one that apply.py works on in the same process (lib/apply_run.py): two different made-up PDFs,
applied one after the other in one process, give the PDFs, the logs and the printed lines that a process of its own gives each.
Then, in the code: what a step replaces during a run is always read from the run, and lib/apply_*.py keep nothing themselves.

    python -m pytest tests/test_apply_isolation.py -q
"""

import ast, json, os, subprocess, sys

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipesrc  # noqa: E402
from test_backmatter import book  # noqa: E402
from test_notelines import SEC, items, twos  # noqa: E402
from test_synthetic import sections_pdf  # noqa: E402

# Applies each list of arguments in turn, in this one process, and writes what each printed and every value that the modules
# lib/apply_*.py hold, before the first book and after each
DRIVER = r"""
import contextlib, io, json, runpy, sys, types

def held():
    out = {}
    for name, module in sorted(sys.modules.items()):
        if name.startswith('lib.apply_'):
            for k, v in vars(module).items():
                if not k.startswith('__') and not callable(v) and not isinstance(v, types.ModuleType):
                    out[f'{name}.{k}'] = repr(sorted(v, key=repr) if isinstance(v, (set, frozenset)) else v)
    return out

script, report, runs = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
sys.path.insert(0, script.rsplit('/', 1)[0])
from lib import apply_run, apply_tree
import importlib, os
for f in sorted(os.listdir(os.path.dirname(apply_run.__file__))):
    if f.startswith('apply_') and f.endswith('.py'):
        importlib.import_module('lib.' + f[:-3])
said, values = [], [held()]
for args in runs:
    out, err = io.StringIO(), io.StringIO()
    sys.argv = [script, *args]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        runpy.run_path(script, run_name='__main__')
    said.append([out.getvalue(), err.getvalue()])
    values.append(held())
with open(report, 'w', encoding='utf-8') as f:
    json.dump({'said': said, 'values': values}, f)
"""


def timeless(x):
    """A log without the time its steps took."""
    if isinstance(x, dict):
        return {k: timeless(v) for k, v in x.items() if not k.endswith('seconds')}
    return [timeless(v) for v in x] if isinstance(x, list) else x


def applied(tmp_path, name, books):
    """apply.py on each (source, work order, extra arguments) in one process: per book (the PDF's bytes, its log as text with the
    order of its entries, what it printed), and what the modules held before and after each."""
    runs = []
    for i, (src, wo, extra) in enumerate(books):
        runs.append([str(src), str(wo), str(tmp_path / f'{name}{i}.pdf'), *extra])
    report = tmp_path / f'{name}.report.json'
    r = subprocess.run(
        [sys.executable, '-c', DRIVER, os.path.join(PIPE, 'apply.py'), str(report), json.dumps(runs)],
        env=dict(os.environ, VERAPDF='off', APPLY_TREE_CHECK='1'),
        cwd=PIPE,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-3000:]
    got = json.loads(report.read_text(encoding='utf-8'))
    out = []
    for args, said in zip(runs, got['said']):
        with open(args[2], 'rb') as f, open(args[2] + '.log.json', encoding='utf-8') as g:
            out.append((f.read(), json.dumps(timeless(json.load(g))), said))
    return out, got['values']


def test_two_books_in_one_process_give_what_two_processes_give(tmp_path):
    a, b = tmp_path / 'sections.pdf', tmp_path / 'notes.pdf'
    sections_pdf(a)
    blocks, groups = items(twos(1, 8), [1, 5, 6, 11])
    body = [{'S': 'P', 'text': f'Body text of page {i}', 'page': i} for i in (1, *range(3, 9))]
    book(str(b), 8, [{'S': 'H1', 'text': 'Notes', 'page': 2}] + blocks + body, groups)
    wa, wb = tmp_path / 'a.json', tmp_path / 'b.json'
    wa.write_text(json.dumps({'schema': 'workorder/0.1', 'move_section': {'pages': [2, 2], 'before_page': 3}}))
    wb.write_text(json.dumps(SEC))
    first, second = (a, wa, []), (b, wb, ['--role=intake'])

    (alone_a,), _ = applied(tmp_path, 'a', [first])
    (alone_b,), _ = applied(tmp_path, 'b', [second])
    # the first book once more at the end: what the second one leaves must not reach it either
    together, values = applied(tmp_path, 'both', [first, second, first])

    # each book has work for steps of its own, or the comparison says little
    log_a, log_b = json.loads(alone_a[1]), json.loads(alone_b[1])
    assert log_a['section_move'] and not log_a.get('note_lines') and not log_a['failed']
    assert log_b['note_lines']['notes'] == 8 and 'section_move' not in log_b and not log_b['failed']
    for got, alone in zip(together, (alone_a, alone_b, alone_a)):
        assert got[1] == alone[1]
        assert got[2] == alone[2]
        assert got[0] == alone[0]
    assert values[0] and all(v == values[0] for v in values[1:])


# ------------------------------------------------------------------ the code
LIBS = {name: pipesrc.parsed(text) for name, text in pipesrc.under('lib').items() if name.startswith('lib/apply_')}
APPLY = pipesrc.parsed(pipesrc.MODULES['apply.py'])


def on_run(tree, ctx):
    """The names X of every run.X that is read (ast.Load) or set (ast.Store) in a tree."""
    return {
        n.attr
        for n in ast.walk(tree)
        if isinstance(n, ast.Attribute)
        and isinstance(n.value, ast.Name)
        and n.value.id == 'run'
        and isinstance(n.ctx, ctx)
    }


def functions(tree):
    return [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]


def test_what_is_replaced_during_a_run_is_always_read_from_the_run():
    replaced = set()
    for tree in (APPLY, *LIBS.values()):
        for f in functions(tree):
            if f.name not in SETS_UP:
                replaced |= on_run(f, ast.Store)
    assert replaced == {'TREE_V', 'DOC', 'CHILD_RULE', '_FORM_USES', 'BM_HDR'}
    for name, tree in {'apply.py': APPLY, **LIBS}.items():  # a name of its own would keep the first value
        own = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} & replaced
        assert not own, (name, own)


def test_every_name_taken_from_the_run_is_put_there():
    """A name that nothing puts on the run would stop only the step that reads it, and most steps log an error and go on."""
    there, given = {'bind', 'provide'}, set()
    for tree in (APPLY, *LIBS.values()):
        there |= on_run(tree, ast.Store)
    for n in ast.walk(APPLY):
        if isinstance(n, ast.Call) and ast.unparse(n.func) == 'run.provide':
            given |= {k.arg for k in n.keywords}
    for name, tree in LIBS.items():
        assert not on_run(tree, ast.Load) - there - given, name
    kept = set().union(*(on_run(f, ast.Store) for t in LIBS.values() for f in functions(t) if f.name in SETS_UP))
    assert replaced_later(APPLY, kept) == set()


SETS_UP = ('start', 'setup')


def replaced_later(tree, kept=frozenset()):
    """The names that apply.py shares with the run (X = run.X, run.provide(X=X)) and that get another object afterwards, on
    either side: from a function, or from any line below the one that shares them (a `for` too). The modules would go on with
    one object and apply.py with the other. kept: what start() and each setup() put on the run; apply.py sets none of it again."""
    shared, stored, on_the_run = {}, [], []
    for s in tree.body:
        if isinstance(s, (ast.FunctionDef, ast.ClassDef)):
            continue
        at_once = set()  # X = run.X stores X itself, once
        if isinstance(s, ast.Assign):
            values = s.value.elts if isinstance(s.value, ast.Tuple) else [s.value]
            if all(isinstance(v, ast.Attribute) and ast.unparse(v.value) == 'run' for v in values):
                at_once = {n for t in s.targets for n in ast.walk(t) if isinstance(n, ast.Name)}
        for n in ast.walk(s):
            if isinstance(n, ast.Call) and ast.unparse(n.func) == 'run.provide':
                for k in n.keywords:
                    shared.setdefault(k.arg, n.lineno)
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                if n in at_once and n.id not in shared:
                    shared[n.id] = n.lineno
                else:
                    stored.append((n.id, n.lineno))
            elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and ast.unparse(n.value) == 'run':
                on_the_run.append((n.attr, n.lineno))
    out = {x for n in ast.walk(tree) if isinstance(n, ast.Global) for x in n.names if x in shared}
    out |= {name for name, line in stored if name in shared and line >= shared[name]}
    first = {}
    for name, line in on_the_run:
        if name in kept or line > min(first.setdefault(name, line), shared.get(name, line)):
            out.add(name)
    return out


def test_a_shared_name_that_is_replaced_is_seen():
    start = 'A = run.A\nB = {}\nrun.provide(B=B)\n'
    assert replaced_later(ast.parse(start + 'C = 1\nrun.NEW = 2\n')) == set()
    assert replaced_later(ast.parse(start + 'if C:\n    B = {}\n')) == {'B'}
    assert replaced_later(ast.parse(start + 'def f():\n    global A\n    A = 1\n')) == {'A'}
    # before the last run.provide, by a loop, and on the run itself
    assert replaced_later(ast.parse(start + 'B = {}\nrun.provide(D=1)\n')) == {'B'}
    assert replaced_later(ast.parse(start + 'A = run.A\n')) == {'A'}
    assert replaced_later(ast.parse(start + 'for B in C:\n    pass\nrun.provide(D=1)\n')) == {'B'}
    assert replaced_later(ast.parse(start + 'run.B = {}\n')) == {'B'}
    assert replaced_later(ast.parse(start + 'run.NEW = 1\nrun.NEW = 2\n')) == {'NEW'}
    assert replaced_later(ast.parse(start + 'run.OWN = 1\n'), {'OWN'}) == {'OWN'}


def test_apply_sets_up_each_module_that_keeps_something_on_the_run():
    """A module whose setup() apply.py leaves out would stop only the steps that read what it puts there."""
    has = {
        name.removeprefix('lib/')[:-3] for name, tree in LIBS.items() if 'setup' in {f.name for f in functions(tree)}
    }
    loop = next(n for n in APPLY.body if isinstance(n, ast.For) and ast.unparse(n.body[0]) == 'module.setup(run)')
    called = [ast.unparse(x) for x in loop.iter.elts]
    assert len(called) == len(set(called)) and set(called) | {'apply_tree'} == has


def test_the_modules_import_only_from_those_below_them():
    """No ring, however long: each step stands above what it uses, and nothing has to be handed down but by run.provide."""
    needs = {}
    for name, tree in LIBS.items():
        froms = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        names = {n.module for n in froms} | {f'lib.{a.name}' for n in froms if n.module == 'lib' for a in n.names}
        needs[name] = {f'{x.replace(".", "/")}.py' for x in names} & set(LIBS)
    while needs:
        free = {name for name, below in needs.items() if not below}
        assert free, f'these import each other: {sorted(needs)}'
        needs = {name: below - free for name, below in needs.items() if name not in free}


CHANGES = 'add append clear discard extend insert pop popitem remove setdefault sort update'.split()


def changed(function):
    """The names whose object a function changes: name[…] = x, del name[…], name.append(x)."""
    out = set()
    for n in ast.walk(function):
        if isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load):
            out.add(ast.unparse(n.value))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in CHANGES:
            out.add(ast.unparse(n.func.value))
    return out


def test_the_modules_keep_nothing_of_a_run():
    assert len(LIBS) == 38
    for name, tree in LIBS.items():
        assert not [n.names for n in ast.walk(tree) if isinstance(n, ast.Global)], name
        assert not [d for f in functions(tree) for d in f.decorator_list if 'cache' in ast.unparse(d)], name
        tables = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        assert not [(f.name, tables & changed(f)) for f in functions(tree) if tables & changed(f)], name
        # nothing is worked out from the environment or a run while the module is imported
        for n in tree.body:
            if not isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                calls = [ast.unparse(c.func) for c in ast.walk(n) if isinstance(c, ast.Call)]
                assert not [c for c in calls if c.startswith(('settings.', 'os.environ'))], (name, n.lineno)
