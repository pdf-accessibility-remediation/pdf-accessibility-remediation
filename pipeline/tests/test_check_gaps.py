"""#227 (340): "What the Check Finds" on the review page. core.gaps() names every place, and the page lists them in one card for each kind of
gap, with the rule said once. A skipped heading level is one place with two headings. What was settled stays in the list, in green. Made-up
entries, no book content.

    python -m pytest tests/test_check_gaps.py -q
"""

import json, re
from html import unescape
from review import core
from test_hidden_lines_list import PAGE, drawn
from test_review_core import gap_digest, gap_ids

RULE = 'A book should have a single H1 heading for its title.'


def head(n, level, text, **kw):
    return {'page': n, 'level': level, 'text': text, 'obj': f'{n} 0', **kw}


def gaps_of(heads, wo=None):
    return {g['id']: g for g in core.gaps(wo or {}, gap_digest(), None, heads)}


def alts(n):
    return {'alt': [{'obj': f'f{i}', 'alt': f'image {i}'} for i in range(1, n + 1)]}


# ------------------------------------------------------------------ core.gaps()
def test_every_place_of_a_gap_is_returned_and_the_sentence_names_the_first_few():
    g = gap_ids(alts(27), gap_digest(figures=[{'obj': f'f{i}', 'page': i, 'alt': 'x'} for i in range(1, 28)]))[
        'weak_alt'
    ]
    assert [(l['page'], l['say'], l['card']) for l in g['links']] == [
        (i, f'A placeholder ("image {i}")', f'alt:f{i}') for i in range(1, 28)
    ]
    assert '; and 21 more' in g['what'] and [l['text'] in g['what'] for l in g['links']] == [True] * 6 + [False] * 21
    assert (
        g['rule']
        == (
            'An alt text should say what the figure shows, not "image", a file name or the caption again. Fixing it with "Change" or choosing "Reject" closes the gap; "Approve" leaves it open. '
            'A rejected figure still requires a new alt text, unless it is only decoration.'
        )
        and len({l['key'] for l in g['links']}) == 27
    )


def test_every_h1_is_returned_with_the_rule_in_its_exact_words():
    g = gaps_of([head(i, 1, f'Title {i}') for i in range(1, 11)])['h1']
    assert [(l['key'], l['page'], l['say']) for l in g['links']] == [
        (f'{i} 0', i, f'"Title {i}"') for i in range(1, 11)
    ]
    assert g['rule'] == RULE and g['what'].endswith('; and 4 more. ' + RULE) and 'the title.' not in g['what']
    old = gap_ids(
        {'retype': [{'obj': 'a', 'type': 'H1'}]},
        gap_digest(heading_candidates=[{'obj': 'a', 'style': 'P', 'page': 2, 'text': 'Part'}]),
    )['h1']  # a result without the list of headings
    assert old['what'].endswith('. ' + RULE) and [l['say'] for l in old['links']] == [
        'Every "H1" element (1)',
        '"Part"',
    ]


def test_a_heading_without_a_choice_opens_the_form_with_it_chosen():
    a, b = gaps_of([head(1, 1, 'Title'), head(2, 1, 'Part', card='retype:2 0')])['h1']['links']
    assert (
        a.get('add') == {'kind': 'retype', 'target': '1 0'}
        and not a.get('card')
        and b.get('card') == 'retype:2 0'
        and not b.get('add')
    )


def test_a_skipped_level_is_two_links_with_one_key():
    g = gaps_of([head(1, 1, 'Title'), head(2, 3, 'Deep'), head(3, 2, 'Part'), head(4, 5, 'Deeper')])['heading_skips']
    assert [(l['key'], l['level'], l['say'], l.get('mid')) for l in g['links']] == [
        ('2 0', 1, '"Title"', None),
        ('2 0', 3, '"Deep"', 'then, with no H2 between them:'),
        ('4 0', 2, '"Part"', None),
        ('4 0', 5, '"Deeper"', 'then, with no H3 or H4 between them:'),
    ]
    was, now = (
        gaps_of([head(1, 1, 'Title'), head(2, n, 'Misread', touched=True), head(3, 3, 'Deep')])['heading_skips'][
            'links'
        ]
        for n in (1, 0)
    )
    assert [l['say'] for l in was + now] == ['"Misread"', '"Deep"', '"Title"', '"Deep"'] and {
        l['key'] for l in was + now
    } == {'3 0'}  # still skipped: the same place, still open
    many = gaps_of([head(i, 1 if i % 2 else 3, f'H {i}') for i in range(1, 21)])['heading_skips']
    assert len(many['links']) == 20 and '; and 6 more' in many['what']


def test_every_gap_has_a_title_a_rule_and_a_place():
    dg = gap_digest(
        document={},
        figures=[{'obj': 'f1', 'page': 3}, {'obj': 'f2', 'page': 4}],
        headings=[],
        styles=[],
        tables=[{'obj': 't1', 'page': 9, 'cols': 2, 'first_rows': ['A | B', 'C | D']}],
    )
    gs = core.gaps(
        {'alt': [{'obj': 'f2', 'alt': 'image'}], 'tables': [{'obj': 't1', 'header_rows': 1, 'header_cols': 2}]}, dg
    )
    assert {g['id'] for g in gs} == {'h1', 'figures_without_alt', 'no_title', 'weak_alt', 'header_cols_refused'}
    for g in gs:
        assert g['title'] and g['rule'] and all(l['key'] and l['say'] for l in g['links']) and g['links'], g['id']
    by = {g['id']: g['links'] for g in gs}
    assert (
        by['figures_without_alt'][0]['add'] == {'kind': 'alt', 'target': 'f1'}
        and by['h1'][0]['key'] == 'none'
        and by['no_title'][0]['add'] == {'kind': 'document', 'target': 'title'}
    )
    assert not any(
        re.search(r'\bf1\b|\bt1\b', l['say']) for ls in by.values() for l in ls
    )  # no object numbers on the page


# ------------------------------------------------------------------ the page
def link(key, say, page=1, **kw):
    return {'key': key, 'say': say, 'text': '', 'page': page, **kw}


def gap(i, title, *links):
    return {'id': i, 'what': f'{title}: some', 'title': title, 'rule': f'Rule of {i}.', 'links': list(links)}


OK = {'fields': [], 'conflicts': [], 'unplaced': [], 'heads': {}}


def shows(tmp_path, monkeypatch, *steps):
    """What the dialog holds after each step: a list of gaps (the answer to a save), or a gap whose long list is opened or closed"""
    js = (
        '['
        + ', '.join(
            f'(gotCheck({json.dumps({"problems": {**OK, **s[1]}, "gaps": s[0]})}, state.saved_at), checkLine(), checkBody())'
            if isinstance(s, tuple)
            else f'(gapAll.delete({json.dumps(s)}) || gapAll.add({json.dumps(s)}), checkBody())'
            for s in steps
        )
        + ', els.checkLine.textContent, els.checkBtn.hidden]'
    )
    return drawn(tmp_path, monkeypatch, say=js, items=[], check=None)


def rows(html):
    return [unescape(re.sub(r'<[^>]+>', ' ', li)).split() for li in re.findall(r'<li.*?</li>', html, re.S)]


def badge(html):
    return re.findall(r'<span aria-hidden="true">([^<]*\d+/\d+)</span><span class="sr-only">([^<]*)<', html)


def test_a_card_says_its_rule_once_and_a_long_list_shows_its_first_six(tmp_path, monkeypatch):
    g = gap('weak_alt', 'Alt Texts', *[link(f'k{i}', f'{300 + i} characters', i) for i in range(1, 28)])
    seven = gap('h1', 'H1 Headings', *[link(f'h{i}', f'"T{i}"', i) for i in range(1, 8)])
    first, more, less, line, off = shows(tmp_path, monkeypatch, ([g, seven], {}), 'weak_alt', 'weak_alt')
    alt, h1 = first.split('<section')[1:]
    assert (
        first.count('Rule of weak_alt.') == 1
        and rows(alt) == [['PDF', str(i), str(300 + i), 'characters'] for i in range(1, 7)]
        and badge(alt) == [('0/27', '0 of 27 fulfilled')]
    )
    assert (
        '>Show 21 more</button>' in alt
        and 'aria-expanded="false"' in alt
        and len(rows(h1)) == 7
        and 'data-more' not in h1
    )
    assert (
        len(rows(more.split('<section')[1])) == 27
        and '>Show less</button>' in more
        and less == first
        and '2 gaps are still open' in first
    )
    assert (line, off) == ('2 gaps open', False)
    assert 'Show fewer' not in open(PAGE, encoding='utf-8').read()


def test_what_was_settled_stays_in_its_place_in_green(tmp_path, monkeypatch):
    a, b, c, d = (link(k, f'"{k}"', n) for n, k in enumerate('abcd', 1))
    one, two, last, again, line, off = shows(
        tmp_path,
        monkeypatch,
        ([gap('h1', 'H1 Headings', a, b, c)], {}),
        ([gap('h1', 'H1 Headings', a, d, c)], {}),
        ([], {'h1': 'a'}),
        ([gap('h1', 'H1 Headings', a, b)], {}),
    )
    assert [r[2] for r in rows(two)] == ['"a"', '"d"', '"b"', '"c"'] and badge(two) == [('1/4', '1 of 4 fulfilled')]
    assert (
        two.count('<li class="ck-done">') == 1
        and rows(two)[2][-5:] == ['✓', 'No', 'longer', 'an', 'H1']
        and '1 gap is still open' in two
        and 'ck-gap full' not in two
    )
    assert (
        last.count('<li class="ck-done">') == 4
        and 'ck-gap full' in last
        and badge(last) == [('✓ 4/4', '4 of 4 fulfilled')]
        and 'No gap is open.' in last
    )
    assert rows(last)[0][-4:] == ['The', 'only', 'H1', 'now'] and last.count('No longer an H1') == 3
    assert badge(again) == [('2/4', '2 of 4 fulfilled')] and (line, off) == (
        '1 gap open',
        False,
    )  # a place that comes back is open again


def test_the_list_stays_open_to_a_reader_when_every_gap_is_settled(tmp_path, monkeypatch):
    *_, line, off = shows(
        tmp_path, monkeypatch, ([gap('weak_alt', 'Alt Texts', link('k', '319 characters'))], {}), ([], {})
    )
    assert (line, off) == ('No gaps open', False)


def test_with_no_gap_since_the_page_was_opened_nothing_is_said(tmp_path, monkeypatch):
    html, line, off = shows(tmp_path, monkeypatch, ([], {}))
    assert not line and off is True and '<section' not in html


def test_the_button_counts_the_open_places_among_the_ones_it_hides(tmp_path, monkeypatch):
    ls = [link(f'k{i}', 'x', i) for i in range(1, 10)]
    _, html, *_ = shows(
        tmp_path, monkeypatch, ([gap('weak_alt', 'Alt Texts', *ls)], {}), ([gap('weak_alt', 'Alt Texts', *ls[:7])], {})
    )
    assert '>Show 3 more (1 still open)</button>' in html


def test_a_skipped_level_is_one_place_and_settles_as_one(tmp_path, monkeypatch):
    pair = [link('a>b', '"Title"', 1, level=1), link('a>b', '"Deep"', 2, level=3, mid='then, with no H2 between them:')]
    was, now, *_ = shows(tmp_path, monkeypatch, ([gap('heading_skips', 'Skipped', *pair)], {}), ([], {}))
    assert (
        was.count('<li class="ck-pair">') == 1
        and badge(was) == [('0/1', '0 of 1 fulfilled')]
        and ' '.join(rows(was)[0]) == 'PDF 1 H1 "Title" then, with no H2 between them: PDF 2 H3 "Deep"'
    )
    assert now.count('<li class="ck-pair ck-done">') == 1 and now.count('Fixed') == 1


def test_a_row_goes_to_its_card_or_opens_the_form_or_its_page(tmp_path, monkeypatch):
    items = core.build_items({'alt': [{'obj': '9 0', 'alt': 'A box'}]}, gap_digest(figures=[{'obj': '9 0', 'page': 1}]))
    g = gap(
        'weak_alt',
        'Alt Texts',
        link('a', 'x', card='alt:9 0'),
        link('b', 'y', card='gone'),
        link('c', 'z', None, add={'kind': 'retype'}),
        link('d', 'w', None),
    )
    html = drawn(
        tmp_path,
        monkeypatch,
        say=f'(gotCheck({json.dumps({"problems": OK, "gaps": [g]})}, state.saved_at), checkBody())',
        items=items,
        check=None,
    )
    got = re.findall(r'<li><(\w+)([^>]*)>', html)
    assert (
        [t for t, _ in got] == ['a', 'button', 'a', 'div']
        and 'data-card="alt:9 0"' in got[0][1]
        and 'data-opens="1"' in got[1][1]
        and 'data-add-kind="retype"' in got[2][1]
    )
    bare = gap(
        'figures_without_alt',
        'Figures',
        link('9 0', 'No alt text', add={'kind': 'alt', 'target': '9 0'}),
        link('8 0', 'No alt text', add={'kind': 'alt', 'target': '8 0'}),
    )
    (tmp_path / 'b').mkdir()
    html = drawn(
        tmp_path / 'b',
        monkeypatch,
        say=f'(gotCheck({json.dumps({"problems": OK, "gaps": [bare]})}, state.saved_at), checkBody())',
        items=items,
        check=None,
    )
    assert re.findall(r'<li><(\w+) [^>]*?data-(\w+)="([^"]*)"', html) == [
        ('a', 'card', 'alt:9 0'),
        ('button', 'opens', '1'),
    ]  # a rejected alt text: its card, where "Change" is


def test_an_approved_alt_text_that_stays_open_says_so(tmp_path, monkeypatch):
    """#227 (347): "Approve" leaves this gap open, so its row says why it is still there."""
    ls = gap_ids(
        {'alt': [{'obj': 'f1', 'alt': 'photo'}, {'obj': 'f2', 'alt': 'image'}, {'obj': 'f3', 'alt': 'IMG_2041.JPG'}]},
        gap_digest(figures=[{'obj': f'f{i}', 'page': i, 'alt': 'x'} for i in (1, 2, 3)]),
    )['weak_alt']['links']
    assert [l['still'] for l in ls] == ['still needs change'] * 3
    items = core.build_items(
        {'alt': [{'obj': f'f{i}', 'alt': 'x'} for i in (1, 2, 3)]},
        gap_digest(figures=[{'obj': f'f{i}', 'page': i} for i in (1, 2, 3)]),
    )

    def says(*status):
        d = tmp_path / '-'.join(map(str, status))
        d.mkdir()
        take = ''.join(f'dec("alt:f{i}").status = "{s}", ' for i, s in enumerate(status, 1) if s)
        html = drawn(
            d,
            monkeypatch,
            say=f'({take}gotCheck({json.dumps({"problems": OK, "gaps": [gap("weak_alt", "Alt Texts", *ls)]})}, state.saved_at), checkBody())',
            items=items,
            check=None,
        )
        return re.findall(r'<span class="ck-n([^"]*)">([^<]*)</span>', html)

    assert says('approved', 'approved', None) == [(' still', 'Approved — still needs change')] * 2 + [('', '')]
    assert (
        says('changed', 'rejected', None) == [('', '')] * 3
    )  # nothing was approved there: the check runs again on them
    assert re.search(
        r'\.ck-n\.still \{ font-weight: 400; color: var\(--muted\); \}', open(PAGE, encoding='utf-8').read()
    )


def test_the_dialog_keeps_its_title_and_its_button_and_scrolls_between_them():
    css = open(PAGE, encoding='utf-8').read()
    assert re.search(r'#checkDialog \{[^}]*max-height: 88vh;[^}]*overflow: hidden', css) and re.search(
        r'#checkDialog \.ck-body \{ position: relative;[^}]*min-height: 0; overflow: auto', css
    )
    for sel in (r'\.ck-gap\.full', r'\.ck-pair\.ck-done'):
        assert re.search(sel + r' \{ border-left-color: var\(--ok\)', css)
    assert (
        re.search(r'\.ck-done, [^{]*\.ck-row[^{]*\{ color: var\(--ok\)', css)
        and 'localStorage.removeItem(GAP_KEY)' in css
    )
    assert re.search(
        r'\n\.ck-row \{[^}]*color: var\(--accent\);[^}]*\} div\.ck-row \{ color: var\(--ink\); \}', css
    )  # a link is blue, and a row that leads nowhere isn't


def test_the_form_opens_with_h2_for_one_of_several_h1s(tmp_path, monkeypatch):
    """#227 (343): with its own level chosen, "Add" would save the H1 again. Only for a heading that the check lists among several H1s."""
    adds = core.addable(
        {},
        {
            **gap_digest(),
            'headings': [
                {'obj': f'{n} 0', 'page': n, 'level': v, 'text': t}
                for n, v, t in ((1, 'H1', 'Title'), (2, 'H1', 'Part'), (3, 'H3', 'Deep'))
            ],
        },
    )
    many, one = (
        [
            gap(
                'h1',
                'H1 Headings',
                *[link(f'{n} 0', 'x', n, add={'kind': 'retype', 'target': f'{n} 0'}) for n in (1, 2)],
            )
        ],
        [],
    )

    def level(gaps, n, then=None):
        d = tmp_path / f'{len(gaps)}{n}{then}'
        d.mkdir()
        js = (
            f'(GAPS = {json.dumps(gaps)}, openAdd("retype", "{n} 0", extraH1("retype", "{n} 0") ? "H2" : null), '
            + (f'addSel = "add:retype:{then} 0", fillDetail(), ' if then else '')
            + 'els.addDetail.innerHTML)'
        )
        return re.findall(r'<option selected>(\w+)<', drawn(d, monkeypatch, say=js, items=[], addable=adds, check=None))

    assert level(many, 2) == ['H2'] and level(one, 2) == ['H1'] and level(many, 3) == ['H3']
    assert level(many, 2, then=1) == ['H1']  # another heading chosen in the form's own list: its own level, as before


def test_a_drawing_has_one_row_with_its_count_of_places(tmp_path, monkeypatch):
    """#227 (row 63): a book had 103 rows for 12 drawings. A drawing gets its text once, on its card under "Symbols Inside Words"."""
    spot = lambda n: {'obj': f'{n} 0', 'page': n, 'label': None, 'image': None, 'before': 'a', 'after': 'b'}
    gs = [{'image': None, 'places': [spot(n) for n in (1, 2, 3)]}, {'image': None, 'places': [spot(4)]}]
    adds = {
        'actual_text': [
            {'id': f'add:actual_text:{n} 0', 'kind': 'actual_text', 'target': f'{n} 0', 'page': n} for n in range(1, 6)
        ]
    }
    of = lambda *ns: gap(
        'glyphs_without_text',
        'Symbols Without Spoken Text',
        *[link(f'{n} 0', 'No spoken text', n, add={'kind': 'actual_text', 'target': f'{n} 0'}) for n in ns],
    )
    step = lambda *g: f'(gotCheck({json.dumps({"problems": OK, "gaps": list(g)})}, state.saved_at), checkBody())'
    old = 'gapLog.glyphs_without_text = { title: "x", rule: "", rows: [{ key: "1 0", links: [{ key: "1 0", say: "No spoken text" }] }] }'  # a list kept in the browser from before
    every, some = drawn(
        tmp_path,
        monkeypatch,
        say=f'({old}, [{step(of(1, 2, 3, 4, 5))}, {step(of(2, 5))}])',
        items=[],
        check=None,
        symbols=gs,
        addable=adds,
    )
    said = lambda html: [' '.join(r) for r in rows(html)]
    assert said(every) == [
        'Drawing 1, no spoken text at 3 places on 3 pages, PDF 1 to 3',
        'PDF 4 Drawing 2, no spoken text at 1 place',
        'PDF 5 No spoken text',
    ] and badge(every) == [('0/3', '0 of 3 fulfilled')]
    assert (
        re.findall(r'data-sym-row="(\d)"', every) == ['0', '1']
        and 'id="sym-\' + i + \'" data-sym="' in open(PAGE, encoding='utf-8').read()
    )
    assert said(some) == [
        'PDF 2 Drawing 1, no spoken text at 1 place',
        'PDF 4 Drawing 2, no spoken text at 1 place ✓ Fixed',
        'PDF 5 No spoken text',
    ]
