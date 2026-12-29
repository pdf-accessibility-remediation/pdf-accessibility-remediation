"""70c B-report: lines that hold only a number where page numbers stand and are still read as text (lib/pagenums.py). A report
only: these tests check which lines are listed and in which group; nothing hides them (no tag changes anywhere in the module).

    python -m pytest tests/test_pagenums.py -q
"""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import pagenums as N  # noqa: E402

VH = 648.0


def line(page, text, top, tagged=True, mcid=0, size=9):
    """A number line: top from the visible area's top; a 9 pt glyph box."""
    return {
        'page': page,
        'text': text,
        'top': top,
        'bottom': top + 7,
        'vh': VH,
        'size': size,
        'runs': [(None, mcid if tagged else None, not tagged)],
    }


def find(lines, labels=None, chain=('P', 'Document')):
    return N.find(lines, lambda pg, sk, m: (pg, m) if m is not None else None, lambda og: list(chain), labels)


def test_number_is_a_bare_page_number_only():
    assert N.number(' 12 ') == '12' and N.number('xiv') == 'xiv' and N.number('XIV') == 'XIV' and N.number('Xl') == 'Xl'
    for t in (
        'I34',
        'l2',
        '12a',
        'p. 12',
        '',
        'Chapter 3',
        '46 RlVER V:ALLEYS',
    ):  # OCR variants and words are no bare numbers
        assert N.number(t) is None, t


def test_groups_first_that_applies():
    labels = {1: '1', 2: '9', 3: 'Xl', 4: '4'}
    got = find([line(1, '1', 630), line(2, '2', 630), line(3, 'Xl', 630)], labels)
    assert [(x['page'], x['group']) for x in got] == [(1, 'probable'), (2, 'mismatch'), (3, 'numeral')]
    assert [x['group'] for x in find([line(1, '1', 630)], None)] == ['nolabels']
    assert [x['group'] for x in find([line(1, '1', 630)], labels, chain=('Reference', 'TOCI', 'TOC', 'Document'))] == [
        'structure'
    ]


def test_the_band_is_the_band_rules_and_just_outside_needs_a_recurring_height():
    """dakine's "vii": glyph top 66.8 pt above the bottom (outside the 60 pt band), bottom 57.8: listed only when number lines stand
    at that height on 3 or more other pages, with both edges; a lone one is not listed."""
    vii = dict(line(7, 'vii', VH - 66.8), bottom=VH - 57.8)
    peers = [dict(line(p, str(p), VH - 66.8), bottom=VH - 57.8) for p in (8, 9, 10)]
    got = find([vii] + peers, {7: 'vii', 8: '8', 9: '9', 10: '10'})
    assert [x['group'] for x in got if x['page'] == 7] == ['outside']
    assert got[0]['edges'] == 'glyph top 66.8 pt and bottom 57.8 pt above the page bottom'
    assert not find([vii] + peers[:2], {7: 'vii'})  # only 2 others at that height
    assert [x['group'] for x in find([line(1, '1', 30)], {1: '1'})] == ['probable']  # top band: top 30 pt


def test_the_last_line_in_the_bottom_12_percent_is_inside_the_band_rules_area():
    """137b: the band is lib/bands.py's, the one area band rules reach; dakine's "vii" as the page's last line (glyph top 66.8 pt
    above the bottom, inside 12 % of 648 pt) is a rule's to hide, so it is a candidate as it is, never "outside"."""
    chars = [
        {'text': c, 'x0': 300 + 5 * i, 'x1': 305 + 5 * i, 'top': VH - 66.8, 'bottom': VH - 57.8, 'size': 9, 'mcid': 0}
        for i, c in enumerate('vii')
    ]
    x = N.zone_line(chars, 7, 0, VH, (100.0, VH - 66.8))  # the page's last line
    assert x['last'] and not x['first'] and N.in_band(x)
    assert [g['group'] for g in find([x], {7: 'vii'})] == ['probable']
    assert not N.in_band(N.zone_line(chars, 7, 0, VH, (100.0, VH - 40.0)))  # a line below it: not the last line


def test_artifacts_untagged_and_orphan_lines_are_never_listed():
    assert not find([line(1, '1', 630, tagged=False)], {1: '1'})
    assert not N.find([line(1, '1', 630)], lambda pg, sk, m: None, lambda og: ['P'], {1: '1'})


def test_a_plate_catalogue_at_the_folio_place_is_listed_for_a_person():
    """64c and 69a's catalogue case (C2t): catalogue numbers printed alone where page numbers stand, equal to the page labels,
    look exactly like page numbers. They are listed as probable page numbers for a person to judge, never hidden; with labels
    that differ (C3) they are listed as a mismatch."""
    cat = [line(p, str(200 + p), 630) for p in range(1, 13)]
    assert {x['group'] for x in find(cat, {p: str(200 + p) for p in range(1, 13)})} == {'probable'}
    assert {x['group'] for x in find(cat, {p: str(p) for p in range(1, 13)})} == {'mismatch'}


def seq(*pairs):
    """chapters() over number lines whose printed labels all differ: [(page, text)]."""
    got = find([line(p, t, 630) for p, t in pairs], {p: 'x' for p, _t in pairs})
    assert {x['group'] for x in got} == {'mismatch'}
    return [(x['page'], x['text']) for x in N.chapters(got)]


def test_chapter_numbers_are_told_from_page_numbers_by_their_sequence():
    """172r item 5: numbers that open the chapters where page numbers stand rise by 1 or 2, several pages apart."""
    arabic = [(18, '1'), (27, '2'), (38, '3'), (56, '4'), (79, '5')]
    roman = [(12, 'I'), (34, 'II'), (68, 'IV'), (84, 'V'), (106, 'VI')]  # III was read as something else
    assert seq(*arabic) == arabic and seq(*roman) == roman
    assert seq(*arabic, (61, '1975'), (90, '3')) == arabic  # a year and a stray number stay in the count
    ocr = [(14, 'I'), (52, '3'), (72, '4'), (96, '5'), (118, '6'), (147, '7'), (185, '8'), (225, '9'), (305, 'II')]
    assert seq(*ocr) == ocr  # "I" and "II" are 1 and 11 in OCR


def test_page_numbers_and_short_sequences_are_no_chapters():
    assert seq((18, '1'), (27, '2'), (38, '3')) == []  # three numbers prove too little
    assert seq(*[(p, str(p - 10)) for p in range(11, 40)]) == []  # page numbers under wrong labels
    assert seq(*[(p, str(p // 2)) for p in range(2, 40, 2)]) == []  # numbers on right-hand pages only
    assert seq((10, '5'), (20, '6'), (30, '7'), (40, '8')) == []  # starts too high to be the chapters
    assert seq((10, '1'), (20, 'II'), (30, 'III'), (40, 'IV')) == []  # two kinds; the roman ones are three


def test_the_report_lists_chapter_numbers_apart_and_does_not_count_them(tmp_path):
    from test_band_whole_lines import report

    lines = find(
        [line(p, t, 630) for p, t in ((18, '1'), (27, '2'), (38, '3'), (56, '4'), (61, '1975'))],
        {p: 'x' for p in (18, 27, 38, 56, 61)},
    )
    md, rec = report(tmp_path, [], {}, {'page_numbers': {'labels': True, 'lines': lines}})
    assert (
        'Possible Page Numbers Still Read as Text (1)' in md
        and 'Probably Chapter Numbers (4)' in md
        and '- PDF 18: "1" (page label "x")' in md
    )
    assert [d['pages'] for d in rec['apply']['deferred'] if d.get('page_numbers')] == [[61]]


def test_only_chapter_numbers_left_are_still_listed(tmp_path):
    from test_band_whole_lines import report

    lines = find(
        [line(p, t, 630) for p, t in ((18, '1'), (27, '2'), (38, '3'), (56, '4'))], {p: 'x' for p in (18, 27, 38, 56)}
    )
    md, rec = report(tmp_path, [], {}, {'page_numbers': {'labels': True, 'lines': lines}})
    assert (
        'Possible Page Numbers' not in md and 'Probably Chapter Numbers (4)' in md and not rec['apply'].get('deferred')
    )


def test_lines_that_only_look_like_page_numbers_are_listed_not_hidden():
    """61b and 62c's cases: a chapter number equal to its folio near the top, a "Part I" numeral, two numbers in one band and a
    table of numbers at the foot are all listed for a person; the module has no way to hide anything."""
    got = find(
        [line(1, '1', 40, size=20), line(2, 'I', 40), line(3, '12', 630, mcid=0), line(3, '14', 620, mcid=1)],
        {1: '1', 2: 'i', 3: '3'},
    )
    assert [(x['page'], x['group']) for x in got] == [
        (1, 'probable'),
        (2, 'probable'),
        (3, 'mismatch'),
        (3, 'mismatch'),
    ]
    src = open(N.__file__, encoding='utf-8').read()
    assert 'pikepdf' not in src and 'Artifact' not in src.replace(
        "c.get('tag') == 'Artifact'", ''
    )  # reads only; writes nothing


# ------------------------------------------------------------------ the number a page prints against its page label (disputed)
ROMAN = [
    '',
    'i',
    'ii',
    'iii',
    'iv',
    'v',
    'vi',
    'vii',
    'viii',
    'ix',
    'x',
    'xi',
    'xii',
    'xiii',
    'xiv',
    'xv',
    'xvi',
    'xvii',
    'xviii',
    'xix',
    'xx',
    'xxi',
]
LABELS = {**{p: ROMAN[p] for p in range(1, 22)}, **{p: str(p - 21) for p in range(22, 60)}}


def at(**k):
    return {int(p[1:]): [['bottom', t] for t in (ts if isinstance(ts, list) else [ts])] for p, ts in k.items()}


FRONT_ = at(p10='ix', p12='xi', p13='xii', p16='xv', p20='xix')
BODY = {p: [['top', str(p - 21)]] for p in range(23, 60)}


def test_a_page_is_cited_by_the_number_it_prints():
    """Front matter labelled one ahead: a page that prints its number is cited by it, one that prints none by nothing, and the pages after it as before."""
    got = N.disputed({**FRONT_, **BODY}, LABELS)
    assert {p: got[p] for p in (10, 12, 13, 16, 20)} == {10: 'ix', 12: 'xi', 13: 'xii', 16: 'xv', 20: 'xix'}
    assert got[11] == got[9] == got[21] == '' and not [
        p for p in got if p > 21
    ]  # never worked out from the pages beside it
    assert N.cited(LABELS, {'page_numbers': {'disputed': {str(p): t for p, t in got.items()}}})[10] == 'ix' and N.cited(
        LABELS, None
    ) == LABELS == N.cited(LABELS, {'page_numbers': {}})
    assert N.says({'label_says': {'10': 'ix'}, 'page_numbers': []}) == {10: 'ix'}


def test_what_does_not_count_against_a_label():
    right = {p: [['bottom', LABELS[p]]] for p in range(5, 50)}
    assert N.disputed(right, LABELS) == {} and N.disputed(FRONT_, None) == {} and N.disputed({}, LABELS) == {}
    assert (
        N.disputed({**right, 30: [['top', '1995']], 31: [['top', '3']]}, LABELS) == {}
    )  # a year or a chapter number on a page without its own number
    assert N.disputed(at(p10='ix', p12='xi'), LABELS) == {}  # two pages prove too little
    assert N.disputed({**right, 30: [['top', '1995'], ['bottom', '9']]}, LABELS) == {}  # the page prints its label too
    assert (
        N.disputed({p: [['top', str(k)]] for k, p in enumerate((22, 30, 38, 46), 1)}, LABELS) == {}
    )  # chapter numbers don't rise by one a page
    two = N.disputed(
        {
            **FRONT_,
            14: [['bottom', 'xiii'], ['bottom', '4']],
            13: [['bottom', 'xii'], ['bottom', '3']],
            15: [['bottom', '5']],
        },
        LABELS,
    )
    assert two[13] == two[14] == ''  # two numbers that both count: it can't be told


def test_the_numbers_at_a_pages_edge():
    ch = lambda t, x: [{'text': c, 'x0': x + 5 * i, 'x1': x + 5 * i + 5, 'size': 10} for i, c in enumerate(t)]
    lines = [
        [20, 30, ch('x', 50) + ch('Preface', 100)],
        [60, 70, ch('Chapter', 50) + ch('3', 100)],
        [90, 100, ch('12', 50)],
        [300, 310, ch('55', 50)],
        [600, 610, ch('41', 50)],
        [620, 630, ch('- ix -'.replace(' ', ''), 300)],
    ]
    assert N.edge_numbers(lines, 0, VH) == [
        ['top', 'x'],
        ['bottom', '41'],
        ['bottom', '-ix-'],
    ]  # "Chapter 3" names something else, and "12" and "55" stand too far inside
