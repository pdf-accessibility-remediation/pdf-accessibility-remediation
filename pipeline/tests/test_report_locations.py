"""Where: every row that asks a person to do something says on which page, or names one place that can be found: a group of tags, the top of the
tag tree. "See the details", a link to a whole section or the number of an object is no place.
The few rows about the whole book are listed below, each with its reason. Read from review.html's To-Do and Deferred, and from the Overview of
the saved reports in tests/baseline/.

    python -m pytest tests/test_report_locations.py -q
"""

import glob
import os
import re
from typing import NamedTuple

import pytest
from lxml import html as lxml_html
from test_band_whole_lines import report

from lib import sections

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = re.compile(r'\bPDF (\d+)(?:–(\d+))?')

# a place that can be found without a page
EMPTY_TAGS = 'a group of tags, each with a page or a text of its own under "Empty Tags"'
PLACES = (
    (r"^Elements outside the document's main container: [\d,]+ elements? ", 'the top of the tag tree'),
    (r'listed under "Empty Tags"', EMPTY_TAGS),
)
# rows about the whole book: no page would say more
WHOLE_BOOK = {
    'OCR text approval': r'^OCR text not reviewed',
    'OCR sampling': r'^Text layer not compared with OCR on enough pages',
    'a check that did not run': r'(?:: not checked|not compared: veraPDF did not run on both files|→ after: not recorded \(.*\))$',
    'title and language of the document': r'^Document title or language not set',
}
# steps of the To-Do list about the whole book, by the key that names their button
WHOLE_BOOK_STEPS = {
    'wo:review': "the review of the AI's decisions",
    'eval:do': 'the final evaluation',
    'lang:notdone': 'the language step, which a new run makes',
}


class Row(NamedTuple):
    text: str
    pages: str  # its "Pages" cell
    step: str = ''


def in_bounds(text: str, count: int) -> bool:
    """Whether a text names a page, and only pages that the PDF has."""
    named = [int(n) for pair in PAGES.findall(text) for n in pair if n]
    return bool(named) and all(1 <= n <= count for n in named)


def empty_tags_found(text: str, count: int, md: str) -> bool:
    """Whether the section "Empty Tags" of review.md names as many kept tags as the row says, each by a page that the PDF has or, for a tag without
    a page, by a text that can be looked for in the tag tree."""
    kept = re.search(r'\b([\d,]+) (?:empty tags? )?kept\b', text)
    section = re.search(r'^### \d+\. Empty Tags\b.*\n((?:(?!#).*\n?)*)', md, re.M)
    if not kept or not section:
        return False
    listed = re.findall(r'^- \*\*Kept, empty: (.*)$', section[1], re.M)
    usable = [x for x in listed if (in_bounds(x, count) if PAGES.search(x) else re.search(r'"[^"]*\w[^"]*"', x))]
    return len(usable) == len(listed) == int(kept[1].replace(',', '')) > 0


def place(row: Row, count: int, md: str = '') -> str | None:
    """What tells a person where to look: "page", a kind of place, an exception, or None. md: the whole review.md, for a row that sends to a section."""
    if in_bounds(f'{row.text} {row.pages}', count):
        return 'page'
    if PAGES.search(f'{row.text} {row.pages}'):
        return None  # a page that the PDF does not have
    if row.step:
        return row.step if row.step in WHOLE_BOOK_STEPS else None
    for pattern, name in PLACES:
        if re.search(pattern, row.text):
            return name if name != EMPTY_TAGS or empty_tags_found(row.text, count, md) else None
    return next((name for name, pattern in WHOLE_BOOK.items() if re.search(pattern, row.text)), None)


def words(node: lxml_html.HtmlElement) -> str:
    return re.sub(r'\s+', ' ', node.text_content().replace('\xa0', ' ')).strip()


def rows_of(page: str) -> list[Row]:
    """The rows of To-Do and of Deferred, as review.html shows them."""
    tree = lxml_html.fromstring(page)
    out = []
    for step in tree.xpath('//ul[@class="steps"]/li'):
        key = step.xpath('.//p[@class="do"]/@data-step')
        out.append(
            Row(
                words(step.xpath('./h3')[0]) + ' ' + ' '.join(words(p) for p in step.xpath('./p')),
                '',
                key[0] if key else 'none',
            )
        )
        out += [
            Row(words(x.xpath('./div')[0]), words(x.xpath('./div[@class="refs"]')[0]))
            for x in step.xpath('.//li[@data-kind]')
        ]
    for row in tree.xpath('//table[@id="issues"]//tr[@data-kind]'):
        what, _kind, pages, _link = row.xpath('./td')
        for note in what.xpath('.//*[@class="note"]'):
            note.drop_tree()  # the advice may name a page as an example
        out.append(Row(words(what), words(pages)))
    return out


def overview(md: str) -> list[Row]:
    """The rows of "Top issues", with their cells as they are read: a "|" of the book is written "\\|" there. The last row only counts the others."""
    table = md.split('| Top issues | Pages | Where |', 1)[1].split('\n\n')[0].splitlines()[2:]
    cells = [sections.cells(line) for line in table]
    return [Row(row[0], row[1]) for row in cells if not re.match(r'… and [\d,]+ more$', row[0])]


# ------------------------------------------------------------------ review.html
def book(tmp_path, **checks) -> tuple[list[Row], str]:
    """(the rows of review.html, review.md) of a book of two pages with many kinds of findings."""
    tree = {
        'root_children': {'Document': 1, 'P': 3},
        'parenttree_missing': 1,
        'parenttree_missing_pages': [1],
        'parenttree_mismatched': 0,
        'content_mcids_not_in_tree': 1,
        'content_mcids_not_in_tree_pages': [2],
        'annotations_unresolved': 1,
        'annotations_unresolved_pages': [1],
        'annotations_unresolved_nonlink': 1,
        'annotations_without_Contents': 1,
        'annotations_without_Contents_pages': [2],
        'stale_OBJRs': 0,
        'nested_Link_in_Link': 1,
        'nested_Link_in_Link_pages': [2],
    }
    wcag = {
        'alt_text': {'flagged': 1, 'figures': 2, 'examples': [{'page': 2, 'alt': 'img.jpg', 'why': 'file name'}]},
        'tables_without_header': [{'page': 1}],
        'reading_order': {
            'flagged': [{'page': 2, 'jumps_up': 3}],
            'flagged_count': 1,
            'pages_checked': 2,
            'read_across': [],
        },
        'section_order': {
            'flat': False,
            'flagged': [],
            'late': [],
            'new': [],
            'new_count': 0,
            'flagged_count': 0,
            'original_flagged': 0,
            'containers': 2,
        },
        'title_generic': False,
        'links_generic': [{'page': 1, 'text': 'click here'}],
        'headings': {'empty': [], 'long': [], 'repeated': [{'page': 2, 'text': 'Notes'}]},
    }
    order = {
        'move_section': [{'pages': [1, 2], 'after_page': 1}],
        'deferrals': [{'what': 'Check the map', 'why': 'x', 'pages': [2]}],
    }
    log = {
        'rejected': [{'op': 'move_section', 'why': 'the place to move this section to was not found'}],
        'deferred': [{'what': 'A figure left where it is', 'why': 'x', 'page': 1}],
        'empty_tags': {
            'kept': [{'tag': 'P', 'type': 'P', 'page': None, 'why': ['carries /ActualText "Copyright Page"']}]
        },
    }
    index = {'dangling': 0, 'dangling_examples': [], 'stale_entries': 0}
    why = 'not a single-run figure listed in the digest'
    dropped = [
        {'where': 'artifacts.elements', 'item': {'obj': '10 0', 'type': 'Layout', 'label': 'ornament'}, 'why': why}
    ]
    md, _record = report(
        tmp_path,
        [],
        log,
        checks={'tree': tree, 'wcag': wcag, 'index': index, **checks},
        order=order,
        dropped=dropped,
        digest={'elements': [{'obj': '10 0', 'page': 2}]},
    )
    return rows_of((tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')), md


def baselines() -> list[str]:
    return sorted(
        os.path.basename(os.path.dirname(path)) for path in glob.glob(os.path.join(HERE, 'baseline', '*', 'review.md'))
    )


def baseline(name: str) -> tuple[list[Row], int, str]:
    with open(os.path.join(HERE, 'baseline', name, 'review.md'), encoding='utf-8') as file:
        md = file.read()
    count = re.search(r'^([\d,]+) pages? · ', md, re.M)
    assert count, f'{name}: no page count'
    return overview(md), int(count[1].replace(',', '')), md


def test_every_row_of_the_page_says_where(tmp_path):
    rows, md = book(tmp_path)
    assert len(rows) >= 14 and any(row.step for row in rows)
    assert [row for row in rows if place(row, 2, md) is None] == []
    texts = ' '.join(row.text for row in rows)
    for kind in (
        'Nested links',
        'Annotations not tied',
        'orphan run',
        'section move',
        'decision by the AI was not used',
        'Check the map',
        'listed under "Empty Tags"',
    ):
        assert kind in texts, kind
    assert not re.search(r'\b\d+ 0\b|\bobj\b', texts)


@pytest.mark.parametrize('name', baselines())
def test_every_row_of_a_saved_overview_says_where(name):
    rows, count, md = baseline(name)
    assert [row.text for row in rows if place(row, count, md) is None] == []


def test_every_exception_is_needed(tmp_path):
    """An exception that no row uses would hide the next row that is written like it."""
    (tmp_path / 'a').mkdir()
    (tmp_path / 'b').mkdir()
    used = set()
    for rows, md in (book(tmp_path / 'a'), book(tmp_path / 'b', wcag=None)):
        used |= {place(row, 2, md) for row in rows}
    for name in baselines():
        rows, count, md = baseline(name)
        used |= {place(row, count, md) for row in rows}
    assert {*WHOLE_BOOK, *WHOLE_BOOK_STEPS, *(name for _pattern, name in PLACES)} <= used
    assert len(WHOLE_BOOK) + len(WHOLE_BOOK_STEPS) + len(PLACES) <= 12


# ------------------------------------------------------------------ the check itself
@pytest.mark.parametrize(
    'text, pages',
    [
        ('Nested links (a link inside another link): 11', 'see §11'),
        ('Nested links (a link inside another link): 11', 'see the details'),
        ('Marked text not reachable from the tag tree: 1 orphan run', 'see Automated Checks'),
        ('A decision by the AI was not used: "ornament" (10867 0)', ''),
        ('Work-order decisions not applied: 1 section move (the place was not found)', 'see §19'),
        ('Nested links: 1 (PDF 9)', 'PDF 9'),  # the PDF has eight pages
        ('Nested links: 1 (PDF 0)', ''),
        ('Nested links: 2 (PDF 3, PDF 12)', ''),
        ('Pages to compare: PDF 7–9', ''),
        ('OCR text', 'see §1'),
    ],
)
def test_a_row_without_a_place_is_found(text, pages):
    assert place(Row(text, pages), 8) is None


KEPT_ROW = Row('2 empty tags kept (13 removed): something refers to them (listed under "Empty Tags")', 'see §7')
BY_TEXT = '- **Kept, empty: P (page: not on this tag)**, because it carries the spoken text "Copyright Page".\n'
BY_PAGE = '- **Kept, empty: Span on PDF 8 (printed 2)**, because a bookmark refers to it.\n'
NOWHERE = '- **Kept, empty: Span (page: not on this tag)**, because a bookmark refers to it.\n'


def kept_tags(*lines: str, title: str = '### 7. Empty Tags (13 removed, 2 kept)') -> str:
    return f'# Review\n\n{title}\n\nWhy a tag is kept.\n\n- Removed: 13 P\n{"".join(lines)}\n### 8. Links\n\n{BY_TEXT}'


def test_a_group_of_empty_tags_is_a_place_when_each_can_be_found():
    assert place(KEPT_ROW, 8, kept_tags(BY_TEXT, BY_PAGE)) == EMPTY_TAGS


@pytest.mark.parametrize(
    'md',
    [
        '',
        kept_tags(BY_TEXT, BY_PAGE, title='### 7. Tags'),
        kept_tags(),
        kept_tags(BY_TEXT),
        kept_tags(BY_TEXT, NOWHERE),
        kept_tags(BY_TEXT, BY_TEXT.replace('Copyright Page', ' ')),
        kept_tags(BY_TEXT, BY_PAGE.replace('PDF 8', 'PDF 9')),
        kept_tags(BY_TEXT, BY_PAGE, NOWHERE),
    ],
    ids=[
        'no report',
        'no such section',
        'no tag listed',
        'one of two listed',
        'neither a page nor a text',
        'an empty text',
        'a page that the PDF does not have',
        'more tags than the row says',
    ],
)
def test_a_group_of_empty_tags_without_its_details_is_no_place(md):
    assert place(KEPT_ROW, 8, md) is None


@pytest.mark.parametrize('step', ['none', 'safety:damage', 'ocr:finish'])
def test_a_step_without_a_place_is_found(step):
    assert place(Row('Safety Checks: Failed', '', step), 8) is None
    assert place(Row('Safety Checks: Failed on PDF 3', '', step), 8) == 'page'


def test_the_rows_are_read_as_they_are_shown():
    page = (
        '<ul class="steps"><li><h3>Safety Checks: Failed</h3><p class="do" data-step="safety:damage">Do not ship it.</p>'
        '<ul><li data-kind="check"><div>Lost text</div><div class="refs"><a href="#x">Details</a></div></li></ul></li></ul>'
        '<table id="issues"><tr><th>What</th></tr><tr data-kind="ai"><td>Row<div class="note">As on PDF 2.</div></td>'
        '<td>AI</td><td>see the details</td><td><a href="#y">Details</a></td></tr></table>'
    )
    rows = rows_of(f'<html><body>{page}</body></html>')
    assert [row.text for row in rows] == ['Safety Checks: Failed Do not ship it.', 'Lost text', 'Row']
    assert [place(row, 8) for row in rows] == [None, None, None]


def test_a_bar_in_the_text_does_not_move_the_cells():
    md = '| Top issues | Pages | Where |\n|---|---|---|\n| "a \\| PDF b" lost | see §2 | [§2](#2-x) |\n| … and 3 more | | §4 |\n\nEnd'
    assert overview(md) == [Row('"a | PDF b" lost', 'see §2')]
