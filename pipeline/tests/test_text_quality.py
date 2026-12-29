"""test_text_quality.py: the OCR figures the AI is given (audit.py, `text_quality`; blind QA #12): told only of a book that shows a sign of OCR,
and counted by word on a page whose words are set apart by gaps.

    python -m pytest tests/test_text_quality.py -q
"""

import hashlib, json, os, subprocess, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORDS = (
    'Many clean printed words (all typeset) stand on this page and pages 2 and 3 follow with more of them today'.split()
)


def audited(d, producer='Prince 9.0', intake=None):
    """The digest of one page whose words are drawn one by one, with no space character. intake: what intake.json says beside it."""
    lines = []
    x, y = 0, 0
    for i, w in enumerate(WORDS):  # six words to a line, 80 points apart
        nx, ny = 80 * (i % 6), -20 * (i // 6)
        lines.append(f'{nx - x} {ny - y} Td {langpdf.show("F1", w)}')
        x, y = nx, ny
    p = langpdf.build(str(d / 'intake.pdf'), [{'body': lines, 'outside': True}])
    with pikepdf.open(p, allow_overwriting_input=True) as pdf:
        pdf.docinfo['/Producer'] = producer
        pdf.save(p)
    if intake is not None:
        with open(p, 'rb') as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        (d / 'intake.json').write_text(json.dumps({**intake, 'result': {'sha256': sha}}), encoding='utf-8')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), p, str(d / 'out')],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads((d / 'out' / 'digest.json').read_text(encoding='utf-8'))


def test_a_book_with_no_sign_of_ocr_tells_the_ai_no_bad_word_figures(tmp_path):
    d = audited(tmp_path)
    assert (
        d['text_quality'] == {'producer_says_ocr': False, 'pages_with_full_page_image': 0}
        and 'original_producer' not in d['source']
    )


@pytest.mark.parametrize(
    'case',
    [
        {'producer': 'Adobe Acrobat Paper Capture'},
        {'intake': {'ocr': {'pages_with_ocr_text': [1]}}},
        {'intake': {'ocr_layer_test': {'verdict': 'usable'}}},
    ],
)
def test_a_page_with_gaps_and_no_space_characters_is_counted_by_word(tmp_path, case):
    tq = audited(tmp_path, **case)['text_quality']
    assert tq['suspect_tokens_per_1000'] == 0 and tq['worst_pages'] == [
        1
    ]  # one word of the whole page before: 1,000 of 1,000


def test_the_original_programs_name_stands_beside_the_one_intake_wrote(tmp_path):
    d = audited(tmp_path, producer='pikepdf 10', intake={'original': {'producer': 'Prince 9.0'}})
    assert (
        d['source']['producer'] == 'pikepdf 10'
        and d['source']['original_producer'] == 'Prince 9.0'
        and 'worst_pages' not in d['text_quality']
    )


def test_a_typeset_book_with_a_page_of_ocr_text_is_judged_by_that_page(tmp_path):
    """Review 10a L4: with OCR text on its cover only, a whole typeset book was still given as badly read, with its own pages as the worst."""
    for k in 'abc':
        (tmp_path / k).mkdir()
    all_ = audited(tmp_path / 'a', intake={'ocr_layer_test': {'verdict': 'usable'}})['text_quality']
    n = all_['worst_pages']
    one = audited(tmp_path / 'b', intake={'ocr': {'pages_with_ocr_text': [99]}})['text_quality']
    assert n and one['worst_pages'] == [] and one['suspect_tokens_per_1000'] == 0
    both = audited(
        tmp_path / 'c', intake={'ocr': {'pages_with_ocr_text': [99]}, 'ocr_layer_test': {'verdict': 'usable'}}
    )['text_quality']
    assert both['worst_pages'] == n  # the layer was there before: every page
