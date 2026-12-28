"""lib/captionlevels.py: one level for headings with the same words, also where they were the caption of a table or list (#227, row 39).

The request that takes a table or list apart decides what its caption becomes. An additional request sees only its own tables, so several of them gave
one label ("DRILLS") several levels, while the book has the same label as a heading in a hundred other places. Such a caption gets the level that most
of the headings with exactly its words have.

    decided(results)                 the captions that additional requests made headings, with the level each was given
    align(digest, wo, results)       sets their levels in the work order, and returns what it changed

A caption keeps its decided level when its words stand in fewer than two other headings, or when no level holds more than half of them. A caption
that was made a paragraph stays one. decide.py calls this before a person sees the work order, so a level that a person sets is never changed.

It also keeps its decided level when the other one would skip a level, or skip more of them, at the heading before it or after it. The digest gives the pages
of a table, not the caption's place among the headings there, so the new level must fit next to every heading that can be its neighbor: each one on those
pages, the last one before them and the first one after them. Where the tags aren't read in the order of the pages, nobody can say which those are, and the
caption keeps its level too.
"""
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from lib import headcover, headlist, rankgroups

LEAST = 2                  # other headings with the same words that say which level the words have
IN_ORDER = ('headings', 'headings_not_shown', 'heading_candidates', 'not_shown_lines')      # lists of the digest that each keep the order of the tags within a page


@dataclass(frozen=True)
class _Row:
    """A heading of the outline. first, last: the pages where it can stand; one page, except for the caption of a long table or list."""
    obj: str
    first: int
    last: int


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


# ------------------------------------------------------------------ the headings that can stand next to a caption
def _pages_of_captions(digest: dict[str, Any]) -> dict[str, tuple[int, int | None]]:
    """{caption: (the first page, the last page) where it can stand}. The digest gives the first page of a list only, so there the last page is None."""
    own = {str(row.get('obj')): row.get('page') for row in digest.get('elements') or []}
    out = {}
    for key in ('tables', 'tables_not_shown', 'lists', 'lists_not_shown'):
        for group in digest.get(key) or []:
            if not group.get('caption') or not isinstance(group.get('page'), int):
                continue
            obj = str(group['caption']['obj'])
            if isinstance(own.get(obj), int):
                out[obj] = (own[obj], own[obj])
            elif key.startswith('lists'):
                out[obj] = (group['page'], None)
            else:
                first, last = group.get('pages') or (group['page'], group['page'])
                out[obj] = (first, last)
    return out


def _outline(digest: dict[str, Any], wo: dict[str, Any], captions: dict[str, dict[str, Any]], pages: dict[str, tuple[int, int | None]]) -> tuple[list[_Row], dict[str, str]]:
    """The headings once the order is carried out, by their pages, and {heading: its level}. The digest's list of headings lacks most captions, and the
    lines it only counted: here they are among the others when the order makes them headings. The caption of a list whose last page isn't known can stand up to
    the page of the next heading: a heading that is no caption stands outside the list, and ends it."""
    listed = {str(row.get('obj')) for row in digest.get('elements') or []}
    more = [{'obj': obj, 'page': caption.get('page'), 'style': 'Caption', 'text': caption['caption'].get('text')} for obj, caption in captions.items() if obj not in listed]
    whole = {**digest, 'elements': [*(digest.get('elements') or []), *more],
             'heading_candidates': [*(digest.get('heading_candidates') or []), *(digest.get('not_shown_lines') or [])]}
    named = {str(row.get('obj')) for row in wo.get('retype') or []}
    apart = {str(row.get('obj')) for row in wo.get('flatten') or []}
    outline = headcover.read_outline(whole, wo)
    others = [row['page'] for row in outline if row['page'] and str(row['obj']) not in captions]
    rows, levels = [], {}
    for row in outline:
        obj = str(row['obj'])
        if obj in captions and obj not in named and str(captions[obj]['obj']) not in apart:      # its table stays, and so does the caption
            continue
        first, last = pages.get(obj) or (row['page'] or 0, row['page'] or 0)
        if last is None:
            last = min((page for page in others if page > first), default=first)
        rows.append(_Row(obj, first, last))
        levels[obj] = row['now']
    return rows, levels


def _read_in_another_order(digest: dict[str, Any], first: int, last: int) -> bool:
    """Whether a heading of the pages after these is read before one of these pages or the pages before, or one of these before an earlier page's."""
    pages = [row['page'] for row in digest.get('headings') or [] if isinstance(row.get('page'), int)]
    after = next((i for i, page in enumerate(pages) if page > last), len(pages))
    here = next((i for i, page in enumerate(pages) if page >= first), len(pages))
    return any(page <= last for page in pages[after:]) or any(page < first for page in pages[here:])


def _nearest(rows: Sequence[_Row], lists: dict[str, str], at: int) -> set[str]:
    """Of the headings on one page, the last (at -1) or the first (0) one; all of them when they come from several lists, which don't say how they mix."""
    sources = {lists.get(row.obj) for row in rows}
    if len(sources) == 1 and None not in sources:
        return {rows[at].obj}
    return {row.obj for row in rows}


def _neighbors(caption: _Row, rows: Sequence[_Row], lists: dict[str, str]) -> tuple[set[str], set[str]]:
    """The headings that can be the one before the caption, and those that can be the one after it."""
    others = [row for row in rows if row.obj != caption.obj]
    before = [row for row in others if row.last < caption.first]
    after = [row for row in others if row.first > caption.last]
    here = {row.obj for row in others if row.last >= caption.first and row.first <= caption.last}
    if before:
        page = max(row.last for row in before)
        page = min(row.first for row in before if row.last == page)
        before = [row for row in before if row.last >= page]
    if after:
        page = min(row.first for row in after)
        page = max(row.last for row in after if row.first == page)
        after = [row for row in after if row.first <= page]
    return here | _nearest(before, lists, -1), here | _nearest(after, lists, 0)


def _skipped(above: str, below: str) -> int:
    """How many levels are left out between a heading and the next one."""
    return max(headlist.level(below) - headlist.level(above) - 1, 0)


def _settle(wanted: dict[str, str], given: dict[str, str], levels: dict[str, str], beside: dict[str, tuple[set[str], set[str]]]) -> dict[str, str]:
    """The levels that skip nothing more than the given ones do. A caption that goes back to its given level can be the neighbor of another one, so the
    others are looked at again until none changes. wanted: the captions with another level than the given one."""
    now = {**levels, **given, **wanted}
    open_ = True
    while open_:
        open_ = False
        for obj in wanted:
            before, after = beside[obj]
            new, old = now[obj], given[obj]
            if new != old and (any(_skipped(now[x], new) > _skipped(now[x], old) for x in before)
                               or any(_skipped(new, now[x]) > _skipped(old, now[x]) for x in after)):
                now[obj] = old
                open_ = True
    return now


def align(digest: dict[str, Any], wo: dict[str, Any], results: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """wo: checked, with every answer in it. Its `retype` is changed in place. Each call starts from the levels the requests gave, so a second call
    after a further answer gives the result of that order alone. Returns [{obj, page, text, was, now, same}], same: how many headings have the level."""
    given = decided(results)
    if not given:
        return []
    groups = [row for key in ('tables', 'tables_not_shown', 'lists', 'lists_not_shown') for row in digest.get(key) or [] if row.get('caption')]
    captions = {str(group['caption']['obj']): group for group in groups}
    elsewhere = _levels_elsewhere(digest, wo, set(captions))
    pages = _pages_of_captions(digest)
    rows, levels = _outline(digest, wo, captions, pages)
    lists = {str(row.get('obj')): key for key in IN_ORDER for row in digest.get(key) or []}
    given = {obj: level for obj, level in given.items() if obj in captions}
    wanted, beside = {}, {}
    for caption in rows:
        usual = _usual(elsewhere.get(_label(captions[caption.obj]['caption'].get('text'))) or Counter()) if caption.obj in given else None
        if usual and usual != given[caption.obj] and caption.obj in pages and not _read_in_another_order(digest, caption.first, caption.last):
            wanted[caption.obj] = usual
            beside[caption.obj] = _neighbors(caption, rows, lists)
    settled = _settle(wanted, given, levels, beside)
    changed, retype = [], []
    for row in wo.get('retype') or []:
        obj = str(row.get('obj'))
        if obj not in given:
            retype.append(row)
            continue
        text, now = _label(captions[obj]['caption'].get('text')), settled[obj]
        retype.append({**row, 'type': now})
        if now != given[obj]:
            changed.append({'obj': obj, 'page': captions[obj].get('page'), 'text': text, 'was': given[obj], 'now': now, 'same': elsewhere[text][now]})
    if 'retype' in wo:
        wo['retype'] = retype
    return changed
