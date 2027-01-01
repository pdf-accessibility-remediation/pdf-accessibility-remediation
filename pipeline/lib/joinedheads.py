"""joinedheads.py: the headings that a label or a subtitle was joined to (lib/apply_headings.py log_joined_headings), as the report shows them,
and which of them a person should listen to.

few_spaces_measured(intake)       does the text layer mark few word breaks with a space? None: that was not counted
few_spaces(intake)                the same, with False for "not counted"
joined_headings(log, intake, pg)  the report's lines about the joined headings
listen_rows(apply_log)            the joined headings in which words touch
joined_check_count(apply_log)     how many those are
notice_target(sections, key)      where a section of the report begins, for a link to it
"""

import re
from collections.abc import Callable
from typing import Any

from lib.report_helpers import exact_cell

PLACES_SHOWN = 5  # of one heading, in its cell of the table
# every control character (Unicode's "Cc") but the tab and the line breaks, which are spaces in a table
INVISIBLE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f]')


def _has_invisible(*texts: object) -> bool:
    return any(INVISIBLE.search(str(text or '')) for text in texts)


def _visible_cell(text: object) -> str:
    """A text of the PDF for a cell of these tables, without its control characters: a chapter number may have a BEL after it, which nothing
    prints. No space takes the place of one, since the tables say where a space is missing. The log and the record keep the text as it is, and
    everything else that quotes the PDF has a mark for each (lib/report_helpers.py exact_cell)."""
    shown = exact_cell(INVISIBLE.sub('', str(text or '')))
    return shown if shown or not _has_invisible(text) else '(no visible text)'


def _omitted_note(count: int) -> list[str]:
    """What the reader is told when `count` rows of a table are shown without their control characters."""
    if not count:
        return []
    return [
        f'Invisible control characters are left out of {count} row{"" if count == 1 else "s"} here so that the text can be read. '
        'This changes only the table, not the PDF.',
        '',
    ]


def _count(value: object) -> int | None:
    """A saved count, or None for anything that is not one."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def few_spaces_measured(intake: dict[str, Any] | None) -> bool | None:
    """Whether the book's text layer, as intake counted it, marks fewer than one word break in ten with a space character. None when there is no
    usable count: a PDF that came with tags has no intake."""
    counted = intake.get('word_breaks') if isinstance(intake, dict) else None
    if not isinstance(counted, dict):
        return None
    spaces, gaps = _count(counted.get('space_characters')), _count(counted.get('gaps_only'))
    if spaces is None or gaps is None or spaces + gaps == 0:
        return None
    return 9 * spaces < gaps


def few_spaces(intake: dict[str, Any] | None) -> bool:
    """few_spaces_measured(), with False when it wasn't counted."""
    return bool(few_spaces_measured(intake))


def _spaces_cell(row: dict[str, Any], whole: bool) -> str:
    """What the table says of the spaces in one heading. `whole`: the book has few spaces, so all of the heading is to be checked."""
    named = [f'"{_visible_cell(a)}" and "{_visible_cell(b)}"' for a, b in row['touching']]
    more = f', and in {len(named) - PLACES_SHOWN} more places' if len(named) > PLACES_SHOWN else ''
    places = ', '.join(named[:PLACES_SHOWN]) + more
    if whole:
        return f'**CHECK** the whole heading. Its lines meet at {places}' if named else 'A space where its lines meet'
    return f'**CHECK**: no space between {places}' if named else 'OK'


def joined_headings(log: dict[str, Any], intake: dict[str, Any] | None, pg: Callable[[int], str]) -> list[str]:
    """The headings that a label or a subtitle was joined to, each once, with the text that the finished PDF has. A log from before apply.py read
    that text (`joined_headings`) names the lines and their titles only. `pg` writes a page's number as the report cites it."""
    joined, rows = log.get('joined') or [], log.get('joined_headings')
    if not joined or rows == []:
        return []
    if rows is None:
        return [
            "Labels and subtitles joined to their chapter's title. How each heading reads now was not recorded:",
            '',
            '| Page | Text | Joined to |',
            '|---|---|---|',
            *(
                f'| {pg(row.get("page"))} | {_visible_cell(row["text"])} | {_visible_cell(row["into"])} |'
                for row in joined
            ),
            '',
            *_omitted_note(sum(_has_invisible(row['text'], row['into']) for row in joined)),
        ]
    few = few_spaces(intake)
    # a page that was read by OCR since has a new text, which the count is not about
    read_since = set(((intake or {}).get('ocr') or {}).get('pages_with_ocr_text') or [])
    checked = [(row, few and row.get('page') not in read_since) for row in rows]
    omitted = sum(
        _has_invisible(row['text'], *row['lines'], *(x for pair in row['touching'] for x in pair)) for row in rows
    )
    exactly = (
        'as its text stands in the PDF, without invisible control characters'
        if omitted
        else 'exactly as its text stands in the PDF'
    )
    out = [
        f"Labels and subtitles read as part of their chapter's title. The heading is shown {exactly}:",
        '',
        '| Page | Lines joined | Heading in the PDF | Spaces between words |',
        '|---|---|---|---|',
        *(
            f'| {pg(row.get("page"))} | {_visible_cell(" · ".join(row["lines"]))} | {_visible_cell(row["text"])} | {_spaces_cell(row, whole)} |'
            for row, whole in checked
        ),
        '',
        *_omitted_note(omitted),
    ]
    touching = [whole for row, whole in checked if row['touching']]
    if count := touching.count(False):
        out[:0] = [
            f'**Check the spaces in {count} joined heading{"" if count == 1 else "s"}.** Some words touch in the PDF, so a screen reader may read two words as one. '
            "Listen to each heading marked CHECK below, and add the missing space in the PDF's tags where it is required.",
            '',
        ]
    if count := touching.count(True):
        out[:0] = [
            f"**Check how {count} joined heading{' reads' if count == 1 else 's read'} aloud.** Words in this book's text layer rarely have spaces between them; "
            'check how the whole heading reads aloud. One space added where its lines meet may not be enough.',
            '',
        ]
    return out


def _is_pair(value: object) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(text, str) for text in value)


def listen_rows(apply_log: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The joined headings of a log, or of a record's `apply`, in which two words touch: the rows as they are saved, in their order. A row counts
    with one pair that can be read, so that a damaged one beside it doesn't hide the heading."""
    rows = apply_log.get('joined_headings') if isinstance(apply_log, dict) else None
    if not isinstance(rows, list):
        return []
    found = []
    for row in rows:
        touching = row.get('touching') if isinstance(row, dict) else None
        if isinstance(touching, (list, tuple)) and any(_is_pair(pair) for pair in touching):
            found.append(row)
    return found


def joined_check_count(apply_log: dict[str, Any] | None) -> int:
    """How many joined headings a person should listen to: headings, not the places in them."""
    return len(listen_rows(apply_log))


def notice_target(sections: list[dict[str, Any]] | None, key: str) -> str | None:
    """The anchor of the one section with this key (lib/sections.py to_sections). None when no section has it, or more than one."""
    found = []
    for section in sections or []:
        if not isinstance(section, dict) or section.get('key') != key:
            continue
        anchor = section.get('anchor') or section.get('id')
        if isinstance(anchor, str) and anchor:
            found.append(anchor)
    return found[0] if len(found) == 1 else None
