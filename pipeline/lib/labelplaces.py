"""lib/labelplaces.py: the chapter labels of a PDF and the words that stand directly below each. Local, no model.

For lib/carryover.py: a person's choice to keep "CHAPTER 3" separate from "The Harbor" goes with a PDF edited by hand only when that label still stands above
that title there. The pages alone can't tell: a page whose title was replaced is still the same page number.

    places = labelplaces.find(els, chars)       # [(page, the label, the words below it)], in page order

els: tagdiff.walk() of the file. chars: {page: its characters}, as lib/handedit.py's read() gives them. A label with a tag is followed by the tag that is
read next. A label that is hidden from screen readers, which apply.py may give back at the end of a run, is followed by the line printed below it.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from lib import labeljoin, scantables
from lib.tagdiff import HEADING, INLINE

DEPTH = 40


def _words(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _below(els: Sequence[dict[str, Any]], i: int, depth: int = 0) -> Iterator[int]:
    for k in els[i]['kids'] if depth < DEPTH else ():
        yield k
        yield from _below(els, k, depth + 1)


def _blocks(els: Sequence[dict[str, Any]]) -> list[tuple[int, str, set[tuple]]]:
    """(page, words, marked content) of every tag that has text of its own, in the order they are read. A tag that only wraps text belongs to the tag around it."""
    out, inside = [], set()
    for i, el in enumerate(els):
        if i in inside:
            continue
        under = list(_below(els, i))
        whole = HEADING.fullmatch(el['role'] or '') or all(els[k]['role'] in INLINE for k in under)
        parts = [el, *(els[k] for k in under)] if whole else [el]
        text = _words(el['text'] if HEADING.fullmatch(el['role'] or '') else ' '.join(p['own'] for p in parts))
        if whole:
            inside.update(under)
        if text and el['page']:
            out.append((el['page'], text, {run for p in parts for run in p['runs']}))
    return out


def _printed_lines(chars: Iterable[dict[str, Any]]) -> list[tuple[str, set[tuple]]]:
    """(words, marked content) of the printed lines of a page, from the top down."""
    lines = scantables.lines_of(scantables.page_words(chars, hidden=True))[0]
    return [(' '.join(w[4] for w in line['w']), set().union(*(w[5] for w in line['w']))) for line in lines]


def find(els: Sequence[dict[str, Any]], chars: dict[int, Sequence[dict[str, Any]]]) -> list[tuple[int, str, str]]:
    blocks = _blocks(els)
    out = [
        (page, text, blocks[i + 1][1] if i + 1 < len(blocks) and blocks[i + 1][0] == page else '')
        for i, (page, text, _runs) in enumerate(blocks)
        if labeljoin.is_label(text)
    ]
    owner = {run: text for _page, text, runs in blocks for run in runs}
    for page, drawn in chars.items():
        lines = _printed_lines(drawn) if any(c.get('tag') == 'Artifact' or c.get('mcid') is None for c in drawn) else []
        for (text, marks), (below, its_marks) in zip(lines, [*lines[1:], ('', set())]):
            if not labeljoin.is_label(text) or any((page, stream or None, mcid) in owner for stream, mcid in marks):
                continue
            tags = {owner[key] for stream, mcid in its_marks if (key := (page, stream or None, mcid)) in owner}
            out.append((page, _words(text), tags.pop() if len(tags) == 1 else _words(below)))
    return sorted(out, key=lambda place: place[0])
