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
def said(pdf, _rm): return {str(e.T): tuple(str(e[k]) if k in e else None for k in ('/S', '/Alt', '/ActualText')) for e in elems(pdf.Root.StructTreeRoot) if '/T' in e}
def after(tmp_path, tree, wo, **kw):
    """({name: (type, alt text, spoken text)}, the log)"""
    _, log, got = case(tmp_path, [E('P', 'intro', at=(1, 60, 72)), *tree], wo, look=said, **kw); return got, log
def taken(log): return [(x['page'], x['type'], x.get('alt'), x.get('spoken')) for x in log.get('figure_speech') or []]


@pytest.fixture(autouse=True)
def drawings(monkeypatch):
    real = tk.make
    def make(path, *a, **kw):
        at = real(path, *a, **kw)
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            for p in pdf.pages: p.Contents = pdf.make_stream(re.sub(rb'BT /F1 10 Tf (\d+) (\d+) Td \(drawn [^)]*\) Tj ET', rb'\1 \2 20 20 re f', p.Contents.read_bytes()))
            pdf.save(path)
        return at
    monkeypatch.setattr(tk, 'make', make)


# ------------------------------------------------------------------ a figure that becomes text
@pytest.mark.parametrize('spoken, stays', [(OLD, False), ('Printed Words', True), ('printed  words', True), ('printed words.', False), ('', False), (None, False)])
def test_a_figure_made_text_keeps_only_a_spoken_text_that_is_printed_there(tmp_path, spoken, stays):
    got, log = after(tmp_path, [fig('printed words', spoken=spoken)], to(**{'printed words': 'Span'}))
    assert got['printed words'] == ('/Span', None, spoken if stays else None)
    assert taken(log) == [(1, 'Span', OLD, None if stays else spoken)] and not log['rejected']


def test_a_wrong_spoken_text_without_an_alt_text_goes_too(tmp_path):
    got, log = after(tmp_path, [fig('printed words', alt=None)], to(**{'printed words': 'H2'}))
    assert got['printed words'][1:] == (None, None) and taken(log) == [(1, 'H2', None, OLD)]


def test_a_drawn_initial_keeps_its_letter(tmp_path):
    got, log = after(tmp_path, [fig('drawn one', 100, 'H', 'H'), fig('drawn two', 140, None, 'H'), fig('drawn three', 180, 'H', None), fig('drawn four', 220, 'H', ' ')],
                     to(**{f'drawn {n}': 'Span' for n in ('one', 'two', 'three', 'four')}))
    assert {k: v for k, v in got.items() if k.startswith('drawn')} == {'drawn one': ('/Span', None, 'H'), 'drawn two': ('/Span', None, 'H'),
                                                                       'drawn three': ('/Span', 'H', None), 'drawn four': ('/Span', 'H', ' ')}
    assert taken(log) == [(1, 'Span', 'H', None)]


def test_what_stays_a_figure_or_never_was_one_keeps_its_words(tmp_path):
    got, log = after(tmp_path, [fig('one'), fig('two', 140), fig('three', 180, S='P')], to(one='Figure', three='Span'))
    assert [got[n] for n in ('one', 'two', 'three')] == [('/Figure', OLD, OLD), ('/Figure', OLD, OLD), ('/Span', OLD, OLD)] and not taken(log)


@pytest.mark.parametrize('style, rolemap', [('Plate', {'Plate': 'Figure'}), ('Figure', None)])
def test_a_whole_style_made_text(tmp_path, style, rolemap):
    """The type changes through the role map, or tag by tag for a standard one. A tag that a retype names is left to that decision."""
    tree = [fig('one', S=style), fig('two', 140, S=style), fig('three', 180, S=style)]
    got, log = after(tmp_path, tree, lambda at: {'rolemap': {style: 'P'}, **to(two='Figure', three='H2')(at)}, rolemap=rolemap)
    assert got['one'][1:] == (None, None) and got['two'] == ('/Figure', OLD, OLD) and got['three'] == ('/H2', None, None)
    assert sorted(t[1] for t in taken(log)) == ['H2', 'P']


def test_a_spoken_text_the_run_wrote_stays(tmp_path):
    got, log = after(tmp_path, [fig('printed words')], lambda at: {'actual_text': [{'obj': at['printed words'], 'text': 'Printed words'}], **to(**{'printed words': 'H2'})(at)})
    assert got['printed words'] == ('/H2', None, 'Printed words') and taken(log) == [(1, 'H2', OLD, None)]


# ------------------------------------------------------------------ a figure with a new alt text
@pytest.mark.parametrize('alt, spoken, new, stays', [(OLD, OLD, 'New words', False), (OLD, ' Old  words ', 'New words', False), (OLD, 'Other words', 'New words', True),
                                                     (None, OLD, 'New words', True), (OLD, OLD, OLD, True)])
def test_a_new_alt_text_takes_the_old_one_out_of_the_spoken_text(tmp_path, alt, spoken, new, stays):
    got, log = after(tmp_path, [fig('drawn', alt=alt, spoken=spoken)], lambda at: {'alt': [{'obj': at['drawn'], 'alt': new}]})
    assert got['drawn'] == ('/Figure', new, spoken if stays else None)
    assert [x['page'] for x in log.get('alt_speech') or []] == ([] if stays else [1]) and log['applied']['figure: alt text'] == 1


def test_a_spoken_text_the_run_wrote_stays_beside_a_new_alt_text(tmp_path):
    got, log = after(tmp_path, [fig('printed words', alt='Printed words', spoken=None)],
                     lambda at: {'actual_text': [{'obj': at['printed words'], 'text': 'Printed words'}], 'alt': [{'obj': at['printed words'], 'alt': 'New words'}]})
    assert got['printed words'] == ('/Figure', 'New words', 'Printed words') and 'alt_speech' not in log


# ------------------------------------------------------------------ links that say "link object"
def link(name, alt, y=100, page=1, *kids): return E('Link', name, *kids, at=(page, y, 72), **({'Alt': alt} if alt is not None else {}))


@pytest.mark.parametrize('name, alt, stays', [('printed 12', 'link object', False), ('printed 12', ' Link  OBJECT\0', False), ('drawn arrow', 'link object', True),
                                              ('printed 12', 'Page 12', True), ('printed 12', 'link object 12', True), ('printed 12', None, True)])
def test_only_the_placeholder_of_a_link_with_printed_text_goes(tmp_path, name, alt, stays):
    got, log = after(tmp_path, [link(name, alt)], {})
    assert got[name] == ('/Link', alt if stays else None, None)
    assert log.get('link_placeholders') == (None if stays else {'count': 1, 'pages': [1]})


def test_the_placeholder_goes_from_every_link_and_from_nothing_else(tmp_path):
    """The text may stand in a tag inside the link, and a style of the publisher's own may be a link."""
    tree = [link('one', 'link object'), link('two', 'link object', 140, 2), link('drawn arrow', 'link object', 180, 2, E('Span', 'inside', at=(2, 180, 200))),
            E('Jump', 'three', at=(3, 100, 72), Alt='link object'), E('P', 'four', at=(3, 140, 72), Alt='link object')]
    got, log = after(tmp_path, tree, {}, rolemap={'Jump': 'Link'})
    assert [got[n][1] for n in ('one', 'two', 'drawn arrow', 'three', 'four')] == [None, None, None, None, 'link object']
    assert log['link_placeholders'] == {'count': 4, 'pages': [1, 2, 3]} and log['applied']['link: placeholder alt text taken away'] == 4


# ------------------------------------------------------------------ review.md
def report(d, tree, wo):
    R = d / 'run'; R.mkdir(parents=True); src = str(d / 'b.pdf'); at = tk.make(src, tree)
    (R / 'workorder.json').write_text(json.dumps({'schema': 'workorder/0.1', 'source': {'file': 'b.pdf'}, **wo(at)}))
    run('audit.py', src, d / 'audit'); run('apply.py', src, R / 'workorder.json', R / 'b.pdf'); run('verify.py', src, R / 'b.pdf'); run('report.py', R, d / 'audit', '--keep')
    return (R / 'review.md').read_text(encoding='utf-8')


def test_review_md_says_what_was_taken_away_and_only_then(tmp_path):
    tree = [E('P', 'intro', at=(1, 60, 72)), fig('one'), fig('two', 140), fig('three', 180, 'Seen', 'Heard'), fig('four', 220)]
    md = report(tmp_path / 'a', tree, lambda at: {**to(one='Span', two='P', three='Span')(at), 'alt': [{'obj': at['four'], 'alt': 'New words'}]})
    assert ('3 tags that are text now were figures with a text of their own, which a screen reader would have said instead of the printed words. '
            'It was taken away: "Old words" (PDF 1); "Seen" and "Heard" (PDF 1).') in md
    assert '1 of these figures also had the old alt text as its spoken text, and a screen reader would still have said it. It was taken away: PDF 1.' in md
    assert 'Kept Their Existing Alt Text' not in md                                 # the three are no figures any more
    md = report(tmp_path / 'b', [tree[0], fig('one', spoken=None), fig('two', 140, S='P', alt=None, spoken=None)], lambda at: {**to(two='H2')(at), 'alt': [{'obj': at['one'], 'alt': 'New words'}]})
    assert 'taken away' not in md
    assert 'link object' not in md
    md = report(tmp_path / 'd', [tree[0], link('12', 'link object'), link('13', 'link object', 140, 2), link('drawn arrow', 'link object', 180, 3)], lambda at: {})
    assert ('Links That Say Their Printed Text Again (2)' in md and 'It was taken away, so the printed text is read: PDF 1–2. A link without printed text keeps it.' in md)
    md = report(tmp_path / 'c', [tree[0], fig('one', S='Figure')],lambda at: {'rolemap': {'Figure': 'P'}})
    assert '1 tag that is text now was a figure with a text of its own' in md and '"Old words" (PDF 1).' in md
