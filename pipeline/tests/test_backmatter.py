"""test_backmatter.py: #209 (Executor: recognize Index and Bibliography structure by shape and tag Index / BibEntry).
lib/backmatter.py's detection on made-up blocks, then apply.py + verify.py on tiny made-up PDFs (no book content).

    python -m pytest tests/test_backmatter.py -q
"""
import os, sys, json
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import backmatter as BM  # noqa: E402
import hyphenpdf  # noqa: E402
from test_hyphens import run, spans, WHOLE  # noqa: E402

CITES = ['Abe, K. 1998. Tales of the Coast. Honolulu: Coast Press.', 'Baker, L. 2004. "Old Roads." Journal of Roads 12: 4-19.',
         'Chang, M. 1987. Field Notes. Tokyo: North Books.', '------. 1990. More Field Notes. Tokyo: North Books.',
         'Davis, P., ed. 2011. A Reader. New York: Hill.', 'Evans, R. 1975. The Sea Wall. London: Grey.']
IDX = ['abalone, 12, 45-47', 'Abe, Kenji, 88', 'adzes, 101-3; stone, 104', 'agriculture. See farming', 'Ala Moana, 7, 19',
       'anchors, 230n4', 'Aotearoa, 61-62', 'archives, 14, 77, 140', 'axes, 33', 'ayu, 205']
PROSE_LINE = 'This chapter returns to the archive of 1921 and the questions it leaves open for readers. '
PROSE = (PROSE_LINE * 9).strip()

def blk(kind, style='P', page=50, level=None, custom=False, spoken=False):
    return {'kind': kind, 'style': style, 'page': page, 'level': level, 'custom': custom, 'spoken': spoken}

def plan(rows, npages=100, toc=()):
    blocks = [r[0] for r in rows]; texts = [r[1] for r in rows]
    return BM.plan(blocks, npages, lambda i: texts[i], toc)

# ------------------------------------------------------------------ lib/backmatter: the rules
def test_old_style_digits_read_as_digits():
    assert BM.norm('Smith 19. Title.') == 'Smith 1978. Title.' and BM.bib_signal('Smith .')

def test_headings():
    for t in ('Bibliography', 'Works Cited', 'WORKS CITED', 'References', '12. References', 'Selected Bibliography', 'Literature Cited'):
        assert BM.heading_kind(t) == 'bib', t
    for t in ('Index', 'Index to Loanwords', 'Subject Index', 'General Index', 'INDEX'):
        assert BM.heading_kind(t) == 'index', t
    for t in ('Index: Tools to Use xv', 'References to the Past', 'Indexing the Archive', 'Notes'):
        assert BM.heading_kind(t) is None, t

def test_tier1_bibliography_runs_and_their_sizes():
    rows = [(blk('head', 'H2', level=2), 'Works Cited')] + [(blk('entry', 'BIB', custom=True), c) for c in CITES[:4]] + \
           [(blk('entry'), 'A body paragraph.')] + [(blk('entry', 'dev_pbib', custom=True), c) for c in CITES[4:]]
    r = plan(rows)
    assert [(s['kind'], s['tier'], s['wrap']) for s in r['sections']] == [('bib', 1, [1, 2, 3, 4])]
    assert r['refused'] == [{'kind': 'bib', 'tier': 1, 'heading': None, 'page': 50, 'why': 'too_few_entries', 'entries': 2}]

def test_tier1_chapter_end_works_cited_in_the_front_pages_is_kept():
    """sands: the first WORKS CITED is on p.21 of 329; the front-matter guard is for tier 2 only."""
    rows = [(blk('head', 'H2', page=21, level=2), 'WORKS CITED')] + [(blk('entry', 'dev_pbib', page=21, custom=True), c) for c in CITES]
    r = plan(rows, npages=329)
    assert [(s['tier'], len(s['wrap'])) for s in r['sections']] == [(1, 6)] and not r['refused']

def test_tier1_index_is_never_joined_to_a_stray_styled_line():
    rows = [(blk('entry', 'IX', page=5, custom=True), 'Index: Tools to Use xv')] + [(blk('entry', page=p), 'Body text.') for p in range(6, 90)] + \
           [(blk('head', 'H1', page=90, level=1), 'Index')] + [(blk('entry', 'IX', page=90 + i // 4, custom=True), t) for i, t in enumerate(IDX)]
    r = plan(rows, npages=100)
    (s,) = r['sections']
    assert s['kind'] == 'index' and s['head'] == 85 and s['members'] == list(range(85, 96)) and s['entries'] == 10
    assert r['refused'][0]['why'] == 'too_few_entries' and r['refused'][0]['page'] == 5

def test_tier1_index_takes_unstyled_lines_and_letter_heads_between():
    rows = [(blk('head', 'H1', level=1), 'Index')] + [(blk('entry', 'IX', custom=True), t) for t in IDX[:5]] + \
           [(blk('head', 'H4', level=4), 'B'), (blk('entry', 'NormalParagraphStyle', custom=True), 'Bali, 4')] + \
           [(blk('entry', 'IXA', custom=True), t) for t in IDX[5:]] + [(blk('head', 'H1', level=1), 'About the Author'), (blk('entry'), 'Born in 1950.')]
    (s,) = plan(rows)['sections']
    assert s['members'] == list(range(0, 13)) and s['entries'] == 11

def test_tier2_bibliography_with_a_short_note_first_and_a_subheading():
    rows = [(blk('head', 'H1', level=1), 'Bibliography'), (blk('entry'), 'Archives consulted are listed last.'),
            (blk('head', 'H2', level=2), 'English Sources')] + [(blk('entry'), c) for c in CITES] + \
           [(blk('head', 'H1', level=1), 'Index')]
    (s,) = plan(rows)['sections']
    assert s['kind'] == 'bib' and s['tier'] == 2 and s['wrap'] == list(range(3, 9))

def test_tier2_refusals():
    toc = [(blk('head', 'H1', page=10, level=1), 'Index')] + [(blk('entry', page=10), t) for t in IDX]
    assert plan(toc)['refused'][0]['why'] == 'front_matter'
    early = [(blk('head', 'H2', page=7, level=2), 'Works Cited')] + [(blk('entry', page=7), c) for c in CITES]   # hawaii3, p.21 of 301
    assert plan(early)['sections'][0]['tier'] == 2 and not plan(early)['refused']
    late = [(blk('head', 'H1', page=60, level=1), 'Index')] + [(blk('entry', page=60), t) for t in IDX]
    assert plan(late, toc=[60])['refused'][0]['why'] == 'front_matter' and plan(late)['sections']
    prose = [(blk('head', 'H1', level=1), 'References')] + [(blk('entry'), PROSE)] * 5
    assert plan(prose)['refused'][0]['why'] == 'prose_length'
    few = [(blk('head', 'H1', level=1), 'Bibliography')] + [(blk('entry'), c) for c in CITES[:3]]
    assert plan(few)['refused'][0]['why'] == 'too_few_entries'
    words = ['abaka, n. A plant whose fibre is woven into rope and cloth across the islands and sold in the towns by the bale.'] * 12
    dic = [(blk('head', 'H1', level=1), 'Index')] + [(blk('entry'), w) for w in words]
    assert plan(dic)['refused'][0]['why'] in ('low_signal', 'prose_length') and not plan(dic)['sections']
    nohead = [(blk('head', 'H1', level=1), 'Dictionary')] + [(blk('entry'), w) for w in words]
    assert plan(nohead) == {'sections': [], 'refused': []}

def test_an_entry_with_spoken_text_or_too_long_is_never_wrapped():
    rows = [(blk('head', 'H1', level=1), 'Bibliography')] + [(blk('entry'), c) for c in CITES[:4]] + \
           [(blk('entry', spoken=True), CITES[4]), (blk('entry'), CITES[5] + ' ' + PROSE + PROSE), (blk('entry'), '1928.'), (blk('entry'), '335')]
    (s,) = plan(rows)['sections']
    assert s['wrap'] == [1, 2, 3, 4]                     # spoken text, prose length, a lone year, a page number: left as they are

def test_running_heads_are_neither_headings_nor_entries():
    assert BM.running_head('336 Works Cited') and BM.running_head('Index to Loanwords 183') and BM.running_head('xii Bibliography')
    assert not BM.running_head('Works Cited') and not BM.running_head('abalone, 12') and not BM.running_head('5 6')
    assert BM.heading_kind('IndextoLoanwords') == 'index' and BM.heading_kind('WorksCited') == 'bib'   # one run per word: no spaces

# ------------------------------------------------------------------ apply.py + verify.py on made-up PDFs
def lit(t): return '(' + t.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') + ')'

def book(path, npages, blocks, groups=None, rolemap=None):
    """A tagged PDF of npages pages. blocks: [{'S', 'text' (one run) or 'lines' (one run each), 'page', 'in' (a key of groups, or
    another block's 'key'; default the Document), 'key'}]. groups: {key: {'S', 'in'}}, each placed where its first block is."""
    pdf = pikepdf.new()
    helv = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica, Encoding=pikepdf.Name.WinAnsiEncoding)
    pages = [pdf.add_blank_page(page_size=(612, 792)) for _ in range(npages)]
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array()))
    groups = dict(groups or {}); els = {}
    def el(key, pg):
        if key is None: return doc
        if key in els: return els[key]
        g = groups[key]; par = el(g.get('in'), pg)
        e = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name('/' + g['S']), P=par, K=pikepdf.Array()))
        par.K.append(e); els[key] = e; return e
    content = {p: ['BT', '/F1 10 Tf', '72 740 Td'] for p in range(1, npages + 1)}
    mc = {p: [] for p in range(1, npages + 1)}
    for b in blocks:
        pg = b.get('page', 1); par = el(b.get('in'), pg)
        if b['S'] is None:                             # text drawn straight into its container (no element of its own)
            if '/Pg' not in par: par.Pg = pages[pg - 1].obj
            for line in b.get('lines') or [b['text']]:
                m = len(mc[pg]); content[pg] += [f'/Span <</MCID {m}>> BDC', f'{lit(line)} Tj', 'EMC', '0 -13 Td']
                mc[pg].append(par); par.K.append(m)
            continue
        e = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name('/' + b['S']), P=par, Pg=pages[pg - 1].obj, K=pikepdf.Array()))
        par.K.append(e)
        if b.get('key'): els[b['key']] = e; groups[b['key']] = {'S': b['S']}
        for line in b.get('lines') or ([b['text']] if b.get('text') else []):
            m = len(mc[pg]); content[pg] += [f'/Span <</MCID {m}>> BDC', f'{lit(line)} Tj', 'EMC', '0 -13 Td']
            mc[pg].append(e); e.K.append(m)
    nums = []
    for p, pgo in enumerate(pages, 1):
        pgo.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=helv))
        pgo.obj.Contents = pdf.make_stream('\n'.join(content[p] + ['ET']).encode('cp1252')); pgo.obj.StructParents = p - 1
        nums += [p - 1, pdf.make_indirect(pikepdf.Array(mc[p]))]
    st.K = pikepdf.Array([doc]); st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array(nums)); st.ParentTreeNextKey = npages
    if rolemap: st.RoleMap = pikepdf.Dictionary({'/' + k: pikepdf.Name('/' + v) for k, v in rolemap.items()})
    pdf.Root.StructTreeRoot = st; pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True); pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Synthetic back matter test'; pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path

def go(tmp_path, src, wo=None, env=None):
    p = tmp_path / 'wo.json'; p.write_text(json.dumps(wo or {}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, p, out, env=env); run('verify.py', src, out)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and not log['failed'], log['failed']
    assert ver['index']['dangling'] == 0
    return out, log, ver

def shape(path):
    """The Document's tree as nested (S, [kids]) for elements; content kids left out."""
    with pikepdf.open(path) as pdf:
        doc = next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document') if isinstance(pdf.Root.StructTreeRoot.K, pikepdf.Array) else pdf.Root.StructTreeRoot.K
        def t(e):
            ks = list(e.K) if isinstance(e.get('/K'), pikepdf.Array) else ([e.K] if '/K' in e else [])
            return (str(e.S).lstrip('/'), [t(k) for k in ks if isinstance(k, pikepdf.Dictionary) and '/S' in k])
        return t(doc)

BODY = [{'S': 'H1', 'text': 'One', 'page': 1}, {'S': 'P', 'text': 'Body text of the first chapter, plain and short.', 'page': 1},
        {'S': 'P', 'text': 'More body text on the second page.', 'page': 2}, {'S': 'P', 'text': 'And on the third.', 'page': 3}]

def test_bibliography_entries_get_bibentry_in_p_and_in_lbody(tmp_path):
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES[:4]] + \
         [{'S': 'L', 'key': 'L1', 'page': 5}, {'S': 'LI', 'key': 'LI1', 'in': 'L1', 'page': 5}, {'S': 'LBody', 'in': 'LI1', 'text': CITES[4], 'page': 5},
          {'S': 'LI', 'key': 'LI2', 'in': 'L1', 'page': 5}, {'S': 'LBody', 'in': 'LI2', 'text': CITES[5], 'page': 5}]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    s, ks = shape(out)
    assert ks[4:] == [('H1', []), *[('P', [('BibEntry', [])])] * 4, ('L', [('LI', [('LBody', [('BibEntry', [])])])] * 2)]
    bm = log['backmatter']
    assert bm['bib_entries'] == 6 and bm['index_sections'] == 0 and bm['sections'][0]['tier'] == 2 and 'seconds' in bm
    assert ver['backmatter'] == {'bib_entries': 6, 'index_sections': 0, 'in_original': {'bib_entries': 0, 'index_sections': 0},
                                 'problems': 0, 'problem_examples': [], 'matches_apply': True}

def test_an_index_across_page_containers_is_one_index(tmp_path):
    groups = {f'A{p}': {'S': 'Art'} for p in range(1, 7)}
    bl = [dict(b, **{'in': f'A{b["page"]}'}) for b in BODY] + [{'S': 'P', 'text': 'Fourth page.', 'page': 4, 'in': 'A4'},
          {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'A5'}] + [{'S': 'P', 'text': t, 'page': 5 + (i > 5), 'in': f'A{5 + (i > 5)}'} for i, t in enumerate(IDX)]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 6, bl, groups))
    s, ks = shape(out)
    assert [k[0] for k in ks] == ['Art', 'Art', 'Art', 'Art', 'Index'] and [k[0] for k in ks[4][1]] == ['Art', 'Art']
    assert log['backmatter']['index_sections'] == 1 and ver['backmatter']['problems'] == 0 and ver['backmatter']['index_sections'] == 1

def test_an_index_inside_one_section_is_wrapped_there(tmp_path):
    groups = {'S1': {'S': 'Sect'}}
    bl = BODY + [{'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'}, {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'}] + \
         [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl, groups))
    s, ks = shape(out)
    assert ks[-1][0] == 'Sect' and [k[0] for k in ks[-1][1]] == ['P', 'Index'] and len(ks[-1][1][1][1]) == 11

def test_an_index_crossing_into_a_container_with_body_text_is_refused_whole(tmp_path):
    groups = {'S1': {'S': 'Sect'}, 'S2': {'S': 'Sect'}}
    bl = BODY + [{'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'}, {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'}] + \
         [{'S': 'P', 'text': t, 'page': 5 + (i > 4), 'in': 'S1' if i <= 4 else 'S2'} for i, t in enumerate(IDX)]
    src = book(str(tmp_path / 'a.pdf'), 6, bl, groups)
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    assert log['backmatter']['refused'][0]['why'] == 'mixed_container' and log['backmatter']['index_sections'] == 0

def test_letter_headings_stay_inside_the_index(tmp_path):
    bl = BODY + [{'S': 'H1', 'text': 'Index', 'page': 5}, {'S': 'H4', 'text': 'A', 'page': 5}] + [{'S': 'P', 'text': t, 'page': 5} for t in IDX] + \
         [{'S': 'H1', 'text': 'About the Author', 'page': 6}, {'S': 'P', 'text': 'Born in 1950.', 'page': 6}]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 6, bl))
    s, ks = shape(out)
    assert [k[0] for k in ks] == ['H1', 'P', 'P', 'P', 'Index', 'H1', 'P']
    assert [k[0] for k in ks[4][1]] == ['H1', 'H4'] + ['P'] * 10

def test_the_negative_controls_change_nothing(tmp_path):
    """virtual's contents line, a dictionary (bikol), prose under "References": refused, the tree untouched."""
    bl = [{'S': 'P', 'text': 'Contents', 'page': 1}, {'S': 'H1', 'text': 'Index', 'page': 1}] + [{'S': 'P', 'text': t, 'page': 1} for t in IDX] + \
         BODY[1:] + [{'S': 'H1', 'text': 'References', 'page': 4}] + [{'S': 'P', 'lines': [PROSE_LINE] * 9, 'page': 4}] * 4 + \
         [{'S': 'H1', 'text': 'Dictionary', 'page': 5}] + [{'S': 'P', 'text': 'abaka, n. A plant whose fibre is woven into rope and sold by the bale.', 'page': 5}] * 10
    src = book(str(tmp_path / 'a.pdf'), 8, bl)
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    assert sorted(r['why'] for r in log['backmatter']['refused']) == ['front_matter', 'prose_length']
    assert ver['backmatter']['bib_entries'] == 0 and ver['backmatter']['index_sections'] == 0

def test_the_switch_turns_it_off(tmp_path):
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES]
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    out, log, ver = go(tmp_path, src, env={'APPLY_BACKMATTER': 'off'})
    assert log['backmatter'] == {'off': True} and shape(out) == shape(src)

def test_publisher_styles_mapped_to_p(tmp_path):
    bl = BODY + [{'S': 'H2', 'text': 'Works Cited', 'page': 2}] + [{'S': 'BIB', 'text': c, 'page': 2} for c in CITES[:3]] + \
         [{'S': 'IX', 'text': t, 'page': 4} for t in IDX[:6]]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl, rolemap={'BIB': 'P', 'IX': 'P'}))
    s, ks = shape(out)
    assert [k for k in ks if k[0] == 'BIB'] == [('BIB', [('BibEntry', [])])] * 3
    assert ks[-1][0] == 'Index' and [k[0] for k in ks[-1][1]] == ['IX'] * 6
    assert [(x['tier'], x['kind']) for x in log['backmatter']['sections']] == [(1, 'bib'), (1, 'index')]

def test_h1_hyphen_and_language_spans_in_an_entry_survive_the_wrap(tmp_path):
    """review 02 H1: the #176 line-end pair and the #118 language place are written inside the entry first, then the entry is
    wrapped; both Spans are kept and verify finds each where its record says (parent BibEntry)."""
    par = {f'B{i}': {'S': 'BIB', 'in': None} for i in range(4)}
    pieces = [{'text': 'Ito, K. 1958. The old Kokin-', 'parent': 'B0'}, 'NL', {'text': 'shu of poems. Tokyo: Iwanami.', 'parent': 'B0'}, 'NL',
              {'text': 'Mori, T. 1961. Readings of the wakashu. Kyoto: Hall Press.', 'parent': 'B1'}, 'NL',
              {'text': 'Ono, S. 1970. Court poems in the age of the anthology. Tokyo: Iwanami.', 'parent': 'B2'}, 'NL',
              {'text': 'Ueda, M. 1985. Poets of the capital. Tokyo: Iwanami.', 'parent': 'B3'}] + WHOLE
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces, parents=par)
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        p.Root.StructTreeRoot.RoleMap = pikepdf.Dictionary(BIB=pikepdf.Name.P); p.save(src)
    forms = [{'key': f'unknown|{f}', 'form': f, 'group': 'unknown', 'class': ['unknown'], 'lang': 'ja-Latn', 'confidence': 'high', 'why': 'language',
              'tag': True, 'places': n} for f, n in (('Kokinshu', 2), ('wakashu', 1))]
    wo = {'language_parts': {'version': 3, 'forms': forms, 'parts': [[1, 0, 22, 26, 0], [1, 1, 0, 2, 0], [1, 2, 31, 37, 1]]}}
    out, log, ver = go(tmp_path, src, wo)
    assert log['backmatter']['bib_entries'] == 4
    assert [s_[0] for s_ in spans(out)] == ['Kokinshu']                                     # the pair, its language kept
    assert {s_['text'] for s_ in log['language_parts']['spans']} >= {'wakashu'}
    assert ver['hyphens']['all_match'] and ver['language']['all_match'] and ver['language']['mismatches'] == 0
    assert ver['hyphens']['mismatches'] == 0 if 'mismatches' in ver['hyphens'] else ver['hyphens']['all_match']
    with pikepdf.open(out) as p:
        for o in p.objects:
            if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/Span' and ('/ActualText' in o or '/Lang' in o):
                assert str(o.P.S) in ('/BibEntry', '/Span'), o.P.S
    assert {r.get('parent_type') for r in log['language_parts']['spans'] + log['hyphens']['written']} == {'BibEntry', None}   # the pair and its language

def test_verify_flags_a_bibentry_out_of_place(tmp_path):
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bad = str(tmp_path / 'bad.pdf')
    with pikepdf.open(out) as p:
        doc = p.Root.StructTreeRoot.K[0] if isinstance(p.Root.StructTreeRoot.K, pikepdf.Array) else p.Root.StructTreeRoot.K
        e = next(o for o in p.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/BibEntry')
        par = e.P; par.K = pikepdf.Array([k for k in par.K if not (isinstance(k, pikepdf.Dictionary) and k.objgen == e.objgen)] + list(e.K))
        e.K = pikepdf.Array(); e.P = doc; doc.K.append(e)                          # an empty BibEntry straight under the Document
        p.save(bad)
    os.replace(bad, out); run('verify.py', str(tmp_path / 'a.pdf'), out)
    v = json.load(open(out + '.verify.json'))['backmatter']
    assert v['problems'] >= 1 and v['problem_examples']

def test_a_running_head_neither_splits_the_section_nor_gets_a_bibentry(tmp_path):
    """bringing: "336 Works Cited" at the top of each page (a P when no text rule made it an artifact)."""
    bl = BODY + [{'S': 'H1', 'text': 'Works Cited', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES[:3]] + \
         [{'S': 'P', 'text': '336 Works Cited', 'page': 5}] + [{'S': 'P', 'text': c, 'page': 5} for c in CITES[3:]]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    s, ks = shape(out)
    assert [k for k in ks if k[0] == 'P' and not k[1]] == [('P', [])] * 4                    # 3 body paragraphs and the running head
    assert [(x['heading'], x['entries']) for x in log['backmatter']['sections']] == [('Works Cited', 6)]

def test_an_index_the_publisher_tagged_is_left_and_counted_apart(tmp_path):
    """fishers: the original holds Index tags already; nothing inside them is touched, and verify compares what apply added."""
    groups = {'IX': {'S': 'Index'}}
    bl = BODY + [{'S': 'H1', 'text': 'Index', 'page': 4, 'in': 'IX'}] + [{'S': 'P', 'text': t, 'page': 4, 'in': 'IX'} for t in IDX] + \
         [{'S': 'H1', 'text': 'Bibliography', 'page': 5}] + [{'S': 'P', 'text': c, 'page': 5} for c in CITES[:4]]
    src = book(str(tmp_path / 'a.pdf'), 5, bl, groups)
    out, log, ver = go(tmp_path, src)
    assert log['backmatter']['index_sections'] == 0 and log['backmatter']['bib_entries'] == 4
    assert ver['backmatter']['index_sections'] == 1 and ver['backmatter']['in_original'] == {'bib_entries': 0, 'index_sections': 1}
    assert ver['backmatter']['matches_apply'] is None and ver['backmatter']['problems'] == 0          # the publisher's: not compared

def add_form_run(path, page, mcid, text, after=True):
    """A run drawn inside a form XObject with no /StructParents (its index entry can't be set: stm_refusal), named by an
    /MCR … /Stm kid of the element that owns page run (page, mcid), placed right after that run."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pg = pdf.pages[page - 1]
        fx = pdf.make_stream(f'BT /F1 10 Tf 300 100 Td /Span <</MCID 0>> BDC {lit(text)} Tj EMC ET'.encode('cp1252'),
                             Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form, BBox=[0, 0, 612, 792],
                             Resources=pikepdf.Dictionary(Font=pg.obj.Resources.Font))
        pg.obj.Resources.XObject = pikepdf.Dictionary(Fx0=fx)
        pg.obj.Contents = pdf.make_stream(pg.obj.Contents.read_bytes() + b'\nq /Fx0 Do Q')
        el = pdf.Root.StructTreeRoot.ParentTree.Nums[2 * (page - 1) + 1][mcid]
        ks = list(el.K); i = next(j for j, k in enumerate(ks) if isinstance(k, int) and k == mcid)
        mcr = pikepdf.Dictionary(Type=pikepdf.Name.MCR, Stm=fx, MCID=0)
        el.K = pikepdf.Array(ks[:i + 1] + [mcr] + ks[i + 1:])
        pdf.save(path)
    return path

def test_l1_one_bib_entry_with_a_form_run_that_cannot_follow_refuses_the_section(tmp_path):
    """Review 06 L1: an entry whose /MCR … /Stm kid's index entry can't be set: the whole section is refused, nothing written."""
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES]
    src = add_form_run(book(str(tmp_path / 'a.pdf'), 4, bl), 4, 3, 'pp. 4-19.')      # page 4's MCID 3: the third entry
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    bm = log['backmatter']
    assert bm['bib_entries'] == 0 and [(r['kind'], r['why']) for r in bm['refused']] == [('bib', 'stm_refusal')]
    assert ver['backmatter']['bib_entries'] == 0 and ver['backmatter']['problems'] == 0

def test_l1_a_form_run_straight_in_the_index_slice_refuses_the_index(tmp_path):
    """Review 06 L1: the same for an index slice: a form run among the holder's own kids inside the slice."""
    groups = {'S1': {'S': 'Sect'}}
    bl = BODY + [{'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'}, {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'}] + \
         [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[:5]] + [{'S': None, 'text': 'see also tools', 'page': 5, 'in': 'S1'}] + \
         [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[5:]]
    src = add_form_run(book(str(tmp_path / 'a.pdf'), 5, bl, groups), 5, 7, '(and adzes)')   # right after the Sect's own run
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    bm = log['backmatter']
    assert bm['index_sections'] == 0 and [(r['kind'], r['why']) for r in bm['refused']] == [('index', 'stm_refusal')]

def test_l2_a_span_straight_under_the_sect_names_index_as_its_parent(tmp_path):
    """Review 06 L2: a record whose Span is a direct kid of the index holder, inside the slice (a #176 line-end pair drawn
    straight into the Sect), names Index after the wrap, and verify finds it there."""
    groups = {'S1': {'S': 'Sect'}}
    bl = BODY + [{'S': 'P', 'text': 'The words Kokinshu and wakashu stand whole here.', 'page': 2},
                 {'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'}, {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'}] + \
         [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[:5]] + [{'S': None, 'lines': ['ayu, 205; see also Kokin-', 'shu, 12, 40'], 'page': 5, 'in': 'S1'}] + \
         [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[5:9]]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl, groups))
    s, ks = shape(out)
    assert [k[0] for k in ks[-1][1]] == ['P', 'Index'] and 'Span' in [k[0] for k in ks[-1][1][1][1]]
    assert [r.get('parent_type') for r in log['hyphens']['written']] == ['Index']
    assert ver['hyphens']['all_match'] and ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply']

def test_l3_regression_invariants_hold_the_back_matter(tmp_path):
    """Review 06 L3: tools/regression.py fails a book whose back-matter tags are out of place or whose counts differ."""
    sys.path.insert(0, os.path.join(PIPE, 'tools'))
    import regression as RG
    src = tmp_path / 'a.pdf'; src.write_bytes(b'%PDF-1.7 x')
    import hashlib
    def rec(bm): return {'verapdf': {'before': {'totals': {'wcag_failed_rules': 1}}, 'after': {'totals': {'wcag_failed_rules': 1}}},
                         'apply': {}, 'verify': {'backmatter': bm}, 'document': {'sha256': hashlib.sha256(src.read_bytes()).hexdigest()}}
    assert RG.invariants(rec({'problems': 0, 'matches_apply': True}), str(src)) == []
    assert RG.invariants(rec({'problems': 0, 'matches_apply': None}), str(src)) == []          # the publisher's own: not compared
    assert RG.invariants(rec({}), str(src)) == []                                             # an older record: no section
    assert RG.invariants(rec({'problems': 2, 'matches_apply': True}), str(src)) == ['back matter: 2 tags out of place']
    assert RG.invariants(rec({'problems': 0, 'matches_apply': False}), str(src)) == ["back matter: verify counts differ from apply.py's"]
