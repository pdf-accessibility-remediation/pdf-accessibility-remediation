"""#227: the characters read on a page against the OCR language a person chose: beside the choice (a run's page, a batch PDF's row), with the
estimate after the pages were read again, and in the OCR findings. A note never blocks, changes no choice and names no language as the
right one. Made-up counts, no book content.

    python -m pytest tests/test_language_fit.py -q
"""
import json, os, re, subprocess
import pytest
from lib import intakerows as I
from webapp import batches as BT, books as BK, jobs, lang as LG, newrun as NR, runs as RN
from test_dates import js_runner
from test_reread_app import one_run, stopped
from test_webapp import setup, settings  # noqa: F401
from test_webapp_home import pdf_bytes

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = 'eng+chi_tra+chi_sim+jpn+kor'
FIRST = {'han_only': True, 'evidence': {'text_layer': {'han': 50}}}                                   # languages.json, before any OCR
HAN, KANA, HANGUL, NOTHING = ({'han': 14, 'kana': 0, 'hangul': 0}, {'han': 9, 'kana': 5, 'hangul': 0}, {'han': 0, 'kana': 0, 'hangul': 14}, {'han': 0, 'kana': 0, 'hangul': 0})
pages = lambda ps: ', '.join(f'PDF {p}' for p in ps)
SURE = re.compile(r'\b(is|are) (in )?(Chinese|Korean|Japanese)\b|choose Chinese|use Chinese|chi_|jpn|\bwe\b', re.I)            # what no note may say


def layer(counts, named=None, packs=PACKS):
    """What intake records about the pages its check named. counts: {page: characters}, or None for a record made before they were kept."""
    named = sorted(counts) if named is None else named
    return {'cjk_probe': {'langs': packs} if packs else {}, 'cjk_on_images': {'pages': named, **({'script_counts': {str(p): v for p, v in counts.items()}} if counts else {})}}

def again(new, language='jpn+eng', not_repaired=None, unclear=None, counts=None, named=None):
    """An intake record after the pages were read again."""
    return {'status': 'done', 'ocr_layer_test': layer(counts if counts is not None else {p: HAN for p in new}, named=named),
            'reread': {'language': language, 'read': sorted(new), 'scope': 'pages', 'scripts': {str(p): v for p, v in new.items() if v}, 'compared': len(new), 'not_repaired': not_repaired or {}, 'unclear': unclear or {}}}

# ---- what the check saw, before a choice
def test_only_han_on_every_named_page():
    assert I.han_only({'ocr_layer_test': layer({5: HAN, 9: HAN})}) == [5, 9]
    assert I.han_only({'ocr_layer_test': layer({5: HAN, 9: NOTHING})}) == [5, 9]                      # a weak page: nothing clear was read there

@pytest.mark.parametrize('it', [
    {'ocr_layer_test': layer({5: HAN, 9: KANA})}, {'ocr_layer_test': layer({5: HAN, 9: HANGUL})}, {'ocr_layer_test': layer({5: {**HAN, 'kana': 1}})},      # mixed; a single kana is enough
    {'ocr_layer_test': layer({5: NOTHING})}, {'ocr_layer_test': layer({5: HAN}, named=[5, 9])}, {'ocr_layer_test': layer(None, named=[5])},            # nothing read; one page not counted; an old record
    {'ocr_layer_test': layer({5: {'han': 14}})}, {'ocr_layer_test': layer({5: HAN}, packs='eng+chi_tra')}, {'ocr_layer_test': layer({5: HAN}, packs=None)},      # no Japanese pack: no kana could be read
    {'ocr_layer_test': {'cjk_on_images': {'pages': [5], 'cjk_script': {'5': 'han'}}, 'cjk_probe': {'langs': PACKS}}},                              # "han" alone can stand beside a few kana
    {'ocr_layer_test': None}, {}])
def test_no_note_without_the_evidence(it): assert I.han_only(it) is None and LG.unsure(it or {'x': 1}) is None

def test_the_note_is_plain_and_names_no_right_language():
    t = LG.unsure({'ocr_layer_test': layer({5: HAN, 9: HAN})}); assert '5' in t and '9' in t and 'no Japanese kana' in t and 'A list of names may have none' in t
    assert 'don\'t show whether a text is Chinese or Japanese' in t and not SURE.search(t.replace('whether a text is Chinese or Japanese', '')), t
    assert LG.unsure(lj=FIRST).startswith('Han characters and no Japanese kana were read. ') and LG.unsure(lj={**FIRST, 'han_only': False}) is None and LG.unsure(lj={}) is None

@pytest.mark.parametrize('ev', [
    {'text_layer': {'han': 50, 'kana': 3}}, {'text_layer': {'han': 50, 'hangul': 1}}, {'scan_scripts': {'han': 3}, 'stray_readings': [{'page': 4, 'script': 'kana'}]},      # too few to count, or one page set aside: still kana
    {'scan_scripts': {'han': 2}, 'scan_pages': [{'page': 3, 'script': 'Han'}, {'page': 4, 'script': 'Japanese', 'orient_conf': 0.5}]}, {}, None])                     # a weak Japanese reading counted as Han; no evidence kept
def test_the_first_look_gives_no_note_with_any_sign_of_kana(ev): assert LG.unsure(lj={'han_only': True, 'evidence': ev}) is None

def test_the_first_look_as_intake_records_it():
    import collections, intake
    page = lambda p, s, c=9.0: {'page': p, 'script': s, 'orient_conf': c, 'script_conf': 2.0}; look = lambda *ps: intake.suggest_language(collections.Counter(), 0, list(ps))
    assert LG.unsure(lj=look(page(1, 'Han'), page(2, 'Latin'))) and LG.unsure(lj=look(page(1, 'HanT')))
    weak = look(page(1, 'Han'), page(2, 'Japanese', 0.1)); assert weak['han_only'] and LG.unsure(lj=weak) is None
    stray = look(*[page(p, 'Han') for p in range(1, 9)], page(9, 'Japanese')); assert stray['han_only'] and LG.unsure(lj=stray) is None

def mark(R, counts):
    f = R / '_intake' / 'intake.json'; j = json.loads(f.read_text()); j['ocr_layer_test']['cjk_probe'] = {**(j['ocr_layer_test'].get('cjk_probe') or {}), 'langs': PACKS}
    if counts: j['ocr_layer_test']['cjk_on_images']['script_counts'] = {str(p): v for p, v in counts.items()}
    f.write_text(json.dumps(j))

def test_a_runs_question_carries_it_and_every_answer_is_still_taken(setup, monkeypatch):
    s, R = one_run(setup, monkeypatch); assert 'unsure' not in LG.question(s, str(R))                        # a stop from before the counts
    mark(R, {5: HAN, 9: KANA}); assert 'unsure' not in LG.question(s, str(R)); mark(R, {5: HAN, 9: HAN}); q = LG.question(s, str(R))
    assert 'PDF' in q['unsure'] or 'page' in q['unsure']; assert q['suggested'] is None and [c[0] for c in q['choices']][0] == LG.KEEP      # nothing chosen, nothing taken away
    a = NR.answer_language(s, 'bk/First', str(R), 'jpn+eng', '', True, {'scope': 'pages', 'pages': '5, 9'}); assert a['env_set']['OCR_LANG'] == 'jpn+eng'

def test_a_batch_row_carries_it_and_use_for_all_names_the_pdfs(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra']); s = settings(setup)
    for n in 'abc': (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'): jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    B = setup / 'runs' / 'batches' / 'Spring'; stopped(B / 'a'); mark(B / 'a', {5: HAN, 9: HAN})
    for n, han in (('b', True), ('c', False)):
        (B / n / '_intake').mkdir(parents=True, exist_ok=True); (B / n / '_intake/languages.json').write_text(json.dumps({'needs_ocr': True, 'ask': True, 'pages_to_ocr': 3, 'found': 'cjk', 'suggestion': None, 'han_only': han, 'evidence': FIRST['evidence']}))
    q = {b['name']: b['language'] for b in BT.state(s, 'Spring')['books']}; assert 'unsure' in q['a'] and 'unsure' in q['b'] and 'unsure' not in q['c']
    r = BT.answer_all(s, 'Spring', 'jpn+eng'); assert r['unsure'] == ['Book b'] and r['left'] == ['Book a'] and len(r['jobs']) == 2

def test_use_for_all_says_nothing_for_another_language(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra']); s = settings(setup); [(setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}')) for n in 'ab']
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'): jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    f = setup / 'runs/batches/Spring/b/_intake'; f.mkdir(parents=True, exist_ok=True); (f / 'languages.json').write_text(json.dumps({'needs_ocr': True, 'ask': True, 'found': 'cjk', **FIRST}))
    assert 'unsure' not in BT.answer_all(s, 'Spring', 'chi_tra+eng')

# ---- after the pages were read again
def test_read_as_japanese_without_any_kana():
    it = again({5: HAN, 9: KANA}); f = I.language(it); assert list(f) == [5] and 'no Japanese kana' in f[5] and '14 Han characters' in f[5] and 'A list of names may have none' in f[5] and not SURE.search(f[5].replace('read as Japanese', ''))
    it = again({5: HAN}, counts={5: KANA}); assert 'where the check read 5 kana' in I.language(it)[5]
    assert I.language(again({5: HAN}, language='chi_tra+eng')) == {} and I.language(again({5: KANA})) == {} and I.language(again({5: HANGUL})) == {}

def test_the_pages_named_are_known_after_only_these_pages():
    """The way chosen first on the page: intake then leaves the pages out of its check, so the record has no `cjk_on_images`, and only `reread.proposed` says which were named."""
    from lib import reread
    it = again({4: HAN, 5: HAN, 6: NOTHING, 7: HAN}, not_repaired={'6': {'seen': 46, 'written': 0}}); it['ocr_layer_test'] = {'verdict': 'usable', 'cjk_probe': {'langs': PACKS, 'kept_pages_skipped': [4, 5, 6, 7]}}
    it['reread']['proposed'] = {'4': reread.NEXT, '5': reread.NAMED, '6': reread.NAMED}; f = I.language(it); assert list(f) == [5, 6] and 'no Japanese kana' in f[5] and f[6] == I.NO_FIT      # not 4 (a neighbor) or 7 (added by a person)
    it['reread']['proposed'] = {'4': reread.NEXT}; assert I.language(it) == {}

def test_every_character_missed_in_any_language():
    for lang in ('jpn+eng', 'chi_tra+eng', 'kor+eng'):
        it = again({5: NOTHING}, lang, {'5': {'seen': 46, 'written': 0}}); assert I.language(it) == {5: I.NO_FIT} and not SURE.search(I.NO_FIT)
    assert I.language(again({5: KANA}, not_repaired={'5': {'seen': 46, 'written': 14}})) == {}               # few, not none, and with kana: the count says it

def test_no_note_about_a_page_that_was_not_checked_or_not_counted():
    assert I.language(again({5: HAN, 6: HAN}, named=[5])).keys() == {5}                                  # 6 was not named by the check
    assert I.language(again({5: None})) == {} and I.language({'status': 'done', 'reread': {'read': [5], 'language': 'jpn'}}) == {}                # read again, not compared; an older record
    for x in ({}, {'reread': None}, {'reread': {'scripts': None, 'not_repaired': None}, 'ocr_layer_test': {'cjk_on_images': {'pages': [5]}}}): assert I.language(x) == {}

def test_the_findings_the_page_cards_and_the_estimate_agree():
    it = again({5: HAN, 9: NOTHING, 11: HAN}, not_repaired={'9': {'seen': 46, 'written': 0}, '11': {'seen': 40, 'written': 14}}); f, = [x for x in I.findings(it, pages) if x['name'] == I.MISSING]
    assert f['detail'] == '2 pages where characters still seem to be missing and 3 pages where the language chosen may not fit (PDF 5, PDF 9, PDF 11)'
    said = {ps[0]: t for t, ps in f['lines']}; assert sorted(said) == [5, 9, 11] and len(f['lines']) == 3                            # one line a page
    assert said[9].endswith(I.NO_FIT) and '0 of about 46' in said[9] and 'It was read as Japanese' in said[11] and said[5].startswith('PDF 5: it was read as Japanese')
    cards = I.page_notes(it); assert sorted(cards) == [5, 9, 11] and any('may not fit' in x for x in cards[9]) and any('no Japanese kana' in x for x in cards[5])

def test_the_estimate_says_it_before_anything_is_spent(tmp_path):
    R = tmp_path / 'r'; (R / '_intake').mkdir(parents=True); put = lambda it: (R / '_intake/intake.json').write_text(json.dumps(it))
    assert LG.reread_note(str(R)) is None; put(again({5: KANA})); assert LG.reread_note(str(R)) is None
    put(again({5: HAN, 6: HAN, 9: NOTHING}, not_repaired={'9': {'seen': 46, 'written': 0}})); t = LG.reread_note(str(R))
    assert 'On PDF 9 the new OCR text holds none' in t and 'PDF 5-6 were read as Japanese' in t and 'start a new run of this PDF' in t and not SURE.search(t.replace('were read as Japanese', ''))
    put({**again({5: HAN}), 'status': 'stopped'}); assert LG.reread_note(str(R)) is None

def test_a_batch_says_it_beside_its_cost(setup, monkeypatch):
    s = settings(setup); [(setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}')) for n in 'ab']
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'): jobs.update(s['jobs'], j['id'], status='done', exit=0)
    f = setup / 'runs/batches/Spring/a/_intake'; f.mkdir(parents=True, exist_ok=True); (f / 'intake.json').write_text(json.dumps(again({5: HAN})))
    n, = BT.state(s, 'Spring')['totals']['reread_notes']; assert n['name'] == 'Book a' and 'PDF 5 was read as Japanese' in n['words']
    (f / 'intake.json').write_text(json.dumps(again({5: KANA}))); assert BT.state(s, 'Spring')['totals']['reread_notes'] == []

# ---- the pages' own code
JS = ('webapp/panel.js', 'webapp/batch.js')
src = lambda f: open(os.path.join(HERE, f), encoding='utf-8').read()
def part(f): t = src(f); return t[t.index('function unsureAttr('):t.index('// #227: which pages are read again')]
def test_the_two_pages_have_the_same_rule(): assert part(JS[0]) == part(JS[1])

@pytest.mark.parametrize('f', JS)
def test_the_note_comes_and_goes_with_the_choice(f):
    run = js_runner()
    if run is None: pytest.skip('no JavaScript engine (node or jsc) runs here')
    code = "var say = typeof console !== 'undefined' && console.log ? console.log.bind(console) : print; var P = {textContent: '', className: ''}; const $ = id => id === 'L-unsure' ? P : null; const esc = x => String(x).replace(/\"/g, '&quot;');\n" + part(f) + '''
    var out = []; const q = {unsure: 'N'}, sel = {id: 'L', dataset: {unsure: 'N'}, value: ''};
    for (const v of ['', 'keep', 'chi_tra+eng', 'jpn+eng', 'kor+eng', 'jpn_vert+jpn+eng', 'keep']) { sel.value = v; unsureShow(sel); out.push(P.textContent + '|' + P.className); }
    out.push(unsureAttr({}, 'L') + unsurePart({}, 'L')); out.push(unsureAttr(q, 'L')); out.push(unsurePart(q, 'L')); unsureShow({id: 'X', dataset: {}, value: 'jpn'}); say(JSON.stringify(out));'''
    r = subprocess.run(run + [code], capture_output=True, text=True, timeout=30); assert r.returncode == 0, r.stderr
    off, on = '|', 'N|pp-warn-t'; out = json.loads(r.stdout.strip().splitlines()[-1]); assert out[:7] == [off, off, off, on, off, on, off] and out[7] == ''
    assert out[8] == ' data-unsure="N" aria-describedby="L-unsure"' and out[9] == '<p id="L-unsure" role="status"></p>'

# ---- the OCR Text section draws the same words, and "Ready to Ship?" asks for no more than before
def test_the_ocr_section_repeats_it_and_the_gate_is_the_same(tmp_path):
    from lib import glance; from review import ocr as O
    R = tmp_path / 'r'; (R / '_intake').mkdir(parents=True); it = again({5: HAN, 9: KANA}); it['ocr_layer_test']['verdict'] = 'usable'; it['triage'] = {'pages': {'ocr-layer': [5, 9]}}
    plain = again({5: KANA, 9: KANA}); plain['ocr_layer_test']['verdict'] = 'usable'; plain['triage'] = it['triage']
    (R / '_intake/intake.json').write_text(json.dumps(it)); lines = [t for r in O.to_check(str(R)) for t, ps in r['lines'] if ps == [5]]; assert len(lines) == 1 and 'no Japanese kana' in lines[0]
    assert glance.ocr_review_needed(it) == glance.ocr_review_needed(plain) and glance.ocr_layer_flagged(it) == glance.ocr_layer_flagged(plain)
    (R / '_intake/intake.json').write_text(json.dumps(plain)); assert O.to_check(str(R)) is None
