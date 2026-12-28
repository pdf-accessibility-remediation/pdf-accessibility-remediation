"""ruleowners.py (#227): which of the work order's hiding rules a line of a page belongs to. Rules are numbered from 1, as in the log and on the cards.

    all_covering(rule, named)           every rule that hides a page number, for its row in log['page_numbers']
    specs(rules, rows)                  what these rules are, by number, so that a reader of the log can tell a rule that was changed since
    card_of_kept(named, alike, taking, edited)    the rule whose card shows a line that a person keeps readable, or None
"""
from collections.abc import Iterable, Sequence
from typing import Any

SPEC = ('regex', 'band', 'pages')


def all_covering(rule: int, named: Iterable[int]) -> list[int]:
    """rule: the one that hides the number, the last of them. named: those whose pattern, edge and pages take its whole line."""
    return sorted({rule, *named})


def specs(rules: Sequence[dict[str, Any]], rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The rules that the rows with several of them (`rules`) name."""
    numbers = sorted({number for row in rows for number in row.get('rules', ())})
    return {str(number): {key: rules[number - 1].get(key) for key in SPEC} for number in numbers}


def card_of_kept(named: Sequence[int], alike: Sequence[int], taking: Sequence[int], edited: bool) -> int | None:
    """named: the rules that match the line on its own page. alike: those that hide the same running head on other pages. taking: those whose pattern and
    edge fit the line, on whatever pages. The first group with a rule in it decides. When it holds several, nothing says whose line it is: it gets no
    card, and the review page shows the person's choice on its own (lib/keeplines.py offers()). In the PDF that the rules were written for, the last
    of the named rules is the one that would hide the line; an edited copy's lines may have changed, so there only one rule may name it."""
    if named:
        return named[-1] if len(named) == 1 or not edited else None
    group = alike or taking
    return group[0] if len(group) == 1 else None
