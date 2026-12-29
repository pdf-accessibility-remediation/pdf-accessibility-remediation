"""test_compare_tags.py: tools/compare_tags.py on tiny made-up PDFs (no book content): what it must call different, and what it must not.

python -m pytest tests/test_compare_tags.py -q
"""

import json, os, sys

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name, String

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.join(PIPE, 'tools'))
import compare_tags as CT  # noqa: E402

RUNS = {
    1: ['1.', '2.', 'The first note.', 'The second note.'],
    2: ['Rice grows near the coast.', 'It is sold at the market.'],
    3: ['See page 2', 'Tides', 'High'],
}


def build(path, tree, runs=RUNS, marks=(), form=()):
    """tree: nested (type, {attributes}, kid, …); a kid is a run "page:number", ('link', page, target page or address, description),
    ('image', page) or another tag. runs: {page: [texts]}, drawn in that order whatever the tree says. form: pages whose runs are drawn in a
    form XObject, on top of a page run with the same number. marks: [(title, page, its own marks)] for the outline."""
    pdf = pikepdf.new()
    pages, forms = {}, {}
    font = Dictionary(
        F1=Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding)
    )

    def draw(texts):
        return ''.join(
            f'/P <</MCID {i}>> BDC BT /F1 11 Tf 72 {700 - 20 * i} Td ({t}) Tj ET EMC\n' for i, t in enumerate(texts)
        )

    for n, texts in runs.items():
        p = pdf.add_blank_page(page_size=(612, 792)).obj
        pages[n] = p
        body = draw(texts)
        res = Dictionary(Font=font)
        if n in form:
            fx = pdf.make_stream(body.encode())
            fx.Type, fx.Subtype, fx.BBox = Name.XObject, Name.Form, [0, 0, 612, 792]
            fx.Resources = Dictionary(Font=font)
            forms[n] = fx
            res.XObject = Dictionary(Fm0=fx)
            body = '/P <</MCID 0>> BDC BT /F1 11 Tf 72 100 Td (Drawn on the page.) Tj ET EMC\nq /Fm0 Do Q'
        k = len(texts)
        body += (
            f'\n/Figure <</MCID {k}>> BDC 300 300 40 40 re f EMC\n/Figure <</MCID {k + 1}>> BDC 400 300 40 40 re f EMC'
        )
        p.Resources = res
        p.Contents = pdf.make_stream(body.encode())

    def kid(k, par):
        if isinstance(k, str):
            n, i = map(int, k.split(':'))
            return Dictionary(Type=Name.MCR, Pg=pages[n], MCID=i, **({'Stm': forms[n]} if n in forms else {}))
        if k[0] == 'page run':
            return Dictionary(Type=Name.MCR, Pg=pages[k[1]], MCID=k[2])
        if k[0] == 'image':
            return Dictionary(Type=Name.MCR, Pg=pages[k[1]], MCID=len(runs[k[1]]) + k[2])
        if k[0] == 'link':
            to = (
                {'A': Dictionary(S=Name.URI, URI=String(k[2]))}
                if isinstance(k[2], str)
                else {'Dest': Array([pages[k[2]], Name.Fit])}
            )
            a = pdf.make_indirect(
                Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=[72, 690, 200, 712], Contents=String(k[3]), **to)
            )
            pages[k[1]].Annots = Array([*(pages[k[1]].get('/Annots') or []), a])
            return Dictionary(Type=Name.OBJR, Obj=a, Pg=pages[k[1]])
        e = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name('/' + k[0]), P=par, **k[1]))
        e.K = Array([kid(x, e) for x in k[2:]])
        return e

    st = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, RoleMap=Dictionary(BodyText=Name.P)))
    st.K = Array([kid(tree, st)])
    pdf.Root.StructTreeRoot = st
    if marks:

        def outline(o, items):
            its = [
                pdf.make_indirect(Dictionary(Title=String(t), Parent=o, Dest=Array([pages[n], Name.Fit])))
                for t, n, _ in items
            ]
            for a, b in zip(its, its[1:]):
                a.Next = b
            for i, (_, _, own) in zip(its, items):
                if own:
                    outline(i, own)
            o.First, o.Last = its[0], its[-1]

        o = pdf.make_indirect(Dictionary(Type=Name.Outlines))
        outline(o, marks)
        pdf.Root.Outlines = o
    pdf.save(path, deterministic_id=True)
    return str(path)


def diff(tmp_path, a, b, ka=None, kb=None):
    """What compare() says of two trees, as "what @ page"."""
    x, y = (CT.Book(build(tmp_path / f'{n}.pdf', t, **(k or {}))) for n, t, k in (('a', a, ka), ('b', b, kb)))
    return [f'{w} @ {p}' for w, p, _ in CT.compare(x, y)[0]]


def doc(*k):
    return ('Document', {}, *k)


def p(*k, **a):
    return ('P', a, *k)


def note(*k, **a):
    return ('Note', a, *k)


NOTES = (note('1:0', p('1:2')), note('1:1', p('1:3')))
BODY = (p('2:0'), p('2:1'))


def test_the_same_tags_are_the_same(tmp_path):
    t = doc(
        *NOTES,
        *BODY,
        ('Figure', {'Alt': String('A net')}, ('image', 2, 0)),
        p(('Link', {}, '3:0', ('link', 3, 2, 'Page 2'))),
    )
    assert diff(tmp_path, t, t) == []


def test_a_text_in_the_note_beside_it_differs_though_the_order_is_the_same(tmp_path):
    """C0.1: the same types, the same counts, the same text in the same order; the second note's text stands in the first."""
    order = {1: ['1.', 'The first note.', '2.', 'The second note.']}
    a = doc(note('1:0', p('1:1')), note('1:2', p('1:3')))
    b = doc(note('1:0', p('1:1'), '1:2'), note(p('1:3')))
    assert diff(tmp_path, a, b, {'runs': order}, {'runs': order}) == ['held by another tag @ 1']
    # two paragraphs that trade a sentence, and a paragraph that leaves its section
    s = lambda *x: ('Sect', {}, *x)
    assert diff(tmp_path, doc(p('1:0', '1:1'), p('1:2')), doc(p('1:0'), p('1:1', '1:2'))) == ['held by another tag @ 1']
    assert diff(tmp_path, doc(s(p('1:0'), p('1:1')), s(p('1:2'))), doc(s(p('1:0')), s(p('1:1'), p('1:2')))) == [
        'held by another tag @ 1'
    ]
    assert diff(tmp_path, doc(s(p('1:0'), p('1:1')), p('1:2')), doc(s(p('1:0')), p('1:1'), p('1:2'))) == [
        'held by another tag @ 1'
    ]


def test_two_notes_swapped_with_equal_counts(tmp_path):
    assert diff(tmp_path, doc(*NOTES), doc(*NOTES[::-1])) == ['moved @ 1', 'moved @ 1']


def test_a_text_moved_to_another_page_differs_though_each_page_reads_the_same(tmp_path):
    """C0.2: PDF 1's first text is read after PDF 2. Each page's own list is the same before and after."""
    a = doc(p('1:0'), p('2:0'), p('2:1'))
    b = doc(p('2:0'), p('2:1'), p('1:0'))
    s = lambda *x: ('Sect', {}, *x)

    def only_moved(x, y):
        d = diff(tmp_path, x, y)
        return bool(d) and all(
            w.startswith('moved') for w in d
        )  # which of two that changed places moved is a matter of view

    assert only_moved(a, b) and only_moved(
        doc(s(p('1:0')), s(p('2:0')), s(p('3:1'))), doc(s(p('2:0')), s(p('1:0')), s(p('3:1')))
    )


def test_a_picture_that_moves_or_loses_its_alt_text(tmp_path):
    f = lambda i, t: ('Figure', {'Alt': String(t)}, ('image', 2, i))
    a = doc(p('2:0'), f(0, 'A net'), p('2:1'), f(1, 'A boat'))
    assert diff(tmp_path, a, doc(f(0, 'A net'), p('2:0'), p('2:1'), f(1, 'A boat'))) == ['moved @ 2']
    assert diff(tmp_path, a, doc(p('2:0'), ('Figure', {}, ('image', 2, 0)), p('2:1'), f(1, 'A boat'))) == [
        'Figure Alt @ 2'
    ]
    assert diff(tmp_path, a, doc(p('2:0'), f(0, 'A boat'), p('2:1'), f(1, 'A net'))) == [
        'Figure Alt @ 2',
        'Figure Alt @ 2',
    ]


@pytest.mark.parametrize(
    'kind,key,was,now',
    [
        ('P', 'Lang', 'haw', None),
        ('Span', 'ActualText', 'coast', 'cost'),
        ('Span', 'E', 'United Nations', None),
        ('Note', 'ID', 'n1', 'n2'),
    ],
)
def test_a_tags_own_values(tmp_path, kind, key, was, now):
    """C0.3."""
    t = lambda v: doc((kind, {key: String(v)} if v else {}, '2:0'), p('2:1'))
    assert diff(tmp_path, t(was), t(now)) == [f'{kind} {key} @ 2'] and diff(tmp_path, t(was), t(was)) == []


def test_heading_levels_and_the_role_map(tmp_path):
    assert diff(tmp_path, doc(('H2', {}, '2:0'), p('2:1')), doc(('H3', {}, '2:0'), p('2:1'))) == ['-H2 @ 2', '+H3 @ 2']
    assert diff(tmp_path, doc(('BodyText', {}, '2:0')), doc(p('2:0'))) == ['-BodyText (P) @ 2', '+P @ 2']


def test_table_cells(tmp_path):
    def t(**a):
        return doc(
            (
                'Table',
                {},
                (
                    'TR',
                    {},
                    ('TH', {'A': Dictionary(O=Name.Table, **a), 'ID': String('h1')}, '3:1'),
                    ('TD', {'A': Array([Dictionary(O=Name.Table, Headers=Array([String('h1')]))])}, '3:2'),
                ),
            )
        )

    assert diff(tmp_path, t(Scope=Name.Row), t(Scope=Name.Column)) == ['TH Scope @ 3']
    assert diff(tmp_path, t(Scope=Name.Row), t()) == ['TH Scope @ 3'] and diff(
        tmp_path, t(Scope=Name.Row), t(Scope=Name.Row, ColSpan=2)
    ) == ['TH ColSpan @ 3']
    a = t()
    b = doc(
        ('Table', {}, ('TR', {}, ('TH', {'A': Dictionary(O=Name.Table), 'ID': String('h1')}, '3:1'), ('TD', {}, '3:2')))
    )
    assert diff(tmp_path, a, b) == ['TD Headers @ 3']


def test_links(tmp_path):
    def t(to=2, said='Page 2'):
        return doc(p(('Link', {}, '3:0', ('link', 3, to, said))), p('3:1'))

    assert diff(tmp_path, t(), t(said='Page 3')) == ['Link Contents @ 3'] and diff(tmp_path, t(), t(to=1)) == [
        'Link target @ 3'
    ]
    assert diff(tmp_path, t('https://example.org/a'), t('https://example.org/b')) == ['Link target @ 3']
    a = doc(p('3:0', ('Link', {}, ('link', 3, 2, 'Page 2'))))
    assert diff(tmp_path, a, doc(p(('Link', {}, '3:0', ('link', 3, 2, 'Page 2'))))) == ['held by another tag @ 3']


def test_bookmarks(tmp_path):
    t = doc(*BODY)
    m = [('Rice', 1, []), ('Markets', 2, [('Prices', 2, [])])]
    assert diff(tmp_path, t, t, {'marks': m}, {'marks': m}) == []
    for other in (
        [('Rice', 1, []), ('Market', 2, [('Prices', 2, [])])],
        [('Rice', 1, []), ('Markets', 3, [('Prices', 2, [])])],
        [('Rice', 1, []), ('Markets', 2, []), ('Prices', 2, [])],
    ):
        assert diff(tmp_path, t, t, {'marks': m}, {'marks': other}) == [
            'bookmark removed @ None',
            'bookmark added @ None',
        ]


def test_tags_lost_or_gained_and_text_no_tag_holds(tmp_path):
    assert diff(tmp_path, doc(p(('BibEntry', {}, '2:0')), p('2:1')), doc(*BODY)) == ['-BibEntry @ 2']
    assert diff(tmp_path, doc(*BODY), doc(p(('BibEntry', {}, '2:0')), p('2:1'))) == ['+BibEntry @ 2']
    assert diff(tmp_path, doc(*BODY), doc(BODY[0])) == ['-P @ 2', 'text gone @ 2']
    assert diff(tmp_path, doc(*BODY), doc(*BODY, ('Div', {}))) == ['+Div @ None']  # an empty tag


def test_text_drawn_in_a_form_is_read_by_stream_and_number(tmp_path):
    """The form's run 0 and the page's run 0 are two texts (#165)."""
    f = {'form': (2,)}
    pg = p(('page run', 2, 0))
    a = doc(pg, *BODY)
    assert diff(tmp_path, a, a, f, f) == []
    assert diff(tmp_path, a, doc(BODY[0], pg, BODY[1]), f, f) == ['moved @ 2']
    x = CT.Book(build(tmp_path / 'x.pdf', a, form=(2,)))
    assert [t[3] for t in x.tags[1:]] == ['Drawn on the page.', *RUNS[2]]


def content(path, page, was, now):
    """One change in a page's own content; the tags stay."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pg = pdf.pages[page - 1]
        s = pg.Contents.read_bytes().decode()
        assert s.count(was) == 1
        pg.Contents = pdf.make_stream(s.replace(was, now).encode())
        pdf.save(path)
    return path


def said(a, b):
    return [f'{w} @ {pg}' for w, pg, _ in CT.compare(CT.Book(a), CT.Book(b))[0]]


def test_spoken_text_in_the_page_content(tmp_path):
    """As apply.py writes a corrected OCR word: a Span with an /ActualText inside the tagged run, and no change in any tag."""
    run = '(Rice grows near the coast.) Tj'

    def f(name, text=None, was=run):
        return content(
            build(tmp_path / f'{name}.pdf', doc(*BODY)),
            2,
            run,
            run
            if text is None
            else run.replace(was, f'{{}}{was}').format(f'/Span <</ActualText ({text})>> BDC ') + ' EMC',
        )

    plain, one, same, other, blank = (
        f('plain'),
        f('one', 'Mice grow'),
        f('same', 'Mice grow'),
        f('other', 'Lice grow'),
        f('blank', ' '),
    )
    assert said(one, same) == [] and all(
        said(a, b) == ['text gone @ 2', 'text added @ 2']
        for a, b in ((plain, one), (one, plain), (one, other), (plain, blank))
    )
    assert [t[3] for t in CT.Book(one).tags[1:]] == ['⟨read as "Mice grow": Rice grows near the coast.⟩', RUNS[2][1]]
    # the same spoken text over the first word only, and over the whole line
    word = content(
        build(tmp_path / 'word.pdf', doc(*BODY)),
        2,
        run,
        '/Span <</ActualText (Mice grow)>> BDC (Rice) Tj EMC ( grows near the coast.) Tj',
    )
    assert said(one, word) == ['text gone @ 2', 'text added @ 2']


def test_the_language_in_the_page_content(tmp_path):
    """On the run's own mark, and on a mark inside it."""
    a = build(tmp_path / 'a.pdf', doc(*BODY))
    was = '/P <</MCID 0>> BDC'
    b = content(build(tmp_path / 'b.pdf', doc(*BODY)), 2, was, '/P <</MCID 0 /Lang (haw)>> BDC')
    c = content(
        build(tmp_path / 'c.pdf', doc(*BODY)),
        2,
        '(Rice grows near the coast.) Tj',
        '/Span <</Lang (haw)>> BDC (Rice grows near the coast.) Tj EMC',
    )
    assert said(b, b) == said(b, c) == [] and said(a, b) == said(b, a) == said(a, c) == [
        'language in the page content @ 2'
    ]


def test_the_smaller_values(tmp_path):
    """A tag's title, a table's summary, a figure's placement and box."""

    def t(title='One', summary='Tides', place=Name.Block, box=(0, 0, 10, 10)):
        return doc(
            ('Sect', {'T': String(title)}, p('2:0')),
            ('Table', {'A': Dictionary(O=Name.Table, Summary=String(summary))}, ('TR', {}, ('TD', {}, '3:1'))),
            (
                'Figure',
                {'Alt': String('A net'), 'A': Dictionary(O=Name.Layout, Placement=place, BBox=Array(box))},
                ('image', 2, 0),
            ),
        )

    assert diff(tmp_path, t(), t()) == [] == diff(tmp_path, t(), t(box=(0, 0, 10.04, 10)))
    for other, what in (
        (t(title='Two'), 'Sect T @ 2'),
        (t(summary='Winds'), 'Table Summary @ 3'),
        (t(place=Name.Inline), 'Figure Placement @ 2'),
        (t(box=(0, 0, 99, 99)), 'Figure BBox @ 2'),
    ):
        assert diff(tmp_path, t(), other) == [what]


def test_the_documents_language_and_title_and_a_link_that_no_tag_names(tmp_path):
    def f(name, lang='en-US', title='Tides', link=None):
        path = build(tmp_path / f'{name}.pdf', doc(*BODY))
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            pdf.Root.Lang = String(lang)
            pdf.docinfo['/Title'] = String(title)
            if link:
                pdf.pages[0].obj.Annots = Array(
                    [
                        pdf.make_indirect(
                            Dictionary(
                                Type=Name.Annot,
                                Subtype=Name.Link,
                                Rect=[72, 690, 200, 712],
                                Contents=String(link),
                                Dest=Array([pdf.pages[1].obj, Name.Fit]),
                            )
                        )
                    ]
                )
            pdf.save(path)
        return path

    a = f('a', link='Page 2')
    assert (
        said(a, f('b', link='Page 2')) == []
        and said(a, f('c', lang='haw', link='Page 2')) == ['document language @ None']
        and said(a, f('d', title='Winds', link='Page 2')) == ['document title @ None']
    )
    assert said(a, f('e')) == ['link without a tag gone @ 1'] and said(a, f('g', link='link object')) == [
        'link without a tag gone @ 1',
        'link without a tag added @ 1',
    ]


# ------------------------------------------------------------------ the command: folders, expectations, records
def run_dir(base, book, tree, rec=None, **k):
    d = base / book
    d.mkdir(parents=True)
    build(d / f'{book}_remediated.pdf', tree, **k)
    if rec is not None:
        (d / 'record.json').write_text(json.dumps(rec))


def tool(capsys, *a):
    code = CT.main([str(x) for x in a])
    return code, capsys.readouterr().out


def test_expected_changes_pass_and_stale_excuses_fail(tmp_path, capsys):
    """C0.4."""
    old, new, exp = tmp_path / 'old', tmp_path / 'new', tmp_path / 'expect.tsv'
    run_dir(old, 'reef', doc(*BODY))
    run_dir(new, 'reef', doc(p(('BibEntry', {}, '2:0')), p('2:1')))
    run_dir(old, 'tide', doc(*NOTES))
    run_dir(new, 'tide', doc(*NOTES))

    def said(*lines):
        exp.write_text('# the change\n' + ''.join('\t'.join(map(str, x)) + '\n' for x in lines))
        return tool(capsys, '--old', old, '--new', new, '--expect', exp)

    code, out = tool(capsys, '--old', old, '--new', new)
    assert code == 1 and 'reef: 1 not expected' in out and 'tide: the same' in out
    code, out = said(('reef', '+BibEntry', 1, 'long entries'))
    assert code == 0 and 'long entries' in out and 'nothing unexpected' in out
    assert said(('reef', '+BibEntry @ 2', 1, 'long entries'))[0] == 0
    for wrong in (
        [('reef', '+BibEntry', 2, 'x')],
        [('reef', '+BibEntry @ 3', 1, 'x')],
        [('reef', '+BibEntry', 1, 'x'), ('reef', '-Note', 1, 'old')],
        [('reef', '+BibEntry', 1, 'x'), ('tide', 'moved', 1, 'old')],
        [('reef', '+BibEntry', 1, 'x'), ('gone', 'moved', 1, 'old')],
    ):
        code, out = said(*wrong)
        assert code == 1 and 'NOT MET' in out, wrong
    with pytest.raises(SystemExit, match='line 2'):
        said(('reef', '+BibEntry', 'some', 'x'))
    with pytest.raises(SystemExit, match='line 2'):
        said(('reef', '+BibEntry', 1))


def test_one_expectation_never_covers_a_loss_and_a_gain(tmp_path, capsys):
    """Each line names one whole kind of difference: "text" is none, and "Link" doesn't stand for a link's description and its target."""
    old, new, exp = tmp_path / 'old', tmp_path / 'new', tmp_path / 'expect.tsv'
    run_dir(old, 'reef', doc(p('2:0'), p('2:1')))
    run_dir(new, 'reef', doc(p('2:0'), p('1:0')))

    def code(*lines):
        exp.write_text(''.join('\t'.join(map(str, ('reef', *x, 'why'))) + '\n' for x in lines))
        return tool(capsys, '--old', old, '--new', new, '--expect', exp)[0]

    assert (
        code(('text', 2)) == code(('text gone', 1)) == code(('text gone', 2)) == 1
        and code(('text gone', 1), ('text added', 1)) == code(('text gone @ 2', 1), ('text added @ 1', 1)) == 0
    )
    assert (
        CT.judge(
            [('Link Contents', 3, 'x'), ('Link target', 3, 'y')],
            [{'what': 'Link', 'page': None, 'n': 2, 'why': 'w', 'line': 1}],
        )[1][0][1]
        == 0
    )


def test_the_first_folder_wins_and_a_missing_book_fails(tmp_path, capsys):
    a, b, c = (tmp_path / n for n in 'abc')
    run_dir(a, 'reef', doc(*BODY))
    run_dir(b, 'reef', doc(*BODY[::-1]))
    run_dir(b, 'tide', doc(*NOTES))
    run_dir(c, 'reef', doc(*BODY))
    code, out = tool(capsys, '--old', a, b, '--new', c)
    assert code == 1 and 'reef: the same' in out and 'tide: MISSING in --new' in out
    assert (
        tool(capsys, '--old', a, b, '--new', c, '--books', 'reef')[0] == 0
        and tool(capsys, '--old', b, '--new', c, '--books', 'reef')[0] == 1
    )
    assert tool(capsys, '--old', a / 'reef', '--new', c / 'reef')[0] == 0
    x, y = a / 'reef' / 'reef_remediated.pdf', build(tmp_path / 'other.pdf', doc(*BODY[::-1]))
    assert tool(capsys, '--old', x, '--new', y)[0] == 1


def test_records(tmp_path, capsys):
    def rec(types, art=10, failed=0):
        return {
            'verify': {
                'tree': {'types': types, 'mcids_in_tree': 4},
                'artifact_chars': art,
                'untagged_chars': 0,
                'index': {'dangling': 0},
            },
            'verapdf': {'after': {'rules': [{'id': '7.1-3', 'failed': failed}]}},
        }

    old, new = tmp_path / 'old', tmp_path / 'new'
    for b, x, y in (
        ('reef', rec({'P': 2, 'Note': 2}), rec({'P': 2, 'Note': 1})),
        ('tide', rec({'P': 2}), rec({'P': 2}, art=12, failed=3)),
        ('wave', rec({'P': 2}), rec({'P': 2})),
    ):
        run_dir(old, b, doc(*BODY), x)
        run_dir(new, b, doc(*BODY), y)
    code, out = tool(capsys, '--old', old, '--new', new, '--counts')
    assert (
        code == 1
        and 'Note: 2 → 1' in out
        and 'artifact characters · "10 → 12"' in out
        and 'veraPDF 7.1-3' in out
        and 'wave: the same' in out
    )
    code, out = tool(capsys, '--old', old, '--new', new)
    assert code == 1 and 'reef: the same' in out and 'veraPDF 7.1-3 · "0 → 3"' in out
