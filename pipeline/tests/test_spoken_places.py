"""Round 40 (Patrick, "Māras" in cadaverous, PDF 141 and PDF 182): word form places the executor leaves untagged because
they sit inside an element with its own spoken text (a chapter title whose spelling the spoken text corrects). They are
found from the result (its record and its tag tree), shown in grey with a reason in every place list, worded in the
row's warning and review.md, and not counted as tagged."""
import json, os, subprocess, sys

import pikepdf
import pytest

HERE = os.path.dirname(os.path.abspath(__file__)); PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE); sys.path.insert(0, HERE)
import langpdf  # noqa: E402
from lib import langreq, langboxes  # noqa: E402
from review import core, addform  # noqa: E402

SPOKEN = langreq.SPOKEN_WHY


def elem_of(pdf, m): return pdf.Root.StructTreeRoot.ParentTree.Nums[1][m]


def result(tmp_path, runs, fn=None, name='out.pdf'):
    """A small tagged PDF (one run per element, MCID in order); fn(pdf) edits it, as the executor's result would be."""
    p = langpdf.build(str(tmp_path / ('src-' + name)), runs)
    with pikepdf.open(p) as pdf:
        if fn: fn(pdf)
        pdf.save(str(tmp_path / name))
    return str(tmp_path / name)


# ------------------------------------------------------------------ the result's tag tree

def test_spoken_runs_names_headings_and_skips_a_spans_spoken_text(tmp_path):
    """Every run under an element with its own spoken (or alt) text, True when that element is a heading (H1-H6 or a role
    mapped to one); a Span's spoken text (a line-end hyphen's) covers part of a run and is not counted."""
    def fn(pdf):
        elem_of(pdf, 0).ActualText = pikepdf.String('Chapter Four')                    # an H1 with spoken text
        elem_of(pdf, 1).ActualText = pikepdf.String('A note')                          # a P with spoken text
        elem_of(pdf, 3).S = pikepdf.Name('/Span'); elem_of(pdf, 3).ActualText = pikepdf.String('joined')
        elem_of(pdf, 4).S = pikepdf.Name('/Chapter'); elem_of(pdf, 4).ActualText = pikepdf.String('Part Two')
        pdf.Root.StructTreeRoot.RoleMap = pikepdf.Dictionary({'/Chapter': pikepdf.Name('/H2')})
    out = result(tmp_path, [{'text': 'Chapter 4 Demons and Maras', 'tag': 'H1'}, {'text': 'a note'}, {'text': 'plain'},
                            {'text': 'joi-'}, {'text': 'Part Two'}], fn)
    assert langboxes.spoken_runs(out) == {(1, 0): True, (1, 1): False, (1, 4): True}
    assert langboxes.spoken_roles(out, [(1, 0), (1, 2)]) == {(1, 0): True}
    assert langboxes.spoken_runs(str(tmp_path / 'missing.pdf')) == {}


# ------------------------------------------------------------------ the record's refusals, matched to word forms

def lp(*forms, parts):
    return {'version': 2, 'forms': [dict(f) for f in forms], 'parts': parts}


def test_spoken_refusals_are_matched_to_their_word_form():
    """By page, run (MCID) and language; other refusals are not these places."""
    w = lp({'key': 'marks|Māras', 'form': 'Māras', 'lang': 'sa-Latn', 'tag': True}, {'key': 'x|Demons', 'form': 'Demons', 'lang': 'la', 'tag': True},
           parts=[[141, 8299, 60, 64, 0], [141, 8299, 49, 54, 1], [182, 11355, 18, 23, 0], [9, 40, 0, 4, 0]])
    ref = [{'page': 141, 'mcid': 8299, 'why': SPOKEN, 'text': 'Māras', 'lang': 'sa-Latn'},
           {'page': 182, 'mcid': 11355, 'why': SPOKEN, 'text': 'Māras,', 'lang': 'sa-Latn'},
           {'page': 9, 'mcid': 40, 'why': 'the page would look different', 'text': 'Māras', 'lang': 'sa-Latn'}]
    got = langreq.spoken_by_form(w, ref)
    assert list(got) == [0] and [x['page'] for x in got[0]] == [141, 182]


def run_with_result(tmp_path, heading=True):
    """A finished run folder: record.json with the refusals and the result PDF (its run 0 under spoken text)."""
    R = tmp_path / 'run'; R.mkdir()
    def fn(pdf): elem_of(pdf, 0).ActualText = pikepdf.String('Chapter 4 Demons and Maras')
    out = result(R, [{'text': 'Chapter 4 Demons and Maras', 'tag': 'H1' if heading else 'P'}, {'text': 'The Maras came'}], fn, name='book.pdf')
    w = lp({'key': 'marks|Maras', 'form': 'Maras', 'lang': 'sa-Latn', 'tag': True, 'places': 2},
           parts=[[1, 0, 21, 25, 0], [1, 1, 4, 8, 0]])
    rec = {'document': {'output': os.path.basename(out)}, 'workorder': {'language_parts': w},
           'apply': {'language_parts': {'refused_places': [{'page': 1, 'mcid': 0, 'why': SPOKEN, 'text': 'Maras', 'lang': 'sa-Latn'}]}}}
    (R / 'record.json').write_text(json.dumps(rec))
    return str(R), w


def test_core_marks_the_rows_places_and_leaves_them_out_of_the_groups_total(tmp_path):
    R, w = run_with_result(tmp_path)
    sp = core.spoken_places(R)
    assert sp == {'marks|Maras': [{'page': 1, 'mcid': 0, 'heading': True}]}
    it = {'id': 'language:marks|Maras', 'kind': core.LANG_KIND, 'label': 'Maras', 'ai': 'sa-Latn', 'loc': ['language_parts', 'forms', 0],
          'context': {'form_key': 'marks|Maras', 'places': 2, 'group': 'marks', 'lang_name': 'Sanskrit (Romanized)'}}
    core.mark_spoken([it], sp)
    assert it['context']['spoken'] == sp['marks|Maras']
    g = core.language_summary([it])['groups'][0]
    assert g['places'] == 1                                               # 2 places, 1 left untagged
    rows = core.language_rows([it], g['group'])['rows']
    assert rows[0]['places'] == 2 and rows[0]['spoken'] == sp['marks|Maras']   # "Places (2)" still counts every place listed
    v = core.varies_places(w, it, None)
    assert [p.get('spoken') for p in v['places']] == [{'heading': True}, None]
    assert core.spoken_places(str(tmp_path / 'nowhere')) == {}            # no result yet: nothing known


def test_a_search_greys_a_place_inside_spoken_text(tmp_path):
    """"Add a Word Form" and "Change Places": a place in a run under spoken text can't be added, with the reason
    'spoken' and whether it is a heading."""
    src = langpdf.build(str(tmp_path / 'in.pdf'), [{'text': 'Chapter 4 Demons', 'tag': 'H1'}, {'text': 'The Demons came'}])
    s = addform.Search(src, spoken={(1, 0): True})
    r = s.find('Demons')
    assert r['state'] == 'found' and r['total'] == 2 and r['ok'] == 1
    bad = [p for p in r['places'] if not p['ok']]
    assert len(bad) == 1 and bad[0]['page'] == 1 and (bad[0]['why'], bad[0]['other']) == ('spoken', 'heading')
    s.close()


# ------------------------------------------------------------------ review.md

def test_review_md_says_which_place_and_what_to_expect(tmp_path):
    """The reason line names each place ("the heading on PDF 1") and says what a reader hears."""
    import test_language_parts as T
    R, A = tmp_path / 'run', tmp_path / 'audit'; R.mkdir(); A.mkdir()
    src = langpdf.build(str(tmp_path / 'src.pdf'), [{'lang': 'en-US', 'text': 'The idea of mono no aware and the koan text.'}])
    wo = R / 'workorder.json'; wo.write_text(json.dumps({'language_parts': {'parts': [T.part(1, 0, 11, 20, 'ja-Latn')]}}))
    out = str(R / 'book.pdf'); T.run('apply.py', src, wo, out); T.run('verify.py', src, out)
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:            # the result's run 0 inside a heading with spoken text
        e = elem_of(pdf, 0)
        while e.get('/P') is not None and str(e.P.get('/S')) not in ('/StructTreeRoot', '/Document'): e = e.P
        e.S = pikepdf.Name('/H1'); e.ActualText = pikepdf.String('The idea of mono no aware and the koan text.')
        pdf.save(out)
    lg = json.load(open(out + '.log.json')); lpl = lg.setdefault('language_parts', {})
    lpl['refused'] = {SPOKEN: 1}; lpl['refused_places'] = [{'page': 1, 'mcid': 0, 'why': SPOKEN, 'text': 'mono no aware', 'lang': 'ja-Latn'}]
    json.dump(lg, open(out + '.log.json', 'w'))
    T.run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert ('- 1 place is left untagged: the heading on PDF 1. The word is inside a heading that has its own spoken text, which a screen '
            'reader reads instead of the printed words, so a language tag would be ignored; the word is read in the language of the text '
            'around it.') in md
    assert f'- {SPOKEN}: 1' not in md
    assert '  - "mono no aware" (Japanese (Romanized)) · PDF 1' in md


# ------------------------------------------------------------------ the review page

def page_src(): return open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()


def test_the_page_greys_these_places_and_words_the_warning(tmp_path):
    p = page_src()
    assert "const spokenWhy = heading => (heading ? 'In a heading' : 'In text') + ' with its own spoken text: left untagged.';" in p
    assert "spoken: o => spokenWhy(o === 'heading')," in p                                     # "Add a Word Form", "Change Places"
    assert "v.places.map((p, i) => p.spoken   // round 40" in p                                  # the row's "Places": no box
    assert "all ? v.places.filter(p => !p.spoken).map(p => p.id) : []" in p                      # never ticked
    assert "const all = v.places.filter(p => !p.spoken).map(p => p.id), t = VTICK[id];" in p
    assert "langPFoldHtml(r) + langSpokenNote(r) + acroFlag(r)" in p
    import test_dates
    a = p.index('function langSpokenNote(r) {'); b = p.index('\nfunction acroFlag(r)', a)
    code = ('const esc = s => String(s); const fmtN = n => String(n); const rowLang = r => r.lang;\n'
            'const acroLink = p => "PDF " + p;\n' + p[a:b] + '\n'
            'const out = (typeof print === "function" ? print : console.log);\n'
            'out(langSpokenNote({lang: "sa-Latn", spoken: [{page: 141, heading: true}, {page: 182, heading: true}]}));\n'
            'out(langSpokenNote({lang: "sa-Latn", spoken: [{page: 12, heading: false}]}));\n'
            'out("[" + langSpokenNote({lang: null, spoken: [{page: 12, heading: false}]}) + "]");')
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None: pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    two, one, none = r.stdout.strip().split('\n')
    assert ('2 places are left untagged: the heading on PDF 141, the heading on PDF 182. The word is inside a heading that has its own '
            'spoken text, which a screen reader reads instead of the printed words, so a language tag would be ignored. In Acrobat these '
            'places have no box; the word is read in the language of the text around it.') in two
    assert ('1 place is left untagged: PDF 12. The word is inside text that has its own spoken text' in one
            and 'In Acrobat this place has no box' in one)
    assert none == '[]'                                                                         # a row left untagged: no note
