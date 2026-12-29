"""#227 (283): the result lists its headings in reading order (lib/headlist.py), and "Review again" says beside a choice, and in its check, when it
leaves a skipped level, a second H1 or smaller headings behind. Made-up books, no book content."""

import json, os

import pikepdf
import pytest

import test_contents_headings as tc
import test_missed_h1 as tm
from lib import headlist, ruleheads
from review import core
from test_backmatter import book as made
from test_contents_lines import doc, walk
from test_hyphens import run
from test_ruleheads import NAME, PIPE, ROAD, WELL


def said(tmp_path, src, log, picks, wo=None, items=(), decisions=None, reviewer=NAME):
    """What core.problems says of {title: level} for a finished result: ({title: its sentences}, {gap id: gap}, the whole answer)."""
    R = tmp_path / 'reviews'
    R.mkdir()
    run('audit.py', src, R / '_audit', '--role=intake')
    offers = ruleheads.offers(log)
    adds = {ruleheads.KIND: ruleheads.addable(offers)}
    at = {t['offer']['text']: t for t in adds[ruleheads.KIND]}
    wo = wo or {}
    (R / 'review_items.json').write_text(json.dumps({'items': list(items), 'addable': adds}))
    lv = headlist.basis(log, wo, offers)
    if lv:
        (R / headlist.FILE).write_text(json.dumps(lv))
    out, gaps = core.problems(
        str(R),
        wo,
        list(items),
        decisions or {},
        [{'kind': ruleheads.KIND, 'target': at[t]['target'], 'value': v, 'by': reviewer} for t, v in picks.items()],
        adds,
        reviewer,
    )
    ids = {t['id']: k for k, t in at.items()}
    return (
        {ids.get(c, c): [x['say'] for x in v] for c, v in (out.get('heads') or {}).items()},
        {g['id']: g for g in gaps},
        out,
    )


@pytest.fixture
def book(tmp_path):
    d = tmp_path / 'one'
    d.mkdir()
    n, log, pdf = tc.case(d)
    pdf.close()
    return tmp_path, str(d / 'b.pdf'), log, n


def test_the_list_holds_every_heading_in_reading_order(book):
    _, _, log, n = book
    rows = log[headlist.KEY]
    assert {f'H{i}': sum(r['level'] == i for r in rows) for i in range(1, 7)} == {
        f'H{i}': n.get(f'H{i}', 0) for i in range(1, 7)
    }
    assert [r['page'] for r in rows] == sorted(r['page'] for r in rows) and {
        r['text'] for r in rows if r.get('row')
    } == {ROAD, WELL}
    assert all(
        r['box'][0] >= r['vis'][0] and r['box'][3] <= r['vis'][3] for r in rows if r.get('row')
    )  # where the page's picture shows it


# ------------------------------------------------------------------ the four cases of 259r, finding 1
def test_a_level_skipped_by_a_choice(book):
    heads, gaps, _ = said(book[0], book[1], book[2], {ROAD: 'H4'})
    assert any(x.startswith('A heading level is skipped here: H2 ') and f'then H4 "{ROAD}"' in x for x in heads[ROAD])
    g = gaps['heading_skips']
    assert f'H4 "{ROAD}"' in g['what'] and [x['card'] for x in g['links'] if ROAD in x['text']][0].startswith(
        'add:rule_heading:'
    )


def test_a_second_title_made_by_a_choice(book):
    before = said(book[0], book[1], book[2], {})[1]
    n = sum(r['level'] == 1 for r in book[2][headlist.KEY])
    d = book[0] / 'two'
    d.mkdir()
    heads, gaps, _ = said(d, book[1], book[2], {ROAD: 'H1', WELL: 'H1'})
    assert any(f'The book has {n + 2} titles (level 1).' in x and 'A book should have one.' in x for x in heads[ROAD])
    assert f'{n + 2} H1s' in gaps['h1']['what'] and ROAD in gaps['h1']['what'] and ROAD not in str(before.get('h1'))


def test_not_a_heading_with_smaller_headings_below(tmp_path):
    rows = [
        entry(1, 'A Title', 'H1'),
        entry(2, 'One', 'H2'),
        entry(5, 'Two', 'H2', row='p5-x'),
        entry(6, 'Two, First', 'H3'),
        entry(7, 'Two, Second', 'H3'),
        entry(9, 'Three', 'H2'),
    ]
    heads = headlist.after(basis(rows), {'rule_headings': [{'id': 'p5-x', 'type': 'P'}]}, {}, {})
    (x,) = headlist.notes(heads)['add:rule_heading:p5-x']
    assert x['say'] == '2 smaller headings follow. They will belong to the chapter before.'
    assert headlist.notes(headlist.after(basis(rows), {}, {}, {})) == {}


def test_a_rules_own_heading_that_skips_a_level(tmp_path):
    """No choice at all: the rule's level is H3, and the heading before it is an H1."""
    rows = [entry(1, 'A Title', 'H1'), entry(5, 'Two', 'H3', row='p5-x')]
    heads = headlist.after(basis(rows), {}, {}, {})
    (x,) = headlist.notes(heads)['add:rule_heading:p5-x']
    assert x['say'] == 'A heading level is skipped here: H1 "A Title" (PDF 1), then H3 "Two" (PDF 5).' and x[
        'links'
    ] == [{'text': 'H1 "A Title" (PDF 1)', 'page': 1}]
    g = {g['id']: g for g in core.gaps({}, {'source': {'pages': 9}}, heads=heads)}
    assert '1 heading level skipped' in g['heading_skips']['what']


def test_the_whole_way_for_not_a_heading(tmp_path):
    """Through the executor: the chapter left as a second title gets its section's level, and a choice leaves the heading after it without a chapter."""
    d = tmp_path / 'b'
    d.mkdir()
    kinds = {t: 'H2' for t, _ in tm.HEADS[:-1]}
    tm.case(d, retype=kinds, ai=kinds)
    log = json.load(open(d / 'out.pdf.log.json'))
    assert [(r['text'], r['level'], r.get('rule')) for r in log[headlist.KEY]][-1] == (tm.HEADS[-1][0], 2, 2)
    heads, gaps, _ = said(
        tmp_path, str(d / 'b.pdf'), log, {tm.HEADS[-1][0]: 'P'}, wo=json.load(open(d / 'workorder.json'))
    )
    assert heads == {} and 'heading_skips' not in gaps
    e = tmp_path / 'deep'
    e.mkdir()
    heads, gaps, _ = said(e, str(d / 'b.pdf'), log, {tm.HEADS[-1][0]: 'H4'}, wo=json.load(open(d / 'workorder.json')))
    assert (
        heads[tm.HEADS[-1][0]][0].startswith('A heading level is skipped here: ')
        and tm.HEADS[-1][0] in gaps['heading_skips']['what']
    )


# ------------------------------------------------------------------ results from before the list
def test_a_result_without_the_list_is_judged_as_before(book):
    log = {k: v for k, v in book[2].items() if k != headlist.KEY}
    heads, _, out = said(book[0], book[1], log, {ROAD: 'H4'})
    assert heads == {} and 'heads' not in out and headlist.basis(log, {}) is None
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "DATA.heading_levels ? '' : ' The heading levels are checked in the next result.'" in page


# ------------------------------------------------------------------ the open choices put into the list
def entry(page, text, now, tag=None, obj=None, row=None):
    return headlist.entry(page, text, tag or now, now, obj, row, now if row else None)


def basis(rows, wo=None):
    return headlist.basis({headlist.KEY: rows}, wo or {}, [{'id': r['row']} for r in rows if r.get('row')])


def test_an_unchanged_decision_gives_what_it_gave():
    """The AI named the line H1 and a rule made it H2: the list keeps H2 until a person decides otherwise."""
    ai = {'retype': [{'obj': '5 0', 'type': 'H1'}]}
    rows = [entry(1, 'A Title', 'H1'), entry(3, 'One', 'H2', 'H1', '5 0')]
    b = basis(rows, ai)
    dg = {'5 0': {'style': 'H1', 'page': 3, 'text': 'One'}}
    assert [h['level'] for h in headlist.after(b, ai, dg, {})] == [1, 2]
    assert [h['level'] for h in headlist.after(b, {'retype': [{'obj': '5 0', 'type': 'H3'}]}, dg, {})] == [1, 3]
    assert [h['level'] for h in headlist.after(b, {}, dg, {})] == [1, 1]  # taken back: the tag's own level
    assert [h['level'] for h in headlist.after(b, {**ai, 'artifacts': {'elements': [{'obj': '5 0'}]}}, dg, {})] == [
        1,
        0,
    ]  # hidden: no heading


def test_a_style_and_a_line_that_become_headings():
    b = basis([entry(1, 'A Title', 'H1'), entry(4, 'Later', 'H2')])
    dg = {'7 0': {'style': 'sub', 'page': 2, 'text': 'Of a Style'}, '8 0': {'style': 'P', 'page': 4, 'text': 'A Line'}}
    got = headlist.after(b, {'rolemap': {'sub': 'H2'}, 'retype': [{'obj': '8 0', 'type': 'H3'}]}, dg, {})
    assert (
        [(h['level'], h['text']) for h in got] == [(1, 'A Title'), (2, 'Of a Style'), (2, 'Later'), (3, 'A Line')]
        and got[1]['card'] == 'rolemap:sub'
        and got[3]['card'] == 'retype:8 0'
    )


def test_a_line_made_a_heading_above_another_on_its_page(tmp_path):
    """The missing chapter title above a section on the same page closes the skipped level, and one level too deep there opens one."""
    src = str(tmp_path / 'b.pdf')
    made(
        src,
        2,
        [
            {'S': 'H1', 'text': 'A Title', 'page': 1},
            {'S': 'P', 'text': 'The Chapter', 'page': 2},
            {'S': 'H3', 'text': 'A Section', 'page': 2},
        ],
    )
    with pikepdf.open(src) as pdf:
        title, line, section = (f'{e.objgen[0]} {e.objgen[1]}' for e in walk(doc(pdf)) if e.S in ('/H1', '/P', '/H3'))
    place = headlist.places(src, [title, line, section])
    assert place[title] < place[line] < place[section] and headlist.places(str(tmp_path / 'none.pdf'), [line]) == {}
    b = {**basis([entry(1, 'A Title', 'H1', obj=title), entry(2, 'A Section', 'H3', obj=section)]), 'place': place}
    dg = {line: {'style': 'P', 'page': 2, 'text': 'The Chapter'}}

    def heads(lv):
        return headlist.after(b, {'retype': [{'obj': line, 'type': lv}]}, dg, {})

    assert (
        [h['level'] for h in heads('H2')] == [1, 2, 3]
        and headlist.skipped(heads('H2')) == []
        and headlist.notes(heads('H4'))[f'retype:{line}']
    )


# ------------------------------------------------------------------ what names a heading, and who chose
def test_a_choice_is_not_put_on_another_line():
    row = {'step': 'contents_heads', 'page': 3, 'text': 'A', 'y': 100.0, 'of': 2}
    spec = [{**row, 'at': 0}]
    assert ruleheads.match([row, {**row, 'y': 300.0}], spec) == {0: 0}
    assert ruleheads.match([{**row, 'of': 1}], spec) == {}  # one of the two alike is gone
    assert ruleheads.match([{**row, 'y': 300.0}], spec) == {} and ruleheads.match([{**row, 'y': 102.0}], spec) == {
        0: 0
    }  # another place on the page
    assert (
        ruleheads.match([{**row, 'obj': '5 0', 'text': 'B'}], [{**spec[0], 'obj': '5 0'}]) == {}
    )  # the same tag with other words


def test_the_name_goes_with_the_press(book):
    """Kim presses and Lee finishes: the choice is Kim's."""
    log = book[2]
    adds = {ruleheads.KIND: ruleheads.addable(ruleheads.offers(log))}
    t = adds[ruleheads.KIND][0]
    wo = {}
    assert (
        core.add_entries(wo, [{'kind': ruleheads.KIND, 'target': t['target'], 'value': 'P', 'by': 'Kim'}], adds, 'Lee')
        == []
        and wo['rule_headings'][0]['by'] == 'Kim'
    )
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "kind: 'rule_heading', target: t.target, value: v, by: state.reviewer.trim()" in page


def test_the_page_shows_what_the_check_says():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    for w in (
        'hgStrip({ page: t.page',
        'class="rh-note"',
        'headNotes(); repeatLines()',
        '>None of these are headings<',
        'Select "Clear choice", or it is listed as not applied in every new result.',
        'const RH_MANY = 10',
    ):
        assert w in page, w
    assert 'Added by Rule' not in page and 'earlier.approved.by' not in page  # the status of a choice names no person


def test_one_button_for_a_group_covers_only_lines_in_sight_and_takes_back_only_its_own():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    group = page[page.index('function rhGroup(') : page.index('function renderRuleHeads(')]
    assert '<details' not in group and group.index('g.ts.map(li)') < group.index(
        'data-rhg="not"'
    )  # every line of the group stands above the button
    assert (
        "value: 'P', by: state.reviewer.trim(), group: true }" in page
        and "a.value === 'P' && a.group === true" in page
        and 'g.ts.filter(t => not ? !added(t) : rhNot(t))' in page
    )
