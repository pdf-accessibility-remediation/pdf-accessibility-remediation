"""captionplaces.py: where the caption of a table or a list stands, for the review page and review.md (#227; checklist 5.9, 7.4).

The digest names such a caption by its object number and its words, and gives only the first page of its table or list. The caption of a list that goes
on for pages can stand on a later one. What a person sees beside a decision about it comes from here, never from the digest alone:

    kept(page, text, style)               audit.py: one entry of fulltext.json's `captions`, which is never sent to the AI
    found(digest, fulltext, log)          {caption: {obj, page, text, style}}
    with_places(digest, fulltext, log)    the digest with the page and the style of each caption, for the cards; the file stays as it is

An older audit has no `captions`. Then the page is the one of the finished heading (apply.py's `headings`), and before there is a result the first page of
the table or list.
"""

from collections.abc import Iterator, Mapping
from typing import Any

from lib import headlist

KEY = 'captions'
GROUPS = ('lists', 'lists_not_shown', 'tables', 'tables_not_shown')


def kept(page: int | None, text: str, style: str) -> dict[str, Any]:
    return {'page': page, 'text': text, 'style': style}


def _captioned(digest: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    """The tables and lists of the digest that have a caption."""
    for key in GROUPS:
        for group in digest.get(key) or []:
            if group.get('caption'):
                yield group


def found(
    digest: Mapping[str, Any], fulltext: Mapping[str, Any] | None, log: Mapping[str, Any] | None
) -> dict[str, dict[str, Any]]:
    """fulltext: the audit's fulltext.json. log: apply.py's log, or `apply` of a finished run's record."""
    audited = (fulltext or {}).get(KEY) or {}
    finished = {row['obj']: row for row in (log or {}).get(headlist.KEY) or [] if row.get('obj')}
    out = {}
    for group in _captioned(digest):
        obj = str(group['caption']['obj'])
        own = audited.get(obj) or {}
        page = own.get('page') or (finished.get(obj) or {}).get('page') or group.get('page')
        out[obj] = {
            'obj': obj,
            'page': page,
            'text': own.get('text') or group['caption'].get('text'),
            'style': own.get('style') or 'Caption',
        }
    return out


def with_places(
    digest: dict[str, Any], fulltext: Mapping[str, Any] | None, log: Mapping[str, Any] | None
) -> dict[str, Any]:
    """A copy in which each caption has its page and style. Only for what a person reads: the digest that was sent has a fingerprint."""
    places = found(digest, fulltext, log)
    if not places:
        return digest
    out = dict(digest)
    for key in GROUPS:
        if digest.get(key):
            out[key] = [_placed(group, places) for group in digest[key]]
    return out


def _placed(group: dict[str, Any], places: Mapping[str, dict[str, Any]]) -> dict[str, Any]:
    if not group.get('caption'):
        return group
    place = places[str(group['caption']['obj'])]
    return {**group, 'caption': {**group['caption'], 'page': place['page'], 'style': place['style']}}
