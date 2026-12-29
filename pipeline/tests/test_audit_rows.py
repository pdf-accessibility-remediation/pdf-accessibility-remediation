"""test_audit_rows.py (#227): what the audit marked for a person reaches review.md, the overview and the review page's cards, every page
kept, and nothing is said when nothing was marked; the column names a table prints again stay headers. Synthetic; no network.

    python -m pytest tests/test_audit_rows.py -q
"""

import copy, json, os, re, subprocess, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
from test_review_group_approval import HERE, run_api  # noqa: E402
from lib import auditrows as A, digestfit, glance, topics  # noqa: E402
from review import core  # noqa: E402

pages = lambda ps: ', '.join(f'PDF {p}' for p in sorted({p for p in ps if p}))
DIGEST = {
    'left_out': {'lists': {'total': 446, 'shown': 200, 'pages_not_shown': [[9, 9], [60, 62]]}},
    'scan_tables': [
        {
            'page': 58,
            'label': '41',
            'kind': 'table',
            'rows': 12,
            'cols': 4,
            'why': ['a table title', '3 columns of numbers'],
            'caption': 'Table 3. Boats',
            'continues': {'page': 57, 'why': 'the same table number'},
        },
        {'page': 70, 'kind': 'unclear', 'rows': 5, 'cols': 3, 'why': ['columns of words']},
    ],
    'headings': [
        {'obj': f'{i} 0', 'page': i, 'text': t, 'style': s, 'running_head': k}
        for i, t, s, k in (
            (1, 'Boats', 'H2', 'likely'),
            (2, 'The Boats', 'H2', 'unclear'),
            (3, 'Retyped', 'H2', 'likely'),
            (4, 'Body', 'Odd', 'likely'),
            (5, 'CHAPTER ONE', 'H2', 'likely'),
        )
    ]
    + [{'obj': '9 0', 'page': 9, 'text': 'Real', 'style': 'H2'}],
    'empty_notes': {'count': 141, 'note_tags': 141, 'styles': ['Note'], 'pages': [3, 4]},
    'tables': [
        {'obj': '20 0', 'page': 7},
        {'obj': '21 0', 'page': 8, 'may_continue': {'obj': '20 0', 'column_names': 'not printed again'}},
        {'obj': '22 0', 'page': 9, 'may_continue': {'obj': '21 0'}},
    ],
    'figures': [
        {
            'obj': '30 0',
            'page': 11,
            'photographs': {'count': 3, 'at': ['top left', 'top right', 'bottom'], 'other_areas': 1},
        },
        {'obj': '31 0', 'page': 12, 'looks_like_text': True},
        {'obj': '32 0', 'page': 13},
    ],
}
WO = {
    'retype': [{'obj': '3 0', 'type': 'P'}],
    'rolemap': {'Odd': 'P'},
    'flatten': [{'obj': '22 0'}],
    'artifacts': {'text_rules': [{'regex': '^CHAPTER ONE$', 'pages': [1, 9]}]},
}

SYM = lambda o, p, d, b, a: {
    'obj': o,
    'page': p,
    'label': None,
    'image': f'figures/{o[:2]}.png',
    'before': b,
    'after': a,
    'same_drawing': d,
}
FULL = {
    'glyphs_in_text': [
        SYM('40 0', 26, 'aa', 'y', 'n'),
        SYM('41 0', 27, 'bb', 's', 't'),
        SYM('42 0', 27, 'bb', 'k', 'p'),
        SYM('43 0', 28, None, 'm', ''),
        SYM('44 0', 29, None, '', 'r'),
    ]
}


def test_symbols_are_grouped_by_drawing_and_counted_until_a_person_gives_the_text():
    gs = A.symbols(FULL, {'figures': [{'obj': '44 0', 'actual_text': 'ʻ'}]})
    assert [[p['obj'] for p in g['places']] for g in gs] == [
        ['41 0', '42 0'],
        ['40 0'],
        ['43 0'],
    ]  # 44 has its text in the file; no drawing data stands alone

    def rows(wo):
        return next((x for x in A.findings({}, wo, {}, pages, FULL) if x['name'] == A.SYMBOLS), None)

    r = rows({})
    assert r['detail'] == '5 symbols inside words on 4 pages, 4 different drawings: PDF 26, PDF 27, PDF 28, PDF 29'
    assert r['lines'][0] == ('Drawing 1, 2 places: PDF 27 "s▯t" · PDF 27 "k▯p"', [27])
    some = {
        'actual_text': [{'obj': '41 0', 'text': 'ə'}],
        'artifacts': {'elements': [{'obj': '40 0', 'label': 'glyph'}]},
    }  # the AI's decoration never settles one
    assert (
        rows(some)['detail'].startswith('4 symbols')
        and rows({'actual_text': [{'obj': f'4{i} 0', 'text': 'x'} for i in range(5)]}) is None
    )


def test_a_reused_answers_run_does_not_say_what_the_ai_did_not_see():
    """#227: the lists are cut by today's limits, and the answer was written to another list."""
    d = {'left_out': {'lists': {'total': 900, 'shown': 700}}}
    (f,) = A.findings(d, {}, {}, pages, run={'answer_saved': True})
    assert (
        f['intro'].startswith("by today's limits, not all of these would be shown to the AI. ")
        and 'may have been shown another selection then' in f['intro']
        and 'did not see' not in f['intro']
    )
    (f,) = A.findings(d, {}, {}, pages)
    assert f['intro'].startswith('the AI did not see all of these, so nothing was decided about the rest.')


def test_a_printed_table_says_whether_the_review_page_can_build_it_and_if_not_why():
    """#227 (332): the review page no longer lists the ones it can't build, so the report says how many there are and why."""
    st = [
        {'page': p, 'kind': 'table', 'rows': r, 'cols': 2, 'why': ['a table title'], 'caption': c}
        for p, r, c in ((5, 4, 'Table 1'), (5, 9, 'Table 1'), (6, 3, None), (8, 3, None))
    ]
    offer = lambda i, p, r, c: {'id': i, 'page': p, 'caption': c, 'cols': ['a', 'b'], 'rows': [[]] * r}
    offers = {
        'offers': [offer('t1', 5, 9, 'Table 1'), offer('t2', 6, 3, None)],
        'not_offered': [
            {'page': 5, 'why': 'the reading order runs through it.'},
            {'page': 8, 'why': 'a cell is empty.'},
        ],
    }
    can = A.buildable(st, offers)
    assert [can[id(x)] for x in st] == [
        ('', 'the reading order runs through it.'),
        ('t1', ''),
        ('t2', ''),
        ('', 'a cell is empty.'),
    ]  # two alike on a page: the rows tell them apart
    (f,) = A.findings({'scan_tables': st}, {}, {}, pages, offers=offers)
    assert f['detail'].endswith(' · 2 can still be built on the review page, 2 have to be tagged by hand')
    assert (
        "Can't be built on the review page: a cell is empty." in f['lines'][3][0]
        and f['lines'][2][0].endswith('. Can still be built on the review page')
        and 'to be tagged by hand after the review' in f['intro']
    )
    assert (
        A.buildable(st, {**offers, 'not_offered': []}) == {} == A.buildable(st, None)
    )  # an older run, or one that doesn't fit: nothing is said
    (f,) = A.findings({'scan_tables': st}, {}, {}, pages)
    assert 'built' not in f['detail'] + f['intro'] + f['lines'][0][0]


BOXES = [[40, 100, 300, 180], [40, 300, 300, 380], [40, 100, 300, 180]]


def alike(rows=4, page=5):
    return {'page': page, 'kind': 'table', 'rows': rows, 'cols': 2, 'why': [], 'caption': None}


def an_offer(name, box, rows=4):
    return {'id': name, 'page': 5, 'caption': None, 'cols': ['a', 'b'], 'rows': [[]] * rows, 'bbox': box}


def answers(entries, offers):
    known = A.buildable(entries, offers)
    return [known.get(id(entry)) for entry in entries]


EMPTY, UNCLEAR = {'page': 5, 'why': 'a cell is empty.'}, {'page': 9, 'why': 'its columns are unclear.'}


def test_two_tables_alike_on_one_page_keep_their_own_answer():
    """#227 (337): with the same caption, columns and rows, only the ids the audit keeps with the tables tell which one can be built."""
    entries = [alike(), alike(), alike(page=9)]
    raw = {'offers': [an_offer('t2', BOXES[1])], 'not_offered': [EMPTY, UNCLEAR]}
    kept = A.with_ids(entries, BOXES, raw)
    assert kept['tables'] == [
        {'page': 5, 'refused': 'x-5-1'},
        {'page': 5, 'offer': 't2'},
        {'page': 9, 'refused': 'x-9-1'},
    ]
    assert [row['id'] for row in kept['not_offered']] == ['x-5-1', 'x-9-1'] and 'id' not in EMPTY
    assert answers(entries, kept) == [('', 'a cell is empty.'), ('t2', ''), ('', 'its columns are unclear.')]
    assert answers(entries, raw) == [None, None, ('', 'its columns are unclear.')], (
        'an older run: which of the two was offered is not known'
    )


def test_refused_tables_of_one_page_keep_their_own_reason():
    entries = [alike(4), alike(7)]
    raw = {'offers': [], 'not_offered': [EMPTY, {'page': 5, 'why': 'its rows are uneven.'}]}
    kept = A.with_ids(entries, BOXES[:2], raw)
    assert answers(entries, kept) == [('', 'a cell is empty.'), ('', 'its rows are uneven.')]
    kept['not_offered'].reverse()
    assert answers(entries, kept) == [('', 'a cell is empty.'), ('', 'its rows are uneven.')], (
        'the id tells it, not the place in the list'
    )
    assert answers(entries, raw) == [None, None]
    assert answers(entries, {**raw, 'not_offered': [EMPTY, EMPTY]}) == [('', 'a cell is empty.')] * 2, (
        'the same reason for both'
    )


@pytest.mark.parametrize(
    'boxes, offered',
    [
        ([BOXES[0], BOXES[0]], [BOXES[0]]),
        (BOXES[:2], [[1, 2, 3, 4]]),
        (BOXES[:2], [BOXES[0], BOXES[0]]),
        (BOXES[:1], [BOXES[0]]),
    ],
)
def test_a_box_that_does_not_name_one_table_leaves_the_page_open(boxes, offered):
    entries = [alike(), alike()]
    raw = {
        'offers': [an_offer(f't{n}', box) for n, box in enumerate(offered)],
        'not_offered': [EMPTY] * (2 - len(offered)),
    }
    kept = A.with_ids(entries, boxes, raw)
    assert kept['tables'] == [{'page': 5}, {'page': 5}] and answers(entries, kept) == [None, None]


FIRST, SECOND = {'page': 5, 'refused': 'x-5-1'}, {'page': 5, 'offer': 't2'}


@pytest.mark.parametrize(
    'tables',
    [
        [FIRST, FIRST],
        [SECOND, SECOND],
        [FIRST, {'page': 5}],
        [FIRST, {**SECOND, 'offer': 'gone'}],
        [{**FIRST, **SECOND}, SECOND],
        [SECOND],
        [],
    ],
)
def test_ids_that_do_not_fit_are_never_replaced_by_a_guess(tables):
    entries = [alike(4), alike(9)]
    kept = A.with_ids(entries, BOXES[:2], {'offers': [an_offer('t2', BOXES[1], 9)], 'not_offered': [EMPTY]})
    assert answers(entries, kept) == [('', 'a cell is empty.'), ('t2', '')]
    assert answers(entries, {**kept, 'tables': tables}) == [None, None]


def lines_after(built, entries, offers):
    """The report's lines for the tables that are still missing after this one was built."""
    found = A.findings({'scan_tables': entries}, {}, {'tables_from_scans': {'built': [built]}}, pages, offers=offers)
    return [text for text, _pages in found[0]['lines']]


def test_a_built_table_that_cannot_be_told_from_another_takes_neither_line_away():
    entries = [alike(4), alike(9), alike(page=9)]
    built = {'id': 't2', 'page': 5, 'caption': None, 'cols': 2}
    kept = A.with_ids(entries, BOXES, {'offers': [an_offer('t2', BOXES[1], 9)], 'not_offered': [EMPTY, UNCLEAR]})

    known = lines_after(built, entries, kept)
    assert len(known) == 2 and 'about 4 rows' in known[0] and 'built already' not in known[0]
    unknown = lines_after(built, entries, None)
    assert len(unknown) == 3
    assert ["1 table of this page was built already, and it isn't known which" in text for text in unknown] == [
        True,
        True,
        False,
    ]
    assert len(lines_after({**built, 'page': 9}, entries, None)) == 2, 'the only table of its page'


def test_the_report_counts_nothing_when_a_page_is_not_known():
    entries = [alike(), alike(), alike(9, page=9)]
    offers = {'offers': [an_offer('t2', BOXES[1]), {**an_offer('t3', BOXES[2], 9), 'page': 9}], 'not_offered': [EMPTY]}
    (found,) = A.findings({'scan_tables': entries}, {}, {}, pages, offers=offers)
    assert 'can still be built' not in found['detail'] and 'to be tagged by hand' not in found['detail']
    assert ['review page' in text for text, _pages in found['lines']] == [False, False, True]
    assert 'The tables whose line says so can still be built' in found['intro']


def test_every_finding_keeps_its_pages_and_reason():
    alike = [
        {'obj': f'{n} 0', 'page': n - 10, 'cols': 2, 'first_rows': ['Singular | Plural', 'boat | boats']}
        for n in (23, 24, 25)
    ]  # #227: the same first row, one without headers
    d = {**DIGEST, 'tables': DIGEST['tables'] + alike[:1], 'tables_not_shown': alike[1:]}
    wo = {**WO, 'tables': [{'obj': '23 0', 'header_rows': 1}, {'obj': '25 0', 'header_rows': 1}]}
    f = {
        x['name']: x
        for x in A.findings(
            d,
            wo,
            {'table_rows_to_check': [{'obj': '20 0', 'page': 7, 'rows': [4]}]},
            pages,
            FULL,
            {'lines': [{'page': 9, 'text': 'Part One'}], 'many': {}},
        )
    }
    assert set(f) == set(A.NAMES)
    assert f[A.LISTS]['detail'] == '446 lists, 200 shown to the AI' and f[A.LISTS]['lines'] == [
        (
            '446 lists, 200 shown to the AI. The AI was not shown the other 246, on PDF 9, PDF 60, PDF 61, PDF 62',
            [9, 60, 61, 62],
        )
    ]
    assert (
        f[A.TABLES]['detail']
        == '1 likely printed table with no table tag (PDF 58) · 1 area tabular in part, unclear (PDF 70)'
    )
    assert (
        f[A.TABLES]['lines'][0][0]
        == 'PDF 58: likely a table, about 12 rows × 4 columns, "Table 3. Boats" (a table title, 3 columns of numbers); may carry on from PDF 57 (the same table number)'
    )
    assert [p for _, p in f[A.HEADS]['lines']] == [[1], [2]] and f[A.HEADS][
        'detail'
    ] == '1 likely and 1 unclear on PDF 1, PDF 2'  # retyped, mapped and hidden ones are settled
    assert f[A.NOTES]['detail'] == "141 Note tags with nothing inside (all of the book's Note tags)"
    assert [p for _, p in f[A.COLUMNS]['lines']] == [[8], [7]] and 'row 5 repeats the column names' in f[A.COLUMNS][
        'lines'
    ][1][0]  # the flattened one is out
    assert (
        '3 photographs (top left, top right, bottom) and 1 other printed area. They share one description'
        in f[A.PHOTOS]['lines'][0][0]
    )
    assert f[A.TEXT_PAGES]['lines'] == [('PDF 12', [12])]
    assert f[A.ALIKE]['lines'] == [
        (
            '3 tables with the first row "Singular | Plural": 2 with 1 header row (PDF 13, PDF 15); 1 without a decision (PDF 14)',
            [13, 14, 15],
        )
    ]
    assert A.ALIKE not in {
        x['name'] for x in A.findings(d, wo, {}, pages, run={'more_passes': {'failed': [{'objs': ['24 0']}]}})
    }  # listed with its failed request already
    for x in f.values():
        assert (
            x['name'] in topics.CHECK_ROWS
            and x['name'] in glance.FAIL_LABEL
            and not re.search(r'\b(we|None|unknown)\b', json.dumps(x))
        )


def test_a_text_rule_that_could_not_hide_the_heading_leaves_it_listed():
    (f,) = [
        x
        for x in A.findings(DIGEST, WO, {'text_rules_refused': [{'page': 5, 'text': 'CHAPTER  ONE'}]}, pages)
        if x['name'] == A.HEADS
    ]
    assert [5] in [p for _, p in f['lines']]
    assert A.still_heading(
        DIGEST['headings'][4], {'artifacts': {'text_rules': [{'regex': '^CHAPTER', 'pages': [1, 9]}]}}, {}
    )  # part of the line only


def test_nothing_marked_says_nothing():
    assert (
        A.findings({}, {}, {}, pages) == []
        and A.findings(
            {'headings': [{'obj': '1 0'}], 'tables': [{'obj': '2 0', 'page': 1}], 'figures': [{'obj': '3 0'}]},
            {},
            {},
            pages,
        )
        == []
    )


def test_the_cards_say_what_to_check():
    d = {**copy.deepcopy(DIGEST), 'source': {'pages': 20}, 'elements': [], 'styles': []}
    d['figures'][2]['later_caption'] = {'style': 'Caption', 'text': 'Figure 3.9. Boats', 'figures_between': 2}
    w = {
        'alt': [{'obj': '30 0', 'alt': 'Boats'}, {'obj': '32 0', 'alt': 'A boat'}],
        'tables': [{'obj': '21 0', 'no_headers': True}],
        'artifacts': {'elements': [{'obj': '31 0'}]},
    }
    notes = {it['id']: it['context'].get('notes') for it in core.build_items(w, d)}
    assert notes['alt:30 0'] == [A.photo_words(DIGEST['figures'][0]['photographs'])] and notes[
        'artifacts.elements:31 0'
    ] == [A.TEXT_PAGE]
    assert notes['alt:32 0'] == [
        'A caption follows 2 figures further on and may belong to any of them: "Figure 3.9. Boats"'
    ]
    assert len(notes['tables:21 0']) == 2 and 'PDF 7' in notes['tables:21 0'][1]


def test_a_reviewer_who_names_headers_drops_the_no_headers_mark():
    d = {**copy.deepcopy(DIGEST), 'source': {'pages': 20}, 'elements': [], 'styles': []}
    w = {'tables': [{'obj': '21 0', 'header_rows': 0, 'header_cols': 0, 'no_headers': True}]}
    items = core.build_items(w, d)

    def after(v):
        return core.apply_decisions(w, items, {'tables:21 0': {'status': 'changed', 'value': v}})['tables'][0]

    assert after({'header_rows': 0, 'header_cols': 0, 'title_rows': 1})[
        'no_headers'
    ] is True and 'no_headers' not in after({'header_rows': 1, 'header_cols': 0})


def test_the_report_lists_them_once_each(tmp_path):
    langpdf.build(
        str(tmp_path / 'book.pdf'), [{'tag': 'H1', 'text': 'Chapter One'}, {'text': 'They read the book today.'}]
    )
    (tmp_path / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'm',
                'choices': [
                    {
                        'message': {'content': json.dumps({'document': {'lang': 'en', 'title': 'Synthetic test'}})},
                        'finish_reason': 'stop',
                    }
                ],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3},
            }
        )
    )
    R = tmp_path / 'run'
    run_api(tmp_path, R, LANG_TAGS='off', KEEP='1')
    assert A.SECTION not in (R / 'review.md').read_text()
    dg = next(p for p in (R / '_audit/digest.json', R / 'reviews/_audit/digest.json') if p.exists())
    x = json.loads(dg.read_text())
    x['scan_tables'] = [{'page': 1, 'kind': 'table', 'rows': 3, 'cols': 2, 'why': ['a table title']}]
    x['empty_notes'] = {'count': 2, 'note_tags': 5, 'pages': [1]}
    dg.write_text(json.dumps(x))
    (out,) = [p for p in R.glob('*_remediated.pdf')]
    r = subprocess.run(
        [
            sys.executable,
            'report.py',
            str(R),
            str(dg.parent),
            f'--pdf={out}',
            f'--input={tmp_path / "book.pdf"}',
            '--lang-tags=off',
            '--keep',
        ],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    md = (R / 'review.md').read_text()
    rec = json.loads((R / 'record.json').read_text())
    assert (
        f'| {A.TABLES} | **CHECK** | 1 likely printed table with no table tag (PDF 1) |' in md
        and f'. {A.SECTION}' in md
    )
    assert (
        '- PDF 1: likely a table, about 3 rows × 2 columns (a table title)' in md
        and '2 Note tags with nothing inside (of 5)' in md
    )
    mine = {i['text'].split(':')[0]: i for i in rec['glance']['issues'] if i['where']['title'] == A.SECTION}
    assert set(mine) == {'Printed tables with no table tag', 'Note tags with nothing inside'} and all(
        i['pages'] == [1] and i.get('item') for i in mine.values()
    ), mine


TITLE_ROW = 'Title and language set'
OWN = {'source': {'pages': 3}, 'document': {'title': 'Boats of the Bay', 'lang': 'en'}, 'styles': [], 'elements': []}


def test_a_title_no_one_set_stays_for_a_person():
    def after(ai, decisions=None, additions=()):  # the order a review leaves, with what it says of the title
        wo = core.apply_decisions(ai, core.build_items(ai, OWN), decisions or {})
        assert core.add_entries(wo, additions, core.addable(ai, OWN), 'Kim') == []
        return A.title_kept(wo, ai, 'Boats of the Bay'), next(
            (g for g in core.gaps(wo, OWN, ai) if g['id'] == 'title_kept'), None
        )

    none, set_ = {'document': {'lang': 'en'}}, {'document': {'lang': 'en', 'title': 'Boats'}}
    said, gap = after(none)
    assert (
        'the AI set no title' in said
        and gap['add'] == {'kind': 'document', 'target': 'title'}
        and 'wrong' not in said + gap['what']
    )
    assert after(none, additions=[{'kind': 'document', 'target': 'title', 'value': 'Boats of the Bay'}]) == (
        None,
        None,
    )  # the same title, confirmed by a person
    assert after(set_) == (None, None) and after(
        set_, {'document.title': {'status': 'changed', 'value': 'Boats of the Bay'}}
    ) == (None, None)
    said, gap = after(set_, {'document.title': {'status': 'rejected'}})
    assert (
        "the AI's title was not used" in said
        and 'add' not in gap
        and gap['links'][0]['card'] == 'document.title'
        and gap['links'][0]['text'] in gap['what']
    )
    assert A.title_kept({}, None, ' ') is None  # no title at all: said by its own check


def test_the_title_row_and_its_label(tmp_path):
    langpdf.build(
        str(tmp_path / 'book.pdf'), [{'tag': 'H1', 'text': 'Chapter One'}, {'text': 'They read the book today.'}]
    )
    (tmp_path / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'm',
                'choices': [
                    {'message': {'content': json.dumps({'document': {'lang': 'en'}})}, 'finish_reason': 'stop'}
                ],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3},
            }
        )
    )
    R = tmp_path / 'run'
    run_api(tmp_path, R, LANG_TAGS='off', KEEP='1')
    said = '"Synthetic language test" (kept from the source PDF: the AI set no title, so a person confirms this one against the title page)'
    assert (
        f'| {TITLE_ROW} | **CHECK** | {said} · en |' in (R / 'review.md').read_text()
    )  # the list of open problems leaves the language out: it is set
    assert f'Document title to confirm: {said}' in [
        i['text'] for i in json.loads((R / 'record.json').read_text())['glance']['issues']
    ]

    def label(detail):
        g = glance.glance(
            {'document': {'pages': 3}},
            f'# b\n\n## Automated Checks\n\n| Check | Result | Detail |\n|---|---|---|\n| {TITLE_ROW} | **CHECK** | {detail} |\n',
        )
        return next(i['text'] for i in g['issues'] if detail in i['text'])

    assert label('title not set · en').startswith('Document title or language not set') and label(
        f'"A" ({A.KEPT}x) · language not set'
    ).startswith('Document title or language not set')


import test_band_whole_lines as BW, test_synthetic as S  # noqa: E402


@pytest.mark.parametrize(
    'shown, n, said',
    [
        (200, 169, 'the other 246, and 169 lists inside them, on PDF 9'),
        (445, 1, 'the other 1, and 1 list inside it, on PDF 9'),
    ],
)
def test_lists_inside_the_left_out_lists_are_told_apart(shown, n, said):
    d = {
        'left_out': {
            'lists': {'total': 446, 'shown': shown, 'pages_not_shown': [[9, 9]]},
            'headings': {'total': 500, 'shown': 400},
        }
    }
    (f,) = A.findings(d, {}, {}, pages, {'lists_inside_not_shown': n})
    lists, heads = [t for t, _ in f['lines']]
    assert lists == f'446 lists, {shown} shown to the AI. The AI was not shown {said}' and heads.endswith(
        'The AI was not shown the other 100'
    )
    assert f['detail'].startswith(f'446 lists, {shown} shown to the AI; ')


def test_a_saved_answer_that_flattens_a_list_not_shown_is_quoted_with_its_page(tmp_path):
    """150r L1: the digest that was sent leaves the list out (lists_not_shown): its page and words are known all the same."""
    objs = S.nested_lists_pdf(tmp_path / 'book.pdf')
    order = {
        'document': {'lang': 'en', 'title': 'Synthetic test'},
        'flatten': [{'obj': objs['inner'], 'why': 'a sentence'}],
    }
    (tmp_path / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'm',
                'choices': [{'message': {'content': json.dumps(order)}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3},
            }
        )
    )
    R = tmp_path / 'run'
    run_api(tmp_path, R, LANG_TAGS='off', KEEP='1')
    A_ = next(R.rglob('digest.json')).parent
    digestfit.save(str(A_), digestfit.split(json.loads((A_ / 'digest.json').read_text()), 2)[0])
    dg = json.loads((A_ / 'digest.json').read_text())
    assert objs['inner'] not in [x['obj'] for x in dg['lists']]
    r = subprocess.run(
        [
            sys.executable,
            'report.py',
            str(R),
            str(A_),
            f'--pdf={next(R.glob("*.pdf"))}',
            f'--input={tmp_path / "book.pdf"}',
            '--lang-tags=off',
            '--keep',
        ],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    assert (
        '2 lists inside other lists. The AI was shown the outer list, not these, on PDF 1'
        in (R / 'review.md').read_text()
    )
    (line,) = [x for x in (R / 'review.md').read_text().splitlines() if x.startswith('- Flattened ')]
    assert (
        line.startswith('- Flattened list on PDF 1') and 'First inner item.' in line and line.endswith('(a sentence)')
    )


def test_a_list_or_table_row_leaves_out_what_is_not_known(tmp_path):
    """319: a reason that the AI didn't give, or a table without words, is no "()" and no empty quotes."""
    table = lambda n, *rows: {
        'obj': f'{n} 0',
        'page': n,
        'rows': 2,
        'cols': 2,
        'header_cells': 0,
        'first_rows': list(rows),
    }
    order = {'flatten': [{'obj': '1 0'}, {'obj': '2 0', 'why': ''}, {'obj': '3 0', 'why': 'a sentence'}]}
    md, _ = BW.report(
        tmp_path,
        [],
        {},
        order=order,
        digest={
            'tables': [table(1, 'Ann | diver'), table(2), table(4, 'Name | Job'), table(5)],
            'lists': [{'obj': '3 0', 'page': 3, 'first_items': ['First.']}],
        },
    )
    assert [x for x in md.splitlines() if x.startswith('- Flattened ')] == [
        '- Flattened table on PDF 1: "Ann | diver"',
        '- Flattened table on PDF 2',
        '- Flattened list on PDF 3: "First." (a sentence)',
    ]
    assert [x for x in md.splitlines() if ' columns, ' in x] == [
        '- PDF 4: 2 rows × 2 columns, 0 header cells. "Name | Job"',
        '- PDF 5: 2 rows × 2 columns, 0 header cells.',
    ]


# ---- the column names a table prints again (Pearl), and a table that prints none (Virtual)
on2 = lambda *ts: [{'text': t, 'page': 2} for t in ts]
AGAIN = [['Name', 'Job'], ['Ann', 'diver'], ['Bo', 'cook'], on2('Name', 'Job'), on2('Cy', 'pilot')]


def test_the_lists_not_shown_are_named_with_their_own_pages():
    """282r M1: the note's stretch runs over every page between two of them. A list inside another one isn't counted; an older record, which didn't tell them apart, keeps the stretch."""
    dg = {'left_out': {'lists': {'total': 302, 'shown': 300, 'pages_not_shown': [[4, 60]]}}}
    at = [{'obj': '1 0', 'page': 4}, {'obj': '2 0', 'page': 9, 'inside': '1 0'}, {'obj': '3 0', 'page': 60}]
    said = lambda full: A.findings(dg, {}, {}, lambda ps: f'{len(ps)} pages', full)[0]['lines'][0]
    assert said({'lists_not_shown': at, 'lists_inside_not_shown': 1})[1] == [4, 60]
    assert len(said({'lists_not_shown': [{k: v for k, v in x.items() if k != 'inside'} for x in at]})[1]) == 57


def test_column_names_printed_again_on_the_next_page_stay_headers(tmp_path):
    pdf, log = S.apply_tables(tmp_path, [AGAIN], [{'header_rows': 1}], npages=2)
    _, top = S.top_tags(pdf)
    assert [S.tag(c) for c in S.table_cells(top[0])] == ['TH', 'TH', 'TD', 'TD', 'TD', 'TD', 'TH', 'TH', 'TD', 'TD']
    (t,) = log['tables']
    assert t['kept_header_rows'] == [3] and t['repeat_rows'] == [3] and 'table_rows_to_check' not in log


def test_the_same_words_in_the_middle_of_a_page_are_left_and_listed(tmp_path):
    pdf, log = S.apply_tables(
        tmp_path, [[['Name', 'Job'], ['Ann', 'diver'], ['Name', 'Job'], ['Cy', 'pilot']]], [{'header_rows': 1}]
    )
    _, top = S.top_tags(pdf)
    assert (
        [S.tag(c) for c in S.table_cells(top[0])][4:6] == ['TD', 'TD']
        and log['table_rows_to_check'][0]['rows'] == [2]
        and 'kept_header_rows' not in log['tables'][0]
    )


def test_a_table_with_no_column_names_is_all_data(tmp_path):
    rows = [['Ann', 'diver'], ['Bo', 'cook']]
    pdf, log = S.apply_tables(tmp_path, [rows], [{'header_rows': 0, 'header_cols': 0, 'no_headers': True}])
    _, top = S.top_tags(pdf)
    assert {S.tag(c) for c in S.table_cells(top[0])} == {'TD'} and log['tables'][0]['no_headers'] is True


# ---- the text-layer rows (Builder B's text_test.scope)
def intake_rows(intake):
    import ast

    src = open(os.path.join(HERE, 'report.py'), encoding='utf-8').read()
    fns = [
        n
        for n in ast.parse(src).body
        if isinstance(n, ast.FunctionDef) and n.name in ('ocr_approval_rows', 'intake_rows')
    ]
    ns = {
        'intake': intake,
        'ok': lambda b: 'OK' if b else '**CHECK**',
        'pgs': pages,
        'G0': glance,
        'record': {'intake': intake},
    }
    for fn in fns:
        exec(ast.get_source_segment(src, fn), ns)
    return {r[0].split(' (')[0]: r[1:] for r in ns['intake_rows']()}


def book(scope, verdict='usable', n=10, scored=0):
    return {
        'original': {'pages': 300},
        'text_test': {'verdict': 'not enough pages scored', 'scored': scored, 'pages': [], 'scope': scope},
        'ocr_layer_test': {'verdict': verdict, 'scored': n, 'median_cer': 0.01, 'pages': []},
    }


LAYER, OCR = 'Text layer agrees with OCR of the page', 'Existing OCR layer agrees with a fresh OCR reading'


def test_a_scanned_book_is_spoken_for_by_the_test_of_its_scanned_pages():
    r = intake_rows(book({'front': [1], 'body': 'scanned', 'body_scored': 10}))
    assert r[LAYER] == (
        'OK',
        "not tested on its own: the PDF's text is on scanned pages (next row). The digital page in front (PDF 1) was not tested",
    )
    assert (
        r[OCR][0] == 'OK'
        and 'closely matches a second machine reading' in r[OCR][1]
        and 'No person has read it' in r[OCR][1]
        and 'usable' not in r[OCR][1]
    )
    assert 'digital' not in intake_rows(book({'front': [], 'body': 'scanned', 'body_scored': 10}))[LAYER][1]


@pytest.mark.parametrize('n', [0, 1, 4])
def test_too_few_scanned_pages_compared_is_still_a_check(n):
    s, d = intake_rows(book({'front': [], 'body': 'scanned', 'body_scored': n}, n=n))[LAYER]
    assert s == '**CHECK**' and d.startswith(f'only {n} scanned sample page')


@pytest.mark.parametrize('v', ['doubtful', 'unusable', 'not enough pages scored'])
def test_a_layer_with_its_own_check_gets_no_second_one(v):
    r = intake_rows(book({'front': [1], 'body': 'scanned', 'body_scored': 6}, v))
    assert r[LAYER][0] == 'OK' and r[OCR][0] == '**CHECK**'


def test_digital_books_and_older_records_keep_their_words():
    for b in (book({'front': [], 'body': 'digital'}), book(None)):
        assert intake_rows(b)[LAYER][0] == '**CHECK**'
    assert 'usable' in intake_rows(book(None))[OCR][1]
