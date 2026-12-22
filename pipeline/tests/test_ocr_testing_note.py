"""#224: "Correct the Text" and "Edit the Correction" no longer carry the note "(In testing, not a fully working feature yet)"
(#223 07), on the review page's "OCR Text" section and on the OCR-only page (review/page.html's fixBlock draws both, the mode
read from OCR_ONLY): the button is described by its page's heading alone."""
import os, re, subprocess
import pytest
from test_dates import js_file_cmd, js_runner

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def fix_block(tmp_path, ocr_only, corrected):
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f: t = f.read()
    a = t.index('function fixBlock(p) {'); b = t.index('\nfunction ocrCard(p)', a)
    stubs = ('const OCR_ONLY = %s, OCR = {current: null}, ocrEdits = {};\n'
             'const esc = s => String(s), tc = s => s, fmtDay = s => s, ocrLang = () => "", fixState = () => "";\n'
             'const fixOf = n => %s;\n') % ('true' if ocr_only else 'false',
                                           '({text: "x", reviewer: "Kim", date: "2026-12-13"})' if corrected else 'null')
    code = stubs + t[a:b] + '\n(typeof print === "function" ? print : console.log)(fixBlock({page: 7}));'
    cmd = js_file_cmd(code, tmp_path)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout

@pytest.mark.skipif(js_runner() is None, reason='no JavaScript engine (node or jsc) runs here')
@pytest.mark.parametrize('ocr_only', [False, True])
@pytest.mark.parametrize('corrected, label', [(False, 'Correct the Text'), (True, 'Edit the Correction')])
def test_the_button_carries_no_testing_note(tmp_path, ocr_only, corrected, label):
    h = fix_block(tmp_path, ocr_only, corrected)
    m = re.search(r'<button type="button" class="ocr-edit" data-page="7" aria-describedby="([^"]+)">([^<]+)</button>', h)
    assert m and m.group(2) == label                                     # the button's name is unchanged
    assert m.group(1) == 'ocr-page-7-h' and 'testing' not in h.lower()
