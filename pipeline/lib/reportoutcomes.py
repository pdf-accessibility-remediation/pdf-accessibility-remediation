"""lib/reportoutcomes.py: what review.md says of steps that ended without a result, and of rules that hid nothing.

pages_to_look_first(log, ver, wo, pages_text)       the entries "… was not hidden on …" start with the pages where the line is likely still read
not_read(listed, run, outcomes, page_reads)         why scanned CJK pages or Hawaiian pages were not read by the AI
earlier_requests(rows)                              the AI requests of earlier tries that ended without an answer, for the cost line
EXCLUDED                                            the kinds of word forms left out before the AI request, as the review page names them
"""

from collections.abc import Callable, Iterable
from typing import Any

from lib import resumepass, rulemisses, structrows

EXCLUDED = {
    'scientific': 'Scientific names',
    'fragments': 'OCR fragments and stray symbols',
    'respellings': 'Pronunciation respellings',
    'web': 'Web addresses and file names',
}

REUSED = 'reused saved reply'
NO_LONGER_FITS = 'the saved reading no longer fits the page: see the run log'
NOT_READ = (
    'turned off, declined, refused over the limit or the credit, or the step ended with an error: see the run log'
)


def pages_to_look_first(
    log: dict[str, Any], ver: dict[str, Any], wo: dict[str, Any], pages_text: Callable[[Iterable[int]], str]
) -> None:
    """log: apply.py's. ver: verify.py's, whose structure_rules name the lines of the finished PDF that look like running heads and are still read. wo: the
    work order. pages_text(pages) -> "PDF 3, PDF 5–9"."""
    found = ver.get('structure_rules') or {}
    lines = [x for key in ('heads', 'close', 'maybe') for x in found.get(key) or []]
    rules = (wo.get('artifacts') or {}).get('text_rules') or []

    def names(line: dict[str, Any], number: int) -> bool:
        return 0 < number <= len(rules) and structrows.named(line, [rules[number - 1]], {1}) is not None

    rulemisses.look_first(log.get('deferred'), lines, names, pages_text)


def not_read(
    listed: Iterable[dict[str, Any]],
    run: dict[str, Any],
    outcomes: dict[str, Any],
    page_reads: dict[str, Any] | None,
) -> str:
    """The reason in words, for pages of which none was read. listed: the scanned CJK pages, or the Hawaiian ones. run: the AI call; its `response_from`
    names the saved reply that was used again. outcomes: how each AI step ended (lib/aistatus.py). page_reads: the record of the page readings.

    A run that uses a saved reply sends no page to the AI. But the readings may have failed when the reply was made, and lib/replay.py restores that outcome.
    So the reused reply is the reason only when the step has no other one and there is no record of these pages."""
    pages = {x.get('page') for x in listed}
    ends = [x.get('finish') for x in (page_reads or {}).get('pages') or [] if x.get('page') in pages]
    if ends and set(ends) == {'not_used'}:
        return NO_LONGER_FITS
    why = (outcomes.get('pages') or {}).get('why')
    if run.get('response_from') and not ends and why in (None, 'not_run', 'saved'):
        return REUSED
    return NOT_READ


def _brought_nothing(row: dict[str, Any]) -> bool:
    """A request whose reply never came or broke off (lib/firstrequest.py): it was not in flight when a run stopped. An older row without a note, or
    with the note of a stop, is one that was."""
    note = str(row.get('note') or '')
    return row.get('cost_usd') is None and bool(note) and not note.startswith(resumepass.IN_FLIGHT.split(' when ')[0])


def earlier_requests(rows: list[dict[str, Any]]) -> str:
    """Two parts of the report's cost line: the requests from a run that was stopped, and those that brought no usable reply, which were sent again. rows:
    the rows of attempts.json that are marked as stopped, which also means that a charge may not be known."""
    lost = [row for row in rows if _brought_nothing(row)]
    stopped = [row for row in rows if not _brought_nothing(row)]
    words = ''
    if stopped:
        known = [row['cost_usd'] for row in stopped if row.get('cost_usd') is not None]
        flying = len(stopped) - len(known)
        words += (
            f' · plus ${sum(known):.3f} for {len(known)} AI request(s) from a run that was stopped before it finished'
        )
        if flying:
            words += f' ({flying} more {"was" if flying == 1 else "were"} in flight: any charge is not known)'
    if lost:
        most = sum(row.get('worst_usd') or 0 for row in lost)
        words += (
            f' · up to ${most:.3f} more for {len(lost)} AI request(s) that brought no usable reply (none in time, or one that broke off): '
            'any charge is not known'
        )
    return words
