"""lib/pikeloops.py: pikepdf's loops without the hidden exception give the same items, in the same order, as the same types."""

import ast, os, subprocess, sys
import pikepdf, pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
from lib import pikeloops  # noqa: E402

READ = r'''
import sys, pikepdf
if sys.argv[1] == 'with': sys.path.insert(0, sys.argv[2]); from lib import pikeloops
from pikepdf import Array, Dictionary, Name, String
def show(x):
    kind = type(x).__name__
    if isinstance(x, pikepdf.Object):
        ref = x.objgen
        if isinstance(x, pikepdf.Stream): return kind, ref, 'stream', x.read_bytes()
        if isinstance(x, Dictionary): return kind, ref, 'dict', [(k, show(v)) for k, v in x.items()]
        if isinstance(x, Array): return kind, ref, 'array', [show(y) for y in x]
    if type(x) in (list, pikepdf._core._ObjectList): return kind, [show(y) for y in x]
    return kind, repr(x) if not isinstance(x, pikepdf.PdfInlineImage) else (x.width, x.height, x.unparse())
pdf = pikepdf.new(); pg = pdf.add_blank_page().obj
one = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, K=3)); form = pdf.make_stream(b'0 0 1 1 re f'); form.Subtype = Name.Form
every = Array([1, -2.5, True, None, Name('/A'), String('abc'), String('文'), Array([]), Array([1, [2, [3]]]), Dictionary(B=Array([one, 7]), C=one), one, form, one])
pg.Contents = pdf.make_stream(b"""/P <</MCID 0 /L [1 2 (x)]>> BDC BT /F1 12 Tf [(a) -3.50 (b) [ ]] TJ (c) Tj 1 0 0 1 0.5 -7 Tm (d) ' ET EMC
  /Artifact BMC q 2 0 0 2 0 0 cm BI /W 1 /H 1 /BPC 8 /CS /G ID x EI Q EMC [] 0 d /Fm0 Do T*""")
out = [show(every), [show(x) for x in every], [show(x) for x in every.as_list()]]
ops = pikepdf.parse_content_stream(pdf.pages[0])
for ins in ops:
    a, o = ins
    out.append((type(ins).__name__, len(ins), show(a), show(o), [show(x) for x in ins], show(ins[0]), show(ins[1])))
    out.append(([show(x) for x in a], list(map(show, [*a])), [i for i, _ in enumerate(a)], next(iter(a), 'none') is not None))
out.append([(str(o), len(a)) for a, o in ops]); out.append([str(o) for a, o in ops if any(x == 12 for x in a)])
out.append(pikepdf.unparse_content_stream(ops)); out.append(pikepdf.unparse_content_stream([(a, o) for a, o in ops if str(o) != 'INLINE IMAGE']))
kept = []                                          # what a loop gives doesn't change when its array does
for x in every:
    kept.append(show(x))
    if len(every) < 20: every.append(Name('/New'))
out.append((kept, len(every)))
print(repr(out))
'''


def test_version():
    """The module is written for one pikepdf version. With a new one: does a loop over an array still take about 75 microseconds more
    than the same items read by index? Then set pikeloops.FOR to it; else take the module out (its docstring and docs/files.md)."""
    assert pikepdf.__version__ == pikeloops.FOR


def test_same_items():
    read = lambda how: subprocess.run(
        [sys.executable, '-c', READ, how, PIPE], capture_output=True, text=True, check=True
    ).stdout
    plain, ours = read('without'), read('with')
    assert len(plain) > 3000 and 'INLINE IMAGE' in plain and plain == ours


def test_in_use():
    """Without the change to pikepdf the loops would be right too, only slow."""
    assert pikepdf._core._ObjectList.__iter__ is pikeloops._items
    assert pikepdf.ContentStreamInstruction.__iter__ is pikepdf.ContentStreamInlineImage.__iter__ is pikeloops._pair


def test_an_item_that_fails_fails_the_loop():
    ls = pikepdf.Array([1, 2]).as_list()
    it = iter(ls)
    assert next(it) == 1 and next(it) == 2
    with pytest.raises(StopIteration):
        next(it)


def _imports(nodes, pkg):
    out = set()
    for n in nodes:
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ''
            if n.level:
                base = '.'.join(x for x in (pkg, base) if x)
            out |= {base} | {f'{base}.{a.name}' for a in n.names}
    return out


def test_every_file_that_imports_pikepdf_gets_it():
    """By itself (also inside the function that imports pikepdf), or through a file it imports at its top."""
    names = {}
    for d, sub, fs in os.walk(PIPE):
        sub[:] = [s for s in sub if s not in ('tests', '__pycache__', 'node_modules') and not s.startswith('.')]
        for f in fs:
            if f.endswith('.py'):
                names[os.path.relpath(os.path.join(d, f), PIPE)[:-3].replace(os.sep, '.')] = os.path.join(d, f)
    top, every = {}, {}
    for m, f in names.items():
        with open(f, encoding='utf-8') as h:
            tree = ast.parse(h.read())
        pkg = m.rpartition('.')[0]
        top[m] = _imports(tree.body, pkg)
        every[m] = _imports(ast.walk(tree), pkg)

    def reaches(m):
        seen, todo = set(), [m]
        while todo:
            for x in top[todo.pop()]:
                if x in names and x not in seen:
                    seen.add(x)
                    todo.append(x)
        return 'lib.pikeloops' in seen

    uses = [m for m in names if 'pikepdf' in every[m]]
    assert len(uses) > 30
    assert [m for m in uses if m != 'lib.pikeloops' and 'lib.pikeloops' not in every[m] and not reaches(m)] == []
