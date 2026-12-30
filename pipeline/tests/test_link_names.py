"""#227: a link that only says "link object" gets a name: the printed words beside it go into the link, else its description or the alt text of its picture
is its name (a web link's address, where its description doesn't hold it), and a link whose target can't be read stays as it is and is listed. Made-up books (tests/hyphenpdf.py) with link areas added."""

import pdfplumber
import pikepdf
import pytest

import hyphenpdf, scanpages
from lib import headlist, linknames
from test_heading_spoken import lang_rows
from test_hyphens import apply_verify, run, spans
from test_tablereview import offer_of

N = pikepdf.Name
OBJ = 'link object'


def page(n):
    return lambda pdf: {'A': pikepdf.Dictionary(S=N.GoTo, D=pikepdf.Array([pdf.pages[n - 1].obj, N.Fit]))}


def web(uri):
    return lambda pdf: {'A': pikepdf.Dictionary(S=N.URI, URI=pikepdf.String(uri))}


def dest(name):
    return lambda pdf: {'Dest': pikepdf.String(name)}


def act(**k):
    return lambda pdf: {
        'A': pikepdf.Dictionary(**{a: N('/' + v) if a == 'S' or a == 'N' else pikepdf.String(v) for a, v in k.items()})
    }


def kids(e):
    return [] if '/K' not in e else list(e.K) if isinstance(e.K, pikepdf.Array) else [e.K]


def is_el(k):
    return isinstance(k, pikepdf.Dictionary) and '/S' in k


def shape(e):
    """A tag in words: ['P', 0, ['Link', 1, 'area']]; the text of a run is its MCID."""
    return [str(e.S)[1:]] + [
        shape(k) if is_el(k) else int(k) if isinstance(k, int) else int(k.MCID) if '/MCID' in k else 'area'
        for k in kids(e)
    ]


def find(e, kind):
    return [x for k in kids(e) if is_el(k) for x in ([k] if str(k.S)[1:] == kind else []) + find(k, kind)]


def add_links(path, links, pages=3, note=None):
    """links: dicts: over (the MCIDs its area covers; share: the part of their width; tall: points added above and below; up: above), to (its target, or several with
    one area each), into (the tag's path from the Document, by position), at (its place there; None: last), alt, kids (a figure's alt text), says (the area's own
    description), words (the runs under the area go into the link's tag, after the area; a list: these runs)."""
    with pdfplumber.open(path) as pl:
        cs = pl.pages[0].chars
        H = float(pl.pages[0].height)

        def rect(ms, share=1.0, tall=0, up=0):
            w = [c for c in cs if c.get('mcid') in ms and c['text'].strip()]
            x0, x1 = min(c['x0'] for c in w), max(c['x1'] for c in w)
            return [
                x0 - 1,
                H - max(c['bottom'] for c in w) - 1 - tall,
                x0 + (x1 - x0) * share + 1,
                H - min(c['top'] for c in w) + 1 + tall + up,
            ]

        for l in links:
            l['rects'] = [
                rect(ms, l.get('share', 1.0), l.get('tall', 0), l.get('up', 0))
                for ms in (l['over'] if isinstance(l['over'][0], (list, tuple)) else [l['over']])
            ]
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        while len(pdf.pages) < pages:
            pdf.add_blank_page(page_size=(612, 792))
        st = pdf.Root.StructTreeRoot
        nums = st.ParentTree.Nums
        key = max(int(nums[i]) for i in range(0, len(nums), 2)) + 1
        annots = []
        pg = pdf.pages[0].obj
        for l in links:
            e = st.K if is_el(st.K) else st.K[0]
            for i in l.get('into', (0,)):
                e = [k for k in kids(e) if is_el(k)][i]
            ln = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N.Link, P=e, Pg=pg))
            ks = []
            if l.get('alt', OBJ) is not None:
                ln.Alt = pikepdf.String(l.get('alt', OBJ))
            if 'picture' in l:
                ks.append(
                    pdf.make_indirect(
                        pikepdf.Dictionary(
                            Type=N.StructElem,
                            S=N.Figure,
                            P=ln,
                            Pg=pg,
                            Alt=pikepdf.String(l['picture']),
                            K=pikepdf.Array([]),
                        )
                    )
                )
            to = l.get('to') or page(2)
            to = to if isinstance(to, list) else [to] * len(l['rects'])
            for r, t in zip(l['rects'], to):
                a = pdf.make_indirect(
                    pikepdf.Dictionary(
                        Type=N.Annot, Subtype=N.Link, Rect=r, Border=[0, 0, 0], StructParent=key, **t(pdf)
                    )
                )
                annots.append(a)
                if l.get('says'):
                    a.Contents = pikepdf.String(l['says'])
                nums.append(key)
                nums.append(ln)
                key += 1
                ks.append(pikepdf.Dictionary(Type=N.OBJR, Obj=a, Pg=pg))
            if l.get('words'):
                held = l['words'] if isinstance(l['words'], list) else l['over']
                e.K = pikepdf.Array([k for k in kids(e) if k not in held])
                ks += held
                runs = next(nums[i + 1] for i in range(0, len(nums), 2) if int(nums[i]) == int(pg.StructParents))
                for m in held:
                    runs[m] = ln
            ln.K = pikepdf.Array(ks)
            own = kids(e)
            own.insert(len(own) if l.get('at') is None else l['at'], ln)
            e.K = pikepdf.Array(own)
        st.ParentTreeNextKey = key
        pg.Annots = pikepdf.Array(annots)
        pdf.save(path)
    return path


def book(tmp_path, pieces, links, parents=None, wo=None, **kw):
    """(the Document's tags in words, the links' alt texts, the log, the result's path)"""
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), pieces, parents=parents, **kw)
    add_links(src, links)
    with pikepdf.open(src) as pdf:
        at = lambda i: '{} {}'.format(
            *kids(pdf.Root.StructTreeRoot.K if is_el(pdf.Root.StructTreeRoot.K) else pdf.Root.StructTreeRoot.K[0])[
                i
            ].objgen
        )
        wo = wo(at) if callable(wo) else wo
    out, log, ver = apply_verify(tmp_path, src, wo)
    assert ver['index']['dangling'] == 0 and ver['tree']['stale_OBJRs'] == 0 and not log['rejected'], log['rejected']
    return *read(out), log, out


def read(path):
    with pikepdf.open(path) as pdf:
        doc = (
            pdf.Root.StructTreeRoot.K[0]
            if isinstance(pdf.Root.StructTreeRoot.K, pikepdf.Array)
            else pdf.Root.StructTreeRoot.K
        )
        return [shape(k) for k in kids(doc)], [str(e.Alt) if '/Alt' in e else None for e in find(doc, 'Link')]


def named(log):
    return [(x['page'], x['name'], x['from']) for x in log.get('links_named') or []]


LINE = [{'text': 'Chapter One 21'}, 'NL', {'text': 'Plain words after it', 'parent': 'Q'}]
Q = {'Q': {'S': 'P'}}


# ------------------------------------------------------------------ the words beside a link go into it
@pytest.mark.parametrize('form', [False, True])
@pytest.mark.parametrize('at', [None, 0])
def test_the_words_beside_a_link_go_into_it(tmp_path, at, form):
    """Before or after the link, on the page or inside a form."""
    got, alts, log, out = book(tmp_path, LINE, [{'over': [0], 'at': at}], Q, form=form)
    assert (
        got == [['P', ['Link', 0, 'area']], ['P', 1]]
        and alts == [None]
        and named(log) == [(1, 'Chapter One 21', 'words')]
    )
    assert 'links_unnamed' not in log and 'link_placeholders' not in log
    with pikepdf.open(out) as pdf:  # the tag index names the link for its words
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        slots = {int(nums[i]): nums[i + 1] for i in range(0, len(nums), 2)}
        assert str(slots[1 if form else 0][0].S) == '/Link' and str(slots[1 if form else 0][1].S) == '/P'


def test_two_runs_with_a_space_between_them_go_in_together(tmp_path):
    got, _, log, _ = book(
        tmp_path,
        [{'text': 'Chapter One'}, {'text': ' '}, {'text': '21'}, 'NL', {'text': 'Plain words', 'parent': 'Q'}],
        [{'over': [0, 2]}],
        Q,
    )
    assert got[0] == ['P', ['Link', 0, 1, 2, 'area']] and named(log) == [(1, 'Chapter One 21', 'words')]


def test_words_beside_other_words_of_the_paragraph(tmp_path):
    """Only the run under the link's area goes in; the order of the text stays."""
    got, _, log, _ = book(
        tmp_path, [{'text': 'See '}, {'text': 'page 2'}, {'text': ' for more'}], [{'over': [1], 'at': 2}]
    )
    assert got == [['P', 0, ['Link', 1, 'area'], 2]] and named(log) == [(1, 'page 2', 'words')]


def test_a_span_that_holds_only_the_words_goes_in_whole(tmp_path):
    got, _, log, _ = book(
        tmp_path,
        [
            {'text': 'Kokoro 21', 'child': {'S': 'Span', 'Lang': 'ja-Latn'}},
            'NL',
            {'text': 'Plain words', 'parent': 'Q'},
        ],
        [{'over': [0]}],
        Q,
    )
    assert got[0] == ['P', ['Link', ['Span', 0], 'area']] and named(log) == [(1, 'Kokoro 21', 'words')]


def test_one_link_with_an_area_on_each_of_two_lines(tmp_path):
    got, _, log, _ = book(
        tmp_path, [{'text': 'A long title that'}, 'NL', {'text': 'goes on 21'}], [{'over': [[0], [1]]}]
    )
    assert got == [['P', ['Link', 0, 1, 'area', 'area']]] and named(log) == [
        (1, 'A long title that goes on 21', 'words')
    ]


def test_a_note_number_is_a_reference_to_its_note(tmp_path):
    pieces = [{'text': 'Said long ago.'}, {'text': '17'}, 'NL', {'text': '17. The note', 'parent': 'Q'}]
    got, _, log, _ = book(tmp_path, pieces, [{'over': [1], 'to': page(3)}], Q, wo={'sections': {'notes_pages': [3, 3]}})
    assert got[0] == ['P', 0, ['Reference', ['Link', 1, 'area']]] and named(log) == [(1, '17', 'words')]


# ------------------------------------------------------------------ nothing the later steps do is lost
def test_a_foreign_word_beside_the_link_keeps_its_language(tmp_path):
    """In a run of its own, and as a part of a longer one."""
    for i, (text, a, b) in enumerate((('Kokoro', 0, 5), ('The Kokoro 21', 4, 9))):
        d = tmp_path / str(i)
        d.mkdir()
        got, alts, log, out = book(
            d,
            [{'text': text}, 'NL', {'text': 'Plain words', 'parent': 'Q'}],
            [{'over': [0]}],
            Q,
            wo={'language_parts': lang_rows([[1, 0, a, b, 0]], 'Kokoro')},
        )
        assert (
            len(log['language_parts']['spans']) == 1
            and not log['language_parts']['refused']
            and alts == [None]
            and named(log) == [(1, text, 'words')]
        )
        with pikepdf.open(out) as pdf:
            (ln,) = find(pdf.Root.StructTreeRoot.K[0], 'Link')
            (sp,) = find(ln, 'Span')
            assert str(sp.Lang) == 'ja-Latn'


def test_a_word_joined_across_a_line_end_inside_the_link_is_still_joined(tmp_path):
    """The two halves are runs of their own, which the link now holds: joined as they were in the paragraph."""
    pieces = [
        {'text': 'The gov-'},
        'NL',
        {'text': 'ernment of the island'},
        'NL',
        {'text': 'The government and the government', 'parent': 'Q'},
    ]
    (tmp_path / 'a').mkdir()
    src = hyphenpdf.build(str(tmp_path / 'a' / 'b.pdf'), pieces, parents=Q)
    _, plain, _ = apply_verify(tmp_path / 'a', src)
    _, _, log, out = book(tmp_path, pieces, [{'over': [[0], [1]]}], Q)
    assert plain['hyphens']['joined'] == log['hyphens']['joined'] == 1 and named(log)[0][2] == 'words'
    with pikepdf.open(out) as pdf:
        (ln,) = find(pdf.Root.StructTreeRoot.K[0], 'Link')
        assert [str(s.ActualText) for s in find(ln, 'Span')] == ['government']


def test_a_heading_that_is_a_link_keeps_its_bookmark_and_its_place(tmp_path):
    pieces = [{'text': 'Chapter One', 'parent': 'H'}, 'NL', {'text': 'Plain words', 'parent': 'Q'}]
    got, _, log, out = book(tmp_path, pieces, [{'over': [0]}], {'H': {'S': 'H1'}, **Q})
    assert got[0] == ['H1', ['Link', 0, 'area']]
    assert [(h['text'], h['level'], h['page']) for h in log[headlist.KEY]] == [('Chapter One', 1, 1)]
    with pikepdf.open(out) as pdf, pdf.open_outline() as o:
        assert [x.title for x in o.root] == ['Chapter One']


# ------------------------------------------------------------------ words that stay outside: the link is named by its description
@pytest.mark.parametrize(
    'why, pieces, links, parents, tags, name',
    [
        ('half of a run', LINE, [{'over': [0], 'share': 0.5}], Q, ['P', 0, ['Link', 'area']], 'Chapter'),
        (
            'a line above and below too',
            [{'text': 'Before it'}, 'NL', *LINE],
            [{'over': [1], 'at': 2, 'tall': 9}],
            Q,
            ['P', 0, 1, ['Link', 'area']],
            None,
        ),
        ('words in another tag', LINE, [{'over': [0], 'into': (1,)}], Q, ['P', 0], 'Chapter One 21'),
        (
            'a paragraph with its own spoken text',
            LINE,
            [{'over': [0]}],
            {'P0': {'S': 'P', 'ActualText': 'Chapter One 21'}, **Q},
            ['P', 0, ['Link', 'area']],
            'Chapter One 21',
        ),
        (
            'a run with its own spoken text',
            [{'text': 'Chapter One 21', 'at': 'Chapter 1'}, *LINE[1:]],
            [{'over': [0]}],
            Q,
            ['P', 0, ['Link', 'area']],
            'Chapter One 21',
        ),
        (
            'a span with its own alt text',
            [{'text': 'Chapter One 21', 'child': {'Alt': 'One'}}, *LINE[1:]],
            [{'over': [0]}],
            Q,
            ['P', ['Span', 0], ['Link', 'area']],
            'Chapter One 21',
        ),
    ],
)
def test_words_that_do_not_belong_to_the_link_alone_stay_outside(
    tmp_path, monkeypatch, why, pieces, links, parents, tags, name
):
    if 'ActualText' in parents.get('P0', {}):
        real = hyphenpdf.build

        def build(path, *a, **k):
            real(path, *a, **k)
            with pikepdf.open(path, allow_overwriting_input=True) as pdf:
                kids(pdf.Root.StructTreeRoot.K if is_el(pdf.Root.StructTreeRoot.K) else pdf.Root.StructTreeRoot.K[0])[
                    0
                ].ActualText = pikepdf.String('Chapter One 21')
                pdf.save(path)
            return path

        monkeypatch.setattr(hyphenpdf, 'build', build)
    got, alts, log, out = book(tmp_path, pieces, links, parents)
    assert got[0] == tags and [x['from'] for x in log['links_named']] == ['target'], why
    with pikepdf.open(out) as pdf:
        said = [str(a.Contents) for a in pdf.pages[0].Annots]
    assert alts == said and (name is None or said == [name]), why  # the name and the description agree


def test_two_links_over_one_line_leave_the_words_where_they_are(tmp_path):
    got, alts, log, _ = book(tmp_path, LINE, [{'over': [0]}, {'over': [0], 'to': page(3)}], Q)
    assert got[0] == ['P', 0, ['Link', 'area'], ['Link', 'area']] and {x['from'] for x in log['links_named']} == {
        'target'
    }


def test_a_link_with_no_words_near_it_says_where_it_goes(tmp_path):
    """Its description as it was before (contents_for): the page as printed. The page it leads to may hold nothing that is read."""
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), LINE, parents=Q)
    add_links(src, [{'over': [0], 'to': page(2)}])
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.pages[0].Annots[0].Rect = [300, 20, 320, 40]
        pdf.Root.PageLabels = pikepdf.Dictionary(
            Nums=[0, pikepdf.Dictionary(S=N.r), 1, pikepdf.Dictionary(S=N.D, St=12)]
        )
        pdf.save(src)
    out, log, _ = apply_verify(tmp_path, src)
    assert read(out) == ([['P', 0, ['Link', 'area']], ['P', 1]], ['Go to page 12']) and named(log) == [
        (1, 'Go to page 12', 'target')
    ]


def test_the_alt_text_of_a_picture_is_the_name_of_its_link(tmp_path):
    got, alts, log, _ = book(tmp_path, LINE, [{'over': [0], 'picture': 'Emblem of the press'}], Q)
    assert alts == [None] and got[0] == ['P', 0, ['Link', ['Figure'], 'area']] and named(log) == [(1, None, 'picture')]


def contents(path):
    with pikepdf.open(path) as pdf:
        return [str(a.Contents) for a in pdf.pages[0].Annots]


WEB = 'https://example.org/a'


def test_a_web_link_whose_words_are_not_its_address_is_named_by_the_address(tmp_path):
    """Two areas over parts of the line. The name and both descriptions are the address of the link itself."""
    got, alts, log, out = book(tmp_path, LINE, [{'over': [[0], [1]], 'share': 0.5, 'to': web(WEB)}], Q)
    assert (
        alts == [WEB]
        and contents(out) == [WEB, WEB]
        and named(log) == [(1, WEB, 'address')]
        and got[0] == ['P', 0, ['Link', 'area', 'area']]
    )


@pytest.mark.parametrize(
    'text, to, alt',
    [
        (f'See {WEB}. It is short', WEB, OBJ),
        ('Write to the press', 'mailto:press@example.org', OBJ),
        ('Chapter One 21', WEB, 'The press'),
    ],
)
def test_a_link_that_keeps_its_description(tmp_path, text, to, alt):
    """The address stands in it already; the target is no web address; the link has a name of its own."""
    got, alts, log, out = book(
        tmp_path, [{'text': text}, *LINE[1:]], [{'over': [0], 'into': (1,), 'to': web(to), 'alt': alt}], Q
    )
    assert (
        contents(out) == [text]
        and alts == [text if alt == OBJ else alt]
        and [x[2] for x in named(log)] == (['target'] if alt == OBJ else [])
    )


def test_a_link_named_by_its_address_is_listed_and_is_no_open_work(tmp_path):
    """The check for links that only say a URL counts the file's own such link, not the one this step named; both have the same address on one page."""
    links = [{'over': [0], 'share': 0.5, 'to': web(WEB)}, {'over': [1], 'into': (1,), 'to': web(WEB), 'alt': None}]
    pieces = [LINE[0], 'NL', {'text': WEB, 'parent': 'Q'}]
    for i, (ls, left) in enumerate(((links, 1), (links[:1], 0))):
        d = tmp_path / str(i)
        R, A_ = d / 'run', d / 'audit'
        R.mkdir(parents=True)
        A_.mkdir()
        src = hyphenpdf.build(str(d / 'src.pdf'), pieces, parents=Q)
        add_links(src, ls)
        (R / 'workorder.json').write_text('{"notes_for_reviewer": "-"}')
        out = str(R / 'book.pdf')
        run('apply.py', src, R / 'workorder.json', out)
        run('verify.py', src, out)
        run('report.py', R, A_, '--keep')
        md = (R / 'review.md').read_text(encoding='utf-8')
        row = next(l for l in md.splitlines() if l.startswith('| No link whose only text is a URL'))
        assert (
            contents(out) == [WEB] * len(ls)
            and md.count("a link's description is only its URL") == left
            and ('1 link whose only text is a web address (PDF 1)' in md) == bool(left)
        )
        assert (
            row.split('|')[3].strip()
            == ('1: PDF 1' if left else 'none') + '; 1 more named by its web address, listed under "Links Given a Name"'
        )


def test_a_sentence_that_a_link_no_longer_says_is_not_listed(tmp_path):
    """The same address twice on the page: one says "link object", one has a name. Only the first loses its sentence and its row."""
    pieces = [
        {'text': 'The tide tables of the coast, '},
        {'text': WEB},
        {'text': ', were read.'},
        'NL',
        {'text': 'The old charts, ', 'parent': 'Q'},
        {'text': WEB, 'parent': 'Q'},
        {'text': ', were not.', 'parent': 'Q'},
    ]
    links = [
        {'over': [1], 'at': 2, 'to': web(WEB), 'alt': 'Charts'},
        {'over': [5], 'share': 0.4, 'into': (1,), 'at': 2, 'to': web(WEB)},
    ]
    _, alts, log, out = book(tmp_path, pieces, links, Q)
    assert alts == ['Charts', WEB] and [x['url'] for x in log['link_descriptions']] == [WEB]
    assert contents(out) == [log['link_descriptions'][0]['description'], WEB] and 'tide tables' in contents(out)[0]


def test_a_contents_link_does_not_say_the_entry_above(tmp_path):
    """Its area reaches into the line above. Where its own entry can't be told from the words (the area takes the line below too), all of them stay."""
    pieces = [
        {'text': 'Chapter One 21'},
        'NL',
        {'text': 'Chapter Two 35', 'parent': 'Q'},
        'NL',
        {'text': 'Chapter Three 48', 'parent': 'R'},
    ]
    parents = {'P0': {'S': 'TOCI'}, 'Q': {'S': 'TOCI'}, 'R': {'S': 'TOCI'}}
    for i, (reach, name) in enumerate(
        (({'up': 12}, 'Chapter Two, page 35'), ({'tall': 12}, 'Chapter One 21 Chapter Two 35 Chapter Three, page 48'))
    ):
        d = tmp_path / str(i)
        d.mkdir()
        _, alts, log, out = book(
            d, pieces, [{'over': [1], 'into': (1,), **reach}], parents, wo={'sections': {'toc_pages': [1]}}
        )
        assert contents(out) == alts == [name] and named(log) == [(1, name, 'target')]


# ------------------------------------------------------------------ a target that can't be read, and links left alone
@pytest.mark.parametrize(
    'to',
    [
        dest('nowhere'),
        act(S='JavaScript', JS='app.alert(1)'),
        act(S='Launch', F='other.exe'),
        act(S='Named', N='NextPage'),
        act(S='URI', URI='  '),
    ],
)
def test_a_link_whose_target_cannot_be_read_stays_as_it_is_and_is_listed(tmp_path, to):
    got, alts, log, _ = book(tmp_path, LINE, [{'over': [0], 'share': 0.5, 'to': to}], Q)
    assert (
        alts == [OBJ]
        and got[0] == ['P', 0, ['Link', 'area']]
        and not named(log)
        and log['links_unnamed'] == [{'page': 1}]
    )


def test_a_link_with_two_targets_stays_as_it_is(tmp_path):
    _, alts, log, _ = book(
        tmp_path, LINE, [{'over': [[0], [0]], 'share': 0.5, 'to': [page(2), web('https://example.org/')]}], Q
    )
    assert alts == [OBJ] and log['links_unnamed'] == [{'page': 1}]


@pytest.mark.parametrize('alt', ['link object for the map', 'Page 21', None])
def test_a_link_with_another_name_or_none_is_left_alone(tmp_path, alt):
    got, alts, log, _ = book(tmp_path, LINE, [{'over': [0], 'alt': alt}], Q)
    assert (
        alts == [alt]
        and got[0] == ['P', 0, ['Link', 'area']]
        and 'links_named' not in log
        and 'links_unnamed' not in log
    )


def test_a_link_beside_a_table_built_from_a_scan(tmp_path):
    """The words went into the table's cells; the link that stood after them gets its name, and the table is built as approved."""
    from lib import tablereview as tr

    src = scanpages.plain(str(tmp_path / 's.pdf'))
    with pikepdf.open(src) as pdf:
        last = len(kids(pdf.Root.StructTreeRoot.K[0]))
    with pdfplumber.open(src) as pl:
        total = next(
            c['mcid'] for w in pl.pages[0].extract_words(extra_attrs=['mcid']) if w['text'] == 'Total' for c in [w]
        )
    with pikepdf.open(src) as pdf:
        row = next(
            i
            for i, e in enumerate(kids(pdf.Root.StructTreeRoot.K[0]))
            if total in [int(k) for k in kids(e) if isinstance(k, int)]
        )
        assert row < last
    add_links(src, [{'over': [total], 'into': (row,), 'to': page(2)}], pages=2)
    (o,) = offer_of(src)['offers']
    out, log, _ = apply_verify(
        tmp_path,
        src,
        {
            'tables_from_scans': [
                {'offer': o, 'sha': tr.sha(o), 'header_rows': 1, 'header_cols': 1, 'approved': {'by': 'A person'}}
            ]
        },
    )
    got, alts = read(out)
    assert (
        len(log['tables_from_scans']['built']) == 1
        and [x['from'] for x in log['links_named']] == ['target']
        and alts == ['Total']
        and ['P', ['Link', 'area']] in got
    )


# ------------------------------------------------------------------ the whole
def test_a_second_run_changes_nothing(tmp_path):
    links = [{'over': [0]}, {'over': [1], 'into': (1,), 'share': 0.5, 'to': web('https://example.org/a')}]
    got, alts, log, out = book(tmp_path, LINE, links, Q)
    d = tmp_path / 'again'
    d.mkdir()
    again, log2, _ = apply_verify(d, out)
    assert (
        len(named(log)) == 2
        and read(again) == (got, alts)
        and 'links_named' not in log2
        and 'link: given a name' not in log2['applied']
    )


def test_the_report_lists_every_link_with_its_page_and_name(tmp_path):
    """review.md: the words, the description, and the link that nothing names."""
    links = [
        {'over': [0]},
        {'over': [1], 'into': (1,), 'share': 0.5, 'to': web('https://example.org/a')},
        {'over': [1], 'into': (1,), 'share': 0.1, 'to': dest('nowhere')},
    ]
    src = hyphenpdf.build(str(tmp_path / 'src.pdf'), LINE, parents=Q)
    add_links(src, links)
    R, A_ = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A_.mkdir()
    (R / 'workorder.json').write_text('{"notes_for_reviewer": "-"}')
    out = str(R / 'book.pdf')
    run('apply.py', src, R / 'workorder.json', out)
    run('verify.py', src, out)
    run('report.py', R, A_, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    part = md.split('Links Given a Name (2)')[1].split('###')[0]
    assert (
        '- PDF 1: "Chapter One 21"; "https://example.org/a" (its web address)' in part
        and '- PDF 1: This link has no name, because its target could not be read.' in part
    )
    assert 'links given a name 2' in md


# ------------------------------------------------------------------ web addresses
@pytest.mark.parametrize(
    'printed, to, leads',
    [
        ('https://example.org/licence', 'https://example.org/licence', True),
        ('http://EXAMPLE.org/licence', 'https://example.org/licence', True),
        ('https://example.org/licence.', 'https://example.org/licence/', True),
        ('https://example.org/licence', 'https://example.org/licence?from=book', True),
        ('https://example.org/licence', 'https://example.org/licence#top', True),
        ('https://example.org/licence', 'https://example.org/licen%20ce', True),
        ('https://example.org/licence', 'https://anotherexample.org/licence', False),
        ('https://example.org/licence', 'https://my.example.org/licence', False),
        ('https://example.org/licence', 'https://example.org.net/licence', False),
        ('https://example.org/licence', 'https://example.org/licences', False),
        ('https://example.org/licence', 'https://example.org/licence-old', False),
        ('https://example.org/licence', 'https://example.org/licence.html', False),
        ('https://example.org/licence', 'https://example.org/old/licence', False),
        ('https://example.org/licence', 'https://two.org/?to=https://example.org/licence', False),
        ('example.org/licence', 'https://example.org/licence', True),
        ('example.org/licence', 'https://www.example.org/licence', True),
        ('example.org/licence', 'https://anotherexample.org/licence', False),
        ('example.org/licence', 'https://example.org/licences', False),
        ('www.example.org/licence', 'https://www.example.org/licence', True),
        ('www.example.org/licence', 'https://www.anotherexample.org/licence', False),
        ('https://example.org/a?id=12', 'https://example.org/a?id=123', False),
        ('https://example.org/a?id=12', 'https://example.org/a?id=12&from=book', True),
        ('https://example.org', 'https://example.organic/a', False),
        ('https://', 'https://example.org', False),
    ],
)
def test_a_printed_address_is_the_one_that_its_link_leads_to(printed, to, leads):
    assert linknames.leads_there(printed, to) is leads


@pytest.mark.parametrize(
    'printed, to, leads',
    [
        ('example.design/licence', 'https://example.design/licence', True),
        ('example.design/licence', 'https://www.example.design/licence', True),
        ('example.design/licence', 'https://anotherexample.design/licence', False),
        ('example.design/licence', 'https://my.example.design/licence', False),
        ('example.design/licence', 'https://two.org/example.design/licence', False),
        ('example.design/licence', 'https://two.org/?to=example.design/licence', False),
        ('example.museum', 'https://anotherexample.museum', False),
        ('example.museum', 'https://example.museum/a', True),
        ('example.co.uk/a', 'https://example.co.uk/a', True),
        ('example.co.uk/a', 'https://anotherexample.co.uk/a', False),
        ('co.uk/a', 'https://example.co.uk/a', False),
        ('example.io?id=7', 'https://anotherexample.io?id=7', False),
        ('example.xn--p1ai/a', 'https://anotherexample.xn--p1ai/a', False),
        ('(example.design/licence).', 'https://example.design/licence', True),
        ('licence.html', 'https://example.org/licence.html', False),
        ('licence', 'https://example.org/licence', False),
    ],
)
def test_an_address_without_http_names_the_site_of_its_link_whatever_its_ending(printed, to, leads):
    assert linknames.leads_there(printed, to) is leads


@pytest.mark.parametrize(
    'before, piece, then, to, leads',
    [
        ('', 'https://example.org/start/1?q_field', '', 'https://example.org/start/1?q_field=Ito', True),
        ('', 'www.example.org/a?pid=6185D122-38CD', '', 'http://www.example.org/a?pid=6185D122-38CDEFD7429165A7', True),
        (
            '',
            'www.example.org/a?pid=61-38CD',
            ' EFD7 429165A7& pg=1.',
            'http://www.example.org/a?pid=61-38CDEFD7429165A7&pg=1',
            True,
        ),
        ('', 'www.example.org/a?pid=61-38CD', '\nEFE7.', 'http://www.example.org/a?pid=61-38CDEFD7429165A7', False),
        ('', '-A8DE&pg=61AF\u20130A5F', '-90 10.', 'http://example.org/a?pid=6-A8DE&pg=61AF-0A5F-9010', False),
        ('', '-A8DE&pg=61AF\u20130A5F', '\n-9010.', 'http://example.org/a?pid=6-A8DE&pg=61AF-0A5F-9010', True),
        ('', '.example.org/a/', '', 'http://www.example.org/a/b', True),
        ('', '.example.org/a/', '', 'http://www.anotherexample.org/a/b', False),
        ('See www\n', '.example.org/a/', '', 'http://www.example.org/a/b', True),
        ('at https://example.org/\n', 'index.php/ta', '', 'https://example.org/index.php/ta/article', True),
        ('at https://anotherexample.org/\n', 'index.php/ta', '', 'https://example.org/index.php/ta', False),
        ('', 'index.php/ta', '', 'https://example.org/index.php/ta/article', False),
        ('', '/ta/article', '', 'https://example.org/index.php/ta/article/view', True),
        ('', '/ta/art', '', 'https://example.org/index.php/ta/article/view', False),
        ('', '/ta/other', '', 'https://example.org/index.php/ta/article/view', False),
        ('at https://example.org\n', '/licence', '', 'https://example.org/licence', True),
        ('at https://anotherexample.org\n', '/licence', '', 'https://example.org/licence', False),
        ('at https://example.org/old\n', '/licence', '', 'https://example.org/licence', False),
        ('at https://example.org/the- \n', 'licence', '', 'https://example.org/the-licence', True),
        ('at https://example.org/the- \n', 'licence', '', 'https://example.org/licence', False),
        ('at https://example.org/a/\n', 'licence-', '\nold for the poets', 'https://example.org/a/licence-old', True),
        ('at https://example.org/a/\n', 'licence-', '\nnew for the poets', 'https://example.org/a/licence-old', False),
        ('at https://example.org/a/\n', 'licence', '', 'https://example.org/a/licences', False),
        ('at https://two.org/a (2018).\n', '/licence', '', 'https://example.org/licence', True),
        ('at https://two.org/\n', 'example.design/licence', '', 'https://example.design/licence', False),
        ('at https://two.org/\n', 'https://example.design/licence', '', 'https://example.design/licence', True),
        ('the poets.\n', 'example.design/licence', '', 'https://example.design/licence', True),
        ('Find another ', 'example.design/licence', '', 'https://anotherexample.design/licence', False),
        ('Find another\n', 'example.design/licence', '', 'https://anotherexample.design/licence', False),
        ('at https://another-\n', 'example.design/licence', '', 'https://another-example.design/licence', True),
        ('at https://another-\n', 'example.design/licence', '', 'https://example.design/licence', False),
        ('at another-\n', 'example.design/licence', '', 'https://example.design/licence', False),
    ],
)
def test_a_piece_of_an_address_that_a_line_change_cuts(before, piece, then, to, leads):
    assert linknames.leads_there(piece, to, then, before) is leads


@pytest.mark.parametrize(
    'piece, then, to, leads',
    [
        ('https://example.org/licence', ' - old/the-tide.', 'https://example.org/licence-old/the-tide', True),
        ('https://example.org/licence', '\u2010Old.', 'https://example.org/licence-old', True),
        (
            'https://example.org/a?id=6185D122',
            ' -A8DE-482B&pg=1',
            'https://example.org/a?id=6185D122-A8DE-482B&pg=1',
            True,
        ),
        ('https://example.org/licence', ' for the poets', 'https://example.org/licence-old', False),
        ('https://example.org/licence', '-new', 'https://example.org/licence-old', False),
        ('https://example.org/licence', ' - old', 'https://example.org/licences', False),
        ('https://example.org/licence', '\n-old for', 'https://example.org/licence-old', True),
        ('https://example.org/licence', '\n-old), for', 'https://example.org/licence-old', True),
        ('https://example.org/licence', '\n-old.\nPoets', 'https://example.org/licence-old', True),
        ('https://example.org/licence', '\n-old for', 'https://example.org/licence-old/the-tide', True),
        ('https://example.org/licence', '\n-older for', 'https://example.org/licence-old', False),
        ('https://example.org/licence', '\n-old for', 'https://example.org/licence-older', False),
        ('https://example.org/licence', '\n-old for', 'https://example.org/licence-old-edition', False),
        ('https://example.org/licence', '\n-old.html for', 'https://example.org/licence-old', False),
        ('https://example.org/licence', '\n-old/the-tide for', 'https://example.org/licence-old', False),
        ('https://example.org/licence', '\n-new for', 'https://example.org/licence', False),
        ('https://example.org/licence', '\n/new for', 'https://example.org/licence', False),
        ('https://example.org/licence', '\nfor the poets', 'https://example.org/licence', True),
        ('https://example.org/licence', ' \u2013 for the poets', 'https://example.org/licence', True),
        ('https://example.org/licence-', '\nold for', 'https://example.org/licence-old', True),
        ('https://example.org/licence-', ' old for', 'https://example.org/licence-old', True),
        ('https://example.org/licence-', '\nold.', 'https://example.org/licence-old', True),
        ('https://example.org/licence-', '\nnew for', 'https://example.org/licence-old', False),
        ('https://example.org/licence-', '\nolder for', 'https://example.org/licence-old', False),
        ('https://example.org/licence-', '\nold for', 'https://example.org/licence-older', False),
        ('https://example.org/licence-', '\nold-\nnew for', 'https://example.org/licence-old-er', False),
        ('https://example.org/licence-', '\nnew for', 'https://example.org/licence-', False),
        ('https://example.org/licence-', '\nnew for', 'https://example.org/licence', False),
        ('https://example.org/licence-', '', 'https://example.org/licence-old', False),
        ('https://example.org/licence/', '\nnew for', 'https://example.org/licence/old', False),
        ('https://example.org/licence/', '\nfor the poets', 'https://example.org/licence/', True),
        ('https://example.org/a?id=', '\n13 for', 'https://example.org/a?id=12', False),
        ('https://example.org/a?id=', '\n12 for', 'https://example.org/a?id=12', True),
        ('https://example.org/licence', '\n/ old for', 'https://example.org/licence/old', True),
        ('https://example.org/licence', '\n/ new for', 'https://example.org/licence/old', False),
        ('https://example.org/licence', '\n/ new for', 'https://example.org/licence', False),
        ('https://example.org/a?q=licence', '\n+old for', 'https://example.org/a?q=licence+old', True),
        ('https://example.org/a?q=licence', '\n+older for', 'https://example.org/a?q=licence+old', False),
        ('https://example.org/a?q=licence', ' for the poets', 'https://example.org/a?q=licence+old', False),
    ],
)
def test_an_address_goes_on_after_a_hyphen_only_where_the_page_prints_it(piece, then, to, leads):
    """/licence is a whole address, and /licence-old another one. What the page prints next is compared to the end of its word."""
    assert linknames.leads_there(piece, to, then) is leads


@pytest.mark.parametrize('gap', [' ', '\n'], ids=['same line', 'next line'])
@pytest.mark.parametrize(
    'then, to, leads',
    [
        ('/old for', '/licence/old', True),
        ('/ old for', '/licence/old', True),
        ('/new for', '/licence/old', False),
        ('/ new for', '/licence/old', False),
        ('/older for', '/licence/old', False),
        ('/ older for', '/licence/old', False),
        ('/old for', '/licence/old/two', True),
        ('/old /new for', '/licence/old/two', False),
        ('/old / new for', '/licence/old/two', False),
        ('/new for', '/licence?from=book', False),
        ('/ new for', '/licence?from=book', False),
        ('/new for', '/licence', False),
        ('/ new for', '/licence', False),
        ('/new for', '/licence/', False),
        ('/ new for', '/licence/', False),
        ('/old for', '/licence/older', False),
        ('/ old for', '/licence/older', False),
        ('/-new for', '/licence/old', False),
        ('/ -new for', '/licence/old', False),
        ('/?from=book for', '/licence/', False),
        ('/ ?from=book for', '/licence/', False),
        ('/?from=book for', '/licence/?from=book', True),
        ('/ ?from=book for', '/licence/?from=book', True),
    ],
)
def test_a_slash_goes_on_with_the_address_on_the_same_line_and_on_the_next(gap, then, to, leads):
    """The word behind the slash has to be the target's, whether it touches the slash or stands apart from it."""
    assert linknames.leads_there('https://example.org/licence', f'https://example.org{to}', gap + then) is leads


@pytest.mark.parametrize('gap', [' ', '\n'], ids=['same line', 'next line'])
@pytest.mark.parametrize('word', ['new', 'old', 'older', 'old.', 'old/two', 'old / two', '?from=book', '-old', '(new)'])
def test_a_slash_and_its_word_are_read_the_same_with_and_without_a_space_between_them(gap, word):
    """Whatever the link leads to: "/ new" is "/new"."""
    ways = ['', '/', '/old', '/old/', '/old/two', '/older', '/-old', '/?from=book', '?from=book', 's']
    for to in (f'https://example.org/licence{way}' for way in ways):
        touching, apart = (
            linknames.leads_there('https://example.org/licence', to, f'{gap}/{space}{word} for') for space in ('', ' ')
        )
        assert touching is apart, to


def test_a_slash_before_a_dash_alone_is_not_the_slash_of_a_longer_address():
    """ "https://example.org/licence / \u2013 for the poets" under a link to /licence/old."""
    then = ' / \u2013 for the poets'
    assert not linknames.leads_there('https://example.org/licence', 'https://example.org/licence/old', then)
    assert linknames.leads_there('https://example.org/licence', 'https://example.org/licence', then)


@pytest.mark.parametrize(
    'then, to, leads',
    [
        (' for the poets', '/licence/old', True),
        (' old for the poets', '/licence/', True),
        (' old for the poets', '/licence/old', True),
        (' old for the poets', '/licence/older', False),
    ],
)
def test_a_slash_at_the_end_of_the_address_itself_ends_a_part(then, to, leads):
    """ "https://example.org/licence/ for the poets": the sentence goes on behind the address, unless the target goes on with a longer word that
    begins with the next one."""
    assert linknames.leads_there('https://example.org/licence/', f'https://example.org{to}', then) is leads


@pytest.mark.parametrize('then', [' /', ' /.', ' /\nfor the poets', ' - for the poets'])
def test_a_slash_or_a_dash_without_a_word_behind_it_ends_the_address(then):
    assert linknames.leads_there('https://example.org/licence', 'https://example.org/licence', then)


LATIN = 'https://radicalsoundslatinamerica.com/2020/11/24/decolonial-listening-sonorous-bodies-and-the-urban-unconscious-in-mexico-city/'
LATIN_PIECE = 'radicalsounds latina'
LATIN_THEN = (
    ' \nmerica . com / 2020 / 11 / 24 / decolonial - listening - sonorous - bodies - and - the '
    '\n- urban - unconscious - in - mexico - city /.'
)
PAPAKILO = 'https://www.papakilodatabase.com/pdnupepa/?a=d&d='
KNA = f'{PAPAKILO}KNA19060628-01.2.15&e=-------en-200--1001-byDA.rev-txt-txIN%7ctxNU%7ctxTR-hiiaka-------'
KHP = f'{PAPAKILO}KHP18620213-01.2.25&srpos=&dliv=none&e=-------en-20--1--txt-txIN%7ctxNU%7ctxTR-%22lele+laniloa%22-------'
KNA_BEFORE = (
    'sec.\xa023, p.\xa04, https:// www . papakilodatabase . com / pdnupepa/?a=d&d=KNA19060628 '
    '\n-01.2.15&e=- - - - - - - en-200- - '
)
KNA_PIECE = '1001- byDA.rev- txt- txIN%7ctx'
KNA_THEN = ' NU%7ctxTR - hiiaka- - - - - - - .\n31. Lilikal\u0101'
KHP_BEFORE = (
    'sec.\xa021, p.\xa04, https:// www . papakilodatabase . com / pdnupepa/?a=d&d=KHP'
    '\n18620213-01.2.25&srpos=&dliv=none&e=- - - - - - - en-20- - 1- - '
)
KHP_PIECE = 'txt- txIN%7ctxNU%7ctxTR'
KHP_THEN = ' \n- %22lele+laniloa%22- - - - - - - .'


@pytest.mark.parametrize(
    'before, piece, then, to, leads',
    [
        # a line ends inside the site
        ('1:155\u2013169. https:// ', LATIN_PIECE, LATIN_THEN, LATIN, True),
        ('1:155\u2013169. https:// ', LATIN_PIECE, '', LATIN, False),
        ('1:155\u2013169. https:// ', LATIN_PIECE, '\nmericas.com/2020/', LATIN, False),
        ('1:155\u2013169. https:// ', LATIN_PIECE, '\nmerica.org/2020/', LATIN, False),
        ('1:155\u2013169. https:// ', LATIN_PIECE, ' merica.com/2020/', LATIN, False),
        ('1:155\u2013169. https:// ', LATIN_PIECE, '\nmerica', LATIN, False),
        ('1:155\u2013169. https:// ', LATIN_PIECE, LATIN_THEN, LATIN.replace('radical', 'my-radical'), False),
        ('', 'https://exam', '\nple.org/licence', 'https://example.org/licence', True),
        ('', 'https://exam', '\nple.org/licences', 'https://example.org/licence', False),
        ('', 'https://exam', '\nple.org/licence', 'https://anotherexample.org/licence', False),
        ('', 'https://exam', '\nple.org.', 'https://example.org.two.org', False),
        ('', 'www.exam', '\nple.org.', 'https://www.example.org', True),
        ('', 'example.desi', '\ngn/licence', 'https://www.example.design/licence', True),
        ('', 'example.desi', '\ngn/licence', 'https://anotherexample.design/licence', False),
        # spaces around the dots of the site
        (KNA_BEFORE, KNA_PIECE, KNA_THEN, KNA, True),
        (KNA_BEFORE, KNA_PIECE, KNA_THEN, KHP, False),
        (KNA_BEFORE, KNA_PIECE, KNA_THEN.replace('NU', 'NO'), KNA, False),
        (KNA_BEFORE, KNA_PIECE, ' and more', KNA, False),
        (KHP_BEFORE, KHP_PIECE, KHP_THEN, KHP, True),
        (KHP_BEFORE, KHP_PIECE, KHP_THEN, KNA, False),
        (KHP_BEFORE.replace('papakilo', 'another'), KHP_PIECE, KHP_THEN, KHP, False),
        ('at https:// www . ', 'example', ' . org / licence', 'https://www.example.org/licence', True),
        ('at https:// www. ', 'example', ' .org / licence', 'https://www.example.org/licence', True),
        ('at https:// www . another ', 'example.org/licence', '', 'https://www.anotherexample.org/licence', False),
        ('at https:// www . another . ', 'example.org/licence', '', 'https://www.example.org/licence', False),
        # a dot that is no part of a site
        ('Find another ', 'example.design/licence', '', 'https://another.example.design/licence', False),
        ('Find another. ', 'example.design/licence', '', 'https://example.design/licence', True),
        ('Find another. ', 'example.design/licence', '', 'https://another.example.design/licence', False),
        ('Find another . ', 'example.design/licence', '', 'https://anotherexample.design/licence', False),
        ('Find another . ', 'example.design/licence', '', 'https://example.design/licence', True),
        ('See www.two.org. ', 'example.design/licence', '', 'https://example.design/licence', True),
        ('See https://two.org/a . ', 'example.design/licence', '', 'https://example.design/licence', True),
        # a hyphen inside the site
        ('at https://another- ', 'example.design/licence', '', 'https://another-example.design/licence', True),
        ('at https://another- ', 'example.design/licence', '', 'https://example.design/licence', False),
        ('at https://another ', 'example.design/licence', '', 'https://another-example.design/licence', False),
        ('', 'https://example.org/licence', ' . html', 'https://example.org/licence.html', False),
        ('', 'https://example.org/a?q=licence', ' old', 'https://example.org/a?q=licenceold', False),
    ],
)
def test_a_site_that_a_line_change_cuts_or_that_has_spaces_around_its_dots(before, piece, then, to, leads):
    """The whole printed address is put together on both sides of the piece before its site is compared. Only a dot or a hyphen allows a space inside
    a site."""
    assert linknames.leads_there(piece, to, then, before) is leads


LICENCE, OLD = 'https://example.org/licence', 'https://example.org/licence-old'


@pytest.mark.parametrize('own_run', [False, True], ids=['in one run', 'the hyphen in a run of its own'])
@pytest.mark.parametrize(
    'first, end, next_line, to, joined',
    [
        ('example.design/licen', '', ' today', 'https://anotherexample.design/licence', None),
        ('example.design/licen', '', ' today', 'https://example.design/licence', 'example.design/licence'),
        ('https://example.org/licen', '-', 'new for the poets.', OLD, None),
        ('https://example.org/licen', '', '-older', OLD, None),
        ('https://example.org/licen', '-', 'old for the poets.', OLD, f'{LICENCE}-'),
        ('https://example.org/licen', '', '-old', OLD, LICENCE),
        ('another example.design/licen', '', ' today', 'https://anotherexample.design/licence', None),
        ('https://example.org/licen', '', '/ new for the poets.', f'{LICENCE}/old', None),
        ('https://example.org/licen', '', '/ old for the poets.', f'{LICENCE}/old', LICENCE),
        ('https://example.org/a?q=licen', '', '+older', 'https://example.org/a?q=licence+old', None),
    ],
    ids=[
        'another site',
        'the same site',
        'hyphen, another word',
        'a longer word',
        'hyphen, the same word',
        'the same',
        'a word before the site',
        'slash, another word',
        'slash, the same word',
        'plus, a longer word',
    ],
)
def test_a_split_address_is_joined_only_when_the_whole_of_it_is_its_link(
    tmp_path, first, end, next_line, to, joined, own_run
):
    """In the finished PDF: the first line has a space without room inside the address, and the next line may go on with it."""
    from test_noroomwords import page, space, words  # it imports this file

    line = [words(f'Find {first}', space(0), 'ce' + ('' if own_run else end))]
    if own_run and end:
        line.append({'text': end})
    src = page(tmp_path, *line, 'NL', {'text': next_line})
    add_links(src, [{'over': [*range(len(line) + 1)], 'to': web(to), 'alt': None, 'words': True}])
    out, log, ver = apply_verify(tmp_path, src)
    assert [text.strip() for text, *_ in spans(out)] == ([joined] if joined else [])
    assert (log['split_words'].get('left') or {}) == ({} if joined else {'url': 1})
    assert ver['split_words']['all_match']


@pytest.mark.parametrize('next_line', [False, True], ids=['same line', 'next line'])
@pytest.mark.parametrize(
    'then, to, joined',
    [
        ('/new', '/old', False),
        ('/ new', '/old', False),
        ('/old', '/old', True),
        ('/ old', '/old', True),
        ('/new', '/', False),
        ('/ new', '/', False),
    ],
)
def test_a_split_address_before_a_slash_is_joined_only_when_its_link_goes_on_the_same_way(
    tmp_path, then, to, joined, next_line
):
    """In the finished PDF: one link over the whole address, which leads to /licence/old or to /licence/."""
    from test_noroomwords import page, space, words  # it imports this file

    first, rest = ['Find https://example.org/licen', space(0), 'ce'], f'{then} for the poets.'
    pieces = [words(*first), 'NL', {'text': rest}] if next_line else [words(*first, f' {rest}')]
    src = page(tmp_path, *pieces)
    over = [0, 1] if next_line else [0]
    add_links(src, [{'over': over, 'to': web(f'{LICENCE}{to}'), 'alt': None, 'words': True}])
    out, log, ver = apply_verify(tmp_path, src)
    assert [text.strip() for text, *_ in spans(out)] == [LICENCE] * joined
    assert (log['split_words'].get('left') or {}) == ({} if joined else {'url': 1})
    assert ver['split_words']['all_match']


@pytest.mark.parametrize('to, joined', [('/', True), ('/older', False)])
def test_a_split_address_that_ends_with_a_slash_is_joined_unless_its_link_goes_on_with_a_longer_word(
    tmp_path, to, joined
):
    """In the finished PDF: "https://example.org/licence/ old for the poets.", with one link over it."""
    from test_noroomwords import page, space, words  # it imports this file

    src = page(tmp_path, words('Find https://example.org/licen', space(0), 'ce/ old for the poets.'))
    add_links(src, [{'over': [0], 'to': web(f'{LICENCE}{to}'), 'alt': None, 'words': True}])
    out, log, ver = apply_verify(tmp_path, src)
    assert [text.strip() for text, *_ in spans(out)] == [f'{LICENCE}/'] * joined
    assert (log['split_words'].get('left') or {}) == ({} if joined else {'url': 1})
    assert ver['split_words']['all_match']


@pytest.mark.parametrize(
    'text, address',
    [
        ('https://two.org/a (accessed May 16, 2018).', 'https://two.org/a'),
        ('https://two.org/a(retrieved February 22, 2019).', 'https://two.org/a'),
        ('www.two.org/a, last accessed 16 Octo-ber 2018', 'www.two.org/a,'),
        ('Accessed May 16, 2018. https://two.org/a', 'https://two.org/a'),
        ('tables.html (accessed May 16, 2018).', 'tables.html'),
        ('https://two.org/a (accessed at the harbor).', None),
        ('Water Almanac, https://two.org/a (accessed May 16, 2018).', None),
        ('https://two.org/a (May 16, 2018).', None),
        ('https://two.org/a', None),
        ('', None),
    ],
)
def test_the_address_beside_the_day_it_was_read(text, address):
    assert linknames.address_alone(text) == (text if address is None else address)


def test_an_address_and_its_day_count_as_an_address():
    """verify.py lists them with the links that say nothing but a web address, with all that they say."""

    def area(says):
        return pikepdf.Dictionary(
            Contents=pikepdf.String(says), A=pikepdf.Dictionary(URI=pikepdf.String('https://two.org/a'))
        )

    dated = 'https://two.org/a (accessed May 16, 2018).'
    areas = [(1, area(dated)), (2, area('https://two.org/a')), (3, area(f'Water Almanac, {dated}'))]
    assert linknames.only_addresses(areas) == [
        {'page': 1, 'contents': dated},
        {'page': 2, 'contents': 'https://two.org/a'},
    ]
