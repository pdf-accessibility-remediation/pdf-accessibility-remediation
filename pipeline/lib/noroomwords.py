"""noroomwords.py: words that a PDF draws with a space inside them that takes no room on the page ("specifi c", "J apanese"), told from two
words set close together ("See also"). From the places of the characters alone: no PDF is opened, no word list and no AI.

    noroomwords.split_words(chars)         # each such word, or why its spaces may be real ones
    noroomwords.inside_a_word(chars, a, z) # whether the space between two characters takes no room, without the rest of its line
    noroomwords.says_nothing(space)        # whether the publisher marked a space as one that isn't read
    noroomwords.same_line(first, second)   # whether two characters stand on one printed line
    noroomwords.gap_em(chars, a, z)        # the room between two characters, as a part of the type size
    noroomwords.word_ends(chars, a, z)     # whether a word ends between two characters that have no space between them
    noroomwords.cut_off(chars, first)      # whether a word's first letter may stand apart from it
    noroomwords.say_which(chars)           # notes on each such space of a page what its whole line says (linknames.py reads it)
    noroomwords.set_tight(chars, at)       # whether the line of a character has only narrow spaces

A space is inside a word only when all of this holds; one that doesn't is left as a space, since two words read as one are worse than a word
read in two pieces:
- a letter stands on each side, on one upright line, and the gap between them is under NO_ROOM_EM (and over OVERLAP_EM: a letter drawn
  further back than that is misplaced);
- the line has a real space of ROOMY_EM or more, and none between NO_ROOM_EM and ROOMY_EM: on a line set tight, or one whose letters
  overlap, a narrow gap can be a real space;
- the gap is at most LETTER_TOL_EM wider than the widest one between two letters of the piece before it, and of the piece after it. When
  neither piece has two letters to compare with, it is under LONE_EM;
- where a small letter stands before it and a capital after it ("and Japan"), it is no wider than those gaps at all.
A word with several such spaces is joined whole or not at all. Whether the text can be seen is for the caller to ask: hidden text of a scan
has gaps that say nothing about the print. What stays unproven: two words in small letters with less than NO_ROOM_EM between them, on a line whose
other spaces are wide, look the same as one word.

A word also ends without a space character, where the next one stands ROOMY_EM or more further on (a column, a page number) or is drawn further back
(word_ends()). One publisher's program puts the room of each justified space after the first letter of the next word instead ("E nglish", 0.12 to
0.39): that is no end of a word. It looks like a word of one letter whose space character is missing ("a cat"), so it needs all of this proof:
- the letter begins a word: a space that takes room stands before it, or nothing on its line. The "c" of "specifi c" doesn't;
- the room is that letter's alone: FIRST_ALONE times the room after the second letter or more, and as many times the middle room between two
  letters of the whole run of text (first letters left out). On a letter-spaced line every letter has it. A letter or a comma that is kerned
  back ("wave", "by,") makes one gap narrow and not the middle one. The room before a comma is no proof by itself. The other words' room is
  compared with the middle one of this word and with that of their own letters too: a line can be letter-spaced in one part only;
- no capital follows the letter: "a Bear" is two words;
- FIRST_LEAST other words that begin with different letters show the same, in the same run of text (not past a column) and with FIRST_SHARE of
  the room or more. The same letter again and again may be the same short word ("a cat, a dog");
- where the letter may be a word itself ("a", "o", "y": all but CONSONANTS), those words begin with a consonant, and its room is at most
  LETTER_TOL_EM wider than theirs. Where it is a capital consonant ("vitamin C"), one of those words does.
What stays unproven there: a word of one letter whose missing space is as wide as the room after the first letters of a line that has this
pattern, and one on a line where other words of one letter miss their spaces too and a consonant is among them (Czech "k", "s"). Letter-spaced
words too short to show their own spacing beside a kern ("by,", "my.") look like this pattern on a line that isn't letter-spaced otherwise.

Give split_words() all the characters of a page's content or of a form, in the order they are drawn, not only those of a link or a tag: it
judges a space by the rest of its line.
"""

import unicodedata
from collections.abc import Collection, Sequence
from typing import Any, NamedTuple

from lib import gaptext

# Measured on 31 books: spaces inside words leave up to 0.054, real ones on tight lines 0.019 to 0.062, most real ones 0.12 or more
NO_ROOM_EM = 0.045
OVERLAP_EM = -0.15
ROOMY_EM = 0.12
LETTER_TOL_EM = 0.045
LONE_EM = 0.02
CASE_TOL_EM = 0.005
FIRST_EM = 0.4  # the room after a word's first letter in a file that justifies its lines there: 0.385 at most
FIRST_SHARE = 0.4  # how much of it other words of the line show: it goes with each letter's own spacing, and is about 0 on any other line
FIRST_LEAST = 2  # other words of the line that have to show it, each with another first letter
FIRST_ALONE = 2.0  # how many times the room between other letters it is, of the word and of the run: about 1 on a letter-spaced line
CONSONANTS = 'bcdfghjklmnpqrstvwxz'  # any other first letter may be a word: "a", "I", Hawaiian "o" and "e", Spanish "y", other scripts
COLUMN_EM = 1.0  # a space character with this much room, or a step back as far, leads to another column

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
    """The right edge of the character chars[at]. A combining mark or an accent drawn over a letter ends where that letter ends."""
    edge = float(chars[at]['x1'])
    while at and _is_mark(chars[at]) and chars[at - 1]['text'].strip():
        at -= 1
        edge = max(edge, float(chars[at]['x1']))
    return edge


def gap_em(chars: Sequence[dict[str, Any]], a: int, z: int) -> float:
    """The room between the characters chars[a] and chars[z], as a part of the type size. Under 0: they overlap. Rounded, so that a gap that is
    a limit exactly (0.12 is common after a closing quotation mark) isn't under it by the last digit of a sum."""
    return round((float(chars[z]['x0']) - _right_edge(chars, a)) / _size(chars[a], chars[z]), 4)


def _is_mark(char: dict[str, Any]) -> bool:
    """A combining mark or an accent, which is drawn back over its letter."""
    return bool(char['text']) and unicodedata.category(char['text'][0]) in ('Mn', 'Me', 'Sk')


def _line_around(chars: Sequence[dict[str, Any]], at: int) -> tuple[int, int]:
    """The first and the last character of the printed line that chars[at] stands on, among those drawn one after the other."""
    first = last = at
    while first and same_line(chars[first - 1], chars[first]):
        first -= 1
    while last + 1 < len(chars) and same_line(chars[last], chars[last + 1]):
        last += 1
    return first, last


def _letters_overlap(chars: Sequence[dict[str, Any]], at: int) -> float:
    """How far the letters of this line lie over each other: the middle one of their gaps in a display font set that tight, else 0."""
    first, last = _line_around(chars, at)
    pairs = [k for k in range(first, last) if chars[k]['text'].isalpha() and chars[k + 1]['text'].isalpha()]
    gaps = sorted(gap_em(chars, k, k + 1) for k in pairs)
    middle = gaps[len(gaps) // 2] if gaps else 0.0
    return middle if len(gaps) > 2 and middle < OVERLAP_EM else 0.0


def _placed_apart(chars: Sequence[dict[str, Any]], a: int, z: int) -> bool:
    """Whether chars[z], drawn right after chars[a] on one line, stands as far on as a word would, or further back."""
    size, room = float(chars[z].get('size') or 0), float(chars[z]['x0']) - float(chars[a]['x1'])
    if 0.9 * OVERLAP_EM * size < room < 0.9 * ROOMY_EM * size:
        return False  # nearly all: asked for every character of a book
    gap = gap_em(chars, a, z)
    if OVERLAP_EM <= gap < ROOMY_EM:
        return False
    if gap >= ROOMY_EM:
        return True
    if _is_mark(chars[z]):
        return float(chars[z]['x1']) < float(chars[a]['x0'])
    return gap < OVERLAP_EM + _letters_overlap(chars, a)


def _next_printed(chars: Sequence[dict[str, Any]], at: int, step: int) -> int | None:
    """The next character that is no space, after chars[at] (step 1) or before it (step -1). None: its line has no more."""
    k = at + step
    while 0 <= k < len(chars) and not chars[k]['text'].strip():
        k += step
    return k if 0 <= k < len(chars) and same_line(chars[at], chars[k]) else None


def _run_around(chars: Sequence[dict[str, Any]], at: int) -> tuple[int, int]:
    """The first and the last character of the text that chars[at] stands in, on its line and up to the next column."""

    def goes_on(a: int, z: int) -> bool:
        return -COLUMN_EM < gap_em(chars, a, z) < (FIRST_EM if z == a + 1 else COLUMN_EM)

    first = last = at
    while (before := _next_printed(chars, first, -1)) is not None and goes_on(before, first):
        first = before
    while (after := _next_printed(chars, last, 1)) is not None and goes_on(last, after):
        last = after
    return first, last


def _begins_apart(chars: Sequence[dict[str, Any]], at: int) -> bool:
    """Whether a word begins at chars[at] for certain: a space that takes room stands before it, or nothing on its line."""
    before = _next_printed(chars, at, -1)
    return before is None or (before < at - 1 and gap_em(chars, before, at) >= ROOMY_EM)


def _second_room(chars: Sequence[dict[str, Any]], at: int) -> float | None:
    """The room after the second character of the word that begins at chars[at]. None: the word ends there."""
    after = _next_printed(chars, at + 1, 1)
    if after is None:
        return None
    gap = gap_em(chars, at + 1, after)
    return gap if after == at + 2 or gap < NO_ROOM_EM else None


def _both_letters(chars: Sequence[dict[str, Any]], a: int, z: int | None) -> bool:
    return z is not None and chars[a]['text'][-1:].isalpha() and chars[z]['text'][:1].isalpha()


def _letter_spacing(chars: Sequence[dict[str, Any]], first: int, last: int) -> float | None:
    """The middle room between two letters of the run chars[first] to chars[last], without that after the first letter of a word. None: the run
    has no such letters."""
    gaps = sorted(
        gap_em(chars, k, k + 1)
        for k in range(first + 1, last)
        if _both_letters(chars, k, k + 1) and not _begins(chars, k)
    )
    return gaps[len(gaps) // 2] if gaps else None


def _own_spacing(chars: Sequence[dict[str, Any]], at: int, last: int) -> float | None:
    """The middle room between the letters of the word that begins at chars[at], up to a space or to chars[last]. None: it is too short."""
    end = at
    while end < last and chars[end + 1]['text'].strip():
        end += 1
    return _letter_spacing(chars, at, end)


def _first_room(
    chars: Sequence[dict[str, Any]], at: int, spacing: float | None, second: float | None = None
) -> float | None:
    """The room after the first character of the word that begins at chars[at], where it is that character's alone. None: it isn't, or no word
    begins there. spacing: that of the letters around it (_letter_spacing()). second: the room to compare it with as well in a word of two letters.
    A comma after those is often kerned back, so the room before it proves nothing."""
    if not chars[at]['text'].strip() or _next_printed(chars, at, 1) != at + 1 or not _begins_apart(chars, at):
        return None
    if chars[at]['text'].isalpha() and chars[at + 1]['text'][:1].isupper():
        return None
    room, own = gap_em(chars, at, at + 1), _second_room(chars, at)
    letters = own is not None and _both_letters(chars, at + 1, _next_printed(chars, at + 1, 1))
    if (own is None and second is None) or (spacing is None and not letters):
        return None  # nothing to compare it with
    others = (own, spacing) if letters else (own, spacing, second)
    return room if all(room >= FIRST_ALONE * other for other in others if other is not None) else None


def _first_letter(char: dict[str, Any]) -> str:
    return unicodedata.normalize('NFD', char['text'])[0].lower()


def _room_after_first_letters(
    chars: Sequence[dict[str, Any]], at: int, run: tuple[int, int], spacing: float | None
) -> dict[str, float]:
    """For the first letters of the other words of the run around the one that begins at chars[at]: the widest room that is the letter's alone."""
    first, last = run
    second = _second_room(chars, at)
    rooms: dict[str, float] = {}
    for k in range(first, last):
        room = None if k == at else _first_room(chars, k, spacing, second)
        if room is None or room >= FIRST_EM:
            continue
        own = _own_spacing(chars, k, last)
        if own is not None and room < FIRST_ALONE * own:
            continue  # this word is letter-spaced, and a kern after its second letter hides it
        letter = _first_letter(chars[k])
        rooms[letter] = max(room, rooms.get(letter, room))
    return rooms


def _justified_first_letter(chars: Sequence[dict[str, Any]], at: int) -> bool:
    """Whether the room after chars[at] is that of a justified space, so that its word goes on: what the text at the top of this file asks for."""
    run = _run_around(chars, at)
    spacing = _letter_spacing(chars, *run)
    room = _first_room(chars, at, spacing)
    if room is None:
        return False
    own = _own_spacing(chars, at, run[1])
    if spacing is not None and own is not None:
        # where only a part of the line is letter-spaced, the middle room of the whole line doesn't show it
        spacing = max(spacing, own)
    others = _room_after_first_letters(chars, at, run, spacing)
    rooms = {k: other for k, other in others.items() if other >= FIRST_SHARE * room}
    letter = _first_letter(chars[at])
    if letter not in CONSONANTS:
        # "y" may be a word too, but it counts once, so one of CONSONANTS always stands beside it
        rooms = {k: other for k, other in rooms.items() if k in CONSONANTS + 'y'}
        if room > max(rooms.values(), default=0.0) + LETTER_TOL_EM:
            return False
    elif chars[at]['text'].isupper() and not any(k in CONSONANTS for k in rooms):
        return False
    return len(rooms) >= FIRST_LEAST


def _begins(chars: Sequence[dict[str, Any]], at: int) -> bool:
    """Whether a word begins at chars[at]: a space or another line stands before it."""
    return at == 0 or not chars[at - 1]['text'].strip() or not same_line(chars[at - 1], chars[at])


def word_ends(chars: Sequence[dict[str, Any]], a: int, z: int) -> bool:
    """Whether a word ends between chars[a] and chars[z], which are drawn one after the other on one line without a space character."""
    if not _placed_apart(chars, a, z):
        return False
    return not ROOMY_EM <= gap_em(chars, a, z) < FIRST_EM or not _justified_first_letter(chars, a)


def cut_off(chars: Sequence[dict[str, Any]], first: int) -> bool:
    """Whether the word that begins at chars[first] may go on from one letter before it, which word_ends() could not tell from a word of its own:
    "E" and "nglish", or "a" and "guide". What stands from there on is then no proven word."""
    before = first - 1
    if before < 0 or not chars[before]['text'][-1:].isalpha() or not _begins(chars, before):
        return False
    return same_line(chars[before], chars[first]) and 0 < gap_em(chars, before, first) < FIRST_EM


def _stretch(chars: Sequence[dict[str, Any]], a: int, z: int) -> _Stretch:
    before, after = chars[a], chars[z]
    upright = before.get('upright') is not False and after.get('upright') is not False
    if not upright or not same_line(before, after) or float(after['x0']) <= float(before['x0']):
        return _Stretch(a, z, None)
    return _Stretch(a, z, gap_em(chars, a, z))


def _lines(chars: Sequence[dict[str, Any]]) -> list[tuple[int, int, list[_Stretch]]]:
    """Each printed line, in the order drawn: its first and last character that is no space, and the white space inside it. Where a word ends
    without a space character there is one without a gap: no space of the line can be compared with it."""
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
        elif last is not None and word_ends(chars, last, at):
            inside.append(_Stretch(last, at, None))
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
    combining mark drawn over a letter is part of it: the letter is measured. A piece ends where the next letter is placed apart."""
    while step < 0 < at and gaptext.ZERO_WIDTH.fullmatch(chars[at]['text']) and chars[at - 1]['text'].strip():
        at -= 1
    widest = None
    while 0 <= at + step < len(chars) and chars[at + step]['text'].isalpha() and same_line(chars[at], chars[at + step]):
        left, right = min(at, at + step), max(at, at + step)
        if _placed_apart(chars, left, right):
            break
        gap = (float(chars[right]['x0']) - float(chars[left]['x1'])) / _size(chars[left], chars[right])
        widest = gap if widest is None else max(widest, gap)
        at += step
    return widest


def _as_close_as_letters(chars: Sequence[dict[str, Any]], stretch: _Stretch) -> bool:
    widest = (_widest_letter_gap(chars, stretch.before, -1), _widest_letter_gap(chars, stretch.after, 1))
    known = [gap for gap in widest if gap is not None]
    if chars[stretch.before]['text'][-1:].islower() and chars[stretch.after]['text'][:1].isupper():
        return bool(known) and all(stretch.gap - gap <= CASE_TOL_EM for gap in known)  # "and Japan", but "Power Point"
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


def set_tight(chars: Sequence[dict[str, Any]], at: int) -> bool:
    """Whether the line of the character at `at` has several narrow spaces between letters and no wide one: any of them may be a real one. The
    spaces before and after an ʻokina count as one: it is no word by itself."""
    line = next((stretches for first, last, stretches in _lines(chars) if first <= at <= last), [])
    narrow = [stretch for stretch in line if _no_room(chars, stretch, ())]
    narrow = [stretch for stretch in narrow if unicodedata.category(chars[stretch.before]['text'][-1]) != 'Lm']
    return len(narrow) > 1 and not _has_real_spaces(line)


def say_which(chars: Sequence[dict[str, Any]]) -> None:
    """Notes on the narrow spaces between letters (`inside`) whether they are inside a word, as split_words() finds it with the whole line. chars: all
    of one stream of a page. A link has only some of a line's characters, and linknames.py goes by the note. The only space of a line gets none:
    there is nothing on the line to compare it with."""
    marked = {at for at, char in enumerate(chars) if not char['text'].strip() and says_nothing(char)}
    for word, on_line in _judged(chars, marked):
        if word.refused == LINE_SPACING and on_line < 2:
            continue
        for at in word.spaces:
            chars[at]['inside'] = word.refused is None


def split_words(chars: Sequence[dict[str, Any]], skip: Collection[int] = frozenset()) -> list[Word]:
    """Each word of the characters (pdfplumber's, in the order they are drawn) with spaces in it that take no room. skip: the indexes of the
    spaces that something else decides on, such as the publisher's marked ones; a word stops at them."""
    return [word for word, _on_line in _judged(chars, skip)]


def _judged(chars: Sequence[dict[str, Any]], skip: Collection[int]) -> list[tuple[Word, int]]:
    """The words of split_words(), each with the number of spaces on its line."""
    words: list[tuple[Word, int]] = []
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
            begin = stretches[at - 1].after if at else first
            if cut_off(chars, begin):
                refused = LETTER_SPACING
            word = Word(
                begin,
                stretches[end + 1].before if end + 1 < len(stretches) else last,
                tuple(k for stretch in inside for k in range(stretch.before + 1, stretch.after)),
                refused,
            )
            words.append((word, sum(stretch.after - stretch.before > 1 for stretch in stretches)))
            at = end + 1
    return words
