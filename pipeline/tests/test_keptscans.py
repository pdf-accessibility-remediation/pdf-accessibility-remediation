"""Review 06 H2: page scans intake kept as figures (#128) are marked in the digest, and the executor refuses alt text on them
that transcribes the page's text (lib/keptscans.py alt_verdict, apply.py op_alt); a short quoted phrase is written and
listed to check (102c, Patrick 2026-12-20). Synthetic PDFs and alt texts only; no model call."""

import os, sys, json, hashlib, runpy, io, contextlib, re
import pikepdf, pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import keptscans as K  # noqa: E402

LINE = 'The harvest festival was held each autumn in the village square, where families gathered to share food.'
# a made-up page of text with a caption, for the transcription tests
PAGE = (
    'Figure 4. Fishing boats drawn up on the beach below the old lighthouse. '
    + LINE
    + ' The elders spoke first, then the '
    'children sang the songs their grandparents had taught them, and the boats were blessed one by one before the season '
    'opened. Visitors came from the hill villages on foot, carrying baskets of fruit and bundles of cloth to trade, and the '
    'market stayed open long after dark under strings of paper lanterns.'
)
DESC = 'Photograph of a wide sandy beach with five wooden boats pulled above the waterline and a tall white tower on the rocks behind them.'


def kind(alt, page, **kw):
    return K.alt_verdict(alt, page, **kw)[0]


def test_a_copied_line_is_refused_and_a_description_is_not():
    page = LINE + ' The elders spoke first, then the children sang.'
    assert K.alt_verdict('Page of text: ' + LINE[:60], page)[1].startswith('it repeats')
    assert kind('A photograph of a crowded village square with long tables of food under paper lanterns.', page) is None
    assert kind('A page of printed text about a harvest festival.', page) is None  # names the page: no copy


def test_the_limits_white_space_and_case():
    page = 'abcdefghij klmnopqrstuvwxyz'
    assert (
        kind('x abcde fghijklmnopqrst y', page) == 'refused'
    )  # 20 shared letters, most of the alt: spaces ignored on both sides
    assert kind('x abcdefghijklmnopqrs y', page) is None  # 19: under the run that counts
    assert kind('ABCDEFGHIJKLMNOPQRST', page) == 'refused'  # letter case ignored by default
    assert kind('ABCDEFGHIJKLMNOPQRST', page, fold=False) is None  # as written: the copy in capitals passes
    run = ''.join(chr(0x100 + i) for i in range(90))  # 90 different letters, so each run is one piece
    pad = 'x' * 200  # a long description around the copy
    assert [kind(pad + run[:k], run, fold=False) for k in (49, 50, 79, 80)] == [
        'check',
        'check',
        'check',
        'refused',
    ]  # one run of 80 (50 until 2026-12-24)
    assert kind('x' * 20 + run[:20], run, fold=False) == 'refused'  # half the alt copied
    assert kind('x' * 21 + run[:20], run, fold=False) == 'check'  # just under half
    assert [kind('x' * n + run[:79], run, fold=False) for n in (79, 80)] == [
        'refused',
        'check',
    ]  # the longest run that is written, at half and just under
    assert K.alt_verdict(pad + run[:79], run, fold=False)[1].startswith(
        'it quotes 79 characters'
    )  # the note says how many


def test_a_caption_quoted_in_a_description_is_written_to_check():
    """Patrick, 2026-12-20 (102c): a description may quote a short printed phrase; it is listed for a person to check. A caption
    restated as most of the alt is still refused."""
    page = 'Plate 2. A grey field at the edge of the village, photographed in the early morning.'
    v = K.alt_verdict(
        'Photograph of a wide, empty field under a pale sky, with a line of trees on the horizon: Plate 2. A grey field '
        'at the edge of the village.',
        page,
    )
    assert v[0] == 'check' and v[1].startswith("it quotes 38 characters of the page's OCR text")
    assert (
        kind('Plate 2. A grey field at the edge of the village: a wide, empty field under a pale sky.', page)
        == 'refused'
    )
    assert kind('Plate 2: a wide, empty field under a pale sky.', page) is None


def pieces(k):
    """Word-aligned pieces of PAGE whose letters (white space removed) number k or a little more."""
    ws, out = PAGE.split(), []
    for s in range(len(ws)):
        t = ''
        for w in ws[s:]:
            t += w + ' '
            if len(re.sub(r'\s', '', t)) >= k:
                out.append(t.strip())
                break
    return out


@pytest.mark.parametrize('k', [55, 80, 150])
def test_every_transcription_is_refused(k):
    """102c: the synthetic transcriptions built from the page's own text: alone and four pieces making up a page, and after
    a real description when they have 80 characters or more."""
    ps = pieces(k)
    assert ps
    for p in ps:
        assert kind('Page of text: ' + p, PAGE) == 'refused', p
        if k >= K.ALT_COPY_RUN:
            assert kind(DESC + ' ' + p, PAGE) == 'refused', p
    assert kind(' '.join(pieces(100)[::8][:4]), PAGE) == 'refused'


def test_a_shorter_copy_inside_a_description_is_listed_to_check():
    """102c: what the guard lets through (a 20 to 79 character copy in a longer description) is never silent."""
    short = [
        p for p in pieces(30) + pieces(40) + pieces(55) + pieces(65) if len(re.sub(r'\s', '', p)) < K.ALT_COPY_RUN - 1
    ]
    assert len(short) > 60
    for p in short:  # (- 1: the period that ends DESC can be copied too)
        assert kind(DESC + ' ' + p, PAGE) == 'check', p


def test_cjk_the_layer_lacks():
    assert K.alt_verdict('A page headed 春天的山上開滿了紅色花朵 in large type.', 'Page 14 Spring')[1].startswith(
        'it holds 12 Chinese'
    )
    assert kind('A page headed 春天的山上 in large type.', 'Page 14 Spring') is None  # 5: under the limit
    assert (
        kind('A title in Chinese, 春天的山上開, beside a map.', 'Map 春天的山上開 of the hills') is None
    )  # in the layer
    assert K.alt_verdict('はるのやまにはなが', '')[1].startswith('it holds 9')  # kana count too


def scan_pdf(path, text):
    """One page: a full-page image tagged Figure (MCID 0) and invisible OCR text in a P (MCID 1), like an OCR'd scan."""
    pdf = pikepdf.new()
    img = pikepdf.Stream(
        pdf,
        b'\x80' * 16,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=4,
        Height=4,
        ColorSpace=pikepdf.Name.DeviceGray,
        BitsPerComponent=8,
    )
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    c = (
        b'/Figure <</MCID 0>> BDC q 612 0 0 792 0 0 cm /Im0 Do Q EMC\n/P <</MCID 1>> BDC BT 3 Tr /F1 10 Tf 72 700 Td ('
        + text.encode('latin-1')
        + b') Tj ET EMC\n'
    )
    pdf.pages.append(
        pikepdf.Page(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=[0, 0, 612, 792],
                StructParents=0,
                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=img)),
                Contents=pdf.make_stream(c),
            )
        )
    )
    pg = pdf.pages[0].obj
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    fig = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=doc, Pg=pg, K=0))
    para = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg, K=1))
    doc.K = pikepdf.Array([fig, para])
    root.K = doc
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=[0, pikepdf.Array([fig, para])]))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path, deterministic_id=True)
    with pikepdf.open(path) as p:  # the object number as saved
        f = p.Root.StructTreeRoot.K.K[0]
        return f'{f.objgen[0]} {f.objgen[1]}'


def run_apply(tmp_path, monkeypatch, alt, why='', kept=True, sha_ok=True):
    d = tmp_path / '_intake'
    d.mkdir(exist_ok=True)
    src = str(d / 'intake.pdf')
    ref = scan_pdf(src, LINE)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest() if sha_ok else '0' * 64
    (d / 'intake.json').write_text(
        json.dumps(
            {
                'result': {'pdf': 'intake.pdf', 'sha256': sha},
                'page_scans': {'kept_as_figure': {'1': 0.05} if kept else {}},
            }
        )
    )
    wo_d = {'schema': 'workorder/0.2', 'alt': [{'obj': ref, 'alt': alt, 'why': why}]}
    if why.startswith(('added by ', 'added in review')):
        wo_d['reviewed_by'] = 'Kim'
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps(wo_d))
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', src, str(wo), str(tmp_path / 'out.pdf')])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    log = json.load(open(str(tmp_path / 'out.pdf') + '.log.json'))
    with pikepdf.open(str(tmp_path / 'out.pdf')) as p:
        a = next((str(n.get('/Alt')) for n in [p.get_object(tuple(int(x) for x in ref.split()))] if '/Alt' in n), None)
    return log, a


def test_from_intake_reads_the_record_only_for_its_own_result(tmp_path):
    d = tmp_path / '_intake'
    d.mkdir()
    src = str(d / 'intake.pdf')
    scan_pdf(src, LINE)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    (d / 'intake.json').write_text(
        json.dumps(
            {
                'result': {'sha256': sha},
                'page_scans': {'kept_as_figure': {'3': 0.02}},
                'ocr': {'scan_images_kept_as_figure': {'7': 0.3}},
            }
        )
    )
    assert K.from_intake(src) == {3: {'ink_outside_text': 0.02}, 7: {'ink_outside_text': 0.3}}
    (d / 'intake.json').write_text(
        json.dumps(
            {
                'result': {'sha256': sha},
                'page_scans': {'kept_as_figure': {'3': 0.004}},
                'ocr_layer_test': {'cjk_kept': {'pages': [3]}},
            }
        )
    )
    assert K.from_intake(src) == {3: {'ink_outside_text': 0.004, 'reason': 'kept by a person'}}  # decision 5
    (d / 'intake.json').write_text(
        json.dumps({'result': {'sha256': '0' * 64}, 'page_scans': {'kept_as_figure': {'3': 0.02}}})
    )
    assert K.from_intake(src) == {}  # another file: nothing
    other = tmp_path / 'book.pdf'
    other.write_bytes(open(src, 'rb').read())
    assert K.from_intake(str(other)) == {}  # not intake's result


def test_apply_refuses_copied_alt_on_a_kept_scan(tmp_path, monkeypatch):
    log, alt = run_apply(tmp_path, monkeypatch, 'A page of text: ' + LINE)
    assert (
        alt is None
        and log['alt_refused_copied_text'][0]['page'] == 1
        and 'repeats' in log['alt_refused_copied_text'][0]['why']
    )
    assert any(r['op'].startswith('alt ') and 'left without alt text' in r['why'] for r in log['rejected'])


def test_apply_writes_a_description_on_a_kept_scan(tmp_path, monkeypatch):
    log, alt = run_apply(tmp_path, monkeypatch, 'A photograph of a village square with long tables of food.')
    assert alt == 'A photograph of a village square with long tables of food.' and not log.get(
        'alt_refused_copied_text'
    )
    assert not log.get('alt_quotes_page_text')


def test_apply_writes_a_quoted_caption_and_lists_it(tmp_path, monkeypatch):
    """102c: a description that quotes a short phrase of the page is written and logged for a person to check."""
    a = 'Photograph of families at long tables under paper lanterns, the caption reading: held each autumn in the village square.'
    log, alt = run_apply(tmp_path, monkeypatch, a)
    assert alt == a and not log.get('alt_refused_copied_text')
    assert [(x['page'], x['alt']) for x in log['alt_quotes_page_text']] == [(1, a)] and log['alt_quotes_page_text'][0][
        'why'
    ].startswith('it quotes 32')


def test_apply_writes_a_longer_quote_and_lists_it(tmp_path, monkeypatch):
    """#227 (Patrick, 2026-12-24): one run of 50 to 79 characters in a text less than half copied is written and listed."""
    a = DESC + ' The caption: ' + LINE[:70]
    log, alt = run_apply(tmp_path, monkeypatch, a)
    n = len(re.sub(r'\s', '', LINE[:70]))
    assert 50 <= n < 80
    assert (
        alt == a
        and not log.get('alt_refused_copied_text')
        and log['alt_quotes_page_text'][0]['why'].startswith(f'it quotes {n} ')
    )


def test_apply_refuses_a_sentence_copied_into_a_description(tmp_path, monkeypatch):
    a = DESC + ' Families sit at long tables under paper lanterns, and children play between them. ' + LINE
    log, alt = run_apply(tmp_path, monkeypatch, a)
    assert (
        alt is None
        and log['alt_refused_copied_text'][0]['why'].startswith('it repeats')
        and not log.get('alt_quotes_page_text')
    )


@pytest.mark.parametrize('kw', [{'kept': False}, {'sha_ok': False}, {'why': 'added by Kim in review'}])
def test_the_guard_applies_only_to_kept_scans_and_never_to_a_persons_addition(tmp_path, monkeypatch, kw):
    log, alt = run_apply(tmp_path, monkeypatch, 'A page of text: ' + LINE, **kw)
    assert alt == 'A page of text: ' + LINE and not log.get('alt_refused_copied_text')


def test_the_marker_reaches_both_requests():
    """The audit's kept_by_picture_test stays on the figure entry in the figure request's data, and both image labels name it."""
    from lib import figpasses as FP

    f = {
        'obj': '12 0',
        'page': 5,
        'label': '5',
        'area_pct': 98.0,
        'image': 'figures/p005_12.png',
        'kept_by_picture_test': {'ink_outside_text': 0.04},
    }
    digest = {'figures': [f], 'source': {'pages': 9}, 'text_quality': {}, 'page_map': []}
    data = FP.context(digest, None, [f], {}, [])
    assert data['figures'][0]['kept_by_picture_test'] == {'ink_outside_text': 0.04}
    assert 'kept as a picture' in FP.label(f) and 'kept as a picture' not in FP.label(
        {**f, 'kept_by_picture_test': None}
    )
    import ast

    tree = ast.parse(open(os.path.join(PIPE, 'decide.py'), encoding='utf-8').read())
    texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    # the first request's label: the same words
    assert sum(t.count(' A page scan kept as a picture (kept_by_picture_test)') for t in texts) == 1


def test_the_audit_marks_a_kept_page_scan(tmp_path):
    import subprocess

    d = tmp_path / '_intake'
    d.mkdir()
    src = str(d / 'intake.pdf')
    scan_pdf(src, LINE)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    for kept, want in (({'1': 0.05}, {'ink_outside_text': 0.05}), ({}, None)):
        (d / 'intake.json').write_text(json.dumps({'result': {'sha256': sha}, 'page_scans': {'kept_as_figure': kept}}))
        out = tmp_path / ('a' + str(bool(kept)))
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(out)],
            env={**os.environ, 'VERAPDF': 'off'},
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr[-800:]
        dg = json.load(open(out / 'digest.json'))
        assert [f.get('kept_by_picture_test') for f in dg['figures']] == [want]
        assert ('kept_page_scans_format' in dg) == bool(kept)  # no new key in a digest without kept scans


def two_figure_pdf(path, text):
    """A kept page with the whole-page scan (Figure, MCID 0) and a second, smaller figure (a photo over 30% of the page,
    MCID 2) whose caption is in the OCR text (MCID 1). Review 08 H1: only the page scan is guarded."""
    pdf = pikepdf.new()
    img = pikepdf.Stream(
        pdf,
        b'\x80' * 16,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=4,
        Height=4,
        ColorSpace=pikepdf.Name.DeviceGray,
        BitsPerComponent=8,
    )
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    c = (
        b'/Figure <</MCID 0>> BDC q 612 0 0 792 0 0 cm /Im0 Do Q EMC\n/P <</MCID 1>> BDC BT 3 Tr /F1 10 Tf 72 300 Td ('
        + text.encode('latin-1')
        + b') Tj ET EMC\n/Figure <</MCID 2>> BDC q 400 0 0 300 100 400 cm /Im0 Do Q EMC\n'
    )
    pdf.pages.append(
        pikepdf.Page(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=[0, 0, 612, 792],
                StructParents=0,
                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=img)),
                Contents=pdf.make_stream(c),
            )
        )
    )
    pg = pdf.pages[0].obj
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    els = [
        pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name(n), P=doc, Pg=pg, K=k))
        for n, k in (('/Figure', 0), ('/P', 1), ('/Figure', 2))
    ]
    doc.K = pikepdf.Array(els)
    root.K = doc
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=[0, pikepdf.Array(els)]))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path, deterministic_id=True)
    with pikepdf.open(path) as p:
        return [f'{e.objgen[0]} {e.objgen[1]}' for e in (p.Root.StructTreeRoot.K.K[0], p.Root.StructTreeRoot.K.K[2])]


def run_two(tmp_path, monkeypatch, items, reviewed_by=None):
    d = tmp_path / '_intake'
    d.mkdir(exist_ok=True)
    src = str(d / 'intake.pdf')
    refs = two_figure_pdf(src, LINE)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    (d / 'intake.json').write_text(
        json.dumps({'result': {'sha256': sha}, 'page_scans': {'kept_as_figure': {'1': 0.05}}})
    )
    wo_d = {'schema': 'workorder/0.2', 'alt': [{'obj': refs[i], **it} for i, it in items]}
    if reviewed_by or any(it.get('changed_by') for _, it in items) and os.environ.get('APPLY_DRAFT') != '1':
        wo_d['reviewed_by'] = reviewed_by or 'Kim'
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps(wo_d))
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', src, str(wo), str(tmp_path / 'out.pdf')])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    log = json.load(open(str(tmp_path / 'out.pdf') + '.log.json'))
    with pikepdf.open(str(tmp_path / 'out.pdf')) as p:
        figs = (
            [p.Root.StructTreeRoot.K.K[i] for i in (0, 2)]
            if os.environ.get('APPLY_DRAFT') == '1'
            else [p.get_object(tuple(int(x) for x in r.split())) for r in refs]
        )
        alts = [str(f.get('/Alt')) if '/Alt' in f else None for f in figs]  # (a draft's mark renumbers its objects)
    return log, alts


def test_only_the_page_scan_is_guarded_not_another_figure_on_the_page(tmp_path, monkeypatch):
    """Review 08 H1: the photo's alt quotes 25+ characters of its caption (in the OCR text) and is written; the page scan's
    copied alt is still refused."""
    photo = 'Photo: the harvest festival was held each autumn in the village square.'
    log, alts = run_two(tmp_path, monkeypatch, [(0, {'alt': 'Page of text: ' + LINE}), (1, {'alt': photo})])
    assert alts == [None, photo]
    assert [r['page'] for r in log['alt_refused_copied_text']] == [1] and len(log['alt_refused_copied_text']) == 1


def test_a_persons_change_is_not_checked(tmp_path, monkeypatch):
    """Review 08, decision 2: an AI alt a person changed on the review page carries changed_by and is written as given;
    the same alt without it is still checked."""
    log, alts = run_two(tmp_path, monkeypatch, [(0, {'alt': 'Page of text: ' + LINE, 'changed_by': 'person'})])
    assert alts[0] == 'Page of text: ' + LINE and not log.get('alt_refused_copied_text')


def small_image_wide_text_pdf(path, text):
    """Review 11 L1: a kept page whose Figure (MCID 0) holds a small image and visible page-wide text (a tagger wrapping
    text into a Figure), with the page's invisible OCR text in a P (MCID 1). Its images cover about 2% of the page."""
    pdf = pikepdf.new()
    img = pikepdf.Stream(
        pdf,
        b'\x80' * 16,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=4,
        Height=4,
        ColorSpace=pikepdf.Name.DeviceGray,
        BitsPerComponent=8,
    )
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    wide = b'M' * 23  # about 575 pt at 30 pt: the text spans the page, top to bottom
    c = (
        b'/Figure <</MCID 0>> BDC q 100 0 0 100 256 346 cm /Im0 Do Q BT /F1 30 Tf 20 755 Td (' + wide + b') Tj ET '
        b'BT /F1 30 Tf 20 12 Td ('
        + wide
        + b') Tj ET EMC\n/P <</MCID 1>> BDC BT 3 Tr /F1 10 Tf 72 300 Td ('
        + text.encode('latin-1')
        + b') Tj ET EMC\n'
    )
    pdf.pages.append(
        pikepdf.Page(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=[0, 0, 612, 792],
                StructParents=0,
                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=img)),
                Contents=pdf.make_stream(c),
            )
        )
    )
    pg = pdf.pages[0].obj
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    fig = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=doc, Pg=pg, K=0))
    para = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg, K=1))
    doc.K = pikepdf.Array([fig, para])
    root.K = doc
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=[0, pikepdf.Array([fig, para])]))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path, deterministic_id=True)
    with pikepdf.open(path) as p:
        f = p.Root.StructTreeRoot.K.K[0]
        return f'{f.objgen[0]} {f.objgen[1]}'


def test_a_figure_of_a_small_image_and_page_wide_text_is_not_the_page_scan(tmp_path, monkeypatch):
    """Review 11 L1: apply.py measures the Figure's images only, as the audit does, so this Figure (page-wide text, a small
    image) is not checked: its copied alt is written, as the audit would not mark it either."""
    d = tmp_path / '_intake'
    d.mkdir()
    src = str(d / 'intake.pdf')
    ref = small_image_wide_text_pdf(src, LINE)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    (d / 'intake.json').write_text(
        json.dumps({'result': {'sha256': sha}, 'page_scans': {'kept_as_figure': {'1': 0.05}}})
    )
    alt = 'A page of text: ' + LINE
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'schema': 'workorder/0.2', 'alt': [{'obj': ref, 'alt': alt}]}))
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', src, str(wo), str(tmp_path / 'out.pdf')])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    log = json.load(open(str(tmp_path / 'out.pdf') + '.log.json'))
    with pikepdf.open(str(tmp_path / 'out.pdf')) as p:
        assert str(p.get_object(tuple(int(x) for x in ref.split())).get('/Alt')) == alt
    assert not log.get('alt_refused_copied_text')


def test_covers_page_rounds_as_the_audit_does():
    """Review 11 L1: 79.96% of the visible page rounds to 80.0, so the audit marks the Figure and apply.py checks it;
    79.94% rounds to 79.9: neither does. The box is clipped to the visible area first."""
    vis = (0, 0, 100, 100)
    assert K.covers_page((0, 0, 100, 79.96), vis) and not K.covers_page((0, 0, 100, 79.94), vis)
    assert K.covers_page((-50, -50, 150, 150), vis) and not K.covers_page(
        (50, 0, 150, 100), vis
    )  # half of it off the page


def test_a_listed_alt_shows_all_it_copies():
    """Review 108r L4: an alt that quotes the page more than once says how much it copies in all, so the largest stand out.
    Two quotes side by side in the alt are two runs but one stretch of copied text."""
    a, b = 'Fishing boats drawn up on the beach', 'the market stayed open long after dark'
    why = K.alt_verdict(f'{DESC} The caption: {a}. Below it, {b}.', PAGE)[1]
    assert why.startswith('it quotes 32 characters') and why.endswith(
        '; 61 characters copied in all, in 2 places'
    )  # 29 + 32
    why = K.alt_verdict(f'{DESC} {a} {b}', PAGE)[1]
    assert why.startswith('it quotes 32 characters') and why.endswith(
        '; 62 characters copied in all'
    )  # side by side: one stretch, still two runs
    # (62: the period that ends DESC also stands before "Fishing" on the page, so it is copied too)
    assert K.alt_verdict(f'{DESC} The caption: {a}.', PAGE)[1].endswith('")')  # one quote: nothing added


def report_md(tmp_path, log):
    """report.py on a minimal finished run with this apply log (no PDF content)."""
    import subprocess

    ad = tmp_path / 'a'
    ad.mkdir(parents=True)
    rd = tmp_path / 'r'
    rd.mkdir()
    (ad / 'digest.json').write_text(
        json.dumps(
            {
                'source': {'file': 'b.pdf', 'sha256': '0' * 64, 'pages': 2},
                'document': {'title': 'T', 'lang': 'en'},
                'figures': [],
                'headings': [],
                'styles': [],
                'page_map': ['1|1|hi'],
                'tables': [],
                'lists': [],
            }
        ),
        encoding='utf-8',
    )
    (rd / 'workorder.json').write_text(
        json.dumps({'schema': 'workorder/0.2', 'document': {'title': 'T', 'lang': 'en'}}), encoding='utf-8'
    )
    (rd / 'run.json').write_text(json.dumps({'model': 'test', 'prompt': 'workorder_v17.md'}), encoding='utf-8')
    (rd / 'validation.json').write_text(
        json.dumps(
            {'dropped': [{'where': 'ocr_words', 'item': {'id': '98', 'reads': 'kalo'}, 'why': 'too different'}]}
        ),
        encoding='utf-8',
    )
    (rd / 'b.pdf.log.json').write_text(
        json.dumps({'applied': [], 'failed': [], 'deferred': [], 'ok': {}, **log}), encoding='utf-8'
    )
    (rd / 'b.pdf.verify.json').write_text(
        json.dumps(
            {
                'pixel_pages_differing': [],
                'text_pages_changed': [],
                'untagged_chars': 0,
                'untagged_objects': {'total': 0},
                'tree': {
                    'root_children': {'Document': 1},
                    'parenttree_missing': 0,
                    'parenttree_mismatched': 0,
                    'content_mcids_not_in_tree': 0,
                    'annotations_unresolved': 0,
                    'annotations_without_Contents': 0,
                    'stale_OBJRs': 0,
                    'nested_Link_in_Link': 0,
                },
                'headings': {'counts': {'H1': 1}, 'skipped_levels': []},
                'figures': {'count': 2, 'generic_or_empty': 0},
                'notes': {'count': 0, 'without_ID': 0, 'duplicate_ID': 0, 'not_in_IDTree': 0},
                'bookmarks': {'pages': 2, 'items': 0},
                'fonts': {'only_notdef': [], 'unreadable': [], 'not_embedded': [], 'no_ToUnicode': []},
                'document': {'title': 'T', 'lang': 'en'},
                'tabs_missing': {'count': 0, 'pages_with_annotations': 0},
                'no_unicode_chars': {'count': 0, 'pages': []},
                'private_use_chars': {'count': 0, 'pages': [], 'ranges': []},
                'structure': {
                    'empty_tables': [],
                    'empty_tags': 0,
                    'paragraphs_holding_only_figures': [],
                    'captions_not_grouped': [],
                    'links_url_only': [],
                },
            }
        ),
        encoding='utf-8',
    )
    (rd / 'b.pdf').write_bytes(b'%PDF-1.7\n')
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'report.py'), str(rd), str(ad), '--keep'],
        check=True,
        capture_output=True,
        text=True,
    )
    return (rd / 'review.md').read_text(encoding='utf-8')


def test_review_md_lists_quoted_alts_and_rejections_as_text(tmp_path):
    """102c and review 108r L1, L2, L5: the CHECK row counts alt texts and names its section as review.md shows it; a short
    list of decisions not applied reads as text, not JSON."""
    q = [
        {
            'obj': f'{n} 0',
            'page': 1,
            'why': 'it quotes 25 characters of the page\'s OCR text ("x")',
            'alt': 'A photograph.',
        }
        for n in (12, 13)
    ]
    md = report_md(
        tmp_path, {'alt_quotes_page_text': q, 'rejected': [{'op': '/S 308 0', 'why': 'not in the structure tree'}]}
    )
    assert (
        '| Figures: no AI alt text on a page scan quotes the printed page | **CHECK** | 2 alt texts quote words the page prints '
        '(listed under "AI Alt Text That Quotes the Page\'s Printed Text") |'
    ) in md
    assert re.search(r'^### \d+\. AI Alt Text That Quotes the Page\'s Printed Text \(2\)$', md, re.M)
    assert (
        "and once in the page's text. A person checks that the alt text describes the picture" in md
    )  # #227: the space between the sentences
    assert '(listed under "Decisions Not Applied")' in md and re.search(
        r'^### \d+\. Decisions Not Applied \(2\)$', md, re.M
    )
    assert (
        '- **Change of tag type**: the tag is no longer in the document.' in md
        and '- **Reading of a misread word: "kalo"**: too different.' in md
    )
    assert '{"op"' not in md and '{"where"' not in md
    assert '"For a Person to Check"' in md and '"For a person to check"' not in md
    md1 = report_md(tmp_path / 'one', {'alt_quotes_page_text': q[:1], 'rejected': []})
    assert '| 1 alt text quotes words the page prints' in md1


# ------------------------------------------------------------------ #227: "Keep this text as my choice"
HALF = 'Drawing of dancers in a village square, captioned: ' + LINE  # more than half copied: refused, and may be kept
QUOTED = 'Photograph of families at long tables under paper lanterns, the caption reading: held each autumn in the village square.'


def test_what_a_person_may_keep():
    """Up to 80% copied, with no Chinese, Japanese or Korean characters the page lacks. The spans are the copied words."""
    q = K.quote(HALF, PAGE)
    assert (q['kind'], q['by'], q['keep']) == ('refused', 'share', True) and 0.5 <= q['share'] <= K.ALT_KEEP_SHARE
    assert LINE in ''.join(HALF[a:b] for a, b in q['spans'])
    nearly = K.quote('A page: ' + LINE, PAGE)
    assert nearly['kind'] == 'refused' and nearly['share'] > K.ALT_KEEP_SHARE and nearly['keep'] == 'share'
    assert K.quote(HALF + ' 秋祭村広場祭典', PAGE)['keep'] == 'characters'
    q = K.quote(QUOTED, PAGE)
    assert (q['kind'], q['keep']) == ('check', False) and K.quote(DESC, PAGE) is None


def test_a_mark_never_ends_inside_a_word():
    """A copied stretch can stop in the middle of a word: the word is marked whole when more than half of it is copied, else not at all."""
    marks = lambda alt, page: [alt[a:b] for a, b in K.copied_spans(alt, page)]
    page = 'Means of the river villages, by School. Significant difference between groups. The second scale of Extra-\nversion'
    assert marks('Table of the river villages, by season', page) == ['of the river villages, by']
    assert marks('Two maps, of the river villages, before noon', page) == ['of the river villages,']
    assert marks('Brackets: significant differences there', page) == ['significant differences']
    assert marks('A plot on the second scale of Extraversion here', page) == ['the second scale of']
    assert marks('X 秋祭村広場祭典秋祭村広場祭典秋祭村広場祭典終', '秋祭村広場祭典' * 3) == ['秋祭村広場祭典' * 3]


def test_a_persons_decision_counts_only_for_the_text_it_was_made_for():
    e = {'alt': HALF, 'quote_decision': K.decided('kept', 'Kim', HALF)}
    assert K.decision(e, PAGE) == ('kept', 'Kim', None)
    lost = {'alt': HALF, 'quote_decision': K.decided('kept', '', HALF, '002')}
    assert K.decision(lost, PAGE) == ('kept', '', '002')  # its session can't be read
    assert K.decision({'alt': HALF, 'quote_decision': K.decided('kept', '', HALF)}, PAGE) is None  # nobody decided
    assert K.decision({**e, 'alt': HALF + ' More.'}, PAGE) is None and K.decision({'alt': HALF}, PAGE) is None
    near = 'A page: ' + LINE
    for how, t in (
        ('approved', HALF),
        ('kept', near),
        ('kept', HALF + ' 秋祭村広場祭典'),
    ):  # an approval never keeps a refused text
        assert K.decision({'alt': t, 'quote_decision': K.decided(how, 'Kim', t)}, PAGE) is None, (how, t)


@pytest.mark.parametrize('how, text', [('kept', HALF), ('approved', QUOTED)])
def test_apply_writes_what_a_person_kept_or_approved_and_says_who(tmp_path, monkeypatch, how, text):
    it = {'alt': text, 'quote_decision': K.decided(how, 'Kim', text)}
    log, alts = run_two(tmp_path, monkeypatch, [(0, it)], reviewed_by='Kim on 2026-12-24')
    assert alts[0] == text and not log.get('alt_refused_copied_text')
    (x,) = log['alt_quotes_page_text']
    assert (x['decision'], x['by'], x['page']) == (how, 'Kim', 1) and re.fullmatch(
        r'\d+% of it repeats words printed on the page', x['repeats']
    )


def test_apply_notes_a_persons_text_that_still_copies_the_page(tmp_path, monkeypatch):
    """One letter taken out of a refused text: written, whatever its share (Patrick, 2026-12-24), and noted with whose words they are.
    A person's own text that copies little gets no note."""
    for i, (ai, how) in enumerate(((HALF, 'changed'), ('A page: ' + LINE, 'changed'), (DESC, 'written'))):
        v = (ai if how == 'changed' else 'A page: ' + LINE).replace('gathered', 'gatherd')
        assert K.whose(ai, v) == how
        (tmp_path / str(i)).mkdir()
        log, alts = run_two(
            tmp_path / str(i),
            monkeypatch,
            [(0, {'alt': v, 'changed_by': 'person', 'quote_decision': K.decided(how, 'Kim', v)})],
        )
        (x,) = log['alt_quotes_page_text']
        assert (
            alts[0] == v
            and (x['decision'], x['by']) == (how, 'Kim')
            and 'repeats' in x
            and not log.get('alt_refused_copied_text')
        )
    (tmp_path / 'own').mkdir()
    v = 'Dancers in a square, near the harvest festival.'
    log, alts = run_two(
        tmp_path / 'own',
        monkeypatch,
        [(0, {'alt': v, 'changed_by': 'person', 'quote_decision': K.decided('written', 'Kim', v)})],
    )
    assert alts[0] == v and not log.get('alt_quotes_page_text')


def test_quotation_marks_and_accents_of_another_form_are_the_same_words():
    """The page's text may hold typewriter quotation marks, or a letter and its accent as two characters, where the AI writes other forms."""
    page = 'He said "the old temple\'s bell" was heard in Kyōto that night, by all.'
    alt = 'Bell, captioned: He said “the old temple’s bell” was heard in Kyōto that night'
    q = K.quote(alt, page)
    s = ''.join(alt[a:b] for a, b in q['spans'])
    assert s.startswith('He said “the') and s.endswith('Kyōto that night')


def test_apply_takes_no_such_mark_from_an_order_nobody_reviewed(tmp_path, monkeypatch):
    it = {'alt': HALF, 'quote_decision': K.decided('kept', 'Kim', HALF)}
    log, alts = run_two(tmp_path, monkeypatch, [(0, it)])
    assert alts[0] is None and len(log['alt_refused_copied_text']) == 1
    log, alts = run_two(tmp_path, monkeypatch, [(0, {**it, 'alt': HALF + ' More.'})], reviewed_by='Kim on 2026-12-24')
    assert alts[0] is None and len(log['alt_refused_copied_text']) == 1  # the mark was made for other words


@pytest.mark.parametrize(
    'it',
    [
        {'alt': 'Page of text: ' + LINE, 'changed_by': 'person'},
        {'alt': HALF, 'quote_decision': K.decided('kept', 'Kim', HALF)},
    ],
)
def test_a_draft_holds_the_reviewers_own_and_kept_texts(tmp_path, monkeypatch, it):
    """A draft is built before anyone has signed: it follows the reviewer's choices so far, as "Finish review" will (#227)."""
    monkeypatch.setenv('APPLY_DRAFT', '1')
    log, alts = run_two(tmp_path, monkeypatch, [(0, it)])
    assert alts[0] == it['alt'] and not log.get('alt_refused_copied_text')


def test_the_report_names_who_kept_a_text_and_leaves_nothing_to_check(tmp_path):
    q = {
        'page': 1,
        'why': 'it quotes 25 characters of the page\'s OCR text ("x")',
        'repeats': '69% of it repeats words printed on the page',
        'by': 'Kim',
    }
    kept, seen, left = (
        {**q, 'obj': '12 0', 'alt': 'A drawing.', 'decision': 'kept'},
        {**q, 'obj': '13 0', 'alt': 'A photograph.', 'decision': 'approved'},
        {**q, 'obj': '14 0', 'alt': 'A map.'},
    )
    md = report_md(tmp_path / 'a', {'alt_quotes_page_text': [kept, seen], 'rejected': []})
    end = "\n## Alt Text That Repeats the Page's Printed Text, Decided by a Person (2)\n"  # nothing to check: at the end, without a number
    assert (
        end in md
        and md.index(end) > md.index('\n## What Was Changed')
        and 'AI Alt Text That Quotes the Page' not in md
        and '"Kept" means' in md
    )
    assert (
        '- PDF 1, Figure 12 0: the AI\'s text, kept by Kim; 69% of it repeats words printed on the page; the alt text is "A drawing."'
        in md
    )
    assert (
        '- PDF 1, Figure 13 0: approved by Kim; 69% of it repeats words printed on the page; the alt text is "A photograph."'
        in md
    )
    assert 'no AI alt text on a page scan quotes the printed page' not in md and '- **Check**, PDF 1, Figure' not in md
    md = report_md(tmp_path / 'b', {'alt_quotes_page_text': [kept, seen, left], 'rejected': []})
    assert (
        '| 1 alt text quotes words the page prints' in md
        and md.count('- **Check**, PDF 1, Figure') == 1
        and 'kept by Kim' in md
    )
    assert (
        re.search(
            r'^### \d+\. AI Alt Text That Quotes the Page\'s Printed Text \(1 to check, 2 decided by a person\)$',
            md,
            re.M,
        )
        and end not in md
    )
    md = report_md(tmp_path / 'c', {'alt_quotes_page_text': [seen], 'rejected': []})
    assert 'A person decided on this one' in md and '"Kept" means' not in md
    old = {**seen, 'share': '30%'}
    del old['repeats']  # a run applied before this wording
    assert 'approved by Kim; 30% of it repeats words' in report_md(
        tmp_path / 'd', {'alt_quotes_page_text': [old], 'rejected': []}
    )


@pytest.mark.parametrize(
    'x, says',
    [
        ({'decision': 'kept', 'by': 'Kim', 'session': '002'}, "the AI's text, kept by Kim in Session 2"),
        ({'decision': 'kept', 'by': '', 'session': '002'}, "the AI's text, kept in an earlier review"),
        ({'decision': 'changed', 'by': 'Kim'}, "the AI's text, changed by Kim"),
        ({'decision': 'written', 'by': 'Kim'}, 'written by Kim'),
        ({'decision': 'person', 'by': ''}, 'written or changed by a person'),
    ],
)
def test_the_report_says_whose_words_a_copying_text_holds(tmp_path, x, says):
    q = {
        'obj': '12 0',
        'page': 1,
        'why': 'w',
        'alt': 'A drawing.',
        'repeats': '92% of it repeats words printed on the page',
        **x,
    }
    assert f'Figure 12 0: {says}; 92% of it repeats words printed on the page' in report_md(
        tmp_path, {'alt_quotes_page_text': [q], 'rejected': []}
    )


def test_the_report_lists_the_most_copied_text_first(tmp_path):
    q = [
        {'obj': f'{n} 0', 'page': p, 'why': 'it quotes 25 characters', 'alt': 'A map.', 'copied': c}
        for n, p, c in ((12, 1, 30), (13, 2, 70), (14, 2, 20))
    ]
    md = report_md(tmp_path, {'alt_quotes_page_text': q, 'rejected': []})
    assert (
        re.findall(r'\*\*Check\*\*, PDF \d, Figure (\d+)', md) == ['13', '12', '14']
        and 'The alt text with the most copied words comes first.' in md
    )
