"""test_ocrcheck.py: OCRmyPDF's check of the PDF it wrote, at work beside intake's next steps (#227): intake.ocrmypdf_python, ocr_to, OcrCheck
and what main does with a check that fails. A made-up ocrmypdf stands in for the real one: no OCR, no Java, no book content.

    python -m pytest tests/test_ocrcheck.py -q
"""

import json, os, subprocess, sys, threading, time

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
import pikepdf
import pytest
import intake

HELPERS = """import os, sys, time
def check_pdf(path):
    if os.environ.get('FAKE_CHECK') == 'slow': open(os.environ['FAKE_STARTED'], 'w').write(str(os.getpid())); time.sleep(3600)
    if os.environ.get('FAKE_CHECK') == 'bad': print('error decoding stream data for object 7 0', file=sys.stderr); return False
    return path.read_bytes().startswith(b'%PDF')
"""
SCRIPT = """import os, shutil, sys
if '--version' in sys.argv: print('17.13.0'); sys.exit(0)
open(os.environ['FAKE_CALLS'], 'a').write(sys.argv[-1] + '\\n')
if os.environ.get('FAKE_OCR') == 'fails': print('no language data', file=sys.stderr); sys.exit(3)
with open(sys.argv[-2], 'rb') as f, (sys.stdout.buffer if sys.argv[-1] == '-' else open(sys.argv[-1], 'wb')) as out: shutil.copyfileobj(f, out)
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """An ocrmypdf on the PATH that copies its input. make(first line, with a check_pdf or without)"""
    lib = tmp_path / 'lib' / 'ocrmypdf'
    lib.mkdir(parents=True)
    (lib / '__init__.py').write_text('')
    (tmp_path / 'bin').mkdir()
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')
    monkeypatch.setenv('PYTHONPATH', str(tmp_path / 'lib'))
    monkeypatch.setenv('FAKE_CALLS', str(tmp_path / 'calls'))
    monkeypatch.setenv('FAKE_STARTED', str(tmp_path / 'started'))
    for k in ('FAKE_CHECK', 'FAKE_OCR'):
        monkeypatch.delenv(k, raising=False)

    def make(first=f'#!{sys.executable}', check=True, body=SCRIPT):
        (lib / 'helpers.py').write_text(HELPERS if check else '')
        exe = tmp_path / 'bin' / 'ocrmypdf'
        exe.write_text(f'{first}\n{body}')
        exe.chmod(0o755)

    make()
    return make


def calls(tmp_path):
    return (tmp_path / 'calls').read_text().split()


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def wait_for(true, seconds=20):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.02)
    return true()


def ocr(tmp_path, data=b'%PDF-1.7 a scan'):
    src, tmp = tmp_path / 'in.pdf', tmp_path / 'tmp'
    src.write_bytes(data)
    tmp.mkdir(exist_ok=True)
    out = tmp / 'ocr.pdf'
    return (*intake.ocr_to(['ocrmypdf', '--mode', 'skip', str(src), str(out)], str(tmp)), out)


@pytest.mark.parametrize(
    'first',
    [
        f'#!{sys.executable}',
        f'#! {sys.executable} -E',
        '#!/usr/bin/env thepython',
        '#!/usr/bin/env -S LANG=C thepython -E',
    ],
)
def test_the_python_is_read_from_the_first_line(tmp_path, fake, first):
    link = tmp_path / 'bin' / 'thepython'
    link.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    link.chmod(0o755)
    fake(first)
    assert intake.ocrmypdf_python() == (str(link) if 'bin/env ' in first else sys.executable)


@pytest.mark.parametrize(
    'first,check',
    [
        ('#!/bin/sh', True),
        ('#!/no/such/python', True),
        ('#!/usr/bin/env no-such-python', True),
        ('#!/usr/bin/env', True),
        ('#!', True),
        ('\x7fELF', True),
        (f'#!{sys.executable}', False),
    ],
)
def test_anything_else_leaves_the_check_to_ocrmypdf(tmp_path, fake, first, check):
    fake(first, check)
    assert intake.ocrmypdf_python() is None


def test_no_ocrmypdf_at_all(monkeypatch):
    monkeypatch.setattr(intake.shutil, 'which', lambda name: None)
    assert intake.ocrmypdf_python() is None


def test_without_its_check_ocrmypdf_writes_the_file_itself(tmp_path, fake):
    fake(check=False)
    r, check, out = ocr(tmp_path)
    assert (
        r.returncode == 0 and check is None and calls(tmp_path) == [str(out)] and out.read_bytes() == b'%PDF-1.7 a scan'
    )


def test_the_check_reads_a_copy_and_passes(tmp_path, fake):
    r, check, out = ocr(tmp_path)
    out.write_bytes(b'changed by the next step')
    assert (
        calls(tmp_path) == ['-']
        and r.returncode == 0
        and check.failed() == 0
        and (tmp_path / 'tmp' / 'ocr_check.pdf').read_bytes() == b'%PDF-1.7 a scan'
    )
    check.end()


def test_an_ordinary_copy_where_the_disk_makes_no_clones(tmp_path, monkeypatch):
    (tmp_path / 'a').write_bytes(b'x' * 100)
    monkeypatch.setattr(intake, 'run', lambda cmd, **k: subprocess.CompletedProcess(cmd, 64))
    intake.clone(str(tmp_path / 'a'), str(tmp_path / 'b'))

    def no_cp(cmd, **k):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(intake, 'run', no_cp)
    intake.clone(str(tmp_path / 'a'), str(tmp_path / 'c'))
    assert (tmp_path / 'b').read_bytes() == (tmp_path / 'c').read_bytes() == b'x' * 100


def test_a_failed_ocr_starts_no_check(tmp_path, fake, monkeypatch):
    monkeypatch.setenv('FAKE_OCR', 'fails')
    r, check, _ = ocr(tmp_path)
    assert (
        (r.returncode, check) == (3, None)
        and 'no language data' in r.stderr
        and not (tmp_path / 'tmp' / 'ocr_check.pdf').exists()
    )


def test_a_check_that_fails_says_why(tmp_path, fake, monkeypatch):
    monkeypatch.setenv('FAKE_CHECK', 'bad')
    _, check, _ = ocr(tmp_path)
    assert check.failed() == intake.OCR_CHECK_BAD and 'object 7 0' in check.said()
    check.end()


def test_the_check_can_be_ended_early(tmp_path, fake, monkeypatch):
    monkeypatch.setenv('FAKE_CHECK', 'slow')
    _, check, _ = ocr(tmp_path)
    assert wait_for(lambda: (tmp_path / 'started').exists()) and check.failed(wait=False) is None
    check.end()
    assert check.p.returncode is not None and not alive(check.p.pid)
    check.end()


def test_the_check_ends_when_intake_is_killed(tmp_path, fake, monkeypatch):
    monkeypatch.setenv('FAKE_CHECK', 'slow')
    (tmp_path / 'in.pdf').write_bytes(b'%PDF')
    (tmp_path / 'tmp').mkdir()
    code = f'import sys, time; sys.path.insert(0, {PIPE!r}); import intake; intake.ocr_to(["ocrmypdf", {str(tmp_path / "in.pdf")!r}, {str(tmp_path / "tmp/ocr.pdf")!r}], {str(tmp_path / "tmp")!r}); time.sleep(3600)'
    p = subprocess.Popen([sys.executable, '-c', code])
    assert wait_for(lambda: (tmp_path / 'started').exists() and (tmp_path / 'started').read_text())
    pid = int((tmp_path / 'started').read_text())
    assert alive(pid)
    p.kill()
    p.wait()
    assert wait_for(lambda: not alive(pid))


@pytest.mark.parametrize('what', ['clone', 'Popen'])
def test_a_check_that_cannot_be_started_leaves_it_to_ocrmypdf(tmp_path, fake, monkeypatch, capsys, what):
    """No room for the copy, or no new process: OCRmyPDF runs once more, writes the file and checks it itself."""
    real = subprocess.Popen

    def full(src, dst):
        open(dst, 'wb').write(b'a part')
        raise OSError(28, 'No space left on device')

    def none(cmd, *a, **k):
        if intake.OCR_CHECK in cmd:
            raise BlockingIOError(35, 'Resource temporarily unavailable')
        return real(cmd, *a, **k)

    if what == 'clone':
        monkeypatch.setattr(intake, 'clone', full)
    else:
        monkeypatch.setattr(intake.subprocess, 'Popen', none)
    r, check, out = ocr(tmp_path)
    assert (
        r.returncode == 0
        and check is None
        and calls(tmp_path) == ['-', str(out)]
        and out.read_bytes() == b'%PDF-1.7 a scan'
    )
    assert not (tmp_path / 'tmp' / 'ocr_check.pdf').exists() and 'could not be started' in capsys.readouterr().err


@pytest.mark.serial  # it checks child processes of its own pytest process with pgrep
def test_the_check_is_never_taken_for_the_auto_tagger(tmp_path, fake, monkeypatch):
    """The auto-tagger's watcher records intake's child processes in the slot file, and looks less often once it has one: not the check."""
    monkeypatch.setenv('FAKE_CHECK', 'slow')
    monkeypatch.setattr(intake, 'WATCH_SLOW', 60)
    monkeypatch.setattr(intake, 'TAGGER_LOCKS', str(tmp_path / 'slots'))
    monkeypatch.setattr(intake, 'TAGGER_SLOTS', 1)
    _, check, _ = ocr(tmp_path)
    looks, real, slot = [], intake.subprocess.run, tmp_path / 'slots' / 'slot0.lock'
    monkeypatch.setattr(
        intake.subprocess,
        'run',
        lambda cmd, *a, **k: (looks.append(1) if cmd[0] == 'pgrep' else None, real(cmd, *a, **k))[1],
    )
    with intake.tagger_slot() as s:
        stop = threading.Event()
        w = threading.Thread(target=intake._tagger_children, args=(stop, s), daemon=True)
        w.start()
        kid = None
        try:
            assert wait_for(lambda: len(looks) >= 3) and slot.read_text() == ''  # only the check is at work
            kid = subprocess.Popen(['sleep', '60'])
            assert wait_for(lambda: slot.read_text() == f'{kid.pid} sleep\n')
        finally:
            stop.set()
            w.join(3)
            check.end()
            if kid:
                kid.kill()
                kid.wait()
    assert check.p.pid not in intake.NOT_TAGGER


# ------------------------------------------------------------------ in intake's main
def scan(path):
    pdf = pikepdf.new()
    pg = pdf.add_blank_page(page_size=(612, 792))
    im = pdf.make_stream(
        b'\xff' * 100,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=10,
        Height=10,
        ColorSpace=pikepdf.Name.DeviceGray,
        BitsPerComponent=8,
    )
    pg.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=im))
    pg.obj.Contents = pdf.make_stream(b'q 612 0 0 792 0 0 cm /Im0 Do Q')
    pdf.save(path)


@pytest.fixture
def book(tmp_path, fake, monkeypatch):
    """main on one blank scanned page, with everything else that needs a tool made up. The tagger copies its input, unless `tagger` says otherwise."""
    scan(tmp_path / 'scan.pdf')
    at = {}
    monkeypatch.setattr(
        intake,
        'tool_versions',
        lambda: {
            'tesseract': '5.5',
            'tesseract_langs': ['eng', 'osd'],
            'ocrmypdf': '17.13.0',
            'java': 21,
            'opendataloader_pdf': '2',
        },
    )
    monkeypatch.setattr(intake, 'read_each', lambda pages, img_of, read, n: (x for x in ()))
    monkeypatch.setattr(intake, 'four_ways', lambda *a: {})

    def tagger(cur, d, *a):
        at['tagging'] = True
        if at.get('raises'):
            raise RuntimeError('a later step')
        return os.path.join(d, 'none.pdf'), {'step': 'autotag', 'error': 'made up'}, False

    monkeypatch.setattr(intake, 'run_tagger', tagger)
    for k in ('OCR_LANG', 'FORCE_OCR', 'REOCR', 'REOCR_PAGES', 'KEEP_CJK_PAGES'):
        monkeypatch.delenv(k, raising=False)

    def go(**k):
        at.update(k)
        out = tmp_path / 'out'
        monkeypatch.setattr(sys, 'argv', ['intake.py', str(tmp_path / 'scan.pdf'), str(out)])
        try:
            code = intake.main()
        finally:
            at['left'] = [n for n in os.listdir(out) if n.startswith('intake_')]
        return code, json.loads((out / 'intake.json').read_text()), at

    return go


@pytest.mark.parametrize('raises', [False, True])
def test_a_failed_check_stops_the_book_before_any_later_reason(tmp_path, book, monkeypatch, raises):
    monkeypatch.setenv('FAKE_CHECK', 'bad')
    code, rec, at = book(raises=raises)
    (step,) = [s for s in rec['steps'] if s['step'] == 'ocr']
    assert (
        code == 1
        and rec['status'] == 'failed'
        and rec['summary'] == 'OCRmyPDF failed (exit 4, its check of the PDF it wrote): see intake.json'
    )
    assert (
        step['exit'] == 4
        and 'object 7 0' in step['log_tail']
        and not at['left']
        and not (tmp_path / 'out' / 'intake.pdf').exists()
    )


def test_a_check_that_passes_changes_nothing(book):
    code, rec, at = book()
    (step,) = [s for s in rec['steps'] if s['step'] == 'ocr']
    assert (
        code == 1
        and rec['summary'] == 'auto-tagging failed: made up'
        and step['exit'] == 0
        and step['command'].endswith(' <in> <out>')
        and at['tagging']
        and not at['left']
    )


def test_an_error_in_a_later_step_waits_for_the_check_and_is_raised(tmp_path, book):
    with pytest.raises(RuntimeError, match='a later step'):
        book(raises=True)
    assert not [n for n in os.listdir(tmp_path / 'out') if n.startswith('intake_')]


def test_an_interrupted_intake_ends_the_check(tmp_path, book, monkeypatch):
    monkeypatch.setenv('FAKE_CHECK', 'slow')
    pid = []

    def interrupted(*a):
        assert wait_for(lambda: (tmp_path / 'started').exists() and (tmp_path / 'started').read_text())
        pid.append(int((tmp_path / 'started').read_text()))
        raise KeyboardInterrupt

    monkeypatch.setattr(intake, 'run_tagger', interrupted)
    with pytest.raises(KeyboardInterrupt):
        book()
    assert not alive(pid[0]) and not [n for n in os.listdir(tmp_path / 'out') if n.startswith('intake_')]
