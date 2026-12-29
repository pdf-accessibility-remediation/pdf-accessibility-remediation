"""lib/pdfium_fix.py: what nobody closes in PDFium is closed at once, in the thread that used it, never by Python's garbage collector."""

import ast, importlib, inspect, io, json, os, subprocess, sys
import pikepdf, pypdfium2 as pdfium
from pypdfium2.internal import bases

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
from lib import pdfium_fix  # noqa: E402

# Every close is noted with its thread. Each check runs in a process of its own: with the fix, or without it to show that the check sees the fault.
START = r"""
import gc, io, json, sys, threading
import pikepdf, pypdfium2 as pdfium
from pypdfium2.internal import bases
if sys.argv[1] == 'with': sys.path.insert(0, sys.argv[2]); from lib import pdfium_fix
gc.disable()
closed, old = [], bases._close_template
def note(close, raw, name, *a): closed.append((name.split()[0].strip('<'), threading.current_thread() is threading.main_thread())); old(close, raw, name, *a)
bases._close_template = note
pdf = pikepdf.new()
for _ in range(4): pdf.add_blank_page().Contents = pdf.make_stream(b'1 0 0 rg 20 20 60 60 re f')
out = io.BytesIO(); pdf.save(out); data = out.getvalue(); at = {}
def since(what): at[what] = closed[:]; closed.clear()
"""
DROPPED = (
    START
    + r"""
doc = pdfium.PdfDocument(data)
page = doc[0]; del page; since('page')
page = doc[0]; text = page.get_textpage(); del page; since('page whose text is still used')
del text; since('its text')
page = doc[0]; objects = list(page.get_objects()); assert objects; del page, objects; since('page whose objects were read')
picture = doc[0].render(scale=1).to_pil(); since('page that was drawn'); assert picture.getpixel((50, picture.height - 50)) == (255, 0, 0)
page = doc[1]; del doc; since('document whose page is still used'); assert page.get_width() > 0
del page; since('that page')
print(json.dumps(at))
"""
)
THREADS = (
    START
    + r"""
def collect(times):
    for _ in range(times): gc.collect()
if sys.argv[1] == 'with':                          # the collector runs in another thread all the time while this one draws
    done = threading.Event()
    def until():
        while not done.is_set(): gc.collect()
    t = threading.Thread(target=until); t.start()
for _ in range(10):
    doc = pdfium.PdfDocument(data)
    for i in range(4): doc[i].render(scale=1).to_pil(); doc[i].get_textpage().get_text_range()
del doc
if sys.argv[1] == 'with': done.set()
else: t = threading.Thread(target=collect, args=(3,)); t.start()      # only once this thread is done: at the same time it could crash
t.join()
print(json.dumps([sum(k == kind and m == main for k, m in closed) for kind in ('PdfPage', 'PdfDocument') for main in (True, False)]))
"""
)


def run(code, how):
    p = subprocess.run([sys.executable, '-c', code, how, PIPE], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def test_version():
    """The module is written for one pypdfium2 version. With a new one: does an object nobody closes still wait for the garbage
    collector (test_closed_at_once's second half)? Then look at bases.py for what holds it, and set pdfium_fix.FOR; else take the module out."""
    assert pdfium.PYPDFIUM_INFO.version == pdfium_fix.FOR
    assert 'self._obj = self if obj is None else obj' in inspect.getsource(bases.AutoCloseable.__init__)
    assert 'weakref.finalize(self._obj,' in inspect.getsource(bases.AutoCloseable._attach_finalizer)


def test_closed_at_once():
    page, text, doc = ['PdfPage', True], ['PdfTextPage', True], ['PdfDocument', True]
    got = {
        k: [x for x in v if x[0] != 'PdfBitmap'] for k, v in run(DROPPED, 'with').items()
    }  # a bitmap closes with its memory, fix or no fix
    assert got == {
        'page': [page],
        'page whose text is still used': [],
        'its text': [text, page],
        'page whose objects were read': [page],
        'page that was drawn': [page],
        'document whose page is still used': [],
        'that page': [page, doc],
    }
    assert not any(x[0] != 'PdfBitmap' for v in run(DROPPED, 'without').values() for x in v)


def test_never_in_another_thread():
    """10 documents, each with 8 pages opened: all closed in the thread that used them, though the collector runs in another one."""
    assert run(THREADS, 'with') == [80, 0, 10, 0]
    assert run(THREADS, 'without') == [0, 80, 0, 10]


def _doc():
    pdf = pikepdf.new()
    pdf.add_blank_page().Contents = pdf.make_stream(b'20 20 60 60 re f')
    out = io.BytesIO()
    pdf.save(out)
    return pdfium.PdfDocument(out.getvalue())


def test_closing_set_up_again():
    """An object taken off its page has its closing set up a second time (PdfPage.remove_obj), and so has one put on a page and taken off again."""
    doc = _doc()
    page = doc[0]
    page._detach_finalizer()
    page._attach_finalizer()
    assert page._finalizer.peek()[0] is page
    ob = next(iter(page.get_objects()))
    page.remove_obj(ob)
    assert ob._finalizer.alive
    page.insert_obj(ob)
    assert ob._finalizer is None
    page.remove_obj(ob)
    end = ob._finalizer
    assert end.alive
    del ob
    assert not end.alive
    page.close()
    doc.close()


def test_a_bitmap_keeps_its_memory():
    doc = _doc()
    bm = doc[0].render(scale=1)
    assert bm._obj is bm.buffer and bm._obj is not bm
    doc.close()


def test_twice_changes_nothing():
    importlib.reload(pdfium_fix)
    importlib.reload(pdfium_fix)
    doc = _doc()
    page = doc[0]
    end = page._finalizer
    assert page._obj is page and end.alive
    del page
    assert not end.alive
    doc.close()


def _outside(nodes):
    """Every node that runs as the file is imported: inside a try: or an if: too, but not in a function."""
    for n in nodes:
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            yield from _outside(ast.iter_child_nodes(n))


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


def test_every_file_that_uses_pdfium_imports_it():
    """In the function that imports pypdfium2, or at the file's top. The programs with threads, and the helpers of lib/pagework.py, import it as they start."""
    uses, without = [], []
    for d, sub, fs in os.walk(PIPE):
        sub[:] = [s for s in sub if s not in ('tests', '__pycache__', 'node_modules') and not s.startswith('.')]
        for f in (os.path.join(d, x) for x in fs if x.endswith('.py')):
            name = os.path.relpath(f, PIPE).replace(os.sep, '/')
            with open(f, encoding='utf-8') as h:
                tree = ast.parse(h.read())
            if name == 'lib/pdfium_fix.py':
                continue
            pkg = os.path.dirname(name).replace('/', '.')
            top = 'lib.pdfium_fix' in _imports(_outside(tree.body), pkg)
            if name in STARTS and not top:
                without.append(name)
            for scope in [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                got = _imports(_outside(tree.body) if scope is tree else ast.walk(scope), pkg)
                if not any(x.split('.')[0] == 'pypdfium2' for x in got):
                    continue
                uses.append(name)
                if not top and 'lib.pdfium_fix' not in got:
                    without.append(name)
    assert len(set(uses)) >= 25 and without == []
    with open(os.path.join(PIPE, 'lib', 'pagework.py'), encoding='utf-8') as h:
        tree = ast.parse(h.read())
    serve = next(n for n in tree.body if getattr(n, 'name', '') == '_serve')
    assert 'lib.pdfium_fix' in _imports(ast.walk(serve), 'lib')


STARTS = (
    'app.py',
    'intake.py',
    'audit.py',
    'apply.py',
    'verify.py',
    'scan.py',
    'review_ocr.py',
    'review_workorder.py',
    'suggest_ocr_lang.py',
    'review/server.py',
    'webapp/server.py',
)
