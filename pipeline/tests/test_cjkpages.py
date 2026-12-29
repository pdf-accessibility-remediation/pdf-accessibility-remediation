"""lib/cjkpages.py (#227, checklist 3.1, 3.7): which pages of an existing Latin OCR layer intake reads for characters the layer
dropped, and what layer_cjk_hits makes of them. Synthetic values and drawn pages: no book content, no Tesseract."""

import json, sys, zlib
import pikepdf, pypdfium2 as pdfium, pytest
import intake
from lib import cjkpages as C

STRONG = {'n60': 60, 'd60': 40, 'med60': 90, 'cn': 60, 'cd': 40, 'ln2': 50, 'kana': 0, 'hangul': 0, 'han': 60}
WEAK = dict(STRONG, cn=0, cd=0, ln2=0, n60=12, d60=11)
NOTHING = dict(WEAK, n60=0, d60=0)


def hits(values, pick=(1, 2, 3), pictures=(5,), keep=(), glossary=(), marks=(), reocr=False, layer=()):
    seen = []

    def probe(pages):
        for i in pages:
            seen.append(i)
            yield i, values.get(i, NOTHING)

    h, by, rec = intake.layer_cjk_hits(
        list(pick),
        None if reocr else lambda: list(pictures),
        set(keep),
        None,
        probe,
        glossary=lambda: list(glossary),
        marks=lambda: list(marks),
        layer=layer,
    )
    return h, by, rec, seen


# ------------------------------------------------------------------ choosing the pages
@pytest.mark.parametrize(
    'line',
    [
        'Glossary',
        'gLOSsary oF tERms',
        'G L O S S A R Y',
        'Character List',
        'List of Chinese Characters',
        'A Note on Romanization',
        'Chinese Names',
        'List of Terms',
        'KANJI INDEX',
    ],
)
def test_a_heading_names_a_glossary_or_a_list_of_characters(line):
    assert C.headed(f'{line}\nabc  def')
    assert C.headed('one\ntwo\nthree\nfour\n' + line)  # a running foot
    assert not C.headed('one\ntwo\nthree\n' + line + '\nfive')  # in the body it is not a heading


def test_a_sentence_or_an_ordinary_heading_is_no_cue():
    assert not C.headed('The glossary at the end of this volume lists every term that the authors use in the text')
    assert not C.headed('Bibliography\nAdams 1990') and not C.headed('') and not C.headed(None)


def test_a_headed_page_brings_its_neighbors_and_only_pages_with_an_ocr_layer():
    texts = {10: 'Glossary\na', 11: 'b', 12: 'c', 9: 'z'}
    assert C.glossary_pages(texts, [9, 10, 11, 12, 13], None) == [9, 10, 11, 12]
    assert C.glossary_pages(texts, [10, 12], None) == [10, 12]  # 9 and 11 have no OCR layer (a digital page, a blank)


def test_a_long_glossary_keeps_the_pages_with_the_most_unread_marks():
    pages = list(range(1, 201))
    texts = {p: 'Glossary\nx' for p in pages}
    asked = []

    def marks(p):
        asked.append(p)
        return 50 if p % 4 == 0 else 1

    out = C.glossary_pages(texts, pages, marks)
    assert len(out) == C.GLOSSARY_MAX and out == sorted(out) and all(p % 4 == 0 for p in out) and len(asked) == 200
    asked.clear()
    assert (
        len(C.glossary_pages({p: 'Glossary' for p in range(1, 11)}, range(1, 11), marks)) == 10 and not asked
    )  # under the limit: never drawn


def test_pages_with_far_more_unread_marks_than_usual_are_taken_six_at_the_back_and_four_more():
    m = {p: 2 for p in range(1, 101)}
    assert C.marks_pages(m, 100) == []
    m.update({p: 100 + p for p in (10, 20, 30, 40, 50)})
    m.update({p: 60 + p // 10 for p in range(80, 90)})
    m[89] = m[88] = 70
    assert C.marks_pages(m, 100) == [20, 30, 40, 50] + [80, 81, 82, 83, 88, 89]
    assert C.marks_pages({1: 2, 2: 6}, 2) == []  # under 7 marks is never many
    assert (
        C.marks_pages({p: 40 for p in range(1, 30)}, 30) == []
    )  # marks on every page (accents, rules): nothing stands out
    assert C.marks_pages({}, 10) == []


def drawn(path, squares, covered=0):
    """One 612x792 page drawn with `squares` black 12-pt squares, the first `covered` of them under invisible text."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)
    body = b''
    for k in range(squares):
        x, y = 100 + 30 * (k % 12), 700 - 30 * (k // 12)
        body += f'{x} {y} 12 12 re f '.encode()
        if k < covered:
            body += f'BT 3 Tr /F1 18 Tf {x} {y} Td (M) Tj ET '.encode()
    pdf.add_blank_page(page_size=(612, 792))
    pg = pdf.pages[0]
    pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    pg.Contents = pdf.make_stream(body)
    pdf.save(path)
    return pdfium.PdfDocument(str(path))[0]


def test_marks_outside_the_text_are_counted_and_marks_the_text_covers_are_not(tmp_path):
    assert C.unread_marks(drawn(tmp_path / 'a.pdf', 20)) == 20
    assert C.unread_marks(drawn(tmp_path / 'b.pdf', 20, covered=20)) == 0
    assert C.unread_marks(drawn(tmp_path / 'c.pdf', 20, covered=12)) == 8
    assert C.unread_marks(drawn(tmp_path / 'd.pdf', 0)) == 0


# ------------------------------------------------------------------ what the check makes of them
def test_a_strong_glossary_page_stops_and_a_weak_one_is_only_listed():
    h, by, rec, _ = hits({31: STRONG, 32: WEAK}, glossary=(30, 31, 32))
    assert set(h) == {31} and by == {31: 'glossary page'} and rec['possible']['pages'] == [32]
    assert rec['possible']['found_by'] == {'32': 'glossary page'} and (
        rec['glossary_pages'],
        rec['glossary_checked'],
    ) == (3, 3)


def test_a_page_with_unread_marks_stops_only_on_a_strong_reading():
    h, by, rec, _ = hits({41: STRONG, 42: WEAK}, marks=(41, 42))
    assert by == {41: 'page with unread marks'} and 'possible' not in rec and rec['marks_weak'] == [42]


def test_a_kept_page_is_never_read_again_and_no_page_is_read_twice():
    h, _, _, seen = hits({31: STRONG, 41: STRONG}, keep=(31, 41), glossary=(31,), marks=(41,))
    assert not h and not {31, 41} & set(seen)
    _, by, _, seen = hits({5: STRONG, 31: STRONG, 33: WEAK}, pictures=(5, 31), glossary=(5, 31, 33), marks=(31, 33))
    assert by == {5: 'picture-like page', 31: 'picture-like page'} and sorted(seen) == sorted(set(seen))


def test_every_page_of_both_signals_is_read_so_one_keep_covers_them_all():
    h, _, _, _ = hits({p: STRONG for p in (1, 5, 30, 31, 41)}, glossary=(30, 31), marks=(41,))
    assert set(h) == {1, 5, 30, 31, 41}
    h2, _, _, _ = hits({p: STRONG for p in h}, keep=h, glossary=(30, 31), marks=(41,))
    assert not h2


def test_the_four_searches_send_their_pages_in_one_queue_and_the_run_beside_a_page_comes_after():
    calls, order = [], []

    def many(pages):
        calls.append(list(pages))
        return ((i, {31: STRONG}.get(i, NOTHING)) for i in pages)

    def listed(name, pages):
        return lambda: order.append(name) or list(pages)

    h, by, rec = intake.layer_cjk_hits(
        [1, 2, 3],
        listed('pictures', (5, 2)),
        {41},
        None,
        many,
        glossary=listed('glossary', (30, 31, 5)),
        marks=listed('marks', (41, 42, 31)),
        layer=range(1, 101),
    )
    assert calls[0] == [1, 2, 3, 5, 30, 31, 42] and order == [
        'pictures',
        'glossary',
        'marks',
    ]  # each page once, a kept one never
    assert calls[1:] == [[29, 32, 33]] and by == {31: 'glossary page'}
    assert [
        rec[k] for k in ('pages_checked', 'picture_like_checked', 'glossary_checked', 'marks_checked', 'near_checked')
    ] == [3, 2, 3, 1, 3]


def test_reocr_reads_the_sample_pages_only_as_before():
    h, _, rec, seen = hits({31: STRONG, 41: STRONG}, glossary=(31,), marks=(41,), reocr=True)
    assert not h and seen == [1, 2, 3] and not any(k.startswith(('glossary', 'marks', 'picture')) for k in rec)


# ------------------------------------------------------------------ a page found leads to the rest of its run
def test_the_run_is_followed_both_ways_past_one_gap_and_stops_at_its_ends():
    book = range(1, 101)
    v = {p: STRONG for p in (38, 39, 40, 42, 43, 44, 45)}
    v[47] = WEAK  # 41 is a picture between two pages of characters
    h, by, rec, seen = hits(v, glossary=(40,), layer=book)
    assert (
        sorted(h) == [38, 39, 40, 42, 43, 44, 45, 47]
        and by[40] == 'glossary page'
        and {by[p] for p in h if p != 40} == {'next to a page found'}
    )
    assert sorted(p for p in seen if p > 5) == list(range(36, 50)) and len(seen) == len(
        set(seen)
    )  # each page once, two past each end
    assert 'possible' not in rec and 'near_not_checked' not in rec


def test_two_weaker_pages_do_not_end_the_run_whichever_search_read_them():
    few = dict(
        STRONG, cn=34, cd=16, med60=60, n60=37, d60=16
    )  # many clear characters, too few different ones for a stop
    assert not intake.cjk_page_strong(few)
    v = {40: STRONG, 41: WEAK, 42: few, 43: STRONG, 44: dict(NOTHING, cn=4)}
    for glossary, marks in (((40,), ()), ((40, 41, 42), ()), ((40,), (41, 42))):
        h, by, rec, seen = hits(v, glossary=glossary, marks=marks, layer=range(1, 101))
        assert (
            sorted(h) == [40, 41, 42, 43]
            and by[41] == by[42] == 'next to a page found'
            and len(seen) == len(set(seen))
            and 'possible' not in rec
        )
    assert not hits({41: WEAK, 42: few}, glossary=(41, 42), layer=range(1, 101))[0]  # no confirmed page: no stop


def test_several_weak_pages_stop_the_book_together_and_three_do_not():
    h, by, rec, _ = hits({p: WEAK for p in (20, 40, 60)}, glossary=(20, 40, 60), layer=range(1, 101))
    assert not h and rec['possible']['pages'] == [20, 40, 60] and 'possible_together' not in rec
    few = dict(WEAK, n60=12, d60=11)
    h, by, rec, _ = hits(
        {**{p: WEAK for p in (20, 40, 60, 80)}, 21: few}, glossary=(20, 40, 60, 80), layer=range(1, 101)
    )
    assert (
        sorted(h) == [20, 21, 40, 60, 80] and rec['possible_together'] == [20, 40, 60, 80] and 'possible' not in rec
    )  # and the pages beside them are read
    assert by[20] == 'glossary page' and by[21] == 'next to a page found'
    h, _, rec, _ = hits(
        {20: STRONG, **{p: WEAK for p in (40, 60, 80, 90)}}, glossary=(20, 40, 60, 80, 90), layer=range(1, 101)
    )
    assert sorted(h) == [20] and rec['possible']['pages'] == [
        40,
        60,
        80,
        90,
    ]  # a strong page stops it already: the weak ones stay a notice
    h, _, rec, _ = hits({p: WEAK for p in (20, 40, 60, 80)}, glossary=(20, 40, 60, 80), keep=(20,), layer=range(1, 101))
    assert not h  # a person's Keep is not asked again


def test_handwritten_english_does_not_carry_the_run_away():
    noise = dict(NOTHING, cn=28, cd=15, n60=82, d60=17)
    maybe = dict(noise, cn=34, n60=131, d60=34)  # many uncertain characters, few different ones
    assert intake.cjk_page(maybe['n60'], maybe['d60']) and not intake.cjk_page_strong(maybe)
    h, _, rec, seen = hits({40: STRONG, **{p: noise for p in range(41, 80)}}, glossary=(40,), layer=range(1, 101))
    assert sorted(h) == [40] and max(seen) == 42
    h, _, _, seen = hits({40: STRONG, **{p: maybe for p in range(41, 80)}}, glossary=(40,), layer=range(1, 101))
    assert sorted(h) == [40, 41, 42] and max(seen) == 42  # "possible" pages beside it are named, and the run ends there


def test_a_book_with_nothing_found_reads_no_page_more():
    h, _, rec, seen = hits({32: WEAK}, glossary=(31, 32), marks=(41,), layer=range(1, 101))
    assert not h and sorted(seen) == [1, 2, 3, 5, 31, 32, 41] and 'near_checked' not in rec


def test_kept_pages_digital_pages_and_a_re_read_are_left_out():
    v = {p: STRONG for p in range(40, 46)}
    h, _, _, seen = hits(v, glossary=(41,), layer=[40, 41, 42, 44, 45], keep=(44,))
    assert sorted(h) == [40, 41, 42] and 43 not in seen and 44 not in seen
    _, _, rec, seen = hits({2: STRONG}, reocr=True, layer=range(1, 101))
    assert seen == [1, 2] and 'near_checked' not in rec


def test_a_run_past_the_limit_names_the_next_pages():
    h, _, rec, _ = hits({p: STRONG for p in range(100, 300)}, glossary=(100,), layer=range(1, 301))
    assert (
        rec['near_checked'] == intake.CJK_NEAR_MAX and rec['near_not_checked'] and min(rec['near_not_checked']) > max(h)
    )


# ------------------------------------------------------------------ language packs that are not installed
def scanned_with_a_layer(path, pages=6):
    """Full-page scans with invisible English text over them, as an earlier OCR leaves them."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)
    for _ in range(pages):
        im = pdf.make_stream(
            zlib.compress(b'\xff' * 30000),
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Image,
            Width=100,
            Height=100,
            ColorSpace=pikepdf.Name.DeviceRGB,
            BitsPerComponent=8,
            Filter=pikepdf.Name.FlateDecode,
        )
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=im), Font=pikepdf.Dictionary(F1=font))
        lines = b''.join(
            b'1 0 0 1 72 %d Tm (the harbor report lists every ship and its cargo for the year) Tj ' % (720 - 16 * k)
            for k in range(30)
        )
        pg.Contents = pdf.make_stream(b'q 612 0 0 792 0 0 cm /Im0 Do Q BT 3 Tr /F1 11 Tf ' + lines + b'ET')
    pdf.save(path)


@pytest.mark.parametrize(
    'packs, says',
    [
        ((), 'none of the Tesseract packs'),
        (('jpn', 'kor'), 'the Tesseract packs chi_tra+chi_sim are not installed'),
        (('chi_tra', 'chi_sim', 'jpn', 'kor'), None),
    ],
)
def test_packs_that_are_not_installed_are_named(tmp_path, monkeypatch, packs, says):
    scanned_with_a_layer(tmp_path / 's.pdf')
    asked = []

    def probe_each(pages, img_of, langs, n):
        asked.append(langs)
        return iter([(i, NOTHING) for i in pages])

    monkeypatch.setattr(
        intake, 'tool_versions', lambda: {'tesseract': '5.5.3', 'tesseract_langs': sorted(('eng',) + packs)}
    )
    monkeypatch.setattr(intake, 'run', lambda cmd, **kw: type('R', (), {'returncode': 0, 'stdout': '', 'stderr': ''})())
    monkeypatch.setattr(intake, 'probe_each', probe_each)
    monkeypatch.setattr(sys, 'argv', ['intake.py', str(tmp_path / 's.pdf'), str(tmp_path / 'out'), '--plan-only'])
    assert intake.main() == 0
    rec = json.loads((tmp_path / 'out' / 'intake.json').read_text(encoding='utf-8'))
    assert len(rec['triage']['pages']['ocr-layer']) == 6
    said = [f for f in rec['flags'] if 'CJK not checked' in json.dumps(f)]
    assert (len(said) == 1 and says in json.dumps(said[0])) if says else not said
    assert bool(asked) == bool(packs) and all(
        set(a.split('+')) == set(packs) for a in asked
    )  # what is installed is still used
