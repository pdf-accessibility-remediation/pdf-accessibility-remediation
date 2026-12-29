"""#227: a hidden line that is neither a running head nor a page number is named, with its page (lib/oddlines.py), and a person can keep it
readable without losing the rule. Made-up pages, no book content.

    python -m pytest tests/test_oddlines.py -q
"""

import os, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import keeplines, oddlines, topics  # noqa: E402
from review import core  # noqa: E402
from test_band_rules import HEAD, apply, artifacts  # noqa: E402
from test_rule_lists import NUM, made  # noqa: E402

EVERY = [2, 11]
TOWN = dict(HEAD, regex=r'(?i:the old town)( \d+)?', pages=EVERY)


def numbers(**other):
    return [other.get(f'p{p}', str(20 + p)) for p in range(1, 13)]


def odd(log):
    return [(x['page'], x['text'], x['why']) for x in log.get('hidden_odd') or []]


def tags(out, page):
    with pikepdf.open(out) as p:
        found, todo = [], [p.Root.StructTreeRoot]
        while todo:
            e = todo.pop()
            k = e.get('/K')
            here = [c for c in (k if isinstance(k, pikepdf.Array) else [k])]
            if '/Pg' in e and e.Pg.objgen == p.pages[page - 1].objgen:
                found += [(str(e.S)[1:], int(c)) for c in here if isinstance(c, int)]
            todo += [c for c in here if isinstance(c, pikepdf.Dictionary) and '/S' in c]
        return dict((c, t) for t, c in found)


@pytest.mark.parametrize('band,y', [('top', 760), ('bottom', 30)])
@pytest.mark.parametrize('text', ['12', '1946', '3'])
def test_a_number_that_does_not_belong_to_its_page_is_named(tmp_path, monkeypatch, band, y, text):
    src = made(tmp_path, numbers(p6=text), y)
    log, out = apply(tmp_path, src, [dict(NUM, regex=r'\d+', band=band, pages=EVERY)], monkeypatch)
    assert odd(log) == [(6, text, 'number')] and artifacts(out, 6) == 1 and log['hidden_odd'][0]['rule'] == 1
    (d,) = [
        d
        for d in log['deferred']
        if d['what'].startswith("Lines hidden by the AI's rules that may be part of the text: ")
    ]
    assert (
        d['what'] == oddlines.LISTED + '1 line on 1 page'
        and d['why'].startswith(f'PDF 6 "{text}". It was hidden as ')
        and d['pages'] == [6]
    )
    assert topics.for_exec(d['what'], strict=True) == 'Page Furniture'
    assert (
        topics.for_exec('Hidden lines that may be part of the text: 1 line on 1 page', strict=True) == 'Page Furniture'
    )  # older records


@pytest.mark.parametrize('read', ['26', '2G', '2 6', 'z6'])
def test_page_numbers_and_what_ocr_made_of_them_are_not_named(tmp_path, monkeypatch, read):
    src = made(tmp_path, numbers(p6=read))
    log, out = apply(tmp_path, src, [dict(NUM, regex=r'[\dGz ]+', band='bottom', pages=EVERY)], monkeypatch)
    assert artifacts(out, 6) == 1 and (read == '2G' or odd(log) == [])


def test_a_figure_the_books_ocr_reads_wrong_elsewhere_too_is_no_stranger():
    line = lambda p, t: {
        'page': p,
        'text': t,
        'at': 40,
        'letters': t,
        'size': 9,
        'capitals': None,
        'edge': 'bottom',
        'rule': 1,
        'numbers': [{'end': True, 'kind': 'arabic', 'value': int(t), 'off': ('arabic', int(t) - p)}],
    }
    for elsewhere, named in (
        ({130: '129', 180: '179'}, [35]),
        ({130: '129'}, [30, 35]),
        ({}, [30, 35]),
    ):  # 120 and 170, their 0 read as 9
        read = {
            **{p: str(p - 10) for p in range(11, 200)},
            30: '29',
            35: '65',
            **elsewhere,
        }  # 20 with the same slip; 25 with another
        assert [x['page'] for x, _w in oddlines.strangers([line(p, t) for p, t in read.items()], [], {})] == named


@pytest.mark.parametrize('text,named', [('Chapter 6', [30]), ('A Head Printed Once', [])])
def test_a_chapter_label_among_heads_without_numbers_is_named(text, named):
    def line(p, t):
        n = [{'end': True, 'kind': 'arabic', 'value': 6, 'off': ('arabic', 6 - p)}] if t.endswith('6') else []
        return {
            'page': p,
            'text': t,
            'at': 40,
            'letters': t.replace(' ', '').lower(),
            'size': 9,
            'capitals': 'some',
            'edge': 'top',
            'rule': 1,
            'numbers': n,
        }

    read = {p: text if p == 30 else 'The Old Town' for p in range(20, 40)}
    assert [x['page'] for x, _w in oddlines.strangers([line(p, t) for p, t in read.items()], [], {})] == named


def test_front_matter_and_new_numbering_have_their_own_count(tmp_path, monkeypatch):
    tops = ['i', 'ii', 'iii', 'iv', 'v', '1', '2', '3', '4', '5', '6', '7']
    log, out = apply(
        tmp_path, made(tmp_path, tops), [dict(NUM, regex=r'\d+|[ivx]+', band='bottom', pages=[1, 12])], monkeypatch
    )
    assert odd(log) == [] and all(artifacts(out, p) for p in range(1, 13))


def test_a_title_with_the_running_heads_words_is_named(tmp_path, monkeypatch):
    tops = [f'The Old Town {20 + p}' for p in range(1, 13)]
    for size, want in (
        (12, [(6, 'THE OLD TOWN', 'words')]),
        (14, []),
    ):  # much larger type is kept readable already, and named with its rule
        tops[5] = [('THE OLD TOWN', 200, 0, {'_size': size})]
        log, out = apply(tmp_path, made(tmp_path, tops, 750, f's{size}'), [TOWN], monkeypatch, f'o{size}')
        assert odd(log) == want and artifacts(out, 6) == len(want)


def test_plain_running_heads_are_not_named(tmp_path, monkeypatch):
    log, out = apply(
        tmp_path, made(tmp_path, [f'The Old Town {20 + p}' for p in range(1, 13)], 750), [TOWN], monkeypatch
    )
    assert odd(log) == [] and artifacts(out, 6) == 1 and not log.get('lines_kept')


def test_a_person_keeps_one_line_and_the_rule_still_hides_the_others(tmp_path, monkeypatch):
    src = made(tmp_path, numbers(p6='1946'))
    rule = dict(NUM, regex=r'\d+', pages=EVERY)
    for band in ('bottom', 'any'):
        log, out = apply(
            tmp_path,
            src,
            [dict(rule, band=band)],
            monkeypatch,
            band,
            keep_lines=[{'page': 6, 'text': '1946'}, {'page': 7, 'text': 'no such line'}],
        )
        assert [p for p in range(1, 13) if artifacts(out, p)] == [2, 3, 4, 5, 7, 8, 9, 10, 11] and odd(log) == []
        assert [x['found'] for x in log['lines_kept']] == [True, False]
        assert [d['what'] for d in log['deferred']] == ['PDF 7: line chosen to be read by screen readers not found']


def test_the_review_page_is_offered_the_lines_of_the_trial_run_with_the_number_of_their_rule():
    at = {'edge': 'bottom', 'at': 30.0}
    log = {
        'hidden_odd': [
            {'page': 6, 'text': '1946', 'why': 'number', 'rule': 2, **at},
            {'page': 9, 'text': 'x', 'why': 'words', 'added': True, **at},
            {'page': 11, 'text': 'y', 'why': 'words', 'rule': 1, 'untagged': True, **at},
        ]
    }
    res = core.trial_result(log, 1, None)
    assert res['hidden_odd'] == log['hidden_odd']
    got = keeplines.addable(keeplines.offers([res['hidden_odd']]))
    assert [(t['page'], t['offer'].get('rule'), t['offer'].get('added')) for t in got] == [
        (6, 2, None),
        (9, None, True),
    ]  # a line no tag holds can't be kept by a choice


def test_a_chapter_label_is_not_repeated_by_the_next_chapters(tmp_path, monkeypatch):
    """Reviewer F: "Chapter 11" is not "Chapter 10" repeated, though only its number differs; a head "Chapter 3" on two pages is."""
    tops = [f'The Old Town {20 + p}' for p in range(1, 25)]
    tops[5], tops[13], tops[21] = 'Chapter 10', 'Chapter 11', 'Chapter 12'
    rule = dict(TOWN, regex=r'(?i:the old town|chapter)( \d+)?', pages=[1, 24])
    log, out = apply(tmp_path, made(tmp_path, tops, 750), [rule], monkeypatch)
    assert [x[1] for x in odd(log)] == ['Chapter 10', 'Chapter 11', 'Chapter 12']
    assert [x.get('kept') for x in log['hidden_odd']] == [True] * 3 and [artifacts(out, p) for p in (5, 6, 14, 22)] == [
        1,
        0,
        0,
        0,
    ]  # and they stay readable by themselves
    (d,) = [d for d in log['deferred'] if d['pages'] == [6, 14, 22]]
    assert d['what'] == 'Chapter and part labels that screen readers read: 3 lines on 3 pages'
    assert (
        '"Let screen readers skip this line"' in d['why']
        and 'read this line' not in d['why']
        and topics.for_exec(d['what'], strict=True) == 'Page Furniture'
    )
    at = {k: log['hidden_odd'][1][k] for k in ('page', 'text', 'edge', 'at')}
    log, out = apply(
        tmp_path,
        made(tmp_path, tops, 750),
        [rule],
        monkeypatch,
        'again',
        keep_lines=[{**at, 'choice': 'hide', 'by': 'Kim', 'on': '2026-12-24'}],
    )
    assert [x[0] for x in odd(log)] == [6, 22] and [artifacts(out, p) for p in (6, 14, 22)] == [0, 1, 0]
    assert log['lines_kept'] == [{**at, 'choice': 'hide', 'by': 'Kim', 'on': '2026-12-24', 'found': True}]


@pytest.mark.parametrize(
    't,label',
    [
        ('Chapter 10', ('chapter', 10)),
        ('PART II', ('part', 2)),
        ('part two.', ('part', 2)),
        ('PART', None),
        ('Appendix A', None),
        ('Chapter 10 The River', None),
        ('PART IIII', None),
        ('Part of', None),
    ],
)
def test_only_a_label_with_a_number_of_its_own_stays_by_itself(t, label):
    assert oddlines.label_of(t) == label


@pytest.mark.parametrize(
    't,label',
    [
        ('PARTI', ('part', 1)),
        ('PARTII', ('part', 2)),
        ('PartIII', ('part', 3)),
        ('CHAPTERIV', ('chapter', 4)),
        (' ChapterXII. ', ('chapter', 12)),
        ('BOOKIX:', ('book', 9)),
    ],
)
def test_a_label_that_lost_its_space_may_be_one(t, label):
    """Only stays() asks for it: plainheads.py and audit.py take a label with its space."""
    assert oddlines.joined_label(t) == label and oddlines.label_of(t) is None


@pytest.mark.parametrize(
    't',
    [
        'PARTIAL',
        'PARTICULAR',
        'PARTISAN',
        'SECTIONAL',
        'BOOKING',
        'PARTING',
        'PARTIES',
        'PARTY',
        'PARTIV A',
        'PARTI The River',
        'Parti',
        'parti',
        'partii',
        'PARTi',
        'activ',
        'ACTIV',
        'ACTI',
        'Uniti',
        'UNITI',
        'PARTIIII',
        'PARTVX',
        'PART1',
        'Part12',
        'APPENDIXA',
        'PARTL',
        'APARTI',
        'PARTI, 1946',
        'PARTIxx',
        'BOOKS',
        'VOLUMES',
        'CHAPTERS',
        'SCENIC',
        'UNITY',
    ],
)
def test_a_word_that_begins_like_a_label_is_none(t):
    assert oddlines.label_of(t) is None and oddlines.joined_label(t) is None


def test_how_a_line_begins_is_asked_with_the_space_only():
    """audit.py and lib/plainheads.py match LABEL at the beginning of a line of text, where "PARTICULAR" would be one."""
    assert not any(
        oddlines.LABEL.match(text) for text in ('PARTI', 'PARTICULAR RIVERS', 'PARTIII The River', 'CHAPTERIV')
    )
    assert oddlines.LABEL.match('PART I The River')


def at_top(page, text, at=40):
    return {'page': page, 'text': text, 'edge': 'top', 'at': at}


def test_a_part_label_without_its_space_stays_readable_and_a_running_one_stays_hidden(tmp_path, monkeypatch):
    tops = [f'The Old Town {20 + p}' for p in range(1, 25)]
    tops[5], tops[13] = 'PARTI', 'PARTII'
    rule = dict(TOWN, regex=r'(?i:the old town|parti+)( \d+)?', pages=[1, 24])
    log, out = apply(tmp_path, made(tmp_path, tops, 750), [rule], monkeypatch)
    assert [(row['page'], row['text'], row.get('kept')) for row in log['hidden_odd']] == [
        (6, 'PARTI', True),
        (14, 'PARTII', True),
    ]
    assert [artifacts(out, page) for page in (5, 6, 14)] == [1, 0, 0]
    label, next_one = at_top(6, 'PARTI'), at_top(14, 'PARTII')
    assert oddlines.stays(label, [label, next_one, at_top(8, 'PARTIAL 12')])
    for other in ('PARTI', 'PART I', 'PARTI 31', '30 PARTI', 'Part I 31'):
        assert not oddlines.stays(label, [label, next_one, at_top(9, other)])


@pytest.mark.parametrize(
    'others',
    [
        [],
        [(7, 'The Old Town 27', 40), (8, 'PARTISAN', 40)],  # a name or a word alone in the book
        [(12, 'Chapter 2', 40)],
        [(12, 'PART II', 90)],  # another kind of label; one in another place
        [(3, 'PART II', 40)],
        [(12, 'PART II The River', 40)],
    ],  # a number against the order of the pages; words after it
    ids=['alone', 'words', 'another kind', 'another place', 'another order', 'more words'],
)
def test_one_word_in_capitals_is_no_label_by_itself(others):
    name, rest = at_top(6, 'PARTI'), [at_top(*other) for other in others]
    assert not oddlines.stays(name, [name, *rest])
    assert oddlines.stays(name, [name, *rest, at_top(30, 'PART II', 45)])
    assert oddlines.stays(at_top(6, 'PART I'), [])  # with its space it needs no other


def test_a_name_in_capitals_that_a_rule_hides_stays_hidden(tmp_path, monkeypatch):
    tops = [f'The Old Town {20 + p}' for p in range(1, 25)]
    tops[5] = 'PARTI'
    log, out = apply(
        tmp_path,
        made(tmp_path, tops, 750),
        [dict(TOWN, regex=r'(?i:the old town|parti)( \d+)?', pages=[1, 24])],
        monkeypatch,
    )
    assert [(row['page'], row['text'], row.get('kept')) for row in log['hidden_odd']] == [
        (6, 'PARTI', None)
    ] and artifacts(out, 6) == 1


def test_a_label_that_also_runs_as_a_head_stays_hidden():
    line = lambda p, t, edge='top', at=40: {'page': p, 'text': t, 'edge': edge, 'at': at}
    me = line(6, 'PART II')
    assert oddlines.stays(
        me,
        [
            me,
            line(7, 'PART III'),
            line(8, 'PART II', 'bottom'),
            line(9, 'PART II', at=90),
            line(3, 'PART II The River 12'),
        ],
    )
    for other in ('Part II', 'PART II 31', '30 PART II'):
        assert not oddlines.stays(me, [me, line(9, other)])


def test_a_heading_of_the_publisher_is_named_and_the_taggers_is_not(tmp_path, monkeypatch):
    """249r section 3: a hidden line that the publisher tagged as a heading is named; headings the automatic tagger made are its guess."""
    tops = [f'The Old Town {20 + p}' for p in range(1, 13)]
    src = made(tmp_path, tops, 750, kinds={6: 'H2'})
    log, _ = apply(tmp_path, src, [TOWN], monkeypatch, role='original')
    assert odd(log) == [(6, 'The Old Town 26', 'heading')]
    assert log['hidden_odd'][0]['as'] == 'heading' and 'the PDF tags it as a heading' in log['deferred'][0]['why']
    log, _ = apply(
        tmp_path,
        made(tmp_path, tops, 750, 'all', kinds=dict.fromkeys(range(1, 13), 'H2')),
        [TOWN],
        monkeypatch,
        'every',
        role='original',
    )
    assert odd(log) == []
    log, _ = apply(tmp_path, src, [TOWN], monkeypatch, 'scan', role='intake')
    assert odd(log) == []


def test_only_the_line_at_the_stored_height_is_kept(tmp_path, monkeypatch):
    src = made(tmp_path, numbers(p6=[('1946', 72, 0, None), ('1946', 72, 40, None)]))
    rule = dict(NUM, regex=r'\d+', pages=EVERY)
    log, _ = apply(tmp_path, src, [rule], monkeypatch)
    low, high = sorted(log['hidden_odd'], key=lambda x: x['at'])
    for i, x in enumerate((low, high)):
        log, out = apply(
            tmp_path, src, [rule], monkeypatch, f'o{i}', keep_lines=[{k: x[k] for k in ('page', 'text', 'edge', 'at')}]
        )
        assert (
            artifacts(out, 6) == 1
            and [y['at'] for y in log['hidden_odd']] == [(high, low)[i]['at']]
            and log['lines_kept'][0]['found']
        )


def test_a_kept_number_is_read_as_text_and_a_kept_title_as_its_heading(tmp_path, monkeypatch):
    src = made(tmp_path, numbers(p6='6', p8='A Title'), kinds={6: 'H1', 8: 'H2'})
    rule = dict(NUM, regex=r'\d+|A Title', band='bottom', pages=EVERY)
    log, _ = apply(tmp_path, src, [rule], monkeypatch)
    assert [(x['page'], x['as']) for x in log['hidden_odd']] == [(6, 'text'), (8, 'heading')]
    keep = [{'page': 6, 'text': '6'}, {'page': 8, 'text': 'A Title'}]
    log, out = apply(tmp_path, src, [rule], monkeypatch, 'kept', keep_lines=keep)
    assert (
        tags(out, 6)[0] == 'P'
        and tags(out, 8)[0] == 'H2'
        and [x['as'] for x in log['lines_kept']] == ['text', 'heading']
    )
    plain = made(tmp_path, numbers(p6='6'), name='plain')  # a heading the work order makes of it is none either
    with pikepdf.open(plain) as p:
        el = next(
            e
            for e in p.objects
            if isinstance(e, pikepdf.Dictionary)
            and e.get('/S') == '/P'
            and e.Pg.objgen == p.pages[5].objgen
            and list(e.K) == [0]
        )
    o = f'{el.objgen[0]} {el.objgen[1]}'
    log, out = apply(
        tmp_path,
        plain,
        [rule],
        monkeypatch,
        'made',
        keep_lines=keep[:1],
        retype=[{'obj': o, 'type': 'H2', 'from': 'P'}],
    )
    assert (
        tags(out, 6)[0] == 'P'
        and artifacts(out, 6) == 0
        and not log['failed']
        and [x['as'] for x in log['lines_kept']] == ['text']
    )  # 283r2: logged as it is read


def test_a_kept_line_that_a_person_made_a_heading_is_called_one(tmp_path, monkeypatch):
    """309: "Lines That Look Like Headings" makes a kept line a heading, so review.md doesn't say that it is read as text."""
    src = made(tmp_path, numbers(p6='A Title'), kinds={})
    rule = dict(NUM, regex=r'\d+|A Title', band='bottom', pages=EVERY)
    with pikepdf.open(src) as p:
        el = next(
            e
            for e in p.objects
            if isinstance(e, pikepdf.Dictionary)
            and e.get('/S') == '/P'
            and e.Pg.objgen == p.pages[5].objgen
            and list(e.K) == [0]
        )
    group = {
        'id': 'g',
        'level': 'H3',
        'lines': [
            {'obj': f'{el.objgen[0]} {el.objgen[1]}', 'page': 6, 'text': 'A Title', 'by': 'Kim', 'on': '2026-12-24'}
        ],
    }
    for more, tag, said in (({}, 'P', 'text'), ({'heading_groups': [group]}, 'H3', 'heading')):
        log, out = apply(tmp_path, src, [rule], monkeypatch, said, keep_lines=[{'page': 6, 'text': 'A Title'}], **more)
        assert tags(out, 6)[0] == tag and [x['as'] for x in log['lines_kept']] == [said]


def test_a_long_line_is_stored_whole(tmp_path, monkeypatch):
    long = 'The old town and the river people who lived there before the first war came to the valley and took all of it away again'
    tops = [f'The Old Town {20 + p}' if p != 6 else [(long, 40, 0, None)] for p in range(1, 13)]
    src = made(tmp_path, tops, 750)
    rule = dict(TOWN, regex=r'(?i:the old town.*)')
    log, _ = apply(tmp_path, src, [rule], monkeypatch)
    (x,) = log['hidden_odd']
    assert x['text'] == long
    log, out = apply(
        tmp_path, src, [rule], monkeypatch, 'kept', keep_lines=[{k: x[k] for k in ('page', 'text', 'edge', 'at')}]
    )
    assert artifacts(out, 6) == 0


@pytest.mark.parametrize('band', ['bottom', 'any'])
def test_a_rule_whose_only_line_was_kept_is_no_failure(tmp_path, monkeypatch, band):
    """249r section 4: "was not hidden ... check its pattern" is untrue when a person kept the one line the rule matched."""
    src = made(tmp_path, ['Other words'] * 5 + ['1946'] + ['Other words'] * 6)
    rule = dict(NUM, regex=r'\d+', band=band, pages=EVERY)
    log, out = apply(
        tmp_path,
        src,
        [rule],
        monkeypatch,
        keep_lines=[{'page': 6, 'text': '1946', 'choice': 'keep', 'by': 'Kim', 'on': '2026-12-24'}],
    )
    assert artifacts(out, 6) == 0 and not [
        d for d in log['deferred'] if 'hid nothing' in d['what'] or 'was not hidden' in d['what']
    ]
    if band == 'any':
        assert log['rules_kept'] == [{'rule': 1, 'label': 'page number', 'pages': [6]}]
    else:
        assert (
            log['band_rules'][0]['kept'] == [{'page': 6, 'text': '1946', 'by': 'person'}]
            and not log['band_rules'][0]['hidden']
        )


def test_a_bad_entry_to_keep_never_stops_the_hiding_step(tmp_path, monkeypatch):
    src = made(tmp_path, numbers(p6='1946'))
    rule = dict(NUM, regex=r'\d+', band='bottom', pages=EVERY)
    for i, (keep, n) in enumerate(
        (
            (
                [
                    {'page': 6},
                    {'page': '6', 'text': '1946'},
                    'x',
                    {'page': 6, 'text': '1946', 'choice': 'maybe'},
                    {'page': 99, 'text': '1946'},
                ],
                1,
            ),
            ('x', 1),
            ([None, {'page': 6, 'text': '1946'}], 0),
        )
    ):
        log, out = apply(tmp_path, src, [rule], monkeypatch, f'o{i}', keep_lines=keep)
        assert (
            not log['failed']
            and artifacts(out, 6) == n
            and artifacts(out, 7) == 1
            and len([r for r in log['rejected'] if r['op'] == 'keep_lines']) == (4, 1, 1)[i]
        )


def test_a_line_the_auto_tagger_hid_is_not_named_here_too(tmp_path, monkeypatch):
    """Such lines have a row of their own (lib/hiddenlines.py): the rule finds this one hidden already."""
    from test_band_rules import book, BODY

    tops = [f'The Old Town {20 + p}' for p in range(1, 13)]
    tops[5] = 'NAUTICAL MILES'
    for how, want in ((0, [(6, 'NAUTICAL MILES', 'words')]), ('art', [])):
        src = book(
            str(tmp_path / f'{how}.pdf'),
            [[(how if p == 6 else 0, t, 290, 750, None), BODY] for p, t in enumerate(tops, 1)],
            [('P', p, [i]) for p in range(1, 13) for i in (0, 9) if i or p != 6 or how == 0],
        )
        log, _ = apply(
            tmp_path, src, [dict(TOWN, regex=r'(?i:the old town|nautical miles)( \d+)?')], monkeypatch, f'o{how}'
        )
        assert odd(log) == want


@pytest.mark.parametrize('rules', [[TOWN], []])
def test_a_line_chosen_to_be_hidden_that_no_rule_names_any_more_is_said_to_be_read(tmp_path, monkeypatch, rules):
    """Reviewer F: the rule was rejected later, so the choice alone hides nothing, and the log must not count the line as hidden."""
    src = made(tmp_path, [f'The Old Town {20 + p}' if p != 6 else 'Chapter 10' for p in range(1, 13)], 750)
    it = {'page': 6, 'text': 'Chapter 10', 'edge': 'top', 'choice': 'hide', 'by': 'Kim', 'on': '2026-12-24'}
    log, out = apply(tmp_path, src, rules, monkeypatch, keep_lines=[it])
    assert artifacts(out, 6) == 0 and log['lines_kept'] == [{**it, 'found': True, 'read': True}]
    log, out = apply(
        tmp_path, src, [dict(TOWN, regex=r'(?i:the old town|chapter)( \d+)?')], monkeypatch, 'named', keep_lines=[it]
    )
    assert artifacts(out, 6) == 1 and 'read' not in log['lines_kept'][0]
