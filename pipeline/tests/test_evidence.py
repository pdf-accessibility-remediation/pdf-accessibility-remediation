"""test_evidence.py: what the automated checks found for each of the evaluation's 17 checks (lib/evidence.py), the six areas
and the OCR note rule (lib/release.py), and the Read Scorecard drawn from them (report_html.scorecard, review/scorecard.css).
Synthetic records; no model, nothing sent.

    python -m pytest tests/test_evidence.py -q
"""
import copy, json, os, re
import pytest
from lib import evidence as V, glance as G, release as REL
from review import manual as M
from webapp import server as W
import report_html as H
from test_evaluation import make_run, PAC, SR, _read

KEYS = [x['key'] for s in REL.SECTIONS for x in REL.CHECKLIST[s]]

def full_rec():
    """A record with a result for everything the evidence reads, and nothing wrong in it."""
    return {'document': {'pages': 9},
            'verapdf': {'before': {'failed_rules': []}, 'after': {'failed_rules': []}},
            'glance': {'safety': [{'what': label, 'ok': True} for _, label in G.SAFETY], 'needs_person': {'total': 0}},
            'intake': {'status': 'done', 'ocr': {'pages_with_ocr_text': []}},
            'workorder': {'deferrals': [], 'notes_for_reviewer': ''}, 'apply': {},
            'language_status': {'state': 'decided', 'candidates': 3},
            'verify': {'doc': {'title': 'A Made-Up Book', 'DisplayDocTitle': True, 'lang': 'en-US'},
                       'tree': {'types': {'Figure': 3, 'Table': 2, 'Link': 4, 'L': 5, 'H1': 1, 'H2': 6}, 'annotations_without_Contents': 0},
                       'figures': {'generic_or_empty': 0}, 'language': {'mismatches': 0, 'by_language': {}},
                       'wcag': {'title_generic': False, 'tables_without_header': [], 'links_generic': [], 'alt_text': {'flagged': 0, 'examples': []}}}}

def ev(rec, k): return V.evidence(rec)[k]
def without(rec, *path):
    """rec without the value at path."""
    rec = copy.deepcopy(rec); x = rec
    for p in path[:-1]: x = x[p]
    del x[path[-1]]
    return rec

# ------------------------------------------------------------------ the shape, and failing closed
def test_every_check_is_answered_and_nothing_is_changed_or_suggested():
    rec = full_rec(); before = json.dumps(rec)
    out = V.evidence(rec)
    assert list(out) == KEYS and len(KEYS) == 17 and json.dumps(rec) == before
    for e in out.values():
        assert set(e) == {'label', 'text', 'pages', 'section', 'none', 'value'} and e['label'] in V.LABELS and e['text'].endswith(('.', '"'))
        assert not e['none'] or e['label'] == V.NONE_FOUND
    assert [k for k in KEYS if out[k]['value']] == ['title_language', 'title_announced'] and out['title_language']['value']['title'] == 'A Made-Up Book'

@pytest.mark.parametrize('rec', [None, {}, [], {'verify': None}, {'verify': {'tree': {}, 'wcag': None}, 'glance': {}, 'intake': {}}])
def test_a_record_with_no_results_is_never_a_pass_or_a_zero(rec):
    out = V.evidence(rec)
    assert list(out) == KEYS
    assert {e['label'] for e in out.values()} == {V.NOT_CHECKED} and not any(e['none'] for e in out.values())

def test_one_odd_value_does_not_stop_the_other_checks(capsys):
    rec = full_rec(); rec['verify']['language']['by_language'] = 7
    out = V.evidence(rec)
    assert out['languages'] == {'label': V.NOT_CHECKED, 'text': 'What the automated check found could not be read.', 'pages': [], 'section': '', 'none': False, 'value': None}
    assert out['tables']['label'] == V.PASSED and 'evidence: languages: ' in capsys.readouterr().err

def test_the_live_glance_is_read_before_the_stored_one():
    rec = full_rec()
    assert ev(rec, 'needs_person')['label'] == V.NONE_FOUND
    e = V.evidence(rec, dict(rec['glance'], needs_person={'total': 2}))['needs_person']
    assert (e['label'], e['section']) == (V.PERSON, 'other-h') and '2 items' in e['text']

# ------------------------------------------------------------------ Must-fix #2: deferred is not "none"
@pytest.mark.parametrize('kind,tag,words', [('tables', 'Table', 'Eight tables are left as plain text'), ('lists', 'L', 'The nested lists on page 4'),
                                            ('links', 'Link', 'Printed URLs are not linked'), ('alt_text', 'Figure', 'A map needs a description'),
                                            ('formulas', 'Formula', 'The equations on page 7')])
@pytest.mark.parametrize('where', ['deferrals', 'note', 'apply'])
def test_a_kind_the_ai_deferred_is_never_none_found(kind, tag, words, where):
    rec = full_rec(); rec['verify']['tree']['types'].pop(tag, None)
    e = ev(rec, kind); assert e['label'] == V.NONE_FOUND and e['none'] is True         # nothing tagged, nothing said
    if where == 'deferrals': rec['workorder']['deferrals'] = [{'topic': 'x', 'what': words, 'why': 'unclear'}]
    elif where == 'note': rec['workorder']['notes_for_reviewer'] = words
    else: rec['apply']['deferred'] = [{'what': words, 'why': 'refused'}]
    e = ev(rec, kind)
    assert e['label'] == V.PERSON and e['none'] is False and e['section'] == 'other-h' and 'Check "Deferred."' in e['text']

def test_no_tag_and_no_list_of_deferrals_is_not_none():
    rec = without(full_rec(), 'workorder'); del rec['verify']['tree']['types']['Table']
    e = ev(rec, 'tables'); assert e['label'] == V.NOT_CHECKED and e['none'] is False

# ------------------------------------------------------------------ Must-fix #3: languages
@pytest.mark.parametrize('state,waiting,by,label', [('decided', 3, {}, V.NONE_FOUND), ('off', 0, {}, V.NONE_FOUND), ('off', 5, {}, V.NOT_CHECKED),
                                                    ('not_run', 5, {}, V.NOT_CHECKED), (None, None, {}, V.NOT_CHECKED), ('off', 5, {'fr': 2}, V.FOUND)])
def test_the_language_step_turned_off_is_not_no_other_language(state, waiting, by, label):
    rec = full_rec(); rec['language_status'] = {'state': state, 'candidates': waiting}; rec['verify']['language']['by_language'] = by
    e = ev(rec, 'languages')
    assert e['label'] == label and e['none'] is False
    if by: assert 'French (2)' in e['text'] and 'may not be tagged' in e['text']
    if state == 'off' and label == V.NOT_CHECKED: assert e['text'] == 'No passages are tagged: the language step was turned off.'

# ------------------------------------------------------------------ Must-fix #4: "Passed" needs every result
@pytest.mark.parametrize('kind,path', [('tables', ('verify', 'wcag', 'tables_without_header')), ('alt_text', ('verify', 'wcag', 'alt_text')),
                                       ('alt_text', ('verify', 'figures', 'generic_or_empty')), ('links', ('verify', 'wcag', 'links_generic')),
                                       ('links', ('verify', 'tree', 'annotations_without_Contents')), ('spot_check', ('glance', 'safety'))])
def test_a_missing_result_is_never_passed(kind, path):
    assert ev(full_rec(), kind)['label'] == V.PASSED
    e = ev(without(full_rec(), *path), kind)
    assert e['label'] in (V.FOUND, V.NOT_CHECKED) and e['none'] is False and ('not checked' in e['text'] or 'no result' in e['text'])

def test_a_problem_requires_a_person_and_names_its_pages():
    rec = full_rec(); w = rec['verify']['wcag']
    w['tables_without_header'] = [{'page': 7}, {'page': 3}]; w['alt_text'] = {'flagged': 1, 'examples': [{'page': 4}]}; w['links_generic'] = [{'page': 2}]
    out = V.evidence(rec)
    assert [(out[k]['label'], out[k]['pages']) for k in ('tables', 'alt_text', 'links')] == [(V.PERSON, [3, 7]), (V.PERSON, [4]), (V.PERSON, [2])]

def test_an_older_run_has_no_contrast_result():
    e = ev(full_rec(), 'contrast'); assert e['label'] == V.NOT_CHECKED and e['section'] == ''

def test_the_contrast_check_is_passed_on_as_it_is(monkeypatch):
    got = {'state': 'x', 'label': V.PERSON, 'text': 'Low contrast on 2 pages.', 'pages': [1, 2], 'section': 'text-contrast'}
    monkeypatch.setattr(V.contrast, 'evidence', lambda rec: got)
    e = ev(full_rec(), 'contrast'); assert {k: e[k] for k in ('label', 'text', 'pages', 'section')} == {k: got[k] for k in ('label', 'text', 'pages', 'section')}

# ------------------------------------------------------------------ OCR text: the app's own, or the PDF's
OWN = {'pages': [{'page': 1}]}
def test_ocr_text_of_either_kind_is_found():
    rec = full_rec(); e = ev(rec, 'ocr_pages'); assert e['label'] == V.NONE_FOUND and e['none'] is True
    rec['intake']['ocr_layer_test'] = OWN
    e = ev(rec, 'ocr_pages'); assert e['label'] == V.PERSON and e['none'] is False and 'OCR text of their own' in e['text']
    rec['intake']['ocr']['pages_with_ocr_text'] = [2, 5]
    e = ev(rec, 'ocr_pages'); assert e['pages'] == [2, 5] and 'The original also has' in e['text']
    assert ev(without(full_rec(), 'intake'), 'ocr_pages')['label'] == V.NOT_CHECKED

def test_not_applicable_needs_a_note_when_the_pdf_came_with_ocr_text(tmp_path):
    rec = full_rec(); rec['intake']['ocr_layer_test'] = OWN
    assert REL.found(rec)['ocr_pages'] == 'OCR text that came with the PDF'
    items = dict(SR['items'], ocr_pages={'result': 'na'}); ctx = {'n_pages': 9, 'found': REL.found(rec)}
    with pytest.raises(REL.Invalid) as e: REL.validate('screen_reader', dict(SR, items=items), ctx)
    assert list(dict(e.value.errors)) == ['items.ocr_pages.note']
    items['ocr_pages']['note'] = 'The OCR text is on blank pages.'
    assert REL.validate('screen_reader', dict(SR, items=items), ctx)['items']['ocr_pages']['result'] == 'na'
    assert REL.complete({'items': dict(SR['items'], ocr_pages={'result': 'na'})}, 'screen_reader')      # recorded before the rule: still completed

# ------------------------------------------------------------------ the areas, and the scorecard
def test_the_six_areas_hold_each_check_once():
    ks = [k for _, _, xs in REL.AREAS for k in xs]
    assert len(REL.AREAS) == 6 and sorted(ks) == sorted(KEYS) and {REL.section_of(k) for k in REL.SPEC['pac']} == {'pac'}

def record(R, sec, data, **items):
    M.record(R, sec, dict(data, items=dict(data['items'], **items)), say=lambda *a: None, batch=False)
def card(R):
    h = _read(os.path.join(R, 'review.html')); i = h.index(W.RESULTS)
    return h, h[i:h.index('</section>', i)]
def text(h): return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)).strip()
def area(c, name):
    """An area's three cells, as text."""
    row = re.search(rf'data-det="[\w-]+">{name}</span>.*?</tr>', c, re.S).group(0)
    return [text(x) for x in re.findall(r'<td[^>]*>(.*?)</td>', row)]

def test_one_part_recorded_is_incomplete_and_says_so(tmp_path):
    R = make_run(tmp_path, True); record(R, 'pac', PAC)
    h, c = card(R)
    assert 'The PAC 2026 part is completed. The Screen-Reader Test part is not recorded yet, so this picture is incomplete. All 7 checks passed.' in c
    assert area(c, 'Color and Contrast')[1:] == ['3 Pass', 'Not Asked in This Part'] and area(c, 'Figures and Math')[1:] == ['Not Asked in This Part', 'Not Recorded Yet']
    assert 'Issues Noted' not in c

def test_the_scorecard_shows_issues_notes_and_every_check(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC, contrast={'result': 'fail', 'note': 'Grey <b>captions</b> on page 3'})
    record(R, 'screen_reader', dict(SR, notes='Read aloud twice.', fields={'screen_reader': 'NVDA 2026.1', 'pages_checked': '1'}), formulas={'result': 'na'}, tables={'result': 'na'})
    stored = _read(os.path.join(R, 'release', 'checks.json')); h, c = card(R)
    assert 'Both parts of the evaluation are completed. Of 17 checks, 14 passed, 1 has an issue noted, and 2 do not apply to this book.' in c
    assert 'Issues Noted (1)' in c and c.count('Grey &lt;b&gt;captions&lt;/b&gt; on page 3') >= 2 and '<b>captions' not in h
    assert 'Screen Reader and Version: NVDA 2026.1 · Pages Checked: 1' in c and 'Other Notes: Screen-Reader Test' in c
    assert area(c, 'Color and Contrast')[1] == '1 Issue Noted 2 Pass' and area(c, 'Figures and Math')[2] == '1 Pass 1 Not Applicable'
    assert c.count('Automated Check: ') == 17 and all(H.E(REL.label(s, k)) in c for s in REL.SECTIONS for k in REL.SPEC[s])
    H.review_html(R); assert _read(os.path.join(R, 'release', 'checks.json')) == stored                  # drawing it writes nothing there

def test_not_checked_is_counted_and_never_looks_like_a_pass(tmp_path):
    R = make_run(tmp_path, True); record(R, 'pac', PAC); _, c = card(R)
    assert '1 Not Checked' in area(c, 'Whole Document')[0] or '2 Not Checked' in area(c, 'Whole Document')[0]
    assert re.findall(r'<span class="sc-(\w+)">(?:\d+ )?Not Checked</span>', c) and set(re.findall(r'<span class="sc-(\w+)">(?:\d+ )?Not Checked</span>', c)) == {'none'}
    assert '"Not Checked" means that no automated check looked at it. It does not mean that it passed.' in c

def test_results_that_do_not_count_are_named_and_not_counted(tmp_path):
    R = make_run(tmp_path, True); record(R, 'pac', PAC); record(R, 'screen_reader', SR)
    p = os.path.join(R, 'release', 'checks.json'); d = json.loads(_read(p))
    d['pac'][0]['pdf']['sha256'] = 'b' * 64; del d['screen_reader'][0]['items']['links']
    with open(p, 'w', encoding='utf-8') as f: json.dump(d, f)
    H.review_html(R); _, c = card(R)
    assert area(c, 'Whole Document')[1] == 'On a Previous Version' and area(c, 'Title and Language')[1:] == ['On a Previous Version', 'Could Not Be Read in Full']
    s = re.search(r'sc-sum">(.*?)</p>', c).group(1)
    assert ' passed' not in s and s.endswith('so this picture is incomplete.') and c.count('View Full Results') == 2 and 'sc-shown' not in c

def test_the_page_stays_one_file_with_one_script_the_app_allows(tmp_path):
    R = make_run(tmp_path, True); record(R, 'pac', PAC); h, c = card(R)
    s = re.findall(r'<script>\n(.*?)\n</script>', h, re.S)
    assert h.count('<script') - h.count('<script type="application/json"') == 1 and len(s) == 1           # a data block is not a script and "querySelectorAll('table.sc')" in s[0] and "script-src 'self' 'sha256-" in W.csp(h)
    assert H._css('scorecard.css') in h and '<link' not in h and ' src=' not in c and '<section' not in c[1:]
    assert 'sc-h' not in W.without_results(h) and 'aria-labelledby="other-h"' in W.without_results(h)     # the app's Run Page still drops it whole

def test_the_details_are_in_the_page_without_the_script_and_in_print(tmp_path):
    R = make_run(tmp_path, True); record(R, 'pac', PAC); h, c = card(R)
    rows = re.findall(r'<tr role="row" class="sc-det" id="(sc-\w+)">', c)
    assert rows == ['sc-' + a for a, _, _ in REL.AREAS] == re.findall(r'data-det="(sc-\w+)"', c)
    assert 'shut' not in c and '<button type="button" class="ftb sc-all" hidden>' in c and 'aria-expanded' not in c       # only the script folds them
    css = H._css('scorecard.css'); assert '#main .sc .sc-det.shut {display:table-row}' in css[css.index('@media print'):]
    assert all(f'role="{r}"' in c for r in ('table', 'rowgroup', 'row', 'columnheader', 'rowheader', 'cell')) and c.count('data-h="Automated Checks"') == 6
    assert '#' not in re.sub(r'/\*.*?\*/', '', css, flags=re.S).replace('#main', '')                      # colors only from the palette
    for x in re.findall(r'href="#([^"]+)"', c): assert f'id="{x}"' in h
