"""147b (#227): a running head or page number that shares its tag with the page's text. The line's runs leave the tag and become
artifacts, on the page or inside its form; the tag keeps its other text. Every case that isn't plainly furniture stays readable:
a line in a heading must look like other pages' running heads, a lone number must fit the page numbers around it (149r).

    python -m pytest tests/test_band_release.py -q
"""

import ast, os, pathlib, re, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_band_rules import book, apply, artifacts  # noqa: E402
from test_form_steps import apply_verify, five  # noqa: E402
from test_strays import Book, slot  # noqa: E402
from lib import bands, pagenums  # noqa: E402

HEAD = {
    'label': 'running head',
    'regex': r'(\d+ )?RUNNING HEAD',
    'band': 'top',
    'pages': [1, 1],
    'type': 'Pagination',
    'subtype': 'Header',
}
NUM = {'label': 'page number', 'regex': r'\d+', 'band': 'top', 'pages': [1, 1], 'type': 'Pagination'}
FOLIO = dict(NUM, band='bottom')
BODY = [(10 + i, f'Body line {i} of the page.', 72, 720 - 14 * i, None) for i in range(8)]
IDS = [r[0] for r in BODY]


def tags(out):
    with pikepdf.open(out) as p:
        return [(str(k.S), [int(x) for x in k.K]) for k in p.Root.StructTreeRoot.K[0].K]


def go(tmp_path, monkeypatch, runs, tree, rules, others=()):
    """others: the head or page number of each page after the first, (text, y), in a tag of its own above or below the body."""
    pages = [runs] + [[(0, t, 72, y, None), *BODY] for t, y in others]
    tree = tree + [x for i in range(len(others)) for x in (('P', i + 2, [0]), ('P', i + 2, IDS))]
    rules = [dict(r, pages=[1, len(pages)]) for r in rules]
    log, out = apply(tmp_path, book(str(tmp_path / 's.pdf'), pages, tree), rules, monkeypatch)
    return log, out


def hid(out):
    """Artifact runs on each page."""
    with pikepdf.open(out) as p:
        n = len(p.pages)
    return [artifacts(out, i + 1) for i in range(n)]


def left(log):
    return [(x['page'], x['why']) for b in log['band_rules'] for x in b['left']]


def test_a_head_and_its_number_leave_the_paragraphs_tag(tmp_path, monkeypatch):
    runs = [(0, '46', 72, 760, None), (1, 'RUNNING', 100, 760, None), (2, 'HEAD', 160, 760, None), *BODY]
    log, out = go(tmp_path, monkeypatch, runs, [('P', 1, [0, 1, 2, *IDS])], [HEAD, NUM])
    assert artifacts(out) == 3 and tags(out) == [('/P', IDS)]
    assert [(x['page'], x['runs'], x['elements']) for x in log['band_lines_released']] == [(1, 3, ['P'])]
    assert not any('left visible' in d['what'] for d in log['deferred']) and not log['rejected']
    with pikepdf.open(out) as p:
        assert [
            i
            for i, x in enumerate(p.Root.StructTreeRoot.ParentTree.Nums[1])
            if x is not None and str(type(x)) != "<class 'NoneType'>"
        ] == IDS


HEADS = [('RUNNING HEAD', 760)] * 3  # the same head on the next three pages


def test_a_head_split_over_a_heading_of_its_own_and_the_paragraph(tmp_path, monkeypatch):
    runs = [(0, 'RUNNING', 72, 760, None), (1, 'HEAD', 140, 760, None), *BODY]
    log, out = go(tmp_path, monkeypatch, runs, [('H2', 1, [0]), ('P', 1, [1, *IDS])], [HEAD], HEADS)
    assert hid(out) == [2, 1, 1, 1] and tags(out) == [('/P', IDS)] * 4  # the emptied H2 is gone
    assert log['band_lines_released'][0]['elements'] == ['H2', 'P']


def test_a_folio_at_the_end_of_the_tag(tmp_path, monkeypatch):
    log, out = go(
        tmp_path,
        monkeypatch,
        [*BODY, (0, '46', 300, 40, None)],
        [('P', 1, [*IDS, 0])],
        [FOLIO],
        [('47', 40), ('48', 40)],
    )
    assert hid(out) == [1, 1, 1] and tags(out) == [('/P', IDS)] * 3 and not log['rejected']


def test_a_folio_in_the_other_band_than_its_neighbours(tmp_path, monkeypatch):
    """149r M2: a chapter's first page has its number at the foot, the pages after it in the head."""
    log, out = go(
        tmp_path,
        monkeypatch,
        [*BODY, (0, '46', 300, 40, None)],
        [('P', 1, [*IDS, 0])],
        [FOLIO, HEAD],
        [('47 RUNNING HEAD', 760), ('48 RUNNING HEAD', 760)],
    )
    assert hid(out) == [1, 1, 1] and [x['page'] for x in log['band_lines_released']] == [1]


@pytest.mark.parametrize('others', [[], [('1849', 40)], [('12', 40), ('13', 40), ('14', 40)], [('1848', 40)] * 3])
def test_a_number_the_pages_around_it_do_not_confirm_stays(tmp_path, monkeypatch, others):
    """149r M2: no numbers near it, one only, another sequence, or the same number again on every page."""
    log, out = go(tmp_path, monkeypatch, [*BODY, (0, '1848', 300, 40, None)], [('P', 1, [*IDS, 0])], [FOLIO], others)
    assert (
        hid(out) == [0] + [1] * len(others) and tags(out)[0] == ('/P', [*IDS, 0]) and not log.get('band_lines_released')
    )
    ((page, why),) = left(log)
    assert page == 1 and 'does not fit the page numbers' in why


def test_a_year_that_ends_a_paragraph_at_the_top_of_a_page_stays(tmp_path, monkeypatch):
    """149r M2: the paragraph runs over the page; its last word, a year, stands alone before a paragraph gap."""
    new = [(20 + i, f'New paragraph line {i}.', 72, 706 - 14 * i, None) for i in range(8)]
    pages = [
        [(0, '46', 72, 760, None), *BODY],
        [(0, '1848', 72, 740, None), *new],
        [(0, '48', 72, 760, None), *BODY],
        [(0, '49', 72, 760, None), *BODY],
    ]
    tree = [('P', 1, [0]), ('P', 1, [*IDS, ('mcr', 2, 0)]), ('P', 2, [r[0] for r in new])] + [
        x for q in (3, 4) for x in (('P', q, [0]), ('P', q, IDS))
    ]
    log, out = apply(tmp_path, book(str(tmp_path / 's.pdf'), pages, tree), [dict(NUM, pages=[1, 4])], monkeypatch)
    assert hid(out) == [1, 0, 1, 1] and not log.get('band_lines_released')
    ((page, why),) = left(log)
    assert page == 2 and 'does not fit the page numbers' in why
    with pikepdf.open(out) as p:
        assert int(p.Root.StructTreeRoot.K[0].K[0].K[-1].MCID) == 0  # the paragraph keeps its last word


def title(kind, y=730):
    """A chapter opener's one H1: a title whose first line has the running head's words, or a chapter number over its title."""
    first = 'RUNNING HEAD' if kind == 'title' else '3'
    body = [(m, t, x, yy - 120, e) for m, t, x, yy, e in BODY]
    return [(0, first, 200, y, None), (1, 'in the Kingdom', 200, 706, None), *body], [('H1', 1, [0, 1]), ('P', 1, IDS)]


@pytest.mark.parametrize(
    'kind, others',
    [('title', []), ('title', HEADS[:2]), ('number', []), ('number', [('4', 760), ('5', 760), ('6', 760)])],
)
def test_a_chapter_title_keeps_its_first_line(tmp_path, monkeypatch, kind, others):
    """149r M1: too few running heads to compare it with, or running heads that stand 30 pt higher."""
    runs, tree = title(kind)
    log, out = go(tmp_path, monkeypatch, runs, tree, [HEAD, NUM], others)
    assert (
        tags(out)[0] == ('/H1', [0, 1]) and hid(out) == [0] + [1] * len(others) and not log.get('band_lines_released')
    )
    whys = {w for p_, w in left(log) if p_ == 1}
    assert whys and all(
        ('part of a heading' if kind == 'title' or others else 'does not fit the page numbers') in w for w in whys
    ), whys


def test_a_title_in_larger_type_at_the_heads_height_keeps_its_first_line(tmp_path, monkeypatch):
    """Over 10 pt text it is kept as the section's title (test_band_titles.py); over 14 pt text, too close to its size for that, as a part
    of its heading."""
    runs, tree = title('title', 757)
    for text in (10, 14):
        src = book(
            str(tmp_path / f's{text}.pdf'),
            [runs] + [[(0, 'RUNNING HEAD', 72, 760, None), *BODY]] * 3,
            tree + [x for q in (2, 3, 4) for x in (('P', q, [0]), ('P', q, IDS))],
        )
        with pikepdf.open(src, allow_overwriting_input=True) as p:
            c = p.pages[0].obj.Contents
            c.write(
                c.read_bytes()
                .replace(b'/F1 10 Tf 200', b'/F1 16 Tf 200')
                .replace(b'/F1 10 Tf 72', b'/F1 %d Tf 72' % text)
            )
            p.save(src)
        log, out = apply(tmp_path, src, [dict(HEAD, pages=[1, 4])], monkeypatch)
        assert tags(out)[0] == ('/H1', [0, 1]) and hid(out) == [0, 1, 1, 1]
        if text == 10:
            assert [x['page'] for x in log['band_rules'][0]['titles']] == [1] and not left(log)
        else:
            assert 'titles' not in log['band_rules'][0] and 'part of a heading' in left(log)[0][1]


def test_chapter_openers_alike_do_not_speak_for_each_other(tmp_path, monkeypatch):
    """Four openers with the same first line at the same height, each in its H1: none is a running head."""
    runs, _ = title('title')
    tree = [x for q in (1, 2, 3, 4) for x in (('H1', q, [0, 1]), ('P', q, IDS))]
    log, out = apply(tmp_path, book(str(tmp_path / 's.pdf'), [runs] * 4, tree), [dict(HEAD, pages=[1, 4])], monkeypatch)
    assert hid(out) == [0] * 4 and tags(out) == [('/H1', [0, 1]), ('/P', IDS)] * 4 and len(left(log)) == 4


def test_a_running_head_inside_a_heading_leaves_it(tmp_path, monkeypatch):
    runs = [
        (0, 'RUNNING HEAD', 72, 760, None),
        (1, 'A real heading', 72, 706, None),
        *[(m, t, x, y - 40, e) for m, t, x, y, e in BODY],
    ]
    log, out = go(tmp_path, monkeypatch, runs, [('H1', 1, [0, 1]), ('P', 1, IDS)], [HEAD], HEADS)
    assert hid(out) == [1, 1, 1, 1] and tags(out)[:2] == [('/H1', [1]), ('/P', IDS)]
    assert [(x['page'], x['elements'], x['text']) for x in log['band_lines_released']] == [(1, ['H1'], 'RUNNING HEAD')]
    assert log['band_lines_released'][0]['heading'] and not log.get('band_lines_closed')


@pytest.mark.parametrize(
    'case', ['a year ends the paragraph', 'a row of numbers', 'a list label', 'spoken text', 'mid tag', 'half matched']
)
def test_what_stays_readable(tmp_path, monkeypatch, case):
    low = [(i, t, x, y - 575, e) for i, t, x, y, e in BODY]  # the text runs down to 47 pt from the bottom
    if case == 'a year ends the paragraph':
        runs, tree, rules = [*low, (0, '1945', 72, 33, None)], [('P', 1, [*IDS, 0])], [FOLIO]
    elif case == 'a row of numbers':
        runs, tree, rules = (
            [(0, '12', 72, 760, None), (1, '34', 140, 760, None), (2, '56', 200, 760, None), *BODY],
            [('P', 1, [0, 1, 2, *IDS])],
            [NUM],
        )
    elif case == 'a list label':
        runs, tree, rules = [(0, '46', 72, 760, None), *BODY], [('LBody', 1, [0, *IDS])], [NUM]
    elif case == 'spoken text':
        runs, tree, rules = [(0, '46', 72, 760, None), *BODY], [('P', 1, [0, *IDS], {'ActualText': 'forty-six'})], [NUM]
    elif case == 'mid tag':
        runs, tree, rules = [(0, '46', 72, 760, None), *BODY], [('P', 1, [*IDS[:3], 0, *IDS[3:]])], [NUM]
    else:
        runs, tree, rules = (
            [(0, 'RUNNING HEAD', 72, 760, None), (1, 'and more words', 180, 760, None), *BODY],
            [('P', 1, [0, 1, *IDS])],
            [HEAD],
        )
    log, out = go(tmp_path, monkeypatch, runs, tree, rules)
    assert (
        artifacts(out) == 0
        and tags(out) == [('/' + tree[0][0], list(tree[0][2]))]
        and not log.get('band_lines_released')
    )


def test_a_line_kept_because_its_tag_would_be_emptied_is_counted_once(tmp_path, monkeypatch):
    """149r M3, the later refusal: head and foot are the only text of one tag that another tag refers to, so the tag can't go
    and the head stays. The number, which had a Span of its own, is noted; the line is counted under the words rule only."""
    runs = [(0, '216', 72, 760, None), (1, 'RUNNING HEAD', 100, 760, None), (2, 'RUNNING FOOT', 72, 40, None), *BODY]
    src = book(str(tmp_path / 's.pdf'), [runs], [('P', 1, [('el', ('Span', 1, [0])), 1, 2]), ('P', 1, IDS)])
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        k = p.Root.StructTreeRoot.K[0].K
        k[1].Ref = pikepdf.Array([k[0]])
        p.save(src)
    rules = [
        dict(HEAD, regex='RUNNING HEAD'),
        NUM,
        dict(HEAD, label='running foot', regex='RUNNING FOOT', band='bottom'),
    ]
    log, out = apply(tmp_path, src, rules, monkeypatch)
    b1, b2, b3 = log['band_rules']
    assert artifacts(out) == 1 and b3['hidden'] == {'1': 1}
    assert len(b1['left']) == 1 and 'another part of the PDF points to its tag' in b1['left'][0]['why']
    assert not b2['left'] and b2['part'] == [{'page': 1, 'state': 'withdrawn', 'rules': [1]}]


def test_two_rules_that_match_one_run_leave_no_refusal(tmp_path, monkeypatch):
    """154r F1: each rule is refused by the shared tag first; the line then leaves it, so neither refusal stands."""
    rules = [HEAD, dict(HEAD, label='running head, again', regex=r'RUNNING \w+')]
    log, out = go(tmp_path, monkeypatch, [(0, 'RUNNING HEAD', 72, 760, None), *BODY], [('P', 1, [0, *IDS])], rules)
    assert artifacts(out) == 1 and tags(out) == [('/P', IDS)] and log['rejected'] == [] and left(log) == []


@pytest.mark.parametrize('kind', ['the heads of two pages', 'a head and a foot'])
@pytest.mark.parametrize('tag', ['P', 'H2'])
def test_a_tag_that_held_only_heads_goes_and_leaves_no_refusal(tmp_path, monkeypatch, tag, kind):
    """154r F1 and F4: every run of the tag is hidden, so the tag goes; no refusal stands, and a heading is recorded as removed."""
    two = kind == 'the heads of two pages'
    page = [(0, 'RUNNING HEAD', 72, 760, None), *BODY, (1, 'RUNNING FOOT', 72, 40, None)]
    tree = [
        (tag, 1, [0, ('mcr', 2, 0)] if two else [0, 1]),
        ('P', 1, IDS),
        ('P', 2, IDS),
        *([('P', 1, [1])] if two else [('P', 2, [0])]),
        ('P', 2, [1]),
    ]
    tree += [x for q in (3, 4, 5) for x in (('P', q, [0]), ('P', q, IDS), ('P', q, [1]))]
    rules = [
        dict(HEAD, pages=[1, 5]),
        dict(HEAD, label='running foot', regex='RUNNING FOOT', band='bottom', pages=[1, 5]),
    ]
    log, out = apply(tmp_path, book(str(tmp_path / 's.pdf'), [page] * 5, tree), rules, monkeypatch)
    assert hid(out) == [2] * 5 and tags(out) == [('/P', IDS)] * 5
    assert log['rejected'] == [] and left(log) == []
    got = log['band_lines_released']
    assert len(got) == 2 and all(x.get('heading_removed', False) is (tag == 'H2') for x in got)


def test_a_line_that_stays_keeps_its_refusal_and_says_its_tag_is_shared(tmp_path, monkeypatch):
    """154r F1 and F3: one tag owns the whole line, so the line isn't "split across tags"."""
    log, out = go(tmp_path, monkeypatch, [*BODY, (0, '1848', 300, 40, None)], [('P', 1, [*IDS, 0])], [FOLIO])
    assert hid(out) == [0] and len(log['rejected']) == 1
    x = log['rejected'][0]
    assert x['op'].startswith('artifact page number (') and x['page'] == 1  # the page of the tag it names (#227)
    assert left(log) == [(1, 'its tag holds other text too (the number does not fit the page numbers around it)')]


def refused(log):
    return [x['op'].split(' (')[0] for x in log['rejected']]


def test_a_refusal_of_one_tag_is_recorded_once_for_each_rule_name(tmp_path, monkeypatch):
    """208r L4: two rules of one name are refused by one tag, with another rule's refusal between them."""
    rules = [FOLIO, dict(FOLIO, label='year'), dict(FOLIO, regex=r'\d{4}')]
    log, out = go(tmp_path, monkeypatch, [*BODY, (0, '1848', 300, 40, None)], [('P', 1, [*IDS, 0])], rules)
    assert hid(out) == [0] and refused(log) == ['artifact page number', 'artifact year']


def rejecter():
    """(apply.py's reject, the list it writes), taken from its source (apply.py is a script: importing it would run it). No tag is on a page."""
    src = pathlib.Path(__file__).resolve().parent.parent.joinpath('apply.py').read_text(encoding='utf-8')
    fns = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in ('reject', 'op_page')]
    ns = {'log': {'rejected': []}, 're': re, 'eff_pg': {}}
    exec(compile(ast.Module(body=fns, type_ignores=[]), 'apply.py', 'exec'), ns)
    return ns['reject'], ns['log']['rejected']


def test_the_same_refusal_of_two_decisions_stays_two():
    """210r F5: only a refusal of one tag is merged with an earlier one."""
    reject, rows = rejecter()
    a, b = (
        reject('list', 'items do not all start with a number'),
        reject('list', 'items do not all start with a number'),
    )
    assert len(rows) == 2 and rows[0] is a and rows[1] is b


@pytest.mark.parametrize(
    'op, page',
    [
        ('untagged PDF 7 "x"', 7),
        ('off-page text PDF 12', 12),
        ('lang PDF 3 mcid 4', 3),
        ('alt 512 0', None),
        ('list', None),
        ('move_section "About PDF 9"', None),
    ],
)
def test_a_refused_decision_says_its_page(op, page):
    """#227: the page the decision's own words name, never one inside the book's text; a tag on no page gives none."""
    reject, _ = rejecter()
    assert reject(op, 'why').get('page') == page


def test_a_repeated_refusal_of_one_tag_returns_its_own_record():
    """210r F5: not the last one recorded, which can be another tag's."""
    reject, rows = rejecter()
    first = reject('artifact year (5 0)', 'holds other text', one_tag=True)
    other = reject('artifact year (6 0)', 'holds other text', one_tag=True)
    assert (
        reject('artifact year (5 0)', 'holds other text', one_tag=True) is first and len(rows) == 2 and rows[1] is other
    )


def test_one_refusal_for_two_runs_stays_while_one_of_them_is_read(tmp_path, monkeypatch):
    """208r L4: the number at the top leaves the tag, the year at the foot stays: the tag's one refusal is still true."""
    runs = [(0, '46', 72, 760, None), *BODY, (1, '1848', 300, 40, None)]
    log, out = go(tmp_path, monkeypatch, runs, [('P', 1, [0, *IDS, 1])], [NUM, FOLIO], [('47', 760), ('48', 760)])
    assert hid(out) == [1, 1, 1] and tags(out)[0] == ('/P', [*IDS, 1]) and refused(log) == ['artifact page number']


def test_a_refused_tag_decision_is_kept_when_a_rule_hides_the_line(tmp_path, monkeypatch):
    """208r condition 1: the work order names the paragraph itself as decoration, under the rule's own name. The head leaves the
    tag, so the rule's refusal goes; the paragraph is still read, so the refusal of that decision stays."""
    src = book(str(tmp_path / 's.pdf'), [[(0, 'RUNNING HEAD', 72, 760, None), *BODY]], [('P', 1, [0, *IDS])])
    with pikepdf.open(src) as p:
        obj = '{} {}'.format(*p.Root.StructTreeRoot.K[0].K[0].objgen)
    log, out = apply(tmp_path, src, [HEAD], monkeypatch, elements=[{'obj': obj, 'label': 'running head'}])
    assert hid(out) == [1] and tags(out) == [('/P', IDS)] and refused(log) == ['artifact running head']


def test_a_heading_that_keeps_words_is_not_recorded_as_removed(tmp_path, monkeypatch):
    """154r F4: the head has a Span of its own inside the heading: the Span goes, the heading stays."""
    runs = [
        (0, 'RUNNING', 72, 760, None),
        (2, 'HEAD', 140, 760, None),
        (1, 'A real heading', 72, 706, None),
        *[(m, t, x, y - 40, e) for m, t, x, y, e in BODY],
    ]
    log, out = go(
        tmp_path, monkeypatch, runs, [('H1', 1, [('el', ('Span', 1, [0])), 2, 1]), ('P', 1, IDS)], [HEAD], HEADS
    )
    assert hid(out) == [2, 1, 1, 1] and tags(out)[0] == ('/H1', [1])
    (x,) = log['band_lines_released']
    assert x['heading'] and 'heading_removed' not in x


@pytest.mark.parametrize(
    'others, out_', [([('- 47 -', 40), ('- 48 -', 40)], True), ([('- 12 -', 40), ('- 13 -', 40)], False)]
)
def test_a_number_between_dashes_is_read_on_the_pages_around_it(tmp_path, monkeypatch, others, out_):
    """154r F2: the first and last word of "- 47 -" are its dashes."""
    log, out = go(
        tmp_path,
        monkeypatch,
        [*BODY, (0, '- 46 -', 300, 40, None)],
        [('P', 1, [*IDS, 0])],
        [dict(FOLIO, regex=r'- \d+ -')],
        others,
    )
    assert (
        hid(out) == [int(out_), 1, 1]
        and tags(out)[0] == ('/P', IDS if out_ else [*IDS, 0])
        and bool(log['rejected']) is not out_
    )


def form(b_text):
    ops = [f'/P <</MCID {m}>> BDC BT /F1 9 Tf {x} {y} Td ({t}) Tj ET EMC' for m, t, x, y, _ in b_text]
    return '\n'.join(ops)


FRUNS = [(0, '46', 72, 760, None), (1, 'RUNNING HEAD', 100, 760, None), *BODY]


def test_inside_a_form_the_five_checks_hold(tmp_path):
    b = Book([{'form': form(FRUNS)}])
    p = b.el('P', 1, [b.stm(1, r[0]) for r in FRUNS])
    for r in FRUNS:
        b.index(100, r[0], p)
    src, out, log, v = apply_verify(tmp_path, b, {'artifacts': {'text_rules': [HEAD, NUM]}})
    assert five(v) and v['tree']['kids_not_drawn'] == 0 and len(log['band_lines_released']) == 1
    with pikepdf.open(out) as pdf:
        assert slot(pdf, 100, 0) is None and slot(pdf, 100, 1) is None and slot(pdf, 100, 10) is not None
        assert [int(k.MCID) for k in pdf.Root.StructTreeRoot.K[0].K[0].K] == IDS


def test_a_head_alone_in_its_tags_inside_a_form_is_hidden_whole(tmp_path):
    """149r L2: a line split over a Span and its P, all of it in a form, is closed as on a page: the P goes."""
    b = Book([{'form': form(FRUNS)}])
    p = b.el('P', 1, [b.stm(1, 1)])
    sp = b.pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Span, P=p, Pg=b.pdf.pages[0].obj)
    )
    sp.K = pikepdf.Array([b.stm(1, 0)])
    p.K = pikepdf.Array([sp, *p.K])
    q = b.el('P', 1, [b.stm(1, i) for i in IDS])
    b.index(100, 0, sp)
    b.index(100, 1, p)
    for i in IDS:
        b.index(100, i, q)
    src, out, log, v = apply_verify(tmp_path, b, {'artifacts': {'text_rules': [HEAD]}})
    assert (
        five(v)
        and [(x['element'], x['runs']) for x in log['band_lines_closed']] == [('P', 2)]
        and not log.get('band_lines_released')
    )
    with pikepdf.open(out) as pdf:
        assert len(pdf.Root.StructTreeRoot.K[0].K) == 1 and slot(pdf, 100, 0) is None and slot(pdf, 100, 1) is None


def test_a_form_drawn_on_two_pages_is_not_changed(tmp_path):
    b = Book([{'form': form(FRUNS)}, {'content': 'BT /F1 9 Tf 72 500 Td /P <</MCID 0>> BDC (Second page) Tj EMC ET'}])
    b.pdf.pages[1].obj.Resources.XObject = pikepdf.Dictionary(Fm0=b.forms[0])
    b.pdf.pages[1].obj.Contents = b.pdf.make_stream(
        b'BT /F1 9 Tf 72 500 Td /P <</MCID 0>> BDC (Second page) Tj EMC ET\nq /Fm0 Do Q'
    )
    p = b.el('P', 1, [b.stm(1, r[0]) for r in FRUNS])
    q = b.el('P', 2, [0])
    b.index(1, 0, q)
    for r in FRUNS:
        b.index(100, r[0], p)
    src, out, log, v = apply_verify(tmp_path, b, {'artifacts': {'text_rules': [HEAD, NUM]}})
    assert not any('artifact' in k for k in log['applied']) and not log.get('band_lines_released')
    assert any('left visible' in d['what'] for d in log['deferred'])


def test_the_page_number_report_keeps_its_own_distance():
    """147b C, 212b: rules reach a first line 4 pt out of true (a skewed scan); a lone number is the first line only within 2 pt."""

    def line(top):
        return pagenums.zone_line(
            [{'text': '7', 'x0': 0, 'top': top, 'bottom': top + 9, 'size': 9}], 1, 0, 792, (80, None)
        )

    assert bands.EDGE_TOL == 4.0 and line(81.9)['first'] and not line(82.5)['first']
    assert (
        bands.reach('top', 83.5, 0, 792, (80, None)) == 'zone' and bands.reach('top', 84.5, 0, 792, (80, None)) is None
    )
