"""#227 (325): a card of the review page says in words what the AI chose: no raw entry, no object number, nothing asked for that isn't shown.
Made-up entries, no book content.

    python -m pytest tests/test_card_words.py -q
"""

import json, os, re
import pytest
from lib import keeplines as K, plainwhy, topics
from review import core
from review import sessions as S
from test_hidden_lines_list import AUDIT, FOUND, FULL, PAGE, PARTS, drawn, ran

STYLES = [f'Entry_{n}' for n in range(1, 9)]
ENTRIES = {
    'rolemap': {'Head_A': 'H1'},
    'sections': {'toc_pages': [6, 7, 8, 12], 'notes_pages': [120, 131], 'index_from': 140},
    'toc': {'pages': [6, 8], 'item_styles': STYLES, 'item_prefix': 'TOC_'},
    'captions': {'style': 'Head_A', 'wrapper_style': 'Frame'},
    'notes': {'styles': ['Note_1', 'Note_2']},
    'links': {'toc_text_fixes': [['(One  Two|Three\\.)', 'One Two'], ['\\s+$', '']]},
    'language': {
        'kana_runs': 'ja',
        'runs': [{'page': 3, 'lang': 'haw', 'mcid': 4}, {'page': 4, 'lang': 'haw', 'mcid': 1}],
    },
    'lists': [{'first_style': 'Num_First', 'last_style': 'Num_Last', 'numbering': 'Decimal'}],
    'another_decision': [{'obj': '77 0', 'pages': [2, 3], 'why': 'x', 'keep_it': True}],
    'move_to_document_start': ['9 0', '55 0'],
    'keep_lists': [{'obj': '8 0'}],
    'merges': [{'style': 'Head_A', 'direction': 'next', 'with': ['H1', 'H2']}],
}


def cards(tmp_path, monkeypatch, wo, audit=AUDIT, **own):
    """{the card's id: {the row's name: its words, as HTML}} and the whole page's cards."""
    items = core.build_items(wo, audit, PARTS, FOUND)
    html = drawn(tmp_path, monkeypatch, items=items, **own)[1]
    by = {
        i: dict(re.findall(r'<dt>(.*?)</dt><dd>(.*?)</dd>', part, re.S))
        for i, part in re.findall(r'<article class="card" id="card-([^"]+)"(.*?)</article>', html, re.S)
    }
    assert set(by) == {it['id'] for it in items}
    return by, html


def test_no_card_shows_a_raw_entry_or_an_object_number(tmp_path, monkeypatch):
    by, html = cards(tmp_path, monkeypatch, {**FULL, **ENTRIES})
    assert 'Exact Entry' not in html and '{&quot;' not in html and '[object' not in html
    for i, rows in by.items():
        for name, said in rows.items():
            assert not re.search(r'\b\d+ 0\b(?! header)', re.sub(r'<[^>]*>', ' ', said)), (i, name, said)


def test_each_kind_of_entry_says_what_it_holds(tmp_path, monkeypatch):
    by, html = cards(tmp_path, monkeypatch, ENTRIES)
    choice = {i: r.get("AI's Choice") for i, r in by.items()}
    assert choice['key:sections'] == 'Contents: PDF pp. 6–8, 12<br>Notes: PDF pp. 120–131<br>Index: from PDF p. 140 on'
    assert (
        choice['key:captions']
        == 'Captions: the paragraphs in the style “Head_A” (for example “A Title”)<br>Figures: the frames in the style “Frame”'
    )
    assert choice['key:notes'] == 'Notes in the style “Note_1”<br>Notes in the style “Note_2”'
    assert (
        choice['key:links'].split('<br>')[0] == '“One  Two” or “Three.” becomes “One Two”'
        and 'is removed' in choice['key:links']
    )
    assert (
        choice['key:language']
        == 'Japanese kana (hiragana and katakana): Japanese<br>Hawaiian: 2 passages on PDF pp. 3–4'
    )
    assert (
        choice['key:lists']
        == 'A list numbered 1, 2, 3, that begins with the style “Num_First” and ends with the style “Num_Last”'
    )
    assert choice['key:another_decision'] == 'Pages: PDF pp. 2–3 · Keep it: Yes'
    (merge,) = [c for i, c in choice.items() if i.startswith('merges')]
    assert merge == 'Each “Head_A” (for example “A Title”) element joins the next “H1” or “H2” element'
    names = {i: re.sub('<[^>]*>', '', r.get('Decision') or r.get('Element') or '') for i, r in by.items()}
    assert (
        names['key:another_decision'] == 'Another decision'
        and names['key:sections'] == 'Contents, notes and index sections'
    )
    first, second = [names[i] for i in names if i.startswith('move_to_document_start')]
    assert first == 'Figure on PDF 1, read first' and second == 'Element read first'


def test_a_long_entry_is_a_closed_list_with_every_line(tmp_path, monkeypatch):
    by, _ = cards(tmp_path, monkeypatch, ENTRIES)
    said = by['key:toc']["AI's Choice"]
    assert (
        said.startswith(
            '10 entries, listed below<details class="long-list" data-long="entry:key:toc"><summary>All Entries (10)</summary>'
        )
        and ' open' not in said.split('>')[0]
    )


HEADS = ['The Old Town 1', 'The Old Town 2', 'The Old Town 3']
RULE = 'artifacts.text_rules:'


def rules(tmp_path, monkeypatch, *rs, lines=None, kept=(), at='text_rules', **own):
    """The row "Hides" of each rule's card. lines: the rule's number of each hidden line, one line a page; None: a run without that list."""
    if lines is not None:
        lines = [
            {'page': p, 'text': HEADS[p - 1], 'card': n, 'as': 'text', 'edge': 'top', 'at': 40}
            for p, n in enumerate(lines, 1)
        ]
        adds = K.addable(K.offers([], None, lines))
        own = {'addable': {K.KIND: adds}, 'hidden_lines': lines, **own}
        if kept:
            own['saved'] = {
                'additions': [
                    {'kind': K.KIND, 'target': t['target'], 'value': {'choice': 'keep'}}
                    for t in adds
                    if t['page'] in kept
                ]
            }
    by, html = cards(
        tmp_path, monkeypatch, {'artifacts': {at: [{'label': 'heads', 'pages': [1, 3], **r} for r in rs]}}, **own
    )
    return [re.sub(r'</?span[^>]*>', '', r['Hides']) for r in by.values() if 'Hides' in r], by, html


def test_a_rule_names_its_lines_and_no_pattern(tmp_path, monkeypatch):
    said, by, html = rules(
        tmp_path,
        monkeypatch,
        {'regex': r'The Old Town \d+', 'band': 'top', 'subtype': 'Header', 'type': 'Pagination'},
        {'regex': r'\d+', 'band': 'bottom', 'pages': [1, 1]},
        lines=[1, 1, 1],
        kept=[2],
    )
    assert (
        said
        == [
            '2 of the 3 lines that the rule matches. All 3 are listed below',
            'No line of its own. A line that another rule hides too is listed on the card of that rule.',
        ]
        and r'\d+' not in html
    )
    assert (by[RULE + '0']['Where on the Page'], by[RULE + '0']['Marked As'], by[RULE + '1']['Where on the Page']) == (
        'Top of the page (running-head area)',
        'Page header (running head)',
        'Bottom of the page (footer area)',
    )


def test_a_rule_whose_lines_are_all_read_or_that_was_rejected_hides_nothing(tmp_path, monkeypatch):
    said, _, _ = rules(
        tmp_path, monkeypatch, {'regex': 'The .*'}, {'regex': 'x+', 'pages': [3, 3]}, lines=[1, 1], kept=[1, 2]
    )
    assert said == ['Nothing, because screen readers read every line listed below', 'No line in this book']
    (tmp_path / 'b').mkdir()
    assert rules(
        tmp_path / 'b',
        monkeypatch,
        {'regex': 'The .*'},
        lines=[1, 1],
        saved={'decisions': {RULE + '0': {'status': 'rejected'}}},
    )[0] == ['Nothing, because you rejected this rule']


def test_without_the_list_a_rule_quotes_its_plain_words(tmp_path, monkeypatch):
    said, _, html = rules(
        tmp_path,
        monkeypatch,
        {'regex': 'vii'},
        {'regex': '(viii Contents|x Foreword)'},
        {'regex': r'\d+'},
        {'band': 'top'},
        {'regex': 'Notes', 'orphans': True},
        {'regex': '(a|b|c|d|e|f|g)'},
    )
    assert said[:5] == [
        'Lines that read “vii”',
        'Lines that read “viii Contents” or “x Foreword”',
        r'Text matching <code>\d+</code>',
        'All text in this area',
        'Untagged text that reads “Notes”',
    ]
    assert said[5].startswith('Lines with one of 7 texts, listed below<details') and 'All Texts (7)' in said[5]


def test_untagged_text_and_a_whole_figure(tmp_path, monkeypatch):
    said, by, html = rules(
        tmp_path, monkeypatch, {'where': 'in_figure'}, {'regex': 'Fig'}, at='untagged', lines=[1, 1, 1]
    )  # a rule of another list with the same number: not its lines
    assert (
        said == ['Untagged text inside figures', 'Untagged text that reads “Fig”']
        and 'alt text of the figure says what this text says' in html
    )
    (tmp_path / 'b').mkdir()
    by, html = cards(tmp_path / 'b', monkeypatch, {'artifacts': {'elements': [{'obj': '9 0', 'label': 'a line'}]}})
    assert (
        'This whole figure' in by['artifacts.elements:9 0']['Hides']
        and 'This is appropriate for ornaments and backgrounds that hold no information.' in html
    )


def test_what_a_hiding_rule_does_is_said_in_full(tmp_path, monkeypatch):
    _, by, _ = rules(tmp_path, monkeypatch, {'regex': 'x'})
    assert by[RULE + '0']['What This Does'].replace('&#39;', "'") == (
        "Screen readers skip every line that this rule matches without altering the page's visual appearance. While appropriate for running heads and page numbers, "
        'the rule matches lines based on their pattern and page position, so it may also unintentionally catch headings or body text.'
    )


@pytest.mark.parametrize(
    'name, said',
    [
        ('running heads', 'Running heads'),
        ('vii', 'vii'),
        ('xii to xx', 'xii to xx'),
        ('“the old town”', '“the old town”'),
        ('index heads', 'Index heads'),
        ('left heads', 'Left heads'),
        ('éditions', 'Éditions'),
    ],
)
def test_the_name_of_a_rule_begins_with_a_capital(tmp_path, name, said):
    assert block(tmp_path, f'ruleName({json.dumps(name)})') == said


TWINS = [
    {'label': 'hidden filler text (tagged)', 'pages': [1, 2], 'regex': 'x', 'band': 'any'},
    {'label': 'hidden filler text (untagged-owner)', 'pages': [1, 2], 'regex': 'x', 'band': 'any', 'orphans': True},
]
TWIN_NAMES = ['hidden filler text (where it has a tag)', 'hidden filler text (where it has no tag)']
RAW_MARK = re.compile(r'owner|untagged-|\((?:un)?tagged\)', re.I)


def test_two_rules_for_one_text_are_told_apart_on_their_cards(tmp_path, monkeypatch):
    """As in the report. The rule keeps the AI's own name, and the choices their ids."""
    wo = {
        'artifacts': {
            'text_rules': TWINS,
            'untagged': TWINS[1:],
            'elements': [{'obj': '9 0', 'label': 'a line (untagged-owner)'}],
        },
        'adopt_orphans': [{'pages': [1, 2], 'label': 'notes (untagged owner)'}],
    }
    was = json.dumps(wo)
    items = core.build_items(wo, AUDIT, PARTS, FOUND)
    by_id = {it['id']: it for it in items}
    assert [by_id[RULE + str(n)]['label'] for n in (0, 1)] == TWIN_NAMES
    assert [by_id[RULE + str(n)]['ai'] for n in (0, 1)] == TWINS and json.dumps(wo) == was
    choices = {RULE + '0': {'status': 'approved'}, RULE + '1': {'status': 'rejected'}}
    rows = {d['id']: d for d in S.decision_list(items, choices)}
    assert [(rows[RULE + str(n)]['label'], rows[RULE + str(n)]['status']) for n in (0, 1)] == list(
        zip(TWIN_NAMES, ('approved', 'rejected'))
    )
    by, html = cards(tmp_path, monkeypatch, wo)
    names = {
        i: re.sub(
            '<[^>]+>',
            '',
            rows[next(k for k in rows if k in ('Rule', 'Decision', 'Element', 'Pages') or 'b>' in rows[k])],
        )
        for i, rows in by.items()
    }
    assert [names[RULE + str(n)] for n in (0, 1)] == ['Hidden' + name[6:] for name in TWIN_NAMES]
    assert not RAW_MARK.search(html)


def test_a_review_opened_before_has_the_plain_names_too(tmp_path, monkeypatch):
    """Its cards and the decisions of earlier runs keep the AI's own name in their files."""
    wo = {'artifacts': {'text_rules': TWINS}}
    items = core.build_items(wo, AUDIT, PARTS, FOUND)
    for it, rule in zip(items, TWINS, strict=False):
        it['label'] = rule['label']
    listed = [d['label'] for d in S.decision_list(items, {}) if d['id'].startswith(RULE)]
    assert listed == TWIN_NAMES
    html = drawn(tmp_path, monkeypatch, items=items)[1]
    assert not RAW_MARK.search(html) and all('Hidden' + name[6:] in html for name in TWIN_NAMES)
    value = json.dumps(TWINS[1])
    said = block(
        tmp_path, f'[plainLabel({json.dumps(TWINS[1]["label"])}, "{RULE}1"), earlierValue({json.dumps(value)})]'
    )
    assert said[0] == 'Hidden' + TWIN_NAMES[1][6:] and TWIN_NAMES[1] in said[1] and not RAW_MARK.search(' '.join(said))


def test_a_rule_not_carried_to_an_edited_pdf_has_its_plain_name(tmp_path, monkeypatch):
    rows = [
        {'label': name, 'page': 3, 'why': 'its pages changed'}
        for name in (TWINS[1]['label'], '(untagged-owner)', 'the title')
    ]
    html = drawn(
        tmp_path,
        monkeypatch,
        say=f'(DATA.hand_edit = {{ not_carried: {json.dumps(rows)}, targets: [] }}, handSummary())',
    )
    assert re.findall(r'<li><b>(.*?)</b> \(PDF 3\)', html) == [TWIN_NAMES[1], 'a decision', 'the title']


def test_the_page_and_the_report_name_a_rule_alike(tmp_path):
    marks = [
        'tagged',
        'untagged',
        'Tagged owner',
        'untagged-owner',
        'UNTAGGED_OWNER',
        'tagged by hand',
        'owner',
        'untagged-owners',
    ]
    names = [
        f.replace('{}', m)
        for m in marks
        for f in ('({})', 'folio ({})', 'folio({}) at the foot', ' folio  ({}) ({}) ', '{} folio')
    ]
    names += ['', ' ', 'folio', 'vii', 'folio ()']
    assert block(tmp_path, f'{json.dumps(names)}.map(staffLabel)') == [topics.staff_label(n) for n in names]
    said = block(
        tmp_path,
        f'["{RULE}0", "artifacts.untagged:0", "adopt_orphans:0"].map(id => itemName({{ id, key: id.split(/[.:]/)[0], label: "(untagged-owner)" }}))',
    )
    assert said == ['Text rule', 'Untagged content', 'Text in no tag']


# "readable" where it doesn't say what screen readers do with a line (a file, a form, a request), and the names of older results
OTHER_SENSES = [
    "^(?:Lines hidden by the AI's rules that may be part of the text|Hidden lines tha",
    'every font readable',
    'exec:Chapter and part labels kept readable',
    'its answer has no readable work order (',
    'more than one font, or not readable',
    'no readable Content-Length',
    'page content not readable',
    'readable',
    'retype: not needed, a number a person kept readable is read as text',
    "the form's content is not readable",
]


def test_no_text_says_that_a_hidden_line_is_readable():
    """ "Readable" can mean the eye. The page, the report and its advice say what screen readers do instead."""
    import ast
    import pipesrc

    says = re.compile(r'\breadable\b|(?:Hide|Leave) this line|Hide these')
    apart = re.compile(
        r"machine-readable|'No readable text'|kept readable\" in results saved before"
    )  # other senses, and the name of older results
    root = os.path.dirname(os.path.dirname(PAGE))
    files = [
        PAGE,
        os.path.join(root, 'report.py'),
        core.__file__,
        *(os.path.join(root, 'review', f + '.py') for f in ('items', 'order', 'addable', 'edited', 'gaps', 'problems')),
        *(os.path.join(root, 'lib', f + '.py') for f in ('carryover', 'keeplines', 'morenumbers', 'oddlines')),
    ]
    for path in files:
        found = [ln.strip()[:160] for ln in open(path, encoding='utf-8') if says.search(apart.sub('', ln))]
        assert found == [], (os.path.basename(path), found)
    found = []  # what any other module says: its strings, without the docstrings
    for text in pipesrc.under('apply.py', 'report_html.py', 'lib', 'review').values():
        if not says.search(text):
            continue
        nodes = list(ast.walk(pipesrc.parsed(text)))
        docs = {id(n.value) for n in nodes if isinstance(n, ast.Expr)}
        strings = [
            n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
        ]
        found += [s[:80] for s in strings if says.search(s)]
    assert sorted(set(found)) == OTHER_SENSES
    for name, act in (
        ('Chapter and part labels kept readable: 1 line on 1 page', 'skip'),
        ('Chapter and part labels that screen readers read: 1 line on 1 page', 'skip'),
        ('Hidden lines that may be part of the text: 1 line on 1 page', 'read'),
    ):
        assert (
            f'"Let screen readers {act} this line"'
            in plainwhy.to_do({'src': 'exec:' + name, 'text': name, 'kind': 'exec'})
            and topics.for_exec(name, strict=True) == 'Page Furniture'
        )


def test_the_section_of_the_hiding_rules_is_named_for_what_it_holds(tmp_path, monkeypatch):
    items = core.build_items(
        {'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'pages': [1, 3]}]}}, AUDIT, PARTS, FOUND
    )
    html = drawn(
        tmp_path,
        monkeypatch,
        items=items,
        say="(setView('priority'), render(), document.getElementById('cards').innerHTML)",
    )
    assert re.search(r'<h2[^>]*>Screen Reader Exclusions', html) and 'Can Hide' not in html


@pytest.mark.parametrize('n, said', [(1, '1 small section read late'), (2, '2 small sections read late')])
def test_the_number_of_sections_read_late_has_its_noun(n, said):
    ro = {
        'entries': [{'text': 'A Section', 'first': 5}] * n,
        'late': [{'i': i, 'first': 5 + i, 'after': 9} for i in range(n)],
    }
    cards_ = []
    core._order_findings(ro, lambda i, key, kind, obj, ai, label, **context: cards_.append((i, label)), [])
    assert cards_ == [('reading_order:late', said)]


def test_the_buttons_of_a_hidden_line_say_what_screen_readers_do(tmp_path, monkeypatch):
    lines = [
        {'page': 1, 'text': 'A Title', 'card': 1, 'rule': 1, 'as': 'heading', 'edge': 'top', 'at': 40, 'why': 'words'},
        {'page': 2, 'text': '1. A note', 'card': 1, 'as': 'text', 'edge': 'top', 'at': 40, 'part': 'note'},
    ]
    adds = K.addable(K.offers([lines[:1]], None, lines))
    own = {'addable': {K.KIND: adds}, 'hidden_lines': lines}
    order = {'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'pages': [1, 3]}]}}
    acts = lambda h: re.findall(r'data-hlact="(\w+)"[^>]*>([^<]*)<', h)
    opened = dict(
        items=core.build_items(order, AUDIT, PARTS, FOUND),
        say="els.cards.innerHTML + hlRows(DATA.items[0]).map(hlRow).join('')",
        **own,
    )  # the fold's rows are drawn when it is opened
    html = drawn(tmp_path, monkeypatch, **opened)
    assert (
        {('keep', 'Let screen readers read this line')} == set(acts(html))
        and 'All Lines This Rule Matches (2)' in html
        and 'Screen readers skip all of them.' in html
    )
    assert (
        'Screen readers skip this line. If you let them read it, it is read as a heading.' in html
        and 'Hidden lines stay on the page. Only screen readers skip them.' in html
    )
    (tmp_path / 'b').mkdir()
    kept = {'additions': [{'kind': K.KIND, 'target': t['target'], 'value': {'choice': 'keep'}} for t in adds]}
    html = drawn(tmp_path / 'b', monkeypatch, saved=kept, **opened)
    assert (
        {('hide', 'Let screen readers skip this line'), ('hide', 'Let screen readers skip this part of the line')}
        == set(acts(html))
        and 'All Lines This Rule Matches (2)' in html
        and 'Screen readers skip none of them. They read all 2, because that was your choice.' in html
        and 'Screen readers read this line as a heading.' in html
    )


def hiding(tmp_path, monkeypatch, lines, **own):
    """A rule's card with its page's picture, as prepare() names it, and with these hidden lines (None: a run without that list)."""
    items = core.build_items(
        {'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'pages': [1, 3]}]}}, AUDIT, PARTS, FOUND
    )
    items[0]['images'] = ['review_pages/page_001.png']
    if lines is not None:
        own = {
            'addable': {K.KIND: K.addable(K.offers([[x for x in lines if x.get('why')]], None, lines))},
            'hidden_lines': lines,
            **own,
        }
    return re.search(
        r'<article class="card" id="card-artifacts.*?</article>',
        drawn(tmp_path, monkeypatch, items=items, **own)[1],
        re.S,
    ).group(0)


def test_a_rule_with_its_list_of_lines_shows_no_picture_of_its_first_page(tmp_path, monkeypatch):
    old = hiding(tmp_path, monkeypatch, None)
    assert '<figcaption>PDF 1</figcaption>' in old and 'aria-label="PDF 1: open larger"' in old
    (tmp_path / 'b').mkdir()
    new = hiding(
        tmp_path / 'b', monkeypatch, [{'page': 2, 'text': 'A Title', 'card': 1, 'as': 'text', 'edge': 'top', 'at': 40}]
    )
    assert '<figcaption>' not in new and 'All Lines This Rule Matches (1)' in new and 'Screen readers skip it.' in new
    assert '.fields dd > p:first-child { margin-top: 0; }' in open(PAGE, encoding='utf-8').read()


def test_every_value_of_a_card_begins_with_a_capital(tmp_path, monkeypatch):
    """The page's own words. Quoted text, codes and what the AI or a person wrote stay as they are."""
    by, _ = cards(tmp_path, monkeypatch, {**FULL, **ENTRIES})
    own = {"AI's Reason", 'Why'}
    small = [
        (i, name, said)
        for i, rows in by.items()
        if i != 'document.lang' and not i.startswith(('ocr_words', 'ocr_places'))
        for name, said in rows.items()
        if name not in own and re.match(r'[a-z]', re.sub('<[^>]*>', '', said).strip())
    ]
    assert small == []


def block(tmp_path, run):
    s = open(PAGE, encoding='utf-8').read()
    cut = lambda a, b: s[s.index(a) : s.index(b, s.index(a))]
    code = (
        'const byId = {}, addById = {}, DATA = { language_list: [["ja", "Japanese"]] }, LONG = {};\n'
        + cut('const esc = ', '\n')
        + '\n'
        + cut('const upper = ', '\n')
        + '\n'
        + cut('const pg = ', '\n')
        + '\n'
        + cut('function pageSpan(', '\n}')
        + '\n}\n'
        + cut('function fmtN(', '\n')
        + '\n'
        + cut('const plural = ', '\n')
        + '\n'
        + cut('function longList(', '\n}')
        + '\n}\n'
        + cut('// #227 (325): an entry of the AI in words', '// end of the entries in words')
    )
    return json.loads(
        ran(tmp_path, code + f'\n(typeof print === "undefined" ? console.log : print)(JSON.stringify({run}));')[-1]
    )


@pytest.mark.parametrize(
    'rx, said',
    [
        ('vii', ['vii']),
        ('(viii Contents|x Foreword)', ['viii Contents', 'x Foreword']),
        ('^(?:One|Two)$', ['One', 'Two']),
        ('Notes \\| 3', ['Notes | 3']),
        ('St\\. John', ['St. John']),
        ('No\\–Yes', ['No–Yes']),
        ('\\d+', None),
        ('[ivx]+', None),
        ('(\\d+ )?Index', None),
        ('(a|b) c', None),
        ('.', None),
        ('', None),
        ('a|', None),
        ('One Two?', None),
        ('a\\', None),
    ],
)
def test_a_pattern_of_plain_words_is_told_from_a_real_one(tmp_path, rx, said):
    assert block(tmp_path, f'plainPattern({json.dumps(rx)})') == said


def test_a_yes_or_no_is_a_word(tmp_path):
    assert block(
        tmp_path, "[false, true].map(ai => entryLines({ id: 'key:fix_figure_order', key: 'fix_figure_order', ai }))"
    ) == [['No'], ['Yes']]


def test_a_value_of_an_earlier_run_is_in_words_too(tmp_path):
    said = lambda v: block(tmp_path, f'earlierValue({json.dumps(v)})')
    assert (
        said('{"header_rows": 1, "header_cols": 0, "group_rows": []}')
        == 'Header rows: 1 · Header columns: 0 · Group rows: None'
        and said('H2') == 'H2'
        and said('') == '—'
    )
    assert (
        said('{"pages": [3, 4], "why": "cut he') == 'Too long to show here'
        and said('[A caption] in brackets') == '[A caption] in brackets'
        and said('["5 0", "6 0"]') == '2 tags'
    )


# ------------------------------------------------------------------ "Reading Order in the Original"
AWAY = [{'i': 1, 'first': 5, 'last': 9, 'prev': 20, 'next': 30}]


def order(tmp_path, monkeypatch, js='', **ro):
    entry = lambda n, style, first, last, text: {
        'id': str(n),
        'parent': None,
        'style': style,
        'first': first,
        'last': last,
        'depth': 0,
        'text': text,
        'skip': False,
    }
    es = [
        entry(1, 'Sect', 1, 4, 'One'),
        entry(2, 'Art', 5, 9, 'Two'),
        entry(3, 'Part', 10, 11, ''),
        entry(4, 'Div', 12, 12, ''),
        entry(5, 'ChapterBox', 13, 14, 'Five'),
    ]
    html = drawn(
        tmp_path,
        monkeypatch,
        items=[],
        say=f"(() => {{ {js}; renderOrder(); return document.getElementById('readingOrder').innerHTML; }})()",
        reading_order={
            'entries': es,
            'flagged': [],
            'late': [],
            'removed': [],
            'removed_by': {},
            'flat': False,
            'detail': True,
            'page_jumps': [],
            'read_across': [],
            **ro,
        },
    )
    return html, re.sub('<[^>]+>', ' ', html)


SETTLED = [{**AWAY[0], 'hidden_by_rules': [{'id': 'r', 'label': 'Heads'}], 'run_rules': [['r']]}]


@pytest.mark.parametrize('own', [{}, {'flagged': SETTLED}, {'entries': [], 'flat': True}])
def test_a_reading_order_that_requires_nothing_isnt_on_the_page(tmp_path, monkeypatch, own):
    """#227 (332): no finding, one that the AI's decisions settle, or a book without sections: the list would decide nothing."""
    assert order(tmp_path, monkeypatch, **own)[0] == ''


def test_the_sections_are_listed_in_words(tmp_path, monkeypatch):
    html, text = order(tmp_path, monkeypatch, 'roAll = true', flagged=AWAY)
    assert 'Select a section to show its first page.' in text and re.findall(r'data-ro="\d+">([^·]+) ·', html) == [
        'Section',
        'Article',
        'Part',
        'Block',
        'ChapterBox',
    ]  # the last is the book's own style


def test_a_finding_brings_the_list_with_the_section_out_of_place_alone(tmp_path, monkeypatch):
    html, text = order(tmp_path, monkeypatch, flagged=AWAY)
    assert (
        '1 section out of place' in text
        and 'Read out of place' in text
        and re.findall(r'data-ro="\d+">([^·]+) ·', html) == ['Article']
        and 'for reference only' not in text
    )


def test_a_rejection_brings_back_what_the_rule_took_care_of(tmp_path, monkeypatch):
    html, text = order(tmp_path, monkeypatch, "state.decisions['r'] = { status: 'rejected' }", flagged=SETTLED)
    assert '1 section out of place' in text and re.findall(r'data-ro="\d+">([^·]+) ·', html) == ['Article']


def test_a_hidden_line_prints_the_rule_that_hides_it(tmp_path, monkeypatch):
    """#227 (331): what was only on the rule's card, behind a link: its name, where it applies, its pages, how many lines, and the present choice for it."""
    lines = [
        {'page': 1, 'text': 'A Title', 'card': 1, 'rule': 1, 'as': 'heading', 'edge': 'top', 'at': 40, 'why': 'words'},
        {'page': 2, 'text': 'Heads', 'card': 1, 'as': 'text', 'edge': 'top', 'at': 40},
    ]
    items = core.build_items(
        {'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'band': 'top', 'pages': [1, 3]}]}},
        AUDIT,
        PARTS,
        FOUND,
    )
    saved = {'decisions': {items[0]['id']: {'status': 'approved'}}}
    line = drawn(
        tmp_path,
        monkeypatch,
        items=items,
        addable={K.KIND: K.addable(K.offers([lines[:1]], None, lines))},
        hidden_lines=lines,
        saved=saved,
        say='hlLine(HIDDENL[0])',
    )
    box = re.search(r'<dl class="fields rule-box"[^>]*>(.*?)</dl>', line, re.S).group(1)
    said = {k: re.sub('<[^>]*>', '', v) for k, v in re.findall(r'<dt>(.*?)</dt><dd>(.*?)</dd>', box)}
    assert (
        said
        == {
            'Rule': '“Heads”',
            'Where on the Page': 'Top of the page (running-head area)',
            'Pages': said['Pages'],
            'Matches': '2 lines',
            'Choice for the Rule': 'Approved',
        }
        and '1' in said['Pages']
        and '3' in said['Pages']
    )
    assert '#card-' not in line


def test_a_rules_choice_has_a_row_only_once_there_is_one(tmp_path, monkeypatch):
    """#227 (340): "Not Reviewed" beside every line said nothing. The row comes with a choice, and goes when the choice is taken back."""
    lines = [{'page': 1, 'text': 'Heads', 'card': 1, 'rule': 1, 'as': 'text', 'edge': 'top', 'at': 40}]
    items = core.build_items(
        {'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'band': 'top', 'pages': [1, 3]}]}},
        AUDIT,
        PARTS,
        FOUND,
    )
    i = items[0]['id']
    say = """(() => {
      const id = %s, el = { dataset: { rule: id }, html: ruleBlock(id), querySelector() { return this.html.includes('data-state') || null; }, set outerHTML(v) { this.html = v; } }, out = [el.html];
      const now = { dataset: { state: id }, set textContent(v) { el.html = el.html.replace(/(<span data-state=[^>]*>)[^<]*/, '$1' + v); } };
      document.querySelectorAll = q => q === '[data-rule]' ? [el] : q === '[data-state]' ? [now] : [];
      for (const s of ['approved', 'rejected', 'changed', null]) { state.decisions[id] = s ? { status: s } : {}; statesSay(); out.push(el.html); }
      return out; })()""" % repr(i)
    got = drawn(tmp_path, monkeypatch, items=items, hidden_lines=lines, saved={'decisions': {}}, say=say)
    said = [re.search('Choice for the Rule</dt><dd>(.*?)</dd>', x) for x in got]
    assert [s and re.sub('<[^>]*>', '', s.group(1)) for s in said] == [None, 'Approved', 'Rejected', 'Changed', None]


def test_only_messages_and_lists_lead_to_a_card():
    """#227 (331): a card repeats what it requires from another one. A link to a card stands in a message that names what to settle, in the lists at the side, and nowhere else."""
    s = open(PAGE, encoding='utf-8').read()
    links = [ln.strip() for ln in s.splitlines() if 'href="#card-' in ln]
    assert (
        [x.split('=')[0].strip() for x in links if 'data-view="priority"' not in x] == ['const probLink', 'const link']
        and 'data-goto' not in s
        and 'data-sym-card' not in s
    )


# ------------------------------------------------------------------ #227 (audit): no codes, one name for a table, one line for an empty section
BOOK = {
    'source': {'pages': 200},
    'figures': [{'obj': '69 0', 'page': 2}, {'obj': '70 0', 'page': 2}, {'obj': '71 0', 'page': 3}],
    'headings': [],
    'heading_candidates': [],
    'styles': [],
    'elements': [
        {'obj': '5 0', 'style': 'NonStruct', 'text': 'A line', 'page': 4},
        {'obj': '6 0', 'style': 'P', 'text': 'constructor', 'page': 5},
    ],
    'tables': [{'obj': '3387 0', 'page': 128, 'rows': 4, 'cols': 2}, {'obj': '12 0', 'page': 9, 'rows': 1, 'cols': 2}],
    'tables_not_shown': [{'obj': '40 0', 'page': 30, 'rows': 1200, 'cols': 3}],
    'lists': [{'obj': '8 0', 'page': 12, 'items': 6}, {'obj': '9 0'}],
}


def test_a_table_and_a_list_are_named_by_page_and_size():
    names = core.block_names(BOOK)
    assert names == {
        '12 0': 'Table 1: PDF 9, 1 row',
        '40 0': 'Table 2: PDF 30, 1,200 rows',
        '3387 0': 'Table 3: PDF 128, 4 rows',
        '8 0': 'List 1: PDF 12, 6 entries',
        '9 0': 'List 2',
    }
    items = core.build_items(
        {
            'tables': [{'obj': '3387 0', 'header_rows': 1}],
            'flatten': [{'obj': '40 0'}, {'obj': '77 0'}],
            'keep_lists': [{'obj': '8 0'}],
            'document': {'display_doc_title': True},
        },
        BOOK,
    )
    assert [it['label'] for it in items] == [
        'Title shown in the window',
        names['3387 0'],
        names['40 0'],
        'Element',
        names['8 0'],
    ]
    assert [t['label'] for t in core.addable({}, BOOK)['tables']] == [names['3387 0'], names['12 0'], names['40 0']]


def test_a_table_has_that_name_on_its_card_and_between_two_windows(tmp_path, monkeypatch):
    items = core.build_items(
        {'tables': [{'obj': '3387 0', 'header_rows': 1}], 'alt': [{'obj': '69 0', 'alt': 'A box'}]}, BOOK
    )
    say = '[twName("decision:tables:3387 0"), twName("decision:alt:69 0"), twName("note:tables:3387 0"), card(byId["tables:3387 0"])]'
    table, figure, note, html = drawn(tmp_path, monkeypatch, say=say, items=items)
    assert (table, figure, note) == (
        'Table rows and headers: Table 3: PDF 128, 4 rows',
        'Alt text: Figure on PDF 2',
        'Note on Table rows and headers: Table 3: PDF 128, 4 rows',
    )
    assert '<b>Table 3: PDF 128, 4 rows</b>' in html and '3387 0' not in re.sub(r'<[^>]*>', ' ', html)


def test_no_card_ends_with_an_id_and_the_page_keeps_it(tmp_path, monkeypatch):
    page = open(PAGE, encoding='utf-8').read()
    assert 'class="id"' not in page and '>ID <' not in page and '.card .id' not in page
    html = cards(tmp_path, monkeypatch, {'retype': [{'obj': '5 0', 'type': 'H2'}]})[1]
    assert 'data-id="retype:5 0"' in html and 'retype:5 0' not in re.sub(r'<[^>]*>', ' ', html)


def test_the_form_for_a_decision_shows_no_codes(tmp_path, monkeypatch):
    adds = core.addable({}, BOOK)
    pick = lambda k: f'(openAdd("{k}"), els.addPanel.querySelector("[data-add=target]").innerHTML)'
    figures, lines, tables = drawn(
        tmp_path,
        monkeypatch,
        say=f'(els.addPanel.querySelector = (own => q => own[q] = own[q] || {{ value: "", innerHTML: "" }})({{}}), [{pick("alt")}, {pick("retype")}, {pick("tables")}])',
        items=[],
        addable=adds,
    )
    words = lambda html: re.findall(r'<option value="[^"]*">([^<]*)</option>', html)
    assert words(figures) == ['Figure on PDF 2 (1 of 2)', 'Figure on PDF 2 (2 of 2)', 'Figure on PDF 3'] and words(
        lines
    ) == ['PDF 4 · Other text · A line', 'PDF 5 · P · constructor']
    assert words(tables) == ['Table 3: PDF 128, 4 rows', 'Table 1: PDF 9, 1 row', 'Table 2: PDF 30, 1,200 rows']


def test_one_item_says_clear_choice_and_a_group_says_undo(tmp_path, monkeypatch):
    html = cards(
        tmp_path,
        monkeypatch,
        {'alt': [{'obj': '9 0', 'alt': 'A box'}]},
        saved={'decisions': {'alt:9 0': {'status': 'approved'}}},
    )[1]
    row = re.search(r'<div class="controls" role="radiogroup".*?</div>', html, re.S)[0]
    assert re.search(
        r'<button type="button" class="clear" data-act="clear" title="Back to not reviewed" aria-label="Clear choice: Alt text: Figure on PDF \d">Clear choice</button></div>$',
        row,
    ), 'last in the row of "Approve"'
    page = open(PAGE, encoding='utf-8').read()
    assert (
        '.lang-clear, .clear { margin-left: auto; white-space: nowrap; }' in page
        and 'select "Clear choice", then "Approve"' in page
        and '>Clear</button>' not in page
    )
    alone = (
        'hand="undo-add"',
        'hand="undo"',
        'act="clear"',
        'st="undo"',
        'tp="undo"',
        'rh="undo"',
        'hlact="undo"',
        'ft="clear"',
        'sym-undo-one=',
    )
    assert all(f"clearBtn('data-{k}" in page for k in alone) and not [
        k for k in alone if f"undoBtn('data-{k}" in page
    ], 'one item: "Clear choice"'
    assert (
        '''(ns.length === 1 ? clearBtn : undoBtn)('data-pn="undo"''' in page
        and '''undoBtn('data-hg="unleave"''' in page
        and """aria-label="Clear choice: ' + esc(r.form)""" in page
    )


def test_the_buttons_under_a_drawing_never_say_the_same(tmp_path, monkeypatch):
    spot = lambda n: {
        'obj': f'{n} 0',
        'page': n,
        'label': None,
        'image': None,
        'before': 'a',
        'after': 'b',
        'sha': f's{n}',
    }
    adds = {
        'actual_text': [
            {
                'id': f'add:actual_text:{n} 0',
                'kind': 'actual_text',
                'target': f'{n} 0',
                'page': n,
                'label': f'Figure {n} 0',
                'before': None,
                'edit': 'text',
                'context': {},
                'images': [],
            }
            for n in (1, 2, 3, 4, 5)
        ]
    }
    saved = {
        'additions': [{'kind': 'actual_text', 'target': f'{n} 0', 'value': 'x'} for n in (1, 4)],
        'left_as_is': {f'add:actual_text:{n} 0': {'sha': f's{n}', 'by': 'Kim', 'on': '2026-12-26'} for n in (2, 3, 5)},
    }
    html = drawn(
        tmp_path,
        monkeypatch,
        say='(renderSymbols(), els.symbols.innerHTML)',
        items=[],
        addable=adds,
        saved=saved,
        symbols=[{'image': None, 'places': [spot(n) for n in ns]} for ns in ((1, 2, 3), (4,), (5,))],
    )
    said = [
        re.findall(r'aria-label="([^"]*)">((?:Undo|Clear)[^<]*)</button>', li) for li in html.split('<li id="sym-')[1:]
    ]
    assert said == [
        [
            ('Clear choice: the text of the place on PDF 1', 'Clear choice'),
            ('Undo leaving 2 places without text: Drawing 1', 'Undo leaving 2 places without text'),
            ('Undo the text at 1 place: Drawing 1', 'Undo the text at 1 place'),
        ],
        [('Clear choice: the text of the place on PDF 4', 'Clear choice')],
        [('Clear choice: Drawing 3, left without text', 'Clear choice')],
    ]


def test_a_message_names_an_added_decision_in_words(tmp_path, monkeypatch):
    kinds = core.ADD_KINDS
    adds = {
        k: [{'id': f'add:{k}:9 0', 'kind': k, 'target': '9 0', 'label': 'A Title', 'page': 1}]
        for k in ('retype', 'alt', 'tables', 'rolemap', 'document', 'actual_text')
    }
    got = drawn(
        tmp_path,
        monkeypatch,
        say='[...' + json.dumps([f'add:{k}:9 0' for k in adds] + ['add:retype:gone']) + '.map(cardName)]',
        items=[],
        addable=adds,
    )
    assert got == [f'{kinds[k]}: A Title' for k in adds] + [kinds['retype']]


def test_the_skip_link_comes_first_and_leads_to_the_first_card(tmp_path, monkeypatch):
    page = open(PAGE, encoding='utf-8').read()
    assert (
        re.search(r'<body>\n<a class="skip" id="skip" href="#main">Skip to the content</a>\n', page)
        and page.count('id="main"') == 1
        and '<link rel="icon" href="data:,">' in page[: page.index('<style>')]
    )
    want = 'document.querySelector = q => ({ q }), ["two-windows", "ocr-text", "scan-tables", "text-pages", "hawaiian"].forEach(id => { els[id].hidden = true; })'
    alone, before = drawn(
        tmp_path,
        monkeypatch,
        say=f'({want}, [firstContent().q, (els["ocr-text"].hidden = false, els["ocr-text"].querySelector = q => ({{ q: "OCR Text " + q }}), firstContent().q)])',
        items=[],
    )
    assert (alone, before) == ('#cards .card', 'OCR Text h2')


def test_a_section_with_nothing_in_it_is_one_line_with_its_button(tmp_path, monkeypatch):
    say = '(hgState = "ready", renderHeadGroups(), renderLanguages(), [els.hgBody.innerHTML, els.languages.innerHTML, (hgFindOpen = true, renderHeadGroups(), els.hgBody.innerHTML), (hgState = "preparing", renderHeadGroups(), els.hgBody.innerHTML)])'
    lines, langs, opened, not_yet = drawn(tmp_path, monkeypatch, say=say, items=[], word_forms_addable=True)
    one = '<div class="none-found"><h2 id="{}" tabindex="-1">{}</h2><span>None found</span>'
    assert lines.startswith(
        one.format('hgTitle', 'Lines That Look Like Headings')
        + '<button type="button" data-hg="find-open" aria-expanded="false" aria-controls="hgFind">Find similar headings</button></div>'
    )
    assert '<div class="hg-card" id="hgFind" hidden>' in lines and '0 groups' not in lines and 'look alike' not in lines
    assert (
        langs.startswith(one.format('langTitle', 'Languages'))
        and '>Add a word form</button>' in langs
        and 'lang-intro' not in langs
    )
    assert (
        'aria-expanded="true"' in opened
        and '<div class="hg-card" id="hgFind">' in opened
        and 'None found' not in not_yet
        and 'are being read' in not_yet
    )


@pytest.mark.parametrize(
    'card, name',
    [
        ('tables:3387 0', 'Table rows and headers: Table 3: PDF 128, 4 rows'),
        ('document.display_doc_title', 'Document: Title shown in the window'),
    ],
)
def test_the_page_opens_again_after_a_draft_with_a_choice_left_out(tmp_path, monkeypatch, card, name):
    """The draft's message came before the names of the cards were known, and the error left the whole page empty."""
    items = core.build_items(
        {'document': {'display_doc_title': True}, 'tables': [{'obj': '3387 0', 'header_rows': 1}]}, BOOK
    )
    draft = {
        'state': 'ready',
        'basis': '2026-12-26T12:00:00.000Z',
        'seconds': 5,
        'result': {
            'problems': {'fields': [{'card': card, 'fix': 'Choose other rows.'}], 'conflicts': [], 'unplaced': []}
        },
    }
    line = drawn(tmp_path, monkeypatch, say='els.draftLine.innerHTML', items=items, draft=draft)
    assert f'data-card="card-{card}">{name}</a>: Choose other rows.' in line
