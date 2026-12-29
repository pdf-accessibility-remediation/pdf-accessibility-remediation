"""noroomwords.py: words that a PDF draws with a space inside them that takes no room on the page ("specifi c", "J apanese"), told from two
words set close together ("See also"). From the places of the characters alone: no PDF is opened, no word list and no AI.

    noroomwords.split_words(chars)         # each such word, or why its spaces may be real ones
    noroomwords.inside_a_word(chars, a, z) # whether the space between two characters takes no room, without the rest of its line
    noroomwords.says_nothing(space)        # whether the publisher marked a space as one that isn't read
    noroomwords.same_line(first, second)   # whether two characters stand on one printed line
    noroomwords.gap_em(chars, a, z)        # the room between two characters, as a part of the type size

A space is inside a word only when all of this holds; one that doesn't is left as a space, since two words read as one are worse than a word
read in two pieces:
- a letter stands on each side, on one upright line, and the gap between them is under NO_ROOM_EM (and over OVERLAP_EM: a letter drawn
  further back than that is misplaced);
- the line has a real space of ROOMY_EM or more, and none between NO_ROOM_EM and ROOMY_EM: on a line set tight, or one whose letters
  overlap, a narrow gap can be a real space;
- the gap is at most LETTER_TOL_EM wider than the widest one between two letters of the piece before it, and of the piece after it. When
  neither piece has two letters to compare with, it is under LONE_EM.
A word with several such spaces is joined whole or not at all. Whether the text can be seen is for the caller to ask: hidden text of a scan
has gaps that say nothing about the print.

Give split_words() all the characters of a page's content or of a form, in the order they are drawn, not only those of a link or a tag: it
judges a space by the rest of its line.
"""

from collections.abc import Collection, Sequence
from typing import Any, NamedTuple

from lib import gaptext

# Measured on 31 books: spaces inside words leave up to 0.054, real ones on tight lines 0.019 to 0.062, most real ones 0.12 or more
NO_ROOM_EM = 0.045
OVERLAP_EM = -0.15
ROOMY_EM = 0.12
LETTER_TOL_EM = 0.045
LONE_EM = 0.02

LINE_SPACING = 'line_spacing'
LETTER_SPACING = 'letter_spacing'


SAYS_NOTHING = '\u00ad\u200a\u200b'  # what publishers' programs give a space that isn't read as its spoken text


def says_nothing(space: dict[str, Any]) -> bool:
    """Whether the publisher marked a space as one that isn't read: its spoken text (`spoken`, from lib/plumb_fix.py) shows nothing. The
    characters that lib/plpages.py keeps have the answer as `unread`."""
    if space.get('unread'):
        return True
    said = space.get('spoken')
    return bool(said) and not said[1].strip(SAYS_NOTHING)


class Word(NamedTuple):
    first: int  # its characters in the list, from this one
    last: int  # to this one
    spaces: tuple[int, ...]  # those of them that are spaces without room
    refused: str | None  # LINE_SPACING or LETTER_SPACING: its spaces may be real ones


class _Stretch(NamedTuple):
    """The white space between two characters that follow each other."""

    before: int
    after: int
    gap: float | None  # None: not on one upright line from left to right


def _size(first: dict[str, Any], second: dict[str, Any]) -> float:
    return max(1.0, float(first.get('size') or 0), float(second.get('size') or 0))


def same_line(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Two characters on one line: their tops less than half the type size apart."""
    if first['top'] == second['top']:  # nearly all: asked for every character of a book
        return True
    return abs(float(second['top']) - float(first['top'])) < 0.5 * _size(first, second)


def _right_edge(chars: Sequence[dict[str, Any]], at: int) -> float:
    """The right edge of the character chars[at]. A combining mark drawn over a letter ends where that letter ends."""
    edge = float(chars[at]['x1'])
    while at and gaptext.ZERO_WIDTH.fullmatch(chars[at]['text']) and chars[at - 1]['text'].strip():
        at -= 1
        edge = max(edge, float(chars[at]['x1']))
    return edge


def gap_em(chars: Sequence[dict[str, Any]], a: int, z: int) -> float:
    """The room between the characters chars[a] and chars[z], as a part of the type size. Under 0: they overlap. Rounded, so that a gap that is
    a limit exactly (0.12 is common after a closing quotation mark) isn't under it by the last digit of a sum."""
    return round((float(chars[z]['x0']) - _right_edge(chars, a)) / _size(chars[a], chars[z]), 4)


def _stretch(chars: Sequence[dict[str, Any]], a: int, z: int) -> _Stretch:
    before, after = chars[a], chars[z]
    upright = before.get('upright') is not False and after.get('upright') is not False
    if not upright or not same_line(before, after) or float(after['x0']) <= float(before['x0']):
        return _Stretch(a, z, None)
    return _Stretch(a, z, gap_em(chars, a, z))


def _lines(chars: Sequence[dict[str, Any]]) -> list[tuple[int, int, list[_Stretch]]]:
    """Each printed line, in the order drawn: its first and last character that is no space, and the white space inside it."""
    lines: list[tuple[int, int, list[_Stretch]]] = []
    first = last = None
    inside: list[_Stretch] = []
    for at, char in enumerate(chars):
        if not char['text'].strip():
            continue
        if last is not None and not same_line(chars[last], char):
            lines.append((first, last, inside))
            first, inside = None, []
        elif last is not None and at - last > 1:
            inside.append(_stretch(chars, last, at))
        first = at if first is None else first
        last = at
    if last is not None:
        lines.append((first, last, inside))
    return lines


def _no_room(chars: Sequence[dict[str, Any]], stretch: _Stretch, skip: Collection[int]) -> bool:
    """Whether this white space may be inside a word, as far as it and the letters beside it tell."""
    if stretch.gap is None or not OVERLAP_EM < stretch.gap < NO_ROOM_EM:
        return False
    if any(at in skip for at in range(stretch.before + 1, stretch.after)):
        return False
    return chars[stretch.before]['text'][-1:].isalpha() and chars[stretch.after]['text'][:1].isalpha()


def _widest_letter_gap(chars: Sequence[dict[str, Any]], at: int, step: int) -> float | None:
    """The widest gap between two letters of the piece that ends (step -1) or begins (step 1) at chars[at]. None: it has one letter. A
    combining mark drawn over a letter is part of it: the letter is measured."""
    while step < 0 < at and gaptext.ZERO_WIDTH.fullmatch(chars[at]['text']) and chars[at - 1]['text'].strip():
        at -= 1
    widest = None
    while 0 <= at + step < len(chars) and chars[at + step]['text'].isalpha() and same_line(chars[at], chars[at + step]):
        left, right = min(at, at + step), max(at, at + step)
        gap = (float(chars[right]['x0']) - float(chars[left]['x1'])) / _size(chars[left], chars[right])
        widest = gap if widest is None else max(widest, gap)
        at += step
    return widest


def _as_close_as_letters(chars: Sequence[dict[str, Any]], stretch: _Stretch) -> bool:
    widest = (_widest_letter_gap(chars, stretch.before, -1), _widest_letter_gap(chars, stretch.after, 1))
    known = [gap for gap in widest if gap is not None]
    if not known:
        return stretch.gap < LONE_EM
    return all(stretch.gap - gap <= LETTER_TOL_EM for gap in known)


def inside_a_word(chars: Sequence[dict[str, Any]], before: int, after: int) -> bool:
    """Whether the white space between the characters at `before` and `after` takes no room, asked without the rest of its line: a link's own
    characters often have no other space to compare it with. The characters beside it needn't be letters: an address has other ones too."""
    stretch = _stretch(chars, before, after)
    return stretch.gap is not None and stretch.gap < NO_ROOM_EM and _as_close_as_letters(chars, stretch)


def _has_real_spaces(stretches: list[_Stretch]) -> bool:
    """Whether the spaces of a line that take room are all wide ones, and there is at least one."""
    gaps = [stretch.gap for stretch in stretches if stretch.gap is not None and stretch.gap >= NO_ROOM_EM]
    return bool(gaps) and min(gaps) >= ROOMY_EM


def split_words(chars: Sequence[dict[str, Any]], skip: Collection[int] = frozenset()) -> list[Word]:
    """Each word of the characters (pdfplumber's, in the order they are drawn) with spaces in it that take no room. skip: the indexes of the
    spaces that something else decides on, such as the publisher's marked ones; a word stops at them."""
    words: list[Word] = []
    for first, last, stretches in _lines(chars):
        found = [_no_room(chars, stretch, skip) for stretch in stretches]
        if not any(found):
            continue
        real_spaces = _has_real_spaces(stretches)
        at = 0
        while at < len(stretches):
            if not found[at]:
                at += 1
                continue
            end = at
            while end + 1 < len(stretches) and found[end + 1]:
                end += 1
            inside = stretches[at : end + 1]
            refused = None
            if not all(_as_close_as_letters(chars, stretch) for stretch in inside):
                refused = LETTER_SPACING
            elif not real_spaces:
                refused = LINE_SPACING
            words.append(
                Word(
                    stretches[at - 1].after if at else first,
                    stretches[end + 1].before if end + 1 < len(stretches) else last,
                    tuple(k for stretch in inside for k in range(stretch.before + 1, stretch.after)),
                    refused,
                )
            )
            at = end + 1
    return words
