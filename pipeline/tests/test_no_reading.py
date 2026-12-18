"""test_no_reading.py: #227 parts 4 and 5. Words the AI was asked to read and gave no reading for are listed, every one, when
the language filter then drops them; a running head the pipeline hid is not called a mismatch. Synthetic; no network.

    python -m pytest tests/test_no_reading.py -q
"""
import json, os, subprocess, sys
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
from test_review_group_approval import run_api  # noqa: E402
from test_lang_actualtext_split import _apply_verify, _locate, _part  # noqa: E402
from review import core  # noqa: E402
from lib import langfilter  # noqa: E402

def form(i, word, *pages): return {'id': i, 'form': word, 'group': 'unknown', 'places': [{'page': p} for p in pages]}

def test_only_unread_words_the_filter_dropped_are_listed_and_none_is_cut(monkeypatch):
    monkeypatch.setattr(langfilter, '_place_context', lambda p, w: 'words around')
    many = [form(i, f'sa{i}J7siira', i + 1, i + 2) for i in range(120)]
    fs = [*many, form(200, 'dhamma', 3), form(201, 'Homo sa5J7siira', 4), form(202, 'see sa7J7siira; here', 9), form(203, 'x~y', 1)]
    flt = {'kept': [fs[120]], 'dict_forms': [], 'excluded': {'forms': {'scientific': [{'form': 'Homo sa5J7siira'}], 'fragments': []}}}
    asked = [f['form'] for f in many] + ['dhamma', 'never in the book']
    n = langfilter.without_reading(fs, flt, asked, ['sa0J7siira'])
    assert (n['asked'], n['no_reading'], n['count']) == (122, 121, 120) and len(n['forms']) == 120            # no cut at 20 or 50
    assert [x['form'] for x in n['forms'][:2]] == ['sa1J7siira', 'sa2J7siira'] and n['forms'][0]['pages'] == [2, 3]
    phrase, = [x for x in n['forms'] if x['form'] == 'see sa7J7siira; here']                                  # a word inside a longer passage
    assert phrase['words'] == ['sa7J7siira'] and phrase['pages'] == [9]
    assert not {x['form'] for x in n['forms']} & {'dhamma', 'Homo sa5J7siira', 'x~y'}                         # kept, a scientific name, never sent
    assert langfilter.without_reading(fs, flt, asked, asked) is None                                          # every word read: no line
    assert langfilter.without_reading(fs, flt, [], []) is None

BAD = 'pani~ads'
def test_a_saved_answer_with_one_reading_removed_makes_the_line(tmp_path):
    langpdf.build(str(tmp_path / 'book.pdf'), [{'tag': 'H1', 'text': 'Chapter One'}, {'text': f'They read the {BAD} and the dhamma today.'}])
    (tmp_path / 'reply.txt').write_text(json.dumps({'model': 'm', 'choices': [{'message': {'content': json.dumps({'document': {'lang': 'en', 'title': 'Synthetic language test'}})}, 'finish_reason': 'stop'}],
                                                    'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3}}))
    (tmp_path / 'book.language.json').write_text(json.dumps({'schema': 'language-run/1', 'decisions': {}}))
    R = tmp_path / 'run'; run_api(tmp_path, R, REVIEW='1', LANG_REPLY=str(tmp_path / 'book.language.json'))
    def language_step(readings):
        run = json.loads((R / 'run.json').read_text()); run['ocr_words'] = {'list': {'1': BAD, '2': 'dhamma'}}; (R / 'run.json').write_text(json.dumps(run))
        for name in ('workorder.json', 'workorder.ai.json'):
            w = json.loads((R / name).read_text()); w['ocr_words'] = readings; (R / name).write_text(json.dumps(w))
        p = subprocess.run([sys.executable, 'name_languages.py', str(R / '_audit'), str(R), '--pdf', str(tmp_path / 'book.pdf'), '--response-file', str(tmp_path / 'book.language.json')],
                           capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env={k: v for k, v in os.environ.items() if k != 'OPENROUTER_API_KEY'})
        assert p.returncode == 0, p.stdout + p.stderr
        return json.loads((R / 'language_run.json').read_text()).get('no_reading'), p.stdout
    both = [{'id': '1', 'text': BAD, 'reads': 'paniṣads'}, {'id': '2', 'text': 'dhamma', 'reads': 'dhamma'}]
    got, said = language_step(both); assert got is None and 'no usable reading' not in said
    got, said = language_step(both[1:])
    assert got['count'] == 1 and got['forms'][0]['form'] == BAD and got['forms'][0]['pages'] == [1] and '1 of 2 words sent' in said
    assert core.no_reading_info(str(R))['forms'] == got['forms']                                              # the review page, before the first review
    for name in ('workorder.json', 'workorder.ai.json'):                                                      # the synthetic ids name no word of this digest
        w = json.loads((R / name).read_text()); w.pop('ocr_words'); (R / name).write_text(json.dumps(w))
    run = json.loads((R / 'run.json').read_text()); run.pop('saved_stop', None); (R / 'run.json').write_text(json.dumps(run))         # this test changed the saved files itself
    ai = json.loads((R / 'workorder.ai.json').read_text()); items = json.loads((R / 'review_items.json').read_text())['items']
    core.finish(str(R), ai, core.apply_decisions(ai, items, {}), 'Kim', '2026-12-18', 'page', decisions={}, items=items, gap_default='synthetic test book')
    run_api(tmp_path, R); rec = json.loads((R / 'record.json').read_text()); md = (R / 'review.md').read_text()
    assert '| OCR words sent for a reading were read | **CHECK** | 1 word form left out of the language check: the AI gave no usable reading for 1 of the 2 words sent' in md
    assert '**OCR words with no reading (1 word form):**' in md and f'- "{BAD}" · PDF 1' in md
    i, = [x for x in rec['glance']['issues'] if x['text'].startswith('OCR words with no reading')]
    assert i['pages'] == [1] and i['topic'] == 'OCR and Text' and i['where']['title'] == 'Language Tags'
    assert core.no_reading_info(str(R))['count'] == 1                                                         # and in a later review

def test_a_hidden_running_head_is_not_a_mismatch(tmp_path):
    runs = [{'text': 'They read the sutta today.'}, {'text': 'KARMA AND REBIRTH 45'}]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en'); a, b = _locate(src, 1, 'KARMA'); c, d = _locate(src, 0, 'sutta')
    parts = [_part(1, 0, c, d, 'pi'), _part(1, 1, a, b, 'sa-Latn')]
    hide = {'artifacts': {'text_rules': [{'regex': '^KARMA AND REBIRTH [0-9]+$', 'band': 'any', 'pages': [1, 1]}]}}
    _, _, log, v = _apply_verify(tmp_path, runs, parts, 'hidden', hide); lp = log['language_parts']
    assert dict(lp['refused']) == {'the text is hidden from screen readers': 1} and [s['text'] for s in lp['spans']] == ['sutta'], log
    assert v['text_pages_changed'] == [] and v['language']['all_match']
    far = _part(1, 1, 500, 505, 'sa-Latn')                                                                    # a real mismatch keeps its own words
    _, _, log, _ = _apply_verify(tmp_path, runs, [far], 'shown'); assert dict(log['language_parts']['refused']) == {'the characters do not line up with the text': 1}
