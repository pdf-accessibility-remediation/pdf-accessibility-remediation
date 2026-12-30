"""lib/digestrows.py: small facts that audit.py adds to the rows of the digest.

    captioned(given, page)     the caption of a table or a list, with the page that prints it
    printing_runs(tag, chars)  the marked runs that print a tag's text, for lib/runheads.py mark(); empty when that isn't certain

A caption can stand on another page than the first page of its table or list, so its page is given with it. The runs are compared inside the
audit only: the digest never holds them.
"""

from collections.abc import Mapping, Sequence
from typing import Any

Run = tuple[int | None, int | None, int]  # (page, the stream that draws it: None for the page's own, MCID)
DEPTH = 40  # as deep as audit.py reads a tag's text


def captioned(given: dict[str, Any], page: int | None) -> dict[str, Any]:
    """given: lib/captions.py of_group(). page: the first page that prints the caption, or None when no page is known: then no page is given."""
    if not given or not isinstance(page, int):
        return given
    return {**given, 'caption': {**given['caption'], 'page': page}}


def _runs(tag: Mapping[str, Any], depth: int = 0) -> list[Run]:
    """The marked runs of a tag and of every tag inside it."""
    out = list(tag['mcids'])
    if depth < DEPTH:
        for kid in tag['kids']:
            out += _runs(kid, depth + 1)
    return out


def printing_runs(tag: Mapping[str, Any], chars: Mapping[Run, Sequence[dict[str, Any]]]) -> frozenset[Run]:
    """tag: an element of audit.py's tree. chars: {run: its characters}. A run that prints only spaces is left out. A run without any character on
    its page is missing content, so nothing is certain about the tag, and the result is empty."""
    out = set()
    for run in _runs(tag):
        text = ''.join(c['text'] for c in chars.get(run) or ())
        if not text:
            return frozenset()
        if text.strip():
            out.add(run)
    return frozenset(out)
