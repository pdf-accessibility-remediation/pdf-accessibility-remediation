"""report_html_helpers.py: small parts of review.html (report_html.py) that need nothing of the page around them.

unplaced_note(rows)               ", including 3 language tags not placed", for the line that counts "Deferred" by source
pipeline_note(rows)               the same, and how many rows of the table hold the findings when it has fewer rows than findings
no_pages(finding)                 the "Pages" cell of a finding without a page
notices(record, anchors, …)       links to what a person may look at, which count nowhere and hold nothing back
CLEAR_SEARCH                      the script that empties a section's search before a link lands in that section
"""

from collections.abc import Callable, Container
from html import escape
from typing import Any

from lib import reportlocal, samerows, topics
from lib.joinedheads import joined_check_count, notice_target

UNPLACED = 'lang:unplaced'  # the `src` of lib/glance.py's row for them
NOTICE_CLASS = 'advisory-note'  # never .linked or .edits: webapp/panel.css hides those on the app's run page, whose panel says the same
WHOLE_BOOK = {'check:One Document root'}  # findings about the document's outermost tags, which stand on no page

# A search inside a section hides the rows without its words, and one of those may be where a link goes. This runs before the page's own
# click handler (true: on the way down), which opens the section and moves the focus.
CLEAR_SEARCH = r"""
document.addEventListener('click', function (e) {
  var a = e.target.closest && e.target.closest('a[href^="#"]');
  var el = a && document.getElementById(a.getAttribute('data-item') || a.getAttribute('href').slice(1));
  var section = el && el.closest('details.sec');  // the row around all sections holds the search of each
  var q = section && section.querySelector('.secsearch input');
  if (q && q.value) { q.value = ''; q.dispatchEvent(new Event('input')); }
}, true);
"""


def unplaced_note(rows: list[dict[str, Any]]) -> str:
    """How many of the findings are language tags that were not placed, in the words of review.md's "Needs a person" line, or ''."""
    count = sum(row.get('n', 1) for row in rows if row.get('src') == UNPLACED)
    return f', including {count:,} language tag{"" if count == 1 else "s"} not placed' if count else ''


def pipeline_note(rows: list[dict[str, Any]]) -> str:
    """What follows "17 deferred by the pipeline": why the table has fewer rows than that. A row for language tags that were not placed is named; the
    rows that hold several findings of one kind (lib/topics.py fold_issues) are counted."""
    shown = [row for row in topics.fold_issues(rows) if 'executor' in samerows.sources(row['first'])]
    grouped = any(row['count'] > 1 and row['first'].get('src') != UNPLACED for row in shown)
    said = f', grouped into {len(shown):,} row{"" if len(shown) == 1 else "s"}' if grouped else ''
    return unplaced_note(rows) + said


def no_pages(finding: dict[str, Any]) -> str:
    """The "Pages" cell of a finding that names none."""
    return 'Whole book' if finding.get('src') in WHOLE_BOOK else 'see the details'


def _notice(text: str) -> str:
    return f'<p class="{NOTICE_CLASS}">{text}</p>'


def _joined_headings(record: dict[str, Any], anchors: Container[str]) -> str:
    count = joined_check_count(record.get('apply'))
    anchor = notice_target(record.get('sections'), 'headings')
    if not count or anchor not in anchors:
        return ''
    return _notice(f'<a href="#{escape(anchor)}">Listen to {count:,} joined heading{"" if count == 1 else "s"}</a>')


def _hidden_captions(
    record: dict[str, Any], anchors: Container[str], page: Callable[[int], str], page_links: Callable[[str], str]
) -> str:
    listed = (record.get('apply') or {}).get('decorative_captions')
    rows = [row for row in listed if isinstance(row, dict)] if isinstance(listed, list) else []
    if not rows:
        return ''
    pages = sorted({row['page'] for row in rows if type(row.get('page')) is int and row['page'] > 0})
    they, what = ('It is', 'the caption') if len(rows) == 1 else ('They are', 'the captions')
    where = f' {they} on {page_links(escape(", ".join(map(page, pages))))}.' if pages else ''
    anchor = notice_target(record.get('sections'), reportlocal.CAPTIONS_KEY)
    link = f' <a href="#{escape(anchor)}">See {what}</a>' if anchor in anchors else ''
    return _notice(f'{escape(reportlocal.made_ordinary(len(rows)))}{where}{link}')


def notices(
    record: dict[str, Any], anchors: Container[str], page: Callable[[int], str], page_links: Callable[[str], str]
) -> str:
    """The notices under "Ready to Ship?". anchors: the sections drawn on this page; page: how a page is cited; page_links: makes its citations
    links. They are advice: no count, no page mark and no requirement reads them."""
    return _joined_headings(record, anchors) + _hidden_captions(record, anchors, page, page_links)
