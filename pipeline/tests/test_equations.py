"""#227 (181c): pages with numbered equations and pages that use a math font (lib/equations.py), counted in one row a book, or with the AI's own deferral about math,
and stated beside the evaluation page's "Formulas" check (lib/evidence.py). Synthetic."""

import os, sys, json, shutil, subprocess
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import equations as E, evidence as V, release as REL, structrows as SR, topics
from test_structrows import cite, cite_range, glyphs
from test_verify_inline import build

BODY = (
    'The quick brown fox jumps over the lazy dog and runs away from the river'  # its right edge: where the numbers end
)
RIGHT = glyphs(BODY, 72, 0, 0)[-1]['x1']


def page(*lines):
    """Printed lines as verify.py groups them: (text, x0) pieces side by side; a piece with x0 None ends at the page's right edge."""
    out = [[y, y + 10, glyphs(BODY, 72, y, 0)] for y in range(400, 500, 14)]
    for n, L in enumerate(lines):
        cs = []
        for t, x in L:
            if x is None:
                x = RIGHT - (glyphs(t, 0, 0, 0)[-1]['x1'])
            cs += glyphs(t, x, 100 + 14 * n, n + 1)
        out.append([100 + 14 * n, 110 + 14 * n, cs])
    return out


def found(*lines):
    return [x['number'] for x in E.numbered(page(*lines))]


# ---------------------------------------------------------------- the rule
@pytest.mark.parametrize('number', ['(3)', '(2.4)', '(14a)', '(A7)', '(3).'])
def test_an_equation_with_its_number_at_the_right_edge(number):
    assert found([('y = a + b', 120), (number, None)]) == [number]


def test_what_is_no_numbered_equation():
    assert found([('y = a + b', 120)]) == []  # no number: a known miss
    assert found([('(3)', 72), ('y = a + b', 160)]) == []  # the number at the left: a known miss
    assert found([('as shown in the text', 120), ('(3)', None)]) == []  # no relation sign
    assert found([('where y = a + b as in (3)', 72)]) == []  # a mention in a sentence
    assert found([('y = a + b', 120), ('(1998)', None)]) == [] == found([('(3)', None)])


def test_the_number_at_the_edge_of_a_column():
    """Two columns: the equation's number ends where the left column's lines end, with other text beside it."""
    left = [('The harbor and the road beyond', 72), ('the hill was long and very steep', 260)]
    end = glyphs(left[0][0], 72, 0, 0)[-1]['x1']
    at = end - 15
    assert found(left, [('y = a', 90), ('(4)', at), ('and further on', 260)]) == ['(4)']
    assert (
        found(left, [('y = a', 90), ('b', 140), ('(4)', at), ('and further on', 260)]) == []
    )  # the sign isn't just before it


def test_a_tables_row_with_a_count_is_no_equation():
    """The review's false alarm: the sign in "(N = 120)" is the count's own."""
    assert found([('Total (N = 120)', 72), ('45.0', 250), ('(46)', None)]) == []
    assert found([('Sample (p < .05)', 72), ('45.0', 250), ('(46)', None)]) == []
    assert found([('y (N = 120) = a + b', 72), ('(46)', None)]) == ['(46)']  # its own sign still counts
    assert found([('f (x = 3y)', 72), ('(46)', None)]) == ['(46)']  # more than a count


@pytest.mark.parametrize('name', ['Total (n = 12; p < .05)', 'Total [N = 120]', 'Total (n = 1,200)'])
def test_a_tables_row_with_several_counts_or_square_brackets(name):
    assert found([(name, 72), ('45.0', 280), ('(46)', None)]) == []


def test_a_tables_row_named_by_a_comparison():
    """The second review's false alarm: "≥ 65 years" names the row, and its figure stands before the share in parentheses."""
    for name in ('≥ 65 years', '< 20', '≥ 65'):
        assert found([(name, 72), ('120', 250), ('(12.3)', None)]) == []
    assert (
        found([('≥ 65 years 120', 72), ('(12.3)', None)])
        == []
        == found([('Men', 72), ('≥ 65 years', 120), ('120', 250), ('(12.3)', None)])
    )
    assert found([('y', 72), ('≥ 0', 120), ('(3)', None)]) == ['(3)']  # no figure after it: an equation set wide
    assert found([('y', 72), ('≥ 0', 120), ('for all n', 180), ('(3)', None)]) == [
        '(3)'
    ]  # words after it, not a figure
    assert found([('≥ 3x + 2', 72), ('(3)', None)]) == ['(3)'] == found([('> 2 = a', 72), ('5', 250), ('(3)', None)])
    assert found([('r = .45', 72), ('45.0', 250), ('(46)', None)]) == [
        '(46)'
    ]  # reads like an equation: a known false alarm


def test_the_number_must_end_at_the_pages_right_edge():
    """No column ends there either: a number in the middle of the page is a figure or a mention."""
    assert found([('y = a + b', 72), ('(3)', 200)]) == []


def test_characters_drawn_out_of_order():
    L = page([('y = a + b', 120), ('(3)', None)])
    L[-1][2].reverse()
    assert [x['number'] for x in E.numbered(L)] == ['(3)']
    assert E.numbered(L)[0]['runs'] == [(None, 1)] and E.numbered([]) == []


# ---------------------------------------------------------------- verify.py
def test_verify_leaves_out_an_equation_with_its_description(tmp_path):
    """Page 1: in a paragraph; page 2: a Formula with no description; page 3: a Formula a person described; page 4: no number."""
    eq = b'/P <</MCID 1>> BDC BT /F1 10 Tf 40 200 Td (a = b + c) Tj 230 0 Td (\\(3\\)) Tj ET EMC'

    def tags(pdf, pages, res):
        doc = pdf.Root.StructTreeRoot.K
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        for i, (s, alt) in enumerate(
            [('/P', None), ('/Formula', None), ('/Formula', 'a equals b plus c'), ('/P', None)]
        ):
            el = pdf.make_indirect(
                pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name(s), P=doc, Pg=pages[i], K=1)
            )
            if alt:
                el.Alt = pikepdf.String(alt)
            doc.K.append(el)
            nums[2 * i + 1].append(el)

    a = build(str(tmp_path / 'a.pdf'), [eq, eq, eq, eq.replace(b'\\(3\\)', b'')], 'inline', extra=tags)
    b = str(tmp_path / 'b.pdf')
    shutil.copyfile(a, b)
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), a, b],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    with open(b + '.verify.json', encoding='utf-8') as f:
        got = json.load(f)['structure_rules']['equations']
    assert got == [{'page': 1, 'equations': 1}, {'page': 2, 'equations': 1}]


@pytest.mark.parametrize(
    'name',
    [
        'ABCDEF+CMMI10',
        'cmsy7',
        'CMEX10',
        'MSBM10',
        'EUFM10',
        'rsfs10',
        'txsy',
        'MTMI',
        'MT-Extra',
        'EuclidSymbol',
        'Euclid Symbol',
        'CambriaMath',
        'STIXMath-Regular',
        'STIXTwoMath',
        'LMMathItalic10-Regular',
        'XITSMath-Bold',
        'MathematicalPi-One',
        'NewCMMath-Book',
    ],
)
def test_the_name_of_a_math_font(name):
    assert E.math_font(name)


@pytest.mark.parametrize(
    'name',
    [
        'CMR10',
        'CMBX12',
        'Symbol',
        'SymbolMT',
        'Euclid',
        'Euclid-Bold',
        'Eurostile',
        'TeXGyreTermes-Regular',
        'MTexture',
        'Mathilde',
        'Aftermath',
        'TimesNewRomanPSMT',
        'Wingdings',
        'GlyphLessFont',
        '',
        None,
    ],
)
def test_the_name_of_another_font(name):
    assert not E.math_font(name)


def test_verify_names_the_pages_that_use_a_math_font(tmp_path):
    """Page 1: on the page; 2: in a reused drawing; 3: in decoration; 4: in a Formula a person described; 5: a math font listed and not used; 6: a described
    Formula, and one sign outside it."""
    sign = lambda mcid, tag=b'/P': tag + b' <</MCID %d>> BDC BT /M1 10 Tf 40 200 Td (x) Tj ET EMC ' % mcid

    def tags(pdf, pages, res):
        res.Font.M1 = pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name('/ABCDEF+CMMI10'),
            Encoding=pikepdf.Name.WinAnsiEncoding,
            FontDescriptor=pikepdf.Dictionary(
                Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name('/ABCDEF+CMMI10'), Flags=4
            ),
        )
        res.XObject.Fm1.Resources.Font = res.Font
        doc = pdf.Root.StructTreeRoot.K
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        for i, m, s, alt in (
            (0, 1, '/P', None),
            (1, 1, '/P', None),
            (3, 1, '/Formula', 'x'),
            (5, 1, '/Formula', 'x'),
            (5, 2, '/P', None),
        ):
            el = pdf.make_indirect(
                pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name(s), P=doc, Pg=pages[i], K=m)
            )
            if alt:
                el.Alt = pikepdf.String(alt)
            doc.K.append(el)
            nums[2 * i + 1].append(el)

    a = build(
        str(tmp_path / 'a.pdf'),
        [
            sign(1),
            b'/P <</MCID 1>> BDC /Fm1 Do EMC',
            b'/Artifact BMC BT /M1 10 Tf 40 200 Td (x) Tj ET EMC',
            sign(1, b'/Formula'),
            b'',
            sign(1, b'/Formula') + sign(2),
        ],
        'inline',
        forms={'Fm1': b'BT /M1 10 Tf 40 200 Td (x) Tj ET'},
        extra=tags,
    )
    b = str(tmp_path / 'b.pdf')
    shutil.copyfile(a, b)
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), a, b],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    with open(b + '.verify.json', encoding='utf-8') as f:
        assert json.load(f)['structure_rules']['math_fonts'] == [1, 2, 6]


# ---------------------------------------------------------------- one row, never counted twice
F = {'equations': [{'page': p, 'equations': 2} for p in (4, 5, 9)]}
AI = {'what': 'Equations have no description', 'why': 'A person has to write them.', 'topic': 'OCR and Text'}


def row(found, deferrals=()):
    out, _ = SR.rows(dict({'heads': []}, **found), [], [], cite, cite_range, math_said=SR.math_said(found, deferrals))
    return [(r['what'], r['pages']) for r in out]


ALONE = [('Numbered equations on at least 3 pages: PDF 4, PDF 5, PDF 9', [4, 5, 9])]


def test_the_row_and_its_topic():
    assert row(F) == ALONE and topics.for_exec(ALONE[0][0]) == 'OCR and Text' and ALONE[0][0].startswith(SR.PREFIXES)
    assert row({'equations': F['equations'][:1]}) == [('Numbered equations on at least 1 page: PDF 4', [4])]
    assert row({'heads': []}) == []  # a run verified before this check


def test_a_deferral_about_math_takes_the_pages_it_names():
    assert row(F, [dict(AI, pages=[4, 5, 9])]) == [] == row(F, [dict(AI, page_range=[1, 20])])
    assert row(F, [dict(AI, pages=[4])]) == [('Numbered equations on at least 2 pages: PDF 5, PDF 9', [5, 9])]
    assert row(F, [dict(AI, what='Garbled text', why='The formulae are misread.', pages=[4, 5, 9])]) == []
    assert row(F, []) == ALONE  # taken out in review: counted again


def test_a_page_two_deferrals_name_goes_to_the_first():
    assert SR.equations_said(F, [dict(AI, pages=[4, 5]), dict(AI, pages=[5, 9]), dict(AI, pages=[4])]) == {
        0: [4, 5],
        1: [9],
    }


def test_a_deferral_about_something_else_or_with_no_page_does_not():
    other = dict(AI, what='Tables have no headers', why='Check the aftermath section.', pages=[4, 5, 9])
    assert row(F, [other]) == ALONE == row(F, [dict(AI)]) and SR.page_notes(F, [other]) == {}


def test_the_deferral_says_what_the_check_found():
    assert SR.page_notes(F, [dict(AI, pages=[4, 5])]) == {
        0: "The pipeline's check also found numbered equations on PDF 4–5."
    }


def test_the_report(tmp_path):
    from test_band_whole_lines import report

    f = {'equations': [{'page': 1, 'equations': 1}, {'page': 2, 'equations': 3}]}
    (tmp_path / 'a').mkdir()
    md, rec = report(tmp_path / 'a', [], {}, {'structure_rules': f}, [dict(AI, pages=[1])])
    assert "A person has to write them. The pipeline's check also found numbered equations on PDF 1. [PDF 1" in md
    assert [(d['what'], d['pages']) for d in rec['apply']['deferred']] == [
        ('Numbered equations on at least 1 page: PDF 2', [2])
    ]
    assert 'Numbered equations on at least 1 page: PDF 2' in md and 'a description written by a person' in md


# ---- the other pages that use a math font
M = {'math_fonts': [2, 4, 7, 8]}
FONTS = [('Pages that use a math font: 4 (PDF 2, PDF 4, PDF 7, PDF 8)', [2, 4, 7, 8])]


def test_the_row_on_math_fonts_leaves_out_the_pages_with_numbered_equations():
    assert row(M) == FONTS and topics.for_exec(FONTS[0][0]) == 'OCR and Text' and FONTS[0][0].startswith(SR.PREFIXES)
    assert row({**F, **M}) == ALONE + [('Pages that use a math font: 3 (PDF 2, PDF 7, PDF 8)', [2, 7, 8])]
    assert row({**F, 'math_fonts': [4, 9]}) == ALONE and row({'math_fonts': []}) == []
    why = SR.rows(dict(M, heads=[]), [], [], cite, cite_range)[0][0]['why']
    assert (
        'a description written by a person' in why and 'a single sign' in why and 'Scanned pages have no fonts' in why
    )


def test_a_deferral_about_math_takes_the_pages_with_a_math_font():
    both = {**F, **M}
    d = [dict(AI, pages=[2, 4])]
    assert row(both, d) == [
        ('Numbered equations on at least 2 pages: PDF 5, PDF 9', [5, 9]),
        ('Pages that use a math font: 2 (PDF 7, PDF 8)', [7, 8]),
    ]
    assert SR.page_notes(both, d) == {
        0: "The pipeline's check also found numbered equations on PDF 4. The pipeline's check found a math font on PDF 2."
    }
    assert SR.page_notes(M, [dict(AI, pages=[7, 8])]) == {0: "The pipeline's check also found a math font on PDF 7–8."}
    assert row(M, [dict(AI, what='Tables have no headers', why='Check them.', pages=[2, 4])]) == FONTS


# ---------------------------------------------------------------- the evaluation page
def rec(pages=0, tags=0):
    return {
        'workorder': {'deferrals': []},
        'verify': {
            'tree': {'types': {'P': 9, **({'Formula': tags} if tags else {})}},
            'structure_rules': {'equations': [{'page': p + 1, 'equations': 1} for p in range(pages)]},
        },
    }


def formulas(r):
    return V.evidence(r)['formulas']


def test_the_formulas_line_says_what_was_found():
    e = formulas(rec(104))
    assert (e['label'], e['text']) == (
        V.PERSON,
        'The automated check found at least 104 pages with numbered equations. No formulas are tagged.',
    )
    assert e['pages'] == list(range(1, 105)) and e['none'] is False
    assert (
        formulas(rec(1))['text']
        == 'The automated check found at least 1 page with numbered equations. No formulas are tagged.'
    )
    e = formulas(rec(2, 3))
    assert (e['label'], e['text'], e['pages']) == (
        V.PERSON,
        '3 formulas. The automated check also found at least 2 pages with numbered equations that have no description.',
        [1, 2],
    )


def test_the_formulas_line_names_the_pages_with_a_math_font():
    def fonts(ps, *a):
        r = rec(*a)
        r['verify']['structure_rules']['math_fonts'] = ps
        return formulas(r)

    e = fonts([3, 5])
    assert (e['label'], e['pages'], e['none']) == (V.PERSON, [3, 5], False)
    assert (
        e['text']
        == 'The automated check found 2 pages that use a math font. Such a font usually means formulas. No formulas are tagged.'
    )
    e = fonts([1, 5], 2)
    assert e['pages'] == [1, 2, 5]
    assert (
        e['text']
        == 'The automated check found at least 2 pages with numbered equations. It also found 1 other page that uses a math font. Such a font usually means formulas. No formulas are tagged.'
    )
    assert (
        fonts([5], 0, 3)['text']
        == '3 formulas. The automated check also found 1 page that uses a math font. Such a font usually means formulas.'
    )
    e = fonts([])
    assert e['label'] == V.NONE_FOUND
    assert (
        e['text']
        == 'No formulas are tagged, and no numbered equations and no math fonts were found. Other formulas can be missed, and scanned pages have no fonts to check.'
    )


def test_the_formulas_line_with_no_equations_found_and_on_an_older_record():
    e = formulas(rec())
    assert (
        e['label'] == V.NONE_FOUND
        and e['text']
        == 'No formulas are tagged, and no numbered equations were found. Equations without a number at the right are not looked for.'
    )
    old = rec()
    del old['verify']['structure_rules']  # made before this check
    e = formulas(old)
    assert (
        e['label'] == V.NONE_FOUND
        and e['text'] == 'No formulas are tagged. No automated check looks for formulas that are not tagged.'
    )
    assert 'equations' not in formulas(rec(0, 1))['text']


@pytest.mark.parametrize(
    'tags, start',
    [
        (0, 'The automated check found at least 2 pages'),
        (3, '3 formulas. The automated check also found at least 2 pages'),
    ],
)
def test_the_report_naming_the_equations_too_links_to_deferred(tags, start):
    """A real run lists the same pages in the pipeline's own row, which mentions equations; the link is there with formulas tagged or not."""
    r = rec(2, tags)
    assert formulas(r)['section'] != V.DEFERRED  # the report doesn't mention math
    r['apply'] = {
        'deferred': [{'what': 'Numbered equations on at least 2 pages: PDF 1–2', 'why': 'x', 'pages': [1, 2]}]
    }
    e = formulas(r)
    assert e['text'].startswith(start) and e['pages'] == [1, 2] and e['section'] == V.DEFERRED


def test_not_applicable_needs_no_note_when_equations_are_listed():
    ok = {x['key']: {'result': 'pass'} for x in REL.CHECKLIST['screen_reader']}
    d = {'by': 'Kim', 'fields': {'screen_reader': 'NVDA 2026.1'}, 'items': dict(ok, formulas={'result': 'na'})}
    assert REL.validate('screen_reader', d, {'n_pages': 200})['items']['formulas'] == {'result': 'na'}


def test_a_result_saved_before_this_check_still_loads(tmp_path):
    """Not Applicable without a note, recorded when the record listed no equations: reading it never validates it again."""
    from test_release import chk, SR_OK, A

    d = tmp_path / 'release'
    d.mkdir()
    c = chk(A, dict(SR_OK, formulas={'result': 'na'}))
    (d / 'checks.json').write_text(json.dumps(dict(REL.empty()['checks'], screen_reader=[c])), encoding='utf-8')
    rel = REL.load(str(tmp_path))
    assert rel['checks']['screen_reader'][0]['items']['formulas'] == {'result': 'na'}
    assert (
        REL.complete(rel['checks']['screen_reader'][0], 'screen_reader')
        and REL.issues(rel['checks']['screen_reader'][0], 'screen_reader') == []
    )
