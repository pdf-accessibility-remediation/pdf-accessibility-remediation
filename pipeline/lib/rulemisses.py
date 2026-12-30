"""lib/rulemisses.py: the hiding rules that hid nothing, for a person to check (#227).

An AI often writes one rule for each page number of a book. When the pattern of 21 such rules misses, the reason is the same 21 times, so the rules with
one label are one entry, with all their pages and their numbers.

    add(deferred, label, rule, pages, single, pages_text)     one more rule that hid nothing: an entry of its own, or part of the entry of its label
    missed(deferred, already)                                 the numbers of the rules that hid nothing
    inactive(log)                                             the same, read from apply.py's log
    look_first(deferred, lines, names, pages_text)            report.py: each entry starts with the pages where its line is likely still read
    hidden_whole(patterns, lines, chars, top_max, gap_text)   whether a line that the rule names was decoration already on a page
    still_read(patterns, lines, chars, gap_text)              whether screen readers still read anything there that the rule names

Only a rule for the whole page (band "any") gets such an entry. What a rule for the top or bottom band did is judged page by page (apply.py's
band_outcomes()), and its entry has other words. missed() reads both.

A rule whose lines were decoration in the PDF as it came in has nothing left to hide, and nobody needs to check it: apply.py lists it under
log['rules_already_hidden'] instead ({rule, label, pages}). It hid nothing all the same, so whoever asks which rules did must ask inactive().

A rule can cover many pages while its line is still read on a few of them. verify.py lists the lines of the finished PDF that look like running heads and are
still read, so an entry names their pages first. That list can miss a line. So every page of the rule stays in the entry, the others are called uncertain, and
an entry without such a page stays as it was.
"""

import re
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from lib import topics

Char = dict[str, Any]  # a character of lib/plpages.py's
Patterns = Sequence[re.Pattern[str]]  # gaptext.rule_patterns()
GapText = Callable[[Sequence[Char]], str]  # characters -> their text, with the spaces that only a gap shows

VERB = 'was not hidden'
ONE = 'nothing was hidden by this rule; check its pattern against the page (spacing, split runs)'
SEVERAL = 'nothing was hidden by these {count} rules on {pages}, rules {rules}; check their patterns against the pages (spacing, split runs)'
IN_BAND = re.compile(
    r'^running (?:head|foot) ".*" \(rule \d+\) hid nothing on '
)  # the entry of a rule for the top or bottom band


def _rules(entry: dict[str, Any]) -> list[int]:
    """The numbers of the rules that an entry is about."""
    numbers = entry.get('rules') or [entry.get('rule')]
    return [n for n in numbers if isinstance(n, int)]


def _numbers_text(numbers: list[int]) -> str:
    """[10, 11, 13] as "10–11, 13"."""
    out: list[list[int]] = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ', '.join(str(a) if a == b else f'{a}–{b}' for a, b in out)


def _says_nothing_hidden(entry: dict[str, Any]) -> bool:
    return bool(_rules(entry)) and str(entry.get('why') or '').startswith('nothing was hidden by th')


def add(
    deferred: list[dict[str, Any]],
    label: str,
    rule: int,
    pages: Iterable[int],
    single: str,
    pages_text: Callable[[Iterable[int]], str],
) -> None:
    """label: without the words "running head" before it (topics.clean_rh_label), '' for none. rule: its number, from 1. single: its own pages in words, for an
    entry with one rule. pages_text(pages) -> "PDF 3, PDF 5–9"."""
    opening = topics.rh_deferred_what(label, VERB, '')
    same = next((d for d in deferred if _says_nothing_hidden(d) and str(d.get('what') or '').startswith(opening)), None)
    if same is None:
        deferred.append({'what': opening + single, 'why': ONE, 'pages': list(pages), 'rule': rule})
        return
    numbers = [*_rules(same), rule]
    every = sorted({*same['pages'], *pages})
    count = f'{len(every)} page{"" if len(every) == 1 else "s"}'
    same.pop('rule', None)
    same.update(
        what=opening + pages_text(every),
        pages=every,
        rules=numbers,
        why=SEVERAL.format(count=len(numbers), pages=count, rules=_numbers_text(numbers)),
    )


def missed(deferred: Iterable[dict[str, Any]] | None, already: Iterable[dict[str, Any]] | None = None) -> set[int]:
    """The numbers, from 1, of the rules that hid nothing. already: log['rules_already_hidden']."""
    out: set[int] = set()
    for entry in deferred or []:
        if _says_nothing_hidden(entry) or IN_BAND.match(str(entry.get('what') or '')):
            out.update(_rules(entry))
    for entry in already or []:
        out.update(_rules(entry))
    return out


def inactive(log: dict[str, Any] | None) -> set[int]:
    """missed() for apply.py's log: also the rules whose lines were decoration already."""
    if not isinstance(log, dict):
        return set()
    return missed(log.get('deferred'), log.get('rules_already_hidden'))


# ------------------------------------------------------------------ the pages to look at first
_WHERE = re.compile(r'^(.* (?:was|were) not hidden on )(.+)$', re.S)
LIKELY = 'likely_read'  # in an entry: the pages where verify.py still found the rule's line


def _first_words(
    opening: str, every: str, likely: list[int], others: int, rules: int, pages_text: Callable[[Iterable[int]], str]
) -> str:
    """every: all pages of the entry, in words. others: how many of them are not among the likely ones."""
    if not others:
        return f'{opening}{every}, where the line is likely still read'
    look = 'this page' if len(likely) == 1 else f'these {len(likely)} pages'
    cover = 'rule covers' if rules == 1 else 'rules cover'
    rest = 'the other page is' if others == 1 else f'the other {others} pages are'
    return f'{opening}{pages_text(likely)}, where the line is likely still read (check {look} first); the {cover} {every}, and {rest} uncertain'


def look_first(
    deferred: Iterable[dict[str, Any]] | None,
    lines: Iterable[dict[str, Any]],
    names: Callable[[dict[str, Any], int], bool],
    pages_text: Callable[[Iterable[int]], str],
) -> None:
    """Changes the words of the entries in place. lines: the lines of the finished PDF that are still read ({page, text, …}, lib/structrows.py). names(line, n):
    whether rule n names the line, on its page. The reason, the pages and the rules' numbers of an entry stay as they are: other steps read them."""
    lines = list(lines)
    for entry in deferred or []:
        where = _WHERE.match(str(entry.get('what') or ''))
        if not where or not _says_nothing_hidden(entry) or LIKELY in entry:
            continue
        pages, rules = set(entry.get('pages') or []), _rules(entry)
        likely = sorted({x['page'] for x in lines if x['page'] in pages and any(names(x, n) for n in rules)})
        if likely:
            entry[LIKELY] = likely
            entry['what'] = _first_words(where[1], where[2], likely, len(pages) - len(likely), len(rules), pages_text)


# ------------------------------------------------------------------ lines that were decoration already
NEAR = 1.0  # letters farther apart than this, in their type size, are separate pieces of a line
SAME_PLACE = 0.1  # the same letter this near, in its type size, is one letter drawn twice


def _hidden(c: Char) -> bool:
    return c.get('tag') == 'Artifact'


def _size(c: Char) -> float:
    return max(float(c.get('size') or 0), 1.0)


def _left(c: Char) -> float:
    return c['x0']


def _readings(chars: Sequence[Char], gap_text: GapText) -> tuple[str, str, str, str]:
    """The text as found, with its spaces normalised, with the spaces that its gaps show, and without spaces."""
    raw = ''.join(c['text'] for c in chars)
    return raw.strip(), ' '.join(raw.split()), gap_text(chars), ''.join(raw.split())


def _takes(patterns: Patterns, readings: Iterable[str]) -> bool:
    return any(pattern.fullmatch(text) for text in set(readings) if text for pattern in patterns)


def _touches(c: Char, line: dict[str, Any]) -> bool:
    """Whether a letter stands on the line, or so near to either end that it is a part of it."""
    middle = (c['top'] + c['bottom']) / 2
    if not (line['top'] <= middle <= line['bot'] or c['top'] <= (line['top'] + line['bot']) / 2 <= c['bottom']):
        return False
    reach = NEAR * max(_size(o) for o in line['chars'])
    return c['x0'] < max(o['x1'] for o in line['chars']) + reach and c['x1'] > min(map(_left, line['chars'])) - reach


def hidden_whole(
    patterns: Patterns, lines: Iterable[dict[str, Any]], chars: Iterable[Char], top_max: float, gap_text: GapText
) -> bool:
    """lines: the page's decoration lines (apply_bands.band_lines_of). chars: every character of the page. True when the rule names one of these
    lines as a whole, and no letter that is still read is a part of any line it names."""
    named = [
        line
        for line in lines
        if line['top'] < top_max
        and _takes(patterns, _readings(sorted(line['text_chars'], key=_left), gap_text)[:3])  # as a rule reads a line
    ]
    if not named:
        return False
    read = [c for c in chars if c['text'].strip() and not _hidden(c)]
    return not any(_touches(c, line) for line in named for c in read)


def _beside(p: Char, c: Char) -> bool:
    """Whether c goes on where p ends: on its line, or in its column when the text stands upright or is turned."""
    size = max(_size(p), _size(c))
    if abs(c['bottom'] - p['bottom']) <= 0.5 * size and -0.5 * size <= c['x0'] - p['x1'] <= NEAR * size:
        return True
    across = abs((c['x0'] + c['x1']) - (p['x0'] + p['x1'])) / 2
    return across <= 0.5 * size and max(c['top'] - p['bottom'], p['top'] - c['bottom']) <= NEAR * size


def _pieces(chars: Iterable[Char]) -> list[list[Char]]:
    """The characters, in the order given, as stretches without a wide gap."""
    out: list[list[Char]] = []
    last: Char | None = None
    for c in chars:
        if not c['text'].strip():
            if out:
                out[-1].append(c)
            continue
        if last is None or not _beside(last, c):
            out.append([])
        out[-1].append(c)
        last = c
    return out


def _drawn_once(row: list[Char]) -> list[Char]:
    """The letters of a line from left to right. Of a letter drawn twice in one place, one stays: the one that is read, if any."""
    out: list[Char] = []
    for c in sorted(row, key=_left):
        reach = SAME_PLACE * _size(c)
        twin = next((n for n, o in enumerate(out) if o['text'] == c['text'] and c['x0'] - o['x0'] <= reach), None)
        if twin is None:
            out.append(c)
        elif _hidden(out[twin]):
            out[twin] = c
    return out


def _rows(letters: Iterable[Char]) -> list[list[Char]]:
    """Letters that stand at one height, as lines from left to right, whichever marked run each belongs to."""
    rows: list[list[Char]] = []
    for c in sorted(letters, key=lambda c: (c['top'], c['x0'])):
        for row in reversed(rows):
            o = row[0]
            shared = min(o['bottom'], c['bottom']) - max(o['top'], c['top'])
            if shared > 0.5 * min(o['bottom'] - o['top'], c['bottom'] - c['top']):
                row.append(c)
                break
        else:
            rows.append([c])
    return [_drawn_once(row) for row in rows]


def _groups(lines: Iterable[dict[str, Any]], chars: Sequence[Char]) -> Iterable[list[Char]]:
    """Every way in which letters of a page can make up a line that is read: what still_read() asks the rule about."""
    for line in lines:
        yield sorted(line['text_chars'], key=_left)
    read = [c for c in chars if not _hidden(c)]
    runs: dict[tuple[Any, Any], list[Char]] = {}
    for c in read:
        if c.get('mcid') is not None:
            runs.setdefault((c.get('mcs'), c['mcid']), []).append(c)
    yield from runs.values()
    yield from _pieces(read)
    # a line can be drawn out of order, and a part of it can be decoration: "1" hidden and "2" read is still "12" on the page
    for letters in (read, chars):
        for row in _rows(c for c in letters if c['text'].strip()):
            yield row
            yield from _pieces(row)


def still_read(patterns: Patterns, lines: Iterable[dict[str, Any]], chars: Sequence[Char], gap_text: GapText) -> bool:
    """lines: the page's lines that are read (apply_bands.band_lines_of). chars: every character of the page. True when the rule names a line, a run
    or a piece of a line with a letter that is read, tagged or not, in any of the four readings. It errs on that side: the rule then stays listed."""
    return any(
        any(c['text'].strip() and not _hidden(c) for c in group) and _takes(patterns, _readings(group, gap_text))
        for group in _groups(lines, chars)
    )
