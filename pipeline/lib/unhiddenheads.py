"""lib/unhiddenheads.py: a running head that a hiding rule names and could not hide is no heading (#227).

On a scan the auto-tagger often tags the running head of a page as a heading. The AI then writes a rule that hides it. When the rule matches nothing (each OCR
word is a run of its own, so no run holds the whole line), the running head would stay a heading, and the outline would break at it: the next section
seems to skip a level. Such a line becomes ordinary text. It is still read aloud, so the entry "running head … was not hidden" stays for a person.

    find(lines, rules, missed, likely, levels)      the lines to make a paragraph, [(line, the rule's number)]
    likely(lines, pages)                            those of them that the audit's own test calls a likely running head (lib/runheads.py)
    is_scan(pages, producer)                        whether the book is a scan: the audit marks running heads only on one

All of this must be true of a line: it is a heading in the end; a header or footer rule for its page hid nothing; that rule's pattern takes the whole line, and
not any line; the audit's test says "likely"; no decision names the line itself; it is not the book's only H1; and no heading skips a level without it.
"""
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from lib import headcover, joinheads, runheads, samewords, scantables

FURNITURE = ('Header', 'Footer')
ANY_WORDS = (headcover.OTHER_WORDS, 'Qzx jjq wvu', 'QZX JJQ WVU')      # a pattern that takes one of these takes any line, or any line in capitals
PAGE_IMAGE = .8            # a scan's page image covers more of the page than this, as in audit.py
SCAN_PAGES = .5            # and more than this share of the pages have one


@dataclass(frozen=True)
class Line:
    """One heading, as it stands when the step runs."""
    tag: Any                       # its number in the file
    page: int
    text: str
    level: int                     # the level it has in the end
    decided: bool = False          # whether the work order, or a person, names this very line


def _named_by(line: Line, rules: Sequence[Any], missed: Iterable[int]) -> int | None:
    """The number of the first rule that was written for this line and hid nothing."""
    for number in sorted(missed):
        rule = rules[number - 1] if 0 < number <= len(rules) else None
        if not isinstance(rule, dict) or rule.get('type') != 'Pagination' or rule.get('subtype') not in FURNITURE:
            continue
        if samewords.rule_names(rule, line.text, line.page) and not any(samewords.rule_names(rule, words, line.page) for words in ANY_WORDS):
            return number
    return None


def find(lines: Iterable[Line], rules: Sequence[Any], missed: Iterable[int], likely: Callable[[list[Line]], set[Any]],
         levels: Sequence[tuple[Any, int]]) -> list[tuple[Line, int]]:
    """rules: the work order's text rules. missed: the numbers of those that hid nothing (rulemisses.missed). likely(lines) -> the tags of the likely running heads;
    asked only when a line needs it, since it reads every page. levels: [(tag, level in the end)] of the book's headings in reading order."""
    missed = set(missed)
    named = [(line, number) for line in lines if line.level and not line.decided and (number := _named_by(line, rules, missed))]
    if not named:
        return []
    sure = likely([line for line, _number in named])
    out: list[tuple[Line, int]] = []
    gone: set[Any] = set()
    for line, number in named:
        only_h1 = line.level == 1 and not any(level == 1 and tag != line.tag and tag not in gone for tag, level in levels)
        if line.tag not in sure or only_h1 or joinheads.strands(line.tag, levels, {}, gone):
            continue
        gone.add(line.tag)
        out.append((line, number))
    return out


def likely(lines: Iterable[Line], pages: Sequence[Any]) -> set[Any]:
    """pages: lib/plpages.py's. The same test on the same words as the audit's mark `running_head`."""
    words = {n: (scantables.page_words(page.chars, page.vis), page.height) for n, page in enumerate(pages, 1)}
    tops = runheads.without_numbers(runheads.top_lines(words))
    marks = runheads.mark([{'obj': line.tag, 'page': line.page, 'text': line.text} for line in lines], tops)
    return {tag for tag, mark in marks.items() if mark == 'likely'}


def is_scan(pages: Sequence[Any], producer: str) -> bool:
    """As audit.py judges it."""
    if 'Paper Capture' in producer or 'OCR' in producer:
        return True
    return sum(any(_share(page, image) > PAGE_IMAGE for image in page.images) for page in pages) > SCAN_PAGES * len(pages)


def _share(page: Any, image: dict[str, Any]) -> float:
    """How much of the visible page an image covers."""
    left, top, right, bottom = page.vis
    wide = min(image['x1'], right) - max(image['x0'], left)
    high = min(image['bottom'], bottom) - max(image['top'], top)
    area = (right - left) * (bottom - top)
    return max(wide, 0) * max(high, 0) / area if area > 0 else 0
