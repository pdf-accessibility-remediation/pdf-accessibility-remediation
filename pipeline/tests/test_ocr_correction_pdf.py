"""test_ocr_correction_pdf.py: docs/ocr-correction-test.pdf, the test page for corrected OCR text (#224).

    python -m pytest tests/test_ocr_correction_pdf.py -q

- The table in docs/review-ocr.md ("Testing on Windows") is the tool's list of words (tools/ocr_correction_test.py).
- The committed PDF gives each line's word, and not the printed one, in pdfplumber, in Chrome's engine and, on a Mac, in Preview's.
- The tool makes it again with today's code: the same words, no pixel change, nothing else changed, and the same bytes twice.
"""

import os, re, shutil, subprocess, sys
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(PIPE)
sys.path[:0] = [PIPE, os.path.join(PIPE, 'tools')]
import ocr_correction_test as T


def plumb(pdf):
    from lib import plumb_fix
    import pdfplumber

    with pdfplumber.open(pdf) as p:
        return '\n'.join(g.extract_text() for g in p.pages)


def chrome(pdf):
    import pypdfium2

    d = pypdfium2.PdfDocument(pdf)
    t = '\n'.join(d[i].get_textpage().get_text_range() for i in range(len(d)))
    d.close()
    return t


def preview(pdf):
    js = "ObjC.import('PDFKit'); function run(a){ return ObjC.unwrap($.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0])).string) }"
    r = subprocess.run(['osascript', '-l', 'JavaScript', '-e', js, pdf], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return r.stdout


def heard(text):
    """{line: what it says after "The word is"}, without spaces: a reader may leave out the one beside a Japanese word."""
    return {int(m[1]): re.sub(r'\s', '', m[2]) for m in re.finditer(r'(?m)^(\d+)\. The word is (.*?)\s*here\.', text)}


def expected(spoken):
    """spoken: the reader gives a line's spoken text. Without it, line 10 keeps the word the page shows."""
    return {
        n: T.AHEAD.get(n, '') + (printed if how == 'spoken' and not spoken else word)
        for n, _what, printed, word, how in T.CASES
    }


def check(pdf):
    assert heard(plumb(pdf)) == expected(False)
    assert heard(chrome(pdf)) == expected(True)


def test_the_manuals_table_is_the_tools_list():
    md = open(os.path.join(ROOT, 'docs', 'review-ocr.md'), encoding='utf-8').read()
    part = md[md.index('### Testing on Windows') : md.index('### Without a review session')]
    rows = [[c.strip() for c in ln.strip()[1:-1].split('|')] for ln in part.split('\n') if re.match(r'\| \d+ \|', ln)]
    rows = [r for r in rows if len(r) == 7]  # not the "Where to look" table's line 10
    assert [(int(r[0]), *r[1:4]) for r in rows] == [c[:4] for c in T.CASES]
    assert all(
        r[4:] == ['', '', ''] for r in rows
    )  # results go in the issue; the table stays empty for the next tester
    assert '](ocr-correction-test.pdf)' in part


def test_the_committed_pdf_gives_the_words_in_the_table():
    check(T.OUT)
    text = plumb(T.OUT)
    assert 'This is a test page. All of its text is made up.' in text and text.count('here.') == len(T.CASES)


@pytest.mark.skipif(
    sys.platform != 'darwin' or not shutil.which('osascript'), reason="Preview's engine is on a Mac only"
)
def test_the_committed_pdf_in_previews_engine():
    assert heard(preview(T.OUT)) == expected(False)


def test_the_tool_makes_it_again(tmp_path):
    made = []
    for k in 'ab':
        (tmp_path / k).mkdir()
        log, v = T.build(str(tmp_path / f'{k}.pdf'), str(tmp_path / k))
        made.append((tmp_path / f'{k}.pdf').read_bytes())
    assert made[0] == made[1]
    check(str(tmp_path / 'a.pdf'))
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and v['index']['dangling'] == 0
        and v['fonts']['unreadable'] == []
    )
    assert [
        (p['attached'], p['spans'], p['missed_in_gaps'], p['missed_off_print']) for p in log['ocr_corrections']['pages']
    ] == [(True, 1, 1, 1), (True, 0, 1, 1)]
    assert (log['ocr_words']['operators'], log['ocr_words']['rewritten']) == (2, 2)
