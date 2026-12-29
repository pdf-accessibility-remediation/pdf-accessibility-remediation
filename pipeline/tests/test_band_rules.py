"""70c A-report (64c section 2, 62c and 69a): what each top or bottom band rule did, page by page, judged from evidence, on
synthetic one-run-per-line pages. Each rule is one result keyed by its 1-based number; a counted executor deferral only for a
line the rule matched but left visible (with the reason) or for a rule that hid nothing while other text stands in its band;
an already-hidden line and a band holding nothing are notes; a matched run on a body line is listed, never counted.

    python -m pytest tests/test_band_rules.py -q
"""

import contextlib, io, json, os, runpy, sys
import pikepdf, pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)


def book(path, pages, tree, rolemap=None):
    """pages: [[(mcid or None or 'art', text, x, y, extra BDC dict entries)]] in page order (y from the bottom of a 612 x 792
    page); the entry '_size' is the type size (10 pt without it). tree: [(type, page, [kid]), ...] top-level elements under Document; a kid is an MCID (int), ('el', (type, page, kids,
    extra)), or ('mcr', page, mcid). Returns the saved path. The ParentTree names the direct owner of every MCID."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    for i, runs in enumerate(pages):
        ops = []
        for mc, text, x, y, extra in runs:
            show = f'BT /F1 {(extra or {}).get("_size", 10)} Tf {x} {y} Td ({text}) Tj ET'
            if mc == 'art':
                ops.append(f'/Artifact <</Type /Pagination>> BDC {show} EMC')
            elif mc is None:
                ops.append(show)
            else:
                ex = ''.join(f' /{k} ({v})' for k, v in (extra or {}).items() if k[0] != '_')
                ops.append(f'/Span <</MCID {mc}{ex}>> BDC {show} EMC')
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
        pg.obj.Contents = pdf.make_stream(('\n'.join(ops) + '\n').encode('latin-1'))
        pg.obj.StructParents = i
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st))
    pt = {i: {} for i in range(len(pages))}

    def make(spec, par):
        typ, pno, ks = spec[:3]
        extra = spec[3] if len(spec) > 3 else {}
        el = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name('/' + typ), P=par, Pg=pdf.pages[pno - 1].obj
            )
        )
        for k, v in (extra or {}).items():
            el[pikepdf.Name('/' + k)] = pikepdf.String(v)
        out = []
        for k in ks:
            if isinstance(k, int):
                out.append(k)
                pt[pno - 1][k] = el
            elif k[0] == 'el':
                out.append(make(k[1], el))
            elif k[0] == 'mcr':
                out.append(pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=pdf.pages[k[1] - 1].obj, MCID=k[2]))
                pt[k[1] - 1][k[2]] = el
        el.K = pikepdf.Array(out)
        return el

    doc.K = pikepdf.Array([make(s, doc) for s in tree])
    st.K = pikepdf.Array([doc])
    nums = []
    for i in range(len(pages)):
        mx = max(pt[i], default=-1)
        nums += [i, pdf.make_indirect(pikepdf.Array([pt[i].get(m) for m in range(mx + 1)]))]
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array(nums))
    st.ParentTreeNextKey = len(pages)
    if rolemap:
        st.RoleMap = pikepdf.Dictionary({'/' + k: pikepdf.Name('/' + v) for k, v in rolemap.items()})
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Band rules'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path


def apply(tmp_path, src, rules, monkeypatch, name='out', elements=(), role=None, **more):
    wo = tmp_path / f'{name}.wo.json'
    wo.write_text(
        json.dumps(
            {
                'schema': 'workorder/0.2',
                'artifacts': {'text_rules': rules, **({'elements': list(elements)} if elements else {})},
                **more,
            }
        )
    )
    out = tmp_path / f'{name}.pdf'
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', str(src), str(wo), str(out), *([f'--role={role}'] if role else [])])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    return json.load(open(str(out) + '.log.json', encoding='utf-8')), out


def artifacts(out, page=1):
    with pikepdf.open(out) as p:
        return sum(
            1
            for a, o in pikepdf.parse_content_stream(p.pages[page - 1])
            if str(o) == 'BDC' and a and str(a[0]) == '/Artifact'
        )


HEAD = {'label': 'running head', 'regex': r'Chapter One \d+', 'band': 'top', 'type': 'Pagination', 'subtype': 'Header'}
BODY = (9, 'Body text of the page.', 72, 600, None)


def test_a_rule_that_hides_its_lines_reports_them_by_page(tmp_path, monkeypatch):
    src = book(
        str(tmp_path / 'a.pdf'),
        [[(0, 'Chapter One 3', 72, 760, None), BODY], [(0, 'Chapter One 4', 72, 760, None), BODY]],
        [('P', 1, [0]), ('P', 1, [9]), ('P', 2, [0]), ('P', 2, [9])],
    )
    log, out = apply(tmp_path, src, [dict(HEAD, pages=[1, 2])], monkeypatch)
    (b,) = log['band_rules']
    assert (b['rule'], b['hidden'], b['already'], b['left'], b['nothing']) == (1, {'1': 1, '2': 1}, {}, [], [])
    assert not [d for d in log['deferred'] if 'rule 1' in d['what']] and artifacts(out) == 1


def test_already_hidden_is_a_note_and_a_visible_copy_on_another_page_is_named(tmp_path, monkeypatch):
    """58c (a) and (c): already hidden on page 1 (no deferral for it); on page 2 a copy no element owns (line 708) is left
    visible, counted, naming page 2 only."""
    src = book(
        str(tmp_path / 'b.pdf'),
        [[('art', 'Chapter One 3', 72, 760, None), BODY], [(0, 'Chapter One 4', 72, 760, None), BODY]],
        [('P', 1, [9]), ('P', 2, [9])],
    )
    log, out = apply(tmp_path, src, [dict(HEAD, pages=[1, 2])], monkeypatch)
    (b,) = log['band_rules']
    assert b['already'] == {'1': 1} and [(x['page'], x['why']) for x in b['left']] == [(2, 'no element owns the run')]
    (d,) = [d for d in log['deferred'] if '(rule 1)' in d['what']]
    assert d['what'] == 'running head "running head" (rule 1) left visible on PDF 2' and d['pages'] == [2]


def test_all_already_hidden_is_no_deferral(tmp_path, monkeypatch):
    """virtual #1's case: every line the rule matches was an artifact before this run."""
    src = book(str(tmp_path / 'c.pdf'), [[('art', 'Chapter One 3', 72, 760, None), BODY]], [('P', 1, [9])])
    log, _ = apply(tmp_path, src, [dict(HEAD, pages=[1, 1])], monkeypatch)
    (b,) = log['band_rules']
    assert b['already'] == {'1': 1} and not b['left'] and not [d for d in log['deferred'] if '(rule 1)' in d['what']]


def test_a_rule_that_matched_nothing_in_an_empty_band_is_a_note(tmp_path, monkeypatch):
    """pearl #0's case: nothing stands in its band (the body starts below it)."""
    src = book(str(tmp_path / 'd.pdf'), [[BODY]], [('P', 1, [9])])
    log, _ = apply(tmp_path, src, [dict(HEAD, pages=[1, 1])], monkeypatch)
    (b,) = log['band_rules']
    assert (
        b['nothing'] == [1]
        and b['visible_in_band'] == []
        and not [d for d in log['deferred'] if '(rule 1)' in d['what']]
    )


def test_a_rule_that_matched_nothing_while_text_stands_in_its_band_is_counted(tmp_path, monkeypatch):
    src = book(str(tmp_path / 'e.pdf'), [[(0, 'Chapter Two 3', 72, 760, None), BODY]], [('P', 1, [0]), ('P', 1, [9])])
    log, _ = apply(tmp_path, src, [dict(HEAD, pages=[1, 1])], monkeypatch)
    (d,) = [d for d in log['deferred'] if '(rule 1)' in d['what']]
    assert d['what'] == 'running head "running head" (rule 1) hid nothing on PDF 1' and 'check the rule' in d['why']


def test_a_tagged_copy_with_other_spacing_is_named(tmp_path, monkeypatch):
    """59b (d): the rule meets the artifact copies; a tagged copy whose spacing differs is named, never hidden by it."""
    src = book(
        str(tmp_path / 'f.pdf'),
        [[('art', 'Chapter One 3', 72, 760, None), BODY], [(0, 'Chap ter One 4', 72, 760, None), BODY]],
        [('P', 1, [9]), ('P', 2, [0]), ('P', 2, [9])],
    )
    log, out = apply(tmp_path, src, [dict(HEAD, pages=[1, 2])], monkeypatch)
    (b,) = log['band_rules']
    assert [(x['page'], x['why']) for x in b['left']] == [(2, "its spacing differs from the rule's pattern")]
    assert artifacts(out, 2) == 0


def test_two_rules_with_one_label_are_two_results(tmp_path, monkeypatch):
    src = book(
        str(tmp_path / 'g.pdf'),
        [[(0, 'Chapter One 3', 72, 760, None), (1, '3', 300, 30, None), BODY]],
        [('P', 1, [0]), ('P', 1, [1]), ('P', 1, [9])],
    )
    rules = [dict(HEAD, pages=[1, 1]), {'label': 'running head', 'regex': r'\d+', 'band': 'bottom', 'pages': [1, 1]}]
    log, out = apply(tmp_path, src, rules, monkeypatch)
    assert [(b['rule'], b['band'], b['hidden']) for b in log['band_rules']] == [
        (1, 'top', {'1': 1}),
        (2, 'bottom', {'1': 1}),
    ]
    assert artifacts(out) == 2


def test_a_matched_run_on_a_body_line_is_listed_not_counted(tmp_path, monkeypatch):
    """bringing's guard lines: a page-number pattern meets a note number on the first body line in the band."""
    src = book(
        str(tmp_path / 'h.pdf'),
        [[(0, '12', 72, 760, None), (1, 'Body words beside it', 120, 760, None), BODY]],
        [('P', 1, [0]), ('P', 1, [1]), ('P', 1, [9])],
    )
    log, out = apply(
        tmp_path, src, [{'label': 'page numbers', 'regex': r'\d+', 'band': 'top', 'pages': [1, 1]}], monkeypatch
    )
    assert [(g['index'], g['text']) for g in log['text_rule_guard']] == [(1, '12')] and artifacts(out) == 0
    assert not [d for d in log['deferred'] if '(rule 1)' in d['what']]  # neither "left visible" nor "hid nothing"


def test_a_line_two_rules_share_is_counted_once_under_the_rule_that_was_refused(tmp_path, monkeypatch):
    """teika's shape: a running-head tag (role-mapped to P) holding a Span with the page number and the head's words directly.
    The number rule hides the Span; the words rule can't take a tag that holds the number too. The line is counted once, under
    the words rule, whether its pattern covers the whole line or the words only; the number rule notes its part (and is not
    counted as hiding nothing while other text stands in its band)."""
    runs = [
        (0, '216', 72, 760, None),
        (1, ' Notes to Pages 15-23', 92, 760, None),
        (2, 'Note text in the band', 72, 735, None),
        BODY,
    ]
    for name, words in (('j1', r'(\d+ )?Notes to Pages \d+[–-]\d+( \d+)?'), ('j2', r'Notes to Pages \d+[–-]\d+')):
        src = book(
            str(tmp_path / f'{name}.pdf'),
            [runs],
            [('RHV', 1, [('el', ('Span', 1, [0], {})), 1]), ('P', 1, [2]), ('P', 1, [9])],
            rolemap={'RHV': 'P'},
        )
        rules = [
            dict(HEAD, label='running head, Notes', regex=words, pages=[1, 1]),
            dict(HEAD, label='page number', regex=r'\d+', pages=[1, 1]),
        ]
        log, out = apply(tmp_path, src, rules, monkeypatch, name=name + '-out')
        b1, b2 = log['band_rules']  # 70c A-executor: the line is now closed whole (test_band_whole_lines.py)
        assert b1['hidden'] == b2['hidden'] == {'1': 1} and not b1['left'] and not b2['part'], (name, b1, b2)
        assert not [d for d in log['deferred'] if '(rule' in d['what']] and artifacts(out) == 2, name


def test_an_excluded_title_drawn_without_spaces_stays_readable(tmp_path, monkeypatch):
    """187c item 1: the rule leaves "PART ONE" out, and the PDF draws no space characters. The title stays readable, the head is hidden."""
    from lib import structrows
    from review import core

    src = book(
        str(tmp_path / 'x.pdf'),
        [[(0, 'PARTONE', 72, 760, None), BODY], [(0, 'WARANDPEACE 4', 72, 760, None), BODY]],
        [('H1', 1, [0]), ('P', 1, [9]), ('P', 2, [0]), ('P', 2, [9])],
    )
    rule = dict(HEAD, regex=r'(?!PART ONE)[A-Z ]+(?: \d+)?', pages=[1, 2])
    log, out = apply(tmp_path, src, [rule], monkeypatch)
    (b,) = log['band_rules']
    assert b['hidden'] == {'2': 1} and not b['left'] and (artifacts(out, 1), artifacts(out, 2)) == (0, 1)
    assert [
        structrows.named({'page': 1, 'zone': 'top', 'text': t}, [rule])
        for t in ('PARTONE', 'PART ONE', 'WARANDPEACE 4')
    ] == [None, None, 1]
    hits = core.run_rules({'first': 1, 'runs': ['PARTONE', 'WARANDPEACE 4']}, {'artifacts': {'text_rules': [rule]}})
    assert hits == [[], ['artifacts.text_rules:0']]


@pytest.mark.parametrize('title', [[('PART', 72), ('ONE', 105)], [('PAR', 72), ('T', 93), ('ON', 105), ('E', 120)]])
def test_an_excluded_title_drawn_in_pieces_stays_readable(tmp_path, monkeypatch, title):
    """Each piece fits the pattern on its own, and so do the pieces with a space between each two ("PAR T ON E"): the line as a whole is
    what the rule leaves out. A head in pieces is hidden as before, and so is one beside a name that another rule reads."""
    from review import core

    ps = [
        [(i, t, x, 760, None) for i, (t, x) in enumerate(title)] + [BODY],
        [(0, 'WAR', 72, 760, None), (1, 'AND', 100, 760, None), (2, '4', 300, 760, None), BODY],
        [(0, 'PART ONE', 72, 760, None), (1, 'WAR AND', 300, 760, None), BODY],
    ]
    tree = [
        ('H1', 1, list(range(len(title)))),
        ('P', 1, [9]),
        ('P', 2, [0, 1, 2]),
        ('P', 2, [9]),
        ('P', 3, [0]),
        ('P', 3, [1]),
        ('P', 3, [9]),
    ]
    rules = [
        dict(HEAD, regex=r'(?!PART ONE)[A-Z ]+(?: \d+)?', pages=[1, 3]),
        dict(HEAD, label='part', regex='PART ONE', pages=[3, 3]),
    ]
    log, out = apply(tmp_path, book(str(tmp_path / 'x.pdf'), ps, tree), rules, monkeypatch)
    b = log['band_rules'][0]
    assert (
        [artifacts(out, p) for p in (1, 2, 3)] == [0, 3, 2] and set(b['hidden']) == {'2', '3'} and b['nothing'] == [1]
    )
    assert [d['pages'] for d in log['deferred']] == [[2, 3]] and len(
        log['hidden_odd']
    ) == 2  # in a book of three pages both are named (lib/oddlines.py)
    assert not log['text_rule_guard'] and not log['rejected']
    hits = core.run_rules({'first': 1, 'runs': [t for t, _ in title]}, {'artifacts': {'text_rules': rules}})
    assert hits == [[]] * len(title)


def test_a_genuine_orphan_under_a_rule_for_tags_is_counted(tmp_path, monkeypatch):
    """62c item 2 (line 708): a run no element owns, met by a rule for tags, is left visible and counted, never "matched"."""
    src = book(str(tmp_path / 'i.pdf'), [[(0, 'Chapter One 3', 72, 760, None), BODY]], [('P', 1, [9])])
    log, out = apply(tmp_path, src, [dict(HEAD, pages=[1, 1])], monkeypatch)
    (b,) = log['band_rules']
    assert [x['why'] for x in b['left']] == ['no element owns the run'] and artifacts(out) == 0
    assert [d['rule'] for d in log['deferred'] if 'left visible' in d['what']] == [1]
