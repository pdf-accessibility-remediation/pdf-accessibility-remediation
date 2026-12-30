"""test_link_alts.py: which alt texts on links go so that the printed words are read (lib/linkalts.py, #227), that the review page, a trial and the
finished PDF have one answer, and what happens to words under a link whose alt text stays after all. Made-up pages, no model.

    python -m pytest tests/test_link_alts.py -q
"""

import json
import os

import pikepdf
import pytest

import hyphenpdf
import test_table_kids as tk
from lib import langboxes, langreq
from lib import linkalts as L
from test_apply_trial import apply
from test_band_whole_lines import report
from test_heading_spoken import lang_rows
from test_hyphens import PIPE, apply_verify, run, spans
from test_licence_links import NAME, ND
from test_link_names import add_links, contents, page, web
from test_split_words import JAPA
from test_table_kids import E, case, elems

SITE = 'http://www.example.org/first/book.pdf#page=27'
SHORT = 'http://examplehost.org'
HYPHENED = 'https://www.exam-ple.org/File'
PLAIN = 'https://www.example.org/a'


# ------------------------------------------------------------------ the rule by itself
@pytest.mark.parametrize(
    'alt, said, to, why',
    [
        ('link object', 'Chapter One', (), 'placeholder'),
        (' Link  OBJECT\0', '12', (), 'placeholder'),
        ('1\0', 'Map of the World by Someone', (), 'number'),
        ('1\0', '2', (), 'number'),
        ('1 \0\0', 'Chapter 1', (), 'number'),
        ('7', 'The hall', (), 'number'),
        ('http\0', 'https: // www . example . org / 12', (), 'scheme'),
        ('WWW', 'www.example.org', (), 'scheme'),
        ('mailto:', 'someone@example.org', (), 'scheme'),
        (SITE, 'in Second Life: Progress. http:// www . example', {SITE}, 'address'),
        (SITE, 'Read all of it at www.example.org/first/book.pdf#page=27 today', {SITE}, 'address'),
        (SHORT, 'To begin, go to Examplehost . org. The main site', {SHORT}, 'address'),
        (SHORT, 'READY TO BEGIN? GO TO Example-\nhost', {SHORT}, 'address'),
        (SHORT, 'Read all about EXAMPLE\xad\nhost.org', {SHORT}, 'address'),
        (HYPHENED, 'Read about https://www.exam-ple.org/File', {HYPHENED}, 'address'),
        (
            HYPHENED,
            'Read about https://www.exam-\nple.org/File',
            {HYPHENED},
            'address',
        ),  # its own hyphen, at a line's end
        (HYPHENED, 'Read about https://www.exam-ple.org/Fi-\nle', {HYPHENED}, 'address'),
    ],
)
def test_a_producers_scrap_goes(alt, said, to, why):
    assert L.wrong(alt, said, to) == why and L.suspect(alt)


@pytest.mark.parametrize(
    'alt, said, to',
    [
        ('University Library', 'University Library - new window', ()),
        ('Figure 1', 'Figure 1, enlarged view', ()),
        ('figure 1.1\0', 'figure 1.12', ()),  # names
        ('Page 12', '12', ()),
        ('First chapter: the river', 'Chapter One', ()),
        ('The', 'The poets', ()),
        ('12\0', '12', ()),
        ('12', '(12)', ()),
        ('7', 'Chapter 7', ()),
        ('1.2', 'The hall', ()),  # numbers the link prints
        (SITE, 'here', {SITE}),
        (SITE, 'http:// www . example', {SITE}),
        ('www.example.org', 'www.example.org', {'www.example.org'}),  # nothing beside the address
        ('http://wiki.example.com/wiki/Words', 'All the words in this wiki', {'http://wiki.example.com/wiki/Words'}),
        ('https://www.mine.org', 'Welcome, readers: https://www.other.org', {'https://www.mine.org'}),  # two hosts
        ('https://www.mine.org', 'Welcome, readers: https://www.mineral.org', {'https://www.mine.org'}),
        ('http://www.lib.example.edu', 'Read about www . lib . other . edu here', {'http://www.lib.example.edu'}),
        (
            'https://www.example.org/new/page',
            'Some words https://www.example.org/old/page',
            {'https://www.example.org/new/page'},
        ),
        (SITE, 'Some words http://www.example.org', {SITE, 'https://example.net'}),
        (SITE, 'Some words http://www.example.org', {SITE, ''}),  # areas with two destinations
        (SITE, 'Some words http://www.example.org', ()),
        (SITE, 'Some words http://www.example.org', {SITE + '8'}),  # not where it leads
        (PLAIN, 'Read about https://www.exam-ple.org/a', {PLAIN}),
        (PLAIN, 'Read about https://www.exam- ple.org/a', {PLAIN}),  # another host: no line ends there
        (HYPHENED, 'Read about https://www.example.org/File', {HYPHENED}),
        (HYPHENED, 'Read about https://www.exam-ple.org/file', {HYPHENED}),  # and another path
        (SHORT, 'READY TO BEGIN? GO TO Example- host', {SHORT}),
        (SHORT, 'Read about my-examplehost.org', {SHORT}),
        (SHORT, 'Read about my-\nexamplehost.org', {SHORT}),
        (SHORT, 'Read about mail.examplehost.org', {SHORT}),
        (PLAIN, 'Read about https://www.example.org/a-\nand more', {PLAIN}),  # part of another address
        ('1\x01', 'The hall', ()),
        ('ht\0tp', 'The hall', ()),
        ('link\0object', 'The hall', ()),
        ('\0', 'The hall', ()),  # only NULs at the end are a producer's
        ('1\0', '', ()),
        ('link object', '. -', ()),
        (SITE, '', {SITE}),
    ],
)  # all that the link has
def test_every_other_alt_text_stays(alt, said, to):
    assert L.wrong(alt, said, to) == ''


# ------------------------------------------------------------------ in review.md and the record
def gone(page, alt='1', why='number'):
    return {'page': page, 'alt': alt, 'why': why}


def test_the_report_lists_every_alt_text_it_took_away_once_with_its_pages(tmp_path):
    """The same text on many links is one line. The pages are named once each, with the printed number where it differs."""
    rows = [
        gone(1),
        gone(1),
        gone(2),
        gone(3),
        gone(None),
        gone(3, 'http', 'scheme'),
        gone(None, 'https://example.org/a', 'address'),
    ]
    md, record = report(tmp_path, [], {'link_alts': rows}, checks={'label_says': {'1': 'iv', '2': 'v', '3': 'vi'}})
    part = md.split('Link Alt Texts Taken Away (7)')[1].split('###')[0]
    assert [line for line in part.splitlines() if line.startswith('- ')][:3] == [
        f'- "1" on 5 links: PDF 1–3 (printed iv–vi), and 1 whose page is not known. {L.REASONS["number"]}',
        f'- "https://example.org/a" on 1 link: the page is not known. {L.REASONS["address"]}',
        f'- "http" on 1 link: PDF 3 (printed vi). {L.REASONS["scheme"]}',
    ]
    assert record['apply']['link_alts'] == rows


def test_a_report_without_such_links_says_nothing(tmp_path):
    md, record = report(tmp_path, [], {})
    assert 'Link Alt Texts Taken Away' not in md and 'link_alts' not in record['apply']


def test_the_removed_alt_texts_ask_nothing_of_a_person(tmp_path):
    """The counts of what needs a person are the same with and without them."""
    counts = []
    for name, log in (('without', {}), ('with', {'link_alts': [gone(1), gone(2)]})):
        folder = tmp_path / name
        folder.mkdir()
        found = report(folder, [], log)[1]['glance']
        counts.append(
            {key: value for key, value in found.items() if key != 'sections'}
        )  # sections: the headings of review.md
    assert counts[0] and counts[0] == counts[1]


# ------------------------------------------------------------------ in a PDF: what is asked, and that both sides ask the same
def link(name, alt, y, *kids, on=1, **keys):
    return E('Link', name, *kids, at=(on, y, 72), Alt=alt, **keys)


def alts(pdf, _rolemap):
    return {str(e.T): str(e.Alt) if '/Alt' in e else None for e in elems(pdf.Root.StructTreeRoot) if '/T' in e}


def areas(path, to):
    """Give the named links areas with these destinations (None: a page of the book)."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for tag in elems(pdf.Root.StructTreeRoot):
            for uri in to.get(str(tag.get('/T', '')), ()):
                target = web(uri)(pdf) if uri else page(2)(pdf)
                area = pdf.make_indirect(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.Annot,
                        Subtype=pikepdf.Name.Link,
                        Rect=[72, 700, 200, 712],
                        Border=[0, 0, 0],
                        **target,
                    )
                )
                tag.K.append(pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=area, Pg=pdf.pages[0].obj))
                pdf.pages[0].obj.Annots = pikepdf.Array([*(pdf.pages[0].obj.get('/Annots') or []), area])
        pdf.save(path)


TREE = [
    link('University Library - new window', 'University Library', 100),
    link('Figure 1, enlarged view', 'Figure 1', 120),
    link('Map of the World', '1\0', 140),
    link('Words of its own www . example . org', 'http://www.example.org', 160),
    link('More words of it www . example . org', 'http://www.example.org', 180),
    link('Some words here www . example . org', 'http://www.example.org', 200),
    E('Link', 'with a picture', E('Figure', 'drawing', at=(1, 220, 72), Alt='12'), Alt='12\0'),
    E('Link', 'with a named picture', E('Figure', 'photograph', at=(1, 240, 72), Alt='The hall'), Alt='1\0'),
    E('Link', 'with a spoken word', E('Span', 'printed', at=(1, 260, 72), ActualText='1'), Alt='1\0'),
    link('Pages', 'link object', 280),
    link('Own spoken text', '1\0', 300, ActualText='Read this'),
]
TO = {
    'Words of its own www . example . org': ['http://www.example.org'],
    'More words of it www . example . org': ['http://www.example.org'] * 3,
    'Some words here www . example . org': ['http://www.example.org', None],
}
GOES = {
    'Map of the World',
    'Words of its own www . example . org',
    'More words of it www . example . org',
    'with a named picture',
    'Pages',
}


def test_the_complete_speech_and_every_area_are_compared(tmp_path, monkeypatch):
    real = tk.make

    def make(path, *args, **kw):
        at = real(path, *args, **kw)
        areas(path, TO)
        return at

    monkeypatch.setattr(tk, 'make', make)
    _, log, got = case(tmp_path, [E('P', 'intro', at=(1, 60, 72)), *TREE], {}, look=alts)
    names = {node['name'] for node in TREE}
    assert {name for name in names if got[name] is None} == GOES
    assert got['photograph'] == 'The hall' and got['drawing'] == '12'
    assert {x['why'] for x in log['link_alts']} == {'number', 'address'}
    # lib/langboxes.py asked about the same PDF: the same links, though a word inside a picture is still out of a language tag's reach
    with pikepdf.open(tmp_path / 'b.pdf') as pdf:
        owner = {i: str(e.T) for i, e in enumerate(pdf.Root.StructTreeRoot.ParentTree.Nums[1]) if '/T' in e}
    silent = {owner[mcid] for _page, mcid in langboxes.untaggable_runs(str(tmp_path / 'b.pdf'))}
    assert silent & names == names - GOES - {'with a picture', 'with a spoken word', 'with a named picture'}


@pytest.mark.parametrize('alt', ['1\0', 'link object'])
@pytest.mark.parametrize('how', ['direct', 'twice'])
def test_a_link_that_cannot_be_told_from_another_keeps_its_alt_text(tmp_path, how, alt):
    """A tag stored inside its parent has no number of its own, so all of them would share one answer; one in two places has two owners. The
    finished PDF agrees with the review page: the alt text is still there, without the publisher's NUL character at its end, and the words under
    it got no language tag."""
    src = str(tmp_path / 'b.pdf')
    tk.make(
        src,
        [
            E('P', 'intro', at=(1, 60, 72)),
            E('P', 'one', link('Map of the World', alt, 100)),
            E('P', 'two', link('The hall', alt, 140)),
        ],
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        if how == 'twice':
            doc.K[2].K.append(doc.K[1].K[0])
        else:
            doc.K[1].K = pikepdf.Array([pikepdf.Dictionary(dict(doc.K[1].K[0].items()))])
        pdf.save(src)
    assert set(langboxes.untaggable_runs(src)) == {(1, 1)}
    order = {'language_parts': lang_rows([[1, 1, 0, 2, 0], [1, 2, 0, 2, 0]], 'Map')}
    process, log = apply(
        src, order, str(tmp_path / 'out.pdf'), check=False
    )  # the check mode stops at a tag stored inside its parent
    assert process.returncode == 0 and not log['failed'], (process.stderr[-2000:], log['failed'])
    with pikepdf.open(tmp_path / 'out.pdf') as pdf:
        got = {
            str(tag.T): str(tag.Alt) if '/Alt' in tag else None
            for tag in elems(pdf.Root.StructTreeRoot)
            if '/T' in tag and tag.S == '/Link'
        }
    assert got == {'Map of the World': alt.rstrip('\0'), 'The hall': None}
    assert [x['mcid'] for x in log['language_parts']['refused_places']] == [1] and [
        x['mcid'] for x in log['language_parts']['spans']
    ] == [2]


@pytest.mark.parametrize('inside, stays', [('.', True), ('The hall', False)])
def test_an_alt_text_inside_the_link_is_heard_before_its_print(tmp_path, inside, stays):
    """A reader says the alt text of the part, not its print: a lone dot leaves the link nothing but "link object"."""
    tree = [
        E('P', 'intro', at=(1, 60, 72)),
        E('Link', 'whole', E('Span', 'printed', at=(1, 100, 72), Alt=inside), Alt='link object'),
    ]
    _, _log, got = case(tmp_path, tree, {}, look=alts)
    assert got['whole'] == ('link object' if stays else None) and got['printed'] == inside


def test_a_link_named_by_its_picture_is_listed_as_that(tmp_path):
    tree = [
        E('P', 'intro', at=(1, 60, 72)),
        E('Link', 'whole', E('Figure', 'picture', Alt='The hall'), Alt='link object'),
    ]
    _, log, got = case(tmp_path, tree, {}, look=alts)
    assert got == {'doc': None, 'intro': None, 'whole': None, 'picture': 'The hall'}
    assert [x['from'] for x in log['links_named']] == ['picture'] and 'link_placeholders' not in log


# ------------------------------------------------------------------ an alt text that stays after all
def lines(*texts):
    return [x for text in texts for x in (text if isinstance(text, dict) else {'text': text}, 'NL')]


LICENCE = [
    'Licensed under Creative Commons Attribution-',
    'NonCommercial-NoDerivatives 4.0 International (CC',
    'BY-NC-ND 4.0). For details, see ',
]
IN_THE_LINK = ['See the inaugu-', 'rated hall of poets.', JAPA, 'Koki']


def book(path, before, words, to, alt='http\0'):
    """A page with a link over these lines, whose alt text is a producer's scrap."""
    src = hyphenpdf.build(str(path), lines(*before, *words))
    over = list(range(len(before), len(before) + len(words)))
    add_links(src, [{'over': over, 'to': web(to), 'alt': alt, 'words': True}])
    return src


HALL = 'https://example.org/hall'


def four_kinds(path, alt='http\0'):
    """In the link: a word broken at a line's end, one drawn in two pieces, a foreign word in a line, and one that is a whole line."""
    return book(path, ['Before the link.'], IN_THE_LINK, HALL, alt)


FOREIGN = {'language_parts': lang_rows([[1, 2, 14, 18, 0], [1, 4, 0, 3, 0]], 'poets')}
AS_IF_NAMED_LATER = '''
import runpy, sys
from lib import linkalts
real, asked = linkalts.why_it_goes, set()
def why_it_goes(link, page, reader):
    """The second time, as if a step had changed the link since."""
    again = link.objgen in asked
    asked.add(link.objgen)
    return '' if again else real(link, page, reader)
linkalts.why_it_goes = why_it_goes
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
'''


def languages(path):
    with pikepdf.open(path) as pdf:
        return sorted(
            str(o.Lang)
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Span' and '/Lang' in o
        )


def link_alt(path):
    with pikepdf.open(path) as pdf:
        return [str(tag.Alt) if '/Alt' in tag else None for tag in elems(pdf.Root.StructTreeRoot) if tag.S == '/Link']


@pytest.mark.parametrize(
    'alt, taken',
    [
        ('http\0', {'link_alts': [{'page': 1, 'alt': 'http', 'why': 'scheme'}]}),
        ('link object', {'link_placeholders': {'count': 1, 'pages': [1]}}),
    ],
)
def test_the_words_of_a_link_whose_alt_text_goes_get_their_tags(tmp_path, alt, taken):
    src = four_kinds(tmp_path / 'b.pdf', alt)
    out, log, ver = apply_verify(tmp_path, src, FOREIGN)
    assert (
        sorted(s[0] for s in spans(out)) == ['Japanese', 'inaugurated']
        and languages(out) == ['ja-Latn'] * 2
        and link_alt(out) == [None]
    )
    assert {key: log[key] for key in ('link_alts', 'link_placeholders') if key in log} == taken
    assert langboxes.untaggable_runs(src) == {} and not ver['hyphens'].get('problems')


@pytest.mark.parametrize(
    'address, words, goes',
    [
        (PLAIN, ['Read about https://www.exam-ple.org/a'], False),
        ('https://www.example.org/File', ['Read about https://www.example.org/file'], False),
        (PLAIN, ['Read about https://www.example.org/a'], True),
        (PLAIN, ['Read about https://www.exam-', 'ple.org/a'], True),
        (PLAIN, [{'texts': ['Read about https://www.exam-', 'NL', 'ple.org/a']}], True),
    ],
    ids=['another host', 'another path', 'the address', 'broken at a line end', 'broken inside one run'],
)
def test_an_address_counts_as_printed_only_when_it_is_the_same_one(tmp_path, address, words, goes):
    """A hyphen may be the page's own only where its line really ends. The review page's side says the same as the finished PDF."""
    src = book(tmp_path / 'b.pdf', ['Before the link.'], words, address, address)
    assert (langboxes.untaggable_runs(src) == {}) is goes
    out, log, ver = apply_verify(tmp_path, src, {})
    assert (
        link_alt(out) == [None if goes else address]
        and [x['why'] for x in log.get('link_alts', [])] == ['address'] * goes
    )
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == []


def nothing_under_the_link(out, log, trial, foreign):
    """The alt text stayed, so no word under it has a tag, and the log and the trial say why and count none."""
    assert 'link_alts' not in log and 'link_placeholders' not in log and spans(out) == [] and languages(out) == []
    assert [key for key in {**log['applied'], **trial['applied']} if key.startswith('language: ')] == []
    lang = log['language_parts']
    assert not lang['spans'] and sorted((x['mcid'], x['why']) for x in lang['refused_places']) == [
        (mcid, langreq.SPOKEN_WHY) for mcid in foreign
    ]
    assert trial['trial'] == 'lang' and trial['language_parts'] == lang


def test_nothing_is_written_under_a_link_that_gets_another_name(tmp_path):
    """The search and the plans count on the alt text to go, then the link gets the licence's printed name, which is read instead of its words."""
    src = book(tmp_path / 'b.pdf', LICENCE, [ND[:28], ND[28:]], ND)
    assert langboxes.untaggable_runs(src) == {}  # before the run nothing says so
    order = {'language_parts': lang_rows([[1, 3, 0, 27, 0], [1, 4, 0, 7, 0]], 'licenses')}
    out, log, _ver = apply_verify(tmp_path, src, order)
    assert contents(out) == [NAME]
    process, trial = apply(src, order, str(tmp_path / 'trial.pdf'), trial='lang')
    assert process.returncode == 0, process.stderr[-2000:]
    nothing_under_the_link(out, log, trial, [3, 4])
    after = langboxes.untaggable_runs(out)  # and the finished PDF says the same
    assert set(after) == {(1, 3), (1, 4)} and {why for why, _heading in after.values()} == {langreq.SPOKEN_WHY}


@pytest.mark.parametrize('alt, stays', [('http\0', 'http'), ('link object', HALL)])
def test_everything_planned_under_an_alt_text_that_stays_is_taken_back(tmp_path, alt, stays):
    """Words joined at a line's end and inside a line, a language tag on part of a line and one on a whole line, which is written early. A link that
    still says "link object" at the end is named by where it leads (name_links)."""
    src, order, logs = four_kinds(tmp_path / 'b.pdf', alt), tmp_path / 'wo.json', {}
    order.write_text(json.dumps(FOREIGN))
    (tmp_path / 'named_later.py').write_text(AS_IF_NAMED_LATER)
    for name, more in (('out', []), ('trial', ['--trial=lang'])):
        out = str(tmp_path / f'{name}.pdf')
        run(
            tmp_path / 'named_later.py',
            os.path.join(PIPE, 'apply.py'),
            src,
            order,
            out,
            *more,
            env={'PYTHONPATH': PIPE},
        )
        logs[name] = json.loads((tmp_path / f'{name}.pdf.log.json').read_text())
    out, log = str(tmp_path / 'out.pdf'), logs['out']
    assert (
        not log['failed']
        and not log['hyphens'].get('joined')
        and not log['split_words'].get('joined')
        and link_alt(out) == [stays]
    )
    nothing_under_the_link(out, log, logs['trial'], [2, 4])
    assert log['hyphens']['refused'] == {langreq.SPOKEN_WHY: 1} == log['split_words']['refused']
    run('verify.py', src, out)
    ver = json.loads((tmp_path / 'out.pdf.verify.json').read_text())
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and ver['index']['dangling'] == 0
