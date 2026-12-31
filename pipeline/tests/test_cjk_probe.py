"""Tests for the unified two-tier CJK probe (#154, #120) using mocked Tesseract TSV (no live Tesseract required)."""

import json, os, re, sys
import pikepdf
import pytest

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
    s = tsv_rows(
        [
            (1, 1, 1, 144, 24, 92.0, '日本語の漢字'),  # 6 clean CJK letters on line 1
            (1, 1, 2, 24, 24, 90.0, 'ーー・・'),  # excluded CJK_NOISE marks
            (1, 1, 3, 10, 10, 95.0, '漢'),  # h < 14 px speck -> excluded from clean
            (1, 1, 4, 200, 20, 95.0, '一'),  # aspect 10.0 > 2.5 (horizontal rule) -> excluded from clean
            (1, 1, 5, 80, 24, 91.0, 'abc漢'),  # mixed ASCII+CJK token -> excluded from clean
            (1, 1, 6, 24, 24, 65.0, '字'),  # conf 65: counted in n60, excluded from conf>=80 clean
        ]
    )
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
    hit2, by2, rec2 = intake.layer_cjk_hits(
        [1, 2, 3], lambda: [10], set(), lambda i: strong_p if i == 2 else (border_p if i == 10 else empty_p)
    )
    assert hit2 == {2: (24, 20)} and by2 == {2: 'sample page'}
    assert rec2['possible']['pages'] == [10]


def test_cjk_script_names_kana_and_hangul_only_on_a_real_share():
    """Review 08 §3 C: intake records which CJK script it read on each stop page (cjk_script), for the run page's question."""
    S = lambda **k: {
        'n60': 30,
        'd60': 24,
        'med60': 91.0,
        'cn': 40,
        'cd': 30,
        'ln2': 30,
        'kana': 0,
        'hangul': 0,
        'han': 0,
        **k,
    }
    assert intake.cjk_script(S(kana=16, han=24)) == 'kana'
    assert intake.cjk_script(S(hangul=30, han=10)) == 'hangul'
    assert intake.cjk_script(S(kana=3, han=37)) == 'han'  # a few kana in Chinese text: Tesseract's misreadings
    assert (
        intake.cjk_script(S(cn=0)) is None and intake.cjk_script({'cn': 4, 'cd': 4}) is None
    )  # nothing read; an old probe
    p = intake.cjk_probe_tsv(
        'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
        '5\t1\t1\t1\t1\t1\t10\t10\t120\t30\t95\tひらがなです\n5\t1\t1\t1\t1\t2\t140\t10\t40\t30\t95\t日本語\n'
    )
    assert (p['kana'], p['han'], p['cn']) == (6, 3, 9) and intake.cjk_script(
        p
    ) == 'han'  # 6 kana: under SCRIPT_MIN, not named
    hit, by_, rec = intake.layer_cjk_hits(
        [1, 2, 3], None, set(), lambda i: S(kana=20, han=20) if i == 2 else S(cn=0, cd=0, ln2=0, n60=0, d60=0)
    )
    assert hit == {2: (40, 30)} and rec['scripts'] == {'2': 'kana'}
    assert rec['script_counts'] == {'2': {'han': 20, 'kana': 20, 'hangul': 0}}  # #227: listed pages only
    few = intake.layer_cjk_hits([1], None, set(), lambda i: S(kana=3, han=37))[2]
    assert (
        few['scripts'] == {'1': 'han'} and few['script_counts']['1']['kana'] == 3
    )  # "han" can stand beside a few kana


def test_cjk_possible_does_not_gate_ocr_layer_flagged():
    """L1: Tier-2 non-blocking possible CJK must not flip Ready to Ship? OCR Text Approval."""
    assert not glance.ocr_layer_flagged({'ocr_layer_test': {'verdict': 'usable', 'cjk_possible': {'pages': [10]}}})
    assert glance.ocr_layer_flagged({'ocr_layer_test': {'verdict': 'usable', 'cjk_on_images': {'pages': [10]}}})


def _make_one_page_scan(path):
    """Minimal 1-page image-only PDF (no text layer) so intake plans OCR and runs the CJK probe."""
    import pikepdf, zlib

    pdf = pikepdf.Pdf.new()
    im = pdf.make_stream(zlib.compress(b'\xff' * (200 * 200 * 3)))
    im['/Type'] = pikepdf.Name('/XObject')
    im['/Subtype'] = pikepdf.Name('/Image')
    im['/Width'] = 200
    im['/Height'] = 200
    im['/ColorSpace'] = pikepdf.Name('/DeviceRGB')
    im['/BitsPerComponent'] = 8
    im['/Filter'] = pikepdf.Name('/FlateDecode')
    page = pdf.add_blank_page(page_size=(612, 792))
    page['/Resources'] = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=im))
    page['/Contents'] = pdf.make_stream(b'q 612 0 0 792 0 0 cm /Im0 Do Q\n')
    pdf.save(str(path))


def test_weak_vertical_trigger_catches_low_conf_horizontal_cjk_and_rejects_english_noise(tmp_path, monkeypatch):
    """CI fix: horizontal Tesseract can read vertical Japanese mostly at conf 60-79 (cd < 3, n60 >= 5).
    The widened weak trigger must still run _vert and stop with _vert hint on real vertical CJK,
    while rejecting English noise whose _vert median confidence stays below VERT_PROBE_MED_CONF (85)."""
    pdf_p = tmp_path / 'scan.pdf'
    _make_one_page_scan(pdf_p)

    # Horizontal probe reads 6 CJK chars at conf 68 (cd=0 < 3, n60=6 >= 5)
    horiz_tsv = tsv_rows([(1, 1, 1, 144, 24, 68.0, '日本語の漢字')])
    # Real vertical CJK: _vert emits per-char square boxes on vertical lines, conf 93 (strong, med60 >= 85)
    chars_1 = '春はあけぼのやうやう白くなりゆく山ぎは'
    chars_2 = '少しあかりて紫だちたる雲のほそくたなびきたる'
    vert_cjk_tsv = tsv_rows(
        [(1, 1, 1, 24, 24, 93.0, ch) for ch in chars_1] + [(1, 1, 2, 24, 24, 94.0, ch) for ch in chars_2]
    )
    # English noise under _vert: passes cjk_page_strong (cn=15, cd=14, med60=82.0 >= 75),
    # but stays below VERT_PROBE_MED_CONF (85.0) so it must not stop.
    vert_eng_tsv = tsv_rows(
        [(1, 1, 1, 24, 24, 82.0, ch) for ch in chars_1[:15]] + [(1, 1, 2, 24, 24, 68.0, ch) for ch in chars_2[:13]]
    )
    vp_eng = intake.cjk_probe_tsv(vert_eng_tsv)
    assert intake.cjk_page_strong(vp_eng) and vp_eng['med60'] < intake.VERT_PROBE_MED_CONF

    all_langs = set(intake.CJK_PROBE_LANGS.split('+') + intake.VERT_PROBE_LANGS.split('+') + ['eng'])
    monkeypatch.setattr(intake, 'tool_versions', lambda: {'tesseract': '5.5.3', 'tesseract_langs': sorted(all_langs)})
    monkeypatch.setattr(intake, 'render', lambda doc, idx, dpi, out: open(out, 'wb').write(b'PNG'))
    monkeypatch.setattr(intake, 'osd_detail', lambda img, env=None: {'script': None, 'conf': 0.0})

    # Case 1: vertical Japanese page (cd < 3, n60 >= 5) -> triggers _vert, stops, suggests _vert
    def fake_probe_vert(img, langs, detail=False, env=None):  # env: TESSERACT_JOBS above 1 (#220)
        tsv = vert_cjk_tsv if '_vert' in langs else horiz_tsv
        d = intake.cjk_probe_tsv(tsv)
        return d if detail else d['cn']

    monkeypatch.setattr(intake, 'cjk_probe', fake_probe_vert)
    out1 = tmp_path / 'out_vert'
    monkeypatch.setattr(sys, 'argv', ['intake.py', str(pdf_p), str(out1), '--plan-only'])
    rc1 = intake.main()
    rec1 = __import__('json').load(open(out1 / 'intake.json'))
    assert rc1 == 3 and rec1['status'] == 'stopped'
    assert '_vert' in rec1['summary']
    assert rec1['cjk_probe']['cjk_pages'] == [1]
    assert rec1['cjk_probe']['vertical_trial']['vertical_pages'] == [1]

    # Case 2: English scan with same weak horizontal signal (cd < 3, n60 >= 5) and _vert med60 < 85 -> planned, no stop
    def fake_probe_eng(img, langs, detail=False, env=None):  # env: TESSERACT_JOBS above 1 (#220)
        tsv = vert_eng_tsv if '_vert' in langs else horiz_tsv
        d = intake.cjk_probe_tsv(tsv)
        return d if detail else d['cn']

    monkeypatch.setattr(intake, 'cjk_probe', fake_probe_eng)
    out2 = tmp_path / 'out_eng'
    monkeypatch.setattr(sys, 'argv', ['intake.py', str(pdf_p), str(out2), '--plan-only'])
    rc2 = intake.main()
    rec2 = __import__('json').load(open(out2 / 'intake.json'))
    assert rc2 == 0 and rec2['status'] == 'planned'
    assert rec2['cjk_probe']['cjk_pages'] == []


VERTICAL = [(1, 1, 1, 24, 24, 93.0, ch) for ch in '春はあけぼのやうやう白くなりゆく山ぎは'] + [
    (1, 1, 2, 24, 24, 94.0, ch) for ch in '少しあかりて紫だちたる雲のほそくたなびきたる'
]
SPECKS = [(1, 1, 1, 24, 24, 62.0, 'il')]  # two letters: next to nothing
WEAK = [(1, 1, 1, 144, 24, 68.0, '日本語の漢字')]  # six characters at a low confidence, and none that count as clean
PHOTOGRAPH = [(1, 1, 1, 24, 24, 78.0, ch) for ch in '春はあけぼのやうやう白く']
TEXT = [(1, 1, 1, 300, 24, 90.0, 'The harbor was quiet that morning')]
WHITE_IMAGE = b'PNG'


def scan_of(tmp_path, pages):
    one, path = tmp_path / 'one.pdf', tmp_path / 'scan.pdf'
    _make_one_page_scan(one)
    pdf = pikepdf.new()
    with pikepdf.open(one) as source:
        for _page in range(pages):
            pdf.pages.append(source.pages[0])
        pdf.save(path)
    return path


def quiet_scan(tmp_path, monkeypatch, across, down, ink, lang=None):
    """A scan with one page for each item. across, down: what the horizontal and the vertical packs read on each page; ink: the dark share of each;
    lang: OCR_LANG. Returns (the exit code, intake.json, the pages the vertical packs read)."""
    path, tried, shares = scan_of(tmp_path, len(across)), [], iter(ink)
    langs = sorted({*intake.CJK_PROBE_LANGS.split('+'), *intake.VERT_PROBE_LANGS.split('+'), 'eng'})

    def probe(img, langs, detail=False, env=None):
        page = int(re.search(r'(\d+)\.png$', img).group(1))
        vertical = '_vert' in langs
        if vertical:
            tried.append(page)
        read = intake.cjk_probe_tsv(tsv_rows((down if vertical else across)[page - 1]))
        return read if detail else read['cn']

    def render(doc, index, dpi, out):
        with open(out, 'wb') as file:
            file.write(WHITE_IMAGE)

    if lang:
        monkeypatch.setenv('OCR_LANG', lang)
    else:
        monkeypatch.delenv('OCR_LANG', raising=False)
    monkeypatch.setattr(intake, 'tool_versions', lambda: {'tesseract': '5.5.3', 'tesseract_langs': langs})
    monkeypatch.setattr(intake, 'cjk_probe', probe)
    monkeypatch.setattr(intake, 'render', render)
    monkeypatch.setattr(intake, 'osd_detail', lambda img, env=None: {'script': None, 'conf': 0.0})
    monkeypatch.setattr(intake.sideways, 'ink_of', lambda page: next(shares))
    monkeypatch.setattr(sys, 'argv', ['intake.py', str(path), str(tmp_path / 'out'), '--plan-only'])
    code = intake.main()
    return code, json.loads((tmp_path / 'out' / 'intake.json').read_text(encoding='utf-8')), sorted(tried)


def test_a_vertical_page_that_reads_as_nothing_is_tried_with_the_vertical_packs(tmp_path, monkeypatch):
    code, rec, tried = quiet_scan(tmp_path, monkeypatch, [SPECKS], [VERTICAL], [0.02])
    probe = rec['cjk_probe']
    assert (
        code == 3
        and rec['status'] == 'stopped'
        and 'vertical text likely: add a _vert pack' in rec['summary']
        and tried == [1]
    )
    assert probe['cjk_pages'] == [1] and probe['vertical_trial']['vertical_pages'] == [1]
    assert probe['script_counts']['1']['kana'] > 20  # counted from what the vertical packs read


@pytest.mark.parametrize(
    'across,down,ink,tried',
    [
        ([], PHOTOGRAPH, 0.4, [1]),  # characters at a low confidence only
        ([], VERTICAL, 0.002, []),  # next to no ink: an empty page, never tried
        (TEXT, VERTICAL, 0.05, []),  # ordinary text
    ],
    ids=['photograph', 'empty', 'text'],
)
def test_other_pages_do_not_stop_for_it(tmp_path, monkeypatch, across, down, ink, tried):
    code, rec, got = quiet_scan(tmp_path, monkeypatch, [across], [down], [ink])
    assert code == 0 and rec['status'] == 'planned' and rec['cjk_probe']['cjk_pages'] == [] and got == tried


@pytest.mark.parametrize('winner', [1, 5, 8])
def test_the_first_the_middle_and_the_last_quiet_page_are_tried(tmp_path, monkeypatch, winner):
    """Three of eight, so that a vertical text at the end of the scan is found too. The page found speaks only for itself: two of the three
    showed no CJK text, so nothing says that the text is vertical in general, but the stop names what the other packs would miss."""
    down = [VERTICAL if page == winner else [] for page in range(1, 9)]
    code, rec, tried = quiet_scan(tmp_path, monkeypatch, [SPECKS] * 8, down, [0.3] * 8)
    probe = rec['cjk_probe']
    assert code == 3 and tried == [1, 5, 8] and probe['cjk_pages'] == [winner]
    assert (
        probe['vertical_trial']['pages'] == [1, 5, 8]
        and probe['vertical_trial']['better'] == [winner]
        and probe['vertical_trial']['vertical_pages'] == []
    )
    assert f'only the _vert packs read page {winner}' in rec['summary'] and 'vertical text likely' not in rec['summary']


def test_quiet_pages_are_not_tried_once_a_page_shows_cjk(tmp_path, monkeypatch):
    code, rec, tried = quiet_scan(tmp_path, monkeypatch, [VERTICAL, SPECKS], [VERTICAL, VERTICAL], [0.05] * 2)
    assert code == 3 and rec['cjk_probe']['cjk_pages'] == [1] and tried == [1]


def test_one_page_that_reads_vertically_says_nothing_about_the_others(tmp_path, monkeypatch):
    """Three pages with a weak sign of CJK text, and the vertical packs read 41, 0 and 0 clean characters: one page is named, with its count."""
    code, rec, tried = quiet_scan(tmp_path, monkeypatch, [WEAK] * 3, [VERTICAL, [], []], [0.05] * 3)
    probe = rec['cjk_probe']
    trial = probe['vertical_trial']
    assert code == 3 and tried == [1, 2, 3] and list(trial['cjk_characters_vertical'].values()) == [41, 0, 0]
    assert probe['cjk_pages'] == [1] and probe['possible_pages'] == [2, 3]
    assert list(probe['script_counts']) == ['1'] and sum(probe['script_counts']['1'].values()) == 41
    assert (trial['pages'], trial['better'], trial['vertical_pages']) == ([1, 2, 3], [1], [])
    reasons = ' '.join(row['why'] for row in rec['flags'])
    assert (
        'Only the OCR packs for vertical text read the text on page 1' in reasons
        and 'There may be some on pages 2-3 too' in reasons
    )


@pytest.mark.parametrize(
    'down,order',
    [([VERTICAL, [], []], 'left half first'), ([VERTICAL, VERTICAL, []], 'right half first (vertical CJK)')],
    ids=['one page of three', 'most pages'],
)
def test_only_a_vertical_text_on_most_pages_turns_the_order_of_a_spread(tmp_path, monkeypatch, down, order):
    code, rec, _tried = quiet_scan(tmp_path, monkeypatch, [WEAK] * 3, down, [0.05] * 3, lang='jpn+eng')
    assert code == 0 and rec['cjk_probe']['vertical_trial']['better']
    assert intake.spread_order({**rec, 'spreads': {'vertical_fonts': False}}, 'jpn+eng') == order
    (warned,) = [
        row for row in rec['flags'] if row['what'] == 'Vertical text likely'
    ]  # and in both a person is told which pages to look at
    assert warned['pages'] == rec['cjk_probe']['cjk_pages'] and 'There may be some on page' in warned['why']


def test_the_vertical_packs_are_judged_on_the_pages_that_show_cjk_when_the_others_do(tmp_path, monkeypatch):
    """A page that the horizontal packs read well, and a weak one where the vertical packs read nothing: the weak one is no vote."""
    code, rec, tried = quiet_scan(tmp_path, monkeypatch, [VERTICAL, WEAK], [VERTICAL * 2, []], [0.05] * 2)
    trial = rec['cjk_probe']['vertical_trial']
    assert code == 3 and tried == [1, 2] and trial['pages'] == [1] and trial['vertical_pages'] == [1]


@pytest.mark.parametrize(
    'pages,want',
    [([], []), ([4], [4]), ([4, 9], [4, 9]), ([1, 2, 3, 4], [1, 3, 4]), (list(range(10, 110)), [10, 60, 109])],
)
def test_a_sample_has_the_first_and_the_last_page(pages, want):
    assert intake.spread_sample(pages, 3) == want
