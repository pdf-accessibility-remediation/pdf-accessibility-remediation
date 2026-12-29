"""test_ocr_correction_lang.py: language tags on a page whose OCR text a person's correction (#210) rewrote in place (#215),
and on a page the AI's page reading rewrote (#49), which shares the code. The issue's table, on a synthetic OCRmyPDF-shaped
layer (test_cjk_page_readings.cjk_layer): a tag on a whole word, and a tag on part of a two-word run.

    python -m pytest tests/test_ocr_correction_lang.py -q

What is tested: a correction elsewhere on the page leaves both tags placed (the "whole pieces only" rule is the rewritten
runs', not the page's); a correction inside the partly tagged run keeps the tag, on the corrected word (#224); the wholly tagged word keeps
its tag when corrected to the same length and when an ʻokina makes it longer; the AI's page reading the same; verify.py
finds the page image unchanged and the text changed only by the logged rewrites.
"""

import os, sys, json

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from test_cjk_page_readings import cjk_layer  # noqa: E402
from test_ocr_corrections import corrected, run_texts  # noqa: E402
from test_language_forms import wo_of, spans  # noqa: E402

LINES_L = [['The', 'qnick', 'brown'], ['wahine kane jumpd'], ['over'], ['the', 'ohana', 'dog.']]
# MCIDs: 0 The, 1 qnick, 2 brown, 3 "wahine kane jumpd" (one run on its own line: the builder spaces runs 60 points apart),
# 4 over, 5 the, 6 ohana, 7 dog.
BASE_L = 'The qnick brown\nwahine kane jumpd\nover\nthe ohana dog.'
TAGS = wo_of([('ohana', 'haw', [[1, 6, 0, 4]]), ('kane', 'haw', [[1, 3, 7, 10]])])


def go(tmp_path, text=None, wo=None, attach=True):
    cjk_layer(str(tmp_path / 'src.pdf'), lines=LINES_L)
    return corrected(tmp_path, text=text or BASE_L, wo=wo or TAGS, attach=attach)


def tagged(out):
    """{MCID: lang} of the Spans the language step wrote (a part tag's Span holds the split-off piece's new MCID)."""
    return {m: lang for lang, ms, _par, _k in spans(out) for m in ms}


def refused(log):
    return [(r.get('mcid'), r.get('why')) for r in (log.get('language_parts') or {}).get('refused_places') or []]


def clean(v):
    return v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


def test_a_correction_elsewhere_on_the_page_leaves_both_tags_placed(tmp_path):
    src, out, log, v = go(tmp_path, BASE_L.replace('qnick', 'quick'))
    assert log['ocr_corrections']['pages'][0]['rewritten'] == 1
    t = tagged(out)
    assert t.get(6) == 'haw' and len([m for m, lg in t.items() if lg == 'haw']) == 2, (
        t,
        refused(log),
    )  # the whole word, and kane
    assert refused(log) == [] and clean(v)


def test_a_correction_inside_the_partly_tagged_run_keeps_that_tag_on_the_corrected_word(tmp_path):
    """#224: only the corrected word is written, so its place in the run is known and the tag goes on it (it was refused before)."""
    src, out, log, v = go(tmp_path, BASE_L.replace('kane', 'kāne'))
    t = tagged(out)
    m = next(m for m, lg in t.items() if m != 6)
    assert t == {6: 'haw', m: 'haw'} and run_texts(out)[m] == 'kāne'
    assert refused(log) == [] and clean(v)


def test_the_wholly_tagged_word_keeps_its_tag_when_corrected_to_the_same_length(tmp_path):
    src, out, log, v = go(tmp_path, BASE_L.replace('ohana', 'ohanā'))
    assert run_texts(out)[6] == 'ohanā ' and tagged(out).get(6) == 'haw' and refused(log) == [] and clean(v)


def test_the_wholly_tagged_word_keeps_its_tag_when_an_okina_makes_it_longer(tmp_path):
    src, out, log, v = go(tmp_path, BASE_L.replace('ohana', 'ʻohana'))
    assert run_texts(out)[6] == 'ʻohana ' and log['ocr_text_rewritten'] == {'1': [['ohana ', 'ʻohana ']]}
    assert tagged(out).get(6) == 'haw' and refused(log) == [] and clean(v), refused(log)
    assert v['language']['all_match'], v['language']


def test_the_ais_page_reading_keeps_the_tags_the_same_way(tmp_path):
    """#49 shares the code: the reading gives ohana its ʻokina (a longer word) and leaves the two-word run alone."""
    wo = dict(TAGS, page_readings=[{'page': 1, 'text': 'The qnick brown wahine kane jumpd over the ʻohana dog.'}])
    src, out, log, v = go(tmp_path, wo=wo, attach=False)
    assert log['ocr_text_rewritten'] == {'1': [['ohana ', 'ʻohana ']]}
    t = tagged(out)
    assert (
        t.get(6) == 'haw' and len([m for m, lg in t.items() if lg == 'haw']) == 2 and refused(log) == [] and clean(v)
    ), (t, refused(log))
