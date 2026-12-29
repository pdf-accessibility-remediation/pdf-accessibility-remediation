"""test_ocr_word_gaps.py: words written into another program's OCR text keep the page's gaps (#224): two words stay two, one word stays one.

Made-up words on made-up pages (test_ocr_hidden_font.py), read by Chrome's engine and by pdfplumber. No model, nothing sent.

    python -m pytest tests/test_ocr_word_gaps.py -q
"""

import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from lib import hidfont, pagereads  # noqa: E402
from test_ocr_hidden_font import page, line, read_by  # noqa: E402
from test_ocr_corrections import run  # noqa: E402


def read(tmp_path, body, text):
    """The page read as a whole by the AI as `text`: (the words of the source, of the result), in each reader."""
    src = page(tmp_path / 'src.pdf', body)
    wo = tmp_path / 'wo.json'
    out = str(tmp_path / 'out.pdf')
    wo.write_text(json.dumps({'page_readings': [{'page': 1, 'text': text}]}))
    run('apply.py', src, str(wo), out)
    return read_by(src), read_by(out)


@pytest.mark.parametrize(
    'show, text, want',
    [
        ('[(lalo) -371 (a) -371 (0) -371 (ko)] TJ', 'lalo a o ko', 'lalo a o ko'),
        ('[(lalo) -371 (a) -371 (na) -371 (ko)] TJ', 'lalo a nā ko', 'lalo a nā ko'),
        (
            '[(mahi.) -500 (,) -682 (0) -300 (ka)] TJ',
            'mahi. O ka',
            'mahi. , O ka',
        ),  # a mark that stands alone is a word too
        ('[(hele) -371 (i) -371 (loi,) -371 (nui)] TJ', 'hele i loʻi, nui', 'hele i loʻi, nui'),
    ],
)
def test_words_parted_by_moving_the_pen_stay_apart(tmp_path, show, text, want):
    before, after = read(tmp_path, line(show), text)
    assert all(len(x) == len(want.split()) for x in before) and all(x == want.split() for x in after), after


def test_a_word_in_two_pieces_set_tight_stays_one_word(tmp_path):
    """The first piece's last letter reaches past the pen; written without that, Chrome's engine sees a gap before the next piece."""
    first = 211.1 + 9.9133 * (0.834 - 2 * 0.035) + 1.3
    body = (
        'BT /F1 1 Tf 3 Tr 0.05 Tc 10.4 0 0 10.3 193 510 Tm {0}(ka) Tj~ -0.035 Tc 9.9133 0 0 10.3 211.1 510 Tm {1}(Ie) Tj~ '
        f'-0.0124 Tc 10.3 0 0 10.3 {first:.3f} 510 Tm {{2}}(po) Tj~ 0 Tc 10.3 0 0 10.3 {first + 15:.3f} 510 Tm {{3}}(nui) Tj~ET'
    )
    before, after = read(tmp_path, body, 'ka lepo nui')
    assert all(x == ['ka', 'Iepo', 'nui'] for x in before) and all(x == ['ka', 'lepo', 'nui'] for x in after), after


def test_a_kern_that_moves_the_pen_back_is_no_tight_letter():
    g = lambda *kerns: [[b'a', 'a', 6 - k, 0, 6] for k in kerns]
    assert (
        hidfont.room(g(0, 0.4)) == (11.6, pytest.approx(-0.4))
        and hidfont.room(g(0, 3)) == (9, 0)
        and hidfont.room(g(0, -2)) == (14, 2)
    )


def test_the_whole_words_come_with_their_punctuation():
    whole = []
    got = pagereads.op_words(['(ka', 'la), ,', 'o'], ['(kala),', ',', 'o'], whole)
    assert got == [('kala', [(0, 1, 3), (1, 0, 2)]), ('o', [(2, 0, 1)])]
    assert whole == [('(kala),', [(0, 0, 3), (1, 0, 4)]), (',', [(1, 5, 6)]), ('o', [(2, 0, 1)])]


@pytest.mark.parametrize(
    'show, text, want',
    [
        ("(') Tj (0 mai nei) Tj", 'ʻO mai nei', 'ʻO mai nei'),  # the ʻokina's mark drawn by an operator of its own
        ("(mai ') Tj (0) Tj ( nei) Tj", 'mai ʻO nei', 'mai ʻO nei'),  # at the end of the operator before
        ("('0 mai nei) Tj", 'ʻO mai nei', 'ʻO mai nei'),  # in the same operator, as always
        ("(') Tj (mai nei loa) Tj", 'mai nei loā', "'mai nei loā"),  # no ʻokina in the reading: the mark is another one
    ],
)
def test_the_okinas_mark_is_not_kept_beside_it(tmp_path, show, text, want):
    before, after = read(tmp_path, line(show), text)
    assert all(x == want.split() for x in after), (before, after)
