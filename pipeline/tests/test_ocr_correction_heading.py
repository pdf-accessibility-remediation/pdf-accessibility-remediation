"""test_ocr_correction_heading.py: bookmarks and a heading's own spoken text follow a person's correction of the OCR text
(#215), and bookmarks follow the AI's page reading (#49). The issue's synthetic heading: the OCR read "Tbe Voyage Home",
the person corrected it to "The". An OCRmyPDF-shaped layer (test_cjk_page_readings.cjk_layer) whose first line is an H1.

    python -m pytest tests/test_ocr_correction_heading.py -q

What is tested: the bookmark built from the heading carries the person's words, and the AI's reading's; a heading with
its own spoken text ("Tbe Voyage Home", from the work order) has it corrected to "The Voyage Home", also in capitals; where
the spoken text joins words or reads a ligature as its letters, the corrected words still take the OCR's place;
rule 1 holds for every spoken text written (verify.py); the page image is unchanged.
"""

import os, sys, json
import pikepdf

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from test_cjk_page_readings import cjk_layer  # noqa: E402
from test_ocr_corrections import corrected, run_texts  # noqa: E402

LINES_H = [['Tbe', 'Voyage', 'Home'], ['the', 'lazy', 'dog.']]
BASE_H = 'Tbe Voyage Home\nthe lazy dog.'
FIXED_H = 'The Voyage Home\nthe lazy dog.'


def heading_layer(path, lines=LINES_H):
    """cjk_layer's page, its first line's three runs under an H1 and the rest under a P (both under the Document)."""
    cjk_layer(path, lines=lines)
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        doc = p.Root.StructTreeRoot.K[0]
        para = doc.K[0]
        ks = list(para.K)
        h = p.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name.H1, P=doc, Pg=para.Pg, K=pikepdf.Array(ks[:3])
            )
        )
        para.K = pikepdf.Array(ks[3:])
        doc.K = pikepdf.Array([h, para])
        arr = p.Root.StructTreeRoot.ParentTree.Nums[1]
        for i in range(3):
            arr[i] = h
        p.save(path)
    with pikepdf.open(path) as p:
        return f'{p.Root.StructTreeRoot.K[0].K[0].objgen[0]} 0'


def go(tmp_path, text=FIXED_H, spoken=None, wo=None, attach=True):
    ref = heading_layer(str(tmp_path / 'src.pdf'))
    w = dict(wo or {})
    if spoken:
        w['actual_text'] = [{'obj': ref, 'text': spoken}]
    return corrected(tmp_path, text=text, wo=w, attach=attach)


def bookmarks(path):
    with pikepdf.open(path) as p, p.open_outline() as o:
        return [x.title for x in o.root]


def heading(path):
    with pikepdf.open(path) as p:
        h = p.Root.StructTreeRoot.K[0].K[0]
        return str(h.get('/ActualText')) if '/ActualText' in h else None


def test_the_bookmark_carries_the_persons_correction(tmp_path):
    src, out, log, v = go(tmp_path)
    assert run_texts(out)[0] == 'The ' and bookmarks(out) == ['The Voyage Home']
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


def test_the_bookmark_follows_the_ais_page_reading(tmp_path):
    """#49: the reading gives "Hōme" its mark; the bookmark is built from the rewritten heading."""
    wo = {'page_readings': [{'page': 1, 'text': 'Tbe Voyage Hōme the lazy dog.'}]}
    src, out, log, v = go(tmp_path, wo=wo, attach=False)
    assert log['ocr_text_rewritten'] == {'1': [['Home ', 'Hōme ']]} and bookmarks(out) == ['Tbe Voyage Hōme']


def test_a_headings_spoken_text_carries_the_corrected_words(tmp_path):
    src, out, log, v = go(tmp_path, spoken='Tbe Voyage Home')
    assert heading(out) == 'The Voyage Home' and bookmarks(out) == ['The Voyage Home']
    (it,) = log['spoken_text']['items']
    assert (
        it['outcome'] == 'whole'
        and it['spoken'] == 'The Voyage Home'
        and it['why'] == 'its page text was rewritten from OCR'
    )
    assert log['actual_text_checked']['corrected'] == [
        {'obj': it['obj'], 'page': 1, 'spoken': 'Tbe Voyage Home', 'now': 'The Voyage Home'}
    ]
    assert v['spoken_text']['all_match'] and v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [], v[
        'spoken_text'
    ]


def test_spoken_text_in_capitals_keeps_its_capitals(tmp_path):
    src, out, log, v = go(tmp_path, spoken='TBE VOYAGE HOME')
    assert heading(out) == 'THE VOYAGE HOME' and v['spoken_text']['all_match']


def test_spoken_text_that_joins_words_keeps_its_spacing(tmp_path):
    """Rule 1 lets a spoken text differ from the print in spacing: "TbeVoyage Home". The person's correction splits the
    first word in two; the spoken text takes the corrected words where the OCR's were, its own spacing kept elsewhere."""
    src, out, log, v = go(tmp_path, text='The Old Voyage Home\nthe lazy dog.', spoken='TbeVoyage Home')
    assert heading(out) == 'The OldVoyage Home' and bookmarks(out) == [
        'The OldVoyage Home'
    ]  # a bookmark reads the spoken text
    assert v['spoken_text']['all_match'], v['spoken_text']


def test_a_ligature_in_the_corrected_word_is_read_as_its_letters(tmp_path):
    """Rule 1 reads a printed ligature as its letters (NFKC): the spoken text "Tbe Voyage fisb" for the printed "ﬁsb". The
    person corrects "ﬁsb" to "ﬁsh": the spoken text becomes "Tbe Voyage fish", its letters spelled out as they were."""
    heading_layer(str(tmp_path / 'src.pdf'), lines=[['Tbe', 'Voyage', '\ufb01sb'], ['the', 'lazy', 'dog.']])
    with pikepdf.open(str(tmp_path / 'src.pdf')) as p:
        ref = f'{p.Root.StructTreeRoot.K[0].K[0].objgen[0]} 0'
    src, out, log, v = corrected(
        tmp_path,
        text='Tbe Voyage \ufb01sh\nthe lazy dog.',
        wo={'actual_text': [{'obj': ref, 'text': 'Tbe Voyage fisb'}]},
    )
    (it,) = log['spoken_text']['items']
    assert heading(out) == 'Tbe Voyage fish' and it['outcome'] == 'whole', it
    assert v['spoken_text']['all_match'] and v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [], v[
        'spoken_text'
    ]


def test_a_heading_with_no_correction_keeps_its_spoken_text_as_before(tmp_path):
    src, out, log, v = go(tmp_path, spoken='TbeVoyage Home', attach=False)
    assert (
        heading(out) == 'TbeVoyage Home'
        and bookmarks(out) == ['TbeVoyage Home']
        and 'corrected' not in log['actual_text_checked']
    )


def test_spoken_text_the_same_as_the_print_is_kept_whole_on_a_corrected_page(tmp_path):
    """Spoken text that only repeats the printed words is "not needed" (#180) on a page nobody corrected (above); on a
    corrected page it is kept whole with the corrected words, as on a page the AI's reading rewrote (#49): the narrowing
    reads the OCR text, which no longer holds what was compared."""
    src, out, log, v = go(tmp_path, spoken='Tbe Voyage Home')
    (it,) = log['spoken_text']['items']
    assert heading(out) == 'The Voyage Home' and (it['outcome'], it['why']) == (
        'whole',
        'its page text was rewritten from OCR',
    )
    assert v['spoken_text']['all_match']
