"""test_deferred_list.py: the "Deferred" list says each open problem once, in plain words, and closes a row only when its work is done
(#227: lib/samerows.py, lib/plainwhy.py, lib/glance.py, report_html.py). Invented records and sentences; no model, no book content.

    python -m pytest tests/test_deferred_list.py -q

The box for a person who reads Hawaiian has its own file, test_hawaiian_box.py.
"""

import json, os, re, subprocess
import pikepdf, pytest
import report_html as H
from lib import auditrows, glance as G, plainwhy as W, samerows as J, sections as SEC, topics as TP, workorder_check
from review import core

TITLE_DETAIL = f'"x" · {auditrows.KEPT} · en'

CJK = 'CJK page readings: a person who reads the language checked each page read by the AI'
ADDED = 'OCR text added where pages had none (checklist 3.1)'
OCR_GATE = 'OCR text reviewed by a person'


def record(rows=(), secs=(), pages=60, **k):
    """An invented finished run's record: its "Automated Checks" rows (name, detail) and more sections [(title, [line or item, …])]."""
    L = (
        [
            '# Remediation Review: b.pdf',
            '',
            '## Overview',
            '',
            'old',
            '',
            'Automated checks are evidence, not legal sign-off.',
            '',
            '## Automated Checks',
            '',
            '| Check | Result | Detail |',
            '|---|---|---|',
        ]
        + [line(f'| {n} | **CHECK** | {d} |', f'check:{n}') for n, d in rows]
        + ['']
    )
    for n, (title, lines) in enumerate(secs, 1):
        L += [f'### {n}. {title}', ''] + [x if isinstance(x, str) else line(*x) for x in lines] + ['']
    r = {
        'document': {'file': 'b.pdf', 'pages': pages},
        'sections': SEC.to_sections(L),
        'sections_version': SEC.VERSION,
        **k,
    }
    r['_md'] = '\n'.join(L)
    return r


class line(str):
    """A line of review.md with the key and pages report.py gives it."""

    def __new__(cls, text, key, pages=()):
        s = str.__new__(cls, text)
        s.key = key
        s.pages = list(pages) or None
        return s


def glance(r, **k):
    return G.glance(r, None, sections=r['sections'], **k)


def row(g, start):
    return next(x for x in g['issues'] if x['text'].startswith(start))


def texts(g):
    return [x['text'] for x in g['issues']]


def page(tmp_path, r, name='run'):
    """The report page of this record, and review.md beside it."""
    R = tmp_path / name
    R.mkdir(parents=True)
    r = dict(r)
    md = r.pop('_md')
    core.save(str(R / 'record.json'), r)
    (R / 'review.md').write_text(md, encoding='utf-8')
    H.review_html(str(R))
    return str(R), (R / 'review.html').read_text(encoding='utf-8')


def cells(h, start):
    """[issue, category, pages, details] of the "Deferred" row whose issue begins so, as HTML."""
    for tr in re.findall(r'<tr data-kind=.*?</tr>', h, re.S):
        tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)
        if re.sub(r'<[^>]+>', '', tds[0]).startswith(start):
            return [tr] + tds
    raise AssertionError(start)


plain = lambda h: re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)).strip()


# ------------------------------------------------------------------ each pair: joined when cause, pages and number agree, else kept apart
def it(src, text, pages=(), **k):
    return {
        'src': src,
        'text': text,
        'pages': list(pages),
        'kind': 'ai' if src.startswith('ai:') else 'executor' if src.startswith(('exec:', 'dropped:')) else 'check',
        'where': {'n': None, 'title': 'T', 'anchor': src},
        'item': 'i-' + src,
        **k,
    }


TITLE = it('check:Title and language set', 'Document title to confirm: "x.pdf"')
MOVED = 'The note was moved after the table'
PAIRS = [  # (the row that stays, the one that goes in, [one that must stay apart, …])
    (
        it(f'check:{OCR_GATE}', 'OCR text not reviewed', [1, 2]),
        it(f'check:{ADDED}', 'OCR text added: 2 pages', [1, 2]),
        [],
    ),
    (
        it(f'check:{CJK}', 'OCR text to check: 2 pages', [3, 4]),
        it('exec:2 CJK pages read by the AI', '2 pages read', [3, 4]),
        [
            it('exec:2 CJK pages read by the AI', '2 pages read', [3, 9]),
            it('exec:2 CJK pages read by the AI', 'pages read'),
        ],
    ),
    (
        it(f'check:{CJK}', 'OCR text to check: 2 pages', [3, 4]),
        it('exec:CJK OCR: needs a person (1 pages)', '1 page', [4]),
        [it('exec:CJK OCR: needs a person (1 pages)', '1 page', [5])],
    ),
    (
        it(f'check:{G.HAW_ROW}', 'OCR text to check: 1 page', [7]),
        it('exec:1 pages read by the AI', '1 page read', [7]),
        [it('exec:1 pages read by the AI', '1 page read', [8])],
    ),
    (
        it('check:Empty tags removed when proven empty', '3 empty tags kept (3 kept: settings)', [5]),
        it('check:No empty tags', 'Empty tags left in the tag tree: 3 empty tags'),
        [
            it('check:No empty tags', 'Empty tags left in the tag tree: 4 empty tags'),
            it('check:No empty tags', '3 empty tags', [6]),
        ],
    ),
    (
        it('check:All content tagged or marked as decoration', 'Untagged content: 5 untagged objects', [2]),
        it('vera:7.1-3', 'Content is neither tagged nor decoration', [2], failed=5),
        [
            it('vera:7.1-3', 'Content', [2], failed=6),
            it('vera:7.1-3', 'Content', [3], failed=5),
            it('vera:7.1-3', 'Content', [2], failed=5, all_shown=False),
        ],
    ),
    (
        it(
            'check:Characters with no Unicode value (checklist 3.6)', '1,204 read-aloud characters with no text', [2, 3]
        ),
        it('vera:7.21.7-1', 'Characters with no text', [2, 3], failed=1204),
        [it('vera:7.21.7-1', 'Characters', [2, 3], failed=1)],
    ),
    (
        it('check:Fonts: embedded and mapped to Unicode', 'Fonts: 2 without a character-to-text map', [4]),
        it('vera:7.21.7-1', 'Characters with no text', [4], failed=9),
        [
            it('vera:7.21.7-1', 'Characters', [4, 5], failed=9),
            it('vera:7.21.7-1', 'Characters', [4], failed=90, all_shown=False),
        ],
    ),
    (
        TITLE,
        it('ai:0', 'Document title is only a file name'),
        [it('ai:0', 'Document title repeats the series title'), it('ai:0', 'The title page has no heading')],
    ),
    (
        it(
            'check:OCR words: every printed spelling attached', 'Misread OCR words: the reply predates the new OCR text'
        ),
        it('dropped:ocr_words', 'Readings not used', whys=['the reply predates the new OCR text']),
        [
            it(
                'dropped:ocr_words',
                'Readings not used',
                whys=['the reply predates the new OCR text', 'too different from the OCR text'],
            )
        ],
    ),
    (
        it('exec:Structure to check: 2 contents pages', 'Structure to check: contents pages', [8, 9]),
        it('dropped:toc', "The AI's decision was not used", [9]),
        [it('dropped:toc', "The AI's decision was not used", [10]), it('dropped:toc', 'no page')],
    ),
    (
        it('exec:caption', '2 captions not grouped', [11, 12]),
        it('check:Every caption grouped with its figure', 'Captions not grouped: 2', [11, 12]),
        [it('check:Every caption grouped with its figure', 'Captions not grouped: 3', [11, 12, 13])],
    ),
    (
        it('check:veraPDF: no rule newly failing or failing more often', 'veraPDF: not compared'),
        it('check:veraPDF WCAG 2.2 (machine): no WCAG failures', 'veraPDF: not run'),
        [it('check:veraPDF WCAG 2.2 (machine): no WCAG failures', 'veraPDF: 2 failures')],
    ),
    (
        it('wcag:1.3.2-sections-own', 'Sections read away (1)', [6]),
        it('ai:1', 'The box is read before the heading above it', [6]),
        [it('ai:1', 'The box is read before the heading', [6, 7]), it('ai:1', 'The box has no heading', [6])],
    ),
    (
        it('dropped:move_section', 'A section the AI wanted to move was left', [20, 21]),
        it('ai:2', MOVED, [20, 21]),
        [it('ai:2', MOVED, [20]), it('ai:2', 'The note has two headings', [20, 21])],
    ),
    (
        it('wcag:1.3.2-late', 'Text read far after its page (3)', [20, 21, 30]),
        it('dropped:move_section', 'A section was left', [20, 21]),
        [it('dropped:move_section', 'A section was left', [20, 22])],
    ),
    (
        it('check:The pipeline applied every decision', 'Work-order decisions not applied: 3 texts', [2, 3]),
        it('exec:running head "repeated table header" (rule 1) left visible on PDF 2', 'Left visible', [2]),
        [
            it('exec:running head "repeated table header" (rule 1) left visible on PDF 3', 'Left visible', [3]),
            it('exec:running head "repeated table header" (rule 1) left visible on PDF 2', 'Left visible', [2, 3]),
            it('exec:running head "repeated table header" (rule 1) left visible on PDF 2', 'Left visible'),
            it('exec:running foot "page number" (rule 1) left visible on PDF 2', 'Left visible', [2]),
            it('exec:running head "repeated table header" was not hidden on PDF 2', 'Not found', [2]),
        ],
    ),
]
# the refused decisions of the last pair: the label with its page, one with another label, one that names the tag only, and one that hides nothing
REFUSED = {
    'rejected': [
        {'op': 'artifact Repeated table header (42, 0)', 'why': 'x', 'page': 2},
        {'op': 'artifact folio (44, 0)', 'why': 'x', 'page': 3},
        {'op': 'artifact 45 0', 'why': 'x', 'page': 3},
        {'op': 'alt repeated table header (46, 0)', 'why': 'x', 'page': 3},
    ],
    'failed': None,
}
copy = lambda x: json.loads(json.dumps(x))


def test_the_cases_cover_every_pair():
    for a, b, _ in J.PAIRS:
        assert any(re.search(a, k['src']) and re.search(b, d['src']) for k, d, _ in PAIRS), (a, b)


@pytest.mark.parametrize('keep, drop, apart', PAIRS, ids=[f'{k["src"][:30]} < {d["src"][:24]}' for k, d, _ in PAIRS])
def test_a_pair_is_joined_only_when_it_is_the_same_problem(keep, drop, apart):
    out, joined = J.join([copy(drop), copy(keep)], log=REFUSED)  # in either order
    assert [x['src'] for x in out] == [keep['src']] and [(k['src'], d['src']) for k, d in joined] == [
        (keep['src'], drop['src'])
    ]
    assert (
        out[0]['also'][0]['text'] == drop['text']
        and out[0]['also'][0]['item'] == drop['item']
        and set(out[0]['pages']) == {*keep['pages'], *drop['pages']}
    )  # its words, link and pages stay
    for other in apart:
        out, joined = J.join([copy(keep), copy(other)], log=REFUSED)
        assert (len(out), joined) == (2, []), other


def test_a_rule_that_was_not_carried_out_is_one_row():
    keep, drop, _apart = PAIRS[-1]
    noted = {**drop, 'text': '"repeated table header" left visible on PDF 2', 'note': 'It was left.'}
    ((row,), _joined) = J.join(copy([keep, noted]), lambda ps: f'PDF {ps[0]}', REFUSED)
    assert row['note'] == '"repeated table header" left visible on PDF 2. It was left.'
    assert J.sources(row) == ['check', 'executor']
    for log in (None, {}, {'rejected': [], 'failed': []}):  # nothing says that its tags were refused
        assert len(J.join(copy([keep, drop]), log=log)[0]) == 2


def test_no_other_row_goes_into_another():
    xs = [
        it('ai:0', 'The box is read before the heading', [6]),
        it('ai:1', 'The box is read before the heading', [6]),
        it('vera:7.3-1', 'x', [6], failed=1),
        it('dropped:rolemap', 'x', [6]),
    ]
    assert J.join(copy(xs))[1] == []


def test_every_partner_is_tried_not_only_the_first():  # F6
    keep = [
        it('dropped:move_section', 'A section was left', [1]),
        it('dropped:move_section', 'A section was left', [20, 21]),
    ]
    out, joined = J.join(copy(keep) + [it('ai:2', MOVED, [20, 21])])
    assert [x['pages'] for x in out] == [[1], [20, 21]] and joined[0][0]['pages'] == [20, 21]


def test_a_chain_keeps_every_word_and_names_the_row_that_is_left():
    late, move, ai = (
        it('wcag:1.3.2-late', 'Text read far after its page (3)', [20, 21, 30], note='Read late.'),
        it('dropped:move_section', 'A section was left', [20, 21], note='The reason: x.'),
        it('ai:2', MOVED, [20, 21]),
    )
    out, joined = J.join(copy([late, move, ai]))
    x = out[0]
    assert (
        len(out) == 1
        and [a['src'] for a in x['also']] == ['dropped:move_section', 'ai:2']
        and {k['src'] for k, _ in joined} == {'wcag:1.3.2-late'}
    )
    assert (
        J.sources(x) == ['check', 'executor', 'ai']
        and 'Read late.' in x['note']
        and 'The reason: x.' in x['note']
        and f'The AI wrote: "{MOVED}." No section was moved.' in x['note']
    )


def test_the_ai_s_sentence_that_a_section_moved_is_put_right():  # it said so, and nothing moved
    out, _ = J.join(
        [
            it('dropped:move_section', 'A section was left', [20], note='Check the reading order there.'),
            it('ai:0', MOVED + '.', [20]),
        ]
    )
    assert (
        out[0]['note'].endswith(f'The AI wrote: "{MOVED}." No section was moved.')
        and 'also names it' not in out[0]['note']
    )


# ------------------------------------------------------------------ a joined row's sources
def test_a_joined_row_shows_each_source_once_the_staying_one_first():
    a, _ = J.join([copy(TITLE), it('ai:0', 'Document title is only a file name')])
    assert (
        J.sources(a[0]) == ['check', 'ai']
        and 'The AI also names it: Document title is only a file name.' in a[0]['note']
    )
    b, _ = J.join([copy(PAIRS[0][0]), copy(PAIRS[0][1])])
    assert J.sources(b[0]) == ['check'] and 'sources' not in b[0]  # the same source: said once
    assert J.sources({'kind': 'executor'}) == ['executor']  # a record made before the joins


@pytest.mark.parametrize(
    'n, words',
    [
        (0, None),
        (1, '1 finding has more than one source and is counted under each'),
        (3, '3 findings have more than one source and are counted under each'),
    ],
)
def test_the_sentence_on_more_than_one_source(n, words):
    assert J.several_text(n) == words


def titled(**k):
    """One row from two sources (the title), one of the AI's and one automated check."""
    return record(
        [('Title and language set', TITLE_DETAIL), ('No empty tables', '1 empty table on PDF 4')],
        [
            (
                'Deferred by the AI',
                [('- Document title is only a file name', 'ai:0'), ('- Two headings share a level', 'ai:1', [9])],
            )
        ],
        workorder={
            'deferrals': [
                {'what': 'Document title is only a file name', 'topic': 'Tags and Structure'},
                {'what': 'Two headings share a level', 'pages': [9], 'topic': 'Headings and Contents'},
            ]
        },
        **k,
    )


def test_the_counts_by_source_agree_everywhere(tmp_path):
    R, h = page(tmp_path, titled())
    g = H.glance_of(R, core.load(os.path.join(R, 'record.json')))
    np_ = g['needs_person']
    assert np_ == {'total': 3, 'ai_deferrals': 2, 'executor_deferrals': 0, 'check_rows': 2, 'several_sources': 1}, (
        texts(g)
    )
    say = '1 finding has more than one source and is counted under each'
    assert (
        f'Deferred, by source: 2 deferred by the AI · 0 deferred by the pipeline · 2 automated checks. {say}.' in h
    )  # the page
    assert (
        '>All sources (3)</option>' in h
        and '>Automated Check (2)</option>' in h
        and '>Deferred by the AI (2)</option>' in h
    )
    tr = cells(h, 'Document title to confirm')
    assert (
        'data-kind="check ai"' in tr[0]
        and 'data-count="1"' in tr[0]
        and re.findall(r'<span class="src (\w+)">([^<]+)<', tr[2])
        == [('check', 'Automated Check'), ('ai', 'Deferred by the AI')]
    )
    r = core.load(os.path.join(R, 'record.json'))
    md = G.refresh(r)  # review.md and record.json, renewed together
    assert (
        f'**Needs a person:** 3 (2 deferred by the AI · 0 deferred by the pipeline · 2 CHECK rows) · {say} · 1 more says the same as one counted here'
        in md
    )
    assert r['glance']['needs_person'] == np_ and r['glance']['schema'] == G.SCHEMA


def test_summary_html_says_that_a_row_has_two_sources(tmp_path):
    page(tmp_path, titled(), 'one')
    page(tmp_path, record([('No empty tables', '1 empty table on PDF 4')]), 'two')
    H.summary_html(str(tmp_path))
    s = (tmp_path / 'summary.html').read_text(encoding='utf-8')
    assert (
        '2 deferred by the AI · 0 deferred by the pipeline · 2 automated checks · 1 from more than one source</span>'
        in s
        and '0 deferred by the AI · 0 deferred by the pipeline · 1 automated check</span>' in s
    )


def test_an_older_record_without_sources_reads_as_before(tmp_path):
    g = glance(record([('No empty tables', '1 empty table on PDF 4')]))
    assert 'joined' not in g and 'several_sources' not in g['needs_person'] and 'sources' not in g['issues'][0]
    md = '\n'.join(G.glance_md(g))
    assert 'more than one source' not in md and 'the same as one' not in md


def test_a_row_with_two_sources_is_not_folded_away():
    a, b, c = (
        {
            'kind': 'executor',
            'text': f'"{t}" not found on PDF {n}',
            'pages': [n],
            'topic': 'Page Furniture',
            'where': None,
        }
        for n, t in enumerate(('A', 'B', 'C'), 3)
    )
    assert [r['folded'] for r in TP.fold_issues([a, b, c])] == [True]
    out = TP.fold_issues([a, {**b, 'sources': ['executor', 'ai']}, c])
    assert sorted(r['count'] for r in out) == [1, 2] and sum(r['count'] for r in out) == 3


# ------------------------------------------------------------------ the links of a joined row
def test_two_items_give_two_links_in_details(tmp_path):
    _, h = page(tmp_path, titled())
    tr = cells(h, 'Document title to confirm')
    ls = re.findall(r'<li>(.*?)</li>', tr[4])
    assert tr[4].startswith('<ul class="links" role="list">') and [re.search('>([^<]*)<', x).group(1) for x in ls] == [
        'Details',
        'Details in Section 1',
    ]
    assert 'Also:' not in tr[0] and '<a' not in tr[1]  # nothing in the issue cell


def test_two_plain_details_read_details_and_more_details(tmp_path):
    """Both rows stand in "Automated Checks", which has no number to tell them apart."""
    r = record(
        [
            ('Empty tags removed when proven empty', '2 removed · 3 kept: they carry an attribute (PDF 5)'),
            ('No empty tags', '3 empty tags'),
        ]
    )
    _, h = page(tmp_path, r)
    tr = cells(h, '3 empty tags kept (2 removed)')
    ids = re.findall(r'data-item="([^"]+)"', tr[4])
    assert (
        re.findall(r'>(More Details|Details)<', tr[4]) == ['Details', 'More Details']
        and len(set(ids)) == 2
        and all(f'id="{i}"' in h for i in ids)
    )


def test_two_links_to_one_item_are_one_link(tmp_path):
    r = record(
        [(OCR_GATE, 'not reviewed'), (ADDED, '2 pages')],
        [('Intake', [('- OCR text added on 2 pages', 'intake:ocr')])],
        intake={'ocr': {'pages_with_ocr_text': [1, 2], 'mode': 'skip'}, 'review': {}},
    )
    g = glance(r)
    assert [a['item'] for a in row(g, 'OCR text not reviewed')['also']] == [row(g, 'OCR text not reviewed')['item']]
    _, h = page(tmp_path, r)
    at = h[h.index('OCR text not reviewed</div>') :]
    at = at[: at.index('</li>')]
    assert at.count('<a ') == 1 and 'class="links"' not in at


# ------------------------------------------------------------------ "Show" and "Search" on the page itself
def script(tmp_path, body):
    from test_dates import js_runner, js_file_cmd

    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    here = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(here, 'test_report_layout.py'), encoding='utf-8').read()
    dom = src[
        src.index('var timers = [], nextId = 1;') : src.index("var issues = makeEl('table', {id: 'issues'});")
    ]  # that file's small page
    rh = open(H.__file__, encoding='utf-8').read()
    a = rh.index("  var t = document.getElementById('issues')")
    snippet = rh[a : rh.index('  // the page strip:', a)]
    js = (
        dom.replace(
            "(sel === '.more-link'",
            "(sel === 'ul.links li + li .vh' && c.getAttribute('data-second')) ||\n              (sel === '.more-link'",
        )
        + r"""
function el(tag, id, a) { var e = makeEl(tag, Object.assign({id: id}, a || {})); byId[id] = e; return e; }
var byId = {}, document = {getElementById: function (id) { return byId[id] || null; }};
var issues = el('table', 'issues'), both = mkRow('check ai', 'structure', 1, 'Document title to confirm', null, ''), ai = mkRow('ai', 'headings', 1, 'Two headings share a level', null, 'PDF 9'), chk = mkRow('check', 'tables', 1, 'Empty tables found', null, 'PDF 4');
both.cells[3].children.push(makeEl('span', {'class': 'vh', 'data-second': '1'}, ': Name taken from the file'));
issues.children = [both, ai, chk]; el('div', 'filterbox'); el('p', 'defempty'); el('div', 'isswrap');
var topics = el('div', 'topicbox'), btn = {}; [['', 'All'], ['structure', 'Tags'], ['headings', 'Headings']].forEach(function (x) { btn[x[0]] = makeEl('button', {'data-topic': x[0], 'data-label': x[1], 'aria-pressed': x[0] ? 'false' : 'true'}, x[1]); topics.children.push(btn[x[0]]); });
var sel = el('select', 'kind'), opt = {}; [['', 'All sources'], ['check', 'Automated Check'], ['ai','Deferred by the AI']].forEach(function (x) { var o = makeEl('option', {'data-label': x[1]}, x[1]); o.value = x[0]; opt[x[0]] = o; sel.options.push(o); });
sel.value = ''; var q = el('input', 'defq'), shown = el('span', 'shown'), res = {};
"""
        + snippet
        + r"""
function pick(k) { sel.value = k; sel.selectedIndex = ['', 'check', 'ai'].indexOf(k); sel.fire('change'); }
function find(v) { q.value = v; q.fire('input'); flushTimers(); }
function now(name) { res[name] = {on: [!both.hidden, !ai.hidden, !chk.hidden], shown: shown.textContent, options: [opt[''].textContent, opt.check.textContent, opt.ai.textContent]}; }
"""
        + body
        + '\n(typeof print === "function" ? print : console.log)(JSON.stringify(res));\n'
    )
    return json.loads(
        subprocess.run(js_file_cmd(js, tmp_path), capture_output=True, text=True, timeout=60, check=True).stdout
    )


def test_show_finds_a_joined_row_under_each_source_and_counts_it_once(tmp_path):
    r = script(
        tmp_path,
        "pick(''); now('all'); pick('check'); now('check'); pick('ai'); now('ai'); btn.structure.fire('click'); now('ai+topic'); find('headings'); now('nothing');"
        "find(''); pick(''); btn[''].fire('click'); find('taken from the file'); now('second'); pick('check'); now('second+check');",
    )
    assert (
        r['all']['on'] == [True, True, True]
        and r['second']['options'] == ['All sources (3)', 'Automated Check (2)', 'Deferred by the AI (2)']
        and r['all']['shown'].startswith('3 findings shown')
    )
    assert (
        r['check']['on'] == [True, False, True]
        and r['check']['shown'].startswith('2 findings')
        and r['ai']['on'] == [True, True, False]
        and r['ai']['shown'].startswith('2 findings')
    )
    assert (
        r['ai+topic']['on'] == [True, False, False]
        and r['ai+topic']['options'] == ['All sources (1)', 'Automated Check (1)', 'Deferred by the AI (1)']
        and r['nothing']['on'] == [False] * 3
    )
    assert (
        r['second']['on'] == [True, False, False] == r['second+check']['on']
    )  # by the words of the finding joined into it


# ------------------------------------------------------------------ the section numbers add up to the total
def test_the_section_numbers_add_up_to_the_total(tmp_path):
    r = titled(
        apply={
            'deferred': [
                {
                    'what': 'running head "A" (rule 1) hid nothing on PDF 3',
                    'page': 3,
                    'why': 'nothing was hidden by this rule',
                },
                {'what': 'caption', 'page': 7, 'why': '3 figures on page'},
            ]
        },
        validation_dropped=[{'where': 'rolemap', 'item': {'Fancy': 'P'}, 'why': 'unknown style'}],
    )
    r['sections'][-1]['items'].append(
        {
            'kind': 'li',
            'text': '- "aloha" on PDF 2',
            'id': 'deferred-by-the-ai-9',
            'key': 'lang:refused:0',
            'pages': [2],
        }
    )
    R, h = page(tmp_path, r)
    g = H.glance_of(R, core.load(os.path.join(R, 'record.json')))
    n = H.need_counts(r['sections'], g['issues'])
    assert (
        sum(n.values())
        == g['needs_person']['total']
        == int(re.search(r'<h2 id="other-h">Deferred <span class="cnt">\((\d+)\)', h).group(1))
        and len(n) > 1
    )


# ------------------------------------------------------------------ approvals: only what they cover, only while they hold (F1, F5)
def scanned(pages='', verdict='approved', rows=(), read=(3, 4), **rv):
    """A scanned book: OCR text on PDF 1 to 6, the AI's readings on some of them, and a verdict that names some pages or none."""
    v = {
        'verdict': verdict,
        'reviewer': 'Kim',
        'date': '2026-12-01',
        'recorded': '2026-12-01T10:00:00',
        'reads': ['Korean'],
        **({'pages': pages} if pages else {}),
    }
    n = len(read)
    what = f'{n} CJK pages read by the AI'
    return record(
        [
            (CJK, 'not yet checked: ' + G.pages_text(list(read))),
            (ADDED, '6 pages'),
            *([] if verdict == 'approved' else [(OCR_GATE, 'not reviewed')]),
            *rows,
        ],
        [('Intake', ['- OCR text added on 6 pages']), (G.LEFT_TITLE, [f'- {what}'])],
        pages=6,
        intake={
            'ocr': {'pages_with_ocr_text': [1, 2, 3, 4, 5, 6], 'mode': 'skip'},
            'review': {'ocr_text_approved': v, **rv},
        },
        apply={
            'page_readings': [{'page': p, 'kind': 'cjk'} for p in read],
            'deferred': [
                {
                    'what': what,
                    'pages': list(read),
                    'why': 'AI text is a draft: a person who reads Korean checks each page',
                }
            ],
        },
    )


closed = lambda monkeypatch: monkeypatch.setattr(
    G, 'ocr_not_covered', lambda *a: False
)  # the record of what an approval covers has its own tests (test_ocr_approval_text.py)


def test_an_approval_of_the_whole_text_closes_its_rows(monkeypatch):
    closed(monkeypatch)
    g = glance(scanned())
    assert not [t for t in texts(g) if 'page' in t.lower() and ('AI' in t or 'OCR text' in t)], texts(g)


@pytest.mark.parametrize(
    'pages, left',
    [('3-4', ['added']), ('3', ['added', 'read']), ('1-6', []), ('1, 2, 3–6', []), ('5', ['added', 'read'])],
)
def test_an_approval_of_some_pages_closes_only_the_rows_of_those_pages(monkeypatch, pages, left):
    closed(monkeypatch)
    g = glance(scanned(pages))
    t = ' | '.join(texts(g))
    assert ('not checked them yet' in t or 'not yet checked' in t) is ('read' in left) and (
        'OCR text was added' in t or 'machine' in t or '6 pages' in t
    ) is ('added' in left), t


@pytest.mark.parametrize('why', ['not approved', 'sent to a language reader', None])
def test_any_other_verdict_closes_nothing(monkeypatch, why):
    closed(monkeypatch)
    r = scanned(verdict=why)
    if why is None:
        r['intake']['review']['ocr_text_approved'] = None
    assert row(glance(r), G.FAIL_LABEL[CJK])


def test_an_approval_that_ended_closes_nothing(monkeypatch):
    monkeypatch.setattr(G, 'ocr_not_covered', lambda *a: True)
    assert row(glance(scanned()), G.FAIL_LABEL[CJK])


def test_an_approval_closes_no_other_row(monkeypatch):
    closed(monkeypatch)
    other = [
        ('Characters with no Unicode value (checklist 3.6)', '3 read-aloud characters'),
        ('No empty tables', '1 empty table'),
        ('OCR words: every printed spelling attached', '2 of 5 · 3 not read by the AI'),
    ]
    assert len(glance(scanned(rows=other))['issues']) == 3


def test_an_existing_ocr_layer_s_row_goes_with_the_approval_of_the_whole_text():  # F5: two sample books keep the row no longer
    v = {'verdict': 'approved'}
    name = 'Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1)'
    assert (
        W.closed_by(name, v)
        and W.covers(v, [])
        and not W.covers({**v, 'pages': '1'}, [1, 2])
        and not W.covers({**v, 'pages': '1'}, [])
    )
    assert not W.closed_by('Text layer agrees with OCR of the page (checklist 1.2)', v)


def test_the_hawaiian_row_goes_only_with_a_reader_of_hawaiian():  # F4
    assert (
        not W.closed_by(G.HAW_ROW, {'reads': ['Korean']})
        and W.closed_by(G.HAW_ROW, {'reads': ['Hawaiian']})
        and not W.closed_by(G.HAW_ROW, {})
    )


# ------------------------------------------------------------------ findings that had no row (F2, F7)
def test_sections_and_text_read_out_of_place_have_a_row():
    so = {
        'flagged': [{'page': 4}, {'page': 5}, {'page': 9, 'new': True}],
        'late': [{'page': 20, 'after': 50, 'figure': True}, {'page': 21, 'after': 52}, {'page': 30, 'after': 41}],
    }
    g = glance(
        record([], [("WCAG checks veraPDF doesn't cover", ['- 1.3.2 x'])], verify={'wcag': {'section_order': so}})
    )
    a, b = (
        row(g, 'Sections read away from their printed place already in the original (2)'),
        row(g, 'Text or figures read far after their printed page (3 places, 1 with figures)'),
    )
    assert (
        a['pages'] == [4, 5]
        and 'The pipeline did not put these out of place.' in a['note']
        and b['pages'] == [20, 21, 30]
        and 'The furthest are read after PDF 52.' in b['note']
    )
    assert {x['topic'] for x in (a, b)} == {'Reading Order'} and all(x['where']['n'] == 1 for x in (a, b))


def test_pages_that_only_partly_agree_keep_both_rows():  # the AI's row on PDF 18 to 23, the late row on three of them
    late = {'late': [{'page': p, 'after': 40} for p in (18, 23)]}
    g = glance(
        record(
            verify={'wcag': {'section_order': late}},
            workorder={'deferrals': [{'what': 'The notes are read after the index', 'page_range': [18, 23]}]},
        )
    )
    assert len(g['issues']) == 2 and 'joined' not in g


def test_the_late_row_takes_in_the_refused_move_and_says_the_true_reason():  # F3: "no section was found out of place" beside a list that finds it
    r = record(
        verify={'wcag': {'section_order': {'late': [{'page': 20, 'after': 50}, {'page': 21, 'after': 50}]}}},
        validation_dropped=[
            {
                'where': 'move_section[0]',
                'item': {'pages': [20, 21], 'why': 'The table stands on the page before.'},
                'why': 'the audit finds no section read out of place on PDF 20',
            }
        ],
    )
    g = glance(r)
    x = row(g, 'Text or figures read far after')
    assert len(g['issues']) == 1 and x['also'][0]['src'] == 'dropped:move_section'
    assert (
        "check for moves doesn't cover short sections like this one" in x['note']
        and 'no section was found out of place there' not in x['note']
        and x['note'].count('Check the reading order') == 0
    )
    r['verify'] = {}
    assert (
        'The reason: no section was found out of place there.'
        in row(glance(r), 'A section the AI wanted to move')['note']
    )


@pytest.mark.parametrize(
    'where, item, why, says, topic',
    [
        (
            'artifacts.text_rules[2]',
            {'label': 'Part One', 'pages': [3, 9, 5]},
            'bad page range',
            [
                'A rule for hiding running heads or page numbers was not used: "Part One"',
                'its pages are not in rising order',
                'Mark the running heads and page numbers among them as decoration in the PDF.',
            ],
            'Page Furniture',
        ),
        (
            'toc[0]',
            [7],
            'toc: bad page range',
            [
                "The AI's decision on a contents page was not used",
                'Check that the contents page is tagged as a table of contents.',
            ],
            'Headings and Contents',
        ),
        (
            'move_section[0]',
            {'pages': [4, 6], 'why': 'It belongs above.'},
            'the audit finds no section read out of place',
            [
                'A section the AI wanted to move was left where it is',
                'The AI said: It belongs above.',
                'Check the reading order there.',
            ],
            'Reading Order',
        ),
        (
            'ocr_words[1]',
            {'id': 1, 'reads': 'house'},
            'too different from the OCR text to be a misreading',
            [
                "The AI's reading of a misread word was not used",
                'The AI read: "house".',
                'correct them in the OCR text',
            ],
            'OCR and Text',
        ),
        (
            'rolemap',
            {'Fancy': 'P'},
            'unknown style',
            ['A tag name the AI gave was not used', 'Style in the PDF: "Fancy".', 'the document has no such style'],
            'Tags and Structure',
        ),
        (
            'something new',
            {},
            'a reason with no entry here',
            ['A decision by the AI was not used', 'a reason with no entry here', 'Check the pages named.'],
            'Other',
        ),
    ],
)
def test_each_kind_of_decision_left_out_has_a_row(where, item, why, says, topic):
    x = glance(record(validation_dropped=[{'where': where, 'item': item, 'why': why}]))['issues'][0]
    assert all(s in x['text'] + ' ' + x['note'] for s in says) and x['topic'] == topic and x['kind'] == 'executor', x


def test_a_contents_page_built_since_has_no_row():
    r = record(validation_dropped=[{'where': 'toc[0]', 'item': [7], 'why': 'bad page range'}])
    assert glance(r)['issues'][0]['pages'] == [7]
    r['apply'] = {'contents': {'built': [{'page': 7}]}}
    assert not glance(r)['issues']
    r['validation_dropped'].append({'where': 'toc[1]', 'item': [], 'why': 'bad page range'})
    assert len(glance(r)['issues']) == 1  # one with no page is not known to be built


def test_a_dropped_reading_names_the_word_and_its_pages():  # recorded since #227
    ds = [{'where': 'ocr_words[0]', 'item': {'id': 0, 'reads': 'house'}, 'text': 'h0use', 'pages': [3, 5], 'why': 'x'}]
    x = glance(record(validation_dropped=ds))['issues'][0]
    assert (
        x['pages'] == [3, 5]
        and 'The AI read "h0use" as "house". Up to three pages are named for each word.' in x['note']
    )


def test_the_validator_records_the_word_and_its_pages():
    from test_workorder_check import digest

    dg = digest()
    dg['ocr_words'] = [{'id': 1, 'text': 'h0use', 'count': 2, 'pages': [3, 5]}]
    dropped = workorder_check.check({'ocr_words': {'1': 'something', '9': 'house'}}, dg, set(), {1})
    assert [(d['item']['id'], d.get('text'), d.get('pages')) for d in dropped] == [
        ('1', 'h0use', [3, 5]),
        ('9', None, None),
    ]


def test_an_older_record_with_no_list_of_dropped_decisions_has_no_such_row():
    assert not glance(record())['issues'] and not glance(record(validation_dropped=None))['issues']


# ------------------------------------------------------------------ the pipeline's rows in plain words
TOP = 'nothing was hidden by this rule'


@pytest.mark.parametrize(
    'what, says',
    [
        ('running head "Part One" (rule 3) hid nothing on PDF 3–9', '"Part One" not found on PDF 3–9'),
        ('running head "Part One" (rule 3) left visible on PDF 3', '"Part One" left visible on PDF 3'),
        ('text rule "Part One" matched no text on PDF 3–9', '"Part One" not found on PDF 3–9'),
        ('running head "Part One" could not be hidden on PDF 3', '"Part One" left visible on PDF 3'),
        ('running foot "Part One" (rule 1) hid nothing on PDF 3', 'Running foot "Part One" not found on PDF 3'),
    ],
)
def test_a_hiding_rule_s_row_says_not_found_or_left_visible(what, says):
    x = glance(record(apply={'deferred': [{'what': what, 'page': 3, 'why': TOP}]}))['issues'][0]
    assert says in x['text'] and 'rule 3' not in x['text'] and x['topic'] == 'Page Furniture', x['text']


def test_the_rows_fold_and_the_two_kinds_stay_apart():
    ds = [
        {'what': f'running head "{t}" (rule {n}) {w} on PDF {n}', 'page': n, 'why': TOP}
        for n, (t, w) in enumerate(
            [
                ('A', 'hid nothing'),
                ('B', 'hid nothing'),
                ('C', 'left visible'),
                ('D', 'left visible'),
                ('E', 'left visible'),
            ],
            3,
        )
    ]
    out = TP.fold_issues(glance(record(apply={'deferred': ds}))['issues'])
    assert (
        sorted((r['count'], r['folded'], len(r['originals'])) for r in out) == [(2, True, 2), (3, True, 3)]
        and len({r['text'] for r in out}) == 2
    )


def test_a_rule_s_number_is_not_shown():
    assert (
        W.rule_words(
            'Running heads: rule 7 ("Part One", PDF 3–9) on PDF 11; rule 8 ("Two", PDF 12 (printed 2)) on PDF 14'
        )
        == 'Running heads: "Part One" on PDF 11 (hidden on PDF 3–9); "Two" on PDF 14 (hidden on PDF 12 (printed 2))'
    )


def test_a_reason_is_said_once_and_a_new_one_is_kept():
    kept = 'its tag holds other text too (3 lines); the line is split across tags (1 line)'
    assert W.why('x', kept) == W.KEPT
    assert W.why('x', 'a reason no one has written down yet') == 'A reason no one has written down yet.' and W.why(
        'elements still outside the Document', ''
    ).startswith("These tags stand outside the document's main tag")
    assert W.whys(
        'x', [TOP, TOP], 300
    ) == W.MISS + ' The rule covers 300 pages, so look at a few of them first.' and W.whys(
        'caption', ['3 figures on page', '2 figures on page']
    ).startswith('Each of these pages has several figures')


@pytest.mark.parametrize(
    'end', ['', '. A person who reads the language compares the reading with the page']
)  # today's log and an older one
def test_characters_not_placed_ends_with_what_to_do(end):
    x = glance(
        record(
            apply={
                'deferred': [
                    {
                        'what': 'Characters of AI readings not placed (1 pages)',
                        'pages': [3],
                        'why': f"part of the AI's reading could not be placed in the OCR text, so a screen reader doesn't read it: PDF 3, 4 of 90{end}",
                    }
                ]
            }
        )
    )['issues'][0]
    assert (
        x['note'].endswith('Correct the OCR text there.')
        and 'A person who reads' not in x['note']
        and 'PDF 3, 4 of 90. Correct' in x['note']
    )


def test_who_reads_the_language_is_said_once():
    ex = it(
        'exec:2 CJK pages read by the AI',
        '2 pages read',
        [3, 4],
        note='The text the AI read is a draft. A person who reads Korean compares each page with the scan before the book ships.',
    )
    for head, says in (
        (
            'Pages: a person who reads the language has not checked them yet',
            'The text the AI read is a draft. Compare each page with the scan.',
        ),
        (
            'Pages: a person who reads the language has not compared them against the scan',
            'The text the AI read is a draft.',
        ),
        ('OCR text to check: 2 pages', ex['note']),
    ):
        out, _ = J.join([it(f'check:{CJK}', head, [3, 4]), copy(ex)])
        assert out[0]['note'] == says


def test_what_apply_py_refused_is_counted_by_kind_with_its_pages(tmp_path):
    ap = {
        'rejected': [
            {'op': 'artifact 5 0 R', 'why': 'element is not a single marked-content run', 'page': 4},
            {'op': 'artifact 6 0 R', 'why': 'element is not a single marked-content run', 'page': 6},
            {'op': 'alt 7 0 R', 'why': 'alt text on the page scan repeats the text'},
        ],
        'failed': [{'op': '/S 8 0 R', 'error': 'KeyError', 'page': 9}],
    }
    x = row(
        glance(record([(G.APPLIED_ROWS[0], '3 rejected · 1 failed (listed under "Decisions Not Applied")')], apply=ap)),
        'Work-order decisions not applied',
    )
    assert x['pages'] == [4, 6, 9]
    assert (
        "2 texts to hide as running heads, page numbers or other decoration (the tag holds more than that one piece of text) · 1 alt text (it repeats the page's own text) · 1 change of tag type (the step stopped with an unexpected error, so a person inspects the PDF and the run log)"
        in x['text']
    )


def test_the_language_tags_are_one_row(tmp_path):
    items = [(f'- "w{n}" on PDF {n}', f'lang:refused:{n}', [n]) for n in (2, 3)]
    r = record([(G.APPLIED_ROWS[0], '0 rejected · 0 failed · 5 language tags not placed')], [('Language Tags', items)])
    g = glance(r)
    x = g['issues'][0]
    assert (
        len(g['issues']) == 1
        and (x['text'], x['n'], x['pages']) == ('5 language tags not placed (2 of them are listed)', 2, [2, 3])
        and g['needs_person']['total'] == 2 == g['needs_person']['language_unplaced']
    )
    assert (
        '(0 deferred by the AI · 2 deferred by the pipeline, including 2 language tags not placed · 0 CHECK rows)'
        in '\n'.join(G.glance_md(g))
    )
    _, h = page(tmp_path, r)
    assert 'Deferred <span class="cnt">(2)</span>' in h and '>Languages (2)</button>' in h


def test_no_language_tags_no_count_of_them():
    assert 'language_unplaced' not in glance(record())['needs_person']


# ------------------------------------------------------------------ pages: named when the record knows them
def test_pages_come_from_the_record():
    ve = {'fonts': {'no_ToUnicode_pages': [3, 4], 'not_embedded_pages': [8]}}
    r = record(
        [
            ('Fonts: embedded and mapped to Unicode', '1 not embedded · 2 without ToUnicode'),
            ('Figures: no AI alt text on a page scan quotes the printed page', '2 alt texts'),
            (
                'Text layer agrees with OCR of the page (checklist 1.2)',
                'only 1 scanned sample page could be compared (PDF 5)',
            ),
        ],
        verify=ve,
        apply={'alt_quotes_page_text': [{'page': 11}, {'page': 12}, {'page': 13, 'decision': 'kept', 'by': 'Kim'}]},
        intake={'ocr_layer_test': {'pages': [{'page': 5}, {'page': 20}]}},
    )
    g = glance(r)
    assert [x['pages'] for x in g['issues']] == [[3, 4, 8], [11, 12], [5, 20]], texts(g)


def test_a_row_that_lists_only_its_first_figures_says_that_more_follow(tmp_path):
    name = 'Figures: none below 150 ppi'
    det = '30 of 40 below 150 ppi: PDF 2 (90), PDF 5 (80); and 28 more'
    x = glance(record([(name, det)]))['issues'][0]
    assert x['pages_text'] == 'PDF 2, PDF 5, and 28 more figures on PDF 5 or later'
    r = record([(name, det)], low_resolution={'pages': [2, 5, 9, 14, 20, 31]})
    x = glance(r)['issues'][0]
    assert x['pages'] == [2, 5, 9, 14, 20, 31] and 'more_places' not in x  # the record names all of them
    _, h = page(tmp_path, r)
    tr = cells(h, x['text'][:12])
    assert (
        '<summary>All Pages</summary>' in tr[3]
        and all(f'>PDF&nbsp;{p}</a>' in tr[3] for p in x['pages'])
        and ' and ' not in plain(tr[3])
    )


def pdf(*ps):
    return ', '.join(f'PDF {p} (printed {p - 1})' if isinstance(p, int) else f'PDF {p}' for p in ps)


@pytest.mark.parametrize(
    'raw, says',
    [
        (
            f'Read by the AI: compare {pdf(2, 5, 7, 9)} against the scan',
            'Read by the AI: compare 4 pages against the scan',
        ),
        (f'Read by the AI: compare {pdf(2, 5, 7)} against the scan', None),
        ('Hidden on PDF 25–167 (printed 12–154)', None),  # up to three, and one range, stay
        (
            f'Tables: 2 likely ({pdf(2, 5)}) · 6 unclear ({pdf(7, "9–12", 14, 20)})',
            f'Tables: 2 likely ({pdf(2, 5)}) · 6 unclear (7 pages)',
        ),
        (f'Labels (4: {pdf(2, 5, 7, 9)}); more', 'Labels (4 pages); more'),
        (f'Labels (6: {pdf(2, 5, 7, 9)}); more', 'Labels (6 on 4 pages); more'),
        (f'4 PDF pages hold two printed pages ({pdf(2, 5, 7, 9)}); more', '4 PDF pages hold two printed pages; more'),
        (
            f'Notes marked * on 4 pages are not tagged as notes: {pdf(2, 5, 7, 9)}',
            'Notes marked * on 4 pages are not tagged as notes',
        ),
        (f'14 notes ({pdf(2, 5, 7, 9)})', '14 notes (4 pages)'),
        (
            f'Doubtful: 8% on 8 sample pages; pages over 5%: {pdf(2, 5, 7, 9)}',
            'Doubtful: 8% on 8 sample pages; pages over 5%: 4',
        ),
        (f'Lists ({pdf(2, 5, 7, 9)} and 3 more)', 'Lists (more than 4 pages)'),
        (
            f'Lists ({pdf(2, 5, 7, 9)} and 2 more pages)',
            'Lists (6 pages)',
        ),  # "3 more" are places: their pages are not known
        (
            'Low: 96 ppi on PDF 2; 2 figures at 96 ppi on PDF 5; 96 ppi on PDF 7 (printed 6); 96 ppi on PDF 9; and 10 more',
            'Low: 96 ppi on 4 pages; and 10 more figures',
        ),
        ('Low: 99 ppi on PDF 2; 96 ppi on PDF 5; 144 ppi on PDF 7; 101 ppi on PDF 9', 'Low: 96 to 144 ppi on 4 pages'),
    ],
)
def test_more_than_three_pages_in_a_row_s_sentence_become_their_number(raw, says):
    t, named = H.count_pages(raw, [2, 5, 7, 9, 20, 21])
    assert t == (says or raw) and named <= H.page_refs(raw) and H.page_refs(raw) <= named | H.page_refs(t)


def test_a_list_that_counts_pages_nobody_names_stays():
    t = f'Lists ({pdf(2, 5, 7, 9)} and 12 more pages)'
    assert H.count_pages(t, [2, 5]) == (t, set())


def test_every_page_a_sentence_no_longer_names_stands_in_all_pages(tmp_path):
    ps = [2, 5, 7, 9, 14]  # the pipeline's row holds two of them only
    r = record(
        [(CJK, f'compare {pdf(*ps)} against the scan')],
        [(G.LEFT_TITLE, [f'- Notes left on {pdf(*ps)}: z'])],
        apply={'deferred': [{'what': f'Notes left on {pdf(*ps)}', 'pages': [2, 5], 'why': 'z'}]},
        workorder={'deferrals': [{'what': f'Look at {pdf(*ps)}.'}]},
    )
    R, h = page(tmp_path, r)
    md = open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    assert pdf(*ps) in md and pdf(*ps) in '\n'.join(G.glance_md(glance(r)))  # review.md keeps them
    n = 0
    for tr in re.findall(r'<tr data-kind="(?!ai).*?</tr>', h, re.S):
        tds = re.findall(r'<td[^>]*>(.*?)</td>', tr.replace('&nbsp;', ' '), re.S)
        if '5 pages' not in plain(tds[0]):
            continue
        n += 1
        assert (
            not re.search(r'PDF \d', plain(tds[0]) + plain(tds[3]))
            and '<summary>All Pages</summary>' in tds[2]
            and all(f'href="#pg-{p}"' in tds[2] for p in ps)
        ), tr
    assert n == 2
    ai = cells(h, 'Look at')
    assert all(
        f'PDF {p} (printed {p - 1})' in plain(ai[1]).replace('&nbsp;', ' ') for p in ps
    )  # the AI's own sentence stays as written


STRUCT = (
    f'Structure to check: contents page not tagged as contents ({pdf(8, 10)}); notes tagged as lists, not as notes ({pdf(92, 97, "100–101", 119)} and 1 more); '
    f'chapter labels read apart from their titles (6: {pdf(16, 19, 32, 45)} and 2 more pages)'
)


@pytest.mark.parametrize(
    'raw, says',
    [
        (
            f'Printed tables with no table tag: 9 likely printed tables with no table tag ({pdf(2, 5)}) · 6 areas tabular in part, unclear ({pdf(7, "9–12", 14, 20)})',
            [
                ('9 likely printed tables with no table tag', {2, 5}, ''),
                ('6 areas tabular in part, unclear', {7, 9, 10, 11, 12, 14, 20}, ''),
            ],
        ),
        (
            f'Existing OCR text layer may not match: doubtful: 11.7% on 9 sample pages; pages over 5%: {pdf(26, 35)}; diacritics missing from the layer (222 marked vowels read, 0 in the layer: {pdf(12, 17)})',
            [('Pages over 5%', {26, 35}, ''), ('Diacritics missing from the layer', {12, 17}, '')],
        ),
        (
            STRUCT,
            [
                ('Contents page not tagged as contents', {8, 10}, ''),
                ('Notes tagged as lists, not as notes', {92, 97, 100, 101, 119}, '1 more'),
                ('Chapter labels read apart from their titles', {16, 19, 32, 45}, '2 more pages'),
            ],
        ),
        (f'Notes left on {pdf(2, 5, 7, 9)}', []),
        ('Nothing here; or here', []),
    ],
)
def test_each_page_list_of_a_sentence_keeps_its_own_words(raw, says):
    assert H.page_lists(raw) == says


def all_pages(h, start):
    return [
        plain(x).replace('&nbsp;', ' ')
        for x in re.findall(
            r'<li>(.*?)</li>', re.search(r'<details class="allpg">.*?</details>', cells(h, start)[3], re.S)[0], re.S
        )
    ]


def test_all_pages_has_a_line_for_each_list_and_says_what_belongs_to_none(tmp_path):
    ps = [8, 10, 16, 19, 32, 45, 92, 97, 100, 101, 119]

    def rows_of(name, extra):
        return all_pages(
            page(
                tmp_path,
                record(
                    (),
                    [(G.LEFT_TITLE, [f'- {STRUCT}: z'])],
                    pages=200,
                    apply={'deferred': [{'what': STRUCT, 'pages': ps + extra, 'why': 'z'}]},
                ),
                name,
            )[1],
            'Structure',
        )

    got = rows_of(
        'a', [50, 60, 61]
    )  # three pages more than the lists name, and two lists count some: whose they are is not known
    assert [x.split(':')[0] for x in got] == [
        'Contents page not tagged as contents',
        'Notes tagged as lists, not as notes',
        'Chapter labels read apart from their titles',
        'Other pages',
    ]
    assert (
        got[1].endswith(', and 1 more')
        and got[2].endswith(', and 2 more pages')
        and got[3] == 'Other pages: PDF 50 , PDF 60 – 61'
    )
    r = record(
        [
            (
                'Printed tables have table tags',
                f'2 likely ({pdf(2, 5)}) · 7 unclear ({pdf(7, 9, 14, 20, 22)} and 2 more pages)',
            )
        ],
        verify={'x': 1},
    )
    h = page(tmp_path, r, 'b')[1]
    assert [x.split(' :')[0].split(':')[0] for x in all_pages(h, 'Printed tables')] == [
        '2 likely',
        '7 unclear',
    ] and '7 unclear (7 pages)' in plain(cells(h, 'Printed tables')[1])
    one = page(tmp_path, record([(CJK, f'compare {pdf(2, 5, 7, 9, 14)} against the scan')]), 'c')[1]
    t = cells(one, 'Chinese')[3]
    assert '<ul>' not in t and '<summary>All Pages</summary>' in t


def test_a_printed_report_opens_all_pages():
    css = open(os.path.join(os.path.dirname(H.__file__), 'review', 'report-page.css'), encoding='utf-8').read()
    assert re.search(
        r'@media print \{.*?\.allpg::details-content \{content-visibility:visible;display:block;height:auto\}',
        css,
        re.S,
    )


def test_verapdf_names_the_pages_of_its_first_places_and_says_so():
    va = {
        'totals': {'wcag_failed_rules': 1, 'wcag_failed_checks': 900},
        'rules': [
            {'id': '7.1-3', 'scope': 'wcag', 'failed': 900, 'pages': [2, 3], 'description': 'Content is neither tagged'}
        ],
    }
    x = next(
        x
        for x in glance(
            record([('veraPDF WCAG 2.2 (machine): no WCAG failures', '1 rule')], verapdf={'before': va, 'after': va})
        )['issues']
        if x['src'] == 'vera:7.1-3'
    )
    assert (
        x['note'].startswith(
            'The pages named hold the first 20 of the 900 places. Others can stand on other pages. Tag the content listed'
        )
        and x['all_shown'] is False
    )


# ------------------------------------------------------------------ names and small wording
@pytest.mark.parametrize(
    'raw, says',
    [
        ('Untagged content: 5 on PDF 3 · 0 objects · 2 paths', 'Untagged content: 5 on PDF 3 · 2 paths'),
        ('Pages: 1 captions left', 'Pages: 1 caption left'),
        ('Checks: 0 of 5 · 1 left', 'Checks: 0 of 5 · 1 left'),
        ('12 figures below 150 ppi', '12 figures below 150 pixels per inch (ppi)'),
        ('x: 3 H1', 'x: 3 headings at level 1'),
        ('x (page: not on this tag)', 'x (the page is not known)'),
        (
            'OCR text added: 2 pages (machine OCR); Low-resolution scans',
            'OCR text added: 2 pages (machine OCR); low-resolution scans',
        ),
        ("Words: the saved reply's readings were not used: z", "Words: the AI's saved readings were not used: z"),
    ],
)
def test_a_row_s_own_words_are_tidied(raw, says):
    assert W.tidy(raw) == says


def test_the_ai_s_sentence_and_book_text_stay_as_written():
    t = 'Heading "1 captions" · 0 objects'
    assert glance(record(workorder={'deferrals': [{'what': t}]}))['issues'][0]['text'] == t


def test_an_older_page_uses_the_new_names_and_the_record_keeps_its_own(tmp_path):
    r = record(
        [('Executor applied every decision', '1 rejected · 0 failed')],
        [('Deferred by the executor', ['- caption (PDF 3): 2 figures on page'])],
        apply={
            'rejected': [{'op': 'alt 1', 'why': 'x'}],
            'deferred': [{'what': 'caption', 'page': 3, 'why': '2 figures on page'}],
        },
    )
    R, h = page(tmp_path, r)
    body = h[h.index('</style>') :]
    assert (
        not re.search('executor', re.sub(r'<[^>]+>|<script.*?</script>', ' ', body[: body.index('<script')]), re.I)
        and 'Deferred by the Pipeline' in body
    )
    assert (
        'Executor applied every decision' in (open(os.path.join(R, 'review.md'), encoding='utf-8').read())
        and TP.for_check(G.APPLIED_ROWS[0], strict=True) == TP.for_check(G.APPLIED_ROWS[1], strict=True) == 'Checks'
    )


def test_both_names_of_the_applied_row_read_the_same():
    ap = {'rejected': [{'op': 'alt 1', 'why': 'x', 'page': 2}]}
    a, b = (glance(record([(n, '1 rejected · 0 failed')], apply=ap))['issues'][0] for n in G.APPLIED_ROWS)
    assert (a['text'], a['pages']) == (b['text'], b['pages'])


def test_a_pointer_row_is_not_counted():  # "Nothing deferred by the pipeline: 3" only repeats the section
    assert not glance(record([(n, '3 (listed below)') for n in G.POINTER_ROWS]))['issues'] and G.POINTER_ROWS


# ------------------------------------------------------------------ an older result, opened again (F8)
def test_an_older_result_is_renewed_on_the_page_and_in_review_md_together(tmp_path):
    from review import core as C

    r = titled()
    r['glance'] = {
        'schema': 'glance/0.7',
        'needs_person': {
            'total': 4,
            'ai_deferrals': 2,
            'executor_deferrals': 0,
            'check_rows': 2,
            'language_unplaced': 0,
        },
        'issues': [],
        'ship': [],
        'safety': [],
    }
    R, h = page(tmp_path, r)
    assert 'Deferred <span class="cnt">(3)</span>' in h  # the page works its numbers out again
    rec = C.load(os.path.join(R, 'record.json'))
    md = G.refresh(rec)
    assert '**Needs a person:** 3 (' in md and rec['glance']['needs_person']['total'] == 3


def test_the_command_that_records_the_evaluation_reads_results_of_the_version_before(
    tmp_path, capsys
):  # H4: run, not searched for its name
    import manual_checks as MC
    from test_evaluation import make_run

    R = make_run(tmp_path, True)
    p = os.path.join(R, 'record.json')
    rec = core.load(p)
    for schema, older in (('glance/0.7', False), (G.SCHEMA, False), ('glance/0.4', True)):
        rec['glance'] = {'schema': schema, 'ship': [], 'safety': [], 'issues': []}
        core.save(p, rec)
        MC.show(R)
        assert ('stored glance is older' in capsys.readouterr().out) is older, schema


# ------------------------------------------------------------------ what a person does about each row (H2)
def row_names():
    """Every "Automated Checks" row that can ask for a person: the ones report.py writes itself, and the lists it takes from lib/."""
    import ast
    import pipesrc
    from lib import contrast, intakerows

    texts = [text for text in pipesrc.under('report.py', 'lib').values() if 'ok(' in text or 'CHECK' in text]
    own = []
    for row in (node for text in texts for node in ast.walk(pipesrc.parsed(text))):  # (name, ok(…) or 'CHECK', …)
        if not isinstance(row, ast.Tuple) or len(row.elts) < 2:
            continue
        name, state = row.elts[:2]
        if ast.unparse(state) != "'CHECK'" and not ast.unparse(state).startswith('ok('):
            continue
        if isinstance(name, ast.JoinedStr):
            own.append(''.join(part.value if isinstance(part, ast.Constant) else '150' for part in name.values))
        elif isinstance(name, ast.Constant):
            own.append(name.value)
    assert len(set(own)) >= 66  # as many as there are: fewer means that some weren't found
    return sorted(
        {
            *own,
            *(n for n, _ in G.SAFETY),
            *G.GATE_ROWS,
            *G.APPLIED_ROWS,
            *G.FAIL_LABEL,
            *auditrows.NAMES,
            *intakerows.NAMES,
            contrast.ROW,
            G.HAW_ROW,
        }
        - G.POINTER_ROWS
    )


def test_every_kind_of_row_says_what_to_do():
    names = row_names()
    assert (
        len(names) > 75
        and 'Reading order: no page jumps back up a column (1.3.2)' in names
        and 'Figures: none below 150 ppi' in names
    )
    rules = [
        f'vera:{k}'
        for k, v in core.load(os.path.join(os.path.dirname(H.__file__), 'verapdf', 'rules.json'))['rules'].items()
        if v['scope'] == 'wcag'
    ]
    assert len(rules) > 60
    assert [
        s
        for s in [*(f'check:{n}' for n in names), *rules, 'exec:a row no one has written yet']
        if not W.to_do({'src': s, 'text': 'x', 'kind': 'check'})
    ] == []


def test_a_sentence_that_sends_a_person_to_a_part_of_the_app_names_one_that_is_there():
    import pipesrc

    root = os.path.dirname(H.__file__)
    app = ''.join(
        open(os.path.join(root, f), encoding='utf-8').read()
        for f in ('review/page.html', 'webapp/panel.js', 'report.py', 'report_html.py')
    ) + ''.join(pipesrc.under('review').values())
    said = {n for _, t in W.DO for n in re.findall(r'"([^"]+)"', t)} - {'Use Document Structure'}  # Adobe Acrobat's own
    assert len(said) > 8 and [n for n in said if n not in app] == []


def test_a_row_s_own_note_is_not_said_twice_and_the_ai_s_rows_keep_their_words():
    assert (
        W.to_do(it('exec:caption', 'x', note='The page has 2 figures. Group each caption with its figure.'))
        == ''
        == W.to_do(it('ai:0', 'The table has no headings'))
    )
    x = it('check:No empty tables', 'x', note='A first sentence.')
    once = W.advised(x)
    assert once.startswith('A first sentence. Correct the rows and cells') and W.advised({**x, 'note': once}) == once


def test_a_row_about_misread_words_says_once_to_compare_them():
    n = W.advised(
        it(
            'check:OCR words: every printed spelling attached',
            'x',
            note=f'The AI read "a". {W.DROPPED["ocr_words"][2]}',
        )
    )
    assert (
        n.count('Compare these words') == 1 and n.startswith('The AI read "a". Compare') and '"OCR Text" section' in n
    )


LAYER = 'Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1)'
TEXT = 'Text layer agrees with OCR of the page (checklist 1.2)'
WORK = 'Work order reviewed by a person before it was applied'
EMPTY = 'Empty tags removed when proven empty'


@pytest.mark.parametrize(
    'name, detail, says',
    [
        (
            LAYER,
            'closely matches a second machine reading: about 1 in 100 characters differ on a typical page (10 sample pages). No person has read it; diacritics missing from the layer (60 marked vowels read, 4 in the layer: PDF 2, PDF 5)',
            'Existing OCR text layer lacks marks such as ā or ō: 60 marked vowels read, 4 in the layer, on PDF 2, PDF 5. Apart from that it closely matches a second machine reading: about 1 in 100 characters differ on a typical page (10 sample pages). No person has read it',
        ),
        (
            LAYER,
            'usable: median character error 0.9% on 10 sample pages; diacritics missing from the layer (82 marked vowels read, 0 in the layer: PDF 5)',
            'Existing OCR text layer lacks marks such as ā or ō: 82 marked vowels read, 0 in the layer, on PDF 5. Apart from that it closely matches a second machine reading: median character error 0.9% on 10 sample pages',
        ),
        (
            LAYER,
            'not checked: no sample page could be scored',
            'Existing OCR text layer not compared with a fresh OCR reading: no sample page could be scored',
        ),
        (
            LAYER,
            'doubtful: about 7 in 100 characters differ on a typical page (9 sample pages)',
            'Existing OCR text layer may not match a fresh OCR reading: doubtful: about 7 in 100 characters differ on a typical page (9 sample pages)',
        ),
        (
            TEXT,
            'not enough pages scored',
            'Text layer not compared with OCR on enough pages: fewer than 5 sample pages could be compared',
        ),
        (
            TEXT,
            'not scored (too little text, or mostly CJK, on the sample pages)',
            'Text layer not compared with OCR of the page: too little text, or mostly CJK, on the sample pages',
        ),
        (
            TEXT,
            'doubtful: compare a few pages by eye',
            'Text layer may not match the scanned page: doubtful: compare a few pages by eye',
        ),
        (
            WORK,
            'Kim on May 1, 2026 · 3 changes · 1 accepted without review · 2 edits not accepted by the check · 3 gaps left open, 1 without a reason (see "x")',
            'Work order not approved: 1 decision not reviewed, 2 edits dropped by the check, 1 gap left without a reason (reviewed by Kim on May 1, 2026)',
        ),
        (
            EMPTY,
            '69 removed · 1 kept: something refers to them or they carry an attribute (PDF 5)',
            '1 empty tag kept (69 removed): something refers to it, or it carries settings of its own (PDF 5)',
        ),
        (
            EMPTY,
            '5 removed · 1 empty heading(s) with no heading text on their page',
            '1 empty heading removed, with no text for it found on the page',
        ),
        ('No empty tables', 'not checked', 'No empty tables: not checked'),
        (
            'Every page looks the same as the original',
            'not checked',
            'Every page looks the same as the original: not checked',
        ),
        ('No link whose only text is a URL', 'not checked', 'No link whose only text is a URL: not checked'),
    ],
)
def test_a_headline_never_says_something_else_than_its_detail(name, detail, says):
    """269r: a fixed headline ("may not match", "not approved by a person") stood before a detail that said the opposite."""
    assert says in texts(glance(record([(name, detail)])))


def test_a_work_order_not_approved_stands_with_its_step(tmp_path):
    r = record(
        [(WORK, 'Kim on May 1, 2026 · 1 accepted without review')],
        review={
            'workorder': {
                'method': 'page',
                'reviewer': 'Kim',
                'date': '2026-05-01',
                'counts': {'accepted_unreviewed': 1},
            }
        },
    )
    _, h = page(tmp_path, r)
    assert 'Work order not approved: 1 decision not reviewed' in plain(h)
    with pytest.raises(AssertionError):
        cells(h, 'Work order not approved')  # under "To-Do", not in the table


def test_what_to_do_fits_the_case():
    """269r: a vertical book is read right page first; the kept empty tags and the headings that repeat have work of their own; "Structure to check" names it."""
    s = 'check:One printed page per PDF page (checklist 4.1, 6.1–6.4)'
    assert 'The right page must be read before the left one' in W.to_do(
        it(s, 'x, right half first (vertical CJK), on 2 of them')
    ) and 'The left page must be read before the right one' in W.to_do(it(s, 'x, left half first, on 2 of them'))
    assert 'only when nothing on the page belongs to it' in W.to_do(
        it(f'check:{EMPTY}', 'x')
    ) and 'may be right' in W.to_do(it('check:Headings: none empty, very long or repeated in a row (2.4.6)', 'x'))
    n = W.advised(
        it(
            'exec:Structure to check: x',
            'Structure to check: contents page not tagged as contents (PDF 8); bibliography pages with no entry tags (PDF 9)',
            note=W.why('Structure to check', 'the same result on the same PDF every time; each'),
        )
    )
    assert (
        'as a table of contents' in n
        and 'bibliography entry' in n
        and 'tag each note' not in n
        and n.count('Bring back an edited PDF') == 1
    )


def test_a_check_that_did_not_run_says_how_to_run_it():
    assert W.to_do(
        it('check:No empty tables', 'No empty tables: not checked')
    ) == W.RUN and 'veraPDF has to be installed' in W.to_do(
        it('check:veraPDF WCAG 2.2 (machine): no WCAG failures', 'veraPDF: not run')
    )


def test_a_book_without_an_ocr_text_section_is_not_sent_to_it():
    x = it('check:OCR words: every printed spelling attached', 'x')
    assert '"OCR Text"' in W.to_do(x) and W.to_do(x, ocr=False) == W.NO_OCR


def test_a_decision_left_out_says_which_one_before_its_reason():  # H1: on a row about more pages than its own
    r = record(
        verify={'wcag': {'section_order': {'late': [{'page': p, 'after': 50} for p in (20, 21, 30)]}}},
        validation_dropped=[
            {'where': 'move_section[0]', 'item': {'pages': [20, 21], 'why': 'It belongs above.'}, 'why': 'unknown'}
        ],
    )
    note = row(glance(r), 'Text or figures read far after')['note']
    assert 'A section the AI wanted to move was left where it is (PDF 20, PDF 21). ' in note and note.index(
        'was left where it is'
    ) < note.index('The reason: unknown')
    out, _ = J.join(
        [
            it('exec:Structure to check: 2 contents pages', 'x', [8, 9], note='Look there.'),
            it('dropped:toc', "The AI's decision on a contents page was not used", [9], note='The reason: z.'),
        ],
        lambda ps: 'PDF 9',
    )
    assert out[0]['note'] == "Look there. The AI's decision on a contents page was not used (PDF 9). The reason: z."


@pytest.mark.parametrize(
    'item, says',
    [  # H3: a reason of its own for each cause
        ({'pages': [3, 5, 9]}, 'the AI listed single pages where a first and a last page are expected'),
        ({'pages': [9, 3]}, 'its pages are not in rising order'),
        ({'pages': [3, 99]}, 'it names a page that is not in the PDF'),
        ({'pages': [0, 3]}, 'it names a page that is not in the PDF'),
        ({'pages': [5]}, 'it names one page where a first and a last page are expected'),
        ({'pages': [5, 5, 6]}, 'it names the same page twice'),
        ({'pages': '3-9'}, 'it does not name a first and a last page'),
        ({'pages': []}, 'it does not name a first and a last page'),
        ({}, 'it does not name a first and a last page'),
        (None, "the pages it names can't be used as given"),
    ],
)
def test_each_cause_of_a_bad_page_range_is_named(item, says):
    assert W.refused('bad page range', None, item, 60) == says
    assert (
        W.refused('the first page is after the last', None, item, 60) == 'the first page it names comes after the last'
    )


def test_the_page_range_error_of_the_review_page_says_what_a_rule_may_list():
    assert 'may also list three or more pages in rising order' in core.FIX['bad page range']


def test_a_spoken_text_refused_says_so_as_a_statement():
    assert (
        W.refused('the spoken text adds or changes words or punctuation') == 'it adds or changes words or punctuation'
    )


@pytest.mark.parametrize(
    'n, says',
    [(1, 'The figure has no alt text from this decision.'), (2, 'The figures have no alt text from these decisions.')],
)
def test_alt_text_refused_says_what_the_figure_has_now(n, says):  # H6
    ap = {
        'rejected': [
            {'op': f'alt {k} 0 R', 'why': 'alt text on the page scan repeats the text', 'page': 4} for k in range(n)
        ]
    }
    assert (
        says
        in row(
            glance(record([(G.APPLIED_ROWS[0], f'{n} rejected · 0 failed')], apply=ap)),
            'Work-order decisions not applied',
        )['note']
    )


def test_the_log_s_own_words_for_an_older_word_list_stay_in_the_log():  # H7
    a, b = (
        'the word list changed since (12 forms then, 9 now)',
        'the reply predates the OCR-word fingerprint, so its ids cannot be checked against the current word list',
    )
    assert (
        W.old_list(a) == f'{W.OLD_LIST} (12 words then, 9 now)'
        and W.old_list(b) == W.OLD_LIST == W.old_list('the word list changed since')
        and not re.search('fingerprint|predates|ids', W.old_list(b))
    )
    x = glance(record([(G.OCRW_ROW, f'0 of 4 · {b}; 4 suspect forms not read by the AI')]))['issues'][0]
    assert 'fingerprint' not in x['text'] + (x['note'] or '')


@pytest.mark.parametrize(
    'n, host, says',
    [
        (1, False, 'the place to move this section to was not found'),
        (0, True, 'no section was found on the pages the move names'),
        (3, True, '3 sections were found on the pages the move names, so the right one is not certain'),
    ],
)
def test_a_section_move_refused_says_why_in_words_in_new_and_older_logs(n, host, says):  # 269r F9
    for w in (
        W.section_why(n, host),
        f'{n} candidate sections, host found: {host}',
        f'move 2 (PDF 5–9): {n} candidate sections, host found: {host}',
    ):
        x = row(
            glance(
                record(
                    [(G.APPLIED_ROWS[0], '1 rejected · 0 failed')],
                    apply={'rejected': [{'op': 'move_section', 'why': w}]},
                )
            ),
            'Work-order decisions not applied',
        )
        assert x['text'].endswith(f': 1 section move ({says})') and 'candidate' not in x['text'] + (x['note'] or '')


BACK = 'Then bring the PDF back with "Bring back an edited PDF" on this book\'s run page.'


def left(what, why=None, **k):
    return row(
        glance(
            record(
                secs=[(G.LEFT_TITLE, [f'- {what}: {why or "z"}'])],
                apply={'deferred': [{'what': what, 'pages': [4], **({'why': why} if why else {}), **k}]},
            )
        ),
        what[:12],
    )


@pytest.mark.parametrize(
    'why',
    [
        'the rule matched it, but it was not hidden',
        'its tag holds other text too',
        'nothing was hidden by this rule on these pages',
        'the same result on the same PDF every time',
    ],
)
def test_a_note_that_sends_a_person_to_the_pdf_says_how_it_comes_back(why):  # 269r F10
    n = left('Running foot "x" left visible on PDF 4', why)['note']
    assert n.endswith('PDF. ' + BACK) or n.endswith('as decoration. ' + BACK), n
    assert n.count('Bring back an edited PDF') == 1


def test_how_the_pdf_comes_back_stands_before_what_the_ai_said():
    x = lambda n: W.advised({'src': 'wcag:1.3.2-late', 'text': 'Text read late', 'kind': 'check', 'note': n})
    assert (
        x("Move each back in the PDF's tags. The AI also names it: a figure stands apart.")
        == f"Move each back in the PDF's tags. {BACK} The AI also names it: a figure stands apart."
    )
    assert 'Bring' not in x(
        "Choose what fits. The AI said: correct the PDF's order."
    )  # the AI's words are no instruction


def test_decoration_is_said_once_however_many_reasons_ask_for_it():  # 269r F10: also in a log written before
    n = left(
        'Running head "x" still read near the top',
        'the line guard kept it: body text shares its tag (3 lines); check them on the page and mark them as decoration',
    )['note']
    assert n == f'{W.KEPT} {BACK}'
    n = left(
        'Running foot "x" left visible on PDF 4',
        'its tag holds other text too (2 lines); the rule matched it, but it was not hidden (1 line)',
    )['note']
    assert n.count('as decoration') == 1 and 'it was not hidden' in n
    n = left(
        'Lines near the top',
        'the rule names it, but it was not matched on this page (2 lines); check them on the page and mark them as decoration',
    )['note']
    assert n.endswith(f'mark them as decoration. {BACK}')  # its only instruction stays


@pytest.mark.parametrize(
    'k, says',
    [(8, 'The report lists these words at the end'), (40, 'The report lists the first 30 of these words at the end')],
)
def test_the_language_names_after_the_first_say_where_their_words_are(k, says):  # 269r F10
    x = left(f'{k} more language names whose words look like another language')
    assert x['note'].startswith(says) and '"Language names left for a person"' in x['note'] and x['pages'] == [4]


# ------------------------------------------------------------------ the sources: one name, and the "i" that explains them
@pytest.mark.parametrize('title', [G.LEFT_TITLE, *G.OLD_TITLES])
def test_the_pipeline_s_list_is_read_and_counted_once_under_each_of_its_names(tmp_path, title):
    old = {G.LEFT_TITLE: G.LEFT_ROW, **dict(zip(G.OLD_TITLES, G.OLD_ROWS))}[title]
    r = record(
        [(old, f'1 left (listed under "{H.TC(title)}")')],
        [(H.TC(title), [('- caption (PDF 3): 2 figures on page', 'exec:caption', [3])])],
        apply={'deferred': [{'what': 'caption', 'page': 3, 'why': '2 figures on page'}]},
    )
    R, h = page(tmp_path, r)
    g = H.glance_of(R, core.load(os.path.join(R, 'record.json')))
    assert g['needs_person'] == {'total': 1, 'ai_deferrals': 0, 'executor_deferrals': 1, 'check_rows': 0} and g[
        'issues'
    ][0]['where']['anchor'].endswith(SEC.slug(title))
    text = plain(re.sub(r'<script.*?</script[^>]*>|<style.*?</style>', ' ', h, flags=re.S | re.I))
    assert (
        'Deferred by the pipeline' in text
        and 'Deferred by the Pipeline' in text
        and not [t for t in G.OLD_TITLES if t.lower() in text.lower()]
    )
    assert '1 deferred by the pipeline' in G.refresh(
        core.load(os.path.join(R, 'record.json'))
    )  # review.md, when it is written again
    H.summary_html(str(tmp_path))
    s = (tmp_path / 'summary.html').read_text(encoding='utf-8')
    assert '1 deferred by the pipeline' in s and not [t for t in G.OLD_TITLES if t.lower() in s.lower()]


def about(h):
    """The "i"'s box as [heading, sentence, …], or [] when the page has none."""
    m = re.search(r'<div class="srcpop" id="srcpop" popover="manual">(.*?)</div>', h, re.S)
    return [plain(x) for x in re.findall(r'<(?:h3|p)>(.*?)</(?:h3|p)>', m.group(1), re.S)] if m else []


def test_the_i_explains_the_sources_this_book_has(tmp_path):
    _, h = page(tmp_path, titled())
    got = about(h)
    assert got[0] == 'Where These Findings Come From' and [x.split(' :')[0].split(':')[0] for x in got[1:]] == [
        'Automated Check',
        'Deferred by the AI',
    ]
    ctrl = h[h.index('All sources (') :]
    assert (
        ctrl.index('</select>') < ctrl.index('aria-label="About the sources"') < ctrl.index('type="search"')
    )  # after the "Show" list, before "Search"


def test_a_book_with_one_source_names_it_with_the_i_after_it(tmp_path):
    _, h = page(
        tmp_path, record([('No empty tables', '1 empty table on PDF 4'), ('No empty tags', '2 empty tags on PDF 5')])
    )
    got = about(h)
    assert (
        'Source: Automated Check<button type="button" class="src-i"' in h and 'All sources (' not in h and len(got) == 2
    )


def test_every_source_has_a_name_and_a_sentence_in_one_order(tmp_path):  # the "Show" list and the "i" go by KIND
    assert (
        list(H.KIND) == list(H.ABOUT)
        and list(H.KIND.values()) == ['Automated Check', G.LEFT_TITLE, 'Deferred by the AI', 'Ship Condition', 'Safety']
        and all(t.endswith('.') for t in H.ABOUT.values())
    )
    _, h = page(tmp_path, titled(apply={'deferred': [{'what': 'caption', 'page': 3, 'why': '2 figures on page'}]}))
    assert (
        re.findall(r'<option value="\w+" data-label="([^"]+)"', h)
        == ['Automated Check', G.LEFT_TITLE, 'Deferred by the AI']
        == [x.split(' :')[0].split(':')[0] for x in about(h)[1:]]
    )


def test_the_docs_page_gives_the_same_sentences():  # a reader without JavaScript has only these
    d = ' '.join(
        open(os.path.join(os.path.dirname(H.__file__), '..', 'docs', 'output-files.md'), encoding='utf-8')
        .read()
        .split()
    )
    assert [
        k
        for k, t in H.ABOUT.items()
        if f'**{H.KIND[k]}:** {t if t.startswith("AI ") else t[0].lower() + t[1:]}' not in d
    ] == []
    assert (
        H.ABOUT['check']
        == 'An automated test identified an issue that requires human attention. Tests that could not be completed are also listed here.'
    )
    assert H.ABOUT['safety'] == (
        'The remediated PDF contains unintended changes from the source PDF, such as text or a picture that has moved, changed or disappeared on a page, '
        'or words lost or altered by mistake in the text read by screen readers.'
    )


# ------------------------------------------------------------------ page labels, read once
def test_page_labels_are_pikepdf_s_own():
    D, N, S = pikepdf.Dictionary, pikepdf.Name, pikepdf.String

    def book(nums, n=14):
        pdf = pikepdf.new()
        for _ in range(n):
            pdf.add_blank_page(page_size=(100, 100))
        if nums is not None:
            pdf.Root.PageLabels = pdf.make_indirect(D(Nums=pikepdf.Array([y for k, d in nums for y in (k, d)])))
        return pdf

    for nums in (
        None,
        [],
        [(0, D(S=N.D))],
        [(0, D(P=S('Cover'))), (1, D(S=N.r)), (5, D(S=N.D, St=12)), (9, D(S=N.D, P=S('A-'), St=3)), (12, D(S=N.A))],
        [(3, D(S=N.D))],
        [(0, D(S=N.R, St=4, P=S('x'))), (2, D()), (99, D(S=N.D))],
    ):
        pdf = book(nums)
        assert H.page_labels(pdf) == {i + 1: str(p.label) for i, p in enumerate(pdf.pages)}, nums
