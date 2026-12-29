"""Tests for #223 round 20 items 6 & 7:
- Item 6: band text rules matching a running head split across multiple tagged runs on one visual line,
  never hiding part of a line (partial match or extra text on the same line hides nothing), and recording
  `pages` + plain wording when a rule hides nothing.
- Item 7: digest `pdfua_check` sent to the AI counts only model-actionable rules and describes executor/person
  rules in `other_failed_rules`; `review.md` lists PDF/UA-only rules before and after (including fixed ones).
"""

import contextlib, io, json, os, runpy, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pikepdf

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _make_split_rh_pdf(path, multi_tag=False, extra_on_line=False):
    """Build a tiny 1-page tagged PDF with a running head in the top band (y=755 -> top ~37pt):
      - MCID 0: 'In Conclusion' at x=72
      - MCID 1: '169' at x=420
      - Optional MCID 2 (if extra_on_line): 'Body text' at x=250 on the SAME visual line (y=755)
      - Body paragraph at y=600: 'Main body paragraph.'
    When multi_tag=False, one /P tag owns both MCID 0 and MCID 1 (dakine pattern).
    When multi_tag=True, two separate /P tags own MCID 0 and MCID 1 (sample-t34 pattern)."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    lines = [
        '/P <</MCID 0>> BDC BT /F1 10 Tf 72 755 Td (In Conclusion) Tj ET EMC',
        '/P <</MCID 1>> BDC BT /F1 10 Tf 420 755 Td (169) Tj ET EMC',
    ]
    if extra_on_line:
        lines.append('/P <</MCID 2>> BDC BT /F1 10 Tf 250 755 Td (Body text) Tj ET EMC')
        body_mcid = 3
    else:
        body_mcid = 2
    lines.append(f'/P <</MCID {body_mcid}>> BDC BT /F1 11 Tf 72 600 Td (Main body paragraph.) Tj ET EMC')
    page = pdf.add_blank_page(page_size=(612, 792))
    page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    page.obj.Contents = pdf.make_stream(('\n'.join(lines) + '\n').encode('latin-1'))
    page.obj.StructParents = 0
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )
    kids = []
    pt = []
    if multi_tag:
        p0 = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page.obj, K=pikepdf.Array([0]))
        )
        p1 = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page.obj, K=pikepdf.Array([1]))
        )
        kids += [p0, p1]
        pt += [p0, p1]
    else:
        p01 = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page.obj, K=pikepdf.Array([0, 1])
            )
        )
        kids.append(p01)
        pt += [p01, p01]
    if extra_on_line:
        p2 = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page.obj, K=pikepdf.Array([2]))
        )
        kids.append(p2)
        pt.append(p2)
    pb = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page.obj, K=pikepdf.Array([body_mcid])
        )
    )
    kids.append(pb)
    pt.append(pb)
    doc.K = pikepdf.Array(kids)
    st.K = pikepdf.Array([doc])
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array([0, pdf.make_indirect(pikepdf.Array(pt))]))
    st.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Split RH test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path


def _run_apply(src, wo_dict, out_pdf, monkeypatch):
    wo_path = str(out_pdf) + '.wo.json'
    with open(wo_path, 'w', encoding='utf-8') as f:
        json.dump(wo_dict, f)
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', src, wo_path, str(out_pdf)])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    with open(str(out_pdf) + '.log.json', encoding='utf-8') as f:
        return json.load(f)


def _artifact_count(pdf_path):
    with pikepdf.open(pdf_path) as p:
        ops = pikepdf.parse_content_stream(p.pages[0])
        return sum(1 for a, o in ops if str(o) == 'BDC' and a and str(a[0]) == '/Artifact')


def test_split_line_running_head_hides_all_runs_single_and_multi_tag(tmp_path, monkeypatch):
    """Survey 5 / item 6: a band rule matching 'In Conclusion \\d+' hides both MCIDs on the visual line."""
    wo = {
        'schema': 'workorder/0.2',
        'artifacts': {
            'text_rules': [
                {
                    'label': 'In Conclusion',
                    'regex': r'In Conclusion \d+',
                    'band': 'top',
                    'pages': [1, 1],
                    'type': 'Pagination',
                    'subtype': 'Header',
                }
            ]
        },
    }
    for multi in (False, True):
        src = _make_split_rh_pdf(str(tmp_path / f'src_{multi}.pdf'), multi_tag=multi, extra_on_line=False)
        out = tmp_path / f'out_{multi}.pdf'
        log = _run_apply(src, wo, out, monkeypatch)
        assert not [d for d in log.get('deferred') or [] if 'In Conclusion' in (d.get('what') or '')]
        assert _artifact_count(out) == 2
        with pikepdf.open(out) as p:
            assert len(p.Root.StructTreeRoot.K[0].K) == 1  # only the body paragraph remains


def test_split_line_with_extra_text_on_same_line_hides_nothing_and_records_pages(tmp_path, monkeypatch):
    """Item 6 safety guard + Item 5 pages/wording: partial line match hides NOTHING; deferral carries pages + plain wording."""
    wo = {
        'schema': 'workorder/0.2',
        'artifacts': {
            'text_rules': [
                {
                    'label': 'In Conclusion',
                    'regex': r'In Conclusion \d+',
                    'band': 'top',
                    'pages': [1, 1],
                    'type': 'Pagination',
                    'subtype': 'Header',
                }
            ]
        },
    }
    src = _make_split_rh_pdf(str(tmp_path / 'partial.pdf'), multi_tag=True, extra_on_line=True)
    out = tmp_path / 'out_partial.pdf'
    log = _run_apply(src, wo, out, monkeypatch)
    assert _artifact_count(out) == 0  # nothing hidden on the line
    defs = [d for d in log.get('deferred') or [] if 'In Conclusion' in (d.get('what') or '')]
    assert len(defs) == 1  # 70c A-report: the rule's own result, by its 1-based number
    assert defs[0]['what'] == 'running head "In Conclusion" (rule 1) hid nothing on PDF 1'
    assert defs[0].get('pages') == [1] and defs[0]['rule'] == 1
    (b,) = log['band_rules']
    assert b['rule'] == 1 and not b['hidden'] and not b['left'] and b['visible_in_band'] == [1]


def _shared_tag(tmp_path, order, monkeypatch):
    """The split running head's /P (MCIDs 0 and 1) also owns the body run (MCID 2), its runs read in this order."""
    src = _make_split_rh_pdf(str(tmp_path / 'shared_tag.pdf'), multi_tag=False, extra_on_line=False)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        st = pdf.Root.StructTreeRoot
        doc = st.K[0]
        p01 = doc.K[0]
        p01.K = pikepdf.Array(order)
        doc.K = pikepdf.Array([p01])
        st.ParentTree.Nums[1] = pdf.make_indirect(pikepdf.Array([p01, p01, p01]))
        pdf.save(src)
    wo = {
        'schema': 'workorder/0.2',
        'artifacts': {
            'text_rules': [
                {
                    'label': 'In Conclusion',
                    'regex': r'In Conclusion \d+',
                    'band': 'top',
                    'pages': [1, 1],
                    'type': 'Pagination',
                    'subtype': 'Header',
                }
            ]
        },
    }
    out = tmp_path / 'out_shared.pdf'
    return _run_apply(src, wo, out, monkeypatch), out


def test_split_line_tag_also_owning_body_run_hides_nothing(tmp_path, monkeypatch):
    """L3: all or nothing per line — a split running head read after body text of its own tag stays, all of it."""
    log, out = _shared_tag(tmp_path, [2, 0, 1], monkeypatch)
    assert _artifact_count(out) == 0
    with pikepdf.open(out) as p:
        assert len(p.Root.StructTreeRoot.K[0].K) == 1
    defs = [d for d in log.get('deferred') or [] if 'In Conclusion' in (d.get('what') or '')]
    assert len(defs) == 1 and defs[0].get('pages') == [1]


def test_split_line_first_in_a_tag_with_body_text_leaves_it(tmp_path, monkeypatch):
    """147b: the same head read before the body text of its tag is hidden, both runs, and the tag keeps the body text."""
    log, out = _shared_tag(tmp_path, [0, 1, 2], monkeypatch)
    assert _artifact_count(out) == 2 and not [
        d for d in log.get('deferred') or [] if 'In Conclusion' in (d.get('what') or '')
    ]
    with pikepdf.open(out) as p:
        (tag,) = p.Root.StructTreeRoot.K[0].K
        assert [int(k) for k in tag.K] == [2]


def test_running_head_label_strips_redundant_prefix(tmp_path, monkeypatch):
    """L2: strip a leading 'running head' (and ':', ',' or '-') before quoting; drop quotes when nothing is left."""
    src = _make_split_rh_pdf(str(tmp_path / 'rh_lbl.pdf'), multi_tag=True, extra_on_line=True)
    wo = {
        'schema': 'workorder/0.2',
        'artifacts': {
            'text_rules': [
                {
                    'label': 'running head, acknowledgments',
                    'regex': r'Acknowledgments \d+',
                    'band': 'top',
                    'pages': [1, 1],
                    'type': 'Pagination',
                    'subtype': 'Header',
                },
                {
                    'label': 'running head',
                    'regex': r'No Match \d+',
                    'band': 'top',
                    'pages': [1, 1],
                    'type': 'Pagination',
                    'subtype': 'Header',
                },
            ]
        },
    }
    out = tmp_path / 'out_rh_lbl.pdf'
    log = _run_apply(src, wo, out, monkeypatch)
    whats = [d['what'] for d in log.get('deferred') or []]
    assert 'running head "acknowledgments" (rule 1) hid nothing on PDF 1' in whats, whats
    assert 'running head "running head" (rule 2) hid nothing on PDF 1' in whats, (
        whats
    )  # nothing left once the prefix goes: the label as given


def test_decide_pdfua_check_counts_only_model_rules_and_notes_others(tmp_path):
    """Item 7: pdfua_check sent to the model has failed_rules=len(model_rules) + other_failed_rules for executor/person rules."""
    ad = tmp_path / 'audit'
    ad.mkdir()
    rd = tmp_path / 'run'
    rd.mkdir()
    dg = {
        'source': {'file': 'b.pdf', 'sha256': '0' * 64, 'pages': 4},
        'document': {},
        'elements': [],
        'figures': [],
        'headings': [],
        'styles': [],
        'page_map': ['1|1|hi'],
        'pdfua_check': {
            'tool': 'veraPDF 1.30.3',
            'profile': 'WCAG',
            'compliant': False,
            'failed_rules': 3,
            'rules': [
                {
                    'rule': '7.18.5-1',
                    'description': 'Links',
                    'tags': [],
                    'failed': 2,
                    'who': 'executor',
                    'key': None,
                    'examples': [],
                },
                {
                    'rule': '7.9-1',
                    'description': 'Note ID',
                    'tags': [],
                    'failed': 5,
                    'who': 'executor',
                    'key': None,
                    'examples': [],
                },
                {
                    'rule': '7.21.4.1-1',
                    'description': 'Font',
                    'tags': [],
                    'failed': 1,
                    'who': 'person',
                    'key': None,
                    'examples': [],
                },
            ],
        },
    }
    (ad / 'digest.json').write_text(json.dumps(dg), encoding='utf-8')
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'decide.py'), str(ad), str(rd), '--dry-run'],
        check=True,
        capture_output=True,
        text=True,
    )
    req = json.loads((rd / 'request.json').read_text(encoding='utf-8'))
    # request.json truncates the digest to 300 chars; re-run with --response-file? Check prompt/digest directly via dry-run?
    # Better: verify directly by running with a small digest where pdfua_check fits or inspecting decide.py logic via small digest
    assert req['messages'][0]['role'] == 'system'
    # Build minimal digest so pdfua_check falls inside request.json's first 300 chars? No, digest JSON has source first.
    # Instead verify via dry-run with minimal keys right at the start:
    dg2 = {
        'pdfua_check': dict(dg['pdfua_check'], tool='v'),
        'source': {'file': 'b.pdf', 'pages': 1},
        'figures': [],
        'headings': [],
        'styles': [],
    }
    (ad / 'digest.json').write_text(json.dumps(dg2), encoding='utf-8')
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'decide.py'), str(ad), str(rd), '--dry-run'],
        check=True,
        capture_output=True,
        text=True,
    )
    head = json.loads((rd / 'request.json').read_text(encoding='utf-8'))['messages'][1]['content'][0]
    assert '"failed_rules":0' in head
    assert '2 fixed automatically by the pipeline' in head
    assert '1 only a person can fix' in head
    assert '"failed_rules_total"' not in head


def test_report_lists_fixed_pdfua_only_rules_when_no_pdfua_only_remains(tmp_path):
    """Item 7: on cadaverous-like runs where 7.9-1 failed before and was fixed (0 after), review.md lists it under PDF/UA-only."""
    ad = tmp_path / 'audit'
    ad.mkdir()
    rd = tmp_path / 'run'
    rd.mkdir()
    dg = {
        'source': {'file': 'b.pdf', 'sha256': '0' * 64, 'pages': 4},
        'document': {'title': 'T', 'lang': 'en'},
        'figures': [],
        'headings': [],
        'styles': [],
        'page_map': ['1|1|hi'],
        'tables': [],
        'lists': [],
    }
    wo = {'schema': 'workorder/0.2', 'document': {'title': 'T', 'lang': 'en'}}
    log = {'applied': [], 'rejected': [], 'failed': [], 'deferred': [], 'ok': {}}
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
        'notes': {'count': 2, 'without_ID': 0, 'duplicate_ID': 0, 'not_in_IDTree': 0},
        'bookmarks': {'pages': 4, 'items': 0},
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
    vb = {
        'tool': 'veraPDF 1.30.3',
        'profile': 'WCAG',
        'profile_sha256': 'abc',
        'compliant': False,
        'failed_rules': 1,
        'totals': {
            'wcag_failed_rules': 0,
            'wcag_failed_checks': 0,
            'ua_only_failed_rules': 1,
            'ua_only_failed_checks': 141,
            'unclassified': [],
        },
        'rules': [
            {
                'id': '7.9-1',
                'spec': 'PDF/UA-1',
                'description': 'Note ID',
                'failed': 141,
                'scope': 'pdfua',
                'wcag': [],
                'why': 'Note ID (verify.py checks it separately)',
                'unclassified': False,
                'who': 'executor',
                'pages': [2, 3],
            }
        ],
    }
    va = {
        'tool': 'veraPDF 1.30.3',
        'profile': 'WCAG',
        'profile_sha256': 'abc',
        'compliant': True,
        'failed_rules': 0,
        'totals': {
            'wcag_failed_rules': 0,
            'wcag_failed_checks': 0,
            'ua_only_failed_rules': 0,
            'ua_only_failed_checks': 0,
            'unclassified': [],
        },
        'rules': [],
    }
    ver['verapdf'] = va
    (ad / 'digest.json').write_text(json.dumps(dg), encoding='utf-8')
    (ad / 'verapdf.json').write_text(json.dumps(vb), encoding='utf-8')
    (rd / 'workorder.json').write_text(json.dumps(wo), encoding='utf-8')
    (rd / 'run.json').write_text(json.dumps({'model': 'test', 'prompt': 'workorder_v16.md'}), encoding='utf-8')
    (rd / 'validation.json').write_text(json.dumps({'dropped': []}), encoding='utf-8')
    (rd / 'b.pdf.log.json').write_text(json.dumps(log), encoding='utf-8')
    (rd / 'b.pdf.verify.json').write_text(json.dumps(ver), encoding='utf-8')
    (rd / 'b.pdf').write_bytes(b'%PDF-1.7\n')
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'report.py'), str(rd), str(ad), '--keep'],
        check=True,
        capture_output=True,
        text=True,
    )
    md = (rd / 'review.md').read_text(encoding='utf-8')
    assert 'PDF/UA-only, not required for WCAG (not counted):' in md
    assert (
        '7.9-1: Note ID (verify.py checks it separately) (141 before → 0 after, PDF 2, PDF 3), fixed by the pipeline'
        in md
    )
