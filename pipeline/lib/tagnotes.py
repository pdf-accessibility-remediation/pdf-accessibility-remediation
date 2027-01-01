"""tagnotes.py: what the report says of the tag-tree index and of empty tags that were kept, in words for library staff.

changed_row(step)              one kind of change in apply.py's log, for "What was changed"
dangling_words(index, pgs)     verify.py's count of index entries that point outside the tag tree
index_section(cleanup, n, pg)  the numbered section on the entries that apply.py cleared
kept_line(row, on_page)        one empty tag that was kept, and why

The number of an entry, and the name of the index it stands in, tell staff nothing: the report says how many there were and on which page.
record.json keeps each of them (`index_cleanup`).
"""

import collections
import re
from collections.abc import Callable, Iterable
from typing import Any

from lib import topics
from lib.sections import line

_INDEX_STEPS = {
    'tag tree index: entries pointing outside the tree cleared (ParentTree)': 'tag tree index: entries pointing outside the tree cleared',
    'tag tree index: entries pointing outside the tree removed (IDTree)': 'tag tree index: IDs pointing outside the tree removed',
}
_CARRIED = {
    'Alt': 'the alt text',
    'ActualText': 'the spoken text',
    'E': 'the expansion text',
    'ID': 'the ID',
}
_CARRIES = re.compile(r'carries /(Alt|ActualText|E|ID) (".*")', re.S)
_INSIDE = re.compile(
    r'(\S+) inside it: (?=carries /|IDTree "|ParentTree key |/|an entry of )'
)  # of a table: the tag in it that is needed
_ID = re.compile(r'IDTree (".*")', re.S)
_ANNOTATION = re.compile(r'ParentTree key \d+ \((an? \S+ annotation on PDF .+)\)')
_CONTENT = re.compile(r'ParentTree key \d+, MCID \d+(?: on (PDF \d+(?: \(printed [^)]*\))?))?(?: \(.*\))?')
_HELD = re.compile(r'(?:/\S+|an entry) of (.+)', re.S)


def changed_row(step: object) -> str:
    """One kind of change as staff read it: topics.changed_row(), without the name that the PDF format has for an index."""
    return _INDEX_STEPS.get(str(step or '')) or topics.changed_row(step)


def _entries(count: int) -> str:
    return f'{count:,} {"entry" if count == 1 else "entries"}'


def dangling_words(index: dict[str, Any], pgs: Callable[[Iterable[int]], str]) -> str:
    """ "2 dangling entries (PDF 3; 1 is tied to no page) · 0 stale entries …", from verify.py's `index`."""
    count = index['dangling']
    found = index.get('dangling_examples') or []
    pages = [entry['page'] for entry in found if entry.get('page')]
    loose = len(found) - len(pages)
    where = ([pgs(pages)] if pages else []) + (
        [f'{loose} {"is" if loose == 1 else "are"} tied to no page'] if loose else []
    )
    return (
        f'{count} dangling {"entry" if count == 1 else "entries"}'
        + (f' ({"; ".join(where)})' if count and where else '')
        + f' · {index["stale_entries"]} stale entries (marked content no longer drawn)'
    )


def index_section(cleanup: dict[str, Any], number: int, pg: Callable[[int], str]) -> list[str]:
    """The section on the index entries that were cleared (`index_cleanup` of the log): how many on each page."""
    tree, ids = cleanup.get('parenttree') or [], cleanup.get('idtree') or []
    by_page = collections.Counter(entry['page'] for entry in tree if entry.get('page'))
    loose = sum(1 for entry in tree if not entry.get('page'))
    out = [
        f'### {number}. Tag-tree index entries cleared ({len(tree) + len(ids)})',
        '',
        'Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). '
        'Nothing reads such a tag; no page, text or reachable tag changed. No action is required.',
        '',
        *(line(f'- {pg(page)}: {_entries(count)}', n_entries=count) for page, count in sorted(by_page.items())),
    ]
    if loose:
        out.append(
            line(
                f'- {_entries(loose)} tied to no page: for links and other annotations, for reused graphics, or used by nothing',
                n_entries=loose,
            )
        )
    if ids:
        out.append(
            line(
                f'- {_entries(len(ids))} for {"the ID of a tag that is" if len(ids) == 1 else "the IDs of tags that are"} no longer there',
                n_entries=len(ids),
            )
        )
    return [*out, '']


def _reason(why: str) -> str:
    """One reason from apply.py's log (lib/apply_finish.py, lib/apply_parts.py) why an empty tag has to stay. A reason of another form stays."""
    tag, rest = 'it', why
    if inside := _INSIDE.match(why):
        tag, rest = f'the {inside[1]} tag inside it', why[inside.end() :]
    if found := _CARRIES.fullmatch(rest):
        return f'{tag} carries {_CARRIED[found[1]]} {found[2]}'
    if found := _ID.fullmatch(rest):
        return f'the tag-tree index lists {tag} under the ID {found[1]}'
    if found := _ANNOTATION.fullmatch(rest):
        return f'the tag-tree index ties {tag} to {found[1]}'
    if found := _CONTENT.fullmatch(rest):
        return f'the tag-tree index ties {tag} to marked content' + (f' on {found[1]}' if found[1] else '')
    if rest.startswith('ParentTree key '):
        return f'the tag-tree index still names {tag}'
    if found := _HELD.fullmatch(rest):
        holder = found[1]
        return f'{"a " if re.match(r"[^ ]+ tag(?: on |$)", holder) else ""}{holder} refers to {tag}'
    return why


def kept_line(row: dict[str, Any], on_page: Callable[[Any], str]) -> str:
    """One empty tag that was kept (`empty_tags` → `kept` of the log). on_page: "on PDF 5", or in brackets that the tag has no page; then its
    text is what a person can find it by."""
    reasons = '; '.join(dict.fromkeys(_reason(str(why)) for why in row['why']))
    out = f'- **Kept, empty: {row["tag"]} {on_page(row["page"])}**, because {reasons}.'
    if row['page'] is None:
        by = ' by the text quoted here' if '"' in reasons else ''
        out += f' The PDF ties this tag to no page. Find it in the tag tree{by}.'
    return out
