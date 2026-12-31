"""reportlocal.py: review.md's lines about two things that the pipeline did by its own rules, so no decision of the AI stands behind them.

ai_spoken_items(log)         the spoken texts that the AI's work order asked for, without the pipeline's own
spoken_faults(wrong, moved)  what verify.py found wrong in them
joined_spaces(log, checks)   the spaces it added to joined headings
deferred_count(rows)         how many places the pipeline deferred, in how many findings
made_ordinary(count)         one sentence about captions whose picture was hidden, for review.html too
hidden_captions(log, pg)     the section that lists those captions
"""

from collections.abc import Callable, Iterable
from typing import Any

from lib.report_helpers import exact_cell
from lib.sections import line

CAPTIONS_KEY = 'decorative-captions'
# without the word "captions": lib/glance.py finds the section on captions left loose by that word in its title
CAPTIONS_TITLE = 'Caption text beside hidden decorative pictures'


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _is_local(item: dict[str, Any]) -> bool:
    return item.get('source') == 'local' or item.get('outcome') == 'join_space'


def ai_spoken_items(log: dict[str, Any]) -> list[dict[str, Any]]:
    """The items of `spoken_text` in apply.py's log that answer a decision of the AI. The spaces that the pipeline adds to a joined heading by its
    own rule are written in the same way and stand in the same list."""
    return [item for item in _rows((log.get('spoken_text') or {}).get('items')) if not _is_local(item)]


def spoken_faults(wrong: int, moved: int) -> str:
    """verify.py's count of the spoken texts that are not as they were written, in words."""
    return (
        f'{wrong:,} spoken text{" reads" if wrong == 1 else "s read"} otherwise than intended and '
        f'{moved:,} placed spoken text{" does not match its" if moved == 1 else "s do not match their"} words'
    )


def joined_spaces(log: dict[str, Any], checks: dict[str, Any], told: bool = False) -> list[str]:
    """What the pipeline did about the missing spaces in joined headings. checks: verify.py's record, which reads each one in the finished PDF;
    told: another section says already what that check found."""
    added = _count((log.get('join_spaces') or {}).get('written'))
    if not added:
        return []
    one = added == 1
    out = [
        f'The pipeline added the missing spaces to {added:,} joined heading{"" if one else "s"} for screen readers. '
        f'The printed text of {"that heading" if one else "those headings"} did not change.',
        '',
    ]
    read = checks.get('spoken_text') or {}
    wrong, moved = _count(read.get('reads_otherwise')), _count(read.get('span_mismatches'))
    if (wrong or moved) and not told:
        out += [
            f'**Check:** in the finished PDF, {spoken_faults(wrong, moved)}. A person checks these in the tags.',
            '',
        ]
    return out


def deferred_count(rows: Iterable[dict[str, Any]] | None) -> str:
    """How many places the pipeline deferred, and in how many findings where several places are one: the Overview counts the findings. It leaves out
    those for PDF/UA only, so they are named apart."""
    rows = list(rows or [])
    whats = [row.get('what') for row in rows if row.get('scope') != 'pdfua']
    places, findings, other = len(whats), len(set(whats)), len(rows) - len(whats)
    if other and not places:
        return f'{other:,} deferred for PDF/UA only'
    said = f'{places:,} deferred'
    if places != findings:
        said = f'{places:,} places deferred in {findings:,} finding{"" if findings == 1 else "s"}'
    return said + (f', and {other:,} for PDF/UA only' if other else '')


def made_ordinary(count: int) -> str:
    """The words of the review page's own note on these captions (review/page.html, renderCaptionNote), so that the two never disagree."""
    if count == 1:
        return (
            '1 caption of a hidden decorative picture is now an ordinary paragraph, and screen readers still read it. '
            "No action is required unless it starts a section. In that case, set its heading level in the PDF's tags."
        )
    return (
        f'{count:,} captions of hidden decorative pictures are now ordinary paragraphs, and screen readers still read them. '
        "No action is required unless one of them starts a section. In that case, set its heading level in the PDF's tags."
    )


def hidden_captions(log: dict[str, Any], number: int, pg: Callable[[Any], str]) -> list[str]:
    """The numbered section with each caption that became ordinary text because its picture was hidden, or [] when there is none."""
    rows = _rows(log.get('decorative_captions'))
    if not rows:
        return []
    return [
        line(f'### {number}. {CAPTIONS_TITLE} ({len(rows):,})', key=CAPTIONS_KEY),
        '',
        made_ordinary(len(rows)),
        '',
        '| Page | Text |',
        '|---|---|',
        *(
            line(f'| {pg(row.get("page"))} | {exact_cell(row.get("text")) or "(no text)"} |', pages=[row.get('page')])
            for row in rows
        ),
        '',
    ]
