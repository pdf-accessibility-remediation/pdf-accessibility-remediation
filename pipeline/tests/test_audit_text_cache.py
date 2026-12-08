"""test_audit_text_cache.py: audit.py works out each element's text once (#220, Decision 7b) and writes the same files as
when it worked the text out on every call.

    python -m pytest tests/test_audit_text_cache.py -q

- The cache's premise, read from audit.py's own code: the characters by run (`mc_chars`) are filled before the tree walk
  and never written after; an element's runs and kids are set by the walk alone.
- The same audit with the uncached `text_of` (a copy of audit.py, in memory, written to a temporary folder) gives
  byte-identical files on a synthetic tagged PDF with headings, paragraphs and repeated text.
"""
import filecmp, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHED = re.compile(r"_TEXT = \{\}.*?return h\[1\][^\n]*\n", re.S)


def source():
    with open(os.path.join(PIPE, 'audit.py'), encoding='utf-8') as f:
        return f.read()


def test_the_cache_premise_holds_in_audits_code():
    src = source()
    assert len(CACHED.findall(src)) == 1, 'text_of is cached once'
    walk = src.index('# ---- walk the tree once')
    pos = 0; fills = []
    for line in src.splitlines(keepends=True):              # a line that writes mc_chars: its fill, or anything else
        if 'mc_chars' in line and re.search(r"mc_chars\[.*\]\.append\(|mc_chars\[.*\]\s*=(?!=)|mc_chars\.(setdefault|update|pop|clear)\(", line):
            fills.append(pos)
        pos += len(line)
    assert fills and all(f < walk for f in fills), 'mc_chars is filled before the walk only'
    writes = [m.group(0) for m in re.finditer(r"\[['\"](mcids|kids)['\"]\]\s*(\.\s*(append|extend|insert|remove|pop|clear|sort)|[+\-]?=(?!=))", src)]
    assert writes == ["['kids'].append"], writes     # the walk's own `info[par.objgen]['kids'].append(e)`


def test_cached_and_uncached_audits_write_the_same_files(tmp_path):
    runs = [{'text': 'Chapter One', 'tag': 'H1'}, {'text': 'A first paragraph of plain English text.'},
            {'text': 'A first paragraph of plain English text.'}, {'text': 'Section', 'tag': 'H2'},
            {'text': 'The temple word mappo and the name Onjoji appear here.'}, {'text': 'Chapter Two', 'tag': 'H1'},
            {'text': 'Closing words of the book.'}]
    pdf = langpdf.build(str(tmp_path / 'b.pdf'), runs, step=30)
    plain = tmp_path / 'plain'; plain.mkdir()
    (plain / 'audit.py').write_text(CACHED.sub('def text_of(e): return GT(_chars(e))\n', source()), encoding='utf-8')
    env = {**os.environ, 'VERAPDF': 'off', 'PYTHONPATH': PIPE}
    outs = {}
    for name, script in (('cached', os.path.join(PIPE, 'audit.py')), ('plain', str(plain / 'audit.py'))):
        outs[name] = tmp_path / f'out_{name}'
        r = subprocess.run([sys.executable, script, pdf, str(outs[name])], env=env, capture_output=True, text=True, cwd=PIPE)
        assert r.returncode == 0, r.stderr[-800:]
    a, b = outs['cached'], outs['plain']
    files = sorted(os.path.relpath(os.path.join(d, f), a) for d, _, fs in os.walk(a) for f in fs)
    assert 'digest.json' in files and files == sorted(os.path.relpath(os.path.join(d, f), b) for d, _, fs in os.walk(b) for f in fs)
    for f in files:
        assert filecmp.cmp(a / f, b / f, shallow=False), f
