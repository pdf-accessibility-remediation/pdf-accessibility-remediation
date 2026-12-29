"""test_ocr_correction_languages.py: words only a person's correction of the OCR text holds reach the language step (#215).
apply.py writes the corrected words into the OCR text, so the finder (lib/langcands) reads them where they will be:
a word OCR garbled is found with its corrected letters, a word OCR missed with the word it was given to (one place, read
as a phrase: a run rewritten from OCR is tagged whole only). Synthetic pages (tests/langpdf.py), one run per word as on an
OCRmyPDF layer; the language step against a fake OpenRouter (test_name_languages.run); nothing sent.

    python -m pytest tests/test_ocr_correction_languages.py -q

What is tested: the finder reads the corrected words, its places on the OCR characters; a missed word is placed with the
word before it; a correction made from other OCR text is left out (as apply.py leaves it out); on a corrected page the AI's
page reading is not read (apply.py doesn't attach it); name_languages.py reads the run's corrections: with --reuse no
request is made, the forms decided before keep their decisions and a form only the correction holds is listed as not
decided; a live run sends the new form only through its estimate, and a request answered before is not paid again.
"""

import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
import langpdf  # noqa: E402
from lib import plpages, langcands, langreq, ocrfix  # noqa: E402
from test_name_languages import run, load, LAST, MODEL  # noqa: E402

OCR = 'The temple of Onjoji and mappo . the wahine dog'


def pieces(text=OCR):
    return [[{'text': w + ' '} for w in text.split()]]


def found(src, corrected=None, pages=None):
    sp = {'forms': {}, 'pages': pages or {}, 'corrected': corrected or {}}
    c = langcands.book(plpages.Pages(src), doc_lang='en', spoken=sp)
    return {(p['form'], p['mcid'], p['first'], p['last'], p['n']): p['class'] for p in c['places']}


def test_the_finder_reads_the_corrected_words_on_the_ocr_characters(tmp_path):
    src = langpdf.build_lines(str(tmp_path / 'b.pdf'), pieces())
    before = found(src)
    assert ('mappo', 5, 0, 4, 6) in before and not any(f.startswith('Onj') for f, *_ in before)
    fixed = OCR.replace('Onjoji', 'Onjōji').replace('mappo', 'mappō')
    after = found(src, {1: {'text': fixed, 'base': OCR}})
    assert (
        after[('Onjōji', 3, 0, 5, 7)] == ['marks'] and ('mappō', 5, 0, 4, 6) in after
    )  # the whole run, OCR's characters
    assert not any(f in ('mappo', 'Onjoji') for f, *_ in after)


def test_a_word_ocr_missed_is_placed_with_the_word_before_it(tmp_path):
    """The person adds "kāne" after "wahine": apply.py writes "wahine kāne" into that run, so the run is one place, read
    as the phrase; its classes are its words' (here Hawaiian)."""
    src = langpdf.build_lines(str(tmp_path / 'b.pdf'), pieces())
    after = found(src, {1: {'text': OCR.replace('wahine', 'wahine kāne'), 'base': OCR}})
    k = next(k for k in after if k[0] == 'wahine kāne')
    assert k[1:] == (8, 0, 5, 7) and 'hawaiian' in after[k]  # the run "wahine " whole


def test_a_correction_made_from_other_ocr_text_is_not_read(tmp_path):
    src = langpdf.build_lines(str(tmp_path / 'b.pdf'), pieces())
    stale = {
        1: {
            'text': 'A different page of Onjōji text entirely, nothing alike here',
            'base': 'A different page of Onjoji text entirely, nothing alike here',
        }
    }
    assert found(src, stale) == found(src)


def test_on_a_corrected_page_the_ais_reading_is_not_read(tmp_path):
    src = langpdf.build_lines(str(tmp_path / 'b.pdf'), pieces())
    reading = {1: OCR.replace('mappo', 'mappā')}
    assert any(k[0] == 'mappā' for k in found(src, pages=reading))
    both = found(src, {1: {'text': OCR.replace('mappo', 'mappō'), 'base': OCR}}, pages=reading)
    assert any(k[0] == 'mappō' for k in both) and not any(k[0] == 'mappā' for k in both)


def test_a_correction_that_started_from_the_ais_reading_leaves_its_other_words_to_it(tmp_path):
    """#224: apply.py attaches the reading there, on the words the person left; a word the person set back to the OCR's
    spelling is read as the OCR has it."""
    src = langpdf.build_lines(str(tmp_path / 'b.pdf'), pieces())
    read = OCR.replace('mappo', 'mappā').replace('Onjoji', 'Onjōji')
    forms = lambda text: {k[0] for k in found(src, {1: {'text': text, 'base': OCR, 'start': read}}, pages={1: read})}
    changed = forms(read.replace('wahine', 'kāne'))
    assert {'mappā', 'Onjōji', 'kāne'} <= changed and 'wahine' not in changed
    back = forms(read.replace('mappā', 'mappo'))
    assert {'mappo', 'Onjōji'} <= back and 'mappā' not in back


# ------------------------------------------------------------------ the language step (name_languages.py)
def folders(tmp_path):
    src = langpdf.build_lines(str(tmp_path / 'b.pdf'), pieces())
    A = tmp_path / '_audit'
    A.mkdir()
    json.dump(
        langcands.book(plpages.Pages(src), doc_lang='en'),
        open(A / 'lang_candidates.json', 'w', encoding='utf-8'),
        ensure_ascii=False,
    )
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    (R / 'workorder.json').write_text(json.dumps({'document': {'lang': 'en', 'title': 'T'}}))
    return src, A, R


def correct(R, text):
    (R / '_intake' / 'intake.json').write_text(
        json.dumps(
            {
                'review': {
                    'ocr_corrections': [
                        {
                            'page': 1,
                            'text': text,
                            'base': OCR,
                            'reviewer': 'Kim',
                            'date': '2026-12-03',
                            'text_sha256': ocrfix.sha(text),
                        }
                    ]
                }
            },
            ensure_ascii=False,
        )
    )


def forms(R):
    return {p['form'] for p in langreq.expand(load(R / 'workorder.json').get('language_parts'))}


def test_reuse_keeps_decided_forms_and_lists_a_form_only_the_correction_holds_as_not_decided(tmp_path, monkeypatch):
    src, A, R = folders(tmp_path)
    calls = run(src, A, R, monkeypatch)
    assert len(calls) == 1 and forms(R) == {'mappo'}
    correct(R, OCR.replace('wahine', 'wahine kāne'))
    assert run(src, A, R, monkeypatch, '--reuse') == [] and LAST['exit'] is None  # no request
    lr = load(R / 'language_run.json')
    assert forms(R) == {'mappo'} and lr['cost_usd'] == 0.004  # decided before: kept, not paid again
    assert lr['not_decided'] == 1 and 'over the spoken text' in lr['candidates']  # "wahine kāne": listed, not decided
    lp = load(R / 'workorder.json')['language_parts']
    assert any(f.get('form') == 'wahine kāne' and not f.get('tag') for f in lp.get('forms') or []), lp.get('forms')


def test_a_live_run_sends_the_new_form_through_its_estimate_and_pays_once(tmp_path, monkeypatch):
    src, A, R = folders(tmp_path)
    run(src, A, R, monkeypatch)
    correct(R, OCR.replace('wahine', 'wahine kāne'))
    assert run(src, A, R, monkeypatch, '--dry-run') == [] and load(R / 'language_estimate.json')['to_send'] == 1
    calls = run(src, A, R, monkeypatch)
    sent = [it['form'] for c in calls for it in json.loads(json.loads(c)['messages'][1]['content'])['items']]
    assert sent == ['wahine kāne'] and forms(R) == {'mappo', 'wahine kāne'}  # only the new form is asked about


def test_a_decision_from_before_the_correction_is_kept_whichever_model_made_it(tmp_path, monkeypatch):
    """#227: another model is named after the correction: it gets only the new form, and the record names both."""
    src, A, R = folders(tmp_path)
    run(src, A, R, monkeypatch)
    lr = load(R / 'language_run.json')
    lr['model'] = lr['requests'][0]['model'] = 'other/model'
    (R / 'language_run.json').write_text(json.dumps(lr))
    correct(R, OCR.replace('wahine', 'wahine kāne'))
    calls = run(src, A, R, monkeypatch)
    sent = [it['form'] for c in calls for it in json.loads(json.loads(c)['messages'][1]['content'])['items']]
    assert sent == ['wahine kāne'] and forms(R) == {'mappo', 'wahine kāne'}
    lr = load(R / 'language_run.json')
    assert (
        lr['model'] == json.loads(calls[0])['model'] != 'other/model'
        and lr['earlier_models'] == ['other/model']
        and lr['cost_usd'] == 0.008
    )
    assert run(src, A, R, monkeypatch) == [] and load(R / 'language_run.json')['earlier_models'] == [
        'other/model'
    ]  # and on the next run


def test_after_a_correction_the_model_that_answered_goes_on(tmp_path, monkeypatch):
    """#227 (240r F10): the answers kept after a correction have no request in the record. With no model named, the record still names the
    model that gave them, however often the step runs, and a new word goes to it; also when another model was named in between and failed."""
    monkeypatch.delenv('LANGUAGE_MODEL', raising=False)
    src, A, R = folders(tmp_path)

    def step(model=None, reply=None):
        calls = run(src, A, R, monkeypatch, model=model, reply=reply)
        assert LAST['exit'] is None
        lr = load(R / 'language_run.json')
        return [json.loads(c)['model'] for c in calls], lr['model'], lr.get('earlier_models')

    assert step('other/model') == (['other/model'], 'other/model', None)
    correct(R, OCR.replace('dog', 'dogs'))  # no new form: every answer is kept
    for _ in range(3):
        assert step() == ([], 'other/model', None)
    assert run(src, A, R, monkeypatch, '--reuse') == [] and step() == ([], 'other/model', None)
    correct(R, OCR.replace('wahine', 'wahine kāne'))
    saved = (R / 'language_run.json').read_text()
    assert step() == (['other/model'], 'other/model', None) and forms(R) == {'mappo', 'wahine kāne'}
    d = json.loads(saved)
    del d['carried_model']
    (R / 'language_run.json').write_text(json.dumps(d))  # a record made before the key
    assert step() == (['other/model'], 'other/model', None)
    (R / 'language_run.json').write_text(saved)
    fail = lambda body, n: OSError('no reply')
    sent, named, earlier = step(MODEL, reply=fail)
    assert (
        set(sent) == {MODEL}
        and (named, earlier) == (MODEL, ['other/model'])
        and step() == (['other/model'], 'other/model', None)
    )


@pytest.mark.parametrize('how', ['Ctrl-C', 'killed'])
def test_the_answers_kept_after_a_correction_survive_an_interruption(tmp_path, monkeypatch, how):
    """#227: the step is stopped while the new word's request is out. The answers from before the correction are in the record from the start,
    so the next try sends the new word only."""
    src, A, R = folders(tmp_path)
    run(src, A, R, monkeypatch)
    before = load(R / 'language_run.json')['decisions']
    assert len(before) == 1
    correct(R, OCR.replace('wahine', 'wahine kāne'))
    out = {}

    def stop(body, n):
        out['record'] = (R / 'language_run.json').read_text(encoding='utf-8')
        raise KeyboardInterrupt

    try:
        run(src, A, R, monkeypatch, reply=stop)
    except KeyboardInterrupt:
        pass
    if how == 'killed':
        (R / 'language_run.json').write_text(
            out['record'], encoding='utf-8'
        )  # what was on disk while the request was out
    lr = load(R / 'language_run.json')
    assert lr['decisions'] == before and lr['carried_model'] == MODEL
    sent = [
        it['form']
        for c in run(src, A, R, monkeypatch)
        for it in json.loads(json.loads(c)['messages'][1]['content'])['items']
    ]
    lr = load(R / 'language_run.json')
    assert (
        sent == ['wahine kāne']
        and forms(R) == {'mappo', 'wahine kāne'}
        and before.items() <= lr['decisions'].items()
        and len(lr['stopped_in_flight']) == 1
    )


def test_later_language_run_carries_found_in_corrections_decisions_from_reviewed_workorder(tmp_path, monkeypatch):
    """#215 review 03 L1: forms decided by a person under "Found in OCR Corrections" (tagged or left untagged) in
    workorder.json are carried by form key into a later language step of the same run (live and --reuse), so they are never
    asked or paid again; undecided or newly corrected forms still go to the AI. Another run made from the saved reply gets
    the AI's decisions only (#227): a person's decision isn't an AI answer and is never moved to another run."""
    from review import core

    src, A, R = folders(tmp_path)
    run(src, A, R, monkeypatch)  # initial run: mappo decided
    fixed = OCR.replace('Onjoji', 'Onjōji').replace('wahine', 'wahine kāne')
    correct(R, fixed)
    wo = load(R / 'workorder.json')
    found_rows = core.correction_forms(src, [{'page': 1, 'text': fixed, 'base': OCR}], wo['language_parts'], 'en')
    core.add_correction_rows(wo, found_rows)
    items = core.build_items(wo, {'source': {'pages': 1, 'file': 'b.pdf'}})
    by = {it['label']: it for it in items if it['kind'] == core.LANG_KIND}
    # Person tags "wahine kāne" as haw, leaves "Onjōji" untagged
    reviewed = core.apply_decisions(
        wo,
        items,
        {
            by['wahine kāne']['id']: {'status': 'changed', 'value': 'haw'},
            by['Onjōji']['id']: {'status': 'rejected'},
        },
    )
    (R / 'workorder.json').write_text(json.dumps(reviewed, ensure_ascii=False, indent=1), encoding='utf-8')
    # 1. --reuse in the same run folder carries both decisions (0 not_decided, no AI call)
    assert run(src, A, R, monkeypatch, '--reuse') == [] and LAST['exit'] is None
    assert load(R / 'language_run.json')['not_decided'] == 0
    assert forms(R) == {'mappo', 'wahine kāne'}
    # 2. --response-file in a new run folder: the AI's decision only; the two a person decided are listed, not asked
    R2 = tmp_path / 'run2'
    (R2 / '_intake').mkdir(parents=True)
    (R2 / '_intake' / 'intake.json').write_text(
        (R / '_intake' / 'intake.json').read_text(encoding='utf-8'), encoding='utf-8'
    )
    (R2 / 'workorder.json').write_text(json.dumps({'document': {'lang': 'en', 'title': 'T'}}), encoding='utf-8')
    assert run(src, A, R2, monkeypatch, '--response-file', str(R / 'language_run.json')) == [] and LAST['exit'] is None
    assert load(R2 / 'language_run.json')['not_decided'] == 2
    assert forms(R2) == {'mappo'}
    # 3. Live run in R after adding a third form ("mālama"): only "mālama" is sent to the AI
    (R / 'workorder.json').write_text(json.dumps(reviewed, ensure_ascii=False, indent=1), encoding='utf-8')
    correct(R, fixed.replace('temple', 'mālama'))
    assert run(src, A, R, monkeypatch, '--dry-run') == [] and load(R / 'language_estimate.json')['to_send'] == 1
    calls = run(src, A, R, monkeypatch)
    sent = [it['form'] for c in calls for it in json.loads(json.loads(c)['messages'][1]['content'])['items']]
    assert sent == ['mālama'] and forms(R) == {'mappo', 'wahine kāne', 'mālama'}
