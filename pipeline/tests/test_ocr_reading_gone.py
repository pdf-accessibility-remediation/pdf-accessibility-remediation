"""test_ocr_reading_gone.py: an AI reading that was rejected after a person's correction was saved leaves no word behind, also beside a word
the person typed and in a line without spaces (#224). Made-up words, synthetic pages, no model.

    python -m pytest tests/test_ocr_reading_gone.py -q
"""
import pytest
from test_ocr_correction_start import O, finish, finished_run, held, readings_only, save, squeeze, BASE, CJK_READ, KINDS, LINE_READ, READ, LINE, cjk_layer, corrected, go, heard, ocrfix, run_texts, unharmed

OCR = 'na mea kahiko ka aina nui'.split(); START = 'nā mea kahiko\nka ʻāina nui'
@pytest.mark.parametrize('text, readings, want', [
    ('nā pua mea kahiko\nka ʻāina nui', [], ('na mea kahiko\nka aina nui', 'na pua mea kahiko\nka aina nui')),              # typed after it
    ('nā mea kahiko\nka hou ʻāina nui', [], ('na mea kahiko\nka aina nui', 'na mea kahiko\nka hou aina nui')),              # typed before it
    ('nā pua mea kahiko\nka ʻāina nui', ['nā mea kahiko ka ʻāina nui'], (START, 'nā pua mea kahiko\nka ʻāina nui')),         # approved: it stays
    ('nā pua mea kahiko\nka ʻāina nui', ['nā'], ('nā mea kahiko\nka aina nui', 'nā pua mea kahiko\nka aina nui')),          # one of the two rejected
    ('nāpua kahiko\nka ʻāina nui', [], ('nā mea kahiko\nka aina nui', 'nāpua kahiko\nka aina nui')),                       # joined with it: the person's own word
    ('nā pua mea kahiko\nka ‘āina nui', ['nā mea kahiko ka ‘āina nui'], (START, 'nā pua mea kahiko\nka ‘āina nui'))])         # another mark for the ʻokina is the same reading
def test_a_reading_that_is_gone_leaves_neither_text(text, readings, want):
    assert ocrfix.withdrawn(OCR, START, text, readings) == want
@pytest.mark.parametrize('ocr, start, readings, forms', [
    (["k'e3"], "k'ê3", [], [("k'e", "k'ê")]), (["wai4-k'e1"], "wai4-k'ê1", [], [("k'e", "k'ê")]),                 # a form is read inside a longer OCR word
    (["'ohi'a"], 'ʻōhiʻa', [], [("ohi'a", 'ʻōhiʻa')]), (['Hawaii,'], 'Hawaiʻi,', [], [('Hawaii', 'Hawaiʻi')]), (['a', '0'], 'ao', ['ua ao ka la'], []), (["!'aona"], '!ʻpaona', ['ka paona'], [])])                        # a page reading has the OCR's word breaks and marks
def test_a_reading_that_still_stands_is_kept(ocr, start, readings, forms):
    assert ocrfix.withdrawn(ocr + ['nui'], start + ' nui', start + ' hou nui', readings, forms) == (start + ' nui', start + ' hou nui')
    assert ocrfix.withdrawn(ocr + ['nui'], start + ' nui', start + ' hou nui', []) == (' '.join(ocr) + ' nui', ' '.join(ocr) + ' hou nui')
def test_digits_whose_font_map_was_corrected_are_no_reading():
    assert ocrfix.withdrawn(['a', '\uf731\uf732', 'viida'], 'a 12 vāda', 'a 12 new vāda', []) == ('a 12 viida', 'a 12 new viida')
@pytest.mark.parametrize('was, now, want', [('放', '始', '圖書館每日開始'), ('毎日', '晚日', '圖書館晚日開放'), ('開放', '開放今', '圖書館每日開放今'), ('館', '管', '圖書管每日開放')])
def test_in_a_line_without_spaces_only_the_persons_letters_stay(was, now, want):
    old = [''.join(x) for x in LINE]
    assert ocrfix.withdrawn(old, LINE_READ, LINE_READ.replace(was, now), [])[1] == want + '\n時間早上九黠'

@KINDS
@pytest.mark.parametrize('was, now', [('nā', 'nā pua'), ('nā', 'pua nā'), ('ʻāina', 'ʻāina hou'), ('ʻāina', 'hou ʻāina'), ('Hawaiʻi', 'Hawaiʻi hou')])
def test_a_word_typed_beside_a_rejected_reading(tmp_path, kind, was, now):
    plain = {'nā': 'na', 'ʻāina': 'aina', 'Hawaiʻi': 'Hawaii'}[was]
    got, out, log = go(tmp_path, kind, READ.replace(was, now), wo={})
    for t in heard(out): assert t == ' '.join(BASE.replace(plain, now.replace(was, plain), 1).split())
def test_a_chinese_line_in_the_pdf(tmp_path):
    cjk_layer(str(tmp_path / 'src.pdf'), lines=LINE, spaced=True)
    src, out, log, v = corrected(tmp_path, text=LINE_READ.replace('放', '始'), start=LINE_READ, wo={}); unharmed(v)
    assert ''.join(''.join(run_texts(out).values()).split()) == '圖書館每日開始時間早上九黠'

@pytest.mark.parametrize('now', ['nā pua', 'pua nā'])
def test_the_box_has_the_text_the_pdf_has(tmp_path, now):
    out, log = readings_only(tmp_path, 'ocrmypdf'); R = finished_run(tmp_path, 'ocrmypdf', out, log); save(R, O.starting(R, 1).replace('nā', now))
    finish(R, tmp_path, 'approved'); assert squeeze(O.opening(R, 1)[1]) == squeeze(READ.replace('nā', now))
    finish(R, tmp_path, 'rejected'); start, text = O.opening(R, 1)
    assert squeeze(start) == squeeze(READ.replace('nā', 'na')) and squeeze(text) == squeeze(READ.replace('nā', now.replace('nā', 'na')))
    finish(R, tmp_path, 'approved'); assert squeeze(O.opening(R, 1)[1]) == squeeze(READ.replace('nā', now))      # approved again: it is back
