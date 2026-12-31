"""notapplied.py: review.md's "Decisions Not Applied" in words for library staff, drawn in review.html as well. The log (apply.py) and the
validator name a decision by its operation and by the number of a tag ("artifact folio (118, 0)", "artifacts.elements"), which nobody can look up;
the record keeps those words. Here each decision has its kind, what the AI wrote for it, its page and the reason.

located(refused, moves, page_of)     the refused decisions, each with the page it is for
lines(decisions, …)                  the section's lines under its heading
"""

import collections
import re
from collections.abc import Callable
from typing import Any

from lib import plainwhy
from lib.sections import in_cell, line

MANY = 10  # with more, a table of what they have in common comes first
SHOWN = 160  # characters of a text that the AI wrote

# the validator's `where`: the kind of decision. The first that fits
DROPPED = (
    ('artifacts.elements', 'item to hide as decoration'),
    ('artifacts.text_rules', 'rule for hiding running heads or page numbers'),
    ('artifacts.untagged', 'rule for text without a tag'),
    ('artifacts', 'text to hide as decoration'),
    ('toc', 'contents page'),
    ('ocr_words', 'reading of a misread word'),
    ('rolemap', 'tag name'),
    ('alt', 'alt text'),
    ('page_figures', 'picture of a whole page'),
    ('page_readings', 'reading of a page'),
    ('actual_text', 'spoken text'),
    ('retype', 'change of tag type'),
    ('tables', 'table headers'),
    ('flatten', 'list or table to turn into paragraphs'),
    ('keep_lists', 'list to keep as a list'),
    ('join', 'line to join to a heading'),
    ('merge', 'joining of two tags'),
    ('move_section', 'section move'),
    ('captions', 'captions'),
    ('notes_for_reviewer', 'note for the reviewer'),
    ('notes', 'notes'),
    ('sections', 'section of the book'),
    ('document.title', 'document title'),
    ('document.lang', 'document language'),
    ('language_parts', 'language'),
    ('deferrals', 'note for a person'),
)
OTHER = 'decision by the AI'

# what apply.py's operation says beside its kind: a label of the AI's, a style of the book, a word
NAMED = (
    re.compile(r'^artifact (?!p\d+ mcid\b|\S+ \d+ mcid\b|PDF |\d+ \d+$)(.+?)(?: \(\d+, \d+\))?$', re.S),
    re.compile(r'^merge (.+?) \(\d+, \d+\)$', re.S),
    re.compile(r'^rolemap (.+?)(?: → .+)?$', re.S),
    re.compile(r'^ocr_words "(.+)"$', re.S),
    re.compile(r'^rule_headings (?!\d+ \d+$)(.*\s.*)$', re.S),
)
TAG = re.compile(r'(?:^| )\(?(\d+),? (\d+)\)?$')
PAGE = re.compile(r'\bPDF (\d+)\b|^artifact p(\d+) mcid\b')
WHICH_MOVE = re.compile(r'^move (\d+) \(PDF ')
# a reason that quotes the book: its own words after the kind of the reason
QUOTES = re.compile(r'(?:: )((?:the text in the PDF reads|printed) ".*)$', re.S)
COPIED = re.compile(r'^alt text on the page scan of .*? refused: (.*)$', re.S)
OBJECT = re.compile(r' ?\((?:Figure )?\d+ \d+\)')


def _number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def located(
    refused: list[dict[str, Any]], moves: list[dict[str, Any]], page_of: Callable[[str], int | None]
) -> list[dict[str, Any]]:
    """apply.py's refused and failed decisions, each with the page it is for where that is known: a copy, since other steps read the log. moves: the
    work order's section moves, in order; page_of: the page of a tag."""
    out = []
    for row in refused:
        op, why = str(row.get('op') or ''), str(row.get('why') or '')
        found: dict[str, Any] = {}
        if _number(row.get('page')) is None:
            if op == 'move_section':
                named = WHICH_MOVE.match(why)
                at = int(named[1]) - 1 if named else 0 if len(moves) == 1 else -1
                pages = moves[at].get('pages') if 0 <= at < len(moves) else None
                if isinstance(pages, list) and len(pages) == 2 and all(map(_number, pages)) and pages[0] <= pages[1]:
                    found = {'page': pages[0], 'pages': pages}
            elif named := PAGE.search(op):
                found = {'page': int(named[1] or named[2])}
            elif (named := TAG.search(op)) and (page := _number(page_of(f'{named[1]} {named[2]}'))):
                found = {'page': page}
        out.append({**row, **found})
    return out


def _short(text: object) -> str:
    said = ' '.join(str(text).split())
    return said if len(said) <= SHOWN else said[:SHOWN].rsplit(' ', 1)[0].rstrip(' ,;:.') + '…'


def _wrote(where: str, item: Any, row: dict[str, Any]) -> str:
    """What the AI wrote for a decision that the validator dropped, in quotation marks."""
    if isinstance(item, str):
        return f'"{_short(item)}"' if item.strip() and not plainwhy.TAG_NUMBER.match(item) else ''
    if not isinstance(item, dict):
        return ''
    if where.startswith('rolemap'):
        return ', '.join(f'"{_short(style)}" as "{_short(tag)}"' for style, tag in item.items())
    if item.get('reads'):
        was = f'"{_short(row["text"])}" as ' if row.get('text') else ''
        return f'{was}"{_short(item["reads"])}"'
    for key in ('label', 'title', 'alt', 'text', 'what', 'form'):
        if isinstance(item.get(key), str) and item[key].strip():
            return f'"{_short(item[key])}"'
    styles = item.get('entry_styles')
    if isinstance(styles, list) and styles:
        return ', '.join(f'"{_short(style)}"' for style in styles)
    return f'"{_short(item["type"])}"' if where.startswith('retype') and item.get('type') else ''


def _kind(row: dict[str, Any]) -> tuple[str, str]:
    """(the kind of decision, what was written for it)."""
    op = str(row.get('op') or '')
    if op:
        kind = next((one for pattern, (one, _several) in plainwhy.KINDS if pattern.match(op)), OTHER)
        wrote = next((m[1] for pattern in NAMED if (m := pattern.match(op))), '')
        return kind, f'"{_short(wrote)}"' if wrote else ''
    where = str(row.get('where') or '')
    kind = next((kind for start, kind in DROPPED if where.startswith(start)), OTHER)
    return kind, _wrote(where, row.get('item'), row)


def _name(row: dict[str, Any]) -> str:
    kind, wrote = _kind(row)
    return kind[0].upper() + kind[1:] + (f': {wrote}' if wrote else '')


def _reason(row: dict[str, Any], count: int | None, quotes: bool = True) -> str:
    """Why it was not applied. quotes: with the words of the book that the reason names."""
    why = str(row.get('why') or row.get('error') or '')
    if copied := COPIED.match(why):
        said = copied[1] if quotes else plainwhy.refused(why)
    else:
        item = row.get('item') if row.get('item') is not None else row.get('pages')
        said = plainwhy.refused(why, None, item, count)
        if quotes and (own := QUOTES.search(why)) and own[1] not in said:
            said = f'{said}: {own[1]}'
    return OBJECT.sub('', said)


def _pages(row: dict[str, Any], count: int | None) -> list[int]:
    if row.get('op'):
        pages = row.get('pages') or [row.get('page')]
        pages = range(pages[0], pages[1] + 1) if len(pages) == 2 and all(map(_number, pages)) else pages
    else:
        pages = plainwhy.item_pages(row)
        if str(row.get('where') or '').startswith('toc') and len(pages) == 2 and 0 < pages[0]:
            pages = range(pages[0], min(pages[1], count or pages[1]) + 1)
    return [page for page in pages if _number(page) and page <= (count or page)]


def lines(
    decisions: list[dict[str, Any]],
    cite: Callable[[list[int]], str],
    count: int | None,
    built: Callable[[dict[str, Any]], str],
) -> list[str]:
    """One line for each decision, and with more than MANY a table that counts those alike first. cite: words for a list of pages; count: the PDF's
    pages; built: what became of a contents page all the same."""
    out = []
    if len(decisions) > MANY:
        alike = collections.Counter((_name(row), _reason(row, count, quotes=False)) for row in decisions)
        out += ['| What | Why | Count |', '|---|---|---:|']
        out += [
            line(f'| {in_cell(name)} | {in_cell(why)} | {number} |', entry=False)
            for (name, why), number in alike.most_common()
        ]
        out += ['', 'Each one:', '']
    for row in decisions:
        pages = _pages(row, count)
        on = f' on {cite(pages)}' if pages else ''
        why = f'{_reason(row, count)}{built(row)}'
        out.append(line(f'- **{_name(row)}**{on}: {why}{"" if why.endswith((".", "…")) else "."}', pages=pages))
    return out
