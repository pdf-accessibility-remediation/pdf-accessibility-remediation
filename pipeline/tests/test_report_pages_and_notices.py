"""Where the report says that a fault of the tag tree is (lib/verifypages.py), what it says of a decision that was not used (lib/notapplied.py,
lib/plainwhy.py), and the notices of review.html that count nowhere (lib/report_html_helpers.py, lib/reportlocal.py). Made-up books only.

    python -m pytest tests/test_report_pages_and_notices.py -q
"""

import copy
import html
import json
import os
import re
import subprocess
import sys

import pikepdf
import pytest
from lxml import html as lxml_html
from pikepdf import Array, Dictionary, Name
from test_band_rules import apply
from test_band_whole_lines import report
from test_dates import js_file_cmd, js_runner
from test_decorative_captions import Book

import report_html
from lib import notapplied, plainwhy, report_html_helpers, reportlocal, verifypages

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLEAN = {
    'root_children': {'Document': 1},
    'parenttree_missing': 0,
    'parenttree_mismatched': 0,
    'content_mcids_not_in_tree': 0,
    'annotations_unresolved': 0,
    'annotations_without_Contents': 0,
    'stale_OBJRs': 0,
    'nested_Link_in_Link': 0,
}
RAW = re.compile(
    r'\b\d+ 0\b|\(\d+, \d+\)|digest|\bobj\b|artifacts\.|actual_text|move_section|\bmcid\b|(?-i:\bNone\b)|\bunknown\b',
    re.I,
)


def cite(pages):
    return ', '.join(f'PDF {page}' for page in pages)


# ------------------------------------------------------------------ the pages of a fault, in a PDF
def tangled(path):
    """Six pages. An inner link that names no page stands on PDF 3, inside a link that names PDF 2. No tag holds a link on PDF 1 and a drawn line
    on PDF 5, nor a run of PDF 4 and one of a drawing that PDF 4 and PDF 6 both show."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))
    form = pdf.make_stream(b'/P <</MCID 0>> BDC BT /F0 12 Tf 72 300 Td (Drawn twice) Tj ET EMC')
    form.Type, form.Subtype, form.StructParents = Name.XObject, Name.Form, 9
    form.BBox, form.Resources = Array([0, 0, 612, 792]), Dictionary(Font=Dictionary(F0=font))
    for number in range(1, 7):
        page = pdf.add_blank_page(page_size=(612, 792))
        text = f'/P <</MCID 0>> BDC BT /F0 12 Tf 72 700 Td (Page {number} words) Tj ET EMC\n'
        if number == 4:
            text += '/P <</MCID 1>> BDC BT /F0 12 Tf 72 600 Td (Without a tag) Tj ET EMC\n'
        if number in (4, 6):
            text += 'q /Fm0 Do Q\n'
        page.obj.Resources = Dictionary(Font=Dictionary(F0=font), XObject=Dictionary(Fm0=form))
        page.obj.Contents = pdf.make_stream(text.encode())
        page.obj.StructParents = number - 1
    pages = [page.obj for page in pdf.pages]

    def area(number, kind, **more):
        made = pdf.make_indirect(
            Dictionary(Type=Name.Annot, Subtype=Name(f'/{kind}'), Rect=[72, 690, 200, 712], P=pages[number - 1], **more)
        )
        pages[number - 1].Annots = Array([made])
        return made

    area(1, 'Link', Contents='Elsewhere')
    linked = area(3, 'Link', Contents='The next part', StructParent=7)
    area(5, 'Line', Contents='A drawn line', L=[72, 100, 200, 100])
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, P=root))

    def tag(kind, parent, **more):
        return pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name(f'/{kind}'), P=parent, **more))

    paragraphs = [tag('P', document, Pg=page, K=0) for page in pages]
    outer = tag('Link', document, Pg=pages[1])
    inner = tag('Link', outer)
    inner.K = Array([Dictionary(Type=Name.OBJR, Obj=linked)])
    outer.K = Array([inner])
    document.K = Array([*paragraphs, outer])
    root.K = Array([document])
    index = []
    for number, paragraph in enumerate(paragraphs):
        index += [number, Array([paragraph])]
    root.ParentTree = pdf.make_indirect(Dictionary(Nums=Array([*index, 7, inner])))
    root.ParentTreeNextKey = 10
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(path, deterministic_id=True)


def test_each_fault_of_the_tag_tree_has_its_pages(tmp_path):
    src = str(tmp_path / 'b.pdf')
    tangled(src)
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), src, src], check=True, capture_output=True, cwd=PIPE
    )
    with open(f'{src}.verify.json', encoding='utf-8') as file:
        tree = json.load(file)['tree']
    assert (tree['nested_Link_in_Link'], tree['nested_Link_in_Link_pages']) == (
        1,
        [3],
    )  # not PDF 2, which only its parent names
    assert (tree['annotations_unresolved'], tree['annotations_unresolved_pages']) == (2, [1, 5])
    assert tree['annotations_unresolved_nonlink'] == 1
    assert (tree['content_mcids_not_in_tree'], tree['content_mcids_not_in_tree_pages']) == (2, [4, 6])
    assert not [key for key in tree if key.endswith(('_more', '_unlocated'))]


def tags(*links):
    """Link tags, each inside the one before it, with these entries of their own; the pages, and an annotation on the last page."""
    pdf = pikepdf.new()
    for _ in range(4):
        pdf.add_blank_page()
    pages = [page.obj for page in pdf.pages]
    note = pdf.make_indirect(Dictionary(Subtype=Name.Link))
    made = [pdf.make_indirect(Dictionary(S=Name.Link)) for _ in links]
    for n, (tag, own) in enumerate(zip(made, links)):
        if page := own.get('page'):
            tag.Pg = pages[page - 1]
        kids = list(made[n + 1 : n + 2])
        if page := own.get('run'):
            kids.append(Dictionary(Type=Name.MCR, Pg=pages[page - 1], MCID=0))
        if own.get('area'):
            kids.append(Dictionary(Type=Name.OBJR, Obj=note))
        if own.get('back'):
            kids.append(made[0])
        tag.K = Array(kids)
    return pdf, made, {page.objgen: n for n, page in enumerate(pages, 1)}, {note.objgen: 4}


@pytest.mark.parametrize(
    'links, inherited, page',
    [
        ([{'page': 2, 'run': 3}], 1, 2),  # its own page first
        ([{'run': 3}], 1, 3),
        ([{'area': True}], 1, 4),  # where the annotation stands
        ([{}, {}, {'run': 3}], 1, 3),  # however deep
        ([{}], 1, 1),  # nothing inside says it: the tags around it do
        ([{}], None, None),
        ([{}, {'back': True}], None, None),  # a damaged tree that leads back to itself ends
        ([{}, {'back': True, 'run': 2}], 1, 2),
    ],
)
def test_the_page_of_a_link(links, inherited, page):
    _pdf, made, page_index, live = tags(*links)
    assert verifypages.link_page(made[0], inherited, page_index, live, set()) == page


def test_the_page_of_a_link_beside_it_is_not_taken():
    pdf, made, page_index, live = tags({'page': 3}, {})
    bare = made[1]
    assert verifypages.link_page(bare, None, page_index, live, set()) is None
    assert verifypages.link_page(bare, 3, page_index, live, set()) == 3
    pdf.close()


def test_links_deep_inside_each_other_are_read_once():
    """Each search in vain is remembered: without that, 3,000 links inside each other are read 4,500,000 times."""
    _pdf, made, page_index, live = tags(*[{}] * 3000)
    seen, reads = set(), 0
    for tag in reversed(made):
        before = len(seen)
        assert verifypages.link_page(tag, None, page_index, live, seen) is None
        reads += len(seen) - before
    assert reads <= 3000


@pytest.mark.parametrize(
    'findings, listed, more, unlocated',
    [
        ([], [], None, None),
        ([[3], [1], [3]], [1, 3], None, None),
        ([[None], [2], []], [2], None, 2),
        ([[0], [-1], [True], [9], ['2']], [], None, 5),  # none of these is a page of a PDF with 8 pages
        ([[2, 5], [5, 7]], [2, 5, 7], None, None),  # a drawing that two pages show
        ([[2, 99]], [2], None, None),
    ],
)
def test_places_are_real_pages(findings, listed, more, unlocated):
    said = verifypages.places('k', findings, 8)
    assert said['k_pages'] == listed
    assert (said.get('k_pages_more'), said.get('k_unlocated')) == (more, unlocated)


@pytest.mark.parametrize('count, more', [(49, None), (50, None), (51, 1), (75, 25)])
def test_a_long_list_of_pages_says_how_many_it_leaves_out(count, more):
    said = verifypages.places('k', [[page] for page in range(count, 0, -1)], 300)
    assert said['k_pages'] == list(range(1, min(count, 50) + 1)) and said.get('k_pages_more') == more


# ------------------------------------------------------------------ the pages of a fault, in the report
def checked(tmp_path, tree, labels=None):
    md, record = report(tmp_path, [], {}, checks={'tree': {**CLEAN, **tree}})
    with open(tmp_path / 'run' / 'review.html', encoding='utf-8') as file:
        return md, record, file.read()


def finding(record, start):
    found = [issue for issue in record['glance']['issues'] if issue['src'].removeprefix('check:').startswith(start)]
    assert len(found) == 1, [issue['src'] for issue in record['glance']['issues']]
    return found[0]


FAULTS = {
    'nested_Link_in_Link': 'No link nested',
    'annotations_unresolved': 'Every link tied',
    'content_mcids_not_in_tree': 'All marked text reachable',
}


@pytest.mark.parametrize('key, row', FAULTS.items())
def test_a_fault_is_listed_with_its_page(tmp_path, key, row):
    md, record, page = checked(tmp_path, {key: 1, f'{key}_pages': [2]})
    line = next(line for line in md.splitlines() if line.startswith(f'| {row}'))
    assert '**CHECK**' in line and '(PDF 2)' in line
    assert finding(record, row)['pages'] == [2]
    assert record['verify']['tree'][key] == 1
    assert 'the page of' not in line and 'more page' not in line
    assert re.search(r'<tr data-kind="check"[^>]*>.*PDF 2', page)


@pytest.mark.parametrize('key, row', FAULTS.items())
def test_a_record_from_before_the_pages_reads_as_it_did(tmp_path, key, row):
    md, record, _page = checked(tmp_path, {key: 3})
    line = next(line for line in md.splitlines() if line.startswith(f'| {row}'))
    assert '**CHECK**' in line and 'PDF' not in line and not RAW.search(line)
    assert finding(record, row)['pages'] == []


@pytest.mark.parametrize(
    'more, says',
    [
        ({'_pages_more': 1}, '(PDF 1, PDF 2 and 1 more page)'),
        ({'_pages_more': 1200}, '(PDF 1, PDF 2 and 1,200 more pages)'),
        ({'_unlocated': 2}, '(PDF 1, PDF 2; the page of 2 is not known)'),
        ({'_pages': [], '_unlocated': 1}, '(the page of 1 is not known)'),
        ({'_pages': None}, ''),
        ({'_pages': [None, True, 0, 'x', 2]}, '(PDF 2)'),
    ],
)
def test_what_a_list_of_pages_leaves_out_is_said(more, says):
    tree = {'k_pages': [1, 2], **{f'k{name}': value for name, value in more.items()}}
    assert plainwhy.places(tree, 'k', cite).strip() == says


def test_both_reports_say_what_a_long_list_leaves_out(tmp_path):
    """75 pages with nested links, and two links without a page: the shortened lists of review.html keep both numbers."""
    more = {
        'nested_Link_in_Link_pages': list(range(2, 101, 2)),
        'nested_Link_in_Link_pages_more': 25,
        'nested_Link_in_Link_unlocated': 2,
    }
    digest = {
        'source': {'file': 'b.pdf', 'sha256': '0' * 64, 'pages': 200},
        'page_map': [f'{n}|{n}|hi' for n in range(1, 201)],
    }
    md, record = report(tmp_path, [], {}, checks={'tree': {**CLEAN, 'nested_Link_in_Link': 77, **more}}, digest=digest)
    assert finding(record, 'No link nested')['pages'] == list(range(2, 101, 2))
    page = (tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')
    row = next(row for row in re.findall(r'<tr data-kind="check".*?</tr>', page, re.S) if 'Nested links' in row)
    section_row = next(row for row in re.findall(r'<tr id=.*?</tr>', page, re.S) if 'No link nested' in row)
    for text in (next(line for line in md.splitlines() if line.startswith('| No link nested')), row, section_row):
        text = re.sub(r'<[^>]+>', '', text).replace('&nbsp;', ' ')
        assert 'and 25 more pages' in text and 'the page of 2 is not known' in text, text


@pytest.mark.parametrize(
    'unresolved, other, says, name, advice',
    [
        (1, None, '1 unresolved (PDF 2)', 'Links missing', 'Tie each link'),
        (1, 1, '1 unresolved, not a link (PDF 2)', 'Annotations not tied', 'Check each unresolved annotation'),
        (3, 3, '3 unresolved, not links (PDF 2)', 'Annotations not tied', 'Check each unresolved annotation'),
        (
            3,
            1,
            '3 unresolved, of which 1 is not a link (PDF 2)',
            'Annotations not tied',
            'Check each unresolved annotation',
        ),
        (
            3,
            2,
            '3 unresolved, of which 2 are not links (PDF 2)',
            'Annotations not tied',
            'Check each unresolved annotation',
        ),
    ],
)
def test_an_annotation_that_is_no_link_is_not_called_one(tmp_path, unresolved, other, says, name, advice):
    tree = {'annotations_unresolved': unresolved, 'annotations_unresolved_pages': [2]}
    if other:
        tree['annotations_unresolved_nonlink'] = other
    md, record, _page = checked(tmp_path, tree)
    issue = finding(record, 'Every link tied')
    assert f'| {says} · 0 without description' in md
    assert issue['text'].startswith(name) and issue['note'].startswith(advice)
    assert ('Tie each link' in issue['note']) == (other != unresolved)  # nobody looks for a link that isn't there


def test_the_advice_on_a_nested_link(tmp_path):
    _md, record, _page = checked(tmp_path, {'nested_Link_in_Link': 1, 'nested_Link_in_Link_pages': [1]})
    assert finding(record, 'No link nested')['note'].startswith(
        'In the Tags panel, move the inner link out of the other link. Check that each link contains the words that belong to it.'
    )


# ------------------------------------------------------------------ decisions that were not used
WHY = 'not a single-run figure listed in the digest'


def hidden(tag, label='title page ornament'):
    return {'where': 'artifacts.elements', 'item': {'obj': tag, 'type': 'Layout', 'label': label}, 'why': WHY}


LISTS = {'elements': [{'obj': '10 0', 'page': 2}], 'figures': [{'obj': '20 0', 'page': 1, 'bbox': [0, 0, 9, 9]}]}


def section(md, title):
    return md.split(title, 1)[1].split('\n### ')[0].split('\n## ')[0]


@pytest.mark.parametrize('listed', ['elements', 'figures'])
def test_a_decision_that_was_not_used_names_its_page(tmp_path, listed):
    tag, page = LISTS[listed][0]['obj'], LISTS[listed][0]['page']
    digest = {listed: [{'obj': tag, 'page': page}]}
    md, record = report(tmp_path, [], {}, dropped=[hidden(tag)], digest=digest)
    issue = finding(record, 'dropped:artifacts.elements')
    assert issue['pages'] == [page] and 'Look at each on its page' in issue['note']
    assert 'The reason: only a figure drawn as one image can be hidden as decoration.' in issue['note']
    listed_rows = section(md, 'Decisions Not Applied (1)')
    assert (
        f'- **Item to hide as decoration: "title page ornament"** on PDF {page}: only a figure drawn as one image can be hidden as decoration.'
        in listed_rows
    )
    overview = md.split('## Automated Checks')[0]
    assert issue['pages_text'] == f'PDF {page}'
    page_html = (tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')
    for words in (listed_rows, overview, re.search(r'<table id="issues".*?</table>', page_html, re.S)[0]):
        assert not RAW.search(re.sub(r'<[^>]+>', '', words)), RAW.search(words)
    kept = record['validation_dropped'][0]  # the record keeps the validator's own words
    assert kept == {**hidden(tag), 'pages': [page]}


def test_the_page_is_kept_when_the_report_is_made_again_without_the_audit(tmp_path):
    report(tmp_path, [], {}, dropped=[hidden('10 0'), hidden('77 0')], digest=LISTS)
    run = tmp_path / 'run'
    first = json.loads((run / 'record.json').read_text(encoding='utf-8'))
    (tmp_path / 'audit' / 'digest.json').write_text('{}', encoding='utf-8')
    (run / 'old.json').write_text(json.dumps(first), encoding='utf-8')
    subprocess.run(
        [
            sys.executable,
            os.path.join(PIPE, 'report.py'),
            str(run),
            str(tmp_path / 'audit'),
            '--keep',
            f'--from-record={run / "old.json"}',
        ],
        check=True,
        capture_output=True,
    )
    again = json.loads((run / 'record.json').read_text(encoding='utf-8'))
    assert again['validation_dropped'] == first['validation_dropped']
    assert [row.get('pages') for row in again['validation_dropped']] == [[2], None]


@pytest.mark.parametrize(
    'digest',
    [
        {},
        {'elements': None, 'figures': [None, {'obj': 5, 'page': 1}, {'obj': '10 0'}, {'obj': '10 0', 'page': True}]},
        {'elements': [{'obj': '10 0', 'page': 1}], 'figures': [{'obj': '10 0', 'page': 2}]},  # the two disagree
        {'elements': [{'obj': '10 0', 'page': 3}]},  # not a page of this PDF
    ],
)
def test_no_page_is_made_up(digest):
    rows = [
        hidden('10 0'),
        {'where': 'x', 'item': 'text', 'why': 'y'},
        'odd',
        {'where': 'x', 'item': {'obj': ['10 0']}},
    ]
    before = copy.deepcopy(rows)
    assert plainwhy.with_pages(rows, digest, 2) == before == rows


def test_a_page_that_the_decision_names_stays(tmp_path):
    row = {'where': 'x', 'item': {'obj': '10 0', 'pages': [1]}, 'why': 'y'}
    assert plainwhy.with_pages([row], LISTS, 2) == [row]
    bare = {'where': 'flatten', 'item': '10 0', 'why': 'y'}
    assert plainwhy.with_pages([bare], LISTS, 2) == [{**bare, 'pages': [2]}]
    once = plainwhy.with_pages([hidden('10 0')], LISTS, 2)
    assert plainwhy.with_pages(once, LISTS, 2) == once and 'pages' not in hidden('10 0')


REFUSED = [
    ({'op': 'artifact folio (118, 0)', 'why': 'element is not a single marked-content run'}, 'Text to hide'),
    ({'op': 'actual_text 30 0', 'why': 'adds or changes words or punctuation (sponsor rule 1)'}, 'Spoken text'),
    ({'op': 'join 10 0 into 20 0', 'why': 'the two do not stand in the same part of the tag tree'}, 'Line to join'),
    ({'op': '/S 308 0', 'why': 'not in the structure tree'}, 'Change of tag type'),
    ({'op': 'rolemap H6', 'why': 'no element carries this tag'}, 'Tag name: "H6"'),
    ({'op': 'caption', 'error': 'ValueError: min() iterable argument is empty'}, 'Caption'),
    ({'op': 'move_section', 'why': 'the place to move this section to was not found'}, 'Section move'),
    (
        {'where': 'ocr_words', 'item': {'id': 98, 'reads': 'kalo'}, 'why': 'too different'},
        'Reading of a misread word: "kalo"',
    ),
    ({'where': 'retype', 'item': {'obj': '44 0', 'type': 'H7'}, 'why': 'type not allowed'}, 'Change of tag type: "H7"'),
    ({'where': 'a_new_kind', 'item': {'obj': '44 0'}, 'why': 'unknown obj'}, 'Decision by the AI'),
    (
        {'where': 'flatten', 'item': '44 0', 'why': 'not a list or table listed in the digest'},
        'List or table to turn into paragraphs**',
    ),
    ({'op': 'artifact p3 mcid 1', 'why': 'marked content not found in page stream'}, 'Text to hide as a running head'),
    ({}, 'Decision by the AI'),
]


@pytest.mark.parametrize('row, starts', REFUSED, ids=[str(row.get('op') or row.get('where')) for row, _ in REFUSED])
def test_every_kind_of_decision_is_named_in_words(row, starts):
    (said,) = notapplied.lines([row], cite, 9, lambda _row: '')
    assert said.startswith(f'- **{starts}') and not RAW.search(said), said
    many = notapplied.lines([row] * 11, cite, 9, lambda _row: '')
    assert many[0] == '| What | Why | Count |' and many[2].endswith('| 11 |')
    assert len(many) == 3 + 3 + 1 and ' (11 places): ' in many[-1] and many[-1].n_entries == 11
    assert not any(RAW.search(line) for line in many)


def test_text_of_the_book_stays_as_it_is_in_the_table():
    rows = [hidden(f'{n} 0', label='A | B') for n in range(11)]
    said = notapplied.lines(rows, cite, 9, lambda _row: '')
    assert said[2].startswith('| Item to hide as decoration: "A \\| B" | ') and '"A | B"' in said[-1]


def test_a_refused_change_has_the_page_of_its_tag(tmp_path):
    log = {
        'rejected': [
            {'op': 'join 10 0 into 20 0', 'why': 'x'},
            {'op': 'artifact folio (10, 0)', 'why': 'x'},
            {'op': 'artifact p2 mcid 7', 'why': 'x'},
        ]
    }
    _md, record = report(tmp_path, [], log, digest=LISTS)
    assert [row.get('page') for row in record['apply']['rejected']] == [1, 2, 2]


@pytest.mark.parametrize('by_rule', [False, True])
def test_a_text_that_is_not_hidden_is_on_its_own_page(tmp_path, monkeypatch, by_rule):
    """A table's header cell that goes on to the next page. by_rule: a rule for page 2 names its text there, and the cell has text of its own on
    both pages. Else the cell is named itself, and its text on page 1 is in a tag inside it."""
    start = 'Rooms' if by_rule else [('P', 'Rooms')]
    book = Book(tmp_path / 'b.pdf', [('Div', start)], [('P', 'Rooms again')])
    with pikepdf.open(book.path, allow_overwriting_input=True) as pdf:
        cell, again = (pdf.get_object(int(name.split()[0]), 0) for name in (book.of('Div')[0], book.of('P')[-2]))
        mcid = int(again.K[0])
        cell.K.append(Dictionary(Type=Name.MCR, Pg=pdf.pages[1].obj, MCID=mcid))
        pdf.Root.StructTreeRoot.ParentTree.Nums[3][mcid] = cell
        kids = pdf.Root.StructTreeRoot.K[0].K
        del kids[[kid.objgen for kid in kids].index(again.objgen)]
        pdf.save(book.path)
    with pikepdf.open(book.path) as pdf:
        (name,) = (f'{el.objgen[0]} {el.objgen[1]}' for el in pdf.Root.StructTreeRoot.K[0].K if el.S == Name.Div)
    what = {'label': 'repeated table header', 'type': 'Pagination'}
    rules = [{**what, 'subtype': 'Header', 'pages': [2, 2], 'regex': 'Rooms again', 'band': 'any'}] if by_rule else []
    log, _out = apply(tmp_path, book.path, rules, monkeypatch, elements=[] if by_rule else [{**what, 'obj': name}])
    (row,) = [row for row in log['rejected'] if row['op'].startswith('artifact repeated table header')]
    assert (row['why'], row['page']) == ('element is not a single marked-content run', 2)


@pytest.mark.parametrize(
    'moves, why, page',
    [
        ([{'pages': [3, 5]}], 'not found', 3),
        ([{'pages': [3, 5]}, {'pages': [7, 8]}], 'move 2 (PDF 7–8): not found', 7),
        ([{'pages': [3, 5]}, {'pages': [7, 8]}], 'not found', None),  # it could be either
        ([{'pages': [5, 3]}], 'not found', None),
        ([], 'move 4 (PDF 7–8): not found', None),
    ],
)
def test_a_section_move_is_on_its_first_page(moves, why, page):
    (row,) = notapplied.located([{'op': 'move_section', 'why': why}], moves, lambda _tag: None)
    assert row.get('page') == page


# ------------------------------------------------------------------ the count by source
@pytest.mark.parametrize(
    'counts, says',
    [
        ([], ''),
        ([1], ', including 1 language tag not placed'),
        ([6], ', including 6 language tags not placed'),
        ([2, 3], ', including 5 language tags not placed'),
        ([1200], ', including 1,200 language tags not placed'),
    ],
)
def test_language_tags_not_placed_are_named_beside_their_source(counts, says):
    rows = [{'src': 'lang:unplaced', 'n': n} for n in counts] + [{'src': 'dropped:toc', 'n': 4}, {'n': 2}]
    assert report_html_helpers.unplaced_note(rows) == says
    assert report_html_helpers.unplaced_note([{'src': 'lang:unplaced'}]) == ', including 1 language tag not placed'


# ------------------------------------------------------------------ notices that count nowhere
def joined(*touching):
    return [
        {'page': 1, 'obj': f'{n} 0', 'lines': ['Chapter 1'], 'text': f'Chapter 1Title {n}', 'touching': pairs}
        for n, pairs in enumerate(touching)
    ]


def headings_report(tmp_path, rows, **more):
    log = {'joined': [{'page': 1, 'text': 'Chapter 1', 'into': 'Title'}] * len(rows), 'joined_headings': rows, **more}
    md, record = report(tmp_path, [], log)
    return md, record, (tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')


def folder(tmp_path, name):
    (tmp_path / name).mkdir()
    return tmp_path / name


def without_notices(page):
    return re.sub(r'<p class="advisory-note">.*?</p>', '', page)


@pytest.mark.parametrize('count, words', [(1, 'Listen to 1 joined heading'), (3, 'Listen to 3 joined headings')])
def test_one_link_leads_to_the_joined_headings(tmp_path, count, words):
    _md, record, page = headings_report(tmp_path, joined(*[[['1', 'Title'], ['a', 'b']]] * count, []))
    (anchor,) = [s['anchor'] for s in record['sections'] if s['key'] == 'headings']
    assert (
        page.count('joined heading</a>') + page.count('joined headings</a>') == 1
        and f'<p class="advisory-note"><a href="#{anchor}">{words}</a></p>' in page
    )
    assert re.search(rf'<details[^>]* id="{anchor}"', page)
    assert page.index('</section><p class="advisory-note">') < page.index(words) < page.index('id="iss-h"')


def test_the_links_change_nothing_that_is_counted(tmp_path):
    """The same book with words that touch and without: no finding, no count, no page mark and no requirement may differ."""
    captions = [{'obj': '9 0', 'page': 2, 'figures': ['8 0'], 'text': 'Preface', 'label': '2'}]
    _md, plain, page_plain = headings_report(folder(tmp_path, 'a'), joined([]))
    _md, noted, page_noted = headings_report(
        folder(tmp_path, 'b'), joined([['1', 'Title']]), decorative_captions=captions
    )
    for key in ('needs_person', 'ship', 'safety', 'page_level', 'status', 'ready', 'answered', 'joined'):
        assert noted['glance'].get(key) == plain['glance'].get(key), key
    assert [i['src'] for i in noted['glance']['issues']] == [i['src'] for i in plain['glance']['issues']]
    assert page_noted.count('class="advisory-note"') == 2 and 'class="advisory-note"' not in page_plain
    badge = re.compile(r'<p class="bysource">.*?</p>|<p class="tally.*?</p>|class="cell[^"]*"')
    assert badge.findall(page_noted) == badge.findall(page_plain)


HIDES = re.compile(r'(?:display\s*:\s*none|visibility\s*:\s*hidden)\b')


def split_outside_brackets(text, where):
    """The text cut at each character that `where` matches outside round and square brackets."""
    parts, depth = [''], 0
    for letter in text:
        depth += (letter in '([') - (letter in ')]')
        if depth == 0 and re.match(where, letter):
            parts.append('')
        else:
            parts[-1] += letter
    return [part.strip() for part in parts if part.strip()]


def hiding_selectors(css):
    """Every selector of a stylesheet, those inside @media too, whose rule takes its element off the page."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    rules = re.findall(r'([^{};]+)\{([^{}]*)\}', css)
    return [one for selector, body in rules if HIDES.search(body) for one in split_outside_brackets(selector, ',')]


def hidden_by(element, selectors):
    """The selectors that take this element or one around it off the page. Only the last part of each is compared, and a condition on an attribute
    or a state counts as met, so that a selector is rather named once too often."""
    found = []
    for selector in selectors:
        last = split_outside_brackets(selector, r'[\s>+~]')[-1]
        bare = re.sub(r'\[[^\]]*\]|::?[\w-]+(?:\([^)]*\))?', '', last)
        tag = re.match(r'[a-z][\w-]*', bare)
        if bare in ('', '*') or '::' in last:
            continue
        for one in (element, *element.iterancestors()):
            names = (one.get('class') or '').split()
            if (
                (not tag or tag[0] == one.tag)
                and set(re.findall(r'\.([\w-]+)', bare)) <= set(names)
                and set(re.findall(r'#([\w-]+)', bare)) <= {one.get('id')}
            ):
                found.append(selector)
                break
    return found


def test_no_stylesheet_hides_a_notice(tmp_path):
    """The app adds webapp/panel.css to the page of a run and of a previous result. A rule there hides the links that the run's panel repeats, and a
    notice is no such link."""
    captions = [{'obj': '9 0', 'page': 2, 'figures': ['8 0'], 'text': 'Preface', 'label': '2'}]
    _md, _record, page = headings_report(tmp_path, joined([['1', 'Title']]), decorative_captions=captions)
    with open(os.path.join(PIPE, 'webapp', 'panel.css'), encoding='utf-8') as sheet:
        panel = hiding_selectors(sheet.read())
    assert 'body:has(#pdfrem-panel) .linked' in panel and len(panel) > 10
    own = hiding_selectors('\n'.join(re.findall(r'<style[^>]*>(.*?)</style>', page, re.S)))
    tree = lxml_html.fromstring(page)
    notices = [link.getparent() for link in tree.xpath('//p/a') if re.match('Listen to|See the', link.text_content())]
    assert len(notices) == 2
    for notice in notices:
        assert notice.get('class') == report_html_helpers.NOTICE_CLASS
        assert hidden_by(notice, panel) == [] == hidden_by(notice, own)
    notices[0].set('class', 'linked')  # the class it had: the check finds it
    assert hidden_by(notices[0], panel) == ['body:has(#pdfrem-panel) .linked']
    assert f'.{report_html_helpers.NOTICE_CLASS} {{ border: ' in page  # its own look, in the page itself


@pytest.mark.parametrize(
    'css, found',
    [
        ('.a, .b > p { color: red; display:none }', ['.a', '.b > p']),
        ('@media (max-width: 9em) { .c:not(.d, .e) { display: none !important; } }', ['.c:not(.d, .e)']),
        ('/* .f { display: none } */ .g { display: block }', []),
    ],
)
def test_the_rules_that_hide_are_found(css, found):
    assert hiding_selectors(css) == found


@pytest.mark.skipif(js_runner() is None, reason='no JavaScript engine (node or jsc) runs here')
@pytest.mark.parametrize(
    'window, height, block',
    [(640, 3000, 'start'), (800, 561, 'start'), (640, 449, 'start'), (640, 448, 'center'), (800, 40, 'center')],
)
def test_a_link_shows_the_heading_of_a_tall_section(tmp_path, window, height, block):
    """The section is closed when the link is followed, so its height counts only once it is open."""
    _md, _record, page = headings_report(tmp_path, joined([['a', 'b']]))
    (land,) = re.findall(r'\n  (function land\(el\) \{\n.*?\n  \})\n', page, re.S)
    program = f"""
var log = [], section = {{open: false, parentElement: null}};
var window = {{innerHeight: {window}}};
function clearHit() {{ log.push('clear'); }}
var el = {{
  closest: function () {{ return section; }}, setAttribute: function (k, v) {{ log.push(k + v); }},
  classList: {{add: function (c) {{ log.push(c); }}}},
  getBoundingClientRect: function () {{ return {{height: section.open ? {height} : 20}}; }},
  scrollIntoView: function (o) {{ log.push(o.block); }}, focus: function (o) {{ log.push(o.preventScroll); }}
}};
{land}
land(el);
(typeof print === 'function' ? print : console.log)(JSON.stringify(log));
"""
    done = subprocess.run(js_file_cmd(program, tmp_path), capture_output=True, text=True, timeout=30)
    assert json.loads(done.stdout) == ['clear', 'tabindex-1', 'hit', block, True], done.stderr


@pytest.mark.parametrize(
    'sections',
    [
        None,
        [],
        [{'key': 'headings'}],
        [{'key': 'headings', 'anchor': 'gone'}],
        [{'key': 'headings', 'anchor': '3-h'}] * 2,
    ],
)
def test_no_link_leads_nowhere(sections):
    record = {'apply': {'joined_headings': joined([['a', 'b']])}, 'sections': sections}
    assert report_html_helpers.notices(record, {'3-h': 1}, str, str) == ''


@pytest.mark.parametrize(
    'record', [{}, {'apply': None}, {'apply': {'joined_headings': 'x', 'decorative_captions': 'x'}}]
)
def test_a_record_without_them_has_no_notice(record):
    assert report_html_helpers.notices(record, {}, str, str) == ''


@pytest.mark.skipif(js_runner() is None, reason='no JavaScript engine (node or jsc) runs here')
def test_a_link_empties_the_search_of_the_section_it_leads_to(tmp_path):
    program = (
        """
var log = [], handler = null, capture = null;
function Event(name) { this.name = name; }
function box(value) { return {value: value, dispatchEvent: function (e) { log.push(e.name + ':' + this.value); }}; }
// as on the page: every section stands in one row, whose first search is that of another section
function inside(input) {
  var section = {querySelector: function (s) { return s === '.secsearch input' ? input : null; }};
  var row = {querySelector: function () { return b; }};
  return {closest: function (s) { return s === 'details.sec' ? section : row; }};
}
var a = box('fish'), b = box('fish');
var byId = {target: inside(a), other: inside(b), clean: inside(box('')), bare: inside(null),
            loose: {closest: function (s) { return s === 'details.sec' ? null : {querySelector: function () { return b; }}; }}};
var document = {addEventListener: function (n, f, c) { handler = f; capture = c; }, getElementById: function (i) { return byId[i] || null; }};
function click(id, item) {
  var link = id && {getAttribute: function (k) { return k === 'href' ? '#' + id : item || null; }};
  handler({target: {closest: function () { return link; }}});
}
"""
        + report_html_helpers.CLEAR_SEARCH
        + """
click(null); click('missing'); click('loose'); click('clean'); click('bare'); handler({target: {}});
var untouched = log.length === 0 && a.value === 'fish';
click('target');
var out = JSON.stringify([capture, untouched, a.value, b.value, log]);
click('missing', 'other');
(typeof print === 'function' ? print : console.log)(out + '|' + b.value + '|');
"""
    )
    done = subprocess.run(js_file_cmd(program, tmp_path), capture_output=True, text=True, timeout=30)
    assert done.stdout.strip() == '[true,true,"","fish",["input:"]]||', done.stderr


def test_the_page_carries_the_script_and_opens_the_section(tmp_path):
    _md, _record, page = headings_report(tmp_path, joined([['a', 'b']]))
    assert report_html_helpers.CLEAR_SEARCH in page
    assert page.index('d.open = true') < page.index("'click', function (e) {\n  var a = e.target.closest")
    assert 'if (location.hash)' in page and 'else land(h)' in page  # an address with an anchor opens it too


# ------------------------------------------------------------------ what the pipeline did by its own rules
def spoken(**item):
    return {'obj': '10 0', 'page': 1, 'role': 'H2', 'printed': 'Old', 'spoken': 'Old', 'keys': [[1, 0, 0]], **item}


@pytest.mark.parametrize('mark', [{'source': 'local', 'outcome': 'removed'}, {'outcome': 'join_space'}])
def test_an_added_space_is_no_decision_of_the_ai(tmp_path, mark):
    """An item of the pipeline's own on the same tag as the AI's: read as the AI's, it would move that one to another list."""
    order = {'actual_text': [{'obj': '10 0', 'text': 'Chapter 1 Title'}]}
    own = spoken(**mark, removed_text='gone')
    log = {
        'joined': [{'page': 1, 'text': 'Chapter 1', 'into': 'Title'}],
        'joined_headings': joined([]),
        'spoken_text': {'items': [own, spoken(outcome='whole')], 'written': [{}]},
        'join_spaces': {'written': 2, 'left': [{'obj': '5 0', 'page': 1, 'why': 'x'}]},
    }
    md, record = report(tmp_path, [], log, order=order, digest=LISTS)
    said = section(md, 'Headings\n')
    assert '| PDF 2 | Chapter 1 Title |' in said and 'left out' not in said and 'removed from these tags' not in said
    assert 'The pipeline added the missing spaces to 2 joined headings for screen readers.' in said
    assert record['apply']['join_spaces'] == log['join_spaces']
    assert len(record['apply']['spoken_text']['items']) == 2  # the record keeps both
    assert reportlocal.ai_spoken_items(log) == [spoken(outcome='whole')]


@pytest.mark.parametrize(
    'log', [{}, {'join_spaces': None}, {'join_spaces': {'written': 0, 'left': []}}, {'join_spaces': {'written': True}}]
)
def test_no_added_space_no_line(log):
    assert reportlocal.joined_spaces(log, {}) == []


def test_an_added_space_that_reads_wrong_is_said_once():
    log, checks = {'join_spaces': {'written': 1}}, {'spoken_text': {'reads_otherwise': 1, 'span_mismatches': 0}}
    said = ' '.join(reportlocal.joined_spaces(log, checks))
    assert 'to 1 joined heading for' in said and '1 spoken text reads otherwise than intended' in said
    assert '**Check:**' not in ' '.join(reportlocal.joined_spaces(log, checks, told=True))


@pytest.mark.parametrize('count', [1, 3])
def test_captions_of_hidden_pictures_are_listed_once(tmp_path, count):
    rows = [
        {'obj': f'{n} 0', 'page': 1 + n % 2, 'figures': ['8 0'], 'text': f'Part {n} | “ʻĀina”', 'label': 'x'}
        for n in range(count)
    ]
    md, record = report(tmp_path, [], {'decorative_captions': rows})
    page = (tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')
    page = page.replace('&nbsp;', ' ')
    sentence = reportlocal.made_ordinary(count)
    assert sentence.startswith(f'{count} caption') and md.count(sentence) == 1
    (listed,) = [s for s in record['sections'] if s['key'] == 'decorative-captions']
    texts = [item['text'] for item in listed['items']]
    for row in rows:
        assert f'| PDF {row["page"]} | {row["text"].replace("|", chr(92) + "|")} |' in texts
    assert record['apply']['decorative_captions'] == rows
    (notice,) = re.findall(r'<p class="advisory-note">.*?</p>', page)
    notice = html.unescape(notice)
    assert (
        sentence in notice
        and (' It is on ' if count == 1 else ' They are on ') in notice
        and f'href="#{listed["anchor"]}"' in notice
        and 'PDF 1' in notice
    )
    assert ('PDF 2' in notice) == (count > 1)
    assert not [issue for issue in record['glance']['issues'] if 'caption' in issue['text'].lower()]


def test_the_section_is_not_taken_for_the_one_on_loose_captions(tmp_path):
    """lib/glance.py finds a section by a word of its title: the row on captions left loose must not lead here."""
    assert 'captions' not in reportlocal.CAPTIONS_TITLE.lower()
    source = open(report_html.G.__file__, encoding='utf-8').read()
    words = [
        w for call in re.findall(r"\bsec\(((?:\s*'[^']*',?)+)\s*\)", source) for w in re.findall(r"'([^']*)'", call)
    ]
    assert len(words) > 20 and not [w for w in words if w.lower() in reportlocal.CAPTIONS_TITLE.lower()]
