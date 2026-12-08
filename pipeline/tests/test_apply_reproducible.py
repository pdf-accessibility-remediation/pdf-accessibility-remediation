"""#220 (Patrick's decision on 05's one difference): apply.py's output is byte-reproducible. The same input gives the same
bytes, with no SOURCE_DATE_EPOCH: the blank TrueType font of fix_ocr_fonts (_blank_truetype) carries fixed head dates,
not the clock's, and the PDF's /ID is made from its content (deterministic_id), not from the time of the save."""
import ast, hashlib, io, os, pathlib, sys, time
import pytest
from fontTools.ttLib import TTFont

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_synthetic import figure_pdf  # noqa: E402
from test_apply_trial import apply  # noqa: E402

def _blank_truetype():
    """apply.py's _blank_truetype, taken from its source (apply.py is a script: importing it would run it)."""
    src = pathlib.Path(PIPE, 'apply.py').read_text(encoding='utf-8')
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == '_blank_truetype')
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), 'apply.py', 'exec'), ns)
    return ns['_blank_truetype']

def test_the_blank_font_is_the_same_bytes_whatever_the_clock(monkeypatch):
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    make = _blank_truetype()
    a = make([500, 250, 1000])
    real = time.time
    monkeypatch.setattr(time, 'time', lambda: real() + 10 ** 7)      # about four months later
    b = make([500, 250, 1000])
    assert a == b
    head = TTFont(io.BytesIO(a))['head']
    assert head.created == head.modified == 0x7C259DC0               # 1970-01-01 in the font's 1904-based seconds: fixed, not the clock

def test_two_applies_of_the_same_input_give_the_same_bytes(tmp_path, monkeypatch):
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    src = figure_pdf(tmp_path / 'book.pdf')
    sha = hashlib.sha256(pathlib.Path(src).read_bytes()).hexdigest()
    wo = {'schema': 'workorder/0.1', 'source': {'sha256': sha}, 'alt': [{'obj': '16 0', 'alt': 'A blue box'}]}
    out = []
    for k in (1, 2):
        r, log = apply(src, wo, str(tmp_path / f'out{k}.pdf'), check=False)
        assert r.returncode == 0, r.stderr[-2000:]
        out.append(hashlib.sha256((tmp_path / f'out{k}.pdf').read_bytes()).hexdigest())
        if k == 1: time.sleep(1.1)                                     # qpdf's clock-made /ID would differ by now
    assert out[0] == out[1]
