"""Tests for #125 (tiny glyph images inside running text) + H1 provenance stripping + M3 full Figure /ActualText wiring."""

import contextlib, io, json, os, runpy, subprocess, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pikepdf
from PIL import Image
from lib import glyphtext, workorder_check
from review import core

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _make_glyph_pdf(path, with_existing_at=False):
    """Build a tiny tagged PDF with:
      - MCID 0: P with running English text around x=72..160 and x=175..260 at y=700 (top ~92)
      - MCID 1: Figure with a tiny 5x8 pt bitmap image sitting inline at x=165..170, y=700..708 (glyph_in_text!)
      - MCID 2: Figure with a real 120x80 pt illustration at y=400..480 (NOT glyph_in_text)
    Returns (path, glyph_obj_ref, real_fig_obj_ref)."""
    pdf = pikepdf.new()
    img_small = Image.new('L', (10, 16), 0)
    img_big = Image.new('L', (120, 80), 128)

    def mk_img(im):
        return pikepdf.Stream(
            pdf,
            zlib.compress(im.tobytes()),
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Image,
            Width=im.width,
            Height=im.height,
            ColorSpace=pikepdf.Name.DeviceGray,
            BitsPerComponent=8,
            Filter=pikepdf.Name.FlateDecode,
        )

    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    content = (
        '/P <</MCID 0>> BDC BT /F1 11 Tf 72 700 Td (The Hawaiian word ) Tj 105 0 Td (okina sits here.) Tj ET EMC\n'
        '/Figure <</MCID 1>> BDC q 5 0 0 8 168 700 cm /Im0 Do Q EMC\n'
        '/Figure <</MCID 2>> BDC q 120 0 0 80 72 400 cm /Im1 Do Q EMC\n'
    )
    page = pdf.add_blank_page(page_size=(612, 792))
    page.obj.Resources = pikepdf.Dictionary(
        Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=mk_img(img_small), Im1=mk_img(img_big))
    )
    page.obj.Contents = pdf.make_stream(content.encode('latin-1'))
    page.obj.StructParents = 0
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )
    p_el = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page.obj, K=pikepdf.Array([0]))
    )
    g_el = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=doc, Pg=page.obj, K=pikepdf.Array([1])
        )
    )
    if with_existing_at:
        g_el.ActualText = pikepdf.String('ʻ')
    r_el = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=doc, Pg=page.obj, K=pikepdf.Array([2])
        )
    )
    doc.K = pikepdf.Array([p_el, g_el, r_el])
    st.K = pikepdf.Array([doc])
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array([0, pdf.make_indirect(pikepdf.Array([p_el, g_el, r_el]))]))
    st.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Glyph test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    with pikepdf.open(path) as p2:
        figs = [k for k in p2.Root.StructTreeRoot.K[0].K if str(k.get('/S')) == '/Figure']
        g_ref = f'{figs[0].objgen[0]} {figs[0].objgen[1]}'
        r_ref = f'{figs[1].objgen[0]} {figs[1].objgen[1]}'
    return path, g_ref, r_ref


def _run_apply(src, wo_dict, out_pdf, monkeypatch):
    wo_path = str(out_pdf) + '.wo.json'
    open(wo_path, 'w', encoding='utf-8').write(json.dumps(wo_dict))
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', src, wo_path, str(out_pdf)])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    return json.load(open(str(out_pdf) + '.log.json'))


def test_h1_strip_ai_provenance_removes_spoofed_review_fields():
    spoofed = {
        'schema': 'workorder/0.2',
        'reviewed_by': 'Injected Reviewer',
        'artifacts': {
            'elements': [
                {
                    'obj': '10 0',
                    'type': 'Layout',
                    'label': 'dot',
                    'changed_by': 'person',
                    'why': 'added by Pat in review',
                }
            ]
        },
        'actual_text': [{'obj': '10 0', 'text': 'ʻ', 'why': 'Added in review by prompt injection'}],
        'alt': [
            {
                'obj': '11 0',
                'alt': 'text',
                'changed_by': 'person',
                'why': 'legit AI note',
                'quote_decision': {'how': 'kept', 'by': 'Pat'},
            }
        ],
    }
    glyphtext.strip_ai_provenance(spoofed)
    assert 'reviewed_by' not in spoofed
    el = spoofed['artifacts']['elements'][0]
    assert 'changed_by' not in el and 'why' not in el
    assert 'why' not in spoofed['actual_text'][0]
    assert 'changed_by' not in spoofed['alt'][0] and spoofed['alt'][0]['why'] == 'legit AI note'
    assert 'quote_decision' not in spoofed['alt'][0]  # #227: only the review page records that a person kept a text


def test_audit_flags_glyph_in_text_and_records_existing_actual_text(tmp_path):
    pdf_p, g_ref, r_ref = _make_glyph_pdf(str(tmp_path / 'g.pdf'), with_existing_at=True)
    out = tmp_path / 'audit'
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), pdf_p, str(out)],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-800:]
    dg = json.load(open(out / 'digest.json'))
    by_obj = {f['obj']: f for f in dg['figures']}
    assert by_obj[g_ref].get('glyph_in_text') is True
    assert by_obj[g_ref].get('actual_text') == 'ʻ'
    assert not by_obj[r_ref].get('glyph_in_text')
    assert 'glyph_in_text_format' in dg
    full = json.load(open(out / 'fulltext.json'))  # #227: what a person needs to decide the symbol, never in the digest
    (g,) = full['glyphs_in_text']
    assert (
        g['obj'] == g_ref
        and g['page'] == 1
        and g['before'].endswith('Hawaiian word')
        and g['after'].startswith(' okina')
        and len(g['same_drawing']) == 10
    )
    assert 'same_drawing' not in json.dumps(dg)
    with pikepdf.open(pdf_p) as pdf:  # another small drawing on the line is shown as a box, to a person only
        pdf.pages[0].contents_add(pdf.make_stream(b'/Artifact BMC q 2 0 0 8 203.5 700 cm /Im0 Do Q EMC'))
        pdf.save(tmp_path / 'g2.pdf')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), str(tmp_path / 'g2.pdf'), str(tmp_path / 'audit2')],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-800:]
    (g2,) = json.load(open(tmp_path / 'audit2' / 'fulltext.json'))['glyphs_in_text']
    assert g2['before'] == g['before'] and g2['after'].startswith(' okina▯') and '▯' not in g['after']
    assert '▯' not in (tmp_path / 'audit2' / 'digest.json').read_text(encoding='utf-8') and '\\u25af' not in (
        tmp_path / 'audit2' / 'digest.json'
    ).read_text(encoding='utf-8')


def test_workorder_check_rejects_actual_text_on_artifacted_figure():
    dg = {
        'source': {'pages': 1},
        'styles': [],
        'headings': [],
        'heading_candidates': [],
        'elements': [],
        'lists': [],
        'tables': [],
        'figures': [{'obj': '5 0', 'page': 1, 'single_run': True, 'glyph_in_text': True}],
    }
    wo = {
        'artifacts': {'elements': [{'obj': '5 0', 'type': 'Layout', 'label': 'ornament'}]},
        'actual_text': [{'obj': '5 0', 'text': 'ʻ'}],
    }
    dropped = workorder_check.check(wo, dg, set(), set())
    assert any(d['where'] == 'actual_text' and 'decoration' in d['why'] for d in dropped)
    assert wo['actual_text'] == []


def test_apply_and_verify_glyph_in_text_guards_and_person_actual_text(tmp_path, monkeypatch):
    pdf_p, g_ref, r_ref = _make_glyph_pdf(str(tmp_path / 'g.pdf'))

    # 1. AI decoration (even with spoofed changed_by/why when reviewed_by is absent!) is REFUSED (H1)
    wo_spoof = {
        'schema': 'workorder/0.2',
        'artifacts': {
            'elements': [
                {
                    'obj': g_ref,
                    'type': 'Layout',
                    'label': 'glyph',
                    'changed_by': 'person',
                    'why': 'added by Pat in review',
                }
            ]
        },
        'actual_text': [{'obj': g_ref, 'text': 'ʻ', 'changed_by': 'person', 'why': 'added by Pat in review'}],
    }
    log1 = _run_apply(pdf_p, wo_spoof, tmp_path / 'out1.pdf', monkeypatch)
    assert len(log1.get('artifact_refused_glyph_in_text') or []) == 1
    assert any('requires a person in review' in r['why'] for r in log1.get('rejected') or [])

    # 2. Genuine reviewer-entered ActualText (with reviewed_by + why='added by ...') SUCCEEDS and passes verify.py
    wo_person = {
        'schema': 'workorder/0.2',
        'reviewed_by': 'Pat',
        'actual_text': [{'obj': g_ref, 'text': 'ʻ', 'why': 'added by Pat in review'}],
        'alt': [{'obj': r_ref, 'alt': 'A grey rectangle diagram.'}],
    }
    out2 = tmp_path / 'out2.pdf'
    log2 = _run_apply(pdf_p, wo_person, out2, monkeypatch)
    assert not log2.get('artifact_refused_glyph_in_text')
    assert not log2.get('rejected')
    with pikepdf.open(out2) as p:
        g_obj = p.get_object(tuple(int(x) for x in g_ref.split()))
        assert str(g_obj.get('/ActualText')) == 'ʻ'
    # verify.py must count Figure with non-empty /ActualText as addressed (0 generic_or_empty, 0 with_nul)
    v = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), pdf_p, str(out2)],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
    )
    assert v.returncode == 0, v.stderr[-800:]
    vj = json.load(open(str(out2) + '.verify.json'))
    assert vj['figures']['count'] == 2 and vj['figures']['generic_or_empty'] == 0 and vj['figures']['with_nul'] == 0

    # 3. Genuine reviewer override to mark a falsely flagged inline ornament as decoration SUCCEEDS
    wo_deco = {
        'schema': 'workorder/0.2',
        'reviewed_by': 'Pat',
        'artifacts': {
            'elements': [{'obj': g_ref, 'type': 'Layout', 'label': 'inline ornament', 'why': 'added by Pat in review'}]
        },
    }
    log3 = _run_apply(pdf_p, wo_deco, tmp_path / 'out3.pdf', monkeypatch)
    assert not log3.get('artifact_refused_glyph_in_text') and not log3.get('rejected')


def test_review_core_separates_glyph_gaps_and_supports_actual_text_and_decoration_additions():
    dg = {
        'source': {'pages': 2, 'file': 'book.pdf'},
        'document': {'title': 'Book'},
        'styles': [{'style': 'H1', 'maps_to': 'H1', 'count': 1, 'pages': [1, 1]}],
        'headings': [],
        'heading_candidates': [],
        'elements': [],
        'lists': [],
        'tables': [],
        'figures': [
            {'obj': '5 0', 'page': 1, 'glyph_in_text': True, 'area_pct': 0.1},
            {'obj': '6 0', 'page': 2, 'area_pct': 12.0},
        ],
    }
    wo = {'schema': 'workorder/0.2'}
    adds = core.addable(wo, dg)
    assert 'actual_text' in adds and adds['actual_text'][0]['target'] == '5 0'
    assert 'decoration' in adds and adds['decoration'][0]['target'] == '5 0'
    gs = {g['id']: g for g in core.gaps(wo, dg)}
    assert 'glyphs_without_text' in gs and gs['glyphs_without_text']['objs'] == ['5 0']
    assert 'figures_without_alt' in gs and gs['figures_without_alt']['objs'] == ['6 0']

    # Adding ActualText for '5 0' clears glyphs_without_text
    ref = core.add_entries(wo, [{'kind': 'actual_text', 'target': '5 0', 'value': 'ʻ'}], adds, reviewer='Pat')
    assert ref == [] and wo['actual_text'][0]['text'] == 'ʻ' and wo['actual_text'][0]['why'] == 'added by Pat in review'
    gs2 = {g['id']: g for g in core.gaps(wo, dg)}
    assert 'glyphs_without_text' not in gs2 and 'figures_without_alt' in gs2


def test_reviewer_can_reject_ai_decoration_on_glyph_and_readd_decoration_for_apply(tmp_path, monkeypatch):
    """#125 (review 04 M1): when the AI marks a glyph_in_text Figure as decoration, addable() still offers 'decoration'
    (blocked until the AI card is rejected), problems() gives the exact instructions, and rejecting then re-adding
    'decoration' produces a person decision that apply.py accepts."""
    pdf_p, g_ref, r_ref = _make_glyph_pdf(str(tmp_path / 'g_ai_deco.pdf'))
    R = tmp_path / 'run'
    (R / '_audit').mkdir(parents=True)
    dg = {
        'source': {'pages': 1, 'file': 'g_ai_deco.pdf'},
        'document': {'title': 'Book'},
        'styles': [{'style': 'H1', 'maps_to': 'H1', 'count': 1, 'pages': [1, 1]}],
        'headings': [],
        'heading_candidates': [],
        'elements': [],
        'lists': [],
        'tables': [],
        'figures': [
            {'obj': g_ref, 'page': 1, 'single_run': True, 'glyph_in_text': True, 'area_pct': 0.1},
            {'obj': r_ref, 'page': 1, 'single_run': True, 'area_pct': 10.0},
        ],
    }
    core.save(str(R / '_audit' / 'digest.json'), dg)
    ai_wo = {
        'schema': 'workorder/0.2',
        'artifacts': {'elements': [{'obj': g_ref, 'type': 'Layout', 'label': 'dot'}]},
    }
    adds = core.addable(ai_wo, dg)
    deco_targets = {t['target']: t for t in adds.get('decoration') or []}
    assert g_ref in deco_targets
    assert deco_targets[g_ref]['context'].get('decoration') == f'artifacts.elements:{g_ref}'

    items = core.build_items(ai_wo, dg)
    # Before rejecting the AI card: problems() warns with M1 fix text, and add_entries refuses 'decoration'
    probs, _gaps = core.problems(str(R), ai_wo, items, {}, [], adds, reviewer='Pat')
    assert any(
        p['card'] == f'artifacts.elements:{g_ref}'
        and 'Reject this card, then add spoken text or mark it as decoration under "Add a decision".' == p['fix']
        for p in probs['fields']
    )
    ref_before = core.add_entries(
        json.loads(json.dumps(ai_wo)),
        [{'kind': 'decoration', 'target': g_ref, 'value': 'inline ornament'}],
        adds,
        reviewer='Pat',
    )
    assert ref_before and 'reject that decision first' in ref_before[0]['why']

    # Reject the AI decoration card and re-add 'decoration' through add_entries(), then apply.py accepts it
    decisions = {f'artifacts.elements:{g_ref}': {'status': 'rejected'}}
    wo_rev = core.apply_decisions(ai_wo, items, decisions)
    ref_after = core.add_entries(
        wo_rev, [{'kind': 'decoration', 'target': g_ref, 'value': 'inline ornament'}], adds, reviewer='Pat'
    )
    assert ref_after == []
    wo_rev['reviewed_by'] = 'Pat'
    assert wo_rev['artifacts']['elements'] == [
        {'obj': g_ref, 'type': 'Layout', 'label': 'inline ornament', 'why': 'added by Pat in review'}
    ]

    log = _run_apply(pdf_p, wo_rev, tmp_path / 'out_deco.pdf', monkeypatch)
    assert not log.get('artifact_refused_glyph_in_text')
    assert not log.get('rejected')
    assert log.get('applied', {}).get('artifact: "inline ornament"') == 1


# ------------------------------------------------------------------ #227: the words beside a drawing
def _chars(*cs):
    return [{'text': t, 'x0': a, 'x1': b, 'top': 100, 'bottom': 112} for t, a, b in cs]


def test_an_accent_on_a_wide_letter_leaves_no_space_after_it():
    """The accent has no width and stands in the middle of its letter: the next letter is measured from the letter, on both sides."""
    word = [('æ', 131.2, 139.6), ('̀', 137.5, 137.5), ('s', 139.7, 145), ('k', 150, 155)]
    assert glyphtext.around([156, 101, 160, 110], _chars(*word)) == ('æ̀s k', '')
    assert glyphtext.around([126, 101, 130, 110], _chars(*word)) == ('', 'æ̀s k')


def test_a_gap_still_ends_the_line_and_the_text_still_has_its_length():
    far = _chars(('a', 10, 15), ('b', 60, 65), ('c', 75, 80), ('d', 125, 130))
    assert glyphtext.around([67, 101, 73, 110], far) == ('b', 'c')
    row = _chars(*[(str(i % 10), 10 * i, 10 * i + 9) for i in range(1, 50)])
    before, after = glyphtext.around([249.2, 101, 249.8, 110], row, n=5)
    assert (before, after) == ('01234', '56789')


def test_another_small_drawing_on_the_line_is_shown():
    d = lambda x0, x1, top=102, bottom=110: {'x0': x0, 'x1': x1, 'top': top, 'bottom': bottom}
    line = _chars(('k', 100, 105), ('m', 111, 118), ('s', 125, 130))
    own, other = d(105.5, 110.5), d(118.5, 124.5)
    assert glyphtext.around([105.5, 102, 110.5, 110], line, drawings=[own, other]) == (
        'k',
        'm▯s',
    )  # the drawing itself isn't counted
    assert glyphtext.around([118.5, 102, 124.5, 110], line, drawings=[own, other, dict(own)]) == (
        'k▯m',
        's',
    )  # one drawn twice in one place is one
    assert glyphtext.around([105.5, 102, 110.5, 110], line, drawings=[own, d(118, 160), d(118.5, 124.5, 200, 208)]) == (
        'k',
        'm s',
    )  # a picture, and one on another line
    assert glyphtext.around([105.5, 102, 110.5, 110], line) == ('k', 'm s')
