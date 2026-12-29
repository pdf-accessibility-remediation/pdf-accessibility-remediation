"""A link that says only a Creative Commons address takes the licence's name as its page prints it (lib/licencelinks.py, apply.py licence_name): only the
exact address, only printed words, and never where the page names another licence. Made-up pages."""

import ast, collections, os, re, unicodedata

import pikepdf
import pytest

import hyphenpdf
from lib import licencelinks as L, linkalts
from test_hyphens import apply_verify, run
from test_link_names import add_links, contents, find, read, web

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ND, SA = ('https://creativecommons.org/licenses/by-nc-nd/4.0/', 'https://creativecommons.org/licenses/by-nc-sa/4.0/')
NAME = 'Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0)'
SAID = f'This edition is licensed under {NAME}, which means that it may be shared. For details, see {ND}.'


def name(text, uri=ND, others=(), page=None):
    return L.name(uri, text, [page if page is not None else text], others)


@pytest.mark.parametrize(
    'text',
    [
        SAID,
        SAID.replace(' ', ''),  # a page that draws no spaces
        SAID.replace('Attribution-NonCommercial', 'Attribution-\nNonCommercial').replace(
            '(CC BY-NC-ND 4.0)', '(CC\nBY-NC-ND 4.0)'
        ),
        SAID.replace('International', 'In-\nternational').replace('BY-NC-ND 4.0', 'BY-NC-ND\n4.0'),
        SAID.replace('Creative Commons', 'Creative\nCommons'),
        SAID + ' ' + SAID,
    ],
)
def test_the_name_is_found_however_the_page_breaks_it(text):
    assert name(text) == NAME and L.says(NAME, ND) and not L.says(NAME, SA)


def test_only_printed_words_are_said():
    assert name(SAID.replace('Creative Commons ', '')) == NAME.removeprefix('Creative Commons ')
    assert name(SAID.replace('International', 'International License')) == NAME.replace(
        'International', 'International License'
    )
    assert name(SAID.replace('International', 'International Licence')) == NAME.replace(
        'International', 'International Licence'
    )
    assert (
        name(SAID.replace('NoDerivatives', 'ShareAlike').replace('NC-ND', 'NC-SA').replace('nc-nd', 'nc-sa'), SA)
        == 'Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)'
    )


@pytest.mark.parametrize(
    'uri',
    [
        ND[:-1],
        ND + 'legalcode',
        ND + 'deed.en',
        ND.replace('https', 'http'),
        ND.replace('//', '//www.'),
        ND.replace('4.0', '3.0'),
        ND.upper(),
        ND + '?a=1',
        SA,
        'https://creativecommons.org/publicdomain/zero/1.0/',
        'https://example.org/licenses/by-nc-nd/4.0/',
        '',
        None,
    ],
)
def test_another_address_is_left_alone(uri):
    assert name(SAID, uri) is None


@pytest.mark.parametrize(
    'more',
    [
        'Photographs are CC BY 2.0.',
        'The maps are CC0.',
        'Chapter 2 is Attribution-ShareAlike 4.0.',
        'See creativecommons.org/licenses/by-sa/4.0/.',
        'CC BY-NC-ND 3.0',
        'A public domain dedication covers the data.',
        'CC-BY images',
        'Creative Commons Attribution 4.0 International (CC BY 4.0)',
    ],
)
def test_a_page_that_names_another_licence_is_left_alone(more):
    assert name(SAID + ' ' + more) is None and name(SAID, page=SAID + ' ' + more) is None


@pytest.mark.parametrize(
    'text',
    [
        f'For details, see {ND}.',
        SAID.replace('(CC BY-NC-ND 4.0)', ''),
        SAID.replace('NoDerivatives 4.0', 'NoDerivatives'),
        SAID.replace('(CC BY-NC-ND', '(CC BY-NC-SA'),
    ],
)
def test_a_name_that_is_missing_or_incomplete_is_not_made_up(text):
    assert name(text) is None


def test_the_name_has_to_stand_with_the_link_and_the_page_may_link_to_one_licence_only():
    assert name(f'For details, see {ND}.', page=SAID) is None  # the name is in another paragraph
    assert name(SAID, others=[SA]) is None and name(SAID, others=['https://example.org', ND]) == NAME


@pytest.mark.parametrize(
    'other',
    [
        SA.upper(),
        SA.replace('https://', ''),
        SA.replace('https:', ''),
        SA.replace('//', '//www.'),
        SA.replace('//', '//user@').replace('org/', 'org:443/'),
        'https://creativecommons.org',
        'mailto:info@creativecommons.org',
        'https://web.archive.org/web/2020/' + SA,
        'https://example.org/go?to=https%3A%2F%2Fcreativecommons.org%2Flicenses%2Fby-sa%2F4.0%2F',
        'https://creativecommons.org./licenses/by-sa/4.0/',
        'https://[broken/creativecommons.org',
        'https://example.org/go?to=https%253A%252F%252Fcreativecommons.org%252Flicenses%252Fby-sa%252F4.0%252F',
        'https://example.org/go?to=%25252Fcreativecommons.org',
        'https://example.org/go?to=%2525252525252Fa',
    ],
)  # encoded twice, three times, too often to read
def test_another_link_to_the_licence_site_in_any_form_leaves_the_link_alone(other):
    assert name(SAID, others=[other]) is None


@pytest.mark.parametrize(
    'other',
    [
        'https://notcreativecommons.org/a',
        'https://creativecommons.org.example.org/a',
        'https://example.org/creative-commons',
        'https://example.org/go?to=https%253A%252F%252Fexample.com%252Fa',
        'mailto:a@example.org',
        '',
        None,
    ],
)
def test_a_link_to_another_site_is_no_second_licence(other):
    assert name(SAID, others=[other]) == NAME


# ------------------------------------------------------------------ in the PDF
PIECES = [
    {'text': 'Licensed under Creative Commons Attribution-'},
    'NL',
    {'text': 'NonCommercial-NoDerivatives 4.0 International (CC'},
    'NL',
    {'text': 'BY-NC-ND 4.0). For details, see '},
    'NL',
    {'text': ND},
]


def book(tmp_path, alt=None, pieces=PIECES, over=3, to=ND):
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), pieces)
    add_links(src, [{'over': [over], 'to': web(to), 'alt': alt}])
    out, log, ver = apply_verify(tmp_path, src)
    assert (
        ver['index']['dangling'] == 0
        and not log['rejected']
        and ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
    )
    return *read(out), log, out, ver


@pytest.mark.parametrize('alt', [None, ND, 'link object'])
def test_the_link_and_its_tag_say_the_printed_name(tmp_path, alt):
    """Both, whether the tag had no alt text, the address, or the placeholder that name_links() would give the address."""
    _, alts, log, out, ver = book(tmp_path, alt)
    assert contents(out) == [NAME] and alts == [NAME]
    (row,) = log['link_descriptions']
    assert row['description'] == NAME and row['how'] == 'licence' and row['url'] == ND and 'why' not in row
    assert (
        not [x for x in log.get('links_named') or [] if x['from'] == 'address']
        and ver['structure']['links_url_only'] == []
    )
    with pikepdf.open(out) as pdf:
        assert str(pdf.pages[0].Annots[0].A.URI) == ND


@pytest.mark.parametrize('more', [1, 4])
def test_the_tag_that_holds_the_printed_address(tmp_path, more):
    """As in every book with such a link: the link's tag holds its area and the printed address, in one run or several, and both descriptions are that address."""
    cut = [ND[i * len(ND) // more : (i + 1) * len(ND) // more] for i in range(more)]
    over = list(range(3, 3 + more))
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), PIECES[:-1] + [{'text': t} for t in cut])
    add_links(src, [{'over': over, 'to': web(ND), 'alt': ND, 'says': ND, 'words': True}])
    assert read(src)[0][0][-1] == ['Link', 'area', *over] and contents(src) == [ND]
    out, log, ver = apply_verify(tmp_path, src)
    tag, alts = read(out)
    assert (
        contents(out) == [NAME]
        and alts == [NAME]
        and tag[0][-1] == ['Link', 'area', *over]
        and [x['how'] for x in log['link_descriptions']] == ['licence']
    )
    assert (
        ver['index']['dangling'] == 0
        and not log['rejected']
        and ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and ver['structure']['links_url_only'] == []
    )
    d = tmp_path / 'again'
    d.mkdir()
    again, _, _ = apply_verify(d, out)
    assert contents(again) == [NAME] and read(again)[1] == [NAME]


@pytest.mark.parametrize(
    'second, then', [('and shared. For details, see ', NAME), ('Other works are free. For details, see ', ND)]
)
def test_a_paragraph_that_the_tagger_cut_in_two(tmp_path, second, then):
    """The name stands in the tag before: one sentence that goes on, or a paragraph of its own, which says nothing about this link."""
    pieces = [
        {'text': 'Licensed under Creative Commons Attribution-'},
        'NL',
        {'text': 'NonCommercial-NoDerivatives 4.0 International (CC'},
        'NL',
        {'text': 'BY-NC-ND 4.0), so that it may be read'},
        'NL',
        {'text': second, 'parent': 'Q'},
        'NL',
        {'text': ND, 'parent': 'Q'},
    ]
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), pieces, parents={'Q': {'S': 'P'}})
    add_links(src, [{'over': [4], 'into': (1,), 'to': web(ND), 'alt': None}])
    out, _log, _ver = apply_verify(tmp_path, src)
    assert contents(out) == [then]


@pytest.mark.parametrize(
    'first, second, then',
    [
        ('NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND', '4.0). For details, see ', NAME),
        ('NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0).', '1) For details, see ', ND),
    ],
)
def test_a_paragraph_cut_inside_the_bracket(tmp_path, first, second, then):
    """A list number has a closing bracket too, but nothing before it opened one."""
    pieces = [
        {'text': 'Licensed under Creative Commons Attribution-'},
        'NL',
        {'text': first},
        'NL',
        {'text': second, 'parent': 'Q'},
        'NL',
        {'text': ND, 'parent': 'Q'},
    ]
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), pieces, parents={'Q': {'S': 'P'}})
    add_links(src, [{'over': [3], 'into': (1,), 'to': web(ND), 'alt': None}])
    out, _log, _ver = apply_verify(tmp_path, src)
    assert contents(out) == [then]


def test_a_link_with_a_name_of_its_own_keeps_it(tmp_path):
    _, alts, log, out, _ = book(tmp_path, 'The licence of this book')
    assert (
        alts == ['The licence of this book']
        and contents(out) == [ND]
        and not any(x.get('how') for x in log['link_descriptions'])
    )


@pytest.mark.parametrize(
    'said, then', [(NAME, NAME), ('A line of another entry', ND), (NAME.replace('NoDerivatives', 'ShareAlike'), ND)]
)
def test_the_placeholder_step_never_puts_the_address_back(said, then):
    """name_links() by itself, on a link whose words were hidden after it got the licence's name: the name of this very licence stays."""
    pdf = pikepdf.new()
    page = pdf.add_blank_page()
    N = pikepdf.Name
    area = pdf.make_indirect(
        pikepdf.Dictionary(
            Subtype=N.Link, Contents=pikepdf.String(said), A=pikepdf.Dictionary(S=N.URI, URI=pikepdf.String(ND))
        )
    )
    page.obj.Annots = pikepdf.Array([area])
    tag = pdf.make_indirect(
        pikepdf.Dictionary(
            S=N.Link, Alt=pikepdf.String('link object'), K=pikepdf.Array([pikepdf.Dictionary(Type=N.OBJR, Obj=area)])
        )
    )
    ns = {
        'collections': collections,
        're': re,
        'pikepdf': pikepdf,
        'unicodedata': unicodedata,
        'licencelinks': L,
        'log': {},
        'pages': list(pdf.pages),
        'live_types': lambda: str,
        'all_elems': lambda: [(tag, None)],
        'NAMED_LINKS': {},
        'SENTENCE_OF': {},
        'ENTRY_OF': {},
        'eff_pg': {},
        'parent_of': {},
        'labels': {},
        'S': lambda e: str(e.S)[1:],
        'kids': lambda e: list(e.get('/K', [])),
        'is_elem': lambda k: '/S' in k,
        'is_placeholder': linkalts.placeholder,
        'names_a_link': linkalts.names,
        'is_objr': lambda k: str(k.get('/Type')) == '/OBJR',
        'ok': lambda *a: None,
        'dest_page': lambda a: None,
    }
    with open(os.path.join(PIPE, 'apply.py'), encoding='utf-8') as f:
        body = ast.parse(f.read()).body
    exec(
        compile(
            ast.Module(
                [
                    n
                    for n in body
                    if isinstance(n, ast.FunctionDef)
                    and n.name in ('name_links', 'link_target', 'own_entry', 'is_placeholder', 'names_a_link')
                ],
                [],
            ),
            'apply.py',
            'exec',
        ),
        ns,
    )
    ns['name_links']()
    assert str(area.Contents) == str(tag.Alt) == then


def test_a_second_run_changes_nothing(tmp_path):
    _, alts, _log, out, _ = book(tmp_path)
    d = tmp_path / 'again'
    d.mkdir()
    again, log2, _ = apply_verify(d, out)
    assert (
        contents(again) == [NAME]
        and read(again)[1] == alts == [NAME]
        and log2['link_descriptions'][0]['description'] == NAME
    )


def test_the_report_says_where_the_name_comes_from(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'src.pdf'), PIECES)
    add_links(src, [{'over': [3], 'to': web(ND), 'alt': None}])
    R, A_ = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A_.mkdir()
    (R / 'workorder.json').write_text('{"notes_for_reviewer": "-"}')
    out = str(R / 'book.pdf')
    run('apply.py', src, R / 'workorder.json', out)
    run('verify.py', src, out)
    run('report.py', R, A_, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert (
        f'| PDF 1 | {ND} | {NAME} |' in md
        and "says the licence's name, as the page prints it" in md
        and 'still the URL' not in md
        and "a link's description is only its URL" not in md
    )


def test_the_tag_of_the_link_is_the_only_one_that_changes(tmp_path):
    _, _, _, out, _ = book(tmp_path)
    with pikepdf.open(out) as pdf:
        doc = pdf.Root.StructTreeRoot.K
        doc = doc[0] if isinstance(doc, pikepdf.Array) else doc
        assert [str(e.Alt) for e in find(doc, 'Link')] == [NAME] and not [e for e in find(doc, 'P') if '/Alt' in e]
