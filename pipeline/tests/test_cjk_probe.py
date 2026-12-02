"""Tests for the unified two-tier CJK probe (#154, #120) using mocked Tesseract TSV (no live Tesseract required)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intake
from lib import glance


TSV_HEAD = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'


def tsv_rows(items):
    """Build Tesseract TSV from (blk, par, line, w, h, conf, text) tuples."""
    out = [TSV_HEAD]
    for idx, (b, p, l, w, h, conf, txt) in enumerate(items, 1):
        out.append(f'5\t1\t{b}\t{p}\t{l}\t{idx}\t100\t100\t{w}\t{h}\t{conf}\t{txt}\n')
    return ''.join(out)


def test_cjk_probe_tsv_filters_noise_marks_tiny_boxes_and_mixed_latin():
    # Pure CJK line (6 distinct chars, 300-dpi 24px tall, conf 92) + noise marks + tiny speck + mixed ASCII token
    s = tsv_rows([
        (1, 1, 1, 144, 24, 92.0, '日本語の漢字'),   # 6 clean CJK letters on line 1
        (1, 1, 2, 24, 24, 90.0, 'ーー・・'),       # excluded CJK_NOISE marks
        (1, 1, 3, 10, 10, 95.0, '漢'),             # h < 14 px speck -> excluded from clean
        (1, 1, 4, 200, 20, 95.0, '一'),            # aspect 10.0 > 2.5 (horizontal rule) -> excluded from clean
        (1, 1, 5, 80, 24, 91.0, 'abc漢'),          # mixed ASCII+CJK token -> excluded from clean
        (1, 1, 6, 24, 24, 65.0, '字'),             # conf 65: counted in n60, excluded from conf>=80 clean
    ])
    p = intake.cjk_probe_tsv(s)
    assert p['cn'] == 6 and p['cd'] == 6 and p['ln2'] == 6
    assert p['n60'] == 14 and p['d60'] == 9
    assert p['med60'] == 92.0


def test_cjk_page_strong_separates_real_cjk_from_false_patterns():
    # Real short CJK caption (12 distinct chars on lines, high conf) -> strong
    real_short = {'n60': 12, 'd60': 12, 'med60': 93.0, 'cn': 12, 'cd': 12, 'ln2': 12}
    assert intake.cjk_page_strong(real_short)
    # Real repetitive textbook drill (zh-bridges p38: 13/25 = 0.52 >= 0.50) -> strong
    real_drill = {'n60': 27, 'd60': 15, 'med60': 93.2, 'cn': 25, 'cd': 13, 'ln2': 24}
    assert intake.cjk_page_strong(real_drill)
    # Real repetitive Korean/vertical synthetic scan (153/12, high conf & line count) -> strong
    real_rep = {'n60': 165, 'd60': 14, 'med60': 92.7, 'cn': 153, 'cd': 12, 'ln2': 153}
    assert intake.cjk_page_strong(real_rep)
    # False halftone sidebar (appf-1989 p1: 50 clean chars, only 2 distinct) -> not strong
    halftone = {'n60': 85, 'd60': 8, 'med60': 85.0, 'cn': 50, 'cd': 2, 'ln2': 48}
    assert not intake.cjk_page_strong(halftone)
    # False handwritten letter / topo map (low median conf < 75 or scattered specks ln2 < 6) -> not strong
    handwriting = {'n60': 69, 'd60': 22, 'med60': 72.1, 'cn': 19, 'cd': 13, 'ln2': 16}
    assert not intake.cjk_page_strong(handwriting)
    scattered = {'n60': 37, 'd60': 25, 'med60': 80.5, 'cn': 15, 'cd': 12, 'ln2': 4}
    assert not intake.cjk_page_strong(scattered)
    # False Pacific-language scan (carolinian p2: cd=7 < 10) -> not strong
    carolinian = {'n60': 25, 'd60': 11, 'med60': 82.5, 'cn': 12, 'cd': 7, 'ln2': 8}
    assert not intake.cjk_page_strong(carolinian)


def test_layer_cjk_hits_two_tier_strong_and_possible():
    strong_p = {'n60': 30, 'd60': 24, 'med60': 91.0, 'cn': 24, 'cd': 20, 'ln2': 22}
    border_p = {'n60': 19, 'd60': 12, 'med60': 74.0, 'cn': 9, 'cd': 5, 'ln2': 4}
    empty_p = {'n60': 0, 'd60': 0, 'med60': 0.0, 'cn': 0, 'cd': 0, 'ln2': 0}

    # Borderline only -> no stop hit, recorded under rec['possible']
    hit, by_, rec = intake.layer_cjk_hits([1, 2, 3], lambda: [10], set(), lambda i: border_p if i == 10 else empty_p)
    assert hit == {} and by_ == {}
    assert rec['possible']['pages'] == [10] and rec['possible']['found_by'] == {'10': 'picture-like page'}

    # Strong hit on page 2 -> stops on page 2; borderline page 10 still noted in possible
    hit2, by2, rec2 = intake.layer_cjk_hits([1, 2, 3], lambda: [10], set(), lambda i: strong_p if i == 2 else (border_p if i == 10 else empty_p))
    assert hit2 == {2: (24, 20)} and by2 == {2: 'sample page'}
    assert rec2['possible']['pages'] == [10]


def test_cjk_possible_does_not_gate_ocr_layer_flagged():
    """L1: Tier-2 non-blocking possible CJK must not flip Ready to Ship? OCR Text Approval."""
    assert not glance.ocr_layer_flagged({'ocr_layer_test': {'verdict': 'usable', 'cjk_possible': {'pages': [10]}}})
    assert glance.ocr_layer_flagged({'ocr_layer_test': {'verdict': 'usable', 'cjk_on_images': {'pages': [10]}}})
