"""#227: a running head that a hiding rule names and could not hide is no heading (lib/unhiddenheads.py, apply.py's op_unhidden_heads). Made-up books only."""

import dataclasses

import pikepdf
import pytest

from lib import apply_hiding, auditrows, headcover, unhiddenheads
from test_band_rules import apply, book
from test_band_whole_lines import report

# It leaves out the page number that stands on the same line, so the line isn't its own and stays (with it: tests/test_ocr_split_heads.py).
RULE = {
    'label': 'running head, chapter',
    'regex': 'Harbor Days',
    'pages': [2, 8],
    'band': 'any',
    'type': 'Pagination',
    'subtype': 'Header',
}
HEAD = unhiddenheads.Line('head', 4, 'Harbor Days', 2)
LEVELS = [('book', 1), ('chapter', 2), ('section', 3), ('head', 2), ('next', 4)]


def found(line=HEAD, rule=RULE, missed=(1,), sure=('head',), levels=LEVELS):
    return [(x.tag, n) for x, n in unhiddenheads.find([line], [rule], missed, lambda _lines: set(sure), levels)]


# ------------------------------------------------------------------ which lines
def test_a_running_head_that_its_rule_could_not_hide():
    assert found() == [('head', 1)]


@pytest.mark.parametrize(
    'change',
    [
        {'line': dataclasses.replace(HEAD, page=1)},  # the chapter's own title, on a page the rule leaves out
        {'line': dataclasses.replace(HEAD, text='Harbor Days and Nights')},  # the rule takes a part of it only
        {'line': dataclasses.replace(HEAD, decided=True)},
        {'line': dataclasses.replace(HEAD, level=0)},
        {'missed': ()},  # the rule hid its lines
        {'missed': (2,)},
        {'sure': ()},  # "unclear", or no running head at all
        {'rule': {**RULE, 'type': 'Layout'}},
        {'rule': {**RULE, 'subtype': 'Watermark'}},
        {'rule': {**RULE, 'regex': '.*'}},  # takes any line, so it names none
        {
            'rule': {**RULE, 'regex': '[-A-Z0-9 ]+'},
            'line': dataclasses.replace(HEAD, text='HARBOR DAYS'),
        },  # any line in capitals
        {'levels': [('book', 1), ('head', 2), ('next', 3)]},  # the next heading needs it
    ],
    ids=[
        'another page',
        'part of the words',
        'decided by name',
        'no heading',
        'hidden',
        'another rule',
        'not likely',
        'no page furniture',
        'a watermark',
        'any line',
        'any capitals',
        'needed',
    ],
)
def test_what_stays_a_heading(change):
    assert found(**change) == []


@pytest.mark.parametrize(
    'levels, out',
    [
        ([('head', 1), ('next', 2)], []),
        ([('book', 1), ('head', 1), ('next', 2)], [('head', 1)]),
    ],
    ids=['the only H1', 'one of two'],
)
def test_the_only_h1_of_the_book_stays(levels, out):
    assert found(line=dataclasses.replace(HEAD, level=1), levels=levels) == out


def test_of_two_h1s_that_are_running_heads_one_stays():
    lines = [dataclasses.replace(HEAD, tag=tag, level=1) for tag in ('a', 'b')]
    out = unhiddenheads.find(lines, [RULE], [1], lambda _lines: {'a', 'b'}, [('a', 1), ('b', 1)])
    assert [line.tag for line, _n in out] == ['a']


def test_the_pages_are_read_only_when_a_line_needs_it():
    def never(_lines):
        raise AssertionError('asked')

    assert unhiddenheads.find([dataclasses.replace(HEAD, page=1)], [RULE], [1], never, LEVELS) == []


# ------------------------------------------------------------------ apply.py
def scanned(tmp_path, heading='H2', producer='OCR engine', own_line=None, number_style=None, rolemap=None):
    """Eight pages. The chapter's title is on PDF 1. The other pages have the running head and their number, one run for each word, as OCR draws them; the
    tagger made the one on PDF 4 a heading. Returns the path and that heading's object.
    own_line: (size, y) of a heading on PDF 4 with the same words, below the running head, which is a paragraph then. number_style: the style, an H1, of the
    title on PDF 1, with an H2 after it."""
    pages, tree = [], []
    rolemap = {**(rolemap or {}), **({number_style: 'H1'} if number_style else {})}
    for page in range(1, 9):
        body = [
            (j + 10, f'Body text number {j} of the page, long enough to read.', 72, 600 - 60 * j, None)
            for j in range(6)
        ]
        if page == 1:
            pages.append([(0, 'Harbor Days', 72, 700, {'_size': 24}), *body])
            tree += [(number_style or 'H1', 1, [0])]
        else:
            pages.append(
                [(0, 'Harbor', 72, 760, None), (1, 'Days', 110, 760, None), (2, str(page + 10), 500, 760, None), *body]
            )
            tree += [(heading if page == 4 and not own_line else 'P', page, [0, 1]), ('P', page, [2])]
        if page == 4 and own_line:
            size, y = own_line
            pages[-1] += [(3, 'Harbor', 72, y, {'_size': size}), (4, 'Days', 72 + 3.8 * size, y, {'_size': size})]
            tree.append((heading, page, [3, 4]))
        tree += [('P', page, [j + 10]) for j in range(6)]
        if page == 1 and number_style:
            tree[-6] = ('H2', page, [10])
        if page == 2:
            tree[-1] = ('H2', page, [15])
    path = book(str(tmp_path / 'scan.pdf'), pages, tree, rolemap=rolemap or None)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.docinfo['/Producer'] = producer
        pdf.save(path)
    with pikepdf.open(path) as pdf:
        tag = next(
            k
            for k in pdf.Root.StructTreeRoot.K[0].K
            if str(k.S) == f'/{heading}' and k.Pg.objgen == pdf.pages[3].obj.objgen
        )
        return path, f'{tag.objgen[0]} {tag.objgen[1]}'


def type_of(out):
    """The type of the running head's tag on PDF 4: the first tag of that page."""
    with pikepdf.open(out) as pdf:
        return next(str(k.S) for k in pdf.Root.StructTreeRoot.K[0].K if k.Pg.objgen == pdf.pages[3].obj.objgen)


def test_the_running_head_becomes_text_and_stays_listed(tmp_path, monkeypatch):
    path, obj = scanned(tmp_path)
    log, out = apply(tmp_path, path, [RULE], monkeypatch)
    assert log['made_text'] == [
        {'obj': obj, 'page': 4, 'text': 'Harbor Days', 'was': 'H2', 'how': 'running_head', 'rule': 1}
    ]
    assert type_of(out) == '/P'
    assert [d['rule'] for d in log['deferred'] if 'was not hidden' in d['what']] == [1]
    assert not log['failed']


def test_a_rule_that_nobody_has_to_check_still_names_the_running_head(tmp_path, monkeypatch):
    """A rule whose lines were decoration already hid nothing either, so a heading that it names and that is read becomes text the same way."""
    path, obj = scanned(tmp_path)
    monkeypatch.setattr(apply_hiding, '_already_hidden', lambda *_: True)
    log, out = apply(tmp_path, path, [RULE], monkeypatch)
    assert [x['rule'] for x in log['rules_already_hidden']] == [1]
    assert not [d for d in log['deferred'] if 'was not hidden' in d['what']]
    assert [(x['obj'], x['how'], x['rule']) for x in log['made_text']] == [(obj, 'running_head', 1)]
    assert type_of(out) == '/P' and not log['failed']


@pytest.mark.parametrize(
    'more',
    [
        lambda obj: {'headings_kept': [obj]},
        lambda obj: {'retype': [{'obj': obj, 'type': 'H3'}]},
    ],
    ids=['kept', 'given a level'],
)
def test_a_heading_that_the_order_names_stays(tmp_path, monkeypatch, more):
    path, obj = scanned(tmp_path)
    log, out = apply(tmp_path, path, [RULE], monkeypatch, **more(obj))
    assert 'made_text' not in log
    assert type_of(out) in ('/H2', '/H3')


@pytest.mark.parametrize(
    'rule, producer',
    [
        ({**RULE, 'pages': [5, 8]}, 'OCR engine'),
        (RULE, 'A typesetting program'),  # the audit marks running heads on a scan only
    ],
    ids=['no rule for its page', 'no scan'],
)
def test_a_heading_without_a_rule_or_a_mark_stays(tmp_path, monkeypatch, rule, producer):
    path, obj = scanned(tmp_path, producer=producer)
    log, out = apply(tmp_path, path, [rule], monkeypatch)
    assert 'made_text' not in log
    assert type_of(out) == '/H2'


def types_on(out, page):
    """The types of the tags of a page, in the order they are read."""
    with pikepdf.open(out) as pdf:
        return [str(k.S)[1:] for k in pdf.Root.StructTreeRoot.K[0].K if k.Pg.objgen == pdf.pages[page - 1].obj.objgen]


@pytest.mark.parametrize('size, y', [(24, 660), (10, 660)], ids=['a large title below it', 'as small, but below it'])
def test_a_heading_with_the_words_of_the_running_head_above_it_stays(tmp_path, monkeypatch, size, y):
    """The page's top line is the running head. The heading is another line with the same words."""
    path, _obj = scanned(tmp_path, own_line=(size, y))
    log, out = apply(tmp_path, path, [RULE], monkeypatch)
    assert 'made_text' not in log
    assert types_on(out, 4)[:3] == ['P', 'P', 'H2']
    assert [d['rule'] for d in log['deferred'] if 'was not hidden' in d['what']] == [1]
    assert not log['failed']


@pytest.mark.parametrize(
    'bands, band, out',
    [
        ({'top'}, 'top', [('head', 1)]),
        (set(), 'top', []),  # the line stands lower than the rule looks
        ({'top'}, 'bottom', []),
        (set(), 'any', [('head', 1)]),
        (set(), None, [('head', 1)]),
    ],
)
def test_a_rule_for_one_edge_of_the_page_names_only_lines_there(bands, band, out):
    assert found(line=dataclasses.replace(HEAD, bands=frozenset(bands)), rule={**RULE, 'band': band}) == out


@pytest.mark.parametrize(
    'merges_into, kind', [('H2', 'H1'), ('H3', 'P')], ids=['the other H1 is merged away', 'the merge is refused']
)
def test_the_last_h1_after_the_merges_stays(tmp_path, monkeypatch, merges_into, kind):
    """The chapter number on PDF 1 has a style of its own that is an H1. A rule folds it into the H2 after it, so the running head is the book's only H1."""
    path, _obj = scanned(tmp_path, heading='H1', number_style='ChapterNumber')
    log, out = apply(
        tmp_path,
        path,
        [RULE],
        monkeypatch,
        merges=[{'style': 'ChapterNumber', 'direction': 'next', 'with': [merges_into]}],
    )
    assert type_of(out) == f'/{kind}'
    assert [h['level'] for h in log['headings']].count(1) == 1
    assert len(log['rejected']) == (kind == 'P')
    assert ('made_text' in log) == (kind == 'P')
    assert [d['rule'] for d in log['deferred'] if 'was not hidden' in d['what']] == [1]
    assert not log['failed']


@pytest.mark.parametrize('rolemap', [None, {'P': 'P'}], ids=['no entry for P', 'an entry for P in the file'])
def test_a_new_level_for_every_paragraph_leaves_the_running_head_text(tmp_path, monkeypatch, rolemap):
    path, obj = scanned(tmp_path, rolemap=rolemap)
    log, out = apply(tmp_path, path, [RULE], monkeypatch, rolemap={'P': 'H3'})
    assert next(m['was'] for m in log['made_text'] if m['obj'] == obj) == 'H2'
    listed = [
        m['page'] for m in log['made_text']
    ]  # what review.md calls ordinary text; the other running heads would be H3s now
    with pikepdf.open(out) as pdf:
        assert '/P' not in (pdf.Root.StructTreeRoot.get('/RoleMap') or {})
    assert [page for page in range(1, 9) for kind in types_on(out, page) if kind == 'P'] == listed
    assert types_on(out, 4) == ['P'] + ['H3'] * 7  # the file's own paragraphs changed
    assert not log['failed']


# ------------------------------------------------------------------ what review.md says
HEADING = {'obj': '7 0', 'style': 'H2', 'level': 'H2', 'page': 2, 'text': 'Harbor Days', 'running_head': 'likely'}
DIGEST = {'headings': [HEADING]}
ORDER = {'artifacts': {'text_rules': [RULE]}}
MISSED = {
    'deferred': [
        {
            'what': 'running head "chapter" was not hidden on PDF 2–8',
            'why': 'nothing was hidden by this rule; check its pattern',
            'rule': 1,
        }
    ]
}
MADE = {'made_text': [{'obj': '7 0', 'page': 2, 'text': 'Harbor Days', 'was': 'H2', 'how': 'running_head', 'rule': 1}]}


@pytest.mark.parametrize(
    'log, still', [({}, False), (MISSED, True), ({**MISSED, **MADE}, False)], ids=['hidden', 'not hidden', 'made text']
)
def test_a_rule_that_hid_nothing_names_no_heading(log, still):
    assert headcover.still_open(DIGEST, ORDER, [], log) == ({'7 0'} if still else set())
    assert auditrows.still_heading(HEADING, ORDER, log) is still


def test_the_report_names_the_line_and_the_reason(tmp_path):
    text, record = report(tmp_path, [RULE], {**MISSED, **MADE}, digest=DIGEST, run={'headings_left': []})
    assert (
        '| PDF 2 | Harbor Days | H2 | a running head: rule 1 names it but could not hide it, so it is still read aloud |'
        in text
    )
    assert headcover.LEFT not in text
    assert record['apply']['made_text'] == MADE['made_text']
