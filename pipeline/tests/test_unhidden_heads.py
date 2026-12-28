"""#227: a running head that a hiding rule names and could not hide is no heading (lib/unhiddenheads.py, apply.py's op_unhidden_heads). Made-up books only."""
import dataclasses

import pikepdf
import pytest

from lib import auditrows, headcover, unhiddenheads
from test_band_rules import apply, book
from test_band_whole_lines import report

RULE = {'label': 'running head, chapter', 'regex': r'\d* ?Harbor Days ?\d*', 'pages': [2, 8], 'band': 'any', 'type': 'Pagination', 'subtype': 'Header'}
HEAD = unhiddenheads.Line('head', 4, 'Harbor Days', 2)
LEVELS = [('book', 1), ('chapter', 2), ('section', 3), ('head', 2), ('next', 4)]


def found(line=HEAD, rule=RULE, missed=(1,), sure=('head',), levels=LEVELS):
    return [(x.tag, n) for x, n in unhiddenheads.find([line], [rule], missed, lambda _lines: set(sure), levels)]


# ------------------------------------------------------------------ which lines
def test_a_running_head_that_its_rule_could_not_hide():
    assert found() == [('head', 1)]


@pytest.mark.parametrize('change', [
    {'line': dataclasses.replace(HEAD, page=1)},                             # the chapter's own title, on a page the rule leaves out
    {'line': dataclasses.replace(HEAD, text='Harbor Days and Nights')},      # the rule takes a part of it only
    {'line': dataclasses.replace(HEAD, decided=True)},
    {'line': dataclasses.replace(HEAD, level=0)},
    {'missed': ()},                                                          # the rule hid its lines
    {'missed': (2,)},
    {'sure': ()},                                                            # "unclear", or no running head at all
    {'rule': {**RULE, 'type': 'Layout'}},
    {'rule': {**RULE, 'subtype': 'Watermark'}},
    {'rule': {**RULE, 'regex': '.*'}},                                       # takes any line, so it names none
    {'rule': {**RULE, 'regex': '[-A-Z0-9 ]+'}, 'line': dataclasses.replace(HEAD, text='HARBOR DAYS')},      # any line in capitals
    {'levels': [('book', 1), ('head', 2), ('next', 3)]},                     # the next heading needs it
], ids=['another page', 'part of the words', 'decided by name', 'no heading', 'hidden', 'another rule', 'not likely', 'no page furniture', 'a watermark', 'any line', 'any capitals', 'needed'])
def test_what_stays_a_heading(change):
    assert found(**change) == []


@pytest.mark.parametrize('levels, out', [
    ([('head', 1), ('next', 2)], []),
    ([('book', 1), ('head', 1), ('next', 2)], [('head', 1)]),
], ids=['the only H1', 'one of two'])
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
def scanned(tmp_path, heading='H2', producer='OCR engine'):
    """Eight pages. The chapter's title is on PDF 1. The other pages have the running head and their number, one run for each word, as OCR draws them; the
    tagger made the one on PDF 4 a heading. Returns the path and that heading's object."""
    pages, tree = [], []
    for page in range(1, 9):
        body = [(j + 10, f'Body text number {j} of the page, long enough to read.', 72, 600 - 60 * j, None) for j in range(6)]
        if page == 1:
            pages.append([(0, 'Harbor Days', 72, 700, {'_size': 24}), *body])
            tree += [('H1', 1, [0])]
        else:
            pages.append([(0, 'Harbor', 72, 760, None), (1, 'Days', 110, 760, None), (2, str(page + 10), 500, 760, None), *body])
            tree += [(heading if page == 4 else 'P', page, [0, 1]), ('P', page, [2])]
        tree += [('P', page, [j + 10]) for j in range(6)]
        if page == 2:
            tree[-1] = ('H2', page, [15])
    path = book(str(tmp_path / 'scan.pdf'), pages, tree)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.docinfo['/Producer'] = producer
        pdf.save(path)
    with pikepdf.open(path) as pdf:
        tag = next(k for k in pdf.Root.StructTreeRoot.K[0].K if str(k.S) == f'/{heading}' and k.Pg.objgen == pdf.pages[3].obj.objgen)
        return path, f'{tag.objgen[0]} {tag.objgen[1]}'


def type_of(out):
    """The type of the running head's tag on PDF 4: the first tag of that page."""
    with pikepdf.open(out) as pdf:
        return next(str(k.S) for k in pdf.Root.StructTreeRoot.K[0].K if k.Pg.objgen == pdf.pages[3].obj.objgen)


def test_the_running_head_becomes_text_and_stays_listed(tmp_path, monkeypatch):
    path, obj = scanned(tmp_path)
    log, out = apply(tmp_path, path, [RULE], monkeypatch)
    assert log['made_text'] == [{'obj': obj, 'page': 4, 'text': 'Harbor Days', 'was': 'H2', 'how': 'running_head', 'rule': 1}]
    assert type_of(out) == '/P'
    assert [d['rule'] for d in log['deferred'] if 'was not hidden' in d['what']] == [1]
    assert not log['failed']


@pytest.mark.parametrize('more', [
    lambda obj: {'headings_kept': [obj]},
    lambda obj: {'retype': [{'obj': obj, 'type': 'H3'}]},
], ids=['kept', 'given a level'])
def test_a_heading_that_the_order_names_stays(tmp_path, monkeypatch, more):
    path, obj = scanned(tmp_path)
    log, out = apply(tmp_path, path, [RULE], monkeypatch, **more(obj))
    assert 'made_text' not in log
    assert type_of(out) in ('/H2', '/H3')


@pytest.mark.parametrize('rule, producer', [
    ({**RULE, 'pages': [5, 8]}, 'OCR engine'),
    (RULE, 'A typesetting program'),                 # the audit marks running heads on a scan only
], ids=['no rule for its page', 'no scan'])
def test_a_heading_without_a_rule_or_a_mark_stays(tmp_path, monkeypatch, rule, producer):
    path, obj = scanned(tmp_path, producer=producer)
    log, out = apply(tmp_path, path, [rule], monkeypatch)
    assert 'made_text' not in log
    assert type_of(out) == '/H2'


# ------------------------------------------------------------------ what review.md says
HEADING = {'obj': '7 0', 'style': 'H2', 'level': 'H2', 'page': 2, 'text': 'Harbor Days', 'running_head': 'likely'}
DIGEST = {'headings': [HEADING]}
ORDER = {'artifacts': {'text_rules': [RULE]}}
MISSED = {'deferred': [{'what': 'running head "chapter" was not hidden on PDF 2–8', 'why': 'nothing was hidden by this rule; check its pattern', 'rule': 1}]}
MADE = {'made_text': [{'obj': '7 0', 'page': 2, 'text': 'Harbor Days', 'was': 'H2', 'how': 'running_head', 'rule': 1}]}


@pytest.mark.parametrize('log, still', [({}, False), (MISSED, True), ({**MISSED, **MADE}, False)], ids=['hidden', 'not hidden', 'made text'])
def test_a_rule_that_hid_nothing_names_no_heading(log, still):
    assert headcover.still_open(DIGEST, ORDER, [], log) == ({'7 0'} if still else set())
    assert auditrows.still_heading(HEADING, ORDER, log) is still


def test_the_report_names_the_line_and_the_reason(tmp_path):
    text, record = report(tmp_path, [RULE], {**MISSED, **MADE}, digest=DIGEST, run={'headings_left': []})
    assert '| PDF 2 | Harbor Days | H2 | a running head: rule 1 names it but could not hide it, so it is still read aloud |' in text
    assert headcover.LEFT not in text
    assert record['apply']['made_text'] == MADE['made_text']
