"""#224: "Correct the Text" and "Edit the Correction" carry the note "Available for use — still in testing" (Patrick's words, 2026-12-24;
the older "(In testing, not a fully working feature yet)" went in #223 07), on the review page's "OCR Text" section and on the
OCR-only page (review/page.html's fixBlock draws both, the mode read from OCR_ONLY). The note is plain text after the button,
not part of its name; the open box says what is tested and what is not yet."""
import os, re, subprocess
import pytest
from test_dates import js_file_cmd, js_runner

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTE = 'Available for use — still in testing'
pytestmark = pytest.mark.skipif(js_runner() is None, reason='no JavaScript engine (node or jsc) runs here')

def fix_block(tmp_path, ocr_only, corrected, is_open=False):
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f: t = f.read()
    a = t.index('function fixBlock(p) {'); b = t.index('\nfunction ocrCard(p)', a)
    stubs = ('const OCR_ONLY = %s, OCR = {current: null, limits: {text: 9}}, ocrEdits = %s;\n'
             'const esc = s => String(s), tc = s => s, fmtDay = s => s, ocrLang = () => "", fixState = () => "", fixFrom = () => "";\n'
             'const fixOf = n => %s;\n') % ('true' if ocr_only else 'false', '{7: {text: "x", start: "x"}}' if is_open else '{}',
                                           '({text: "x", reviewer: "Kim", date: "2026-12-13"})' if corrected else 'null')
    code = stubs + t[a:b] + '\n(typeof print === "function" ? print : console.log)(fixBlock({page: 7}));'
    cmd = js_file_cmd(code, tmp_path)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout

@pytest.mark.parametrize('ocr_only', [False, True])
@pytest.mark.parametrize('corrected, label', [(False, 'Correct the Text'), (True, 'Edit the Correction')])
def test_the_note_stands_after_the_button_and_is_not_its_name(tmp_path, ocr_only, corrected, label):
    h = fix_block(tmp_path, ocr_only, corrected)
    m = re.search(r'<button type="button" class="ocr-edit" data-page="7" aria-describedby="([^"]+)">([^<]+)</button><span class="ctx">([^<]+)</span>', h)
    assert m and m.group(2) == label and m.group(3) == NOTE              # the button's name is unchanged
    assert m.group(1) == 'ocr-page-7-h' and h.lower().count('testing') == 1

@pytest.mark.parametrize('ocr_only', [False, True])
def test_the_open_box_says_what_is_tested_and_what_is_not_yet(tmp_path, ocr_only):
    h = fix_block(tmp_path, ocr_only, False, is_open=True)
    assert (f'<b>{NOTE}:</b> Chrome\'s reader, macOS Preview and Adobe Acrobat on macOS are tested; NVDA, JAWS and Adobe Acrobat on Windows '
            'are not yet tested. ') in h and 'class="ocr-edit"' not in h
