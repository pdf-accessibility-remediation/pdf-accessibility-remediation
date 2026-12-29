"""test_ocr_pages_field.py: the "Pages" field of the review page's "OCR Text" section (#227): how the typed pages are read, the line under the
field with the printed page numbers, the tick "Approve every page. I compared …" and the lines of the current verdict. The page's own functions
run through node or macOS's jsc, as in test_ocr_staff_words.py. Invented names only.

    python -m pytest tests/test_ocr_pages_field.py -q
"""

import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from test_ocr_staff_words import PAGE, func, js, line  # noqa: E402
from lib import ocrpages as OP  # noqa: E402

WORDS = PAGE[PAGE.index('const verdictWho = ') : PAGE.index('const verdictName = ')]
HEAD = 'const esc = s => String(s), VERDICT_LABEL = {approved: "Approved", "not approved": "Not Approved", "sent to a language reader": "Sent to a Language Reader"}, fmtDay = v => "DAY " + v; let DATA = {};\n'

TYPED = ['', '  ', '1-5, 9', '3', '1–2', '１-２', 'abc', '8-6', 'i-v', '2,2,1', '1 - 3']


def test_the_field_is_read_as_the_server_reads_it(tmp_path):
    got = js(
        HEAD + 'let OCR = {};\n' + WORDS,
        [f'(s => s && [...s].sort((a, b) => a - b))(pageSet({json.dumps(t)}))' for t in TYPED],
        tmp_path,
    )
    assert (
        got == [None if OP.listed(t) is None else sorted(OP.listed(t)) for t in TYPED]
        and got[0] is None
        and got[6] == []
    )


def test_the_printed_number_is_added_where_it_differs(tmp_path):
    got = js(
        HEAD + 'let OCR = {labels: {6: "iv", 7: "v", 8: "vi", 12: "2"}};\n' + WORDS,
        [
            'pageSpanPrinted([6, 7, 8])',
            'pageSpanPrinted([6])',
            'pageSpanPrinted([1, 2, 12])',
            '(OCR = {labels: {1: "i", 2: "ii", 3: "1", 4: "2"}}, pageSpanPrinted([1, 2, 3, 4]))',
            '(OCR = {}, pageSpanPrinted([1, 2, 4]))',
        ],
        tmp_path,
    )
    assert got == [
        '6-8 (printed iv-vi)',
        '6 (printed iv)',
        '1-2, 12 (printed 2)',
        '1-4 (printed i-ii, 1-2)',
        '1-2, 4',
    ]  # a book that starts to count anew: never "printed i-2"


def test_the_number_the_page_prints_stands_before_the_pdfs_own_label(tmp_path):
    got = js(
        HEAD + 'let OCR = {labels: {6: "6a", 7: "7a"}}; DATA = {label_says: {6: "iv", 9: "vii"}};\n' + WORDS,
        ['pageSpanPrinted([6])', 'pageSpanPrinted([7])', 'pageSpanPrinted([9])', '(DATA = {}, pageSpanPrinted([6]))'],
        tmp_path,
    )
    assert got == ['6 (printed iv)', '7 (printed 7a)', '9 (printed vii)', '6 (printed 6a)']


DOM = """let OCR = {requires: [1, 2, 3, 4], stands: [4], labels: {2: "ii"}}, V = "approved"; const at = {}, DRAFTS = () => [], draftPick = {}, draftKey = d => d.page, readsLabel = () => "";
for (const k of ["ocrPagesSaid", "ocrPagesIn", "ocrEvery", "ocrEveryRow", "ocrReadsRow", "ocrEveryWords", "ocrReadsName"]) at[k] = {dataset: {}, value: "", checked: false, hidden: true, textContent: "", innerHTML: ""};
const document = {getElementById: k => at[k]}, formVerdict = () => V;
const type = (s, v) => { at.ocrPagesIn.value = s; if (v) V = v; ocrPagesTell(); return [at.ocrEveryRow.hidden, at.ocrEvery.checked, at.ocrEveryWords.textContent, at.ocrPagesSaid.innerHTML]; }, tick = () => { at.ocrEvery.checked = true; };
"""


def test_the_tick_names_the_pages_and_goes_when_they_change(tmp_path):
    every = next(x for x in PAGE.splitlines() if 'everyPage = ' in x)
    code = (
        HEAD
        + DOM
        + WORDS
        + '\n'
        + every
        + '\n'
        + line('const formPages = ')
        + '\n'
        + line('let ocrEveryFor = ')
        + '\n'
        + func('ocrPagesTell')
    )
    empty, two, same, more, sent, back, bad = js(
        code,
        [
            'type("")',
            'type("1-2")',
            '(tick(), type(" 1 - 2 "))',
            'type("1-3")',
            '(tick(), type("1-3", "not approved"))',
            'type("1-3", "approved")',
            'type("abc")',
        ],
        tmp_path,
    )
    assert empty[0] is True and empty[3] == 'This approves every page.'
    assert (
        two[:3] == [False, False, 'Approve every page. I compared PDF 1-2.']
        and two[3]
        == 'This approves PDF 1-2 (printed 1, ii) only. PDF 4 stays approved. <b>PDF 3 will still require approval.</b>'
    )
    assert (
        same[:2] == [False, True] and same[3] == 'This approves every page.'
    )  # the same pages, typed otherwise: the tick stays
    assert more[:3] == [False, False, 'Approve every page. I compared PDF 1-3.'] and more[3].endswith(
        'Every page that requires approval then has it.'
    )
    assert (
        sent[:2] == [True, False] and sent[3].startswith('This verdict is for PDF 1-3') and back[1] is False
    )  # another verdict takes it away too, for good
    assert bad[0] is True and bad[3] == ''


def test_the_current_verdict_has_a_line_for_each_part(tmp_path):
    kim, lee = (
        {'verdict': v, 'reviewer': w, 'date': '1', 'reason': r}
        for v, w, r in (('approved', 'Kim', ''), ('not approved', 'Lee', 'garbled'))
    )
    cur = {**lee, 'pages': '9', 'earlier': [{**kim, 'pages': '1-5'}]}
    ocr = {
        'current': cur,
        'pages': [],
        'open_name': 'Not Completed',
        'missing': ['PDF 6-8, 10-16 still require approval.'],
        'lines': [
            {'pages': '1-5', 'verdict': kim},
            {'pages': '6-8, 10-16', 'verdict': None},
            {'pages': '9', 'verdict': lee},
        ],
    }
    (said,) = js(
        HEAD + f'let OCR = {json.dumps(ocr)};\n' + WORDS + '\n' + func('verdictLine'),
        ['verdictLine(OCR.current)'],
        tmp_path,
    )
    for t in (
        '<li><b>PDF 1-5:</b> Approved by Kim on DAY 1</li>',
        '<li><b>PDF 6-8, 10-16:</b> Not Reviewed</li>',
        '<li><b>PDF 9:</b> Not Approved by Lee on DAY 1: garbled</li>',
        '<b>Not Completed:</b>',
    ):
        assert t in said, t
    assert 'Not complete yet' not in PAGE
