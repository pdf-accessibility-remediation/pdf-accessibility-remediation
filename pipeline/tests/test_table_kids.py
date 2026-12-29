"""#227 (254): a tag that a decision takes out of its role as a table's caption leaves the table and is read beside it (PDF/UA 7.2-3: a table
holds rows, groups of rows and a caption, nothing else). Made-up books: each tag carries its name in /T, and a tag with a place prints that name."""

import json, re

import pikepdf
import pytest

from lib import glance, topics
from test_hyphens import PIPE, run

N = pikepdf.Name


def E(S, name, *kids, at=None, **keys):
    return {'S': S, 'name': name, 'kids': kids, 'at': at, 'keys': keys}


def row(name, y, page=1, x=72):
    return E('TR', name + ' row', E('TD', name, at=(page, y, x)))


def table(*kids, name='grid', **keys):
    return E('Table', name, *kids, **keys)


CAP = dict(at=(1, 100, 72))


def make(path, tree, rolemap=None, pages=3):
    """Writes the book and returns {name: '<object number> 0'}."""
    pdf = pikepdf.new()
    draw, own = {p: [] for p in range(1, pages + 1)}, {p: [] for p in range(1, pages + 1)}
    font = pdf.make_indirect(
        pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    )
    for p in range(1, pages + 1):
        pdf.add_blank_page(page_size=(612, 792))
        pdf.pages[-1].Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
        pdf.pages[-1].StructParents = p - 1
    st = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructTreeRoot))
    ids = []

    def write(node, par):
        e = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N('/' + node['S']), P=par, T=node['name']))
        ks = []
        for k, v in node['keys'].items():
            e['/' + k] = pikepdf.String(v) if isinstance(v, str) else v
            if k == 'ID':
                ids.append((v, e))
        if node['at']:
            p, y, x = node['at']
            m = len(own[p])
            own[p].append(e)
            e.Pg = pdf.pages[p - 1].obj
            ks.append(m)
            draw[p].append(f'/{node["S"]} <</MCID {m}>> BDC BT /F1 10 Tf {x} {792 - y} Td ({node["name"]}) Tj ET EMC')
        e.K = pikepdf.Array(ks + [write(k, e) for k in node['kids']])
        return e

    st.K = pikepdf.Array([write(E('Document', 'doc', *tree), st)])
    st.ParentTree = pdf.make_indirect(
        pikepdf.Dictionary(Nums=pikepdf.Array([x for p in own for x in (p - 1, pikepdf.Array(own[p]))]))
    )
    st.ParentTreeNextKey = pages
    if ids:
        st.IDTree = pikepdf.Dictionary(
            Names=pikepdf.Array([x for v, e in sorted(ids, key=lambda i: i[0]) for x in (pikepdf.String(v), e)])
        )
    if rolemap:
        st.RoleMap = pikepdf.Dictionary({'/' + a: N('/' + b) for a, b in rolemap.items()})
    for p, ls in draw.items():
        pdf.pages[p - 1].Contents = pdf.make_stream('\n'.join(ls).encode())
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en-US')
    pdf.save(path)
    with pikepdf.open(path) as pdf:
        return {str(e.T): f'{e.objgen[0]} 0' for e in elems(pdf.Root.StructTreeRoot)}


def ks(e):
    k = e.get('/K')
    k = list(k) if isinstance(k, pikepdf.Array) else [] if k is None else [k]
    return [x for x in k if isinstance(x, pikepdf.Dictionary) and '/S' in x]


def elems(e):
    return [y for k in ks(e) for y in [k, *elems(k)]]


def shape(e):
    """The tree in words: 'H3 cap, Table(TR a row, TR b row)'; cells are left out."""
    return ', '.join(
        f'{str(k.S)[1:]}({shape(k)})'
        if str(k.S)[1:] in ('Table', 'Div', 'TD') and ks(k)
        else f'{str(k.S)[1:]} {k.get("/T", "")}'.strip()
        for k in ks(e)
    )


def case(tmp_path, tree, wo, rolemap=None, look=None, script='apply.py'):
    """(the result's tree in words, the log, what look(pdf) returns). wo: a function of {name: object}."""
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'workorder.json'
    at = make(src, tree, rolemap)
    w.write_text(json.dumps(wo(at) if callable(wo) else wo))
    run(script, src, w, out, env={'PYTHONPATH': PIPE})
    run('verify.py', src, out)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and not log['failed'], (
        ver,
        log['failed'],
    )
    assert ver['index']['dangling'] == 0, ver['index']
    with pikepdf.open(out) as pdf:
        st = pdf.Root.StructTreeRoot
        rm = {str(k): str(v) for k, v in (st.get('/RoleMap') or {}).items()}
        for e in elems(st):
            assert all(k.P.objgen == e.objgen for k in ks(e))  # the way up agrees with the way down
        return shape(st.K[0] if isinstance(st.K, pikepdf.Array) else st.K), log, look(pdf, rm) if look else None


def to(**types):
    return lambda at: {'retype': [{'obj': at[n], 'type': t} for n, t in types.items()]}


def moved(log):
    return [(x['type'], x['side'], x['by']) for x in (log.get('table_kids') or {}).get('moved', [])]


def found(log):
    return (log.get('table_kids') or {}).get('found', [])


# ------------------------------------------------------------------ which side
def test_a_caption_above_that_becomes_a_heading_is_read_before_its_table(tmp_path):
    got, log, _ = case(
        tmp_path,
        [
            E('P', 'intro', at=(1, 60, 72)),
            table(E('Caption', 'cap', **CAP), row('a', 120), row('b', 140)),
            E('P', 'end', at=(1, 200, 72)),
        ],
        to(cap='H3'),
    )
    assert got == 'P intro, H3 cap, Table(TR a row, TR b row), P end'
    assert (
        moved(log) == [('H3', 'before', 'page')]
        and log['applied']['retype → H3'] == 1
        and not log['rejected']
        and not found(log)
    )


def test_a_caption_below_that_becomes_a_paragraph_is_read_after_it(tmp_path):
    got, log, _ = case(
        tmp_path,
        [table(row('a', 120), row('b', 140), E('Caption', 'cap', at=(1, 160, 72))), E('P', 'end', at=(1, 200, 72))],
        to(cap='P'),
    )
    assert got == 'Table(TR a row, TR b row), P cap, P end' and moved(log) == [('P', 'after', 'page')]


def test_the_page_decides_over_the_place_in_the_tags(tmp_path):
    got, log, _ = case(
        tmp_path, [table(E('Caption', 'cap', at=(1, 160, 72)), row('a', 120), row('b', 140))], to(cap='P')
    )
    assert got == 'Table(TR a row, TR b row), P cap' and moved(log) == [('P', 'after', 'page')]


def test_a_caption_beside_the_table_takes_the_side_of_its_place(tmp_path):
    beside = dict(at=(1, 130, 400))
    rows = [row('a', 120), row('b', 140)]
    for i, (kids, want) in enumerate(
        (
            ([E('Caption', 'cap', **beside), *rows], 'P cap, Table(TR a row, TR b row)'),
            ([*rows, E('Caption', 'cap', **beside)], 'Table(TR a row, TR b row), P cap'),
        )
    ):
        d = tmp_path / str(i)
        d.mkdir()
        got, log, _ = case(d, [table(*kids)], to(cap='P'))
        assert got == want and moved(log)[0][2] == 'place'


def test_a_caption_between_rows_that_no_side_fits_stays_a_caption(tmp_path):
    got, log, _ = case(
        tmp_path, [table(row('a', 120), E('Caption', 'cap', at=(1, 130, 400)), row('b', 140))], to(cap='P')
    )
    assert got == 'Table(TR a row, Caption cap, TR b row)' and not moved(log) and 'retype → P' not in log['applied']
    (r,) = log['rejected']
    assert (
        r['op'].startswith('retype ')
        and 'whether it is read before the table or after it' in r['why']
        and r['page'] == 1
    )


def test_a_table_over_several_pages_sends_nothing_past_its_rows_on_another_page(tmp_path):
    """Its own page decides when no row is passed; a line between the rows of two pages stays, and one that is last or first keeps that side."""
    a, b, c = row('a', 640), row('b', 660), row('c', 100, page=2)
    cap = lambda p, y: E('Caption', 'cap', at=(p, y, 72))
    rows = 'TR a row, TR b row, TR c row'
    for i, (kids, want, how) in enumerate(
        (
            ([a, cap(1, 600), b, c], f'P cap, Table({rows})', 'page'),
            ([a, cap(2, 160), b, c], f'Table({rows}), P cap', 'page'),
            ([a, cap(3, 60), b, c], f'Table({rows}), P cap', 'page'),
            ([a, b, c, cap(2, 60)], f'Table({rows}), P cap', 'place'),
            ([a, b, cap(2, 60), c], 'Table(TR a row, TR b row, Caption cap, TR c row)', None),
            ([a, b, cap(1, 700), c], 'Table(TR a row, TR b row, Caption cap, TR c row)', None),
        )
    ):
        d = tmp_path / str(i)
        d.mkdir()
        got, log, _ = case(d, [table(*kids)], to(cap='P'))
        assert got == want, i
        assert [m[2] for m in moved(log)] == ([how] if how else []) and bool(log['rejected']) is (how is None), i


def test_the_heading_of_the_next_column_is_not_read_before_the_table(tmp_path):
    """It stands higher on the page than the table at the foot of the column before it, and is read after it."""
    tree = [
        E('P', 'left', at=(1, 60, 72)),
        table(row('a', 600), row('b', 620), E('Caption', 'next', at=(1, 60, 330))),
        E('P', 'right', at=(1, 80, 330)),
    ]
    got, log, _ = case(tmp_path, tree, to(next='H2'))
    assert got == 'P left, Table(TR a row, TR b row), H2 next, P right' and moved(log) == [('H2', 'after', 'place')]


# ------------------------------------------------------------------ what is moved, and what goes with it
def test_a_caption_that_stays_a_caption_is_not_touched(tmp_path):
    got, log, _ = case(tmp_path, [table(E('Caption', 'cap', **CAP), row('a', 120))], {})
    assert got == 'Table(Caption cap, TR a row)' and 'table_kids' not in log


def test_two_that_leave_one_table_keep_their_order(tmp_path):
    kids = [E('Caption', 'one', at=(1, 80, 72)), E('Caption', 'two', at=(1, 100, 72)), row('a', 120)]
    for i, names in enumerate((('one', 'two'), ('two', 'one'))):  # in whatever order the work order names them
        d = tmp_path / str(i)
        d.mkdir()
        got, log, _ = case(d, [table(*kids)], to(**{n: 'P' for n in names}))
        assert got == 'P one, P two, Table(TR a row)'
    d = tmp_path / 'apart'
    d.mkdir()  # one by its style, the other by its own decision, at another step
    got, _, _ = case(
        d,
        [table(E('TTitle', 'one', at=(1, 80, 72)), kids[1], row('a', 120))],
        lambda at: {'rolemap': {'TTitle': 'H3'}, **to(two='P')(at)},
        {'TTitle': 'Caption'},
    )
    assert got == 'TTitle one, P two, Table(TR a row)'


def test_language_page_spoken_text_and_index_entry_go_with_it(tmp_path):
    cap = E('Caption', 'cap', E('Span', 'inside', at=(1, 100, 72)), ID='cap-1', ActualText='inside')

    def look(pdf, _rm):
        e = next(e for e in elems(pdf.Root.StructTreeRoot) if e.get('/T') == 'cap')
        at = list(pdf.Root.StructTreeRoot.IDTree.Names)
        return (
            str(e.Lang),
            str(e.ActualText),
            any(str(a) == 'cap-1' and b.objgen == e.objgen for a, b in zip(at[::2], at[1::2])),
        )

    got, _, facts = case(tmp_path, [table(cap, row('a', 120), Lang='haw')], to(cap='P'), look=look)
    assert got == 'P cap, Table(TR a row)' and facts == ('haw', 'inside', True)


def test_a_table_inside_a_cell_keeps_its_heading_in_that_cell(tmp_path):
    inner = table(E('Caption', 'cap', at=(1, 120, 72)), row('a', 140), name='inner')
    got, _, _ = case(
        tmp_path, [table(E('TR', 'outer row', E('TD', 'cell', inner)), row('b', 160))], to(cap='P'), look=None
    )
    assert got == 'Table(TR outer row, TR b row)'
    with pikepdf.open(tmp_path / 'out.pdf') as pdf:
        assert (
            shape(next(e for e in elems(pdf.Root.StructTreeRoot) if e.get('/T') == 'cell')) == 'P cap, Table(TR a row)'
        )


def test_a_table_left_with_nothing_is_removed(tmp_path):
    got, log, ids = case(
        tmp_path,
        [E('P', 'intro', at=(1, 60, 72)), table(E('Caption', 'cap', **CAP), ID='t-1')],
        to(cap='P'),
        look=lambda pdf, _rm: '/IDTree' in pdf.Root.StructTreeRoot
        and len(pdf.Root.StructTreeRoot.IDTree.get('/Names', [])),
    )
    assert got == 'P intro, P cap' and not ids and len(log['empty_tags']['tables_removed']) == 1


def test_a_table_with_a_spoken_text_of_its_own_keeps_its_caption(tmp_path):
    got, log, _ = case(tmp_path, [table(E('Caption', 'cap', **CAP), row('a', 120), ActualText='cap a')], to(cap='P'))
    assert got == 'Table(Caption cap, TR a row)' and 'a spoken text of its own' in log['rejected'][0]['why']


def test_a_row_is_never_taken_out(tmp_path):
    got, log, _ = case(
        tmp_path, [table(row('a', 120), row('b', 140))], lambda at: {'retype': [{'obj': at['a row'], 'type': 'P'}]}
    )
    assert got == 'Table(TR a row, TR b row)' and 'a part of the table' in log['rejected'][0]['why']


# ------------------------------------------------------------------ each way in
def test_by_a_style_of_its_own(tmp_path):
    got, log, rm = case(
        tmp_path,
        [table(E('TTitle', 'cap', **CAP), row('a', 120))],
        {'rolemap': {'TTitle': 'H3'}},
        {'TTitle': 'Caption'},
        look=lambda _p, rm: rm['/TTitle'],
    )
    assert got == 'TTitle cap, Table(TR a row)' and rm == '/H3' and moved(log) == [('H3', 'before', 'page')]


def test_by_a_decision_on_the_standard_tag(tmp_path):
    got, log, _ = case(tmp_path, [table(E('Caption', 'cap', **CAP), row('a', 120))], {'rolemap': {'Caption': 'P'}})
    assert got == 'P cap, Table(TR a row)' and moved(log) == [('P', 'before', 'page')]


def test_a_later_decision_on_the_same_tag_wins(tmp_path):
    got, log, _ = case(
        tmp_path,
        [table(E('Caption', 'cap', **CAP), row('a', 120))],
        lambda at: {'rolemap': {'Caption': 'P'}, **to(cap='Caption')(at)},
    )
    assert got == 'Table(Caption cap, TR a row)' and not moved(log)


def test_as_a_note(tmp_path):
    got, log, _ = case(
        tmp_path,
        [table(row('a', 120), E('TNote', 'cap', at=(1, 160, 72)))],
        {'notes': {'styles': ['TNote'], 'id_prefix': 'n-'}},
        {'TNote': 'Caption'},
    )
    assert got == 'Table(TR a row), Note cap' and moved(log) == [('Note', 'after', 'page')]


def test_a_table_named_by_the_role_map(tmp_path):
    got, _, _ = case(
        tmp_path, [E('Grid', 'grid', E('Caption', 'cap', **CAP), row('a', 120))], to(cap='H3'), {'Grid': 'Table'}
    )
    assert got.startswith('H3 cap, Grid')


# apply.py as it is, but the check of the tables that op_retype makes finds nothing. Every other step's check is the real one
NO_CHECK_IN_RETYPE = f"""
import os, runpy, sys
sys.path.insert(0, {PIPE!r})
from lib import plumb_fix, apply_headings

real = apply_headings.settle_tables

def settle_tables(run, step, *wait):
    if step != 'retype':
        return real(run, step, *wait)
    run.log.setdefault('left_out', []).append(step)
    return []

apply_headings.settle_tables = settle_tables
runpy.run_path(os.path.join({PIPE!r}, 'apply.py'), run_name='__main__')
"""


def test_the_finished_tree_is_checked_once_more(tmp_path):
    """A step with no check of its own: apply.py without the one in op_retype. The heading is in the bookmarks, and the table it leaves empty goes."""
    (tmp_path / 'apply.py').write_text(NO_CHECK_IN_RETYPE, encoding='utf-8')
    tree = [
        E('H1', 'title', at=(1, 40, 72)),
        table(E('Caption', 'cap', **CAP), row('a', 120)),
        table(E('Caption', 'alone', at=(1, 200, 72)), name='other'),
    ]

    def look(pdf, _rm):
        with pdf.open_outline() as o:
            return [c.title for t in o.root for c in t.children]

    got, log, marks = case(tmp_path, tree, to(cap='H2', alone='P'), look=look, script=str(tmp_path / 'apply.py'))
    assert log['left_out'] == ['retype']  # the step asked for its check, once
    assert got == 'H1 title, H2 cap, Table(TR a row), P alone' and marks == ['cap'] and not found(log)
    assert [x['step'] for x in log['table_kids']['moved']] == ['check'] * 2 and len(
        log['empty_tags']['tables_removed']
    ) == 1


# ------------------------------------------------------------------ a caption the publisher's role map calls a paragraph
def test_a_remapped_caption_stays_one_at_the_edge_of_its_table(tmp_path):
    got, log, rm = case(
        tmp_path,
        [table(E('Caption', 'cap', **CAP), row('a', 120)), E('Caption', 'loose', at=(1, 200, 72))],
        {},
        {'Caption': 'P'},
        look=lambda _p, rm: rm,
    )
    assert got == 'Table(Caption cap, TR a row), P loose' and '/Caption' not in rm and 'table_kids' not in log


def test_a_remapped_caption_between_rows_is_listed(tmp_path):
    got, log, _ = case(
        tmp_path, [table(row('a', 120), E('Caption', 'cap', at=(1, 130, 72)), row('b', 140))], {}, {'Caption': 'P'}
    )
    assert (
        got == 'Table(TR a row, P cap, TR b row)' and not moved(log) and found(log) == [{'page': 1, 'types': {'P': 1}}]
    )


def test_a_listed_fault_names_the_page_of_its_text(tmp_path):
    """A plain container has no page of its own: the text in it does."""
    got, log, _ = case(
        tmp_path,
        [table(row('a', 60, page=2), E('Div', 'box', E('P', 'note', at=(2, 80, 72))), row('b', 100, page=2))],
        {},
    )
    assert 'Div(P note)' in got and not moved(log) and found(log) == [{'page': 2, 'types': {'Div': 1}}]


def test_a_remapped_caption_that_was_decided_moves_out(tmp_path):
    got, log, _ = case(
        tmp_path, [table(E('Caption', 'cap', **CAP), row('a', 120))], {'rolemap': {'Caption': 'H4'}}, {'Caption': 'P'}
    )
    assert got == 'H4 cap, Table(TR a row)' and moved(log) == [('H4', 'before', 'page')]


# ------------------------------------------------------------------ what came with the file
def test_a_fault_of_the_file_is_listed_and_never_moved(tmp_path):
    for i, wo in enumerate(({}, to(note='H3'))):  # a decision about its type doesn't change whose fault it is
        d = tmp_path / str(i)
        d.mkdir()
        got, log, _ = case(d, [table(E('P', 'note', **CAP), row('a', 120))], wo)
        assert re.fullmatch(r'Table\((P|H3) note, TR a row\)', got) and not moved(log)
        (x,) = [x for x in log['deferred'] if 'directly inside a table' in x['what']]
        assert x['page'] == 1 and x['what'].startswith('1 tag directly')


def test_review_md_names_every_tag_that_moved(tmp_path):
    tree = [
        table(E('Caption', 'cap', **CAP), row('a', 120), row('b', 140)),
        table(row('c', 300), E('Caption', 'below', at=(1, 330, 72))),
    ]
    R = tmp_path / 'run'
    R.mkdir()
    src = str(tmp_path / 'b.pdf')
    at = make(src, tree)
    wo = {'schema': 'workorder/0.1', 'source': {'file': 'b.pdf'}, **to(cap='H3', below='P')(at)}
    (R / 'workorder.json').write_text(json.dumps(wo))
    run('audit.py', src, tmp_path / 'audit')
    run('apply.py', src, R / 'workorder.json', R / 'b.pdf')
    run('verify.py', src, R / 'b.pdf')
    run('report.py', R, tmp_path / 'audit', '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert 'Tags Moved Out of a Table (2)' in md
    assert '| PDF 1 | cap | H3 | before the table |' in md and '| PDF 1 | below | P | after the table |' in md


def test_a_refused_type_is_put_in_plain_words():
    from lib import plainwhy as W

    line = W.refused_counts(
        [{'op': 'retype 12 0', 'why': 'H3 has no place inside a table: it stands between its rows'}]
    )
    assert (
        line
        == "1 change of tag type (a table can't hold a tag of that type, and the tag could not be moved out of it safely)"
    )


@pytest.mark.parametrize('n', [1, 3])
def test_the_line_for_staff(n):
    what = f'{n} tag{"" if n == 1 else "s"} directly inside a table, but not a row or a caption'
    rows = [{'kind': 'executor', 'text': glance._plain_exec(what), 'pages': [p]} for p in (4, 9)]
    assert all(topics.topic_of(r) == 'Tables and Lists' for r in rows)
    (one,) = topics.fold_issues(rows)
    assert one['text'] == '2 pages with tags directly inside a table that are not a row or a caption' and one[
        'pages'
    ] == [4, 9]
