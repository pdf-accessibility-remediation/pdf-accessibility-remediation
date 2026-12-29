"""#227 (320): a heading can be the first line of a page, where running heads stand. The audit lists such a line for the AI, marks one that can't be
told from a running head, and counts the running heads and page numbers it leaves out (lib/topheads.py). What the work order makes a heading keeps its
text, whatever a hiding rule matches. The made-up books go through audit.py, apply.py and verify.py. No book content.

    python -m pytest tests/test_topheads.py -q
"""

import json, os, re, subprocess, sys
import pdfplumber, pikepdf, pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import auditrows, digestfit, edgelines, headfilter, headgroups, topheads, workorder_check  # noqa: E402
from test_band_rules import apply, artifacts, book as pdf  # noqa: E402
from test_band_whole_lines import report  # noqa: E402
from test_edge_lines import ln  # noqa: E402

PLANTS = (
    'Abutilon',
    'Bidens',
    'Cenchrus',
    'Diospyros',
    'Euphorbia',
    'Fragaria',
    'Gossypium',
    'Hibiscus',
    'Ipomoea',
    'Jacquemontia',
    'Kokia',
    'Lobelia',
)
TOP, FOOT, SIZE = (
    750,
    40,
    12,
)  # a line's place from the bottom of the page, and a size between the body's 10 pt and 1.3 times that


def body(i):
    return [
        (f'The leaves of plant {chr(97 + i % 26)} were used {w}, and people kept its seeds.', 72, y, 10)
        for w, y in (('often', 600), ('at times', 586), ('now and then', 572), ('here', 558))
    ]


def made(tmp_path, pages, types=None, name='book'):
    """pages: [[(text, x, y, size) or a list of them for one tag]]; every line in a tag of its own, P or types[(page, place on the page)]."""
    runs, tree = [], []
    for n, rows in enumerate(pages, 1):
        mine = []
        for j, row in enumerate(rows):
            ks = []
            for t, x, y, z in row if isinstance(row, list) else [row]:
                ks.append(len(mine))
                mine.append((len(mine), t, x, y, {'_size': z}))
            tree.append(((types or {}).get((n, j), 'P'), n, ks))
        runs.append(mine)
    return pdf(str(tmp_path / f'{name}.pdf'), runs, tree)


def audit(tmp_path, src, name='audit', **env):
    A = tmp_path / name
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(A)],
        capture_output=True,
        text=True,
        env={**os.environ, 'VERAPDF': 'off', **env},
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-900:]
    return {
        f: json.load(open(A / f, encoding='utf-8'))
        for f in ('digest.json', 'fulltext.json', headgroups.FILE)
        if (A / f).exists()
    }


def shown(d):
    return [(c['page'], c['text'], c.get('edge')) for c in d['heading_candidates']]


def left(d):
    return [(x['page'], x['text'], x['unlikely']) for x in d.get('not_shown_lines') or []]


# ---- what the AI is shown
def test_a_heading_at_the_top_is_listed_like_any_other(tmp_path):
    d = audit(
        tmp_path,
        made(tmp_path, [[(p, 72, TOP, SIZE)] + body(i) + [(p + ' alba', 72, 200, SIZE)] for i, p in enumerate(PLANTS)]),
    )['digest.json']
    assert shown(d) == [(i + 1, t, None) for i, p in enumerate(PLANTS) for t in (p, p + ' alba')]
    assert 'left_out' not in d and 'not_shown_lines' not in d and 'edge:' not in d.get('heading_candidates_format', '')


@pytest.mark.parametrize(
    'head', [lambda i: 'Useful Plants', lambda i: f'Useful Plants {i + 11}', lambda i: f'{i + 11} Chapter {i // 4 + 1}']
)
def test_running_heads_are_left_out_and_counted(tmp_path, head):
    d = audit(tmp_path, made(tmp_path, [[(head(i), 72, TOP, SIZE)] + body(i) for i in range(12)]))['digest.json']
    out = [(i + 1, head(i), 'running_head') for i in range(12)]
    first = [(1, head(0), 'top')] if head(0) == head(1) else []  # nothing before the first page's: it can be the title
    assert shown(d) == first and left(d) == out[len(first) :]
    n = 12 - len(first)
    assert d['left_out']['heading_candidates'] == {
        'total': 12,
        'shown': 12 - n,
        'pages_not_shown': [[13 - n, 12]],
        'unlikely': {'running_head': n},
        'at_page_edge': n,
    }
    assert d['left_out_format'] == digestfit.AT_EDGE and len(d['not_shown_objects']['heading_candidates']) == n


def test_a_page_with_both_shows_the_heading_and_not_the_running_head(tmp_path):
    d = audit(
        tmp_path,
        made(
            tmp_path,
            [[(f'{i + 11} Useful Plants', 72, 760, SIZE), (p, 72, 735, SIZE)] + body(i) for i, p in enumerate(PLANTS)],
        ),
    )['digest.json']
    assert (
        shown(d) == [(i + 1, p, None) for i, p in enumerate(PLANTS)]
        and {w for _p, _t, w in left(d)} == {'running_head'}
        and len(left(d)) == 12
    )


@pytest.mark.parametrize('y', [TOP, FOOT])
def test_page_numbers_are_left_out_and_a_number_that_fits_none_is_marked(tmp_path, y):
    d = audit(
        tmp_path, made(tmp_path, [[('14' if i == 5 else str(i + 21), 300, y, SIZE)] + body(i) for i in range(12)])
    )['digest.json']
    assert (
        shown(d) == [(6, '14', 'top' if y == TOP else 'bottom')] and topheads.FORMAT in d['heading_candidates_format']
    )
    assert left(d) == [(i + 1, str(i + 21), 'page_number') for i in range(12) if i != 5]


def test_a_running_head_that_shares_its_tag_with_a_heading_is_marked(tmp_path):
    d = audit(
        tmp_path,
        made(
            tmp_path,
            [
                [[(f'{i + 11} Useful Plants', 72, 760, SIZE), (p, 72, 735, SIZE)]] + body(i)
                for i, p in enumerate(PLANTS)
            ],
        ),
    )['digest.json']
    assert {e for _p, _t, e in shown(d)} == {'top, after a running head'} and len(shown(d)) == 12


def test_a_book_with_nothing_at_an_edge_says_nothing_new(tmp_path):
    d = audit(tmp_path, made(tmp_path, [body(i) + [(p, 72, 200, SIZE)] for i, p in enumerate(PLANTS)]))['digest.json']
    assert not any(w in json.dumps(d) for w in ('at_page_edge', '"edge"', topheads.FORMAT))


def test_the_added_lines_take_no_other_lines_place(tmp_path):
    """More than 200 lines, most of them captions: the ones shown to fill up the list stay."""

    def book(top):
        return [
            [(p, 72, TOP if top else 640, SIZE if top else 10)]
            + body(i)
            + [(f'Figure {20 * i + j + 1}.', 72, 280 - 12 * j, SIZE) for j in range(20)]
            for i, p in enumerate(PLANTS)
        ]

    a, b = (
        audit(tmp_path, made(tmp_path, book(top), name=n), 'a' + n)['digest.json']
        for top, n in ((False, 'f'), (True, 't'))
    )
    assert len(shown(a)) == 200 and shown(b) == sorted(
        shown(a) + [(i + 1, p, None) for i, p in enumerate(PLANTS)], key=lambda x: (x[0], x[1] not in PLANTS)
    )
    assert 'at_page_edge' not in b['left_out']['heading_candidates']


def test_the_person_is_offered_the_same_lines(tmp_path):
    names = [p.upper() for p in PLANTS]
    src = made(
        tmp_path,
        [
            [('The Garden', 72, 700, 22)] * (i == 0) + [(p, 72, TOP if i % 2 else 200, SIZE)] + body(i)
            for i, p in enumerate(names)
        ],
        {(1, 0): 'H1'},
    )
    got = audit(tmp_path, src)
    (t,) = headgroups.addable(got[headgroups.FILE])
    assert [r['text'] for r in t['offer']['lines']] == names
    assert audit(tmp_path, src, 'only', AUDIT_ONLY='lines')[headgroups.FILE] == got[headgroups.FILE]


@pytest.mark.parametrize('foot', [True, False])
def test_entries_numbered_one_to_a_page_are_shown_and_not_taken_for_numbered_pages(tmp_path, foot):
    pages = [
        [(f'{i + 23}. {p}', 72, TOP, SIZE)] + body(i) + [(str(i + 101), 300, FOOT, 9)] * foot
        for i, p in enumerate(PLANTS)
    ]
    d = audit(tmp_path, made(tmp_path, pages))['digest.json']
    assert shown(d) == [(i + 1, f'{i + 23}. {p}', 'top') for i, p in enumerate(PLANTS)]


@pytest.mark.parametrize(
    'head',
    [
        lambda i: f'Useful Plants {i + 101}',
        lambda i: f'{i + 101} Chapter {i // 4 + 1}',
        lambda i: f'Chapter {i // 4 + 1} {i + 101}',
    ],
)
def test_running_heads_stay_out_where_a_second_count_stands_alone(tmp_path, head):
    d = audit(
        tmp_path,
        made(tmp_path, [[(head(i), 72, TOP, SIZE)] + body(i) + [(str(i + 3), 300, FOOT, 9)] for i in range(12)]),
    )['digest.json']
    assert shown(d) == [] and left(d) == [(i + 1, head(i), 'running_head') for i in range(12)]


def test_page_numbers_that_ocr_misread_still_tell_the_pages_count(tmp_path):
    """Only a count beside words can be an entry's. Here "2S" stands for 25, and two misread numbers happen to agree on another count."""
    said = {4: '24', 5: '2S', 7: '27', 8: '58', 11: '61'}
    d = audit(
        tmp_path,
        made(tmp_path, [body(i) + ([(said[i + 1], 300, FOOT, SIZE)] if i + 1 in said else []) for i in range(12)]),
    )['digest.json']
    assert {(4, '24', 'page_number'), (7, '27', 'page_number')} <= set(left(d))


def test_an_entry_under_a_running_head_is_shown_too(tmp_path):
    pages = [
        (
            [('Useful Plants', 72, 760, SIZE), (f'{i + 23}. {p}', 72, 735, SIZE)]
            if i % 2
            else [(f'{i + 23}. {p}', 72, TOP, SIZE)]
        )
        + body(i)
        for i, p in enumerate(PLANTS)
    ]
    d = audit(tmp_path, made(tmp_path, pages))['digest.json']
    assert [x for x in shown(d) if x[1] != 'Useful Plants'] == [
        (i + 1, f'{i + 23}. {p}', 'top') for i, p in enumerate(PLANTS)
    ]


def test_a_label_of_one_word_is_marked_where_the_pages_have_their_own_numbers(tmp_path):
    d = audit(
        tmp_path,
        made(
            tmp_path,
            [[(f'Exhibit {i + 23}', 72, TOP, SIZE)] + body(i) + [(str(i + 101), 300, FOOT, 9)] for i in range(12)],
        ),
    )['digest.json']
    assert shown(d) == [(i + 1, f'Exhibit {i + 23}', 'top') for i in range(12)]


SENTENCES = (
    'The people of the valley kept the seeds of every plant that they knew',
    'Bark was cut in long strips and dried over a small fire at night',
    'Many canoes went north again before winter closed the narrow bay',
    'Fishermen used heavy stones to hold their nets under deep water',
    'Children learned which roots could be eaten and which could not',
    'Women wove fine mats from leaves gathered along both rivers',
)


def line_of_text(i):
    return SENTENCES[i // 2]


def end_of_a_sentence(i):
    return 'and ' + SENTENCES[i // 2][30:].strip()


@pytest.mark.parametrize('between', [None, line_of_text, end_of_a_sentence])
def test_a_small_heading_on_every_second_page_is_shown_where_the_pages_between_carry_no_head(tmp_path, between):
    """Exercises on PDF 2, 4, 6 …: the pages between open with nothing, or with a line of the text."""
    pages = []
    for i in range(12):
        top = [('Exercises', 72, TOP, SIZE)] if i % 2 else []
        if between and not i % 2:
            top = [(between(i), 72, TOP, 10)]
        pages.append(top + body(i))
    d = audit(tmp_path, made(tmp_path, pages))['digest.json']
    assert shown(d) == [(i + 1, 'Exercises', 'top') for i in range(1, 12, 2)]
    assert left(d) == []


CHAPTER = 'The Voyages of the People and Their Old Wooden Boats'


@pytest.mark.parametrize('chapter', [CHAPTER, 'of ' + CHAPTER])
def test_heads_of_left_hand_pages_stay_out_beside_a_long_chapter_head(tmp_path, monkeypatch, chapter):
    """The right-hand pages carry the chapter's title, too long for a small heading's page. The audit leaves the left-hand heads out, and a rule hides
    one that the work order made a heading by mistake."""
    pages = [[('Useful Plants' if i % 2 else chapter, 72, TOP, 10.5)] + body(i) for i in range(12)]
    src = made(tmp_path, pages)
    d = audit(tmp_path, src)['digest.json']
    assert {(i + 1, 'Useful Plants', 'running_head') for i in range(3, 12, 2)} <= set(left(d))
    made_heading = [{'obj': objs(d)[6, 'Useful Plants'], 'type': 'H2'}]
    log, out = apply(tmp_path, src, [rule([1, 12], 'Useful Plants')], monkeypatch, retype=made_heading)
    assert not log['failed'] and not log['band_rules'][0].get('titles')
    assert read(out)[6] == '' and artifacts(out, 6)


@pytest.mark.parametrize('mark, told', [({'hidden': True}, 'running_head'), ({}, 'unclear')])
def test_a_head_the_file_hides_already_counts_whatever_its_words(mark, told):
    """Its words don't come back on the pages around it, and it is long: only the file's own mark tells what it is."""
    heads = [ln(page, 'Useful Plants') for page in range(2, 13, 2)]
    others = [{**ln(page + 1, line_of_text(page)), **mark} for page in range(2, 12, 2)]
    judged = topheads.judge(heads + others)
    assert {judged.get(id(head)) for head in heads[1:]} == {told}


def heads_beside_hidden_lines(tmp_path):
    """Useful Plants on PDF 2, 4, 6 …; on the pages between, a long line that the file hides already, another one on each."""
    pages, tree = [], []
    for i in range(12):
        text = [(n, words, x, y, {'_size': size}) for n, (words, x, y, size) in enumerate(body(i), 1)]
        head = (
            (0, 'Useful Plants', 72, TOP, {'_size': SIZE})
            if i % 2
            else ('art', line_of_text(i), 72, TOP, {'_size': SIZE})
        )
        pages.append([head, *text])
        tree += [('P', i + 1, [n]) for n in range(0 if i % 2 else 1, 5)]
    return pdf(str(tmp_path / 'hidden.pdf'), pages, tree)


def test_the_audit_and_the_executor_judge_alike_beside_lines_the_file_hides(tmp_path, monkeypatch):
    """Row 41: both know which lines the file hides (edgelines.hidden() marks them). Without the mark the executor took the head for one that nothing
    tells from a heading, and a rule that the audit's own list asked for left it in the text."""
    src = heads_beside_hidden_lines(tmp_path)
    with pdfplumber.open(src) as book:
        found = [
            line for n, page in enumerate(book.pages, 1) for line in edgelines.hidden(page.chars, n, (0, 0, 612, 792))
        ]
    assert [line['text'] for line in found] == [line_of_text(i) for i in range(0, 12, 2)] and all(
        line['hidden'] is True for line in found
    )
    d = audit(tmp_path, src)['digest.json']
    assert (6, 'Useful Plants', 'running_head') in left(d)
    made_heading = [{'obj': objs(d)[6, 'Useful Plants'], 'type': 'H2'}]
    log, out = apply(tmp_path, src, [rule([1, 12], 'Useful Plants')], monkeypatch, retype=made_heading)
    assert not log['failed'] and not log['band_rules'][0].get('titles')
    assert read(out)[6] == '' and artifacts(out, 6)


@pytest.mark.parametrize('ornament', ['hn hk io il', 'oo vv ww'])
def test_an_ornament_read_as_letters_is_no_heading(tmp_path, ornament):
    """No whole word stands in it, and the pages between open with nothing."""
    pages = [([(ornament, 72, TOP, SIZE)] if i % 2 else []) + body(i) for i in range(12)]
    d = audit(tmp_path, made(tmp_path, pages))['digest.json']
    assert not [row for row in shown(d) if row[0] > 2]


@pytest.mark.parametrize(
    'right',
    [
        lambda i: 'Origins and Voyages',
        lambda i: ('Origins', 'Voyages', 'Weaving')[i // 4],
        lambda i: PLANTS[i],
        lambda i: str(i + 101),
    ],
)
def test_heads_of_left_hand_pages_stay_out_where_the_right_hand_pages_carry_another_or_a_number(tmp_path, right):
    pages = [[('Useful Plants' if i % 2 else right(i), 72, TOP, SIZE)] + body(i) for i in range(12)]
    d = audit(tmp_path, made(tmp_path, pages))['digest.json']
    assert {(i + 1, 'Useful Plants', 'running_head') for i in range(3, 12, 2)} <= set(left(d))


@pytest.mark.parametrize('head', [lambda i: f'Useful Plants {i + 101}', lambda i: 'Useful Plants'])
def test_heads_of_left_hand_pages_with_a_number_or_on_two_pages_in_a_row_stay_out(tmp_path, head):
    pages = [
        ([(head(i), 72, TOP, SIZE)] if i % 2 or i == 4 and head(4) == head(5) else []) + body(i) for i in range(12)
    ]
    assert len(left(audit(tmp_path, made(tmp_path, pages))['digest.json'])) >= 5


@pytest.mark.parametrize('foot', [True, False])
def test_a_numbered_entry_whose_name_comes_back_is_shown(tmp_path, foot):
    names = ['Poi' if i in (2, 5, 8) else plant for i, plant in enumerate(PLANTS)]
    pages = []
    for i, name in enumerate(names):
        number = [(str(i + 101), 300, FOOT, 9)] if foot else []
        pages.append([(f'{i + 23}. {name}', 72, TOP, SIZE)] + body(i) + number)
    d = audit(tmp_path, made(tmp_path, pages))['digest.json']
    assert shown(d) == [(i + 1, f'{i + 23}. {name}', 'top') for i, name in enumerate(names)]
    assert left(d) == []


def test_alternating_heads_whose_page_number_has_a_point_are_no_entries(tmp_path):
    pages = [[(f'{i + 101}. ' + ('Useful Plants' if i % 2 else 'Origins'), 72, TOP, SIZE)] + body(i) for i in range(12)]
    d = audit(tmp_path, made(tmp_path, pages))['digest.json']
    assert {why for _page, _text, why in left(d)} == {'running_head'}
    assert len(left(d)) >= 10


# ---- the count, for a person
def test_the_report_names_them_and_counts_them_only_when_a_heading_may_be_among_them(tmp_path):
    d = audit(tmp_path, made(tmp_path, [[(f'Useful Plants {i + 11}', 72, TOP, SIZE)] + body(i) for i in range(12)]))[
        'digest.json'
    ]
    (f,) = auditrows.findings(d, {}, {}, lambda ps: ', '.join(f'PDF {p}' for p in ps))
    ((text, at),) = f['lines']
    assert (
        f['fine']
        and at == list(range(1, 13))
        and text.startswith('12 lines that look like headings, 0 sent to the AI. The other 12 are on ')
        and 'no headings: 12 are running heads. These lines' in f['intro']
        and 'page number' in f['intro']
        and 'unless a hiding rule hides the line' in f['intro']
    )
    more = json.loads(json.dumps(d))
    more['left_out']['heading_candidates'].update(total=20)
    (f,) = auditrows.findings(more, {}, {}, str)
    assert 'fine' not in f
    sub = tmp_path / 'r'
    sub.mkdir()
    md, rec = report(sub, [], {}, digest={k: d[k] for k in ('left_out', 'not_shown_lines')})
    assert (
        f'| {auditrows.LISTS} | OK |' in md
        and '12 are running heads' in md
        and not any(auditrows.LISTS in json.dumps(i) for i in rec['glance']['issues'])
    )


# ---- what the AI decides about such a line is carried out
def rule(pages, regex, band='top'):
    return {
        'label': 'running head',
        'regex': regex,
        'band': band,
        'pages': pages,
        'type': 'Pagination',
        'subtype': 'Header',
    }


def read(out):
    """{page: its first line that is still read}."""
    with pdfplumber.open(out) as p:
        return {
            n: next(
                iter(''.join(c['text'] for c in pg.chars if c.get('tag') != 'Artifact' and c['top'] < 70).split('\n')),
                '',
            )
            for n, pg in enumerate(p.pages, 1)
        }


def tagged(out, page):
    with pikepdf.open(out) as p:
        return [str(e.S)[1:] for e in p.Root.StructTreeRoot.K[0].K if e.Pg.objgen == p.pages[page - 1].obj.objgen]


def objs(d):
    return {(c['page'], c['text']): c['obj'] for c in d['heading_candidates'] + (d.get('not_shown_lines') or [])}


@pytest.mark.parametrize('band', ['top', 'any'])
def test_a_line_made_a_heading_keeps_its_text_when_a_rule_matches_it(tmp_path, monkeypatch, band):
    src = made(tmp_path, [[(p, 72, TOP, SIZE)] + body(i) for i, p in enumerate(PLANTS)])
    d = audit(tmp_path, src)['digest.json']
    at = objs(d)
    wo = {'schema': 'workorder/0.2', 'retype': [{'obj': at[3, PLANTS[2]], 'type': 'H2'}]}
    assert not workorder_check.check(json.loads(json.dumps(wo)), d, set(), set())
    log, out = apply(tmp_path, src, [rule([1, 4], '|'.join(PLANTS), band)], monkeypatch, retype=wo['retype'])
    assert (
        not log['failed']
        and read(out) == {i + 1: '' if i in (0, 1, 3) else p for i, p in enumerate(PLANTS)}
        and tagged(out, 3)[0] == 'H2'
    )
    if band == 'top':
        assert log['band_rules'][0]['titles'] == [{'page': 3, 'text': PLANTS[2], 'made': True}] and [
            x['pages'] for x in log['deferred']
        ] == [[1, 2, 4]]  # the three hidden lines, listed for a person as before


@pytest.mark.parametrize('band', ['top', 'any'])
def test_a_heading_whose_words_stand_in_a_tag_inside_it_keeps_them_too(tmp_path, monkeypatch, band):
    """Publishers' books often tag a line P > Span or P > Link."""
    runs = [
        [(0, p, 72, TOP, {'_size': SIZE})] + [(j, t, x, y, {}) for j, (t, x, y, _z) in enumerate(body(i), 1)]
        for i, p in enumerate(PLANTS)
    ]
    tree = [
        e for n in range(1, 13) for e in [('P', n, [('el', ('Span', n, [0]))])] + [('P', n, [j]) for j in range(1, 5)]
    ]
    src = pdf(str(tmp_path / 'inner.pdf'), runs, tree)
    at = objs(audit(tmp_path, src)['digest.json'])
    log, out = apply(
        tmp_path,
        src,
        [rule([1, 4], '|'.join(PLANTS), band)],
        monkeypatch,
        retype=[{'obj': at[3, PLANTS[2]], 'type': 'H2'}],
    )
    assert (
        not log['failed']
        and [read(out)[n] for n in (1, 2, 3, 4)] == ['', '', PLANTS[2], '']
        and tagged(out, 3)[0] == 'H2'
    )


def test_a_heading_of_the_tagger_stays_when_the_order_gives_it_another_level(tmp_path, monkeypatch):
    src = made(
        tmp_path,
        [[(p, 72, TOP, SIZE)] + body(i) for i, p in enumerate(PLANTS)],
        types={(n, 0): 'H1' for n in range(1, 13)},
    )
    at = {h['page']: h['obj'] for h in audit(tmp_path, src)['digest.json']['headings']}
    log, out = apply(
        tmp_path, src, [rule([1, 4], '|'.join(PLANTS))], monkeypatch, retype=[{'obj': at[3], 'type': 'H3'}]
    )
    assert (
        not log['failed']
        and [read(out)[n] for n in (1, 2, 3, 4)] == ['', '', PLANTS[2], '']
        and tagged(out, 3)[0] == 'H3'
        and log['band_rules'][0]['titles'] == [{'page': 3, 'text': PLANTS[2], 'made': True}]
    )


def test_the_report_says_why_the_line_stays(tmp_path, monkeypatch):
    src = made(tmp_path, [[(p, 72, TOP, SIZE)] + body(i) for i, p in enumerate(PLANTS)])
    at = objs(audit(tmp_path, src)['digest.json'])
    up = [{'obj': at[1, PLANTS[0]], 'type': 'H2'}]
    for band in ('top', 'any'):
        r = [rule([1, 1], PLANTS[0], band)]
        log, _ = apply(tmp_path, src, r, monkeypatch, band, retype=up)
        assert not log['deferred']
        sub = tmp_path / ('r' + band)
        sub.mkdir()
        md, _ = report(
            sub, r, {k: v for k, v in log.items() if k in ('band_rules', 'rules_kept')}, order={'retype': up}
        )
        assert (
            f'1 line was not hidden, because the work order makes it a heading (not counted): PDF 1 "{PLANTS[0]}".'
            if band == 'top'
            else 'because the work order makes them headings.'
        ) in re.sub(r' \(printed [^)]*\)', '', md)
        assert 'Matched nothing' not in md


@pytest.mark.parametrize(
    'text,regex', [(lambda i: f'Useful Plants {i + 11}', r'Useful Plants \d+'), (lambda i: str(i + 11), r'\d+')]
)
def test_a_running_head_and_a_page_number_stay_hidden_whatever_the_order_makes_of_them(
    tmp_path, monkeypatch, text, regex
):
    src = made(tmp_path, [[(text(i), 72, TOP, SIZE)] + body(i) for i in range(12)])
    at = objs(audit(tmp_path, src)['digest.json'])
    log, out = apply(tmp_path, src, [rule([1, 12], regex)], monkeypatch, retype=[{'obj': at[5, text(4)], 'type': 'H2'}])
    assert set(read(out).values()) == {''} and not log['band_rules'][0].get('titles') and artifacts(out, 5)


def test_only_the_running_head_leaves_a_tag_that_also_holds_the_heading(tmp_path, monkeypatch):
    src = made(
        tmp_path,
        [[[(f'{i + 11} Useful Plants', 72, 760, SIZE), (p, 72, 735, SIZE)]] + body(i) for i, p in enumerate(PLANTS)],
    )
    d = audit(tmp_path, src)['digest.json']
    log, out = apply(
        tmp_path,
        src,
        [rule([1, 12], r'\d+ Useful Plants')],
        monkeypatch,
        retype=[{'obj': c['obj'], 'type': 'H2'} for c in d['heading_candidates']],
    )
    assert (
        not log['failed']
        and read(out) == {i + 1: p for i, p in enumerate(PLANTS)}
        and [tagged(out, n)[0] for n in range(1, 13)] == ['H2'] * 12
    )


def test_a_line_with_no_decision_is_hidden_as_before(tmp_path, monkeypatch):
    src = made(tmp_path, [[(p, 72, TOP, SIZE)] + body(i) for i, p in enumerate(PLANTS)])
    log, out = apply(tmp_path, src, [rule([1, 4], '|'.join(PLANTS))], monkeypatch)
    assert [read(out)[n] for n in (1, 2, 3, 4)] == [''] * 4 and not log['band_rules'][0].get('titles')


# ---- the judgment itself
def test_the_reasons_are_those_of_the_other_left_out_lines():
    assert (
        {'running_head', 'page_number'} <= set(headfilter.REASONS)
        and set(topheads.MARKS) == {'unclear', 'joined'}
        and hasattr(edgelines, 'hidden')
    )
