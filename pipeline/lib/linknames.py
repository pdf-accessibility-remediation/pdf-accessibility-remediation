"""linknames.py (#227): what a link on a contents page says, taken from the entry that the link stands in. No AI.

    linknames.said(words, printed)          # 'The Mission, page 31' for the entry "The Mission 31" that leads to the page printing 31, else None
    linknames.with_own_words(now, new)      # the same, with the words of its own that the link says before it now
    linknames.links_of(entry, ...)          # the links inside one entry, without those of an entry inside it

The first description of a link comes from the words under its area on the page. Areas are often taller than their line, so they
take in words or the page number of the line above, and the longest entries lose their second line. The entry's own tag has the
words in order, whatever the area covers. It is used only where the entry proves itself: its words end in one page number, and
the link leads to the page that prints that number.
"""
import re
from collections.abc import Callable, Iterable
from typing import Any

NUMBER = re.compile(r'(?P<words>.*?)(?P<gap>\s*(?:[.·•…_]\s*){2,}|\s*…\s*|\s*)(?P<number>\d+|[ivxlcdm]+|[IVXLCDM]+)', re.S)
SEVERAL = re.compile(r'\d\s*[,;&–—-]\s*$')                # "5, 7" and "12–14" are not one page number
OTHERS_END = re.compile(r'\d|(?:^|\s)[ivxlcdm]+\s*$')     # a number, or a roman one at the end: the end of another entry


def _one_line(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def said(words: str, printed: str | None) -> str | None:
    """The description for a link in an entry that reads `words` and leads to a page that prints `printed`, or None."""
    text, printed = _one_line(words), _one_line(printed)
    if not printed or not text.endswith(printed):
        return None
    m = NUMBER.fullmatch(text)
    if m is None or m['number'] != printed:
        return None
    title = m['words'].rstrip()
    if not any(c.isalpha() for c in title) or SEVERAL.search(title):
        return None
    if not printed.isdigit() and not m['gap'] and title[-1:].isalpha():
        return None                                       # "Civil": a word that only ends like a roman number
    return f'{title}, page {printed}'


def with_own_words(now: str, new: str) -> str:
    """`new`, after the words that the link says before it now, when they belong to no other entry ("Chapter Two …", printed above the entry
    and tagged beside it). Spaces are not compared: the entry may have them where the words under the link's area had none."""
    now, new = _one_line(now), _one_line(new)
    if not now.replace(' ', '').endswith(new.replace(' ', '')):
        return new
    at, left = len(now), len(new.replace(' ', ''))
    while left:
        at -= 1
        left -= now[at] != ' '
    before = now[:at]
    return f'{before}{new}' if before.endswith(' ') and not OTHERS_END.search(before) else new


def links_of(entry: Any, kids: Callable[[Any], Iterable], is_tag: Callable[[Any], bool], is_link_area: Callable[[Any], bool],
             role: Callable[[Any], str]) -> list[tuple[Any, Any]]:
    """[(the tag that holds it, the link's area)] for every link area in one contents entry, without those of an entry or a list inside it."""
    out, stack = [], [entry]
    while stack:
        tag = stack.pop()
        for kid in kids(tag):
            if is_tag(kid):
                if role(kid) not in ('TOC', 'TOCI'):
                    stack.append(kid)
            elif is_link_area(kid):
                out.append((tag, kid.Obj))
    return out
