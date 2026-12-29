"""lib/affixes.py (#227, 321r): an affix that a book cites with its hyphen ("the prefix ma-", "ma- and maka-"), at a line's end.

Such a hyphen breaks no word, but "ma-" | "in the infinitive" was joined to "main", a word the book also prints. apply.py asks here before it joins.

    cited(words)                 Counter of the affixes that stand by themselves with their hyphen inside a line, in lower case
    keeps(first, second, found)  the hyphen after `first` belongs to a cited affix, and `second` is the next word of the sentence

Two signs have to agree. The first alone is common in English prose: beside one "pre- and post-war", "pre-" | "serve" is still one word. The second
alone is a word's own end at times ("Ameri-" | "can"). A place where the page doesn't show that the hyphen stands inside a line counts for nothing.
"""
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from typing import Any

from lib import hyphens, langcands, titles

LEAST = 2                                        # so many places in the book cite it
GAP = 0.12                                       # ems: a space the page shows. Less is the letters' own spacing, or a compound drawn in parts
WIDEST = 1.0                                     # ems: further on, the line has ended (as in langcands.line_end) and the next column begins
NEXT = titles.SMALL | {'is', 'are', 'was', 'were', 'has', 'have', 'can', 'may', 'this', 'that', 'which', 'when', 'before', 'instead', 'indicates', 'means', 'plus'}
ALONE = re.compile(rf'^[\W_]*([^\W\d_]+)[{re.escape(hyphens.HY)}]([^\w{re.escape(hyphens.HY)}]*)$')      # "ma-", "(ma-)", "ma-,": letters, one hyphen, closing marks


def cited(words: Sequence[Sequence[dict[str, Any]]]) -> Counter[str]:
    """words: a page's hyphens.words(), each a list of characters."""
    found, before = Counter(), ''
    for number, word in enumerate(words):
        text = ''.join(char['text'] for char in word).strip()
        affix, drawn_on = ALONE.match(text), before.endswith(tuple(hyphens.HY))      # drawn_on: "son- in- law", drawn in parts
        before = text
        if not affix or drawn_on:
            continue
        following = words[number + 1] if number + 1 < len(words) else ()
        closed = any(unicodedata.category(char)[0] in 'PS' for char in affix[2])
        if closed or _inside_a_line(word, following):
            found[affix[1].lower()] += 1
    return found


def _inside_a_line(word: Sequence[dict[str, Any]], following: Sequence[dict[str, Any]]) -> bool:
    """The next word stands on the hyphen's line, after a space. One record may hold the whole word ("ma-"): then its right edge is the hyphen's."""
    hyphen = word[-1] if word[-1]['text'].rstrip().endswith(tuple(hyphens.HY)) else None
    first = next((char for char in following if char['text'].strip()), None)
    if hyphen is None or first is None or abs(first['top'] - hyphen['top']) > 3:
        return False
    return GAP <= (first['x0'] - hyphen['x1']) / langcands._em(hyphen) <= WIDEST


def keeps(first: str, second: str, found: Counter[str]) -> bool:
    return second in NEXT and found[first.lower()] >= LEAST
