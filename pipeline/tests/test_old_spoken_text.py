"""#227 (304): a figure that a decision makes text no longer says what it said as a figure, a figure with a new alt text no longer
says the old one through its spoken text, and a link with printed text no longer says "link object". Made-up books, as in test_table_kids.py; a tag named "drawn …" holds a drawing and no character."""

import json, re

import pikepdf
import pytest

import test_table_kids as tk
from test_hyphens import run
from test_table_kids import E, case, elems, to

OLD = 'Old words'


def fig(name, y=100, alt=OLD, spoken=OLD, S='Figure', x=72):
    return E(S, name, at=(1, y, x), **{k: v for k, v in (('Alt', alt), ('ActualText', spoken)) if v is not None})


def said(pdf, _rm):
    return {
        str(e.T): tuple(str(e[k]) if k in e else None for k in ('/S', '/Alt', '/ActualText'))
        for e in elems(pdf.Root.StructTreeRoot)
        if '/T' in e
    }


def after(tmp_path, tree, wo, **kw):
    """({name: (type, alt text, spoken text)}, the log)"""
    _, log, got = case(tmp_path, [E('P', 'intro', at=(1, 60, 72)), *tree], wo, look=said, **kw)
    return got, log


def taken(log):
    return [(x['page'], x['type'], x.get('alt'), x.get('spoken')) for x in log.get('figure_speech') or []]


CMAP = b"""/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def 1 begincodespacerange <00> <FF> endcodespacerange
1 beginbfchar <58> <%s> endbfchar endcmap end end"""


@pytest.fixture(autouse=True)
def drawings(monkeypatch):
    """A tag named "unseen 200B" holds only that character, twice."""
    real = tk.make

    def make(path, *a, **kw):
        real(path, *a, **kw)
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            for p in pdf.pages:
                b = re.sub(
                    rb'BT /F1 10 Tf (\d+) (\d+) Td \(drawn [^)]*\) Tj ET', rb'\1 \2 20 20 re f', p.Contents.read_bytes()
                )
                for cp in set(re.findall(rb'\(unseen (\w{4})\)', b)):
                    N = pikepdf.Name
                    p.Resources.Font['/U' + cp.decode()] = pdf.make_indirect(
                        pikepdf.Dictionary(
                            Type=N.Font,
                            Subtype=N.Type1,
                            BaseFont=N.Helvetica,
                            Encoding=N.WinAnsiEncoding,
                            ToUnicode=pdf.make_stream(CMAP % cp),
                        )
                    )
                    b = re.sub(rb'/F1 (10 Tf \d+ \d+ Td) \(unseen ' + cp + rb'\)', rb'/U' + cp + rb' \1 (XX)', b)
                p.Contents = pdf.make_stream(b)
            pdf.save(path)
        with pikepdf.open(path) as pdf:
            return {str(e.T): f'{e.objgen[0]} 0' for e in elems(pdf.Root.StructTreeRoot)}

    monkeypatch.setattr(tk, 'make', make)


# ------------------------------------------------------------------ a figure that becomes text
@pytest.mark.parametrize(
    'spoken, stays',
    [
        (OLD, False),
        ('Printed Words', True),
        ('printed  words', True),
        ('printed words.', False),
        ('', False),
        (None, False),
    ],
)
def test_a_figure_made_text_keeps_only_a_spoken_text_that_is_printed_there(tmp_path, spoken, stays):
    got, log = after(tmp_path, [fig('printed words', spoken=spoken)], to(**{'printed words': 'Span'}))
    assert got['printed words'] == ('/Span', None, spoken if stays else None)
    assert taken(log) == [(1, 'Span', OLD, None if stays else spoken)] and not log['rejected']


def test_a_wrong_spoken_text_without_an_alt_text_goes_too(tmp_path):
    got, log = after(tmp_path, [fig('printed words', alt=None)], to(**{'printed words': 'H2'}))
    assert got['printed words'][1:] == (None, None) and taken(log) == [(1, 'H2', None, OLD)]


def test_a_drawn_initial_keeps_its_letter(tmp_path):
    got, log = after(
        tmp_path,
        [
            fig('drawn one', 100, 'H', 'H'),
            fig('drawn two', 140, None, 'H'),
            fig('drawn three', 180, 'H', None),
            fig('drawn four', 220, 'H', ' '),
        ],
        to(**{f'drawn {n}': 'Span' for n in ('one', 'two', 'three', 'four')}),
    )
    assert {k: v for k, v in got.items() if k.startswith('drawn')} == {
        'drawn one': ('/Span', 'H', 'H'),
        'drawn two': ('/Span', None, 'H'),
        'drawn three': ('/Span', 'H', None),
        'drawn four': ('/Span', 'H', ' '),
    }
    assert not taken(log)  # nothing is printed there, so nothing was in the way


@pytest.mark.parametrize(
    'printed, words, stays',
    [
        ('ello there', 'Hello there', True),
        ('ello there', 'Say Hello there', False),
        ('unseen E000', 'Right words x', True),
    ],
)
def test_words_that_the_page_cannot_replace_stay(tmp_path, printed, words, stays):
    """A drawn first letter with the rest printed, and a tag whose characters mostly can't be read."""
    got, log = after(
        tmp_path,
        [
            E(
                'Figure',
                printed,
                E('Span', 'drawn H' if 'ello' in printed else 'x', at=(1, 100, 60)),
                at=(1, 100, 82),
                Alt=words,
                ActualText=words,
            )
        ],
        to(**{printed: 'P'}),
    )
    assert got[printed] == ('/P', *([words] * 2 if stays else [None] * 2)) and bool(taken(log)) != stays


def test_a_figure_that_a_later_step_makes_a_caption(tmp_path):
    """The style of the captions counts as a figure in the file. The holder of a figure and its caption keeps nothing it didn't have."""
    tree = [
        E('P', 'holder', fig('drawn 1', 100, 'Seen', None)),
        E('FigCap', 'Figure 1. Words', at=(1, 130, 72), Alt=OLD, ActualText=OLD),
    ]
    got, log = after(tmp_path, tree, {'captions': {'style': 'FigCap'}}, rolemap={'FigCap': 'Figure'})
    assert (
        got['Figure 1. Words'] == ('/Caption', None, None)
        and got['drawn 1'] == ('/Figure', 'Seen', None)
        and taken(log) == [(1, 'Caption', OLD, OLD)]
    )


def test_what_stays_a_figure_or_never_was_one_keeps_its_words(tmp_path):
    got, log = after(tmp_path, [fig('one'), fig('two', 140), fig('three', 180, S='P')], to(one='Figure', three='Span'))
    assert [got[n] for n in ('one', 'two', 'three')] == [
        ('/Figure', OLD, OLD),
        ('/Figure', OLD, OLD),
        ('/Span', OLD, OLD),
    ] and not taken(log)


@pytest.mark.parametrize('style, rolemap', [('Plate', {'Plate': 'Figure'}), ('Figure', None)])
def test_a_whole_style_made_text(tmp_path, style, rolemap):
    """The type changes through the role map, or tag by tag for a standard one. A tag that a retype names is left to that decision."""
    tree = [fig('one', S=style), fig('two', 140, S=style), fig('three', 180, S=style)]
    got, log = after(
        tmp_path, tree, lambda at: {'rolemap': {style: 'P'}, **to(two='Figure', three='H2')(at)}, rolemap=rolemap
    )
    assert (
        got['one'][1:] == (None, None) and got['two'] == ('/Figure', OLD, OLD) and got['three'] == ('/H2', None, None)
    )
    assert sorted(t[1] for t in taken(log)) == ['H2', 'P']


def read_as(pdf, _rm):
    """{name: the spoken text of the tag itself, then its kids: a Span's spoken text, or 'printed' for words read as they are printed}"""
    return {
        str(e.T): (
            str(e.ActualText) if '/ActualText' in e else None,
            [str(k.ActualText) if isinstance(k, pikepdf.Dictionary) else 'printed' for k in e.K],
        )
        for e in elems(pdf.Root.StructTreeRoot)
        if '/T' in e and str(e.T) == 'printed words'
    }


@pytest.mark.parametrize('spoken', [OLD, None])
def test_a_spoken_text_the_run_wrote_stays(tmp_path, spoken):
    """Only the word that differs gets a spoken text. What the figure said before goes and changes nothing about that."""
    _, log, got = case(
        tmp_path,
        [E('P', 'intro', at=(1, 60, 72)), fig('printed words', spoken=spoken)],
        lambda at: {
            'actual_text': [{'obj': at['printed words'], 'text': 'Printed words'}],
            **to(**{'printed words': 'H2'})(at),
        },
        look=read_as,
    )
    assert got == {'printed words': (None, ['Printed', 'printed'])}
    assert taken(log) == [(1, 'H2', OLD, None)] and not log['rejected']
    item = log['spoken_text']['items'][0]
    assert (item['outcome'], item.get('removed_text')) == ('narrowed', spoken)


# ------------------------------------------------------------------ a figure with a new alt text
@pytest.mark.parametrize(
    'alt, spoken, new, stays',
    [
        (OLD, OLD, 'New words', False),
        (OLD, ' Old  words ', 'New words', False),
        (OLD, 'Other words', 'New words', True),
        (None, OLD, 'New words', True),
        (OLD, OLD, OLD, True),
    ],
)
def test_a_new_alt_text_takes_the_old_one_out_of_the_spoken_text(tmp_path, alt, spoken, new, stays):
    got, log = after(
        tmp_path, [fig('drawn', alt=alt, spoken=spoken)], lambda at: {'alt': [{'obj': at['drawn'], 'alt': new}]}
    )
    assert got['drawn'] == ('/Figure', new, spoken if stays else None)
    assert [x['page'] for x in log.get('alt_speech') or []] == ([] if stays else [1]) and log['applied'][
        'figure: alt text'
    ] == 1


def test_a_drawn_initial_that_stays_a_figure_keeps_its_letter(tmp_path):
    got, log = after(
        tmp_path,
        [fig('drawn', alt='H', spoken='H')],
        lambda at: {'alt': [{'obj': at['drawn'], 'alt': 'Decorated letter H'}]},
    )
    assert got['drawn'] == ('/Figure', 'Decorated letter H', 'H') and 'alt_speech' not in log


def test_a_spoken_text_the_run_wrote_stays_beside_a_new_alt_text(tmp_path):
    got, log = after(
        tmp_path,
        [fig('printed words', alt='Printed words', spoken=None)],
        lambda at: {
            'actual_text': [{'obj': at['printed words'], 'text': 'Printed words'}],
            'alt': [{'obj': at['printed words'], 'alt': 'New words'}],
        },
    )
    assert got['printed words'] == ('/Figure', 'New words', 'Printed words') and 'alt_speech' not in log


# ------------------------------------------------------------------ links that say "link object"
def link(name, alt, y=100, page=1, *kids):
    return E('Link', name, *kids, at=(page, y, 72), **({'Alt': alt} if alt is not None else {}))


@pytest.mark.parametrize(
    'name, alt, stays',
    [
        ('printed 12', 'link object', False),
        ('printed 12', ' Link  OBJECT\0', False),
        ('drawn arrow', 'link object', True),
        ('printed 12', 'Page 12', True),
        ('printed 12', 'link object 12', True),
        ('printed 12', None, True),
    ],
)
def test_only_the_placeholder_of_a_link_with_printed_text_goes(tmp_path, name, alt, stays):
    got, log = after(tmp_path, [link(name, alt)], {})
    assert got[name] == ('/Link', alt if stays else None, None)
    assert log.get('link_placeholders') == (None if stays else {'count': 1, 'pages': [1]})


def test_the_placeholder_goes_from_every_link_and_from_nothing_else(tmp_path):
    """The text may stand in a tag inside the link, and a style of the publisher's own may be a link."""
    tree = [
        link('one', 'link object'),
        link('two', 'link object', 140, 2),
        link('drawn arrow', 'link object', 180, 2, E('Span', 'inside', at=(2, 180, 200))),
        E('Jump', 'three', at=(3, 100, 72), Alt='link object'),
        E('P', 'four', at=(3, 140, 72), Alt='link object'),
    ]
    got, log = after(tmp_path, tree, {}, rolemap={'Jump': 'Link'})
    assert [got[n][1] for n in ('one', 'two', 'drawn arrow', 'three', 'four')] == [
        None,
        None,
        None,
        None,
        'link object',
    ]
    assert (
        log['link_placeholders'] == {'count': 4, 'pages': [1, 2, 3]}
        and log['applied']['link: placeholder alt text taken away'] == 4
    )


@pytest.mark.parametrize(
    'name, stays',
    [
        ('unseen 200B', True),
        ('unseen 00AD', True),
        ('unseen FEFF', True),
        ('unseen 200F', True),
        ('unseen 0301', True),
        ('unseen 00A0', True),
        ('unseen E000', True),
        ('unseen 0041', False),
        ('.', True),
        ('-', True),
        ('|', True),
        ('*', False),
        ('7', False),
    ],
)
def test_a_link_with_nothing_a_reader_can_say_keeps_its_name(tmp_path, name, stays):
    """Invisible characters, and signs that readers pass over. A note mark is a name."""
    got, _ = after(tmp_path, [link(name, 'link object')], {})
    assert got[name] == ('/Link', 'link object' if stays else None, None)


@pytest.mark.parametrize(
    'own, inside, stays',
    [
        ('', None, True),
        ('link object', None, True),
        (None, ' ', True),
        (None, 'Link object', True),
        ('Page 12', None, False),
        (None, 'Page 12', False),
    ],
)
def test_a_spoken_text_in_the_way_of_the_printed_text(tmp_path, own, inside, stays):
    """A reader says it before the print, so a link with a blank one has only its alt text."""
    d = lambda t: {} if t is None else {'ActualText': t}
    got, _ = after(
        tmp_path, [E('Link', 'par', E('Span', '12', at=(1, 100, 72), **d(inside)), Alt='link object', **d(own))], {}
    )
    assert got['par'] == ('/Link', 'link object' if stays else None, own) and got['12'] == ('/Span', None, inside)


@pytest.mark.parametrize('beside, stays', [('drawn arrow', True), ('word', False)])
def test_a_link_whose_printed_text_is_hidden(tmp_path, beside, stays):
    tree = [link('row', 'link object', 640, 1, E('Span', '12', at=(1, 700, 72)), E('Span', beside, at=(1, 640, 200)))]
    tree[0]['at'] = None
    got, log = after(
        tmp_path,
        tree,
        {'artifacts': {'text_rules': [{'regex': '^12$', 'band': 'any', 'pages': [1, 1], 'label': 'page number'}]}},
    )
    assert '12' not in got and got['row'] == ('/Link', 'link object' if stays else None, None)


def test_a_link_with_its_text_in_an_artifact(tmp_path):
    got, _ = after(tmp_path, [E('Link', 'par', E('Artifact', '12', at=(1, 100, 72)), Alt='link object')], {})
    assert got['par'] == ('/Link', 'link object', None)


# ------------------------------------------------------------------ other alt texts that say less than the link prints (301q; the rule: test_link_alts.py)
SITE = 'http://www.example.org/first/book.pdf#page=27'


def test_an_alt_text_that_is_a_producers_scrap_goes_and_others_stay(tmp_path):
    tree = [
        link('Map of the World', '1\0'),
        link('2 again', 'http\0', 140, 2),
        link('Page', 'Page 12', 180, 2),
        link('here', SITE, 220, 2),
        link('drawn arrow', '1', 100, 3),
        E('P', 'no link', at=(3, 140, 72), Alt='1'),
        E('Link', 'par', E('Span', '12', at=(3, 180, 72)), Alt='1', ActualText='Note 12'),
    ]
    got, log = after(tmp_path, tree, {})
    assert [got[x][1] for x in ('Map of the World', '2 again', 'Page', 'here', 'drawn arrow', 'no link', 'par')] == [
        None,
        None,
        'Page 12',
        SITE,
        '1',
        '1',
        '1',
    ]
    assert (
        log['link_alts'] == [{'page': 1, 'alt': '1', 'why': 'number'}, {'page': 2, 'alt': 'http', 'why': 'scheme'}]
        and 'link_placeholders' not in log
    )
    assert log['applied']['link: alt text that said less than the printed words taken away'] == 2


# ------------------------------------------------------------------ review.md
def report(d, tree, wo):
    R = d / 'run'
    R.mkdir(parents=True)
    src = str(d / 'b.pdf')
    at = tk.make(src, tree)
    (R / 'workorder.json').write_text(json.dumps({'schema': 'workorder/0.1', 'source': {'file': 'b.pdf'}, **wo(at)}))
    run('audit.py', src, d / 'audit')
    run('apply.py', src, R / 'workorder.json', R / 'b.pdf')
    run('verify.py', src, R / 'b.pdf')
    run('report.py', R, d / 'audit', '--keep')
    return (R / 'review.md').read_text(encoding='utf-8')


def test_review_md_says_what_was_taken_away_and_only_then(tmp_path):
    tree = [
        E('P', 'intro', at=(1, 60, 72)),
        fig('one'),
        fig('two', 140),
        fig('three', 180, 'Seen', 'Heard'),
        fig('four', 220),
    ]
    md = report(
        tmp_path / 'a',
        tree,
        lambda at: {**to(one='Span', two='P', three='Span')(at), 'alt': [{'obj': at['four'], 'alt': 'New words'}]},
    )
    assert (
        '3 tags that are text now were figures with a text of their own, which a screen reader would have said instead of the printed words. '
        'It was taken away: "Old words" (PDF 1); "Seen" and "Heard" (PDF 1).'
    ) in md
    assert (
        '1 of these figures also had the old alt text as its spoken text, and a screen reader would still have said it. It was taken away: PDF 1.'
        in md
    )
    assert 'Kept Their Existing Alt Text' not in md  # the three are no figures any more
    md = report(
        tmp_path / 'e',
        [tree[0], fig('drawn one', 100, 'H', 'H'), fig('drawn two', 140, 'Seen', None)],
        lambda at: to(**{'drawn one': 'Span'})(at),
    )
    assert 'taken away' not in md and 'Figures That Kept Their Existing Alt Text (1)' in md  # the initial is text now
    md = report(
        tmp_path / 'b',
        [tree[0], fig('one', spoken=None), fig('two', 140, S='P', alt=None, spoken=None)],
        lambda at: {**to(two='H2')(at), 'alt': [{'obj': at['one'], 'alt': 'New words'}]},
    )
    assert 'taken away' not in md
    assert 'link object' not in md
    md = report(
        tmp_path / 'd',
        [
            tree[0],
            link('12', 'link object'),
            link('13', 'link object', 140, 2),
            link('drawn arrow', 'link object', 180, 3),
        ],
        lambda at: {},
    )
    assert (
        'Links That Say Their Printed Text Again (2)' in md
        and 'It was taken away, so the printed text is read: PDF 1–2.' in md
    )
    assert (
        'Links Without a Name (1)' in md
        and '- PDF 3: This link has no name, because its target could not be read.' in md
    )  # it has no clickable area at all
    md = report(tmp_path / 'c', [tree[0], fig('one', S='Figure')], lambda at: {'rolemap': {'Figure': 'P'}})
    assert '1 tag that is text now was a figure with a text of its own' in md and '"Old words" (PDF 1).' in md
