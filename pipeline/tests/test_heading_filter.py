"""test_heading_filter.py (#227): which of a very long list of heading-like lines the digest shows. Titles that look odd are kept, captions, running
heads and the like go last, free places are filled, a shorter book's digest has nothing new, and every line left out keeps its reason. Synthetic.

    python -m pytest tests/test_heading_filter.py -q
"""

import json, os, subprocess, sys
import pikepdf, pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import auditrows, headfilter as H, workorder_check  # noqa: E402
from review import core  # noqa: E402
from test_figure_requests_run import decide  # noqa: E402
from test_review_group_approval import run_api  # noqa: E402

BEFORE = ('P', 'a long paragraph before this line that has more than forty-five signs')
AFTER = ('P', 'then the text goes on')


def line(text, page=50, size=14, bold=0.0, top=300, **more):
    """A line alone on its line, in a book of 300 pages with body text of size 10."""
    return {
        'obj': f'{text} {page} {top}',
        'page': page,
        'text': text,
        'size': size,
        'bold': bold,
        'box': [60, top, 260, top + 12],
        'vis': [0, 0, 432, 648],
        'left': None,
        'right': None,
        'above': 8,
        'below': 8,
        'prev': None,
        'next': None,
        **more,
    }


def why(*lines, contents=(), pages=300):
    found = H.unlikely(list(lines), pages, 10, contents)
    return [found.get(x['obj']) for x in lines]


def column(texts, **more):
    return [line(t, top=80 + 60 * i, **more) for i, t in enumerate(texts)]


def tops(texts, **more):
    return [line(t, page=20 + 30 * i, top=50, **more) for i, t in enumerate(texts)]


KEPT = {
    'numbered lessons at the page top': tops([f'Lesson {n}' for n in range(1, 6)]),
    'small numbered chapters at the page top': tops(['CHAPTER I', 'CHAPTER II', 'CHAPTER III'], size=8, bold=1.0),
    'the same chapter line on three pages': tops(['Chapter 4'] * 3, size=11),
    'a chapter with its title, another on each page': tops(
        ['Unit 1 Review', 'Unit 2 Review', 'Unit 3 Review'], size=11, bold=1.0
    ),
    'a number in words after a paragraph': [
        line('chapter twenty-one', size=11, prev=BEFORE),
        line("o^s' chapter two", page=70, size=12, bold=1.0, prev=BEFORE),
    ],
    'a part on a page read as contents': [line('PART TWO', size=10, bold=1.0)],
    'one large title on four pages': tops(['Notes'] * 4, size=13),
    'days at the page top': tops([f'Day {n}' for n in range(1, 6)]),
    'Greek': column(['Ἡ Πολιτεία', 'Οἱ Νόμοι', 'Φαίδων', 'Κρίτων', 'Τίμαιος']),
    'Cyrillic': column(['Глава первая', 'Глава вторая', 'Остров', 'Море', 'Дорога домой']),
    'Hindi': column(['पहला अध्याय', 'दूसरा अध्याय', 'नदी', 'पहाड़', 'गाँव']),
    'Thai': column(['บทที่หนึ่ง', 'บทที่สอง', 'แม่น้ำ', 'ภูเขา', 'หมู่บ้าน']),
    'Arabic': column(['الفصل الأول', 'الفصل الثاني', 'النهر', 'الجبل', 'القرية']),
    'Khmer': column(['ជំពូកទី១', 'ជំពូកទី២', 'ទន្លេ', 'ភ្នំ', 'ភូមិ']),
    'Vietnamese': column(['Lớp học', 'Sông', 'Phố', 'Chợ', 'Rừng']),
    'letters of an index': [line(x, page=280, top=80 + 70 * i, left=40, right=6) for i, x in enumerate('ABCDEF')],
    'large and bold years': [
        line('1945'),
        line('1868–1912', page=60),
        line('1941 to 1945', page=65),
        line('1950s', page=70, size=10, bold=1.0),
    ],
    'five years on a page': column([str(y) for y in range(1941, 1946)], bold=1.0),
    'letter-spaced words': column(['P R E F A C E', 'N O T E S', 'T H E R I V E R', 'I N D E X', 'p r e f a c e']),
}


@pytest.mark.parametrize('name', KEPT)
def test_titles_that_look_odd_are_kept(name):
    assert why(*KEPT[name], contents=[50] if 'contents' in name else ()) == [None] * len(KEPT[name])


DROPPED = {
    'caption': [line('Figure 12. The harbor')],
    'contents': [line('Part I The Harbor', size=10, bold=1.0)],
    'page_number': [line('12', size=11, top=50)],
    'running_head': tops([f'The Harbor {p}' for p in (20, 50, 80)])
    + tops(['The River'] * 3, size=11)
    + [line('Unit 1 Review', page=p, size=11, top=58) for p in (6, 7, 8)],
    'no_words': column(['M F M F', 'A B C D E', '12 cm', '• * –', 'c u c u c c u u'])
    + [line('1500', page=90, size=7, bold=1.0)],
    'index': [line('harbor, 12, 45', page=290, size=12)],
    'outside': [line('Chapter 3', top=700)],
    'sentence': [
        line('and the harbor was closed', size=11, prev=BEFORE),
        line('The boats came back to the harbor and the people', page=60, size=11, next=AFTER),
        line('The mills closed one by one and no work was left.', page=61, size=11),
    ],
}


@pytest.mark.parametrize('reason', DROPPED)
def test_lines_that_are_no_headings_go_last(reason):
    assert (
        why(*DROPPED[reason], contents=[50] if reason == 'contents' else ()) == [reason] * len(DROPPED[reason])
        and reason in H.REASONS
    )


def test_the_same_large_number_with_the_pages_is_a_page_number():
    assert why(*(line(str(p - 14), page=p, size=16, top=560) for p in (20, 21, 22))) == ['page_number'] * 3
    assert (
        why(*(line(str(n), page=p, size=16, top=60) for n, p in ((1, 20), (2, 44), (3, 90)))) == [None] * 3
    )  # chapter numbers


def items(n, size, prefix, bold=0.0):
    return [{'obj': f'{prefix}{i}', 'page': i + 1, 'size': size, 'bold': bold} for i in range(n)]


def test_free_places_go_to_the_largest_and_boldest():
    likely, small, bold, large = items(150, 12, 'h'), items(60, 12, 's'), items(30, 12, 'b', 1.0), items(5, 20, 'l')
    lines = sorted(likely + small + bold + large, key=lambda x: x['page'])
    shown = H.choose(lines, {x['obj']: 'caption' for x in small + bold + large}, 200)
    got = {x['obj'] for x in shown}
    assert len(shown) == 200 and shown == [x for x in lines if x['obj'] in got]
    assert {x['obj'] for x in likely + large + bold} <= got and {x['obj'] for x in small[:15]} <= got


def test_more_likely_headings_than_places_are_chosen_as_before():
    lines = items(300, 12, 'h') + items(80, 30, 'c')
    lines[250]['size'] = 18
    dropped = {x['obj']: 'caption' for x in lines[300:]}
    shown = {x['obj'] for x in H.choose(lines, dropped, 200)}
    assert len(shown) == 200 and not shown & set(dropped) and {'h0', 'h99', 'h250', 'h299'} <= shown
    assert H.choose(lines[:200], dropped, 200) is not None and H.choose(lines[:200], dropped, 200) == lines[:200]


def test_place_reads_the_space_around_a_line():
    c = lambda x, top, w=5: {'x0': x, 'x1': x + w, 'top': top, 'bottom': top + 10, 'text': 'a'}
    p = H.place(
        [c(100, 200), c(105, 200)], [c(100, 180), c(102, 230), c(80, 201), c(140, 199), c(300, 100)], (0, 0, 432, 648)
    )
    assert p == {
        'box': [100, 200, 110, 210],
        'vis': [0, 0, 432, 648],
        'above': 10,
        'below': 20,
        'left': 15,
        'right': 30,
    }
    assert H.place([c(100, 200)], [], (0, 0, 432, 648))['above'] is None


# ---- the audit of a made-up book: 14 pages, a lesson at the top of each, captions down the page
def book(path, captions, extra=()):
    pdf = pikepdf.new()
    N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
    font = pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding))
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root, K=A([])))
    root.K = doc
    nums = []
    for n in range(14):
        lines = [(f'Lesson {n + 1}', 14, 40)] + [
            ('The people of the valley moved their houses to the hill after the flood came', 10, 90 + 12 * i)
            for i in range(6)
        ]
        lines += [(f'Figure {n + 1}.{i} Harbor', 12, 190 + 20 * i) for i in range(captions)] + [
            (t, s, 175) for p, t, s in extra if p == n + 1
        ]
        page = pdf.add_blank_page(page_size=(432, 648))
        page.obj.Resources = D(Font=D(F1=font))
        page.obj.StructParents = n
        row = A([])
        out = ''
        for i, (t, s, top) in enumerate(lines):
            e = pdf.make_indirect(D(Type=N.StructElem, S=N.P, P=doc, Pg=page.obj, K=A([i])))
            doc.K.append(e)
            row.append(e)
            out += f'/P <</MCID {i}>> BDC BT /F1 {s} Tf 40 {648 - top - s} Td ({t}) Tj ET EMC\n'
        page.obj.Contents = pikepdf.Stream(pdf, out.encode('latin-1'))
        nums += [n, pdf.make_indirect(row)]
    root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    return path


def audited(tmp_path, *args):
    r = subprocess.run(
        [sys.executable, 'audit.py', str(book(tmp_path / 'book.pdf', *args)), str(tmp_path / 'audit')],
        cwd=HERE,
        capture_output=True,
        text=True,
        env={**os.environ, 'VERAPDF': 'off'},
    )
    assert r.returncode == 0, r.stderr[-2000:]
    return [json.load(open(tmp_path / 'audit' / f, encoding='utf-8')) for f in ('digest.json', 'fulltext.json')]


def test_a_long_books_digest(tmp_path):
    dg, full = audited(tmp_path, 20, [(9, 'The River', 11.5)])
    shown = dg['heading_candidates']
    texts = [x['text'] for x in shown]
    assert len(shown) == 200 and {f'Lesson {n}' for n in range(1, 15)} | {'The River'} <= set(
        texts
    )  # 295 lines: 280 captions
    assert dg['left_out']['heading_candidates'] | {'pages_not_shown': 0} == {
        'total': 295,
        'shown': 200,
        'pages_not_shown': 0,
        'unlikely': {'caption': 95},
    }
    assert 'unlikely counts them by kind' in dg['left_out_format']
    assert [x['why'] for x in full['heading_candidates_unlikely_shown']] == ['caption'] * 185
    gone = dg['not_shown_lines']
    assert [x['obj'] for x in gone] == dg['not_shown_objects']['heading_candidates'] and len(gone) == 95
    assert all(x['unlikely'] == 'caption' and x['page'] and x['text'].startswith('Figure ') for x in gone)
    # an answer from an earlier digest may still name such a line: its check passes, and its card has the page and the words
    wo = {'retype': [{'obj': gone[0]['obj'], 'type': 'H2', 'confidence': 'high'}]}
    refused = lambda o: workorder_check.check(
        {'retype': [{'obj': o, 'type': 'H2', 'confidence': 'high'}]}, dg, set(), set()
    )
    assert not refused(gone[0]['obj']) and refused('99999 0')
    card = next(x for x in core.build_items(wo, dg) if x['id'] == f'retype:{gone[0]["obj"]}')
    assert (card['page'], card['label']) == (gone[0]['page'], gone[0]['text'])

    # the lines left out stay in the digest file, for a person: the AI's request is the same with and without them
    def asked(name):
        r = decide(tmp_path / 'audit', tmp_path / name, '--dry-run')
        assert r.returncode == 0, r.stdout + r.stderr
        return json.load(open(tmp_path / name / 'run.json', encoding='utf-8'))['user_sha256']

    first = asked('one')
    (tmp_path / 'audit' / 'digest.json').write_text(
        json.dumps({k: v for k, v in dg.items() if k != 'not_shown_lines'}, ensure_ascii=False), encoding='utf-8'
    )
    assert asked('two') == first
    row = next(
        f for f in auditrows.findings(dg, {}, {}, lambda ps: f'{len(ps)} pages', full) if f['name'] == auditrows.LISTS
    )
    assert (
        row['lines'][0][0].startswith('295 lines that look like headings, 200 sent to the AI. The other 95 are on ')
        and row['detail'] == '95 lines not sent to the AI: the automated checks take them for no headings'
    )
    assert (
        row['title'] == 'Lines not sent to the AI'
        and 'take these lines for no headings: 95 are captions. They keep' in row['intro']
    )
    again = next(
        f
        for f in auditrows.findings(dg, {}, {}, lambda ps: f'{len(ps)} pages', full, run={'answer_saved': True})
        if f['name'] == auditrows.LISTS
    )
    assert (
        again['detail'] == '95 lines left out by the current checks, which take them for no headings'
        and 'an answer that was saved earlier' in again['intro']
        and '200' not in again['lines'][0][0]
    )


def test_a_shorter_books_digest_has_nothing_new(tmp_path):
    dg, full = audited(tmp_path, 13)  # 196 lines, 182 of them captions
    assert len(dg['heading_candidates']) == 196 and not {
        'left_out',
        'left_out_format',
        'not_shown_lines',
        'not_shown_objects',
    } & set(dg)
    assert 'heading_candidates_unlikely_shown' not in full


def test_the_report_tells_likely_headings_from_the_others():
    dg = {
        'left_out': {
            'heading_candidates': {
                'total': 500,
                'shown': 200,
                'pages_not_shown': [[4, 60]],
                'unlikely': {'caption': 250, 'running_head': 1, 'index': 40},
            }
        },
        'not_shown_lines': [
            {'obj': '1 0', 'page': 9},
            {'obj': '2 0', 'page': 4, 'unlikely': 'caption'},
            {'obj': '3 0', 'page': 31},
        ],
    }
    row = auditrows.findings(dg, {}, {}, lambda ps: ', '.join(f'PDF {p}' for p in ps) if len(ps) < 9 else 'many pages')[
        0
    ]
    assert row['lines'][0][0] == (
        '500 lines that look like headings, 200 shown to the AI. The AI was not shown the other 300, on many pages. Of these, 291 are most likely '
        'not headings (250 captions, 40 index entries and 1 running head). Check the other 9 first, on PDF 9, PDF 31'
    )


def test_the_reasons_are_a_sentence_about_the_lines():
    assert (
        H.they({'caption': 5, 'no_words': 320, 'page_number': 1, 'index': 0})
        == '320 have no whole words, 5 are captions and 1 is a page number'
    )
    assert H.they({'outside': 1}) == '1 stands outside the visible page' and H.they({}) == ''


def test_a_saved_answers_heading_not_shown_now_is_still_made_and_reported(tmp_path):
    gone = audited(tmp_path, 20)[0]['not_shown_lines'][0]
    order = {'document': {'lang': 'en', 'title': 'Synthetic test'}, 'retype': [{'obj': gone['obj'], 'type': 'H2'}]}
    (tmp_path / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'm',
                'choices': [{'message': {'content': json.dumps(order)}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3},
            }
        )
    )
    R = tmp_path / 'run'
    run_api(tmp_path, R, LANG_TAGS='off', KEEP='1')
    (line,) = [
        x for x in (R / 'review.md').read_text().splitlines() if x.startswith('| ') and x.endswith(' | P | H2 |')
    ]
    assert line == f'| PDF {gone["page"]} | {gone["text"]} | P | H2 |'


# ---- 282r: lines the first version put last, page numbers beside changing words, and what a person is told
KEPT_TOO = {
    'an amount near the end of the book': [line('Planting, 1,000 ml Procedure', page=290, size=12)],
    'a large title that ends with a number': [line('Harbor, 12', page=290, size=14)],
    'a short bold title in lowercase': [line('hula kahiko', size=12, bold=1.0, prev=BEFORE)],
    'years after a caption word': [line('Photographs 1890–1920'), line('Tables 1950–1960', page=60)],
    'a numbered title before a sentence': [
        line('1.2 Why the people of the valley left their old houses', size=11, next=AFTER)
    ],
    'a number at the same place on two pages': [
        line(f'{n} Banana', page=p, size=11, top=77) for n, p in ((1, 21), (2, 22))
    ],
    'large numbered titles, one on each page': [
        line(f'{n} {t}', page=20 + n, size=14, top=77) for n, t in enumerate(('Banana', 'Mango', 'Taro', 'Yam'), 1)
    ],
    'numbered chapters in step with the pages': [
        line(f'Chapter {n}', page=20 + n, size=11, top=77) for n in range(1, 5)
    ],
}


@pytest.mark.parametrize('name', KEPT_TOO)
def test_more_titles_that_look_odd_are_kept(name):
    assert why(*KEPT_TOO[name]) == [None] * len(KEPT_TOO[name])


def test_a_page_number_beside_changing_words_is_a_running_head():
    heads = [
        line(t, page=p, size=11, top=77) for t, p in (('Name One 21', 30), ('22 Name Two', 31), ('Name Three 40', 49))
    ]  # just below the 75 points
    assert why(*heads) == ['running_head'] * 3 and why(*heads[:2]) == [None] * 2
    assert why(*heads[:2], line('Name Three 40', page=49, size=11, top=100)) == [None] * 3  # not at the same height


def test_the_report_names_only_the_pages_the_lines_stand_on():
    gone = [{'obj': f'{p} 0', 'page': p, 'unlikely': 'caption'} for p in (4, 60)]
    dg = {
        'left_out': {
            'heading_candidates': {'total': 202, 'shown': 200, 'pages_not_shown': [[4, 60]], 'unlikely': {'caption': 2}}
        },
        'not_shown_lines': gone,
    }
    row = auditrows.findings(dg, {}, {}, lambda ps: ', '.join(f'PDF {p}' for p in ps))[0]
    assert row['lines'][0][1] == [4, 60] and row['lines'][0][0].endswith('The other 2 are on PDF 4, PDF 60')


def test_a_line_not_shown_now_has_its_reason_on_the_card_and_counts_for_the_levels():
    dg = {
        'source': {'pages': 9},
        'styles': [],
        'elements': [],
        'figures': [],
        'headings': [
            {'obj': '1 0', 'page': 1, 'style': 'H1', 'level': 'H1', 'text': 'The Valley'},
            {'obj': '3 0', 'page': 5, 'style': 'H3', 'level': 'H3', 'text': 'The Flood'},
        ],
        'not_shown_lines': [{'obj': '2 0', 'page': 3, 'style': 'P', 'text': 'Planting', 'unlikely': 'index'}],
    }
    wo = lambda t: {'retype': [{'obj': '2 0', 'type': t}]}
    notes = lambda t: core.build_items(wo(t), dg)[0]['context'].get('notes')
    assert notes('H2') == [
        'This looks like an index entry, so it may not be a heading. Compare it with the page.'
    ] and not notes('P')
    skips = lambda t: [g for g in core.gaps(wo(t), dg) if g['id'] == 'heading_skips']
    assert skips('P') and not skips('H2')
