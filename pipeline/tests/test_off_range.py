"""#227 (169d Gap 6, 171r conditions 12-14): a hiding rule's running head that is still read aloud on pages its range leaves out
is listed with its rule and counted once per book, and a section's own title, which has the head's words and place, never is.
Nothing is hidden because of it. Made-up books and lines, no book content.

    python -m pytest tests/test_off_range.py -q
"""

import os, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import bandlines, structrows, topics  # noqa: E402
from test_band_rules import apply as run, artifacts, book  # noqa: E402
from test_band_whole_lines import report  # noqa: E402
from test_strays import Book  # noqa: E402

TOWN = {
    'label': 'town',
    'regex': r'(?i:the old town of the hills)( \d+)?',
    'band': 'top',
    'type': 'Pagination',
    'subtype': 'Header',
}


@pytest.fixture(autouse=True)
def only_listed(monkeypatch):
    monkeypatch.setenv('APPLY_MORE_HEADS', 'off')  # test_more_heads.py: most of these lines are now hidden first


def apply(*a):
    log, out = run(*a)
    assert not log['failed']  # apply.py logs a step that broke and goes on without it
    return log, out


def head(i, words='The Old Town of the Hills', y=760, n=None):
    return (f'{words} {i + 10 if n is None else n}'.strip(), y)


def town(tmp_path, heads, name='town', types=None):
    """One page per head, (text, y from the bottom) or None, over four lines of text; each line in its own tag."""
    pages, tree = [], []
    for i, h in enumerate(heads):
        runs = ([(0, h[0], 72, h[1], None)] if h else []) + [
            (j + 1, f'Body text number {j} of page {i}.', 72, 600 - 100 * j, None) for j in range(4)
        ]
        pages.append(runs)
        tree += [((types or {}).get(i + 1, 'P') if r[0] == 0 else 'P', i + 1, [r[0]]) for r in runs]
    return book(str(tmp_path / f'{name}.src.pdf'), pages, tree)


def outside(log):
    return {(b['rule'], x['page']): x.get('title') for b in log['band_rules'] for x in b.get('outside') or []}


def item(log):
    return next((d for d in log['deferred'] if d.get('off_range')), None)


def test_heads_outside_a_rules_pages_are_listed_and_counted_once(tmp_path, monkeypatch):
    src = town(tmp_path, [head(i) for i in range(10)])
    log, out = apply(tmp_path, src, [dict(TOWN, pages=[1, 6])], monkeypatch)
    assert outside(log) == {(1, p): None for p in (7, 8, 9, 10)}
    d = item(log)
    assert d['pages'] == [7, 8, 9, 10] and d['what'].startswith(
        'Running heads still read aloud on pages their hiding rule leaves out: rule 1 ("town", PDF 1–6) on '
    )
    assert "may be the section's title" not in d['why'] and topics.for_exec(d['what'], strict=True) == 'Page Furniture'
    assert (
        not d['what'].startswith(structrows.PREFIXES) and artifacts(out, 6) == 1 and artifacts(out, 7) == 0
    )  # listed, never hidden
    log, _ = apply(tmp_path, src, [dict(TOWN, pages=[1, 10])], monkeypatch, 'all')
    assert not outside(log) and not item(log) and not any('outside' in b for b in log['band_rules'])


def test_a_section_title_is_never_a_missed_head(tmp_path, monkeypatch):
    """Page 7: no page number and other capitals, so probably the title: named in the rule's result, not counted. Page 9: only the
    page number is missing: counted, and said to be unclear."""
    hs = [head(i) for i in range(10)]
    hs[6] = ('THE OLD TOWN OF THE HILLS', 760)
    hs[8] = ('The Old Town of the Hills', 760)
    log, _ = apply(tmp_path, town(tmp_path, hs), [dict(TOWN, pages=[1, 6])], monkeypatch)
    assert outside(log) == {(1, 7): 'likely', (1, 8): None, (1, 9): 'unclear', (1, 10): None}
    d = item(log)
    assert d['pages'] == [8, 9, 10] and 'PDF 7' not in d['what'] + d['why'] and 'PDF 9' not in d['what']
    assert (
        'also check rule 1 ("town", PDF 1–6) on PDF 9: each has a running head\'s words but may be the section\'s title'
        in d['why']
    )
    hs[7:] = [None, ('The Old Town of the Hills', 760), None]
    log, _ = apply(tmp_path, town(tmp_path, hs, 'b'), [dict(TOWN, pages=[1, 6])], monkeypatch, 'b')
    d = item(log)
    assert (
        d['pages'] == [9]
        and d['what'].startswith('Lines to check on pages a hiding rule leaves out: ')
        and topics.for_exec(d['what'], strict=True) == 'Page Furniture'
    )
    hs[8] = None
    log, _ = apply(tmp_path, town(tmp_path, hs, 'c'), [dict(TOWN, pages=[1, 6])], monkeypatch, 'c')
    assert outside(log) == {(1, 7): 'likely'} and item(log) is None


def test_without_page_numbers_the_first_page_of_a_run_is_unclear(tmp_path, monkeypatch):
    hs = [head(0, n='') if i < 4 or i in (30, 31) else None for i in range(32)]
    log, _ = apply(tmp_path, town(tmp_path, hs), [dict(TOWN, pages=[1, 3])], monkeypatch)
    assert outside(log) == {(1, 4): None, (1, 31): 'unclear', (1, 32): None}


def test_one_misread_letter_is_allowed_in_a_long_head_only(tmp_path, monkeypatch):
    """Letters only, never in a head of under ten letters, and never a number that isn't the page's own."""
    hs = [head(i) for i in range(6)] + [
        head(6, 'The Old Tovn of the Hills'),
        head(7, 'The 0ld Town of the Hills'),
        head(8, 'The New Farm of the Hills'),
    ]
    log, _ = apply(
        tmp_path, town(tmp_path, hs), [dict(TOWN, regex=r'The .+ of the Hills \d+', pages=[1, 6])], monkeypatch
    )
    assert outside(log) == {(1, 7): None, (1, 8): None}
    short = [head(i, 'The Notes') for i in range(6)] + [head(6, 'The Nates'), head(7, 'The Notes')]
    log, _ = apply(
        tmp_path,
        town(tmp_path, short, 'short'),
        [dict(TOWN, regex=r'The N.tes \d+', pages=[1, 6])],
        monkeypatch,
        'short',
    )
    assert outside(log) == {(1, 8): None}
    parts = [head(i, 'Tales of the Harbor, Part 2') for i in range(6)] + [
        head(6, 'Tales of the Harbor, Part 3'),
        head(7, 'Tales of the Harbor, Part 2'),
    ]
    log, _ = apply(
        tmp_path,
        town(tmp_path, parts, 'parts'),
        [dict(TOWN, regex=r'Tales of the Harbor, Part \d \d+', pages=[1, 6])],
        monkeypatch,
        'parts',
    )
    assert outside(log) == {(1, 8): None}


def test_only_a_line_at_the_heads_height_that_no_rule_covers_is_listed(tmp_path, monkeypatch):
    hs = [head(i) for i in range(10)]
    hs[6] = head(6, y=743)  # 17 pt lower: another kind of line
    src = town(tmp_path, hs)
    log, _ = apply(tmp_path, src, [dict(TOWN, pages=[1, 6])], monkeypatch)
    assert sorted(outside(log)) == [(1, 8), (1, 9), (1, 10)]
    for band in ('top', 'any'):  # its own page has a rule that takes it
        log, _ = apply(
            tmp_path, src, [dict(TOWN, pages=[1, 6]), dict(TOWN, band=band, pages=[7, 9])], monkeypatch, band
        )
        assert [p for _r, p in outside(log)] == [10]
    log, _ = apply(
        tmp_path,
        src,
        [dict(TOWN, pages=[1, 6]), dict(TOWN, label='other', regex='Harbor', pages=[7, 9])],
        monkeypatch,
        'other',
    )
    assert (1, 8) in outside(log)  # a rule for other words doesn't
    log, _ = apply(
        tmp_path,
        src,
        [dict(TOWN, pages=[1, 6]), dict(TOWN, regex=r'TheOldTownoftheHills\d+', pages=[7, 9])],
        monkeypatch,
        'left',
    )
    assert [x['page'] for x in log['band_rules'][1]['left']] == [7, 8, 9] and sorted(outside(log)) == [
        (1, 10)
    ]  # its own rule left it, and says so


def test_a_line_below_the_rules_top_max_is_not_listed(tmp_path, monkeypatch):
    hs = [head(i) for i in range(8)]
    hs[6] = head(6, y=757)
    src = town(tmp_path, hs)  # 3 pt lower: near enough to be a head
    log, _ = apply(tmp_path, src, [dict(TOWN, pages=[1, 6])], monkeypatch)
    assert sorted(outside(log)) == [(1, 7), (1, 8)]
    log, _ = apply(tmp_path, src, [dict(TOWN, top_max=26, pages=[1, 6])], monkeypatch, 'max')
    assert sorted(outside(log)) == [(1, 8)] and len(log['band_rules'][0]['hidden']) == 6


def two_runs(tmp_path, number, name):
    """Eight pages, the head's words in one run and its number in another, each in its own tag; page 7's number is number."""
    pages, tree = [], []
    for i in range(8):
        n = number if i == 6 else (5, str(i + 10), 210, 760, None)
        pages.append(
            [(0, 'The Old Town of the Hills', 72, 760, None), n]
            + [(j, f'Body text number {j} of page {i}.', 72, 700 - 100 * j, None) for j in range(1, 5)]
        )
        tree += [('P', i + 1, [r[0]]) for r in pages[-1] if r[0] is not None]
    return book(str(tmp_path / f'{name}.src.pdf'), pages, tree)


def test_a_line_with_text_no_tag_owns_is_not_listed(tmp_path, monkeypatch):
    for name, number, want in (
        ('tagged', (5, '16', 210, 760, None), [7, 8]),
        ('untagged', (None, '16', 210, 760, None), [8]),
    ):
        log, _ = apply(tmp_path, two_runs(tmp_path, number, name), [dict(TOWN, pages=[1, 6])], monkeypatch, name)
        assert sorted(p for _r, p in outside(log)) == want, name


def test_a_title_with_a_note_number_a_number_rule_met_is_no_missed_head(tmp_path, monkeypatch):
    """The town rule has the wrong pages, so its lines are compared by height only. The number rule meets the note number on page 7's title,
    and the line guard keeps the title readable: it is on the guard's list, and no head that the town rule missed."""
    hs = [head(i, 'Tales of the Harbor') for i in range(5)] + [head(i) for i in range(5, 8)]
    hs[6] = None
    pages, tree = [], []
    for i, h in enumerate(hs):
        runs = (
            [(0, h[0], 72, 760, None)]
            if h
            else [(0, 'The Old Town of the Hills', 72, 760, None), (5, '3', 186, 764, None)]
        ) + [(j, f'Body text number {j} of page {i}.', 72, 700 - 100 * j, None) for j in range(1, 5)]
        pages.append(runs)
        tree += [('P', i + 1, [r[0]]) for r in runs]
    src = book(str(tmp_path / 'note.src.pdf'), pages, tree)
    harbor, number = (
        dict(TOWN, label='harbor', regex=r'Tales of the Harbor \d+', pages=[1, 5]),
        dict(TOWN, label='number', regex=r'\d+', pages=[1, 8]),
    )
    log, out = apply(tmp_path, src, [harbor, dict(TOWN, pages=[1, 5]), number], monkeypatch)
    assert [(g['page'], g['text']) for g in log['text_rule_guard']] == [(7, '3')] and artifacts(out, 7) == 0
    assert outside(log) == {(2, 6): None, (2, 8): None}


WORDS, NUMBER = (
    dict(TOWN, regex='(?i:the old town of the hills)'),
    dict(TOWN, label='number', regex=r'\d+', pages=[1, 10]),
)


def split(tmp_path, name, special=None, one_tag=False):
    """Ten pages, the head's words in one run and its number in another; special: {page: (words, number, x, y of the number, a raised 3?)}."""
    pages, tree = [], []
    for i in range(10):
        w, n, x, y, *note = (special or {}).get(i + 1, ('The Old Town of the Hills', i + 10, 210, 760))
        note = [(6, '3', 186, 764, None)] if note else []
        pages.append(
            [(0, w, 72, 760, None), (5, str(n), x, y, None), *note]
            + [(j, f'Body text number {j} of page {i}.', 72, 700 - 100 * j, None) for j in range(1, 5)]
        )
        tree += [
            ('P', i + 1, ks)
            for ks in ([[0, 5]] if one_tag else [[0], [5]]) + [[6] for _ in note] + [[1], [2], [3], [4]]
        ]
    return book(str(tmp_path / f'{name}.src.pdf'), pages, tree)


def test_heads_whose_number_a_number_rule_met_are_listed(tmp_path, monkeypatch):
    """177r: the number rule covers every page and the town rule stops at page 6. The line guard keeps each number after that, and the
    heads are still named with the rule that stopped too early, whether the number has its own tag or shares the head's."""
    for name, one_tag in (('own', False), ('shared', True)):
        log, out = apply(
            tmp_path, split(tmp_path, name, one_tag=one_tag), [dict(WORDS, pages=[1, 6]), NUMBER], monkeypatch, name
        )
        assert outside(log) == {(1, p): None for p in (7, 8, 9, 10)} and item(log)['pages'] == [7, 8, 9, 10], name
        assert [g['page'] for g in log['text_rule_guard']] == [7, 8, 9, 10] and [
            artifacts(out, p) for p in (6, 7, 8)
        ] == [2, 0, 0], name


def test_a_kept_line_with_another_number_may_be_the_title(tmp_path, monkeypatch):
    """177r: the town rule has the wrong pages, so its lines are compared by height only. A line whose number doesn't fit the heads' page
    numbers may be the title (a chapter's number, a note number that isn't raised) and is counted as that; the real heads are missed heads."""
    harbor = {i: ('Tales of the Harbor', i + 9, 210, 760) for i in range(1, 6)}
    rules = [dict(TOWN, label='harbor', regex='Tales of the Harbor', pages=[1, 5])]
    for name, line, sign in (
        ('chapter', ('The Old Town of the Hills', 3, 60, 760), 'other number'),
        ('note', ('The Old Town of the Hills', 3, 210, 760), 'other number'),
        ('capitals', ('THE OLD TOWN OF THE HILLS', 3, 60, 760), 'other capitals'),
    ):
        log, _ = apply(
            tmp_path,
            split(tmp_path, name, {**harbor, 8: line}),
            [*rules, dict(WORDS, pages=[1, 5]), NUMBER],
            monkeypatch,
            name,
        )
        assert outside(log) == {(2, 6): None, (2, 7): None, (2, 8): 'unclear', (2, 9): None, (2, 10): None}, name
        assert [x['signs'] for x in log['band_rules'][1]['outside'] if 'signs' in x] == [[sign]], name
        d = item(log)
        assert (
            d['pages'] == [6, 7, 8, 9, 10]
            and 'PDF 8' not in d['what']
            and "on PDF 8: each has a running head's words but may be" in d['why']
        ), name
    table = {p: ('Table', p - 5, 110, 760) for p in (7, 8, 9)}
    log, _ = apply(
        tmp_path,
        split(tmp_path, 'table', {**harbor, **table}),
        [*rules, dict(TOWN, regex=r'Table( \d+)?', pages=[1, 5]), NUMBER],
        monkeypatch,
        'table',
    )
    assert outside(log) == {(2, p): 'unclear' for p in (7, 8, 9)}
    raised = {
        **harbor,
        8: ('The Old Town of the Hills', 17, 210, 760, True),
    }  # a raised 3 the number rule didn't match, beside the page number it did
    log, _ = apply(
        tmp_path,
        split(tmp_path, 'both', raised),
        [*rules, dict(TOWN, regex='(?i:the old town of the hills)3?', pages=[1, 5]), dict(NUMBER, regex=r'\d\d')],
        monkeypatch,
        'both',
    )
    assert outside(log) == {(2, p): None for p in (6, 7, 8, 9, 10)}


def test_a_kept_head_fits_the_page_numbers_of_any_head_in_its_band(tmp_path, monkeypatch):
    """The printed numbers run two lower from page 5 on (plates without numbers). The town rule hid heads before that only, and the
    harbor rule heads after it: the town's missed heads fit the harbor's numbers, so they are no titles."""
    special = {
        p: ('Tales of the Harbor' if p < 8 else 'The Old Town of the Hills', p + 7, 210, 760) for p in range(5, 11)
    }
    log, _ = apply(
        tmp_path,
        split(tmp_path, 'plates', special),
        [dict(WORDS, pages=[1, 4]), dict(TOWN, label='harbor', regex='Tales of the Harbor', pages=[5, 7]), NUMBER],
        monkeypatch,
    )
    assert outside(log) == {(1, 8): None, (1, 9): None, (1, 10): None}


def test_a_head_hidden_inside_its_form_is_not_listed(tmp_path, monkeypatch):
    """Page 7's head is drawn by a form, its words and its number in two runs. A rule for any place on the page hides the form, and no single
    line fits that rule's pattern, so only the hidden runs themselves tell that the head is gone."""

    def show(m, t, x, y):
        return f'BT /F1 10 Tf {x} {y} Td /P <</MCID {m}>> BDC ({t}) Tj EMC ET\n'

    def lines(i):
        return show(0, 'The Old Town of the Hills', 72, 760) + show(1, str(i + 10), 210, 760)

    text = ''.join(show(j, f'Body text number {j}.', 72, 700 - 100 * j) for j in range(2, 6))
    b = Book([{'content': text, 'form': lines(i)} if i == 6 else {'content': lines(i) + text} for i in range(8)])
    for i in range(8):
        for m in range(6):
            inside = i == 6 and m < 2
            e = b.el('P', i + 1, [b.stm(i + 1, m) if inside else m])
            b.index(100 + i if inside else i, m, e)
    src = b.save(str(tmp_path / 'form.src.pdf'))
    form = {'label': 'form', 'regex': r'The Old Town of the Hills|\d+', 'band': 'any', 'pages': [7, 7]}
    for name, rules, want in (('read', [], [7, 8]), ('hidden', [form], [8])):
        log, _ = apply(tmp_path, src, [dict(TOWN, pages=[1, 6]), *rules], monkeypatch, name)
        assert sorted(p for _r, p in outside(log)) == want, name


def test_a_pattern_for_any_words_or_for_numbers_names_no_head(tmp_path, monkeypatch):
    src = town(tmp_path, [head(i) for i in range(8)])
    for k, rx in (('any', '.*'), ('words', r'[A-Za-z ]+( \d+)?')):
        log, _ = apply(tmp_path, src, [dict(TOWN, regex=rx, pages=[1, 5])], monkeypatch, k)
        assert not outside(log) and log['band_rules'][0]['hidden']
    log, _ = apply(
        tmp_path,
        town(tmp_path, [(str(i + 10), 760) for i in range(8)], 'n'),
        [dict(TOWN, regex=r'\d+', pages=[1, 5])],
        monkeypatch,
        'n',
    )
    assert not outside(log) and log['band_rules'][0]['hidden']
    mixed = [head(i) for i in range(5)] + [
        (str(i + 10), 760) for i in range(5, 9)
    ]  # a number rule with the wrong pages
    log, _ = apply(
        tmp_path,
        town(tmp_path, mixed, 'm'),
        [dict(TOWN, pages=[1, 5]), dict(TOWN, regex=r'\d+', pages=[1, 5])],
        monkeypatch,
        'm',
    )
    assert not outside(log) and not log['band_rules'][1]['hidden']


def test_a_rule_with_the_wrong_pages_is_compared_with_the_other_heads(tmp_path, monkeypatch):
    """The rule hid nothing on its own pages: its lines are found by the height of the heads other rules hid. When no rule hid
    anything there is nothing to compare with, and nothing is listed."""
    hs = [head(i, 'Tales of the Harbor') for i in range(5)] + [head(i) for i in range(5, 9)]
    src = town(tmp_path, hs)
    harbor = dict(TOWN, label='harbor', regex=r'Tales of the Harbor \d+', pages=[1, 5])
    log, _ = apply(tmp_path, src, [harbor, dict(TOWN, pages=[1, 5])], monkeypatch)
    assert outside(log) == {(2, p): None for p in (6, 7, 8, 9)}
    log, _ = apply(tmp_path, src, [dict(TOWN, pages=[1, 5])], monkeypatch, 'alone')
    assert not outside(log)


def test_a_line_two_rules_take_is_listed_with_the_nearest_one(tmp_path, monkeypatch):
    src = town(tmp_path, [head(i) for i in range(12)])
    log, _ = apply(tmp_path, src, [dict(TOWN, pages=[1, 3]), dict(TOWN, pages=[8, 10])], monkeypatch)
    assert outside(log) == {(1, 4): None, (1, 5): None, (2, 6): None, (2, 7): None, (2, 11): None, (2, 12): None}


def test_the_signs_of_a_title():
    """The title's size, its capitals and its missing number; a number that is part of the head is no page number."""

    def ln(text, page, size=10.0):
        return bandlines.line([{'text': c, 'size': size} for c in text], text, page, 40)

    heads = [ln(f'World War 2 {p + 10}', p) for p in range(1, 7)]
    u = bandlines.usual(heads)
    ps = range(1, 9)
    assert u['numbered'] and u['own'] == {('arabic', 10)} and all(bandlines.signs(x, u, ps) == [] for x in heads)
    for text, size, want in (
        ('World War 2', 10, ['no number']),
        ('World War 2', 12, ['no number', 'larger type']),
        ('WORLD WAR 2', 10, ['no number', 'other capitals']),
        ('World War 2 18', 12, ['larger type']),
        ('WORLD WAR 2 18', 12, ['larger type', 'other capitals']),
        ('World War 2 71', 10, []),
    ):
        s = bandlines.signs(ln(text, 8, size), u, ps)
        assert s == want and bandlines.clear(s) == ('no number' in want and len(want) > 1), text
    assert bandlines.alike(ln('Foreword xiv', 4), ln('Foreword xvi', 6), {('roman', 10)}) and not bandlines.alike(
        ln('Foreword', 4), ln('Forevvord', 6)
    )


def test_the_report_names_them_and_counts_them_once(tmp_path):
    out_ = [
        {'page': 7, 'text': 'The Old Town 17'},
        {'page': 8, 'text': 'The Old Town', 'title': 'unclear', 'signs': ['no number']},
        {'page': 9, 'text': 'THE OLD TOWN', 'title': 'likely', 'signs': ['no number', 'other capitals']},
    ]
    band = {
        'rule': 1,
        'label': 'town',
        'band': 'top',
        'pages': [1, 6],
        'hidden': {'1': 1},
        'already': {},
        'part': [],
        'left': [],
        'nothing': [],
        'visible_in_band': [],
        'outside': out_,
    }
    heads = [{'page': x['page'], 'zone': 'top', 'text': x['text']} for x in out_]
    md, rec = report(
        tmp_path,
        [dict(TOWN, pages=[1, 6])],
        {'band_rules': [band]},
        {'structure_rules': {'heads': heads + [{'page': 9, 'zone': 'bottom', 'text': 'THE OLD TOWN'}]}},
    )
    assert (
        '1 line outside the rule\'s pages with the same words, still read (counted under "Deferred by the Pipeline"): PDF 7 "The Old Town 17".'
        in md
    )
    assert (
        'still read and may be the section\'s title (counted under "Deferred by the Pipeline"; check on the page): PDF 8 "The Old Town".'
        in md
    )
    assert 'still read and probably the section\'s title, so it should stay (not counted): PDF 9 "THE OLD TOWN".' in md
    assert [d['pages'] for d in rec['apply']['deferred'] if d.get('structure_rule') == 'heads'] == [
        [9]
    ]  # only the foot no rule names
