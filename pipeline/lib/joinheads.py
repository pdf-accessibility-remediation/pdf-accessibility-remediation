"""lib/joinheads.py: a chapter's label or subtitle folded into the chapter's title (#227, rows 15a and 15b).

A chapter often opens with three lines in three tags: "CHAPTER 3", its title, its subtitle. A work order's `join` names each pair, {"obj": the line that
is folded in, "into": the heading that takes it}, and a screen reader then announces the chapter once. `merges` does the same for whole styles; `join` is
for tags whose styles say nothing.

    plan(rows, pieces, quiet, levels, was)      which pairs can be joined, and why each other one can't. Nothing is written here: apply.py folds the tags
    second_titles(refused, ...)                 the H1 lines that could not go into an H1, and become ordinary text
    look(chars, usual)                          the font and size of a line that is printed larger than the book's text

A pair is joined only when both tags stand under one parent on one page with nothing read between them and outside every table and list, the survivor is a
heading no lower than the line that goes into it, the words can move, and no heading after them is left more than one level below the one before it: held
against the level that the line has in the end, and against the one it had. A line whose level the work order doesn't give takes the level of its title when
the work order gives that one: chapters lowered to H3 keep their labels, which the auto-tagger made an H1 or H2. The book's only H1 never goes into a lower
heading. The line must also read like a part of a title. A paragraph is one only as a chapter's label ("CHAPTER 3") or, printed after the title, as a short
line that is no sentence. A byline, a number alone after the title, several sentences and a text of many words are never part of a title. An author's name
alone looks like a subtitle: the pair has a card on the review page, so a person sees it. The words themselves never change.

A title of three or more lines can have a paragraph for each line. A line is then reached over the lines that went into the same title before it, also over
paragraphs, only when all of them are printed as one title: larger than the book's text, in one font and size, evenly and closely spaced, each line under the
one before it, and LONGEST words at most together. The text below a title is smaller or stands further off, and a line in another column stands beside it.

A book's subtitle in a tag of its own part of the tree can't be moved, and as a second H1 it would read as a second title. The AI said that it is a part of
the title, so it becomes a paragraph and the refused pair is still listed for a person. The title itself stays the H1.
"""

import re
import statistics
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from lib import oddlines, runheads

KEY = 'join'
FOLDS = re.compile(r'H[1-6]?|P')  # the types of a line that can be part of a heading
HEADING = re.compile(r'H([1-6])')
CELLS = {
    'Table',
    'THead',
    'TBody',
    'TFoot',
    'TR',
    'TH',
    'TD',
    'L',
    'LI',
    'Lbl',
    'LBody',
}  # a line inside one of these is a part of the table or list

LONGEST = 40  # words: a line with more is a text, whatever its tag says
SUBTITLE = (15, 120)  # words and characters of a paragraph that can still be a subtitle
LETTERED = re.compile(r'(?:appendix|book|chapter|part|section|unit|volume)\s+[a-z][.:]?', re.I)
NUMBERED = re.compile(
    r'([^\W\d_]{3,12})\s+(?:\d{1,3}|[IVXL]{1,7})[.:]?'
)  # "MOKUNA 3": a label in a language that oddlines.LABEL doesn't know
NO_DIVISION = {
    'chart',
    'diagram',
    'exercise',
    'fig',
    'figure',
    'illustration',
    'line',
    'map',
    'note',
    'page',
    'photo',
    'plate',
    'question',
    'see',
    'step',
    'table',
    'verse',
}
SENTENCES = re.compile(r'[.!?…]["”’)\]]*\s+\S')  # a sentence ends and something follows
ALIKE = 0.05  # sizes this close are one size: OCR gives each word its own
LARGER = 1.15  # a title's letters against the book's usual ones
CLOSE = 0.8  # the space between two lines of one title, in sizes of its letters
EVEN = 0.25  # and how far those spaces may differ
UNDER = 0.5  # the share of the shorter of two such lines that stands over or under the other one, centered and indented lines too
OPEN_END = re.compile(r'[.,;:]["”’)\]]*$')
ENDS = re.compile(r'[.!?…]["”’)\]]*$')
ABBREVIATIONS = {
    'capt',
    'co',
    'col',
    'dr',
    'ed',
    'eds',
    'etc',
    'fig',
    'ft',
    'gen',
    'gov',
    'hon',
    'inc',
    'jr',
    'lt',
    'ltd',
    'mr',
    'mrs',
    'ms',
    'mt',
    'no',
    'nos',
    'pp',
    'prof',
    'rev',
    'sen',
    'sgt',
    'sr',
    'st',
    'vol',
    'vols',
    'vs',
}  # a period after one of these ends no sentence
MADE = (
    'abridged|adapted|annotated|compiled|drawings|edited|foreword|illustrated|illustrations|introduced|introduction|narrated|photographed|photographs|photography|'
    'photos|preface|retold|selected|transcribed|translated|written'
)
CREDIT = re.compile(
    rf'(?:\w+(?:,| and| &)? ){{0,3}}(?:{MADE}) by\b|(?:\w+ and )?translated\b.* by\b|as told (?:to|by)\b', re.I
)
BY = re.compile(r'\bby\s+', re.I)
WORK = re.compile(
    r'(?:art|collected|essays|maps|music|pictures|poems|recorded|stories|story|text|told|words)\s+$', re.I
)  # before "by": a credit, or words of a title
DASH = re.compile(r'[—–―-]+\s*')
BYLINE = re.compile(r'(?:by|with)\b', re.I)
NAME = re.compile(r'(?:[^\W\d_]\.)+|[^\W\d_][\w.’ʻ\'-]*')
SMALL_WORDS = {
    'a',
    'about',
    'across',
    'after',
    'all',
    'an',
    'at',
    'for',
    'from',
    'her',
    'his',
    'in',
    'my',
    'of',
    'on',
    'our',
    'the',
    'their',
    'this',
    'to',
    'way',
    'which',
    'your',
}

FORM = 'it must name two tags: obj and into'
ITSELF = 'it names the same tag twice'
TWICE = 'this line is already folded into another heading'
CHAIN = 'the heading it goes into is itself folded into another one'
GONE = 'its tag is no longer there: another decision hid or joined it'
NO_HEADING = 'the tag it goes into is not a heading'
NO_LINE = 'only a heading or a paragraph can be folded into a heading'
NO_TEXT = 'it has no printed text on one page'
PAGES = 'the two stand on different pages'
INSIDE = 'it stands inside a table or a list'
APART = 'the two do not stand in the same part of the tag tree'
BETWEEN = 'something else is read between the two'
LANGUAGE = 'the two are tagged with different languages'
HIGHER = 'it stands on a higher level than the heading it goes into'
AUTHOR = 'it names a person who made the book or the chapter, so it is no part of the title'
PROSE = 'it is a line of the text: neither a chapter label nor a short subtitle'
NUMBER = 'it is a number alone after the title, such as a page number'
SKIPS = 'a heading after it would then stand more than one level below the heading before it'
NO_VERDICT = {
    FORM,
    ITSELF,
    TWICE,
    CHAIN,
    GONE,
    NO_HEADING,
    NO_LINE,
    NO_TEXT,
    PAGES,
    HIGHER,
    SKIPS,
}  # refused for the order's own fault, or because the line is needed


@dataclass(frozen=True)
class Piece:
    """One tag, as it stands when the step runs."""

    tag: Any  # its number in the file
    parent: Any
    at: int  # its place among its parent's children
    pages: frozenset[int]
    kind: str  # the type it has in the end, after every decision about types
    box: tuple[float, float, float, float] | None  # where its words are printed: left, top, right, bottom
    lang: str | None
    held: str | None = None  # why its words can't move, or can't take others
    text: str = ''  # its printed words
    inside: bool = False  # whether a table or a list holds it
    given: bool = False  # whether the work order says its level, by its tag or by its style
    look: tuple[str, float] | None = None  # its font and size, when it is printed larger than the book's text: look()


@dataclass(frozen=True)
class Join:
    """A heading and the lines it takes: `before` and `after` in the order they are read, the heading between them."""

    into: Any
    before: tuple[Any, ...]
    after: tuple[Any, ...]


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _skips(levels: Iterable[tuple[Any, int]], gone: set[Any]) -> set[Any]:
    """The headings more than one level below the heading before them, once the tags in `gone` are no headings of their own. Level 0: no heading."""
    out: set[Any] = set()
    last = None
    for tag, level in levels:
        if tag in gone or not level:
            continue
        if last is not None and level > last + 1:
            out.add(tag)
        last = level
    return out


def strands(tag: Any, levels: Sequence[tuple[Any, int]], was: dict[Any, int], gone: set[Any]) -> bool:
    """Whether a heading skips a level once this line is no heading of its own, and skipped none while the line was one: with its level in the end,
    or with the one it had, which the same order may take away ("H2, H4, H5": the H4 becomes a paragraph and is joined to the H2)."""
    without = _skips(levels, gone | {tag})
    then = [(t, was.get(tag, 0) if t == tag else level) for t, level in levels]
    return bool(without - _skips(levels, gone) or was.get(tag) and without - _skips(then, gone))


def is_label(text: str) -> bool:
    """Whether a line is only the label of a chapter or another division: "CHAPTER 3", "Part Two", "Appendix A", "MOKUNA IV", "12"."""
    if oddlines.LABEL.fullmatch(text) or LETTERED.fullmatch(text):
        return True
    if ' ' not in text and runheads.value(text):
        return True
    numbered = NUMBERED.fullmatch(text)
    return bool(numbered) and numbered[1].casefold() not in NO_DIVISION


def names_author(text: str, paragraph: bool) -> bool:
    """Whether a line says who made the text. "By the Sea" can be a title, so of a line tagged as a heading "by" counts only before a full name, and
    after other words only when those name a work ("Story by Ann Example")."""
    if CREDIT.match(text) or paragraph and BYLINE.match(text):
        return True
    if (dash := DASH.match(text)) and _names_people(text[dash.end() :], least=1):
        return True
    for by in BY.finditer(text):
        before = text[: by.start()]
        if (paragraph or not before or WORK.search(before)) and _names_people(text[by.end() :]):
            return True
        if paragraph and WORK.search(before):
            return True
    return False


def _names_people(text: str, least: int = 2) -> bool:
    return any(_is_name(person.split(), least) for person in re.split(r',|&|\band\b', text, flags=re.I))


def _is_name(words: list[str], least: int) -> bool:
    """Up to four words that could be a person's name; two or more for a first and a last name."""
    return least <= len(words) <= 4 and all(
        NAME.fullmatch(w) and w[0].isupper() and w.casefold() not in SMALL_WORDS for w in words
    )


def is_number(text: str) -> bool:
    """A number and nothing else, as a page number is printed. Four digits are more often a year, and from 100 on letters are more often a word ("MIX")."""
    found = runheads.value(text) if ' ' not in text else None
    return found is not None and found[1] < (1000 if found[0] == 'arabic' else 100)


def several_sentences(text: str) -> bool:
    """Whether a line tagged as a heading is really text. "Dr. Example", "3. Setting Up" and "What Is a Harbor? An Introduction" are no sentences."""
    for end in SENTENCES.finditer(text):
        before = text[: end.start()]
        if text[end.start()] != '.':
            if ENDS.search(text):
                return True
            continue
        word = re.split(r'\W+', before)[-1]
        if len(word) > 1 and word.isalpha() and word.casefold() not in ABBREVIATIONS and not is_label(before):
            return True
    return False


def _why_no_title(line: Piece, head: Piece) -> str | None:
    """Why the words of a line are no part of the title."""
    text = ' '.join(line.text.split())
    paragraph = line.kind == 'P'
    if names_author(text, paragraph):
        return AUTHOR
    words = len(text.split())
    above = _printed([line, head])[0] is line
    if not above and is_number(text):
        return NUMBER
    if not paragraph:
        return PROSE if words > LONGEST or several_sentences(text) else None
    if is_label(text):
        return None
    if (
        above
        or not text
        or words > SUBTITLE[0]
        or len(text) > SUBTITLE[1]
        or SENTENCES.search(text)
        or OPEN_END.search(text)
    ):
        return PROSE
    return None


def _why_not(line: Piece, head: Piece) -> str | None:
    """Why these two can't be one heading, by themselves."""
    if not HEADING.fullmatch(head.kind):
        return NO_HEADING
    if not FOLDS.fullmatch(line.kind):
        return NO_LINE
    if len(line.pages) != 1 or len(head.pages) != 1:
        return NO_TEXT
    if line.pages != head.pages:
        return PAGES
    if line.inside or head.inside:
        return INSIDE
    if line.parent != head.parent:
        return APART
    if line.lang != head.lang:
        return LANGUAGE
    if _above(line, head) and (line.given or not head.given):
        return HIGHER
    return _why_no_title(line, head) or line.held or head.held


def _above(line: Piece, head: Piece) -> bool:
    """Whether the line is a heading of a higher level than the one it goes into."""
    level = HEADING.fullmatch(line.kind)
    return bool(level) and level[1] < HEADING.fullmatch(head.kind)[1]


def _only_h1(line: Piece, levels: Iterable[tuple[Any, int]], named: set[Any]) -> bool:
    """Whether the book would lose its last H1 with this line: no other one, the title it goes into included, is an H1 in the end. named: the tags that
    `join` folds in, none of which counts as an H1 that stays."""
    return line.kind == 'H1' and not any(level == 1 and tag not in named for tag, level in levels)


def _printed(pieces: Sequence[Piece]) -> list[Piece]:
    """The pieces in the order they are printed: from top to bottom, and from left to right on one line. Where one has no place, as they are read."""
    read = sorted(pieces, key=lambda p: p.at)
    if any(p.box is None for p in read):
        return read
    out: list[Piece] = []
    for piece in sorted(read, key=lambda p: p.box[1]):
        spot = len(out)
        while spot and _same_line(out[spot - 1], piece) and piece.box[0] < out[spot - 1].box[0]:
            spot -= 1
        out.insert(spot, piece)
    return out


def _same_line(a: Piece, b: Piece) -> bool:
    shared = min(a.box[3], b.box[3]) - max(a.box[1], b.box[1])
    return shared > 0.5 * min(a.box[3] - a.box[1], b.box[3] - b.box[1])


def look(chars: Iterable[dict[str, Any]], usual: float) -> tuple[str, float] | None:
    """The font and the size of a line, or None when it is not printed larger than the book's text. usual: the size of most of the book's letters."""
    seen = [c for c in chars if c['text'].strip()]
    if not seen or not usual:
        return None
    size = statistics.median(c['size'] for c in seen)
    font = Counter(str(c['fontname']).split('+')[-1] for c in seen).most_common(1)[0][0]
    return (font, size) if size >= LARGER * usual else None


def _in_one_column(a: Piece, b: Piece) -> bool:
    """Whether most of the shorter line stands over or under the other one."""
    shared = min(a.box[2], b.box[2]) - max(a.box[0], b.box[0])
    return shared >= UNDER * min(a.box[2] - a.box[0], b.box[2] - b.box[0])


def _one_title(lines: Sequence[Piece]) -> bool:
    """Whether these are printed as the lines of one title."""
    first = lines[0].look
    if any(p.look is None or p.box is None for p in lines) or first is None:
        return False
    if any(p.look[0] != first[0] or abs(p.look[1] - first[1]) > ALIKE * first[1] for p in lines):
        return False
    if sum(len(p.text.split()) for p in lines) > LONGEST:
        return False
    read = sorted(lines, key=lambda p: p.at)
    if not all(_in_one_column(above, below) for above, below in zip(read, read[1:])):
        return False
    spaces = [below.box[1] - above.box[3] for above, below in zip(read, read[1:])]
    return all(abs(space) <= CLOSE * first[1] for space in spaces) and max(spaces) - min(spaces) <= EVEN * first[1]


def _reaches(line: Piece, head: Piece, taken: dict[int, Piece], quiet: Callable[[Any, int], bool]) -> bool:
    """Whether nothing is read between the two but lines that go into the same title. A paragraph among them is stepped over only when all are printed as
    one title: otherwise, paragraph after paragraph, the text of the chapter would follow its title into the heading."""
    low, high = sorted((line.at, head.at))
    passed = []
    for i in range(low + 1, high):
        if i in taken:
            passed.append(taken[i])
        elif not quiet(head.parent, i):
            return False
    return all(p.kind != 'P' for p in passed) or _one_title([head, *passed, line])


def second_titles(
    refused: Iterable[tuple[Any, str]],
    pieces: dict[str, Piece],
    levels: Sequence[tuple[Any, int]],
    was: dict[Any, int],
    gone: set[Any],
    decided: set[str],
) -> list[tuple[str, str]]:
    """[(line, title)]: the lines that are an H1 in the end, were refused as a part of a title that stays an H1, and become ordinary text. gone: the tags
    that were joined. decided: the tags whose level the work order, or a person, gives by name: those keep it. The title is never among them, so an
    H1 always stays."""
    level = dict(levels)
    out: list[tuple[str, str]] = []
    lost = set(gone)
    for row, why in refused:
        if why in NO_VERDICT:
            continue
        line, head = pieces[row['obj']], pieces[row['into']]
        if (
            row['obj'] in decided
            or line.kind != 'H1'
            or level.get(line.tag) != 1
            or level.get(head.tag) != 1
            or head.tag in lost
        ):
            continue
        if strands(line.tag, levels, was, lost):
            continue
        lost.add(line.tag)
        out.append((row['obj'], row['into']))
    return out


def plan(
    rows: Iterable[Any],
    pieces: dict[str, Piece],
    quiet: Callable[[Any, int], bool],
    levels: Sequence[tuple[Any, int]],
    was: dict[Any, int] | None = None,
) -> tuple[list[Join], list[tuple[Any, str]]]:
    """rows: the work order's `join`. pieces: {obj: Piece} of the tags that are still in the tree. quiet(parent, i): whether the child in that place has nothing a
    screen reader says. levels: [(tag, level)] of the book's headings in reading order, with their levels in the end, 0 for one that is none then (text, a contents entry, a note). was: {tag: the
    level it has before this order}. Returns (the joins, [(row, why not)])."""
    refused: list[tuple[Any, str]] = []
    wanted: dict[str, list[tuple[Any, str]]] = {}
    folded: set[str] = set()
    for row in rows:
        line, head = (_text(row.get('obj')), _text(row.get('into'))) if isinstance(row, dict) else (None, None)
        why = FORM if not line or not head else ITSELF if line == head else TWICE if line in folded else None
        if why:
            refused.append((row, why))
            continue
        folded.add(line)
        wanted.setdefault(head, []).append((row, line))
    joins, gone = [], set()
    named = {pieces[name].tag for name in folded if name in pieces}
    for head_name, lines in wanted.items():
        head = pieces.get(head_name)
        taken: dict[int, Piece] = {}
        waiting = []
        for row, name in lines:
            piece = pieces.get(name)
            why = CHAIN if head_name in folded else GONE if piece is None or head is None else _why_not(piece, head)
            if not why and _only_h1(piece, levels, named):
                why = HIGHER
            if why:
                refused.append((row, why))
            else:
                waiting.append((row, piece))
        for row, piece in sorted(
            waiting, key=lambda w: abs(w[1].at - head.at)
        ):  # the nearest first: a line further off may be next to it then
            if not _reaches(piece, head, taken, quiet):
                refused.append((row, BETWEEN))
            elif strands(piece.tag, levels, was or {}, gone):
                refused.append((row, SKIPS))
            else:
                taken[piece.at] = piece
                gone.add(piece.tag)
        if taken:
            order = [p.tag for p in _printed([head, *taken.values()])]
            here = order.index(head.tag)
            joins.append(Join(head.tag, tuple(order[:here]), tuple(order[here + 1 :])))
    return joins, refused
