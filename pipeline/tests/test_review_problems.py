"""test_review_problems.py: the check's verdict card by card (review/core.py problems) and the server's use of it (#48):
each field marked from each save, and Finish refused while a card's choice would be dropped. A synthetic digest in a
temporary run folder; no PDF is rendered and no model is called.

    python -m pytest tests/test_review_problems.py -q

What is tested: a value the check refuses lands on its own card (an AI card, an added card, the move box that is wrong);
choices that clash are one conflict naming every card; the origin (review, earlier session, the AI's untouched choice);
a drop no card holds is left out and never blocks Finish; every reason the check gives has a fix in plain words; /keep
returns the problems and /finish refuses with needs "invalid" until they are fixed.
"""

import os, re, json, inspect, urllib.request
import pytest
from ports import serving
from review import core, server
from lib import workorder_check, tablegrid
from test_review_sessions import up  # noqa: E402  (waits for the server to answer)


def entry(id_, first, last, parent=None, depth=1, top=True, under=None, firsts=()):
    return {
        'id': id_,
        'parent': parent,
        'style': 'Sect',
        'first': first,
        'last': last,
        'depth': depth,
        'text': id_,
        'skip': False,
        'group': True,
        'top': top,
        'under': under,
        'firsts': list(firsts),
    }


def order():
    """front 1, body 10-60, tail 80, then 'about' (PDF 3) and 'end' (PDF 70) read after tail: two sections out of place."""
    return [
        entry('part', 1, 80, firsts=[1, 10, 80, 3, 70]),
        entry('front', 1, 1, 'part', 2, False, 'part', [1]),
        entry('body', 10, 60, 'part', 2, False, 'part', [10]),
        entry('tail', 80, 80, 'part', 2, False, 'part', [80]),
        entry('about', 3, 3, 'part', 2, False, 'part', [3]),
        entry('end', 70, 70, 'part', 2, False, 'part', [70]),
    ]


def digest():
    return {
        'source': {'pages': 80, 'file': 'book.pdf', 'sha256': 'f' * 64},
        'elements': [{'obj': '10 0', 'text': 'Introduction', 'page': 1, 'style': 'P'}],
        'headings': [{'obj': '11 0', 'text': 'The Book', 'page': 1, 'style': 'Title', 'level': 'H1'}],
        'heading_candidates': [],
        'lists': [],
        'tables': [{'obj': '30 0', 'page': 5, 'rows': 4, 'cols': 3}, {'obj': '31 0', 'page': 6, 'rows': 4, 'cols': 3}],
        'figures': [{'obj': '20 0', 'page': 2, 'alt': None, 'image': None}],
        'styles': [
            {'style': 'Title', 'count': 1, 'pages': [1, 1], 'maps_to': 'H1'},
            {'style': 'P', 'count': 40, 'pages': [1, 80], 'maps_to': 'P'},
        ],
    }


def ai_order():
    return {
        'source': {'file': 'book.pdf', 'sha256': 'f' * 64},
        'retype': [{'obj': '10 0', 'type': 'H2'}],
        'alt': [{'obj': '20 0', 'alt': 'A map of the island'}],
        'tables': [{'obj': '30 0', 'header_rows': 1, 'header_cols': 0}],
        'document': {'title': 'The Book'},
        'move_section': [{'pages': [3, 3], 'before_page': 10}, {'pages': [70, 70], 'before_page': 80}],
    }


def run(tmp_path, ai=None, layout=None):
    R = str(tmp_path)
    os.makedirs(os.path.join(R, '_audit'), exist_ok=True)
    core.save(os.path.join(R, '_audit', 'digest.json'), digest())
    core.save(
        os.path.join(R, '_audit', 'fulltext.json'),
        dict({'reading_order': order()}, **({'table_layout': layout} if layout else {})),
    )
    ai = ai or ai_order()
    core.save(os.path.join(R, 'workorder.ai.json'), ai)
    ro = core.reading_order(digest(), {'reading_order': order()}, ai)
    return R, ai, core.build_items(ai, digest(), ro['entries'], ro), core.addable(ai, digest(), ro)


def probs(tmp_path, decisions, additions=(), ai=None, set_in=None, layout=None):
    R, ai, items, adds = run(tmp_path, ai, layout)
    return core.problems(R, ai, items, decisions, list(additions), adds, 'Kim', set_in)[0]


# ------------------------------------------------------------------ core.problems
def test_nothing_changed_nothing_to_fix(tmp_path):
    assert probs(tmp_path, {}) == {'fields': [], 'conflicts': [], 'unplaced': []}


def test_an_empty_alt_lands_on_its_card(tmp_path):
    p = probs(tmp_path, {'alt:20 0': {'status': 'changed', 'value': '  '}})
    assert [(x['card'], x['why'], x['origin']) for x in p['fields']] == [
        ('alt:20 0', 'not a figure or empty alt', 'review')
    ]
    assert p['fields'][0]['fix'].startswith('Write alt text') and not p['conflicts']


@pytest.mark.parametrize('left', ['.', '()', ' — '])
def test_an_alt_of_marks_alone_is_an_empty_one(tmp_path, left):
    """#227: what "Remove from the text" can leave of a text that was all copied."""
    assert [
        (x['card'], x['why']) for x in probs(tmp_path, {'alt:20 0': {'status': 'changed', 'value': left}})['fields']
    ] == [('alt:20 0', 'not a figure or empty alt')]
    assert probs(tmp_path, {'alt:20 0': {'status': 'changed', 'value': '図'}})['fields'] == []


def test_a_bad_language_lands_on_the_added_card(tmp_path):
    add = [{'kind': 'document', 'target': 'lang', 'value': 'english'}]
    p = probs(tmp_path, {}, add)
    assert [(x['card'], x['why']) for x in p['fields']] == [('add:document:lang', 'not a BCP 47 language tag')]
    assert 'Other' in p['fields'][0]['fix']
    assert probs(tmp_path, {}, [dict(add[0], value='EN_us')])['fields'] == []  # tidied by the check, not refused


def test_table_headers_both_zero_and_the_same_table_twice(tmp_path):
    p = probs(tmp_path, {'tables:30 0': {'status': 'changed', 'value': {'header_rows': 0, 'header_cols': 0}}})
    assert [(x['card'], x['why']) for x in p['fields']] == [('tables:30 0', 'no header rows or columns')]
    p = probs(tmp_path, {}, [{'kind': 'tables', 'target': '31 0', 'value': {'header_rows': 1, 'header_cols': 0}}] * 2)
    assert [(x['cards'], x['why']) for x in p['conflicts']] == [(['add:tables:31 0'], 'added twice')]


def test_a_list_that_is_kept_and_flattened_names_both_cards(tmp_path):
    """#227 (row 21): the two choices clash. Neither card is wrong by itself, so both are named, with words of their own."""
    ai = dict(ai_order(), flatten=[{'obj': '40 0'}], keep_lists=[{'obj': '40 0'}])
    R = tmp_path / 'both'
    R.mkdir()
    folder, ai, items, adds = run(R, ai)
    listed = dict(digest(), lists=[{'obj': '40 0', 'page': 7}])
    core.save(os.path.join(folder, '_audit', 'digest.json'), listed)
    found = core.problems(folder, ai, items, {}, [], adds, 'Kim', None)[0]
    assert [x['cards'] for x in found['conflicts']] == [['flatten:40 0', 'keep_lists:40 0']] and not found['fields']
    words = found['conflicts'][0]['fix']
    assert (
        'keeps this list as a list' in words and 'turns it into paragraphs' in words and 'nothing to keep' not in words
    )
    settled = core.problems(folder, ai, items, {'keep_lists:40 0': {'status': 'rejected'}}, [], adds, 'Kim', None)[0]
    assert not settled['conflicts'] and not settled['fields']


def grid(
    *rows,
):  # #82: a table's cells as the audit keeps them in fulltext.json: one string per row, x a cell with text
    return {
        '30 0': {
            'rows': [[[1, 1, False] for _ in r] for r in rows],
            'caption': False,
            'other_rows': [],
            'link_rows': [],
            'nopage_rows': [],
        }
    }


def test_a_table_reading_that_does_not_fit_lands_on_its_card_with_the_row_counted_from_one(tmp_path):
    lay = grid('xx', 'xx', 'xx', 'xx')
    p = probs(
        tmp_path, {}, ai=dict(ai_order(), tables=[{'obj': '30 0', 'header_rows': 1, 'title_rows': 1}]), layout=lay
    )  # the AI's own reading
    assert [(x['card'], x['origin'], x['why']) for x in p['fields']] == [
        ('tables:30 0', 'ai', 'row 1 is named a title row but holds more than one thing')
    ]
    assert p['fields'][0]['fix'].startswith('Row 1 is read as a title, note or group row') and not p['unplaced']
    three = grid('xx', 'xx', 'xx')
    edit = {
        'tables:30 0': {'status': 'changed', 'value': {'header_rows': 3, 'header_cols': 0}}
    }  # Header Rows 3 on a 3-row table
    p = probs(tmp_path, edit, layout=three)  # a person's edit
    assert [(x['card'], x['origin']) for x in p['fields']] == [('tables:30 0', 'review')]
    assert p['fields'][0]['fix'].startswith('The title, header and note rows leave no data rows')
    p = probs(
        tmp_path, {}, [{'kind': 'tables', 'target': '31 0', 'value': {'header_rows': 1, 'header_cols': 0}}], layout=lay
    )  # a table the layout doesn't list
    assert p['fields'] == []
    assert probs(tmp_path, {}, layout=lay)['fields'] == []  # a reading that fits
    assert probs(tmp_path, edit)['fields'] == []  # no layout: as before


# ---- #82 Part B: the table card edits the row reading
def table_of(wo, obj='30 0'):
    return next(t for t in wo['tables'] if t['obj'] == obj)


def test_the_table_card_holds_all_six_fields_and_the_rows_that_tell_its_shape(tmp_path):
    ai = dict(
        ai_order(), tables=[{'obj': '30 0', 'header_rows': 1, 'title_rows': 1, 'group_rows': [2], 'repeat_rows': [4]}]
    )
    R, ai, items, adds = run(tmp_path, ai)
    card = next(i for i in items if i['id'] == 'tables:30 0')
    assert card['ai'] == {
        'header_rows': 1,
        'header_cols': 0,
        'title_rows': 1,
        'note_rows': 0,
        'group_rows': [2],
        'repeat_rows': [4],
    }
    assert next(a for a in adds['tables'] if a['target'] == '31 0')['default'] == {
        'header_rows': 1,
        'header_cols': 0,
        'title_rows': 0,
        'note_rows': 0,
        'group_rows': [],
        'repeat_rows': [],
    }


def test_a_changed_card_sends_title_note_group_and_repeated_rows_to_the_work_order(tmp_path):
    R, ai, items, adds = run(tmp_path)
    v = {
        'header_rows': 1,
        'header_cols': 0,
        'title_rows': 2,
        'note_rows': 1,
        'group_rows': '3, 5',
        'repeat_rows': ' 4 ',
    }  # rows typed from 1
    t = table_of(core.apply_decisions(ai, items, {'tables:30 0': {'status': 'changed', 'value': v}}))
    assert (t['title_rows'], t['note_rows'], t['group_rows'], t['repeat_rows']) == (
        2,
        1,
        [2, 4],
        [3],
    )  # the work order counts from 0
    t = table_of(
        core.apply_decisions(
            ai,
            items,
            {
                'tables:30 0': {
                    'status': 'changed',
                    'value': dict(v, title_rows=0, note_rows=0, group_rows='', repeat_rows=''),
                }
            },
        )
    )
    assert t == {'obj': '30 0', 'header_rows': 1, 'header_cols': 0}  # what the AI left out stays out
    t = table_of(
        core.apply_decisions(ai, items, {'tables:30 0': {'status': 'changed', 'value': dict(v, group_rows=[2, 4])}})
    )
    assert t['group_rows'] == [2, 4]  # the AI's own list is already from 0


def test_a_newly_added_table_choice_carries_all_six_fields(tmp_path):
    R, ai, items, adds = run(tmp_path)
    add = [
        {
            'kind': 'tables',
            'target': '31 0',
            'value': {
                'header_rows': 1,
                'header_cols': 1,
                'title_rows': 1,
                'note_rows': 2,
                'group_rows': '3',
                'repeat_rows': '',
            },
        }
    ]
    wo = core.apply_decisions(ai, items, {})
    core.add_entries(wo, add, adds, 'Kim')
    t = table_of(wo, '31 0')
    assert {
        k: t[k] for k in ('header_rows', 'header_cols', 'title_rows', 'note_rows', 'group_rows', 'repeat_rows')
    } == {'header_rows': 1, 'header_cols': 1, 'title_rows': 1, 'note_rows': 2, 'group_rows': [2], 'repeat_rows': []}


def test_values_that_are_not_whole_numbers_are_left_for_the_check_to_refuse(tmp_path):
    assert core._rows('2, x, 0, -1, 3') == [1, 'x', -1, '-1', 2]
    for field, value in (('group_rows', '2, x'), ('repeat_rows', '0'), ('title_rows', 'two'), ('note_rows', 9)):
        p = probs(
            tmp_path,
            {'tables:30 0': {'status': 'changed', 'value': {'header_rows': 1, 'header_cols': 0, field: value}}},
        )
        assert [(x['card'], x['origin']) for x in p['fields']] == [('tables:30 0', 'review')], field
    p = probs(
        tmp_path,
        {'tables:30 0': {'status': 'changed', 'value': {'header_rows': 1, 'header_cols': 0, 'group_rows': '2, x'}}},
    )
    assert p['fields'][0]['fix'].startswith('Group Rows and Repeated Header Rows must list row numbers')
    p = probs(
        tmp_path,
        {'tables:30 0': {'status': 'changed', 'value': {'header_rows': 1, 'header_cols': 0, 'title_rows': 'two'}}},
    )
    assert p['fields'][0]['fix'] == 'Choose 0 to 3 title rows and 0 to 3 note rows.'


def test_an_edited_row_reading_that_does_not_fit_shows_its_problem_at_once(tmp_path):
    lay = grid('x', 'xx', 'xx', 'xx')
    edit = lambda **kw: {
        'tables:30 0': {'status': 'changed', 'value': dict({'header_rows': 1, 'header_cols': 0}, **kw)}
    }
    assert probs(tmp_path, edit(title_rows=1), layout=lay)['fields'] == []  # one title line: fits
    p = probs(tmp_path, edit(title_rows=2), layout=lay)['fields']  # a second title row holding two cells
    assert [(x['card'], x['why']) for x in p] == [
        ('tables:30 0', 'row 2 is named a title row but holds more than one thing')
    ]
    assert p[0]['fix'].startswith('Row 2 is read as a title, note or group row') and 'Title Rows' in p[0]['fix']


def test_the_page_has_the_four_row_fields_in_title_case_and_the_row_list():
    page = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'review', 'page.html'),
        encoding='utf-8',
    ).read()
    for label in ('Title Rows', 'Note Rows', 'Group Rows', 'Repeated Header Rows'):
        assert label in page
    assert 'tableRowList' in page and 'row_shapes' in page


def test_every_table_refusal_code_has_a_fix_in_plain_words():
    assert set(core.TABLE_FIX) == set(tablegrid.CODES)
    for code, t in core.TABLE_FIX.items():
        assert (
            t.endswith('.')
            and not re.search(r'\.(py|json|md)\b', t)
            and ('{row}' in t) == (code not in ('no_data_rows', 'has_caption'))
        ), code
        assert core.fix('whatever the sentence says', 80, code, 11) == t.format(row=12)
    assert core.fix('row 0 is not in the table', 80, 'row_not_in_table', None).endswith(
        'reject this choice.'
    )  # never fails on a missing row


def test_overlapping_moves_are_one_conflict_naming_both_cards(tmp_path):
    p = probs(tmp_path, {'move_section:1': {'status': 'changed', 'value': {'pages': [3, 3], 'before_page': 80}}})
    assert [(x['cards'], x['why']) for x in p['conflicts']] == [
        (['move_section', 'move_section:1'], 'its pages overlap another section move')
    ]
    assert not p['fields']


def test_a_bad_page_marks_only_its_box(tmp_path):
    p = probs(tmp_path, {'move_section': {'status': 'changed', 'value': {'pages': ['x', 3], 'before_page': 10}}})
    assert [(x['card'], x['why'], x['parts']) for x in p['fields']] == [('move_section', 'bad pages', ['a'])]
    p = probs(tmp_path, {'move_section': {'status': 'changed', 'value': {'pages': [3, 3], 'before_page': 999}}})
    assert p['fields'][0]['parts'] == ['before_page'] and '1 to 80' in p['fields'][0]['fix']


def test_an_untouched_ai_choice_and_an_earlier_one_say_so(tmp_path):
    ai = dict(ai_order(), move_section=[{'pages': [20, 20], 'before_page': 30}])  # nothing out of place there
    p = probs(tmp_path, {}, ai=ai)
    assert [(x['card'], x['origin']) for x in p['fields']] == [('move_section', 'ai')]
    dec = {'alt:20 0': {'status': 'changed', 'value': ''}}
    assert probs(tmp_path, dec, set_in={'alt:20 0': '001'})['fields'][0]['origin'] == 'earlier'


def test_a_drop_no_card_holds_is_left_out(tmp_path):
    ai = dict(ai_order(), deferrals=[{'what': 'a table', 'why': 'unclear', 'pages': [999]}])
    p = probs(tmp_path, {}, ai=ai)
    assert not p['fields'] and not p['conflicts']
    assert [(x['where'], x['why']) for x in p['unplaced']] == [('deferrals.pages', 'not PDF page numbers in range')]


def test_the_order_finish_writes_has_no_card_marks(tmp_path):
    R, ai, items, adds = run(tmp_path)
    add = [{'kind': 'tables', 'target': '31 0', 'value': {'header_rows': 1, 'header_cols': 0}}]
    core.problems(R, ai, items, {}, add, adds, 'Kim')
    wo = core.apply_decisions(ai, items, {})
    core.add_entries(wo, add, adds, 'Kim')
    assert '_card' not in json.dumps(wo) and '_card' not in json.dumps(ai)


def test_every_reason_the_check_gives_has_a_fix():
    import ast

    def whys(function):  # its strings with a space, in any quotes: the reasons (a value in an f-string as N)
        out, todo = set(), [ast.parse(inspect.getsource(function))]
        while todo:
            node = todo.pop()
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue  # a docstring
            if isinstance(node, ast.JoinedStr):
                t = ''.join(part.value if isinstance(part, ast.Constant) else 'N' for part in node.values)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                t = node.value
            else:
                todo += ast.iter_child_nodes(node)
                continue
            if ' ' in t.strip() and t != 'page N':
                out.add(t)
        return out

    found = whys(workorder_check.check) | {
        w for w in whys(core.add_entries) if not w.startswith('added ') or w == 'added twice'
    }
    assert len(found) >= 51  # as many as there are: a reason given in a function that these two call isn't among them
    assert not [w for w in found if w not in core.FIX]
    assert core.fix('more than 3 section moves', 80) == 'At most 3 sections can be moved. Reject one of the moves.'
    assert core.fix('something new', 80) == 'Something new.'  # never blank: the reason itself


def test_the_language_list_names_every_tag():
    L = core.languages()
    assert ['en-US', 'English (US)'] in L and ['haw', 'Hawaiian'] in L and [x[1] for x in L] == sorted(x[1] for x in L)


# ------------------------------------------------------------------ the server
def test_keep_marks_and_finish_refuses_until_fixed(tmp_path):
    R, ai, items, adds = run(tmp_path)
    core.save(
        os.path.join(R, 'review_items.json'),
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 80,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': adds,
        },
    )
    out = {}
    t = serving(lambda port: out.update(v=server.serve(R, '2026-11-02', port, open_browser=False)))
    port = t.port
    up(port)

    def call(path, body=None):
        req = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=None if body is None else json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read() if body is None else json.loads(r.read())

    assert b'"languages"' in call('/')
    bad = {it['id']: {'status': 'approved'} for it in items}
    bad['alt:20 0'] = {'status': 'changed', 'value': ''}
    b = call('/keep', {'reviewer': 'Kim', 'decisions': bad, 'additions': []})
    assert [x['card'] for x in b['problems']['fields']] == ['alt:20 0'] and 'gaps' in b
    b = call('/save', {'reviewer': 'Kim', 'decisions': bad, 'additions': []})
    assert b['problems']['fields'] and 'dropped' not in b and 'refused' not in b
    b = call('/finish', {'reviewer': 'Kim', 'decisions': bad, 'additions': [], 'accept_unreviewed': True})
    assert b['finished'] is False and b['needs'] == 'invalid' and b['problems']['fields'][0]['card'] == 'alt:20 0'
    assert not os.path.exists(os.path.join(R, 'review.json'))  # nothing recorded
    good = dict(bad, **{'alt:20 0': {'status': 'changed', 'value': 'A map of Oʻahu'}})
    b = call('/finish', {'reviewer': 'Kim', 'decisions': good, 'additions': [], 'accept_unreviewed': True})
    assert b['finished'] and b['dropped'] == []
    t.join(5)
    assert core.load(os.path.join(R, 'workorder.json'))['alt'][0]['alt'] == 'A map of Oʻahu'


def test_the_document_language_card_and_the_languages_section_keep_their_own_data(tmp_path):
    """Patrick's dakine test (2026-11-14): with a document-language card and language rows in one order, the page's data
    holds the card's list under `language_list` ([tag, name] pairs, which the card's editor reads with .some) and the
    Languages section's summary under `languages` (an object). Both under `languages` crashed the All and Not Reviewed
    views ("L.some is not a function")."""
    import re, test_review_languages as TL

    ai = {**ai_order(), 'document': {'title': 'The Book', 'lang': 'en-US'}, 'language_parts': TL.wo()['language_parts']}
    R, ai, items, adds = run(tmp_path, ai)
    assert any(it.get('edit') == 'lang' and it['kind'] != core.LANG_KIND for it in items)  # the document-language card
    core.save(
        os.path.join(R, 'review_items.json'),
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 80,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': adds,
        },
    )
    port = serving(lambda port: server.serve(R, '2026-11-14', port, open_browser=False)).port
    up(port)
    req = urllib.request.Request(f'http://127.0.0.1:{port}/', headers={'Host': f'127.0.0.1:{port}'})
    with urllib.request.urlopen(req, timeout=20) as r:
        page = r.read().decode('utf-8')
    data = json.loads(re.search(r'const DATA = (.*?);\n', page, re.S).group(1))
    assert isinstance(data['language_list'], list) and all(
        isinstance(x, list) and len(x) == 2 for x in data['language_list']
    )
    assert isinstance(data['languages'], dict) and data['languages']['total'] == 4
    assert 'const L = DATA.language_list || [], known = L.some(' in page


def test_the_figure_gap_lists_pages_not_object_numbers():  # round 24: object numbers stay in the docs and logs
    from review import core

    figs = [{'obj': f'{100 + i} 0', 'page': p} for i, p in enumerate([34, 26, 27, 26] + list(range(40, 53)))]
    g = next(
        x for x in core.gaps({}, {'figures': figs, 'page_figures': [{'page': 7}]}) if x['id'] == 'figures_without_alt'
    )
    assert (
        g['what']
        == (
            '17 figures with no alt text and not marked as decoration, on PDF 26, 27, 34, 40, 41, 42, 43, 44, 45, '
            '46, 47, 48 and 4 more pages'
        )
        and ' 0' not in g['what']
        and g['objs'][0] == '100 0'
    )
    p = next(
        x
        for x in core.gaps({}, {'figures': [], 'page_figures': [{'page': 7}]})
        if x['id'] == 'page_figures_without_alt'
    )
    assert p['what'] == '1 whole-page figure with no alt text, on PDF 7'


# ------------------------------------------------------------------ review 09 M-B: the alt-text guard on the card
def kept_run(tmp_path, alt):
    """The same synthetic book, its figure 20 0 a page scan kept as a picture (the audit's marker, and the page's OCR text in
    fulltext.json, as audit.py writes them)."""
    R = str(tmp_path)
    os.makedirs(os.path.join(R, '_audit'), exist_ok=True)
    dg = digest()
    dg['figures'][0].update(area_pct=99.0, kept_by_picture_test={'ink_outside_text': 0.04})
    core.save(os.path.join(R, '_audit', 'digest.json'), dg)
    core.save(
        os.path.join(R, '_audit', 'fulltext.json'),
        {
            'reading_order': order(),
            'kept_page_text': {'2': 'The harvest festival was held each autumn in the village square.'},
        },
    )
    ai = ai_order()
    ai['alt'] = [{'obj': '20 0', 'alt': alt}]
    core.save(os.path.join(R, 'workorder.ai.json'), ai)
    ro = core.reading_order(dg, {'reading_order': order()}, ai)
    return R, ai, core.build_items(ai, dg, ro['entries'], ro), core.addable(ai, dg, ro)


def test_an_ai_alt_copying_a_kept_page_lands_on_its_card(tmp_path):
    R, ai, items, adds = kept_run(tmp_path, 'Page: the harvest festival was held each autumn in the village square.')
    for d in ({}, {'alt:20 0': {'status': 'approved'}}):  # untouched or approved: the AI's text, checked
        p = core.problems(R, ai, items, d, [], adds, 'Kim')[0]
        assert [(x['card'], x['why'], x['origin']) for x in p['fields']] == [
            ('alt:20 0', "this alt text repeats the page's own printed text", 'ai')
        ]
        assert (
            p['fields'][0]['fix'].startswith('More than half of this alt text (92%) repeats')
            and p['fields'][0]['tail'] is False
        )  # review 11 M2: no generic tail after it
        assert 'keep' not in p['fields'][0]  # #227: more than 80% copied: no "Keep this text as my choice"
    p = core.problems(
        R,
        ai,
        items,
        {
            'alt:20 0': {
                'status': 'changed',
                'value': 'The harvest festival was held each autumn in the village square, said the page.',
            }
        },
        [],
        adds,
        'Kim',
    )[0]
    assert p['fields'] == []  # a person's own wording: not checked (decision 2)
    p = core.problems(
        R,
        ai,
        items,
        {
            'alt:20 0': {
                'status': 'changed',
                'value': ' Page: the harvest festival was held each autumn in the\nvillage square. ',
            }
        },
        [],
        adds,
        'Kim',
    )[0]
    assert [x['card'] for x in p['fields']] == ['alt:20 0']  # review 11 L3: spaces added only: still checked
    R2, ai2, items2, adds2 = kept_run(tmp_path / 'b', 'A crowded square with long tables of food.')
    assert core.problems(R2, ai2, items2, {}, [], adds2, 'Kim')[0]['fields'] == []  # a description: nothing to fix


def test_an_ai_alt_quoting_the_page_is_a_note_not_a_fix(tmp_path):
    """102c (Patrick, 2026-12-20): a description that quotes words of the kept page does not stop "Finish review"; its card
    says to check it, and how many characters it quotes (#227). A description with no quote gets no note."""
    a = 'Photograph of families at long tables under paper lanterns, captioned: held each autumn in the village square.'
    R, ai, items, adds = kept_run(tmp_path, a)
    assert core.problems(R, ai, items, {}, [], adds, 'Kim')[0]['fields'] == []
    core.alt_quote_notes(R, items, json.load(open(os.path.join(R, '_audit', 'digest.json'))))
    card = next(it for it in items if it['id'] == 'alt:20 0')
    n = len(re.sub(r'\s', '', 'held each autumn in the village square.'))
    assert (
        card['context']['notes'][-1] == core.ALT_QUOTES_NOTE.format(n=n)
        and f': {n} characters, spaces not counted' in card['context']['notes'][-1]
    )
    assert 'Finish review' not in core.ALT_QUOTES_NOTE
    R2, ai2, items2, adds2 = kept_run(tmp_path / 'd', 'A crowded square with long tables of food.')
    core.alt_quote_notes(R2, items2, json.load(open(os.path.join(R2, '_audit', 'digest.json'))))
    assert not any(
        'quotes words printed on the page' in x
        for x in next(it for it in items2 if it['id'] == 'alt:20 0')['context'].get('notes') or []
    )


def test_each_alt_finding_gets_its_own_text(tmp_path):
    """Review 11 M2: the copied-text and the CJK findings each get a text that opens with what was found, and neither
    repeats the other's reason."""
    R, ai, items, adds = kept_run(tmp_path, 'Page: the harvest festival was held each autumn in the village square.')
    f = core.problems(R, ai, items, {}, [], adds, 'Kim')[0]['fields'][0]
    assert (
        f['fix'].startswith('More than half of this alt text (92%) repeats words printed on the page (marked above)')
        and 'Chinese' not in f['fix']
    )
    R2, ai2, items2, adds2 = kept_run(tmp_path / 'c', 'A festival banner reading 秋祭村広場祭典 above the tables.')
    f2 = core.problems(R2, ai2, items2, {}, [], adds2, 'Kim')[0]['fields'][0]
    assert f2['why'] == "this alt text holds Chinese, Japanese or Korean characters that the page's OCR text lacks"
    assert (
        f2['fix'] == core.ALT_CJK_FIX
        and f2['fix'].startswith(
            "This alt text holds Chinese, Japanese or Korean characters that the page's OCR text lacks."
        )
        and 'repeats' not in f2['fix']
        and f2['tail'] is False
    )
    for t in (f['fix'], core.ALT_CJK_FIX):  # the card's own advice, once: no "Finish review" or "AI's choice" line
        assert t.lower().endswith('select "reject" when the image is only printed text.') and 'Finish review' not in t
    src = open(os.path.join(os.path.dirname(core.__file__), 'page.html'), encoding='utf-8').read()
    assert (
        "p.tail === false ? ''" in src and src.count('tailOf(p)') == 3 and src.count('NOT_YOURS[p.origin]') == 1
    )  # only in tailOf


# ------------------------------------------------------------------ #227: "Keep this text as my choice"
PRINTED = 'he harvest festival was held each autumn in the village square.'  # as the page prints it, after its capital
HALF = 'Drawing of dancers, captioned: t' + PRINTED  # 53 of its 81 characters copied
QUOTE = 'Photograph of families at long tables under paper lanterns, captioned: held each autumn in the village square.'


def quoting(tmp_path, alt):
    R, ai, items, adds = kept_run(tmp_path, alt)
    core.alt_quote_notes(R, items, json.load(open(os.path.join(R, '_audit', 'digest.json'))))
    return R, ai, items, adds, next(it for it in items if it['id'] == 'alt:20 0')


def test_a_refused_alt_text_can_be_kept_by_a_named_person(tmp_path):
    R, ai, items, adds, card = quoting(tmp_path, HALF)
    (f,) = core.problems(R, ai, items, {}, [], adds, 'Kim')[0]['fields']
    q = card['context']['quote']
    assert (
        f['keep'] is True
        and f['fix'].startswith('More than half of this alt text (')
        and 'repeats words printed on the page (marked above)' in f['fix']
    )
    assert (
        f['fix'].index('To avoid this, select "Change" and take out the marked words')
        < f['fix'].index(f'select "{core.ALT_KEEP}"')
        < f['fix'].index('Select "Reject"')
    )
    ((a, b),) = q['spans']
    assert HALF[a:b].strip().endswith(PRINTED)  # the marked words are the copied ones
    keep = {'alt:20 0': {'status': 'changed', 'value': HALF, 'kept': True}}
    assert core.problems(R, ai, items, keep, [], adds, 'Kim')[0]['fields'] == []
    wo = core.apply_decisions(ai, items, keep, 'Kim')
    e = wo['alt'][0]
    assert (
        e['alt'] == HALF
        and 'changed_by' not in e
        and (e['quote_decision']['how'], e['quote_decision']['by']) == ('kept', 'Kim')
    )
    (ch,) = core.diff(ai, wo)
    assert (ch['change'], ch['person'], ch['ai']) == ('kept', "the AI's text, kept by Kim", {'alt': HALF})
    # neither without a name, nor through "Approve", a group approval, or words of the reviewer's own beside a leftover mark
    for d, who in (
        (keep, ''),
        (keep, '  '),
        ({'alt:20 0': {'status': 'approved'}}, 'Kim'),
        ({'alt:20 0': {'status': 'approved', 'bulk': 'all'}}, 'Kim'),
        ({'alt:20 0': {**keep['alt:20 0'], 'bulk': 'all'}}, 'Kim'),
        ({'alt:20 0': {'status': 'changed', 'value': HALF}}, 'Kim'),
    ):
        x = core.apply_decisions(ai, items, d, who)['alt'][0]
        assert 'quote_decision' not in x and 'changed_by' not in x, (d, who)
        assert [p.get('keep') for p in core.problems(R, ai, items, d, [], adds, who)[0]['fields']] == [True], (d, who)
    own = core.apply_decisions(
        ai, items, {'alt:20 0': {'status': 'changed', 'value': 'Dancers.', 'kept': True}}, 'Kim'
    )['alt'][0]
    assert own['changed_by'] == 'person' and own['quote_decision']['how'] == 'written'


def test_a_text_that_is_nearly_all_copied_or_holds_foreign_characters_cannot_be_kept(tmp_path):
    for i, (alt, says) in enumerate(
        (
            ('Page: t' + PRINTED, 'Too much of it is copied'),
            (HALF + ' 秋祭村広場祭典', "characters that the page's OCR text lacks"),
        )
    ):
        R, ai, items, adds, _ = quoting(tmp_path / str(i), alt)
        (f,) = core.problems(R, ai, items, {}, [], adds, 'Kim')[0]['fields']
        assert 'keep' not in f and says in f['fix'] and core.ALT_KEEP not in f['fix']
        d = {'alt:20 0': {'status': 'changed', 'value': alt, 'kept': True}}  # sent all the same: refused all the same
        x = core.apply_decisions(ai, items, d, 'Kim')['alt'][0]
        assert 'quote_decision' not in x and 'changed_by' not in x
        assert len(core.problems(R, ai, items, d, [], adds, 'Kim')[0]['fields']) == 1


def test_only_an_approval_on_its_own_card_settles_a_quoting_alt_text(tmp_path):
    R, ai, items, adds, card = quoting(tmp_path, QUOTE)
    assert card['context']['quote']['kind'] == 'check' and card['context']['notes'][0].startswith(
        'This alt text quotes words'
    )
    core.alt_quote_notes(R, items, json.load(open(os.path.join(R, '_audit', 'digest.json'))))
    assert len(card['context']['notes']) == 1  # again: nothing added
    wo = core.apply_decisions(ai, items, {'alt:20 0': {'status': 'approved'}}, 'Kim')
    e = wo['alt'][0]['quote_decision']
    assert (e['how'], e['by']) == ('approved', 'Kim') and core.diff(ai, wo) == []  # an approval is no change
    for d in ({}, {'alt:20 0': {'status': 'approved', 'bulk': 'all'}}):
        assert 'quote_decision' not in core.apply_decisions(ai, items, d, 'Kim')['alt'][0]


@pytest.mark.parametrize(
    'alt, d, how',
    [(HALF, {'status': 'changed', 'value': HALF, 'kept': True}, 'kept'), (QUOTE, {'status': 'approved'}, 'approved')],
)
def test_a_choice_carried_on_keeps_the_name_of_who_made_it(tmp_path, alt, d, how):
    """A note added by the next reviewer changes nothing; a new press does. `by` is the name at the press."""
    R, ai, items, adds, _ = quoting(tmp_path, alt)
    k = 'alt:20 0'
    session = {
        'set_in': {k: '002'},
        'start': {k: d},
        'set_by': {'002': 'Pat'},
        'set_on': {'001': '2026-12-21 09:00', '002': '2026-12-22 09:00'},
    }

    def says(now, s=session, who='Kim'):
        e = core.apply_decisions(ai, items, {k: now}, who, core.still_earlier(s, {k: now}))['alt'][0].get(
            'quote_decision'
        )
        return e and (e['how'], e['by'], e.get('session'))

    assert says(dict(d)) == (how, 'Pat', '002') == says(dict(d, note='checked again'))
    assert (
        says(dict(d, by='Kim')) == (how, 'Kim', None) == says(dict(d, by='Kim'), who='Lee')
    )  # pressed anew; Lee only finishes
    st = dict(d, by='Kim', by_in='001')  # the note moved the choice's session, not its name
    assert says(dict(st, note='x'), {**session, 'start': {k: st}}) == (how, 'Kim', '001')
    assert says(dict(d), {**session, 'set_by': {'002': ''}}) == (
        how,
        '',
        '002',
    )  # that session's record can't be read: never the present reviewer
    assert core.still_earlier(session, {k: {**d, 'status': 'rejected'}}) == {}


def test_an_approval_from_before_the_copied_words_were_marked_settles_nothing(tmp_path):
    R, ai, items, adds, _ = quoting(tmp_path, QUOTE)
    k = 'alt:20 0'
    d = {'status': 'approved'}
    for on, seen in (('2026-12-19 18:00', False), ('', False), ('2026-12-20 08:00', True)):
        s = {'set_in': {k: '001'}, 'start': {k: d}, 'set_by': {'001': 'Pat'}, 'set_on': {'001': on}}
        e = core.apply_decisions(ai, items, {k: d}, 'Kim', core.still_earlier(s, {k: d}))['alt'][0]
        assert ('quote_decision' in e) is seen and core.quotes_unseen(items, s) == ([] if seen else [k]), on
        anew = {'status': 'approved', 'by': 'Kim'}  # "Clear", then "Approve", as the card's line says
        assert (
            core.apply_decisions(ai, items, {k: anew}, 'Kim', core.still_earlier(s, {k: anew}))['alt'][0][
                'quote_decision'
            ]['by']
            == 'Kim'
        )


@pytest.mark.parametrize('ai_text', [HALF, 'Page: t' + PRINTED])
def test_a_changed_text_that_still_copies_the_page_is_written_and_its_card_says_so(tmp_path, ai_text):
    """One letter taken out of a refused text (Patrick, 2026-12-24: written, with a note, above 80% too)."""
    R, ai, items, adds, card = quoting(tmp_path, ai_text)
    k = 'alt:20 0'
    assert card['context']['kept_scan'] is True
    v = ai_text.replace('square', 'squar')
    d = {k: {'status': 'changed', 'value': v, 'by': 'Kim'}}
    p = core.problems(R, ai, items, d, [], adds, 'Lee')[0]
    assert p['fields'] == []
    (r,) = p['repeats']
    n = int(re.search(r'\((\d+)%\)', r['say']).group(1))
    assert r['card'] == k and r['say'].startswith('This text still repeats words printed on the page (')
    assert n > 80 if ai_text != HALF else 50 <= n <= 80
    e = core.apply_decisions(ai, items, d, 'Lee')['alt'][0]
    assert (e['alt'], e['changed_by']) == (v, 'person')
    assert (e['quote_decision']['how'], e['quote_decision']['by']) == ('changed', 'Kim')
    for own in (
        'Dancers in a village square.',
        'Drawing of dancers, ' + PRINTED[:22],
    ):  # a person's own short text: no line
        assert (
            'repeats' not in core.problems(R, ai, items, {k: {'status': 'changed', 'value': own}}, [], adds, 'Kim')[0]
        ), own


@pytest.mark.parametrize('share, words', [(0.5, 'About half'), (0.514, 'About half'), (0.516, 'More than half')])
def test_about_half_is_said_up_to_51_percent(share, words):
    t = core.alt_copies_fix({'by': 'share', 'share': share, 'run': 60, 'keep': True})
    assert t.startswith(words + ' of this alt text (') and 'may read' in t


def test_a_persons_change_to_an_ai_alt_is_marked(tmp_path):
    """Review 08, decision 2: apply_decisions marks a changed alt changed_by; an approved one, or one changed to the AI's own
    text, is not."""
    R, ai, items, adds = run(tmp_path)
    assert (
        core.apply_decisions(ai, items, {'alt:20 0': {'status': 'changed', 'value': 'A new map'}})['alt'][0][
            'changed_by'
        ]
        == 'person'
    )
    assert 'changed_by' not in core.apply_decisions(ai, items, {'alt:20 0': {'status': 'approved'}})['alt'][0]
    assert (
        'changed_by'
        not in core.apply_decisions(ai, items, {'alt:20 0': {'status': 'changed', 'value': 'A map of the island'}})[
            'alt'
        ][0]
    )
    for v in ('A map of the island ', ' A map  of the\nisland'):  # review 11 L3: white space only: still the AI's text
        assert (
            'changed_by'
            not in core.apply_decisions(ai, items, {'alt:20 0': {'status': 'changed', 'value': v}})['alt'][0]
        ), v
    assert (
        core.apply_decisions(ai, items, {'alt:20 0': {'status': 'changed', 'value': 'A map of the islands'}})['alt'][0][
            'changed_by'
        ]
        == 'person'
    )


def test_a_publishers_tag_carried_in_the_marks_is_never_reported_left_out(tmp_path):
    """review 17 §4: lib/langreq.to_rows writes `carried` on a publisher's-tag form (where its /Lang sits: marks, element
    or mixed). The check knows the key, so it drops nothing for it, and the review page's "Finish review" dialog lists no
    "left out" entry for it (problems' unplaced: unknown keys had no card to land on)."""
    forms = [
        {
            'key': 'existing|Merci|fr',
            'form': 'Merci',
            'group': 'existing',
            'class': ['existing'],
            'lang': None,
            'confidence': None,
            'why': None,
            'current': 'fr',
            'carried': 'marks',
            'tag': False,
            'places': 1,
        },
        {
            'key': 'existing|Aloha|haw',
            'form': 'Aloha',
            'group': 'existing',
            'class': ['existing'],
            'lang': None,
            'confidence': None,
            'why': None,
            'current': 'haw',
            'carried': 'mixed',
            'tag': False,
            'places': 1,
        },
    ]
    lp = {'version': 2, 'forms': forms, 'parts': [[4, 7, 0, 4, 0], [5, 9, 0, 4, 1]]}
    assert workorder_check.check_language_parts({'language_parts': json.loads(json.dumps(lp))}, 80) == []
    p = probs(tmp_path, {}, ai=dict(ai_order(), language_parts=lp))
    assert not [x for x in p['unplaced'] if 'unknown keys' in str(x.get('why'))], p['unplaced']
    assert not [x for x in p['fields'] if 'unknown keys' in str(x.get('why'))]
