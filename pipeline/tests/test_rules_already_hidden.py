"""A hiding rule for the whole page whose lines were decoration in the PDF already is no deferral: apply.py lists it under log['rules_already_hidden']
(lib/rulemisses.py, lib/apply_hiding.py). In any doubt it stays a deferral. Made-up pages only.

    python -m pytest tests/test_rules_already_hidden.py -q
"""

from types import SimpleNamespace

import pikepdf
import pytest

from lib import apply_hiding, auditrows, gaptext, headcover, rulemisses, unhiddenheads
from test_band_rules import BODY, apply, artifacts, book

NUM = {'label': 'page number', 'band': 'any', 'type': 'Pagination', 'subtype': 'Footer'}
HEAD = {'label': 'running head', 'band': 'any', 'type': 'Pagination', 'subtype': 'Header'}


def rule(regex, first, last=None, **more):
    return {**NUM, 'regex': regex, 'pages': [first, last or first], **more}


def art(text, x=290, y=30):
    return ('art', text, x, y, None)


def bare(text, x=290, y=30):
    """Text in no marked content."""
    return (None, text, x, y, None)


def run(mcid, text, x=290, y=30):
    return (mcid, text, x, y, None)


def made(tmp_path, *pages, untagged=()):
    """pages: the runs of each page beside its body text. Each marked run has a paragraph of its own, but for the MCIDs in untagged."""
    pages = [[*runs, BODY] for runs in pages]
    tree = [
        ('P', page, [r[0]])
        for page, runs in enumerate(pages, 1)
        for r in runs
        if isinstance(r[0], int) and r[0] not in untagged
    ]
    return book(str(tmp_path / 's.pdf'), pages, tree)


def result(log):
    """(the numbers of the rules listed as already hidden, those of the rules a person is asked to check)."""
    asked = [d for d in log['deferred'] if 'was not hidden' in d['what'] or 'were not hidden' in d['what']]
    listed = sorted(n for d in asked for n in d.get('rules') or [d['rule']])
    assert not log['failed']
    return [x['rule'] for x in log.get('rules_already_hidden') or []], listed


# ------------------------------------------------------------------ nothing left to hide
def test_a_number_that_was_decoration_already_is_no_deferral(tmp_path, monkeypatch):
    src = made(tmp_path, [art('12')])
    log, out = apply(tmp_path, src, [rule('12', 1)], monkeypatch)
    assert log['rules_already_hidden'] == [{'rule': 1, 'label': 'page number', 'pages': [1]}]
    assert result(log) == ([1], []) and artifacts(out) == 1


@pytest.mark.parametrize('pages, named', [([1, 3], [1, 2, 3]), ([1, 2, 3, 4], [1, 2, 3, 4])], ids=['range', 'list'])
def test_a_rule_for_several_pages(tmp_path, monkeypatch, pages, named):
    src = made(tmp_path, *([art(str(n))] for n in range(12, 16)))
    log, _ = apply(tmp_path, src, [rule(r'\d+', 1, pages=pages)], monkeypatch)
    assert log['rules_already_hidden'] == [{'rule': 1, 'label': 'page number', 'pages': named}]
    assert result(log) == ([1], [])


def test_other_words_on_its_page_are_no_copy(tmp_path, monkeypatch):
    """A running head beside the hidden number, and a number inside a sentence."""
    src = made(tmp_path, [art('12'), run(0, 'Harbor Days', 72), run(1, 'There were 12 boats.', 72, 500)])
    log, _ = apply(tmp_path, src, [rule('12', 1)], monkeypatch)
    assert result(log) == ([1], [])


# ------------------------------------------------------------------ something is still read
SPLIT = [run(0, '1', 290, 400), run(1, '2', 295.56, 400)]
COPIES = {
    'no tag owns it': ([run(0, '12', 290, 400)], (0,)),
    'in no marked content': ([bare('12', 290, 400)], ()),
    'in no marked content, beside other text': ([bare('12', 400, 600)], ()),
    'one line, two runs': (SPLIT, ()),
    'two runs, beside other text': ([run(0, '1', 400, 600), run(1, '2', 405.56, 600)], ()),
    'two runs, drawn from right to left': (SPLIT[::-1], ()),
    'one digit marked, one not': ([run(0, '1', 290, 400), bare('2', 295.56, 400)], ()),
    'wide apart': ([run(0, '1', 290, 400), run(1, '2', 300, 400)], ()),
    'the second digit is decoration': ([run(0, '1', 290, 400), art('2', 295.56, 400)], ()),
    'over the hidden number': ([bare('1')], ()),
    'right after the hidden number': ([bare('3', 302)], ()),
}


@pytest.mark.parametrize('copy, untagged', COPIES.values(), ids=COPIES)
def test_a_copy_that_is_read_keeps_the_deferral(tmp_path, monkeypatch, copy, untagged):
    src = made(tmp_path, [art('12'), *copy], untagged=untagged)
    log, _ = apply(tmp_path, src, [rule('12', 1)], monkeypatch)
    assert result(log) == ([], [1])


def test_a_copy_on_another_of_its_pages(tmp_path, monkeypatch):
    src = made(tmp_path, [art('12')], [art('13'), *SPLIT], [art('14')])
    log, _ = apply(tmp_path, src, [rule(r'1\d', 1, 3)], monkeypatch)
    assert result(log) == ([], [1])


@pytest.mark.parametrize('spaced', ['H a r b o r  D a y s', 'HarborDays', 'Harbor   Days'])
def test_a_copy_with_other_spaces(tmp_path, monkeypatch, spaced):
    """Its pattern takes the hidden line. The copy is in no marked content, so the step itself never sees it."""
    src = made(tmp_path, [art('Harbor Days', 72, 760), bare(spaced, 72, 400)])
    log, _ = apply(tmp_path, src, [rule('Harbor Days', 1, **HEAD)], monkeypatch)
    assert result(log) == ([], [1])


def test_a_part_of_the_head_is_still_read(tmp_path, monkeypatch):
    """The hidden words fit the rule without their number, which is read."""
    src = made(tmp_path, [art('Harbor Days', 72, 760), run(0, '12', 500, 760)])
    log, _ = apply(tmp_path, src, [rule(r'Harbor Days ?\d*', 1, **HEAD)], monkeypatch)
    assert result(log) == ([], [1])


def letters(text, x=100.0, top=700.0, mcid=None, tag=None, step=(6, 0)):
    """The letters of a text, each a step after the one before, as lib/plpages.py gives them."""
    return [
        {'text': c, 'x0': x + n * step[0], 'x1': x + n * step[0] + 6, 'top': top + n * step[1], 'size': 10}
        | {'bottom': top + n * step[1] + 10, 'mcid': mcid, 'mcs': None, 'tag': tag}
        for n, c in enumerate(text)
    ]


ONE_WAY = {
    'one run over two lines': ('Harbor Days', letters('Harbor', mcid=0) + letters('Days', top=712, mcid=0)),
    'spaces inside a run over two lines': ('12', letters('1 ', mcid=0) + letters('2', top=712, mcid=0)),
    'one letter under another, beside a line': (
        '12',
        letters('12', x=300, top=704, step=(0, 11)) + letters('Some words') + letters('of the text', top=715),
    ),
    'drawn out of order, beside other words': (
        '12',
        letters('2', x=306) + letters('Some words') + letters('1', x=300),
    ),
    'the first digit drawn twice, hidden once': (
        '12',
        letters('1') + letters('12', tag='Artifact'),
    ),
}


@pytest.mark.parametrize('regex, chars', ONE_WAY.values(), ids=ONE_WAY)
def test_every_way_to_find_a_copy(regex, chars):
    """Copies that only one of the ways to put a line together finds."""
    assert rulemisses.still_read(gaptext.rule_patterns(regex), [], chars, gaptext.gap_text)
    hidden = [{**c, 'tag': 'Artifact', 'mcid': None} for c in chars]
    assert not rulemisses.still_read(gaptext.rule_patterns(regex), [], hidden, gaptext.gap_text)


def test_a_line_with_a_raised_letter():
    """apply_bands.band_lines_of puts a letter in a line that hardly reaches it; the lines are asked about as it gives them."""
    line = {'text_chars': letters('1') + letters('2', x=106, top=691)}
    assert rulemisses.still_read(gaptext.rule_patterns('12'), [line], line['text_chars'], gaptext.gap_text)
    assert not rulemisses.still_read(gaptext.rule_patterns('12'), [], line['text_chars'], gaptext.gap_text)


@pytest.mark.parametrize(
    'refused',
    [
        {'why_left': {(0, (1, None, 0)): 'no element owns the run'}},
        {'guard': [{'page': 1, 'rule': 'page number', 'index': 1, 'text': '12', 'line': '12 boats'}]},
        {'text_rules_refused': [{'page': 1, 'rule': 'page number', 'index': 1, 'text': '12', 'why': 'a form'}]},
        {},
    ],
    ids=['left', 'on a line of the text', 'refused', 'none of them'],
)
def test_a_rule_that_matched_something_is_never_already_hidden(refused):
    """Even where no copy is found. What another rule matched says nothing about this one."""
    number = letters('12', tag='Artifact')
    line = {'top': 700, 'bot': 710, 'chars': number, 'text_chars': number}
    log = {'text_rules_refused': [{'index': 2}] + refused.get('text_rules_refused', [])}
    book_ = SimpleNamespace(PL=SimpleNamespace(pages=[SimpleNamespace(chars=number)]), log=log)
    book_.bind = lambda function: lambda chars: function(book_, chars)
    plan = SimpleNamespace(
        why_left={(1, (1, None, 0)): 'of another rule', **refused.get('why_left', {})},
        guard=[{'index': 2}] + refused.get('guard', []),
        lines_on={1: ([], [line])},
    )
    job = SimpleNamespace(ri=0, rule=rule('12', 1), rxs=gaptext.rule_patterns('12'), orphans=False)
    assert apply_hiding._already_hidden(book_, plan, job) is (not refused)


# ------------------------------------------------------------------ no proof
@pytest.mark.parametrize(
    'pages, change',
    [
        ([[art('12')], []], {'pages': [1, 2]}),  # nothing on its second page
        ([[art('12')]], {'top_max': 100}),  # the rule looks further up only
        ([[art('12')]], {'orphans': True}),  # about runs without a tag, not about lines
        ([[art('Page 12')]], {}),  # the number is a part of a hidden line
    ],
    ids=['a page without it', 'top_max', 'orphans', 'part of a line'],
)
def test_without_proof_on_every_page_it_stays(tmp_path, monkeypatch, pages, change):
    log, _ = apply(tmp_path, made(tmp_path, *pages), [{**rule('12', 1), **change}], monkeypatch)
    assert result(log) == ([], [1])


def test_a_rule_without_a_pattern_proves_nothing(tmp_path, monkeypatch):
    src = book(str(tmp_path / 's.pdf'), [[art('12')], [BODY]], [('P', 2, [9])])
    log, _ = apply(tmp_path, src, [{**NUM, 'pages': [1, 1]}], monkeypatch)
    assert result(log) == ([], [1])


@pytest.mark.parametrize('pages', [[2, 1], [0, 1], [1, 9]], ids=['backwards', 'before the first', 'after the last'])
def test_a_faulty_range_is_never_listed(tmp_path, monkeypatch, pages):
    log, _ = apply(tmp_path, made(tmp_path, [art('12')], [art('12')]), [rule('12', 1, pages=pages)], monkeypatch)
    assert 'rules_already_hidden' not in log


def test_a_number_that_this_run_hid_is_no_proof(tmp_path, monkeypatch):
    """The step for untagged pages makes the folio of PDF 5 decoration before the rules run: in the PDF as it came in it was read."""
    pages = [
        [run(0, str(p), 300, 30), *[run(j + 1, f'Body text line {j} of page {p}.', 72, 600 - 20 * j) for j in range(5)]]
        for p in range(1, 9)
    ]
    pages[4] = [bare(r[1], r[2], r[3]) for r in pages[4]]
    tree = [('P', p, [r[0]]) for p, runs in enumerate(pages, 1) for r in runs if r[0] is not None]
    src = book(str(tmp_path / 's.pdf'), pages, tree)
    folios = [{**rule(str(p), p), 'band': 'bottom'} for p in range(1, 9) if p != 5]
    log, _ = apply(tmp_path, src, [*folios, rule('5', 5)], monkeypatch, role='original')
    (row,) = log['leftover_text']['tagged']
    assert row['page'] == 5 and row['decoration']
    assert result(log) == ([], [8])


def test_a_rule_that_hid_a_line_is_in_neither_list(tmp_path, monkeypatch):
    """It hid the line of PDF 1; the one of PDF 2 was decoration already."""
    log, out = apply(tmp_path, made(tmp_path, [run(0, '12')], [art('13')]), [rule(r'1\d', 1, 2)], monkeypatch)
    assert result(log) == ([], []) and artifacts(out, 1) == artifacts(out, 2) == 1


def test_a_line_that_a_person_keeps_is_said_to_be_kept(tmp_path, monkeypatch):
    kept = [{'page': 1, 'text': '12', 'edge': 'bottom', 'at': 30, 'choice': 'keep'}]
    src = made(tmp_path, [art('12'), run(0, '12', 100, 30)])
    log, _ = apply(tmp_path, src, [rule('12', 1)], monkeypatch, keep_lines=kept)
    assert result(log)[0] == []


# ------------------------------------------------------------------ the entry of a label
@pytest.mark.parametrize(
    'read, rules, text',
    [
        ([2], [2], 'PDF 2'),
        ([1, 3, 5], [1, 3, 5], 'PDF 1, PDF 3, PDF 5'),
    ],
    ids=['one is left', 'numbers with gaps'],
)
def test_the_entry_names_only_the_rules_that_are_left(tmp_path, monkeypatch, read, rules, text):
    """Five rules with one label; on the pages in read, a copy of the number stays readable."""
    pages = [[art(str(p + 10)), *([bare(str(p + 10), 290, 400)] if p in read else [])] for p in range(1, 6)]
    log, _ = apply(tmp_path, made(tmp_path, *pages), [rule(str(p + 10), p) for p in range(1, 6)], monkeypatch)
    assert result(log) == ([n for n in range(1, 6) if n not in rules], rules)
    (entry,) = [d for d in log['deferred'] if 'was not hidden' in d['what']]
    assert entry['what'] == f'running head "page number" was not hidden on {text}' and entry['pages'] == rules
    if len(rules) == 1:
        assert entry['rule'] == rules[0] and entry['why'] == rulemisses.ONE
    else:
        assert 'rules 1, 3, 5;' in entry['why']


# ------------------------------------------------------------------ who asks which rules hid nothing
DEFERRED = {
    'deferred': [{'what': 'running head "page number" was not hidden on PDF 4', 'why': rulemisses.ONE, 'rule': 1}]
}
ALREADY = {'deferred': [], 'rules_already_hidden': [{'rule': 1, 'label': 'page number', 'pages': [4]}]}


def test_missed_and_inactive():
    assert rulemisses.missed(DEFERRED['deferred']) == {1} and rulemisses.missed(ALREADY['deferred']) == set()
    assert rulemisses.missed(DEFERRED['deferred'], [{'rule': 3, 'label': '', 'pages': [1]}]) == {1, 3}
    assert rulemisses.missed(None, None) == set()
    assert rulemisses.inactive(DEFERRED) == rulemisses.inactive(ALREADY) == {1}
    assert rulemisses.inactive(None) == rulemisses.inactive({}) == set()


@pytest.mark.parametrize('log', [DEFERRED, ALREADY], ids=['deferred', 'already hidden'])
def test_a_heading_that_such_a_rule_names_is_judged_the_same(log):
    """An H2 that is read, named by a rule that hid nothing: its page's number was decoration already, or a person is asked to check the rule."""
    text_rule = {'label': 'page number', 'regex': r'\d+', 'pages': [4, 4], 'band': 'any', 'type': 'Pagination'}
    heading = {'obj': '7 0', 'style': 'H2', 'level': 'H2', 'page': 4, 'text': '12', 'running_head': 'likely'}
    digest, order = {'headings': [heading]}, {'artifacts': {'text_rules': [text_rule]}}
    assert [h['obj'] for h in headcover.omitted(digest, order, [], rulemisses.inactive(log))] == ['7 0']
    assert headcover.omitted(digest, order, []) == []  # a rule that hid its lines names the heading
    assert headcover.still_open(digest, order, [], log) == {'7 0'}
    assert auditrows.still_heading(heading, order, log) is True


@pytest.mark.parametrize('log', [DEFERRED, ALREADY], ids=['deferred', 'already hidden'])
def test_a_running_head_that_such_a_rule_names_becomes_text(log):
    text_rule = {**HEAD, 'regex': r'\d* ?Harbor Days ?\d*', 'pages': [4, 4]}
    line = unhiddenheads.Line('head', 4, 'Harbor Days', 2)
    levels = [('book', 1), ('head', 2), ('next', 2)]
    found = unhiddenheads.find([line], [text_rule], rulemisses.inactive(log), lambda _lines: {'head'}, levels)
    assert found == [(line, 1)]


def test_the_pdf_is_the_same_as_without_the_rule(tmp_path, monkeypatch):
    """The rule changes what is said, never the page."""
    src = made(tmp_path, [art('12')])
    _, one = apply(tmp_path, src, [rule('12', 1)], monkeypatch, 'one')
    _, two = apply(tmp_path, src, [rule('Zebra', 1)], monkeypatch, 'two')
    with pikepdf.open(one) as a, pikepdf.open(two) as b:
        assert a.pages[0].Contents.read_bytes() == b.pages[0].Contents.read_bytes()
    assert one.read_bytes() == two.read_bytes()
