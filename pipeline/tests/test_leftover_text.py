"""#223 (Report page: make the page cleaner and easier to read), Part A step 3: apply.py's leftover-text step tags text the
original leaves outside the tags, on a page where nothing else is tagged (review 02 H1, H3, H4, M2, L3, L4). Made-up
books, no book content; the tag-tree check mode is on (conftest), so a stale kept index stops the test."""
import os, sys, json, subprocess
import pikepdf
import pytest
PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)

HELV = dict(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica, Encoding=pikepdf.Name.WinAnsiEncoding)


def tagged(n):
    return f'/P <</MCID 0>> BDC BT /F1 11 Tf 72 700 Td (Tagged page {n}.) Tj ET EMC'


def body(lines, y=700):
    """Untagged lines of text, 14 pt apart from y down; a line ending in '|' is drawn full width (it runs to the margin)."""
    out = []
    for i, t in enumerate(lines):
        full = t.endswith('|'); t = t.rstrip('|')
        out.append(f'BT /F1 11 Tf {"0 Tw " if not full else ""}72 {y - 14 * i} Td ({t}) Tj ET')
    return '\n'.join(out)


WIDE = 'x' * 80 + '|'                       # about 440 pt of text: the column's right edge
SHORT = 'A short last line.'


def book(path, pages, tree, artifacts=None, props=None):
    """pages: content strings. tree: [(page, MCID)] in Document order, one P each. artifacts: {page: content drawn as a
    /Artifact BMC} (a publisher's running head). props: the pages' /Properties."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(pikepdf.Dictionary(**HELV))
    im = pdf.make_stream(b'\x80'); im.Type, im.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    im.Width, im.Height, im.BitsPerComponent, im.ColorSpace = 1, 1, 8, pikepdf.Name.DeviceGray
    for i, c in enumerate(pages, 1):
        pg = pdf.add_blank_page(page_size=(612, 792))
        res = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=im))
        if props: res.Properties = pikepdf.Dictionary(props)
        pg.obj.Resources = res
        art = (artifacts or {}).get(i)
        pg.obj.Contents = pdf.make_stream(((f'/Artifact BMC {art} EMC\n' if art else '') + c).encode('latin-1'))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=pikepdf.Array()))
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=pikepdf.Array([doc])))
    doc.P = st
    arrays = {}
    for p, m in tree:
        po = pdf.pages[p - 1].obj
        e = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=po, K=pikepdf.Array([m])))
        doc.K.append(e)
        a = arrays.setdefault(p, [])
        while len(a) <= m: a.append(None)
        a[m] = e
    nums = []
    for p in sorted(arrays):
        pdf.pages[p - 1].obj.StructParents = p
        nums += [p, pdf.make_indirect(pikepdf.Array(arrays[p]))]
    st.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array(nums))); st.ParentTreeNextKey = 100
    pdf.Root.StructTreeRoot = st; pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.save(path)
    return path


def run(script, *args):
    r = subprocess.run([sys.executable, os.path.join(PIPE, script), *map(str, args)], env=dict(os.environ, VERAPDF='off'),
                       capture_output=True, text=True, cwd=PIPE)
    assert r.returncode == 0, r.stderr[-3000:]


def apply(tmp_path, src, wo=None, role='original'):
    w = tmp_path / 'wo.json'; w.write_text(json.dumps(wo or {}))
    out = tmp_path / 'out.pdf'
    run('apply.py', src, w, out, *([f'--role={role}'] if role else []))
    run('verify.py', src, out, *([f'--role={role}'] if role else []))
    return json.load(open(str(out) + '.log.json')), json.load(open(str(out) + '.verify.json')), str(out)


def doc_order(out):
    """The Document's kids, each as (page, its text)."""
    with pikepdf.open(out) as pdf:
        pidx = {p.obj.objgen: i + 1 for i, p in enumerate(pdf.pages)}
        return [pidx[e.Pg.objgen] for e in pdf.Root.StructTreeRoot.K[0].K if isinstance(e, pikepdf.Dictionary) and '/Pg' in e]


def three(page2):
    return [tagged(1), page2, tagged(3)]


def test_a_page_between_two_tagged_pages_is_tagged_in_its_place(tmp_path):
    src = book(str(tmp_path / 's.pdf'), three(body([WIDE, SHORT, 'A new paragraph.'])), [(1, 0), (3, 0)])
    log, v, out = apply(tmp_path, src)
    lt = log['leftover_text']
    assert [(r['page'], r['paragraphs']) for r in lt['tagged']] == [(2, 2)] and lt['left'] == []
    assert doc_order(out) == [1, 2, 2, 3]
    assert v['untagged_chars'] == 0 and v['untagged_added']['chars'] == 0
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [] and v['tree']['parenttree_missing'] == 0


@pytest.mark.parametrize('role', [None, 'intake', 'handedit'])
def test_only_the_original_is_tagged(tmp_path, role):
    """H3: intake's leftovers are the pipeline's own, a hand edit's are the person's; no role: never read as the original."""
    src = book(str(tmp_path / 's.pdf'), three(body([SHORT])), [(1, 0), (3, 0)])
    log, v, _ = apply(tmp_path, src, role=role)
    assert log['leftover_text']['tagged'] == [] and log['leftover_text']['off'] and v['untagged_chars'] == len(SHORT)


def test_two_boundaries_leave_the_page_for_a_person(tmp_path):
    """H1: the tags go from page 1 to page 3 twice; where page 2 belongs is not clear, so nothing is tagged."""
    src = book(str(tmp_path / 's.pdf'), [tagged(1) + '\n' + tagged(1).replace('MCID 0', 'MCID 1').replace('700', '600'),
                                         body([SHORT]), tagged(3) + '\n' + tagged(3).replace('MCID 0', 'MCID 1').replace('700', '600')],
               [(1, 0), (3, 0), (1, 1), (3, 1)])
    log, v, _ = apply(tmp_path, src)
    left = log['leftover_text']['left']
    assert [x['page'] for x in left] == [2] and 'not clear' in left[0]['why'] and 'in 2 places' in left[0]['why']


def test_a_tree_out_of_page_order_anchors_at_the_one_boundary(tmp_path):
    """H1 (teika's front matter): the tree reads 1, 3, 5, 1, 4. Page 1 is followed by page 3 once, at the start; page 2 goes
    there, not after the last run on page 1 (which is followed by page 4)."""
    two = tagged(1) + '\n' + tagged(1).replace('MCID 0', 'MCID 1').replace('700', '600').replace('Tagged page 1.', 'x' * 80)
    pages = [two, body([SHORT]), tagged(3), tagged(4), tagged(5)]
    src = book(str(tmp_path / 's.pdf'), pages, [(1, 0), (3, 0), (5, 0), (1, 1), (4, 0)])
    log, v, out = apply(tmp_path, src)
    assert doc_order(out) == [1, 2, 3, 5, 1, 4] and v['untagged_chars'] == 0


def test_a_running_head_matching_the_neighbours_is_decoration_and_another_band_line_stays_its_own_paragraph(tmp_path):
    """H4: '2 Running Head' matches page 4's decoration without the folios; 'Other Head' matches nothing and stays a
    paragraph of its own, which a later text rule can still hide; the first line of text, inside the 70 pt band but close
    to the text below it, stays text."""
    head = 'BT /F1 9 Tf 72 760 Td (2) Tj ET BT /F1 9 Tf 300 760 Td (Running Head) Tj ET'
    other = 'BT /F1 9 Tf 72 745 Td (Other Head) Tj ET'
    p2 = head + '\n' + body(['First line of text', SHORT], y=726)
    pages = [tagged(1), p2, tagged(3), tagged(4)]
    src = book(str(tmp_path / 's.pdf'), pages, [(1, 0), (3, 0), (4, 0)],
               artifacts={4: 'BT /F1 9 Tf 72 760 Td (4) Tj ET BT /F1 9 Tf 300 760 Td (Running Head) Tj ET'})
    log, v, _ = apply(tmp_path, src)
    r = log['leftover_text']['tagged'][0]
    assert r['decoration'] == ['2 Running Head'] and r['band_paragraphs'] == []
    assert v['untagged_chars'] == 0
    # another head, with no neighbour to match: a paragraph of its own, then hidden by the work order's band rule
    src2 = book(str(tmp_path / 's2.pdf'), [tagged(1), other + '\n' + body([SHORT], y=700), tagged(3)], [(1, 0), (3, 0)])
    wo = {'artifacts': {'text_rules': [{'regex': 'Other Head', 'band': 'top', 'pages': [2, 2], 'label': 'running head'}]}}
    (tmp_path / 'b').mkdir()
    log2, v2, _ = apply(tmp_path / 'b', src2, wo)
    r2 = log2['leftover_text']['tagged'][0]
    assert r2['band_paragraphs'] == ['Other Head'] and r2['decoration'] == []
    assert log2['applied'].get('artifact: "running head"') == 1 and v2['untagged_chars'] == 0


@pytest.mark.parametrize('content,props,why', [
    ('/Span <</ActualText (-)>> BDC BT /F1 11 Tf 72 700 Td (text) Tj ET EMC', None, 'ActualText'),
    ('/OC /oc1 BDC BT /F1 11 Tf 72 700 Td (text) Tj ET EMC', {'/oc1': pikepdf.Dictionary(Type=pikepdf.Name.OCG, Name='x')}, 'optional content'),
    ('BT 3 Tr /F1 11 Tf 72 700 Td (text) Tj ET', None, 'render mode 3'),
    ('BT 7 Tr /F1 11 Tf 72 700 Td (text) Tj ET', None, 'render mode 7'),
])
def test_text_whose_reading_its_marks_change_is_left(tmp_path, content, props, why):
    """M2: tagging it inside those marks would tag a hidden layer, or text whose spoken form the marks already change."""
    src = book(str(tmp_path / 's.pdf'), three(content), [(1, 0), (3, 0)], props=props)
    log, v, _ = apply(tmp_path, src)
    left = log['leftover_text']['left']
    assert log['leftover_text']['tagged'] == [] and [x['page'] for x in left] == [2] and why in left[0]['why']


def test_a_map_is_still_wrapped_as_a_figure_with_the_step_in_place(tmp_path):
    """L4: one page-figure test; the step leaves a drawing to fix_page_figures instead of tagging its labels."""
    m = 'q 300 0 0 300 100 300 cm /Im0 Do Q BT /F1 8 Tf 150 450 Td (River) Tj ET'
    src = book(str(tmp_path / 's.pdf'), three(m), [(1, 0), (3, 0)])
    log, v, _ = apply(tmp_path, src, {'page_figures': [{'page': 2, 'alt': 'A map.'}]})
    assert log['leftover_text']['tagged'] == [] and [w['page'] for w in log['page_figures']['wrapped']] == [2]


def test_a_link_on_a_page_that_draws_no_spaces_is_described_with_spaces(tmp_path):
    """moralfoods' copyright page places its words apart and draws no spaces: the link's description, from the sentence
    around it, takes its spaces from the gaps, never a run of words joined together."""
    words = ['More', 'details', 'can', 'be', 'found', 'at', 'www.example.org', 'today.']
    x, ops = 72, []
    for w in words:
        ops.append(f'BT /F1 11 Tf {x} 700 Td ({w}) Tj ET'); x += len(w) * 6 + 4
    src = str(tmp_path / 's.pdf')
    book(src, three('\n'.join(ops)), [(1, 0), (3, 0)])
    import pdfplumber
    with pdfplumber.open(src) as pl:
        u = [c for c in pl.pages[1].chars if c['x0'] >= x - (len('www.example.org') + len('today.')) * 6 - 8][:len('www.example.org')]
        x0, x1 = u[0]['x0'], u[-1]['x1']
    assert ''.join(c['text'] for c in u) == 'www.example.org'
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        a = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[x0 - 0.5, 695, x1 + 0.5, 712],
                              Contents=pikepdf.String('www.example.org'), A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String('http://www.example.org'))))
        pdf.pages[1].obj.Annots = pikepdf.Array([a]); pdf.save(src)
    log, v, out = apply(tmp_path, src)
    d = [x for x in log['link_descriptions'] if x['page'] == 2]
    assert d and d[0]['description'] == 'More details can be found at today.', d


def test_the_language_step_tags_text_the_step_tagged(tmp_path):
    """The leftover step runs first, so the always-run language rules read its paragraphs as any text: a Hangul word on
    the newly tagged page gets its language tag (Korean, the fixed Hangul rule)."""
    import langpdf
    src = str(tmp_path / 's.pdf')
    book(src, three('BT /F1 11 Tf 72 700 Td (A word in Korean: ) Tj /F2 11 Tf ' + langpdf.show('F2', '한국어') + ' ET'), [(1, 0), (3, 0)])
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        fs = langpdf.fonts(pdf)
        pdf.pages[1].obj.Resources.Font = pikepdf.Dictionary(F1=fs.F1, F2=fs.F2); pdf.save(src)
    log, v, out = apply(tmp_path, src)
    assert [r['page'] for r in log['leftover_text']['tagged']] == [2]
    with pikepdf.open(out) as pdf:
        pg2 = pdf.pages[1].obj.objgen
        langs = set()
        def walk(e, pg):
            if not isinstance(e, pikepdf.Dictionary): return
            pg = e.Pg.objgen if '/Pg' in e else pg
            if pg == pg2 and '/Lang' in e: langs.add(str(e.Lang))
            ks = e.get('/K'); ks = ks if isinstance(ks, pikepdf.Array) else [ks] if ks is not None else []
            for k in ks: walk(k, pg)
        walk(pdf.Root.StructTreeRoot, None)
    assert any(x.startswith('ko') for x in langs), langs
    assert v['untagged_chars'] == 0 and v['language']['not_in_tree'] == 0


HEAD_Y = 722        # a running head 12 pt above the first line of text (pdfplumber: top 61.9, bottom 72.1; text top 84.1):
                    # closer than a line's spacing (14 pt), as in two of the tagged samples (review 04 N2)
def head(text): return f'BT /F1 11 Tf 72 {HEAD_Y} Td ({text}) Tj ET'


def test_a_head_close_to_the_text_is_placed_by_the_text_block_around_it_and_never_joined(tmp_path):
    """N2: the head stands only 12 pt above the text, so the gap test alone read it as text and joined it to the paragraph
    the page before ends with. The tagged pages two away give the text block: the head lies above it, the line below it
    inside, so it is a band line (its own paragraph), and the first line of text continues page 2's paragraph."""
    two_wide = '/P <</MCID 0>> BDC BT /F1 11 Tf 72 700 Td (' + 'x' * 80 + ') Tj 0 -14 Td (' + 'x' * 80 + ') Tj ET EMC'
    p3 = head('Other Head') + '\n' + body(['flush left, the paragraph goes on.', SHORT])
    src = book(str(tmp_path / 's.pdf'), [tagged(1), two_wide, p3, tagged(4), tagged(5)], [(1, 0), (2, 0), (4, 0), (5, 0)])
    log, v, out = apply(tmp_path, src)
    r = log['leftover_text']['tagged'][0]
    assert r['page'] == 3 and r['band_paragraphs'] == ['Other Head'] and r['decoration'] == []
    assert r['joined_previous'] and v['untagged_chars'] == 0


def test_a_page_a_line_longer_than_its_neighbours_keeps_its_last_line_as_text(tmp_path):
    """N2: the last line sits one line below the tagged pages' text block, in the bottom zone, at the usual spacing: text,
    not a footer."""
    deep = lambda n: f'/P <</MCID 0>> BDC BT /F1 11 Tf 72 700 Td (Tagged page {n}.) Tj 0 -634 Td (Its last line.) Tj ET EMC'
    p3 = body(['Start of the page.'], y=700) + '\n' + body([WIDE, WIDE, 'and one line more.'], y=80)
    src = book(str(tmp_path / 's.pdf'), [deep(1), deep(2), p3, deep(4), deep(5)], [(1, 0), (2, 0), (4, 0), (5, 0)])
    log, v, _ = apply(tmp_path, src)
    r = log['leftover_text']['tagged'][0]
    assert r['band_paragraphs'] == [] and r['decoration'] == [] and v['untagged_chars'] == 0


def test_in_a_run_of_leftover_pages_the_heads_match_each_other(tmp_path):
    """N2 step 4: pages 2-6 are leftover pages, so the pages two away from page 4 have no decoration yet; their own band
    lines are matched instead, and every page's head becomes decoration."""
    pages = [tagged(1)] + [head('Run Head') + '\n' + body([SHORT]) for _ in range(5)] + [tagged(7)]
    src = book(str(tmp_path / 's.pdf'), pages, [(1, 0), (7, 0)])
    log, v, out = apply(tmp_path, src)
    t = log['leftover_text']['tagged']
    assert [(r['page'], r['decoration'], r['band_paragraphs']) for r in t] == [(p, ['Run Head'], []) for p in range(2, 7)]
    assert v['untagged_chars'] == 0 and doc_order(out) == [1, 2, 3, 4, 5, 6, 7]


def test_a_paragraph_runs_on_across_two_leftover_pages(tmp_path):
    """Page 2 ends on a full line and page 3 starts flush left: one paragraph across the break."""
    src = book(str(tmp_path / 's.pdf'), [tagged(1), body([SHORT, WIDE]), body(['flush left and done.']), tagged(4)],
               [(1, 0), (4, 0)])
    log, v, out = apply(tmp_path, src)
    t = log['leftover_text']['tagged']
    assert [r['page'] for r in t] == [2, 3] and t[1]['joined_previous'] and t[1]['paragraphs'] == 0
    assert doc_order(out) == [1, 2, 2, 4] and v['untagged_chars'] == 0
