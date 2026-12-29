"""A running head that OCR drew word by word is hidden as a whole line by a rule without a band (lib/apply_hiding.py, _hide_whole_lines), and
nothing else is. Made-up books, no book content.

    python -m pytest tests/test_ocr_split_heads.py -q
"""

import hashlib

import pikepdf
import pypdfium2 as pdfium
import pytest

from lib import autoclear, textpages
from test_band_rules import apply, artifacts, book
from test_hidden_lines_list import chosen, offered, on, press
from test_unhidden_heads import types_on

RULE = {
    'label': 'running head, chapter',
    'regex': r'\d* ?Harbor Days ?\d*',
    'pages': [2, 9],
    'band': 'any',
    'type': 'Pagination',
    'subtype': 'Header',
}
WORDS = [('Harbor', 72), ('Days', 108)]
TITLE = [(24, 700, ['Harbor Days'])]
BODY = 'Body text number {} of the page, long enough to read.'
ALL = [*range(2, 10)]


def page_of(page, words=None, y=760, size=10, tag='P', tags='one', number=True, more=(), body=4):
    """(the runs of a page, its tags). words: the head's, each a run at its x. tags: 'one' for the whole line, 'each' run its own, 'body' (the tag holds a
    line of the text too), 'untagged' (its last run has none), 'inside' (the line stands in a tag of the type `tag`, in a P). more: (runs, tags) besides."""
    line = [(i, text, x, y, {'_size': size}) for i, (text, x) in enumerate(words or WORDS)]
    line += [(len(line), str(page + 10), 500, y, {'_size': size})] if number else []
    mine = [r[0] for r in line]
    text = [(20 + j, BODY.format(j), 72, 600 - 60 * j, None) for j in range(body)]
    tree = {
        'one': [(tag, page, mine)],
        'each': [(tag, page, [m]) for m in mine],
        'body': [(tag, page, [*mine, 20])],
        'untagged': [(tag, page, mine[:-1])],
        'inside': [(tag, page, [('el', ('P', page, mine))])],
    }[tags]
    rest = [('P', page, [r[0]]) for r in text if not (tags == 'body' and r[0] == 20)]
    return [*line, *text, *(more[0] if more else ())], [*tree, *(more[1] if more else ()), *rest]


def book_of(tmp_path, titles=TITLE, change=None, name='book', n=9, **every):
    """n pages. PDF 1 has the chapter's title, one entry (size, y, lines) for each heading, a line of a title as one run. Every other page has the head
    of page_of(): `every` for all of them, `change` {page: ...} for one, None there for a page without a head."""
    runs, tree, at = [], [], 0
    for size, y, lines in titles:
        runs += [(at + i, text, 72, y - i * 1.2 * size, {'_size': size}) for i, text in enumerate(lines)]
        tree.append(('H1', 1, [*range(at, at + len(lines))]))
        at += len(lines)
    pages = [[*runs, (20, BODY.format(0), 72, 500, None)]]
    tree.append(('P', 1, [20]))
    for page in range(2, n + 1):
        how = {**every, **((change or {}).get(page) or {})}
        runs, tags = page_of(page, **how)
        pages.append(runs)
        tree += tags
    return book(str(tmp_path / f'{name}.pdf'), pages, tree)


def hidden_on(out, pages=range(1, 10)):
    """{page: how many of its runs are decoration}, for the pages that have any."""
    return {p: n for p in pages if (n := artifacts(out, p))}


def look(pdf):
    return [p.render(scale=0.5).to_numpy().tobytes() for p in pdfium.PdfDocument(str(pdf))]


def whole(pages=ALL, runs=3):
    return dict.fromkeys(pages, runs)


def without(*pages):
    return whole([p for p in ALL if p not in pages])


def refused(log):
    return {(x['page'], x['why']) for x in log.get('text_rules_refused') or []}


def missed(log):
    return [d for d in log['deferred'] if 'was not hidden' in d['what']]


def unhidden(log):
    return [d['pages'] for d in log['deferred'] if 'could not be hidden' in d['what']]


# ------------------------------------------------------------------ what is hidden
@pytest.mark.parametrize('tag, tags', [('P', 'one'), ('P', 'each'), ('H2', 'one')])
def test_every_page_of_a_head_drawn_word_by_word_is_hidden(tmp_path, monkeypatch, tag, tags):
    src = book_of(tmp_path, tag=tag, tags=tags)
    log, out = apply(tmp_path, src, [RULE], monkeypatch)
    assert hidden_on(out) == whole() and look(out) == look(src)
    assert all(types_on(out, p) == ['P'] * 4 for p in ALL) and types_on(out, 1) == ['H1', 'P']
    assert [(x['page'], x['text'], x['card']) for x in log['hidden_lines']] == [
        (p, f'Harbor Days {p + 10}', 1) for p in ALL
    ]
    assert not missed(log) and not unhidden(log) and not refused(log) and not log['failed'] and not log['rejected']


def test_a_foot_drawn_word_by_word_is_hidden_at_the_bottom(tmp_path, monkeypatch):
    src = book_of(tmp_path, y=30)
    assert hidden_on(apply(tmp_path, src, [{**RULE, 'subtype': 'Footer'}], monkeypatch)[1]) == whole()
    log, out = apply(tmp_path, src, [RULE], monkeypatch, 'head')  # a Header rule looks at the top
    assert hidden_on(out) == {} and missed(log)


def test_a_space_that_is_a_run_of_its_own_goes_with_its_line(tmp_path, monkeypatch):
    src = book_of(tmp_path, words=[('Harbor', 72), (' ', 104), ('Days', 108)], tags='each')
    _log, out = apply(tmp_path, src, [RULE], monkeypatch)
    assert hidden_on(out) == whole(runs=4) and types_on(out, 4) == ['P'] * 4


def test_a_page_number_rule_for_the_foot_takes_nothing_back(tmp_path, monkeypatch):
    """A rule with a band has every line of its pages settled whole: the head's runs count as named there too."""
    foot = [([(15, str(p + 10), 290, 30, None)], [('P', p, [15])]) for p in ALL]
    src = book_of(tmp_path, change={p: {'more': m} for p, m in zip(ALL, foot)}, number=False)
    number = {'label': 'page number', 'regex': r'\d+', 'pages': [2, 9], 'band': 'bottom', 'type': 'Pagination'}
    for name, rules in (('one', [RULE, number]), ('two', [number, RULE])):
        log, out = apply(tmp_path, src, rules, monkeypatch, name)
        assert hidden_on(out) == whole() and not log.get('band_lines_released') and not missed(log)


# ------------------------------------------------------------------ only a rule for running heads or feet, without a band
@pytest.mark.parametrize(
    'change', [{'type': 'Layout'}, {'subtype': 'Watermark'}, {'subtype': None}, {'regex': r'(?!Harbor)[\w ]+'}]
)
def test_another_rule_hides_no_whole_line(tmp_path, monkeypatch, change):
    rule = {k: v for k, v in {**RULE, **change}.items() if v is not None}
    log, out = apply(tmp_path, book_of(tmp_path), [rule], monkeypatch)
    assert hidden_on(out) == {} and missed(log)


def test_only_the_pages_of_the_rule_are_looked_at(tmp_path, monkeypatch):
    _log, out = apply(tmp_path, book_of(tmp_path), [{**RULE, 'pages': [4, 6]}], monkeypatch)
    assert hidden_on(out) == whole([4, 5, 6])


# ------------------------------------------------------------------ only the page's outermost line, read as it is printed
ABOVE = [(15, 'A letter from the harbor', 72, 778, None)], [('P', 5, [15])]


@pytest.mark.parametrize(
    'change',
    [
        {'y': 400, 'body': 2},
        {'y': 735, 'more': ABOVE},
        {'number': False, 'words': [('Harbor Days are over and', 72), ('the boats lie still', 300)]},
    ],
    ids=['in the middle of the page', 'the second line', 'a line of the text'],
)
def test_a_line_of_the_page_itself_stays(tmp_path, monkeypatch, change):
    log, out = apply(tmp_path, book_of(tmp_path, change={5: change}), [RULE], monkeypatch)
    assert hidden_on(out) == without(5) and not missed(log) and not unhidden(log)


def test_the_words_of_a_tag_on_two_lines_are_no_line(tmp_path, monkeypatch):
    """The rule names what the tag says, but no line of the page says it."""
    two = {
        'words': [('Harbor', 72)],
        'number': False,
        'tags': 'one',
        'more': ([(1, 'Days', 72, 745, None)], [('P', 5, [1])]),
    }
    src = book_of(tmp_path, change={5: two})
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        first, second = [k for k in doc.K if k.Pg.objgen == pdf.pages[4].obj.objgen][:2]
        first.K = pikepdf.Array([0, 1])
        doc.K = pikepdf.Array([k for k in doc.K if k.objgen != second.objgen])
        pdf.Root.StructTreeRoot.ParentTree.Nums[9][1] = first
        pdf.save(src)
    _log, out = apply(tmp_path, src, [RULE], monkeypatch)
    assert hidden_on(out) == without(5) and types_on(out, 5)[0] == 'P'


# ------------------------------------------------------------------ nothing else on the line or in its tags
@pytest.mark.parametrize(
    'change, why',
    [
        ({'tags': 'body'}, 'hold'),
        ({'tags': 'untagged'}, 'no tag of its own'),
        ({'tag': 'Table', 'tags': 'inside'}, 'part of a table'),
        ({'tag': 'Note', 'tags': 'inside'}, 'part of a table, a list of contents, a link, a note'),
        ({'more': ([('art', 'x', 300, 760, None)], [])}, 'hidden already'),
    ],
    ids=['a line of the text in its tag', 'a run without a tag', 'a table', 'a note', 'a part hidden before'],
)
def test_a_line_that_is_not_all_its_own_stays_and_is_named(tmp_path, monkeypatch, change, why):
    log, out = apply(tmp_path, book_of(tmp_path, change={5: change}), [RULE], monkeypatch)
    before = 1 if 'more' in change else 0
    assert hidden_on(out) == {**without(5), **({5: before} if before else {})}
    ((page, said),) = refused(log)
    assert page == 5 and why in said and unhidden(log) == [[5]] and not missed(log)


@pytest.mark.parametrize('key', ['Alt', 'ActualText', 'E'])
def test_a_tag_with_spoken_text_of_its_own_stays(tmp_path, monkeypatch, key):
    src = book_of(tmp_path)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        tag = next(k for k in pdf.Root.StructTreeRoot.K[0].K if k.Pg.objgen == pdf.pages[4].obj.objgen)
        tag[f'/{key}'] = pikepdf.String('Harbor Days')
        pdf.save(src)
    log, out = apply(tmp_path, src, [RULE], monkeypatch)
    assert hidden_on(out) == without(5) and unhidden(log) == [[5]]


def test_what_the_rule_leaves_out_stays(tmp_path, monkeypatch):
    """An exclusion is written for the page where the same words are no running head."""
    _log, out = apply(
        tmp_path, book_of(tmp_path), [{**RULE, 'regex': r'(?!Harbor Days 15)\d* ?Harbor Days ?\d*'}], monkeypatch
    )
    assert hidden_on(out) == without(5)


# ------------------------------------------------------------------ what a person or the work order says
def test_a_line_that_a_person_keeps_readable_stays(tmp_path, monkeypatch):
    src = book_of(tmp_path)
    log, _out = apply(tmp_path, src, [RULE], monkeypatch)
    keep = chosen(offered(log), press(on(offered(log), 5)))['keep_lines']
    log, out = apply(tmp_path, src, [RULE], monkeypatch, 'kept', keep_lines=keep, reviewed_by='Kim')
    assert hidden_on(out) == without(5) and types_on(out, 5) == ['P'] * 5
    assert log['lines_kept'][0]['found'] and not refused(log) and not unhidden(log) and not missed(log)


def test_the_only_line_of_a_rule_kept_by_a_person_is_no_miss(tmp_path, monkeypatch):
    src = book_of(tmp_path)
    log, _out = apply(tmp_path, src, [RULE], monkeypatch)
    keep = chosen(offered(log), press(on(offered(log), 5)))['keep_lines']
    log, out = apply(
        tmp_path, src, [{**RULE, 'pages': [5, 5]}], monkeypatch, 'kept', keep_lines=keep, reviewed_by='Kim'
    )
    assert 5 not in hidden_on(out) and not missed(log)


@pytest.mark.parametrize(
    'more',
    [lambda obj: {'headings_kept': [obj]}, lambda obj: {'retype': [{'obj': obj, 'type': 'H3'}]}],
    ids=['kept', 'given a level'],
)
def test_a_heading_that_the_work_order_names_stays(tmp_path, monkeypatch, more):
    src = book_of(tmp_path, change={5: {'tag': 'H2', 'words': [('Harbor', 72), ('Days', 108)]}})
    with pikepdf.open(src) as pdf:
        tag = next(k for k in pdf.Root.StructTreeRoot.K[0].K if str(k.S) == '/H2')
        obj = f'{tag.objgen[0]} {tag.objgen[1]}'
    _log, out = apply(tmp_path, src, [RULE], monkeypatch, **more(obj))
    assert hidden_on(out) == without(5) and types_on(out, 5)[0] in ('H2', 'H3')


# ------------------------------------------------------------------ only one of the book's running heads
def test_a_title_in_large_type_with_the_heads_words_stays(tmp_path, monkeypatch):
    """The chapter opens on PDF 4, inside the rule's pages, with its title at the top of the page. The heads come after it."""
    title = {
        'words': [('Harbor', 72), ('Days', 150)],
        'size': 21,
        'y': 740,
        'tag': 'H2',
        'number': False,
    }
    before = {'words': [('Opening', 72), ('Words', 116)]}
    src = book_of(tmp_path, titles=[(24, 700, ['The Coast'])], change={2: before, 3: before, 4: title})
    log, out = apply(tmp_path, src, [RULE], monkeypatch)
    assert hidden_on(out) == whole([5, 6, 7, 8, 9]) and types_on(out, 4)[0] == 'H2'
    assert [page for page, _why in refused(log)] == [4]


def test_a_line_that_comes_back_nowhere_is_no_running_head(tmp_path, monkeypatch):
    trees = 'Aspen Birch Cedar Date Elm Fir Gum Hazel'.split()
    others = {p: {'words': [(tree, 72), ('Lane', 120)]} for p, tree in zip(ALL, trees)}
    others[5] = {'number': False}
    log, out = apply(tmp_path, book_of(tmp_path, change=others), [RULE], monkeypatch)
    assert hidden_on(out) == {} and [d['pages'] for d in missed(log)]


# ------------------------------------------------------------------ the first page of a head
# No page number stands beside these heads: with one that counts with the pages, the first page shows by itself that it is a head.
@pytest.mark.parametrize(
    'titles',
    [
        TITLE,
        [(24, 700, ['Harbor', 'Days'])],
        [(24, 700, ['Chapter 2', 'Harbor Days'])],
        [(24, 700, ['HARBOR DAYS'])],
    ],
    ids=['one line', 'two lines', 'below its number', 'in capitals'],
)
def test_the_first_page_goes_too_when_the_title_stands_before_it(tmp_path, monkeypatch, titles):
    _log, out = apply(tmp_path, book_of(tmp_path, titles, number=False), [RULE], monkeypatch)
    assert hidden_on(out) == whole(runs=2)


def test_the_first_page_goes_by_its_number_without_a_title(tmp_path, monkeypatch):
    src = book_of(tmp_path, [(24, 700, ['The Coast'])])
    assert hidden_on(apply(tmp_path, src, [RULE], monkeypatch)[1]) == whole()


@pytest.mark.parametrize(
    'titles, change, stay',
    [
        ([(24, 700, ['The Coast'])], None, [2]),
        ([(24, 700, ['Harbor Days and Nights'])], None, [2]),
        ([(11, 700, ['Harbor Days'])], None, [2]),
        (TITLE, {2: {'size': 14}}, [2]),
        (TITLE, {2: {'y': 740}}, [2, 3]),  # PDF 3 is then the first at its height, and not the rule's first page
        (TITLE, {2: {'words': [('HARBOR', 72), ('DAYS', 118)]}}, [2]),
    ],
    ids=['another title', 'longer title', 'small title', 'larger head', 'lower head', 'head in capitals'],
)
def test_the_first_page_stays_when_anything_differs(tmp_path, monkeypatch, titles, change, stay):
    rule = {**RULE, 'regex': r'(?i:\d* ?Harbor Days ?\d*)'}
    log, out = apply(tmp_path, book_of(tmp_path, titles, change, number=False), [rule], monkeypatch)
    assert hidden_on(out) == whole([p for p in ALL if p not in stay], runs=2) and unhidden(log) == [stay]


def test_a_title_in_ordinary_text_is_no_heading_to_go_by(tmp_path, monkeypatch):
    src = book_of(tmp_path, number=False)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.Root.StructTreeRoot.K[0].K[0].S = pikepdf.Name.P
        pdf.save(src)
    assert hidden_on(apply(tmp_path, src, [RULE], monkeypatch)[1]) == whole(ALL[1:], runs=2)


# ------------------------------------------------------------------ the step's second run
def test_a_page_picture_treated_as_text_leaves_the_list_of_hidden_lines(tmp_path, monkeypatch):
    """The step runs again for that picture. The lists of the first run stay as they are, so the finished PDF is still held against them."""
    figure = {p: {'more': ([(15, 'A picture', 72, 100, None)], [('Figure', p, [15])])} for p in (3, 7)}
    src = book_of(tmp_path, change=figure)
    with pikepdf.open(src) as pdf:
        tags = [k.objgen for k in pdf.Root.StructTreeRoot.K[0].K if str(k.S) == '/Figure']
        ornament, obj = (f'{number} {generation}' for number, generation in tags)
    with open(src, 'rb') as f:
        source = hashlib.sha256(f.read()).hexdigest()
    offer = {'page': 7, 'obj': obj, 'text_words': 5, 'restored': True, 'source': source}
    text = {'obj': obj, 'offer': offer, 'sha': textpages.sha(offer), 'approved': {'by': 'Kim', 'on': '2026-12-20'}}
    log, _out = apply(tmp_path, src, [RULE], monkeypatch)
    keep = chosen(offered(log), press(on(offered(log), 5)))['keep_lines']
    signed = {'keep_lines': keep, 'reviewed_by': 'Kim', 'elements': [{'obj': ornament, 'label': 'ornament'}]}
    one, _out = apply(tmp_path, src, [RULE], monkeypatch, 'one', **signed)
    two, out = apply(tmp_path, src, [RULE], monkeypatch, 'two', text_pages=[text], **signed)
    assert [x['page'] for x in two['text_pages']['as_text']] == [7] and hidden_on(out) == {**without(5), 3: 4, 7: 4}
    assert two['hidden_lines'] == one['hidden_lines'] != [] and two['lines_kept'] == one['lines_kept']
    assert two['artifact_elements'] == sorted([ornament, obj]) and two.get('page_numbers') == one.get('page_numbers')
    line = [{k: x[k] for k in ('page', 'text', 'edge')} for x in two['hidden_lines'] if x['page'] != 5]
    row = {'id': 'artifacts.text_rules:0', 'rule': autoclear.NUMBERS, 'lines': line}
    assert not [why for _card, why in autoclear.reconcile([row], two) if 'still read' in why]
