"""lib/samewords.py: lines that have the words of a heading, for the digest (#227, rows 40 and 48).

    one_page_heads(lines, headings, taken)    a running head that stands on one page only: a line at the top or bottom of a page that repeats a
                                              heading of the pages before it. Books whose sections are short print many of these. Where the
                                              words come back on more pages than a spread has, they are one repeated line like any other
    same_as_heading(lines, headings)          a line alone in the body text's size with the words of a heading elsewhere in the book ("Findings")

headings: the digest's own [{obj, page, level, text}]. Nothing is hidden or made a heading because of it: the AI decides, or a person.
"""

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from lib import gaptext, runheads
from lib.workorder_check import pages_named

ONCE = 'Possible running heads on one page only: '
NEAR = 10  # pages before a running head on which its heading may stand
LETTERS = 4  # letters the words need: "II" or "A" says nothing
NO_HEADING = {('continued',), ('cont',), ('contd',), ('cont', 'd')}  # printed over the second part of a table or a form
SPREAD = 2  # pages: a head may stand on the left and on the right one. On more, it is a repeated line
MOST = 20  # lines same_as_heading() names in a book
SHOWN = 20  # entries that one item in review.md names; the others are counted
ONE_PAGE_FORMAT = (
    'an entry marked one_page is a line at the top or bottom of one page only that repeats the words of a heading a few pages before it, named in same_as: '
    'likely the running head of a short section'
)
SAME_FORMAT = (
    '. same_as_heading: the line stands alone in the size of the body text and has the words of a heading elsewhere in the book, named in same_as. It may head a '
    'section here too, or be a word of the text: decide it from its page and its neighbors, the end of the text `before` it and the start of the text `after` it'
)
CONTEXT = 60  # characters of the text before and after such a line


def _tokens(text: str) -> list[str]:
    return re.findall(r'\w+', unicodedata.normalize('NFC', text or '').casefold())


def words(text: str) -> tuple[str, ...]:
    """The words of a line, for comparing: the case, the spaces and the punctuation don't count. () for a line with too few letters."""
    out = tuple(_tokens(text))
    if out in NO_HEADING:
        return ()
    return out if sum(c.isalpha() for c in ''.join(out)) >= LETTERS else ()


def _without_number(line: tuple[str, ...]) -> tuple[str, ...]:
    """The words without a page number at one of their ends."""
    if len(line) > 1 and runheads.value(line[-1]):
        return line[:-1]
    if len(line) > 1 and runheads.value(line[0]):
        return line[1:]
    return line


def _pages_of(headings: Iterable[dict[str, Any]]) -> dict[tuple[str, ...], list[dict[str, Any]]]:
    out: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for h in headings:
        if isinstance(h.get('page'), int) and (key := words(h.get('text') or '')):
            out.setdefault(key, []).append(h)
    return out


def one_page_heads(
    lines: Sequence[dict[str, Any]], headings: Sequence[dict[str, Any]], taken: set[tuple[int, str]]
) -> list[dict[str, Any]]:
    """lines: edgelines.page_lines() of every page. taken: (page, 'top' or 'bottom') where another list of the digest names the line already. A
    page whose own heading has these words is left out: that line is in the digest's headings. A line that comes back page after page is followed
    through its whole chapter: there the NEAR pages count from the last page with the same words."""
    where = _pages_of(headings)
    found: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for x in sorted(lines, key=lambda line: line['page']):
        page, position = x['page'], x['where']
        first = x['row'] == 0 if position == 'top' else x['row'] == x['rows'] - 1
        if not first or (page, position) in taken:
            continue
        said = words(x['text'])
        before = [h for key in {said, _without_number(said)} for h in where.get(key, ()) if key and h['page'] < page]
        if not before or any(h['page'] == page for h in where.get(_without_number(said), ())):
            continue
        near = max(before, key=lambda h: h['page'])
        group = found.setdefault((near['obj'], position), [])
        if page - (group[-1]['pages'][0] if group else near['page']) > NEAR:
            continue
        same_as = {k: near[k] for k in ('obj', 'page', 'text')}
        group.append(
            {
                'pattern': ' '.join(x['text'].split())[:80],
                'position': position,
                'count': 1,
                'pages': [page, page],
                'example': x['text'][:80],
                'one_page': True,
                'same_as': same_as,
                'tagged': int(not x['orphan']),
                'orphan': int(x['orphan']),
            }
        )
    out = []
    for group in found.values():
        if len(group) > SPREAD:
            out.append(_repeated(group))
        else:
            out += [entry for entry in group if entry['pages'][0] - entry['same_as']['page'] <= NEAR]
    return out


def _repeated(group: list[dict[str, Any]]) -> dict[str, Any]:
    """One entry for a line that stands on many pages. The search for repeated lines missed it, for instance because its page numbers are written in
    characters that only the book's own font knows, which makes every page's line another one."""
    first, last = group[0], group[-1]
    return {
        'pattern': first['same_as']['text'][:80],
        'position': first['position'],
        'count': len(group),
        'pages': [first['pages'][0], last['pages'][0]],
        'example': first['example'],
        'same_as': first['same_as'],
        'tagged': sum(e['tagged'] for e in group),
        'orphan': sum(e['orphan'] for e in group),
    }


def places(entries: Iterable[dict[str, Any]]) -> set[tuple[int, tuple[str, ...]]]:
    """(page, words) of the lines that these entries name, so that none is offered as a heading as well."""
    return {(p, words(e['same_as']['text'])) for e in entries for p in range(e['pages'][0], e['pages'][1] + 1)}


def rule_names(rule: dict[str, Any], text: str, page: int, position: str | None = None) -> bool:
    """Whether a hiding rule of a work order is written for this line. position: 'top' or 'bottom' when it is known."""
    if position and rule.get('band', 'any') not in ('any', position):
        return False
    pages, regex = rule.get('pages') or [page, page], rule.get('regex', '.*')
    if (
        not isinstance(pages, list)
        or not all(isinstance(p, int) for p in pages)
        or not isinstance(regex, str)
        or page not in pages_named(pages)
    ):
        return False
    try:
        patterns = gaptext.rule_patterns(regex)
    except re.error:
        return False
    return any(p.fullmatch(t) for p in patterns for t in (text.strip(), re.sub(r'\s+', '', text)))


def still_read(entries: Sequence[dict[str, Any]], log: dict[str, Any]) -> list[dict[str, Any]]:
    """The one_page entries that a screen reader still reads, for a person. Only apply.py's log says that one was hidden: `hidden_lines` lists each
    line a rule took, and `lines_kept` those of them that a person keeps. A rule that was written for a line proves nothing."""
    kept = [x for x in log.get('lines_kept') or [] if x.get('found') and x.get('choice') != 'hide']
    hidden = [x for x in log.get('hidden_lines') or [] if not any(_line_of(x) == _line_of(k) for k in kept)]
    return [e for e in entries if e.get('one_page') and not any(_is_line(x, e) for x in hidden)]


def _line_of(row: dict[str, Any]) -> tuple[Any, Any, tuple[str, ...]]:
    return row.get('page'), row.get('edge'), tuple(_tokens(str(row.get('text') or '')))


def _is_line(row: dict[str, Any], entry: dict[str, Any]) -> bool:
    """Whether a hidden line is this entry: the same words at the same edge of the same page, and both in a tag or both in none. `part`: the words
    that were hidden, when the others of the line are still read."""
    said = tuple(_tokens(str(row.get('part') or row.get('text') or '')))
    return (
        (row.get('page'), row.get('edge')) == (entry['pages'][0], entry['position'])
        and _without_number(said) == _without_number(tuple(_tokens(entry['example'])))
        and bool(row.get('untagged')) == bool(entry.get('orphan'))
    )


def first_named(
    entries: Sequence[dict[str, Any]],
    one: Callable[[dict[str, Any]], str],
    pages: Sequence[int],
    page_words: Callable[[Any], str],
) -> str:
    """The entries of one item for a person, in a sentence: the first SHOWN by name, the others by their number and pages. one(entry): its words.
    pages: the page of each entry, in the same order."""
    said = '; '.join(one(e) for e in entries[:SHOWN])
    rest = sorted(p for p in pages[SHOWN:] if isinstance(p, int))
    if len(entries) <= SHOWN:
        return said
    where = f', {page_words(rest[0])}' if rest else ''
    if rest and rest[-1] != rest[0]:
        where += f' to {page_words(rest[-1])}'
    return f'{said}; and {len(entries) - SHOWN} more{where}'


def once_deferral(entries: Sequence[dict[str, Any]], page_words: Callable[[Any], str]) -> dict[str, Any]:
    """The item for a person about the running heads on one page only (still_read()). page_words(page) -> "PDF 9 (printed 3)"."""
    pages = [e['pages'][0] for e in entries]
    shown = first_named(
        entries,
        lambda e: f'{page_words(e["pages"][0])}, {e["position"]}: "{e["example"]}" (the heading is on {page_words(e["same_as"]["page"])})',
        pages,
        page_words,
    )
    return {
        'what': f'{ONCE}{len(entries)} line{"" if len(entries) == 1 else "s"}',
        'why': 'each repeats the words of a heading a few pages before it, and screen readers read it with the text. It may be the running head of a short section, or '
        f'a line that belongs there. A person looks at each page: {shown}',
        'pages': sorted(set(pages)),
    }


def anchors(headings: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The headings whose words can make another line a heading: not one that looks like a running head itself."""
    return [h for h in headings if not h.get('running_head')]


def neighbors(before: str, after: str) -> dict[str, str]:
    """{before, after}: the end of the text in front of a line and the start of the text behind it, as far as the page has them."""
    before, after = ' '.join(before.split()), ' '.join(after.split())
    out = {
        'before': f'…{before[-CONTEXT:]}' if len(before) > CONTEXT else before,
        'after': f'{after[:CONTEXT]}…' if len(after) > CONTEXT else after,
    }
    return {k: v for k, v in out.items() if v}


def same_as_heading(lines: Iterable[dict[str, Any]], headings: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """{line: {obj, page, level} of the heading it repeats}. lines: [{obj, page, text}]. Past MOST, those that repeat the highest headings stay."""
    where = _pages_of(anchors(headings))
    found = []
    for x in lines:
        others = [h for h in where.get(words(x['text']), ()) if h['page'] != x['page']]
        if others and len(others) == len(where[words(x['text'])]):  # its own page has no such heading
            near = min(others, key=lambda h: (abs(h['page'] - x['page']), h['page']))
            found.append(
                (str(near.get('level')), x['page'], x['obj'], {k: near.get(k) for k in ('obj', 'page', 'level')})
            )
    return {obj: same for _level, _page, obj, same in sorted(found, key=lambda row: row[:2])[:MOST]}
