"""lib/notelines.py and apply.py's fix_note_lines() (#227, 184e): endnotes read from their printed lines, on made-up lines and tiny
made-up PDFs (no book content): what reads as one note and what is left, tags that hold a language or spoken text, notes that
run on past the pages the AI named, and what verify.py and review.md say afterwards.

    python -m pytest tests/test_notelines.py -q
"""

import json, os, re, sys
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import keeplines, notelines as N, gaptext, structrows as SR, topics  # noqa: E402
from test_backmatter import book  # noqa: E402
from test_contents_lines import doc, els, shape, walk, setk  # noqa: E402
from test_hyphens import run  # noqa: E402

W = 'maple river stone harbor garden winter copper lantern meadow signal'.split()
M, I = 60, 72  # the margin, and where a note's number stands: its next lines go back to the margin
PROSE = 'the river ran past the stone harbor and the garden in winter light'


def note(i):
    return f'{i}. See {W[i % 10]}, The {W[i * 7 % 10]} of {W[i * 3 % 10]} Hill, p. {i * 53 % 250 + 2}.'


def long(i):
    return [
        (I, f'{i}. See {W[i % 10]} river and the old road that ran beside the'),
        (M, f'harbor in the winter of the year, p. {i * 7 + 20}.'),
    ]


def notes(a, b):
    return [(I, note(i)) for i in range(a, b + 1)]


def longs(a, b):
    return [x for i in range(a, b + 1) for x in long(i)]


HEAD = [(M, 'Notes')]


# ------------------------------------------------------------------ the reader
def read(pages, heads=(), **k):
    """pages: {page: [(x, text[, extra space above])]}, each line one run; heads: the texts that stand in a heading's own tag."""
    units, hs = [], set()
    for pg, ls in pages.items():
        y = 80
        for l in ls:
            y += 14 + (l[2] if len(l) > 2 else 0)
            if l[1] in heads:
                hs.add(len(units))
            units.append(
                [
                    dict(
                        text=ch,
                        x0=l[0] + 5.2 * i,
                        x1=l[0] + 5.2 * i + 5,
                        top=y,
                        bottom=y + 10,
                        size=10,
                        upright=True,
                        pg=pg,
                    )
                    for i, ch in enumerate(l[1])
                ]
            )
    return N.read_notes(units, hs, gaptext.gap_text, **k)


def kinds(r):
    return [(g['kind'], g['n']) for g in r['groups'] if g['kind'] != 'running']


def paras(r, n):
    return [len(p) for g in r['groups'] if g['n'] == n for p in g['paras']]


def opens(r, kind):
    return [r['line_text'][g['paras'][0][0]] for g in r['groups'] if g['kind'] == kind]


def test_a_note_takes_its_next_lines_over_a_page_end_and_its_own_paragraphs():
    ls = longs(1, 8)
    r = read({9: HEAD + ls[:9], 10: ls[9:]})
    assert (
        kinds(r) == [('head', None)] + [('note', i) for i in range(1, 9)]
        and paras(r, 5) == [2]
        and (r['why'], r['notes'], r['unread'], r['headed']) == (None, 8, 0, True)
    )
    r = read(
        {
            9: HEAD
            + ls[:4]
            + [(I, 'The second passage of the note stands here and goes on to'), (M, 'the next line of it.')]
            + ls[4:]
        }
    )
    assert paras(r, 2) == [2, 2] and r['notes'] == 8


def test_the_count_starts_again_under_a_subheading():
    r = read({9: HEAD + notes(1, 8) + [(M, 'Chapter 2', 14)] + notes(1, 6)})
    assert (
        kinds(r)
        == [('head', None)] + [('note', i) for i in range(1, 9)] + [('head', None)] + [('note', i) for i in range(1, 7)]
        and r['counts'] == 2
    )
    r = read(
        {9: HEAD + notes(1, 3) + [(I, '4. REPORTS OF THE OUTER HARBOR', 10)] + notes(1, 6)}
    )  # a numbered title is no note 4
    assert opens(r, 'head') == ['Notes', '4. REPORTS OF THE OUTER HARBOR'] and r['notes'] == 9


def test_a_lettered_note_is_its_own():
    """189r C2: "9a." stood in note 9. A letter that doesn't come next leaves the note for a person."""
    r = read(
        {
            9: HEAD
            + notes(1, 5)
            + [(I, '5a. A later note about the harbor.'), (I, '5b. Another later note.')]
            + notes(6, 8)
        }
    )
    assert [n for k, n in kinds(r) if k == 'note'] == [1, 2, 3, 4, 5, 5, 5, 6, 7, 8] and [
        g.get('letter') for g in r['groups'] if g['n'] == 5
    ] == [None, 'a', 'b']
    r = read({9: HEAD + notes(1, 5) + [(I, '5d. of the harbor papers.')] + notes(6, 8)})
    assert r['notes'] == 7 and [n for k, n in kinds(r) if k == 'unsure'] == [5]


def test_a_number_that_stands_twice_leaves_the_note_for_a_person():
    """189r C3: "5 March 1920" was read as note 5 and the real one after it as its text. On the margin it is only a date."""
    twice = (
        longs(1, 4)
        + [(I, '5 March 1920 letter from the harbor to the river'), (M, 'people on the old road.')]
        + long(5)
        + longs(6, 30)
    )
    r = read({9: HEAD + twice[:40], 10: twice[40:]})
    assert [g['page'] for g in r['groups'] if g['kind'] == 'unsure'] == [9, 9] and [
        n for k, n in kinds(r) if k == 'unsure'
    ] == [4, 5]
    assert r['why'] is None and any(g.get('again') for g in r['groups'])
    date = (
        longs(1, 4)
        + [(I, '5. See copper river and the old road that ran beside the'), (M, '5 March 1920 letter, p. 44.')]
        + longs(6, 8)
    )
    r = read({9: HEAD + date})
    assert r['notes'] == 8 and r['unread'] == 0


def test_the_last_note_is_read_to_its_end_past_the_range():
    """189r C1: note 47 was cut off at the last page the AI named. It ends where the next number stands, or at a gap."""
    cut = HEAD + notes(1, 11) + [(I, '12. See the long passage about the river that goes on and')]
    r = read({9: cut, 10: [(M, 'ends here on the next page of the book.')] + notes(13, 20)}, last=9)
    assert (
        r['notes'] == 12
        and paras(r, 12) == [2]
        and r['groups'][r['z']]['n'] == 12
        and r['after'] == {'notes': 8, 'pages': [10, 10]}
    )
    r = read({9: cut, 10: [(M, 'ends here on the next page of the book.'), (M, PROSE, 30)] + [(M, PROSE)] * 5}, last=9)
    assert r['notes'] == 12 and paras(r, 12) == [2] and r['after'] is None
    r = read({9: cut, 10: [(M, PROSE)] * 6}, last=9)  # nothing shows where it ends: left as it was
    assert (r['notes'], r['unread'], r['z']) == (11, 1, None) and kinds(r)[-2:] == [('unsure', 12), ('beyond', None)]


def test_a_numbered_list_inside_a_note_stays_in_it():
    ls = longs(1, 8)
    r = read(
        {
            9: HEAD
            + ls[:6]
            + [(84, '1. the river, 2 feet deep;'), (84, '2. the stone harbor;'), (84, '3. the garden wall.')]
            + ls[6:]
        }
    )
    assert r['notes'] == 8 and sum(paras(r, 3)) == 5


def test_a_note_that_holds_other_notes_is_never_one():
    """189r C4's guard: 40 notes were read into one. The numbers in a note are counted without the reader's own run."""
    assert N._numbers_inside([note(i) for i in range(5, 12)], 4, False) == 7
    assert (
        N._numbers_inside(['1. a', '2. b', '3. c'], 9, True) == 0
        and N._numbers_inside(['1. a', '2. b', '3. c'], 9, False) == 3
    )
    flat = [
        {'x': 72.0 if i % 9 else 60.0, 'top': 80 + 14 * i, 'pg': 9, 'col': 0} for i in range(40)
    ]  # many indented lines, few on the margin
    assert N._xs(flat) == [l['x'] for l in flat]


@pytest.mark.parametrize(
    'extra',
    [['6. the river, 2 feet deep;'], ['6. the river, 2 feet deep;', '7. the stone harbor;', '8. the garden wall.']],
)
def test_a_note_whose_later_lines_carry_the_next_numbers_is_left(extra):
    """That guard in a whole reading: the real note 6 follows, and note 5 may hold it or others."""
    ls = longs(1, 40)
    r = read({9: HEAD + ls[:10] + [(84, t) for t in extra] + ls[10:40], 10: ls[40:]})
    assert r['why'] is None and [n for k, n in kinds(r) if k == 'unsure'] == [5] and r['notes'] == 39


def test_only_a_few_lines_are_carried_over_the_page_end_when_no_number_follows():
    """The last note's lines at the top of the next page are its own up to 12; more may be the book's text."""
    cut = HEAD + notes(1, 11) + [(I, '12. See the long passage about the river that goes on and')]
    for n, notes_, held in ((12, 12, 13), (13, 11, 1)):
        r = read({9: cut, 10: [(M, PROSE)] * (n - 1) + [(M, 'and ends here.'), (M, PROSE, 40), (M, PROSE)]}, last=9)
        assert (r['notes'], paras(r, 12)) == (notes_, [held])


def test_the_next_number_closes_the_last_note_only_near_the_range():
    """Pages of other text may stand before a later number: note 12 must not take them all in."""
    cut = HEAD + notes(1, 11) + [(I, '12. See the long passage about the river that goes on and')]
    for page, notes_, held in ((11, 12, 7), (12, 11, 1)):
        r = read(
            {
                9: cut,
                **{p: [(M, PROSE)] * 5 for p in range(10, page)},
                page: [(M, 'the end of it, p. 4.')] + notes(13, 20),
            },
            last=9,
        )
        assert (r['notes'], paras(r, 12), r['unread']) == (notes_, [held], 12 - notes_)


@pytest.mark.parametrize(
    'first,headed',
    [
        ([(M, 'Notes')], True),
        ([(M, 'NOTES TO CHAPTER 2')], True),
        ([(M, 'N O T ES')], True),
        ([(M, '212 NOTES')], True),
        ([(M, 'Notes and References')], True),
        ([(M, 'REFERENCES AND NOTES')], True),
        ([(M, 'Notes and Sources')], True),
        ([(M, 'Chapter Notes')], True),
        ([(M, '212 References and Notes')], True),
        ([(M, 'Notes and References to Chapter 2')], True),
        ([], False),
        ([(M, 'Welcome to the river')], False),
        ([(M, 'Harbor notes')], False),
    ],
)
def test_whether_a_notes_heading_stands_where_they_begin(first, headed):
    r = read({9: first + notes(1, 8)})
    assert (r['why'], r['notes'], r['headed']) == (None, 8, headed)
    assert not [
        t
        for t in (
            'References',
            'Notes and papers of the river stand here',
            'Notes and references were kept in the house',
        )
        if N.notes_head(t)
    ]


@pytest.mark.parametrize(
    'ls,why',
    [
        ([], 'no_lines'),
        ([(M, PROSE)] * 9, 'no_numbered_notes'),
        (HEAD + notes(1, 4), 'few_notes'),
        (HEAD + notes(1, 3) + notes(6, 8), 'numbers_not_read'),
        ([(M, PROSE)] * 4 + notes(1, 8), 'starts_inside_text'),
        (HEAD + notes(1, 5) + [(M, 'Bibliography')] + [(M, PROSE)] * 12, 'other_text_between'),
    ],
)
def test_what_is_refused(ls, why):
    assert read({9: ls} if ls else {})['why'] == why


def test_a_short_introduction_under_the_heading_is_no_reason():
    r = read(
        {
            9: HEAD
            + [
                (M, 'These notes give the sources of each chapter in turn and'),
                (M, 'the names of the people who kept them.'),
            ]
            + notes(1, 8)
        }
    )
    assert r['why'] is None and kinds(r)[0] == ('text', None) and r['notes'] == 8


def test_a_misread_number_is_only_recognised_as_the_one_expected():
    r = read({9: HEAD + [(I, 'I. See the river, p. 4.')] + notes(2, 8)})
    assert r['notes'] == 8 and r['line_text'][1].startswith('I. See')
    r = read({9: HEAD + notes(1, 3) + [(I, 'I. See the river, p. 4.')] + notes(4, 8)})
    assert r['notes'] == 8


# ------------------------------------------------------------------ apply.py and verify.py
SEC = {'sections': {'notes_pages': [2, 2]}}
D, X = 0, 12  # book()'s own offsets: the margin, and a note's number


def two(i):
    return [
        (X, f'{i}. See {W[i % 10]} river and the old road that ran beside the'),
        (D, f'harbor in the winter of the year, p. {i * 7 + 20}.'),
    ]


def twos(a, b):
    return [x for i in range(a, b + 1) for x in two(i)]


def items(ls, cuts, page=2, parent='l'):
    """A list as an auto-tagger gives it: one item for each stretch of lines, wherever the notes begin."""
    out, groups = [], {parent: {'S': 'L'}}
    for k, (a, b) in enumerate(zip([0] + cuts, cuts + [len(ls)])):
        groups[f'{parent}{k}'] = {'S': 'LI', 'in': parent}
        out.append({'S': 'LBody', 'lines': ls[a:b], 'page': page, 'in': f'{parent}{k}'})
    return out, groups


def case(tmp_path, blocks, wo=SEC, groups=None, mod=None, n=8, env=None, role='intake', name='out', form=False):
    """apply.py + verify.py on a made-up book: (the open result, log['note_lines'], the verify file, review data). Page and text never change."""
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / f'{name}.pdf'), tmp_path / 'wo.json'
    used = {b['page'] for b in blocks}
    book(
        src,
        n,
        blocks + [{'S': 'P', 'text': f'Body text of page {i}', 'page': i} for i in range(1, n + 1) if i not in used],
        groups,
        form=form,
    )
    if mod:
        with pikepdf.open(src, allow_overwriting_input=True) as pdf:
            mod(pdf)
            pdf.save(src)
    w.write_text(json.dumps(wo))
    args = [f'--role={role}'] if role else []
    run('apply.py', src, w, out, *args, env=env)
    run('verify.py', src, out, *args)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert (
        ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and not ver['index'].get('dangling')
        and not log['failed']
    )
    assert 'reach_failed' not in (
        log.get('note_lines') or {}
    )  # an error past the named pages is caught in apply.py, so it would go unseen here
    pdf = pikepdf.open(out)
    if not form:
        check_tree(pdf)  # it reads the page's own content and index entry
    return pdf, log.get('note_lines'), ver


def check_tree(pdf):
    """Every run in one tag, the tag-tree index naming that tag, each kid naming its parent, and the notes' IDs unique and listed."""
    st, seen = pdf.Root.StructTreeRoot, {}
    nums = list(st.ParentTree.Nums)
    arr = {int(nums[i]): nums[i + 1] for i in range(0, len(nums), 2)}
    for e in walk(doc(pdf)):
        for k in els(e):
            assert k.P.objgen == e.objgen
        ks = e.get('/K')
        ks = [] if ks is None else list(ks) if isinstance(ks, pikepdf.Array) else [ks]
        for k in ks:
            mcr = isinstance(k, pikepdf.Dictionary) and '/MCID' in k and '/S' not in k
            if not (isinstance(k, int) or mcr):
                continue
            pg, m = (k.Pg if mcr and '/Pg' in k else e.Pg), int(k.MCID) if mcr else k
            assert (pg.objgen, m) not in seen
            seen[pg.objgen, m] = e
            assert arr[int(pg.StructParents)][m].objgen == e.objgen
    assert len(seen) == sum(1 for a in arr.values() for x in a if isinstance(x, pikepdf.Dictionary))
    ids = [bytes(e.ID) for e in walk(doc(pdf)) if str(e.S) == '/Note']
    assert len(set(ids)) == len(ids)


def said(pdf, e):
    """What a tag's runs say, in tag order, from the page's own content."""
    out = []
    for x in walk(e):
        ks = x.get('/K')
        ks = [] if ks is None else list(ks) if isinstance(ks, pikepdf.Array) else [ks]
        for k in ks:
            if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                continue
            pg, m = (k.get('/Pg', x.get('/Pg')), int(k.MCID)) if isinstance(k, pikepdf.Dictionary) else (x.Pg, k)
            txt = pg.Contents.read_bytes().decode('cp1252')
            out.append(re.search(rf'<</MCID {m}>> BDC\n\((.*)\) Tj', txt).group(1).replace('\\', ''))
    return out


def tags(pdf, t='Note'):
    return [e for e in walk(doc(pdf)) if str(e.S) == '/' + t]


def plain(ls):
    return [t for _, t in ls]


def test_the_notes_of_a_list_cut_anywhere_become_one_note_each(tmp_path):
    ls = twos(1, 8)
    blocks, groups = items(ls, [1, 5, 6, 11])
    pdf, nl, ver = case(tmp_path, [{'S': 'H1', 'text': 'Notes', 'page': 2}] + blocks, groups=groups)
    ns = tags(pdf)
    assert (
        [said(pdf, e) for e in ns] == [plain(two(i)) for i in range(1, 9)]
        and not tags(pdf, 'L')
        and all('/ID' in e for e in ns)
    )
    assert (nl['notes'], nl['headed'], nl['lists_dissolved'], nl['unsure'], 'refused' in nl) == (8, True, 1, [], False)
    assert (
        ver['note_lines']['problems'] == []
        and ver['note_lines']['printed_notes'] == ver['note_lines']['note_tags'] == 8
    )
    assert ver['structure_rules']['notes_built']['notes'] == 8


def test_a_note_of_several_paragraphs_holds_a_p_for_each_and_the_subheading_stays_outside(tmp_path):
    ls = (
        twos(1, 4)
        + [(X, 'The second passage of the note stands here and goes on to'), (D, 'the next line of it.')]
        + twos(5, 6)
    )
    more = [(D, 'Chapter 2')] + twos(1, 5)
    blocks, groups = items(ls + more, [3, 9])
    pdf, nl, ver = case(tmp_path, [{'S': 'H1', 'text': 'Notes', 'page': 2}] + blocks, groups=groups)
    assert nl['notes'] == 11 and nl['of_several_paragraphs'] == 1 and nl['sequences'] == 2
    assert [shape(e) for e in tags(pdf) if els(e)] == [('Note', ['P', 'P'])]
    assert [said(pdf, e) for e in els(doc(pdf)) if str(e.S) == '/P' and e.Pg.objgen == pdf.pages[1].obj.objgen] == [
        ['Chapter 2']
    ]
    assert [s['starts'] for s in nl['subheadings']] == ['Chapter 2'] and ver['note_lines']['problems'] == []


def test_a_note_left_as_text_gives_what_stands_in_its_paragraph(tmp_path):
    """#227 (02c F7): the next chapter's title stands in the paragraph of a note that is left for a person. The start of the note alone doesn't show that."""
    pdf, nl, ver = case(
        tmp_path,
        [
            {'S': 'H1', 'text': 'Notes', 'page': 2},
            {'S': 'P', 'lines': twos(1, 9), 'page': 2},
            {'S': 'P', 'lines': [(X, '10. Ibid.'), (X, 'Conclusion: The River Runs On')], 'page': 2},
            {'S': 'P', 'lines': twos(1, 8), 'page': 3},
        ],
        wo={'sections': {'notes_pages': [2, 3]}},
    )
    assert (
        nl['notes'] == 17
        and nl['unsure'] == [{'page': 2, 'starts': '10. Ibid.', 'whole': '10. Ibid. Conclusion: The River Runs On'}]
        and ver['note_lines']['problems'] == []
    )
    assert ['10. Ibid.', 'Conclusion: The River Runs On'] in [said(pdf, e) for e in els(doc(pdf)) if str(e.S) == '/P']
    from test_band_whole_lines import report

    assert ': "10. Ibid. Conclusion: The River Runs On"' in report(tmp_path, [], {'note_lines': nl})[0]


NAMED = {'APPLY_NOTES_REACH': 'off'}


@pytest.mark.parametrize('named', [[2, 3], [2, 2]])
def test_a_line_a_person_kept_stays_out_of_the_note_it_stands_in(tmp_path, named):
    """#227 (296b): the note goes on over the page end, and the kept page head stands between its two lines in the print."""
    title, end = (D, 'The Old Town'), (D, 'ends here on the next page of the book.')
    one = {'S': 'P', 'lines': twos(1, 7) + [(X, '8. See the long passage about the river that goes on and')], 'page': 2}
    blocks = (
        [{'S': 'H1', 'text': 'Notes', 'page': 2}, one]
        + [{'S': 'P', 'lines': [t], 'page': 3} for t in (title, end)]
        + [{'S': 'P', 'lines': twos(9, 15), 'page': 3}]
        + [{'S': 'P', 'lines': ['The Old Town', f'Body text of page {p}'], 'page': p} for p in range(4, 9)]
    )
    wo = {
        'sections': {'notes_pages': named},
        'artifacts': {
            'text_rules': [
                {
                    'label': 'page head',
                    'regex': 'The Old Town',
                    'band': 'top',
                    'type': 'Pagination',
                    'subtype': 'Header',
                    'pages': [3, 8],
                }
            ]
        },
    }
    case(tmp_path, blocks, wo=wo, name='first')
    (line,) = [x for x in json.load(open(tmp_path / 'first.pdf.log.json'))['hidden_lines'] if x['page'] == 3]
    keep = {**{k: line[k] for k in ('page', 'text', 'edge', 'at')}, 'id': 'a', 'choice': 'keep'}
    pdf, nl, ver = case(tmp_path, blocks, wo={**wo, 'keep_lines': [keep]}, name='kept')
    log = json.load(open(tmp_path / 'kept.pdf.log.json'))
    assert [(x['found'], x['as']) for x in log['lines_kept']] == [(True, 'text')]
    note = tags(pdf)[7]
    order = list(walk(doc(pdf)))
    (head,) = [
        e
        for e in order
        if str(e.S) == '/P' and e.Pg.objgen == pdf.pages[2].obj.objgen and 'The Old Town' in said(pdf, e)
    ]
    assert said(pdf, note) == ['8. See the long passage about the river that goes on and', end[1]] and said(
        pdf, head
    ) == ['The Old Town']
    assert order.index(note) < order.index(head) and (nl['notes'], nl['unsure']) == (
        (15 if named == [2, 3] else 14),
        [],
    )
    assert ver['note_lines']['problems'] == []  # verify.py passes over the kept line too, so the note is whole


def typed(text, y, x=72, mcid=0, page=3, **more):
    """The characters of one run as verify.py has them, 6 pt wide and 10 pt high."""
    return [
        {
            'text': c,
            'x0': x + 6 * i,
            'x1': x + 6 * i + 6,
            'top': y,
            'bottom': y + 10,
            'pg': page,
            'mcs': None,
            'mcid': mcid,
            **more,
        }
        for i, c in enumerate(text)
    ]


def kept_units(units, in_note=(), text='Chapter 10', at=40.0, others=(), **entry):
    row = {'page': 3, 'text': text, 'edge': 'top', 'at': at, 'choice': 'keep', 'found': True, **entry}
    page = [char for unit in (*units, *others) for char in unit]
    return keeplines.kept_units([row], units, set(in_note), {3: page}, {3: (0.0, 792.0)})


@pytest.mark.parametrize('piece', ['1', '10', 'Chapter 1', 'hapter 10', 'Chapter 100'])
def test_a_piece_with_some_of_a_kept_lines_words_is_not_that_line(piece):
    """verify.py must still name a note that is split by such a piece."""
    assert kept_units([typed(piece, 40)]) == set()
    assert kept_units([typed('Chapter 10', 40, mcid=1), typed(piece, 80, mcid=2)]) == {0}


def test_a_kept_line_in_several_runs_counts_whole_or_not_at_all():
    two = [typed('Chapter', 40, mcid=1), typed('10', 40.5, x=130, mcid=2)]
    assert kept_units(two) == {0, 1}
    assert kept_units(two, in_note=[1]) == set()  # part of it is in the Note: that is a fault to show
    assert kept_units([*two, typed('x', 40, x=200, mcid=3)]) == set()  # another run on the same line
    assert (
        kept_units([two[0], two[1] + typed('and more of the note', 60, mcid=2)]) == set()
    )  # a run that goes on in the next line
    assert kept_units([two[0]], others=[typed('10', 40, x=130, mcid=None)]) == set()  # a part of it in no tag
    assert (
        kept_units([two[0]], others=[two[1]]) == kept_units([two[1]], others=[two[0]]) == set()
    )  # a run of it that no unit holds
    assert kept_units([*two, two[1]]) == set()  # a run of it in two units


def test_the_same_words_at_another_height_are_another_line():
    same = [typed('12', 40, mcid=1), typed('12', 300, mcid=2)]
    assert kept_units(same, text='12') == {0} and kept_units(same, text='12', at=302.0) == {1}
    assert kept_units(same[1:], text='12') == set() and kept_units(same, text='12', edge='bottom') == set()


@pytest.mark.parametrize('entry', [{'found': False}, {'choice': 'hide'}, {'page': 4}, {'text': ''}])
def test_only_a_line_that_was_found_and_kept_counts(entry):
    assert kept_units([typed('Chapter 10', 40)], **entry) == set()


def test_a_kept_line_in_a_chapters_notes_is_passed_over():
    """read_chapter(), which verify.py uses for the notes at the end of a chapter: the kept line between two lines of note 2 is no part of it."""
    texts = [
        'Notes',
        '1. See the first book.',
        '2. See the second book and',
        'The Old Town',
        'the pages after it.',
        '3. See the third book.',
    ]
    units = [typed(text, 100 + 14 * i, mcid=i) for i, text in enumerate(texts)]

    def groups(repeats):
        read = N.read_chapter(units, {0: 'H2'}, lambda cs: ''.join(c['text'] for c in cs), 3, repeats=repeats)
        return {unit: read['groups'][group]['kind'] for (unit, _char), (group, _para) in read['of'].items()}, read[
            'notes'
        ]

    assert groups(())[0][3] == 'note'
    kinds, notes = groups({3})
    assert kinds[3] == 'running' and kinds[2] == kinds[4] == 'note' and notes == 3


def test_the_last_note_is_taken_whole_from_the_page_after(tmp_path):
    """189r C1: in the result, not only in the reading; the notes after it are reported, not built."""
    one = {'S': 'P', 'lines': twos(1, 7) + [(X, '8. See the long passage about the river that goes on and')], 'page': 2}
    rest = [
        {'S': 'P', 'lines': [(D, 'ends here on the next page of the book.')], 'page': 3},
        {'S': 'P', 'lines': twos(9, 15), 'page': 3},
    ]
    pdf, nl, ver = case(tmp_path, [{'S': 'H1', 'text': 'Notes', 'page': 2}, one] + rest, env=NAMED)
    assert said(pdf, tags(pdf)[-1]) == [
        '8. See the long passage about the river that goes on and',
        'ends here on the next page of the book.',
    ]
    assert (
        nl['notes'] == 8
        and nl['after'] == {'notes': 7, 'pages': [3, 3]}
        and nl['unsure'] == []
        and ver['note_lines']['problems'] == []
    )
    # its last line shares a paragraph with the notes after it: left as it was
    (tmp_path / 'b').mkdir()
    pdf, nl, ver = case(
        tmp_path / 'b',
        [
            {'S': 'H1', 'text': 'Notes', 'page': 2},
            {**one, 'lines': twos(1, 14) + [(X, '15. See the long passage about the river that goes on and')]},
            {'S': 'P', 'lines': [(D, 'ends here on the next page of the book.')] + twos(16, 20), 'page': 3},
        ],
        env=NAMED,
    )
    assert (
        nl['notes'] == 14
        and [(u['page'], u.get('runs_on')) for u in nl['unsure']] == [(2, True)]
        and ver['note_lines']['problems'] == []
    )
    assert ver['structure_rules']['notes_built']['left'] == [2]


def test_a_page_built_as_contents_is_never_read_as_notes(tmp_path):
    """191r: the contents step comes first and leaves the notes' pages alone; the pages read after the notes stop before its pages."""
    from test_contents_lines import ONE, ITEM

    nts = [{'S': 'H1', 'text': 'Notes', 'page': 2}, {'S': 'P', 'lines': twos(1, 8), 'page': 2}]
    pdf, nl, ver = case(
        tmp_path, nts + [{**ONE, 'page': 4}], wo={'sections': {'toc_pages': [4], 'notes_pages': [2, 2]}}
    )
    assert (
        [shape(e) for e in tags(pdf, 'TOC')] == [('TOC', [ITEM] * 8)]
        and nl['read_to'] == 3
        and nl['notes'] == len(tags(pdf)) == 8
    )
    assert ver['note_lines']['problems'] == [] and ver['structure_rules']['built'][0]['items'] == 8
    (tmp_path / 'b').mkdir()
    pdf, nl, ver = case(
        tmp_path / 'b', nts, wo={'sections': {'toc_pages': [2], 'notes_pages': [2, 2]}}
    )  # one page named as both
    assert not tags(pdf, 'TOC') and nl['notes'] == len(tags(pdf)) == 8 and ver['note_lines']['problems'] == []


def test_a_language_moves_with_its_note_and_two_in_a_list_refuse(tmp_path):
    ls = twos(1, 8)
    blocks, groups = items(ls, [4, 9])

    def lang(*at):
        def f(pdf):
            for k, v in at:
                els(els(doc(pdf))[2])[k].Lang = pikepdf.String(v)

        return f

    head = [{'S': 'P', 'text': 'Body', 'page': 1}, {'S': 'H1', 'text': 'Notes', 'page': 2}]
    pdf, nl, ver = case(tmp_path, head + blocks, groups=groups, mod=lang((0, 'haw'), (1, 'haw'), (2, 'haw')))
    assert nl['notes'] == 8 and {str(e.Lang) for e in tags(pdf)} == {'haw'}
    (tmp_path / 'b').mkdir()
    pdf, nl, _ = case(tmp_path / 'b', head + blocks, groups=groups, mod=lang((0, 'haw'), (1, 'ja')))
    assert nl['refused']['why'] == 'list_languages' and not tags(pdf)


@pytest.mark.parametrize('key', ['ActualText', 'Alt', 'E'])
def test_spoken_text_on_a_whole_block_refuses_and_nothing_is_half_written(tmp_path, key):
    blocks = [
        {'S': 'H1', 'text': 'Notes', 'page': 2},
        {'S': 'P', 'lines': twos(1, 4), 'page': 2},
        {'S': 'P', 'lines': twos(5, 8), 'page': 2},
    ]
    pdf, nl, ver = case(tmp_path, blocks, mod=setk(1, '/' + key, 'said'))
    assert nl['refused'] == {'why': 'spoken_text'} and nl['notes'] == 0 and 'note_lines' not in ver and not tags(pdf)
    off, _, _ = case(tmp_path, blocks, mod=setk(1, '/' + key, 'said'), env={'APPLY_NOTE_LINES': 'off'}, name='off')
    assert shape(doc(pdf)) == shape(doc(off))


def test_spoken_words_inside_a_note_move_with_it(tmp_path):
    blocks = [
        {'S': 'H1', 'text': 'Notes', 'page': 2},
        {'S': 'P', 'lines': twos(1, 4), 'page': 2, 'key': 'p'},
        {'S': 'P', 'lines': twos(5, 8), 'page': 2},
    ]

    def span(pdf):
        p = doc(pdf).K[1]
        k = p.K[3]
        sp = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name.Span,
                P=p,
                Pg=p.Pg,
                K=pikepdf.Array([k]),
                ActualText=pikepdf.String('harbor in the winter of the year, p. 34.'),
            )
        )
        p.K[3] = sp
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        nums[3][int(k)] = sp

    pdf, nl, ver = case(tmp_path, blocks, mod=span)
    assert nl['notes'] == 8 and shape(tags(pdf)[1]) == ('Note', ['Span']) and '/ActualText' in els(tags(pdf)[1])[0]


def test_a_plain_div_beside_the_notes_gives_way_and_one_that_says_something_refuses(tmp_path):
    """A one-item list the list rule opened left a Div with some of the notes in it (E275's shape)."""
    blocks = [
        {'S': 'H1', 'text': 'Notes', 'page': 2},
        {'S': 'P', 'lines': twos(1, 3), 'page': 2},
        {'S': 'P', 'lines': twos(4, 5), 'page': 2, 'in': 'd'},
        {'S': 'P', 'lines': twos(6, 8), 'page': 2},
    ]
    pdf, nl, ver = case(tmp_path, blocks, groups={'d': {'S': 'Div'}})
    assert (
        nl['notes'] == 8
        and [str(e.S) for e in els(doc(pdf)) if e.Pg.objgen == pdf.pages[1].obj.objgen] == ['/H1'] + ['/Note'] * 8
        and ver['note_lines']['problems'] == []
    )

    def bookmark(pdf):
        d = els(doc(pdf))[2]
        d.ID = pikepdf.String('list 4')
        with pdf.open_outline() as o:
            o.root.append(pikepdf.OutlineItem('Notes', 1))
        pdf.Root.Outlines.First.SE = d

    for name, mod, why in (
        ('id', setk(2, '/ID', 'list 4'), None),
        ('lang', setk(2, '/Lang', 'haw'), 'mixed_container'),
        ('se', bookmark, 'named_elsewhere'),
    ):
        (tmp_path / name).mkdir()
        pdf, nl, _ = case(
            tmp_path / name, blocks, groups={'d': {'S': 'Div'}}, mod=mod
        )  # an ID nothing names doesn't keep it
        assert (nl.get('refused') or {}).get('why') == why and len(tags(pdf)) == (0 if why else 8)


def test_a_tag_something_points_at_refuses_and_a_list_that_goes_on_after_the_notes_does_not(tmp_path):
    """The tags of the old lists and paragraphs go, so nothing that stays may name them. An auto-tagger's list on a later page
    often says it goes on from one of them (/ContinuedFrom, E009's shape): it stops saying so."""
    ls = twos(1, 8)
    blocks, groups = items(ls, [4, 9])
    D, S_ = pikepdf.Dictionary, pikepdf.String
    later, more = items([(72, 'Harbor plans'), (72, 'Garden plans')], [1], page=4, parent='m')
    blocks, groups = [{'S': 'H1', 'text': 'Notes', 'page': 2}] + blocks + later, {**groups, **more}

    def lists(pdf):
        return [e for e in els(doc(pdf)) if str(e.S) == '/L']

    def goes_on(pdf):
        a, b = lists(pdf)
        a.ID = S_('list 1')
        b.A = pikepdf.Array(
            [D(O=pikepdf.Name.List, ListNumbering=pikepdf.Name.Disc, ContinuedList=True, ContinuedFrom=S_('list 1'))]
        )

    def cell(pdf):
        a, b = lists(pdf)
        a.ID = S_('list 1')
        b.A = D(O=pikepdf.Name.Table, Headers=pikepdf.Array([S_('list 1')]))

    def ref(pdf):
        a, b = lists(pdf)
        b.Ref = pikepdf.Array([els(a)[1]])

    def dest(pdf):
        els(els(lists(pdf)[0])[0])[0].ID = S_('here')
        pdf.Root.OpenAction = D(
            S=pikepdf.Name.GoTo,
            D=pikepdf.Array([pdf.pages[1].obj, pikepdf.Name.Fit]),
            SD=pikepdf.Array([S_('here'), pikepdf.Name.Fit]),
        )

    for mod, why in ((goes_on, None), (cell, 'list_spoken_text'), (ref, 'named_elsewhere'), (dest, 'named_elsewhere')):
        d = tmp_path / mod.__name__
        d.mkdir()
        pdf, nl, _ = case(d, blocks, groups=groups, mod=mod)
        assert (nl.get('refused') or {}).get('why') == why and len(tags(pdf)) == (0 if why else 8), mod.__name__
        if not why:
            a = lists(pdf)[0].A[0]
            assert set(a.keys()) == {'/O', '/ListNumbering'}


def test_a_paragraph_a_bookmark_points_at_refuses(tmp_path):
    blocks = [{'S': 'H1', 'text': 'Notes', 'page': 2}, {'S': 'P', 'lines': twos(1, 8), 'page': 2}]

    def mod(pdf):
        with pdf.open_outline() as o:
            o.root.append(pikepdf.OutlineItem('Notes', 1))
        pdf.Root.Outlines.First.SE = els(doc(pdf))[1]

    pdf, nl, _ = case(tmp_path, blocks, mod=mod)
    assert nl['refused'] == {'why': 'named_elsewhere'} and not tags(pdf)


def test_one_container_for_each_page_keeps_the_notes_where_they_start(tmp_path):
    blocks = [
        {'S': 'H1', 'text': 'Notes', 'page': 2, 'in': 'a'},
        {'S': 'P', 'lines': twos(1, 5), 'page': 2, 'in': 'a'},
        {'S': 'P', 'lines': twos(6, 10), 'page': 3, 'in': 'b'},
    ]
    pdf, nl, _ = case(
        tmp_path, blocks, wo={'sections': {'notes_pages': [2, 3]}}, groups={'a': {'S': 'Art'}, 'b': {'S': 'Art'}}
    )
    assert nl['notes'] == 10 and [shape(e) for e in els(doc(pdf)) if str(e.S) == '/Art'] == [
        ('Art', ['H1'] + ['Note'] * 5),
        ('Art', ['Note'] * 5),
    ]


def test_page_containers_out_of_printed_order_refuse(tmp_path):
    """The container of notes 6 to 10 stands before that of notes 1 to 5: only moving a container would put them in order."""
    blocks = [
        {'S': 'H1', 'text': 'Notes', 'page': 2, 'in': 'a'},
        {'S': 'P', 'lines': twos(1, 5), 'page': 2, 'in': 'a'},
        {'S': 'P', 'lines': twos(6, 10), 'page': 2, 'in': 'b'},
    ]

    def swap(pdf):
        d = doc(pdf)
        a, b, *more = d.K
        d.K = pikepdf.Array([b, a, *more])

    pdf, nl, _ = case(tmp_path, blocks, groups={'a': {'S': 'Art'}, 'b': {'S': 'Art'}}, mod=swap)
    assert nl['refused'] == {'why': 'containers_out_of_order'} and not tags(pdf)


H1 = {'S': 'H1', 'text': 'Notes', 'page': 2}
R23 = {'sections': {'notes_pages': [2, 3]}}


def full(e, pdf):
    """A tag with everything in it: its type, language and attributes, and each kid, content by its page and number."""
    pn = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}

    def go(e, pg):
        pg = pn[e.Pg.objgen] if '/Pg' in e else pg
        ks = e.get('/K')
        ks = [] if ks is None else list(ks) if isinstance(ks, pikepdf.Array) else [ks]
        return (
            str(e.S),
            str(e.get('/Lang', '')),
            repr(e.get('/A')),
            [(pg, k) if isinstance(k, int) else go(k, pg) if '/S' in k else (pn[k.Pg.objgen], int(k.MCID)) for k in ks],
        )

    return go(e, None)


def on_and_off(tmp_path, blocks, was, **k):
    """The Document's tags beside the notes, in order, with the step on and off (was: what the old tags that held only notes say)."""
    (tmp_path / 'off').mkdir()
    on, nl, ver = case(tmp_path, blocks, **k)
    off, _, _ = case(tmp_path / 'off', blocks, env={'APPLY_NOTE_LINES': 'off'}, **k)
    assert ver['note_lines']['problems'] == []
    return (
        on,
        nl,
        [full(e, on) for e in els(doc(on)) if str(e.S) != '/Note'],
        [full(e, off) for e in els(doc(off)) if said(off, e) not in was],
    )


@pytest.mark.parametrize('where', ['table rows before', 'entries after', 'plain groups before', 'one list of each'])
def test_what_stands_beside_the_notes_in_too_wide_a_range_is_left_as_it_was(tmp_path, where):
    """196r F1: the AI's range began 13 pages before the notes, and the lists of table rows there were merged and put out of order."""
    rows = [(D, f'{1900 + i}   {i * 7}   {i * 13}') for i in range(8)]
    nts = {'S': 'P', 'lines': twos(1, 8), 'page': 3}
    was = [plain(twos(1, 8))]
    if where == 'table rows before':
        b, g = items(rows, [2, 4, 6], page=2, parent='t')
        blocks = b + [{**H1, 'page': 3}, nts]
    elif where == 'entries after':
        b, g = items(
            [(D, 'Harbor papers of the river'), (D, 'Garden papers of the stone'), (D, 'Winter papers of the road')],
            [1, 2],
            page=3,
            parent='t',
        )
        blocks = [H1, {**nts, 'page': 2}, {'S': 'H1', 'text': 'Bibliography', 'page': 3}] + b
    elif where == 'plain groups before':
        blocks, g = (
            [{'S': 'P', 'lines': [r], 'page': 2, 'in': f'd{i}'} for i, r in enumerate(rows)] + [{**H1, 'page': 3}, nts],
            {f'd{i}': {'S': 'Div'} for i in range(8)},
        )
    else:
        b, g = items(rows, [2, 4, 6], page=2, parent='t')
        b2, g2 = items(twos(1, 8), [5, 9], page=3, parent='n')
        blocks, g = b + [{**H1, 'page': 3}] + b2, {**g, **g2}
    pdf, nl, new, old = on_and_off(tmp_path, blocks, was, wo=R23, groups=g)
    assert (
        new == old
        and nl['notes'] == len(tags(pdf)) == 8
        and nl['reordered'] == 0
        and nl['lists_dissolved'] == (where == 'one list of each')
    )


def test_text_before_the_notes_keeps_its_own_order_and_a_subheading_among_them_takes_its_place(tmp_path):
    """Only what is printed from the first built note to the last is put in order."""
    blocks = [{'S': 'P', 'lines': [(D, f'{PROSE} {i}')], 'page': 2} for i in range(3)] + [
        {**H1, 'page': 3},
        {'S': 'P', 'lines': twos(1, 5), 'page': 3},
        {'S': 'H2', 'text': 'Chapter 2', 'page': 3},
        {'S': 'P', 'lines': twos(1, 5), 'page': 3},
    ]

    def mod(pdf):
        d = doc(pdf)
        ks = list(d.K)
        i = next(i for i, k in enumerate(ks) if k.S == '/H2')
        d.K = pikepdf.Array([ks[2], ks[0], ks[1], *ks[3:i], *ks[i + 1 :], ks[i]])

    pdf, nl, new, old = on_and_off(tmp_path, blocks, [plain(twos(1, 5))], wo=R23, mod=mod)
    h2 = next(x for x in old if x[0] == '/H2')
    old.remove(h2)  # the only one that moves, to where it is printed
    assert [x for x in new if x != h2] == old and h2 in new and nl['notes'] == 10 and nl['reordered'] > 0
    assert [str(e.S) for e in els(doc(pdf)) if e.Pg.objgen == pdf.pages[2].obj.objgen] == ['/H1'] + ['/Note'] * 5 + [
        '/H2'
    ] + ['/Note'] * 5


def test_text_printed_before_the_notes_but_tagged_among_them_goes_before_them_in_its_own_order(tmp_path):
    blocks = [
        {'S': 'P', 'lines': [(D, f'{PROSE} 0')], 'page': 2},
        {'S': 'H2', 'text': 'Table 1', 'page': 2},
        {'S': 'P', 'lines': [(D, f'{PROSE} 2')], 'page': 2},
        {**H1, 'page': 3},
        {'S': 'P', 'lines': twos(1, 5), 'page': 3},
        {'S': 'P', 'lines': twos(6, 10), 'page': 3},
    ]

    def mod(pdf):
        d = doc(pdf)
        ks = list(d.K)
        d.K = pikepdf.Array([ks[1], ks[3], ks[4], ks[2], ks[0], *ks[5:]])

    pdf, nl, _ = case(tmp_path, blocks, wo=R23, mod=mod)
    assert [said(pdf, e)[-1][-1] if str(e.S) == '/P' else str(e.S) for e in els(doc(pdf))][:14] == [
        '/H2',
        '/H1',
        '2',
        '0',
    ] + ['/Note'] * 10 and nl['notes'] == 10


@pytest.mark.parametrize(
    'shape_', ['containers swapped', 'a paragraph before the heading', 'only some of the page before the heading']
)
def test_a_later_page_tagged_before_the_first_note_is_listed_and_not_moved(tmp_path, shape_):
    """196r's re-check: notes 6 to 10 are read as text before the notes and stay paragraphs, and nothing said so. A page is read
    whole, so one paragraph of it tagged first is enough."""
    box = shape_ == 'containers swapped'
    blocks = [
        {**H1, **({'in': 'a'} if box else {})},
        {'S': 'P', 'lines': twos(1, 5), 'page': 2, **({'in': 'a'} if box else {})},
        {'S': 'P', 'lines': twos(6, 10), 'page': 3, **({'in': 'b'} if box else {})},
    ]
    if shape_.startswith('only some'):
        blocks.insert(2, {'S': 'P', 'lines': [(D, PROSE)], 'page': 3})

    def mod(pdf):
        d = doc(pdf)
        ks = list(d.K)
        k = 1 if box else 2
        d.K = pikepdf.Array([ks[k], *ks[:k], *ks[k + 1 :]])

    pdf, nl, new, old = on_and_off(
        tmp_path,
        blocks,
        [plain(twos(1, 5))],
        wo=R23,
        mod=mod,
        groups={'a': {'S': 'Art'}, 'b': {'S': 'Art'}} if box else None,
    )
    ver = json.loads(next(tmp_path.glob('*.verify.json')).read_text(encoding='utf-8'))
    assert (
        nl['notes'] == len(tags(pdf)) == 5
        and nl['tagged_early'] == [3] == ver['structure_rules']['notes_built']['tagged_early']
    )
    assert new[0] == old[0] and nl['reordered'] == 0


def test_earlier_pages_before_the_notes_are_not_listed_as_tagged_early(tmp_path):
    """E224's shape: the range begins with pages of other text, printed and tagged before the notes."""
    blocks = [{'S': 'P', 'lines': [(D, f'{PROSE} {i}')], 'page': 2} for i in range(3)] + [
        {**H1, 'page': 3},
        {'S': 'P', 'lines': twos(1, 8), 'page': 3},
    ]
    _, nl, ver = case(tmp_path, blocks, wo=R23)
    assert nl['notes'] == 8 and 'tagged_early' not in nl and 'tagged_early' not in ver['structure_rules']['notes_built']


CUT = (
    [(X, '6. See copper river and the old road that ran beside the')],
    [(D, 'harbor in the winter of the year, p. 62.')],
)
LAST = [
    {'S': 'P', 'lines': twos(1, 15) + [(X, '16. See copper river and the old road that ran beside the')], 'page': 2},
    {'S': 'P', 'lines': CUT[1], 'page': 3},
    {'S': 'P', 'lines': twos(17, 22), 'page': 3},
]  # note 16 ends on the page after the range


def says(*at):
    """Each (place from the Document down, language): that tag says the language."""

    def f(pdf):
        for path, v in at:
            e = doc(pdf)
            for i in path:
                e = els(e)[i]
            e.Lang = pikepdf.String(v)

    return f


@pytest.mark.parametrize('by', ['containers', 'paragraphs'])
def test_a_note_in_two_languages_is_left_for_a_person(tmp_path, by):
    """196r F2: the language may stand on the container of each page. The whole note would then be read in the first page's."""
    blocks = [
        {**H1, 'in': 'a'},
        {'S': 'P', 'lines': twos(1, 5) + CUT[0], 'page': 2, 'in': 'a'},
        {'S': 'P', 'lines': CUT[1] + twos(7, 20), 'page': 3, 'in': 'b'},
    ]
    at = {'containers': [((1,), 'en'), ((2,), 'ja')], 'paragraphs': [((1, 1), 'en'), ((2, 0), 'ja')]}[by]
    pdf, nl, ver = case(
        tmp_path,
        [{'S': 'P', 'text': 'Body', 'page': 1}] + blocks,
        wo=R23,
        groups={'a': {'S': 'Art'}, 'b': {'S': 'Art'}},
        mod=says(*at),
    )
    assert (
        nl['notes'] == 19
        and [(u['page'], u['starts'][:2]) for u in nl['unsure']] == [(2, '6.')]
        and ver['note_lines']['problems'] == []
    )
    a, b = els(doc(pdf))[1:3]
    ps = [next(e for e in els(x) if str(e.S) == '/P') for x in (a, b)]
    assert [said(pdf, p) for p in ps] == [plain(CUT[0]), plain(CUT[1])]  # each half in its own container
    assert [{str(e.get('/Lang', '')) for e in els(x) if str(e.S) in ('/P', '/Note')} for x in (a, b)] == (
        [{''}, {''}] if by == 'containers' else [{'en'}, {'ja'}]
    )


def test_the_last_note_is_left_when_the_page_after_the_range_is_in_another_language(tmp_path):
    blocks = [{**H1, 'in': 'a'}, {**LAST[0], 'in': 'a'}, {**LAST[1], 'in': 'b'}, {**LAST[2], 'in': 'b'}]
    k = dict(groups={'a': {'S': 'Art'}, 'b': {'S': 'Art'}}, mod=says(((1,), 'en'), ((2,), 'ja')))
    pdf, nl, ver = case(tmp_path, [{'S': 'P', 'text': 'Body', 'page': 1}] + blocks, env=NAMED, **k)
    assert (
        nl['notes'] == 15
        and [(u['page'], u.get('runs_on')) for u in nl['unsure']] == [(2, True)]
        and ver['note_lines']['problems'] == []
    )
    assert [said(pdf, e) for e in els(els(doc(pdf))[2])] == [plain(LAST[1]['lines']), plain(LAST[2]['lines'])]


def test_one_item_in_another_language_gives_it_to_its_own_note_only(tmp_path):
    blocks, groups = items(twos(1, 8), [4, 6])
    pdf, nl, _ = case(
        tmp_path, [{'S': 'P', 'text': 'Body', 'page': 1}, H1] + blocks, groups=groups, mod=says(((2, 1), 'haw'))
    )
    assert nl['notes'] == 8 and [str(e.get('/Lang', '')) for e in tags(pdf)] == ['', '', 'haw'] + [''] * 5


def test_a_run_that_holds_the_edge_of_two_notes_leaves_both(tmp_path):
    """One piece of marked content is never cut: the end of note 3 and the start of note 4 are drawn in it."""

    def one(pdf):
        p, pg = els(doc(pdf))[1], pdf.pages[1].obj
        a, b = int(p.K[5]), int(p.K[6])
        t = pg.Contents.read_bytes().decode('cp1252')
        i = t.index('EMC', t.index(f'<</MCID {a}>>'))
        tag = f'/Span <</MCID {b}>> BDC\n'
        j = t.index(tag)
        pg.Contents = pdf.make_stream((t[:i] + t[i + 4 : j] + t[j + len(tag) :]).encode('cp1252'))
        p.K = pikepdf.Array([k for k in p.K if int(k) != b])
        pdf.Root.StructTreeRoot.ParentTree.Nums[3][b] = None

    pdf, nl, ver = case(tmp_path, [H1, {'S': 'P', 'lines': twos(1, 20), 'page': 2}], mod=one)
    assert (
        nl['notes'] == 18
        and [u['starts'][:2] for u in nl['unsure']] == ['3.', '4.']
        and ver['note_lines']['problems'] == []
    )


def test_reading_past_the_range_stops_before_the_index(tmp_path):
    nts = [H1, {'S': 'P', 'lines': twos(1, 8), 'page': 2}]
    for at, to in ((None, 8), (4, 3)):
        (tmp_path / str(at)).mkdir()
        _, nl, _ = case(
            tmp_path / str(at), nts, wo={'sections': {'notes_pages': [2, 2], **({'index_from': at} if at else {})}}
        )
        assert (nl['notes'], nl['read_to']) == (8, to)


@pytest.mark.parametrize('index', [True, False])
def test_notes_drawn_inside_a_form_are_built_only_when_its_index_can_follow(tmp_path, index):
    def mod(pdf):
        if not index:
            del pdf.pages[1].obj.Resources.XObject.Fm0.StructParents

    pdf, nl, _ = case(tmp_path, [H1, {'S': 'P', 'lines': twos(1, 8), 'page': 2}], mod=mod, form=True)
    assert (nl.get('refused') or {}).get('why') == (None if index else 'stm_refusal') and len(tags(pdf)) == (
        8 if index else 0
    )


def test_the_notes_are_built_without_the_last_one_when_its_end_cannot_move(tmp_path):
    """A bookmark points at the paragraph after the range that ends the last note: only that note depends on it."""

    def mod(pdf):
        with pdf.open_outline() as o:
            o.root.append(pikepdf.OutlineItem('Here', 2))
        pdf.Root.Outlines.First.SE = els(doc(pdf))[2]

    pdf, nl, ver = case(tmp_path, [H1, *LAST], mod=mod)
    assert (
        nl['notes'] == 15
        and [(u['page'], u.get('runs_on')) for u in nl['unsure']] == [(2, True)]
        and ver['note_lines']['problems'] == []
    )
    assert pdf.Root.Outlines.First.SE.objgen in {e.objgen for e in els(doc(pdf))}


def test_the_missing_heading_is_told_from_the_one_that_is_there(tmp_path):
    """189r C5, in the result: on the notes' own page, or on the page before them."""
    nts = {'S': 'P', 'lines': twos(1, 8), 'page': 2}
    for name, first, headed in (
        ('none', {'S': 'P', 'text': 'Body', 'page': 1}, False),
        ('before', {**H1, 'page': 1}, True),
        ('on', H1, True),
    ):
        (tmp_path / name).mkdir()
        _, nl, ver = case(tmp_path / name, [first, nts])
        assert (nl['notes'], nl['headed'], ver['structure_rules']['notes_built']['headed']) == (8, headed, headed)


def test_verify_counts_the_numbered_lines_a_second_time(tmp_path):
    """189r C4: a count that doesn't use the reader's run of numbers. Two such lines in a note are no reason, three are."""
    for n in (2, 3):
        ls = twos(1, 3) + [(24, f'{i}. the {W[i]} of the {W[i + 3]};') for i in range(1, n + 1)] + twos(4, 8)
        (tmp_path / str(n)).mkdir()
        _, nl, ver = case(tmp_path / str(n), [H1, {'S': 'P', 'lines': ls, 'page': 2}])
        assert nl['notes'] == 8 and [p['why'] for p in ver['note_lines']['problems']] == [
            '3 more lines open with a number than notes start on the page'
        ] * (n == 3)


@pytest.mark.parametrize('role,env', [('', None), ('intake', {'APPLY_NOTE_LINES': 'off'})])
def test_a_publishers_pdf_and_the_switch_leave_everything_as_it_was(tmp_path, role, env):
    blocks = [{'S': 'H1', 'text': 'Notes', 'page': 2}, {'S': 'P', 'lines': twos(1, 8), 'page': 2}]
    pdf, nl, ver = case(tmp_path, blocks, role=role, env=env)
    assert (
        nl == ({'off': True} if env else None)
        and not tags(pdf)
        and 'note_lines' not in ver
        and 'notes_built' not in ver['structure_rules']
    )


def test_numbered_lists_outside_the_range_and_note_tags_already_there_are_left(tmp_path):
    blocks, groups = items(twos(1, 8), [4, 9], page=4)
    pdf, nl, _ = case(
        tmp_path,
        blocks + [{'S': 'H1', 'text': 'Notes', 'page': 2}, {'S': 'P', 'lines': twos(1, 8), 'page': 2}],
        groups=groups,
    )
    assert nl['notes'] == 8 and len(tags(pdf, 'LI')) == 3
    (tmp_path / 'b').mkdir()
    pdf, nl, _ = case(
        tmp_path / 'b', [{'S': 'H1', 'text': 'Notes', 'page': 2}, {'S': 'Note', 'lines': twos(1, 8), 'page': 2}]
    )
    assert nl['refused'] == {'why': 'has_note_tags'} and len(tags(pdf)) == 1


def test_verify_finds_a_split_note_two_in_one_tag_and_a_missing_one(tmp_path):
    """189r C4: verify.py reads the finished PDF again, and doesn't take apply.py's word for it."""
    pdf, nl, _ = case(tmp_path, [{'S': 'H1', 'text': 'Notes', 'page': 2}, {'S': 'P', 'lines': twos(1, 8), 'page': 2}])
    pdf.close()
    src, good = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf')

    def again(name, change):
        out = str(tmp_path / f'{name}.pdf')
        with pikepdf.open(good) as p:
            change(p, tags(p))
            p.save(out)
        with open(good + '.log.json') as a, open(out + '.log.json', 'w') as b:
            b.write(a.read())
        run('verify.py', src, out, '--role=intake')
        return ' | '.join(x['why'] for x in json.load(open(out + '.verify.json'))['note_lines']['problems'])

    def split(p, ns):
        k = ns[2].K[1]
        ns[2].K = pikepdf.Array([ns[2].K[0]])
        ns[3].K = pikepdf.Array([k, *ns[3].K])

    def two_in_one(p, ns):
        for k in list(ns[3].K):
            ns[2].K.append(k)
        ns[3].K = pikepdf.Array()
        d = doc(p)
        d.K = pikepdf.Array([k for k in d.K if k.objgen != ns[3].objgen])

    def missing(p, ns):
        ns[4].S = pikepdf.Name.P

    assert 'a printed note split over two tags' in again('split', split)
    assert 'it holds two printed notes' in again('two', two_in_one)
    assert 'a printed note in no Note that the build did not record' in again('missing', missing)


def test_built_notes_stay_in_the_reading_order_check(tmp_path):
    """Notes are left out of that check, since most stand where they are referred to. Built ones stand where they are printed."""
    pdf, _, ver = case(tmp_path, [{'S': 'H1', 'text': 'Notes', 'page': 2}, {'S': 'P', 'lines': twos(1, 8), 'page': 2}])
    pdf.close()
    out = str(tmp_path / 'turned.pdf')
    with pikepdf.open(str(tmp_path / 'out.pdf')) as p:
        d = doc(p)
        ks = list(d.K)
        at = [i for i, k in enumerate(ks) if str(k.S) == '/Note']
        for i, j in zip(at, at[::-1]):
            d.K[i] = ks[j]
        p.save(out)
    with open(str(tmp_path / 'out.pdf.log.json')) as a, open(out + '.log.json', 'w') as b:
        b.write(a.read())
    run('verify.py', str(tmp_path / 'b.pdf'), out, '--role=intake')
    new = json.load(open(out + '.verify.json'))
    assert [[f['page'] for f in v['wcag']['reading_order']['flagged']] for v in (ver, new)] == [[], [2]]


# ------------------------------------------------------------------ the counted row, the AI's own item, and review.md
def cite(p):
    return f'PDF {p}'


def cite_range(a, b):
    return cite(a) if a == b else f'PDF {a}–{b}'


def nb(**k):
    return {
        'notes_built': {
            'pages': [20, 24],
            'notes': 90,
            'tag_pages': [20, 21, 24],
            'headed': True,
            'left': [],
            'problems': 0,
            'problem_pages': [],
            **k,
        }
    }


def counted(found, **k):
    return [
        r
        for r in SR.rows({'heads': [], 'unreachable': [], **found}, [], [], cite, cite_range, **k)[0]
        if r['structure_rule'] in ('notes_built', 'starred')
    ]


def test_a_section_built_whole_is_not_counted_and_what_is_left_is_one_item():
    assert counted(nb()) == []
    (r,) = counted(
        nb(
            headed=False,
            left=[21, 21],
            problems=1,
            problem_pages=[22],
            after={'notes': 44, 'pages': [25, 30], 'more': True},
        )
    )
    assert r['what'] == 'Endnotes built from their printed lines: 90 on PDF 20–24' and r['pages'] == [
        20,
        21,
        22,
        25,
        26,
        27,
        28,
        29,
        30,
    ]
    assert (
        'no "Notes" heading was found where they begin' in r['why']
        and '2 notes were left as ordinary text on PDF 21' in r['why']
    )
    assert (
        'at least 44 more numbered notes follow on PDF 25–30' in r['why']
        and topics.for_exec(r['what']) == 'Tags and Structure'
    )
    assert (
        counted({**nb(after={'notes': 9, 'pages': [25, 25]}), 'notes': [25]}) == []
    )  # "Structure to check" names that page already
    (r,) = counted(nb(tagged_early=[22, 23]))
    assert r['pages'] == [22, 23]
    assert (
        'comes before the first note in the tag order, although it is printed after it, and any notes on those pages were not tagged'
        in r['why']
    )


def test_the_pages_named_are_where_the_notes_stand_not_the_whole_range_the_ai_gave():
    late = nb(pages=[10, 24], tag_pages=[20, 21, 24], headed=False)
    (r,) = counted(late)
    assert r['what'].endswith('90 on PDF 20–24') and r['pages'] == [20]
    ds = [
        {'what': 'Endnotes are tagged as lists', 'pages': [22]},
        {'what': 'Notes under the tables are tagged as lists', 'pages': [12]},
    ]
    assert SR.notes_said(late, ds) == [0] and 'notes on PDF 20–24,' in SR.page_notes(late, ds)[0]
    assert SR.notes_on({'pages': [10, 24], 'tag_pages': []}) == list(range(10, 25))


def test_the_ai_item_about_the_same_notes_says_what_was_done_and_still_counts():
    ds = [
        {'what': 'Endnotes on PDF 20-24 are tagged as lists', 'pages': [20, 24], 'topic': 'Tables and Lists'},
        {'what': 'Endnotes on PDF 60 are tagged as lists', 'pages': [60, 60], 'topic': 'Tables and Lists'},
        {'what': 'Misread words in the notes list', 'pages': [20, 24], 'topic': 'OCR and Text'},
    ]
    assert SR.notes_said(nb(), ds) == [0] and SR.notes_said({}, ds) == []
    assert SR.page_notes(nb(), ds)[0].endswith(
        'The pipeline has since tagged 90 notes on PDF 20–24, built from the printed lines.'
    )
    assert SR.answered(nb(), ds) == set()


def test_every_reason_has_words():
    """Each reason read_notes() and fix_note_lines() can give is said in review.md in plain words."""
    import ast
    import pipesrc

    def plain(code):  # every call on one line, whatever the layout
        return ast.unparse(ast.parse(code))

    step = plain(pipesrc.between('NL_STEP', '_nl_write', 'apply.py'))
    lists = plain(pipesrc.between('_bm_lists', '_bm_lists', 'apply.py'))
    lib = pipesrc.MODULES['lib/notelines.py']
    lib = plain(lib[lib.index('def read_notes') :])
    codes = (
        set(re.findall(r"refuse\('(\w+)'", step))
        | set(re.findall(r"'why': '(\w+)'", step))
        | set(re.findall(r"none\('(\w+)'\)", lib))
        | set(re.findall(r"'(list_\w+)'", lists))
        | {'few_notes', 'numbers_not_read', 'starts_inside_text', 'other_text_between'}
    )
    assert not codes - set(N.SAID) and not [w for w in N.SAID.values() if '_' in w or w.endswith('.')]
    # every other reason is found above: these four are picked in an if/else first
    assert set(N.SAID) - codes == {'not_from_one', 'runs_into_range', 'table_inside', 'two_counts'}


def test_review_md_names_what_was_built_what_was_left_and_what_the_check_found(tmp_path):
    from test_band_whole_lines import report

    log = {
        'note_lines': {
            'pages': [1, 1],
            'notes': 9,
            'headed': False,
            'unsure': [{'page': 1, 'starts': '7. See the river'}],
            'after': {'notes': 6, 'pages': [2, 2]},
            'tagged_early': [2],
        }
    }
    md, rec = report(tmp_path, [], log)
    assert (
        'Endnotes Read from Their Printed Lines (9 built)' in md
        and '- PDF 1: 9 notes built. No "Notes" heading was found' in md
    )
    assert (
        ': "7. See the river"' in md
        and '- PDF 2: 6 more numbered notes follow after the pages the AI named' in md
        and rec['apply']['note_lines'] == log['note_lines']
    )
    assert (
        '- PDF 2: text on this page comes before the first note in the tag order, although it is printed after it. Any notes on the page were not tagged'
        in md
    )
    (tmp_path / 'n').mkdir()
    md, _ = report(tmp_path / 'n', [], {'note_lines': {'pages': [1, 1], 'notes': 0, 'refused': {'why': 'spoken_text'}}})
    assert (
        'no note tags were made' in md
        and '- PDF 1: left as they were, because a tag there has spoken text or alt text' in md
    )
