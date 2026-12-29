"""test_ocr_words_since.py: a page whose text changed after an approval of the OCR text lists the words that changed on its card (#224), so that a person
looks at those first. The approval is asked for as before. Invented books (scanbook.py), no model; the page's own function runs through node or jsc.

    python -m pytest tests/test_ocr_words_since.py -q
"""

import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from lib import ocrfix  # noqa: E402
from review import core, ocr as O, ocrcover as C, sessions as S  # noqa: E402
from test_ocr_correction_reset import book, ended, remove, typed  # noqa: E402
from test_ocr_text_display import OCR, run  # noqa: E402


def since(b, n):
    """What the review page's request for page n is answered with (review/server.py)."""
    t = O.Text(b.pdf)
    try:
        return O.words_since(b.R, n, O.opening(b.R, n), t.flow(n))
    finally:
        t.close()


def listed(b):
    return O.section(b.R)['since']


def card(b, key='ocr_words'):
    return next(i['id'] for i in core.load(os.path.join(b.desk, 'review_items.json'))['items'] if i['key'] == key)


READS = {'page_readings': [], 'ocr_words': [{'id': 1, 'text': 'viida', 'reads': 'vāda'}]}


@pytest.mark.parametrize(
    'old, new, want',
    [
        ('a qnick fox', 'a quick fox', [('qnick', 'quick')]),
        ('one two', 'one two', []),
        ('one  two\nthree', 'one two three', []),
        ('to day', 'today', []),
        ('a b', 'a new b', [('', 'new')]),
        ('a new b', 'a b', [('new', '')]),
        ('a x y b', 'a p q b', [('x', 'p'), ('y', 'q')]),
        ('a x y b', 'a p b', [('x y', 'p')]),
        (
            '天地玄黄宇宙洪荒日月盈昃辰宿列張寒来暑往秋収冬蔵閏余',
            '天地玄黄宇宙洪荒日月盈昃辰宿列弦寒来暑往秋収冬蔵閏余',
            [('…昃辰宿列張寒来暑往…', '…昃辰宿列弦寒来暑往…')],
        ),
    ],
)
def test_what_differs_between_two_texts(old, new, want):
    got = ocrfix.changed(old, new)
    if '…' in str(want):
        ((a, b),) = got
        assert (
            '張' in a
            and '弦' in b
            and len(a) == len(b) < len(old)
            and a.replace('張', '弦') == b
            and a[0] == a[-1] == '…'
        )
    else:
        assert got == want


def test_a_correction_after_the_approval_is_listed_before_and_after_it_is_in_the_pdf(tmp_path):
    b = book(tmp_path)
    b.verdict()
    b.first()
    assert listed(b) == [] and since(b, 1) is None
    typed(b, 1, 'qnick', 'quick')
    s = since(b, 1)
    assert (
        listed(b) == [1]
        and (s['reviewer'], s['words'], s['more']) == ('Kim', [['qnick', 'quick']], 0)
        and s['date']
        and since(b, 2) is None
    )
    b.again()
    assert ended(b.intake['review']) and since(b, 1)['words'] == [
        ['qnick', 'quick']
    ]  # compared with the kept version of the approved PDF
    b.verdict()
    assert listed(b) == [] and since(b, 1) is None  # approved again: nothing is left to look at


def test_a_correction_removed_while_the_pdf_still_holds_it_is_listed_from_the_approved_text(tmp_path):
    b = book(tmp_path)
    typed(b, 1, 'qnick', 'quick')
    b.verdict()
    b.first()
    assert since(b, 1) is None
    remove(b.R)
    assert since(b, 1)['words'] == [['quick', 'qnick']]


def test_a_changed_reading_is_listed_and_one_the_approval_named_is_not(tmp_path):
    """Approved before the first apply, with the reading vāda decided: writing it is no change. Another one chosen later is."""
    b = book(tmp_path, wo=READS)
    b.verdict()
    typed(b, 1, 'qnick', 'quick')
    assert since(b, 1)['words'] == [['qnick', 'quick']]
    b.first()
    assert 'vāda' in b.spoken(1) and since(b, 1)['words'] == [['qnick', 'quick']]
    b.verdict()
    b.again(before=lambda b: b.choose({card(b): {'status': 'changed', 'value': 'vīda'}}))
    assert listed(b) == [1] and since(b, 1)['words'] == [['vāda', 'vīda']]


def test_a_word_a_correction_left_alone_is_not_listed_for_its_ai_reading(tmp_path):
    """The correction was typed from the OCR's own text, so it holds viida; the PDF holds the AI's vāda there, before and after the next apply."""
    b = book(tmp_path, wo=READS)
    b.first()
    b.verdict()
    base = 'The qnick viida\nran home today'
    O.record_correction(b.R, {'page': 1, 'text': base.replace('home', 'hame'), 'reviewer': 'Kim'}, base, via='page')
    assert since(b, 1)['words'] == [['home', 'hame']]
    b.again()
    assert 'vāda ran hame' in b.spoken(1) and since(b, 1)['words'] == [['home', 'hame']]


def test_an_approved_correction_that_was_not_written_yet_is_what_its_edit_is_compared_with(tmp_path):
    b = book(tmp_path)
    typed(b, 1, 'qnick', 'quick')
    b.verdict()
    typed(b, 1, 'qnick viida', 'quick veda')
    assert since(b, 1)['words'] == [['viida', 'veda']]


def test_without_the_approved_pdf_the_words_are_said_to_be_unknown(tmp_path):
    b = book(tmp_path)
    b.verdict()
    b.first()
    typed(b, 1, 'qnick', 'quick')
    b.again()
    V = S.P(b.R)['versions']
    for d, _, fs in os.walk(V):
        for f in fs:
            if f.endswith('.pdf'):
                os.remove(os.path.join(d, f))
    s = since(b, 1)
    assert s['words'] is None and s['reviewer'] == 'Kim'


def test_an_approval_that_could_not_be_compared_is_no_evidence_of_the_words(tmp_path):
    b = book(tmp_path)
    b.verdict()
    b.first()
    it = b.intake
    it['review']['ocr_text_approved'][C.NOTE] = '2026-12-02'
    core.save(b.ij, it)
    typed(b, 1, 'qnick', 'quick')
    assert since(b, 1)['words'] is None


def numbered(tmp_path):
    from scanbook import Book

    return Book(
        tmp_path,
        [[['12'], ['Old', 'title'], ['The', 'qnick', 'viida'], ['ran', '12', 'home']], [['A', 'quiet', 'harbor']]],
        {},
    )


def hide(b, *mcids):
    """Mark these words of PDF 1 as artifacts in the finished PDF: the invented book's text is in a form, which a text rule doesn't reach."""
    import pikepdf

    with pikepdf.open(b.pdf_out, allow_overwriting_input=True) as pdf:
        fx = pdf.pages[0].Resources.XObject.OCR
        out = []
        for x in pikepdf.parse_content_stream(fx):
            if str(x.operator) == 'BDC' and x.operands[1].get('/MCID') in mcids:
                x = pikepdf.ContentStreamInstruction([pikepdf.Name.Artifact], pikepdf.Operator('BMC'))
            out.append(x)
        fx.write(pikepdf.unparse_content_stream(out))
        pdf.save(b.pdf_out)


def test_a_page_number_the_apply_hides_is_not_listed_as_taken_out(tmp_path):
    """Approved before the first apply, which hides the number at the top of the page. The same number in the text, taken out by a person, is listed."""
    b = numbered(tmp_path)
    b.verdict()
    typed(b, 1, 'qnick', 'quick')
    b.first()
    assert since(b, 1)['words'] == [['qnick', 'quick']]
    hide(b, 0)
    assert O.finished_flow(b.pdf_out, 1).startswith('Old') and since(b, 1)['words'] == [['qnick', 'quick']]
    base = O.finished_flow(b.pdf_out, 1)
    O.record_correction(b.R, {'page': 1, 'text': base.replace('ran 12', 'ran'), 'reviewer': 'Kim'}, base, via='page')
    assert since(b, 1)['words'] == [['qnick', 'quick'], ['12', '']]
    remove(b.R)
    assert since(b, 1)['words'] == []  # the OCR text as approved, its page number included


def test_a_hidden_line_of_words_is_listed(tmp_path):
    b = numbered(tmp_path)
    b.verdict()
    typed(b, 1, 'qnick', 'quick')
    b.first()
    hide(b, 0, 1, 2)
    assert since(b, 1)['words'] == [['Old title', ''], ['qnick', 'quick']]


@pytest.mark.parametrize(
    'line, listed', [('Mill', True), ('Civil', True), ('did', True), ('xiv', False), ('[12]', False), ('1911', False)]
)
def test_a_hidden_word_written_with_roman_numerals_letters_is_listed(tmp_path, line, listed):
    from scanbook import Book

    b = Book(tmp_path, [[[line], ['The', 'qnick', 'viida']], [['A', 'quiet', 'harbor']]], {})
    b.verdict()
    typed(b, 1, 'qnick', 'quick')
    b.first()
    hide(b, 0)
    assert since(b, 1)['words'] == [[line, '']] * listed + [['qnick', 'quick']]


def test_a_hidden_page_number_is_not_listed_after_the_approval_of_a_correction(tmp_path):
    """The correction was approved before the first apply: its text, not a PDF's, is what the approval was given for."""
    b = numbered(tmp_path)
    typed(b, 1, 'qnick', 'quick')
    b.verdict()
    b.first()
    hide(b, 0)
    base = O.finished_flow(b.pdf_out, 1)
    O.record_correction(b.R, {'page': 1, 'text': base.replace('viida', 'veda'), 'reviewer': 'Kim'}, base, via='page')
    assert since(b, 1)['words'] == [['viida', 'veda']]


def test_a_long_list_is_counted_not_cut_silently(tmp_path, monkeypatch):
    monkeypatch.setattr(C, 'SINCE_MAX', 1)
    b = book(tmp_path)
    b.verdict()
    b.first()
    typed(b, 1, 'qnick viida', 'quick veda')
    s = since(b, 1)
    assert (s['words'], s['more']) == ([['qnick', 'quick']], 1)


def test_the_card_says_it_in_words_and_still_asks_for_the_approval(tmp_path):
    S_ = lambda **k: json.dumps(
        {'text': 't', 'since': {'reviewer': 'A <B>', 'date': '2026-12-10', 'words': [], 'more': 0, **k}}
    )
    words, gone, same, other, asks, done = run(
        OCR(since=[7]),
        [
            f'(ocrGot(7, {S_(words=[["q<", "q>"], ["", "new"], ["old", ""]], more=2)}), ocrSince(7))',
            f'(ocrGot(7, {S_(words=None)}), ocrSince(7))',
            f'(ocrGot(7, {S_()}), ocrSince(7))',
            f'(ocrGot(8, {S_()}), ocrSince(8))',
            '(delete OCR_SEEN[7], ocrAsk(7))',
            "(ocrGot(7, {text: 't'}), ocrSince(7) + ocrAsk(7))",
        ],
        tmp_path,
    )
    for s in (
        'Words Changed since the Approval',
        'since the approval by A &lt;B&gt; on DAY 2026-12-10',
        'q&lt;</span> is now <span lang="zh">q&gt;',
        'Added: <span lang="zh">new',
        'Taken out: <span lang="zh">old',
        '2 more changes',
    ):
        assert s in words, s
    assert (
        'no longer kept' in gone
        and '<ul>' not in gone
        and 'only spaces' in same
        and other == ''
        and asks is True
        and done == 'false'
    )
    assert all('The page still requires a new approval.' in x for x in (words, gone, same))
