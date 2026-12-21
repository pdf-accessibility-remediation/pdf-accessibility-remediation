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
    return {'page': page, 'text': text, 'top': top, 'bottom': top + 7, 'vh': VH, 'size': size, 'runs': [(None, mcid if tagged else None, not tagged)]}


def find(lines, labels=None, chain=('P', 'Document')):
    return N.find(lines, lambda pg, sk, m: (pg, m) if m is not None else None, lambda og: list(chain), labels)


def test_number_is_a_bare_page_number_only():
    assert N.number(' 12 ') == '12' and N.number('xiv') == 'xiv' and N.number('XIV') == 'XIV' and N.number('Xl') == 'Xl'
    for t in ('I34', 'l2', '12a', 'p. 12', '', 'Chapter 3', '46 RlVER V:ALLEYS'):     # OCR variants and words are no bare numbers
        assert N.number(t) is None, t


def test_groups_first_that_applies():
    labels = {1: '1', 2: '9', 3: 'Xl', 4: '4'}
    got = find([line(1, '1', 630), line(2, '2', 630), line(3, 'Xl', 630)], labels)
    assert [(x['page'], x['group']) for x in got] == [(1, 'probable'), (2, 'mismatch'), (3, 'numeral')]
    assert [x['group'] for x in find([line(1, '1', 630)], None)] == ['nolabels']
    assert [x['group'] for x in find([line(1, '1', 630)], labels, chain=('Reference', 'TOCI', 'TOC', 'Document'))] == ['structure']


def test_the_band_is_the_band_rules_and_just_outside_needs_a_recurring_height():
    """dakine's "vii": glyph top 66.8 pt above the bottom (outside the 60 pt band), bottom 57.8: listed only when number lines stand
    at that height on 3 or more other pages, with both edges; a lone one is not listed."""
    vii = dict(line(7, 'vii', VH - 66.8), bottom=VH - 57.8)
    peers = [dict(line(p, str(p), VH - 66.8), bottom=VH - 57.8) for p in (8, 9, 10)]
    got = find([vii] + peers, {7: 'vii', 8: '8', 9: '9', 10: '10'})
    assert [x['group'] for x in got if x['page'] == 7] == ['outside']
    assert got[0]['edges'] == 'glyph top 66.8 pt and bottom 57.8 pt above the page bottom'
    assert not find([vii] + peers[:2], {7: 'vii'})                                     # only 2 others at that height
    assert [x['group'] for x in find([line(1, '1', 30)], {1: '1'})] == ['probable']      # top band: top 30 pt


def test_the_last_line_in_the_bottom_12_percent_is_inside_the_band_rules_area():
    """137b: the band is lib/bands.py's, the one area band rules reach; dakine's "vii" as the page's last line (glyph top 66.8 pt
    above the bottom, inside 12 % of 648 pt) is a rule's to hide, so it is a candidate as it is, never "outside"."""
    chars = [{'text': c, 'x0': 300 + 5 * i, 'x1': 305 + 5 * i, 'top': VH - 66.8, 'bottom': VH - 57.8, 'size': 9, 'mcid': 0}
             for i, c in enumerate('vii')]
    x = N.zone_line(chars, 7, 0, VH, (100.0, VH - 66.8))                               # the page's last line
    assert x['last'] and not x['first'] and N.in_band(x)
    assert [g['group'] for g in find([x], {7: 'vii'})] == ['probable']
    assert not N.in_band(N.zone_line(chars, 7, 0, VH, (100.0, VH - 40.0)))               # a line below it: not the last line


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


def test_lines_that_only_look_like_page_numbers_are_listed_not_hidden():
    """61b and 62c's cases: a chapter number equal to its folio near the top, a "Part I" numeral, two numbers in one band and a
    table of numbers at the foot are all listed for a person; the module has no way to hide anything."""
    got = find([line(1, '1', 40, size=20), line(2, 'I', 40), line(3, '12', 630, mcid=0), line(3, '14', 620, mcid=1)],
               {1: '1', 2: 'i', 3: '3'})
    assert [(x['page'], x['group']) for x in got] == [(1, 'probable'), (2, 'probable'), (3, 'mismatch'), (3, 'mismatch')]
    src = open(N.__file__, encoding='utf-8').read()
    assert 'pikepdf' not in src and 'Artifact' not in src.replace("c.get('tag') == 'Artifact'", '')    # reads only; writes nothing
