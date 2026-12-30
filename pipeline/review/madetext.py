"""review/madetext.py: the headings that the pipeline made ordinary text, for the review page's section "Headings Made Ordinary Text".

apply.py makes two kinds of headings ordinary text without a decision of anybody, and lists them in its log as `made_text`: a part of the book's title that
could not be joined to it, and a running head that a hiding rule named and could not hide. A person can give each its level back. That is a `retype` like any
other that a person adds, so the work order needs no key of its own, and apply.py leaves a line alone whose level is given by name.

    rows(trial, record)        the lines of the trial run's log and of a finished run's, each once, in page order
    show(data, digest, ai, …)  puts them into the review page's data (KEY), with a target in data['addable']['retype'] for each that can have a level
"""

import functools
import re
from collections.abc import Iterable
from typing import Any

from lib import workorder_check
from review.addable import _add
from review.items import _index

KEY = 'made_text'
KIND = 'retype'
ON_CARD, FIXED = (
    'card',
    'fixed',
)  # why a line can't get its level here: it has a card of its own, or the check doesn't know its tag
LEVELS = sorted(workorder_check.ALLOWED, key=lambda tag: (not tag.startswith('H'), tag))


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _is_level(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch('H[1-6]', value) is not None


def rows(trial: Any, record: Any = None) -> list[dict[str, Any]]:
    """The lines of both logs, each once, in page order. The trial run carries out the AI's own order, so only there does a rule's number name a card of the page."""
    found: dict[str, dict[str, Any]] = {}
    for log, of_ai in ((trial, True), ((record or {}).get('apply'), False)):
        for row in _dicts((log or {}).get(KEY)):
            if row.get('obj') and _is_level(row.get('was')):
                found.setdefault(row['obj'], {**row, 'of_ai': of_ai})
    return sorted(found.values(), key=lambda row: row['page'] if isinstance(row.get('page'), int) else 10**9)


def reason(row: dict[str, Any]) -> str:
    """Why the line became ordinary text, in words for the page."""
    if row.get('how') == 'title':
        title = f'the title “{row["into"]}”' if row.get('into') else "the book's title"
        return (
            f'The AI chose to join this line to {title}, but the two could not be joined. '
            'As a heading, it would be read as a second title of the book.'
        )
    if row.get('how') == 'running_head':
        return 'A rule that hides running heads names this line but could not hide it, so screen readers still read it.'
    return 'No reason was recorded.'


def offered_level(row: dict[str, Any]) -> str:
    """The level that the page offers first: the one that the line had. A part of the book's title gets level 2, since the title itself is the book's one
    heading at level 1. A person can still choose level 1."""
    return 'H2' if row.get('how') == 'title' and row['was'] == 'H1' else row['was']


def _cause(row: dict[str, Any]) -> str | None:
    """The card of the AI's decision behind it: when that one is rejected, the line stays a heading."""
    if row.get('how') == 'title':
        return f'join:{row["obj"]}'
    if row.get('how') == 'running_head' and row['of_ai'] and isinstance(row.get('rule'), int):
        return f'artifacts.text_rules:{row["rule"] - 1}'
    return None


def _known(digest: dict[str, Any]) -> set[str]:
    """The tags that lib/workorder_check.py lets a `retype` name."""
    listed = {x.get('obj') for key in ('elements', 'headings', 'heading_candidates') for x in digest.get(key) or []}
    hidden = digest.get('not_shown_objects') or {}
    return listed | {*hidden.get('headings', ()), *hidden.get('heading_candidates', ())}


def _levels(order: Any) -> dict[str, str]:
    """{tag: the heading level that an order gives it by name}."""
    return {r['obj']: r['type'] for r in _dicts((order or {}).get(KIND)) if r.get('obj') and _is_level(r.get('type'))}


def show(
    data: dict[str, Any],
    digest: dict[str, Any],
    ai: dict[str, Any],
    order: dict[str, Any] | None = None,
    record: dict[str, Any] | None = None,
    additions: Iterable[Any] | None = None,
) -> None:
    """data[KEY], left out when there is no such line. order, record: the decisions and the result that a review starts from again; additions: its choices so far.
    A line that got its level back is in no later log unless the AI's own order brings it up again, so a choice made for it keeps its target."""
    labels = _index(digest)[0]
    targets = data.setdefault('addable', {}).setdefault(KIND, [])
    offered = {target['target'] for target in targets}
    decided = {row.get('obj') for row in _dicts(ai.get(KIND))}
    known, before = _known(digest) - decided, _levels(order)
    add = functools.partial(
        _add, data['addable'], labels, digest['source']['pages'], KIND, edit='level', options=LEVELS
    )
    trial = (data.get('reading_order') or {}).get('dryrun')
    shown = []
    for row in rows(trial, record):
        obj = row['obj']
        text, page = row.get('text') or '', row.get('page')
        if obj in known and obj not in offered:
            add(obj, text or obj, page=page, before=row['was'], default=offered_level(row))
            offered.add(obj)
        shut = ON_CARD if obj in decided else None if obj in known else FIXED
        shown.append(
            {
                'id': f'add:{KIND}:{obj}',
                'obj': obj,
                'page': page,
                'page_label': labels.get(page),
                'text': text,
                'was': row['was'],
                'level': offered_level(row),
                'why': reason(row),
                **({'cause': _cause(row)} if _cause(row) else {}),
                **({'shut': shut} if shut else {}),
                **({'before': before[obj]} if obj in before else {}),
            }
        )
    asked = {a.get('target') for a in additions or [] if isinstance(a, dict) and a.get('kind') == KIND}
    for head in _dicts(((record or {}).get('apply') or {}).get('headings')):
        obj = head.get('obj')
        if obj in asked and obj in known and obj not in offered:
            level = f'H{head.get("level") or 2}'
            add(obj, head.get('text') or obj, page=head.get('page'), before=level, default=level)
            offered.add(obj)
    if not targets:
        del data['addable'][KIND]
    data.pop(KEY, None)
    if shown:
        data[KEY] = shown
