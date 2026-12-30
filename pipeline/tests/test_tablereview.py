"""#227: a printed table on a scan, read into cells, offered to a person and built only as approved (lib/tablereview.py). Synthetic pages, invented words."""

import collections, copy, io, json, os
import pikepdf, pytest
import pypdfium2 as pdfium
import scanpages as sp
from lib import plumb_fix, plpages, scantables, tablereview as tr


def offer_of(path, n=0, **side):
    """(the file written, the offers) of a synthetic page, as audit.py asks for them."""
    rec = sp.intake(path, **side)
    pl = plpages.Pages(path)
    out = os.path.dirname(path)
    entries = scantables.book(
        [
            (i, None, scantables.find(scantables.page_words(p.chars, p.vis), p.width, p.height), p.height)
            for i, p in enumerate(pl.pages, 1)
        ]
    )
    got = tr.offers(path, {'source': {'sha256': rec['result']['sha256']}, 'scan_tables': entries}, rec, out, pl)
    assert json.load(open(os.path.join(out, tr.FILE))) == json.loads(json.dumps(got))
    return got


texts = lambda o: [[c['text'] for c in row] for row in o['rows']]


def state(pdf):
    """[(page, stream, MCID, tag path)] in reading order, and what is wrong with the tag tree and its index."""
    st = pdf.Root.StructTreeRoot
    idx = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
    out, bad, own = [], [], {}
    kids = lambda e: [] if '/K' not in e else list(e.K) if isinstance(e.K, pikepdf.Array) else [e.K]

    def walk(e, pg, path):
        pg = e.Pg if '/Pg' in e else pg
        for k in kids(e):
            if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                if k.P.objgen != e.objgen:
                    bad.append('a child names another parent')
                walk(k, pg, path + [k])
            else:
                s = k.Stm.objgen[0] if isinstance(k, pikepdf.Dictionary) and '/Stm' in k else 0
                m = k if isinstance(k, int) else int(k.MCID)
                key = (idx[pg.objgen], s, m)
                if key in own:
                    bad.append(f'{key} is owned twice')
                own[key] = e
                out.append((*key, path))

    walk(st.K[0], None, [st.K[0]])
    nums = st.ParentTree.Nums
    slot = {int(nums[i]): nums[i + 1] for i in range(0, len(nums), 2)}
    for (p, s, m), e in own.items():
        o = pdf.get_object((s, 0)) if s else pdf.pages[p - 1].obj
        if slot[int(o.StructParents)][m].objgen != e.objgen:
            bad.append(f'the index names another owner for {(p, s, m)}')
    return out, bad


def build(path, o, rows, cols):
    """Builds the approved table in a copy. -> (the saved copy's path, what build() said). Text, pixels and the rest of the tree are checked here."""
    with pikepdf.open(path) as pdf:
        before, bad = state(pdf)
        assert not bad
        said = tr.build(pdf, o['page'], o, rows, cols)
        out = path[:-4] + '_built.pdf'
        pdf.save(out, deterministic_id=True)
    with pikepdf.open(out) as pdf:
        after, bad = state(pdf)
    assert not bad and collections.Counter(x[:3] for x in before) == collections.Counter(
        x[:3] for x in after
    )  # every run, once, owned by what names it
    inside = {(o['page'], *m) for row in o['rows'] for c in row for m in c['runs']}
    assert [x[:3] for x in before if x[:3] not in inside] == [
        x[:3] for x in after if x[:3] not in inside
    ]  # the order of everything else
    a, b = pdfium.PdfDocument(path), pdfium.PdfDocument(out)
    for x, y in zip(a, b):
        assert (
            x.render(scale=2).to_pil().tobytes() == y.render(scale=2).to_pil().tobytes()
            and x.get_textpage().get_text_range() == y.get_textpage().get_text_range()
        )
    return out, said


def table_of(path):
    """[[(tag, words, Scope, ColSpan, headers' words)]] of the built table, read back from its tags."""
    with pikepdf.open(path) as pdf, __import__('pdfplumber').open(path) as pl:
        W = {i: {m: w[4] for w in scantables.page_words(p.chars) for m in w[5]} for i, p in enumerate(pl.pages, 1)}
        st = pdf.Root.StructTreeRoot
        idx = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
        t = next(e for e in st.K[0].K if str(e.S) == '/Table')
        n = st.IDTree.Names if '/IDTree' in st else []
        ids = {bytes(n[i]): n[i + 1] for i in range(0, len(n), 2)}
        assert list(ids) == sorted(ids)

        def said(c):
            out = []
            for k in c.K:
                if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                    out.append(str(k.ActualText))
                    continue
                out.append(
                    W[idx[c.Pg.objgen]][
                        (k.Stm.objgen[0] if not isinstance(k, int) else 0, k if isinstance(k, int) else int(k.MCID))
                    ]
                )
            return ' '.join(out)

        def one(c):
            a = c.get('/A') or {}
            return (
                str(c.S)[1:],
                said(c),
                str(a['/Scope'])[1:] if '/Scope' in a else None,
                int(a.get('/ColSpan', 1)),
                [said(ids[bytes(h)]) for h in a['/Headers']] if '/Headers' in a else [],
            )

        return [[one(c) for c in r.K] for r in t.K]


# ---- what is offered
def test_a_plain_table_is_offered_whole(tmp_path):
    got = offer_of(sp.plain(str(tmp_path / 'a.pdf')))
    (o,) = got['offers']
    assert texts(o) == [list(sp.HEAD), *map(list, sp.ROWS)] and (o['header_rows'], o['header_cols'], o['caption']) == (
        1,
        1,
        'Table 3. Houses and wells',
    )
    assert (
        got['not_offered'] == []
        and o['left_out'] == []
        and o['id'] == 't-1-1'
        and os.path.exists(tmp_path / o['crop'])
        and tr.check(o, 1, 1) == ''
    )
    with pikepdf.open(tmp_path / 'a.pdf') as p:
        x0, _, x1, _ = map(float, p.pages[0].mediabox)
    assert (o['crop_box'][0], o['crop_box'][2]) == (
        x0,
        x1,
    )  # the picture shows the page's full width, so a column the OCR missed can be seen
    assert (
        (got['source_sha256'], o['source']) == ('a' * 64, got['intake_sha256'])
        and len(o['lines']) == len(o['rows'])
        and len(o['cols']) == 4
    )


def test_every_row_of_a_long_table_is_kept(tmp_path):
    (o,) = offer_of(sp.long(str(tmp_path / 'a.pdf')))['offers']
    assert len(o['rows']) == 35 and o['rows'][-1][0]['text'] == 'Well33' and any('title' in t for t in o['uncertain'])


def test_a_table_without_a_closing_line_is_listed_for_a_person(tmp_path):
    got = offer_of(
        sp.pdf(
            str(tmp_path / 'b.pdf'),
            [([sp.words(30, *zip(sp.XS, sp.HEAD))] + sp.grid(48, sp.ROWS), sp.frame(30, 4)[:2])],
        )
    )
    assert got['offers'] == [] and [x['why'] for x in got['not_offered']] == ['no printed line closes it']


def test_lines_of_one_row_are_joined_and_flagged(tmp_path):
    (o,) = offer_of(sp.wrapped(str(tmp_path / 'a.pdf')))['offers']
    assert (
        texts(o)[3] == ['Makawao and upper valley', '55', '6', '1.1']
        and 'joined' in o['rows'][3][0]['uncertain']
        and 'uncertain' not in o['rows'][1][0]
    )


def test_headings_over_several_columns_follow_the_printed_lines(tmp_path):
    (o,) = offer_of(sp.levels(str(tmp_path / 'a.pdf')))['offers']
    assert [(c['text'], c['col'], c['colspan']) for c in o['rows'][0]] == [
        ('', 0, 1),
        ('1990s', 1, 2),
        ('2000s', 3, 2),
    ] and o['header_rows'] == 2
    assert 'one of the header rows' in tr.check(o, 0, 1)
    got = offer_of(sp.levels(str(tmp_path / 'b.pdf'), reach=False))
    assert got['offers'] == [] and 'heading' in got['not_offered'][0]['why']


@pytest.mark.parametrize(
    'case, why',
    [
        ('spanning', 'across two columns'),
        ('missing_column', 'heading|share a column|no values|beside'),
        ('cut_off', 'more rows may follow|across two'),
        ('repeated', 'column names stand again'),
    ],
)
def test_what_speaks_against_the_reading_goes_to_the_manual_list(tmp_path, case, why):
    import re

    got = offer_of(getattr(sp, case)(str(tmp_path / 'a.pdf')))
    assert got['offers'] == [] and len(got['not_offered']) == 1 and re.search(why, got['not_offered'][0]['why']), got[
        'not_offered'
    ]


@pytest.mark.parametrize(
    'side, why',
    [
        ({'checked': False}, 'was not checked'),
        ({'pages': {'1': {'direction': 90}}}, 'printed sideways'),
        ({'unclear': [1]}, 'not clear'),
        ({'upright': [1]}, 'in pieces'),
        ({'not_looked_at': [1]}, 'not checked'),
        ({'pages': {'1': {'direction': 90, 'little_text': True}}}, 'printed sideways'),
        ({'little_text_not_looked_at': [1]}, 'not checked'),
    ],
)
def test_a_page_whose_print_may_not_run_upright_is_never_offered(tmp_path, side, why):
    got = offer_of(sp.plain(str(tmp_path / 'a.pdf')), **side)
    assert got['offers'] == [] and why in got['not_offered'][0]['why'] and not list(tmp_path.glob('figures/*'))


def test_a_table_over_two_pages_is_not_offered(tmp_path):
    got = offer_of(sp.two_pages(str(tmp_path / 'a.pdf')))
    assert got['offers'] == [] and [x['page'] for x in got['not_offered']] == [1, 2]


# ---- numbers written differently from the others in their column
def odd(*columns):
    """The marked values of columns 2, 3 … (the first column holds names), with the first words that tell each mark apart."""
    got, mixed = tr.odd_numbers({k: list(enumerate(c, 1)) for k, c in enumerate(columns, 1)})
    return {columns[k - 1][j - 1]: s for (j, k), s in got.items()}, mixed


@pytest.mark.parametrize(
    'column, marked, why',
    [
        ('3.5 4.1 35 2.2 7.0 6.4', '35', 'have a decimal point'),
        ('3.5 4.1 4-3 2.2 7.0 6.4', '4-3', 'mark inside this number (-)'),
        ('3.5 4.1 2:5 2.2 7.0 6.4', '2:5', 'mark inside this number (:)'),
        ('3.5 4.1 2,5 2.2 7.0 6.4', '2,5', 'comma stands at an unusual place'),
        ('12 41 3-5 22 70 64 8 19 55', '3-5', 'mark inside'),
        ('3.5 4.1 3.55 2.2 7.0 6.4', '3.55', 'different number of decimals'),
        ('1,255 2,876 25518 2,479 13,764', '25518', 'comma between the thousands'),
        ('1,255 2,876 2578 2,479 3,764', '2578', 'comma between the thousands'),
        ('1,255 2,876 1.444 2,479 3,764', '1.444', 'have no decimal point'),
        ('1,255 2,876 25,18 2,479 3,764', '25,18', 'comma stands at an unusual place'),
        ('12 41 L55 22 70', 'L55', 'letter stands among the digits'),
        ('12 41 1O5 22 70', '1O5', 'letter stands among the digits'),
        ('12% 41% 459 22% 70% 64%', '459', 'percent sign'),
        ('3,5 4,1 35 2,2 7,0 6,4', '35', 'comma before their decimals'),
        ('-3.5 (4.1) -35 2.2 7.0 6.4', '-35', 'have a decimal point'),
        ('3:45 10:15 1105 12:30 7:05', '', ''),
    ],
)
def test_a_number_written_differently_is_marked(column, marked, why):
    got, _ = odd(column.split())
    assert list(got) == ([marked] if marked else []) and all(why in s for s in got.values()), got


@pytest.mark.parametrize(
    'column',
    [
        '3.5 4.1 0 2.2 7.0 6.4',
        '-3.5 (4.1) –2.2 7.0 +6.4 *3.1',
        '$3.50 4.10 2.25 7.00',
        '1901 1905–06 1910 1915 1920 1931',
        '3:45 10:15 11:05 12:30',
        '3/4/05 12/4/05 3/5/05 1/1/06',
        '1990–91 1991–92 1992–93 1993–94',
        '5 – … 7 n.a. 12 9',
        '1200 3400 14,500 22,100 8600 31,000',
        '0.9 1.7 0.03 2.4 3.1 1.1',
        '1.2–1.9 2.0–2.4 2.5–3.1 3.2–4.0',
        '12a 14 15b 19 22',
        '1.234 2.345 3.456 9.876',
        '3 4 . . 6 8',
        '20/18 14 16 19 12 11',
    ],
)
def test_numbers_that_may_be_written_so_are_not_marked(column):
    assert odd(column.split()) == ({}, [])


def test_a_gap_or_a_point_among_long_numbers():
    assert (
        'gap inside' in odd(['118', '172', '3 27', '205', '164'])[0]['3 27']
        and odd(['25 518', '13 204', '9 377', '41 006'])[0] == {}
        and odd(['- 21,110', '13,204', '9,377', '41,006'])[0] == {}
    )


def test_a_second_number_in_brackets_is_not_a_mark_inside():
    assert odd(['1,260 (45%)', '1,120(40%)', '0(0%)', '420(15%)', '2,800 (100%)']) == ({}, []) and odd(
        ['6.2 (1.4)', '5.8(0.9)', '7.1 (2.0)', '6.6(1.1)', '5.9']
    ) == ({}, [])
    assert list(odd(['6.2 (1.4)', '58(0.9)', '7.1 (2.0)', '6.6(1.1)', '5.9'])[0]) == ['58(0.9)'] and list(
        odd(['12', '41', '3 (5)', '22', '70'])[0]
    ) == ['3 (5)']  # the first number is still compared; a lone bracket still stands out


def test_too_few_numbers_show_no_usual_way():
    assert (
        odd(['3.5', '41', '2.2']) == ({}, [])
        and odd(['3.5', '', '', '41']) == ({}, [])
        and list(odd(['3.5', '4-1', '2.2'])[0]) == ['4-1']
    )  # a mark inside needs less to stand out


def test_a_row_in_another_unit_is_not_marked():
    a, b, c = (
        ['41.2', '30.5', '9.9', '18.4', '350'],
        ['22.1', '40.0', '51.3', '8.8', '412'],
        ['7.1', '9.4', '61', '3.3', '95'],
    )
    assert list(odd(a, b)[0]) == [] and list(odd(a, b, c)[0]) == [
        '61'
    ]  # 350 and 412 count people; 61 stands beside 9.9 and 51.3


def test_counts_among_percentages_in_one_column_are_not_marked():
    assert odd(['4,462', '78.9', '9.8', '3,358', '90.6', '58.0', '24.9'])[0] == {} and list(
        odd(['44,62', '78.9', '9.8', '3,358', '90.6', '58.0', '24.9'])[0]
    ) == ['44,62', '3,358']


def test_a_column_without_one_usual_way_is_named_whole():
    assert (
        odd(['3.5', '41', '2.2', '70', '64', '13', '8.1']) == ({}, [1]) and odd(['35', '41', '22', '70', '64'])[1] == []
    )


def test_a_wrong_digit_in_the_usual_form_is_not_found_and_the_page_says_so(tmp_path):
    """The limit of the marks: 37 for 31. Where a number is marked, the offer itself says that the others may be wrong too."""
    rows = [list(r) for r in sp.ROWS]
    rows[2][2] = '37'
    path = sp.plain(str(tmp_path / 'a.pdf'), rows=rows)
    (o,) = offer_of(path)['offers']
    assert not [c for r in o['rows'] for c in r if c.get('uncertain')]
    rows[3][3] = '35'
    (o,) = offer_of(sp.plain(str(tmp_path / 'b.pdf'), rows=rows))['offers']
    (c,) = [c for r in o['rows'] for c in r if c.get('uncertain')]
    assert (
        c['text'] == '35'
        and 'decimal point' in c['uncertain']
        and any('1 number is written differently' in u and 'can be wrong too' in u for u in o['uncertain'])
    )  # the value stays as it was read


def test_a_first_row_of_values_read_as_column_names_is_not_offered(tmp_path):
    """No printed lines and a first row misread so badly that it looks like a second line of names: 'Houses 3,764' is no column name."""
    rows = [
        ('Lahaina', '3,764', 'll', 'Ly'),
        *[(n, f'2,{i}76', str(10 + i), f'{i}.2') for i, n in enumerate(('Kula', 'Paia', 'Hana', 'Puna', 'Hilo'), 1)],
    ]
    page = [
        (
            sp.prose(30, 5)
            + [sp.words(110, (40, 'Table 3. Houses and wells')), sp.words(134, *zip(sp.XS, sp.HEAD))]
            + sp.grid(146, rows)
            + sp.prose(290, 4),
            [],
        )
    ]
    got = offer_of(sp.pdf(str(tmp_path / 'a.pdf'), page))
    assert got['offers'] == [] and 'first row of values' in got['not_offered'][0]['why']


# ---- the approval is for one version
def test_the_hash_changes_with_anything_a_person_saw(tmp_path):
    (o,) = offer_of(sp.plain(str(tmp_path / 'a.pdf')))['offers']
    was = tr.sha(o)
    assert tr.sha(json.loads(json.dumps(o))) == was

    def edit(f):
        x = copy.deepcopy(o)
        f(x)
        return tr.sha(x)

    for f in (
        lambda x: x['rows'][1][1].update(text='121'),
        lambda x: x['rows'][1][1].update(col=2),
        lambda x: x['rows'].pop(),
        lambda x: x.update(header_rows=2),
        lambda x: x.update(page=2),
        lambda x: x.update(crop_sha256='0'),
        lambda x: x['uncertain'].append('new'),
        lambda x: x['rows'][2][0]['runs'].reverse() or x['rows'][2][0]['runs'].append([0, 9]),
        lambda x: x['bbox'].__setitem__(0, 1),
        lambda x: x.update(source='b'),
    ):
        assert edit(f) != was


@pytest.mark.parametrize(
    'rows, cols, why',
    [
        (0, 0, 'at least one'),
        (6, 1, 'from 0 to 5'),
        (1, 4, 'from 0 to 3'),
        (True, 1, 'whole numbers'),
        ('1', 1, 'whole numbers'),
        (-1, 1, 'from 0'),
    ],
)
def test_a_choice_of_headers_that_cannot_be_used_is_refused(tmp_path, rows, cols, why):
    (o,) = offer_of(sp.plain(str(tmp_path / 'a.pdf')))['offers']
    assert why in tr.check(o, rows, cols)
    x = copy.deepcopy(o)
    x['left_out'] = ['Hana']
    assert 'in no cell' in tr.check(x, 1, 1)
    x = copy.deepcopy(o)
    x['rows'][2][1]['runs'] = x['rows'][1][1]['runs']
    assert 'two cells' in tr.check(x, 1, 1)
    x = copy.deepcopy(o)
    x['rows'][2].pop()
    assert 'once each' in tr.check(x, 1, 1)


# ---- building
@pytest.mark.parametrize('case', ['plain', 'in_form'])
def test_an_approved_table_is_built_and_nothing_else_changes(tmp_path, case):
    path = getattr(sp, case)(str(tmp_path / 'a.pdf'))
    (o,) = offer_of(path)['offers']
    out, said = build(path, o, 1, 1)
    t = table_of(out)
    assert [[c[1] for c in r] for r in t] == texts(o) and (
        said['rows'],
        said['cols'],
        said['cells_to_TH'],
        said['cells_with_headers'],
    ) == (7, 4, 10, 0)
    assert (
        [c[:3] for c in t[0]] == [('TH', h, 'Both' if not i else 'Column') for i, h in enumerate(sp.HEAD)]
        and t[1][0][:3] == ('TH', 'Hana', 'Row')
        and t[1][1][:3] == ('TD', '120', None)
    )
    with pikepdf.open(out) as pdf:
        assert [str(e.S)[1:] for e in pdf.Root.StructTreeRoot.K[0].K] == ['P'] * 6 + ['Table'] + [
            'P'
        ] * 4  # in the place of its paragraphs, after its title


def test_values_under_two_levels_of_headings_name_both(tmp_path):
    path = sp.levels(str(tmp_path / 'a.pdf'))
    (o,) = offer_of(path)['offers']
    out, said = build(path, o, 2, 1)
    t = table_of(out)
    assert (
        t[0][1] == ('TH', '1990s', 'Column', 2, [])
        and t[2][1][4] == ['1990s', 'Men', 'Hana']
        and t[2][4][4] == ['2000s', 'Women', 'Hana']
        and said['cells_with_headers'] == 24
    )


def test_a_corrected_spelling_moves_with_its_word(tmp_path):
    path = sp.corrected(str(tmp_path / 'a.pdf'))
    (o,) = offer_of(path)['offers']
    out, _ = build(path, o, 1, 1)
    t = table_of(out)
    assert t[2][0][1] == 'Kulax' and t[5][1][1] == '310x'


def test_an_approval_with_other_headers_builds_those(tmp_path):
    path = sp.plain(str(tmp_path / 'a.pdf'))
    (o,) = offer_of(path)['offers']
    out, said = build(path, o, 1, 0)
    assert {c[0] for r in table_of(out)[1:] for c in r} == {'TD'} and said['cells_to_TH'] == 4


def refused(path, o, change=None, rows=1, cols=1):
    """The sentence build() refuses with; the PDF must be byte for byte what it was."""
    with pikepdf.open(path) as pdf:
        if change:
            change(pdf)

        def save():
            b = io.BytesIO()
            pdf.save(b, static_id=True)
            return b.getvalue()

        was = save()
        with pytest.raises(tr.Refused) as e:
            tr.build(pdf, o['page'], o, rows, cols)
        assert save() == was
        return str(e.value)


@pytest.mark.parametrize(
    'case, why', [('in_list', 'middle of one paragraph or list'), ('beside_prose', 'change the reading order')]
)
def test_a_table_that_would_move_other_text_is_not_offered_and_refused_whole(tmp_path, monkeypatch, case, why):
    path = getattr(sp, case)(str(tmp_path / 'a.pdf'))
    got = offer_of(path)
    assert (
        got['offers'] == [] and 'out of the text around them' in got['not_offered'][0]['why']
    )  # nobody is asked about a table that can't be built
    with monkeypatch.context() as m:
        m.setattr(tr, 'buildable', lambda pdf, o: True)
        (o,) = offer_of(path)['offers']
    assert why in refused(path, o)  # and the executor still looks for itself


def test_half_of_a_table_over_facing_pages_is_not_offered(tmp_path):
    got = offer_of(sp.facing(str(tmp_path / 'a.pdf')))
    assert got['offers'] == [] and {n['page'] for n in got['not_offered'] if 'facing pages' in n['why']} == {
        1,
        2,
    }  # two lines more on one side, and the scan a little higher
    got = offer_of(sp.facing(str(tmp_path / 'b.pdf'), step=15))
    assert not any(
        'facing pages' in n['why'] for n in got['not_offered']
    )  # rows that don't stand beside the other page's


@pytest.mark.parametrize(
    'case, head, row',
    [
        ('title on the line', [['Town', 'Houses', 'Wells', 'Share']], None),
        ('name over two lines', [['Town', 'Houses', 'Wells', 'Share']], ['Puna and Makena', '55', '6', '1.1']),
        ('name set in', [['Town', 'Houses', 'Wells', 'Share']], ['Puna Old Quarter', '55', '6', '1.1']),
        ('heading on two lines', [['', 'old 1990s', '2000s'], ['Town', 'Men', 'Women', 'Men', 'Women']], None),
    ],
)
def test_names_and_headings_broken_over_lines_are_read_as_one(tmp_path, case, head, row):
    (o,) = offer_of(sp.odd(str(tmp_path / 'a.pdf'), case))['offers']
    n = len(head)
    t = texts(o)
    assert (
        t[:n] == head
        and o['header_rows'] == n
        and len(t) == n + len(sp.ROWS) + bool(row)
        and (row is None or t[n + 2] == row)
    )


@pytest.mark.parametrize(
    'case, why',
    [
        ('value between two', 'stands between two columns'),
        ('two values in one', 'may belong to two columns'),
        ('rows after a gap', 'more rows may follow'),
        ('lines between words', 'may be a diagram'),
        ('heading left above', 'stands above its first line'),
        ('title beside', 'words beside the table'),
        ('title without a line', 'title could not be told'),
        ('names again', 'a second line of column names'),
    ],
)
def test_what_stands_close_to_a_table_keeps_it_on_the_manual_list(tmp_path, case, why):
    got = offer_of(sp.odd(str(tmp_path / 'a.pdf'), case))
    assert not got['offers'] and why in got['not_offered'][0]['why'], got['not_offered']


def test_looking_whether_a_table_can_be_built_changes_nothing(tmp_path):
    path = sp.plain(str(tmp_path / 'a.pdf'))
    (o,) = offer_of(path)['offers']
    with pikepdf.open(path) as pdf:

        def save():
            b = io.BytesIO()
            pdf.save(b, static_id=True)
            return b.getvalue()

        was, n = save(), len(pdf.objects)
        assert (
            tr.buildable(pdf, o) and not tr.buildable(pdf, {**o, 'page': 2}) and save() == was and len(pdf.objects) == n
        )


def test_a_page_that_changed_since_is_refused_whole(tmp_path):
    path = sp.plain(str(tmp_path / 'a.pdf'))
    (o,) = offer_of(path)['offers']
    st = lambda p: p.Root.StructTreeRoot

    def hide(p):
        st(p).ParentTree.Nums[1][o['rows'][2][1]['runs'][0][1]] = None  # an earlier step hid one word

    def other(p):
        e = st(p).ParentTree.Nums[1][o['rows'][2][1]['runs'][0][1]]
        e.S = pikepdf.Name.TD
        e.P = p.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.TR, P=e.P))  # it's in a table by now

    def spoken(p):
        st(p).ParentTree.Nums[1][o['rows'][2][1]['runs'][0][1]].ActualText = pikepdf.String('Kula, ninety-eight')

    assert (
        'no longer in the tag tree' in refused(path, o, hide)
        and 'already belong' in refused(path, o, other)
        and 'spoken text' in refused(path, o, spoken)
    )
    assert 'another page' in refused(path, {**o, 'page': 2}) and 'at least one' in refused(path, o, rows=0, cols=0)


def test_words_in_another_language_keep_it(tmp_path):
    path = sp.plain(str(tmp_path / 'a.pdf'))
    (o,) = offer_of(path)['offers']
    m = o['rows'][3][0]['runs'][0][1]
    haw = str(tmp_path / 'h.pdf')
    with pikepdf.open(path) as p:
        p.Root.StructTreeRoot.ParentTree.Nums[1][m].Lang = pikepdf.String('haw')
        p.save(haw)
    out, _ = build(haw, o, 1, 1)
    with pikepdf.open(out) as p:
        t = next(e for e in p.Root.StructTreeRoot.K[0].K if str(e.S) == '/Table')
        assert {str(c.Lang) for c in t.K[3].K} == {'haw'} and not any(
            '/Lang' in c for r in (t.K[2], t.K[4]) for c in r.K
        )
