"""test_correction_language_rows.py: #215 part 2. Words only a person's correction of the OCR text holds become rows of
the review page's "Languages" section, under "Found in OCR Corrections", when the correction is saved: no AI answer and no
language-step request; a person decides them, and "Finish review" tags what was decided. A form already in the work
order is not listed again (it keeps its decision); editing or removing the correction finds the rows again. "Add a word
form" finds words only a correction holds. A synthetic OCRmyPDF-shaped page (tests/test_cjk_page_readings.cjk_layer);
no book content, nothing sent.

    python -m pytest tests/test_correction_language_rows.py -q
"""

import os, sys, json, threading, subprocess
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from review import core, addform  # noqa: E402
from lib import langcands, langreq, ocrfix, plpages  # noqa: E402
from test_cjk_page_readings import cjk_layer  # noqa: E402

LINES = [['The', 'temple', 'of', 'Onjoji'], ['and', 'mappō', 'and', 'cane']]
BASE = 'The temple of Onjoji\nand mappō and cane'
FLOW_ID = ocrfix.sha(BASE)  # the text the page's box started from, sent with every save
FIXED = 'The temple of Onjōji\nand mappō and kāne'  # two words only the correction holds; mappō is the OCR's own


def page(tmp_path):
    p = str(tmp_path / 'b.pdf')
    cjk_layer(p, lines=LINES, spaced=True)
    return p


def ai_lp(pdf):
    """The AI's language_parts as the language step writes them: the OCR's own forms (here mappō), tagged."""
    found = langcands.book(plpages.Pages(pdf), doc_lang='en')
    fs = langreq.forms(found['places'])
    assert [f['form'] for f in fs] == ['mappō']
    lp = {'version': 2, 'forms': [], 'parts': []}
    for i, f in enumerate(fs):
        lp['forms'].append(
            {
                'key': f'{f["group"]}|{f["form"]}',
                'form': f['form'],
                'group': f['group'],
                'class': f['class'],
                'lang': 'ja-Latn',
                'confidence': 'high',
                'why': 'language',
                'tag': True,
                'places': len(f['places']),
            }
        )
        lp['parts'] += [[p['page'], p['mcid'], p['first'], p['last'], i] for p in f['places']]
    return lp


DIGEST = {'source': {'pages': 1, 'file': 'b.pdf'}}


def rows(wo):
    return [it for it in core.build_items(wo, DIGEST) if it['kind'] == core.LANG_KIND]


def test_words_only_the_correction_holds_are_rows_a_person_decides(tmp_path):
    pdf = page(tmp_path)
    wo = {'language_parts': ai_lp(pdf)}
    found = core.correction_forms(pdf, [{'page': 1, 'text': FIXED, 'base': BASE}], wo['language_parts'], 'en')
    assert sorted(f['form'] for f in found) == ['Onjōji', 'kāne'] and all(f['pages'] == [1] for f in found)
    core.add_correction_rows(wo, found)
    its = rows(wo)
    by = {it['label']: it for it in its}
    assert set(by) == {'mappō', 'Onjōji', 'kāne'}
    new = [by['Onjōji'], by['kāne']]
    assert {core.lang_group(it) for it in new} == {core.LANG_CORRECTED} and core.lang_group(
        by['mappō']
    ) == 'Japanese (Romanized)'
    assert all(it['ai'] is None for it in new)  # no AI answer: never tagged undecided
    s = core.language_summary(core.build_items(wo, DIGEST))
    assert [g['group'] for g in s['groups']][-1] == core.LANG_CORRECTED  # with the other person-only folds, at the end
    r = core.language_rows(core.build_items(wo, DIGEST), core.LANG_CORRECTED)['rows']
    assert {x['found_in'] for x in r} == {core.FOUND_IN} and all(x['corrected_pages'] == [1] for x in r)
    assert {x['form']: x['snippet'] for x in r}[
        'kāne'
    ] == 'The temple of Onjōji and mappō and [kāne]'  # the corrected words around it
    assert langreq.expand(wo['language_parts']) and {p['form'] for p in langreq.expand(wo['language_parts'])} == {
        'mappō'
    }
    out = core.apply_decisions(
        wo, core.build_items(wo, DIGEST), {by['kāne']['id']: {'status': 'changed', 'value': 'haw'}}
    )
    tagged = {(p['form'], p['lang']) for p in langreq.expand(out['language_parts'])}
    assert tagged == {('mappō', 'ja-Latn'), ('kāne', 'haw')}  # Onjōji, not decided, stays untagged
    lr = core.language_review(core.build_items(wo, DIGEST), {by['kāne']['id']: {'status': 'changed', 'value': 'haw'}})
    assert lr['not_reviewed'] == 2  # mappō and Onjōji: Language Tags stays Not Reviewed


def test_a_form_already_in_the_work_order_is_not_listed_again(tmp_path):
    pdf = page(tmp_path)
    lp = ai_lp(pdf)
    lp['forms'].append(
        {
            'key': 'hawaiian|kāne',
            'form': 'kāne',
            'group': 'hawaiian',
            'class': ['hawaiian'],
            'lang': 'haw',
            'confidence': 'high',
            'why': 'language',
            'tag': True,
            'places': 0,
        }
    )
    found = core.correction_forms(pdf, [{'page': 1, 'text': FIXED, 'base': BASE}], lp, 'en')
    assert [f['form'] for f in found] == ['Onjōji']


def test_rows_are_dropped_and_found_again(tmp_path):
    pdf = page(tmp_path)
    wo = {'language_parts': ai_lp(pdf)}
    before = json.dumps(wo, sort_keys=True)
    core.add_correction_rows(
        wo, core.correction_forms(pdf, [{'page': 1, 'text': FIXED, 'base': BASE}], wo['language_parts'], 'en')
    )
    assert len(wo['language_parts']['forms']) == 3
    core.drop_correction_rows(wo)
    assert json.dumps(wo, sort_keys=True) == before  # the AI's own rows as they were
    one = BASE.replace('cane', 'kāne')  # the correction edited: one word now
    core.add_correction_rows(
        wo, core.correction_forms(pdf, [{'page': 1, 'text': one, 'base': BASE}], wo['language_parts'], 'en')
    )
    assert [it['label'] for it in rows(wo) if core.lang_group(it) == core.LANG_CORRECTED] == ['kāne']
    assert core.correction_forms(pdf, [], wo['language_parts'], 'en') == []
    assert (
        core.correction_forms(pdf, [{'page': 1, 'text': FIXED, 'base': BASE}], None, 'en') == []
    )  # no language step: no rows
    stale = 'A different page of the book read again with Onjōji in it'
    assert (
        core.correction_forms(pdf, [{'page': 1, 'text': stale, 'base': stale.replace('ō', 'o')}], ai_lp(pdf), 'en')
        == []
    )


def test_add_a_word_form_finds_a_word_only_a_correction_holds(tmp_path):
    pdf = page(tmp_path)
    plain = addform.Search(pdf, ai_lp(pdf), labels={})
    assert plain.find('kāne')['state'] == 'not_found'
    s = addform.Search(pdf, ai_lp(pdf), labels={}, corrected={1: {'text': FIXED, 'base': BASE}})
    r = s.find('kāne')
    assert r['state'] == 'found' and len(r['places']) == 1 and r['places'][0]['page'] == 1, r
    for x in (plain, s):
        x.close()


# ------------------------------------------------------------------ the review server: saved, rows at once, Finish
@pytest.fixture
def R(tmp_path, monkeypatch):
    from test_ocr_verdict import intake

    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src = page(tmp_path)
    R = tmp_path / 'run'
    (R / '_intake').mkdir(parents=True)
    core.save(str(R / '_intake' / 'intake.json'), intake(pages=1))
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    core.save(str(R / 'workorder.ai.json'), {'schema': 'workorder/0.1', 'language_parts': ai_lp(src)})
    core.prepare(str(R), src)
    return R


def test_a_saved_correction_lists_its_words_at_once_and_finish_tags_the_decided_ones(R, monkeypatch):
    from test_review_acrobat import call, start

    monkeypatch.setenv('OPENROUTER_API_KEY', '')  # nothing could be sent
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/ocr/text/1.json')
        assert st == 200 and json.loads(b)['flow'] == BASE
        st, b, _ = call(port, '/ocr-correction', {'page': 1, 'text': FIXED, 'reviewer': 'Kim', 'flow_id': FLOW_ID})
        got = json.loads(b)
        assert st == 200, got
        g = {x['group']: x for x in got['languages']['groups']}
        assert g[core.LANG_CORRECTED]['count'] == 2
        import urllib.parse

        st, b, _ = call(port, '/languages.json?group=' + urllib.parse.quote(core.LANG_CORRECTED))
        rs = json.loads(b)['rows']
        assert (
            st == 200
            and sorted(r['form'] for r in rs) == ['Onjōji', 'kāne']
            and all(r['found_in'] == core.FOUND_IN for r in rs)
        ), rs
        st, b, _ = call(
            port,
            '/ocr-correction',
            {'page': 1, 'text': BASE.replace('cane', 'kāne'), 'reviewer': 'Kim', 'flow_id': FLOW_ID},
        )
        assert {x['group']: x for x in json.loads(b)['languages']['groups']}[core.LANG_CORRECTED]['count'] == 1
        st, b, _ = call(port, '/lang-find', {'form': 'kāne'})
        r = json.loads(b)
        assert st == 200 and r['state'] in ('listed', 'found'), r  # found by the search too
        st, b, _ = call(
            port,
            '/finish',
            {
                'reviewer': 'Kim',
                'decisions': {'language:hawaiian|kāne': {'status': 'changed', 'value': 'haw'}},
                'additions': [],
                'accept_unreviewed': True,
                'gaps_ack': {'h1': 'later', 'figures_without_alt': 'later', 'no_title': 'later', 'title_kept': 'later'},
            },
        )
        assert st == 200 and json.loads(b).get('finished'), b
    finally:
        t.join(15)
    wo = core.load(str(R / 'workorder.json'))
    f = {x['form']: x for x in wo['language_parts']['forms']}
    assert (f['kāne']['lang'], f['kāne']['tag'], f['kāne']['found_in']) == ('haw', True, core.FOUND_IN)
    assert {(p['form'], p['lang']) for p in langreq.expand(wo['language_parts'])} == {
        ('mappō', 'ja-Latn'),
        ('kāne', 'haw'),
    }


def test_the_group_box_keeps_its_earlier_try_marks_after_a_saved_correction(R, monkeypatch):
    """#227 F12: the page's first load and a saved correction's answer both say which of the group's suggestions are from an earlier try."""
    from test_review_acrobat import call, start

    wo = core.load(str(R / 'workorder.ai.json'))
    lp = wo['language_parts']
    lp['forms'] += [
        {
            **lp['forms'][0],
            'key': f'unknown|{w}',
            'form': w,
            'group': 'unknown',
            'lang': 'aly',
            'evidence': 'an Anindilyakwa word',
            'places': 0,
        }
        for w in ('emeba', 'yiraka')
    ]
    core.save(str(R / 'workorder.ai.json'), wo)
    core.prepare(str(R), str(R.parent / 'b.pdf'))
    core.save(
        str(R / 'language_run.json'),
        {'older_answers': {'unknown|emeba': {'answer': {}, 'used': True}, 'unknown|yiraka': {'answer': {}}}},
    )
    marked = lambda d: [(x['form'], bool(x.get('older'))) for c in d['languages']['code_conflicts'] for x in c['rows']]
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        page = call(port, '/')[1].decode()
        first = json.JSONDecoder().raw_decode(page, page.index('{"book"'))[0]
        assert marked(first) == [('emeba', True), ('yiraka', False)]
        st, b, _ = call(port, '/ocr-correction', {'page': 1, 'text': FIXED, 'reviewer': 'Kim', 'flow_id': FLOW_ID})
        assert st == 200 and marked(json.loads(b)) == marked(first), b
    finally:
        call(
            port,
            '/finish',
            {
                'reviewer': 'Kim',
                'decisions': {},
                'additions': [],
                'accept_unreviewed': True,
                'gaps_ack': {'h1': 'later', 'figures_without_alt': 'later', 'no_title': 'later', 'title_kept': 'later'},
            },
        )
        t.join(15)


def test_the_page_shows_the_rows_and_counts_only_rows_listed_now():
    """The row's line; a saved correction's answer reloads the section; a choice for a row whose correction was removed
    stays saved but is not counted (the header's "Languages: n of m decided", the sidebar, the Finish dialog);
    progressLang() strips the Languages suffix when LANGS.total drops to 0 (review 03 L3)."""
    src = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert (
        src.count(f"'{core.LANG_CORRECTED}'") == 1 and f'in "{core.LANG_CORRECTED}"' in src
    )  # the fold's name as the server sends it (#224)
    assert (
        "'Found in the corrected OCR text of ' + (r.corrected_pages || []).map(p => 'PDF ' + esc(p)).join(', ') + '. No AI suggestion'"
        in src
    )
    assert 'if (b.languages && !OCR_ONLY) langAfterCorrection(b.languages);' in src
    assert (
        'return Math.max(0, ((DATA.languages || {}).total || 0) - langDecided());' in src
        and 'const n = langDecided();' in src
    )
    assert "else if (el) el.textContent = el.textContent.replace(/ · [Ll]anguages: .*$/, '');" in src
    assert (
        "tested in Chrome\\'s reader, macOS Preview and Adobe Acrobat on macOS; NVDA, JAWS and Adobe Acrobat on Windows not yet tested"
        in src
    )


def test_untaggable_found_in_corrections_row_is_marked_after_save_and_at_startup(tmp_path, monkeypatch):
    """#215 review 03 M3: a "Found in OCR Corrections" place on a run untag['runs'] knows can't be tagged (here inside a
    Formula tag) is marked untaggable before Finish, both after POST /ocr-correction and when the server opens with the
    correction already saved."""
    import pikepdf, urllib.parse
    from test_ocr_verdict import intake
    from test_review_acrobat import call, start

    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setenv('OPENROUTER_API_KEY', '')
    src = page(tmp_path)
    with pikepdf.open(src, allow_overwriting_input=True) as pk:
        p_ = pk.Root.StructTreeRoot.K[0].K[0]
        form = pk.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Formula, P=p_, K=pikepdf.Array([p_.K[7]]))
        )
        p_.K[7] = form
        pk.Root.StructTreeRoot.ParentTree.Nums[1][7] = form
        pk.save(src)
    run_dir = tmp_path / 'run'
    (run_dir / '_intake').mkdir(parents=True)
    core.save(str(run_dir / '_intake' / 'intake.json'), intake(pages=1))
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(run_dir / '_audit')],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    core.save(str(run_dir / 'workorder.ai.json'), {'schema': 'workorder/0.1', 'language_parts': ai_lp(src)})
    core.prepare(str(run_dir), src)
    # 1. After POST /ocr-correction
    port, t, _ = start(run_dir, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/ocr-correction', {'page': 1, 'text': FIXED, 'reviewer': 'Kim', 'flow_id': FLOW_ID})
        assert st == 200, b
        st, b, _ = call(port, '/languages.json?group=' + urllib.parse.quote(core.LANG_CORRECTED))
        by = {r['form']: r for r in json.loads(b)['rows']}
        assert st == 200 and by['kāne']['ptag'] == 0 and len(by['kāne'].get('untag') or []) == 1, by['kāne']
        assert by['Onjōji']['ptag'] == 1 and not by['Onjōji'].get('untag'), by['Onjōji']
        call(port, '/cancel', {})
    finally:
        t.join(15)
    # 2. At startup with the correction already saved
    port2, t2, _ = start(run_dir, monkeypatch, 'mac')
    try:
        st, b, _ = call(port2, '/languages.json?group=' + urllib.parse.quote(core.LANG_CORRECTED))
        by2 = {r['form']: r for r in json.loads(b)['rows']}
        assert st == 200 and by2['kāne']['ptag'] == 0 and len(by2['kāne'].get('untag') or []) == 1, by2['kāne']
        assert by2['Onjōji']['ptag'] == 1 and not by2['Onjōji'].get('untag'), by2['Onjōji']
        call(port2, '/cancel', {})
    finally:
        t2.join(15)
