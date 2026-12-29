"""Review 25 (Patrick's rule): every number and list the review page and review.md show about language tags matches what
the executor tagged in the current result. apply.py records every refused place (no limit) with its word form's key and
place id, or its source; the places a fixed-rule run holds; the fixed rule's spans by language. lib/langresult.py reads
them, report.py and the review page show them. Replaces round 40's test_spoken_places.py (its guess by page, run and
language is gone)."""

import json, os, subprocess, sys

import pikepdf
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
import langpdf  # noqa: E402
from lib import langreq, langboxes, langresult  # noqa: E402
from review import core, addform  # noqa: E402

SPOKEN = langreq.SPOKEN_WHY


def run(script, *args, cwd=PIPE):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, script), *map(str, args)],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    return r


def elem_of(pdf, m):
    return pdf.Root.StructTreeRoot.ParentTree.Nums[1][m]


def edit(path, fn):
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        fn(pdf)
        pdf.save(path)
    return path


def lp(forms, parts):
    return {'version': 2, 'forms': forms, 'parts': parts}


def applied(tmp_path, runs, forms, parts, fn=None):
    """apply.py on a small PDF (fn edits it first); returns its language log and the work order."""
    src = langpdf.build(str(tmp_path / 'src.pdf'), runs)
    if fn:
        edit(src, fn)
    w = {'language_parts': lp(forms, parts)}
    wo = tmp_path / 'workorder.json'
    wo.write_text(json.dumps(w))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    return json.load(open(out + '.log.json'))['language_parts'], w, src, out


# ------------------------------------------------------------------ C: exact matching, recorded by the executor


def test_two_forms_in_one_refused_heading_run_each_get_their_own_place(tmp_path):
    """Review 25 M1: two forms of one language in one run under spoken text: each refusal carries its own form's key and
    place id (round 40's guess gave both to the first form)."""

    def fn(pdf):
        elem_of(pdf, 0).ActualText = pikepdf.String('Demons and Maras')

    forms = [
        {'key': 'x|Maras', 'form': 'Maras', 'lang': 'sa-Latn', 'tag': True, 'places': 1},
        {'key': 'x|Devas', 'form': 'Devas', 'lang': 'sa-Latn', 'tag': True, 'places': 1},
    ]
    log, w, _, _ = applied(
        tmp_path,
        [{'text': 'Devas and Maras', 'tag': 'H1'}, {'text': 'plain words'}],
        forms,
        [[1, 0, 10, 14, 0], [1, 0, 0, 4, 1]],
        fn,
    )
    assert log['record'] == 2
    got = {(x['key'], x['pid'], x['why']) for x in log['refused_places']}
    assert got == {('x|Maras', '1:0.10-14', SPOKEN), ('x|Devas', '1:0.0-4', SPOKEN)}
    r = langresult.read(w['language_parts'], log)
    assert r['exact'] and {k: (len(e['tagged']), list(e['refused'])) for k, e in r['forms'].items()} == {
        'x|Maras': (0, ['1:0.10-14']),
        'x|Devas': (0, ['1:0.0-4']),
    }


def test_a_fixed_rule_refusal_is_not_counted_against_a_word_form(tmp_path):
    """A kana run under spoken text is refused for the fixed rule (source 'rule'), never for the word form in the next run;
    a kana run tagged by the rule is counted by language (rule_spans)."""

    def fn(pdf):
        elem_of(pdf, 0).ActualText = pikepdf.String('to')

    forms = [{'key': 'x|Maras', 'form': 'Maras', 'lang': 'sa-Latn', 'tag': True, 'places': 1}]
    log, w, _, _ = applied(
        tmp_path,
        [{'text': 'と', 'font': 'F2'}, {'text': 'Maras came'}, {'text': 'と', 'font': 'F2'}],
        forms,
        [[1, 1, 0, 4, 0]],
        fn,
    )
    assert [(x.get('source'), x['mcid']) for x in log['refused_places']] == [('rule', 0)]
    r = langresult.read(w['language_parts'], log)
    assert r['forms']['x|Maras']['tagged'] == ['1:1.0-4'] and r['other_refused'] == 1
    assert langresult.rule_spans(log['spans']) == {'ja': {'kana': 1}}


def test_a_place_inside_a_fixed_rule_run_is_recorded_and_not_counted_twice(tmp_path):
    """review 25 D: a form's place covering a kana run the rule tags whole is the rule's span (dropped_by_local_rule): it
    is recorded (local_rule_places, the rule's language) and the form doesn't count it."""
    forms = [{'key': 'x|to', 'form': 'と', 'lang': 'ja', 'tag': True, 'places': 1}]
    log, w, _, _ = applied(tmp_path, [{'text': 'と', 'font': 'F2'}], forms, [[1, 0, 0, 0, 0]])
    assert log['dropped_by_local_rule'] == 1
    assert log['local_rule_places'] == [
        {'page': 1, 'mcid': 0, 'key': 'x|to', 'pid': '1:0.0-0', 'text': 'と', 'lang': 'ja', 'form_lang': 'ja'}
    ]
    e = langresult.read(w['language_parts'], log)['forms']['x|to']
    assert e['tagged'] == [] and e['rule'] == {'1:0.0-0': 'ja'}


def test_every_reason_the_executor_records_has_plain_words():
    """Review 25 N1: each reason apply.py passes to lang_refuse (directly, through run_at, or plan_phrase's no()) is worded."""
    import ast
    import pipesrc

    # apply.py, and each module of lib/ that refuses a place or works out why: other modules return three values too
    marks = ('lang_refuse(', 'refuse_unit(', 'def plan_phrase(', 'def run_at(')
    steps = [text for text in pipesrc.under('apply.py', 'lib').values() if any(mark in text for mark in marks)]
    nodes = [node for text in steps for node in ast.walk(pipesrc.parsed(text))]
    takes = {}  # what refuses a place -> which of its arguments is the reason
    for node in nodes:
        if isinstance(node, ast.FunctionDef) and node.name.lstrip('_') in ('lang_refuse', 'refuse_unit'):
            takes[node.name] = [a.arg for a in node.args.args].index('why')
    assert len(takes) == 2
    given = []
    for node in nodes:
        if isinstance(node, ast.Call) and (name := ast.unparse(node.func).split('.')[-1]) in takes:
            given += node.args[takes[name] : takes[name] + 1]
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == 'no':
            given += node.value.args[:1]
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple) and len(node.value.elts) == 3:
            given.append(node.value.elts[2])  # (None, None, why)
    given += [part for why in given if isinstance(why, ast.BoolOp) for part in why.values]  # why or 'a reason'
    whys = {why.value for why in given if isinstance(why, ast.Constant) and isinstance(why.value, str)}
    whys -= {'list_items'}  # the lists step's own code, not a language reason
    assert len(whys) >= 15
    whys |= {SPOKEN, 'inside a Figure', 'inside a Formula', 'the page would look different'}
    assert not [w for w in whys if w not in langresult.WHY_WORDS]
    # every other worded reason is found above: these five are picked in an if/else, named in lib/langreq.py, or an older result's
    assert set(langresult.WHY_WORDS) - whys == {
        'inside a link',
        'page text rewritten from OCR: whole pieces of text only',
        'the characters do not line up with the text',
        'the language code is in question',
        'the text is hidden from screen readers',
    }


def test_an_older_record_is_not_read_as_exact():
    """A record written before these fields (no `record` mark) is never read as exact: the readers don't subtract."""
    w = lp([{'key': 'x|a', 'form': 'a', 'lang': 'fr', 'tag': True}], [[1, 0, 0, 0, 0]])
    r = langresult.read(w, {'refused_places': [{'page': 1, 'mcid': 0, 'why': SPOKEN, 'text': 'a', 'lang': 'fr'}]})
    assert r['exact'] is False


# ------------------------------------------------------------------ B: more than 200 refused places, all counted


def test_more_than_200_refused_places_are_all_recorded_and_counted(tmp_path):
    """Review 25 B: no limit. 250 places inside Figures are refused; the record keeps all 250; review.md's table, the row
    and the page's group total count none of them, and the tagged ones exactly."""
    n = 250
    runs = [{'text': f'Maras {i}', 'tag': 'Figure' if i < n else 'P'} for i in range(n + 3)]
    forms = [{'key': 'x|Maras', 'form': 'Maras', 'lang': 'sa-Latn', 'tag': True, 'places': n + 3}]
    parts = [[1, i, 0, 4, 0] for i in range(n + 3)]
    src = langpdf.build(str(tmp_path / 'src.pdf'), runs, step=2)
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    w = {'language_parts': lp(forms, parts)}
    wo = R / 'workorder.json'
    wo.write_text(json.dumps(w))
    out = str(R / 'book.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    log = json.load(open(out + '.log.json'))['language_parts']
    assert len(log['refused_places']) == n and log['refused']['inside a Figure'] == n
    assert all(x['key'] == 'x|Maras' for x in log['refused_places'])
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert '| Sanskrit (Romanized) | 1 | 3 |' in md  # 253 places, 250 refused
    assert '- "Maras": Sanskrit (Romanized) · 3 places tagged, 250 left untagged · PDF 1' in md
    rec = json.load(open(R / 'record.json'))
    assert len(rec['apply']['language_parts']['refused_places']) == n
    # the review page's side, from the same record: the row and the group total
    it = {
        'id': 'language:x|Maras',
        'kind': core.LANG_KIND,
        'label': 'Maras',
        'ai': 'sa-Latn',
        'loc': ['language_parts', 'forms', 0],
        'context': {'form_key': 'x|Maras', 'places': n + 3, 'group': 'marks', 'lang_name': 'Sanskrit (Romanized)'},
    }
    ut = core.lang_untaggable(str(tmp_path / 'reviews'), str(R), {'pdf': src}, w, {}, [it])
    assert ut['result'] and ut['exact'] and len(ut['rows']['x|Maras']) == n
    assert {u['why'] for u in ut['rows']['x|Maras']} == {'Inside a figure, which is read by its alt text'}
    core.mark_untaggable([it], ut)
    assert it['context']['ptag'] == 3
    g = core.language_summary([it])['groups'][0]
    assert g['tally'] == [3]  # review 27 N1: each row's places a tag can reach


# ------------------------------------------------------------------ D: review.md's lists follow the result


def test_review_md_lists_only_tagged_places_and_the_fixed_rules_runs(tmp_path):
    """A form with no place tagged leaves "Tagged" and the table; the fixed rule's runs get their own line."""

    def fn(pdf):
        elem_of(pdf, 0).ActualText = pikepdf.String('Devas')

    forms = [
        {'key': 'x|Devas', 'form': 'Devas', 'lang': 'sa-Latn', 'tag': True, 'places': 1},
        {'key': 'x|Maras', 'form': 'Maras', 'lang': 'sa-Latn', 'tag': True, 'places': 1},
    ]
    src = langpdf.build(
        str(tmp_path / 'src.pdf'),
        [{'text': 'Devas', 'tag': 'H1'}, {'text': 'Maras came'}, {'text': 'と', 'font': 'F2'}],
    )
    edit(src, fn)
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    wo = R / 'workorder.json'
    wo.write_text(json.dumps({'language_parts': lp(forms, [[1, 0, 0, 4, 0], [1, 1, 0, 4, 1]])}))
    out = str(R / 'book.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert '| Sanskrit (Romanized) | 1 | 1 |' in md
    assert '**Tagged (1 word forms):**' in md and '"Devas": Sanskrit' not in md
    assert '- "Maras": Sanskrit (Romanized) · 1 place tagged · PDF 1' in md
    assert 'Runs of kana tagged Japanese by the fixed rule: 1' in md
    assert (
        '- 1 place is left untagged: the heading on PDF 1. The word is inside a heading that has its own spoken text, which a '
        'screen reader reads instead of the printed words, so a language tag would be ignored; the word is read in the language of '
        'the text around it.'
    ) in md


# ------------------------------------------------------------------ E: the page's rows, before and after a result


def test_untaggable_runs_names_headings_figures_and_skips_a_spans_spoken_text(tmp_path):
    def fn(pdf):
        elem_of(pdf, 0).ActualText = pikepdf.String('Chapter Four')
        elem_of(pdf, 1).ActualText = pikepdf.String('A note')
        elem_of(pdf, 3).S = pikepdf.Name('/Span')
        elem_of(pdf, 3).ActualText = pikepdf.String('joined')
        elem_of(pdf, 4).S = pikepdf.Name('/Chapter')
        elem_of(pdf, 4).ActualText = pikepdf.String('Part Two')
        pdf.Root.StructTreeRoot.RoleMap = pikepdf.Dictionary({'/Chapter': pikepdf.Name('/H2')})

    p = langpdf.build(
        str(tmp_path / 'a.pdf'),
        [
            {'text': 'Chapter 4', 'tag': 'H1'},
            {'text': 'a note'},
            {'text': 'plain'},
            {'text': 'joi-'},
            {'text': 'Part Two'},
            {'text': 'in a figure', 'tag': 'Figure'},
        ],
    )
    edit(p, fn)
    assert langboxes.untaggable_runs(p) == {
        (1, 0): (SPOKEN, True),
        (1, 1): (SPOKEN, False),
        (1, 4): (SPOKEN, True),
        (1, 5): ('inside a Figure', False),
    }
    assert langboxes.spoken_runs(p) == {(1, 0): True, (1, 1): False, (1, 4): True}
    # before a result: the spoken text the work order will add (its actual_text) counts, with the role it will have
    q = langpdf.build(str(tmp_path / 'b.pdf'), [{'text': 'Chapter 4 Maras', 'tag': 'P'}, {'text': 'Maras came'}])
    with pikepdf.open(q) as pdf:
        og = '%d %d' % elem_of(pdf, 0).objgen
    assert langboxes.untaggable_runs(q, {og: '/H1'}) == {(1, 0): (SPOKEN, True)}


def test_before_a_result_the_work_orders_spoken_text_greys_nothing(tmp_path):
    """#180, review 02 H3 (Patrick): the work order's spoken text now goes on the corrected words only, and where it falls
    back to a whole element is known only after the PDF is processed, so before a result "Maras" in a chapter title the AI
    gives spoken text is not greyed (a real prediction is #187's)."""
    src = langpdf.build(
        str(tmp_path / 'in.pdf'), [{'text': 'Chapter 4 Maras', 'tag': 'H1'}, {'text': 'The Maras came'}]
    )
    with pikepdf.open(src) as pdf:
        og = '%d %d' % elem_of(pdf, 0).objgen
    w = {
        'actual_text': [{'obj': og, 'text': 'Chapter 4 Maras'}],
        'language_parts': lp(
            [{'key': 'x|Maras', 'form': 'Maras', 'lang': 'sa-Latn', 'tag': True, 'places': 2}],
            [[1, 0, 10, 14, 0], [1, 1, 4, 8, 0]],
        ),
    }
    it = {
        'id': 'language:x|Maras',
        'kind': core.LANG_KIND,
        'label': 'Maras',
        'ai': 'sa-Latn',
        'loc': ['language_parts', 'forms', 0],
        'context': {'form_key': 'x|Maras', 'places': 2, 'group': 'marks'},
    }
    R = str(tmp_path / 'run')
    ut = core.lang_untaggable(R, R, {'pdf': src}, w, {}, [it])  # run_dir == R: no result yet
    assert not ut['result'] and not ut['rows'].get('x|Maras')
    core.mark_untaggable([it], ut)
    rows = core.language_rows([it], core.lang_group(it))['rows']
    assert rows[0]['ptag'] == 2 and rows[0]['places'] == 2


def test_a_search_greys_a_run_a_tag_cant_reach(tmp_path):
    src = langpdf.build(
        str(tmp_path / 'in.pdf'), [{'text': 'Chapter 4 Demons', 'tag': 'H1'}, {'text': 'The Demons came'}]
    )
    s = addform.Search(src, untag={(1, 0): 'In a heading with its own spoken text'})
    r = s.find('Demons')
    bad = [p for p in r['places'] if not p['ok']]
    assert (
        r['total'] == 2
        and len(bad) == 1
        and (bad[0]['why'], bad[0]['other']) == ('untag', 'In a heading with its own spoken text')
    )
    s.close()


def test_a_search_greys_part_of_a_rotated_run(tmp_path):
    """Review 25 E: the executor's rule (part of a run with rotated or vertical characters is refused) in the search."""
    src = langpdf.build(
        str(tmp_path / 'rot.pdf'),
        [{'text': 'Maras here', 'body': ['0 1 -1 0 300 400 Tm', '(Maras here) Tj']}, {'text': 'Maras there'}],
    )
    s = addform.Search(src)
    r = s.find('Maras')
    assert r['total'] == 2 and r['ok'] == 1
    assert [(p['why'], p['other']) for p in r['places'] if not p['ok']] == [('untag', 'In rotated or vertical text')]
    s.close()


# ------------------------------------------------------------------ G: the ʻokina printed as a quote


def test_an_okina_printed_as_a_quote_is_not_an_apostrophe():
    from lib import langcands

    assert addform.key('pa‘u') != addform.key('pau') and addform.key('pa’u') != addform.key('pau')
    assert addform.key("Ton'ishō") == addform.key('Tonishō') == addform.key('Ton’ishō')
    assert (
        langcands.apos_drop('pa‘u') == 'pa\u02bbu'
        and langcands.apos_drop('don’t') == 'dont'
        and langcands.apos_drop('ka\u02bca') == 'ka\u02bba'
    )  # review 27 C: folded to the ʻokina


def test_a_search_for_pau_doesnt_list_pa_u(tmp_path):
    src = langpdf.build(
        str(tmp_path / 'h.pdf'),
        [{'text': 'the pau here'}, {'text': "the pa'u there"}, {'text': "Ton'isho and Tonisho"}],
    )
    s = addform.Search(src)
    assert s.find('pau')['total'] == 1 and s.find("pa'u")['total'] == 1 and s.find('Tonisho')['total'] == 2
    s.close()


# ------------------------------------------------------------------ the review page (JS run in an engine)


def page_src():
    return open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()


def js(code, tmp_path):
    import test_dates

    cmd = test_dates.js_file_cmd(code + '\n', tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def chunk(p, a, b):
    i = p.index(a)
    return p[i : p.index(b, i)]


def test_the_rows_note_the_title_the_status_and_the_fixed_totals(tmp_path):
    p = page_src()
    assert (
        "<summary>Places (' + langPlacesN(r) + ')</summary>'" in p
        and "<summary>Places (' + langPlacesN(r) + ', varies)</summary>'" in p
    )
    assert 'const k = langTickedN(r, d.places), n = langPtag(r);' in p
    assert 'These counts are final' not in p and 'langPredicted' not in p  # round 43 (Patrick): no section-wide notice
    assert 'langTotals' not in p and 'langTotalsCache' not in p  # round 43: the folds' headings stay fixed
    assert (
        "langStatusHtml(r, d) + '</div>' + langCantLine(r.untag) + '</div>'" in p
    )  # the orange line under the row's status
    assert 'langCantLine((LANGS.added_untag || {})[a.target])' in p
    code = (
        'const esc = s => String(s); const fmtN = n => String(n); const acroLink = p => "PDF " + p;\n'
        'const state = {decisions: {}}; const LANGS = {groups: []};\n'
        'function rowLang(r) { const d = state.decisions[r.id] || {}; if (d.status === "rejected") return null; if (d.status === "changed") return d.value; return r.ai; }\n'
        + chunk(p, 'function langPtag(r)', '\nfunction acroFlag(r)')
        + '\n'
        + chunk(p, 'function langCantLine(ut) {', '\n}\n')
        + '\n}\n'
        'const out = []; const P = typeof print === "function" ? print : console.log;\n'
        'const maras = {id: "m", ai: "sa-Latn", places: 19, ptag: 17, untag: [{id: "141:1.0-4", page: 141, why: "In a heading with its own spoken text", heading: true}, {id: "182:2.0-4", page: 182, why: "In a heading with its own spoken text", heading: true}]};\n'
        'out.push(langPlacesN(maras));\n'
        'out.push(langUntagNote(maras));\n'
        'out.push(langUntagNote({id: "s", ai: "sa-Latn", untag: [{id: "280:1.0-6", page: 280, why: "A tag here would change how the page looks"}]}));\n'
        'out.push(langUntagNote({id: "k", ai: "ja", untag: [{id: "9:1.0-0", page: 9, why: "Part of a run of kana tagged Japanese by a fixed rule", rule: "ja"}]}));\n'
        'out.push(String(langTickedN(maras, ["141:1.0-4", "5:1.0-4;6:1.0-4", "7:1.0-4"])));\n'
        'LANGS.groups = [{group: "Sanskrit (Romanized)", code: "sa-Latn", places: 21, tally: [17, 2, 3]},\n'
        '                {group: "Left Untagged by the AI", code: null, places: 3, tally: []}];\n'
        'out.push(langGroupPlaces(LANGS.groups[0]) + " | " + langGroupPlaces(LANGS.groups[1]));\n'
        'state.decisions.m = {status: "approved", places: ["141:1.0-4", "5:1.0-4", "7:1.0-4"]}; state.decisions.d = {status: "rejected"};\n'
        'state.decisions.u = {status: "changed", value: "sa-Latn"};\n'
        'out.push(langGroupPlaces(LANGS.groups[0]));\n'
        'state.decisions.m = {status: "changed", value: "pi-Latn"};\n'
        'out.push(langGroupPlaces(LANGS.groups[0]));\n'
        'out.push(langCantLine(maras.untag) + " | " + langCantLine([{id: "a", page: 2, why: "x"}]) + " | " + langCantLine([{id: "k", page: 9, why: "y", rule: "ja"}]) + "|");\n'
        'P(out.join("\\n"));'
    )
    o = js(code, tmp_path).split('\n')
    assert o[0] == '17 of 19'
    assert o[1] == (
        '<div class="lang-meta lang-flag">2 places are left untagged: the heading on PDF 141, the heading on PDF 182. The word is inside '
        'a heading that has its own spoken text, which a screen reader reads instead of the printed words, so a language tag would be '
        'ignored. In Acrobat these places have no box; the word is read in the language of the text around it.</div>'
    )
    assert o[2] == (
        '<div class="lang-meta lang-flag">1 place is left untagged: PDF 280. A tag here would change how the page looks. '
        'In Acrobat this place has no box; the word is read in the language of the text around it.</div>'
    )
    assert o[3] == (
        '<div class="lang-meta">1 place is tagged with the whole run around it by a fixed rule, not as this word form: PDF 9. '
        'Part of a run of kana tagged Japanese by a fixed rule.</div>'
    )
    assert o[4] == '3'  # the grey place ticked in an older choice is not counted
    assert (
        o[5] == '22 places | 3 places'
    )  # round 43: the rows listed, less the grey places (17 + 2 + 3); the untagged fold lists its places
    assert o[6] == '22 places'  # unticked places, "Leave untagged", a person's tag: the heading stays
    assert o[7] == '22 places'  # a changed language: the heading stays
    assert o[8] == (
        '<div class="lang-meta lang-flag lang-cant">2 places can\'t be tagged</div> | '
        '<div class="lang-meta lang-flag lang-cant">1 place can\'t be tagged</div> | |'
    )  # a fixed rule's run place: tagged there, not counted


def test_undo_keeps_a_row_whose_places_were_unticked_by_hand(tmp_path):
    """Review 25 L1: approve on the page, untick two places, Undo: the row keeps the person's choice."""
    import test_review_languages as T

    p = page_src()
    tail = (
        chunk(p, 'function langTicked(row, r) {', '\nlangBox.addEventListener(') + '\n'
        'function langPFold() { return true; } function persist() {} function progressLang() {} function langHasTicks() { return true; }\n'
        "function langTickMsgClear() {} function langStatusHtml() { return ''; }\n"
        "function langSyncPlaces(id) { state.decisions[id].places = ['1:0.0-3']; }\n"
        "const g = {group: 'Sanskrit', count: 2, bulk: 2, ids: ['w0', 'w1'], reading_ids: [], rule_ids: []}; LANGS.groups = [g];\n"
        "langRows.Sanskrit = [{id: 'w0', bulk: true}, {id: 'w1', bulk: true}];\n"
        "['w0', 'w1'].forEach(id => { state.decisions[id] = {status: 'approved', bulk: 'all_shown'}; }); langUndoSet('Sanskrit', 'bulk', ['w0', 'w1']);\n"
        "langTicked({querySelector: () => null}, {id: 'w0'});\n"
        "const out = {left: langUndoLeft('Sanskrit', 'bulk'), w0: state.decisions.w0};"
    )
    out = T._undo_js(tail, tmp_path)
    assert out['left'] == ['w1'] and out['w0'] == {'status': 'approved', 'places': ['1:0.0-3']}


def test_escape_belongs_to_the_pop_up_only_with_the_persons_focus():
    p = page_src()
    assert 'if (!LPOP.btn.isConnected) { LPOP = null; return; }' in p
    assert 'const a = document.activeElement, mine = LPOP.pinned || a === LPOP.btn || LPOP.pop.contains(a);' in p
    assert 'if (!mine) { langPopClose(false); return; }' in p


# ------------------------------------------------------------------ review 27: per place, on the executor's own paths


def places_of_spans(log):
    """The executor's spans counted per place (review 27): a word form's span by its (key, pid), a pair Span by its first
    half, a fixed rule's span on its own; {lang: n}."""
    import collections

    seen, n = set(), collections.Counter()
    for x in log['spans']:
        if x.get('key'):
            k = (x['key'], (x.get('pids') or [x.get('pid')])[0])
            if k in seen:
                continue
            seen.add(k)
        n[x['lang']] += 1
    return dict(n)


def tagged_by_lang(w, log):
    import collections

    r = langresult.read(w['language_parts'], log)
    forms = {f.get('key'): f for f in w['language_parts']['forms']}
    n = collections.Counter()
    for k, e in r['forms'].items():
        n[forms[k]['lang']] += len(e['tagged'])
    for lg, by in r['rule_spans'].items():
        n[lg] += sum(by.values())
    return dict((k, v) for k, v in n.items() if v), r


@pytest.mark.parametrize('path', ['planning', 'late'])
def test_a_place_split_into_pieces_counts_once_and_in_part(tmp_path, path):
    """Review 27 A (M1): #172's pieces carry their place and index; a place with any piece tagged is tagged (in part when
    a piece was refused), and the table reconciles with the spans counted per place. The row is not grey."""
    import test_language_phrases as T

    if path == 'planning':
        line = [dict(x) for x in T.OCR]
        line[2]['parent'] = 'P1'
        env = None
    else:
        line = [dict(x) for x in T.OCR[:3]] + [{'text': 'pasquet here.', 'lang': 'en-US'}]
        env = {'APPLY_TEST_PIXEL_FAIL_RUN': '1:3'}
    w = T.wo_breaks(T.SEGS, ['word', 'word'])
    src, out, log, v = T.apply_verify(tmp_path, [line], w, env=env)
    L = log['language_parts']
    got, r = tagged_by_lang(w, L)
    assert got == places_of_spans(L) == {'haw': 1}
    e = next(iter(r['forms'].values()))
    assert len(e['tagged']) == 1 and not e['refused']
    if path == 'late':
        assert [x.get('piece') for x in L['refused_places']] == [2] and L['refused_places'][0]['pieces'] == 3
        assert list(e['part'].values()) == [{'tagged': 2, 'of': 3, 'why': 'the page would look different'}]
    else:
        assert e['part'] == {}


def test_a_word_broken_at_a_line_end_counts_once(tmp_path):
    """Review 27 B (M2): hyphen case A: the pair Span records the word form and both halves; the two per-half places are
    one tagged place, and the table reconciles with the span."""
    import test_hyphens as H, hyphenpdf

    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The old Kokin-'}, 'NL', {'text': 'shu of poems.'}] + H.WHOLE
    )
    w = H.lang_wo([[1, 0, 8, 12, 0], [1, 1, 0, 2, 0]])
    out, log, ver = H.apply_verify(tmp_path, src, w)
    L = log['language_parts']
    sp = [x for x in L['spans'] if x.get('hyphen')]
    assert len(sp) == 1 and sp[0]['pids'] == ['1:0.8-12', '1:1.0-2'] and sp[0]['key']
    got, r = tagged_by_lang(w, L)
    assert got == places_of_spans(L) == {'ja-Latn': 1}
    e = next(iter(r['forms'].values()))
    assert e['tagged'] == ['1:0.8-12'] and e['joined'] == {'1:1.0-2': '1:0.8-12'}


def test_a_refused_fixed_rule_run_refuses_the_word_forms_place_too(tmp_path):
    """Review 27 D (L1) and E (L2): the run the fixed rule would tag is refused (spoken text): the word form's place in it is
    refused with the run's reason and the word's text, never "tagged by the rule"; the page's orange count includes it."""

    def fn(pdf):
        elem_of(pdf, 0).ActualText = pikepdf.String('to')

    forms = [{'key': 'x|to', 'form': 'と', 'lang': 'ja', 'tag': True, 'places': 1}]
    log, w, src, out = applied(
        tmp_path, [{'text': 'と', 'font': 'F2'}, {'text': 'plain words'}], forms, [[1, 0, 0, 0, 0]], fn
    )
    assert not log.get('local_rule_places')
    assert [(x.get('key'), x.get('pid'), x['why'], x.get('text')) for x in log['refused_places'] if x.get('key')] == [
        ('x|to', '1:0.0-0', SPOKEN, 'と')
    ]
    e = langresult.read(w['language_parts'], log)['forms']['x|to']
    assert e['refused'] == {'1:0.0-0': SPOKEN} and e['rule'] == {} and e['tagged'] == []


def test_a_refused_word_forms_place_names_its_word(tmp_path):
    """Review 27 E (L2): a refusal from a word form's part (which has `form`, no `text`) names the word."""
    forms = [{'key': 'x|Maras', 'form': 'Maras', 'lang': 'sa-Latn', 'tag': True, 'places': 1}]
    log, w, _, _ = applied(
        tmp_path, [{'text': 'Maras here', 'body': ['0 1 -1 0 300 400 Tm', '(Maras here) Tj']}], forms, [[1, 0, 0, 4, 0]]
    )
    assert [(x['why'], x.get('text'), x.get('key')) for x in log['refused_places']] == [
        ('rotated or vertical text: whole pieces of text only', 'Maras', 'x|Maras')
    ]


@pytest.mark.parametrize(
    'a, b, same',
    [
        ("Hawai'i", 'Hawai‘i', True),
        ("Hawai'i", 'Hawaiʻi', True),
        ('Hawai‘i', 'Hawaiʻi', True),
        ('pa‘u', 'pau', False),
        ("Kan'ei", 'Kanei', True),
        ('Man’anpō', 'Mananpō', True),
        ('En’i', 'Eni', True),
        ('Nin’ō', 'Ninō', True),
        ("Ton'ishō", 'Tonishō', True),
        ('‘āina', 'ʻāina', True),
        ('aloha’', 'aloha', True),
        ('‘aloha’', 'aloha', True),
        ("'aina'", 'aina', True),
        ('‘mana’', 'mana', True),  # review 29 B
        ('‘ōlelo', 'ʻōlelo', True),
        ('‘He', 'He', True),
    ],
)
def test_the_okina_rule_of_review_27(a, b, same):
    """Review 27 C (M3), Patrick: inside a word of Hawaiian shape ' ’ ‘ ʼ ʻ are one mark, the ʻokina; a mark after a
    consonant is never an ʻokina and is dropped, as round 28 drops apostrophes."""
    assert (addform.key(a) == addform.key(b)) is same


# ------------------------------------------------------------------ review 29


def test_a_rule_run_not_in_the_tag_tree_releases_its_held_place(tmp_path):
    """Review 29 A (M1): a word form's place inside a kana run that isn't in the tag tree is refused with the form's key
    and that reason; the language log is kept, and review.md doesn't count the place as tagged."""

    def fn(pdf):
        e = elem_of(pdf, 0)
        k = e.K
        ks = list(k) if isinstance(k, pikepdf.Array) else [k]
        e.K = pikepdf.Array([x for x in ks if not (isinstance(x, int) and x == 0)])
        pdf.Root.StructTreeRoot.ParentTree.Nums[1][0] = pikepdf.Dictionary()

    src = langpdf.build(str(tmp_path / 'src.pdf'), [{'text': 'と', 'font': 'F2'}, {'text': 'plain words'}])
    edit(src, fn)
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    forms = [{'key': 'x|to', 'form': 'と', 'lang': 'ja', 'tag': True, 'places': 1}]
    wo = R / 'workorder.json'
    wo.write_text(json.dumps({'language_parts': lp(forms, [[1, 0, 0, 0, 0]])}))
    out = str(R / 'book.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    log = json.load(open(out + '.log.json'))['language_parts']
    assert [(x.get('key'), x['why'], x.get('text')) for x in log['refused_places']] == [
        ('x|to', 'this text is not in the tag tree', 'と')
    ]
    assert not log.get('local_rule_places')
    e = langresult.read({'version': 2, 'forms': forms, 'parts': [[1, 0, 0, 0, 0]]}, log)['forms']['x|to']
    assert e['tagged'] == [] and e['refused'] == {'1:0.0-0': 'this text is not in the tag tree'}
    assert langresult.why_words(e['refused']['1:0.0-0']) == 'This text is not tagged in the PDF'
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert '"と": Japanese' not in md and '| Japanese |' not in md and '"と" (Japanese) · PDF 1' in md


def test_a_piece_in_a_refused_rule_run_is_refused_and_the_place_tagged_in_part(tmp_path):
    """Review 29 C (L1): one piece of a grown place sits in a kana run the fixed rule would tag, and that run is under
    spoken text (refused): the piece is refused with the run's reason, and the place reads "tagged in part"."""
    import test_language_phrases as T

    line = [
        {'text': 'The ', 'lang': 'en-US'},
        {'text': 'velunka ', 'lang': 'en-US'},
        {'text': 'と', 'font': 'F2', 'parent': 'P1'},
        {'text': ' pasquet ', 'lang': 'en-US'},
        {'text': 'here.', 'lang': 'en-US'},
    ]
    src = langpdf.build_lines(str(tmp_path / 'src.pdf'), [line], at_parent={'P1': 'to'})
    w = T.wo_breaks([[1, 0, 7], [2, 0, 0], [3, 1, 7]], ['word', 'word'], form='velunka と pasquet')
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(w))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, p, out)
    L = json.load(open(out + '.log.json'))['language_parts']
    mine = [x for x in L['refused_places'] if x.get('key')]
    assert [(x['why'], x.get('piece'), x.get('pieces')) for x in mine] == [(SPOKEN, 1, 3)]
    assert not [x for x in L.get('local_rule_places') or [] if x.get('key')]
    e = next(iter(langresult.read(w['language_parts'], L)['forms'].values()))
    assert len(e['tagged']) == 1 and list(e['part'].values()) == [{'tagged': 2, 'of': 3, 'why': SPOKEN}]


def test_a_piece_from_a_taken_back_rule_run_leaves_the_place_tagged_in_part():
    """Review 31 L1: a fixed rule's run taken back late refuses its local_rule_places with their piece and pieces (apply.py,
    as rule_held_refused does); read then counts the place tagged in part, not refused whole. A hand-made log, as
    apply.py writes it: two pieces tagged, the third (in the taken-back kana run) refused."""
    pid = '1:1.0-7+2.0-0+3.1-7'
    w = {
        'version': 3,
        'forms': [{'key': 'x|v', 'form': 'velunka と pasquet', 'lang': 'haw', 'tag': True, 'places': 1}],
        'parts': [[1, [[1, 0, 7], [2, 0, 0], [3, 1, 7]], 0, ['word', 'word']]],
    }
    log = {
        'record': 2,
        'spans': [
            {'page': 1, 'mcid': 1, 'lang': 'haw', 'key': 'x|v', 'pid': pid},
            {'page': 1, 'mcid': 3, 'lang': 'haw', 'key': 'x|v', 'pid': pid},
        ],
        'refused_places': [
            {
                'page': 1,
                'mcid': 2,
                'why': 'the page would look different',
                'text': 'velunka と pasquet',
                'lang': 'haw',
                'key': 'x|v',
                'pid': pid,
                'piece': 1,
                'pieces': 3,
            }
        ],
    }
    e = langresult.read(w, log)['forms']['x|v']
    assert e['tagged'] == [pid] and e['refused'] == {}
    assert e['part'] == {pid: {'tagged': 2, 'of': 3, 'why': 'the page would look different'}}


@pytest.mark.parametrize('fails', [False, True])
def test_a_page_that_gets_its_content_back_takes_back_the_rules_run_and_the_piece_in_it(tmp_path, monkeypatch, fails):
    """Review 27 L1 and 31 L1: one piece of a place sits in a kana run that the fixed rule tagged. When the page would look
    different whatever is on it, it keeps its original content: the rule's Span is taken out of the tag tree again, and the
    piece in it is refused with the page's reason, its number and the count of pieces, beside the place's other pieces."""
    import test_language_phrases as T

    line = [
        {'text': 'The ', 'lang': 'en-US'},
        {'text': 'velunka ', 'lang': 'en-US'},
        {'text': 'と', 'font': 'F2', 'parent': 'P1'},
        {'text': ' pasquet ', 'lang': 'en-US'},
        {'text': 'here.', 'lang': 'en-US'},
    ]
    src = langpdf.build_lines(str(tmp_path / 'src.pdf'), [line])
    w = T.wo_breaks([[1, 0, 7], [2, 0, 0], [3, 1, 7]], ['word', 'word'], form='velunka と pasquet')
    p, out = tmp_path / 'wo.json', str(tmp_path / 'out.pdf')
    p.write_text(json.dumps(w))
    if fails:
        monkeypatch.setenv('APPLY_TEST_PIXEL_FAIL_PAGE', '1')
    run('apply.py', src, p, out)
    with open(out + '.log.json', encoding='utf-8') as f:
        whole = json.load(f)
    log, why = whole['language_parts'], 'the page would look different'
    key = w['language_parts']['forms'][0]['key']
    held = [(x['key'], x['mcid'], x['piece'], x['pieces']) for x in log.get('local_rule_places') or []]
    refused = [(x['mcid'], x.get('piece'), x.get('pieces'), x['why']) for x in log['refused_places'] if x.get('key')]
    kana = [x for x in log['spans'] if x.get('source') == 'rule']
    assert not whole['failed']
    with pikepdf.open(src) as was, pikepdf.open(out) as pdf:
        page, owner = pdf.pages[0], elem_of(pdf, 2)
        if fails:
            assert held == [] and kana == [] and log['whole'] == 0
            assert (2, 1, 3, why) in refused and sorted((x[0], x[3]) for x in refused) == [(m, why) for m in (1, 2, 3)]
            assert [x['why'] for x in log['refused_places'] if x.get('source') == 'rule'] == [why]
            assert page.Contents.read_bytes() == was.pages[0].Contents.read_bytes()
            assert str(owner.S) == '/P' and '/Lang' not in owner  # the run is its paragraph's own again
        else:
            assert held == [(key, 2, 1, 3)] and [x['mcid'] for x in kana] == [2] and refused == []
            assert str(owner.S) == '/Span' and str(owner.Lang) == 'ja'
