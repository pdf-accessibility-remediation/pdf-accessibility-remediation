"""#227 (224b H-1, 225r C1-C3): running heads on pages no hiding rule covers are hidden when the line is surely one: a hidden head's words
with the page's own number, the same head shortly before, or words no rule names that repeat at the hidden heads' height. A title, a body
line, a caption and anything the AI or a person decided stay. Made-up books and lines, no book content.

    python -m pytest tests/test_more_heads.py -q
"""

import contextlib, io, json, os, runpy, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import bandlines  # noqa: E402
from test_band_rules import PIPE, artifacts, book  # noqa: E402
from test_band_whole_lines import report  # noqa: E402

TOWN = {'label': 'town', 'regex': r'(?i:the old town)( \d+)?', 'band': 'top', 'type': 'Pagination', 'subtype': 'Header'}


def ln(page, text, at=30, size=10, under=20, **more):
    return {**bandlines.line([{'text': c, 'size': size} for c in text], text, page, at), 'under': under, **more}


HIDDEN = [ln(p, f'The Old Town {p - 4}') for p in range(11, 21)]  # the printed number is the PDF page less 4


def found(seen, hidden=HIDDEN, body=10):
    return {x['page']: why for x, why in bandlines.more_heads(seen, hidden, lambda _p: body)}


def test_the_three_cases():
    assert found([ln(40, 'The Old Town 36')]) == {40: 'number'}
    assert found([ln(22, 'The Old Town')]) == {22: 'before'}
    assert found([ln(40, 'The Garden 36'), ln(42, 'The Garden 38')]) == {40: 'repeats', 42: 'repeats'}
    assert found([ln(40, 'The Garden'), ln(42, 'The Garden 38')]) == {42: 'repeats'}  # page 40 could be its title


def test_a_title_near_a_repeated_head_stays():
    """227r F2: without its page's number, a line no rule names needs what 'before' needs: the same capitals and text below it."""
    head = [ln(38, 'THE GARDEN 34'), ln(40, 'THE GARDEN 36')]
    assert (
        found([*head, ln(42, 'The Garden')])
        == {38: 'repeats', 40: 'repeats'}
        == found([*head, ln(42, 'THE GARDEN', under=3)])
    )
    assert found([*head, ln(42, 'THE GARDEN', under=4)]) == {38: 'repeats', 40: 'repeats', 42: 'repeats'}
    assert found([*head, ln(42, 'The Garden 38', under=2)]) == {
        38: 'repeats',
        40: 'repeats',
        42: 'repeats',
    }  # its page's own number says enough


@pytest.mark.parametrize(
    'page,text',
    [
        (5, 'CHAPTER 1'),
        (11, 'LESSON 7'),
        (34, 'TABLE 30'),
        (34, '30 The Garden'),
        (34, '30 boats left the harbor that winter'),
    ],
)
def test_the_pages_own_number_is_never_enough(page, text):
    """225r C1: a line no rule names must also come back on another page."""
    assert found([ln(page, text)]) == {}


def test_a_labels_number_is_not_the_pages():
    """225r C1: "LESSON 7" twice around printed page 7 is a label over two pages, not a head with its page's number."""
    assert found([ln(11, 'LESSON 7'), ln(12, 'LESSON 7')]) == {}
    assert (
        found([ln(11, 'LESSON 7'), ln(12, 'LESSON 8')]) == {}
    )  # one-page lessons that happen to share the page numbers
    assert found([ln(36, 'Rain by Month 32'), ln(37, 'Rain by Month 33')]) == {36: 'repeats', 37: 'repeats'}
    assert found([ln(36, 'Table 9 Rain 32'), ln(37, 'Table 9 Rain 33')]) == {}  # a caption over a table's next page


def test_only_the_books_main_page_offset_counts():
    """225r C1: three misread numbers agree on a second offset, by which "The Old Town 5" would be PDF 117's own number."""
    wrong = [ln(p, f'The Old Town {p - 112}') for p in (113, 114, 115)]
    assert bandlines.main_offset(HIDDEN + wrong) == -4 and found([ln(130, 'The Old Town 18')], HIDDEN + wrong) == {}
    assert bandlines.main_offset(HIDDEN[:2]) is None and found([ln(40, 'The Old Town 36')], HIDDEN[:2]) == {}


@pytest.mark.parametrize(
    'text,own',
    [
        ('The Old Town 1 88', True),
        ('The Old Town i88', True),
        ('188 The Old Town', True),
        ('The Old Town 189', False),
        ('The Old Town', False),
    ],
)
def test_a_misread_page_number_is_still_the_pages(text, own):
    assert bandlines.without_page(ln(192, text), -4)[1] == own


def test_a_title_stays_for_its_type_place_and_capitals():
    """225r C2: the line is compared with the heads that are hidden, and page 40 with its own text."""
    assert found([ln(40, 'The Old Town 36', size=14)]) == {} and found(
        [ln(40, 'The Old Town 36', size=14)], body=12
    ) == {40: 'number'}
    assert (
        found([ln(22, 'The Old Town', size=12)]) == {}
        and found([ln(22, 'THE OLD TOWN')]) == {}
        and found([ln(22, 'The Old Town', under=3)]) == {}
    )
    assert (
        found([ln(40, 'The Old Town 36', at=40)]) == {} and found([ln(26, 'The Old Town')]) == {}
    )  # another height; six pages later
    assert found([ln(40, 'The Garden 36', size=12), ln(42, 'The Garden 38', size=12)]) == {}


def test_a_head_after_an_added_one_is_added_too():
    assert found([ln(p, 'The Old Town') for p in (23, 26, 29, 40)]) == {23: 'before', 26: 'before', 29: 'before'}


def test_what_the_file_hid_already_counts_only_beside_a_rules_words():
    already = [ln(30, 'The Old Town 26', already=True), ln(30, 'The Garden 26', already=True)]
    assert found([ln(32, 'The Old Town'), ln(33, 'The Garden')], HIDDEN + already) == {32: 'before'}
    assert found([ln(32, 'The Old Town')]) == {}


def run(tmp_path, src, order, monkeypatch, name='out', ai=None):
    d = tmp_path / name
    d.mkdir()
    out = d / 'out.pdf'
    (d / 'workorder.json').write_text(json.dumps({'schema': 'workorder/0.2', **order}))
    if ai is not None:
        (d / 'workorder.ai.json').write_text(json.dumps({'schema': 'workorder/0.2', **ai}))
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', str(src), str(d / 'workorder.json'), str(out)])
    monkeypatch.syspath_prepend(PIPE)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(PIPE, 'apply.py'), run_name='__main__')
    log = json.load(open(str(out) + '.log.json', encoding='utf-8'))
    assert not log['failed']
    return log, out


def town(tmp_path, tops, types=None):
    """One page per top line, over five lines of text; each line in its own tag. The tag of page p's top line is object `tag(src, p)`."""
    pages, tree = [], []
    for i, t in enumerate(tops, 1):
        runs = [(0, t, 72, 760, None)] + [
            (j + 1, f'Body text number {j} of page {i}.', 72, 600 - 60 * j, None) for j in range(5)
        ]
        pages.append(runs)
        tree += [((types or {}).get(i, 'P') if r[0] == 0 else 'P', i, [r[0]]) for r in runs]
    return book(str(tmp_path / 'town.pdf'), pages, tree)


def tag(src, page):
    import pikepdf

    with pikepdf.open(src) as p:
        k = p.Root.StructTreeRoot.K[0].K
        return next('{} {}'.format(*e.objgen) for e in k if e.Pg.objgen == p.pages[page - 1].obj.objgen)


TOPS = (
    [f'The Old Town {i}' for i in range(1, 11)]
    + ['The Old Town 11', 'The Old Town']
    + ['The Garden 13', 'The Garden 14']
)


def order(**more):
    return {'artifacts': {'text_rules': [dict(TOWN, pages=[1, 10])]}, **more}


def added(log):
    return {x['page']: x['why'] for x in log.get('heads_added') or []}


def test_the_lines_are_hidden_and_logged_and_the_rules_results_stay_theirs(tmp_path, monkeypatch):
    src = town(tmp_path, TOPS)
    log, out = run(tmp_path, src, order(), monkeypatch)
    assert added(log) == {11: 'number', 12: 'before', 13: 'repeats', 14: 'repeats'}
    assert [artifacts(out, p) for p in range(1, 15)] == [1] * 14
    (b,) = log['band_rules']
    assert (
        b['hidden'] == {str(p): 1 for p in range(1, 11)}
        and 'outside' not in b
        and not log['deferred']
        and not log['rejected']
    )
    assert all(
        max(x['rules'], default=1) == 1 for k in ('band_lines_closed', 'band_lines_released') for x in log.get(k) or []
    )
    monkeypatch.setenv('APPLY_MORE_HEADS', 'off')
    log, out = run(tmp_path, src, order(), monkeypatch, 'off')
    assert (
        'heads_added' not in log
        and [artifacts(out, p) for p in (10, 11, 12, 13)] == [1, 0, 0, 0]
        and [x['page'] for x in log['band_rules'][0]['outside']] == [11, 12]
    )


def test_a_line_the_work_order_makes_a_heading_stays(tmp_path, monkeypatch):
    """225r C3: by its tag, by its style, and when only the AI's own version said so."""
    src = town(tmp_path, TOPS, {12: 'Subhead'})
    up = {'retype': [{'obj': tag(src, 11), 'type': 'H2'}]}
    assert set(added(run(tmp_path, src, order(**up), monkeypatch, 'a')[0])) == {12, 13, 14}
    assert set(added(run(tmp_path, src, order(rolemap={'Subhead': 'H2'}), monkeypatch, 'b')[0])) == {11, 13, 14}
    assert set(added(run(tmp_path, src, order(reviewed_by='Kim'), monkeypatch, 'c', ai=order(**up))[0])) == {12, 13, 14}


def test_an_exclusion_and_a_rule_a_person_took_away_stand(tmp_path, monkeypatch):
    src = town(tmp_path, TOPS)
    left_out = dict(TOWN, regex=r'(?!The Old Town 11$)(?i:the old town)( \d+)?', pages=[1, 11])
    log, _ = run(tmp_path, src, {'artifacts': {'text_rules': [left_out]}}, monkeypatch, 'a')
    assert set(added(log)) == {12, 13, 14}
    garden = dict(TOWN, label='garden', regex=r'The Garden \d+', pages=[13, 14])
    ai = {'artifacts': {'text_rules': [dict(TOWN, pages=[1, 10]), garden]}}
    log, _ = run(tmp_path, src, order(reviewed_by='Kim'), monkeypatch, 'b', ai=ai)
    assert set(added(log)) == {11, 12}


def test_nothing_is_added_when_the_ais_own_order_is_not_there(tmp_path, monkeypatch):
    """227r F3: reviewed, so a person may have taken a rule away, and which one isn't known."""
    src = town(tmp_path, TOPS)
    assert added(run(tmp_path, src, order(reviewed_by='Kim'), monkeypatch, 'a')[0]) == {}
    assert set(added(run(tmp_path, src, order(reviewed_by='Kim'), monkeypatch, 'b', ai=order())[0])) == {11, 12, 13, 14}


def test_the_report_names_every_added_line(tmp_path):
    """225r C3: the page, the text and the case; the lines no rule names are said to be so, and none is cut off."""
    many = [{'page': 1, 'text': f'The Garden {i}', 'why': 'repeats'} for i in range(20)]
    log = {
        'heads_added': [
            {'page': 1, 'text': 'The Old Town 1', 'why': 'number'},
            {'page': 2, 'text': 'The Old Town', 'why': 'before', 'heading': True},
            *many,
            {'page': 2, 'text': 'The Old Mill', 'why': 'number', 'read': True},
        ]
    }
    md, rec = report(tmp_path, [dict(TOWN, pages=[1, 2])], log)
    assert (
        '- Running heads on pages no rule covers: 22 more lines were hidden by the pipeline.' in md
        and rec['apply']['heads_added'] == log['heads_added']
    )
    assert (
        'with the page\'s own number (1): PDF 1 "The Old Town 1".' in md
        and 'without a page number (1): PDF 2 "The Old Town".' in md
    )
    assert 'No rule in the work order names these words.' in md and all(f'"The Garden {i}"' in md for i in range(20))
    assert '1 of these lines was part of a heading' in md and 'could touch other text (1): PDF 2 "The Old Mill".' in md
