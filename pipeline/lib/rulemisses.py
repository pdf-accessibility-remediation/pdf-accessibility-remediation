"""lib/rulemisses.py: the hiding rules that hid nothing, for a person to check (#227).

An AI often writes one rule for each page number of a book. When the pattern of 21 such rules misses, the reason is the same 21 times, so the rules with
one label are one entry, with all their pages and their numbers.

    add(deferred, label, rule, pages, single, pages_text)     one more rule that hid nothing: an entry of its own, or part of the entry of its label
    missed(deferred)                                          the numbers of the rules that hid nothing

Only a rule for the whole page (band "any") gets such an entry. What a rule for the top or bottom band did is judged page by page (apply.py's
band_outcomes()), and its entry has other words. missed() reads both.
"""

import re
from collections.abc import Callable, Iterable
from typing import Any

from lib import topics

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


def missed(deferred: Iterable[dict[str, Any]] | None) -> set[int]:
    """The numbers, from 1, of the rules that hid nothing."""
    out: set[int] = set()
    for entry in deferred or []:
        if _says_nothing_hidden(entry) or IN_BAND.match(str(entry.get('what') or '')):
            out.update(_rules(entry))
    return out
