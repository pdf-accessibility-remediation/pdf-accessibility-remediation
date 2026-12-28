"""lib/captionlevels.py: one level for headings with the same words, also where they were the caption of a table or list (#227, row 39).

The request that takes a table or list apart decides what its caption becomes. An additional request sees only its own tables, so several of them gave
one label ("DRILLS") several levels, while the book has the same label as a heading in a hundred other places. Such a caption gets the level that most
of the headings with exactly its words have.

    decided(results)                 the captions that additional requests made headings, with the level each was given
    align(digest, wo, results)       sets their levels in the work order, and returns what it changed

A caption keeps its decided level when its words stand in fewer than two other headings, or when no level holds more than half of them. A caption
that was made a paragraph stays one. decide.py calls this before a person sees the work order, so a level that a person sets is never changed.
"""
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any

from lib import headcover, rankgroups

LEAST = 2                  # other headings with the same words that say which level the words have


def _label(text: Any) -> str:
    return ' '.join(str(text or '').split())


def decided(results: Iterable[dict[str, Any]]) -> dict[str, str]:
    """{caption: its level} from the answers of additional requests about tables and lists."""
    out = {}
    for result in results:
        if result.get('kind') not in ('tables', 'lists') or result.get('outcome') != 'done':
            continue
        for row in (result.get('kept') or {}).get('retype') or []:
            if rankgroups.LEVEL.match(str(row.get('type') or '')):
                out[str(row['obj'])] = row['type']
    return out


def _levels_elsewhere(digest: dict[str, Any], wo: dict[str, Any], captions: set[str]) -> dict[str, Counter[str]]:
    """{a heading's words: how many headings have each level once the order is carried out}, without the captions of tables and lists."""
    out: dict[str, Counter[str]] = defaultdict(Counter)
    for row in headcover.read_outline(digest, wo):
        if str(row['obj']) not in captions:
            out[_label(row['text'])][row['now']] += 1
    return out


def _usual(levels: Counter[str]) -> str | None:
    """The level that more than half of the headings have, when there are enough of them."""
    if levels.total() < LEAST:
        return None
    level, count = levels.most_common(1)[0]
    return level if count * 2 > levels.total() else None


def align(digest: dict[str, Any], wo: dict[str, Any], results: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """wo: checked, with every answer in it. Its `retype` is changed in place. Each call starts from the levels the requests gave, so a second call
    after a further answer gives the result of that order alone. Returns [{obj, page, text, was, now, same}], same: how many headings have the level."""
    given = decided(results)
    if not given:
        return []
    groups = [row for key in ('tables', 'tables_not_shown', 'lists', 'lists_not_shown') for row in digest.get(key) or [] if row.get('caption')]
    captions = {str(group['caption']['obj']): group for group in groups}
    elsewhere = _levels_elsewhere(digest, wo, set(captions))
    changed, rows = [], []
    for row in wo.get('retype') or []:
        obj = str(row.get('obj'))
        if obj not in given or obj not in captions:
            rows.append(row)
            continue
        text = _label(captions[obj]['caption'].get('text'))
        levels = elsewhere.get(text) or Counter()
        now = _usual(levels) or given[obj]
        rows.append({**row, 'type': now})
        if now != given[obj]:
            changed.append({'obj': obj, 'page': captions[obj].get('page'), 'text': text, 'was': given[obj], 'now': now, 'same': levels[now]})
    if 'retype' in wo:
        wo['retype'] = rows
    return changed
