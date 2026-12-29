"""test_ocr_text_display.py: what the review page shows beside an OCR verdict (#227): the words an AI reading replaced (OCR.cjk_removed), an approval
that ended because other text was attached (OCR.approval_ended), and the text the finished PDF holds (b.finished). All of it is for inspection
only: nothing can be selected and nothing is sent. The page's own functions run through node or macOS's jsc, as in test_review_views.py.

    python -m pytest tests/test_ocr_text_display.py -q
"""

import os, re, json, subprocess
import pytest
from test_dates import js_runner, js_file_cmd
from lib import cjkocr

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8').read()
PART = PAGE[PAGE.index('const REMOVED_WHY = ') : PAGE.index('// #227: findings for a person, every page listed')]
FIN = PAGE[
    PAGE.index('function ocrFin(n)') : PAGE.index(
        '// the cards: the listed pages, then any other page with a correction'
    )
]


def run(ocr, calls, folder):
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    line = lambda s: next(x for x in PAGE.splitlines() if x.startswith(s))
    code = (
        'const DATA = {}, OCR = '
        + json.dumps(ocr)
        + ', OCR_TEXT = {7: "came with the page"}, OCR_FLOW = {}, OCR_FROM = {}, OCR_FIN = {}, OCR_FIXED = {}, OCR_SINCE = {};\n'
        + '\n'.join(
            line(s)
            for s in (
                'const esc = ',
                'const png = ',
                'const plural = ',
                'function fmtN(',
                'function printedNo(',
                'function pdfPage(',
                'const ocrLang = ',
                'function opens(',
                'const scanned = ',
            )
        )
        + "\nconst tc = s => s, box = () => '', fmtDay = v => 'DAY ' + v, verdictText = v => v ? 'VERDICT ' + v.verdict : 'Not Reviewed';\n"
        + PART
        + FIN
        + '\n(typeof print === "function" ? print : console.log)(JSON.stringify(['
        + ', '.join(calls)
        + ']));'
    )
    out = subprocess.run(js_file_cmd(code, folder), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


W = lambda w, by='', why='replaced', **k: {'word': w, 'by': by, 'line': w + ' in its line', 'why': why, **k}
OCR = lambda **k: {
    'lang': 'zh',
    'pages': [{'page': 12}],
    'current': None,
    'reset': None,
    'cjk_removed_from': 'result',
    **k,
}


def test_words_an_ai_reading_replaced_are_listed_whole_with_possible_print_first(tmp_path):
    ws = [W(f'zz{i}', '山') for i in range(130)] + [
        W('Veltrin', '門', name=True),
        W('<b>12%</b>', why='blanked', name=True),
        W('ii', why='furigana'),
        W('qq', why='draft'),
    ]
    ocr = OCR(
        cjk_removed=[
            {'page': 12, 'label': '4', 'reading': '山門\n<i>', 'total': 134, 'words': ws},
            {'page': 15, 'reading': '', 'total': 1, 'words': [W('x1')]},
        ]
    )
    block, body, small = run(
        ocr, ['removedBlock()', 'removedBody(OCR.cjk_removed[0])', 'removedBody(OCR.cjk_removed[1])'], tmp_path
    )
    assert (
        'OCR Words No Longer Read (135)' in block
        and 'PDF 12 (printed 4) · 134 words, 2 may be printed' in block
        and 'PDF 15 · 1 word<' in block
        and 'Veltrin' not in block
    )  # a page's words are drawn when it is opened
    assert (
        body.count('<tr>') == 134 + 2
        and body.index('May Be Printed (2)')
        < body.index('Veltrin')
        < body.index('Other Words (132)')
        < body.index('zz0')
        and 'not listed here' not in body
    )  # nothing cut
    assert (
        '&lt;b&gt;12%&lt;/b&gt;' in body
        and '<b>12%' not in body
        and '&lt;i&gt;' in body
        and '(nothing)' in body
        and body.count('scope="col"') == 8
    )
    for s in ('took its place', 'nothing took its place', 'not read twice', 'not read aloud'):
        assert s in body, s
    assert (
        '<details open><summary>Words (1)' in small and 'May Be Printed' not in small and small.count('lang="zh"') >= 3
    )


def test_a_preview_is_never_shown_as_what_happened(tmp_path):
    rows = [{'page': 12, 'reading': '', 'total': 2, 'words': [W('x1'), W('x2')]}]
    pre, part, none, zero = run(
        OCR(cjk_removed=rows, cjk_removed_from='preview', cjk_removed_other=[]),
        [
            'removedBlock()',
            '(OCR.cjk_removed_other = [30], removedBlock())',
            '(OCR.cjk_removed = [], OCR.cjk_removed_from = null, removedBlock())',
            '(OCR.cjk_removed_from = "preview", OCR.cjk_removed_other = [], removedBlock())',
        ],
        tmp_path,
    )
    assert (
        'Preview: OCR Words the AI' in pre
        and 'Readings Would Replace (2)' in pre
        and 'Nothing is replaced yet.' in pre
        and 'OCR Words No Longer Read' not in pre
        and 'Not in this preview' not in pre
    )
    assert (
        'Not in this preview' in part
        and 'PDF 30' in part
        and 'is not available yet: PDF 30' in none
        and 'Replace (' not in none
        and zero == ''
    )
    assert all('id="ocr-replaced"' in x for x in (pre, part, none))


# #227: the OCR lines that run across columns, every one listed, the least alike first
ACROSS = {
    'page': 12,
    'label': '4',
    'reading': '<u>one\n<b>two</b>\nthree',
    'total': 1,
    'words': [W('x1')],
    'parts': [
        {'ocr': '第三章', 'by': '第四章', 'line': 'one | 第三章', 'n': 1, 'first': True},
        {'ocr': '<i>山', 'by': '', 'line': 'two | 山', 'n': 2, 'first': False},
    ],
    'stayed': [{'word': '市', 'line': '名 市'}],
}


def test_lines_across_columns_are_listed_with_the_doubtful_parts_first(tmp_path):
    alone = {
        'page': 15,
        'reading': '',
        'total': 0,
        'words': [],
        'stayed': [{'word': '臺北', 'line': '臺北 市'}, {'word': '市', 'line': '臺北 市'}],
    }  # no word was replaced there
    rows = [ACROSS, alone, {'page': 20, 'reading': '', 'total': 1, 'words': [W('x2')]}]
    said = cjkocr.across_counts(rows)
    assert (
        said == {'all': 5, 'parts': 2, 'stayed': 3, 'first': 1, 'pages': [12, 15], 'first_pages': [12]}
        and cjkocr.across_counts(rows[2:]) is cjkocr.across_counts([]) is None
    )
    block, body, small, words = run(
        OCR(cjk_removed=rows, cjk_across=said),
        ['acrossBlock()', 'acrossBody(OCR.cjk_removed[0])', 'acrossBody(OCR.cjk_removed[1])', 'removedBlock()'],
        tmp_path,
    )
    assert (
        'Lines That Run Across Columns (5)' in block
        and 'Preview' not in block
        and 'Nothing is changed yet' not in block
        and 'id="ocr-across"' in block
        and 'data-list="across"' in block
    )
    assert (
        'PDF 12 (printed 4) · 2 parts of lines, 1 to compare first · 1 OCR word that stayed<' in block
        and 'PDF 15 · 2 OCR words that stayed<' in block
        and 'PDF 20' not in block
        and 'differ most: PDF 12. Then compare the other entries too: one wrong character in a long line is not listed under Compare First.'
        in block
    )
    assert (
        'note the page for a language reader' in block
        and 'not which character is wrong' in block
        and '第三章' not in block
    )  # a page's lines are drawn when it is opened
    assert (
        body.index('Compare First (1)')
        < body.index('第三章')
        < body.index('OCR Words That Stayed (1)')
        < body.index('市')
        < body.index('Other Parts of Lines (1)')
        < body.index('These are not checked.')
        < body.index('&lt;i&gt;山')
        < body.index('as scanned')
    )
    assert (
        '>&lt;u&gt;one\n<mark>&lt;b&gt;two&lt;/b&gt;</mark>\n<mark>three</mark>' in body
        and '<mark>one' not in body
        and '(nothing)' in body
        and '<i>' not in body
        and '<b>two' not in body
    )
    assert (
        re.search(
            r'第三章</td><td[^>]*>第四章</td><td[^>]*>&lt;b&gt;two&lt;/b&gt;</td><td[^>]*>one \| 第三章</td>', body
        )
        and "The AI's Line" in body
    )  # beside the text read aloud, the line it came from
    assert (
        'OCR Words That Stayed (2)' in small
        and 'Compare First' not in small
        and 'Parts of Lines' not in small
        and '<mark>' not in small
        and 'are marked' not in small
    )
    assert 'PDF 15' not in words and 'No Longer Read (2)' in words  # each list has its own pages


def test_the_lines_across_columns_are_a_preview_before_anything_is_applied(tmp_path):
    pre, part, none, gone = run(
        OCR(
            cjk_removed=[ACROSS],
            cjk_across=cjkocr.across_counts([ACROSS]),
            cjk_removed_from='preview',
            cjk_removed_other=[],
        ),
        [
            'acrossBlock()',
            '(OCR.cjk_removed_other = [30], acrossBlock())',
            '(OCR.cjk_across = null, OCR.cjk_removed = [], acrossBlock())',
            "(OCR.cjk_removed = [{page: 3, reading: '', total: 1, words: []}], acrossBlock())",
        ],
        tmp_path,
    )
    assert (
        'Preview: Lines That Run Across Columns (3)' in pre
        and 'Nothing is changed yet.' in pre
        and 'Not in this preview' not in pre
        and 'Not in this preview' in part
        and 'PDF 30' in part
        and none == gone == ''
    )


def test_the_notice_stands_beside_the_verdict_with_a_link_to_the_list(tmp_path):
    with_, without = run(
        OCR(replaced_notice={'n': 2529, 'said': 'Given before. 2,529 OCR words were replaced since.'}),
        ["verdictLine({verdict: 'approved'})", "(OCR.replaced_notice = null, verdictLine({verdict: 'approved'}))"],
        tmp_path,
    )
    assert '2,529 OCR words were replaced since. <a href="#ocr-replaced"' in with_ and 'ocrReplacedNote' not in without
    assert "if (location.hash === '#ocr-replaced')" in PAGE


def test_a_long_list_stays_whole_and_is_drawn_when_opened(tmp_path):
    rows = [
        {'page': p, 'reading': '', 'total': 500, 'words': [W(f'p{p}w{i}') for i in range(500)]} for p in range(1, 61)
    ]
    block, body = run(OCR(cjk_removed=rows), ['removedBlock()', 'removedBody(OCR.cjk_removed[59])'], tmp_path)
    assert (
        '(30,000)' in block
        and block.count('<details class="removed"') == 60
        and 'p60w1' not in block
        and len(block) < 20000
        and body.count('<tr>') == 501
    )


def test_a_list_cut_in_an_older_result_says_how_many_are_missing(tmp_path):
    body, one = run(
        OCR(),
        [
            "removedBody({page: 3, reading: '', total: 260, words: [{word: 'a', by: '', line: 'a', why: 'blanked'}]})",
            "removedBody({page: 3, reading: '', total: 2, words: [{word: 'a', by: '', line: 'a', why: 'a kind not known yet'}]})",
        ],
        tmp_path,
    )
    assert (
        '259 more words are not listed here' in body
        and '1 more word is not listed here' in one
        and 'a kind not known yet' in one
    )


def test_nothing_is_shown_without_the_new_keys(tmp_path):
    none, empty, line = run(
        OCR(), ['removedBlock()', '(OCR.cjk_removed = [], removedBlock())', 'verdictLine(null)'], tmp_path
    )
    assert (
        none == empty == ''
        and line
        == '<p class="cur-verdict"><b>Current Verdict:</b> Not Reviewed</p><p class="ocr-notice" id="ocrStale" role="alert" hidden></p>'
    )  # the second one stays hidden until another window records something


def test_an_approval_ended_by_new_text_says_so_once_and_links_the_pages(tmp_path):
    e = {'when': '2026-12-18T10:00:00', 'reviewer': 'A <Tester>', 'pages': [12, 14], 'why': 'Other text was attached.'}
    ended, long_, now, reset = run(
        OCR(reset='the short sentence', approval_ended=e, approval_note='From before <x>.'),
        [
            'verdictLine(null)',
            '(OCR.approval_ended.pages = Array.from({length: 45}, (_, i) => i + 1), verdictLine(null))',
            "verdictLine({verdict: 'approved'})",
            '(OCR.approval_ended = null, verdictLine(null))',
        ],
        tmp_path,
    )
    assert (
        'The approval by A &lt;Tester&gt; ended on DAY 2026-12-18T10:00:00.' in ended
        and 'the short sentence' not in ended
        and 'Other text was attached. Pages to compare again: <a href="#ocr-page-12" class="ocr-jump">PDF 12</a>, PDF 14.'
        in ended
        and 'From before &lt;x&gt;.' in ended
    )
    assert (
        '25 More Pages' in long_
        and 'PDF 45' in long_
        and 'ended on' not in now
        and 'VERDICT approved' in now
        and 'Not Reviewed: the short sentence.' in reset
    )


def test_the_finished_text_stands_first_only_where_it_differs(tmp_path):
    a, b, c, d, e = run(
        OCR(),
        [
            'ocrFin(3) + ocrLab(3)',
            "(ocrGot(3, {text: 'was', flow: 'f', finished: 'is <b>'}), ocrFin(3))",
            'ocrLab(3)',
            "(ocrGot(3, {text: 'was'}), ocrFin(3) + ocrLab(3))",
            "(ocrGot(4, {text: 'was', finished: ''}), ocrFin(4))",
        ],
        tmp_path,
    )
    assert (
        a == d == 'Text in the PDF'
        and 'Text in the Finished PDF' in b
        and 'is &lt;b&gt;' in b
        and c == 'Text as OCR Read It'
        and '(no text on this page)' in e
    )
    assert (
        PAGE.count('OCR_FLOW[n] = b.flow') == 1
        and 'mine.text = mine.start = !c ? OCR_FLOW[n] : OCR_FIXED[n] == null ? c.text : OCR_FIXED[n]; mine.from = OCR_FROM[n].id;'
        in PAGE
    )  # one place takes the answer; a correction starts from what the server sends as flow (#224: the finished PDF's text, when there is one)


def test_a_finished_run_asks_for_the_text_of_the_pages_that_came_with_it_too(tmp_path):
    """The first pages' OCR text is in the page from the start (DATA.ocr_text), without the finished PDF's: shown as it is, a person would compare the wrong text."""
    before, done, after, other = run(
        OCR(),
        [
            'ocrAsk(7)',
            '(OCR.finished = true, ocrAsk(7))',
            "(ocrGot(7, {text: 'was', finished: 'is'}), ocrAsk(7))",
            'ocrAsk(8)',
        ],
        tmp_path,
    )
    assert (
        (before, done, after, other) == (False, True, False, True)
        and PAGE.count('if (ocrAsk(') == 2
        and 'OCR_TEXT[x.dataset.page] == null' not in PAGE
    )


def test_the_new_blocks_offer_no_choice_and_send_nothing():
    assert (
        not any(w in PART + FIN for w in ('<input', '<button', 'fetch(', 'persist(', 'cjk-draft-ok'))
        and 'verdictLine(cur) +' in PAGE
        and 'draftsBlock() + unplacedBlock() + removedBlock() + acrossBlock();' in PAGE
        and PAGE.count('liveBlocks()') == 4
    )


def test_the_page_says_that_a_lost_minus_sign_is_never_marked():
    assert '<b>A lost minus sign is never marked.</b> Compare the sign of every number with the page.' in PAGE
    import sys

    sys.path.insert(0, HERE)
    from lib import tablereview as tr

    col = lambda t: {1: [(j, x) for j, x in enumerate(('-4.2', '-3.1', t, '-6.8', '-2.5', '-7.7'), 1)]}
    assert tr.odd_numbers(col('5.9')) == (
        {},
        [],
    )  # the reason for the sentence: should this rule ever change, so must the wording
