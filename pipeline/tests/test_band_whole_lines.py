"""70c A-executor (64c section 2, 69a section 3): a band line is hidden whole or not at all, planned before any page changes.
A line split across tags is closed (its lowest element that holds exactly the line's runs, whitespace runs proven on the line
by their glyphs, becomes the one target) only when every check holds; otherwise the whole line stays readable and is counted.
Synthetic pages (tests/test_band_rules.py's builder); the finished PDF is read back for the five invariants of 69a section 3.

    python -m pytest tests/test_band_whole_lines.py -q
"""

import json, os, subprocess, sys
import pikepdf, pdfplumber

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_band_rules import book, apply, artifacts, BODY, PIPE  # noqa: E402

FOOT = {
    'label': 'running foot',
    'regex': r'\d+ APPENDIX I',
    'band': 'bottom',
    'pages': [1, 1],
    'type': 'Pagination',
    'subtype': 'Footer',
}
HEAD = {
    'label': 'running head',
    'regex': r'Introduction \d+',
    'band': 'top',
    'pages': [1, 1],
    'type': 'Pagination',
    'subtype': 'Header',
}


def appendix(tmp_path, name, styl=None, p=None, extra_next_line=False, p_next_line=False, rolemap=None):
    """buddhist PDF 185's shape: a P holding a StyleSpan (MCID 0, "162 APPENDIX") and, directly, MCID 1 ("I") on one line.
    extra_next_line: the StyleSpan also holds a run on another line; p_next_line: the P does."""
    runs = [(0, '162 APPENDIX', 72, 30, None), (1, 'I', 160, 30, None), BODY]
    span_kids, p_kids = [0], [1]
    if extra_next_line:
        runs.append((2, 'Next line words', 72, 300, None))
        span_kids = [0, 2]
    if p_next_line:
        runs.append((2, 'Next line words', 72, 300, None))
        p_kids = [1, 2]
    span = ('el', ('StyleSpan', 1, span_kids, styl or {}))
    tree = [('P', 1, [span, *p_kids], p or {}), ('P', 1, [9])]
    return book(str(tmp_path / f'{name}.pdf'), [runs], tree, rolemap=rolemap or {'StyleSpan': 'Span'})


def check_whole(out, src, body_text='Body text of the page.'):
    """69a's invariants on the finished PDF: every glyph of the line is an artifact, the element is gone from its parent and
    from the ParentTree, the body is untouched, the page's text is unchanged."""
    with pdfplumber.open(out) as p, pdfplumber.open(src) as q:
        cs = p.pages[0].chars
        assert ''.join(c['text'] for c in cs) == ''.join(c['text'] for c in q.pages[0].chars)  # the text is the same
        line = [c for c in cs if c['top'] > 700 or c['top'] < 70]
        assert line and all(c.get('tag') == 'Artifact' for c in line if c['text'].strip())
        assert ''.join(c['text'] for c in cs if c.get('mcid') is not None) == body_text
    with pikepdf.open(out) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        assert [str(k.S) for k in doc.K] == ['/P'] and list(doc.K[0].K) == [9]  # only the body's P is left, unchanged
        arr = pdf.Root.StructTreeRoot.ParentTree.Nums[1]
        assert [i for i, x in enumerate(arr) if isinstance(x, pikepdf.Dictionary)] == [
            9
        ]  # no index entry points at the gone tags


def test_a_foot_split_into_a_styled_span_and_a_letter_is_hidden_whole(tmp_path, monkeypatch):
    src = appendix(tmp_path, 'a')
    log, out = apply(tmp_path, src, [FOOT], monkeypatch)
    check_whole(out, src)
    assert log['band_lines_closed'] == [{'page': 1, 'rules': [1], 'text': '162 APPENDIX I', 'element': 'P', 'runs': 2}]
    (b,) = log['band_rules']
    assert b['hidden'] == {'1': 1} and not b['left'] and not [d for d in log['deferred'] if '(rule 1)' in d['what']]


def test_a_head_whose_tag_holds_a_space_run_is_hidden_whole(tmp_path, monkeypatch):
    """translation's shape: a role-mapped /RHR (to P) with three runs, the words, one space (/Lang only) and the number."""
    runs = [(0, 'Introduction', 72, 760, None), (1, ' ', 140, 760, {'Lang': 'en'}), (2, '3', 146, 760, None), BODY]
    src = book(str(tmp_path / 'b.pdf'), [runs], [('RHR', 1, [0, 1, 2]), ('P', 1, [9])], rolemap={'RHR': 'P'})
    log, out = apply(tmp_path, src, [HEAD], monkeypatch)
    check_whole(out, src)
    assert log['band_rules'][0]['hidden'] == {'1': 1}


def test_a_styled_span_with_a_run_on_the_next_line_is_refused_whole_and_counted(tmp_path, monkeypatch):
    src = appendix(tmp_path, 'c', extra_next_line=True)
    log, out = apply(tmp_path, src, [FOOT], monkeypatch)
    assert artifacts(out) == 0 and not log.get('band_lines_closed')  # never half hidden
    (b,) = log['band_rules']
    assert len(b['left']) == 1 and 'also holds text off the line' in b['left'][0]['why']
    assert [d['rule'] for d in log['deferred'] if 'left visible' in d['what']] == [1]


def test_a_half_target_is_closed_to_the_whole_foot(tmp_path, monkeypatch):
    """buddhist's own path: the single-run pass takes "162 APPENDIX" (the StyleSpan), the line pass can't take the P; the
    plan closes the line to the P, so no half is ever hidden."""
    src = appendix(tmp_path, 'h')
    log, out = apply(tmp_path, src, [dict(FOOT, regex=r'\d+ APPENDIX( I)?')], monkeypatch)
    check_whole(out, src)
    assert [x['element'] for x in log['band_lines_closed']] == ['P']


def test_a_head_with_a_number_rule_and_a_words_rule_is_closed_under_both(tmp_path, monkeypatch):
    """teika's shape: a publisher's running-head tag (role-mapped to P) holding a Span with the number and the words directly.
    The number rule takes the Span; the words rule can't take a tag that holds the number too. The line is closed, and each
    run is hidden under the rule that matched it."""
    runs = [(0, '216', 72, 760, None), (1, ' Notes to Pages 15-23', 92, 760, None), BODY]
    src = book(
        str(tmp_path / 'k.pdf'),
        [runs],
        [('RHV', 1, [('el', ('Span', 1, [0], {})), 1]), ('P', 1, [9])],
        rolemap={'RHV': 'P'},
    )
    rules = [
        dict(HEAD, label='running head, Notes', regex=r'(\d+ )?Notes to Pages \d+[–-]\d+( \d+)?'),
        dict(HEAD, label='page number', regex=r'\d+'),
    ]
    log, out = apply(tmp_path, src, rules, monkeypatch)
    check_whole(out, src)
    assert [(x['rules'], x['element'], x['runs']) for x in log['band_lines_closed']] == [([1, 2], 'P', 2)]
    assert [b['hidden'] for b in log['band_rules']] == [{'1': 1}, {'1': 1}] and not [
        d for d in log['deferred'] if '(rule' in d['what']
    ]
    assert sorted(x for x in log['applied'] if x.startswith('artifact')) == [
        'artifact: "page number"',
        'artifact: "running head, Notes"',
    ]


def test_a_withdrawn_number_is_noted_and_the_line_counted_once(tmp_path, monkeypatch):
    """The same two rules, with the running-head tag also holding a run on another line, read before the head: no closure, and
    the head stands in the middle of its tag (147b), so the number's target is withdrawn (all or none), and the line is counted
    once, under the words rule that could not hide its part."""
    runs = [
        (0, '216', 72, 760, None),
        (1, ' Notes to Pages 15-23', 92, 760, None),
        (2, 'Next line words', 72, 300, None),
        (3, 'Note text in the band', 72, 735, None),
        BODY,
    ]
    src = book(
        str(tmp_path / 'm.pdf'),
        [runs],
        [('RHV', 1, [2, ('el', ('Span', 1, [0], {})), 1]), ('P', 1, [3]), ('P', 1, [9])],
        rolemap={'RHV': 'P'},
    )
    rules = [
        dict(HEAD, label='running head, Notes', regex=r'Notes to Pages \d+[–-]\d+'),
        dict(HEAD, label='page number', regex=r'\d+'),
    ]
    log, out = apply(tmp_path, src, rules, monkeypatch)
    b1, b2 = log['band_rules']
    assert artifacts(out) == 0 and not log.get('band_lines_closed')
    assert (
        len(b1['left']) == 1 and b2['part'] == [{'page': 1, 'state': 'withdrawn', 'rules': [1]}] and not b2['left']
    ), (b1, b2)
    assert [d['rule'] for d in log['deferred'] if '(rule' in d['what']] == [1]


def test_a_half_target_that_cant_be_closed_is_withdrawn(tmp_path, monkeypatch):
    """All or none: the same, with the P also holding a run on another line: the StyleSpan's half target is withdrawn."""
    src = appendix(tmp_path, 'i', p_next_line=True)
    log, out = apply(tmp_path, src, [dict(FOOT, regex=r'\d+ APPENDIX( I)?')], monkeypatch)
    assert artifacts(out) == 0
    (b,) = log['band_rules']
    assert any('whole line stays visible' in x['why'] for x in b['left']), b['left']


def test_closure_refuses_alternate_text_and_structure(tmp_path, monkeypatch):
    for name, kw, why in (
        ('d1', {'styl': {'ActualText': '162 Appendix one'}}, 'spoken or alternate text'),
        ('d2', {'p': {'Alt': 'foot'}}, 'spoken or alternate text'),
        ('d3', {'rolemap': {'StyleSpan': 'Link'}}, 'not plain text'),
        ('d4', {'rolemap': {'StyleSpan': 'TOCI'}}, 'not plain text'),
    ):
        src = appendix(tmp_path, name, **kw)
        log, out = apply(tmp_path, src, [FOOT], monkeypatch, name=name + '-out')
        assert artifacts(out) == 0, name
        (b,) = log['band_rules']
        assert len(b['left']) == 1 and why in b['left'][0]['why'], (name, b['left'])


def with_ids(src, tmp_path, name, fn=None):
    """The fixture with an IDTree naming every tag that has an /ID (as InDesign writes one for every tag); fn(pdf, doc) may
    add a reference to the foot's P."""
    out = str(tmp_path / f'{name}-ids.pdf')
    with pikepdf.open(src) as pdf:
        st = pdf.Root.StructTreeRoot
        doc = st.K[0]
        found = []

        def walk(n):
            for k in n.K:
                if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                    if '/ID' in k:
                        found.append(k)
                    walk(k)

        walk(doc)
        st.IDTree = pikepdf.Dictionary(
            Names=pikepdf.Array([x for e in sorted(found, key=lambda e: bytes(e.ID)) for x in (e.ID, e)])
        )
        if fn:
            fn(pdf, doc)
        pdf.save(out)
    return out


def test_tags_with_ids_are_closed_and_leave_the_idtree(tmp_path, monkeypatch):
    """buddhist's tags all carry an /ID in the IDTree: an /ID alone is no reference. The line is closed, and the IDTree no longer
    names the gone tags (the index cleanup at the end of the run)."""

    def indirect_kids(pdf, doc):
        doc.K = pdf.make_indirect(doc.K)
        doc.K[0].K = pdf.make_indirect(doc.K[0].K)

    for name, fn in (
        ('n', None),
        ('n2', indirect_kids),
    ):  # n2: children held as their own array objects are no reference
        src = with_ids(appendix(tmp_path, name, styl={'ID': 'span-1'}, p={'ID': 'p-1'}), tmp_path, name, fn)
        log, out = apply(tmp_path, src, [FOOT], monkeypatch, name=name + '-out')
        check_whole(out, src)
        with pikepdf.open(out) as pdf:
            nm = pdf.Root.StructTreeRoot.IDTree.get('/Names') or []
            assert not {bytes(nm[j]) for j in range(0, len(nm), 2)} & {b'span-1', b'p-1'}, name


def test_a_tag_named_as_a_header_or_pointed_to_is_refused(tmp_path, monkeypatch):
    def headers(pdf, doc):
        doc.K[1].A = pikepdf.Dictionary(O=pikepdf.Name.Table, Headers=pikepdf.Array([pikepdf.String('p-1')]))

    def ref(pdf, doc):
        doc.K[1].Ref = pikepdf.Array([doc.K[0]])

    for name, fn, why in (
        ('o1', headers, 'a table names its tag as a header'),
        ('o2', ref, 'another part of the PDF points to its tag'),
    ):
        src = with_ids(appendix(tmp_path, name, p={'ID': 'p-1'}), tmp_path, name, fn)
        log, out = apply(tmp_path, src, [FOOT], monkeypatch, name=name + '-out')
        assert artifacts(out) == 0, name
        assert why in log['band_rules'][0]['left'][0]['why'], (name, log['band_rules'][0]['left'])


def test_a_space_run_with_its_own_spoken_text_is_refused(tmp_path, monkeypatch):
    runs = [
        (0, 'Introduction', 72, 760, None),
        (1, ' ', 140, 760, {'ActualText': 'and'}),
        (2, '3', 146, 760, None),
        BODY,
    ]
    src = book(str(tmp_path / 'e.pdf'), [runs], [('RHR', 1, [0, 1, 2]), ('P', 1, [9])], rolemap={'RHR': 'P'})
    log, out = apply(tmp_path, src, [HEAD], monkeypatch)
    assert artifacts(out) == 0
    assert 'its own spoken or alternate text' in log['band_rules'][0]['left'][0]['why']


def test_a_tag_that_holds_a_number_and_body_words_is_a_body_line(tmp_path, monkeypatch):
    """A page-number rule meets "12" whose tag also holds the body words beside it on the line: never hidden, listed with the
    line guard's, not counted."""
    src = book(
        str(tmp_path / 'f.pdf'),
        [[(0, '12', 72, 760, None), (1, 'Body words beside it', 120, 760, None), BODY]],
        [('P', 1, [0, 1]), ('P', 1, [9])],
    )
    log, out = apply(
        tmp_path, src, [{'label': 'page numbers', 'regex': r'\d+', 'band': 'top', 'pages': [1, 1]}], monkeypatch
    )
    assert artifacts(out) == 0 and [g['index'] for g in log['text_rule_guard']] == [1]
    assert not [d for d in log['deferred'] if '(rule 1)' in d['what']]


def test_a_whole_line_head_still_hides_as_before(tmp_path, monkeypatch):
    """Existing forms keep working: one run, and a head split into runs of one tag (survey 5)."""
    src = book(
        str(tmp_path / 'g.pdf'),
        [[(0, 'Introduction', 72, 760, None), (1, '3', 146, 760, None), BODY]],
        [('P', 1, [0, 1]), ('P', 1, [9])],
    )
    log, out = apply(tmp_path, src, [HEAD], monkeypatch)
    check_whole(out, src)
    assert not log.get('band_lines_closed')  # the existing path, no closure needed


def test_a_ref_held_in_the_same_array_object_as_a_parents_children_is_refused(tmp_path, monkeypatch):
    """131r L2: the foot's P is the only child of a Div whose /K is its own array object, and a body tag's /Ref holds that same
    array. The array is the Div's children and a reference at once: the P is pointed to, so the line is not closed."""

    def shared(pdf, doc):
        foot = doc.K[0]
        arr = pdf.make_indirect(pikepdf.Array([foot]))
        div = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Div, P=doc, K=arr))
        foot.P = div
        ks = list(doc.K)
        ks[0] = div
        doc.K = pikepdf.Array(ks)
        doc.K[1].Ref = arr

    src = with_ids(appendix(tmp_path, 'q'), tmp_path, 'q', shared)
    log, out = apply(tmp_path, src, [FOOT], monkeypatch)
    assert artifacts(out) == 0 and not log.get('band_lines_closed')
    assert 'another part of the PDF points to its tag' in log['band_rules'][0]['left'][0]['why'], log['band_rules'][0][
        'left'
    ]


def report(tmp_path, rules, log, checks=None, deferrals=None, order=None, digest=None, dropped=(), run=None):
    """(review.md, record.json) of a made-up two-page run with this executor log, and these verify findings and AI deferrals.
    order, digest, run: more of the work order, of the audit's digest and of run.json; dropped: what the reply's validation left out."""
    ad = tmp_path / 'audit'
    ad.mkdir()
    rd = tmp_path / 'run'
    rd.mkdir()
    dg = {
        'source': {'file': 'b.pdf', 'sha256': '0' * 64, 'pages': 2},
        'document': {'title': 'T', 'lang': 'en'},
        'figures': [],
        'headings': [],
        'styles': [],
        'page_map': ['1|1|hi', '2|2|hi'],
        'tables': [],
        'lists': [],
        **(digest or {}),
    }
    log = {'applied': [], 'rejected': [], 'failed': [], 'deferred': [], 'ok': {}, **log}
    ver = {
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
        'figures': {'count': 0, 'generic_or_empty': 0},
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
        **(checks or {}),
    }
    (ad / 'digest.json').write_text(json.dumps(dg), encoding='utf-8')
    (rd / 'workorder.json').write_text(
        json.dumps(
            {
                'schema': 'workorder/0.2',
                'document': {'title': 'T', 'lang': 'en'},
                'artifacts': {'text_rules': rules},
                **({'deferrals': deferrals} if deferrals else {}),
                **(order or {}),
            }
        ),
        encoding='utf-8',
    )
    (rd / 'run.json').write_text(
        json.dumps({'model': 'test', 'prompt': 'workorder_v17.md', **(run or {})}), encoding='utf-8'
    )
    (rd / 'validation.json').write_text(json.dumps({'dropped': list(dropped)}), encoding='utf-8')
    (rd / 'b.pdf.log.json').write_text(json.dumps(log), encoding='utf-8')
    (rd / 'b.pdf.verify.json').write_text(json.dumps(ver), encoding='utf-8')
    (rd / 'b.pdf').write_bytes(b'%PDF-1.7\n')
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'report.py'), str(rd), str(ad), '--keep'],
        check=True,
        capture_output=True,
        text=True,
    )
    return (rd / 'review.md').read_text(encoding='utf-8'), json.loads((rd / 'record.json').read_text(encoding='utf-8'))


def test_review_md_names_a_withdrawn_part_once(tmp_path):
    """131r L1: the withdrawn "its part" line reads "Kept its part of N lines visible, with the whole line, on PDF …"."""
    rules = [
        dict(HEAD, label='running head, Notes', regex=r'Notes to Pages \d+', pages=[1, 2]),
        dict(HEAD, label='page number', regex=r'\d+', pages=[1, 2]),
    ]
    left = [
        {
            'page': p,
            'text': f'{p} Notes to Pages 1',
            'why': 'part of the line is in another tag (no element owns part of the line)',
        }
        for p in (1, 2)
    ]
    md, _rec = report(
        tmp_path,
        rules,
        {
            'band_rules': [
                {
                    'rule': 1,
                    'label': 'running head, Notes',
                    'band': 'top',
                    'pages': [1, 2],
                    'hidden': {},
                    'already': {},
                    'part': [],
                    'left': left,
                    'nothing': [],
                    'visible_in_band': [],
                },
                {
                    'rule': 2,
                    'label': 'page number',
                    'band': 'top',
                    'pages': [1, 2],
                    'hidden': {},
                    'already': {},
                    'left': [],
                    'nothing': [],
                    'visible_in_band': [],
                    'part': [{'page': p, 'state': 'withdrawn', 'rules': [1]} for p in (1, 2)],
                },
            ]
        },
    )
    assert (
        '  - Kept its part of 2 lines visible, with the whole line, on PDF 1–2; the rest of each line stays visible under rule 1, '
        in md
    ), md


def test_review_md_tells_a_line_hidden_whole_from_one_taken_out_of_a_shared_tag(tmp_path):
    """147b, 149r section 5: a line is in one of the two lists only; one that was part of a heading is named with its page."""
    closed = [{'page': 1, 'rules': [1], 'text': 'Introduction 1', 'element': 'P', 'runs': 2}]
    released = [
        {
            'page': 2,
            'rules': [1],
            'text': 'Introduction 2',
            'band': 'top',
            'elements': ['H1'],
            'runs': 2,
            'heading': True,
        },
        {
            'page': 1,
            'rules': [1],
            'text': 'Preface 1',
            'band': 'top',
            'elements': ['H2'],
            'runs': 2,
            'heading': True,
            'heading_removed': True,
        },
    ]
    md, rec = report(
        tmp_path,
        [dict(HEAD, pages=[1, 2])],
        {
            'band_lines_closed': closed,
            'band_lines_released': released,
            'band_rules': [
                {
                    'rule': 1,
                    'label': 'running head',
                    'band': 'top',
                    'pages': [1, 2],
                    'hidden': {'1': 1, '2': 1},
                    'already': {},
                    'part': [],
                    'left': [],
                    'nothing': [],
                    'visible_in_band': [],
                }
            ],
        },
    )
    assert rec['apply']['band_lines_closed'] == closed and rec['apply']['band_lines_released'] == released
    assert '  - Of these, 1 line on PDF 1 was hidden whole: ' in md and md.count('hidden whole') == 1
    assert (
        '  - Of these, 2 lines on PDF 1–2 were taken out of a tag shared with other text. Only the line left the tag; '
        in md
    )
    assert (
        '  - 1 of the lines taken out of a shared tag was part of a heading (not counted; ' in md
        and 'kept all its words): PDF 2 "Introduction 2".' in md
    )
    assert (
        '  - 1 of the lines taken out of a shared tag was in a heading that held only running heads or page numbers, so the heading was removed too (not counted): PDF 1 "Preface 1".'
        in md
    )


def five(tmp_path, monkeypatch, name, line, rules):
    """Five pages whose one tag holds line(i) and a body line below or above the band: (hidden, counted lines, uncounted runs)."""
    rows = [line(i) for i in range(5)]
    src = book(
        str(tmp_path / f'{name}.pdf'),
        [r + [(8, 'More of the same paragraph.', 72, 650, None), BODY] for r in rows],
        [('P', i + 1, [x[0] for x in r] + [8]) for i, r in enumerate(rows)] + [('P', i + 1, [9]) for i in range(5)],
    )
    log, _out = apply(
        tmp_path, src, [dict(r, pages=[1, 5], type='Pagination') for r in rules], monkeypatch, f'{name}_out'
    )
    left = sum(len(b['left']) for b in log['band_rules'])
    assert len([d for d in log['deferred'] if 'left visible' in d['what']]) == bool(left), log['deferred']
    return sum(sum(b['hidden'].values()) for b in log['band_rules']), left, len(log['text_rule_guard'])


def test_only_a_note_number_on_a_body_line_stops_being_counted(tmp_path, monkeypatch):
    """#227 (172r item 3): a rule matched part of a line whose tag also holds text outside the band. A head or a page number
    stays counted, on a whole line or not; a body line's note number is listed and not counted."""
    top, foot = (
        {'label': 'page numbers', 'regex': r'\d+', 'band': 'top'},
        {'label': 'page numbers', 'regex': r'\d+', 'band': 'bottom'},
    )
    head = {'label': 'head', 'regex': 'The Old Town', 'band': 'top'}
    both = lambda i: [(0, 'The Old Town', 72, 760, None), (1, str(11 + i), 500, 760, None)]  # noqa: E731
    beside = (0, 'the last line of the page text.', 72, 40, None)
    for name, line, rules, want in (
        ('number', both, [top], (0, 5, 0)),  # its head matched by no rule
        ('head', both, [head], (0, 5, 0)),
        ('beside', lambda i: [beside, (1, str(11 + i), 500, 40, None)], [foot], (0, 5, 0)),
        ('digits', lambda i: [beside, (1, '1', 500, 40, None), (2, str(1 + i), 505.6, 40, None)], [foot], (0, 5, 0)),
        ('alone', lambda i: [(1, str(11 + i), 300, 40, None)], [foot], (0, 5, 0)),
        ('note', lambda i: [beside, (1, str(31 + 7 * i), 215, 44, None)], [foot], (0, 0, 5)),
        (
            'note_digits',
            lambda i: [beside, (1, '3', 215, 44, None), (2, str(1 + i), 220.6, 44, None)],
            [foot],
            (0, 0, 10),
        ),
        ('both_rules', both, [top, head], (10, 0, 0)),
    ):
        assert five(tmp_path, monkeypatch, name, line, rules) == want, name


def test_a_line_close_to_the_text_is_counted_only_for_a_number_that_fits_the_pages_nearby(tmp_path, monkeypatch):
    """175r finding 1: the last line stands no farther from the text than any other line, so only its number can tell a page
    number from a note number. Five pages; line(i) gives page i's last line and whether its number has a tag of its own."""
    text = [(20 + j, f'Body line number {chr(97 + j)} of the page.', 72, 54 + 14 * j, None) for j in range(8)]
    last = (0, 'the last line of the page text', 72, 40, None)
    number = lambda i, x=500, y=40: (1, str(11 + i), x, y, None)  # noqa: E731
    beside, raised = lambda i: ([last, number(i)], False), lambda i: ([last, number(i, 206, 44)], False)  # noqa: E731
    alone = lambda i: ([number(i, 300, 20)], True)  # noqa: E731
    for name, line, want in (  # hidden, counted, listed only
        ('page numbers beside the text', beside, (0, 5, 0)),
        ('raised note numbers', raised, (0, 0, 5)),
        ('years', lambda i: ([last, (1, str(1907 + 7 * i), 500, 40, None)], False), (0, 0, 5)),
        ('one page number beside the text', lambda i: beside(i) if i == 2 else alone(i), (4, 1, 0)),
        ('a note number equal to the page number', lambda i: raised(i) if i == 2 else alone(i), (4, 0, 1)),
        ('a number in the text among raised notes', lambda i: beside(i) if i == 2 else raised(i), (0, 0, 5)),
        (
            'only one numbered page nearby',
            lambda i: beside(i) if i == 2 else alone(i) if i == 1 else ([last, (1, 'and', 500, 40, None)], False),
            (1, 0, 1),
        ),
    ):
        rows, tree = [], []
        for i in range(5):
            runs, own = line(i)
            rows.append(runs + text)
            body = [r[0] for r in runs + text]
            if own:
                tree.append(('P', i + 1, [1]))
                body.remove(1)
            tree.append(('P', i + 1, body))
        src = book(str(tmp_path / f'{name}.pdf'), rows, tree)
        log, _out = apply(
            tmp_path,
            src,
            [{'label': 'page numbers', 'regex': r'\d+', 'band': 'bottom', 'pages': [1, 5], 'type': 'Pagination'}],
            monkeypatch,
            name + ' out',
        )
        (b,) = log['band_rules']
        assert (sum(b['hidden'].values()), len(b['left']), len(log['text_rule_guard'])) == want, name


def test_a_number_that_doesnt_fit_the_pages_nearby_is_listed_even_apart_from_the_text(tmp_path, monkeypatch):
    """177r finding 1: a table's first line stands apart from the text too. When the matched run is a number and the page numbers
    matched nearby show that it is no page number, the line is listed and not counted. Page 3 of five has the line; its tag also
    holds the text below it."""
    number = lambda *pages: {
        'label': 'page numbers',
        'regex': r'\d+',
        'band': 'top',
        'pages': [*pages],
        'type': 'Pagination',
    }  # noqa: E731
    head = {'label': 'head', 'regex': 'The Old Town', 'band': 'top', 'pages': [3, 3], 'type': 'Pagination'}
    town = lambda n: [(0, 'The Old Town', 72, 760, None), (1, n, 500, 760, None)]  # noqa: E731
    for name, line, others, rules, want in (  # hidden, counted, listed only
        (
            'a table line',
            [(0, 'TABLE', 72, 760, None), (1, '8', 110, 760, None)],
            (1, 2, 4, 5),
            [number(1, 5)],
            (4, 0, 1),
        ),
        (
            'a row of totals',
            [(0, 'Total', 72, 760, None), (1, '88', 300, 760, None), (2, '412', 400, 760, None)],
            (1, 2, 4, 5),
            [number(1, 5)],
            (4, 0, 2),
        ),
        ('a misread page number', town('71'), (1, 2, 4, 5), [number(1, 5)], (4, 0, 1)),
        ('the page number', town('13'), (1, 2, 4, 5), [number(1, 5)], (4, 1, 0)),
        ('one numbered page nearby', town('71'), (2,), [number(1, 5)], (1, 1, 0)),
        ('a rule for the words', town('71'), (1, 2, 4, 5), [number(1, 2), head, number(4, 5)], (4, 1, 0)),
    ):
        rows, tree = [], []
        for p in range(1, 6):
            runs = line if p == 3 else [(0, str(10 + p) if p in others else 'Other words', 500, 760, None)]
            rows.append(runs + [(8, 'The text below it.', 72, 650, None), BODY])
            own = [r[0] for r in runs]
            tree += [
                ('P', p, own + [8]) if p == 3 else ('P', p, own),
                *([] if p == 3 else [('P', p, [8])]),
                ('P', p, [9]),
            ]
        src = book(str(tmp_path / f'{name}.pdf'), rows, tree)
        log, out = apply(tmp_path, src, rules, monkeypatch, name + ' out')
        assert not log['failed'] and artifacts(out, 3) == 0
        assert (
            sum(sum(b['hidden'].values()) for b in log['band_rules']),
            sum(len(b['left']) for b in log['band_rules']),
            len(log['text_rule_guard']),
        ) == want, name
        assert bool(log['rejected']) == bool(want[1]), name  # a line only listed is no refusal either


def test_a_head_with_a_misread_page_number_is_still_found_by_verify(tmp_path, monkeypatch):
    """The other side of 177r finding 1: no rule takes the head's words, and page 6's number is misread. The number rule no longer counts
    page 6, as it never counted the others, and verify.py finds the head there because it comes back on ten pages."""
    rows, tree = [], []
    for p in range(1, 11):
        rows.append(
            [
                (0, 'The Old Town of the Hills', 72, 760, None),
                (1, '71' if p == 6 else str(10 + p), 500, 760, None),
                *((j, f'Body text number {j} of page {p}.', 72, 800 - 100 * j, None) for j in (2, 3, 4)),
            ]
        )
        tree += [('P', p, [0, 1, 2, 3, 4])] if p == 6 else [('P', p, [0]), ('P', p, [1]), ('P', p, [2, 3, 4])]
    src = book(str(tmp_path / 'misread.pdf'), rows, tree)
    log, out = apply(
        tmp_path,
        src,
        [{'label': 'page numbers', 'regex': r'\d+', 'band': 'top', 'pages': [1, 10], 'type': 'Pagination'}],
        monkeypatch,
    )
    (b,) = log['band_rules']
    assert (
        not log['failed']
        and not b['left']
        and not b['hidden']
        and (6, '71') in [(g['page'], g['text']) for g in log['text_rule_guard']]
    )
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), src, str(out)], check=True, capture_output=True, cwd=PIPE
    )
    found = json.loads((tmp_path / 'out.pdf.verify.json').read_text(encoding='utf-8'))['structure_rules']['heads']
    assert 6 in [h['page'] for h in found], found


def test_review_md_lists_a_body_line_once_whatever_its_number_of_runs(tmp_path):
    rows = [{'page': 1, 'rule': 'page number', 'index': 1, 'text': t, 'line': '"as noted there."24'} for t in '24'] + [
        {'page': 2, 'rule': 'page number', 'index': 1, 'text': '6', 'line': '"and here."6'}
    ]
    md, rec = report(tmp_path, [dict(HEAD, pages=[1, 2])], {'text_rule_guard': rows})
    assert 'Left Visible (2)' in md and 'rule 1, "page number" matched "2", "4" on the line' in md
    assert rec['apply']['text_rule_guard'] == rows
