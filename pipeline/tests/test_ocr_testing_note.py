"""#224: "Correct the text" and "Edit the correction" carry the note "Available for use — still in testing" (Patrick's words, 2026-12-24;
the older "(In testing, not a fully working feature yet)" went in #223 07), on the review page's "OCR Text" section and on the
OCR-only page (review/page.html's fixNote draws it for both, the mode read from OCR_ONLY), after the button and in the open box.
The note is plain text, not part of the button's name. The "i" after it opens "Details", with the pop-up "Languages" has; what a
person must act on stays in view in the box."""

import json, os, re, subprocess
import pytest
from test_dates import js_file_cmd, js_runner

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTE = 'Available for use — still in testing'
I = '<button type="button" class="lang-i" data-lang="info" aria-label="About correcting the text" aria-expanded="false" aria-controls="ocr-pop-7">'
POP = re.compile('<div class="lang-pop" id="ocr-pop-7" hidden>(.*?)</div>', re.S)
pytestmark = pytest.mark.skipif(js_runner() is None, reason='no JavaScript engine (node or jsc) runs here')


def fix_block(tmp_path, ocr_only, corrected, is_open=False, verdict=False):
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f:
        t = f.read()
    a = t.index('function fixNote(p) {')
    b = t.index('\nfunction ocrCard(p)', a)
    c = t.index('function infoPop(id, name, lines) {')
    d = t.index('\n}\n', c) + 3  # the one "Languages" uses
    stubs = (
        'const OCR_ONLY = %s, OCR_FIXED = {}, OCR = {current: %s, limits: {text: 9}}, ocrEdits = %s;\n'
        'const esc = s => String(s), tc = s => s, fmtDay = s => s, ocrLang = () => "", fixState = () => "", fixRedo = () => "", fixFrom = () => "What the box starts from.";\n'
        'const approvalOn = n => !!OCR.current;\n'
        'const fixOf = n => %s;\n'
    ) % (
        'true' if ocr_only else 'false',
        '{verdict: "approved"}' if verdict else 'null',
        '{7: {text: "x", start: "x"}}' if is_open else '{}',
        '({text: "x", reviewer: "Kim", date: "2026-12-13"})' if corrected else 'null',
    )
    code = (
        stubs
        + t[c:d]
        + t[a:b]
        + '\n(typeof print === "function" ? print : console.log)(fixEditor({page: 7}) + fixBlock({page: 7}));'
    )
    cmd = js_file_cmd(code, tmp_path)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout


@pytest.mark.parametrize('ocr_only', [False, True])
@pytest.mark.parametrize('corrected, label', [(False, 'Correct the text'), (True, 'Edit the correction')])
def test_the_note_stands_after_the_button_and_is_not_its_name(tmp_path, ocr_only, corrected, label):
    h = fix_block(tmp_path, ocr_only, corrected)
    m = re.search(
        r'<button type="button" class="ocr-edit" data-page="7" aria-describedby="([^"]+)">([^<]+)</button><span class="ocr-note"><span class="ctx" id="ocr-note-7">([^<]+)</span>',
        h,
    )
    assert m and m.group(2) == label and m.group(3) == NOTE  # the button's name is unchanged
    assert m.group(1) == 'ocr-page-7-h' and h.lower().count('testing') == 1
    assert h.count(I) == 1 and h.index('</button>', m.start()) < h.index(
        I
    )  # the "i" is a button of its own, with its own name


@pytest.mark.parametrize(
    'ocr_only, last',
    [
        (
            False,
            'If your correction adds words in another language, they are listed as soon as you select "Save correction", in this same review: under "Languages", '
            'in "Found in OCR Corrections". Choose their language there before you select "Finish review".',
        ),
        (
            True,
            'If your correction adds words in another language, they are listed when this book\'s review page is next opened: under "Languages", '
            'in "Found in OCR Corrections". Choose their language there before you select "Finish review".',
        ),
    ],
)
@pytest.mark.parametrize('is_open', [False, True])
def test_details_holds_the_explanation(tmp_path, ocr_only, last, is_open):
    pop = POP.search(fix_block(tmp_path, ocr_only, False, is_open))
    assert re.findall('<p>(.*?)</p>', pop.group(1)) == [
        "Your words take the place of the OCR's in the PDF's text, so search, copied text and screen readers that read that text use them. The page image stays as it is.",
        "Tested: Chrome's reader, macOS Preview and Adobe Acrobat on macOS. Not yet tested: NVDA, JAWS and Adobe Acrobat on Windows.",
        'A word the OCR missed is written where it is printed when the OCR left room for it, otherwise with the word before it.',
        last,
    ]


@pytest.mark.parametrize('ocr_only', [False, True])
@pytest.mark.parametrize('verdict', [False, True])
def test_the_open_box_keeps_what_a_person_must_act_on_in_view(tmp_path, ocr_only, verdict):
    h = fix_block(tmp_path, ocr_only, False, is_open=True, verdict=verdict)
    seen = POP.sub('', h)  # what shows without the "i"
    assert (
        'Type the words as the page image prints them, and keep the order they have in this box, even where the page shows another.'
        in seen
    )
    assert (
        'What the box starts from.' in seen and ('ends the approval of this page' in seen) == verdict and NOTE in seen
    )
    assert 'aria-describedby="ocrFix-7-help ocr-note-7"' in h and h.count(I) == 1 and 'class="ocr-edit"' not in h


def test_the_i_works_as_the_one_in_languages():
    """One pop-up for both sections: the same markup, the same click, hover and Escape handling."""
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f:
        t = f.read()
    assert "infoPop('lang-pop-' + " in t and "infoPop('ocr-pop-' + " in t and t.count('function langPopOpen(') == 1
    assert 'if (infoClick(e, b)) return;' in t and "ocrBox.addEventListener('click', e => infoClick(" in t
    assert (
        '.card:not([data-status]):not(.ocr-card) { opacity: .92; }' in t
    )  # a faded card draws its pop-up under the next one


def test_the_open_box_stands_beside_the_page_image(tmp_path):
    """#227 (audit, 7): the box stood under the image, so a person scrolled between the scan and the text for every word."""
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f:
        t = f.read()
    a = t.index('function fixNote(p) {')
    b = t.index('// #227: the text the finished PDF holds on a page', a)
    c = t.index('function infoPop(id, name, lines) {')
    d = t.index('\n}\n', c) + 3
    code = (
        'const OCR_ONLY = false, OCR_FIXED = {}, OCR_TEXT = {7: "tbe garden"}, OCR = {limits: {text: 9}}, ocrEdits = {};\n'
        'const esc = s => String(s), tc = s => s, upper = s => s, ocrLang = () => "", fixFrom = () => "", fixOf = () => null, approvalOn = () => false, scanned = () => "<img>", ocrFin = () => "", ocrLab = () => "Text in the PDF", ocrSince = () => "";\n'
        + t[c:d]
        + t[a:b]
        + '\nconst out = [ocrCard({page: 7})]; ocrEdits[7] = {text: "x"}; out.push(ocrCard({page: 7}));\n(typeof print === "function" ? print : console.log)(JSON.stringify(out));'
    )
    shut, opened = json.loads(
        subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=60, check=True).stdout
    )
    pair = opened[opened.index('<div class="ocr-pair">') : opened.index('<div class="ocr-since">')]
    assert re.search(
        r'<div class="ocr-pair"><div><img></div><div><div class="ocr-editor"><label for="ocrFix-7">', pair
    ) and pair.index('</textarea>') < pair.index('>Save correction<') < pair.index('id="ocrFixMsg-7"') < pair.index(
        'id="ocrFix-7-help"'
    )
    assert re.search(
        r'<details class="ocr-was"><summary>Text Before This Correction</summary><div>.*<pre class="ocrtext" data-page="7">tbe garden</pre></div></details>',
        pair,
    )
    assert (
        'fixing' in opened
        and 'fixing' not in shut
        and 'textarea' not in shut
        and shut.count('id="ocrFixMsg-7"') == opened.count('id="ocrFixMsg-7"') == 1
    )
