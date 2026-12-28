"""lib/repeatwords.py: which repeated single words near a page's edge belong to a running head, and which to the text (#227).

    edge_line(rows, texts, edge, page, band)   what the page's outermost printed line at an edge shows, or None
    body_words(repeated, edge_lines)           the patterns of single words that are the text's own
    keep_record(folder, repeated, words)       what was left out, in a file of its own beside the digest

Some books draw their text word by word, each word in a tag of its own. The words that begin or end their pages ("the", "Figure") then
come back near the edge more often than any running head. A single word is a head's in two cases:
- it is part of its page's outermost line, and that whole line comes back on three pages: "Glossary", or "Dialogues for Lessons" in pieces
- it stands in a short outermost line set apart from the text, on three pages and on half of its own pages: a head that changes every few
  pages, such as "LESSON TWENTY-FOUR"
"""
import collections
import json
import os
import re
import statistics
from collections.abc import Callable
from typing import Any, NamedTuple

FILE = 'repeated_words_not_listed.json'          # local, for whoever checks the audit: no step reads it
NUMBERS = re.compile(r'[0-9ivxlc]+')             # page numbers, so that one head is one pattern on all its pages
PAGES = 3                                        # a head stands on this many pages or more
SHORT = 60                                       # characters: a longer line is the text's own
APART = 1.5                                      # times the page's usual line step: the space under a head

Run = tuple[int, Any, int]                       # (page, stream, MCID) of a piece of marked content
Pattern = tuple[str, str]                        # (a text with its numbers masked, 'top' or 'bottom')
Found = tuple[int, str, Run]                     # (page, the text as printed, its marked content)


class EdgeLine(NamedTuple):
    words: str
    runs: set[Run]
    apart: bool


def masked(text: str) -> str:
    return NUMBERS.sub('#', text.lower())


def edge_line(rows: list[list[dict[str, Any]]], texts: list[str], edge: str, page: int, band: Callable[[int, float], str]) -> EdgeLine | None:
    """The page's outermost printed line at the edge, a number alone aside. rows: the characters of each printed line, from the top.
    texts: the words of each. band(page, top): where on the page a line stands. None when that line isn't near the edge."""
    tops = [min(char['top'] for char in row) for row in rows]
    steps = [below - above for above, below in zip(tops, tops[1:])]
    usual = statistics.median(steps) if steps else 0
    order = list(range(len(rows)))
    if edge == 'bottom':
        order.reverse()
    for place, number in enumerate(order):
        words = [word for word in masked(texts[number]).split() if re.search('[a-z]', word)]
        if not words:
            continue
        if band(page, tops[number]) != edge:
            return None
        inner = order[place + 1:place + 2]
        apart = bool(inner) and len(texts[number]) < SHORT and abs(tops[inner[0]] - tops[number]) > APART * usual
        return EdgeLine(' '.join(words), {(page, char.get('mcs'), char['mcid']) for char in rows[number]}, apart)
    return None


def _of_a_head(edge: str, found: list[Found], edge_lines: dict[tuple[int, str], EdgeLine | None], again: collections.Counter) -> bool:
    returning, apart = set(), set()
    for page, _text, run in found:
        line = edge_lines[page, edge]
        if line is None or run not in line.runs:
            continue
        if again[edge, line.words] >= PAGES:
            returning.add(page)
        if line.apart:
            apart.add(page)
    pages = {page for page, _text, _run in found}
    return len(returning) >= PAGES or len(apart) >= PAGES and 2 * len(apart) >= len(pages)


def body_words(repeated: dict[Pattern, list[Found]], edge_lines: dict[tuple[int, str], EdgeLine | None]) -> set[Pattern]:
    """The patterns of one word that come back near an edge and belong to no running head."""
    again = collections.Counter((edge, line.words) for (_page, edge), line in edge_lines.items() if line)
    words = set()
    for pattern, found in repeated.items():
        if len(found) < PAGES or len(found[0][1].split()) != 1:
            continue
        if not _of_a_head(pattern[1], found, edge_lines, again):
            words.add(pattern)
    return words


def keep_record(folder: str, repeated: dict[Pattern, list[Found]], words: set[Pattern]) -> None:
    """Writes what was left out, or takes an earlier audit's file away when nothing was. It is no part of fulltext.json: a saved answer is
    compared with that file, and nothing the AI or a person sees depends on these words."""
    path = os.path.join(folder, FILE)
    if not words:
        if os.path.exists(path):
            os.remove(path)
        return
    rows = []
    for pattern, found in repeated.items():
        if pattern in words:
            rows.append({'text': found[0][1], 'position': pattern[1], 'count': len(found), 'pages': [found[0][0], found[-1][0]]})
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
