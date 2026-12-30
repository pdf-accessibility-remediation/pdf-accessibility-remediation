"""test_topics.py: topic filters and repeating-template folding in "Deferred" (#223, proposal 12 + review 13 P1–P8).

The AST guard test reads report.py's check rows, apply.py's deferred appends, lib/glance.py's add() calls and
verapdf/rules.json's WCAG rules directly from the code, so a new finding cannot silently fall through to a catch-all.

    python -m pytest tests/test_topics.py -q
"""

import ast, json, os, re
import pipesrc
import pytest
from lib import topics as TP, glance as G

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS = os.path.join(os.path.dirname(HERE), 'prompts')


def _fill_fstring(node):
    """Turn an AST JoinedStr into a synthetic string by filling every expression with a representative value."""
    parts = []
    for v in node.values:
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            parts.append(v.value)
        elif isinstance(v, ast.FormattedValue):
            src = ast.unparse(v.value)
            if 'PGR' in src:
                parts.append('PDF 4–10')
            elif 'band' in src:
                parts.append('top')
            elif 'label' in src:
                parts.append('running head: Chapter 1')
            elif 'raw' in src:
                parts.append('fr')
            elif 'where' in src:
                parts.append('P on PDF 5')
            elif 'langtag' in src:
                parts.append('French')
            elif 'why' in src:
                parts.append('the words look English')
            elif 'text' in src:
                parts.append('The quick brown fox')
            elif 'seen' in src:
                parts.append('A → B → A')
            elif 'STANDARD_TYPES' in src:
                parts.append('P')
            elif src == 'plural':
                parts.append('s')
            elif src == 'were':
                parts.append('were')
            elif src == 't':
                parts.append('CustomTag')
            elif 'LOW_PPI' in src:
                parts.append('150')
            elif "'' if" in src and "'s'" in src:
                parts.append('s')
            elif 'len(' in src or 'count(' in src:
                parts.append('5')
            else:
                parts.append('5')
    return ''.join(parts)


# ------------------------------------------------------------------ AST guard tests (P1, P2)
def _row_tuples(expr):
    """Yield every 3-tuple row inside a checks list literal (direct elements or *([...]) conditional lists),
    without descending into the detail expressions inside a row."""
    if isinstance(expr, ast.List):
        for el in expr.elts:
            if isinstance(el, ast.Tuple) and len(el.elts) == 3:
                yield el
            elif isinstance(el, ast.Starred):
                yield from _row_tuples(el.value)
    elif isinstance(expr, ast.IfExp):
        yield from _row_tuples(expr.body)
        yield from _row_tuples(expr.orelse)


def _read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def test_every_report_check_row_has_a_named_topic():
    """Every check row name in report.py's intake_rows() and checks list, wherever they stand, resolves in strict mode (no catch-all)."""
    nodes = [
        (module, node)
        for module, text in pipesrc.under('report.py', 'lib').items()
        if 'def intake_rows' in text or re.search(r'\bchecks\b', text)
        for node in ast.walk(pipesrc.parsed(text))
    ]
    names = []

    def take(t):
        e0 = t.elts[0]
        if isinstance(e0, ast.Constant) and isinstance(e0.value, str):
            names.append(e0.value)
        elif isinstance(e0, ast.Attribute) and e0.attr in ('OCR_ROW', 'LEFT_ROW'):
            names.append(getattr(G, e0.attr))
        elif isinstance(e0, ast.JoinedStr):
            names.append(_fill_fstring(e0))
        else:
            pytest.fail(f'{module}:{t.lineno}: unhandled row name {ast.unparse(e0)}')

    for module, node in nodes:
        if isinstance(node, ast.FunctionDef) and node.name == 'intake_rows':
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'rows' for t in sub.targets):
                    for t in _row_tuples(sub.value):
                        take(t)
                elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == 'append':
                    if isinstance(sub.func.value, ast.Name) and sub.func.value.id == 'rows' and sub.args:
                        if isinstance(sub.args[0], ast.Tuple) and len(sub.args[0].elts) == 3:
                            take(sub.args[0])
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'checks' for t in node.targets):
            for t in _row_tuples(node.value):
                take(t)
    unique = sorted(set(names))
    assert len(unique) >= 69  # as many as there are: fewer means that some of the checks table wasn't found
    missing = [n for n in unique if TP.for_check(n, strict=True) not in TP.TOPICS]
    assert missing == [], f'unmapped check rows: {missing}'


def test_every_apply_deferred_append_has_a_named_topic():
    """Every log['deferred'].append({'what': ...}) call site in apply.py and lib/ resolves in strict mode (plain and grouped)."""
    from lib import oddlines, rulemisses, scripts

    nodes = [
        (module, node)
        for module, text in pipesrc.under('apply.py', 'lib').items()
        if 'deferred' in text
        for node in ast.walk(pipesrc.parsed(text))
    ]
    sites = []
    for module, node in nodes:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'append':
            if 'deferred' not in ast.unparse(node.func.value):
                continue
            if module == 'lib/morepasses.py' and ast.unparse(node.func.value).startswith('count['):
                continue  # its count of the tables: no list of deferrals
            at = f'{module}:{node.lineno}'
            assert node.args and isinstance(node.args[0], ast.Dict), f'{at} not a dict'
            kv = {
                ast.literal_eval(k): v
                for k, v in zip(node.args[0].keys, node.args[0].values)
                if isinstance(k, ast.Constant)
            }
            assert 'what' in kv, f'{at} missing what'
            w = kv['what']
            if isinstance(w, ast.Constant) and isinstance(w.value, str):
                sites.append((at, w.value))
            elif isinstance(w, ast.JoinedStr):
                sites.append((at, _fill_fstring(w)))
            elif module == 'lib/rulemisses.py' and ast.unparse(w) == 'opening + single':
                sites.append((at, TP.rh_deferred_what('Chapter 1', rulemisses.VERB, 'PDF 4')))
            elif isinstance(w, ast.Call) and ast.unparse(w.func) == 'topics.rh_deferred_what':  # (label, verb, pages)
                assert isinstance(w.args[1], ast.Constant), f'{at}: its verb is not written out'
                sites.append((at, TP.rh_deferred_what('Chapter 1', w.args[1].value, 'PDF 4')))
            elif isinstance(w, ast.Name) and w.id == 'val':  # scripts.action() defer values
                for k_ in ('mixed_with_latin', 'han_only'):
                    act, val = scripts.action(k_, '漢字abc' if k_ == 'mixed_with_latin' else '漢字', 'en')
                    assert act == 'defer'
                    sites.append((at, val))
            elif isinstance(w, ast.Name) and w.id == 'odd_what':  # oddlines.named(): the lines, or only labels kept
                sites += [(at, s + '3 lines on 3 pages') for s in (oddlines.LISTED, oddlines.KEPT)]
            else:
                pytest.fail(f'{at}: unhandled what expression {ast.unparse(w)}')
    assert len(sites) >= 45  # as many as there are
    missing = [
        (at, s)
        for at, s in sites
        if TP.for_exec(s, strict=True) not in TP.TOPICS or TP.for_exec(f'{s} (3)', strict=True) not in TP.TOPICS
    ]
    assert missing == [], f'unmapped deferrals: {missing}'


def test_every_verapdf_wcag_rule_has_a_named_topic():
    """Every scope=wcag rule in verapdf/rules.json resolves in strict mode."""
    rules = json.loads(_read(os.path.join(HERE, 'verapdf', 'rules.json')))['rules']
    wcag = sorted(k for k, v in rules.items() if v.get('scope') == 'wcag')
    assert len(wcag) >= 75
    missing = [r for r in wcag if TP.for_vera(r, strict=True) not in TP.TOPICS]
    assert missing == [], f'unmapped veraPDF WCAG rules: {missing}'


def test_every_glance_add_call_sets_topic_and_glance_sentences_resolve():
    """Every add() call in lib/glance.py passes topic= explicitly, and glance's own sentences resolve in strict mode."""
    src = _read(os.path.join(HERE, 'lib', 'glance.py'))
    tree = ast.parse(src)
    calls = [
        n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'add'
    ]
    assert len(calls) >= 15
    for c in calls:
        kws = {kw.arg for kw in c.keywords}
        assert 'topic' in kws, f'lib/glance.py:{c.lineno}: add() missing topic='
    # Glance's own rewritten sentences (for fallback topic_of on pre-0.6 issues)
    samples = [
        ({'kind': 'ship', 'text': 'OCR text not reviewed'}, 'OCR and Text'),
        ({'kind': 'ship', 'text': 'OCR text not yet reviewed'}, 'OCR and Text'),  # a record from before 2026-12-21
        ({'kind': 'ship', 'text': 'OCR text not approved'}, 'OCR and Text'),
        ({'kind': 'ship', 'text': 'OCR text waiting for a language reader'}, 'OCR and Text'),
        (
            {'kind': 'ship', 'text': 'Work order reviewed by a person before it was applied: 2 edits not accepted'},
            'Checks',
        ),
        (
            {'kind': 'check', 'text': 'Text named by two tags (3 runs): a screen reader may read it twice'},
            'Tags and Structure',
        ),
        ({'kind': 'check', 'text': 'Sections read away from their printed place by the pipeline (2)'}, 'Reading Order'),
        (
            {'kind': 'check', 'text': 'Sections read away from their printed place by this run (2)'},
            'Reading Order',
        ),  # older records
        ({'kind': 'check', 'text': 'Reading order jumps back up a column (12 jumps)'}, 'Reading Order'),
        ({'kind': 'check', 'text': 'Text read across the columns (3 pages)'}, 'Reading Order'),
        ({'kind': 'check', 'text': 'Text read across the columns: not checked'}, 'Reading Order'),
        ({'kind': 'check', 'text': '4 figures without alt text, or with placeholder alt'}, 'Figures and Alt Text'),
        ({'kind': 'check', 'text': 'Some figures without alt text, or with placeholder alt'}, 'Figures and Alt Text'),
        ({'kind': 'check', 'text': 'veraPDF: not compared: veraPDF did not run on both files'}, 'Checks'),
        ({'kind': 'check', 'text': 'Figures without alt text (veraPDF 7.3-1, 13 checks)'}, 'Figures and Alt Text'),
        (
            {
                'kind': 'executor',
                'text': '3 runs of text only in Han characters (used in Chinese...) have no language tag',
            },
            'Languages',
        ),
        ({'kind': 'executor', 'text': '13 captions not grouped: several figures on the page'}, 'Figures and Alt Text'),
        ({'kind': 'ai', 'text': 'Anything without a topic'}, TP.OTHER),
    ]
    for iss, exp in samples:
        assert TP.topic_of(iss, strict=True) == exp, iss


# ------------------------------------------------------------------ Topics & prompt
def test_topics_slugs_and_normalization():
    assert len(TP.TOPICS) == 10
    assert set(TP.SLUGS) == set(TP.TOPICS) | {TP.OTHER}
    assert len(set(TP.SLUGS.values())) == 11  # all slugs unique
    assert TP.normalize('  page   furniture ') == 'Page Furniture'
    assert TP.normalize('ocr and text') == 'OCR and Text'
    assert TP.normalize('Unknown Topic') is None
    assert TP.normalize(None) is None
    assert TP.ai_topic('links') == 'Links'
    assert TP.ai_topic('Made Up') == TP.OTHER
    assert TP.ai_topic(None) == TP.OTHER
    assert TP.display('Page Furniture') == 'Running Heads and Page Numbers'
    assert TP.display('Links') == 'Links'


def test_workorder_v14_and_later_list_all_topics_in_order_and_p5_rule():
    for name in (
        'workorder_v14.md',
        'workorder_v15.md',
        'workorder_v16.md',
        'workorder_v17.md',
        'workorder_v19.md',
        'workorder_v20.md',
        'workorder_v21.md',
    ):
        assert TP.expects_topic(name) is True
        txt = _read(os.path.join(PROMPTS, name))
        pos = [txt.index(f'"{t}"') for t in TP.TOPICS]
        assert pos == sorted(pos)  # exact TOPICS order
        assert 'do not split or merge deferrals to fit the topics' in txt
        assert 'if it spans two topics, write two' not in txt  # P5: removed
    for name in ('workorder_v14.md', 'workorder_v15.md', 'workorder_v16.md'):
        assert '"deferrals": [{"what": "…", "why": "…", "topic": "…", "pages": [16, 18]}]' in _read(
            os.path.join(PROMPTS, name)
        )
    # v15 (review 15 L2): single veraPDF rule takes its area; "Checks" is for veraPDF as a whole, metadata or cut-short digest
    v14 = _read(os.path.join(PROMPTS, 'workorder_v14.md')).splitlines()
    v15 = _read(os.path.join(PROMPTS, 'workorder_v15.md')).splitlines()
    diffs = [i for i, (a, b) in enumerate(zip(v14, v15)) if a != b]
    assert len(v14) == len(v15) and len(diffs) == 1  # differs only in the topic rule line
    line = v15[diffs[0]]
    assert 'veraPDF as a whole' in line and "a deferral about one veraPDF rule takes that rule's area" in line
    assert 'a veraPDF rule you could not address' not in line
    # v16 (#223 round 20 item 8): updated topic hints, plain language, no done actions, no restating checks, no Pass 1 glyph deferral
    v16 = _read(os.path.join(PROMPTS, 'workorder_v16.md'))
    assert 'notes and endnotes' in v16 and 'split drop caps' in v16 and 'garbled index text' in v16
    assert 'pages with no tagged text' in v16 and 'plain words for library staff' in v16
    assert 'notes_for_reviewer' in v16 and 'put actions already handled' in v16
    fig_line = next(l for l in v16.splitlines() if l.startswith('3. Figures:'))
    assert 'defer them together' not in fig_line and 'do not add a deferral for them here' in fig_line
    fig4 = _read(os.path.join(PROMPTS, 'figures_v4.md'))
    assert 'defer all such figures together in one plain-language deferral' in fig4
    assert 'plain words for library staff' in fig4
    # v17 / figures_v5 (#223 round 22 L6): page_range for stretches, full pages list, example updated, no first-person "I"
    v17 = _read(os.path.join(PROMPTS, 'workorder_v17.md'))
    fig5 = _read(os.path.join(PROMPTS, 'figures_v5.md'))
    assert '"page_range": [289, 333]' in v17 and '"pages": [16, 17, 18]' in v17
    assert '"pages": [16, 18]' not in v17 and '"pages": [16, 18]' not in fig5
    assert '"page_range": [289, 333]' in fig5 and '"pages": [16, 17, 18]' in fig5
    assert 'never "I left"' in v17 and 'never "I left"' in fig5
    # v19 (#227): v17 with two lines more, on how a heading is printed; every line of v17 is still there
    v17, v19 = v17.splitlines(), _read(os.path.join(PROMPTS, 'workorder_v19.md')).splitlines()
    assert [TP.names_every_heading(f'workorder_v{n}.md') for n in (14, 19, 20, 21)] == [
        False,
        False,
        True,
        True,
    ] and TP.names_every_heading(None) is False
    more = [l for l in v19 if l not in v17]
    assert [l for l in v19 if l in v17 and l] == [l for l in v17 if l] and len(more) == 2
    assert (
        '`italic`' in more[0]
        and '`caps`' in more[0]
        and '`font`' in more[0]
        and more[1].lstrip().startswith('Tell printed ranks apart by the whole look')
    )


# ------------------------------------------------------------------ Repeating-template folding (P3, P6, round 20 item 5)
def test_fold_text_rules_merges_pages_and_counts_findings():
    iss = [
        {
            'kind': 'executor',
            'topic': 'Page Furniture',
            'pages': [9 + i],
            'where': {'anchor': 'deferred-by-the-executor'},
            'text': f'text rule "running head: Ch {i}" matched no text on PDF {9 + i}'
            + (f' (printed {i})' if i % 2 else ''),
        }
        for i in range(18)
    ]
    iss.append(
        {
            'kind': 'executor',
            'topic': 'OCR and Text',
            'pages': [5],
            'where': {'anchor': 'deferred-by-the-executor'},
            'text': '5 OCR word forms with a reading were not found in the page text',
        }
    )
    out = TP.fold_issues(iss)
    assert len(out) == 2
    assert out[0]['folded'] is True and out[0]['count'] == 18
    assert out[0]['text'] == '18 running heads or feet not found'
    assert len(out[0]['originals']) == 18 and out[0]['pages'] == list(range(9, 27))
    assert TP.short_item('text_rule_none', out[0]['originals'][0]) == '"Ch 0" on PDF 9'
    assert out[1]['folded'] is False and out[1]['count'] == 1
    assert sum(r['count'] for r in out) == len(iss)  # P6: finding count preserved


def test_fold_all_p3_templates():
    iss = [
        # text rule hid nothing (2 -> 1)
        {
            'kind': 'executor',
            'topic': 'Page Furniture',
            'pages': [],
            'text': 'running head "a" could not be hidden on PDF 2',
        },
        {'kind': 'executor', 'topic': 'Page Furniture', 'pages': [], 'text': 'text rule "b" hid nothing on PDF 5'},
        # orphan runs unmatched (2 -> 1)
        {
            'kind': 'executor',
            'topic': 'Page Furniture',
            'pages': [3],
            'text': '2 orphan runs in the top band were not matched by rule "rh"',
        },
        {
            'kind': 'executor',
            'topic': 'Page Furniture',
            'pages': [4],
            'text': '1 orphan run in the bottom band was not matched by rule "pn"',
        },
        # unclear TH (3 -> 1)
        {
            'kind': 'executor',
            'topic': 'Tables and Lists',
            'pages': [10],
            'text': '2 header cell(s) (TH) whose direction is unclear: give each a Scope or Headers',
        },
        {
            'kind': 'executor',
            'topic': 'Tables and Lists',
            'pages': [12],
            'text': '4 header cell(s) (TH) whose direction is unclear: give each a Scope or Headers',
        },
        {
            'kind': 'executor',
            'topic': 'Tables and Lists',
            'pages': [15],
            'text': '1 header cell(s) (TH) whose direction is unclear: give each a Scope or Headers',
        },
        # /Lang misfit + N more (3 findings -> 1)
        {
            'kind': 'executor',
            'topic': 'Languages',
            'pages': [7],
            'text': '/Lang "fr" on P on PDF 7 names French, but looks English: "Hello"',
        },
        {
            'kind': 'executor',
            'topic': 'Languages',
            'pages': [8],
            'text': '/Lang "de" on P on PDF 8 names German, but looks English: "World"',
        },
        {
            'kind': 'executor',
            'topic': 'Languages',
            'pages': [],
            'text': '5 more language names whose words look like another language',
        },
        # /Lang invalid + N more (2 findings -> 1)
        {
            'kind': 'executor',
            'topic': 'Languages',
            'pages': [9],
            'text': '/Lang "bad!!" on P on PDF 9 is not a language tag',
        },
        {
            'kind': 'executor',
            'topic': 'Languages',
            'pages': [],
            'text': '3 more /Lang values that are not language tags',
        },
        # two different OCR checks stay separate; AI deferrals never fold
        {
            'kind': 'check',
            'topic': 'OCR and Text',
            'pages': [1],
            'text': 'Fonts: embedded and mapped to Unicode: 1 without ToUnicode',
        },
        {
            'kind': 'check',
            'topic': 'OCR and Text',
            'pages': [1],
            'text': 'Private-use characters (checklist 3.6): 2 read-aloud characters',
        },
        {'kind': 'ai', 'topic': 'Page Furniture', 'pages': [2], 'text': 'text rule "a" matched no text on PDF 2'},
        {'kind': 'ai', 'topic': 'Page Furniture', 'pages': [3], 'text': 'text rule "b" matched no text on PDF 3'},
    ]
    out = TP.fold_issues(iss)
    assert sum(r['count'] for r in out) == len(iss)
    by_txt = {r['text']: r for r in out}
    assert by_txt['2 running heads or feet left visible']['count'] == 2
    assert by_txt['2 running heads or feet left visible']['pages'] == [
        2,
        5,
    ]  # union extracted from text even if pages=[]
    assert by_txt['2 running-head rules missed unmarked text']['count'] == 2
    assert by_txt['3 pages with table header cells whose direction is unclear']['count'] == 3
    assert by_txt['7 language tags whose words look like another language (2 listed, 5 more)']['count'] == 3
    assert by_txt['4 invalid language tags (1 listed, 3 more)']['count'] == 2
    assert sum(1 for r in out if r['kind'] == 'check') == 2
    assert sum(1 for r in out if r['kind'] == 'ai') == 2 and all(not r['folded'] for r in out if r['kind'] == 'ai')


def test_single_repeatable_item_does_not_fold():
    iss = [
        {'kind': 'executor', 'topic': 'Page Furniture', 'pages': [4], 'text': 'text rule "rh" matched no text on PDF 4'}
    ]
    out = TP.fold_issues(iss)
    assert len(out) == 1 and out[0]['folded'] is False and out[0]['count'] == 1


# ------------------------------------------------------------------ Glance 0.8 and manual_checks.py (P8)
def test_glance_schema_08_and_manual_checks_quiet_on_05_and_06(tmp_path, capsys):
    import manual_checks as MC, report_html as H
    from test_evaluation import make_run

    assert G.SCHEMA == 'glance/0.8' and {'glance/0.5', 'glance/0.6', 'glance/0.7', 'glance/0.8'} <= set(G.READY_SCHEMAS)
    R = make_run(tmp_path, True)
    rec_p = os.path.join(R, 'record.json')
    rec = json.loads(_read(rec_p))
    rec['workorder'] = {
        'deferrals': [
            {'what': 'Check table headers', 'topic': 'Tables and Lists'},
            {'what': 'Legacy deferral without topic'},
        ]
    }
    rec['glance'] = {'schema': 'glance/0.6', 'ship': [], 'safety': [], 'issues': []}
    with open(rec_p, 'w', encoding='utf-8') as f:
        json.dump(rec, f)
    # report_html.glance_of rebuilds 0.6 runs so they get updated wording/counts with no rerun
    g = H.glance_of(R, rec)
    assert g['schema'] == 'glance/0.8'
    ai_topics = {x['text']: x['topic'] for x in g['issues'] if x['kind'] == 'ai'}
    assert ai_topics == {'Check table headers': 'Tables and Lists', 'Legacy deferral without topic': TP.OTHER}
    assert all(x.get('topic') in TP.SLUGS for x in g['issues'])
    # manual_checks.show stays quiet for 0.5 and 0.6, warns for 0.4
    MC.show(R)
    assert 'stored glance is older' not in capsys.readouterr().out
    rec['glance']['schema'] = 'glance/0.5'
    with open(rec_p, 'w', encoding='utf-8') as f:
        json.dump(rec, f)
    MC.show(R)
    assert 'stored glance is older' not in capsys.readouterr().out
    rec['glance']['schema'] = 'glance/0.4'
    with open(rec_p, 'w', encoding='utf-8') as f:
        json.dump(rec, f)
    MC.show(R)
    assert 'stored glance is older' in capsys.readouterr().out
