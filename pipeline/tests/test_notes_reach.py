"""The endnotes past the pages the AI named, and those at chapters' ends outside them (#227): lib/notelines.py reach(), apply.py's
_nl_reach(), verify.py's reading of the same pages, and what review.md and "Deferred by the Pipeline" say. Made-up lines and tiny
made-up PDFs, no book content.

    python -m pytest tests/test_notes_reach.py -q
"""

import re

import pdfplumber, pikepdf
import pytest

from test_chapter_notes import ONE, A8, G8, body, h, then
from test_contents_lines import doc, shape
from test_notelines import (
    D,
    HEAD,
    I,
    M,
    N,
    PROSE,
    SR,
    W,
    X,
    case,
    cite,
    counted,
    items,
    longs,
    nb,
    plain,
    read,
    said,
    setk,
    tags,
    two,
    twos,
)

RANGE = {'sections': {'notes_pages': [2, 2]}}
BASE = {9: HEAD + longs(1, 12)}


def shop(a, b):
    return [(I, f'{i}. Buy the {W[i % 10]} and the {W[i * 3 % 10]}.') for i in range(a, b + 1)]


def bib(a, b):
    return [
        (I, f'{i}. Hill, A. The {W[i % 10]} {W[i * 3 % 10]}. Harbor: River Press, 19{i % 90 + 10}.')
        for i in range(a, b + 1)
    ]


# ------------------------------------------------------------------ how far the count goes
@pytest.mark.parametrize(
    'page,heads,notes,cut,why',
    [
        (longs(13, 20), (), 8, False, None),  # the rest of the notes
        (
            longs(13, 20) + [(M, 'Chapter 2', 20)] + longs(1, 8),
            (),
            16,
            False,
            None,
        ),  # a new count under a chapter's name
        (
            longs(13, 20) + [(M, 'The Stone Harbor', 20)] + longs(1, 8),
            (),
            16,
            False,
            None,
        ),  # … or its title in the contents
        (longs(13, 20) + [(M, 'Bibliography', 20)] + bib(1, 8), (), 8, True, 'back_matter'),
        (longs(13, 20) + [(M, 'Works Consulted', 20)] + bib(1, 8), ('Works Consulted',), 8, True, 'back_matter'),
        (longs(13, 20) + [(M, 'Exercises', 20)] + shop(1, 6), ('Exercises',), 8, True, 'heading'),
        (
            longs(13, 20) + [(M, 'Things To Do', 20)] + shop(21, 26),
            (),
            8,
            True,
            'heading',
        ),  # a title with no tag, whose list goes on
        (
            longs(13, 20) + [(M, PROSE + '.', 20)] + shop(1, 6),
            (),
            8,
            True,
            'text',
        ),  # a new count under a line that names no chapter
        (longs(13, 20) + shop(1, 6), (), 8, True, 'restart'),  # … and under nothing
    ],
)
def test_the_count_is_followed_to_what_ends_it(page, heads, notes, cut, why):
    r = read({**BASE, 10: page}, heads=heads, last=9)
    w = N.reach(r, 9, {N.title_key('The Stone Harbor')})
    e = w['ends'][0]
    assert (e['page'], e['notes'], bool(e['cut']), (w['stop'] or {}).get('why')) == (10, notes, cut, why)


def test_with_nothing_after_them_the_notes_end_where_the_ai_said():
    r = read({**BASE, 10: [(M, PROSE + '.')] * 3 + shop(1, 6)}, last=9)
    assert N.reach(r, 9)['ends'][0] == {'page': 9, 'cut': None, 'notes': 0}


@pytest.mark.parametrize(
    'page,heads',
    [
        (longs(13, 20) + [(M, PROSE + '.', 20)] + longs(1, 8), ()),  # a chapter's notes under a title nothing names
        (longs(13, 20) + [(M, 'The Lower Garden', 20)] + longs(1, 8), ('The Lower Garden',)),
        (longs(13, 20) + [(M, 'Bibliography of Harbor Songs', 20)] + longs(1, 8), ('Bibliography of Harbor Songs',)),
    ],
)
def test_on_the_named_pages_a_new_count_or_a_heading_ends_nothing(page, heads):
    w = N.reach(read({**BASE, 10: page}, heads=heads, last=10), 10)
    assert w['ends'] == [{'page': 10, 'cut': None, 'notes': 0}] and w['stop'] is None


def test_a_bibliography_ends_them_on_the_named_pages_unless_a_chapters_notes_follow():
    end = longs(13, 20) + [(M, 'Bibliography', 20)] + bib(1, 4)
    w = N.reach(read({**BASE, 10: end}, last=10), 10)
    assert w['ends'][0]['cut'] and w['stop']['why'] == 'back_matter'
    w = N.reach(read({**BASE, 10: end + [(M, 'Chapter 2', 20)] + longs(1, 8)}, last=10), 10)
    assert w['ends'][0]['cut'] is None and w['stop'] is None


@pytest.mark.parametrize(
    'title', ['Bibliography', '^Bibliography', '* Bibliography', 'Works Consulted', 'Suggested Readings']
)
def test_a_mark_misread_before_the_title_does_not_hide_a_bibliography(title):
    """The contents page names it too, which doesn't make it a chapter."""
    w = N.reach(
        read({**BASE, 10: longs(13, 20) + [(M, title, 20)] + bib(1, 8)}, heads=(title,), last=9),
        9,
        {N.title_key('Bibliography')},
    )
    assert (w['ends'][0]['notes'], w['stop']['why']) == (8, 'back_matter')


# ------------------------------------------------------------------ lists that are no notes, right after the last one (B1.3-2, B1.3-3)
def gloss(a, b):
    return [
        (I, f'{i}. {W[i % 10].title()}: a word for the {W[i * 3 % 10]} of the old harbor.') for i in range(a, b + 1)
    ]


def toc(a, b):
    return [(I, f'{i}. The {W[i % 10].title()} and the {W[i * 3 % 10].title()} .... {i * 12}') for i in range(a, b + 1)]


SHORT = [
    (I, f'{x} {y}')
    for x, y in (
        ('ABH', 'Archive of the Bay of Hills'),
        ('CPR', 'Copper River Papers'),
        ('DHM', 'Diary of the Harbor Master'),
        ('GWL', 'Garden Letters'),
    )
]
YEARS = [(I, f'{y} The {W[y % 10]} was built by the {W[y * 3 % 10]}.') for y in range(1868, 1880, 2)]
WORKS = [(M, f'Hill, A. {1950 + i}. The {W[i % 10].title()}. Harbor: River Press.') for i in range(8)]
LISTS = {
    'numbered glossary': ('Glossary', gloss),
    'numbered appendix': ('Appendix A', shop),
    'appendix with a name': ('Appendix B: The Survey', shop),
    'plain appendix': ('Appendix', shop),
    'abbreviations': ('List of Abbreviations', SHORT),
    'numbered abbreviations': ('Abbreviations Used in the Notes', gloss),
    'chronology': ('Chronology', YEARS),
    'numbered bibliography': ('Bibliography', bib),
    'author-date list': ('Works Cited', WORKS),
    'exercises': ('Exercises', shop),
    'contents': ('Contents', toc),
    'the next chapter': ('The Copper Lantern', [(I, PROSE.capitalize() + '.')] + [(M, PROSE)] * 5),
}


@pytest.mark.parametrize('noted', [(), (10, 11)], ids=['', 'Notes running head'])
@pytest.mark.parametrize('title', ['tagged', 'untagged', 'missing'])
@pytest.mark.parametrize('what', LISTS)
def test_a_list_right_after_the_last_note_is_never_notes(what, title, noted):
    """On the page of the last note and on the next one, its numbers from 1 or going on from the notes', its title in a heading's tag, in none, or not there."""
    t, items_ = LISTS[what]
    for first in (1, 21) if callable(items_) else (1,):
        ls = items_(first, first + 7) if callable(items_) else items_
        after = ([(M, t, 20)] if title != 'missing' else []) + [(*ls[0], 20 if title == 'missing' else 0)] + ls[1:]
        for pages in ({10: longs(13, 20) + after}, {10: longs(13, 20), 11: after}):
            pages = {p: [(M, f'NOTES 2{p}')] * (p in noted) + x for p, x in pages.items()}
            r = read({**BASE, **pages}, heads=(t,) if title == 'tagged' else (), last=9)
            w = N.reach(r, 9, {N.title_key('The Stone Harbor')}, noted)
            e = w['ends'][0]
            assert (e['page'], e['notes']) == (10, 8) and (e['cut'] or 11 in pages), (first, w)
            if e['cut']:
                assert (
                    e['cut'][2] == [l['top'] for l in r['read'] + r['not_read'] if l['pg'] == 10][17 if noted else 16]
                ), w  # right after note 20's second line


def test_a_chapters_notes_under_a_notes_running_head_still_go_on():
    """There a chapter's title that nothing names, or none at all, is fine: what follows looks and reads like the notes."""
    for t in ([(M, 'The Lower Garden', 20)], []):
        r = read(
            {**BASE, 10: [(M, 'NOTES 210')] + longs(13, 20) + t + longs(1, 8)}, heads=('The Lower Garden',), last=9
        )
        assert N.reach(r, 9, (), (10,))['ends'][0] == {'page': 10, 'cut': None, 'notes': 16}
        assert N.reach(r, 9)['ends'][0]['notes'] == 8  # without the running head they stop there


def test_the_new_stops_end_nothing_on_the_named_pages():
    """Stricter stops there lost 121 of 126 notes in one book."""
    for t in ('Appendix A', 'Glossary', 'Chronology'):
        w = N.reach(read({**BASE, 10: longs(13, 20) + [(M, t, 20)] + shop(1, 8)}, heads=(t,), last=10), 10)
        assert w['ends'] == [{'page': 10, 'cut': None, 'notes': 0}] and w['stop'] is None


def test_the_titles_of_lists_that_are_no_works():
    from lib import backmatter as BM

    for t in (
        'Glossary',
        'GLOSSARY OF TERMS',
        'Appendix',
        'Appendix A',
        'Appendix B: The Survey',
        'Appendices',
        'Abbreviations',
        'List of Abbreviations',
        'Abbreviations and Acronyms',
        'Abbreviations Used in the Notes',
        'Chronology',
        'A Brief Chronology',
        'Chronology of Events',
        'Timeline',
    ):
        assert BM.list_title(t), t
    for t in (
        'Chapter 3',
        'Part II',
        'The Copper Lantern',
        'Appendix to the Journals of the House',
        'Notes to Appendix A',
        'Chronology and Power in the Harbor',
        'See the glossary.',
        '',
    ):
        assert not BM.list_title(t), t


def test_no_note_runs_on_for_pages():
    r = read(
        {
            **BASE,
            10: longs(13, 14) + [(M, PROSE)] * 30,
            11: [(M, PROSE)] * 30,
            12: [(M, PROSE)] * 30,
            13: [(M, PROSE)] * 30,
        },
        last=9,
    )
    g = max(r['groups'], key=lambda g: r['read'][g['paras'][-1][-1]]['pg'] if g['paras'] else 0)
    w = N.reach(r, 9)
    assert w['ends'][0]['page'] <= g['page'] + 2


def test_every_stop_has_words():
    import ast

    lib = open(N.__file__, encoding='utf-8').read()
    codes = set()
    for node in ast.walk(ast.parse(lib[lib.index('def reach(') : lib.index('def _title_line(')])):
        said = node.value if isinstance(node, ast.Return) else None
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == 'stop':
            said = node.value.elts[-1] if isinstance(node.value, ast.Tuple) else None  # stop = where, 'code'
        for part in [said.body, said.orelse] if isinstance(said, ast.IfExp) else [said]:  # 'code' if … else None
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                codes.add(part.value)
    assert codes == set(N.REACH_SAID) and not [w for w in N.REACH_SAID.values() if '_' in w or w.endswith('.')]


# ------------------------------------------------------------------ in a PDF
def L_(a, b, page, name):
    return items(twos(a, b), [3, 9], page, name)


A, GA = L_(1, 15, 2, 'a')
B, GB = L_(16, 24, 3, 'b')
C, GC = L_(1, 9, 4, 'c')
Z, GZ = L_(1, 9, 5, 'z')
H1 = {'S': 'H1', 'text': 'Notes', 'page': 2}
GO = [H1] + A + B + [h('Chapter Two', 4)] + C  # the AI names page 2 only
GALL = {**GA, **GB, **GC}


def opens(pdf):
    return [said(pdf, e)[0].split('.')[0] for e in tags(pdf)]


def nums(*r):
    return [str(i) for a, b in r for i in range(a, b + 1)]


@pytest.mark.parametrize('wo', [RANGE, {'sections': {'notes_pages': [2, 2], 'index_from': 4}}])
def test_the_notes_past_the_named_pages_are_built_to_the_bibliography(tmp_path, wo):
    """The start of the index the AI gave is no limit either, where the count plainly goes on past it."""
    end = [h('Bibliography', 5, 'H1')] + Z
    pdf, nl, ver = case(tmp_path, GO + end, wo, groups={**GALL, **GZ})
    assert opens(pdf) == nums((1, 24), (1, 9)) and [said(pdf, e) for e in tags(pdf)][14:16] == [
        plain(two(15)),
        plain(two(16)),
    ]
    assert (
        (nl['pages'], nl['named'], nl['read_on']) == ([2, 4], [2, 2], {'pages': [3, 4], 'notes': 18})
        and nl['stopped']['why'] == 'back_matter'
        and 'reach_failed' not in nl
    )
    assert (
        len(tags(pdf, 'L')) == 1 and ver['note_lines']['problems'] == [] and ver['note_lines']['note_tags'] == 33
    )  # the bibliography's list is as it was


def label(t, p):
    return {'S': 'P', 'text': t, 'page': p}


def test_a_chapters_short_title_is_known_under_a_label_that_was_joined_to_it(tmp_path):
    """The notes say "Harbor", the chapter's heading "CHAPTER 2 Harbor"."""
    blocks = [label('CHAPTER 2', 1), h('Harbor', 1, 'H1'), body(1), H1] + A + B + [h('Harbor', 4)] + C
    pdf, nl, ver = case(tmp_path, blocks + [h('Bibliography', 5, 'H1')] + Z, RANGE, groups={**GALL, **GZ})
    assert opens(pdf) == nums((1, 24), (1, 9)) and nl['read_on']['pages'] == [3, 4]
    assert said(pdf, tags(pdf, 'H1')[0]) == ['CHAPTER 2', 'Harbor'] and ver['note_lines']['problems'] == []


def test_a_title_that_two_labels_stand_above_names_no_chapter(tmp_path):
    parts = [label('PART ONE', 1), h('Exercises', 1), body(1), label('PART TWO', 1), h('Exercises', 1), body(1)]
    pdf, nl, _ = case(tmp_path, parts + [H1] + A + B + [h('Exercises', 4)] + C, RANGE, groups=GALL)
    assert opens(pdf) == nums((1, 24)) and nl['stopped']['text'] == 'Exercises'
    assert [said(pdf, e)[0] for e in tags(pdf, 'H2')][:2] == ['PART ONE', 'PART TWO']


def test_a_notes_heading_on_the_page_before_is_seen_under_its_label(tmp_path):
    blocks = [body(1), label('APPENDIX B', 1), h('Notes on the Text', 1, 'H1')] + A + B
    pdf, nl, _ = case(tmp_path, blocks, RANGE, groups={**GA, **GB})
    assert nl['headed'] and said(pdf, tags(pdf, 'H1')[0]) == ['APPENDIX B', 'Notes on the Text']


def test_the_notes_end_in_mid_page_where_the_bibliography_begins(tmp_path):
    B1, g1 = L_(16, 20, 3, 'b')
    Z1, gz = L_(1, 6, 3, 'z')
    pdf, nl, ver = case(tmp_path, [H1] + A + B1 + [h('Bibliography', 3, 'H1')] + Z1, RANGE, groups={**GA, **g1, **gz})
    assert (
        opens(pdf) == nums((1, 20))
        and nl['ends_at'][0] == 3
        and len(tags(pdf, 'L')) == 1
        and ver['note_lines']['problems'] == []
    )


def test_a_bibliography_inside_the_named_pages_is_not_built_as_notes(tmp_path):
    pdf, nl, _ = case(
        tmp_path,
        [H1] + A + [h('Bibliography', 3, 'H1')] + L_(1, 9, 3, 'z')[0],
        {'sections': {'notes_pages': [2, 3]}},
        groups={**GA, **L_(1, 9, 3, 'z')[1]},
    )
    assert (
        opens(pdf) == nums((1, 15))
        and len(tags(pdf, 'L')) == 1
        and nl['named'] == [2, 3]
        and nl['stopped']['page'] == 3
        and 'read_on' not in nl
    )


@pytest.mark.parametrize('env', [{'APPLY_NOTES_REACH': 'off'}, None])
def test_what_cannot_be_moved_past_the_named_pages_leaves_theirs_as_they_are_today(tmp_path, env):
    """Spoken text on page 3 refuses that page, never the named ones; the notes there are told, as with the switch off."""
    pdf, nl, ver = case(
        tmp_path, [H1] + A + B, RANGE, groups={**GA, **GB}, env=env, mod=setk(2, '/ActualText', 'said')
    )  # the list on page 3
    assert (
        opens(pdf) == nums((1, 15))
        and nl['pages'] == [2, 2]
        and 'named' not in nl
        and nl['after']['notes'] == 9
        and ver['note_lines']['problems'] == []
    )


def test_a_first_number_misread_past_the_named_pages_loses_none_of_theirs(tmp_path):
    B3, g3 = items(
        [(X, 'l6 the river and the old road that ran beside the'), (D, 'harbor in the winter of the year, p. 62.')]
        + twos(17, 30),
        [3, 9],
        3,
        'b',
    )
    pdf, nl, ver = case(tmp_path, [H1] + A + B3, RANGE, groups={**GA, **g3})
    assert opens(pdf)[:14] == nums((1, 14)) and nl['notes'] >= 14 and ver['note_lines']['problems'] == []


def test_the_notes_are_followed_past_twelve_pages(tmp_path):
    bl, gr = [H1] + A, dict(GA)
    for k in range(15):
        b, g = items(twos(16 + 3 * k, 18 + 3 * k), [2], 3 + k, f'p{k}-')
        bl += b
        gr.update(g)
    pdf, nl, _ = case(tmp_path, bl + [h('Index', 18, 'H1')] + [body(18)], RANGE, groups=gr, n=19)
    assert nl['pages'] == [2, 17] and nl['notes'] == 60


def links(path, *wants):
    """Adds a link over each text: (page, text, the page it leads to)."""

    def f(pdf):
        with pdfplumber.open(path) as p:
            for pno, t, to in wants:
                pg = p.pages[pno - 1]
                ws = pg.search(re.escape(t))
                w = ws[0]
                H = float(pg.height)
                a = pikepdf.Dictionary(
                    Type=pikepdf.Name.Annot,
                    Subtype=pikepdf.Name.Link,
                    Rect=[w['x0'] - 1, H - w['bottom'] - 1, w['x1'] + 1, H - w['top'] + 1],
                    Dest=pikepdf.Array([pdf.pages[to - 1].obj, pikepdf.Name.Fit]),
                )
                obj = pdf.pages[pno - 1].obj
                obj.Annots = pikepdf.Array([*(obj.get('/Annots') or []), pdf.make_indirect(a)])

    return f


@pytest.mark.parametrize('env', [{'APPLY_NOTES_REACH': 'off'}, None])
def test_links_in_and_to_the_added_notes_are_described_as_links_of_notes(tmp_path, env):
    """They are described before the notes past the range are found; those below the last note keep what they had."""
    B1, g1 = L_(16, 20, 3, 'b')
    Z1, gz = L_(1, 6, 3, 'z')
    bl = [{'S': 'P', 'text': 'Body text of page 1', 'page': 1}, H1] + A + B1 + [h('Bibliography', 3, 'H1')] + Z1
    pdf, nl, _ = case(
        tmp_path,
        bl,
        RANGE,
        groups={**GA, **g1, **gz},
        env=env,
        mod=links(tmp_path / 'b.pdf', (1, 'page 1', 3), (3, '17', 1), (3, 'Bibliography', 1)),
    )
    got = [str(a.Contents) for p in (1, 3) for a in pdf.pages[p - 1].Annots]
    assert (
        got[2] == 'Bibliography'
        and (got[:2] == ['Note 1', 'Note 17: back to the reference in the text']) == (env is None)
        and (nl.get('read_on') or {}).get('links') == (None if env else 2)
    )


# ------------------------------------------------------------------ the chapters outside the range
def test_the_notes_at_a_chapters_end_outside_the_range_are_built_too(tmp_path):
    B4, g4 = items(twos(1, 6), [3], 6, 'b')
    wo = {'sections': {'notes_pages': [6, 6]}}
    bl = ONE + A8 + then(3) + [h('Notes', 6, 'H1')] + B4
    pdf, nl, ver = case(tmp_path, bl, wo, groups={**G8, **g4})
    assert (nl['pages'], nl['notes'], nl['chapter_notes']['notes']) == ([6, 6], 6, 8) and opens(pdf) == nums(
        (1, 8), (1, 6)
    )
    x = ver['structure_rules']['notes_built']
    assert (x['notes'], x['at_chapters']['notes'], x['at_chapters']['on']) == (6, 8, [2])
    assert ver['note_lines']['problems'] == [] and ver['note_lines']['chapters'][0]['problems'] == []


def test_a_chapters_notes_that_run_into_the_range_are_told(tmp_path):
    B5, g5 = items(twos(9, 16), [3], 3, 'b')
    pdf, nl, _ = case(tmp_path, ONE + A8 + B5, {'sections': {'notes_pages': [3, 3]}}, groups={**G8, **g5})
    (s,) = nl['chapter_notes']['sections']
    assert s['refused']['why'] == 'runs_into_range' and s['read'] == 8 and s['notes'] == 0


# ------------------------------------------------------------------ what is said
def test_both_parts_are_told_with_their_own_pages(tmp_path):
    from test_band_whole_lines import report

    ch = {'chapters': True, 'notes': 8, 'sections': [{'heading': 'NOTES', 'pages': [1, 1], 'notes': 8}]}
    log = {
        'note_lines': {
            'pages': [1, 2],
            'named': [1, 1],
            'notes': 24,
            'headed': True,
            'read_on': {'pages': [2, 2], 'notes': 9},
            'chapter_notes': ch,
        }
    }
    md, _ = report(tmp_path, [], log)
    assert (
        '- PDF 2: 9 of these notes begin after PDF 1, the last page the AI named.' in md
        and 'Endnotes Read from Their Printed Lines (24 built)' in md
    )
    assert (
        'Endnotes At the Ends of Chapters Read from Their Printed Lines (8 built)' in md
        and 'Outside the pages the AI named as the book\'s notes: under each "Notes" heading' in md
    )
    (tmp_path / 'c').mkdir()
    md, _ = report(
        tmp_path / 'c',
        [],
        {
            'note_lines': {
                'pages': [1, 1],
                'named': [1, 2],
                'notes': 9,
                'headed': True,
                'stopped': {'page': 2, 'why': 'back_matter', 'text': 'Bibliography'},
            }
        },
    )
    assert '- PDF 2: the notes were taken to end here, before the last page the AI named, because a bibliography' in md


def test_the_counted_items_and_the_ai_item_name_the_right_part():
    both = nb(
        named=[20, 22],
        left=[24],
        at_chapters={**nb(pages=[5, 9], on=[5, 9], chapters=2, tag_pages=[5, 9], notes=8, maybe=[9])['notes_built']},
    )
    a, b = counted(both)
    assert a['pages'] == [24] and '90 on PDF 20–24' in a['what'] and b['pages'] == [9] and '8 on' in b['what']
    ds = [
        {'what': 'Endnotes are tagged as lists', 'pages': [22, 22]},
        {'what': 'The notes at the end of the chapter are a list', 'pages': [5, 5]},
        {'what': 'Notes tagged as lists', 'pages': [7, 7]},
    ]
    assert (
        SR.notes_said(both, ds) == [0, 1]
        and 'tagged 90 notes' in SR.page_notes(both, ds)[0]
        and 'at the ends of 2 chapters' in SR.page_notes(both, ds)[1]
    )
    x = counted(nb(not_followed=True))[0]
    assert x['pages'] == [24] and 'the pages after PDF 24 could not be checked for more notes' in x['why']
    assert 'after the last note tagged' in counted(nb(named=[20, 22], after={'notes': 9, 'pages': [25, 25]}))[0]['why']
