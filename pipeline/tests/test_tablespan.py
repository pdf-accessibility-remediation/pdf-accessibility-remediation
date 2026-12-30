"""#227: a printed table on a scan that goes on over the next pages, offered, approved and built as one (lib/tablespan.py). Synthetic pages, invented
words. The veraPDF check runs where veraPDF is installed.

    python -m pytest tests/test_tablespan.py -q
"""

import copy
import hashlib
import json
import os
import re
import subprocess

import pikepdf
import pypdfium2 as pdfium
import pytest
import scanpages as sp
from test_approvals import NAME, a_run, choice, core, data_of, execute, finish, order, tags
from test_tablereview import offer_of, state, table_of, texts

from lib import auditrows, plpages, scantables, tablereview, tablespan
from review import approvals, sessions

MORE = [
    ('Hilo', '130', '15', '3.1'),
    ('Kona', '91', '12', '2.5'),
    ('Hana Bay', '244', '30', '4.1'),
    ('Puna', '71', '9', '1.7'),
    ('Kau', '313', '40', '4.2'),
]
LAST = [
    ('Lihue', '140', '16', '3.4'),
    ('Kapaa', '95', '13', '2.7'),
    ('Hanapepe', '251', '33', '4.5'),
    ('Koloa', '79', '7', '1.4'),
    ('Total', '1310', '209', '3.3'),
]
FIRST = [row for row in sp.ROWS if row[0] != 'Total']
TOWNS = 'Aiea Anini Ewa Haena Haiku Halawa Hauula Honaunau Kaaawa Kahana Kailua Kalaheo Keaau Keokea Laie'.split()
LONG = FIRST + [
    (name, str(100 + 7 * i), str(10 + i), f'{2 + i / 10:.1f}') for i, name in enumerate(TOWNS)
]  # fills the page
NUMBERED = 'Table 3. Houses and wells'
LEVELS = [[(230, 'Wells')], [(40, 'Town'), (160, 'Houses'), (230, 'Dug'), (300, 'Drilled')]]


def part(rows, over=(), under=(), head=sp.HEAD, xs=sp.XS, number=None, levels=False, running=''):
    """One page: (lines, rules) as sp.pdf() takes them. over, under: the lines above and under the table; number: its page number; running: its head."""
    lines = [sp.words(30, (40, running))] if running else []
    lines += [sp.words(118 - 14 * (len(over) - 1 - i), (40, text)) for i, text in enumerate(over)]
    if levels:
        lines += [sp.words(134 + 13 * i, *line) for i, line in enumerate(LEVELS)]
        y = 165
        rules = [(130, 36, 325), (145, 226, 325), (160, 36, 325)]
    else:
        lines += [sp.words(134, *zip(xs, head))]
        y = 152
        rules = [(130, 36, 325), (147, 36, 325)]
    lines += sp.grid(y, rows, xs)
    end = y + 12 * len(rows)
    lines += [sp.words(end + 12 + 11 * i, (40, text)) for i, text in enumerate(under)]
    if number:
        lines.append(sp.words(570, (200, number)))
    return lines, [*rules, (end + 3, 36, 325)]


def pages(path, *parts, **k):
    return sp.pdf(str(path), list(parts), **k)


def two(path, over=('Table 3 (continued)',), under=('Source: an invented survey of towns',), **second):
    return pages(path, part(FIRST, (NUMBERED,), under, number='41'), part(MORE, over, number='42', **second))


def three(path, **k):
    return pages(
        path,
        part(FIRST, (NUMBERED,), ('Note: wells that are dry',), number='41', **k),
        part(MORE, ('Table 3 (continued)',), number='42', **k),
        part(LAST, ('Table 3 (continued)',), ('Source: an invented survey',), number='43', **k),
    )


def why_not(path):
    got = offer_of(path)
    assert not any('parts' in o for o in got['offers']), 'joined'
    return [x['why'] for x in got.get('not_joined', [])]


# ---- what is joined
def test_a_table_over_three_pages_is_one_offer(tmp_path):
    got = offer_of(three(tmp_path / 'a.pdf'))
    (o,) = got['offers']
    assert got['not_offered'] == [] and 'not_joined' not in got
    assert (o['id'], o['page'], o['pages']) == ('t-1-1', 1, [1, 2, 3])
    assert texts(o) == [list(sp.HEAD), *map(list, FIRST + MORE + LAST)]  # the column names once, every row in order
    assert [p['rows'] for p in o['parts']] == [[0, 6], [6, 11], [11, 16]]
    assert [p['repeated_header_rows'] for p in o['parts']] == [0, 1, 1]
    assert [p['continued_line'] for p in o['parts']] == [None, 'Table 3 (continued)', 'Table 3 (continued)']
    assert o['notes'] == ['The notes under the table on PDF 1 are read after the whole table.']
    assert [o[k] for k in ('crop', 'crop_sha256', 'crop_box', 'bbox')] == [
        o['parts'][0][k] for k in ('crop', 'crop_sha256', 'crop_box', 'bbox')
    ]
    assert len({p['crop'] for p in o['parts']}) == 3 and all((tmp_path / p['crop']).is_file() for p in o['parts'])
    assert tablespan.whole(o) and tablereview.check(o, 1, 1) == ''


@pytest.mark.parametrize(
    'over',
    [
        ('Table 3 (continued)',),
        ('Table 3. Houses and wells (continued)',),
        ('Table 3. Houses and wells',),
        ('(continued)',),
        ('TABLE 3, continued',),
    ],
)
def test_each_sign_of_one_table_joins_it(tmp_path, over):
    (o,) = offer_of(two(tmp_path / 'a.pdf', over))['offers']
    assert o['pages'] == [1, 2] and len(o['rows']) == 11


def test_a_running_head_may_stand_over_the_later_part(tmp_path):
    first = part(FIRST, (NUMBERED,), running='40 THE VALLEY')
    for running, joined in (('THE VALLEY 41', 1), ('and then they went to the coast', 0)):
        path = pages(tmp_path / 'a.pdf', first, part(MORE, ('Table 3 (continued)',), running=running))
        assert sum('parts' in o for o in offer_of(path)['offers']) == joined, running


def test_the_same_column_names_alone_join_nothing(tmp_path):
    """Two tables may have the same column names: the later page has to say that it goes on."""
    path = pages(tmp_path / 'a.pdf', part(LONG, (NUMBERED,)), part(MORE))
    assert why_not(path) == ['nothing over the later page says that it is the same table']
    path = pages(tmp_path / 'b.pdf', part(LONG, (NUMBERED,)), part(MORE, ('(continued)',)))
    (o,) = offer_of(path)['offers']
    assert o['pages'] == [1, 2] and len(o['rows']) == 1 + len(LONG) + len(MORE)


def test_a_note_names_the_row_of_the_whole_table(tmp_path):
    rows = [list(row) for row in MORE]
    rows[2][2] = ''
    path = two(tmp_path / 'a.pdf')
    with_gap = pages(path, part(FIRST, (NUMBERED,)), part(rows, ('Table 3 (continued)',)))
    with pikepdf.open(with_gap, allow_overwriting_input=True) as p:
        page = p.pages[1]
        ink = f'/Artifact BMC 230 {sp.H - 184} 9 6 re f EMC\n'  # printed, and not read
        page.obj.Contents = p.make_stream(ink.encode() + page.obj.Contents.read_bytes())
        p.save(with_gap, deterministic_id=True)
    (o,) = offer_of(with_gap)['offers']
    assert o['rows'][8][0]['text'] == 'Hana Bay'
    assert o['notes'] == ['Something is printed in row 9, column 3, but no text was read there.']
    assert any(t.startswith('PDF 2: 1 cell has no text') for t in o['uncertain'])


# ---- what is never joined
OTHER_NAMES = ('Town', 'Houses', 'Roads', 'Share')
PROSE = 'the people of the valley moved their houses to the hill'


@pytest.mark.parametrize(
    'name, first, second, why',
    [
        ('prose under the first part', dict(under=(PROSE,)), {}, 'other text stands under'),
        (
            'prose after the notes',
            dict(under=('Source: an invented survey', '', '', PROSE)),
            {},
            'other text stands under',
        ),
        ('prose over the later part', {}, dict(over=(PROSE, 'Table 3 (continued)')), 'other words stand over'),
        ('another title', {}, dict(over=('Table 3. Roads and bridges (continued)',)), 'other words stand over'),
        ('other column names', {}, dict(head=OTHER_NAMES), 'column names are not the same'),
        ('other columns', {}, dict(xs=(40, 120, 180, 300)), 'columns stand in other places|column'),
        ('a row that goes on', {}, dict(rows=[('and the coast', '130', '15', '3.1'), *MORE]), 'a row may go on'),
        ('only the names say so', dict(rows=LONG), dict(over=()), 'nothing over the later page'),
    ],
)
def test_what_may_be_another_table_is_not_joined(tmp_path, name, first, second, why):
    a = {'rows': FIRST, 'over': (NUMBERED,), 'number': '41', **first}
    b = {'rows': MORE, 'over': ('Table 3 (continued)',), 'number': '42', **second}
    said = why_not(pages(tmp_path / 'a.pdf', part(**a), part(**b)))
    assert len(said) == 1 and re.search(why, said[0]), (name, said)
    assert not list(tmp_path.glob('figures/*_p002.png'))  # no picture is left of a part that isn't offered


def test_two_numbers_are_two_tables(tmp_path):
    path = two(tmp_path / 'a.pdf', ('Table 4. Houses and wells',))
    got = offer_of(path)
    assert [o['id'] for o in got['offers']] == ['t-1-1', 't-2-1'] and not any('parts' in o for o in got['offers'])


def test_the_last_part_needs_a_closing_line(tmp_path):
    lines, rules = part(MORE, ('Table 3 (continued)',))
    said = why_not(pages(tmp_path / 'a.pdf', part(FIRST, (NUMBERED,)), (lines, rules[:-1])))
    assert said == ['no printed line closes it']


def test_facing_pages_with_other_columns_are_not_joined(tmp_path):
    """The right-hand page holds further columns of the same rows: also when it says "continued" and stands at the same places."""
    assert not any('parts' in o for o in offer_of(sp.facing(str(tmp_path / 'a.pdf')))['offers'])
    further = part(MORE, ('Table 3 (continued)',), head=('Town', 'Roads', 'Mills', 'Ponds'))
    said = why_not(pages(tmp_path / 'b.pdf', part(FIRST, (NUMBERED,)), further))
    assert said == ['the column names are not the same on every page']


def test_more_than_five_pages_stay_on_the_list(tmp_path):
    more = [part(MORE, ('Table 3 (continued)',), number=str(42 + i)) for i in range(5)]
    path = pages(tmp_path / 'a.pdf', part(FIRST, (NUMBERED,), number='41'), *more)
    got = offer_of(path)
    assert got['offers'] == [] and len(got['not_offered']) == 6
    assert got['not_joined'] == [{'pages': [1, 2, 3, 4, 5, 6], 'why': 'it goes on over more than 5 pages'}]


def test_one_part_that_can_not_be_read_keeps_the_whole_table_on_the_list(tmp_path):
    path = pages(
        tmp_path / 'a.pdf',
        part(FIRST, (NUMBERED,)),
        part(MORE, ('Table 3 (continued)',), head=OTHER_NAMES),
        part(LAST, ('Table 3 (continued)',)),
    )
    got = offer_of(path)
    assert got['offers'] == [] and [x['page'] for x in got['not_offered']] == [1, 2, 3]


@pytest.mark.parametrize('names, joined', [(sp.HEAD, True), (OTHER_NAMES, False)])
def test_a_table_above_the_first_part_keeps_its_name_and_picture(tmp_path, monkeypatch, names, joined):
    """Three tables on the page: the first is stopped by the later look, the second is offered, the third goes on over the page."""

    def small(y, number, rows):
        lines = [sp.words(y, (40, f'Table {number}. Houses and wells')), sp.words(y + 24, *zip(sp.XS, sp.HEAD))]
        return lines + sp.grid(y + 42, rows), [(y + n, 36, 325) for n in (20, 37, 45 + 12 * len(rows))]

    tables = [small(30, 1, MORE), small(200, 2, LAST), small(370, 3, FIRST)]
    path = str(tmp_path / 'a.pdf')
    first = [line for lines, _ in tables for line in lines], [rule for _, rules in tables for rule in rules]
    pages(path, first, part(MORE, ('Table 3 (continued)',), head=names))
    real = tablereview._once_more

    def look(offer, *rest):
        return (None, 'stopped') if offer['caption'].startswith('Table 1') else real(offer, *rest)

    monkeypatch.setattr(tablereview, '_once_more', look)
    got = offer_of(path)
    assert [(o['id'], 'parts' in o) for o in got['offers']] == [('t-1-2', False), ('t-1-3', True)][: 1 + joined]
    for name, sha in (x for o in got['offers'] for x in tablespan.pictures(o)):
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == sha, name
    assert len(list(tmp_path.glob('figures/*'))) == (3 if joined else 1)


# ---- what is built
def built(path, o, cols=1):
    """Builds the table in a copy, through tablespan alone. -> (the copy's path, what build() said)."""
    out = str(path)[:-4] + '_built.pdf'
    with pikepdf.open(path) as pdf:
        said = tablespan.build(pdf, o, o['header_rows'], cols)
        pdf.save(out, deterministic_id=True)
    return out, said


@pytest.mark.parametrize('form', [False, True])
def test_the_rows_of_every_page_stand_in_one_table(tmp_path, form):
    path = pages(
        tmp_path / 'a.pdf',
        part(FIRST, (NUMBERED,), ('Source: a survey',)),
        part(MORE, ('Table 3 (continued)',), ('Note: dry wells',)),
        form=form,
    )
    (o,) = offer_of(path)['offers']
    with pikepdf.open(path) as pdf:
        before, _ = state(pdf)
    out, said = built(path, o)
    with pikepdf.open(out) as pdf:
        after, bad = state(pdf)
    assert bad == []
    gone = {run for run in said['again']}
    assert len(gone) == 4 + 3 and {x[:3] for x in before} - {x[:3] for x in after} == gone  # only what is printed again
    inside = tablespan.runs(o)
    assert [x[:3] for x in before if x[:3] not in inside] == [x[:3] for x in after if x[:3] not in inside]
    rows = table_of(out)
    assert [[cell[1] for cell in row] for row in rows] == texts(o)
    assert {cell[:1] + cell[2:3] for cell in rows[0]} == {('TH', 'Column')} | {('TH', 'Both')}
    assert all(row[0][0] == 'TH' and row[0][2] == 'Row' for row in rows[1:])
    assert tags(out, 'Table') == 1 and tags(out, 'TR') == 11 and (said['rows'], said['pages']) == (11, [1, 2])


def test_values_on_a_later_page_name_the_headers_of_the_first(tmp_path):
    path = pages(
        tmp_path / 'a.pdf',
        part(FIRST, (NUMBERED,), levels=True),
        part(MORE, ('Table 3 (continued)',), levels=True),
    )
    (o,) = offer_of(path)['offers']
    assert o['header_rows'] == 2
    out, said = built(path, o)
    rows = table_of(out)
    assert len(rows) == 12 and rows[-1][3][4] == ['Wells', 'Drilled', 'Kau'], rows[-1]
    with pikepdf.open(out) as pdf:
        names = pdf.Root.StructTreeRoot.IDTree.Names
        assert len({bytes(names[i]) for i in range(0, len(names), 2)}) == len(names) // 2
    # with one header row the later pages' second one would be lost
    assert 'print 2 header rows again' in tablereview.check(o, 1, 1)


@pytest.mark.parametrize(
    'case, why',
    [
        ('taken', 'already belong to another table'),
        ('gone', 'no longer in the tag tree'),
        ('order', 'not read one after the other'),
        ('stream', 'could not be found in the page'),
        ('spoken', 'has its own spoken text'),
    ],
)
def test_a_conflict_on_one_page_leaves_every_page_as_it_was(tmp_path, case, why):
    """The first part could be built. The second can't, so nothing is written on either page."""
    path = two(tmp_path / 'a.pdf')
    (o,) = offer_of(path)['offers']
    with pikepdf.open(path) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        slot = pdf.Root.StructTreeRoot.ParentTree.Nums[3]
        run = o['rows'][8][1]['runs'][0][1]
        if case == 'taken':
            slot[run].S = pikepdf.Name.TD
            slot[run].P = pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.TR, P=doc))
        elif case == 'gone':
            slot[run] = None
        elif case == 'order':  # the second page is read before the first
            on = {pdf.pages[i].obj.objgen: i for i in (0, 1)}
            doc.K = pikepdf.Array(sorted(doc.K, key=lambda e: -on[e.Pg.objgen]))
        elif case == 'stream':
            page = pdf.pages[1].obj
            head = o['parts'][1]['header'][0][0]['runs'][0][1]
            page.Contents = pdf.make_stream(page.Contents.read_bytes().replace(b'/MCID %d>>' % head, b'/MCID 900>>'))
        else:
            slot[o['parts'][1]['again'][0][1]].ActualText = pikepdf.String('Table 3, page two')
        before = pdf.Root.StructTreeRoot.unparse(resolved=False), len(pdf.objects), str(list(doc.K))
        with pytest.raises(tablereview.Refused, match=why):
            tablespan.build(pdf, o, 1, 1)
        assert before == (pdf.Root.StructTreeRoot.unparse(resolved=False), len(pdf.objects), str(list(doc.K)))
        assert not any(str(e.S) == '/Table' for e in doc.K)


# ---- the review and the executor
@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    return a_run(tmp_path, three)


def test_an_approved_table_is_built_over_its_pages(run, tmp_path):
    R, path = run
    digest = (R / '_audit' / 'digest.json').read_text()
    assert not any(word in digest for word in ('"parts"', 'not_joined', 'repeated_header_rows'))
    (t,) = data_of(R)[0]['addable']['scan_table']
    assert t['label'] == 'Table on PDF 1–3' and t['page'] == 1
    finish(R, [choice(t, header_rows=1, header_cols=1)])
    r, out, log = execute(R, path, tmp_path)
    assert r.returncode == 0, r.stderr
    assert not log['rejected'] and not log['failed'], (log['rejected'], log['failed'])
    (b,) = log['tables_from_scans']['built']
    assert (b['page'], b['pages'], b['rows']) == (1, [1, 2, 3], 16) and 'again' not in b
    assert (tags(out, 'Table'), tags(out, 'TR')) == (1, 16)
    for x, y in zip(pdfium.PdfDocument(path), pdfium.PdfDocument(out)):  # nothing printed or drawn has changed
        assert x.render(scale=2).to_pil().tobytes() == y.render(scale=2).to_pil().tobytes()
        assert x.get_textpage().get_text_range() == y.get_textpage().get_text_range()
    for number, page in enumerate(plpages.Pages(out).pages, 1):
        hidden = ' '.join(
            w[4] for w in scantables.page_words([c for c in page.chars if c.get('tag') == 'Artifact'], hidden=True)
        )
        again = 'Table 3 (continued) Town Houses Wells Share'
        assert hidden.startswith(again) if number > 1 else 'Town' not in hidden, (number, hidden)


def test_the_report_counts_the_table_as_built_on_each_page(run):
    R, _ = run
    offers = json.loads((R / '_audit' / tablereview.FILE).read_text())
    found = json.loads((R / '_audit' / 'digest.json').read_text())['scan_tables']
    assert [row.get('offer') for row in offers['tables']] == ['t-1-1'] * 3
    can = auditrows.buildable(found, offers)
    assert [can[id(entry)] for entry in found] == [('t-1-1', '')] * 3
    built_ = {'id': 't-1-1', 'page': 1, 'pages': [1, 2, 3]}
    assert auditrows._entries_of(built_, found, can) == found


def test_only_the_whole_table_can_be_approved(run):
    R, _ = run
    (t,) = data_of(R)[0]['addable']['scan_table']
    wo, refused = order(R, [choice(t, header_rows=1, header_cols=1)])
    assert not refused
    found = approvals.load(str(R))

    def checked(change):
        mine, said = copy.deepcopy(wo), []
        change(mine['tables_from_scans'])
        approvals.check_orders(mine, found, lambda where, item, why: said.append(why))
        return len(mine.get('tables_from_scans') or []), said

    assert checked(lambda rows: None) == (1, [])

    def fewer(rows):
        rows[0]['offer']['parts'].pop()

    def other_order(rows):
        rows[0]['offer']['parts'].reverse()

    for change in (fewer, other_order):
        assert checked(change) == (0, [approvals.AGAIN])
    alone = {**copy.deepcopy(t['offer']), 'id': 't-2-1', 'page': 2}
    alone = {k: v for k, v in alone.items() if k not in ('parts', 'pages', 'notes')}
    alone['rows'] = t['offer']['parts'][1]['header'] + t['offer']['rows'][6:11]
    found['tables']['t-2-1'] = alone  # the same page offered as a table of its own
    entry = {**wo['tables_from_scans'][0], 'id': 't-2-1', 'offer': alone, 'sha': tablereview.sha(alone)}
    assert checked(lambda rows: rows.append(entry)) == (1, [approvals.OVERLAP])
    twice = {'kind': 'scan_table', 'offer': alone, 'sha': tablereview.sha(alone)}
    value = {'sha': twice['sha'], 'header_rows': 1, 'header_cols': 1}
    assert approvals.add(wo, twice, value, NAME) == approvals.OVERLAP


def test_a_changed_picture_or_a_part_out_of_place_is_never_shown(run):
    R, _ = run
    file = R / '_audit' / tablereview.FILE
    saved = json.loads(file.read_text())
    assert approvals.load(str(R))['stale'] == 0
    changed = copy.deepcopy(saved)
    changed['offers'][0]['parts'][1]['rows'] = [6, 10]
    file.write_text(json.dumps(changed))
    assert approvals.load(str(R)) == {**approvals.load(str(R)), 'tables': {}, 'stale': 1}
    file.write_text(json.dumps(saved))
    for part_of_it in saved['offers'][0]['parts']:
        crop = R / '_audit' / part_of_it['crop']
        good = crop.read_bytes()
        crop.write_bytes(good + b'x')
        assert approvals.load(str(R))['tables'] == {} and approvals.load(str(R))['stale'] == 1
        crop.unlink()
        assert approvals.load(str(R))['tables'] == {} and approvals.load(str(R))['stale'] == 1
        crop.write_bytes(good)
    assert approvals.load(str(R))['stale'] == 0


def test_another_review_has_the_picture_of_every_page(run):
    """The audit is cleared away after the report: the review that opens later shows the table from the copies."""
    R, path = run
    sessions.keep_audit(str(R), str(R / '_audit'), core.load(str(R / 'workorder.ai.json')), path)
    first, kept = approvals.load(str(R)), approvals.load(str(R / 'reviews'))
    assert kept['stale'] == 0 and kept['tables'] == first['tables'] and len(kept['tables']) == 1
    (offer,) = kept['tables'].values()
    for one in offer['parts']:
        copy_of_it = R / 'reviews' / '_audit' / one['crop']
        assert hashlib.sha256(copy_of_it.read_bytes()).hexdigest() == one['crop_sha256']


def test_not_one_table_leaves_every_page_as_text_and_on_the_list(run):
    """The review page saves "Not one table" as any other table that a person leaves as it is."""
    R, _ = run
    (t,) = data_of(R)[0]['addable']['scan_table']
    left = [{'kind': 'scan_table', 'target': t['target'], 'by': NAME, 'on': '2026-12-18'}]
    found = approvals.load(str(R))
    said = approvals.record({}, found, left)
    assert [x['page'] for x in said['tables']['kept']] == [1, 2, 3] and said['tables']['left'] == []
    assert approvals.record({}, found)['tables']['left'] == [1, 2, 3]
    lines = approvals.said(said, {}, lambda ps: 'PDF ' + ', '.join(map(str, ps)), str)
    assert any('PDF 1, 2, 3: left as ordinary text' in line for line in lines)


VERAPDF = os.path.expanduser('~/verapdf/verapdf')


def failed_rules(path):
    java = '/opt/homebrew/opt/openjdk@21/bin'
    r = subprocess.run(
        [VERAPDF, '--format', 'json', '-f', 'ua1', path],
        capture_output=True,
        text=True,
        env={**os.environ, 'PATH': java + ':' + os.environ['PATH']},
    )
    (job,) = json.loads(r.stdout)['report']['jobs']
    result = job['validationResult']
    details = (result[0] if isinstance(result, list) else result)['details']
    return {(x['clause'], x['testNumber']) for x in details['ruleSummaries'] if x['status'] == 'failed'}


@pytest.mark.skipif(not os.path.exists(VERAPDF), reason='veraPDF is not installed')
@pytest.mark.parametrize('levels', [False, True])
def test_the_built_table_fails_no_rule_that_the_scan_did_not(tmp_path, monkeypatch, levels):
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    R, path = a_run(tmp_path, lambda f: three(f, levels=levels))
    (t,) = data_of(R)[0]['addable']['scan_table']
    finish(R, [choice(t, header_rows=2 if levels else 1, header_cols=1)])
    r, out, log = execute(R, path, tmp_path)
    assert r.returncode == 0 and len(log['tables_from_scans']['built']) == 1, r.stderr
    after = failed_rules(out)
    assert after <= failed_rules(path) and not any(clause == '7.5' for clause, _ in after), after
