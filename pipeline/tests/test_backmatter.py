"""test_backmatter.py: #209 (Executor: recognize Index and Bibliography structure by shape and tag Index / BibEntry).
lib/backmatter.py's detection on made-up blocks, then apply.py + verify.py on tiny made-up PDFs (no book content).

    python -m pytest tests/test_backmatter.py -q
"""

import os, re, sys, json, pathlib
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import backmatter as BM, labeljoin as LJ  # noqa: E402
import hyphenpdf  # noqa: E402
from test_hyphens import run, spans, WHOLE  # noqa: E402

CITES = [
    'Abe, K. 1998. Tales of the Coast. Honolulu: Coast Press.',
    'Baker, L. 2004. "Old Roads." Journal of Roads 12: 4-19.',
    'Chang, M. 1987. Field Notes. Tokyo: North Books.',
    '------. 1990. More Field Notes. Tokyo: North Books.',
    'Davis, P., ed. 2011. A Reader. New York: Hill.',
    'Evans, R. 1975. The Sea Wall. London: Grey.',
]
IDX = [
    'abalone, 12, 45-47',
    'Abe, Kenji, 88',
    'adzes, 101-3; stone, 104',
    'agriculture. See farming',
    'Ala Moana, 7, 19',
    'anchors, 230n4',
    'Aotearoa, 61-62',
    'archives, 14, 77, 140',
    'axes, 33',
    'ayu, 205',
]
PROSE_LINE = 'This chapter returns to the archive of 1921 and the questions it leaves open for readers. '
PROSE = (PROSE_LINE * 9).strip()


def blk(kind, style='P', page=50, level=None, custom=False, spoken=False):
    return {'kind': kind, 'style': style, 'page': page, 'level': level, 'custom': custom, 'spoken': spoken}


def plan(rows, npages=100, toc=(), running=None):
    blocks = [r[0] for r in rows]
    texts = [r[1] for r in rows]
    return BM.plan(blocks, npages, lambda i: texts[i], toc, running=running)


# ------------------------------------------------------------------ lib/backmatter: the rules
def test_old_style_digits_read_as_digits():
    assert BM.norm('Smith 19. Title.') == 'Smith 1978. Title.' and BM.bib_signal('Smith .')


def test_headings():
    for t in (
        'Bibliography',
        'Works Cited',
        'WORKS CITED',
        'References',
        '12. References',
        'Selected Bibliography',
        'Literature Cited',
    ):
        assert BM.heading_kind(t) == 'bib', t
    for t in ('Index', 'Index to Loanwords', 'Subject Index', 'General Index', 'INDEX'):
        assert BM.heading_kind(t) == 'index', t
    for t in ('Index: Tools to Use xv', 'References to the Past', 'Indexing the Archive', 'Notes'):
        assert BM.heading_kind(t) is None, t


def test_tier1_bibliography_runs_and_their_sizes():
    rows = (
        [(blk('head', 'H2', level=2), 'Works Cited')]
        + [(blk('entry', 'BIB', custom=True), c) for c in CITES[:4]]
        + [(blk('entry'), 'A body paragraph.')]
        + [(blk('entry', 'dev_pbib', custom=True), c) for c in CITES[4:]]
    )
    r = plan(rows)
    assert [(s['kind'], s['tier'], s['wrap']) for s in r['sections']] == [('bib', 1, [1, 2, 3, 4])]
    assert r['refused'] == [
        {'kind': 'bib', 'tier': 1, 'heading': None, 'page': 50, 'why': 'too_few_entries', 'entries': 2}
    ]


def test_tier1_chapter_end_works_cited_in_the_front_pages_is_kept():
    """sands: the first WORKS CITED is on p.21 of 329; the front-matter guard is for tier 2 only."""
    rows = [(blk('head', 'H2', page=21, level=2), 'WORKS CITED')] + [
        (blk('entry', 'dev_pbib', page=21, custom=True), c) for c in CITES
    ]
    r = plan(rows, npages=329)
    assert [(s['tier'], len(s['wrap'])) for s in r['sections']] == [(1, 6)] and not r['refused']


def test_tier1_index_is_never_joined_to_a_stray_styled_line():
    rows = (
        [(blk('entry', 'IX', page=5, custom=True), 'Index: Tools to Use xv')]
        + [(blk('entry', page=p), 'Body text.') for p in range(6, 90)]
        + [(blk('head', 'H1', page=90, level=1), 'Index')]
        + [(blk('entry', 'IX', page=90 + i // 4, custom=True), t) for i, t in enumerate(IDX)]
    )
    r = plan(rows, npages=100)
    (s,) = r['sections']
    assert s['kind'] == 'index' and s['head'] == 85 and s['members'] == list(range(85, 96)) and s['entries'] == 10
    assert r['refused'][0]['why'] == 'too_few_entries' and r['refused'][0]['page'] == 5


def test_tier1_index_takes_unstyled_lines_and_letter_heads_between():
    rows = (
        [(blk('head', 'H1', level=1), 'Index')]
        + [(blk('entry', 'IX', custom=True), t) for t in IDX[:5]]
        + [(blk('head', 'H4', level=4), 'B'), (blk('entry', 'NormalParagraphStyle', custom=True), 'Bali, 4')]
        + [(blk('entry', 'IXA', custom=True), t) for t in IDX[5:]]
        + [(blk('head', 'H1', level=1), 'About the Author'), (blk('entry'), 'Born in 1950.')]
    )
    (s,) = plan(rows)['sections']
    assert s['members'] == list(range(0, 13)) and s['entries'] == 11


def test_tier2_bibliography_with_a_short_note_first_and_a_subheading():
    rows = (
        [
            (blk('head', 'H1', level=1), 'Bibliography'),
            (blk('entry'), 'Archives consulted are listed last.'),
            (blk('head', 'H2', level=2), 'English Sources'),
        ]
        + [(blk('entry'), c) for c in CITES]
        + [(blk('head', 'H1', level=1), 'Index')]
    )
    (s,) = plan(rows)['sections']
    assert s['kind'] == 'bib' and s['tier'] == 2 and s['wrap'] == list(range(3, 9))


def test_tier2_refusals():
    toc = [(blk('head', 'H1', page=10, level=1), 'Index')] + [(blk('entry', page=10), t) for t in IDX]
    assert plan(toc)['refused'][0]['why'] == 'front_matter'
    early = [(blk('head', 'H2', page=7, level=2), 'Works Cited')] + [
        (blk('entry', page=7), c) for c in CITES
    ]  # hawaii3, p.21 of 301
    assert plan(early)['sections'][0]['tier'] == 2 and not plan(early)['refused']
    late = [(blk('head', 'H1', page=60, level=1), 'Index')] + [(blk('entry', page=60), t) for t in IDX]
    assert plan(late, toc=[60])['refused'][0]['why'] == 'front_matter' and plan(late)['sections']
    prose = [(blk('head', 'H1', level=1), 'References')] + [(blk('entry'), PROSE)] * 5
    assert plan(prose)['refused'][0]['why'] == 'prose_length'
    few = [(blk('head', 'H1', level=1), 'Bibliography')] + [(blk('entry'), c) for c in CITES[:3]]
    assert plan(few)['refused'][0]['why'] == 'too_few_entries'
    words = [
        'abaka, n. A plant whose fibre is woven into rope and cloth across the islands and sold in the towns by the bale.'
    ] * 12
    dic = [(blk('head', 'H1', level=1), 'Index')] + [(blk('entry'), w) for w in words]
    assert plan(dic)['refused'][0]['why'] in ('low_signal', 'prose_length') and not plan(dic)['sections']
    nohead = [(blk('head', 'H1', level=1), 'Dictionary')] + [(blk('entry'), w) for w in words]
    assert plan(nohead) == {'sections': [], 'refused': [], 'rebuild': []}


def test_a_code_before_the_number_is_an_index_reference():
    """187c item 3, 188r C4: the code holds a letter. A year, an issue number, a list's number or a numbered citation is no code."""
    for t in (
        'taro, (C1) 345, (H2) 12: planted',
        'taro (L1a) 12; a food',
        'taro, (H2) 12.3 * ; also a gift',
        'taro, (3l) 40. A root',
    ):
        assert BM.index_entry(t) and BM.CODE_REF.search(t), t
    assert not BM.index_signal(
        'taro (L1a) 12. A food'
    )  # a bibliography's checks ask index_signal(), which knows no codes
    for t in (
        'The review, 12 (10) 345. Honolulu',
        'taro (12) 345. More',
        '(12) 345, and the rest',
        'Smith (1978) 34. A note',
        '(1a) first item',
        '(C1) the first text',
        'f(C1) 3. A sum',
        'the fourth (C1) 34567, in all',
    ):
        assert not BM.CODE_REF.search(t), t
    codes = [
        'taro, (C1) 345, (H2) 12: planted',
        'breadfruit (C1) 34. Of the high islands',
        'banyan, (C2) 7.12; as a sign of rank',
        'gourd (H2) 118, a vessel',
    ] * 3
    rows = lambda head, es: [(blk('head', 'H1', level=1), head)] + [(blk('entry'), e) for e in es]
    (s,) = plan(rows('Index', codes))['sections']
    assert (s['kind'], s['entries']) == ('index', 12)
    digits = [e.replace('(C', '(1').replace('(H', '(2') for e in codes]
    assert (
        plan(rows('Index', digits))['refused'][0]['why'] == 'low_signal'
        and not plan(rows('Bibliography', codes))['sections']
    )
    styled = [(blk('entry', 'IX', custom=True), e) for e in codes]
    assert plan(styled)['sections'][0]['tier'] == 1


def test_an_entry_with_spoken_text_or_too_long_is_never_wrapped():
    rows = (
        [(blk('head', 'H1', level=1), 'Bibliography')]
        + [(blk('entry'), c) for c in CITES[:4]]
        + [
            (blk('entry', spoken=True), CITES[4]),
            (blk('entry'), CITES[5] + ' ' + PROSE + PROSE),
            (blk('entry'), '1928.'),
            (blk('entry'), '335'),
        ]
    )
    (s,) = plan(rows)['sections']
    assert s['wrap'] == [1, 2, 3, 4]  # spoken text, prose length, a lone year, a page number: left as they are


def test_a_running_head_split_from_its_page_number_keeps_one_index():
    """#209 testing ground (Sample T4): an auto-tagger kept "INDEX" over every page as a heading, and the page number apart as
    a heading of its own ("1737"); the index is one section, those pages included, not one per page."""
    rows = [(blk('head', 'H1', page=90, level=1), 'INDEX')]
    for p in range(90, 95):
        if p > 90:
            rows += [
                (blk('head', 'H1', page=p, level=1), str(1647 + p)),
                (blk('head', 'P', page=p), 'INDEX'),
            ]  # a P read as a heading
        rows += [(blk('entry', page=p), t) for t in IDX[:4]]
    r = plan(rows, npages=100)
    (s,) = r['sections']
    assert (
        s['kind'] == 'index' and s['members'] == list(range(len(rows))) and s['pages'] == [90, 94] and not r['refused']
    )
    assert (
        BM.inert_heading('1740')
        and BM.inert_heading('xiv')
        and BM.inert_heading('B')
        and not BM.inert_heading('Contributors')
    )
    assert BM.inert_heading('18 13') and BM.inert_heading('459,480-485') and not BM.inert_heading('Hawaii, 1778–1893')
    assert BM.inert_heading('ambigua, 8, 811, 813-814', 'index') and not BM.inert_heading(
        'ambigua, 8, 811, 813-814', 'bib'
    )
    rows[7] = (blk('head', 'H1', page=91, level=1), 'ambigua, 8, 811, 813-814')  # an entry tagged as a heading
    rows[12] = (blk('head', 'H1', page=92, level=1), '18 13')  # an OCR'd page number
    r = plan(rows, npages=100)
    (s,) = r['sections']
    assert s['members'] == list(range(len(rows))) and not r['refused']
    two = (
        [(blk('head', 'H1', page=90, level=1), 'Name Index')]
        + [(blk('entry', page=90), t) for t in IDX]
        + [(blk('head', 'H1', page=92, level=1), 'Subject Index')]
        + [(blk('entry', page=92), t) for t in IDX]
        + [(blk('head', 'H1', page=93, level=1), 'SUBJECT INDEX')]
        + [(blk('entry', page=93), t) for t in IDX]
    )
    assert [(s['heading'], s['pages']) for s in plan(two)['sections']] == [
        ('Name Index', [90, 90]),
        ('Subject Index', [92, 93]),
    ]


def test_a_refused_section_s_running_heads_start_no_section_and_a_shortened_one_continues():
    """#209 testing ground (Sample T3, T2): a refused index's later running heads never make a fragment of their own (one
    could pass the checks alone), and "Bibliography" over every page of a "SELECTED BIBLIOGRAPHY" continues it."""
    rows = (
        [(blk('head', 'H1', page=90, level=1), 'INDEX')]
        + [(blk('entry', page=90), PROSE)] * 3
        + [(blk('head', 'H4', page=91, level=4), 'Index')]
        + [(blk('entry', page=91), t) for t in IDX]
    )
    r = plan(rows)
    assert not r['sections'] and [(x['heading'], x['why']) for x in r['refused']] == [('INDEX', 'prose_length')]
    bib = (
        [(blk('head', 'H1', page=80, level=1), 'SELECTED BIBLIOGRAPHY')]
        + [(blk('entry', page=80), c) for c in CITES[:3]]
        + [(blk('head', 'H3', page=81, level=3), 'Bibliography')]
        + [(blk('entry', page=81), c) for c in CITES[3:]]
    )
    (s,) = plan(bib)['sections']
    assert s['heading'] == 'SELECTED BIBLIOGRAPHY' and s['pages'] == [80, 81] and s['wrap'] == [1, 2, 3, 5, 6, 7]
    assert not BM.repeated_head('Name Index', 'Subject Index', 92, 90) and BM.repeated_head(
        'index', 'Subject Index', 92, 90
    )


def test_an_ocr_garbled_running_head_atop_an_index_page_does_not_end_the_index():
    """Sample T2, T3: "ln~x 418" (H1) at the top of an index page; the index goes on below it. "Plate 1" at the top of the
    next page, with a caption below it, ends the index there."""
    rows = (
        [(blk('head', 'H1', page=90, level=1), 'INDEX')]
        + [(blk('entry', page=90), t) for t in IDX[:5]]
        + [
            (blk('head', 'H1', page=91, level=1), 'ln~x 418'),
            (blk('entry', page=91), 'anchors, 230n4 Aotearoa, 61-62 archives, 14, 77 axes'),
        ]
        + [(blk('entry', page=91), t) for t in IDX[6:]]
        + [
            (blk('head', 'H1', page=92, level=1), 'Plate 1'),
            (blk('entry', page=92), 'A view of the harbour from the hill.'),
        ]
    )
    (s,) = plan(rows)['sections']
    assert s['members'] == list(range(0, 12)) and s['pages'] == [90, 91]


def test_an_index_entry_tagged_as_a_heading_stays_in_when_the_index_s_heading_repeats():
    """Sample T7: "Tree" (H1), a main entry whose subentries carry the page numbers; "INDEX" repeats atop the next page.
    Without the repeat, "About the Authors" after the index still ends it."""
    rows = (
        [(blk('head', 'H1', page=90, level=1), 'INDEX')]
        + [(blk('entry', page=90), t) for t in IDX[:5]]
        + [(blk('head', 'H1', page=90, level=1), 'Tree')]
        + [(blk('entry', page=90), t) for t in ('African tulip, 388', 'bead, 12')]
        + [(blk('head', 'P', page=91), 'INDEX')]
        + [(blk('entry', page=91), t) for t in IDX[5:]]
    )
    (s,) = plan(rows)['sections']
    assert s['members'] == list(range(len(rows))) and s['pages'] == [90, 91]
    end = (
        [rows[0]]
        + [(blk('entry', page=90), t) for t in IDX]
        + [
            (blk('head', 'H1', page=91, level=1), 'About the Authors'),
            (blk('entry', page=91), 'Kim Lee teaches botany, 12 years.'),
        ]
    )
    (s,) = plan(end)['sections']
    assert s['members'] == list(range(11))


def test_a_running_head_the_executor_left_out_carries_the_index_past_an_entry_tagged_as_a_heading():
    """Sample T13: the running heads ("101 Index", "102 INDEX") are left out of the blocks as running heads, so the index's
    heading never repeats among them; an entry tagged H1 ("Koloa mapu (Northern", its page numbers on the next line) still
    stays in when a running head that names the index sits atop this page or the next. Without one, it ends the index."""
    rows = (
        [(blk('head', 'H1', page=90, level=1), 'INDEX')]
        + [(blk('entry', page=90), t) for t in IDX]
        + [(blk('head', 'H1', page=91, level=1), 'Koloa mapu (Northern'), (blk('entry', page=91), 'Pintail), 38')]
        + [(blk('entry', page=92), t) for t in IDX[5:]]
        + [(blk('head', 'H1', page=92, level=1), 'Mamo (Black'), (blk('entry', page=92), 'Mamo), 12, 40')]
    )
    (s,) = plan(rows, running=[(91, '101 Index'), (92, '102 INDEX')])['sections']
    assert s['members'] == list(range(len(rows))) and s['pages'] == [90, 92]
    (s,) = plan(rows)['sections']
    assert s['members'] == list(range(11))
    (s,) = plan(rows, running=[(91, '101 Glossary')])['sections']  # a running head of another section carries nothing
    assert s['members'] == list(range(11))
    assert (
        BM.running_heading('102 INDEX') == 'INDEX'
        and BM.running_heading('Index to Loanwords 183') == 'Index to Loanwords'
    )
    assert BM.running_heading('abalone, 12') is None


def test_end_matter_after_an_index_ends_it():
    """Samples T29, T30: the index runs to the book's end, and the auto-tagger left "ABOUT THE AUTHOR" a P and the
    publisher's series list a heading one level below the index's: both end the index. An index entry that names
    contributors, with its page number, doesn't."""
    series = [
        (blk('head', 'H2', page=93, level=2), 'STUDIES IN OCEAN HISTORY MONOGRAPH SERIES'),
        (blk('entry', page=93), 'Ana Lee, Editor'),
        (blk('entry', page=93), 'No. 1 Tides and Trade, by Ana Lee, 1974'),
        (blk('entry', page=93), 'No. 2 The Reef Line, by Bo Kim, 1975'),
    ]
    rows = (
        [(blk('head', 'H1', page=90, level=1), 'INDEX')]
        + [(blk('entry', page=90 + i // 5), t) for i, t in enumerate(IDX)]
        + [
            (blk('entry', page=92), 'ABOUT THE AUTHOR'),
            (blk('entry', page=92), 'Kim Lee teaches history at a college in Hilo.'),
        ]
        + series
    )
    (s,) = plan(rows)['sections']
    assert s['members'] == list(range(11)) and s['pages'] == [90, 91]
    (s,) = plan(rows[:11] + series)['sections']
    assert s['members'] == list(range(11))
    rows[4] = (blk('entry', page=90), 'contributors, 45')
    (s,) = plan(rows[:11] + series)['sections']
    assert s['members'] == list(range(11))
    assert BM.end_matter('About the Authors') and BM.end_matter('Notes on Contributors') and BM.end_matter('Colophon')
    assert (
        BM.end_matter('Other Books in the Series')
        and not BM.end_matter('contributors, 45')
        and not BM.end_matter('Series')
    )


def test_an_index_entry_cut_at_a_line_end_never_reads_as_a_new_index():
    """Sample T16: an index of titles holds the line "Index of all Grants Issued by the" (a P, a title cut at its line end):
    not a heading, so the index stays one, and an OCR'd page reference tagged H5 ("42OZ") inside it doesn't end it."""
    assert (
        BM.heading_kind('Index of all Grants Issued by the') is None and BM.heading_kind('Index of Places') == 'index'
    )
    assert BM.heading_kind('Index to the') is None and BM.heading_kind('References') == 'bib'
    rows = (
        [(blk('head', 'H1', page=90, level=1), 'Index')]
        + [(blk('entry', page=90), t) for t in IDX[:5]]
        + [(blk('entry', page=91), 'Index of all Grants Issued by the'), (blk('entry', page=91), 'Land Office, 3820')]
        + [(blk('entry', page=91), t) for t in IDX[5:]]
        + [(blk('head', 'H5', page=92, level=5), '42OZ')]
        + [(blk('entry', page=92), t) for t in IDX[:4]]
    )
    (s,) = plan(rows)['sections']
    assert s['members'] == list(range(len(rows))) and s['pages'] == [90, 92]


def test_a_chapter_end_works_cited_still_ends_at_the_next_chapter():
    """The repeated heading continues a section only while nothing ended it: the next chapter's number ("2", a heading that
    no longer ends anything) and title, then that chapter's own Works Cited, are two sections, the chapter left out."""
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'Works Cited')]
        + [(blk('entry', page=20), c) for c in CITES]
        + [(blk('head', 'H1', page=21, level=1), '2'), (blk('head', 'H1', page=21, level=1), 'The Second Shore')]
        + [(blk('entry', page=21 + i), PROSE) for i in range(3)]
        + [(blk('head', 'H2', page=40, level=2), 'Works Cited')]
        + [(blk('entry', page=40), c) for c in CITES]
    )
    r = plan(rows, npages=300)
    assert [(s['head'], s['members'][-1], s['pages']) for s in r['sections']] == [
        (0, 6, [20, 20]),
        (12, 18, [40, 40]),
    ] and not r['refused']


def test_running_heads_are_neither_headings_nor_entries():
    assert (
        BM.running_head('336 Works Cited')
        and BM.running_head('Index to Loanwords 183')
        and BM.running_head('xii Bibliography')
    )
    assert not BM.running_head('Works Cited') and not BM.running_head('abalone, 12') and not BM.running_head('5 6')
    assert (
        BM.heading_kind('IndextoLoanwords') == 'index' and BM.heading_kind('WorksCited') == 'bib'
    )  # one run per word: no spaces


# ------------------------------------------------------------------ apply.py + verify.py on made-up PDFs
def lit(t):
    return '(' + t.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') + ')'


def book(path, npages, blocks, groups=None, rolemap=None, form=False, mcr_pg=True):
    """A tagged PDF of npages pages. blocks: [{'S', 'text' (one run) or 'lines' (one run each), 'page', 'in' (a key of groups, or
    another block's 'key'; default the Document), 'key'}]. groups: {key: {'S', 'in'}}, each placed where its first block is.
    form: each page's text drawn inside one form XObject, its runs marked by MCRs with /Stm (as OCRmyPDF's text layer);
    mcr_pg=False: those MCRs carry no /Pg (each takes its element's page, as an auto-tagger wrote them: Sample T14)."""
    pdf = pikepdf.new()
    helv = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    pages = [pdf.add_blank_page(page_size=(612, 792)) for _ in range(npages)]
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )
    groups = dict(groups or {})
    els = {}

    def el(key, pg):
        if key is None:
            return doc
        if key in els:
            return els[key]
        g = groups[key]
        par = el(g.get('in'), pg)
        e = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name('/' + g['S']), P=par, K=pikepdf.Array())
        )
        par.K.append(e)
        els[key] = e
        return e

    content = {p: ['BT', '/F1 10 Tf', '72 740 Td'] for p in range(1, npages + 1)}
    mc = {p: [] for p in range(1, npages + 1)}
    forms = {p: pdf.make_stream(b'') for p in range(1, npages + 1)} if form else {}

    def kid(m, pg):
        if not form:
            return m
        d = pikepdf.Dictionary(Type=pikepdf.Name.MCR, Stm=forms[pg], MCID=m)
        if mcr_pg:
            d.Pg = pages[pg - 1].obj
        return d

    for b in blocks:
        pg = b.get('page', 1)
        par = el(b.get('in'), pg)
        if b['S'] is None:  # text drawn straight into its container (no element of its own)
            if '/Pg' not in par:
                par.Pg = pages[pg - 1].obj
            for line in b.get('lines') or [b['text']]:
                m = len(mc[pg])
                content[pg] += [f'/Span <</MCID {m}>> BDC', f'{lit(line)} Tj', 'EMC', '0 -13 Td']
                mc[pg].append(par)
                par.K.append(kid(m, pg))
            continue
        e = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name('/' + b['S']),
                P=par,
                Pg=pages[pg - 1].obj,
                K=pikepdf.Array(),
            )
        )
        par.K.append(e)
        if b.get('key'):
            els[b['key']] = e
            groups[b['key']] = {'S': b['S']}
        for line in b.get('lines') or ([b['text']] if b.get('text') else []):
            dx, line, dy = (
                (line + (0,))[:3] if isinstance(line, tuple) else (0, line, 0)
            )  # (dx, text[, dy]): drawn dx points right
            m = len(mc[pg])  #   of the margin, dy above its place
            content[pg] += [f'{dx} {dy} Td'] * bool(dx or dy) + [
                f'/Span <</MCID {m}>> BDC',
                f'{lit(line)} Tj',
                'EMC',
                f'{-dx} {-dy - 13} Td',
            ]
            mc[pg].append(e)
            e.K.append(kid(m, pg))
    nums = []
    for p, pgo in enumerate(pages, 1):
        pgo.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=helv))
        body = '\n'.join(content[p] + ['ET']).encode('cp1252')
        if form:
            fm = forms[p]
            fm.write(body)
            fm.Type = pikepdf.Name.XObject
            fm.Subtype = pikepdf.Name.Form
            fm.BBox = pikepdf.Array([0, 0, 612, 792])
            fm.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=helv))
            fm.StructParents = p - 1
            pgo.obj.Resources.XObject = pikepdf.Dictionary(Fm0=fm)
            pgo.obj.Contents = pdf.make_stream(b'q /Fm0 Do Q')
        else:
            pgo.obj.Contents = pdf.make_stream(body)
            pgo.obj.StructParents = p - 1
        nums += [p - 1, pdf.make_indirect(pikepdf.Array(mc[p]))]
    st.K = pikepdf.Array([doc])
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array(nums))
    st.ParentTreeNextKey = npages
    if rolemap:
        st.RoleMap = pikepdf.Dictionary({'/' + k: pikepdf.Name('/' + v) for k, v in rolemap.items()})
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Synthetic back matter test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path


def go(tmp_path, src, wo=None, env=None):
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(wo or {}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, p, out, env=env)
    run('verify.py', src, out)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and not log['failed'], log['failed']
    assert ver['index']['dangling'] == 0
    return out, log, ver


def shape(path):
    """The Document's tree as nested (S, [kids]) for elements; content kids left out."""
    with pikepdf.open(path) as pdf:
        doc = (
            next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document')
            if isinstance(pdf.Root.StructTreeRoot.K, pikepdf.Array)
            else pdf.Root.StructTreeRoot.K
        )

        def t(e):
            ks = list(e.K) if isinstance(e.get('/K'), pikepdf.Array) else ([e.K] if '/K' in e else [])
            return (str(e.S).lstrip('/'), [t(k) for k in ks if isinstance(k, pikepdf.Dictionary) and '/S' in k])

        return t(doc)


BODY = [
    {'S': 'H1', 'text': 'One', 'page': 1},
    {'S': 'P', 'text': 'Body text of the first chapter, plain and short.', 'page': 1},
    {'S': 'P', 'text': 'More body text on the second page.', 'page': 2},
    {'S': 'P', 'text': 'And on the third.', 'page': 3},
]


def test_bibliography_entries_get_bibentry_in_p_and_in_lbody(tmp_path):
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [{'S': 'P', 'text': c, 'page': 4} for c in CITES[:4]]
        + [
            {'S': 'L', 'key': 'L1', 'page': 5},
            {'S': 'LI', 'key': 'LI1', 'in': 'L1', 'page': 5},
            {'S': 'LBody', 'in': 'LI1', 'text': CITES[4], 'page': 5},
            {'S': 'LI', 'key': 'LI2', 'in': 'L1', 'page': 5},
            {'S': 'LBody', 'in': 'LI2', 'text': CITES[5], 'page': 5},
        ]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    s, ks = shape(out)
    assert ks[4:] == [
        ('H1', []),
        *[('P', [('BibEntry', [])])] * 4,
        ('L', [('LI', [('LBody', [('BibEntry', [])])])] * 2),
    ]
    bm = log['backmatter']
    assert bm['bib_entries'] == 6 and bm['index_sections'] == 0 and bm['sections'][0]['tier'] == 2 and 'seconds' in bm
    assert ver['backmatter'] == {
        'bib_entries': 6,
        'index_sections': 0,
        'in_original': {'bib_entries': 0, 'index_sections': 0},
        'problems': 0,
        'problem_examples': [],
        'matches_apply': True,
    }


def test_an_index_across_page_containers_is_one_index(tmp_path):
    groups = {f'A{p}': {'S': 'Art'} for p in range(1, 7)}
    bl = (
        [dict(b, **{'in': f'A{b["page"]}'}) for b in BODY]
        + [
            {'S': 'P', 'text': 'Fourth page.', 'page': 4, 'in': 'A4'},
            {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'A5'},
        ]
        + [{'S': 'P', 'text': t, 'page': 5 + (i > 5), 'in': f'A{5 + (i > 5)}'} for i, t in enumerate(IDX)]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 6, bl, groups))
    s, ks = shape(out)
    assert [k[0] for k in ks] == ['Art', 'Art', 'Art', 'Art', 'Index'] and [k[0] for k in ks[4][1]] == ['Art', 'Art']
    assert (
        log['backmatter']['index_sections'] == 1
        and ver['backmatter']['problems'] == 0
        and ver['backmatter']['index_sections'] == 1
    )


@pytest.mark.parametrize(
    'title, texts, found', [('Bibliography', CITES, (6, 0)), ('Index', IDX, (0, 1))], ids=['bibliography', 'index']
)
def test_a_label_above_the_title_does_not_hide_the_section(tmp_path, title, texts, found):
    """The label stays a paragraph: "APPENDIX B Bibliography" would name no section (lib/labeljoin.py)."""
    bl = BODY + [{'S': 'P', 'text': 'APPENDIX B', 'page': 5}, {'S': 'H1', 'text': title, 'page': 5}]
    out, log, _ = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl + [{'S': 'P', 'text': t, 'page': 5} for t in texts]))
    assert (log['backmatter']['bib_entries'], log['backmatter']['index_sections']) == found
    assert 'joined' not in log and [row['why'] for row in log['label_joins']['refused']] == [LJ.SECTION]


def test_an_index_inside_one_section_is_wrapped_there(tmp_path):
    groups = {'S1': {'S': 'Sect'}}
    bl = (
        BODY
        + [
            {'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'},
            {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'},
        ]
        + [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl, groups))
    s, ks = shape(out)
    assert ks[-1][0] == 'Sect' and [k[0] for k in ks[-1][1]] == ['P', 'Index'] and len(ks[-1][1][1][1]) == 11


def test_an_index_starting_in_a_container_with_body_text_is_tagged_in_two_places(tmp_path):
    """fix 4 (fishers): the index begins in a Sect that also holds the last chapter's text; that part is wrapped in place, the
    Sect after it whole. The chapter's text stays where it is, outside both."""
    groups = {'S1': {'S': 'Sect'}, 'S2': {'S': 'Sect'}}
    bl = (
        BODY
        + [
            {'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'},
            {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'},
        ]
        + [{'S': 'P', 'text': t, 'page': 5 + (i > 4), 'in': 'S1' if i <= 4 else 'S2'} for i, t in enumerate(IDX)]
    )
    src = book(str(tmp_path / 'a.pdf'), 6, bl, groups)
    out, log, ver = go(tmp_path, src)
    s, ks = shape(out)
    assert ks[4] == ('Sect', [('P', []), ('Index', [('H1', [])] + [('P', [])] * 5)])
    assert ks[5] == ('Index', [('Sect', [('P', [])] * 5)])
    bm = log['backmatter']
    assert bm['index_sections'] == 1 and bm['index_tags'] == 2 and bm['sections'][0]['index_tags'] == 2
    assert (
        ver['backmatter']['index_sections'] == 2
        and ver['backmatter']['matches_apply'] is True
        and ver['backmatter']['problems'] == 0
    )


def test_an_index_sharing_a_list_with_other_text_is_refused_whole(tmp_path):
    """A list (not a section) holding the index's last entries and the next section's heading: no place to put an Index around
    one without the other, so nothing is written."""
    groups = {'L1': {'S': 'L'}, 'LI1': {'S': 'LI', 'in': 'L1'}, 'LI2': {'S': 'LI', 'in': 'L1'}}
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Index', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in IDX[:6]]
        + [{'S': 'LBody', 'text': t, 'page': 6, 'in': 'LI1'} for t in IDX[6:]]
        + [
            {'S': 'H1', 'text': 'About the Author', 'page': 6, 'in': 'LI2'},
            {'S': 'LBody', 'text': 'Born in 1950.', 'page': 6, 'in': 'LI2'},
        ]
    )
    src = book(str(tmp_path / 'a.pdf'), 6, bl, groups)
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    assert [r['why'] for r in log['backmatter']['refused'] if r['kind'] == 'index'] == ['mixed_container']
    assert log['backmatter']['index_sections'] == 0 and log['backmatter']['index_tags'] == 0


def test_an_index_whose_later_part_the_publisher_tagged_is_wrapped_only_where_it_was_not(tmp_path):
    """fishers' shape: a Sect holding a Div with the last chapter, the bibliography and the index's start, then a Div holding
    the rest of the index, partly in the publisher's own Index tags. Only the first Div's tail is wrapped; the second Div is
    left as it is (an Index around it would hold the publisher's: nested)."""
    groups = {'SE': {'S': 'Sect'}, 'DA': {'S': 'Div', 'in': 'SE'}, 'DB': {'S': 'Div', 'in': 'SE'}}
    bl = (
        BODY
        + [
            {'S': 'P', 'text': 'The last chapter ends here.', 'page': 4, 'in': 'DA'},
            {'S': 'H1', 'text': 'Bibliography', 'page': 4, 'in': 'DA'},
        ]
        + [{'S': 'P', 'text': c, 'page': 4, 'in': 'DA'} for c in CITES[:4]]
        + [{'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'DA'}]
        + [{'S': 'P', 'text': t, 'page': 5 + (i > 4), 'in': 'DA' if i <= 4 else 'DB'} for i, t in enumerate(IDX)]
        + [{'S': 'Index', 'key': 'IX', 'page': 6, 'in': 'DB'}, {'S': 'P', 'text': 'zebra, 12', 'page': 6, 'in': 'IX'}]
        + [{'S': 'P', 'text': ' ', 'page': 6}, {'S': 'P', 'text': ' ', 'page': 6}]
    )  # paragraphs with no text at the Document's end (fishers: off-page links)
    src = book(str(tmp_path / 'a.pdf'), 6, bl, groups)
    out, log, ver = go(tmp_path, src)
    s, ks = shape(out)
    assert ks[5:] == [('P', []), ('P', [])]  # never an Index of their own
    da, db = ks[4][1]
    assert [k[0] for k in da[1]] == ['P', 'H1', 'P', 'P', 'P', 'P', 'Index'] and da[1][-1] == (
        'Index',
        [('H1', [])] + [('P', [])] * 5,
    )
    assert db == ('Div', [('P', [])] * 5 + [('Index', [('P', [])])])
    bm = log['backmatter']
    assert bm['index_sections'] == 1 and bm['index_tags'] == 1 and bm['bib_entries'] == 4
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['index_sections'] == 2


def test_letter_headings_stay_inside_the_index(tmp_path):
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Index', 'page': 5}, {'S': 'H4', 'text': 'A', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in IDX]
        + [{'S': 'H1', 'text': 'About the Author', 'page': 6}, {'S': 'P', 'text': 'Born in 1950.', 'page': 6}]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 6, bl))
    s, ks = shape(out)
    assert [k[0] for k in ks] == ['H1', 'P', 'P', 'P', 'Index', 'H1', 'P']
    assert [k[0] for k in ks[4][1]] == ['H1', 'H4'] + ['P'] * 10


def test_the_negative_controls_change_nothing(tmp_path):
    """virtual's contents line, a dictionary (bikol), prose under "References": refused, the tree untouched."""
    bl = (
        [{'S': 'P', 'text': 'Contents', 'page': 1}, {'S': 'H1', 'text': 'Index', 'page': 1}]
        + [{'S': 'P', 'text': t, 'page': 1} for t in IDX]
        + BODY[1:]
        + [{'S': 'H1', 'text': 'References', 'page': 4}]
        + [{'S': 'P', 'lines': [PROSE_LINE] * 9, 'page': 4}] * 4
        + [{'S': 'H1', 'text': 'Dictionary', 'page': 5}]
        + [{'S': 'P', 'text': 'abaka, n. A plant whose fibre is woven into rope and sold by the bale.', 'page': 5}] * 10
    )
    src = book(str(tmp_path / 'a.pdf'), 8, bl)
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    assert sorted(r['why'] for r in log['backmatter']['refused']) == ['front_matter', 'prose_length']
    assert ver['backmatter']['bib_entries'] == 0 and ver['backmatter']['index_sections'] == 0


def test_the_switch_turns_it_off(tmp_path):
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES]
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    out, log, ver = go(tmp_path, src, env={'APPLY_BACKMATTER': 'off'})
    assert log['backmatter'] == {'off': True} and shape(out) == shape(src)


def test_publisher_styles_mapped_to_p(tmp_path):
    bl = (
        BODY
        + [{'S': 'H2', 'text': 'Works Cited', 'page': 2}]
        + [{'S': 'BIB', 'text': c, 'page': 2} for c in CITES[:3]]
        + [{'S': 'IX', 'text': t, 'page': 4} for t in IDX[:6]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl, rolemap={'BIB': 'P', 'IX': 'P'}))
    s, ks = shape(out)
    assert [k for k in ks if k[0] == 'BIB'] == [('BIB', [('BibEntry', [])])] * 3
    assert ks[-1][0] == 'Index' and [k[0] for k in ks[-1][1]] == ['IX'] * 6
    assert [(x['tier'], x['kind']) for x in log['backmatter']['sections']] == [(1, 'bib'), (1, 'index')]


def test_h1_hyphen_and_language_spans_in_an_entry_survive_the_wrap(tmp_path):
    """review 02 H1: the #176 line-end pair and the #118 language place are written inside the entry first, then the entry is
    wrapped; both Spans are kept and verify finds each where its record says (parent BibEntry)."""
    par = {f'B{i}': {'S': 'BIB', 'in': None} for i in range(4)}
    pieces = [
        {'text': 'Ito, K. 1958. The old Kokin-', 'parent': 'B0'},
        'NL',
        {'raw': ['18 0 Td'], 'untagged': True},  # a hanging indent
        {'text': 'shu of poems. Tokyo: Iwanami.', 'parent': 'B0'},
        {'raw': ['-18 0 Td'], 'untagged': True},
        'NL',
        {'text': 'Mori, T. 1961. Readings of the wakashu. Kyoto: Hall Press.', 'parent': 'B1'},
        'NL',
        {'text': 'Ono, S. 1970. Court poems in the age of the anthology. Tokyo: Iwanami.', 'parent': 'B2'},
        'NL',
        {'text': 'Ueda, M. 1985. Poets of the capital. Tokyo: Iwanami.', 'parent': 'B3'},
    ] + WHOLE
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces, parents=par)
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        p.Root.StructTreeRoot.RoleMap = pikepdf.Dictionary(BIB=pikepdf.Name.P)
        p.save(src)
    forms = [
        {
            'key': f'unknown|{f}',
            'form': f,
            'group': 'unknown',
            'class': ['unknown'],
            'lang': 'ja-Latn',
            'confidence': 'high',
            'why': 'language',
            'tag': True,
            'places': n,
        }
        for f, n in (('Kokinshu', 2), ('wakashu', 1))
    ]
    wo = {
        'language_parts': {
            'version': 3,
            'forms': forms,
            'parts': [[1, 0, 22, 26, 0], [1, 1, 0, 2, 0], [1, 2, 31, 37, 1]],
        }
    }
    out, log, ver = go(tmp_path, src, wo)
    assert log['backmatter']['bib_entries'] == 4
    assert [s_[0] for s_ in spans(out)] == ['Kokinshu']  # the pair, its language kept
    assert {s_['text'] for s_ in log['language_parts']['spans']} >= {'wakashu'}
    assert ver['hyphens']['all_match'] and ver['language']['all_match'] and ver['language']['mismatches'] == 0
    assert ver['hyphens']['mismatches'] == 0 if 'mismatches' in ver['hyphens'] else ver['hyphens']['all_match']
    with pikepdf.open(out) as p:
        for o in p.objects:
            if (
                isinstance(o, pikepdf.Dictionary)
                and str(o.get('/S')) == '/Span'
                and ('/ActualText' in o or '/Lang' in o)
            ):
                assert str(o.P.S) in ('/BibEntry', '/Span'), o.P.S
    assert {r.get('parent_type') for r in log['language_parts']['spans'] + log['hyphens']['written']} == {
        'BibEntry',
        None,
    }  # the pair and its language


def test_verify_flags_a_bibentry_out_of_place(tmp_path):
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bad = str(tmp_path / 'bad.pdf')
    with pikepdf.open(out) as p:
        doc = (
            p.Root.StructTreeRoot.K[0]
            if isinstance(p.Root.StructTreeRoot.K, pikepdf.Array)
            else p.Root.StructTreeRoot.K
        )
        e = next(o for o in p.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/BibEntry')
        par = e.P
        par.K = pikepdf.Array(
            [k for k in par.K if not (isinstance(k, pikepdf.Dictionary) and k.objgen == e.objgen)] + list(e.K)
        )
        e.K = pikepdf.Array()
        e.P = doc
        doc.K.append(e)  # an empty BibEntry straight under the Document
        p.save(bad)
    os.replace(bad, out)
    run('verify.py', str(tmp_path / 'a.pdf'), out)
    v = json.load(open(out + '.verify.json'))['backmatter']
    assert v['problems'] >= 1 and v['problem_examples']


def test_a_running_head_neither_splits_the_section_nor_gets_a_bibentry(tmp_path):
    """bringing: "336 Works Cited" at the top of each page (a P when no text rule made it an artifact)."""
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Works Cited', 'page': 4}]
        + [{'S': 'P', 'text': c, 'page': 4} for c in CITES[:3]]
        + [{'S': 'P', 'text': '336 Works Cited', 'page': 5}]
        + [{'S': 'P', 'text': c, 'page': 5} for c in CITES[3:]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    s, ks = shape(out)
    assert [k for k in ks if k[0] == 'P' and not k[1]] == [('P', [])] * 4  # 3 body paragraphs and the running head
    assert [(x['heading'], x['entries']) for x in log['backmatter']['sections']] == [('Works Cited', 6)]


def test_running_heads_an_auto_tagger_kept_as_headings_make_one_index(tmp_path):
    """#209 testing ground: "INDEX" on a later page and "422 Index" tagged H1, page numbers tagged H1 on their own ("1737"),
    an entry tagged H1 ("ambigua, 8, 811"): one Index from the index heading to the last entry, nothing left outside."""
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Index', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX[:4]]
        + [{'S': 'H1', 'text': '422 Index', 'page': 5}, {'S': 'H1', 'text': 'ambigua, 8, 811, 813-814', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in IDX[4:7]]
        + [{'S': 'H1', 'text': '1737', 'page': 6}, {'S': 'H1', 'text': 'INDEX', 'page': 6}]
        + [{'S': 'P', 'text': t, 'page': 6} for t in IDX[7:]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 6, bl))
    s, ks = shape(out)
    assert [k[0] for k in ks] == ['H1', 'P', 'P', 'P', 'Index'] and len(ks[4][1]) == 1 + 4 + 2 + 3 + 2 + 3
    bm = log['backmatter']
    assert (
        [(x['heading'], x['pages']) for x in bm['sections']] == [('Index', [4, 6])]
        and bm['index_tags'] == 1
        and not bm['refused']
    )


def test_a_running_head_with_its_page_number_and_a_period_first_keeps_one_index(tmp_path):
    """Sample U52: "352. Index" tagged H2 atop a later page is a running head (a page number of 3 or 4 figures, then a
    period), not a second index; "7. References" (a chapter's number) stays a heading."""
    assert (
        BM.running_head('352. Index') and BM.running_head('342. Bibliography') and not BM.running_head('7. References')
    )
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Index', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX[:6]]
        + [{'S': 'H2', 'text': '352. Index', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in IDX[6:]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages']) for x in bm['sections']] == [('Index', [4, 5])] and bm['index_tags'] == 1, bm


def test_page_references_with_a_note_number_tagged_as_a_heading_do_not_end_an_index(tmp_path):
    """Sample U70: an entry's last line, "435 (n. 36)", tagged H1 mid-page; the index went on past it, but it was read as a
    heading that ends the index (the next page's running head OCR'd "45« Index", a paragraph), and the running head "Index"
    two pages on started a second one, a page and a half left untagged. One Index from the heading to the last entry."""
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Index', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX[:4]]
        + [
            {'S': 'P', 'text': 'Coast, John, 438 (n. 11, 15), 442', 'page': 5},
            {'S': 'H1', 'text': '435 (n. 36)', 'page': 5},
        ]
        + [{'S': 'P', 'text': t, 'page': 5} for t in IDX[4:6]]
        + [{'S': 'P', 'text': '45« Index', 'page': 6}]
        + [{'S': 'P', 'text': t, 'page': 6} for t in IDX[6:8]]
        + [{'S': 'H1', 'text': 'Index', 'page': 7}]
        + [{'S': 'P', 'text': t, 'page': 7} for t in IDX[8:]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 7, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages']) for x in bm['sections']] == [('Index', [4, 7])] and bm['index_tags'] == 1, bm


def test_an_ocr_garbled_index_heading_starts_the_index_on_its_own_page(tmp_path):
    """Sample U23: the heading OCR'd "Indi ex" (tagged H1) was not read, so the index began at the next page's running
    head and its first page stayed untagged. Five or six letters one edit from "index" read as its heading."""
    assert (
        BM.heading_kind('Indi ex') == 'index'
        and BM.heading_kind('lndex') == 'index'
        and BM.heading_kind('Indies') is None
    )
    assert (
        BM.heading_kind('442, 444; index, 342, 387, 388,') is None and BM.heading_kind('index, 4, 5') is None
    )  # Sample U43
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Indi ex', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX[:6]]
        + [{'S': 'H1', 'text': 'Index', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in IDX[6:]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages']) for x in bm['sections']] == [('Indi ex', [4, 5])] and bm['index_tags'] == 1, bm


def test_a_second_index_under_a_qualified_heading_is_found(tmp_path):
    """Sample U73: a "General Index", then a "Systematic Index" to the book's end (its running head "SYSTEMATIC INDEX 125",
    group headings such as "MOLLUSCA" inside). The second heading was not read: neither tagged nor refused."""
    tax = [
        'Acropomatidae (lanternbelly), 70',
        'Actiniaria (anemones), 37-40',
        'Chimaeridae, 59, 61',
        'Halosauridae, 72',
        'Ipnopidae (spiderfish), 66',
        'Owstoniidae (bandfish), 71',
        'Synaphobranchidae, 73',
        'Triglidae (rakefish), 19, 70-71',
    ]
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'General Index', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX]
        + [{'S': 'H1', 'text': 'Systematic Index', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in tax[:4]]
        + [{'S': 'H2', 'text': 'MOLLUSCA', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in tax[4:6]]
        + [{'S': 'H2', 'text': 'SYSTEMATIC INDEX 125', 'page': 6}]
        + [{'S': 'P', 'text': t, 'page': 6} for t in tax[6:]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 6, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages']) for x in bm['sections']] == [
        ('General Index', [4, 4]),
        ('Systematic Index', [5, 6]),
    ], bm


def test_a_running_head_with_its_page_number_tagged_as_a_heading_does_not_end_a_reference_list(tmp_path):
    """Sample U29: a chapter's "REFERENCES" tagged for 2 entries, cut by the next page's running head (here "444 Harbor Light
    and Coastal Almanac") tagged H1. A heading atop its page with a page number before or after its words,
    citations below it, is a running head; the next chapter's numbered title, prose below it, still ends the list."""
    bl = (
        BODY
        + [{'S': 'H2', 'text': 'REFERENCES', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in CITES[:2]]
        + [{'S': 'H1', 'text': '444 Harbor Light and Coastal Almanac', 'page': 5}]
        + [{'S': 'P', 'text': t, 'page': 5} for t in CITES[2:6]]
        + [
            {'S': 'H1', 'text': '8 The Next Chapter', 'page': 6},
            {'S': 'P', 'text': PROSE, 'page': 6},
            {'S': 'P', 'text': PROSE, 'page': 6},
        ]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 6, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages'], x['entries']) for x in bm['sections']] == [('REFERENCES', [4, 5], 6)] and bm[
        'bib_entries'
    ] == 6, bm


def test_a_turnover_line_holding_the_word_index_does_not_split_the_index(tmp_path):
    """Sample U43: a line of page references left a paragraph of its own ("442, 444; index, 342, 387, 388,") read as an
    OCR-garbled "Index" heading (its only letters spell it) and cut one General Index into several. One Index."""
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'General Index', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX[:5]]
        + [{'S': 'P', 'text': '442, 444; index, 342, 387, 388,', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX[5:]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages']) for x in bm['sections']] == [('General Index', [4, 4])] and bm[
        'index_sections'
    ] == 1, bm


def test_a_colophon_with_an_ocr_d_ornament_before_its_title_ends_the_index(tmp_path):
    """Sample U43: the colophon's heading "0 Production Notes" (H5; its ornament OCR'd as a zero) was read as part of the
    General Index. A lone figure or mark before an end-matter title is left out of the test."""
    assert BM.end_matter('0 Production Notes') and not BM.end_matter('12 Production Notes')
    colo = 'This book was designed by the press and typeset in Garamond. It was printed on acid-free paper and bound.'
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'General Index', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX]
        + [
            {'S': 'H5', 'text': '0 Production Notes', 'page': 5},
            {'S': 'P', 'text': colo, 'page': 5},
            {'S': 'P', 'text': colo, 'page': 5},
        ]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages'], x['entries']) for x in bm['sections']] == [
        ('General Index', [4, 4], len(IDX))
    ], bm


def test_a_credit_line_tagged_as_a_heading_under_the_index_heading_does_not_end_it(tmp_path):
    """Sample U71: "Index" (a paragraph, read as a heading), then at once an H2 credit line ("PREPARED BY …"): the section ended there with no entries and
    the whole index stayed untagged (on the testing ground's code, e944fa4). The index runs to its last entry."""
    bl = (
        BODY
        + [{'S': 'P', 'text': 'Index', 'page': 4}, {'S': 'H2', 'text': 'PREPARED BY ANN BAKER', 'page': 4}]
        + [{'S': 'P', 'text': t, 'page': 4} for t in IDX]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    assert [(x['heading'], x['pages'], x['entries']) for x in bm['sections']] == [('Index', [4, 4], len(IDX))], bm


def test_an_index_the_publisher_tagged_is_left_and_counted_apart(tmp_path):
    """fishers: the original holds Index tags already; nothing inside them is touched, and verify compares what apply added."""
    groups = {'IX': {'S': 'Index'}}
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Index', 'page': 4, 'in': 'IX'}]
        + [{'S': 'P', 'text': t, 'page': 4, 'in': 'IX'} for t in IDX]
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 5}]
        + [{'S': 'P', 'text': c, 'page': 5} for c in CITES[:4]]
    )
    src = book(str(tmp_path / 'a.pdf'), 5, bl, groups)
    out, log, ver = go(tmp_path, src)
    assert log['backmatter']['index_sections'] == 0 and log['backmatter']['bib_entries'] == 4
    assert ver['backmatter']['index_sections'] == 1 and ver['backmatter']['in_original'] == {
        'bib_entries': 0,
        'index_sections': 1,
    }
    assert (
        ver['backmatter']['matches_apply'] is None and ver['backmatter']['problems'] == 0
    )  # the publisher's: not compared


def add_form_run(path, page, mcid, text, after=True, at=(300, 100)):
    """A run drawn inside a form XObject with no /StructParents (its index entry can't be set: stm_refusal), named by an
    /MCR … /Stm kid of the element that owns page run (page, mcid), placed right after that run."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pg = pdf.pages[page - 1]
        fx = pdf.make_stream(
            f'BT /F1 10 Tf {at[0]} {at[1]} Td /Span <</MCID 0>> BDC {lit(text)} Tj EMC ET'.encode('cp1252'),
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Form,
            BBox=[0, 0, 612, 792],
            Resources=pikepdf.Dictionary(Font=pg.obj.Resources.Font),
        )
        pg.obj.Resources.XObject = pikepdf.Dictionary(Fx0=fx)
        pg.obj.Contents = pdf.make_stream(pg.obj.Contents.read_bytes() + b'\nq /Fx0 Do Q')
        el = pdf.Root.StructTreeRoot.ParentTree.Nums[2 * (page - 1) + 1][mcid]
        ks = list(el.K)
        i = next(j for j, k in enumerate(ks) if isinstance(k, int) and k == mcid)
        mcr = pikepdf.Dictionary(Type=pikepdf.Name.MCR, Stm=fx, MCID=0)
        el.K = pikepdf.Array(ks[: i + 1] + [mcr] + ks[i + 1 :])
        pdf.save(path)
    return path


def test_l1_one_bib_entry_with_a_form_run_that_cannot_follow_refuses_the_section(tmp_path):
    """Review 06 L1: an entry whose /MCR … /Stm kid's index entry can't be set: the whole section is refused, nothing written."""
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'text': c, 'page': 4} for c in CITES]
    src = add_form_run(
        book(str(tmp_path / 'a.pdf'), 4, bl), 4, 3, 'pp. 4-19.', at=(305, 701)
    )  # page 4's MCID 3: the third entry, on its line
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    bm = log['backmatter']
    assert bm['bib_entries'] == 0 and [(r['kind'], r['why']) for r in bm['refused']] == [('bib', 'stm_refusal')]
    assert ver['backmatter']['bib_entries'] == 0 and ver['backmatter']['problems'] == 0


def test_l1_a_form_run_straight_in_the_index_slice_refuses_the_index(tmp_path):
    """Review 06 L1: the same for an index slice: a form run among the holder's own kids inside the slice."""
    groups = {'S1': {'S': 'Sect'}}
    bl = (
        BODY
        + [
            {'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'},
            {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'},
        ]
        + [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[:5]]
        + [{'S': None, 'text': 'see also tools', 'page': 5, 'in': 'S1'}]
        + [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[5:]]
    )
    src = add_form_run(
        book(str(tmp_path / 'a.pdf'), 5, bl, groups), 5, 7, '(and adzes)'
    )  # right after the Sect's own run
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src)
    bm = log['backmatter']
    assert bm['index_sections'] == 0 and [(r['kind'], r['why']) for r in bm['refused']] == [('index', 'stm_refusal')]


def test_l2_a_span_straight_under_the_sect_names_index_as_its_parent(tmp_path):
    """Review 06 L2: a record whose Span is a direct kid of the index holder, inside the slice (a #176 line-end pair drawn
    straight into the Sect), names Index after the wrap, and verify finds it there."""
    groups = {'S1': {'S': 'Sect'}}
    bl = (
        BODY
        + [
            {'S': 'P', 'text': 'The words Kokinshu and wakashu stand whole here.', 'page': 2},
            {'S': 'P', 'text': 'The last chapter ends here.', 'page': 5, 'in': 'S1'},
            {'S': 'H1', 'text': 'Index', 'page': 5, 'in': 'S1'},
        ]
        + [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[:5]]
        + [{'S': None, 'lines': ['ayu, 205; see also Kokin-', 'shu, 12, 40'], 'page': 5, 'in': 'S1'}]
        + [{'S': 'P', 'text': t, 'page': 5, 'in': 'S1'} for t in IDX[5:9]]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl, groups))
    s, ks = shape(out)
    assert [k[0] for k in ks[-1][1]] == ['P', 'Index'] and 'Span' in [k[0] for k in ks[-1][1][1][1]]
    assert [r.get('parent_type') for r in log['hyphens']['written']] == ['Index']
    assert ver['hyphens']['all_match'] and ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply']


def test_l3_regression_invariants_hold_the_back_matter(tmp_path):
    """Review 06 L3: tools/regression.py fails a book whose back-matter tags are out of place or whose counts differ."""
    sys.path.insert(0, os.path.join(PIPE, 'tools'))
    import regression as RG

    src = tmp_path / 'a.pdf'
    src.write_bytes(b'%PDF-1.7 x')
    import hashlib

    def rec(bm):
        return {
            'verapdf': {'before': {'totals': {'wcag_failed_rules': 1}}, 'after': {'totals': {'wcag_failed_rules': 1}}},
            'apply': {},
            'verify': {'backmatter': bm},
            'document': {'sha256': hashlib.sha256(src.read_bytes()).hexdigest()},
        }

    assert RG.invariants(rec({'problems': 0, 'matches_apply': True}), str(src)) == []
    assert (
        RG.invariants(rec({'problems': 0, 'matches_apply': None}), str(src)) == []
    )  # the publisher's own: not compared
    assert RG.invariants(rec({}), str(src)) == []  # an older record: no section
    assert RG.invariants(rec({'problems': 2, 'matches_apply': True}), str(src)) == ['back matter: 2 tags out of place']
    assert RG.invariants(rec({'problems': 0, 'matches_apply': False}), str(src)) == [
        "back matter: verify counts differ from apply.py's"
    ]


# ------------------------------------------------------------------ fix 4: do the tagged paragraphs line up with the printed entries?
def ent(*lines, pg=1, top=0):
    """An entry's characters: lines (x, text) from top down, 12 points apart, starting at top."""
    out = []
    for n, (x, t) in enumerate(lines):
        y = top + 12 * n
        out += [{'pg': pg, 'x0': x + 5 * k, 'top': y, 'bottom': y + 9, 'text': ch} for k, ch in enumerate(t)]
    return out


def stack(*entries):
    """Entries laid one under the other on one page, each a list of (x, text) lines."""
    out, top = [], 0
    for e in entries:
        out.append(ent(*e, top=top))
        top += 12 * len(e)
    return out


def test_alignment_of_hanging_entries_split_and_joined_paragraphs():
    hang = [
        [(72, 'Abe, K. 1998.'), (90, 'Coast Press.')],
        [(72, 'Baker, L. 2004.'), (90, 'Roads.')],
        [(72, 'Chang, M. 1987.')],
    ]
    assert [a['complete'] for a in BM.alignment(stack(*hang))] == [True, True, True]
    # an auto-tagger's paragraph that ends mid-entry, and one that holds the end of one entry and the start of the next
    bad = [
        [(72, 'Abe, K. 1998.')],
        [(90, 'Coast Press.'), (72, 'Baker, L. 2004.'), (90, 'Roads.')],
        [(72, 'Chang, M. 1987.')],
    ]
    al = BM.alignment(stack(*bad))
    assert [a['first'] for a in al] == ['start', 'cont', 'start'] and al[1]['starts'] == 1
    assert [a['complete'] for a in al] == [False, False, True]


def test_alignment_refuses_first_line_indents_and_reads_columns_and_mid_line_starts():
    first = [[(90, 'Abe, K. 1998.'), (72, 'Coast Press.')], [(90, 'Baker, L. 2004.'), (72, 'Roads.')]]
    assert [a['complete'] for a in BM.alignment(stack(*first))] == [
        False,
        False,
    ]  # first-line indents: read as misaligned
    two = [ent((72, 'Abe, K. 1998.'), (90, 'Coast.')), ent((330, 'Baker, L. 2004.'), (348, 'Roads.'))]
    assert [a['complete'] for a in BM.alignment(two)] == [True, True]
    mid = [ent((72, 'Abe, K. 1998.'), (90, 'Coast.')), [{'pg': 1, 'x0': 130, 'top': 12, 'bottom': 21, 'text': 'B'}]]
    assert BM.alignment(mid)[1]['first'] == 'mid'


def test_bio_like_reads_contributors_notes_never_citations():
    for t in (
        'Noelani Kahale is a professor of political science.',
        'Rosa Lee, PhD, Associate Professor of Oceanography.',
        'Dr. Kim Ono was born in Hilo.',
        'Ann Wu teaches at the college.',
    ):
        assert BM.bio_like(t), t
    for t in CITES + [
        'Kahale, N. 2010. Who Is a Citizen? Honolulu: Press.',
        'Ono, K., ed. 1999. Hilo Was Here. Hilo: Bay.',
    ]:
        assert not BM.bio_like(t), t


def cplan(rows, chars):
    blocks = [r[0] for r in rows]
    texts = [r[1] for r in rows]
    return BM.plan(blocks, 100, lambda i: texts[i], (), chars=lambda i: chars[i])


def test_a_short_works_cited_is_taken_under_an_exact_heading_and_its_contributors_note_left_out():
    """hawaii3 p.21: "Works Cited", two citations, then the contributor's note."""
    rows = [
        (blk('head', 'H1', level=1), 'Works Cited'),
        (blk('entry'), CITES[0]),
        (blk('entry'), CITES[1]),
        (blk('entry'), 'Noelani Kahale is a professor of political science at the university.'),
    ]
    ch = [ent((72, 'W'))] + stack(
        [(72, 'Abe'), (90, 'Coast')], [(72, 'Baker'), (90, 'Roads')], [(72, 'Noelani'), (72, 'science')]
    )
    pl = cplan(rows, ch)
    assert [(s['heading'], s['wrap'], s['aligned']) for s in pl['sections']] == [
        ('Works Cited', [1, 2], {'entries': 2, 'complete': 2})
    ]
    rows[0] = (blk('head', 'H1', level=1), 'Sources')  # the same under any other heading: too few
    assert cplan(rows, ch)['sections'] == [] and cplan(rows, ch)['refused'][0]['why'] == 'too_few_entries'
    rows[0] = (blk('head', 'H1', level=1), 'Works Cited')  # and one citation that doesn't line up: refused
    ch2 = ch[:1] + stack(
        [(72, 'Abe')], [(90, 'Coast'), (72, 'Baker'), (90, 'Roads')], [(72, 'Noelani'), (72, 'science')]
    )
    assert cplan(rows, ch2)['sections'] == []


def test_a_bibliography_whose_paragraphs_do_not_line_up_is_refused_with_counts():
    rows = [(blk('head', 'H1', level=1), 'Bibliography')] + [(blk('entry'), c) for c in CITES]
    good = [[(72, c[:10]), (90, c[10:])] for c in CITES]
    ch = [ent((72, 'B'))] + stack(*good)
    pl = cplan(rows, ch)
    assert pl['sections'][0]['wrap'] == [1, 2, 3, 4, 5, 6] and pl['sections'][0]['aligned'] == {
        'entries': 6,
        'complete': 6,
    }
    bad = [
        [(72, 'a')],
        [(90, 'b'), (72, 'c')],
        [(90, 'd'), (72, 'e')],
        [(90, 'f'), (72, 'g')],
        [(90, 'h')],
        [(72, 'i'), (90, 'j')],
    ]
    pl = cplan(rows, [ent((72, 'B'))] + stack(*bad))
    assert pl['sections'] == [] and pl['refused'] == [
        {
            'kind': 'bib',
            'tier': 2,
            'heading': 'Bibliography',
            'page': 50,
            'why': 'entries_not_aligned',
            'entries': 6,
            'complete': 1,
        }
    ]
    one = [list(x) for x in good]
    one[2] = [(72, 'x'), (72, 'y'), (90, 'z')]  # one of six holds two entries: 5/6 < 0.90
    assert cplan(rows, [ent((72, 'B'))] + stack(*one))['refused'][0]['complete'] == 5


def test_misaligned_paragraphs_get_no_bibentry_in_the_pdf(tmp_path):
    """The auto-tagged books' case: paragraphs cut across the printed entries. Nothing is wrapped; never a BibEntry that holds
    the end of one entry and the start of the next."""
    lines = [
        [(0, 'Abe, K. 1998. Tales of the Coast.')],
        [(18, 'Honolulu: Coast Press.'), (0, 'Baker, L. 2004. "Old Roads."')],
        [(18, 'Journal of Roads 12: 4-19.'), (0, 'Chang, M. 1987. Field Notes.')],
        [(18, 'Tokyo: North Books.'), (0, 'Davis, P., ed. 2011.')],
        [(18, 'A Reader. New York: Hill.')],
    ]
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'lines': ls, 'page': 4} for ls in lines]
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    out, log, ver = go(tmp_path, src, env={'APPLY_BACKMATTER_REBUILD': 'off'})
    assert shape(out) == shape(src) and log['backmatter']['bib_entries'] == 0
    assert [r['why'] for r in log['backmatter']['refused']] == ['entries_not_aligned']
    # review 08 §3 A: with the rebuild (the default), the entries are read from the lines: one paragraph per printed entry,
    # each run moved whole (one run per line here), then wrapped as usual; nothing refused
    out, log, ver = go(tmp_path, src)
    sh = shape(out)[1]
    assert (
        sh[5:] == [('P', [('BibEntry', [])])] * 4
        and log['backmatter']['bib_entries'] == 4
        and not log['backmatter']['refused']
    )
    assert log['backmatter']['rebuilt'] == [
        {
            'kind': 'bib',
            'heading': 'Bibliography',
            'page': 4,
            'paragraphs': 5,
            'entries': 4,
            'subheadings': 0,
            'lines': 8,
            'fit': 1.0,
            'pages': [4, 4],
        }
    ]
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True
    assert ver['backmatter']['rebuilt'] == [
        {
            'kind': 'bib',
            'heading': 'Bibliography',
            'pages': [4, 4],
            'printed_entries': 4,
            'entry_tags': 4,
            'not_moved': 0,
            'problems': [],
        }
    ]  # verify's own reading of the lines
    good = [[(0, c[:20]), (18, c[20:])] for c in CITES[:4]]  # the same entries, one paragraph each: tagged
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'lines': ls, 'page': 4} for ls in good]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'b.pdf'), 4, bl))
    assert log['backmatter']['bib_entries'] == 4 and ver['backmatter']['matches_apply'] is True


def test_rebuilt_entries_with_no_year_or_comma_are_never_cut_by_the_run_rule(tmp_path):
    """Sample T26: a list of romanized titles with no year and no "Surname," lead ("Li Yu Sung-ch'ao shih-shih. TSCCCP
    edition."), two to a paragraph. Rebuilt, each entry is its own paragraph, and R3's run rule (3 entries in a row that
    don't read as citations) would cut the section there; rebuilt entries are the section's own, so all are tagged."""
    ents = [
        'Li Yu Sung-chao shih-shih. TSCCCP edition.',
        'Liang Tien-hsi Sung-tai ssu-lu kao. Privately published.',
        'Lou Yuen Kung-kuei chi. SPTK edition.',
        'Lu Yu Lu Yu chi. KHCPTS edition.',
        'Ou-yang Hsiu wen-chung kung chi. SPTK edition.',
        'Peng Ying-tien Liang-Sung ti yu-i. In Shih-hsueh.',
        'Sun Kuo-tung Tang-tai ching-kuan. Hong Kong: Lung-men.',
        'Wang Fu Wu-tai shih-chi. Po-na edition.',
    ]
    first = [
        'Chang Hao, Yun-ku tsa-chi. Shanghai: Chung-hua, 1955.',
        'Chen Po, Sung kuan-chih. Wen-shih tsa-chih, 1944.',
    ]

    def two(a, b):
        return [(0, a[:24]), (18, a[24:]), (0, b[:24]), (18, b[24:])]

    lines = [two(first[0], first[1])] + [two(ents[k], ents[k + 1]) for k in range(0, 8, 2)]
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [{'S': 'P', 'lines': ls, 'page': 4} for ls in lines]
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    out, log, ver = go(tmp_path, src)
    assert log['backmatter']['bib_entries'] == 10 and not log['backmatter']['refused']
    assert log['backmatter']['rebuilt'][0]['entries'] == 10 and ver['backmatter']['problems'] == 0
    assert shape(out) and shape(out)[1][5:] == [('P', [('BibEntry', [])])] * 10


def test_a_short_section_whose_paragraph_holds_two_citations_is_refused_as_not_aligned():
    """hawaii3 p.21 and p.285: the publisher set two citations in one paragraph; a BibEntry there would hold both."""
    rows = [
        (blk('head', 'H1', level=1), 'Works Cited'),
        (blk('entry'), CITES[0] + ' ' + CITES[1]),
        (blk('entry'), 'Noelani Kahale is a professor of political science at the university.'),
    ]
    ch = [ent((72, 'W'))] + stack([(72, 'Abe'), (72, 'Baker')], [(72, 'Noelani'), (72, 'science')])
    pl = cplan(rows, ch)
    assert pl['sections'] == [] and [(r['why'], r['entries'], r['complete']) for r in pl['refused']] == [
        ('entries_not_aligned', 2, 0)
    ]
    rows = [
        (blk('head', 'H1', level=1), 'Works Cited'),
        (blk('entry'), CITES[0]),
        (blk('entry'), CITES[1][:20]),
        (blk('entry'), CITES[1][20:]),
    ]
    ch = [ent((72, 'W'))] + stack(
        [(72, 'Abe'), (90, 'Coast')], [(72, 'Baker')], [(90, 'Roads')]
    )  # an entry split in two (p.253)
    assert [(r['why'], r['entries'], r['complete']) for r in cplan(rows, ch)['refused']] == [
        ('entries_not_aligned', 3, 1)
    ]


def test_a_short_run_tier_1_passes_over_is_not_listed_as_refused_when_tier_2_takes_it():
    """globalasias p.240: two styled entries under "Works Cited" (too few for tier 1), taken by tier 2's short-section rule."""
    rows = [
        (blk('head', 'H1', level=1), 'Works Cited'),
        (blk('entry', 'BIB', custom=True), CITES[0]),
        (blk('entry', 'BIB', custom=True), CITES[1]),
    ]
    ch = [ent((72, 'W'))] + stack([(72, 'Abe'), (90, 'Coast')], [(72, 'Baker'), (90, 'Roads')])
    pl = cplan(rows, ch)
    assert [(s['tier'], s['wrap']) for s in pl['sections']] == [(2, [1, 2])] and pl['refused'] == []


def test_a_numbered_list_cut_short_by_the_trim_is_refused_not_taken_as_a_short_section():
    """Sample T9: "REFERENCES" over a 14-item numbered list, set with no hanging indent; the trim left only the first
    (one-line) item, which the exact heading then took as a whole section. Refused now, with the printed count."""
    rows = [(blk('head', 'H1', level=1), 'References')] + [(blk('entry'), c) for c in CITES]
    ch = [ent((72, 'R'))] + stack(
        [(73, CITES[0][:20])], *[[(73, c[:20].strip()), (73, c[20:].strip())] for c in CITES[1:]]
    )
    pl = cplan(rows, ch)
    assert pl['sections'] == [] and [(r['why'], r['entries']) for r in pl['refused']] == [('entries_not_aligned', 6)]
    # contributors' notes after a chapter's short Works Cited are trimmed too, and don't make it a list cut short (hawaii3)
    bios = [
        'Ann J. Lee is a lecturer in geography since 2015.',
        'Bo Kim (b. 1984, Hilo) is a planner in the city.',
        'Cy Ono is an activist and a student of the ocean, 2019.',
    ]
    rows = [(blk('head', 'H1', level=1), 'References')] + [(blk('entry'), c) for c in CITES[:2] + bios]
    ch = [ent((72, 'R'))] + stack(
        [(73, CITES[0][:20])], [(73, CITES[1][:20])], *[[(73, b[:25]), (73, b[25:].strip())] for b in bios]
    )
    pl = cplan(rows, ch)
    assert [(s['kind'], s['entries'], s['wrap']) for s in pl['sections']] == [('bib', 2, [1, 2])] and pl[
        'refused'
    ] == []


# ------------------------------------------------------------------ review 08 R2 and R3: where a section ends
def _idx(page, n, base):
    return [(blk('entry', page=page), f'{base} term {k}, {10 + k}, {40 + k}') for k in range(n)]


@pytest.mark.parametrize(
    'top_row',
    [
        (blk('entry', page=281), 'Hawaiian Historical Society Reprint Series'),
        (blk('entry', page=281), 'Contributors'),
        (blk('head', 'H2', page=281, level=2), 'Colophon'),
    ],
)
def test_an_index_entry_that_reads_like_end_matter_atop_a_page_does_not_end_the_index(top_row):
    for page in (281, 280):  # atop its page, and in mid-page
        row = ({**top_row[0], 'page': page}, top_row[1])
        rows = (
            [(blk('head', 'H1', page=280, level=1), 'Index')]
            + _idx(280, 12, 'a')
            + [row]
            + [(blk('entry', page=page), 'to the journal, 33, 98')]
            + _idx(281, 12, 'b')
        )
        (s,) = plan(rows, npages=300)['sections']
        assert s['kind'] == 'index' and s['members'][-1] == len(rows) - 1, (top_row[1], page)


@pytest.mark.parametrize(
    'after',
    [
        ['Jane Doe teaches history at a university and has written two books on the subject.'],
        ['Ann Abe', 'Ben Baker', 'Cy Chang', 'Dee Davis'],
    ],
)
def test_end_matter_with_no_page_references_after_it_still_ends_the_index(after):
    rows = (
        [(blk('head', 'H1', page=280, level=1), 'Index')]
        + _idx(280, 12, 'a')
        + [(blk('entry', page=281), 'About the Author' if len(after) == 1 else 'Contributors')]
        + [(blk('entry', page=281), t) for t in after]
    )
    (s,) = plan(rows, npages=300)['sections']
    assert s['members'][-1] == 12 and s['pages'] == [280, 280]


CITE_ROWS = lambda page, s: [
    (blk('entry', page=page), f'Author{s}{k}, A. 19{50 + k}. A Title of Work. Honolulu: Coast Press.') for k in range(6)
]
CHAPTER_BODY = 'Body text of the next chapter goes on for a while, describing things in prose. ' * 4


def _bm_chars(rows, shapes):
    """Characters for alignment(): shapes[i] is the x of each line of block i, lines stacked down its page."""
    y, C = {}, []
    for (b, _), xs in zip(rows, shapes):
        top, cs = y.get(b['page'], 50.0), []
        for x in xs:
            cs += [
                {'pg': b['page'], 'x0': x, 'top': top, 'bottom': top + 10, 'text': 'a'},
                {'pg': b['page'], 'x0': x + 5, 'top': top, 'bottom': top + 10, 'text': 'b'},
            ]
            top += 12
        y[b['page']] = top
        C.append(cs)
    return C


@pytest.mark.parametrize(
    'body_shape', [[90, 72, 72, 72], [72]]
)  # body paragraphs with a first-line indent; block paragraphs
def test_chapter_end_reference_lists_each_end_before_the_next_chapter(body_shape):
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'References')]
        + CITE_ROWS(20, 'x')
        + [(blk('entry', page=21), 'Chapter 3. The Second Essay')]
        + [(blk('entry', page=21), CHAPTER_BODY)] * 10
        + [(blk('head', 'H2', page=40, level=2), 'References')]
        + CITE_ROWS(40, 'y')
    )
    shapes = [[72]] + [[72, 90]] * 6 + [[72]] + [body_shape] * 10 + [[72]] + [[72, 90]] * 6
    C = _bm_chars(rows, shapes)
    r = BM.plan([b for b, _ in rows], 300, lambda i: rows[i][1], (), lambda i: C[i])
    assert [(s['pages'], len(s['wrap'])) for s in r['sections']] == [([20, 20], 6), ([40, 40], 6)], r
    assert not any(8 <= w <= 17 for s in r['sections'] for w in s['wrap'])  # no body paragraph gets a BibEntry


def test_a_reference_list_continued_atop_the_next_page_under_its_running_head_stays_one_section():
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'References')]
        + CITE_ROWS(20, 'x')
        + [(blk('head', 'H2', page=21, level=2), 'References')]
        + CITE_ROWS(21, 'y')
    )
    (s,) = plan(rows, npages=300)['sections']
    assert s['pages'] == [20, 21] and s['entries'] == 12


def test_a_reference_list_with_entries_lacking_a_year_stays_one_section():
    no_year = [
        'Hawaii State Archives, Honolulu. Foreign Office files.',
        'Kahananui, Dorothy. Interview by the author, Honolulu.',
    ]
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'References')]
        + CITE_ROWS(20, 'x')[:3]
        + [(blk('entry', page=20), t) for t in no_year]
        + [(blk('entry', page=20), 'A loose note.')]
        + CITE_ROWS(20, 'z')[:3]
    )
    (s,) = plan(rows, npages=300)['sections']
    assert s['members'][-1] == len(rows) - 1 and s['entries'] == 9


# ------------------------------------------------------------------ review 08 §3 A: entries read from the lines
def _line(text, x, top, pg=50, w=4.0):
    return [
        {'pg': pg, 'x0': x + k * w, 'x1': x + (k + 1) * w, 'top': top, 'bottom': top + 9, 'text': ch}
        for k, ch in enumerate(text)
    ]


def _txt(cs):
    return ''.join(c['text'] for c in cs)


def _words(lines_):
    """One unit per word (an OCR'd page's runs), lines given as (text, x, top, pg)."""
    out = []
    for t, x, top, pg in lines_:
        cs = _line(t, x, top, pg)
        k = 0
        for w in t.split(' '):
            out.append(cs[k : k + len(w)] + cs[k + len(w) : k + len(w) + 1])
            k += len(w) + 1
    return out


HANG = [
    ('Abe, K. 1998. Tales of the Coast. Honolulu:', 72, 100),
    ('Coast Press.', 90, 112),
    ('Baker, L. 2004. Old Roads. Journal of', 72, 124),
    ('Roads 12: 4-19.', 90, 136),
    ('Chang, M. 1987. Field Notes. Tokyo: North', 72, 148),
    ('Books.', 90, 160),
    ('Davis, P., ed. 2011. A Reader. New York: Hill.', 72, 172),
    ('Evans, R. 1975. The Sea Wall. London: Grey', 72, 184),
    ('Books, second edition.', 90, 196),
]


def test_read_entries_splits_one_paragraph_of_hanging_entries():
    units = [sum(_words([(t, x, y, 50) for t, x, y in HANG]), [])]  # one run holding every line (one P, one MCID)
    r = BM.read_entries('bib', units, _txt)
    assert [e['lines'] for e in r['entries']] == [2, 2, 2, 1, 2] and r['fit'] == 1.0 and not r['tangled']
    assert [len(e['parts']) for e in r['entries']] == [1] * 5 and r['entries'][1]['parts'][0][0] == 0
    words = _words([(t, x, y, 50) for t, x, y in HANG])  # one run per word: each entry's words whole
    r2 = BM.read_entries('bib', words, _txt)
    assert [e['lines'] for e in r2['entries']] == [2, 2, 2, 1, 2]
    assert all(f == 0 and l == len(words[u]) - 1 for e in r2['entries'] for u, f, l in e['parts'])


def test_read_entries_reads_index_steps_and_two_columns():
    left = [
        ('abalone, 12, 45', 60, 100),
        ('fishing for, 46', 72, 112),
        ('with nets, and with lines and', 72, 124),
        ('traps, 47', 84, 136),
        ('Abe, Kenji, 88', 60, 148),
    ]
    right = [
        ('adzes, 101', 330, 100),
        ('stone, 104; polished and', 342, 112),
        ('ground, 105', 354, 124),
        ('agriculture. See farming', 330, 136),
    ]
    units = _words([(t, x, y, 50) for t, x, y in left + right])
    r = BM.read_entries('index', units, _txt)
    assert [e['lines'] for e in r['entries']] == [1, 1, 2, 1, 1, 2, 1] and r[
        'fit'
    ] == 1.0  # one turnover alone is no step


def test_an_index_entry_carried_over_a_page_goes_on_past_the_next_page_s_running_head():
    """Sample T11: "Newspapers. See …" ends a page and goes on atop the next, under that page's running head ("INDEX",
    kept as a paragraph of its own). The head is a paragraph of its own, and the turnovers after it stay with their
    entry, so apply (which leaves a running head's paragraph out) and verify (which reads it) read the same entries."""
    p1 = [
        ('abalone, 12, 45', 60, 100),
        ('Abe, Kenji, 88', 60, 112),
        ('adzes, 101', 60, 124),
        ('Newspapers. See Alta California; Au', 60, 136),
        ('Okoa; Hawaiian Gazette', 72, 148),
    ]
    p2 = [
        ('INDEX', 200, 80),
        ('Polynesian; Weekly Argus', 72, 100),
        ('Oahu, 12', 60, 112),
        ('ohia, 33', 60, 124),
        ('Olaa, 4', 60, 136),
    ]
    r = BM.read_entries('index', _words([(t, x, y, 50) for t, x, y in p1] + [(t, x, y, 51) for t, x, y in p2]), _txt)
    assert [(e['kind'], e['lines']) for e in r['entries']] == [('entry', 1)] * 3 + [('entry', 3), ('head', 1)] + [
        ('entry', 1)
    ] * 3
    no_head = [(t, x, y, 51) for t, x, y in p2 if t != 'INDEX']
    r2 = BM.read_entries('index', _words([(t, x, y, 50) for t, x, y in p1] + no_head), _txt)
    assert [(e['kind'], e['lines']) for e in r2['entries']] == [('entry', 1)] * 3 + [('entry', 3)] + [('entry', 1)] * 3


def test_a_run_in_index_entry_longer_than_twelve_lines_is_rebuilt_too(tmp_path):
    """Sample T14: "Japanese National Railways" runs 13 lines (one indent step, its turnovers run in). The 12-line limit
    (a misread author-date list) is a bibliography's; an index entry moves up to REBUILD_LINES_MAX_INDEX lines."""
    short = [
        (0, f'{w}, {10 + k}, {40 + k}') for k, w in enumerate(['abalone', 'Abe, Kenji', 'adzes', 'agriculture', 'Ainu'])
    ]
    long_ = (
        [(0, 'Japanese National Railways, 2, 4; accidents,')]
        + [(12, f'{30 + k}; topic number {k} of the rail-') for k in range(11)]
        + [(12, 'ways, 99')]
    )
    tail = [(0, f'{w}, {50 + k}') for k, w in enumerate(['Kauai', 'Kona', 'Lanai', 'Maui', 'Molokai', 'Niihau'])]
    ls = short + long_ + tail
    paras = [ls[0:7], ls[7:13], ls[13:19], ls[19:]]  # an auto-tagger's paragraphs, cut across the entries
    bl = BODY + [{'S': 'H1', 'text': 'Index', 'page': 4}] + [{'S': 'P', 'lines': p_, 'page': 4} for p_ in paras]
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    out, log, ver = go(tmp_path, src)
    (r,) = log['backmatter']['rebuilt']
    assert r['kind'] == 'index' and r['entries'] == 12 and 'cannot_move' not in r, r
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_bibliography_whose_turnovers_sit_at_the_second_step_reads_them_as_turnovers():
    """Sample T11: the citations' turnovers 18 points in, and an archive list at the end set 9 points in, so the 18-point
    turnovers are the second step found. The step more lines sit on is the turnover step: they line up, and a turnover
    that opens with a year ("1969.") stays with its entry (the repeated-author rule is for a rarer, deeper step)."""
    cites = [
        ('Areen, Ernst. Kalmar laroverks byggnadshistoria. In', 60, 0),
        ('Storskolen i Kalmar, edited by Albin Roosval,', 78, 0),
        ('vol. 1, pp. 101-168. Kalmar: Appeltoffs,', 78, 0),
        ('1923-1924.', 78, 0),
        ('Barrere, Dorothy B. The Kumuhonua Legends.', 60, 0),
        ('Pacific Anthropological Records, no. 3. Honolulu:', 78, 0),
        ('1969.', 78, 0),
        ('Baxley, H. Willis. What I Saw on the', 60, 0),
        ('West Coast. New York: D. Appleton, 1865.', 78, 0),
        ('Bille, Steen Anderson. Extract from the Report.', 60, 0),
        ('Translated by F. Banning. Friend, 1863,', 78, 0),
        ('pp. 2-3; 2 March 1863, pp. 18-20.', 78, 0),
    ] * 3
    archive = [
        ('Landsarkivet. Husforhorslangder, Kalf forsamling,', 60, 0),
        ('Alvsborgs lan, 1850-1880.', 69, 0),
        ('Bishop Museum Library. Fornander Collection;', 60, 0),
        ('Kalanianaole Collection.', 69, 0),
    ]
    rows = [(t, x, 100 + 11 * k, 50 + k // 40) for k, (t, x, _) in enumerate(cites + archive)]
    rows = [(t, x, 100 + 11 * (k % 40), pg) for k, (t, x, _, pg) in enumerate(rows)]
    r = BM.read_entries('bib', _words(rows), _txt)
    assert r['fit'] >= BM.ALIGN_MIN, r['fit']
    assert [e['lines'] for e in r['entries']] == [4, 3, 2, 3] * 3 + [2, 2]


def test_a_repeated_author_s_work_whose_dash_is_lost_starts_an_entry():
    """Sample T19: the repeated author's dash is not in the text layer; each later work's line opens with the dash's period
    ('. "The Dynamics of …"'), on the turnovers' step. It starts an entry; a turnover opening with an ellipsis does not."""
    rows = [
        ('Chay, John. "The American Image of Korea." In Korea', 64),
        ('and the United States. Honolulu: Hawaii, 1984.', 88),
        ('. "The Dynamics of American-Korean Relations." In', 91),
        ('Problems and Prospects. Boulder: Westview, 1977.', 88),
        ('. "Taft-Katsura Memorandum Reconsidered." Pacific', 91),
        ('Historical Review 37 (1968): 321-326.', 88),
        ('Dennett, Tyler. "American Choice in the Far East."', 64),
        ('. . . and in the Pacific, 1922.', 88),
        ('Evans, Ruth. The Sea Wall. London: Grey, 1975.', 64),
        ('Fox, Ann. Rivers. Hilo: Bay Press, 1980.', 64),
    ]
    r = BM.read_entries('bib', _words([(t, x, 100 + 12 * k, 50) for k, (t, x) in enumerate(rows)]), _txt)
    assert [e['lines'] for e in r['entries']] == [2, 2, 2, 2, 1, 1] and r['fit'] == 1.0


def test_read_entries_finds_a_subheading_between_entries_and_refuses_ragged_lines():
    rows = (
        HANG[:4]
        + [('Archival sources', 90, 148)]
        + [
            (
                t,
                x,
                y + 24,
            )
            for t, x, y in HANG[4:]
        ]
    )
    r = BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in rows]), _txt)
    assert [(e['kind'], e['lines']) for e in r['entries']] == [
        ('entry', 2),
        ('entry', 2),
        ('head', 1),
        ('entry', 2),
        ('entry', 1),
        ('entry', 2),
    ]
    ragged = [(t, 72 + (k * 37) % 120, 100 + 12 * k, 50) for k, (t, _, _) in enumerate(HANG)]
    assert BM.read_entries('bib', _words(ragged), _txt)['fit'] < BM.ALIGN_MIN


def test_read_entries_marks_a_unit_that_jumps_back_as_tangled():
    a, b = _line('Abe, K. 1998. Tales.', 72, 100), _line('Baker, L. 2004. Roads.', 72, 112)
    r = BM.read_entries('bib', [a[:5] + b[:5] + a[5:], b[5:]], _txt)
    assert r['tangled'] == [0, 1]


MISALIGNED = [
    [(0, 'Abe, K. 1998. Tales of the Coast.')],
    [(18, 'Honolulu: Coast Press.'), (0, 'Baker, L. 2004. "Old Roads."')],
    [(18, 'Journal of Roads 12: 4-19.'), (0, 'Chang, M. 1987. Field Notes.')],
    [(18, 'Tokyo: North Books.'), (0, 'Davis, P., ed. 2011.')],
    [(18, 'A Reader. New York: Hill.')],
]


@pytest.mark.parametrize('form', [False, True])
@pytest.mark.parametrize('tamper', ['dropped', 'merged', 'twice'])
def test_verify_reads_a_rebuilt_section_itself_and_catches_tampering(tmp_path, tamper, form):
    """form: the text drawn in a form XObject, as OCRmyPDF's layer (Sample T32, T14): verify reads those runs too."""
    import shutil

    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [{'S': 'P', 'lines': ls, 'page': 4} for ls in MISALIGNED]
    )
    src = book(str(tmp_path / 'a.pdf'), 4, bl, form=form)
    out, log, ver = go(tmp_path, src)
    assert ver['backmatter']['problems'] == 0
    assert [(r['printed_entries'], r['entry_tags']) for r in ver['backmatter']['rebuilt']] == [(4, 4)], ver[
        'backmatter'
    ]
    bad = str(tmp_path / 'bad.pdf')
    shutil.copy(out + '.log.json', bad + '.log.json')
    with pikepdf.open(out) as pdf:
        doc = next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document')
        ps = [
            k
            for k in doc.K
            if str(k.get('/S')) == '/P'
            and len(k.K)
            and isinstance(k.K[0], pikepdf.Dictionary)
            and str(k.K[0].get('/S')) == '/BibEntry'
        ]
        b1, b2 = ps[1].K[0], ps[2].K[0]
        if tamper == 'dropped':  # the second entry's BibEntry taken out, its content left in the paragraph
            ps[1].K = pikepdf.Array(list(b1.K))
        elif tamper == 'merged':  # the third entry's content put in the second's BibEntry
            b1.K = pikepdf.Array(list(b1.K) + list(b2.K))
            doc.K = pikepdf.Array([k for k in doc.K if k.objgen != ps[2].objgen])
        else:  # one run of the second entry held by the third too
            b2.K = pikepdf.Array(list(b2.K) + [b1.K[0]])
        pdf.save(bad)
    run('verify.py', src, bad)
    v = json.load(open(bad + '.verify.json'))['backmatter']
    assert v['problems'] >= 1, v
    whys = ' '.join(p['why'] for r in v['rebuilt'] for p in r['problems'])
    assert {'dropped': 'in no entry tag', 'merged': 'hold two printed entries', 'twice': 'held twice'}[
        tamper
    ] in whys, whys


def test_an_entry_carried_over_a_page_keeps_its_runs_on_their_page(tmp_path):
    """Sample T14: the text drawn in each page's form, its MCRs with no /Pg; an entry begun at the foot of page 4 goes on
    in page 5's first paragraph. Its rebuilt paragraph is set on page 4, so the runs moved from page 5 are given page 5
    (else they read as page 4's, and verify finds the entry split)."""
    paras = MISALIGNED[:4] + [
        [
            (18, 'A Reader. New York: Hill.'),
            (0, 'Evans, R. 1975. The Sea Wall.'),
            (18, 'London: Grey Books.'),
            (0, 'Fox, A. 1980. Rivers.'),
            (18, 'Hilo: Bay Press.'),
        ]
    ]
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [{'S': 'P', 'lines': ls, 'page': pg} for ls, pg in zip(paras, [4, 4, 4, 5, 5])]
    )
    src = book(str(tmp_path / 'a.pdf'), 5, bl, form=True, mcr_pg=False)
    out, log, ver = go(tmp_path, src)
    assert ver['backmatter']['problems'] == 0, ver['backmatter']
    assert (
        all(r['printed_entries'] == r['entry_tags'] for r in ver['backmatter']['rebuilt'])
        and log['backmatter']['rebuilt']
    )
    with pikepdf.open(out) as pdf:
        pidx = {p_.obj.objgen: i + 1 for i, p_ in enumerate(pdf.pages)}
        fpg = {pdf.pages[i].obj.Resources.XObject.Fm0.objgen: i + 1 for i in range(len(pdf.pages))}

        def walk(n, inh, bad):
            pg = pidx.get(n.Pg.objgen) if '/Pg' in n else inh
            for k in list(n.K) if isinstance(n.get('/K'), pikepdf.Array) else [n.K] if '/K' in n else []:
                if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                    walk(k, pg, bad)
                elif isinstance(k, pikepdf.Dictionary) and '/Stm' in k:
                    kp = pidx.get(k.Pg.objgen) if '/Pg' in k else pg
                    if kp != fpg[k.Stm.objgen]:
                        bad.append((int(k.MCID), kp, fpg[k.Stm.objgen]))
            return bad

        assert walk(pdf.Root.StructTreeRoot, None, []) == []


def test_an_indented_subheading_between_entries_leaves_the_entry_above_it_complete():
    """fishers (PDF 245): "Published Sources cited in Western languages", indented, between two entries."""
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'Bibliography')]
        + CITE_ROWS(20, 'x')[:3]
        + [(blk('entry', page=20), 'Published Sources cited in Western languages')]
        + CITE_ROWS(20, 'y')[:3]
    )
    shapes = [[72]] + [[72, 90]] * 3 + [[90]] + [[72, 90]] * 3
    C = _bm_chars(rows, shapes)
    (s,) = BM.plan([b for b, _ in rows], 300, lambda i: rows[i][1], (), lambda i: C[i])['sections']
    assert s['wrap'] == [1, 2, 3, 5, 6, 7]
    frag = (
        rows[:3] + [(blk('entry', page=20), 'Coleman, E. and White'), (blk('entry', page=20), 'Kevin White')] + rows[5:]
    )
    C2 = _bm_chars(frag, [[72]] + [[72, 90]] * 2 + [[72], [90]] + [[72, 90]] * 3)
    r = BM.plan([b for b, _ in frag], 300, lambda i: frag[i][1], (), lambda i: C2[i])
    assert all(3 not in s_['wrap'] for s_ in r['sections'])  # an entry cut in two is never read as complete


# ------------------------------------------------------------------ review 08 §3 A: author-date lists (Sample T14, T3)
AD = [
    ('Abe, Kenji', 57, 100),
    ('1998 Tales of the Coast. Honolulu:', 66, 112),
    ('Coast Press.', 93, 124),
    ('2004 Old Roads. Journal of Roads', 66, 136),
    ('12: 4-19.', 93, 148),
    ('Baker, Lee', 57, 160),
    ('1987 Field Notes. Tokyo: North', 66, 172),
    ('Books.', 93, 184),
    ('i990 A Second Book. Tokyo:', 66, 196),
    ('North Books, with a long', 93, 208),
    ('second line.', 93, 220),
    ('Chang, Mei', 57, 232),
    ('2011 A Reader. New York: Hill.', 66, 244),
]


def test_read_entries_reads_an_author_date_list_one_entry_per_author():
    """Sample T14: the author on the margin, each work a step in and led by its year (OCR's "i990" too), its turnovers a
    step further. One entry per author block (each work stays with its author, as printed); the length gate reads the
    longest work, not the block."""
    r = BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in AD]), _txt)
    assert r['layout'] == 'author-date' and r['fit'] == 1.0
    assert [(e['lines'], e['longest']) for e in r['entries']] == [(5, 2), (6, 3), (2, 1)]
    plain = [(t, x, y, 50) for t, x, y in AD if not t[:1].isdigit() and not t.startswith('i990')]  # no year-led works:
    assert 'layout' not in BM.read_entries('bib', _words(plain), _txt)  # not this layout


def _ad_list():
    """Sample T14's shape: the auto-tagger's paragraphs cut across the authors, and one list among them whose Lbl holds a
    year-led line (its LBody the turnovers, and the next author)."""
    P = lambda *ls: {'S': 'P', 'lines': list(ls), 'page': 4}
    return BODY + [
        {'S': 'H1', 'text': 'References', 'page': 4},
        P((0, 'Abe, Kenji'), (9, '1998 Tales of the Coast. Honolulu:'), (36, 'Coast Press.')),
        P(
            (9, '2004 Old Roads. Journal of Roads'),
            (36, '12: 4-19.'),
            (0, 'Baker, Lee'),
            (9, '1987 Field Notes. Tokyo: North'),
        ),
        P((36, 'Books.')),
        {'S': 'L', 'key': 'L1', 'page': 4},
        {'S': 'LI', 'key': 'LI1', 'in': 'L1', 'page': 4},
        {'S': 'Lbl', 'in': 'LI1', 'lines': [(9, '1990 A Second Book. Tokyo: North')], 'page': 4},
        {'S': 'LBody', 'in': 'LI1', 'lines': [(36, 'Books.'), (0, 'Chang, Mei')], 'page': 4},
        {'S': 'LI', 'key': 'LI2', 'in': 'L1', 'page': 4},
        {'S': 'Lbl', 'in': 'LI2', 'lines': [(9, '2011 A Reader. New York: Hill.')], 'page': 4},
        {'S': 'LBody', 'in': 'LI2', 'lines': [(36, 'Second edition, revised.')], 'page': 4},
        P(
            (0, 'Davis, Paul'),
            (9, '2014 Island Talk. Hilo: Bay'),
            (36, 'Press.'),
            (9, '2016 Harbor Songs. Hilo: Bay'),
            (36, 'Press.'),
            (0, 'Evans, Ruth'),
        ),
        P((9, '1975 The Sea Wall. London: Grey'), (36, 'Books, second edition.')),
    ]


def test_an_author_date_list_cutting_across_the_authors_is_dissolved_into_one_entry_per_author(tmp_path):
    src = book(str(tmp_path / 'a.pdf'), 4, _ad_list())
    out, log, ver = go(tmp_path, src)
    bm = log['backmatter']
    assert bm['bib_entries'] == 5 and not bm['refused'], json.dumps(bm)
    (r,) = bm['rebuilt']
    assert r['entries'] == 5 and r['layout'] == 'author-date' and r['lists_dissolved'] == 1
    assert shape(out)[1][4:] == [('H1', []), *[('P', [('BibEntry', [])])] * 5]  # the list and its items gone, emptied
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


# ------------------------------------------------------------------ B1.2 (#227): an author's block over 1,200 characters
def _wrapped(text, x0, x1, width=78):
    """A text set as printed lines: the first at x0, its turnovers at x1."""
    import textwrap

    ls = textwrap.wrap(text, width)
    return [(x0, ls[0]), *[(x1, l) for l in ls[1:]]]


def _long_ad(tmp_path, block, size=4, short=16):
    """An author-date list of short authors, one more block of printed lines before the last four, every paragraph cut across the authors:
    (its entry tags, what was left untagged, what the report lists)."""
    ls = [
        (
            (0, f'Author{chr(65 + n)}, Lee'),
            (9, f'{1950 + n} Tales of Village {chr(65 + n)}. Honolulu: Coast'),
            (36, 'Press, second edition.'),
        )
        for n in range(short)
    ]
    first, last = ([l for x in part for l in x] for part in (ls[:-4], ls[-4:]))
    cut = [
        {'S': 'P', 'lines': x[k : k + n], 'page': p}
        for p, x, n in ((4, first, 4), (5, block, size), (5, last, 4))
        for k in range(0, len(x), n)
    ]
    out, log, ver = go(
        tmp_path, book(str(tmp_path / 'a.pdf'), 5, BODY + [{'S': 'H1', 'text': 'References', 'page': 4}] + cut)
    )
    bm = log['backmatter']
    assert ver['backmatter']['problems'] == 0, ver['backmatter']
    (r,) = bm['rebuilt']
    assert r['layout'] == 'author-date' and r['entries'] == short + 1, bm
    return (
        bm['bib_entries'],
        [(x['why'], x['chars'] > 1200) for x in r.get('not_tagged_entries') or []],
        bm.get('untagged_entries'),
    )


WORKS = [
    f'{1980 + n} The Houses of the Northern Coast and Their Builders, Volume {n}. Honolulu: University Press of the Islands, with maps.'
    for n in range(15)
]
LONG_PROSE = (
    'The islands of the north lie far from the harbor and the road that leads to the old market of the town. ' * 10
)
NOTE_YEAR = '1898 the United States sent a party of men to the north shore to look for water and a place to land. '


def test_an_author_with_many_works_is_one_entry_however_long(tmp_path):
    """dwellings' two longest authors (15 works and 2,078 characters, 11 works and 2,501) had no entry tag: "too long" was the whole block's length."""
    block = [(0, 'Zhang, Lee')] + [l for w in WORKS for l in _wrapped(w, 9, 36)]
    assert _long_ad(tmp_path, block) == (17, [], None)


def test_a_note_in_prose_in_an_author_date_list_is_no_entry_whatever_year_a_line_begins_with(tmp_path):
    """B1.2-1: 2,000 characters of prose; one line stands where a work starts and begins with a year."""
    block = _wrapped(LONG_PROSE, 0, 36, 90)[:11] + _wrapped(NOTE_YEAR + LONG_PROSE, 9, 36, 96)[:11]
    assert sum(len(t) for _, t in block) > 2000 and all(
        sum(len(t) for _, t in x) < 1200 for x in (block[:11], block[11:])
    )
    n, left, listed = _long_ad(tmp_path, block, 12)
    assert (n, left) == (16, [('too_long', True)]) and [x['page'] for x in listed] == [5]


def test_a_single_work_over_the_limit_is_too_long(tmp_path):
    block = [(0, 'Zhang, Lee')] + _wrapped(
        '1990 The Houses of the Coast. Honolulu: University Press. '
        + 'It fills a little; it still will fit its title till all of it fits. ' * 18,
        9,
        36,
        118,
    )
    assert len(block) <= 13 and _long_ad(tmp_path, block)[:2] == (16, [('too_long', True)])


def test_two_lists_are_each_measured_on_their_own_text(tmp_path):
    """dwellings' index is rebuilt after its bibliography: the check mode compared each long author with the text of the last section."""

    def part(names, page):
        return [
            {
                'S': 'P',
                'lines': [
                    l
                    for n in names[k : k + 4]
                    for l in (
                        (0, f'{n}, Lee'),
                        (9, f'1950 Tales of Village {n}. Honolulu: Coast'),
                        (36, 'Press, second edition.'),
                        (9, f'1961 Songs of Village {n}. Honolulu: Coast'),
                        (36, 'Press, third edition.'),
                    )
                ],
                'page': page,
            }
            for k in range(0, len(names), 4)
        ]

    a, b = [[f'{w}{chr(65 + n)}' for n in range(12)] for w in ('Author', 'Writer')]
    parts = BODY + [
        {'S': 'H1', 'text': 'References', 'page': 4},
        *part(a[:8], 4),
        *part(a[8:], 5),
        {'S': 'H1', 'text': 'Works Cited', 'page': 6},
        *part(b[:8], 6),
        *part(b[8:], 7),
    ]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 7, parts))
    assert (
        ver['backmatter']['problems'] == 0
        and [r['entries'] for r in log['backmatter']['rebuilt']] == [12, 12]
        and log['backmatter']['bib_entries'] == 24
    )


def test_how_long_an_authors_longest_work_is():
    L = BM.longest_work
    assert L(['Zhang, Lee', *WORKS]) == max(len(f'Zhang, Lee {WORKS[0]}'), *map(len, WORKS)) and L(WORKS[:2]) == max(
        map(len, WORKS[:2])
    )
    assert (
        L([]) is None and L(['Zhang, Lee']) is None and L(['Zhang, Lee', WORKS[0]]) is None
    )  # one work: the whole block is its length
    for bad in (
        NOTE_YEAR + LONG_PROSE,
        NOTE_YEAR.replace('the', 'The', 1) + LONG_PROSE,
        NOTE_YEAR,  # prose, in capitals too
        '1898 The United States was given the harbor by the University Press of the Islands.',  # a citation's words in a sentence
        '1898 The Press (Merry 2000: 112) told the story of the harbor.',
        '1898',
        '1991 A title with nothing else',
    ):
        assert L(['Zhang, Lee', WORKS[0], bad]) is None and L(['Zhang, Lee', bad, *WORKS]) is None, bad
    assert L(['The note was written for the readers of this book.', *WORKS]) is None and L([LONG_PROSE, *WORKS]) is None


@pytest.mark.parametrize(
    'chars, work, ok',
    [(1200, None, True), (1201, None, False), (2500, 1200, True), (2500, 1201, False), (900, None, True)],
)
def test_the_limit_is_measured_on_the_longest_work(chars, work, ok):
    assert BM.wrappable(('Tales of the Coast. ' * 200)[: chars - 1] + 'x', work) is ok and not BM.wrappable('1931', 4)


def test_a_year_inside_a_works_own_lines_starts_no_work():
    """Only a line where the works start counts: a turnover that begins with a year, or a list in another layout, is measured whole."""
    first, *rest = AD[:4]
    ls = [
        first,
        ('1998 Tales of the Coast. Honolulu: Coast', 66, 112),
        ('1999 and 2001. Press, in two volumes.', 93, 124),
        *AD[3:],
    ]
    r = BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in ls]), _txt)
    n = len(' '.join(t.replace(' ', '') for t, *_ in ls[:3]))  # (_txt() reads no spaces)
    assert r['layout'] == 'author-date' and r['entries'][0]['work'] == n
    assert [('work' in e) for e in r['entries']] == [True, True, False]  # the last author has one work
    plain = [
        (t, x, y) for c, y0 in zip(CITES, range(100, 400, 24)) for t, x, y in ((c[:34], 72, y0), (c[34:], 90, y0 + 12))
    ]
    assert not any(
        'work' in e for e in BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in plain]), _txt)['entries']
    )


def test_a_list_carrying_spoken_text_is_never_dissolved(tmp_path):
    src = book(str(tmp_path / 'a.pdf'), 4, _ad_list())
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        lb = next(e for e in pdf.objects if isinstance(e, pikepdf.Dictionary) and e.get('/S') == pikepdf.Name.LBody)
        lb.ActualText = pikepdf.String('Coast Press.')
        pdf.save(src)
    out, log, ver = go(tmp_path, src)
    bm = log['backmatter']
    assert bm['bib_entries'] == 0 and not bm.get('rebuilt')
    assert [r['rebuild']['why'] for r in bm['refused'] if r.get('rebuild')] == ['list_spoken_text']
    assert shape(out) == shape(src)


def test_a_list_the_work_order_flattened_is_still_dissolved_with_its_labels(tmp_path):
    """Sample T18: the work order flattened the auto-tagger's list (L and LI to Div, Lbl to Span), a label's Span left under
    a Div held a line of an entry; the rebuild takes the flattened list apart as the list it was, labels and all."""
    src = book(str(tmp_path / 'a.pdf'), 4, _ad_list())
    with pikepdf.open(src) as pdf:
        L = next(e for e in pdf.objects if isinstance(e, pikepdf.Dictionary) and e.get('/S') == pikepdf.Name.L)
        wo = {'flatten': [{'obj': f'{L.objgen[0]} {L.objgen[1]}'}]}
    out, log, ver = go(tmp_path, src, wo)
    bm = log['backmatter']
    assert bm['bib_entries'] == 5 and not bm['refused'], json.dumps(bm)
    (r,) = bm['rebuilt']
    assert r['entries'] == 5 and r['lists_dissolved'] == 1 and 'cannot_move' not in r
    assert shape(out)[1][4:] == [('H1', []), *[('P', [('BibEntry', [])])] * 5]  # no Div or Span of the list left behind
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_column_set_at_a_slant_is_measured_along_its_slope():
    """Sample T18: a scanned index page whose margin drifts 4 points from top to foot; main entries near the foot still
    read as on the margin, sub-entries as one indent step. A straight column reads the same."""
    lv_ = [0, 1, 1, 0, 1, 0, 0, 1, 1, 1, 0, 1, 0, 0, 1, 0, 1, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 1, 0, 0]
    for slope in (0.01, -0.01, 0.0):
        lines = [{'pg': 5, 'col': 0, 'x': 72 + 10 * v + slope * 15 * k, 'top': 100 + 15 * k} for k, v in enumerate(lv_)]
        lv, n = BM._levels(lines)
        assert (lv, n) == (lv_, 1), slope
    assert BM._slant(lines) == 0.0


# ------------------------------------------------------------------ review 08 §3 A: numbered and nested lists (Sample T1, T15)
def test_read_entries_keeps_a_numbered_list_s_margin_turnovers_with_their_entry():
    """A numbered list set flush left: "(2) H. Georgi … 1494" then "(1972)." on the margin. Only a numbered line starts
    an entry; a hanging list with numbers reads the same."""
    flush = [
        ('(1) T. Eichten, et al., Phys. Lett. 46B, 281 (1973).', 72, 100),
        ('(2) H. Georgi and S. Glashow, Rev. 28, 1494', 72, 112),
        ('(1972).', 72, 124),
        ('(3) see also, B. Barish, et al., PRL 32, 1387.', 72, 136),
        ('(4) A. Benvenuti, et al., Phys. Rev. 34;', 72, 148),
        ('A. Benvenuti, Proceedings, Paris, 1975.', 72, 160),
    ]
    r = BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in flush]), _txt)
    assert [e['lines'] for e in r['entries']] == [1, 2, 1, 2]
    plain = [(re.sub(r'^\(\d\) ', '', t), x, y) for t, x, y in flush]  # no numbers: margin lines start
    assert [
        e['lines'] for e in BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in plain]), _txt)['entries']
    ] == [1] * 6


def _numlist(items, nested_at=None):
    """A numbered list: each item an Lbl "(n)" on the margin and an LBody 27 points in (its turnovers under its text)."""
    bl = BODY + [{'S': 'H1', 'text': 'References', 'page': 4}, {'S': 'L', 'key': 'L1', 'page': 4}]
    for k, lines in enumerate(items, 1):
        bl += [
            {'S': 'LI', 'key': f'LI{k}', 'in': 'L1', 'page': 4},
            {'S': 'Lbl', 'in': f'LI{k}', 'text': f'({k})', 'page': 4},
        ]
        if k == nested_at:  # the auto-tagger nested a list in this item's body (Sample T15)
            bl += [
                {'S': 'LBody', 'key': f'LB{k}', 'in': f'LI{k}', 'page': 4},
                {'S': 'P', 'in': f'LB{k}', 'lines': [(27, lines[0])], 'page': 4},
                {'S': 'L', 'key': 'N1', 'in': f'LB{k}', 'page': 4},
                {'S': 'LI', 'key': 'NI', 'in': 'N1', 'page': 4},
                {'S': 'LBody', 'in': 'NI', 'lines': [(27, t) for t in lines[1:]], 'page': 4},
            ]
        else:
            bl.append({'S': 'LBody', 'in': f'LI{k}', 'lines': [(27, t) for t in lines], 'page': 4})
    return bl


NUMREFS = [
    ['T. Eichten, et al., Phys. Lett. 46B, 281 (1973).'],
    ['H. Georgi and S. Glashow, Phys. Rev. Lett. 28,', '1494 (1972).'],
    ['B. Barish, et al., PRL 32, 1387 (1974).'],
    ['A. Benvenuti, et al., Phys. Rev. Lett. 34, 419 (1975);', 'Proceedings, Paris, 1975.'],
    ['A. Asratyan, et al., IHEP Preprint 75-105 (1975).'],
    ['R. Barnett, Fermilab Conf. 75/71-THY (1975),', 'presented at this conference.'],
]


def test_a_numbered_list_whose_items_are_the_entries_is_tagged_in_place(tmp_path):
    """Sample T1 (p.292): the labels on the margin, the text and its turnovers 27 points in. Read with its labels, each
    item lines up: BibEntry in each LBody, the list kept, nothing rebuilt."""
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, _numlist(NUMREFS)))
    bm = log['backmatter']
    assert bm['bib_entries'] == 6 and not bm['refused'] and not bm.get('rebuilt'), bm
    assert shape(out)[1][4:] == [('H1', []), ('L', [('LI', [('Lbl', []), ('LBody', [('BibEntry', [])])])] * 6)]


def test_a_numbered_list_with_a_nested_list_and_items_cut_across_is_dissolved_whole(tmp_path):
    """Sample T15 (p.298), T3 and T1 (p.318): the labels hold each entry's first line, the bodies its turnovers, but one
    body runs on into the next entry and another holds a nested list; the outer list and the nested one are taken apart
    together into one paragraph per entry."""
    LI = lambda k: [{'S': 'LI', 'key': f'LI{k}', 'in': 'L1', 'page': 4}]
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'References', 'page': 4}, {'S': 'L', 'key': 'L1', 'page': 4}]
        + LI(1)
        + [{'S': 'Lbl', 'in': 'LI1', 'text': '(1) T. Eichten, et al., Phys. Lett. 46B, 281 (1973).', 'page': 4}]
        + LI(2)
        + [
            {'S': 'Lbl', 'in': 'LI2', 'text': '(2) H. Georgi and S. Glashow, Phys. Rev. Lett. 28,', 'page': 4},
            {
                'S': 'LBody',
                'in': 'LI2',
                'lines': [(27, '1494 (1972).'), (0, '(3) B. Barish, et al., PRL 32, 1387 (1974).')],
                'page': 4,
            },
        ]
        + LI(3)
        + [
            {'S': 'Lbl', 'in': 'LI3', 'text': '(4) A. Benvenuti, et al., Phys. Rev. Lett. 34, 419 (1975);', 'page': 4},
            {'S': 'LBody', 'key': 'LB3', 'in': 'LI3', 'page': 4},
            {'S': 'P', 'in': 'LB3', 'lines': [(27, 'Proceedings, Paris, 1975.')], 'page': 4},
            {'S': 'L', 'key': 'N1', 'in': 'LB3', 'page': 4},
            {'S': 'LI', 'key': 'NI', 'in': 'N1', 'page': 4},
            {
                'S': 'LBody',
                'in': 'NI',
                'lines': [(0, '(5) A. Asratyan, et al., IHEP Preprint 75-105 (1975).')],
                'page': 4,
            },
        ]
        + LI(4)
        + [
            {'S': 'Lbl', 'in': 'LI4', 'text': '(6) R. Barnett, Fermilab Conf. 75/71-THY (1975),', 'page': 4},
            {'S': 'LBody', 'in': 'LI4', 'lines': [(27, 'presented at this conference.')], 'page': 4},
        ]
    )
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    out, log, ver = go(tmp_path, src)
    bm = log['backmatter']
    assert bm['bib_entries'] == 6 and not bm['refused'], bm
    (r,) = bm['rebuilt']
    assert r['entries'] == 6 and r['lists_dissolved'] == 1
    assert shape(out)[1][4:] == [
        ('H1', []),
        *[('P', [('BibEntry', [])])] * 6,
    ]  # both lists, their items and labels gone
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_list_running_past_the_section_is_taken_apart_and_its_last_item_left_a_plain_paragraph(tmp_path):
    """The auto-tagger's list holds a contributor's note after the references (the section's trim leaves it out). The
    list is taken apart whole; the note becomes a paragraph of its own, never a BibEntry, and doesn't refuse the rest."""
    bl = BODY + [{'S': 'H1', 'text': 'References', 'page': 4}, {'S': 'L', 'key': 'L1', 'page': 4}]
    firsts = [
        ('(1) T. Eichten, et al., Phys. Lett. 46B, 281 (1973).', ''),
        ('(2) H. Georgi and S. Glashow, Phys. Rev. Lett. 28,', '1494 (1972).'),
        ('(3) B. Barish, et al., PRL 32, 1387 (1974).', ''),
        ('(4) A. Benvenuti, et al., Phys. Rev. Lett. 34, 419 (1975);', 'Proceedings, Paris, 1975.'),
        ('(5) A. Asratyan, et al., IHEP Preprint 75-105 (1975).', ''),
    ]
    for k, (a, b) in enumerate(firsts, 1):  # item 2's body runs on into entry 3: the list cuts across the entries
        bl += [{'S': 'LI', 'key': f'LI{k}', 'in': 'L1', 'page': 4}, {'S': 'Lbl', 'in': f'LI{k}', 'text': a, 'page': 4}]
        body = [(27, b)] if b else []
        if k == 2:
            body += [(0, firsts[2][0])]
        if k == 3:
            continue  # (its first line drawn in item 2's body)
        if body:
            bl.append({'S': 'LBody', 'in': f'LI{k}', 'lines': body, 'page': 4})
    bl = [b for b in bl if not (b.get('in') == 'LI3' or b.get('key') == 'LI3')]
    bl += [
        {'S': 'LI', 'key': 'LI9', 'in': 'L1', 'page': 4},
        {
            'S': 'LBody',
            'in': 'LI9',
            'lines': [(0, 'Kim Lee is a professor of physics at the University of Hawaii.')],
            'page': 4,
        },
    ]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    assert bm['bib_entries'] == 5 and not bm['refused'], json.dumps(bm)
    assert bm['rebuilt'][0]['lists_dissolved'] == 1
    assert shape(out)[1][4:] == [('H1', []), *[('P', [('BibEntry', [])])] * 5, ('P', [])]
    assert ver['backmatter']['problems'] == 0


def test_a_running_head_with_a_separator_is_a_running_head_and_never_inside_an_entry():
    """Sample T14 (p.214): "References • 201", carried by an auto-tagger's paragraph across the page break."""
    assert (
        BM.running_head('References • 201')
        and BM.running_head('201 | Index')
        and not BM.running_head('Fruin, W. Mark 1983')
    )
    rows = [
        ('Fujishima Shigeru', 57, 700, 213),
        ('1960 Toiretto bucho. Tokyo: Bungei.', 66, 712, 213),
        ('References • 201', 282, 40, 214),
        ('Gamst, Frederick C.', 57, 60, 214),
        ('1980 The Hoghead. New York: Holt.', 66, 72, 214),
        ('Geertz, Clifford', 57, 84, 214),
        ('1973 The Interpretation of Cultures.', 66, 96, 214),
    ]
    r = BM.read_entries('bib', _words(rows), _txt)
    assert [(e['kind'], e['lines']) for e in r['entries']] == [('entry', 2), ('head', 1), ('entry', 2), ('entry', 2)]


def test_a_first_entry_with_no_citation_signal_is_read_with_its_turnover(tmp_path):
    """Sample T1 (p.571): the first entry's first line has no year ("Aharonov and Bohm 59--Y. Aharonov and D. Bohm,"), its
    turnover sits in the next paragraph; the rebuild reads them together, never the turnover as an entry of its own."""
    lines = [
        [(0, 'Abe and Baker 98--K. Abe and L. Baker,')],
        [(18, 'Tales of the Coast. Honolulu, 1998.'), (0, 'Chang 87--M. Chang, Field Notes.')],
        [(18, 'Tokyo: North Books, 1987.'), (0, 'Davis 11--P. Davis, A Reader.')],
        [(18, 'New York: Hill, 2011.'), (0, 'Evans 75--R. Evans, The Sea Wall.')],
        [(18, 'London: Grey Books, 1975.')],
    ]
    bl = BODY + [{'S': 'H1', 'text': 'References', 'page': 4}] + [{'S': 'P', 'lines': ls, 'page': 4} for ls in lines]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    assert bm['bib_entries'] == 4 and not bm['refused'], json.dumps(bm)
    assert bm['rebuilt'][0]['paragraphs'] == 5 and shape(out)[1][5:] == [('P', [('BibEntry', [])])] * 4


def test_a_list_with_an_element_id_nothing_names_is_still_dissolved(tmp_path):
    """Sample T15, T28: the auto-tagger gives its lists an /ID that nothing refers to; it goes with the list."""
    src = book(str(tmp_path / 'a.pdf'), 4, _ad_list())
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        L = next(e for e in pdf.objects if isinstance(e, pikepdf.Dictionary) and e.get('/S') == pikepdf.Name.L)
        L.ID = pikepdf.String('2678')
        pdf.Root.StructTreeRoot.IDTree = pikepdf.Dictionary(Names=pikepdf.Array([pikepdf.String('2678'), L]))
        pdf.save(src)
    out, log, ver = go(tmp_path, src)
    assert log['backmatter']['bib_entries'] == 5 and log['backmatter']['rebuilt'][0]['lists_dissolved'] == 1
    with pikepdf.open(out) as pdf:  # the ID tree left with no name pointing outside the tree
        assert list(pdf.Root.StructTreeRoot.IDTree.get('/Names', [])) == []


def test_an_author_name_tagged_as_a_heading_never_ends_a_bibliography():
    """Sample T3: works listed under each author, the author's name tagged H2-H4 by the auto-tagger."""
    for t in ('Frey, R.', 'Froggatt, W. W.', 'Frota-Pessoa, O.', 'Frey, R., Tiensuu, L., and Stora, R.'):
        assert BM.inert_heading(t, 'bib') and not BM.inert_heading(t, 'index')
    for t in ('Conclusion, Part II', 'Smith, John', 'Bibliography', 'Chapter 3. Frey, R.'):
        assert not BM.inert_heading(t, 'bib')


# ------------------------------------------------------------------ Sample T3: an OCR layer's author-date bibliography
def test_a_chapter_with_short_paragraphs_still_ends_a_reference_list():
    """R3 with short body paragraphs (about 120 characters): three in a row with no citation still end the list."""
    short = 'The next chapter begins with a short paragraph of plain prose, written in the usual way for readers here.'
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'References')]
        + CITE_ROWS(20, 'x')
        + [(blk('entry', page=21), 'Chapter 3. The Second Essay')]
        + [(blk('entry', page=21), short)] * 10
    )
    (s,) = plan(rows, npages=300)['sections']
    assert s['members'][-1] == 6 and s['entries'] == 6


def test_years_alone_and_volume_pages_keep_a_reference_list_going():
    """An OCR layer's paragraphs: each work's year a paragraph of its own, its title cut from its "22:249-270"."""
    parts = [
        '1919',
        'Fruit flies of the genus Dacus from the islands',
        'Philipp. J. Sci. 15(5): 411-443, 2 pls.',
        '1921',
        'Musca inferior, type of a new genus of flies',
        'Ann. trop. Med. Parasit. 14:333-340.',
    ]
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'References')]
        + CITE_ROWS(20, 'x')
        + [(blk('entry', page=21), t) for t in parts]
        + CITE_ROWS(21, 'y')
    )
    (s,) = plan(rows, npages=300)['sections']
    assert s['members'][-1] == len(rows) - 1


@pytest.mark.parametrize(
    't',
    [
        'Bock,I. R.',
        'Beaver, 0.',
        'Cresson, E.T., Jr.',
        'Brauer, F., and von Bergenstamm, J.E.',
        'Bibliography 705 Basden, E. B.',
        '708 Bibliography Billberg, G. J.',
        '833: 1-2.',
        '(5)10:90-94.',
        '85: 425-449, 2 tables, 3 pls. Carson, H. L., and Wheeler, M. R.',
    ],
)
def test_pieces_of_entries_tagged_as_headings_never_end_a_bibliography(t):
    assert BM.inert_heading(t, 'bib')


@pytest.mark.parametrize('t', ['Primary Sources', 'Archives, 1900-1950', 'Chapter 3. The Second Essay'])
def test_a_real_subheading_is_not_a_piece_of_an_entry(t):
    assert not BM.inert_heading(t, 'bib')


def test_a_page_written_out_of_order_is_read_top_to_bottom():
    """Sample T3's OCR layer: the years and first lines first, then their turnovers; each line a run of its own."""
    rows = [
        ('1910 Dipterologische Sammelreise nach Korsika.', 72, 100),
        ('1911 Weitere Sammelreise nach Korsika.', 72, 124),
        ('Dt. ent. Z. 1910: 635-665.', 110, 112),
        ('Dt. ent. Z. 1911: 62-100.', 110, 136),
    ]
    r = BM.read_entries('bib', [_line(t, x, y) for t, x, y in rows], _txt)
    assert [(e['lines'], [u for u, _, _ in e['parts']]) for e in r['entries']] == [(2, [0, 2]), (2, [1, 3])]


def test_a_line_whose_year_comes_last_in_the_layer_reads_year_first():
    year, text = _line('1906', 72, 100), _line(' Noch einige neue Namen.', 88, 100)
    (l,) = BM.read_lines([text, year])
    assert _txt(BM.line_chars(l, [text, year])).startswith('1906')


def test_a_repeated_authors_works_a_step_further_in_each_start_an_entry():
    """Sample T32 (scanned, OCR): the repeated author's dash is not in the text layer, so each of that author's works opens
    at its year, a step further in than the turnovers. Each starts an entry and counts as lined up; a turnover a step
    further in that opens with no year stays in its entry."""
    rows = [
        ('Conze, Edward (1954), Buddhist Texts Through the Ages.', 58, 100),
        ('New York: Philosophical Library.', 76, 112),
        ('(1956), Buddhist Meditation. London: George Allen &', 99, 124),
        ('Unwin, Ltd.', 76, 136),
        ('trans. (1967), The Middle Length Sayings I. London:', 96, 148),
        ('Luzac & Co.', 76, 160),
        ('Corless, Roger (1995), "Pure Land Piety," in Buddhist', 58, 172),
        ('Spirituality. New York: Crossroad.', 76, 184),
        ('Dumoulin, Heinrich (1963), A History of Zen.', 58, 196),
        ('Boston: Beacon Press.', 76, 208),
        ('(1988), Zen Buddhism: A History. New York:', 98, 220),
        ('Macmillan.', 76, 232),
    ]
    r = BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in rows]), _txt)
    assert [(e['kind'], e['lines']) for e in r['entries']] == [('entry', 2)] * 6 and r['fit'] == 1.0
    rows[4] = ('The Middle Length Sayings I. London:', 96, 148)
    r = BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in rows]), _txt)
    assert [e['lines'] for e in r['entries']] == [2, 4, 2, 2, 2] and r['fit'] < 1.0


def test_authors_named_left_of_the_years_are_headings_and_each_work_an_entry():
    rows = [
        ('Frey, R.', 60, 100),
        ('1917 Ein Beitrag zur Kenntnis.', 72, 112),
        ('Vet.-Soc. Forh. 59: 1-36.', 110, 124),
        ('1921 Studien uber den Bau.', 72, 136),
        ('Acta Soc. Fauna 48: 1-247.', 110, 148),
        ('Froggatt, W. W.', 60, 160),
        ('1909 Report of insects.', 72, 172),
        ('1910 The fauna of Nauru.', 72, 184),
        ('Proc. Linn. Soc. 35: 407-410.', 110, 196),
    ]
    r = BM.read_entries('bib', _words([(t, x, y, 50) for t, x, y in rows]), _txt, author_heads=True)
    assert [(e['kind'], e['lines']) for e in r['entries']] == [
        ('head', 1),
        ('entry', 2),
        ('entry', 2),
        ('head', 1),
        ('entry', 1),
        ('entry', 2),
    ]
    assert r['fit'] == 1.0 and 'layout' not in r


def test_list_items_left_with_only_their_labels_are_read_and_dissolved(tmp_path):
    """Sample T3: the auto-tagger's lists hold each work's year-led line as a label, with no body (removed as empty); the
    turnovers sit in the paragraphs after. Without reading the labels the works would join the entry before them."""
    P = lambda *ls: {'S': 'P', 'lines': list(ls), 'page': 4}
    bl = _ad_list()
    i = next(k for k, b in enumerate(bl) if b.get('key') == 'L1')
    assert [b['S'] for b in bl[i : i + 7]] == ['L', 'LI', 'Lbl', 'LBody', 'LI', 'Lbl', 'LBody']
    bl[i : i + 7] = [
        {'S': 'L', 'key': 'L1', 'page': 4},
        {'S': 'LI', 'key': 'LI1', 'in': 'L1', 'page': 4},
        {'S': 'Lbl', 'in': 'LI1', 'lines': [(9, '1990 A Second Book. Tokyo: North')], 'page': 4},
        P((36, 'Books.'), (0, 'Chang, Mei')),
        {'S': 'L', 'key': 'L2', 'page': 4},
        {'S': 'LI', 'key': 'LI2', 'in': 'L2', 'page': 4},
        {'S': 'Lbl', 'in': 'LI2', 'lines': [(9, '2011 A Reader. New York: Hill.')], 'page': 4},
        P((36, 'Second edition, revised.')),
    ]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    assert bm['bib_entries'] == 5 and not bm['refused'], json.dumps(bm)
    (r,) = bm['rebuilt']
    assert r['entries'] == 5 and r['lists_dissolved'] == 2
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_reference_list_drawn_out_of_order_is_rebuilt_and_verify_reads_it_the_same(tmp_path):
    """An OCR layer written out of order: the second entry's first line comes before the first entry's turnover. apply reads
    the page top to bottom, records it (visual_pages), and verify reads the result the same way."""
    P = lambda *ls: {'S': 'P', 'lines': list(ls), 'page': 4}
    bl = BODY + [
        {'S': 'H1', 'text': 'References', 'page': 4},
        P((0, 'Abe, K. 1998. Tales of the Coast. Honolulu:'), (0, 'Baker, L. 2004. Old Roads. Journal of', -13)),
        P((18, 'Coast Press.', 13), (18, 'Roads 12: 4-19.')),
        P((0, 'Chang, M. 1987. Field Notes. Tokyo: North'), (18, 'Books.'), (0, 'Davis, P. 2011. A Reader. New York:')),
        P((18, 'Hill and Sons.')),
    ]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    assert bm['bib_entries'] == 4 and not bm['refused'], json.dumps(bm)
    (r,) = bm['rebuilt']
    assert r['entries'] == 4 and r['visual_pages'] == [4]
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_rebuilt_entry_reads_its_year_first_when_the_layer_wrote_it_after_the_text(tmp_path):
    """Sample T3's OCR layer: each work's year drawn after its text on the same line. The rebuilt paragraph holds the year's
    run first, as printed (and the plan's line-up check then sees one line, starting at the margin)."""
    rows = [
        (30, 'Abe, K. Tales of the Coast. Honolulu:'),
        (0, '1998'),
        (48, 'Coast Press.'),
        (30, 'Baker, L. Old Roads. Journal of'),
        (0, '2004'),
        (48, 'Roads 12: 4-19.'),
        (30, 'Chang, M. Field Notes. Tokyo: North'),
        (0, '1987'),
        (48, 'Books.'),
        (30, 'Davis, P. A Reader. New York: Hill'),
        (0, '2011'),
        (48, 'and Sons.'),
    ]
    row_of = [0, 0, 1, 2, 2, 3, 4, 4, 5, 6, 6, 7]
    ls = [(dx, t, 13 * (k - row_of[k])) for k, (dx, t) in enumerate(rows)]
    P = lambda *xs: {'S': 'P', 'lines': list(xs), 'page': 4}
    bl = BODY + [{'S': 'H1', 'text': 'References', 'page': 4}, P(*ls[0:5]), P(*ls[5:9]), P(*ls[9:12])]
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    assert bm['bib_entries'] == 4 and not bm['refused'], json.dumps(bm)
    assert ver['backmatter']['problems'] == 0
    with pikepdf.open(out) as pdf:
        bes = [e for e in pdf.objects if isinstance(e, pikepdf.Dictionary) and e.get('/S') == pikepdf.Name.BibEntry]
        firsts = sorted(
            int(k.MCID) if isinstance(k, pikepdf.Dictionary) else int(k)
            for be in bes
            for k in [list(be.K)[0] if isinstance(be.K, pikepdf.Array) else be.K]
        )
    assert firsts == [2, 5, 8, 11]  # each entry's first run: its year (MCID 0 is the heading)


def test_a_running_head_across_the_gutter_does_not_join_two_columns():
    """Sample T3's index: the running head, inside the Index, crosses a narrow gutter. The page still reads as two columns,
    in whatever order its runs come (the rebuilt tags alternate between the columns, four lines at a time)."""

    def ch(t, x, top):
        return [
            {'text': a, 'x0': x + 3.4 * i, 'x1': x + 3.4 * (i + 1), 'top': top, 'bottom': top + 7.7, 'pg': 9}
            for i, a in enumerate(t)
        ]

    head = ch('Index 803', 190, 57)  # 190 to 220.6, across the gutter
    left = [ch(f'left{r:02d} Smith', 160, 80 + 10 * r) for r in range(40)]  # 160 to 200.8
    right = [ch(f'right{r:02d} Jones, {r}', 211, 80 + 10 * r) for r in range(40)]
    assert len(BM._columns([c for u in [head] + left + right for c in u])) == 2
    units = [head]
    for g in range(0, 40, 4):
        units += left[g : g + 4] + right[g : g + 4]
    lines = BM.read_lines(units)
    texts = [''.join(units[u][k]['text'] for u, k in l['chars']) for l in lines]
    assert all(not ('left' in t and 'right' in t) for t in texts), texts[:6]
    assert sum(t.startswith('left') for t in texts) == 40 and sum(t.startswith('right') for t in texts) == 40
    head_line = [t for t in texts if 'Index' in t]
    assert head_line == ['Index803'], texts[:4]  # the head stays one line, across the cut


def test_a_heading_above_and_a_page_number_below_the_gutter_do_not_join_two_columns():
    """Sample T18 (PDF 194): the index's first page has its heading over both columns and its page number centred under
    them, two lines across the gutter where one is allowed. The page's top and foot lines don't count; a page set in one
    column stays one."""

    def ch(t, x, top):
        return [
            {'text': a, 'x0': x + 3.4 * i, 'x1': x + 3.4 * (i + 1), 'top': top, 'bottom': top + 7.7, 'pg': 9}
            for i, a in enumerate(t)
        ]

    head, foot = ch('INDEXES', 187, 160), ch('173', 201, 548)  # both across the whole gutter (200.8 to 211)
    left = [ch(f'left{r:02d} Smith', 160, 200 + 10 * r) for r in range(20)]
    right = [ch(f'right{r:02d} Jones, {r}', 211, 200 + 10 * r) for r in range(20)]
    assert len(BM._columns([c for u in [head, foot] + left + right for c in u])) == 2
    one = [ch(f'line{r:02d} of a page set in one column, read across', 120, 200 + 10 * r) for r in range(20)]
    assert len(BM._columns([c for u in [head, foot] + one for c in u])) == 1


def test_a_page_whose_layer_alternates_between_the_columns_is_read_column_by_column():
    """Sample T19 (PDF 245): the OCR layer writes the two columns a few lines at a time, each column top to bottom. Read in
    content order, a right-column turnover followed a left-column entry and joined it; the page is read column by column
    (visual_pages), so the entry that runs from the foot of the left column on into the right one stays whole."""
    L = [
        ('Abe, K.: role in', 60, 100),
        ('Korea, 12', 70, 110),
        ('Baker, L.: view of', 60, 120),
        ('the treaty of', 70, 130),
    ]
    R = [
        ('in Seoul, 1885-', 230, 100),
        ('1887, 20', 230, 110),
        ('Chang, M., 30', 220, 120),
        ('Davis, P., 40', 220, 130),
    ]
    order = L[:2] + R[:2] + L[2:] + R[2:]  # two lines of each column at a time
    r = BM.read_entries('index', _words([(t, x, y, 50) for t, x, y in order]), _txt)
    assert r.get('visual_pages') == [50]
    texts = [
        ' '.join(
            _txt(
                [c for u, a, b in e['parts'] for c in _words([(t, x, y, 50) for t, x, y in order])[u][a : b + 1]]
            ).split()
        )
        for e in r['entries']
    ]
    assert [e['lines'] for e in r['entries']] == [2, 4, 1, 1], texts


def test_running_heads_and_page_numbers_inside_the_section_stand_alone():
    """Samples T5 and T7: the running head ("SUBJECT INDEX", "1916 LITERAT U RE CITED IN SUPPLEMENT") and a page number kept
    as text at a page's top or foot are lines of their own, never part of the entry before or after them."""

    def ch(t, x, top, pg):
        return [
            {'text': a, 'x0': x + 3.4 * i, 'x1': x + 3.4 * (i + 1), 'top': top, 'bottom': top + 7.7, 'pg': pg}
            for i, a in enumerate(t)
        ]

    units = []
    for pg, head in ((5, 'SUBJECT INDEX'), (6, '1916 LITERAT U RE CITED IN SUPPLEMENT')):
        units.append(ch(head, 150, 40, pg))
        for r in range(6):
            units.append(ch(f'Entry{pg}{r}, {10 + r}', 60, 60 + 10 * r, pg))
        units.append(ch(f'60{pg}', 200, 300, pg))  # the page number alone at the foot
    rd = BM.read_entries('index', units, lambda cs: ''.join(c['text'] for c in cs))
    kinds = [(e['kind'], e['parts'][0][0]) for e in rd['entries']]
    assert [k for k, _ in kinds].count('head') == 4 and [k for k, _ in kinds].count('entry') == 12, kinds
    assert all(len({u for u, _, _ in e['parts']}) == 1 for e in rd['entries'])  # nothing joined to a neighbour
    assert not BM.EDGE_HEAD.match('indexfossils,23') and not BM.EDGE_NUM.match('civil')


def test_the_replan_takes_paragraphs_read_from_the_lines_as_lined_up():
    """The re-plan's tests for a rebuilt section are count, signal and length: a paragraph apply.py rebuilt from the lines
    (`read`) holds one printed entry, lined up by that read, whatever alignment() makes of its characters (Samples T3, T5,
    T28: refused still_refused / entries_not_aligned when the two readings differed)."""
    first = [[(90, c[:20]), (72, c[20:])] for c in CITES]  # first-line indents: alignment() reads them misaligned
    rows = [(blk('head', 'H1', level=1), 'References')] + [(blk('entry'), c) for c in CITES]
    chars = [[]] + stack(*first)
    r = cplan(rows, chars)
    assert not r['sections'] and r['refused'][0]['why'] == 'entries_not_aligned'
    rows = [(blk('head', 'H1', level=1), 'References')] + [
        ({**blk('entry'), 'read': True, 'rebuilt': True}, c) for c in CITES
    ]
    r = cplan(rows, chars)
    assert r['sections'] and r['sections'][0]['wrap'] == [1, 2, 3, 4, 5, 6]


def test_an_entry_the_replan_leaves_untagged_is_recorded_not_refused(tmp_path):
    """Samples T2, T3: a year alone on the margin, read as an entry of its own, one of many, too short to wrap: the section is
    written, that paragraph left plain and recorded (`not_tagged`, with why), within the 10% of entries not moved."""
    cites = [f'Author{n}, A. {1950 + n}. A Study of Things, Part {n}. Honolulu: Press.' for n in range(14)]
    lines = []
    for n, c in enumerate(cites):
        lines += [c[:34], (18, c[34:])]
        if n == 6:
            lines += ['1931']
    P = lambda xs: {'S': 'P', 'lines': xs, 'page': 4}
    bl = (
        BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + [P(lines[k : k + 5]) for k in range(0, len(lines), 5)]
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))
    bm = log['backmatter']
    rb = (bm.get('rebuilt') or [{}])[0]
    assert bm['bib_entries'] == 14, json.dumps(bm)[:1500]
    assert ver['backmatter']['problems'] == 0, ver['backmatter']
    assert rb.get('not_tagged') == 1 and rb['not_tagged_entries'][0]['why'] == 'too_short', rb
    assert (
        bm['untagged_entries'] == [{'page': 4, 'starts': '1931'}] and bm['sections'][0]['entries'] == 14
    )  # listed for a person


def _paged_list(tmp_path, split):
    """A bibliography whose paragraphs already are the printed entries, but for one in two paragraphs when split (expedition's shape)."""
    cites = [f'Author{n}, A. {1950 + n}. A Study of Things, Part {n}. Honolulu: Press.' for n in range(24)]
    bl = BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
    for n, c in enumerate(cites):
        two = [c[:34], (18, c[34:])]
        bl += (
            [{'S': 'P', 'lines': [x], 'page': 4} for x in two]
            if n == 6 and split
            else [{'S': 'P', 'lines': two, 'page': 4}]
        )
    return go(tmp_path, book(str(tmp_path / 'a.pdf'), 4, bl))


def test_an_entry_without_a_tag_among_lined_up_paragraphs_is_listed(tmp_path):
    """02c-F1: the section isn't rebuilt, so nothing named the entry that stands in two paragraphs."""
    _, log, ver = _paged_list(tmp_path, True)
    bm = log['backmatter']
    assert 'rebuilt' not in bm and bm['bib_entries'] == 23 and ver['backmatter']['problems'] == 0, bm
    assert bm['untagged_entries'] == [{'page': 4, 'starts': 'Author6, A. 1956. A Study of Thing', 'pieces': 2}]


def test_a_bibliography_whose_entries_all_got_their_tag_lists_none(tmp_path):
    _, log, _ = _paged_list(tmp_path, False)
    bm = log['backmatter']
    assert bm['bib_entries'] == 24 and 'untagged_entries' not in bm and 'untagged' not in bm['sections'][0]


def test_which_paragraphs_count_as_entries_without_a_tag():
    """Pieces join the entry they belong to; a contributor's note, a paragraph with spoken text and a rebuild's subheading are none."""
    tx = [
        'Abe, K. 1998. Tales.',
        'Baker, L. 2004. Old',
        'Roads. Hill.',
        'Chang, M. 1987. Notes.',
        'Davis, P. 2011. A',
        'Rosa Lee is a professor of history at a college.',
        'Reader.',
        'Spoken, S. 1990.',
        'Maps',
        '',
    ]
    first = dict(enumerate(['start', 'start', 'cont', 'start', 'start', 'start', 'cont', 'start', 'start', 'start']))
    blocks = [blk('entry', page=p) for p in (4, 4, 5, 5, 5, 5, 6, 6, 6, 6)]
    blocks[7]['spoken'] = True
    blocks[8]['nowrap'] = True
    got = BM.untagged(range(10), [0, 3], first, blocks, lambda i: tx[i])
    assert got == [
        {'page': 4, 'starts': tx[1], 'pieces': 2},
        {'page': 5, 'starts': tx[4]},
        {'page': 6, 'starts': tx[6]},
    ]
    blocks[4]['own'] = True  # the publisher's own BibEntry stands in it
    assert [x['starts'] for x in BM.untagged(range(10), [0, 3], first, blocks, lambda i: tx[i])] == [tx[1], tx[6]]


# ------------------------------------------------------------------ review 10 F1: a next chapter whose paragraphs cite sources
CITED_BODY = [
    'As Linnekin (1990: 45) argues, the chiefs held the land in trust; see also Kameeleihiwa (1992) and Kirch (2010).',
    'The council met again in 1898 (Kuykendall 1967, 3: 650-652), and the vote was taken the next day after a long debate.',
    'However, the archive shows the villages were moved after the war (Merry 2000: 112), and the land was sold.',
]


@pytest.mark.parametrize('title', ['Chapter 3. The Second Essay', '3 Land and Law in the Kingdom'])
@pytest.mark.parametrize('body_shape', [[72], [90, 72, 72]], ids=['block', 'indented'])
def test_a_next_chapter_whose_paragraphs_cite_sources_ends_the_reference_list(title, body_shape):
    """review 10 F1 (author-date books): the next chapter's body carries in-text citations; it never joins the first
    References (block layout: 11 body paragraphs were tagged BibEntry; indented: the first list was refused)."""
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'References')]
        + CITE_ROWS(20, 'x')
        + [(blk('entry', page=21), title)]
        + [(blk('entry', page=21), CITED_BODY[k % 3]) for k in range(10)]
        + [(blk('head', 'H2', page=40, level=2), 'References')]
        + CITE_ROWS(40, 'y')
    )
    shapes = [[72]] + [[72, 90]] * 6 + [[72]] + [body_shape] * 10 + [[72]] + [[72, 90]] * 6
    C = _bm_chars(rows, shapes)
    r = BM.plan([b for b, _ in rows], 300, lambda i: rows[i][1], (), lambda i: C[i])
    assert [(s['pages'], len(s['wrap'])) for s in r['sections']] == [([20, 20], 6), ([40, 40], 6)], r
    assert not r['refused'] and not any(7 <= w <= 17 for s in r['sections'] for w in s['wrap'])


@pytest.mark.parametrize(
    't, cites',
    [
        ('Smith, J. 1990. A Title. Honolulu: Coast Press.', True),
        ('Smith, John. 1990. A Title.', True),
        ('Smith and Jones, 1990. A Title.', True),
        ('Hawaii State Archives, Honolulu. Foreign Office files.', True),
        ('Honolulu: University of Hawaiʻi Press.', True),
        ('22:249-270.', True),
        ('1919', True),
        ('------. 1992. Another Title.', True),
        ('12. Smith, J. A Title.', True),
        ('However, the archive shows the villages were moved after the war, and the land was sold.', False),
        ('Thus, Hawaii was annexed in 1898, and the vote was taken.', False),
        ('As Linnekin (1990: 45) argues, the chiefs held the land.', False),
        ('The council met again (Kuykendall 1967, 3: 650-652).', False),
    ],
)
def test_what_reads_as_part_of_a_reference_list(t, cites):
    assert BM.cites_like(t) is cites


def test_a_subheading_inside_a_reference_list_is_no_chapter_title():
    rows = (
        [(blk('head', 'H2', page=20, level=2), 'References')]
        + CITE_ROWS(20, 'x')
        + [(blk('entry', page=20), 'Primary Sources')]
        + CITE_ROWS(20, 'z')
    )
    (s,) = plan(rows, npages=300)['sections']
    assert s['members'][-1] == len(rows) - 1


# ------------------------------------------------------------------ review 12 F14: non-ASCII / particle / CJK / corporate authors
F14_PAD = (
    ' Honolulu: University of Hawaiʻi Press. An annotated study of the period, which was long neglected and has '
    'since been read again by many scholars of the region and its history.'
)
F14_LEADS = [
    'ʻĪʻī, John Papa. 1959. Fragments of Hawaiian History.',
    'Ōta, Kenji. 1988. Okinawa.',
    'Éluard, Paul. 1951. Poèmes.',
    'de Certeau, Michel. 1984. The Practice of Everyday Life.',
    'von Bergenstamm, J. 1894. Diptera.',
    'al-Faruqi, Ismail. 1986. Atlas.',
    'Wang Guowei 王國維. 1920. Guantang jilin.',
    '王國維. 1920. 觀堂集林.',
    'United States Department of Agriculture. 1950. Yearbook.',
    'Hawaiian Kingdom. Foreign Office and Executive. 1890. Letters.',
]


@pytest.mark.parametrize('lead', F14_LEADS)
def test_long_entries_with_unicode_particle_cjk_or_corporate_authors_open_an_entry(lead):
    """review 12 F14 (fails on 4a4a522): long annotated entries (> PIECE_MAX) opening with ʻokina, macrons, diacritics,
    lowercase particles, Chinese name order + CJK, direct CJK, or corporate authors + year still count as entries."""
    t = lead + F14_PAD
    assert BM.opens_entry(t) and BM.cites_like(t), t


@pytest.mark.parametrize(
    'prose',
    [
        'In 1898 the islands were annexed and the legislature met to debate the treaty and the new charter of the territory. '
        * 2,
        'The council met again in 1898, after the long debate over the islands and the treaty, and the vote on the land tenure '
        'bill went forward the next day without any further delay or amendment to the charter.',
        'Wang Guowei 王國維 wrote in 1920 about the studio and its archive, which remained unread for decades afterwards, '
        'until scholars in Shanghai and Kyoto brought the manuscripts together again and compared them with the printed editions.',
        '王國維是一位學者。他寫了許多關於歷史和文學的著作，影響深遠。' * 5,
    ],
)
def test_plain_prose_with_a_year_still_does_not_count_as_a_citation(prose):
    """review 12 F14: widening entry openings never lets long plain prose with a year count as a citation."""
    assert not BM.opens_entry(prose) and not BM.cites_like(prose), prose


@pytest.mark.parametrize(
    'sub, nxt, ends',
    [
        ('Hawaiian-Language Sources', F14_LEADS[0] + F14_PAD, False),
        ('Japanese Sources', F14_LEADS[1] + F14_PAD, False),
        (
            'Chinese Sources',
            'Wang Guowei 王國維. 1920. Guantang jilin 觀堂集林 [Collected essays], 4 vols. Shanghai: Guji, 1983.',
            False,
        ),
        ('Primary Sources', 'Newspapers', False),  # subheading before another short subheading, not prose
        ('3 Land and Law in the Kingdom', 'In 1898 the islands were annexed.', True),
        ('3 Land and Law in the Kingdom', CITED_BODY[0], True),
        (
            '45 ZZZZ )-',
            'The work is a reprint of the 1936 edition, and it is revised.',
            False,
        ),  # OCR noise with unbalanced paren/hyphen
    ],
)
def test_subheading_ends_list_only_when_prose_follows(sub, nxt, ends):
    """review 12 F14 (fails on 4a4a522): a list subheading followed by a non-ASCII/particle/CJK long entry or another
    subheading stays in the list; one followed by prose ends it; OCR noise with unbalanced punctuation never ends it."""
    assert BM.chapter_title(sub, nxt) is ends


def test_glued_auto_tagger_bibliography_paragraphs_count_as_citations():
    """Auto-tagger paragraphs > PIECE_MAX that begin on a turnover line and hold subsequent entries (publisher/journal
    structure, no prose verb or in-text citation) keep the bibliography going."""
    glued_cite = (
        'and the northern coast. Boston: Coast Press, 1919. Baker, Jane. The Long Harbor. New York: Harbor '
        'Press, 1924. Chang, Lin. Maritime Trade in the Pacific, 1850-1900. Honolulu: University of Hawaii Press, 1962.'
    )
    glued_vol = (
        'radiation over the northern sea. Meteor. Geophys., 18(2): 171-184. Baker, W. H., 1950: Wind-driven '
        'ocean circulation. J. Met., 7:79-93. National Data Center, 1964: Summary of Temperature-Salinity Characteristics.'
    )
    assert len(glued_cite) > BM.PIECE_MAX and len(glued_vol) > BM.PIECE_MAX
    assert BM.cites_like(glued_cite) and BM.cites_like(glued_vol)
    # n.d. in bib_signal/cites_like and corporate author with a 1-letter lowercase connector before . (YEAR)
    assert BM.bib_signal('Local Temple Chronicle. (n.d.). Quang Ngai Province.')
    assert BM.cites_like('Local Temple Chronicle. (n.d.). Quang Ngai Province.')
    corp = 'Ministerio de Ciencia y Cultura Nacional. (2013). Informe Anual sobre el Archivo. ' + F14_PAD
    assert BM.opens_entry(corp) and BM.cites_like(corp)


def test_a_publisher_tagged_index_is_never_rebuilt(tmp_path):
    """Regression on fishers: a book whose index already sits under publisher Index tags must not be rebuilt by
    _bm_rebuild (rebuilding split/merged publisher paragraphs inside existing Index tags caused verify problems)."""
    entries = [f'Alpha term {n}, {10 + n}, {40 + n}' for n in range(10)]
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Index', 'page': 4}]
        + [{'S': 'P', 'lines': [entries[k], entries[k + 1]], 'page': 4} for k in range(0, 10, 2)]
    )
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        doc = next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document')
        ps = [k for k in list(doc.K) if str(k.get('/S')) == '/P' and int(pdf.pages.index(k.Pg)) == 3]
        ix = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name.Index, P=doc, Pg=pdf.pages[3].obj, K=pikepdf.Array(ps[-3:])
            )
        )
        for p_ in ps[-3:]:
            p_.P = ix
        doc.K = pikepdf.Array([k for k in doc.K if k not in ps[-3:]] + [ix])
        pdf.save(src)
    out, log, ver = go(tmp_path, src)
    assert not (log['backmatter'].get('rebuilt') or []), log['backmatter']
    assert ver['backmatter']['problems'] == 0, ver['backmatter']


def test_bibliography_keeps_long_okina_entries_with_and_without_subheading():
    """review 12 F14 (syn_head12.py F14 and F14b; fails on 4a4a522, which cut both to 6 entries)."""
    haw = [
        (blk('entry', page=30), f'ʻĪʻī{k}, John Papa. 19{50 + k}. Fragments of Hawaiian History.' + F14_PAD)
        for k in range(4)
    ]
    r1 = plan(
        [(blk('head', 'H1', page=29, level=1), 'Bibliography')]
        + CITE_ROWS(29, 'x')
        + [(blk('entry', page=30), 'Hawaiian-Language Sources')]
        + haw
        + CITE_ROWS(31, 'z'),
        npages=300,
    )
    assert [(s['pages'], s['entries']) for s in r1['sections']] == [([29, 31], 17)], r1
    r2 = plan(
        [(blk('head', 'H1', page=29, level=1), 'Bibliography')] + CITE_ROWS(29, 'x') + haw[:3] + CITE_ROWS(31, 'z'),
        npages=300,
    )
    assert [(s['pages'], s['entries']) for s in r2['sections']] == [([29, 31], 15)], r2


# ------------------------------------------------------------------ review 10 F2: the rebuild checks a moved form run's entry first
@pytest.mark.parametrize('case', ['no_struct_parents', 'shared'])
def test_a_rebuild_whose_form_runs_cannot_follow_is_refused_before_any_write(tmp_path, case):
    """Every move checks stm_refusal() first; so does the rebuild: an OCR layer's form with no /StructParents, or drawn from
    two places, can't name the new paragraphs, so the section is refused whole and nothing is moved."""
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [{'S': 'P', 'lines': ls, 'page': 4} for ls in MISALIGNED]
    )
    src = book(str(tmp_path / 'a.pdf'), 4, bl, form=True)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        fm = pdf.pages[3].obj.Resources.XObject.Fm0
        if case == 'no_struct_parents':
            del fm['/StructParents']
        else:  # page 3 draws page 4's form too (off the page, so nothing shows twice)
            p3 = pdf.pages[2].obj
            p3.Resources.XObject.Fm4 = fm
            p3.Contents = pdf.make_stream(p3.Contents.read_bytes() + b'\nq 1 0 0 1 2000 2000 cm /Fm4 Do Q')
        pdf.save(src)
    out, log, ver = go(tmp_path, src)
    assert shape(out) == shape(src) and 'form_runs_refused' not in log
    bm = log['backmatter']
    assert bm['bib_entries'] == 0 and not bm.get('rebuilt'), bm
    (r,) = [r for r in bm['refused'] if r['kind'] == 'bib']
    assert r['rebuild']['why'] == 'stm_refusal', r
    assert ver['backmatter']['problems'] == 0


# ------------------------------------------------------------------ review 10 F5: verify does not take apply's record on trust
@pytest.mark.parametrize('form', [False, True])
@pytest.mark.parametrize('tamper', ['inflated', 'other_loose', 'cap', 'zero'])
def test_verify_does_not_take_the_rebuild_record_on_trust(tmp_path, tamper, form):
    """inflated: an entry left loose, and the log made to allow one (not_tagged 1) naming no such entry; other_loose: the log
    names another entry than the loose one; cap: two of four entries loose, both named in the log (over 10%); zero: every
    BibEntry's runs keyed so that none can be read (a reading blind spot)."""
    import shutil

    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [{'S': 'P', 'lines': ls, 'page': 4} for ls in MISALIGNED]
    )
    src = book(str(tmp_path / 'a.pdf'), 4, bl, form=form)
    out, log, ver = go(tmp_path, src)
    assert ver['backmatter']['problems'] == 0 and [r['printed_entries'] for r in ver['backmatter']['rebuilt']] == [4]
    bad = str(tmp_path / 'bad.pdf')
    lg = json.load(open(out + '.log.json'))
    rec = lg['backmatter']['rebuilt'][0]
    with pikepdf.open(out) as pdf:
        doc = next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document')
        ps = [
            k
            for k in doc.K
            if str(k.get('/S')) == '/P'
            and len(k.K)
            and isinstance(k.K[0], pikepdf.Dictionary)
            and str(k.K[0].get('/S')) == '/BibEntry'
        ]
        if tamper in ('inflated', 'other_loose', 'cap'):
            for p_ in ps[1 : 3 if tamper == 'cap' else 2]:
                p_.K = pikepdf.Array(list(p_.K[0].K))  # the BibEntry taken out
            rec['not_tagged'] = 2 if tamper == 'cap' else 1
            rec['not_tagged_entries'] = {
                'inflated': [{'page': 4, 'starts': 'Zed, Q. 1900. Nothing printed.'}],
                'other_loose': [{'page': 4, 'starts': 'Chang, M. 1987. Field Notes.'}],
                'cap': [
                    {'page': 4, 'starts': 'Baker, L. 2004. "Old Roads."'},
                    {'page': 4, 'starts': 'Chang, M. 1987. Field Notes.'},
                ],
            }[tamper]
        else:
            for p_ in ps:
                for k in p_.K[0].K:
                    if isinstance(k, pikepdf.Dictionary):
                        k.MCID = int(k.MCID) + 500
                    else:
                        p_.K[0].K = pikepdf.Array([int(x) + 500 if isinstance(x, int) else x for x in p_.K[0].K])
                        break
        pdf.save(bad)
    json.dump(lg, open(bad + '.log.json', 'w'))
    run('verify.py', src, bad)
    v = json.load(open(bad + '.verify.json'))['backmatter']
    whys = ' | '.join(p['why'] for r in v['rebuilt'] for p in r['problems'])
    want = {
        'inflated': 'did not record',
        'other_loose': 'did not record',
        'cap': 'more than 10%',
        'zero': 'no printed entries read',
    }[tamper]
    assert want in whys, whys
    if tamper == 'cap':
        assert 'did not record' not in whys  # both loose entries are the ones the log names
    if tamper == 'zero':
        assert 'entry tags whose text was not read' in whys


@pytest.mark.parametrize('short_key', ['', 'Bak'])
def test_verify_refuses_empty_or_short_loose_entry_keys(tmp_path, short_key):
    """review 12 F16: a recorded loose-entry key shorter than 4 non-space characters (including '') must not match a
    loose entry on the same page by prefix."""
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [{'S': 'P', 'lines': ls, 'page': 4} for ls in MISALIGNED]
    )
    src = book(str(tmp_path / 'a.pdf'), 4, bl)
    out, _log, ver = go(tmp_path, src)
    assert ver['backmatter']['problems'] == 0
    bad = str(tmp_path / 'bad.pdf')
    lg = json.load(open(out + '.log.json'))
    rec = lg['backmatter']['rebuilt'][0]
    with pikepdf.open(out) as pdf:
        doc = next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document')
        ps = [
            k
            for k in doc.K
            if str(k.get('/S')) == '/P'
            and len(k.K)
            and isinstance(k.K[0], pikepdf.Dictionary)
            and str(k.K[0].get('/S')) == '/BibEntry'
        ]
        ps[1].K = pikepdf.Array(list(ps[1].K[0].K))  # remove BibEntry on Baker, L.
        pdf.save(bad)
    rec['not_tagged'] = 1
    rec['not_tagged_entries'] = [{'page': 4, 'starts': short_key}]
    json.dump(lg, open(bad + '.log.json', 'w'))
    run('verify.py', src, bad)
    v = json.load(open(bad + '.verify.json'))['backmatter']
    whys = ' | '.join(p['why'] for r in v['rebuilt'] for p in r['problems'])
    assert 'did not record' in whys, whys


# ------------------------------------------------------------------ review 14 §2: four back-matter shape fixes
def test_spaced_repeat_author_dashes_open_entries_and_keep_bibliography():
    """review 14 §2.1: spaced repeat-author dashes ('— — —.', '- - -.', '_ _ _.') match DASH and opens_entry."""
    for t in (
        '— — —. Site Fights: Coastal Plans. Ithaca: Coast Press, 2008.',
        '- - -. 1990. More Field Notes. Tokyo: North Books.',
        '_ _ _. 1995. Later Notes. Honolulu: Coast Press.',
    ):
        assert BM.DASH.match(t) and BM.opens_entry(t) and BM.cites_like(t), t
    rows = (
        [(blk('head', 'H1', page=288, level=1), 'Bibliography')]
        + CITE_ROWS(288, 'a')
        + [(blk('entry', page=289), f'— — —. Work {k}. Ithaca: Coast Press, 200{k}.' + F14_PAD) for k in range(4)]
        + CITE_ROWS(290, 'b')
    )
    (s,) = plan(rows, npages=330)['sections']
    assert s['pages'] == [288, 290] and s['entries'] == 16, s


def test_year_led_work_without_punctuation_after_year_keeps_bibliography():
    """review 14 §2.2: year-led entries under standalone author lines ('1998 "…"', '1995 Title', '1988 徽州…') match
    opens_entry, while prose starting with a year + lowercase or a prose verb does not."""
    for t in (
        '1998 "Coastal Plans." Journal of Roads 12: 4-19.',
        '1995 Xixang minju 西藏民居. Beijing: North Press.',
        '1988 徽州石磚雕藝術. Hefei: South Press.',
        '1990a “Folktales on the Stove.” Hanxue yanjiu 8: 149-182.',
    ):
        assert BM.opens_entry(t), t
    for t in (
        '1990 was a turning point for the coastal towns and their fisheries.',
        '1990 In this chapter it was shown that coastal towns shifted inland.',
    ):
        assert not BM.opens_entry(t), t
    rows = (
        [(blk('head', 'H1', page=347, level=1), 'References')]
        + CITE_ROWS(347, 'a')
        + [
            (blk('entry', page=348), 'Chen Lusheng 陈鲁生'),
            (blk('entry', page=348), '1995 Xixang minju 西藏民居. Beijing: North Press.' + F14_PAD),
            (blk('entry', page=348), 'Chen Lesheng 陈楽生'),
            (blk('entry', page=348), '1988 徽州石磚雕藝術. Hefei: South Press.' + F14_PAD),
        ]
        + CITE_ROWS(349, 'b')
    )
    (s,) = plan(rows, npages=380)['sections']
    assert s['pages'] == [347, 349] and s['entries'] == 16, s


def test_parenthesized_lifespan_is_not_prose_cite():
    """review 14 §2.3: lifespans like '(1763-?)' or '(1763–1820)' and journal issue dates like '(September 1992)' do not
    trigger PROSE_CITE, 'Ed. by' matches CITE, and multi-part journal lines ('Part VI, 1982:11-71') are not chapter_title."""
    for t in (
        'Jingdian jilin 經典集林. By Hong Yixuan (1763-?). Taipei: North Press, 1968.',
        'Mozi jiangu 墨子閒詁. By Sun Yirang (1848–1908). Tokyo, 1913.',
        '“Coastal Report.” Island News 16 (September 1975): 6–7.',
    ):
        assert not BM.PROSE_CITE.search(t) and BM.cites_like(t), t
    assert BM.CITE.search('Classic Work. By Chang Qu. Ed. by Liu Lin.')
    assert not BM.chapter_title('Part VI, 1982:11-71; Part VII, 1986:75—129; Part VII, 1988:')
    assert not BM.chapter_title(
        'Chen Zhendong 陈震东',
        '“Xinjiang qu Hasakezu zhanfang” [Yurts in Xinjiang]. In Wang Zhili, chief ed. '
        'Zhongguo chuantong minju, pp. 10–20. Beijing: North Press, 1992.' + ' x' * 60,
    )
    for t in (
        'Linnekin (1990: 45) argues that land tenure shifted.',
        'As Smith (1990) showed, the archive was incomplete.',
        'According to (Kuykendall 1967, 3: 650), the treaty held.',
    ):
        assert BM.PROSE_CITE.search(t), t
    rows = (
        [(blk('head', 'H1', page=228, level=1), 'Bibliography')]
        + CITE_ROWS(228, 'a')
        + [
            (blk('entry', page=228), 'Huayangguo zhi. By Chang Qu. Ed. by Liu'),
            (blk('entry', page=228), 'Jingdian jilin 經典集林. By Hong Yixuan (1763-?). Taipei: North Press, 1968.'),
        ]
        + CITE_ROWS(229, 'b')
    )
    (s,) = plan(rows, npages=260)['sections']
    assert s['pages'] == [228, 229] and s['entries'] == 14, s


def test_chapter_grouped_endnotes_are_refused_while_numbered_bibs_stay():
    """review 14 §2.4: a numbered References section containing Chapter subheadings with numbering restarting at 1 is
    refused as chapter_endnotes (never rebuilt), while continuous numbered bibliographies and chapter-end References stay."""
    # 1. Chapter-grouped endnotes with bare leading numbers (text in P)
    endnotes = [
        (blk('head', 'H1', page=374, level=1), 'References'),
        (blk('head', 'H2', page=374, level=2), 'Preface'),
        (blk('entry', page=374), '1 Vickie S. Hotema. "Coastal Policy." Island News, October 12, 1993.'),
        (blk('entry', page=374), '2 Robert E. Potter. Higher Education Study. Honolulu: Coast Press, 1982.'),
        (blk('head', 'H2', page=374, level=2), 'Chapter 1'),
        (blk('entry', page=374), '1 Management Audit of Coastal Lands. State Report, March 1981, pp. 7-21.'),
        (blk('entry', page=374), '2 E. Alison Kay. Academic Development Plan. Honolulu: Coast Press, 1978.'),
        (blk('head', 'H2', page=375, level=2), 'Chapter 2'),
        (blk('entry', page=375), '1 Mark Twain. Travel Notes. New York: North Press, 1930, p. 530.'),
        (blk('entry', page=375), '2 For a chronology up to June 10, 1985, see Island News, June 10, 1985.'),
    ]
    r = plan(endnotes, npages=420)
    assert not r['sections'] and not r['rebuild']
    assert [(x['heading'], x['why']) for x in r['refused']] == [('References', 'chapter_endnotes')], r

    # 2. Same shape when numbers sit in list labels (chars has '1 ...', LBody text does not)
    no_num_rows = [(b, re.sub(r'^\d+\s+', '', t) if b['kind'] == 'entry' else t) for b, t in endnotes]
    blocks = [b for b, _ in no_num_rows]
    texts = [t for _, t in no_num_rows]
    orig_texts = [t for _, t in endnotes]

    def mk_chars(i):
        t = orig_texts[i]
        return [
            {
                'pg': blocks[i]['page'],
                'x0': 50.0 + k * 5.0,
                'x1': 54.0 + k * 5.0,
                'top': 100.0 + i * 12.0,
                'bottom': 110.0 + i * 12.0,
                'text': ch,
            }
            for k, ch in enumerate(t)
        ]

    r2 = BM.plan(blocks, 420, lambda i: texts[i], (), chars=mk_chars)
    assert not r2['sections'] and not r2['rebuild']
    assert [(x['heading'], x['why']) for x in r2['refused']] == [('References', 'chapter_endnotes')], r2

    # 3. Continuous numbered Literature Cited (no Chapter subheadings, like U93): kept
    numbered_bib = [(blk('head', 'H1', page=164, level=1), 'LITERATURE CITED')] + [
        (blk('entry', page=164 + k // 4), f'{k}. Author{k}, A. 195{k}. Coastal Work {k}. Honolulu: Coast Press.')
        for k in range(1, 9)
    ]
    r3 = plan(numbered_bib, npages=200)
    assert [(s['heading'], s['entries']) for s in r3['sections']] == [('LITERATURE CITED', 8)] and not r3['refused']

    # 4. Separate chapter-end References (one heading per chapter, like U8/U29): both kept
    chap_bibs = (
        [(blk('head', 'H1', page=30, level=1), 'Chapter 1'), (blk('head', 'H2', page=40, level=2), 'References')]
        + [(blk('entry', page=40), f'{k}. Author{k}, A. 198{k}. Work {k}. Honolulu: Coast Press.') for k in range(1, 5)]
        + [(blk('head', 'H1', page=41, level=1), 'Chapter 2'), (blk('head', 'H2', page=55, level=2), 'References')]
        + [(blk('entry', page=55), f'{k}. Writer{k}, B. 199{k}. Study {k}. Tokyo: North Press.') for k in range(1, 5)]
    )
    r4 = plan(chap_bibs, npages=120)
    assert [(s['pages'], s['entries']) for s in r4['sections']] == [([40, 40], 4), ([55, 55], 4)] and not r4['refused']

    # 5. Chapter-subheaded unnumbered author-date bibliography (not numbered endnotes): kept
    unnum_chap = (
        [(blk('head', 'H1', page=200, level=1), 'Bibliography'), (blk('head', 'H2', page=200, level=2), 'Chapter 1')]
        + CITE_ROWS(200, 'a')[:4]
        + [(blk('head', 'H2', page=201, level=2), 'Chapter 2')]
        + CITE_ROWS(201, 'b')[:4]
    )
    r5 = plan(unnum_chap, npages=250)
    assert [(s['heading'], s['entries']) for s in r5['sections']] == [('Bibliography', 8)] and not r5['refused']


def _kept_answers(tmp_path, name, src, check=True):
    """apply.py on src: (its log, the check mode's count line of kept back-matter parent answers as a dict)."""
    import subprocess

    wo = tmp_path / 'wo.json'
    wo.write_text('{}')
    out = str(tmp_path / f'{name}.out.pdf')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), src, str(wo), out],
        capture_output=True,
        text=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off', APPLY_TREE_CHECK='1' if check else ''),
    )
    assert r.returncode == 0, r.stderr[-3000:]
    pre = 'tree check: back-matter kept answers compared: '
    line = next((l[len(pre) :] for l in r.stderr.splitlines() if l.startswith(pre)), '')
    got = dict((k, int(v)) for k, v in (p.rsplit(' ', 1) for p in line.split(', '))) if line else {}
    return json.loads(pathlib.Path(out + '.log.json').read_text()), got


def test_the_kept_per_parent_index_answer_is_compared_again_in_check_mode(tmp_path):
    """#220 (review 02 M1): an auto-tagged index's paragraphs ask once per parent whether a kid holds an Index tag; check
    mode compares every kept answer with a new read (the count line says how many). A kept yes is never read again (the
    first yes ends the candidate's check), so the kept answers compared are noes; a yes is read and refuses the rebuild.
    A direct-object parent is read every time; check mode stops on any direct-object element before this step, so that
    case runs with check mode off."""
    entries = [f'Alpha term {n}, {10 + n}, {40 + n}' for n in range(24)]
    paras = [{'S': 'P', 'lines': [entries[k], entries[k + 1]], 'page': 4} for k in range(0, 24, 2)]
    head = BODY + [{'S': 'H1', 'text': 'Index', 'page': 4}]
    log, got = _kept_answers(
        tmp_path, 'flat', book(str(tmp_path / 'flat.pdf'), 4, head + paras)
    )  # all under the Document
    assert len(log['backmatter']['rebuilt']) == 1 and got == {'read_no': 1, 'kept_no': 11}, got
    g = {'A': {'S': 'Sect'}, 'B': {'S': 'Sect'}, 'X': {'S': 'Index', 'in': 'B'}}
    bl = (
        head
        + [dict(p, **{'in': 'A'}) for p in paras[:8]]
        + [dict(p, **{'in': 'B'}) for p in paras[8:]]
        + [{'S': 'P', 'text': 'Zeta, 99', 'page': 4, 'in': 'X'}]
    )
    log, got = _kept_answers(
        tmp_path, 'mixed', book(str(tmp_path / 'mixed.pdf'), 4, bl, groups=g)
    )  # noes kept, then a yes
    assert not log['backmatter'].get('rebuilt') and got == {'read_no': 1, 'kept_no': 7, 'read_yes': 1}, got
    for with_index, n in ((False, 1), (True, 0)):  # a direct-object parent, either answer
        bl = (
            head
            + [dict(p, **{'in': 'A'}) for p in paras]
            + ([{'S': 'Index', 'text': 'Zeta, 99', 'page': 4, 'in': 'A'}] if with_index else [])
        )
        src = book(str(tmp_path / f'direct{n}.pdf'), 4, bl, groups={'A': {'S': 'Sect'}})
        with pikepdf.open(src, allow_overwriting_input=True) as pdf:
            doc = pdf.Root.StructTreeRoot.K[0]
            ks = list(doc.K)
            i = next(i for i, k in enumerate(ks) if str(k.get('/S')) == '/Sect')
            ks[i] = pikepdf.Dictionary({k: ks[i][k] for k in ks[i].keys()})
            doc.K = pikepdf.Array(ks)
            for k in ks[i].K:
                if isinstance(k, pikepdf.Dictionary):
                    k.P = doc
            pdf.save(src)
        log, got = _kept_answers(tmp_path, f'direct{n}', src, check=False)
        assert len(log['backmatter'].get('rebuilt') or []) == n and got == {}, (with_index, log['backmatter'])


def test_language_span_inside_dissolved_list_wrapped_as_bibentry_has_zero_mismatches(tmp_path):
    """#223 survey 23 item 1: a multi-run language phrase Span inside an LBody dissolved into P and wrapped in BibEntry
    by fix_backmatter() refreshes r['parent_type'] so verify.py reports 0 mismatches (and records mismatch_pages=[])."""
    from lib import plpages

    bl = list(_ad_list())
    # Give LI2's LBody two lines in the same entry so a multi-run language phrase Span starts with parent_type='LBody'
    bl[bl.index({'S': 'LBody', 'in': 'LI2', 'lines': [(36, 'Second edition, revised.')], 'page': 4})] = {
        'S': 'LBody',
        'in': 'LI2',
        'lines': [(36, 'Second edition,'), (36, 'revised.')],
        'page': 4,
    }
    src = book(str(tmp_path / 'bm_lang.pdf'), 4, bl)
    with pikepdf.open(src) as pdf:
        lbs = [e for e in pdf.objects if isinstance(e, pikepdf.Dictionary) and e.get('/S') == pikepdf.Name.LBody]
        lb2 = lbs[-1]
        m0, m1 = int(lb2.K[0]), int(lb2.K[1])
    chars = plpages.Pages(src).pages[3].chars
    n0 = sum(1 for c in chars if c.get('mcid') == m0)
    n1 = sum(1 for c in chars if c.get('mcid') == m1)
    wo = {
        'language_parts': {
            'version': 3,
            'forms': [
                {'key': 'passage|Second edition revised', 'form': 'Second edition, revised.', 'lang': 'fr', 'tag': True}
            ],
            'parts': [[4, [[m0, 0, n0 - 1], [m1, 0, n1 - 1]], 0]],
        }
    }
    out, log, ver = go(tmp_path, src, wo)
    bm = log['backmatter']
    assert bm['bib_entries'] == 5 and bm['rebuilt'][0]['lists_dissolved'] == 1
    assert log['language_parts']['phrases'] == 1
    assert log['language_parts']['spans'][0]['parent_type'] == 'BibEntry'
    assert ver['language']['all_match'] is True
    assert ver['language']['mismatches'] == 0
    assert ver['language']['mismatch_pages'] == []


# ------------------------------------------------------------------ #227: where a long bibliography ends, and what in it is no entry
NAMES_ = 'Adams Baker Carter Dunn Ellis Foster Grant Hayes Irwin Jones Keller Lewis Moore Nash Owens Parker Quinn Reed Stone Turner'.split()


def _bib(n, start=0):
    return [
        f'{NAMES_[(i + start) % 20]}, John. {1950 + i}. A History of the Harbor Towns. Honolulu: Island Press.'
        for i in range(n)
    ]


PARA = (
    'The harbor was built by the county in stages, and the people who lived beside it had moved inland before the road was finished; they were '
    'seldom asked about it, and few of them have left any record of what was said at the time to them.'
)
PARA_CITED = (
    'The harbor was built in stages, as others have shown (Adams 1950: 12), and the people who lived beside it had moved inland (see Baker 1951) '
    'before the road was finished by the county and its contractors in the years after the war.'
)
QUESTION = 'Interview question: how long did you live here?'
SURVEY = [f'{i}. Island Press survey, Honolulu, {1950 + i}, pp. {i}-{i + 3}' for i in range(1, 13)]


def _long(after, before=20):
    """plan() on an untagged-title book: a bibliography of `before` entries, then `after`, every paragraph a plain one."""
    texts = ['Bibliography'] + _bib(before) + after
    r = plan(
        [(blk('entry' if i else 'head', page=90 + i // 12, level=None if i else 1), t) for i, t in enumerate(texts)],
        npages=120,
    )
    (s,) = r['sections']
    return s


@pytest.mark.parametrize(
    'after',
    [
        ['The Harbor and Its People'] + [PARA] * 14,
        ['Chapter 3. The Harbor'] + [PARA] * 14,
        [PARA] * 14,
        ['The Harbor and Its People'] + [PARA_CITED] * 14,
        ['Appendix A'] + [QUESTION] * 14,
        ['Appendix A'] + SURVEY,
        ['The Harbor and Its People'] + [PARA] * 4,
        ['Chapter 3. The Harbor'] + [PARA] * 5 + _bib(12, 3),
        ['The Harbor and Its People'] + [PARA] * 5 + _bib(12, 3),
        ['Part II'] + _bib(12, 3),
        ['Glossary'] + _bib(12, 3),
        ['CHAPTER III.'] + [PARA] * 2 + _bib(12, 3),
        ['Appendix A.'] + [PARA] * 2 + _bib(12, 3),
        ['Part II.'] + _bib(12, 3),
        ['GLOSSARY.'] + _bib(12, 3),
    ],
    ids=[
        'title, prose',
        'chapter, prose',
        'prose alone',
        'title, prose that cites',
        'appendix, short lines',
        'appendix that cites',
        'title, little prose',
        'the next chapter has references too',
        'an unnumbered next chapter has references too',
        'part',
        'glossary',
        'chapter with a period',
        'appendix with a period',
        'part with a period',
        'glossary with a period',
    ],
)
def test_a_bibliography_ends_where_the_next_part_of_the_book_begins(after):
    s = _long(after)
    assert s['wrap'] == list(range(1, 21)) and max(s['members']) == 20


@pytest.mark.parametrize(
    'after, apart',
    [
        (
            ['City Documents'] + [PARA] * 2 + _bib(20, 5),
            {22: 'prose', 23: 'prose'},
        ),  # a part of the list opens with a note
        (['184', 'of the many', 'and the rest'] + _bib(20, 5), {}),  # an entry cut in short pieces
        (['Adams, John K.', 'Baker, Ruth', 'Carter, Lee'] + _bib(20, 5), {}),
    ],  # authors set apart from their works
    ids=['subheading and its note', 'pieces', 'authors alone'],
)
def test_a_bibliography_goes_on_past_a_note_or_pieces_when_citations_follow(after, apart):
    s = _long(after)
    n = 20 + len(after)
    assert max(s['members']) == n and s.get('apart', {}) == apart and not set(apart) & set(s['wrap'])
    assert s['wrap'][:20] == list(range(1, 21)) and s['wrap'][-20:] == list(range(n - 19, n + 1))


@pytest.mark.parametrize(
    't, closes',
    [
        ('Chapter 3', True),
        ('CHAPTER THREE: The Harbor', True),
        ('Part II', True),
        ('Appendix', True),
        ('Appendix B. Letters', True),
        ('Appendix 2 – Survey Questions', True),
        ('Glossary', True),
        ('Glossary of Terms', True),
        ('Appendix to the Journals of the House, 1885, vol. 2.', False),
        ('Part of the Harbor', False),
        ('Chapter in the History of the Harbor', False),
        ('Part 1 of the survey. Honolulu: Island Press, 1950.', False),
        ('Glossary terms are listed below', False),
        ('City Documents', False),
        ('Adams, John K.', False),
        ('CHAPTER III.', True),
        ('Chapter Three.', True),
        ('Part II.', True),
        ('Appendix A.', True),
        ('Appendix 2.', True),
        ('APPENDIX.', True),
        ('Glossary.', True),
        ('Part II. Printed Works.', False),
        ('Glossary of Harbor Terms.', False),
        ('Appendix A. Letters of the County.', False),
        ('Part of the Harbor.', False),
    ],
)
def test_titles_that_always_end_a_bibliography(t, closes):
    assert BM.closes_list(t) is closes


def test_the_last_words_of_an_entry_are_no_title():
    """An entry cut in two paragraphs whose second is "Part 2.": the list goes on."""
    s = _long(['Adams, John. 1950. A History of the Harbor Towns. Journal of Rivers 12,', 'Part 2.'] + _bib(12, 3))
    assert max(s['members']) == 34
    assert (
        BM.closes_list('Part 2.', 'Journal of Rivers 12,') is False
        and BM.closes_list('Part 2.', 'Island Press.') is True
    )


def test_prose_and_name_lists_are_told_from_citations():
    assert BM.prose_paragraph(PARA) and BM.prose_paragraph(PARA_CITED)
    for t in (
        *_bib(3),
        'The files were read in stages.',
        'of ' + PARA,
        PARA + ' Honolulu: Island Press, 1950.',
        'Adams, John. The Harbor. The author was born in the town, and the book is the fullest account of its people in print, though it has been out of print since. Honolulu, 1950.',
    ):
        assert not BM.prose_paragraph(t), t
    assert BM.names_only('Adams, John K. Baker, Ruth Carter, Lee, Jr.') >= 3 and BM.names_only('Dela Cruz, Ana') == 1
    for t in ('Adams, John. 1950.', 'Adams, John K. The Harbor', 'City Documents', 'Adams, John, was born here'):
        assert BM.names_only(t) == 0, t


def test_a_list_of_people_at_the_end_of_a_bibliography_is_no_entry():
    """Under "Interviews" the last page lists the people spoken to: left as paragraphs. The same names over dated works are authors."""
    people = ['Adams, John K. Baker, Ruth Carter, Lee', 'Dunn, Mary Ellis, Ann']
    s = _long(['Interviews'] + people)
    assert s['apart'] == {22: 'names', 23: 'names'} and s['wrap'] == list(range(1, 21))
    s = _long(['Interviews'] + people + _bib(3, 5))
    assert 'apart' not in s


def test_two_line_authors_of_an_author_date_list_are_one_entry_each():
    """An author's line, itself on the margin, that runs on to a second one before its works; a publisher or a year ends it."""
    rows = [
        ('Adams, John, Ruth Baker, K.', 72),
        ('Carter, and T. Dunn', 72),
        ('1950 Harbor Towns. Honolulu: Island', 81),
        ('Press.', 108),
        ('Ellis, Ann', 72),
        ('1951 Old Roads. Hilo: Bay Press.', 81),
        ('1960 New Roads. Hilo: Bay Press.', 81),
        ('Foster, Lee, Mary Grant,', 72),
        ('and P. Hayes', 72),
        ('1952 Island Rivers. Journal of', 81),
        ('Rivers 12: 4-19.', 108),
        ('Irwin, May', 72),
        ('1953 Sea Walls. London: Grey.', 81),
        ('Jones, Paul', 72),
        ('1954 Two Boats. Hilo: Bay Press.', 81),
    ]
    r = BM.read_entries('bib', _words([(t, x, 100 + 12 * k, 50) for k, (t, x) in enumerate(rows)]), _txt)
    assert r['layout'] == 'author-date' and r['fit'] == 1.0 and [e['lines'] for e in r['entries']] == [4, 3, 4, 2, 2]
    for t in ('Harbor Towns, 1950', 'Honolulu: Island Press', 'Journal of Rivers', '12: 4-19', 'See Adams'):
        assert not BM._author_runs_on(t), t


MARKED = [
    ('*Abe, K. 1998. Tales of the Coast. Honolulu:', 72),
    ('Coast Press.', 90),
    ('Baker, L. 2004. Old Roads. Journal of', 72),
    ('Roads 12: 4-19.', 90),
    ('*Chang, M. 1987. Field Notes. Tokyo: North', 72),
    ('Books.', 90),
]
NOTE = [
    ('* An asterisk marks a work that was not', 90),
    ('seen by the author, and that is listed from', 72),
    ('the card catalog of the harbor library.', 72),
]


def _spaced(cs):
    return ''.join(' ' * (k > 0 and c['x0'] - cs[k - 1]['x1'] > 1) + c['text'] for k, c in enumerate(cs))


def _over(rows, note, pg=50):
    """The lines of a column, 12 points apart, and a note 24 points under them."""
    return [(t, x, 100 + 12 * k, pg) for k, (t, x) in enumerate(rows)] + [
        (t, x, 112 + 12 * (len(rows) + k), pg) for k, (t, x) in enumerate(note)
    ]


@pytest.mark.parametrize(
    'rows, note, entries',
    [
        (MARKED, NOTE, [('entry', 2)] * 3 + [('head', 3)]),
        (MARKED, NOTE[:2], [('entry', 2)] * 3 + [('head', 2)]),
        (MARKED[:4], MARKED[4:], [('entry', 2)] * 3),  # an entry led by the mark
        (
            MARKED[:5],
            [('* Books.', 90), ('The Harbor Record. Hilo: Bay Press.', 72)],
            [('entry', 2)] * 3 + [('entry', 1)],
        ),  # a turnover led by it,
        (
            MARKED[:5] + [('* Books, for the', 90), ('The Harbor Record. Hilo: Bay Press.', 72)],
            [],
            [('entry', 2)] * 3 + [('entry', 1)],
        ),  # close under its line
        (
            MARKED[:5],
            [('* North Books, for the', 90), ('Dunn, Ruth. 1953. Rivers. Hilo: Bay Press.', 72)],
            [('entry', 2)] * 3 + [('entry', 1)],
        ),
        (
            MARKED[:5],
            [('* Books, for the', 90), ('The Harbor Record. Hilo: Bay Press.', 72)],
            [('entry', 2)] * 3 + [('entry', 1)],
        ),  # it cites
        (
            MARKED[:5],
            [('•Books, for the', 90), ('harbor record. Hilo: Bay Press.', 72)],
            [('entry', 2)] * 3 + [('entry', 1)],
        ),
        (MARKED[:5], [(NOTE[0][0][2:], 90)] + NOTE[1:2], [('entry', 2)] * 3 + [('entry', 1)]),
    ],  # no mark: no note
    ids=[
        'three lines',
        'two lines',
        'an entry with the mark',
        'a turnover with the mark',
        'a turnover close by',
        'an entry below',
        'a work listed by title below',
        'a bullet for the mark',
        'no mark',
    ],
)
def test_a_note_under_a_column_of_a_bibliography_is_no_entry(rows, note, entries):
    r = BM.read_entries('bib', _words(_over(rows, note)), _spaced)
    assert [(e['kind'], e['lines']) for e in r['entries']] == entries and r['fit'] == 1.0 and not r['tangled']


def test_an_entry_goes_on_over_the_page_past_a_note():
    units = _words(
        _over(MARKED[:5], NOTE)
        + _over(
            [
                ('Books.', 90),
                ('Dunn, Ruth. 1953. Rivers. Hilo: Bay', 72),
                ('Press.', 90),
                ('Ellis, Ann. 1954. Walls. Hilo: Bay Press.', 72),
            ],
            [],
            51,
        )
    )
    r = BM.read_entries('bib', units, _spaced)
    assert [(e['kind'], e['lines']) for e in r['entries']] == [('entry', 2)] * 3 + [
        ('head', 3),
        ('entry', 2),
        ('entry', 1),
    ]
    assert (
        ''.join(units[u][k]['text'] for u, f, l in r['entries'][2]['parts'] for k in range(f, l + 1))
        .replace(' ', '')
        .endswith('NorthBooks.')
    )


def test_a_note_under_a_bibliography_is_rebuilt_as_one_paragraph_and_verify_reads_it_so(tmp_path):
    """The auto-tagger gave the note's first line and its other two a paragraph each; the list goes on over the page."""
    note = [(18 if x == 90 else 0, t, -20) for t, x in NOTE]
    P = lambda ls, pg=4: {'S': 'P', 'lines': ls, 'page': pg}
    src = book(
        str(tmp_path / 'a.pdf'),
        5,
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [P(ls) for ls in MISALIGNED]
        + [P(note[:1]), P(note[1:])]
        + [
            P([(0, 'Evans, R. 1975. The Sea Wall.')], 5),
            P([(18, 'London: Grey Books.'), (0, 'Fox, A. 1980. Rivers.')], 5),
            P([(18, 'Hilo: Bay Press.')], 5),
        ],
    )
    out, log, ver = go(tmp_path, src)
    bm = log['backmatter']
    (r,) = bm['rebuilt']
    assert bm['bib_entries'] == r['entries'] == 6 and r['subheadings'] == 1 and not bm['refused']
    assert shape(out)[1][4:] == [
        ('H1', []),
        *[('P', [('BibEntry', [])])] * 4,
        ('P', []),
        *[('P', [('BibEntry', [])])] * 2,
    ]
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


HANGING = [
    ('Abe, K. 1998. Tales of the Coast. Honolulu:', 72),
    ('Coast Press.', 90),
    ('Baker, L. 2004. Old Roads. Journal of', 72),
    ('Roads 12: 4-19.', 90),
    ('Chang, M. 1987. Field Notes. Tokyo: North', 72),
    ('Books.', 90),
    ('Dunn, Ruth. 1953. Rivers. Hilo: Bay', 72),
    ('Press.', 90),
]
SET_IN = [
    ('The papers below were kept in the harbor', 90),
    ('office until the fire, and they are listed', 90),
    ('in the order of the old card catalog.', 90),
]


def _apart(rows, note, k, gap, more=(), step=12):
    """The rows with a note put before row k: gap is the space from the line above to the note's first line, step that of all other lines."""
    above, below = [(*row, step) for row in rows[:k]], [(*row, step) for row in rows[k:]]
    between = [(*row, step if i else gap) for i, row in enumerate(note)]
    return _set([*above, *between, *more, *below])


def _set(rows, page=50, y=100):
    """[(text, x, y, page)] of lines given with the step from the line above."""
    out = []
    for text, x, step in rows:
        y += step
        out.append((text, x, y, page))
    return out


def _kinds(rows, kind='bib'):
    read = BM.read_entries(kind, _words(rows), _spaced)
    assert not read['tangled']
    return [(entry['kind'], entry['lines']) for entry in read['entries']]


E2 = ('entry', 2)


@pytest.mark.parametrize(
    'note, gap, want',
    [
        (SET_IN, 24, [E2, E2, ('head', 3), E2, E2]),
        (SET_IN[:2], 18, [E2, E2, ('head', 2), E2, E2]),
        (SET_IN, 12, [E2, ('entry', 5), E2, E2]),
        (SET_IN, 16, [E2, ('entry', 5), E2, E2]),  # no more space, or hardly any
        (
            [('They were kept in the harbor office.', 90)],
            24,
            [E2, ('entry', 3), E2, E2],
        ),  # one line may be the entry's own
        (
            [('Reprinted in Island Rivers and Roads, which', 90), ('was edited by Ann Ellis. Hilo: Bay Press.', 90)],
            24,
            [E2, ('entry', 4), E2, E2],
        ),  # it cites
        (
            [('Translated from the second edition, revised,', 90), ('with maps of the coast by the author.', 90)],
            24,
            [E2, ('entry', 4), E2, E2],
        ),  # no prose verb
        (
            [('and the maps, which were drawn by the author', 90), ('for the county, are in the last volume.', 90)],
            24,
            [E2, ('entry', 4), E2, E2],
        ),
    ],  # it goes on
    ids=[
        'a note',
        'a note of two lines',
        'no space',
        'little space',
        'one line',
        'a citation',
        'a title goes on',
        'a sentence goes on',
    ],
)
def test_a_note_set_in_between_entries_is_told_by_the_space_above_it(note, gap, want):
    assert _kinds(_apart(HANGING, note, 4, gap)) == want


def test_a_note_set_in_needs_a_finished_entry_above_it():
    open_ = [*HANGING[:3], ('Roads 12: 4-19, and', 90), *HANGING[4:]]
    assert _kinds(_apart(open_, SET_IN, 4, 24)) == [E2, ('entry', 5), E2, E2]


def test_the_space_is_compared_with_the_lines_of_an_entry_and_not_with_the_space_between_entries():
    """Entries 20 points apart whose lines stand 12 apart: a note 20 points down is still one, and a turnover 12 down never is."""
    rows = [(text, x, 20 if x == 72 else 12) for text, x in HANGING]
    rows[4:4] = [(text, x, 12 if i else 20) for i, (text, x) in enumerate(SET_IN)]
    assert _kinds(_set(rows)) == [E2, E2, ('head', 3), E2, E2]


def test_a_second_paragraph_of_a_note_is_one_of_its_own():
    more = [('Letters are listed by date.', 90, 24)]
    assert _kinds(_apart(HANGING, SET_IN, 4, 24, more)) == [E2, E2, ('head', 3), ('head', 1), E2, E2]


@pytest.mark.parametrize(
    'line', ['Honolulu: Coast Press, 1998.', 'Island Press, 2004.', 'Journal of Roads 12: 4-19.', 'Reprinted in 1987.']
)
def test_a_citation_after_a_note_is_no_part_of_the_note(line):
    """A passage of three lines, a space, and a publisher's line with its date: the passage is a note, and the line an entry of its own, in its place."""
    rows = _apart(HANGING, SET_IN, 4, 24, [(line, 90, 24)])
    assert _kinds(rows) == [E2, E2, ('head', 3), ('entry', 1), E2, E2]
    entries = BM.read_entries('bib', _words(rows), _spaced)['entries']
    assert [part[0] for entry in entries for part in entry['parts']] == sorted(
        part[0] for entry in entries for part in entry['parts']
    )


def test_each_paragraph_after_a_note_is_judged_by_itself():
    more = [('Island Press, 2004.', 90, 24), ('Letters are listed by date.', 90, 24)]
    assert _kinds(_apart(HANGING, SET_IN, 4, 24, more)) == [E2, E2, ('head', 3), ('entry', 1), ('head', 1), E2, E2]


def test_a_note_in_a_numbered_list_is_one_too_and_an_index_has_none():
    rows = [(f'{i // 2 + 1}. {t}' if x == 72 else t, x) for i, (t, x) in enumerate(HANGING)]
    assert _kinds(_apart(rows, SET_IN, 4, 24)) == [E2, E2, ('head', 3), E2, E2]
    assert 'head' not in {k for k, _n in _kinds(_apart(rows, SET_IN, 4, 24), 'index')}


def _remarks(*more):
    """An annotated bibliography: every entry has a remark of two lines, set apart by a space, and what is given in more."""
    rows = []
    for i in range(0, 8, 2):
        rows += [
            (HANGING[i][0], 72, 24),
            (HANGING[i + 1][0], 90, 12),
            ('The book was read by every student of the', 90, 20),
            ('harbor, and it is still the best of them.', 90, 12),
            *more,
        ]
    return _set(rows)


def test_the_remarks_of_an_annotated_bibliography_stay_with_their_entries():
    """Every entry has a remark set apart by a space; with one such block among many entries, it is a note."""
    rows = _remarks()
    assert _kinds(rows) == [('entry', 4)] * 4
    assert _kinds([*rows[:4], *rows[4:6], *rows[8:10], *rows[12:14]]) == [E2, ('head', 2), E2, E2, E2]


def test_remarks_that_end_with_a_citation_stay_with_their_entries_too():
    assert _kinds(_remarks(('Island Press, 2004.', 90, 20))) == [('entry', 5)] * 4


def test_a_note_set_in_that_goes_on_over_the_page_is_one_paragraph():
    def next_page(first):
        return _set([(*first, 0), *((*row, 12) for row in HANGING[4:])], page=51)

    assert _kinds(_apart(HANGING[:4], SET_IN[:2], 4, 24) + next_page(SET_IN[2])) == [E2, E2, ('head', 3), E2, E2]
    finished = _apart(HANGING[:4], [SET_IN[0], SET_IN[2]], 4, 24)  # a finished note ends with its page
    assert _kinds(finished + next_page(('Third printing.', 90))) == [E2, E2, ('head', 2), ('entry', 1), E2, E2]


def test_a_note_set_in_between_entries_gets_a_paragraph_and_verify_reads_it_so(tmp_path):
    """The auto-tagger put the note's lines in a paragraph with the end of the entry above them and the start of the one below."""
    tail = [
        [(0, 'Evans, R. 1975. The Sea Wall.')],
        [(18, 'London: Grey Books.'), (0, 'Fox, A. 1980. Rivers.')],
        [(18, 'Hilo: Bay Press.')],
    ]
    after = [*MISALIGNED[4:], *tail]
    end, start = MISALIGNED[3]
    close = [*MISALIGNED[:3], [end, *[(18, text) for text, _x in SET_IN], start], *after]
    spaced = [
        *MISALIGNED[:3],
        [end, *[(18, text, -20) for text, _x in SET_IN], (*start, -20)],
        *[[(*line, -20) for line in block] for block in after],
    ]
    head = [*BODY, {'S': 'H1', 'text': 'Bibliography', 'page': 4}]
    for name, blocks in (('close', close), ('spaced', spaced)):
        folder = tmp_path / name
        folder.mkdir()
        source = book(str(folder / 'a.pdf'), 5, head + [{'S': 'P', 'lines': block, 'page': 4} for block in blocks])
        out, log, verified = go(folder, source)
        found = log['backmatter']
        (rebuilt,) = found['rebuilt']
        notes = [kind for kind in shape(out)[1][5:] if kind == ('P', [])]
        assert found['bib_entries'] == 6 and not found['refused']
        assert verified['backmatter']['problems'] == 0 and verified['backmatter']['matches_apply'] is True
        assert len(notes) == (name == 'spaced') == rebuilt['subheadings']


def _two_parts(by_row):
    """A page whose first part is as wide as the page and whose second is set in two columns. by_row: the second part's lines written
    straight across (a gap inside each line), not one column after the other."""
    top = [
        (t, x, y - 60)
        for k, n in enumerate(['Adams, John', 'Baker, Ruth'])
        for t, x, y in (
            (
                f'{n}. 195{k}. A History of the Harbor Towns and of the Roads between Them, with a long subtitle that',
                72,
                100 + 60 * k,
            ),
            (
                'fills the line, and a second subtitle that goes on for as long as the first one did, to its end. Second',
                90,
                112 + 60 * k,
            ),
            (
                'edition, revised, with a new introduction by the author and maps of all the towns of the coast in it. In',
                90,
                124 + 60 * k,
            ),
            (
                'Collected Writings of the Harbor Society, edited by its members for the hundredth year. Honolulu: Island',
                90,
                136 + 60 * k,
            ),
            ('Press.', 90, 148 + 60 * k),
        )
    ]
    left = [
        ('Carter, Lee. 1952. Boats.', 72),
        ('Hilo: Bay Press.', 90),
        ('Dunn, May. 1953. Rivers.', 72),
        ('Hilo: Bay Press.', 90),
    ]
    right = [
        ('Ellis, Ann. 1954. Walls.', 330),
        ('London: Grey Books.', 348),
        ('Foster, Kay. 1955. Songs.', 330),
        ('Tokyo: North Books.', 348),
    ]
    a, b = ([(t, x, 170 + 12 * k) for k, (t, x) in enumerate(c)] for c in (left, right))
    return [(t, x, y, 50) for t, x, y in top + ([q for p in zip(a, b) for q in p] if by_row else a + b)]


def test_a_part_of_a_page_in_two_columns_is_rebuilt_one_column_at_a_time():
    r = BM.read_entries('bib', _words(_two_parts(False)), _txt)
    text = ''.join(t for t, *_ in _two_parts(False)).replace(' ', '')
    units = _words(_two_parts(False))
    got = [
        ''.join(units[u][k]['text'] for u, f, l in e['parts'] for k in range(f, l + 1)).replace(' ', '')
        for e in r['entries']
    ]
    assert (
        [g[:5] for g in got] == ['Adams', 'Baker', 'Carte', 'Dunn,', 'Ellis', 'Foste']
        and ''.join(got) == text
        and got[2].endswith('BayPress.')
    )
    across = BM.read_lines(_words(_two_parts(True)), sides=True)  # written across: one line each, whatever the gap
    assert len(across) == 14 and len(BM.read_lines(units, sides=True)) == 18 and len(BM.read_lines(units)) == 14


def _part_with_note():
    """A bibliography whose paragraphs cut across its entries; a second part opens with a note of prose, and people end it."""
    note = [(0, PARA[:100].rsplit(' ', 1)[0]), (0, PARA[len(PARA[:100].rsplit(' ', 1)[0]) + 1 :])]
    second = [
        [(0, 'Evans, R. 1975. The Sea Wall.')],
        [(18, 'London: Grey Books.'), (0, 'Fox, A. 1980. Rivers.')],
        [(18, 'Hilo: Bay Press.'), (0, 'Gray, T. 1981. Boats.')],
        [(18, 'Hilo: Bay Press.')],
    ]
    P = lambda ls, pg=4: {'S': 'P', 'lines': ls, 'page': pg}
    return (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [P(ls) for ls in MISALIGNED]
        + [{'S': 'H2', 'text': 'City Documents', 'page': 4}, P(note)]
        + [P(ls) for ls in second]
        + [
            {'S': 'H2', 'text': 'Interviews', 'page': 5},
            P([(0, 'Adams, John K. Baker, Ruth')], 5),
            P([(0, 'Carter, Lee Dunn, Mary')], 5),
        ]
    )


def test_prose_and_people_stay_paragraphs_in_a_rebuilt_bibliography_and_verify_reads_it_so(tmp_path):
    import shutil

    src = book(str(tmp_path / 'a.pdf'), 5, _part_with_note())
    out, log, ver = go(tmp_path, src)
    bm = log['backmatter']
    (r,), (s,) = bm['rebuilt'], bm['sections']
    assert [(x['page'], x['why'], x['starts'][:10]) for x in s['left_out']] == [
        (4, 'prose', 'The harbor'),
        (5, 'names', 'Adams, Joh'),
        (5, 'names', 'Carter, Le'),
    ]
    assert r['left_out'] == s['left_out'] and bm['bib_entries'] == 7 and not bm['refused']
    entry, plain = ('P', [('BibEntry', [])]), ('P', [])
    assert shape(out)[1][4:] == [('H1', []), *[entry] * 4, ('H2', []), plain, *[entry] * 3, ('H2', []), plain, plain]
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True
    # a record that leaves an entry out, or nothing at all, is not taken on trust
    bad = str(tmp_path / 'bad.pdf')
    shutil.copy(out, bad)
    for change, n in ((lambda q: q.pop('left_out'), 1), (lambda q: None, 0)):
        l = json.load(open(out + '.log.json'))
        for q in l['backmatter']['rebuilt']:
            change(q)
        json.dump(l, open(bad + '.log.json', 'w'))
        run('verify.py', src, bad)
        assert (json.load(open(bad + '.verify.json'))['backmatter']['problems'] >= 1) is bool(n)


def test_verify_still_finds_an_entry_that_the_record_calls_left_out(tmp_path):
    import shutil

    src = book(str(tmp_path / 'a.pdf'), 5, _part_with_note())
    out, log, _ = go(tmp_path, src)
    bad = str(tmp_path / 'bad.pdf')
    with pikepdf.open(out) as pdf:
        doc = next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document')
        p = [
            k
            for k in doc.K
            if str(k.get('/S')) == '/P'
            and len(k.K)
            and isinstance(k.K[0], pikepdf.Dictionary)
            and str(k.K[0].get('/S')) == '/BibEntry'
        ][1]
        p.K = pikepdf.Array(list(p.K[0].K))
        pdf.save(bad)
    for q in log['backmatter']['rebuilt']:
        q['left_out'].append({'page': 4, 'starts': 'Baker, L. 2004. "Old Roads."', 'why': 'prose'})
    json.dump(log, open(bad + '.log.json', 'w'))
    run('verify.py', src, bad)
    assert json.load(open(bad + '.verify.json'))['backmatter']['problems'] >= 1


TALK = [
    'Read to the harbor society at its yearly meeting by the author, who had moved',
    'there from the coast, and printed with the talks of the other members when the',
    'meeting was over, with a map of the wall that nobody has found since then',
]


def _list_part(items, nested=False, last=()):
    """The bibliography of MISALIGNED, whose second page is one list of the auto-tagger's: each item its body's lines. nested: the
    second item's body stands in a list of its own, inside the first item's. last: plain paragraphs after the list."""
    bl = (
        BODY
        + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}]
        + [{'S': 'P', 'lines': ls, 'page': 4} for ls in MISALIGNED]
        + [{'S': 'L', 'key': 'L1', 'page': 5}]
    )
    for k, ls in enumerate(items):
        inner = nested and k == 1
        if inner:
            bl += [{'S': 'L', 'key': 'L2', 'in': 'B0', 'page': 5}]
        bl += [{'S': 'LI', 'key': f'I{k}', 'in': 'L2' if inner else 'L1', 'page': 5}]
        if nested and k == 0:
            bl += [{'S': 'LBody', 'key': 'B0', 'in': 'I0', 'page': 5}, {'S': 'P', 'in': 'B0', 'lines': ls, 'page': 5}]
        else:
            bl += [{'S': 'LBody', 'in': f'I{k}', 'lines': ls, 'page': 5}]
    return bl + [{'S': 'P', 'lines': ls, 'page': 5} for ls in last]


ITEMS = [
    [(0, 'Evans, R. 1975. The Sea Wall.')],
    [(18, t) for t in TALK],
    [(0, 'Fox, A. 1980. Rivers.')],
    [(18, 'Hilo: Bay Press.'), (0, 'Gray, T. 1981. Boats.')],
    [(18, 'Hilo: Bay Press.')],
]


@pytest.mark.parametrize('nested', [False, True])
def test_a_list_item_that_reads_as_prose_is_read_with_the_entry_it_is_a_piece_of(tmp_path, nested):
    """The auto-tagger gave the last lines of an entry a list item of their own. Read alone they are prose, so plan() sets them apart;
    left out of the list's items they refused the whole rebuild (list_outside_section), and no entry got its tag."""
    assert BM.prose_paragraph(' '.join(TALK))
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, _list_part(ITEMS, nested)))
    bm = log['backmatter']
    assert not bm['refused'] and bm['bib_entries'] == 7 and bm['rebuilt'][0]['lists_dissolved'] == 1, json.dumps(bm)
    assert 'left_out' not in bm['rebuilt'][0] and 'left_out' not in bm['sections'][0]
    assert shape(out)[1][4:] == [('H1', []), *[('P', [('BibEntry', [])])] * 7]
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_piece_of_an_entry_at_the_end_of_such_a_list_is_not_recorded_as_left_out(tmp_path):
    """The PDF was right, the record was not: it named the piece as prose left out, though it had gone into its entry's tag."""
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, _list_part([*ITEMS[2:], *ITEMS[:2]])))
    bm = log['backmatter']
    (r,) = bm['rebuilt']
    assert (
        not bm['refused']
        and bm['bib_entries'] == 7
        and shape(out)[1][4:] == [('H1', []), *[('P', [('BibEntry', [])])] * 7]
    ), json.dumps(bm)
    assert 'left_out' not in r and ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_note_of_prose_in_such_a_list_or_after_it_stays_a_plain_paragraph(tmp_path):
    """A note that is a list item, its lines read together, is prose still: no BibEntry, and recorded, so verify takes it as it is. So is
    one that is a paragraph of its own between the entries, which is never read with them."""
    cut = PARA[:100].rsplit(' ', 1)[0]
    note = [(0, cut), (18, PARA[len(cut) + 1 :])]
    more = [
        note,
        [(0, 'Hall, M. 1982. Nets.')],
        [(18, 'Hilo: Bay Press.'), (0, 'Ives, C. 1983. Sails.')],
        [(18, 'Hilo: Bay Press.')],
    ]
    out, log, ver = go(
        tmp_path, book(str(tmp_path / 'a.pdf'), 5, _list_part(ITEMS[:1] + [note] + ITEMS[2:], last=more))
    )
    bm = log['backmatter']
    (r,) = bm['rebuilt']
    assert not bm['refused'] and bm['bib_entries'] == 9, json.dumps(bm)
    assert (
        [(x['page'], x['why'], x['starts'][:10]) for x in r['left_out']]
        == [(5, 'prose', 'The harbor')] * 2
        == [(x['page'], x['why'], x['starts'][:10]) for x in bm['sections'][0]['left_out']]
    )
    entry, plain = ('P', [('BibEntry', [])]), ('P', [])
    assert shape(out)[1][4:] == [('H1', []), *[entry] * 5, plain, *[entry] * 2, plain, *[entry] * 2]
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


@pytest.mark.parametrize('first, last', [(0, False), (18, False), (0, True)])
def test_a_note_set_flush_in_such_a_list_is_never_cut_at_its_lines(tmp_path, first, last):
    """A note's lines set on the margin where the entries start, or with only its first line set in, would each open an entry. In a
    long bibliography the few that name no author pass the rebuild's allowance, so every other line of the note got a BibEntry tag."""
    ws = PARA.split()
    lines = [' '.join(ws[i : i + 9]) for i in range(0, len(ws), 9)]
    note = [(0 if k else first, t) for k, t in enumerate(lines)]
    more = [
        [(0, f'{a}ton, {b}. 19{50 + 2 * i}. {w} of the Coast.'), (18, 'Hilo: Bay Press.')]
        for i, (a, b, w) in enumerate(
            (a, b, w)
            for a in ('Hal', 'Mil', 'Nor', 'Pres', 'Ral')
            for b, w in zip('ABCD', ('Boats', 'Nets', 'Reefs', 'Tides'))
        )
    ]
    one = [[(0, 'Evans, R. 1975. The Sea Wall. Hilo: Bay Press.')]]
    items = one + ITEMS[2:] + more + [note] if last else one + [note] + ITEMS[2:] + more
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, _list_part(items)))
    bm = log['backmatter']
    (r,) = bm['rebuilt']
    assert not bm['refused'] and bm['bib_entries'] == 27, json.dumps(bm)
    assert [(x['page'], x['why'], x['starts'][:10]) for x in r['left_out']] == [(5, 'prose', 'The harbor')], json.dumps(
        r['left_out']
    )
    entry, plain = ('P', [('BibEntry', [])]), ('P', [])
    assert shape(out)[1][4:] == [
        ('H1', []),
        *([entry] * 27 + [plain] if last else [*[entry] * 5, plain, *[entry] * 22]),
    ]
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True


def test_a_year_after_its_place_and_a_colon_is_a_citations():
    """An entry with no publisher's name ("Shanghai: 1933") and a remark on the work is no prose; a colon after anything but a place says
    nothing about a citation."""
    rest = ' appears as the second part of a longer work on the towns of the coast, which was never finished by its author and has been out of print since the war, though several libraries still have copies of it on their shelves.'
    for t in (
        'Lin Ta-wen. The Harbor (Shanghai: 1933)',
        'Lin Ta-wen. The Harbor. Shanghai : 1933,',
        'Lin Ta-wen. The Harbor. New Haven: 1933a.',
    ):
        assert len(t + rest) > BM.PIECE_MAX and not BM.prose_paragraph(t + rest), t
    for t in (
        'In 1902 the church was moved inland and',
        'Chapter 1: 1902 was a cold year, and the book',
        'There were floods in three years: 1902, 1905 and 1911, and the record',
        'Note: 1902, the coldest year on record, when the wall was moved inland, and',
        'Two dates are certain: 1902, when the wall was built, and the day it fell, which',
    ):
        assert BM.prose_paragraph(t + rest), t


# ------------------------------------------------------------------ #227: rebuilt from a scanned book's column pages
def test_a_page_number_between_an_index_entrys_lines_joins_nothing():
    """An index entry's list of places goes on over the page: the page number at the top, read before or after the first of
    them, never joins two of them. A turnover still goes with the line above it, across the page number too."""
    left = [('deaths, 3', 60, 100, 5), ('Chile, 31', 69, 110, 5), ('Malaya, 83', 69, 120, 5)]
    right = [
        ('Peru, 93', 69, 60, 6),
        ('Taiwan, 47', 69, 70, 6),
        ('dengue, 17', 60, 80, 6),
        ('diet, 37', 60, 90, 6),
        ('doctors, 9', 60, 100, 6),
    ]
    num = [('130', 200, 40, 6)]
    for rows in (left + num + right, left + right[:1] + num + right[1:]):
        r = BM.read_entries('index', [_line(t, x, y, p) for t, x, y, p in rows], _txt)
        assert [e['lines'] for e in r['entries']] == [1] * 9 and [e['kind'] for e in r['entries']].count('head') == 1, (
            rows
        )
    over = [('debts, 14, 15, 27, and in', 60, 130, 5)] + num + [('the towns, 31', 69, 60, 6)] + right[2:]
    r = BM.read_entries('index', [_line(t, x, y, p) for t, x, y, p in left + over], _txt)
    assert [e['lines'] for e in r['entries'] if e['kind'] == 'entry'] == [1, 1, 1, 2, 1, 1, 1]


def test_entries_rebuilt_from_paragraphs_that_cut_across_two_columns_stand_in_column_order(tmp_path):
    P = lambda *ls: {'S': 'P', 'lines': list(ls), 'page': 5}
    rows = [
        [('Abe, K. 1998. Tales.', 0, 0), ('Chang, M. 1987. Notes.', 250, 0)],
        [('Hilo: Bay Press.', 18, 1)],
        [('Tokyo: North Books.', 268, 1), ('Davis, P. 2011. A Reader.', 250, 2)],
        [('Baker, L. 2004. Roads.', 0, 2), ('Hilo: Bay Press.', 18, 3)],
        [('London: Grey Books.', 268, 3)],
    ]
    n, paras = 0, []
    for ls in rows:
        paras.append(P(*[(x, t, 13 * (n + k - row)) for k, (t, x, row) in enumerate(ls)]))
        n += len(ls)
    bl = (
        BODY
        + [
            {'S': 'H1', 'text': 'References', 'page': 4},
            {'S': 'P', 'lines': [(0, 'Zahn, T. 1950. A Map. Hilo: Bay Press.')], 'page': 4},
        ]
        + paras
    )
    out, log, ver = go(tmp_path, book(str(tmp_path / 'a.pdf'), 5, bl))
    bm = log['backmatter']
    (r,) = bm['rebuilt']
    assert bm['bib_entries'] == 5 and r['visual_pages'] == [5] and not bm['refused'], json.dumps(bm)
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True
    with pikepdf.open(out) as pdf:
        doc = next(k for k in pdf.Root.StructTreeRoot.K if str(k.get('/S')) == '/Document')
        on5 = [k for k in doc.K if k.get('/Pg') is not None and k.Pg.objgen == pdf.pages[4].objgen]
        ids = [[int(m.MCID) if isinstance(m, pikepdf.Dictionary) else int(m) for m in k.K[0].K] for k in on5]
    assert ids == [[0, 2], [5, 6], [1, 3], [4, 7]]  # Abe, Baker, then the right column: Chang, Davis


def test_works_named_by_title_alone_above_the_first_citation_are_entries_when_rebuilt(tmp_path):
    P = lambda *ls: {'S': 'P', 'lines': list(ls), 'page': 4}
    paras = [
        P((0, 'Annual Report of the Harbor Division.'), (0, 'Atlas of the Islands and of the')),
        P((18, 'Towns.'), (0, 'Abe, K. 1998. Tales of the Coast. Hilo:')),
        P((18, 'Bay Press.'), (0, 'Baker, L. 2004. Old Roads. Journal of')),
        P((18, 'Roads 12: 4-19.'), (0, 'Chang, M. 1987. Field Notes. Tokyo:')),
        P((18, 'North Books.')),
    ]
    out, log, ver = go(
        tmp_path, book(str(tmp_path / 'a.pdf'), 4, BODY + [{'S': 'H1', 'text': 'Bibliography', 'page': 4}] + paras)
    )
    bm = log['backmatter']
    assert bm['bib_entries'] == 5 and not bm['refused'], json.dumps(bm)
    assert ver['backmatter']['problems'] == 0 and ver['backmatter']['matches_apply'] is True
    assert BM._bare_work('Atlas of the Islands.')
    for t in ('Archives that were consulted are listed last.', 'Works in English', '1928.'):
        assert not BM._bare_work(t), t
